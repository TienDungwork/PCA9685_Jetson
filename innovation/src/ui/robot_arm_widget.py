"""2D schematic robot arm preview for teleoperation UI."""

from __future__ import annotations

import math
from typing import Dict, Optional

from PyQt5.QtCore import QPointF, Qt
from PyQt5.QtGui import QColor, QFont, QPainter, QPen
from PyQt5.QtWidgets import QSizePolicy, QWidget

from src.config_loader import get_config
from src.safety.limits import all_joint_limits, get_output_limits
from src.ui.robot_arm_geometry import ArmGeometry, Point, compute_arm_geometry

JOINT_CHAIN = ("CH_0", "CH_1", "CH_2", "CH_3", "CH_4", "CH_5")

SEGMENT_COLORS = {
    "base": QColor(120, 120, 140),
    "CH_0": QColor(149, 165, 166),
    "CH_1": QColor(46, 204, 113),
    "CH_2": QColor(52, 152, 219),
    "CH_3": QColor(241, 196, 15),
    "CH_4": QColor(155, 89, 182),
    "CH_5": QColor(231, 76, 60),
}

JOINT_RADIUS = 5
REPAINT_ANGLE_THRESHOLD = 0.5


class RobotArmWidget(QWidget):
    """Side-view schematic of the 6-DOF arm driven by servo angles."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        cfg = get_config()
        self._labels = cfg.joint_labels
        self._limits = all_joint_limits()
        self._angles: Dict[str, Optional[float]] = {name: None for name in JOINT_CHAIN}
        self._enabled: Dict[str, bool] = {name: False for name in JOINT_CHAIN}
        self._draw_overrides: Dict[str, float] | None = None
        self._links_override: Dict[str, float] | None = None
        self.setMinimumSize(220, 300)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Expanding)
        self.setStyleSheet("background-color: #1e1e1e;")

    def set_pose(
        self,
        angles: Dict[str, float],
        *,
        enabled: Dict[str, bool] | None = None,
        force: bool = False,
    ) -> None:
        changed = force
        for name in JOINT_CHAIN:
            if name in angles:
                val = float(angles[name])
                prev = self._angles.get(name)
                if not force and prev is not None and abs(prev - val) < REPAINT_ANGLE_THRESHOLD:
                    continue
                if prev != val:
                    self._angles[name] = val
                    changed = True
        if enabled is not None:
            for name, on in enabled.items():
                if name in self._enabled and self._enabled[name] != on:
                    self._enabled[name] = on
                    changed = True
        if changed:
            self.update()

    def set_calibration_preview(
        self,
        servo_angles: Dict[str, float],
        draw_overrides: Dict[str, float],
        links: Dict[str, float] | None = None,
    ) -> None:
        self._draw_overrides = dict(draw_overrides)
        self._links_override = dict(links) if links else None
        self.set_pose(servo_angles, force=True)

    def clear_calibration_mode(self) -> None:
        had_override = self._draw_overrides is not None or self._links_override is not None
        self._draw_overrides = None
        self._links_override = None
        if had_override:
            self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.Antialiasing, True)
            painter.fillRect(self.rect(), QColor(30, 30, 30))

            w, h = self.width(), self.height()
            geom = compute_arm_geometry(
                self._angles,
                width=float(w),
                height=float(h),
                draw_overrides=self._draw_overrides,
                links_override=self._links_override,
            )

            def to_qt(pt: Point) -> QPointF:
                return QPointF(pt[0], h - pt[1])

            ground_qt = h - geom.ground_y
            painter.setPen(QPen(QColor(90, 90, 100), 2))
            painter.drawLine(0, int(ground_qt), int(w), int(ground_qt))

            base_w = w * 0.24
            base_h = h * 0.05
            painter.setBrush(SEGMENT_COLORS["base"])
            painter.setPen(QPen(QColor(70, 70, 80), 2))
            painter.drawRect(
                int(geom.base_center[0] - base_w / 2),
                int(ground_qt - base_h),
                int(base_w),
                int(base_h),
            )

            pedestal_color = SEGMENT_COLORS.get("CH_0", QColor(149, 165, 166))
            if not self._joint_active("CH_0"):
                pedestal_color = QColor(80, 80, 80)
            painter.setPen(QPen(pedestal_color, 6, Qt.SolidLine, Qt.RoundCap))
            painter.drawLine(to_qt(geom.base_center), to_qt(geom.shoulder))

            self._draw_segment(painter, to_qt(geom.shoulder), to_qt(geom.elbow), "CH_1")
            self._draw_segment(painter, to_qt(geom.elbow), to_qt(geom.wrist), "CH_2")
            self._draw_segment(painter, to_qt(geom.wrist), to_qt(geom.hand), "CH_3")
            self._draw_segment(painter, to_qt(geom.hand), to_qt(geom.gripper_left), "CH_5", width=3)
            self._draw_segment(painter, to_qt(geom.hand), to_qt(geom.gripper_right), "CH_5", width=3)

            for joint_name, pt in (
                ("CH_0", geom.base_center),
                ("CH_1", geom.shoulder),
                ("CH_2", geom.elbow),
                ("CH_3", geom.wrist),
                ("CH_4", geom.hand),
                ("CH_5", geom.hand),
            ):
                self._draw_joint(painter, to_qt(pt), joint_name)

            self._draw_base_yaw_arc(painter, to_qt(geom.shoulder), geom.base_yaw_deg, w)
            self._draw_labels(painter, w, h)
        finally:
            painter.end()

    def _joint_active(self, joint_name: str) -> bool:
        return self._enabled.get(joint_name, False)

    def _draw_segment(
        self,
        painter: QPainter,
        p1: QPointF,
        p2: QPointF,
        joint_name: str,
        *,
        width: int = 5,
    ) -> None:
        color = SEGMENT_COLORS.get(joint_name, QColor(200, 200, 200))
        if not self._joint_active(joint_name):
            color = QColor(80, 80, 80)
        painter.setPen(QPen(color, width, Qt.SolidLine, Qt.RoundCap))
        painter.drawLine(p1, p2)

    def _draw_joint(self, painter: QPainter, center: QPointF, joint_name: str) -> None:
        active = self._joint_active(joint_name)
        fill = QColor(255, 255, 255) if active else QColor(120, 120, 120)
        border = QColor(46, 204, 113) if active else QColor(70, 70, 70)
        painter.setPen(QPen(border, 2))
        painter.setBrush(fill)
        painter.drawEllipse(center, JOINT_RADIUS, JOINT_RADIUS)

    def _draw_base_yaw_arc(self, painter: QPainter, center: QPointF, yaw_deg: float, width: float) -> None:
        radius = width * 0.14
        rect_x = center.x() - radius
        rect_y = center.y() - radius
        ch0_color = SEGMENT_COLORS.get("CH_0", QColor(149, 165, 166))
        if not self._joint_active("CH_0"):
            ch0_color = QColor(80, 80, 80)
        painter.setPen(QPen(ch0_color, 2))
        painter.setBrush(Qt.NoBrush)
        painter.drawArc(int(rect_x), int(rect_y), int(radius * 2), int(radius * 2), 30 * 16, 120 * 16)
        tip = math.radians(90.0 - yaw_deg)
        tip_pt = QPointF(
            center.x() + radius * 0.75 * math.cos(tip),
            center.y() - radius * 0.75 * math.sin(tip),
        )
        painter.drawLine(center, tip_pt)

    def _draw_labels(self, painter: QPainter, width: float, height: float) -> None:
        del height
        painter.setFont(QFont("Sans", 8))
        y = 14
        for joint_name in JOINT_CHAIN:
            angle = self._angles.get(joint_name)
            label = self._labels.get(joint_name, joint_name)
            lo, hi = self._limits.get(joint_name, get_output_limits(joint_name))
            if angle is None:
                text = f"{joint_name} {label}: --"
                color = QColor(140, 140, 140)
            else:
                text = f"{joint_name} {label}: {angle:.0f}°"
                color = QColor(46, 204, 113) if self._joint_active(joint_name) else QColor(170, 170, 170)
            painter.setPen(color)
            painter.drawText(8, y, text)
            painter.setPen(QColor(90, 90, 90))
            painter.drawText(int(width) - 72, y, f"[{lo:.0f}-{hi:.0f}]")
            y += 14
