---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: low
depends: []
issue_type: bug
status: Done
labels: [sitrep, monitor, opencode]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2175
followup_kind: upstream_defect
implemented_with: claudecode/opus5_5
created_at: 2026-12-01 12:10
updated_at: 2026-12-07 14:55
completed_at: 2026-12-07 14:55
---

## Origin

Spawned from t2199 during Step 8b review.

## Upstream defect

- .aitask-scripts/monitor/review_loop.py:634-635 — `_OPENCODE_STATUS_ROW_RE` requires three `·` fields; OpenCode 1.18.34 with openai/gpt-6.2-sol renders a two-field status row (`Build · GPT-6.2 Sol OpenAI`), so an idle agent classifies as a dialog and every sitrep TUI request (and likely shadow readiness) is refused `not_ready:dialog`

## Diagnostic context

t2199's window smoke (`ait sitrep open --agent-string opencode/openai_gpt_6_2_sol`
in a scratch sample project, private tmux socket): the agent greeted and sat idle
with an empty input box, but pressing `n` in the sitrep TUI showed "Not sent: the
agent is waiting for an answer to a dialog" (`refused:not_ready:dialog`). The same
smoke on Codex submitted `>n`.

Offline reproduction from a raw `capture-pane -e` of the agent pane:
`review_loop.shadow_state(raw, 'opencode')` → `dialog`, with NO entry of
`PROMPT_PATTERNS_BY_AGENT['opencode']` matching. The verdict comes from
`_opencode_box_state` step 4: the last gutter row above the `╹▀▀▀` border is
`┃  Build · GPT-6.2 Sol OpenAI` (mode · model + provider, no effort field), and
`_OPENCODE_STATUS_ROW_RE` (`^\s*┃\s+\S+\s+·\s+.+\s+·\s+\S+\s*$`) needs a second
`·`, so the box is treated as "not the composer" → SHADOW_DIALOG. The regex was
measured on GPT-5.4 (t1520), whose row carries an effort field.

Consumers of `shadow_state` for opencode are affected the same way (sitrep request
delivery, the minimonitor's shadow recheck via `agent_submit`, shadow readiness).

t2199 documented the user-facing symptom and workaround (type the shortcode into
the agent pane) on website/content/docs/tuis/sitrep/reference.md ("Request
results"), tuis/sitrep/how-to.md and workflows/sitrep.md. Revisit those
sentences once fixed.

## Suggested fix

Accept a status row with two or more `·`-separated fields inside the gutter
(keep the gutter + `·` anchors that exclude the transcript's `▣  Build · GPT-5.4`
line), re-measure live on a model with and without an effort variant, and add
the two-field capture to tests/sitrep_request_fixtures.py with a negative control.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-06T16:05:51Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-07T10:23:26Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-07T12:55:20Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:ffb195e30a64bd51

> **✅ gate:risk_evaluated** run=2026-12-07T12:55:20Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2405/risk_evaluated_2026-12-07T12:55:20Z-risk_evaluated-a1.log`
