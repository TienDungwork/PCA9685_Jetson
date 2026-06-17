#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Dict, Tuple

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.config import JOINTS
from src.storage import ProfileStore

PROFILE_STORE_PATH = ROOT_DIR / "data" / "servo_profiles.json"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Get latest safe angles from runtime pose and active safety limits"
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print full JSON output instead of human-readable lines",
    )
    return parser.parse_args()


def _effective_limits(joint_name: str, data: dict) -> Tuple[float, float]:
    cfg = JOINTS[joint_name]
    low = float(cfg.min_angle)
    high = float(cfg.max_angle)

    layouts = data.get("layouts", {})
    layout = layouts.get(joint_name) if isinstance(layouts, dict) else None
    if isinstance(layout, dict) and bool(layout.get("enabled", False)):
        try:
            low = max(low, float(layout.get("min_angle", low)))
            high = min(high, float(layout.get("max_angle", high)))
        except (TypeError, ValueError):
            pass

    calibrations = data.get("calibrations", {})
    calibration = calibrations.get(joint_name) if isinstance(calibrations, dict) else None
    if isinstance(calibration, dict) and calibration.get("enabled", True):
        try:
            low = max(low, float(calibration.get("min_angle", low)))
            high = min(high, float(calibration.get("max_angle", high)))
        except (TypeError, ValueError):
            pass

    if low > high:
        low, high = high, low
    return low, high


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _latest_runtime_angle(runtime_pose: dict, joint_name: str) -> Tuple[float | None, str]:
    joints = runtime_pose.get("joints", {})
    item = joints.get(joint_name) if isinstance(joints, dict) else None
    if not isinstance(item, dict):
        return None, "missing"
    raw_angle = item.get("angle")
    source = str(item.get("source", "unknown"))
    if raw_angle is None:
        return None, source
    try:
        return float(raw_angle), source
    except (TypeError, ValueError):
        return None, source


def main() -> int:
    args = parse_args()
    store = ProfileStore(path=str(PROFILE_STORE_PATH))
    data = store.get_all()
    runtime_pose = data.get("runtime_pose", {})
    updated_at = runtime_pose.get("updated_at")

    result: Dict[str, dict] = {}
    for joint_name in JOINTS:
        low, high = _effective_limits(joint_name, data)
        latest_angle, source = _latest_runtime_angle(runtime_pose, joint_name)
        safe_angle = _clamp(latest_angle, low, high) if latest_angle is not None else None
        result[joint_name] = {
            "latest_angle": latest_angle,
            "safe_angle": safe_angle,
            "min_safe": low,
            "max_safe": high,
            "source": source,
        }

    payload = {
        "updated_at": updated_at,
        "joints": result,
    }

    if args.json:
        print(json.dumps(payload, indent=2, ensure_ascii=True))
    else:
        print(f"updated_at: {updated_at}")
        for joint_name in sorted(result.keys()):
            item = result[joint_name]
            latest = "None" if item["latest_angle"] is None else f'{item["latest_angle"]:.1f}'
            safe = "None" if item["safe_angle"] is None else f'{item["safe_angle"]:.1f}'
            print(
                f"{joint_name}: latest={latest} safe={safe} "
                f"range=[{item['min_safe']:.1f}, {item['max_safe']:.1f}] source={item['source']}"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
