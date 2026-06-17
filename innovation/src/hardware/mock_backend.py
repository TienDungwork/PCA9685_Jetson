"""Mock servo backend for development without PCA9685 hardware."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict

from src.config_loader import effective_limits, get_config
from src.hardware.direct_backend import RobotBackendError


@dataclass
class MockServoBackend:
    _angles: Dict[str, float | None] = field(default_factory=dict)
    _emergency_stopped: bool = False
    _joint_limits: Dict[str, Dict[str, float]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        cfg = get_config()
        for name, joint in cfg.joints.items():
            lo, hi = effective_limits(joint)
            self._joint_limits[name] = {"min_angle": lo, "max_angle": hi}
            if name not in self._angles:
                self._angles[name] = (lo + hi) / 2.0

    def connect(self) -> bool:
        return True

    def get_joints(self) -> dict:
        cfg = get_config()
        joints = {}
        for name, joint_cfg in cfg.joints.items():
            lo, hi = effective_limits(joint_cfg)
            joints[name] = {
                "name": name,
                "channel": joint_cfg.channel,
                "min_angle": joint_cfg.min_angle,
                "max_angle": joint_cfg.max_angle,
                "angle": self._angles.get(name),
                "layout": {
                    "enabled": joint_cfg.layout.enabled,
                    "min_angle": lo,
                    "max_angle": hi,
                },
            }
        return {"backend": "mock", "emergency_stopped": self._emergency_stopped, "joints": joints}

    def clamp_angle(self, joint_name: str, angle: float) -> float:
        limits = self._joint_limits.get(joint_name, {})
        lo = limits.get("min_angle", 0.0)
        hi = limits.get("max_angle", 180.0)
        return max(lo, min(hi, angle))

    def move_joints(
        self,
        targets: Dict[str, float],
        step_delay_ms: int = 0,
        speed_dps: float | None = None,
        speed_map: Dict[str, float] | None = None,
        speed_profile_map: Dict[str, list[dict]] | None = None,
        teleop: bool = False,
        teleop_interval_s: float | None = None,
        teleop_snap_joints: set[str] | None = None,
    ) -> dict:
        del step_delay_ms, speed_dps, speed_map, speed_profile_map, teleop_interval_s, teleop_snap_joints
        if self._emergency_stopped:
            raise RobotBackendError("emergency stop is active; reset required before movement", locked=True)
        applied: Dict[str, float] = {}
        for name, target in targets.items():
            applied[name] = self.clamp_angle(name, target)
        self._angles.update(applied)
        return {"applied": applied}

    def release_all(self) -> None:
        for name in self._angles:
            self._angles[name] = None

    def release_joint(self, joint_name: str) -> None:
        if joint_name in self._angles:
            self._angles[joint_name] = None

    def emergency_stop(self) -> None:
        self._emergency_stopped = True
        self.release_all()

    def emergency_reset(self) -> None:
        self._emergency_stopped = False

    @property
    def emergency_stopped(self) -> bool:
        return self._emergency_stopped

    def close(self) -> None:
        pass
