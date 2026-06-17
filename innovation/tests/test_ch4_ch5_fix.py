"""Tests for CH_4 / CH_5 mapping and gripper detection."""

import numpy as np

from src.mapping.calibration import SyncCalibration, pose_signals_to_robot_targets
from src.mapping.gripper import GripperDetector, compute_finger_curl_ratio
from src.mapping.joint_mapper import compute_hand_rotation, extract_pose_signals
from src.pose.visualizer import ARM_RIGHT


def _right_arm_with_thumb() -> tuple[np.ndarray, np.ndarray]:
    kpts = np.zeros((133, 2), dtype=np.float32)
    scores = np.zeros(133, dtype=np.float32)
    kpts[6] = [320.0, 200.0]
    kpts[8] = [320.0, 280.0]
    kpts[10] = [340.0, 360.0]
    kpts[113] = [360.0, 380.0]
    scores[6] = scores[8] = scores[10] = scores[113] = 0.95
    return kpts, scores


def test_hand_rotation_fallback_from_wrist_thumb():
    kpts, scores = _right_arm_with_thumb()
    rotation = compute_hand_rotation(kpts, scores, ARM_RIGHT, kpt_thr=0.5)
    assert rotation is not None


def test_wrist_angle_fallback_from_keypoints():
    kpts, scores = _right_arm_with_thumb()
    raw = {
        "right_shoulder_angle": 45.0,
        "right_elbow_angle": 90.0,
        "right_wrist_angle": None,
        "right_thumb_angle": 80.0,
    }
    result = extract_pose_signals(raw, kpts, scores, active_arm="right", kpt_thr=0.5)
    assert result is not None
    assert result["wrist_angle"] is not None


def test_extract_pose_signals_includes_grip_and_rotation():
    kpts, scores = _right_arm_with_thumb()
    raw = {
        "right_shoulder_angle": 45.0,
        "right_elbow_angle": 90.0,
        "right_wrist_angle": 30.0,
        "right_thumb_angle": 80.0,
    }
    result = extract_pose_signals(raw, kpts, scores, active_arm="right", kpt_thr=0.5)
    assert result is not None
    assert result["hand_rotation"] is not None
    assert result["grip_closed"] is not None


def test_absolute_mapping_ch4_hand_rotation():
    cal = SyncCalibration(pose_ref={}, robot_ref={})
    targets = pose_signals_to_robot_targets({"hand_rotation": -45.0}, cal, only_joints={"CH_4"})
    assert targets is not None
    assert targets["CH_4"] == 81.0


def test_gripper_thumb_angle_fallback():
    detector = GripperDetector()
    closed = detector.detect(
        np.zeros((133, 2)),
        np.zeros(133),
        ARM_RIGHT,
        0.5,
        thumb_angle=70.0,
    )
    open_ = detector.detect(
        np.zeros((133, 2)),
        np.zeros(133),
        ARM_RIGHT,
        0.5,
        thumb_angle=140.0,
    )
    assert closed is True
    assert open_ is False


def test_finger_curl_accepts_single_finger():
    kpts, scores = _right_arm_with_thumb()
    curl = compute_finger_curl_ratio(kpts, scores, ARM_RIGHT, kpt_thr=0.5)
    assert curl is not None
