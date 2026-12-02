import os
import unittest
from unittest.mock import MagicMock, patch

from agent.tools import (
    create_class_event,
    delete_class_event,
    find_free_time,
    get_inspection_tools,
    list_google_events,
    set_tool_context,
)


class TestScheduleTools(unittest.TestCase):
    def setUp(self):
        env_patcher = patch.dict(os.environ, {}, clear=False)
        env_patcher.start()
        self.addCleanup(env_patcher.stop)
        os.environ.pop("NODE_API_URL", None)

        self.student = {"userId": "usr_123", "name": "Sammy Slug", "major": "Computer Science B.S."}
        self.preferences = {"majorRequirementsTaken": ["CSE 20", "MATH 19A"]}
        self.schedule = [
            {
                "id": "item_1",
                "courseCode": "CSE 30",
                "title": "Programming Abstractions in Python",
                "days": "M,W,F",
                "startTime": "10:00",
                "endTime": "11:05",
            }
        ]
        set_tool_context(
            student=self.student,
            preferences=self.preferences,
            schedule=self.schedule,
            session_token="test_jwt_token_abc",
            node_api_url="http://localhost:3000",
        )

    @patch("agent.catalog_dao.get_course_details")
    @patch("requests.post")
    def test_create_class_event_success(self, mock_post, mock_get_details):
        mock_get_details.return_value = [
            {
                "course_code": "CSE 30",
                "section": "01",
                "title": "Programming Abstractions in Python",
                "days": "M,W,F",
                "start_time": "10:00",
                "end_time": "11:05",
            }
        ]
        mock_resp = MagicMock()
        mock_resp.status_code = 201
        mock_resp.json.return_value = {
            "success": True,
            "data": {
                "id": "new_ev_123",
                "courseCode": "CSE 30",
                "title": "Programming Abstractions in Python",
                "days": "M,W,F",
                "startTime": "10:00",
                "endTime": "11:05",
                "syncStatus": "pending",
            },
        }
        mock_post.return_value = mock_resp

        result = create_class_event.invoke({"course_code": "CSE 30", "section": "01"})
        self.assertIn("Successfully added CSE 30", result)
        self.assertTrue(mock_post.called)
        args, kwargs = mock_post.call_args
        self.assertEqual(args[0], "http://localhost:3000/api/user_schedule")
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer test_jwt_token_abc")
        self.assertEqual(kwargs["json"]["courseCode"], "CSE 30")

    @patch("requests.delete")
    def test_delete_class_event_success(self, mock_delete):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"success": True, "data": {"id": "item_1"}}
        mock_delete.return_value = mock_resp

        result = delete_class_event.invoke({"course_code": "CSE 30"})
        self.assertIn("Successfully removed CSE 30", result)
        self.assertTrue(mock_delete.called)
        args, kwargs = mock_delete.call_args
        self.assertEqual(args[0], "http://localhost:3000/api/user_schedule/item_1")
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer test_jwt_token_abc")

    def test_read_only_google_mcp_tools(self):
        # Verify read-only calendar tools return valid outputs
        events_res = list_google_events.invoke({})
        self.assertIsInstance(events_res, str)

        free_time_res = find_free_time.invoke({"duration_minutes": 60})
        self.assertIsInstance(free_time_res, str)

        # Verify manual schedule CRUD and Google MCP write operations are forbidden from LLM tools
        tool_names = [t.name for t in get_inspection_tools()]
        self.assertIn("update_preferences", tool_names)
        self.assertIn("solve_schedule_tool", tool_names)
        self.assertIn("list_google_events", tool_names)
        self.assertIn("find_free_time", tool_names)

        # Prohibited manual CRUD and Google Calendar write tools MUST NOT exist in tool registry
        self.assertNotIn("create_class_event", tool_names)
        self.assertNotIn("delete_class_event", tool_names)
        self.assertNotIn("create_event", tool_names)
        self.assertNotIn("update_event", tool_names)
        self.assertNotIn("delete_event", tool_names)

    @patch("requests.post")
    def test_create_class_event_enforces_breaks_conflicts_and_prereqs(self, mock_post):
        """create_class_event refuses overlapping courses, break collisions, credit overloads, and unmet prereqs."""
        set_tool_context(
            student={"userId": "usr_456", "name": "Caden", "major": "Computer Science B.S."},
            preferences={
                "targetCredits": 15,
                "earliestStartTime": "09:00",
                "latestEndTime": "17:00",
                "majorRequirementsTaken": [
                    "CSE 12",
                    "CSE 13S",
                    "CSE 16",
                    "CSE 20",
                    "CSE 40",
                    "CSE 101",
                    "STAT 131",
                    "MATH 19A",
                    "MATH 19B",
                    "MATH 21",
                ],
                "breaksPreference": [
                    {
                        "label": "Lunch Break",
                        "days": ["Monday", "Wednesday", "Friday"],
                        "startTime": "12:00",
                        "endTime": "13:00",
                    }
                ],
            },
            schedule=[
                {
                    "id": "am-10-01",
                    "courseCode": "AM 10",
                    "title": "AM 10: Linear Algebra for Engineers",
                    "days": ["Monday", "Wednesday", "Friday"],
                    "startTime": "14:40",
                    "endTime": "15:45",
                    "credits": 5,
                }
            ],
            session_token="tok",
            node_api_url="http://localhost:3000",
        )

        # 1. CSE 143 (M,W,F 12:00-13:05) violates Lunch Break (12:00-13:00) -> rejected, no POST!
        res_break = create_class_event.invoke({"course_code": "CSE 143", "section": "01"})
        self.assertIn("Cannot add CSE 143", res_break)
        self.assertIn("Lunch Break", res_break)
        mock_post.assert_not_called()

        # 2. SOCY 170 violates prerequisites (and Lunch Break) -> rejected, no POST!
        res_prereq = create_class_event.invoke({"course_code": "SOCY 170", "section": "01"})
        self.assertIn("Cannot add SOCY 170", res_prereq)
        mock_post.assert_not_called()

        # 3. CSE 140 (Tu,Th 15:20-16:55, within 09:00-17:00, prereqs met) succeeds and enforces constraints
        def _fake_post(*_args, **kwargs):
            r = MagicMock()
            r.status_code = 201
            r.json.return_value = {"success": True, "data": {"id": "ev-1", **kwargs["json"]}}
            return r

        mock_post.side_effect = _fake_post
        res_ok = create_class_event.invoke({"course_code": "CSE 140", "section": "01"})
        self.assertIn("Successfully added CSE 140", res_ok)
        self.assertTrue(
            all(c.kwargs["json"]["enforceConstraints"] is True for c in mock_post.call_args_list)
        )

        # 4. MATH 23A (ends 17:05) violates latestEndTime 17:00 -> rejected
        res_late = create_class_event.invoke({"course_code": "MATH 23A", "section": "01"})
        self.assertIn("Cannot add MATH 23A", res_late)
        self.assertIn("time window", res_late)

        # 5. Adding STAT 5 (M,W,F 10:40-11:45 + Fri 13:20-14:25 Disc) reaches 15 credits;
        # adding PHIL 11 (no prereqs, non-conflicting Tu,Th 13:30-15:05) then exceeds the 15-credit cap.
        res_ok2 = create_class_event.invoke({"course_code": "STAT 5", "section": "01"})
        self.assertIn("Successfully added STAT 5", res_ok2)
        res_over = create_class_event.invoke({"course_code": "PHIL 11", "section": "01"})
        self.assertIn("Cannot add PHIL 11", res_over)
        self.assertIn("exceeding your 15-credit limit", res_over)


if __name__ == "__main__":
    unittest.main()
