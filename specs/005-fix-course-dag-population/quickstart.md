# Quickstart & Validation Guide: Fix Course DAG Population

**Feature**: `005-fix-course-dag-population` (`docs/tasks/sprint-4/US-1-T-1.md`)

---

## 1. Clean PISA Re-Ingest & DAG Regeneration

Run inside `agent_service/`:

```bash
cd agent_service
# 1. Replace academic_catalog.db with clean Term 2270 PISA data (includes description column)
.venv/bin/python manage.py ingest_pisa --term 2270

# 2. Regenerate course_dag.json from LECTURE raw_prereqs using regex + OTHER parser
.venv/bin/python manage.py parse_prereq_dag --use-offline-parser
```

*(Ensure any stale duplicate `data/academic_catalog.db` at repo root is removed so `agent_service/data/academic_catalog.db` is the sole SQLite catalog source; keep `data/courses.json` unchanged.)*

---

## 2. Database & DAG Verification Checks

```bash
# Verify description column exists and CSE 101 raw_prereqs is NOT a course description
sqlite3 agent_service/data/academic_catalog.db \
  "SELECT course_code, section, substr(description, 1, 50), substr(raw_prereqs, 1, 60) FROM courses WHERE course_code IN ('CSE 101', 'CSE 30', 'MATH 19A') AND section_type='LECTURE';"

# Verify CSE 101, CSE 30, MATH 19A, BME 21L in regenerated course_dag.json
.venv/bin/python -c "
import json
dag = json.load(open('data/course_dag.json'))
for k in ['CSE 101', 'CSE 30', 'MATH 19A', 'BME 21L', 'BIOL 130L']:
    print(k, '->', json.dumps(dag.get(k)))
"
```

Expected outcomes:
- `CSE 101` has its catalog description in `description` and real course prerequisites in `raw_prereqs` and `course_dag.json`.
- `CSE 30` has non-empty prerequisites in `course_dag.json` (`OR(CSE 20, BME 160)` AND `OR(MATH 3, ..., OTHER("a score of 400 or higher on the mathematics placement examination (MPE)"))`).
- `MATH 19A` is `OR([COURSE("MATH 3"), OTHER("mathematics placement (MP) score of 400 or higher"), OTHER("qualifying AP exam")])` with zero bogus `"higher"` or `"COURSE"` prose nodes.
- `BME 21L` preserves `"CHEM 4BL"` and `BIOL 130L` preserves `"BIOL 130"`.

---

## 3. Automated Test & Quality Gates

```bash
# Python test suite & coverage (>= 70% threshold, targeting >= 80%)
npm run test:coverage:agent

# Python lint & mypy typecheck
npm run lint:all
npm run typecheck:all

# TypeScript tests (ensure data/courses.json contract and server/client tests stay green)
npm run test
```
