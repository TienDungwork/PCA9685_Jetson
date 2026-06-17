# Execution Log — Teleop latency + CH_4/CH_5 responsiveness

**Category:** debug_fix  
**Started:** 2026-06-15 10:18:43

## 04-bugfinder

- **Goal:** Fix wrist/grip not detected and long delay before robot follows pose.
- **Root causes:** (1) `set_many` runs full blocking smooth trajectory per command; (2) deadzone gate runs before `filter()` so movement history never accumulates; (3) CH_4 mapping gain too low + 5° deadzone on pose; (4) gripper only sent on state edge cases.
- **Files:** `servo_runtime.py`, `controller.py`, `deadzone` flow, `joint_mapper.py`, `gripper.py`, `pose_mapping.yaml`

## 05-fix

- **Changes:** Teleop mode `set_many_teleop` (one speed-limited step per tick, non-blocking); preset poses still use full smooth path. Deadzone `filter()` runs before movement gate. CH_4 uses forearm-hand roll + higher gain + tighter input range. Gripper uses palm spread + lower hand kpt threshold + pending-angle catch-up. Config: rate 25Hz, smooth_alpha 0.08, deadzone 2°/0.2s, det_interval 3.
- **Verify:** `pytest tests/ -q --ignore=tests/integration_hw_smoke.py` → 30 passed
