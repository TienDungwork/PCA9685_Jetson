"""Pure geometry helpers for robot arm schematic preview."""

from __future__ import annotations

import math
from dataclasses import dataclass
from functools import lru_cache
from typing import Dict, Optional, Tuple

import yaml

from src.config_loader import CONFIG_DIR, JointConfig, effective_limits, get_config
from src.safety.limits import all_joint_limits

Point = Tuple[float, float]
JOINT_CHAIN = ("CH_0", "CH_1", "CH_2", "CH_3", "CH_4", "CH_5")


@dataclass(frozen=True)
class ArmGeometry:
    """Side-view schematic: robot standing on a flat surface."""

    ground_y: float
    base_center: Point
    shoulder: Point
    elbow: Point
    wrist: Point
    hand: Point
    gripper_left: Point
    gripper_right: Point
    base_yaw_deg: float


@lru_cache(maxsize=1)
def load_arm_visual_config() -> dict:
    path = CONFIG_DIR / "arm_visual.yaml"
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def servo_norm(joint_name: str, angle: Optional[float], limits: Dict[str, Tuple[float, float]]) -> float:
    lo, hi = limits.get(joint_name, (0.0, 180.0))
    if angle is None or hi <= lo:
        return 0.5
    return max(0.0, min(1.0, (float(angle) - lo) / (hi - lo)))


def servo_to_draw(
    joint_name: str,
    servo_angle: Optional[float],
    *,
    joints: Dict[str, JointConfig] | None = None,
    visual: dict | None = None,
    draw_overrides: Dict[str, float] | None = None,
) -> float:
    from src.ui.arm_calibration_store import servo_to_draw_calibrated

    return servo_to_draw_calibrated(
        joint_name,
        servo_angle,
        joints=joints,
        visual=visual,
        draw_overrides=draw_overrides,
    )


def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def _polar(length: float, angle_rad: float) -> Point:
    return length * math.cos(angle_rad), length * math.sin(angle_rad)


def _add(p: Point, q: Point) -> Point:
    return p[0] + q[0], p[1] + q[1]


def compute_arm_geometry(
    angles: Dict[str, Optional[float]],
    *,
    width: float = 240.0,
    height: float = 320.0,
    limits: Dict[str, Tuple[float, float]] | None = None,
    visual: dict | None = None,
    draw_overrides: Dict[str, float] | None = None,
    links_override: Dict[str, float] | None = None,
) -> ArmGeometry:
    """Forward kinematics — tabletop arm; mapping from calibration anchors when available."""
    del limits
    cfg = get_config()
    joints = cfg.joints
    visual = visual or load_arm_visual_config()
    if links_override:
        links = links_override
    else:
        from src.ui.arm_calibration_store import get_links

        links = get_links()

    scale = min(width, height)
    ground_y = height * 0.10
    base_center = (width * 0.30, ground_y)
    pedestal_h = scale * float(links.get("pedestal", 0.20))
    upper_len = scale * float(links.get("upper_arm", 0.28))
    fore_len = scale * float(links.get("forearm", 0.22))
    hand_len = scale * float(links.get("hand", 0.11))
    grip_len = scale * float(links.get("gripper", 0.08))

    base_yaw_deg = servo_to_draw("CH_0", angles.get("CH_0"), joints=joints, visual=visual, draw_overrides=draw_overrides)
    yaw_rad = math.radians(base_yaw_deg)
    shoulder_x = base_center[0] + math.sin(yaw_rad) * pedestal_h * 0.12
    shoulder = (shoulder_x, ground_y + pedestal_h)

    pitch_deg = servo_to_draw("CH_1", angles.get("CH_1"), joints=joints, visual=visual, draw_overrides=draw_overrides)
    pitch_deg += base_yaw_deg * 0.20
    shoulder_rad = math.radians(pitch_deg)
    elbow_bend = math.radians(
        servo_to_draw("CH_2", angles.get("CH_2"), joints=joints, visual=visual, draw_overrides=draw_overrides)
    )
    # CH_3 = wrist pitch (side-view bend), CH_4 = wrist roll (gripper twist).
    wrist_pitch = math.radians(
        servo_to_draw("CH_3", angles.get("CH_3"), joints=joints, visual=visual, draw_overrides=draw_overrides)
    )
    wrist_roll = math.radians(
        servo_to_draw("CH_4", angles.get("CH_4"), joints=joints, visual=visual, draw_overrides=draw_overrides)
    )
    grip_open = servo_to_draw("CH_5", angles.get("CH_5"), joints=joints, visual=visual, draw_overrides=draw_overrides)

    elbow = _add(shoulder, _polar(upper_len, shoulder_rad))
    fore_rad = shoulder_rad + elbow_bend
    wrist = _add(elbow, _polar(fore_len, fore_rad))
    hand_rad = fore_rad + wrist_pitch
    hand = _add(wrist, _polar(hand_len, hand_rad))
    gripper_rad = hand_rad + wrist_roll
    jaw = grip_len * grip_open
    gripper_left = _add(hand, _polar(jaw, gripper_rad + math.radians(26.0)))
    gripper_right = _add(hand, _polar(jaw, gripper_rad - math.radians(26.0)))

    return ArmGeometry(
        ground_y=ground_y,
        base_center=base_center,
        shoulder=shoulder,
        elbow=elbow,
        wrist=wrist,
        hand=hand,
        gripper_left=gripper_left,
        gripper_right=gripper_right,
        base_yaw_deg=base_yaw_deg,
    )
