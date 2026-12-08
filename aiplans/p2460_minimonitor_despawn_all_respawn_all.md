---
Task: t2460_minimonitor_despawn_all_respawn_all.md
Created by: aitask-wrap (retroactive documentation)
---

## Summary

Adds two fleet verbs to `ait minimonitor`, both acting on every session of the
gateway's tmux server:

- `--despawn-all [--dry-run]` stops every minimonitor wherever it runs.
- `--respawn-all [--existing-only] [--dry-run] [--stagger SECS] [--wait SECS]`
  acts on code-agent windows only: restarts each minimonitor in its own pane,
  then adds one to every agent window that has none.

## Files Modified

- `.aitask-scripts/lib/minimonitor_fleet.py` (new) — one `list-panes -a` read,
  a pure per-pane classifier (`companion` / `by_hand` / `monitor` / `agent` /
  `helper` / `ignored`, frozen first), `despawn_all`, `respawn_all` and the CLI.
  Adding to a window delegates to `agent_launch_utils.maybe_spawn_minimonitor`
  with `agent_pane=` and `detached=True`, so its gates (project `auto_spawn`,
  window prefixes, three-pane limit, per-server spawn lock) still decide and no
  viewer's focus moves. All tmux calls go through the `TmuxClient` gateway.
- `.aitask-scripts/aitask_minimonitor.sh` — dispatches both verbs before the
  single-instance guard, as `--loop-log` already is: they start no TUI and are
  normally run from a window that already holds a minimonitor.
- `.aitask-scripts/monitor/minimonitor_app.py` — `--help` epilog listing
  `--loop-log`, `--despawn-all` and `--respawn-all` (the shell dispatches them
  before argparse, so they were invisible in the help).
- `tests/test_minimonitor_fleet.py` (new) — 15 tests, tmux gateway faked.
- `website/content/docs/tuis/minimonitor/how-to.md` — "How to Restart Every
  Minimonitor".
- `website/content/docs/tuis/minimonitor/reference.md` — the two verbs, their
  options, the output lines and the exit status.

## Probable User Intent

A running minimonitor keeps the code it started with. The server held 34
instances, many 10 days old, so fixes such as t2449 (per-tick tmux forks) did
not reach them, and there was no way to restart them for the whole server. The
user asked for a command that despawns all and respawns all, then narrowed the
scope mid-implementation: despawn stops every minimonitor, including those
beside other TUIs or processes; respawn acts only on code-agent windows (live
or frozen).

## Final Implementation Notes

- **Actual work done:** the two verbs, help text, unit tests and website docs,
  as listed above.
- **Deviations from plan:** N/A (retroactive wrap — no prior plan existed)
- **Issues encountered:** N/A (changes were already made before wrapping)
- **Key decisions:**
  - A companion is recognised by its start command (`ait minimonitor`), the same
    evidence the spawn path uses for a booting companion. A minimonitor started
    by hand in a shell pane has a live marker but another start command: despawn
    ends only its process (SIGTERM to the marker's pid, shell pane kept), and
    respawn skips it as `started_by_hand`.
  - Restart in place is `set-option -pu @aitask_monitor_kind` followed by
    `respawn-pane -k`: pane id, size, focus and the agent's `pane-died` cleanup
    hook survive. The marker is cleared first, otherwise the new process's
    single-instance guard reads the old live marker and exits. `RESTARTED` is
    reported only once the pane carries a live marker different from the old
    one; otherwise `UNVERIFIED` and exit 1.
  - A code-agent window is one holding a frozen stand-in or named with the fixed
    prefix `agent-` (`AGENT_WINDOW_PREFIX`). It does not read a project's
    `tmux.monitor.agent_window_prefixes`.
  - Each minimonitor runs its own repository's code: the pane command is the
    bare `ait minimonitor`, resolved by the global `ait` shim from the pane's
    directory. The fleet logic itself runs from the checkout the verb is typed in.
- **Verification (live `-L ait` server, 2026-12-08):**
  - `--despawn-all`: 34 despawned, then 81 despawned (8.3 s); panes gone equal
    panes reported; 84 windows and 43 frozen panes unchanged; no marker left.
  - `--respawn-all` after a despawn: 81 spawned in 43 s, one per agent window,
    all live-marked, none in a non-agent window, each on its own repo's code,
    active pane of every window and every client's focus unchanged.
  - Restart in place: run on one pane only (`%7`, beside a frozen agent), twice.
  - `tests/test_minimonitor_fleet.py` 15/15, `tests/test_no_raw_tmux.sh` pass,
    `website/check_links.py --build` pass.
- **Not verified:** restart in place at scale; the hand-started (process-only)
  despawn against a real process; a `kill-pane` / `respawn-pane` failure against
  real tmux. One window (`aitasks:agent-pick-2403`) came back with a 5x1
  companion beside a 5x1 agent pane; whether that pane was already that small
  was not recorded.
- **Pre-existing, unrelated:** `tests/test_no_lib_to_tui_import.sh` fails on
  `shadow_approval.py`.
