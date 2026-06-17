"""Chuyển góc pose (RTMW-L) → góc servo robot CH_0..CH_5."""

from __future__ import annotations

import math
from typing import Dict, Optional

import numpy as np

from arm_visualizer import ARM_LEFT, ARM_RIGHT, compute_hand_direction
from gripper import GripperDetector
from robot_calibration import SyncCalibration, pose_signals_to_robot_targets
from robot_config import MIN_KPT_SCORE, POSE_TO_SERVO
from robot_limits import get_output_limits

_ARM_BY_PREFIX = {"left": ARM_LEFT, "right": ARM_RIGHT}
_gripper_detector = GripperDetector()


def _linear_map(
    value: float,
    in_min: float,
    in_max: float,
    out_min: float,
    out_max: float,
    invert: bool = False,
) -> float:
    if in_max <= in_min:
        return out_min
    t = (value - in_min) / (in_max - in_min)
    t = float(np.clip(t, 0.0, 1.0))
    if invert:
        t = 1.0 - t
    return out_min + t * (out_max - out_min)


def _valid(kpts: np.ndarray, scores: np.ndarray, idx: int, thr: float) -> bool:
    if idx >= len(kpts) or idx >= len(scores):
        return False
    if float(scores[idx]) < thr:
        return False
    x, y = float(kpts[idx][0]), float(kpts[idx][1])
    return not (x <= 0 and y <= 0)


def _resolve_arm_cfg(active_arm: Optional[str]) -> Optional[dict]:
    if active_arm is None:
        return None
    return _ARM_BY_PREFIX.get(active_arm)


def compute_upper_arm_yaw(
    kpts: np.ndarray,
    scores: np.ndarray,
    arm_cfg: dict,
    kpt_thr: float = MIN_KPT_SCORE,
) -> Optional[float]:
    s_idx, e_idx = arm_cfg["shoulder"], arm_cfg["elbow"]
    if not (_valid(kpts, scores, s_idx, kpt_thr) and _valid(kpts, scores, e_idx, kpt_thr)):
        return None
    dx = float(kpts[e_idx][0] - kpts[s_idx][0])
    dy = float(kpts[e_idx][1] - kpts[s_idx][1])
    return float(math.degrees(math.atan2(dx, -dy)))


def compute_hand_rotation(
    kpts: np.ndarray,
    scores: np.ndarray,
    arm_cfg: dict,
    kpt_thr: float = MIN_KPT_SCORE,
) -> Optional[float]:
    hand_dir = compute_hand_direction(kpts, scores, arm_cfg["fingers"], kpt_thr)
    if hand_dir is None:
        return None
    return float(math.degrees(math.atan2(float(hand_dir[0]), -float(hand_dir[1]))))


def extract_pose_signals(
    raw_angles: Dict[str, Optional[float]],
    kpts: np.ndarray,
    scores: np.ndarray,
    active_arm: Optional[str],
    kpt_thr: float = MIN_KPT_SCORE,
) -> Optional[Dict[str, Optional[float] | bool]]:
    """Thu thập tín hiệu pose thống nhất cho calibration."""
    arm_cfg = _resolve_arm_cfg(active_arm)
    if arm_cfg is None or not raw_angles:
        return None

    prefix = arm_cfg["prefix"]
    if not _valid(kpts, scores, arm_cfg["shoulder"], kpt_thr):
        return None

    grip_closed = _gripper_detector.detect(kpts, scores, arm_cfg, kpt_thr)

    return {
        "upper_arm_yaw": compute_upper_arm_yaw(kpts, scores, arm_cfg, kpt_thr),
        "shoulder_angle": raw_angles.get(f"{prefix}_shoulder_angle"),
        "elbow_angle": raw_angles.get(f"{prefix}_elbow_angle"),
        "wrist_angle": raw_angles.get(f"{prefix}_wrist_angle"),
        "thumb_angle": raw_angles.get(f"{prefix}_thumb_angle"),
        "hand_rotation": compute_hand_rotation(kpts, scores, arm_cfg, kpt_thr),
        "grip_closed": grip_closed,
    }


def reset_gripper_detector() -> None:
    _gripper_detector.reset()


def pose_to_robot_targets(
    raw_angles: Dict[str, Optional[float]],
    kpts: np.ndarray,
    scores: np.ndarray,
    frame_width: int,
    active_arm: Optional[str] = None,
    kpt_thr: float = MIN_KPT_SCORE,
    sync_cal: Optional[SyncCalibration] = None,
    only_joints: Optional[set[str]] = None,
) -> Optional[Dict[str, float]]:
    """Map pose → servo; nếu có sync_cal thì delta quanh mốc zero đã ghép cặp."""
    del frame_width

    signals = extract_pose_signals(raw_angles, kpts, scores, active_arm, kpt_thr)
    if signals is None:
        return None

    if sync_cal is not None:
        return pose_signals_to_robot_targets(signals, sync_cal, only_joints=only_joints)

    arm_cfg = _resolve_arm_cfg(active_arm)
    if arm_cfg is None:
        return None

    prefix = arm_cfg["prefix"]
    if raw_angles.get(f"{prefix}_elbow_angle") is None and raw_angles.get(
        f"{prefix}_shoulder_angle"
    ) is None:
        return None

    targets: Dict[str, float] = {}
    for joint_name, cfg in POSE_TO_SERVO.items():
        out_min, out_max = get_output_limits(joint_name)
        mode = cfg["mode"]
        if mode == "upper_arm_yaw":
            val = signals.get("upper_arm_yaw")
        elif mode == "hand_rotation":
            val = signals.get("hand_rotation")
        elif mode == "gripper_binary":
            continue
        else:
            val = signals.get(cfg["source"])
        if val is None:
            continue
        targets[joint_name] = _linear_map(
            float(val),
            cfg["input_min"],
            cfg["input_max"],
            out_min,
            out_max,
            invert=cfg.get("invert", False),
        )

    return targets if targets else None
