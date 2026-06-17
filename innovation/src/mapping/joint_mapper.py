"""Map RTMPose angles to robot joint signals."""

from __future__ import annotations

import math
from typing import Dict, Optional

import numpy as np

from src.config_loader import get_config
from src.mapping.calibration import SyncCalibration, pose_signals_to_robot_targets
from src.mapping.gripper import GripperDetector
from src.pose.visualizer import (
    ARM_LEFT,
    ARM_RIGHT,
    compute_hand_direction,
    compute_elbow_angle,
    compute_wrist_angle,
)

_gripper_detector = GripperDetector()


def _valid(kpts: np.ndarray, scores: np.ndarray, idx: int, thr: float) -> bool:
    if idx >= len(kpts) or idx >= len(scores):
        return False
    if float(scores[idx]) < thr:
        return False
    x, y = float(kpts[idx][0]), float(kpts[idx][1])
    return not (x <= 0 and y <= 0)


def compute_upper_arm_yaw(
    kpts: np.ndarray,
    scores: np.ndarray,
    arm_cfg: dict,
    kpt_thr: float,
) -> Optional[float]:
    s_idx, e_idx = arm_cfg["shoulder"], arm_cfg["elbow"]
    if not (_valid(kpts, scores, s_idx, kpt_thr) and _valid(kpts, scores, e_idx, kpt_thr)):
        return None
    dx = float(kpts[e_idx][0] - kpts[s_idx][0])
    dy = float(kpts[e_idx][1] - kpts[s_idx][1])
    return float(math.degrees(math.atan2(dx, -dy)))


def compute_forearm_hand_roll(
    kpts: np.ndarray,
    scores: np.ndarray,
    arm_cfg: dict,
    kpt_thr: float,
) -> Optional[float]:
    """Signed roll angle: forearm vs wrist→hand vector (responds to wrist rotation)."""
    e_idx, w_idx = arm_cfg["elbow"], arm_cfg["wrist"]
    if not (_valid(kpts, scores, e_idx, kpt_thr) and _valid(kpts, scores, w_idx, kpt_thr)):
        return None
    hand_idx: int | None = None
    for mcp, _ in arm_cfg["fingers"]:
        if _valid(kpts, scores, mcp, kpt_thr):
            hand_idx = mcp
            break
    if hand_idx is None and _valid(kpts, scores, arm_cfg["thumb_mcp"], kpt_thr):
        hand_idx = arm_cfg["thumb_mcp"]
    if hand_idx is None:
        return None
    forearm = kpts[e_idx].astype(np.float64) - kpts[w_idx].astype(np.float64)
    hand = kpts[hand_idx].astype(np.float64) - kpts[w_idx].astype(np.float64)
    if np.linalg.norm(forearm) < 1e-6 or np.linalg.norm(hand) < 1e-6:
        return None
    cross = float(forearm[0] * hand[1] - forearm[1] * hand[0])
    dot = float(np.dot(forearm, hand))
    return float(math.degrees(math.atan2(cross, dot)))


def compute_wrist_angle_signal(
    kpts: np.ndarray,
    scores: np.ndarray,
    arm_cfg: dict,
    kpt_thr: float,
    hand_thr: float,
) -> Optional[float]:
    """Wrist flex angle with relaxed hand keypoint threshold and thumb fallback."""
    e_idx, w_idx = arm_cfg["elbow"], arm_cfg["wrist"]
    if not (_valid(kpts, scores, e_idx, kpt_thr) and _valid(kpts, scores, w_idx, kpt_thr)):
        return None
    elbow = kpts[e_idx]
    wrist = kpts[w_idx]
    hand_dir = compute_hand_direction(kpts, scores, arm_cfg["fingers"], hand_thr)
    if hand_dir is None:
        tm_idx = arm_cfg["thumb_mcp"]
        if _valid(kpts, scores, tm_idx, hand_thr):
            thumb_vec = kpts[tm_idx].astype(np.float64) - wrist.astype(np.float64)
            if np.linalg.norm(thumb_vec) >= 1e-6:
                hand_dir = thumb_vec
    if hand_dir is None:
        return None
    return compute_wrist_angle(elbow, wrist, hand_dir)


def compute_hand_rotation(
    kpts: np.ndarray,
    scores: np.ndarray,
    arm_cfg: dict,
    kpt_thr: float,
) -> Optional[float]:
    # Binary wrist-roll signal from thumb vs pinky vertical ordering:
    # thumb above pinky -> rotate right, otherwise rotate left.
    tm_idx = arm_cfg["thumb_mcp"]
    pinky_idx = arm_cfg["fingers"][-1][0] if arm_cfg.get("fingers") else None
    if pinky_idx is not None and _valid(kpts, scores, tm_idx, kpt_thr) and _valid(kpts, scores, pinky_idx, kpt_thr):
        thumb_y = float(kpts[tm_idx][1])
        pinky_y = float(kpts[pinky_idx][1])
        # 2-pixel neutral band to avoid flicker around equal heights.
        if thumb_y < pinky_y - 2.0:
            return 30.0
        if thumb_y > pinky_y + 2.0:
            return -30.0
        return None

    roll = compute_forearm_hand_roll(kpts, scores, arm_cfg, kpt_thr)
    if roll is not None:
        return roll
    hand_dir = compute_hand_direction(kpts, scores, arm_cfg["fingers"], kpt_thr)
    if hand_dir is not None:
        return float(math.degrees(math.atan2(float(hand_dir[0]), -float(hand_dir[1]))))
    w_idx, tm_idx = arm_cfg["wrist"], arm_cfg["thumb_mcp"]
    if not (_valid(kpts, scores, w_idx, kpt_thr) and _valid(kpts, scores, tm_idx, kpt_thr)):
        return None
    dx = float(kpts[tm_idx][0] - kpts[w_idx][0])
    dy = float(kpts[tm_idx][1] - kpts[w_idx][1])
    return float(math.degrees(math.atan2(dx, -dy)))


def compute_elbow_angle_signal(
    raw_angles: Dict[str, Optional[float]],
    kpts: np.ndarray,
    scores: np.ndarray,
    arm_cfg: dict,
    kpt_thr: float,
) -> Optional[float]:
    prefix = arm_cfg["prefix"]
    angle = raw_angles.get(f"{prefix}_elbow_angle")
    if angle is not None:
        return float(angle)
    s_idx, e_idx, w_idx = arm_cfg["shoulder"], arm_cfg["elbow"], arm_cfg["wrist"]
    if not all(_valid(kpts, scores, i, kpt_thr) for i in (s_idx, e_idx, w_idx)):
        return None
    return compute_elbow_angle(kpts[s_idx], kpts[e_idx], kpts[w_idx])


def extract_pose_signals(
    raw_angles: Dict[str, Optional[float]],
    kpts: np.ndarray,
    scores: np.ndarray,
    active_arm: Optional[str],
    kpt_thr: float | None = None,
) -> Optional[Dict[str, Optional[float] | bool]]:
    if kpt_thr is None:
        kpt_thr = get_config().min_kpt_score
    hand_thr = get_config().hand_kpt_score
    arm_cfg = ARM_RIGHT if active_arm == "right" else ARM_LEFT if active_arm == "left" else None
    if arm_cfg is None or not raw_angles:
        return None
    if not _valid(kpts, scores, arm_cfg["shoulder"], kpt_thr):
        return None
    prefix = arm_cfg["prefix"]
    thumb_angle = raw_angles.get(f"{prefix}_thumb_angle")
    wrist_angle = raw_angles.get(f"{prefix}_wrist_angle")
    if wrist_angle is None:
        wrist_angle = compute_wrist_angle_signal(kpts, scores, arm_cfg, kpt_thr, hand_thr)
    hand_rotation = compute_hand_rotation(kpts, scores, arm_cfg, hand_thr)
    return {
        "upper_arm_yaw": compute_upper_arm_yaw(kpts, scores, arm_cfg, kpt_thr),
        "shoulder_angle": raw_angles.get(f"{prefix}_shoulder_angle"),
        "elbow_angle": compute_elbow_angle_signal(raw_angles, kpts, scores, arm_cfg, kpt_thr),
        "wrist_angle": wrist_angle,
        "thumb_angle": thumb_angle,
        "hand_rotation": hand_rotation,
        "grip_closed": _gripper_detector.detect(
            kpts, scores, arm_cfg, hand_thr, thumb_angle=thumb_angle
        ),
    }


def reset_gripper_detector() -> None:
    _gripper_detector.reset()
