---
priority: medium
effort: medium
depends: [2649]
issue_type: manual_verification
status: Done
labels: [verification, manual]
active_gates: []
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 4a36c12bb96d.681bafac2cb9.08c6f06389cd
verifies: [2649]
premise_baseline: 4c0f0d1dffa605e8c833bb43e749b5358918b820 @ 2026-12-28 13:06
assigned_to: dario-e@beyond-eye.com
anchor: 2281
followup_kind: manual_verification
created_at: 2026-12-28 13:06
updated_at: 2026-12-28 13:42
completed_at: 2026-12-28 13:42
archival_id: arc_2c9877cd93bc64c3
---

## Manual Verification Task

This task is handled by the manual-verification module: run
`/aitask-pick <id>` and the workflow will dispatch to the
interactive checklist runner. Each item below must reach a
terminal state (Pass / Fail / Skip) before the task can be
archived; Defer is allowed but creates a carry-over task.

**Related to:** t2649

## Verification Checklist

- [x] In Codex with a real model, open a five-option multi-select question, press Esc, and check that the agent relays every numbered choice with its full description and how to answer — PASS 2026-12-28 13:42 auto: Codex 0.179.0, gpt-6.3-astra; Esc on a five-option form, all 5 numbered choices relayed with full descriptions (text compared) plus how to answer
- [x] Reply at the prompt with `1,3`, then check that the agent forwards the exact words and says which options were recorded — PASS 2026-12-28 13:42 auto: prompt_answer sent as "1,3" unchanged; agent reported Installation guide and Monitor reference as recorded
- [x] On a question with more than six options, reply `all` on page 1 and check that page 2 opens and the agent does not treat it as the whole question — PASS 2026-12-28 13:42 auto: eight options, all on page 1 typed in the form and again at the prompt; page 2 opened with 6 selected both times, final answer left option 8 out
- [x] Type a wrong reply such as `1-3` in the Codex form and check that the form comes back with a clear reason — PASS 2026-12-28 13:42 auto: 1-3 in the form; same form returned with: Not recorded: "1-3" is a range, list each number.
- [x] In `ait monitor`, check that a Codex pane showing a multi-select form is marked as waiting for you — PASS 2026-12-28 13:42 auto: ait monitor showed PROMPT and 1 awaiting while the form was open, Active while the agent worked

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:workflow_done** run=2026-12-28T11:43:35Z status=pass attempt=1 type=human
>
> Note: archival:arc_2c9877cd93bc64c3
