---
Task: t2462_3_frozen_fleet_dialog.md
Parent Task: aitasks/t2462_frozen_viewers_open_close_dialog.md
Sibling Tasks: aitasks/t2462/t2462_1_*.md, aitasks/t2462/t2462_2_*.md, aitasks/t2462/t2462_4_*.md, aitasks/t2462/t2462_5_*.md
Archived Sibling Plans: aiplans/archived/p2462/p2462_*_*.md
Base branch: main
Output branch: main
plan_verified:
  - claudecode/opus5_5 @ 2026-12-15 13:17
---

# t2462_3 — the `F` frozen fleet dialog (verified 2026-12-15)

## Context

t2462 lets the user open and close frozen agents' viewer windows per repository
without deleting the records. t2462_1 shipped the engine verbs
(`census --root|--all-roots`, `close <id> --expect-pane %N`, `reopen <id>` that
restarts an exited viewer in place), and t2462_2 made `q` in a stand-in close it.
This child adds the user-facing surface: `F` in monitor and minimonitor opens a
dialog that lists every frozen record grouped by repository with its viewer
state, and opens or closes the viewers of the marked roots / records.

Design decisions 5-7 of the parent plan (`aiplans/p2462_frozen_viewers_open_close_dialog.md`)
are binding.

## Verification of the original plan against the current tree

Checked against t2462_1 / t2462_2 as shipped:

- **Census wire (`lib/agent_reopen.py:census`)** matches decision 5:
  `CENSUS_ROOT:<state>|<name>|<open>|<exited>|<closed>|<stranded>|<survivor>|<errors>|<root>`,
  `CENSUS:<id>|<kind>|<pane>|<window>|<task_id>|<frozen_at>|<root>` (kinds
  `open|exited|gone|stranded|survivor`; pane `-` unless open/exited),
  `CENSUS_ERROR:<id>|<reason>|<root>` / `CENSUS_ERROR:<id>|root_unprintable`,
  `CENSUS_COUNT:<n>`. Store failure prints `CENSUS_ERROR:*|store unreadable`, rc 1.
  It lists **only `frozen` records**, and when tmux cannot be listed every record
  becomes `CENSUS_ERROR:<id>|tmux_unreachable|<root>` with rc 0 and
  `CENSUS_COUNT:0`. A live run on this host confirmed the shape (`task_id` is
  bare, e.g. `2258_16`, and may be empty).
- **Verbs:** `reopen <id> [--session NAME]` → `REOPENED:` / `REOPEN_SKIPPED:` /
  `REOPEN_FAILED:`; `close <id> --expect-pane %N` (pane must match `^%[0-9]+$`).
- **Close semantics (`agent_frozen_ops.close_minimonitor`):** a managed
  minimonitor is removed only when no other real occupant remains in the window;
  a hand-started monitor (no managed marker) is never a candidate; the window
  goes only with its last pane.
- **Reusable pieces:** `GuardedModalScreen` (`lib/guarded_dismiss.py`),
  `mark_markup` (`lib/mark_glyphs.py`), the `_RejectedRow` pattern,
  `_apply_measured_width_tier` / `_clip_cells` (`monitor/monitor_shared.py`),
  `FreezeConfirmDialog(confirm_label=…)`, `_run_frozen_cmd`,
  `_frozen_detached_args`, `_FROZEN_DROP_GRACE = 10.0`, `TaskInfoCache`
  (`monitor/monitor_core.py`), `agent_sessions.read_record_strict` (t2462_2:
  `("ok", rec|None)` / `("unreadable", None)`, never `load_safe`).
- **Deviations from the original text (needed by the tree):**
  - `_short_frozen_stamp` lives in `minimonitor_app.py`, which the dialog cannot
    import. Move it to `monitor_shared.short_frozen_stamp`; `minimonitor_app`
    keeps `_short_frozen_stamp` as an import alias (one call site). Clip with
    `monitor_shared._clip_cells` (same contract as minimonitor's `_clip`).
  - The dialog module imports `monitor_shared` at import time (the
    `minimonitor_keys.py` precedent); the mixin imports the dialog lazily inside
    its methods, so there is no cycle.
  - Titles: one `TaskInfoCache(Path(root))` per root, `get_task_info(task_id)`,
    off the UI thread.
  - The outcome poll re-runs `census --all-roots`, and resolves ids the census
    no longer lists through `read_record_strict` (below).
  - `run-shell` expands tmux formats in its command before the shell runs it
    (reproduced in review: a `--session trial-#I` argument arrived as
    `trial-0`). The shared builder escapes `#` → `##` in the payload.
  - `lib/shortcut_scopes.py` needs no change (the dialog owns no
    `_shortcuts_scope`, like `RejectedStoreModal`; both app modules are listed).

## Implementation

### Pre-phase (risk mitigations)

1. [measure_hint_band_rows] Before touching `minimonitor_keys.py`, measure the
   minimonitor `#mini-key-hints` rendered height (the method in the band's
   comment block: render the app at (W, 30), remove the `short` class, read the
   region height / `_key_hints_desired_rows()`) at widths 15, 18, 22 and 40 on
   the unmodified tree, and record the numbers. After step 4, measure again: width
   15 must stay ≤ 29 and width 40 must stay at 10. If width 15 goes over, shorten
   the label (`F:frozen` → `F:fleet`) or move the segment to the shortest line, and
   measure again; never raise the budget. Record both rows in the band's history
   table and in Final Implementation Notes.

### 0. `lib/agent_sessions.py` — one strict load for many ids

Add `read_records_strict(record_ids, path=None) -> tuple[str, dict[str,
SessionRecord | None]]`: ONE `load(path)`; `("ok", {id: sf.by_id(id)})`, or
`("unreadable", {})` on `MalformedSessionsError` / `OSError` (the same handling
as `read_record_strict`). `read_record_strict(id, path)` delegates to it
(`status, recs = read_records_strict([id], path)`; `return status,
recs.get(id)`), so its contract and its tests (`tests/test_frozen_close_verdict.py`)
are unchanged.

### 1. Pure layer — new `.aitask-scripts/monitor/frozen_fleet_dialog.py`

```python
class CensusRecord(NamedTuple):   # id, kind, pane, window, task_id, frozen_at, root, root_state
class CensusRoot(NamedTuple):     # state, name, counts, root, records, errors: tuple[(id, reason)]
class Census(NamedTuple):         # roots, unprintable: tuple[str, ...], ok: bool, problem: str
class FleetChoice(NamedTuple):    # action: "open" | "close" | "reread", records
class Target(NamedTuple):         # record, argv
```

- `parse_census(text) -> Census`: fixed split counts so `|` inside the root
  survives (`CENSUS_ROOT` → `split("|", 8)`, `CENSUS` → `split("|", 6)`,
  `CENSUS_ERROR` → `split("|", 2)`). A `CENSUS:` line must follow a
  `CENSUS_ROOT:` with the same root. `ok=False` with a `problem` for: a
  `CENSUS_ERROR:*|…` line, a malformed line, an unknown kind, a record whose root
  differs from its group, a missing or wrong `CENSUS_COUNT`. Per-id
  `CENSUS_ERROR` lines stay `ok=True` and attach to their root (or to
  `unprintable`).
- `census_readings(census) -> dict[id, str]`: per id, its census kind, or
  `"error:<reason>"` for a per-id `CENSUS_ERROR` (including
  `root_unprintable`). An id in neither is **absent** (not in the dict).
- `canonical(root) = os.path.realpath(root)`.
- `root_actionable(state, root, current_root) := state == "ok" or canonical(root) == canonical(current_root)` — the `_ide_frozen_actionable` rule; the only predicate used to render, toggle and dispatch.
- `record_selectable(rec, current_root) := root_actionable(...) and rec.kind != "survivor"`.
- `plan_dispatch(records, action, *, current_root, session) -> (targets, skipped)`
  re-checks `record_selectable`, then:
  - open: `["reopen", id]` (+ `["--session", session]` only when
    `canonical(rec.root) == canonical(current_root)` and `session`) for `gone`,
    `stranded`, `exited`; `open` → skipped `"already open"`.
  - close: `["close", id, "--expect-pane", pane]` for `open` / `exited` with a pane
    matching `^%[0-9]+$` (else `"viewer pane unknown"`); `gone` →
    `"already closed"`; `stranded` → `"stranded — open adopts it"`.
  - not selectable → `"survivor"` or `"root not actionable"`.
- `expected_kind(action)`: open → `"open"`, close → `"gone"`.
- `fleet_grace(n) = min(60.0, _FROZEN_DROP_GRACE + 2.0 * n)`.
- `settle(action, target_ids, readings, strict) -> dict[id, Verdict]`, where
  `strict` is the `read_records_strict` answer for the absent ids (or a
  `("deadline"|"timeout", {})` marker), and where
  `Verdict` is one of `moved`, `pending` (old kind still read), `transient`
  (per-id census error, or the census itself unreadable), `absent_frozen`
  (absent from the census but the strict read still shows it `frozen`: the
  census raced a write, keep polling), `deleted` (strict read `("ok", None)`),
  `not_frozen:<state>` (strict read shows another state, e.g. a concurrent
  restore), `unknown` (strict read `unreadable`). Terminal verdicts: `moved`,
  `deleted`, `not_frozen:*`. Everything else keeps the poll going until the
  deadline. Absence alone is **never** read as deletion.
- `summarize_outcome(action, targets, skipped, verdicts, *, deadline_hit) -> (text, warn)`:
  headline `Opened k/n viewer(s)` / `Closed k/n viewer(s)` (k = `moved`), then
  one line per root name: moved count; `not yet moved` (pending /
  absent_frozen); `outcome unknown (<reason>)` (transient / unknown, and a
  deadline that cut a read short); `no longer frozen (<state>)`; `record no
  longer exists`; skipped with reasons. `warn` unless every target moved and
  nothing was skipped. Plain text (`markup=False`).
- `resolve_titles(records) -> {id: title}`: one `TaskInfoCache(Path(root))` per
  root; empty task_id or any exception → `""`.
- `close_confirmation(n, own_window) -> (title, Content)`, `own_window` ∈
  `{"no", "yes", "unknown"}`. Short copy, because it must fit the existing
  `FreezeConfirmDialog` at **40×20** (measured in review: the longer draft made
  the own-window variant 23 rows tall and pushed the title off-screen):
  - title `Close <n> viewer(s)?`;
  - body: "Records are kept; Open in F brings them back. A viewer's minimonitor
    closes too unless another agent shares its window. Hand-started monitors
    stay.";
  - `yes` adds "A selected viewer is in this window — this TUI may close."
    `unknown` adds "Could not check this window." Never a definite "closes too".
  - This copy is final only when the 40×20 mount test below passes for all three
    variants; if it does not, shorten further (never shrink the buttons or drop
    the warning).

### 2. `FrozenFleetModal(GuardedModalScreen)` (same module, own `DEFAULT_CSS`)

- Constructor: `(census, titles, *, current_root)`. Selection is a set of record
  ids held by the modal.
- Layout: `#fleet-dialog` (`width: 90%; max-width: 80; min-width: 24;
  height: 90%`, thick `$accent` border, `padding: 0 1`), header
  `Frozen agents (<n>)`, `VerticalScroll#fleet-list`, docked `#fleet-help`
  (height auto, so it wraps in xnarrow).
- Rows: `_FleetRow(Static)` base (focusable only when selectable; `_RejectedRow`
  focus CSS; up/down move to the next *focusable* row and `scroll_visible`;
  space toggles), subclasses `_FleetRootRow` and `_FleetRecordRow`. `render()`
  returns `rich.text.Text` (user text never parsed as markup), two lines, each
  clipped with `_clip_cells` to the row's measured content width (no clip while
  width is 0); `on_resize` refreshes.
  - Root, selectable: `<mark> <name>` / `   <o> open · <e> exited · <m> closed`
    (+ `· <s> stranded`, `· <k> unreadable` when non-zero). Mark is checked when
    every selectable record of the root is selected.
  - Root, not actionable: dim `  <name>` / dim `   <state> — not selectable`.
  - Record: `  <mark> t<task_id> <title>` (window name when no task_id) /
    `    <open|exited|closed|stranded|survivor> · <window> · <MM-DD HH:MMZ>`.
    Non-selectable records are dim and unmarked.
  - Per-id errors and `unprintable` ids → dim, non-selectable rows
    (`<id> · <reason>`).
- Keys (screen `BINDINGS`, row `on_key` for space): space toggles the focused
  row (a root row selects / clears all its selectable records); `a` all ↔ none;
  `o` / `c` dismiss `FleetChoice("open"|"close", selected records)` (an empty
  selection notifies "Nothing marked — Space marks a row" and stays); `r`
  dismisses `FleetChoice("reread", ())`; `escape` / `q` dismiss `None`.
- Help: full `Space mark · a all · o open · c close · r reload · q back`;
  compact (xnarrow) `Space mark  a all` / `o open  c close` / `r reload  q back`,
  via `_apply_measured_width_tier(self, 44, "fleet-help", …)` from `on_mount`
  and `on_resize`. The first selectable row gets focus on mount.

### 3. Mixin — `AgentMarksMixin` in `monitor/monitor_shared.py`

- Move `_short_frozen_stamp` here as `short_frozen_stamp`.
- Constants: `_FLEET_CENSUS_TIMEOUT = 20.0`, `_FLEET_POLL_INTERVAL = 2.0`.
  Timing seams on the class: `_fleet_clock = staticmethod(time.monotonic)`,
  `_fleet_sleep = staticmethod(asyncio.sleep)`,
  `_fleet_wait = staticmethod(asyncio.wait_for)` (bounds the strict read), and
  `_fleet_strict_read = staticmethod(agent_sessions.read_records_strict)`.
- **One lifecycle token, reserved synchronously, released only by its owner.**
  Class floors `_fleet_offering: bool = False` and `_fleet_token: object | None
  = None`.
  - `_fleet_reserve() -> object | None`: returns a new token and stores it when
    `_fleet_token is None`, else `None`. No `await` between the check and the
    set (one event loop, so it is atomic).
  - `_fleet_release(token)`: clears `_fleet_token` only when it `is` the token.
- **Offer (serialized):** `action_frozen_fleet()` refuses with "The frozen
  viewers dialog is already open" while `_fleet_offering`; otherwise sets it and
  calls `_dispatch_frozen_fleet_offer()` (sync seam → `run_worker(
  self._offer_frozen_fleet(), group="frozen-ops", exit_on_error=False)`).
  `_offer_frozen_fleet()` reads the census (`_read_fleet_census()` →
  `_run_frozen_cmd(["census", "--all-roots"], timeout=_FLEET_CENSUS_TIMEOUT)` +
  `parse_census`); not ok or rc≠0 → error toast naming the problem; nothing at
  all → "No frozen agents"; otherwise titles via `asyncio.to_thread`, then
  `push_screen(FrozenFleetModal(...), self._on_frozen_fleet_choice)`. A
  `try/finally` clears `_fleet_offering` on every exit that does not push the
  modal; the choice callback clears it once the modal is dismissed (`reread`
  re-offers and keeps it).
- `_on_frozen_fleet_choice(choice)`: `None` → nothing; `reread` → re-offer;
  otherwise **reserve here, synchronously, before any await**: no token →
  warning "A frozen-viewer batch is still running — wait for its report",
  nothing else. With a token, run worker `_handle_fleet_choice(choice, token)`.
- `async _handle_fleet_choice(choice, token)` owns the token until it hands it
  to the poll; every other exit releases it (`try/except BaseException` →
  release and re-raise, so a cancelled worker cannot wedge it):
  - `plan_dispatch(..., current_root=str(self._project_root),
    session=self._session)`; no targets → toast with the skip reasons, release;
  - open → `_start_fleet_batch(action, targets, skipped, token)`;
  - close → `own = await self._own_window_pane_ids()` (`tmux_run_async(
    ["list-panes", "-t", self._own_pane_id, "-F", "#{pane_id}"])`; `None` when
    unreadable; empty set when `_own_pane_id` is unset), `own_window` = `yes` /
    `unknown` / `no`, then `push_screen(FreezeConfirmDialog(*close_confirmation(
    …), confirm_label="Close"), cb)`. `cb(False)` releases; `cb(True)` calls
    `_start_fleet_batch(..., token)`. The token stays reserved while the dialog
    is open, so no other batch can start underneath it.
- `_start_fleet_batch(action, targets, skipped, token)`: if
  `self._fleet_token is not token` (defensive) → refuse. Dispatch failure →
  error toast + release. Success → toast "Opening|Closing <n> viewer(s)…", run
  worker `_poll_census_outcome(action, targets, skipped, token)`.
- **Detached builder (shared by drop and the batch):**
  `_frozen_detached_args(argv)` becomes a wrapper over
  `_frozen_detached_batch_args(argvs)`:
  `["run-shell", "-b", "-t", tmux_session_scope_target(self._session),
  " ; ".join(shlex.join([str(_FROZEN_SH), *a]) for a in argvs).replace("#", "##")]`.
  The `-t` target stays a separate argv element and is not escaped (targets are
  not format-expanded). For a single command with no `#` the result is
  byte-identical to today's (the drop test pins it). `_run_frozen_detached_batch
  (argvs) -> bool` mirrors `_run_frozen_detached`.
- `async _poll_census_outcome(action, targets, skipped, token)`, in `try/finally`
  that releases the token and `call_later(self._refresh_data)`:
  - `deadline = clock() + fleet_grace(len(targets))`.
  - Loop: `remaining = deadline - clock()`; `≤ 0` → stop. Sleep
    `min(_FLEET_POLL_INTERVAL, remaining)`. Recompute `remaining`; `≤ 0` → stop.
    Census with `timeout=min(_FLEET_CENSUS_TIMEOUT, remaining)`; a timed-out or
    unparsable read makes every unsettled target `transient` for this round.
  - For the ids absent from the census readings: recompute `remaining`; `≤ 0` →
    those ids read `unknown` (deadline) and the loop stops. Otherwise
    `await self._fleet_wait(asyncio.to_thread(self._fleet_strict_read, ids),
    timeout=remaining)` — **one** strict store load for all absent ids. A
    timeout or an `("unreadable", …)` answer makes those ids `unknown`. (A
    timed-out thread finishes in the background; its result is discarded.)
  - `settle(...)`; stop when every target is terminal.
  - Report `summarize_outcome(..., deadline_hit=…)` (warning severity when
    `warn`). Both the sleep and each read's timeout are clamped to the
    remaining budget, so the poll ends at the grace (plus the runner's kill
    latency) and the token is never held past it.

### 4. Bindings and key surfaces

- `monitor_app.py`: `Binding("F", "frozen_fleet", "Frozen")` after `Z`.
- `minimonitor_app.py`: `Binding("F", "frozen_fleet", "Frozen viewers",
  show=False)` after `Z`.
- `minimonitor_keys.py`: `HintSeg(("frozen_fleet",), "frozen")` on the freeze
  line (`f:freeze  Z:all  h:harvest  F:frozen` = 36 cells ≤ 38), a `KEY_HELP`
  entry after `freeze_all` ("Frozen viewers": lists frozen agents by project
  with whether each viewer is open, exited or closed, and opens or closes the
  marked ones; records are kept, and Open brings a closed viewer back), and the
  band-height history row measured in the pre-phase.

### 5. Tests

- New `tests/test_frozen_fleet_dialog.py`:
  - `parse_census`: the real wire sample; a root containing `|` and spaces; a
    malformed line, unknown kind, root mismatch, missing / wrong count and
    `CENSUS_ERROR:*|store unreadable` → `ok=False`; a census of **only**
    `tmux_unreachable` errors with `CENSUS_COUNT:0` is `ok=True` and
    `census_readings` maps each id to `error:tmux_unreachable`.
  - `plan_dispatch`: an unregistered current root is selectable and dispatched
    with `--session`; a foreign `ok` root opens without `--session`; a non-ok
    foreign root and a survivor are neither; a stranded record under close gets
    `stranded — open adopts it`; an **exited** record shows `exited`, opens as
    `reopen <id>`, closes with its pane as `--expect-pane`; `already open` /
    `already closed`; a malformed pane is skipped.
  - `settle`: moved; pending; per-id error → transient (not terminal); absent +
    strict `frozen` → `absent_frozen` (not terminal); absent + strict `None` →
    `deleted`; absent + strict `restoring` / `live` → `not_frozen:<state>`;
    absent + `unreadable` → `unknown`.
  - `settle` with `("deadline", {})` / `("timeout", {})` → absent ids `unknown`.
  - `fleet_grace`, `expected_kind`, `summarize_outcome` (all moved; not yet
    moved; unknown; no longer frozen; deleted; skipped).
  - `close_confirmation` text: `no` makes no own-window claim; `yes` says "may
    close", never "closes too"; `unknown` says it could not check; the body
    qualifies minimonitor cleanup and keeps hand-started monitors.
  - **Close confirmation fit:** mount the real `FreezeConfirmDialog(
    *close_confirmation(n, v), confirm_label="Close")` with `App.run_test` at
    **40×20** (the existing narrow confirmation size) for `v` in `no` / `yes` /
    `unknown`, with a 2-digit `n`. Assert that the dialog region, the header
    (full title including the count), the details (including the warning line)
    and both buttons lie fully inside the screen (`y ≥ 0`, bottom ≤ 20).
- `tests/test_agent_sessions*.py` / `test_frozen_close_verdict.py`:
  `read_records_strict` does one `load` for several ids (patch `load` with a
  counter: 3 ids → 1 call), maps a missing id to `None`, and answers
  `("unreadable", {})` for a malformed store and an `OSError`;
  `read_record_strict` is unchanged (its existing tests pass).
  - Modal via `App.run_test` at (40, 30) and (80, 30): the dialog region lies
    inside the screen (no clipped border); every row is exactly two lines; the
    focusable rows equal `record_selectable` (and actionable roots); space /
    `a` / root-row toggle; `o` / `c` dismiss with the selected records; an empty
    selection stays open; `r` → reread; `q` / escape → `None`; xnarrow at 40,
    not at 80.
- `tests/test_monitor_frozen_filter.py` (`BOTH_APPS`):
  - `F` binds `frozen_fleet` in both apps;
  - the existing drop argv test still passes unchanged (single-form
    compatibility); a new row: a script path containing `#` reaches the payload
    as `##`, and the `-t` target is unchanged;
  - an open choice → one `run-shell -b -t =demo: …` whose payload, after
    `##`→`#`, `shlex`-splits into `reopen <id> --session demo ; reopen <id2>`;
  - close pushes `FreezeConfirmDialog` with confirm label `Close`; confirming
    dispatches `close <id> --expect-pane %5`; cancelling releases the token.
    Confirmation text for (a) a target pane in this TUI's window (`may close`)
    and (b) an own window holding only a hand-started monitor beside an
    unrelated pane (no own-window line, no definite claim);
  - **overlapping choices:** choice A reaches its confirmation and is held
    open; choice B is refused with nothing dispatched; confirming A dispatches;
    A's poll finishing releases; a stale `_fleet_release(old_token)` does not
    clear a newer reservation; a cancelled `_handle_fleet_choice` releases;
  - a second `F` while an offer is in flight is refused; census failure →
    error toast, no modal, `_fleet_offering` cleared;
  - `_poll_census_outcome` with a controlled clock and a no-op sleep and
    scripted census replies: (1) a successful census with **only**
    `tmux_unreachable` errors, then a recovered census with the moved kinds →
    success toast, not "no longer exists"; (2) a target absent from the census
    with the strict read showing `restoring` → "no longer frozen (restoring)",
    never "record no longer exists"; (3) a stalled final census: the fake
    asserts its `timeout` ≤ the remaining budget, advances the fake clock by
    exactly that `timeout` (so it lands **on** the deadline, never past it) and
    returns the runner's timeout error → "outcome unknown", total clock time
    == `fleet_grace(n)`; (4) a stalled strict fallback: the census omits two
    target ids, the fake `_fleet_wait` asserts its `timeout` equals the
    recomputed remaining budget, advances the clock by it and raises
    `TimeoutError` → both ids "outcome unknown", clock time ≤ grace; (5) a
    multi-id fallback: three absent ids are resolved by **one**
    `_fleet_strict_read` call per round (call counter), and a missing id reads
    "record no longer exists" only from that strict `("ok", …)` answer. The
    token is released in every case.
- `tests/test_shortcut_overrides_survive.py`: `frozen_fleet` registered in both
  scopes and its override resolves.
- Parity files that pass by construction once step 4 lands, re-run:
  `test_minimonitor_key_hints_modes.py`, `test_minimonitor_top_chrome_render.py`,
  `test_minimonitor_concern_action.py` (`test_key_hints_surface_every_binding`),
  `bash tests/test_shortcuts_registry_coverage.sh`.

### Post-phase (risk mitigations)

1. [live_batch_dispatch_probe] Add `tests/test_frozen_fleet_batch_live.sh`
   (`tests/lib/tmux_isolation.sh` → `require_isolated_tmux`, private socket,
   `trap` cleanup). A stub host with the real `_frozen_detached_batch_args`,
   `_FROZEN_SH` patched to a stub script in a directory whose path contains a
   space and a `#`; the stub appends its `"$@"` (one argument per line, then a
   separator) to a log file. Rows, each against a real isolated session:
   1. the session is named `trial-#I`; two argvs, both with
      `--session trial-#I`, one with an argument containing a space, and a pane
      argument `%5`. Assert both commands ran in order with exactly those
      arguments (`trial-#I` and `%5` verbatim) and the job started in that
      session (the `-t` target resolved).
   2. the single-command form (`drop <id>`) runs with exact arguments.
   3. **control:** the same payload without the `#` escape delivers
      `trial-<n>` instead of `trial-#I`, so the assertion is falsifiable.
   Bounded wait for the log, no sleeps beyond a poll loop. Run it with
   `bash tests/test_no_raw_tmux.sh` (the test drives tmux through its own
   isolated socket, like the other `*_live.sh` tests).

## Upstream defect to hand off

`frozenagent/frozenagent_app.py:_run_frozen` builds its own
`run-shell -b <shlex.join(...)>` and has the same `#` format-expansion exposure
(a script path or a `--session` value containing `#`). Not fixed here (another
module, different owner); offered as a follow-up at Step 8 through the upstream
follow-up procedure, with the `##` escape and the live probe as the pattern.

## Verification

- `python3 -m pytest tests/test_frozen_fleet_dialog.py tests/test_frozen_close_verdict.py tests/test_monitor_frozen_filter.py tests/test_shortcut_overrides_survive.py tests/test_minimonitor_key_hints_modes.py tests/test_minimonitor_top_chrome_render.py tests/test_minimonitor_concern_action.py tests/test_minimonitor_own_task_info.py`
- `bash tests/test_frozen_fleet_batch_live.sh`, `bash tests/test_shortcuts_registry_coverage.sh`, `bash tests/test_no_raw_tmux.sh`
- `bash tests/run_all_python_tests.sh --test-dir tests` (verdict from the last line)
- Manual (owned by t2462_5): F at 40 columns, close one repo's viewers, reopen.

## Risk

### Code-health risk: low
- A new modal plus mixin actions in the shared `AgentMarksMixin`; the detached builder is refactored to serve the batch and now escapes `#`, and `_short_frozen_stamp` moves to `monitor_shared` · severity: low · → mitigation: none (the existing drop-argv test pins the single form; a new row pins the escape; parity tests enumerate every binding list)
- The minimonitor key-hint band has 2 rows of headroom at width 15 (27 of 29); `F:frozen` may cost one · severity: low (residual — measured before and after by inline pre-phase measure_hint_band_rows) · → mitigation: inline pre-phase measure_hint_band_rows
- The batch lifecycle (offer flag, owner token, deadline-bounded poll) adds state to the shared mixin · severity: low · → mitigation: none (overlap, cancellation and stale-release tests)
- `agent_sessions.read_record_strict` (used by the viewer's `q` close poll) now delegates to the new `read_records_strict` · severity: low · → mitigation: none (its existing tests in `test_frozen_close_verdict.py` pin the contract unchanged)

### Goal-achievement risk: medium
- The dialog and its close confirmation have to fit a 40-column minimonitor (about 36 usable columns; the confirmation at 40×20) · severity: medium · → mitigation: none (modal tests at 40 and 80 columns, the 40×20 confirmation mount test for all three variants, and the manual sibling t2462_5)
- tmux format expansion in the `run-shell` payload (`#` in a session name or path) would corrupt dispatched arguments · severity: low (residual — escaped in the shared builder and exercised against a real isolated tmux by inline post-phase live_batch_dispatch_probe) · → mitigation: inline post-phase live_batch_dispatch_probe
- The outcome report could misstate a result when the census cannot classify a record or the record leaves `frozen` · severity: low (residual — per-id errors are transient, absence is resolved by a strict store read, and the deadline reports "unknown") · → mitigation: none (settle / poll tests)
- Opening relies on `maybe_spawn_minimonitor`'s normal policy, so `auto_spawn: false` opens a viewer with no minimonitor (intended, documented by t2462_4) · severity: low · → mitigation: none
- A slow multi-root batch can exceed the grace · severity: low · → mitigation: none (the grace scales with the target count, capped at 60 s; the report says "not yet moved" / "outcome unknown")

### Planned mitigations
- timing: pre-phase | name: measure_hint_band_rows | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: code-health — key-hint band row budget at width 15 | desc: Measure the minimonitor key-hint band height at widths 15/18/22/40 before and after adding F, keeping width 15 ≤ 29 rows and width 40 at 10
- timing: post-phase | name: live_batch_dispatch_probe | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: goal-achievement — batched run-shell -b quoting and tmux format expansion under real tmux | desc: Isolated-tmux test running the real batch argv (session trial-#I, spaced and #-bearing paths, %N pane) against a stub script, asserting exact per-command argv, plus the single form and a falsifying unescaped control

## Step 9 (Post-Implementation)

Normal Step 9: review, commit, archival, merge to main (current branch, no
worktree). The parent archives when its last child archives.

## Post-Review Changes

### Change Request 1 (2026-12-16 12:10)
- **Requested by user:** four review concerns. (1) The fleet strict fallback read a missing or blank store as an empty one, so an absent id became "deleted". (2) The outcome report grouped by display name, merging two projects that share a name. (3) Record rows put the timestamp after the window name and clipped it, so several records of one task in one window looked identical at 40 columns. (4) `_run_frozen_detached_batch` calls synchronous `tmux_run` on the event loop (disposition: follow-up).
- **Changes made:**
  - (1) `agent_sessions.read_records_strict(..., require_store=True)` answers `("missing", {})` / `("blank", {})` for a missing or blank file and parses the file itself, so `ok` always rests on a parsed store. A valid empty store is still `ok`, where absence is deletion. The single-record `read_record_strict` contract is unchanged. The mixin's `_fleet_strict_read` passes the flag; `settle` maps missing/blank to `unknown:sessions store missing|blank`.
  - (2) `root_labels()`: a name shared by two roots gets the shortest distinguishing path tail (`alpha (work/alpha)`). It is stored on `CensusRoot.label` / `CensusRecord.root_label` at parse time. `summarize_outcome` groups by the canonical root, and the dialog's root rows show the label.
  - (3) `short_ids()`: the shortest unique id prefix (at least 4 characters, git-style) across the census. The record row's second line is `<kind> <short id> <MM-DD HH:MMZ> · <window>`, so the distinguishing facts come first and the window name is what clips (at most 30 cells before the window at 40 columns).
  - (4) Not fixed here: follow-up t2556 (review_finding, anchored to this task) moves the batch and the existing drop dispatch off the event loop, with the ownership and ordering rules spelled out.
  - Tests: missing/blank/valid-empty for both `read_records_strict(require_store=True)` and the real poll (`AITASKS_AGENT_SESSIONS_FILE`); single-record contract unchanged; a two-root name collision in the report and on screen; four records of one task and window at 40×20 rendered distinct, with each `<short id> <stamp>` on screen. Negative controls: each new test fails against the old behaviour.
- **Files affected:** `.aitask-scripts/lib/agent_sessions.py`, `.aitask-scripts/monitor/frozen_fleet_dialog.py`, `.aitask-scripts/monitor/monitor_shared.py`, `tests/test_frozen_fleet_dialog.py`

### Change Request 2 (2026-12-16 12:35)
- **Requested by user:** the name-collision disambiguation was lost at 40×20. The label `customer-notifications (production/customer-notifications)` put the differing part last, and the row's right-edge clip cut it, so both headers read `□ customer-notifications (pro…`. Preserve a distinguishing path component within the measured width and test it at 40×20.
- **Changes made:** `root_tags()` drops the path suffix the colliding roots share (usually the name itself) and keeps the shortest trailing run of what differs (`production` / `prototype`), stored as `CensusRoot.tag`. The label is `[tag] name`, with the tag LEADING. The root row appends the tag shortened in the middle (`_clip_middle`, both ends of a component survive) to at most two thirds of the measured width before the name, so the right-edge clip only ever eats the repeated name. The outcome report uses the same `[tag] name` label (grouping by the canonical root is unchanged).
- **Tests:** the review's exact case at 40×20 (`/production/…` registered, `/prototype/…` unregistered current root): the two rendered headers differ and carry `[production]` / `[prototype]`; a long tag (`very-long-directory-name-number-one` vs `-two`) keeps both ends at 40×20; `root_tags` / `root_labels` / `_clip_middle` units; the 80-column case updated. Negative control: the old `name (tail)` rendering fails the 40×20 test.
- **Files affected:** `.aitask-scripts/monitor/frozen_fleet_dialog.py`, `tests/test_frozen_fleet_dialog.py`

### Change Request 3 (2026-12-16 13:05)
- **Requested by user:** the round-2 label was still chosen BEFORE clipping, so distinct rendered headers were not guaranteed. Two 40×20 failures: `/customer-prod-us-east-1/app` vs `/customer-test-us-east-1/app` both rendered `□ [customer…-east-1] app`, because the middle clip removed the only differing characters; and two DISTINCT long names (`customer-notifications-service-prod` / `-test`) rendered alike, because the tags only handled equal names. Enforce the general invariant on the visible text, with no further clipping heuristic.
- **Changes made:** new pure `visible_root_headers(roots, budget)`. It compares the root headers AFTER clipping to the measured budget and escalates any colliding group one step per round, against that group's own paths: (1) `‹core› name`, where the core is the part of the path between the group's common prefix and common suffix, widened to whole words and leading; (2) `‹…core›`, the core from the first differing character, so a left-anchored clip can't hide it; (3) a `<n>.` census ordinal, unique by construction. Unique names stay plain. The modal computes the headers once per width (`root_header`), and the root row appends its header. `_clip_middle` and the tag-in-the-row logic were removed. `root_tags` / `root_labels` remain only for the outcome report (a toast wraps and is not clipped).
- **Tests:** a property test that clipped headers are pairwise distinct for every width 3–40, over six cases (core mid-path, distinct names that clip alike, shared long name, three roots with two sharing a word, one path inside another, unique names staying plain). Both review cases are rendered at 40×20 in the real modal. Negative controls: the shipped round-2 rendering (middle-clipped tag) fails the mid-path test, and labels chosen before clipping fail the distinct-names test and the property test.
- **Files affected:** `.aitask-scripts/monitor/frozen_fleet_dialog.py`, `tests/test_frozen_fleet_dialog.py`

### Change Request 4 (2026-12-16 13:20)
- **Requested by user:** `parse_census` computes the root tags twice (`root_labels` calls `root_tags`, then `root_tags` runs again for `CensusRoot.tag`), and the dialog no longer reads `CensusRoot.tag`. Disposition: follow-up.
- **Changes made:** none in code. Filed as follow-up t2558 (refactor, low, review_finding, anchored here).
- **Files affected:** none

## Final Implementation Notes
- **Actual work done:** `F` in monitor and minimonitor opens `FrozenFleetModal` (new `monitor/frozen_fleet_dialog.py`). It lists every frozen record grouped by repository, with each viewer's state (open / exited / closed / stranded / survivor), and opens (`reopen`) or closes (`close --expect-pane`) the viewers of the marked roots/records in one detached `run-shell -b` batch. A deadline-bounded census poll then reports the outcome per root. The pure layer (census parser, dispatch planner, settle, report text, titles, close confirmation) is separate from the modal and the `AgentMarksMixin` driver in `monitor_shared.py` (offer flag, one owner token per batch, confirmation for close, poll). `agent_sessions.read_records_strict` gives one strict store load for many ids; `read_record_strict` delegates to it unchanged.
- **Deviations from plan:**
  - The mixin tests (batch, token, poll) live in `tests/test_frozen_fleet_dialog.py` (`_MixinFixture`), not `test_monitor_frozen_filter.py`; that file only got the F-binding assertions.
  - The detached builder is a module-level `monitor_shared.frozen_detached_batch_args(session, argvs)`. The mixin methods wrap it, because the stand-in host in `test_control_helper_session_live` calls `_frozen_detached_args` on a SimpleNamespace.
  - The live probe cannot assert the job's cwd: a `run-shell` job dispatched by a command-line client runs in the CLIENT's cwd. It proves the `-t` target instead through `#{session_name}` expansion, with a missing-session control (`run-shell -t` is CANFAIL, so rc proves nothing).
  - `read_records_strict(..., require_store=True)` (review CR1): the fleet poll needs a parsed store before reading absence as deletion. A missing or blank file reads as `missing` / `blank` → "outcome unknown".
  - Review CR1-CR3 added `short_ids` (a record row leads with kind, short id and stamp; the window name clips), report labels grouped by canonical root (`root_tags` / `root_labels`), and `visible_root_headers` (root headers pairwise distinct AFTER clipping to the measured width; escalation core → first-differing core → ordinal).
- **Issues encountered:**
  - A method name collided with minimonitor's `_own_window_pane_ids` attribute; renamed to `_fleet_read_own_window`.
  - `new-session -s trial-#I` creates a session named `trial-` (the name is format-expanded too); the probe passes `##`.
  - `test_control_routed_explicit_targets` needed a REVIEWED entry for `_run_frozen_detached_batch`.
  - Band height measured before/after at widths 15/18/22/40: 27/23/20/10 → 28/24/20/10 (budget ≤29 at 15, 10 at 40); history row added in `minimonitor_keys.py`.
  - The full suite failed with 17 failures, all attributed: 2 were mine and fixed; 3 are another session's in-flight REVIEW-phase work (`test_minimonitor_gate_phase_row`, `test_board_task_manager`, `test_gate_registry_parser_quirks`; these pass on clean HEAD); the rest passed when re-run serially (load-sensitive).
  - `agent_sessions.py` and `monitor_shared.py` also carry t2495's uncommitted hunks. Only this task's hunks are committed (temporary index), and t2495 got a coordination note.
- **Key decisions:**
  - Absence from the census is never read as deletion by itself. A strict store read decides it, and that read is bounded by the poll's remaining budget.
  - One lifecycle token is reserved synchronously in the choice callback and released only by its owner, so overlapping batches are refused rather than queued.
  - The `run-shell` payload escapes `#` → `##`; the `-t` target is a separate argv element and is not escaped.
  - Follow-ups from review: t2556 (move the detached dispatch, batch and drop, off the event loop; performance) and t2558 (compute root tags once; cleanup).
- **Documentation review:** No documentation changed (the F user docs belong to sibling t2462_4).
- **Upstream defects identified:**
  - `.aitask-scripts/frozenagent/frozenagent_app.py:1023` — `_run_frozen` builds `run-shell -b <shlex.join(...)>` without escaping `#` as `##` and without `-t`, so a `#` in the script path or an argument (e.g. a `--session` name) is format-expanded by tmux before the shell runs it.
- **Notes for sibling tasks:**
  - t2462_4 (docs): `F` in both apps ("Frozen" in monitor's footer; minimonitor hint `F:frozen` on the freeze line; help entry "Frozen viewers"). Dialog keys: Space mark, `a` all, `o` open, `c` close, `r` reload, `q`/Esc back. Close asks for confirmation ("Records are kept; Open in F brings them back…") and warns when a selected viewer is in this TUI's window. The outcome toast is per project and says "not yet moved", "outcome unknown (…)", "no longer frozen (<state>)" or "record no longer exists". Colliding project names show `‹differing path part› name`.
  - t2462_5 (manual): check F at 40 columns, the close confirmation at 40×20, two projects with the same name, several records of one task in one window, and a batch while another is running (refused).
  - Any new `run-shell` payload must go through `frozen_detached_batch_args` (the `#` escape), and `tests/test_frozen_fleet_batch_live.sh` is the pattern for proving it against real tmux.
