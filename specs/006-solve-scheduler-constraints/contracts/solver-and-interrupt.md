# Contracts: Solver, Interrupt Protocol & Preferences API

## 1. Python CP-SAT Solver & Scoring Functions

### `agent_service/agent/degree_scraper.py`
- `extract_degree_course_groups(html: str, degree_title: str = "", url: str = "") -> Dict[str, Any]`
  - Extracts courses matched by `\b[A-Z]{2,5}\s*\d+[A-Z]*\b` grouped under `LOWER_DIVISION`, `UPPER_DIVISION`, `COMPREHENSIVE`, `DC`, `ELECTIVES` from `<div id="degree-req">` (`<h4 class="sc-RequiredCoursesHeading2">` + UCSC aliases).
- `load_degree_course_scores(major: str, json_path: Optional[str] = None) -> Dict[str, int]`
  - Returns `{ "COURSE CODE": score }` mapping each classified course to its max group score (`1000 | 800 | 600 | 500 | 400`).

### `agent_service/agent/dag_solver.py` / `schedule_solver.py`
- `calculate_dag_depth(dag: Dict[str, Any]) -> Dict[str, int]`
  - Identifies terminal courses (not a prerequisite of any course in `dag`) and recursively computes max downstream prerequisite depth per course.
  - `depth == 0` for terminal/isolated courses; higher depth means earlier prerequisite that unlocks deeper chains.

### `agent_service/agent/schedule_solver.py`
- `solve_schedule(catalog, dag=None, completed_courses=None, preferences=None, busy_blocks=None, chat_context=None) -> Dict[str, Any]`
  - **Hard Constraints**:
    1. `AddNoOverlap` across all scheduled lectures, discussions, `GOOGLE_CALENDAR_BUSY`, and `preferences.breaksPreference` (`TimeWindow` objects `{ days, startTime, endTime }` normalized alongside `busy_blocks`).
    2. `earliestStartTime` / `latestEndTime` / `preferredFreeDays` window filtering on eligible sections.
    3. Lecture–discussion pairing (`<= 1` lecture, `1` matching discussion if available, `0` orphan discussions).
    4. Prerequisite eligibility (`is_eligible` on course-only DAG via `strip_non_course_prereqs`) + `L`-lab co-requisites.
    5. `sum(credits * var) <= targetCredits`.
    6. Explicit `requiredCourses`: if any requested course fails eligibility, catalog availability, or active time/credit constraints, MUST return `status="INFEASIBLE"` with structured `reason` distinguishing unoffered in catalog vs. unmet prerequisites/completed vs. time/window/credit conflict (never dropped).
  - **Lexicographic Objective Passes** (sequentially maximizing/minimizing and pinning `expr == best_val` + solution hints on the same `CpModel`):
    1. **GE Quota** (if `effective_ge_target > 0`): maximize `ge_slots` where `0 <= ge_slots <= effective_ge_target` and `ge_slots <= count(selected non-required courses satisfying distinct remaining GEs)`, with `effective_ge_target = max(0, desiredGeCount - count(requiredCourses satisfying remaining GEs))`
    2. **Degree Group Score**: maximize `sum(primary_score * lecture_var)` allocated strictly to the student's selected major across `LOWER_DIVISION (1000) | UPPER_DIVISION (800) | COMPREHENSIVE (600) | DC (500) | ELECTIVES (400)` (`0` for non-major courses)
    3. **GE Topic Relevance** (if `geTopicScores` non-empty): maximize `sum(geTopicScores.get(code, 0) * lecture_var)`
    4. **DAG Depth Tiebreaker**: maximize `sum(calculate_dag_depth(code) * lecture_var)`
    5. **Soft Time-Gap Deviation** (if `preferredGapMinutes is not None`): minimize `sum(|actual_gap - preferredGapMinutes|)` across adjacent same-day sections `adj_{i,j,d}`

---

## 2. Django `/api/agent/process/` & Express `/api/agent/chat` Contract

### Request (`Express -> Django POST /api/agent/process/`)
Includes existing fields plus:
- `preferences.desiredGeCount?: number`
- `preferences.preferredTimeGapMinutes?: number | null`
- `pendingInterrupt?: PendingGeInterrupt | null` (from latest conversation message metadata)

### Response (`Django -> Express`)
`data` envelope:
```json
{
  "response": "string",
  "proposedCourses": [],
  "toolCalls": [],
  "model": "string",
  "metadata": {
    "pendingInterrupt": null
  }
}
```

### Express `server/src/routes/agent.routes.ts` Persistence Rules
- Reads `pendingInterrupt` from `context` (last persisted message metadata) and forwards it to `AgentService.queryAgent`.
- Saves `metadata: { ...agentResult.metadata }` verbatim in `conversationQueries.insertMessage(...)`.
- Only clears & replaces non-imported `user_schedule` / `user_calendar_events` rows when `solve_schedule_tool` executed AND `proposedCourses.length > 0` (explicitly NOT when solver returned `INFEASIBLE`).

---

## 3. Shared Schemas & Preferences UI Contract

- `UserPreferencesSchema` & `OnboardingQuestionnaireSchema`:
  - `desiredGeCount: z.number().int().min(0).max(3).default(1)`
  - `preferredTimeGapMinutes: z.number().int().min(0).max(120).nullable().optional()`
- `PreferencesModal.tsx`:
  - Section 2 (`Quarter Capacity`): renders **"Desired GE Courses This Quarter"** range slider (`0–3`), displays `0 (All GEs Completed)` and locks to `0` when `remainingGEs.length === 0`.
  - Section 3 (`Time & Day Constraints`): renders **"Preferred Time Gap Between Classes"** control (`No Preference` toggle + `0–120` min slider, 15-min steps).
