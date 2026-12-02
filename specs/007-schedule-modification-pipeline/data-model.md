# Phase 1 Data Model: Schedule Modification & Regeneration Pipeline (`US-2-T-2`)

**Feature**: `007-schedule-modification-pipeline`  
**Date**: 2026-12-02

## Entities & Schemas

### 1. `UserPreferences` (`shared/src/user.schema.ts` -> stored in SQLite `users.preferences` JSON)

| Field | Type | Default / Optionality | Purpose & Lifecycle |
|---|---|---|---|
| `lockedCourses` | `string[]` | `optional` (treated as `[]`) | Mandatory course codes forced in every `solve_schedule_tool` call. Retains across `"Generate a new schedule"`; cleared only on explicit remove/replace or `clear_locked_courses=True`; editable as **Pinned Courses** chips in `PreferencesModal`. |
| `sessionExcludedCourses` | `string[]` | `optional` (treated as `[]`) | Session-scoped forbidden courses added on `"Replace A"` / `"Remove A"`. Resets to `[]` on `clear_session_excluded_courses=True` (`"Generate a new schedule"`) and on `DELETE /api/agent/messages` (**Clear Chat**). Silently preserved by `PreferencesModal` Save. |
| `excludedCourses` | `string[]` | `optional` (treated as `[]`) | Permanent `"never want to take"` exclusions added on `"I never want to take A"`. Never cleared by `"Generate a new schedule"` or Clear Chat; removed only via explicit request (`remove_excluded_courses`), re-locking (`add_locked_courses`), or clicking `×` on **Never Take Courses** chips in `PreferencesModal`. |

*Existing fields retained unchanged*: `targetTerm`, `targetCredits`, `preferredFreeDays`, `earliestStartTime`, `latestEndTime`, `maxBackToBackHours`, `desiredGeCount`, `preferredTimeGapMinutes`, `geStatus`, `breaksPreference`.

### 2. Normalization & Reconciliation Rules (`_apply_preference_updates`)

1. All course inputs are normalized via `_normalize_course_codes` (`"cse  30"` -> `"CSE 30"`), de-duplicated preserving order.
2. **Cross-List Reconciliation (Latest Intent Wins)**:
   - Adding `C` to `lockedCourses` removes `C` from `sessionExcludedCourses` and `excludedCourses`.
   - Adding `C` to `sessionExcludedCourses` removes `C` from `lockedCourses`.
   - Adding `C` to `excludedCourses` removes `C` from `lockedCourses` (and optionally drops redundant `C` from `sessionExcludedCourses`).
3. **Clear Flags**:
   - `clear_session_excluded_courses=True`: sets `sessionExcludedCourses = []` and captures previously excluded items in `clearedSessionExcludedCourses`.
   - `clear_locked_courses=True`: sets `lockedCourses = []`.

### 3. `SolveScheduleContext` (`chat_context` passed from `tools.py` -> `schedule_solver.py`)

| Field | Type | Derivation |
|---|---|---|
| `requiredCourses` | `string[]` | Deduplicated normalized union of `preferences.lockedCourses` and `solve_schedule_tool(..., required_courses)`. |
| `excludedCourses` | `string[]` | Deduplicated normalized union of `preferences.sessionExcludedCourses` and `preferences.excludedCourses`. |
| `major` | `string` | `student.major` |
| `desiredGeCount` | `int` | `preferences.desiredGeCount` |
| `preferredGapMinutes` | `int \| None` | `preferences.preferredTimeGapMinutes` |

### 4. Solver Constraint & Infeasibility Invariants

- **Exclusion Enforcement**: Candidate catalog rows whose normalized `course_code` is in `excludedCourses` are filtered/pinned to `0` (`sec_vars[idx] == 0`) before optimization. If a course appears in both `requiredCourses` and `excludedCourses`, `_diagnose_infeasibility_reason` / pre-check reports the conflict and returns `INFEASIBLE`.
- **Credit Ceiling**: `sum(credits * sec_vars) <= target_credits`. If minimum credits across `requiredCourses` plus required uncompleted concurrent co-reqs exceed `target_credits`, solver returns `INFEASIBLE` with `"Adding ... requires X credits (...), exceeding your Y-credit limit. Would you like to increase your limit or remove another course?"`.
- **Concurrent Enrollment DAG Rule**: `_extract_concurrent_coreqs` parses `"concurrent enrollment in X is required"` / `"must be taken concurrently with X"` and `"previous or concurrent enrollment in X"` from `academic_catalog.db` (`raw_prereqs`), enforcing `parent <= coreq` and `lab <= parent` (e.g., selecting `CSE 100` forces concurrent `CSE 100L`).
- **Turn Rollback Boundary**: If `agent.routes.ts` sees `usedOrtoolsSolver && solverStatus === 'INFEASIBLE'`, **all** `update_preferences` mutations from that turn are discarded before DB write, and neither `user_schedule` nor `user_calendar_events` is touched.
