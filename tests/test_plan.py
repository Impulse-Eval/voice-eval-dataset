import json
import unittest
from collections import Counter
from pathlib import Path

from _util import TempDirMixin, run

import plan as plan_mod
from _common import FAILURE_TYPES


def dims(intents="a,b,c", personas="p1,p2", failures=None, languages="en-IN"):
    ns = type("NS", (), {})()
    ns.intents, ns.intents_file = intents, None
    ns.personas, ns.personas_file = personas, None
    ns.failure_types, ns.languages = failures, languages
    return plan_mod.build_dimensions(ns)


class PlanTests(TempDirMixin, unittest.TestCase):
    def test_balanced_failure_types_at_default_count(self):
        p = plan_mod.build_plan(dims(), 50)
        counts = Counter(c["failure_type"] for c in p["cells"])
        self.assertEqual(set(counts), set(FAILURE_TYPES))
        self.assertTrue(all(v == 5 for v in counts.values()), counts)

    def test_every_value_covered_and_batches(self):
        p = plan_mod.build_plan(dims(languages="en-IN,hi-IN,hinglish,ta-IN"), 50, batch_size=10)
        for d in ("intent", "persona", "language"):
            self.assertTrue(all(x["planned"] > 0 for x in p["dimensions"][d]), d)
        self.assertEqual(Counter(c["batch"] for c in p["cells"]), {1: 10, 2: 10, 3: 10, 4: 10, 5: 10})
        self.assertEqual(len({c["cell_id"] for c in p["cells"]}), 50)

    def test_pairwise_failure_by_language(self):
        p = plan_mod.build_plan(dims(languages="en-IN,hinglish"), 40)
        pairs = Counter((c["failure_type"], c["language"]) for c in p["cells"])
        self.assertEqual(len(pairs), 20)  # every failure type in both languages

    def test_deterministic(self):
        a = plan_mod.build_plan(dims(), 30, seed=3)
        b = plan_mod.build_plan(dims(), 30, seed=3)
        self.assertEqual(a["cells"], b["cells"])

    def test_weights(self):
        p = plan_mod.build_plan(dims(languages="en-IN:3,ta-IN:1"), 40)
        counts = Counter(c["language"] for c in p["cells"])
        self.assertEqual(counts["en-IN"], 30)
        self.assertEqual(counts["ta-IN"], 10)

    def test_language_aliases(self):
        d = dims(languages="english,Hindi,tamil")
        self.assertEqual([v for v, _ in d["language"]], ["en-IN", "hi-IN", "ta-IN"])

    def test_errors(self):
        with self.assertRaisesRegex(plan_mod.PlanError, "unknown failure type"):
            dims(failures="asr_error,bogus")
        with self.assertRaisesRegex(plan_mod.PlanError, "unknown language"):
            dims(languages="klingon")
        with self.assertRaisesRegex(plan_mod.PlanError, "no intents"):
            dims(intents="")
        with self.assertRaisesRegex(plan_mod.PlanError, "duplicate"):
            dims(intents="a,a")

    def test_warning_when_count_too_small(self):
        p = plan_mod.build_plan(dims(), 5)
        self.assertTrue(any("failure_type" in w for w in p["warnings"]))

    def test_cli_writes_json_and_markdown(self):
        out = str(Path(self.tmp) / "plan.json")
        r = run("plan.py", "--intents", "x,y", "--personas", "p", "--languages", "hinglish", "--count", "12", "--out", out)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("## Batch 2", r.stdout)
        data = json.loads(Path(out).read_text(encoding="utf-8"))
        self.assertEqual(len(data["cells"]), 12)

    def test_cli_error_exit_code(self):
        r = run("plan.py", "--personas", "p")
        self.assertEqual(r.returncode, 2)
        self.assertIn("no intents", r.stderr)


if __name__ == "__main__":
    unittest.main()
