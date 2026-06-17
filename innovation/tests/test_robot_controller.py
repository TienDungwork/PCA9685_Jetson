"""Tests for RobotController with mock backend."""

import time

import numpy as np

from src.hardware.mock_backend import MockServoBackend
from src.mapping.joint_mapper import extract_pose_signals
from src.robot.controller import RobotController


def _right_arm_fixture() -> tuple[dict, np.ndarray, np.ndarray]:
  kpts = np.zeros((133, 2), dtype=np.float32)
  scores = np.zeros(133, dtype=np.float32)
  kpts[6] = [320.0, 200.0]
  kpts[8] = [320.0, 280.0]
  kpts[10] = [340.0, 360.0]
  scores[6:11] = 0.95
  raw = {
    "right_shoulder_angle": 80.0,
    "right_elbow_angle": 90.0,
    "right_wrist_angle": 30.0,
    "right_thumb_angle": 15.0,
  }
  return raw, kpts, scores


def test_robot_controller_connect_with_mock():
  backend = MockServoBackend()
  robot = RobotController(backend)

  ok = robot.connect()

  assert ok is True
  assert robot.status.connected is True
  robot.shutdown()


def test_robot_controller_ignores_pose_when_disabled():
  backend = MockServoBackend()
  robot = RobotController(backend)
  robot.connect()
  raw, kpts, scores = _right_arm_fixture()

  robot.update_from_pose(raw, kpts, scores, frame_width=640, active_arm="right")

  assert robot.status.last_targets == {}
  robot.shutdown()


def test_robot_controller_emergency_stop_disables_control():
  backend = MockServoBackend()
  robot = RobotController(backend)
  robot.connect()
  robot.set_enabled(True)

  robot.emergency_stop()

  assert robot.status.emergency_stopped is True
  assert robot.status.enabled is False
  robot.shutdown()


def test_robot_controller_moves_enabled_joint():
  backend = MockServoBackend()
  robot = RobotController(backend)
  robot.connect()
  robot.set_enabled(True)
  robot.set_joint_enabled("CH_1", True)
  raw, kpts, scores = _right_arm_fixture()

  for _ in range(5):
    robot.update_from_pose(raw, kpts, scores, frame_width=640, active_arm="right")
    time.sleep(0.05)

  time.sleep(0.3)

  assert "CH_1" in robot.status.last_applied
  robot.set_enabled(False)
  robot.shutdown()


def test_live_mapping_signals_override_deadzone_freeze():
  from src.robot.controller import RobotController
  from src.hardware.mock_backend import MockServoBackend

  backend = MockServoBackend()
  robot = RobotController(backend)
  filtered = {"elbow_angle": 90.0, "shoulder_angle": 80.0}
  live = {"elbow_angle": 150.0, "shoulder_angle": 80.0}
  merged = robot._live_mapping_signals(live, filtered)
  assert merged["elbow_angle"] == 150.0
  robot.shutdown()


def test_robot_controller_follows_slow_elbow_extension():
  backend = MockServoBackend()
  robot = RobotController(backend)
  robot.connect()
  robot.set_enabled(True)
  robot.set_joint_enabled("CH_2", True)
  raw, kpts, scores = _right_arm_fixture()

  for _ in range(5):
    robot.update_from_pose(raw, kpts, scores, frame_width=640, active_arm="right")
    time.sleep(0.05)
  time.sleep(0.3)

  before = robot.status.last_applied.get("CH_2")

  extended = dict(raw)
  extended["right_elbow_angle"] = 150.0
  for _ in range(8):
    robot.update_from_pose(extended, kpts, scores, frame_width=640, active_arm="right")
    time.sleep(0.05)
  time.sleep(0.3)

  applied = robot.status.last_applied.get("CH_2")
  assert applied is not None
  if before is not None:
    assert applied > before
  assert applied > 50.0
  robot.set_enabled(False)
  robot.shutdown()
