# Execution Log — resources/ folder layout refactor

**Category:** refactoring  
**Started:** 2026-06-15 07:26:14

## 03-implement

- **Goal:** Move `config/`, `data/`, `weights/` under `resources/` at repo root; update code and plan.
- **Changes:**
  - Moved directories to `resources/config`, `resources/data`, `resources/weights`
  - `src/config_loader.py`: `RESOURCES_DIR`, `CONFIG_DIR`, `DATA_DIR`, `WEIGHTS_DIR`; default `weights_dir` → `resources/weights`
  - `resources/config/pose_mapping.yaml`: `paths.weights_dir`
  - `.gitignore`: `resources/data/calibration.json`
  - `docs/plan/plan_new_project_robot_arm_camera_control_20260615.md`: directory tree + R9 paths
- **Verify:** `pytest tests/ -q --ignore=tests/integration_hw_smoke.py` → 20 passed; `get_config().weights_dir` resolves to `.../resources/weights`
