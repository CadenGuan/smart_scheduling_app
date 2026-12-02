# Quickstart Validation Guide: Deterministic Schedule Modification (`US-2-T-2`)

**Feature**: `007-schedule-modification-pipeline`  
**Date**: 2026-12-02

## Prerequisites

1. Build shared Zod schemas first:
   ```bash
   npm run build --workspace=shared
   ```
2. Ensure Python virtualenv is configured (`agent_service/.venv`) with `academic_catalog.db` containing `CSE 100` concurrent `CSE 100L` requirement (`"CSE 12. Concurrent enrollment in CSE 100L is required."`).

## Validation Scenarios (Mapping US-2-T-2 Scenarios 1–7 & Edge Cases)

### Scenario A — Solver & Tool Contract Verification (`agent_service`)
1. Run Python lint, typecheck, and full test suite with coverage:
   ```bash
   agent_service/.venv/bin/ruff format --check agent_service/agent agent_service/agent_api agent_service/tests
   npm run lint:agent
   npm run typecheck:agent
   npm run test:coverage:agent
   ```
2. Verify automated coverage in `test_schedule_solver.py`, `test_agent_api.py`, and `test_schedule_tools.py` proves:
   - **Scenario 1 (`"I want to take CSE 30"`)**: Locks `CSE 30` and solves schedule within credit cap.
   - **Scenario 2 (`"Replace CSE 30 with CSE 100"`)**: Removes `CSE 30` from `lockedCourses`, adds `CSE 30` to `sessionExcludedCourses`, adds `CSE 100` to `lockedCourses`, forces both `CSE 100` + `CSE 100L`.
   - **Scenario 3 (`"Replace CSE 30 with another course"`)**: Excludes `CSE 30` in `sessionExcludedCourses`; solver picks highest-scoring unlocked alternative without re-picking `CSE 30`.
   - **Scenario 4 (`"Generate a new schedule"`)**: Calls `clear_session_excluded_courses=True`, retains `lockedCourses`, returns `clearedSessionExcludedCourses`, and prompt triggers re-inclusion warning if cleared course re-enters.
   - **Scenario 5 (Conflicting / Over-Credit Request)**: Solver returns `INFEASIBLE` naming conflicting courses or `X-credit limit`; active state stays unchanged.
   - **Scenario 6 (Target Credits Update)**: Changing `targetCredits` uses `<= targetCredits` ceiling; infeasible lower caps fail cleanly.
   - **Scenario 7 (Concurrent Lab)**: `CSE 100` automatically pulls `CSE 100L`.
   - **Permanent Exclusions & Reconciliation**: `add_excluded_courses` removes from `lockedCourses`; `add_locked_courses` overrides `sessionExcludedCourses` and `excludedCourses`.
   - **Tool Isolation**: `get_inspection_tools()` contains `update_preferences` + `solve_schedule_tool` and excludes `create_class_event` + `delete_class_event`.

### Scenario B — Full Turn Rollback & Clear Chat Integration (`server`)
```bash
npx vitest run --root server --exclude tests/agent.test.ts
```
- Verify `server/tests/agentInterruptAndSolver.test.ts` proves:
  - Successful `update_preferences` + `solve_schedule_tool` (`OPTIMAL`) persists `lockedCourses`, `sessionExcludedCourses`, `excludedCourses`, `user_schedule`, and `user_calendar_events`.
  - Subsequent `POST /api/agent/chat` forwards all three lists via `ContextService`.
  - Any turn where `solve_schedule_tool` ends `INFEASIBLE` rolls back **all** `update_preferences` mutations (`lockedCourses`, `sessionExcludedCourses`, `excludedCourses`, `targetCredits`) and leaves `user_schedule` intact.
  - `DELETE /api/agent/messages` clears `sessionExcludedCourses` to `[]` while keeping `lockedCourses` and permanent `excludedCourses` untouched.

### Scenario C — Shared Schema & Client Modal Chips (`shared`, `client`)
```bash
npm run typecheck && npm test --workspace=shared && npm test --workspace=client
```
- Verify `PreferencesModal` renders removable chips for `lockedCourses` (**Pinned Courses**) and permanent `excludedCourses` (**Never Take Courses**), omits `sessionExcludedCourses` from visible UI while preserving it on Save, and passes `UserPreferencesSchema.safeParse`.
