---
priority: medium
effort: high
depends: []
issue_type: feature
status: Implementing
labels: [frozen_agents, minimonitor, monitor, tmux]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
children_to_implement: [t2462_1, t2462_2, t2462_3, t2462_4]
assigned_to: dario-e@beyond-eye.com
created_at: 2026-12-09 09:02
updated_at: 2026-12-09 12:55
---

## Goal (revised scope, user, 2026-12-09)

Let the user open and close frozen agents' **viewer windows** (the
`ait frozenagent --record <id>` stand-ins) per repository, without ever
deleting the frozen records:

1. **`F` in monitor and minimonitor.** It lists frozen records grouped by
   repository and shows which have an open viewer (open / exited / closed /
   stranded / survivor). It opens or closes the viewers of the selected
   records, which can be whole repositories or single records.
2. **Opening a viewer** starts its associated minimonitor through the normal
   launch path (`agent_restore._spawn_companion` → `maybe_spawn_minimonitor`,
   which honours `tmux.minimonitor.auto_spawn` and arms the `pane-died`
   cleanup hook).
3. **Closing a viewer** removes its associated minimonitor (when no other real
   agent shares the window) and keeps the record `frozen`, with its location
   cleared. Reconcile then has nothing to resurrect, and a later open brings
   the viewer back with its minimonitor.
4. **`q` in a viewer that is the record's own stand-in** closes it the same
   way. Today `q` leaves a dead pane (`remain-on-exit`) that a monitor's
   reconcile respawns within one maintenance interval, which is why quitting
   a viewer never stuck. `q` elsewhere (list mode, a record opened from the
   list, a stray viewer the record does not track) still quits.
5. **A viewer whose process died** (crash or external kill) shows as
   `exited`. F's *Open* restarts it in place. Otherwise reconcile restores it,
   as today.

## Removed from the original scope

- Companion counts and status in F.
- Separate companion spawn/despawn actions and their per-root scoped commands.
- Process control for hand-started minimonitors.
- The viewer `D` key (`q` takes its role).

Companion cleanup that the viewer lifecycle needs is kept.

## Tests (required)

Opening and closing a viewer handles its associated minimonitor and preserves
the frozen record: unit tests plus a live isolated-tmux test
(`tests/test_frozen_close_live.sh`).

## Plan and children

The approved plan is `aiplans/p2462_frozen_viewers_open_close_dialog.md`
(design decisions 1-7, the viewer lifecycle table, and the review concerns).
It is implemented as children:
- t2462_1: engine (`close`, minimonitor cleanup, `census`, exited-viewer
  respawn, the open guarantee);
- t2462_2: viewer `q`;
- t2462_3: the `F` dialog;
- t2462_4: docs.

The re-pick-with-context action stays out of scope; it waits on t2392.

## Related

- t2461: companion placement in `maybe_spawn_minimonitor`, which opening calls.
- t2460: server-wide `--despawn-all` / `--respawn-all`.
- t2445: minimonitor tick beside frozen agents.
- t1847 / t2039: `gone` / `reopen` / `companions`, and the `ait ide` offer.
