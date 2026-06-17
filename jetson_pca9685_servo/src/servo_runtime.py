from __future__ import annotations

import threading
import time
import os
from dataclasses import asdict
from typing import Dict

from src.config import JOINTS, JointConfig
from src.pca9685_controller import PCA9685ServoController


class ServoRuntime:
    DEFAULT_SAFE_SPEED_DPS = 120.0

    def __init__(self, bus: int = 1, address: int = 0x40, frequency: int = 50):
        self._lock = threading.Lock()
        self._emergency_stopped = False
        self.controller = PCA9685ServoController(
            bus_num=bus,
            channels=16,
            address=address,
            frequency=frequency,
        )
        self.joints: Dict[str, JointConfig] = dict(JOINTS)
        # Default to direct-drive behavior for maximum stability, similar to:
        #   kit.servo[ch].angle = target
        # Set SERVO_SIMPLE_DIRECT=0 to re-enable smooth interpolation mode.
        self.simple_direct_drive = os.getenv("SERVO_SIMPLE_DIRECT", "1") != "0"
        self.last_angles: Dict[str, float | None] = {name: None for name in self.joints}
        # Keep last commanded target even after release, so next move can
        # still interpolate smoothly instead of jumping directly.
        self.last_commanded_angles: Dict[str, float | None] = {name: None for name in self.joints}

        for name, cfg in sorted(self.joints.items(), key=lambda item: item[1].channel):
            self.controller.configure_servo(
                channel=cfg.channel,
                min_pulse=cfg.min_pulse,
                max_pulse=cfg.max_pulse,
                actuation_range=cfg.actuation_range,
            )

    def _clamp(self, value: float, cfg: JointConfig) -> float:
        return max(cfg.min_angle, min(cfg.max_angle, float(value)))

    def _ensure_not_stopped(self) -> None:
        if self._emergency_stopped:
            raise RuntimeError("emergency stop is active; reset required before movement")

    def _apply_calibration_limits(self, name: str, target: float, calibrations: Dict[str, dict] | None = None) -> float:
        if not calibrations:
            return target
        calibration = calibrations.get(name)
        if not calibration:
            return target
        if calibration.get("enabled") is False:
            return target
        low = float(calibration.get("min_angle", target))
        high = float(calibration.get("max_angle", target))
        if target < low or target > high:
            raise ValueError(f"target angle for {name} outside calibration range [{low}, {high}]")
        return target

    def _calibration_bounds(self, name: str, calibrations: Dict[str, dict] | None = None) -> tuple[float, float] | None:
        if not calibrations:
            return None
        calibration = calibrations.get(name)
        if not isinstance(calibration, dict):
            return None
        if calibration.get("enabled") is False:
            return None
        # Prefer explicit min/max; fall back to start/done when available.
        low_raw = calibration.get("min_angle")
        high_raw = calibration.get("max_angle")
        if low_raw is None or high_raw is None:
            if calibration.get("start_angle") is not None and calibration.get("done_angle") is not None:
                low_raw = min(calibration.get("start_angle"), calibration.get("done_angle"))
                high_raw = max(calibration.get("start_angle"), calibration.get("done_angle"))
            else:
                return None
        try:
            low = float(low_raw)
            high = float(high_raw)
        except (TypeError, ValueError):
            return None
        if low > high:
            low, high = high, low
        return (low, high)

    @staticmethod
    def _step_count(start: float, end: float, speed_dps: float | None) -> int:
        if speed_dps is None or speed_dps <= 0:
            return 1
        delta = abs(end - start)
        duration_s = delta / speed_dps
        # 50 Hz control cadence (20 ms).
        steps = max(1, int(round(duration_s / 0.02)))
        return steps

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
            low = min(a, b)
            high = max(a, b)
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
        speed_profile_map: Dict[str, list[dict]] | None = None,
        calibration_bounds: tuple[float, float] | None = None,
    ) -> None:
        if calibration_bounds is not None:
            low, high = calibration_bounds
            start_angle = max(low, min(high, float(start_angle)))
            end_angle = max(low, min(high, float(end_angle)))
        safe_speed = float(speed_dps) if isinstance(speed_dps, (int, float)) and speed_dps > 0 else self.DEFAULT_SAFE_SPEED_DPS
        profile_segments = (speed_profile_map or {}).get(name) if speed_profile_map else None
        if profile_segments:
            slowest = min(
                [float(seg.get("speed_dps")) for seg in profile_segments if isinstance(seg.get("speed_dps"), (int, float)) and float(seg.get("speed_dps")) > 0]
                or [safe_speed]
            )
            base_speed = slowest if slowest > 0 else safe_speed
        else:
            base_speed = safe_speed
        steps = self._step_count(start_angle, end_angle, base_speed)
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
        for i in range(1, steps + 3):
            ratio = i / steps
            current = start_angle + (end_angle - start_angle) * ratio
            if calibration_bounds is not None:
                low, high = calibration_bounds
                current = max(low, min(high, float(current)))
            seg_speed = self._segment_speed_for_angle(
                current,
                profile_segments,
                safe_speed,
            )
            sleep_s = 0.02
            if seg_speed and seg_speed > 0:
                delta_step = abs(end_angle - start_angle) / max(1, steps)
                sleep_s = min(0.12, max(0.005, delta_step / seg_speed))
            self.controller.set_angle(
                channel=cfg.channel,
                angle=current,
                min_us=cfg.min_pulse,
                max_us=cfg.max_pulse,
                max_angle=cfg.actuation_range,
            )
            time.sleep(sleep_s)

    def _effective_joint_speed(
        self,
        name: str,
        speed_dps: float | None,
        speed_profile_map: Dict[str, list[dict]] | None = None,
    ) -> float:
        safe_speed = float(speed_dps) if isinstance(speed_dps, (int, float)) and speed_dps > 0 else self.DEFAULT_SAFE_SPEED_DPS
        profile_segments = (speed_profile_map or {}).get(name) if speed_profile_map else None
        if not profile_segments:
            return safe_speed
        candidates = [
            float(seg.get("speed_dps"))
            for seg in profile_segments
            if isinstance(seg.get("speed_dps"), (int, float)) and float(seg.get("speed_dps")) > 0
        ]
        if not candidates:
            return safe_speed
        return min(candidates)

    def _move_group_smooth(
        self,
        entries: list[dict],
    ) -> None:
        if not entries:
            return
        durations = []
        for entry in entries:
            speed = float(entry["effective_speed"])
            delta = abs(float(entry["end_angle"]) - float(entry["start_angle"]))
            durations.append(delta / speed if speed > 0 else 0.0)
        duration_s = max(durations) if durations else 0.0
        steps = max(1, int(round(duration_s / 0.02)))
        for i in range(1, steps + 1):
            ratio = i / steps
            for entry in entries:
                current = float(entry["start_angle"]) + (float(entry["end_angle"]) - float(entry["start_angle"])) * ratio
                bounds = entry.get("bounds")
                if bounds is not None:
                    low, high = bounds
                    current = max(low, min(high, float(current)))
                cfg = entry["cfg"]
                self.controller.set_angle(
                    channel=cfg.channel,
                    angle=current,
                    min_us=cfg.min_pulse,
                    max_us=cfg.max_pulse,
                    max_angle=cfg.actuation_range,
                )
            time.sleep(0.02)

    def _move_group_threaded(
        self,
        entries: list[dict],
    ) -> None:
        if not entries:
            return
        start_event = threading.Event()
        errors: list[Exception] = []
        errors_lock = threading.Lock()

        def _worker(entry: dict) -> None:
            try:
                start_event.wait()
                self._move_smooth(
                    cfg=entry["cfg"],
                    name=entry["name"],
                    start_angle=float(entry["start_angle"]),
                    end_angle=float(entry["end_angle"]),
                    speed_dps=float(entry["resolved_speed"]),
                    speed_profile_map=entry["speed_profile_map"],
                    calibration_bounds=entry["bounds"],
                )
            except Exception as exc:  # noqa: BLE001
                with errors_lock:
                    errors.append(exc)

        threads = [threading.Thread(target=_worker, args=(entry,), daemon=True) for entry in entries]
        for thread in threads:
            thread.start()
        # Release all workers at once so joints in the same group start together.
        start_event.set()
        for thread in threads:
            thread.join()
        if errors:
            raise errors[0]

    def set_joint(
        self,
        name: str,
        angle: float,
        calibrations: Dict[str, dict] | None = None,
        speed_dps: float | None = None,
        speed_map: Dict[str, float] | None = None,
        speed_profile_map: Dict[str, list[dict]] | None = None,
    ) -> float:
        if name not in self.joints:
            raise KeyError(f"unknown joint: {name}")
        cfg = self.joints[name]
        target = self._clamp(angle, cfg)
        target = self._apply_calibration_limits(name, target, calibrations)
        bounds = self._calibration_bounds(name, calibrations)
        with self._lock:
            self._ensure_not_stopped()
            live_current = self.last_angles.get(name)
            current = live_current
            if current is None:
                # Joint is currently released (no holding torque), so its real
                # physical angle is unknown. Do not interpolate from stale
                # historical targets to avoid unexpected jerks.
                current = target
            resolved_speed = speed_dps
            if resolved_speed is None and speed_map:
                candidate = speed_map.get(name)
                if isinstance(candidate, (int, float)) and candidate > 0:
                    resolved_speed = float(candidate)
            if self.simple_direct_drive:
                can_smooth_with_speed = (
                    live_current is not None
                    and isinstance(resolved_speed, (int, float))
                    and float(resolved_speed) > 0
                )
                if bounds is not None:
                    low, high = bounds
                    target = max(low, min(high, float(target)))
                if can_smooth_with_speed:
                    self._move_smooth(
                        cfg,
                        name,
                        float(current),
                        float(target),
                        float(resolved_speed),
                        speed_profile_map=None,
                        calibration_bounds=bounds,
                    )
                else:
                    self.controller.set_angle(
                        channel=cfg.channel,
                        angle=target,
                        min_us=cfg.min_pulse,
                        max_us=cfg.max_pulse,
                        max_angle=cfg.actuation_range,
                    )
            else:
                self._move_smooth(
                    cfg,
                    name,
                    float(current),
                    target,
                    resolved_speed,
                    speed_profile_map=speed_profile_map,
                    calibration_bounds=bounds,
                )
            self.last_angles[name] = target
            self.last_commanded_angles[name] = target
        return target

    def set_many(
        self,
        targets: Dict[str, float],
        step_delay_s: float = 0.0,
        calibrations: Dict[str, dict] | None = None,
        speed_dps: float | None = None,
        ordered_by_channel: bool = False,
        speed_map: Dict[str, float] | None = None,
        speed_profile_map: Dict[str, list[dict]] | None = None,
        sync_groups: list[list[str]] | None = None,
        sync_use_threads: bool = False,
    ) -> Dict[str, float]:
        applied: Dict[str, float] = {}
        with self._lock:
            self._ensure_not_stopped()
            items = list(targets.items())
            if ordered_by_channel:
                items.sort(key=lambda item: self.joints[item[0]].channel if item[0] in self.joints else 999)
            prepared: Dict[str, dict] = {}
            for name, angle in items:
                if name not in self.joints:
                    raise KeyError(f"unknown joint: {name}")
                cfg = self.joints[name]
                target = self._clamp(angle, cfg)
                target = self._apply_calibration_limits(name, target, calibrations)
                bounds = self._calibration_bounds(name, calibrations)
                live_current = self.last_angles.get(name)
                current = live_current
                if current is None:
                    # Joint was released before this command; its actual
                    # position may have drifted. Apply target directly instead
                    # of smoothing from stale references.
                    current = target
                resolved_speed = speed_dps
                if resolved_speed is None and speed_map:
                    candidate = speed_map.get(name)
                    if isinstance(candidate, (int, float)) and candidate > 0:
                        resolved_speed = float(candidate)
                if bounds is not None:
                    low, high = bounds
                    target = max(low, min(high, float(target)))
                prepared[name] = {
                    "cfg": cfg,
                    "name": name,
                    "current": float(current),
                    "target": float(target),
                    "resolved_speed": float(resolved_speed) if isinstance(resolved_speed, (int, float)) and float(resolved_speed) > 0 else None,
                    "bounds": bounds,
                    "live_current": live_current,
                }

            handled: set[str] = set()
            clean_groups: list[list[str]] = []
            for group in sync_groups or []:
                if not isinstance(group, list):
                    continue
                normalized: list[str] = []
                for name in group:
                    if name in prepared and name not in normalized:
                        normalized.append(name)
                if len(normalized) >= 2:
                    clean_groups.append(normalized)

            for group in clean_groups:
                if any(name in handled for name in group):
                    continue
                entries: list[dict] = []
                for name in group:
                    item = prepared[name]
                    live_current = item["live_current"]
                    resolved_speed = item["resolved_speed"]
                    if live_current is None:
                        break
                    if not self.simple_direct_drive and resolved_speed is None:
                        resolved_speed = self.DEFAULT_SAFE_SPEED_DPS
                    if resolved_speed is None:
                        break
                    entries.append(
                        {
                            "cfg": item["cfg"],
                            "name": name,
                            "start_angle": item["current"],
                            "end_angle": item["target"],
                            "bounds": item["bounds"],
                            "resolved_speed": float(resolved_speed),
                            "speed_profile_map": speed_profile_map if not self.simple_direct_drive else None,
                            "effective_speed": self._effective_joint_speed(
                                name,
                                resolved_speed,
                                speed_profile_map=speed_profile_map if not self.simple_direct_drive else None,
                            ),
                        }
                    )
                if len(entries) >= 2:
                    if sync_use_threads:
                        self._move_group_threaded(entries)
                    else:
                        self._move_group_smooth(entries)
                    for name in group:
                        item = prepared[name]
                        self.last_angles[name] = item["target"]
                        self.last_commanded_angles[name] = item["target"]
                        applied[name] = item["target"]
                        handled.add(name)

            for name, _ in items:
                if name in handled:
                    continue
                item = prepared[name]
                cfg = item["cfg"]
                target = item["target"]
                current = item["current"]
                resolved_speed = item["resolved_speed"]
                bounds = item["bounds"]
                live_current = item["live_current"]
                if self.simple_direct_drive:
                    can_smooth_with_speed = live_current is not None and resolved_speed is not None
                    if can_smooth_with_speed:
                        self._move_smooth(
                            cfg,
                            name,
                            current,
                            target,
                            resolved_speed,
                            speed_profile_map=None,
                            calibration_bounds=bounds,
                        )
                    else:
                        self.controller.set_angle(
                            channel=cfg.channel,
                            angle=target,
                            min_us=cfg.min_pulse,
                            max_us=cfg.max_pulse,
                            max_angle=cfg.actuation_range,
                        )
                else:
                    self._move_smooth(
                        cfg,
                        name,
                        current,
                        target,
                        resolved_speed,
                        speed_profile_map=speed_profile_map,
                        calibration_bounds=bounds,
                    )
                self.last_angles[name] = target
                self.last_commanded_angles[name] = target
                applied[name] = target
                if step_delay_s > 0:
                    time.sleep(step_delay_s)
        return applied

    def sweep_joint(
        self,
        name: str,
        start_angle: float,
        end_angle: float,
        step: float = 5.0,
        hold_s: float = 0.2,
        calibrations: Dict[str, dict] | None = None,
    ) -> Dict[str, float]:
        if name not in self.joints:
            raise KeyError(f"unknown joint: {name}")
        if step <= 0:
            raise ValueError("step must be > 0")
        cfg = self.joints[name]
        start = self._clamp(start_angle, cfg)
        end = self._clamp(end_angle, cfg)
        start = self._apply_calibration_limits(name, start, calibrations)
        end = self._apply_calibration_limits(name, end, calibrations)

        direction = 1 if end >= start else -1
        current = start
        last_applied = start

        with self._lock:
            self._ensure_not_stopped()
            while (direction > 0 and current <= end) or (direction < 0 and current >= end):
                self.controller.set_angle(
                    channel=cfg.channel,
                    angle=current,
                    min_us=cfg.min_pulse,
                    max_us=cfg.max_pulse,
                    max_angle=cfg.actuation_range,
                )
                self.last_angles[name] = current
                self.last_commanded_angles[name] = current
                last_applied = current
                if hold_s > 0:
                    time.sleep(hold_s)
                current += direction * step

            # Ensure exact end angle is applied.
            if last_applied != end:
                self.controller.set_angle(
                    channel=cfg.channel,
                    angle=end,
                    min_us=cfg.min_pulse,
                    max_us=cfg.max_pulse,
                    max_angle=cfg.actuation_range,
                )
                self.last_angles[name] = end
                self.last_commanded_angles[name] = end
                last_applied = end

        return {"start": start, "end": end, "last_applied": last_applied}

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

    def emergency_stop(
        self,
        pre_targets: Dict[str, float] | None = None,
        speed_dps: float | None = None,
        ordered_by_channel: bool = True,
        speed_map: Dict[str, float] | None = None,
        speed_profile_map: Dict[str, list[dict]] | None = None,
        calibrations: Dict[str, dict] | None = None,
        ignore_layout_limits: bool = True,
    ) -> None:
        with self._lock:
            if pre_targets:
                items = list(pre_targets.items())
                if ordered_by_channel:
                    items.sort(key=lambda item: self.joints[item[0]].channel if item[0] in self.joints else 999)
                for name, angle in items:
                    if name not in self.joints:
                        continue
                    cfg = self.joints[name]
                    target = self._clamp(angle, cfg)
                    if not ignore_layout_limits:
                        target = self._apply_calibration_limits(name, target, calibrations)
                    current = self.last_angles.get(name)
                    # For emergency move, only trust active held angle.
                    # If joint was previously released, do not interpolate
                    # from stale commanded references.
                    if current is None:
                        self.controller.set_angle(
                            channel=cfg.channel,
                            angle=target,
                            min_us=cfg.min_pulse,
                            max_us=cfg.max_pulse,
                            max_angle=cfg.actuation_range,
                        )
                        self.last_angles[name] = target
                        self.last_commanded_angles[name] = target
                        continue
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
                        speed_profile_map=speed_profile_map,
                        calibration_bounds=None if ignore_layout_limits else self._calibration_bounds(name, calibrations),
                    )
                    self.last_angles[name] = target
                    self.last_commanded_angles[name] = target

            self._emergency_stopped = True
            for name, cfg in self.joints.items():
                self.controller.release(cfg.channel)
                self.last_angles[name] = None

    def reset_emergency_stop(self) -> None:
        with self._lock:
            self._emergency_stopped = False

    def rename_joint(self, old_name: str, new_name: str) -> None:
        """Rename a joint. The new name must not already exist."""
        with self._lock:
            if old_name not in self.joints:
                raise KeyError(f"unknown joint: {old_name}")
            if new_name in self.joints:
                raise ValueError(f"joint name already exists: {new_name}")
            if not new_name or not new_name.strip():
                raise ValueError("joint name must not be empty")
            cfg = self.joints.pop(old_name)
            # JointConfig is frozen, so create a new one with the updated name
            from dataclasses import replace
            new_cfg = replace(cfg, name=new_name)
            self.joints[new_name] = new_cfg
            self.last_angles[new_name] = self.last_angles.pop(old_name)
            self.last_commanded_angles[new_name] = self.last_commanded_angles.pop(old_name)

    def state(self, layouts: Dict[str, dict] | None = None) -> dict:
        return {
            "backend": self.controller.backend,
            "emergency_stopped": self._emergency_stopped,
            "joints": {
                name: {
                    **asdict(cfg),
                    "angle": self.last_angles.get(name),
                    "layout": (layouts or {}).get(name),
                }
                for name, cfg in self.joints.items()
            },
        }

    def close(self) -> None:
        self.controller.close()
