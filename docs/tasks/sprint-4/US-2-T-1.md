
---
id: US-2-T-1
story: 3
sprint: 4
estimate_hours: 16
assignee: CadenGuan
---
# Solve scheduler

## Description

This is the algorithm ran when the user prompts “generate me a schedule”. This document goes over

- Specified scraping as source of ChromaDB and Python Dictionary that classifies courses. Scoring function & DAG depth tiebreaking
- GE Query
- Constraints satisfaction with Google ORTools.

### Specified Scraping

This targets the degree catalogue and its pages.

### Scoring

For each degree, find parent div to the sc-RequiredCourses class and group the text by the h4 headers. This gives us

- Lower division courses
- Upper division courses (core)
- Electives
- Disciplinary Communication (DC) Requirement
- Comprehensive Requirement

As groups. For all the courses in these groups, the scores are as follow

| Group | Lower Division | Upper Division | Electives | DC Requirement | Comprehensive Requirement |
|---|---:|---:|---:|---:|---:|
| Score | 1000 | 800 | 400 | 500 | 600 |

All other courses have scores of 10.

Every degree page’s text should be parsed, chunked and stored in ChromaDB. We are working with pure text here, no html.

### DAG tiebreaking

This is COMPLEMENTARY to the scoring system. This recursive algorithm determines its maximum depth in the courses DAG, and it used as a tiebreaker between courses of the same group. Essentially, after filtering out all the “terminal courses” – courses that are not prerequisites of any other course. We recursively traverse down from each of them and determinet the maximum depth of each course in the DAG (refer to the mock project, particularly calculate_dag_depth in solve_schedule.py).

As a result, say we have two lower division courses, CSE 40 and CSE 30, both having a score of 1000, but CSE 30 has a max depth in DAG of 3 whereas CSE 40 only 2. CSE 30 is then preferred over CSE 40.

### GE Query

In the edit preferences button, create a new slide bar for desired number of GEs to take this quarter. The default value is 1, but becomes 0 once all GEs have been satisfied.

The user should be prompted if they have preferences for GEs after they prompted to generate a schedule. This will occur during a LangGraph Interrupt. If they preference is an orientation and not a specific query through the Chroma DB to matchings.

### Constraint Satisfaction

We are going to use Google ORTools to solve our constraint satisfication problem, the constraints include

- Time (no conflicts)
- Credits (under user preference)
- *User Specified Courses (See requirements & GE Query)
- (Soft) Time gap between classes

The solver tries to maximize the score (see previous section) under such constraints. For the soft constraint, try to minimize the deviation from the target, which would be the preferred time gap – actual time gap.

## Specs

### 1. Degree Requirements Scraping and Course Classification

- Scrape the degree catalogue and its associated degree pages.
- Extract the text content from each degree page. HTML should be converted into plain text before further processing.
- Chunk the extracted text and store the resulting chunks in ChromaDB for retrieval.
- For course classification, locate the parent div of the sc-RequiredCourses class and group courses according to their respective h4 headers.
- The following course groups must be identified:
  - Lower Division Courses
  - Upper Division Courses (Core)
  - Electives
  - Disciplinary Communication (DC) Requirement
  - Comprehensive Requirement
- Store the course classifications in a Python dictionary for use by the scheduling algorithm.

### 2. Course Scoring

- Assign scores to courses according to their degree requirement groups:
  - Lower Division: 1000
  - Upper Division (Core): 800
  - Electives: 400
  - DC Requirement: 500
  - Comprehensive Requirement: 600
- Courses that do not belong to any of the specified groups should receive a default score of 10.
- The scheduling algorithm must use these scores to prioritize courses when generating a schedule.

### 3. DAG Depth Calculation and Tiebreaking

- Implement a recursive algorithm to calculate the maximum depth of each course in the prerequisite DAG.
- Begin traversal from terminal courses, which are courses that are not prerequisites of other courses.
- Calculate the maximum depth of each course by recursively traversing its prerequisite dependencies.
- Use DAG depth as a tiebreaker when two courses have the same score.
- When scores are equal, prioritize the course with the greater maximum DAG depth.
- The scoring system remains the primary ranking mechanism; DAG depth is only used as a secondary ranking mechanism.

### 4. GE Preferences

- Add a slider to the Edit Preferences interface to let users specify their desired number of GE courses for the quarter.
- The slider's default value should be 1.
- Once all GE requirements have been satisfied, the default value should automatically become 0.
- When the user requests schedule generation, the agent should ask whether they have any GE preferences through a LangGraph Interrupt.
- The user's response should be treated as a general preference or orientation rather than a request for a specific GE course.
- Use course description retrieval to identify GE courses matching the user's stated preference.
- Pass the desired number of GE courses and any retrieved GE preferences to the scheduling algorithm.

### 5. Constraint Satisfaction Using Google OR-Tools

- Implement the scheduling optimization algorithm using Google OR-Tools.
- The solver must account for the following constraints:
  - Time conflicts (hard constraint): Selected courses must not have conflicting class times.
  - Credit limit (hard constraint): The total credits selected must remain within the user's credit preference.
  - Time gaps (soft constraint): The solver should attempt to minimize the deviation between the actual time gaps between classes and the user's preferred time gap.
- The solver should maximize the total course score while satisfying the hard constraints.
- Soft constraints should be incorporated into the objective function through penalty terms.
- The solver should return the generated schedule and its selected courses.

### 6. Schedule Persistence

- As the solver selects courses for the final schedule, it should send POST requests to the backend to populate the local schedule database.
- The backend should receive the selected course and section information needed to create the corresponding schedule entries.
- The generated schedule must be persisted in the local database so that the frontend can retrieve and display it.

### 7. Reference Implementation

- Use the solve_schedule.py file in the mock project as a reference for the simplified scheduling implementation.
- The mock implementation serves as a starting point and does not replace the complete functionality specified above.
- Requirement
- As the solver chooses courses for its final schedule it should send a POST request to the backend to populate the local database.

## Requirements

- The solver should send POST requests to the backend to create the courses in the local database after the viable schedule has been determined.
- Each course that is scheduled must be scheduled with its corresponding section.
- If any of the hard constraints cannot be satisfied, the user must be notified.
- If the user specifies any course, its selection variable becomes 1 for the scheduler. If there is no feasible section for a course (e.g. the course is not offered), it is considered as a hard constraint failure, so the constraint must NOT be silently dropped.
- The generated schedule must have events that align to what can be done to it (i.e. sync to google calendar)

## Acceptance criteria

Queries’ like the following must be sent through jest and/or supertest. Their behavior must be verified.

- “I want to take CSE 101” – If CSE 101 offered, it must be selected, otherwise hard constraint failure.
- “I want to take CSE 101 and [course that conflicts with CSE 101” – hard constraint failure
- “[During interrupt] I want to take a GE about Harry Potter” – Description query
- “[Microbiology B.S.] Can I take STAT 5 instead of STAT 7/STAT 7L?” – ChromaDB query
- “Generate a schedule” – Constraint satisfaction with no hard constraint on courses
- “[during interrupt] I want to take PHIL 10” – verify if course if offered, if so, becomes hard constraint, check if course satisfy remaining GE and modify constraint accordingly.
