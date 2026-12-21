---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: low
depends: [t2520_2]
issue_type: bug
status: Done
labels: [sitrep]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2416
followup_kind: upstream_defect
implemented_with: claudecode/opus5_5
created_at: 2026-12-15 12:09
updated_at: 2026-12-21 12:20
completed_at: 2026-12-21 12:20
archival_id: arc_22313d1e8c0a3c45
---

## Origin

Spawned from t2520_1 during Step 8b review.

## Upstream defect

- `.aitask-scripts/lib/sitrep_focus.py:1055 — write_marker / cmd_complete write the .reviewed marker from a snapshot taken before the write and without the focus lock, so a stale complete can replace a newer review's marker (it then reads REVIEWED:stale and complete must be run again)`
- `.aitask-scripts/lib/sitrep_focus.py:1406 — retain --lines and complete --items (line 1443) call int() on an unbounded digit string, so a number over 4300 digits ends in a ValueError traceback instead of a refusal`

## Diagnostic context

Both were found in code that predates t2520_1, while that task added the stored findings list and its lock. They were left alone there because `complete` and `retain` were out of scope by decision.

- The marker write has the same shape as the ledger and findings writes that t2520_1 guarded: an old session passes its binding check, the agent is restored and frozen again, a new session completes its review, and the old session's write then lands last. No evidence is lost (the marker of the old instance reads as stale), but the new review's completion is gone and must be repeated.
- The digit crash was confirmed by calling `int()` on what `_lines_arg` and `_items_arg` accept for a 5000-digit number. `locate --pointer` had the same fault and was fixed in t2520_1.

Line numbers are those of commit b0a2cf3c8.

## Suggested fix

Run `complete`'s checks and its marker write inside `_locked_binding`, which takes the record's focus lock and checks the binding again under it; a lock timeout should be a refusal like `note`'s `busy_review`. Bound the digit runs in `LINES_RE`, `SEGMENT_RE` and `ITEM_RE`, so oversized numbers are usage errors. `FocusLockTests` in `tests/test_sitrep_focus.py` has the stale-writer tests and controls to copy.

## Coordination with t2520

Order: t2520_2, then this task, then t2520_3 (enforced by `depends`).

- **t2520_2** (`>a` in the sitrep skill) is written against today's `complete`, which has no lock refusal. This task lands after it, so this task owns the skill change: if `complete` gains a busy refusal, add its handling to `>a` in `.claude/skills/aitask-sitrep/SKILL.md.j2`, regenerate the goldens, and extend `tests/test_sitrep_skill_contract.sh`. Re-read the `complete` step there first, because t2520_2 rewrites the text around it.
- **t2520_3** (manual verification) checks `REVIEWED:done` after a live review, so it waits for this task and tests the fixed `complete`.
- **t2545** removes lock files when a record is deleted. If `complete` takes the focus lock by then, its held-lock argument must cover `complete` too.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-18T11:05:05Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-18T11:23:38Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-21T07:26:15Z status=pass attempt=2 type=human

> **✅ gate:review_requested** run=2026-12-21T08:41:06Z status=pass attempt=3 type=human

> **✅ gate:review_approved** run=2026-12-21T09:46:28Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-21T10:20:45Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:a83f839372abb965

> **✅ gate:risk_evaluated** run=2026-12-21T10:20:45Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2544/risk_evaluated_2026-12-21T10:20:45Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-21T10:21:34Z status=pass attempt=1 type=human
>
> Note: archival:arc_22313d1e8c0a3c45
