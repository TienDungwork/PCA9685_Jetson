from __future__ import annotations

from datetime import datetime, timezone
import re
import threading
import time
from contextlib import asynccontextmanager
from typing import Any, Dict, List

import cv2
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, StreamingResponse
import requests
import uvicorn
from pydantic import BaseModel

from src.config import load_object_recipes
from src.config import Settings
from src.detector import Detection, YoloDetector
from src.roi import (
    Polygon,
    RoiPolygonEntry,
    delete_roi_from_library,
    ensure_normalized_polygon,
    find_polygon_roi_codes_for_point,
    find_roi_codes_for_point,
    load_roi_entries,
    load_roi_library,
    load_roi_polygons,
    migrate_roi_file_to_normalized,
    migrate_roi_library_to_normalized,
    normalize_roi_code,
    pixel_point_to_normalized,
    point_in_any_roi,
    point_in_any_roi_pixel,
    point_in_polygon,
    polygon_looks_like_pixels,
    roi_entry_to_dict,
    roi_record_to_dict,
    save_roi_entries,
    upsert_roi_in_library,
)
from src.roi_pose import (
    find_best_pick_candidate,
    load_roi_pose_config,
    resolve_pose_from_roi_codes,
)
from src.servo_direct import DirectServoController, DirectServoError
from src.voice_command import load_object_aliases, normalize_command_text, parse_vi_command


START_POSE_NAME = "start_pose"
START_POSE_SETTLE_SECONDS = 1.0
# Time to wait after sending arm commands to allow servos to physically reach target.
# Servo needs ~0.3s per 60° of motion; large joints (CH_1, CH_3) may move 80-100°.
ARM_POSE_SETTLE_SECONDS = 1.5
SHUTDOWN_EXTRA_WAIT_SECONDS = 2.0
RELEASE_RETURN_MOTION_STEPS: List[List[str]] = [["CH_1", "CH_2"], ["CH_4", "CH_0"]]


def _iso_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _run_pick_with_start_pose_sync(
    direct_servo: DirectServoController,
    pose_name: str,
    step_delay_ms: int,
    start_pose_name: str = START_POSE_NAME,
    start_pose_settle_s: float = START_POSE_SETTLE_SECONDS,
    arm_pose_settle_s: float = ARM_POSE_SETTLE_SECONDS,
) -> Dict[str, Any]:
    print(f"[pick_flow] STEP 1/6 - Di chuyen ve start_pose='{start_pose_name}'...")
    try:
        poses = direct_servo.fetch_poses()
    except Exception as exc:
        raise RuntimeError(f"[pick_flow] Khong doc duoc file pose: {exc}") from exc

    if start_pose_name not in poses:
        raise RuntimeError(f"[pick_flow] Khong tim thay start_pose_name='{start_pose_name}' trong file pose.")
    if pose_name not in poses:
        raise RuntimeError(f"[pick_flow] Khong tim thay pose_name='{pose_name}' trong file pose. Co san: {sorted(poses.keys())}")

    # CH_0..CH_4 only — CH_5 (gripper) is managed separately via set_gripper.
    arm_only_angles = {k: v for k, v in poses[pose_name].items() if k != "CH_5"}

    start_result = direct_servo.apply_pose_name(start_pose_name, step_delay_ms=step_delay_ms)
    print(f"[pick_flow] STEP 1/6 - start_pose applied: {start_result}")

    if start_pose_settle_s > 0:
        print(f"[pick_flow] STEP 2/6 - Cho settle {start_pose_settle_s}s de servo dat vi tri start...")
        time.sleep(start_pose_settle_s)

    print(f"[pick_flow] STEP 3/6 - Mo gripper (CH_5 open)...")
    gripper_open_result = direct_servo.set_gripper(close=False)
    print(f"[pick_flow] STEP 3/6 - Gripper open: {gripper_open_result}")

    arm_order = (
        getattr(direct_servo, "pick_arm_joint_order", None)
        or ["CH_3", "CH_2", "CH_1", "CH_4"]
    )
    arm_steps = getattr(direct_servo, "pick_arm_motion_steps", None)
    speed_map = getattr(direct_servo, "joint_speed_dps", None)
    print(
        f"[pick_flow] STEP 4/6 - Di chuyen den pose_name='{pose_name}' "
        f"order={arm_order} steps={arm_steps} speed_map={speed_map} (ServoKit native)..."
    )
    arm_result = direct_servo.apply_angles(
        arm_only_angles,
        step_delay_ms=step_delay_ms,
        joint_order=arm_order,
        motion_steps=arm_steps,
        speed_map=speed_map,
    )
    print(f"[pick_flow] STEP 4/6 - arm lenh da gui. Cho {arm_pose_settle_s}s de servo physically dat vi tri...")
    if arm_pose_settle_s > 0:
        time.sleep(arm_pose_settle_s)
    print(f"[pick_flow] STEP 4/6 - arm settle xong: {arm_result}")

    print(f"[pick_flow] STEP 5/6 - Dong gripper (CH_5 close)...")
    gripper_close_result = direct_servo.set_gripper(close=True)
    print(f"[pick_flow] STEP 5/6 - Gripper close: {gripper_close_result}")

    print(f"[pick_flow] STEP 6/6 - Quay ve start_pose='{start_pose_name}' theo motion steps...")
    return_arm_angles = {k: v for k, v in poses[start_pose_name].items() if k != "CH_5"}
    return_result = direct_servo.apply_angles(
        return_arm_angles,
        step_delay_ms=step_delay_ms,
        joint_order=arm_order,
        motion_steps=arm_steps,
        speed_map=speed_map,
    )
    print(f"[pick_flow] STEP 6/6 - return start_pose arm applied: {return_result}")
    print(f"[pick_flow] DONE - flow hoan thanh.")

    return {
        "flow": f"start_pose_wait_open_gripper_apply_{pose_name}_close_gripper_return_start_pose",
        "pose_name": pose_name,
        "start_pose": start_result,
        "gripper_open": gripper_open_result,
        "arm": arm_result,
        "gripper_close": gripper_close_result,
            "return_start": {"pose_name": start_pose_name, "applied": return_result},
    }


class RoiPolygonItem(BaseModel):
    code: str = ""
    name: str = ""
    points: List[List[float]]


class RoiPolygonRequest(BaseModel):
    points: List[List[float]] | None = None
    polygons: List[List[List[float]]] | None = None
    items: List[RoiPolygonItem] | None = None


class RoiLibrarySaveRequest(BaseModel):
    code: str
    name: str = ""
    points: List[List[float]] | None = None


class TextCommandRequest(BaseModel):
    text: str


class CameraSwitchRequest(BaseModel):
    index: int


ROI_DRAW_COLORS = [
    (0, 200, 255),
    (255, 180, 0),
    (203, 107, 255),
    (125, 255, 176),
    (92, 138, 255),
]


def _draw_roi_polygons(frame, polygons: List[Polygon]):
    for idx, polygon in enumerate(polygons):
        if len(polygon) < 2:
            continue
        color = ROI_DRAW_COLORS[idx % len(ROI_DRAW_COLORS)]
        pts = [(int(x), int(y)) for x, y in polygon]
        for i in range(1, len(pts)):
            cv2.line(frame, pts[i - 1], pts[i], color, 2)
        if len(pts) >= 3:
            cv2.line(frame, pts[-1], pts[0], color, 2)
        for x, y in pts:
            cv2.circle(frame, (x, y), 4, color, -1)
    return frame


def create_liveview_app(detector: YoloDetector, settings: Settings, confidence_min: float = 0.25) -> FastAPI:
    direct_servo = DirectServoController(settings=settings)
    pick_execution_lock = threading.Lock()
    shutdown_in_progress = threading.Event()
    shutdown_done = {"value": False}

    def _shutdown_servos() -> None:
        if shutdown_done["value"]:
            return
        shutdown_done["value"] = True
        shutdown_in_progress.set()
        print("Dang ve pre_stop_pose va ngat PWM servo...")
        try:
            # Wait for any in-flight pick motion to finish before shutdown.
            with pick_execution_lock:
                result = direct_servo.shutdown_safe()
                if SHUTDOWN_EXTRA_WAIT_SECONDS > 0:
                    time.sleep(SHUTDOWN_EXTRA_WAIT_SECONDS)
            print(f"Servo shutdown: {result}")
        except Exception as exc:
            print(f"Servo shutdown failed: {exc}")

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        yield
        _shutdown_servos()

    app = FastAPI(title="AI Service LiveView", version="1.0.0", lifespan=lifespan)
    app.state.shutdown_servos = _shutdown_servos

    roi_polygons: List[Polygon] = load_roi_polygons(settings.roi_polygon_file)
    state: Dict[str, Any] = {
        "updated_at": "",
        "detections": [],
        "roi_objects": [],
        "confidence_min": confidence_min,
        "roi_polygons": [[[x, y] for x, y in polygon] for polygon in roi_polygons],
        "frame_width": 0,
        "frame_height": 0,
        "voice_last_text": "",
        "voice_last_result": None,
        "voice_updated_at": "",
        "last_command_text": "",
        "last_command_at": 0.0,
        "last_pick_context": None,
        "camera_index": detector.camera_index,
    }
    roi_log_state: Dict[str, Any] = {
        "last_snapshot": None,
        "last_log_at": 0.0,
    }
    available_objects = list(load_object_recipes(settings.object_map_file).keys())
    object_aliases = load_object_aliases(settings.voice_aliases_file, available_objects)
    roi_pose_config = load_roi_pose_config(settings.roi_pose_map_file)
    roi_pose_rules = roi_pose_config.rules
    roi_default_poses = roi_pose_config.default_poses
    roi_migration_done = {"value": False}

    def _try_migrate_roi_files(frame_width: int, frame_height: int) -> None:
        if frame_width <= 0 or frame_height <= 0 or roi_migration_done["value"]:
            return
        migrate_roi_file_to_normalized(settings.roi_polygon_file, frame_width, frame_height)
        migrate_roi_library_to_normalized(settings.roi_library_file, frame_width, frame_height)
        roi_migration_done["value"] = True
        entries = load_roi_entries(settings.roi_polygon_file)
        state["roi_polygons"] = [[[x, y] for x, y in entry.points] for entry in entries]

    probe_frame, _ = detector.read_frame_and_detections()
    if probe_frame is not None:
        probe_width = int(probe_frame.shape[1])
        probe_height = int(probe_frame.shape[0])
        state["frame_width"] = probe_width
        state["frame_height"] = probe_height
        _try_migrate_roi_files(probe_width, probe_height)

    def _normalize_roi_polygon_points(polygon: Polygon) -> Polygon:
        frame_width = float(state.get("frame_width") or 0)
        frame_height = float(state.get("frame_height") or 0)
        if polygon_looks_like_pixels(polygon):
            if frame_width <= 0 or frame_height <= 0:
                raise HTTPException(
                    status_code=400,
                    detail="Chua co kich thuoc frame de chuyen pixel sang toa do 0-1. Doi camera stream roi thu lai.",
                )
            return ensure_normalized_polygon(polygon, frame_width, frame_height)
        return [(max(0.0, min(1.0, float(x))), max(0.0, min(1.0, float(y)))) for x, y in polygon]

    def _roi_object_summary(detections: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        frame_width = float(state.get("frame_width") or 0)
        frame_height = float(state.get("frame_height") or 0)
        entries = load_roi_entries(settings.roi_polygon_file)
        summaries: List[Dict[str, Any]] = []
        for index, entry in enumerate(entries):
            if len(entry.points) < 3:
                continue
            roi_code = entry.code.strip() if entry.code else f"roi_{index + 1}"
            entry_code_norm = normalize_roi_code(roi_code)
            best_by_label: Dict[str, float] = {}
            for det in detections:
                polygon_codes = {
                    normalize_roi_code(str(code))
                    for code in (det.get("polygon_roi_codes") or [])
                    if str(code).strip()
                }
                in_this_roi = entry_code_norm in polygon_codes
                if not in_this_roi:
                    center = det.get("center_xy") or [0.0, 0.0]
                    norm_point = pixel_point_to_normalized(
                        (float(center[0]), float(center[1])),
                        frame_width,
                        frame_height,
                    )
                    in_this_roi = point_in_polygon(norm_point, entry.points)
                if not in_this_roi:
                    continue
                label = str(det.get("label", "")).strip()
                if not label:
                    continue
                confidence = float(det.get("confidence", 0.0))
                if label not in best_by_label or confidence > best_by_label[label]:
                    best_by_label[label] = confidence
            objects = [
                {"label": label, "confidence": round(confidence, 4)}
                for label, confidence in sorted(best_by_label.items(), key=lambda item: item[1], reverse=True)
            ]
            summaries.append(
                {
                    "roi_code": roi_code,
                    "roi_name": entry.name or roi_code,
                    "objects": objects,
                    "object_labels": [item["label"] for item in objects],
                }
            )
        return summaries

    def _log_roi_objects_if_changed(roi_objects: List[Dict[str, Any]]) -> None:
        # Log only when ROI occupancy changes (or every 2s while non-empty)
        # so terminal remains readable during live stream.
        snapshot = tuple(
            (
                str(item.get("roi_code", "")),
                tuple(
                    (str(obj.get("label", "")), float(obj.get("confidence", 0.0)))
                    for obj in (item.get("objects") or [])
                ),
            )
            for item in roi_objects
        )
        now = time.monotonic()
        changed = snapshot != roi_log_state["last_snapshot"]
        non_empty = any(item.get("objects") for item in roi_objects)
        if not changed and not (non_empty and now - float(roi_log_state["last_log_at"]) >= 2.0):
            return

        roi_log_state["last_snapshot"] = snapshot
        roi_log_state["last_log_at"] = now

        parts: List[str] = []
        for item in roi_objects:
            roi_code = str(item.get("roi_code", "") or "?")
            roi_name = str(item.get("roi_name", "") or roi_code)
            objects = item.get("objects") or []
            if not objects:
                parts.append(f"{roi_code}({roi_name}): (trong)")
                continue
            obj_desc = ", ".join(
                f"{str(obj.get('label', '?'))}:{float(obj.get('confidence', 0.0)):.2f}"
                for obj in objects
            )
            parts.append(f"{roi_code}({roi_name}): {obj_desc}")
        print(f"[roi_watch] {' | '.join(parts)}")

    def _draw_frame_detections(frame, detections: List[Detection]) -> None:
        frame_width = float(state.get("frame_width") or 0)
        frame_height = float(state.get("frame_height") or 0)
        active_rois = load_roi_polygons(settings.roi_polygon_file)
        font = cv2.FONT_HERSHEY_SIMPLEX
        for det in detections:
            if det.confidence < confidence_min:
                continue
            in_roi = point_in_any_roi_pixel(det.center_xy, active_rois, frame_width, frame_height)
            color = (64, 255, 64) if in_roi else (64, 180, 255)
            x1, y1, x2, y2 = [int(v) for v in det.bbox_xyxy]
            cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
            polygon_codes = find_polygon_roi_codes_for_point(
                det.center_xy,
                polygon_path=settings.roi_polygon_file,
                frame_width=frame_width,
                frame_height=frame_height,
            )
            roi_note = f" @{polygon_codes[0]}" if polygon_codes else ""
            label = f"{det.label} {det.confidence:.2f}{roi_note}"
            scale = 0.55
            thickness = 2
            (text_w, text_h), baseline = cv2.getTextSize(label, font, scale, thickness)
            pad = 4
            if y1 - text_h - pad * 2 >= 0:
                box_y1 = y1 - text_h - pad * 2
                text_y = y1 - pad
            else:
                box_y1 = y2 + pad
                text_y = y2 + text_h + pad
            box_x2 = min(frame.shape[1] - 1, x1 + text_w + pad * 2)
            cv2.rectangle(frame, (x1, box_y1), (box_x2, box_y1 + text_h + pad * 2), (0, 0, 0), -1)
            cv2.putText(frame, label, (x1 + pad, text_y), font, scale, color, thickness, cv2.LINE_AA)

    def _serialize_detections(detections: List[Detection]) -> List[Dict[str, Any]]:
        frame_width = float(state.get("frame_width") or 0)
        frame_height = float(state.get("frame_height") or 0)
        active_rois = load_roi_polygons(settings.roi_polygon_file)
        serialized: List[Dict[str, Any]] = []
        for d in detections:
            if d.confidence < confidence_min:
                continue
            polygon_roi_codes = find_polygon_roi_codes_for_point(
                d.center_xy,
                polygon_path=settings.roi_polygon_file,
                frame_width=frame_width,
                frame_height=frame_height,
            )
            serialized.append(
                {
                    "label": d.label,
                    "confidence": round(d.confidence, 4),
                    "bbox_xyxy": [round(v, 2) for v in d.bbox_xyxy],
                    "center_xy": [round(v, 2) for v in d.center_xy],
                    "center_xy_norm": list(
                        pixel_point_to_normalized(d.center_xy, frame_width, frame_height)
                    ),
                    "in_roi": point_in_any_roi_pixel(d.center_xy, active_rois, frame_width, frame_height),
                    "polygon_roi_codes": polygon_roi_codes,
                    "roi_codes": find_roi_codes_for_point(
                        d.center_xy,
                        library_path=settings.roi_library_file,
                        polygon_path=settings.roi_polygon_file,
                        frame_width=frame_width,
                        frame_height=frame_height,
                    ),
                }
            )
        return serialized

    def _polygon_roi_codes_for_point(center_xy: List[float]) -> List[str]:
        frame_width = float(state.get("frame_width") or 0)
        frame_height = float(state.get("frame_height") or 0)
        return find_polygon_roi_codes_for_point(
            (float(center_xy[0]), float(center_xy[1])),
            polygon_path=settings.roi_polygon_file,
            frame_width=frame_width,
            frame_height=frame_height,
        )

    def _resolve_pick_pose_name(
        target_label: str,
        center_xy: List[float],
        polygon_roi_codes: List[str] | None = None,
    ) -> tuple[str, List[str]]:
        codes = list(polygon_roi_codes or [])
        if not codes:
            codes = _polygon_roi_codes_for_point(center_xy)
        pose_name = resolve_pose_from_roi_codes(
            target_label,
            codes,
            roi_pose_rules,
            default_poses=roi_default_poses,
            default_pose_name=settings.direct_servo_pick_pose_name,
        )
        return pose_name, codes

    def _poll_voice_text() -> str:
        response = requests.get(
            settings.voice_poll_url,
            params={"consumer": settings.voice_poll_consumer, "wait": settings.voice_poll_wait_s},
            timeout=settings.voice_poll_wait_s + 5,
        )
        response.raise_for_status()
        payload = response.json()

        if isinstance(payload, dict):
            ready = payload.get("ready")
            if ready is False:
                return ""
            for key in ("text", "message", "content", "transcript"):
                value = payload.get(key)
                if isinstance(value, str) and value.strip():
                    return value.strip()
        if isinstance(payload, str) and payload.strip():
            return payload.strip()
        return ""

    def _execute_pick_if_detected(target_label: str) -> Dict[str, Any]:
        if shutdown_in_progress.is_set():
            return {
                "executed": False,
                "error_vi": "He thong dang tat, tam khoa lenh gap de doi canh tay ve pre_stop an toan.",
            }
        active_pose_config = load_roi_pose_config(settings.roi_pose_map_file)
        active_pose_rules = active_pose_config.rules
        active_default_poses = active_pose_config.default_poses
        default_pose_name = settings.direct_servo_pick_pose_name
        deadline = time.time() + settings.frame_wait_timeout_s
        candidate = None
        while time.time() < deadline:
            frame_width = float(state.get("frame_width") or 0)
            frame_height = float(state.get("frame_height") or 0)
            current_detections = list(state.get("detections") or [])
            candidate = find_best_pick_candidate(
                target_label,
                current_detections,
                active_pose_rules,
                polygon_path=settings.roi_polygon_file,
                default_poses=active_default_poses,
                default_pose_name=default_pose_name,
                frame_width=frame_width,
                frame_height=frame_height,
                confidence_min=confidence_min,
            )
            if candidate is not None:
                break
            time.sleep(0.05)

        if candidate is None:
            num_dets = len(list(state.get("detections") or []))
            print(
                f"[pick] CANDIDATE=None target='{target_label}' "
                f"dets_count={num_dets} "
                f"rules={[(r.roi_code, r.object_key, r.pose_name) for r in active_pose_rules]} "
                f"frame={frame_width}x{frame_height}"
            )
            return {
                "executed": False,
                "error_vi": (
                    f"Khong tim thay rule pose cho '{target_label}' trong ROI dang detect. "
                    f"Hien tai chi map roi_1 + bottle -> bottle_pose."
                ),
            }

        pose_name = candidate.pose_name
        print(
            "[pick] CANDIDATE FOUND "
            f"lenh={target_label} "
            f"detect={candidate.detected_label}({candidate.confidence:.3f}) "
            f"roi={candidate.roi_code} "
            f"pose={pose_name} "
            f"-> bat dau pick flow..."
        )

        try:
            with pick_execution_lock:
                flow = _run_pick_with_start_pose_sync(
                    direct_servo=direct_servo,
                    pose_name=pose_name,
                    step_delay_ms=settings.direct_servo_step_delay_ms,
                )
        except Exception as exc:
            import traceback
            print(f"[pick_flow] EXCEPTION khi chay pick flow: {exc}")
            traceback.print_exc()
            return {"executed": False, "error_vi": f"Loi dieu khien servo: {exc}"}

        applied_arm = (flow or {}).get("arm") or {}

        return {
            "executed": True,
            "command_object": target_label,
            "detected": {
                "label": candidate.detected_label,
                "confidence": candidate.confidence,
                "center_xy": candidate.detection.get("center_xy") or [0.0, 0.0],
                "polygon_roi_codes": [candidate.roi_code],
                "roi_codes": candidate.detection.get("roi_codes") or [],
            },
            "roi_code": candidate.roi_code,
            "roi_name": candidate.roi_name,
            "pose_name": pose_name,
            "applied_angles": applied_arm,
            "message_vi": (
                f"Lenh '{target_label}' -> detect '{candidate.detected_label}' "
                f"trong {candidate.roi_name} ({candidate.roi_code}) "
                f"-> pose '{pose_name}' "
                f"(conf {candidate.confidence:.3f})."
            ),
            "result": flow,
        }

    def _handle_text_command(text: str) -> Dict[str, Any]:
        received_at = _iso_now()
        state["voice_last_text"] = text
        state["voice_updated_at"] = received_at
        state["voice_last_result"] = {
            "ok": True,
            "input_text": text,
            "message_vi": "Da nhan voice text, dang xu ly lenh.",
            "updated_at": received_at,
        }

        parsed = parse_vi_command(text, available_objects=available_objects, object_aliases=object_aliases)
        hardware_result: Dict[str, Any] = {"executed": False}
        normalized_command = normalize_command_text(text)
        now = time.monotonic()
        recently_executed = (
            normalized_command
            and normalized_command == state.get("last_command_text")
            and now - float(state.get("last_command_at") or 0.0) < 5.0
        )
        if recently_executed:
            hardware_result = {"executed": False, "skipped": True, "message_vi": "Bo qua lenh lap de tranh servo bi giat."}
        elif parsed["intent"] == "pick_object" and parsed["object_name"]:
            hardware_result = _execute_pick_if_detected(parsed["object_name"])
            if hardware_result.get("executed"):
                state["last_command_text"] = normalized_command
                state["last_command_at"] = now
                if hardware_result.get("message_vi"):
                    parsed = {**parsed, "message_vi": hardware_result["message_vi"]}
        elif parsed["intent"] == "release":
            if shutdown_in_progress.is_set():
                hardware_result = {
                    "executed": False,
                    "error_vi": "He thong dang tat, bo qua lenh nha kep de uu tien ve pre_stop an toan.",
                }
            else:
                try:
                    release_pose_name = str(settings.direct_servo_release_pose_name).strip()
                    arm_order = (
                        getattr(direct_servo, "pick_arm_joint_order", None)
                        or ["CH_3", "CH_2", "CH_1", "CH_4"]
                    )
                    arm_steps = getattr(direct_servo, "pick_arm_motion_steps", None)
                    speed_map = getattr(direct_servo, "joint_speed_dps", None)
                    arm_result: Dict[str, float] = {}
                    with pick_execution_lock:
                        poses = direct_servo.fetch_poses()
                        last_pick = state.get("last_pick_context") or {}
                        if (
                            str(last_pick.get("roi_code", "")).strip().lower() == "roi_2"
                            and str(last_pick.get("object_name", "")).strip().lower() == "mouse"
                            and "thado_mouse_roi2" in poses
                        ):
                            release_pose_name = "thado_mouse_roi2"
                        pose = poses.get(release_pose_name)
                        if isinstance(pose, dict):
                            arm_angles = {k: float(v) for k, v in pose.items() if k != "CH_5"}
                            if arm_angles:
                                print(
                                    f"[release_flow] apply pose='{release_pose_name}' "
                                    f"order={arm_order} steps={arm_steps}"
                                )
                                arm_result = direct_servo.apply_angles(
                                    arm_angles,
                                    step_delay_ms=settings.direct_servo_step_delay_ms,
                                    joint_order=arm_order,
                                    motion_steps=arm_steps,
                                    speed_map=speed_map,
                                )
                        else:
                            print(
                                f"[release_flow] pose '{release_pose_name}' not found. "
                                "Skip arm move and release CH_5 only."
                            )
                        gripper_result = direct_servo.release_gripper()
                        return_arm_result: Dict[str, float] = {}
                        start_pose = poses.get(START_POSE_NAME)
                        if isinstance(start_pose, dict):
                            return_arm_angles = {k: float(v) for k, v in start_pose.items() if k != "CH_5"}
                            if return_arm_angles:
                                print(
                                    f"[release_flow] return start pose='{START_POSE_NAME}' "
                                    f"steps={RELEASE_RETURN_MOTION_STEPS}"
                                )
                                return_arm_result = direct_servo.apply_angles(
                                    return_arm_angles,
                                    step_delay_ms=settings.direct_servo_step_delay_ms,
                                    joint_order=arm_order,
                                    motion_steps=RELEASE_RETURN_MOTION_STEPS,
                                    speed_map=speed_map,
                                )
                    hardware_result = {
                        "executed": True,
                        "release_pose_name": release_pose_name,
                        "arm": arm_result,
                        "joint": "CH_5",
                        "result": gripper_result,
                        "return_start": {"pose_name": START_POSE_NAME, "applied": return_arm_result},
                    }
                    state["last_command_text"] = normalized_command
                    state["last_command_at"] = now
                except DirectServoError as exc:
                    hardware_result = {"executed": False, "error_vi": f"Loi mo kep: {exc}"}

        result = {
            "ok": parsed["intent"] != "unknown",
            "input_text": text,
            "intent": parsed["intent"],
            "action": parsed["action"],
            "object_name": parsed["object_name"],
            "matched_keywords": parsed["matched_keywords"],
            "message_vi": parsed["message_vi"],
            "supported_objects": available_objects,
            "hardware": hardware_result,
            "updated_at": _iso_now(),
        }
        state["voice_last_result"] = result
        state["voice_updated_at"] = result["updated_at"]
        if parsed["intent"] == "pick_object" and hardware_result.get("executed"):
            state["last_pick_context"] = {
                "object_name": hardware_result.get("command_object") or parsed.get("object_name"),
                "roi_code": hardware_result.get("roi_code"),
                "pose_name": hardware_result.get("pose_name"),
                "updated_at": result["updated_at"],
            }
        return result

    def _voice_poll_worker() -> None:
        while True:
            try:
                text = _poll_voice_text()
                if text:
                    _handle_text_command(text)
            except Exception as exc:
                state["voice_last_result"] = {
                    "ok": False,
                    "message_vi": f"Loi poll voice: {exc}",
                    "updated_at": _iso_now(),
                }
            time.sleep(max(0.1, settings.voice_poll_interval_s))

    @app.get("/", response_class=HTMLResponse)
    def index() -> str:
        return """
<!doctype html>
<html>
  <head>
    <meta charset="utf-8" />
    <title>AI Service LiveView</title>
    <style>
      body { background: #111; color: #eee; font-family: Arial, sans-serif; margin: 16px; }
      h2 { margin: 0 0 12px 0; }
      .row { display: flex; gap: 16px; align-items: flex-start; }
      #viewer-wrap { position: relative; width: fit-content; }
      img { width: 960px; max-width: 70vw; border: 1px solid #333; border-radius: 8px; display: block; }
      canvas { position: absolute; left: 0; top: 0; pointer-events: auto; }
      pre { background: #1b1b1b; border: 1px solid #333; border-radius: 8px; padding: 12px; min-width: 300px; max-width: 520px; overflow: auto; }
      .muted { color: #aaa; font-size: 12px; margin-top: 8px; }
      .controls { margin: 8px 0; display: flex; gap: 8px; align-items: center; }
      button { background: #222; color: #eee; border: 1px solid #444; border-radius: 6px; padding: 6px 10px; cursor: pointer; }
      button:hover { border-color: #777; }
      button.active { border-color: #9fd3ff; color: #9fd3ff; }
      #roiStatus.ok { color: #7dffb0; }
      #roiStatus.warn { color: #ffc800; }
      #roiSelected {
        display: inline-block; margin-left: 8px; padding: 4px 10px; border-radius: 6px;
        background: #1f2a1f; border: 1px solid #3d6b3d; color: #b8ffcb; font-size: 13px;
        min-width: 180px;
      }
      #roiSelected.empty { color: #888; border-color: #333; background: #1b1b1b; }
      .panel { margin-bottom: 14px; }
      .text-input {
        width: 520px; max-width: 70vw; background: #1b1b1b; color: #eee;
        border: 1px solid #333; border-radius: 8px; padding: 10px;
      }
      .text-input:focus { outline: none; border-color: #777; }
      .result { margin-top: 6px; font-size: 13px; color: #9fd3ff; min-height: 18px; }
      .result.error { color: #ff8a8a; }
      .roi-object-panels { display: flex; flex-direction: column; gap: 8px; margin-top: 8px; }
      .roi-object-card {
        width: 520px; max-width: 70vw; background: #1b1b1b; color: #eee;
        border: 1px solid #333; border-radius: 8px; padding: 10px 12px;
      }
      .roi-object-card .roi-code { color: #ffc800; font-weight: bold; font-size: 14px; }
      .roi-object-card .roi-objects { color: #9fd3ff; margin-top: 4px; font-size: 13px; }
      .roi-object-card.empty .roi-objects { color: #888; }
      .code-input {
        width: 160px; background: #1b1b1b; color: #eee; border: 1px solid #333;
        border-radius: 8px; padding: 8px;
      }
    </style>
  </head>
  <body>
    <h2>AI Service LiveView</h2>
    <div class="controls">
      <button id="saveRoi">Luu ROI</button>
      <button id="editRoi">Sua ROI</button>
      <button id="cancelRoi" type="button" style="display:none;">Huy sua</button>
      <button id="addRoi">Them ROI</button>
      <button id="deleteRoi">Xoa ROI nay</button>
      <button id="clearRoi">Xoa tat ca</button>
      <span class="muted">Camera:</span>
      <button id="cam0" type="button">Cam 0</button>
      <button id="cam1" type="button">Cam 1</button>
      <span id="camStatus" class="muted"></span>
      <span id="roiStatus" class="muted"></span>
      <span id="roiSelected" class="empty">Chua chon ROI</span>
    </div>
    <div class="muted" style="margin-bottom: 10px;">
      Click vao ROI de sua ngay: keo <b>goc</b> doi hinh, keo <b>trong vung</b> doi vi tri, chuot phai xoa diem. <b>Luu ROI</b> de luu, Esc huy.
    </div>
    <div class="row">
      <div id="viewer-wrap">
        <img id="streamImage" src="/stream.mjpg" alt="live stream" />
        <canvas id="roiCanvas"></canvas>
      </div>
      <div>
        <div class="panel">
          <div class="muted">Ma ROI (thu vien — dung cho script/API khac)</div>
          <div class="controls" style="margin-top: 6px; flex-wrap: wrap;">
            <input id="roiCode" class="code-input" type="text" placeholder="ma roi, vd: zone_trai" />
            <input id="roiName" class="code-input" type="text" placeholder="ten (tuy chon)" style="width: 180px;" />
            <button id="saveRoiCode" type="button">Luu ma ROI</button>
            <select id="roiCodeSelect" class="code-input" style="width: 180px;">
              <option value="">-- Chon ma da luu --</option>
            </select>
            <button id="loadRoiCode" type="button">Tai ma</button>
            <button id="deleteRoiCode" type="button">Xoa ma thu vien</button>
            <button id="clearRoiCode" type="button">Go ma tren ROI</button>
          </div>
          <div id="roiCodeResult" class="result"></div>
          <div class="muted">Vat the dang detect trong tung ROI:</div>
          <div id="roiObjectPanels" class="roi-object-panels"></div>
        </div>
        <div class="panel">
          <div class="muted">Nhap lenh text (mau chuan)</div>
          <div class="muted" style="margin-top:4px; line-height:1.5;">
            Gap chai/lọ: <code>gap lo thuoc</code>, <code>gap chai nuoc</code>, <code>nhat cai chai</code><br/>
            Gap coc: <code>gap cai coc</code> | Nha kep: <code>nha kep</code><br/>
            <b>bottle_pose</b> chi khi detect <b>bottle</b> trong <b>ROI 1</b>. Khong fallback.
          </div>
          <div class="controls" style="margin-top: 6px;">
            <input id="commandText" class="text-input" type="text" placeholder="gap lo thuoc" />
            <button id="sendCommand" type="button">Gui lenh</button>
          </div>
          <div id="commandResult" class="result"></div>
        </div>
        <div class="panel">
          <div class="muted">Voice text (tu poll)</div>
          <input id="voiceText" class="text-input" type="text" readonly />
          <div class="muted">Auto-refresh voice every 500ms</div>
        </div>
      </div>
    </div>
    <script>
      const img = document.getElementById('streamImage');
      const canvas = document.getElementById('roiCanvas');
      const roiStatus = document.getElementById('roiStatus');
      const roiSelected = document.getElementById('roiSelected');
      const ctx = canvas.getContext('2d');
      const editRoiBtn = document.getElementById('editRoi');
      const cancelRoiBtn = document.getElementById('cancelRoi');
      const roiCodeInput = document.getElementById('roiCode');
      const roiNameInput = document.getElementById('roiName');
      const roiCodeSelect = document.getElementById('roiCodeSelect');
      const roiCodeResult = document.getElementById('roiCodeResult');
      const roiObjectPanels = document.getElementById('roiObjectPanels');
      const CLOSE_RADIUS = 18;
      const POINT_HIT_RADIUS = 12;
      const POLY_COLORS = ['#ffc800', '#00d4ff', '#ff6bcb', '#7dffb0', '#ff8a5c'];

      let polygons = [];
      let activePolyIndex = -1;
      let frameWidth = 0;
      let frameHeight = 0;
      let isEditing = false;
      let hoverPoint = null;
      let dragPolyIndex = -1;
      let dragVertexIndex = -1;
      let dragPolyBodyIndex = -1;
      let dragBodyStartDisplay = null;
      let dragBodyStartFramePoints = null;
      let didDrag = false;
      let hoverVertex = null;
      let hoverPolyIndex = -1;
      let editSnapshot = null;
      let drawSnapshot = null;
      let drawScheduled = false;
      let lastHoverKey = '';

      function scheduleDraw() {
        if (drawScheduled) return;
        drawScheduled = true;
        requestAnimationFrame(() => {
          drawScheduled = false;
          drawAllPolygons();
        });
      }

      function polygonsStateKey(rawItems) {
        return JSON.stringify(rawItems || []);
      }

      function currentPolygonsKey() {
        return JSON.stringify(serializePolygons());
      }

      function formatPolyLabel(poly, index) {
        if (poly.code && poly.name && poly.name !== poly.code) return poly.code + ' — ' + poly.name;
        if (poly.code) return poly.code;
        if (poly.name) return poly.name;
        return 'ROI #' + (index + 1);
      }

      function updateRoiSelected(poly, index) {
        if (!poly || index < 0) {
          roiSelected.textContent = 'Chua chon ROI';
          roiSelected.className = 'empty';
          return;
        }
        const label = formatPolyLabel(poly, index);
        const detail = poly.code ? ('Ma: ' + poly.code) : ('Thu tu: #' + (index + 1));
        roiSelected.textContent = label + ' | ' + detail + ' | ' + poly.framePoints.length + ' diem';
        roiSelected.className = '';
      }

      function selectPolygon(polyIndex) {
        if (polyIndex < 0 || polyIndex >= polygons.length) return;
        const changed = activePolyIndex !== polyIndex;
        activePolyIndex = polyIndex;
        const poly = polygons[polyIndex];
        updateRoiSelected(poly, polyIndex);
        if (changed) {
          setRoiStatus('Dang chon: ' + formatPolyLabel(poly, polyIndex), 'ok');
          roiCodeInput.value = poly.code || '';
          roiNameInput.value = poly.name || '';
          if (poly.code) roiCodeSelect.value = poly.code;
        }
        drawAllPolygons();
      }

      function applyRoiMetaFromInputs() {
        const poly = getActivePoly();
        if (!poly) return;
        poly.code = roiCodeInput.value.trim();
        const name = roiNameInput.value.trim();
        poly.name = name || poly.code || formatPolyLabel(poly, activePolyIndex);
        updateRoiSelected(poly, activePolyIndex);
      }

      function pointInDisplayPolygon(displayPoint, displayVerts) {
        if (displayVerts.length < 3) return false;
        const x = displayPoint[0];
        const y = displayPoint[1];
        let inside = false;
        for (let i = 0, j = displayVerts.length - 1; i < displayVerts.length; j = i++) {
          const xi = displayVerts[i][0];
          const yi = displayVerts[i][1];
          const xj = displayVerts[j][0];
          const yj = displayVerts[j][1];
          const intersect = ((yi > y) !== (yj > y))
            && (x < (xj - xi) * (y - yi) / ((yj - yi) || 1e-9) + xi);
          if (intersect) inside = !inside;
        }
        return inside;
      }

      function hitTestPolygonArea(displayPoint) {
        for (let pi = polygons.length - 1; pi >= 0; pi--) {
          const poly = polygons[pi];
          if (!poly.closed || poly.framePoints.length < 3) continue;
          if (pointInDisplayPolygon(displayPoint, polyDisplayPoints(poly))) return pi;
        }
        return -1;
      }

      function setRoiStatus(text, kind) {
        roiStatus.textContent = text;
        roiStatus.className = 'muted' + (kind ? ' ' + kind : '');
      }

      function dist(a, b) {
        const dx = a[0] - b[0];
        const dy = a[1] - b[1];
        return Math.sqrt(dx * dx + dy * dy);
      }

      function clamp01(value) {
        return Math.max(0, Math.min(1, value));
      }

      function toNormCoords(displayPoint) {
        if (!canvas.width || !canvas.height) {
          return [displayPoint[0], displayPoint[1]];
        }
        return [
          clamp01(displayPoint[0] / canvas.width),
          clamp01(displayPoint[1] / canvas.height),
        ];
      }

      function toDisplayCoords(normPoint) {
        if (Math.abs(normPoint[0]) > 1.5 || Math.abs(normPoint[1]) > 1.5) {
          if (!frameWidth || !frameHeight || !canvas.width || !canvas.height) {
            return [normPoint[0], normPoint[1]];
          }
          return [
            normPoint[0] * canvas.width / frameWidth,
            normPoint[1] * canvas.height / frameHeight,
          ];
        }
        if (!canvas.width || !canvas.height) {
          return [normPoint[0], normPoint[1]];
        }
        return [
          normPoint[0] * canvas.width,
          normPoint[1] * canvas.height,
        ];
      }

      function polyDisplayPoints(poly) {
        return poly.framePoints.map(toDisplayCoords);
      }

      function getActivePoly() {
        if (activePolyIndex < 0 || activePolyIndex >= polygons.length) return null;
        return polygons[activePolyIndex];
      }

      function hasOpenPolygon() {
        return polygons.some((poly) => !poly.closed && poly.framePoints.length > 0);
      }

      function closedPolygonCount() {
        return polygons.filter((poly) => poly.closed && poly.framePoints.length >= 3).length;
      }

      function ensureOpenPolygon() {
        if (activePolyIndex >= 0) {
          const active = polygons[activePolyIndex];
          if (active && !active.closed) return active;
        }
        polygons.push({ framePoints: [], closed: false, code: '', name: 'ROI ' + (polygons.length + 1) });
        activePolyIndex = polygons.length - 1;
        return polygons[activePolyIndex];
      }

      function clearBodyDrag() {
        dragPolyBodyIndex = -1;
        dragBodyStartDisplay = null;
        dragBodyStartFramePoints = null;
      }

      function movePolygonBody(polyIndex, displayPoint) {
        if (!dragBodyStartDisplay || !dragBodyStartFramePoints || !canvas.width || !canvas.height) return;
        const dxNorm = (displayPoint[0] - dragBodyStartDisplay[0]) / canvas.width;
        const dyNorm = (displayPoint[1] - dragBodyStartDisplay[1]) / canvas.height;
        polygons[polyIndex].framePoints = dragBodyStartFramePoints.map(
          ([x, y]) => [clamp01(x + dxNorm), clamp01(y + dyNorm)]
        );
      }
      function hitTestAnyVertex(displayPoint) {
        for (let pi = polygons.length - 1; pi >= 0; pi--) {
          const verts = polyDisplayPoints(polygons[pi]);
          for (let vi = verts.length - 1; vi >= 0; vi--) {
            if (dist(displayPoint, verts[vi]) <= POINT_HIT_RADIUS) {
              return { polyIndex: pi, vertexIndex: vi };
            }
          }
        }
        return null;
      }

      function updateEditControls() {
        const showCancel = isEditing || hasOpenPolygon() || editSnapshot !== null;
        cancelRoiBtn.style.display = showCancel ? 'inline-block' : 'none';
      }

      function setEditMode(active) {
        isEditing = active;
        editRoiBtn.classList.toggle('active', active);
        if (active) {
          if (activePolyIndex >= 0) {
            selectPolygon(activePolyIndex);
          } else if (closedPolygonCount() === 1) {
            const onlyIndex = polygons.findIndex((poly) => poly.closed && poly.framePoints.length >= 3);
            if (onlyIndex >= 0) selectPolygon(onlyIndex);
          }
          setRoiStatus('Che do sua: ' + formatPolyLabel(getActivePoly(), activePolyIndex) + ' — keo diem, sua ma/ten, Esc de huy.', 'warn');
        }
        updateEditControls();
        drawAllPolygons();
      }

      async function forceLoadRoi() {
        const res = await fetch('/roi');
        const data = await res.json();
        if (data.frame_width) frameWidth = Number(data.frame_width);
        if (data.frame_height) frameHeight = Number(data.frame_height);
        const loaded = data.items
          || (data.polygons || []).map((poly, index) => (
            Array.isArray(poly) && poly.length > 0 && Array.isArray(poly[0])
              ? { points: poly, name: 'ROI ' + (index + 1) }
              : poly
          ))
          || (data.points ? [{ points: data.points, name: 'ROI 1' }] : []);
        applyLoadedItems(loaded);
        editSnapshot = null;
        drawSnapshot = null;
        updateEditControls();
      }

      async function cancelRoi() {
        if (editSnapshot) {
          polygons = JSON.parse(JSON.stringify(editSnapshot));
          editSnapshot = null;
        } else if (drawSnapshot) {
          polygons = JSON.parse(JSON.stringify(drawSnapshot));
          drawSnapshot = null;
        } else if (isEditing || hasOpenPolygon()) {
          await forceLoadRoi();
          setRoiStatus('Da huy sua ROI.', '');
          return;
        } else {
          return;
        }
        isEditing = false;
        editRoiBtn.classList.remove('active');
        activePolyIndex = -1;
        hoverPoint = null;
        hoverVertex = null;
        updateRoiSelected(null, -1);
        roiCodeInput.value = '';
        roiNameInput.value = '';
        updateEditControls();
        drawAllPolygons();
        setRoiStatus('Da huy thao tac ROI.', '');
      }

      function beginEditRoi() {
        editSnapshot = JSON.parse(JSON.stringify(polygons));
        drawSnapshot = null;
        setEditMode(true);
      }

      function enterEditForPolygon(polyIndex) {
        if (polyIndex < 0 || polyIndex >= polygons.length) return;
        if (!editSnapshot && !drawSnapshot) {
          editSnapshot = JSON.parse(JSON.stringify(polygons));
        }
        if (!isEditing) {
          isEditing = true;
          editRoiBtn.classList.add('active');
        }
        selectPolygon(polyIndex);
        setRoiStatus(
          'Dang sua: ' + formatPolyLabel(polygons[polyIndex], polyIndex)
            + ' — keo goc, keo vung, chuot phai xoa diem, Esc huy.',
          'warn'
        );
        updateEditControls();
        drawAllPolygons();
      }

      function beginDrawRoi() {
        drawSnapshot = JSON.parse(JSON.stringify(polygons));
        editSnapshot = null;
      }

      function fitCanvas() {
        const w = img.clientWidth;
        const h = img.clientHeight;
        if (!w || !h) return;
        canvas.width = w;
        canvas.height = h;
        canvas.style.width = w + 'px';
        canvas.style.height = h + 'px';
        drawAllPolygons();
      }

      function frameToDisplay(x, y) {
        const fw = frameWidth;
        const fh = frameHeight;
        if (!fw || !fh || !canvas.width || !canvas.height) {
          return [x, y];
        }
        return [x * canvas.width / fw, y * canvas.height / fh];
      }

      function polygonLabelAnchor(displayPoints) {
        let minX = Infinity;
        let minY = Infinity;
        for (const [x, y] of displayPoints) {
          if (x < minX) minX = x;
          if (y < minY) minY = y;
        }
        return [minX, Math.max(14, minY - 4)];
      }

      function drawAllPolygons() {
        ctx.clearRect(0, 0, canvas.width, canvas.height);
        polygons.forEach((poly, polyIndex) => {
          const displayPoints = polyDisplayPoints(poly);
          if (displayPoints.length === 0) return;
          const color = POLY_COLORS[polyIndex % POLY_COLORS.length];
          const isActive = polyIndex === activePolyIndex;
          const canEditVerts = isActive && poly.closed;
          const showClosed = poly.closed || (isEditing && isActive);

          ctx.strokeStyle = color;
          ctx.lineWidth = isActive ? 3 : 2;
          ctx.beginPath();
          ctx.moveTo(displayPoints[0][0], displayPoints[0][1]);
          for (let i = 1; i < displayPoints.length; i++) {
            ctx.lineTo(displayPoints[i][0], displayPoints[i][1]);
          }
          if (showClosed && displayPoints.length >= 3) {
            ctx.closePath();
            if (isActive) {
              ctx.save();
              ctx.fillStyle = color + '22';
              ctx.fill();
              ctx.restore();
            }
          }
          ctx.stroke();

          if (!poly.closed && isActive && hoverPoint && displayPoints.length > 0) {
            ctx.setLineDash([6, 4]);
            ctx.strokeStyle = color + '88';
            ctx.beginPath();
            ctx.moveTo(displayPoints[displayPoints.length - 1][0], displayPoints[displayPoints.length - 1][1]);
            ctx.lineTo(hoverPoint[0], hoverPoint[1]);
            ctx.stroke();
            ctx.setLineDash([]);
          }

          if (!poly.closed && isActive && displayPoints.length >= 3) {
            ctx.strokeStyle = 'rgba(125, 255, 176, 0.45)';
            ctx.lineWidth = 1;
            ctx.beginPath();
            ctx.arc(displayPoints[0][0], displayPoints[0][1], CLOSE_RADIUS, 0, Math.PI * 2);
            ctx.stroke();
          }

          for (let i = 0; i < displayPoints.length; i++) {
            const p = displayPoints[i];
            const isFirst = i === 0;
            const isHover = hoverVertex && hoverVertex.polyIndex === polyIndex && hoverVertex.vertexIndex === i;
            const isDrag = dragPolyIndex === polyIndex && dragVertexIndex === i;
            let radius = isActive ? 6 : 5;
            if (canEditVerts && (isHover || isDrag)) radius = 9;
            else if (canEditVerts) radius = 7;
            else if (!poly.closed && isActive && isFirst && displayPoints.length >= 3) radius = 7;
            ctx.beginPath();
            if (canEditVerts && (isHover || isDrag)) ctx.fillStyle = '#9fd3ff';
            else if (!poly.closed && isActive && isFirst && displayPoints.length >= 3) ctx.fillStyle = '#7dffb0';
            else ctx.fillStyle = color;
            ctx.arc(p[0], p[1], radius, 0, Math.PI * 2);
            ctx.fill();
            ctx.strokeStyle = '#111';
            ctx.lineWidth = 1;
            ctx.stroke();
          }

          if (poly.closed && displayPoints.length >= 3) {
            const [lx, ly] = polygonLabelAnchor(displayPoints);
            const label = formatPolyLabel(poly, polyIndex);
            const shortLabel = label.length > 20 ? label.slice(0, 19) + '…' : label;
            ctx.font = 'bold 12px Arial';
            const textWidth = ctx.measureText(shortLabel).width;
            ctx.fillStyle = 'rgba(0, 0, 0, 0.7)';
            ctx.fillRect(lx, ly - 14, textWidth + 8, 16);
            ctx.fillStyle = color;
            ctx.fillText(shortLabel, lx + 4, ly - 2);
          }
        });
      }

      function canvasPointFromEvent(e) {
        const rect = canvas.getBoundingClientRect();
        return [e.clientX - rect.left, e.clientY - rect.top];
      }

      function serializePolygons() {
        return polygons
          .filter((poly) => poly.closed && poly.framePoints.length >= 3)
          .map((poly, index) => ({
            code: poly.code || '',
            name: poly.name || formatPolyLabel(poly, index),
            points: poly.framePoints,
          }));
      }

      async function saveAllPolygons() {
        const payload = serializePolygons();
        const res = await fetch('/roi', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ items: payload }),
        });
        if (!res.ok) {
          const err = await res.json().catch(() => ({}));
          throw new Error(err.detail || 'Luu ROI that bai');
        }
        return res.json();
      }

      async function closeActivePolygon() {
        const active = getActivePoly();
        if (!active || active.framePoints.length < 3) {
          setRoiStatus('Can it nhat 3 diem de dong ROI.', 'warn');
          return;
        }
        applyRoiMetaFromInputs();
        active.closed = true;
        isEditing = false;
        editRoiBtn.classList.remove('active');
        editSnapshot = null;
        drawSnapshot = null;
        selectPolygon(activePolyIndex);
        hoverPoint = null;
        updateEditControls();
        drawAllPolygons();
        try {
          await saveAllPolygons();
          const count = closedPolygonCount();
          setRoiStatus('Da luu ' + count + ' ROI. Click hoac bam Them ROI de ve tiep.', 'ok');
        } catch (e) {
          setRoiStatus('Loi luu ROI: ' + e, 'warn');
        }
      }

      img.addEventListener('load', () => {
        fitCanvas();
        loadRoi({ silent: true });
      });
      window.addEventListener('resize', fitCanvas);

      canvas.addEventListener('mousedown', (e) => {
        const displayPoint = canvasPointFromEvent(e);
        const hit = hitTestAnyVertex(displayPoint);
        if (hit) {
          const poly = polygons[hit.polyIndex];
          if (poly.closed) enterEditForPolygon(hit.polyIndex);
          else selectPolygon(hit.polyIndex);
          dragPolyIndex = hit.polyIndex;
          dragVertexIndex = hit.vertexIndex;
          didDrag = false;
          clearBodyDrag();
          e.preventDefault();
          return;
        }
        if (hasOpenPolygon()) return;
        const areaHit = hitTestPolygonArea(displayPoint);
        if (areaHit >= 0 && polygons[areaHit].closed) {
          enterEditForPolygon(areaHit);
          dragPolyBodyIndex = areaHit;
          dragBodyStartDisplay = displayPoint;
          dragBodyStartFramePoints = polygons[areaHit].framePoints.map((p) => [p[0], p[1]]);
          dragPolyIndex = -1;
          dragVertexIndex = -1;
          didDrag = false;
          e.preventDefault();
        }
      });

      canvas.addEventListener('mousemove', (e) => {
        const displayPoint = canvasPointFromEvent(e);
        if (dragPolyBodyIndex >= 0) {
          didDrag = true;
          movePolygonBody(dragPolyBodyIndex, displayPoint);
          canvas.style.cursor = 'grabbing';
          scheduleDraw();
          return;
        }
        if (dragPolyIndex >= 0 && dragVertexIndex >= 0) {
          didDrag = true;
          polygons[dragPolyIndex].framePoints[dragVertexIndex] = toNormCoords(displayPoint);
          canvas.style.cursor = 'grabbing';
          scheduleDraw();
          return;
        }
        const nextHoverPoly = hitTestPolygonArea(displayPoint);
        let nextHoverVertex = hitTestAnyVertex(displayPoint);
        const active = getActivePoly();
        if (active && !active.closed) {
          hoverPoint = displayPoint;
          canvas.style.cursor = 'crosshair';
          const hoverKey = 'draw:' + displayPoint[0].toFixed(1) + ',' + displayPoint[1].toFixed(1);
          if (hoverKey !== lastHoverKey) {
            lastHoverKey = hoverKey;
            scheduleDraw();
          }
          return;
        }
        if (isEditing || activePolyIndex >= 0) {
          canvas.style.cursor = nextHoverVertex ? 'grab' : (nextHoverPoly >= 0 ? 'grab' : 'default');
        } else {
          canvas.style.cursor = nextHoverPoly >= 0 ? 'grab' : 'default';
        }
        const nextHoverKey = [
          nextHoverPoly,
          nextHoverVertex ? nextHoverVertex.polyIndex + ':' + nextHoverVertex.vertexIndex : '',
        ].join('|');
        if (nextHoverKey !== lastHoverKey) {
          hoverPolyIndex = nextHoverPoly;
          hoverVertex = nextHoverVertex;
          hoverPoint = null;
          lastHoverKey = nextHoverKey;
          scheduleDraw();
        }
      });

      canvas.addEventListener('mouseup', () => {
        if (dragPolyBodyIndex >= 0 && didDrag) {
          setRoiStatus('Da doi vi tri ' + formatPolyLabel(polygons[dragPolyBodyIndex], dragPolyBodyIndex) + '. Bam Luu ROI de luu.', 'warn');
        }
        dragPolyIndex = -1;
        dragVertexIndex = -1;
        clearBodyDrag();
        canvas.style.cursor = isEditing ? 'crosshair' : 'default';
      });

      canvas.addEventListener('mouseleave', () => {
        hoverPoint = null;
        hoverVertex = null;
        dragPolyIndex = -1;
        dragVertexIndex = -1;
        clearBodyDrag();
        canvas.style.cursor = 'default';
        drawAllPolygons();
      });

      canvas.addEventListener('contextmenu', (e) => {
        e.preventDefault();
        const displayPoint = canvasPointFromEvent(e);
        const hit = hitTestAnyVertex(displayPoint);
        if (!hit) return;
        if (hit.polyIndex !== activePolyIndex) enterEditForPolygon(hit.polyIndex);
        const poly = polygons[hit.polyIndex];
        if (poly.framePoints.length <= 3) return;
        poly.framePoints.splice(hit.vertexIndex, 1);
        setRoiStatus('Da xoa diem ' + formatPolyLabel(poly, hit.polyIndex) + '.', 'warn');
        drawAllPolygons();
      });

      canvas.addEventListener('click', async (e) => {
        if (didDrag) {
          didDrag = false;
          return;
        }
        const displayPoint = canvasPointFromEvent(e);
        const vertexHit = hitTestAnyVertex(displayPoint);
        const areaHit = hitTestPolygonArea(displayPoint);

        if (vertexHit && polygons[vertexHit.polyIndex].closed) {
          enterEditForPolygon(vertexHit.polyIndex);
          return;
        }

        if (areaHit >= 0 && !hasOpenPolygon()) {
          enterEditForPolygon(areaHit);
          return;
        }

        if (isEditing && activePolyIndex >= 0 && getActivePoly()?.closed) {
          return;
        }

        if (isEditing && !getActivePoly()) {
          setRoiStatus('Click vao ROI can sua.', 'warn');
          return;
        }

        let active = getActivePoly();
        if (!active || active.closed) {
          if (isEditing) return;
          beginDrawRoi();
          active = ensureOpenPolygon();
          roiCodeInput.value = '';
          roiNameInput.value = active.name || '';
        }

        const displayVerts = polyDisplayPoints(active);
        if (!isEditing && displayVerts.length >= 3 && dist(displayPoint, displayVerts[0]) <= CLOSE_RADIUS) {
          applyRoiMetaFromInputs();
          await closeActivePolygon();
          return;
        }
        if (isEditing && displayVerts.length >= 3 && dist(displayPoint, displayVerts[0]) <= CLOSE_RADIUS) {
          applyRoiMetaFromInputs();
          await closeActivePolygon();
          return;
        }

        active.framePoints.push(toNormCoords(displayPoint));
        const label = formatPolyLabel(active, activePolyIndex);
        setRoiStatus((isEditing ? 'Dang sua ' : 'Dang ve ') + label + ': ' + active.framePoints.length + ' diem.', 'warn');
        updateEditControls();
        drawAllPolygons();
      });

      function normalizeLoadedPoint(x, y) {
        if (Math.abs(x) > 1.5 || Math.abs(y) > 1.5) {
          return [x, y];
        }
        return [clamp01(x), clamp01(y)];
      }

      function pointsLookLikePixels(points) {
        return (points || []).some(([x, y]) => Math.abs(x) > 1.5 || Math.abs(y) > 1.5);
      }

      function normalizeLoadedItem(raw, index) {
        if (Array.isArray(raw)) {
          return {
            framePoints: raw.map(([x, y]) => normalizeLoadedPoint(x, y)),
            closed: true,
            code: '',
            name: 'ROI ' + (index + 1),
          };
        }
        const points = raw.points || [];
        const code = (raw.code || '').trim();
        let name = (raw.name || '').trim();
        if (!name) name = code || ('ROI ' + (index + 1));
        if (!code) name = 'ROI ' + (index + 1);
        return { framePoints: points.map(([x, y]) => normalizeLoadedPoint(x, y)), closed: points.length >= 3, code, name };
      }

      function applyLoadedItems(rawItems, options) {
        const opts = options || {};
        const preserveSelection = !!opts.preserveSelection;
        const selectedCode = preserveSelection && activePolyIndex >= 0
          ? polygons[activePolyIndex]?.code
          : '';
        const selectedName = preserveSelection && activePolyIndex >= 0
          ? polygons[activePolyIndex]?.name
          : '';
        polygons = (rawItems || [])
          .map((item, index) => normalizeLoadedItem(item, index))
          .filter((poly) => poly.framePoints.length >= 3);
        if (preserveSelection) {
          let nextIndex = -1;
          if (selectedCode) {
            nextIndex = polygons.findIndex((poly) => poly.code === selectedCode);
          }
          if (nextIndex < 0 && selectedName) {
            nextIndex = polygons.findIndex((poly) => poly.name === selectedName);
          }
          if (nextIndex < 0 && activePolyIndex >= 0 && activePolyIndex < polygons.length) {
            nextIndex = activePolyIndex;
          }
          activePolyIndex = nextIndex;
          if (nextIndex >= 0) {
            updateRoiSelected(polygons[nextIndex], nextIndex);
            roiCodeInput.value = polygons[nextIndex].code || '';
            roiNameInput.value = polygons[nextIndex].name || '';
          } else {
            updateRoiSelected(null, -1);
          }
        } else {
          activePolyIndex = -1;
          isEditing = false;
          editRoiBtn.classList.remove('active');
          editSnapshot = null;
          drawSnapshot = null;
          hoverPoint = null;
          hoverVertex = null;
          updateEditControls();
          updateRoiSelected(null, -1);
          roiCodeInput.value = '';
          roiNameInput.value = '';
        }
        updateEditControls();
        drawAllPolygons();
      }

      async function loadRoi(options) {
        const opts = options || {};
        if (!opts.force && (isEditing || hasOpenPolygon())) return;
        const res = await fetch('/roi');
        const data = await res.json();
        if (data.frame_width) frameWidth = Number(data.frame_width);
        if (data.frame_height) frameHeight = Number(data.frame_height);
        if (!opts.force && activePolyIndex >= 0) {
          scheduleDraw();
          return;
        }
        const loaded = data.items
          || (data.polygons || []).map((poly, index) => (
            Array.isArray(poly) && poly.length > 0 && Array.isArray(poly[0])
              ? { points: poly, name: 'ROI ' + (index + 1) }
              : poly
          ))
          || (data.points ? [{ points: data.points, name: 'ROI 1' }] : []);
        const needsMigration = !data.normalized
          || loaded.some((item) => pointsLookLikePixels(item.points || item));
        const loadedKey = polygonsStateKey(loaded);
        if (!opts.force && !needsMigration && loadedKey === currentPolygonsKey()) {
          scheduleDraw();
          return;
        }
        applyLoadedItems(loaded, { preserveSelection: activePolyIndex >= 0 });
        if (needsMigration && !isEditing && !hasOpenPolygon()) {
          setTimeout(() => loadRoi({ silent: true, force: true }), 1000);
        }
        if (!opts.silent) {
          const count = closedPolygonCount();
          if (count > 0 && activePolyIndex < 0) {
            setRoiStatus('Da tai ' + count + ' ROI (toa do 0-1). Click ROI de chon.', 'ok');
          }
        }
      }

      editRoiBtn.addEventListener('click', async () => {
        if (isEditing) {
          await cancelRoi();
          return;
        }
        if (closedPolygonCount() === 0) {
          await loadRoi();
        }
        if (closedPolygonCount() === 0) {
          setRoiStatus('Chua co ROI de sua.', 'warn');
          return;
        }
        beginEditRoi();
      });

      cancelRoiBtn.addEventListener('click', () => {
        cancelRoi();
      });

      document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape' && (isEditing || hasOpenPolygon() || editSnapshot)) {
          e.preventDefault();
          cancelRoi();
        }
      });

      document.getElementById('addRoi').addEventListener('click', () => {
        if (hasOpenPolygon()) {
          setRoiStatus('Hoan thanh ROI dang ve truoc.', 'warn');
          return;
        }
        isEditing = false;
        editRoiBtn.classList.remove('active');
        beginDrawRoi();
        ensureOpenPolygon();
        selectPolygon(activePolyIndex);
        setRoiStatus('Bat dau ' + formatPolyLabel(getActivePoly(), activePolyIndex) + '. Click dat diem.', 'warn');
        drawAllPolygons();
      });

      document.getElementById('saveRoi').addEventListener('click', async () => {
        const active = getActivePoly();
        if (active && !active.closed && active.framePoints.length >= 3) {
          await closeActivePolygon();
          return;
        }
        try {
          applyRoiMetaFromInputs();
          await saveAllPolygons();
          editSnapshot = null;
          drawSnapshot = null;
          isEditing = false;
          editRoiBtn.classList.remove('active');
          updateEditControls();
          setRoiStatus('Da luu ' + closedPolygonCount() + ' ROI.', 'ok');
        } catch (e) {
          setRoiStatus('Loi luu ROI: ' + e, 'warn');
        }
      });

      document.getElementById('deleteRoi').addEventListener('click', async () => {
        if (activePolyIndex < 0 || activePolyIndex >= polygons.length) {
          setRoiStatus('Chon ROI can xoa (click vao diem hoac bam Sua ROI).', 'warn');
          return;
        }
        polygons.splice(activePolyIndex, 1);
        activePolyIndex = -1;
        isEditing = false;
        editRoiBtn.classList.remove('active');
        drawAllPolygons();
        try {
          await saveAllPolygons();
          setRoiStatus('Da xoa ROI. Con ' + closedPolygonCount() + ' ROI.', 'ok');
        } catch (e) {
          setRoiStatus('Loi luu sau khi xoa: ' + e, 'warn');
        }
      });

      document.getElementById('clearRoi').addEventListener('click', async () => {
        await fetch('/roi', { method: 'DELETE' });
        polygons = [];
        activePolyIndex = -1;
        isEditing = false;
        editRoiBtn.classList.remove('active');
        hoverPoint = null;
        hoverVertex = null;
        drawAllPolygons();
        setRoiStatus('Da xoa tat ca ROI.', '');
        updateRoiSelected(null, -1);
        roiCodeInput.value = '';
        roiNameInput.value = '';
      });

      roiCodeInput.addEventListener('input', () => {
        if (activePolyIndex < 0) return;
        applyRoiMetaFromInputs();
        drawAllPolygons();
      });

      roiNameInput.addEventListener('input', () => {
        if (activePolyIndex < 0) return;
        applyRoiMetaFromInputs();
        drawAllPolygons();
      });

      function getSelectedClosedPoly() {
        if (activePolyIndex >= 0) {
          const poly = polygons[activePolyIndex];
          if (poly && poly.framePoints.length >= 3) return poly;
        }
        const closed = polygons.filter((poly) => poly.closed && poly.framePoints.length >= 3);
        if (closed.length === 1) return closed[0];
        return null;
      }

      async function pullRoiObjects() {
        try {
          const res = await fetch('/detections');
          const data = await res.json();
          if (data.frame_width) frameWidth = Number(data.frame_width);
          if (data.frame_height) frameHeight = Number(data.frame_height);
          renderRoiObjectPanels(data.roi_objects || []);
          scheduleDraw();
        } catch (e) {
          roiObjectPanels.innerHTML = '<div class="muted">Khong doc duoc vat the trong ROI</div>';
        }
      }

      function renderRoiObjectPanels(items) {
        if (!items.length) {
          roiObjectPanels.innerHTML = '<div class="muted">Chua co ROI. Ve va luu ROI truoc.</div>';
          return;
        }
        roiObjectPanels.innerHTML = items.map((item) => {
          const labels = (item.objects || []).map((obj) => obj.label + ' (' + obj.confidence + ')').join(', ');
          const emptyClass = labels ? '' : ' empty';
          const text = labels || '(trong)';
          const title = item.roi_name && item.roi_name !== item.roi_code
            ? item.roi_code + ' — ' + item.roi_name
            : item.roi_code;
          return (
            '<div class="roi-object-card' + emptyClass + '">' +
            '<div class="roi-code">' + title + '</div>' +
            '<div class="roi-objects">' + text + '</div>' +
            '</div>'
          );
        }).join('');
      }

      async function loadRoiLibrary() {
        const res = await fetch('/api/roi/library');
        const data = await res.json();
        const items = data.items || [];
        const current = roiCodeSelect.value;
        roiCodeSelect.innerHTML = '<option value="">-- Chon ma da luu --</option>';
        for (const item of items) {
          const opt = document.createElement('option');
          opt.value = item.code;
          opt.textContent = item.code + (item.name && item.name !== item.code ? ' — ' + item.name : '');
          roiCodeSelect.appendChild(opt);
        }
        if (current) roiCodeSelect.value = current;
        return items;
      }

      document.getElementById('saveRoiCode').addEventListener('click', async () => {
        const code = roiCodeInput.value.trim();
        if (!code) {
          roiCodeResult.textContent = 'Nhap ma ROI truoc (vd: zone_trai).';
          roiCodeResult.className = 'result error';
          return;
        }
        const poly = getSelectedClosedPoly();
        if (!poly) {
          roiCodeResult.textContent = 'Chon ROI da dong (click vao diem) hoac chi de 1 ROI tren man hinh.';
          roiCodeResult.className = 'result error';
          return;
        }
        roiCodeResult.textContent = 'Dang luu ma ROI...';
        roiCodeResult.className = 'result';
        try {
          const res = await fetch('/api/roi/library', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
              code,
              name: roiNameInput.value.trim(),
              points: poly.framePoints,
            }),
          });
          const data = await res.json();
          if (!res.ok) throw new Error(data.detail || 'Luu ma ROI that bai');
          poly.code = data.code;
          poly.name = data.name || data.code;
          selectPolygon(activePolyIndex);
          await saveAllPolygons();
          roiCodeResult.textContent = 'Da luu ma ROI: ' + data.code;
          roiCodeResult.className = 'result';
          await loadRoiLibrary();
          roiCodeSelect.value = data.code;
        } catch (e) {
          roiCodeResult.textContent = String(e);
          roiCodeResult.className = 'result error';
        }
      });

      document.getElementById('loadRoiCode').addEventListener('click', async () => {
        const code = roiCodeSelect.value || roiCodeInput.value.trim();
        if (!code) {
          roiCodeResult.textContent = 'Chon hoac nhap ma ROI can tai.';
          roiCodeResult.className = 'result error';
          return;
        }
        try {
          const res = await fetch('/api/roi/library/' + encodeURIComponent(code));
          const data = await res.json();
          if (!res.ok) throw new Error(data.detail || 'Khong tim thay ma ROI');
          polygons.push({
            framePoints: data.points,
            closed: true,
            code: data.code || '',
            name: data.name || data.code || ('ROI ' + (polygons.length + 1)),
          });
          selectPolygon(polygons.length - 1);
          await saveAllPolygons();
          roiCodeResult.textContent = 'Da tai ma ROI: ' + data.code;
          roiCodeResult.className = 'result';
        } catch (e) {
          roiCodeResult.textContent = String(e);
          roiCodeResult.className = 'result error';
        }
      });

      document.getElementById('deleteRoiCode').addEventListener('click', async () => {
        const code = roiCodeSelect.value || roiCodeInput.value.trim();
        if (!code) {
          roiCodeResult.textContent = 'Chon hoac nhap ma ROI can xoa khoi thu vien.';
          roiCodeResult.className = 'result error';
          return;
        }
        if (!confirm('Xoa ma "' + code + '" khoi thu vien? (ROI tren man hinh van giu, chi go ma)')) {
          return;
        }
        roiCodeResult.textContent = 'Dang xoa ma ROI...';
        roiCodeResult.className = 'result';
        try {
          const res = await fetch('/api/roi/library/' + encodeURIComponent(code), { method: 'DELETE' });
          const data = await res.json().catch(() => ({}));
          if (!res.ok) throw new Error(data.detail || 'Khong xoa duoc ma ROI');
          let clearedOnCanvas = false;
          polygons.forEach((poly, index) => {
            if (poly.code === code || poly.code === data.code) {
              poly.code = '';
              if (!poly.name || poly.name === code || poly.name === data.code) {
                poly.name = 'ROI ' + (index + 1);
              }
              clearedOnCanvas = true;
            }
          });
          if (clearedOnCanvas) {
            await saveAllPolygons();
          }
          roiCodeInput.value = '';
          roiNameInput.value = '';
          roiCodeSelect.value = '';
          updateRoiSelected(activePolyIndex >= 0 ? polygons[activePolyIndex] : null, activePolyIndex);
          drawAllPolygons();
          await loadRoiLibrary();
          roiCodeResult.textContent = 'Da xoa ma "' + (data.code || code) + '" khoi thu vien.';
          roiCodeResult.className = 'result';
        } catch (e) {
          roiCodeResult.textContent = String(e);
          roiCodeResult.className = 'result error';
        }
      });

      document.getElementById('clearRoiCode').addEventListener('click', async () => {
        if (activePolyIndex < 0 || activePolyIndex >= polygons.length) {
          roiCodeResult.textContent = 'Click chon ROI tren anh truoc khi go ma.';
          roiCodeResult.className = 'result error';
          return;
        }
        const poly = polygons[activePolyIndex];
        if (!poly.code && !roiCodeInput.value.trim()) {
          roiCodeResult.textContent = 'ROI nay chua co ma de go.';
          roiCodeResult.className = 'result error';
          return;
        }
        const oldCode = poly.code || roiCodeInput.value.trim();
        poly.code = '';
        if (!poly.name || poly.name === oldCode) {
          poly.name = 'ROI ' + (activePolyIndex + 1);
        }
        roiCodeInput.value = '';
        roiNameInput.value = poly.name;
        roiCodeSelect.value = '';
        selectPolygon(activePolyIndex);
        try {
          await saveAllPolygons();
          roiCodeResult.textContent = 'Da go ma tren ROI (polygon van giu). Ma thu vien khong doi.';
          roiCodeResult.className = 'result';
        } catch (e) {
          roiCodeResult.textContent = 'Loi luu sau khi go ma: ' + e;
          roiCodeResult.className = 'result error';
        }
      });

      roiCodeSelect.addEventListener('change', async () => {
        const code = roiCodeSelect.value;
        if (!code) return;
        try {
          const res = await fetch('/api/roi/library/' + encodeURIComponent(code));
          const data = await res.json();
          if (!res.ok) return;
          const matchedIndex = polygons.findIndex((poly) => poly.code === data.code);
          if (matchedIndex >= 0) {
            selectPolygon(matchedIndex);
            return;
          }
          roiCodeInput.value = data.code;
          roiNameInput.value = data.name || '';
        } catch (e) {
          roiCodeResult.textContent = String(e);
        }
      });

      const commandInput = document.getElementById('commandText');
      const commandResult = document.getElementById('commandResult');
      const camStatus = document.getElementById('camStatus');
      const cam0Btn = document.getElementById('cam0');
      const cam1Btn = document.getElementById('cam1');
      let currentCameraIndex = 0;
      let currentPhysicalCameraIndex = '?';

      function updateCameraButtons() {
        cam0Btn.classList.toggle('active', currentCameraIndex === 0);
        cam1Btn.classList.toggle('active', currentCameraIndex === 1);
        camStatus.textContent = 'Dang dung camera ' + currentCameraIndex + ' (physical ' + currentPhysicalCameraIndex + ')';
      }

      async function loadCamera() {
        try {
          const res = await fetch('/api/camera');
          const data = await res.json();
          currentCameraIndex = Number(data.camera_index ?? 0);
          currentPhysicalCameraIndex = data.physical_camera_index ?? '?';
          updateCameraButtons();
        } catch (e) {
          camStatus.textContent = 'Khong doc duoc camera hien tai';
        }
      }

      async function switchCamera(index) {
        camStatus.textContent = 'Dang chuyen sang camera ' + index + '...';
        try {
          const res = await fetch('/api/camera', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ index }),
          });
          const data = await res.json();
          if (!res.ok || !data.ok) {
            throw new Error(data.detail || data.message_vi || 'Chuyen camera that bai');
          }
          currentCameraIndex = Number(data.camera_index ?? index);
          currentPhysicalCameraIndex = data.physical_camera_index ?? '?';
          updateCameraButtons();
          const streamImage = document.getElementById('streamImage');
          streamImage.src = '/stream.mjpg?ts=' + Date.now();
        } catch (e) {
          camStatus.textContent = 'Loi chuyen camera: ' + e;
        }
      }

      cam0Btn.addEventListener('click', () => switchCamera(0));
      cam1Btn.addEventListener('click', () => switchCamera(1));

      async function sendTextCommand() {
        const text = commandInput.value.trim();
        if (!text) {
          commandResult.textContent = 'Nhap noi dung lenh truoc.';
          commandResult.className = 'result error';
          return;
        }
        commandResult.textContent = 'Dang xu ly...';
        commandResult.className = 'result';
        try {
          const res = await fetch('/api/text-command', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ text }),
          });
          const data = await res.json();
          const hw = data.hardware || {};
          let msg = data.message_vi || 'Da gui lenh.';
          if (hw.skipped) {
            msg = hw.message_vi || 'Bo qua lenh lap.';
          } else if (hw.error_vi) {
            msg = hw.error_vi;
            commandResult.className = 'result error';
          } else if (hw.executed) {
            const angles = hw.applied_angles
              ? (' | CH_0=' + (hw.applied_angles.CH_0 ?? '?'))
              : '';
            const pose = hw.pose_name ? (' | pose: ' + hw.pose_name) : '';
            const roi = hw.roi_code ? (' | ROI: ' + hw.roi_code) : '';
            const det = hw.detected && hw.detected.label
              ? (' | detect: ' + hw.detected.label)
              : '';
            msg = (hw.message_vi || ('Da thuc thi: ' + (data.intent || 'ok'))) + det + pose + roi + angles;
            commandResult.className = 'result';
          } else if (!data.ok) {
            commandResult.className = 'result error';
          }
          commandResult.textContent = msg;
          await pullVoice();
        } catch (e) {
          commandResult.textContent = 'Loi gui lenh: ' + e;
          commandResult.className = 'result error';
        }
      }

      document.getElementById('sendCommand').addEventListener('click', sendTextCommand);
      commandInput.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') {
          e.preventDefault();
          sendTextCommand();
        }
      });

      async function pullVoice() {
        try {
          const res = await fetch('/api/voice/latest');
          const data = await res.json();
          document.getElementById('voiceText').value = data.voice_last_text || '';
        } catch (e) {
          document.getElementById('voiceText').value = '';
        }
      }
      setInterval(pullVoice, 500);
      setInterval(pullRoiObjects, 500);
      pullVoice();
      pullRoiObjects();
      loadRoi({ silent: true });
      loadRoiLibrary();
      loadCamera();
    </script>
  </body>
</html>
"""

    @app.get("/detections")
    def detections() -> Dict[str, Any]:
        roi_polygons = load_roi_polygons(settings.roi_polygon_file)
        state["roi_polygons"] = [[[x, y] for x, y in polygon] for polygon in roi_polygons]
        roi_objects = list(state.get("roi_objects") or [])
        if not roi_objects:
            roi_objects = _roi_object_summary(list(state.get("detections") or []))
        return {
            "updated_at": state["updated_at"],
            "confidence_min": state["confidence_min"],
            "frame_width": state.get("frame_width", 0),
            "frame_height": state.get("frame_height", 0),
            "detection_count": len(state.get("detections") or []),
            "roi_polygons": state["roi_polygons"],
            "detections": state["detections"],
            "roi_objects": roi_objects,
            "voice_last_text": state["voice_last_text"],
            "voice_last_result": state["voice_last_result"],
            "voice_updated_at": state["voice_updated_at"],
        }

    @app.post("/api/text-command")
    def text_command(req: TextCommandRequest) -> Dict[str, Any]:
        return _handle_text_command(req.text)

    @app.post("/api/poses/sync")
    def sync_poses() -> Dict[str, Any]:
        try:
            synced = direct_servo.sync_poses_from_api()
        except (DirectServoError, ValueError) as exc:
            raise HTTPException(status_code=500, detail=f"Khong dong bo pose duoc: {exc}") from exc
        return {
            "ok": True,
            "message_vi": "Da tai pose local va luu cache thanh cong.",
            **synced,
        }

    @app.get("/api/poses")
    def list_pose_names() -> Dict[str, Any]:
        try:
            pose_names = direct_servo.available_pose_names()
        except (DirectServoError, ValueError) as exc:
            raise HTTPException(status_code=500, detail=f"Khong lay duoc danh sach pose: {exc}") from exc
        return {
            "ok": True,
            "pose_names": pose_names,
            "message_vi": "Da lay danh sach pose tu file local.",
        }

    @app.post("/api/servo/move")
    def servo_move_single(req: Dict[str, Any]) -> Dict[str, Any]:
        """Debug: di chuyen 1 khop truc tiep. Body: {"joint": "CH_1", "angle": 90}"""
        joint = str(req.get("joint", "")).strip().upper()
        angle = req.get("angle")
        if not joint or angle is None:
            raise HTTPException(status_code=400, detail="Thieu 'joint' hoac 'angle'")
        try:
            applied = direct_servo._set_joint_angle(joint, float(angle))
            print(f"[servo_debug] SET {joint}={applied}")
            return {"ok": True, "joint": joint, "angle": applied}
        except DirectServoError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/servo/test-all")
    def servo_test_all() -> Dict[str, Any]:
        """Debug: xuat log tat ca channel dang duoc command tu start_pose."""
        try:
            poses = direct_servo.fetch_poses()
        except DirectServoError as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc
        start = poses.get("start_pose", {})
        bottle = poses.get("bottle_pose", {})
        results = {}
        for joint in ["CH_0", "CH_1", "CH_2", "CH_3", "CH_4", "CH_5"]:
            s_angle = start.get(joint)
            b_angle = bottle.get(joint)
            print(f"[servo_debug] {joint}: start={s_angle} bottle={b_angle} diff={round(float(b_angle or 0) - float(s_angle or 0), 1) if s_angle and b_angle else 'N/A'}")
            results[joint] = {"start": s_angle, "bottle": b_angle}
        return {"ok": True, "joints": results}

    @app.get("/api/voice/latest")
    def voice_latest() -> Dict[str, Any]:
        return {
            "voice_last_text": state["voice_last_text"],
            "voice_last_result": state["voice_last_result"],
            "voice_updated_at": state["voice_updated_at"],
        }

    @app.get("/api/camera")
    def get_camera() -> Dict[str, Any]:
        state["camera_index"] = detector.camera_index
        return {
            "camera_index": detector.camera_index,
            "physical_camera_index": detector.physical_camera_index,
            "camera_map": detector.camera_map,
        }

    @app.post("/api/camera")
    def set_camera(req: CameraSwitchRequest) -> Dict[str, Any]:
        if req.index < 0 or req.index >= len(detector.camera_map):
            raise HTTPException(
                status_code=400,
                detail=f"Chi ho tro camera index 0..{len(detector.camera_map) - 1}",
            )
        try:
            active_index = detector.switch_camera(req.index)
        except (RuntimeError, ValueError) as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc
        state["camera_index"] = active_index
        return {
            "ok": True,
            "camera_index": active_index,
            "physical_camera_index": detector.physical_camera_index,
            "camera_map": detector.camera_map,
            "message_vi": (
                f"Da chuyen sang camera {active_index} "
                f"(physical {detector.physical_camera_index})"
            ),
        }

    @app.get("/roi")
    def get_roi() -> Dict[str, Any]:
        entries = load_roi_entries(settings.roi_polygon_file)
        items = [roi_entry_to_dict(entry) for entry in entries]
        return {
            "items": items,
            "polygons": [item["points"] for item in items],
            "normalized": True,
            "frame_width": state.get("frame_width", 0),
            "frame_height": state.get("frame_height", 0),
        }

    @app.post("/roi")
    def set_roi(req: RoiPolygonRequest) -> Dict[str, Any]:
        entries: List[RoiPolygonEntry] = []
        if req.items is not None:
            for index, item in enumerate(req.items):
                polygon: Polygon = []
                for point in item.points:
                    if len(point) != 2:
                        raise HTTPException(status_code=400, detail="Each ROI point must have [x, y]")
                    polygon.append((float(point[0]), float(point[1])))
                if len(polygon) < 3:
                    continue
                polygon = _normalize_roi_polygon_points(polygon)
                code = item.code.strip()
                name = item.name.strip() or code or f"ROI {index + 1}"
                entries.append(RoiPolygonEntry(points=polygon, code=code, name=name))
        elif req.polygons is not None:
            for index, raw_polygon in enumerate(req.polygons):
                polygon = []
                for item in raw_polygon:
                    if len(item) != 2:
                        raise HTTPException(status_code=400, detail="Each ROI point must have [x, y]")
                    polygon.append((float(item[0]), float(item[1])))
                if len(polygon) >= 3:
                    polygon = _normalize_roi_polygon_points(polygon)
                    entries.append(RoiPolygonEntry(points=polygon, name=f"ROI {index + 1}"))
        elif req.points is not None:
            polygon = []
            for item in req.points:
                if len(item) != 2:
                    raise HTTPException(status_code=400, detail="Each ROI point must have [x, y]")
                polygon.append((float(item[0]), float(item[1])))
            if polygon and len(polygon) < 3:
                raise HTTPException(status_code=400, detail="ROI polygon needs at least 3 points")
            if len(polygon) >= 3:
                polygon = _normalize_roi_polygon_points(polygon)
                entries.append(RoiPolygonEntry(points=polygon, name="ROI 1"))

        save_roi_entries(settings.roi_polygon_file, entries)
        items = [roi_entry_to_dict(entry) for entry in entries]
        state["roi_polygons"] = [item["points"] for item in items]
        return {
            "items": items,
            "polygons": state["roi_polygons"],
            "normalized": True,
            "frame_width": state.get("frame_width", 0),
            "frame_height": state.get("frame_height", 0),
            "saved": True,
        }

    @app.delete("/roi")
    def clear_roi() -> Dict[str, Any]:
        save_roi_entries(settings.roi_polygon_file, [])
        state["roi_polygons"] = []
        return {"items": [], "polygons": []}

    @app.get("/api/roi/library")
    def list_roi_library() -> Dict[str, Any]:
        library = load_roi_library(settings.roi_library_file)
        items = [roi_record_to_dict(record) for record in library.values()]
        items.sort(key=lambda item: str(item.get("code", "")))
        return {"items": items, "count": len(items)}

    @app.get("/api/roi/library/{code}")
    def get_roi_library_item(code: str) -> Dict[str, Any]:
        library = load_roi_library(settings.roi_library_file)
        normalized = normalize_roi_code(code)
        record = library.get(normalized)
        if record is None:
            raise HTTPException(status_code=404, detail=f"ROI code not found: {normalized}")
        return roi_record_to_dict(record)

    @app.post("/api/roi/library")
    def save_roi_library_item(req: RoiLibrarySaveRequest) -> Dict[str, Any]:
        if req.points is None:
            raise HTTPException(status_code=400, detail="points are required")
        polygon: Polygon = []
        for item in req.points:
            if len(item) != 2:
                raise HTTPException(status_code=400, detail="Each ROI point must have [x, y]")
            polygon.append((float(item[0]), float(item[1])))
        try:
            record = upsert_roi_in_library(
                settings.roi_library_file,
                code=req.code,
                points=polygon,
                name=req.name,
                frame_width=float(state.get("frame_width") or 0),
                frame_height=float(state.get("frame_height") or 0),
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return roi_record_to_dict(record)

    @app.delete("/api/roi/library/{code}")
    def delete_roi_library_item(code: str) -> Dict[str, Any]:
        normalized = normalize_roi_code(code)
        if not delete_roi_from_library(settings.roi_library_file, normalized):
            raise HTTPException(status_code=404, detail=f"ROI code not found: {normalized}")
        return {"ok": True, "code": normalized}

    @app.get("/stream.mjpg")
    def stream() -> StreamingResponse:
        def frame_generator():
            while True:
                if shutdown_in_progress.is_set():
                    break
                frame, detections = detector.read_frame_and_detections()
                if frame is None:
                    continue
                frame_width = int(frame.shape[1])
                frame_height = int(frame.shape[0])
                state["frame_width"] = frame_width
                state["frame_height"] = frame_height
                _try_migrate_roi_files(frame_width, frame_height)
                state["updated_at"] = _iso_now()
                state["detections"] = _serialize_detections(detections)
                state["roi_objects"] = _roi_object_summary(state["detections"])
                _log_roi_objects_if_changed(state["roi_objects"])
                display_frame = frame.copy()
                _draw_frame_detections(display_frame, detections)
                ok, jpg = cv2.imencode(".jpg", display_frame)
                if not ok:
                    continue
                payload = jpg.tobytes()
                yield (
                    b"--frame\r\n"
                    b"Content-Type: image/jpeg\r\n\r\n" + payload + b"\r\n"
                )

        return StreamingResponse(
            frame_generator(),
            media_type="multipart/x-mixed-replace; boundary=frame",
        )

    if settings.voice_poll_enabled:
        worker = threading.Thread(target=_voice_poll_worker, daemon=True, name="voice-poll-worker")
        worker.start()

    return app


def run_liveview(detector: YoloDetector, settings: Settings, host: str, port: int, confidence_min: float = 0.25) -> None:
    app = create_liveview_app(detector=detector, settings=settings, confidence_min=confidence_min)
    print("Nhan Ctrl+C de dung: canh tay ve pre_stop_pose roi ngat PWM servo.")
    try:
        uvicorn.run(app, host=host, port=port, reload=False, log_level="info")
    finally:
        shutdown = getattr(app.state, "shutdown_servos", None)
        if callable(shutdown):
            shutdown()
