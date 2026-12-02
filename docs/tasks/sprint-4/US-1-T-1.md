---
id: US-1-T-1
story: 1
sprint: 4
estimate_hours: 6
assignee: CadenGuan
---

# Fix: course dag population

## Description

Details: This task aims to eliminate the improperly handled and scraped courses in the Courses Database. Currently, the DAG contains data like

```json
"CSE 101": {
    "root_group": {
      "type": "AND",
      "courses": [
        {
          "type": "COURSE",
          "course": "Data structures and algorithm design: balanced search trees, graph algorithms, asymptotic notation, greedy algorithms, and dynamic programming."
        }
      ]
    }
  },
```

There are many problems this: not only there is in place of a supposed DAG of prerequisites instead a description, the description is also self-derived.

```json
"MATH 19A": {
    "root_group": {
      "type": "AND",
      "courses": [
        {
          "type": "COURSE",
          "course": "MATH 3"
        },
        {
          "type": "OR",
          "options": [
            {
              "type": "COURSE",
              "course": "mathematics placement (MP) score of 400"
            },
            {
              "type": "COURSE",
              "course": "higher"
            }
          ]
        },
        {
          "type": "COURSE",
          "course": "qualifying AP exam. See the UCSC Exam Equivalency Chart in the Undergraduate Academic Program section of the catalog for details."
        }
      ]
    }
  },
```

For this entry, two non-course items are handled as courses because os missing handling.

Thus, this invokes changes in the webscraping and the DAG generation.

## Specs

- The description of a course should now be scraped and placed in a dedicated column in the courses database. This is ENTIRELY SEPARATE from the DAG population.
- For non-course perquisite fulfillers, introduce a new type other with the following semantic. This type should be able to be included in the AND and OR groups,

```json
{
    "type": "OTHER",
    "description": "a score of 400 or higher on the mathematics placement examination (MPE)"
}
```

## Requirements

Course DB should contain a column for the description of each lecture section, which should be scraped from the UCSC class search website pisa.ucsc.edu. Each lecture section should consequently have the same description.

Every course should have a correct perquisite DAG under its root group, with proper labeling of non-course fulfillers.

Refer to the mock project’s ```data_processing``` files ```scrape_course``` and ``parse_dag`` for logic. The outputted DAG is correct from those files’ logic. **BUT** acknowledge functionalities in those files are **only a fraction** of what we want to achieve (see US-3-T1 for extra reference material).

## Acceptance criteria

The non-course fulfillers should be able to be easily filtered out for sending course-only data to the solve-scheduler.

The courses items should be all identified through regex matching.
