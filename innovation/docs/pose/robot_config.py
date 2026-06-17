"""Cấu hình kết nối Jetson và ánh xạ pose → khớp robot 6DOF."""

from __future__ import annotations

# Jetson arm backend — docs/api/ai-integration.md
JETSON_HOST = "192.168.1.192"
JETSON_PORT = 5173  # Vite web UI + proxy API → backend :8000 trên Jetson
ROBOT_BASE_URL = f"http://{JETSON_HOST}:{JETSON_PORT}"

CONTROL_RATE_HZ = 15.0
STEP_DELAY_MS = 0  # realtime: delay trên Jetson làm block HTTP ~200ms+
SMOOTH_ALPHA = 0.4
MIN_KPT_SCORE = 0.5

# Deadzone pose: trong cửa sổ này, dao động < ngưỡng → coi như đứng yên (không gửi robot).
POSE_DEADZONE_WINDOW_S = 0.5
POSE_DEADZONE_DEG = 5.0

# Tay phải người vận hành → robot (COCO-WholeBody) — dùng khi cần index cố định
RIGHT_SHOULDER_IDX = 6
RIGHT_ELBOW_IDX = 8
RIGHT_WRIST_IDX = 10

# CH_0..CH_5 — mapping theo yêu cầu vận hành
JOINT_CHANNELS = ["CH_0", "CH_1", "CH_2", "CH_3", "CH_4", "CH_5"]

JOINT_LABELS: dict[str, str] = {
    "CH_0": "Base",
    "CH_1": "Vai",
    "CH_2": "Khuỷu",
    "CH_3": "Cổ tay",
    "CH_4": "Xoay CT",
    "CH_5": "Kẹp",
}

JOINT_NAMES = {
    "base": "CH_0",           # xoay người / xoay đế cánh tay
    "shoulder": "CH_1",       # vai
    "elbow": "CH_2",          # khuỷu tay
    "wrist_pitch": "CH_3",    # cổ tay lên / xuống
    "wrist_roll": "CH_4",     # cổ tay xoay
    "gripper": "CH_5",        # nắm / kẹp
}

# Góc pose đầu vào → góc servo (output_min/max lấy từ API qua robot_limits.py)
POSE_TO_SERVO = {
    "CH_0": {
        "mode": "upper_arm_yaw",
        "input_min": -90.0,
        "input_max": 90.0,
    },
    "CH_1": {
        "mode": "angle",
        "source": "shoulder_angle",
        "input_min": 0.0,
        "input_max": 160.0,
        "invert": False,
    },
    "CH_2": {
        "mode": "angle",
        "source": "elbow_angle",
        "input_min": 30.0,
        "input_max": 170.0,
        "invert": False,
    },
    "CH_3": {
        "mode": "angle",
        "source": "wrist_angle",
        "input_min": 60.0,
        "input_max": 180.0,
        "invert": False,
    },
    "CH_4": {
        "mode": "hand_rotation",
        "input_min": -180.0,
        "input_max": 180.0,
    },
    "CH_5": {
        "mode": "gripper_binary",
    },
}

# Kẹp CH_5: chỉ hai trạng thái — nắm tay / mở bàn tay.
GRIPPER_ANGLE_CLOSED = 119.0   # nắm tay → kẹp
GRIPPER_ANGLE_OPEN = 80.0      # mở bàn tay → xòe
# Ngưỡng curl (khoảng cách ngón/cổ tay ÷ cẳng tay): nhỏ = nắm, lớn = mở.
GRIPPER_CURL_CLOSED = 0.52
GRIPPER_CURL_OPEN = 0.62

# Hướng và tỉ lệ delta từng khớp (sau khi đồng bộ zero).
# sign: +1 hoặc -1 — đổi nếu robot quay ngược chiều tay người.
# gain: nhân thêm tỉ lệ (1.0 = 1° pose ≈ span_gain ° servo).
JOINT_AXIS: dict[str, dict[str, float]] = {
    "CH_0": {"sign": 1.0, "gain": 1.0},
    "CH_1": {"sign": 1.0, "gain": 1.0},
    "CH_2": {"sign": 1.0, "gain": 1.0},
    "CH_3": {"sign": 1.0, "gain": 1.0},
    "CH_4": {"sign": 1.0, "gain": 1.0},
    "CH_5": {"sign": 1.0, "gain": 1.0},
}

# Tham chiếu tư thế home đã căn trước đó (chỉ để tham khảo, không bắt buộc khi điều khiển).
SYNC_ZERO_ROBOT: dict[str, float] = {
    "CH_0": 92.0,
    "CH_1": 4.0,
    "CH_2": 87.0,
    "CH_3": 140.0,
    "CH_4": 115.0,
    "CH_5": 119.0,
}

SYNC_ZERO_POSE: dict[str, float] = {
    "upper_arm_yaw": 0.0,
    "shoulder_angle": 90.0,
    "elbow_angle": 180.0,
    "wrist_angle": 135.0,
    "hand_rotation": 0.0,
    "thumb_angle": 90.0,
}

# False: đọc góc robot thực tế từ API khi bắt đầu điều khiển (không cần đưa về home).
USE_PRESET_ROBOT_ZERO = False

REQUEST_TIMEOUT_S = 2.0
