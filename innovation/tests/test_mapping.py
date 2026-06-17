"""Tests for pose signal extraction."""

import numpy as np

from src.mapping.joint_mapper import extract_pose_signals


def _right_arm_keypoints() -> tuple[np.ndarray, np.ndarray]:
  kpts = np.zeros((133, 2), dtype=np.float32)
  scores = np.zeros(133, dtype=np.float32)
  kpts[6] = [320.0, 200.0]
  kpts[8] = [320.0, 280.0]
  kpts[10] = [340.0, 360.0]
  scores[6:11] = 0.95
  return kpts, scores


def test_extract_pose_signals_returns_none_without_active_arm():
  kpts, scores = _right_arm_keypoints()
  raw = {"right_shoulder_angle": 90.0}

  result = extract_pose_signals(raw, kpts, scores, active_arm=None)

  assert result is None


def test_extract_pose_signals_right_arm_happy_path():
  kpts, scores = _right_arm_keypoints()
  raw = {
    "right_shoulder_angle": 45.0,
    "right_elbow_angle": 90.0,
    "right_wrist_angle": 30.0,
    "right_thumb_angle": 15.0,
  }

  result = extract_pose_signals(raw, kpts, scores, active_arm="right", kpt_thr=0.5)

  assert result is not None
  assert result["shoulder_angle"] == 45.0
  assert result["elbow_angle"] == 90.0
  assert "upper_arm_yaw" in result
