"""The shipped mock-interview example must pass its own pipeline."""

import json
import unittest
from collections import Counter

from _util import EXAMPLE

import dedupe
import report
import validate
from _common import FAILURE_TYPES, load_cases, load_tools


class ExampleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.evals = EXAMPLE / "evals.jsonl"
        cls.cases = [c for _, c in load_cases(cls.evals)]
        cls.plan = json.loads((EXAMPLE / "plan.json").read_text(encoding="utf-8"))
        cls.tools = load_tools(EXAMPLE / "tools.json")

    def test_fifty_cases(self):
        self.assertEqual(len(self.cases), 50)

    def test_validates_with_tools_and_plan(self):
        v = validate.validate(str(self.evals), str(EXAMPLE / "tools.json"), str(EXAMPLE / "plan.json"))
        self.assertEqual([i.render("evals.jsonl") for i in v.issues], [])

    def test_no_duplicates(self):
        _, removed = dedupe.dedupe(self.cases, 0.8)
        self.assertEqual(removed, [])

    def test_report_has_no_gaps(self):
        _, gaps = report.build_report(self.cases, self.plan, self.tools)
        self.assertEqual(gaps, [])

    def test_coverage(self):
        self.assertEqual(Counter(c["failure_type"] for c in self.cases), {ft: 5 for ft in FAILURE_TYPES})
        self.assertEqual(set(c["language"] for c in self.cases), {"en-IN", "hi-IN", "hinglish", "ta-IN"})

    def test_review_status(self):
        # Only the 10 cases a human approved are marked reviewed; the rest stay unreviewed.
        approved = {c["id"] for c in self.cases if c["review_status"] == "approved"}
        self.assertEqual(approved, {"mi-003", "mi-013", "mi-014", "mi-017", "mi-026",
                                    "mi-030", "mi-031", "mi-036", "mi-037", "mi-039"})
        for c in self.cases:
            if c["review_status"] == "approved":
                self.assertTrue(c.get("reviewed_by", "").strip(), c["id"])
            else:
                self.assertEqual(c["review_status"], "unreviewed", c["id"])

    def test_each_case_has_goal_and_turns(self):
        for c in self.cases:
            self.assertTrue(c["caller_goal"].strip() and c["turns"], c["id"])

    def test_csv_export_is_current(self):
        import csv
        import export_csv
        with open(EXAMPLE / "evals.csv", encoding="utf-8-sig", newline="") as fh:
            rows = list(csv.reader(fh))
        expected = [export_csv.DEFAULT_COLUMNS] + export_csv.to_rows(self.cases, export_csv.DEFAULT_COLUMNS)
        self.assertEqual(rows, expected, "evals.csv is stale: re-run export_csv.py")

    def test_scripts_match_hindi_and_tamil(self):
        for c in self.cases:
            text = " ".join(t["text"] for t in c["turns"])
            if c["language"] == "hi-IN":
                self.assertRegex(text, "[ऀ-ॿ]", c["id"])
            if c["language"] == "ta-IN":
                self.assertRegex(text, "[஀-௿]", c["id"])


if __name__ == "__main__":
    unittest.main()
