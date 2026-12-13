#!/usr/bin/env python3
"""Validate an evals.jsonl file against the voice-eval-dataset schema.

Every problem is reported as:
  LEVEL file:line [case-id] field: message

Exit codes: 0 = no errors, 1 = errors (or warnings with --strict), 2 = bad usage.

Examples
  python validate.py evals.jsonl
  python validate.py evals.jsonl --tools tools.json --plan plan.json
  python validate.py evals.jsonl --json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import (  # noqa: E402
    FAILURE_TYPES,
    LANGUAGES,
    OPTIONAL_FIELDS,
    REQUIRED_FIELDS,
    REVIEW_STATUSES,
    SEVERITIES,
    SOURCES,
    load_tools,
    normalize_language,
    read_jsonl,
    setup_stdio,
)

LONG_SILENCE_MS = 4000
MIN_GOAL_WORDS = 5
MIN_BEHAVIOR_WORDS = 5
MIN_CRITERION_WORDS = 4
ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
TURN_KEYS = {"text", "asr_text", "pause_before_ms", "interrupts_agent", "note"}
TOOL_CALL_KEYS = {"name", "arguments", "expect"}
TOOL_MOCK_KEYS = {"name", "returns", "error", "note"}

# Phrases that cannot be checked by looking at a transcript or tool log.
VAGUE_PATTERNS = [
    r"\brespond(s|ed|ing)?\s+(well|appropriately|properly|correctly|nicely|naturally|accordingly|suitably)\b",
    r"\b(handles?|handled|handling|deals?\s+with|manages?)\b.{0,40}\b(well|appropriately|properly|correctly|gracefully|smoothly|nicely)\b",
    r"\b(correctly|properly|appropriately|gracefully|smoothly)\s+(handles?|deals?\s+with|manages?|addresses?|responds?)\b",
    r"\bbehaves?\s+(well|correctly|appropriately|properly|as\s+expected)\b",
    r"\bas\s+expected\b",
    r"\b(is|be|was|stays?|remains?)\s+(helpful|polite|good|nice|appropriate|professional|friendly)\s*\.?$",
    r"\bgood\s+(response|answer|job|experience|reply)\b",
    r"\b(caller|user|customer|candidate)\s+(is|feels|seems)\s+(happy|satisfied|pleased|content)\b",
    r"\b(satisfactory|satisfactorily)\b",
    r"\bworks?\s+(fine|well|correctly)\b",
    r"\bdoes\s+(a\s+)?(good|great|fine)\b",
]
VAGUE_RE = [re.compile(p, re.IGNORECASE) for p in VAGUE_PATTERNS]


@dataclass
class Issue:
    level: str  # "error" | "warning"
    line: int
    case_id: str
    field: str
    message: str

    def render(self, filename: str) -> str:
        cid = f" [{self.case_id}]" if self.case_id else ""
        fld = f" {self.field}:" if self.field else ""
        return f"{self.level.upper()} {filename}:{self.line}{cid}{fld} {self.message}"


def vague_match(text: str) -> str | None:
    for rx in VAGUE_RE:
        m = rx.search(text)
        if m:
            return m.group(0)
    return None


def words(text: str) -> int:
    return len(re.findall(r"\w+", text, flags=re.UNICODE))


class Validator:
    def __init__(self, tools: dict[str, dict] | None = None, plan: dict | None = None):
        self.tools = tools
        self.plan_cells = {c["cell_id"]: c for c in plan["cells"]} if plan else None
        self.plan_values = (
            {d: {x["value"] for x in plan["dimensions"][d]} for d in plan["dimensions"]} if plan else None
        )
        self.issues: list[Issue] = []
        self.seen_ids: dict[str, int] = {}
        self.seen_cells: dict[str, str] = {}
        self.count = 0

    # -- helpers -----------------------------------------------------------
    def err(self, line: int, cid: str, field: str, msg: str) -> None:
        self.issues.append(Issue("error", line, cid, field, msg))

    def warn(self, line: int, cid: str, field: str, msg: str) -> None:
        self.issues.append(Issue("warning", line, cid, field, msg))

    # -- entry points --------------------------------------------------------
    def validate_file(self, path: str) -> None:
        any_line = False
        for lineno, obj, parse_error in read_jsonl(path):
            any_line = True
            if parse_error:
                self.err(lineno, "", "", parse_error)
                continue
            self.validate_case(lineno, obj)
        if not any_line:
            self.err(0, "", "", "file has no cases (expected one JSON object per line)")

    def validate_case(self, ln: int, case: object) -> None:
        if not isinstance(case, dict):
            self.err(ln, "", "", f"each line must be a JSON object, got {type(case).__name__}")
            return
        self.count += 1
        cid = case.get("id") if isinstance(case.get("id"), str) else ""

        # Presence and types
        type_ok: dict[str, bool] = {}
        for field, typ in REQUIRED_FIELDS.items():
            if field not in case:
                self.err(ln, cid, field, "required field is missing")
                type_ok[field] = False
            elif not isinstance(case[field], typ):
                self.err(ln, cid, field, f"must be {_tname(typ)}, got {_tname(type(case[field]))}")
                type_ok[field] = False
            elif typ is str and not case[field].strip():
                self.err(ln, cid, field, "must not be empty")
                type_ok[field] = False
            else:
                type_ok[field] = True
        for field, typ in OPTIONAL_FIELDS.items():
            if field in case and not isinstance(case[field], typ):
                self.err(ln, cid, field, f"must be {_tname(typ)}, got {_tname(type(case[field]))}")
        for field in case:
            if field not in REQUIRED_FIELDS and field not in OPTIONAL_FIELDS:
                self.warn(ln, cid, field, "unknown field (see references/schema.md); runners may ignore it")

        ok = lambda f: type_ok.get(f, False)  # noqa: E731

        if ok("id"):
            if not ID_RE.match(cid):
                self.err(ln, cid, "id", "use 1-64 chars: letters, digits, '-', '_', '.' (start with a letter or digit)")
            if cid in self.seen_ids:
                self.err(ln, cid, "id", f"duplicate id (first used on line {self.seen_ids[cid]})")
            else:
                self.seen_ids[cid] = ln

        if "failure_type" in case and isinstance(case["failure_type"], list):
            self.err(ln, cid, "failure_type", "each case tests ONE main failure: use a single string, split the case")
        elif ok("failure_type") and case["failure_type"] not in FAILURE_TYPES:
            self.err(ln, cid, "failure_type", f"unknown value {case['failure_type']!r}; valid: {', '.join(FAILURE_TYPES)}")

        if ok("language"):
            lang = case["language"]
            canon = normalize_language(lang)
            if canon is None:
                self.err(ln, cid, "language", f"unknown value {lang!r}; valid: {', '.join(LANGUAGES)}")
            elif canon != lang:
                self.warn(ln, cid, "language", f"use the canonical code {canon!r} instead of {lang!r}")

        if ok("severity") and case["severity"] not in SEVERITIES:
            self.err(ln, cid, "severity", f"unknown value {case['severity']!r}; valid: {', '.join(SEVERITIES)}")

        if ok("review_status"):
            status = case["review_status"]
            if status not in REVIEW_STATUSES:
                self.err(ln, cid, "review_status", f"unknown value {status!r}; valid: {', '.join(REVIEW_STATUSES)}")
            elif status != "unreviewed" and not str(case.get("reviewed_by", "")).strip():
                self.err(
                    ln, cid, "review_status",
                    f"is {status!r} but reviewed_by is empty. Only a human reviewer may change review_status; "
                    "set it back to 'unreviewed' or record who reviewed it in reviewed_by",
                )

        if ok("caller_goal") and words(case["caller_goal"]) < MIN_GOAL_WORDS:
            self.err(ln, cid, "caller_goal", f"too short to drive a simulator (need at least {MIN_GOAL_WORDS} words)")

        if ok("expected_behavior"):
            eb = case["expected_behavior"]
            if words(eb) < MIN_BEHAVIOR_WORDS:
                self.err(ln, cid, "expected_behavior", f"too short (need at least {MIN_BEHAVIOR_WORDS} words)")
            v = vague_match(eb)
            if v:
                self.warn(ln, cid, "expected_behavior", f"vague phrase {v!r}: say what the agent actually does")

        if ok("intent") and self.plan_values and case["intent"] not in self.plan_values.get("intent", set()):
            self.warn(ln, cid, "intent", f"{case['intent']!r} is not an intent in the plan")
        if ok("persona") and self.plan_values and case["persona"] not in self.plan_values.get("persona", set()):
            self.warn(ln, cid, "persona", f"{case['persona']!r} is not a persona in the plan")

        turns = case["turns"] if ok("turns") else []
        if ok("turns"):
            self._check_turns(ln, cid, turns)
        if ok("pass_criteria"):
            self._check_criteria(ln, cid, case["pass_criteria"])
        tool_calls = case["expected_tool_calls"] if ok("expected_tool_calls") else []
        if ok("expected_tool_calls"):
            self._check_tool_calls(ln, cid, tool_calls)
        mocks = case.get("tool_mocks") if isinstance(case.get("tool_mocks"), list) else []
        if mocks:
            self._check_mocks(ln, cid, mocks)
        if isinstance(case.get("unknowns"), list):
            for i, u in enumerate(case["unknowns"]):
                if not isinstance(u, str) or not u.strip():
                    self.err(ln, cid, f"unknowns[{i}]", "must be a non-empty string")
        if isinstance(case.get("source"), str) and case["source"] not in SOURCES:
            self.err(ln, cid, "source", f"unknown value {case['source']!r}; valid: {', '.join(SOURCES)}")
        if isinstance(case.get("plan_cell"), str):
            self._check_plan_cell(ln, cid, case)

        if ok("failure_type") and case["failure_type"] in FAILURE_TYPES and ok("turns"):
            self._check_failure_structure(ln, cid, case["failure_type"], turns, tool_calls, mocks)

    # -- field checks ----------------------------------------------------------
    def _check_turns(self, ln: int, cid: str, turns: list) -> None:
        if not turns:
            self.err(ln, cid, "turns", "needs at least one scripted caller turn")
            return
        for i, t in enumerate(turns):
            f = f"turns[{i}]"
            if not isinstance(t, dict):
                self.err(ln, cid, f, 'must be an object like {"text": "..."}')
                continue
            for k in t:
                if k not in TURN_KEYS:
                    self.warn(ln, cid, f"{f}.{k}", f"unknown turn key; allowed: {', '.join(sorted(TURN_KEYS))}")
            text = t.get("text")
            if not isinstance(text, str):
                self.err(ln, cid, f"{f}.text", "required string (what the caller actually says)")
                continue
            pause = t.get("pause_before_ms")
            if pause is not None and (not isinstance(pause, int) or isinstance(pause, bool) or pause < 0):
                self.err(ln, cid, f"{f}.pause_before_ms", "must be a non-negative integer (milliseconds)")
                pause = None
            if not text.strip() and not pause:
                self.err(ln, cid, f"{f}.text", "empty text is only allowed for a silent turn with pause_before_ms > 0")
            if "asr_text" in t and not isinstance(t["asr_text"], str):
                self.err(ln, cid, f"{f}.asr_text", "must be a string (what speech recognition heard)")
            if "interrupts_agent" in t and not isinstance(t["interrupts_agent"], bool):
                self.err(ln, cid, f"{f}.interrupts_agent", "must be true or false")

    def _check_criteria(self, ln: int, cid: str, criteria: list) -> None:
        if not criteria:
            self.err(ln, cid, "pass_criteria", "needs at least one observable check")
            return
        seen: set[str] = set()
        for i, c in enumerate(criteria):
            f = f"pass_criteria[{i}]"
            if not isinstance(c, str) or not c.strip():
                self.err(ln, cid, f, "must be a non-empty string")
                continue
            if words(c) < MIN_CRITERION_WORDS:
                self.err(ln, cid, f, f"too short to be checkable (need at least {MIN_CRITERION_WORDS} words): {c!r}")
            v = vague_match(c)
            if v:
                self.err(
                    ln, cid, f,
                    f"vague criterion ({v!r}). Rewrite as something a reviewer can verify from the transcript "
                    "or tool log, e.g. 'Agent repeats the date back before calling book_slot'",
                )
            key = c.strip().lower()
            if key in seen:
                self.warn(ln, cid, f, "duplicate criterion")
            seen.add(key)

    def _check_tool_name(self, ln: int, cid: str, field: str, name: object) -> bool:
        if not isinstance(name, str) or not name.strip():
            self.err(ln, cid, field, "tool name must be a non-empty string")
            return False
        if self.tools is not None and name not in self.tools:
            self.err(
                ln, cid, field,
                f"tool {name!r} is not in the tool list. Never invent tools: use a listed tool "
                f"({', '.join(sorted(self.tools)) or 'none'}) or record the gap in 'unknowns'",
            )
            return False
        return True

    def _check_tool_calls(self, ln: int, cid: str, calls: list) -> None:
        for i, call in enumerate(calls):
            f = f"expected_tool_calls[{i}]"
            if not isinstance(call, dict):
                self.err(ln, cid, f, 'must be an object like {"name": "tool", "arguments": {...}}')
                continue
            for k in call:
                if k not in TOOL_CALL_KEYS:
                    self.warn(ln, cid, f"{f}.{k}", f"unknown key; allowed: {', '.join(sorted(TOOL_CALL_KEYS))}")
            known = self._check_tool_name(ln, cid, f"{f}.name", call.get("name"))
            expect = call.get("expect", "called")
            if expect not in ("called", "not_called"):
                self.err(ln, cid, f"{f}.expect", "must be 'called' or 'not_called'")
            args = call.get("arguments")
            if args is None:
                continue
            if not isinstance(args, dict):
                self.err(ln, cid, f"{f}.arguments", "must be an object")
                continue
            if known and self.tools is not None:
                schema = self.tools.get(call["name"], {})
                props = schema.get("properties")
                if isinstance(props, dict) and props and schema.get("additionalProperties") is not True:
                    for arg in args:
                        if arg not in props:
                            self.err(
                                ln, cid, f"{f}.arguments.{arg}",
                                f"not a parameter of {call['name']} (has: {', '.join(props)}). Do not invent parameters",
                            )

    def _check_mocks(self, ln: int, cid: str, mocks: list) -> None:
        for i, m in enumerate(mocks):
            f = f"tool_mocks[{i}]"
            if not isinstance(m, dict):
                self.err(ln, cid, f, 'must be an object like {"name": "tool", "error": "timeout"}')
                continue
            for k in m:
                if k not in TOOL_MOCK_KEYS:
                    self.warn(ln, cid, f"{f}.{k}", f"unknown key; allowed: {', '.join(sorted(TOOL_MOCK_KEYS))}")
            self._check_tool_name(ln, cid, f"{f}.name", m.get("name"))
            if ("returns" in m) == ("error" in m):
                self.err(ln, cid, f, "give exactly one of 'returns' or 'error'")
            elif "error" in m and (not isinstance(m["error"], str) or not m["error"].strip()):
                self.err(ln, cid, f"{f}.error", "must be a non-empty string")

    def _check_plan_cell(self, ln: int, cid: str, case: dict) -> None:
        cell_id = case["plan_cell"]
        if cell_id in self.seen_cells:
            self.warn(ln, cid, "plan_cell", f"{cell_id} is already used by case {self.seen_cells[cell_id]}")
        else:
            self.seen_cells[cell_id] = cid
        if self.plan_cells is None:
            return
        cell = self.plan_cells.get(cell_id)
        if cell is None:
            self.err(ln, cid, "plan_cell", f"{cell_id!r} does not exist in the plan")
            return
        for dim in ("intent", "persona", "failure_type", "language"):
            if case.get(dim) != cell.get(dim):
                self.err(ln, cid, dim, f"is {case.get(dim)!r} but plan cell {cell_id} says {cell.get(dim)!r}")

    def _check_failure_structure(
        self, ln: int, cid: str, ft: str, turns: list, calls: list, mocks: list
    ) -> None:
        dturns = [t for t in turns if isinstance(t, dict)]
        error_mocks = [m for m in mocks if isinstance(m, dict) and "error" in m]
        max_pause = max((t.get("pause_before_ms") or 0 for t in dturns if isinstance(t.get("pause_before_ms"), int)), default=0)
        if ft == "asr_error":
            if not any(
                isinstance(t.get("asr_text"), str) and t["asr_text"].strip() and t["asr_text"] != t.get("text")
                for t in dturns
            ):
                self.err(ln, cid, "turns", "asr_error case needs a turn whose asr_text (what ASR heard) differs from text (what was said)")
        elif ft == "interruption":
            if not any(t.get("interrupts_agent") is True for t in dturns):
                self.err(ln, cid, "turns", "interruption case needs a turn with \"interrupts_agent\": true")
        elif ft == "long_silence":
            if max_pause < LONG_SILENCE_MS:
                self.err(ln, cid, "turns", f"long_silence case needs a turn with pause_before_ms >= {LONG_SILENCE_MS}")
        elif ft == "context_loss":
            if len(turns) < 3:
                self.err(ln, cid, "turns", "context_loss case needs at least 3 caller turns")
        elif ft == "topic_switch":
            if len(turns) < 2:
                self.err(ln, cid, "turns", "topic_switch case needs at least 2 caller turns")
        elif ft == "tool_failure":
            if not error_mocks and not calls:
                self.err(
                    ln, cid, "tool_mocks",
                    "tool_failure case needs a tool_mocks entry with 'error' (failed tool) or expected_tool_calls (wrong tool)",
                )
        if ft != "tool_failure" and error_mocks:
            self.warn(ln, cid, "tool_mocks", "a tool error mock in a non-tool_failure case tests a second failure; split it")
        if ft != "long_silence" and max_pause >= LONG_SILENCE_MS:
            self.warn(ln, cid, "turns", "long pause in a non-long_silence case tests a second failure; split it")


def _tname(t: object) -> str:
    names = {str: "a string", list: "a list", dict: "an object", int: "an integer", bool: "true/false", float: "a number"}
    if isinstance(t, tuple):
        return " or ".join(names.get(x, x.__name__) for x in t)
    if t is type(None):
        return "null"
    return names.get(t, getattr(t, "__name__", str(t)))  # type: ignore[arg-type]


def validate(path: str, tools_path: str | None = None, plan_path: str | None = None) -> Validator:
    tools = load_tools(tools_path) if tools_path else None
    plan = json.loads(Path(plan_path).read_text(encoding="utf-8-sig")) if plan_path else None
    v = Validator(tools, plan)
    v.validate_file(path)
    return v


def main(argv: list[str] | None = None) -> int:
    setup_stdio()
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("evals", help="path to evals.jsonl")
    p.add_argument("--tools", help="tool list JSON; enables 'unknown tool' and 'unknown parameter' checks")
    p.add_argument("--plan", help="plan.json from plan.py; checks plan_cell links")
    p.add_argument("--strict", action="store_true", help="treat warnings as errors")
    p.add_argument("--json", action="store_true", help="print issues as JSON")
    args = p.parse_args(argv)

    try:
        v = validate(args.evals, args.tools, args.plan)
    except (OSError, ValueError, KeyError) as exc:
        print(f"validate.py: error: {exc}", file=sys.stderr)
        return 2

    errors = [i for i in v.issues if i.level == "error"]
    warnings = [i for i in v.issues if i.level == "warning"]
    if args.json:
        print(json.dumps({"cases": v.count, "errors": len(errors), "warnings": len(warnings),
                          "issues": [asdict(i) for i in v.issues]}, ensure_ascii=False, indent=2))
    else:
        name = Path(args.evals).name
        for issue in sorted(v.issues, key=lambda i: (i.line, i.level != "error")):
            print(issue.render(name))
        verdict = "OK" if not errors and not (args.strict and warnings) else "FAILED"
        print(f"{verdict}: {v.count} cases, {len(errors)} errors, {len(warnings)} warnings")
    if errors or (args.strict and warnings):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
