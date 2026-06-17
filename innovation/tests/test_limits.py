"""Tests for joint limit clamping."""

from src.config_loader import load_configs
from src.safety.limits import clamp_angle, get_output_limits


def test_ch0_limits():
    lo, hi = get_output_limits("CH_0")
    assert lo == 92.0
    assert hi == 142.0
    assert clamp_angle("CH_0", 50.0) == 92.0
    assert clamp_angle("CH_0", 200.0) == 142.0


def test_all_joints_loaded():
    cfg = load_configs()
    assert len(cfg.joints) == 6
