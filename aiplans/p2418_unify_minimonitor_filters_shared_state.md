---
Task: t2418_unify_minimonitor_filters_shared_state.md
Base branch: main
Output branch: main
---

# t2418 — Unify the minimonitor filters into one cycle, shared by every instance

## Context

The minimonitor has two independent list filters: `P` (`toggle_parked_visibility`,
backed by `_hide_inactive` in `monitor_shared.py`) and the t2217 shift+arrow cycle
(`_STATUS_FILTERS` in `minimonitor_app.py`). The task merges them into one cycle
(`all → active → PLAN → IMPLEMENT → POSTIMPL → inactive`). It also makes the active
filter shared by every minimonitor on the tmux server through a server-global tmux
user option, set and read through the existing monitor gateway client. `ait monitor`
keeps `P` unchanged.

Current-branch mode (profile `fast`): work lands on `main`; no worktree.

## Design decisions (pinned)

- **Option:** `@aitask_minimonitor_filter`, **server scope** (`set-option -s` /
  `show-options -sqv`). It is reached through `self._monitor.tmux_run_async`: the
  monitor's own `TmuxClient`, which carries the `AITASKS_TMUX_SOCKET` / `-L ait`
  socket args. So the scope is "every minimonitor viewing this tmux server", which
  is the same agent universe each of them lists, across all sessions and projects.
  No raw tmux call is added (`tests/test_no_raw_tmux.sh` stays green), and there is
  no new module-level gateway helper, so no test patch lists change.
- **Both tmux calls run OFF the input path, in their own workers, never awaited by
  `_refresh_data`.** Under FALLBACK (in-process) mode `_wants_offpump_scan()` is
  false, so a keypress's `call_later(self._refresh_data)` runs inline on the App
  message pump. `run_async_via_control` (`lib/tmux_exec.py:841`) can spend one
  timeout on the control backend and a second on the subprocess fallback. An
  awaited read in the tick would therefore hold keyboard input for up to two
  timeouts. Instead:
  - **Read worker** (`_kick_shared_filter_read`, synchronous, called at the top of
    every `_refresh_data` after the `_monitor is None` check): it starts one
    `run_worker(self._read_shared_filter(), group="mini-filter-read",
    exit_on_error=False)` when no read is already in flight
    (`_filter_read_inflight`) and no publish is in flight. The tick never waits on it.
  - **Publish worker** (`_kick_filter_publish`): see step 2.
  - **A remote adoption re-renders through an off-pump, read-only refresh, never
    `call_later(self._refresh_data)`.** That call defaults to `scan=True`: under a
    subscribed client it goes to `_dispatch_scan_refresh`
    (`monitor_shared.py:1162`), so N receiving minimonitors would each request a
    server scan for a display-only change, and in FALLBACK it runs inline on the
    input queue. Adoption calls `_dispatch_filter_refresh()`, a new helper. It
    creates `self._refresh_data(scan=False)` and hands it to `run_worker(…,
    group="mini-filter-refresh", exit_on_error=False)`, which is the documented "only
    genuine escape" from the pump (`minimonitor_app.py:2110-2128`). If scheduling
    raises, it closes the coroutine (no never-awaited warning). If a tick is already
    in flight, the re-entrancy guard turns this refresh away, and
    `_maybe_retick_for_filter` catches the missed target. **The retick changes to
    the same `_dispatch_filter_refresh()`** instead of `call_later(self._refresh_data)`,
    so it is off-pump and `scan=False` on every route. A local keypress keeps its
    own `call_later(self._refresh_data)` (the t2217 user-action route, unchanged).
    Under a server, a keypress whose scan was turned away is still re-dispatched
    by `_maybe_rerun_refresh`.
  - **Scheduling failures never strand a flag.** Each launcher sets its busy flag,
    then wraps `run_worker` in `try`. On an exception it closes the coroutine and
    clears the flag: the read launcher, so later reads still start; the publish
    launcher, which also applies the **same failure reconciliation as a failed
    write** (`_on_filter_publish_failed()`: `seen = None`, gen bump, warning toast),
    so an optimistic local change that never reached tmux converges on the next
    read.
- **Not folded into the own-window `list-panes`.** `parse_own_window_listing` is the
  all-or-nothing identity validator behind `k` / `n` / Enter. Folding a
  user-settable value into it would let a stray tab or newline fail identity, and
  every followed-agent action would be refused.
- **Adoption rules: change detection, stale-read rejection, and failure
  reconciliation.**
  - `_shared_filter_seen: str | None`: the last shared value this instance observed
    or successfully wrote. `None` means "unknown: the next fresh successful read is
    authoritative". It starts `None`, so a new instance adopts whatever is already
    set.
  - `_filter_share_gen: int`: bumped on every local filter change and on every
    publish completion (success or failure). `_filter_publishing: bool` is true
    while a write is in flight.
  - Read: it snapshots the gen at issue. On reply it **discards** the result if the
    gen moved or a publish is in flight. This rejects reads issued before a keypress
    and reads that raced a write. `rc != 0` or an exception means no information:
    nothing changes. Otherwise `v = _validate_shared_filter(raw)`, where an unknown,
    empty or garbage value becomes `all` (the fail-safe that never hides agents). If
    `v != _shared_filter_seen`, set seen = v, and if `v != _status_filter`, adopt `v`.
  - **A failed publish sets `_shared_filter_seen = None`** and shows a warning toast
    ("Filter could not be shared — following the shared filter"). The gen bump at
    completion discards every read issued before the failure, so the first read
    issued AFTER it is authoritative. It adopts the server's value even when that
    value never changed (e.g. `all`), and the diverged instance converges in one
    read. If tmux is unreachable, reads fail too, so the local filter stays (there
    is nothing to converge to) until a read succeeds.
- **Adoption on a non-initiating instance is NAVIGATION** (it sets
  `_filter_nav_target`, so the next tick's `_consume_filter_navigation` selects the
  first result). This is the existing pinned behaviour for a swapped result set;
  the passive restore lands the selection off-screen. There is no toast on
  adoption, only the banner (`_set_filter_banner`), to avoid N toasts across N
  panes. *Preserving a selection that survives the new filter is a follow-up* (see
  "Follow-ups").
- **Writes are serialized and newest-wins:** one publisher worker loops
  `while _filter_publish_want != last_attempted`, writing the latest value. Rapid
  presses never reorder writes in tmux, and only the outcome of the LAST attempt
  sets `seen`.
- **Lifetime:** the option dies with the tmux server. It deliberately replaces the
  old "in-memory per instance so a forgotten filter cannot hide agents across
  restarts" rationale. The banner line is the visible backstop: any non-`all`
  filter is always named above the list.
- **User overrides of `toggle_parked_visibility` in the `minimonitor` scope:** they
  are dropped silently (accepted). The settings TUI enumerates `App.BINDINGS` via
  `keybinding_registry`, so no hard-coded list needs editing.
- **Park toast:** the minimonitor only ever parks the agent it **follows**, which
  lives in the docked panel, never in the list (`MiniMonitorApp.action_toggle_mark`).
  So "hidden — press P" was never true there. The toast becomes host-specific
  through a mixin hook.

## Implementation steps

### Pre-phase (risk mitigations)

1. [spike_tmux_server_user_option] On a private socket through the gateway
   (`TmuxClient(socket_args=["-L", "<scratch>"])`, a throwaway server started with
   `new-session -d` and torn down with `kill-server` on THAT socket only): confirm
   that `set-option -s @aitask_minimonitor_filter PLAN` returns rc 0, that
   `show-options -sqv @aitask_minimonitor_filter` prints `PLAN`, and that the same
   read on an **unset** option returns rc 0 with empty output. Also confirm that a
   second client on the same socket sees the value. If `-s` is refused for user
   options, fall back to `-g` (global session table) and record the deviation in the
   plan.

### Main steps

1. **`minimonitor_app.py`: the cycle and the list builder**
   - `_STATUS_FILTERS = ("all", "active", "PLAN", "IMPLEMENT", "POSTIMPL", "inactive")`;
     rewrite the comment block: `active` = neither parked nor frozen, keeps OTHER
     panes; `inactive` = parked OR frozen in one stop (each row still renders its own
     state, frozen wins); phases unchanged. Add
     `_OTHER_PANE_FILTERS = frozenset({"all", "active"})`.
   - Remove `Binding("P", "toggle_parked_visibility", …)` and its comment.
   - `_build_list_entries` AGENT branch: the `inactive` stop keeps only
     `s.parked or s.frozen`; otherwise an inactive row is kept only under `all`;
     otherwise (live) the phase is resolved as now and phase stops filter it.
     **No `_hide_inactive` read.** OTHER branch:
     `if status_filter in _OTHER_PANE_FILTERS`. Update the inline comments.
   - Class-level state comment: replace the "in-memory per instance, like
     `_hide_inactive`…" rationale with the shared-option semantics; add class
     defaults `_shared_filter_seen = None`, `_filter_share_gen = 0`,
     `_filter_publishing = False`, `_filter_publish_want = None`,
     `_filter_read_inflight = False` (`__new__`-built test reason).
   - Module constant `MINIMONITOR_FILTER_OPTION = "@aitask_minimonitor_filter"` and
     a pure `_validate_shared_filter(raw: str) -> str` (strip; in `_STATUS_FILTERS`
     → itself; else `"all"`).
2. **`minimonitor_app.py`: write path (worker)**
   - `_cycle_status_filter`: after setting `_status_filter` / `_filter_nav_target`
     (unchanged), bump `_filter_share_gen`, set `_filter_publish_want = new`, call
     `_kick_filter_publish()`.
   - `_kick_filter_publish()`: synchronous. If not publishing, set
     `_filter_publishing = True`, create the coroutine, and
     `run_worker(coro, group="mini-filter-share", exit_on_error=False)`. If
     scheduling raises: `coro.close()`, clear the flag, and call
     `_on_filter_publish_failed()`.
   - `_on_filter_publish_failed()`: the one reconciliation for "the shared value is
     not what we showed": `_shared_filter_seen = None`, bump `_filter_share_gen`,
     `notify("Filter could not be shared — following the shared filter",
     severity="warning")` (suppressed), and log.
   - `async _publish_filter_loop()`: in `try/finally`, loop while
     `want != last_attempted`. Each pass sets `v = want` and awaits
     `self._monitor.tmux_run_async(["set-option", "-s", OPTION, v], timeout=2)`.
     An exception or a `None` monitor counts as a failure. Track `ok` for the last
     attempt. After the loop: `ok` → `_shared_filter_seen = v`; else
     `_on_filter_publish_failed()`. The `finally` clears `_filter_publishing` and
     bumps `_filter_share_gen`.
3. **`minimonitor_app.py`: read path (worker, never awaited by the tick)**
   - `_kick_shared_filter_read()`: synchronous. It returns if a read or publish is in
     flight; otherwise it sets `_filter_read_inflight = True`, creates the
     coroutine, and `run_worker(coro, group="mini-filter-read",
     exit_on_error=False)`. If scheduling raises (test hosts with no running app,
     teardown): `coro.close()` and **clear `_filter_read_inflight`**.
   - `async _read_shared_filter()`: in `try/finally` (which clears
     `_filter_read_inflight`). Snapshot the gen, await
     `self._monitor.tmux_run_async(["show-options", "-sqv", OPTION], timeout=2)`,
     then apply the rules from the design section. On adoption, set
     `_status_filter = v` and `_filter_nav_target = v`, call `_set_filter_banner()`,
     then `_dispatch_filter_refresh()`. Never `call_later`, never `scan=True`.
   - `_dispatch_filter_refresh() -> bool`: `coro = self._refresh_data(scan=False)`;
     `run_worker(coro, group="mini-filter-refresh", exclusive=False,
     exit_on_error=False)`; on exception `coro.close()` and return False.
   - `_maybe_retick_for_filter`: replace `self.call_later(self._refresh_data)`
     with `self._dispatch_filter_refresh()`. The one-shot `_filter_retick_for`
     logic is unchanged.
   - `_refresh_data`: call `self._kick_shared_filter_read()` just inside the `try`,
     after `if self._monitor is None: return`. Nothing else in the tick changes.
4. **`monitor_shared.py`: host-specific park toast**
   - Add the mixin hook `_parked_row_hidden_hint(self) -> str | None`. The default
     returns the current "hidden. Press P to show parked/frozen agents, then Space to
     unpark." text when `self._hide_inactive`, else `None`. `_cycle_mark_for` uses
     it: the hint toast when it is non-None, the plain `Parked <window>` otherwise.
   - `MiniMonitorApp` overrides it to return `None`, with a docstring: it parks only
     the followed agent, which stays in the docked panel under every filter.
   - Update the `_hide_inactive` class comment: it now backs the full monitor's `P`
     only.
5. **`minimonitor_keys.py`**
   - Remove `HintSeg(("toggle_parked_visibility",), "parked/frozen")` and the `P`
     help entry. Update the history comment: P removed by t2418, rows freed.
   - Rewrite the `filter_prev` / `filter_next` help text: all → active (not parked or
     frozen) → PLAN / IMPLEMENT / POSTIMPL → inactive (parked or frozen) → all, both
     ways; the line above the list names the filter; it is shared by every
     minimonitor on this tmux server until the server exits; the phase is advisory.
6. **Tests**
   - `tests/test_minimonitor_filter_and_jump.py`: the cycle order
     (`active, PLAN, IMPLEMENT, POSTIMPL, inactive, all`; back-wrap to `inactive`).
     Selection: `active` lists live agents plus the OTHER section; `inactive` lists
     `%parked %frozen %both`; phase stops hide inactive rows; `_hide_inactive = True`
     changes nothing in the minimonitor (`all` still lists parked and frozen). Update
     `test_other_section_hidden_under_any_filter` to the stops outside
     `_OTHER_PANE_FILTERS`, and the docstring cycle.
   - **New `tests/test_minimonitor_shared_filter.py`** (stubbed option store: a fake
     monitor whose `tmux_run_async` implements `set-option -s` / `show-options -sqv`
     on a shared dict; each verb can be made to fail, raise, or block on an
     `asyncio.Event`):
     - cross-instance: a `shift+right` on A, then B's read → B's `_status_filter`
       is `"active"`, its banner is shown, and its next tick consumes the
       navigation (first card focused);
     - a new instance adopts the pre-set value on its first read; an unset option →
       stays `all`;
     - garbage / unknown / legacy `parked` value → `all` (also when B was on `PLAN`
       → adopts `all`);
     - **failed-write recovery with the shared value unchanged**: the store holds
       `all`, A presses → `active`, its write returns rc 1 → a warning toast, and the
       next read (issued after the failure) reconciles A to `all` (banner cleared).
       Control: a read issued BEFORE the failure and completing after it is
       discarded (gen moved);
     - write and read both failing → A keeps `active` (nothing to converge to);
     - newest-wins: three rapid presses → the store ends at the third value, with
       writes in press order;
     - `_refresh_data` never awaits the read: with `show-options` blocked, a
       refresh completes while the read is still pending;
     - **remote adoption requests no scan and never uses the input queue**: with
       `_wants_offpump_scan` patched True and `_dispatch_scan_refresh` /
       `_request_server_scan` / `call_later` recording, B adopts a peer's value →
       its list is rebuilt under the adopted filter (`_entries_filter == v`, first
       card focused), and all three recorders stay empty. The same holds with a tick
       in flight at adoption time (the retick path);
     - **scheduling failures**: with `run_worker` patched to raise once, the read
       launcher leaves `_filter_read_inflight` False and the next kick starts a read.
       A publish that cannot be scheduled → `seen is None`, a warning toast, and
       the next read reconciles A to the unchanged shared value. No "coroutine
       was never awaited" warning (run under `warnings.catch_warnings` with
       `RuntimeWarning` turned into an error).
   - `tests/test_minimonitor_filter_and_jump.py::test_a_missed_change_re_ticks_once`:
     patch `_dispatch_filter_refresh` (not `call_later`) and keep the
     exactly-once assertion.
   - `tests/test_monitor_parked_filter.py` / `tests/test_monitor_frozen_filter.py`:
     the `P` binding / hint / action tests become **MonitorApp-only**. Add pins that
     `MiniMonitorApp.BINDINGS` has no `P` and no `toggle_parked_visibility`. The
     minimonitor branch of `UnifiedFilterTests` drives `_status_filter`
     (`"inactive"` / `"active"`) through the real `_rebuild_pane_list`. Park toast:
     the minimonitor gets plain `Parked <w>` even with `_hide_inactive = True`; the
     monitor still gets the P hint.
   - `tests/test_shortcut_overrides_survive.py`: the `P` id-survival tests are scoped
     to `monitor`. Add a test pinning the accepted decision: a minimonitor-scope
     override for `toggle_parked_visibility` resolves to nothing (dropped) and raises
     nothing; `filter_prev` / `filter_next` are present in the minimonitor scope.
   - Run the rest of the named touchpoints and fix fallout:
     `test_minimonitor_incremental_list.py`, `test_minimonitor_row_budget.py`,
     `test_minimonitor_top_chrome_render.py`, `test_minimonitor_key_hints_modes.py`,
     `test_minimonitor_concern_action.py` (hint/binding parity),
     `test_minimonitor_own_mark.py`, `test_minimonitor_startup_input_latency.py`,
     `test_no_raw_tmux.sh`.
7. **Docs**
   - `website/content/docs/tuis/minimonitor/how-to.md`: "How to Filter the List by
     Phase or State" (new cycle, `active` / `inactive`, OTHER kept under `active`,
     the shared filter and its lifetime replace the "in-memory only / separate from
     P" paragraph); remove every minimonitor `P` filter mention (agent-list section,
     header-bar `Np` / `Nf` sentence, the "Mark" section, the key table row, the
     Shift+Left/Right table row).
   - `website/content/docs/tuis/minimonitor/_index.md`: comparison table row 35.
   - `aidocs/framework/tmux_gateway.md`: add a short "Server-scoped user options"
     note after the pane-option inventory with the one row
     (`@aitask_minimonitor_filter`: who sets it, who reads it, server lifetime, an
     unknown value reads `all`).
   - `aidocs/framework/monitor_status_protocol.md` "Client-side settings": a bullet
     saying the minimonitor's status filter is client view state shared through the
     tmux server option, never through the status server, so it works in in-process
     mode too.
   - `cd website && python3 check_links.py --build`.

### Post-phase (risk mitigations)

1. [stale_read_race_test] In `tests/test_minimonitor_shared_filter.py`, under
   `run_test` in FALLBACK-style inline mode (a test double, so
   `_wants_offpump_scan()` is false):
   - start a read whose fake `show-options` blocks on an `asyncio.Event` and will
     return the OLD value; while it is blocked, press `shift+right`, and assert that
     the keypress is handled at once (`_status_filter` is the new value and the
     banner shows it) without the read being released;
   - let the write complete, then release the read: assert the instance keeps the
     NEW filter;
   - negative control: patch the gen/publishing discard out, and the same sequence
     reverts to the old value (so the test is not vacuous).

## Follow-ups (create after Step 8 commit)

- **Preserve a surviving selection on remote adoption** (from review, disposition:
  follow-up). When a peer's filter change is adopted and the focused pane survives
  the new filter, keep and reveal it instead of jumping to the first result; use
  first-result navigation only when it disappears.
- **Regenerate the minimonitor screenshots**:
  `website/static/imgs/aitasks_minimonitor_main_view.svg` and
  `aitasks_tui_switcher_from_minimonitor.svg` show `P:parked/frozen`. Use the
  `aitask-docs-screenshots` review/apply flow.

## Verification

- `python3 tests/test_minimonitor_shared_filter.py`,
  `python3 tests/test_minimonitor_filter_and_jump.py`, and the other touched test
  files individually; `bash tests/test_no_raw_tmux.sh`.
- `bash tests/run_all_python_tests.sh` (read only the last line for the verdict).
- `cd website && python3 check_links.py --build`.
- Manual: two minimonitors in one `ait` tmux server. `shift+right` in one → the
  other's banner and list follow within one refresh; `ait monitor`'s `P` still works.

## Step 9 (Post-Implementation)

Standard archival through the task-workflow Step 9 (current branch, no merge).

## Risk

### Code-health risk: medium
- The async write and the read worker can interleave: a read issued before a keypress, or racing its write, would adopt the old value and revert the user's keypress in its own pane. The design discards such reads (gen + publishing check), but it is a subtle ordering contract · severity: medium · → mitigation: inline post-phase stale_read_race_test
- tmux latency on the input path: an awaited read in `_refresh_data` would hold keyboard input for up to two gateway timeouts in in-process mode. The design keeps both calls in workers that the tick never awaits; the post-phase test asserts that a keypress is handled while a read is blocked · severity: medium · → mitigation: inline post-phase stale_read_race_test
- Wide test fallout: about 7 test files pin `P` in both apps. The edits narrow them to the monitor rather than delete them · severity: low · → mitigation: none (accepted)

### Goal-achievement risk: low
- The plan assumes tmux accepts a user option in the server scope (`set-option -s @…`) and that `show-options -sqv` on an unset option returns rc 0 with empty output. Both are plausible but unverified here · severity: low · → mitigation: inline pre-phase spike_tmux_server_user_option
- A failed publish, or one that could not even be scheduled, could leave an instance showing a filter the server does not hold. Both routes go through `_on_filter_publish_failed()` (`seen` = unknown), so the next fresh read reconciles; covered by the failed-write and scheduling-failure tests · severity: low · → mitigation: none (covered by main-step tests)
- A peer's filter change could cost every receiver a server scan, or an inline refresh on its input queue. Adoption and the retick use an off-pump `scan=False` worker refresh; covered by the no-scan adoption test · severity: low · → mitigation: none (covered by main-step tests)

### Planned mitigations
- timing: pre-phase | name: spike_tmux_server_user_option | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: goal-achievement — unverified server-scope user-option semantics | desc: verify set-option -s / show-options -sqv (set and unset) for @aitask_minimonitor_filter on a private-socket tmux through the gateway; fall back to -g if refused
- timing: post-phase | name: stale_read_race_test | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: code-health — async write vs read-worker ordering, and input-path latency | desc: deterministic test that a keypress is handled while a read is blocked, and that a stale read landing after the keypress's write never reverts the filter, with a negative control showing the revert without the guard

## Post-Review Changes

### Change Request 1 (2026-12-02)
- **Requested by user:** (a) A filter key pressed before the first shared read answers steps from the local `all`, publishing `active` over a server holding `PLAN`. The generation guard then throws the `PLAN` reply away. Queue early steps behind the first read, with a bounded failure path. (b) `q` cancels a filter write still in flight, silently. Give quit a bounded chance to finish it and surface failure. Follow-ups: list-only adoption refresh; drop `_shared_filter_seen`; doc wording (notices are local; recovery depends on the next successful read).
- **Changes made:** `_filter_synced` / `_filter_pending_steps` queue keypresses until the first read answers. Any tmux answer resolves the wait; a timer at `FILTER_SYNC_DEADLINE` (5 s) resolves it otherwise. The queued steps apply relative to the server's value. `action_quit` override plus `_quit_when_filter_shared` (bound `FILTER_QUIT_GRACE`, 5 s). The doc wording finding was folded in, because the same paragraph was being rewritten.
- **Files affected:** `.aitask-scripts/monitor/minimonitor_app.py`, `tests/test_minimonitor_shared_filter.py`, `website/content/docs/tuis/minimonitor/how-to.md`
- **Concern resolutions:** doc wording (notices local to the keypress, recovery conditional on the next successful read): fixed in the how-to filter section.

### Change Request 2 (2026-12-02)
- **Requested by user:** (1) Quit ignored a step still queued behind the first read. (2) Quit took `seen == status` as success, but a failed write followed by a reconciling read matches too. (3) One timed-out quit left a permanent "quit again" authorization. (4) The warning hard-coded `q`, though Quit can be rebound.
- **Changes made:** Each local change gets a number (`_filter_change_seq`). The publisher records the newest number tmux accepted (`_filter_shared_seq`) and loops by number, not by value. The quit wait includes a queued step. The warning names the active Quit binding (or "quit again"), with `markup=False`.
- **Files affected:** `.aitask-scripts/monitor/minimonitor_app.py`, `tests/test_minimonitor_shared_filter.py`

### Change Request 3 (2026-12-02)
- **Requested by user:** Every nonzero queued step predicted the same change number (Right, Quit, Right, Quit exited with two steps queued). A quit waiting on change 1 exited when change 1 landed, although change 2, requested after it, failed.
- **Changes made:** Replaced the change-number prediction with binding the quit to the keypress sequence. `_filter_request_seq` numbers every filter keypress, queued or not. A keypress cancels a waiting quit ("Quit cancelled — the filter changed") and voids its confirmation. Quit exits only when nothing is outstanding and `_filter_shared_seq == _filter_change_seq`, i.e. the newest change was shared. Docs say a filter key cancels the quit.
- **Files affected:** `.aitask-scripts/monitor/minimonitor_app.py`, `tests/test_minimonitor_shared_filter.py`, `website/content/docs/tuis/minimonitor/how-to.md`

### Change Request 4 (2026-12-02)
- **Requested by user:** The how-to said an early filter key always moves on from the shared value. When the first read fails or hits its deadline, it steps from the local value.
- **Changes made:** Qualified the sentence ("waits for that read, a few seconds at most …; if the read fails or takes longer, it moves on from `all`") and re-reviewed the page.
- **Files affected:** `website/content/docs/tuis/minimonitor/how-to.md`
- **Concern resolutions:** early-key claim: fixed in the how-to filter section (verified against `_read_shared_filter` / `_on_filter_sync_deadline`).

## Final Implementation Notes
- **Actual work done:** As planned: a six-stop cycle (`all → active → PLAN → IMPLEMENT → POSTIMPL → inactive`), `P` removed from the minimonitor only, the host-specific park toast hook, and the filter shared through the tmux server option `@aitask_minimonitor_filter`, with publish and read workers off the input path. On top of the plan (three review rounds): first-read queueing and a quit that waits for an unshared change, bound to the keypress sequence. Hint band at width 15: 29 → 27 rows.
- **Deviations from plan:** The first-read queue and quit handling were not in the plan; they came from post-review findings. `test_monitor_agent_marks_action.py` and `test_minimonitor_incremental_list.py` also needed edits (both pinned the minimonitor `P` path), as did `website/content/docs/tuis/monitor/reference.md` and `website/content/docs/workflows/freeze-and-restore-agents.md` (both described `P` as hiding rows in both monitors). Added `tests/test_minimonitor_shared_filter_live.py`: the spike's tmux semantics, pinned on a private socket.
- **Issues encountered:** The full Python suite was cut off at 89% by a 30-minute timeout on a heavily loaded box (load ~20, with concurrent sessions running). Its three failures (`test_scratchpad_app` test_03, two `test_sitrep_tui_requests` switcher tests) pass when re-run alone. The serial carve-out never ran in that run; the two minimonitor live carve-out modules were run on their own and pass. The code was first committed (56ae4d585) before the Step 8 documentation review round and the plan consolidation, which was a procedure miss. The review round was then run afterwards on the committed pages, and its fixes were committed separately.
- **Key decisions:** Server scope (`-s`), never folded into the own-window identity listing. Reads are discarded by generation and publishing state. A failed publish resets `seen`, so the next fresh read reconciles. Adoption is navigation (banner only) through an off-pump `scan=False` refresh. A quit is bound to the keypress sequence rather than a predicted change number. Every test of the new code has a control or mutant: 7 mutants restoring each review-round flaw are all caught.
- **Documentation review:** All six pages were reviewed after the first commit (source=step8). `minimonitor/_index.md`, `minimonitor/how-to.md`, `monitor/reference.md`, `workflows/freeze-and-restore-agents.md`: level ok, reader not-run(not-beginner), claims ok. how-to prose findings were fixed (bold-for-emphasis, an em-dash connector, "steps from" wording), plus a pointer in How to Quit. One unresolved finding is left as is: pre-existing em dashes and bold elsewhere on the page are outside this task. `freeze-and-restore-agents.md`: the `active` filter is now linked to its definition. `aidocs/framework/monitor_status_protocol.md` and `aidocs/framework/tmux_gateway.md`: level findings:1 (no `depth`; left as is, since aidocs pages carry no frontmatter), prose ok. Claims ok after correcting "requests no scan" to say that in-process mode still captures (t2421). No page was deleted or renamed.
- **Upstream defects identified:**
  - `.aitask-scripts/monitor/monitor_shared.py:6215 — `_DETAIL_MIN_WIDTH` is undefined (introduced in t1651, b77a49f08); the concern-detail panel refresh raises NameError whenever the panel and the app both report width 0` (found by pyflakes while linting t2418's files; not caused by this task)
