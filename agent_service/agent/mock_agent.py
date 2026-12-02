import re
from typing import Any, Dict, List

from .dag_solver import get_downstream_impact, get_prerequisite_chain
from .tools import find_courses, get_course_catalog, is_course_requested_or_pinned


def run_mock_agent(
    prompt: str,
    student: Dict[str, Any],
    preferences: Dict[str, Any],
    schedule: List[Dict[str, Any]],
    history: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """
    Deterministic mock agent for offline development and automated testing.
    Produces rich, personalized UCSC advising responses without requiring external LLM API calls.
    Supports multi-turn memory recall, recommendation rationale, NetworkX DAG prerequisite pathfinding,
    conversational preference updating, and calendar export instructions.
    """
    prompt_lower = prompt.lower()
    name = student.get("name", "Slug")
    major = student.get("major", "Computer Science B.S.")
    standing = student.get("standing", "Junior")

    ge_status = preferences.get("geStatus", {})
    remaining_ges = ge_status.get("remaining", []) if isinstance(ge_status, dict) else []
    completed_major = preferences.get("majorRequirementsTaken", [])
    target_credits = preferences.get("targetCredits", 15)

    tool_calls_simulated = []
    proposed_courses = []

    term_match = re.search(r"\b(Winter|Spring|Summer|Fall)\s+\d{4}\b", prompt, re.IGNORECASE)
    if term_match:
        term = term_match.group(0).title()
    else:
        quarter_match = re.search(r"\b(Winter|Spring|Summer|Fall)\b", prompt, re.IGNORECASE)
        if quarter_match:
            q_name = quarter_match.group(0).capitalize()
            term = "Fall 2026" if q_name == "Fall" else f"{q_name} 2027"
        else:
            term = preferences.get("targetTerm", "Winter 2027")

    catalog = get_course_catalog()

    is_greeting_word = any(
        re.search(r"\b" + re.escape(g) + r"\b", prompt_lower)
        for g in ["hello", "hi", "hey", "good morning", "good afternoon", "howdy", "yo"]
    )
    has_substantive_query = bool(
        re.search(
            r"\b(cse|math|ece|film|art|phil|his|econ|musc|astr|havc|stat|"
            r"course|courses|class|classes|section|sections|schedule|calendar|"
            r"prereq|prereqs|prerequisite|prerequisites|ge|ges|general\s+ed|"
            r"winter|fall|spring|summer|term|quarter|credit|credits|"
            r"what|when|where|which|how|why|"
            r"add|drop|replace|swap|remove|take|enroll|pin|export|recommend|list|show|view)\b|\b\d{1,3}[a-z]?\b",
            prompt_lower,
        )
    )

    # Identify any pinned or explicitly requested courses in the prompt
    pinned_courses = []
    for c in catalog:
        if is_course_requested_or_pinned(prompt, c):
            c_copy = dict(c)
            c_copy["pinned"] = True
            pinned_courses.append(c_copy)

    # Scenario -1: Explicit OR-Tools optimization request
    if any(kw in prompt_lower for kw in ["optimize", "ortools", "or-tools", "cp-sat", "solver"]):
        from .schedule_solver import load_catalog_for_solver, solve_schedule

        busy_blocks = [
            ev
            for ev in schedule
            if ev.get("isImported") or ev.get("type") == "GOOGLE_CALENDAR_BUSY"
        ]
        prefs_copy = dict(preferences)
        cred_match = re.search(r"(\d+)\s*(?:credit|credits|unit|units)", prompt_lower)
        if cred_match:
            prefs_copy["targetCredits"] = int(cred_match.group(1))

        gap_match = re.search(r"(\d+)\s*(?:min|minute|minutes)\s*(?:gap|break)", prompt_lower)
        mentioned_codes = re.findall(r"\b([A-Za-z]{2,5}\s+\d+[A-Za-z]?)\b", prompt)
        _non_dept = {"FOR", "WITH", "MAX", "MIN", "AND", "THE", "AT", "IN", "ON", "TO", "OF"}
        norm_codes = [
            re.sub(r"\s+", " ", c.strip().upper())
            for c in mentioned_codes
            if c.strip().split()[0].upper() not in _non_dept
        ]

        chat_ctx: Dict[str, Any] = {
            "orientationGoal": prompt,
            "major": major,
            "standing": standing,
        }
        if gap_match:
            chat_ctx["preferredGapMinutes"] = int(gap_match.group(1))
        if norm_codes:
            if any(k in prompt_lower for k in ("require", "requiring", "must take", "mandatory")):
                chat_ctx["requiredCourses"] = norm_codes
            elif any(k in prompt_lower for k in ("extraneous", "extra ", "outside")):
                chat_ctx["extraneousCourses"] = norm_codes
            else:
                chat_ctx["requestedElectives"] = norm_codes

        solved = solve_schedule(
            catalog=load_catalog_for_solver(),
            completed_courses=completed_major,
            preferences=prefs_copy,
            busy_blocks=busy_blocks,
            chat_context=chat_ctx,
        )
        tool_calls_simulated.append(
            {"tool": "solve_schedule_tool", "output": {"status": solved["status"]}}
        )
        if solved["status"] in ("OPTIMAL", "FEASIBLE") and solved["proposedCourses"]:
            proposed_courses = solved["proposedCourses"]
            disc_codes = {
                c["code"] for c in proposed_courses if c.get("sectionType") == "DISCUSSION"
            }
            ge_by_code = {
                c["code"]: c["ge"]
                for c in proposed_courses
                if c.get("sectionType") != "DISCUSSION" and c.get("ge")
            }
            seen_codes: list[str] = []
            for c in proposed_courses:
                if c.get("sectionType") != "DISCUSSION" and c["code"] not in seen_codes:
                    seen_codes.append(c["code"])

            def _fmt_course(code: str) -> str:
                parts = [f"`{code}`"]
                if code in disc_codes:
                    parts.append("(+ Discussion)")
                if code in ge_by_code:
                    ge_short = str(ge_by_code[code]).split("(")[0].strip()
                    parts.append(f"[GE: {ge_short}]")
                return " ".join(parts)

            course_list = ", ".join(_fmt_course(code) for code in seen_codes)
            requested_not_picked = [
                c
                for c in (
                    chat_ctx.get("requestedElectives", []) + chat_ctx.get("extraneousCourses", [])
                )
                if c not in seen_codes
            ]
            note_line = (
                f"\n- **Note:** {', '.join(f'`{c}`' for c in requested_not_picked)} "
                f"could not be included (missing prerequisites, time conflict, or credit cap)."
                if requested_not_picked
                else ""
            )
            response = (
                f"I ran the deterministic **OR-Tools CP-SAT** solver for `{major}` ({term})!\n\n"
                f"- **Selected Courses ({solved['totalCredits']} credits):** {course_list}\n"
                f"- **Conflicts:** 0 overlaps (respecting your calendar commitments)."
                f"{note_line}"
            )
        else:
            response = f"No valid schedule satisfies all constraints ({solved.get('reason') or 'INFEASIBLE'})."
        return {
            "response": response,
            "proposedCourses": proposed_courses,
            "toolCalls": tool_calls_simulated,
            "model": "mock-slug-advisor-v1",
        }

    # Scenario 0: Explicit Course Addition / Pinning / Replacement Request
    if pinned_courses:
        pinned_codes = [f"`{c.get('code')}`" for c in pinned_courses]

        # Check if any course is specifically being replaced / swapped out
        replaced_codes = []
        for c in catalog:
            c_code = (c.get("code") or "").lower()
            c_num = c_code.split()[-1] if c_code else ""
            if c_code and re.search(
                r"\b(replace|swap|switch|substitute)\s+(?:my\s+)?\b" + re.escape(c_code) + r"\b",
                prompt_lower,
            ):
                if c.get("code") not in replaced_codes:
                    replaced_codes.append(c.get("code"))
            elif c_num and re.search(
                r"\b(replace|swap|switch|substitute)\s+(?:my\s+)?\b" + re.escape(c_num) + r"\b",
                prompt_lower,
            ):
                if c.get("code") not in replaced_codes:
                    replaced_codes.append(c.get("code"))

        complementary = []
        for default_code in ["CSE 115A", "CSE 101", "CSE 130", "ART 10F", "PHIL 11"]:
            if (
                not any(pc.get("code") == default_code for pc in pinned_courses)
                and default_code not in replaced_codes
            ):
                matches = find_courses(query=default_code, term=term)
                if matches:
                    comp = dict(matches[0])
                    comp["pinned"] = False
                    complementary.append(comp)

        proposed_courses = list(pinned_courses) + complementary[:4]

        tool_calls_simulated.append(
            {
                "tool": "search_course_catalog",
                "args": {"query": pinned_courses[0].get("code", ""), "term": term},
                "output": [c["id"] for c in proposed_courses],
            }
        )

        details_list = []
        for pc in pinned_courses:
            days_str = ", ".join(pc.get("days", []))
            details_list.append(
                f"- **`{pc.get('code')}` ({pc.get('title')})**: {days_str} {pc.get('startTime')}-{pc.get('endTime')} ({pc.get('credits')} credits) in {pc.get('location')}"
            )
        details_text = "\n".join(details_list)

        if replaced_codes:
            rep_str = ", ".join([f"`{rc}`" for rc in replaced_codes])
            action_lead = f"I have replaced {rep_str} with {', '.join(pinned_codes)} in your proposed schedule and pinned {'them' if len(pinned_courses) > 1 else 'it'} as requested! 🔄📌"
        else:
            action_lead = f"I have added {', '.join(pinned_codes)} to your proposed schedule and pinned {'them' if len(pinned_courses) > 1 else 'it'} as requested! 📌"

        response = (
            f"{action_lead}\n\n"
            f"### Pinned Course Details:\n"
            f"{details_text}\n\n"
            f"I also queried the {term} catalog for complementary major requirements and GEs to balance your workload towards your **{target_credits}-credit** goal. "
            f"Your weekly preview grid has been refreshed with zero time conflicts!"
        )

    # Scenario 1: Calendar Export (Sprint 4 Priority 5 User Story)
    elif (
        "export" in prompt_lower
        or "download schedule" in prompt_lower
        or ".ics" in prompt_lower
        or "google calendar" in prompt_lower
        or "apple calendar" in prompt_lower
    ):
        response = (
            "You can easily export your planned schedule into standard RFC 5545 `.ics` format! 🗓️\n\n"
            "### How to Export Your Calendar:\n"
            "1. Click the **'📥 Export .ics'** button in the header bar of your Weekly Schedule Preview.\n"
            "2. Your browser will download `slug-schedule-winter-2027.ics` directly.\n"
            "3. Open your preferred app (Google Calendar, Apple Calendar, or Outlook) and import the downloaded `.ics` file.\n\n"
            "💡 **Built-In Alerts:** All class meetings include **15-minute reminders**, and academic milestones (like Add/Drop and Finals) come with **1-day advance alarms**!"
        )

    # Scenario 1.5: Research & Academic Conference Deadlines (Product Backlog Item 2)
    elif any(
        k in prompt_lower
        for k in [
            "conference",
            "research",
            "deadline",
            "symposium",
            "publish",
            "call for papers",
            "cfp",
        ]
    ):
        tool_calls_simulated.append(
            {
                "tool": "query_conference_deadlines",
                "output": {
                    "recommendedVenues": ["UCSC URS", "ICSE SRC", "SIGCSE", "OSDI", "NeurIPS"],
                    "targetAudience": "UCSC CS Undergraduates & Researchers",
                },
            }
        )
        response = (
            "Here are the key academic conference and undergraduate research deadlines to keep on your radar! 🎯\n\n"
            "### High-Impact Opportunities for UCSC CS Students:\n"
            "1. **UCSC Undergraduate Research Symposium (URS)** – *Early May 2027* (Abstracts Due April 15). Fantastic local venue to showcase capstone projects or senior theses.\n"
            "2. **ACM SIGCSE Technical Symposium (Student Research Track)** – *Early March 2027*. Ideal for CS education and curriculum tooling research.\n"
            "3. **ICSE Student Research Competition (SRC)** – *Late May 2027*. Flagship software engineering venue for student innovations.\n"
            "4. **USENIX OSDI & NeurIPS** – Tier-1 premier venues for systems design and machine learning.\n\n"
            "💡 **Sync to Your Calendar:** Click the **'🎯 Deadlines'** button in your schedule header to filter by research topic or click **'Export Deadlines .ics'** to load them into your calendar!"
        )

    # Scenario 2: Dropping a Course Impact (Sprint 3 Priority 3 User Story)
    elif "drop" in prompt_lower or "withdraw" in prompt_lower:
        course_hint = "CSE 101"
        for code in ["cse 101", "cse 115a", "cse 130", "cse 13s", "cse 12", "cse 16", "math 19b"]:
            if code in prompt_lower:
                course_hint = code.upper()
                break

        impact = get_downstream_impact(course_hint)
        tool_calls_simulated.append(
            {
                "tool": "assess_drop_impact",
                "output": impact,
            }
        )

        imm_str = (
            ", ".join([f"`{c}`" for c in impact["immediateBlocked"]])
            if impact["immediateBlocked"]
            else "none"
        )
        total_count = impact["totalBlockedCount"]

        response = (
            f"Here is the downstream degree audit if you drop **`{course_hint}`**: ⚠️\n\n"
            f"- **Immediately Blocked:** {imm_str}\n"
            f"- **Total Future Delayed Courses:** **{total_count} requirement(s)**\n\n"
            f"{'🚨 **Critical Gatekeeper Warning:** Because this course unlocks essential capstone sequences, dropping it will delay your graduation by at least one quarter.' if impact['isGatekeeper'] else 'This drop will not derail core prerequisites, but you will need to replace the units.'}\n\n"
            f"If you are feeling overwhelmed, we can reduce your non-major workload instead of dropping `{course_hint}`!"
        )

    # Scenario 3: Prerequisite Pathfinding via NetworkX DAG (Sprint 3 Priority 5 User Story)
    elif (
        "prereq" in prompt_lower
        or "path" in prompt_lower
        or "how do i get to" in prompt_lower
        or "how to take" in prompt_lower
        or "unlock" in prompt_lower
    ):
        found_code_match = re.search(r"\b([A-Za-z]{2,5})\s*(\d{1,3}[A-Za-z]*)\b", prompt)
        if found_code_match:
            dept = found_code_match.group(1).upper()
            num = found_code_match.group(2).upper()
            target_course = f"{dept} {num}"
        else:
            target_course = "CSE 130"

        chain = get_prerequisite_chain(target_course, completed_major)
        tool_calls_simulated.append(
            {
                "tool": "find_prerequisite_path",
                "output": chain,
            }
        )

        if chain["status"] == "READY_TO_ENROLL":
            response = (
                f"🎉 Great news! You have already satisfied all prerequisites for **`{target_course}`**! "
                f"You are eligible to place it on your schedule next quarter."
            )
        elif chain["status"] == "ALREADY_COMPLETED":
            response = f"You have already completed **`{target_course}`** in a prior quarter!"
        elif chain["status"] == "UNKNOWN_COURSE":
            response = (
                f"I could not locate prerequisite rules for **`{target_course}`** in the UCSC catalog. "
                f"Please verify the course code."
            )
        else:
            unmet_list = chain.get("unmetPrerequisites", [])
            needed = ", ".join([f"`{c}`" for c in unmet_list]) if unmet_list else "None"
            req_str = chain.get("requirements")
            quarters = chain.get("criticalPathQuarters", 1)
            req_bullet = f"- **Prerequisite Requirements:** `{req_str}`\n" if req_str else ""
            response = (
                f"### Shortest Prerequisite Path to `{target_course}`: 🗺️\n\n"
                f"Based on your completed coursework ({', '.join(completed_major) if completed_major else 'none yet'}), "
                f"you need to complete the following prerequisite requirements before enrolling in `{target_course}`:\n\n"
                f"{req_bullet}"
                f"- **Prerequisite Sequence Needed:** {needed}\n"
                f"- **Minimum Timeline:** Approximately **{quarters} quarter(s)** along your academic degree path.\n\n"
                f"Prioritizing `{unmet_list[0] if unmet_list else 'the next foundation'}` next quarter will unblock this path fastest."
            )

    # Scenario 4: Workload Overload / "This is too much" (Sprint 3 Priority 3 User Story)
    elif (
        "too much" in prompt_lower
        or "heavy" in prompt_lower
        or "lighten" in prompt_lower
        or "overwhelm" in prompt_lower
        or "burnout" in prompt_lower
    ):
        new_target = 10 if target_credits <= 12 else 12
        tool_calls_simulated.append(
            {
                "tool": "update_schedule_preferences",
                "output": {
                    "action": "UPDATE_PREFERENCES",
                    "updates": {"targetCredits": new_target},
                },
            }
        )
        light_courses = []
        for code in ["CSE 101", "ART 10F"]:
            matches = find_courses(query=code, term=term)
            if matches:
                c_copy = dict(matches[0])
                c_copy["pinned"] = False
                light_courses.append(c_copy)
        proposed_courses = light_courses
        tool_calls_simulated.append(
            {
                "tool": "search_course_catalog",
                "args": {"query": "lightened", "term": term},
                "output": [c["id"] for c in proposed_courses],
            }
        )
        response = (
            f"I hear you! Pacing yourself is essential for maintaining strong GPA and mental well-being at UCSC. 💙\n\n"
            f"I have automatically adjusted your target credit preference from **{target_credits} credits** down to **{new_target} credits**.\n\n"
            f"### Sammy's Lightened Schedule Proposal:\n"
            f"- Keep **1 primary core programming lab** (e.g. `CSE 101` or `CSE 115A`)\n"
            f"- Pair it with **1 lighter general education course** (e.g. `PHIL 11` or `ART 10F`)\n"
            f"- Drop the extra 5-unit upper division elective to avoid conflicting final project deadlines.\n\n"
            f"Your schedule preview grid has been refreshed with this balanced pacing!"
        )

    # Scenario 5: Direct Preference Updates in Chat (Sprint 3 Priority 5 User Story)
    elif "credit" in prompt_lower and any(
        w in prompt_lower
        for w in ["change", "set", "make", "update", "want", "10", "12", "15", "19", "20"]
    ):
        credit_match = re.search(r"\b(10|12|14|15|16|17|18|19|20)\b", prompt)
        new_credits = int(credit_match.group(1)) if credit_match else 12
        tool_calls_simulated.append(
            {
                "tool": "update_schedule_preferences",
                "output": {
                    "action": "UPDATE_PREFERENCES",
                    "updates": {"targetCredits": new_credits},
                },
            }
        )
        response = (
            f"Done! ⚙️ I have updated your scheduling preferences to target **{new_credits} credits** for next quarter.\n\n"
            f"Your weekly calendar preview has been re-calculated to match your new unit cap."
        )

    # Scenario 6: Explaining Rationale / "Why" (Sprint 2 Priority 3 User Story)
    elif (
        "why" in prompt_lower
        or "reason" in prompt_lower
        or "explain" in prompt_lower
        or "rationale" in prompt_lower
    ):
        tool_calls_simulated.append(
            {
                "tool": "explain_course_rationale",
                "output": {
                    "standing": standing,
                    "major": major,
                    "targetCredits": target_credits,
                },
            }
        )

        course_hint = "CSE 101"
        for code in [
            "cse 101",
            "cse 115a",
            "cse 130",
            "cse 12",
            "cse 16",
            "math 21",
            "phil 9",
            "art 10f",
        ]:
            if code in prompt_lower:
                course_hint = code.upper()
                break
        else:
            for h in reversed(history):
                content_lower = h.get("content", "").lower()
                for code in ["cse 101", "cse 115a", "cse 130", "phil 9", "art 10f"]:
                    if code in content_lower:
                        course_hint = code.upper()
                        break

        why_courses: list[dict[str, Any]] = []
        for code in [course_hint, "CSE 115A", "ART 10F"]:
            matches = find_courses(query=code, term=term)
            if matches:
                c_copy = dict(matches[0])
                c_copy["pinned"] = False
                if not any(wc["id"] == c_copy["id"] for wc in why_courses):
                    why_courses.append(c_copy)
        proposed_courses = why_courses

        response = (
            f"Here is why Sammy recommends **`{course_hint}`** for your plan: 💡\n\n"
            f"1. **Prerequisite Unblocking:** As a **{standing}** in `{major}`, `{course_hint}` is crucial for your degree velocity. Delaying it can bottleneck your upper-division electives.\n"
            f"2. **Workload Balancing:** Pacing this alongside your general education or secondary coursework keeps your schedule within your target **{target_credits} credits** while avoiding excessive coding project overload.\n"
            f"3. **Schedule Feasibility:** The scheduled section slots cleanly into your week without overlapping your external commitments or violating your preferred break windows."
        )

    # Scenario 7: Multi-turn Follow-up / Recall (Sprint 2 Priority 8 User Story)
    elif (
        any(
            phrase in prompt_lower
            for phrase in [
                "tell me more",
                "elaborate",
                "what else",
                "as i said",
                "earlier",
                "previous",
            ]
        )
        and len(history) > 0
    ):
        last_agent_msg = next(
            (h.get("content", "") for h in reversed(history) if h.get("sender") == "AGENT"), None
        )
        topic_context = "our previous degree planning topic"
        if last_agent_msg:
            if "GE" in last_agent_msg or "General Education" in last_agent_msg:
                topic_context = "your General Education options"
            elif "CSE" in last_agent_msg:
                topic_context = "your core Computer Science coursework"
            elif "schedule" in last_agent_msg or "calendar" in last_agent_msg:
                topic_context = "your weekly calendar layout"

        response = (
            f"Continuing from what we discussed regarding **{topic_context}**: 🔄\n\n"
            f"As a {standing} in `{major}`, you also have the flexibility to adjust your quarterly pacing. "
            f"Would you like me to look for alternative lecture times, explore secondary electives, or verify that your graduation timeline stays on track?"
        )

    # Scenario 8: Greetings & Conversation Starter (pure greetings only)
    elif is_greeting_word and not has_substantive_query:
        if len(history) > 1:
            response = (
                f"Welcome back, {name}! 🐌 Great to see you again.\n\n"
                f"I still have your record on file (**{standing}** in `{major}` aiming for **{target_credits} credits**). "
                f"What would you like to check or adjust in your schedule today?"
            )
        else:
            response = (
                f"Hello {name}! 🐌 I am your **SlugAgent Scheduling Advisor**.\n\n"
                f"I'm here to help you plan your upcoming quarter for `{major}`. You can ask me to:\n"
                f"- **Add or replace courses** (e.g. `replace MATH 21 with MATH 19B` or `I want CSE 130`)\n"
                f"- **Check GE requirements** (e.g. `What GEs do I have left?`)\n"
                f"- **Find prerequisite paths** (e.g. `Path to CSE 130`)\n"
                f"- **Assess drop impacts** (e.g. `What happens if I drop CSE 101?`)\n"
                f"- **Tune target credits** (e.g. `Target 12 credits`)\n\n"
                f"What would you like to explore for your upcoming quarter schedule?"
            )

    # Scenario 9: Inquiring about GE requirements
    elif re.search(r"\b(ge|ges|general\s+ed(?:ucation)?)\b", prompt_lower):
        tool_calls_simulated.append(
            {"tool": "query_degree_ge_requirements", "output": {"remaining": remaining_ges}}
        )
        ge_candidates: list[dict[str, Any]] = []
        # Only recommend GEs the student still needs; never fall back to satisfied ones
        for g in remaining_ges:
            matches = find_courses(ge_type=g, term=term)
            if matches:
                preferred = next(
                    (
                        m
                        for m in matches
                        if (g == "CC" and "PHIL 11" in m.get("code", ""))
                        or (g == "ER" and "HIS 10A" in m.get("code", ""))
                        or (g.startswith("PR") and "ART 10F" in m.get("code", ""))
                    ),
                    matches[0],
                )
                m_copy = dict(preferred)
                m_copy["pinned"] = False
                if not any(gc["id"] == m_copy["id"] for gc in ge_candidates):
                    ge_candidates.append(m_copy)

        for m_code in ["CSE 115A", "CSE 101"]:
            m_matches = find_courses(query=m_code, term=term)
            if m_matches:
                m_copy = dict(m_matches[0])
                m_copy["pinned"] = False
                if not any(gc["id"] == m_copy["id"] for gc in ge_candidates):
                    ge_candidates.append(m_copy)

        proposed_courses = ge_candidates

        tool_calls_simulated.append(
            {
                "tool": "search_course_catalog",
                "args": {
                    "term": term,
                    "ge_type": ", ".join(remaining_ges) if remaining_ges else "GE",
                },
                "output": [c["id"] for c in proposed_courses],
            }
        )

        if remaining_ges:
            ge_list = ", ".join([f"`{g}`" for g in remaining_ges])
            remaining_set = set(remaining_ges)
            course_lines = []
            for course in ge_candidates:
                raw_ge = course.get("ge") or []
                course_ges = [raw_ge] if isinstance(raw_ge, str) else list(raw_ge)
                # A sub-area (PR-C) counts toward its parent requirement (PR)
                satisfies = sorted(
                    {str(g).upper().split("-")[0] for g in course_ges} & remaining_set
                )
                if satisfies:
                    ge_codes = ", ".join(f"`{g}`" for g in satisfies)
                    course_lines.append(
                        f"- **`{course.get('code')}` ({course.get('title', '')})** – Satisfies {ge_codes}.\n"
                    )
            if course_lines:
                recommendations = (
                    "### Recommended UCSC GE Courses for Next Quarter:\n"
                    + "".join(course_lines)
                    + f"\nPairing one of these with your required major courses will keep you on pace for your **{target_credits}-credit** target without overloading your finals week!"
                )
            else:
                recommendations = (
                    f"I couldn't find courses for those GEs in the {term} catalog yet. "
                    "Check back once more sections are posted, or ask me about a specific course."
                )
            response = (
                f"Hey {name}! 🐌 Based on your degree progress, you currently have the following **General Education (GE)** requirements remaining: {ge_list}.\n\n"
                + recommendations
            )
        else:
            response = (
                f"Great news, {name}! 🎉 Your records show you have already completed or transferred all primary General Education requirements. "
                f"You can focus your elective space entirely on upper-division `{major}` electives or exploratory minor coursework."
            )

    # Scenario 10: Course recommendations & Catalog Inquiries
    elif (
        "cse" in prompt_lower
        or "course" in prompt_lower
        or "class" in prompt_lower
        or "recommend" in prompt_lower
        or "major" in prompt_lower
        or "schedule" in prompt_lower
        or "section" in prompt_lower
        or "instructor" in prompt_lower
        or "instructors" in prompt_lower
        or "professor" in prompt_lower
        or "professors" in prompt_lower
        or "who teaches" in prompt_lower
        or "who is teaching" in prompt_lower
        or "list all" in prompt_lower
        or "show all" in prompt_lower
        or "all of them" in prompt_lower
        or "list them" in prompt_lower
        or "show them" in prompt_lower
        or "view all" in prompt_lower
        or "see all" in prompt_lower
        or "browse" in prompt_lower
        or "available" in prompt_lower
        or "offering" in prompt_lower
        or "offerings" in prompt_lower
        or any(
            re.search(r"\b" + re.escape(d) + r"\b", prompt_lower)
            for d in [
                "math",
                "ece",
                "film",
                "art",
                "phil",
                "his",
                "econ",
                "musc",
                "astr",
                "havc",
                "stat",
            ]
        )
    ):
        tool_calls_simulated.append(
            {"tool": "inspect_student_profile", "output": {"standing": standing, "major": major}}
        )

        # 1. Check if a specific course from catalog is being queried (e.g. "CSE 30", "when are the cse 30 sections...", "tell me about cse 101")
        prompt_norm = prompt_lower.replace("-", " ")
        known_codes = sorted(
            [str(code) for code in {c.get("code") for c in catalog if c.get("code")}],
            key=len,
            reverse=True,
        )
        queried_course_code = None
        for kcode in known_codes:
            kcode_lower = kcode.lower()
            kcode_no_space = kcode_lower.replace(" ", "")
            if re.search(r"\b" + re.escape(kcode_lower) + r"\b", prompt_norm) or re.search(
                r"\b" + re.escape(kcode_no_space) + r"\b", prompt_norm
            ):
                queried_course_code = kcode
                break

        if not queried_course_code:
            code_match = re.search(r"\b([A-Za-z]{2,5})\s*(\d{1,3}[A-Za-z]*)\b", prompt)
            if code_match:
                candidate_code = f"{code_match.group(1).upper()} {code_match.group(2).upper()}"
                queried_course_code = candidate_code

        is_list_all_query = any(
            phrase in prompt_lower
            for phrase in [
                "list all",
                "show all",
                "available courses",
                "all available",
                "all courses",
                "all classes",
                "what courses are available",
                "what is available",
                "courses offered",
                "courses available",
                "list courses",
                "browse catalog",
                "browse courses",
                "see all courses",
                "view all courses",
                "all of them",
                "list them",
                "show them",
                "all offerings",
                "list all of them",
                "show all of them",
            ]
        )

        if not queried_course_code and not is_list_all_query and history:
            for h in reversed(history[-4:]):
                c_txt = h.get("content", "")
                for kcode in known_codes:
                    kcode_lower = kcode.lower()
                    if re.search(r"\b" + re.escape(kcode_lower) + r"\b", c_txt.lower()):
                        queried_course_code = kcode
                        break
                if not queried_course_code:
                    code_match = re.search(r"\b([A-Za-z]{2,5})\s*(\d{1,3}[A-Za-z]*)\b", c_txt)
                    if code_match:
                        queried_course_code = (
                            f"{code_match.group(1).upper()} {code_match.group(2).upper()}"
                        )
                if queried_course_code:
                    break

        lead_greeting = f"Hello {name}! 🐌 " if is_greeting_word else ""

        if queried_course_code:
            matches_in_term = find_courses(query=queried_course_code, term=term)
            if matches_in_term:
                proposed_courses = [dict(c, pinned=False) for c in matches_in_term]
                tool_calls_simulated.append(
                    {
                        "tool": "search_course_catalog",
                        "args": {"query": queried_course_code, "term": term},
                        "output": [c["id"] for c in proposed_courses],
                    }
                )
                is_instructor_query = any(
                    w in prompt_lower
                    for w in [
                        "instructor",
                        "instructors",
                        "who teaches",
                        "who is teaching",
                        "professor",
                        "professors",
                        "faculty",
                    ]
                )
                if is_instructor_query:
                    instructor_lines = []
                    for c in proposed_courses:
                        sec_val = c.get("section")
                        if not sec_val:
                            cid = c.get("id", "")
                            sec_val = cid.split("-")[-1].upper() if "-" in cid else "01"
                        days_str = ", ".join(c.get("days", []))
                        instructor_lines.append(
                            f"- **Section {sec_val}** ({days_str} {c.get('startTime')} – {c.get('endTime')}): **{c.get('instructor', 'Staff')}**"
                        )
                    response = (
                        f"{lead_greeting}Here are the instructors for the **`{queried_course_code}`** lecture sections for **{term}**: 👨‍🏫\n\n"
                        + "\n".join(instructor_lines)
                        + "\n\nLet me know if you would like me to add one of these sections or check for time conflicts!"
                    )
                else:
                    offerings = []
                    for c in proposed_courses:
                        days_str = ", ".join(c.get("days", []))
                        sec_val = c.get("section")
                        if not sec_val:
                            cid = c.get("id", "")
                            sec_val = cid.split("-")[-1].upper() if "-" in cid else "01"
                        offerings.append(
                            f"- **`{c.get('code')}` - Section {sec_val} ({c.get('title')})**: {days_str} {c.get('startTime')}-{c.get('endTime')} ({c.get('credits')} credits) in {c.get('location')} (Instructor: {c.get('instructor')})"
                        )
                    response = (
                        f"{lead_greeting}Here are the active **`{queried_course_code}`** sections available for **{term}**: 📚\n\n"
                        f"### Matching Course Offerings:\n"
                        + "\n".join(offerings)
                        + "\n\nLet me know if you would like me to add one of these sections to your schedule!"
                    )
            else:
                matches_all_terms = find_courses(query=queried_course_code, term="")
                tool_calls_simulated.append(
                    {
                        "tool": "search_course_catalog",
                        "args": {"query": queried_course_code, "term": term},
                        "output": [],
                    }
                )
                if matches_all_terms:
                    other_offerings = []
                    for c in matches_all_terms:
                        days_str = ", ".join(c.get("days", []))
                        other_offerings.append(
                            f"- **`{c.get('code')}` ({c.get('title')})** in **{c.get('term')}**: {days_str} {c.get('startTime')}-{c.get('endTime')} ({c.get('credits')} credits) in {c.get('location')} (Instructor: {c.get('instructor')})"
                        )
                    alt_dept = queried_course_code.split()[0]
                    dept_alts = find_courses(department=alt_dept, term=term)
                    alt_lines = []
                    for ac in dept_alts[:2]:
                        days_str = ", ".join(ac.get("days", []))
                        alt_lines.append(
                            f"- **`{ac.get('code')}` ({ac.get('title')})**: {days_str} {ac.get('startTime')}-{ac.get('endTime')} in {ac.get('location')}"
                        )
                    alt_text = (
                        f"\n\n### Available {alt_dept} Alternatives for {term}:\n"
                        + "\n".join(alt_lines)
                        if alt_lines
                        else ""
                    )

                    response = (
                        f"**`{queried_course_code}`** is not currently scheduled for **{term}**. 🗓️\n\n"
                        f"### Scheduled Offerings in Other Quarters:\n"
                        + "\n".join(other_offerings)
                        + alt_text
                        + f"\n\nWould you like to plan ahead for another term, or add an available {term} course to your schedule?"
                    )
                else:
                    response = (
                        f"I couldn't find any scheduled offerings for **`{queried_course_code}`** in the active UCSC catalog. "
                        f"Would you like to browse available courses in {term} instead?"
                    )
        else:
            queried_dept = None
            for d in [
                "CSE",
                "MATH",
                "ECE",
                "FILM",
                "ART",
                "PHIL",
                "HIS",
                "ECON",
                "MUSC",
                "ASTR",
                "HAVC",
                "STAT",
            ]:
                if re.search(r"\b" + re.escape(d.lower()) + r"\b", prompt_lower):
                    queried_dept = d
                    break

            if not queried_dept and history:
                for h in reversed(history[-4:]):
                    c_txt = h.get("content", "")
                    for d in [
                        "CSE",
                        "MATH",
                        "ECE",
                        "FILM",
                        "ART",
                        "PHIL",
                        "HIS",
                        "ECON",
                        "MUSC",
                        "ASTR",
                        "HAVC",
                        "STAT",
                    ]:
                        if re.search(r"\b" + re.escape(d) + r"\b", c_txt, re.IGNORECASE):
                            queried_dept = d
                            break
                    if queried_dept:
                        break

            if is_list_all_query:
                term_courses = find_courses(department=queried_dept or "", term=term)
                proposed_courses = [dict(c, pinned=False) for c in term_courses]
                tool_args: Dict[str, Any] = {"term": term}
                if queried_dept:
                    tool_args["department"] = queried_dept
                tool_calls_simulated.append(
                    {
                        "tool": "search_course_catalog",
                        "args": tool_args,
                        "output": [c["id"] for c in proposed_courses],
                    }
                )
                offerings = []
                for c in proposed_courses:
                    days_str = ", ".join(c.get("days", []))
                    instructor_str = (
                        f" (Instructor: {c.get('instructor')})" if c.get("instructor") else ""
                    )
                    offerings.append(
                        f"- **`{c.get('code')}` ({c.get('title')})**: {days_str} {c.get('startTime')}-{c.get('endTime')} ({c.get('credits')} credits) in {c.get('location')}{instructor_str}"
                    )
                dept_label = f"**{queried_dept}** " if queried_dept else ""
                response = (
                    f"Here are all available {dept_label}courses for **{term}**: 📚\n\n"
                    f"### Active Course Offerings:\n"
                    + "\n".join(offerings)
                    + "\n\nLet me know which courses or sections you would like to incorporate into your schedule!"
                )
            elif queried_dept:
                dept_matches = find_courses(department=queried_dept, term=term)
                proposed_courses = [dict(c, pinned=False) for c in dept_matches]
                tool_calls_simulated.append(
                    {
                        "tool": "search_course_catalog",
                        "args": {"department": queried_dept, "term": term},
                        "output": [c["id"] for c in proposed_courses],
                    }
                )
                offerings = []
                for c in proposed_courses:
                    days_str = ", ".join(c.get("days", []))
                    sec_val = c.get("section")
                    if not sec_val:
                        cid = c.get("id", "")
                        sec_val = cid.split("-")[-1].upper() if "-" in cid else "01"
                    offerings.append(
                        f"- **`{c.get('code')}` - Section {sec_val} ({c.get('title')})**: {days_str} {c.get('startTime')}-{c.get('endTime')} ({c.get('credits')} credits) in {c.get('location')}"
                    )
                response = (
                    f"Here are the active **{queried_dept}** courses available for **{term}**: 📚\n\n"
                    f"### Matching Course Offerings:\n"
                    + "\n".join(offerings)
                    + "\n\nLet me know which ones you would like to incorporate into your schedule!"
                )
            else:
                recs = []
                for code in ["CSE 115A", "CSE 130", "CSE 101", "ART 10F", "PHIL 11"]:
                    matches = find_courses(query=code, term=term)
                    if matches:
                        c_copy = dict(matches[0])
                        c_copy["pinned"] = False
                        recs.append(c_copy)

                if not recs:
                    term_courses = find_courses(department="CSE", term=term) or find_courses(
                        term=term
                    )
                    for c in term_courses:
                        c_copy = dict(c)
                        c_copy["pinned"] = False
                        recs.append(c_copy)

                proposed_courses = recs

                tool_calls_simulated.append(
                    {
                        "tool": "search_course_catalog",
                        "args": {"department": "CSE", "term": term},
                        "output": [c["id"] for c in proposed_courses],
                    }
                )

                response = (
                    f"Here is Sammy's recommended plan for a **{standing}** in `{major}`: 📚\n\n"
                    f"### High-Priority Core Courses:\n"
                    f"1. **`CSE 101` (Algorithms & Abstract Data Types)** – Critical prerequisite gatekeeper for virtually all upper-division electives.\n"
                    f"2. **`CSE 115A` (Intro to Software Engineering)** – Hands-on team project course; excellent preparation for industry internships.\n"
                    f"3. **`CSE 130` (Principles of Computer Systems Design)** – Rigorous systems programming covering concurrency, virtual memory, and distributed primitives.\n\n"
                    f"💡 **Pro-Tip**: Avoid taking `CSE 101` and `CSE 130` in the exact same quarter unless you have a lighter third course, as both require heavy weekly programming assignments."
                )

    # Scenario 11: Calendar, schedule, conflicts, or breaks
    elif (
        "calendar" in prompt_lower
        or "schedule" in prompt_lower
        or "time" in prompt_lower
        or "break" in prompt_lower
        or "conflict" in prompt_lower
    ):
        tool_calls_simulated.append(
            {"tool": "inspect_calendar_schedule", "output": {"eventCount": len(schedule)}}
        )
        enrolled_titles = [
            f"`{e.get('title', 'Class')}`"
            for e in schedule
            if e.get("type") != "GOOGLE_CALENDAR_BUSY"
        ]
        busy_blocks = [e for e in schedule if e.get("type") == "GOOGLE_CALENDAR_BUSY"]

        busy_info = (
            f"You also have **{len(busy_blocks)} Google Calendar commitment(s)** (such as work shifts) mapped out."
            if busy_blocks
            else "No external calendar conflicts detected."
        )

        response = (
            f"I reviewed your current weekly schedule grid! 🗓️\n\n"
            f"- **Enrolled Classes:** {', '.join(enrolled_titles) if enrolled_titles else 'None yet'}.\n"
            f"- **External Commitments:** {busy_info}\n\n"
            f"Your current schedule maintains clean morning-to-afternoon spacing. Let me know if you would like me to find alternatives with later start times or dedicated study windows!"
        )

    # Default friendly conversational guidance
    else:
        response = (
            f"I hear you, {name}! 🐌 As your SlugAgent advisor for `{major}`, I can help you plan your courses, audit remaining GEs, resolve time conflicts, or adjust credit pacing.\n\n"
            f"To get the best recommendation, you can ask me to add or swap specific courses (like `replace MATH 21 with MATH 19B`), check prerequisites (like `path to CSE 130`), or tell me your target credits.\n\n"
            f"What specific classes or preferences would you like to look at?"
        )

    return {
        "response": response,
        "proposedCourses": proposed_courses,
        "toolCalls": tool_calls_simulated,
        "model": "mock-slug-advisor-v1",
    }
