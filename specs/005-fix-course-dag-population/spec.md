# Feature Specification: Fix Course DAG Population & PISA Description Separation

**Feature Branch**: `005-fix-course-dag-population`  
**Created**: 2026-12-01  
**Status**: Planned  
**Input**: Sprint 4 Task 1 (`docs/tasks/sprint-4/US-1-T-1.md`) and `/grill-me` design decisions

---

## Problem Statement

Inspecting `agent_service/data/academic_catalog.db` and `agent_service/data/course_dag.json` revealed three compounding defects:
1. **Descriptions stored inside `raw_prereqs` and leaked into `course_dag.json`**: `academic_catalog.db` has no `description` column, and its first 22 lecture rows (seeded from `data/courses.json` — e.g. `CSE 101`, `CSE 115A`, `CSE 130`, `CSE 12` section 01, `CSE 102`) contain course descriptions inside `raw_prereqs`, producing bogus DAG entries such as `"CSE 101" -> {"type": "COURSE", "course": "Data structures and algorithm design..."}`.
2. **Discussion rows shadowing lecture prerequisites**: `parse_prerequisites_from_db()` selects `DISTINCT course_code, raw_prereqs` without filtering `section_type = 'LECTURE'`, causing courses whose `DISCUSSION` row appears first (such as `CSE 30`) to record empty `[]` prerequisites in `course_dag.json`.
3. **Non-course fulfillers & boilerplate mishandled**:
   - Placement exams, AP scores, Entry Level Writing, and instructor permissions are either dropped or misparsed as `"type": "COURSE"` nodes (and phrases like `"400 or higher"` are split on `"or"` into `"higher"`).
   - Multi-letter suffixes (`CHEM 4BL`) and space-less codes (`BIOL105`) are truncated or missed by `\b([A-Z]{2,5}\s+\d+[A-Z]?)\b`.
   - Antirequisites (`"Students who have already taken..."`, `"Students cannot receive credit..."`), enrollment restrictions (`"Enrollment is restricted to..."`), and catalog advisory sentences (`"See the UCSC Exam Equivalency Chart..."`) pollute prerequisite parsing.

---

## User Scenarios & Testing

### User Story 1 - Separate Course Description Scraping & Clean Academic Catalog DB (Priority: P1)

As a student or scheduling agent, I want each lecture section in `academic_catalog.db` to store its real catalog description in a dedicated `description` column (separate from `raw_prereqs`), with clean live PISA records replacing the 22 corrupted seed rows.

**Independent Test**: Run `parse_pisa_detail_page()` against PISA HTML fixtures with a `Description` panel and verify `description` is populated on `LECTURE` rows (`None` on `DISCUSSION`), stripped of whitespace, and stored in `academic_catalog.db` cleanly without polluting `raw_prereqs`.

### User Story 2 - Regex-Matched `COURSE` & `OTHER` Prerequisite DAG Generation (Priority: P1)

As an engineering system, I want `prereq_parser.py` to produce valid `course_dag.json` trees where all `COURSE` nodes are matched via regex (including `CHEM 4BL` and `BIOL105`), antirequisite/restriction boilerplate is stripped, and genuine non-course fulfillers are modeled as `{"type": "OTHER", "description": "..."}` inside `AND` and `OR` groups.

**Independent Test**: Parse prerequisite strings such as `MATH 19A`, `CSE 30`, `CSE 101`, `AM 11A`, `AM 170A`, `BME 21L`, and `BIOL 130L` and verify exact `AND`/`OR`/`COURSE`/`OTHER` structures.

### User Story 3 - Course-Only Filtering for OR-Tools & Manual-Note Advising in DAG Solver (Priority: P1)

As a scheduling optimizer (`schedule_solver.py`) and student advisor (`check_course_prerequisites`), I want `OTHER` fulfillers to be easily filtered out for course-only CP-SAT scheduling, while advising tools evaluate `OTHER` conservatively (`False` automatically) and surface them clearly as manual verification notes.

**Independent Test**: Evaluate `MATH 19A` and `AM 170A` with `strip_non_course_prereqs()` in `schedule_solver` vs `evaluate_course_eligibility()` in `dag_solver`.

---

## Requirements

- **FR-001 (DB Schema)**: Add a nullable `description TEXT` column to `courses` in `agent_service/data/academic_catalog.db` (`catalog_dao.py`), including an `ALTER TABLE` migration guard in `init_db()`. Strip whitespace on insert.
- **FR-002 (PISA Scraper)**: Update `pisa_scraper.parse_pisa_detail_page()` to scrape the course description panel into `description` for `LECTURE` rows (`None` when the Description panel is absent or for `DISCUSSION` rows), and generalize enrollment restriction stripping to match `"Enrollment (?:is )?restricted to"`.
- **FR-003 (Clean Ingestion & Tool Reads)**: Default `ingest_pisa` to clear/replace the `courses` table (with `--append` opt-in), keep `data/courses.json` untouched at its 22-course contract, remove the stale duplicate `data/academic_catalog.db`, re-ingest Term 2270 (Winter 2027) cleanly, and update `tools.py` (`find_courses`, `get_course_details`) + `ingest_pisa._sync_to_courses_json` to read `description` instead of `raw_prereqs`.
- **FR-004 (`OTHER` Pydantic Schema)**: Add `OtherOption(type="OTHER", description=...)` to `prereq_models.py` and allow it in `AndGroup`, `OrGroup`, and `Prerequisite.root_group`.
- **FR-005 (Regex & Rule Parser)**: Update `parse_prerequisites_from_db()` to query `WHERE course_code IS NOT NULL AND section_type = 'LECTURE'`. Upgrade `parse_prerequisite_text_rules()` as the primary DAG generator (and update `parse_prerequisite_text_llm` schema/prompt to match) with:
  - Regex `\b([A-Z]{2,5})\s*(\d+[A-Z]*)\b` normalized to `"DEPT NUM"` (supporting `CHEM 4BL`, `CSE 101M`, and `BIOL105 -> BIOL 105`).
  - Stripping antirequisites, enrollment restrictions, and catalog advisory sentences (if stripping leaves empty text, return `{"root_group": {"type": "AND", "courses": []}}`).
  - Proper `; and` / `, and` vs `; or` / `, or` precedence without breaking `"400 or higher"` on `"or"`.
  - Emitting `{"type": "OTHER", "description": "..."}` for genuine non-course fulfillers.
- **FR-006 (Course-Only Filtering vs Advising Evaluation)**: Add `strip_non_course_prereqs()` in `dag_solver.py` for `schedule_solver.py` (dropping `OTHER` nodes from `AND`/`OR` so OR-Tools evaluates course-only prerequisites cleanly). Keep `OTHER` non-auto-verifiable (`False`) in `dag_solver.evaluate_course_eligibility()` and surface `OTHER` items as manual verification notes.

---

## Success Criteria

- **SC-001**: `academic_catalog.db` has zero `courses.json`-corrupted rows in `raw_prereqs`; every scraped lecture section has its course description in `description` and accurate PISA text in `raw_prereqs`.
- **SC-002**: All `"COURSE"` nodes in `course_dag.json` strictly match `^[A-Z]{2,5}\s+\d+[A-Z]*$`; zero descriptions or English prose appear as `"type": "COURSE"`.
- **SC-003**: `CSE 101`, `CSE 30`, `MATH 19A`, `AM 11A`, `BME 21L`, and `BIOL 130L` resolve accurately in regenerated `agent_service/data/course_dag.json`.
- **SC-004**: `schedule_solver.py` filters `OTHER` cleanly via `strip_non_course_prereqs()`, and all `agent_service`, `server`, `client`, and `shared` test suites + linters/typechecks pass.
