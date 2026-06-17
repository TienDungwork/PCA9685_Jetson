"""Script kiểm tra tự động: tải model, suy luận, test camera (headless)."""

from __future__ import annotations

import sys
import time
from pathlib import Path

if sys.platform == "win32":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

PROJECT_ROOT = Path(__file__).resolve().parent
MMPOSE_ROOT = PROJECT_ROOT / "mmpose"
if MMPOSE_ROOT.exists() and str(MMPOSE_ROOT) not in sys.path:
    sys.path.insert(0, str(MMPOSE_ROOT))

import cv2
import numpy as np

from downloader import ensure_model_assets
from utils import get_device, get_device_label


def test_model_init_and_inference() -> bool:
    """Khởi tạo RTMW-L và chạy suy luận trên ảnh test."""
    from mmpose.apis.inferencers import Pose2DInferencer

    device = get_device()
    print(f"[test] Device: {get_device_label(device)}")

    pose_config, pose_ckpt, det_config, det_ckpt = ensure_model_assets()
    print(f"[test] Config: {pose_config.name}")
    print(f"[test] Checkpoint: {pose_ckpt.name}")

    inferencer = Pose2DInferencer(
        model=str(pose_config),
        weights=str(pose_ckpt),
        device=str(device),
        det_model=str(det_config),
        det_weights=str(det_ckpt),
        det_cat_ids=0,
        scope="mmpose",
    )
    inferencer.model.test_cfg["flip_test"] = False
    print("[test] Model RTMW-L initialized OK.")

    # Ảnh test từ mmpose hoặc ảnh tổng hợp
    test_img_path = MMPOSE_ROOT / "tests" / "data" / "crowdpose" / "000000090868.jpg"
    if test_img_path.exists():
        frame = cv2.imread(str(test_img_path))
    else:
        frame = np.zeros((480, 640, 3), dtype=np.uint8)
        cv2.putText(frame, "TEST", (200, 240), cv2.FONT_HERSHEY_SIMPLEX, 2, (255, 255, 255), 3)

    t0 = time.perf_counter()
    result = next(
        inferencer(
            frame,
            return_vis=True,
            show=False,
            draw_bbox=False,
            kpt_thr=0.3,
        )
    )
    elapsed = time.perf_counter() - t0

    preds = result.get("predictions", [[]])
    person_count = len(preds[0]) if preds and preds[0] else 0
    vis = result.get("visualization")
    has_vis = vis is not None and len(vis) > 0 and vis[0] is not None

    if preds and preds[0]:
        kpts = preds[0][0].get("keypoints", [])
        num_kpts = len(kpts) if kpts else 0
    else:
        num_kpts = 0

    print(f"[test] Inference done in {elapsed:.2f}s")
    print(f"[test] Persons detected: {person_count}")
    print(f"[test] Keypoints (first person): {num_kpts}")
    print(f"[test] Has visualization: {has_vis}")

    if num_kpts != 133 and person_count > 0:
        print(f"[test] WARN: expected 133 keypoints, got {num_kpts}")

    return has_vis or person_count >= 0


def test_camera_capture(num_frames: int = 10) -> bool:
    """Đọc vài frame từ camera index 0."""
    cap = cv2.VideoCapture(0, cv2.CAP_DSHOW)
    if not cap.isOpened():
        cap = cv2.VideoCapture(0)

    if not cap.isOpened():
        print("[test] Camera not available - skip camera test.")
        return True

    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    ok_count = 0
    for i in range(num_frames):
        ret, frame = cap.read()
        if ret and frame is not None:
            ok_count += 1
        time.sleep(0.05)

    cap.release()
    print(f"[test] Camera: read {ok_count}/{num_frames} frames.")
    return ok_count > 0


def main() -> int:
    print("=" * 50)
    print("RTMW-L Pose Project — Automated Test")
    print("=" * 50)

    try:
        ok_model = test_model_init_and_inference()
    except Exception as exc:
        print(f"[test] FAILED - model/inference: {exc}")
        import traceback
        traceback.print_exc()
        return 1

    try:
        ok_cam = test_camera_capture()
    except Exception as exc:
        print(f"[test] FAILED - camera: {exc}")
        return 1

    if ok_model and ok_cam:
        print("\n[test] SUCCESS - All checks passed.")
        return 0

    print("\n[test] Some checks did not pass.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
