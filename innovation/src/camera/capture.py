"""USB camera capture thread."""

from __future__ import annotations

import sys
import time

import cv2
from PyQt5.QtCore import QThread

from src.camera.frame_queue import LatestFrameQueue
from src.config_loader import get_config


class CaptureThread(QThread):
    def __init__(self, camera_index: int, output_queue: LatestFrameQueue, parent=None) -> None:
        super().__init__(parent)
        self.camera_index = camera_index
        self.output_queue = output_queue
        self._stop_flag = False
        cfg = get_config()
        self._width = cfg.camera_width
        self._height = cfg.camera_height
        self._rotate = int(cfg.camera_rotate) % 360
        self._view = cfg.camera_view

    def stop(self) -> None:
        self._stop_flag = True

    def _apply_rotate(self, frame):
        if self._rotate == 90:
            return cv2.rotate(frame, cv2.ROTATE_90_CLOCKWISE)
        if self._rotate == 180:
            return cv2.rotate(frame, cv2.ROTATE_180)
        if self._rotate == 270:
            return cv2.rotate(frame, cv2.ROTATE_90_COUNTERCLOCKWISE)
        return frame

    def run(self) -> None:
        if sys.platform == "win32":
            cap = cv2.VideoCapture(self.camera_index, cv2.CAP_DSHOW)
            if not cap.isOpened():
                cap = cv2.VideoCapture(self.camera_index)
        else:
            cap = cv2.VideoCapture(self.camera_index)

        if not cap.isOpened():
            print(f"[CaptureThread] Cannot open camera index={self.camera_index}")
            return

        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, self._width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self._height)
        if sys.platform != "win32":
            cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        print(
            f"[CaptureThread] Camera {self.camera_index} opened "
            f"({self._width}x{self._height}, view={self._view}, rotate={self._rotate})."
        )

        while not self._stop_flag:
            ret, frame = cap.read()
            if not ret or frame is None:
                time.sleep(0.01)
                continue
            frame = self._apply_rotate(frame)
            self.output_queue.put_latest(frame)

        cap.release()
        print("[CaptureThread] Stopped.")
