import json
import os
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from agent import catalog_dao
from agent.agent import run_agent
from agent.catalog_dao import bulk_insert_courses, init_db
from agent.chroma_rag import search_ge_courses_by_description
from agent.schedule_solver import load_catalog_for_solver


class TestUs2T1GeInterruptAndRag(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.db_path = os.path.join(self.temp_dir.name, "test_catalog.db")
        init_db(self.db_path)

        courses = [
            {
                "course_code": "CSE 20",
                "section": "01",
                "title": "Beginning Programming in Python",
                "credits": 5,
                "ge": "MF",
                "days": "M,W,F",
                "start_time": "09:00",
                "end_time": "10:05",
                "room": "EarthSci B206",
                "instructor": "Staff",
                "section_type": "LECTURE",
                "status": "Open",
                "description": "Introduction to Python programming.",
            },
            {
                "course_code": "CSE 12",
                "section": "01",
                "title": "Computer Systems and Assembly Language",
                "credits": 5,
                "ge": None,
                "days": "M,W,F",
                "start_time": "10:40",
                "end_time": "11:45",
                "room": "Classroom Unit 002",
                "instructor": "Staff",
                "section_type": "LECTURE",
                "status": "Open",
                "description": "Assembly language and computer systems.",
            },
            {
                "course_code": "CSE 30",
                "section": "01",
                "title": "Programming Abstractions in Python",
                "credits": 5,
                "ge": None,
                "days": "Tu,Th",
                "start_time": "09:50",
                "end_time": "11:25",
                "room": "Kresge 3105",
                "instructor": "Munishkina, L.",
                "section_type": "LECTURE",
                "status": "Open",
                "description": "Data abstraction and recursion.",
            },
            {
                "course_code": "PHIL 10",
                "section": "01",
                "title": "Introduction to Ethics",
                "credits": 5,
                "ge": "TA",
                "days": "Tu,Th",
                "start_time": "13:30",
                "end_time": "15:05",
                "room": "Humn Lecture Hall",
                "instructor": "Staff",
                "section_type": "LECTURE",
                "status": "Open",
                "description": "Moral reasoning and ethical theory.",
            },
            {
                "course_code": "LIT 65",
                "section": "01",
                "title": "Studies in Modern Fantasy",
                "credits": 5,
                "ge": "TA (Textual Analysis)",
                "days": "M,W,F",
                "start_time": "13:20",
                "end_time": "14:25",
                "room": "Cowell 134",
                "instructor": "Rowling, J.",
                "section_type": "LECTURE",
                "status": "Open",
                "description": "Close reading of the Harry Potter novels and modern fantasy worldbuilding.",
            },
            {
                "course_code": "THEA 20",
                "section": "01",
                "title": "Introductory Acting",
                "credits": 5,
                "ge": "PR-C (Creative Process)",
                "days": "M,W",
                "start_time": "15:00",
                "end_time": "16:35",
                "room": "Theater Barn",
                "instructor": "Staff",
                "section_type": "LECTURE",
                "status": "Open",
                "description": "Foundations of stage performance and improvisation.",
            },
        ]
        bulk_insert_courses(courses, db_path=self.db_path)

        self.old_db_path = catalog_dao.DEFAULT_DB_PATH
        catalog_dao.DEFAULT_DB_PATH = self.db_path
        self.student = {
            "userId": "u-test",
            "name": "Sammy Slug",
            "standing": "Sophomore",
            "major": "Computer Science B.S.",
        }

    def tearDown(self):
        catalog_dao.DEFAULT_DB_PATH = self.old_db_path
        self.temp_dir.cleanup()

    def test_search_ge_courses_by_description_harry_potter(self):
        """AC3 helper: matches Harry Potter inside course descriptions filtered by ge IS NOT NULL."""
        matches = search_ge_courses_by_description(
            topic="I want to take a GE about Harry Potter",
            remaining_ges=["TA", "PE"],
            db_path=self.db_path,
            chroma_db_path=os.path.join(self.temp_dir.name, "missing_chroma"),
            limit=5,
        )
        self.assertGreater(len(matches), 0)
        self.assertEqual(matches[0]["course_code"], "LIT 65")
        self.assertGreater(matches[0]["score"], 0)

    def test_ge_interrupt_trigger_and_skip_when_ge_zero_or_course_explicit(self):
        """US4: triggers GE_PREFERENCE interrupt when desiredGeCount > 0; skips when 0 or explicit course."""
        prefs_with_ge = {
            "targetCredits": 15,
            "desiredGeCount": 1,
            "geStatus": {"remaining": ["TA", "PE"]},
            "majorRequirementsTaken": ["CSE 20"],
        }
        with patch.dict(os.environ, {"GEMINI_API_KEY": "fake-key"}, clear=False):
            res_int = run_agent(
                prompt="Generate me a schedule",
                student=self.student,
                preferences=prefs_with_ge,
                schedule=[],
                history=[],
                use_mock_override=False,
                pending_interrupt=None,
            )
        pending = res_int.get("metadata", {}).get("pendingInterrupt")
        self.assertIsNotNone(pending)
        self.assertEqual(pending["kind"], "GE_PREFERENCE")
        self.assertEqual(res_int["proposedCourses"], [])
        self.assertIn("GE", res_int["response"])

        # Natural replacement phrasing ("I want a new schedule" / "Give me a schedule") also triggers Turn 1 interrupt
        with patch.dict(os.environ, {"GEMINI_API_KEY": "fake-key"}, clear=False):
            res_new = run_agent(
                prompt="I want a new schedule",
                student=self.student,
                preferences=prefs_with_ge,
                schedule=[],
                history=[],
                use_mock_override=False,
                pending_interrupt=None,
            )
            res_give = run_agent(
                prompt="Give me a schedule",
                student=self.student,
                preferences=prefs_with_ge,
                schedule=[],
                history=[],
                use_mock_override=False,
                pending_interrupt=None,
            )
        self.assertEqual(
            res_new.get("metadata", {}).get("pendingInterrupt", {}).get("kind"),
            "GE_PREFERENCE",
        )
        self.assertEqual(
            res_give.get("metadata", {}).get("pendingInterrupt", {}).get("kind"),
            "GE_PREFERENCE",
        )

        # When desiredGeCount == 0 -> skips interrupt and solves directly (using mocked catalog)
        prefs_no_ge = {
            "targetCredits": 10,
            "desiredGeCount": 0,
            "geStatus": {"remaining": []},
            "majorRequirementsTaken": ["CSE 20"],
        }
        fake_llm = MagicMock()
        fake_llm.bind_tools.return_value.invoke.return_value = MagicMock(
            content="Scheduled CSE 30.", tool_calls=[]
        )
        with (
            patch.dict(os.environ, {"GEMINI_API_KEY": "fake-key"}, clear=False),
            patch("agent.schedule_solver.DEFAULT_DB_PATH", self.db_path),
            patch("langchain_google_genai.ChatGoogleGenerativeAI", return_value=fake_llm),
        ):
            res_direct = run_agent(
                prompt="Generate me a schedule",
                student=self.student,
                preferences=prefs_no_ge,
                schedule=[],
                history=[],
                use_mock_override=False,
                pending_interrupt=None,
            )
        self.assertIsNone(res_direct.get("metadata", {}).get("pendingInterrupt"))

    def test_ac3_interrupt_resume_harry_potter_topic_and_solve(self):
        """AC3: During interrupt, 'I want to take a GE about Harry Potter' queries descriptions and solves."""
        pending = {
            "kind": "GE_PREFERENCE",
            "originalPrompt": "Generate me a schedule",
            "desiredGeCount": 1,
            "remainingGes": ["TA", "PE"],
        }
        prefs = {
            "targetCredits": 15,
            "desiredGeCount": 1,
            "geStatus": {"remaining": ["TA", "PE"]},
            "majorRequirementsTaken": ["CSE 20", "MATH 19A"],
        }
        with (
            patch.dict(os.environ, {"GEMINI_API_KEY": "fake-key"}, clear=False),
            patch("agent.schedule_solver.DEFAULT_DB_PATH", self.db_path),
        ):
            res = run_agent(
                prompt="I want to take a GE about Harry Potter",
                student=self.student,
                preferences=prefs,
                schedule=[],
                history=[],
                use_mock_override=False,
                pending_interrupt=pending,
            )
        self.assertIsNone(res.get("metadata", {}).get("pendingInterrupt"))
        proposed_codes = {c["code"] for c in res["proposedCourses"]}
        self.assertIn("LIT 65", proposed_codes)
        self.assertTrue(any(tc["tool"] == "solve_schedule_tool" for tc in res["toolCalls"]))

    def test_ac6_interrupt_resume_phil_10_pins_and_decrements_ge(self):
        """AC6: During interrupt, 'I want to take PHIL 10' verifies offered, pins hard constraint, decrements GE."""
        pending = {
            "kind": "GE_PREFERENCE",
            "originalPrompt": "Generate me a schedule",
            "desiredGeCount": 1,
            "remainingGes": ["TA", "PE"],
        }
        prefs = {
            "targetCredits": 15,
            "desiredGeCount": 1,
            "geStatus": {"remaining": ["TA", "PE"]},
            "majorRequirementsTaken": ["CSE 20", "MATH 19A"],
        }
        with (
            patch.dict(os.environ, {"GEMINI_API_KEY": "fake-key"}, clear=False),
            patch("agent.schedule_solver.DEFAULT_DB_PATH", self.db_path),
        ):
            res = run_agent(
                prompt="I want to take PHIL 10",
                student=self.student,
                preferences=prefs,
                schedule=[],
                history=[],
                use_mock_override=False,
                pending_interrupt=pending,
            )
        self.assertIsNone(res.get("metadata", {}).get("pendingInterrupt"))
        proposed_codes = {c["code"] for c in res["proposedCourses"]}
        self.assertIn("PHIL 10", proposed_codes)
        # PHIL 10 satisfied the 1 GE slot, so solver fills the remaining 10 credits with CSE 20 + CSE 30 (NOT THEA 20)
        self.assertNotIn("THEA 20", proposed_codes)

        # Unoffered course during interrupt fails hard INFEASIBLE
        with (
            patch.dict(os.environ, {"GEMINI_API_KEY": "fake-key"}, clear=False),
            patch("agent.schedule_solver.DEFAULT_DB_PATH", self.db_path),
        ):
            res_missing = run_agent(
                prompt="I want to take ART 999",
                student=self.student,
                preferences=prefs,
                schedule=[],
                history=[],
                use_mock_override=False,
                pending_interrupt=pending,
            )
        self.assertEqual(res_missing["proposedCourses"], [])
        self.assertIn("ART 999", res_missing["response"])

    def test_interrupt_no_preference_and_unrelated_cancellation(self):
        """US4: 'no preference' solves directly; unrelated question cancels interrupt cleanly."""
        pending = {
            "kind": "GE_PREFERENCE",
            "originalPrompt": "Generate me a schedule",
            "desiredGeCount": 1,
            "remainingGes": ["TA", "PE"],
        }
        prefs = {
            "targetCredits": 15,
            "desiredGeCount": 1,
            "geStatus": {"remaining": ["TA", "PE"]},
            "majorRequirementsTaken": ["CSE 20", "MATH 19A"],
        }
        with (
            patch.dict(os.environ, {"GEMINI_API_KEY": "fake-key"}, clear=False),
            patch("agent.schedule_solver.DEFAULT_DB_PATH", self.db_path),
        ):
            res_np = run_agent(
                prompt="no preference",
                student=self.student,
                preferences=prefs,
                schedule=[],
                history=[],
                use_mock_override=False,
                pending_interrupt=pending,
            )
        self.assertIsNone(res_np.get("metadata", {}).get("pendingInterrupt"))
        self.assertGreater(len(res_np["proposedCourses"]), 0)

        fake_llm = MagicMock()
        fake_llm.bind_tools.return_value.invoke.return_value = MagicMock(
            content="CSE 101 requires CSE 13S and CSE 16.", tool_calls=[]
        )
        with (
            patch.dict(os.environ, {"GEMINI_API_KEY": "fake-key"}, clear=False),
            patch("langchain_google_genai.ChatGoogleGenerativeAI", return_value=fake_llm),
        ):
            res_cancel = run_agent(
                prompt="What are the prerequisites for CSE 101?",
                student=self.student,
                preferences=prefs,
                schedule=[],
                history=[],
                use_mock_override=False,
                pending_interrupt=pending,
            )
        self.assertIsNone(res_cancel.get("metadata", {}).get("pendingInterrupt"))
        self.assertIn("CSE 101", res_cancel["response"])
        self.assertFalse(any(tc["tool"] == "solve_schedule_tool" for tc in res_cancel["toolCalls"]))
        self.assertEqual(res_cancel["proposedCourses"], [])

    def test_solve_schedule_tool_honors_additional_completed_courses(self):
        """Regression: chat-reported additional_completed_courses unlocks downstream courses like CSE 30."""
        from agent.tools import set_tool_context, solve_schedule_tool

        set_tool_context(
            student={"name": "Caden", "major": "Computer Science B.S.", "standing": "Junior"},
            preferences={
                "targetCredits": 15,
                "desiredGeCount": 0,
                "majorRequirementsTaken": ["CSE 12", "CSE 16", "MATH 19A", "MATH 19B"],
            },
            schedule=[],
        )
        # Without additional_completed_courses=['CSE 20'], CSE 30 fails prereq check
        infeasible = json.loads(solve_schedule_tool.invoke({"required_courses": ["CSE 30"]}))
        self.assertEqual(infeasible["status"], "INFEASIBLE")

        # With additional_completed_courses=['CSE 20'], CSE 30 unlocks and schedules cleanly
        feasible = json.loads(
            solve_schedule_tool.invoke(
                {
                    "required_courses": ["CSE 30"],
                    "additional_completed_courses": ["CSE 20"],
                }
            )
        )
        self.assertEqual(feasible["status"], "OPTIMAL")
        codes = {c["code"] for c in feasible["proposedCourses"]}
        self.assertIn("CSE 30", codes)
        self.assertNotIn("CSE 20", codes)

    def test_prompts_edit_preferences_when_user_reports_completed_course(self):
        """Prompts student to use the Edit Preferences button when saying e.g. 'I've taken CSE 40'."""
        from agent.agent import _detect_reported_completed_courses

        self.assertEqual(_detect_reported_completed_courses("I've taken CSE 40"), ["CSE 40"])
        self.assertEqual(
            _detect_reported_completed_courses("I already took CSE 20 and I want to take CSE 30"),
            ["CSE 20"],
        )
        self.assertEqual(_detect_reported_completed_courses("I want to take CSE 101"), [])

        prefs = {
            "targetCredits": 15,
            "desiredGeCount": 1,
            "geStatus": {"remaining": ["TA"]},
            "majorRequirementsTaken": ["CSE 12", "CSE 16"],
        }
        with patch.dict(os.environ, {"GEMINI_API_KEY": "fake-key"}, clear=False):
            res = run_agent(
                prompt="I've taken CSE 40",
                student=self.student,
                preferences=prefs,
                schedule=[],
                history=[],
                use_mock_override=False,
                pending_interrupt=None,
            )
        self.assertIn("Edit Preferences", res["response"])
        self.assertIn("CSE 40", res["response"])
        self.assertEqual(res["proposedCourses"], [])
        self.assertEqual(res["toolCalls"], [])


if __name__ == "__main__":
    _ = load_catalog_for_solver
    unittest.main()
