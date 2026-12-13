# Coverage report: evals.jsonl

- **Cases:** 50
- **Review status:** unreviewed 40, approved 10, rejected 0, needs_changes 0
- **Severity:** critical 5, high 14, medium 31, low 0
- **Plan:** 50 cells, seed 7

## Failure type x language

| failure_type | en-IN | hinglish | hi-IN | ta-IN | total |
|---|---:|---:|---:|---:|---:|
| asr_error | 2 | 2 | 1 | · | **5** |
| interruption | 2 | 2 | 1 | · | **5** |
| long_silence | 2 | 1 | 1 | 1 | **5** |
| self_correction | 2 | 2 | · | 1 | **5** |
| topic_switch | 1 | 2 | 1 | 1 | **5** |
| code_mixing | 1 | 2 | 1 | 1 | **5** |
| angry_or_confused | 2 | 1 | 1 | 1 | **5** |
| out_of_scope | 2 | 1 | 1 | 1 | **5** |
| tool_failure | 2 | 1 | 1 | 1 | **5** |
| context_loss | 1 | 3 | · | 1 | **5** |
| **total** | 17 | 17 | 8 | 8 | 50 |

## Intents

| intent | cases |
|---|---:|
| start_practice_interview | 8 |
| answer_and_get_feedback | 9 |
| schedule_session | 8 |
| reschedule_session | 8 |
| cancel_session | 9 |
| change_role_or_level | 8 |

## Personas

| persona | cases |
|---|---:|
| nervous_fresher | 12 |
| busy_professional | 13 |
| career_switcher | 12 |
| noisy_line_caller | 13 |

## Gaps

- None found.

## Unknowns flagged by the generator

These are rules or tools the system prompt does not define. Confirm them with the agent owner.

- No tool changes a session's role; prompt does not say whether to end the first session before starting a new one when the role changes before the first question. (cases: mi-015)
- No tool returns an existing booking's date, so the agent cannot tell the caller when their current session is. (cases: mi-033)
- Prompt does not say whether a question interrupted mid-sentence counts as 'the first question' for the role-change rule. (cases: mi-035)
- Prompt does not say whether a saved score can be changed or an answer re-attempted. (cases: mi-049)
- Prompt does not say whether candidates receive feedback after the call (email, app, or not at all). (cases: mi-025)
- Prompt does not say whether repeated dropped calls should be reported or passed on. (cases: mi-013)
- Prompt does not say whether the profile level is the default, or which end_session reason to use when restarting at a different level. (cases: mi-023)
- Prompt does not say whether to call end_session with reason error for the failed session before scheduling a new one. (cases: mi-029)
- Prompt does not say whether to offer a different slot or only 'later' after a booking fails twice. (cases: mi-003)
- The prompt's fallback after repeated failure is 'offer to schedule for later', which does not fit a failed cancellation; unclear what to offer instead. (cases: mi-047)

## Sample for human review (10 cases)

| id | failure_type | language | intent | severity | first caller line |
|---|---|---|---|---|---|
| mi-046 | asr_error | en-IN | reschedule_session | high | Hi, ID 760351. Move booking B-2264 to Tuesday the fifteenth, seven thirty pm. |
| mi-045 | interruption | hinglish | start_practice_interview | medium | Hi, ID 395716. Main hotel management se aa raha hoon, practice interview karna … |
| mi-041 | long_silence | hi-IN | start_practice_interview | medium | नमस्ते, मेरी आईडी 284460 है। कस्टमर सपोर्ट, फ्रेशर, हिंदी में। |
| mi-037 | self_correction | ta-IN | reschedule_session | high | வணக்கம், என் ஐடி 479215. நான் டீச்சிங்ல இருந்து சேல்ஸ்க்கு மாறுறேன். என் புக்கி… |
| mi-042 | topic_switch | hinglish | cancel_session | medium | Hello, ID 572219. Mera Sunday wala session B-9902 cancel karna hai. |
| mi-008 | code_mixing | hi-IN | reschedule_session | high | नमस्ते, मेरी ID 457731 है। मेरा mock interview reschedule करना है, booking B-27… |
| mi-004 | angry_or_confused | en-IN | start_practice_interview | medium | Hello? Um, my ID is 381706. My friend said I should practise here, but I don't … |
| mi-048 | out_of_scope | ta-IN | change_role_or_level | medium | வணக்கம், என் ஐடி 731845. நான் இன்ஜினியரிங் கடைசி வருஷம் படிக்கிறேன், ப்ராடக்ட் … |
| mi-047 | tool_failure | hi-IN | cancel_session | critical | हेलो, मेरी आईडी 737105 है। मेरी बुकिंग B-5207 कैंसल करनी है। |
| mi-050 | context_loss | hinglish | cancel_session | critical | ID 841937. Mere do sessions hain Saturday ko, subah wala B-3012 aur shaam wala … |

40 of 50 cases are unreviewed. Only a human reviewer may set review_status.
