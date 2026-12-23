---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: medium
depends: []
issue_type: bug
status: Done
labels: [bash_scripts, concurrency]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2170
followup_kind: upstream_defect
implemented_with: claudecode/opus5_6
created_at: 2026-12-22 16:38
updated_at: 2026-12-23 12:36
completed_at: 2026-12-23 12:36
archival_id: arc_9df487962f36b022
---

## Origin

Spawned from t2170 during Step 8b review.

## Upstream defect

- `.aitask-scripts/lib/ledger_block.sh:286` / `.aitask-scripts/lib/gate_ledger.py:2478` — the note append (`note_<id>` lock) and gate append (`gate_<id>` lock) writers each replace the whole task file under independent locks, so a concurrent note and gate append can lose one another's record

## Diagnostic context

t2170 made `aitask_update.sh` hold a task's note AND gate locks (note → gate order) for its whole read-modify-write, so `ait update` no longer loses either kind of record. The two append writers themselves were left as they were:

- `ait note` appends under `note_<id>` only; `ledger_block.sh` builds the new file in a temp file and swaps it in (`_ait_ledger_swap_tmp`).
- `aitask_gate.sh append` appends under `gate_<id>` only; `gate_ledger.py` rewrites the file with `_atomic_write(path, new_text)`.

Each reads the whole file, adds its record, and replaces the whole file. Neither holds the other's lock, so a note and a gate run appended at the same moment race: the later swap is built from a copy that lacks the earlier record. t2170's stress group (`tests/test_update_ledger_lock.sh` group 11) deliberately runs update+note and update+gate separately and never note+gate mixed, for this reason.

## Suggested fix

Make each append writer also hold the other ledger's lock for its read-modify-write, in the order documented in the `lib/ledger_block.sh` header (note before gate; child before parent). `ait_ledger_lock_set_acquire` (added by t2170) already provides an owned multi-lock set. Then add the mixed note+gate stress case.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-23T07:32:17Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-23T07:37:52Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-23T10:28:30Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-23T10:36:31Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:a4e4a5119520e113

> **✅ gate:risk_evaluated** run=2026-12-23T10:36:31Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2605/risk_evaluated_2026-12-23T10:36:31Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-23T10:37:15Z status=pass attempt=1 type=human
>
> Note: archival:arc_9df487962f36b022
