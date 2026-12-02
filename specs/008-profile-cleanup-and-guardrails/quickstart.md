# Quickstart Validation Guide: Sync, DB-Only Suggestions & Profile Cleanup (`008`)

**Feature**: `008-profile-cleanup-and-guardrails`  
**Date**: 2026-12-02

## Validation Scenarios

### 1. Post-Completed-Courses Schedule Rebuild
- `server/tests/preferences.contract.test.ts` & `client/tests/dashboardIntegration.test.ts`:
  - Save updated `majorRequirementsTaken` in `PreferencesModal` -> `PUT /api/users/:id` returns `meta.schedulePivot.isMacroPivot === true` (`changes` includes `majorRequirementsTaken`), clears old schedule, prunes newly completed courses from `lockedCourses`, and calls `AgentWorkspace.requestScheduleRebuild`.
  - Saving identical `majorRequirementsTaken` (even reordered) does NOT clear an existing schedule.

### 2. Additive Pinning & Live Edit Preferences Sync
- Prompt `"generate me a schedule with cse 101"` followed by `"I want to take CSE 107 too"`:
  - `POST /api/agent/chat` returns `data.updatedPreferences.lockedCourses === ["CSE 101", "CSE 107"]`.
  - `DashboardPage` updates `state.user` & `authStore` cleanly without reload; opening `PreferencesModal` displays both `CSE 101` and `CSE 107` chips under **Pinned Courses**.

### 3. Strictly DB-Backed Course Suggestions
- `agent_service/tests/test_catalog_dao.py` & `test_agent_api.py`:
  - `get_offered_course_codes()` returns normalized offered `LECTURE` codes from `academic_catalog.db`.
  - `search_course_catalog` returns `[]` instead of `data/courses.json` when `academic_catalog.db` has rows and query matches nothing.
  - Mocked live LLM recommending an unoffered course (`CSE 999` or `ART 99Z` not in `academic_catalog.db`) triggers automatic corrective retry; mocked LLM explaining why a *user-requested* unoffered course (`CSE 999`) cannot be taken succeeds cleanly.

### 4. Minor Field Removal
- `npm run typecheck`, `shared`, `client`, `server`, and `agent_service` checks pass with zero `minor` inputs in `OnboardingPage` / `PreferencesModal`, zero `minor` keys in Zod/API/context DTOs, and zero `- **Minor:**` in `build_system_prompt`.

### Quality Commands
```bash
npm run build --workspace=shared
npm run typecheck
npm test --workspace=shared
npm test --workspace=client
npm run lint:agent
npm run typecheck:agent
npm run test:coverage:agent
npx vitest run --root server --exclude tests/agent.test.ts
```
