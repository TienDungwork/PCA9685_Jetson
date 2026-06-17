from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import List, Sequence

import cv2
from ultralytics import YOLO

from src.roi import point_in_any_roi_pixel


@dataclass
class Detection:
    label: str
    confidence: float
    bbox_xyxy: tuple[float, float, float, float]
    center_xy: tuple[float, float]


class YoloDetector:
    def __init__(
        self,
        model_name: str,
        camera_index: int,
        camera_map: Sequence[int] | None = None,
        conf: float = 0.35,
        iou: float = 0.45,
        max_det: int = 50,
        dedupe_iou: float = 0.65,
    ) -> None:
        self.model = YOLO(model_name)
        self._camera_map = [int(v) for v in camera_map] if camera_map else [int(camera_index)]
        if not self._camera_map:
            raise ValueError("camera_map must contain at least one camera index")
        self._logical_index = self._normalize_logical_index(int(camera_index))
        self._lock = threading.Lock()
        self.conf = float(conf)
        self.iou = float(iou)
        self.max_det = int(max_det)
        self.dedupe_iou = float(dedupe_iou)
        self._last_frame_size: tuple[int, int] = (0, 0)
        self.cap, self._logical_index = self._open_initial_camera(self._logical_index)

    @property
    def camera_index(self) -> int:
        return self._logical_index

    @property
    def camera_map(self) -> List[int]:
        return list(self._camera_map)

    @property
    def physical_camera_index(self) -> int:
        return self._physical_index(self._logical_index)

    def _normalize_logical_index(self, logical_index: int) -> int:
        if logical_index < 0 or logical_index >= len(self._camera_map):
            raise ValueError(
                f"camera_index {logical_index} out of range for camera_map {self._camera_map}"
            )
        return logical_index

    def _physical_index(self, logical_index: int) -> int:
        return self._camera_map[self._normalize_logical_index(logical_index)]

    @staticmethod
    def _try_open_capture(physical_index: int):
        attempts = [
            lambda: cv2.VideoCapture(physical_index, cv2.CAP_V4L2),
            lambda: cv2.VideoCapture(f"/dev/video{physical_index}", cv2.CAP_V4L2),
            lambda: cv2.VideoCapture(physical_index),
            lambda: cv2.VideoCapture(f"/dev/video{physical_index}"),
        ]
        last_cap = None
        for factory in attempts:
            cap = factory()
            last_cap = cap
            if not cap.isOpened():
                cap.release()
                continue
            ok, frame = cap.read()
            if ok and frame is not None:
                return cap
            cap.release()
        if last_cap is not None:
            last_cap.release()
        return None

    def _open_camera(self, logical_index: int):
        logical_index = self._normalize_logical_index(logical_index)
        physical_index = self._physical_index(logical_index)
        cap = self._try_open_capture(physical_index)
        if cap is None:
            raise RuntimeError(
                f"failed to open camera logical {logical_index} "
                f"(physical index {physical_index}, map={self._camera_map})"
            )
        return cap

    def _open_initial_camera(self, preferred_logical: int):
        preferred_logical = self._normalize_logical_index(preferred_logical)
        candidates = [preferred_logical] + [
            idx for idx in range(len(self._camera_map)) if idx != preferred_logical
        ]
        errors: List[str] = []
        for logical_index in candidates:
            try:
                return self._open_camera(logical_index), logical_index
            except RuntimeError as exc:
                errors.append(str(exc))
        raise RuntimeError("no camera available. " + " | ".join(errors))

    def switch_camera(self, logical_index: int) -> int:
        logical_index = self._normalize_logical_index(int(logical_index))
        if logical_index == self._logical_index:
            return self._logical_index
        with self._lock:
            if logical_index == self._logical_index:
                return self._logical_index
            previous_cap = self.cap
            new_cap = self._open_camera(logical_index)
            self.cap = new_cap
            self._logical_index = logical_index
            previous_cap.release()
            return self._logical_index

    def close(self) -> None:
        with self._lock:
            self.cap.release()

    def read_detections(self) -> List[Detection]:
        _, detections = self.read_frame_and_detections()
        return detections

    def read_frame_and_detections(self):
        with self._lock:
            ok, frame = self.cap.read()
            if not ok:
                return None, []
            self._last_frame_size = (int(frame.shape[1]), int(frame.shape[0]))

            result = self.model.predict(
                source=frame,
                verbose=False,
                conf=self.conf,
                iou=self.iou,
                max_det=self.max_det,
            )[0]
        names = result.names
        detections: List[Detection] = []

        for box in result.boxes:
            cls_id = int(box.cls.item())
            conf = float(box.conf.item())
            x1, y1, x2, y2 = [float(v) for v in box.xyxy[0].tolist()]
            cx = (x1 + x2) / 2.0
            cy = (y1 + y2) / 2.0
            detections.append(
                Detection(
                    label=str(names.get(cls_id, cls_id)),
                    confidence=conf,
                    bbox_xyxy=(x1, y1, x2, y2),
                    center_xy=(cx, cy),
                )
            )
        return frame, self._dedupe_detections(detections)

    @staticmethod
    def _box_iou(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
        ax1, ay1, ax2, ay2 = a
        bx1, by1, bx2, by2 = b
        ix1 = max(ax1, bx1)
        iy1 = max(ay1, by1)
        ix2 = min(ax2, bx2)
        iy2 = min(ay2, by2)
        iw = max(0.0, ix2 - ix1)
        ih = max(0.0, iy2 - iy1)
        inter = iw * ih
        if inter <= 0.0:
            return 0.0
        area_a = max(0.0, ax2 - ax1) * max(0.0, ay2 - ay1)
        area_b = max(0.0, bx2 - bx1) * max(0.0, by2 - by1)
        denom = area_a + area_b - inter
        if denom <= 0.0:
            return 0.0
        return inter / denom

    def _dedupe_detections(self, detections: List[Detection]) -> List[Detection]:
        if not detections:
            return []
        out: List[Detection] = []
        for det in sorted(detections, key=lambda d: d.confidence, reverse=True):
            duplicated = False
            for kept in out:
                if det.label != kept.label:
                    continue
                if self._box_iou(det.bbox_xyxy, kept.bbox_xyxy) >= self.dedupe_iou:
                    duplicated = True
                    break
            if not duplicated:
                out.append(det)
        return out

    @staticmethod
    def draw_detections(frame, detections: List[Detection], confidence_min: float = 0.25):
        for det in detections:
            if det.confidence < confidence_min:
                continue
            x1, y1, x2, y2 = [int(v) for v in det.bbox_xyxy]
            cv2.rectangle(frame, (x1, y1), (x2, y2), (64, 255, 64), 2)
            label = f"{det.label} {det.confidence:.2f}"
            cv2.putText(
                frame,
                label,
                (x1, max(20, y1 - 8)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.6,
                (64, 255, 64),
                2,
                cv2.LINE_AA,
            )
        return frame

    def wait_for_target(self, target_label: str, confidence_min: float, timeout_s: float) -> Detection:
        return self.wait_for_target_in_roi(
            target_label=target_label,
            confidence_min=confidence_min,
            timeout_s=timeout_s,
            roi_polygon=[],
        )

    def wait_for_target_in_roi(
        self,
        target_label: str,
        confidence_min: float,
        timeout_s: float,
        roi_polygon: Sequence[tuple[float, float]],
    ) -> Detection:
        return self.wait_for_target_in_rois(
            target_label=target_label,
            confidence_min=confidence_min,
            timeout_s=timeout_s,
            roi_polygons=[roi_polygon] if roi_polygon else [],
        )

    def wait_for_target_in_rois(
        self,
        target_label: str,
        confidence_min: float,
        timeout_s: float,
        roi_polygons: Sequence[Sequence[tuple[float, float]]],
    ) -> Detection:
        deadline = time.time() + timeout_s
        best: Detection | None = None
        frame_width, frame_height = self._last_frame_size
        while time.time() < deadline:
            for det in self.read_detections():
                if det.label != target_label:
                    continue
                if det.confidence < confidence_min:
                    continue
                if not point_in_any_roi_pixel(det.center_xy, roi_polygons, frame_width, frame_height):
                    continue
                if best is None or det.confidence > best.confidence:
                    best = det
            if best is not None:
                return best
            time.sleep(0.05)
        roi_note = " inside ROI polygon" if any(len(poly) >= 3 for poly in roi_polygons) else ""
        raise TimeoutError(
            f"target '{target_label}' not detected{roi_note} with confidence >= {confidence_min} in {timeout_s:.1f}s"
        )
