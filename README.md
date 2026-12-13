# voice-eval-dataset

An open-source [Agent Skill](https://agentskills.io) that builds eval datasets
for voice AI agents from the agent's **system prompt** and **tool list**. It
works in Claude Code and Codex.

Your coding agent writes the test cases itself. The skill gives it a workflow
and five small scripts that **plan coverage, validate, dedupe, report and
export to CSV**.
The scripts are Python 3.10+ standard library only: no API keys, no LLM SDKs,
no network calls.

Each case targets one failure that voice agents commonly hit: speech
recognition errors, interruptions, long silence, caller self-correction,
topic switching, code-mixing, angry or confused callers, out-of-scope
requests, wrong or failed tool calls, and context lost across turns. Cases
can be in English (India), Hindi, Hinglish or Tamil.

Output is `evals.jsonl`, one case per line, with both a `caller_goal` (for
adaptive user simulators) and scripted `turns` (for deterministic replay), so
it works with any voice test runner. See
[`references/schema.md`](skills/voice-eval-dataset/references/schema.md). A CSV copy
(`evals.csv`, one case per row) can be exported for spreadsheets and review.

## Install

You need Python 3.10 or newer on your PATH.

### Quick install (Claude Code, Codex and other agents)

With the [skills CLI](https://skills.sh):

```bash
npx skills add Impulse-Eval/voice-eval-dataset
```

Install for specific agents only, without prompts:

```bash
npx skills add Impulse-Eval/voice-eval-dataset -a claude-code -a codex -y
```

### Claude Code (manual)

Copy the skill folder into your personal skills directory:

```bash
git clone https://github.com/Impulse-Eval/voice-eval-dataset.git
mkdir -p ~/.claude/skills
cp -r voice-eval-dataset/skills/voice-eval-dataset ~/.claude/skills/
```

On Windows (PowerShell):

```powershell
New-Item -ItemType Directory -Force "$HOME\.claude\skills" | Out-Null
Copy-Item -Recurse voice-eval-dataset\skills\voice-eval-dataset "$HOME\.claude\skills\"
```

Or install it as a plugin from this repository's marketplace, inside Claude Code:

```
/plugin marketplace add Impulse-Eval/voice-eval-dataset
/plugin install voice-eval-dataset@voice-evals
```

### Codex (manual)

Codex reads user skills from `~/.agents/skills/`:

```bash
mkdir -p ~/.agents/skills
cp -r voice-eval-dataset/skills/voice-eval-dataset ~/.agents/skills/
```

On Windows (PowerShell):

```powershell
New-Item -ItemType Directory -Force "$HOME\.agents\skills" | Out-Null
Copy-Item -Recurse voice-eval-dataset\skills\voice-eval-dataset "$HOME\.agents\skills\"
```

Restart the agent after installing so it picks up the new skill. (Older Codex
builds used `~/.codex/skills/`. If the skill does not show up, copy it there.)

## 2-minute quick start

1. Put your agent's system prompt and tool list in a folder, for example
   `prompt.md` and `tools.json`. The tool list can be OpenAI-style function
   definitions, Anthropic-style tools, or a plain list of names.
2. Ask your agent:

   > Use the voice-eval-dataset skill to build 50 evals for the agent in
   > prompt.md with tools.json. Languages: English (India) and Hinglish.

3. The agent asks up to 3 questions, shows a coverage plan, writes cases in
   batches of 10, runs validate, dedupe and report, and fills any gaps.
4. It shows you 10 sample cases to review. Approve or correct them. Cases
   stay `"review_status": "unreviewed"` until you approve them.

You get `evals.jsonl`, `plan.json`, `report.md`, and `evals.csv` (the same
cases as a spreadsheet).

To see a finished run first, look at
[`examples/mock-interview/`](skills/voice-eval-dataset/examples/mock-interview/): a
mock-interview voice coach prompt, its tools, the plan, 50 cases and the
report. You can re-run the checks yourself:

```bash
cd skills/voice-eval-dataset/examples/mock-interview
python ../../scripts/validate.py evals.jsonl --tools tools.json --plan plan.json
python ../../scripts/dedupe.py evals.jsonl --dry-run
python ../../scripts/report.py evals.jsonl --plan plan.json --tools tools.json
python ../../scripts/export_csv.py evals.jsonl --out evals.csv
```

## The scripts

| script | what it does |
|---|---|
| `plan.py` | Builds a balanced coverage grid (intent x persona x failure type x language) with optional weights. Deterministic per `--seed`. |
| `validate.py` | Schema checks with `file:line [id] field: message` errors. Rejects vague pass criteria, tools or parameters not in your tool list, multi-failure cases, and cases marked reviewed without a reviewer. |
| `dedupe.py` | Removes exact duplicates and near-duplicates (character 5-gram Jaccard, per language). Never drops an approved case in favour of an unreviewed one. |
| `report.py` | Markdown coverage summary: failure type x language matrix, gaps against the plan, unused tools, flagged unknowns, and a stratified sample of 10 cases for human review. |
| `export_csv.py` | Writes `evals.csv`, one case per row. Lists (turns, pass criteria, tool calls) become numbered lines inside a cell, with markers like `[ASR heard: "..."]` and `[interrupts agent]`. UTF-8 with BOM so Excel shows Hindi and Tamil; formula-like cells are escaped. The CSV is a read-only copy: edit `evals.jsonl` and re-export. |

Run any script with `--help` for options.

## Honest limits

- **Text only.** Audio conditions (noise, accents, barge-in, silence) are
  described in turn fields such as `asr_text`, `interrupts_agent` and
  `pause_before_ms`. The skill does not produce or test audio. Your runner
  has to turn those fields into audio behaviour, or replay them as text.
- **Synthetic bias.** Cases written by an LLM sound like an LLM imagines
  callers sound. Real callers are messier. Seed the skill with real failed
  call transcripts whenever you can, and treat a purely synthetic set as a
  starting point.
- **Needs human review.** The scripts check structure, not whether a case
  is realistic or whether its expected behaviour is right for your business.
  A person who knows the agent has to review the cases before you rely on them.
- **Only as good as the prompt.** The skill will not invent tools or business
  rules. Where your prompt is silent, cases list the question under `unknowns`
  instead of guessing.
- **Not a runner.** It creates datasets; it does not call your agent or score
  results.
- No compliance or regulatory checks. That is out of scope.

## Run these evals with Impulse Evals

This skill writes the dataset. To run it against your agent, use
[Impulse Evals](https://github.com/Impulse-Eval/impulse-eval) (formerly
PULSE), an open-source testing framework for voice and chat agents from the
same team. It plays a simulated caller (text or voice, with optional
background noise), grades each conversation with an LLM judge against your
agent's system prompt, checks tool calls in code, and writes an HTML report
with CI-friendly exit codes. It works with LiveKit, Pipecat, an HTTP agent,
a plain Python function, or a custom adapter.

```bash
pip install "git+https://github.com/Impulse-Eval/impulse-eval"   # Python 3.11+
impulse init
impulse run config.yaml
```

Impulse reads scenarios from the `scenarios:` list of its `config.yaml`, not
from `evals.jsonl` directly. Each case maps onto a scenario like this:

| `evals.jsonl` field | Impulse scenario field |
|---|---|
| `id` | `name` |
| `language` | `language` |
| `persona` + `caller_goal` | `persona` |
| first entry of `turns` (its `asr_text` if set, else `text`) | `opening_user_message` |
| `expected_behavior` | `expected_outcome` |
| `expected_tool_calls` with `expect: called` | `expected_tool_calls` |
| `expected_tool_calls` with `expect: not_called` | `forbidden_tool_calls` |

Your coding agent can do this conversion for you: ask it to turn
`evals.jsonl` into Impulse scenarios. See Impulse's
[Writing scenarios](https://github.com/Impulse-Eval/impulse-eval/blob/main/docs/writing-scenarios.md)
guide for the full format and the languages it supports. More at
https://testvoiceai.live

## Development

```bash
python -m unittest discover -s tests -v
```

Repository layout:

```
skills/voice-eval-dataset/    the skill (copy this folder to install)
  SKILL.md
  scripts/                    plan.py, validate.py, dedupe.py, report.py, export_csv.py
  references/                 schema.md, failure-types.md
  examples/mock-interview/    sample prompt, tools, plan, 50 cases (JSONL + CSV), report
tests/                        unittest suite
.claude-plugin/               plugin.json, marketplace.json
```

## License

Apache 2.0. See [LICENSE](LICENSE).
