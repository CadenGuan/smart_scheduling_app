# Contracts: Scraper, DAG Parser, Solver Filtering & CLI

**Feature**: `005-fix-course-dag-population`  
**Date**: 2026-12-01

---

## 1. `agent_service/agent/pisa_scraper.py`

### `parse_pisa_detail_page(html: str) -> List[Dict[str, Any]]`
- Extracts `description` from the PISA `Description` panel (verified against live PISA DOM) as stripped text (`None` if absent or missing on a course).
- Sets `"description": description_text` on the `LECTURE` record and `"description": None` on all `DISCUSSION` records.
- Splits `Enrollment Requirements` before `"Enrollment restricted to"` OR `"Enrollment is restricted to"` (`re.split(r"Enrollment\s+(?:is\s+)?restricted\s+to", req_text, maxsplit=1, flags=re.I)[0]`) before stripping `"Prerequisite(s):"`.

---

## 2. `agent_service/agent/catalog_dao.py`

### `init_db(db_path: Optional[str] = None) -> None`
- Creates `courses` table with `description TEXT` column.
- If upgrading an existing DB missing `description`, runs `ALTER TABLE courses ADD COLUMN description TEXT`.

### `clear_courses(db_path: Optional[str] = None) -> None`
- Deletes all rows from `courses` inside a transaction (`DELETE FROM courses`), used by `ingest_pisa` in default replace mode.

### `insert_course` / `bulk_insert_courses`
- Include `description` in `INSERT INTO courses (...)` and apply `sanitize_value()` (`.strip()`).

---

## 3. `agent_service/agent/management/commands/ingest_pisa.py`

### CLI Arguments
- Adds `--append` (`action="store_true"`, `default=False`):
  - Default (`append=False`): clears `courses` before inserting freshly scraped PISA records so stale/corrupted seed rows are removed.
  - `--append`: appends without clearing.
- `_sync_to_courses_json`: reads `c.get("description") or f"{code} course offering."` instead of `raw_prereqs`.

---

## 4. `agent_service/agent/prereq_parser.py`

### `COURSE_CODE_RE`
- `re.compile(r"\b([A-Z]{2,5})\s*(\d+[A-Z]*)\b")`
- Extracted course codes are normalized to `f"{dept} {num}"` (e.g., `BIOL105 -> BIOL 105`, `CHEM 4BL -> CHEM 4BL`, `CSE 101M -> CSE 101M`).

### `parse_prerequisite_text_rules(raw_text: str) -> Dict[str, Any]`
- Strips antirequisites, enrollment restrictions, and advisory/catalog-reference sentences (if stripping yields empty text, returns `{"root_group": {"type": "AND", "courses": []}}`).
- Preserves English comparator phrases (`"400 or higher"`, `"or better"`, `"or equivalent"`, `"or comparable"`) rather than splitting on `"or"`.
- Handles `; and` / `, and` vs `; or` / `, or` top-level precedence.
- Emits `{"type": "COURSE", "course": "..."}` for regex-matched course tokens and `{"type": "OTHER", "description": "..."}` for genuine non-course prerequisite fulfillers inside `AND` and `OR` groups.

### `parse_prerequisites_from_db(db_path: str, output_json_path: str = DEFAULT_OUTPUT_JSON, use_offline_parser: bool = True) -> Dict[str, Any]`
- Queries `SELECT course_code, raw_prereqs FROM courses WHERE course_code IS NOT NULL AND section_type = 'LECTURE' ORDER BY (raw_prereqs IS NOT NULL AND TRIM(raw_prereqs) != '') DESC, id ASC` so `DISCUSSION` rows with `None` never shadow lecture prerequisites.

---

## 5. `agent_service/agent/dag_solver.py` & `agent_service/agent/schedule_solver.py`

### `strip_non_course_prereqs(node: Any) -> Any` (in `dag_solver.py`)
- Recursively removes `{"type": "OTHER", ...}` nodes from `AND` / `OR` / `COURSE` trees:
  - `OTHER` -> `None`
  - `COURSE` -> kept if matching `^[A-Z]{2,5}\s+\d+[A-Z]*$`
  - `AND` -> filters out `None` children (empty `AND` means no course prerequisites)
  - `OR` -> filters out `None` children; if empty (all options were `OTHER`), returns `None` so parent `AND` drops it.
- Used by `schedule_solver._is_course_eligible_for_solver()` and `schedule_solver._extract_prereq_codes()`, retiring/replacing the duplicate local `_sanitize_dag_node()` helper in `schedule_solver.py`.

### `is_eligible(node, completed_courses)` & `evaluate_course_eligibility(target_course, completed_courses)` (in `dag_solver.py`)
- `is_eligible({"type": "OTHER", ...}, completed_set)` returns `False` (non-auto-verifiable).
- `format_node_requirements()` formats `OTHER` nodes by `description`.
- `evaluate_course_eligibility()` returns `otherRequirements: List[str]` and includes manual-verification guidance in `message` when `OTHER` nodes exist in the prerequisite tree.

---

## 6. `agent_service/agent/tools.py`

- `find_courses` DB fallback sets `"description": r.get("description") or f"{code_val} course offering."`.
- `get_course_details` formats `Description: {r.get('description') or 'None'}` separately from `Prereqs: {r.get('raw_prereqs') or 'None'}`.
