"""Pose signal deadzone filter."""

from __future__ import annotations

from collections import deque
from typing import Deque, Dict, Optional, Set

from src.config_loader import get_config
from src.mapping.calibration import signal_key_for_joint


class PoseSignalDeadzone:
    def __init__(self, window_s: float | None = None, threshold_deg: float | None = None) -> None:
        cfg = get_config()
        self.window_s = window_s if window_s is not None else cfg.deadzone_window_s
        self.threshold_deg = threshold_deg if threshold_deg is not None else cfg.deadzone_threshold_deg
        self._per_signal = dict(cfg.deadzone_per_signal)
        self._history: Dict[str, Deque[tuple[float, float]]] = {}
        self._frozen: Dict[str, float] = {}

    def _window_for(self, key: str) -> float:
        spec = self._per_signal.get(key)
        if spec and "window_s" in spec:
            return float(spec["window_s"])
        return self.window_s

    def _threshold_for(self, key: str) -> float:
        spec = self._per_signal.get(key)
        if spec and "threshold_deg" in spec:
            return float(spec["threshold_deg"])
        return self.threshold_deg

    def reset(self) -> None:
        self._history.clear()
        self._frozen.clear()

    def reset_signal(self, signal_key: str) -> None:
        self._history.pop(signal_key, None)
        self._frozen.pop(signal_key, None)

    def _prune(self, key: str, now: float) -> None:
        dq = self._history.setdefault(key, deque())
        window = self._window_for(key)
        while dq and now - dq[0][0] > window:
            dq.popleft()

    def _span(self, key: str) -> float:
        dq = self._history.get(key)
        if not dq or len(dq) < 2:
            return 0.0
        vals = [v for _, v in dq]
        return max(vals) - min(vals)

    def _avg_abs_deviation(self, key: str, reference: float | None = None) -> float:
        dq = self._history.get(key)
        if not dq:
            return 0.0
        ref = reference if reference is not None else self._frozen.get(key)
        if ref is None:
            return self._span(key)
        vals = [abs(float(v) - float(ref)) for _, v in dq]
        return sum(vals) / len(vals)

    def is_moving(self, key: str, current: Optional[float] = None) -> bool:
        threshold = self._threshold_for(key)
        if self._avg_abs_deviation(key) >= threshold:
            return True
        if current is not None and key in self._frozen:
            if abs(float(current) - self._frozen[key]) >= threshold:
                return True
        return False

    def filter(self, signals: Dict[str, Optional[float]], now: float) -> Dict[str, Optional[float]]:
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
        pose_to_servo = get_config().pose_to_servo
        for joint in joint_names:
            cfg = pose_to_servo.get(joint)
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
        self.reset_signal(signal_key)
        self._frozen[signal_key] = float(value)
