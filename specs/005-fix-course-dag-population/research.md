# Research & Technical Decisions: Fix Course DAG Population

**Feature**: `005-fix-course-dag-population` (`docs/tasks/sprint-4/US-1-T-1.md`)  
**Date**: 2026-12-01

---

## 1. Root Cause of `raw_prereqs` Pollution & Empty `CSE 30` DAG

### Empirical Findings from Codebase & SQLite Inspection
1. Inspecting `agent_service/data/academic_catalog.db` (2,611 rows: 1,398 `LECTURE`, 1,213 `DISCUSSION`) showed that rows `id = 1..22` were seeded from `data/courses.json` with course **descriptions** stored in the `raw_prereqs` column (`CSE 101`, `CSE 115A`, `CSE 130`, `CSE 12 - 01`, `CSE 102`, `ART 10F`, etc.), whereas scraped PISA rows (`id > 22`, such as `CSE 12 - 02`) contain genuine PISA requirement strings.
2. In `agent_service/agent/catalog_dao.py`, `SCHEMA_SQL` has no `description` column. Consequently, `tools.py` (`find_courses` fallback) and `ingest_pisa.py` (`_sync_to_courses_json`) mapped `raw_prereqs` into `"description"`.
3. `prereq_parser.parse_prerequisites_from_db()` executes `SELECT DISTINCT course_code, raw_prereqs FROM courses WHERE course_code IS NOT NULL` without `section_type = 'LECTURE'`. In `academic_catalog.db`, `CSE 30`'s `01A` `DISCUSSION` row (`raw_prereqs = None`) appeared before `01` `LECTURE`, causing `CSE 30` in `course_dag.json` to have `{"root_group": {"type": "AND", "courses": []}}`.

### Decision
- Add `description TEXT` to `courses` in `catalog_dao.py` with an automatic `ALTER TABLE` check in `init_db()` for existing DBs.
- Scrape PISA's `Description` panel cleanly onto `LECTURE` rows (`None` for `DISCUSSION` rows).
- Update `ingest_pisa` to clear/replace `courses` by default (`--append` optional), remove the stale duplicate `data/academic_catalog.db`, keep `data/courses.json` at its 22-course contract (`shared/tests/calendar.schema.test.ts`), and perform a clean live PISA Term 2270 re-ingest.
- Restrict `parse_prerequisites_from_db()` to `WHERE course_code IS NOT NULL AND section_type = 'LECTURE'` (ordering `raw_prereqs IS NOT NULL DESC` or preferring non-empty strings so a missing section doesn't mask populated ones).

### Alternatives Considered
- **Backfilling descriptions onto existing rows without wiping**: Rejected because rows `1..22` still have synthetic `courses.json` descriptions in `raw_prereqs` and synthetic `class_number` values (`cse-102-s27`).

---

## 2. PISA HTML `Description` Panel & Restriction Extraction

### Decision
- On UCSC PISA class detail pages, Bootstrap panels follow `<div class="panel panel-default"><div class="panel-heading"><h2>{Panel Title}</h2></div><div class="panel-body">...</div></div>`.
- Update `parse_pisa_detail_page()` in `agent_service/agent/pisa_scraper.py` to locate `soup.find(lambda el: el.name in ("h2", "h3") and bool(re.search(r"^\s*Description\s*$", el.get_text(), re.I)))`, traverse `.find_parent("div", class_="panel")` -> `.find("div", class_="panel-body")`, and extract stripped text as `description` (verified against live PISA HTML during ingestion).
- Also fix `Enrollment Requirements` restriction stripping from literal `"Enrollment restricted to"` to `re.split(r"Enrollment\s+(?:is\s+)?restricted\s+to", ...)` since live PISA data frequently uses `"Enrollment is restricted to..."` (observed across `AM`, `ANTH`, `ART`, `APLX`).

---

## 3. Course Code Regex & Non-Course `OTHER` Parsing

### Empirical Findings from Real PISA `raw_prereqs`
Scanning the 997 scraped lecture requirement rows in `academic_catalog.db` uncovered real formatting variants missed by `\b([A-Z]{2,5}\s+\d+[A-Z]?)\b`:
- **Multi-letter suffixes**: `CHEM 4BL` in `BME 21L` and `CHEM 8L` (truncated to `CHEM 4B` by `[A-Z]?`).
- **Missing spaces**: `BIOL105`, `BIOE109`, `BIOL130`, `CHEM160J` in `BIOE 137`, `BIOL 130L`, `CHEM 160K`.
- **Comma-joined top-level AND**: `"MATH 19B or MATH 20B, and AM 10 or MATH 21."` (`AM 20`) uses `", and "` between two `OR` clauses with no semicolon.
- **Semicolon-or chains & `"X or higher"`**: `"MATH 3; or mathematics placement (MP) score of 400 or higher; or qualifying AP exam. See the UCSC Exam Equivalency Chart..."` (`MATH 19A`) uses `"; or"` (should produce top-level `OR`, not `AND`) and `"400 or higher"` (must not split on `"or"`).
- **Antirequisites inside `raw_prereqs`**: `"Students who have already taken MATH 11A or MATH 19A should not take this course.  score of 300 or higher..."` (`AM 11A`) and `"Students cannot receive credit for this course and APLX 235."` (`APLX 135`).

### Decision
- Use `COURSE_CODE_RE = re.compile(r"\b([A-Z]{2,5})\s*(\d+[A-Z]*)\b")` and normalize extracted matches to `f"{dept.upper()} {num.upper()}"` (excluding false positives if lowercase/prose).Wait: keep case-sensitive `[A-Z]{2,5}` on cleaned text so common English words aren't matched unless uppercase department prefix (verified: UCSC department codes are always uppercase in PISA).
- Pre-clean in `parse_prerequisite_text_rules()` by stripping:
  1. Antirequisite sentences (`Antirequisite[s]?:...`, `Students who have already taken ... should not take this course\.?`, `Students (?:cannot|may not) (?:enroll|receive credit).*?(?:\.|$)`, `Credit not given.*?(?:\.|$)`).
  2. Enrollment restrictions (`Enrollment (?:is )?restricted to.*?(?:\.|$)`).
  3. Advisory / boilerplate (`Recommended for.*?(?:\.|$)`, `See the UCSC Exam Equivalency Chart.*?(?:\.|$)`, `[A-Z0-9\s]+ recommended\.?`, `Prerequisite courses? waived.*?(?:\.|$)`).
- Clause splitting & `OR`/`AND` grouping:
  - Split major clauses on `;` AND on `,?\s+and\s+(?=[A-Z]{2,5}\s*\d|a\s+score|satisfaction|two|three)` / `;?\s+or\s+` carefully while keeping track of whether `; or` joins an `OR` chain at the root (`MATH 19A` -> `root_group.type = "OR"` when all major clauses are `; or`-joined!).
  - Do **not** split `"X or higher"` / `"or better"` / `"or equivalent"` / `"or comparable"` on `\bor\b` into separate `OTHER` nodes; keep `"mathematics placement (MP) score of 400 or higher"` / `"a score of 400 or higher on the mathematics placement examination (MPE)"` intact as one `{"type": "OTHER", "description": "..."}` leaf!
  - Whenever an atomic branch has regex course matches, emit `{"type": "COURSE", "course": ...}` for each course match; when an atomic branch has no course code and matches a genuine non-course fulfiller (not empty/boilerplate), emit `{"type": "OTHER", "description": clean_clause}`.
- Add `OtherOption` to `prereq_models.py` (`type: Literal["OTHER"] = "OTHER"`, `description: str`) and update `parse_prerequisite_text_llm` prompt/schema for parity, while using the deterministic regex/rule parser as the primary generator for `course_dag.json`.

---

## 4. `OTHER` Filtering (`schedule_solver.py`) vs Advising (`dag_solver.py`)

### Decision
- **`dag_solver.strip_non_course_prereqs(node)`** (and `filter_course_only_dag(dag)` convenience wrapper):
  - Recursively strips `{"type": "OTHER", ...}` nodes from `AND` and `OR` groups:
    - `COURSE` -> kept if code matches `^[A-Z]{2,5}\s+\d+[A-Z]*$`
    - `OTHER` -> returns `None`
    - `AND` -> keeps non-`None` stripped children; if list becomes empty, returns `{"type": "AND", "courses": []}` (course-eligible)
    - `OR` -> keeps non-`None` stripped children; if an `OR` only had `OTHER` options (becomes empty), returns `None` so it doesn't artificially fail a parent `AND` when sending course-only rules to `schedule_solver`.
- **`schedule_solver.py`**: Calls `strip_non_course_prereqs()` before `_extract_prereq_codes()` and `is_eligible()`, ensuring OR-Tools CP-SAT checks strictly course-only prerequisites and supports multi-letter suffixes (`CHEM 4BL`, `CSE 101M`).
- **`dag_solver.py` (`is_eligible`, `evaluate_course_eligibility`, `format_node_requirements`)**:
  - `is_eligible({"type": "OTHER", ...}, completed_courses)` returns `False` (never assumes a student passed MPE/AP/consent without verification).
  - `format_node_requirements()` renders `OTHER` cleanly by its `description` text (e.g. `[Other: a score of 400 or higher on MPE]`).
  - `evaluate_course_eligibility()` detects `OTHER` items inside the tree and includes a clear manual-verification note in its `message` / `otherRequirements` list alongside `unmetPrerequisites`.
