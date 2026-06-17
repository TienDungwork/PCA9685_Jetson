from __future__ import annotations

import json
import os
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, TypedDict

import yaml

from src.config import Settings


class JointServoConfig(TypedDict):
    channel: int
    min_angle: float
    max_angle: float
    min_pulse: int
    max_pulse: int
    actuation_range: int


# Arm joints move CH_0 -> CH_4 (base to wrist) for predictable pick motion.
JOINT_CONFIGS: Dict[str, JointServoConfig] = {
    "CH_0": {"channel": 4, "min_angle": 0.0, "max_angle": 180.0, "min_pulse": 500, "max_pulse": 2500, "actuation_range": 180},
    "CH_1": {"channel": 7, "min_angle": 0.0, "max_angle": 180.0, "min_pulse": 500, "max_pulse": 2500, "actuation_range": 180},
    "CH_2": {"channel": 8, "min_angle": 0.0, "max_angle": 180.0, "min_pulse": 500, "max_pulse": 2500, "actuation_range": 180},
    "CH_3": {"channel": 11, "min_angle": 0.0, "max_angle": 180.0, "min_pulse": 500, "max_pulse": 2500, "actuation_range": 180},
    "CH_4": {"channel": 12, "min_angle": 0.0, "max_angle": 180.0, "min_pulse": 500, "max_pulse": 2500, "actuation_range": 180},
    "CH_5": {"channel": 15, "min_angle": 0.0, "max_angle": 180.0, "min_pulse": 500, "max_pulse": 2500, "actuation_range": 180},
}


ARM_JOINT_ORDER: List[str] = ["CH_0", "CH_1", "CH_2", "CH_3", "CH_4"]


class DirectServoError(RuntimeError):
    pass


class DirectServoController:
    def __init__(
        self,
        settings: Settings,
        pose_cache_file: str = "data/pose_cache.json",
    ) -> None:
        self.settings = settings
        self.address = settings.direct_servo_i2c_address
        self.gripper_open_angle = settings.direct_servo_gripper_open_angle
        self.gripper_close_angle = settings.direct_servo_gripper_close_angle
        self.gripper_release_angle = settings.direct_servo_gripper_release_angle
        self.pick_pose_name = settings.direct_servo_pick_pose_name
        self.pre_stop_pose_name = settings.direct_servo_pre_stop_pose_name
        self.step_delay_ms = settings.direct_servo_step_delay_ms
        self.default_speed_dps = float(settings.direct_servo_default_speed_dps)
        self.pick_arm_joint_order = [
            name
            for name in settings.direct_servo_pick_arm_joint_order
            if isinstance(name, str) and name in JOINT_CONFIGS and name != "CH_5"
        ]
        self.pick_arm_motion_steps = [
            [name for name in group if isinstance(name, str) and name in JOINT_CONFIGS and name != "CH_5"]
            for group in settings.direct_servo_pick_arm_motion_steps
            if isinstance(group, list)
        ]
        self.pick_arm_motion_steps = [group for group in self.pick_arm_motion_steps if group]
        self.joint_speed_dps = {
            str(name): float(speed)
            for name, speed in settings.direct_servo_joint_speed_dps.items()
            if str(name) in JOINT_CONFIGS and isinstance(speed, (int, float)) and float(speed) > 0
        }
        self.pose_file = Path(settings.direct_servo_pose_file)
        self.pose_cache_file = Path(pose_cache_file)
        self._kit = None
        self._last_angles: Dict[str, float | None] = {name: None for name in JOINT_CONFIGS}

    def _ensure_kit(self):
        if self._kit is not None:
            return self._kit
        if self.settings.direct_servo_jetson_model_name:
            os.environ.setdefault("JETSON_MODEL_NAME", self.settings.direct_servo_jetson_model_name)
        if self.settings.direct_servo_blinka_force_board:
            os.environ.setdefault("BLINKA_FORCEBOARD", self.settings.direct_servo_blinka_force_board)
        try:
            from adafruit_servokit import ServoKit
        except ImportError as exc:
            raise DirectServoError(
                "Thieu thu vien adafruit_servokit. Cai dat bang: pip install adafruit-circuitpython-servokit"
            ) from exc
        self._kit = ServoKit(channels=16, address=self.address, frequency=50)
        for cfg in JOINT_CONFIGS.values():
            servo = self._kit.servo[cfg["channel"]]
            servo.set_pulse_width_range(cfg["min_pulse"], cfg["max_pulse"])
            servo.actuation_range = cfg["actuation_range"]
        return self._kit

    def _clamp(self, joint_name: str, angle: float) -> float:
        if joint_name not in JOINT_CONFIGS:
            raise DirectServoError(f"Khong tim thay joint: {joint_name}")
        cfg = JOINT_CONFIGS[joint_name]
        return float(max(cfg["min_angle"], min(cfg["max_angle"], float(angle))))

    def _set_joint_angle(self, joint_name: str, angle: float) -> float:
        if joint_name not in JOINT_CONFIGS:
            raise DirectServoError(f"Khong tim thay joint: {joint_name}")
        cfg = JOINT_CONFIGS[joint_name]
        safe_angle = self._clamp(joint_name, angle)
        kit = self._ensure_kit()
        kit.servo[cfg["channel"]].angle = safe_angle
        self._last_angles[joint_name] = safe_angle
        return safe_angle

    @staticmethod
    def _step_count(start: float, end: float, speed_dps: float) -> int:
        delta = abs(end - start)
        if speed_dps <= 0 or delta <= 0:
            return 1
        return max(1, int(round((delta / speed_dps) / 0.02)))

    def _resolve_joint_speed(
        self,
        joint_name: str,
        speed_dps: float | None = None,
        speed_map: Dict[str, float] | None = None,
    ) -> float:
        if speed_map and joint_name in speed_map:
            candidate = speed_map[joint_name]
            if isinstance(candidate, (int, float)) and float(candidate) > 0:
                return float(candidate)
        if isinstance(speed_dps, (int, float)) and float(speed_dps) > 0:
            return float(speed_dps)
        if joint_name in self.joint_speed_dps and float(self.joint_speed_dps[joint_name]) > 0:
            return float(self.joint_speed_dps[joint_name])
        return float(self.default_speed_dps)

    def _move_smooth(self, joint_name: str, target: float, speed_dps: float | None = None) -> float:
        target = self._clamp(joint_name, target)
        current = self._last_angles.get(joint_name)
        if current is None:
            return self._set_joint_angle(joint_name, target)

        resolved_speed = self._resolve_joint_speed(joint_name, speed_dps=speed_dps)
        steps = self._step_count(float(current), target, resolved_speed)
        if steps <= 1:
            return self._set_joint_angle(joint_name, target)

        for idx in range(1, steps + 1):
            ratio = idx / steps
            value = float(current) + (target - float(current)) * ratio
            self._set_joint_angle(joint_name, value)
            time.sleep(0.02)
        return target

    def _assume_arm_joints_at_pose(self, pose: Dict[str, float]) -> None:
        for joint_name, angle in pose.items():
            if joint_name in JOINT_CONFIGS and joint_name != "CH_5":
                self._last_angles[joint_name] = self._clamp(joint_name, float(angle))

    def apply_angles(
        self,
        angles: Dict[str, float],
        step_delay_ms: int = 0,
        joint_order: List[str] | None = None,
        motion_steps: List[List[str]] | None = None,
        speed_dps: float | None = None,
        speed_map: Dict[str, float] | None = None,
    ) -> Dict[str, float]:
        applied: Dict[str, float] = {}
        valid_angles = {name: float(value) for name, value in angles.items() if name in JOINT_CONFIGS}
        if not valid_angles:
            return applied

        base_order = (
            [name for name in joint_order if name in valid_angles]
            if joint_order
            else [name for name, _ in sorted(valid_angles.items(), key=lambda item: JOINT_CONFIGS[item[0]]["channel"])]
        )
        remaining = [name for name in valid_angles if name not in base_order]
        if remaining:
            remaining.sort(key=lambda name: JOINT_CONFIGS[name]["channel"])
            base_order.extend(remaining)

        normalized_steps: List[List[str]] = []
        used: set[str] = set()
        for group in motion_steps or []:
            if not isinstance(group, list):
                continue
            normalized_group: List[str] = []
            for name in group:
                if name in valid_angles and name not in normalized_group:
                    normalized_group.append(name)
            if normalized_group:
                normalized_steps.append(normalized_group)
                used.update(normalized_group)
        for name in base_order:
            if name not in used:
                normalized_steps.append([name])

        self._ensure_kit()
        for group in normalized_steps:
            if len(group) == 1:
                joint_name = group[0]
                resolved_speed = self._resolve_joint_speed(
                    joint_name,
                    speed_dps=speed_dps,
                    speed_map=speed_map,
                )
                applied[joint_name] = self._move_smooth(
                    joint_name,
                    valid_angles[joint_name],
                    speed_dps=resolved_speed,
                )
            else:
                start_event = threading.Event()
                errors: List[Exception] = []
                errors_lock = threading.Lock()

                def worker(joint_name: str) -> None:
                    try:
                        start_event.wait()
                        resolved_speed = self._resolve_joint_speed(
                            joint_name,
                            speed_dps=speed_dps,
                            speed_map=speed_map,
                        )
                        applied[joint_name] = self._move_smooth(
                            joint_name,
                            valid_angles[joint_name],
                            speed_dps=resolved_speed,
                        )
                    except Exception as exc:  # noqa: BLE001
                        with errors_lock:
                            errors.append(exc)

                threads = [threading.Thread(target=worker, args=(joint_name,), daemon=True) for joint_name in group]
                for thread in threads:
                    thread.start()
                start_event.set()
                for thread in threads:
                    thread.join()
                if errors:
                    raise errors[0]

            if step_delay_ms > 0:
                time.sleep(step_delay_ms / 1000.0)
        return applied

    def _apply_arm_with_ch1_half_then_ch2_to_ch4(
        self,
        arm_angles: Dict[str, float],
        step_delay_ms: int = 0,
    ) -> Dict[str, float]:
        applied: Dict[str, float] = {}
        arm_only = {
            name: float(value)
            for name, value in arm_angles.items()
            if name in JOINT_CONFIGS and name != "CH_5"
        }
        if not arm_only:
            return applied

        def apply_joint(name: str, value: float) -> None:
            applied[name] = self._set_joint_angle(name, value)
            if step_delay_ms > 0:
                time.sleep(step_delay_ms / 1000.0)

        # 1) Base first.
        if "CH_0" in arm_only:
            apply_joint("CH_0", arm_only["CH_0"])

        # 2) CH_1 goes to half path first.
        if "CH_1" in arm_only:
            current = self._last_angles.get("CH_1")
            target = arm_only["CH_1"]
            if current is None:
                half = target
            else:
                half = float(current) + (target - float(current)) * 0.5
            apply_joint("CH_1", half)

        # 3) Then run CH_2..CH_4.
        for joint_name in ("CH_2", "CH_3", "CH_4"):
            if joint_name in arm_only:
                apply_joint(joint_name, arm_only[joint_name])

        # 4) Finalize CH_1 at target.
        if "CH_1" in arm_only:
            apply_joint("CH_1", arm_only["CH_1"])

        # 5) Any remaining arm joints.
        for joint_name, value in sorted(arm_only.items(), key=lambda item: JOINT_CONFIGS[item[0]]["channel"]):
            if joint_name in {"CH_0", "CH_1", "CH_2", "CH_3", "CH_4"}:
                continue
            apply_joint(joint_name, value)

        return applied

    def set_gripper(self, close: bool) -> Dict[str, float]:
        target = self.gripper_close_angle if close else self.gripper_open_angle
        angle = self._set_joint_angle("CH_5", target)
        return {"CH_5": angle}

    def release_gripper(self) -> Dict[str, float]:
        angle = self._set_joint_angle("CH_5", self.gripper_release_angle)
        return {"CH_5": angle}

    def release_joint(self, joint_name: str) -> None:
        if joint_name not in JOINT_CONFIGS:
            raise DirectServoError(f"Khong tim thay joint: {joint_name}")
        if self._kit is None:
            return
        cfg = JOINT_CONFIGS[joint_name]
        self._kit.servo[cfg["channel"]].angle = None
        self._last_angles[joint_name] = None

    def release_all(self) -> None:
        if self._kit is None:
            return
        for joint_name in JOINT_CONFIGS:
            self.release_joint(joint_name)

    def shutdown_safe(self) -> Dict[str, object]:
        if self._kit is None:
            return {"moved_to_pre_stop": False, "released": False}
        pose_result: Dict[str, object] | None = None
        try:
            pose_result = self.apply_pose_name(self.pre_stop_pose_name, step_delay_ms=self.step_delay_ms)
            moved = True
        except DirectServoError:
            moved = False
        self.release_all()
        return {
            "moved_to_pre_stop": moved,
            "pre_stop_pose": self.pre_stop_pose_name,
            "pose": pose_result,
            "released": True,
        }

    def _load_poses_from_file(self) -> Dict[str, Dict[str, float]]:
        if not self.pose_file.exists():
            raise DirectServoError(f"Khong tim thay file pose local: {self.pose_file}")
        raw = yaml.safe_load(self.pose_file.read_text(encoding="utf-8")) or {}
        if not isinstance(raw, dict):
            raise DirectServoError(f"File pose local khong hop le: {self.pose_file}")
        poses = raw.get("poses", {})
        if not isinstance(poses, dict):
            raise DirectServoError(f"File pose local thieu key 'poses': {self.pose_file}")
        result: Dict[str, Dict[str, float]] = {}
        for pose_name, angles in poses.items():
            if not isinstance(angles, dict):
                continue
            result[str(pose_name)] = {str(k): float(v) for k, v in angles.items()}
        if not result:
            raise DirectServoError(f"Khong co pose hop le trong file: {self.pose_file}")
        return result

    def fetch_poses(self) -> Dict[str, Dict[str, float]]:
        return self._load_poses_from_file()

    def save_pose_cache(self, poses: Dict[str, Dict[str, float]]) -> Path:
        self.pose_cache_file.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "poses": poses,
            "source_api": "local_pose_file",
            "source_file": str(self.pose_file),
        }
        self.pose_cache_file.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return self.pose_cache_file

    def sync_poses_from_api(self) -> Dict[str, object]:
        poses = self.fetch_poses()
        cache_path = self.save_pose_cache(poses)
        return {
            "pose_names": sorted(poses.keys()),
            "pose_count": len(poses),
            "cache_file": str(cache_path),
        }

    def apply_pose_name(self, pose_name: str, step_delay_ms: int = 20) -> Dict[str, object]:
        poses = self.fetch_poses()
        self.save_pose_cache(poses)
        if pose_name not in poses:
            raise DirectServoError(f"Khong tim thay pose '{pose_name}' trong file pose local")
        applied = self.apply_angles(poses[pose_name], step_delay_ms=step_delay_ms)
        return {"pose_name": pose_name, "applied": applied}

    def run_pick_preview(self, pose_name: str | None = None, step_delay_ms: int | None = None) -> Dict[str, object]:
        effective_delay = self.step_delay_ms if step_delay_ms is None else step_delay_ms
        effective_pose_name = pose_name or self.pick_pose_name
        poses = self.fetch_poses()
        self.save_pose_cache(poses)
        if effective_pose_name not in poses:
            raise DirectServoError(f"Khong tim thay pose '{effective_pose_name}' trong file pose local")
        if "start_pose" not in poses:
            raise DirectServoError("Khong tim thay pose 'start_pose' trong file pose local")

        pose = poses[effective_pose_name]
        arm_order = self.pick_arm_joint_order or ARM_JOINT_ORDER
        arm_steps = self.pick_arm_motion_steps or None
        print(
            f"[servo] run_pick_preview pose={effective_pose_name} "
            f"order={arm_order} steps={arm_steps} speed_map={self.joint_speed_dps} angles={pose}"
        )
        start_pose = poses["start_pose"]
        start_arm = {name: angle for name, angle in start_pose.items() if name != "CH_5"}
        start_result = self.apply_angles(
            start_arm,
            step_delay_ms=effective_delay,
            joint_order=arm_order,
            motion_steps=arm_steps,
            speed_map=self.joint_speed_dps,
        )
        open_result = self.set_gripper(close=False)
        arm_angles = {name: angle for name, angle in pose.items() if name != "CH_5"}
        arm_result = self.apply_angles(
            arm_angles,
            step_delay_ms=effective_delay,
            joint_order=arm_order,
            motion_steps=arm_steps,
            speed_map=self.joint_speed_dps,
        )
        close_result = self.set_gripper(close=True)
        return_angles = {name: angle for name, angle in start_pose.items() if name != "CH_5"}
        return_result = self.apply_angles(
            return_angles,
            step_delay_ms=effective_delay,
            joint_order=arm_order,
            motion_steps=arm_steps,
            speed_map=self.joint_speed_dps,
        )
        return {
            "flow": f"open_gripper_apply_{effective_pose_name}_close_gripper_return_start_pose",
            "pose_name": effective_pose_name,
            "start_arm": start_result,
            "gripper_open": open_result,
            "arm": arm_result,
            "gripper_close": close_result,
            "return_start": return_result,
        }

    def available_pose_names(self) -> List[str]:
        poses = self.fetch_poses()
        self.save_pose_cache(poses)
        return sorted(poses.keys())
