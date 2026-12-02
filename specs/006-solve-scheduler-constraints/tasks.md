---

description: "Task list for US-2-T-1: Solve scheduler with degree classification scoring, DAG depth tiebreaking, GE preferences interrupt, and OR-Tools constraints"
---

# Tasks: Solve Scheduler with Degree Scoring, DAG Tiebreaking, GE Preferences & Constraints (`US-2-T-1`)

**Input**: Design documents from `/specs/006-solve-scheduler-constraints/`  
**Prerequisites**: `plan.md` (required), `spec.md` (required), `research.md`, `data-model.md`, `contracts/solver-and-interrupt.md`, `quickstart.md`

**Tests**: Explicitly requested by `FR-010`, `SC-001`–`SC-003`, and the 6 acceptance queries in `docs/tasks/sprint-4/US-2-T-1.md`. Follow TDD (write/fail test specs first within each story).

**Organization**: Tasks are grouped by user story (`US1`–`US4`) so each story is independently implementable and testable.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies on incomplete tasks)
- **[Story]**: Which user story this task belongs to (`US1`, `US2`, `US3`, `US4`)
- Exact repository-relative file paths included in every task

## Path Conventions

- **Shared Schemas**: `shared/src/`, `shared/tests/`
- **Frontend**: `client/src/`, `client/tests/`
- **Express Server**: `server/src/`, `server/tests/`
- **Python Agent & Solver**: `agent_service/agent/`, `agent_service/agent_api/`, `agent_service/data/`, `agent_service/tests/`

---

## Phase 1: Setup (Shared Infrastructure & Baseline Verification)

**Purpose**: Create feature branch workflow readiness and verify baseline test/lint/build pipelines across workspaces before edits

- [X] T001 Create and check out working branch `task/US-2-T-1` from clean `task/US-1-T-1` (preserving clean `academic_catalog.db` and `course_dag.json`) or verify clean working tree status
- [X] T002 [P] Verify baseline Python tooling (`pytest`, `ruff`, `mypy`, `ortools`, `chromadb`) via `npm run lint:agent` and `npm run test:coverage:agent`
- [X] T003 [P] Verify baseline TypeScript workspaces via `npm run build --workspace=shared && npm run typecheck`

---

## Phase 2: Foundational (Blocking Schema & Inter-Service Plumbing)

**Purpose**: Shared Zod preference fields and metadata/interrupt transport contracts required before UI, Express, and Agent stories run

**⚠️ CRITICAL**: Complete this phase before finalizing `US2`, `US3`, or `US4`

- [X] T004 Add `desiredGeCount` (`z.number().int().min(0).max(3).default(1)`) and `preferredTimeGapMinutes` (`z.number().int().min(0).max(120).nullable().optional()`) to `UserPreferencesSchema` in `shared/src/user.schema.ts` and `OnboardingQuestionnaireSchema` in `shared/src/onboarding.schema.ts`, then rebuild `shared` (`npm run build --workspace=shared`)
- [X] T005 [P] Update `CalendarService.handleMacroHardPivot()` / `PreferenceSyncService.applyChange()` in `server/src/services/calendar.service.ts` and `server/src/services/preferenceSync.service.ts` so edits to `desiredGeCount` or `preferredTimeGapMinutes` do NOT trigger a macro-pivot schedule clear
- [X] T006 [P] Extend `AssembledContext` in `server/src/services/context.service.ts` to extract `pendingInterrupt` (`{ kind: "GE_PREFERENCE", originalPrompt, desiredGeCount, remainingGes, createdAt } | null`) from the latest conversation message `metadata` JSON and expose `desiredGeCount` (defaulting legacy DB rows without the field to `geStatus.remaining.length === 0 ? 0 : 1`) / `preferredTimeGapMinutes` inside `context.preferences`
- [X] T007 Forward `pendingInterrupt` inside `AgentService.queryAgent()` request body and return full `result.data.metadata` (preserving `pendingInterrupt`) in `server/src/services/agent.service.ts` and accept/echo `pendingInterrupt` in `agent_service/agent_api/views.py` (`process_agent_query`)

**Checkpoint**: Shared schemas, non-pivot preference sync, and Express ↔ Django interrupt metadata transport compile and pass existing tests.

---

## Phase 3: User Story 1 - Degree Catalog Classification, Scoring & DAG Depth Tiebreaking (Priority: P1) 🎯 MVP

**Goal**: Parse UCSC `<div id="degree-req">` / `<h4 class="sc-RequiredCoursesHeading2">` degree sections into `agent_service/data/degree_course_groups.json` + ChromaDB chunks, assign tiered group scores (`1000/800/600/500/400/10`), and compute recursive terminal-to-prereq `calculate_dag_depth()` for strict within-tier tiebreaking.

**Independent Test**: Run `pytest` on `degree_scraper` + `dag_solver` tests against `agent_service/tests/fixtures/cs_bs.html`, verify `degree_course_groups.json` generation via `ingest_degrees`, verify `CSE 30` (depth 3) > `CSE 40` (depth 2) inside score tier `1000` while tiers never invert, and verify Microbiology B.S. `"Can I take STAT 5 instead of STAT 7/STAT 7L?"` ChromaDB query.

### Tests for User Story 1

> **NOTE: Write these tests FIRST and verify they FAIL before implementation**

- [X] T008 [P] [US1] Add unit tests for `extract_degree_course_groups()` (parsing `<div id="degree-req">` / `<h4 class="sc-RequiredCoursesHeading2">` + UCSC heading aliases, max group score assignment across multi-listed courses like `CSE 115B`, fallback `10`) and `load_degree_course_scores()` in `agent_service/tests/test_chroma_rag.py`
- [X] T009 [P] [US1] Add unit tests for `calculate_dag_depth()` (terminal-to-prereq recursive max depth, cycle safety, `CSE 30` > `CSE 40` within `1000` tier, strict dominance of `1000 > 800 > 600 > 500 > 400 > 10`) in `agent_service/tests/test_dag_solver.py`
- [X] T010 [P] [US1] Add test fixture and acceptance test for Microbiology B.S. ChromaDB query `"Can I take STAT 5 instead of STAT 7/STAT 7L?"` (AC4) via `query_degree_requirements` in `agent_service/tests/test_composite_queries.py`

### Implementation for User Story 1

- [X] T011 [US1] Implement `extract_degree_course_groups()`, UCSC heading alias mapping (`LOWER_DIVISION: 1000`, `UPPER_DIVISION: 800`, `COMPREHENSIVE: 600`, `DC: 500`, `ELECTIVES: 400`, `OTHER: 10`), and `load_degree_course_scores()` in `agent_service/agent/degree_scraper.py` (fixing `mypy` `str | AttributeValueList` warning cleanly while preserving existing chunking)
- [X] T012 [US1] Update `ingest_degrees` CLI in `agent_service/agent/management/commands/ingest_degrees.py` to write structured per-degree classifications and max scores to `agent_service/data/degree_course_groups.json` alongside ChromaDB `degree_requirements` upserts
- [X] T013 [P] [US1] Implement recursive `calculate_dag_depth(dag)` starting from terminal courses (no outgoing dependent edges) with cycle guard and memoization in `agent_service/agent/dag_solver.py`
- [X] T014 [US1] Generate tracked `agent_service/data/degree_course_groups.json` (and index degree chunks via `manage.py ingest_degrees` against live UCSC catalog or curated CS B.S. + Microbiology B.S. pages) and update `agent_service/tests/test_management_commands.py` to verify `degree_course_groups.json` output

**Checkpoint**: `degree_course_groups.json`, ChromaDB `degree_requirements`, and `calculate_dag_depth()` pass all US1 tests independently.

---

## Phase 4: User Story 2 - Edit Preferences GE Count Slider, Preferred Gap Input & Server Auto-Zero (Priority: P1)

**Goal**: Expose `desiredGeCount` (`0–3` slider, default `1`, auto-`0` when `geStatus.remaining` is empty) and `preferredTimeGapMinutes` (`0–120` slider + No Preference toggle) in `PreferencesModal.tsx` and coerce `desiredGeCount = 0` server-side whenever all GE categories are completed.

**Independent Test**: Run `npm test --workspace=shared`, `npm test --workspace=client`, and server preference route tests verifying schema validation bounds, UI rendering/auto-`0` locking when all 11 GEs completed, server auto-zero coercion in `users.routes.ts` / `progress.service.ts`, and non-destructive micro-save (existing schedule preserved).

### Tests for User Story 2

- [X] T015 [P] [US2] Add schema validation tests covering `desiredGeCount` (`0..3`, default `1`, rejects `<0` or `>3`) and `preferredTimeGapMinutes` (`0..120`, nullable/optional) in `shared/tests/user.schema.test.ts`
- [X] T016 [P] [US2] Add UI component tests for `desiredGeCount` slider (`default 1` when GEs remain, locked/coerced to `0` when `geStatus.remaining` is empty) and `preferredTimeGapMinutes` (`No Preference` toggle + `0–120` range) in `client/tests/preferencesModal.test.ts`
- [X] T017 [P] [US2] Add server Supertest tests verifying `desiredGeCount` auto-zero normalization when all 11 GEs are completed and confirming saving `desiredGeCount` / `preferredTimeGapMinutes` does not clear `user_schedule` in `server/tests/preferenceSync.test.ts`

### Implementation for User Story 2

- [X] T018 [US2] Add **"Desired GE Courses This Quarter"** range slider (`0–3`, default `1`, automatically displaying/clamping `0` and disabling edits when `remainingGEs.length === 0`) and **"Preferred Time Gap Between Classes"** (`No Preference` toggle + `0–120` min slider in `15`-min increments) to `client/src/components/layout/PreferencesModal.tsx`
- [X] T019 [P] [US2] Enforce server-side `desiredGeCount = 0` coercion whenever `normalizeGeStatus(ge_status).remaining.length === 0` in `server/src/routes/users.routes.ts` (`PUT /:id`, `PUT /:id/preferences`, `POST /:id/import`) and `server/src/services/progress.service.ts`

**Checkpoint**: Shared schemas, Preferences UI, and Express profile routes enforce `desiredGeCount` and `preferredTimeGapMinutes` end-to-end without macro-pivot schedule wipes.

---

## Phase 5: User Story 3 - OR-Tools CP-SAT Constraint Satisfaction & Conditional Persistence (Priority: P1)

**Goal**: Implement `US-2-T-1` OR-Tools CP-SAT constraints cleanly (time overlaps, busy + break blocks, `earliestStartTime`/`latestEndTime`/`preferredFreeDays`, credit cap, lecture-discussion pairing, prereq eligibility, `L`-lab co-reqs, strict `requiredCourses` failing `INFEASIBLE` on unoffered/conflicting requests, and sequential lexicographic passes over `ge_slots`, literal `1000/800/600/500/400/10` group scores, `geTopicScores`, `calculate_dag_depth()`, and consecutive same-day `|actual_gap - preferredTimeGapMinutes|` minimization), with Express saving schedules ONLY on `OPTIMAL`/`FEASIBLE`.

**Independent Test**: Run `test_schedule_solver.py` and server `agent` Supertest suite verifying AC1 (`"I want to take CSE 101"` offered vs unoffered), AC2 (conflicting required courses -> `INFEASIBLE` + existing schedule untouched), AC5 (unconstrained optimal schedule), and gap-deviation objective selection.

### Tests for User Story 3

- [X] T020 [P] [US3] Add CP-SAT unit & acceptance tests in `agent_service/tests/test_schedule_solver.py` covering: lexicographic priority order (`ge_slots` -> literal `1000/800/600/500/400/10` group scores -> `geTopicScores` -> `calculate_dag_depth()` tiebreaker -> consecutive same-day `|actual_gap - preferredGapMinutes|` minimization); AC1 `"CSE 101"` required offered vs unoffered `INFEASIBLE`; AC2 conflicting required courses `INFEASIBLE`; `earliestStartTime`/`latestEndTime`/`preferredFreeDays`/`breaksPreference` hard filtering; and `effective_ge_target` decrement when a required course covers a remaining GE
- [X] T021 [P] [US3] Create Express Supertest suite in `server/tests/agentInterruptAndSolver.test.ts` verifying `POST /api/agent/chat` does NOT overwrite `user_schedule` or `user_calendar_events` when `solve_schedule_tool` returns `INFEASIBLE` or empty `proposedCourses`, and DOES persist on `OPTIMAL`/`FEASIBLE`

### Implementation for User Story 3

- [X] T022 [US3] Refactor `solve_schedule()` in `agent_service/agent/schedule_solver.py` to: load literal `degree_course_groups.json` scores (`1000/800/600/500/400/10`) and `calculate_dag_depth()`; convert `GOOGLE_CALENDAR_BUSY` + `preferences.get("breaksPreference")` (`TimeWindow` objects) into fixed intervals and filter sections against `earliestStartTime`, `latestEndTime`, `preferredFreeDays`; enforce strict `sum == 1` for `requiredCourses` returning structured `INFEASIBLE` `reason` distinguishing unoffered in catalog vs. prerequisite-ineligible vs. time/credit conflict (never silently dropped); and run sequential lexicographic CP-SAT passes with pinning (`ge_slots` up to `effective_ge_target` -> literal group score total -> `geTopicScores` -> `calculate_dag_depth()` sum -> adjacent same-day `adj_{i,j,d}` gap deviation `|actual_gap - preferredGapMinutes|`)
- [X] T023 [P] [US3] Update `server/src/routes/agent.routes.ts` so `POST /api/agent/chat` only persists `proposedCourses` to `user_calendar_events` and `user_schedule` when `solve_schedule_tool` executed without `INFEASIBLE` status and returned non-empty `proposedCourses`
- [X] T024 [US3] Update `solve_schedule_tool()` in `agent_service/agent/tools.py` to forward `required_courses`, `desired_ge_count`, `preferred_gap_minutes`, `ge_topic_scores`, and `breaksPreference` / `remainingGEs` cleanly from preferences + conversation/chat overrides to `solve_schedule()`

**Checkpoint**: Pure CP-SAT solver enforces all `US-2-T-1` hard and soft constraints accurately and Express persistence never clobbers calendars on `INFEASIBLE`.

---

## Phase 6: User Story 4 - Stateless Metadata GE-Preference Interrupt & Description Search (Priority: P2)

**Goal**: Implement the two-turn stateless GE preference interrupt across `agent.py`, `tools.py`, `chroma_rag.py`, `prompt_builder.py`, and `agent.routes.ts`, supporting natural-language GE description search (`"Harry Potter"`), explicit course verification/GE quota adjustment (`"PHIL 10"`), `"no preference"` skip, and unrelated-question cancellation.

**Independent Test**: Run `agent_service/tests/test_ge_interrupt_and_rag.py` and `server/tests/agentInterruptAndSolver.test.ts` testing full turn-1 trigger (`desiredGeCount > 0`), turn-2 topic search (`"Harry Potter"` -> `ge IS NOT NULL` description lookup), turn-2 specific course (`"PHIL 10"` -> offered check + hard constraint + GE decrement), `"no preference"`, and unrelated follow-up cancellation.

### Tests for User Story 4

- [X] T025 [P] [US4] Add unit & integration tests in `agent_service/tests/test_ge_interrupt_and_rag.py` covering: interrupt trigger when `desiredGeCount > 0` and no GE/course preference stated (skipped when `desiredGeCount == 0` or courses already specified); AC3 `"a GE about Harry Potter"` description retrieval over `ge IS NOT NULL AND section_type = 'LECTURE'`; AC6 `"PHIL 10"` offered verification, hard `requiredCourses` pinning, and remaining GE decrement; `"no preference"` resume; and unrelated question clearing `pendingInterrupt`
- [X] T026 [P] [US4] Extend `server/tests/agentInterruptAndSolver.test.ts` (sequential after `T021`) with Express Vitest/Supertest tests verifying round-trip persistence of `metadata.pendingInterrupt` across consecutive `POST /api/agent/chat` turns (`IDLE -> GE_PREFERENCE -> IDLE`)

### Implementation for User Story 4

- [X] T027 [P] [US4] Add `search_ge_courses_by_description(topic, remaining_ges, db_path, chroma_db_path, limit)` helper in `agent_service/agent/chroma_rag.py` (querying ChromaDB `course_descriptions` index when present + SQLite `courses WHERE ge IS NOT NULL AND section_type = 'LECTURE'` keyword/Gemini relevance scoring fallback) and expose tool wrapper in `agent_service/agent/tools.py`
- [X] T028 [US4] Update `build_system_prompt()` in `agent_service/agent_api/prompt_builder.py` to surface `desiredGeCount`, `preferredTimeGapMinutes`, `remainingGEs`, and any active `pendingInterrupt` guidance to the live Gemini agent
- [X] T029 [US4] Implement stateless `GE_PREFERENCE` interrupt orchestration in `agent_service/agent/agent.py` (accepting `pending_interrupt`, detecting initial unconstrained `"generate a schedule"` requests when `desiredGeCount > 0`, handling resume modes for topic search / explicit course check + GE decrement / no preference / unrelated cancellation, and emitting updated `metadata.pendingInterrupt` cleanly without `mock_agent.py` coupling)
- [X] T030 [US4] Verify end-to-end integration of `T006`–`T007` + `T023` + `T029` in `server/src/routes/agent.routes.ts` so `AGENT` message `metadata.pendingInterrupt` persists cleanly and reconstructs on subsequent `ContextService.assembleContext()` calls

**Checkpoint**: Two-turn GE interrupt and description search work end-to-end across Express and the real Gemini + OR-Tools service.

---

## Phase 7: Polish & Cross-Cutting Concerns

**Purpose**: Full repository static analysis, formatting, typechecking, coverage verification, and quickstart validation

- [X] T031 [P] Run Python linting & formatting checks (`npm run lint:agent`, `agent_service/.venv/bin/ruff format --check agent_service/agent agent_service/agent_api agent_service/tests`, and `npm run typecheck:agent`)
- [X] T032 [P] Run TypeScript build & typechecks (`npm run build --workspace=shared && npm run typecheck`)
- [X] T033 Run all automated test suites with coverage (`npm run test:coverage:agent`, `npm test --workspace=shared`, `npm test --workspace=client`, `npx vitest run --root server --exclude tests/agent.test.ts`) confirming zero regressions and `>= 70%` Python coverage
- [X] T034 Execute manual/automated walkthrough of all validation steps in `specs/006-solve-scheduler-constraints/quickstart.md`

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: Starts immediately
- **Foundational (Phase 2)**: Depends on Setup (`T001`–`T003`) — BLOCKS `US2`, `US3`, and `US4` (`T004`–`T007`)
- **User Story 1 (Phase 3 - P1)**: Starts once baseline is clean (can run alongside Phase 2 `T004`–`T007` since `US1` only edits Python degree scraping & DAG depth files)
- **User Story 2 (Phase 4 - P1)**: Depends on Foundational `T004`, `T005`
- **User Story 3 (Phase 5 - P1)**: Depends on Foundational (`T004`–`T007`) + `US1` (`degree_course_groups.json` & `calculate_dag_depth()` from `T011`–`T013`)
- **User Story 4 (Phase 6 - P2)**: Depends on Foundational (`T006`–`T007`) + `US3` (`T022`, `T024` `solve_schedule` & `solve_schedule_tool` parameters)
- **Polish (Phase 7)**: Depends on completion of `US1`–`US4`

### Within Each User Story

- Write tests FIRST and observe failure before implementing
- Schema/data helpers before solver/agent/route integration
- Verify independent checkpoint before proceeding to next dependent phase

### Parallel Opportunities

- **Phase 2**: `T004` (`shared`), `T005` (`preferenceSync`), and `T006` (`context.service`) touch distinct files and run in parallel
- **Phase 3 (US1)**: All 3 test tasks `T008`–`T010` run in parallel; `T013` (`dag_solver.py`) runs in parallel with `T011` (`degree_scraper.py`)
- **Phase 4 (US2)**: Test tasks `T015`–`T017` run in parallel; `T018` (`client`) and `T019` (`server`) run in parallel
- **Phase 5 (US3)**: `T020` (Python solver tests) and `T021` (Express persistence Supertest) run in parallel; `T022` (`schedule_solver.py`) and `T023` (`agent.routes.ts`) run in parallel
- **Phase 6 (US4)**: `T025` and `T026` test suites run in parallel; `T027` (`chroma_rag.py`) runs in parallel with `T028` (`prompt_builder.py`)

---

## Parallel Example: User Story 1 & User Story 2

```bash
# US1 tests in parallel:
T008: agent_service/tests/test_chroma_rag.py
T009: agent_service/tests/test_dag_solver.py
T010: agent_service/tests/test_composite_queries.py

# US2 implementation across client and server in parallel (after T004):
T018: client/src/components/layout/PreferencesModal.tsx
T019: server/src/routes/users.routes.ts & server/src/services/progress.service.ts
```

---

## Implementation Strategy

### MVP First (`US1` + `US3` Core)

1. Complete Phase 1 (Setup) + Phase 2 (Foundational schema & metadata plumbing)
2. Complete Phase 3 (`US1` degree classifications + `calculate_dag_depth`)
3. Complete Phase 4 (`US2` GE slider + gap preferences UI/auto-zero) and Phase 5 (`US3` CP-SAT constraints + safe persistence)
4. Complete Phase 6 (`US4` stateless GE interrupt + description search)
5. Run full Phase 7 validation gates (`lint`, `typecheck`, `coverage`, `quickstart.md`)
