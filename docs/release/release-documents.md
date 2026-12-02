# SlugSchedule — Release Documents

**Course:** CSE 115A — Introduction to Software Engineering  
**Release:** Sprint 4 / Final Project Release  
**Date:** December 2, 2026  
**Repository:** https://github.com/CadenGuan/smart_scheduling_app

## 1. Purpose and Scope

This document provides installation instructions, dependency information, a user guide, an architectural overview, deployment notes, and verification commands for the SlugSchedule final project release. It complements the root `README.md` and `release-summary.md`; the repository's actual configuration files remain authoritative if deployment settings change.

## 2. System Requirements and Dependencies

| Component | Technology / requirement | Purpose |
|---|---|---|
| JavaScript runtime | Node.js 20+; npm 10+ | Install and run the TypeScript monorepo |
| Frontend | React 18, Vite, Tailwind CSS | Student-facing web application |
| API backend | Node.js, Express, TypeScript | Authentication, scheduling, persistence and APIs |
| Shared package | TypeScript, Zod | Shared contracts and request validation |
| Agent service | Python 3.11, Django, NetworkX | Conversational advising and prerequisite graph analysis |
| Data storage | SQLite | Local application data and user preferences |
| Container option | Docker and Docker Compose | Reproducible multi-service execution |
| Testing | Vitest, Supertest, Pytest, Playwright | Unit, integration, agent and E2E testing |

Exact JavaScript versions are recorded in `package-lock.json` and workspace manifests; Python packages are listed in `agent_service/requirements.txt`.

## 3. Installation and Local Setup

### 3.1 Clone the repository

```bash
git clone https://github.com/CadenGuan/smart_scheduling_app.git
cd smart_scheduling_app
```

For final grading, check out the team's designated release branch rather than assuming `main` is the submitted revision:

```bash
git fetch --all
git checkout <release-branch-name>
```

### 3.2 Install dependencies

```bash
npm install
npm run setup:agent
```

The agent setup script creates a Python 3.11 virtual environment under `agent_service/.venv` and installs its requirements. Python 3.11 must be discoverable as `python3.11` on macOS/Linux or through the Python launcher on Windows.

### 3.3 Run locally

```bash
npm run dev
```

The root README documents these default local addresses:

| Service | Address |
|---|---|
| Client | http://localhost:5173 |
| Express API | http://localhost:3001 |
| Agent | http://localhost:8000 |

The actual startup behavior is defined in `scripts/start-dev.mjs`; check console output for service readiness and any required local environment configuration.

### 3.4 Docker option

```bash
npm run docker:build
npm run docker:up
```

To stop the stack:

```bash
npm run docker:down
```

The repository's `docker-compose.yml` defines client, server and agent services. Docker is optional for the standard local installation.

## 4. Environment Configuration and Secrets

The project has authentication, calendar, and cross-service integrations that may require environment variables. Previously discussed server configuration includes the variable names `JWT_SECRET`, `GOOGLE_CLIENT_ID`, and `GOOGLE_CLIENT_SECRET`; the exact required set for the final release must be checked against the server and agent source/configuration.

- Supply secrets through local ignored environment files or deployment-platform secret settings.
- Never commit live OAuth credentials, JWT signing secrets, database credentials, or API keys.
- Configure Google OAuth authorized origins and redirect URLs for the actual environment.
- Keep frontend API routing, backend origin, agent-service endpoint, and CORS settings consistent.
- Restrict database access to the intended backend/service; do not expose database credentials in browser code.

No real secret values are included in this release document.

## 5. User Guide

### 5.1 Getting started

1. Open the deployed application or local client URL.
2. Complete the initial student questionnaire with degree status, course history, and scheduling preferences.
3. Authenticate if the selected flow requires a user account; optional Google Calendar authorization should be read-only.
4. Use the guided tour to locate the calendar, degree roadmap, deadlines, and SlugAgent assistant.

### 5.2 Build and review a schedule

1. Enter or update desired courses, academic requirements, and workload preferences.
2. Request a schedule or advising recommendation from SlugAgent.
3. Review the weekly calendar and any conflict or preference-violation indicators.
4. Ask the agent to explain a recommendation or adjust the workload (for example, “This is too much”).
5. Review prerequisite information before dropping a course or changing a plan.

### 5.3 Export a calendar

Use the application's calendar export action to generate an `.ics` file. Import it into a compatible calendar application such as Google Calendar, Apple Calendar, or Outlook. Review event times and reminders after import. Calendar export is distinct from direct write access to Google Calendar.

### 5.4 Other features

- **Degree roadmap:** Inspect course dependencies, prerequisites, and completion status.
- **Research deadlines:** Browse opportunities, filter deadlines, and export reminders.
- **Profile portability:** Export preferences to JSON and import them on another device.
- **Walkthrough:** Replay the interface tour using the tour control.

Some behavior may depend on user account state and whether optional external services are configured.

## 6. Architecture and Data Flow

The repository is a TypeScript/Python monorepo with these principal directories:

```text
client/           React + Vite web interface
server/           Express REST API and persistence
shared/           Shared types and Zod schemas
agent_service/    Django-based advising service and NetworkX tools
e2e/              Browser end-to-end tests
docs/             Scrum and project documentation
specs/            Specifications and planning artifacts
```

Typical user flow:

```text
Student / Browser
      |
      v
React Client  --->  Express API  --->  SQLite / application state
                         |
                         v
                 Python Agent Service
                         |
                         v
             Prerequisite and advising logic
```

The architecture document further distinguishes presentation, agent orchestration, and state/context persistence. The calendar component and agent can exchange planning changes through backend APIs. This is a conceptual overview; consult `SYSTEM_ARCHITECTURE.md` and `LOW_LEVEL_ARCHITECTURE.md` for design details.

## 7. Deployment Notes

The repository contains `vercel.json` for frontend deployment. The inspected configuration builds the `shared` and `client` workspaces and rewrites `/api/:path*` requests to a separately hosted backend on Google Cloud Run. Thus, **Vercel is not the entire runtime**: frontend availability alone does not establish that backend, agent, database, or OAuth integration is healthy.

**Repository-linked application:** https://smartschedulingapp-dun.vercel.app

For a release deployment:

1. Select the intended GitHub branch and verify its commit.
2. Configure the Vercel project/build settings for the frontend.
3. Verify the API rewrite destination and backend availability.
4. Configure server-side secrets and Google OAuth callback/origin settings.
5. Confirm backend-to-agent communication and persistence.
6. Run the production smoke test below before the TA demonstration.

Do not publish live secrets or private infrastructure credentials in release documentation.

## 8. Testing and Verification

Run these commands from the repository root:

```bash
npm run build
npm run typecheck
npm run test
npm run test:agent
npm run test:e2e
npm run lint
```

The README reports 314 passing automated tests (shared 47, server 153, client 95, agent 19). These counts describe the documented repository state and were **not rerun** in preparing this document. E2E tests may require the application to be running and Playwright browser dependencies installed.

### Production smoke-test checklist

- [ ] Public application loads without a blank screen or routing error.
- [ ] User onboarding/questionnaire is usable.
- [ ] Authentication works in the deployed environment.
- [ ] A schedule can be requested and previewed.
- [ ] Calendar conflicts and prerequisite information are shown appropriately.
- [ ] SlugAgent returns a response through the deployed backend.
- [ ] `.ics` export downloads and imports into a calendar client.
- [ ] Profile import/export behaves as documented.
- [ ] API failures are surfaced clearly rather than silently ignored.

Record actual results and any failures in the project's Test Plan and Report.

## 9. Troubleshooting

| Symptom | Initial checks |
|---|---|
| Frontend works but API calls fail | Verify API rewrite, backend health, CORS, and deployment environment. |
| Google sign-in fails | Verify OAuth client ID/secret, authorized origins, redirect URIs, and server environment. |
| Agent responses fail | Confirm Python agent is running and backend service-to-service configuration is correct. |
| Local startup fails | Verify Node/npm/Python versions, dependency installation, and service port conflicts. |
| Calendar events appear incorrect | Check time zones, event metadata, scheduling constraints, and `.ics` import behavior. |
| Tests fail | Use the release branch's lockfile, run package-specific tests, and inspect service prerequisites. |

## 10. Release Package and Reference Documents

The final release branch should include source code, available automated tests, Scrum artifacts, the Test Plan and Report, the Release Summary, and release documents. This document is supplementary to—not a replacement for—the existing technical documentation.

- [README](https://github.com/CadenGuan/smart_scheduling_app/blob/main/README.md)
- [Release Plan](https://github.com/CadenGuan/smart_scheduling_app/blob/main/release_plan.md)
- [System Architecture](https://github.com/CadenGuan/smart_scheduling_app/blob/main/SYSTEM_ARCHITECTURE.md)
- [Low-Level Architecture](https://github.com/CadenGuan/smart_scheduling_app/blob/main/LOW_LEVEL_ARCHITECTURE.md)
- [Agent Setup](https://github.com/CadenGuan/smart_scheduling_app/blob/main/agent_setup.md)
- [Testing Golden Rules](https://github.com/CadenGuan/smart_scheduling_app/blob/main/TESTING_GOLDEN_RULES.md)
- [Docker Compose](https://github.com/CadenGuan/smart_scheduling_app/blob/main/docker-compose.yml)
- [Vercel Configuration](https://github.com/CadenGuan/smart_scheduling_app/blob/main/vercel.json)

**Final verification note:** Replace the release-branch placeholder and update the known-issues section of `release-summary.md` after the team completes final acceptance testing.
