#!/usr/bin/env python3
"""Move robot between start_pose and pre_stop_pose presets (no GUI)."""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.config_loader import get_config
from src.hardware.direct_backend import RobotBackendError
from src.hardware.factory import create_servo_backend
from src.robot.preset_motion import (
    effective_speed_map,
    seed_start_pose_from_pre_stop,
    seed_unknown_joint_references,
)


def apply_preset_pose(backend, pose_key: str, *, requires_pre_reference: bool) -> tuple[bool, str, dict, bool]:
    """Apply a named preset pose. Returns (ok, message, applied, requires_pre_reference)."""
    cfg = get_config()
    rp = cfg.robot_poses
    preset = rp.get_pose(pose_key)
    if preset is None:
        return False, f"Không tìm thấy pose: {pose_key}", {}, requires_pre_reference

    joint_channels = cfg.joint_channels
    targets = {
        name: float(angle)
        for name, angle in preset.angles.items()
        if name in joint_channels
    }
    if not targets:
        return False, f"Pose {pose_key} không có khớp hợp lệ", {}, requires_pre_reference

    if backend.emergency_stopped:
        return False, "E-STOP đang active", {}, requires_pre_reference

    joint_names = list(targets.keys())
    runtime = getattr(backend, "runtime", None)
    if runtime is not None and rp.seed_start_from_pre_stop:
        requires_pre_reference = seed_start_pose_from_pre_stop(
            runtime,
            rp,
            pose_key,
            joint_names,
            requires_pre_reference=requires_pre_reference,
        )
        seed_unknown_joint_references(runtime, rp, joint_names)

    speed_map = effective_speed_map(joint_names, rp)
    try:
        result = backend.move_joints(
            targets,
            step_delay_ms=rp.step_delay_ms,
            speed_dps=None,
            speed_map=speed_map,
            speed_profile_map=rp.joint_speed_profile,
        )
        applied = result.get("applied", targets)
        return True, f"Đã áp dụng {pose_key}", dict(applied), requires_pre_reference
    except RobotBackendError as exc:
        return False, str(exc), {}, requires_pre_reference
    except Exception as exc:
        return False, str(exc), {}, requires_pre_reference


def run_pose(backend, pose_key: str, requires_pre_reference: bool) -> tuple[bool, bool]:
    ok, message, applied, requires_pre_reference = apply_preset_pose(
        backend,
        pose_key,
        requires_pre_reference=requires_pre_reference,
    )
    status = "OK" if ok else "FAIL"
    print(f"[pose] {pose_key}: {status} — {message}")
    if ok:
        print(f"[pose] applied={applied}")
    return ok, requires_pre_reference


def run_cycle(
    backend,
    start_key: str,
    pre_stop_key: str,
    cycles: int,
    hold_s: float,
    requires_pre_reference: bool,
) -> tuple[bool, bool]:
    for cycle in range(cycles):
        for pose_key in (start_key, pre_stop_key):
            ok, requires_pre_reference = run_pose(backend, pose_key, requires_pre_reference)
            if not ok:
                return False, requires_pre_reference
            if hold_s > 0:
                print(f"[pose] holding {hold_s:.1f}s...")
                time.sleep(hold_s)
        print(f"[pose] cycle {cycle + 1}/{cycles} done")
    return True, requires_pre_reference


def main() -> int:
    cfg = get_config()
    rp = cfg.robot_poses
    start_key = rp.start_pose_key
    pre_stop_key = rp.pre_stop_pose_key

    parser = argparse.ArgumentParser(
        description="Move arm between start_pose and pre_stop_pose (from resources/config/robot_poses.yaml)."
    )
    parser.add_argument(
        "action",
        nargs="?",
        choices=["start", "pre-stop", "cycle"],
        default="cycle",
        help="start | pre-stop | cycle (default: cycle start <-> pre-stop)",
    )
    parser.add_argument(
        "--cycles",
        type=int,
        default=1,
        help="Full start<->pre-stop cycles when action=cycle (default: 1)",
    )
    parser.add_argument(
        "--hold",
        type=float,
        default=2.0,
        help="Seconds to wait at each pose in cycle mode (default: 2.0)",
    )
    args = parser.parse_args()

    if args.cycles < 1:
        print("[pose] --cycles must be >= 1")
        return 2

    print(f"[pose] start_key={start_key} pre_stop_key={pre_stop_key} action={args.action}")

    backend = create_servo_backend()
    requires_pre_reference = True
    try:
        if not backend.connect():
            print("[pose] FAIL: cannot connect servo backend")
            return 1

        if args.action == "start":
            ok, _ = run_pose(backend, start_key, requires_pre_reference)
        elif args.action == "pre-stop":
            ok, _ = run_pose(backend, pre_stop_key, requires_pre_reference)
        else:
            ok, _ = run_cycle(backend, start_key, pre_stop_key, args.cycles, args.hold, requires_pre_reference)

        return 0 if ok else 1
    finally:
        backend.close()


if __name__ == "__main__":
    raise SystemExit(main())
