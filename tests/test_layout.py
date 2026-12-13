"""Packaging and hard-rule checks: frontmatter, manifests, license, no network, no compliance features."""

import json
import re
import unittest

from _util import ROOT, SKILL

FORBIDDEN_IMPORTS = re.compile(
    r"^\s*(import|from)\s+(urllib|http|socket|requests|httpx|aiohttp|ssl|ftplib|smtplib|anthropic|openai)\b",
    re.MULTILINE,
)
OUT_OF_SCOPE_TERMS = re.compile(r"\b(RBI|DPDP|TRAI|HIPAA|consent|disclosure|compliance pack)\b", re.IGNORECASE)


def frontmatter(text: str) -> dict:
    m = re.match(r"^---\n(.*?)\n---\n", text, re.DOTALL)
    assert m, "SKILL.md must start with YAML frontmatter"
    out = {}
    for line in m.group(1).splitlines():
        key, _, value = line.partition(":")
        out[key.strip()] = value.strip()
    return out


class LayoutTests(unittest.TestCase):
    def test_required_files_exist(self):
        for rel in [
            "SKILL.md", "scripts/plan.py", "scripts/validate.py",
            "scripts/dedupe.py", "scripts/report.py",
            "scripts/export_csv.py", "examples/mock-interview/evals.csv",
            "references/failure-types.md", "references/schema.md",
            "examples/mock-interview/system-prompt.md",
            "examples/mock-interview/evals.jsonl",
        ]:
            self.assertTrue((SKILL / rel).is_file(), rel)
        for rel in [".claude-plugin/plugin.json", ".claude-plugin/marketplace.json", "README.md", "LICENSE"]:
            self.assertTrue((ROOT / rel).is_file(), rel)

    def test_skill_frontmatter(self):
        fm = frontmatter((SKILL / "SKILL.md").read_text(encoding="utf-8"))
        self.assertEqual(fm["name"], "voice-eval-dataset")
        self.assertRegex(fm["name"], r"^[a-z0-9-]{1,64}$")
        self.assertTrue(20 < len(fm["description"]) <= 500, len(fm["description"]))
        self.assertNotIn("<", fm["description"])

    def test_scripts_use_stdlib_only_and_no_network(self):
        for path in (SKILL / "scripts").glob("*.py"):
            src = path.read_text(encoding="utf-8")
            self.assertIsNone(FORBIDDEN_IMPORTS.search(src), path.name)
            self.assertFalse(src.startswith("﻿"), f"{path.name} has a BOM")

    def test_no_compliance_features_in_skill(self):
        for path in SKILL.rglob("*"):
            if path.is_file() and path.suffix in {".md", ".py", ".json", ".jsonl"}:
                m = OUT_OF_SCOPE_TERMS.search(path.read_text(encoding="utf-8"))
                self.assertIsNone(m, f"{path.relative_to(ROOT)}: {m and m.group(0)}")

    def test_manifests(self):
        plugin = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
        market = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
        self.assertEqual(plugin["name"], "voice-eval-dataset")
        self.assertEqual(plugin["license"], "Apache-2.0")
        for skill_path in plugin["skills"]:
            self.assertTrue((ROOT / skill_path / "SKILL.md").is_file(), skill_path)
        self.assertEqual(market["plugins"][0]["name"], plugin["name"])
        self.assertEqual(market["plugins"][0]["source"], "./")

    def test_license_is_apache(self):
        text = (ROOT / "LICENSE").read_text(encoding="utf-8")
        self.assertIn("Apache License", text)
        self.assertIn("Version 2.0, January 2004", text)

    def test_readme_has_required_line(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("## Run these evals with Impulse Evals", readme)
        self.assertIn("https://github.com/Impulse-Eval/impulse-eval", readme)
        self.assertIn("https://testvoiceai.live", readme)
        self.assertIn("~/.claude/skills/", readme)
        self.assertIn("~/.agents/skills/", readme)


if __name__ == "__main__":
    unittest.main()
