"""Stream processed frames to PyQt5 UI."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import cv2
import numpy as np
from PyQt5.QtCore import QThread, pyqtSignal
from PyQt5.QtGui import QImage

from src.camera.frame_queue import LatestFrameQueue


@dataclass
class ProcessedFrame:
    image: np.ndarray
    fps: float = 0.0
    person_count: int = 0
    frame_width: int = 0
    frame_height: int = 0
    device_label: str = "CPU"
    extra: dict = field(default_factory=dict)


def numpy_bgr_to_qimage(frame: np.ndarray) -> QImage:
    if frame is None or frame.size == 0:
        return QImage()
    rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    h, w, ch = rgb.shape
    bytes_per_line = ch * w
    return QImage(rgb.data, w, h, bytes_per_line, QImage.Format_RGB888).copy()


class StreamThread(QThread):
    frame_ready = pyqtSignal(QImage, object)

    def __init__(self, input_queue: LatestFrameQueue, parent=None) -> None:
        super().__init__(parent)
        self.input_queue = input_queue
        self._stop_flag = False

    def stop(self) -> None:
        self._stop_flag = True

    def run(self) -> None:
        while not self._stop_flag:
            packet = self.input_queue.get_latest(timeout=0.05)
            if packet is None or not isinstance(packet, ProcessedFrame):
                continue
            qimage = numpy_bgr_to_qimage(packet.image)
            if qimage.isNull():
                continue
            meta: dict[str, Any] = {
                "fps": packet.fps,
                "person_count": packet.person_count,
                "frame_width": packet.frame_width,
                "frame_height": packet.frame_height,
                "device_label": packet.device_label,
                "joint_angles": packet.extra.get("joint_angles", {}),
                "active_arm": packet.extra.get("active_arm"),
                "robot_status": packet.extra.get("robot_status"),
            }
            self.frame_ready.emit(qimage, meta)
