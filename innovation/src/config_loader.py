"""Load YAML configuration for joints and pose mapping."""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import yaml

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RESOURCES_DIR = PROJECT_ROOT / "resources"
CONFIG_DIR = RESOURCES_DIR / "config"
DATA_DIR = RESOURCES_DIR / "data"
WEIGHTS_DIR = RESOURCES_DIR / "weights"


@dataclass(frozen=True)
class LayoutConfig:
    enabled: bool = False
    start_angle: Optional[float] = None
    done_angle: Optional[float] = None

    @property
    def min_angle(self) -> Optional[float]:
        if self.start_angle is None or self.done_angle is None:
            return None
        return min(self.start_angle, self.done_angle)

    @property
    def max_angle(self) -> Optional[float]:
        if self.start_angle is None or self.done_angle is None:
            return None
        return max(self.start_angle, self.done_angle)


@dataclass(frozen=True)
class JointConfig:
    name: str
    channel: int
    min_angle: float = 0.0
    max_angle: float = 180.0
    min_pulse: int = 500
    max_pulse: int = 2500
    actuation_range: int = 180
    speed_dps: float = 10.0
    layout: LayoutConfig = field(default_factory=LayoutConfig)


@dataclass
class HardwareConfig:
    bus: int = 1
    address: int = 0x40
    frequency: int = 50
    use_mock: bool = False


@dataclass(frozen=True)
class PresetPoseConfig:
    angles: Dict[str, float]
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class RobotPosesConfig:
    default_move_speed_dps: float
    startup_speed_dps: float
    step_delay_ms: int
    seed_start_from_pre_stop: bool
    joint_speed_dps: Dict[str, float]
    joint_speed_profile: Dict[str, list[dict]]
    start_pose_key: str
    pre_stop_pose_key: str
    start_button_label: str
    pre_stop_button_label: str
    poses: Dict[str, PresetPoseConfig]

    def get_pose(self, key: str) -> PresetPoseConfig | None:
        return self.poses.get(key)


def _parse_speed_profile(raw: dict | None) -> Dict[str, list[dict]]:
    if not isinstance(raw, dict):
        return {}
    out: Dict[str, list[dict]] = {}
    for name, segments in raw.items():
        if not isinstance(segments, list):
            continue
        clean: list[dict] = []
        for seg in segments:
            if not isinstance(seg, dict):
                continue
            try:
                frm = float(seg["from"])
                to = float(seg["to"])
                spd = float(seg["speed_dps"])
            except (KeyError, TypeError, ValueError):
                continue
            if spd <= 0:
                continue
            clean.append({"from": frm, "to": to, "speed_dps": spd})
        if clean:
            out[str(name)] = clean
    return out

@dataclass
class AppConfig:
    hardware: HardwareConfig
    joints: Dict[str, JointConfig]
    control_rate_hz: float
    smooth_alpha: float
    min_kpt_score: float
    hand_kpt_score: float
    camera_index: int
    queue_size: int
    camera_width: int
    camera_height: int
    camera_rotate: int
    camera_view: str
    deadzone_window_s: float
    deadzone_threshold_deg: float
    deadzone_per_signal: Dict[str, Dict[str, float]]
    gripper_angle_closed: float
    gripper_angle_open: float
    gripper_full_stroke: bool
    gripper_curl_closed: float
    gripper_curl_open: float
    gripper_thumb_closed_max: float
    gripper_thumb_open_min: float
    gripper_thumb_pinky_closed: float
    gripper_thumb_pinky_open: float
    joint_labels: Dict[str, str]
    joint_axis: Dict[str, Dict[str, float]]
    pose_to_servo: Dict[str, dict]
    mmpose_root: Path
    weights_dir: Path
    use_preset_robot_zero: bool
    pose_variant: str
    det_variant: str
    det_interval: int
    bbox_thr: float
    nms_thr: float
    use_fp16: bool
    cudnn_benchmark: bool
    robot_poses: RobotPosesConfig

    @property
    def joint_channels(self) -> list[str]:
        return list(self.joints.keys())


def _parse_layout(raw: dict | None) -> LayoutConfig:
    if not raw:
        return LayoutConfig()
    return LayoutConfig(
        enabled=bool(raw.get("enabled", False)),
        start_angle=raw.get("start_angle"),
        done_angle=raw.get("done_angle"),
    )


def _parse_joint(name: str, raw: dict) -> JointConfig:
    return JointConfig(
        name=name,
        channel=int(raw["channel"]),
        min_angle=float(raw.get("min_angle", 0)),
        max_angle=float(raw.get("max_angle", 180)),
        min_pulse=int(raw.get("min_pulse", 500)),
        max_pulse=int(raw.get("max_pulse", 2500)),
        actuation_range=int(raw.get("actuation_range", 180)),
        speed_dps=float(raw.get("speed_dps", 10.0)),
        layout=_parse_layout(raw.get("layout")),
    )


def _parse_robot_poses(doc: dict | None) -> RobotPosesConfig:
    doc = doc or {}
    movement = doc.get("movement", {})
    ui = doc.get("ui", {})
    raw_poses = doc.get("poses", {})
    poses: Dict[str, PresetPoseConfig] = {}
    for name, raw in raw_poses.items():
        angles = {str(k): float(v) for k, v in (raw.get("angles") or {}).items()}
        poses[name] = PresetPoseConfig(angles=angles, metadata=dict(raw.get("metadata") or {}))
    raw_joint_speed = movement.get("joint_speed_dps", {})
    joint_speed_dps = {
        str(k): float(v)
        for k, v in raw_joint_speed.items()
        if isinstance(v, (int, float)) and float(v) > 0
    }
    return RobotPosesConfig(
        default_move_speed_dps=float(movement.get("default_move_speed_dps", 15.0)),
        startup_speed_dps=float(movement.get("startup_speed_dps", 10.0)),
        step_delay_ms=int(movement.get("step_delay_ms", 0)),
        seed_start_from_pre_stop=bool(movement.get("seed_start_from_pre_stop", True)),
        joint_speed_dps=joint_speed_dps,
        joint_speed_profile=_parse_speed_profile(movement.get("joint_speed_profile")),
        start_pose_key=str(ui.get("start_pose_key", "start_pose")),
        pre_stop_pose_key=str(ui.get("pre_stop_pose_key", "pre_stop_pose")),
        start_button_label=str(ui.get("start_button_label", "Start Pose")),
        pre_stop_button_label=str(ui.get("pre_stop_button_label", "Pre Stop Pose")),
        poses=poses,
    )


def load_configs(
    joints_path: Path | None = None,
    pose_path: Path | None = None,
    robot_poses_path: Path | None = None,
) -> AppConfig:
    joints_path = joints_path or CONFIG_DIR / "joints.yaml"
    pose_path = pose_path or CONFIG_DIR / "pose_mapping.yaml"
    robot_poses_path = robot_poses_path or CONFIG_DIR / "robot_poses.yaml"

    with open(joints_path, encoding="utf-8") as f:
        joints_doc = yaml.safe_load(f) or {}
    with open(pose_path, encoding="utf-8") as f:
        pose_doc = yaml.safe_load(f) or {}
    robot_poses_doc: dict = {}
    if robot_poses_path.exists():
        with open(robot_poses_path, encoding="utf-8") as f:
            robot_poses_doc = yaml.safe_load(f) or {}

    hw_raw = joints_doc.get("hardware", {})
    hardware = HardwareConfig(
        bus=int(hw_raw.get("bus", 1)),
        address=int(hw_raw.get("address", 0x40)),
        frequency=int(hw_raw.get("frequency", 50)),
        use_mock=bool(hw_raw.get("use_mock", False)),
    )

    joints = {
        name: _parse_joint(name, raw)
        for name, raw in (joints_doc.get("joints") or {}).items()
    }

    control = pose_doc.get("control", {})
    deadzone = pose_doc.get("deadzone", {})
    raw_per_signal = deadzone.get("per_signal") or {}
    deadzone_per_signal: Dict[str, Dict[str, float]] = {}
    for sig_key, spec in raw_per_signal.items():
        if not isinstance(spec, dict):
            continue
        entry: Dict[str, float] = {}
        if "window_s" in spec:
            entry["window_s"] = float(spec["window_s"])
        if "threshold_deg" in spec:
            entry["threshold_deg"] = float(spec["threshold_deg"])
        if entry:
            deadzone_per_signal[str(sig_key)] = entry

    gripper = pose_doc.get("gripper", {})
    paths = pose_doc.get("paths", {})
    inference = pose_doc.get("inference", {})

    mmpose_rel = paths.get("mmpose_root", "docs/pose/_____duymmpose")
    weights_rel = paths.get("weights_dir", "resources/weights")

    return AppConfig(
        hardware=hardware,
        joints=joints,
        control_rate_hz=float(control.get("rate_hz", 15.0)),
        smooth_alpha=float(control.get("smooth_alpha", 0.4)),
        min_kpt_score=float(control.get("min_kpt_score", 0.5)),
        hand_kpt_score=float(control.get("hand_kpt_score", 0.35)),
        camera_index=int(control.get("camera_index", 0)),
        queue_size=int(control.get("queue_size", 2)),
        camera_width=int(control.get("camera_width", 640)),
        camera_height=int(control.get("camera_height", 480)),
        camera_rotate=int(control.get("camera_rotate", 0)),
        camera_view=str(control.get("camera_view", "frontal")),
        deadzone_window_s=float(deadzone.get("window_s", 0.5)),
        deadzone_threshold_deg=float(deadzone.get("threshold_deg", 5.0)),
        deadzone_per_signal=deadzone_per_signal,
        gripper_angle_closed=float(gripper.get("angle_closed", 119.0)),
        gripper_angle_open=float(gripper.get("angle_open", 80.0)),
        gripper_full_stroke=bool(gripper.get("full_stroke", True)),
        gripper_curl_closed=float(gripper.get("curl_closed", 0.52)),
        gripper_curl_open=float(gripper.get("curl_open", 0.62)),
        gripper_thumb_closed_max=float(gripper.get("thumb_closed_max", 100.0)),
        gripper_thumb_open_min=float(gripper.get("thumb_open_min", 120.0)),
        gripper_thumb_pinky_closed=float(gripper.get("thumb_pinky_closed", 0.42)),
        gripper_thumb_pinky_open=float(gripper.get("thumb_pinky_open", 0.62)),
        joint_labels=dict(pose_doc.get("joint_labels") or {}),
        joint_axis=dict(pose_doc.get("joint_axis") or {}),
        pose_to_servo=dict(pose_doc.get("pose_to_servo") or {}),
        mmpose_root=(PROJECT_ROOT / mmpose_rel).resolve(),
        weights_dir=(PROJECT_ROOT / weights_rel).resolve(),
        use_preset_robot_zero=bool(pose_doc.get("use_preset_robot_zero", False)),
        pose_variant=str(inference.get("pose_variant", "rtmw-m")),
        det_variant=str(inference.get("det_variant", "rtmdet-nano")),
        det_interval=max(1, int(inference.get("det_interval", 5))),
        bbox_thr=float(inference.get("bbox_thr", 0.3)),
        nms_thr=float(inference.get("nms_thr", 0.3)),
        use_fp16=bool(inference.get("use_fp16", True)),
        cudnn_benchmark=bool(inference.get("cudnn_benchmark", True)),
        robot_poses=_parse_robot_poses(robot_poses_doc),
    )


@lru_cache(maxsize=1)
def get_config() -> AppConfig:
    return load_configs()


def layout_as_dict(layout: LayoutConfig) -> dict | None:
    if layout.start_angle is None or layout.done_angle is None:
        return None
    lo = layout.min_angle
    hi = layout.max_angle
    return {
        "enabled": layout.enabled,
        "start_angle": layout.start_angle,
        "done_angle": layout.done_angle,
        "min_angle": lo,
        "max_angle": hi,
    }


def effective_limits(joint: JointConfig) -> Tuple[float, float]:
    if joint.layout.enabled and joint.layout.min_angle is not None:
        return float(joint.layout.min_angle), float(joint.layout.max_angle)
    return joint.min_angle, joint.max_angle
