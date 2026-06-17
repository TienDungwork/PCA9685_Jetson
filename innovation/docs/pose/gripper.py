"""Nhận diện nắm tay / mở bàn tay → góc kẹp CH_5 hai trạng thái."""

from __future__ import annotations

from typing import Optional

import numpy as np

from robot_config import GRIPPER_CURL_CLOSED, GRIPPER_CURL_OPEN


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
    """
    Tỉ lệ khoảng cách đầu ngón → cổ tay / cẳng tay.
    Nắm tay: nhỏ. Mở bàn tay: lớn.
    """
    e_idx, w_idx = arm_cfg["elbow"], arm_cfg["wrist"]
    if not (
        _valid(kpts, scores, e_idx, kpt_thr) and _valid(kpts, scores, w_idx, kpt_thr)
    ):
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

    if len(dists) < 2:
        return None
    return float(np.mean(dists))


class GripperDetector:
    """Hysteresis: tránh đổi trạng thái kẹp liên tục khi nhiễu."""

    def __init__(
        self,
        curl_closed: float = GRIPPER_CURL_CLOSED,
        curl_open: float = GRIPPER_CURL_OPEN,
    ) -> None:
        self.curl_closed = curl_closed
        self.curl_open = curl_open
        self._closed: Optional[bool] = None

    def reset(self) -> None:
        self._closed = None

    def detect(
        self,
        kpts: np.ndarray,
        scores: np.ndarray,
        arm_cfg: dict,
        kpt_thr: float,
    ) -> Optional[bool]:
        """True = nắm tay (kẹp), False = mở bàn tay."""
        curl = compute_finger_curl_ratio(kpts, scores, arm_cfg, kpt_thr)
        if curl is None:
            return self._closed

        if self._closed is None:
            mid = (self.curl_closed + self.curl_open) / 2.0
            self._closed = curl < mid
        elif self._closed:
            if curl > self.curl_open:
                self._closed = False
        else:
            if curl < self.curl_closed:
                self._closed = True
        return self._closed
