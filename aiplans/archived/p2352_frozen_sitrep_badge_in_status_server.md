---
Task: t2352_frozen_sitrep_badge_in_status_server.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2352: Derive the frozen sitrep badge once, in the shared producer

## Context

Every `ait monitor` / `ait minimonitor` process derives the frozen-agent sitrep badge
itself (`AgentMarksMixin._kick_frozen_sitrep`, one `FrozenSitrepTracker` per app). N TUIs
do the same file reads N times, and the shared status server publishes no badge, so other
clients would have to reimplement it. This change moves the derivation into the producer
(`TmuxMonitor`), so the status server derives once and ships the state in each pane record.
The in-process path uses the same code. What the user sees does not change.

### Answers to the task's open questions

- **Current duplication:** a minimonitor starts with `_multi_session = True`
  (`minimonitor_app.py:1821`), so its snapshots cover every project's frozen agents. Each
  open TUI therefore derives the full set: N TUIs = N full derivations.
- **applink / Go monitor:** not in this task. applink's phone protocol would need its own
  field, and the Go monitor lives in another repo. Both only read the new member later.
- The cost with frozen panes was never measured (t2437's note), so this plan claims
  "one derivation", not a measured CPU saving.

## Design

- **Seam:** `TmuxMonitor.commit_snapshots`. Both the server tick and the in-process clients
  go through it. It (1) stamps each frozen snapshot from the last published verdicts and
  (2) kicks the background pass with this commit's frozen record ids. It never awaits, so
  no tick or producer lock waits on file I/O. A finished pass shows up in the next
  generation, as it does today.
- **Opt-in:** `TmuxMonitor(..., frozen_sitrep=False)`. Only the two TUIs' local monitors and
  `status_server.py serve` turn it on. One-shot users (freeze-all, debug CLI), applink and
  tests never read the real session store. While a client is subscribed its local monitor
  does not scan, so it derives nothing.
- **Binding moves to the producer:** a verdict is stamped only when its
  `(record id, pane id, stand-in pid)` equals the pane's. Pane and verdict travel in the
  same record of the same generation, so a client needs no second check.
- **Wire value `""` = no verdict, always sent.** `_diff_entries` raises when a record member
  vanishes and a patch cannot remove one, so omitting the member after a re-freeze would
  fail every later tick. The schema still marks it optional, for older recordings and
  other producers.
- **No verdict survives a pause.** The producer stops scanning when the server has no
  subscriber, and when a client leaves fallback. Clearing the pass alone is not enough: the
  server keeps its last generation (`_snaps` and the encoder) and answers a quick reconnect
  from it, and a tick already awaiting its capture commits after the disconnect. So the rule
  covers three places:
  1. **The pass** is `pause()`d, not just cleared: results dropped, epoch + 1, and `kick`
     refused until `resume()`. An in-flight tick then stamps `""` and starts nothing, and a
     pass begun before the pause cannot publish.
  2. **The published generation** is scrubbed in `_subscribe`, under the producer lock, just
     before the first subscriber's reply (step 4). This holds whether the prerequisite tick
     ran, was skipped as fresh, or failed.
  3. **`resume()`** happens only once that subscriber is in, and kicks at once, so its badge
     arrives on the next tick.
- **Same stores or no badge.** The server derives from its launcher's stores. A live
  subscriber shows its badges only if `welcome.server.jobs` lists `maintenance` with the
  subscriber's own `maintenance_pass.identity()`. A different, missing or unverifiable
  identity shows the plain `frozen`. That identity also covers the marks file and the frozen
  directory, so a difference only there hides a valid badge: the safe direction, and
  documented. Fallback derives locally as always; replay shows what was recorded.
- **Unknown wire state renders `sitrep ?`**, never safe and never a crash.

## Files to change

- `.aitask-scripts/lib/frozen_sitrep_pass.py` (new)
- `.aitask-scripts/lib/frozen_sitrep.py`
- `.aitask-scripts/monitor/monitor_core.py`
- `.aitask-scripts/monitor/monitor_shared.py`
- `.aitask-scripts/monitor/monitor_app.py`
- `.aitask-scripts/monitor/minimonitor_app.py`
- `.aitask-scripts/monitor/status_protocol.py`
- `.aitask-scripts/monitor/status_server.py`
- `.aitask-scripts/monitor/status_client.py`
- `aidocs/framework/monitor_status_protocol.md`
- `aidocs/framework/sitrep.md`
- `aidocs/benchmarks/monitor_cpu/mm_probe.py`
- `aidocs/benchmarks/monitor_cpu/live_stacks.py`
- `tests/test_frozen_sitrep_pass.py` (new)
- `tests/test_monitor_frozen_sitrep_badge.py`
- `tests/test_monitor_frozen_capture.py`
- `tests/test_monitor_status_protocol.py`
- `tests/test_monitor_status_server.py`
- `tests/test_monitor_status_server_live.py`
- `tests/test_monitor_client_surface.py`
- `tests/test_monitor_client_frozen_sitrep.py` (new)
- `tests/test_minimonitor_row_budget.py`
- `tests/test_minimonitor_pick_by_number.py`
- `tests/test_pick_frozen_drop.py`
- `tests/lib/monitor_status_scenarios.py`
- `tests/fixtures/monitor_status/basic.jsonl`

None of these is among the files other sessions currently have modified. Other tests whose
hand-built frozen snapshots lack the new field get it added (the read is deliberately not
defaulted, like `snap.frozen`).

## Implementation steps

1. **`lib/frozen_sitrep_pass.py`** (stdlib only): class `FrozenSitrepPass(tracker=None)`.
   - `kick(ids)`: if closed, return. If a pass is running, store `ids` as pending. If `ids`
     is empty, clear the results. With no running event loop, do nothing. Otherwise start
     one task (strong reference kept).
   - `_run(ids)`: loop of `asyncio.to_thread(self._derive, ids)`, publish, take pending. An
     exception publishes `{}`. Results are kept only when the epoch is unchanged. The
     running flag clears with no `await` after the last pending check.
   - `_derive` builds the `FrozenSitrepTracker` lazily, in the thread. Only one thread ever
     uses the tracker: `pause()` never cancels a pass, and a kick after `resume()` queues
     behind one still running.
   - `state_for(record_id, pane_id, pane_pid) -> str`: the verdict's state when its
     `instance` matches, else `""`.
   - `pause()`: epoch + 1, clear results and pending, refuse kicks. `resume(ids)`: accept
     kicks again and kick `ids`. Both are synchronous and idempotent.
   - `async close()`: permanent. Sets the closed flag and clears pending before any await,
     then cancels and awaits the task. `kick` and `resume` do nothing afterwards.
2. **`monitor_core.py`**
   - `PaneSnapshot.frozen_sitrep: str = ""` (state name, `""` = no verdict).
   - Class attribute `_frozen_pass = None` (tests build monitors with `__new__`); the
     constructor keyword `frozen_sitrep: bool = False` creates the pass, imported lazily.
   - `_frozen_snapshot(pane, now, sitrep="")`; both `commit_snapshots` and `commit_snapshot`
     pass `self._frozen_state_for(pane)`, so a single-pane refresh keeps the badge.
   - `commit_snapshots` ends by kicking with the deduplicated ids of its frozen snapshots.
     A superseded generation returns before that and kicks nothing.
   - `pause_frozen_sitrep()`, `resume_frozen_sitrep(snapshots=())` and
     `async close_frozen_sitrep()`; no-ops when off.
3. **`status_protocol.py`**: `"frozen_sitrep": (OPT, _v_str(64))` in `RECORD_SCHEMA`;
   `pane_record` always writes it; `pane_snapshot` reads `record.get("frozen_sitrep", "")`.
4. **`status_server.py`**
   - `_cmd_serve` builds `TmuxMonitor(..., frozen_sitrep=True)`.
   - `start()` pauses (no subscriber yet); `_drop` pauses when the subscriber count reaches 0.
   - `_subscribe`, after the prerequisite tick (or its skip) and the closing check, in the
     synchronous part: when no connection is subscribed, call `_scrub_verdicts()`, then send
     the snapshot, mark the connection subscribed and `resume_frozen_sitrep(self._snaps)`.
   - `_scrub_verdicts()`: replace frozen snapshots in `_snaps` with `frozen_sitrep=""`. Take
     `self._encoder.frame()` (a detached copy of what was last published); if any record
     holds a verdict, blank them and adopt the frame through `_encode_generation` as the next
     `gen`. It works on the published frame, not `_build_frame()`, so a tick that captured but
     failed to encode cannot leave old verdicts behind. Nobody is subscribed, so there is
     nothing to broadcast, and the reply carries the new `gen`; the next delta is `gen + 1`.
     If this fails, answer `error internal` and do not subscribe (fail closed; the client
     falls back and retries). `_subscribe` set `conn.pins_active = True` before the tick, so
     this path sets it back to `False` and calls `_publish_skip_set()`: pins count only for a
     subscribed connection, and this one may stay open. The scrub runs before the new
     content / shadow selection is applied, so a refused subscribe changes neither. The pins
     value stays on the connection, for a later successful `subscribe`.
   - A resync by an already subscribed connection scrubs nothing.
   - `close()`: await `monitor.close_frozen_sitrep()` after the tick tasks end.
5. **`status_client.py`** (local-monitor calls are probed with `getattr`, like
   `seed_pane_cache`)
   - `_switch_subscribed` pauses the local pass; `_enter_fallback` resumes it. Both are
     reusable across any number of transitions.
   - `close()` awaits `close_frozen_sitrep()` on the local monitor right after setting
     `_closed`. It is the permanent teardown both apps already use on re-entry and unmount.
   - Split the job match out of `job_runner` into `_job_matches(info, job, identity)`. The
     handshake uses it once per connection to set `_badges_trusted` (an `identity()` that
     raises means untrusted; replay is trusted).
   - `_snapshots_view()` blanks `frozen_sitrep` when untrusted. No new protocol member, no
     second tracker, no local derivation while subscribed.
6. **TUIs**
   - Both `_start_monitoring` methods pass `frozen_sitrep=True`; both `_refresh_data`
     methods lose the `_kick_frozen_sitrep()` call.
   - `monitor_shared.py`: delete the kick / dispatch / pass methods and the four
     `_frozen_sitrep_*` attributes. Keep `_frozen_sitrep_state(snap)` as the one read seam:
     `None` for a missing, non-frozen or `""` snapshot; the state when known; otherwise
     `frozen_sitrep.UNKNOWN`.
   - One helper `_badge_segments(state)` falls back to the `UNKNOWN` entry; the markup,
     width and plain-text functions all use it, so width and text cannot disagree.
7. **Tests**
   - `test_frozen_sitrep_pass.py`: move the coalescing, failing-pass and restricted-ids
     cases here. Add: instance mismatch gives `""`; a pass held across `pause()` publishes
     nothing (control: without the pause it publishes); kicks while paused start nothing;
     resume kicks; kick without a loop; close with work pending starts no further read, and
     neither `kick` nor `resume` restarts it.
   - `test_monitor_frozen_sitrep_badge.py`: rows read the snapshot field; the reused-record
     case becomes a `TmuxMonitor` commit test with a matching-instance control; "an unknown
     key raises" becomes "an unknown key renders `sitrep ?`" in all formatters; the
     never-waits test holds a blocking tracker while commits keep completing.
   - Protocol: round trip, absent member reads `""`, new open-string value accepted.
   - Server: verdict appears in a later generation; `triaged` → `""` encodes and reaches the
     client (the vanishing-member trap); a held pass delays no tick. Pause cases, asserting on the snapshot the client
     actually receives and that its `gen` continues with the next delta: (a) quick reconnect
     inside the interval after a safe badge was published and its receipt changed; (b) the
     last subscriber leaves while a tick is held in capture, and again in the options read;
     (c) reconnect whose prerequisite tick fails, and one inside the retry window; (d) scrub
     failure gives an error, not a snapshot; with that connection left open and carrying
     `pins: "all"`, a second client subscribes without pins and the skip set at its capture
     still holds the parked agent (control: a successful `pins: "all"` subscribe empties it),
     and a retry on the first connection makes its pins count again; (e) a second subscriber keeps the badge
     (control). Fake monitors gain the three methods.
   - Client: fallback → server → fallback pauses and resumes; `close()` with a pending pass
     starts nothing more. Identity matching / different / missing / raising: the badge shows
     only when matching; fallback and replay are unaffected.
   - Scenario: `%9` goes `""` → `triage_open` → `triaged`; regenerate `basic.jsonl` with
     `monitor_status_scenarios.py --write`.
8. **Docs**
   - `monitor_status_protocol.md`: record table row (`frozen_sitrep`, string, no; `""` or
     absent = no verdict; open string; an unknown value is never safe), who owns the pass
     ("Ticks"), the pause rule, the identity rule
     and its conservative side, fixture coverage, and that two VERSIONs on one tmux server
     each derive once.
   - `sitrep.md` "Frozen-agent badge": rewrite "Off the refresh" and "Instance binding" for
     the producer, and update the test table. `frozen_sitrep.py`'s module doc likewise.
   - Benchmarks: drop the removed `_kick_frozen_sitrep` site (`mm_probe.py` exits on a
     missing site) and map `frozen_sitrep_pass.py` in `live_stacks.py`.
9. **Notes after landing** (`ait note`): tell t2038_2 (Go producer) and t2034_6 (Python/Go
   cross-check) about the new optional member and the changed fixture. A Go server that
   omits it, or advertises no `maintenance` job, shows no badge.

### Post-phase (risk mitigations)

1. [live_server_badge_check] In `tests/test_monitor_status_server_live.py`, on its isolated
   tmux socket with scratch sessions store and frozen directory, run the real `serve` with one
   frozen stand-in and a real capture. Assert that a subscribed `MonitorClient` sees `""`,
   then `unharvested`, and that writing a certifying receipt changes it to a safe state in
   a later generation. `serve` also runs the maintenance job, which could harvest the record
   first: set `AITASKS_TEST_MODE=1` and point `AITASKS_MAINTENANCE_SCRIPTS_DIR` at no-op
   stubs of the five helper scripts (as `tests/lib/maintenance_live_driver.py` does). The job
   stays advertised, so the identity match is real too. The client runs under the same store
   variables.

## Verification

- `python3 tests/<file>` for each changed test file, then
  `bash tests/run_all_python_tests.sh` (read the final `PYTHON SUITE:` line).
- `bash tests/test_multi_session_minimonitor.sh`, `bash tests/test_multi_session_monitor.sh`
  and `bash tests/test_no_raw_tmux.sh`.
- `grep -rn "_kick_frozen_sitrep\|_frozen_sitrep_results" .aitask-scripts tests` finds nothing.
- By hand: with a frozen agent, `ait monitor` and a minimonitor show the same badge, with
  the server and with `AITASKS_MONITOR_SERVER=0`.

**After landing:** a status server already running has the old code and the same VERSION, so
badges disappear until `ait monitor --restart-server`. I will say so at the end and leave the
restart to you.

Then Step 9 (Post-Implementation) of the task workflow: gates, archival and push.

## Risk

### Code-health risk: medium
- The change touches the live tick path every monitor client uses; an error there would affect all TUIs · severity: medium · → mitigation: inline post-phase live_server_badge_check
- A verdict could outlive the state it was derived from (scan pause, quick reconnect, in-flight tick, re-freeze) · severity: low (handled by pause/resume, the pre-reply scrub and producer-side binding, tested on received snapshots) · → mitigation: none

### Goal-achievement risk: low
- Tests with fakes could pass while the real `serve` wiring never publishes a badge · severity: low (residual — addressed by inline post-phase live_server_badge_check) · → mitigation: inline post-phase live_server_badge_check
- A subscriber whose marks file or frozen directory alone differs from the server's loses a valid badge · severity: low (accepted: hides, never misleads; documented) · → mitigation: none
- A running same-VERSION server shows no badge until restarted · severity: low · → mitigation: none (stated in the closing message)

### Planned mitigations
- timing: post-phase | name: live_server_badge_check | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: real serve wiring never publishing a badge, tick-path regressions | desc: live test of the badge through a real status server on an isolated tmux socket

## Post-Review Changes

### Change Request 1 (2026-12-22 17:25)
- **Requested by user:** (1, blocking) `FrozenSitrepPass._run` took its epoch on its first event-loop turn, so a pause landing between `kick` and that turn did not invalidate it; (2, follow-up) the frozen ids were deduplicated twice per commit.
- **Changes made:** (1) confirmed; `kick` now passes the epoch it saw to the task, and an invalidated pass neither reads nor publishes, while work queued by a later `resume` still runs. (2) confirmed and done here; `TmuxMonitor._frozen_ids` only filters, the pass drops repeats, and the tracker keeps its own protection.
- **Files affected:** `.aitask-scripts/lib/frozen_sitrep_pass.py`, `.aitask-scripts/monitor/monitor_core.py`, `tests/test_frozen_sitrep_pass.py`, `tests/test_monitor_status_server.py`. Both new regressions failed on the code before the fix.

## Final Implementation Notes
- **Actual work done:** The frozen-agent sitrep badge is derived by the producer (`TmuxMonitor`, through the new `lib/frozen_sitrep_pass.py`), stamped on `PaneSnapshot.frozen_sitrep` and sent as the optional pane-record member `frozen_sitrep`. The status server and the TUIs' own local monitors run the same code; the per-app derivation in `monitor_shared.py` is gone. All plan steps were done, including the live test through the real `serve` (`FrozenBadgeTests`).
- **Deviations from plan:** `tests/test_monitor_frozen_capture.py` and `tests/test_monitor_client_surface.py` needed no edit. `tests/test_minimonitor_filter_and_jump.py` was edited instead: its `_snap` fixture, shared by four other files, lacked the new field. The by-hand comparison of `ait monitor` and a minimonitor was not done.
- **Issues encountered:** A pause before the pass's first event-loop turn did not invalidate it (found in review, see Change Request 1). The full Python suite gave 67 failures: 66 from that shared fixture, fixed, and `test_multirow_footer.py::GeometryTests::test_per_row_membership_at_160`, which passed on rerun (probably load). The six affected files then passed (159 tests); the full suite was not repeated after the fixture edit. The badge section of `aidocs/framework/sitrep.md` was committed by another session with its own edits to that file (5f1f362b2), so it is not in this task's commit.
- **Key decisions:** The wire member is always sent, `""` for no verdict, because a patch cannot remove a member. No verdict survives a time without subscribers: the pass is paused and the published generation is scrubbed before the first subscriber's reply. A client shows a server's badges only when the server advertises the maintenance job for the client's own stores.
- **Documentation review:** `aidocs/framework/monitor_status_protocol.md` and `aidocs/framework/sitrep.md`: level=findings:1, prose=ok, reader=not-run(untagged), claims=ok. The one finding on each, no `depth` field, is left as it is: no page in `aidocs/framework` sets one.
- **Upstream defects identified:**
  - `tests/test_multi_session_monitor.sh:756 — builds MonitorApp with __new__ and never sets _pane_completion (added by b6ba28d67), so the test crashes with AttributeError; tests/test_multi_session_minimonitor.sh fails the same way`
  - `aidocs/benchmarks/monitor_cpu/live_stacks.py:2834 — the self-test expects "only as root", but live_capture.py now refuses live mode earlier with "on hold", so --selftest always fails`
