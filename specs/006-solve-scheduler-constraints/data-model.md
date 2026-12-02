# Data Model: US-2-T-1 Solve Scheduler & Constraints

## 1. `DegreeCourseGroups` (`agent_service/data/degree_course_groups.json`)

JSON dictionary keyed by normalized degree title (e.g., `"Computer Science B.S."`, `"Microbiology B.S."`):

```json
{
  "Computer Science B.S.": {
    "url": "https://catalog.ucsc.edu/...",
    "groups": {
      "LOWER_DIVISION": ["CSE 12", "CSE 13S", "CSE 16", "CSE 20", "CSE 30", "MATH 19A", "MATH 19B"],
      "UPPER_DIVISION": ["CSE 101", "CSE 102", "CSE 103", "CSE 120", "CSE 130"],
      "COMPREHENSIVE": ["CSE 115B", "CSE 115C", "CSE 115D"],
      "DC": ["CSE 115A", "CSE 185E", "CSE 185S"],
      "ELECTIVES": ["CSE 107", "CSE 110A", "CSE 111", "CSE 140"]
    },
    "scores": {
      "CSE 30": 1000,
      "CSE 101": 800,
      "CSE 115B": 600,
      "CSE 185S": 500,
      "CSE 140": 400
    }
  }
}
```

### Scoring Constants
| Group Key | Canonical Score | Heading Matches (case-insensitive) |
|---|---|---|
| `LOWER_DIVISION` | `1000` | `Lower-Division Courses`, `Lower Division`, `Foundation Courses` |
| `UPPER_DIVISION` | `800` | `Upper-Division Courses`, `Core Courses`, `Upper Division Core` |
| `COMPREHENSIVE` | `600` | `Comprehensive Requirement`, `Senior Exit Requirement`, `Capstone` |
| `DC` | `500` | `Disciplinary Communication (DC) Requirement`, `Disciplinary Communication` |
| `ELECTIVES` | `400` | `Electives`, `Major Electives`, `Upper-Division Electives` |
| `OTHER` (fallback) | `10` | Courses not found in any of the 5 degree groups |

- Multi-group rule: if a course appears in multiple groups, its score is `max(group_scores)`.

---

## 2. `UserPreferences` Extensions (`shared/src/user.schema.ts` & `shared/src/onboarding.schema.ts`)

| Field | Type | Constraints | Default | Persistence |
|---|---|---|---|---|
| `desiredGeCount` | `number` (int) | `0 <= val <= 3` | `1` (auto-coerced to `0` when `geStatus.remaining.length === 0`) | `users.preferences` JSON + UI slider |
| `preferredTimeGapMinutes` | `number \| undefined \| null` | `0 <= val <= 120` | `undefined` (No preference) | `users.preferences` JSON + UI slider/toggle |

### Normalization Invariant
- Whenever `normalizeGeStatus(geStatus).remaining.length === 0`, Express `PUT /api/users/:id`, `PUT /api/users/:id/preferences`, `POST /api/users/:id/import`, and `ProgressService` MUST coerce `preferences.desiredGeCount = 0`.
- Editing `desiredGeCount` or `preferredTimeGapMinutes` is **not** a macro-pivot trigger in `CalendarService.handleMacroHardPivot` / `PreferenceSyncService.applyChange`.

---

## 3. `PendingGeInterrupt` (Conversation Metadata)

Stored inside `conversations.metadata` JSON (`{ model: string, pendingInterrupt?: PendingGeInterrupt | null }`) and passed into `AssembledContext`:

```ts
export interface PendingGeInterrupt {
  kind: 'GE_PREFERENCE';
  originalPrompt: string;
  desiredGeCount: number;
  remainingGes: string[];
  createdAt: string;
}
```

### State Transitions
1. **IDLE -> GE_PREFERENCE**: User requests schedule generation AND `desiredGeCount > 0` AND `remainingGes.length > 0` AND initial prompt states no GE topic/orientation or explicit GE/required course.
2. **GE_PREFERENCE -> IDLE (Topic / Description Search)**: User responds with topic/orientation (e.g. *"Harry Potter"*); agent matches GE catalog descriptions, passes boosted GE candidates to `solve_schedule`, clears `pendingInterrupt = null`.
3. **GE_PREFERENCE -> IDLE (Specific Course)**: User specifies course (e.g. *"PHIL 10"*); agent checks offered status, adds to `requiredCourses`, decrements `desiredGeCount` by `1` if `PHIL 10`'s `ge` satisfies a remaining GE category, runs `solve_schedule`, clears `pendingInterrupt = null`.
4. **GE_PREFERENCE -> IDLE (No Preference / Skip)**: User says `"no"`, `"none"`, `"any"`, or `"no preference"`; agent runs `solve_schedule` with `desiredGeCount`, clears `pendingInterrupt = null`.
5. **GE_PREFERENCE -> IDLE (Unrelated Question)**: User asks an informational question (e.g. `"What are prereqs for CSE 101?"`); agent clears `pendingInterrupt = null` and answers normally without calling `solve_schedule`.

---

## 4. `SolveScheduleRequest` / `SolveScheduleResult`

- **Request `chat_context`**:
  - `requiredCourses: string[]` (hard `x == 1`)
  - `desiredGeCount: number` (after subtracting any satisfied GE in `requiredCourses`)
  - `remainingGes: string[]`
  - `preferredGapMinutes: number | null`
  - `geTopicScores: Record<string, number>` (0–100 relevance boosts from description search)
  - `major: string`
- **Result**:
  - `status`: `"OPTIMAL" | "FEASIBLE" | "INFEASIBLE"`
  - `proposedCourses`: `CalendarEvent[]` (`[]` on `INFEASIBLE`)
  - `totalCredits`: `number` (`0` on `INFEASIBLE`)
  - `reason`: `string | null` (populated on `INFEASIBLE` with exact unmet/unoffered/conflicting constraint reason)
