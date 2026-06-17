"""Tests for schematic calibration anchor interpolation."""

from src.ui.arm_calibration_store import (
    clear_calibration_cache,
    servo_to_draw_calibrated,
    set_anchor,
)


def test_servo_to_draw_interpolates_between_anchors(tmp_path, monkeypatch):
    from src.ui import arm_calibration_store as store

    cal_path = tmp_path / "arm_visual_calibration.yaml"
    monkeypatch.setattr(store, "CALIBRATION_PATH", cal_path)
    clear_calibration_cache()

    set_anchor(
        "start_pose",
        {"CH_1": 49.0},
        {"CH_1": -80.0},
    )
    set_anchor(
        "pre_stop_pose",
        {"CH_1": 105.0},
        {"CH_1": 50.0},
    )
    clear_calibration_cache()

    low = servo_to_draw_calibrated("CH_1", 49.0)
    high = servo_to_draw_calibrated("CH_1", 105.0)
    mid = servo_to_draw_calibrated("CH_1", 77.0)

    assert abs(low - (-80.0)) < 0.01
    assert abs(high - 50.0) < 0.01
    assert low < mid < high
