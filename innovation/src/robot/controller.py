"""Pose → direct servo control with async worker thread."""

from __future__ import annotations

import queue
import threading
import time
from dataclasses import dataclass, field
from typing import Dict, Optional, Set

import numpy as np

from src.config_loader import get_config
from src.hardware.direct_backend import RobotBackendError, ServoBackend
from src.mapping.calibration import SyncCalibration, gripper_servo_angle, pose_signals_to_robot_targets
from src.mapping.joint_mapper import extract_pose_signals, reset_gripper_detector
from src.robot.preset_motion import (
    seed_start_pose_from_pre_stop,
    seed_unknown_joint_references,
)
from src.safety.deadzone import PoseSignalDeadzone
from src.safety.limits import get_output_limits


@dataclass
class RobotStatus:
    connected: bool = False
    enabled: bool = False
    emergency_stopped: bool = False
    last_error: str = ""
    last_targets: Dict[str, float] = field(default_factory=dict)
    last_applied: Dict[str, float] = field(default_factory=dict)


class RobotController:
    def __init__(self, backend: ServoBackend) -> None:
        self.backend = backend
        self.status = RobotStatus()
        cfg = get_config()
        self._joint_channels = cfg.joint_channels
        self._smooth: Dict[str, float] = {}
        self._sync_cal = SyncCalibration(pose_ref={}, robot_ref={})
        self._enabled_joints: Dict[str, bool] = {name: False for name in self._joint_channels}
        self._deadzone = PoseSignalDeadzone()
        self._last_grip_closed: Optional[bool] = None
        self._cmd_queue: queue.Queue[Dict[str, float]] = queue.Queue(maxsize=1)
        self._worker_running = True
        self._last_send = 0.0
        self._min_interval = 1.0 / max(cfg.control_rate_hz, 1.0)
        self._smooth_alpha = cfg.smooth_alpha
        self._follow_min_deg = 1.5
        self._worker = threading.Thread(target=self._send_loop, name="RobotSend", daemon=True)
        self._worker.start()
        self._start_pose_requires_pre_reference = True

    def _servo_runtime(self):
        return getattr(self.backend, "runtime", None)

    def shutdown(self) -> None:
        self._worker_running = False
        self.status.enabled = False
        if self._worker.is_alive():
            self._worker.join(timeout=2.0)
        self.backend.close()

    def connect(self) -> bool:
        try:
            self.backend.connect()
            limits = {name: get_output_limits(name) for name in self._joint_channels}
            self.status.connected = True
            self.status.emergency_stopped = self.backend.emergency_stopped
            self.status.last_error = ""
            print("[robot] Joint limits:", limits)
            return True
        except Exception as exc:
            self.status.connected = False
            self.status.last_error = str(exc)
            return False

    def set_joint_enabled(self, joint_name: str, enabled: bool) -> None:
        if joint_name not in self._enabled_joints:
            return
        self._enabled_joints[joint_name] = enabled
        if not enabled:
            self._smooth.pop(joint_name, None)
            self.status.last_targets.pop(joint_name, None)
            self.status.last_applied.pop(joint_name, None)
            if self.status.connected:
                try:
                    self.backend.release_joint(joint_name)
                except Exception:
                    # Keep UI flow smooth even if a single release call fails.
                    pass

    def set_all_joints_enabled(self, enabled: bool) -> None:
        for name in self._enabled_joints:
            self.set_joint_enabled(name, enabled)

    def get_enabled_joints(self) -> Dict[str, bool]:
        return dict(self._enabled_joints)

    def _any_joint_enabled(self) -> bool:
        return any(self._enabled_joints.values())

    def _active_control_joints(self) -> Set[str]:
        return {name for name, on in self._enabled_joints.items() if on}

    def set_enabled(self, enabled: bool) -> None:
        if enabled:
            self.status.enabled = True
        else:
            self.status.enabled = False
            self._deadzone.reset()
            reset_gripper_detector()
            self._last_grip_closed = None
            self._smooth.clear()
            while not self._cmd_queue.empty():
                try:
                    self._cmd_queue.get_nowait()
                except queue.Empty:
                    break

    def emergency_stop(self) -> None:
        try:
            self.backend.emergency_stop()
            self.status.emergency_stopped = True
            self.status.enabled = False
            self._deadzone.reset()
            reset_gripper_detector()
            self._last_grip_closed = None
            self.status.last_error = ""
            self._start_pose_requires_pre_reference = True
        except Exception as exc:
            self.status.last_error = str(exc)

    def emergency_reset(self) -> None:
        try:
            self.backend.emergency_reset()
            self.status.emergency_stopped = self.backend.emergency_stopped
            self.status.last_error = ""
        except Exception as exc:
            self.status.last_error = str(exc)

    def release_all(self) -> None:
        try:
            self.backend.release_all()
            self._smooth.clear()
        except Exception as exc:
            self.status.last_error = str(exc)

    def apply_preset_pose(self, pose_key: str) -> tuple[bool, str]:
        """Move all configured joints to a named preset pose (blocking)."""
        cfg = get_config()
        preset = cfg.robot_poses.get_pose(pose_key)
        if preset is None:
            return False, f"Không tìm thấy pose: {pose_key}"
        if not self.status.connected:
            return False, "Chưa kết nối servo"
        if self.status.emergency_stopped:
            return False, "E-STOP đang active"
        targets = {
            name: float(angle)
            for name, angle in preset.angles.items()
            if name in self._joint_channels
        }
        if not targets:
            return False, f"Pose {pose_key} không có khớp hợp lệ"
        while not self._cmd_queue.empty():
            try:
                self._cmd_queue.get_nowait()
            except queue.Empty:
                break
        joint_names = list(targets.keys())
        rp = cfg.robot_poses
        runtime = self._servo_runtime()
        if runtime is not None and rp.seed_start_from_pre_stop:
            self._start_pose_requires_pre_reference = seed_start_pose_from_pre_stop(
                runtime,
                rp,
                pose_key,
                joint_names,
                requires_pre_reference=self._start_pose_requires_pre_reference,
            )
            seed_unknown_joint_references(runtime, rp, joint_names)
        try:
            result = self.backend.move_joints(
                targets,
                step_delay_ms=0,
                speed_dps=None,
                speed_map=None,
                speed_profile_map=None,
            )
            applied = result.get("applied", targets)
            self.status.last_applied = dict(applied)
            for name, angle in applied.items():
                self._smooth[name] = float(angle)
            self.status.last_error = ""
            return True, f"Đã áp dụng {pose_key}"
        except RobotBackendError as exc:
            self.status.last_error = str(exc)
            if exc.locked:
                self.status.emergency_stopped = True
                self.status.enabled = False
            return False, str(exc)
        except Exception as exc:
            self.status.last_error = str(exc)
            return False, str(exc)

    def _smooth_targets(self, targets: Dict[str, float]) -> Dict[str, float]:
        out: Dict[str, float] = {}
        alpha = float(np.clip(self._smooth_alpha, 0.0, 0.99))
        pose_to_servo = get_config().pose_to_servo
        for name, target in targets.items():
            if pose_to_servo.get(name, {}).get("mode") == "gripper_binary":
                snapped = self.backend.clamp_angle(name, target)
                self._smooth[name] = snapped
                out[name] = snapped
                continue
            prev = self._smooth.get(name, target)
            smoothed = alpha * prev + (1.0 - alpha) * target
            self._smooth[name] = smoothed
            out[name] = self.backend.clamp_angle(name, smoothed)
        return out

    def _gripper_needs_update(self, signals: dict, active: Set[str]) -> bool:
        if "CH_5" not in active:
            return False
        closed = signals.get("grip_closed")
        if closed is None:
            return False
        desired = gripper_servo_angle(bool(closed))
        applied = self.status.last_applied.get("CH_5")
        if applied is None:
            return True
        return abs(float(applied) - desired) > 0.5

    def _grip_state_changed(self, signals: dict, active: Set[str]) -> bool:
        if "CH_5" not in active:
            return False
        closed = signals.get("grip_closed")
        if closed is None:
            return False
        closed = bool(closed)
        if self._last_grip_closed is None:
            self._last_grip_closed = closed
            return True
        changed = closed != self._last_grip_closed
        self._last_grip_closed = closed
        return changed

    def _live_mapping_signals(self, signals: dict, filtered: dict) -> dict:
        """Deadzone chỉ dùng để quyết định có gửi lệnh; mapping luôn lấy pose thật."""
        out = dict(filtered)
        for key, val in signals.items():
            if val is not None and not isinstance(val, bool):
                out[key] = val
        return out

    def _should_send_pose_update(
        self,
        signals: dict,
        active: Set[str],
        grip_changed: bool,
        grip_pending: bool,
    ) -> bool:
        if grip_changed or grip_pending:
            return True
        other_joints = active - {"CH_5"}
        if self._deadzone.any_moving_for_joints(other_joints, signals):
            return True
        raw_targets = pose_signals_to_robot_targets(signals, self._sync_cal, only_joints=active)
        if not raw_targets:
            return False
        for joint, target in raw_targets.items():
            if joint == "CH_5":
                continue
            applied = self.status.last_applied.get(joint)
            if applied is None:
                return True
            if abs(target - applied) >= self._follow_min_deg:
                return True
        return False

    def _enqueue_targets(self, targets: Dict[str, float]) -> None:
        try:
            self._cmd_queue.put_nowait(targets)
        except queue.Full:
            try:
                self._cmd_queue.get_nowait()
            except queue.Empty:
                pass
            self._cmd_queue.put_nowait(targets)

    def update_from_pose(self, raw_angles, kpts, scores, frame_width, active_arm=None) -> None:
        del frame_width
        if not self.status.enabled or active_arm != "right":
            return
        signals = extract_pose_signals(raw_angles, kpts, scores, active_arm)
        if signals is None or not self._any_joint_enabled():
            return
        active = self._active_control_joints()
        if not active:
            return
        now = time.perf_counter()
        filtered = self._deadzone.filter(signals, now)
        if "grip_closed" in signals:
            filtered["grip_closed"] = signals["grip_closed"]
        grip_changed = self._grip_state_changed(signals, active)
        grip_pending = self._gripper_needs_update(signals, active)
        if not self._should_send_pose_update(signals, active, grip_changed, grip_pending):
            return
        mapping_signals = self._live_mapping_signals(signals, filtered)
        if "grip_closed" in signals:
            mapping_signals["grip_closed"] = signals["grip_closed"]
        targets = pose_signals_to_robot_targets(mapping_signals, self._sync_cal, only_joints=active)
        if not targets:
            return
        self.status.last_targets = dict(targets)
        self._enqueue_targets(self._smooth_targets(targets))

    def _send_loop(self) -> None:
        while self._worker_running:
            try:
                targets = self._cmd_queue.get(timeout=0.05)
            except queue.Empty:
                continue
            while True:
                try:
                    targets = self._cmd_queue.get_nowait()
                except queue.Empty:
                    break
            now = time.perf_counter()
            wait = self._min_interval - (now - self._last_send)
            if wait > 0:
                time.sleep(wait)
            try:
                snap = {"CH_5"} if "CH_5" in targets else None
                result = self.backend.move_joints(
                    targets,
                    step_delay_ms=0,
                    teleop=True,
                    teleop_interval_s=self._min_interval,
                    teleop_snap_joints=snap,
                )
                self.status.connected = True
                self.status.emergency_stopped = self.backend.emergency_stopped
                self.status.last_applied = result.get("applied", targets)
                self.status.last_error = ""
                self._last_send = time.perf_counter()
            except RobotBackendError as exc:
                self.status.last_error = str(exc)
                if exc.locked:
                    self.status.emergency_stopped = True
                    self.status.enabled = False
            except Exception as exc:
                self.status.last_error = str(exc)
