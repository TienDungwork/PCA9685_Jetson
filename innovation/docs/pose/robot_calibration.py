"""Đồng bộ mốc zero: pose camera ↔ góc servo robot tại cùng tư thế vật lý."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Optional, Union

PoseSignalValue = Union[float, bool, None]
PoseSignals = Dict[str, PoseSignalValue]

from robot_config import (
    GRIPPER_ANGLE_CLOSED,
    GRIPPER_ANGLE_OPEN,
    JOINT_AXIS,
    POSE_TO_SERVO,
    SYNC_ZERO_POSE,
    SYNC_ZERO_ROBOT,
    USE_PRESET_ROBOT_ZERO,
)
from robot_limits import get_output_limits

# Tư thế gợi ý khi auto-calibrate (tay duỗi phía trước, cổ tay hạ 45°)
GUIDE_POSE: Dict[str, float] = dict(SYNC_ZERO_POSE)

GUIDE_TOLERANCE: Dict[str, float] = {
    "upper_arm_yaw": 30.0,
    "shoulder_angle": 25.0,
    "elbow_angle": 25.0,
    "wrist_angle": 25.0,
    "hand_rotation": 50.0,
    "thumb_angle": 40.0,
}

_SIGNAL_BY_MODE = {
    "upper_arm_yaw": "upper_arm_yaw",
    "hand_rotation": "hand_rotation",
    "angle": None,
}


@dataclass
class SyncCalibration:
    """Mốc zero ghép cặp: góc pose lúc calibrate ↔ góc servo robot cùng lúc."""

    pose_ref: Dict[str, float]
    robot_ref: Dict[str, float]


def _signal_key(joint_name: str, cfg: dict) -> Optional[str]:
    mode = cfg["mode"]
    if mode == "gripper_binary":
        return "grip_closed"
    if mode == "angle":
        return cfg["source"]
    return mode


def get_sync_robot_ref() -> Dict[str, float]:
    """Góc robot tại mốc zero đã căn (tay duỗi phía trước)."""
    return dict(SYNC_ZERO_ROBOT)


def is_pose_ready_for_sync(signals: Dict[str, Optional[float]]) -> bool:
    """Đủ tín hiệu vai + khuỷu để chụp mốc zero."""
    for key in ("shoulder_angle", "elbow_angle"):
        if signals.get(key) is None:
            return False
    return True


def is_near_guide_pose(signals: Dict[str, Optional[float]]) -> bool:
    """Tay gần tư thế home (duỗi phía trước, cổ tay hạ ~45°)."""
    if not is_pose_ready_for_sync(signals):
        return False
    required = ("upper_arm_yaw", "shoulder_angle", "elbow_angle", "wrist_angle")
    for key in required:
        val = signals.get(key)
        if val is None:
            return False
        tol = GUIDE_TOLERANCE.get(key, 25.0)
        if abs(float(val) - GUIDE_POSE[key]) > tol:
            return False
    return True


def build_sync_calibration(
    signals: Dict[str, Optional[float]],
    robot_angles: Dict[str, float],
) -> Optional[SyncCalibration]:
    """Tạo mốc zero: pose_ref từ camera + robot_ref từ góc servo hiện tại."""
    if not is_pose_ready_for_sync(signals):
        return None

    pose_ref: Dict[str, float] = {}
    for key, val in signals.items():
        if val is not None and not isinstance(val, bool):
            pose_ref[key] = float(val)

    if USE_PRESET_ROBOT_ZERO:
        robot_ref = get_sync_robot_ref()
    else:
        robot_ref = dict(robot_angles)
    if not robot_ref:
        return None

    return SyncCalibration(pose_ref=pose_ref, robot_ref=robot_ref)


def signal_key_for_joint(joint_name: str) -> Optional[str]:
    cfg = POSE_TO_SERVO.get(joint_name)
    if cfg is None:
        return None
    return _signal_key(joint_name, cfg)


def try_calibrate_joint(
    joint_name: str,
    signals: PoseSignals,
    robot_angle: float,
    cal: SyncCalibration,
) -> bool:
    """Ghi mốc zero cho một khớp tại tư thế hiện tại."""
    cfg = POSE_TO_SERVO.get(joint_name)
    if cfg and cfg.get("mode") == "gripper_binary":
        cal.robot_ref[joint_name] = float(robot_angle)
        return True

    sig = signal_key_for_joint(joint_name)
    if sig is None:
        return False
    val = signals.get(sig)
    if val is None or isinstance(val, bool):
        return False
    cal.pose_ref[sig] = float(val)
    cal.robot_ref[joint_name] = float(robot_angle)
    return True


def pose_signals_to_robot_targets(
    signals: PoseSignals,
    cal: SyncCalibration,
    only_joints: Optional[set[str]] = None,
) -> Optional[Dict[str, float]]:
    """
    Map delta pose quanh pose_ref → delta servo quanh robot_ref.
    Khớp gripper_binary: nắm/mở → góc cố định.
    """
    targets: Dict[str, float] = {}
    for joint_name, cfg in POSE_TO_SERVO.items():
        if only_joints is not None and joint_name not in only_joints:
            continue

        if cfg.get("mode") == "gripper_binary":
            closed = signals.get("grip_closed")
            if closed is None:
                continue
            targets[joint_name] = (
                GRIPPER_ANGLE_CLOSED if closed else GRIPPER_ANGLE_OPEN
            )
            continue

        sig = _signal_key(joint_name, cfg)
        current = signals.get(sig)
        if current is None or isinstance(current, bool):
            continue

        ref_pose = cal.pose_ref.get(sig)
        ref_robot = cal.robot_ref.get(joint_name)
        if ref_pose is None or ref_robot is None:
            lo, hi = get_output_limits(joint_name)
            if ref_robot is None:
                ref_robot = (lo + hi) / 2.0
            if ref_pose is None:
                continue

        in_span = cfg["input_max"] - cfg["input_min"]
        out_lo, out_hi = get_output_limits(joint_name)
        out_span = out_hi - out_lo
        if in_span <= 0:
            continue

        axis = JOINT_AXIS.get(joint_name, {})
        sign = float(axis.get("sign", 1.0))
        gain_scale = float(axis.get("gain", 1.0))

        span_gain = out_span / in_span
        gain = span_gain * gain_scale * sign
        if cfg.get("invert"):
            gain = -gain

        delta = float(current) - ref_pose
        target = ref_robot + delta * gain
        targets[joint_name] = float(max(out_lo, min(out_hi, target)))

    return targets if targets else None
