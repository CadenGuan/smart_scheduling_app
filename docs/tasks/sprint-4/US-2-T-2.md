# Fix: Modification of Schedules

## Description

This task aims to eliminate the unpredictable "chatbot" behavior the agent currently exhibits when users request to add, replace, or remove courses from an active schedule. Currently, when a user says "Replace CSE 30 with another course," the agent manually guesses a replacement (e.g., CSE 100), forgets concurrent enrollment requirements (e.g., CSE 100L), and ignores the credit limit. All schedule modifications must be handled deterministically by the CP-SAT solver through a re-generation pipeline.

To achieve this, the system must treat user requests as modifications to a Desired State (locked courses and excluded courses) rather than localized, manual edits. If a user requests to add or replace a course, the solver must be invoked with the new constraints and tasked with rebuilding the entire schedule to ensure all hard constraints (time conflicts, credit limits, concurrent enrollment) are respected.

To prevent the solver from immediately re-adding a course the user just removed, exclusions are handled via session-level memory. A replacement action creates a temporary exclusion that applies to the immediate regeneration and subsequent tweaks, but resets when the user explicitly asks to start a brand new schedule from scratch.

## Specs

### 1. State Management (Locked & Excluded Courses)

- The agent must maintain a locked_courses list and an excluded_courses list per user session.
- These lists represent the hard constraints for the solver.
- Exclusion Lifespan: The excluded_courses list is persistent for the current conversational context (session-level). It resets to [] (empty) when the user explicitly prompts for a completely fresh start (e.g., "Generate a new schedule from scratch").
- If the user explicitly says "I never want to take [Course A]," the course is added to a permanent exclusion list stored in user_settings.

### 2. The Re-generation Pipeline (generate_schedule tool)

- The agent must not manually search for replacements or edit the database directly.
- When the user prompts a schedule modification (e.g., "Replace CSE 30"), the agent must invoke a generate_schedule tool, passing the current excluded_courses and locked_courses lists.
- The generate_schedule tool must first clear the user's active user_schedule database entries to prevent duplicates or orphaned sections.
- The CP-SAT solver must be re-run with the updated constraints.
- If the solver returns OPTIMAL, the Python script must send POST requests to the Node backend to populate the new user_schedule entries.
- If the solver returns INFEASIBLE, the tool must return a failure message to the agent, specifying if the failure was due to time conflicts or credit limits.

### 3. Handling User Intent

- "Replace CSE 30 with CSE 100": Add CSE 30 to excluded_courses, add CSE 100 to locked_courses, and run the solver.
- "Replace CSE 30 with another course" (no specific course): Add CSE 30 to excluded_courses, leave locked_courses as is, and run the solver. The solver will naturally pick the next highest-scoring valid course.
- "Generate a new schedule": Clear the session-level excluded_courses, retain locked_courses, and run the solver.

## Requirements

- The CP-SAT solver must enforce all hard constraints (time conflicts, credit limits, concurrent enrollment prerequisites, and locked/excluded courses) during every generation.
- If a user explicitly requests a specific course (e.g., "Replace CSE 30 with CSE 100"), that course must be added to the locked_courses list. If the solver cannot find a valid schedule with that course, it must return INFEASIBLE, and the agent must notify the user rather than silently dropping the course.
- The output of the solver must be persisted to the user_schedule database so the frontend (FullCalendar) can accurately reflect the newly generated schedule.
- Concurrent enrollment rules (e.g., CSE 100 requires CSE 100L) must be enforced by the DAG constraints within the solver, not by the LLM.

## Acceptance criteria

- **Scenario 1: "I want to take CSE 30."**
  - Expected: Agent adds CSE 30 to locked_courses and runs generate_schedule. The solver returns a 15-credit schedule including CSE 30. Node database is updated.

- **Scenario 2: "Replace CSE 30 with CSE 100."**
  - Expected: Agent adds CSE 30 to excluded_courses and CSE 100 to locked_courses. Solver runs. If CSE 100 requires CSE 100L (concurrent), both are included in the new schedule. Node database is updated.

- **Scenario 3: "Replace CSE 30 with another course" (no specific course).**
  - Expected: Agent adds CSE 30 to excluded_courses. Solver runs and picks the highest-scoring available alternative. Agent reports the new schedule.

- **Scenario 4: "Replace CSE 30 with CSE 100" followed immediately by "Generate a new schedule."**
  - Expected: Because "Generate a new schedule" implies a fresh start, the excluded_courses list resets to []. The solver may legally re-add CSE 30 if it is the highest-scoring option. The agent must inform the user: "I've generated a fresh schedule. Note that CSE 30 is back in the plan since you asked for a completely new schedule."

- **Scenario 5: "I want to take CSE 101 and [Course that conflicts with CSE 101]."**
  - Expected: Solver returns INFEASIBLE. Agent notifies the user of the exact time conflict (e.g., "CSE 101 conflicts with MATH 19B at 12:00 PM"). The active schedule remains unchanged.

- **Scenario 6: "Change my target credits to 17."**
  - Expected: Agent updates the credit limit preference. Solver re-runs. If the existing locked courses can be padded to reach 17 credits without conflicts, it does so. Otherwise, it returns INFEASIBLE and asks the user to adjust.

- **Scenario 7: "I want to take CSE 100" (which requires CSE 100L).**
  - Expected: Agent adds CSE 100 to locked_courses. Solver runs, reads the DAG, automatically includes CSE 100L, and returns a schedule with both. The Node database is updated with both courses.
