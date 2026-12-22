---
priority: high
risk_code_health: medium
risk_goal_achievement: low
effort: medium
depends: []
issue_type: feature
status: Done
labels: [task-workflow, gates]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 4a36c12bb96d.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 600
implemented_with: claudecode/opus5_5
created_at: 2026-12-21 18:11
updated_at: 2026-12-22 16:37
completed_at: 2026-12-22 16:37
archival_id: arc_f63fec90b0fe82b5
---

## Context

t2510_3 (child inheritance in workflow) verifies a shared-worktree integration
child in the parent's integration worktree before it may archive. A plain
`ait gates run` cannot serve as that verification:

- `compute_unlocked` skips gates that are already satisfied, and `run`
  short-circuits once all are satisfied, so a pass recorded before a repair (or
  before a sibling's commit) is reused rather than re-checked.
- Once `max_retries` is spent the gate is `blocked: exhausted` and never runs
  again in a fresh round.
- `Engine.run` loops inside one invocation until the budget is spent, so one
  call is not one attempt.

This child adds a `--fresh-attempt` mode that runs every machine gate exactly
once per call, with a verdict line the workflow can bind. It is
orchestrator-only, reusable outside integration mode, and testable on its own.
t2510_3 consumes it, so t2510_3 depends on this child, and t2510_9 (activation)
depends on it as well.

Today `gate_orchestrator.py`'s parser takes `rest[0]` as the task id and ignores
a trailing unknown flag: `ait gates run <id> --fresh-attempt` prints
`No gates declared; nothing to do.` and exits 0 on an ungated task. Part of this
child is making an unknown `run` flag a usage error.

## Contract: `ait gates run <id> --fresh-attempt`

Files: `.aitask-scripts/lib/gate_orchestrator.py`, plus the passthrough in
`.aitask-scripts/aitask_run_gates.sh`.

- The active set is classified first:
  - `set=empty` → `verdict=none`, nothing run;
  - `set=nonmachine` → `verdict=pass`, nothing run;
  - `set=machine` → run.
- Every `type: machine` gate with a shell verifier (not `kind: procedure`)
  runs **once**, in topological order. The run ignores the ledger status,
  `max_retries` and the stuck heuristic.
  - A gate runs only when its predecessors are satisfied in **this** attempt
    (machine predecessors) or in the ledger (human or procedure predecessors).
  - Otherwise the gate is
    `not_run:<upstream_failed|upstream_error|upstream_pending>`.
- There is no fallback into normal dispatch, and human and procedure gates are
  never run.
- `attempt_id = <iso>-fa-<token_hex(6)>`, and the attempt's run ids carry that
  suffix. `_run_machine_gate` takes a `run_tag` and returns the gate's terminal
  status; an unresolvable verifier gives `error`.
- The last line of output is:
  `ATTEMPT:<id>|set=<empty|nonmachine|machine>|verdict=<none|pass|fail|error|pending>|ran=<g,…>|not_run=<g:cause,…>|kept=<g,…>`.
  `verdict=none` ⇔ `set=empty`.
- Exit codes: 0 for any verdict, 1 on a read failure, 2 on usage. Usage covers
  combining the flag with `--gate` / `--dry-run`, and any unknown `run` flag.
- Plain `run` keeps its behaviour, except that unknown flags are now rejected.

## Tests

Use a fixture registry `g_build → g_test`, plus a human gate `g_ok`, with
explicit budgets and ledgers, exact invocation counts (invocation logs) and full
`archive-ready` lists.

- `max_retries` 0 and 1 controls. The plain run loops internally (Δ1/Δ2), then
  gives Δ0 with `blocked: exhausted` and the dependents' `blocked: upstream`
  lines; the fresh attempt still runs Δ1.
- Both dependency directions:
  - a stale downstream pass is re-run;
  - a predecessor broken by a repair gives `BLOCKED:g_build,g_test`.
- An interrupted re-entry.
- Human approvals are kept (`kept=`), never re-run.
- `error` vs `fail` (an unresolvable verifier gives `error`).
- Upstream pending (a human predecessor that is not yet satisfied).
- Set classification: empty, nonmachine, machine.
- Attempt and run-id uniqueness with `iso_now` patched to a fixed second.
- An unknown flag on `run` exits 2, and `--fresh-attempt` with `--gate` or
  `--dry-run` exits 2.

## Consumer

t2510_3's `integration-child.md` `## Step 9 verification (shared)`:

- It records `V_attempt=$(git rev-parse refs/heads/<integration branch>)`
  immediately before the call.
- It runs `ait gates run <id> --fresh-attempt` in the integration worktree.
- It binds the single last `ATTEMPT:` line, classifying `set` and `verdict`.
- It treats a missing or duplicate line as infrastructure (a stop in flight).

Keep the field names and the exit contract stable; t2510_3's plan
(`aiplans/p2510/p2510_3_child_inheritance_in_workflow.md`) depends on them.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-22T08:36:42Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-22T09:49:18Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-22T14:20:18Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-22T14:37:33Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:c8c5e2d515a5c042

> **✅ gate:risk_evaluated** run=2026-12-22T14:37:33Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2510_12/risk_evaluated_2026-12-22T14:37:33Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-22T14:38:36Z status=pass attempt=1 type=human
>
> Note: archival:arc_f63fec90b0fe82b5
