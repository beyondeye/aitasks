---
priority: medium-high
priority_changed_at: 1798457104179-50422800
priority_reasons: [user_facing]
priority_explanation: "Low-effort fix with broad impact across the monitoring tools. Being notified immediately matters even for infrequent questions; by the code, the monitors otherwise notice a Codex question that offers \"Other\" only after its form expires (about 5 minutes)."
priority_verified_at: 2026-12-28 13:25
risk_code_health: low
risk_goal_achievement: low
effort: low
depends: []
issue_type: bug
status: Done
labels: [codex_questions, codexcli, codeagent, shadow]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2281
followup_kind: upstream_defect
implemented_with: claudecode/opus5_6
created_at: 2026-12-28 13:06
updated_at: 2026-12-28 22:59
completed_at: 2026-12-28 22:59
archival_id: arc_ca19ce8a8495f581
---

## Origin

Spawned from t2649 during Step 8b review.

## Upstream defect

- `.aitask-scripts/lib/agent_prompt_patterns.py:377 — codex_mcp_form does not match the two-field form (choices with "Other") of Codex 0.179.0, whose footer has two rows, so the monitor does not flag that pane as waiting for the user`

## Diagnostic context

t2649 captured every form of the `aitask_questions` server in Codex 0.179.0, in a 60-column pane. It extended `codex_mcp_form` to the new one-field footer (`enter to submit | f6 to decline | esc to cancel`). A choice question with `allow_other` has two fields, and Codex gives such a form another footer. No Codex pattern matches this screen (checked against the patterns after t2649):

```
  Field 1/2 (2 required unanswered)
  Server: aitask_questions

  Pick or type
  Blue:
  Green:
  Other: None of the listed options: type your own answer.
  If you picked a listed option, enter a note or type none
  to continue. If you picked Other, enter your own answer.

  oth
  Pick or type
  › 1. Blue
    2. Green
    3. Other
  enter to submit answer | ←/→ to navigate fields
  f6 to decline | esc to cancel
```

The capture shows the first field only. The second field (the typed note or answer) was not captured, and neither was a wider pane, where the footer may be laid out differently.

## Affected features

The pattern is in the shared registry `lib/agent_prompt_patterns.py`, so this is not only an `ait monitor` bug. While such a form is on screen:

- **`ait monitor` and `ait minimonitor`:** neither marks the pane as waiting for the user.
- **Workflow phase** (`lib/workflow_phase.py`, `QUESTION_WIDGET_KINDS`): the form is not recognised as a question, so the phase falls back to the one in the gate ledger.
- **Shadow approval check** (`lib/shadow_approval.py`, `RE_CODEX_MCP_FORM`): the pane is not reported as `mcp_form`.
- **`ait sync`** (`lib/pane_state_probe.py`): the probe answers `active`, so the sweep does not commit that agent's pending task files. This is the safe direction.
- **`ait applink`** (`applink/pusher.py`): the mobile companion gets the same missing `awaiting_input` state.

Not affected: answering the question, and a question that waits at the prompt after the form closed, which the monitors read from the question store (`aitask_questions/waiting.py`).

This list comes from reading the code. Only the pattern was tested against the captured screen, so check each feature with the fix.

## Suggested fix

Capture both fields in a narrow and a wide pane, then accept those footers in `codex_mcp_form` with the same structural anchors and negative controls as the one-field footer. `tests/test_prompt_detection.py`, `tests/test_workflow_phase.py` and `tests/test_shadow_approval.py` cover the pattern. Update "Monitor recognition" in `aidocs/codeagents/codex_questions.md`.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-28T15:56:34Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-28T16:35:34Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-28T20:43:31Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-28T20:59:24Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:a216c2f81188530e

> **✅ gate:risk_evaluated** run=2026-12-28T20:59:24Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2656/risk_evaluated_2026-12-28T20:59:24Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-28T20:59:52Z status=pass attempt=1 type=human
>
> Note: archival:arc_ca19ce8a8495f581
