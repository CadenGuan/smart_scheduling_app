# Research & Design Decisions: US-2-T-1 Solve Scheduler & Constraints

## Overview
Consolidates codebase findings and `/grill-me` architectural decisions for `006-solve-scheduler-constraints`.

---

### R1. Scope Baseline vs. PR #21 (`ortools-constraints`)
- **Decision**: Implement strictly from `docs/tasks/sprint-4/US-2-T-1.md` and `/grill-me` decisions on the real Gemini + OR-Tools pipeline; do not import PR #21's extra constraints (no soft 12-unit floor, `<= 1` per GE category limit, or standing/frosh course-number locks) and do not invest new orchestration into `mock_agent.py`.
- **Rationale**: User review explicitly rejected mock-heavy design and confirmed strict alignment with `US-2-T-1.md` specifications.
- **Alternatives considered**: Porting PR #21's CP-SAT additions wholesale (rejected in Q1).

### R2. UCSC Degree Catalog DOM Structure & Course Classification
- **Decision**: Parse `<div id="degree-req">` sections in `agent_service/tests/fixtures/cs_bs.html` and live `catalog.ucsc.edu` pages via `<h4 class="sc-RequiredCoursesHeading2">` (plus common aliases such as `Foundation Courses`, `Core Courses`, `Upper-Division Core`, `Disciplinary Communication`, `Comprehensive`/`Senior Exit`, `Electives`), persisting `agent_service/data/degree_course_groups.json` alongside ChromaDB `degree_requirements` plain-text chunks.
- **Rationale**: Verified in `cs_bs.html` lines 335–595 that `<div id="degree-req">` uses `<h4 class="sc-RequiredCoursesHeading2">` labels (`Lower-Division Courses`, `Upper-Division Courses`, `Electives`, `Disciplinary Communication (DC) Requirement`, `Comprehensive Requirement`). Storing both a tracked JSON map and ChromaDB text chunks gives O(1) deterministic scoring in OR-Tools while preserving RAG Q&A (e.g. *Microbiology B.S.: STAT 5 vs STAT 7/7L?*).
- **Alternatives considered**: Dynamic ChromaDB queries at solve time (too slow and non-deterministic for solver weights).

### R3. Lexicographic CP-SAT Hierarchy & Recursive Terminal-to-Prerequisite DAG Depth
- **Decision**: Implement `calculate_dag_depth(dag)` by identifying terminal courses (zero outgoing prerequisite dependents in the active DAG), traversing reverse prerequisite edges (`prereq -> dependent`), and memoizing maximum distance from any terminal course (`depth(c) = 0` for terminals; `1 + max(depth(child))` otherwise). Combine tiers cleanly via **lexicographic CP-SAT passes** on one `CpModel` (Pass 1: maximize `ge_slots` -> pin `== opt`; Pass 2: maximize literal `group_score` `1000/800/600/500/400/10` -> pin `== opt`; Pass 3: maximize `geTopicScores` if present -> pin `== opt`; Pass 4: maximize `dag_depth` -> pin `== opt`; Pass 5: minimize `|actual_gap - preferredTimeGapMinutes|`).
- **Rationale**: Eliminates arbitrary integer scaling constants (`* 100` / `150_000`) while guaranteeing strict priority ordering in integer CP-SAT (`CSE 30 > CSE 40` within `1000`, GE slots never starved by major courses, and minute-level time gaps never invert course selection).
- **Alternatives considered**: Single-pass scaled integer objective (`group_score * 100 + depth - gap_penalty`), which requires synthetic multipliers because OR-Tools CP-SAT only accepts integers.

### R4. Stateless Metadata Interrupt vs. LangGraph Dependency
- **Decision**: Implement the two-turn GE preference interrupt using a stateless `pendingInterrupt` field in Express `conversations.metadata` + `ContextService` ↔ Django `process_agent_query`, instead of installing `langgraph`.
- **Rationale**: `langgraph` is not in `agent_service/requirements.txt` and Express already persists per-turn `metadata` in SQLite (`conversations` table) with a 10-message sliding window.
- **Alternatives considered**: Installing `langgraph` + SQLite checkpointer (rejected in Round 1 Q3).

### R5. GE Topic Description Search (`academic_catalog.db` + Optional ChromaDB Index)
- **Decision**: Match natural-language GE preferences (e.g. `"a GE about Harry Potter"`) against `ge IS NOT NULL AND section_type = 'LECTURE'` rows in `academic_catalog.db` using ChromaDB `course_descriptions` semantic retrieval when indexed plus SQLite keyword / Gemini relevance scoring fallback.
- **Rationale**: Works seamlessly offline in unit tests (SQLite fixtures) and accurately handles thematic queries in live mode where exact title strings might differ from catalog descriptions.
- **Alternatives considered**: Mandatory ChromaDB `course_descriptions` rebuild during `ingest_pisa` only (brittle if index absent); SQL `LIKE` only (misses thematic descriptions).

### R6. Adjacent Same-Day Time Gap Deviation Modeling in CP-SAT
- **Decision**: For `preferredTimeGapMinutes = G`, introduce boolean adjacency variables `adj_{i,j,d}` for non-overlapping same-day lecture/discussion section pairs `(i, j)` (`start_j >= end_i`) on day `d` whenever no third selected section `k` lies between `[end_i, start_j]`. Minimize `sum(|actual_gap - G|)` in the final lexicographic CP-SAT pass after `ge_slots`, `group_score`, `geTopicScores`, and `dag_depth` are pinned at their optimal values.
- **Rationale**: Only consecutive scheduled classes create actual student waiting gaps, and minimizing gap deviation in its own pinned lexicographic pass ensures time-gap minutes shape section timing without distorting degree-requirement priorities.
- **Alternatives considered**: Penalizing all `(i, j)` pairs unconditionally or mixing minute penalties with unscaled scores.

### R7. Single-Writer Persistence & Infeasibility Safety
- **Decision**: Express `server/src/routes/agent.routes.ts` remains the sole database writer (`user_calendar_events` + `user_schedule`) ONLY when `solve_schedule_tool` returns `OPTIMAL` or `FEASIBLE` with courses; on `INFEASIBLE` (e.g. conflicting or unoffered required courses), existing schedule rows are untouched and the conflict explanation is returned verbatim to the user.
- **Rationale**: Prevents double-writes from Python + Express, keeps `solve_schedule()` / `solve_schedule_tool` pure for tests, and satisfies AC1/AC2/AC6 hard-constraint failure guarantees.
