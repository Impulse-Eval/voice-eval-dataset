import unittest
from collections import Counter
from pathlib import Path

from _util import TempDirMixin, case, run, write_json, write_jsonl

import report as r
from _common import FAILURE_TYPES


def all_types(n_per=1, lang="en-IN"):
    out = []
    for i, ft in enumerate(FAILURE_TYPES):
        for j in range(n_per):
            out.append(case(id=f"{ft}-{j}", failure_type=ft, language=lang, turns=[{"text": f"line {i} {j}"}]))
    return out


class ReportTests(TempDirMixin, unittest.TestCase):
    def test_missing_failure_type_is_a_gap(self):
        cases = [c for c in all_types() if c["failure_type"] != "code_mixing"]
        md, gaps = r.build_report(cases)
        self.assertTrue(any("`code_mixing` has no cases" in g for g in gaps))
        self.assertIn("| code_mixing |", md)
        self.assertIn("**0**", md)

    def test_full_coverage_has_no_failure_gaps(self):
        md, gaps = r.build_report(all_types(2))
        self.assertFalse([g for g in gaps if "Failure type" in g], gaps)
        self.assertIn("- **Cases:** 20", md)

    def test_plan_cells_and_targets(self):
        plan = {"count": 4, "seed": 7,
                "dimensions": {"intent": [{"value": "book_slot", "target": 4}],
                               "persona": [{"value": "busy_caller", "target": 4}],
                               "failure_type": [{"value": "self_correction", "target": 2}, {"value": "asr_error", "target": 2}],
                               "language": [{"value": "en-IN", "target": 4}]},
                "cells": [{"cell_id": f"c00{i}"} for i in range(1, 5)]}
        cases = [case(id="a", plan_cell="c001"), case(id="b", plan_cell="c002"),
                 case(id="c", plan_cell="c003"), case(id="d", plan_cell="c004")]
        _, gaps = r.build_report(cases, plan=plan)
        self.assertTrue(any("`asr_error` has no cases" in g for g in gaps))
        self.assertFalse(any("plan cells" in g for g in gaps))
        _, gaps = r.build_report(cases[:2], plan=plan)
        self.assertTrue(any("2 plan cells have no case: c003, c004" in g for g in gaps))

    def test_unused_tools(self):
        tools = {"book_slot": {}, "cancel_booking": {}}
        _, gaps = r.build_report([case()], tools=tools)
        self.assertTrue(any("`cancel_booking`" in g and "book_slot`" not in g for g in gaps))

    def test_not_called_does_not_count_as_exercised(self):
        tools = {"book_slot": {}, "cancel_booking": {}}
        c = case(expected_tool_calls=[{"name": "book_slot"}, {"name": "cancel_booking", "expect": "not_called"}])
        _, gaps = r.build_report([c], tools=tools)
        self.assertTrue(any("cancel_booking" in g for g in gaps))

    def test_review_sample_spreads_failure_types(self):
        picked = r.review_sample(all_types(3), 10)
        self.assertEqual(len(picked), 10)
        self.assertEqual(len({c["failure_type"] for c in picked}), 10)

    def test_review_sample_prefers_unreviewed(self):
        cases = [case(id="x", review_status="approved", reviewed_by="z"), case(id="y")]
        self.assertEqual(r.review_sample(cases, 1)[0]["id"], "y")

    def test_review_sample_spreads_languages(self):
        cases = all_types(1, "en-IN") + [dict(c, id=c["id"] + "-ta", language="ta-IN") for c in all_types(1)]
        langs = Counter(c["language"] for c in r.review_sample(cases, 10))
        self.assertEqual(langs, {"en-IN": 5, "ta-IN": 5})

    def test_unknowns_aggregated(self):
        cases = [case(id="a", unknowns=["Max reschedules?"]), case(id="b", unknowns=["Max reschedules?"])]
        md, _ = r.build_report(cases)
        self.assertIn("- Max reschedules? (cases: a, b)", md)

    def test_cli(self):
        src = write_jsonl(all_types(), self.tmp)
        out = str(Path(self.tmp) / "report.md")
        res = run("report.py", src, "--out", out)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertTrue(Path(out).read_text(encoding="utf-8").startswith("# Coverage report"))
        tools = write_json([{"name": "book_slot"}, {"name": "unused_tool"}], self.tmp, "tools.json")
        self.assertEqual(run("report.py", src, "--tools", tools, "--fail-on-gaps").returncode, 3)


if __name__ == "__main__":
    unittest.main()
