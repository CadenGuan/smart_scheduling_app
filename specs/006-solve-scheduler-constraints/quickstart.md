# Quickstart Validation Guide: US-2-T-1 (`006-solve-scheduler-constraints`)

## Prerequisites
- Clean Term `2270` `agent_service/data/academic_catalog.db` & `agent_service/data/course_dag.json` from `US-1-T-1`.
- Regenerated `agent_service/data/degree_course_groups.json` via `manage.py ingest_degrees`.
- Python virtualenv (`agent_service/.venv`) with `pytest`, `ortools`, `ruff`, `mypy`.

## Validation Commands

1. **Generate & verify structured degree groups + ChromaDB**:
   - Run `agent_service/.venv/bin/python agent_service/manage.py ingest_degrees --fixture-path agent_service/tests/fixtures/cs_bs.html --force-mock` (or live crawl).
   - Confirm `agent_service/data/degree_course_groups.json` maps `Computer Science B.S.` lower-division (`1000`), upper-division (`800`), comprehensive (`600`), DC (`500`), and electives (`400`).

2. **Run Python agent & OR-Tools test suite (with coverage)**:
   - Run `npm run test:coverage:agent`
   - Verify acceptance tests pass (`>= 70%` coverage), including:
     - DAG depth tiebreaking (`CSE 30` > `CSE 40` within score `1000`)
     - `"I want to take CSE 101"` (offered vs unoffered hard failure)
     - Conflicting required courses -> `INFEASIBLE`
     - Lexicographic CP-SAT priority (`ge_slots` -> literal group scores -> `geTopicScores` -> `calculate_dag_depth()` -> soft `|actual_gap - preferredGapMinutes|`)
     - GE interrupt trigger, topic description lookup (`"Harry Potter"`), specific course (`"PHIL 10"`) + GE decrement, `"no preference"`, and unrelated question cancellation
     - ChromaDB Microbiology B.S. query (`"Can I take STAT 5 instead of STAT 7/STAT 7L?"`)

3. **Run Shared, Client & Server Vitest/Supertest suites**:
   - Run `npm run build --workspace=shared && npm run test --workspace=shared`
   - Run `npm run test --workspace=client` (verifies `PreferencesModal` GE slider default `1`, auto-`0` when GEs complete, and `preferredTimeGapMinutes` UI)
   - Run `npx vitest run --root server --exclude tests/agent.test.ts` (verifies Express `/api/agent/chat` interrupt metadata persistence, non-destructive `INFEASIBLE` schedule handling, and `desiredGeCount` server auto-zero normalization)

4. **Static Analysis & Typechecks**:
   - Run `npm run typecheck`, `npm run lint:agent`, `agent_service/.venv/bin/ruff format --check agent_service/agent agent_service/agent_api agent_service/tests`, and `npm run typecheck:agent` on modified files.
