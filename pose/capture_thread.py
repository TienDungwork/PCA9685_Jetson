"""CaptureThread: đọc frame từ camera, không xử lý AI."""

from __future__ import annotations

import time

import cv2
from PyQt5.QtCore import QThread

from utils import LatestFrameQueue


class CaptureThread(QThread):
    """Luồng đọc camera liên tục và đưa frame mới nhất vào queue."""

    def __init__(
        self,
        camera_index: int,
        output_queue: LatestFrameQueue,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.camera_index = camera_index
        self.output_queue = output_queue
        self._stop_flag = False

    def stop(self) -> None:
        """Yêu cầu dừng thread an toàn."""
        self._stop_flag = True

    def run(self) -> None:
        cap = cv2.VideoCapture(self.camera_index, cv2.CAP_DSHOW)
        if not cap.isOpened():
            cap = cv2.VideoCapture(self.camera_index)

        if not cap.isOpened():
            print(f"[CaptureThread] Không mở được camera index={self.camera_index}")
            return

        # Giảm buffer nội bộ của driver để hạn chế độ trễ
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

        print(f"[CaptureThread] Camera {self.camera_index} đã mở.")

        while not self._stop_flag:
            ret, frame = cap.read()
            if not ret or frame is None:
                time.sleep(0.01)
                continue

            # copy() tránh race condition khi buffer camera bị ghi đè
            self.output_queue.put_latest(frame.copy())

        cap.release()
        print("[CaptureThread] Đã giải phóng camera.")
