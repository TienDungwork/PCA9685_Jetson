# Execution Log — Start Pose / Pre Stop Pose UI buttons

**Category:** add_feature  
**Started:** 2026-06-15 08:55:11

## 03-implement

- **Goal:** Add Start Pose and Pre Stop Pose buttons; config from jetson_pca9685_servo presets.
- **Files:** `resources/config/robot_poses.yaml`, `src/config_loader.py`, `src/robot/controller.py`, `src/ui/main_window.py`, `src/app.py`, `src/hardware/servo_runtime.py`, `src/hardware/direct_backend.py`, `tests/test_robot_poses.py`, `docs/plan/...md`
- **Verify:** `pytest tests/ -q --ignore=tests/integration_hw_smoke.py` → 21 passed

## 03-implement (jetson alignment)

- **Goal:** Align Start Pose / Pre Stop Pose motion with `docs/jetson_pca9685_servo` — per-joint speed, speed profiles, seed from pre_stop before start_pose, step_delay_ms=0.
- **Files:** `resources/config/robot_poses.yaml`, `src/config_loader.py`, `src/robot/preset_motion.py`, `src/robot/controller.py`, `src/hardware/servo_runtime.py`, `src/hardware/direct_backend.py`, `src/hardware/mock_backend.py`, `tests/test_robot_poses.py`
- **Verify:** `pytest tests/ -q --ignore=tests/integration_hw_smoke.py` → 22 passed
