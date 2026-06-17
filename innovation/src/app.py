"""Application orchestrator — camera, pose, robot, UI."""

from __future__ import annotations

import gc
import sys
from pathlib import Path

import torch
from PyQt5.QtCore import Qt
from PyQt5.QtCore import QThread, pyqtSignal
from PyQt5.QtWidgets import QApplication, QMessageBox

from src.camera.capture import CaptureThread
from src.camera.frame_queue import LatestFrameQueue
from src.camera.stream import StreamThread
from src.config_loader import get_config
from src.hardware.factory import create_servo_backend
from src.pose.inference import create_inferencer, get_device
from src.pose.pose_thread import PoseThread
from src.robot.controller import RobotController
from src.ui.main_window import MainWindow


def _setup_mmpose_path() -> None:
    cfg = get_config()
    mmpose_root = cfg.mmpose_root
    if mmpose_root.exists() and str(mmpose_root) not in sys.path:
        sys.path.insert(0, str(mmpose_root))
    # Do not prepend docs/pose/_deps/mmcv — it ships mmcv 2.2.0 which conflicts with mmdet 3.3.
    # Use system/mim-installed mmcv (>=2.1,<2.2) instead.


class _PresetPoseThread(QThread):
    finished = pyqtSignal(bool, str)

    def __init__(self, robot: RobotController, pose_key: str) -> None:
        super().__init__()
        self._robot = robot
        self._pose_key = pose_key

    def run(self) -> None:
        self.finished.emit(*self._robot.apply_preset_pose(self._pose_key))


class PoseApp:
    def __init__(self) -> None:
        _setup_mmpose_path()
        cfg = get_config()
        self._camera_index = cfg.camera_index
        self._queue_size = cfg.queue_size

        self.device = get_device()
        self.inferencer = None

        self.capture_queue = LatestFrameQueue(maxsize=self._queue_size)
        self.stream_queue = LatestFrameQueue(maxsize=self._queue_size)

        self.capture_thread: CaptureThread | None = None
        self.pose_thread: PoseThread | None = None
        self.stream_thread: StreamThread | None = None
        self._preset_thread: _PresetPoseThread | None = None

        self.window = MainWindow()
        self.window.set_callbacks(self.start_camera, self.stop_camera)

        backend = create_servo_backend()
        self.robot = RobotController(backend)
        self.window.set_robot_callbacks(
            on_connect=self.connect_robot,
            on_toggle=self.toggle_robot_control,
            on_emergency_stop=self.emergency_stop,
            on_emergency_reset=self.emergency_reset,
        )
        self.window.set_joint_callbacks(
            on_joint_toggle=self.toggle_robot_joint,
            on_joints_select_all=self.select_all_robot_joints,
        )
        self.window.set_preset_callbacks(
            on_start_pose=self.apply_start_pose,
            on_pre_stop_pose=self.apply_pre_stop_pose,
        )
        self.window.set_calibration_callbacks(
            on_preview=self.on_calibration_preview,
            on_apply_pose=self.apply_pose_by_key,
            on_saved=self.on_calibration_saved,
        )

    def on_calibration_preview(
        self,
        servo_angles: dict,
        draw_overrides: dict,
        links: dict,
    ) -> None:
        if self.robot.status.enabled:
            return
        self.window.robot_arm_widget.set_calibration_preview(servo_angles, draw_overrides, links)

    def apply_pose_by_key(self, pose_key: str) -> None:
        self._apply_preset_pose(pose_key)

    def on_calibration_saved(self, pose_key: str) -> None:
        self.window.show_calibration_saved(pose_key)

    def apply_start_pose(self) -> None:
        cfg = get_config()
        self._apply_preset_pose(cfg.robot_poses.start_pose_key)

    def apply_pre_stop_pose(self) -> None:
        cfg = get_config()
        self._apply_preset_pose(cfg.robot_poses.pre_stop_pose_key)

    def _apply_preset_pose(self, pose_key: str) -> None:
        if not self.robot.status.connected:
            QMessageBox.warning(self.window, "Pose", "Hãy kết nối servo trước.")
            return
        if self._preset_thread is not None and self._preset_thread.isRunning():
            return
        cfg = get_config()
        preset = cfg.robot_poses.get_pose(pose_key)
        if preset is not None and preset.angles:
            self.window.update_robot_preview(preset.angles, force=True)
        self.window.set_preset_busy(True)
        self.window.status_bar.showMessage(f"Đang chuyển {pose_key}...")
        self._preset_thread = _PresetPoseThread(self.robot, pose_key)
        self._preset_thread.finished.connect(self._on_preset_pose_finished)
        self._preset_thread.start()

    def _on_preset_pose_finished(self, ok: bool, message: str) -> None:
        self.window.set_preset_busy(False)
        if ok:
            self.window.status_bar.showMessage(message)
            if self.robot.status.last_applied:
                self.window.update_robot_preview(self.robot.status.last_applied, force=True)
            cfg = get_config()
            for key in (cfg.robot_poses.start_pose_key, cfg.robot_poses.pre_stop_pose_key):
                self.window.calibration_panel.reload_after_external_pose(key)
        else:
            QMessageBox.warning(self.window, "Pose", message)

    def init_model(self) -> None:
        cfg = get_config()
        from src.pose.inference import get_device_label

        label = get_device_label(self.device)
        fp16 = cfg.use_fp16 and self.device.type == "cuda"
        print(
            f"[app] Inference device: {label} | pose={cfg.pose_variant} "
            f"det_fp16={fp16} pose_fp32=True"
        )
        if self.device.type != "cuda":
            print("[app] WARNING: CUDA unavailable — inference on CPU will be slow and stutter.")
        self.inferencer = create_inferencer(self.device)
        self.window.setWindowTitle(
            f"Robot Arm — Camera Teleoperation [{label}{', det-FP16' if fp16 else ''}]"
        )
        print("[app] Pose model ready.")

    def connect_robot(self) -> None:
        ok = self.robot.connect()
        if ok:
            self.window.set_robot_connected(True, "(PCA9685)")
            joints = self.robot.backend.get_joints().get("joints", {})
            angles = {
                name: data["angle"]
                for name, data in joints.items()
                if data.get("angle") is not None
            }
            if angles:
                self.window.update_robot_preview(angles)
            QMessageBox.information(self.window, "Servo", "Đã khởi tạo điều khiển servo trực tiếp.")
        else:
            self.window.set_robot_connected(False, f"Lỗi — {self.robot.status.last_error}")
            QMessageBox.warning(self.window, "Servo", self.robot.status.last_error)

    def toggle_robot_control(self, enabled: bool) -> None:
        if enabled and not self.robot.status.connected:
            self.window.chk_robot.setChecked(False)
            QMessageBox.warning(self.window, "Robot", "Hãy kết nối servo trước.")
            return
        if enabled:
            cfg = get_config()
            if cfg.camera_view == "side":
                pose_hint = (
                    "1. Tích các khớp muốn điều khiển.\n"
                    "2. Cam nhìn ngang: đứng nghiêng, lộ vai phải về camera.\n"
                    "3. Cánh tay phải giơ ngang, song song màn hình."
                )
            else:
                pose_hint = (
                    "1. Tích các khớp muốn điều khiển.\n"
                    "2. Giữ tay phải trong tầm nhìn camera."
                )
            QMessageBox.information(self.window, "Điều khiển robot", pose_hint)
        self.robot.set_enabled(enabled)
        self.window.set_robot_control_active(enabled and self.robot.status.enabled)

    def toggle_robot_joint(self, joint_name: str, enabled: bool) -> None:
        self.robot.set_joint_enabled(joint_name, enabled)

    def select_all_robot_joints(self, select_all: bool) -> None:
        self.robot.set_all_joints_enabled(select_all)

    def emergency_stop(self) -> None:
        self.robot.emergency_stop()
        self.window.chk_robot.setChecked(False)
        self.window.set_robot_control_active(False)
        QMessageBox.warning(self.window, "E-STOP", "Đã kích hoạt emergency stop.")

    def emergency_reset(self) -> None:
        self.robot.emergency_reset()
        if self.robot.status.emergency_stopped:
            QMessageBox.warning(self.window, "E-STOP", "Emergency stop vẫn active.")
        else:
            QMessageBox.information(self.window, "E-STOP", "Đã reset emergency stop.")

    def start_camera(self) -> None:
        if self.inferencer is None:
            QMessageBox.critical(self.window, "Lỗi", "Model chưa khởi tạo.")
            return
        self.stop_camera()
        self.capture_queue.clear()
        self.stream_queue.clear()
        self.capture_thread = CaptureThread(self._camera_index, self.capture_queue)
        self.pose_thread = PoseThread(
            self.capture_queue,
            self.stream_queue,
            self.inferencer,
            self.device,
            robot_controller=self.robot,
        )
        self.stream_thread = StreamThread(self.stream_queue)
        self.stream_thread.frame_ready.connect(self.window.update_frame)
        self.capture_thread.start()
        self.pose_thread.start()
        self.stream_thread.start()

    def stop_camera(self) -> None:
        for name, thread in (
            ("capture", self.capture_thread),
            ("pose", self.pose_thread),
            ("stream", self.stream_thread),
        ):
            if thread is not None and thread.isRunning():
                thread.stop()
                thread.wait(5000)
                thread.deleteLater()
        self.capture_thread = None
        self.pose_thread = None
        self.stream_thread = None
        self.capture_queue.clear()
        self.stream_queue.clear()

    def release_model(self) -> None:
        self.inferencer = None
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
        gc.collect()

    def run(self) -> int:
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
