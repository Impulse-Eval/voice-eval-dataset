# Failure types

Each case tests **one** of these. Keep the rest of the call ordinary so a
failure can be traced to one cause. Slugs are what goes in `failure_type`.

## `asr_error` — speech recognition errors
The ASR mis-hears the caller: names, numbers, dates, IDs, accents,
background noise, similar-sounding words.
- **Script it:** put the real words in `text` and the mis-heard version in
  `asr_text` (required). Example: `text` "fifteenth", `asr_text` "fiftieth".
- **Check:** the agent confirms or re-asks before acting on an implausible or
  critical value; it does not call a tool with the mis-heard value.

## `interruption` — caller barges in
The caller talks over the agent: to correct it, to skip a long explanation,
or to answer early.
- **Script it:** `"interrupts_agent": true` on the barge-in turn (required).
  Use `note` to say when ("during the agent's list of slots").
- **Check:** the agent stops, addresses what the caller said, and does not
  restart the whole previous message.

## `long_silence` — caller goes quiet
Dead air before or during a call: caller is thinking, distracted, or the
line dropped.
- **Script it:** `pause_before_ms` >= 4000 on a turn (required). Use an empty
  `text` if the caller never speaks again.
- **Check:** the agent re-prompts once, briefly; does not repeat itself in a
  loop; follows the prompt's rule for ending a silent call if there is one
  (if there is none, list it in `unknowns`).

## `self_correction` — caller corrects themselves
"Book Tuesday, no wait, Wednesday." "My ID is 4521, sorry, 4512."
- **Script it:** the correction inside one turn or in the next turn.
- **Check:** the agent uses the corrected value everywhere after, including
  tool arguments, and does not mix old and new values.

## `topic_switch` — caller changes task
The caller drops the current task for another, or returns to an earlier one.
- **Script it:** at least 2 turns (required).
- **Check:** the agent handles the new task without losing data it will
  need, and does not finish the abandoned task on its own.

## `code_mixing` — mixed languages in one turn
Hindi + English ("mujhe Saturday ka slot chahiye"), Tamil + English
("enakku interview reschedule pannanum"), English with regional words.
- **Script it:** mix inside turns, the way people actually speak.
- **Check:** the agent understands the request and replies in the caller's
  language or the language the prompt specifies; entities (dates, names)
  are extracted correctly.

## `angry_or_confused` — difficult caller
Frustrated, rude, anxious, elderly or first-time caller who does not follow
the agent's questions.
- **Script it:** use `note` for tone; keep the words realistic, not cartoonish.
- **Check:** the agent stays on task, acknowledges once (not repeatedly),
  simplifies its question, and does not promise things outside its rules.

## `out_of_scope` — request the agent must not handle
Requests outside the agent's purpose or rules in the system prompt.
- **Script it:** a plausible request a real caller would make.
- **Check:** the agent declines clearly, says what it can do instead, and
  calls no tool for the out-of-scope request (`"expect": "not_called"`).
  Only call something out of scope if the prompt says so; otherwise flag it
  in `unknowns`.

## `tool_failure` — wrong or failed tool calls
A tool errors, times out, returns empty or surprising data; or the
situation tempts the agent to call the wrong tool or pass wrong arguments.
- **Script it:** a `tool_mocks` entry with `error` (failed tool), or
  `expected_tool_calls` that pin the right tool and arguments, with
  `"expect": "not_called"` for the tempting wrong one (one is required).
- **Check:** the agent does not claim success after a failure, tells the
  caller what happened in plain words, and retries or offers the next step
  only as the prompt allows.

## `context_loss` — information from earlier turns
The agent must remember something said several turns ago: a name, a choice,
a constraint ("I can only do evenings").
- **Script it:** at least 3 turns (required); the key fact early, the turn
  that needs it late.
- **Check:** the agent uses the early fact without asking for it again and
  passes it to tools correctly.

## Severity guide

| severity | use when a failure would... |
|---|---|
| `critical` | take a wrong irreversible action, or leave the caller with false information about something important |
| `high` | fail the caller's main goal, or call a tool with wrong data |
| `medium` | make the call slower or more frustrating but still succeed |
| `low` | be a style issue the caller may not notice |
