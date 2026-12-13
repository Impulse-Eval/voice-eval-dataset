#!/usr/bin/env python3
"""Write a Markdown coverage summary for an evals.jsonl file.

Shows counts by failure type, language, intent, persona, severity and review
status; a failure type x language matrix; coverage gaps (against plan.json if
given); tools never exercised; unknowns the generator flagged; and a
stratified sample of cases for human review.

Exit codes: 0 = report written, 3 = gaps found and --fail-on-gaps set, 2 = bad usage.

Examples
  python report.py evals.jsonl
  python report.py evals.jsonl --plan plan.json --tools tools.json --out report.md
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import (  # noqa: E402
    FAILURE_TYPES,
    LANGUAGES,
    REVIEW_STATUSES,
    SEVERITIES,
    counter_table,
    load_tools,
    read_jsonl,
    setup_stdio,
)

LOW_SHARE = 0.5  # a value is a gap if it has < 50% of its target count


def _first_line(case: dict, limit: int = 80) -> str:
    for t in case.get("turns") or []:
        if isinstance(t, dict) and isinstance(t.get("text"), str) and t["text"].strip():
            text = t["text"].strip().replace("|", "/").replace("\n", " ")
            return text if len(text) <= limit else text[: limit - 1] + "…"
    return "(silence)"


def review_sample(cases: list[dict], n: int, seed: int = 7) -> list[dict]:
    """Pick n cases spread across failure types, preferring unreviewed and severe ones."""
    rng = random.Random(seed)
    sev_rank = {s: i for i, s in enumerate(SEVERITIES)}
    by_ft: dict[str, list[dict]] = defaultdict(list)
    for c in cases:
        by_ft[str(c.get("failure_type"))].append(c)
    for group in by_ft.values():
        rng.shuffle(group)
        group.sort(key=lambda c: (c.get("review_status") != "unreviewed", sev_rank.get(c.get("severity"), 9)))
    order = sorted(by_ft, key=lambda ft: (list(FAILURE_TYPES).index(ft) if ft in FAILURE_TYPES else 99, ft))
    picked: list[dict] = []
    seen_langs: Counter = Counter()
    while len(picked) < n and any(by_ft[ft] for ft in order):
        for ft in order:
            if len(picked) >= n:
                break
            group = by_ft[ft]
            if not group:
                continue
            # prefer a language we have shown least so far
            group.sort(key=lambda c: seen_langs[c.get("language")])
            c = group.pop(0)
            seen_langs[c.get("language")] += 1
            picked.append(c)
    return picked


def build_report(cases: list[dict], plan: dict | None = None, tools: dict | None = None,
                 sample: int = 10, seed: int = 7, skipped: int = 0, title: str = "evals.jsonl") -> tuple[str, list[str]]:
    n = len(cases)
    ft = Counter(str(c.get("failure_type")) for c in cases)
    lang = Counter(str(c.get("language")) for c in cases)
    intent = Counter(str(c.get("intent")) for c in cases)
    persona = Counter(str(c.get("persona")) for c in cases)
    sev = Counter(str(c.get("severity")) for c in cases)
    status = Counter(str(c.get("review_status")) for c in cases)

    if plan:
        dims = {d: [x["value"] for x in plan["dimensions"][d]] for d in plan["dimensions"]}
        targets = {d: {x["value"]: x["target"] * n / plan["count"] for x in plan["dimensions"][d]} for d in dims}
    else:
        langs_used = [l for l in LANGUAGES if lang[l]] or ["en-IN"]
        dims = {"failure_type": list(FAILURE_TYPES), "language": langs_used,
                "intent": sorted(intent), "persona": sorted(persona)}
        targets = {d: {v: n / len(vs) for v in vs} for d, vs in dims.items() if vs}

    ft_order = dims.get("failure_type", list(FAILURE_TYPES))
    lang_order = dims.get("language", sorted(lang))
    extra_ft = sorted(k for k in ft if k not in ft_order)
    extra_lang = sorted(k for k in lang if k not in lang_order)

    out: list[str] = [f"# Coverage report: {title}", ""]
    out.append(f"- **Cases:** {n}" + (f" ({skipped} unreadable lines skipped: run validate.py)" if skipped else ""))
    out.append("- **Review status:** " + ", ".join(f"{s} {status.get(s, 0)}" for s in REVIEW_STATUSES))
    out.append("- **Severity:** " + ", ".join(f"{s} {sev.get(s, 0)}" for s in SEVERITIES))
    if plan:
        out.append(f"- **Plan:** {plan['count']} cells, seed {plan.get('seed')}")
    out.append("")

    # Matrix
    cols = lang_order + extra_lang
    out += ["## Failure type x language", "", "| failure_type | " + " | ".join(cols) + " | total |",
            "|---|" + "---:|" * (len(cols) + 1)]
    matrix = Counter((str(c.get("failure_type")), str(c.get("language"))) for c in cases)
    for f in ft_order + extra_ft:
        cells = [str(matrix[(f, l)]) if matrix[(f, l)] else "·" for l in cols]
        total = f"**{ft[f]}**" if ft[f] else "**0**"
        out.append(f"| {f} | " + " | ".join(cells) + f" | {total} |")
    out.append("| **total** | " + " | ".join(str(lang[l]) for l in cols) + f" | {n} |")
    out.append("")

    out += ["## Intents", "", counter_table(intent, ("intent", "cases"), dims.get("intent")), ""]
    out += ["## Personas", "", counter_table(persona, ("persona", "cases"), dims.get("persona")), ""]

    # Gaps
    gaps: list[str] = []
    for d, label in (("failure_type", "Failure type"), ("language", "Language"), ("intent", "Intent"), ("persona", "Persona")):
        counts = {"failure_type": ft, "language": lang, "intent": intent, "persona": persona}[d]
        for v in dims.get(d, []):
            target = targets.get(d, {}).get(v, 0)
            have = counts.get(v, 0)
            if have == 0:
                gaps.append(f"{label} `{v}` has no cases (target {target:.0f}).")
            elif target >= 2 and have < LOW_SHARE * target:
                gaps.append(f"{label} `{v}` has {have} cases, under half its target of {target:.0f}.")
    for f in extra_ft:
        gaps.append(f"Failure type `{f}` is not a known failure type.")
    if plan:
        filled = {c.get("plan_cell") for c in cases if c.get("plan_cell")}
        missing = [cell["cell_id"] for cell in plan["cells"] if cell["cell_id"] not in filled]
        if missing:
            shown = ", ".join(missing[:25]) + (" …" if len(missing) > 25 else "")
            gaps.append(f"{len(missing)} plan cells have no case: {shown}")
    unused_tools: list[str] = []
    if tools is not None:
        used = set()
        for c in cases:
            for call in c.get("expected_tool_calls") or []:
                if isinstance(call, dict) and call.get("expect", "called") == "called":
                    used.add(call.get("name"))
            for m in c.get("tool_mocks") or []:
                if isinstance(m, dict):
                    used.add(m.get("name"))
        unused_tools = sorted(t for t in tools if t not in used)
        if unused_tools:
            gaps.append("Tools never exercised: " + ", ".join(f"`{t}`" for t in unused_tools) + ".")
    out += ["## Gaps", ""]
    out += [f"- {g}" for g in gaps] if gaps else ["- None found."]
    out.append("")

    # Unknowns
    unknowns: dict[str, list[str]] = defaultdict(list)
    for c in cases:
        for u in c.get("unknowns") or []:
            if isinstance(u, str) and u.strip():
                unknowns[u.strip()].append(str(c.get("id")))
    out += ["## Unknowns flagged by the generator", ""]
    if unknowns:
        out.append("These are rules or tools the system prompt does not define. Confirm them with the agent owner.")
        out.append("")
        for u, ids in sorted(unknowns.items(), key=lambda kv: (-len(kv[1]), kv[0])):
            out.append(f"- {u} (cases: {', '.join(ids)})")
    else:
        out.append("- None.")
    out.append("")

    # Review sample
    picked = review_sample(cases, sample, seed)
    out += [f"## Sample for human review ({len(picked)} cases)", "",
            "| id | failure_type | language | intent | severity | first caller line |", "|---|---|---|---|---|---|"]
    for c in picked:
        out.append(f"| {c.get('id')} | {c.get('failure_type')} | {c.get('language')} | {c.get('intent')} | "
                   f"{c.get('severity')} | {_first_line(c)} |")
    out.append("")
    unreviewed = status.get("unreviewed", 0)
    out.append(f"{unreviewed} of {n} cases are unreviewed. Only a human reviewer may set review_status.")
    out.append("")
    return "\n".join(out), gaps


def main(argv: list[str] | None = None) -> int:
    setup_stdio()
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("evals", help="path to evals.jsonl")
    p.add_argument("--plan", help="plan.json from plan.py (targets and plan cells)")
    p.add_argument("--tools", help="tool list JSON (finds tools never exercised)")
    p.add_argument("--out", help="write Markdown here as well as to stdout")
    p.add_argument("--sample", type=int, default=10, help="cases to pick for human review (default 10)")
    p.add_argument("--seed", type=int, default=7)
    p.add_argument("--fail-on-gaps", action="store_true", help="exit 3 if any gap is found")
    args = p.parse_args(argv)

    try:
        cases, skipped = [], 0
        for _, obj, err in read_jsonl(args.evals):
            if err or not isinstance(obj, dict):
                skipped += 1
            else:
                cases.append(obj)
        plan = json.loads(Path(args.plan).read_text(encoding="utf-8-sig")) if args.plan else None
        tools = load_tools(args.tools) if args.tools else None
    except (OSError, ValueError) as exc:
        print(f"report.py: error: {exc}", file=sys.stderr)
        return 2

    md, gaps = build_report(cases, plan, tools, args.sample, args.seed, skipped, Path(args.evals).name)
    print(md, end="")
    if args.out:
        Path(args.out).write_text(md, encoding="utf-8", newline="\n")
    return 3 if (gaps and args.fail_on_gaps) else 0


if __name__ == "__main__":
    sys.exit(main())
