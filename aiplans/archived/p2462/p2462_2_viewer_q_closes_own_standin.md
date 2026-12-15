---
Task: t2462_2_viewer_q_closes_own_standin.md
Parent Task: aitasks/t2462_frozen_viewers_open_close_dialog.md
Sibling Tasks: aitasks/t2462/t2462_1_*.md, aitasks/t2462/t2462_3_*.md, aitasks/t2462/t2462_4_*.md
Archived Sibling Plans: aiplans/archived/p2462/p2462_*_*.md
Base branch: main
Output branch: main
plan_verified:
  - claudecode/opus5_5 @ 2026-12-14 17:48
---

# t2462_2 — viewer `q` closes its own stand-in

## Context

Today `q` in a frozen-agent viewer (`ait frozenagent --record <id>`) calls
`App.exit()`. The pane stays as a dead pane (`remain-on-exit`), and a monitor's
reconcile respawns it within one maintenance interval, so quitting a viewer
never sticks. The user decided (parent plan, decisions 3 and 4) that `q` in the
record's **own** stand-in closes the viewer through the engine verb `close`
that t2462_1 landed (`agent_freeze.close_record`). Close removes the viewer and
its managed minimonitor and keeps the record `frozen` with its location
cleared, so reconcile has nothing to resurrect. `q` anywhere else (list mode,
a record opened from the list, a stray viewer the record does not track) still
quits.

The design decisions are binding and come from
`aiplans/p2462_frozen_viewers_open_close_dialog.md` (decisions 3 and 4, the
viewer lifecycle table and the review concerns). They are not repeated here.

## Plan verification (2026-12-14, against HEAD 4952425ef)

The design holds. Re-located symbols and the findings that refine the steps:

| # | Finding | Effect |
|---|---|---|
| V1 | `frozenagent_app.py`: `_TMUX` :87, `POLL_INTERVAL` :100, `BINDINGS` `q → quit` :226, `_header_text` :570, `check_action` :972, `_run_frozen` :990, `_refuse_if_pending` :1014, `_poll_drop` :1209, `_finish` :1236. `agent_sessions.py`: `load` :585, `load_safe` :605, `SessionsView` :1679, `drop_verdict` :1847, `DROP_OBSERVE_CEILING` :1844. | Located by symbol. |
| V2 | `_open_selected` sets `_list_mode = False` and `_record_id = rid`, so after a list open a viewer looks exactly like a `--record` launch. | Add `self._launched_with_record = record_id is not None` in `__init__`. It is the only "launched with `--record`" signal `q` reads. |
| V3 | The engine's stamp is `@aitask_frozen` (`monitor_core.FROZEN_OPTION`), not the app's `@aitask_standin_ready`. `close_record` checks `pane_id == expect_pane` under its lease and answers `CLOSE_REFUSED:<id>|not_tracked_pane`, but `run-shell -b` stdout is unreadable. | The stamp read uses `FROZEN_OPTION`. `close_verdict` gets an `expect_pane` argument so it can see a record that now tracks another pane, the only observable sign of `not_tracked_pane`. |
| V4 | `check_action` already dims restore / re-pick / re-pick+ctx / drop for **any** op in `_pending[rid]`, whatever its name. | No `check_action` edit is needed: `_pending[rid] = "close"` dims them. A test pins it. `quit` is deliberately **not** dimmed: a second `q` must give the in-flight notice, and a dimmed binding runs nothing. |
| V5 | `agent_frozen_ops.probe_pane_strict(pane)` (t2462_1) already gives the strict `present` / `gone` / `unknown` read. | The poll reuses it for its pane probe instead of a new tmux format. |
| V6 | `App.action_quit` is `async` in Textual 8.2.7 (`self.exit()`). | The override is `async def action_quit`. |
| V7 | `tests/test_frozen_close_live.sh` runs reopen/close in an isolated project with `auto_spawn: false` and a stub `ait minimonitor` companion; its stand-in is `fake_standin.sh` through `AITASKS_FROZEN_STANDIN_CMD`. `tests/test_frozenagent_standin_stamp.sh` runs the real viewer but against the real repo root, where `reopen` would auto-spawn a real minimonitor and arm the raw-tmux `pane-died` hook. | The live `q` case goes in `test_frozen_close_live.sh`, with the real viewer selected for that one reopen by `AITASKS_FROZEN_STANDIN_CMD="$PROJECT_DIR/ait frozenagent --record <id>"`. |
| V8 | **Review: confirmed by running it.** `load()` reads with `read_text(encoding="utf-8")`. An invalid-UTF-8 store raises `UnicodeDecodeError`, which is neither `MalformedSessionsError` nor `OSError`, so it escapes `load()`, `load_safe()` and therefore `SessionsView`. The viewer's header refresh would raise. | `load()` maps `UnicodeDecodeError` to `MalformedSessionsError` at the source (step 1a). Every reader then classifies it as unreadable. Blast radius, checked: the store CLI maps `MalformedSessionsError` to exit 4 (`_EXIT_CODES`, pinned by `test_agent_sessions_contract_call_sites.py`), so an invalid-bytes store exits 4 instead of with a traceback. `SessionsView` and `load_safe` consumers (monitor, minimonitor, `sitrep_crash`) see an empty store instead of an exception. `sitrep_focus._registry` and `frozen_sitrep` already catch broad `Exception`, so they are unchanged. |
| V9 | **Review: confirmed.** `_header_text` returns `record <id> not found` as soon as `SessionsView` returns `None`, before it uses `_header_note`. `SessionsView` maps an unreadable store to an empty one. So a poll that ends with "outcome unknown" would leave a persistent, false "not found" header behind a transient toast. | `_header_text` tells the two apart with a strict read on its `None` branch only (step 2). |
| V10 | **Review: confirmed against `close_record`'s step 3.** A pane that is present **without our stamp** (re-stamped between `q`'s check and the engine preflight) is treated as a stale location: the engine writes `CLOSED:<id>|already_gone` and leaves the pane running. A surviving viewer would then read `pane_id == ""` and report "viewer closed". | Rule 5 of `close_verdict` asks the pane probe before claiming a closure (step 1b). |
| V12 | **Review: confirmed against the store.** A lease carries `op_nonce` / `op_owner_pid` / `op_started_at` but not the verb that took it. A drop dispatched from another viewer holds it while it harvests, with the record still `frozen`, and this close was then refused (`in_flight`). | Rule 4 keeps its wait policy. Its ceiling message is neutral, `"record still busy — this close is unconfirmed; viewer kept"`: it names neither this close ("still running") nor another operation as the owner. |
| V13 | **Review: confirmed.** In the first revision the `None` branch kept only the strict read's status. A store repaired or atomically replaced between the cached read and the strict read gives `("ok", rec)` with the record present, yet the header would still render `not found`. | `_header_text` renders from the strict read's record when it has one (step 2). Test row 19. |
| V11 | **Review: confirmed.** The first draft never initialised the per-close `elapsed` state, and its poll tests passed `elapsed` in directly. A refused close would have raised `NameError` on the first real timer tick, and no test would have run that tick. | Step 2 initialises it before scheduling. Test row 12 drives the **scheduled** callback end to end. |

## Implementation

Files:
- `.aitask-scripts/lib/agent_sessions.py`
- `.aitask-scripts/frozenagent/frozenagent_app.py`
- `tests/test_frozenagent_app.py`
- `tests/test_frozen_close_verdict.py` (new)
- `tests/test_frozen_close_live.sh`

### Pre-phase (risk mitigations)

1. [live_prefix_control_4c] Write live case 4c (step 5 below) in `tests/test_frozen_close_live.sh` before touching the app. Run `bash tests/test_frozen_close_live.sh` against the unmodified `frozenagent_app.py`. Record in the Final Implementation Notes that 4c fails as expected: after `q`, `pane_id` stays set, and the pane is dead with `remain-on-exit`. Every other case must stay green. After steps 1-2, the same run must pass.

### 1. `agent_sessions.py`

**1a. `load()`: invalid UTF-8 is malformed (V8).** Add a branch to the `try` around `target.read_text(encoding="utf-8")`:

```python
except UnicodeDecodeError as exc:
    raise MalformedSessionsError(f"{target} is not valid UTF-8: {exc}") from exc
```

Add it before the `OSError` branch. The order does not matter, because `UnicodeDecodeError` is a `ValueError`. Add one sentence to the docstring.

**1b. Two new functions next to `drop_verdict`:**

```python
#: How long a viewer watches a close whose lease is still held by a live owner.
CLOSE_OBSERVE_CEILING = 60.0

def read_record_strict(record_id, path=None) -> tuple[str, SessionRecord | None]:
    """("ok", rec|None) from `load()`; ("unreadable", None) on
    MalformedSessionsError (now including invalid UTF-8) / OSError. Never
    `load_safe` / SessionsView, which turn an unreadable store into an empty
    one (= "record gone")."""

def close_verdict(status, rec, elapsed, *, grace, expect_pane,
                  pane_probe=None, ceiling=CLOSE_OBSERVE_CEILING,
                  pid_alive=None) -> tuple[bool, str, bool]:
```

`(done, message, warn)`, the same shape as `drop_verdict`. `pane_probe` is a
zero-argument callable that returns `"present" | "gone" | "unknown"`; `None`
reads as `"unknown"`. It is called **at most once per call, and only at rule 5
or rule 7**. It is never called for an unreadable store, a missing or
non-frozen record, a live lease, or a moved record. The rules, in order:

1. `status == "unreadable"`: before `grace`, not done. Past it: `(True, "could not read the session store — outcome unknown", True)`.
2. `rec is None`: `"record no longer exists"`, warn.
3. `rec.state != frozen`: `"record is now <state> (a restore took over) — not closed"`, warn. Pane evidence is not consulted.
4. A live lease (`op_nonce` and `pid_alive(op_owner_pid)`): not done until `ceiling`. Then: `"record still busy — this close is unconfirmed; viewer kept"`, warn. The wait policy is unchanged, but the message says only what is observable (V12): a live owner holds the lease. A lease does not say whose it is. It may be this close, still running, or a drop from another viewer that is harvesting for up to 120 s, in which case the engine answered `CLOSE_REFUSED|in_flight`. So the message names neither.
5. `rec.pane_id == ""` (location cleared). The probe decides what to claim (V10):
   - `gone`: `"viewer closed — record kept"`, no warn;
   - `present`: `"record location cleared, but this viewer was left open — q now quits it"`, warn. The engine took the stale-location path; the next `q` plain-quits, because `pane_id ≠ $TMUX_PANE`;
   - `unknown`: `"record location cleared — whether this viewer closed is unknown"`, warn.
6. `rec.pane_id != expect_pane` (the engine's `not_tracked_pane`): `"record now tracks another viewer (<pane>) — not closed"`, warn. A later `q` plain-quits.
7. Past `grace`:
   - `gone`: `"viewer closed but its location was not recorded — reopen from F or run close again"`, warn;
   - `unknown`: `"tmux could not be read — outcome unknown"`, warn;
   - otherwise: `"close did not complete (refused or failed) — record unchanged"`, warn.
8. Before `grace`: not done.

Rule 6 is an addition to the parent's order (V3). It is definitive with no
grace: `q` dispatched only after a strict read showed `pane_id == expect_pane`,
so any other non-empty value is a real move. Rule 5's probe likewise needs no
grace, because the cleared location is already the engine's final write.

### 2. `frozenagent_app.py`

- Import `FROZEN_OPTION` from `monitor.monitor_core` (next to `STANDIN_READY_OPTION`).
- Add the constant `CLOSE_GRACE = 10.0`, next to `DROP_GRACE`.
- `__init__`: `self._launched_with_record = record_id is not None` (V2).
- `_quit_route() -> tuple[str, str]` is evaluated at `q` time with no caching. It replaces the parent's `_own_standin_pane() -> str | None`, because the table has three outcomes, not two. Rows, in order:

  | Evidence | Route |
  |---|---|
  | list mode, not launched with `--record`, no record id, or no `$TMUX_PANE` | `("quit", "")` |
  | `_TMUX.run(["display-message","-p","-t",pane,"#{@aitask_frozen}"])` rc ≠ 0 (including the unreachable −1) | `("stay", "tmux could not be read — not closing")` |
  | the stamp (first line, stripped) ≠ record id | `("quit", "")` |
  | `read_record_strict` is `unreadable` (malformed JSON or invalid bytes) | `("stay", "could not read the session store — not closing; try q again")` |
  | the record is missing | `("quit", "")` |
  | state ≠ `frozen` | `("stay", "record is <state> — a restore is in progress")` |
  | `rec.pane_id != pane` | `("quit", "")` |
  | otherwise | `("close", pane)` |

- `async def action_quit(self)`. The action id stays `quit` and the binding is unchanged.
  1. If `self._pending.get(rid) == "close"`: notify `"close in flight — wait for it to finish"` (warning) and return. The text names no exit key.
  2. `route, detail = self._quit_route()`.
     - `quit`: `self.exit()`.
     - `stay`: `_set_note(rid, detail)`, then notify it as a warning with `markup=False` (the state comes off the record), then return.
     - `close`:
       1. `_refuse_if_pending(rid, "close")`, which covers a restore or drop that this viewer started;
       2. `_pending[rid] = "close"`;
       3. `_run_frozen(["close", rid, "--expect-pane", pane])`;
       4. `_set_note(rid, "Closing viewer — record kept…")`;
       5. `refresh_bindings()`;
       6. **initialise the per-close state first (V11):** `elapsed = {"t": 0.0}`;
       7. `self._op_timers[rid] = self.set_interval(POLL_INTERVAL, partial(self._poll_close, rid, pane, elapsed))`. This uses `functools.partial` (already imported), so the bound state is explicit.
- `_poll_close(rid, pane, elapsed)`:
  1. `elapsed["t"] += POLL_INTERVAL`;
  2. `status, rec = agent_sessions.read_record_strict(rid)`;
  3. call `close_verdict(status, rec, elapsed["t"], grace=CLOSE_GRACE, expect_pane=pane, pane_probe=lambda: agent_frozen_ops.probe_pane_strict(pane)[0])`;
  4. when done: `self._view.invalidate()`, then `_finish(rid, note, warn=warn)`. `_finish` stops the timer, pops `_pending`, sets the note, refreshes the header and bindings. The invalidate comes first, so `_finish`'s header refresh reads the current store.

  A successful close kills this pane, and the app with it. If the app survives, the poll settles, the viewer stays open with the reason, and a later `q` re-evaluates from scratch.
- `_header_text`, on the `rec is None` branch only (V9): `status, srec = agent_sessions.read_record_strict(self._record_id)`.
  - `unreadable`: render `record <id> · session store unreadable`, plus ` · <_header_note>` when a note is set. Every field is `markup_escape`d.
  - `ok` with `srec` present: the store was repaired or replaced between the two reads (V13). Call `self._view.invalidate()`, so the next cached read catches up, and render the normal header from `srec`. The rest of the method uses this `rec`, so it is one code path, not a copy.
  - `ok` with `srec` `None`: the existing `record <id> not found`.

  The strict read runs only when the cached view has no record. That path is event-driven and rare, so it costs nothing on the normal path. It also corrects the pre-existing drop path's header for an unreadable store.
- `check_action` is unchanged (V4). The footer and help label of `q` stay "Quit". Ctrl+C (`copy_or_quit_hint`) is untouched.
- Docstring on `action_quit`: the three routes, why a confirmed stand-in never takes a plain quit (it would leave a dead pane for reconcile to resurrect), and why no confirmation is asked (nothing is deleted).

### 3. Tests: `tests/test_frozenagent_app.py`

Add the class `QuitClosesStandinTests(_AppCase)`. Its fake is a `FakeTmux` subclass that answers `display-message` with a configurable `(rc, stamp)` and answers every other call with `(0, "")`.
- `TMUX_PANE="%9"` matches the fixture record's `pane_id`.
- The `exit` calls are recorded by wrapping `app.exit`.
- `agent_frozen_ops.probe_pane_strict` is patched in this module's namespace wherever a poll can reach it.
- Rows 13-17 drive `_poll_close` directly (as `DropOutcomeTests` does). Row 12 drives the **scheduled** timer.
- Helpers: `_bad_bytes()` writes `b"\xff\xfe{"` to the store; `_bad_json()` writes `"{not json"`.

Rows:
1. A stamped stand-in tracked by its record: `q` dispatches `["run-shell","-b", "<FROZEN_SH> close <id> --expect-pane %9"]` and does not exit. `_pending[id] == "close"`, and the header reads "Closing viewer — record kept…".
2. List mode: `q` exits with no dispatch.
3. A list-opened record (stamp = id, `TMUX_PANE` set): `q` exits with no dispatch.
4. Stamp mismatch at `q` time (stamp = another id): exits, no dispatch.
5. A stamped pane the record no longer tracks (`pane_id = "%77"`): exits, no close dispatch.
6. Stamp confirmed, strict read fails. Run it twice, with `_bad_json()` and with `_bad_bytes()`. Each time:
   - the viewer stays, with no dispatch and no `exit()`, and nothing raises;
   - the toast and the **visible header** (`_header_plain`) name the unreadable store, and the header does not say `not found`;
   - after the store is rewritten, `q` closes.
7. The stamp read fails (rc −1): stays with the tmux message, no dispatch.
8. Stamp confirmed, state `restoring`: stays with the restore message.
9. A second `q` while pending: the in-flight notice, no second dispatch, no exit. Neither that notice nor the header note mentions `ctrl` or `Ctrl+C`.
10. While pending, `check_action` dims `restore` / `repick` / `repick_context` / `drop` and leaves `quit` enabled.
11. `not_tracked_pane` (the record moves to `%77` after dispatch): the verdict names the other viewer, the guard and timer are released, and the next `q` exits plainly with no second dispatch.
12. **A refused close, through the real scheduled timer (V11).** Setup:
    - `patch.object(app_mod, "POLL_INTERVAL", 0.05)` and `patch.object(app_mod, "CLOSE_GRACE", 0.2)`;
    - the probe answers `present`, and the record stays unchanged (the fake tmux runs no engine).

    Press `q`, then `await pilot.pause(0.05)` in a loop (≤ 3 s) until `_pending` no longer holds the id. Assert:
    - no exception surfaced (the app is still running);
    - the header note reads "close did not complete…";
    - `_pending` and `_op_timers` no longer hold the id;
    - **a retry `q` dispatches a second close**: two `run-shell` argvs in total.
13. A store that becomes unreadable mid-poll. Run it twice, with `_bad_json()` and `_bad_bytes()`. Each time:
    - before the grace it is still pending and the verdict is never "record no longer exists";
    - past the grace the note reads "outcome unknown";
    - after `_finish` the **visible header** reads `session store unreadable · could not read the session store — outcome unknown` and not `not found` (V9).
14. A concurrent restore (the record flips to `restoring` with `pane_id ""`): "restore took over", even though the location is empty; the probe is not called.
15. Location cleared and the probe answers `gone`: "viewer closed — record kept".
16. **Location cleared and the probe answers `present`** (the engine's stale-location path, V10): the note says the location was cleared but this viewer was left open, warn. The next `q` exits plainly with no second dispatch.
17. Location cleared and the probe answers `unknown`: the "whether this viewer closed is unknown" note.
18. Ctrl+C in a confirmed stand-in: with nothing selected it shows the quit hint; it never dispatches close and never exits.
19. **Header recovery (V13):** patch `app._view.by_id` to return `None` while the store holds the record (a cached miss followed by a successful strict read). `_header_text()` renders the record's normal header (window, task, state), not `not found`, and the view is invalidated.
20. **A busy record at the ceiling (V12):** a frozen record whose lease is held by a live owner that is not this close (`op_owner_pid = os.getpid()`), with `elapsed` at `CLOSE_OBSERVE_CEILING`. The note equals exactly `"record still busy — this close is unconfirmed; viewer kept"`. It contains neither "still running" nor "another operation". The guard is released.

`FooterCopyKeysTests` and the copy-key classes stay unchanged and green.

### 4. Tests: `tests/test_frozen_close_verdict.py` (new)

Pure unit tests:
- `load` (V8): an invalid-UTF-8 store raises `MalformedSessionsError`, not `UnicodeDecodeError`; `load_safe` returns an empty store; `SessionsView.by_id` returns `None` without raising.
- `read_record_strict`: ok with the record, ok-missing, a missing file (ok, None), malformed JSON (unreadable), invalid bytes (unreadable), a directory path (unreadable).
- `close_verdict`: every rule in order, including:
  - an unreadable store at and past `grace`;
  - "not frozen" winning over an empty `pane_id`;
  - a live lease before and after `ceiling`, with the exact message `"record still busy — this close is unconfirmed; viewer kept"` pinned (assertEqual, so the parenthetical cannot come back);
  - a dead-owner lease falling through;
  - rule 5 with each probe answer, before the grace;
  - rule 6;
  - each rule-7 probe answer past the grace.

  A counting callable asserts that the probe is called exactly once at rules 5 and 7. It must not be called for: unreadable, missing, not frozen, a live lease, rule 6, or rule 8 (before the grace).

### 5. Tests: live case in `tests/test_frozen_close_live.sh`

Add section `4c: q in the record's own real stand-in` after 4b, before 5, while the server still has session A's `home` window:
- `qid="$(seed agent-q)"`;
- `viewer="$(AITASKS_FROZEN_STANDIN_CMD="$PROJECT_DIR/ait frozenagent --record $qid" open_viewer "$qid")"`, which waits for the real app's `@aitask_standin_ready`;
- `mm="$(add_companion "$viewer")"` and `W="$(win_of "$viewer")"`;
- `tm send-keys -t "$viewer" q`, then poll up to 15 s for `record_field "$qid" pane_id` to be empty.

Assertions:
- viewer gone, companion gone, window gone;
- `assert_record "4c" "$qid" ""`;
- the capture is kept;
- `reconcile` output does not contain `STANDIN:$qid`;
- `census_kind` is `gone`;
- `open_viewer "$qid"` (fake stand-in) brings it back with `census_kind` `open`;
- a final `close "$qid"` cleans up.

The pre-fix control is the pre-phase step `live_prefix_control_4c`.

## Verification

- `python3 -m pytest tests/test_frozenagent_app.py tests/test_frozen_close_verdict.py tests/test_frozen_restore_verdict.py tests/test_frozenagent_restore_poll_characterization.py tests/test_shortcut_overrides_survive.py`
- `python3 -m pytest tests/test_agent_sessions.py tests/test_agent_sessions_contract_call_sites.py tests/test_agent_sessions_transitions.py tests/test_agent_sessions_observation.py` (the `load()` change, V8)
- `bash tests/test_shortcuts_registry_coverage.sh`
- `bash tests/test_frozen_close_live.sh` (case 4c, plus every existing case still green)
- `bash tests/test_frozenagent_standin_stamp.sh` (the real viewer still stamps; list mode still quits)
- `bash tests/test_no_raw_tmux.sh`
- `shellcheck tests/test_frozen_close_live.sh`

## Step 9 (Post-Implementation)

Follow the normal Step 9: review, commit, archival, and merge to main (current branch, no worktree). The parent archives when the last child is archived.

## Risk

### Code-health risk: low
- The `action_quit` override changes a shared-scope action's behaviour in one app only; the action id stays `quit` · severity: low · → mitigation: none (shortcut-override and copy-key tests stay green)
- `load()` now classifies invalid UTF-8 as `MalformedSessionsError`. This is a shared reader change: the store CLI exits 4 instead of with a traceback, and `SessionsView` / `load_safe` readers see an empty store instead of an exception. Every consumer was checked (V8) · severity: low · → mitigation: none (the store's existing test files run in Verification)

### Goal-achievement risk: medium
- `q` changes meaning in a stand-in, from "exit, and get resurrected later" to "close, keep the record". Users who relied on `q` to restart a stuck viewer lose that; F's *Open* is the replacement and the docs explain it · severity: medium · → mitigation: none (a user decision; documented in t2462_4; covered by the manual-verification sibling)
- A confirmed stand-in whose tmux stamp read or store read fails stays open on `q` by design (fail closed). Until tmux or the store recovers, the user closes the window through tmux or F · severity: low · → mitigation: none (the message names the reason and says to retry; tested by rows 6 and 7)
- The unit tests fake tmux and the store; only a real server proves that `q` in a real viewer closes it and that reconcile does not resurrect it · severity: low (residual — addressed by inline pre-phase live_prefix_control_4c) · → mitigation: inline pre-phase live_prefix_control_4c

### Planned mitigations
- timing: pre-phase | name: live_prefix_control_4c | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: goal-achievement — `q` actually closes a real stand-in and stays closed | desc: write live case 4c first and record its failure against the unmodified viewer, then require it to pass after the change

## Post-Review Changes

### Change Request 1 (2026-12-15 10:40)
- **Requested by user:** (1) two messages hardcoded `q` — "try q again" (unreadable store at `q` time) and "q now quits it" (location cleared, viewer left open) — and named a dead key once Quit was rebound; (2) live case 4c proved reconcile's outcome only by the ABSENCE of `STANDIN:<id>`, which a `RECONCILE_FAILED` line (printable with exit 0) also satisfies; (3) the live stand-in command and the unit test's expected close command were unquoted strings.
- **Changes made:**
  - `close_verdict` takes `quit_key=""`: with a key the left-open message ends "— <key> now quits it", without one "— Quit now exits it". The viewer passes `self._active_key("quit")`, and its unreadable-store stay message says "try <key> again" (fallback "Quit").
  - `_active_key` now prefers a binding the footer SHOWS. `quit` also answers Textual's hidden priority `ctrl+q`, which `active_bindings` lists first, so it would have named Ctrl+Q instead of the footer's `q`/rebound key. Ctrl+Q also reaches the overridden `action_quit` (it is the Quit action), so it closes a stand-in too — consistent with Quit.
  - Live 4c requires `KEEP:<id>|pane_gone` (reconcile's frozen-record branch for a cleared location, `agent_freeze._reconcile_frozen`) before the `STANDIN:` absence check; the stand-in seam quotes the launcher with `printf '%q'`.
  - Unit tests compare the dispatched close as `shlex.split` argv; new row: Quit rebound to `z` — the messages name `z`, `q` dispatches nothing, `z` closes; verdict unit test for `quit_key`; `_active_key("quit") == "q"` pinned.
- **Files affected:** `.aitask-scripts/lib/agent_sessions.py`, `.aitask-scripts/frozenagent/frozenagent_app.py`, `tests/test_frozenagent_app.py`, `tests/test_frozen_close_verdict.py`, `tests/test_frozen_close_live.sh`
- **Verification:** unit suites 156/156 (app, verdict, shortcut overrides) plus the store suites; live close 134/134; stamp 28/28; raw-tmux and registry checks pass; shellcheck adds no finding over HEAD.

## Final Implementation Notes
- **Actual work done:** As planned.
  - `agent_sessions.load()` reports invalid UTF-8 as `MalformedSessionsError`.
  - New `read_record_strict` and `close_verdict` (rules 1-8, with an optional `quit_key` added after review).
  - The viewer's `async action_quit` routes through `_quit_route` (quit / stay / close). It dispatches `close <id> --expect-pane $TMUX_PANE` with `run-shell -b` and polls the outcome with `_poll_close`.
  - The `_header_text` None branch reads strictly, so an unreadable store is never shown as "not found", and a record the strict read finds is rendered normally.
  - Tests: `QuitClosesStandinTests` (21 rows) in `tests/test_frozenagent_app.py`; the new `tests/test_frozen_close_verdict.py` (20 tests); live case 4c in `tests/test_frozen_close_live.sh`, with a real viewer, `q` sent by `send-keys`, and reconcile required to print `KEEP:<id>|pane_gone`.
- **Pre-fix control (pre-phase `live_prefix_control_4c`):** recorded against the UNMODIFIED viewer. `bash tests/test_frozen_close_live.sh` → rc=1, 125 passed, 8 failed.
  - All 4c failures matched the pre-fix behaviour: after `q` the viewer, companion and window stayed; `pane_id` stayed `%9`; reconcile printed `STANDIN:<id>` (it resurrected the viewer); the census said `open`; and the cleanup close got an empty viewer id.
  - The one other failure, 8b "no orphan companion anywhere", was 4c's leftover companion.
  - After the fix: 133/133, then 134/134 once the `KEEP:` assertion was added.
- **Deviations from plan:**
  - `_quit_route() -> (route, detail)` replaces the parent plan's `_own_standin_pane()`, because there are three outcomes.
  - `check_action` is unchanged: any `_pending` op already dims the record actions.
  - Rule 6 (`not_tracked_pane`, read from the store) was added.
  - The `load()` UTF-8 fix was added.
  - After review, `_active_key` prefers a binding the footer shows. `quit` also answers Textual's hidden priority `ctrl+q`, which `active_bindings` lists first.
- **Issues encountered:**
  - `tests/test_frozenagent_standin_stamp.sh` Test 7 was already failing (6 of 28) before this change. Its heredoc still called `agent_freeze._other_real_agents`, which t2462_1 had moved to `agent_frozen_ops.other_real_agents`. Fixed here (28/28).
  - Lease fixtures need a canonical 8-hex `op_nonce`; anything else makes the store malformed.
- **Key decisions:**
  - Ctrl+Q also closes a stand-in. It is Textual's built-in binding for the same Quit action, so it reaches the overridden `action_quit`. That is consistent with `q`, and Ctrl+C stays copy.
  - Fail closed: a confirmed stand-in whose stamp or store cannot be read stays open, with a message naming the live Quit key.
  - Messages that tell the user to press Quit name the key from the running viewer's keymap, never a hardcoded `q`.
- **Documentation review:** No documentation changed. Four documentation pages from another session's uncommitted opencode-models work were classified `UNKNOWN`; the user excluded them from this task's scope.
- **Upstream defects identified:** None
- **Notes for sibling tasks:**
  - For t2462_4 (docs): `q` in a record's own stand-in (and Ctrl+Q, the same Quit action) closes the viewer and its minimonitor and keeps the record `frozen` with no location. F's Open brings it back.
  - `q` in list mode, in a record opened from the list, or in a viewer the record does not track still quits.
  - When tmux or the store cannot be read, or a restore is in progress, the viewer stays open and says why.
  - Rule 7's message "reopen from F or run close again" names the monitor's F key literally.
  - For the manual-verification sibling: press `q` in a real stand-in, then wait one monitor maintenance interval and confirm that it does not come back.
  - `close_verdict` / `read_record_strict` are reusable by any UI that dispatches `close` detached.
