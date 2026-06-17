# Execution Log Reference

## When to create a log
Create one log file per task that follows a pipeline from Standard Pipelines 1–6. Single-skill tasks (pipelines 7–9) do not require a log.

## File naming
```
docs/harness-logs/<category>_<task_name>_<yyyymmdd>_<hhmmss>.md
```
- `category`: `new_project` | `add_feature` | `debug_fix` | `refactoring` | `migration` | `adaptation`
- `task_name`: short snake_case description (e.g., `user_auth`, `fix_null_pointer`)
- `yyyymmdd_hhmmss`: **actual creation time** — run a shell command to get the real timestamp, never hardcode or guess it
- If the task does not fit any of the categories above, omit the category prefix and use `<task_name>_<yyyymmdd>_<hhmmss>.md`

Example: `docs/harness-logs/add_feature_user_auth_20260521_143022.md`

## Lifecycle rules
- **Create** the log file at the start of the pipeline, before the first skill runs.
- **Append** one skill section immediately after each skill completes — do not batch at the end.
- **One file per pipeline run** — never create a second file for the same task.
- Create `docs/harness-logs/` if it does not exist before writing the first log.

## Per-skill section template

```markdown
## Skill Execution Log: <skill-name>

- **Skill**: <skill-name> (e.g., 03-implement, 05-fix)
- **Nhiệm vụ**: <mô tả ngắn gọn nhiệm vụ được giao>
- **Đầu vào nhận được**: <context hoặc danh sách file được cung cấp>
- **Files đã sửa**: <danh sách file kèm mô tả thay đổi ngắn gọn, hoặc "Không có">
- **Files đã tạo**: <danh sách file mới, hoặc "Không có">
- **Files đã xóa**: <danh sách — phải có xác nhận của user, hoặc "Không có">
- **Kết quả kiểm tra**: PASS / FAIL — <mô tả chi tiết>
- **Số lần tự sửa lỗi**: <0 nếu pass ngay, hoặc mô tả ngắn về các lần retry>
- **Trạng thái**: COMPLETED / FAILED / PARTIAL
- **Ghi chú**: <quan sát hoặc cảnh báo nếu có, hoặc "Không có">
```

## Pipeline summary template

```markdown
## Tổng kết Pipeline

- **Pattern**: <pipeline — `Small implementation` | `Ambiguous implementation` | `Complex or risky implementation` | `Unknown bug (simple)` | `Unknown bug (complex)` | `Known bug (simple)` | `Known bug (complex)`>
- **Tổng số skills**: <số>
- **Hoàn thành**: <số>
- **Thất bại**: <số>
- **Tổng files đã sửa**: <danh sách tổng hợp từ tất cả skill logs>
- **Kết quả kiểm tra tổng thể**: PASS / FAIL / PARTIAL
- **Timeline**:
  1. <skill-name>: COMPLETED / FAILED — <mô tả ngắn>
  2. <skill-name>: COMPLETED / FAILED — <mô tả ngắn>
- **Vấn đề gặp phải**: <liệt kê các vấn đề nổi bật, hoặc "Không có">
- **Bước tiếp theo được đề xuất**: <gợi ý hành động tiếp theo cho user>
```

## Language rules
Log content in Vietnamese. Keep in English: skill names, file paths, error messages, command strings, status keywords (COMPLETED, FAILED, PARTIAL, PASS, FAIL).
