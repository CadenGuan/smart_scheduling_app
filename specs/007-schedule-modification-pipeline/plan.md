# Implementation Plan: Deterministic Schedule Modification & Regeneration Pipeline (`US-2-T-2`)

**Branch**: `007-schedule-modification-pipeline` | **Date**: 2026-12-02 | **Spec**: [spec.md](file:///Users/mac/Documents/Caden/UCSC/Fall2026/CSE115/smart-scheduling/smart_scheduling_app/specs/007-schedule-modification-pipeline/spec.md)  
**Input**: Feature specification from `/specs/007-schedule-modification-pipeline/spec.md`

## Summary

Implement the complete **US-2-T-2** deterministic schedule modification and regeneration pipeline across `shared`, `client`, `server`, and `agent_service`, incorporating `docs/tasks/sprint-4/US-2-T-2.md` and all settled `/grill-me US-2-T-2` design decisions:
1. **Three-List Desired State (`users.preferences`)**: Support `lockedCourses` (mandatory), `sessionExcludedCourses` (temporary replacement/drop exclusions), and `excludedCourses` (permanent "never want to take" exclusions) across `UserPreferencesSchema`, `AssembledContext`, `update_preferences`, `solve_schedule_tool`, `prompt_builder.py`, and Express routes.
2. **Reconciliation & Reset Semantics**: Latest explicit user intent wins across lists; `"Generate a new schedule"` (`clear_session_excluded_courses=True`) and **Clear Chat** (`DELETE /api/agent/messages`) reset `sessionExcludedCourses` to `[]` while preserving `lockedCourses` and `excludedCourses`; explicit full-reset prompts (`clear_locked_courses=True`) clear `lockedCourses` while preserving permanent `excludedCourses`.
3. **Solver-Only Pipeline & Atomic Persistence**: Remove `create_class_event` and `delete_class_event` from `get_inspection_tools()`; keep `update_preferences` + `solve_schedule_tool` as the single canonical pair; keep Pure Desired State regeneration (no soft-pinning of previous unlocked courses); enforce `targetCredits` as `<= targetCredits` and bidirectional concurrent co-reqs (`CSE 100` <-> `CSE 100L`); and rely on Node Express (`agent.routes.ts`) to atomically rewrite `user_schedule`/`user_calendar_events` only on `OPTIMAL`/`FEASIBLE` while rolling back **all** `update_preferences` mutations from any `INFEASIBLE` turn.
4. **Edit Preferences Modal (`PreferencesModal.tsx`)**: Render removable chips for `lockedCourses` (**Pinned Courses**) and permanent `excludedCourses` (**Never Take Courses**) while silently preserving `sessionExcludedCourses` on Save.

## Technical Context

**Language/Version**: Python 3.12 (`agent_service`), TypeScript / Node 22+ (`shared`, `server`, `client`)  
**Primary Dependencies**: OR-Tools CP-SAT (`ortools>=9.11.0`), Django 5, LangChain + `langchain-google-genai`, Zod, React 18, Express, `better-sqlite3`, Vitest, Supertest  
**Storage**: SQLite (`agent_service/data/academic_catalog.db`, `data/app.db` — `users.preferences` JSON + `user_schedule` + `user_calendar_events`)  
**Testing**: `pytest` + `pytest-cov` (`>=70%`), `vitest` + `supertest` (`shared`, `client`, `server`)  
**Target Platform**: Full-stack web application + Python Django advisor microservice  
**Project Type**: Multi-workspace monorepo (`shared`, `server`, `client`, `agent_service`)  
**Performance Goals**: CP-SAT solve `< 2s`; Express SQLite transaction `< 20ms`; UI chip state updates `< 16ms`  
**Constraints**: No direct `create_class_event`/`delete_class_event` tool exposure in `get_inspection_tools()`; Node Express sole atomic writer to `user_schedule`; full preference & calendar rollback on `INFEASIBLE`; preserve compatibility with `US-2-T-1` (`solve_schedule_tool` name & `update_schedule_preferences` backward compat if needed)  
**Scale/Scope**: Single-user session preferences in `users.preferences` (`~2,796` Term 2270 catalog sections)

## Constitution Check

*GATE: Checked before Phase 0 research and re-checked post Phase 1 design.*
- `.specify/memory/constitution.md` retains starter template placeholders (no project-specific constitutional overrides defined).
- Engineering & verification gates observed from repository tooling:
  - **Shared Contracts First**: Build `shared` (`npm run build --workspace=shared`) before `server`/`client` typecheck and Vitest so updated `UserPreferencesSchema` propagates cleanly.
  - **Atomic Safety**: Python remains side-effect free on `user_schedule`; Node Express commits schedule + preference changes only when `solverStatus !== 'INFEASIBLE'`.
  - **Test-First / Coverage**: Every new rule (`sessionExcludedCourses`, `excludedCourses`, cross-list reconciliation, Scenario 1–7 solver/agent behavior, `INFEASIBLE` full rollback, `PreferencesModal` chips, removal of `create_class_event`/`delete_class_event` from `get_inspection_tools()`) covered by automated tests; `pytest` coverage stays `>= 70%`; `ruff`, `mypy`, `tsc`, and `vitest` pass with 0 failures.

*Post-Phase-1 Re-check*: All contracts in `data-model.md`, `contracts/regeneration-pipeline.md`, and `quickstart.md` satisfy the gates above with zero unjustified complexity.

## Project Structure

### Documentation (this feature)

```text
specs/007-schedule-modification-pipeline/
├── spec.md                              # Feature specification (US-2-T-2)
├── plan.md                              # This file
├── research.md                          # Phase 0 decisions & rationale
├── data-model.md                        # Phase 1 Desired State & tool schemas
├── quickstart.md                        # Phase 1 end-to-end validation scenarios
└── contracts/
    └── regeneration-pipeline.md         # Tool, API, and UI interface contracts
```

### Source Code (repository root)

```text
shared/
├── src/user.schema.ts                   # lockedCourses, sessionExcludedCourses, excludedCourses
└── tests/user.schema.test.ts            # Schema validation tests

client/
├── src/components/layout/PreferencesModal.tsx  # Removable Pinned / Never-Take chips + silent sessionExcludedCourses preservation
└── tests/preferencesModal.test.ts       # Chip rendering, removal, and Save payload tests

server/
├── src/services/context.service.ts      # Forward lockedCourses, sessionExcludedCourses, excludedCourses to Django
├── src/routes/agent.routes.ts           # Full INFEASIBLE preference rollback + DELETE /messages clears sessionExcludedCourses
├── src/routes/users.routes.ts           # Verify/preserve empty lockedCourses: [] and excludedCourses: [] arrays on PUT /:id and PUT /:id/preferences
└── tests/agentInterruptAndSolver.test.ts # Integration tests for locks, exclusions, rollback, Clear Chat reset, and empty-array PUT persistence

agent_service/
├── agent/tools.py                       # update_preferences reconciliation/reset, solve_schedule_tool exclusions, remove legacy CRUD tools from get_inspection_tools()
├── agent/schedule_solver.py             # Enforce excludedCourses banning alongside requiredCourses, credit cap, concurrent co-reqs
├── agent_api/prompt_builder.py          # Golden System Prompt Rules 1–6 + Scenario 4 re-inclusion notice + 3-list display
└── tests/
    ├── test_agent_api.py                # Fix set_tool_context signature + test exclusion/reconciliation/Scenario 4 prompt & tool behavior
    ├── test_schedule_solver.py          # Test excludedCourses banning, replace/fresh-gen determinism, concurrent labs, credit/conflict errors
    └── test_schedule_tools.py           # Update get_inspection_tools() assertions for removed create_class_event/delete_class_event
```

**Structure Decision**: Multi-workspace architecture preserving clear separation between TypeScript validation/persistence (`shared`, `server`, `client`) and Python LLM/CP-SAT orchestration (`agent_service`), matching existing repository layout.

## Complexity Tracking

No Constitution violations requiring exceptions.
