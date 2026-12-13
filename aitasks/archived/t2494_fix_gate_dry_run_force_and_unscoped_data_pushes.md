---
priority: medium
risk_code_health: medium
risk_goal_achievement: low
effort: low
depends: []
issue_type: bug
status: Done
labels: [skills, gates]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2464
followup_kind: upstream_defect
implemented_with: claudecode/opus5_5
created_at: 2026-12-11 12:34
updated_at: 2026-12-13 21:55
completed_at: 2026-12-13 21:55
---

## Origin

Spawned from t2476 during Step 8b review.

## Upstream defect

- `.aitask-scripts/lib/gate_orchestrator.py:420 — Engine.run() returns through _force_one(gate) before the dry_run check at :446, so --gate with --dry-run runs the verifier and appends to the ledger`
- `.claude/skills/task-workflow/crash-recovery.md:167 — unscoped ./ait git push (a bare push from the data worktree; a shared remote.<r>.push or push.default=matching publishes main); same pattern in plan-approved-stop.md:136, task-data-push.md:30 and Step 9's post-archival push`

## Diagnostic context

t2476 fixed stale skill statements. Review rounds found:

1. `/aitask-run-gates` documented `--gate <name> [--dry-run]` as combinable and
   forwarded both to `aitask_run_gates.sh run`. The engine's `run()` handles
   `gate is not None` first and returns `_force_one(gate)`, so the dry-run flag
   is silently ignored: a "preview" force-runs an unlocked machine gate's
   verifier and writes a ledger entry. t2476 only made the skill reject the
   combination (`--gate <name> | --dry-run`); the engine still accepts it.
2. `./ait git push` is `task_git push --quiet` with no refspec
   (`lib/task_utils.sh` `_task_push_once`). The data worktree shares the code
   checkout's git config, so a `remote.<name>.push` refspec for main or
   `push.default=matching` publishes `main` from there too (pinned by
   `tests/test_web_merge_cleanup.sh` AD control). t2476 moved aitask-wrap to
   `aitask_web_merge.sh publish-data --data-only`, which pushes exactly
   `refs/heads/aitask-data` to its `aitask-data` upstream and refuses anything
   else. The task-workflow procedures listed above still use the bare push.

## Suggested fix

1. In `Engine.run()` (or the CLI), refuse `--gate` together with `--dry-run`
   (or give a force-run a read-only preview path), with a test.
2. Scope the task-data push in `_task_push_once` (explicit
   `<sha>:refs/heads/aitask-data` refspec, as `publish-data` does) so every
   `./ait git push` caller is fixed at once, or move the listed procedures to
   `publish-data --data-only`; regenerate goldens and headless prerenders.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-13T13:08:11Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-13T19:55:32Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:d4233694f730b191

> **✅ gate:risk_evaluated** run=2026-12-13T19:55:32Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2494/risk_evaluated_2026-12-13T19:55:32Z-risk_evaluated-a1.log`

> **✅ gate:review_approved** run=2026-12-13T19:55:44Z status=pass attempt=1 type=human
