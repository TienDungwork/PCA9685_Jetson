"""Joint angle limits and clamping."""

from __future__ import annotations

from typing import Dict, Tuple

from src.config_loader import effective_limits, get_config


def get_output_limits(joint_name: str) -> Tuple[float, float]:
    joint = get_config().joints.get(joint_name)
    if joint is None:
        return 0.0, 180.0
    return effective_limits(joint)


def clamp_angle(joint_name: str, angle: float) -> float:
    lo, hi = get_output_limits(joint_name)
    return max(lo, min(hi, float(angle)))


def all_joint_limits() -> Dict[str, Tuple[float, float]]:
    cfg = get_config()
    return {name: effective_limits(joint) for name, joint in cfg.joints.items()}
