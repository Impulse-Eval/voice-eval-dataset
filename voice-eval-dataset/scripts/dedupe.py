#!/usr/bin/env python3
"""Remove exact and near-duplicate cases from an evals.jsonl file.

Exact duplicate: identical scripted turns after normalisation (case, spacing,
punctuation), including pauses, barge-ins and ASR text.
Near duplicate: Jaccard similarity of character 5-gram shingles of what the
agent hears (asr_text if present, else text) >= --threshold, compared only
between cases in the same language.

The first case wins, except that an approved case is never dropped in favour
of an unreviewed one. Removed cases are listed with the case they duplicate.

Examples
  python dedupe.py evals.jsonl                      # writes evals.deduped.jsonl
  python dedupe.py evals.jsonl --in-place --threshold 0.85
  python dedupe.py evals.jsonl --dry-run --json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import read_jsonl, setup_stdio, turns_text, write_jsonl  # noqa: E402

SHINGLE = 5
MIN_CHARS_FOR_NEAR = 12


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).casefold()
    # Keep letters, digits and combining marks (needed for Devanagari/Tamil vowel signs).
    text = "".join(ch if (ch.isalnum() or unicodedata.category(ch).startswith("M")) else " " for ch in text)
    return re.sub(r"\s+", " ", text).strip()


def exact_key(case: dict) -> str:
    parts = []
    for t in case.get("turns") or []:
        if isinstance(t, dict):
            parts.append(
                "|".join(
                    [
                        normalize(str(t.get("text", ""))),
                        normalize(str(t.get("asr_text", ""))),
                        str(t.get("pause_before_ms", 0) or 0),
                        "1" if t.get("interrupts_agent") else "0",
                    ]
                )
            )
        else:
            parts.append(normalize(str(t)))
    return "\n".join(parts)


def shingles(text: str, k: int = SHINGLE) -> set[str]:
    if len(text) <= k:
        return {text} if text else set()
    return {text[i : i + k] for i in range(len(text) - k + 1)}


def jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def dedupe(cases: list[dict], threshold: float = 0.8) -> tuple[list[dict], list[dict]]:
    """Return (kept_cases, removed_records). Order of kept cases is preserved."""
    kept: list[dict | None] = []
    meta: list[tuple[str, str, set[str], int]] = []  # (exact_key, language, shingles, text_len)
    removed: list[dict] = []
    exact_index: dict[str, int] = {}

    def is_approved(c: dict) -> bool:
        return c.get("review_status") == "approved"

    def drop(loser: dict, winner: dict, kind: str, sim: float) -> None:
        removed.append(
            {"id": loser.get("id"), "duplicate_of": winner.get("id"), "kind": kind, "similarity": round(sim, 3)}
        )

    for case in cases:
        key = exact_key(case)
        lang = str(case.get("language", ""))
        heard = normalize(turns_text(case))
        sh = shingles(heard)
        match_idx, kind, sim = None, "", 0.0

        if key in exact_index and kept[exact_index[key]] is not None:
            match_idx, kind, sim = exact_index[key], "exact", 1.0
        elif len(heard) >= MIN_CHARS_FOR_NEAR:
            for idx, (_, l2, sh2, n2) in enumerate(meta):
                if kept[idx] is None or l2 != lang or n2 < MIN_CHARS_FOR_NEAR:
                    continue
                s = jaccard(sh, sh2)
                if s >= threshold and s > sim:
                    match_idx, kind, sim = idx, "near", s

        if match_idx is None:
            exact_index.setdefault(key, len(kept))
            kept.append(case)
            meta.append((key, lang, sh, len(heard)))
            continue

        existing = kept[match_idx]
        assert existing is not None
        if is_approved(case) and not is_approved(existing):
            drop(existing, case, kind, sim)
            kept[match_idx] = case
            meta[match_idx] = (key, lang, sh, len(heard))
            exact_index[key] = match_idx
        else:
            drop(case, existing, kind, sim)

    return [c for c in kept if c is not None], removed


def main(argv: list[str] | None = None) -> int:
    setup_stdio()
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("evals", help="path to evals.jsonl")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--out", help="output path (default: <name>.deduped.jsonl next to the input)")
    g.add_argument("--in-place", action="store_true", help="overwrite the input file")
    g.add_argument("--dry-run", action="store_true", help="report duplicates, write nothing")
    p.add_argument("--threshold", type=float, default=0.8, help="near-duplicate similarity 0-1 (default 0.8)")
    p.add_argument("--json", action="store_true", help="print the result as JSON")
    args = p.parse_args(argv)

    if not 0 < args.threshold <= 1:
        print("dedupe.py: error: --threshold must be in (0, 1]", file=sys.stderr)
        return 2
    src = Path(args.evals)
    cases: list[dict] = []
    try:
        for lineno, obj, err in read_jsonl(src):
            if err or not isinstance(obj, dict):
                print(f"dedupe.py: error: {src.name}:{lineno} is not a JSON object. Run validate.py and fix it first.",
                      file=sys.stderr)
                return 2
            cases.append(obj)
    except OSError as exc:
        print(f"dedupe.py: error: {exc}", file=sys.stderr)
        return 2

    kept, removed = dedupe(cases, args.threshold)
    out_path = None
    if not args.dry_run:
        out_path = src if args.in_place else Path(args.out) if args.out else src.with_name(src.stem + ".deduped.jsonl")
        write_jsonl(out_path, kept)

    if args.json:
        print(json.dumps({"input": len(cases), "kept": len(kept), "removed": removed,
                          "output": str(out_path) if out_path else None}, ensure_ascii=False, indent=2))
    else:
        for r in removed:
            extra = "" if r["kind"] == "exact" else f", similarity {r['similarity']:.2f}"
            print(f"removed {r['id']} ({r['kind']} duplicate of {r['duplicate_of']}{extra})")
        where = f" -> {out_path}" if out_path else " (dry run, nothing written)"
        print(f"{len(cases)} cases in, {len(kept)} kept, {len(removed)} removed{where}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
