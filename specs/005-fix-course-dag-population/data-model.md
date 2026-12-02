# Data Model: Fix Course DAG Population & PISA Description Separation

**Feature**: `005-fix-course-dag-population` (`docs/tasks/sprint-4/US-1-T-1.md`)  
**Date**: 2026-12-01

---

## 1. Updated SQLite Schema (`agent_service/data/academic_catalog.db`)

### Table: `courses`

| Column | Type | Constraints | Description | Example |
| :--- | :--- | :--- | :--- | :--- |
| `id` | `INTEGER` | `PRIMARY KEY AUTOINCREMENT` | Unique row identifier | `1` |
| `course_code` | `TEXT` | `NOT NULL` | Normalized course code | `"CSE 101"` |
| `section` | `TEXT` | `NOT NULL` | Section number | `"01"` or `"01A"` |
| `title` | `TEXT` | `NOT NULL` | Official course title | `"Introduction to Data Structures and Algorithms"` |
| `description` | `TEXT` | `NULLABLE` **(NEW)** | Catalog course description from PISA detail page (`None` for `DISCUSSION`) | `"Introduction to abstract data types and algorithms..."` |
| `credits` | `INTEGER` | `NULLABLE` | Unit count (`None` for `DISCUSSION`) | `5` |
| `ge` | `TEXT` | `NULLABLE` | General Education code (`None` for `DISCUSSION`) | `"MF"` |
| `class_number` | `TEXT` | `NULLABLE` | 5-digit PISA class number | `"30918"` |
| `days` | `TEXT` | `NULLABLE` | Comma-separated weekday tokens | `"M,W,F"` |
| `start_time` | `TEXT` | `NULLABLE` | 24h `HH:MM` start time | `"12:00"` |
| `end_time` | `TEXT` | `NULLABLE` | 24h `HH:MM` end time | `"13:05"` |
| `room` | `TEXT` | `NULLABLE` | Campus location | `"Kresge Acad 3105"` |
| `instructor` | `TEXT` | `NULLABLE` | Instructor name | `"Harrison, David C."` |
| `meeting_dates` | `TEXT` | `NULLABLE` | Session date range | `"01/04/27 - 03/19/27"` |
| `raw_prereqs` | `TEXT` | `NULLABLE` | Raw PISA enrollment requirement text (`None` for `DISCUSSION`) | `"CSE 13S; or CSE 12 and CSE 13S..."` |
| `section_type` | `TEXT` | `NOT NULL DEFAULT 'LECTURE'` | `"LECTURE"` or `"DISCUSSION"` | `"LECTURE"` |
| `status` | `TEXT` | `NULLABLE` | `"Open"`, `"Closed"`, `"Wait List"` | `"Open"` |
| `created_at` | `DATETIME` | `DEFAULT CURRENT_TIMESTAMP` | Row timestamp | `"2026-12-01 12:00:00"` |

### Constraints & Migration
- `init_db(db_path)` checks `PRAGMA table_info(courses)` and executes `ALTER TABLE courses ADD COLUMN description TEXT` if `description` is missing on an existing DB.
- All string values (`description` included) pass through `sanitize_value()` (`.strip()`).
- Every `LECTURE` section of the same course receives the course's `description`; `DISCUSSION` rows keep `description = None` and `raw_prereqs = None`.

---

## 2. Updated Prerequisite Logic Tree (`agent_service/data/course_dag.json`)

### Pydantic Models (`agent_service/agent/prereq_models.py`)

```text
Prerequisite
└── root_group: AndGroup | OrGroup | CourseOption | OtherOption

CourseOption
├── type: Literal["COURSE"] = "COURSE"
└── course: str              # Must match ^[A-Z]{2,5}\s+\d+[A-Z]*$

OtherOption (NEW)
├── type: Literal["OTHER"] = "OTHER"
└── description: str         # Non-course prerequisite fulfiller prose

OrGroup
├── type: Literal["OR"] = "OR"
└── options: List[CourseOption | OtherOption | AndGroup | OrGroup]

AndGroup
├── type: Literal["AND"] = "AND"
└── courses: List[str | CourseOption | OtherOption | OrGroup | AndGroup]
```

### Example Entries

**`MATH 19A`**:
```json
{
  "root_group": {
    "type": "OR",
    "options": [
      { "type": "COURSE", "course": "MATH 3" },
      { "type": "OTHER", "description": "mathematics placement (MP) score of 400 or higher" },
      { "type": "OTHER", "description": "qualifying AP exam" }
    ]
  }
}
```

**`CSE 30`**:
```json
{
  "root_group": {
    "type": "AND",
    "courses": [
      {
        "type": "OR",
        "options": [
          { "type": "COURSE", "course": "CSE 20" },
          { "type": "COURSE", "course": "BME 160" }
        ]
      },
      {
        "type": "OR",
        "options": [
          { "type": "COURSE", "course": "MATH 3" },
          { "type": "COURSE", "course": "MATH 11A" },
          { "type": "COURSE", "course": "MATH 19A" },
          { "type": "COURSE", "course": "MATH 20A" },
          { "type": "COURSE", "course": "AM 3" },
          { "type": "COURSE", "course": "AM 11A" },
          { "type": "COURSE", "course": "ECON 11A" },
          { "type": "OTHER", "description": "a score of 400 or higher on the mathematics placement examination (MPE)" }
        ]
      }
    ]
  }
}
```
