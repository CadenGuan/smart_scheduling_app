---
id: agent-vercel-deps
title: Declare agent dependencies in pyproject.toml for Vercel
sprint: 3
story: "As a student, I want to open the app at a public URL, so that I can plan my schedule without running it locally."
assignee: srhsenth
estimate_hours: 2
pr: https://github.com/CadenGuan/smart_scheduling_app/pull/24
---

# agent-vercel-deps: Declare agent dependencies in pyproject.toml for Vercel

## Description

The `agent_service` build fails on Vercel with `ModuleNotFoundError: No module named 'django'` (`DJANGO_SETTINGS_FAILED`). When a Python service has a `pyproject.toml`, Vercel installs packages from it instead of from `requirements.txt`. The agent's `pyproject.toml` only holds tool configuration (ruff, mypy, pytest, coverage), so nothing is installed and Django cannot start. This task declares the agent's runtime dependencies in `pyproject.toml` so the deployed agent builds. Implemented in PR #24 (https://github.com/CadenGuan/smart_scheduling_app/pull/24).

## Specs

1. Add a `[project]` section to `agent_service/pyproject.toml` with `name = "agent_service"`, `version = "1.0.0"` and `requires-python = ">=3.11"`.
2. Add a `dependencies` list that matches `agent_service/requirements.txt` exactly: the same 16 packages, the same version ranges, in the same order.
3. Add a comment above the list explaining that Vercel reads this file instead of `requirements.txt`, and that the two lists must be kept in sync.
4. Leave the existing `[tool.*]` sections unchanged.

## Requirements

- Every package in `requirements.txt` must appear in `pyproject.toml` with the same version range, and no extra packages may be added.
- Local installs with `pip install -r requirements.txt` and the existing Dockerfile must keep working.
- The ruff, mypy, pytest and coverage settings must not change.
- Record the follow-ups in the PR: `sentence-transformers` pulls in PyTorch and may exceed size limits (fallback: run the agent as a container or use CPU-only PyTorch), and the catalog database and `chroma_db` data files are not committed, so lookups may return nothing on Vercel.

## Acceptance criteria

This task only changes packaging metadata, so it is verified by building and deploying rather than by new unit tests. The existing agent test suite must still pass.

- The package list in `pyproject.toml` matches `requirements.txt` exactly (same names, versions and order).
- A Vercel preview build of the branch installs the agent's dependencies and gets past the `No module named 'django'` error.
- The deployed agent responds when called through the deployed server.
- `pytest` in `agent_service` and GitHub Actions CI pass on the PR.
