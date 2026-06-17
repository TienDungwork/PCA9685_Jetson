"""Tests for pose → servo mapping."""

from src.mapping.calibration import SyncCalibration, pose_signals_to_robot_targets


def test_absolute_mapping_elbow_ch2():
    cal = SyncCalibration(pose_ref={}, robot_ref={})
    bent = pose_signals_to_robot_targets({"elbow_angle": 30.0}, cal, only_joints={"CH_2"})
    mid = pose_signals_to_robot_targets({"elbow_angle": 100.0}, cal, only_joints={"CH_2"})
    straight = pose_signals_to_robot_targets({"elbow_angle": 170.0}, cal, only_joints={"CH_2"})
    assert bent is not None and mid is not None and straight is not None
    assert bent["CH_2"] == 0.0
    assert straight["CH_2"] == 80.0
    assert 0.0 < mid["CH_2"] < 80.0


def test_absolute_mapping_shoulder_ch1():
    cal = SyncCalibration(pose_ref={}, robot_ref={})
    low = pose_signals_to_robot_targets({"shoulder_angle": 0.0}, cal, only_joints={"CH_1"})
    high = pose_signals_to_robot_targets({"shoulder_angle": 180.0}, cal, only_joints={"CH_1"})
    assert low is not None and high is not None
    assert low["CH_1"] == 49.0
    assert high["CH_1"] == 115.0


def test_wrist_raise_increases_ch3_servo():
    """Raising wrist lowers wrist_angle in pose — invert must drive CH_3 up."""
    cal = SyncCalibration(pose_ref={}, robot_ref={})
    folded = pose_signals_to_robot_targets({"wrist_angle": 160.0}, cal, only_joints={"CH_3"})
    raised = pose_signals_to_robot_targets({"wrist_angle": 60.0}, cal, only_joints={"CH_3"})
    assert folded is not None and raised is not None
    assert folded["CH_3"] < raised["CH_3"]


def test_gripper_full_stroke_uses_joint_limits():
    from src.mapping.calibration import gripper_servo_angle

    assert gripper_servo_angle(False) == 89.0
    assert gripper_servo_angle(True) == 149.0

    cal = SyncCalibration(pose_ref={}, robot_ref={})
    closed = pose_signals_to_robot_targets({"grip_closed": True}, cal, only_joints={"CH_5"})
    open_ = pose_signals_to_robot_targets({"grip_closed": False}, cal, only_joints={"CH_5"})
    assert closed["CH_5"] == 149.0
    assert open_["CH_5"] == 89.0
