"""Factory for direct or mock servo backends."""

from __future__ import annotations

from src.config_loader import get_config
from src.hardware.direct_backend import DirectServoBackend
from src.hardware.mock_backend import MockServoBackend
from src.hardware.servo_runtime import ServoRuntime


def create_servo_backend():
    cfg = get_config()
    if cfg.hardware.use_mock:
        print("[hardware] Using mock servo backend (config)")
        return MockServoBackend()
    try:
        runtime = ServoRuntime()
        print(f"[hardware] PCA9685 ready ({runtime.controller.backend})")
        return DirectServoBackend(runtime=runtime)
    except Exception as exc:
        print(f"[hardware] PCA9685 unavailable ({exc}), using mock backend")
        return MockServoBackend()
