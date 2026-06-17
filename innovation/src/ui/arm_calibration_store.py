"""Load/save schematic calibration anchors (servo ° ↔ draw °)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import yaml

from src.config_loader import CONFIG_DIR, JointConfig, effective_limits, get_config

CALIBRATION_PATH = CONFIG_DIR / "arm_visual_calibration.yaml"
JOINT_CHAIN = ("CH_0", "CH_1", "CH_2", "CH_3", "CH_4", "CH_5")

# Slider ranges for calibration UI (draw space).
DRAW_SLIDER_RANGE: Dict[str, Tuple[float, float]] = {
    "CH_0": (-90.0, 90.0),
    "CH_1": (-120.0, 90.0),
    "CH_2": (-180.0, 45.0),
    "CH_3": (-150.0, 60.0),
    "CH_4": (-60.0, 60.0),
    "CH_5": (0.0, 1.0),
}


def clear_calibration_cache() -> None:
    load_calibration.cache_clear()


@lru_cache(maxsize=1)
def load_calibration() -> dict:
    if not CALIBRATION_PATH.exists():
        return {}
    with open(CALIBRATION_PATH, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def save_calibration(data: dict) -> None:
    CALIBRATION_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(CALIBRATION_PATH, "w", encoding="utf-8") as f:
        yaml.safe_dump(data, f, allow_unicode=True, sort_keys=False, default_flow_style=False)
    clear_calibration_cache()


def preset_pose_keys() -> list[str]:
    cfg = get_config()
    return [cfg.robot_poses.start_pose_key, cfg.robot_poses.pre_stop_pose_key]


def preset_servo_angles(pose_key: str) -> Dict[str, float]:
    preset = get_config().robot_poses.get_pose(pose_key)
    if preset is None:
        return {}
    return dict(preset.angles)


def get_anchor_draw(pose_key: str, joint_name: str) -> Optional[float]:
    cal = load_calibration()
    anchor = (cal.get("anchors") or {}).get(pose_key, {})
    draw = (anchor.get("draw") or {}).get(joint_name)
    return float(draw) if draw is not None else None


def get_anchor_servo(pose_key: str, joint_name: str) -> Optional[float]:
    cal = load_calibration()
    anchor = (cal.get("anchors") or {}).get(pose_key, {})
    servo = (anchor.get("servo") or {}).get(joint_name)
    if servo is not None:
        return float(servo)
    preset = preset_servo_angles(pose_key)
    val = preset.get(joint_name)
    return float(val) if val is not None else None


def set_anchor(pose_key: str, servo: Dict[str, float], draw: Dict[str, float]) -> None:
    cal = load_calibration()
    anchors = dict(cal.get("anchors") or {})
    anchors[pose_key] = {
        "servo": {k: float(v) for k, v in servo.items()},
        "draw": {k: float(v) for k, v in draw.items()},
    }
    cal["anchors"] = anchors
    save_calibration(cal)


def get_links() -> Dict[str, float]:
    cal = load_calibration()
    links = cal.get("links")
    if isinstance(links, dict) and links:
        return {str(k): float(v) for k, v in links.items()}
    from src.ui.robot_arm_geometry import load_arm_visual_config

    return dict(load_arm_visual_config().get("links") or {})


def set_links(links: Dict[str, float]) -> None:
    cal = load_calibration()
    cal["links"] = {k: float(v) for k, v in links.items()}
    save_calibration(cal)


def _yaml_layout_endpoints(joint_name: str, joints: Dict[str, JointConfig], visual: dict) -> List[Tuple[float, float]]:
    joint = joints.get(joint_name)
    if joint is None:
        return []
    lo, hi = effective_limits(joint)
    if hi <= lo:
        return []
    vis_joint = (visual.get("joints") or {}).get(joint_name, {})
    ds = float(vis_joint.get("draw_at_start", 0.0))
    dd = float(vis_joint.get("draw_at_done", 1.0))
    return [(lo, ds), (hi, dd)]


def _anchor_points_for_joint(
    joint_name: str,
    *,
    joints: Dict[str, JointConfig] | None = None,
    visual: dict | None = None,
) -> List[Tuple[float, float]]:
    cal = load_calibration()
    anchors = cal.get("anchors") or {}
    points: List[Tuple[float, float]] = []
    for _pose_key, anchor in anchors.items():
        if not isinstance(anchor, dict):
            continue
        servo = (anchor.get("servo") or {}).get(joint_name)
        draw = (anchor.get("draw") or {}).get(joint_name)
        if servo is None or draw is None:
            continue
        points.append((float(servo), float(draw)))

    joints = joints or get_config().joints
    if visual is None:
        from src.ui.robot_arm_geometry import load_arm_visual_config

        visual = load_arm_visual_config()
    points.extend(_yaml_layout_endpoints(joint_name, joints, visual))

    points.sort(key=lambda p: p[0])
    unique: List[Tuple[float, float]] = []
    for s, d in points:
        if unique and abs(unique[-1][0] - s) < 0.01:
            unique[-1] = (s, d)
        else:
            unique.append((s, d))
    return unique


def _interpolate_points(points: List[Tuple[float, float]], servo_angle: float) -> float:
    if len(points) == 1:
        return points[0][1]
    if servo_angle <= points[0][0]:
        s0, d0 = points[0]
        s1, d1 = points[1]
        if abs(s1 - s0) < 1e-6:
            return d0
        t = (servo_angle - s0) / (s1 - s0)
        return d0 + t * (d1 - d0)
    if servo_angle >= points[-1][0]:
        s0, d0 = points[-2]
        s1, d1 = points[-1]
        if abs(s1 - s0) < 1e-6:
            return d1
        t = (servo_angle - s0) / (s1 - s0)
        return d0 + t * (d1 - d0)
    for i in range(len(points) - 1):
        s0, d0 = points[i]
        s1, d1 = points[i + 1]
        if s0 <= servo_angle <= s1:
            if abs(s1 - s0) < 1e-6:
                return d0
            t = (servo_angle - s0) / (s1 - s0)
            return d0 + t * (d1 - d0)
    return points[-1][1]


def _fallback_yaml_draw(
    joint_name: str,
    servo_angle: Optional[float],
    joints: Dict[str, JointConfig],
    visual: dict,
) -> float:
    vis_joint = (visual.get("joints") or {}).get(joint_name, {})
    draw_start = float(vis_joint.get("draw_at_start", 0.0))
    draw_done = float(vis_joint.get("draw_at_done", 1.0))
    joint = joints.get(joint_name)
    if joint is None or servo_angle is None:
        return (draw_start + draw_done) / 2.0
    lo, hi = effective_limits(joint)
    if hi <= lo:
        return (draw_start + draw_done) / 2.0
    t = max(0.0, min(1.0, (float(servo_angle) - lo) / (hi - lo)))
    return draw_start + t * (draw_done - draw_start)


def servo_to_draw_calibrated(
    joint_name: str,
    servo_angle: Optional[float],
    *,
    joints: Dict[str, JointConfig] | None = None,
    visual: dict | None = None,
    draw_overrides: Dict[str, float] | None = None,
) -> float:
    if draw_overrides and joint_name in draw_overrides:
        return float(draw_overrides[joint_name])

    joints = joints or get_config().joints
    if visual is None:
        from src.ui.robot_arm_geometry import load_arm_visual_config

        visual = load_arm_visual_config()

    points = _anchor_points_for_joint(joint_name, joints=joints, visual=visual)
    if points and servo_angle is not None:
        if len(points) >= 2:
            return _interpolate_points(points, float(servo_angle))
        if len(points) == 1 and abs(points[0][0] - float(servo_angle)) < 0.5:
            return points[0][1]

    return _fallback_yaml_draw(joint_name, servo_angle, joints, visual)


def sync_yaml_endpoints_from_anchors() -> None:
    """Update arm_visual.yaml draw_at_start/done from calibration anchors (best-effort)."""
    from src.ui.robot_arm_geometry import load_arm_visual_config

    cal = load_calibration()
    anchors = cal.get("anchors") or {}
    keys = preset_pose_keys()
    if len(keys) < 2:
        return
    start_key, stop_key = keys[0], keys[1]
    start = anchors.get(start_key, {})
    stop = anchors.get(stop_key, {})
    visual_path = CONFIG_DIR / "arm_visual.yaml"
    visual = load_arm_visual_config()
    joints_vis = dict(visual.get("joints") or {})
    cfg = get_config()
    for joint_name in JOINT_CHAIN:
        s_servo = (start.get("servo") or {}).get(joint_name)
        s_draw = (start.get("draw") or {}).get(joint_name)
        e_servo = (stop.get("servo") or {}).get(joint_name)
        e_draw = (stop.get("draw") or {}).get(joint_name)
        if s_draw is None or e_draw is None:
            continue
        lo, hi = effective_limits(cfg.joints[joint_name])
        # Only sync when anchor servo sits on a layout endpoint; never overwrite both ends from
        # mid-pose calibration (would break CH_2/CH_3 flex mapping).
        entry = dict(joints_vis.get(joint_name) or {})
        if s_servo is not None and abs(float(s_servo) - lo) < 1.0:
            entry["draw_at_start"] = float(s_draw)
        elif s_servo is not None and abs(float(s_servo) - hi) < 1.0:
            entry["draw_at_done"] = float(s_draw)
        if e_servo is not None and abs(float(e_servo) - hi) < 1.0:
            entry["draw_at_done"] = float(e_draw)
        elif e_servo is not None and abs(float(e_servo) - lo) < 1.0:
            entry["draw_at_start"] = float(e_draw)
        joints_vis[joint_name] = entry
    visual["joints"] = joints_vis
    with open(visual_path, "w", encoding="utf-8") as f:
        yaml.safe_dump(visual, f, allow_unicode=True, sort_keys=False, default_flow_style=False)
    from src.ui.robot_arm_geometry import load_arm_visual_config as load_vis

    load_vis.cache_clear()
