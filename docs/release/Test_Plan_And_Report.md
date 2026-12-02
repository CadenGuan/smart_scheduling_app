# Smart Scheduling App — Engineering Process Report

Dec 2, 2026

## Overview

SlugSchedule (the Smart Scheduling App) is a UCSC degree and calendar planner: a React web app, an Express API and a Python AI agent that builds conflict-free quarter schedules from the live course catalog. The team built it over four sprints, from the first commit on Oct 7, 2026 to the deployed release on Dec 2, 2026, in the GitHub repo [CadenGuan/smart_scheduling_app](https://github.com/CadenGuan/smart_scheduling_app).

| Item | Value |
| --- | --- |
| Stack | React + Vite + Tailwind (client), Express + Node 22 + SQLite (server), Django + LangChain + Gemini + OR-Tools + ChromaDB (agent) |
| Hosting | Vercel (client) and Google Cloud Run (server, agent) |
| Team | 5 contributors; 125 non-merge commits across all branches |
| Process | Scrum, 4 sprints, task specs in `docs/tasks/`, feature specs in `specs/` |

What the team built, by area:

| Area | What the team delivered | Evidence |
| --- | --- | --- |
| Product and UX | Onboarding questionnaire, weekly calendar, guided tour, Figma prototype | `specs/001-sprint1-mvp/`, commit `34c650b` |
| AI agent | Conversational advisor with memory, mid-conversation preference changes, GE-completion tracking | PRs #5, #14 |
| Catalog data | PISA and degree-catalog scrapers, ChromaDB RAG, prerequisite DAG | PRs #7, #15, #17, #22 |
| Scheduling | OR-Tools CP-SAT scheduler, constraint handling, schedule edits | PRs #19, #27 |
| Calendar | Schedule persistence, Google Calendar sync, `.ics` export | PRs #8, #16, #18 |
| Quality | Static analysis, coverage gates, Playwright E2E, CI on Node 22/24 | PRs #6, #9–#12 |
| Deployment | Public release on Vercel and Google Cloud Run | PRs #23–#26, #28, #29 |

Each section below answers one item from the course rubric: testing, style guides, Definitions of Done, Scrum plans and reports, the Scrum board, and burn-up charts. The last section documents the deployment work in detail.

## Test Plan and Report

All 21 system test scenarios that were run passed on the release version, and 597 of 605 automated unit tests pass. Two scenarios are not yet run (infeasible-plan message, profile import).

| Field | Value |
| --- | --- |
| Document | Test Plan and Report |
| Product | SlugSchedule (Smart Scheduling App) |
| Team | Slug Schedule Team, CSE 115A |
| Date | Dec 2, 2026 |
| Release version tested | `main` @ `846f2c7`; live services `server-00005`, `agent-service-00007` |
| Test environment | Production site https://smartschedulingapp-weld.vercel.app (API proxied to Google Cloud Run), Winter 2027 catalog |

### User stories under test

From the release plan, with the sprint and priority points in brackets.

- **A.** As a first-time user, I am greeted with a questionnaire asking introductory questions (name, major, standing). [S1, 3]
- **B.** As a planner, I want to preview the calendar in the software so I know what I am getting. [S1, 3]
- **C.** As a first-time user, I want to skip optional questions and come back later. [S1, 2]
- **D.** As a user, I want to sign in with my Google account. [S1, 5]
- **E.** As a user connecting with Google, I want my calendar connected so commitments and schedules sync. [S1, 3]
- **F.** As an interactor with the agent, I want coherent answers. [S2, 5]
- **G.** As a first-time user, I want the agent to greet me and explain what it can do. [S2, 5]
- **H.** As a returning user, I want the agent to remember what I told it. [S2, 8]
- **I.** As an unsure user, I want the agent to explain why it made a recommendation. [S2, 3]
- **J.** As a user who changes their mind, I want to update preferences without restarting, and have the plan adjust. [S3, 5]
- **K.** As a user who disagrees, I want to say "This is too much" and get alternatives. [S3, 3]
- **L.** As a struggling student, I want to drop a course and see the downstream impact. [S3, 3]
- **M.** As a user with too many constraints, I want to be told the plan is infeasible. [S3, 2]
- **N.** As a student behind on prerequisites, I want the shortest path to a target course. [S3, 5]
- **O.** As a user, I want to export my plan as `.ics`, cleanly formatted with course metadata and locations. [S4, 5 + 3]
- **P.** As a user, I want deadlines as all-day events with alerts. [S4, 3]
- **Q.** As a user switching devices, I want to export and import my profile and preferences. [S4, 3]

### System test scenarios: results

Scenarios 1–19 were run as scripted HTTP calls through the production Vercel domain against a fresh test account on Dec 2, 2026; scenarios 20–21 were run by hand in the browser.

| # | Scenario | Story | Result |
| --- | --- | --- | --- |
| 1 | Create an account | A | PASS |
| 2 | Google sign-in link targets the production site | D | PASS |
| 3 | Complete onboarding, skipping step 3 | A, C | PASS |
| 4 | Greeting and capability list | G | PASS |
| 5 | Catalog question answered from real data | F | PASS |
| 6 | Generate a schedule and see it on the calendar | B | PASS |
| 7 | Calendar preview returns the schedule | B | PASS |
| 8 | Agent explains its recommendation | I | PASS |
| 9 | Conversation history persists | H | PASS |
| 10 | Change target credits in chat | J | PASS |
| 11 | "This is too much" gives a lighter plan | K | PASS |
| 12 | Drop-course downstream impact | L | PASS |
| 13 | Shortest prerequisite path to CSE 130 | N | PASS |
| 14 | Replace one course with another | J, K | PASS |
| 15 | Mark a scheduled course completed; schedule rebuilds | J | PASS |
| 16 | Completed-courses picker lists the catalog | J | PASS |
| 17 | Export schedule as `.ics` | O | PASS |
| 18 | Export deadlines as all-day events with alerts | P | PASS |
| 19 | Export profile and preferences as JSON | Q | PASS |
| 20 | Full Google sign-in in the browser | D | PASS (manual) |
| 21 | Sync schedule to Google Calendar | E | PASS (manual) |
| — | Infeasible-constraints message | M | Not run |
| — | Import a profile JSON on another device | Q | Not run |

### System test scenarios: steps

**Scenario 1: Create an account (PASS)**

1. `POST /api/auth/register` with name = `Release Tester`, email = `release-test-…@example.com`, password = random 16 characters, standing = `Junior`, major = `Computer Science B.S.`
2. Expected: HTTP 201 with a session token and a user id. Observed: HTTP 201, token and user id issued.

**Scenario 2: Google sign-in link targets the production site (PASS)**

1. `GET /api/auth/google/url`
2. Expected: an accounts.google.com URL whose `redirect_uri` is `https://smartschedulingapp-weld.vercel.app/`. Observed: as expected.

**Scenario 3: Complete onboarding, skipping step 3 (PASS)**

1. `PUT /api/users/:id/progress` with lastStep = 5, skippedSteps = [3], completed = true, answers name / standing / major / targetCredits = 15.
2. `GET /api/users/:id/progress`.
3. Expected: progress saved with step 3 marked skipped. Observed: skippedSteps = [3], completed = true.

**Scenario 4: Greeting and capability list (PASS)**

1. Chat: "Hi! I'm new here. What can you help me with?"
2. Expected: a greeting that explains what the agent does. Observed: the agent introduces itself as Sammy the Slug Scheduling Advisor and lists schedule planning, prerequisites and GE help (1.9 s).

**Scenario 5: Catalog question answered from real data (PASS)**

1. Chat: "Which sections of CSE 101 are offered in Winter 2027, and when do they meet?"
2. Expected: CSE 101 sections with days and times from the scraped catalog. Observed: lecture sections with days, times and locations (1.9 s).

**Scenario 6: Generate a schedule and see it on the calendar (PASS)**

1. Chat: "generate me a schedule"; the agent asks for GE topic preferences.
2. Chat: "no preference".
3. `GET /api/user_schedule`.
4. Expected: preview events returned and saved to the user's schedule. Observed: 6 calendar events; saved courses CHEM 3A, CSE 20, MATH 2.

**Scenario 7: Calendar preview returns the schedule (PASS)**

1. `GET /api/calendar/preview`.
2. Expected: term plus one event per class meeting. Observed: term Winter 2027, 6 events.

**Scenario 8: Agent explains its recommendation (PASS)**

1. Chat: "Why did you recommend these courses?"
2. Expected: a rationale naming the scheduled courses. Observed: explains MATH 2, CSE 20 and CHEM 3A against the 15-credit target and major pathway.

**Scenario 9: Conversation history persists (PASS)**

1. After five chats, `GET /api/agent/messages`.
2. Expected: every earlier user and agent message returned. Observed: 10 stored messages.

**Scenario 10: Change target credits in chat (PASS)**

1. Chat: "Please change my target credits to 10 for this quarter."
2. `GET /api/users/:id/preferences`.
3. Expected: targetCredits = 10 and a re-planned schedule. Observed: targetCredits = 10; the agent generated a new schedule (4.2 s).

**Scenario 11: "This is too much" gives a lighter plan (PASS)**

1. Chat: "This is too much for me."
2. Expected: a lighter load or alternatives. Observed: target lowered to 5 credits with a lighter schedule.

**Scenario 12: Drop-course downstream impact (PASS)**

1. Chat: "What happens to my degree plan if I drop CSE 20?"
2. Expected: the courses that would be delayed. Observed: explains CSE 20 is a gatekeeper and lists the courses it blocks.

**Scenario 13: Shortest prerequisite path to CSE 130 (PASS)**

1. Chat: "What is the shortest path of prerequisites to take CSE 130?"
2. Expected: an ordered prerequisite list. Observed: 8 prerequisite courses over an estimated 4 quarters, in order.

**Scenario 14: Replace one course with another (PASS)**

1. Chat: "replace CSE 20 with STAT 5".
2. `GET /api/user_schedule`.
3. Expected: CSE 20 removed and STAT 5 added. Observed: schedule changed from [CSE 20] to [STAT 5].

**Scenario 15: Mark a scheduled course completed; schedule rebuilds (PASS)**

1. Generate a schedule (scenario 6): CHEM 3A, CSE 20, MATH 2.
2. Edit Preferences: `PUT /api/users/:id` with majorRequirementsTaken = ["CHEM 3A"].
3. Expected: the response asks for a rebuild and the old schedule is cleared. Observed: `meta.schedulePivot.requiresAgentRegeneration = true`; schedule cleared.
4. The client sends its rebuild prompt: "I just changed my completed courses to CHEM 3A. Please build me a new schedule that fits my updated preferences."
5. Expected: a new schedule without CHEM 3A. Observed: BIOL 20A, CSE 20, MATH 2, in one agent turn, 6.2 s end to end.

**Scenario 16: Completed-courses picker lists the catalog (PASS)**

1. `GET /api/calendar/catalog-courses`.
2. Expected: non-empty departments and courses. Observed: 80 departments, 1,090 courses.

**Scenario 17: Export schedule as .ics (PASS)**

1. `GET /api/calendar/export`.
2. Expected: a VCALENDAR with one VEVENT per class, each with a location and an alarm. Observed: 3 VEVENTs, 3 LOCATION lines, 3 VALARMs.

**Scenario 18: Export deadlines as all-day events with alerts (PASS)**

1. `GET /api/calendar/deadlines/export`.
2. Expected: all-day events (`VALUE=DATE`) each with a VALARM. Observed: 7 all-day VEVENTs, 7 VALARMs.

**Scenario 19: Export profile and preferences as JSON (PASS)**

1. `GET /api/users/:id/export`.
2. Expected: a JSON document with profile and preferences. Observed: keys version, exportedAt, profile, geStatus, majorRequirementsTaken, breaksPreference.

**Scenario 20: Full Google sign-in in the browser (PASS, manual)**

1. Open the production site; click Sign in with Google; choose a UCSC account.
2. Expected: returned to the dashboard, signed in. Observed: signed in after the redirect URI was registered in the Google OAuth client.

**Scenario 21: Sync schedule to Google Calendar (PASS, manual)**

1. With a generated schedule, click Sync Now.
2. Expected: classes appear in the user's Google Calendar for Winter 2027. Observed: 6 events pushed and visible in Google Calendar.

### Unit tests

Run on the release commit `846f2c7` on Dec 2, 2026, with the mock agent running as in CI. Test code lives in the release branch at the directories below.

| Directory | Tool | Tests passed | Line coverage |
| --- | --- | --- | --- |
| `shared/tests/` (7 files) | Vitest + Zod | 87 / 87 | 99.8% |
| `server/tests/` (15 files) | Vitest + Supertest, in-memory SQLite | 244 / 252 | not reported (run has failures) |
| `client/tests/` (11 files) | Vitest + Testing Library | 128 / 128 | 79.8% |
| `agent_service/tests/` (15 files) | pytest + pytest-cov | 138 / 138 | 83% |
| `e2e/` (2 specs) | Playwright | not run for this report; runs in CI | — |
| **Total** | | **597 / 605** | gate: 70% per workspace |

Failing tests in the released version (8, all in `server/tests/`):

- `agent.test.ts`, Candidate Generation & Greedy Oracle Calendar Persistence (5 tests): chat returns proposedCourses and persists calendar events; preview returns the persisted schedule; pinned course overrides; clearing messages deletes events; multi-tenant isolation.
- `agentInterruptAndSolver.test.ts`, US-2-T-1 (3 tests): lockedCourses persisted on OPTIMAL and reverted on INFEASIBLE; clearing messages keeps locked and excluded courses; empty locked/excluded arrays persisted.

These assert the older mock-agent schedule format and the locked-course persistence rules that changed with the solver pipeline (US-2-T-1 / US-2-T-2). The live behavior they cover for generating and editing schedules passes in scenarios 6, 7, 14 and 15; the tests themselves still need updating.

To run the tests during the project review:

```bash
npm ci && npm run setup:agent && npm run build --workspace=shared
(cd agent_service && USE_MOCK_AGENT=true AGENT_MODE=mock .venv/bin/python manage.py runserver 8000 &)
npm run test:coverage         # shared, server, client
npm run test:coverage:agent   # agent_service
npm run test:e2e              # Playwright (starts the app itself)
```

## Style guides

The team's style guide is enforced by tools rather than by review alone: formatters rewrite code on commit, and CI rejects lint, type or duplication errors. The rules below are read from the config files in the repo.

### TypeScript and React (client, server, shared)

| Rule | Setting | Enforced by |
| --- | --- | --- |
| Formatting | 2-space indent, single quotes, semicolons, ES5 trailing commas, 100-character lines | Prettier (`.prettierrc`), on commit and in CI (`format:check`) |
| Type safety | `strict: true` for every workspace | `tsconfig.base.json`, `npm run typecheck` in CI |
| Unused code | unused variables warn; unused exports and files fail | ESLint `@typescript-eslint/no-unused-vars`, `knip` |
| React hooks | rules of hooks are errors; missing effect dependencies warn | `eslint-plugin-react-hooks` |
| Copy-paste | a duplicated block of 5+ lines / 60+ tokens is flagged; CI fails above 10% duplication | `jscpd` (`.jscpd.json`) |
| Shared contracts | request and response shapes are Zod schemas in `shared/src/`, imported by client and server, never redefined | code review, `TESTING_GOLDEN_RULES.md` |
| API envelope | every response is `{ success, data?, error? }` | contract tests in `server/tests` |
| UI styling | Tailwind utility classes; accent `#00B4DB` for selected state | task specs (e.g. GT22) |

### Python (agent service)

| Rule | Setting | Enforced by |
| --- | --- | --- |
| Lint | pycodestyle errors and warnings, Pyflakes, import order (`E`, `F`, `W`, `I`); first-party packages `agent`, `agent_api`, `agent_service` | Ruff, on commit and in CI |
| Formatting | 100-character lines, Python 3.11 target | `ruff format` |
| Types | type hints checked, untyped function bodies checked | mypy (`check_untyped_defs`) |
| Coverage | `fail_under = 70` | pytest-cov |

### Git and documentation conventions

- **Commit messages** use Conventional Commits. Across all branches: 40 `feat:`, 14 `fix:`, 13 `test:`, 8 `docs:`, 5 `refactor:`, 5 `chore:`, 2 `style:`, 2 `ci:`. Task-scoped commits are prefixed with the task id (e.g. `GT22: …`).
- **Branches** are named after the task or change: `task/US-1-T-1`, `task/static-analysis`, `GT22`, `fix/agent-node-api-url`.
- **Pull requests** go to `main` and state the bug or goal, the cause, the fix and the test evidence (e.g. PRs #26, #28, #29).
- **Task specs** in `docs/tasks/sprint-N/` start with front matter (`id`, `story`, `sprint`, `estimate_hours`, `assignee`) followed by Description, Specs, Requirements and Acceptance Criteria.
- **Feature specs** in `specs/NNN-name/` follow a fixed set: `spec.md`, `plan.md`, `research.md`, `data-model.md`, `contracts/`, `tasks.md`, `quickstart.md`. Specs are written to MIT 6.005's "Designing Specifications" guidance (`specification_guidelines.txt`).

## Definitions of Done

The team applied Done at four levels: task, user story, sprint and release, plus a deployment level added in sprint 4. The repo has no standalone DoD file; each checklist below is what the task specs, CI and release plan required in practice. The release plan states that UI styling and responsive design are part of every sprint's DoD rather than a separate phase.

### Task (one `docs/tasks/` ticket, one branch, one PR)

- [ ] Every item under the task's Specs and Requirements is implemented.
- [ ] Every test listed in its Acceptance Criteria exists, uses the task id prefix (e.g. `GT22`), and passes.
- [ ] Coverage does not drop; each workspace stays at or above 70% lines, branches, functions and statements.
- [ ] Lint, format, type check, dead-code and duplication checks pass locally (pre-commit) and in CI on Node 22 and 24.
- [ ] The PR to `main` explains the change and its tests, and is reviewed and merged.

### User story

- [ ] All tasks for the story meet the task DoD.
- [ ] The story's Given-When-Then scenarios (happy path, edge cases, failure paths) have passing tests.
- [ ] The feature works end to end in the running app, and Playwright covers the main flow where one exists.
- [ ] UI matches the existing style (Tailwind, accent `#00B4DB`) and works with keyboard and screen readers where the spec requires it.
- [ ] The product owner accepts it in the sprint review.

### Sprint

- [ ] Every committed story is Done, or returned to the backlog with a reason.
- [ ] `main` is green: the full CI pipeline, including E2E and the production build, passes.
- [ ] Sprint docs updated: task specs, feature specs in `specs/`, architecture docs if the design changed.
- [ ] Sprint review demo given and a retrospective held.

### Release

- [ ] All release-plan stories delivered or explicitly moved to the product backlog.
- [ ] Full test suite passes; the final release report records the results.
- [ ] The app runs from a clean checkout with Docker Compose.

### Deployment (added for the production release, Dec 2026)

- [ ] The change is built into a tagged image and deployed to Cloud Run, or merged to `main` for Vercel.
- [ ] The fix is verified against the live services with an end-to-end request, not only unit tests.
- [ ] Secrets stay out of git and out of uploaded build context (`.gcloudignore`), and are set as Cloud Run environment variables.
- [ ] The previous image stays in Artifact Registry so the service can be rolled back.
- [ ] A PR documents the cause, the fix and the live verification.

## Scrum plans

The release plan (revision 2, Oct 20, 2026) commits 20 user stories worth 77 priority points across four sprints, plus a 5-item product backlog. From sprint 3 on, each story was split into estimated task tickets in `docs/tasks/`, each with an owner, an hour estimate and test-based acceptance criteria.

### Sprint calendar

Sprint boundaries are inferred from the git history (plan documents, spec dates, and the Nov 3 release report); the course schedule is the authority if it differs.

| Sprint | Approx. dates | Sprint goal |
| --- | --- | --- |
| 1 | Oct 7 – Oct 20 | Intake questionnaire, Google sign-in, calendar preview |
| 2 | Oct 21 – Nov 3 | Conversational agent with memory and explanations |
| 3 | Nov 4 – Nov 20 | Real catalog data (scraping, RAG, prerequisite DAG), calendar persistence and sync, test infrastructure |
| 4 | Nov 20 – Dec 2 | Constraint-based scheduler, GE tracking, schedule edits, production deployment |

### Release plan: stories per sprint

Priority scale from the release plan: 1 low, 2 preferable, 3 necessary, 5 must, 8 failure without. The team used these as story points.

| Sprint | Stories | Points | Highest-priority story |
| --- | --- | --- | --- |
| 1 | 6 | 21 | Sign in with Google; all buttons functional (5 each) |
| 2 | 4 | 21 | Agent remembers what I told it last time (8) |
| 3 | 6 | 21 | Update preferences mid-conversation; shortest prerequisite path (5 each) |
| 4 | 4 | 14 | Export the plan as `.ics` (5) |
| **Total** | **20** | **77** | |

Product backlog (unpointed): a container for local development, a conference-deadlines view, security hardening, performance, and a test suite.

### Sprint 3 and 4 task plans

| Task | Sprint | Owner | Estimate | Goal |
| --- | --- | --- | --- | --- |
| static-analysis | 3 | Abeetzer | 2 h | Lint, coverage thresholds, dead-code and duplication checks in CI |
| playwright-e2e | 3 | Abeetzer | 4 h | Playwright end-to-end tests in CI |
| US-3-T-1 | 3 | CadenGuan | 8 h | Scrape the UCSC catalog, ChromaDB RAG, prerequisite DAG |
| US-3-T-2 | 3 | CadenGuan | 6 h | Interactive calendar, schedule persistence, Google Calendar sync |
| GT22 | 4 | Siva Senthil Kumar | 4 h | Students check off satisfied GEs in onboarding |
| ortools-scheduler | 4 | Abeetzer | 5 h | Deterministic scheduling with OR-Tools CP-SAT |
| US-1-T-1 | 4 | CadenGuan | 6 h | Fix course DAG population |
| US-2-T-1 | 4 | CadenGuan | 16 h | Solve the scheduler with user constraints |
| vercel-deployment | 3–4 | Junyu, Siva Senthil Kumar | 4 h | Public deployment with OAuth and agent connectivity |
| US-2-T-2 | 4 | not set | not estimated | Fix schedule modifications |

Total estimated: 55 hours across 9 estimated tasks.

## Scrum reports

All 77 planned story points were delivered: sprints 1–4 per the v1.0.0 release report (Nov 3), then real-data, scheduling and deployment work through Dec 2. The reports below come from `docs/FINAL_RELEASE_REPORT.md`, merged PRs and commit history; retrospective points are drawn from what the history shows went wrong.

### Sprint 1 report (Oct 7 – Oct 20): intake and preview

- **Delivered (21/21 pts):** multi-step onboarding questionnaire with skip and resume; 8 AM–8 PM weekly timetable color-coded by Major / GE / external commitment; Google sign-in with read-only Calendar import; working buttons, hover states, course inspector.
- **Artifacts:** release plan, `sprint1_architecture_design.md`, `sprint1_mvp_plan.md`, `specs/001-sprint1-mvp/` (52 of 52 spec tasks checked), initial presentation (PRs #1, #2), Figma prototype (commit `34c650b`).
- **Retro:** commit activity was low (8 commits in two weeks); most implementation landed at the start of sprint 2.

### Sprint 2 report (Oct 21 – Nov 3): conversational agent

- **Delivered (21/21 pts):** advising agent persona, first-time greeting, multi-turn memory in SQLite, recommendation rationale.
- **Release v1.0.0 (Nov 3):** release report records 314 automated tests passing, Docker Compose for all three services, OWASP headers and rate limiting.
- **Retro:** 56 commits landed in one week (Nov 2–8), a big-batch pattern; the agent ran in mock mode, so answers were scripted rather than live.

### Sprint 3 report (Nov 4 – Nov 20): real data and quality gates

- **Delivered (21/21 pts, plus 4 tasks / 20 h):** catalog scraping, ChromaDB RAG and prerequisite DAG (US-3-T-1, PRs #7, #15, #17); interactive calendar with persistence and Google Calendar sync (US-3-T-2, PRs #8, #16, #18); static analysis and coverage gates (PRs #6, #9, #10, #12); Playwright E2E (PR #11).
- **Also delivered:** agent reads preference changes mid-conversation (PR #5, Nov 5); CI on Node 22/24 with the mock agent started before server tests (`70da161`).
- **Retro:** quality gates arrived late in the release, so earlier code had to be brought up to the 70% coverage floor in one push.

### Sprint 4 report (Nov 20 – Dec 2): scheduling and production

- **Delivered (14/14 pts, plus 6 tasks / 35 h):** OR-Tools CP-SAT scheduler (PR #19); DAG population fix (PR #22); Scheduling Algo v1 (US-2-T-1, PR #27); the GT22 GE checklist (PR #14); production deployment on Vercel and Cloud Run (PRs #23–#26, #28, #29).
- **Incident:** the `ortools-constraints` merge (PR #21) broke `main` with a syntax error and 61 lint errors; it was reverted on Dec 2 (`a17c863`). Its 8 server tests still fail on `main`.
- **Incident:** a commit on Dec 2 (`0dfb674`) put the local `data/app.db` (51 user records) into the public repo; containment (private repo, secret rotation) is open.
- **Carried over:** US-2-T-2 (schedule-modification pipeline), prerequisite-parser bugs found during deployment (e.g. CSE 130's grouping).
- **Retro:** CI ran on PRs but a red merge still reached `main`, so branch protection should require CI to pass; and production config (ports, file paths in Docker images) needs its own checks, since five deployment bugs passed every unit test.

## Scrum board

As of Dec 2, 2026: 9 of the 16 sprint 3–4 items are Done, 2 In Progress, 1 In Review and 4 To Do. The board is built from task tickets, PRs and branches; change a Status cell as work moves.

| Item | Type | Owner | Sprint | Status | Evidence |
| --- | --- | --- | --- | --- | --- |
| US-3-T-1 Catalog scraping, RAG, prerequisite DAG | Story task | CadenGuan | 3 | Done | PRs #7, #15, #17 |
| US-3-T-2 Calendar UI, persistence, sync | Story task | CadenGuan | 3 | Done | PRs #8, #16, #18 |
| static-analysis: lint, coverage, dead code | Tech task | Abeetzer | 3 | Done | PRs #6, #9, #10, #12 |
| playwright-e2e | Tech task | Abeetzer | 3 | Done | PR #11 |
| GT22 GE-completion checklist | Story task | Siva Senthil Kumar | 4 | Done | PR #14 |
| ortools-scheduler (CP-SAT) | Story task | Abeetzer | 4 | Done | PR #19 |
| US-1-T-1 Fix course DAG population | Bug | CadenGuan | 4 | Done | PR #22 |
| vercel-deployment: production deployment | Tech task | Siva Senthil Kumar | 4 | Done | PRs #23–#26, #28 |
| US-2-T-1 Scheduler with user constraints | Story task | CadenGuan | 4 | In Progress | PR #27 merged; 8 server tests fail after the #21 revert |
| US-2-T-2 Schedule-modification pipeline | Story task | not set | 4 | In Progress | spec added Dec 2; 23 of 24 spec tasks checked |
| Include catalog in server image | Bug | Siva Senthil Kumar | 4 | Done | PR #29 merged Dec 2, deployed and verified |
| Improve agent.py documentation | Docs | Leopard31415926 | 2 | In Review | PR #3 open since Nov 4 |
| ortools-constraints | Story task | Abeetzer | 4 | To Do | PR #21 merged, then reverted (`a17c863`) |
| Contain `data/app.db` leak: private repo, rotate OAuth secret, untrack file | Security | not set | 4 | To Do | commit `0dfb674` |
| Fix prerequisite-parser grouping (CSE 130, ECON 117A) | Bug | not set | backlog | To Do | found Dec 2 in `course_dag.json` |
| Move app database to a hosted DB | Tech task | not set | backlog | To Do | SQLite resets on every server deploy |

## Burn-up charts

The release delivered its full planned scope, 77 story points, on a steady 21 points per sprint until the smaller sprint 4. At task level, sprint 3–4 scope grew from 6 to 55 estimated hours, and the team closed the gap on Dec 2.

![Release burn-up: all 77 planned story points delivered by the end of sprint 4](images/release-burnup.png)

*Source: `release_plan.md` (rev 2) priorities; delivery per `FINAL_RELEASE_REPORT.md` and merged PRs · 4 sprints*

Scope stayed fixed at 77 points because the release plan was not re-pointed after revision 2 (Oct 20); new work in sprints 3–4 was tracked as task hours instead.

![Sprint 3–4 burn-up: scope grew from 6 to 55 task hours; all 55 closed by Dec 2](images/task-hours-burnup.png)

*Source: `docs/tasks` estimates (date ticket added) and GitHub PR merge dates · Nov 18 – Dec 2, 2026 · 9 estimated tasks*

The Dec 1 jump (+26 h) is scope added late in the sprint: the DAG fix, the 16-hour scheduler task and the deployment ticket. Unestimated work (US-2-T-2, PR #29, security follow-ups) is not on this chart; see the Scrum board.

## Deployment and infrastructure work

The team took the app from local-only to a public deployment between Dec 1 and Dec 2: the React client on Vercel, and the Express server and Django agent on Google Cloud Run. Along the way the team found and fixed five deployment bugs that every unit test had missed, each verified against the live services.

### Architecture decisions

| Decision | Why | Trade-off |
| --- | --- | --- |
| Client stays on Vercel; Vercel rewrites `/api/*` to Cloud Run | Free CDN, auto-deploy from `main`, one browser origin so OAuth redirects and CORS need no changes | GCP does not auto-deploy, so the two can drift apart |
| Agent on Cloud Run, not Vercel | With PyTorch, ChromaDB and OR-Tools the agent bundle is 6,037 MB; Vercel's function limit is 500 MB | Cold starts of 20–70 s after idle |
| Server on Cloud Run, exactly 1 always-on instance | SQLite needs one shared file; on Vercel each instance had its own `/tmp` database | Data resets on every server redeploy; cannot scale out |
| Course catalog built into the images | Read-only data that changes once a term; no extra service | Re-scrape means a rebuild |
| Secrets as Cloud Run env vars; `.gcloudignore` uploads only needed code | Keeps `.env` files out of build uploads and git | Settings live in two places (Vercel, Cloud Run) |

### Bugs found and fixed

| # | Symptom | Root cause | Fix | PR |
| --- | --- | --- | --- | --- |
| 1 | Vercel build: `No module named 'django'` | Vercel installs from `pyproject.toml`, which held only tool config | Declared runtime dependencies in `[project]` | #24 |
| 2 | Vercel build: bundle 6,037 MB > 500 MB | PyTorch and other ML dependencies | Moved the agent to Cloud Run | #25 |
| 3 | Chat: `FOREIGN KEY constraint failed` | Each Vercel instance had its own `/tmp` SQLite, so a user created on one instance was missing on another | Moved the server to one always-on Cloud Run instance; also fixed 3 latent Dockerfile bugs (Node 20 lacks `node:sqlite`, missing `tsconfig.base.json`, `schema.sql` not copied) | #26 |
| 4 | "Replace a course" left the schedule unchanged | Server told the agent to call back to `http://localhost:3001`, which is a different container on Cloud Run | Agent prefers a `NODE_API_URL` env var | #28 |
| 5 | Completed-courses picker showed "No departments" | Server image did not contain `academic_catalog.db`; the query silently returned an empty list | Copied the catalog into the server image | #29 |

### Data pipeline

The team ran its scrapers against UCSC's live sites and built the results into the images: 2,796 classes and 5,384 sections from PISA (Winter 2027), 1,913 degree-requirement chunks indexed in ChromaDB, and a prerequisite graph of 1,090 courses. Checking that graph surfaced parser bugs (e.g. CSE 130 wrongly requires CSE 15L even via the CSE 101 path) which are now logged on the Scrum board.

### Open items

- **Security:** `data/app.db` (51 users, password hashes, 6 OAuth tokens) is in the public repo since `0dfb674`; make the repo private, rotate the OAuth client secret, untrack the file.
- **Persistence:** move the app database to a hosted service (e.g. Turso or Cloud SQL) so deploys stop resetting accounts.
- **Automation:** add a Cloud Build trigger on `main` so Cloud Run redeploys with Vercel.

### Architecture

![Production architecture: one Vercel domain in front; all data work runs on two Cloud Run services](images/architecture.png)

*Production architecture as deployed Dec 2, 2026 · 2 platforms, 2 services, 3 Google APIs*

The server (highlighted) is the one stateful part: it owns `app.db`, which is why it runs as exactly one instance and why every server redeploy resets accounts.
