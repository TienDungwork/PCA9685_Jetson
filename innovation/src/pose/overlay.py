"""FPS counter and status overlay for pose preview."""

from __future__ import annotations

import time
from typing import Optional

import cv2
import numpy as np


class FpsCounter:
    def __init__(self, alpha: float = 0.9) -> None:
        self._alpha = alpha
        self._fps = 0.0
        self._last_time: Optional[float] = None

    def tick(self) -> float:
        now = time.perf_counter()
        if self._last_time is not None:
            dt = now - self._last_time
            if dt > 0:
                instant_fps = 1.0 / dt
                if self._fps <= 0:
                    self._fps = instant_fps
                else:
                    self._fps = self._alpha * self._fps + (1.0 - self._alpha) * instant_fps
        self._last_time = now
        return self._fps


def _format_angle_pair(angles: dict, joint: str) -> str:
    side = angles.get(joint, {})
    l_val = side.get("L")
    r_val = side.get("R")
    l_text = f"{l_val:.0f}" if l_val is not None else "--"
    r_text = f"{r_val:.0f}" if r_val is not None else "--"
    return f"{l_text}/{r_text}"


def draw_status_overlay(
    frame: np.ndarray,
    fps: float,
    device_label: str,
    person_count: int,
    joint_angles: dict | None = None,
    active_arm: str | None = None,
) -> np.ndarray:
    output = frame
    h, w = output.shape[:2]
    from src.config_loader import get_config

    view = get_config().camera_view
    lines = [
        f"FPS: {fps:.1f}",
        f"Device: {device_label}",
        f"Cam view: {view}",
        f"Nearest: {'yes' if person_count > 0 else 'no'}",
    ]
    if active_arm == "right":
        lines.append("Robot track: R")
    angles = joint_angles or {}
    for joint, label in (("shoulder", "Shoulder"), ("elbow", "Elbow"), ("wrist", "Wrist"), ("thumb", "Thumb")):
        side = angles.get(joint, {})
        if side.get("L") is not None or side.get("R") is not None:
            lines.append(f"{label} L/R: {_format_angle_pair(angles, joint)} deg")
    lines.append(f"Frame: {w}x{h}")
    x, y0 = 10, 28
    for i, text in enumerate(lines):
        y = y0 + i * 26
        cv2.putText(output, text, (x, y), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (0, 0, 0), 3, cv2.LINE_AA)
        cv2.putText(output, text, (x, y), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (0, 255, 0), 1, cv2.LINE_AA)
    return output
