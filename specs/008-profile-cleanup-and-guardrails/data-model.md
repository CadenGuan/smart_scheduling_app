# Phase 1 Data Model: Post-Completed-Courses Rebuild, DB-Only Suggestions, Remove Minor & Live Pinned Sync

**Feature**: `008-profile-cleanup-and-guardrails`  
**Date**: 2026-12-02

## Schema & Entity Changes

### 1. `SchedulePivotChange` (`shared/src/agent.schema.ts`)
- **`field`**: `'major' | 'standing' | 'targetTerm' | 'targetCredits' | 'majorRequirementsTaken'`
- **Comparison rule (`CalendarService.handleMacroHardPivot`)**:
  - Only triggers when `newMajorRequirementsTaken !== undefined`.
  - Normalize both stored `user.major_requirements_taken` and `newMajorRequirementsTaken` (`trim().toUpperCase()`, sorted unique list); if sorted arrays differ -> `isMacroPivot = true`, `changes.push({ field: 'majorRequirementsTaken', from: prevSorted.join(', ') || 'none', to: nextSorted.join(', ') || 'none' })`.
- **Conflict Prevention (`users.routes.ts`)**:
  - When `normalizedCourses !== undefined`, filter `coercedPrefs.lockedCourses` to exclude any course present in `new Set(normalizedCourses)`.

### 2. `AgentChatResponse` & `ClearChatResponse` (`shared/src/agent.schema.ts`)
- Add `updatedPreferences: UserPreferencesSchema.optional()` inside `AgentChatResponseSchema.shape.data` and `ClearChatResponseSchema.shape.data` (or `z.record(z.any()).optional()` / `UserPreferencesSchema.optional()` so extra preference keys such as `lockedCourses`, `sessionExcludedCourses`, `excludedCourses` pass cleanly).

### 3. Removal of `minor` Across Shared / Client / Server / Agent Entities
- Remove `minor` from:
  - `UserProfileSchema`, `UpdateUserProfileSchema` (`shared/src/user.schema.ts`)
  - `OnboardingStep1Schema` (`shared/src/onboarding.schema.ts`)
  - `AuthResult.user`, `AssembledContext.student` (`server/src/services/*.ts`)
  - `OnboardingPage` `Step1Data`, `PreferencesModal` state & payload (`client/src/...`)
  - `inspect_student_profile` JSON & `build_system_prompt` header (`agent_service`)
- Retain SQLite `users.minor TEXT` column nullable and unread in `server/src/db/schema.sql` for non-destructive compatibility with existing `data/app.db` files.

### 4. Catalog Course Allowlist (`agent_service/agent/catalog_dao.py`)
- **`get_offered_course_codes(db_path: Optional[str] = None) -> set[str]`**: Queries `SELECT DISTINCT UPPER(TRIM(course_code)) FROM courses WHERE section_type = 'LECTURE'` (normalizing whitespace to single space).
- Used as the single source of truth by `search_course_catalog`, DAG/degree annotation helpers, and the `agent.py` response guard.
