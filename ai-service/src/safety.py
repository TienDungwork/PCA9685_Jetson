from __future__ import annotations

from typing import Dict, Tuple


def clamp(value: float, lower: float, upper: float) -> float:
    return max(lower, min(upper, value))


def get_joint_limits(joint_state: Dict[str, object]) -> Tuple[float, float]:
    layout = joint_state.get("layout")
    if isinstance(layout, dict) and bool(layout.get("enabled")):
        return float(layout["min_angle"]), float(layout["max_angle"])
    return float(joint_state["min_angle"]), float(joint_state["max_angle"])


def clamp_targets_by_safety(
    targets: Dict[str, float],
    joints_map: Dict[str, Dict[str, object]],
) -> Dict[str, float]:
    clamped: Dict[str, float] = {}
    for joint_name, target_angle in targets.items():
        if joint_name not in joints_map:
            raise KeyError(f"unknown joint in refine target: {joint_name}")
        lower, upper = get_joint_limits(joints_map[joint_name])
        clamped[joint_name] = clamp(float(target_angle), lower, upper)
    return clamped


def assert_not_emergency(joints_state: Dict[str, object]) -> None:
    if bool(joints_state.get("emergency_stopped")):
        raise RuntimeError("jetson backend is emergency_stopped=true; refusing to send movement commands")


def validate_pose_angles_within_safety(
    pose_name: str,
    pose_angles: Dict[str, float],
    joints_map: Dict[str, Dict[str, object]],
) -> None:
    for joint_name, angle in pose_angles.items():
        if joint_name not in joints_map:
            raise KeyError(f"unknown joint in pose '{pose_name}': {joint_name}")
        lower, upper = get_joint_limits(joints_map[joint_name])
        value = float(angle)
        if value < lower or value > upper:
            raise ValueError(
                f"pose '{pose_name}' angle for {joint_name}={value} is outside safety range [{lower}, {upper}]"
            )
