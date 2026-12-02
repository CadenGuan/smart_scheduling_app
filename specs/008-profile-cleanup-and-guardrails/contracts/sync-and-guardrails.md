# Interface Contracts: Sync & Guardrails (`008-profile-cleanup-and-guardrails`)

**Feature**: `008-profile-cleanup-and-guardrails`  
**Date**: 2026-12-02

## 1. Express Endpoints

### `PUT /api/users/:id` (`server/src/routes/users.routes.ts`)
- Accepts `{ name, standing, major, intendedMajor, majorRequirementsTaken, preferences }` (no `minor`).
- Captures `prevUser` before persistence; if `normalizedCourses` (`majorRequirementsTaken`) is provided:
  1. Removes any course in `normalizedCourses` from `coercedPrefs.lockedCourses` (loading existing `user.preferences.lockedCourses` to prune if `preferences` was omitted).
  2. Persists `userQueries.updateUserProfile(...)` before calling `PreferenceSyncService.applyChange(userId, prevUser, major, standing, coercedPrefs, 'PREFERENCES_FORM', normalizedCourses)` so mock `getPreview` reads updated `major_requirements_taken` and pruned `lockedCourses`.
- Returns `{ success: true, data: { userId, email, name, standing, major, intendedMajor, geStatus, majorRequirementsTaken, preferences, updatedAt }, meta: { schedulePivot } }`.

### `POST /api/agent/chat` & `DELETE /api/agent/messages` (`server/src/routes/agent.routes.ts`)
- Both return `data.updatedPreferences`: the latest parsed `users.preferences` JSON object from SQLite after turn persistence/rollback (or Clear Chat `sessionExcludedCourses: []` reset).

## 2. Client State Synchronization (`DashboardPage.tsx` & `AgentWorkspace.tsx`)
- `AgentWorkspaceProps` gains optional callback `onPreferencesUpdated?: (prefs: UserPreferences) => void`.
- After `AgentService.sendMessage(prompt)` resolves:
  - If `result.updatedPreferences` is present, call `this.props.onPreferencesUpdated?.(result.updatedPreferences)`.
- After `handleClearChat()` resolves:
  - Propagate returned `updatedPreferences` via `this.props.onPreferencesUpdated`.
- `DashboardPage.handlePreferencesUpdated(prefs)`:
  - Updates `this.state.user = { ...user, preferences: prefs }` AND updates `useAuthStore.getState().setAuth(token, updatedUser)` immediately, ensuring `PreferencesModal` receives current `lockedCourses` without a page reload.
- `PIVOT_FIELD_LABELS` (`AgentWorkspace.tsx`): adds `majorRequirementsTaken: 'completed courses'`.

## 3. Python Agent Guardrails (`agent_service`)

### `catalog_dao.get_offered_course_codes(db_path=None) -> set[str]`
- Returns normalized uppercase single-spaced codes (`"CSE 101"`, `"MATH 19B"`, etc.) present in `academic_catalog.db`.

### `tools.py`
- `search_course_catalog`: Removes `if not clean_term or "winter" in clean_term:` and **always** queries `academic_catalog.db` (`search_courses_in_catalog(query=..., department=..., ge_type=..., term=...)`, treating `term` solely as event metadata label) whenever `search_courses_in_catalog(limit=1)` is non-empty — **never** falling back to `data/courses.json`.
- `inspect_student_profile`: Drops `"minor"` key and docstring mention.
- `update_preferences`: Explicitly warns in docstring never to pass `locked_courses=[...]` to append courses; use `add_locked_courses=[...]`.

### `agent.py` Live Execution Loop
1. **DB-Only Response Guard**: When `offered_codes = get_offered_course_codes()` is non-empty, inspect `_extract_explicit_course_codes(content_text)` minus codes appearing in `{prompt} ∪ completed_courses ∪ current_schedule ∪ solver_proposed ∪ tool_error_codes`. If any remaining recommended course code is NOT in `offered_codes`, run 1 automatic corrective retry prompting Gemini to call catalog/solver tools and recommend ONLY courses in `academic_catalog.db`. Also replace `get_course_catalog()` fallback scan (`line 526`) with DB rows when `offered_codes` is non-empty, and filter `proposed_courses` to DB-offered codes only.
2. **Additive Locked-Course Sync (Live Loop Only)**: Inside the live LLM loop (`agent.py:L376-L485` — not GE Interrupt Turn 2), if `solve_schedule_tool` ran and succeeded (`OPTIMAL`/`FEASIBLE`), sync any explicitly requested course codes (`is_course_requested_or_pinned` or feasible `solve_schedule_tool` `required_courses` args) not yet recorded via `update_preferences` into `update_preferences(add_locked_courses=...)`, strictly excluding any course touched by `remove_locked_courses`, `add_session_excluded_courses`, `add_excluded_courses`, `clear_locked_courses`, or existing session/permanent exclusions so `"Replace X"` turns never re-pin excluded courses.
