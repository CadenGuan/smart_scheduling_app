# Interface Contracts: Regeneration Pipeline (`US-2-T-2`)

**Feature**: `007-schedule-modification-pipeline`  
**Date**: 2026-12-02

## 1. Python Agent Tool Contracts (`agent_service/agent/tools.py`)

### Active Tool Registry (`get_inspection_tools()`)
- **Included**: `update_preferences`, `update_schedule_preferences` (legacy alias sharing implementation), `solve_schedule_tool`, read-only inspection/RAG/catalog tools (`inspect_student_profile`, `inspect_calendar_schedule`, `search_course_catalog`, `search_ge_courses_tool`, `get_course_details`, `get_course_sections`, `get_course_time`, `check_course_prerequisites`, `find_prerequisite_path`, `query_degree_requirements`, `query_degree_ge_requirements`, `explain_course_rationale`, `assess_drop_impact`, `audit_degree_progress_tool`, `get_academic_calendar`, `list_google_events`, `find_free_time`).
- **Excluded from LLM Tool Bindings**: `create_class_event`, `delete_class_event`. (May remain defined only if needed internally, never bound in `get_inspection_tools()`.)

### `update_preferences(...) -> str` (JSON)
**Parameters**:
- `target_credits?: int`, `target_term?: str`, `preferred_free_days?: list[str]`, `earliest_start_time?: str`, `latest_end_time?: str`, `max_back_to_back_hours?: int`
- `locked_courses?: list[str]`, `add_locked_courses?: list[str]`, `remove_locked_courses?: list[str]`, `clear_locked_courses?: bool`
- `session_excluded_courses?: list[str]`, `add_session_excluded_courses?: list[str]`, `remove_session_excluded_courses?: list[str]`, `clear_session_excluded_courses?: bool`
- `excluded_courses?: list[str]`, `add_excluded_courses?: list[str]`, `remove_excluded_courses?: list[str]`

**JSON Return Shape**:
```json
{
  "status": "PREFERENCES_UPDATED",
  "action": "UPDATE_PREFERENCES",
  "updates": {
    "lockedCourses": ["CSE 100"],
    "sessionExcludedCourses": ["CSE 30"],
    "excludedCourses": []
  },
  "clearedSessionExcludedCourses": ["CSE 30"]
}
```
*(Omit `clearedSessionExcludedCourses` unless `clear_session_excluded_courses=True` cleared at least one course.)*

### `solve_schedule_tool(...) -> str` (JSON)
Reads `prefs.lockedCourses`, `prefs.sessionExcludedCourses`, and `prefs.excludedCourses` from `_active_context["preferences"]`, merges `required_courses`, and invokes `solve_schedule(..., chat_context={"requiredCourses": ..., "excludedCourses": ..., ...})`.

**Output**:
- `OPTIMAL` / `FEASIBLE`: `{ "status": "OPTIMAL", "proposedCourses": [...], "totalCredits": 17, "reason": null }`
- `INFEASIBLE`: `{ "status": "INFEASIBLE", "proposedCourses": [], "totalCredits": 0, "reason": "<specific credit limit / time conflict / missing prereq / exclusion diagnostic>" }`

---

## 2. Node Express Backend Contracts

### `POST /api/agent/chat` (`server/src/routes/agent.routes.ts`)
1. `ContextService.assembleContext(userId)` populates `context.preferences.lockedCourses`, `context.preferences.sessionExcludedCourses`, and `context.preferences.excludedCourses`.
2. Inspects `agentResult.toolCalls` for `solve_schedule_tool` / `solve_schedule`. Computes `usedOrtoolsSolver`, `lastSuccessfulSolver`, and `solverStatus`.
3. **Preference Persistence (`update_preferences` / `update_schedule_preferences`)**:
   - **If `usedOrtoolsSolver && solverStatus === 'INFEASIBLE'`**: Skip persisting ALL `output.updates` from `update_preferences` tool calls for this turn so active preferences (`lockedCourses`, `sessionExcludedCourses`, `excludedCourses`, `targetCredits`, etc.) roll back completely.
   - **Otherwise**: Merge `output.updates` into `users.preferences` (running `PreferenceSyncService.applyChange` for macro-pivot fields).
4. **Schedule & Calendar Persistence**:
   - **Only when `usedOrtoolsSolver && solverStatus !== 'INFEASIBLE' && proposedCourses.length > 0`**: Atomically delete old non-imported `user_schedule` rows + `user_calendar_events`, and insert the new `proposedCourses` set.
   - **When `INFEASIBLE`**: Leave `user_schedule` and `user_calendar_events` untouched.

### `DELETE /api/agent/messages` (`server/src/routes/agent.routes.ts`)
- Clears conversation messages (`conversationQueries.deleteMessagesByUserId(userId)`) and preview calendar events (`calendarQueries.deleteUserCalendarEvents(userId)`).
- Resets `sessionExcludedCourses: []` inside `users.preferences` JSON if present, preserving `lockedCourses` and permanent `excludedCourses`.

---

## 3. Client UI Contract (`PreferencesModal.tsx`)

- **Display**:
  - **Pinned Courses (`lockedCourses`)**: Render removable pill/chip per course with `aria-label="Remove pinned course <CODE>"`; shows `"None pinned"` helper text if empty.
  - **Never Take Courses (`excludedCourses`)**: Render removable pill/chip per course with `aria-label="Remove excluded course <CODE>"`; shows `"None excluded"` helper text if empty.
  - **`sessionExcludedCourses`**: Hidden from modal UI; preserved verbatim from `this.props.user?.preferences?.sessionExcludedCourses` inside `handleSubmit` -> `UserPreferencesSchema.safeParse(preferencesPayload)`.
- **Validation**: `UserPreferencesSchema` in `shared/src/user.schema.ts` validates optional string arrays for `lockedCourses`, `sessionExcludedCourses`, and `excludedCourses`.
