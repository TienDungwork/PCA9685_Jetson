"""Gripper open/close detection from hand keypoints."""

from __future__ import annotations

from typing import Optional

import numpy as np

from src.config_loader import get_config


def _valid(kpts: np.ndarray, scores: np.ndarray, idx: int, thr: float) -> bool:
    if idx >= len(kpts) or idx >= len(scores):
        return False
    if float(scores[idx]) < thr:
        return False
    x, y = float(kpts[idx][0]), float(kpts[idx][1])
    return not (x <= 0 and y <= 0)


def compute_finger_curl_ratio(
    kpts: np.ndarray,
    scores: np.ndarray,
    arm_cfg: dict,
    kpt_thr: float,
) -> Optional[float]:
    e_idx, w_idx = arm_cfg["elbow"], arm_cfg["wrist"]
    if not (_valid(kpts, scores, e_idx, kpt_thr) and _valid(kpts, scores, w_idx, kpt_thr)):
        return None
    forearm = float(np.linalg.norm(kpts[w_idx].astype(np.float64) - kpts[e_idx].astype(np.float64)))
    if forearm < 1e-3:
        return None
    dists: list[float] = []
    finger_idxs = [arm_cfg["thumb_mcp"]] + [mcp for mcp, _ in arm_cfg["fingers"]]
    for idx in finger_idxs:
        if _valid(kpts, scores, idx, kpt_thr):
            d = float(np.linalg.norm(kpts[idx].astype(np.float64) - kpts[w_idx].astype(np.float64)))
            dists.append(d / forearm)
    if len(dists) < 1:
        return None
    return float(np.mean(dists))


def compute_palm_spread_ratio(
    kpts: np.ndarray,
    scores: np.ndarray,
    arm_cfg: dict,
    kpt_thr: float,
) -> Optional[float]:
    """Max finger-tip distance from wrist / forearm — low when fist closed."""
    e_idx, w_idx = arm_cfg["elbow"], arm_cfg["wrist"]
    if not (_valid(kpts, scores, e_idx, kpt_thr) and _valid(kpts, scores, w_idx, kpt_thr)):
        return None
    forearm = float(np.linalg.norm(kpts[w_idx].astype(np.float64) - kpts[e_idx].astype(np.float64)))
    if forearm < 1e-3:
        return None
    tips = [pip for _, pip in arm_cfg["fingers"]]
    tips.append(arm_cfg.get("thumb_pip", arm_cfg["thumb_mcp"] + 1))
    dists: list[float] = []
    for idx in tips:
        if _valid(kpts, scores, idx, kpt_thr):
            d = float(np.linalg.norm(kpts[idx].astype(np.float64) - kpts[w_idx].astype(np.float64)))
            dists.append(d / forearm)
    if not dists:
        return None
    return float(max(dists))


def compute_thumb_pinky_ratio(
    kpts: np.ndarray,
    scores: np.ndarray,
    arm_cfg: dict,
    kpt_thr: float,
) -> Optional[float]:
    """Distance thumb MCP ↔ pinky MCP normalized by forearm length."""
    e_idx, w_idx = arm_cfg["elbow"], arm_cfg["wrist"]
    if not (_valid(kpts, scores, e_idx, kpt_thr) and _valid(kpts, scores, w_idx, kpt_thr)):
        return None
    fingers = arm_cfg.get("fingers") or []
    if not fingers:
        return None
    tm_idx = arm_cfg["thumb_mcp"]
    pinky_mcp = fingers[-1][0]
    if not (_valid(kpts, scores, tm_idx, kpt_thr) and _valid(kpts, scores, pinky_mcp, kpt_thr)):
        return None
    forearm = float(np.linalg.norm(kpts[w_idx].astype(np.float64) - kpts[e_idx].astype(np.float64)))
    if forearm < 1e-3:
        return None
    tp = float(np.linalg.norm(kpts[tm_idx].astype(np.float64) - kpts[pinky_mcp].astype(np.float64)))
    return tp / forearm


class GripperDetector:
    def __init__(self) -> None:
        cfg = get_config()
        self.curl_closed = cfg.gripper_curl_closed
        self.curl_open = cfg.gripper_curl_open
        self.thumb_closed_max = cfg.gripper_thumb_closed_max
        self.thumb_open_min = cfg.gripper_thumb_open_min
        self.thumb_pinky_closed = cfg.gripper_thumb_pinky_closed
        self.thumb_pinky_open = cfg.gripper_thumb_pinky_open
        self._closed: Optional[bool] = None

    def reset(self) -> None:
        self._closed = None

    def detect(
        self,
        kpts: np.ndarray,
        scores: np.ndarray,
        arm_cfg: dict,
        kpt_thr: float,
        thumb_angle: float | None = None,
    ) -> Optional[bool]:
        curl = compute_finger_curl_ratio(kpts, scores, arm_cfg, kpt_thr)
        spread = compute_palm_spread_ratio(kpts, scores, arm_cfg, kpt_thr)
        thumb_pinky = compute_thumb_pinky_ratio(kpts, scores, arm_cfg, kpt_thr)

        if thumb_pinky is not None:
            if thumb_pinky >= self.thumb_pinky_open:
                self._closed = False
                return False
            if thumb_pinky <= self.thumb_pinky_closed:
                self._closed = True
                return True

        if curl is None and spread is None:
            return self._detect_from_thumb_angle(thumb_angle)
        if spread is not None and spread >= self.curl_open:
            self._closed = False
            return False
        if curl is not None and curl <= self.curl_closed:
            self._closed = True
            return True
        if self._closed is None:
            metric = spread if spread is not None else curl
            assert metric is not None
            mid = (self.curl_closed + self.curl_open) / 2.0
            self._closed = metric < mid
        return self._closed

    def _detect_from_thumb_angle(self, thumb_angle: float | None) -> Optional[bool]:
        if thumb_angle is None:
            return self._closed
        angle = float(thumb_angle)
        if self._closed is None:
            mid = (self.thumb_closed_max + self.thumb_open_min) / 2.0
            self._closed = angle < mid
        elif self._closed:
            if angle > self.thumb_open_min:
                self._closed = False
        else:
            if angle < self.thumb_closed_max:
                self._closed = True
        return self._closed
