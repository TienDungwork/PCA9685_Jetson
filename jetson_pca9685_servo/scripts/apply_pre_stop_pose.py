#!/usr/bin/env python3
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Dict

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))
PROFILE_STORE_PATH = ROOT_DIR / "data" / "servo_profiles.json"

from src.servo_runtime import ServoRuntime
from src.storage import ProfileStore


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Apply pre-stop pose without running API server"
    )
    parser.add_argument(
        "--pose-name",
        default="",
        help="Pose name to apply (default: settings.pre_release_pose_name, fallback: pre_stop_pose)",
    )
    parser.add_argument(
        "--step-delay-ms",
        type=int,
        default=0,
        help="Delay between joint commands in milliseconds (default: 0)",
    )
    parser.add_argument(
        "--speed-dps",
        type=float,
        default=None,
        help="Override global speed in deg/s (default: use settings default/per-joint)",
    )
    parser.add_argument("--bus", type=int, default=1, help="I2C bus number")
    parser.add_argument(
        "--address",
        type=lambda value: int(value, 0),
        default=0x40,
        help="PCA9685 I2C address, e.g. 0x40",
    )
    parser.add_argument("--frequency", type=int, default=50, help="PWM frequency (Hz)")
    return parser.parse_args()


def _joint_speed_map(settings: dict) -> Dict[str, float]:
    raw = settings.get("joint_speed_dps")
    if not isinstance(raw, dict):
        return {}
    out: Dict[str, float] = {}
    for name, speed in raw.items():
        if isinstance(speed, (int, float)) and speed > 0:
            out[str(name)] = float(speed)
    return out


def _joint_speed_profile_map(settings: dict) -> Dict[str, list[dict]]:
    raw = settings.get("joint_speed_profile")
    if not isinstance(raw, dict):
        return {}
    out: Dict[str, list[dict]] = {}
    for name, segments in raw.items():
        if not isinstance(segments, list):
            continue
        clean_segments: list[dict] = []
        for seg in segments:
            if not isinstance(seg, dict):
                continue
            try:
                frm = float(seg.get("from"))
                to = float(seg.get("to"))
                spd = float(seg.get("speed_dps"))
            except (TypeError, ValueError):
                continue
            if spd <= 0:
                continue
            clean_segments.append({"from": frm, "to": to, "speed_dps": spd})
        if clean_segments:
            out[str(name)] = clean_segments
    return out


def resolve_pose_name(cli_pose_name: str, settings: dict) -> str:
    if cli_pose_name.strip():
        return cli_pose_name.strip()
    from_settings = (settings.get("pre_release_pose_name") or "").strip()
    if from_settings:
        return from_settings
    return "pre_stop_pose"


def main() -> int:
    args = parse_args()
    store = ProfileStore(path=str(PROFILE_STORE_PATH))
    data = store.get_all()
    settings = data.get("settings", {})
    poses = data.get("poses", {})
    calibrations = data.get("calibrations", {})

    pose_name = resolve_pose_name(args.pose_name, settings)
    pose = poses.get(pose_name)
    if not isinstance(pose, dict):
        print(f"[error] pose not found: {pose_name}")
        return 1

    targets = pose.get("angles", {})
    if not isinstance(targets, dict) or not targets:
        print(f"[error] pose has no angles: {pose_name}")
        return 1

    runtime = ServoRuntime(bus=args.bus, address=args.address, frequency=args.frequency)
    try:
        speed_dps = args.speed_dps
        if speed_dps is None:
            default_speed = settings.get("default_move_speed_dps")
            if isinstance(default_speed, (int, float)) and default_speed > 0:
                speed_dps = float(default_speed)
        speed_map = None if speed_dps is not None else _joint_speed_map(settings)
        speed_profile_map = _joint_speed_profile_map(settings)

        applied = runtime.set_many(
            targets={name: float(angle) for name, angle in targets.items()},
            step_delay_s=max(0.0, args.step_delay_ms / 1000.0),
            calibrations=calibrations if isinstance(calibrations, dict) else {},
            speed_dps=speed_dps,
            ordered_by_channel=True,
            speed_map=speed_map,
            speed_profile_map=speed_profile_map,
        )

        print(f"[ok] applied pose: {pose_name}")
        for joint_name, angle in applied.items():
            print(f"  - {joint_name}: {angle:.1f}")
        return 0
    except Exception as exc:  # noqa: BLE001
        print(f"[error] failed to apply pose '{pose_name}': {exc}")
        return 1
    finally:
        runtime.close()


if __name__ == "__main__":
    raise SystemExit(main())
