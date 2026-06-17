# Robot Arm Camera Control — Implementation Plan

**Category:** new_project  
**Created:** 2026-06-15  
**Status:** Awaiting approval

---

## Phase 0: Input Clarification

| Mục | Giá trị |
|-----|---------|
| Ngôn ngữ / framework | Python 3.10+, PyQt5, mmpose/RTMPose, Adafruit ServoKit |
| Codebase | Dự án mới tại root repo `innovation/` |
| Phạm vi | Multi-module — camera, pose, mapping, safety, hardware, UI |
| Security level | Critical — điều khiển robot vật lý, an toàn khớp bắt buộc |
| Environment | Desktop trên Jetson Orin Nano (embedded Linux) |
| Ràng buộc | Không HTTP API; I2C trực tiếp PCA9685; ngưỡng khớp từ docs; code trong `src/` |

---

## Phase 1: Requirements Analysis

### User Stories

1. **Vận hành** muốn xem camera + skeleton realtime để kiểm tra tracking trước khi bật robot.
2. **Vận hành** muốn bật/tắt từng khớp và calibration zero để map tay người ↔ robot chính xác.
3. **Hệ thống** phải điều khiển servo qua Adafruit ServoKit, không qua API.
4. **Hệ thống** phải giới hạn góc và tốc độ từng khớp để tránh quá tải servo.
5. **Vận hành** cần E-stop phần mềm để dừng khẩn cấp và release PWM.

### EARS Requirements

| ID | Requirement |
|----|-------------|
| R1 | WHEN người dùng nhấn Start Camera THE SYSTEM SHALL thu frame từ USB camera và hiển thị preview PyQt5. |
| R2 | WHEN camera đang chạy THE SYSTEM SHALL chạy RTMPose whole-body và overlay keypoints lên preview. |
| R3 | WHEN người dùng bật một khớp trong UI THE SYSTEM SHALL lưu góc pose hiện tại và góc servo hiện tại làm reference zero. |
| R4 | WHEN điều khiển robot đang enabled và tracking đủ tin cậy THE SYSTEM SHALL map tín hiệu pose tay phải → góc mục tiêu CH_0..CH_5. |
| R5 | WHEN góc mục tiêu vượt min/max hoặc layout threshold THE SYSTEM SHALL clamp về biên an toàn trước khi gửi servo. |
| R6 | WHEN thay đổi góc khớp THE SYSTEM SHALL di chuyển từng khớp theo bước với tốc độ ≤ `speed_dps` cấu hình. |
| R7 | WHEN keypoint score < ngưỡng hoặc mất tracking THE SYSTEM SHALL giữ vị trí servo hiện tại, không gửi lệnh mới. |
| R8 | WHEN người dùng nhấn E-stop THE SYSTEM SHALL release tất cả servo và khóa điều khiển cho đến reset. |
| R9 | WHEN khởi động THE SYSTEM SHALL load `resources/config/joints.yaml` và `resources/config/pose_mapping.yaml`. |
| R10 | WHEN tắt ứng dụng THE SYSTEM SHALL release servo và dừng tất cả thread an toàn. |

### Non-functional Requirements

- Độ trễ pose → servo: mục tiêu ≤ 100ms (không block PoseThread bởi I2C).
- Control rate: ~15 Hz (theo `docs/pose`).
- Chạy trên Jetson với GPU nếu có (torch CUDA).

### Assumptions

- PCA9685 trên I2C bus 1, address `0x40`.
- Channel mapping theo `docs/jetson_pca9685_servo/src/config.py` (CH_3↔channel 4, CH_4↔channel 3).
- Model RTMPose trỏ tới checkpoint trong `docs/pose` (hoặc path cấu hình).
- Tay phải người vận hành là nguồn điều khiển mặc định.

---

## Phase 2: Specification

### Kiến trúc

```mermaid
sequenceDiagram
    participant Cam as CaptureThread
    participant Pose as PoseThread
    participant RC as RobotController
    participant SW as ServoWorker
    participant HW as ServoRuntime
    participant PCA as PCA9685

    Cam->>Pose: frame BGR
    Pose->>Pose: RTMPose inference
    Pose->>RC: pose signals (async enqueue)
    RC->>RC: deadzone + map + clamp
    RC->>SW: target angles (queue)
    SW->>HW: move_joints stepped
    HW->>PCA: ServoKit I2C
```

### Trade-off Analysis

| Approach | Pros | Cons | Complexity | Security | Recommendation |
|----------|------|------|------------|----------|----------------|
| A. Direct ServoRuntime in-process | Độ trễ thấp, không HTTP, đơn giản deploy | Không tách process, crash ảnh hưởng cả app | Medium | Medium | ✅ Chọn |
| B. Giữ HTTP API nội bộ localhost | Tách lớp, dễ test API | Thêm latency ~200ms, user từ chối | High | Medium | ❌ |
| C. MCU watchdog như spec | An toàn phần cứng khi Jetson treo | Cần firmware MCU, phức tạp MVP | High | High | ❌ MVP |
| D. ONNX thay mmpose | Inference nhanh hơn | Mất code tham chiếu docs/pose | Medium | Low | ❌ MVP |

### Edge Cases

| Edge Case | Trigger | Expected Behavior | Impact if Ignored |
|-----------|---------|-------------------|-------------------|
| Mất người trong frame | Không detect bbox | Giữ góc servo, không di chuyển | Robot giật hoặc về 0 đột ngột |
| Score keypoint thấp | score < 0.5 | Bỏ qua frame điều khiển | Robot theo pose sai |
| Góc vượt biên | target > max_angle | Clamp về max | Hư servo/cơ khí |
| E-stop active | User nhấn E-stop | Release + lock | Tiếp tục di chuyển nguy hiểm |
| I2C không có hardware | Dev không gắn PCA9685 | Mock backend hoặc lỗi rõ ràng | Crash khi import |
| Queue đầy | Pose nhanh hơn servo | Drop frame cũ, giữ target mới nhất | Lag tích lũy |
| Đảo chiều khớp | Robot quay ngược tay | `sign` trong config | Điều khiển ngược |

### Exception Handling

| Exception Type | Source | Handling Strategy | Recovery Action |
|----------------|--------|-------------------|-----------------|
| `ImportError` ServoKit | Không có Adafruit/I2C | Log warning, dùng `MockServoBackend` | Chạy UI+pose không servo |
| I2C bus error | Hardware/ngắt dây | Catch, set `last_error`, disable control | User kiểm tra dây, reconnect |
| Model load fail | Thiếu checkpoint | QMessageBox, không start pose | Hướng dẫn download model |
| Thread crash | Inference OOM | Log + stop camera | Giảm resolution/restart |
| Emergency stop | User action | Release all, set flag | User nhấn Reset |

### Race Conditions

| Shared Resource | Concurrent Access | Risk | Mitigation |
|-----------------|-------------------|------|------------|
| ServoRuntime | PoseThread enqueue + UI calibration | Ghi đè góc giữa chừng | `threading.Lock` trong ServoRuntime (đã có) |
| Command queue | Pose producer + worker consumer | Lost updates | `queue.Queue(maxsize=1)` — chỉ giữ lệnh mới nhất |
| Joint enable state | UI checkbox + controller | Race calibration | Qt signals → main thread hoặc lock |
| Emergency flag | UI + worker | Move sau E-stop | Check flag trước mọi `move_joints` |

**Idempotency:** `release_all()` và E-stop phải idempotent — gọi nhiều lần không gây lỗi.

---

## Phase 3: Implementation Planning

### Category: New Project

### Directory Structure (đã approve)

```
innovation/
├── main.py                      # Entry point — khởi động PyQt5 app
├── requirements.txt             # Dependencies Python
├── resources/
│   ├── config/
│   │   ├── joints.yaml          # CH_0..CH_5: channel, limits, speed, layout
│   │   ├── pose_mapping.yaml    # POSE_TO_SERVO, deadzone, control rate
│   │   └── robot_poses.yaml     # start_pose / pre_stop_pose presets (UI buttons)
│   ├── data/
│   │   └── .gitkeep             # calibration.json runtime (gitignore)
│   └── weights/                 # RTMPose / RTMDet checkpoints (.pth)
├── src/
│   ├── __init__.py
│   ├── app.py                   # PoseApp — orchestrate threads + UI
│   ├── config_loader.py         # Load YAML configs
│   ├── ui/
│   │   └── main_window.py       # PyQt5 GUI
│   ├── camera/
│   │   ├── capture.py           # CaptureThread
│   │   └── frame_queue.py       # LatestFrameQueue
│   ├── pose/
│   │   ├── inference.py         # Model init, device selection
│   │   ├── pose_thread.py       # Pose inference loop
│   │   └── visualizer.py        # Draw keypoints/angles
│   ├── mapping/
│   │   ├── joint_mapper.py      # extract_pose_signals
│   │   ├── calibration.py       # SyncCalibration
│   │   └── gripper.py           # Gripper open/close detection
│   ├── safety/
│   │   ├── limits.py            # Clamp angles, effective_limits
│   │   ├── deadzone.py          # PoseSignalDeadzone
│   │   └── emergency.py         # E-stop state machine
│   ├── hardware/
│   │   ├── pca9685_controller.py
│   │   ├── servo_runtime.py
│   │   ├── direct_backend.py    # Interface thay HTTP client
│   │   └── mock_backend.py      # Dev without hardware
│   └── robot/
│       └── controller.py        # RobotController + worker thread
├── tests/
│   ├── test_limits.py
│   ├── test_mapping.py
│   ├── test_calibration.py
│   └── test_servo_runtime_mock.py
└── docs/                        # Reference (không sửa)
```

### Task Hierarchy

#### ROOT: New Project — Robot Arm Camera Control

##### Phase A: Project Scaffold

**Task A1: Tạo cấu trúc thư mục và entry point**
- Goal: Có skeleton project chạy được `python main.py` (hiện QMessageBox placeholder).
- Files: `main.py`, `src/__init__.py`, `src/app.py`, `requirements.txt`, `resources/config/*.yaml`, `resources/data/.gitkeep`
- Minimal change: Scaffold only, chưa logic robot.
- Verify: `python main.py` mở cửa sổ PyQt5 placeholder.
- Expected: App khởi động không lỗi import.

**Task A2: Config loader**
- Goal: Load `joints.yaml` và `pose_mapping.yaml` thành dataclass.
- Files: `src/config_loader.py`, `resources/config/joints.yaml`, `resources/config/pose_mapping.yaml`
- Minimal change: Parser YAML + defaults từ `docs/pose/robot_limits.py`.
- Verify: `python -c "from src.config_loader import load_configs; print(load_configs())"`
- Expected: In ra 6 khớp với min/max đúng.
- Traces: R9

##### Phase B: Hardware Layer

**Task B1: Port PCA9685 controller**
- Goal: Điều khiển 1 servo qua ServoKit.
- Files: `src/hardware/pca9685_controller.py` (port từ `docs/jetson_pca9685_servo`)
- Verify: `python -m src.hardware.pca9685_controller --channel 0 --angle 90` (nếu có HW)
- Expected: Servo CH_0 di chuyển hoặc mock skip.
- Traces: R5, R6

**Task B2: Port ServoRuntime + stepped motion**
- Goal: `move_joint` với speed limit và clamp.
- Files: `src/hardware/servo_runtime.py`, adapt imports
- Verify: unit test `test_servo_runtime_mock.py`
- Expected: Stepped motion 10°/s, clamp đúng.
- Traces: R5, R6

**Task B3: DirectBackend + MockBackend**
- Goal: API nội bộ thay `robot_client.py` — `get_joints()`, `move_joints()`, `release_all()`, `emergency_stop()`.
- Files: `src/hardware/direct_backend.py`, `src/hardware/mock_backend.py`
- Verify: test mock backend move + clamp
- Expected: Không HTTP, interface giống semantics cũ.
- Traces: R4, R8

##### Phase C: Safety Layer

**Task C1: Limits module**
- Goal: `clamp_angle()`, `effective_limits()` từ config layout.
- Files: `src/safety/limits.py`
- Verify: `pytest tests/test_limits.py`
- Expected: CH_0 (62,132) clamp đúng.
- Traces: R5

**Task C2: Emergency stop**
- Goal: State machine E-stop + reset.
- Files: `src/safety/emergency.py`
- Verify: test emergency lock blocks move
- Expected: Sau E-stop, move raise error/return false.
- Traces: R8

**Task C3: Deadzone**
- Goal: Port `PoseSignalDeadzone` từ `docs/pose`.
- Files: `src/safety/deadzone.py`
- Verify: test deadzone suppresses small jitter
- Traces: R7

##### Phase D: Mapping Layer

**Task D1: Joint mapper + gripper**
- Goal: `extract_pose_signals()` từ pose angles/keypoints.
- Files: `src/mapping/joint_mapper.py`, `src/mapping/gripper.py`
- Verify: `pytest tests/test_mapping.py` với fixture angles
- Traces: R4

**Task D2: Calibration sync zero**
- Goal: `SyncCalibration`, `pose_signals_to_robot_targets()`, per-joint enable.
- Files: `src/mapping/calibration.py`
- Verify: `pytest tests/test_calibration.py`
- Traces: R3, R4

##### Phase E: Pose + Camera

**Task E1: Camera capture thread**
- Goal: `CaptureThread` đọc USB camera, push vào `LatestFrameQueue`.
- Files: `src/camera/capture.py`, `src/camera/frame_queue.py`
- Verify: Start camera, nhận frame trong 2s
- Traces: R1

**Task E2: Pose inference thread**
- Goal: RTMPose whole-body, overlay, gọi `controller.update_from_pose()`.
- Files: `src/pose/inference.py`, `src/pose/pose_thread.py`, `src/pose/visualizer.py`
- Verify: Camera + skeleton hiển thị
- Traces: R2, R4, R7

##### Phase F: Robot Controller

**Task F1: RobotController refactor**
- Goal: Thay `RobotClient` bằng `DirectBackend`; worker thread gửi lệnh không block pose.
- Files: `src/robot/controller.py`
- Verify: Enable joint → servo di chuyển theo pose (mock hoặc HW)
- Traces: R3, R4, R6, R7

##### Phase G: UI Integration

**Task G1: Port PyQt5 MainWindow**
- Goal: UI đầy đủ: camera, robot connect (init backend), joint checkboxes, E-stop, status.
- Files: `src/ui/main_window.py`
- Verify: Tất cả nút wired tới callbacks
- Traces: R1, R3, R8

**Task G2: App orchestrator**
- Goal: `src/app.py` kết nối threads, UI, shutdown an toàn.
- Files: `src/app.py`, `main.py`
- Verify: Full flow start → calibrate → control → stop
- Traces: R1–R10

##### Phase H: Testing & Validation

**Task H1: Unit tests**
- Files: `tests/*.py`
- Verify: `pytest tests/ -v`
- Expected: All pass (mock hardware)

**Task H2: Integration smoke test**
- Goal: Chạy app trên Jetson với camera; mock hoặc real servo.
- Verify: Manual checklist trong Test Plan bên dưới
- Traces: R1–R10

### Test Plan (Manual)

- [ ] Start camera → preview hiển thị
- [ ] Skeleton overlay đúng tay phải
- [ ] Bật CH_1 → calibration zero → robot theo vai
- [ ] Góc vượt biên bị clamp (quan sát log)
- [ ] E-stop → servo release, không nhận lệnh mới
- [ ] Reset E-stop → có thể điều khiển lại
- [ ] Tắt app → servo release

### Implementation Order

```
A1 → A2 → B1 → B2 → B3 → C1 → C2 → C3 → D1 → D2 → F1 → E1 → E2 → G1 → G2 → H1 → H2
```

### Out of Scope (MVP)

- HTTP API / FastAPI
- MCU watchdog
- IK / depth camera
- README update (route `08-readme-management` sau implement)

---

## Approval

Plan này cần user approve trước khi chuyển `03-implement`.
