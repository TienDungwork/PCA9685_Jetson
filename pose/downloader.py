"""Tải weight và config RTMW-L 256x192 từ nguồn chính thức OpenMMLab."""

from __future__ import annotations

import shutil
import urllib.request
from pathlib import Path
from typing import Tuple

# Đường dẫn gốc dự án
PROJECT_ROOT = Path(__file__).resolve().parent
WEIGHTS_DIR = PROJECT_ROOT / "weights"
MMPOSE_ROOT = PROJECT_ROOT / "mmpose"

# RTMW-L 256x192 — COCO-WholeBody 133 keypoints
CONFIG_NAME = "rtmw-l_8xb1024-270e_cocktail14-256x192.py"
CHECKPOINT_NAME = "rtmw-l_256x192.pth"

CONFIG_REL_PATH = (
    "configs/wholebody_2d_keypoint/rtmpose/cocktail14/" + CONFIG_NAME
)

CHECKPOINT_URL = (
    "https://download.openmmlab.com/mmpose/v1/projects/rtmw/"
    "rtmw-dw-x-l_simcc-cocktail14_270e-256x192-20231122.pth"
)
CONFIG_URL = (
    "https://raw.githubusercontent.com/open-mmlab/mmpose/main/"
    + CONFIG_REL_PATH
)

# RTMDet person detector (dùng cho top-down pose)
DET_CONFIG_NAME = "rtmdet_m_640-8xb32_coco-person.py"
DET_CHECKPOINT_NAME = "rtmdet_m_person.pth"
DET_CONFIG_URL = (
    "https://raw.githubusercontent.com/open-mmlab/mmpose/main/"
    "projects/rtmpose/rtmdet/person/rtmdet_m_640-8xb32_coco-person.py"
)
DET_CHECKPOINT_URL = (
    "https://download.openmmlab.com/mmpose/v1/projects/rtmposev1/"
    "rtmdet_m_8xb32-100e_coco-obj365-person-235e8209.pth"
)


def _download_file(url: str, dest: Path, desc: str) -> None:
    """Tải file nếu chưa tồn tại."""
    if dest.exists() and dest.stat().st_size > 0:
        print(f"[downloader] Already exists {desc}: {dest.name}")
        return

    dest.parent.mkdir(parents=True, exist_ok=True)
    print(f"[downloader] Downloading {desc}...")
    print(f"             URL: {url}")

    def _progress(block_num: int, block_size: int, total_size: int) -> None:
        if total_size <= 0:
            return
        downloaded = block_num * block_size
        percent = min(100.0, downloaded * 100.0 / total_size)
        print(f"\r             Progress: {percent:.1f}%", end="", flush=True)

    tmp_path = dest.with_suffix(dest.suffix + ".tmp")
    try:
        urllib.request.urlretrieve(url, tmp_path, reporthook=_progress)
        print()
        tmp_path.replace(dest)
        print(f"[downloader] Done: {dest}")
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


def _resolve_mmpose_config() -> Path | None:
    """Tìm config trong repo mmpose cục bộ hoặc package đã cài."""
    local_config = MMPOSE_ROOT / CONFIG_REL_PATH
    if local_config.exists():
        return local_config

    try:
        from mmengine.utils import get_installed_path

        mmpose_path = Path(get_installed_path("mmpose"))
        mim_config = mmpose_path / ".mim" / CONFIG_REL_PATH
        if mim_config.exists():
            return mim_config
    except Exception:
        pass
    return None


def ensure_model_assets() -> Tuple[Path, Path, Path, Path]:
    """Đảm bảo checkpoint, config pose và detector đã sẵn sàng trong weights/.

    Returns:
        (pose_config_path, pose_checkpoint_path, det_config_path, det_checkpoint_path)
    """
    WEIGHTS_DIR.mkdir(parents=True, exist_ok=True)

    checkpoint_path = WEIGHTS_DIR / CHECKPOINT_NAME
    _download_file(CHECKPOINT_URL, checkpoint_path, "RTMW-L checkpoint")

    # Lưu bản sao config vào weights/ để tham chiếu / tái sử dụng
    weights_config_copy = WEIGHTS_DIR / CONFIG_NAME
    if not weights_config_copy.exists():
        mmpose_config = _resolve_mmpose_config()
        if mmpose_config is not None:
            shutil.copy2(mmpose_config, weights_config_copy)
            print(f"[downloader] Copied pose config: {weights_config_copy.name}")
        else:
            _download_file(CONFIG_URL, weights_config_copy, "RTMW-L config")

    # Config thực tế phải resolve _base_ — ưu tiên repo/package mmpose
    pose_config_path = _resolve_mmpose_config()
    if pose_config_path is None:
        pose_config_path = weights_config_copy

    det_config_path = WEIGHTS_DIR / DET_CONFIG_NAME
    det_checkpoint_path = WEIGHTS_DIR / DET_CHECKPOINT_NAME
    if not det_config_path.exists():
        mmpose_det = MMPOSE_ROOT / "projects/rtmpose/rtmdet/person" / DET_CONFIG_NAME
        if mmpose_det.exists():
            shutil.copy2(mmpose_det, det_config_path)
        else:
            _download_file(DET_CONFIG_URL, det_config_path, "RTMDet config")

    _download_file(DET_CHECKPOINT_URL, det_checkpoint_path, "RTMDet checkpoint")

    return pose_config_path, checkpoint_path, det_config_path, det_checkpoint_path
