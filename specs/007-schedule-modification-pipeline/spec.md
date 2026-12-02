# Feature Specification: Deterministic Schedule Modification & Regeneration Pipeline (`US-2-T-2`)

**Feature Branch**: `007-schedule-modification-pipeline`  
**Created**: 2026-12-02  
**Status**: Approved Design (from `/grill-me US-2-T-2`)  
**Input**: User specification in [docs/tasks/sprint-4/US-2-T-2.md](file:///Users/mac/Documents/Caden/UCSC/Fall2026/CSE115/smart-scheduling/smart_scheduling_app/docs/tasks/sprint-4/US-2-T-2.md) and `/grill-me US-2-T-2` design decisions

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Desired State (`lockedCourses`, `sessionExcludedCourses`, `excludedCourses`) & Reconciliation (Priority: P1)

Students maintain an explicit Desired State in `users.preferences` across chat turns (`lockedCourses` for mandatory picks, `sessionExcludedCourses` for temporary replacement/drop exclusions, and `excludedCourses` for permanent "never want to take" exclusions), with latest-intent reconciliation across lists and lifecycle reset rules.

**Why this priority**: Eliminates LLM guesswork and amnesia when adding, removing, replacing, or excluding courses across consecutive turns.

**Independent Test**: Invoke `update_preferences` across add, replace, never-take, re-request, fresh-generation, and unlock-all transitions; verify `UserPreferencesSchema`, Express `users.preferences` persistence, `DELETE /api/agent/messages` clearing `sessionExcludedCourses` only, and cross-list reconciliation.

**Acceptance Scenarios**:

1. **Given** a student says `"I want to take CSE 30"`, **When** `update_preferences(add_locked_courses=["CSE 30"])` executes, **Then** `CSE 30` is added to `lockedCourses` (and removed from `sessionExcludedCourses` and `excludedCourses` if present).
2. **Given** a student says `"Replace CSE 30 with CSE 100"` (or `"Replace CSE 30 with another course"`), **When** `update_preferences` runs, **Then** `CSE 30` is removed from `lockedCourses` and added to `sessionExcludedCourses`, and if `CSE 100` was specified, `CSE 100` is added to `lockedCourses`.
3. **Given** a student says `"I never want to take CSE 30"`, **When** `update_preferences(add_excluded_courses=["CSE 30"])` runs, **Then** `CSE 30` is removed from `lockedCourses` and added to permanent `excludedCourses`.
4. **Given** `sessionExcludedCourses: ["CSE 30"]` and `lockedCourses: ["CSE 100"]`, **When** the student says `"Generate a new schedule"` (`clear_session_excluded_courses=True`) OR clears chat (`DELETE /api/agent/messages`), **Then** `sessionExcludedCourses` resets to `[]` while `lockedCourses` and permanent `excludedCourses` remain intact (unless the student explicitly requests resetting locked courses via `clear_locked_courses=True`).

---

### User Story 2 - Solver-Only Regeneration Pipeline & Atomic DB Persistence (Priority: P1)

All schedule modifications route exclusively through `update_preferences` + `solve_schedule_tool` (canonical solver pair) using Pure Desired State (unlocked courses freely recomputed by degree scores and DAG depth), with legacy `create_class_event` / `delete_class_event` removed from active LLM tools and Node Express (`agent.routes.ts`) acting as the sole atomic DB writer only when the solver returns `OPTIMAL` or `FEASIBLE`.

**Why this priority**: Prevents manual calendar hallucinations, partial deletes before infeasible runs, credit-cap bypasses, and missing concurrent labs.

**Independent Test**: Verify `get_inspection_tools()` excludes `create_class_event` and `delete_class_event`; run end-to-end solver + `agent.routes.ts` tests for Scenarios 1–7 including `CSE 100` + `CSE 100L`, `"Replace CSE 30 with another course"`, `"Generate a new schedule"` re-inclusion notice, `targetCredits` upper ceiling (`<= targetCredits`), and full preference/schedule rollback on `INFEASIBLE`.

**Acceptance Scenarios**:

1. **Given** `solve_schedule_tool` runs with `lockedCourses`, `sessionExcludedCourses`, and `excludedCourses`, **When** solving, **Then** every course in `sessionExcludedCourses ∪ excludedCourses` is filtered/banned from selection and `targetCredits` is enforced as a hard upper ceiling (`<= targetCredits`), while all unlocked courses are recomputed cleanly without soft-pinning previous calendar items.
2. **Given** `CSE 100` requires concurrent `CSE 100L` in `academic_catalog.db` (`raw_prereqs`), **When** `CSE 100` is requested or chosen by the solver, **Then** both `CSE 100` and `CSE 100L` are returned and persisted atomically to `user_schedule` and `user_calendar_events`, and both are explained to the user.
3. **Given** a turn runs `update_preferences` (modifying `lockedCourses`, `sessionExcludedCourses`, `excludedCourses`, or `targetCredits`) and `solve_schedule_tool` returns `INFEASIBLE`, **When** `agent.routes.ts` processes the turn, **Then** **all** `update_preferences` mutations from that turn are rolled back and neither `user_schedule` nor `user_calendar_events` is altered.
4. **Given** `"Replace CSE 30 with CSE 100"` followed by `"Generate a new schedule"`, **When** `update_preferences(clear_session_excluded_courses=True)` clears `["CSE 30"]` and returns `clearedSessionExcludedCourses`, **Then** the agent warns the user whenever a cleared course like `CSE 30` re-enters the freshly generated schedule.

---

### User Story 3 - Pinned & Never-Take Course Management in `PreferencesModal` (Priority: P2)

Students can inspect and remove `lockedCourses` (**Pinned Courses**) and permanent `excludedCourses` (**Never Take Courses**) as removable chips directly inside the **Edit Preferences** modal, while `sessionExcludedCourses` is transparently preserved on Save.

**Why this priority**: Keeps UI preference edits from silently wiping chat-set constraints and lets users unpin or un-exclude courses without needing a chat prompt.

**Independent Test**: Render `PreferencesModal` with populated `lockedCourses`, `excludedCourses`, and `sessionExcludedCourses`; remove chips from Pinned / Never Take, click Save Changes, and assert `PUT /api/users/:id` receives the updated `lockedCourses`/`excludedCourses` plus untouched `sessionExcludedCourses`.

**Acceptance Scenarios**:

1. **Given** `user.preferences` contains `lockedCourses: ["CSE 30"]`, `excludedCourses: ["AM 10"]`, and `sessionExcludedCourses: ["EART 10"]`, **When** the student opens **Edit Preferences**, **Then** removable chips render for `CSE 30` (**Pinned Courses**) and `AM 10` (**Never Take Courses**), and `EART 10` is not shown in the modal UI.
2. **Given** the student clicks `×` on `CSE 30` and saves **Edit Preferences**, **When** `onSave` invokes `UserPreferencesSchema.safeParse`, **Then** `lockedCourses` is `[]`, `excludedCourses` is `["AM 10"]`, and `sessionExcludedCourses` remains `["EART 10"]`.

---

### Edge Cases

- **Reconciling Contradictory User Edits**: Locking a course currently in `sessionExcludedCourses` or `excludedCourses` automatically removes it from both exclusion lists; excluding/replacing/removing a locked course automatically removes it from `lockedCourses`.
- **Single-Turn Retry Recovery**: If an agent turn first hits `INFEASIBLE`, then adjusts constraints and gets `OPTIMAL`/`FEASIBLE` in a second `solve_schedule_tool` call in the same turn, Express checks `lastSuccessfulSolver` and persists the final valid state (rolling back only when no solver call succeeded in that turn).
- **Empty Unlock / Clear Behavior**: Sending `lockedCourses: []` or `excludedCourses: []` after removing all chips in `PreferencesModal` must persist empty arrays rather than reverting to stale DB arrays.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: `UserPreferencesSchema` (`shared/src/user.schema.ts`), `AssembledContext` (`server/src/services/context.service.ts`), and `build_system_prompt` (`agent_service/agent_api/prompt_builder.py`) MUST support `lockedCourses`, `sessionExcludedCourses`, and permanent `excludedCourses`, normalized to trimmed uppercase single-spaced course codes (`"cse  30"` -> `"CSE 30"`), deduplicated in order.
- **FR-002**: `update_preferences` (`agent_service/agent/tools.py`, sharing `_apply_preference_updates` with backward-compatible `update_schedule_preferences`) MUST accept `add_locked_courses`, `remove_locked_courses`, `clear_locked_courses`, `add_session_excluded_courses`, `remove_session_excluded_courses`, `clear_session_excluded_courses`, `add_excluded_courses`, and `remove_excluded_courses`, enforcing latest-intent cross-list reconciliation and reporting `clearedSessionExcludedCourses` when cleared.
- **FR-003**: `solve_schedule` and `solve_schedule_tool` MUST treat `sessionExcludedCourses ∪ excludedCourses` as banned courses, treat `lockedCourses` as hard `requiredCourses`, enforce `targetCredits` as `<= target_credits`, enforce bidirectional concurrent lab/co-req DAG rules, and return specific infeasibility diagnostics (`credit limit`, `time conflict`, `missing prereqs`).
- **FR-004**: `get_inspection_tools()` MUST NOT include `create_class_event` or `delete_class_event`; schedule mutations run strictly via `update_preferences` (and legacy alias `update_schedule_preferences` kept for `US-2-T-1` compatibility) + `solve_schedule_tool`.
- **FR-005**: `server/src/routes/agent.routes.ts` MUST atomically persist `user_schedule` and `user_calendar_events` ONLY when `solverStatus` is `OPTIMAL` or `FEASIBLE`, roll back ALL `update_preferences` updates when `usedOrtoolsSolver && solverStatus === 'INFEASIBLE'`, and clear `sessionExcludedCourses` inside `DELETE /api/agent/messages` while leaving `lockedCourses` and permanent `excludedCourses` untouched.
- **FR-006**: `PreferencesModal.tsx` MUST display removable chips for `lockedCourses` and permanent `excludedCourses`, while preserving `sessionExcludedCourses` silently in `handleSubmit`.

### Key Entities

- **`UserPreferences` (`users.preferences` JSON)**: Holds `lockedCourses?: string[]`, `sessionExcludedCourses?: string[]`, `excludedCourses?: string[]`, alongside `targetCredits`, `desiredGeCount`, `preferredTimeGapMinutes`, etc.
- **`UpdatePreferencesOutput` (Tool JSON)**: `{ status, action: "UPDATE_PREFERENCES", updates, clearedSessionExcludedCourses? }`.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: All 7 acceptance scenarios in `docs/tasks/sprint-4/US-2-T-2.md` pass deterministically via unit/integration tests across `shared`, `client`, `server`, and `agent_service`.
- **SC-002**: `get_inspection_tools()` contains `update_preferences` and `solve_schedule_tool` and excludes `create_class_event` and `delete_class_event`.
- **SC-003**: `INFEASIBLE` turns leave `users.preferences`, `user_schedule`, and `user_calendar_events` byte-for-byte unchanged relative to prior committed DB state.
- **SC-004**: `ruff check`, `ruff format --check`, `mypy`, `pytest --cov-fail-under=70`, `npm run typecheck`, `shared`/`client`/`server` Vitest suites all pass with zero failures.
