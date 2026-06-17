"""Tests for teleop incremental servo moves and wrist roll signal."""

import math

import numpy as np

from src.hardware.servo_runtime import ServoRuntime
from src.mapping.joint_mapper import compute_forearm_hand_roll
from src.pose.visualizer import ARM_RIGHT


def test_teleop_applies_target_immediately():
    """Teleop must not rate-limit joint motion per speed_dps."""
    from src.hardware.mock_backend import MockServoBackend

    backend = MockServoBackend()
    backend._angles["CH_2"] = 10.0
    result = backend.move_joints({"CH_2": 70.0}, teleop=True, teleop_interval_s=0.04)
    assert result["applied"]["CH_2"] == 70.0


def test_step_toward_respects_speed_per_tick():
    nxt = ServoRuntime._step_toward(90.0, 120.0, 10.0, 0.04)
    assert math.isclose(nxt, 90.4, abs_tol=1e-6)
    done = ServoRuntime._step_toward(119.9, 120.0, 10.0, 0.04)
    assert done == 120.0


def test_forearm_hand_roll_changes_with_wrist_pose():
    kpts = np.zeros((133, 2), dtype=np.float32)
    scores = np.zeros(133, dtype=np.float32)
    kpts[8] = [300.0, 250.0]
    kpts[10] = [300.0, 350.0]
    kpts[117] = [330.0, 380.0]
    scores[8] = scores[10] = scores[117] = 0.9
    roll_a = compute_forearm_hand_roll(kpts, scores, ARM_RIGHT, 0.35)

    kpts[117] = [270.0, 380.0]
    roll_b = compute_forearm_hand_roll(kpts, scores, ARM_RIGHT, 0.35)

    assert roll_a is not None
    assert roll_b is not None
    assert roll_a != roll_b
