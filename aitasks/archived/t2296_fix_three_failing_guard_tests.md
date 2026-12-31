---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: low
depends: []
issue_type: bug
status: Done
labels: [codex, workflow]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2281
followup_kind: upstream_defect
implemented_with: claudecode/opus5_6
created_at: 2026-11-13 14:16
updated_at: 2026-12-31 12:53
completed_at: 2026-12-31 12:53
archival_id: arc_b28bae5dc397745f
---

## Origin

Spawned from t2281 during Step 8b review.

## Upstream defect

- `tests/test_workflow_phase_standalone.sh:155-157` — the guard expects two `agent_key_from_command(shadow_command)` call sites in `.aitask-scripts/monitor/minimonitor_app.py`; there are none (`grep -c` gives 0), so "two documented shadow-side sites" fails (11/12).
- `tests/test_codex_no_plan_injection.sh` — fails on "dangling references to the removed plan-mode machinery": `.aitask-scripts/retired_scripts_manifest.txt:58` (`aitask_codex_plan_invoke.py`) and `:73` (`lib/codex_plan_policy.sh`) list the removed files the test forbids references to.
- `tests/test_issue_update_ledger.sh:231` — an unconfined `( cd "$REPO" && … \` chain is reported by `tests/lib/cd_guard_scan.py` as `unconfined-andchain`, so `tests/test_cd_guard_lint.sh` fails (91/92).

## Diagnostic context

All three were observed failing on 2026-11-13 on `main` at `530a62f96`, while closing t2281. None of the files involved was changed by t2281. t2281's own new test file had a missing `enter_scratch_cwd` call that the same lint caught; that was fixed inside t2281, which is how the remaining lint failure was isolated to `test_issue_update_ledger.sh`.

## Suggested fix

For each test, decide whether the test or the code is stale: the shadow-side call sites may have been renamed or removed on purpose (update the count and comment), the retired-scripts manifest is probably a legitimate place to name removed files (exempt it in the test), and the `cd` chain needs the guarded form from `aidocs/framework/testing_conventions.md`.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2535** id=2026-12-15T07:57:31Z.c428e0c4a02876f7b9ba0826 from=t2535 from_verified=yes at=2026-12-15T07:57:31Z base=0bbc37f440c5cb6c12849ea05389a8f12f42bed3 base_branch=main dirty=yes host=omg16
>
> | Stale item (advisory, from t2535): the third item in this task, the cd-guard lint failure at
> | tests/test_issue_update_ledger.sh:231, appears to be fixed already by commit 25cc60714
> | (t2308, "Fix cd-guard lint violation and brainstorm list --help").
> | 
> | After commit 0bbc37f44 (t2535), `bash tests/test_cd_guard_lint.sh` passed 92/92 on the live
> | tree, run on 2026-12-15. So this item probably needs no work: re-run the lint to confirm
> | before planning it.
> | 
> | t2535 did not check the other two items (tests/test_workflow_phase_standalone.sh and
> | tests/test_codex_no_plan_injection.sh). They may still fail.

> **✉ note:t2510_7** id=2026-12-30T16:45:42Z.94a90bb25e98ca4f9fab2c67 from=t2510_7 from_verified=yes at=2026-12-30T16:45:42Z base=d5349de87cca619be86fc4fe8259b012402c8663 base_branch=main dirty=yes host=omg16
>
> | Advisory, from t2510_7 (checked at commit e58002aaf).
> | 
> | tests/test_workflow_phase_standalone.sh still fails (12 of 13), but on another check
> | than the one this task describes. The shadow-side check "two documented shadow-side
> | sites go through it" passes now. What fails is "five classify call sites resolve the
> | agent": it expects 5 matches of `agent_key_from_pane(pane.current_command` in
> | .aitask-scripts/monitor/monitor_core.py and finds 4.
> | 
> | The count went from 5 to 4 in commit e5428aba0 (t2602). Whether the fifth site was
> | removed on purpose was not checked. t2296 and t2341 both name this test file.

> **👁 note:read** id=2026-12-30T17:02:31Z.a111623ed66dd814793424f4 by=t2296 at=2026-12-30T17:02:31Z mode=explicit ids=2026-12-15T07:57:31Z.c428e0c4a02876f7b9ba0826

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-30T20:51:20Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-30T20:53:51Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-31T10:51:04Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-31T10:52:36Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:7e50599ae62dcab8

> **✅ gate:risk_evaluated** run=2026-12-31T10:52:36Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2296/risk_evaluated_2026-12-31T10:52:36Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-31T10:53:45Z status=pass attempt=1 type=human
>
> Note: archival:arc_b28bae5dc397745f
