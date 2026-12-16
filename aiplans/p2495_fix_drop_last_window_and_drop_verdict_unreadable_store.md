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
   survives with a stale location. `close` fixed the same problem with a
   short-lived keepalive session.
2. **An unreadable store reads as "dropped".** `frozenagent_app._poll_drop`
   and `monitor_shared._poll_frozen_outcome` read through `SessionsView`
   (`load_safe`). That turns an unreadable store into an empty one, so
   `drop_verdict(None, …)` reports a drop that never happened.

**Revised after t2528 landed (79a50a3ca).** The first version of this plan
was approved before t2528 committed its *instance-bound* drop
(`_drop_record_bound`). That drop already:

- uses a **pane-only** kill (`kill_standin_acked`) and never `kill-window`;
- lets the window close with its last pane, while a minimonitor left alone
  closes itself (`MiniMonitorApp._check_auto_close`);
- holds close's keepalive (`_close_keepalive(..., include_target=True)`)
  across the kill.

t2528's reason for pane-only is the same race the earlier plan patched: a
pane joined between the sibling count and the dispatch dies with the window
(reproduced on tmux 3.8a). The revised plan therefore applies t2528's rule to
the **bare** drop and drops the earlier design (one occupancy read, a
`window_id` + `window_panes` guard on `kill-window`, `window-changed`
naming). That design kept a residual: a pane joining while another leaves at
the same instant. Pane-only has no such residual. The other review decisions
still hold:

- **One keepalive per killing drop, unconditionally, for both drop forms.**
  A whole-server "is this the last window?" snapshot (`keepalive_needed`)
  cannot see another drop running at the same time, because leases are per
  record. Take two drops on the server's last two windows: each snapshot
  sees the other's window, both skip the keepalive, and the second kill shuts
  tmux down. t2528's bound drop has this gap today. Both forms now take
  their own keepalive before the kill and stop it after their store write.
- **Positive absence evidence before the store write.**
  `kill_if_stamped`'s lenient after-read maps rc≠0 or malformed output to
  "gone". The bare drop confirms its kill with `probe_pane_strict`, as close
  does, so a failed readback, or a server that vanished under the
  coordinator, fails closed with everything kept. That also makes the
  no-keepalive controls deterministic. The bound drop already has this
  evidence through `kill_standin_acked`.
- **Strict reads never raise.** They treat these as unreadable: a decode
  error, parser recursion, and an invalid stored `root` (an escaped NUL, or a
  lone surrogate reaching `os.path.realpath`).
- **Evidence.** A drop is proven by a *strict* store read: readable, the id
  absent, and a sentinel record still present. The live controls run the
  real `run-shell -b` job and assert the outcome: the record is present and
  there is no `DROPPED:` line.

## Implementation

### 1. `keepalive_start` takes the verb — `.aitask-scripts/lib/agent_frozen_ops.py`

- `keepalive_start(record_id, nonce, *, verb="close")`. The verb is
  `"close"` or `"drop"`, otherwise `KeepaliveError("setup:verb")`. The
  session is named `_ait_<verb>_<rid>_<nonce8>`. With the default verb the
  name stays `_ait_close_…`, so close and its tests are unchanged.
- The section comment changes "close" to "close and drop". The test-only
  `AITASKS_CLOSE_NO_KEEPALIVE` / `AITASKS_CLOSE_KEEPALIVE_SECS` keep their
  names; their docstrings say they cover drop too.
- `kill_if_stamped` is **not** changed. The bare drop uses its existing
  `kill-pane` form.

### 2. drop: one keepalive helper, pane-only bare kill — `.aitask-scripts/lib/agent_freeze.py`

- New `_drop_keepalive(record_id, nonce) -> (Keepalive | None, why)`:
  - returns `(None, "")` under `keepalive_disabled()`;
  - otherwise calls `keepalive_start(..., verb="drop")`;
  - maps a `KeepaliveError` to `(None, exc.why)`.

  It never calls `keepalive_needed` (see Context).
- **Bare `drop_record`, `must_kill` path**, with `keep = None` before the
  `try` and `finally: frozen_ops.keepalive_stop(keep)`:

  ```python
  _drop_fail_at("kill")
  keep, why = _drop_keepalive(record_id, nonce)
  if why:
      _release()
      return f"DROP_FAILED:{record_id}|keepalive:{why}"
  frozen_ops.pause_at("drop_keepalive_held")
  verdict, why = frozen_ops.kill_if_stamped(
      pane_id, option=FROZEN_OPTION, expect=record_id)      # pane only
  _drop_fail_at("verify")
  after, _facts = frozen_ops.probe_pane_strict(pane_id)
  if not (verdict == "gone" and after == "gone"):
      why = ("unverified" if after == "unknown"
             else f"pane not verified gone ({why or after})")
      _release()
      return f"DROP_FAILED:{record_id}|kill:{why}"
  kill_bound_helpers(...)        # unchanged; then the store write, unchanged
  ```

  - The `other_real_agents` call and `window=` go away. `other_real_agents`
    stays, because close uses it.
  - A pane killed out of band before the dispatch is still `gone`/`gone`, so
    the store write proceeds, as it does today.
  - Docstring, in THE ORDER IS THE DESIGN: add step 1b "keepalive", and why
    it is unconditional. Replace the kill-window "accepted residual"
    paragraph with the pane-only rule and a pointer to `kill_standin_acked`'s
    reasoning. Add step 2a "strict verification".
- **Bound `_drop_record_bound`, step 4a:** replace
  `_close_keepalive(record_id, nonce, expect_pane, include_target=True)` with
  `_drop_keepalive(record_id, nonce)`, and reword its docstring to match.
  Nothing else in the bound path changes.
- `close` is unchanged. Its snapshot keepalive has the same overlap exposure
  (two concurrent closes, or a close beside a drop). That code belongs to
  t2462's close engine, so Step 8b offers it as an upstream-defect
  follow-up.
- Comments to update:
  - the `.aitask-scripts/aitask_frozen.sh` header (`_ait_close_*` →
    "`_ait_close_*` / `_ait_drop_*`");
  - the `tmux_exec.session_bounce_hook` docstring, which should mention
    drop's keepalive. `tmux_exec.py` has another session's uncommitted
    edits, so this is a docstring-only hunk, staged with `git add -p`.

### 3. Strict record read — `.aitask-scripts/lib/agent_sessions.py`

- `_parse`: `except (ValueError, RecursionError)` around `json.loads`, which
  raises `MalformedSessionsError`.
- `_parse`, at the `root` field: canonicalize right after `_need_str(entry,
  "root", …)` inside `try: os.path.realpath(root)`. `except ValueError`
  covers both `UnicodeEncodeError` and "embedded null byte", and raises
  `MalformedSessionsError("bad 'root' …")`. The record then uses the
  canonical value.
- `load()`: map `UnicodeDecodeError` from `read_text` to
  `MalformedSessionsError`, so `load_safe` never raises on these inputs.
- New `read_record_strict(record_id, path=None) -> tuple[bool, SessionRecord | None]`,
  which never raises:
  - a missing file or any `OSError` → `(False, None)`;
  - a blank file → `(False, None)`;
  - a decode error or a `MalformedSessionsError` → `(False, None)`;
  - otherwise → `(True, sf.by_id(record_id))`.

  `dump` is an atomic replace, so a store that held the record cannot
  legitimately become missing or blank.
- `drop_verdict(..., readable: bool = True)`, checked first. While the store
  is unreadable the drop is not done. At `ceiling` the verdict is
  `(True, "drop outcome unknown — sessions store unreadable", True)`.

### 4. Both poll sites read strictly

- `frozenagent/frozenagent_app.py::_poll_drop`:
  - `readable, rec = agent_sessions.read_record_strict(rid, self._view.path)`;
  - `gone = readable and rec is None`;
  - pass `readable=readable`;
  - keep `self._view.invalidate()` for the list reload.
- `monitor/monitor_shared.py::_poll_frozen_outcome`: drop the local
  `SessionsView`. Each tick calls `read_record_strict(record_id)` and passes
  `readable`.

### 5. Docs

- `website/content/docs/development/framework-session.md`, the `drop` row:
  today it says only the `--expect-*` form uses a pane kill. Say both forms
  retire the viewer with a pane kill, never a window kill. A window left
  holding only its minimonitor closes when that minimonitor does.
- Grep the frozenagent, minimonitor and monitor docs for any sentence saying
  a drop closes the window, and correct it the same way.
- Run `python3 website/check_links.py --build` (run it inside `website/`).

## Tests

### `tests/test_agent_frozen_ops.py`

- `keepalive_start(verb="drop")` names the session `_ait_drop_…`.
- A bad verb raises `KeepaliveError("setup:verb")`.
- The default name is still `_ait_close_…`.

### `tests/test_agent_freeze.py`

- **Scripted fake** (bare-drop tests around line 3200–4330):
  - `_display` answers a gone pane with the measured tmux shape: rc 0, empty
    pane-scoped fields, and `#{pid}` expanded. That is what `WindowTmux`
    does, and what the strict probe needs to read "gone". Every existing
    test that relied on rc 1 for a gone pane is re-examined individually.
  - Patch `keepalive_start` / `keepalive_stop` in one place with a recorder.
    A comment there points at `DropKeepaliveTests`.
- **Pinned bare-drop assertions, updated deliberately:**
  - The `kill-window` expectations, including
    `test_the_kill_is_one_stamp_conditional_dispatch` and the window-rule
    cases, become a `kill-pane` of the viewer plus the helper sweep. Each is
    reviewed against the new rule: the viewer's window keeps its non-viewer
    panes.
  - The step-order test: keepalive start < kill < strict probe <
    `store drop` < keepalive stop.
- **BoundDropTests:** with the keepalive now unconditional, every bound drop
  issues one `new-session`. Re-check the tests that assume a bystander means
  no keepalive, and the "bare drop is unchanged" block (~line 5160), which
  now pins the new bare behaviour.
- **New `DropKeepaliveTests` on `WindowTmux`:**
  - (a) A last-window bare drop returns `DROPPED:`. The order is
    `queue new-session` < `if-shell … kill-pane` < `store drop`, the
    keepalive stop is the last tmux action, and afterwards the server holds
    no panes.
  - (b) With an unrelated pane elsewhere, the keepalive is still held, for
    both the bare and the bound form.
  - (c) Under `AITASKS_CLOSE_NO_KEEPALIVE=1`, no `new-session` is issued.
  - (d) A failed keepalive setup returns `DROP_FAILED:…|keepalive:…`.
    Nothing is killed, and the viewer and the record are kept.
  - (e) Pane-only: a live pane split into the viewer's window before the
    dispatch survives, the record is dropped, and the minimonitor pane is
    not killed by drop. A viewer moved into a window with a live agent is
    killed alone, and that agent survives.
  - (e3) **Declined kill, then a failed readback:** `before_dispatch` clears
    the viewer's stamp so the guard declines, and `display_override[VIEWER]`
    fails the readback with `(1, "")` and with `(0, "garbage\n")`. The
    result is `DROP_FAILED:…|kill:unverified`. The viewer, the record and
    the capture survive, and no `store drop` is issued.
  - (f) **Overlap**, bare and bare: two records whose viewers are the
    server's only two windows. B runs to completion inside A's
    `drop_keepalive_held` pause. Both return `DROPPED:`, each held its own
    keepalive across its own kill and write, and the server lives until the
    second stop.

### `tests/test_frozen_restore_verdict.py`

- With `readable=False`, `drop_verdict` waits before the ceiling and reports
  "unknown" with a warning at it, never "dropped".
- `read_record_strict` cases: present, absent, missing file, blank file,
  malformed JSON, invalid UTF-8, `"[" * 100000`, and valid JSON whose `root`
  holds a `"\u0000"` escape or a lone `"\ud800"`. None raises. For the last
  four, `load_safe` returns an empty store and `load` raises
  `MalformedSessionsError`.

### UI poll tests

- `tests/test_frozenagent_app.py` (DropOutcomeTests) and
  `tests/test_frozenagent_restore_poll_characterization.py`: a poll over a
  malformed store and over an invalid-bytes store stays pending. Before the
  fix it reported "dropped".
- `tests/test_monitor_markup_literal_sinks.py::_verdict_toast`: patch
  `read_record_strict` instead of `SessionsView`. Add an unreadable-store
  tick that raises nothing and shows no "dropped" toast.
- Grep `tests/test_pick_frozen_drop.py` (t2528) for patches of
  `SessionsView` in `_poll_frozen_outcome`, and repoint them.

### Live: `tests/test_frozen_close_live.sh` (header "Cases" updated)

Helpers:

- `strict_state <id>` prints `absent`, `present` or `unreadable`, using
  `read_record_strict`.
- `record_dropped <id>` asserts `absent` **and** that a seeded,
  never-touched `SENTINEL` record is `present`.
- `job <pidfile> <env…> <args…>` runs
  `tm run-shell -b "sh -c 'echo \$\$ > <pidfile>; exec env … $FROZEN_SH drop …'"`.

Cases:

- **10** — Bare drop in the server's last window, through the viewer's exact
  detached `drop <id>`. Use `--skip-harvest` only if the fixture's harvest
  cannot run, with a comment saying so. Assert that the server exited,
  `record_dropped`, and that the capture dir is gone.
- **10 control** — The same under `AITASKS_CLOSE_NO_KEEPALIVE=1`. Assert:
  `present` with `pane_id` set to the viewer, and no `DROPPED:` in the job's
  output.
- **10b** — Split during the pause. A `job` pauses at `drop_keepalive_held`,
  a `sleep` pane is split into the viewer's window, then `kill -CONT`.
  Expect `DROPPED:`. The split pane is alive and `record_dropped` holds.
- **10c** — Overlapping drops. Two viewers are the server's only two
  windows, with two `job`s paused at `drop_keepalive_held`. Resume A and
  wait for `absent`, then resume B. Both are `record_dropped` and the server
  exits. **Control** under `NO_KEEPALIVE`: B is `present` and its output
  has no `DROPPED:`.

### Post-phase (risk mitigation)

- **live_drop_regression_sweep**: after the unit and close-live suites
  pass, run the other live suites that drive a real drop, the bound-drop one
  included. Confirm every one passes, that no drop newly fails with
  `keepalive:` or `kill:unverified`, and that no `_ait_drop_*` session is
  left behind.
  ```bash
  bash tests/test_frozen_bound_drop_live.sh
  bash tests/test_frozen_reopen_live.sh
  bash tests/test_frozen_agents_acceptance.sh
  bash tests/test_scratchpad_spawn_live.sh
  ```

## Verification

```bash
python3 -m pytest tests/test_agent_frozen_ops.py tests/test_agent_freeze.py \
  tests/test_frozen_restore_verdict.py tests/test_frozenagent_app.py \
  tests/test_frozenagent_restore_poll_characterization.py \
  tests/test_monitor_markup_literal_sinks.py tests/test_pick_frozen_drop.py -q
bash tests/test_frozen_close_live.sh
shellcheck .aitask-scripts/aitask_frozen.sh
(cd website && python3 check_links.py --build)
```

Then run the post-phase sweep above. Step 9 handles archival. At Step 8b,
offer the close-engine follow-up for the overlap exposure.

## Risk

### Code-health risk: medium
- `drop_record` deletes the only copy of a session's output. Every killing drop, bare and bound, now depends on a keepalive setup (about 6 tmux calls and a transient `_ait_drop_*` session), and the bare form's kill changes from `kill-window` to `kill-pane` plus a strict verification. A failing `new-session` or an unreadable readback now fails a drop that used to proceed. It fails closed: nothing is deleted, and a retry is safe · severity: low (residual — addressed by inline post-phase live_drop_regression_sweep) · → mitigation: inline post-phase live_drop_regression_sweep
- Many pinned bare-drop scripted-fake assertions change, from kill-window to kill-pane and to a gone-pane readback shape, which could hide an unintended behaviour change · severity: low (residual — addressed by inline post-phase live_drop_regression_sweep) · → mitigation: inline post-phase live_drop_regression_sweep
- User-visible: after a bare drop, the viewer's minimonitor closes itself one or two ticks later instead of vanishing with the window. This is the bound drop's existing behaviour · severity: low · → mitigation: none (documented in framework-session.md; same as t2528)
- The transient keepalive session is briefly visible to session enumerations during every killing drop · severity: low · → mitigation: none (its cwd is `/`, it lasts under a second, and the bounce hook covers a client landing on it)

### Goal-achievement risk: low
- None identified.

### Planned mitigations
- timing: post-phase | name: live_drop_regression_sweep | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: code-health (stricter drop path; rewritten fixture pins) | desc: run the bound-drop, reopen, acceptance and scratchpad live suites that drive a real drop

## Final Implementation Notes

- **Actual work done:** as the revised plan. drop has one unconditional
  `_drop_keepalive` (`keepalive_start(..., verb="drop")`, session
  `_ait_drop_<rid>_<nonce8>`), used by the bare and the bound form. The bare
  drop's kill is pane-only (`kill_if_stamped` without `window=`) and confirmed
  by `probe_pane_strict`, which gives `DROP_FAILED:<id>|kill:unverified` when
  the readback can't be trusted. The sessions parser maps `RecursionError` and
  an invalid `root` to `MalformedSessionsError`. `drop_verdict(status=...)`
  and both drop poll sites (viewer `_poll_drop`, monitors'
  `_poll_frozen_outcome`) read through `read_record_strict`. Docs updated:
  framework-session.md `drop` row and the frozenagent how-to.
- **Deviations from plan:**
  - Strict drop read: close's `read_record_strict` (t2462_2) keeps its
    contract, under which a missing or blank store is a readable empty
    store. Both drop pollers use a new drop-specific
    `read_drop_record_strict`, under which missing, blank, decode error and
    malformed are all `"unreadable"`. That is sound because `dump` always
    writes a full document and never removes the file.
    - A first version reused close's reader, so a store deleted or emptied
      after dispatch toasted "dropped". Review round 1 at Step 8 caught it.
    - Tests cover missing, blank and readable-empty stores through BOTH
      polling paths, on real files. A negative control (close's reader
      swapped back in) fails all 4 missing/blank tests.
    - `drop_verdict` takes `status=` (matching `close_verdict`).
    - The parser escapes (RecursionError, invalid `root`) are fixed in
      `_parse`, so `load`, `load_safe` and every strict reader benefit.
  - `pane_facts` (agent_frozen_ops.py): a gone pane now returns `{}` as its
    docstring promises. Real tmux (measured, 3.8a) answers a gone target with
    rc 0 and empty fields, not rc 1. Making the scripted fake faithful exposed
    that `freeze_pane("%404")` reached `upsert` with empty facts.
  - The scripted fake's gone-pane `display-message` now returns the measured
    shape. One freeze test exposed the bug above; nothing else depended on
    rc 1.
  - The unreadable-store case for the viewer lives in
    `test_frozenagent_restore_poll_characterization.py` (Textual-free
    `_poll_drop`), not duplicated in the mounted-app suite. The monitor side
    is in `test_pick_frozen_drop.py::DropOutcomePollTests`.
  - Overlap pre-fix control in the unit suite: close's snapshot keepalive
    swapped in for `_drop_keepalive` loses the second drop.
- **Issues encountered:**
  - `test_frozenagent_app.py::QuitClosesStandinTests::test_a_refused_close_settles_through_the_scheduled_timer`
    failed once in a combined run at load average 12–21. It passed 3/3 in
    isolation and the whole file passed on rerun. It is a close-path timer
    test, which this change does not touch.
  - `test_frozen_agents_acceptance.sh` and `test_scratchpad_spawn_live.sh`
    refuse to run inside tmux or while `-L ait` is alive (raw `pane-died`
    hook). Both were run in a clean environment that satisfies the guard: an
    unprivileged private mount namespace (`unshare -rm`) with a fresh tmpfs
    `/tmp`, and `TMUX`/`TMUX_PANE` unset. No host socket is reachable there,
    even by raw `tmux`.
    - `test_scratchpad_spawn_live.sh`: ALL TESTS PASSED.
    - `test_frozen_agents_acceptance.sh`: drop cases 10a/10b pass. Each run
      had 5–7 failures (152–155/159–160 passed), all in freeze/restore
      pause-seam probes found via `pgrep` (B, 6a, 7, 8; the set varies per
      run), probe C1's `stat` permission parse (deterministic in the
      namespace), and the 180 s budget (186–203 s at load average 12–45).
    - The same classes fail on an unchanged `HEAD` export in the same
      namespace (154/159, probe B, C1×2, 7, 8), so they are environmental,
      not t2495 regressions.
    - **Gap explicitly accepted by the user at Step 8 review round 2.** No
      fully green acceptance run is possible on this machine. Probe C1 is
      broken on every GNU/Linux box: BSD `stat -f '%OLp'` comes first, GNU
      stat prints filesystem info and exits 1, and the `||` fallback appends
      `600` (reproduced outside the namespace; present since t1705_8). The
      pause-seam probes and the time budget need an idle box. Follow-up:
      t2555 (probe C1).
- **Key decisions:** pane-only kill for the bare drop (t2528's rule) instead
  of the earlier `window_id` + `window_panes`-guarded `kill-window`. This
  removes the join-race class entirely. The keepalive is unconditional, because
  snapshot-based keepalives miss overlapping operations.
- **Upstream defects identified:**
  - `.aitask-scripts/lib/agent_freeze.py:_close_keepalive` — close's
    snapshot-based keepalive (`keepalive_needed`) misses overlapping
    operations. Two concurrent closes, or a close beside a drop, on the
    server's last windows each see the other's window and skip the keepalive,
    so the later one's store write can die with the server.
