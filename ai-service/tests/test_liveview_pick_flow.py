from src.liveview import _run_pick_with_start_pose_sync


class DummyServoController:
    def __init__(self) -> None:
        self.calls = []
        self.pick_arm_joint_order = ["CH_3", "CH_2", "CH_1", "CH_4"]
        self.pick_arm_motion_steps = [["CH_1", "CH_3"], ["CH_2"], ["CH_4", "CH_0"]]
        self.joint_speed_dps = {"CH_1": 25.0}

    def apply_pose_name(self, pose_name: str, step_delay_ms: int = 0):
        self.calls.append(("apply_pose_name", pose_name, step_delay_ms))
        return {"pose_name": pose_name}

    def set_gripper(self, close: bool):
        self.calls.append(("set_gripper", close))
        return {"CH_5": 90 if close else 30}

    def fetch_poses(self):
        return {
            "start_pose": {"CH_0": 90, "CH_1": 50, "CH_2": 20, "CH_3": 95, "CH_4": 100, "CH_5": 80},
            "bottle_pose": {"CH_0": 107, "CH_1": 120, "CH_2": 59, "CH_3": 20, "CH_4": 120, "CH_5": 112},
        }

    def apply_angles(self, angles, step_delay_ms=0, joint_order=None, motion_steps=None, speed_dps=None, speed_map=None):
        self.calls.append(("apply_angles", angles, step_delay_ms, joint_order, motion_steps, speed_map))
        return {"applied_count": len(angles)}


def test_pick_flow_waits_after_start_pose(monkeypatch) -> None:
    controller = DummyServoController()
    slept_for = {"seconds": None}

    def fake_sleep(seconds: float) -> None:
        slept_for["seconds"] = seconds

    monkeypatch.setattr("src.liveview.time.sleep", fake_sleep)

    result = _run_pick_with_start_pose_sync(
        direct_servo=controller,  # type: ignore[arg-type]
        pose_name="bottle_pose",
        step_delay_ms=25,
        start_pose_settle_s=0.8,
        arm_pose_settle_s=0.0,
    )

    assert slept_for["seconds"] == 0.8
    assert controller.calls == [
        ("apply_pose_name", "start_pose", 25),
        ("set_gripper", False),
        (
            "apply_angles",
            {"CH_0": 107, "CH_1": 120, "CH_2": 59, "CH_3": 20, "CH_4": 120},
            25,
            ["CH_3", "CH_2", "CH_1", "CH_4"],
            [["CH_1", "CH_3"], ["CH_2"], ["CH_4", "CH_0"]],
            {"CH_1": 25.0},
        ),
        ("set_gripper", True),
        (
            "apply_angles",
            {"CH_0": 90, "CH_1": 50, "CH_2": 20, "CH_3": 95, "CH_4": 100},
            25,
            ["CH_3", "CH_2", "CH_1", "CH_4"],
            [["CH_1", "CH_3"], ["CH_2"], ["CH_4", "CH_0"]],
            {"CH_1": 25.0},
        ),
    ]
    assert result["pose_name"] == "bottle_pose"
    assert result["flow"].startswith("start_pose_wait_open_gripper_apply_bottle_pose")
