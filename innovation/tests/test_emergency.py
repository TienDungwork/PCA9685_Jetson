"""Tests for emergency stop state machine."""

from src.safety.emergency import EmergencyState


def test_emergency_trigger_sets_active():
  state = EmergencyState()

  state.trigger("Hardware fault")

  assert state.active is True
  assert state.message == "Hardware fault"


def test_emergency_reset_clears_state():
  state = EmergencyState()
  state.trigger()

  state.reset()

  assert state.active is False
  assert state.message == ""


def test_emergency_trigger_is_idempotent():
  state = EmergencyState()
  state.trigger("first")
  state.trigger("second")

  assert state.active is True
  assert state.message == "second"
