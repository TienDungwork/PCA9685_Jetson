"""Interactive schematic calibration — tune draw angles per preset pose."""

from __future__ import annotations

from typing import Callable, Dict

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QComboBox,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
)

from src.config_loader import get_config
from src.ui.arm_calibration_store import (
    DRAW_SLIDER_RANGE,
    get_anchor_draw,
    get_anchor_servo,
    get_links,
    preset_pose_keys,
    preset_servo_angles,
    set_anchor,
    set_links,
    sync_yaml_endpoints_from_anchors,
)

JOINT_CHAIN = ("CH_0", "CH_1", "CH_2", "CH_3", "CH_4", "CH_5")
_SLIDER_STEPS = 1000


class CalibrationPanel(QGroupBox):
  """Sliders to match schematic with the physical arm at start / pre-stop poses."""

  def __init__(self, parent=None) -> None:
    super().__init__("Hiệu chuẩn schematic", parent)
    cfg = get_config()
    self._labels = cfg.joint_labels
    self._pose_keys = preset_pose_keys()
    self._on_preview = None
    self._on_apply_pose = None
    self._on_saved = None
    self._sliders: Dict[str, QSlider] = {}
    self._value_labels: Dict[str, QLabel] = {}
    self._servo_labels: Dict[str, QLabel] = {}
    self._draw_values: Dict[str, float] = {}
    self._updating = False
    self._build_ui()
    if self._pose_keys:
      self._load_pose(self._pose_keys[0])

  def _build_ui(self) -> None:
    outer = QVBoxLayout(self)

    row = QHBoxLayout()
    row.addWidget(QLabel("Pose:"))
    self.pose_combo = QComboBox()
    for key in self._pose_keys:
      self.pose_combo.addItem(key, key)
    self.pose_combo.currentIndexChanged.connect(self._on_pose_changed)
    row.addWidget(self.pose_combo, stretch=1)
    self.btn_apply_pose = QPushButton("Đưa robot tới pose này")
    self.btn_apply_pose.clicked.connect(self._handle_apply_pose)
    row.addWidget(self.btn_apply_pose)
    outer.addLayout(row)

    hint = QLabel(
      "Kéo slider: CH_2/CH_3 âm = gập sâu, dương = duỗi/ngửa. CH_4 = xoay cổ tay. Lưu sau khi khớp robot thật."
    )
    hint.setWordWrap(True)
    hint.setStyleSheet("color: #aaaaaa; font-size: 11px;")
    outer.addWidget(hint)

    grid = QGridLayout()
    for row_idx, joint in enumerate(JOINT_CHAIN):
      label = self._labels.get(joint, joint)
      grid.addWidget(QLabel(f"{joint} {label}"), row_idx, 0)
      servo_lbl = QLabel("servo: --")
      servo_lbl.setStyleSheet("color: #888; font-size: 10px;")
      self._servo_labels[joint] = servo_lbl
      grid.addWidget(servo_lbl, row_idx, 1)
      lo, hi = DRAW_SLIDER_RANGE[joint]
      slider = QSlider(Qt.Horizontal)
      slider.setMinimum(0)
      slider.setMaximum(_SLIDER_STEPS)
      slider.valueChanged.connect(lambda _v, j=joint: self._on_slider_moved(j))
      self._sliders[joint] = slider
      grid.addWidget(slider, row_idx, 2)
      val_lbl = QLabel("--")
      val_lbl.setMinimumWidth(52)
      self._value_labels[joint] = val_lbl
      grid.addWidget(val_lbl, row_idx, 3)
    outer.addLayout(grid)

    link_row = QHBoxLayout()
    link_row.addWidget(QLabel("Tỷ lệ cánh tay:"))
    self._link_sliders: Dict[str, QSlider] = {}
    links = get_links()
    for name, default in (
        ("pedestal", links.get("pedestal", 0.20)),
        ("upper_arm", links.get("upper_arm", 0.28)),
        ("forearm", links.get("forearm", 0.22)),
    ):
      s = QSlider(Qt.Horizontal)
      s.setMaximum(500)
      s.setValue(int(default * 500))
      s.setMaximumWidth(80)
      s.valueChanged.connect(self._on_link_changed)
      self._link_sliders[name] = s
      link_row.addWidget(QLabel(name[:4]))
      link_row.addWidget(s)
    link_row.addStretch(1)
    outer.addLayout(link_row)

    btn_row = QHBoxLayout()
    self.btn_save = QPushButton("Lưu hiệu chuẩn")
    self.btn_save.clicked.connect(self._handle_save)
    btn_row.addWidget(self.btn_save)
    btn_row.addStretch(1)
    outer.addLayout(btn_row)

  def set_callbacks(self, on_preview, on_apply_pose, on_saved=None) -> None:
    self._on_preview = on_preview
    self._on_apply_pose = on_apply_pose
    self._on_saved = on_saved

  def set_enabled(self, enabled: bool) -> None:
    self.setEnabled(enabled)
    self.btn_apply_pose.setEnabled(enabled)

  def current_pose_key(self) -> str:
    return str(self.pose_combo.currentData())

  def _slider_to_draw(self, joint: str, slider_val: int) -> float:
    lo, hi = DRAW_SLIDER_RANGE[joint]
    return lo + (slider_val / _SLIDER_STEPS) * (hi - lo)

  def _draw_to_slider(self, joint: str, draw: float) -> int:
    lo, hi = DRAW_SLIDER_RANGE[joint]
    if hi <= lo:
      return _SLIDER_STEPS // 2
    t = max(0.0, min(1.0, (draw - lo) / (hi - lo)))
    return int(round(t * _SLIDER_STEPS))

  def _load_pose(self, pose_key: str) -> None:
    self._updating = True
    servo_map = {}
    for joint in JOINT_CHAIN:
      servo = get_anchor_servo(pose_key, joint)
      if servo is None:
        servo = preset_servo_angles(pose_key).get(joint)
      if servo is not None:
        servo_map[joint] = servo
        self._servo_labels[joint].setText(f"servo: {servo:.0f}°")
      draw = get_anchor_draw(pose_key, joint)
      if draw is None:
        from src.ui.arm_calibration_store import servo_to_draw_calibrated

        draw = servo_to_draw_calibrated(joint, servo)
      self._draw_values[joint] = float(draw)
      self._sliders[joint].setValue(self._draw_to_slider(joint, float(draw)))
      self._value_labels[joint].setText(self._format_draw(joint, float(draw)))
    self._updating = False
    self._emit_preview(servo_map)

  def _format_draw(self, joint: str, draw: float) -> str:
    if joint == "CH_5":
      return f"{draw:.2f}"
    return f"{draw:.0f}°"

  def _on_pose_changed(self, _index: int) -> None:
    if self._updating:
      return
    self._load_pose(self.current_pose_key())

  def _on_slider_moved(self, joint: str) -> None:
    if self._updating:
      return
    draw = self._slider_to_draw(joint, self._sliders[joint].value())
    self._draw_values[joint] = draw
    self._value_labels[joint].setText(self._format_draw(joint, draw))
    pose_key = self.current_pose_key()
    servo_map = {j: get_anchor_servo(pose_key, j) or preset_servo_angles(pose_key).get(j) for j in JOINT_CHAIN}
    servo_map = {k: float(v) for k, v in servo_map.items() if v is not None}
    self._emit_preview(servo_map)

  def _on_link_changed(self, _val: int) -> None:
    if self._updating:
      return
    pose_key = self.current_pose_key()
    servo_map = {j: get_anchor_servo(pose_key, j) or preset_servo_angles(pose_key).get(j) for j in JOINT_CHAIN}
    servo_map = {k: float(v) for k, v in servo_map.items() if v is not None}
    self._emit_preview(servo_map)

  def _current_links(self) -> Dict[str, float]:
    return {name: s.value() / 500.0 for name, s in self._link_sliders.items()}

  def _emit_preview(self, servo_map: Dict[str, float]) -> None:
    if self._on_preview:
      self._on_preview(servo_map, dict(self._draw_values), self._current_links())

  def _handle_apply_pose(self) -> None:
    if self._on_apply_pose:
      self._on_apply_pose(self.current_pose_key())

  def _handle_save(self) -> None:
    pose_key = self.current_pose_key()
    servo_map = {}
    for joint in JOINT_CHAIN:
      s = get_anchor_servo(pose_key, joint)
      if s is None:
        s = preset_servo_angles(pose_key).get(joint)
      if s is not None:
        servo_map[joint] = float(s)
    set_anchor(pose_key, servo_map, dict(self._draw_values))
    set_links(self._current_links())
    sync_yaml_endpoints_from_anchors()
    if self._on_saved:
      self._on_saved(pose_key)
    self._emit_preview(servo_map)

  def reload_after_external_pose(self, pose_key: str | None = None) -> None:
    key = pose_key or self.current_pose_key()
    idx = self.pose_combo.findData(key)
    if idx >= 0:
      self.pose_combo.setCurrentIndex(idx)
    self._load_pose(key)
