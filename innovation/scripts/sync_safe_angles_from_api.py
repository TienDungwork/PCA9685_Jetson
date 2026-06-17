#!/usr/bin/env python3
"""Sync per-joint safe angles from jetson_pca9685_servo API into joints.yaml."""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent
JOINTS_PATH = ROOT / "resources/config/joints.yaml"


def fetch_json(url: str) -> dict[str, Any]:
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.load(resp)


def layout_from_api_joint(info: dict[str, Any]) -> dict[str, Any] | None:
    layout = info.get("layout")
    if isinstance(layout, dict) and layout.get("start_angle") is not None:
        return layout
    return None


def layout_from_calibration(cal: dict[str, Any]) -> dict[str, Any] | None:
    if not isinstance(cal, dict):
        return None
    if cal.get("enabled") is False:
        return {"enabled": False}
    low = cal.get("min_angle")
    high = cal.get("max_angle")
    if low is None or high is None:
        return None
    return {
        "enabled": True,
        "start_angle": float(low),
        "done_angle": float(high),
        "min_angle": float(low),
        "max_angle": float(high),
    }


def apply_layout(joint_cfg: dict[str, Any], layout: dict[str, Any]) -> list[str]:
    changes: list[str] = []
    enabled = bool(layout.get("enabled", False))
    if joint_cfg.get("layout", {}).get("enabled") != enabled:
        changes.append(f"layout.enabled {joint_cfg.get('layout', {}).get('enabled')} -> {enabled}")

    if enabled:
        start = float(layout["start_angle"])
        done = float(layout["done_angle"])
        lo = float(layout.get("min_angle", min(start, done)))
        hi = float(layout.get("max_angle", max(start, done)))

        for field, value in (
            ("min_angle", lo),
            ("max_angle", hi),
        ):
            old = joint_cfg.get(field)
            if old is None or float(old) != value:
                changes.append(f"{field} {old} -> {value}")
            joint_cfg[field] = value

        layout_cfg = joint_cfg.setdefault("layout", {})
        for field, value in (
            ("start_angle", start),
            ("done_angle", done),
        ):
            old = layout_cfg.get(field)
            if old != value:
                changes.append(f"layout.{field} {old} -> {value}")
            layout_cfg[field] = value
        layout_cfg["enabled"] = True
    else:
        layout_cfg = joint_cfg.setdefault("layout", {})
        if layout_cfg.get("enabled") is not False:
            changes.append("layout.enabled -> false")
        layout_cfg["enabled"] = False

    return changes


def sync_joints_yaml(
    joints_doc: dict[str, Any],
    api_joints: dict[str, Any],
    calibrations: dict[str, Any] | None = None,
) -> dict[str, list[str]]:
    report: dict[str, list[str]] = {}
    calibrations = calibrations or {}
    for name, joint_cfg in joints_doc.get("joints", {}).items():
        info = api_joints.get(name)
        if not isinstance(info, dict):
            report[name] = ["missing in API"]
            continue
        layout = layout_from_api_joint(info)
        if layout is None:
            layout = layout_from_calibration(calibrations.get(name))
        if layout is None:
            report[name] = ["no layout/calibration in API"]
            continue
        changes = apply_layout(joint_cfg, layout)
        report[name] = changes or ["unchanged"]
    return report


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Sync safe joint angles from docs/jetson_pca9685_servo API."
    )
    parser.add_argument(
        "--api-base",
        default="http://127.0.0.1:8000",
        help="Reference API base URL (default: http://127.0.0.1:8000)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show changes without writing joints.yaml",
    )
    args = parser.parse_args()
    base = args.api_base.rstrip("/")

    try:
        joints_payload = fetch_json(f"{base}/joints")
        profiles_payload = fetch_json(f"{base}/profiles")
    except urllib.error.URLError as exc:
        print(f"[sync] FAIL: cannot reach API at {base}: {exc}")
        return 1

    if not JOINTS_PATH.exists():
        print(f"[sync] FAIL: missing {JOINTS_PATH}")
        return 1

    with JOINTS_PATH.open("r", encoding="utf-8") as f:
        joints_doc = yaml.safe_load(f) or {}

    api_joints = joints_payload.get("joints", {})
    calibrations = profiles_payload.get("calibrations", {})
    report = sync_joints_yaml(joints_doc, api_joints, calibrations)

    print(f"[sync] API={base}")
    any_change = False
    for name, changes in report.items():
        status = ", ".join(changes)
        print(f"  {name}: {status}")
        if changes != ["unchanged"]:
            any_change = True

    if args.dry_run:
        print("[sync] dry-run — no file written")
        return 0

    if not any_change:
        print("[sync] joints.yaml already up to date")
        return 0

    with JOINTS_PATH.open("w", encoding="utf-8") as f:
        yaml.safe_dump(joints_doc, f, sort_keys=False, allow_unicode=True)
    print(f"[sync] updated {JOINTS_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
