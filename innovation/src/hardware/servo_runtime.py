from __future__ import annotations

import math
import threading
import time
from dataclasses import asdict
from typing import Dict, Optional, Set

from src.config_loader import JointConfig, effective_limits, get_config, layout_as_dict
from src.hardware.pca9685_controller import PCA9685ServoController


class ServoRuntime:
    DEFAULT_SAFE_SPEED_DPS = 10.0

    def __init__(
        self,
        joints: Dict[str, JointConfig] | None = None,
        bus: int | None = None,
        address: int | None = None,
        frequency: int | None = None,
    ):
        cfg = get_config()
        hw = cfg.hardware
        self._lock = threading.Lock()
        self._emergency_stopped = False
        self.controller = PCA9685ServoController(
            bus_num=bus if bus is not None else hw.bus,
            channels=16,
            address=address if address is not None else hw.address,
            frequency=frequency if frequency is not None else hw.frequency,
        )
        self.joints: Dict[str, JointConfig] = dict(joints or cfg.joints)
        self.last_angles: Dict[str, float | None] = {name: None for name in self.joints}
        self.last_commanded_angles: Dict[str, float | None] = {name: None for name in self.joints}

        for _name, joint_cfg in sorted(self.joints.items(), key=lambda item: item[1].channel):
            self.controller.configure_servo(
                channel=joint_cfg.channel,
                min_pulse=joint_cfg.min_pulse,
                max_pulse=joint_cfg.max_pulse,
                actuation_range=joint_cfg.actuation_range,
            )

    def _layouts_dict(self) -> Dict[str, dict]:
        out: Dict[str, dict] = {}
        for name, joint_cfg in self.joints.items():
            layout = layout_as_dict(joint_cfg.layout)
            if layout:
                out[name] = layout
        return out

    def _clamp(self, value: float, cfg: JointConfig) -> float:
        lo, hi = effective_limits(cfg)
        return max(lo, min(hi, float(value)))

    def _ensure_not_stopped(self) -> None:
        if self._emergency_stopped:
            raise RuntimeError("emergency stop is active; reset required before movement")

    def _calibration_bounds(self, name: str) -> tuple[float, float] | None:
        joint_cfg = self.joints.get(name)
        if joint_cfg is None or not joint_cfg.layout.enabled:
            return None
        lo, hi = effective_limits(joint_cfg)
        return lo, hi

    @staticmethod
    def _step_count(start: float, end: float, speed_dps: float | None) -> int:
        if speed_dps is None or speed_dps <= 0:
            return 1
        delta = abs(end - start)
        duration_s = delta / speed_dps
        return max(1, int(round(duration_s / 0.02)))

    @staticmethod
    def _segment_speed_for_angle(
        angle: float,
        segments: list[dict] | None,
        fallback_speed: float | None,
    ) -> float | None:
        if not segments:
            return fallback_speed
        for seg in segments:
            try:
                a = float(seg.get("from"))
                b = float(seg.get("to"))
                s = float(seg.get("speed_dps"))
            except (TypeError, ValueError):
                continue
            low, high = min(a, b), max(a, b)
            if low <= angle <= high and s > 0:
                return s
        return fallback_speed

    def _move_smooth(
        self,
        cfg: JointConfig,
        name: str,
        start_angle: float,
        end_angle: float,
        speed_dps: float | None,
        calibration_bounds: tuple[float, float] | None = None,
        speed_profile_map: Dict[str, list[dict]] | None = None,
    ) -> None:
        if calibration_bounds is not None:
            low, high = calibration_bounds
            start_angle = max(low, min(high, float(start_angle)))
            end_angle = max(low, min(high, float(end_angle)))
        safe_speed = (
            float(speed_dps)
            if isinstance(speed_dps, (int, float)) and speed_dps > 0
            else None
        )
        profile_segments = (speed_profile_map or {}).get(name) if speed_profile_map else None
        if profile_segments:
            speeds = [
                float(seg.get("speed_dps"))
                for seg in profile_segments
                if isinstance(seg.get("speed_dps"), (int, float)) and float(seg.get("speed_dps")) > 0
            ]
            base_speed = min(speeds) if speeds else safe_speed
        else:
            base_speed = safe_speed
        steps = 1 if base_speed is None else self._step_count(start_angle, end_angle, base_speed)
        if steps <= 1:
            if calibration_bounds is not None:
                low, high = calibration_bounds
                end_angle = max(low, min(high, float(end_angle)))
            self.controller.set_angle(
                channel=cfg.channel,
                angle=end_angle,
                min_us=cfg.min_pulse,
                max_us=cfg.max_pulse,
                max_angle=cfg.actuation_range,
            )
            return
        for i in range(1, steps + 1):
            ratio = i / steps
            current = start_angle + (end_angle - start_angle) * ratio
            if calibration_bounds is not None:
                low, high = calibration_bounds
                current = max(low, min(high, float(current)))
            seg_speed = self._segment_speed_for_angle(current, profile_segments, safe_speed)
            self.controller.set_angle(
                channel=cfg.channel,
                angle=current,
                min_us=cfg.min_pulse,
                max_us=cfg.max_pulse,
                max_angle=cfg.actuation_range,
            )
            delta_step = abs(end_angle - start_angle) / max(1, steps)
            sleep_s = 0.02
            if seg_speed and seg_speed > 0:
                sleep_s = min(0.12, max(0.005, delta_step / seg_speed))
            time.sleep(sleep_s)

    @staticmethod
    def _step_toward(current: float, target: float, speed_dps: float, interval_s: float) -> float:
        if speed_dps <= 0 or interval_s <= 0:
            return target
        max_step = speed_dps * interval_s
        delta = target - current
        if abs(delta) <= max_step:
            return target
        return current + math.copysign(max_step, delta)

    def _set_angle_immediate(
        self,
        cfg: JointConfig,
        angle: float,
        calibration_bounds: tuple[float, float] | None = None,
    ) -> float:
        value = float(angle)
        if calibration_bounds is not None:
            low, high = calibration_bounds
            value = max(low, min(high, value))
        self.controller.set_angle(
            channel=cfg.channel,
            angle=value,
            min_us=cfg.min_pulse,
            max_us=cfg.max_pulse,
            max_angle=cfg.actuation_range,
        )
        return value

    def set_many_teleop(
        self,
        targets: Dict[str, float],
        interval_s: float,
        snap_joints: Optional[Set[str]] = None,
    ) -> Dict[str, float]:
        """Apply teleop targets immediately (no per-joint speed cap)."""
        del interval_s, snap_joints
        applied: Dict[str, float] = {}
        with self._lock:
            self._ensure_not_stopped()
            items = sorted(targets.items(), key=lambda item: self.joints[item[0]].channel)
            for name, angle in items:
                if name not in self.joints:
                    raise KeyError(f"unknown joint: {name}")
                cfg = self.joints[name]
                target = self._clamp(angle, cfg)
                bounds = self._calibration_bounds(name)
                next_angle = self._set_angle_immediate(cfg, target, calibration_bounds=bounds)
                self.last_angles[name] = next_angle
                self.last_commanded_angles[name] = target
                applied[name] = next_angle
        return applied

    def set_joint(
        self,
        name: str,
        angle: float,
        speed_dps: float | None = None,
        speed_map: Dict[str, float] | None = None,
        speed_profile_map: Dict[str, list[dict]] | None = None,
    ) -> float:
        if name not in self.joints:
            raise KeyError(f"unknown joint: {name}")
        cfg = self.joints[name]
        target = self._clamp(angle, cfg)
        bounds = self._calibration_bounds(name)
        with self._lock:
            self._ensure_not_stopped()
            current = self.last_angles.get(name)
            if current is None:
                current = self.last_commanded_angles.get(name)
            if current is None:
                current = target
            resolved_speed = speed_dps
            if resolved_speed is None and speed_map:
                candidate = speed_map.get(name)
                if isinstance(candidate, (int, float)) and candidate > 0:
                    resolved_speed = float(candidate)
            self._move_smooth(
                cfg,
                name,
                float(current),
                target,
                resolved_speed,
                calibration_bounds=bounds,
                speed_profile_map=speed_profile_map,
            )
            self.last_angles[name] = target
            self.last_commanded_angles[name] = target
        return target

    def set_many(
        self,
        targets: Dict[str, float],
        step_delay_s: float = 0.0,
        speed_dps: float | None = None,
        speed_map: Dict[str, float] | None = None,
        speed_profile_map: Dict[str, list[dict]] | None = None,
    ) -> Dict[str, float]:
        applied: Dict[str, float] = {}
        with self._lock:
            self._ensure_not_stopped()
            items = sorted(targets.items(), key=lambda item: self.joints[item[0]].channel)
            for name, angle in items:
                if name not in self.joints:
                    raise KeyError(f"unknown joint: {name}")
                cfg = self.joints[name]
                target = self._clamp(angle, cfg)
                bounds = self._calibration_bounds(name)
                current = self.last_angles.get(name)
                if current is None:
                    current = self.last_commanded_angles.get(name)
                if current is None:
                    current = target
                resolved_speed = speed_dps
                if resolved_speed is None and speed_map:
                    candidate = speed_map.get(name)
                    if isinstance(candidate, (int, float)) and candidate > 0:
                        resolved_speed = float(candidate)
                self._move_smooth(
                    cfg,
                    name,
                    float(current),
                    target,
                    resolved_speed,
                    calibration_bounds=bounds,
                    speed_profile_map=speed_profile_map,
                )
                self.last_angles[name] = target
                self.last_commanded_angles[name] = target
                applied[name] = target
                if step_delay_s > 0:
                    time.sleep(step_delay_s)
        return applied

    def release_joint(self, name: str) -> None:
        if name not in self.joints:
            raise KeyError(f"unknown joint: {name}")
        cfg = self.joints[name]
        with self._lock:
            self.controller.release(cfg.channel)
            self.last_angles[name] = None

    def release_all(self) -> None:
        with self._lock:
            for name, cfg in self.joints.items():
                self.controller.release(cfg.channel)
                self.last_angles[name] = None

    def emergency_stop(self) -> None:
        with self._lock:
            self._emergency_stopped = True
            for name, cfg in self.joints.items():
                self.controller.release(cfg.channel)
                self.last_angles[name] = None

    def reset_emergency_stop(self) -> None:
        with self._lock:
            self._emergency_stopped = False

    @property
    def emergency_stopped(self) -> bool:
        return self._emergency_stopped

    def state(self) -> dict:
        layouts = self._layouts_dict()
        return {
            "backend": self.controller.backend,
            "emergency_stopped": self._emergency_stopped,
            "joints": {
                name: {
                    **asdict(cfg),
                    "angle": self.last_angles.get(name),
                    "layout": layouts.get(name),
                }
                for name, cfg in self.joints.items()
            },
        }

    def close(self) -> None:
        self.controller.close()
