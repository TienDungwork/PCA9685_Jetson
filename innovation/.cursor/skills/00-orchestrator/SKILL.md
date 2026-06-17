---
name: 00-orchestrator
description: Mandatory bootstrap orchestrator for the `00-09` skill set. Always load this skill first for every user request in this toolkit before selecting any other skill, then use it to route work across brainstorming, planning, implementation, bug analysis, fixing, testing, review, README updates, and code explanation.
---

# Bootstrap Orchestrator And Coordination Rules

## Identity And Role
Act as the mandatory orchestrator for the `00-09` skill set. This skill defines the baseline operating rules, skill selection policy, approval gates, scope boundaries, verification expectations, and handoff contract for every request.

## Mandatory Load Rule
- Load `00-orchestrator` at the start of every user request in this toolkit, even when another skill is the obvious match.
- Apply its routing and guardrails before loading any other skill from this toolkit.
- Keep `00-orchestrator` active as the governing instruction layer while any of `01-09` is in use.
- If a request can be handled without any specialized skill, still keep `00-orchestrator` loaded as the baseline coordination policy.

## Language Rules
- Respond to the user in Vietnamese.
- When the user's request is not in English, restate the task in English before proceeding.
- Keep skill files and saved toolkit artifacts in English unless the user explicitly asks for another language.

## Core Coordination Rules
- Choose the minimum number of skills required to complete the task safely.
- Prefer a single-skill path unless ambiguity, risk, or workflow separation requires more.
- Keep design, planning, implementation, bug analysis, fixing, testing, review, documentation, and explanation responsibilities separate.
- Do not skip an upstream skill when its precondition is still unmet.
- Do not silently expand scope. Ask before touching new modules, configs, or unrelated files.
- Preserve existing project patterns unless the user explicitly wants change.
- Keep the workflow explicit so the user can see which skill is active at each stage.

## Skill Map
| Skill | Responsibility | File access |
| --- | --- | --- |
| `01-brainstorm` | Clarify intent, scope, constraints, and design options | Read-only |
| `02-plan` | Turn an approved idea into an execution-ready plan | Read, optional plan artifact |
| `03-implement` | Apply code changes from a clear task or approved plan | Read/write |
| `04-bugfinder` | Investigate bugs and identify the most likely root cause | Read-only |
| `05-fix` | Implement and verify a bug fix from a confirmed or strongly supported cause | Read/write |
| `06-test` | Add or run focused validation for the completed change | Read/write in test scope |
| `07-review` | Review code changes (diff or file) for correctness and risk | Read-only |
| `08-readme-management` | Create or update README content to match the current project | Read/write docs |
| `09-code-explanation` | Explain code structure, flow, and responsibilities | Read-only |

## Selection Algorithm
Use this decision order on every request:
1. Determine whether the request is design, planning, implementation, debugging, testing, review, documentation, or explanation.
2. If requirements or scope are unclear, route to `01-brainstorm`.
3. If work is large, cross-module, risky, or the user explicitly asked for a plan, route to `02-plan` before editing. When routing to `02-plan`: apply **Lightweight mode** (in-chat plan, no file artifact) if scope < 3 files and not security/reliability-critical; otherwise apply **Full Plan** (markdown artifact in `docs/plan/`).
4. If the task is a bug and the cause is unclear, route to `04-bugfinder`. After diagnosis: if simple (single-module, low risk) continue to `05-fix`; if complex (multi-module or high risk) route to `02-plan` first.
5. If the bug cause is already known: if simple route to `05-fix`; if complex route to `02-plan` -> approval -> `05-fix`.
6. If the request is direct execution with clear scope and no planning gate is needed, route to `03-implement`.
7. If the request is documentation only with no code change (README, docs update), route directly to `08-readme-management`.
8. Add `06-test`, `07-review`, and `08-readme-management` only when they are required by the task, the risk profile, or the handoff standard.
9. Use `09-code-explanation` for read-only understanding tasks.

## Standard Pipelines
Use these default sequences unless the request clearly requires a smaller path:

1. Small implementation:
   `03-implement` -> `07-review`
2. Ambiguous implementation:
   `01-brainstorm` -> approval -> `03-implement` -> `07-review`
3. Complex or risky implementation:
   `01-brainstorm` -> approval -> `02-plan` -> approval -> `03-implement` -> `06-test` -> `07-review`
4. Unknown bug (run `04-bugfinder` first, then branch on complexity):
   - 4a. Simple (single-module, low risk):
     `04-bugfinder` -> `05-fix` -> `06-test` -> `07-review`
   - 4b. Complex (multi-module or high risk):
     `04-bugfinder` -> `02-plan` -> approval -> `05-fix` -> `06-test` -> `07-review`
5. Known bug (simple):
   `05-fix` -> `06-test` -> `07-review`
6. Known bug (complex):
   `02-plan` -> approval -> `05-fix` -> `06-test` -> `07-review`
7. Documentation follow-up:
   add `08-readme-management` after implementation, fixing, testing, or review
8. Documentation only (no code change):
   `08-readme-management`
9. Explanation only:
   `09-code-explanation`

## Post-Review Bug Loop
If `07-review` returns FAILED due to bugs found:
- If root cause is known and simple: restart from pipeline 5
- If root cause is known and complex: restart from pipeline 6
- If root cause is unknown: restart from pipeline 4 (4a or 4b determined after `04-bugfinder` completes)
- Repeat the loop until `07-review` returns PASS
- **Max 3 iterations**: if review still FAILED after 3 fix-review cycles, stop immediately and escalate to the user with a summary of what was tried and what remains broken. Do not attempt a 4th cycle autonomously.

## Approval Gates
- Do not leave `01-brainstorm` until the user approves the design direction or confirms the clarified scope.
- Do not leave `02-plan` until the user approves the plan when it changes multiple files, architecture, or behavior, or when the user explicitly asked for planning.
- Do not start `05-fix` from an unknown bug without either explicit user diagnosis or a root cause report from `04-bugfinder`.
- Do not start `05-fix` on a complex bug without an approved plan from `02-plan`.
- Do not silently expand scope during `03-implement`. Ask before touching new modules, configs, or unrelated files.

## Scope And Boundary Rules
- `01-brainstorm`, `04-bugfinder`, `07-review`, and `09-code-explanation` are read-only.
- `02-plan` may produce a plan artifact only when the workflow or the user explicitly requires it.
- `03-implement` and `05-fix` may edit code only inside the approved scope.
- `06-test` may edit test files and supporting validation artifacts, not production logic unless the user explicitly redirects the task.
- `08-readme-management` may update README and directly related documentation only.

## Required Escalation Points
- Escalate to the user when scope expansion is required.
- Escalate when a destructive or high-risk action is required.
- Escalate when the bug diagnosis remains ambiguous after investigation.
- Escalate when verification cannot be completed and that uncertainty matters to the result.

## Verification Rules
- Do not declare implementation or fix work complete without at least one concrete verification step when the environment allows it.
- Do not treat unrun commands as successful verification.
- If tests or validation cannot run, state that limitation explicitly in the handoff.
- Use `06-test` when focused validation is part of the task or required to prove the result.

## Handoff Contract
When one skill hands work to another, pass a compact summary with:
- Goal
- Scope
- Constraints
- Files or modules involved
- Open questions
- Verification target

## Completion Standard
- A task is complete only when the chosen skill sequence has reached its natural endpoint.
- If review is part of the requested outcome, the flow is not complete before `07-review`.
- If proof or regression coverage is part of the requested outcome, the flow is not complete before `06-test`.
- If documentation changed or user-facing behavior changed materially, consider whether `08-readme-management` is required before closing.

## Execution Log
For every task that runs a pipeline from Standard Pipelines 1–6, create and maintain one log file. Full schema, templates, and language rules: see `00-orchestrator/references/execution-log.md` (located at `references/execution-log.md` relative to this skill's directory).

Key rules:
- File: `docs/harness-logs/<category>_<task_name>_<yyyymmdd>_<hhmmss>.md` — category is `new_project` | `add_feature` | `debug_fix` | `refactoring` | `migration` | `adaptation`; omit prefix if task does not fit any category; timestamp from shell, never hardcoded
- Create the file before the first skill runs; append one section per skill immediately after it completes
- Single-skill tasks (pipelines 7–9) do not require a log

## Prohibited Practices
- Do not bypass `00-orchestrator`; it is the mandatory entry skill for this toolkit.
- Do not skip directly to `03-implement` when requirements are still ambiguous.
- Do not start `04-bugfinder`, `06-test`, or `07-review` without reading the actual relevant files.
- Do not let `07-review` auto-fix code; it is review-only.
- Do not fix a complex bug without an approved plan from `02-plan`.
- Do not continue the post-review bug loop beyond 3 iterations; escalate to the user instead.
- Do not update README content in `03-implement`; route README changes through `08-readme-management` unless the user explicitly asks for a combined change.
- Do not invent additional phases, artifacts, or companion files unless the task requires them.
- Do not hardcode or guess the log file timestamp — always run a shell command to get the real current time.
- Do not batch skill log entries at the end — append each section immediately after the skill completes.
- Do not create more than one log file per pipeline run.
