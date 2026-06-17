"""Tiện ích dùng chung: queue, thiết bị, chuyển đổi ảnh, vẽ overlay."""

from __future__ import annotations

import queue
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Optional

import cv2
import numpy as np
import torch
from PyQt5.QtGui import QImage


@dataclass
class ProcessedFrame:
    """Gói dữ liệu frame đã xử lý gửi từ PoseThread sang StreamThread."""

    image: np.ndarray
    fps: float = 0.0
    person_count: int = 0
    frame_width: int = 0
    frame_height: int = 0
    device_label: str = "CPU"
    extra: dict = field(default_factory=dict)


class LatestFrameQueue:
    """Queue thread-safe giữ tối đa N frame; frame mới thay thế frame cũ khi đầy."""

    def __init__(self, maxsize: int = 2) -> None:
        self._maxsize = max(1, maxsize)
        self._queue: queue.Queue = queue.Queue(maxsize=self._maxsize)
        self._lock = threading.Lock()

    def put_latest(self, item: Any) -> None:
        """Đưa frame vào queue; bỏ frame cũ nhất nếu queue đầy."""
        with self._lock:
            while self._queue.full():
                try:
                    self._queue.get_nowait()
                except queue.Empty:
                    break
            try:
                self._queue.put_nowait(item)
            except queue.Full:
                pass

    def get_latest(self, timeout: float = 0.05) -> Optional[Any]:
        """Lấy frame mới nhất; bỏ qua các frame cũ còn trong queue."""
        item = None
        try:
            item = self._queue.get(timeout=timeout)
        except queue.Empty:
            return None

        while True:
            try:
                item = self._queue.get_nowait()
            except queue.Empty:
                break
        return item

    def clear(self) -> None:
        """Xóa toàn bộ phần tử trong queue."""
        with self._lock:
            while not self._queue.empty():
                try:
                    self._queue.get_nowait()
                except queue.Empty:
                    break

    def qsize(self) -> int:
        return self._queue.qsize()


class FpsCounter:
    """Đo FPS thực tế bằng exponential moving average."""

    def __init__(self, alpha: float = 0.9) -> None:
        self._alpha = alpha
        self._fps = 0.0
        self._last_time: Optional[float] = None

    def tick(self) -> float:
        now = time.perf_counter()
        if self._last_time is not None:
            dt = now - self._last_time
            if dt > 0:
                instant_fps = 1.0 / dt
                if self._fps <= 0:
                    self._fps = instant_fps
                else:
                    self._fps = self._alpha * self._fps + (1.0 - self._alpha) * instant_fps
        self._last_time = now
        return self._fps

    @property
    def fps(self) -> float:
        return self._fps

    def reset(self) -> None:
        self._fps = 0.0
        self._last_time = None


def get_device() -> torch.device:
    """Chọn CUDA nếu khả dụng và chạy được, ngược lại dùng CPU."""
    if not torch.cuda.is_available():
        return torch.device("cpu")
    try:
        torch.zeros(1, device="cuda").item()
        return torch.device("cuda:0")
    except Exception as exc:
        print(f"[utils] CUDA unavailable ({exc}), fallback to CPU.")
        return torch.device("cpu")


def get_device_label(device: torch.device) -> str:
    """Trả về nhãn hiển thị cho thiết bị suy luận."""
    if device.type == "cuda":
        name = torch.cuda.get_device_name(device)
        return f"CUDA ({name})"
    return "CPU"


def numpy_bgr_to_qimage(frame: np.ndarray) -> QImage:
    """Chuyển ảnh BGR (OpenCV) sang QImage an toàn cho PyQt5."""
    if frame is None or frame.size == 0:
        return QImage()

    rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    h, w, ch = rgb.shape
    bytes_per_line = ch * w
    # .copy() để buffer không bị giải phóng khi numpy array hết scope
    return QImage(rgb.data, w, h, bytes_per_line, QImage.Format_RGB888).copy()


def select_nearest_person_bbox(bboxes: np.ndarray) -> np.ndarray | None:
    """Chọn một người gần nhất (bbox có diện tích lớn nhất trên khung hình)."""
    if bboxes is None or len(bboxes) == 0:
        return None
    areas = (bboxes[:, 2] - bboxes[:, 0]) * (bboxes[:, 3] - bboxes[:, 1])
    return bboxes[int(np.argmax(areas))]


def detect_person_bboxes(
    inferencer,
    frame_bgr: np.ndarray,
    bbox_thr: float = 0.3,
    nms_thr: float = 0.3,
) -> np.ndarray:
    """Phát hiện người bằng RTMDet, trả về mảng Nx5 [x1, y1, x2, y2, score]."""
    if getattr(inferencer, "detector", None) is None:
        return np.empty((0, 5), dtype=np.float32)

    from mmpose.evaluation.functional import nms

    try:
        det_out = inferencer.detector(frame_bgr, return_datasamples=True)
    except ValueError:
        det_out = inferencer.detector(frame_bgr, return_datasample=True)

    pred_instance = det_out["predictions"][0].pred_instances.cpu().numpy()
    if len(pred_instance.bboxes) == 0:
        return np.empty((0, 5), dtype=np.float32)

    bboxes = np.concatenate(
        (pred_instance.bboxes, pred_instance.scores[:, None]),
        axis=1,
    )
    label_mask = np.zeros(len(bboxes), dtype=bool)
    for cat_id in inferencer.det_cat_ids:
        label_mask |= pred_instance.labels == cat_id

    bboxes = bboxes[np.logical_and(label_mask, pred_instance.scores > bbox_thr)]
    if len(bboxes) == 0:
        return np.empty((0, 5), dtype=np.float32)

    keep = nms(bboxes, nms_thr)
    return bboxes[keep]


def _format_angle_pair(angles: dict, joint: str) -> str:
    side = angles.get(joint, {})
    l_val = side.get("L")
    r_val = side.get("R")
    l_text = f"{l_val:.0f}" if l_val is not None else "--"
    r_text = f"{r_val:.0f}" if r_val is not None else "--"
    return f"{l_text}/{r_text}"


def draw_status_overlay(
    frame: np.ndarray,
    fps: float,
    device_label: str,
    person_count: int,
    single_person: bool = True,
    joint_angles: dict | None = None,
    elbow_angles: dict | None = None,
    active_arm: str | None = None,
) -> np.ndarray:
    """Vẽ thông tin trạng thái lên góc trên-trái frame."""
    output = frame.copy()
    h, w = output.shape[:2]
    person_label = (
        f"Nearest: {'yes' if person_count > 0 else 'no'}"
        if single_person
        else f"Persons: {person_count}"
    )
    lines = [
        f"FPS: {fps:.1f}",
        f"Device: {device_label}",
        person_label,
    ]

    if active_arm == "right":
        lines.append("Robot track: R")

    angles = joint_angles or {}
    if elbow_angles and not angles:
        angles = {"elbow": elbow_angles}

    if angles:
        if any(angles.get("shoulder", {}).values()):
            lines.append(f"Shoulder L/R: {_format_angle_pair(angles, 'shoulder')} deg")
        if any(angles.get("elbow", {}).values()):
            lines.append(f"Elbow L/R: {_format_angle_pair(angles, 'elbow')} deg")
        if any(v is not None for v in angles.get("wrist", {}).values()):
            lines.append(f"Wrist L/R: {_format_angle_pair(angles, 'wrist')} deg")
        if any(v is not None for v in angles.get("thumb", {}).values()):
            lines.append(f"Thumb L/R: {_format_angle_pair(angles, 'thumb')} deg")

    lines.append(f"Frame: {w}x{h}")

    x, y0 = 10, 28
    line_height = 26
    for i, text in enumerate(lines):
        y = y0 + i * line_height
        cv2.putText(
            output,
            text,
            (x, y),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.65,
            (0, 0, 0),
            3,
            cv2.LINE_AA,
        )
        cv2.putText(
            output,
            text,
            (x, y),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.65,
            (0, 255, 0),
            1,
            cv2.LINE_AA,
        )
    return output
