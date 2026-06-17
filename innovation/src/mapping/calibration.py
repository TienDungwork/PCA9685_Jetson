"""Map pose signals to servo angles (absolute or delta from sync zero)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Optional, Set, Union

from src.config_loader import get_config
from src.safety.limits import get_output_limits

PoseSignalValue = Union[float, bool, None]
PoseSignals = Dict[str, PoseSignalValue]


def gripper_servo_angle(closed: bool) -> float:
    """Open/closed targets — full CH_5 stroke from joints.yaml when enabled."""
    cfg = get_config()
    lo, hi = get_output_limits("CH_5")
    if cfg.gripper_full_stroke:
        return hi if closed else lo
    return cfg.gripper_angle_closed if closed else cfg.gripper_angle_open


@dataclass
class SyncCalibration:
    pose_ref: Dict[str, float]
    robot_ref: Dict[str, float]


def signal_key_for_joint(joint_name: str) -> Optional[str]:
    cfg = get_config().pose_to_servo.get(joint_name)
    if cfg is None:
        return None
    mode = cfg["mode"]
    if mode == "gripper_binary":
        return "grip_closed"
    if mode == "angle":
        return cfg["source"]
    return mode


def uses_absolute_mapping(joint_pose_cfg: dict) -> bool:
    if joint_pose_cfg.get("mode") == "gripper_binary":
        return True
    return bool(joint_pose_cfg.get("absolute", False))


def _absolute_target(
    current: float,
    joint_pose_cfg: dict,
    joint_name: str,
    joint_axis: Dict[str, Dict[str, float]],
) -> float:
    in_lo = float(joint_pose_cfg["input_min"])
    in_hi = float(joint_pose_cfg["input_max"])
    in_span = in_hi - in_lo
    out_lo, out_hi = get_output_limits(joint_name)
    out_span = out_hi - out_lo
    pose_in = max(in_lo, min(in_hi, float(current)))
    t = (pose_in - in_lo) / in_span
    if joint_pose_cfg.get("invert"):
        t = 1.0 - t
    axis = joint_axis.get(joint_name, {})
    sign = float(axis.get("sign", 1.0))
    if sign < 0:
        t = 1.0 - t
    gain = float(axis.get("gain", 1.0))
    if gain != 1.0:
        t = max(0.0, min(1.0, (t - 0.5) * gain + 0.5))
    target = out_lo + t * out_span
    return float(max(out_lo, min(out_hi, target)))


def pose_signals_to_robot_targets(
    signals: PoseSignals,
    cal: SyncCalibration,
    only_joints: Optional[Set[str]] = None,
) -> Optional[Dict[str, float]]:
    del cal
    cfg = get_config()
    targets: Dict[str, float] = {}
    for joint_name, joint_pose_cfg in cfg.pose_to_servo.items():
        if only_joints is not None and joint_name not in only_joints:
            continue
        if joint_pose_cfg.get("mode") == "gripper_binary":
            closed = signals.get("grip_closed")
            if closed is None:
                continue
            targets[joint_name] = gripper_servo_angle(bool(closed))
            continue
        sig = signal_key_for_joint(joint_name)
        current = signals.get(sig)
        if current is None or isinstance(current, bool):
            continue
        in_span = joint_pose_cfg["input_max"] - joint_pose_cfg["input_min"]
        if in_span <= 0:
            continue
        if uses_absolute_mapping(joint_pose_cfg):
            targets[joint_name] = _absolute_target(
                float(current), joint_pose_cfg, joint_name, cfg.joint_axis
            )
    return targets if targets else None
