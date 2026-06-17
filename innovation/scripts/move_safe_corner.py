#!/usr/bin/env python3
"""Snap robot instantly (no speed limit) to a preset pose within safe joint limits."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.config_loader import get_config
from src.hardware.direct_backend import RobotBackendError
from src.hardware.factory import create_servo_backend
from src.safety.limits import get_output_limits


def build_targets(pose_key: str) -> tuple[dict[str, float], dict[str, float]]:
    """Return (requested, clamped) joint angles for a named preset pose."""
    cfg = get_config()
    rp = cfg.robot_poses
    preset = rp.get_pose(pose_key)
    if preset is None:
        raise KeyError(f"Không tìm thấy pose: {pose_key}")

    joint_channels = cfg.joint_channels
    requested = {
        name: float(angle)
        for name, angle in preset.angles.items()
        if name in joint_channels
    }
    if not requested:
        raise ValueError(f"Pose {pose_key} không có khớp hợp lệ")

    clamped = {name: angle for name, angle in requested.items()}
    return requested, clamped


def apply_instant_pose(backend, pose_key: str) -> tuple[bool, str, dict[str, float]]:
    """Move all joints instantly to a preset pose, clamped to safe limits."""
    if backend.emergency_stopped:
        return False, "E-STOP đang active", {}

    try:
        requested, targets = build_targets(pose_key)
    except (KeyError, ValueError) as exc:
        return False, str(exc), {}

    applied_targets = {
        name: backend.clamp_angle(name, angle)
        for name, angle in targets.items()
    }
    clamped_joints = [
        name
        for name, angle in requested.items()
        if abs(angle - applied_targets[name]) > 0.01
    ]

    try:
        result = backend.move_joints(
            applied_targets,
            teleop=True,
            teleop_snap_joints=set(applied_targets.keys()),
        )
        applied = dict(result.get("applied", applied_targets))
        message = f"Đã snap tức thì tới {pose_key}"
        if clamped_joints:
            message += f" (clamp: {', '.join(clamped_joints)})"
        return True, message, applied
    except RobotBackendError as exc:
        return False, str(exc), {}
    except Exception as exc:
        return False, str(exc), {}


def print_pose_limits(pose_key: str) -> None:
    cfg = get_config()
    preset = cfg.robot_poses.get_pose(pose_key)
    if preset is None:
        print(f"[safe] pose không tồn tại: {pose_key}")
        return
    print(f"[safe] pose={pose_key}")
    for name, angle in sorted(preset.angles.items()):
        lo, hi = get_output_limits(name)
        status = "OK" if lo <= angle <= hi else "OUT"
        print(f"  {name}: {angle:.1f}°  safe=[{lo:.1f}, {hi:.1f}]  {status}")


def main() -> int:
    cfg = get_config()
    rp = cfg.robot_poses
    default_pose = rp.pre_stop_pose_key

    parser = argparse.ArgumentParser(
        description=(
            "Snap robot tức thì (không giới hạn tốc độ) tới một preset pose "
            "trong góc an toàn (resources/config/robot_poses.yaml)."
        )
    )
    parser.add_argument(
        "--pose",
        default=default_pose,
        help=f"Tên preset pose (mặc định: {default_pose})",
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="Liệt kê các preset pose và kiểm tra nằm trong giới hạn an toàn",
    )
    args = parser.parse_args()

    if args.list:
        for key in sorted(rp.poses.keys()):
            print_pose_limits(key)
        return 0

    print(f"[safe] pose={args.pose} mode=instant (no speed limit)")

    backend = create_servo_backend()
    try:
        if not backend.connect():
            print("[safe] FAIL: cannot connect servo backend")
            return 1

        ok, message, applied = apply_instant_pose(backend, args.pose)
        status = "OK" if ok else "FAIL"
        print(f"[safe] {status} — {message}")
        if ok:
            print(f"[safe] applied={applied}")
        return 0 if ok else 1
    finally:
        backend.close()


if __name__ == "__main__":
    raise SystemExit(main())
