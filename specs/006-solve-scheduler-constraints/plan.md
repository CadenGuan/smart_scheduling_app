# Implementation Plan: Solve Scheduler with Degree Scoring, DAG Tiebreaking, GE Preferences & Constraints (`US-2-T-1`)

**Branch**: `006-solve-scheduler-constraints` | **Date**: 2026-12-01 | **Spec**: [spec.md](file:///Users/mac/Documents/Caden/UCSC/Fall2026/CSE115/smart-scheduling/smart_scheduling_app/specs/006-solve-scheduler-constraints/spec.md)  
**Input**: Feature specification from `/specs/006-solve-scheduler-constraints/spec.md`

## Summary

Implement the complete **US-2-T-1** scheduling architecture across `shared`, `client`, `server`, and `agent_service` strictly matching `docs/tasks/sprint-4/US-2-T-1.md` and `/grill-me` design decisions:
1. Structured degree requirement scraping (`degree_scraper.py` + `ingest_degrees.py` -> `degree_course_groups.json` + ChromaDB `degree_requirements` chunks) with hierarchical group weights (`1000/800/600/500/400/10`) and recursive terminal-to-prereq `calculate_dag_depth()` tiebreaking.
2. `desiredGeCount` (`0–3` slider, default `1`, auto-`0` when all GEs satisfied) and optional `preferredTimeGapMinutes` across `shared` Zod schemas, `PreferencesModal.tsx`, and Express user routes.
3. Stateless conversation-metadata GE preference interrupt (`agent.routes.ts` ↔ Django `agent.py`) supporting topic description queries (via optional ChromaDB `course_descriptions` + SQLite/Gemini scoring), explicit course validation/GE decrement (`PHIL 10`), `"no preference"` skip, and unrelated question cancellation.
4. Deterministic lexicographic OR-Tools CP-SAT constraints (weekday intervals, busy/break blocks, `earliestStartTime`/`latestEndTime`/`preferredFreeDays`, credit cap, lecture-discussion pairing, `L`-lab co-reqs, strict `requiredCourses` failing `INFEASIBLE` with conflict diagnostics, followed by pinned sequential optimization of `ge_slots`, literal `1000/800/600/500/400/10` group scores, GE topic scores, `calculate_dag_depth()` tiebreaker, and consecutive gap deviation minimization) with Express as the sole non-destructive DB writer.

## Technical Context

**Language/Version**: Python 3.12 (`agent_service`), TypeScript / Node 22+ (`shared`, `server`, `client`)  
**Primary Dependencies**: OR-Tools CP-SAT (`ortools>=9.11.0`), Django 5, LangChain + `langchain-google-genai`, ChromaDB (`chromadb>=0.5.0`), BeautifulSoup4, NetworkX, Zod, React 18, Express, Vitest, Supertest  
**Storage**: SQLite (`agent_service/data/academic_catalog.db`, `data/app.db`), JSON (`agent_service/data/course_dag.json`, `agent_service/data/degree_course_groups.json`), ChromaDB (`agent_service/data/chroma_db`)  
**Testing**: `pytest` + `pytest-cov` (`>=70%`), `vitest` + `supertest` (`shared`, `client`, `server`)  
**Target Platform**: Full-stack web service + local Python Django advisor service  
**Project Type**: Multi-workspace web application (`shared`, `server`, `client`, `agent_service`)  
**Performance Goals**: CP-SAT solve `< 2s` for Term 2270 catalog (`~2796` lecture sections); degree classification JSON loads `< 50ms`  
**Constraints**: No `langgraph` dependency; no PR #21 unrequested constraints (`soft 12-unit floor`, `<=1 GE category`, `standing bounds`); real Gemini + OR-Tools pipeline prioritized over `mock_agent.py`; Express sole DB writer; never silently drop infeasible `requiredCourses`  
**Scale/Scope**: ~5,384 catalog rows / ~1,090 DAG courses / ~60+ UCSC bachelor's degrees

## Constitution Check

*GATE: Checked before Phase 0 research and re-checked post Phase 1 design.*
- Repo `.specify/memory/constitution.md` retains starter placeholder text (no repo-specific restrictions added).
- Engineering discipline & quality gates from project CI/skills verified:
  - Test-first TDD coverage (`pytest-cov >= 70%`, `vitest` suites across `shared`, `client`, `server`).
  - Shared Zod contracts in `shared/` imported consistently by `client/` and `server/` (zero duplicated GE/preference enums).
  - Clean separation of concerns: Express (`server/src/routes/agent.routes.ts`) owns DB persistence; Python (`agent_service/agent/schedule_solver.py`) owns CP-SAT optimization cleanly with zero side effects.
  - All Phase 0 & Phase 1 checks **PASS** with zero unjustified complexity.

## Project Structure

### Documentation (this feature)

```text
specs/006-solve-scheduler-constraints/
├── spec.md                                 # Requirements & acceptance scenarios
├── plan.md                                 # This file
├── research.md                             # Phase 0 architectural & DOM research
├── data-model.md                           # Degree groups, preferences & interrupt schemas
├── quickstart.md                           # End-to-end validation steps
└── contracts/
    └── solver-and-interrupt.md             # API, CP-SAT, UI & metadata contracts
```

### Source Code (repository root)

```text
shared/
├── src/user.schema.ts                      # Add desiredGeCount & preferredTimeGapMinutes
├── src/onboarding.schema.ts                # Mirror optional preferences fields
└── tests/user.schema.test.ts               # Validate bounds, defaults & refinements

client/
├── src/components/layout/PreferencesModal.tsx  # GE count slider (auto-0) & gap input
└── tests/preferencesModal.test.ts              # UI rendering, auto-0 lock & save payload tests

server/
├── src/routes/users.routes.ts              # Server-side desiredGeCount = 0 auto-coercion
├── src/services/progress.service.ts        # Coerce desiredGeCount = 0 on complete GEs
├── src/services/context.service.ts         # Extract pendingInterrupt from last metadata
├── src/services/agent.service.ts           # Forward pendingInterrupt & return full metadata
├── src/routes/agent.routes.ts              # Persist metadata.pendingInterrupt & guard INFEASIBLE
└── tests/                                  # Supertest interrupt, auto-zero & persistence tests

agent_service/
├── agent/degree_scraper.py                 # Extract sc-RequiredCourses / h4 groups JSON
├── agent/management/commands/ingest_degrees.py  # Save degree_course_groups.json + ChromaDB
├── agent/dag_solver.py                     # calculate_dag_depth() terminal->prereq recursion
├── agent/schedule_solver.py                # CP-SAT constraints, scoring, DAG depth & gap penalty
├── agent/chroma_rag.py                     # Optional course_descriptions search helper
├── agent/tools.py                          # GE description query & solve_schedule_tool args
├── agent/agent.py                          # Stateless GE_PREFERENCE interrupt state machine
├── agent_api/prompt_builder.py             # Include desiredGeCount, gap & active interrupt context
├── agent_api/views.py                      # Pass pendingInterrupt + return metadata
├── data/degree_course_groups.json          # Tracked degree group classifications & scores
└── tests/                                  # pytest unit & AC1-AC6 scenario tests
```

**Structure Decision**: Multi-workspace enhancement touching `shared`, `client`, `server`, and `agent_service` with tracked `degree_course_groups.json` artifact and zero new external Python/Node packages.

## Complexity Tracking

No constitution violations; zero new infrastructure dependencies introduced (`langgraph` intentionally avoided via existing SQLite conversation metadata).
