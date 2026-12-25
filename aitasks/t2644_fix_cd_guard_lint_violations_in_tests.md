---
priority: medium-low
priority_changed_at: 1798197186398-415b19d7
priority_reasons: [correctness_risk, cleanup]
priority_explanation: "No reported line was found to reach live files today, but the check is always red, so a new dangerous cd would go unnoticed; violations grew from none to 15 files in ten days."
priority_verified_at: 2026-12-25 13:13
effort: low
depends: []
issue_type: bug
status: Ready
labels: [tests]
gates: [risk_evaluated]
anchor: 600
followup_kind: upstream_defect
created_at: 2026-12-25 13:04
updated_at: 2026-12-25 13:13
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
