---
priority: medium-low
priority_changed_at: 1798197186398-415b19d7
priority_reasons: [correctness_risk, cleanup]
priority_explanation: "No reported line was found to reach live files today, but the check is always red, so a new dangerous cd would go unnoticed; violations grew from none to 15 files in ten days."
priority_verified_at: 2026-12-25 13:13
risk_code_health: low
risk_goal_achievement: low
effort: low
depends: []
issue_type: bug
status: Done
labels: [tests]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 600
followup_kind: upstream_defect
implemented_with: claudecode/opus5_6
created_at: 2026-12-25 13:04
updated_at: 2026-12-28 11:36
completed_at: 2026-12-28 11:36
archival_id: arc_d62cb29b36293a70
---

## Origin

Spawned from t2634 during Step 8b review.

## Upstream defect

- `tests/test_integration_resolver.sh:487 — unguarded or unconfined cd calls make tests/test_cd_guard_lint.sh fail (90 of 92); also reported in test_integration_fields_roundtrip.sh, test_integration_fields_sync.sh, test_merge_lock_broker.sh, test_review_hold_pick_sequence.sh, test_sync_branch_mode_automerge.sh, test_task_worktree_helper.sh, test_update_ledger_lock.sh, test_zip_old.sh and lib/integration_fixture.sh, and test_archive_utils.sh, test_frozen_fleet_batch_live.sh, test_session_hook_install.sh, test_stale_lock.sh and test_who_edits.sh never call enter_scratch_cwd`

## Diagnostic context

`bash tests/test_cd_guard_lint.sh` gave 90 passed, 2 failed on 2026-12-25, with the same result in a clone of `408afc038` without t2634's change. The two failing checks are "no cd/pushd guard violations in tests/" and "every cwd-changing test calls enter_scratch_cwd first". The lint's own output lists every file and line; the list above is a snapshot, so run it again first. None of these files was changed by t2634.

The lint exists because an unguarded `cd` that fails leaves a test running in the caller's directory, usually this checkout, where its later writes land in live files.

## Suggested fix

Give each reported `cd` the guarded form from `aidocs/framework/testing_conventions.md`, and call `enter_scratch_cwd` (`tests/lib/scratch_cwd.sh`) first in the five suites that lack it. Do not loosen the scanner unless a reported line is shown to be safe. Run each edited suite as well as the lint.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2634** id=2026-12-25T11:13:45Z.4b1ac664696b97898797070f from=t2634 at=2026-12-25T11:13:45Z base=6b9dc18effd4a3f9401defeb94d1299fdf9de8b6 base_branch=main dirty=yes host=omg16
>
> | Advisory context, found while assessing this task's priority on 2025-12-25 style
> | evidence from the current tree. It corrects parts of the task body.

> **✉ note:t2634** id=2026-12-25T11:13:55Z.21d760b183ac8fa9e13835fc from=t2634 at=2026-12-25T11:13:55Z base=6b9dc18effd4a3f9401defeb94d1299fdf9de8b6 base_branch=main dirty=yes host=omg16
>
> | Advisory context, found while assessing this task's priority on 2026-12-25.
> | This replaces note 2026-12-25T11:13:45Z.4b1ac664696b97898797070f, which was sent
> | unfinished by mistake: ignore that one.
> | 
> | 1. The task body overstates the danger. It says an unguarded cd that fails
> |    usually leaves the test running in this checkout. For the lines reported now,
> |    that does not seem to be the case:
> |    - The nine test files with cd violations call enter_scratch_cwd first, so they
> |      start in an empty, read-only directory. tests/lib/integration_fixture.sh
> |      does not, but every test found sourcing it does. A stray write there should
> |      fail with EACCES (not when run as root).
> |    - tests/test_task_worktree_helper.sh:485 returns to PROJECT_DIR, but only
> |      prints its summary after that.
> |    - The five files without enter_scratch_cwd looked safe at the lines read:
> |      guarded, or confined to a subshell. test_who_edits.sh, for example, moves to
> |      its own temp dir with `|| exit 1`.
> |    Not checked: only the reported lines and their surroundings were read, not
> |    every test in full.
> | 
> | 2. What the failure costs: while the lint is always red, a new and really
> |    dangerous cd would go unnoticed.
> | 
> | 3. The violations are recent. A t2535 note on t2296 says the lint passed 92/92
> |    on 2026-12-15. On 2026-12-25 it gave 90/92, with 15 files reported.
> | 
> | 4. Small overlap with t2296: its third item is an older failure of this same lint
> |    (tests/test_issue_update_ledger.sh:231). That t2535 note says t2308 already
> |    fixed it, and the lint output of 2026-12-25 does not list that file.

> **👁 note:read** id=2026-12-27T07:12:20Z.69a0757fd6c394044f4c8c24 by=t2644 at=2026-12-27T07:12:21Z mode=explicit ids=2026-12-25T11:13:45Z.4b1ac664696b97898797070f,2026-12-25T11:13:55Z.21d760b183ac8fa9e13835fc

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-27T10:25:17Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-27T10:32:07Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-28T09:27:25Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-28T09:36:26Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:bc4697e9e7efe2d4

> **✅ gate:risk_evaluated** run=2026-12-28T09:36:26Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2644/risk_evaluated_2026-12-28T09:36:26Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-28T09:36:49Z status=pass attempt=1 type=human
>
> Note: archival:arc_d62cb29b36293a70
