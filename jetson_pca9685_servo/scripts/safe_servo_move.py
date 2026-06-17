#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path
from typing import Dict, Tuple

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.config import JOINTS
from src.pca9685_controller import PCA9685ServoController


def parse_set_arg(text: str) -> tuple[str, float]:
    if "=" not in text:
        raise argparse.ArgumentTypeError("expected JOINT=ANGLE, e.g. CH_1=100")
    name, raw = text.split("=", 1)
    name = name.strip()
    try:
        angle = float(raw.strip())
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid angle in {text}") from exc
    if not name:
        raise argparse.ArgumentTypeError("joint name must not be empty")
    return name, angle


def load_profiles(path: Path) -> dict:
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {}


def load_runtime_baseline(profiles: dict, joint_name: str, fallback: float) -> float:
    runtime_pose = profiles.get("runtime_pose", {})
    joints = runtime_pose.get("joints", {}) if isinstance(runtime_pose, dict) else {}
    item = joints.get(joint_name) if isinstance(joints, dict) else None
    if isinstance(item, dict):
        try:
            angle = item.get("angle")
            if angle is not None:
                return float(angle)
        except (TypeError, ValueError):
            pass
    poses = profiles.get("poses", {})
    start_pose = poses.get("start_pose") if isinstance(poses, dict) else None
    if isinstance(start_pose, dict):
        angles = start_pose.get("angles", {})
        if isinstance(angles, dict):
            try:
                if joint_name in angles:
                    return float(angles[joint_name])
            except (TypeError, ValueError):
                pass
    return float(fallback)


def effective_limits(joint_name: str, profiles: dict) -> Tuple[float, float]:
    cfg = JOINTS[joint_name]
    low = float(cfg.min_angle)
    high = float(cfg.max_angle)

    layouts = profiles.get("layouts", {})
    layout = layouts.get(joint_name) if isinstance(layouts, dict) else None
    if isinstance(layout, dict) and bool(layout.get("enabled", False)):
        try:
            low = max(low, float(layout.get("min_angle", low)))
            high = min(high, float(layout.get("max_angle", high)))
        except (TypeError, ValueError):
            pass

    calibrations = profiles.get("calibrations", {})
    cal = calibrations.get(joint_name) if isinstance(calibrations, dict) else None
    if isinstance(cal, dict) and cal.get("enabled", True):
        try:
            low = max(low, float(cal.get("min_angle", low)))
            high = min(high, float(cal.get("max_angle", high)))
        except (TypeError, ValueError):
            pass

    if low > high:
        low, high = high, low
    return low, high


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Safe servo move script with active calibration/layout limits")
    p.add_argument("--set", action="append", default=[], type=parse_set_arg, help="Target pair JOINT=ANGLE, repeatable")
    p.add_argument("--joint", help="Single joint name (alternative to --set)")
    p.add_argument("--angle", type=float, help="Single joint angle (used with --joint)")
    p.add_argument("--speed-dps", type=float, default=0.0, help="Optional speed in deg/s (0 = direct set)")
    p.add_argument("--bus", type=int, default=1, help="I2C bus number")
    p.add_argument("--address", type=lambda x: int(x, 0), default=0x40, help="I2C address, e.g. 0x40")
    p.add_argument("--frequency", type=int, default=50, help="PWM frequency")
    p.add_argument(
        "--profiles",
        default="data/servo_profiles.json",
        help="Profile file containing layout/calibration safety limits",
    )
    p.add_argument(
        "--strict",
        action="store_true",
        help="Fail instead of clamping when a requested angle is outside safety limits",
    )
    p.add_argument(
        "--ordered-by-channel",
        action="store_true",
        help="Apply targets in channel order",
    )
    return p.parse_args()


def main() -> None:
    args = parse_args()
    requested: Dict[str, float] = {}
    for name, angle in args.set:
        requested[name] = float(angle)

    if args.joint or args.angle is not None:
        if not args.joint or args.angle is None:
            raise SystemExit("use both --joint and --angle for single-joint move")
        requested[args.joint] = float(args.angle)

    if not requested:
        raise SystemExit("no target provided; use --set CH_X=ANGLE (repeatable) or --joint/--angle")

    unknown = [name for name in requested if name not in JOINTS]
    if unknown:
        raise SystemExit(f"unknown joints: {unknown}")

    profiles = load_profiles(Path(args.profiles))
    clamped_targets: Dict[str, float] = {}
    for name, target in requested.items():
        low, high = effective_limits(name, profiles)
        if args.strict and (target < low or target > high):
            raise SystemExit(f"{name}: requested {target} outside safety [{low}, {high}]")
        bounded = clamp(float(target), low, high)
        clamped_targets[name] = bounded
        print(f"[safe] {name}: request={target:.1f} -> apply={bounded:.1f} (range {low:.1f}..{high:.1f})")

    controller = PCA9685ServoController(
        bus_num=args.bus,
        channels=16,
        address=args.address,
        frequency=args.frequency,
    )
    for name, cfg in JOINTS.items():
        controller.configure_servo(
            channel=cfg.channel,
            min_pulse=cfg.min_pulse,
            max_pulse=cfg.max_pulse,
            actuation_range=cfg.actuation_range,
        )

    items = list(clamped_targets.items())
    if args.ordered_by_channel:
        items.sort(key=lambda item: JOINTS[item[0]].channel)

    # Direct mode (most stable, like ServoKit angle assignment).
    if args.speed_dps <= 0:
        for name, target in items:
            cfg = JOINTS[name]
            controller.set_angle(
                channel=cfg.channel,
                angle=target,
                min_us=cfg.min_pulse,
                max_us=cfg.max_pulse,
                max_angle=cfg.actuation_range,
            )
        print("[ok] applied direct targets")
        return

    # Optional smooth mode by speed. Since no encoder feedback, this interpolates
    # from a neutral assumption: use current target as baseline per command.
    # It is suitable for gentle transitions but not absolute pose recovery.
    starts: Dict[str, float] = {}
    max_delta = 0.0
    for name, target in items:
        start = load_runtime_baseline(profiles, name, fallback=float(target))
        starts[name] = start
        max_delta = max(max_delta, abs(float(target) - start))
    duration_s = max(0.05, max_delta / float(args.speed_dps))
    steps = max(1, int(math.ceil(duration_s / 0.02)))

    for i in range(1, steps + 1):
        ratio = i / steps
        for name, target in items:
            cfg = JOINTS[name]
            start = starts[name]
            current = start + (float(target) - start) * ratio
            controller.set_angle(
                channel=cfg.channel,
                angle=current,
                min_us=cfg.min_pulse,
                max_us=cfg.max_pulse,
                max_angle=cfg.actuation_range,
            )
        time.sleep(0.02)
    print(f"[ok] applied smooth targets at ~{args.speed_dps:.1f} deg/s")


if __name__ == "__main__":
    main()
