from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict, List

import yaml
from pydantic import BaseModel, Field


def service_root() -> Path:
    return Path(__file__).resolve().parent.parent


def resolve_config_path(path: str) -> str:
    candidate = Path(path)
    if candidate.is_absolute():
        return str(candidate)
    rooted = service_root() / candidate
    if rooted.exists():
        return str(rooted)
    return path


class ObjectRecipe(BaseModel):
    pose_name: str
    confidence_min: float = 0.6
    step_delay_ms: int = 20
    refine_targets: Dict[str, float] = Field(default_factory=dict)
    grasp_sequence: List[Dict[str, float]] = Field(default_factory=list)


class Settings(BaseModel):
    jetson_base_url: str = "http://127.0.0.1:8000"
    camera_index: int = 0
    camera_map: List[int] = Field(default_factory=lambda: [0, 1])
    yolo_model: str = "yolo11s.pt"
    detector_conf: float = 0.35
    detector_iou: float = 0.45
    detector_max_det: int = 50
    detector_dedupe_iou: float = 0.65
    request_timeout_s: float = 5.0
    frame_wait_timeout_s: float = 8.0
    object_map_file: str = "configs/object_map.yaml"
    roi_polygon_file: str = "configs/roi_polygon.yaml"
    roi_library_file: str = "configs/roi_library.yaml"
    roi_pose_map_file: str = "configs/roi_pose_map.yaml"
    voice_aliases_file: str = "configs/voice_aliases.yaml"
    direct_servo_i2c_address: int = 0x40
    direct_servo_blinka_force_board: str = "JETSON_ORIN_NANO"
    direct_servo_jetson_model_name: str = "JETSON_ORIN_NANO"
    direct_servo_pick_pose_name: str = "bottle_pose"
    direct_servo_release_pose_name: str = "thado"
    direct_servo_pre_stop_pose_name: str = "pre_stop_pose"
    direct_servo_pose_file: str = "configs/direct_poses.yaml"
    direct_servo_step_delay_ms: int = 20
    direct_servo_default_speed_dps: float = 40.0
    direct_servo_pick_arm_joint_order: List[str] = Field(
        default_factory=lambda: ["CH_3", "CH_2", "CH_1", "CH_4"]
    )
    direct_servo_pick_arm_motion_steps: List[List[str]] = Field(default_factory=list)
    direct_servo_joint_speed_dps: Dict[str, float] = Field(default_factory=dict)
    direct_servo_gripper_open_angle: float = 127.0
    direct_servo_gripper_close_angle: float = 153.0
    direct_servo_gripper_release_angle: float = 127.0
    voice_poll_enabled: bool = True
    voice_poll_url: str = "https://atin-aitech.com:60443/voice/api/voice/poll"
    voice_poll_consumer: str = "processor"
    voice_poll_wait_s: int = 20
    voice_poll_interval_s: float = 0.5


def load_settings() -> Settings:
    default_service_config = service_root() / "configs" / "service.yaml"
    service_config_path = Path(
        os.getenv("SERVICE_CONFIG_FILE", str(default_service_config))
    )
    if not service_config_path.is_absolute():
        rooted = service_root() / service_config_path
        if rooted.exists():
            service_config_path = rooted
    raw: Dict[str, Any] = {}
    if service_config_path.exists():
        loaded = yaml.safe_load(service_config_path.read_text(encoding="utf-8")) or {}
        if not isinstance(loaded, dict):
            raise ValueError(f"{service_config_path} must be a YAML mapping")
        raw = loaded

    detector = raw.get("detector", {})
    if detector is None:
        detector = {}
    if not isinstance(detector, dict):
        raise ValueError("service config key 'detector' must be a mapping")
    direct_servo = raw.get("direct_servo", {})
    if direct_servo is None:
        direct_servo = {}
    if not isinstance(direct_servo, dict):
        raise ValueError("service config key 'direct_servo' must be a mapping")
    voice_poll = raw.get("voice_poll", {})
    if voice_poll is None:
        voice_poll = {}
    if not isinstance(voice_poll, dict):
        raise ValueError("service config key 'voice_poll' must be a mapping")

    raw_pick_arm_joint_order = direct_servo.get("pick_arm_joint_order", ["CH_3", "CH_2", "CH_1", "CH_4"])
    if not isinstance(raw_pick_arm_joint_order, list):
        raise ValueError("direct_servo.pick_arm_joint_order must be a list")
    pick_arm_joint_order = [str(item).strip().upper() for item in raw_pick_arm_joint_order if str(item).strip()]

    raw_pick_arm_motion_steps = direct_servo.get("pick_arm_motion_steps", [])
    if raw_pick_arm_motion_steps is None:
        raw_pick_arm_motion_steps = []
    if not isinstance(raw_pick_arm_motion_steps, list):
        raise ValueError("direct_servo.pick_arm_motion_steps must be a list of lists")
    pick_arm_motion_steps: List[List[str]] = []
    for group in raw_pick_arm_motion_steps:
        if not isinstance(group, list):
            raise ValueError("direct_servo.pick_arm_motion_steps must contain only lists")
        normalized_group = [str(item).strip().upper() for item in group if str(item).strip()]
        if normalized_group:
            pick_arm_motion_steps.append(normalized_group)

    raw_joint_speed_dps = direct_servo.get("joint_speed_dps", {})
    if raw_joint_speed_dps is None:
        raw_joint_speed_dps = {}
    if not isinstance(raw_joint_speed_dps, dict):
        raise ValueError("direct_servo.joint_speed_dps must be a mapping")
    joint_speed_dps = {
        str(name).strip().upper(): float(speed)
        for name, speed in raw_joint_speed_dps.items()
        if str(name).strip()
    }

    raw_i2c_address = str(direct_servo.get("i2c_address", "0x40")).strip()
    if not raw_i2c_address:
        raw_i2c_address = "0x40"
    i2c_address = int(raw_i2c_address, 0)

    default_onnx = "models/yolo11s.onnx"
    yaml_model = str(raw.get("yolo_model", "")).strip()
    if yaml_model:
        default_model = yaml_model
    else:
        default_model = default_onnx if Path(default_onnx).exists() else "yolo11s.pt"
    if not Path(default_model).is_absolute():
        rooted_model = service_root() / default_model
        if rooted_model.exists():
            default_model = str(rooted_model)

    camera_map_raw = raw.get("camera_map")
    if os.getenv("CAMERA_MAP"):
        camera_map = [int(part.strip()) for part in os.getenv("CAMERA_MAP", "").split(",") if part.strip()]
    elif isinstance(camera_map_raw, list) and camera_map_raw:
        camera_map = [int(v) for v in camera_map_raw]
    else:
        default_camera_index = int(os.getenv("CAMERA_INDEX", str(raw.get("camera_index", 0))))
        camera_map = [default_camera_index, 1 if default_camera_index == 0 else 0]

    return Settings(
        jetson_base_url=os.getenv("JETSON_BASE_URL", str(raw.get("jetson_base_url", "http://127.0.0.1:8000"))),
        camera_index=int(os.getenv("CAMERA_INDEX", str(raw.get("camera_index", 0)))),
        camera_map=camera_map,
        yolo_model=os.getenv("YOLO_MODEL", default_model),
        detector_conf=float(os.getenv("DETECTOR_CONF", str(detector.get("conf", 0.35)))),
        detector_iou=float(os.getenv("DETECTOR_IOU", str(detector.get("iou", 0.45)))),
        detector_max_det=int(os.getenv("DETECTOR_MAX_DET", str(detector.get("max_det", 50)))),
        detector_dedupe_iou=float(os.getenv("DETECTOR_DEDUPE_IOU", str(detector.get("dedupe_iou", 0.65)))),
        request_timeout_s=float(os.getenv("JETSON_TIMEOUT", str(raw.get("request_timeout_s", 5.0)))),
        frame_wait_timeout_s=float(os.getenv("FRAME_WAIT_TIMEOUT", str(raw.get("frame_wait_timeout_s", 8.0)))),
        object_map_file=resolve_config_path(
            os.getenv("OBJECT_MAP_FILE", str(raw.get("object_map_file", "configs/object_map.yaml")))
        ),
        roi_polygon_file=resolve_config_path(
            os.getenv("ROI_POLYGON_FILE", str(raw.get("roi_polygon_file", "configs/roi_polygon.yaml")))
        ),
        roi_library_file=resolve_config_path(
            os.getenv("ROI_LIBRARY_FILE", str(raw.get("roi_library_file", "configs/roi_library.yaml")))
        ),
        roi_pose_map_file=resolve_config_path(
            os.getenv(
                "ROI_POSE_MAP_FILE",
                str(raw.get("roi_pose_map_file", "configs/roi_pose_map.yaml")),
            )
        ),
        voice_aliases_file=resolve_config_path(
            os.getenv(
                "VOICE_ALIASES_FILE",
                str(raw.get("voice_aliases_file", "configs/voice_aliases.yaml")),
            )
        ),
        direct_servo_i2c_address=int(os.getenv("DIRECT_SERVO_I2C_ADDRESS", str(i2c_address))),
        direct_servo_blinka_force_board=os.getenv(
            "DIRECT_SERVO_BLINKA_FORCE_BOARD",
            str(direct_servo.get("blinka_force_board", "JETSON_ORIN_NANO")),
        ),
        direct_servo_jetson_model_name=os.getenv(
            "JETSON_MODEL_NAME",
            str(direct_servo.get("jetson_model_name", "JETSON_ORIN_NANO")),
        ),
        direct_servo_pick_pose_name=os.getenv(
            "DIRECT_SERVO_PICK_POSE_NAME",
            str(direct_servo.get("pick_pose_name", "bottle_pose")),
        ),
        direct_servo_release_pose_name=os.getenv(
            "DIRECT_SERVO_RELEASE_POSE_NAME",
            str(direct_servo.get("release_pose_name", "thado")),
        ),
        direct_servo_pre_stop_pose_name=os.getenv(
            "DIRECT_SERVO_PRE_STOP_POSE_NAME",
            str(direct_servo.get("pre_stop_pose_name", "pre_stop_pose")),
        ),
        direct_servo_pose_file=resolve_config_path(
            os.getenv(
                "DIRECT_SERVO_POSE_FILE",
                str(direct_servo.get("pose_file", "configs/direct_poses.yaml")),
            )
        ),
        direct_servo_step_delay_ms=int(
            os.getenv("DIRECT_SERVO_STEP_DELAY_MS", str(direct_servo.get("step_delay_ms", 20)))
        ),
        direct_servo_default_speed_dps=float(
            os.getenv("DIRECT_SERVO_DEFAULT_SPEED_DPS", str(direct_servo.get("default_speed_dps", 40.0)))
        ),
        direct_servo_pick_arm_joint_order=pick_arm_joint_order,
        direct_servo_pick_arm_motion_steps=pick_arm_motion_steps,
        direct_servo_joint_speed_dps=joint_speed_dps,
        direct_servo_gripper_open_angle=float(
            os.getenv("DIRECT_SERVO_GRIPPER_OPEN_ANGLE", str(direct_servo.get("gripper_open_angle", 110.0)))
        ),
        direct_servo_gripper_close_angle=float(
            os.getenv("DIRECT_SERVO_GRIPPER_CLOSE_ANGLE", str(direct_servo.get("gripper_close_angle", 158.0)))
        ),
        direct_servo_gripper_release_angle=float(
            os.getenv("DIRECT_SERVO_GRIPPER_RELEASE_ANGLE", str(direct_servo.get("gripper_release_angle", 110.0)))
        ),
        voice_poll_enabled=str(os.getenv("VOICE_POLL_ENABLED", str(voice_poll.get("enabled", True)))).strip().lower()
        in {"1", "true", "yes", "on"},
        voice_poll_url=os.getenv(
            "VOICE_POLL_URL",
            str(voice_poll.get("url", "https://atin-aitech.com:60443/voice/api/voice/poll")),
        ),
        voice_poll_consumer=os.getenv("VOICE_POLL_CONSUMER", str(voice_poll.get("consumer", "processor"))),
        voice_poll_wait_s=int(os.getenv("VOICE_POLL_WAIT_S", str(voice_poll.get("wait_s", 20)))),
        voice_poll_interval_s=float(os.getenv("VOICE_POLL_INTERVAL_S", str(voice_poll.get("interval_s", 0.5)))),
    )


def load_object_recipes(path: str) -> Dict[str, ObjectRecipe]:
    config_path = Path(path)
    if not config_path.exists():
        raise FileNotFoundError(f"object map file not found: {path}")

    data = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    objects = data.get("objects", {})
    if not isinstance(objects, dict):
        raise ValueError("configs/object_map.yaml must contain top-level 'objects' mapping")

    recipes: Dict[str, ObjectRecipe] = {}
    for object_name, raw_recipe in objects.items():
        if not isinstance(raw_recipe, dict):
            raise ValueError(f"invalid recipe for object '{object_name}'")
        recipes[object_name] = ObjectRecipe.model_validate(raw_recipe)
    return recipes
