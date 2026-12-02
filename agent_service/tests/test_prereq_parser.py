import os
import tempfile
import unittest

from agent.catalog_dao import init_db, insert_course
from agent.prereq_models import AndGroup, CourseOption, OrGroup, OtherOption, Prerequisite
from agent.prereq_parser import parse_prerequisite_text_rules, parse_prerequisites_from_db


class TestPrereqParser(unittest.TestCase):
    def test_math_19a_or_chain_and_other_nodes(self):
        raw = (
            "MATH 3; or mathematics placement (MP) score of 400 or higher; "
            "or qualifying AP exam. See the UCSC Exam Equivalency Chart in the "
            "Undergraduate Academic Program section of the catalog for details."
        )
        res = parse_prerequisite_text_rules(raw)
        Prerequisite.model_validate(res)

        root = res["root_group"]
        self.assertEqual(root["type"], "OR")
        options = root["options"]
        self.assertIn({"type": "COURSE", "course": "MATH 3"}, options)
        other_descs = [o["description"].lower() for o in options if o["type"] == "OTHER"]
        self.assertTrue(any("400 or higher" in d for d in other_descs), other_descs)
        self.assertTrue(any("ap exam" in d for d in other_descs), other_descs)
        # Never split "400 or higher" into "higher"
        self.assertFalse(any(o.get("course") == "higher" for o in options))
        self.assertFalse(any(d.strip() == "higher" for d in other_descs))

    def test_cse_30_and_of_or_with_mpe_other(self):
        raw = (
            "CSE 20 or BME 160; and MATH 3 or MATH 11A or MATH 19A or MATH 20A "
            "or AM 3 or AM 11A or ECON 11A, or a score of 400 or higher on the "
            "mathematics placement examination (MPE)."
        )
        res = parse_prerequisite_text_rules(raw)
        Prerequisite.model_validate(res)

        root = res["root_group"]
        self.assertEqual(root["type"], "AND")
        self.assertEqual(len(root["courses"]), 2)
        first_or, second_or = root["courses"]
        self.assertEqual(first_or["type"], "OR")
        self.assertEqual(
            first_or["options"],
            [{"type": "COURSE", "course": "CSE 20"}, {"type": "COURSE", "course": "BME 160"}],
        )
        self.assertEqual(second_or["type"], "OR")
        self.assertIn({"type": "COURSE", "course": "ECON 11A"}, second_or["options"])
        others = [o for o in second_or["options"] if o["type"] == "OTHER"]
        self.assertEqual(len(others), 1)
        self.assertIn("400 or higher", others[0]["description"])

    def test_cse_101_semicolon_without_explicit_and(self):
        raw = (
            "CSE 12 or BME 160; CSE 13E or ECE 13 or CSE 13S; "
            "and CSE 16; and CSE 30; and MATH 11B or MATH 19B."
        )
        res = parse_prerequisite_text_rules(raw)
        root = res["root_group"]
        self.assertEqual(root["type"], "AND")
        self.assertEqual(len(root["courses"]), 5)

    def test_antirequisites_stripped_in_am11a_and_aplx135(self):
        am11a = (
            "Students who have already taken MATH 11A or MATH 19A should not take this course. "
            "score of 300 or higher on the mathematics placement examination (MPE), "
            "AM 3 or AM 6, or MATH 3."
        )
        res = parse_prerequisite_text_rules(am11a)
        root = res["root_group"]
        self.assertEqual(root["type"], "OR")
        course_codes = {o["course"] for o in root["options"] if o["type"] == "COURSE"}
        self.assertEqual(course_codes, {"AM 3", "AM 6", "MATH 3"})
        self.assertNotIn("MATH 11A", course_codes)
        self.assertNotIn("MATH 19A", course_codes)

        # Boilerplate only -> empty courses list
        for boilerplate in [
            "Enrollment is restricted to graduate students.",
            "Students cannot receive credit for this course and APLX 235.",
            "Antirequisite: CSE 30.",
        ]:
            empty_res = parse_prerequisite_text_rules(boilerplate)
            self.assertEqual(empty_res, {"root_group": {"type": "AND", "courses": []}})

    def test_comma_and_precedence_multi_suffix_and_spaceless_codes(self):
        am20 = parse_prerequisite_text_rules("MATH 19B or MATH 20B, and AM 10 or MATH 21.")
        self.assertEqual(am20["root_group"]["type"], "AND")
        self.assertEqual(len(am20["root_group"]["courses"]), 2)

        bme21l = parse_prerequisite_text_rules(
            "CHEM 1M or CHEM 3B, or CHEM 4BL. Enrollment is restricted to bioengineering majors."
        )
        self.assertEqual(bme21l["root_group"]["type"], "OR")
        bme_codes = {o["course"] for o in bme21l["root_group"]["options"] if o["type"] == "COURSE"}
        self.assertIn("CHEM 4BL", bme_codes)

        biol130l = parse_prerequisite_text_rules("BIOL130.")
        self.assertEqual(
            biol130l["root_group"]["courses"],
            [{"type": "COURSE", "course": "BIOL 130"}],
        )

    def test_parse_prerequisites_from_db_ignores_discussion_shadowing(self):
        with tempfile.TemporaryDirectory() as td:
            db_path = os.path.join(td, "catalog.db")
            out_json = os.path.join(td, "dag.json")
            init_db(db_path)

            # DISCUSSION row inserted FIRST with raw_prereqs=None (reproduces CSE 30 bug)
            insert_course(
                {
                    "course_code": "CSE 30",
                    "section": "01A",
                    "title": "Prog Abs Python",
                    "section_type": "DISCUSSION",
                    "raw_prereqs": None,
                },
                db_path=db_path,
            )
            insert_course(
                {
                    "course_code": "CSE 30",
                    "section": "01",
                    "title": "Prog Abs Python",
                    "section_type": "LECTURE",
                    "raw_prereqs": "CSE 20 or BME 160.",
                },
                db_path=db_path,
            )

            dag = parse_prerequisites_from_db(
                db_path=db_path, output_json_path=out_json, use_offline_parser=True
            )
            self.assertIn("CSE 30", dag)
            self.assertEqual(dag["CSE 30"]["root_group"]["type"], "OR")
            self.assertEqual(
                dag["CSE 30"]["root_group"]["options"],
                [{"type": "COURSE", "course": "CSE 20"}, {"type": "COURSE", "course": "BME 160"}],
            )

    def test_pydantic_other_option_model(self):
        model = Prerequisite(
            root_group=AndGroup(
                courses=[
                    OrGroup(
                        options=[
                            CourseOption(course="MATH 3"),
                            OtherOption(description="score of 400 or higher on MPE"),
                        ]
                    )
                ]
            )
        )
        dumped = model.model_dump()
        self.assertEqual(dumped["root_group"]["courses"][0]["options"][1]["type"], "OTHER")
