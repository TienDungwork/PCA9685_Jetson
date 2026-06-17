# AI Integration Guide for Arm Control

This guide helps AI agents integrate with the robotic arm backend safely and predictably.

## 1) Files for integration

- Machine-readable API schema: `api/arm-control.openapi.json`
- Human-readable guide: `docs/ai-integration.md`

## 2) Start backend

```bash
cd /home/atin/ntiendung/innovation/jetson_pca9685_servo
source .venv/bin/activate
python main.py
```

Default base URL: `http://127.0.0.1:8000`

## 3) Recommended control loop for AI

1. Call `GET /health` once at startup.
2. Call `GET /joints` to discover valid joint names and limits (`min_angle`, `max_angle`).
3. Before each move, clamp desired angle inside joint limits.
4. Use `POST /joints/{joint_name}/move` for single-joint precision.
5. Use `POST /joints/move` for synchronized multi-joint poses.
6. Call `POST /joints/release-all` when stopping the session.

## 4) Core endpoints

- `GET /health` -> service status
- `GET /joints` -> joint map + current state
- `POST /joints/{joint_name}/move` -> move one joint
- `POST /joints/move` -> move multiple joints
- `POST /joints/{joint_name}/release` -> release one joint
- `PUT /joints/{joint_name}/rename` -> rename one joint
- `POST /joints/release-all` -> release all joints
- `GET /profiles` -> saved poses and calibrations
- `POST /poses` -> save pose
- `POST /poses/{name}/apply` -> apply saved pose
- `DELETE /poses/{name}` -> delete saved pose
- `POST /joints/{joint_name}/sweep` -> sweep range and optionally save calibration
- `POST /emergency/stop` -> emergency stop (release all + lock movement)
- `POST /emergency/reset` -> clear emergency lock
- `POST /layouts/{joint_name}` -> save start/done layout for a joint
- `POST /layouts/{joint_name}/enabled` -> enable/disable threshold enforcement
- `GET /settings` -> read movement/startup settings
- `POST /settings` -> update movement/startup settings

## 5) Request/response examples

### Health

```bash
curl -s http://127.0.0.1:8000/health
```

```json
{"ok":true,"backend":"servokit"}
```

### List joints

```bash
curl -s http://127.0.0.1:8000/joints
```

### Move one joint

```bash
curl -s -X POST http://127.0.0.1:8000/joints/CH_0/move \
  -H "Content-Type: application/json" \
  -d '{"angle":90,"speed_dps":45}'
```

```json
{"joint":"CH_0","applied_angle":90.0}
```

If emergency stop is active, movement endpoints return `423 Locked` with:

```json
{"detail":"emergency stop is active; reset required before movement"}
```

### Move multiple joints

```bash
curl -s -X POST http://127.0.0.1:8000/joints/move \
  -H "Content-Type: application/json" \
  -d '{"targets":{"CH_0":45,"CH_1":120},"step_delay_ms":50}'
```

### Save layout and enable threshold

```bash
curl -s -X POST http://127.0.0.1:8000/layouts/CH_0 \
  -H "Content-Type: application/json" \
  -d '{"start_angle":20,"done_angle":120,"enabled":false}'
```

```bash
curl -s -X POST http://127.0.0.1:8000/layouts/CH_0/enabled \
  -H "Content-Type: application/json" \
  -d '{"enabled":true}'
```

### Rename joint

```bash
curl -s -X PUT http://127.0.0.1:8000/joints/CH_0/rename \
  -H "Content-Type: application/json" \
  -d '{"new_name":"BASE"}'
```

### Save and apply pose

```bash
curl -s -X POST http://127.0.0.1:8000/poses \
  -H "Content-Type: application/json" \
  -d '{"name":"pick_pose","angles":{"CH_0":30,"CH_1":100},"metadata":{"source":"ai"}}'
```

```bash
curl -s -X POST "http://127.0.0.1:8000/poses/pick_pose/apply?step_delay_ms=20"
```

### Configure startup pose and default speed

```bash
curl -s -X POST http://127.0.0.1:8000/settings \
  -H "Content-Type: application/json" \
  -d '{"default_move_speed_dps":60,"startup_speed_dps":35,"startup_pose_name":"pick_pose"}'
```

Set per-servo speed (deg/s):

```bash
curl -s -X POST http://127.0.0.1:8000/settings \
  -H "Content-Type: application/json" \
  -d '{"joint_speed_dps":{"CH_0":12,"CH_1":8,"CH_2":10}}'
```

Set per-servo speed by angle segments (journey profile):

```bash
curl -s -X POST http://127.0.0.1:8000/settings \
  -H "Content-Type: application/json" \
  -d '{"joint_speed_profile":{"CH_1":[{"from":40,"to":70,"speed_dps":6},{"from":70,"to":120,"speed_dps":10}]}}'
```

## 6) Safety notes for AI control

- Always fetch `GET /joints` before planning trajectories.
- Check `emergency_stopped` from `GET /joints` before sending movement commands.
- If `layout.enabled` is true, keep angle commands inside `layout.min_angle..layout.max_angle`.
- Never assume joint names; use returned keys (for current config: `CH_0`..`CH_5`).
- Handle `404` errors as invalid joint/pose and re-plan.
- Handle `400` errors as validation/range issues and correct input.
- Handle `423` as emergency lock active; call `POST /emergency/reset` only when safe.
- Prefer gradual movement for payload-bearing arms (`step_delay_ms` > 0).
- On shutdown/error, call `POST /joints/release-all`.

## 7) Quick Python client snippet

```python
import requests

BASE = "http://127.0.0.1:8000"

health = requests.get(f"{BASE}/health", timeout=5).json()
state = requests.get(f"{BASE}/joints", timeout=5).json()

joints = state["joints"]
joint_name = "CH_0"
target = 90.0
min_a = joints[joint_name]["min_angle"]
max_a = joints[joint_name]["max_angle"]
target = max(min_a, min(max_a, target))

resp = requests.post(
    f"{BASE}/joints/{joint_name}/move",
    json={"angle": target},
    timeout=5,
)
resp.raise_for_status()
print(resp.json())
```
