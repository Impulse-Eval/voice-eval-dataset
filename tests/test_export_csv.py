import csv
import unittest
from pathlib import Path

from _util import TempDirMixin, case, run, write_jsonl

import export_csv as x


def read_csv(path):
    raw = Path(path).read_bytes()
    with open(path, encoding="utf-8-sig", newline="") as fh:
        return raw, list(csv.DictReader(fh))


class ExportCsvTests(TempDirMixin, unittest.TestCase):
    def test_turn_markers_are_readable(self):
        turns = [
            {"text": "fifteenth", "asr_text": "fiftieth"},
            {"text": "", "pause_before_ms": 9000},
            {"text": "wait", "interrupts_agent": True, "note": "fast"},
        ]
        self.assertEqual(
            x.format_turns(turns),
            '1. fifteenth [ASR heard: "fiftieth"]\n2. (silence) [pause 9000 ms before]\n3. wait [interrupts agent] (fast)',
        )

    def test_tool_calls_and_mocks(self):
        calls = [{"name": "book_slot", "arguments": {"date": "Friday", "n": 2}}, {"name": "cancel_booking", "expect": "not_called"}]
        self.assertEqual(x.format_tool_calls(calls), 'book_slot(date="Friday", n=2)\nNOT CALLED: cancel_booking')
        mocks = [{"name": "book_slot", "error": "timeout"}, {"name": "book_slot", "returns": {"ok": True}}]
        self.assertEqual(x.format_mocks(mocks), 'book_slot -> error: timeout\nbook_slot -> returns {"ok": true}')

    def test_formula_cells_are_neutralised(self):
        self.assertEqual(x.cell(case(caller_goal="=HYPERLINK(1)"), "caller_goal"), "'=HYPERLINK(1)")
        self.assertEqual(x.cell(case(), "id"), "t-001")

    def test_cli_writes_utf8_bom_csv_with_indic_text(self):
        hi = "मेरी आईडी 902157 है"
        src = write_jsonl([case(), case(id="t-002", language="hi-IN", turns=[{"text": hi}],
                                       unknowns=["Max reschedules?"])], self.tmp)
        r = run("export_csv.py", src)
        self.assertEqual(r.returncode, 0, r.stderr)
        raw, rows = read_csv(Path(self.tmp) / "evals.csv")
        self.assertTrue(raw.startswith(b"\xef\xbb\xbf"))
        self.assertEqual(len(rows), 2)
        self.assertEqual(list(rows[0])[:3], ["id", "plan_cell", "intent"])
        self.assertEqual(rows[1]["turns"], f"1. {hi}")
        self.assertEqual(rows[1]["unknowns"], "1. Max reschedules?")
        self.assertEqual(rows[0]["pass_criteria"].count("\n"), 1)

    def test_cli_custom_columns(self):
        src = write_jsonl([case()], self.tmp)
        out = str(Path(self.tmp) / "small.csv")
        run("export_csv.py", src, "--out", out, "--columns", "id,failure_type")
        _, rows = read_csv(out)
        self.assertEqual(rows, [{"id": "t-001", "failure_type": "self_correction"}])

    def test_cli_refuses_invalid_json_and_overwriting_input(self):
        bad = write_jsonl([case(), "{oops"], self.tmp, "bad.jsonl")
        self.assertEqual(run("export_csv.py", bad).returncode, 2)
        good = write_jsonl([case()], self.tmp, "good.jsonl")
        self.assertEqual(run("export_csv.py", good, "--out", good).returncode, 2)


if __name__ == "__main__":
    unittest.main()
