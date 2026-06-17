"""Giao diện PyQt5: MainWindow hiển thị video realtime."""

from __future__ import annotations

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QImage, QPixmap
from PyQt5.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QStatusBar,
    QVBoxLayout,
    QWidget,
)


class MainWindow(QMainWindow):
    """Cửa sổ chính với video preview và nút điều khiển camera."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("RTMW-L Pose — Robot Arm Control")
        self.resize(960, 720)

        self._camera_running = False
        self._on_start_callback = None
        self._on_stop_callback = None
        self._on_robot_toggle = None
        self._on_robot_connect = None
        self._on_emergency_stop = None
        self._on_emergency_reset = None
        self._on_sync_zero = None

        self._build_ui()

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)

        self.video_label = QLabel("Nhấn 'Start Camera' để bắt đầu")
        self.video_label.setAlignment(Qt.AlignCenter)
        self.video_label.setMinimumSize(640, 480)
        self.video_label.setStyleSheet(
            "QLabel { background-color: #1e1e1e; color: #cccccc; font-size: 16px; }"
        )
        layout.addWidget(self.video_label, stretch=1)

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

        robot_layout = QHBoxLayout()
        self.chk_robot = QCheckBox("Điều khiển robot")
        self.chk_robot.setEnabled(False)
        self.chk_robot.toggled.connect(self._handle_robot_toggle)
        self.btn_connect_robot = QPushButton("Kết nối Jetson")
        self.btn_connect_robot.clicked.connect(self._handle_connect_robot)
        self.btn_estop = QPushButton("E-STOP")
        self.btn_estop.setStyleSheet("QPushButton { background-color: #c0392b; color: white; font-weight: bold; }")
        self.btn_estop.clicked.connect(self._handle_estop)
        self.btn_reset_estop = QPushButton("Reset E-STOP")
        self.btn_reset_estop.clicked.connect(self._handle_reset_estop)
        self.btn_sync_zero = QPushButton("Đồng bộ zero")
        self.btn_sync_zero.setEnabled(False)
        self.btn_sync_zero.setToolTip(
            "Chụp lại mốc zero: giữ tay khớp với robot rồi nhấn"
        )
        self.btn_sync_zero.clicked.connect(self._handle_sync_zero)
        self.lbl_robot = QLabel("Robot: chưa kết nối")
        robot_layout.addWidget(self.chk_robot)
        robot_layout.addWidget(self.btn_connect_robot)
        robot_layout.addWidget(self.btn_sync_zero)
        robot_layout.addWidget(self.btn_estop)
        robot_layout.addWidget(self.btn_reset_estop)
        robot_layout.addWidget(self.lbl_robot, stretch=1)
        layout.addLayout(robot_layout)

        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)
        self.status_bar.showMessage("Sẵn sàng")

    def set_callbacks(self, on_start, on_stop) -> None:
        """Gán callback start/stop từ main."""
        self._on_start_callback = on_start
        self._on_stop_callback = on_stop

    def set_robot_callbacks(
        self,
        on_connect,
        on_toggle,
        on_emergency_stop,
        on_emergency_reset,
        on_sync_zero=None,
    ) -> None:
        self._on_robot_connect = on_connect
        self._on_robot_toggle = on_toggle
        self._on_emergency_stop = on_emergency_stop
        self._on_emergency_reset = on_emergency_reset
        self._on_sync_zero = on_sync_zero

    def set_robot_connected(self, connected: bool, message: str = "") -> None:
        if connected:
            self.lbl_robot.setText(f"Robot: đã kết nối {message}".strip())
            self.chk_robot.setEnabled(True)
        else:
            self.lbl_robot.setText(message or "Robot: chưa kết nối")
            self.chk_robot.setEnabled(False)
            self.chk_robot.setChecked(False)
            self.btn_sync_zero.setEnabled(False)

    def set_robot_control_active(self, active: bool) -> None:
        self.btn_sync_zero.setEnabled(active)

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

    def _handle_sync_zero(self) -> None:
        if self._on_sync_zero:
            self._on_sync_zero()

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
        """Cập nhật QLabel với frame mới nhất."""
        if qimage.isNull():
            return

        pixmap = QPixmap.fromImage(qimage)
        scaled = pixmap.scaled(
            self.video_label.size(),
            Qt.KeepAspectRatio,
            Qt.SmoothTransformation,
        )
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
        hand_text = ""
        angle_text = f" | {' '.join(angle_parts)} deg" if angle_parts else ""

        robot_status = meta.get("robot_status")
        robot_text = ""
        if robot_status is not None:
            if robot_status.enabled and not robot_status.calibrated:
                robot_text = " | Robot: chờ đồng bộ zero"
            elif robot_status.enabled:
                applied = robot_status.last_applied
                if applied:
                    parts = [f"{k}:{v:.0f}" for k, v in sorted(applied.items())]
                    robot_text = f" | Robot ON [{', '.join(parts)}]"
                else:
                    robot_text = " | Robot ON"
            elif robot_status.emergency_stopped:
                robot_text = " | E-STOP ACTIVE"
            elif robot_status.last_error:
                robot_text = f" | Robot err: {robot_status.last_error[:40]}"

        self.status_bar.showMessage(
            f"FPS: {fps:.1f} | {device} | Nearest: {nearest}{robot_track}{angle_text}{robot_text} | Frame: {w}x{h}"
        )

    def is_camera_running(self) -> bool:
        return self._camera_running

    def closeEvent(self, event) -> None:
        """Dừng camera trước khi đóng cửa sổ."""
        if self._camera_running and self._on_stop_callback:
            self._on_stop_callback()
        super().closeEvent(event)
