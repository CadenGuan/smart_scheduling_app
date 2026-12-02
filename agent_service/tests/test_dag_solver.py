import json
import os
import tempfile
import unittest

from agent.dag_solver import (
    evaluate_course_eligibility,
    is_eligible,
    load_course_dag,
    set_active_dag,
)


class TestDAGSolver(unittest.TestCase):
    def setUp(self):
        # Sample DAG matching course_dag.json schema
        self.sample_dag = {
            "CSE 40": {
                "root_group": {
                    "type": "AND",
                    "courses": [
                        {
                            "type": "OR",
                            "options": [
                                {"type": "COURSE", "course": "MATH 19B"},
                                {"type": "COURSE", "course": "MATH 20B"},
                            ],
                        },
                        {"type": "COURSE", "course": "CSE 30"},
                    ],
                }
            },
            "CSE 30": {
                "root_group": {
                    "type": "AND",
                    "courses": [
                        {
                            "type": "OR",
                            "options": [
                                {"type": "COURSE", "course": "CSE 20"},
                                {"type": "COURSE", "course": "BME 160"},
                            ],
                        },
                        {
                            "type": "OR",
                            "options": [
                                {"type": "COURSE", "course": "MATH 19A"},
                                {"type": "COURSE", "course": "MATH 11A"},
                            ],
                        },
                    ],
                }
            },
            "CSE 20": {
                "root_group": {
                    "type": "AND",
                    "courses": [],
                }
            },
        }
        set_active_dag(self.sample_dag)

    def test_course_with_no_prerequisites_is_always_eligible(self):
        node = self.sample_dag["CSE 20"]["root_group"]
        self.assertTrue(is_eligible(node, set()))

        res = evaluate_course_eligibility("CSE 20", [])
        self.assertTrue(res["is_eligible"])
        self.assertEqual(res["status"], "ELIGIBLE")

    def test_single_course_eligibility(self):
        course_node = {"type": "COURSE", "course": "CSE 30"}
        self.assertFalse(is_eligible(course_node, {"CSE 20"}))
        self.assertTrue(is_eligible(course_node, {"CSE 30"}))

    def test_or_group_eligibility(self):
        or_node = {
            "type": "OR",
            "options": [
                {"type": "COURSE", "course": "MATH 19B"},
                {"type": "COURSE", "course": "MATH 20B"},
            ],
        }
        self.assertFalse(is_eligible(or_node, set()))
        self.assertFalse(is_eligible(or_node, {"CSE 30"}))
        self.assertTrue(is_eligible(or_node, {"MATH 19B"}))
        self.assertTrue(is_eligible(or_node, {"MATH 20B"}))

    def test_nested_and_or_eligibility(self):
        # CSE 40 requires (MATH 19B OR MATH 20B) AND CSE 30
        cse40_root = self.sample_dag["CSE 40"]["root_group"]

        # Only MATH 19B -> missing CSE 30
        self.assertFalse(is_eligible(cse40_root, {"MATH 19B"}))

        # Only CSE 30 -> missing Math
        self.assertFalse(is_eligible(cse40_root, {"CSE 30"}))

        # MATH 19B + CSE 30 -> Eligible!
        self.assertTrue(is_eligible(cse40_root, {"MATH 19B", "CSE 30"}))

        # MATH 20B + CSE 30 -> Eligible!
        self.assertTrue(is_eligible(cse40_root, {"MATH 20B", "CSE 30"}))

        # Verify evaluate_course_eligibility wrapper
        res = evaluate_course_eligibility("CSE 40", ["MATH 19B", "CSE 30"])
        self.assertTrue(res["is_eligible"])
        self.assertEqual(res["status"], "ELIGIBLE")

        res_unmet = evaluate_course_eligibility("CSE 40", ["MATH 19B"])
        self.assertFalse(res_unmet["is_eligible"])
        self.assertEqual(res_unmet["status"], "NOT_ELIGIBLE")
        self.assertIn("CSE 30", res_unmet["message"])

    def test_unknown_course_fallback(self):
        res = evaluate_course_eligibility("UNKNOWN 999", ["CSE 20"])
        self.assertEqual(res["status"], "UNKNOWN_COURSE")

    def test_legacy_graph_functions(self):
        from agent.dag_solver import (
            audit_degree_progress,
            get_downstream_impact,
            get_prerequisite_chain,
        )

        # Unknown course
        res_unk = get_prerequisite_chain("NONEXISTENT", [])
        self.assertEqual(res_unk["status"], "UNKNOWN_COURSE")

        # Already completed
        res_comp = get_prerequisite_chain("CSE 12", ["CSE 12"])
        self.assertEqual(res_comp["status"], "ALREADY_COMPLETED")

        # Ready to enroll (CSE 20 has no prereqs in graph)
        res_ready = get_prerequisite_chain("CSE 20", [])
        self.assertEqual(res_ready["status"], "READY_TO_ENROLL")

        # Prerequisites needed
        res_needed = get_prerequisite_chain("CSE 30", [])
        self.assertEqual(res_needed["status"], "PREREQUISITES_NEEDED")

        # Downstream impact
        res_down_unk = get_downstream_impact("NONEXISTENT")
        self.assertEqual(res_down_unk["status"], "UNKNOWN_COURSE")

        res_down = get_downstream_impact("CSE 20")
        self.assertEqual(res_down["status"], "IMPACT_CALCULATED")
        self.assertIn("CSE 30", res_down["downstreamCourses"])

        # Audit degree progress
        audit = audit_degree_progress(["CSE 20", "MATH 19A"])
        self.assertGreaterEqual(audit["progressPercentage"], 0)
        self.assertIn("CSE 20", audit["completedCourses"])

    def test_prereq_parser_utilities(self):
        from agent.prereq_parser import (
            parse_prerequisite_text_llm,
            parse_prerequisite_text_rules,
            parse_prerequisites_from_db,
        )

        # Test rule parser fallback branch for non-course strings
        res = parse_prerequisite_text_rules(
            "instructor consent or sophomore standing; and good standing"
        )
        self.assertIn("root_group", res)

        # Test parse_prerequisite_text_llm without GEMINI_API_KEY (falls back to rules)
        res_llm = parse_prerequisite_text_llm("CSE 20 or CSE 30")
        self.assertIn("root_group", res_llm)

        # Test non-existent DB path
        self.assertEqual(parse_prerequisites_from_db("/nonexistent/catalog.db"), {})

    def test_node_formatting_and_edge_cases(self):
        from agent.dag_solver import format_node_requirements

        self.assertEqual(format_node_requirements(None), "None")
        self.assertEqual(format_node_requirements("CSE 20"), "CSE 20")
        self.assertEqual(format_node_requirements(123), "123")
        self.assertTrue(is_eligible(None, []))
        self.assertTrue(is_eligible("CSE 20", ["CSE 20"]))
        self.assertFalse(is_eligible("CSE 20", ["CSE 30"]))

        # Test load_course_dag with temp json
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump({"CSE 10": {"root_group": {"type": "AND", "courses": []}}}, f)
            temp_path = f.name
        try:
            loaded = load_course_dag(temp_path)
            self.assertIn("CSE 10", loaded)
        finally:
            if os.path.exists(temp_path):
                os.remove(temp_path)

    def test_other_node_filtering_and_advising_notes(self):
        from agent.dag_solver import format_node_requirements, strip_non_course_prereqs

        math19a_tree = {
            "root_group": {
                "type": "OR",
                "options": [
                    {"type": "COURSE", "course": "MATH 3"},
                    {"type": "OTHER", "description": "MPE score >= 400"},
                ],
            }
        }
        mixed_and_tree = {
            "root_group": {
                "type": "AND",
                "courses": [
                    {"type": "OTHER", "description": "Entry Level Writing"},
                    {"type": "COURSE", "course": "CSE 20"},
                    {
                        "type": "OR",
                        "options": [{"type": "OTHER", "description": "Instructor permission"}],
                    },
                ],
            }
        }

        # strip_non_course_prereqs removes OTHER cleanly for course-only solver checks
        stripped_19a = strip_non_course_prereqs(math19a_tree)
        self.assertEqual(
            stripped_19a,
            {"root_group": {"type": "OR", "options": [{"type": "COURSE", "course": "MATH 3"}]}},
        )
        stripped_and = strip_non_course_prereqs(mixed_and_tree)
        self.assertEqual(
            stripped_and,
            {"root_group": {"type": "AND", "courses": [{"type": "COURSE", "course": "CSE 20"}]}},
        )

        # is_eligible treats OTHER conservatively as False
        self.assertFalse(is_eligible({"type": "OTHER", "description": "MPE >= 400"}, []))
        self.assertFalse(is_eligible(math19a_tree["root_group"], []))
        self.assertTrue(is_eligible(math19a_tree["root_group"], ["MATH 3"]))

        # format_node_requirements renders OTHER description
        self.assertIn(
            "MPE >= 400", format_node_requirements({"type": "OTHER", "description": "MPE >= 400"})
        )

        # evaluate_course_eligibility surfaces manual verification notes for OTHER items
        set_active_dag({"MATH 19A": math19a_tree, "AM 170A": mixed_and_tree})
        res_19a = evaluate_course_eligibility("MATH 19A", [])
        self.assertFalse(res_19a["is_eligible"])
        self.assertEqual(res_19a.get("otherRequirements"), ["MPE score >= 400"])
        self.assertIn("MPE score >= 400", res_19a["message"])

        res_am = evaluate_course_eligibility("AM 170A", ["CSE 20"])
        self.assertFalse(res_am["is_eligible"])
        self.assertIn("Entry Level Writing", res_am.get("otherRequirements", []))

    def test_calculate_dag_depth_terminal_to_prereq(self):
        from agent.dag_solver import calculate_dag_depth

        dag = {
            "CSE 20": {"root_group": {"type": "AND", "courses": []}},
            "CSE 30": {
                "root_group": {
                    "type": "AND",
                    "courses": [{"type": "COURSE", "course": "CSE 20"}],
                }
            },
            "CSE 13S": {
                "root_group": {
                    "type": "AND",
                    "courses": [{"type": "COURSE", "course": "CSE 30"}],
                }
            },
            "CSE 101": {
                "root_group": {
                    "type": "AND",
                    "courses": [
                        {"type": "COURSE", "course": "CSE 13S"},
                        {"type": "OTHER", "description": "Instructor consent"},
                    ],
                }
            },
            "CSE 102": {
                "root_group": {
                    "type": "AND",
                    "courses": [{"type": "COURSE", "course": "CSE 101"}],
                }
            },
            "CSE 40": {"root_group": {"type": "AND", "courses": []}},
            "CSE 140": {
                "root_group": {
                    "type": "OR",
                    "options": [
                        {"type": "COURSE", "course": "CSE 40"},
                        {"type": "COURSE", "course": "CSE 101"},
                    ],
                }
            },
        }
        depths = calculate_dag_depth(dag)
        # Terminal courses (no dependents): CSE 102, CSE 140 -> depth 0
        self.assertEqual(depths["CSE 102"], 0)
        self.assertEqual(depths["CSE 140"], 0)
        # CSE 30 -> CSE 13S -> CSE 101 -> CSE 102 (depth 3); CSE 40 -> CSE 140 (depth 1)
        self.assertEqual(depths["CSE 101"], 1)
        self.assertEqual(depths["CSE 13S"], 2)
        self.assertEqual(depths["CSE 30"], 3)
        self.assertEqual(depths["CSE 40"], 1)
        self.assertGreater(depths["CSE 30"], depths["CSE 40"])

        # Cycle safety check (A <-> B)
        cyclic = {
            "A 1": {
                "root_group": {"type": "AND", "courses": [{"type": "COURSE", "course": "B 1"}]}
            },
            "B 1": {
                "root_group": {"type": "AND", "courses": [{"type": "COURSE", "course": "A 1"}]}
            },
        }
        cycle_depths = calculate_dag_depth(cyclic)
        self.assertIn("A 1", cycle_depths)

    def test_implied_math_prerequisites_and_unmet_clauses(self):
        from agent.dag_solver import expand_completed_courses, get_unmet_requirement_clauses

        # Completing MATH 23A / MATH 23B satisfies MATH 19A / MATH 19B prerequisites
        expanded = expand_completed_courses(["CSE 12", "MATH 23A"])
        self.assertIn("MATH 19A", expanded)
        self.assertIn("MATH 19B", expanded)

        # Evaluate CSE 101 in the live course_dag.json with user's exact courses + MATH 23A/23B
        set_active_dag(load_course_dag())
        res_ok = evaluate_course_eligibility(
            "CSE 101",
            [
                "CSE 12",
                "CSE 13S",
                "CSE 16",
                "CSE 20",
                "CSE 40",
                "MATH 23A",
                "MATH 23B",
                "MATH 21",
                "CSE 30",
            ],
        )
        self.assertTrue(res_ok["is_eligible"])
        self.assertEqual(res_ok["unmetPrerequisites"], [])

        # When only CSE 30 is missing, unmetPrerequisites isolates CSE 30 cleanly
        res_missing = evaluate_course_eligibility(
            "CSE 101",
            ["CSE 12", "CSE 13S", "CSE 16", "MATH 23A"],
        )
        self.assertFalse(res_missing["is_eligible"])
        self.assertEqual(res_missing["unmetPrerequisites"], ["CSE 30"])
        self.assertIn("Missing: CSE 30", res_missing["message"])
        self.assertEqual(
            get_unmet_requirement_clauses(
                load_course_dag()["CSE 101"]["root_group"],
                ["CSE 12", "CSE 13S", "CSE 16", "MATH 23A"],
            ),
            ["CSE 30"],
        )


if __name__ == "__main__":
    unittest.main()
