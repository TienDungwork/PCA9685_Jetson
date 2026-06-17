"""StreamThread: chuyển frame sang QImage và phát signal cập nhật UI."""

from __future__ import annotations

from PyQt5.QtCore import QThread, pyqtSignal
from PyQt5.QtGui import QImage

from utils import LatestFrameQueue, ProcessedFrame, numpy_bgr_to_qimage


class StreamThread(QThread):
    """Luồng nhận frame đã xử lý, chuyển sang QImage và emit signal cho UI."""

    frame_ready = pyqtSignal(QImage, object)

    def __init__(self, input_queue: LatestFrameQueue, parent=None) -> None:
        super().__init__(parent)
        self.input_queue = input_queue
        self._stop_flag = False

    def stop(self) -> None:
        """Yêu cầu dừng thread an toàn."""
        self._stop_flag = True

    def run(self) -> None:
        print("[StreamThread] Bắt đầu phát stream lên giao diện.")

        while not self._stop_flag:
            packet = self.input_queue.get_latest(timeout=0.05)
            if packet is None:
                continue

            if not isinstance(packet, ProcessedFrame):
                continue

            qimage = numpy_bgr_to_qimage(packet.image)
            if qimage.isNull():
                continue

            meta = {
                "fps": packet.fps,
                "person_count": packet.person_count,
                "frame_width": packet.frame_width,
                "frame_height": packet.frame_height,
                "device_label": packet.device_label,
                "elbow_angles": packet.extra.get("joint_angles", {}).get("elbow", {}),
                "joint_angles": packet.extra.get("joint_angles", {}),
                "active_arm": packet.extra.get("active_arm"),
                "robot_status": packet.extra.get("robot_status"),
            }
            self.frame_ready.emit(qimage, meta)

        print("[StreamThread] Đã dừng.")
