---
description: "Task list for fixing course DAG population and separating PISA course descriptions"
---

# Tasks: Fix Course DAG Population & PISA Description Separation

**Input**: Design documents from `/specs/005-fix-course-dag-population/`  
**Prerequisites**: `plan.md`, `spec.md`, `research.md`, `data-model.md`, `contracts/dag-parser-and-solver.md`, `quickstart.md`

**Tests**: Unit and integration tests are included per `plan.md` and `specs/005-fix-course-dag-population/spec.md` using offline fixtures and targeted regression cases.

**Organization**: Tasks are grouped by user story (`US1`, `US2`, `US3`) to enable independent implementation and verification of each slice.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies)
- **[Story]**: User story identifier (`US1`, `US2`, `US3`) for story-phase tasks only
- All paths are repository-relative file paths

---

## Phase 1: Setup (Shared Environment & Artifacts)

**Purpose**: Verify active Python test tooling, inspect live PISA HTML structure, and clean duplicate local DB artifacts before schema and parser updates

- [X] T001 Verify Python virtualenv tools (`pytest`, `ruff`, `mypy`) run cleanly in `agent_service/.venv` via `npm run lint:all` and `npm run typecheck:all`
- [X] T002 [P] Remove the stale duplicate SQLite file at `data/academic_catalog.db` while preserving the 22-course contract file `data/courses.json`
- [X] T003 [P] Inspect live `pisa.ucsc.edu/class_search/` class detail HTML structure (requires outbound network outside sandbox) to confirm the exact DOM selector for course `Description` panels referenced in `agent_service/agent/pisa_scraper.py` (FR-002)

---

## Phase 2: Foundational (Schema & Shared Models)

**Purpose**: Core database column migration and Pydantic DAG model extensions required before story pipelines run

**⚠️ CRITICAL**: No user story implementation should finalize before these schema/model foundations are ready

- [X] T004 Add nullable `description TEXT` column to `SCHEMA_SQL`, implement `ALTER TABLE courses ADD COLUMN description TEXT` migration guard in `init_db()`, implement `clear_courses()`, and update `insert_course()` / `bulk_insert_courses()` with `sanitize_value()` whitespace stripping in `agent_service/agent/catalog_dao.py` (FR-001)
- [X] T005 [P] Add `OtherOption` (`type: Literal["OTHER"] = "OTHER"`, `description: str`) to `OrGroup`, `AndGroup`, and `Prerequisite.root_group` with `model_rebuild()` in `agent_service/agent/prereq_models.py` (FR-004)

**Checkpoint**: Database schema supports `description` cleanly and Pydantic schema validates `OTHER` nodes inside `AND` and `OR` groups

---

## Phase 3: User Story 1 - Separate Course Description Scraping & Clean Academic Catalog DB (Priority: P1) 🎯 MVP

**Goal**: Scrape PISA course descriptions into `description` on `LECTURE` rows (`None` on `DISCUSSION` or when absent), prevent `raw_prereqs` from holding course descriptions, replace stale seed rows via clean PISA ingest, and update tools to read `description`.

**Independent Test**: Run `parse_pisa_detail_page()` on `agent_service/tests/fixtures/pisa_detail.html`, test `init_db()`/`clear_courses()`/`ingest_pisa` `--append` vs default replace in `test_catalog_dao.py` & `test_management_commands.py`, verify `tools.py` `description` reads in `test_agent_tools_coverage.py`, and run live `--term 2270` ingest verifying `CSE 101` `raw_prereqs` is prerequisites (not a description).

### Tests for User Story 1

- [X] T006 [P] [US1] Update offline PISA HTML fixture matching the verified PISA `Description` DOM selector (from `T003`) and `"Enrollment is restricted to ..."` text in `agent_service/tests/fixtures/pisa_detail.html` (FR-002)
- [X] T007 [P] [US1] Add unit tests asserting `description` extraction on `LECTURE` rows, `None` fallback when absent or on `DISCUSSION` rows, and `"Enrollment is restricted to"` stripping in `agent_service/tests/test_pisa_scraper.py` (FR-002)
- [X] T008 [P] [US1] Add unit tests for `description` persistence, `init_db()` `ALTER TABLE` migration guard on legacy tables, and `clear_courses()` in `agent_service/tests/test_catalog_dao.py` (FR-001)
- [X] T009 [P] [US1] Add unit test verifying `find_courses()` DB fallback and `get_course_details()` read the `description` column instead of `raw_prereqs` in `agent_service/tests/test_agent_tools_coverage.py` (FR-003)

### Implementation for User Story 1

- [X] T010 [US1] Update `parse_pisa_detail_page()` to scrape the verified `Description` panel into `"description"` on `LECTURE` records (`None` when absent or on `DISCUSSION`) and split on `r"Enrollment\s+(?:is\s+)?restricted\s+to"` in `agent_service/agent/pisa_scraper.py` (FR-002)
- [X] T011 [US1] Update `ingest_pisa` command to clear/replace `courses` via `clear_courses()` by default (adding `--append` flag for incremental runs) and fix `_sync_to_courses_json` to read `description` instead of `raw_prereqs` in `agent_service/agent/management/commands/ingest_pisa.py` (FR-003)
- [X] T012 [P] [US1] Update `find_courses()` DB fallback and `get_course_details()` output formatting to read the `description` column instead of `raw_prereqs` in `agent_service/agent/tools.py` (FR-003)
- [X] T013 [US1] Add CLI test verifying `ingest_pisa` default replace mode vs `--append` and JSON `description` export in `agent_service/tests/test_management_commands.py` (FR-003)
- [X] T014 [US1] Execute clean live PISA ingestion (`python manage.py ingest_pisa --term 2270`, requires outbound network outside sandbox) to populate `agent_service/data/academic_catalog.db` without the 22 corrupted `courses.json` rows (SC-001)

**Checkpoint**: User Story 1 complete — `agent_service/data/academic_catalog.db` has real PISA descriptions in `description` and real prerequisites in `raw_prereqs`.

---

## Phase 4: User Story 2 - Regex-Matched `COURSE` & `OTHER` Prerequisite DAG Generation (Priority: P1)

**Goal**: Fix `DISCUSSION` row shadowing in `parse_prerequisites_from_db()`, parse all course codes via regex (`[A-Z]{2,5}\s*(\d+[A-Z]*)`), strip antirequisite/restriction/boilerplate text, emit `{"type": "OTHER", "description": ...}` for non-course fulfillers, and regenerate `course_dag.json`.

**Independent Test**: Run parser unit tests covering `MATH 19A`, `CSE 30`, `AM 11A`, `AM 20`, `AM 170A`, `BME 21L`, and `BIOL 130L`, then run `parse_prereq_dag --use-offline-parser` and confirm zero prose `COURSE` nodes in `agent_service/data/course_dag.json`.

### Tests for User Story 2

- [X] T015 [P] [US2] Add unit tests for `parse_prerequisite_text_rules()`, `parse_prerequisite_text_llm()` schema, and `parse_prerequisites_from_db()` (covering `MATH 19A`, `CSE 30` `DISCUSSION` non-shadowing, `AM 11A` antirequisite stripping, empty post-strip boilerplate returning `[]`, `AM 20` `", and "` grouping, `CHEM 4BL`, `BIOL105`, and `"400 or higher"` preservation) in `agent_service/tests/test_prereq_parser.py` (FR-004, FR-005, SC-002, SC-003)

### Implementation for User Story 2

- [X] T016 [US2] Upgrade `parse_prerequisite_text_rules()` with `COURSE_CODE_RE = r"\b([A-Z]{2,5})\s*(\d+[A-Z]*)\b"`, antirequisite/restriction/boilerplate stripping (returning `{"root_group": {"type": "AND", "courses": []}}` when post-strip text is empty), `; and` / `, and` vs `; or` / `, or` precedence, `"X or higher"` protection, and `{"type": "OTHER", "description": ...}` leaf emission in `agent_service/agent/prereq_parser.py` (FR-005)
- [X] T017 [US2] Update `parse_prerequisites_from_db()` SQL query to filter `WHERE course_code IS NOT NULL AND section_type = 'LECTURE'` ordered by non-empty `raw_prereqs` first, and update `parse_prerequisite_text_llm()` system prompt in `agent_service/agent/prereq_parser.py` (FR-004, FR-005)
- [X] T018 [US2] Regenerate tracked `agent_service/data/course_dag.json` using `.venv/bin/python manage.py parse_prereq_dag --use-offline-parser` and verify `CSE 101`, `CSE 30`, `MATH 19A`, `BME 21L`, and `BIOL 130L` entries (SC-002, SC-003)

**Checkpoint**: User Story 2 complete — `course_dag.json` contains clean regex-validated `COURSE` codes and `OTHER` fulfillers with zero description/prose leaks.

---

## Phase 5: User Story 3 - Course-Only Filtering for OR-Tools & Manual-Note Advising in DAG Solver (Priority: P1)

**Goal**: Provide a clean course-only DAG filtering helper for `schedule_solver.py` while keeping `OTHER` non-auto-verifiable in `dag_solver.evaluate_course_eligibility()` with clear manual-verification notes.

**Independent Test**: Run `test_dag_solver.py` and `test_schedule_solver.py` verifying `strip_non_course_prereqs()` removes `OTHER` nodes cleanly for CP-SAT scheduling and `evaluate_course_eligibility()` reports `OTHER` manual checks on `MATH 19A` / `AM 170A`.

### Tests for User Story 3

- [X] T019 [P] [US3] Add unit tests for `strip_non_course_prereqs()`, `is_eligible()` with `OTHER` inside `AND`/`OR`, and `evaluate_course_eligibility()` manual-verification notes in `agent_service/tests/test_dag_solver.py` (FR-006)
- [X] T020 [P] [US3] Add solver tests verifying `schedule_solver.py` filters `OTHER` fulfillers before eligibility checks and supports multi-letter suffixes like `CHEM 4BL` and `CSE 101M` in `agent_service/tests/test_schedule_solver.py` (FR-006, SC-004)

### Implementation for User Story 3

- [X] T021 [US3] Implement `strip_non_course_prereqs()` and `filter_course_only_dag()`, keep `is_eligible()` returning `False` for `OTHER`, update `format_node_requirements()` for `OTHER`, and include `otherRequirements` manual-verification notes in `evaluate_course_eligibility()` in `agent_service/agent/dag_solver.py` (FR-006)
- [X] T022 [US3] Update `_COURSE_CODE_RE` to `^[A-Z]{2,5}\s+\d+[A-Z]*$` and retire/replace `_sanitize_dag_node()` with `strip_non_course_prereqs()` for DAG eligibility and prerequisite extraction in `agent_service/agent/schedule_solver.py` (FR-006, SC-004)

**Checkpoint**: User Story 3 complete — `schedule_solver.py` operates strictly on course-only prerequisites and advising tools surface `OTHER` requirements accurately.

---

## Phase 6: Polish & Cross-Cutting Concerns

**Purpose**: Full verification across Python and TypeScript workspaces, coverage gates, and quickstart validation

- [X] T023 Run `npm run lint:all`, `npm run format:check`, and `npm run typecheck:all` to verify zero Ruff, ESLint, Prettier, `tsc`, or `mypy` issues across the monorepo (SC-004)
- [X] T024 Run `npm run test:coverage:agent` and `npm run test` to confirm all unit/integration tests pass above coverage thresholds and `data/courses.json` 22-course contract remains intact (SC-004)
- [X] T025 Verify end-to-end validation steps and expected outputs documented in `specs/005-fix-course-dag-population/quickstart.md`

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: Starts immediately (`T003` requires outbound network outside sandbox to inspect live PISA HTML).
- **Foundational (Phase 2)**: Depends on Setup (`T001`–`T003`) — BLOCKS all user stories (`T004` blocks `US1`; `T005` blocks `US2`).
- **User Story 1 (Phase 3)**: Depends on `T003` (`live PISA DOM`) and `T004` (`catalog_dao.py`); `T014` (live ingest) must complete before `T018` (`course_dag.json` regeneration).
- **User Story 2 (Phase 4)**: Parser tests & implementation (`T015`–`T017`) depend on `T005` and can run in parallel with `US1`, while `T018` (`course_dag.json` regeneration) depends on `T014` + `T016` + `T017`.
- **User Story 3 (Phase 5)**: Depends on `T005` (`OtherOption` model); `T021` (`dag_solver.py`) precedes `T022` (`schedule_solver.py` integration).
- **Polish (Phase 6)**: Runs after Phases 3–5 complete.

### Parallel Opportunities

- Phase 1: `T002` and `T003` run in parallel with `T001`.
- Phase 2: `T004` (`catalog_dao.py`) and `T005` (`prereq_models.py`) modify separate files and run in parallel.
- Phase 3 (`US1`): `T006`–`T009` and `T012` touch distinct files (`pisa_detail.html`, `test_pisa_scraper.py`, `test_catalog_dao.py`, `test_agent_tools_coverage.py`, `tools.py`).
- Phase 5 (`US3`): `T019` (`test_dag_solver.py`) and `T020` (`test_schedule_solver.py`) run in parallel.

---

## Parallel Example: Foundational & Early Story Tests

```bash
# Phase 2 parallel tasks:
Task: "T004 Update catalog_dao.py schema/migration/clear_courses"
Task: "T005 Add OtherOption in prereq_models.py"

# Phase 3 parallel test tasks (after T003 live DOM check):
Task: "T006 Update agent_service/tests/fixtures/pisa_detail.html"
Task: "T007 Add description tests in agent_service/tests/test_pisa_scraper.py"
Task: "T008 Add DAO migration tests in agent_service/tests/test_catalog_dao.py"
Task: "T009 Add tools description tests in agent_service/tests/test_agent_tools_coverage.py"
```

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Complete Setup (`T001`–`T003`) + Foundational (`T004`–`T005`).
2. Complete Phase 3 (`US1`, `T006`–`T014`) to get clean PISA descriptions separated into `description` and authentic `raw_prereqs` in `agent_service/data/academic_catalog.db`.
3. Validate `US1` independently before regenerating `course_dag.json` in `US2` (`T015`–`T018`).

### Incremental Delivery

1. `US1` -> Clean `academic_catalog.db` + `tools.py` description reads.
2. `US2` -> Regex-validated `COURSE` + `OTHER` `course_dag.json` regeneration (fixing `CSE 101`, `CSE 30`, `MATH 19A`, `BME 21L`, `BIOL 130L`).
3. `US3` -> Course-only filtering (`strip_non_course_prereqs`) in `schedule_solver.py` + `OTHER` advising notes in `dag_solver.py`.
4. Polish -> Full CI lint, `mypy`, `pytest-cov`, and `npm run test` verification.
