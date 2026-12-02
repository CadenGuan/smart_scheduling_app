# Phase 0 Research: Post-Completed-Courses Rebuild, DB-Only Suggestions, Remove Minor & Live Pinned Sync

**Feature**: `008-profile-cleanup-and-guardrails`  
**Date**: 2026-12-02

## Findings & Design Decisions

### 1. Rebuilding Schedule After Updating Completed Courses (`majorRequirementsTaken`)
- **Root Cause Found**: `CalendarService.handleMacroHardPivot` (`server/src/services/calendar.service.ts:245-285`) only detects pivots on `major`, `standing`, `targetTerm`, and `targetCredits`, ignoring changes to `majorRequirementsTaken`. Meanwhile `users.routes.ts:170-177` does not pass `normalizedCourses` to `PreferenceSyncService.applyChange`. Additionally, if a newly completed course remained inside `preferences.lockedCourses`, regenerating would fail with `INFEASIBLE: X is already marked as completed`.
- **Decision**: Add optional `newMajorRequirementsTaken?: string[]` to `PreferenceSyncService.applyChange` and `CalendarService.handleMacroHardPivot` using order-insensitive normalized set equality, add `'majorRequirementsTaken'` to `SchedulePivotChangeSchema` and UI/server label maps, and prune newly completed courses out of `coercedPrefs.lockedCourses` in `users.routes.ts` when `normalizedCourses !== undefined`.
- **Alternatives Considered**: Always triggering regeneration on every Preferences Save regardless of changes (rejected: violates existing `preferenceSync.test.ts` contract that soft adjustments do not wipe the calendar).

### 2. Restricting All Course Suggestions Strictly to `academic_catalog.db`
- **Root Cause Found**: Three places can surface non-DB courses:
  1. `tools.py:783-801` (`search_course_catalog`) checks `if not clean_term or "winter" in clean_term:` and falls back to `find_courses()` (`data/courses.json`) whenever term isn't Winter or matches fail;
  2. `agent.py:525-537` falls back to `get_course_catalog()` (`data/courses.json`);
  3. Live Gemini prose (or raw scraped Chroma chunks in `query_degree_requirements` / `course_dag.json` in `audit_degree_progress_tool` & `find_prerequisite_path`) can mention course codes that are not offered in `academic_catalog.db`.
- **Decision**:
  1. Add `get_offered_course_codes(db_path=None) -> set[str]` in `agent_service/agent/catalog_dao.py`;
  2. In `search_course_catalog`, query `academic_catalog.db` (`search_courses_in_catalog`) whenever the DB is populated (`search_courses_in_catalog(limit=1)`), never falling back to `data/courses.json` when DB is active (preserving `find_courses` only when DB is empty/unpopulated or in `find_courses` unit tests);
  3. Annotate/filter suggestions returned by `audit_degree_progress_tool` / `query_degree_requirements` / `find_prerequisite_path` against `get_offered_course_codes()` when DB is populated;
  4. Strengthen `prompt_builder.py` instructions forbidding non-DB suggestions and add a runtime response check in `agent.py` that allows unoffered codes *quoted from the user's prompt / completed courses / current schedule / tool diagnostics*, and triggers one corrective LLM re-prompt (plus stripping unoffered non-DB items from `proposed_courses`) if the LLM invents/recommends any unoffered course code.
- **Alternatives Considered**: Regex-deleting course codes blindly from final prose (rejected: breaks honest answers like `"HIS 10A is not offered in the active catalog"`).

### 3. Removing `minor` Cleanly Without Breaking Pre-Existing Local SQLite Files
- **Decision**: Remove `minor` from `shared` schemas (`UserProfileSchema`, `UpdateUserProfileSchema`, `OnboardingStep1Schema`), `client` UI (`PreferencesModal.tsx`, `OnboardingPage.tsx`) and TS types/tests, `server` routes/services/DTOs (`users.routes.ts`, `auth.service.ts`, `progress.service.ts`, `context.service.ts`, `userQueries.ts`), and `agent_service` (`prompt_builder.py`, `tools.py`, `mock_agent.py`), while leaving the legacy SQLite `minor TEXT` column nullable in `schema.sql` so existing `data/app.db` files continue opening without migration errors.
- **Alternatives Considered**: `ALTER TABLE users DROP COLUMN minor` on boot (rejected: unnecessary destructive DDL risk on existing local SQLite DBs; ignored column is zero-cost).

### 4. Fixing Additive Pinning & Immediate UI Sync (`"I want to take CSE 107 too"`)
- **Root Cause Found**: Two separate gaps cause follow-up pinned courses not to appear in **Edit Preferences**:
  1. **Stale client `user.preferences` state (`DashboardPage.tsx`, `AgentWorkspace.tsx`, `agent.routes.ts`)**: `POST /api/agent/chat` persists `lockedCourses` in SQLite, `AgentWorkspace` updates preview events via `onCalendarUpdate`/`onScheduleUpdated`, and `DashboardPage` only refreshes `/api/calendar/preview` — **never** refreshing `this.state.user` or `useAuthStore.user`! So `<PreferencesModal user={user} />` opens with stale `user.preferences.lockedCourses` until page reload.
  2. **Additive LLM tool-call robustness (`agent.py`, `tools.py`, `prompt_builder.py`)**: If the LLM answers `"generate me a schedule with cse 101"` via `solve_schedule_tool(required_courses=["CSE 101"])` (or `"I want to take CSE 107 too"` via `solve_schedule_tool(required_courses=["CSE 107"])` or by passing `locked_courses=["CSE 107"]`), existing locked courses may not be appended in DB.
- **Decision**:
  1. Return `updatedPreferences` from `POST /api/agent/chat` and `DELETE /api/agent/messages` (`AgentChatResponseSchema`), and update `DashboardPage.tsx` + `AgentWorkspace.tsx` (`onPreferencesUpdated` / `UserService.getProfile` refresh) whenever chat or Clear Chat runs;
  2. Instruct the LLM explicitly never to pass `locked_courses=[...]` for additive prompts (`"too"`, `"also"`, `"with [Course]"`) — always `add_locked_courses=[...]` — AND in `agent.py` (when a live turn succeeds `OPTIMAL`/`FEASIBLE` with `solve_schedule_tool`), automatically sync any explicit course codes requested for addition in `prompt` (`is_course_requested_or_pinned`) or `required_courses` arg into `update_preferences(add_locked_courses=...)` so Express persists the full cumulative `lockedCourses` list in `users.preferences`.
