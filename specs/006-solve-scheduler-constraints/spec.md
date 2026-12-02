# Feature Specification: Solve Scheduler with Degree Scoring, DAG Tiebreaking, GE Preferences & Constraints (`US-2-T-1`)

**Feature Branch**: `006-solve-scheduler-constraints`  
**Created**: 2026-12-01  
**Status**: Approved Design (from `/grill-me US-2-T-1 with constraints`)  
**Input**: User specification in `docs/tasks/sprint-4/US-2-T-1.md` and `/grill-me` architecture decisions

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Degree Catalog Classification, Scoring & DAG Depth Tiebreaking (Priority: P1)

Students generating a quarter schedule receive prioritized major recommendations grounded in official UCSC catalog degree groupings, with prerequisite chain depth breaking ties inside the same group tier.

**Why this priority**: Core scheduling quality depends on allocating scores exclusively to the student's selected major across foundational lower-division courses (`1000`), core upper-division courses (`800`), comprehensive (`600`), DC (`500`), and electives (`400`) (`0` for non-major offerings), while preferring deeper prerequisite unlock chains (e.g., `CSE 30` depth 3 over `CSE 40` depth 2) within the same group.

**Independent Test**: Run `degree_scraper` on `agent_service/tests/fixtures/cs_bs.html`, compute group scores + `calculate_dag_depth()` on a deterministic DAG, and verify `Lower Division (1000) > Upper Division (800) > Comprehensive (600) > DC (500) > Electives (400)` with scores allocated solely to those 5 groups for the student's selected major (`0` otherwise), and terminal-to-prereq max depth breaking ties strictly inside equal tiers. Also verify `query_degree_requirements` answers `"Can I take STAT 5 instead of STAT 7/STAT 7L?"` from Microbiology B.S. ChromaDB chunks.

**Acceptance Scenarios**:

1. **Given** a degree catalog HTML page with `<div id="degree-req">` and `<h4 class="sc-RequiredCoursesHeading2">` headings, **When** `degree_scraper.py` / `ingest_degrees` parses it, **Then** plain-text chunks are indexed into ChromaDB `degree_requirements` AND structured course lists for `LOWER_DIVISION`, `UPPER_DIVISION`, `COMPREHENSIVE`, `DC`, and `ELECTIVES` are saved in `agent_service/data/degree_course_groups.json`.
2. **Given** a course appearing in two groups (e.g. `CSE 115B` in Comprehensive and Electives), **When** scoring is computed, **Then** the course receives its highest applicable group score (`600`).
3. **Given** two lower-division courses in the same score tier (`1000`), where `CSE 30` has `calculate_dag_depth = 3` and `CSE 40` has `calculate_dag_depth = 2`, **When** the solver ranks candidates, **Then** primary tier ordering dominates and `CSE 30` strictly outranks `CSE 40`.

---

### User Story 2 - Edit Preferences GE Count Slider, Preferred Gap Input & Server Auto-Zero (Priority: P1)

Students configure how many GE courses (`desiredGeCount`, default `1`, auto-`0` when all GEs are satisfied) and their preferred break/gap duration (`preferredTimeGapMinutes`) in the Edit Preferences modal without clearing their existing calendar, while chat prompts can override either parameter.

**Why this priority**: Provides the explicit GE quota and time-gap user inputs required by the solver and interrupt workflow cleanly across `shared`, `client`, and `server`.

**Independent Test**: Render `PreferencesModal`, toggle all 11 GEs completed vs incomplete in user profile, inspect slider bounds (`0–3`) and auto-`0` locking/clamping on both client and Express `PUT /api/users/:id` / `PUT /api/users/:id/preferences`, and confirm editing `desiredGeCount` or `preferredTimeGapMinutes` saves cleanly without triggering a macro-pivot schedule clear.

**Acceptance Scenarios**:

1. **Given** a student with one or more remaining GE requirements, **When** they open Edit Preferences without prior `desiredGeCount`, **Then** the GE count slider defaults to `1`.
2. **Given** a student whose `geStatus.remaining` is empty (all GEs satisfied), **When** onboarding/profile saves on Express or Edit Preferences opens, **Then** `desiredGeCount` automatically becomes `0`.
3. **Given** a student adjusts `desiredGeCount` or `preferredTimeGapMinutes` in Edit Preferences, **When** saved via `PUT /api/users/:id/preferences`, **Then** existing calendar events remain intact (micro-update, no macro-pivot reset).

---

### User Story 3 - OR-Tools CP-SAT Constraint Satisfaction & Conditional Persistence (Priority: P1)

Students receive an optimal, conflict-free schedule satisfying hard constraints (time conflicts, calendar/break blocks, `earliestStartTime`/`latestEndTime`/`preferredFreeDays`, credit limit, prerequisite eligibility, `L`-lab co-requisites, and explicit user-specified `requiredCourses`) while targeting `desiredGeCount` and minimizing `|actual_gap - preferredTimeGapMinutes|` deviation. Explicit course failures return `INFEASIBLE` clearly without silently dropping the requested course or wiping the existing schedule.

**Why this priority**: Enforces exact mathematical guarantees from `US-2-T-1.md` and preserves schedule integrity on infeasible inputs.

**Independent Test**: Execute `solve_schedule()` and Express `/api/agent/chat` bridge tests across: (a) `"I want to take CSE 101"` when offered vs unoffered, (b) `"I want to take CSE 101 and [conflicting course]"` returning `INFEASIBLE`, (c) `"Generate a schedule"` maximizing group score + DAG depth tiebreaker + soft gap deviation, and (d) Express skipping `user_schedule` replacement on `INFEASIBLE`.

**Acceptance Scenarios**:

1. **Given** an offered, eligible course `"CSE 101"` in `requiredCourses`, **When** `solve_schedule()` runs, **Then** `CSE 101` (`sum(sec_vars) == 1`) is selected in `proposedCourses`.
2. **Given** `"CSE 101"` has no eligible section OR conflicts with another requested course / calendar block / time window, **When** `solve_schedule()` runs, **Then** `status == "INFEASIBLE"` is returned with explicit conflict diagnostics, the constraint is never dropped, and Express preserves existing `user_schedule` rows.
3. **Given** `preferredTimeGapMinutes = 30` and two valid schedule configurations with identical course scores, **When** `solve_schedule()` optimizes, **Then** it selects the configuration minimizing sum of `|actual_gap - 30|` across consecutive same-day sections.

---

### User Story 4 - Stateless Metadata GE-Preference Interrupt & Description Search (Priority: P2)

When a student asks to generate a schedule with `desiredGeCount > 0` and hasn't specified a GE preference or specific course yet, the agent pauses via stateless conversation metadata to ask about GE preferences. On the next turn, topic responses query catalog descriptions (and optional ChromaDB description index), specific GE courses (e.g., `"PHIL 10"`) are verified and converted into hard `requiredCourses` + adjusted remaining GE count, `"no preference"` runs unconstrained GE selection, and unrelated questions cancel the interrupt cleanly.

**Why this priority**: Enables natural two-turn GE clarification across the real Gemini agent and Express/Django API without introducing `langgraph` checkpoint infrastructure.

**Independent Test**: Run Express Vitest/Supertest multi-turn `/api/agent/chat` tests + Python `pytest` real-agent routing tests covering interrupt trigger (`pendingInterrupt` saved in conversation `metadata`), `"I want to take a GE about Harry Potter"` description search, `"I want to take PHIL 10"` offered + GE check, `"no preference"` resume, and unrelated question cancellation.

**Acceptance Scenarios**:

1. **Given** `desiredGeCount = 1` and user sends `"Generate a schedule"` with no prior GE preference, **When** Express forwards to Django, **Then** the agent asks for GE orientation/preferences and Express stores `pendingInterrupt: { kind: "GE_PREFERENCE", desiredGeCount: 1 }` in the agent message `metadata`.
2. **Given** an active `GE_PREFERENCE` interrupt, **When** user replies `"I want to take a GE about Harry Potter"`, **Then** GE candidates (`ge IS NOT NULL AND section_type = 'LECTURE'`) are matched against PISA descriptions (and ChromaDB `course_descriptions` if present) + Gemini relevance scoring, the interrupt clears, and `solve_schedule_tool` runs with matching GE priority.
3. **Given** an active `GE_PREFERENCE` interrupt, **When** user replies `"I want to take PHIL 10"`, **Then** the agent verifies `PHIL 10` is offered, makes it a hard `requiredCourses` constraint, checks whether it satisfies a remaining GE category, adjusts remaining target GE slots (`max(0, desiredGeCount - 1)`), and solves (or fails hard if not offered).
4. **Given** an active `GE_PREFERENCE` interrupt, **When** user asks an unrelated question (e.g. `"What are the prerequisites for CSE 101?"`), **Then** the interrupt is cleared (`pendingInterrupt = null`) and the question is answered directly without forcing schedule generation.

---

### Edge Cases

- What happens when `desiredGeCount == 0` or all remaining GEs are satisfied? Do not trigger the GE-preference interrupt; generate the schedule directly with 0 required GE slots.
- What happens when a user specifies both `"Generate a schedule"` and an explicit GE topic/course in the very first turn (e.g., `"Generate a schedule with PHIL 10"` or `"I want to take CSE 101"`)? Skip the GE interrupt and route directly to `solve_schedule_tool` with the stated preference/course.
- What happens when a degree title in the user profile is missing or uses slight heading wording differences from CS B.S.? Match UCSC `h4`/`sc-RequiredCoursesHeading2` heading aliases cleanly (`Foundation`, `Core`, `Upper-Division`, `Disciplinary Communication`, `Comprehensive`, `Elective`), allocate scores solely to those 5 groups for the student's selected major, and score unmatched/non-major courses at `0`.
- What happens when two sections are on the same day with a third section between them? Only adjacent consecutive pairs (no intermediate scheduled section between `i.end_min` and `j.start_min`) incur the `|gap - preferredTimeGapMinutes|` deviation penalty.
- What happens when `agent_service/data/chroma_db` lacks a `course_descriptions` collection during offline tests? Gracefully fall back to SQLite `courses` (`ge IS NOT NULL AND section_type = 'LECTURE'`) keyword matching + optional Gemini scoring.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: `degree_scraper.py` and `ingest_degrees.py` MUST extract plain-text degree chunks into ChromaDB `degree_requirements` AND classify UCSC `<div id="degree-req">` / `<h4 class="sc-RequiredCoursesHeading2">` sections (with UCSC heading aliases) into `agent_service/data/degree_course_groups.json` keyed by degree title, allocating scores exclusively across the student's selected major's 5 requirement groups (`LOWER_DIVISION=1000`, `UPPER_DIVISION=800`, `COMPREHENSIVE=600`, `DC=500`, `ELECTIVES=400`, non-major courses `0`), taking the max score when a course appears in multiple groups.
- **FR-002**: `schedule_solver.py` (or `dag_solver.py`) MUST implement `calculate_dag_depth()` recursively starting from terminal courses (courses with zero downstream dependents) and use max DAG depth strictly as a secondary tiebreaker within equal group score tiers.
- **FR-003**: `shared/src/user.schema.ts` and `shared/src/onboarding.schema.ts` MUST add `desiredGeCount` (int `0–3`, default `1`) and optional `preferredTimeGapMinutes` (int `0–120`, optional/nullable). Express user profile/onboarding routes (`server/src/routes/users.routes.ts`, `server/src/services/progress.service.ts`) MUST normalize `desiredGeCount = 0` whenever `geStatus.remaining` is empty.
- **FR-004**: `client/src/components/layout/PreferencesModal.tsx` MUST render a `desiredGeCount` slider (default `1`, automatically `0` and locked/reset when `geStatus.remaining` is empty) and a `preferredTimeGapMinutes` control (`0–120` min with optional/No Preference toggle), without clearing existing schedules on edit (`preferenceSync.service.ts`).
- **FR-005**: `server/src/services/context.service.ts`, `server/src/services/agent.service.ts`, and `server/src/routes/agent.routes.ts` MUST persist and pass stateless `pendingInterrupt` metadata across `/api/agent/chat` turns (`AgentProcessResult.metadata.pendingInterrupt`) and forward it to Django `/api/agent/process/`.
- **FR-006**: `agent_service/agent/agent.py` (real Gemini advisor loop) and `agent_service/agent/tools.py` MUST support the `GE_PREFERENCE` interrupt lifecycle: prompting once when `desiredGeCount > 0` and no GE/course preference was stated; on resume, supporting description/topic GE queries (`ge IS NOT NULL AND section_type = 'LECTURE'` via ChromaDB `course_descriptions` if present + SQLite/Gemini scoring), explicit course pinning (`requiredCourses` + offered check + GE quota decrement), `"no preference"` skip, and unrelated question cancellation.
- **FR-007**: `agent_service/agent/schedule_solver.py` MUST enforce all hard constraints (`AddNoOverlap`, `GOOGLE_CALENDAR_BUSY` + `breaksPreference`, `earliestStartTime`, `latestEndTime`, `preferredFreeDays`, `credits <= targetCredits`, lecture-discussion pairing, prereq eligibility, `L`-lab co-reqs, and `sum == 1` for `requiredCourses`), failing with `status="INFEASIBLE"` and structured conflict `reason` if any hard constraint is impossible (never silently dropping a required course).
- **FR-008**: `schedule_solver.py` MUST optimize using **lexicographic CP-SAT passes** (zero arbitrary objective multipliers), solving and pinning each optimal scalar in strict order: (1) distinct remaining GE quota satisfaction (`0 <= ge_slots <= effective_ge_target`), (2) degree group score total allocated strictly across the selected major's 5 requirement tiers (`LOWER_DIVISION=1000`, `UPPER_DIVISION=800`, `COMPREHENSIVE=600`, `DC=500`, `ELECTIVES=400`; `0` for all non-major courses), (3) GE topic relevance sum (when thematic `geTopicScores` apply), (4) `calculate_dag_depth()` sum tiebreaker, and (5) minimizing total consecutive same-day gap deviation `|actual_gap - preferredTimeGapMinutes|`.
- **FR-009**: Express `server/src/routes/agent.routes.ts` MUST remain the single DB writer (`user_calendar_events` and `user_schedule`) ONLY when `solve_schedule_tool` produces `OPTIMAL` or `FEASIBLE` with non-empty `proposedCourses`, leaving existing schedules intact on `INFEASIBLE`.
- **FR-010**: Automated tests in `agent_service/tests/` (`pytest`), `server/tests/` (`vitest` + Supertest), `shared/tests/`, and `client/tests/` MUST cover all 6 acceptance queries in `docs/tasks/sprint-4/US-2-T-1.md`, interrupt metadata transitions, UI GE auto-zero behavior, and CP-SAT constraints without relying on `mock_agent.py`.

### Key Entities

- **`DegreeCourseGroups`**: JSON lookup indexed by degree title mapping courses solely for the selected major's 5 canonical tiers (`LOWER_DIVISION: 1000`, `UPPER_DIVISION: 800`, `COMPREHENSIVE: 600`, `DC: 500`, `ELECTIVES: 400`; `0` otherwise).
- **`UserPreferences` Extension**: `desiredGeCount` (`0..3`, default `1`, server/client coerced to `0` when all GEs satisfied) and `preferredTimeGapMinutes` (`0..120 | undefined`).
- **`PendingGeInterrupt`**: Conversation metadata object `{ kind: "GE_PREFERENCE", originalPrompt: string, desiredGeCount: number, remainingGes: string[] } | null`.
- **`SolveScheduleResult`**: `{ status: "OPTIMAL" | "FEASIBLE" | "INFEASIBLE", proposedCourses: CalendarEvent[], totalCredits: number, reason: string | null }`.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: `agent_service/data/degree_course_groups.json` accurately maps CS B.S. (and parsed UCSC degrees) into the 5 score tiers with 100% deterministic tier ranking and DAG depth tiebreaking verified by unit tests.
- **SC-002**: All 6 acceptance query behaviors from `docs/tasks/sprint-4/US-2-T-1.md` pass deterministically across `pytest` (solver, ChromaDB degree Q&A, GE description lookup, interrupt routing) and `server` Vitest + Supertest tests (interrupt metadata persistence & non-destructive `INFEASIBLE` handling).
- **SC-003**: `PreferencesModal` + `shared` schemas + Express user routes pass `tsc`, Vitest, and Ruff/Mypy/pytest checks (`>= 70%` Python test coverage).

## Assumptions

- PR #21 (`ortools-constraints`) is NOT merged; `US-2-T-1` builds cleanly on `US-1-T-1`'s `academic_catalog.db` (`description` column) and clean `course_dag.json`.
- Real user chat orchestration runs through Gemini + tools (`agent.py` + `tools.py`); `mock_agent.py` is kept minimal (only existing CI compatibility) and is not the target of new US-2-T-1 logic.
