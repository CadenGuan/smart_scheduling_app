import json
import os
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from agent_api.prompt_builder import build_system_prompt, format_history_messages

from .catalog_dao import get_offered_course_codes, search_courses_in_catalog
from .chroma_rag import search_ge_courses_by_description
from .dag_solver import load_course_dag
from .mock_agent import run_mock_agent
from .tools import (
    get_course_catalog,
    get_inspection_tools,
    is_course_requested_or_pinned,
    set_tool_context,
    solve_schedule_tool,
    update_preferences,
)

_ROMAN_PREFIXES = {"II", "III", "IV", "VI", "VII", "VIII", "IX", "XI", "XII"}
_NON_COURSE_PREFIXES = _ROMAN_PREFIXES | {
    "TO",
    "FROM",
    "AT",
    "IN",
    "ON",
    "BY",
    "OR",
    "OF",
    "AS",
    "IS",
    "BE",
    "IF",
    "DO",
    "GO",
    "SO",
    "NO",
    "PM",
    "LAB",
    "SEC",
    "ROOM",
    "UNIT",
    "UNITS",
    "STEP",
    "STAGE",
    "PART",
    "ITEM",
    "PAGE",
    "LINE",
    "TERM",
    "FALL",
    "MAY",
    "JAN",
    "FEB",
    "MAR",
    "APR",
    "JUN",
    "JUL",
    "AUG",
    "SEP",
    "OCT",
    "NOV",
    "DEC",
    "MON",
    "TUE",
    "WED",
    "THU",
    "FRI",
    "SAT",
    "SUN",
    "TOP",
    "MAX",
    "MIN",
    "PER",
    "VIA",
    "DAY",
    "HRS",
    "HOUR",
    "WEEK",
    "YEAR",
    "QUIZ",
    "EXAM",
    "HW",
    "CODE",
    "LIST",
    "PLAN",
    "WITH",
    "THAN",
    "THEN",
    "WHEN",
    "THIS",
    "THAT",
    "OVER",
    "INTO",
    "UPON",
    "NEAR",
    "TILL",
    "UNTIL",
    "AFTER",
    "FOR",
    "THE",
    "AND",
    "NOT",
    "BUT",
    "ALL",
    "ANY",
    "ONE",
    "TWO",
    "SIX",
    "TEN",
    "ONLY",
    "JUST",
    "EVEN",
    "ALSO",
    "TAKE",
    "TOOK",
    "NEED",
    "WANT",
    "ADD",
    "DROP",
    "SWAP",
}
_DAG_SUBJECT_CACHE: Optional[set[str]] = None


def _get_known_subject_prefixes() -> set[str]:
    global _DAG_SUBJECT_CACHE
    if _DAG_SUBJECT_CACHE is None:
        dag = load_course_dag()
        courses_map = dag.get("courses", dag) if isinstance(dag, dict) else {}
        dag_subjects: set[str] = set()
        if isinstance(courses_map, dict):
            for key in courses_map:
                parts = str(key).strip().upper().split()
                if parts and parts[0].isalpha():
                    dag_subjects.add(parts[0])
        _DAG_SUBJECT_CACHE = dag_subjects
    offered_subjects = {
        parts[0]
        for code in get_offered_course_codes()
        if (parts := str(code).strip().upper().split()) and parts[0].isalpha()
    }
    return _DAG_SUBJECT_CACHE | offered_subjects


def _extract_explicit_course_codes(
    text: str,
    *,
    case_sensitive_prose: bool = False,
    known_subjects_only: bool = False,
) -> List[str]:
    if not text:
        return []
    scan_text = text if case_sensitive_prose else text.upper()
    pattern = (
        r"\b([A-Z]{2,5})\s*(\d+[A-Za-z]*)\b(?!\s*[:%])"
        if case_sensitive_prose
        else r"\b([A-Z]{2,5})\s*(\d+[A-Z]*)\b(?!\s*[:%])"
    )
    known_subjects = _get_known_subject_prefixes() if known_subjects_only else set()

    found: List[str] = []
    for match in re.finditer(pattern, scan_text):
        dept, num = match.group(1), match.group(2).upper()
        if dept in _NON_COURSE_PREFIXES:
            continue
        if dept == "AM" and re.search(r"\b\d{1,2}:\d{2}\s*$", scan_text[: match.start()]):
            continue
        if known_subjects and dept not in known_subjects:
            continue
        code = f"{dept} {num}"
        if code not in found:
            found.append(code)
    return found


_TAKEN_CLAUSE_RE = re.compile(
    r"\b(?:i(?:'ve|\s+have)?\s+(?:already\s+)?(?:taken|took|completed|finished|passed)|(?:already|ive)\s+(?:took|taken|completed|finished|passed))\b[^.?!]*",
    re.IGNORECASE,
)


def _detect_reported_completed_courses(prompt: str) -> List[str]:
    reported: List[str] = []
    for match in _TAKEN_CLAUSE_RE.finditer(prompt or ""):
        clause = re.split(
            r"\b(?:want\s+to\s+take|want\s+|need\s+to\s+take|plan\s+to\s+take|generate|schedule)\b",
            match.group(0),
            maxsplit=1,
            flags=re.IGNORECASE,
        )[0]
        for code in _extract_explicit_course_codes(clause, known_subjects_only=True):
            if code not in reported:
                reported.append(code)
    return reported


_FALSE_SCHEDULE_SUCCESS_RE = re.compile(
    r"\b(here\s+is\s+your\s+(?:new|updated|finalized|conflict-free)|"
    r"i(?:'ve|\s+have)\s+(?:updated|generated|created|built|finalized|replaced|added|removed)\b|"
    r"your\s+(?:calendar|schedule)\s+(?:has\s+been|is\s+now)\s+updated|"
    r"successfully\s+(?:added|scheduled|updated|replaced|removed))\b",
    re.IGNORECASE,
)
_FAILURE_ACK_RE = re.compile(
    r"\b(unable|cannot|can't|could\s+not|not\s+eligible|unmet|missing|"
    r"infeasible|conflict|overlaps?|unchanged)\b",
    re.IGNORECASE,
)


def _sanitize_infeasible_response(content_text: str, infeasible_reasons: List[str]) -> str:
    """Preserves honest diagnostic explanations while blocking false claims of a schedule update."""
    text = (content_text or "").strip()
    reason = (
        infeasible_reasons[-1] if infeasible_reasons else "Schedule constraints could not be met."
    )
    banner = (
        f"⚠️ **Unable to update your schedule due to constraints**: {reason}\n\n"
        "Your previous calendar schedule was left unchanged."
    )
    if not text or _FALSE_SCHEDULE_SUCCESS_RE.search(text):
        return banner
    if _FAILURE_ACK_RE.search(text):
        if "unchanged" in text.lower():
            return text
        return f"{text}\n\n*(Your previous calendar schedule was left unchanged.)*"
    return f"{banner}\n\n{text}"


def _is_unconstrained_schedule_request(prompt: str) -> bool:
    low = prompt.lower().strip()
    wants_schedule = bool(
        re.search(
            r"\b(generate|build|make|create|optimize|plan|redo|regenerate|replace|rebuild|refresh|give\s+me(?:\s+(?:a|another|new|different))*|want\s+(?:a\s+)?(?:new|different|another))\b[^.?!]*\bschedule\b",
            low,
        )
    )
    if not wants_schedule:
        return False
    if _extract_explicit_course_codes(prompt, known_subjects_only=True):
        return False
    if re.search(r"\b(about|topic|no preference|no ge|without ge)\b", low):
        return False
    return True


def _is_no_preference_reply(prompt: str) -> bool:
    low = re.sub(r"[.!?\s]+", " ", prompt.lower()).strip()
    return (
        low
        in {
            "no",
            "none",
            "any",
            "anything",
            "no preference",
            "no pref",
            "no preferences",
            "whatever",
            "skip",
            "doesn't matter",
            "doesnt matter",
            "up to you",
        }
        or "no preference" in low
    )


def _is_unrelated_question(prompt: str) -> bool:
    low = prompt.lower().strip()
    if re.search(r"\b(want\s+to\s+take|take\s+a\s+ge|prefer|ge\s+about|generate)\b", low):
        return False
    return bool(
        re.search(
            r"\b(prereq|prerequisites?|what\s+(?:are|is)|when\s+(?:is|are)|where\s+is|why\b|can\s+i\s+take|instead\s+of|tell\s+me\s+about|details\s+on)\b",
            low,
        )
    )


def _sync_requested_locked_courses(
    prompt: str,
    preferences: Dict[str, Any],
    tool_calls_executed: List[Dict[str, Any]],
) -> None:
    """
    Ensures courses explicitly requested/added in a feasible live solver turn are cumulatively
    locked via `update_preferences(add_locked_courses=...)`, even if the LLM passed them only to
    `solve_schedule_tool(required_courses=...)`, while never re-locking excluded/removed courses.
    """
    has_feasible_solve = False
    solver_req_codes: List[str] = []
    blocked_codes: set[str] = {
        c
        for raw in (
            list(preferences.get("sessionExcludedCourses") or [])
            + list(preferences.get("excludedCourses") or [])
        )
        for c in _extract_explicit_course_codes(str(raw))
    }
    cleared_locks = False

    for tc in tool_calls_executed:
        tname = tc.get("tool")
        targs = tc.get("args") or {}
        if tname in ("update_preferences", "update_schedule_preferences"):
            if targs.get("clear_locked_courses"):
                cleared_locks = True
            for key in (
                "remove_locked_courses",
                "add_session_excluded_courses",
                "add_excluded_courses",
            ):
                for raw in targs.get(key) or []:
                    blocked_codes.update(_extract_explicit_course_codes(str(raw)))
        elif tname in ("solve_schedule_tool", "solve_schedule"):
            parsed_out = None
            raw_out = tc.get("output")
            if isinstance(raw_out, str):
                try:
                    parsed_out = json.loads(raw_out)
                except Exception:
                    parsed_out = None
            elif isinstance(raw_out, dict):
                parsed_out = raw_out
            if isinstance(parsed_out, dict) and parsed_out.get("status") in ("OPTIMAL", "FEASIBLE"):
                has_feasible_solve = True
                for raw_req in targs.get("required_courses") or []:
                    for norm in _extract_explicit_course_codes(str(raw_req)):
                        if norm not in solver_req_codes:
                            solver_req_codes.append(norm)

    if not has_feasible_solve or cleared_locks:
        return

    already_locked: set[str] = {
        c
        for raw in (preferences.get("lockedCourses") or [])
        for c in _extract_explicit_course_codes(str(raw))
    }
    prompt_requested = [
        code
        for code in _extract_explicit_course_codes(prompt or "", known_subjects_only=True)
        if is_course_requested_or_pinned(prompt or "", {"code": code})
    ]

    missing_to_lock: List[str] = []
    for code in prompt_requested + solver_req_codes:
        if code not in already_locked and code not in blocked_codes and code not in missing_to_lock:
            missing_to_lock.append(code)

    if not missing_to_lock:
        return

    out_json = update_preferences.invoke({"add_locked_courses": missing_to_lock})
    tool_calls_executed.append(
        {
            "tool": "update_preferences",
            "args": {"add_locked_courses": missing_to_lock},
            "output": out_json,
        }
    )


def _find_unoffered_suggested_courses(
    content_text: str,
    prompt: str,
    preferences: Dict[str, Any],
    schedule: List[Dict[str, Any]],
    tool_calls_executed: List[Dict[str, Any]],
    offered_codes: set[str],
) -> List[str]:
    """
    Returns course codes mentioned in LLM prose that are NOT offered in `academic_catalog.db`
    and were not merely echoed from the user's prompt, completed history, calendar, or error/DAG outputs.
    """
    if not offered_codes or not content_text:
        return []

    low_prompt = (prompt or "").lower()
    if re.search(r"\bprereq(?:uisite)?s?\b", low_prompt) and not re.search(
        r"\b(suggest|recommend|schedule|take|add)\b", low_prompt
    ):
        return []

    allowed_non_db: set[str] = set(_extract_explicit_course_codes(prompt or ""))
    for raw in preferences.get("majorRequirementsTaken") or []:
        allowed_non_db.update(_extract_explicit_course_codes(str(raw)))
    for raw in preferences.get("lockedCourses") or []:
        allowed_non_db.update(_extract_explicit_course_codes(str(raw)))
    for ev in schedule or []:
        if isinstance(ev, dict):
            code = str(ev.get("courseCode") or ev.get("code") or "")
            allowed_non_db.update(_extract_explicit_course_codes(code))
    for tc in tool_calls_executed:
        tname = tc.get("tool")
        tout = str(tc.get("output") or "")
        if tname in ("find_prerequisite_path", "assess_drop_impact", "explain_course_rationale"):
            allowed_non_db.update(_extract_explicit_course_codes(tout))
        elif tname in ("solve_schedule_tool", "get_course_details", "get_course_sections") and any(
            marker in tout.lower()
            for marker in (
                "not offered",
                "no course details found",
                "no active sections",
                "infeasible",
            )
        ):
            allowed_non_db.update(_extract_explicit_course_codes(tout))

    unoffered: List[str] = []
    for code in _extract_explicit_course_codes(content_text, case_sensitive_prose=True):
        if code not in offered_codes and code not in allowed_non_db and code not in unoffered:
            unoffered.append(code)
    return unoffered


def _format_solver_summary(
    solver_res: Dict[str, Any],
    intro: str = "",
) -> str:
    status = solver_res.get("status", "INFEASIBLE")
    if status == "INFEASIBLE":
        reason = (
            solver_res.get("reason")
            or "No valid non-overlapping schedule satisfies your constraints."
        )
        return f"⚠️ **Unable to satisfy schedule constraints**: {reason}"

    proposed = solver_res.get("proposedCourses", [])
    total_credits = solver_res.get("totalCredits", 0)
    lectures = [c for c in proposed if c.get("sectionType", "LECTURE") == "LECTURE"]
    lines = []
    if intro:
        lines.append(intro)
    lines.append(f"Generated an **{status}** schedule totaling **{total_credits} credits**:")
    for c in lectures:
        ge_badge = f" `[GE: {c['ge']}]`" if c.get("ge") else ""
        days_str = ", ".join(c.get("days", []))
        lines.append(
            f"- **`{c['code']}`** — {c.get('title', '')}{ge_badge} ({days_str} {c.get('startTime')}-{c.get('endTime')})"
        )
    return "\n".join(lines)


def run_agent(
    prompt: str,
    student: Dict[str, Any],
    preferences: Dict[str, Any],
    schedule: List[Dict[str, Any]],
    history: List[Dict[str, Any]],
    use_mock_override: Any = None,
    session_token: Optional[str] = None,
    node_api_url: Optional[str] = None,
    pending_interrupt: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Main entrypoint for the LangChain agent.
    If GEMINI_API_KEY is configured, invokes Google Gemini with read-only inspection tools.
    Otherwise, gracefully delegates to the internal mock agent for offline execution.
    """
    _ = pending_interrupt
    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    use_mock = (
        use_mock_override
        if use_mock_override is not None
        else (
            os.environ.get("USE_MOCK_AGENT", "false").lower() in ("true", "1", "t")
            or os.environ.get("AGENT_MODE", "").lower() == "mock"
            or "PYTEST_CURRENT_TEST" in os.environ
        )
    )

    # If mock explicitly enabled (e.g. during automated test execution), use deterministic mock agent
    if use_mock:
        return run_mock_agent(prompt, student, preferences, schedule, history)

    # In live mode, do NOT fall back to mock agent if API key is missing
    if not api_key:
        return {
            "response": "⚠️ **Live Agent Configuration Error**: `GEMINI_API_KEY` is missing or empty. Please set `GEMINI_API_KEY` in `agent_service/.env` to run the live agent.",
            "proposedCourses": [],
            "toolCalls": [],
            "error": "MISSING_GEMINI_API_KEY",
            "metadata": {"pendingInterrupt": None},
            "model": "live-agent-error",
        }

    model_name = os.environ.get("GEMINI_MODEL", "gemini-3-flash-preview")
    ge_status = preferences.get("geStatus", {}) if isinstance(preferences, dict) else {}
    remaining_ges = list(ge_status.get("remaining", [])) if isinstance(ge_status, dict) else []
    desired_ge_count = preferences.get("desiredGeCount", 0 if not remaining_ges else 1)

    set_tool_context(
        student,
        preferences,
        schedule,
        session_token=session_token,
        node_api_url=node_api_url,
    )

    # Prompt user to update Completed Courses via Edit Preferences if they report a newly completed course
    reported_taken = _detect_reported_completed_courses(prompt)
    if reported_taken:
        already_taken = {
            str(c).strip().upper()
            for c in (
                preferences.get("majorRequirementsTaken", [])
                if isinstance(preferences, dict)
                else []
            )
            if str(c).strip()
        }
        missing_taken = [c for c in reported_taken if c not in already_taken]
        if missing_taken:
            courses_str = ", ".join(f"**`{c}`**" for c in missing_taken)
            return {
                "response": (
                    f"To add {courses_str} to your completed courses, please click the **Edit Preferences** "
                    "button in the top navigation bar, select the department and course number under "
                    "**Completed Courses**, and click **Save Changes**. Once saved, ask me again to "
                    "generate your schedule so all prerequisites and completed courses stay accurate!"
                ),
                "proposedCourses": [],
                "toolCalls": [],
                "metadata": {"model": model_name, "pendingInterrupt": None},
                "model": model_name,
            }

    # Stateless GE_PREFERENCE Interrupt Turn 1 Trigger
    if (
        not pending_interrupt
        and isinstance(desired_ge_count, (int, float))
        and desired_ge_count > 0
        and len(remaining_ges) > 0
        and _is_unconstrained_schedule_request(prompt)
    ):
        interrupt_state = {
            "kind": "GE_PREFERENCE",
            "originalPrompt": prompt,
            "desiredGeCount": int(desired_ge_count),
            "remainingGes": remaining_ges,
            "createdAt": datetime.now(timezone.utc).isoformat(),
        }
        return {
            "response": (
                f"I can generate your schedule! Since your preferences target **{int(desired_ge_count)} GE course(s)** "
                f"(remaining: {', '.join(remaining_ges)}), do you have any **GE topic preferences or interests** "
                "for this quarter (for example a theme like *Harry Potter*, a specific GE like `PHIL 10`, or **no preference**)?"
            ),
            "proposedCourses": [],
            "toolCalls": [],
            "metadata": {"model": model_name, "pendingInterrupt": interrupt_state},
            "model": model_name,
        }

    # Stateless GE_PREFERENCE Interrupt Turn 2 Resume
    next_pending_interrupt: Any = None
    if isinstance(pending_interrupt, dict) and pending_interrupt.get("kind") == "GE_PREFERENCE":
        if not _is_unrelated_question(prompt):
            tool_calls_resume: List[Dict[str, Any]] = []
            solver_kwargs: Dict[str, Any] = {}
            intro_note = ""

            if _is_no_preference_reply(prompt):
                intro_note = (
                    "Got it — generating your schedule without a specific GE topic restriction."
                )
            else:
                explicit_codes = _extract_explicit_course_codes(prompt, known_subjects_only=True)
                if explicit_codes:
                    solver_kwargs["required_courses"] = explicit_codes
                    intro_note = f"Including requested course(s) **`{', '.join(explicit_codes)}`** as hard constraints."
                else:
                    matches = search_ge_courses_by_description(
                        topic=prompt, remaining_ges=remaining_ges, limit=8
                    )
                    tool_calls_resume.append(
                        {
                            "tool": "search_ge_courses_tool",
                            "args": {"topic": prompt},
                            "output": json.dumps(matches),
                        }
                    )
                    topic_scores = {
                        m["course_code"]: m["score"] for m in matches if m.get("score", 0) > 0
                    }
                    if topic_scores:
                        solver_kwargs["ge_topic_scores"] = topic_scores
                        top_code = matches[0]["course_code"]
                        intro_note = f"Found matching GE option(s) for your interest (top match: **`{top_code}`**)."
                    else:
                        intro_note = "No exact GE description match found; selecting your best available GE option."

            solver_raw = solve_schedule_tool.invoke(solver_kwargs)
            tool_calls_resume.append(
                {
                    "tool": "solve_schedule_tool",
                    "args": solver_kwargs,
                    "output": solver_raw,
                }
            )
            solver_parsed = json.loads(solver_raw)
            proposed_res = (
                []
                if solver_parsed.get("status") == "INFEASIBLE"
                else solver_parsed.get("proposedCourses", [])
            )
            return {
                "response": _format_solver_summary(solver_parsed, intro=intro_note),
                "proposedCourses": proposed_res,
                "toolCalls": tool_calls_resume,
                "metadata": {"model": model_name, "pendingInterrupt": None},
                "model": model_name,
            }
        # Unrelated question clears pendingInterrupt and proceeds to normal LLM Q&A below
        next_pending_interrupt = None

    try:
        from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
        from langchain_google_genai import ChatGoogleGenerativeAI

        tools = get_inspection_tools()

        llm = ChatGoogleGenerativeAI(
            model=model_name,
            google_api_key=api_key,
            temperature=0.4,
        )
        llm_with_tools = llm.bind_tools(tools)

        system_prompt = build_system_prompt(
            student, preferences, schedule, pending_interrupt=pending_interrupt
        )
        messages: List[Any] = [SystemMessage(content=system_prompt)]

        # Add historical conversation turns
        for item in format_history_messages(history):
            if item["role"] == "user":
                messages.append(HumanMessage(content=item["content"]))
            else:
                messages.append(AIMessage(content=item["content"]))

        # Add current user prompt
        messages.append(HumanMessage(content=prompt))

        from langchain_core.messages import ToolMessage

        current_messages: List[Any] = list(messages)
        tool_calls_executed = []
        max_tool_hops = 5
        hop = 0
        ai_msg = None

        while hop < max_tool_hops:
            ai_msg = llm_with_tools.invoke(current_messages)
            current_messages.append(ai_msg)

            tool_calls = getattr(ai_msg, "tool_calls", None)
            if not tool_calls:
                # LLM finished its tool execution and returned conversational response
                break

            hop += 1
            for tc in tool_calls:
                tool_name = tc.get("name")
                tool_args = tc.get("args", {})
                matching_tool = next((t for t in tools if t.name == tool_name), None)
                if matching_tool:
                    try:
                        tool_output = matching_tool.invoke(tool_args)
                    except Exception as err:
                        tool_output = f"Tool execution error: {err}"
                else:
                    tool_output = f"Error: Tool '{tool_name}' not found."

                tool_calls_executed.append(
                    {
                        "tool": tool_name,
                        "args": tool_args,
                        "output": tool_output,
                    }
                )
                current_messages.append(
                    ToolMessage(
                        content=str(tool_output),
                        tool_call_id=tc.get("id") or f"call-{hop}-{tool_name}",
                    )
                )

        content_text = ai_msg.content if ai_msg else ""
        if isinstance(content_text, list):
            text_parts = [
                (p.get("text", "") if isinstance(p, dict) else str(p)) for p in content_text
            ]
            content_text = "\n".join(text_parts).strip()
        elif content_text is None:
            content_text = ""
        else:
            content_text = str(content_text).strip()

        # If model exhausted all tool hops without generating conversational prose, invoke one last conversational completion
        if not content_text:
            current_messages.append(
                HumanMessage(
                    content="Please provide your final direct, conversational answer to the student based on the information retrieved above."
                )
            )
            final_turn = llm.invoke(current_messages)
            final_content = getattr(final_turn, "content", "")
            if isinstance(final_content, list):
                content_text = "\n".join(
                    [(p.get("text", "") if isinstance(p, dict) else str(p)) for p in final_content]
                ).strip()
            elif final_content is not None:
                content_text = str(final_content).strip()

        if isinstance(content_text, list):
            text_parts = [
                (p.get("text", "") if isinstance(p, dict) else str(p)) for p in content_text
            ]
            content_text = "\n".join(text_parts)

        # Validate LLM suggestions strictly against academic_catalog.db (1 corrective retry if needed)
        offered_codes = get_offered_course_codes()
        unoffered_in_prose = _find_unoffered_suggested_courses(
            content_text=content_text,
            prompt=prompt,
            preferences=preferences if isinstance(preferences, dict) else {},
            schedule=schedule,
            tool_calls_executed=tool_calls_executed,
            offered_codes=offered_codes,
        )
        if unoffered_in_prose:
            current_messages.append(
                HumanMessage(
                    content=(
                        f"Your previous draft recommended course(s) NOT present in `academic_catalog.db`: "
                        f"{', '.join(unoffered_in_prose)}. Call `search_course_catalog`, `search_ge_courses_tool`, "
                        "or `solve_schedule_tool`, and rewrite your response recommending ONLY courses "
                        "verified to exist in `academic_catalog.db`."
                    )
                )
            )
            retry_msg = llm_with_tools.invoke(current_messages)
            current_messages.append(retry_msg)
            retry_tools = getattr(retry_msg, "tool_calls", None)
            if retry_tools:
                hop += 1
                for tc in retry_tools:
                    tname = tc.get("name")
                    targs = tc.get("args", {})
                    mt = next((t for t in tools if t.name == tname), None)
                    try:
                        tout = mt.invoke(targs) if mt else f"Error: Tool '{tname}' not found."
                    except Exception as err:
                        tout = f"Tool execution error: {err}"
                    tool_calls_executed.append({"tool": tname, "args": targs, "output": tout})
                    current_messages.append(
                        ToolMessage(
                            content=str(tout),
                            tool_call_id=tc.get("id") or f"call-{hop}-{tname}",
                        )
                    )
                retry_msg = llm_with_tools.invoke(current_messages)
            retry_text = getattr(retry_msg, "content", "")
            if isinstance(retry_text, list):
                retry_text = "\n".join(
                    (p.get("text", "") if isinstance(p, dict) else str(p)) for p in retry_text
                ).strip()
            elif retry_text is not None:
                retry_text = str(retry_text).strip()
            if retry_text:
                content_text = retry_text
            still_bad = _find_unoffered_suggested_courses(
                content_text=content_text,
                prompt=prompt,
                preferences=preferences if isinstance(preferences, dict) else {},
                schedule=schedule,
                tool_calls_executed=tool_calls_executed,
                offered_codes=offered_codes,
            )
            if still_bad:
                content_text = (
                    "⚠️ Could not verify all suggested courses against `academic_catalog.db` "
                    f"(excluded unoffered: {', '.join(still_bad)}). "
                    "Please ask me to search or solve from the active catalog."
                )

        # Extract proposed courses matching CalendarEvent schema
        proposed_courses: List[Dict[str, Any]] = []
        course_ids_seen = set()
        used_solver = False
        infeasible_reasons: List[str] = []

        # 0. Collect authoritatively from solve_schedule_tool if executed
        for tool_exec in tool_calls_executed:
            if tool_exec.get("tool") in ("solve_schedule_tool", "solve_schedule"):
                used_solver = True
                output_val = tool_exec.get("output")
                parsed_solver = None
                if isinstance(output_val, str):
                    try:
                        parsed_solver = json.loads(output_val)
                    except Exception:
                        parsed_solver = None
                elif isinstance(output_val, dict):
                    parsed_solver = output_val
                if isinstance(parsed_solver, dict):
                    if parsed_solver.get("status") == "INFEASIBLE":
                        reason = parsed_solver.get("reason")
                        if reason:
                            infeasible_reasons.append(str(reason))
                    else:
                        solver_batch: List[Dict[str, Any]] = []
                        batch_ids: set[str] = set()
                        for c in parsed_solver.get("proposedCourses", []):
                            if isinstance(c, dict) and "id" in c and c["id"] not in batch_ids:
                                batch_ids.add(c["id"])
                                solver_batch.append(dict(c))
                        if solver_batch:
                            proposed_courses = solver_batch
                            course_ids_seen = batch_ids

        if used_solver and proposed_courses:
            _sync_requested_locked_courses(
                prompt=prompt,
                preferences=preferences if isinstance(preferences, dict) else {},
                tool_calls_executed=tool_calls_executed,
            )

        # Prevent LLM from claiming calendar updates happened when neither solver nor schedule
        # mutation tools succeeded.
        succeeded_mutation = any(
            tc.get("tool") in ("create_class_event", "delete_class_event")
            and str(tc.get("output", "")).startswith("Successfully")
            for tc in tool_calls_executed
        )
        if used_solver and not proposed_courses and infeasible_reasons and not succeeded_mutation:
            content_text = _sanitize_infeasible_response(content_text, infeasible_reasons)
        elif (
            not proposed_courses
            and not succeeded_mutation
            and _FALSE_SCHEDULE_SUCCESS_RE.search(content_text or "")
        ):
            content_text = (
                "⚠️ **No calendar update was executed** — no schedule mutation tool succeeded for this request. "
                "Your previous calendar schedule was left unchanged."
            )

        # 1. Collect from executed search_course_catalog tool calls (only when solver did not run)
        if not used_solver:
            used_catalog_search = any(
                tc.get("tool") == "search_course_catalog" for tc in tool_calls_executed
            )
            for tool_exec in tool_calls_executed:
                if tool_exec.get("tool") == "search_course_catalog":
                    output_val = tool_exec.get("output")
                    if isinstance(output_val, str):
                        try:
                            parsed = json.loads(output_val)
                        except Exception:
                            parsed = []
                    elif isinstance(output_val, list):
                        parsed = output_val
                    else:
                        parsed = []

                    if isinstance(parsed, list):
                        for c in parsed:
                            if isinstance(c, dict) and "id" in c and c["id"] not in course_ids_seen:
                                course_ids_seen.add(c["id"])
                                proposed_courses.append(dict(c))

            # 2. Only scan prose for catalog fallback when search_course_catalog was invoked
            # (never overwrite the user's saved calendar during plain Q&A/greetings like "hi").
            if used_catalog_search:
                catalog = (
                    search_courses_in_catalog(limit=250) if offered_codes else get_course_catalog()
                )
                combined_text = (str(content_text) + " " + prompt).lower()
                for cat_course in catalog:
                    code_lower = (cat_course.get("code") or "").lower()
                    id_lower = (cat_course.get("id") or "").lower()
                    if cat_course["id"] not in course_ids_seen:
                        if (
                            code_lower
                            and re.search(r"\b" + re.escape(code_lower) + r"\b", combined_text)
                        ) or (id_lower and id_lower in combined_text):
                            course_ids_seen.add(cat_course["id"])
                            proposed_courses.append(dict(cat_course))

            if offered_codes:
                proposed_courses = [
                    c
                    for c in proposed_courses
                    if " ".join(
                        str(c.get("code") or c.get("courseCode") or "").strip().upper().split()
                    )
                    in offered_codes
                ]

            # 3. Detect and set pinned status based on explicit user requests
            for candidate in proposed_courses:
                candidate["pinned"] = is_course_requested_or_pinned(prompt, candidate)

            # Prioritize pinned courses and directly recommended courses
            def get_priority(c: Dict[str, Any]) -> int:
                if c.get("pinned"):
                    return 0
                code_l = (c.get("code") or "").lower()
                if code_l and re.search(
                    r"\b" + re.escape(code_l) + r"\b", str(content_text).lower()
                ):
                    return 1
                return 2

            proposed_courses.sort(key=get_priority)

        return {
            "response": str(content_text),
            "proposedCourses": proposed_courses,
            "toolCalls": tool_calls_executed,
            "metadata": {"model": model_name, "pendingInterrupt": next_pending_interrupt},
            "model": model_name,
        }

    except Exception as e:
        error_msg = str(e)
        return {
            "response": f"⚠️ **Live Agent Execution Error**: {error_msg}\n\n*(Mock agent fallback is disabled in live mode)*",
            "proposedCourses": [],
            "toolCalls": tool_calls_executed if "tool_calls_executed" in locals() else [],
            "error": error_msg,
            "metadata": {"fallbackReason": error_msg, "error": error_msg},
            "model": model_name if "model_name" in locals() else "gemini-error",
        }
