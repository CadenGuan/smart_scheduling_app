---

description: "Task list for US-2-T-2: Deterministic Schedule Modification & Regeneration Pipeline"
---

# Tasks: Deterministic Schedule Modification & Regeneration Pipeline (`US-2-T-2`)

**Input**: Design documents from `/specs/007-schedule-modification-pipeline/`  
**Prerequisites**: [plan.md](file:///Users/mac/Documents/Caden/UCSC/Fall2026/CSE115/smart-scheduling/smart_scheduling_app/specs/007-schedule-modification-pipeline/plan.md), [spec.md](file:///Users/mac/Documents/Caden/UCSC/Fall2026/CSE115/smart-scheduling/smart_scheduling_app/specs/007-schedule-modification-pipeline/spec.md), [research.md](file:///Users/mac/Documents/Caden/UCSC/Fall2026/CSE115/smart-scheduling/smart_scheduling_app/specs/007-schedule-modification-pipeline/research.md), [data-model.md](file:///Users/mac/Documents/Caden/UCSC/Fall2026/CSE115/smart-scheduling/smart_scheduling_app/specs/007-schedule-modification-pipeline/data-model.md), [regeneration-pipeline.md](file:///Users/mac/Documents/Caden/UCSC/Fall2026/CSE115/smart-scheduling/smart_scheduling_app/specs/007-schedule-modification-pipeline/contracts/regeneration-pipeline.md), [quickstart.md](file:///Users/mac/Documents/Caden/UCSC/Fall2026/CSE115/smart-scheduling/smart_scheduling_app/specs/007-schedule-modification-pipeline/quickstart.md)

**Tests**: Explicitly requested by `SC-001`–`SC-004`, Scenarios 1–7 in `docs/tasks/sprint-4/US-2-T-2.md`, and `quickstart.md`. Follow TDD within each story phase.

**Organization**: Tasks are grouped by user story (`US1`, `US2`, `US3`) to enable independent implementation and verification of each increment.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies on incomplete tasks)
- **[Story]**: User story label (`US1`, `US2`, `US3`) for User Story phases only
- Exact file paths included in every task

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Verify baseline catalog concurrent-enrollment data and shared TypeScript schema build readiness

- [X] T001 Verify `agent_service/data/academic_catalog.db` has `"CSE 12. Concurrent enrollment in CSE 100L is required."` on `CSE 100` lecture rows and confirm baseline `npm run build --workspace=shared` completes cleanly in `package.json`
- [X] T002 [P] Fix `set_tool_context(student, preferences, schedule)` 3-argument call signature in `agent_service/tests/test_agent_api.py` (line 1010) so existing Python test suite baseline is valid before story edits

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Extend shared Zod schema and Express context assembly with all three Desired State course lists (`lockedCourses`, `sessionExcludedCourses`, `excludedCourses`) before story work begins

**⚠️ CRITICAL**: Must complete and rebuild `shared` before `US1`, `US2`, or `US3` implementation/testing

- [X] T003 Add optional course-code arrays `lockedCourses`, `sessionExcludedCourses`, and `excludedCourses` in `UserPreferencesSchema` using a shared Zod helper (`z.string().trim().min(1).transform(...)` normalizing whitespace/case and deduplicating items) inside `shared/src/user.schema.ts`, then run `npm run build --workspace=shared`
- [X] T004 [P] Add unit tests validating `lockedCourses`, `sessionExcludedCourses`, and `excludedCourses` (accepting empty arrays, normalizing `"cse  30"` -> `"CSE 30"` with deduplication, and rejecting blank strings) in `shared/tests/user.schema.test.ts`
- [X] T005 [P] Update `AssembledContext['preferences']` interface and `assembleContext(userId)` extraction so `lockedCourses`, `sessionExcludedCourses`, and `excludedCourses` are forwarded from `users.preferences` to Django in `server/src/services/context.service.ts`

**Checkpoint**: Foundation ready — `shared/dist` updated and Express forwards all three Desired State lists to Python

---

## Phase 3: User Story 1 - Desired State (`lockedCourses`, `sessionExcludedCourses`, `excludedCourses`) & Reconciliation (Priority: P1) 🎯 MVP

**Goal**: Maintain `lockedCourses` (mandatory), `sessionExcludedCourses` (temporary replacement/drop), and permanent `excludedCourses` ("never want to take") with latest-intent cross-list reconciliation and deterministic reset behavior on `"Generate a new schedule"` and **Clear Chat**.

**Independent Test**: Exercise `update_preferences` across add, replace, never-take, re-request, `clear_session_excluded_courses=True`, and `clear_locked_courses=True`; test `DELETE /api/agent/messages` clearing only `sessionExcludedCourses` in `server/tests/agentInterruptAndSolver.test.ts`.

### Tests for User Story 1

> **NOTE: Write these tests FIRST, verify they FAIL before implementation**

- [X] T006 [P] [US1] Add unit tests for `add_session_excluded_courses`, `remove_session_excluded_courses`, `clear_session_excluded_courses` (returning `clearedSessionExcludedCourses`), `add_excluded_courses`, `remove_excluded_courses`, `clear_locked_courses`, and latest-intent cross-list reconciliation (locking removes from both exclusion lists; excluding removes from `lockedCourses`) in `agent_service/tests/test_agent_api.py`
- [X] T007 [P] [US1] Add Supertest integration test verifying `DELETE /api/agent/messages` resets `sessionExcludedCourses` to `[]` while preserving `lockedCourses` and permanent `excludedCourses` in `server/tests/agentInterruptAndSolver.test.ts`

### Implementation for User Story 1

- [X] T008 [US1] Extend `_apply_preference_updates` and `update_preferences` (plus `update_schedule_preferences` shared helper) with `clear_locked_courses`, `session_excluded_courses`, `add_session_excluded_courses`, `remove_session_excluded_courses`, `clear_session_excluded_courses`, `excluded_courses`, `add_excluded_courses`, and `remove_excluded_courses`, enforcing normalized deduplication, latest-intent cross-list reconciliation, and returning `clearedSessionExcludedCourses` when non-empty session exclusions are cleared in `agent_service/agent/tools.py`
- [X] T009 [P] [US1] Update `DELETE /api/agent/messages` handler to reset `sessionExcludedCourses: []` inside `users.preferences` JSON (preserving `lockedCourses`, permanent `excludedCourses`, and all other preferences) in `server/src/routes/agent.routes.ts`

**Checkpoint**: User Story 1 passes `test_agent_api.py` Desired State tests and `agentInterruptAndSolver.test.ts` Clear Chat reset tests independently.

---

## Phase 4: User Story 2 - Solver-Only Regeneration Pipeline & Atomic DB Persistence (Priority: P1)

**Goal**: Route every schedule modification strictly through `update_preferences` + `solve_schedule_tool` (Pure Desired State), remove `create_class_event` / `delete_class_event` from active LLM tools, enforce `excludedCourses` banning + `<= targetCredits` cap + concurrent lab DAG rules in CP-SAT, and roll back **all** turn preference edits whenever `solve_schedule_tool` ends `INFEASIBLE`.

**Independent Test**: Verify `get_inspection_tools()` excludes `create_class_event` and `delete_class_event`, verify Scenarios 1–7 in `test_schedule_solver.py` and `test_agent_api.py` (including Scenario 4 re-inclusion notice and concurrent `CSE 100` + `CSE 100L`), and verify full turn rollback on `INFEASIBLE` in `server/tests/agentInterruptAndSolver.test.ts`.

### Tests for User Story 2

> **NOTE: Write these tests FIRST, verify they FAIL before implementation**

- [X] T010 [P] [US2] Update tool-registry test lines 97–98 to assert `create_class_event` and `delete_class_event` are NOT in `get_inspection_tools()` while `update_preferences` and `solve_schedule_tool` remain present in `agent_service/tests/test_schedule_tools.py`
- [X] T011 [P] [US2] Add unit tests covering `excludedCourses` filtering/banning, Pure Desired State regeneration (Scenario 3 replace without specific course; Scenario 4 fresh generation returning unbanned course alongside retained lock), conflicting `requiredCourses ∩ excludedCourses` diagnostics, `<= targetCredits` ceiling (Scenario 6), and concurrent `CSE 100` + `CSE 100L` (Scenarios 2 & 7) in `agent_service/tests/test_schedule_solver.py`
- [X] T012 [US2] Add unit tests verifying `solve_schedule_tool` merges `sessionExcludedCourses ∪ excludedCourses` into `chat_context["excludedCourses"]` and `build_system_prompt` renders Locked / Session Excluded / Permanent Excluded sections plus explicit phrase triggers (`"Generate a new schedule"` -> `clear_session_excluded_courses=True` retaining `lockedCourses` + re-inclusion notice; `"unlock all"` / `"reset all locks"` -> `clear_locked_courses=True`, `"Replace A with B"`, `"Replace A with another course"`, `"I never want to take A"`) in `agent_service/tests/test_agent_api.py`
- [X] T013 [P] [US2] Add integration test verifying that when `usedOrtoolsSolver && solverStatus === 'INFEASIBLE'`, **all** `update_preferences` updates from that turn (`lockedCourses`, `sessionExcludedCourses`, `excludedCourses`, `targetCredits`) roll back cleanly and `user_schedule`/`user_calendar_events` remain unchanged in `server/tests/agentInterruptAndSolver.test.ts`

### Implementation for User Story 2

- [X] T014 [US2] Enforce `excludedCourses` normalization and banning (`sec_vars[idx] == 0` / filtered candidate pool) plus explicit `requiredCourses ∩ excludedCourses` conflict message in `_diagnose_infeasibility_reason` and `solve_schedule` inside `agent_service/agent/schedule_solver.py`
- [X] T015 [US2] Update `solve_schedule_tool` to pass merged `_normalize_course_codes(list(prefs.get("sessionExcludedCourses") or []) + list(prefs.get("excludedCourses") or []))` into `chat_context["excludedCourses"]`, and remove `create_class_event` and `delete_class_event` from `get_inspection_tools()` in `agent_service/agent/tools.py`
- [X] T016 [P] [US2] Update `build_system_prompt` to display **Locked Courses**, **Session Excluded Courses**, and **Permanent Excluded Courses**, and specify exact Golden Rule mappings (`"Generate a new schedule"` -> `clear_session_excluded_courses=True` retaining `lockedCourses` and warning if any `clearedSessionExcludedCourses` course reappears; `"unlock all courses"` / `"reset all locks"` -> `clear_session_excluded_courses=True, clear_locked_courses=True`; `"Replace A with another course"` / `"Remove A"` -> `add_session_excluded_courses`; `"I never want to take A"` -> `add_excluded_courses`) in `agent_service/agent_api/prompt_builder.py`
- [X] T017 [US2] Update step 3.5 in `POST /api/agent/chat` so that when `usedOrtoolsSolver && solverStatus === 'INFEASIBLE'`, **all** `output.updates` from `update_preferences` / `update_schedule_preferences` calls in that turn are skipped/rolled back (keeping previous `users.preferences`, `user_schedule`, and `user_calendar_events` byte-identical, while preserving multi-call single-turn recovery via `lastSuccessfulSolver`) in `server/src/routes/agent.routes.ts`

**Checkpoint**: User Stories 1 and 2 work end-to-end across Python solver/tools/prompts and Express persistence with full Scenarios 1–7 guarantees.

---

## Phase 5: User Story 3 - Pinned & Never-Take Course Management in `PreferencesModal` (Priority: P2)

**Goal**: Display removable chips in **Edit Preferences** for `lockedCourses` (**Pinned Courses**) and permanent `excludedCourses` (**Never Take Courses**) so students can unpin or un-exclude courses visually, while silently preserving `sessionExcludedCourses` on Save.

**Independent Test**: Render `PreferencesModal` with `lockedCourses`, `excludedCourses`, and `sessionExcludedCourses`; click remove buttons (`aria-label="Remove pinned course ..."` / `"Remove excluded course ..."`) and verify `onSave` payload passes updated arrays + intact `sessionExcludedCourses` through `UserPreferencesSchema.safeParse`.

### Tests for User Story 3

> **NOTE: Write these tests FIRST, verify they FAIL before implementation**

- [X] T018 [P] [US3] Add component tests verifying removable chips render for `lockedCourses` (**Pinned Courses**) and permanent `excludedCourses` (**Never Take Courses**), chip removal updates state cleanly (`[]` allowed), and `sessionExcludedCourses` is omitted from visible UI yet preserved verbatim in `onSave` payload in `client/tests/preferencesModal.test.ts`
- [X] T018b [P] [US3] Add Supertest check verifying `PUT /api/users/:id` and `PUT /api/users/:id/preferences` persist explicit empty `lockedCourses: []` / `excludedCourses: []` arrays while keeping `sessionExcludedCourses` intact in `server/tests/agentInterruptAndSolver.test.ts`

### Implementation for User Story 3

- [X] T019 [US3] Sync `lockedCourses` and `excludedCourses` arrays into `PreferencesModalState`, render removable chip sections (**Pinned Courses** and **Never Take Courses** with empty-state text when `[]`), and update `handleSubmit` to include `lockedCourses`, `excludedCourses`, and silently preserved `this.props.user?.preferences?.sessionExcludedCourses` in `preferencesPayload` inside `client/src/components/layout/PreferencesModal.tsx`
- [X] T019b [US3] Verify `coerceGePreferences` / profile updates in `server/src/routes/users.routes.ts` preserve explicit `[]` values for `lockedCourses`, `excludedCourses`, and `sessionExcludedCourses` without stripping empty arrays

**Checkpoint**: All 3 user stories are complete and independently verified.

---

## Phase 6: Polish & Cross-Cutting Verification

**Purpose**: Full formatting, static analysis, typechecking, build, and test suite verification across all workspaces

- [X] T020 Rebuild `shared` (`npm run build --workspace=shared`) and run `npm run typecheck`, `npm test --workspace=shared`, and `npm test --workspace=client`
- [X] T021 [P] Format and verify Python quality gates: `agent_service/.venv/bin/ruff format agent_service/agent agent_service/agent_api agent_service/tests`, `npm run lint:agent`, `agent_service/.venv/bin/ruff format --check agent_service/agent agent_service/agent_api agent_service/tests`, `npm run typecheck:agent`, and `npm run test:coverage:agent` (ensuring coverage >= 70% and 0 failures)
- [ ] T022 Run Express integration suite `npx vitest run --root server --exclude tests/agent.test.ts` and walk through `specs/007-schedule-modification-pipeline/quickstart.md` scenarios to confirm every AC passes cleanly

---

## Dependencies & Execution Order

### Phase Dependencies

- **Phase 1 (Setup)**: Starts immediately (`T001`, `T002` parallel)
- **Phase 2 (Foundational)**: Depends on Phase 1; `T003` (`shared` schema + build) blocks `T004` and `T005` cleanly (`T004`, `T005` run in parallel after `T003`)
- **Phase 3 (US1 - P1 MVP)**: Depends on Phase 2 (`T006` + `T007` test-first -> `T008` + `T009` parallel implementation)
- **Phase 4 (US2 - P1)**: Depends on Phase 2 + `T008` (`tools.py` state foundation); `T010`–`T013` run in parallel, then `T014`–`T017`
- **Phase 5 (US3 - P2)**: Depends on Phase 2 (`T003` built schema); independent of Phases 3 & 4 (`T018` -> `T019`)
- **Phase 6 (Polish)**: Runs after Phases 3, 4, and 5 finish

### User Story Dependencies

- **US1 (P1)**: Core Desired State & Clear Chat lifecycle — standalone MVP increment
- **US2 (P1)**: Solver enforcement, tool isolation, prompt rules, full `INFEASIBLE` turn rollback — integrates with `T008`
- **US3 (P2)**: UI chips in `PreferencesModal.tsx` — depends only on `T003` (`UserPreferencesSchema`) and can be developed in parallel with US1/US2

### Parallel Opportunities

- `T001` & `T002` (Setup)
- `T004` & `T005` (after `T003`)
- `T006` & `T007` (US1 tests), then `T008` & `T009` (Python tools vs Express routes)
- `T010`, `T011`, `T012`, `T013` (run `US1` `T006`/`T007` before `US2` `T012`/`T013` since they share `test_agent_api.py` and `agentInterruptAndSolver.test.ts`)
- `T016` (`prompt_builder.py`) & `T017` (`agent.routes.ts`) parallel with `T014`/`T015`
- `T018` + `T018b` -> `T019` + `T019b` (`client` UI + `users.routes.ts`) in parallel with US1/US2 backend/agent work

---

## Parallel Example: User Story 2

```bash
# Run US2 tests first across separate files in parallel:
Task: "T010 [P] [US2] Update tool-registry assertions in agent_service/tests/test_schedule_tools.py"
Task: "T011 [P] [US2] Add solver exclusion/credit/concurrent tests in agent_service/tests/test_schedule_solver.py"
Task: "T013 [P] [US2] Add full INFEASIBLE turn rollback integration test in server/tests/agentInterruptAndSolver.test.ts"

# Implement across distinct services in parallel:
Task: "T014 [US2] Enforce excludedCourses banning & diagnostics in agent_service/agent/schedule_solver.py"
Task: "T016 [P] [US2] Update Golden System Prompt & state display in agent_service/agent_api/prompt_builder.py"
Task: "T017 [US2] Implement full turn preference rollback on INFEASIBLE in server/src/routes/agent.routes.ts"
```

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Complete Phase 1 + Phase 2 (`shared/src/user.schema.ts` built + `context.service.ts`).
2. Complete Phase 3 (`US1`: Desired State lists, reconciliation, and Clear Chat `sessionExcludedCourses` reset).
3. Validate `shared` + `agent_service` (`test_agent_api.py`) + `server` (`DELETE /api/agent/messages`) before expanding.

### Incremental Delivery

1. Setup + Foundational (`T001`–`T005`) -> Shared contract & context pipeline ready.
2. US1 (`T006`–`T009`) -> Desired State & lifecycle verified.
3. US2 (`T010`–`T017`) -> Solver-only pipeline, tool isolation, Golden prompt, full rollback verified.
4. US3 (`T018`–`T019`) -> UI chips & silent session exclusion preservation verified.
5. Polish (`T020`–`T022`) -> All workspace typechecks, linters, coverage, and quickstart gates green.
