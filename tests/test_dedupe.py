import json
import unittest
from pathlib import Path

from _util import TempDirMixin, case, run, write_jsonl

import dedupe as d

LINE = "Hi, my ID is 120934. I want to book a session for Friday evening at seven, please."


class DedupeTests(TempDirMixin, unittest.TestCase):
    def test_exact_duplicate_ignores_case_and_punctuation(self):
        a = case(id="a", turns=[{"text": LINE}])
        b = case(id="b", turns=[{"text": LINE.upper().replace(",", "")}])
        kept, removed = d.dedupe([a, b])
        self.assertEqual([c["id"] for c in kept], ["a"])
        self.assertEqual(removed[0]["kind"], "exact")
        self.assertEqual(removed[0]["duplicate_of"], "a")

    def test_near_duplicate(self):
        a = case(id="a", turns=[{"text": LINE}])
        b = case(id="b", turns=[{"text": LINE.replace("please", "please thanks")}])
        kept, removed = d.dedupe([a, b], threshold=0.8)
        self.assertEqual(len(kept), 1)
        self.assertEqual(removed[0]["kind"], "near")
        self.assertGreaterEqual(removed[0]["similarity"], 0.8)

    def test_distinct_cases_kept(self):
        a = case(id="a", turns=[{"text": LINE}])
        b = case(id="b", turns=[{"text": "Cancel booking B-2045, I am not happy with the last session at all."}])
        kept, removed = d.dedupe([a, b])
        self.assertEqual(len(kept), 2)
        self.assertEqual(removed, [])

    def test_same_text_different_markers_is_not_exact(self):
        a = case(id="a", turns=[{"text": LINE}])
        b = case(id="b", turns=[{"text": LINE, "interrupts_agent": True}])
        kept, removed = d.dedupe([a, b], threshold=1.0)
        # not exact (barge-in differs) but heard text is identical -> near at threshold 1.0
        self.assertEqual(removed[0]["kind"], "near")

    def test_languages_not_compared(self):
        a = case(id="a", language="en-IN", turns=[{"text": LINE}])
        b = case(id="b", language="hinglish", turns=[{"text": LINE + " ji"}])
        kept, _ = d.dedupe([a, b])
        self.assertEqual(len(kept), 2)

    def test_approved_case_wins(self):
        a = case(id="a", turns=[{"text": LINE}])
        b = case(id="b", turns=[{"text": LINE}], review_status="approved", reviewed_by="x")
        kept, removed = d.dedupe([a, b])
        self.assertEqual([c["id"] for c in kept], ["b"])
        self.assertEqual(removed[0]["id"], "a")

    def test_indic_scripts_normalise(self):
        hi = "मेरी आईडी 902157 है। मुझे अपना सेशन बदलना है।"
        a = case(id="a", language="hi-IN", turns=[{"text": hi}])
        b = case(id="b", language="hi-IN", turns=[{"text": hi.replace("।", "")}])
        kept, removed = d.dedupe([a, b])
        self.assertEqual(len(kept), 1)
        self.assertEqual(removed[0]["kind"], "exact")
        self.assertIn("ी", d.normalize(hi))  # vowel signs survive normalisation

    def test_cli_default_output_and_dry_run(self):
        src = write_jsonl([case(id="a", turns=[{"text": LINE}]), case(id="b", turns=[{"text": LINE}])], self.tmp)
        r = run("dedupe.py", src, "--dry-run", "--json")
        self.assertEqual(json.loads(r.stdout)["kept"], 1)
        self.assertFalse((Path(self.tmp) / "evals.deduped.jsonl").exists())
        r = run("dedupe.py", src)
        self.assertEqual(r.returncode, 0, r.stderr)
        out = Path(self.tmp) / "evals.deduped.jsonl"
        self.assertEqual(len(out.read_text(encoding="utf-8").splitlines()), 1)
        self.assertIn("removed b (exact duplicate of a)", r.stdout)

    def test_cli_in_place(self):
        src = write_jsonl([case(id="a", turns=[{"text": LINE}]), case(id="b", turns=[{"text": LINE}])], self.tmp)
        run("dedupe.py", src, "--in-place")
        self.assertEqual(len(Path(src).read_text(encoding="utf-8").splitlines()), 1)

    def test_cli_refuses_invalid_json(self):
        src = write_jsonl([case(), "{oops"], self.tmp)
        r = run("dedupe.py", src)
        self.assertEqual(r.returncode, 2)
        self.assertIn("validate.py", r.stderr)


if __name__ == "__main__":
    unittest.main()
