# Execution Log: Robot Arm Camera Control (New Project)

- **Category**: new_project
- **Task**: Điều khiển cánh tay robot 6DOF qua camera, trực tiếp Adafruit ServoKit, không API
- **Pipeline**: Complex or risky implementation
- **Started**: 20260615_023546

## Skill Execution Log: 01-brainstorm

- **Skill**: 01-brainstorm
- **Nhiệm vụ**: Làm rõ yêu cầu, phạm vi, ràng buộc và hướng thiết kế cho dự án mới
- **Đầu vào nhận được**: `docs/draft/spec.md`, `docs/draft/api/`, `docs/jetson_pca9685_servo/`, `docs/pose/`, yêu cầu user (không API, Adafruit, ngưỡng an toàn khớp)
- **Files đã sửa**: Không có
- **Files đã tạo**: Không có (log file được tạo ở cấp pipeline)
- **Files đã xóa**: Không có
- **Kết quả kiểm tra**: PASS — Phase 1–4 hoàn tất; user approve thiết kế (code trong `src/` tại root repo)
- **Số lần tự sửa lỗi**: 0
- **Trạng thái**: COMPLETED
- **Ghi chú**: Handoff sang `02-plan`. Quyết định: full pipeline Jetson, PyQt5, port chọn lọc, I2C trực tiếp PCA9685, RTMPose whole-body, calibration per-joint, cấu trúc `src/` tại root

## Skill Execution Log: 02-plan

- **Skill**: 02-plan
- **Nhiệm vụ**: Tạo execution-ready plan cho dự án robot arm camera control
- **Đầu vào nhận được**: Design đã approve từ `01-brainstorm`
- **Files đã sửa**: Không có
- **Files đã tạo**: `docs/plan/plan_new_project_robot_arm_camera_control_20260615.md`
- **Files đã xóa**: Không có
- **Kết quả kiểm tra**: PASS — Full plan artifact hoàn chỉnh (EARS, trade-offs, edge cases, task hierarchy)
- **Số lần tự sửa lỗi**: 0
- **Trạng thái**: COMPLETED
- **Ghi chú**: User approve plan → handoff `03-implement`

## Skill Execution Log: 03-implement

- **Skill**: 03-implement
- **Nhiệm vụ**: Scaffold và implement full pipeline robot arm camera control trong `src/`
- **Đầu vào nhận được**: `docs/plan/plan_new_project_robot_arm_camera_control_20260615.md`
- **Files đã sửa**: Không có (dự án mới)
- **Files đã tạo**: `main.py`, `requirements.txt`, `config/*.yaml`, `src/**`, `tests/**`, `.gitignore`
- **Files đã xóa**: Không có
- **Kết quả kiểm tra**: PASS — `pytest tests/ -v` (6/6 passed)
- **Số lần tự sửa lỗi**: 1 (sửa deadlock `set_many`, `PROJECT_ROOT` path)
- **Trạng thái**: COMPLETED
- **Ghi chú**: Chưa chạy full app với mmpose trên Jetson (cần GPU + camera + PCA9685)

## Skill Execution Log: 06-test

- **Skill**: 06-test
- **Nhiệm vụ**: Post-implementation validation — bổ sung unit tests và chạy pytest
- **Đầu vào nhận được**: Implementation hoàn tất từ `03-implement`, plan Phase H
- **Files đã sửa**: Không có
- **Files đã tạo**: `tests/test_deadzone.py`, `tests/test_emergency.py`, `tests/test_frame_queue.py`, `tests/test_mapping.py`, `tests/test_robot_controller.py`
- **Files đã xóa**: Không có
- **Kết quả kiểm tra**: PASS — `python3 -m pytest tests/ -v --ignore=tests/integration_hw_smoke.py` → 20/20 passed (1.16s)
- **Số lần tự sửa lỗi**: 0
- **Trạng thái**: COMPLETED
- **Ghi chú**: Scenario B (Post-Implementation Validation). Integration smoke (`tests/integration_hw_smoke.py`) chưa chạy — cần camera + mmpose + PCA9685. Handoff sang `07-review`

## Skill Execution Log: 07-review

- **Skill**: 07-review
- **Nhiệm vụ**: Code review toàn bộ implementation so với plan (Mode 2 — File Review, không có git repo)
- **Đầu vào nhận được**: `docs/plan/plan_new_project_robot_arm_camera_control_20260615.md`, toàn bộ `src/`, `tests/`, `config/`
- **Files đã sửa**: Không có (review-only)
- **Files đã tạo**: Không có
- **Files đã xóa**: Không có
- **Kết quả kiểm tra**: PASS — không có lỗi critical; spec compliance đạt R1–R10 ở mức MVP
- **Số lần tự sửa lỗi**: 0
- **Trạng thái**: COMPLETED
- **Ghi chú**: Medium findings: `EmergencyState` chưa wired vào controller; `set_many` giữ lock trong stepped motion. H2 manual checklist chưa verify trên Jetson

## Skill Execution Log: 06-test (H2 Integration — Jetson HW)

- **Skill**: 06-test
- **Nhiệm vụ**: Chạy integration smoke `tests/integration_hw_smoke.py` trên Jetson với camera + servo thật
- **Đầu vào nhận được**: Yêu cầu user chạy H2 integration test
- **Files đã sửa**: `config/joints.yaml` (hardware.bus: 1 → 7 — PCA9685 thực tế trên I2C bus 7)
- **Files đã tạo**: `weights/rtmw-l_256x192.pth`, `weights/rtmdet_m_person.pth`, `data/mmcv_build.log`
- **Files đã xóa**: Không có
- **Kết quả kiểm tra**: PARTIAL — Camera FAIL; Servo PASS (PCA9685 smbus2); Pose BLOCKED (mmcv full chưa build xong)
- **Số lần tự sửa lỗi**: 1 (sửa I2C bus config)
- **Trạng thái**: BLOCKED
- **Ghi chú**: `python3 tests/integration_hw_smoke.py` dừng ở bước camera (không có `/dev/video*`). Servo verify riêng: `DirectServoBackend` move CH_1/CH_2 OK. Cần: (1) cắm USB camera, (2) cài mmcv full với CUDA ops (~30+ phút compile trên Jetson), (3) đứng trước camera khi chạy pose

## Skill Execution Log: 06-test (H2 Integration — retry với DUY env)

- **Skill**: 06-test
- **Nhiệm vụ**: Chạy lại integration smoke với `source /home/atin/DUY/bin/activate` + camera/servo thật
- **Đầu vào nhận được**: Yêu cầu user dùng DUY env
- **Files đã sửa**: `src/pose/inference.py` (torch.load weights_only cho PyTorch 2.7), `tests/run_integration_hw.sh` (mới)
- **Files đã tạo**: `tests/run_integration_hw.sh`
- **Files đã xóa**: Không có
- **Kết quả kiểm tra**: PASS — `bash tests/run_integration_hw.sh` exit 0 (~24s): Camera 640x480, RTMPose CUDA, PCA9685 smbus2, `INTEGRATION PASS`
- **Số lần tự sửa lỗi**: 2 (DUY PYTHONPATH torch conflict; torch.load checkpoint)
- **Trạng thái**: COMPLETED
- **Ghi chú**: `active_arm=None` — không có điều khiển servo qua pose trong lần chạy này (cần đứng trước camera, tay phải trong frame). mmcv 2.1.0 build xong; numpy pin 1.26.4. DUY env không có python binary — dùng system python3 + `source activate` + PYTHONPATH mmpose
