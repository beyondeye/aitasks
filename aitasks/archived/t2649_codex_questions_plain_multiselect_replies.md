---
priority: high
risk_code_health: medium
risk_goal_achievement: low
effort: medium
depends: []
issue_type: enhancement
status: Done
labels: [codex_questions, codexcli, codeagent, shadow]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2281
implemented_with: claudecode/opus5_6
created_at: 2026-12-27 22:16
updated_at: 2026-12-28 13:06
completed_at: 2026-12-28 13:06
archival_id: arc_c175361c8b9a9415
---

## Goal

A user answering a multi-select question in Codex should never have to type JSON or copy option ids. Replace the JSON entry of the `aitask_questions` server with a pick-list where the choices are few, and with short replies such as `1,3`, `all` or `none` everywhere else.

## Problem

Seen on 2026-12-27 in a Codex shadow pane (`>px`, plan walkthrough, five topics). The form said:

> Page 1/1. Selected so far (exact IDs): [] … Enter JSON with exact IDs, for example {"selected":["id"],"action":"next"}. Allowed actions: ['finish', 'all', 'none']. An empty list must be explicit.

The user has to hand-type JSON into a one-line field, and must also tell `next`, `finish`, `all` and `none` apart on a question that has a single page.

## What was found

- **The JSON is ours.** `form()` in `.aitask-scripts/aitask_questions/server.py` renders a `multi` question as one string field titled "Selection JSON" in `text` mode, which `aitask_questions_mcp.sh` makes the default. `selection.parse_submission` accepts only that JSON, so the reply typed at the prompt after a timeout has to be JSON too.
- **Codex has a real gap behind it.** Its form UI cannot show a checklist. In `codex-rs/tui/src/bottom_pane/mcp_server_elicitation.rs`, `parse_field` returns `None` for `McpElicitationEnumSchema::MultiSelect` in 0.179.0, 0.180.0 and `main` (read 2026-12-27). According to openai/codex#64806 (open), one such field makes the whole form unrenderable and Codex falls back to an approval-only prompt. The built-in `request_user_input` is single-choice only.
- **`AIT_QUESTIONS_MULTISELECT=native` is therefore not a fix.** The server only guards it by protocol version (`< 2025-11-25`). Current Codex negotiates `2026-07-28`, so the guard no longer stops it.
- **What Codex can render:** strings, numbers, booleans, single-select enums, and several fields in one form.
- **Local question store on 2026-12-27:** 11 occurrences with a `multi` question, none completed. Six passed their deadline, two were deferred, two failed with `NoBackChannelError` (fixed by t2553), one was still open. A passed deadline can simply mean nobody was at the pane, so this is a signal and not proof. Nine of the 11 had only one or two options (five had one, four had two).

## Scope

1. **Numbered options.** The form message lists options as `1. Label: description`. Leave out ids, "exact IDs", the page counter on a single page, and the text about actions that do not apply. Show one short line on how to answer.
2. **Plain replies.** Accept numbers (`1,3`, `1 3`), unique labels or ids, `all` and `none`. Use the same parser for the form and for `prompt_answer`. Keep accepting the current JSON object unchanged.
3. **Pick-list for one or two options.** Render a single-select list covering every combination: for one option, that option or none; for two, the first, the second, both or neither. Offer only combinations that `min_selected` and `max_selected` allow. The stored answer keeps today's shape: the list of selected ids in candidate order.
4. **Paging.** Decide in planning whether text entry still needs pages. If pages stay, number options continuously across them, let a plain reply advance or finish on its own, and state clearly what `all` and `none` do on later pages.
5. **Recovery text.** Update the Codex mapping (`.agents/skills/codex_tool_mapping.md`, "Multi-select") so that after a timeout the agent relays the numbered choices, and forwards the user's exact words. Its rule against emulating multi-select with a single-choice question is for agents; say that the server's own pick-list is not covered by it.
6. **Documentation.** Update `aidocs/codeagents/codex_questions.md`, the tool docstrings and `website/content/docs/installation/known-issues.md`, which all show the JSON form.

## Rules to keep

- Only an explicit answer counts. Blank input, a timeout or a closed form is never an empty selection; `none` is.
- An ambiguous or unknown entry refuses the whole reply and records nothing. Never keep just the part that was understood.
- Define precedence for options whose id or label is itself a number, `all` or `none`, and test it.
- Accepted pages stay immutable, repeated submissions stay idempotent, and questions opened before the upgrade can still be answered.

## Decide in planning

- An unreadable form reply currently ends as `invalid_form_response` and drops the question to the prompt without a reason. Consider showing the form again with the reason, since a typo in `1,3` is more likely than a malformed payload.
- Whether `native` mode should be refused for Codex until openai/codex#64806 is resolved, or only documented as unusable.

## Verification

- Unit tests for the reply parser and the pick-list, including the refusal and precedence cases above.
- STDIO process tests on `2025-06-18` and `2026-07-28`, for form and prompt replies, with the old JSON still passing.
- `tests/test_prompt_detection.py` has a fixture of the JSON form; add the new shapes and keep the monitor detecting them as `codex_mcp_form`.
- A live check in a real Codex pane at shadow width (60 columns) with one, two, five and more than one page of options, including an answer typed at the prompt after a timeout.

## Related

- t2366 (question ids that look like JSON) and t2557 (answer length limit) change the same files but fix different defects. They are not part of this task.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-28T09:56:21Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-28T10:13:06Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-28T11:05:36Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-28T11:06:47Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:8e35955b806ae619

> **✅ gate:risk_evaluated** run=2026-12-28T11:06:47Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2649/risk_evaluated_2026-12-28T11:06:47Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-28T11:07:17Z status=pass attempt=1 type=human
>
> Note: archival:arc_c175361c8b9a9415
