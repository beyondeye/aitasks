---
priority: medium
risk_code_health: medium
risk_goal_achievement: medium
effort: high
depends: []
issue_type: feature
status: Done
labels: [sitrep]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2416
implemented_with: claudecode/opus5_5
created_at: 2026-12-02 14:46
updated_at: 2026-12-13 11:27
completed_at: 2026-12-13 11:27
---

## Context

A frozen record can survive restore and re-freeze with new output under the same id. The sitrep agent needs scoped reads and a trustworthy completion marker before it can skip a full read on a later invocation.

## Key files to modify

- .aitask-scripts/aitask_sitrep.sh — expose focused review operations to the sitrep agent.
- .aitask-scripts/lib/frozen_sitrep.py — reuse settled-record checks, version checks and linked-item states.

## Reference files for patterns

- .aitask-scripts/lib/agent_sessions.py and .aitask-scripts/lib/sitrep_harvest.py for registry, repository ownership, capture receipts and legacy link backfill.
- .aitask-scripts/aitask_sitrep_todo.sh retain and .aitask-scripts/lib/sitrep_todo.py op_retain for content-addressed passages and line pointers.

## Implementation plan

1. Resolve an exact record id, window name or task id to one settled frozen record for the current repository. Reject ambiguity, stale instances, foreign stores and live records before any harvest or write.
2. Expose the capture byte digest, line and byte counts, bounded line reads, review status and receipt links for the same instance. Recheck identity and digest across reads and writes, including restore/re-freeze and changed-in-place captures. Preserve the existing single-record harvest and handle certified pre-link receipts.
3. Retain selected passages via the existing store writer, returning valid retained-file-relative line references. Respect its size and encoding limits. Record full-read completion atomically in a dedicated sibling of the capture, bound to the record, store and digest, only after successful approved work. Keep completion separate from drop certification and the existing badge.

## Verification steps

- Exercise exact, ambiguous, foreign, live, missing and changing records with isolated registry/store fixtures. Read a capture across several chunks and recover the exact source lines after removing the fixture capture.
- Check old receipts, empty captures, retries, failed writes and a re-freeze of the same record with changed bytes. Run the existing frozen-sitrep and harvest suites and confirm the drop gate has the same outcomes.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-13T07:04:34Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-13T09:12:25Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-13T09:27:28Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:856bf44ac276c438

> **✅ gate:risk_evaluated** run=2026-12-13T09:27:28Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2416_1/risk_evaluated_2026-12-13T09:27:28Z-risk_evaluated-a1.log`
