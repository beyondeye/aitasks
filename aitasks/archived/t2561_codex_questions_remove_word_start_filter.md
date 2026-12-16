---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: low
depends: []
issue_type: enhancement
status: Done
labels: [codex_questions, codexcli]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 4a36c12bb96d.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2281
implemented_with: codex/gpt6_2_sol
created_at: 2026-12-16 16:59
updated_at: 2026-12-16 18:22
completed_at: 2026-12-16 18:22
---

## Goal

Remove the entire `_hedged` filter from the Codex attended-question server's word-start matcher for typed choice replies. Let the ordinary ordered matching rules decide whether a reply uniquely selects a label.

## Reproduction

During t2551's manual-verification prompt, the user answered `no` to the choices “No, skip (Recommended)” (ID `skip`) and “Yes, I'll write the items”. The server rejected `no` as an unknown choice while accepting both `n` and `yes`. The question stayed pending. The filter originated in t2330's fuzzy matcher and t2411 explicitly retained it when introducing word-start matching. The user now wants it removed completely.

## Scope

- In `.aitask-scripts/aitask_questions/store.py`, remove the `_hedged` check, its negation and hedge-word list, its punctuation and symbol veto, and any code or imports used solely by that filter. Apply the same rule to every label without special cases for yes/no, individual words, or workflow checkpoints.
- Preserve the existing exact and normalized ID and label precedence, ordered label prefixes from the first word, permitted filler skips, visible-character requirements, ambiguity rejection, and literal-only handling of the server-added Other option. Punctuation that survives normalization participates in ordinary word matching.
- Update the tool description in `.aitask-scripts/aitask_questions/server.py` and the matching rules in `aidocs/codeagents/codex_questions.md`. Review the Codex tool mapping for consistency.

## Acceptance and verification

- With the reproduced choices, `no`, `NO.` and `no skip` select `skip`. Verify through `aitask_question_resume` that the server records the raw reply and reports the resolved option. Keep `n` and `yes` working.
- Cover the general rule with cases such as `no merg` matching “No merge” and `star+t imp` matching “Star+t implementation”. A unique prefix can now select “Notify the team” from `no` or “Approve now” from `approve no`. Document this consequence of full filter removal.
- When both “No, skip” and “Notify the team” are offered with unrelated IDs, `no` is ambiguous and leaves the question pending. Unmatched extra words, typos and missing non-filler words still fail. For example, `do delete` cannot select “Do not delete branch”.
- Update the obsolete refusal expectations and run the matcher and MCP suites in `tests/test_aitask_questions.py` and `tests/test_aitask_questions_mcp.py`.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-16T15:27:35Z status=pass attempt=1 type=human
>
> Note: approval:1be73f1c4c86478e9d1f7bfa1ac78417:77d5370c62740a0d

> **✅ gate:review_requested** run=2026-12-16T15:30:32Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-16T16:16:50Z status=pass attempt=1 type=human
>
> Note: approval:2fcc879ff100413ea5fefbd765f29990:2cc47b1bb5c7df5b

> **🔄 gate:risk_evaluated** run=2026-12-16T16:22:40Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:3a040d6e5d784b1c

> **✅ gate:risk_evaluated** run=2026-12-16T16:22:40Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2561/risk_evaluated_2026-12-16T16:22:40Z-risk_evaluated-a1.log`
