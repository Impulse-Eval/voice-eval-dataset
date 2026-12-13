#!/usr/bin/env python3
"""Export evals.jsonl to CSV, one case per row, for spreadsheets and review.

evals.jsonl stays the source of truth: the CSV is a readable copy. Nested
fields are flattened into text, one item per line inside the cell:
  turns                1. text  [ASR heard: "..."] [pause 9000 ms] [interrupts agent]
  pass_criteria        1. ...
  expected_tool_calls  name(arg="value")   or   NOT CALLED: name
  tool_mocks           name -> error: ...  or   name -> returns {...}

The file is UTF-8 with a byte-order mark so Excel shows Hindi and Tamil
correctly. Cells that start with = + - @ get a leading apostrophe so
spreadsheets do not run them as formulas.

Examples
  python export_csv.py evals.jsonl                 # writes evals.csv next to it
  python export_csv.py evals.jsonl --out review.csv --columns id,failure_type,language,turns,pass_criteria
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import read_jsonl, setup_stdio  # noqa: E402

DEFAULT_COLUMNS = [
    "id", "plan_cell", "intent", "persona", "failure_type", "language", "severity",
    "review_status", "reviewed_by", "caller_goal", "turns", "expected_behavior",
    "pass_criteria", "expected_tool_calls", "tool_mocks", "unknowns", "notes", "source",
]
FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def _json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(", ", ": "))


def format_turns(turns: object) -> str:
    if not isinstance(turns, list):
        return ""
    lines = []
    for i, t in enumerate(turns, start=1):
        if not isinstance(t, dict):
            lines.append(f"{i}. {t}")
            continue
        text = str(t.get("text", "")).strip() or "(silence)"
        parts = [f"{i}. {text}"]
        if isinstance(t.get("asr_text"), str) and t["asr_text"] != t.get("text"):
            parts.append(f'[ASR heard: "{t["asr_text"]}"]')
        if t.get("pause_before_ms"):
            parts.append(f"[pause {t['pause_before_ms']} ms before]")
        if t.get("interrupts_agent") is True:
            parts.append("[interrupts agent]")
        if t.get("note"):
            parts.append(f"({t['note']})")
        lines.append(" ".join(parts))
    return "\n".join(lines)


def format_numbered(items: object) -> str:
    if not isinstance(items, list):
        return ""
    return "\n".join(f"{i}. {x}" for i, x in enumerate(items, start=1))


def format_tool_calls(calls: object) -> str:
    if not isinstance(calls, list):
        return ""
    lines = []
    for call in calls:
        if not isinstance(call, dict):
            lines.append(str(call))
            continue
        name = call.get("name", "?")
        if call.get("expect") == "not_called":
            lines.append(f"NOT CALLED: {name}")
            continue
        args = call.get("arguments") or {}
        arg_text = ", ".join(f"{k}={_json(v)}" for k, v in args.items()) if isinstance(args, dict) else _json(args)
        lines.append(f"{name}({arg_text})")
    return "\n".join(lines)


def format_mocks(mocks: object) -> str:
    if not isinstance(mocks, list):
        return ""
    lines = []
    for m in mocks:
        if not isinstance(m, dict):
            lines.append(str(m))
        elif "error" in m:
            lines.append(f"{m.get('name', '?')} -> error: {m['error']}")
        else:
            lines.append(f"{m.get('name', '?')} -> returns {_json(m.get('returns'))}")
    return "\n".join(lines)


FORMATTERS = {
    "turns": format_turns,
    "pass_criteria": format_numbered,
    "unknowns": format_numbered,
    "expected_tool_calls": format_tool_calls,
    "tool_mocks": format_mocks,
}


def cell(case: dict, column: str) -> str:
    value = case.get(column)
    if column in FORMATTERS:
        text = FORMATTERS[column](value)
    elif value is None:
        text = ""
    elif isinstance(value, (dict, list)):
        text = _json(value)
    else:
        text = str(value)
    if text.startswith(FORMULA_START):
        text = "'" + text
    return text


def to_rows(cases: list[dict], columns: list[str]) -> list[list[str]]:
    return [[cell(c, col) for col in columns] for c in cases]


def write_csv(path: str | Path, cases: list[dict], columns: list[str]) -> None:
    with open(path, "w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(columns)
        writer.writerows(to_rows(cases, columns))


def main(argv: list[str] | None = None) -> int:
    setup_stdio()
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("evals", help="path to evals.jsonl")
    p.add_argument("--out", help="output CSV (default: <name>.csv next to the input)")
    p.add_argument("--columns", help=f"comma list of columns (default: {','.join(DEFAULT_COLUMNS)})")
    args = p.parse_args(argv)

    columns = [c.strip() for c in args.columns.split(",") if c.strip()] if args.columns else DEFAULT_COLUMNS
    if not columns:
        print("export_csv.py: error: --columns is empty", file=sys.stderr)
        return 2
    src = Path(args.evals)
    cases: list[dict] = []
    try:
        for lineno, obj, err in read_jsonl(src):
            if err or not isinstance(obj, dict):
                print(f"export_csv.py: error: {src.name}:{lineno} is not a JSON object. Run validate.py and fix it first.",
                      file=sys.stderr)
                return 2
            cases.append(obj)
    except OSError as exc:
        print(f"export_csv.py: error: {exc}", file=sys.stderr)
        return 2

    out = Path(args.out) if args.out else src.with_suffix(".csv")
    if out.resolve() == src.resolve():
        print("export_csv.py: error: --out must not be the input file", file=sys.stderr)
        return 2
    write_csv(out, cases, columns)
    print(f"{len(cases)} cases -> {out} ({len(columns)} columns)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
