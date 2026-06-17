"""RTMPose model loading and person detection helpers."""

from __future__ import annotations

import shutil
import urllib.request
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Tuple

import numpy as np
import torch
from mmengine.utils import get_installed_path

from src.config_loader import get_config

POSE_CONFIG_DIR = "configs/wholebody_2d_keypoint/rtmpose/cocktail14"
DET_CONFIG_DIR = "projects/rtmpose/rtmdet/person"


@dataclass(frozen=True)
class ModelSpec:
    config_name: str
    checkpoint_name: str
    config_rel: str
    checkpoint_url: str
    config_url: str | None = None


POSE_MODELS: dict[str, ModelSpec] = {
    "rtmw-l": ModelSpec(
        config_name="rtmw-l_8xb1024-270e_cocktail14-256x192.py",
        checkpoint_name="rtmw-l_256x192.pth",
        config_rel=f"{POSE_CONFIG_DIR}/rtmw-l_8xb1024-270e_cocktail14-256x192.py",
        checkpoint_url=(
            "https://download.openmmlab.com/mmpose/v1/projects/rtmw/"
            "rtmw-dw-x-l_simcc-cocktail14_270e-256x192-20231122.pth"
        ),
    ),
    "rtmw-m": ModelSpec(
        config_name="rtmw-m_8xb1024-270e_cocktail14-256x192.py",
        checkpoint_name="rtmw-m_256x192.pth",
        config_rel=f"{POSE_CONFIG_DIR}/rtmw-m_8xb1024-270e_cocktail14-256x192.py",
        checkpoint_url=(
            "https://download.openmmlab.com/mmpose/v1/projects/rtmw/"
            "rtmw-dw-l-m_simcc-cocktail14_270e-256x192-20231122.pth"
        ),
    ),
}

DET_MODELS: dict[str, ModelSpec] = {
    "rtmdet-m": ModelSpec(
        config_name="rtmdet_m_640-8xb32_coco-person.py",
        checkpoint_name="rtmdet_m_person.pth",
        config_rel=f"{DET_CONFIG_DIR}/rtmdet_m_640-8xb32_coco-person.py",
        checkpoint_url=(
            "https://download.openmmlab.com/mmpose/v1/projects/rtmposev1/"
            "rtmdet_m_8xb32-100e_coco-obj365-person-235e8209.pth"
        ),
    ),
    "rtmdet-nano": ModelSpec(
        config_name="rtmdet_nano_320-8xb32_coco-person.py",
        checkpoint_name="rtmdet_nano_person.pth",
        config_rel=f"{DET_CONFIG_DIR}/rtmdet_nano_320-8xb32_coco-person.py",
        checkpoint_url=(
            "https://download.openmmlab.com/mmpose/v1/projects/rtmpose/"
            "rtmdet_nano_8xb32-100e_coco-obj365-person-05d8511e.pth"
        ),
    ),
}


def get_device() -> torch.device:
    if not torch.cuda.is_available():
        return torch.device("cpu")
    try:
        torch.zeros(1, device="cuda").item()
        return torch.device("cuda:0")
    except Exception as exc:
        print(f"[inference] CUDA unavailable ({exc}), using CPU.")
        return torch.device("cpu")


def get_device_label(device: torch.device) -> str:
    if device.type == "cuda":
        return f"CUDA ({torch.cuda.get_device_name(device)})"
    return "CPU"


def _download_file(url: str, dest: Path, desc: str) -> None:
    if dest.exists() and dest.stat().st_size > 0:
        print(f"[inference] Exists {desc}: {dest.name}")
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    print(f"[inference] Downloading {desc}...")
    tmp_path = dest.with_suffix(dest.suffix + ".tmp")
    try:
        urllib.request.urlretrieve(url, tmp_path)
        tmp_path.replace(dest)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


def _resolve_mmpose_config(rel_path: str) -> Path | None:
    cfg = get_config()
    local_config = cfg.mmpose_root / rel_path
    if local_config.exists():
        return local_config
    try:
        mmpose_path = Path(get_installed_path("mmpose"))
        mim_config = mmpose_path / ".mim" / rel_path
        if mim_config.exists():
            return mim_config
    except Exception:
        pass
    return None


def _ensure_model_files(spec: ModelSpec, weights_dir: Path, mmpose_root: Path) -> Tuple[Path, Path]:
    checkpoint_path = weights_dir / spec.checkpoint_name
    _download_file(spec.checkpoint_url, checkpoint_path, spec.checkpoint_name)

    weights_config_copy = weights_dir / spec.config_name
    if not weights_config_copy.exists():
        mmpose_config = _resolve_mmpose_config(spec.config_rel)
        if mmpose_config is not None:
            shutil.copy2(mmpose_config, weights_config_copy)
        elif spec.config_url:
            _download_file(spec.config_url, weights_config_copy, spec.config_name)
        else:
            local = mmpose_root / spec.config_rel
            if local.exists():
                shutil.copy2(local, weights_config_copy)

    pose_config_path = _resolve_mmpose_config(spec.config_rel) or weights_config_copy
    return pose_config_path, checkpoint_path


def ensure_model_assets() -> Tuple[Path, Path, Path, Path]:
    cfg = get_config()
    weights_dir = cfg.weights_dir
    weights_dir.mkdir(parents=True, exist_ok=True)

    pose_spec = POSE_MODELS.get(cfg.pose_variant, POSE_MODELS["rtmw-m"])
    det_spec = DET_MODELS.get(cfg.det_variant, DET_MODELS["rtmdet-nano"])

    pose_config, pose_ckpt = _ensure_model_files(pose_spec, weights_dir, cfg.mmpose_root)
    det_config, det_ckpt = _ensure_model_files(det_spec, weights_dir, cfg.mmpose_root)
    return pose_config, pose_ckpt, det_config, det_ckpt


def _inferencer_device(inferencer) -> torch.device:
    if hasattr(inferencer, "model") and inferencer.model is not None:
        return next(inferencer.model.parameters()).device
    return torch.device("cpu")


_fp16_autocast_enabled: bool | None = None


def fp16_autocast_active(device: torch.device) -> bool:
    """Whether FP16 autocast is still enabled for this device."""
    global _fp16_autocast_enabled
    cfg = get_config()
    if device.type != "cuda" or not cfg.use_fp16:
        return False
    if _fp16_autocast_enabled is False:
        return False
    return True


def _disable_fp16_autocast(reason: str) -> None:
    global _fp16_autocast_enabled
    if _fp16_autocast_enabled is not False:
        _fp16_autocast_enabled = False
        print(f"[inference] FP16 autocast disabled — falling back to FP32. ({reason})")


def _is_dtype_mismatch_error(exc: BaseException) -> bool:
    msg = str(exc)
    return "Half" in msg and "Float" in msg


@contextmanager
def cuda_fp16_autocast(device: torch.device):
    """Mixed-precision autocast for detector only; RTMPose SimCC needs FP32."""
    if fp16_autocast_active(device):
        with torch.amp.autocast("cuda", dtype=torch.float16):
            yield
    else:
        yield


def run_gpu_inference(device: torch.device, fn, *, allow_fp16: bool = True):
    """Run a CUDA inference callable; auto-fallback to FP32 on dtype mismatch."""
    with torch.inference_mode():
        try:
            if allow_fp16 and fp16_autocast_active(device):
                with cuda_fp16_autocast(device):
                    return fn()
            return fn()
        except RuntimeError as exc:
            if allow_fp16 and _is_dtype_mismatch_error(exc):
                _disable_fp16_autocast(str(exc)[:120])
                return fn()
            raise


def create_inferencer(device: torch.device):
    cfg = get_config()
    if device.type == "cuda" and cfg.cudnn_benchmark:
        torch.backends.cudnn.benchmark = True

    _orig_torch_load = torch.load

    def _torch_load_trusted(*args, **kwargs):
        kwargs.setdefault("weights_only", False)
        return _orig_torch_load(*args, **kwargs)

    torch.load = _torch_load_trusted  # type: ignore[method-assign]

    from mmpose.apis.inferencers import Pose2DInferencer

    pose_config, pose_ckpt, det_config, det_ckpt = ensure_model_assets()
    print(
        f"[inference] Models: pose={cfg.pose_variant} det={cfg.det_variant} "
        f"det_interval={cfg.det_interval} fp16={cfg.use_fp16 and device.type == 'cuda'}"
    )
    inferencer = Pose2DInferencer(
        model=str(pose_config),
        weights=str(pose_ckpt),
        device=str(device),
        det_model=str(det_config),
        det_weights=str(det_ckpt),
        det_cat_ids=0,
        scope="mmpose",
    )
    if hasattr(inferencer, "model") and hasattr(inferencer.model, "test_cfg"):
        inferencer.model.test_cfg["flip_test"] = False
    inferencer.model.eval()
    return inferencer


def select_nearest_person_bbox(bboxes: np.ndarray) -> np.ndarray | None:
    if bboxes is None or len(bboxes) == 0:
        return None
    areas = (bboxes[:, 2] - bboxes[:, 0]) * (bboxes[:, 3] - bboxes[:, 1])
    return bboxes[int(np.argmax(areas))]


def detect_person_bboxes(inferencer, frame_bgr: np.ndarray, bbox_thr: float = 0.3, nms_thr: float = 0.3) -> np.ndarray:
    if getattr(inferencer, "detector", None) is None:
        return np.empty((0, 5), dtype=np.float32)
    from mmpose.evaluation.functional import nms

    device = _inferencer_device(inferencer)

    def _detect():
        try:
            return inferencer.detector(frame_bgr, return_datasamples=True)
        except ValueError:
            return inferencer.detector(frame_bgr, return_datasample=True)

    det_out = run_gpu_inference(device, _detect, allow_fp16=True)

    pred_instance = det_out["predictions"][0].pred_instances.cpu().numpy()
    if len(pred_instance.bboxes) == 0:
        return np.empty((0, 5), dtype=np.float32)

    bboxes = np.concatenate((pred_instance.bboxes, pred_instance.scores[:, None]), axis=1)
    label_mask = np.zeros(len(bboxes), dtype=bool)
    for cat_id in inferencer.det_cat_ids:
        label_mask |= pred_instance.labels == cat_id
    bboxes = bboxes[np.logical_and(label_mask, pred_instance.scores > bbox_thr)]
    if len(bboxes) == 0:
        return np.empty((0, 5), dtype=np.float32)
    keep = nms(bboxes, nms_thr)
    return bboxes[keep]
