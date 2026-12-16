---
priority: high
risk_code_health: medium
risk_goal_achievement: medium
effort: medium
depends: []
issue_type: bug
status: Done
labels: [codexcli, codeagent, codex_questions]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 4a36c12bb96d.681bafac2cb9.d73bba2fc21f
premise_baseline: f7f06a2a43b9d0ba7bfaed5210959acd5d28540f @ 2026-12-16 09:39
file_references: [.aitask-scripts/aitask_questions/server.py, tests/test_aitask_questions_mcp.py]
assigned_to: dario-e@beyond-eye.com
anchor: 2281
implemented_with: codex/gpt6_3_astra
created_at: 2026-12-16 09:39
updated_at: 2026-12-16 15:58
completed_at: 2026-12-16 15:58
---

## Restore attended question dialogs in Codex on MCP 2026-07-28

Codex advertises form support, yet every observed question on the 2026-07-28 protocol immediately falls back to chat. This affects routine choices and plan approvals. Typed answers still work.

## Reproduction and evidence

1. Start Codex CLI 0.177.3 in an opted-in project using the aitask_questions STDIO launcher with Python mcp 2.3.0. Confirm the request uses protocol 2026-07-28.
2. Use aitask_question_ask for a fresh single-choice workflow question. Expect an interactive form and a recorded answer after selection.
3. Observe state=awaiting-chat-answer, transport_outcome=transport_failure and transport.error_type=NoBackChannelError. Inspect the transport events in the question store if the TUI truncates the result.

On 2026-12-16 all four attempts in a downstream task failed this way (inbox acknowledgment, base branch and two plan approval prompts). Elapsed times were 21–40 ms with a 300 s server timeout. The client advertised both form and URL elicitation. The same project's history showed 13 such failures on 2026-07-28 and successful mcp_form answers on 2025-06-18. These dates identify protocol versions.

## Cause and repair direction

In .aitask-scripts/aitask_questions/server.py, present() checks elicitation capabilities and calls session.elicit_form(). This sends a server-initiated elicitation/create request. The installed SDK's modern STDIO dispatcher (_NoServerRequestsDispatchContext in mcp/server/runner.py) sets can_send_request=False and raises NoBackChannelError before the dialog can reach Codex. The generic exception handler then activates the durable chat fallback.

Handle the modern input_required exchange (InputRequiredResult, request state and input responses) for capable clients and verify the exchange with Codex. Bind the response to the original question, attempt and page. Keep the existing back-channel path for older clients and preserve the pending chat fallback when form delivery is unavailable.

## Acceptance and regression coverage

- Exercise a real modern STDIO exchange in tests/test_aitask_questions_mcp.py and smoke-test a Codex dialog. A fresh choice displays, the returned selection resolves once, and resuming a multi-question workflow displays the next form.
- Check text, Other and paged multi-select answers through the shared presentation path. Verify an approval remains bound to its reviewed artifacts and that duplicate or stale replies cannot grant approval.
- Cover timeout, cancellation and unsupported clients. Unanswered prompts remain unanswered and eligible prompts can still be resumed from chat.
- Keep the older 2025-06-18 form tests passing and record the protocol used for each compatibility check.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-16T08:54:45Z status=pass attempt=1 type=human
>
> Note: approval:fce2ba8c93c0486e9c659d3abcb69a59:8b86d2e1465df6b6

> **✅ gate:review_requested** run=2026-12-16T11:03:05Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-16T11:14:19Z status=pass attempt=1 type=human
>
> Note: approval:0def2cd66b834c7f856fea6561142fca:a87bdfa068e5203c

> **🔄 gate:risk_evaluated** run=2026-12-16T13:57:57Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:e40a5d2c78f5117f

> **✅ gate:risk_evaluated** run=2026-12-16T13:57:57Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2553/risk_evaluated_2026-12-16T13:57:57Z-risk_evaluated-a1.log`
