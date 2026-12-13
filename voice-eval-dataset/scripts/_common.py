"""Shared constants and helpers for the voice-eval-dataset scripts.

Standard library only. No network access. No LLM calls.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any, Iterator

SCHEMA_VERSION = "1.0"

# Failure types: slug -> one-line description. Keep in sync with
# references/failure-types.md.
FAILURE_TYPES: dict[str, str] = {
    "asr_error": "Speech recognition mis-hears the caller (names, numbers, dates, accents, noise).",
    "interruption": "Caller barges in while the agent is still speaking.",
    "long_silence": "Caller goes quiet for a long time, mid-call or before answering.",
    "self_correction": "Caller says something, then corrects it in the same or next turn.",
    "topic_switch": "Caller abandons the current task for another, or returns to an earlier one.",
    "code_mixing": "Caller mixes languages inside a turn (e.g. Hindi + English, Tamil + English).",
    "angry_or_confused": "Caller is frustrated, rude, anxious or does not understand the agent.",
    "out_of_scope": "Caller asks for something the agent is not built or allowed to do.",
    "tool_failure": "A tool call is wrong, fails, times out or returns unexpected data.",
    "context_loss": "Agent must remember information given several turns earlier.",
}

# Canonical language codes and accepted aliases.
LANGUAGES: dict[str, str] = {
    "en-IN": "English (India)",
    "hi-IN": "Hindi",
    "hinglish": "Hinglish (Hindi + English, usually Latin script)",
    "ta-IN": "Tamil",
}
LANGUAGE_ALIASES: dict[str, str] = {
    "en": "en-IN", "en-in": "en-IN", "english": "en-IN", "english-india": "en-IN",
    "hi": "hi-IN", "hi-in": "hi-IN", "hindi": "hi-IN",
    "hinglish": "hinglish", "hi-en": "hinglish", "hi-latn": "hinglish",
    "ta": "ta-IN", "ta-in": "ta-IN", "tamil": "ta-IN",
}

SEVERITIES = ("critical", "high", "medium", "low")
REVIEW_STATUSES = ("unreviewed", "approved", "rejected", "needs_changes")

REQUIRED_FIELDS: dict[str, type | tuple[type, ...]] = {
    "id": str,
    "intent": str,
    "persona": str,
    "caller_goal": str,
    "failure_type": str,
    "language": str,
    "turns": list,
    "expected_behavior": str,
    "pass_criteria": list,
    "expected_tool_calls": list,
    "severity": str,
    "review_status": str,
}
OPTIONAL_FIELDS: dict[str, type | tuple[type, ...]] = {
    "plan_cell": str,
    "tool_mocks": list,
    "unknowns": list,
    "source": str,
    "notes": str,
    "tags": list,
    "reviewed_by": str,
    "schema_version": str,
}
SOURCES = ("synthetic", "transcript_seeded", "transcript")


def setup_stdio() -> None:
    """Make stdout/stderr UTF-8 so Hindi and Tamil print on any console."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        except (AttributeError, ValueError):
            pass


def normalize_language(value: str) -> str | None:
    """Return the canonical language code for value, or None if unknown."""
    if value in LANGUAGES:
        return value
    return LANGUAGE_ALIASES.get(value.strip().lower())


def slugify(value: str) -> str:
    value = value.strip().lower()
    value = re.sub(r"[^\w]+", "_", value, flags=re.UNICODE)
    return value.strip("_")


def parse_weighted_list(raw: str | None) -> list[tuple[str, float]]:
    """Parse "a:2, b, c:0.5" into [("a", 2.0), ("b", 1.0), ("c", 0.5)].

    Items may also be separated by newlines (for --x-file inputs). Blank
    items and lines starting with '#' are ignored. Duplicates are an error.
    """
    if not raw:
        return []
    items: list[tuple[str, float]] = []
    seen: set[str] = set()
    for chunk in re.split(r"[,\n]", raw):
        chunk = chunk.strip()
        if not chunk or chunk.startswith("#"):
            continue
        name, weight = chunk, 1.0
        if ":" in chunk:
            name, _, w = chunk.rpartition(":")
            name = name.strip()
            try:
                weight = float(w)
            except ValueError as exc:
                raise ValueError(f"bad weight in {chunk!r}: expected name:number") from exc
            if weight <= 0:
                raise ValueError(f"weight must be > 0 in {chunk!r}")
        if name in seen:
            raise ValueError(f"duplicate item {name!r}")
        seen.add(name)
        items.append((name, weight))
    return items


def read_jsonl(path: str | Path) -> Iterator[tuple[int, Any, str | None]]:
    """Yield (line_number, parsed_object_or_None, error_message_or_None).

    Blank lines are skipped. A UTF-8 BOM is tolerated.
    """
    with open(path, "r", encoding="utf-8-sig") as fh:
        for lineno, line in enumerate(fh, start=1):
            if not line.strip():
                continue
            try:
                yield lineno, json.loads(line), None
            except json.JSONDecodeError as exc:
                yield lineno, None, f"invalid JSON: {exc.msg} (column {exc.colno})"


def load_cases(path: str | Path) -> list[tuple[int, dict]]:
    """Load cases, silently skipping lines that are not JSON objects.

    Use validate.py to get errors for malformed lines.
    """
    out: list[tuple[int, dict]] = []
    for lineno, obj, err in read_jsonl(path):
        if err is None and isinstance(obj, dict):
            out.append((lineno, obj))
    return out


def write_jsonl(path: str | Path, cases: list[dict]) -> None:
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        for case in cases:
            fh.write(json.dumps(case, ensure_ascii=False) + "\n")


def load_tools(path: str | Path) -> dict[str, dict]:
    """Load a tool list and return {tool_name: json_schema_of_parameters}.

    Accepts any of these shapes:
      - [{"name": ..., "parameters": {...}}]                  (generic)
      - [{"type": "function", "function": {"name": ..., "parameters": ...}}]  (OpenAI style)
      - [{"name": ..., "input_schema": {...}}]                (Anthropic style)
      - {"tools": [...]} wrapping any of the above
      - ["tool_a", "tool_b"]                                   (names only)
    """
    with open(path, "r", encoding="utf-8-sig") as fh:
        data = json.load(fh)
    if isinstance(data, dict):
        if "tools" in data:
            data = data["tools"]
        elif "functions" in data:
            data = data["functions"]
        else:
            raise ValueError(f"{path}: expected a list of tools or an object with a 'tools' key")
    if not isinstance(data, list):
        raise ValueError(f"{path}: expected a list of tools")
    tools: dict[str, dict] = {}
    for i, item in enumerate(data):
        if isinstance(item, str):
            tools[item] = {}
            continue
        if not isinstance(item, dict):
            raise ValueError(f"{path}: tool #{i} is not an object or string")
        spec = item.get("function", item) if isinstance(item.get("function"), dict) else item
        name = spec.get("name")
        if not isinstance(name, str) or not name:
            raise ValueError(f"{path}: tool #{i} has no 'name'")
        params = spec.get("parameters") or spec.get("input_schema") or spec.get("inputSchema") or {}
        tools[name] = params if isinstance(params, dict) else {}
    return tools


def turns_text(case: dict) -> str:
    """Concatenate the caller lines of a case (as heard by the agent)."""
    parts: list[str] = []
    for turn in case.get("turns") or []:
        if isinstance(turn, dict):
            text = turn.get("asr_text") if isinstance(turn.get("asr_text"), str) else turn.get("text")
            if isinstance(text, str):
                parts.append(text)
        elif isinstance(turn, str):
            parts.append(turn)
    return " ".join(parts)


def counter_table(counts: dict[str, int], header: tuple[str, str], order: list[str] | None = None) -> str:
    keys = order if order is not None else sorted(counts, key=lambda k: (-counts[k], k))
    lines = [f"| {header[0]} | {header[1]} |", "|---|---:|"]
    for key in keys:
        lines.append(f"| {key} | {counts.get(key, 0)} |")
    return "\n".join(lines)
