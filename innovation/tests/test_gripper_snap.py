"""Tests for gripper snap (no smoothing) in RobotController."""

from src.hardware.mock_backend import MockServoBackend
from src.robot.controller import RobotController


def test_gripper_targets_are_not_smoothed():
    backend = MockServoBackend()
    robot = RobotController(backend)
    targets = {"CH_5": 119.0}
    robot._smooth["CH_5"] = 80.0
    out = robot._smooth_targets(targets)
    assert out["CH_5"] == 119.0
    robot.shutdown()
