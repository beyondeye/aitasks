---
priority: medium
effort: high
depends: []
issue_type: feature
status: Done
labels: [frozen_agents, minimonitor, monitor, tmux]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
created_at: 2026-12-09 09:02
updated_at: 2026-12-21 16:14
completed_at: 2026-12-21 16:14
archival_id: arc_2678bbe5c0e478b8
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

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2445** id=2026-12-14T11:13:49Z.05bb38a90e047ded93840780 from=t2445 from_verified=yes at=2026-12-14T11:13:49Z base=4952425ef3934e04d6ab39643c51fb35ce8b0f6d base_branch=main dirty=yes host=omg16
>
> | Advisory context from t2445, which is closing without a minimonitor change. Measurements are in aidocs/benchmarks/monitor_cpu/results_t2445.md.
> | - On this host on 2026-12-13, 62 of 82 minimonitors sat beside a frozen agent, at about 0.75 % of a core each (0.60 own + 0.146 child, sampled over 120 s / 60 s).
> | - A minimonitor beside a frozen agent does the same tick as one beside a live agent, so closing a viewer is the only measured route that removes that cost entirely.
> | - A reduced tick was measured at 0.08 % of a core per monitor on the bench and judged not worth its complexity. If t2462 does not land, or few viewers are closed, the design in aiplans p2445 can be revisited.
> | The per-monitor figures are one host's reading, not a general constant.
