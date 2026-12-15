---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: low
depends: []
issue_type: bug
status: Done
labels: [task_workflow, claudeskills]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2392
followup_kind: upstream_defect
implemented_with: claudecode/opus5_5
created_at: 2026-12-14 16:17
updated_at: 2026-12-15 09:57
completed_at: 2026-12-15 09:57
---

## Origin

Spawned from t2511 during Step 8b review.

## Upstream defect

- `tests/test_cd_guard_lint.sh — fails on the live tree (2 of 92): unguarded / unconfined-andchain cd in tests/test_web_merge_cleanup.sh:69,137,315, tests/test_merge_lock_broker.sh:752-996, tests/test_codex_entrypoints_tool_mapping.sh:304, and no enter_scratch_cwd call in test_codex_entrypoints_tool_mapping.sh, test_tmpdir_guard.sh, test_web_merge_cleanup.sh (all committed at HEAD, untouched by this task)`

## Diagnostic context

While verifying t2511 (which touched only the headless release fixture and its
two callers), `bash tests/test_cd_guard_lint.sh` reported 90 passed, 2 failed on
the live tree (section "1. live tree"):

- FAIL "no cd/pushd guard violations in tests/" — offenders reported by
  `tests/lib/cd_guard_scan.py`:
  - `tests/test_codex_entrypoints_tool_mapping.sh:304` unconfined-andchain
    `(cd "$PROJECT_DIR" && git ls-files -co --exclude-standard -- \`
  - `tests/test_merge_lock_broker.sh:752, 760, 796, 847, 936, 996` unconfined-andchain
  - `tests/test_web_merge_cleanup.sh:69` unguarded `cd "$SEED"`;
    `:137`, `:315` unconfined-andchain
- FAIL "every cwd-changing test calls enter_scratch_cwd first" —
  `test_codex_entrypoints_tool_mapping.sh` (first cd at line 209),
  `test_tmpdir_guard.sh` (first cd at line 505), `test_web_merge_cleanup.sh`
  (first cd at line 69).

None of these files had uncommitted edits at the time; they are as committed at
HEAD (adce5a2e6 era). Line numbers are as of that tree — re-run the lint for the
current list. Ready task t2296 fixes an earlier cd-guard failure in a different
file (`tests/test_issue_update_ledger.sh:231`); this is a separate set of
offenders. The archived t2308 fixed a previous round of the same lint.

## Suggested fix

Make each flagged cd exit-guarded (`cd "$X" || exit 1`) or confine the `&&`
chain to a subshell the scanner accepts (see `tests/lib/cd_guard_scan.py` and
`aidocs/framework/testing_conventions.md`), and add
`. tests/lib/scratch_cwd.sh; enter_scratch_cwd` to the three files that change
cwd without it. Re-run `bash tests/test_cd_guard_lint.sh` and each touched test.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-14T16:17:41Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-15T07:12:59Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-15T07:57:43Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:e2cdaaaeb275b856

> **✅ gate:risk_evaluated** run=2026-12-15T07:57:43Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2535/risk_evaluated_2026-12-15T07:57:43Z-risk_evaluated-a1.log`
