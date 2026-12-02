# Phase 0 Research: Deterministic Schedule Modification & Regeneration (`US-2-T-2`)

**Feature**: `007-schedule-modification-pipeline`  
**Date**: 2026-12-02

## Architectural Decisions (Settled via Codebase Inspection + `/grill-me US-2-T-2`)

### 1. Regeneration Pipeline Ownership & Legacy Manual Tool Removal
- **Decision**: Keep Node Express (`server/src/routes/agent.routes.ts`) as the atomic DB writer executing `user_schedule` and `user_calendar_events` replacement **only** when `solverStatus` is `OPTIMAL` or `FEASIBLE`, and remove `create_class_event` and `delete_class_event` from `get_inspection_tools()` in `agent_service/agent/tools.py`.
- **Rationale**: `docs/tasks/sprint-4/US-2-T-2.md` forbids manual agent schedule edits and requires Scenario 5 (`"The active schedule remains unchanged"`) on `INFEASIBLE`. Having Python clear `user_schedule` *before* running the solver risks destroying the user's active schedule on `INFEASIBLE` or transient failures, and exposes loopback HTTP/auth edge cases. Keeping atomic post-solve replacement in Express guarantees safety while removing `create_class_event`/`delete_class_event` from `get_inspection_tools()` prevents the LLM from bypassing the solver.
- **Alternatives Considered**: (a) Keeping legacy tools as fallbacks (rejected: LLM continues bypassing the solver); (b) Having Python `DELETE` then `POST` to `/api/user_schedule` directly (rejected: non-atomic, breaks Scenario 5 on infeasible runs).
- **Note on Existing Tests**: Direct function unit tests in `agent_service/tests/test_schedule_tools.py` can either keep testing the helper functions directly (if retained as internal/unregistered functions) while updating lines 97–98 to assert `create_class_event` and `delete_class_event` are **excluded** from `get_inspection_tools()`.

### 2. Storage & Reset Lifecycle for Session vs. Permanent Exclusions
- **Decision**: Store both `sessionExcludedCourses` (temporary replacements/drops) and `excludedCourses` (permanent `"never want to take"` exclusions) alongside `lockedCourses` inside `users.preferences` JSON (`shared/src/user.schema.ts`). Auto-clear `sessionExcludedCourses` to `[]` on `"Generate a new schedule"` (`update_preferences(clear_session_excluded_courses=True)`) **and** on `"Clear Chat"` (`DELETE /api/agent/messages` in `agent.routes.ts`), while permanent `excludedCourses` persists until explicitly removed.
- **Rationale**: Codebase inspection confirmed SQLite table `user_settings` only stores Google Calendar sync flags (`sync_enabled`, `is_connected_to_google`, `updated_at`), while all scheduling preferences (`targetCredits`, `desiredGeCount`, `lockedCourses`, `breaksPreference`, etc.) live in `users.preferences`. Express conversation turns are stateless per HTTP call, so storing `sessionExcludedCourses` in `users.preferences` ensures persistence across multi-turn chat while cleanly tying its lifecycle to explicit fresh-generation and clear-chat boundaries.
- **Alternatives Considered**: (a) Single `excludedCourses` list (rejected: loses ability to distinguish `"Replace CSE 30"` from `"I never want to take CSE 30"`); (b) Altering SQLite `user_settings` DDL (rejected: unnecessary schema migration splitting scheduling prefs across two tables).

### 3. Fresh Schedule vs. Locked Courses Behavior
- **Decision**: `"Generate a new schedule"` clears `sessionExcludedCourses` while retaining `lockedCourses` (matching Scenario 4 where `CSE 100` remains locked and `CSE 30` may return alongside it). Only explicit unlock/from-scratch reset prompts pass `clear_locked_courses=True` to clear `lockedCourses` (still retaining permanent `excludedCourses`). When non-empty `sessionExcludedCourses` is cleared, `update_preferences` returns `clearedSessionExcludedCourses` so the LLM notifies the user if any cleared course re-entered the solver's schedule.
- **Rationale**: Matches Scenario 4 acceptance criteria without sacrificing a user's explicit request to drop all locks when starting over completely.
- **Alternatives Considered**: Always clearing or always retaining `lockedCourses` on every reset prompt (rejected: breaks either Scenario 4 or intentional unlock-all resets).

### 4. Unlocked Courses Strategy (Pure Desired State)
- **Decision**: Every solver invocation rebuilds deterministically from `lockedCourses` (mandatory) + `sessionExcludedCourses ∪ excludedCourses` (forbidden) + degree group weights (`1000/800/600/500/400/10`) + `calculate_dag_depth()`, without soft-pinning previously generated unlocked courses.
- **Rationale**: Guarantees 100% deterministic, reproducible schedules driven strictly by Desired State and degree priority, eliminating accidental stale schedule lock-in.
- **Alternatives Considered**: Small objective tiebreaker bonus on current calendar courses, or auto-locking generated courses (rejected: violates Desired State regeneration design and makes `"Replace X with another course"` dependent on transient history).

### 5. Canonical Tool Pair & Cross-List Reconciliation
- **Decision**: Keep `update_preferences` + `solve_schedule_tool` as the single canonical tool pair (avoiding duplicate `generate_schedule` alias and preserving existing `US-2-T-1` tests). Reconcile lists on write so latest explicit intent wins: locking a course removes it from both `sessionExcludedCourses` and `excludedCourses`; excluding/replacing/removing a course removes it from `lockedCourses`.
- **Rationale**: Prevents contradictory solver states (`required_courses ∩ excluded_courses != ∅`) and keeps Gemini's tool binding unambiguous.
- **Alternatives Considered**: Renaming `solve_schedule_tool` -> `generate_schedule` across tests/routes (rejected: needless churn breaking `US-2-T-1` checks) or exposing both (rejected: confuses LLM tool selection).

### 6. Credit Cap Ceiling & Full Turn Rollback on `INFEASIBLE`
- **Decision**: Keep `targetCredits` as a hard upper ceiling (`<= target_credits`), failing `INFEASIBLE` if locked courses + mandatory co-reqs exceed `targetCredits` or time constraints conflict. In `agent.routes.ts`, when `usedOrtoolsSolver && solverStatus === 'INFEASIBLE'`, roll back **all** `update_preferences` mutations from that turn (not just `lockedCourses`), preserving both the active calendar and prior valid preferences.
- **Rationale**: Prevents broken partial state (e.g., setting `targetCredits: 10` below 12 locked credits) from poisoning subsequent turns.
- **Alternatives Considered**: Rolling back only `lockedCourses` and `sessionExcludedCourses` (rejected: `targetCredits` or `excludedCourses` changes from failed turns could leave subsequent turns infeasible).

### 7. `PreferencesModal` UI Exposure
- **Decision**: Render removable chips in `PreferencesModal.tsx` for `lockedCourses` (**Pinned Courses**) and permanent `excludedCourses` (**Never Take Courses**) so users can unpin or un-exclude courses visually, while silently preserving `sessionExcludedCourses` in `handleSubmit`.
- **Rationale**: Ensures UI preference saves never silently discard chat-configured locks/exclusions while keeping transient session replacements unobtrusive.
- **Alternatives Considered**: Hiding all three in UI or exposing transient `sessionExcludedCourses` in the modal (rejected: poor UX visibility for permanent/pinned settings vs. unnecessary UI clutter for transient session exclusions).
