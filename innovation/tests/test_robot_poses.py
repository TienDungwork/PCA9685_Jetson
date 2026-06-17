"""Preset robot pose configuration and motion helpers."""

from src.config_loader import load_configs
from src.robot.preset_motion import effective_speed_map


def test_robot_poses_config_loaded():
    cfg = load_configs()
    poses = cfg.robot_poses
    assert poses.start_pose_key == "start_pose"
    assert poses.pre_stop_pose_key == "pre_stop_pose"
    start = poses.get_pose("start_pose")
    pre_stop = poses.get_pose("pre_stop_pose")
    assert start is not None
    assert pre_stop is not None
    assert start.angles["CH_1"] == 49.0
    assert pre_stop.angles["CH_1"] == 105.0
    assert poses.default_move_speed_dps == 15.0
    assert poses.joint_speed_dps == {}
    assert poses.joint_speed_profile == {}


def test_effective_speed_map_uses_per_joint_then_default():
    cfg = load_configs()
    speed_map = effective_speed_map(["CH_0", "CH_99"], cfg.robot_poses)
    assert speed_map["CH_0"] == 15.0
    assert speed_map.get("CH_99") == 15.0
