---
priority: medium
risk_code_health: medium
risk_goal_achievement: low
effort: medium
depends: []
issue_type: enhancement
status: Done
labels: [minimonitor, monitor, frozen_agents]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
implemented_with: claudecode/opus5_5
created_at: 2026-12-14 13:37
updated_at: 2026-12-15 18:41
completed_at: 2026-12-15 18:41
---

## Goal

When the followed agent is **frozen**, let the pick flows drop it as part of
the pick instead of forcing a separate `k` → confirm afterwards:

1. **Minimonitor `n` (pick next sibling)** — typical case: a frozen agent of a
   child task; `n` picks the next sibling. Offer an opt-in "also drop the
   frozen agent" choice.
2. **Minimonitor `p` (pick task by number, "regular pick")** — offer the same
   opt-in drop where today the "kill followed agent" checkbox is simply hidden
   for a frozen agent.
3. **Full monitor `n`** (`action_pick_next_sibling`) has the same refusal and
   should get the same option for parity (no `p` exists there).

Today the user must, after every such pick, press `k` in the old window and
confirm `FreezeConfirmDialog` — annoying and easy to forget.

## Current behaviour (verified on HEAD 4952425ef)

- `minimonitor_app.py` `action_pick_next_for_own` → `_launch_pick_for_own` →
  `_launch_pick`: after a successful launch, `_kill_target_state(pane)` returns
  `"frozen"` and the app only notifies *"Followed agent is frozen — launched
  without kill; drop it with k"*.
- `minimonitor_app.py` `_on_pick_number_entered`: `kill_offered = snap is not
  None and not self._is_frozen(snap)` — no checkbox at all for a frozen agent
  (comment cites t2054).
- `monitor_app.py` `_launch_pick_for_sibling`: frozen → *"<name> is frozen —
  not killed; drop it with k"*.
- **Dialog/act mismatch (bug):** `NextSiblingDialog` (`monitor_shared.py`)
  decides its warning only from `closes_current_pane(task_id, status)`, so for a
  frozen Done child it says *"Current agent pane will be killed (task is
  Done)"* while the launch path keeps the pane. Fix together with this task.

## Why the frozen case was refused (keep this invariant)

t2057 (merging t2058/t2059) made the pick flows refuse frozen targets because
`kill_agent_pane_smart`'s frozen branch is an **unleased** kill-then-drop: it
can tear down a stand-in whose record a restore coordinator owns, and it
deletes the capture (the only copy of the agent's output) without warning.
**The new option must NOT route through `kill_agent_pane_smart`.** No prior
decision rejected an explicit opt-in drop; only the silent unleased one.

## Suggested approach

- Reuse the leased primitive `MonitorSharedMixin._drop_frozen(snap)` →
  `_run_frozen_detached(["drop", record_id])` → `aitask_frozen.sh drop`
  (lease, preflight, kill, verify, delete; `DROP_REFUSED:<id>|in_flight` while
  a restore is in flight). It runs as `tmux run-shell -b`, so it survives the
  minimonitor being torn down when the frozen window collapses.
- **Order is load-bearing:** drop only **after** the incoming agent launched
  successfully (same rule `_launch_pick` documents for the live kill).
- Re-read at drop time (`_kill_target_state` / snapshot `frozen_record_id`):
  drop only if the pane is still frozen with the same record id; a pane that
  was restored meanwhile (now live) must not be killed by this path unless the
  user's live-kill choice applies.
- **Opt-in, never default-on:** the checkbox / choice must state that the
  captured output is deleted and cannot be undone (wording parity with
  `_confirm_drop_frozen`). Consider showing the frozen sitrep badge state
  (`_frozen_sitrep_state` / `format_frozen_sitrep_badge`, "drop ok" etc.,
  t2337) next to it so the user sees whether the output was harvested.
- `NextSiblingDialog`: needs to know the current pane is frozen (new ctor arg)
  so it (a) stops promising a kill and (b) offers the drop choice (e.g. a
  checkbox or a "Pick + drop frozen" button). Keep the narrow (minimonitor)
  layout usable — see t1818 for the overflow class of bug in
  `FreezeConfirmDialog`, and t1563 for the docked-row rule in
  `TaskPickConfirmDialog`.
- `TaskPickConfirmDialog`: add a frozen-drop variant of the kill checkbox
  (distinct label/dismiss payload so a "kill" tick can never turn into a drop
  or vice versa).
- Notifications: the drop outcome is polled by `_poll_frozen_outcome`; when the
  minimonitor dies with the window that toast is lost — acceptable, but the
  full monitor should surface it.

## Touchpoints

- `.aitask-scripts/monitor/minimonitor_app.py` — `action_pick_next_for_own`,
  `_on_own_next_result`, `_launch_pick_for_own`, `_launch_pick`,
  `_on_pick_number_entered`, `_on_pick_confirmed`
- `.aitask-scripts/monitor/monitor_app.py` — `action_pick_next_sibling`,
  `_on_next_sibling_result`, `_launch_pick_for_sibling`
- `.aitask-scripts/monitor/monitor_shared.py` — `NextSiblingDialog`,
  `TaskPickConfirmDialog`, `_drop_frozen`, `_kill_target_state`
- `.aitask-scripts/monitor/minimonitor_keys.py` — help text for `n` / `p` if
  the behaviour description changes
- Tests around t2057/t2426 pick-flow kill semantics (grep tests for
  `launched without kill` / `NextSiblingDialog` / `TaskPickConfirmDialog`)
- Website docs for minimonitor / monitor `n` / `p` if they describe the frozen
  refusal

## Related (not folded)

- t2462 (frozen viewers open/close dialog), t2416 (sitrep review of one frozen
  agent before drop), t1818 (FreezeConfirmDialog overflow).

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-15T10:22:53Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-15T16:39:25Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-15T16:41:33Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:2525453118c8a42f

> **✅ gate:risk_evaluated** run=2026-12-15T16:41:33Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2528/risk_evaluated_2026-12-15T16:41:33Z-risk_evaluated-a1.log`
