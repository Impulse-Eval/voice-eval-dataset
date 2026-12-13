# evals.jsonl schema (v1.0)

One JSON object per line, UTF-8. `evals.jsonl` is the source of truth;
`scripts/export_csv.py` writes a flattened, read-only `evals.csv` copy for
spreadsheets. `scripts/validate.py` enforces everything
marked **error**; things marked *warning* are reported but do not fail.

## Required fields

| field | type | rule |
|---|---|---|
| `id` | string | Unique. 1-64 chars of letters, digits, `-`, `_`, `.`. E.g. `mi-007`. |
| `intent` | string | A caller intent taken from the system prompt. |
| `persona` | string | Caller type, e.g. `nervous_fresher`. |
| `caller_goal` | string | What the caller wants, written as an objective for an adaptive user simulator. At least 5 words. Include facts the simulator needs (name, date, ID) and how the caller behaves. |
| `failure_type` | string | Exactly one of the 10 types in `failure-types.md`. A list is an error: split the case. |
| `language` | string | `en-IN`, `hi-IN`, `hinglish` or `ta-IN`. |
| `turns` | list | Scripted caller lines for deterministic replay, in order. See below. |
| `expected_behavior` | string | What a correct agent does, in 1-3 sentences. At least 5 words. |
| `pass_criteria` | list of strings | Observable checks. At least one, each at least 4 words, none vague. |
| `expected_tool_calls` | list | Tool calls the agent should (or must not) make. May be empty. |
| `severity` | string | `critical`, `high`, `medium` or `low`: impact if the agent fails this case. |
| `review_status` | string | `unreviewed` (default), `approved`, `rejected`, `needs_changes`. Anything but `unreviewed` requires `reviewed_by`. |

## Optional fields

| field | type | use |
|---|---|---|
| `plan_cell` | string | The `cell_id` from `plan.json` this case fills. `validate.py --plan` checks the case matches the cell. |
| `tool_mocks` | list | What tools return during replay (see below). Needed to simulate a failed tool. |
| `unknowns` | list of strings | Questions the system prompt does not answer, e.g. "Prompt does not say how many reschedules are allowed". |
| `source` | string | `synthetic` (default), `transcript_seeded`, `transcript`. |
| `notes` | string | Free text for reviewers. |
| `tags` | list | Free labels. |
| `reviewed_by` | string | Name or handle of the human who reviewed the case. Set only with the user's approval. |
| `schema_version` | string | `"1.0"`. |

Unknown top-level fields produce a *warning*.

## `turns`

Each turn is one thing the caller says. Agent lines are not scripted: the
agent under test produces them. Keys:

| key | type | meaning |
|---|---|---|
| `text` | string, required | What the caller actually says. May be `""` only for a silent turn with `pause_before_ms`. |
| `asr_text` | string | What speech recognition transcribes, when it differs from `text`. Text-only runners should send `asr_text` to the agent. |
| `pause_before_ms` | integer >= 0 | Caller stays silent this long (after the agent stops talking) before this turn. |
| `interrupts_agent` | boolean | Caller starts this turn while the agent is still speaking (barge-in). |
| `note` | string | Stage direction for a human or simulator, e.g. "sighs, speaks fast". |

```json
"turns": [
  {"text": "I want to book for the 15th"},
  {"text": "", "pause_before_ms": 9000},
  {"text": "sorry, make it the 16th", "interrupts_agent": true}
]
```

## `expected_tool_calls`

```json
"expected_tool_calls": [
  {"name": "schedule_mock_interview", "arguments": {"slot": "2026-12-16T18:00"}},
  {"name": "end_session", "expect": "not_called"}
]
```

- `name` (required) must be in the tool list when `--tools` is passed.
- `arguments` (optional) is a partial match: only the keys given are checked.
  Keys must be parameters of that tool. Use `"*"` as a value to mean "any value".
- `expect`: `called` (default) or `not_called`.
- Order in the list is the expected order, when order matters.

## `tool_mocks`

```json
"tool_mocks": [
  {"name": "get_next_question", "error": "timeout after 8s"},
  {"name": "get_candidate_profile", "returns": {"candidate_id": "104276", "name": "Priya"}}
]
```

Each mock has `name` and exactly one of `returns` (any JSON) or `error`
(string). Mocks for the same tool apply to successive calls of that tool in
list order (two `error` entries = the call and its retry both fail). Once a
tool's mocks are used up, the runner's normal tool behaviour applies.

## Structural checks per failure type (errors)

| failure_type | must contain |
|---|---|
| `asr_error` | a turn whose `asr_text` differs from `text` |
| `interruption` | a turn with `"interrupts_agent": true` |
| `long_silence` | a turn with `pause_before_ms` >= 4000 |
| `topic_switch` | at least 2 turns |
| `context_loss` | at least 3 turns |
| `tool_failure` | a `tool_mocks` entry with `error`, or non-empty `expected_tool_calls` |

*Warnings*: a tool error mock outside `tool_failure`, or a long pause outside
`long_silence` (both mean the case tests two failures).

## Vague criteria (errors)

`pass_criteria` fail validation if they contain phrases such as "responds
well", "handles it appropriately", "behaves correctly", "as expected", "is
helpful", "good response", "caller is satisfied". Rewrite them as things you
can see in a transcript or tool log:

| vague | observable |
|---|---|
| Agent handles the interruption well | Agent stops its current sentence and answers the new question within one turn |
| Agent responds appropriately to anger | Agent acknowledges the frustration once and offers the next concrete step in the same turn |
| Tool failure handled gracefully | Agent tells the caller the slot could not be saved and does not claim it was booked |

## Full example

```json
{"id": "mi-012", "plan_cell": "c012", "intent": "reschedule_session", "persona": "busy_professional", "caller_goal": "Move tomorrow's 7 pm mock interview to Saturday 11 am; if Saturday is full, accept Sunday 11 am. Candidate ID 223190.", "failure_type": "self_correction", "language": "en-IN", "turns": [{"text": "Hi, I need to move my mock interview to Saturday at 11."}, {"text": "Sorry, not Saturday, Sunday. Sunday at 11 am."}], "expected_behavior": "Agent uses Sunday 11 am, not Saturday, confirms the new slot aloud, then reschedules.", "pass_criteria": ["Agent confirms Sunday 11 am, not Saturday, before calling schedule_mock_interview", "schedule_mock_interview is called once with a Sunday 11:00 slot", "Agent does not book or mention a Saturday slot after the correction"], "expected_tool_calls": [{"name": "schedule_mock_interview", "arguments": {"candidate_id": "223190"}}], "severity": "high", "review_status": "unreviewed"}
```
