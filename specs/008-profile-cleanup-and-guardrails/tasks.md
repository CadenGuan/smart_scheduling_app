---

description: "Task list for 008: Post-Completed-Courses Rebuild, DB-Only Suggestions, Remove Minor & Live Pinned Sync"
---

# Tasks: Post-Completed-Courses Rebuild, DB-Only Suggestions, Remove Minor & Live Pinned Sync

**Input**: Design documents from `/specs/008-profile-cleanup-and-guardrails/`  
**Prerequisites**: [plan.md](file:///Users/mac/Documents/Caden/UCSC/Fall2026/CSE115/smart-scheduling/smart_scheduling_app/specs/008-profile-cleanup-and-guardrails/plan.md), [spec.md](file:///Users/mac/Documents/Caden/UCSC/Fall2026/CSE115/smart-scheduling/smart_scheduling_app/specs/008-profile-cleanup-and-guardrails/spec.md), [research.md](file:///Users/mac/Documents/Caden/UCSC/Fall2026/CSE115/smart-scheduling/smart_scheduling_app/specs/008-profile-cleanup-and-guardrails/research.md), [data-model.md](file:///Users/mac/Documents/Caden/UCSC/Fall2026/CSE115/smart-scheduling/smart_scheduling_app/specs/008-profile-cleanup-and-guardrails/data-model.md), [sync-and-guardrails.md](file:///Users/mac/Documents/Caden/UCSC/Fall2026/CSE115/smart-scheduling/smart_scheduling_app/specs/008-profile-cleanup-and-guardrails/contracts/sync-and-guardrails.md), [quickstart.md](file:///Users/mac/Documents/Caden/UCSC/Fall2026/CSE115/smart-scheduling/smart_scheduling_app/specs/008-profile-cleanup-and-guardrails/quickstart.md)

**Tests**: Explicitly requested by `SC-001`–`SC-004` and `quickstart.md`. Follow TDD within each story phase.

**Organization**: Tasks are grouped by user story (`US1`, `US2`, `US3`, `US4`) so each increment can be built and verified cleanly.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies on incomplete tasks)
- **[Story]**: User story label (`US1`, `US2`, `US3`, `US4`) for User Story phases only
- Exact file paths included in every task

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Confirm shared TypeScript baseline and existing catalog SQLite readiness before schema/contract updates

- [X] T001 Verify `agent_service/data/academic_catalog.db` `courses` table contains `LECTURE` offerings and run `npm run build --workspace=shared` baseline check in `package.json`

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Update shared Zod contracts (`SchedulePivotChangeSchema`, `AgentChatResponseSchema`, `ClearChatResponseSchema`) so Express and React share exact pivot and `updatedPreferences` types

**⚠️ CRITICAL**: Rebuild `shared` before starting `US1` or `US2` server/client tasks

- [X] T002 Expand `SchedulePivotChangeSchema.shape.field` to `z.enum(['major', 'standing', 'targetTerm', 'targetCredits', 'majorRequirementsTaken'])` and add `updatedPreferences: UserPreferencesSchema.optional()` inside `AgentChatResponseSchema.shape.data` and `ClearChatResponseSchema.shape.data` in `shared/src/agent.schema.ts`, then run `npm run build --workspace=shared`
- [X] T003 [P] Add unit tests validating `SchedulePivotChangeSchema` (`'majorRequirementsTaken'`) and optional `updatedPreferences` in `AgentChatResponseSchema` and `ClearChatResponseSchema` in `shared/tests/agent.schema.test.ts`

**Checkpoint**: Shared contracts compiled into `shared/dist` and ready for `server` and `client`

---

## Phase 3: User Story 1 - Auto-Regenerate Schedule After Updating Completed Courses in Edit Preferences (Priority: P1) 🎯 MVP

**Goal**: Updating `majorRequirementsTaken` in Edit Preferences clears the stale schedule as a macro pivot (pruning newly completed courses from `lockedCourses`) and triggers `AgentWorkspace.requestScheduleRebuild` automatically, while unchanged or reordered sets leave the calendar intact.

**Independent Test**: Save changed vs. order-identical `majorRequirementsTaken` via `PUT /api/users/:id` and `DashboardPage.handleSavePreferences`; assert `schedulePivot.isMacroPivot`, `lockedCourses` pruning, and `requestScheduleRebuild` trigger.

### Tests for User Story 1

> **NOTE: Write these tests FIRST, ensure they FAIL before implementation**

- [X] T004 [P] [US1] Add integration tests verifying `PUT /api/users/:id` detects normalized `majorRequirementsTaken` additions/removals as `isMacroPivot: true` (`field: 'majorRequirementsTaken'`), ignores reordered identical arrays, clears stale `user_schedule`, and prunes newly completed courses from `lockedCourses` in `server/tests/preferences.contract.test.ts`
- [X] T005 [P] [US1] Add component integration test verifying `DashboardPage.handleSavePreferences` calls `AgentWorkspace.requestScheduleRebuild` when `schedulePivot.changes` contains `majorRequirementsTaken` and `buildRebuildPrompt` formats `'completed courses'` cleanly in `client/tests/dashboardIntegration.test.ts` and `client/tests/agentWorkspace.test.ts`

### Implementation for User Story 1

- [X] T006 [US1] Extend `CalendarService.handleMacroHardPivot` to accept `newMajorRequirementsTaken?: string[]`, perform order-insensitive normalized set equality against `user.major_requirements_taken`, push `{ field: 'majorRequirementsTaken', from, to }` on difference, and clear stale calendar/schedule rows in `server/src/services/calendar.service.ts`
- [X] T007 [US1] Extend `FIELD_LABELS` and `PreferenceSyncService.applyChange` to forward `newMajorRequirementsTaken?: string[]` with label `'completed courses'` in `server/src/services/preferenceSync.service.ts`
- [X] T008 [US1] Update `PUT /api/users/:id` to capture `prevUser`, prune any normalized completed course out of `coercedPrefs.lockedCourses` (or stored `user.preferences.lockedCourses`), persist `userQueries.updateUserProfile(...)` before `PreferenceSyncService.applyChange(userId, prevUser, ...)` so mock `getPreview` reads updated `major_requirements_taken` and pruned `lockedCourses`, and pass `normalizedCourses` to `PreferenceSyncService.applyChange` in `server/src/routes/users.routes.ts`
- [X] T009 [P] [US1] Add `majorRequirementsTaken: 'completed courses'` to `PIVOT_FIELD_LABELS` in `client/src/components/dashboard/AgentWorkspace.tsx`

**Checkpoint**: Completed-course updates in Edit Preferences automatically trigger clean schedule regeneration without leaving completed courses stuck in `lockedCourses`.

---

## Phase 4: User Story 2 - Live Pinned-Course Sync for Additive Chat Prompts (`"I want to take CSE 107 too"`) (Priority: P1)

**Goal**: Follow-up additive course prompts (`"I want to take CSE 107 too"` after `"generate me a schedule with cse 101"`) cumulatively append to `lockedCourses` in DB (`add_locked_courses`), return `updatedPreferences` from Express chat endpoints, and immediately sync `DashboardPage` / `useAuthStore` so **Edit Preferences -> Pinned Courses** reflects every pin without reloading.

**Independent Test**: Execute sequential mocked/unit chat turns (`"generate me a schedule with cse 101"` then `"I want to take CSE 107 too"`), inspect `POST /api/agent/chat` `data.updatedPreferences.lockedCourses`, and verify `DashboardPage` updates `user.preferences` passed to `PreferencesModal`.

### Tests for User Story 2

> **NOTE: Write these tests FIRST, ensure they FAIL before implementation**

- [X] T010 [P] [US2] Add unit test verifying additive prompt `"I want to take CSE 107 too"` (and feasible `solve_schedule_tool(required_courses=...)` turns) appends `"CSE 107"` to existing `lockedCourses: ["CSE 101"]` via `update_preferences(add_locked_courses=...)` rather than overwriting or skipping persistence in `agent_service/tests/test_agent_api.py`
- [X] T011 [P] [US2] Add Supertest assertions confirming `POST /api/agent/chat` and `DELETE /api/agent/messages` return `data.updatedPreferences` reflecting committed/rolled-back DB `users.preferences` in `server/tests/agentInterruptAndSolver.test.ts`
- [X] T012 [P] [US2] Add client tests verifying `AgentWorkspace` invokes `onPreferencesUpdated` from `sendMessage` and `clearMessages`, and `DashboardPage.handlePreferencesUpdated` updates `state.user` + `useAuthStore` so `PreferencesModal` sees updated `lockedCourses` immediately in `client/tests/agentWorkspace.test.ts` and `client/tests/dashboardIntegration.test.ts`

### Implementation for User Story 2

- [X] T013 [P] [US2] Return `updatedPreferences` parsed from committed `users.preferences` inside both `POST /api/agent/chat` and `DELETE /api/agent/messages` responses in `server/src/routes/agent.routes.ts`
- [X] T014 [P] [US2] Reinforce prompt rules and `update_preferences` docstring to require `add_locked_courses=[...]` (never overwriting with `locked_courses=[...]`) on additive prompts like `"I want to take CSE 107 too"` or `"generate me a schedule with CSE 101"` in `agent_service/agent_api/prompt_builder.py` and `agent_service/agent/tools.py`
- [X] T015 [US2] Sync explicitly requested course codes (`is_course_requested_or_pinned` or feasible `solve_schedule_tool` `required_courses` args) additively via `update_preferences(add_locked_courses=...)` inside the live LLM loop (`agent.py:L376-L485` only, excluding GE Interrupt Turn 2) while skipping any course touched by `remove_locked_courses`, `add_session_excluded_courses`, `add_excluded_courses`, `clear_locked_courses`, or existing session/permanent exclusions in `agent_service/agent/agent.py`
- [X] T016 [US2] Add `onPreferencesUpdated` callback prop/wiring in `client/src/components/dashboard/AgentWorkspace.tsx` and implement `handlePreferencesUpdated` updating `state.user` + `useAuthStore` (with `UserService.getProfile` fallback if needed) in `client/src/pages/DashboardPage.tsx`

**Checkpoint**: Additive chat course locks persist cumulatively and appear immediately inside **Edit Preferences -> Pinned Courses** with zero page refresh.

---

## Phase 5: User Story 3 - Enforce Strictly Database-Backed Course Suggestions (`academic_catalog.db`) (Priority: P1)

**Goal**: Guarantee all courses suggested, listed, or proposed by the agent come strictly from `academic_catalog.db` (`courses` table `LECTURE` offerings), blocking `data/courses.json` fallback when catalog DB is populated and adding an automatic self-correction guard in `agent.py`.

**Independent Test**: Test `get_offered_course_codes()` query accuracy, verify `search_course_catalog` returns `[]` rather than `data/courses.json` when catalog DB is populated, and test `agent.py` re-prompting LLM prose suggesting unoffered courses while allowing explicit user-requested unoffered course explanations (`"CSE 999"`).

### Tests for User Story 3

> **NOTE: Write these tests FIRST, ensure they FAIL before implementation**

- [X] T017 [P] [US3] Add unit tests for `get_offered_course_codes(db_path=None)` returning normalized uppercase single-spaced `LECTURE` course codes from SQLite in `agent_service/tests/test_catalog_dao.py`
- [X] T018 [US3] Add unit tests verifying `search_course_catalog` returns `[]` without falling back to `data/courses.json` when `academic_catalog.db` has rows, DAG/degree tools mark unoffered courses cleanly, and `agent.py` triggers corrective retry when mocked live LLM prose suggests a non-DB course (while allowing `"CSE 999"` error explanations when the user asked about `"CSE 999"`) in `agent_service/tests/test_agent_api.py`

### Implementation for User Story 3

- [X] T019 [P] [US3] Add `get_offered_course_codes(db_path: Optional[str] = None) -> set[str]` (`SELECT DISTINCT UPPER(TRIM(course_code)) FROM courses WHERE section_type = 'LECTURE'`) in `agent_service/agent/catalog_dao.py`
- [X] T020 [US3] Remove the `if not clean_term or "winter" in clean_term:` gate in `search_course_catalog` so all terms query `academic_catalog.db` exclusively whenever `search_courses_in_catalog(limit=1)` is non-empty (treating `term` strictly as event metadata label, never falling back to `data/courses.json`), and annotate unoffered codes returned by `query_degree_requirements` / `audit_degree_progress_tool` / `find_prerequisite_path` in `agent_service/agent/tools.py`
- [X] T021 [US3] Strengthen prompt DB-only rule in `agent_service/agent_api/prompt_builder.py` and add post-LLM response validation + 1 corrective retry pass against `get_offered_course_codes()` (plus replacing `get_course_catalog()` fallback scan with DB-offered rows and filtering unoffered items out of `proposed_courses`) in `agent_service/agent/agent.py`

**Checkpoint**: Agent cannot recommend or surface courses absent from `academic_catalog.db`.

---

## Phase 6: User Story 4 - Remove `minor` Field Across UI, Schemas, APIs, and Agent Context (Priority: P2)

**Goal**: Completely remove `minor` from UI (`OnboardingPage`, `PreferencesModal`), `shared` Zod schemas (`UserProfileSchema`, `UpdateUserProfileSchema`, `OnboardingStep1Schema`), `server` APIs/services/queries (`users.routes.ts`, `auth.service.ts`, `progress.service.ts`, `context.service.ts`, `userQueries.ts`), and `agent_service` (`prompt_builder.py`, `tools.py`, `mock_agent.py`), while leaving the legacy SQLite `users.minor` column nullable and unused in `server/src/db/schema.sql`.

**Independent Test**: Render `OnboardingPage` and `PreferencesModal` without `Minor` input; run `shared`, `client`, `server`, and `agent_service` tests confirming no `minor` field exists in serialized DTOs, prompts, or `inspect_student_profile`.

### Tests for User Story 4

> **NOTE: Write these tests FIRST, ensure they FAIL before implementation**

- [X] T022 [P] [US4] Update schema/component/API/agent tests to remove `minor` expectations and assert `OnboardingPage`, `PreferencesModal`, `UserProfileSchema`, `build_system_prompt`, and `inspect_student_profile` omit `minor` in `shared/tests/user.schema.test.ts`, `client/tests/preferencesModal.test.ts`, `client/tests/agentWorkspace.test.ts`, `client/tests/dashboardIntegration.test.ts`, `server/tests/preferences.contract.test.ts`, and `agent_service/tests/test_agent_api.py`

### Implementation for User Story 4

- [X] T023 [P] [US4] Remove `minor` from `UserProfileSchema` / `UpdateUserProfileSchema` in `shared/src/user.schema.ts` and `OnboardingStep1Schema` in `shared/src/onboarding.schema.ts`, then run `npm run build --workspace=shared`
- [X] T024 [P] [US4] Remove `minor` state, `<input>`, and save payload fields from `client/src/components/layout/PreferencesModal.tsx` and `client/src/pages/OnboardingPage.tsx` (preserving removable **Pinned Courses** chips and keeping **Never Take Courses** UI omitted while silently preserving `excludedCourses`/`sessionExcludedCourses` on Save)
- [X] T025 [P] [US4] Remove `minor` handling from `server/src/db/queries/userQueries.ts`, `server/src/routes/users.routes.ts`, `server/src/services/auth.service.ts`, `server/src/services/progress.service.ts`, and `server/src/services/context.service.ts` (keeping nullable `minor TEXT` column in `server/src/db/schema.sql` untouched for local DB backward compatibility)
- [X] T026 [P] [US4] Remove `minor` from `inspect_student_profile` in `agent_service/agent/tools.py`, `build_system_prompt` in `agent_service/agent_api/prompt_builder.py`, and minor copy in `agent_service/agent/mock_agent.py`

**Checkpoint**: Zero active `minor` fields in UI, Zod contracts, server APIs, or agent context.

---

## Phase 7: Polish & Cross-Cutting Verification

**Purpose**: Run full build, static analysis, typechecks, and multi-workspace test suites cleanly

- [X] T027 Rebuild `shared` (`npm run build --workspace=shared`) and run `npm run typecheck`, `npm test --workspace=shared`, and `npm test --workspace=client`
- [X] T028 [P] Run Python formatting, lint, static typecheck, and test coverage: `agent_service/.venv/bin/ruff format agent_service/agent agent_service/agent_api agent_service/tests`, `npm run lint:agent`, `agent_service/.venv/bin/ruff format --check agent_service/agent agent_service/agent_api agent_service/tests`, `npm run typecheck:agent`, and `npm run test:coverage:agent`
- [ ] T029 Run `npx vitest run --root server --exclude tests/agent.test.ts` (verify `tests/preferences.contract.test.ts` and `tests/agentInterruptAndSolver.test.ts` against `quickstart.md`)

---

## Dependencies & Execution Order

### Phase Dependencies

- **Phase 1 (Setup)**: Starts immediately (`T001`)
- **Phase 2 (Foundational)**: `T002` blocks `US1`/`US2` TS changes (`T003` runs in parallel after/with `T002`)
- **Phase 3 (`US1`) & Phase 4 (`US2`)**: Both P1, depend on `T002`; run `T004`/`T005` & `T010`–`T012` test-first, and run edits touching shared files (`users.routes.ts`, `AgentWorkspace.tsx`, `DashboardPage.tsx`, `test_agent_api.py`) sequentially
- **Phase 5 (`US3`)**: Independent of `US1`/`US2` (run after `T010` if sharing `test_agent_api.py` or `tools.py`/`agent.py`/`prompt_builder.py`)
- **Phase 6 (`US4`)**: Run `T022`–`T026` cleanly after Phases 3–5 finalize edits to shared files (`PreferencesModal.tsx`, `users.routes.ts`, `prompt_builder.py`, `tools.py`)
- **Phase 7 (Polish)**: Runs after all User Stories complete

### Parallel Opportunities

- Within `US1`: `T004` (`server`), `T005` (`client`) in parallel; `T009` parallel with `T006`–`T008`
- Within `US2`: `T010` (`agent_service`), `T011` (`server`), `T012` (`client`) in parallel; `T013` (`agent.routes.ts`) parallel with `T014`–`T016`
- Within `US3`: `T017` (`test_catalog_dao.py`) parallel with `T018`; `T019` (`catalog_dao.py`) independent
- Within `US4`: `T023` (`shared` -> rebuild), then `T024` (`client`), `T025` (`server`), `T026` (`agent_service`) in parallel

---

## Implementation Strategy

### Incremental Delivery Order

1. Complete `T001`–`T003` (`shared` build).
2. Execute `US1` (`T004`–`T009`: post-completed-courses macro pivot + `lockedCourses` pruning).
3. Execute `US2` (`T010`–`T016`: additive `"I want to take CSE 107 too"` sync + `updatedPreferences` return + live `DashboardPage` update).
4. Execute `US3` (`T017`–`T021`: `academic_catalog.db`-only suggestions + `agent.py` response guard).
5. Execute `US4` (`T022`–`T026`: strip `minor` cleanly across UI, Zod, APIs, prompts).
6. Run `T027`–`T029` full verification gates.
