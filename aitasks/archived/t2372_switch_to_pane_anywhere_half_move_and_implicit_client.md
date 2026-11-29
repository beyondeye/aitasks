---
priority: medium
risk_code_health: medium
risk_goal_achievement: low
effort: medium
depends: []
issue_type: bug
status: Done
labels: [sitrep, tmux]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2175
followup_kind: upstream_defect
implemented_with: claudecode/opus5_5
created_at: 2026-11-27 01:28
updated_at: 2026-11-29 13:19
completed_at: 2026-11-29 13:19
---

## Origin

Spawned from t2349 during Step 8b review (upstream defect). It also carries the
t2338 note's wider blast radius that t2349 left out of scope ("keep
`switch_to_pane_anywhere`'s other callers unchanged").

## Upstream defect

- `.aitask-scripts/lib/agent_launch_utils.py:2116` — `switch_to_pane_anywhere`
  makes three separate calls: a lookup, then `switch-client`, `select-window`
  and `select-pane`.
  - **Half move.** When the destination pane dies (or moves) after its lookup
    but its session and window survive, `switch-client -t =<session>`
    succeeds and `select-pane` then fails. The function returns False, but
    the client is left in the destination session on another pane. Measured
    on tmux 3.8 in t2349; see the t2349 archived plan's live case 9dX.
  - **Implicit client.** Without `client=`, the switch lets tmux pick the
    client, so when the caller's own client has gone, whichever client tmux
    finds is moved. This was reproduced for the cold path in t2338's live
    case 5X.

## Callers to fix

- `.aitask-scripts/monitor/monitor_core.py:6001`: the `spawn_sitrep`
  `focused` branch, `switch_to_pane_anywhere(agent)`.
- `.aitask-scripts/monitor/monitor_core.py:6116`: the `spawn_sitrep` repair
  branches, `switch_to_pane_anywhere(agent)`.

  Both can read the launch-time `_SitrepClient` (`_sitrep_launch_client`,
  caller-pane targeted, control clients refused) and use the guarded
  `switch_client_to_pane` that t2349 added. Pin each with
  `tests/test_sitrep_window_select_live.sh` style cases.
- `.aitask-scripts/monitor/monitor_core.py:4590`: the monitor's own jump to a
  pane. It needs its own client source; the monitor runs over a control
  client in its helper session (t2051), so "the current client" is the
  control client.

## Diagnostic context (from t2349)

- `switch_client_to_pane(pane_id, *, client, client_pid)`
  (`lib/agent_launch_utils.py`) performs the name+pid check and ONE
  `switch-client -c <name> -t $S:@W.%P` in a single `if-shell -F` dispatch.
  - The full target makes tmux refuse a dead or moved pane before anything
    moves. Measured on 3.8 and on a real 3.3a.
  - Its stage A is the `#{L:}` client loop (tmux 3.4 and newer), with an
    exact `#{==:…,1}` match. On 3.3a the unknown `L:` expands to a truthy
    literal, so a truthiness guard is unsafe there.
  - Its stage B is the client tmux resolves for the dispatching process's
    context (`TMUX`/`TMUX_PANE`). Its outcomes are `moved`, `absent`,
    `skipped` and `failed`.
- `tests/test_sitrep_window_select_live.sh` has `AIT_LIVE_TMUX_BIN=<tmux>`,
  which runs the whole file against another tmux, e.g. the Debian 3.3a binary
  the user extracted for t2349.

## Suggested fix

- Give `switch_to_pane_anywhere` the single full-target switch
  (`switch-client [-c <c>] -t $S:@W.%P`), which removes the half move for
  every caller.
- Move the two `spawn_sitrep` branches to `switch_client_to_pane` with the
  launch-time client.
- Decide separately what client source the monitor jump should use.

Keep `tests/test_multi_session_primitives.sh` Tier 1b
(`switch_to_pane_anywhere` call order) in step with any change to its call
shape.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-11-27T12:15:09Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-11-29T11:14:43Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-11-29T11:18:55Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:42617921987ee0fc

> **✅ gate:risk_evaluated** run=2026-11-29T11:18:55Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2372/risk_evaluated_2026-11-29T11:18:55Z-risk_evaluated-a1.log`
