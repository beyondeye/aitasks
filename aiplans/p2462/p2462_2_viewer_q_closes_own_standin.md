---
Task: t2462_2_viewer_q_closes_own_standin.md
Parent Task: aitasks/t2462_frozen_viewers_open_close_dialog.md
Sibling Tasks: aitasks/t2462/t2462_1_*.md, aitasks/t2462/t2462_3_*.md, aitasks/t2462/t2462_4_*.md
Archived Sibling Plans: aiplans/archived/p2462/p2462_*_*.md
Base branch: main
Output branch: main
---

# t2462_2 — viewer q closes own standin

This plan is extracted from the approved parent plan `aiplans/p2462_frozen_viewers_open_close_dialog.md`, which was reviewed through eight rounds of concerns; its "Review concerns" table is reproduced at the end. The design decisions below are binding. Line numbers were measured on 2026-12-09 and may have drifted; re-locate them by symbol name.

## Viewer lifecycle (the contract every child implements)

| Event | Viewer pane | Its minimonitor | Record |
|---|---|---|---|
| **Open**: `reopen <id>` from F or `ait ide` | Fresh window, or an adopted stranded viewer (existing `_fresh` / `_adopt`) | Started by `agent_restore._spawn_companion` → `maybe_spawn_minimonitor`. This is the normal launch path: it honours `tmux.minimonitor.auto_spawn` and the occupancy and lock gates, and arms the viewer pane's `pane-died` cleanup hook (`attach_companion_cleanup_hook`) | `frozen`, location set (`standin-respawned`) |
| **Close**: `close <id>` from F, or `q` in the stand-in | Stamp-guarded `kill-pane` | Guarded kill of the window's managed minimonitor when no other real occupant remains. The window goes with its last pane | `frozen`, location cleared, lease released |
| **Viewer process dies** (crash, or killed from outside; there is no key for this — Ctrl+C is the copy shortcut, `copy_or_quit_hint`, and stays so) | Dead pane (`remain-on-exit`), still stamped | Kept: `aitask_companion_cleanup.sh` abstains for a dying frozen pane by design | `frozen`. The census reports **`exited`** right away. F's *Open* restarts it in place at once; otherwise a monitor's reconcile respawns it within one maintenance interval |
| **Drop** (`k`) | Killed | Goes with the window (existing drop) | Deleted |

`kill-pane` fires no `pane-died`, so close cannot rely on the hook. It removes
the minimonitor explicitly. The hook still covers every exit that does fire
it.

## Design decisions

### 3. `q` closes the record's own stand-in (user decision)

`FrozenAgentApp.action_quit` is overridden; the action id stays `quit`, which
is persisted and shared-scope. **When all of these hold:**
- the app was launched with `--record`;
- `$TMUX_PANE`'s `@aitask_frozen` equals the record id (one
  `display-message` through `_TMUX`);
- a **strict** read of the record shows state `frozen` **and
  `pane_id == $TMUX_PANE`** (the record tracks *this* pane);

then:

1. dispatch `run-shell -b <frozen.sh> close <id> --expect-pane $TMUX_PANE`.
   The engine re-validates under its lease (decision 1, step 3b), so a change
   between this check and the dispatch is refused, never acted on;
2. set `_pending[id]="close"`;
3. show "Closing viewer — record kept…";
4. start the outcome poll.

A successful close kills the pane, and the app with it. If the app survives,
the poll settles with a verdict and the viewer **stays open**, saying why
(for example "a restore is in flight"). A second `q` while the close is
pending notifies "close in flight — wait for it to finish". It names no exit
key.

**The full `q` decision table, evaluated at `q` time:**

| Evidence | `q` does |
|---|---|
| launched with `--record`, the stamp equals the id, a strict read is `ok`, state `frozen`, `pane_id == $TMUX_PANE` | close with `--expect-pane` (above) |
| the stamp equals the id, but the **strict read is unreadable** | **stays open**: "could not read the session store — not closing; try q again" |
| the stamp equals the id, but **the stamp read itself failed** (tmux unreachable) | **stays open**: "tmux could not be read — not closing" |
| the stamp equals the id, the read is ok, but the state is not `frozen` | **stays open**: "record is `<state>` — a restore is in progress" |
| the stamp equals the id and the read is ok, but `pane_id ≠ $TMUX_PANE` (a stranded or stale viewer the record does not track) | plain quit |
| the stamp equals the id and the read is ok, but the record is missing (dropped) | plain quit |
| no stamp / list mode / a record opened from the list (`_open_selected`) | plain quit |

A confirmed stand-in is therefore never sent through a plain quit, which
would leave a dead pane for reconcile to resurrect.

If the engine answers `not_tracked_pane` (a race), the verdict says so, and
the next `q` takes the plain-quit route.

**Ctrl+C is not changed.** It stays the copy shortcut (`copy_or_quit_hint`),
and no doc or help text calls it an exit.

### 4. Outcome evidence for the viewer's poll

- The store is read strictly with a new
  `agent_sessions.read_record_strict(id) -> ("ok"|"unreadable", rec)`. It uses
  `load()`, never `SessionsView` / `load_safe`, which turns an unreadable store
  into an empty one.
- A new pure function, `agent_sessions.close_verdict(status, rec, elapsed, *,
  grace, pane_probe)`, judges the outcome. The order is the design:
  1. **unreadable**: keep polling; past the grace, "could not read the session
     store — outcome unknown".
  2. **`rec` is None from a verified read**: "record no longer exists".
  3. **state is not `frozen`**: "record is now `<state>` (a restore took over)
     — not closed". Pane evidence is not consulted.
  4. **a live lease**: keep polling, up to the ceiling.
  5. **`pane_id == ""`**: "viewer closed — record kept".
  6. **past the grace, `pane_probe == "gone"`**: "viewer closed but its
     location was not recorded — reopen from F or run close again". A retry
     gives `CLOSED|already_gone`.
  7. **past the grace, `pane_probe == "unknown"`**: "tmux could not be read —
     outcome unknown".
  8. **past the grace, otherwise**: "close did not complete (refused or
     failed) — record unchanged".

## Child 2 — t2462_2 viewer: `q` closes its own stand-in

Files:
- `frozenagent/frozenagent_app.py`
- `lib/agent_sessions.py`
- `tests/test_frozenagent_app.py`

1. Add `read_record_strict` and `close_verdict` (decision 4) to
   `agent_sessions.py`, next to `drop_verdict`.
2. Add `_own_standin_pane() -> str | None` to `FrozenAgentApp`. It returns
   `$TMUX_PANE` only when all of these hold, evaluated **at `q` time** with
   no caching:
   - launched with `--record`, and not list-opened;
   - `display-message -p -t $TMUX_PANE '#{@aitask_frozen}'` through `_TMUX`
     equals the id;
   - `read_record_strict` gives `("ok", rec)` with `rec.state == "frozen"`
     and `rec.pane_id == $TMUX_PANE`.
3. Override `action_quit` per decision 3, keeping the action id `quit`:
   - `_refuse_if_pending`;
   - `_run_frozen(["close", rid, "--expect-pane", pane])`;
   - `_pending[rid]="close"`;
   - the header note;
   - `set_interval(POLL_INTERVAL, _poll_close)`.

   `_poll_close` uses `read_record_strict` and `close_verdict`. It probes the
   pane (one `display-message`) only past the grace and only for a frozen
   record, then calls `_finish`.

   Add `"close"` to the `check_action` pending tuple wherever restore and
   drop are dimmed, so restore, re-pick and drop wait for the close.
4. The footer and help label of `q` stay "Quit". The meaning in a stand-in is
   documented in Child 4, and the confirm-free behaviour is deliberate:
   nothing is deleted.
5. **Tests:**
   - A stamped stand-in tracked by the record: `q` dispatches
     `["run-shell","-b", "... close <id> --expect-pane <TMUX_PANE>"]` and does
     not call `exit()`.
   - List mode: `q` exits with no dispatch.
   - A list-opened record: `q` exits with no dispatch.
   - The stamp no longer matches at `q` time (restore re-stamp): `q` exits
     with no dispatch.
   - **A stamped pane that the record no longer tracks** (`@aitask_frozen ==
     id`, but `rec.pane_id` is another pane, i.e. a stranded or stale viewer):
     `q` exits with **no** close dispatch.
   - **The stamp is confirmed but the strict read fails** (malformed store at
     `q` time): the viewer **stays open**, the message names the unreadable
     store, there is no dispatch and no `exit()`, and a later `q` after the
     store is fixed closes it.
   - The stamp read fails (`_TMUX` reports unreachable): stays open, no
     dispatch.
   - The stamp is confirmed and the state is `restoring`: stays open with the
     restore message.
   - The in-flight notice text does not mention Ctrl+C or any exit key.
   - The engine answers `not_tracked_pane` (simulated by the record moving
     after dispatch): the verdict names it, the guard is released, and the
     next `q` quits plainly.
   - **Ctrl+C is unchanged:** with a selection it copies; without one it
     shows the quit hint; it never dispatches close and never exits (existing
     copy-key tests stay green).
   - A refused close: the record is unchanged. After the grace a warning is
     shown, the viewer stays, and the guard is released.
   - A store made unreadable mid-poll (malformed JSON): never "record no
     longer exists"; past the grace, "outcome unknown".
   - A concurrent restore (the record flips to `restoring`): the "restore
     took over" verdict, even though the pane is gone.
   - A second `q` while pending gives the in-flight notice.
   - `close_verdict` / `read_record_strict` unit tests.
   - `FooterCopyKeysTests` unchanged.
   - **Live**, in `test_frozen_close_live.sh` or
     `test_frozenagent_standin_stamp.sh`, with the **real** viewer as the
     stand-in:
     - `send-keys q` removes the viewer pane and its minimonitor;
     - the record is `frozen` with an empty `pane_id`;
     - a later `reconcile` does not resurrect it;
     - `reopen` brings both back.

## Verification (whole parent, for context)

- Unit tests:
  - `python3 -m pytest tests/test_agent_freeze.py tests/test_agent_reopen.py
    tests/test_agent_frozen_ops.py tests/test_frozenagent_app.py
    tests/test_monitor_frozen_filter.py
    tests/test_minimonitor_key_hints_modes.py
    tests/test_minimonitor_top_chrome_render.py
    tests/test_shortcut_overrides_survive.py`, plus the dialog tests;
  - `bash tests/test_shortcuts_registry_coverage.sh`.
- Shell and live:
  - `bash tests/test_frozen_dry_run_wrapper.sh`;
  - `bash tests/test_frozen_close_live.sh`;
  - re-run `bash tests/test_frozen_reopen_live.sh`,
    `bash tests/test_freeze_engine_live.sh` and
    `bash tests/test_frozenagent_standin_stamp.sh`;
  - `bash tests/test_no_raw_tmux.sh`;
  - `shellcheck .aitask-scripts/aitask_frozen.sh`.
- Docs: `python3 website/check_links.py --build`.
- Manual check, by the manual-verification sibling:
  1. freeze agents in two repos;
  2. open `F` in the minimonitor at 40 columns; close one repo's viewers and
     see the windows and minimonitors go and the records stay;
  3. open them again and see them land with their minimonitors in the right
     sessions;
  4. press `q` in a stand-in: it closes, and is still closed 10+ minutes
     later;
  5. `kill -KILL` a stand-in's process from another shell: F shows it
     `exited`, and Open restarts it in place with one minimonitor;
  6. press Ctrl+C with a selection in a viewer: it copies, and does not
     exit.

## Step 9 (Post-Implementation)

Follow the normal Step 9: review, commit, archival, and merge to main (current branch, no worktree). The parent archives when the last child is archived.

## Risk

### Code-health risk: low
- The `action_quit` override changes a shared-scope action's behaviour in one app only; the action id stays `quit` · severity: low · → mitigation: none (shortcut-override and copy-key tests stay green)

### Goal-achievement risk: medium
- `q` changes meaning in a stand-in, from "exit, and get resurrected later" to "close, keep the record". Users who relied on `q` to restart a stuck viewer lose that; F's *Open* is the replacement and the docs explain it · severity: medium · → mitigation: none (a user decision; documented in t2462_4; covered by the manual-verification sibling)

## Review concerns: what carries over after the rescope

| Concern | Status |
|---|---|
| Window collapse / companion identity / occupant count / minimonitor process type | Kept, for close's associated-minimonitor cleanup (decision 2). |
| Close after partial failure | Kept (decision 1, step 5; Child 1 tests). |
| Viewer outcome evidence / poll always runs | Kept, now for `q` (decisions 3-4, Child 2). |
| Current-root eligibility | Kept (decision 6). |
| Dead viewer census (round 5) | The census kind `exited` (tracked + `claim.dead`), with survivor still decided first. Open on an exited viewer respawns it in place under the lease, with a re-classification, through the core shared with reconcile. Tested before any reconcile, in unit and live tests. |
| Quit target pane (round 5) | `q` sends `close <id> --expect-pane $TMUX_PANE` only when the stamp matches and a strict read shows that the record tracks this pane. The engine re-validates `rec.pane_id == expected` under the lease before any kill. F passes the census pane the same way. A stamped but untracked pane is tested in both the engine and the viewer. |
| Ctrl+C shortcut (round 5) | Ctrl+C stays `copy_or_quit_hint`, and every "hard exit" claim is removed. Crash recovery is tested by an external `kill -KILL` in an isolated tmux. |
| Stale recovery snapshot (round 6) | `respawn_if_stamped(require_dead=True)` puts `#{pane_dead}` in the same guarded dispatch, before the ready-mark clear and the respawn. The new `pane-live` miss leads reconcile to `KEEP|pane_live` with no write. Tested in unit (old observation, then a live pane at the pause) and live (paused reconcile, then F restart) (decision 1c). |
| Restore rollback regression (round 8) | Confirmed: `_respawn_standin` is also called from `_reconcile_freezing`, `_reconcile_restoring` (session-mismatch rollback over a live restore process) and `_reconcile_aborting`. `require_dead` is now a keyword with no default, True only for frozen-viewer recovery (reconcile and reopen). The other three callers keep today's dispatch byte-for-byte. Covered by `ReconcileRestoringTests` unchanged, new live-pane rollback rows, and a call-site pin. |
| Unknown tmux outcome (round 7) | In `require_dead` mode, `pane-gone` means verified absence only. A failed pre-read, or a failed or unparseable after-read following the dispatch, returns `unknown`. The core then keeps the location, writes nothing and releases the lease. Reconcile reports `RECONCILE_FAILED|outcome unknown`, and reopen reports `REOPEN_FAILED`. Tested: an unreadable after-read after the dispatch leaves the location in place (decision 1c, Child 1 tests). |
| Restart race live test (round 7) | A new `pause_at("reconcile_pre_lease")` sits between the dead-pane observation and the lease. The live test pauses there, lets `reopen` finish, resumes reconcile, and asserts that the viewer pid and stored pane are unchanged. A unit row covers the same ordering. |
| Restart outcome contract (round 6) | The core returns distinct outcomes. Reopen spawns the companion and reports `REOPENED` only on `respawned` (verified respawn plus store write). Pane disappearing after classification is tested (decision 1b table). |
| Quit when check fails (round 6) | A confirmed stamp with an unreadable store, an unreachable tmux, or a non-frozen state keeps the viewer open with the reason. The in-flight hint names no exit key. Tested (decision 3 table, Child 2). |
| Explicit companion spawn, companion spawn eligibility, hand-started process control | Removed by the user's rescope. Opening uses the normal launch path; F has no companion actions; hand-started minimonitors are never touched. |
