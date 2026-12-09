---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: low
depends: []
issue_type: bug
status: Done
labels: [tests, tmux]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2418
followup_kind: upstream_defect
implemented_with: claudecode/opus5_5
created_at: 2026-12-07 12:18
updated_at: 2026-12-09 12:12
completed_at: 2026-12-09 12:12
---

## Origin

Spawned from t2432 during Step 8b review.

## Upstream defect

- tests/test_repick_context.py:741 — SweepTests.test_failed_rollback_leaves_the_entry_ineligible fails deterministically (staging dir never removed) since t2392_1 (ce88e12f0)
- tests/test_shadow_disposition_surfaces.py:142 — SITES anchor '### Review the implementation' matches 0 headings in website/content/docs/workflows/shadow-agent.md
- tests/test_metadata_writer_inventory.py:377 — .aitask-scripts/aitask_skill_verify.sh and .aitask-scripts/lib/doc_review_record.py write under aitasks/metadata but are unclassified
- tests/test_control_routed_explicit_targets.py:125 — `_literal_problem` accepts `-t` anywhere in the argv literal, so `['set-option', '--', '@x', '-t']` (a value, not a target) passes as targeted; same position weakness as the `-s` exemption fixed in t2432 Change Request 1, pre-existing for `-t`

## Diagnostic context

t2432's full Python suite run (`bash tests/run_all_python_tests.sh`, 2026-12-07) ended `PYTHON SUITE: FAILED (runner=pytest, exit=1)` with five failures. Two were the target audit on t2418's untargeted `-s` server-option literals, which t2432 fixed (server-option forms now count only as the word right after the verb: `SERVER_OPTION_FORMS`). The other three touch none of t2432's files and fail on their own when rerun individually:

- `test_repick_context.py`: 1 failed / 56 passed on rerun — `self.assertTrue(wait_for(lambda: not self.staging(token=token).exists()))` stays False.
- `test_shadow_disposition_surfaces.py`: 2 failed — `heading anchor '### Review the implementation' matched 0 lines (expected exactly 1)` on website/content/docs/workflows/shadow-agent.md (a heading was renamed/removed; SITES needs updating, or the page lost the section).
- `test_metadata_writer_inventory.py`: 1 failed — the NewWriterTripwire lists the two files above as unclassified writers under aitasks/metadata (add each to WIRED or KNOWN_UNCOMMITTED / PINNED_FILES with a reason, per aidocs/framework/tui_conventions.md).

The `-t` audit weakness was noticed while narrowing the `-s` exemption: `"-t" in consts` checks membership, not flag position; tmux stops reading flags at `--` or the first operand.

Note: the shared checkout had uncommitted work from other sessions at the time (sitrep/shadow docs, review_loop.py); re-verify each failure against the current HEAD before fixing.

## Suggested fix

Each is independent: fix or re-baseline the repick sweep rollback test (or the sweep it pins); update the shadow-disposition SITES anchor to the current heading; classify the two metadata writers; make the `-t` check position-aware (flags before `--`/first operand) with self-controls like t2432's server-option subtests.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-07T21:14:34Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-08T08:22:01Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-09T09:24:30Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:e89b522229de8a8e

> **✅ gate:risk_evaluated** run=2026-12-09T09:24:30Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2442/risk_evaluated_2026-12-09T09:24:30Z-risk_evaluated-a1.log`
