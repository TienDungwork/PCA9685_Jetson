"""Giới hạn góc khớp lấy từ Jetson API — cập nhật khi kết nối."""

from __future__ import annotations

from typing import Dict, Tuple

from robot_client import RobotClient

# joint_name -> (output_min, output_max) — fallback nếu chưa sync API
# Snapshot từ GET /joints @ 192.168.1.192:5173 (layout enabled → dùng layout range)
JOINT_OUTPUT_LIMITS: Dict[str, Tuple[float, float]] = {
    "CH_0": (62.0, 132.0),
    "CH_1": (40.0, 130.0),   # layout disabled → hardware min/max
    "CH_2": (50.0, 148.0),
    "CH_3": (81.0, 112.0),
    "CH_4": (85.0, 115.0),
    "CH_5": (80.0, 119.0),
}


def effective_limits(joint_info: dict) -> Tuple[float, float]:
    """Giới hạn thực tế: layout bật → layout range, ngược lại min/max hardware."""
    layout = joint_info.get("layout")
    if layout and layout.get("enabled"):
        return float(layout["min_angle"]), float(layout["max_angle"])
    return float(joint_info["min_angle"]), float(joint_info["max_angle"])


def load_joint_limits_from_api(client: RobotClient) -> Dict[str, Tuple[float, float]]:
    """Đọc GET /joints và cập nhật JOINT_OUTPUT_LIMITS."""
    data = client.get_joints()
    joints = data.get("joints", {})
    updated: Dict[str, Tuple[float, float]] = {}

    for name, info in joints.items():
        lo, hi = effective_limits(info)
        JOINT_OUTPUT_LIMITS[name] = (lo, hi)
        updated[name] = (lo, hi)

    return updated


def get_output_limits(joint_name: str) -> Tuple[float, float]:
    return JOINT_OUTPUT_LIMITS.get(joint_name, (0.0, 180.0))
