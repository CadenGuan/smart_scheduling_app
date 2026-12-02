import json
import os
import re

from django.test import Client, TestCase

from agent.tools import (
    assess_drop_impact,
    explain_course_rationale,
    find_courses,
    find_prerequisite_path,
    get_inspection_tools,
    inspect_calendar_schedule,
    inspect_student_profile,
    query_degree_ge_requirements,
    search_course_catalog,
    set_tool_context,
    update_schedule_preferences,
)
from agent_api.prompt_builder import build_system_prompt, format_history_messages


class AgentApiTests(TestCase):
    def setUp(self):
        self.client = Client()

    def test_get_method_returns_405(self):
        response = self.client.get("/api/agent/process/")
        self.assertEqual(response.status_code, 405)
        data = response.json()
        self.assertFalse(data["success"])

    def test_empty_prompt_returns_400(self):
        response = self.client.post(
            "/api/agent/process/",
            data=json.dumps({"prompt": "   "}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)
        data = response.json()
        self.assertFalse(data["success"])
        self.assertIn("Prompt cannot be empty", data["error"])

    def test_malformed_json_returns_400(self):
        response = self.client.post(
            "/api/agent/process/", data="not-valid-json", content_type="application/json"
        )
        self.assertEqual(response.status_code, 400)
        data = response.json()
        self.assertFalse(data["success"])

    def test_valid_prompt_returns_slug_recommendation(self):
        payload = {
            "prompt": "What GE requirements do I have left?",
            "student": {
                "name": "Sammy Slug",
                "major": "Computer Science B.S.",
                "standing": "Junior",
            },
            "preferences": {
                "geStatus": {"remaining": ["CC", "ER"], "source": "UCSC"},
                "targetCredits": 15,
                "majorRequirementsTaken": ["CSE 12", "CSE 13S"],
            },
            "currentSchedule": [
                {
                    "id": "cse-115a",
                    "title": "CSE 115A: Intro to Software Engineering",
                    "days": ["Monday", "Wednesday", "Friday"],
                    "startTime": "09:00",
                    "endTime": "10:10",
                    "type": "MAJOR",
                }
            ],
            "history": [],
        }
        response = self.client.post(
            "/api/agent/process/", data=json.dumps(payload), content_type="application/json"
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data["success"])
        self.assertIn("response", data["data"])
        self.assertIn("CC", data["data"]["response"])
        self.assertIn("ER", data["data"]["response"])

    def test_prompt_builder_contains_all_constraints(self):
        student = {"name": "Sammy Slug", "major": "Computer Science B.S.", "standing": "Junior"}
        preferences = {
            "targetCredits": 19,
            "geStatus": {"remaining": ["TA", "PE"]},
            "majorRequirementsTaken": ["CSE 101"],
            "breaksPreference": [{"label": "Lunch", "startTime": "12:00", "endTime": "13:00"}],
            "preferredFreeDays": ["Friday"],
            "earliestStartTime": "09:00",
            "latestEndTime": "17:00",
            "maxBackToBackHours": 3,
        }
        schedule = [
            {"title": "CSE 115A", "days": ["Monday"], "startTime": "09:00", "endTime": "10:10"}
        ]

        prompt = build_system_prompt(student, preferences, schedule)
        self.assertIn("Sammy Slug", prompt)
        self.assertIn("Computer Science B.S.", prompt)
        self.assertNotIn("Minor:", prompt)
        self.assertIn("19", prompt)
        self.assertIn("TA, PE", prompt)
        self.assertIn("CSE 101", prompt)
        self.assertIn("CSE 115A", prompt)
        self.assertIn("Friday", prompt)
        self.assertIn("09:00", prompt)

    def test_inspection_and_dag_tools(self):
        student = {"name": "Sammy Slug", "major": "CS B.S.", "standing": "Senior"}
        preferences = {
            "geStatus": {"remaining": ["IM"]},
            "targetCredits": 15,
            "majorRequirementsTaken": ["CSE 13S", "CSE 16"],
        }
        schedule = [{"id": "math-21", "title": "MATH 21"}]

        set_tool_context(student, preferences, schedule)

        profile_json = json.loads(inspect_student_profile.invoke({}))
        self.assertEqual(profile_json["standing"], "Senior")
        self.assertNotIn("minor", profile_json)

        ge_json = json.loads(query_degree_ge_requirements.invoke({}))
        self.assertEqual(ge_json["remainingGEs"], ["IM"])

        sched_json = json.loads(inspect_calendar_schedule.invoke({}))
        self.assertEqual(sched_json["totalCount"], 1)

        rationale_json = json.loads(explain_course_rationale.invoke({"course_code": "CSE 101"}))
        self.assertEqual(rationale_json["course"], "CSE 101")
        self.assertIn("CS B.S.", rationale_json["targetMajor"])

        prereq_json = json.loads(find_prerequisite_path.invoke({"target_course": "CSE 101"}))
        self.assertEqual(prereq_json["target"], "CSE 101")

        drop_json = json.loads(assess_drop_impact.invoke({"course_code": "CSE 101"}))
        self.assertEqual(drop_json["course"], "CSE 101")
        self.assertTrue(drop_json["isGatekeeper"])
        self.assertGreaterEqual(drop_json["totalBlockedCount"], 7)

        pref_json = json.loads(update_schedule_preferences.invoke({"target_credits": 12}))
        self.assertEqual(pref_json["updates"]["targetCredits"], 12)

    def test_update_schedule_preferences_only_sends_requested_fields(self):
        # Changing free days alone must not reset credits (that would wipe the schedule)
        free_days = json.loads(
            update_schedule_preferences.invoke({"preferred_free_days": ["Friday"]})
        )
        self.assertEqual(free_days["updates"], {"preferredFreeDays": ["Friday"]})

        term = json.loads(update_schedule_preferences.invoke({"target_term": "Spring 2027"}))
        self.assertEqual(term["updates"], {"targetTerm": "Spring 2027"})
        self.assertEqual(term["status"], "PREFERENCES_UPDATED")

        empty = json.loads(update_schedule_preferences.invoke({}))
        self.assertEqual(empty["updates"], {})
        self.assertEqual(empty["status"], "NO_CHANGES")

    def test_history_presents_system_notices_as_app_context(self):
        formatted = format_history_messages(
            [
                {"sender": "USER", "content": "hi"},
                {
                    "sender": "SYSTEM",
                    "content": "Preferences updated: target term Winter 2027 → Spring 2027.",
                },
                {"sender": "AGENT", "content": "hello"},
            ]
        )
        self.assertEqual([m["role"] for m in formatted], ["user", "user", "assistant"])
        self.assertTrue(
            formatted[1]["content"].startswith("[App notice, not written by the student]")
        )
        self.assertIn("Spring 2027", formatted[1]["content"])

    def test_why_prompt_returns_rationale_explanation(self):
        payload = {
            "prompt": "Why do you recommend CSE 101?",
            "student": {
                "name": "Sammy Slug",
                "major": "Computer Science B.S.",
                "standing": "Junior",
            },
            "preferences": {"targetCredits": 15},
            "currentSchedule": [],
            "history": [],
        }
        response = self.client.post(
            "/api/agent/process/", data=json.dumps(payload), content_type="application/json"
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data["success"])
        response_text = data["data"]["response"]
        self.assertIn("CSE 101", response_text)
        self.assertIn("Prerequisite Unblocking", response_text)
        self.assertIn("Workload Balancing", response_text)

        tool_names = [tc["tool"] for tc in data["data"]["toolCalls"]]
        self.assertIn("explain_course_rationale", tool_names)

    def test_multiturn_recall_and_returning_user_greeting(self):
        # 1. Returning user greeting
        payload_greet = {
            "prompt": "Hello!",
            "student": {
                "name": "Sammy Slug",
                "major": "Computer Science B.S.",
                "standing": "Junior",
            },
            "preferences": {"targetCredits": 15},
            "currentSchedule": [],
            "history": [
                {"sender": "USER", "content": "Hi"},
                {"sender": "AGENT", "content": "Hello Sammy!"},
            ],
        }
        res_greet = self.client.post(
            "/api/agent/process/", data=json.dumps(payload_greet), content_type="application/json"
        )
        self.assertEqual(res_greet.status_code, 200)
        self.assertIn("Welcome back, Sammy Slug", res_greet.json()["data"]["response"])

        # 2. Multi-turn follow-up
        payload_followup = {
            "prompt": "Can you tell me more about that?",
            "student": {
                "name": "Sammy Slug",
                "major": "Computer Science B.S.",
                "standing": "Junior",
            },
            "preferences": {"targetCredits": 15},
            "currentSchedule": [],
            "history": [
                {"sender": "USER", "content": "What GE requirements should I take?"},
                {"sender": "AGENT", "content": "I recommend taking a GE like PHIL 9 or ART 10F."},
            ],
        }
        res_followup = self.client.post(
            "/api/agent/process/",
            data=json.dumps(payload_followup),
            content_type="application/json",
        )
        self.assertEqual(res_followup.status_code, 200)
        self.assertIn("Continuing from what we discussed", res_followup.json()["data"]["response"])
        self.assertIn("General Education", res_followup.json()["data"]["response"])

    def test_prerequisite_path_query(self):
        payload = {
            "prompt": "What is the prerequisite path to take CSE 130?",
            "student": {
                "name": "Sammy Slug",
                "major": "Computer Science B.S.",
                "standing": "Junior",
            },
            "preferences": {"targetCredits": 15, "majorRequirementsTaken": ["CSE 20", "CSE 30"]},
            "currentSchedule": [],
            "history": [],
        }
        res = self.client.post(
            "/api/agent/process/", data=json.dumps(payload), content_type="application/json"
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertTrue(data["success"])
        self.assertIn("CSE 130", data["data"]["response"])
        self.assertIn("Prerequisite Path", data["data"]["response"])
        tool_names = [tc["tool"] for tc in data["data"]["toolCalls"]]
        self.assertIn("find_prerequisite_path", tool_names)

    def test_drop_course_impact_query(self):
        payload = {
            "prompt": "What happens if I drop CSE 101?",
            "student": {
                "name": "Sammy Slug",
                "major": "Computer Science B.S.",
                "standing": "Junior",
            },
            "preferences": {"targetCredits": 15},
            "currentSchedule": [],
            "history": [],
        }
        res = self.client.post(
            "/api/agent/process/", data=json.dumps(payload), content_type="application/json"
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertTrue(data["success"])
        self.assertIn("downstream degree audit", data["data"]["response"])
        self.assertIn("Critical Gatekeeper Warning", data["data"]["response"])
        tool_names = [tc["tool"] for tc in data["data"]["toolCalls"]]
        self.assertIn("assess_drop_impact", tool_names)

    def test_workload_burnout_query_triggers_preference_update(self):
        payload = {
            "prompt": "This schedule is too much for me, can you lighten my load?",
            "student": {
                "name": "Sammy Slug",
                "major": "Computer Science B.S.",
                "standing": "Junior",
            },
            "preferences": {"targetCredits": 15},
            "currentSchedule": [],
            "history": [],
        }
        res = self.client.post(
            "/api/agent/process/", data=json.dumps(payload), content_type="application/json"
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertTrue(data["success"])
        self.assertIn("adjusted your target credit preference", data["data"]["response"])
        tool_names = [tc["tool"] for tc in data["data"]["toolCalls"]]
        self.assertIn("update_schedule_preferences", tool_names)
        self.assertEqual(data["data"]["toolCalls"][0]["output"]["updates"]["targetCredits"], 12)

    def test_conversational_credit_change_triggers_preference_update(self):
        payload = {
            "prompt": "Please change my target credits to 12",
            "student": {
                "name": "Sammy Slug",
                "major": "Computer Science B.S.",
                "standing": "Junior",
            },
            "preferences": {"targetCredits": 15},
            "currentSchedule": [],
            "history": [],
        }
        res = self.client.post(
            "/api/agent/process/", data=json.dumps(payload), content_type="application/json"
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertTrue(data["success"])
        self.assertIn(
            "updated your scheduling preferences to target **12 credits**", data["data"]["response"]
        )
        tool_names = [tc["tool"] for tc in data["data"]["toolCalls"]]
        self.assertIn("update_schedule_preferences", tool_names)
        self.assertEqual(data["data"]["toolCalls"][0]["output"]["updates"]["targetCredits"], 12)

    def test_export_calendar_query(self):
        payload = {
            "prompt": "How do I export my schedule to Google Calendar?",
            "student": {
                "name": "Sammy Slug",
                "major": "Computer Science B.S.",
                "standing": "Junior",
            },
            "preferences": {"targetCredits": 15},
            "currentSchedule": [],
            "history": [],
        }
        res = self.client.post(
            "/api/agent/process/", data=json.dumps(payload), content_type="application/json"
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertTrue(data["success"])
        self.assertIn("Export .ics", data["data"]["response"])
        self.assertIn("RFC 5545", data["data"]["response"])

    def test_conference_deadlines_query(self):
        payload = {
            "prompt": "What research conference deadlines should I look out for?",
            "student": {
                "name": "Sammy Slug",
                "major": "Computer Science B.S.",
                "standing": "Junior",
            },
            "preferences": {"targetCredits": 15},
            "currentSchedule": [],
            "history": [],
        }
        res = self.client.post(
            "/api/agent/process/", data=json.dumps(payload), content_type="application/json"
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertTrue(data["success"])
        self.assertIn("conference and undergraduate research deadlines", data["data"]["response"])
        self.assertIn("UCSC Undergraduate Research Symposium", data["data"]["response"])
        self.assertIn("ICSE Student Research Competition", data["data"]["response"])
        tool_names = [tc["tool"] for tc in data["data"]["toolCalls"]]
        self.assertIn("query_conference_deadlines", tool_names)

    def test_search_course_catalog_tool_filters_and_attributes(self):
        # 1. Verify registered in get_inspection_tools
        tool_names = [t.name for t in get_inspection_tools()]
        self.assertIn("search_course_catalog", tool_names)

        # 2. Query specific course by code/keyword
        raw = search_course_catalog.invoke({"query": "CSE 130", "term": "Winter 2027"})
        courses = json.loads(raw)
        self.assertGreaterEqual(len(courses), 1)
        cse130 = courses[0]
        self.assertEqual(cse130["code"], "CSE 130")
        self.assertEqual(cse130["term"], "Winter 2027")

        # Verify all CalendarEvent attributes are present
        required_attrs = [
            "id",
            "title",
            "type",
            "days",
            "startTime",
            "endTime",
            "credits",
            "term",
            "instructor",
            "location",
            "color",
        ]
        for attr in required_attrs:
            self.assertIn(attr, cse130, f"Missing required CalendarEvent attribute: {attr}")

        self.assertIsInstance(cse130["days"], list)
        self.assertGreaterEqual(len(cse130["days"]), 1)
        self.assertTrue(re.match(r"^\d{2}:\d{2}$", cse130["startTime"]))
        self.assertTrue(re.match(r"^\d{2}:\d{2}$", cse130["endTime"]))
        self.assertIsInstance(cse130["credits"], (int, float))

        # 3. Query by department
        math_raw = search_course_catalog.invoke({"department": "MATH", "term": "Winter 2027"})
        math_courses = json.loads(math_raw)
        self.assertGreaterEqual(len(math_courses), 1)
        for mc in math_courses:
            self.assertTrue(mc["department"] == "MATH" or mc["code"].startswith("MATH"))

        # 4. Query by GE type against active academic_catalog.db
        ge_raw = search_course_catalog.invoke({"ge_type": "CC", "term": "Winter 2027"})
        ge_courses = json.loads(ge_raw)
        self.assertGreaterEqual(len(ge_courses), 1)
        self.assertTrue("CC" in ge_courses[0]["ge"] or ge_courses[0]["ge"] == "CC")

        # 4b. ER search must return real catalog ER courses (never stale mock HIS 10A)
        er_raw = search_course_catalog.invoke({"ge_type": "ER", "term": "Winter 2027"})
        er_courses = json.loads(er_raw)
        self.assertGreaterEqual(len(er_courses), 1)
        self.assertTrue(all("ER" in str(c.get("ge", "")) for c in er_courses))
        self.assertFalse(any(c["code"] == "HIS 10A" for c in er_courses))

        # 5. Non-existent course query returns empty list
        empty_raw = search_course_catalog.invoke({"query": "NONEXISTENT999"})
        empty_courses = json.loads(empty_raw)
        self.assertEqual(empty_courses, [])

    def test_process_query_course_recommendations_dual_output(self):
        payload = {
            "prompt": "Recommend a 15-unit schedule for Winter 2027",
            "student": {
                "name": "Sammy Slug",
                "major": "Computer Science B.S.",
                "standing": "Junior",
            },
            "preferences": {"targetCredits": 15},
            "currentSchedule": [],
            "history": [],
        }
        res = self.client.post(
            "/api/agent/process/", data=json.dumps(payload), content_type="application/json"
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertTrue(data["success"])

        # Verify dual-output format: response string and proposedCourses list
        self.assertIn("response", data["data"])
        self.assertIn("proposedCourses", data["data"])
        self.assertIn("toolCalls", data["data"])

        proposed = data["data"]["proposedCourses"]
        self.assertIsInstance(proposed, list)
        self.assertGreaterEqual(len(proposed), 3)

        # Verify each candidate satisfies CalendarEvent attributes
        for course in proposed:
            self.assertIn("id", course)
            self.assertIn("title", course)
            self.assertIn("type", course)
            self.assertIn("days", course)
            self.assertIn("startTime", course)
            self.assertIn("endTime", course)
            self.assertIn("credits", course)
            self.assertIn("color", course)
            self.assertIn("pinned", course)
            self.assertFalse(course["pinned"])

        # Verify toolCalls includes search_course_catalog
        tool_names = [tc["tool"] for tc in data["data"]["toolCalls"]]
        self.assertIn("search_course_catalog", tool_names)

    def test_process_query_pins_explicitly_requested_course(self):
        payload = {
            "prompt": "I want CSE 130 on my schedule",
            "student": {
                "name": "Sammy Slug",
                "major": "Computer Science B.S.",
                "standing": "Junior",
            },
            "preferences": {"targetCredits": 15},
            "currentSchedule": [],
            "history": [],
        }
        res = self.client.post(
            "/api/agent/process/", data=json.dumps(payload), content_type="application/json"
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertTrue(data["success"])

        proposed = data["data"]["proposedCourses"]
        self.assertGreaterEqual(len(proposed), 1)

        # Find CSE 130 and verify it is pinned
        cse130 = next((c for c in proposed if c.get("code") == "CSE 130"), None)
        self.assertIsNotNone(cse130, "CSE 130 was not found in proposedCourses")
        self.assertTrue(cse130["pinned"])

        # Other complementary courses should not be pinned
        unpinned = [c for c in proposed if c.get("code") != "CSE 130"]
        for uc in unpinned:
            self.assertFalse(uc["pinned"])

    def test_process_query_pins_course_with_add_command(self):
        payload = {
            "prompt": "Please add CSE 115A to my schedule",
            "student": {
                "name": "Sammy Slug",
                "major": "Computer Science B.S.",
                "standing": "Junior",
            },
            "preferences": {"targetCredits": 15},
            "currentSchedule": [],
            "history": [],
        }
        res = self.client.post(
            "/api/agent/process/", data=json.dumps(payload), content_type="application/json"
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertTrue(data["success"])

        proposed = data["data"]["proposedCourses"]
        cse115a = next((c for c in proposed if c.get("code") == "CSE 115A"), None)
        self.assertIsNotNone(cse115a, "CSE 115A was not found in proposedCourses")
        self.assertTrue(cse115a["pinned"])

    def test_process_query_ge_requirements_proposes_ge_courses(self):
        payload = {
            "prompt": "What GE requirements do I have left?",
            "student": {
                "name": "Sammy Slug",
                "major": "Computer Science B.S.",
                "standing": "Junior",
            },
            "preferences": {
                "geStatus": {"remaining": ["CC", "ER"], "source": "UCSC"},
                "targetCredits": 15,
            },
            "currentSchedule": [],
            "history": [],
        }
        res = self.client.post(
            "/api/agent/process/", data=json.dumps(payload), content_type="application/json"
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertTrue(data["success"])

        proposed = data["data"]["proposedCourses"]
        self.assertGreaterEqual(len(proposed), 2)

        # Should propose courses matching CC (PHIL 11) and ER (HIS 10A)
        proposed_codes = [c.get("code") for c in proposed]
        self.assertIn("PHIL 11", proposed_codes)
        self.assertIn("HIS 10A", proposed_codes)

    def test_replace_course_query(self):
        payload = {
            "prompt": "replace math 21 with Math 19b",
            "student": {
                "name": "Sammy Slug",
                "major": "Computer Science B.S.",
                "standing": "Junior",
            },
            "preferences": {"targetCredits": 15},
            "currentSchedule": [],
            "history": [],
        }
        res = self.client.post(
            "/api/agent/process/", data=json.dumps(payload), content_type="application/json"
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertTrue(data["success"])
        self.assertIn("replaced `MATH 21` with `MATH 19B`", data["data"]["response"])
        proposed = data["data"]["proposedCourses"]
        math19b = next((c for c in proposed if c.get("code") == "MATH 19B"), None)
        self.assertIsNotNone(math19b)
        self.assertTrue(math19b.get("pinned"))
        self.assertFalse(any(c.get("code") == "MATH 21" for c in proposed))

    def test_replace_bare_numbers_query(self):
        payload = {
            "prompt": "replace 19b with 23A",
            "student": {
                "name": "Sammy Slug",
                "major": "Computer Science B.S.",
                "standing": "Junior",
            },
            "preferences": {"targetCredits": 15},
            "currentSchedule": [],
            "history": [],
        }
        res = self.client.post(
            "/api/agent/process/", data=json.dumps(payload), content_type="application/json"
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertTrue(data["success"])
        self.assertIn("replaced `MATH 19B` with `MATH 23A`", data["data"]["response"])
        proposed = data["data"]["proposedCourses"]
        math23a = next((c for c in proposed if c.get("code") == "MATH 23A"), None)
        self.assertIsNotNone(math23a)
        self.assertTrue(math23a.get("pinned"))

    def test_greeting_query(self):
        payload = {
            "prompt": "hello",
            "student": {
                "name": "Sammy Slug",
                "major": "Computer Science B.S.",
                "standing": "Junior",
            },
            "preferences": {"targetCredits": 15},
            "currentSchedule": [],
            "history": [],
        }
        res = self.client.post(
            "/api/agent/process/", data=json.dumps(payload), content_type="application/json"
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertTrue(data["success"])
        self.assertIn("SlugAgent Scheduling Advisor", data["data"]["response"])
        self.assertIn("replace MATH 21 with MATH 19B", data["data"]["response"])

    def test_multi_quarter_catalog_availability(self):
        terms = ["Fall 2026", "Winter 2027", "Spring 2027", "Summer 2027"]
        for t in terms:
            courses = find_courses(term=t)
            self.assertGreaterEqual(len(courses), 4, f"Expected at least 4 courses for {t}")
            for c in courses:
                self.assertEqual(c["term"], t)

    def test_agent_respects_target_term_preference(self):
        payload = {
            "prompt": "Recommend core classes for next quarter",
            "student": {
                "name": "Sammy Slug",
                "major": "Computer Science B.S.",
                "standing": "Junior",
            },
            "preferences": {"targetTerm": "Spring 2027", "targetCredits": 15},
            "currentSchedule": [],
            "history": [],
        }
        res = self.client.post(
            "/api/agent/process/", data=json.dumps(payload), content_type="application/json"
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertTrue(data["success"])
        proposed = data["data"]["proposedCourses"]
        self.assertGreaterEqual(len(proposed), 1)
        for c in proposed:
            self.assertEqual(c["term"], "Spring 2027")

    def test_dev_mode_honest_unavailable_message_without_api_key(self):
        import os

        from agent.agent import run_agent

        old_mock = os.environ.get("USE_MOCK_AGENT")
        old_gemini = os.environ.get("GEMINI_API_KEY")
        old_google = os.environ.get("GOOGLE_API_KEY")
        try:
            os.environ["USE_MOCK_AGENT"] = "false"
            if "GEMINI_API_KEY" in os.environ:
                del os.environ["GEMINI_API_KEY"]
            if "GOOGLE_API_KEY" in os.environ:
                del os.environ["GOOGLE_API_KEY"]

            result = run_agent(
                prompt="hello",
                student={"name": "Sammy"},
                preferences={"targetCredits": 15},
                schedule=[],
                history=[],
            )
            self.assertIn("SlugAgent", result["response"])
            self.assertEqual(result["model"], "mock-slug-advisor-v1")
        finally:
            if old_mock is not None:
                os.environ["USE_MOCK_AGENT"] = old_mock
            else:
                os.environ["USE_MOCK_AGENT"] = "true"
            if old_gemini is not None:
                os.environ["GEMINI_API_KEY"] = old_gemini
            if old_google is not None:
                os.environ["GOOGLE_API_KEY"] = old_google

    def test_query_specific_course_cse30_sections_winter_quarter(self):
        payload = {
            "prompt": "when are the cse 30 sections this upcoming winter quarter",
            "student": {
                "name": "Sammy Slug",
                "major": "Computer Science B.S.",
                "standing": "Junior",
            },
            "preferences": {
                "targetTerm": "Winter 2027",
                "targetCredits": 15,
            },
            "currentSchedule": [],
            "history": [],
        }
        res = self.client.post(
            "/api/agent/process/", data=json.dumps(payload), content_type="application/json"
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertTrue(data["success"])
        response_text = data["data"]["response"]
        # Must NOT confuse "quarter" with "ART" department
        self.assertNotIn("active **ART** courses", response_text)
        self.assertNotIn("ART 10F", response_text)
        # Must accurately describe CSE 30 status and Winter 2027 offering
        self.assertIn("CSE 30", response_text)
        self.assertIn("Winter 2027", response_text)
        self.assertTrue(
            any(
                instr in response_text
                for instr in ["Munishkina", "Paranjape", "Yue", "Luca de Alfaro"]
            )
        )

    def test_list_all_available_winter_courses(self):
        payload = {
            "prompt": "list all available winter 2027 courses",
            "student": {
                "name": "Sammy Slug",
                "major": "Computer Science B.S.",
                "standing": "Junior",
            },
            "preferences": {
                "targetTerm": "Winter 2027",
                "targetCredits": 15,
            },
            "currentSchedule": [],
            "history": [],
        }
        res = self.client.post(
            "/api/agent/process/", data=json.dumps(payload), content_type="application/json"
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertTrue(data["success"])
        response_text = data["data"]["response"]
        self.assertIn("Here are all available", response_text)
        self.assertIn("CSE 30", response_text)
        self.assertIn("CSE 101", response_text)
        self.assertIn("CSE 115A", response_text)
        self.assertIn("CSE 130", response_text)
        self.assertNotIn(
            "Sammy's recommended plan for a **Junior** in `Computer Science B.S.`", response_text
        )

    def test_query_standalone_cse30_no_default_fallback(self):
        payload = {
            "prompt": "cse 30",
            "student": {
                "name": "Sammy Slug",
                "major": "Computer Science B.S.",
                "standing": "Junior",
            },
            "preferences": {
                "targetTerm": "Winter 2027",
                "targetCredits": 15,
            },
            "currentSchedule": [],
            "history": [],
        }
        res = self.client.post(
            "/api/agent/process/", data=json.dumps(payload), content_type="application/json"
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertTrue(data["success"])
        response_text = data["data"]["response"]
        # Must address CSE 30 directly instead of falling back to default plan
        self.assertIn("CSE 30", response_text)
        self.assertNotIn(
            "Sammy's recommended plan for a **Junior** in `Computer Science B.S.`", response_text
        )

    def test_query_specific_course_cse101_sections_in_term(self):
        payload = {
            "prompt": "when are the cse 101 sections this upcoming winter quarter",
            "student": {
                "name": "Sammy Slug",
                "major": "Computer Science B.S.",
                "standing": "Junior",
            },
            "preferences": {
                "targetTerm": "Winter 2027",
                "targetCredits": 15,
            },
            "currentSchedule": [],
            "history": [],
        }
        res = self.client.post(
            "/api/agent/process/", data=json.dumps(payload), content_type="application/json"
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertTrue(data["success"])
        response_text = data["data"]["response"]
        self.assertIn("CSE 101", response_text)
        self.assertIn("Harrison", response_text)
        self.assertIn("Montazeri", response_text)

    def test_query_greeting_combined_with_course_question(self):
        payload = {
            "prompt": "hi what cse 30 courses are offerred this winter",
            "student": {
                "name": "Caden Guan",
                "major": "Computer Science B.S.",
                "standing": "Junior",
            },
            "preferences": {
                "targetTerm": "Winter 2027",
                "targetCredits": 15,
            },
            "currentSchedule": [],
            "history": [
                {"sender": "USER", "content": "hello"},
                {"sender": "AGENT", "content": "Welcome back!"},
            ],
        }
        res = self.client.post(
            "/api/agent/process/", data=json.dumps(payload), content_type="application/json"
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertTrue(data["success"])
        response_text = data["data"]["response"]
        self.assertIn("CSE 30", response_text)
        self.assertTrue(
            any(
                instr in response_text
                for instr in ["Munishkina", "Paranjape", "Yue", "Luca de Alfaro"]
            )
        )
        self.assertNotIn(
            "What would you like to check or adjust in your schedule today?", response_text
        )

    def test_query_list_all_of_them_with_department_in_history(self):
        payload = {
            "prompt": "list all of them",
            "student": {
                "name": "Caden Guan",
                "major": "Computer Science B.S.",
                "standing": "Junior",
            },
            "preferences": {
                "targetTerm": "Winter 2027",
                "targetCredits": 15,
            },
            "currentSchedule": [],
            "history": [
                {"sender": "USER", "content": "hi what cse 30 courses are offerred this winter"},
                {"sender": "AGENT", "content": "Here are the active CSE 30 sections..."},
            ],
        }
        res = self.client.post(
            "/api/agent/process/", data=json.dumps(payload), content_type="application/json"
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertTrue(data["success"])
        response_text = data["data"]["response"]
        self.assertIn("CSE", response_text)
        self.assertIn("CSE 101", response_text)
        self.assertIn("CSE 30", response_text)

    def test_query_what_cse30_sections_are_there_only_returns_cse30(self):
        payload = {
            "prompt": "What cse 30 sections are there",
            "student": {
                "name": "Caden Guan",
                "major": "Computer Science B.S.",
                "standing": "Junior",
            },
            "preferences": {"targetTerm": "Winter 2027", "targetCredits": 15},
            "currentSchedule": [],
            "history": [],
        }
        res = self.client.post(
            "/api/agent/process/", data=json.dumps(payload), content_type="application/json"
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertTrue(data["success"])
        response_text = data["data"]["response"]
        proposed = data["data"]["proposedCourses"]

        # All proposed courses must be CSE 30, not AM 160 or CMPM 120
        self.assertGreaterEqual(len(proposed), 1)
        for c in proposed:
            self.assertEqual(c["code"], "CSE 30")

        self.assertIn("Section 01", response_text)
        self.assertNotIn("AM 160", response_text)
        self.assertNotIn("CMPM 120", response_text)
        self.assertNotIn("CSE 107", response_text)

    def test_query_prereqs_for_cse40_does_not_pin_and_answers_prereqs(self):
        payload = {
            "prompt": "what are the prereqs for cse 40",
            "student": {
                "name": "Caden Guan",
                "major": "Computer Science B.S.",
                "standing": "Junior",
            },
            "preferences": {"targetTerm": "Winter 2027", "targetCredits": 15},
            "currentSchedule": [],
            "history": [],
        }
        res = self.client.post(
            "/api/agent/process/", data=json.dumps(payload), content_type="application/json"
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertTrue(data["success"])
        response_text = data["data"]["response"]
        proposed = data["data"]["proposedCourses"]

        # Prereq inquiry must not propose or pin CSE 40
        self.assertEqual(len(proposed), 0)
        self.assertNotIn("pinned it as requested", response_text)
        self.assertIn("CSE 40", response_text)
        self.assertTrue("CSE 30" in response_text or "MATH 19B" in response_text)

    def test_sanitize_infeasible_response_preserves_diagnostic_explanations(self):
        from agent.agent import _sanitize_infeasible_response

        # Honest diagnostic answer is preserved (never wiped out by generic banner)
        diag = "You are missing `CSE 30` to unlock `CSE 101`."
        out_diag = _sanitize_infeasible_response(
            diag, ["Missing prerequisite(s) for CSE 101: CSE 30."]
        )
        self.assertIn("missing `CSE 30`", out_diag)
        self.assertIn("left unchanged", out_diag)
        self.assertNotIn("Unable to update your schedule", out_diag)

        # Hallucinated success claims are replaced with the constraint failure banner
        hallucinated = "Here is your finalized, conflict-free schedule with CSE 101!"
        out_blocked = _sanitize_infeasible_response(
            hallucinated, ["Missing prerequisite(s) for CSE 101: CSE 30."]
        )
        self.assertIn("Unable to update your schedule due to constraints", out_blocked)
        self.assertIn("Missing prerequisite(s) for CSE 101: CSE 30", out_blocked)
        self.assertNotIn("finalized", out_blocked)

        # False replacement claim ("I have replaced ... Your calendar has been updated successfully")
        # is also caught by _FALSE_SCHEDULE_SUCCESS_RE
        from agent.agent import _FALSE_SCHEDULE_SUCCESS_RE

        self.assertIsNotNone(
            _FALSE_SCHEDULE_SUCCESS_RE.search(
                "I have replaced EART 10 with HIS 80X. Your calendar has been updated successfully."
            )
        )

    def test_update_preferences_locked_courses_add_replace_and_prompt(self):
        import agent.schedule_solver as solver_mod
        from agent.tools import (
            get_inspection_tools,
            set_tool_context,
            solve_schedule_tool,
            update_preferences,
        )
        from agent_api.prompt_builder import build_system_prompt

        tool_names = [t.name for t in get_inspection_tools()]
        self.assertIn("update_preferences", tool_names)
        self.assertIn("solve_schedule_tool", tool_names)
        self.assertNotIn("create_class_event", tool_names)
        self.assertNotIn("delete_class_event", tool_names)

        prefs: dict[str, object] = {
            "targetTerm": "Winter 2027",
            "targetCredits": 15,
            "lockedCourses": [],
            "sessionExcludedCourses": ["EART 10"],
            "excludedCourses": ["AM 10"],
        }
        set_tool_context(
            {
                "name": "Caden",
                "major": "Computer Science B.S.",
                "standing": "Junior",
            },
            prefs,
            [],
        )

        # Rule 2: Lock CSE 30
        add_res = json.loads(update_preferences.invoke({"add_locked_courses": ["cse 30"]}))
        self.assertEqual(add_res["status"], "PREFERENCES_UPDATED")
        self.assertEqual(add_res["updates"]["lockedCourses"], ["CSE 30"])
        self.assertEqual(prefs["lockedCourses"], ["CSE 30"])

        # Rule 1: Replace CSE 30 with CSE 40
        rep_res = json.loads(
            update_preferences.invoke(
                {"remove_locked_courses": ["CSE 30"], "add_locked_courses": ["CSE 40"]}
            )
        )
        self.assertEqual(rep_res["updates"]["lockedCourses"], ["CSE 40"])
        self.assertEqual(prefs["lockedCourses"], ["CSE 40"])

        # solve_schedule_tool passes prefs["lockedCourses"] and merged exclusions to solve_schedule
        captured: dict[str, object] = {}

        def _fake_solve_schedule(**kwargs):
            captured.update(kwargs)
            return {"status": "OPTIMAL", "proposedCourses": [], "totalCredits": 0, "reason": None}

        orig_solve = solver_mod.solve_schedule
        solver_mod.solve_schedule = _fake_solve_schedule
        try:
            solve_schedule_tool.invoke({"required_courses": ["MATH 19B"]})
        finally:
            solver_mod.solve_schedule = orig_solve
            set_tool_context({}, {}, [])

        self.assertEqual(
            captured["chat_context"]["requiredCourses"],
            ["CSE 40", "MATH 19B"],
        )
        self.assertEqual(
            captured["chat_context"]["excludedCourses"],
            ["EART 10", "AM 10"],
        )

        # Golden system prompt includes mandatory rules, phrase mappings, and all 3 Desired State lists
        prompt_text = build_system_prompt(
            student={"name": "Caden", "major": "Computer Science B.S.", "standing": "Junior"},
            preferences={
                "targetCredits": 15,
                "lockedCourses": ["CSE 40"],
                "sessionExcludedCourses": ["CSE 30"],
                "excludedCourses": ["AM 10"],
            },
            current_schedule=[],
        )
        self.assertIn("update_preferences", prompt_text)
        self.assertIn("solve_schedule_tool", prompt_text)
        self.assertIn("CONCURRENT ENROLLMENT (THE LAB RULE)", prompt_text)
        self.assertIn("exceeds your 15-credit limit", prompt_text)
        self.assertIn("**Locked Courses (Mandatory for Solver):** CSE 40", prompt_text)
        self.assertIn("**Session Excluded Courses (Temporary):** CSE 30", prompt_text)
        self.assertIn("**Permanent Excluded Courses (Never Take):** AM 10", prompt_text)
        self.assertIn("clear_session_excluded_courses=True", prompt_text)
        self.assertIn("clear_locked_courses=True", prompt_text)
        self.assertIn("clearedSessionExcludedCourses", prompt_text)
        self.assertIn("add_excluded_courses", prompt_text)

    def test_update_preferences_exclusions_reconciliation_and_resets(self):
        from agent.tools import set_tool_context, update_preferences

        prefs: dict[str, object] = {
            "targetTerm": "Winter 2027",
            "targetCredits": 15,
            "lockedCourses": ["CSE 30"],
            "sessionExcludedCourses": [],
            "excludedCourses": [],
        }
        set_tool_context(
            {"name": "Caden", "major": "Computer Science B.S.", "standing": "Junior"},
            prefs,
            [],
        )
        try:
            # Replace CSE 30 with CSE 100 -> removes CSE 30 from lockedCourses, adds to sessionExcludedCourses
            res_rep = json.loads(
                update_preferences.invoke(
                    {
                        "add_session_excluded_courses": ["cse  30"],
                        "add_locked_courses": ["cse100"],
                    }
                )
            )
            self.assertEqual(res_rep["updates"]["lockedCourses"], ["CSE 100"])
            self.assertEqual(res_rep["updates"]["sessionExcludedCourses"], ["CSE 30"])

            # Permanently excluding CSE 100 removes it from lockedCourses and moves to excludedCourses
            res_perm = json.loads(update_preferences.invoke({"add_excluded_courses": ["CSE 100"]}))
            self.assertEqual(res_perm["updates"]["lockedCourses"], [])
            self.assertEqual(res_perm["updates"]["excludedCourses"], ["CSE 100"])

            # Latest-intent wins: locking CSE 30 & CSE 100 removes them from both exclusion lists
            res_relock = json.loads(
                update_preferences.invoke({"add_locked_courses": ["CSE 30", "CSE 100"]})
            )
            self.assertEqual(res_relock["updates"]["lockedCourses"], ["CSE 30", "CSE 100"])
            self.assertEqual(res_relock["updates"]["sessionExcludedCourses"], [])
            self.assertEqual(res_relock["updates"]["excludedCourses"], [])

            # Session exclusion add/remove + clear returns clearedSessionExcludedCourses & retains lockedCourses
            update_preferences.invoke({"add_session_excluded_courses": ["EART 10", "MATH 19B"]})
            res_rem_sess = json.loads(
                update_preferences.invoke({"remove_session_excluded_courses": ["MATH 19B"]})
            )
            self.assertEqual(res_rem_sess["updates"]["sessionExcludedCourses"], ["EART 10"])

            res_clear_sess = json.loads(
                update_preferences.invoke({"clear_session_excluded_courses": True})
            )
            self.assertEqual(res_clear_sess["updates"]["sessionExcludedCourses"], [])
            self.assertEqual(res_clear_sess["clearedSessionExcludedCourses"], ["EART 10"])
            self.assertEqual(prefs["lockedCourses"], ["CSE 30", "CSE 100"])

            # Permanent exclusion remove & explicit clear_locked_courses
            update_preferences.invoke({"add_excluded_courses": ["HIS 10A"]})
            res_clear_locks = json.loads(update_preferences.invoke({"clear_locked_courses": True}))
            self.assertEqual(res_clear_locks["updates"]["lockedCourses"], [])
            self.assertEqual(prefs["excludedCourses"], ["HIS 10A"])

            res_rem_perm = json.loads(
                update_preferences.invoke({"remove_excluded_courses": ["HIS 10A"]})
            )
            self.assertEqual(res_rem_perm["updates"]["excludedCourses"], [])
        finally:
            set_tool_context({}, {}, [])

    def test_sync_requested_locked_courses_is_additive_and_respects_exclusions(self):
        from agent.agent import _sync_requested_locked_courses
        from agent.tools import set_tool_context

        prefs: dict[str, object] = {
            "targetTerm": "Winter 2027",
            "targetCredits": 15,
            "lockedCourses": ["CSE 101"],
            "sessionExcludedCourses": ["CSE 30"],
            "excludedCourses": [],
        }
        set_tool_context(
            {"name": "Caden", "major": "Computer Science B.S.", "standing": "Junior"},
            prefs,
            [],
        )
        try:
            # Simulates live turn where LLM called solve_schedule_tool(required_courses=["CSE 107"])
            # for "I want to take CSE 107 too" without calling update_preferences first.
            tool_calls = [
                {
                    "tool": "solve_schedule_tool",
                    "args": {"required_courses": ["CSE 107"]},
                    "output": json.dumps(
                        {
                            "status": "OPTIMAL",
                            "proposedCourses": [{"id": "cse-107-01", "code": "CSE 107"}],
                            "totalCredits": 10,
                            "reason": None,
                        }
                    ),
                }
            ]
            _sync_requested_locked_courses(
                prompt="I want to take CSE 107 too",
                preferences=prefs,
                tool_calls_executed=tool_calls,
            )
            self.assertEqual(prefs["lockedCourses"], ["CSE 101", "CSE 107"])
            self.assertTrue(any(tc.get("tool") == "update_preferences" for tc in tool_calls))

            # A replacement/exclusion turn mentioning CSE 30 must NOT re-lock CSE 30
            rep_calls = [
                {
                    "tool": "update_preferences",
                    "args": {"add_session_excluded_courses": ["CSE 30"]},
                    "output": json.dumps(
                        {
                            "status": "PREFERENCES_UPDATED",
                            "action": "UPDATE_PREFERENCES",
                            "updates": {"sessionExcludedCourses": ["CSE 30"]},
                        }
                    ),
                },
                {
                    "tool": "solve_schedule_tool",
                    "args": {},
                    "output": json.dumps(
                        {
                            "status": "OPTIMAL",
                            "proposedCourses": [{"id": "cse-101-01", "code": "CSE 101"}],
                            "totalCredits": 5,
                            "reason": None,
                        }
                    ),
                },
            ]
            _sync_requested_locked_courses(
                prompt="Replace CSE 30 with another course",
                preferences=prefs,
                tool_calls_executed=rep_calls,
            )
            self.assertEqual(prefs["lockedCourses"], ["CSE 101", "CSE 107"])
        finally:
            set_tool_context({}, {}, [])

    def test_database_only_course_guardrails_and_search(self):
        from unittest.mock import MagicMock, patch

        from agent.agent import _find_unoffered_suggested_courses, run_agent
        from agent.tools import search_course_catalog

        # search_course_catalog returns [] (not data/courses.json) even for non-Winter term when DB is populated
        with (
            patch("agent.catalog_dao.search_courses_in_catalog") as mock_search,
            patch("agent.tools.find_courses") as mock_find,
        ):
            mock_search.side_effect = [
                [{"code": "CSE 30"}],  # limit=1 check confirming DB populated
                [],  # filtered query returns empty
            ]
            out = json.loads(
                search_course_catalog.invoke({"query": "UNOFFERED 999", "term": "Spring 2027"})
            )
            self.assertEqual(out, [])
            mock_find.assert_not_called()

        # User explicitly asking about CSE 999 allows explaining CSE 999 is unoffered
        offered = {"CSE 30", "CSE 101"}
        self.assertEqual(
            _find_unoffered_suggested_courses(
                content_text="CSE 999 is not offered in the active catalog.",
                prompt="Why can't I take CSE 999?",
                preferences={},
                schedule=[],
                tool_calls_executed=[],
                offered_codes=offered,
            ),
            [],
        )
        # LLM recommending unoffered CSE 999 unprompted is flagged
        self.assertEqual(
            _find_unoffered_suggested_courses(
                content_text="I recommend taking CSE 999 this quarter.",
                prompt="Suggest a CS course",
                preferences={},
                schedule=[],
                tool_calls_executed=[],
                offered_codes=offered,
            ),
            ["CSE 999"],
        )

        # Live agent loop retries once when LLM suggests an unoffered course
        draft_bad = MagicMock()
        draft_bad.tool_calls = []
        draft_bad.content = "You should take ART 99Z this quarter."

        draft_fixed = MagicMock()
        draft_fixed.tool_calls = []
        draft_fixed.content = "You can take `CSE 30` from our catalog."

        with (
            patch.dict(os.environ, {"GEMINI_API_KEY": "fake-key", "USE_MOCK_AGENT": "false"}),
            patch("langchain_google_genai.ChatGoogleGenerativeAI") as mock_llm_cls,
            patch("agent.agent.get_offered_course_codes", return_value=offered),
        ):
            mock_llm = MagicMock()
            mock_bound = MagicMock()
            mock_bound.invoke.side_effect = [draft_bad, draft_fixed]
            mock_llm.bind_tools.return_value = mock_bound
            mock_llm_cls.return_value = mock_llm

            res = run_agent(
                prompt="Suggest an available course",
                student={"name": "Caden", "major": "Computer Science B.S.", "standing": "Junior"},
                preferences={"targetCredits": 15, "desiredGeCount": 0},
                schedule=[],
                history=[],
                use_mock_override=False,
            )
        self.assertEqual(mock_bound.invoke.call_count, 2)
        self.assertIn("CSE 30", res["response"])
        self.assertNotIn("ART 99Z", res["response"])

    def test_course_code_extractor_ignores_timestamps_and_prepositions(self):
        from agent.agent import (
            _extract_explicit_course_codes,
            _find_unoffered_suggested_courses,
            _is_unconstrained_schedule_request,
        )

        # Regression: course time prose like 'from 17:20 to 19:20' / 'TO 20' must not yield TO 20 / FROM 17 / TO 19
        prose = "FILM 80C runs from 17:20 to 19:20, ending by TO 20 and starting FROM 17:20."
        self.assertEqual(
            _extract_explicit_course_codes(prose, case_sensitive_prose=True),
            ["FILM 80C"],
        )
        self.assertEqual(
            _find_unoffered_suggested_courses(
                content_text=prose,
                prompt="Swap AM 30 for FILM 80C",
                preferences={},
                schedule=[],
                tool_calls_executed=[],
                offered_codes={"FILM 80C", "AM 30"},
            ),
            [],
        )

        # Lowercase user prompt extracts real UCSC codes while skipping timestamps/prepositions
        prompt = "swap AM 30 for film 80c from 10:00 to 19:00"
        self.assertEqual(
            _extract_explicit_course_codes(prompt, known_subjects_only=True),
            ["AM 30", "FILM 80C"],
        )
        self.assertTrue(
            _is_unconstrained_schedule_request("Generate a schedule from 10:00 to 17:00")
        )

        # Uppercase non-DB hallucinated codes are still caught in prose
        self.assertEqual(
            _find_unoffered_suggested_courses(
                content_text="Take CS 101 or ART 99Z instead.",
                prompt="Suggest a course",
                preferences={},
                schedule=[],
                tool_calls_executed=[],
                offered_codes={"CSE 30", "FILM 80C"},
            ),
            ["CS 101", "ART 99Z"],
        )
