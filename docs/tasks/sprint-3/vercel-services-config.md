---
id: vercel-services-config
title: Vercel services config for client, server, and agent
sprint: 3
story: "As a student, I want to open the app at a public URL, so that I can plan my schedule without running it locally."
assignee: srhsenth
estimate_hours: 2
pr: https://github.com/CadenGuan/smart_scheduling_app/pull/23
---

# vercel-services-config: Vercel services config for client, server, and agent

## Description

The app has three parts (the Vite client, the Express server and the Django agent), and until now each one had to be run by hand. To give students and graders a public URL, all three need to deploy together as a single Vercel project. This task adds a `vercel.json` that uses Vercel Services to build and route the three parts, keeps the agent private, and connects the server to the agent automatically. Implemented in PR #23 (https://github.com/CadenGuan/smart_scheduling_app/pull/23).

## Specs

Add a `vercel.json` at the repository root that defines three services:

1. **client** (`root: client`, framework `vite`): builds the `shared` workspace and then the client, serves `dist`, and rewrites every path to `/index.html` so deep links and page refreshes work.
2. **server** (`root: server`, framework `express`): builds the `shared` workspace first, because the server imports it from `shared/dist`. It gets `DJANGO_AGENT_URL` through a service binding to `agent_service`.
3. **agent_service** (`root: agent_service`, framework `django`): has no public route. Only the server can reach it.

Top-level routing:

1. `/api/*` goes to the `server` service.
2. Every other path goes to the `client` service.

Document the environment variables the deployment needs in the PR: `DB_PATH=/tmp/app.db`, `JWT_SECRET`, `DJANGO_SECRET_KEY`, `DJANGO_DEBUG=False`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI` and `GEMINI_API_KEY`.

## Requirements

- The agent service must not be reachable from a public route.
- The server must find the agent through the service binding, not a hard-coded URL.
- `DB_PATH` must point to `/tmp`, because the project folder is read-only on Vercel.
- The config must validate against the Vercel `vercel.json` schema (`$schema: https://openapi.vercel.sh/vercel.json`).
- No application code changes; existing local development (`npm run dev`, `docker-compose`) keeps working.
- Record the known risks in the PR: SQLite in `/tmp` does not persist between instances, and the agent's Python dependencies may exceed function size limits.

## Acceptance criteria

This task only adds deployment config, so it is verified by deploying rather than by new unit tests. The existing test suites in CI must still pass.

- A Vercel preview deploy of the branch builds all three services.
- Opening the deployed URL loads the client, and refreshing on a deep link (for example `/dashboard`) still loads the app.
- A request to `/api/...` on the deployed URL is handled by the Express server.
- The agent service has no public URL, and the server can reach it through `DJANGO_AGENT_URL`.
- GitHub Actions CI passes on the PR.
