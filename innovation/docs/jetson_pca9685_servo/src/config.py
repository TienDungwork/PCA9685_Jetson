from dataclasses import dataclass


@dataclass(frozen=True)
class JointConfig:
    name: str
    channel: int
    min_angle: float = 0.0
    max_angle: float = 180.0
    min_pulse: int = 500
    max_pulse: int = 2500
    actuation_range: int = 180


# Edit this map to match your robot joints.
JOINTS = {
    "CH_0": JointConfig(name="CH_0", channel=0),
    "CH_1": JointConfig(name="CH_1", channel=1),
    "CH_2": JointConfig(name="CH_2", channel=2),
    "CH_3": JointConfig(name="CH_3", channel=4),
    "CH_4": JointConfig(name="CH_4", channel=3),
    "CH_5": JointConfig(name="CH_5", channel=5),
}
