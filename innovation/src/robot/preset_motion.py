"""Preset pose motion helpers — aligned with docs/jetson_pca9685_servo apply_pose."""

from __future__ import annotations

from typing import Dict, List

from src.config_loader import RobotPosesConfig


def reference_pose_angles(cfg: RobotPosesConfig) -> Dict[str, float]:
    pre = cfg.get_pose(cfg.pre_stop_pose_key)
    if pre is not None:
        return dict(pre.angles)
    start = cfg.get_pose(cfg.start_pose_key)
    if start is not None:
        return dict(start.angles)
    return {}


def effective_speed_map(joint_names: List[str], cfg: RobotPosesConfig) -> Dict[str, float]:
    per_joint = dict(cfg.joint_speed_dps)
    default_speed = cfg.default_move_speed_dps if cfg.default_move_speed_dps > 0 else None
    out: Dict[str, float] = {}
    for name in joint_names:
        if name in per_joint:
            out[name] = per_joint[name]
        elif default_speed is not None:
            out[name] = default_speed
    return out


def seed_unknown_joint_references(runtime, cfg: RobotPosesConfig, joint_names: List[str]) -> None:
    ref = reference_pose_angles(cfg)
    for name in joint_names:
        if name not in runtime.joints:
            continue
        if runtime.last_angles.get(name) is not None:
            continue
        if runtime.last_commanded_angles.get(name) is not None:
            continue
        if name in ref:
            runtime.last_commanded_angles[name] = float(ref[name])


def seed_start_pose_from_pre_stop(
    runtime,
    cfg: RobotPosesConfig,
    pose_key: str,
    joint_names: List[str],
    *,
    requires_pre_reference: bool,
) -> bool:
    """Jetson: before first start_pose, treat current pose as pre_stop angles for planning."""
    if not requires_pre_reference:
        return requires_pre_reference
    if pose_key != cfg.start_pose_key:
        return requires_pre_reference
    pre = cfg.get_pose(cfg.pre_stop_pose_key)
    if pre is None:
        return requires_pre_reference
    for name in joint_names:
        if name not in runtime.joints or name not in pre.angles:
            continue
        val = float(pre.angles[name])
        runtime.last_commanded_angles[name] = val
        runtime.last_angles[name] = val
    return False
