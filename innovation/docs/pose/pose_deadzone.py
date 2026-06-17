"""Lọc nhiễu pose: dao động nhỏ trong cửa sổ thời gian → coi như đứng yên."""

from __future__ import annotations

from collections import deque
from typing import Deque, Dict, Optional, Set

from robot_calibration import signal_key_for_joint
from robot_config import POSE_DEADZONE_DEG, POSE_DEADZONE_WINDOW_S, POSE_TO_SERVO


class PoseSignalDeadzone:
    """
    Trong `window_s`, nếu biên độ góc pose < `threshold_deg` → giữ giá trị đã chốt.
    Chỉ cập nhật robot khi có thay đổi đủ lớn (tránh giật do nhiễu camera).
    """

    def __init__(
        self,
        window_s: float = POSE_DEADZONE_WINDOW_S,
        threshold_deg: float = POSE_DEADZONE_DEG,
    ) -> None:
        self.window_s = window_s
        self.threshold_deg = threshold_deg
        self._history: Dict[str, Deque[tuple[float, float]]] = {}
        self._frozen: Dict[str, float] = {}

    def reset(self) -> None:
        self._history.clear()
        self._frozen.clear()

    def reset_signal(self, signal_key: str) -> None:
        self._history.pop(signal_key, None)
        self._frozen.pop(signal_key, None)

    def _prune(self, key: str, now: float) -> None:
        dq = self._history.setdefault(key, deque())
        while dq and now - dq[0][0] > self.window_s:
            dq.popleft()

    def _span(self, key: str) -> float:
        dq = self._history.get(key)
        if not dq or len(dq) < 2:
            return 0.0
        vals = [v for _, v in dq]
        return max(vals) - min(vals)

    def is_moving(self, key: str, current: Optional[float] = None) -> bool:
        if self._span(key) >= self.threshold_deg:
            return True
        if current is not None and key in self._frozen:
            if abs(float(current) - self._frozen[key]) >= self.threshold_deg:
                return True
        return False

    def filter(
        self,
        signals: Dict[str, Optional[float]],
        now: float,
    ) -> Dict[str, Optional[float]]:
        out: Dict[str, Optional[float]] = {}
        for key, val in signals.items():
            if val is None or isinstance(val, bool):
                out[key] = val  # type: ignore[assignment]
                continue
            current = float(val)
            self._prune(key, now)
            self._history.setdefault(key, deque()).append((now, current))

            if self.is_moving(key, current):
                out[key] = current
                self._frozen[key] = current
            elif key in self._frozen:
                out[key] = self._frozen[key]
            else:
                self._frozen[key] = current
                out[key] = current
        return out

    def any_moving_for_joints(self, joint_names: Set[str], signals: Dict[str, Optional[float]]) -> bool:
        for joint in joint_names:
            cfg = POSE_TO_SERVO.get(joint)
            if cfg and cfg.get("mode") == "gripper_binary":
                continue
            sig = signal_key_for_joint(joint)
            if sig is None:
                continue
            current = signals.get(sig)
            if current is None:
                continue
            if self.is_moving(sig, float(current)):
                return True
        return False

    def anchor_signal(self, signal_key: str, value: float) -> None:
        """Đặt mốc sau khi căn khớp — tránh giật ngay sau calibrate."""
        self.reset_signal(signal_key)
        self._frozen[signal_key] = float(value)
