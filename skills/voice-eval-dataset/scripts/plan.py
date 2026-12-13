#!/usr/bin/env python3
"""Build a coverage grid: intent x caller persona x failure type x language.

The grid tells the host agent WHICH cases to write. It never writes cases
itself. Selection is deterministic for a given --seed and balances:
  1. each value of each dimension towards its (weighted) target share,
  2. pairwise combinations (e.g. every failure type in every language),
  3. no exact repeats of a full combination while unused ones remain.

Examples
  python plan.py --intents "book_slot,reschedule:2" --personas "fresher,hurried_pro" \
      --languages "en-IN:2,hinglish" --count 50 --out plan.json
  python plan.py --intents-file intents.txt --personas-file personas.txt --format json
"""

from __future__ import annotations

import argparse
import itertools
import json
import random
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import (  # noqa: E402
    FAILURE_TYPES,
    LANGUAGES,
    SCHEMA_VERSION,
    normalize_language,
    parse_weighted_list,
    setup_stdio,
)

DIMENSIONS = ("intent", "persona", "failure_type", "language")
MAX_FULL_PRODUCT = 50_000
SAMPLE_SIZE = 5_000


class PlanError(ValueError):
    pass


def _read_list(inline: str | None, file: str | None, label: str) -> list[tuple[str, float]]:
    if inline and file:
        raise PlanError(f"give --{label} or --{label}-file, not both")
    raw = inline
    if file:
        try:
            raw = Path(file).read_text(encoding="utf-8-sig")
        except OSError as exc:
            raise PlanError(f"cannot read --{label}-file {file}: {exc}") from exc
    try:
        return parse_weighted_list(raw)
    except ValueError as exc:
        raise PlanError(f"--{label}: {exc}") from exc


def build_dimensions(args: argparse.Namespace) -> dict[str, list[tuple[str, float]]]:
    intents = _read_list(args.intents, args.intents_file, "intents")
    personas = _read_list(args.personas, args.personas_file, "personas")
    if not intents:
        raise PlanError("no intents given: pass --intents or --intents-file (derive them from the agent's system prompt)")
    if not personas:
        raise PlanError("no personas given: pass --personas or --personas-file")

    failures = _read_list(args.failure_types, None, "failure-types") or [(f, 1.0) for f in FAILURE_TYPES]
    bad = [f for f, _ in failures if f not in FAILURE_TYPES]
    if bad:
        raise PlanError(f"unknown failure type(s): {', '.join(bad)}. Valid: {', '.join(FAILURE_TYPES)}")

    languages: list[tuple[str, float]] = []
    for name, weight in _read_list(args.languages, None, "languages") or [("en-IN", 1.0)]:
        code = normalize_language(name)
        if code is None:
            raise PlanError(f"unknown language {name!r}. Valid: {', '.join(LANGUAGES)}")
        if code in {c for c, _ in languages}:
            raise PlanError(f"language {code} given twice")
        languages.append((code, weight))

    return {"intent": intents, "persona": personas, "failure_type": failures, "language": languages}


def build_plan(dims: dict[str, list[tuple[str, float]]], count: int, seed: int = 7, batch_size: int = 10) -> dict:
    if count < 1:
        raise PlanError("--count must be at least 1")
    if batch_size < 1:
        raise PlanError("--batch-size must be at least 1")

    rng = random.Random(seed)
    targets: dict[str, dict[str, float]] = {}
    for d in DIMENSIONS:
        total = sum(w for _, w in dims[d])
        targets[d] = {v: count * w / total for v, w in dims[d]}

    values = [[v for v, _ in dims[d]] for d in DIMENSIONS]
    product_size = 1
    for vs in values:
        product_size *= len(vs)
    full = product_size <= MAX_FULL_PRODUCT
    candidates = list(itertools.product(*values)) if full else []
    if full:
        rng.shuffle(candidates)  # deterministic tie-breaking

    single = {d: Counter() for d in DIMENSIONS}
    pairs = {p: Counter() for p in itertools.combinations(range(len(DIMENSIONS)), 2)}
    used: Counter = Counter()

    def score(combo: tuple[str, ...]) -> float:
        # Each term is (count after adding this cell) / (weighted target), so
        # weights are honoured for single values and for pairs alike.
        s = 0.0
        for i, d in enumerate(DIMENSIONS):
            s += 10.0 * (single[d][combo[i]] + 1) / targets[d][combo[i]]
        for (a, b), ctr in pairs.items():
            va, vb = combo[a], combo[b]
            pair_target = targets[DIMENSIONS[a]][va] * targets[DIMENSIONS[b]][vb] / count
            s += (ctr[(va, vb)] + 1) / pair_target
        s += 100.0 * used[combo]
        return s

    cells = []
    for n in range(count):
        if full:
            pool = candidates
        else:
            pool = [tuple(rng.choice(vs) for vs in values) for _ in range(SAMPLE_SIZE)]
        best = min(pool, key=score)
        used[best] += 1
        for i, d in enumerate(DIMENSIONS):
            single[d][best[i]] += 1
        for (a, b), ctr in pairs.items():
            ctr[(best[a], best[b])] += 1
        cells.append(
            {
                "cell_id": f"c{n + 1:03d}",
                "batch": n // batch_size + 1,
                **{d: best[i] for i, d in enumerate(DIMENSIONS)},
            }
        )

    dimensions_out = {
        d: [{"value": v, "weight": w, "target": round(targets[d][v], 2), "planned": single[d][v]} for v, w in dims[d]]
        for d in DIMENSIONS
    }
    warnings = []
    for d in DIMENSIONS:
        missing = [v for v, _ in dims[d] if single[d][v] == 0]
        if missing:
            warnings.append(f"{d}: no cells for {', '.join(missing)} (raise --count to at least {len(dims[d])})")
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_by": "voice-eval-dataset/scripts/plan.py",
        "count": count,
        "batch_size": batch_size,
        "seed": seed,
        "dimensions": dimensions_out,
        "warnings": warnings,
        "cells": cells,
    }


def plan_to_markdown(plan: dict) -> str:
    out = [f"# Coverage plan ({plan['count']} cases, batches of {plan['batch_size']})", ""]
    for d in DIMENSIONS:
        out.append(f"**{d}**: " + ", ".join(f"{x['value']} ({x['planned']})" for x in plan["dimensions"][d]))
    out.append("")
    if plan["warnings"]:
        out.append("**Warnings**")
        out.extend(f"- {w}" for w in plan["warnings"])
        out.append("")
    batch = None
    for cell in plan["cells"]:
        if cell["batch"] != batch:
            batch = cell["batch"]
            out += ["", f"## Batch {batch}", "", "| cell | intent | persona | failure_type | language |", "|---|---|---|---|---|"]
        out.append(f"| {cell['cell_id']} | {cell['intent']} | {cell['persona']} | {cell['failure_type']} | {cell['language']} |")
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    setup_stdio()
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--intents", help='comma list, optional weights: "book:2,cancel"')
    p.add_argument("--intents-file", help="one intent per line (name or name:weight)")
    p.add_argument("--personas", help='comma list, optional weights: "fresher,senior:0.5"')
    p.add_argument("--personas-file", help="one persona per line")
    p.add_argument("--failure-types", help=f"subset/weights of: {', '.join(FAILURE_TYPES)} (default: all, equal)")
    p.add_argument("--languages", help=f"subset/weights of: {', '.join(LANGUAGES)} (default: en-IN)")
    p.add_argument("--count", type=int, default=50, help="number of cases to plan (default 50)")
    p.add_argument("--batch-size", type=int, default=10, help="cases per generation batch (default 10)")
    p.add_argument("--seed", type=int, default=7, help="tie-break seed (default 7)")
    p.add_argument("--out", help="write plan JSON here")
    p.add_argument("--format", choices=("md", "json"), default="md", help="stdout format (default md)")
    args = p.parse_args(argv)

    try:
        dims = build_dimensions(args)
        plan = build_plan(dims, args.count, args.seed, args.batch_size)
    except PlanError as exc:
        print(f"plan.py: error: {exc}", file=sys.stderr)
        return 2

    if args.out:
        Path(args.out).write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    if args.format == "json":
        print(json.dumps(plan, ensure_ascii=False, indent=2))
    else:
        print(plan_to_markdown(plan), end="")
        if args.out:
            print(f"\nPlan written to {args.out}")
    for w in plan["warnings"]:
        print(f"plan.py: warning: {w}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
