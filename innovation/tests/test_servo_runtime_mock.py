"""Tests for mock servo backend."""

from src.hardware.mock_backend import MockServoBackend


def test_mock_move_and_clamp():
    backend = MockServoBackend()
    backend.connect()
    result = backend.move_joints({"CH_0": 200.0})
    assert result["applied"]["CH_0"] == 142.0


def test_emergency_stop_blocks_move():
    backend = MockServoBackend()
    backend.connect()
    backend.emergency_stop()
    try:
        backend.move_joints({"CH_0": 90.0})
        raised = False
    except Exception:
        raised = True
    assert raised
