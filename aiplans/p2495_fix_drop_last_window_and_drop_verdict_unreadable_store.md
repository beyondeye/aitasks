---
Task: t2495_fix_drop_last_window_and_drop_verdict_unreadable_store.md
Base branch: main
Output branch: main
---

# t2495 — drop in the server's last window; drop verdicts on an unreadable store

## Context

t2462_1's review found two defects:

1. **drop loses its store write when the server empties.** The viewer runs
   `drop` as a detached `run-shell -b` job. When drop's kill removes the
   server's last panes, `exit-empty` shuts tmux down, and tmux kills its jobs
   on exit. The job dies before the store's `drop` write, so the record
   survives with a stale location. `close` hit the same problem and fixed it
   with a short-lived keepalive session.
2. **An unreadable store reads as "dropped".** `frozenagent_app._poll_drop` and
   `monitor_shared._poll_frozen_outcome` read through `SessionsView`
   (`load_safe`). That turns an unreadable store into an empty one, so
   `drop_verdict(None, …)` reports a drop that never happened.

Design decisions from plan review (rounds 1–3):

- **One keepalive per killing drop, unconditionally.** A whole-server "is this
  the last window?" snapshot cannot see another drop running at the same time,
  because leases are per record. Take two drops on the server's last two
  windows: each snapshot sees the other's window, both skip the keepalive, and
  the second kill shuts tmux down. So drop does not use `keepalive_needed`.
  Every drop that is about to kill holds its own keepalive until after its
  store write.
- **The keepalive comes first, then one occupancy read, then a guarded
  dispatch.** Drop picks `kill-window` from an occupancy count. The keepalive
  starts *before* that read, so nothing slow sits between the read and the
  kill. The read captures the count, the window id and the window's pane
  count in ONE listing. The `kill-window` dispatch is guarded on the stamp,
  `#{window_id}` and `#{window_panes}`, which is the same guard pattern as
  close's companion removal (`close_minimonitor`). So a viewer moved into
  another window is not killed there, and a pane split into the counted
  window makes the guard decline. Either case is a retryable `DROP_FAILED`,
  and the retry recounts. The one residual is the one close's guard also
  carries: a pane joining while another leaves at the same instant keeps the
  count equal.
- **Positive absence evidence before the store write.** `kill_if_stamped`'s
  after-read maps rc≠0 and malformed output to "gone", and its other callers
  rely on that. Drop's guard can now decline the kill. A declined dispatch
  followed by a failed readback would then read as "gone", and drop would
  delete the record and capture of a live viewer. So drop confirms the kill
  with `probe_pane_strict`, as close already does. Only a well-formed rc-0
  reply with an empty pane field and a numeric server pid counts as gone.
  Anything else fails the drop with everything kept. As a side effect, a
  coordinator whose server vanished under it now fails closed
  (`kill:unverified`) instead of committing. That makes the no-keepalive
  controls deterministic, as close's case 9 control is.
- **Strict reads never raise.** They treat as unreadable:
  - decode errors (`UnicodeDecodeError`);
  - parser recursion (`RecursionError` from deeply nested JSON);
  - an invalid stored `root` (an escaped NUL, or a lone surrogate reaching
    `os.path.realpath`).
- **Evidence.** A drop is proven by a *strict* store read: readable, the id
  absent, and a sentinel record still present. `store list` does not prove
  it, because a missing or blank store lists as empty. The live controls run
  through the real `run-shell -b` job the viewer sends. They assert the
  outcome: the record is present and there is no `DROPPED:` line.

## Implementation

### 1. One occupancy read with the window identity — `.aitask-scripts/lib/agent_frozen_ops.py`

- New `window_occupancy(pane_id) -> tuple[int, str, int] | None`, returning
  `(others, window_id, pane_count)`. It issues one
  `list-panes -t <pane_id> -F FROZEN_AWARE_PANE_FORMAT + "\t#{window_id}"`.
- It returns `None` when:
  - rc≠0;
  - a row has the wrong arity;
  - a window field does not match `_WINDOW_ID_RE`;
  - the rows' window ids differ;
  - the target is not listed.
- `pane_count` is the number of listed rows, the value `#{window_panes}`
  renders. The window field is stripped and the rows go through the same
  `classify_window_panes` / `count_other_real_agents` rule as
  `other_real_agents`, via a shared private helper, so the occupancy rule has
  one call path. `other_real_agents` keeps its signature and its listing, so
  close's callers and tests are unchanged.

### 2. `kill_if_stamped` can guard on the pane count — same file

- New keyword `window_panes: int | None = None`, valid only together with
  `window_id` (otherwise `ValueError`). When it is set, the condition is
  `helper_panes.all_of([stamp, window_id, window_panes])`, the same builder
  close's guard uses. When it is absent, the condition string is
  byte-identical to today.
- Name a declined count in the after-read. When the stamp still matches and
  `window_panes` was set, also read `#{window_id}` and `#{window_panes}` and
  return `("present", "window-changed")` when either differs from the guard.
  Otherwise keep `kill-failed`. That keeps the drop failure line truthful.

### 3. `keepalive_start` takes the verb — same file

- `keepalive_start(record_id, nonce, *, verb="close")`. The verb must be
  `"close"` or `"drop"`, otherwise `KeepaliveError("setup:verb")`. The session
  name becomes `_ait_<verb>_<rid>_<nonce8>`, and the section comment changes
  "close" to "close and drop".
- The test-only controls `AITASKS_CLOSE_NO_KEEPALIVE` and
  `AITASKS_CLOSE_KEEPALIVE_SECS` keep their names and now cover drop too, as
  their docstrings will say.

### 4. drop: keepalive, read, guarded kill — `.aitask-scripts/lib/agent_freeze.py`

On drop's `must_kill` path, with `keep = None` before the `try` and
`finally: frozen_ops.keepalive_stop(keep)`:

```python
_drop_fail_at("kill")
keep, why = _drop_keepalive(record_id, nonce)
if why:
    _release()
    return f"DROP_FAILED:{record_id}|keepalive:{why}"
frozen_ops.pause_at("drop_keepalive_held")
occ = frozen_ops.window_occupancy(pane_id)
whole = occ is not None and occ[0] == 0      # None downgrades to kill-pane, as today
verdict, why = frozen_ops.kill_if_stamped(
    pane_id, option=FROZEN_OPTION, expect=record_id, window=whole,
    window_id=(occ[1] if whole else None),
    window_panes=(occ[2] if whole else None))
```

- `_drop_keepalive` returns `(None, "")` under `keepalive_disabled()`.
  Otherwise it calls `keepalive_start(..., verb="drop")` and maps a
  `KeepaliveError` to `(None, exc.why)`. Nothing is killed before the
  keepalive is verified.
- `kill_if_stamped` already has a `pause_at("kill_dispatch")` seam between the
  read and the dispatch, which the moved-viewer and split cases use.
- **Strict verification on both kill paths.** Drop now applies close's rule:

  ```python
  after, facts = frozen_ops.probe_pane_strict(pane_id)
  if not (verdict == "gone" and after == "gone"):
      why = ("unverified" if after == "unknown"
             else f"pane not verified gone({why or after})")
      _release()
      return f"DROP_FAILED:{record_id}|kill:{why}"
  ```

  This replaces the current `verdict != "gone"` check. Only then do the
  helper sweep and the store write run. The stop sits in `finally`, so it is
  the last action on every path, after the store write.
- The `kill-pane` path (`others > 0` or `None`) is unchanged: it removes only
  the stamped viewer.
- Docstring, in THE ORDER IS THE DESIGN list: add step 1b "keepalive",
  including why it is unconditional and why it precedes the read. Replace the
  "accepted residual" paragraph: the count, the window id and the pane count
  now come from one read and bind the dispatch, and the remaining residual is
  the simultaneous join-and-leave.
- `close` is unchanged. Its snapshot-based keepalive has the same exposure
  to overlapping operations: two concurrent closes, or a close beside a drop.
  That code belongs to t2462's close engine, so Step 8b offers it as an
  upstream-defect follow-up.
- Update the `.aitask-scripts/aitask_frozen.sh` header comment and the
  `tmux_exec.session_bounce_hook` docstring to mention drop's `_ait_drop_*`
  keepalive.

### 5. Strict record read — `.aitask-scripts/lib/agent_sessions.py`

- `_parse`: `except (ValueError, RecursionError)` around `json.loads`. It
  raises `MalformedSessionsError`.
- `_parse`, at the `root` field's validation boundary: canonicalize right
  after `_need_str(entry, "root", …)` inside `try: os.path.realpath(root)`.
  `except ValueError` (which covers `UnicodeEncodeError` from a lone
  surrogate and the "embedded null byte" error) raises
  `MalformedSessionsError(f"bad 'root' in entry …")`. The record then uses
  the canonical value.
- `load()`: map `UnicodeDecodeError` from `read_text` to
  `MalformedSessionsError`. That way `load_safe` (the TUI refresh path) never
  raises on invalid bytes or deep nesting either.
- New `read_record_strict(record_id, path=None) -> tuple[bool, SessionRecord | None]`,
  which never raises:
  - `read_bytes()` raises `OSError` (a missing file included) → `(False, None)`.
  - A blank file → `(False, None)`.
  - `.decode("utf-8")` raises `UnicodeDecodeError`, or `_parse` raises
    `MalformedSessionsError` → `(False, None)`.
  - Otherwise → `(True, sf.by_id(record_id))`.

  A store that held the polled record cannot legitimately become missing or
  zero-byte, because `dump` is an atomic replace.
- `drop_verdict(..., readable: bool = True)`, checked first. While the store
  is unreadable, the drop is not done. At `ceiling` the verdict is
  `(True, "drop outcome unknown — sessions store unreadable", True)`.

### 6. Both poll sites read strictly

- `frozenagent/frozenagent_app.py::_poll_drop`:
  - `readable, rec = agent_sessions.read_record_strict(rid, self._view.path)`;
  - `gone = readable and rec is None`;
  - pass `readable=readable`;
  - keep `self._view.invalidate()` for the list reload.
- `monitor/monitor_shared.py::_poll_frozen_outcome`: drop the local
  `SessionsView`. Each tick calls `agent_sessions.read_record_strict(record_id)`
  and passes `readable`.

## Tests

### `tests/test_agent_frozen_ops.py`

- `window_occupancy` returns `(others, id, count)`. It returns `None` on
  rc≠0, a malformed or mixed window field, or a missing target.
- `other_real_agents`' listing is unchanged.
- `kill_if_stamped(window_panes=…)` builds the three-way condition, raises
  without `window_id`, and names `window-changed`.
- `keepalive_start(verb="drop")` names the session `_ait_drop_…`, and a bad
  verb raises.

### `tests/lib/frozen_window_fake.py`

- Add `_v_kill_window`: kill every member of the target pane's window, then
  collapse.
- `_holds` already handles nested `&&`; `all_of`'s output is checked against
  it.

### `tests/test_agent_freeze.py`

- **Scripted fake:**
  - `_field` synthesizes `window_id` and `window_panes` per `window_name`,
    and `_cond_holds` already recurses.
  - `_display` answers a gone pane with the measured tmux shape: rc 0, empty
    pane-scoped fields, and `#{pid}` still expanded. That is what
    `WindowTmux` does, and what the strict probe needs to see "gone". Any
    existing test that depended on rc 1 for a gone pane is re-examined
    individually.
- **Keepalive recorder for scripted-fake drop tests:** patch
  `keepalive_start` / `keepalive_stop` in one place. The recorder logs and
  returns a sentinel, and a comment there points at `DropKeepaliveTests`.
- **Pinned assertions, updated deliberately:**
  - `test_the_kill_is_one_stamp_conditional_dispatch`: the window kill's
    condition is now the `all_of` triple.
  - The step-order test: keepalive start comes before the sibling count and
    stop after `store drop`, and the listing is now `window_occupancy`'s.
- **New `DropKeepaliveTests` on `WindowTmux`** (mechanism, not failure; see
  Context):
  - (a) A last-window drop returns `DROPPED:`. The order is
    `queue new-session` < `list-panes -t` (occupancy) < `if-shell kill-window`
    < `store drop`, the keepalive stop is the last tmux action, and the
    server is gone afterwards.
  - (b) With an unrelated pane elsewhere, the keepalive is still held
    (unconditional).
  - (c) Under `AITASKS_CLOSE_NO_KEEPALIVE=1`, no `new-session` is issued.
  - (d) A failed keepalive setup returns `DROP_FAILED:…|keepalive:…`. No list
    or kill is dispatched, and the viewer and record are kept.
  - (e) **Moved viewer:** `before_dispatch` moves the viewer into a window
    with a live agent. The result is `DROP_FAILED`. The destination agent,
    the record and the capture survive, and a retry drops it.
  - (e2) **Same-window split:** `before_dispatch` adds a live pane to the
    counted window. The result is `DROP_FAILED:…|kill:…window-changed…`. The
    window, the new pane and the viewer survive, and the record is kept. A
    retry recounts, uses `kill-pane`, and the new pane survives.
  - (e3) **Declined kill, then a failed readback:** `before_dispatch` splits
    a pane into the counted window, so the guard declines. It also sets
    `display_override[VIEWER] = (1, "")`, so both the lenient after-read and
    the strict probe fail. The lenient read says "gone", and the result is
    still `DROP_FAILED:…|kill:unverified`. The viewer, the record and the
    capture all survive, and no `store drop` is issued. The same holds for a
    malformed readback (`(0, "garbage\n")`).
  - (e4) **kill-pane path, failed readback:** with another real agent in the
    window, an injected rc 1 on the readback gives `DROP_FAILED` and the
    record is kept.
  - (f) **Overlap:** two records whose viewers are the server's only two
    windows. Drop B runs to completion inside A's `drop_keepalive_held`
    pause, then A resumes. Both return `DROPPED:`, each held its own
    keepalive across its own kill and write, and the server is alive until
    the second stop.

### `tests/test_frozen_restore_verdict.py`

- With `readable=False`, `drop_verdict` waits before the ceiling and reports
  "unknown" with a warning at it, never "dropped".
- `read_record_strict` cases: present, absent, missing file, blank file,
  malformed JSON, invalid UTF-8 bytes, **deeply nested JSON**
  (`"[" * 100000`), and **valid JSON with an invalid `root`**: a
  `"\u0000"` escape and a lone `"\ud800"` surrogate. Each is unreadable where
  expected and never raises. `load_safe` returns an empty store for the last
  four instead of raising, and `load` raises `MalformedSessionsError` for
  them.

### UI poll tests

- `tests/test_frozenagent_app.py` and
  `tests/test_frozenagent_restore_poll_characterization.py`: a poll over a
  malformed store and over an invalid-bytes store stays pending. Before the
  fix it reported "dropped". Any case that relied on a missing store meaning
  "dropped" is updated deliberately.
- `tests/test_monitor_markup_literal_sinks.py::_verdict_toast`: patch
  `read_record_strict` instead of `SessionsView`. Add a monitor-side
  unreadable-store tick: no exception and no "dropped" toast.

### Live: `tests/test_frozen_close_live.sh` (header "Cases" updated)

Helpers:

- `strict_state <id>` runs a short Python snippet over
  `agent_sessions.read_record_strict` and prints `absent`, `present` or
  `unreadable`.
- `record_dropped <id>` asserts `strict_state` = `absent` **and** that a
  `SENTINEL` record, seeded once and never touched, is `present`.
- `job <pidfile> <env…> <args…>` sends
  `tm run-shell -b "sh -c 'echo \$\$ > <pidfile>; exec env … $FROZEN_SH drop …'"`.
  The script execs, so the pid is the coordinator's.

Cases:

- **10** — Drop in the server's last window. Use a fresh record,
  `last_window_server`, and the viewer's exact detached `drop <id>`
  (`--skip-harvest` only if the fixture's harvest cannot run, with a comment
  saying so). Assert that the server exited, `record_dropped`, and
  (secondary) that the capture dir is gone.
- **10 control** — The same, with `AITASKS_CLOSE_NO_KEEPALIVE=1`. Assert the
  actual teardown outcome: `strict_state` = `present` with `pane_id` set to
  the viewer, and `q.out` has no `DROPPED:` line. This is deterministic now:
  if the job outlives the server, its strict probe answers `unknown` and the
  drop fails closed. If the job dies, it never writes. Either way, nothing is
  deleted.
- **10b** — Moved viewer, using a `job` paused at `kill_dispatch`. While it is
  paused, `join-pane` the viewer into a window holding a `sleep` pane, then
  `kill -CONT`. Expect `DROP_FAILED`. The destination pane is alive, the
  record is `present`, and a later drop succeeds.
- **10b′** — Same-window split, paused at `kill_dispatch`. Split a `sleep`
  pane into the viewer's window, then resume. Expect `DROP_FAILED` with
  `window-changed`. The window and the new pane are alive and the record is
  `present`. A retry drops it and the new pane survives.
- **10c** — Overlapping drops. Two viewers are the server's only two windows.
  Start two `job`s, each paused at `drop_keepalive_held` (found by pidfile,
  then `wait_stopped`). Resume A and wait until its record is `absent`, then
  resume B. Both records end `record_dropped` and the server exits.
  **Control** under `AITASKS_CLOSE_NO_KEEPALIVE=1`, same jobs and order:
  assert B's teardown outcome: B is `present` and its output has no
  `DROPPED:` line. This is deterministic for the same reason as case 10's
  control.

### Post-phase (risk mitigations)

- **live_drop_regression_sweep**: after the unit and close-live suites pass,
  run the other live suites that drive a real `drop`. Confirm that every one
  passes, that no drop newly fails with `keepalive:` or `window-changed`, and
  that no `_ait_drop_*` session is left behind.
  ```bash
  bash tests/test_frozen_reopen_live.sh
  bash tests/test_frozen_agents_acceptance.sh
  bash tests/test_scratchpad_spawn_live.sh
  ```

## Verification

```bash
python3 -m pytest tests/test_agent_frozen_ops.py tests/test_agent_freeze.py \
  tests/test_frozen_restore_verdict.py tests/test_frozenagent_app.py \
  tests/test_frozenagent_restore_poll_characterization.py \
  tests/test_monitor_markup_literal_sinks.py -q
bash tests/test_frozen_close_live.sh
shellcheck .aitask-scripts/aitask_frozen.sh
```

Then run the post-phase sweep above. Step 9 (Post-Implementation) handles
archival and the merge per the shared workflow. At Step 8b, offer the
close-engine follow-up for overlapping operations: the same exposure, in code
owned by t2462's close.

## Risk

### Code-health risk: medium
- `drop_record` is load-bearing: it deletes the only copy of a session's output. Every killing drop now depends on a keepalive setup (about 6 extra tmux calls and a transient `_ait_drop_*` session), and the window kill carries a stricter guard. A failing `new-session` or a changed window now fails a drop that used to proceed, though fail-closed: nothing is killed, and a retry recounts · severity: low (residual — addressed by inline post-phase live_drop_regression_sweep) · → mitigation: inline post-phase live_drop_regression_sweep
- The scripted-fake drop tests get a keepalive recorder patch and updated pinned argv, which could mask the real keepalive path in those tests · severity: low (residual — addressed by inline post-phase live_drop_regression_sweep) · → mitigation: inline post-phase live_drop_regression_sweep
- The transient keepalive session is briefly visible to session enumerations (switcher, monitor lists) during every killing drop, not only last-window ones · severity: low · → mitigation: none (its cwd is `/` with no project, it lasts under a second, and the bounce hook already handles a client landing on it)

- The scripted fake's gone-pane `display-message` changes from rc 1 to the measured rc-0/empty shape, which can shift what older lenient-reader tests exercise · severity: low · → mitigation: none (each affected test is re-examined individually; `WindowTmux` already uses the measured shape)

### Goal-achievement risk: low
- None identified.

### Planned mitigations
- timing: post-phase | name: live_drop_regression_sweep | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: code-health (stricter drop path; masked fixture path) | desc: run the reopen, acceptance and scratchpad live suites that drive a real drop
