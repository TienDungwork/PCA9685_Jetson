"""Ứng dụng PyQt5 nhận diện pose whole-body RTMW-L 256x192 (133 keypoints)."""

from __future__ import annotations

import gc
import sys
from pathlib import Path

if sys.platform == "win32":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

# Thêm thư mục mmpose cục bộ vào PYTHONPATH nếu có
PROJECT_ROOT = Path(__file__).resolve().parent
MMPOSE_ROOT = PROJECT_ROOT / "mmpose"
if MMPOSE_ROOT.exists() and str(MMPOSE_ROOT) not in sys.path:
    sys.path.insert(0, str(MMPOSE_ROOT))

import torch
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QApplication, QMessageBox

from capture_thread import CaptureThread
from downloader import ensure_model_assets
from pose_thread import PoseThread
from robot_config import JETSON_HOST, ROBOT_BASE_URL
from robot_controller import RobotController
from stream_thread import StreamThread
from ui import MainWindow
from utils import LatestFrameQueue, get_device


# --- Cấu hình dễ thay đổi ---
CAMERA_INDEX = 0
QUEUE_SIZE = 2


class PoseApp:
    """Điều phối model, threads và giao diện."""

    def __init__(self) -> None:
        self.device = get_device()
        self.inferencer = None

        self.capture_queue = LatestFrameQueue(maxsize=QUEUE_SIZE)
        self.stream_queue = LatestFrameQueue(maxsize=QUEUE_SIZE)

        self.capture_thread: CaptureThread | None = None
        self.pose_thread: PoseThread | None = None
        self.stream_thread: StreamThread | None = None

        self.window = MainWindow()
        self.window.set_callbacks(self.start_camera, self.stop_camera)

        self.robot = RobotController()
        self.window.set_robot_callbacks(
            on_connect=self.connect_robot,
            on_toggle=self.toggle_robot_control,
            on_emergency_stop=self.emergency_stop,
            on_emergency_reset=self.emergency_reset,
            on_sync_zero=self.sync_robot_zero,
        )
        self.window.set_joint_callbacks(
            on_joint_toggle=self.toggle_robot_joint,
            on_joints_select_all=self.select_all_robot_joints,
        )

    def init_model(self) -> None:
        """Khởi tạo RTMW-L và RTMDet một lần khi chương trình bắt đầu."""
        from mmpose.apis.inferencers import Pose2DInferencer

        pose_config, pose_ckpt, det_config, det_ckpt = ensure_model_assets()

        print(f"[main] Thiết bị suy luận: {self.device}")
        print(f"[main] Config pose: {pose_config}")
        print(f"[main] Checkpoint pose: {pose_ckpt}")

        self.inferencer = Pose2DInferencer(
            model=str(pose_config),
            weights=str(pose_ckpt),
            device=str(self.device),
            det_model=str(det_config),
            det_weights=str(det_ckpt),
            det_cat_ids=0,
            scope="mmpose",
        )

        # Tắt flip test để giảm độ trễ (realtime)
        if hasattr(self.inferencer, "model") and hasattr(self.inferencer.model, "test_cfg"):
            self.inferencer.model.test_cfg["flip_test"] = False

        print("[main] Model RTMW-L 256x192 đã sẵn sàng (133 keypoints whole-body).")

    def connect_robot(self) -> None:
        ok = self.robot.connect()
        if ok:
            self.window.set_robot_connected(True, f"({JETSON_HOST})")
            QMessageBox.information(
                self.window,
                "Robot",
                f"Đã kết nối Jetson tại {ROBOT_BASE_URL}",
            )
        else:
            self.window.set_robot_connected(
                False,
                f"Robot: lỗi — {self.robot.status.last_error}",
            )
            QMessageBox.warning(
                self.window,
                "Robot",
                f"Không kết nối được {ROBOT_BASE_URL}:\n\n{self.robot.status.last_error}",
            )

    def toggle_robot_control(self, enabled: bool) -> None:
        if enabled and not self.robot.status.connected:
            self.window.chk_robot.setChecked(False)
            QMessageBox.warning(self.window, "Robot", "Hãy kết nối Jetson trước.")
            return
        if enabled:
            QMessageBox.information(
                self.window,
                "Điều khiển robot",
                "1. Tích các khớp muốn điều khiển (CH_0..CH_5).\n"
                "2. Mỗi khớp tự căn mốc ngay khi tích — không cần đưa robot về home.\n"
                "3. Có thể bật/tắt khớp bất cứ lúc nào trong lúc điều khiển.\n\n"
                "Giữ tay phải trong tầm nhìn camera.",
            )
        self.robot.set_enabled(enabled)
        self.window.set_robot_control_active(enabled and self.robot.status.enabled)
        if enabled and not self.robot.status.enabled:
            self.window.chk_robot.setChecked(False)
            QMessageBox.warning(
                self.window,
                "Robot",
                f"Không bật được điều khiển:\n{self.robot.status.last_error}",
            )
            return
        print(f"[main] Robot control: {'ON' if enabled else 'OFF'}")

    def toggle_robot_joint(self, joint_name: str, enabled: bool) -> None:
        self.robot.set_joint_enabled(joint_name, enabled)
        print(f"[main] Joint {joint_name}: {'ON' if enabled else 'OFF'}")

    def select_all_robot_joints(self, select_all: bool) -> None:
        self.robot.set_all_joints_enabled(select_all)
        print(f"[main] All joints: {'ON' if select_all else 'OFF'}")

    def sync_robot_zero(self) -> None:
        if not self.robot.status.enabled:
            QMessageBox.warning(
                self.window,
                "Đồng bộ zero",
                "Bật 'Điều khiển robot' trước, rồi giữ tay khớp với robot và nhấn lại.",
            )
            return
        self.robot.request_sync_zero()
        QMessageBox.information(
            self.window,
            "Căn lại mốc",
            "Các khớp đang tích sẽ được căn lại mốc "
            "theo tư thế tay và robot hiện tại.",
        )

    def emergency_stop(self) -> None:
        self.robot.emergency_stop()
        self.window.chk_robot.setChecked(False)
        self.window.set_robot_control_active(False)
        QMessageBox.warning(self.window, "E-STOP", "Đã kích hoạt emergency stop trên Jetson.")

    def emergency_reset(self) -> None:
        self.robot.emergency_reset()
        if self.robot.status.emergency_stopped:
            QMessageBox.warning(self.window, "E-STOP", "Emergency stop vẫn đang active.")
        else:
            QMessageBox.information(self.window, "E-STOP", "Đã reset emergency stop.")

    def start_camera(self) -> None:
        """Khởi động 3 thread: Capture → Pose → Stream."""
        if self.inferencer is None:
            QMessageBox.critical(
                self.window,
                "Lỗi",
                "Model chưa được khởi tạo.",
            )
            return

        self.stop_camera()

        self.capture_queue.clear()
        self.stream_queue.clear()

        self.capture_thread = CaptureThread(
            camera_index=CAMERA_INDEX,
            output_queue=self.capture_queue,
        )
        self.pose_thread = PoseThread(
            input_queue=self.capture_queue,
            output_queue=self.stream_queue,
            inferencer=self.inferencer,
            device=self.device,
            robot_controller=self.robot,
        )
        self.stream_thread = StreamThread(input_queue=self.stream_queue)
        self.stream_thread.frame_ready.connect(self.window.update_frame)

        self.capture_thread.start()
        self.pose_thread.start()
        self.stream_thread.start()

    def stop_camera(self) -> None:
        """Dừng an toàn tất cả thread và giải phóng queue."""
        threads = [
            ("capture", self.capture_thread),
            ("pose", self.pose_thread),
            ("stream", self.stream_thread),
        ]

        for name, thread in threads:
            if thread is not None and thread.isRunning():
                thread.stop()
                if not thread.wait(5000):
                    print(f"[main] Cảnh báo: {name} thread không dừng kịp thời gian.")
                thread.deleteLater()

        self.capture_thread = None
        self.pose_thread = None
        self.stream_thread = None

        self.capture_queue.clear()
        self.stream_queue.clear()

    def release_model(self) -> None:
        """Giải phóng model khi thoát."""
        self.inferencer = None
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
        gc.collect()

    def run(self) -> int:
        """Chạy vòng lặp sự kiện PyQt5."""
        self.window.show()
        exit_code = QApplication.instance().exec_()

        self.stop_camera()
        self.robot.set_enabled(False)
        try:
            self.robot.release_all()
        except Exception:
            pass
        self.robot.shutdown()
        self.release_model()
        return exit_code


def main() -> None:
    # High DPI trên Windows
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)

    app = QApplication(sys.argv)

    try:
        pose_app = PoseApp()
        pose_app.init_model()
    except Exception as exc:
        QMessageBox.critical(
            None,
            "Khởi tạo thất bại",
            f"Không thể tải/khởi tạo model RTMW-L:\n\n{exc}",
        )
        sys.exit(1)

    sys.exit(pose_app.run())


if __name__ == "__main__":
    main()
