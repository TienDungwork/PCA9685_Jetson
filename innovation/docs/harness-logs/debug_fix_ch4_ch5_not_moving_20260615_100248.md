# Execution Log — CH_4 / CH_5 not moving

**Category:** debug_fix  
**Started:** 2026-06-15 10:02:48

## 04-bugfinder

- **Goal:** Find why wrist roll (CH_4) and gripper (CH_5) do not move during teleoperation.
- **Primary root cause:** CH_4 requires `hand_rotation` signal to calibrate; when finger keypoints are weak, signal stays None → joint never enters active set. CH_5 depends on `grip_closed` from finger curl with min 2 keypoints; when None, gripper commands are skipped. Gripper binary targets were also smoothed, preventing snap open/closed.
- **Files:** `src/mapping/joint_mapper.py`, `src/mapping/gripper.py`, `src/mapping/calibration.py`, `src/robot/controller.py`

## 05-fix

- **Changes:** hand_rotation fallback from wrist→thumb; gripper curl min 1 finger + thumb_angle fallback; CH_4 calibrate with pose ref 0° when signal missing; gripper_binary bypasses smoothing (snap open/closed); config `thumb_closed_max` / `thumb_open_min`.
- **Verify:** `pytest tests/ -q --ignore=tests/integration_hw_smoke.py` → 28 passed
