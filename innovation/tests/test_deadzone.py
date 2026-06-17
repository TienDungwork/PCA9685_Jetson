"""Tests for pose signal deadzone filter."""

from src.safety.deadzone import PoseSignalDeadzone


def test_deadzone_suppresses_small_jitter():
  # Stable signal within threshold should stay frozen after anchor.
  dz = PoseSignalDeadzone(window_s=1.0, threshold_deg=5.0)
  t0 = 100.0
  out1 = dz.filter({"shoulder_angle": 90.0}, t0)
  out2 = dz.filter({"shoulder_angle": 91.0}, t0 + 0.1)
  out3 = dz.filter({"shoulder_angle": 92.0}, t0 + 0.2)

  assert out1["shoulder_angle"] == 90.0
  assert out2["shoulder_angle"] == 90.0
  assert out3["shoulder_angle"] == 90.0


def test_deadzone_suppresses_pose_noise_over_window():
  # Jitter within ~10° over 2s should not trigger a write.
  dz = PoseSignalDeadzone(window_s=2.0, threshold_deg=15.0)
  t0 = 300.0
  dz.filter({"shoulder_angle": 90.0}, t0)
  samples = [92.0, 88.0, 95.0, 91.0, 93.0, 87.0, 94.0, 90.0]
  out = None
  for i, angle in enumerate(samples, start=1):
    out = dz.filter({"shoulder_angle": angle}, t0 + i * 0.25)
  assert out is not None
  assert out["shoulder_angle"] == 90.0


def test_deadzone_passes_large_movement():
  # Average deviation above threshold should update output.
  dz = PoseSignalDeadzone(window_s=1.0, threshold_deg=5.0)
  t0 = 200.0
  dz.filter({"shoulder_angle": 90.0}, t0)
  dz.filter({"shoulder_angle": 96.0}, t0 + 0.1)
  out = dz.filter({"shoulder_angle": 102.0}, t0 + 0.2)

  assert out["shoulder_angle"] == 102.0


def test_deadzone_passes_sudden_jump():
  # Single-step jump above threshold should pass immediately.
  dz = PoseSignalDeadzone(window_s=2.0, threshold_deg=15.0)
  t0 = 400.0
  dz.filter({"shoulder_angle": 90.0}, t0)
  out = dz.filter({"shoulder_angle": 110.0}, t0 + 0.1)

  assert out["shoulder_angle"] == 110.0


def test_deadzone_per_signal_threshold():
  dz = PoseSignalDeadzone(window_s=2.0, threshold_deg=15.0)
  dz._per_signal = {
      "wrist_angle": {"window_s": 1.0, "threshold_deg": 6.0},
  }
  t0 = 500.0
  dz.filter({"wrist_angle": 30.0}, t0)
  out = dz.filter({"wrist_angle": 37.0}, t0 + 0.1)
  assert out["wrist_angle"] == 37.0


def test_deadzone_elbow_per_signal():
  dz = PoseSignalDeadzone(window_s=2.0, threshold_deg=30.0)
  dz._per_signal = {
      "elbow_angle": {"window_s": 1.0, "threshold_deg": 6.0},
  }
  t0 = 600.0
  dz.filter({"elbow_angle": 90.0}, t0)
  out = dz.filter({"elbow_angle": 97.0}, t0 + 0.1)
  assert out["elbow_angle"] == 97.0


def test_deadzone_preserves_bool_signals():
  # Gripper bool must pass through unchanged.
  dz = PoseSignalDeadzone(window_s=0.5, threshold_deg=5.0)
  out = dz.filter({"grip_closed": True}, 0.0)

  assert out["grip_closed"] is True
