from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Iterable, List, Sequence, Tuple

import yaml

Point = Tuple[float, float]
Polygon = List[Point]
Polygons = List[Polygon]

_PIXEL_COORD_THRESHOLD = 1.5


def polygon_looks_like_pixels(polygon: Sequence[Point]) -> bool:
    return any(float(x) > _PIXEL_COORD_THRESHOLD or float(y) > _PIXEL_COORD_THRESHOLD for x, y in polygon)


def clamp01(value: float) -> float:
    return float(max(0.0, min(1.0, value)))


def normalize_point(point: Point, frame_width: float, frame_height: float) -> Point:
    if frame_width <= 0 or frame_height <= 0:
        raise ValueError("frame size is required to normalize ROI points")
    return clamp01(float(point[0]) / frame_width), clamp01(float(point[1]) / frame_height)


def denormalize_point(point: Point, frame_width: float, frame_height: float) -> Point:
    return float(point[0]) * frame_width, float(point[1]) * frame_height


def normalize_polygon(polygon: Sequence[Point], frame_width: float, frame_height: float) -> Polygon:
    return [normalize_point(point, frame_width, frame_height) for point in polygon]


def denormalize_polygon(polygon: Sequence[Point], frame_width: float, frame_height: float) -> Polygon:
    return [denormalize_point(point, frame_width, frame_height) for point in polygon]


def ensure_normalized_polygon(
    polygon: Sequence[Point],
    frame_width: float,
    frame_height: float,
) -> Polygon:
    if not polygon:
        return []
    if polygon_looks_like_pixels(polygon):
        return normalize_polygon(polygon, frame_width, frame_height)
    return [(clamp01(float(x)), clamp01(float(y))) for x, y in polygon]


def pixel_point_to_normalized(point: Point, frame_width: float, frame_height: float) -> Point:
    if frame_width <= 0 or frame_height <= 0:
        return point
    if not polygon_looks_like_pixels([point]):
        return clamp01(float(point[0])), clamp01(float(point[1]))
    return normalize_point(point, frame_width, frame_height)


def point_in_any_roi_pixel(
    point: Point,
    polygons: Sequence[Sequence[Point]],
    frame_width: float,
    frame_height: float,
) -> bool:
    norm_point = pixel_point_to_normalized(point, frame_width, frame_height)
    return point_in_any_roi(norm_point, polygons)


@dataclass
class RoiPolygonEntry:
    points: Polygon
    code: str = ""
    name: str = ""


@dataclass
class RoiRecord:
    code: str
    name: str
    points: Polygon
    updated_at: str = ""


def _iso_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def normalize_roi_code(raw: str) -> str:
    code = re.sub(r"[^\w\-]+", "_", raw.strip().lower())
    code = re.sub(r"_+", "_", code).strip("_")
    return code


def _parse_point(item: object) -> Point | None:
    if not isinstance(item, (list, tuple)) or len(item) != 2:
        return None
    try:
        return float(item[0]), float(item[1])
    except (TypeError, ValueError):
        return None


def _parse_polygon(raw: object) -> Polygon:
    if not isinstance(raw, list):
        return []
    polygon: Polygon = []
    for item in raw:
        point = _parse_point(item)
        if point is not None:
            polygon.append(point)
    return polygon


def _parse_roi_record(code: str, raw: object) -> RoiRecord | None:
    if not isinstance(raw, dict):
        return None
    polygon = _parse_polygon(raw.get("points", []))
    if len(polygon) < 3:
        return None
    name = str(raw.get("name", code)).strip() or code
    updated_at = str(raw.get("updated_at", "")).strip()
    return RoiRecord(code=code, name=name, points=polygon, updated_at=updated_at)


def load_roi_entries(path: str) -> List[RoiPolygonEntry]:
    file_path = Path(path)
    if not file_path.exists():
        return []
    data = yaml.safe_load(file_path.read_text(encoding="utf-8")) or {}
    ref_width = float(data.get("ref_frame_width", 0) or 0)
    ref_height = float(data.get("ref_frame_height", 0) or 0)
    file_normalized = bool(data.get("normalized", False))

    polygons_raw = data.get("polygons")
    if isinstance(polygons_raw, list):
        entries: List[RoiPolygonEntry] = []
        for index, item in enumerate(polygons_raw):
            if isinstance(item, dict):
                points = _parse_polygon(item.get("points", []))
                code = str(item.get("code", "")).strip()
                name = str(item.get("name", "")).strip()
            else:
                points = _parse_polygon(item)
                code = ""
                name = ""
            if len(points) < 3:
                continue
            if not file_normalized and polygon_looks_like_pixels(points) and ref_width > 0 and ref_height > 0:
                points = normalize_polygon(points, ref_width, ref_height)
            elif file_normalized or not polygon_looks_like_pixels(points):
                points = [(clamp01(float(x)), clamp01(float(y))) for x, y in points]
            if not name:
                name = code or f"ROI {len(entries) + 1}"
            entries.append(RoiPolygonEntry(points=points, code=code, name=name))
        if entries:
            return entries

    legacy_points = data.get("points", [])
    legacy_polygon = _parse_polygon(legacy_points)
    if len(legacy_polygon) >= 3:
        if not file_normalized and polygon_looks_like_pixels(legacy_polygon) and ref_width > 0 and ref_height > 0:
            legacy_polygon = normalize_polygon(legacy_polygon, ref_width, ref_height)
        else:
            legacy_polygon = [(clamp01(float(x)), clamp01(float(y))) for x, y in legacy_polygon]
        return [RoiPolygonEntry(points=legacy_polygon, name="ROI 1")]
    return []


def load_roi_polygons(path: str) -> Polygons:
    return [entry.points for entry in load_roi_entries(path)]


def load_roi_polygon(path: str) -> Polygon:
    polygons = load_roi_polygons(path)
    if not polygons:
        return []
    return polygons[0]


def save_roi_entries(path: str, entries: Sequence[RoiPolygonEntry]) -> None:
    file_path = Path(path)
    file_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "normalized": True,
        "polygons": [
            {
                "code": entry.code,
                "name": entry.name,
                "points": [[clamp01(float(x)), clamp01(float(y))] for x, y in entry.points],
            }
            for entry in entries
            if len(entry.points) >= 3
        ],
    }
    file_path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")


def migrate_roi_library_to_normalized(path: str, frame_width: int, frame_height: int) -> bool:
    if frame_width <= 0 or frame_height <= 0:
        return False
    file_path = Path(path)
    if not file_path.exists():
        return False
    data = yaml.safe_load(file_path.read_text(encoding="utf-8")) or {}
    if bool(data.get("normalized", False)):
        return False
    library = load_roi_library(path)
    if not library:
        return False
    migrated: Dict[str, RoiRecord] = {}
    changed = False
    for code, record in library.items():
        if polygon_looks_like_pixels(record.points):
            changed = True
            points = ensure_normalized_polygon(record.points, frame_width, frame_height)
        else:
            points = [(clamp01(float(x)), clamp01(float(y))) for x, y in record.points]
        migrated[code] = RoiRecord(
            code=record.code,
            name=record.name,
            points=points,
            updated_at=record.updated_at,
        )
    if changed:
        save_roi_library(path, migrated)
    return changed


def migrate_roi_file_to_normalized(path: str, frame_width: int, frame_height: int) -> bool:
    if frame_width <= 0 or frame_height <= 0:
        return False
    file_path = Path(path)
    if not file_path.exists():
        return False
    data = yaml.safe_load(file_path.read_text(encoding="utf-8")) or {}
    if bool(data.get("normalized", False)):
        return False
    entries = load_roi_entries(path)
    if not entries:
        return False
    if not any(polygon_looks_like_pixels(entry.points) for entry in entries):
        save_roi_entries(path, entries)
        return True
    migrated = [
        RoiPolygonEntry(
            points=ensure_normalized_polygon(entry.points, frame_width, frame_height),
            code=entry.code,
            name=entry.name,
        )
        for entry in entries
    ]
    save_roi_entries(path, migrated)
    return True


def save_roi_polygons(path: str, polygons: Sequence[Sequence[Point]]) -> None:
    entries = [
        RoiPolygonEntry(points=list(polygon), name=f"ROI {index + 1}")
        for index, polygon in enumerate(polygons)
        if len(polygon) >= 3
    ]
    save_roi_entries(path, entries)


def save_roi_polygon(path: str, polygon: Sequence[Point]) -> None:
    if len(polygon) >= 3:
        save_roi_polygons(path, [polygon])
    else:
        save_roi_polygons(path, [])


def clear_roi_polygon(path: str) -> None:
    save_roi_polygons(path, [])


def load_roi_library(path: str) -> Dict[str, RoiRecord]:
    file_path = Path(path)
    if not file_path.exists():
        return {}
    data = yaml.safe_load(file_path.read_text(encoding="utf-8")) or {}
    file_normalized = bool(data.get("normalized", False))
    ref_width = float(data.get("ref_frame_width", 0) or 0)
    ref_height = float(data.get("ref_frame_height", 0) or 0)
    raw_rois = data.get("rois", {})
    if not isinstance(raw_rois, dict):
        return {}
    library: Dict[str, RoiRecord] = {}
    for raw_code, raw_item in raw_rois.items():
        code = normalize_roi_code(str(raw_code))
        if not code:
            continue
        record = _parse_roi_record(code, raw_item)
        if record is None:
            continue
        if not file_normalized and polygon_looks_like_pixels(record.points) and ref_width > 0 and ref_height > 0:
            record = RoiRecord(
                code=record.code,
                name=record.name,
                points=normalize_polygon(record.points, ref_width, ref_height),
                updated_at=record.updated_at,
            )
        elif file_normalized or not polygon_looks_like_pixels(record.points):
            record = RoiRecord(
                code=record.code,
                name=record.name,
                points=[(clamp01(float(x)), clamp01(float(y))) for x, y in record.points],
                updated_at=record.updated_at,
            )
        library[code] = record
    return library


def save_roi_library(path: str, library: Dict[str, RoiRecord]) -> None:
    file_path = Path(path)
    file_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "normalized": True,
        "rois": {
            code: {
                "name": record.name,
                "points": [[clamp01(float(x)), clamp01(float(y))] for x, y in record.points],
                "updated_at": record.updated_at or _iso_now(),
            }
            for code, record in sorted(library.items())
        },
    }
    file_path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")


def upsert_roi_in_library(
    path: str,
    code: str,
    points: Sequence[Point],
    name: str = "",
    frame_width: float = 0,
    frame_height: float = 0,
) -> RoiRecord:
    normalized = normalize_roi_code(code)
    if not normalized:
        raise ValueError("ROI code is required")
    polygon = _parse_polygon(list(points))
    if len(polygon) < 3:
        raise ValueError("ROI polygon needs at least 3 points")
    if polygon_looks_like_pixels(polygon):
        if frame_width <= 0 or frame_height <= 0:
            raise ValueError("frame size is required when saving pixel ROI points")
        polygon = normalize_polygon(polygon, frame_width, frame_height)
    else:
        polygon = [(clamp01(float(x)), clamp01(float(y))) for x, y in polygon]
    library = load_roi_library(path)
    record = RoiRecord(
        code=normalized,
        name=(name.strip() or normalized),
        points=polygon,
        updated_at=_iso_now(),
    )
    library[normalized] = record
    save_roi_library(path, library)
    return record


def delete_roi_from_library(path: str, code: str) -> bool:
    normalized = normalize_roi_code(code)
    library = load_roi_library(path)
    if normalized not in library:
        return False
    del library[normalized]
    save_roi_library(path, library)
    return True


def load_roi_by_code(library_path: str, code: str) -> Polygon:
    normalized = normalize_roi_code(code)
    record = load_roi_library(library_path).get(normalized)
    if record is None:
        raise KeyError(f"ROI code not found: {normalized}")
    return list(record.points)


def load_roi_polygons_by_codes(library_path: str, codes: Sequence[str]) -> Polygons:
    library = load_roi_library(library_path)
    polygons: Polygons = []
    for raw_code in codes:
        normalized = normalize_roi_code(raw_code)
        record = library.get(normalized)
        if record is not None:
            polygons.append(list(record.points))
    return polygons


def roi_entry_to_dict(entry: RoiPolygonEntry) -> Dict[str, object]:
    return {
        "code": entry.code,
        "name": entry.name,
        "points": [[clamp01(float(x)), clamp01(float(y))] for x, y in entry.points],
        "normalized": True,
    }


def roi_record_to_dict(record: RoiRecord) -> Dict[str, object]:
    return {
        "code": record.code,
        "name": record.name,
        "points": [[clamp01(float(x)), clamp01(float(y))] for x, y in record.points],
        "updated_at": record.updated_at,
        "normalized": True,
    }


def point_in_polygon(point: Point, polygon: Sequence[Point]) -> bool:
    if len(polygon) < 3:
        return True
    x, y = point
    inside = False
    j = len(polygon) - 1
    for i in range(len(polygon)):
        xi, yi = polygon[i]
        xj, yj = polygon[j]
        intersect = ((yi > y) != (yj > y)) and (
            x < (xj - xi) * (y - yi) / ((yj - yi) + 1e-9) + xi
        )
        if intersect:
            inside = not inside
        j = i
    return inside


def point_in_any_roi(point: Point, polygons: Sequence[Sequence[Point]]) -> bool:
    valid = [polygon for polygon in polygons if len(polygon) >= 3]
    if not valid:
        return True
    return any(point_in_polygon(point, polygon) for polygon in valid)


def find_polygon_roi_codes_for_point(
    point: Point,
    *,
    polygon_path: str,
    frame_width: float = 0,
    frame_height: float = 0,
) -> List[str]:
    norm_point = pixel_point_to_normalized(point, frame_width, frame_height)
    codes: List[str] = []
    for index, entry in enumerate(load_roi_entries(polygon_path)):
        if len(entry.points) < 3 or not point_in_polygon(norm_point, entry.points):
            continue
        if entry.code.strip():
            code = normalize_roi_code(entry.code)
        else:
            code = f"roi_{index + 1}"
        if code and code not in codes:
            codes.append(code)
    return codes


def find_roi_codes_for_point(
    point: Point,
    *,
    library_path: str,
    polygon_path: str,
    frame_width: float = 0,
    frame_height: float = 0,
) -> List[str]:
    norm_point = pixel_point_to_normalized(point, frame_width, frame_height)
    codes: List[str] = []
    library = load_roi_library(library_path)
    for code, record in library.items():
        if point_in_polygon(norm_point, record.points):
            codes.append(code)

    for entry in load_roi_entries(polygon_path):
        if len(entry.points) < 3 or not point_in_polygon(norm_point, entry.points):
            continue
        if entry.code:
            code = normalize_roi_code(entry.code)
            if code and code not in codes:
                codes.append(code)
    return codes


def filter_points_in_polygon(points: Iterable[Point], polygon: Sequence[Point]) -> List[Point]:
    if len(polygon) < 3:
        return list(points)
    return [p for p in points if point_in_polygon(p, polygon)]
