"""Điều phối pose → HTTP API robot — gửi lệnh async, không block PoseThread."""

from __future__ import annotations

import queue
import threading
import time
from dataclasses import dataclass, field
from typing import Dict, Optional, Set

import numpy as np

from joint_mapper import extract_pose_signals, reset_gripper_detector
from robot_calibration import SyncCalibration, pose_signals_to_robot_targets, signal_key_for_joint, try_calibrate_joint
from robot_client import RobotApiError, RobotClient
from pose_deadzone import PoseSignalDeadzone
from robot_config import (
    CONTROL_RATE_HZ,
    JOINT_CHANNELS,
    MIN_KPT_SCORE,
    SMOOTH_ALPHA,
    STEP_DELAY_MS,
)
from robot_limits import get_output_limits, load_joint_limits_from_api


@dataclass
class RobotStatus:
    connected: bool = False
    enabled: bool = False
    calibrated: bool = False
    emergency_stopped: bool = False
    last_error: str = ""
    last_targets: Dict[str, float] = field(default_factory=dict)
    last_applied: Dict[str, float] = field(default_factory=dict)


class RobotController:
    """Gửi lệnh Jetson qua worker thread — PoseThread chỉ enqueue, không chờ HTTP."""

    def __init__(self, client: RobotClient | None = None) -> None:
        self.client = client or RobotClient()
        self.status = RobotStatus()
        self._smooth: Dict[str, float] = {}
        self._sync_cal: Optional[SyncCalibration] = None
        self._enabled_joints: Dict[str, bool] = {name: False for name in JOINT_CHANNELS}
        self._calibrated_joints: Set[str] = set()
        self._pending_calibrate: Set[str] = set()
        self._deadzone = PoseSignalDeadzone()
        self._last_grip_closed: Optional[bool] = None
        self._cmd_queue: queue.Queue[Dict[str, float]] = queue.Queue(maxsize=1)
        self._worker_running = True
        self._last_send = 0.0
        self._min_interval = 1.0 / max(CONTROL_RATE_HZ, 1.0)
        self._worker = threading.Thread(target=self._send_loop, name="RobotSend", daemon=True)
        self._worker.start()

    def shutdown(self) -> None:
        self._worker_running = False
        self.status.enabled = False
        self.status.calibrated = False
        if self._worker.is_alive():
            self._worker.join(timeout=2.0)

    def connect(self) -> bool:
        try:
            self.client.health()
            limits = load_joint_limits_from_api(self.client)
            self.status.connected = True
            self.status.emergency_stopped = self.client.emergency_stopped
            self.status.last_error = ""
            print("[robot] Giới hạn góc từ API:", limits)
            return True
        except RobotApiError as exc:
            self.status.connected = False
            self.status.last_error = str(exc)
            return False

    def _fetch_robot_angles(self) -> Optional[Dict[str, float]]:
        try:
            data = self.client.get_joints()
            joints = data.get("joints", {})
            angles: Dict[str, float] = {}
            for name, info in joints.items():
                angle = info.get("angle")
                if angle is not None:
                    angles[name] = float(angle)
                else:
                    lo, hi = get_output_limits(name)
                    angles[name] = (lo + hi) / 2.0
            return angles if angles else None
        except RobotApiError as exc:
            self.status.last_error = str(exc)
            return None

    def _ensure_sync_cal(self) -> SyncCalibration:
        if self._sync_cal is None:
            self._sync_cal = SyncCalibration(pose_ref={}, robot_ref={})
        return self._sync_cal

    def _queue_recalibrate(self, joint_name: str) -> None:
        if self._enabled_joints.get(joint_name):
            self._pending_calibrate.add(joint_name)
            self._calibrated_joints.discard(joint_name)

    def _update_calibrated_flag(self) -> None:
        self.status.calibrated = bool(self._calibrated_joints)

    def set_joint_enabled(self, joint_name: str, enabled: bool) -> None:
        if joint_name not in self._enabled_joints:
            return
        self._enabled_joints[joint_name] = enabled
        if enabled:
            if self.status.enabled:
                self._queue_recalibrate(joint_name)
                self.status.last_error = f"Đang căn mốc {joint_name}..."
        else:
            self._pending_calibrate.discard(joint_name)
            self._calibrated_joints.discard(joint_name)
            self._smooth.pop(joint_name, None)
            self._update_calibrated_flag()
            if not self._any_joint_enabled():
                self.status.last_error = ""

    def set_all_joints_enabled(self, enabled: bool) -> None:
        for name in self._enabled_joints:
            self.set_joint_enabled(name, enabled)

    def get_enabled_joints(self) -> Dict[str, bool]:
        return dict(self._enabled_joints)

    def _any_joint_enabled(self) -> bool:
        return any(self._enabled_joints.values())

    def _active_control_joints(self) -> Set[str]:
        return {
            name
            for name, on in self._enabled_joints.items()
            if on and name in self._calibrated_joints
        }

    def _process_pending_calibration(
        self,
        signals: Dict[str, Optional[float]],
        robot_angles: Dict[str, float],
    ) -> None:
        if not self._pending_calibrate:
            return

        cal = self._ensure_sync_cal()
        for joint_name in list(self._pending_calibrate):
            if not self._enabled_joints.get(joint_name):
                self._pending_calibrate.discard(joint_name)
                continue
            angle = robot_angles.get(joint_name)
            if angle is None:
                continue
            if not try_calibrate_joint(joint_name, signals, angle, cal):
                continue
            self._smooth[joint_name] = float(angle)
            self._calibrated_joints.add(joint_name)
            self._pending_calibrate.discard(joint_name)
            sig = signal_key_for_joint(joint_name)
            if sig:
                val = signals.get(sig)
                if val is not None:
                    self._deadzone.anchor_signal(sig, float(val))
            print(f"[robot] Đã căn mốc {joint_name}: pose↔{angle:.1f}°")

        self._update_calibrated_flag()
        if self._pending_calibrate:
            pending = ", ".join(sorted(self._pending_calibrate))
            self.status.last_error = f"Đang chờ tín hiệu: {pending}"
        elif self._calibrated_joints:
            self.status.last_error = ""

    def request_sync_zero(self) -> None:
        """Căn lại mốc cho tất cả khớp đang bật."""
        if not self.status.enabled:
            self.status.last_error = "Bật điều khiển robot trước"
            return
        if not self._any_joint_enabled():
            self.status.last_error = "Chọn ít nhất một khớp để căn mốc"
            return
        for name, on in self._enabled_joints.items():
            if on:
                self._queue_recalibrate(name)
        self.status.last_error = "Đang căn lại mốc các khớp đã chọn..."
        print("[robot] Yêu cầu căn lại mốc các khớp đang bật")

    def set_enabled(self, enabled: bool) -> None:
        if enabled:
            self.status.enabled = True
            self.status.last_error = ""
            for name, on in self._enabled_joints.items():
                if on:
                    self._queue_recalibrate(name)
            print("[robot] Điều khiển bật — tích khớp để bắt đầu (tự căn mốc)")
        else:
            self.status.enabled = False
            self.status.calibrated = False
            self._pending_calibrate.clear()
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
            self.client.emergency_stop()
            self.status.emergency_stopped = True
            self.status.enabled = False
            self.status.calibrated = False
            self._pending_calibrate.clear()
            self._deadzone.reset()
            reset_gripper_detector()
            self._last_grip_closed = None
            self.status.last_error = ""
        except RobotApiError as exc:
            self.status.last_error = str(exc)

    def emergency_reset(self) -> None:
        try:
            self.client.emergency_reset()
            self.status.emergency_stopped = self.client.emergency_stopped
            self.status.last_error = ""
        except RobotApiError as exc:
            self.status.last_error = str(exc)

    def release_all(self) -> None:
        try:
            self.client.release_all()
            self._smooth.clear()
            self.status.last_error = ""
        except RobotApiError as exc:
            self.status.last_error = str(exc)

    def _smooth_targets(self, targets: Dict[str, float]) -> Dict[str, float]:
        out: Dict[str, float] = {}
        alpha = float(np.clip(SMOOTH_ALPHA, 0.0, 0.99))
        for name, target in targets.items():
            prev = self._smooth.get(name, target)
            smoothed = alpha * prev + (1.0 - alpha) * target
            self._smooth[name] = smoothed
            out[name] = self.client.clamp_angle(name, smoothed)
        return out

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

    def _enqueue_targets(self, targets: Dict[str, float]) -> None:
        try:
            self._cmd_queue.put_nowait(targets)
        except queue.Full:
            try:
                self._cmd_queue.get_nowait()
            except queue.Empty:
                pass
            self._cmd_queue.put_nowait(targets)

    def update_from_pose(
        self,
        raw_angles: Dict[str, Optional[float]],
        kpts: np.ndarray,
        scores: np.ndarray,
        frame_width: int,
        active_arm: Optional[str] = None,
    ) -> None:
        if not self.status.enabled or active_arm != "right":
            return

        signals = extract_pose_signals(
            raw_angles, kpts, scores, active_arm, kpt_thr=MIN_KPT_SCORE
        )
        if signals is None:
            return

        if not self._any_joint_enabled():
            return

        if self._pending_calibrate:
            robot_angles = self._fetch_robot_angles()
            if robot_angles is None:
                return
            self._process_pending_calibration(signals, robot_angles)

        active = self._active_control_joints()
        if not active or self._sync_cal is None:
            return

        now = time.perf_counter()
        other_joints = active - {"CH_5"}
        grip_changed = self._grip_state_changed(signals, active)
        if not grip_changed and not self._deadzone.any_moving_for_joints(other_joints, signals):
            return

        filtered = self._deadzone.filter(signals, now)
        if "grip_closed" in signals:
            filtered["grip_closed"] = signals["grip_closed"]
        targets = pose_signals_to_robot_targets(
            filtered,
            self._sync_cal,
            only_joints=active,
        )
        if not targets:
            return

        self.status.last_targets = dict(targets)
        smoothed = self._smooth_targets(targets)
        self._enqueue_targets(smoothed)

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
                result = self.client.move_joints(targets, step_delay_ms=STEP_DELAY_MS)
                self.status.connected = True
                self.status.emergency_stopped = self.client.emergency_stopped
                self.status.last_applied = result.get("applied", targets)
                self.status.last_error = ""
                self._last_send = time.perf_counter()
            except RobotApiError as exc:
                self.status.last_error = str(exc)
                if exc.status_code == 423:
                    self.status.emergency_stopped = True
                    self.status.enabled = False
                    self.status.calibrated = False
                    self._pending_calibrate.clear()
