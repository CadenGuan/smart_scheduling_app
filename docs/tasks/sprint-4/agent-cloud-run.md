---
id: agent-cloud-run
title: Host the agent on Cloud Run; deploy only client and server on Vercel
sprint: 4
story: "As a student, I want to open the app at a public URL, so that I can plan my schedule without running it locally."
assignee: srhsenth
estimate_hours: 3
pr: https://github.com/CadenGuan/smart_scheduling_app/pull/25
---

# agent-cloud-run: Host the agent on Cloud Run; deploy only client and server on Vercel

## Description

The Vercel build fails with `LAMBDA_SIZE_EXCEEDED`: the Django agent's bundle is about 6 GB (mostly PyTorch from `sentence-transformers`), and Vercel functions are capped at 500 MB. Removing packages would break the agent's retrieval features. This task moves the agent to Google Cloud Run, which builds the existing `agent_service/Dockerfile` with no bundle size limit, and keeps the client and server on Vercel. Implemented in PR #25 (https://github.com/CadenGuan/smart_scheduling_app/pull/25).

Target architecture:

```
Browser ─► Vercel: client (/)
        └► Vercel: server (/api/*) ─► Cloud Run: Django agent (via DJANGO_AGENT_URL)
```

## Specs

1. **`vercel.json`:** remove the `agent_service` service and the server's service binding to it. Vercel builds only `client` and `server`.
2. **`agent_service/cloudbuild.yaml` (new):** builds `agent_service/Dockerfile` with the repository root as the build context, because the Dockerfile copies `agent_service/...`. Set the build timeout to 30 minutes, because installing PyTorch is slow. Put the deploy command in the file's header.
3. **`.gcloudignore` (new):** `gcloud builds submit` uploads only `agent_service/` and skips `.env` files, virtualenvs and caches.
4. The server keeps reading the agent's address from `DJANGO_AGENT_URL`, which is set in Vercel to the Cloud Run service URL.
5. Document the post-merge steps in the PR: deploy the agent to Cloud Run (port 8000, 4 GiB memory, 2 CPU, unauthenticated, with `GEMINI_API_KEY`, `DJANGO_SECRET_KEY` and `DJANGO_DEBUG=False`), then set `DJANGO_AGENT_URL` in Vercel (no trailing slash) and redeploy.

## Requirements

- No application code changes.
- No secrets in the repository: `.env` files must be excluded from the Cloud Build upload, and keys are set as Cloud Run and Vercel environment variables.
- The local setup (`docker-compose`, `npm run dev`) must keep working unchanged.
- The Vercel build must no longer include any Python or agent build step.

## Acceptance criteria

This task only changes deployment config, so it is verified by deploying rather than by new unit tests. The existing test suites in CI must still pass.

- The Vercel preview for the PR builds `client` and `server` with no `agent_service` step and no `LAMBDA_SIZE_EXCEEDED` error.
- `gcloud builds submit --config agent_service/cloudbuild.yaml` builds the agent image, and the image deploys to Cloud Run.
- After `DJANGO_AGENT_URL` is set in Vercel, an agent feature in the deployed app (for example a chat message) gets a response.
- GitHub Actions CI passes on the PR.
