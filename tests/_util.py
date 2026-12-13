"""Shared helpers for the test suite (standard library only)."""

from __future__ import annotations

import copy
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILL = ROOT / "skills" / "voice-eval-dataset"
SCRIPTS = SKILL / "scripts"
EXAMPLE = SKILL / "examples" / "mock-interview"

if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

TOOLS = [
    {"name": "book_slot", "parameters": {"type": "object", "properties": {"date": {"type": "string"}, "time": {"type": "string"}}}},
    {"name": "cancel_booking", "parameters": {"type": "object", "properties": {"booking_id": {"type": "string"}}}},
]

BASE_CASE = {
    "id": "t-001",
    "intent": "book_slot",
    "persona": "busy_caller",
    "caller_goal": "Book a slot for Friday at 5 pm and confirm it",
    "failure_type": "self_correction",
    "language": "en-IN",
    "turns": [{"text": "Book Thursday at 5. Sorry, Friday at 5."}],
    "expected_behavior": "Agent books Friday at 5 pm, not Thursday, and confirms the day aloud.",
    "pass_criteria": ["Agent confirms Friday, not Thursday, before booking", "book_slot is called with date Friday"],
    "expected_tool_calls": [{"name": "book_slot", "arguments": {"date": "Friday"}}],
    "severity": "high",
    "review_status": "unreviewed",
}


def case(**overrides) -> dict:
    c = copy.deepcopy(BASE_CASE)
    for k, v in overrides.items():
        if v is None:
            c.pop(k, None)
        else:
            c[k] = v
    return c


def write_jsonl(cases: list, directory: str, name: str = "evals.jsonl") -> str:
    path = Path(directory) / name
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        for c in cases:
            fh.write((c if isinstance(c, str) else json.dumps(c, ensure_ascii=False)) + "\n")
    return str(path)


def write_json(obj, directory: str, name: str) -> str:
    path = Path(directory) / name
    path.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
    return str(path)


def run(script: str, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPTS / script), *args],
        capture_output=True, text=True, encoding="utf-8",
    )


class TempDirMixin:
    def setUp(self):  # noqa: D401
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = self._tmp.name

    def tearDown(self):
        self._tmp.cleanup()
