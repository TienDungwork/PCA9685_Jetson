"""Direct servo backend — replaces HTTP robot_client."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Optional, Protocol

from src.config_loader import effective_limits, get_config
from src.hardware.servo_runtime import ServoRuntime


class RobotBackendError(Exception):
    def __init__(self, message: str, locked: bool = False) -> None:
        super().__init__(message)
        self.locked = locked


class ServoBackend(Protocol):
    def connect(self) -> bool: ...
    def get_joints(self) -> dict: ...
    def clamp_angle(self, joint_name: str, angle: float) -> float: ...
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
    ) -> dict: ...
    def release_joint(self, joint_name: str) -> None: ...
    def release_all(self) -> None: ...
    def emergency_stop(self) -> None: ...
    def emergency_reset(self) -> None: ...
    @property
    def emergency_stopped(self) -> bool: ...
    def close(self) -> None: ...


@dataclass
class DirectServoBackend:
    runtime: ServoRuntime
    _joint_limits: Dict[str, Dict[str, float]] = field(default_factory=dict)
    _emergency_stopped: bool = False

    def connect(self) -> bool:
        data = self.get_joints()
        self._emergency_stopped = bool(data.get("emergency_stopped", False))
        return True

    def get_joints(self) -> dict:
        data = self.runtime.state()
        self._emergency_stopped = bool(data.get("emergency_stopped", False))
        joints = data.get("joints", {})
        self._joint_limits = {}
        cfg = get_config()
        for name, info in joints.items():
            joint_cfg = cfg.joints.get(name)
            if joint_cfg:
                lo, hi = effective_limits(joint_cfg)
            else:
                lo = float(info.get("min_angle", 0))
                hi = float(info.get("max_angle", 180))
            self._joint_limits[name] = {"min_angle": lo, "max_angle": hi}
        return data

    def clamp_angle(self, joint_name: str, angle: float) -> float:
        limits = self._joint_limits.get(joint_name)
        if not limits:
            cfg = get_config().joints.get(joint_name)
            if cfg:
                lo, hi = effective_limits(cfg)
                return max(lo, min(hi, angle))
            return angle
        return max(limits["min_angle"], min(limits["max_angle"], angle))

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
        if self._emergency_stopped:
            raise RobotBackendError("emergency stop is active; reset required before movement", locked=True)
        clamped = {name: self.clamp_angle(name, ang) for name, ang in targets.items()}
        if teleop:
            interval = teleop_interval_s if teleop_interval_s is not None else 1.0 / 25.0
            applied = self.runtime.set_many_teleop(
                clamped,
                interval_s=interval,
                snap_joints=teleop_snap_joints,
            )
            return {"applied": applied}
        step_delay_s = max(0.0, step_delay_ms / 1000.0)
        applied = self.runtime.set_many(
            clamped,
            step_delay_s=step_delay_s,
            speed_dps=speed_dps,
            speed_map=speed_map,
            speed_profile_map=speed_profile_map,
        )
        return {"applied": applied}

    def release_all(self) -> None:
        self.runtime.release_all()

    def release_joint(self, joint_name: str) -> None:
        self.runtime.release_joint(joint_name)

    def emergency_stop(self) -> None:
        self.runtime.emergency_stop()
        self._emergency_stopped = True

    def emergency_reset(self) -> None:
        self.runtime.reset_emergency_stop()
        self._emergency_stopped = self.runtime.emergency_stopped

    @property
    def emergency_stopped(self) -> bool:
        return self._emergency_stopped

    def close(self) -> None:
        self.runtime.close()
