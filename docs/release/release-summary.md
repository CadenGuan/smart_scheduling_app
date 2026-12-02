# SlugSchedule — Release Summary Document

**Course:** CSE 115A — Introduction to Software Engineering  
**Product:** SlugSchedule (Smart Scheduling App)  
**Team Name:** SlugSchedule Team  
**Release:** Sprint 4 / Final Project Release  
**Date:** December 2, 2026  
**Repository:** https://github.com/CadenGuan/smart_scheduling_app  
**Release branch:** `release/final-project` (designated final submission branch; create from the final stable `main` commit before submission)

## 1. Release Overview

SlugSchedule is a UCSC-focused academic planning application combining student preferences, degree requirements, prerequisite relationships, calendar constraints, and conversational advising. The release repository documents a React/TypeScript client, Node.js/Express API, Python/Django agent service, shared validation schemas, and automated tests. The intended production topology is a Vercel-hosted web frontend integrated with backend and agent services hosted on Google Cloud Platform (GCP). The release is intended for demonstration and review as a self-contained repository branch.

This summary distinguishes **documented functionality** from **final acceptance verification**. Feature descriptions are based on the repository README and release plan; they are not a claim that every production integration has passed end-to-end testing.

## 2. Key User Stories and Acceptance Criteria

| ID | Key user story | Acceptance criteria | Evidence / release status |
|---|---|---|---|
| US-01 | As a new student, I want to provide my academic status and preferences so the system can personalize my schedule. | The interface collects student/degree information and scheduling preferences; optional information can be revisited; supplied values are available to planning features. | Questionnaire and profile flows are included in the release plan and architecture; final full-flow verification pending. |
| US-02 | As a user, I want to sign in and retain my planning information. | Authentication rejects invalid credentials, establishes an authorized session, and protects private user routes. | Auth routes, JWT, hashing and rate-limiting are documented. Google sign-in is a planned story; its deployed OAuth flow requires a separate smoke test. |
| US-03 | As a student, I want a calendar preview to evaluate my proposed timetable. | A weekly grid shows course events with meaningful labels and time placement; schedule conflicts and preference violations are visible. | Weekly calendar and conflict badges documented in README. |
| US-04 | As a student, I want to export my schedule so I can use it in my calendar application. | Export produces an RFC 5545 `.ics` file with usable event times and course metadata that can be imported by a compatible calendar application. | `.ics` generation and reminders documented in README; final import smoke test recommended. |
| US-05 | As a student, I want the advising agent to explain course suggestions and adjust workload. | The agent responds to planning questions, provides a reason for recommendations, and handles a request such as “This is too much” with an adjusted suggestion. | Conversational advising and pacing adjustments documented in README; live service availability should be checked. |
| US-06 | As a student, I want to understand prerequisites and the impact of dropping a course. | The system identifies missing prerequisites, displays a course dependency path, and communicates downstream effects of removing a course. | NetworkX prerequisite graph, roadmap and drop-impact analysis documented. |
| US-07 | As a returning student, I want to preserve or transfer preferences. | Profile and preference data can be exported as JSON and re-imported without losing the documented fields; agent conversations preserve relevant context where supported. | Profile import/export and conversational memory documented. |
| US-08 | As a student, I want to account for existing calendar commitments. | Existing busy periods are displayed or used as scheduling constraints without writing to the external calendar. | Read-only Google Calendar integration is described in the release plan/README; OAuth consent and production access require final validation. |
| US-09 | As a new user, I want guidance on how to use the application. | A guided walkthrough identifies key interface areas and can be replayed. | Six-step tour and saved completion state documented. |
| US-10 | As a student, I want to track academic and research deadlines. | A deadline view supports relevant filters and can export deadline reminders. | Deadline hub and `.ics` export documented. |

**Acceptance interpretation:** The criteria above are testable release-review checks aligned with the original user stories. They should not be treated as signed-off acceptance results until the team executes the final demonstration checklist.

## 3. Known Bugs, Problems, and Release Risks

### 3.1 Confirmed Known Defects

The following four issues or limitations have been reported by the team and are disclosed for release review.

#### KD-01 — AI Agent Response Timeout

- **Description:** The AI assistant (Sammy) may occasionally fail to return a text response after a user submits a prompt.
- **Conditions:** This may occur when the backend or agent service has been inactive for an extended period or is restarting.
- **Expected behavior:** The assistant returns a response to the user's prompt.
- **Actual behavior:** The request may time out without displaying a response.
- **Workaround:** Wait for the backend and agent services to become available, then retry the request.
- **Status:** Known intermittent issue; not confirmed resolved.

#### KD-02 — Academic Catalogue Database Connectivity on Startup

- **Description:** During initial setup or startup, the agent may have connectivity issues with `academic_catalogue.db`, preventing it from verifying some courses mentioned in user prompts.
- **Conditions:** The issue has been observed around agent setup/startup; the precise root cause has not been confirmed.
- **Expected behavior:** The agent accesses the academic catalogue database and verifies prompted courses on the first request.
- **Actual behavior:** Course verification may fail on the initial prompt because the database connection is unavailable.
- **Workaround:** Submit the prompt again; retrying typically resolves the issue.
- **Status:** Known intermittent issue; not confirmed resolved.

#### KD-03 — Incomplete Course History May Prevent Schedule Generation

- **Description:** The scheduling system relies on users to accurately enter all courses they have previously completed.
- **Conditions:** A user omits a completed course or submits an incomplete course history.
- **Expected behavior:** The system generates a valid schedule using accurate completed-course information and remaining degree requirements.
- **Actual behavior:** Missing course information may cause the scheduling process to become blocked or prevent a valid schedule from being generated.
- **Workaround:** Review and accurately enter all previously completed courses before requesting a schedule.
- **Status:** Known limitation dependent on user-provided course history.

#### KD-04 — Pull Requests Failing CI/CD Pipeline Checks

- **Description:** Multiple pull requests in the repository did not pass every automated check in the CI/CD pipeline.
- **Conditions:** This issue occurs when a pull request triggers the repository's automated validation workflow and one or more checks fail.
- **Expected behavior:** Pull requests pass the applicable CI/CD checks before being merged into the release branch.
- **Actual behavior:** Several pull requests have had one or more failing checks; the specific failing checks and root causes have not been provided for this summary.
- **Workaround:** Review the failing workflow logs, address the reported issues, and rerun the checks before merging. If an exception is necessary, document the failure and obtain team approval rather than treating the checks as passed.
- **Status:** Known development/release-process issue; final release-branch CI/CD status requires verification.

### 3.2 Additional Release Risks Requiring Verification

The items below are **potential risks or final verification tasks**, not additional confirmed defects.

| Item | Description / risk | Priority | Suggested verification |
|---|---|---|---|
| R-01 | Google OAuth and read-only Calendar access depend on correctly configured credentials, authorized redirect URLs, and deployment environment. | High | Sign in with a test account and confirm calendar permissions and conflict display. |
| R-02 | The Vercel frontend and GCP-hosted backend/agent may have network, CORS, routing, or service-availability issues beyond the two reported defects. | High | Complete a production end-to-end agent request and inspect server responses. |
| R-03 | Course and GE/degree data may not cover every catalog edge case or current offering. | Medium | Test representative prerequisites, GE categories, and unavailable courses against official data. |
| R-04 | Constraint-heavy schedules may be infeasible; the user needs a clear explanation rather than a misleading schedule. | Medium | Test overlapping commitments, impossible constraints, and excessive workloads. |
| R-05 | Automated test results stated in README may differ from the final release branch after subsequent changes. | Medium | Re-run tests, build, typecheck, and E2E suite on the exact release commit. |

**Known-defect status:** KD-01 and KD-02 are reported intermittent defects; KD-03 is a reported user-input limitation; KD-04 is a reported CI/CD validation issue affecting multiple pull requests. The team should update this section if further defects are found during final testing.

## 4. Product Backlog and Future Improvements

The original release plan listed containerized local execution, a conference-deadline hub, security, performance, and automated testing as backlog work. The current README documents implementations for these areas; they should not be misrepresented as entirely unstarted work. The following are remaining enhancement or validation candidates:

| Priority | Backlog item | Expected value |
|---|---|---|
| High | Complete production integration and repeatable smoke tests for OAuth, backend, and agent | Reliable live demonstration and deployability |
| High | Validate scheduling correctness across real course offerings, prerequisite/GE categories, and infeasible cases | More trustworthy recommendations |
| Medium | Automatically synchronize calendar previews when course selections are edited | Reduce manual refresh and stale schedules |
| Medium | Add explicit pinned-course and excluded-course preferences | Give users stronger control over generated schedules |
| Medium | Clearly explain courses that cannot currently be taken | Improve prerequisite and feasibility transparency |
| Medium | Expand regression/E2E coverage of real user journeys and failure handling | Prevent integration regressions |
| Low | Extend catalog support, accessibility, and responsive usability testing | Broader adoption and usability |

The automatic calendar update, untakeable-course suggestion, and pin/exclude ideas were discussed during final team planning; their completion status was not independently verified.

## 5. Testing and Release Readiness

The repository README reports **314 passing automated tests** across shared, server, client, and agent packages (47, 153, 95, and 19 respectively). This is a **repository-reported figure**, not a test execution performed for this document. Before release, run the commands described in `release-documents.md` and record the commit SHA, actual results, and any unresolved failures.

### Final release checklist

- [ ] Create `release/final-project` from the final stable `main` commit, and record its commit SHA.
- [ ] Confirm all required source, test, Scrum, test-plan/report, and release documents are included.
- [ ] Run install, build, typecheck, unit tests, agent tests, and relevant E2E tests.
- [ ] Verify onboarding, login, calendar, agent, course constraints, and `.ics` export in the demonstration environment.
- [ ] Record actual known bugs, workarounds, and limitations.
- [ ] Confirm deployment endpoints and environment-variable names without committing secrets.
- [ ] Demonstrate the release branch to the TA.

## 6. Supporting References

- [Project README](https://github.com/CadenGuan/smart_scheduling_app/blob/main/README.md)
- [Release Plan](https://github.com/CadenGuan/smart_scheduling_app/blob/main/release_plan.md)
- [System Architecture](https://github.com/CadenGuan/smart_scheduling_app/blob/main/SYSTEM_ARCHITECTURE.md)
- [Testing Guidance](https://github.com/CadenGuan/smart_scheduling_app/blob/main/TESTING_GOLDEN_RULES.md)
- [Repository](https://github.com/CadenGuan/smart_scheduling_app)
