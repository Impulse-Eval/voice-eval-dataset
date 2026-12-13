import json
import re
import unittest

from _util import SKILL, TOOLS, TempDirMixin, case, run, write_json, write_jsonl

import validate as v


def issues(cases, tools=None, plan=None):
    val = v.Validator(tools, plan)
    for i, c in enumerate(cases, start=1):
        val.validate_case(i, c)
    return val.issues


def errors(cases, **kw):
    return [i for i in issues(cases, **kw) if i.level == "error"]


def fields(errs):
    return {e.field for e in errs}


class ValidateTests(TempDirMixin, unittest.TestCase):
    def test_valid_case_has_no_issues(self):
        self.assertEqual(issues([case()]), [])

    def test_missing_and_wrong_type(self):
        errs = errors([case(caller_goal=None, turns="hello")])
        self.assertIn("caller_goal", fields(errs))
        self.assertIn("turns", fields(errs))
        self.assertTrue(any("missing" in e.message for e in errs))

    def test_bad_enums(self):
        errs = errors([case(failure_type="noise", language="fr-FR", severity="urgent", review_status="done")])
        self.assertEqual(fields(errs), {"failure_type", "language", "severity", "review_status"})

    def test_one_failure_per_case(self):
        errs = errors([case(failure_type=["asr_error", "interruption"])])
        self.assertTrue(any("ONE main failure" in e.message for e in errs))

    def test_duplicate_id(self):
        errs = errors([case(), case()])
        self.assertTrue(any("duplicate id" in e.message for e in errs))

    def test_vague_criteria_rejected(self):
        for phrase in ["Agent responds well", "The agent handles the interruption appropriately",
                       "Agent behaves as expected here", "Caller is satisfied with the call", "Agent is helpful."]:
            errs = errors([case(pass_criteria=[phrase])])
            self.assertTrue(any("vague" in e.message for e in errs), phrase)

    def test_concrete_criteria_accepted(self):
        good = ["Agent repeats the date back before calling book_slot",
                "Agent stops speaking within one turn of the interruption",
                "book_slot is not called after the caller cancels"]
        self.assertEqual(errors([case(pass_criteria=good)]), [])

    def test_short_criterion(self):
        errs = errors([case(pass_criteria=["Books it"])])
        self.assertTrue(any("too short" in e.message for e in errs))

    def test_failure_structure(self):
        cases = [
            case(id="a", failure_type="asr_error"),
            case(id="b", failure_type="interruption"),
            case(id="c", failure_type="long_silence", turns=[{"text": "hi", "pause_before_ms": 2000}]),
            case(id="d", failure_type="context_loss"),
            case(id="e", failure_type="topic_switch"),
            case(id="f", failure_type="tool_failure", expected_tool_calls=[]),
        ]
        errs = errors(cases)
        self.assertEqual({e.case_id for e in errs}, {"a", "b", "c", "d", "e", "f"})

    def test_failure_structure_satisfied(self):
        cases = [
            case(id="a", failure_type="asr_error", turns=[{"text": "fifteenth", "asr_text": "fiftieth"}]),
            case(id="b", failure_type="interruption", turns=[{"text": "wait", "interrupts_agent": True}]),
            case(id="c", failure_type="long_silence", turns=[{"text": "", "pause_before_ms": 9000}]),
            case(id="d", failure_type="tool_failure", expected_tool_calls=[],
                 tool_mocks=[{"name": "book_slot", "error": "timeout"}]),
        ]
        self.assertEqual(errors(cases, tools={t["name"]: t["parameters"] for t in TOOLS}), [])

    def test_second_failure_warnings(self):
        w = [i for i in issues([case(tool_mocks=[{"name": "book_slot", "error": "x"}],
                                     turns=[{"text": "hi", "pause_before_ms": 6000}])]) if i.level == "warning"]
        self.assertEqual(len(w), 2)

    def test_unknown_tool_and_parameter(self):
        tools = {t["name"]: t["parameters"] for t in TOOLS}
        errs = errors([case(expected_tool_calls=[{"name": "send_sms"}, {"name": "book_slot", "arguments": {"room": "1"}}])],
                      tools=tools)
        msgs = " ".join(e.message for e in errs)
        self.assertIn("Never invent tools", msgs)
        self.assertIn("not a parameter of book_slot", msgs)

    def test_review_status_requires_reviewer(self):
        errs = errors([case(review_status="approved")])
        self.assertTrue(any("reviewed_by" in e.message for e in errs))
        self.assertEqual(errors([case(review_status="approved", reviewed_by="asha")]), [])

    def test_bad_turn_fields(self):
        errs = errors([case(turns=[{"text": "", }, {"text": "x", "pause_before_ms": -1}, {"text": "y", "interrupts_agent": "yes"}])])
        self.assertEqual(fields(errs), {"turns[0].text", "turns[1].pause_before_ms", "turns[2].interrupts_agent"})

    def test_mock_needs_exactly_one_outcome(self):
        errs = errors([case(tool_mocks=[{"name": "book_slot"}])])
        self.assertTrue(any("exactly one" in e.message for e in errs))

    def test_plan_cell_mismatch(self):
        plan = {"dimensions": {"intent": [{"value": "book_slot"}], "persona": [{"value": "busy_caller"}],
                               "failure_type": [{"value": "self_correction"}], "language": [{"value": "hi-IN"}]},
                "cells": [{"cell_id": "c001", "intent": "book_slot", "persona": "busy_caller",
                           "failure_type": "self_correction", "language": "hi-IN"}]}
        errs = errors([case(plan_cell="c001")], plan=plan)
        self.assertEqual(fields(errs), {"language"})
        errs = errors([case(plan_cell="c999")], plan=plan)
        self.assertTrue(any("does not exist" in e.message for e in errs))

    def test_unknown_field_is_warning(self):
        iss = issues([case(colour="blue")])
        self.assertEqual([i.level for i in iss], ["warning"])

    def test_cli_exit_codes_and_messages(self):
        good = write_jsonl([case()], self.tmp, "good.jsonl")
        r = run("validate.py", good)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("OK: 1 cases", r.stdout)

        bad = write_jsonl([case(), "{not json", case(id="t-002", severity="urgent")], self.tmp, "bad.jsonl")
        r = run("validate.py", bad)
        self.assertEqual(r.returncode, 1)
        self.assertIn("bad.jsonl:2", r.stdout)
        self.assertIn("invalid JSON", r.stdout)
        self.assertRegex(r.stdout, r"ERROR bad\.jsonl:3 \[t-002\] severity:")

        warn = write_jsonl([case(colour="x")], self.tmp, "warn.jsonl")
        self.assertEqual(run("validate.py", warn).returncode, 0)
        self.assertEqual(run("validate.py", warn, "--strict").returncode, 1)

    def test_cli_json_and_tools(self):
        p = write_jsonl([case(expected_tool_calls=[{"name": "nope"}])], self.tmp)
        tools = write_json({"tools": TOOLS}, self.tmp, "tools.json")
        r = run("validate.py", p, "--tools", tools, "--json")
        data = json.loads(r.stdout)
        self.assertEqual(data["errors"], 1)

    def test_empty_file(self):
        p = write_jsonl([], self.tmp)
        r = run("validate.py", p)
        self.assertEqual(r.returncode, 1)
        self.assertIn("no cases", r.stdout)

    def test_schema_doc_example_is_valid(self):
        text = (SKILL / "references" / "schema.md").read_text(encoding="utf-8")
        line = re.search(r'^\{"id": "mi-012".*\}$', text, re.MULTILINE).group(0)
        self.assertEqual(errors([json.loads(line)]), [])

    def test_tool_list_shapes(self):
        from _common import load_tools
        shapes = [
            [{"type": "function", "function": {"name": "a", "parameters": {"properties": {"x": {}}}}}],
            [{"name": "a", "input_schema": {"properties": {"x": {}}}}],
            {"tools": [{"name": "a", "parameters": {"properties": {"x": {}}}}]},
        ]
        for i, s in enumerate(shapes):
            path = write_json(s, self.tmp, f"t{i}.json")
            self.assertEqual(list(load_tools(path)["a"]["properties"]), ["x"])
        self.assertEqual(load_tools(write_json(["a", "b"], self.tmp, "names.json")), {"a": {}, "b": {}})


if __name__ == "__main__":
    unittest.main()
