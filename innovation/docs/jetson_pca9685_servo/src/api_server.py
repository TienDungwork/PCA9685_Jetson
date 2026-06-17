from __future__ import annotations

import os
from pathlib import Path
from typing import Dict

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from src.servo_runtime import ServoRuntime
from src.storage import ProfileStore


class MoveJointRequest(BaseModel):
    angle: float = Field(..., description="Target angle in degrees")
    speed_dps: float | None = Field(None, gt=0, description="Optional speed in degrees/second")


class MoveManyRequest(BaseModel):
    targets: Dict[str, float] = Field(..., description="Map of joint_name -> angle")
    step_delay_ms: int = Field(0, ge=0, le=5000, description="Optional delay between joint commands")
    speed_dps: float | None = Field(None, gt=0, description="Optional speed in degrees/second")


class SavePoseRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    angles: Dict[str, float]
    metadata: Dict[str, str] = Field(default_factory=dict)


class SweepRequest(BaseModel):
    start_angle: float
    end_angle: float
    step: float = Field(5.0, gt=0)
    hold_ms: int = Field(200, ge=0, le=10000)
    save_as_calibration: bool = True
    notes: str = ""


class RenameJointRequest(BaseModel):
    new_name: str = Field(..., min_length=1, max_length=50, description="New name for the joint")


class EmergencyActionResponse(BaseModel):
    emergency_stopped: bool
    message: str


class SaveLayoutRequest(BaseModel):
    start_angle: float
    done_angle: float
    enabled: bool = True


class LayoutToggleRequest(BaseModel):
    enabled: bool


class ReleaseAllRequest(BaseModel):
    smooth: bool = True
    speed_dps: float | None = Field(None, gt=0)


class SettingsUpdateRequest(BaseModel):
    default_move_speed_dps: float | None = Field(None, gt=0)
    startup_speed_dps: float | None = Field(None, gt=0)
    startup_pose_name: str | None = None
    pre_release_pose_name: str | None = None
    startup_apply_on_boot: bool | None = None
    startup_max_delta_deg: float | None = Field(None, gt=0)
    joint_speed_dps: Dict[str, float] | None = None
    joint_speed_profile: Dict[str, list[Dict[str, float]]] | None = None


app = FastAPI(title="Jetson PCA9685 Servo API", version="1.0.0")
runtime = ServoRuntime()
store = ProfileStore()
# Only force start_pose to use pre_stop baseline in two situations:
# - right after backend startup
# - right after emergency stop
_start_pose_requires_pre_reference = True


def _snapshot_runtime_pose() -> dict:
    joints: Dict[str, dict] = {}
    for name in runtime.joints:
        live = runtime.last_angles.get(name)
        ref = runtime.last_commanded_angles.get(name)
        angle = live if live is not None else ref
        joints[name] = {
            "angle": float(angle) if angle is not None else None,
            "released": live is None,
            "source": "live" if live is not None else ("reference" if ref is not None else "unknown"),
        }
    return store.save_runtime_pose(joints)


def _seed_runtime_from_store(joint_names: list[str]) -> None:
    snapshot = store.get_runtime_pose()
    items = snapshot.get("joints", {})
    if not isinstance(items, dict):
        return
    for name in joint_names:
        if name not in runtime.joints:
            continue
        if runtime.last_angles.get(name) is not None:
            continue
        if runtime.last_commanded_angles.get(name) is not None:
            continue
        item = items.get(name)
        if not isinstance(item, dict):
            continue
        angle = item.get("angle")
        if angle is None:
            continue
        try:
            persisted = float(angle)
            runtime.last_commanded_angles[name] = persisted
            # Treat persisted final state as current operational baseline
            # for subsequent motion planning.
            runtime.last_angles[name] = persisted
        except (TypeError, ValueError):
            continue


def _resolve_speed(override_speed: float | None, settings: dict) -> float | None:
    if override_speed is not None:
        return override_speed
    val = settings.get("default_move_speed_dps")
    if isinstance(val, (int, float)) and val > 0:
        return float(val)
    return None


def _joint_speed_map(settings: dict) -> Dict[str, float]:
    raw = settings.get("joint_speed_dps")
    if not isinstance(raw, dict):
        return {}
    out: Dict[str, float] = {}
    for name, speed in raw.items():
        if isinstance(speed, (int, float)) and speed > 0:
            out[str(name)] = float(speed)
    return out


def _effective_speed_map(joint_names: list[str], settings: dict) -> Dict[str, float]:
    per_joint = _joint_speed_map(settings)
    default_val = settings.get("default_move_speed_dps")
    default_speed = float(default_val) if isinstance(default_val, (int, float)) and default_val > 0 else None
    out: Dict[str, float] = {}
    for name in joint_names:
        if name in per_joint:
            out[name] = per_joint[name]
        elif default_speed is not None:
            out[name] = default_speed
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


def _validate_joint_angle(name: str, angle: float) -> None:
    if name not in runtime.joints:
        raise HTTPException(status_code=400, detail=f"unknown joint: {name}")
    cfg = runtime.joints[name]
    if float(angle) < cfg.min_angle or float(angle) > cfg.max_angle:
        raise HTTPException(
            status_code=400,
            detail=f"angle for {name} must be within [{cfg.min_angle}, {cfg.max_angle}]",
        )


def _reference_pose_angles(data: dict) -> Dict[str, float]:
    settings = data.get("settings", {})
    poses = data.get("poses", {})
    pre_name = (settings.get("pre_release_pose_name") or "").strip()
    start_name = (settings.get("startup_pose_name") or "").strip()
    if pre_name and isinstance(poses.get(pre_name), dict):
        return dict(poses.get(pre_name, {}).get("angles", {}))
    if start_name and isinstance(poses.get(start_name), dict):
        return dict(poses.get(start_name, {}).get("angles", {}))
    return {}


def _seed_unknown_joint_references(data: dict, joint_names: list[str]) -> None:
    _seed_runtime_from_store(joint_names)
    ref_angles = _reference_pose_angles(data)
    for name in joint_names:
        if name not in runtime.joints:
            continue
        if runtime.last_angles.get(name) is not None:
            continue
        if runtime.last_commanded_angles.get(name) is not None:
            continue
        if name in ref_angles:
            try:
                runtime.last_commanded_angles[name] = float(ref_angles[name])
            except (TypeError, ValueError):
                pass


def _force_start_pose_reference_from_pre_pose(data: dict, pose_name: str, joint_names: list[str]) -> None:
    global _start_pose_requires_pre_reference
    if not _start_pose_requires_pre_reference:
        return
    settings = data.get("settings", {})
    poses = data.get("poses", {})
    startup_name = (settings.get("startup_pose_name") or "").strip()
    pre_name = (settings.get("pre_release_pose_name") or "").strip()
    if not startup_name or not pre_name:
        return
    if pose_name != startup_name:
        return
    pre_pose = poses.get(pre_name)
    if not isinstance(pre_pose, dict):
        return
    pre_angles = pre_pose.get("angles", {})
    if not isinstance(pre_angles, dict):
        return
    for name in joint_names:
        if name not in runtime.joints:
            continue
        if name not in pre_angles:
            continue
        try:
            val = float(pre_angles[name])
        except (TypeError, ValueError):
            continue
        runtime.last_commanded_angles[name] = val
        runtime.last_angles[name] = val
    _start_pose_requires_pre_reference = False


def _apply_startup_pose() -> None:
    global _start_pose_requires_pre_reference
    data = store.get_all()
    settings = data.get("settings", {})
    if not bool(settings.get("startup_apply_on_boot", False)):
        return
    startup_pose_name = (settings.get("startup_pose_name") or "").strip()
    if not startup_pose_name:
        return
    pose = data.get("poses", {}).get(startup_pose_name)
    if not pose:
        return
    pre_release_pose_name = (settings.get("pre_release_pose_name") or "").strip()
    if pre_release_pose_name:
        pre_pose = data.get("poses", {}).get(pre_release_pose_name) or {}
        pre_angles = dict(pre_pose.get("angles", {}))
        for name in runtime.joints:
            if name in pre_angles:
                runtime.last_angles[name] = float(pre_angles[name])
    max_delta = settings.get("startup_max_delta_deg")
    max_delta_deg = float(max_delta) if isinstance(max_delta, (int, float)) and max_delta > 0 else None
    startup_targets = dict(pose.get("angles", {}))
    if max_delta_deg is not None:
        for name, target in list(startup_targets.items()):
            current = runtime.last_angles.get(name)
            if current is None:
                continue
            low = float(current) - max_delta_deg
            high = float(current) + max_delta_deg
            startup_targets[name] = max(low, min(high, float(target)))
    speed = settings.get("startup_speed_dps")
    speed_dps = float(speed) if isinstance(speed, (int, float)) and speed > 0 else None
    speed_map = _joint_speed_map(settings)
    speed_profile_map = _joint_speed_profile_map(settings)
    runtime.set_many(
        startup_targets,
        step_delay_s=0.0,
        calibrations=data.get("calibrations", {}),
        speed_dps=speed_dps,
        ordered_by_channel=True,
        speed_map=speed_map,
        speed_profile_map=speed_profile_map,
    )
    _snapshot_runtime_pose()
    _start_pose_requires_pre_reference = False


_apply_startup_pose()

# Serve React build (web-dist/) if available, otherwise legacy web/
_WEB_DIST = Path("web-dist")
_WEB_LEGACY = Path("web")
_STATIC_DIR = _WEB_DIST if _WEB_DIST.is_dir() else _WEB_LEGACY

if (_STATIC_DIR / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=str(_STATIC_DIR / "assets")), name="assets")
app.mount("/static", StaticFiles(directory=str(_WEB_LEGACY)), name="static")


@app.get("/health")
def health():
    return {"ok": True, "backend": runtime.controller.backend}


@app.get("/")
def index():
    index_file = _STATIC_DIR / "index.html"
    return FileResponse(str(index_file))


@app.get("/joints")
def list_joints():
    data = store.get_all()
    return runtime.state(layouts=data.get("layouts", {}))


@app.get("/runtime-pose")
def runtime_pose():
    return store.get_runtime_pose()


@app.post("/joints/{joint_name}/move")
def move_joint(joint_name: str, req: MoveJointRequest):
    data = store.get_all()
    calibrations = data.get("calibrations", {})
    _seed_unknown_joint_references(data, [joint_name])
    settings = data.get("settings", {})
    speed_dps = req.speed_dps if req.speed_dps is not None else None
    speed_map = None if req.speed_dps is not None else _effective_speed_map([joint_name], settings)
    speed_profile_map = _joint_speed_profile_map(settings)
    try:
        applied = runtime.set_joint(
            joint_name,
            req.angle,
            calibrations=calibrations,
            speed_dps=speed_dps,
            speed_map=speed_map,
            speed_profile_map=speed_profile_map,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=423, detail=str(exc)) from exc
    _snapshot_runtime_pose()
    return {"joint": joint_name, "applied_angle": applied}


@app.post("/joints/move")
def move_many(req: MoveManyRequest):
    data = store.get_all()
    calibrations = data.get("calibrations", {})
    _seed_unknown_joint_references(data, list(req.targets.keys()))
    settings = data.get("settings", {})
    target_names = list(req.targets.keys())
    speed_dps = req.speed_dps if req.speed_dps is not None else None
    speed_map = None if req.speed_dps is not None else _effective_speed_map(target_names, settings)
    speed_profile_map = _joint_speed_profile_map(settings)
    try:
        applied = runtime.set_many(
            req.targets,
            step_delay_s=req.step_delay_ms / 1000.0,
            calibrations=calibrations,
            speed_dps=speed_dps,
            speed_map=speed_map,
            speed_profile_map=speed_profile_map,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=423, detail=str(exc)) from exc
    _snapshot_runtime_pose()
    return {"applied": applied}


@app.post("/joints/{joint_name}/release")
def release_joint(joint_name: str):
    try:
        runtime.release_joint(joint_name)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    _snapshot_runtime_pose()
    return {"joint": joint_name, "released": True}


@app.post("/joints/release-all")
def release_all(req: ReleaseAllRequest | None = None):
    request = req or ReleaseAllRequest()
    if request.smooth:
        data = store.get_all()
        settings = data.get("settings", {})
        speed_dps = request.speed_dps if request.speed_dps is not None else None
        speed_profile_map = _joint_speed_profile_map(settings)
        pre_release_pose_name = (settings.get("pre_release_pose_name") or "").strip()
        startup_pose_name = (settings.get("startup_pose_name") or "").strip()
        target_angles: dict = {}
        if pre_release_pose_name:
            pre_release_pose = data.get("poses", {}).get(pre_release_pose_name) or {}
            target_angles = dict(pre_release_pose.get("angles", {}))
        if not target_angles and startup_pose_name:
            startup_pose = data.get("poses", {}).get(startup_pose_name) or {}
            target_angles = dict(startup_pose.get("angles", {}))

        targets: dict[str, float] = {}
        for name, cfg in runtime.joints.items():
            if name in target_angles:
                targets[name] = float(target_angles[name])
            else:
                targets[name] = (cfg.min_angle + cfg.max_angle) / 2.0
        speed_map = None if request.speed_dps is not None else _effective_speed_map(list(targets.keys()), settings)
        try:
            runtime.set_many(
                targets,
                step_delay_s=0.0,
                calibrations=data.get("calibrations", {}),
                speed_dps=speed_dps,
                ordered_by_channel=True,
                speed_map=speed_map,
                speed_profile_map=speed_profile_map,
            )
        except RuntimeError:
            # If emergency stop lock is active, continue to release immediately.
            pass
        except ValueError:
            # If startup pose/layout constraints are invalid, continue to release immediately.
            pass
    runtime.release_all()
    _snapshot_runtime_pose()
    return {"released_all": True}


@app.put("/joints/{joint_name}/rename")
def rename_joint(joint_name: str, req: RenameJointRequest):
    try:
        runtime.rename_joint(joint_name, req.new_name.strip())
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"old_name": joint_name, "new_name": req.new_name.strip()}


@app.get("/profiles")
def get_profiles():
    return store.get_all()


@app.post("/poses")
def save_pose(req: SavePoseRequest):
    # Validate joint names before saving.
    unknown = [name for name in req.angles if name not in runtime.joints]
    if unknown:
        raise HTTPException(status_code=400, detail=f"unknown joints in pose: {unknown}")
    for name, angle in req.angles.items():
        _validate_joint_angle(name, angle)
    pose = store.save_pose(req.name, req.angles, req.metadata)
    return {"name": req.name, "pose": pose}


@app.post("/poses/{name}/apply")
def apply_pose(name: str, step_delay_ms: int = 0):
    data = store.get_all()
    pose = data["poses"].get(name)
    if not pose:
        raise HTTPException(status_code=404, detail=f"pose not found: {name}")
    try:
        settings = data.get("settings", {})
        target_names = list(pose["angles"].keys())
        _force_start_pose_reference_from_pre_pose(data, name, target_names)
        _seed_unknown_joint_references(data, target_names)
        applied = runtime.set_many(
            pose["angles"],
            step_delay_s=step_delay_ms / 1000.0,
            calibrations=data.get("calibrations", {}),
            speed_dps=None,
            speed_map=_effective_speed_map(target_names, settings),
            speed_profile_map=_joint_speed_profile_map(settings),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=423, detail=str(exc)) from exc
    _snapshot_runtime_pose()
    return {"name": name, "applied": applied}


@app.delete("/poses/{name}")
def delete_pose(name: str):
    ok = store.delete_pose(name)
    if not ok:
        raise HTTPException(status_code=404, detail=f"pose not found: {name}")
    return {"deleted": True, "name": name}


@app.post("/joints/{joint_name}/sweep")
def sweep_joint(joint_name: str, req: SweepRequest):
    calibrations = store.get_all().get("calibrations", {})
    try:
        result = runtime.sweep_joint(
            name=joint_name,
            start_angle=req.start_angle,
            end_angle=req.end_angle,
            step=req.step,
            hold_s=req.hold_ms / 1000.0,
            calibrations=calibrations,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=423, detail=str(exc)) from exc

    if req.save_as_calibration:
        min_angle = min(req.start_angle, req.end_angle)
        max_angle = max(req.start_angle, req.end_angle)
        calibration = store.save_calibration(
            joint_name=joint_name,
            min_angle=min_angle,
            max_angle=max_angle,
            notes=req.notes,
        )
        return {"sweep": result, "calibration_saved": True, "calibration": calibration}

    return {"sweep": result, "calibration_saved": False}


@app.post("/emergency/stop", response_model=EmergencyActionResponse)
def emergency_stop():
    global _start_pose_requires_pre_reference
    data = store.get_all()
    settings = data.get("settings", {})
    speed_dps = None
    speed_profile_map = _joint_speed_profile_map(settings)
    pre_release_pose_name = (settings.get("pre_release_pose_name") or "").strip()
    pre_targets: dict[str, float] = {}
    if pre_release_pose_name:
        pre_pose = data.get("poses", {}).get(pre_release_pose_name) or {}
        pre_targets = dict(pre_pose.get("angles", {}))
    speed_map = _effective_speed_map(list(pre_targets.keys()), settings)
    runtime.emergency_stop(
        pre_targets=pre_targets,
        speed_dps=speed_dps,
        ordered_by_channel=True,
        speed_map=speed_map,
        speed_profile_map=speed_profile_map,
        calibrations=data.get("calibrations", {}),
        ignore_layout_limits=True,
    )
    _snapshot_runtime_pose()
    _start_pose_requires_pre_reference = True
    return {
        "emergency_stopped": True,
        "message": "Emergency stop activated. Moved to pre-stop pose, then released all joints and locked movement.",
    }


@app.post("/emergency/reset", response_model=EmergencyActionResponse)
def emergency_reset():
    runtime.reset_emergency_stop()
    _snapshot_runtime_pose()
    return {
        "emergency_stopped": False,
        "message": "Emergency stop cleared. Movement commands are enabled.",
    }


@app.post("/layouts/{joint_name}")
def save_layout(joint_name: str, req: SaveLayoutRequest):
    if joint_name not in runtime.joints:
        raise HTTPException(status_code=404, detail=f"unknown joint: {joint_name}")
    cfg = runtime.joints[joint_name]
    low = min(req.start_angle, req.done_angle)
    high = max(req.start_angle, req.done_angle)
    if low < cfg.min_angle or high > cfg.max_angle:
        raise HTTPException(
            status_code=400,
            detail=f"layout range must stay within joint range [{cfg.min_angle}, {cfg.max_angle}]",
        )
    layout = store.save_layout(
        joint_name=joint_name,
        start_angle=req.start_angle,
        done_angle=req.done_angle,
        enabled=req.enabled,
    )
    return {"joint": joint_name, "layout": layout}


@app.post("/layouts/{joint_name}/enabled")
def set_layout_enabled(joint_name: str, req: LayoutToggleRequest):
    if joint_name not in runtime.joints:
        raise HTTPException(status_code=404, detail=f"unknown joint: {joint_name}")
    try:
        layout = store.set_layout_enabled(joint_name, req.enabled)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"joint": joint_name, "layout": layout}


@app.get("/settings")
def get_settings():
    return store.get_settings()


@app.post("/settings")
def update_settings(req: SettingsUpdateRequest):
    updates: dict = {}
    if req.default_move_speed_dps is not None:
        updates["default_move_speed_dps"] = req.default_move_speed_dps
    if req.startup_speed_dps is not None:
        updates["startup_speed_dps"] = req.startup_speed_dps
    if req.startup_pose_name is not None:
        updates["startup_pose_name"] = req.startup_pose_name.strip()
    if req.pre_release_pose_name is not None:
        updates["pre_release_pose_name"] = req.pre_release_pose_name.strip()
    if req.startup_apply_on_boot is not None:
        updates["startup_apply_on_boot"] = bool(req.startup_apply_on_boot)
    if req.startup_max_delta_deg is not None:
        updates["startup_max_delta_deg"] = req.startup_max_delta_deg
    if req.joint_speed_dps is not None:
        clean: Dict[str, float] = {}
        for name, speed in req.joint_speed_dps.items():
            if isinstance(speed, (int, float)) and speed > 0:
                clean[str(name)] = float(speed)
        updates["joint_speed_dps"] = clean
    if req.joint_speed_profile is not None:
        clean_profile: Dict[str, list[dict]] = {}
        for name, segments in req.joint_speed_profile.items():
            if name not in runtime.joints:
                raise HTTPException(status_code=400, detail=f"unknown joint in joint_speed_profile: {name}")
            cfg = runtime.joints[name]
            if not isinstance(segments, list):
                continue
            cleaned_segments: list[dict] = []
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
                low = min(frm, to)
                high = max(frm, to)
                if low < cfg.min_angle or high > cfg.max_angle:
                    raise HTTPException(
                        status_code=400,
                        detail=f"speed profile segment for {name} must be within [{cfg.min_angle}, {cfg.max_angle}]",
                    )
                cleaned_segments.append({"from": frm, "to": to, "speed_dps": spd})
            if cleaned_segments:
                clean_profile[str(name)] = cleaned_segments
        updates["joint_speed_profile"] = clean_profile
    settings = store.update_settings(updates)
    return settings
