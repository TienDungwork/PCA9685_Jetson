"""Vẽ vai/cánh tay/ngón tay và tính góc theo quy ước vector."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

import cv2
import numpy as np

# COCO-WholeBody: vai 5,6 | khuỷu 7,8 | cổ tay 9,10 | tay 91-132
KEYPOINT_INDICES = list(range(5, 11)) + list(range(91, 133))

ARM_SKELETON: List[Tuple[int, int, Tuple[int, int, int]]] = [
    (5, 6, (255, 200, 0)),
    (5, 7, (0, 255, 0)),
    (7, 9, (0, 255, 0)),
    (6, 8, (0, 128, 255)),
    (8, 10, (0, 128, 255)),
    (9, 91, (0, 220, 0)),
    (10, 112, (0, 160, 255)),
]

_FINGER_CHAINS = [(0, 4), (4, 8), (8, 12), (12, 16), (16, 20)]

VERTICAL_DOWN = np.array([0.0, 1.0], dtype=np.float64)

LEFT_FINGERS_MCP_PIP = [(96, 97), (100, 101), (104, 105), (108, 109)]
RIGHT_FINGERS_MCP_PIP = [(117, 118), (121, 122), (125, 126), (129, 130)]

ARM_LEFT = {
    "shoulder": 5,
    "elbow": 7,
    "wrist": 9,
    "thumb_mcp": 92,
    "thumb_pip": 93,
    "fingers": LEFT_FINGERS_MCP_PIP,
    "prefix": "left",
    "side": "L",
}

ARM_RIGHT = {
    "shoulder": 6,
    "elbow": 8,
    "wrist": 10,
    "thumb_mcp": 113,
    "thumb_pip": 114,
    "fingers": RIGHT_FINGERS_MCP_PIP,
    "prefix": "right",
    "side": "R",
}

LABEL_SPECS = [
    ("shoulder", "S", (255, 200, 0), -36),
    ("elbow", "E", (0, 255, 255), -12),
    ("wrist", "W", (255, 128, 255), 12),
    ("thumb", "T", (0, 165, 255), 32),
]

ANGLE_KEYS = (
    "left_shoulder_angle",
    "left_elbow_angle",
    "left_wrist_angle",
    "left_thumb_angle",
    "right_shoulder_angle",
    "right_elbow_angle",
    "right_wrist_angle",
    "right_thumb_angle",
)


def _hand_skeleton(base_idx: int, color: Tuple[int, int, int]) -> List[Tuple[int, int, Tuple[int, int, int]]]:
    links: List[Tuple[int, int, Tuple[int, int, int]]] = []
    for start_off, end_off in _FINGER_CHAINS:
        finger_base = base_idx + 1 + start_off
        links.append((base_idx, finger_base, color))
        for i in range(finger_base, base_idx + end_off):
            links.append((i, i + 1, color))
    return links


HAND_SKELETON = _hand_skeleton(91, (0, 255, 0)) + _hand_skeleton(112, (0, 128, 255))
ALL_SKELETON = ARM_SKELETON + HAND_SKELETON


def _right_arm_trackable(kpts: np.ndarray, scores: np.ndarray, kpt_thr: float) -> bool:
    """Tay phải đủ keypoint để điều khiển robot."""
    return all(
        _valid_point(kpts[i], scores[i], kpt_thr)
        for i in (ARM_RIGHT["shoulder"], ARM_RIGHT["elbow"])
    )


@dataclass
class ArmDrawResult:
    """Kết quả vẽ và 8 góc khớp hai tay."""

    image: np.ndarray
    angles: Dict[str, Optional[float]] = field(default_factory=dict)
    active_arm: Optional[str] = None  # "right" khi robot có thể dùng tay phải

    @property
    def joint_angles(self) -> Dict[str, Dict[str, Optional[float]]]:
        return {
            "shoulder": {
                "L": self.angles.get("left_shoulder_angle"),
                "R": self.angles.get("right_shoulder_angle"),
            },
            "elbow": {
                "L": self.angles.get("left_elbow_angle"),
                "R": self.angles.get("right_elbow_angle"),
            },
            "wrist": {
                "L": self.angles.get("left_wrist_angle"),
                "R": self.angles.get("right_wrist_angle"),
            },
            "thumb": {
                "L": self.angles.get("left_thumb_angle"),
                "R": self.angles.get("right_thumb_angle"),
            },
        }


def _empty_angles() -> Dict[str, Optional[float]]:
    return {key: None for key in ANGLE_KEYS}


def _valid_point(point: np.ndarray, score: float, kpt_thr: float) -> bool:
    if score < kpt_thr:
        return False
    x, y = float(point[0]), float(point[1])
    return not (x <= 0 and y <= 0)


def vector_angle_deg(v1: np.ndarray, v2: np.ndarray) -> float:
    a = v1.astype(np.float64)
    b = v2.astype(np.float64)
    norm_a = np.linalg.norm(a)
    norm_b = np.linalg.norm(b)
    if norm_a < 1e-6 or norm_b < 1e-6:
        return float("nan")
    cos_val = np.clip(np.dot(a, b) / (norm_a * norm_b), -1.0, 1.0)
    return float(np.degrees(np.arccos(cos_val)))


def compute_shoulder_angle(shoulder: np.ndarray, elbow: np.ndarray) -> Optional[float]:
    upper_arm = elbow.astype(np.float64) - shoulder.astype(np.float64)
    angle = vector_angle_deg(VERTICAL_DOWN, upper_arm)
    if np.isnan(angle):
        return None
    return float(np.clip(angle, 0.0, 180.0))


def compute_elbow_angle(
    shoulder: np.ndarray,
    elbow: np.ndarray,
    wrist: np.ndarray,
) -> Optional[float]:
    v1 = shoulder.astype(np.float64) - elbow.astype(np.float64)
    v2 = wrist.astype(np.float64) - elbow.astype(np.float64)
    angle = vector_angle_deg(v1, v2)
    return None if np.isnan(angle) else float(np.clip(angle, 0.0, 180.0))


def compute_hand_direction(
    kpts: np.ndarray,
    scores: np.ndarray,
    finger_pairs: List[Tuple[int, int]],
    kpt_thr: float,
) -> Optional[np.ndarray]:
    vectors: List[np.ndarray] = []
    for mcp_idx, pip_idx in finger_pairs:
        if not (
            _valid_point(kpts[mcp_idx], scores[mcp_idx], kpt_thr)
            and _valid_point(kpts[pip_idx], scores[pip_idx], kpt_thr)
        ):
            continue
        vec = kpts[pip_idx].astype(np.float64) - kpts[mcp_idx].astype(np.float64)
        if np.linalg.norm(vec) >= 1e-6:
            vectors.append(vec)

    if not vectors:
        return None

    hand_dir = np.mean(vectors, axis=0)
    if np.linalg.norm(hand_dir) < 1e-6:
        return None
    return hand_dir


def compute_wrist_angle(
    elbow: np.ndarray,
    wrist: np.ndarray,
    hand_direction: np.ndarray,
) -> Optional[float]:
    v1 = elbow.astype(np.float64) - wrist.astype(np.float64)
    angle = vector_angle_deg(v1, hand_direction)
    return None if np.isnan(angle) else float(np.clip(angle, 0.0, 180.0))


def compute_thumb_angle(
    thumb_mcp: np.ndarray,
    thumb_pip: np.ndarray,
    hand_direction: np.ndarray,
) -> Optional[float]:
    thumb_vector = thumb_pip.astype(np.float64) - thumb_mcp.astype(np.float64)
    angle = vector_angle_deg(thumb_vector, hand_direction)
    return None if np.isnan(angle) else float(np.clip(angle, 0.0, 180.0))


def compute_arm_angles(
    kpts: np.ndarray,
    scores: np.ndarray,
    arm_cfg: dict,
    kpt_thr: float,
    hand_kpt_thr: float | None = None,
) -> Dict[str, Optional[float]]:
    hand_thr = hand_kpt_thr if hand_kpt_thr is not None else kpt_thr
    prefix = arm_cfg["prefix"]
    s_idx, e_idx, w_idx = arm_cfg["shoulder"], arm_cfg["elbow"], arm_cfg["wrist"]
    tm_idx, tp_idx = arm_cfg["thumb_mcp"], arm_cfg["thumb_pip"]

    result = {
        f"{prefix}_shoulder_angle": None,
        f"{prefix}_elbow_angle": None,
        f"{prefix}_wrist_angle": None,
        f"{prefix}_thumb_angle": None,
    }

    if not all(_valid_point(kpts[i], scores[i], kpt_thr) for i in (s_idx, e_idx)):
        return result

    shoulder, elbow = kpts[s_idx], kpts[e_idx]
    result[f"{prefix}_shoulder_angle"] = compute_shoulder_angle(shoulder, elbow)

    if _valid_point(kpts[w_idx], scores[w_idx], kpt_thr):
        wrist = kpts[w_idx]
        result[f"{prefix}_elbow_angle"] = compute_elbow_angle(shoulder, elbow, wrist)

        hand_dir = compute_hand_direction(kpts, scores, arm_cfg["fingers"], hand_thr)
        if hand_dir is not None:
            result[f"{prefix}_wrist_angle"] = compute_wrist_angle(elbow, wrist, hand_dir)

            if _valid_point(kpts[tm_idx], scores[tm_idx], hand_thr) and _valid_point(
                kpts[tp_idx], scores[tp_idx], hand_thr
            ):
                result[f"{prefix}_thumb_angle"] = compute_thumb_angle(
                    kpts[tm_idx], kpts[tp_idx], hand_dir
                )

    return result


def _draw_text_with_bg(
    img: np.ndarray,
    text: str,
    org: Tuple[int, int],
    color: Tuple[int, int, int] = (0, 255, 255),
) -> None:
    x, y = org
    cv2.putText(img, text, (x, y), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 3, cv2.LINE_AA)
    cv2.putText(img, text, (x, y), cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 1, cv2.LINE_AA)


def _draw_angle_labels(
    canvas: np.ndarray,
    kpts: np.ndarray,
    arm_cfg: dict,
    side_values: Dict[str, Optional[float]],
) -> None:
    anchor = {
        "shoulder": arm_cfg["shoulder"],
        "elbow": arm_cfg["elbow"],
        "wrist": arm_cfg["wrist"],
        "thumb": arm_cfg["thumb_mcp"],
    }
    side = arm_cfg["side"]
    for joint, short, color, dy in LABEL_SPECS:
        angle = side_values.get(joint)
        if angle is None:
            continue
        idx = anchor[joint]
        x, y = int(kpts[idx][0]), int(kpts[idx][1])
        _draw_text_with_bg(canvas, f"{short}{side}:{angle:.0f}", (x + 8, y + dy), color)


def draw_arms_hands_and_angles(
    frame_bgr: np.ndarray,
    keypoints: np.ndarray,
    scores: np.ndarray,
    kpt_thr: float = 0.3,
    kpt_radius: int = 4,
    finger_radius: int = 2,
    line_thickness: int = 2,
) -> ArmDrawResult:
    """Vẽ skeleton hai tay và tính 8 góc khớp (pose chuẩn RTMW-L)."""
    from src.config_loader import get_config

    _hand_thr = get_config().hand_kpt_score
    canvas = frame_bgr.copy()
    kpts = np.asarray(keypoints, dtype=np.float32).reshape(-1, 2)
    sc = np.asarray(scores, dtype=np.float32).reshape(-1)
    angles = _empty_angles()

    if kpts.shape[0] < 133:
        return ArmDrawResult(image=canvas, angles=angles, active_arm=None)

    for i, j, color in ALL_SKELETON:
        if i >= len(kpts) or j >= len(kpts):
            continue
        if not (_valid_point(kpts[i], sc[i], kpt_thr) and _valid_point(kpts[j], sc[j], kpt_thr)):
            continue
        cv2.line(
            canvas,
            (int(kpts[i][0]), int(kpts[i][1])),
            (int(kpts[j][0]), int(kpts[j][1])),
            color,
            line_thickness,
            cv2.LINE_AA,
        )

    for idx in KEYPOINT_INDICES:
        if idx >= len(kpts) or not _valid_point(kpts[idx], sc[idx], kpt_thr):
            continue
        pt = (int(kpts[idx][0]), int(kpts[idx][1]))
        radius = finger_radius if idx >= 91 else kpt_radius
        color = (0, 255, 0) if idx in (5, 7, 9) or idx >= 91 else (0, 128, 255)
        cv2.circle(canvas, pt, radius, color, -1, cv2.LINE_AA)
        cv2.circle(canvas, pt, radius, (0, 0, 0), 1, cv2.LINE_AA)

    left = compute_arm_angles(kpts, sc, ARM_LEFT, kpt_thr, hand_kpt_thr=_hand_thr)
    right = compute_arm_angles(kpts, sc, ARM_RIGHT, kpt_thr, hand_kpt_thr=_hand_thr)
    angles.update(left)
    angles.update(right)

    for arm_cfg, prefix in ((ARM_LEFT, "left"), (ARM_RIGHT, "right")):
        side_values = {
            "shoulder": angles.get(f"{prefix}_shoulder_angle"),
            "elbow": angles.get(f"{prefix}_elbow_angle"),
            "wrist": angles.get(f"{prefix}_wrist_angle"),
            "thumb": angles.get(f"{prefix}_thumb_angle"),
        }
        _draw_angle_labels(canvas, kpts, arm_cfg, side_values)

    active_arm = "right" if _right_arm_trackable(kpts, sc, kpt_thr) else None
    return ArmDrawResult(image=canvas, angles=angles, active_arm=active_arm)
