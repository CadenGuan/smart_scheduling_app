# Implementation Plan: Post-Completed-Courses Rebuild, DB-Only Suggestions, Remove Minor & Live Pinned Sync

**Branch**: `008-profile-cleanup-and-guardrails` | **Date**: 2026-12-02 | **Spec**: [spec.md](file:///Users/mac/Documents/Caden/UCSC/Fall2026/CSE115/smart-scheduling/smart_scheduling_app/specs/008-profile-cleanup-and-guardrails/spec.md)  
**Input**: Feature specification from `/specs/008-profile-cleanup-and-guardrails/spec.md`

## Summary

Deliver four targeted end-to-end fixes across `shared`, `server`, `client`, and `agent_service`:
1. **Completed-Courses Macro Pivot**: Include normalized `majorRequirementsTaken` diffs in `CalendarService.handleMacroHardPivot` (`PreferenceSyncService.applyChange`, `users.routes.ts`, `SchedulePivotChangeSchema`, `AgentWorkspace.tsx`), and automatically prune newly completed courses out of `lockedCourses` so updating courses taken in Edit Preferences triggers automatic regeneration cleanly.
2. **Database-Only Course Suggestions**: Add `catalog_dao.get_offered_course_codes()` over `academic_catalog.db`; disable `data/courses.json` fallbacks in live `search_course_catalog` and `agent.py` whenever the catalog DB is populated; annotate unoffered courses returned from DAG/Chroma lookups; and enforce an LLM response verification/re-prompt guard against `academic_catalog.db`.
3. **Remove `minor`**: Strip `minor` from `shared` Zod schemas (`UserProfileSchema`, `UpdateUserProfileSchema`, `OnboardingStep1Schema`), `client` UI (`PreferencesModal`, `OnboardingPage`), `server` APIs/services/queries, and `agent_service` (`prompt_builder.py`, `tools.py`, `mock_agent.py`), while leaving the unused SQLite `minor` column nullable for local DB compatibility.
4. **Live Pinned-Course Sync**: Return `updatedPreferences` from `POST /api/agent/chat` and `DELETE /api/agent/messages`, immediately update `DashboardPage` (`state.user` + `useAuthStore`) after agent turns, tighten `prompt_builder.py` / `tools.py` for additive `"I want to take X too"` prompts, and sync explicitly requested `solve_schedule_tool(required_courses=...)` additions into `update_preferences(add_locked_courses=...)` when feasible.

## Technical Context

**Language/Version**: TypeScript / Node 22+ (`shared`, `server`, `client`), Python 3.12 (`agent_service`)  
**Primary Dependencies**: Zod, Express, React 18, Zustand, `better-sqlite3`, Django 5, LangChain + `langchain-google-genai`, OR-Tools CP-SAT, Vitest, Supertest, Pytest  
**Storage**: SQLite (`agent_service/data/academic_catalog.db`, `data/app.db`)  
**Testing**: `vitest` (`shared`, `client`), `vitest` + `supertest` (`server`), `pytest` + `pytest-cov`, `ruff`, `mypy`, `tsc`  
**Target Platform**: Full-stack web app + Django agent service  
**Project Type**: Multi-workspace monorepo (`shared`, `server`, `client`, `agent_service`)  
**Performance Goals**: Profile/DB code set query `< 5ms`; max 1 extra corrective LLM hop only if LLM emits unoffered course codes  
**Constraints**: Preserve existing `find_courses` mock tests when catalog DB isn't targeted directly; preserve order-insensitive completed-course comparisons so unchanged saves don't clear schedules; keep unused `users.minor` DB column compatible with existing local `data/app.db` files  
**Scale/Scope**: Single-student preferences/profile updates across React, Express, and Django

## Constitution Check

*GATE: Checked before Phase 0 research and re-checked post Phase 1 design.*
- `.specify/memory/constitution.md` retains starter template placeholders (no project-specific constitutional overrides defined).
- Standard repo quality gates apply: rebuild `shared` before `server`/`client` typechecks & tests; update affected unit/integration tests across all 4 workspaces; pass `ruff check`, `ruff format --check`, `mypy`, `pytest --cov-fail-under=70`, `tsc --noEmit`, and Vitest suites cleanly.

*Post-Phase-1 Re-check*: All entities and interface changes in `data-model.md` and `contracts/sync-and-guardrails.md` comply with repo gates cleanly without schema-breaking SQLite migrations.

## Project Structure

### Documentation (this feature)

```text
specs/008-profile-cleanup-and-guardrails/
├── spec.md                              # Feature specification (4 user requests)
├── plan.md                              # This file
├── research.md                          # Phase 0 codebase investigation & decisions
├── data-model.md                        # Phase 1 entity & DTO deltas
├── quickstart.md                        # Phase 1 end-to-end validation scenarios
└── contracts/
    └── sync-and-guardrails.md           # API, tool, and UI contracts
```

### Source Code (repository root)

```text
shared/
├── src/agent.schema.ts                  # Add 'majorRequirementsTaken' pivot field + updatedPreferences in AgentChatResponse / ClearChatResponse
├── src/user.schema.ts                   # Remove minor from UserProfileSchema & UpdateUserProfileSchema
├── src/onboarding.schema.ts             # Remove minor from OnboardingStep1Schema
└── tests/user.schema.test.ts            # Update profile schema tests without minor

client/
├── src/pages/OnboardingPage.tsx         # Remove Minor input & state
├── src/components/layout/PreferencesModal.tsx # Remove Minor input, state & save field
├── src/components/dashboard/AgentWorkspace.tsx # Add 'majorRequirementsTaken' label + pass updatedPreferences on chat & clear
├── src/pages/DashboardPage.tsx          # Sync user.preferences + useAuthStore when chat/clear returns updatedPreferences (or refetch profile)
└── tests/
    ├── preferencesModal.test.ts         # Remove minor tests; verify PreferencesModal opens with live updated lockedCourses
    ├── agentWorkspace.test.ts           # Remove minor from mock user + test 'majorRequirementsTaken' rebuild prompt
    └── dashboardIntegration.test.ts     # Remove minor + test completed-courses rebuild & live pinnedCourses modal sync

server/
├── src/db/queries/userQueries.ts        # Remove minor from updateUserProfile/create inputs (keep nullable column untouched in schema.sql)
├── src/routes/users.routes.ts           # Prune completed courses from lockedCourses, pass majorRequirementsTaken to PreferenceSyncService, omit minor
├── src/routes/agent.routes.ts           # Return updatedPreferences from POST /chat and DELETE /messages
├── src/services/auth.service.ts         # Omit minor from AuthResult DTO
├── src/services/progress.service.ts     # Omit minor from completion user insert
├── src/services/context.service.ts      # Omit minor from AssembledContext.student
├── src/services/preferenceSync.service.ts # Accept newMajorRequirementsTaken + 'majorRequirementsTaken' label
├── src/services/calendar.service.ts     # Detect majorRequirementsTaken changes in handleMacroHardPivot
└── tests/
    ├── preferences.contract.test.ts     # Remove minor assertions + verify majorRequirementsTaken triggers pivot & lockedCourses pruning
    └── agentInterruptAndSolver.test.ts  # Verify POST /chat & DELETE /messages return updatedPreferences

agent_service/
├── agent/catalog_dao.py                 # Add get_offered_course_codes(db_path=None) -> set[str]
├── agent/tools.py                       # DB-only search_course_catalog when DB populated; annotate unoffered codes; remove minor from inspect_student_profile
├── agent/agent.py                       # DB-only fallback + unoffered-course response guard/retry + additive locked_courses sync when solve_schedule_tool succeeds
├── agent/mock_agent.py                  # Remove minor wording
├── agent_api/prompt_builder.py          # Remove Minor profile line; reinforce DB-only rule & additive add_locked_courses usage
└── tests/
    ├── test_agent_api.py                # Test unoffered course guard, additive "I want to take CSE 107 too" lock sync, DB-only search, no minor
    └── test_catalog_dao.py              # Test get_offered_course_codes()
```

**Structure Decision**: Extends the existing `shared` / `server` / `client` / `agent_service` boundaries cleanly with atomic shared schema types first.

## Complexity Tracking

No Constitution violations requiring exceptions.
