#!/usr/bin/env python3
"""Integration smoke test: camera + pose + servo (no GUI)."""

from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "docs/pose/_____duymmpose"))

import cv2

from src.config_loader import get_config
from src.hardware.factory import create_servo_backend
from src.mapping.joint_mapper import extract_pose_signals
from src.pose.inference import create_inferencer, detect_person_bboxes, get_device, select_nearest_person_bbox
from src.pose.visualizer import draw_arms_hands_and_angles
from src.robot.controller import RobotController


def main() -> int:
    cfg = get_config()
    camera_index = cfg.camera_index
    print(f"[test] Camera index={camera_index}")

    cap = cv2.VideoCapture(camera_index)
    if not cap.isOpened():
        print("[test] FAIL: cannot open camera")
        return 1
    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

    frame = None
    for _ in range(20):
        ret, frame = cap.read()
        if ret:
            break
        time.sleep(0.05)
    cap.release()
    if frame is None:
        print("[test] FAIL: no frame")
        return 1
    print(f"[test] Camera OK {frame.shape[1]}x{frame.shape[0]}")

    device = get_device()
    print(f"[test] Loading RTMPose on {device}...")
    inferencer = create_inferencer(device)

    from mmpose.apis.inference import inference_topdown

    bboxes = detect_person_bboxes(inferencer, frame)
    nearest = select_nearest_person_bbox(bboxes)
    if nearest is None:
        print("[test] FAIL: no person detected")
        return 1
    print(f"[test] Person bbox score={nearest[4]:.2f}")

    pose_results = inference_topdown(inferencer.model, frame, bboxes=nearest[None, :4])
    if not pose_results:
        print("[test] FAIL: pose inference empty")
        return 1

    sample = pose_results[0]
    kpts = sample.pred_instances.keypoints[0]
    scores = sample.pred_instances.keypoint_scores[0]
    draw = draw_arms_hands_and_angles(frame, kpts, scores, kpt_thr=cfg.min_kpt_score)
    print(f"[test] Pose OK active_arm={draw.active_arm} keys={len(draw.angles)}")

    out_path = ROOT / "data" / "pose_test_frame.jpg"
    cv2.imwrite(str(out_path), draw.image)
    print(f"[test] Saved {out_path}")

    backend = create_servo_backend()
    robot = RobotController(backend)
    if not robot.connect():
        print("[test] FAIL: servo connect")
        return 1
    print("[test] Servo backend OK")

    robot.set_enabled(True)
    robot.set_joint_enabled("CH_1", True)
    robot.set_joint_enabled("CH_2", True)

    for _ in range(30):
        signals = extract_pose_signals(draw.angles, kpts, scores, draw.active_arm)
        if signals:
            robot.update_from_pose(draw.angles, kpts, scores, frame.shape[1], draw.active_arm)
        time.sleep(0.1)

    time.sleep(0.5)
    print(f"[test] Robot targets={robot.status.last_targets} applied={robot.status.last_applied}")

    robot.set_enabled(False)
    robot.release_all()
    robot.shutdown()
    print("[test] INTEGRATION PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
