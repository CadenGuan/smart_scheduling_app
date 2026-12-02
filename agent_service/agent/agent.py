import json
import os
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from agent_api.prompt_builder import build_system_prompt, format_history_messages

from .chroma_rag import search_ge_courses_by_description
from .mock_agent import run_mock_agent
from .tools import (
    get_course_catalog,
    get_inspection_tools,
    is_course_requested_or_pinned,
    set_tool_context,
    solve_schedule_tool,
)

_ROMAN_PREFIXES = {"II", "III", "IV", "VI", "VII", "VIII", "IX", "XI", "XII"}


def _extract_explicit_course_codes(text: str) -> List[str]:
    found: List[str] = []
    for match in re.finditer(r"\b([A-Z]{2,5})\s*(\d+[A-Z]*)\b", text.upper()):
        dept, num = match.group(1), match.group(2)
        if dept in _ROMAN_PREFIXES:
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
        for code in _extract_explicit_course_codes(clause):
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
    if _extract_explicit_course_codes(prompt):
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
                explicit_codes = _extract_explicit_course_codes(prompt)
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

            # 2. Only scan prose for mock-catalog fallback when search_course_catalog was invoked
            # (never overwrite the user's saved calendar during plain Q&A/greetings like "hi").
            if used_catalog_search:
                catalog = get_course_catalog()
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
