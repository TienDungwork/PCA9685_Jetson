"""Tests for robot arm schematic geometry."""

from src.config_loader import effective_limits, get_config
from src.ui.robot_arm_geometry import compute_arm_geometry, load_arm_visual_config, servo_norm, servo_to_draw

_START_POSE = {
    "CH_0": 92.0,
    "CH_1": 49.0,
    "CH_2": 23.0,
    "CH_3": 40.0,
    "CH_4": 101.0,
    "CH_5": 127.0,
}

_PRE_STOP_POSE = {
    "CH_0": 125.0,
    "CH_1": 105.0,
    "CH_2": 23.0,
    "CH_3": 40.0,
    "CH_4": 101.0,
    "CH_5": 127.0,
}


def test_servo_norm_clamps_and_defaults():
    limits = {"CH_1": (49.0, 115.0)}
    assert servo_norm("CH_1", None, limits) == 0.5
    assert servo_norm("CH_1", 49.0, limits) == 0.0
    assert servo_norm("CH_1", 115.0, limits) == 1.0
    assert servo_norm("CH_1", 200.0, limits) == 1.0


def test_servo_to_draw_uses_layout_endpoints():
    cfg = get_config()
    visual = load_arm_visual_config()
    joint = cfg.joints["CH_1"]
    lo, hi = effective_limits(joint)
    vis = visual["joints"]["CH_1"]
    assert servo_to_draw("CH_1", lo, joints=cfg.joints, visual=visual) == vis["draw_at_start"]
    assert servo_to_draw("CH_1", hi, joints=cfg.joints, visual=visual) == vis["draw_at_done"]


def test_start_pose_matches_layout_start_angles():
    cfg = get_config()
    visual = load_arm_visual_config()
    for name in ("CH_0", "CH_1", "CH_2", "CH_3", "CH_4", "CH_5"):
        joint = cfg.joints[name]
        lo, _ = effective_limits(joint)
        if abs(_START_POSE[name] - lo) < 0.01:
            vis = visual["joints"][name]
            assert servo_to_draw(name, _START_POSE[name], joints=cfg.joints, visual=visual) == vis["draw_at_start"]


def test_tabletop_layout_has_pedestal():
    geom = compute_arm_geometry(_START_POSE, width=240.0, height=320.0)
    assert geom.shoulder[1] > geom.ground_y
    assert geom.base_center[1] == geom.ground_y


def test_pre_stop_pose_raises_hand_vs_start():
    start = compute_arm_geometry(_START_POSE)
    pre_stop = compute_arm_geometry(_PRE_STOP_POSE)
    assert pre_stop.hand[1] > start.hand[1]


def test_elbow_high_servo_folds_forearm():
    import math

    def interior_at_elbow(geom):
        v1 = (geom.shoulder[0] - geom.elbow[0], geom.shoulder[1] - geom.elbow[1])
        v2 = (geom.wrist[0] - geom.elbow[0], geom.wrist[1] - geom.elbow[1])
        a = math.hypot(*v1)
        b = math.hypot(*v2)
        cos_v = (v1[0] * v2[0] + v1[1] * v2[1]) / (a * b)
        return math.degrees(math.acos(max(-1.0, min(1.0, cos_v))))

    base = {"CH_0": 92.0, "CH_1": 70.0, "CH_3": 10.0, "CH_4": 95.0, "CH_5": 120.0}
    extended = compute_arm_geometry({**base, "CH_2": 0.0})
    flexed = compute_arm_geometry({**base, "CH_2": 80.0})
    assert interior_at_elbow(flexed) < interior_at_elbow(extended) - 20.0
