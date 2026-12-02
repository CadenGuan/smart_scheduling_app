import unittest

from agent.schedule_solver import solve_schedule


def _to_minutes(hhmm: str) -> int:
    h, m = map(int, hhmm.split(":"))
    return h * 60 + m


def _assert_no_overlaps(events: list[dict], busy_blocks: list[dict] | None = None) -> None:
    """Asserts zero overlapping intervals across all scheduled events and busy blocks."""
    by_day: dict[str, list[tuple[int, int, str]]] = {}
    for ev in events + (busy_blocks or []):
        start = _to_minutes(ev["startTime"])
        end = _to_minutes(ev["endTime"])
        for day in ev.get("days", []):
            by_day.setdefault(day, []).append((start, end, ev.get("code") or ev.get("title", "")))

    for day, intervals in by_day.items():
        intervals.sort(key=lambda x: x[0])
        for i in range(len(intervals) - 1):
            s1, e1, name1 = intervals[i]
            s2, e2, name2 = intervals[i + 1]
            assert e1 <= s2, f"Overlap on {day}: {name1} ({s1}-{e1}) vs {name2} ({s2}-{e2})"


class TestOrtoolsSchedulerAC1(unittest.TestCase):
    def test_ortools_scheduler_ac1_deduplicates_skips_tba_and_avoids_busy_conflicts(self):
        """ortools-scheduler: AC1 - Zero overlaps across lectures, discussions, and busy blocks."""
        catalog = [
            # Duplicate row (mirrors live PISA DB quirk)
            {
                "course_code": "CSE 101",
                "section": "01",
                "title": "Data Structures",
                "credits": 5,
                "ge": None,
                "days": "M,W,F",
                "start_time": "12:00",
                "end_time": "13:05",
                "room": "Kresge 3105",
                "instructor": "Harrison, D.",
                "section_type": "LECTURE",
            },
            {
                "course_code": "CSE 101",
                "section": "01",
                "title": "Data Structures",
                "credits": 5,
                "ge": None,
                "days": "M,W,F",
                "start_time": "12:00",
                "end_time": "13:05",
                "room": "Kresge 3105",
                "instructor": "Harrison, D.",
                "section_type": "LECTURE",
            },
            # Non-overlapping alternative for CSE 101
            {
                "course_code": "CSE 101",
                "section": "02",
                "title": "Data Structures",
                "credits": 5,
                "ge": None,
                "days": "Tu,Th",
                "start_time": "11:40",
                "end_time": "13:15",
                "room": "EarthSci B206",
                "instructor": "Tantalo, P.",
                "section_type": "LECTURE",
            },
            # Overlaps with CSE 101 [02] on Tu,Th
            {
                "course_code": "CSE 130",
                "section": "01",
                "title": "Computer Systems",
                "credits": 5,
                "ge": None,
                "days": "Tu,Th",
                "start_time": "12:00",
                "end_time": "13:35",
                "room": "Jack Baskin 152",
                "instructor": "Quinn, A.",
                "section_type": "LECTURE",
            },
            # Non-overlapping alternative for CSE 130
            {
                "course_code": "CSE 130",
                "section": "02",
                "title": "Computer Systems",
                "credits": 5,
                "ge": None,
                "days": "M,W,F",
                "start_time": "14:00",
                "end_time": "15:05",
                "room": "Jack Baskin 152",
                "instructor": "Quinn, A.",
                "section_type": "LECTURE",
            },
            # TBA row (must be skipped safely without crashing)
            {
                "course_code": "CSE 115A",
                "section": "01",
                "title": "Software Engineering",
                "credits": 5,
                "ge": None,
                "days": None,
                "start_time": "TBA",
                "end_time": "TBA",
                "room": "TBA",
                "instructor": "Staff",
                "section_type": "LECTURE",
            },
        ]

        busy_blocks = [
            {
                "id": "gcal-work-1",
                "code": "BUSY",
                "title": "Work Shift",
                "type": "GOOGLE_CALENDAR_BUSY",
                "days": ["Monday", "Wednesday", "Friday"],
                "startTime": "12:00",
                "endTime": "13:00",
                "credits": 0,
            }
        ]

        result = solve_schedule(
            catalog=catalog,
            dag={},
            completed_courses=[],
            preferences={"targetCredits": 15, "targetTerm": "Winter 2027"},
            busy_blocks=busy_blocks,
        )

        self.assertEqual(result["status"], "OPTIMAL")
        proposed = result["proposedCourses"]
        self.assertGreaterEqual(len(proposed), 2)

        # No duplicate (code, id) entries
        ids = [c["id"] for c in proposed]
        self.assertEqual(len(ids), len(set(ids)))

        # CSE 101 [01] must NOT be chosen because it conflicts with GCal busy block
        self.assertNotIn("cse-101-01", ids)
        self.assertIn("cse-101-02", ids)
        self.assertIn("cse-130-02", ids)

        # Zero overlaps across all proposed courses + busy blocks
        _assert_no_overlaps(proposed, busy_blocks)

        # CalendarEventSchema shape check
        for ev in proposed:
            self.assertIn("code", ev)
            self.assertIn("days", ev)
            self.assertIsInstance(ev["days"], list)
            self.assertRegex(ev["startTime"], r"^\d{2}:\d{2}$")
            self.assertRegex(ev["endTime"], r"^\d{2}:\d{2}$")

    def test_ortools_scheduler_ac1_solve_endpoint_returns_conflict_free_schedule(self):
        """ortools-scheduler: AC1 - POST /api/agent/solve/ returns OPTIMAL non-overlapping schedule."""
        import json

        from django.test import Client

        client = Client()
        payload = {
            "dag": {},
            "preferences": {"targetCredits": 10, "targetTerm": "Winter 2027"},
            "currentSchedule": [
                {
                    "id": "gcal-1",
                    "title": "Busy",
                    "type": "GOOGLE_CALENDAR_BUSY",
                    "days": ["Monday", "Wednesday", "Friday"],
                    "startTime": "12:00",
                    "endTime": "13:00",
                }
            ],
            "catalog": [
                {
                    "course_code": "CSE 101",
                    "section": "01",
                    "title": "Data Structures",
                    "credits": 5,
                    "days": "M,W,F",
                    "start_time": "12:00",
                    "end_time": "13:05",
                    "section_type": "LECTURE",
                },
                {
                    "course_code": "CSE 101",
                    "section": "02",
                    "title": "Data Structures",
                    "credits": 5,
                    "days": "Tu,Th",
                    "start_time": "11:40",
                    "end_time": "13:15",
                    "section_type": "LECTURE",
                },
            ],
        }
        resp = client.post(
            "/api/agent/solve/",
            data=json.dumps(payload),
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertTrue(body["success"])
        self.assertEqual(body["data"]["status"], "OPTIMAL")
        ids = [c["id"] for c in body["data"]["proposedCourses"]]
        self.assertIn("cse-101-02", ids)
        self.assertNotIn("cse-101-01", ids)

    def test_ortools_scheduler_ac1_tool_is_registered_in_inspection_tools(self):
        """ortools-scheduler: AC1 - solve_schedule_tool is registered for the live agent."""
        from agent.tools import get_inspection_tools

        tool_names = [getattr(t, "name", "") for t in get_inspection_tools()]
        self.assertIn("solve_schedule_tool", tool_names)

    def test_ortools_scheduler_ac1_never_picks_orphan_discussions_without_lecture(self):
        """ortools-scheduler: AC1 - Free 0-credit discussions cannot be picked without their lecture."""
        catalog = [
            {
                "course_code": "CSE 20",
                "section": "01",
                "title": "Intro Python",
                "credits": 5,
                "days": "M,W,F",
                "start_time": "10:00",
                "end_time": "11:05",
                "section_type": "LECTURE",
            },
            {
                "course_code": "CSE 20",
                "section": "01A",
                "title": "Intro Python",
                "credits": None,
                "days": "Tu",
                "start_time": "09:00",
                "end_time": "10:05",
                "section_type": "DISCUSSION",
            },
            {
                "course_code": "CSE 20",
                "section": "01B",
                "title": "Intro Python",
                "credits": None,
                "days": "Th",
                "start_time": "09:00",
                "end_time": "10:05",
                "section_type": "DISCUSSION",
            },
            # Course whose only lecture conflicts with busy block -> its discussions must NOT be picked!
            {
                "course_code": "CSE 30",
                "section": "01",
                "title": "Abstractions",
                "credits": 5,
                "days": "M,W,F",
                "start_time": "12:00",
                "end_time": "13:05",
                "section_type": "LECTURE",
            },
            {
                "course_code": "CSE 30",
                "section": "01A",
                "title": "Abstractions",
                "credits": None,
                "days": "F",
                "start_time": "15:00",
                "end_time": "16:05",
                "section_type": "DISCUSSION",
            },
        ]
        busy_blocks = [
            {
                "id": "busy-1",
                "title": "Work",
                "type": "GOOGLE_CALENDAR_BUSY",
                "days": ["Monday", "Wednesday", "Friday"],
                "startTime": "12:00",
                "endTime": "13:00",
            }
        ]
        result = solve_schedule(
            catalog=catalog,
            dag={},
            preferences={"targetCredits": 10},
            busy_blocks=busy_blocks,
        )
        self.assertEqual(result["status"], "OPTIMAL")
        proposed = result["proposedCourses"]
        codes_types = [(c["code"], c["sectionType"]) for c in proposed]
        self.assertIn(("CSE 20", "LECTURE"), codes_types)
        self.assertEqual(codes_types.count(("CSE 20", "DISCUSSION")), 1)
        # CSE 30 lecture is blocked, so CSE 30 discussion must NOT be picked as an orphan!
        self.assertNotIn(("CSE 30", "DISCUSSION"), codes_types)

    def test_ortools_scheduler_ac5_prereq_regex_guard_drops_prose(self):
        """ortools-scheduler: AC5 - parse_prerequisite_text_rules never emits prose COURSE nodes."""
        from agent.dag_solver import strip_non_course_prereqs
        from agent.prereq_parser import parse_prerequisite_text_rules

        mixed = parse_prerequisite_text_rules(
            "CSE 13S; and by instructor permission. Enrollment is restricted to CS majors."
        )
        courses_mixed = mixed["root_group"]["courses"]
        self.assertEqual(
            courses_mixed,
            [
                {"type": "COURSE", "course": "CSE 13S"},
                {"type": "OTHER", "description": "by instructor permission"},
            ],
        )
        self.assertEqual(
            strip_non_course_prereqs(mixed)["root_group"]["courses"],
            [{"type": "COURSE", "course": "CSE 13S"}],
        )

        prose_only = parse_prerequisite_text_rules(
            "Data structures and algorithm design: balanced search trees and dynamic programming."
        )
        self.assertFalse(
            any(item.get("type") == "COURSE" for item in prose_only["root_group"]["courses"])
        )
        self.assertEqual(strip_non_course_prereqs(prose_only)["root_group"]["courses"], [])

    def test_ortools_scheduler_ac5_prereq_eligibility_lab_coreq_and_core_priority(self):
        """ortools-scheduler: AC5 - Enforces prereq eligibility, L-lab coreq, and core priority."""
        catalog = [
            # Eligible core course that unlocks CSE 101 -> CSE 130 (high priority)
            {
                "course_code": "CSE 13S",
                "section": "01",
                "title": "Computer Systems and C",
                "credits": 5,
                "days": "M,W,F",
                "start_time": "10:00",
                "end_time": "11:05",
                "section_type": "LECTURE",
            },
            # Ineligible (requires CSE 13S)
            {
                "course_code": "CSE 101",
                "section": "01",
                "title": "Data Structures",
                "credits": 5,
                "days": "Tu,Th",
                "start_time": "11:40",
                "end_time": "13:15",
                "section_type": "LECTURE",
            },
            # Lab without CSE 100 in catalog or completed -> must NOT be picked!
            {
                "course_code": "CSE 100L",
                "section": "01",
                "title": "Logic Design Lab",
                "credits": 2,
                "days": "M",
                "start_time": "14:00",
                "end_time": "15:30",
                "section_type": "LECTURE",
            },
            # Lower-priority non-unlocking course overlapping CSE 13S
            {
                "course_code": "ART 10F",
                "section": "01",
                "title": "Intro Art",
                "credits": 5,
                "days": "M,W,F",
                "start_time": "10:00",
                "end_time": "11:05",
                "section_type": "LECTURE",
            },
        ]
        dag = {
            "CSE 13S": {
                "root_group": {"type": "AND", "courses": [{"type": "COURSE", "course": "CSE 30"}]}
            },
            "CSE 101": {
                "root_group": {"type": "AND", "courses": [{"type": "COURSE", "course": "CSE 13S"}]}
            },
            "CSE 100L": {"root_group": {"type": "AND", "courses": []}},
            "ART 10F": {"root_group": {"type": "AND", "courses": []}},
        }
        result = solve_schedule(
            catalog=catalog,
            dag=dag,
            completed_courses=["CSE 20", "CSE 30"],
            preferences={"targetCredits": 10},
        )
        self.assertEqual(result["status"], "OPTIMAL")
        codes = {c["code"] for c in result["proposedCourses"]}
        self.assertIn("CSE 13S", codes)
        self.assertNotIn("CSE 101", codes)
        self.assertNotIn("CSE 100L", codes)
        self.assertNotIn("ART 10F", codes)

    def test_ortools_scheduler_ac3_discussion_title_and_unique_chat_summary(self):
        """ortools-scheduler: AC3 - Discussions are titled '<CODE> Discussion' and chat lists each course once."""
        from unittest.mock import patch

        from agent.mock_agent import run_mock_agent

        catalog = [
            {
                "course_code": "CSE 20",
                "section": "01",
                "title": "Intro Python",
                "credits": 5,
                "days": "M,W,F",
                "start_time": "10:00",
                "end_time": "11:05",
                "section_type": "LECTURE",
            },
            {
                "course_code": "CSE 20",
                "section": "01A",
                "title": "Intro Python",
                "credits": None,
                "days": "Tu",
                "start_time": "09:00",
                "end_time": "10:05",
                "section_type": "DISCUSSION",
            },
        ]

        result = solve_schedule(catalog=catalog, dag={}, preferences={"targetCredits": 10})
        discs = [c for c in result["proposedCourses"] if c["sectionType"] == "DISCUSSION"]
        self.assertEqual(len(discs), 1)
        self.assertEqual(discs[0]["title"], "CSE 20 Discussion")

        with (
            patch("agent.schedule_solver.load_catalog_for_solver", return_value=catalog),
            patch("agent.schedule_solver.load_course_dag", return_value={}),
        ):
            agent_res = run_mock_agent(
                prompt="optimize my schedule",
                student={"name": "Sammy", "major": "Computer Science B.S.", "standing": "Freshman"},
                preferences={"targetCredits": 10, "targetTerm": "Winter 2027"},
                schedule=[],
                history=[],
            )
        self.assertEqual(agent_res["response"].count("`CSE 20`"), 1)

    def test_ortools_scheduler_filters_other_and_supports_multi_letter_suffix(self):
        """US-1-T-1: solver strips OTHER fulfillers and gates multi-letter suffix prereqs like CHEM 4BL."""
        catalog = [
            {
                "course_code": "AM 170A",
                "section": "01",
                "title": "Mathematical Modeling",
                "credits": 5,
                "days": "M,W,F",
                "start_time": "10:00",
                "end_time": "11:05",
                "section_type": "LECTURE",
            },
            {
                "course_code": "BIOC 100A",
                "section": "01",
                "title": "Biochemistry",
                "credits": 5,
                "days": "Tu,Th",
                "start_time": "13:30",
                "end_time": "15:05",
                "section_type": "LECTURE",
            },
        ]
        dag = {
            "AM 170A": {
                "root_group": {
                    "type": "AND",
                    "courses": [
                        {"type": "OTHER", "description": "Entry Level Writing"},
                        {"type": "COURSE", "course": "CSE 20"},
                    ],
                }
            },
            "BIOC 100A": {
                "root_group": {
                    "type": "OR",
                    "options": [
                        {"type": "COURSE", "course": "CHEM 4BL"},
                        {"type": "COURSE", "course": "CHEM 3B"},
                    ],
                }
            },
        }

        # Without CSE 20 or CHEM 4BL -> neither is eligible
        res_empty = solve_schedule(
            catalog=catalog, dag=dag, completed_courses=[], preferences={"targetCredits": 10}
        )
        self.assertEqual(res_empty["proposedCourses"], [])

        # With CSE 20 and CHEM 4BL -> OTHER is filtered out, multi-letter suffix CHEM 4BL passes
        res_ok = solve_schedule(
            catalog=catalog,
            dag=dag,
            completed_courses=["CSE 20", "CHEM 4BL"],
            preferences={"targetCredits": 10},
        )
        codes = {c["code"] for c in res_ok["proposedCourses"]}
        self.assertEqual(codes, {"AM 170A", "BIOC 100A"})


class TestUs2T1ConstraintsAndLexicographicSolver(unittest.TestCase):
    def test_us2_t1_lexicographic_group_scoring_and_dag_depth_tiebreaker(self):
        """US-2-T-1: Group tier dominates (1000>800>600>500>400>10); calculate_dag_depth tiebreaks equal tiers."""
        # Two lower-division courses (both score 1000) overlapping at 10:00-11:05: CSE 30 (depth 2) vs CSE 40 (depth 1)
        catalog = [
            {
                "course_code": "CSE 40",
                "section": "01",
                "title": "ML Basics",
                "credits": 5,
                "days": "M,W,F",
                "start_time": "10:00",
                "end_time": "11:05",
                "section_type": "LECTURE",
            },
            {
                "course_code": "CSE 30",
                "section": "01",
                "title": "Abstractions",
                "credits": 5,
                "days": "M,W,F",
                "start_time": "10:00",
                "end_time": "11:05",
                "section_type": "LECTURE",
            },
            # Higher tier (UPPER_DIVISION 800) vs COMP (600) vs DC (500) vs ELECTIVE (400) vs OTHER (10) on Tu/Th
            {
                "course_code": "CSE 101",
                "section": "01",
                "title": "Algorithms",
                "credits": 5,
                "days": "Tu,Th",
                "start_time": "11:40",
                "end_time": "13:15",
                "section_type": "LECTURE",
            },
            {
                "course_code": "CSE 140",
                "section": "01",
                "title": "AI",
                "credits": 5,
                "days": "Tu,Th",
                "start_time": "11:40",
                "end_time": "13:15",
                "section_type": "LECTURE",
            },
        ]
        dag = {
            "CSE 30": {"root_group": {"type": "AND", "courses": []}},
            "CSE 40": {"root_group": {"type": "AND", "courses": []}},
            "CSE 13S": {
                "root_group": {"type": "AND", "courses": [{"type": "COURSE", "course": "CSE 30"}]}
            },
            "CSE 102": {
                "root_group": {"type": "AND", "courses": [{"type": "COURSE", "course": "CSE 13S"}]}
            },
            "CSE 140": {
                "root_group": {"type": "AND", "courses": [{"type": "COURSE", "course": "CSE 40"}]}
            },
        }
        group_scores = {"CSE 30": 1000, "CSE 40": 1000, "CSE 101": 800, "CSE 140": 400}

        res = solve_schedule(
            catalog=catalog,
            dag=dag,
            completed_courses=[],
            preferences={"targetCredits": 10},
            chat_context={"groupScores": group_scores, "desiredGeCount": 0},
        )
        self.assertEqual(res["status"], "OPTIMAL")
        codes = {c["code"] for c in res["proposedCourses"]}
        # Within 1000 tier, CSE 30 (depth 2) strictly beats CSE 40 (depth 1); 800 beats 400
        self.assertEqual(codes, {"CSE 30", "CSE 101"})

    def test_us2_t1_ac1_and_ac2_required_courses_and_window_constraints(self):
        """US-2-T-1 AC1/AC2: requiredCourses fail INFEASIBLE when unoffered, conflicting, or violating time/day windows."""
        catalog = [
            {
                "course_code": "CSE 101",
                "section": "01",
                "title": "Algorithms",
                "credits": 5,
                "days": "M,W,F",
                "start_time": "10:00",
                "end_time": "11:05",
                "section_type": "LECTURE",
            },
            {
                "course_code": "CSE 130",
                "section": "01",
                "title": "Systems",
                "credits": 5,
                "days": "M,W,F",
                "start_time": "10:15",
                "end_time": "11:20",
                "section_type": "LECTURE",
            },
        ]

        # Offered required course succeeds
        res_ok = solve_schedule(
            catalog=catalog,
            dag={},
            preferences={"targetCredits": 15},
            chat_context={"requiredCourses": ["CSE 101"], "desiredGeCount": 0},
        )
        self.assertEqual(res_ok["status"], "OPTIMAL")
        self.assertEqual([c["code"] for c in res_ok["proposedCourses"]], ["CSE 101"])

        # Unoffered required course -> INFEASIBLE
        res_unoffered = solve_schedule(
            catalog=catalog,
            dag={},
            preferences={"targetCredits": 15},
            chat_context={"requiredCourses": ["CSE 199"], "desiredGeCount": 0},
        )
        self.assertEqual(res_unoffered["status"], "INFEASIBLE")
        self.assertIn("CSE 199", res_unoffered["reason"])

        # AC2: Conflicting required courses -> INFEASIBLE (never silently dropped)
        res_conflict = solve_schedule(
            catalog=catalog,
            dag={},
            preferences={"targetCredits": 15},
            chat_context={"requiredCourses": ["CSE 101", "CSE 130"], "desiredGeCount": 0},
        )
        self.assertEqual(res_conflict["status"], "INFEASIBLE")
        self.assertEqual(res_conflict["proposedCourses"], [])

        # preferredFreeDays + earliestStartTime + breaksPreference respected
        res_free_day = solve_schedule(
            catalog=catalog,
            dag={},
            preferences={"targetCredits": 15, "preferredFreeDays": ["Friday"]},
            chat_context={"requiredCourses": ["CSE 101"], "desiredGeCount": 0},
        )
        self.assertEqual(res_free_day["status"], "INFEASIBLE")

    def test_us2_t1_ge_quota_topic_scores_and_time_gap_deviation(self):
        """US-2-T-1: Lexicographic Pass 1 (GE quota), Pass 3 (topic boost), and Pass 5 (gap deviation)."""
        catalog = [
            # Three non-overlapping 1000-tier major courses (would fill 15 credits without GE quota)
            {
                "course_code": "CSE 20",
                "section": "01",
                "title": "Intro Python",
                "credits": 5,
                "days": "M,W,F",
                "start_time": "09:00",
                "end_time": "10:00",
                "section_type": "LECTURE",
            },
            {
                "course_code": "CSE 30",
                "section": "01",
                "title": "Abstractions",
                "credits": 5,
                "days": "Tu,Th",
                "start_time": "09:00",
                "end_time": "10:30",
                "section_type": "LECTURE",
            },
            {
                "course_code": "MATH 19A",
                "section": "01",
                "title": "Calculus",
                "credits": 5,
                "days": "Tu,Th",
                "start_time": "14:00",
                "end_time": "15:30",
                "section_type": "LECTURE",
            },
            # Two GE courses offering TA/IM at two gap timings on M/W/F after CSE 20 (ends 10:00):
            # PHIL 10 [01] ends gap=90m (starts 11:30); PHIL 10 [02] has gap=30m (starts 10:30)
            {
                "course_code": "PHIL 10",
                "section": "01",
                "title": "Intro Ethics",
                "credits": 5,
                "ge": "TA",
                "days": "M,W,F",
                "start_time": "11:30",
                "end_time": "12:30",
                "section_type": "LECTURE",
            },
            {
                "course_code": "PHIL 10",
                "section": "02",
                "title": "Intro Ethics",
                "credits": 5,
                "ge": "TA",
                "days": "M,W,F",
                "start_time": "10:30",
                "end_time": "11:30",
                "section_type": "LECTURE",
            },
            {
                "course_code": "LIT 65",
                "section": "01",
                "title": "Harry Potter & Literature",
                "credits": 5,
                "ge": "TA",
                "days": "M,W,F",
                "start_time": "13:00",
                "end_time": "14:00",
                "section_type": "LECTURE",
            },
        ]
        group_scores = {"CSE 20": 1000, "CSE 30": 1000, "MATH 19A": 1000}

        # Pass 1 ensures 1 GE beats 3rd Lower-Div course; Pass 5 prefers PHIL 10 [02] (30m gap over 90m gap)
        res_ge = solve_schedule(
            catalog=catalog,
            dag={},
            preferences={
                "targetCredits": 15,
                "desiredGeCount": 1,
                "preferredTimeGapMinutes": 30,
                "geStatus": {"remaining": ["TA", "PE"]},
            },
            chat_context={"groupScores": group_scores},
        )
        self.assertEqual(res_ge["status"], "OPTIMAL")
        chosen_ids = {c["id"] for c in res_ge["proposedCourses"]}
        self.assertIn("phil-10-02", chosen_ids)
        self.assertNotIn("phil-10-01", chosen_ids)
        self.assertEqual(len([c for c in res_ge["proposedCourses"] if c.get("ge")]), 1)

        # Pass 3: thematic topic boost (Harry Potter) selects LIT 65 over PHIL 10
        res_topic = solve_schedule(
            catalog=catalog,
            dag={},
            preferences={
                "targetCredits": 15,
                "desiredGeCount": 1,
                "geStatus": {"remaining": ["TA", "PE"]},
            },
            chat_context={"groupScores": group_scores, "geTopicScores": {"LIT 65": 95}},
        )
        chosen_codes_topic = {c["code"] for c in res_topic["proposedCourses"]}
        self.assertIn("LIT 65", chosen_codes_topic)
        self.assertNotIn("PHIL 10", chosen_codes_topic)

        # AC6: when requiredCourses includes PHIL 10 (ge='TA'), effective_ge_target decrements to 0 -> fills remaining 10 credits with 2 major courses
        res_pin_ge = solve_schedule(
            catalog=catalog,
            dag={},
            preferences={
                "targetCredits": 15,
                "desiredGeCount": 1,
                "geStatus": {"remaining": ["TA", "PE"]},
            },
            chat_context={"groupScores": group_scores, "requiredCourses": ["PHIL 10"]},
        )
        pin_codes = {c["code"] for c in res_pin_ge["proposedCourses"]}
        self.assertIn("PHIL 10", pin_codes)
        self.assertEqual(len(pin_codes), 3)
        self.assertEqual(len(pin_codes & {"CSE 20", "CSE 30", "MATH 19A"}), 2)

    def test_us2_t1_ignores_unrequested_micro_seminars_in_favor_of_standard_ge(self):
        """Regression: unrequested 1-2cr seminars (2+1+1+1=5cr) never game OTHER=10 over a 5cr GE."""
        catalog = [
            {
                "course_code": "MATH 21",
                "section": "01",
                "title": "Linear Algebra",
                "credits": 5,
                "days": "M,W,F",
                "start_time": "10:40",
                "end_time": "11:45",
                "section_type": "LECTURE",
            },
            {
                "course_code": "MATH 23A",
                "section": "01",
                "title": "Vector Calculus",
                "credits": 5,
                "days": "M,W,F",
                "start_time": "16:00",
                "end_time": "17:05",
                "section_type": "LECTURE",
            },
            {
                "course_code": "EDUC 50C",
                "section": "01",
                "title": "CAL Teach 1",
                "credits": 2,
                "ge": "PR-S",
                "days": "Th",
                "start_time": "17:20",
                "end_time": "18:55",
                "section_type": "LECTURE",
            },
            {
                "course_code": "BIOL 26",
                "section": "01",
                "title": "Seminar",
                "credits": 1,
                "days": "W",
                "start_time": "17:20",
                "end_time": "18:55",
                "section_type": "LECTURE",
            },
            {
                "course_code": "CMPM 15",
                "section": "01",
                "title": "Research Seminar",
                "credits": 1,
                "days": "W",
                "start_time": "14:40",
                "end_time": "15:45",
                "section_type": "LECTURE",
            },
            {
                "course_code": "ENVS 189",
                "section": "01",
                "title": "Env Seminar",
                "credits": 1,
                "days": "M",
                "start_time": "13:25",
                "end_time": "14:30",
                "section_type": "LECTURE",
            },
            {
                "course_code": "ECON 2",
                "section": "01",
                "title": "Macroeconomics",
                "credits": 5,
                "ge": "PE-H",
                "days": "Tu,Th",
                "start_time": "09:50",
                "end_time": "11:25",
                "section_type": "LECTURE",
            },
        ]
        res = solve_schedule(
            catalog=catalog,
            dag={},
            preferences={
                "targetCredits": 15,
                "desiredGeCount": 1,
                "geStatus": {"remaining": ["PR", "PE"]},
            },
            chat_context={"groupScores": {"MATH 21": 1000, "MATH 23A": 1000}},
        )
        self.assertEqual(res["status"], "OPTIMAL")
        codes = {c["code"] for c in res["proposedCourses"]}
        self.assertEqual(codes, {"MATH 21", "MATH 23A", "ECON 2"})
        self.assertEqual(res["totalCredits"], 15)

        # Explicitly requesting a 2-credit seminar must still work
        res_explicit = solve_schedule(
            catalog=catalog,
            dag={},
            preferences={
                "targetCredits": 15,
                "desiredGeCount": 1,
                "geStatus": {"remaining": ["PR"]},
            },
            chat_context={
                "groupScores": {"MATH 21": 1000, "MATH 23A": 1000},
                "requiredCourses": ["EDUC 50C"],
            },
        )
        self.assertIn("EDUC 50C", {c["code"] for c in res_explicit["proposedCourses"]})

    def test_solver_implied_math_prereq_and_specific_ineligibility_reason(self):
        dag = {
            "CSE 101": {
                "root_group": {
                    "type": "AND",
                    "courses": [
                        {"type": "COURSE", "course": "CSE 13S"},
                        {"type": "COURSE", "course": "CSE 16"},
                        {"type": "COURSE", "course": "CSE 30"},
                        {
                            "type": "OR",
                            "options": [
                                {"type": "COURSE", "course": "MATH 19B"},
                                {"type": "COURSE", "course": "MATH 20B"},
                            ],
                        },
                    ],
                }
            }
        }
        catalog = [
            {
                "course_code": "CSE 101",
                "section": "02",
                "title": "Data Structures and Algorithms",
                "credits": 5,
                "days": "Tu,Th",
                "start_time": "11:40",
                "end_time": "13:15",
                "section_type": "LECTURE",
            }
        ]

        # MATH 23A implies MATH 19B -> CSE 101 is feasible
        res_ok = solve_schedule(
            catalog=catalog,
            dag=dag,
            completed_courses=["CSE 13S", "CSE 16", "CSE 30", "MATH 23A"],
            preferences={"targetCredits": 5, "desiredGeCount": 0},
            chat_context={"requiredCourses": ["CSE 101"]},
        )
        self.assertEqual(res_ok["status"], "OPTIMAL")
        self.assertEqual([c["code"] for c in res_ok["proposedCourses"]], ["CSE 101"])

        # Missing CSE 30 -> specific missing clause reported
        res_missing = solve_schedule(
            catalog=catalog,
            dag=dag,
            completed_courses=["CSE 13S", "CSE 16", "MATH 23A"],
            preferences={"targetCredits": 5, "desiredGeCount": 0},
            chat_context={"requiredCourses": ["CSE 101"]},
        )
        self.assertEqual(res_missing["status"], "INFEASIBLE")
        self.assertIn("Missing prerequisite(s) for CSE 101: CSE 30", res_missing["reason"])

        # Already completed CSE 101 -> distinct already-completed reason
        res_done = solve_schedule(
            catalog=catalog,
            dag=dag,
            completed_courses=["CSE 101"],
            preferences={"targetCredits": 5, "desiredGeCount": 0},
            chat_context={"requiredCourses": ["CSE 101"]},
        )
        self.assertEqual(res_done["status"], "INFEASIBLE")
        self.assertIn("already marked as completed", res_done["reason"])

    def test_scores_allocated_strictly_to_selected_major_five_groups(self):
        """Scores belong only to LOWER/UPPER/COMPREHENSIVE/DC/ELECTIVES of the selected major (0 otherwise)."""
        # Two 2-credit non-major courses (ART 10 + MUSC 10) vs one 4-credit CS elective/major course
        # vs one 5-credit unrelated BIOE 20C. With non-major score == 0, non-major pairings do not
        # accrue 10+10=20 over a single 4-credit non-major course or beat selected major depth.
        catalog = [
            {
                "course_code": "CSE 140",
                "section": "01",
                "title": "Artificial Intelligence",
                "credits": 5,
                "days": "Tu,Th",
                "start_time": "09:50",
                "end_time": "11:25",
                "section_type": "LECTURE",
            },
            {
                "course_code": "SOCY 10",
                "section": "01",
                "title": "Issues and Problems",
                "credits": 2,
                "days": "M",
                "start_time": "09:50",
                "end_time": "11:25",
                "section_type": "LECTURE",
            },
            {
                "course_code": "ART 10D",
                "section": "01",
                "title": "2D Sculpture",
                "credits": 2,
                "days": "W",
                "start_time": "09:50",
                "end_time": "11:25",
                "section_type": "LECTURE",
            },
        ]
        res = solve_schedule(
            catalog=catalog,
            dag={},
            completed_courses=[],
            preferences={"targetCredits": 5, "desiredGeCount": 0},
            chat_context={"major": "Computer Science B.S."},
        )
        self.assertEqual(res["status"], "OPTIMAL")
        self.assertEqual([c["code"] for c in res["proposedCourses"]], ["CSE 140"])

        # For an unrelated major (e.g. Agroecology B.A.), CSE 140 receives 0 group score
        res_other_major = solve_schedule(
            catalog=[
                catalog[0],
                {
                    "course_code": "ENVS 23",
                    "section": "01",
                    "title": "Physical and Chemical Environment",
                    "credits": 5,
                    "days": "Tu,Th",
                    "start_time": "09:50",
                    "end_time": "11:25",
                    "section_type": "LECTURE",
                },
            ],
            dag={},
            completed_courses=[],
            preferences={"targetCredits": 5, "desiredGeCount": 0},
            chat_context={"major": "Agroecology B.A."},
        )
        self.assertEqual(res_other_major["status"], "OPTIMAL")
        self.assertEqual([c["code"] for c in res_other_major["proposedCourses"]], ["ENVS 23"])

    def test_concurrent_lab_rule_forces_coreq_lab_with_parent(self):
        """Rule 5: Selecting CSE 100 forces concurrent CSE 100L when CSE 100L is not yet completed."""
        catalog = [
            {
                "course_code": "CSE 100",
                "section": "01",
                "title": "Logic Design",
                "credits": 5,
                "days": "Tu,Th",
                "start_time": "09:50",
                "end_time": "11:25",
                "section_type": "LECTURE",
                "raw_prereqs": "CSE 12. Concurrent enrollment in CSE 100L is required.",
            },
            {
                "course_code": "CSE 100L",
                "section": "01",
                "title": "Logic Design Lab",
                "credits": 2,
                "days": "M",
                "start_time": "12:00",
                "end_time": "15:00",
                "section_type": "LECTURE",
                "raw_prereqs": "CSE 12; previous or concurrent enrollment in CSE 100 is required.",
            },
            {
                "course_code": "CSE 30",
                "section": "01",
                "title": "Programming Abstractions",
                "credits": 5,
                "days": "M,W,F",
                "start_time": "08:00",
                "end_time": "09:05",
                "section_type": "LECTURE",
                "raw_prereqs": "",
            },
        ]
        res = solve_schedule(
            catalog=catalog,
            dag={},
            completed_courses=["CSE 12"],
            preferences={"targetCredits": 15, "desiredGeCount": 0},
            chat_context={"requiredCourses": ["CSE 100"], "major": "Computer Science B.S."},
        )
        self.assertEqual(res["status"], "OPTIMAL")
        codes = {c["code"] for c in res["proposedCourses"]}
        self.assertIn("CSE 100", codes)
        self.assertIn("CSE 100L", codes)
        self.assertGreaterEqual(res["totalCredits"], 7)

    def test_credit_limit_and_time_conflict_diagnostics(self):
        """Rule 4 & Time Conflicts: hard credit cap and overlapping required courses fail with clear reasons."""
        catalog = [
            {
                "course_code": "CSE 100",
                "section": "01",
                "title": "Logic Design",
                "credits": 5,
                "days": "Tu,Th",
                "start_time": "09:50",
                "end_time": "11:25",
                "section_type": "LECTURE",
                "raw_prereqs": "CSE 12. Concurrent enrollment in CSE 100L is required.",
            },
            {
                "course_code": "CSE 100L",
                "section": "01",
                "title": "Logic Design Lab",
                "credits": 2,
                "days": "M",
                "start_time": "12:00",
                "end_time": "15:00",
                "section_type": "LECTURE",
                "raw_prereqs": "CSE 12; previous or concurrent enrollment in CSE 100 is required.",
            },
            {
                "course_code": "CSE 101",
                "section": "01",
                "title": "Algorithms",
                "credits": 5,
                "days": "M,W,F",
                "start_time": "10:40",
                "end_time": "11:45",
                "section_type": "LECTURE",
                "raw_prereqs": "",
            },
            {
                "course_code": "MATH 19B",
                "section": "01",
                "title": "Calculus",
                "credits": 5,
                "days": "M,W,F",
                "start_time": "13:20",
                "end_time": "14:25",
                "section_type": "LECTURE",
                "raw_prereqs": "",
            },
            {
                "course_code": "HIS 80X",
                "section": "01",
                "title": "Civil Rights",
                "credits": 5,
                "days": "M,W,F",
                "start_time": "13:20",
                "end_time": "14:25",
                "section_type": "LECTURE",
                "raw_prereqs": "",
            },
        ]
        # CSE 100 (5+2=7) + CSE 101 (5) + MATH 19B (5) = 17 > 15
        res_credit = solve_schedule(
            catalog=catalog,
            dag={},
            completed_courses=["CSE 12"],
            preferences={"targetCredits": 15, "desiredGeCount": 0},
            chat_context={"requiredCourses": ["CSE 100", "CSE 101", "MATH 19B"]},
        )
        self.assertEqual(res_credit["status"], "INFEASIBLE")
        self.assertIn("15-credit limit", res_credit["reason"])

        # MATH 19B and HIS 80X share M,W,F 13:20-14:25
        res_conflict = solve_schedule(
            catalog=catalog,
            dag={},
            completed_courses=[],
            preferences={"targetCredits": 15, "desiredGeCount": 0},
            chat_context={"requiredCourses": ["MATH 19B", "HIS 80X"]},
        )
        self.assertEqual(res_conflict["status"], "INFEASIBLE")
        self.assertIn("Time conflict:", res_conflict["reason"])
        self.assertIn("MATH 19B", res_conflict["reason"])
        self.assertIn("HIS 80X", res_conflict["reason"])

    def test_excluded_courses_filtering_replace_and_fresh_generation(self):
        """US-2-T-2 Scenarios 3 & 4: excludedCourses ban alternatives deterministically and reset cleanly."""
        catalog = [
            {
                "course_code": "CSE 30",
                "section": "01",
                "title": "Programming Abstractions",
                "credits": 5,
                "days": "Tu,Th",
                "start_time": "09:50",
                "end_time": "11:25",
                "section_type": "LECTURE",
                "raw_prereqs": "",
            },
            {
                "course_code": "CSE 40",
                "section": "01",
                "title": "Machine Learning Basics",
                "credits": 5,
                "days": "Tu,Th",
                "start_time": "09:50",
                "end_time": "11:25",
                "section_type": "LECTURE",
                "raw_prereqs": "",
            },
            {
                "course_code": "CSE 100",
                "section": "01",
                "title": "Logic Design",
                "credits": 5,
                "days": "M,W,F",
                "start_time": "10:40",
                "end_time": "11:45",
                "section_type": "LECTURE",
                "raw_prereqs": "CSE 12. Concurrent enrollment in CSE 100L is required.",
            },
            {
                "course_code": "CSE 100L",
                "section": "01",
                "title": "Logic Design Lab",
                "credits": 2,
                "days": "M",
                "start_time": "13:00",
                "end_time": "16:00",
                "section_type": "LECTURE",
                "raw_prereqs": "CSE 12; previous or concurrent enrollment in CSE 100 is required.",
            },
        ]
        # Baseline picks CSE 30 (lower-division 1000 with higher score vs non-CS) when nothing excluded
        res_base = solve_schedule(
            catalog=catalog,
            dag={},
            completed_courses=["CSE 12"],
            preferences={"targetCredits": 12, "desiredGeCount": 0},
            chat_context={
                "groupScores": {"CSE 30": 1000, "CSE 40": 800, "CSE 100": 1000, "CSE 100L": 1000}
            },
        )
        self.assertEqual(res_base["status"], "OPTIMAL")
        self.assertIn("CSE 30", {c["code"] for c in res_base["proposedCourses"]})

        # Scenario 3: Replace CSE 30 with another course (exclude CSE 30) -> picks CSE 40 + CSE 100/L
        res_rep = solve_schedule(
            catalog=catalog,
            dag={},
            completed_courses=["CSE 12"],
            preferences={"targetCredits": 12, "desiredGeCount": 0},
            chat_context={
                "excludedCourses": ["CSE 30"],
                "requiredCourses": ["CSE 100"],
                "groupScores": {"CSE 30": 1000, "CSE 40": 800, "CSE 100": 1000, "CSE 100L": 1000},
            },
        )
        self.assertEqual(res_rep["status"], "OPTIMAL")
        rep_codes = {c["code"] for c in res_rep["proposedCourses"]}
        self.assertNotIn("CSE 30", rep_codes)
        self.assertEqual(rep_codes, {"CSE 100", "CSE 100L", "CSE 40"})

        # Scenario 4: Fresh schedule clears session exclusions while retaining locked CSE 100 -> CSE 30 returns
        res_fresh = solve_schedule(
            catalog=catalog,
            dag={},
            completed_courses=["CSE 12"],
            preferences={"targetCredits": 12, "desiredGeCount": 0},
            chat_context={
                "excludedCourses": [],
                "requiredCourses": ["CSE 100"],
                "groupScores": {"CSE 30": 1000, "CSE 40": 800, "CSE 100": 1000, "CSE 100L": 1000},
            },
        )
        self.assertEqual(res_fresh["status"], "OPTIMAL")
        self.assertEqual(
            {c["code"] for c in res_fresh["proposedCourses"]}, {"CSE 100", "CSE 100L", "CSE 30"}
        )

        # Contradictory requiredCourses + excludedCourses fails INFEASIBLE clearly
        res_contra = solve_schedule(
            catalog=catalog,
            dag={},
            completed_courses=[],
            preferences={"targetCredits": 12, "desiredGeCount": 0},
            chat_context={"requiredCourses": ["CSE 30"], "excludedCourses": ["CSE 30"]},
        )
        self.assertEqual(res_contra["status"], "INFEASIBLE")
        self.assertIn("CSE 30", res_contra["reason"])
