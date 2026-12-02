import os
import re
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

DEFAULT_DB_PATH = os.path.join(Path(__file__).resolve().parents[1], "data", "academic_catalog.db")

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS courses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    course_code TEXT NOT NULL,
    section TEXT NOT NULL,
    title TEXT NOT NULL,
    description TEXT,
    credits INTEGER,
    ge TEXT,
    class_number TEXT,
    days TEXT,
    start_time TEXT,
    end_time TEXT,
    room TEXT,
    instructor TEXT,
    meeting_dates TEXT,
    raw_prereqs TEXT,
    section_type TEXT NOT NULL DEFAULT 'LECTURE',
    status TEXT,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_courses_code ON courses(course_code);
CREATE INDEX IF NOT EXISTS idx_courses_section ON courses(course_code, section);
"""


def sanitize_value(val: Any) -> Any:
    """Strips leading and trailing whitespace from string values."""
    if isinstance(val, str):
        return val.strip()
    return val


def get_db_connection(db_path: Optional[str] = None) -> sqlite3.Connection:
    path = db_path or DEFAULT_DB_PATH
    os.makedirs(os.path.dirname(path), exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path: Optional[str] = None) -> None:
    """Initializes the SQLite schema for the academic catalog database."""
    conn = get_db_connection(db_path)
    try:
        with conn:
            conn.executescript(SCHEMA_SQL)
            cols = {row[1] for row in conn.execute("PRAGMA table_info(courses)").fetchall()}
            if "description" not in cols:
                conn.execute("ALTER TABLE courses ADD COLUMN description TEXT")
    finally:
        conn.close()


def clear_courses(db_path: Optional[str] = None) -> None:
    """Removes all rows from the courses table in a single transaction."""
    conn = get_db_connection(db_path)
    try:
        with conn:
            conn.execute("DELETE FROM courses")
    finally:
        conn.close()


def insert_course(course: Dict[str, Any], db_path: Optional[str] = None) -> int:
    """
    Inserts a single course or discussion record into the database,
    stripping whitespace from all string columns.
    """
    conn = get_db_connection(db_path)
    try:
        with conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO courses (
                    course_code, section, title, description, credits, ge, class_number,
                    days, start_time, end_time, room, instructor,
                    meeting_dates, raw_prereqs, section_type, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    sanitize_value(course.get("course_code")),
                    sanitize_value(course.get("section", "01")),
                    sanitize_value(course.get("title", "")),
                    sanitize_value(course.get("description")),
                    course.get("credits"),
                    sanitize_value(course.get("ge")),
                    sanitize_value(course.get("class_number")),
                    sanitize_value(course.get("days")),
                    sanitize_value(course.get("start_time")),
                    sanitize_value(course.get("end_time")),
                    sanitize_value(course.get("room")),
                    sanitize_value(course.get("instructor")),
                    sanitize_value(course.get("meeting_dates")),
                    sanitize_value(course.get("raw_prereqs")),
                    sanitize_value(course.get("section_type", "LECTURE")),
                    sanitize_value(course.get("status")),
                ),
            )
            return cursor.lastrowid or 0
    finally:
        conn.close()


def bulk_insert_courses(courses: List[Dict[str, Any]], db_path: Optional[str] = None) -> int:
    """Inserts a list of course records in a single transaction."""
    conn = get_db_connection(db_path)
    inserted = 0
    try:
        with conn:
            cursor = conn.cursor()
            for c in courses:
                cursor.execute(
                    """
                    INSERT INTO courses (
                        course_code, section, title, description, credits, ge, class_number,
                        days, start_time, end_time, room, instructor,
                        meeting_dates, raw_prereqs, section_type, status
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        sanitize_value(c.get("course_code")),
                        sanitize_value(c.get("section", "01")),
                        sanitize_value(c.get("title", "")),
                        sanitize_value(c.get("description")),
                        c.get("credits"),
                        sanitize_value(c.get("ge")),
                        sanitize_value(c.get("class_number")),
                        sanitize_value(c.get("days")),
                        sanitize_value(c.get("start_time")),
                        sanitize_value(c.get("end_time")),
                        sanitize_value(c.get("room")),
                        sanitize_value(c.get("instructor")),
                        sanitize_value(c.get("meeting_dates")),
                        sanitize_value(c.get("raw_prereqs")),
                        sanitize_value(c.get("section_type", "LECTURE")),
                        sanitize_value(c.get("status")),
                    ),
                )
                inserted += 1
    finally:
        conn.close()
    return inserted


def get_course_details(
    course_code: str, section: Optional[str] = None, db_path: Optional[str] = None
) -> List[Dict[str, Any]]:
    """Retrieves all attributes for a given course code (and optional section)."""
    code = sanitize_value(course_code).upper() if course_code else ""
    conn = get_db_connection(db_path)
    try:
        cursor = conn.cursor()
        if section:
            sec = sanitize_value(section)
            cursor.execute(
                "SELECT * FROM courses WHERE UPPER(course_code) = ? AND section = ?",
                (code, sec),
            )
        else:
            cursor.execute(
                "SELECT * FROM courses WHERE UPPER(course_code) = ?",
                (code,),
            )
        rows = cursor.fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_course_sections(course_code: str, db_path: Optional[str] = None) -> List[Dict[str, Any]]:
    """Retrieves all active sections (lectures and discussions) for a course code."""
    code = sanitize_value(course_code).upper() if course_code else ""
    conn = get_db_connection(db_path)
    try:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT * FROM courses WHERE UPPER(course_code) = ? ORDER BY section_type DESC, section ASC",
            (code,),
        )
        rows = cursor.fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_course_time(
    course_code: str, section: str = "01", db_path: Optional[str] = None
) -> Optional[Dict[str, Any]]:
    """Retrieves meeting time and room for a specific section."""
    code = sanitize_value(course_code).upper() if course_code else ""
    sec = sanitize_value(section) if section else "01"
    conn = get_db_connection(db_path)
    try:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT course_code, section, days, start_time, end_time, room, section_type FROM courses WHERE UPPER(course_code) = ? AND section = ?",
            (code, sec),
        )
        row = cursor.fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def execute_safe_query(
    sql: str, params: tuple = (), db_path: Optional[str] = None
) -> List[Dict[str, Any]]:
    """
    Safely executes an arbitrary SELECT query with parameter binding,
    catching and returning structured errors on invalid SQL.
    """
    conn = get_db_connection(db_path)
    try:
        cursor = conn.cursor()
        cursor.execute(sql, params)
        rows = cursor.fetchall()
        return [dict(r) for r in rows]
    except sqlite3.Error as e:
        raise ValueError(f"Invalid database operation: {e}")
    finally:
        conn.close()


_DAY_FULL_MAP: Dict[str, str] = {
    "M": "Monday",
    "TU": "Tuesday",
    "W": "Wednesday",
    "TH": "Thursday",
    "F": "Friday",
    "SA": "Saturday",
    "SU": "Sunday",
}


def db_row_to_calendar_event(row: Dict[str, Any], term: str = "Winter 2027") -> Dict[str, Any]:
    """Converts a catalog SQLite LECTURE row into the shared CalendarEvent shape."""
    code_val = str(row.get("course_code") or "").strip().upper()
    sec_val = str(row.get("section") or "01").strip()
    days_raw = str(row.get("days") or "")
    days_tokens = [d.strip() for d in days_raw.split(",") if d.strip()]
    full_days = [_DAY_FULL_MAP.get(d.upper(), d) for d in days_tokens]
    num_match = re.search(r"\d+", code_val)
    num = int(num_match.group(0)) if num_match else 100
    lvl = "LOWER" if num < 100 else ("UPPER" if num < 200 else "CAPSTONE")
    dept_val = code_val.split()[0] if code_val else "OTHER"
    ge_val = row.get("ge")
    is_ge = bool(
        ge_val and str(ge_val).strip() and str(ge_val).strip().upper() not in ("NONE", "N/A")
    )
    title_val = str(row.get("title") or code_val).strip()
    disp_title = title_val if title_val.startswith(code_val) else f"{code_val}: {title_val}"
    return {
        "id": f"{code_val.lower().replace(' ', '-')}-{sec_val.lower()}",
        "code": code_val,
        "title": disp_title,
        "department": dept_val,
        "level": lvl,
        "type": "GE" if is_ge else "MAJOR",
        "instructor": row.get("instructor") or "Staff",
        "location": row.get("room") or "TBA",
        "days": full_days,
        "startTime": row.get("start_time") or "10:00",
        "endTime": row.get("end_time") or "11:05",
        "color": "#F9CA24" if is_ge else "#00B4DB",
        "credits": row.get("credits") if row.get("credits") is not None else 5,
        "term": term or "Winter 2027",
        "ge": ge_val,
        "description": row.get("description") or f"{code_val} course offering.",
        "startDate": "2027-01-04",
        "endDate": "2027-03-19",
    }


def _ge_matches(raw_ge: Any, target_ge: str) -> bool:
    if not raw_ge:
        return False
    token = re.split(r"[\s(]+", str(raw_ge).strip().upper())[0]
    return token == target_ge or token.startswith(f"{target_ge}-")


def get_offered_course_codes(db_path: Optional[str] = None) -> set[str]:
    """Returns normalized uppercase single-spaced LECTURE course codes present in academic_catalog.db."""
    target_db = db_path or DEFAULT_DB_PATH
    if not os.path.exists(target_db):
        return set()
    conn = get_db_connection(target_db)
    try:
        table_exists = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='courses'"
        ).fetchone()
        if not table_exists:
            return set()
        rows = conn.execute(
            "SELECT DISTINCT UPPER(TRIM(course_code)) FROM courses WHERE section_type = 'LECTURE'"
        ).fetchall()
        return {re.sub(r"\s+", " ", str(r[0]).strip().upper()) for r in rows if r and r[0]}
    except sqlite3.Error:
        return set()
    finally:
        conn.close()


def search_courses_in_catalog(
    query: str = "",
    department: str = "",
    ge_type: str = "",
    term: str = "Winter 2027",
    limit: int = 25,
    db_path: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    Searches active LECTURE sections directly from academic_catalog.db so recommendations
    always match real schedulable courses in the database.
    """
    target_db = db_path or DEFAULT_DB_PATH
    if not os.path.exists(target_db):
        return []

    q = (query or "").strip().lower()
    dept = (department or "").strip().upper()
    ge = (ge_type or "").strip().upper()

    conn = get_db_connection(target_db)
    try:
        table_exists = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='courses'"
        ).fetchone()
        if not table_exists:
            return []

        sql = (
            "SELECT course_code, section, title, description, credits, ge, days, "
            "start_time, end_time, room, instructor "
            "FROM courses "
            "WHERE section_type = 'LECTURE' "
            "AND days IS NOT NULL AND TRIM(days) != '' "
            "AND start_time IS NOT NULL AND TRIM(start_time) != '' "
            "AND end_time IS NOT NULL AND TRIM(end_time) != ''"
        )
        params: List[Any] = []
        if dept:
            sql += " AND UPPER(course_code) LIKE ?"
            params.append(f"{dept} %")
        sql += " ORDER BY course_code ASC, section ASC"
        rows = [dict(r) for r in conn.execute(sql, params).fetchall()]
    except sqlite3.Error:
        return []
    finally:
        conn.close()

    q_is_code = bool(q and re.match(r"^[a-zA-Z]{2,5}\s*\d{1,3}[a-zA-Z]*$", q))
    q_code_norm = re.sub(r"\s+", "", q).lower() if q_is_code else ""
    q_tokens = q.split() if (q and not q_is_code) else []

    seen: set[Tuple[str, str]] = set()
    results: List[Dict[str, Any]] = []
    for row in rows:
        code = str(row.get("course_code") or "").strip().upper()
        sec = str(row.get("section") or "01").strip()
        if not code or (code, sec) in seen:
            continue
        if ge and not _ge_matches(row.get("ge"), ge):
            continue
        if q_is_code:
            if re.sub(r"\s+", "", code).lower() != q_code_norm:
                continue
        elif q_tokens:
            matchable = " ".join(
                str(row.get(k) or "")
                for k in ("course_code", "title", "instructor", "room", "ge", "description")
            ).lower()
            if not all(
                (
                    re.search(r"\b" + re.escape(tok) + r"\b", matchable)
                    if re.match(r"^\w+$", tok)
                    else tok in matchable
                )
                for tok in q_tokens
            ):
                continue

        seen.add((code, sec))
        results.append(db_row_to_calendar_event(row, term=term or "Winter 2027"))
        if len(results) >= limit:
            break

    return results
