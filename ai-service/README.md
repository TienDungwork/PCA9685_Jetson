# AI Service for Jetson Pick Flow

This service detects objects with YOLO11s and drives servos directly via Adafruit ServoKit.

## Features

- Realtime object detection from USB camera.
- Terminal command loop (`pick <object>`, `list`, `quit`).
- Voice/text command parsing in Vietnamese.
- Detection-gated pick flow (detect target first, then move arm).

## Run

```bash
cd /home/atin/ntiendung/innovation/ai-service
./scripts/run_ai_service.sh
```

## Liveview (web app)

Stream camera + bounding boxes in browser:

```bash
./scripts/run_ai_service.sh --liveview --liveview-host 0.0.0.0 --liveview-port 8090
```

Open:

- `http://<jetson-ip>:8090/` (live page with stream + detection JSON)
- `http://<jetson-ip>:8090/stream.mjpg` (raw MJPEG stream)
- `http://<jetson-ip>:8090/detections` (latest detections JSON)
- `http://<jetson-ip>:8090/api/text-command` (POST text command in Vietnamese)

### Text command API (hard-code many cases)

Send natural Vietnamese command text such as:

- `Nhat gap cho toi chai nuoc`
- `Gap cup`
- `Kep bottle`
- `Tha vat`
- `Dung thao tac`
- `Liet ke vat the`

Example:

```bash
curl -X POST "http://127.0.0.1:8090/api/text-command" \
  -H "Content-Type: application/json" \
  -d '{"text":"Nhat gap cho toi chai nuoc"}'
```

Example response:

```json
{
  "ok": true,
  "input_text": "Nhat gap cho toi chai nuoc",
  "intent": "pick_object",
  "action": "pick",
  "object_name": "bottle",
  "matched_keywords": ["nhat", "chai nuoc"],
  "message_vi": "Da hieu yeu cau gap/nhat: 'bottle'. Hien dang hard-code parse lenh, ban co the noi them vi du: 'Nhat cho toi chai nuoc'.",
  "supported_objects": ["bottle", "cup"]
}
```

## Direct servo control (Adafruit ServoKit)

The service now includes direct hardware control through `adafruit_servokit`:

- Channel mapping comes from `doc.md`
- `CH_5` is used as gripper channel
- Temporary pick-preview flow: move to configured local pose then close gripper (`CH_5`)

Install dependency:

```bash
cd /home/atin/ntiendung/innovation/ai-service
./.venv/bin/pip install -r requirements.txt
```

Pose APIs:

- `GET /api/poses`: get available pose names from local pose file.
- `POST /api/poses/sync`: load poses from local file and save cache at `data/pose_cache.json`.

Direct-servo config location (where you edit pose/angles behavior):

- File: `configs/service.yaml`
- Section: `direct_servo`
  - `pick_pose_name`: pose name to apply when text-command intent is pick (currently default `grab_stop`)
  - `pose_file`: local file storing poses (default `configs/direct_poses.yaml`)
  - `default_speed_dps`: toc do mac dinh (do/giay) cho cac joint
  - `pick_arm_joint_order`: thu tu chay cac khop tay khi di den pose pick (vd `["CH_3","CH_2","CH_1","CH_4"]`)
  - `pick_arm_motion_steps`: nhom khop chay dong thoi theo tung buoc (vd `[["CH_1","CH_3"],["CH_2"],["CH_4","CH_0"]]`)
  - `joint_speed_dps`: map toc do rieng theo tung khop (vd `CH_1: 25`)
  - `gripper_open_angle`: open angle for `CH_5`
  - `gripper_close_angle`: close angle for `CH_5`
  - `step_delay_ms`: delay between joint moves while applying pose
  - `i2c_address`: PCA9685 I2C address

Text command behavior:

- `pick` intent (e.g. `nhat/gap/kep`) triggers temporary direct-servo flow:
  1) assume unknown joints start from `start_pose`
  2) open gripper (`CH_5`)
  3) apply configured `direct_servo.pick_pose_name`
  4) close gripper (`CH_5`)
  5) return arm joints to `start_pose`
- `release` intent (e.g. `tha/mo kep`) opens gripper (`CH_5`)

## Voice polling to auto-pick

Configure in `configs/service.yaml`:

```yaml
voice_poll:
  enabled: true
  url: "https://atin-aitech.com:60443/voice/api/voice/poll"
  consumer: "processor"
  wait_s: 20
  interval_s: 0.5
```

Behavior:

- Service polls voice text from URL (long-poll).
- Command aliases are hard-coded, for example:
  - `coc`, `cốc`, `cai coc`, `cái cốc`, `cac coc`, `các cốc` -> `cup`
- When command means pick:
  1) parse target object from voice text
  2) wait until detector sees the target label (dynamic from model output, not fixed single object)
  3) apply configured pose + close gripper
- Latest voice request/result is shown on liveview page and available at:
  - `GET /api/voice/latest`

## Terminal commands

- `list`: show configured objects from `configs/object_map.yaml`.
- `pick <object>`: wait for detection and execute hybrid pick flow.
- `watch`: stream current detections continuously in terminal (label + confidence).
- `quit`: stop service.

## Service config (YAML first)

Primary runtime config is in:

- `configs/service.yaml`

You can tune model and detector there (model path, confidence, IOU, dedupe, timeouts, files).

## Environment variables (optional overrides)

- `CAMERA_INDEX` (default `0`)
- `YOLO_MODEL` (default `models/yolo11s.onnx` if exists, else `yolo11s.pt`)
- `DETECTOR_CONF` (default `0.35`)
- `DETECTOR_IOU` (default `0.45`)
- `DETECTOR_MAX_DET` (default `50`)
- `DETECTOR_DEDUPE_IOU` (default `0.65`)
- `FRAME_WAIT_TIMEOUT` (default `8.0`)
- `OBJECT_MAP_FILE` (default `configs/object_map.yaml`)
- `SERVICE_CONFIG_FILE` (default `configs/service.yaml`)

## Export ONNX (Ultralytics)

```bash
cd /home/atin/ntiendung/innovation/ai-service
python scripts/export_onnx.py --model yolo11s.pt --out models/yolo11s.onnx
```

## Local pose file

Default pose file is `configs/direct_poses.yaml`.
Edit this file to tune arm pose angles directly for direct-servo control.

## One-shot pick

```bash
./scripts/run_ai_service.sh --object bottle --release-on-exit
```
