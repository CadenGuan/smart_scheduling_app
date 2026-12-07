---
id: engineering-process-report
title: Engineering process report for final submission
sprint: 4
story: "As a grader of the final release, I want one report on how the team planned, built and tested the app, so that I can evaluate the team's engineering process."
assignee: srhsenth
estimate_hours: 4
pr: https://github.com/CadenGuan/smart_scheduling_app/pull/30
---

# engineering-process-report: Engineering process report for final submission

## Description

The final project submission requires a report that documents the team's engineering process: the test plan and its results, the style guides, the Definitions of Done, the Scrum plans, reports and board, burn-up charts, and how the app is deployed. This information is spread across the repository, the git history and the deployed site. This task collects it into one report, `docs/release/Test_Plan_And_Report.md`, backed by real test runs. Implemented in PR #30 (https://github.com/CadenGuan/smart_scheduling_app/pull/30).

## Specs

Add `docs/release/Test_Plan_And_Report.md` and the images it references under `docs/release/images/` (`architecture.png`, `release-burnup.png`, `task-hours-burnup.png`). The report has these sections:

1. **Test Plan and Report:** follows the course template. System test scenarios mapped to user stories, each with inputs, expected output, observed output and Pass/Fail, plus unit test results by directory.
2. **Style guides:** TypeScript/React and Python rules and the tools that enforce them (Prettier, ESLint, knip, jscpd, Ruff, mypy), plus commit, branch, PR and spec conventions.
3. **Definitions of Done:** checklists for a task, a story, a sprint, a release and a deployment.
4. **Scrum plans:** sprint calendar, release-plan stories and points per sprint, and the sprint 3–4 task plans.
5. **Scrum reports:** deliverables, incidents and a retrospective for each sprint.
6. **Scrum board:** status of every sprint 3–4 item.
7. **Burn-up charts:** release story-point burn-up and sprint 3–4 task-hour burn-up.
8. **Deployment:** the Vercel + Cloud Run architecture, the deployment bugs that were fixed, and open items.

## Requirements

- Every number in the report must come from a real run: system test scenarios run against the live deployed site, and unit tests run with the mock agent the same way CI runs them. Record the commit and deployment revisions used.
- Failing tests must be listed and explained, not left out.
- Scenarios that can't be automated (Google sign-in, Calendar sync) must be marked as checked manually.
- Sprint dates inferred from git history and Scrum board owners must be confirmed by team members before merging.
- Known security issues found while writing the report (for example committed user data in `data/app.db`) must be listed as open items.
- Documentation only: no application code changes.

## Acceptance criteria

This task adds documentation only, so it is verified by review rather than by new unit tests. The existing test suites in CI must still pass.

- The report contains all eight sections listed in Specs, and the Test Plan and Report section follows the course template.
- Every system test scenario names its user story and has inputs, expected output, observed output and Pass/Fail.
- The unit test totals match a run of the test suites at the recorded commit, and every failing test is listed with a reason.
- All three images render in the report on GitHub.
- A teammate has checked the sprint dates and Scrum board owners.
- GitHub Actions CI passes on the PR.
