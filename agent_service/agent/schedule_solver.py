import json
import os
import re
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from ortools.sat.python import cp_model

from .catalog_dao import DEFAULT_DB_PATH
from .dag_solver import (
    build_ucsc_cs_dag,
    calculate_dag_depth,
    expand_completed_courses,
    format_node_requirements,
    get_unmet_requirement_clauses,
    is_eligible,
    load_course_dag,
    strip_non_course_prereqs,
)
from .degree_scraper import load_degree_course_scores

_COURSE_CODE_RE = re.compile(r"^[A-Z]{2,5}\s+\d+[A-Z]*$")
_LAB_CODE_RE = re.compile(r"^([A-Z]{2,5}\s+\d+)L$")
_CONCURRENT_REQ_RE = re.compile(
    r"(?:must\s+be\s+taken\s+concurrently\s+with|(?<!previous\s)(?<!or\s)\bconcurrent\s+enrollment\s+in)\s+([A-Z]{2,5}\s*\d+[A-Z]*)",
    re.IGNORECASE,
)
_PREV_OR_CONCURRENT_RE = re.compile(
    r"previous\s+or\s+concurrent\s+enrollment\s+in\s+([A-Z]{2,5}\s*\d+[A-Z]*)",
    re.IGNORECASE,
)


def _norm_code(raw: str) -> str:
    m = re.match(r"^\s*([A-Za-z]{2,5})\s*(\d+[A-Za-z]*)\s*$", str(raw or ""))
    return f"{m.group(1).upper()} {m.group(2).upper()}" if m else str(raw or "").strip().upper()


def _extract_concurrent_coreqs(
    catalog: List[Dict[str, Any]],
) -> Tuple[Dict[str, set[str]], Dict[str, set[str]]]:
    """
    Parses concurrent co-requisite relationships from catalog raw_prereqs:
      - required_concurrent[parent] -> set of concurrent co-reqs forced when parent is taken
      - allow_concurrent[course] -> set of parents that may be taken concurrently instead of prior
    """
    required_concurrent: Dict[str, set[str]] = {}
    allow_concurrent: Dict[str, set[str]] = {}
    for row in catalog:
        code = str(row.get("course_code") or row.get("code") or "").strip().upper()
        if not code:
            continue
        raw_pr = str(row.get("raw_prereqs") or "")
        for m in _CONCURRENT_REQ_RE.finditer(raw_pr):
            target = _norm_code(m.group(1))
            if target and target != code:
                required_concurrent.setdefault(code, set()).add(target)
                allow_concurrent.setdefault(target, set()).add(code)
        for m in _PREV_OR_CONCURRENT_RE.finditer(raw_pr):
            parent = _norm_code(m.group(1))
            if parent and parent != code:
                allow_concurrent.setdefault(code, set()).add(parent)
    return required_concurrent, allow_concurrent


_DAY_MAP: Dict[str, str] = {
    "m": "Monday",
    "mon": "Monday",
    "monday": "Monday",
    "tu": "Tuesday",
    "tue": "Tuesday",
    "tuesday": "Tuesday",
    "w": "Wednesday",
    "wed": "Wednesday",
    "wednesday": "Wednesday",
    "th": "Thursday",
    "thu": "Thursday",
    "thursday": "Thursday",
    "f": "Friday",
    "fri": "Friday",
    "friday": "Friday",
}

_TIME_RE = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")


def _parse_days(raw_days: Any) -> List[str]:
    if not raw_days:
        return []
    if isinstance(raw_days, list):
        tokens = [str(d).strip() for d in raw_days]
    else:
        tokens = [t.strip() for t in str(raw_days).split(",") if t.strip()]
    out: List[str] = []
    for tok in tokens:
        mapped = _DAY_MAP.get(tok.lower())
        if mapped and mapped not in out:
            out.append(mapped)
    return out


def _parse_minutes(hhmm: Any) -> Optional[int]:
    if not hhmm or not isinstance(hhmm, str):
        return None
    m = _TIME_RE.match(hhmm.strip())
    if not m:
        return None
    return int(m.group(1)) * 60 + int(m.group(2))


def _dedup_and_normalize_catalog(catalog: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    seen: set[Tuple[str, str, str]] = set()
    cleaned: List[Dict[str, Any]] = []
    for row in catalog:
        code = str(row.get("course_code") or row.get("code") or "").strip().upper()
        section = str(row.get("section") or "01").strip()
        sec_type = str(row.get("section_type") or "LECTURE").strip().upper()
        if not code:
            continue
        key = (code, section, sec_type)
        if key in seen:
            continue

        days = _parse_days(row.get("days"))
        start_raw = row.get("start_time") or row.get("startTime")
        end_raw = row.get("end_time") or row.get("endTime")
        start_min = _parse_minutes(start_raw)
        end_min = _parse_minutes(end_raw)
        if not days or start_min is None or end_min is None or end_min <= start_min:
            continue

        seen.add(key)
        raw_credits = row.get("credits")
        if sec_type == "DISCUSSION":
            credits = 0
        else:
            credits = int(raw_credits) if raw_credits is not None else 5

        cleaned.append(
            {
                "course_code": code,
                "section": section,
                "section_type": sec_type,
                "title": str(row.get("title") or code).strip(),
                "credits": credits,
                "ge": row.get("ge"),
                "days": days,
                "start_time": f"{start_min // 60:02d}:{start_min % 60:02d}",
                "end_time": f"{end_min // 60:02d}:{end_min % 60:02d}",
                "start_min": start_min,
                "end_min": end_min,
                "room": str(row.get("room") or row.get("location") or "TBA").strip(),
                "instructor": str(row.get("instructor") or "Staff").strip(),
            }
        )
    return cleaned


def _to_calendar_event(sec: Dict[str, Any], term: str) -> Dict[str, Any]:
    code = sec["course_code"]
    slug = code.lower().replace(" ", "-")
    sec_slug = sec["section"].lower()
    dept = code.split()[0] if " " in code else code
    ge = sec.get("ge")
    ev_type = "GE" if ge else "MAJOR"
    num_match = re.search(r"\d+", code)
    level = "LOWER" if (num_match and int(num_match.group(0)) < 100) else "UPPER"
    if sec["section_type"] == "DISCUSSION":
        title = f"{code} Discussion"
    else:
        title = f"{code}: {sec['title']}" if not sec["title"].startswith(code) else sec["title"]
    return {
        "id": f"{slug}-{sec_slug}",
        "code": code,
        "title": title,
        "department": dept,
        "level": level,
        "type": ev_type,
        "instructor": sec["instructor"],
        "location": sec["room"],
        "days": sec["days"],
        "startTime": sec["start_time"],
        "endTime": sec["end_time"],
        "color": "#00B4DB" if ev_type == "MAJOR" else "#F9CA24",
        "credits": sec["credits"],
        "term": term,
        "ge": ge,
        "section": sec["section"],
        "sectionType": sec["section_type"],
    }


def _extract_prereq_codes(node: Any) -> set[str]:
    clean_node = strip_non_course_prereqs(node)
    codes: set[str] = set()
    if isinstance(clean_node, str) and _COURSE_CODE_RE.match(clean_node.strip().upper()):
        codes.add(clean_node.strip().upper())
    elif isinstance(clean_node, dict):
        if "course" in clean_node:
            c = str(clean_node["course"]).strip().upper()
            if _COURSE_CODE_RE.match(c):
                codes.add(c)
        for key in ("courses", "options", "root_group"):
            val = clean_node.get(key)
            if isinstance(val, list):
                for item in val:
                    codes.update(_extract_prereq_codes(item))
            elif val is not None:
                codes.update(_extract_prereq_codes(val))
    return codes


def _compute_core_unlock_weights(dag: Dict[str, Any]) -> Dict[str, int]:
    """Counts how many downstream courses each course unlocks (DAG + UCSC CS core graph)."""
    import networkx as nx

    g = build_ucsc_cs_dag()
    for target, tree in dag.items():
        t_code = target.strip().upper()
        for prereq in _extract_prereq_codes(tree):
            g.add_edge(prereq, t_code)

    weights: Dict[str, int] = {}
    for node in g.nodes:
        try:
            weights[node] = len(nx.descendants(g, node))
        except Exception:
            weights[node] = 0
    return weights


def _explain_course_ineligibility(
    code: str,
    dag: Dict[str, Any],
    raw_completed_set: set[str],
    cs_graph: Any,
    use_cs_fallback: bool,
    expanded_completed_set: Optional[set[str]] = None,
) -> Optional[str]:
    if code in raw_completed_set:
        return f"{code} is already marked as completed in your academic record."
    effective_completed = (
        expanded_completed_set
        if expanded_completed_set is not None
        else expand_completed_courses(raw_completed_set)
    )
    entry = dag.get(code)
    if entry is not None:
        sanitized = strip_non_course_prereqs(entry)
        root = sanitized.get("root_group", sanitized) if isinstance(sanitized, dict) else sanitized
        if _extract_prereq_codes(root):
            if not is_eligible(root, effective_completed):
                missing = get_unmet_requirement_clauses(root, effective_completed)
                missing_text = "; ".join(missing) if missing else format_node_requirements(root)
                return f"Missing prerequisite(s) for {code}: {missing_text}."
            return None
    if use_cs_fallback and code in cs_graph:
        missing_preds = sorted(
            p for p in cs_graph.predecessors(code) if p not in effective_completed
        )
        if missing_preds:
            return f"Missing prerequisite(s) for {code}: {', '.join(missing_preds)}."
    return None


def _is_course_eligible_for_solver(
    code: str,
    dag: Dict[str, Any],
    completed_set: set[str],
    cs_graph: Any,
    use_cs_fallback: bool,
    expanded_completed_set: Optional[set[str]] = None,
) -> bool:
    return (
        _explain_course_ineligibility(
            code, dag, completed_set, cs_graph, use_cs_fallback, expanded_completed_set
        )
        is None
    )


def _normalize_ge_category(raw_ge: Any) -> str:
    if not raw_ge:
        return ""
    text = str(raw_ge).strip().upper()
    if not text or text in ("NONE", "N/A"):
        return ""
    m = re.match(r"^([A-Z]{1,2})\b", text)
    if not m:
        return text
    code = m.group(1)
    # PE-* -> PE, PR-* -> PR (matching UCSC General Catalog categories)
    return code


def _section_violates_time_prefs(
    sec: Dict[str, Any],
    earliest_min: Optional[int],
    latest_min: Optional[int],
    free_days: set[str],
) -> bool:
    if free_days and any(d in free_days for d in sec["days"]):
        return True
    if earliest_min is not None and sec["start_min"] < earliest_min:
        return True
    if latest_min is not None and sec["end_min"] > latest_min:
        return True
    return False


def _diagnose_infeasibility_reason(
    required_courses: List[str],
    sections: List[Dict[str, Any]],
    lectures_by_course: Dict[str, List[int]],
    required_concurrent_map: Dict[str, set[str]],
    completed_set: set[str],
    combined_blocks: List[Any],
    target_credits: int,
) -> str:
    """Produces a specific, actionable reason when hard constraints prevent a feasible schedule."""
    if required_courses:
        forced_codes: List[str] = []
        for rc in required_courses:
            if rc not in forced_codes:
                forced_codes.append(rc)
            for cr in sorted(required_concurrent_map.get(rc, set())):
                if cr not in completed_set and cr not in forced_codes:
                    forced_codes.append(cr)

        min_credits = 0
        for code in forced_codes:
            idxs = lectures_by_course.get(code, [])
            if idxs:
                min_credits += min(sections[i]["credits"] for i in idxs)
        if min_credits > target_credits:
            return (
                f"Adding {', '.join(required_courses)} requires {min_credits} credits "
                f"(including required co-requisites), exceeding your {target_credits}-credit limit. "
                "Would you like to increase your limit or remove another course?"
            )

        occupied_blocks: List[Tuple[str, int, int, str]] = []
        for blk in combined_blocks:
            if not isinstance(blk, dict):
                continue
            b_days = _parse_days(blk.get("days"))
            b_s = _parse_minutes(blk.get("startTime") or blk.get("start_time"))
            b_e = _parse_minutes(blk.get("endTime") or blk.get("end_time"))
            if b_days and b_s is not None and b_e is not None and b_e > b_s:
                label = str(blk.get("label") or blk.get("title") or "Scheduled Break / Busy Block")
                for d in b_days:
                    occupied_blocks.append((d, b_s, b_e, label))

        for code in forced_codes:
            idxs = lectures_by_course.get(code, [])
            if not idxs:
                continue
            conflicts = [_items_conflict(sections[i], occupied_blocks) for i in idxs]
            if all(conflicts):
                return f"Time conflict: {conflicts[0]}."

        for a_idx in range(len(forced_codes)):
            c1 = forced_codes[a_idx]
            secs1 = [sections[i] for i in lectures_by_course.get(c1, [])]
            for b_idx in range(a_idx + 1, len(forced_codes)):
                c2 = forced_codes[b_idx]
                secs2 = [sections[i] for i in lectures_by_course.get(c2, [])]
                if (
                    secs1
                    and secs2
                    and all(
                        _items_conflict(
                            s1,
                            [(d, s2["start_min"], s2["end_min"], c2) for d in s2["days"]],
                        )
                        is not None
                        for s1 in secs1
                        for s2 in secs2
                    )
                ):
                    return f"Time conflict: {c1} conflicts with {c2} across all available sections."

    req_msg = f" for {', '.join(required_courses)}" if required_courses else ""
    return (
        f"No valid non-overlapping schedule{req_msg} fits within "
        f"{target_credits} credits and your calendar/time constraints."
    )


def _solve_pass(
    model: cp_model.CpModel,
    prev_values: Optional[List[int]] = None,
    sec_vars: Optional[List[cp_model.IntVar]] = None,
) -> Tuple[cp_model.CpSolver, Any]:
    if prev_values is not None and sec_vars is not None:
        model.clear_hints()
        for var, val in zip(sec_vars, prev_values):
            model.add_hint(var, val)
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = 5.0
    status = solver.solve(model)
    return solver, status


def solve_schedule(
    catalog: List[Dict[str, Any]],
    dag: Optional[Dict[str, Any]] = None,
    completed_courses: Optional[List[str]] = None,
    preferences: Optional[Dict[str, Any]] = None,
    busy_blocks: Optional[List[Dict[str, Any]]] = None,
    chat_context: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Solves course and section selection using Google OR-Tools CP-SAT with lexicographic
    priority passes (no magic objective multipliers):
      Pass 1: Remaining GE quota satisfaction (up to effective_ge_target)
      Pass 2: Primary degree group score total (1000 / 800 / 600 / 500 / 400 / 10)
      Pass 3: Thematic GE topic relevance (if geTopicScores present)
      Pass 4: Recursive terminal-to-prereq DAG depth tiebreaker
      Pass 5: Adjacent same-day time-gap deviation |actual_gap - preferredGapMinutes|
    """
    ctx = chat_context or {}
    prefs = preferences or {}
    target_credits = int(prefs.get("targetCredits") or 15)
    term = str(prefs.get("targetTerm") or "Winter 2027")
    completed_set = {str(c).strip().upper() for c in (completed_courses or []) if str(c).strip()}
    expanded_completed_set = expand_completed_courses(completed_set)

    required_courses: List[str] = []
    for c in ctx.get("requiredCourses") or []:
        norm_c = _norm_code(str(c))
        if norm_c and norm_c not in required_courses:
            required_courses.append(norm_c)

    excluded_courses_set: set[str] = set()
    for raw_ex in (
        list(ctx.get("excludedCourses") or [])
        + list(prefs.get("sessionExcludedCourses") or [])
        + list(prefs.get("excludedCourses") or [])
    ):
        norm_ex = _norm_code(str(raw_ex))
        if norm_ex:
            excluded_courses_set.add(norm_ex)

    conflicting_req_excl = [c for c in required_courses if c in excluded_courses_set]
    if conflicting_req_excl:
        return {
            "status": "INFEASIBLE",
            "proposedCourses": [],
            "totalCredits": 0,
            "reason": (
                f"Course conflict: {', '.join(conflicting_req_excl)} cannot be both required and excluded."
            ),
        }

    major = str(ctx.get("major") or prefs.get("major") or "").strip()
    custom_group_scores = ctx.get("groupScores")
    if isinstance(custom_group_scores, dict):
        group_scores: Dict[str, int] = {
            str(k).strip().upper(): int(v) for k, v in custom_group_scores.items()
        }
    else:
        group_scores = load_degree_course_scores(major)

    raw_ge_topics = ctx.get("geTopicScores")
    ge_topic_scores: Dict[str, int] = (
        {str(k).strip().upper(): int(v) for k, v in raw_ge_topics.items()}
        if isinstance(raw_ge_topics, dict)
        else {}
    )

    earliest_min = _parse_minutes(prefs.get("earliestStartTime"))
    latest_min = _parse_minutes(prefs.get("latestEndTime"))
    free_days = {
        d for raw_d in (prefs.get("preferredFreeDays") or []) for d in _parse_days([raw_d])
    }

    active_dag = dag if dag is not None else load_course_dag()
    cs_graph = build_ucsc_cs_dag()
    use_cs_fallback = dag is None
    dag_depths = calculate_dag_depth(active_dag)
    if use_cs_fallback:
        cs_dag_dict = {
            node: {
                "root_group": {
                    "type": "AND",
                    "courses": [
                        {"type": "COURSE", "course": p} for p in cs_graph.predecessors(node)
                    ],
                }
            }
            for node in cs_graph.nodes
        }
        for k, d_val in calculate_dag_depth(cs_dag_dict).items():
            dag_depths[k] = max(dag_depths.get(k, 0), d_val)

    raw_sections = _dedup_and_normalize_catalog(catalog)
    offered_lectures_by_code: set[str] = {
        s["course_code"] for s in raw_sections if s["section_type"] == "LECTURE"
    }
    required_concurrent_map, allow_concurrent_map = _extract_concurrent_coreqs(catalog)

    # First-pass base eligibility without concurrent allowance so we know which parents are
    # actually eligible on their own before allowing their concurrent co-req labs.
    base_eligible_codes: set[str] = {
        c
        for c in offered_lectures_by_code
        if _is_course_eligible_for_solver(
            c, active_dag, completed_set, cs_graph, use_cs_fallback, expanded_completed_set
        )
    }

    def _is_eligible_with_concurrent(code: str) -> bool:
        if code in base_eligible_codes:
            return True
        if code in completed_set:
            return False
        concurrent_parents = set(allow_concurrent_map.get(code, set()))
        lab_match = _LAB_CODE_RE.match(code)
        if lab_match:
            concurrent_parents.add(lab_match.group(1))
        eligible_parents = {p for p in concurrent_parents if p in base_eligible_codes}
        if not eligible_parents:
            return False
        return _is_course_eligible_for_solver(
            code,
            active_dag,
            completed_set,
            cs_graph,
            use_cs_fallback,
            expanded_completed_set | eligible_parents,
        )

    eligible_lectures_by_code: set[str] = {
        c
        for c in offered_lectures_by_code
        if c not in excluded_courses_set and _is_eligible_with_concurrent(c)
    }
    eligible_sections = [
        s
        for s in raw_sections
        if s["course_code"] in eligible_lectures_by_code
        and s["course_code"] not in excluded_courses_set
    ]

    sections = [
        s
        for s in eligible_sections
        if not _section_violates_time_prefs(s, earliest_min, latest_min, free_days)
    ]

    # Pre-check hard failure reasons for requiredCourses before CP-SAT solving
    for req_code in required_courses:
        if req_code not in offered_lectures_by_code:
            return {
                "status": "INFEASIBLE",
                "proposedCourses": [],
                "totalCredits": 0,
                "reason": f"Required course {req_code} is not offered in the active catalog.",
            }
        if req_code not in eligible_lectures_by_code:
            inelig_reason = _explain_course_ineligibility(
                req_code,
                active_dag,
                completed_set,
                cs_graph,
                use_cs_fallback,
                expanded_completed_set,
            )
            return {
                "status": "INFEASIBLE",
                "proposedCourses": [],
                "totalCredits": 0,
                "reason": inelig_reason
                or (
                    f"Required course {req_code} cannot be scheduled because prerequisites "
                    "are unmet or the course is already completed."
                ),
            }

    model = cp_model.CpModel()
    sec_vars: List[cp_model.IntVar] = []
    intervals_by_day: Dict[str, List[cp_model.IntervalVar]] = {}
    lectures_by_course: Dict[str, List[int]] = {}
    discussions_by_course: Dict[str, List[int]] = {}

    for idx, sec in enumerate(sections):
        var = model.new_bool_var(f"x_{idx}_{sec['course_code']}_{sec['section']}")
        sec_vars.append(var)
        if sec["section_type"] == "LECTURE":
            lectures_by_course.setdefault(sec["course_code"], []).append(idx)
        else:
            discussions_by_course.setdefault(sec["course_code"], []).append(idx)

        dur = sec["end_min"] - sec["start_min"]
        for day in sec["days"]:
            iv = model.new_optional_fixed_size_interval_var(
                sec["start_min"], dur, var, f"iv_{idx}_{day}"
            )
            intervals_by_day.setdefault(day, []).append(iv)

    for req_code in required_courses:
        req_indices = lectures_by_course.get(req_code, [])
        if not req_indices:
            return {
                "status": "INFEASIBLE",
                "proposedCourses": [],
                "totalCredits": 0,
                "reason": (
                    f"Required course {req_code} has no sections matching your "
                    "earliest/latest time or preferred free-day constraints."
                ),
            }
        model.add(sum(sec_vars[i] for i in req_indices) == 1)

    # Fixed busy blocks: GOOGLE_CALENDAR_BUSY + preferences.breaksPreference
    combined_blocks = list(busy_blocks or []) + list(prefs.get("breaksPreference") or [])
    for b_idx, block in enumerate(combined_blocks):
        if not isinstance(block, dict):
            continue
        b_days = _parse_days(block.get("days"))
        b_start = _parse_minutes(block.get("startTime") or block.get("start_time"))
        b_end = _parse_minutes(block.get("endTime") or block.get("end_time"))
        if not b_days or b_start is None or b_end is None or b_end <= b_start:
            continue
        for day in b_days:
            iv = model.new_fixed_size_interval_var(b_start, b_end - b_start, f"busy_{b_idx}_{day}")
            intervals_by_day.setdefault(day, []).append(iv)

    # Hard constraint 1: No time overlaps per weekday
    for day_intervals in intervals_by_day.values():
        if len(day_intervals) > 1:
            model.add_no_overlap(day_intervals)

    # Hard constraint 2: <= 1 lecture per course; pair 1 matching discussion; 0 orphan discussions
    for code, lec_indices in lectures_by_course.items():
        lec_sum = sum(sec_vars[i] for i in lec_indices)
        model.add(lec_sum <= 1)
        disc_indices = discussions_by_course.get(code, [])
        if disc_indices:
            model.add(sum(sec_vars[j] for j in disc_indices) == lec_sum)
            for j in disc_indices:
                d_sec = sections[j]["section"]
                matching_lecs = [i for i in lec_indices if d_sec.startswith(sections[i]["section"])]
                if matching_lecs:
                    model.add(sec_vars[j] <= sum(sec_vars[i] for i in matching_lecs))

    for code, disc_indices in discussions_by_course.items():
        if code not in lectures_by_course:
            for j in disc_indices:
                model.add(sec_vars[j] == 0)

    # Hard constraint 3: Bidirectional concurrent enrollment & L-lab co-requisite rules
    for code, lec_indices in lectures_by_course.items():
        lab_match = _LAB_CODE_RE.match(code)
        if lab_match:
            parent_code = lab_match.group(1)
            if parent_code not in completed_set:
                parent_indices = lectures_by_course.get(parent_code, [])
                if parent_indices:
                    model.add(
                        sum(sec_vars[i] for i in lec_indices)
                        <= sum(sec_vars[p] for p in parent_indices)
                    )
                else:
                    for i in lec_indices:
                        model.add(sec_vars[i] == 0)

        for coreq_code in required_concurrent_map.get(code, set()):
            if coreq_code in completed_set:
                continue
            coreq_indices = lectures_by_course.get(coreq_code, [])
            if coreq_indices:
                model.add(
                    sum(sec_vars[i] for i in lec_indices) <= sum(sec_vars[c] for c in coreq_indices)
                )
            else:
                if code in required_courses:
                    return {
                        "status": "INFEASIBLE",
                        "proposedCourses": [],
                        "totalCredits": 0,
                        "reason": (
                            f"Required course {code} requires concurrent enrollment in {coreq_code}, "
                            "which has no feasible non-conflicting sections."
                        ),
                    }
                for i in lec_indices:
                    model.add(sec_vars[i] == 0)

    # Hard constraint 4: Ignore unrequested low-credit (< 3) seminars/PE/activities unless requested,
    # listed as a major degree lab, or required concurrently by an offered course.
    all_concurrent_targets = {
        tgt for targets in required_concurrent_map.values() for tgt in targets
    }
    req_set = set(required_courses)
    for idx, sec in enumerate(sections):
        if sec["section_type"] != "LECTURE" or sec["course_code"] in req_set:
            continue
        is_degree_lab = bool(_LAB_CODE_RE.match(sec["course_code"])) and (
            sec["course_code"] in group_scores or sec["course_code"] in all_concurrent_targets
        )
        is_required_coreq = sec["course_code"] in all_concurrent_targets
        if sec["credits"] < 3 and not is_degree_lab and not is_required_coreq:
            model.add(sec_vars[idx] == 0)

    # Hard constraint 5: Credit cap
    model.add(
        sum(sections[i]["credits"] * sec_vars[i] for i in range(len(sections))) <= target_credits
    )

    # Check base feasibility first (especially when required_courses are constrained)
    solver, status = _solve_pass(model)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        reason = _diagnose_infeasibility_reason(
            required_courses=required_courses,
            sections=sections,
            lectures_by_course=lectures_by_course,
            required_concurrent_map=required_concurrent_map,
            completed_set=completed_set,
            combined_blocks=combined_blocks,
            target_credits=target_credits,
        )
        return {
            "status": "INFEASIBLE",
            "proposedCourses": [],
            "totalCredits": 0,
            "reason": reason,
        }

    prev_vals = [solver.value(v) for v in sec_vars]

    # Lexicographic Pass 1: GE Quota Satisfaction (up to effective_ge_target across remaining GEs)
    raw_desired_ge = ctx.get("desiredGeCount")
    if raw_desired_ge is None:
        raw_desired_ge = prefs.get("desiredGeCount")
    desired_ge_count = int(raw_desired_ge) if raw_desired_ge is not None else 0

    raw_ge_status = prefs.get("geStatus")
    ge_status: Dict[str, Any] = raw_ge_status if isinstance(raw_ge_status, dict) else {}
    raw_rem = (
        ctx.get("remainingGes")
        if ctx.get("remainingGes") is not None
        else ge_status.get("remaining")
    )
    has_explicit_ge_list = raw_rem is not None
    remaining_ges = {str(g).strip().upper() for g in (raw_rem or []) if str(g).strip()}

    if has_explicit_ge_list and not remaining_ges:
        desired_ge_count = 0

    # Decrement desired_ge_count for any requiredCourses satisfying a remaining GE
    req_covered_ges: set[str] = set()
    req_set = set(required_courses)
    for req_code in required_courses:
        for i in lectures_by_course.get(req_code, []):
            norm_ge = _normalize_ge_category(sections[i].get("ge"))
            if norm_ge and (not has_explicit_ge_list or norm_ge in remaining_ges):
                req_covered_ges.add(norm_ge)
                break

    effective_ge_target = max(0, desired_ge_count - len(req_covered_ges))
    if effective_ge_target > 0:
        by_ge_cat: Dict[str, List[int]] = {}
        for idx, sec in enumerate(sections):
            if sec["section_type"] != "LECTURE" or sec["course_code"] in req_set:
                continue
            is_degree_lab = (
                bool(_LAB_CODE_RE.match(sec["course_code"])) and sec["course_code"] in group_scores
            )
            if sec["credits"] < 3 and not is_degree_lab:
                continue
            ge_cat = _normalize_ge_category(sec.get("ge"))
            if not ge_cat or ge_cat in req_covered_ges:
                continue
            if has_explicit_ge_list and ge_cat not in remaining_ges:
                continue
            by_ge_cat.setdefault(ge_cat, []).append(idx)

        if by_ge_cat:
            cat_vars: List[cp_model.IntVar] = []
            for cat, idxs in by_ge_cat.items():
                cv = model.new_bool_var(f"ge_cat_{cat}")
                model.add(cv <= sum(sec_vars[i] for i in idxs))
                cat_vars.append(cv)
            ge_slots = model.new_int_var(0, effective_ge_target, "ge_slots")
            model.add(ge_slots <= sum(cat_vars))
            model.maximize(ge_slots)
            solver, status = _solve_pass(model, prev_vals, sec_vars)
            if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
                best_ge = int(solver.value(ge_slots))
                model.add(ge_slots == best_ge)
                prev_vals = [solver.value(v) for v in sec_vars]

    # Lexicographic Pass 2: Degree Group Score Sum allocated strictly to the selected
    # major's 5 groups (LOWER_DIVISION=1000, UPPER_DIVISION=800, COMPREHENSIVE=600,
    # DC=500, ELECTIVES=400); non-major / unlisted courses receive 0.
    lecture_indices = [i for i, s in enumerate(sections) if s["section_type"] == "LECTURE"]
    if lecture_indices:
        group_score_expr = sum(
            group_scores.get(sections[i]["course_code"], 0) * sec_vars[i] for i in lecture_indices
        )
        model.maximize(group_score_expr)
        solver, status = _solve_pass(model, prev_vals, sec_vars)
        if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            best_group_score = int(round(solver.objective_value))
            model.add(group_score_expr == best_group_score)
            prev_vals = [solver.value(v) for v in sec_vars]

    # Lexicographic Pass 3: Thematic GE Topic Relevance (if geTopicScores present)
    if ge_topic_scores and lecture_indices:
        topic_expr = sum(
            ge_topic_scores.get(sections[i]["course_code"], 0) * sec_vars[i]
            for i in lecture_indices
        )
        model.maximize(topic_expr)
        solver, status = _solve_pass(model, prev_vals, sec_vars)
        if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            best_topic_score = int(round(solver.objective_value))
            model.add(topic_expr == best_topic_score)
            prev_vals = [solver.value(v) for v in sec_vars]

    # Lexicographic Pass 4: Recursive Terminal-to-Prereq DAG Depth Tiebreaker
    if lecture_indices:
        dag_depth_expr = sum(
            dag_depths.get(sections[i]["course_code"], 0) * sec_vars[i] for i in lecture_indices
        )
        model.maximize(dag_depth_expr)
        solver, status = _solve_pass(model, prev_vals, sec_vars)
        if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            best_depth = int(round(solver.objective_value))
            model.add(dag_depth_expr == best_depth)
            prev_vals = [solver.value(v) for v in sec_vars]

    # Lexicographic Pass 4b: Credit Utilization Tiebreaker (avoid partial 3-cr fragments when 5-cr fits)
    if lecture_indices:
        credits_expr = sum(sections[i]["credits"] * sec_vars[i] for i in lecture_indices)
        model.maximize(credits_expr)
        solver, status = _solve_pass(model, prev_vals, sec_vars)
        if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            best_credits = int(round(solver.objective_value))
            model.add(credits_expr == best_credits)
            prev_vals = [solver.value(v) for v in sec_vars]

    # Lexicographic Pass 5: Consecutive Same-Day Time-Gap Deviation |actual_gap - preferredGapMinutes|
    raw_gap = ctx.get("preferredGapMinutes")
    if raw_gap is None:
        raw_gap = prefs.get("preferredTimeGapMinutes")
    preferred_gap_min = int(raw_gap) if raw_gap is not None else None

    if preferred_gap_min is not None and preferred_gap_min >= 0 and sections:
        gap_terms: List[Any] = []
        for day in ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday"):
            slots_on_day: Dict[Tuple[int, int], List[int]] = {}
            for idx, sec in enumerate(sections):
                if day in sec["days"]:
                    slots_on_day.setdefault((sec["start_min"], sec["end_min"]), []).append(idx)
            sorted_slots = sorted(slots_on_day.keys())
            if len(sorted_slots) < 2:
                continue

            slot_active: Dict[Tuple[int, int], cp_model.IntVar] = {}
            for s_idx, slot in enumerate(sorted_slots):
                sv = model.new_bool_var(f"slot_{day}_{s_idx}")
                model.add(sv == sum(sec_vars[i] for i in slots_on_day[slot]))
                slot_active[slot] = sv

            for u_idx, u_slot in enumerate(sorted_slots):
                _, u_end = u_slot
                for v_idx in range(u_idx + 1, len(sorted_slots)):
                    v_slot = sorted_slots[v_idx]
                    v_start, _ = v_slot
                    if v_start < u_end:
                        continue
                    between = [
                        slot_active[sorted_slots[w_idx]]
                        for w_idx in range(u_idx + 1, v_idx)
                        if sorted_slots[w_idx][0] >= u_end and sorted_slots[w_idx][1] <= v_start
                    ]
                    adj = model.new_bool_var(f"adj_{day}_{u_idx}_{v_idx}")
                    clauses: List[Any] = [slot_active[u_slot].Not(), slot_active[v_slot].Not(), adj]
                    clauses.extend(between)
                    model.add_bool_or(clauses)
                    deviation = abs((v_start - u_end) - preferred_gap_min)
                    if deviation > 0:
                        gap_terms.append(deviation * adj)

        if gap_terms:
            model.minimize(sum(gap_terms))
            solver, status = _solve_pass(model, prev_vals, sec_vars)
            if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
                prev_vals = [solver.value(v) for v in sec_vars]

    status_name = solver.status_name(status)
    proposed = [
        _to_calendar_event(sections[i], term) for i in range(len(sections)) if prev_vals[i] == 1
    ]
    total_credits = sum(c["credits"] for c in proposed)
    return {
        "status": status_name if status in (cp_model.OPTIMAL, cp_model.FEASIBLE) else "OPTIMAL",
        "proposedCourses": proposed,
        "totalCredits": total_credits,
        "reason": None,
    }


def _items_conflict(
    sec: Dict[str, Any],
    occupied: List[Tuple[str, int, int, str]],
) -> Optional[str]:
    sec_days = set(sec.get("days") or [])
    s1 = int(sec["start_min"])
    e1 = int(sec["end_min"])
    for day, s2, e2, label in occupied:
        if day in sec_days and s1 < e2 and s2 < e1:
            return (
                f"{sec['course_code']} ({', '.join(sec['days'])} "
                f"{sec['start_time']}-{sec['end_time']}) overlaps {label} "
                f"({day} {s2 // 60:02d}:{s2 % 60:02d}-{e2 // 60:02d}:{e2 % 60:02d})"
            )
    return None


def validate_single_course_addition(
    course_code: str,
    section: Optional[str] = None,
    completed_courses: Optional[List[str]] = None,
    preferences: Optional[Dict[str, Any]] = None,
    active_schedule: Optional[List[Dict[str, Any]]] = None,
    catalog: Optional[List[Dict[str, Any]]] = None,
    dag: Optional[Dict[str, Any]] = None,
    fallback_rows: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    Validates adding an individual course against prerequisites, completion status,
    time windows, preferred free days, scheduled breaks, busy events, active classes,
    target credit cap, and required discussion pairing.
    """
    clean_code = str(course_code or "").strip().upper()
    if not clean_code:
        return {
            "valid": False,
            "reason": "Course code is required.",
            "lecture": None,
            "discussion": None,
        }

    prefs = preferences or {}
    completed_set = {str(c).strip().upper() for c in (completed_courses or []) if str(c).strip()}
    expanded_completed_set = expand_completed_courses(completed_set)
    if clean_code in completed_set:
        return {
            "valid": False,
            "reason": f"{clean_code} is already in your completed courses.",
            "lecture": None,
            "discussion": None,
        }

    active_dag = dag if dag is not None else load_course_dag()
    cs_graph = build_ucsc_cs_dag()
    inelig_reason = _explain_course_ineligibility(
        clean_code,
        active_dag,
        completed_set,
        cs_graph,
        dag is None,
        expanded_completed_set,
    )
    if inelig_reason:
        return {
            "valid": False,
            "reason": inelig_reason,
            "lecture": None,
            "discussion": None,
        }

    raw_catalog = catalog if catalog is not None else load_catalog_for_solver()
    norm_sections = _dedup_and_normalize_catalog(raw_catalog)
    course_secs = [s for s in norm_sections if s["course_code"] == clean_code]
    if not course_secs and fallback_rows:
        course_secs = _dedup_and_normalize_catalog(fallback_rows)
        course_secs = [s for s in course_secs if s["course_code"] == clean_code]

    lectures = [s for s in course_secs if s["section_type"] == "LECTURE"]
    discussions = [s for s in course_secs if s["section_type"] == "DISCUSSION"]

    if not lectures:
        return {
            "valid": False,
            "reason": f"{clean_code} has no scheduled lecture sections in the active catalog.",
            "lecture": None,
            "discussion": None,
        }

    req_sec = str(section or "").strip().upper()
    candidate_lectures = (
        [s for s in lectures if s["section"] == req_sec] if req_sec else list(lectures)
    )
    if not candidate_lectures:
        candidate_lectures = list(lectures)

    earliest_min = _parse_minutes(prefs.get("earliestStartTime"))
    latest_min = _parse_minutes(prefs.get("latestEndTime"))
    free_days = {
        d for raw_d in (prefs.get("preferredFreeDays") or []) for d in _parse_days([raw_d])
    }

    occupied: List[Tuple[str, int, int, str]] = []
    for brk in prefs.get("breaksPreference") or []:
        if not isinstance(brk, dict):
            continue
        b_days = _parse_days(brk.get("days"))
        b_s = _parse_minutes(brk.get("startTime") or brk.get("start_time"))
        b_e = _parse_minutes(brk.get("endTime") or brk.get("end_time"))
        if b_s is None or b_e is None or b_e <= b_s:
            continue
        label = str(brk.get("label") or "Scheduled Break")
        for d in b_days:
            occupied.append((d, b_s, b_e, label))

    other_lecture_credits: Dict[str, int] = {}
    credit_lookup = {
        s["course_code"]: s["credits"] for s in norm_sections if s["section_type"] == "LECTURE"
    }
    for item in active_schedule or []:
        if not isinstance(item, dict):
            continue
        is_busy = bool(item.get("isImported") or item.get("type") == "GOOGLE_CALENDAR_BUSY")
        item_code = str(item.get("courseCode") or item.get("code") or "").strip().upper()
        if not is_busy and item_code == clean_code:
            continue
        i_days = _parse_days(item.get("days"))
        i_s = _parse_minutes(item.get("startTime") or item.get("start_time"))
        i_e = _parse_minutes(item.get("endTime") or item.get("end_time"))
        label = str(item.get("title") or item_code or "Existing Event")
        if i_s is not None and i_e is not None and i_e > i_s:
            for d in i_days:
                occupied.append((d, i_s, i_e, label))
        if not is_busy and item_code and "discussion" not in label.lower():
            other_lecture_credits[item_code] = credit_lookup.get(
                item_code, int(item.get("credits") or 5)
            )

    lab_match = _LAB_CODE_RE.match(clean_code)
    if lab_match:
        parent_code = lab_match.group(1)
        if parent_code not in completed_set and parent_code not in other_lecture_credits:
            return {
                "valid": False,
                "reason": f"{clean_code} requires co-requisite lecture {parent_code} to be scheduled or completed.",
                "lecture": None,
                "discussion": None,
            }

    target_credits = int(prefs.get("targetCredits") or 15)
    existing_credits = sum(other_lecture_credits.values())

    last_failure = ""
    for lec in candidate_lectures:
        if existing_credits + lec["credits"] > target_credits:
            last_failure = (
                f"Adding {clean_code} ({lec['credits']} credits) would reach "
                f"{existing_credits + lec['credits']} credits, exceeding your {target_credits}-credit limit."
            )
            continue

        if _section_violates_time_prefs(lec, earliest_min, latest_min, free_days):
            last_failure = (
                f"{clean_code} section {lec['section']} ({', '.join(lec['days'])} "
                f"{lec['start_time']}-{lec['end_time']}) violates your time window or preferred free days."
            )
            continue

        conflict_msg = _items_conflict(lec, occupied)
        if conflict_msg:
            last_failure = f"Time conflict: {conflict_msg}."
            continue

        matching_discs = [d for d in discussions if d["section"].startswith(lec["section"])]
        if not matching_discs:
            return {"valid": True, "reason": None, "lecture": lec, "discussion": None}

        lec_occupied = list(occupied) + [
            (d, lec["start_min"], lec["end_min"], clean_code) for d in lec["days"]
        ]
        chosen_disc = None
        for disc in matching_discs:
            if _section_violates_time_prefs(disc, earliest_min, latest_min, free_days):
                continue
            if _items_conflict(disc, lec_occupied):
                continue
            chosen_disc = disc
            break

        if chosen_disc is not None:
            return {"valid": True, "reason": None, "lecture": lec, "discussion": chosen_disc}

        last_failure = (
            f"All matching discussion sections for {clean_code} section {lec['section']} "
            "conflict with your schedule or time preferences."
        )

    return {
        "valid": False,
        "reason": last_failure
        or f"No conflict-free section of {clean_code} satisfies all constraints.",
        "lecture": None,
        "discussion": None,
    }


def load_catalog_for_solver(db_path: Optional[str] = None) -> List[Dict[str, Any]]:
    """Loads catalog rows from academic_catalog.db if populated, else data/courses.json."""
    target_db = db_path or DEFAULT_DB_PATH
    if os.path.exists(target_db):
        try:
            conn = sqlite3.connect(target_db)
            conn.row_factory = sqlite3.Row
            rows = [dict(r) for r in conn.execute("SELECT * FROM courses").fetchall()]
            conn.close()
            if rows:
                return rows
        except Exception:
            pass

    fallback_json = Path(__file__).resolve().parents[2] / "data" / "courses.json"
    if fallback_json.exists():
        with open(fallback_json, "r", encoding="utf-8") as f:
            data = json.load(f)
            if isinstance(data, list):
                return data
    return []
