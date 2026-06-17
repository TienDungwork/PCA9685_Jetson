"""PyQt5 main window."""

from __future__ import annotations

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QImage, QPixmap
from PyQt5.QtWidgets import (
    QCheckBox,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QStatusBar,
    QVBoxLayout,
    QWidget,
)

from src.config_loader import get_config
from src.safety.limits import all_joint_limits
from src.ui.calibration_panel import CalibrationPanel
from src.ui.robot_arm_widget import RobotArmWidget


class MainWindow(QMainWindow):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Robot Arm — Camera Teleoperation")
        self.resize(1120, 820)
        cfg = get_config()
        self._joint_channels = cfg.joint_channels
        self._joint_labels = cfg.joint_labels
        self._preset_cfg = cfg.robot_poses

        self._camera_running = False
        self._on_start_callback = None
        self._on_stop_callback = None
        self._on_robot_toggle = None
        self._on_robot_connect = None
        self._on_emergency_stop = None
        self._on_emergency_reset = None
        self._on_joint_toggle = None
        self._on_joints_select_all = None
        self._on_start_pose = None
        self._on_pre_stop_pose = None
        self._servo_connected = False
        self._preset_busy = False
        self._joint_checkboxes: dict[str, QCheckBox] = {}
        self._updating_joint_checks = False
        self._joint_limits = all_joint_limits()
        self._build_ui()

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)

        preview_row = QHBoxLayout()
        self.video_label = QLabel("Nhấn 'Start Camera' để bắt đầu")
        self.video_label.setAlignment(Qt.AlignCenter)
        self.video_label.setMinimumSize(640, 480)
        self.video_label.setStyleSheet("QLabel { background-color: #1e1e1e; color: #cccccc; font-size: 16px; }")
        preview_row.addWidget(self.video_label, stretch=3)

        self.robot_arm_widget = RobotArmWidget()
        self.robot_arm_widget.set_pose(self._default_preview_angles())
        preview_row.addWidget(self.robot_arm_widget, stretch=1)
        layout.addLayout(preview_row, stretch=1)

        btn_layout = QHBoxLayout()
        self.btn_start = QPushButton("Start Camera")
        self.btn_stop = QPushButton("Stop Camera")
        self.btn_exit = QPushButton("Exit")
        self.btn_stop.setEnabled(False)
        self.btn_start.clicked.connect(self._handle_start)
        self.btn_stop.clicked.connect(self._handle_stop)
        self.btn_exit.clicked.connect(self.close)
        btn_layout.addWidget(self.btn_start)
        btn_layout.addWidget(self.btn_stop)
        btn_layout.addWidget(self.btn_exit)
        layout.addLayout(btn_layout)

        pose_btn_layout = QHBoxLayout()
        self.btn_start_pose = QPushButton(self._preset_cfg.start_button_label)
        self.btn_pre_stop_pose = QPushButton(self._preset_cfg.pre_stop_button_label)
        self.btn_start_pose.setEnabled(False)
        self.btn_pre_stop_pose.setEnabled(False)
        self.btn_start_pose.clicked.connect(self._handle_start_pose)
        self.btn_pre_stop_pose.clicked.connect(self._handle_pre_stop_pose)
        pose_btn_layout.addWidget(self.btn_start_pose)
        pose_btn_layout.addWidget(self.btn_pre_stop_pose)
        pose_btn_layout.addStretch(1)
        layout.addLayout(pose_btn_layout)

        robot_layout = QHBoxLayout()
        self.chk_robot = QCheckBox("Điều khiển robot")
        self.chk_robot.setEnabled(False)
        self.chk_robot.toggled.connect(self._handle_robot_toggle)
        self.btn_connect_robot = QPushButton("Kết nối servo")
        self.btn_connect_robot.clicked.connect(self._handle_connect_robot)
        self.btn_estop = QPushButton("E-STOP")
        self.btn_estop.setStyleSheet("QPushButton { background-color: #c0392b; color: white; font-weight: bold; }")
        self.btn_estop.clicked.connect(self._handle_estop)
        self.btn_reset_estop = QPushButton("Reset E-STOP")
        self.btn_reset_estop.clicked.connect(self._handle_reset_estop)
        self.lbl_robot = QLabel("Servo: chưa kết nối")
        robot_layout.addWidget(self.chk_robot)
        robot_layout.addWidget(self.btn_connect_robot)
        robot_layout.addWidget(self.btn_estop)
        robot_layout.addWidget(self.btn_reset_estop)
        robot_layout.addWidget(self.lbl_robot, stretch=1)
        layout.addLayout(robot_layout)

        joint_group = QGroupBox("Khớp điều khiển")
        joint_group.setEnabled(False)
        self._joint_group = joint_group
        joint_outer = QHBoxLayout(joint_group)
        joints_row = QHBoxLayout()
        for ch in self._joint_channels:
            label = self._joint_labels.get(ch, ch)
            chk = QCheckBox(f"{ch} {label}")
            chk.setEnabled(False)
            chk.toggled.connect(lambda checked, name=ch: self._handle_joint_toggle(name, checked))
            self._joint_checkboxes[ch] = chk
            joints_row.addWidget(chk)
        joint_outer.addLayout(joints_row)
        select_row = QHBoxLayout()
        self.btn_joints_all = QPushButton("Bật tất cả")
        self.btn_joints_none = QPushButton("Tắt tất cả")
        self.btn_joints_all.setEnabled(False)
        self.btn_joints_none.setEnabled(False)
        self.btn_joints_all.clicked.connect(lambda: self._handle_joints_select_all(True))
        self.btn_joints_none.clicked.connect(lambda: self._handle_joints_select_all(False))
        select_row.addWidget(self.btn_joints_all)
        select_row.addWidget(self.btn_joints_none)
        select_row.addStretch(1)
        joint_outer.addLayout(select_row)
        layout.addWidget(joint_group)

        self.calibration_panel = CalibrationPanel()
        self.calibration_panel.setEnabled(False)
        layout.addWidget(self.calibration_panel)

        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)
        self.status_bar.showMessage("Sẵn sàng")

    def _default_preview_angles(self) -> dict[str, float]:
        return {
            name: (lo + hi) / 2.0
            for name, (lo, hi) in self._joint_limits.items()
        }

    def set_calibration_callbacks(self, on_preview, on_apply_pose, on_saved=None) -> None:
        self.calibration_panel.set_callbacks(on_preview, on_apply_pose, on_saved)

    def show_calibration_saved(self, pose_key: str) -> None:
        self.status_bar.showMessage(f"Đã lưu hiệu chuẩn schematic cho {pose_key}")

    def set_callbacks(self, on_start, on_stop) -> None:
        self._on_start_callback = on_start
        self._on_stop_callback = on_stop

    def set_preset_callbacks(self, on_start_pose, on_pre_stop_pose) -> None:
        self._on_start_pose = on_start_pose
        self._on_pre_stop_pose = on_pre_stop_pose

    def set_preset_buttons_enabled(self, enabled: bool) -> None:
        self._servo_connected = enabled
        active = enabled and not self._preset_busy
        self.btn_start_pose.setEnabled(active)
        self.btn_pre_stop_pose.setEnabled(active)

    def set_preset_busy(self, busy: bool) -> None:
        self._preset_busy = busy
        self.set_preset_buttons_enabled(self._servo_connected)

    def _handle_start_pose(self) -> None:
        if self._on_start_pose:
            self._on_start_pose()

    def _handle_pre_stop_pose(self) -> None:
        if self._on_pre_stop_pose:
            self._on_pre_stop_pose()

    def set_robot_callbacks(self, on_connect, on_toggle, on_emergency_stop, on_emergency_reset) -> None:
        self._on_robot_connect = on_connect
        self._on_robot_toggle = on_toggle
        self._on_emergency_stop = on_emergency_stop
        self._on_emergency_reset = on_emergency_reset

    def set_joint_callbacks(self, on_joint_toggle, on_joints_select_all) -> None:
        self._on_joint_toggle = on_joint_toggle
        self._on_joints_select_all = on_joints_select_all

    def set_robot_connected(self, connected: bool, message: str = "") -> None:
        if connected:
            self.lbl_robot.setText(f"Servo: đã kết nối {message}".strip())
            self.chk_robot.setEnabled(True)
            self._joint_group.setEnabled(True)
            self.set_preset_buttons_enabled(True)
            self.calibration_panel.set_enabled(True)
        else:
            self.lbl_robot.setText(message or "Servo: chưa kết nối")
            self.chk_robot.setEnabled(False)
            self.chk_robot.setChecked(False)
            self._set_joint_controls_enabled(False)
            self.set_preset_buttons_enabled(False)
            self.calibration_panel.set_enabled(False)
            for chk in self._joint_checkboxes.values():
                chk.setChecked(False)
            self.robot_arm_widget.set_pose(self._default_preview_angles())

    def update_robot_preview(
        self,
        angles: dict[str, float] | None,
        *,
        enabled: dict[str, bool] | None = None,
        force: bool = False,
    ) -> None:
        if not angles:
            return
        self.robot_arm_widget.clear_calibration_mode()
        self.robot_arm_widget.set_pose(angles, enabled=enabled, force=force)

    @staticmethod
    def _merge_preview_angles(robot_status) -> dict[str, float]:
        """Live teleop: prefer targets (mới hơn); preset/idle: dùng applied."""
        if robot_status is None:
            return {}
        applied = dict(robot_status.last_applied or {})
        targets = dict(robot_status.last_targets or {})
        if robot_status.enabled and targets:
            merged = applied
            merged.update(targets)
            return merged
        return applied or targets

    def _set_joint_controls_enabled(self, enabled: bool) -> None:
        for chk in self._joint_checkboxes.values():
            chk.setEnabled(enabled)
        self.btn_joints_all.setEnabled(enabled)
        self.btn_joints_none.setEnabled(enabled)

    def set_robot_control_active(self, active: bool) -> None:
        self._set_joint_controls_enabled(active)

    def _handle_connect_robot(self) -> None:
        if self._on_robot_connect:
            self._on_robot_connect()

    def _handle_robot_toggle(self, checked: bool) -> None:
        if self._on_robot_toggle:
            self._on_robot_toggle(checked)

    def _handle_estop(self) -> None:
        if self._on_emergency_stop:
            self._on_emergency_stop()

    def _handle_reset_estop(self) -> None:
        if self._on_emergency_reset:
            self._on_emergency_reset()

    def _handle_joint_toggle(self, joint_name: str, checked: bool) -> None:
        if self._updating_joint_checks or not self._on_joint_toggle:
            return
        self._on_joint_toggle(joint_name, checked)

    def _handle_joints_select_all(self, select_all: bool) -> None:
        if not self._on_joints_select_all:
            return
        self._updating_joint_checks = True
        for chk in self._joint_checkboxes.values():
            chk.setChecked(select_all)
        self._updating_joint_checks = False
        self._on_joints_select_all(select_all)

    def get_enabled_joint_names(self) -> list[str]:
        return [name for name, chk in self._joint_checkboxes.items() if chk.isChecked()]

    def _handle_start(self) -> None:
        if self._camera_running:
            return
        if self._on_start_callback:
            self._on_start_callback()
        self._camera_running = True
        self.btn_start.setEnabled(False)
        self.btn_stop.setEnabled(True)
        self.status_bar.showMessage("Camera đang chạy...")

    def _handle_stop(self) -> None:
        if not self._camera_running:
            return
        if self._on_stop_callback:
            self._on_stop_callback()
        self._camera_running = False
        self.btn_start.setEnabled(True)
        self.btn_stop.setEnabled(False)
        self.status_bar.showMessage("Camera đã dừng")

    def update_frame(self, qimage: QImage, meta: dict) -> None:
        if qimage.isNull():
            return
        pixmap = QPixmap.fromImage(qimage)
        scaled = pixmap.scaled(self.video_label.size(), Qt.KeepAspectRatio, Qt.FastTransformation)
        self.video_label.setPixmap(scaled)
        fps = meta.get("fps", 0.0)
        persons = meta.get("person_count", 0)
        device = meta.get("device_label", "CPU")
        w = meta.get("frame_width", 0)
        h = meta.get("frame_height", 0)
        nearest = "yes" if persons > 0 else "no"
        joint_angles = meta.get("joint_angles") or {}
        active_arm = meta.get("active_arm")
        angle_parts = []
        robot_track = " | Robot:R" if active_arm == "right" else ""
        for joint, label in (("shoulder", "Sh"), ("elbow", "El"), ("wrist", "Wr"), ("thumb", "Th")):
            side = joint_angles.get(joint, {})
            if side.get("L") is not None or side.get("R") is not None:
                l_s = f"{side['L']:.0f}" if side.get("L") is not None else "--"
                r_s = f"{side['R']:.0f}" if side.get("R") is not None else "--"
                angle_parts.append(f"{label}:{l_s}/{r_s}")
        angle_text = f" | {' '.join(angle_parts)} deg" if angle_parts else ""
        robot_status = meta.get("robot_status")
        if robot_status is not None:
            preview_angles = self._merge_preview_angles(robot_status)
            if preview_angles:
                enabled = {name: name in self.get_enabled_joint_names() for name in self._joint_channels}
                self.update_robot_preview(preview_angles, enabled=enabled, force=True)
        robot_text = ""
        if robot_status is not None:
            if robot_status.enabled and not self.get_enabled_joint_names():
                robot_text = " | Robot: tích khớp để điều khiển"
            elif robot_status.enabled and robot_status.last_error:
                robot_text = f" | Robot: {robot_status.last_error[:50]}"
            elif robot_status.enabled and robot_status.last_applied:
                active = self.get_enabled_joint_names()
                parts = [f"{k}:{v:.0f}" for k, v in sorted(robot_status.last_applied.items())]
                robot_text = f" | Robot ON [{','.join(active)}] [{', '.join(parts)}]"
            elif robot_status.emergency_stopped:
                robot_text = " | E-STOP ACTIVE"
            elif robot_status.last_error:
                robot_text = f" | Robot err: {robot_status.last_error[:40]}"
        self.status_bar.showMessage(
            f"FPS: {fps:.1f} | {device} | Nearest: {nearest}{robot_track}{angle_text}{robot_text} | {w}x{h}"
        )

    def closeEvent(self, event) -> None:
        if self._camera_running and self._on_stop_callback:
            self._on_stop_callback()
        super().closeEvent(event)
