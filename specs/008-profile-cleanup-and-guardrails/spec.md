# Feature Specification: Post-Completed-Courses Rebuild, DB-Only Suggestions, Remove Minor & Live Pinned-Course Sync

**Feature Branch**: `008-profile-cleanup-and-guardrails`  
**Created**: 2026-12-02  
**Status**: Planned  
**Input**: User request:
1. A new schedule must be generated after updating the courses taken in the edit preferences
2. The agent is suggesting courses not in the database, all courses suggested must be from the database
3. Remove minor
4. The pinned courses only work with prompt `"generate me a schedule with cse 101"`, when user asks `"I want to take CSE 107 too"` it is not appearing in the pinned courses in the edit preferences button

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Auto-Regenerate Schedule After Updating Completed Courses in Edit Preferences (Priority: P1)

When a student adds or removes courses under **Completed Courses** (`majorRequirementsTaken`) in **Edit Preferences** and saves, the backend invalidates the stale schedule as a macro pivot (pruning any newly completed courses out of `lockedCourses` as well) and automatically triggers schedule regeneration (or rebuilds baseline in mock mode) so prerequisites and unlocked recommendations immediately reflect updated courses taken.

**Why this priority**: Updating completed courses unlocks new upper-division prerequisites (e.g., completing `CSE 101` unlocks `CSE 107`, `CSE 115A`, etc.) and invalidates already-completed courses on the calendar.

**Independent Test**: Save updated `majorRequirementsTaken` via `PUT /api/users/:id` and `DashboardPage.handleSavePreferences`; assert `schedulePivot.isMacroPivot === true` with `{ field: 'majorRequirementsTaken' }`, cleared stale `user_schedule`/`user_calendar_events`, pruned completed courses from `lockedCourses`, and automatic `AgentWorkspace.requestScheduleRebuild` invocation.

**Acceptance Scenarios**:

1. **Given** an active schedule in `Winter 2027` and `majorRequirementsTaken: ["CSE 12"]`, **When** the student adds `"CSE 30"` in **Edit Preferences -> Completed Courses** and saves, **Then** `PUT /api/users/:id` returns `meta.schedulePivot.isMacroPivot = true` (`changes` includes `majorRequirementsTaken`), clears the stale schedule, and triggers `requestScheduleRebuild`.
2. **Given** `lockedCourses` previously contained `"CSE 30"` and the student marks `"CSE 30"` completed in **Edit Preferences**, **When** saved, **Then** `"CSE 30"` is automatically removed from `lockedCourses` so regeneration does not fail `INFEASIBLE`.
3. **Given** the student opens **Edit Preferences** and clicks **Save Changes** without altering `majorRequirementsTaken`, `major`, `standing`, `targetTerm`, or `targetCredits`, **When** an active schedule exists, **Then** no macro pivot or schedule wipe occurs.

---

### User Story 2 - Live Pinned-Course Sync for Additive Chat Prompts (`"I want to take CSE 107 too"`) (Priority: P1)

When a student requests additional courses in follow-up chat prompts (such as `"I want to take CSE 107 too"`, `"add CSE 101"`, or `"generate me a schedule with cse 101"`), existing locked courses remain preserved, the newly requested course(s) are appended to `lockedCourses` (`users.preferences`), `POST /api/agent/chat` returns `updatedPreferences`, and `DashboardPage` / `useAuthStore` immediately syncs `user.preferences` so opening **Edit Preferences -> Pinned Courses** shows every pinned course without reloading the page.

**Why this priority**: Currently `DashboardPage` only updates calendar events after chat turns without refreshing `user.preferences`, and LLM calls passing `solve_schedule_tool(required_courses=...)` or overwriting `locked_courses` can drop or omit follow-up pins from `users.preferences`.

**Independent Test**: Run `DashboardPage` with `AgentWorkspace` after `"I want to take CSE 107 too"` and assert `PreferencesModal` receives `lockedCourses: ["CSE 101", "CSE 107"]`; verify Express `POST /api/agent/chat` returns `data.updatedPreferences` and Python syncs requested `required_courses` / `"want to take ... too"` prompts cumulatively into `lockedCourses` via `add_locked_courses`.

**Acceptance Scenarios**:

1. **Given** `lockedCourses: ["CSE 101"]` and an open dashboard session, **When** the student sends `"I want to take CSE 107 too"` in `AgentWorkspace`, **Then** both `"CSE 101"` and `"CSE 107"` persist in `users.preferences.lockedCourses`, `POST /api/agent/chat` returns `updatedPreferences`, and opening **Edit Preferences** immediately shows `CSE 101` and `CSE 107` chips under **Pinned Courses**.
2. **Given** an additive chat turn where the LLM calls `solve_schedule_tool(required_courses=["CSE 107"])` without first calling `update_preferences(add_locked_courses=["CSE 107"])`, **When** `solve_schedule_tool` succeeds (`OPTIMAL` or `FEASIBLE`), **Then** `"CSE 107"` is still persisted additively into `lockedCourses` (never overwriting `"CSE 101"`).
3. **Given** the student clicks **Clear Chat** (`DELETE /api/agent/messages`), **When** `sessionExcludedCourses` resets, **Then** `DashboardPage` syncs updated preferences cleanly as well.

---

### User Story 3 - Enforce Strictly Database-Backed Course Suggestions (`academic_catalog.db`) (Priority: P1)

Every course recommended, listed as an alternative, or proposed for scheduling by the agent MUST exist in `academic_catalog.db` (`courses` table), preventing hallucinated course codes from LLM memory, stale `data/courses.json` fallbacks, or unoffered web-scraped degree-page text.

**Why this priority**: Suggesting unoffered courses (e.g., courses missing from the scraped quarter SQLite database) misleads students and fails on enrollment/solver execution.

**Independent Test**: Populate/query `get_offered_course_codes()` against `academic_catalog.db`; test `search_course_catalog` returning `[]` rather than stale `data/courses.json` when catalog DB is active; test `agent.py` response guard rejecting/re-prompting unoffered LLM course suggestions while still allowing honest error explanations when the *user* asked about an unoffered course (`"CSE 999"`).

**Acceptance Scenarios**:

1. **Given** `academic_catalog.db` is populated, **When** `search_course_catalog` runs for any query/term/department/GE filter matching zero rows in `academic_catalog.db`, **Then** it returns `[]` and does NOT fall back to `data/courses.json`.
2. **Given** the live LLM drafts a response recommending a course code NOT present in `academic_catalog.db` (and not merely quoting an invalid course from the student's prompt/error diagnostics), **When** `agent.py` validates course codes against `get_offered_course_codes()`, **Then** it automatically re-prompts once to replace unoffered recommendations with verified `academic_catalog.db` courses (and blocks any remaining unoffered recommendation from entering `proposedCourses` or unverified prose).
3. **Given** `query_degree_requirements`, `audit_degree_progress_tool`, or `find_prerequisite_path` returns historical/catalog text mentioning courses not currently offered in `academic_catalog.db`, **When** formatted to the LLM, **Then** unoffered courses are flagged/excluded as scheduling suggestions with prompt rules forbidding recommending unoffered courses.

---

### User Story 4 - Remove `minor` Field Across UI, Schemas, APIs, and Agent Context (Priority: P2)

Remove the `minor` academic profile concept completely from onboarding, edit preferences, shared Zod schemas, server API routes/services/DTOs, and AI system prompts/tools while maintaining backward SQLite compatibility for existing `users` table files.

**Why this priority**: Simplifies student onboarding and preferences and keeps agent prompts focused strictly on `major` and `standing`.

**Independent Test**: Verify `OnboardingPage` and `PreferencesModal` do not render `Minor (Optional)`, Zod schemas omit `minor`, `PUT /api/users/:id` / `GET /api/users/:id` / `export` omit `minor`, `ContextService` and `build_system_prompt` / `inspect_student_profile` omit `minor`, and all updated suites pass.

**Acceptance Scenarios**:

1. **Given** a student opens `OnboardingPage` Step 1 or `PreferencesModal`, **When** rendered, **Then** no `Minor` label or input field appears.
2. **Given** API profile/export/context payloads in `shared`, `server`, and `agent_service`, **When** serialized or inspected via `build_system_prompt` and `inspect_student_profile`, **Then** no `minor` field or `- **Minor:**` line is emitted.

---

### Edge Cases

- **Completed-Courses Set Comparison Order**: Saving `['CSE 30', 'CSE 12']` when `['CSE 12', 'CSE 30']` is already saved must normalize, deduplicate, and compare sets order-insensitively so unchanged sets do not wipe the calendar.
- **Explicit Prompt About an Unoffered Course**: If the student explicitly asks `"What are prereqs for CSE 999?"` or `"Why can't I take HIS 10A?"`, quoting `"CSE 999"` / `"HIS 10A"` to explain it is not offered in `academic_catalog.db` must remain allowed without infinite retry loops.
- **Additive vs Replace Intent on Locked Courses**: Passing `add_locked_courses=["CSE 107"]` appends cleanly; replacing or removing uses `add_session_excluded_courses` / `remove_locked_courses`. On `INFEASIBLE` turns, rolled-back `updatedPreferences` must return the unchanged DB preferences to `DashboardPage`.
- **Legacy `data/app.db` Compatibility**: Keep SQLite `users.minor` nullable in `schema.sql` (unused in app code/DTOs) so existing local `data/app.db` files continue opening cleanly without manual DB wipes.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: `SchedulePivotChangeSchema` (`shared/src/agent.schema.ts`), `CalendarService.handleMacroHardPivot` (`server/src/services/calendar.service.ts`), `PreferenceSyncService` (`server/src/services/preferenceSync.service.ts`), `users.routes.ts`, and `AgentWorkspace.tsx` MUST treat normalized `majorRequirementsTaken` changes as a macro pivot clearing stale schedules, pruning newly completed courses out of `lockedCourses`, and triggering automatic regeneration.
- **FR-002**: `catalog_dao.get_offered_course_codes()` MUST expose offered `LECTURE` course codes from `academic_catalog.db`; `search_course_catalog` MUST query `academic_catalog.db` exclusively whenever populated (never falling back to `data/courses.json`); and `agent.py` + `prompt_builder.py` MUST validate LLM course suggestions against `academic_catalog.db` with an automatic self-correction guard for unoffered recommendations.
- **FR-003**: Remove `minor` from `shared` schemas (`user.schema.ts`, `onboarding.schema.ts`), `client` UI (`PreferencesModal.tsx`, `OnboardingPage.tsx`), `server` DTOs/services/routes (`users.routes.ts`, `auth.service.ts`, `progress.service.ts`, `context.service.ts`, `userQueries.ts`), and `agent_service` (`tools.py`, `prompt_builder.py`, `mock_agent.py`), keeping SQLite `schema.sql` column backward-compatible.
- **FR-004**: `POST /api/agent/chat` and `DELETE /api/agent/messages` MUST return `updatedPreferences` matching persisted `users.preferences`; `DashboardPage.tsx` and `AgentWorkspace.tsx` MUST immediately sync `this.state.user` and `useAuthStore` after chat turns; and `agent.py` / `tools.py` / `prompt_builder.py` MUST preserve additive `add_locked_courses` locking (including syncing requested courses passed via `solve_schedule_tool(required_courses=...)` when a turn succeeds `OPTIMAL`/`FEASIBLE`).

### Key Entities

- **`SchedulePivotChange.field`**: Expanded to `'major' | 'standing' | 'targetTerm' | 'targetCredits' | 'majorRequirementsTaken'`.
- **`AgentChatResponse.data.updatedPreferences`**: Optional `UserPreferences` snapshot returned by Express after agent chat & Clear Chat so client state reflects chat-driven preference updates immediately.

## Success Criteria *(mandatory)*

- **SC-001**: Updating **Completed Courses** in `PreferencesModal` clears the old schedule and triggers `AgentWorkspace.requestScheduleRebuild` automatically (or updates baseline in mock mode), verified in server & client tests.
- **SC-002**: Sending `"I want to take CSE 107 too"` after `"generate me a schedule with cse 101"` keeps both `"CSE 101"` and `"CSE 107"` in `users.preferences.lockedCourses` and immediately renders both chips inside **Edit Preferences -> Pinned Courses** without a page reload.
- **SC-003**: Agent responses and `proposedCourses` reject/re-prompt any recommended course not in `academic_catalog.db`, verified by unit tests against mocked catalog DB + LLM prose.
- **SC-004**: Zero references to `minor` remain in active UI, Zod schemas, API DTOs, or agent prompts/tools, and all `shared`, `client`, `agent_service`, and `server` typechecks/linters/tests pass.
