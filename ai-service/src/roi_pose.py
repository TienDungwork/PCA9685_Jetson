from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Mapping, Sequence, Tuple

import yaml

from src.roi import (
    Point,
    find_polygon_roi_codes_for_point,
    load_roi_entries,
    normalize_roi_code,
    pixel_point_to_normalized,
    point_in_polygon,
)

PointXY = Tuple[float, float]


@dataclass(frozen=True)
class PickCandidate:
    detection: Mapping[str, Any]
    roi_code: str
    roi_name: str
    detected_label: str
    pose_name: str
    confidence: float


@dataclass(frozen=True)
class RoiPoseRule:
    roi_code: str
    object_key: str
    pose_name: str


@dataclass(frozen=True)
class RoiPoseConfig:
    rules: Tuple[RoiPoseRule, ...]
    default_poses: Dict[str, str]


def load_roi_pose_config(path: str) -> RoiPoseConfig:
    file_path = Path(path)
    if not file_path.exists():
        return RoiPoseConfig(rules=(), default_poses={})
    raw = yaml.safe_load(file_path.read_text(encoding="utf-8")) or {}
    if not isinstance(raw, dict):
        raise ValueError(f"{path} must be a YAML mapping")

    default_poses: Dict[str, str] = {}
    raw_defaults = raw.get("default_poses", {})
    if isinstance(raw_defaults, dict):
        for object_key, pose_name in raw_defaults.items():
            normalized_key = str(object_key).strip().lower()
            normalized_pose = str(pose_name).strip()
            if normalized_key and normalized_pose:
                default_poses[normalized_key] = normalized_pose

    items = raw.get("rules", [])
    if not isinstance(items, list):
        raise ValueError(f"{path} must contain top-level 'rules' list")

    rules: List[RoiPoseRule] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        roi_code = normalize_roi_code(str(item.get("roi_code", "")).strip())
        object_key = str(item.get("object_key", "")).strip().lower()
        pose_name = str(item.get("pose_name", "")).strip()
        if not roi_code or not object_key or not pose_name:
            continue
        rules.append(RoiPoseRule(roi_code=roi_code, object_key=object_key, pose_name=pose_name))
    return RoiPoseConfig(rules=tuple(rules), default_poses=default_poses)


def load_roi_pose_rules(path: str) -> List[RoiPoseRule]:
    return list(load_roi_pose_config(path).rules)


def _normalized_roi_codes(roi_codes: Sequence[str]) -> set[str]:
    return {normalize_roi_code(code) for code in roi_codes if str(code).strip()}


def _explicit_rule_pose(
    roi_code: str,
    object_key: str,
    rules: Sequence[RoiPoseRule],
) -> str | None:
    normalized_roi = normalize_roi_code(roi_code)
    normalized_object = object_key.strip().lower()
    for rule in rules:
        if rule.roi_code == normalized_roi and rule.object_key == normalized_object:
            return rule.pose_name
    return None


def resolve_pose_from_roi_codes(
    object_key: str,
    roi_codes: Sequence[str],
    rules: Sequence[RoiPoseRule],
    *,
    default_poses: Dict[str, str] | None = None,
    default_pose_name: str,
) -> str:
    normalized_object = object_key.strip().lower()
    normalized_roi_codes = _normalized_roi_codes(roi_codes)

    for rule in rules:
        if rule.object_key != normalized_object:
            continue
        if rule.roi_code in normalized_roi_codes:
            return rule.pose_name

    defaults = default_poses or {}
    if normalized_object in defaults:
        return defaults[normalized_object]

    return default_pose_name


def resolve_pose_for_detection(
    object_key: str,
    center_xy: PointXY,
    rules: Sequence[RoiPoseRule],
    *,
    roi_polygon_file: str,
    default_pose_name: str,
    default_poses: Dict[str, str] | None = None,
    frame_width: float = 0,
    frame_height: float = 0,
    roi_library_file: str = "",
) -> tuple[str, List[str]]:
    _ = roi_library_file
    roi_codes = find_polygon_roi_codes_for_point(
        (float(center_xy[0]), float(center_xy[1])),
        polygon_path=roi_polygon_file,
        frame_width=frame_width,
        frame_height=frame_height,
    )
    pose_name = resolve_pose_from_roi_codes(
        object_key,
        roi_codes,
        rules,
        default_poses=default_poses,
        default_pose_name=default_pose_name,
    )
    return pose_name, roi_codes


def score_detection_for_object(
    detection: Dict[str, object],
    object_key: str,
    rules: Sequence[RoiPoseRule],
    *,
    confidence_min: float,
) -> float:
    label = str(detection.get("label", "")).strip().lower()
    if label != object_key.strip().lower():
        return -1.0
    confidence = float(detection.get("confidence", 0.0))
    if confidence < confidence_min:
        return -1.0

    polygon_roi_codes = _normalized_roi_codes(detection.get("polygon_roi_codes") or [])
    if not polygon_roi_codes:
        polygon_roi_codes = _normalized_roi_codes(detection.get("roi_codes") or [])
    if not polygon_roi_codes and not bool(detection.get("in_roi", False)):
        return -1.0

    rule_matches = sum(
        1
        for rule in rules
        if rule.object_key == object_key.strip().lower() and rule.roi_code in polygon_roi_codes
    )
    return rule_matches * 1000.0 + confidence


def find_best_pick_candidate(
    command_object: str,
    detections: Sequence[Mapping[str, Any]],
    rules: Sequence[RoiPoseRule],
    *,
    polygon_path: str,
    default_poses: Dict[str, str] | None,
    default_pose_name: str,
    frame_width: float,
    frame_height: float,
    confidence_min: float,
) -> PickCandidate | None:
    """Chon detection giong panel ROI: vat o ROI nao, confidence cao nhat -> pose cua ROI do."""
    target_object = command_object.strip().lower()
    if not target_object:
        return None

    best: PickCandidate | None = None
    entries = load_roi_entries(polygon_path)

    for index, entry in enumerate(entries):
        if len(entry.points) < 3:
            continue
        roi_code = (
            normalize_roi_code(entry.code.strip())
            if entry.code.strip()
            else f"roi_{index + 1}"
        )
        roi_name = entry.name.strip() or entry.code.strip() or roi_code

        best_det_in_roi: Mapping[str, Any] | None = None
        best_conf_in_roi = -1.0
        for det in detections:
            detected_label = str(det.get("label", "")).strip().lower()
            if detected_label != target_object:
                continue
            confidence = float(det.get("confidence", 0.0))
            if confidence < confidence_min:
                continue

            center = det.get("center_xy") or [0.0, 0.0]
            norm_point = pixel_point_to_normalized(
                (float(center[0]), float(center[1])),
                frame_width,
                frame_height,
            )
            if not point_in_polygon(norm_point, entry.points):
                continue
            if confidence > best_conf_in_roi:
                best_conf_in_roi = confidence
                best_det_in_roi = det

        if best_det_in_roi is None:
            continue

        explicit_pose = _explicit_rule_pose(roi_code, target_object, rules)
        if not explicit_pose:
            continue
        pose_name = explicit_pose

        if best is None or best_conf_in_roi > best.confidence:
            best = PickCandidate(
                detection=best_det_in_roi,
                roi_code=roi_code,
                roi_name=roi_name,
                detected_label=target_object,
                pose_name=pose_name,
                confidence=best_conf_in_roi,
            )

    return best
