---
priority: high
risk_code_health: medium
risk_goal_achievement: medium
effort: medium
depends: []
issue_type: bug
status: Done
labels: [git, sync, concurrency, robustness]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 1599
followup_kind: upstream_defect
implemented_with: claudecode/opus5_5
created_at: 2026-12-01 17:17
updated_at: 2026-12-06 12:37
completed_at: 2026-12-06 12:37
---

## Origin

Spawned from t1956 during Step 8b review.

## Upstream defect

- `.aitask-scripts/aitask_sync.sh — do_push republishes commits a rewound/rewritten remote dropped (no fork-point boundary check before pushing); the board's background sync inherits it`
- `.aitask-scripts/aitask_pick_own.sh:commit_and_push — an unguarded claim prints OWNED after a failed best-effort claim commit`

## Diagnostic context

t1956 made the pick-time task_sync recover past other sessions' uncommitted
files (guarded fast-forward, guarded merge, isolated resolver, CAS publish). To
keep a pick from republishing what a rewound or rewritten remote dropped, it
added a fork-point boundary check (`gm_boundary_check` in
`lib/guarded_merge.sh`: `merge-base --fork-point <tracking-ref> H` must equal
`merge-base H U` whenever the checkout has commits the upstream lacks). When the
check fails, every claim stops with `STATUS_UNVERIFIED:history_unverified`
before the lock (user decision: stop the pick; no persistent push block).

Out of t1956's scope, by that decision:

1. `ait sync` (and with it the board's background sync) runs its own
   `do_push` without this check. After a remote rewind, a checkout that still
   holds the dropped commits pushes them straight back. This is independent of
   any pick, and pre-dates t1956.
2. An ordinary (unguarded) claim prints `OWNED:<id>` even when its best-effort
   claim commit failed (`commit_and_push` warns "could not commit the t<id>
   claim" and continues). The workflow then proceeds as if the claim had been
   persisted.

## Suggested fix

1. Before `do_push`, run the same boundary check (`gm_boundary_check` from
   `lib/guarded_merge.sh`, already sourced by `aitask_sync.sh`) whenever local
   is ahead; on refusal report a dedicated status (no push) and point at
   `./ait git log @{u}..HEAD`. Consider also adopting `gm_bound_apply`
   (start-bound apply) in sync's own guarded merge.
2. Make a failed claim commit visible to the caller: a distinct output line or
   non-OWNED status the task-workflow skill handles. Mind that the stdout
   grammar is parsed by the task-workflow and pickrem skills (Claude, Codex and
   OpenCode trees).

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-05T20:19:07Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-06T10:33:40Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-06T10:37:26Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:01194f93869a0e52

> **✅ gate:risk_evaluated** run=2026-12-06T10:37:26Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2407/risk_evaluated_2026-12-06T10:37:26Z-risk_evaluated-a1.log`
