---
Task: t2449_stop_per_tick_tmux_forks_in_subscribed_minimonitor.md
Base branch: main
Output branch: main
---

# t2449 — Stop per-tick tmux forks in a subscribed minimonitor (5 → 3)

## Context

t2437 measured 5.00 `tmux` forks per tick per subscribed minimonitor (3 s tick):
own-window `list-panes -t $TMUX_PANE`, auto-close `list-panes -t <window>`, the
shadow lookup `list-panes -a` (maintenance worker, every tick, even with no
shadow), and two `show-options -sqv` (shared filter, shared key hints).
Upper-bound savings at 8 clients: shadow 1.2–1.4, each other fork 0.7–0.9.

**Premise correction (decided with the user).** The task assumes the stream's
`discovery` member covers the own-window query and auto-close. It does not:
discovery drops companion panes (`_is_companion_pane` → `continue` in
`TmuxMonitor`'s pane parse, `monitor_core.py` ~3530), so the minimonitor's
**own pane is never published**. A published listing cannot say which window
*this* pane is in (a `break-pane` of the minimonitor leaves discovery unchanged)
and cannot give auto-close the positive self-sighting it requires (t1446). Both
queries list the *same* window, so they merge into one per tick.

**Scope (user choice "3 forks → shadow + merge"):**
1. Shadow lookup served from the published `shadows` records when the stream's
   evidence is complete; a direct query otherwise.
2. Auto-close reuses the tick's own-window listing, with a fresh confirmation
   only on the tick that would exit.
3. The two option reads stay with t2421 — send it a note.

**Review rounds (three, all findings verified in code):** auto-close freshness
across the tick's awaits; review-loop arming between the lookup and the loop
service (service skipped, freshness writes discarded); phase stamp written to a
pane that may have been rebound; capture dropouts, duplicates and moved shadows
read as absence (fixed by publishing parse-time marker evidence, normalized at
the producer and including frozen stand-ins); recency tied to the
(followed, shadow) pair it was measured for; per-subscriber
CPU (per-generation cache; unrelated failures cost no fork). Each is addressed
below and has its own test.

Ordinary subscribed tick with no shadow, loop unarmed: 3 forks (own-window + 2
option reads). Extra forks only on: the exit tick (1 late confirmation), a tick
whose stream cannot prove the answer (a failing bound shadow, a failed session
enumeration, an older server: 1 direct lookup), and an armed loop (1 direct
lookup, as today).

## Implementation

### 1. Shadow verdict from the stream — `.aitask-scripts/monitor/status_client.py`

New public read method on `MonitorClient`, next to `get_shadow_snapshot` (~1096):

```python
def published_shadow(self, followed_pane_id: str, session: str):
    """The stream's answer to "which pane is this agent's shadow" (t2449):
    ``(verdict, snapshot)`` with verdict
      "unserved"   — no subscription is being served (fallback, connecting,
                     a replay that never subscribed): the stream says nothing;
      "incomplete" — the generation cannot prove the answer (see below);
      "present"    — evidence complete and a shadow record exists;
      "absent"     — evidence complete and no shadow record."""
```

**Binding evidence comes from discovery, not from captures.** Shadow records
exist only for successful captures, but discovery has already parsed every
shadow pane's `@aitask_shadow_target` (the shadow branch of `TmuxMonitor`'s pane
parse, `monitor_core.py` ~3490) whether its capture later fails or not. So the
server publishes the bindings:

- **Marker evidence is collected at the parse, before classification.**
  `_parse_list_panes` currently returns `(panes, shadows)`. It drops the marker
  of a frozen stand-in (frozen-first) and routes any non-blank marker to
  `shadows`. It now returns a third value, `markers: dict[pane_id, target]`,
  covering **every** parsed pane whose `parts[8]` passes the new shared
  `normalize_shadow_target(raw) -> str | None` (strip, then `_PANE_ID_RE`-style
  `%N`, else `None`). Frozen stand-ins are included, while scratchpads and the
  sitrep TUI are skipped as the parse already skips them. Normalization rule:
  the direct matcher (`match_shadow_pane_info`) compares the stripped marker
  with a `%N` followed id, so a malformed marker can never match there. Dropping
  malformed markers therefore keeps parity and keeps every published value
  valid for `_v_pane_id`, so one bad marker can never fail a frame. The four
  call sites (`monitor_core.py` ~3589, ~3622, ~3640, ~3662) and
  `discover_panes_with_shadows_async` thread it through.
- **Rejected rows make the evidence unproven.** `enumerated` records only the
  `list-panes` return code, and the parse silently skips a row whose field
  count is not in `_LIST_PANES_ARITIES` or whose numbers do not parse. A tab in
  a window name adds a column and drops the row, marker included, while the
  direct `shadow_query_args` listing (no window name) still sees the binding.
  So the parse also counts rejected rows, and the per-generation evidence
  carries `complete: bool` (no row rejected in any scanned session). It is
  published as `shadow_evidence.complete`, and `complete=False` → "incomplete"
  → direct. Blank lines are not rows. A window name with a tab is rare, so
  only that case pays a fork per tick.
  - Implementation check: does a malformed marker on a shadow whose capture
    **succeeds** already break today's frame (`shadows` keyed by that target
    under `_record_map`)? If so, route the shadow branch through the same
    `normalize_shadow_target` (malformed → not a shadow, as the direct matcher
    already reads it). Record the finding in the notes.
- `monitor_core.py`: `_record_discovery_facts(gen, panes, shadows, enumerated,
  markers, scanned)` stashes the markers and the **attempted** session set
  (`_target_sessions()` for this pass, which is what `enumerated` is a subset
  of) for the generation. `_publish_discovery_facts` promotes them with the
  rest (same generation guard). A new accessor `last_shadow_evidence() ->
  {"scanned": [...], "bindings": {pane: target}}` sits beside
  `last_discovered_panes()`; that method's tuple shape and its consumer
  (`monitor_shared` ~1952) stay unchanged.
- `status_protocol.py`: `discovery_member(..., shadow_evidence=None)` emits an
  **optional** `shadow_evidence` object in `discovery`:
  `{"scanned": [str], "complete": bool, "bindings": {pane_id: pane_id}}`. `DISCOVERY_SCHEMA`
  gains it as `OPT`, with its own `<!-- schema:object discovery.shadow_evidence -->`
  table. Unknown members are dropped by `_v_object`, so an older client
  ignores it; a newer client talking to an older server sees no member and
  treats the evidence as unproven. Update `aidocs/framework/monitor_status_protocol.md`
  (schema tables + member prose ~424) in the same commit; the schema/spec pin
  test must pass.
- `status_server.py` `_build_frame`: pass `monitor.last_shadow_evidence()`.
  The status-server test `FakeProducer` gets the accessor (default: no evidence).
- `MonitorClient.last_shadow_evidence()` follows the `last_discovered_panes`
  pattern (served → stream; fallback → local).

**Verdict**, computed once per applied generation (see cache below):
1. No `shadow_evidence` member (an older server), or `complete` is False (a
   rejected listing row) → "incomplete".
2. Some `scanned` session is missing from `discovery["enumerated"]` →
   "incomplete". This also covers a shadow moved into a scanned session whose
   enumeration failed.
3. No binding targets the followed pane → **"absent"**. Every scanned session
   was listed, and the bindings come from the parse, so they include shadows
   whose capture failed and frozen panes with a retained marker. No unrelated
   pane or capture failure affects this verdict.
4. Newest bound pane P (largest `%N`, the same rule as `match_shadow_pane_info`
   and `commit_snapshots`): if the shadow record for the followed pane has pane
   id P → "present" (record data). Otherwise → "incomplete" → direct. That
   covers P's capture failing, an older duplicate's record being published, a
   moved shadow failing capture, and **P being a frozen stand-in with a
   retained marker** (it has a pane record, not a shadow record, while the
   direct matcher still returns it, so the direct query keeps today's answer).

**Accepted limit (user decision):** a shadow moved by hand into a session that
no aitasks project maps to (never scanned) is invisible to the stream. Only the
unarmed per-tick reader path is affected (offer toast, stale banner, phase
stamp). Arming (`L`), `c` and the launch guards keep the server-wide direct
`list-panes -a`. `spawn_shadow` always places shadows in the followed agent's
session (`monitor_core.py` ~5145). This is documented in the client docstring
and `shadow_agent.md`.

**Computed once per applied generation, not per call.** The client resets
`_snap_cache` / `_shadow_cache` / `_record_index` whenever it applies a message.
A new `_shadow_evidence` cache is reset at the same site and built lazily on
first use: `(proven: bool, newest_by_target: dict[str, str])`, from the
`shadow_evidence` member and `enumerated` only, with no record copies. Each call is then
O(1): one lookup in that dict and one in `_shadows_view()`.

Not added to `READ_SURFACE_NAMES` (no fallback delegation; `TmuxMonitor` lacks
it). `tests/test_monitor_client_surface.py` is satisfied by `hasattr`.

### 2. Tick shadow lookup with a source tag — `.aitask-scripts/monitor/minimonitor_app.py`

New `async def _tick_shadow_lookup(self, snap) -> tuple[bool, str | None, str, int, str]`:
the `find_shadow_pane_info_async` tuple plus `source` (`"stream"` / `"direct"`).

- Stream path only when `isinstance(self._monitor, MonitorClient)` and the
  review loop is **not** armed (decision consumer keeps a fresh listing).
- `published_shadow(snap.pane.pane_id, snap.pane.session_name)`:
  `"present"` → `(True, pane_id, current_command, pane_pid, "stream")`;
  `"absent"` → `(True, None, "", 0, "stream")`;
  `"unserved"` / `"incomplete"` → direct.
- Direct: `find_shadow_pane_info_async(self._monitor, followed)` (module
  global, so existing test patches still apply) + `"direct"`.

`_maybe_offer_concerns`: use `_tick_shadow_lookup`. **Arming-gap guard: skip
the service, don't feed it.** A new helper `_stream_evidence_crossed_arming(source)`
returns `source == "stream" and self._review_loop.armed`. It is evaluated
**synchronously right before each `_service_review_loop` call** that passes a
lookup result (no-shadow branch and main branch). When True, the call is
**skipped entirely**. Calling the service with `shadow_ok=False` is not enough:
it would set `_loop_last_service_at` and advance `_loop_baseline` before it
pauses, which can use up the first work observation after arming. Skipped, the
arm-seeded baseline and the throttle clock stay as `arm()` left them, so the
next tick (armed, therefore a direct lookup) classifies the same output as work.
The reader half of the tick (banner, phase stamp, offer) still runs on the
stream result. The no-followed-agent branch is unchanged.

**Loop-consumed writes on a stream tick are gated the same way.**
`_update_shadow_freshness` writes `_shadow_read_recency` (read by the loop
through `_shadow_feedback_stale`, and by `arm()`'s `pending_work`) and latches
`_loop_stale_false_pending` after its await. A stream tick may have resolved an
old shadow A while `L` armed against a live shadow B during that await. Fix:
`_update_shadow_freshness(..., stream_sourced=False)`. After the await, if
`stream_sourced` and the loop is now armed, it **discards** the result (no
recency write, no latch) and resets `_shadow_freshness_tick = 0`, so the next
tick, which is armed and therefore direct, runs its freshness read whatever the
every-other-tick parity. Implementation step: audit every other write on the
stream-sourced tick path after its first await (`_refresh_shadow_stale_banner`,
`_record_banner_staleness`, `_shadow_feedback_phase`, offer de-dup) against the
fields `_service_review_loop` and `arm()` read. Gate any loop-consumed field
the same way, and list the audit result in Final Implementation Notes.

**Read recency is keyed to the pair it was measured for.** The discard above
only covers a read that completes *after* arming. A read for shadow A that
completes just *before* `L` arms against shadow B still sits in the unkeyed
`_shadow_read_recency`, and `arm(pending_work=(self._shadow_feedback_stale is
True))` would seed (or suppress) pending work from A. Fix:
- Every write of `_shadow_read_recency` also records its key, `(followed_pane,
  shadow_pane)`: `_update_shadow_freshness`, the concern-picker write
  (~7041), and the reset in the no-shadow branch (key `None`). Either the
  `ReadRecency` NamedTuple gets two trailing fields with defaults (check its
  constructors and `_UNKNOWN_RECENCY`), or a parallel `_shadow_read_recency_key`
  is assigned in the same statement; pick whichever keeps every write a single
  assignment.
- New `_recency_for(followed, shadow) -> ReadRecency`: the stored value when
  both ids are non-empty and the key matches, else `_UNKNOWN_RECENCY`. **A
  missing pair is unknown, never a dereference.** Callers pass
  `snap.pane.pane_id if snap is not None else None`, because
  `_maybe_offer_concerns` calls the service with `snap=None` when no followed
  snapshot exists, and that path must keep its existing pause/disarm behaviour
  (`agent_presence` decides it, as today).
- **Arm measures when it does not know.** `action_toggle_review_loop` reads
  `_recency_for(snap.pane.pane_id, shadow_pane)`. If `.stale is None` (no
  verdict for this exact pair: a cache miss, or a key belonging to another
  shadow), it awaits `compute_shadow_staleness(monitor, shadow_pane,
  snap.pane.pane_id, eps)` for the verified pair. **Immediately after the
  await, before storing anything**, it re-checks `ctrl.armed or ctrl.generation
  != armed_gen`, exactly like the existing post-await guard after
  `_resolve_shadow_agent_key`. If the lifecycle moved (for example a newer
  overlapping `L` armed first), it abandons silently and writes nothing, so it
  cannot overwrite the newer request's stored recency. Only a request that is
  still current stores the result keyed (only when not `None`) and sets
  `pending_work = (stale is True)`. Without this, `arm()` seeds the baseline
  with output already waiting for review, and a later `stale=True` would never
  set `work_seen` without a fresh WORK signal, so that output could wait
  indefinitely. Cost: one `get_pane_option`, only on an `L` press with no
  matching verdict.
- `_service_review_loop`'s `stale_input` reads `_recency_for(followed, shadow)`
  with the None-safe ids above.
- The `_loop_stale_false_pending` latch records the key it was set for, and
  the loop consumes it only for a matching pair (otherwise it is dropped).
  `arm()` already resets it.
- Display readers (`_shadow_feedback_stale` property, banner) keep their
  current behaviour. The banner passes through
  `_refresh_shadow_stale_banner(snap, shadow_pane, …)`, which also switches to
  `_recency_for`, so a banner never shows A's verdict beside B.

Action-time lookups stay direct and are not touched: arm (`L`), `c`, launch
guards.

### 3. Guarded phase stamp — `monitor_core.py` (+ both callers)

The write becomes conditional on the binding **at dispatch time**, using the
codebase's existing guarded-write shape (`helper_panes.kill_bound_helpers`,
`agent_reopen`):

```python
def _shadow_phase_stamp_args(shadow_pane, followed_pane, line):
    return ["if-shell", "-F", "-t", shadow_pane,
            f"#{{==:#{{{SHADOW_TARGET_OPTION}}},{followed_pane}}}",
            f"set-option -p -t {shadow_pane} {SHADOW_PHASE_OPTION} {tmux_quote(line)}"]
```

- `refresh_shadow_phase_stamp(monitor, shadow_pane, followed_pane, signal)` and
  its async sibling take `followed_pane`. An empty followed pane means no write.
- Callers: `spawn_shadow` (has `followed_pane`); minimonitor
  `_restamp_shadow_phase(shadow_pane, snap)` passes `snap.pane.pane_id`; full
  monitor `monitor_app.py` ~2048 queues `(shadow_pane_id,
  shadow_snap.pane.shadow_target, signal)` and the flush at ~1256 passes all
  three. This also closes the same exposure the full monitor already has.
- `tmux_quote` moves from `lib/agent_frozen_ops.py` to `lib/tmux_exec.py` (the
  gateway owns the tmux grammar). `agent_frozen_ops` imports it from there and
  keeps it as a name, so its call sites do not change. monitor_core already
  imports `tmux_exec`, and importing `agent_frozen_ops` would be circular.
- **Byte-exact spike first (before wiring):** on an isolated tmux server
  (private `-L` socket via the gateway), dispatch the guarded write with a
  line containing `' " $ \ ; # #{pane_id} ~ , } |` and multibyte text, and
  read it back with `show-options -pqv`. If tmux expands `#`/formats in the
  if-shell branch, escape `#` as `##` in a wrapper (`_tmux_cmd_value`) and
  re-probe. Record the probe table in Final Implementation Notes. Keep the
  probe as a live test (below).
- Contract unchanged otherwise: best-effort and never fatal. `if-shell` answers
  0 whether or not the branch fired, so the return value only means
  "dispatched".

### 4. Auto-close from the tick's listing + late confirmation — `minimonitor_app.py`

`_check_auto_close` (~2543) stays `async`, and its gates are unchanged:

```python
if self._monitor is None or self._own_window_id is None:
    return
own_pane = os.environ.get("TMUX_PANE")
members = self._own_members(confirmed_only=True)   # THIS tick's validated listing
if not own_pane or members is None or own_pane not in members or members - {own_pane}:
    self._empty_window_streak = 0
    return
if self._empty_window_streak + 1 >= AUTO_CLOSE_CONFIRMATIONS:
    # Would exit: the tick's listing predates the awaited scan/capture, so a
    # sibling may have joined since. Re-observe now, after those awaits.
    if not await self._late_solitude_confirmed(own_pane):
        self._empty_window_streak = 0
        return
self._empty_window_streak += 1
if self._empty_window_streak >= AUTO_CLOSE_CONFIRMATIONS:
    self.exit()
```

`_late_solitude_confirmed(own_pane)`: one `list-panes -t own_pane -F
OWN_WINDOW_LISTING_FORMAT` (timeout 2) through `self._monitor.tmux_run_async`,
parsed by `parse_own_window_listing`. It returns True only when the listing is
valid, its window id equals `self._own_window_id`, and its members are exactly
`{own_pane}`. It mutates no state; a failure or a timeout means False.
Docstring: the t1446 rule now has two halves (the tick listing for the streak,
a late listing to exit). The exit tick is the only one that pays a fork for it.

`TmuxMonitor.discover_window_panes[_async]` stay (gateway names, layer-1
contract tests); the minimonitor no longer calls them.

### 5. Docs

- `aidocs/framework/tui_conventions.md` ~997–1010 (auto-close route 2): tick
  listing + late confirmation. Drop the stale line numbers in that passage.
- `aidocs/framework/shadow_agent.md` (~1584, per-tick restamp/lookup): the
  subscribed tick lookup reads the stream verdict, with a direct query when the
  stream is unserved or incomplete, or the loop is armed. Stream-sourced
  evidence never reaches an armed loop. The phase stamp is binding-guarded at
  dispatch time.
- `aidocs/framework/sitrep.md:1297`: confirm the wording still holds.

### 6. Note to t2421

`./ait note 2421 --from 2449 --file -`: shadow + auto-close landed. The
filter/key-hint reads are untouched and are 2 of the 3 remaining forks. The
own pane is not in discovery, so a published-member design must not assume it.

## Tests

- `tests/test_minimonitor_auto_close_guard.py` (layer 2/3 rewritten onto the
  own-window listing; docstring and negative-control table updated):
  - real `_update_own_window_info` + `_check_auto_close` with a scripted
    `tmux_run_async`: rc failure, malformed/truncated row, no own pane, sibling,
    no `$TMUX_PANE`, unverifiable tick resets streak, constant wiring;
  - **late confirmation**: tick listings alone but the late listing shows a
    sibling, so there is no exit and the streak resets; a late listing that
    fails also means no exit; a late listing from another window id means no
    exit; alone in both means exit on the 2nd tick;
  - **sibling arrives during the awaited capture** (layer 3, real
    `_refresh_data`): the `capture_all_async` stub switches the scripted window
    to WITH_SIBLING mid-tick, so nothing exits;
  - fork budget: a non-exit tick issues exactly one `list-panes`, and the exit
    tick issues two; no `discover_window_panes_async` call.
- `tests/test_sitrep_window.py::test_the_minimonitor_is_not_alone_beside_the_tui`:
  through the own-window listing format.
- New `tests/test_minimonitor_tick_shadow_lookup.py`:
  - producer: `_record_discovery_facts` / `_publish_discovery_facts` carry the
    evidence by generation (a superseded generation's evidence is never
    promoted); a shadow whose capture fails still appears in the bindings;
    `_parse_list_panes` markers: a frozen stand-in with a retained marker is in
    `markers` (and still not in `shadows`); a whitespace-padded marker is
    normalized; a malformed marker (`foo`, `%`, `%x`) is dropped;
  - **malformed marker + failed capture** through a real `StatusServer` (test
    `FakeProducer` whose evidence carries the bad pane only after
    normalization): frames keep publishing, and a subscribed client keeps
    receiving deltas (gen advances), so subscribers never stall. A direct
    `_build_frame` with a raw malformed binding (bypassing normalization)
    raises, which proves the guard matters;
  - **frozen stand-in with retained marker bound to the followed pane** →
    "incomplete" → direct (and the direct matcher returns it, as today);
  - protocol: `discovery_member` with and without bindings round-trips through
    the encoder and `StreamState`; an older-shape discovery (no member) still
    validates; schema/spec pin test passes;
  - `published_shadow` verdicts on a real `StreamState` (snapshot + deltas):
    unserved; present; absent (proven); no bindings member → incomplete;
    a scanned session not enumerated → incomplete; **cold start**: bound shadow
    with a failed capture (binding but no record) → incomplete, with no prior
    memory needed; **moved shadow**: bound shadow in another scanned session
    whose capture fails → incomplete (never absent); **duplicate**: two bound
    shadows, the newest failed capture and the older's record is published →
    incomplete (never "present" with the older pane); a duplicate where both
    captured → "present" with the newest;
  - evidence cache: built once per applied generation (counter), rebuilt after
    a delta, never per call;
  - `_tick_shadow_lookup`: present → stream, no direct call; absent → stream,
    no direct call (**genuinely empty quiet tick: 0 extra forks**); incomplete
    → direct; unserved → direct; armed → direct; non-`MonitorClient` → direct;
  - **persistent unrelated capture failure** (a non-shadow pane, in another
    session and in the followed session, never gets a record): N ticks → 0
    direct lookups in both cases; a persistently failing **bound** shadow → 1
    direct lookup per tick;
  - **freshness across arming** (different shadow ids): a stream tick resolves
    shadow A, and `compute_shadow_staleness` (patched) is held. Meanwhile `L`
    arms against B (`_loop_stale_false_pending` reset by `arm()`), then the held
    read returns `False` for A. `_loop_stale_false_pending` stays False and
    `_shadow_read_recency` is unchanged. The next tick is direct (B) and runs a
    freshness read even on the parity that would skip it;
  - **recency stored before arming** (different shadow ids): a stream tick
    stores A's verdict (`True`, and in a second case `False` plus the latch),
    then `L` arms against B. `pending_work` is not seeded from A, and the
    loop's first service for B does not consume A's latch. Control: the same
    flow against A itself still seeds pending work;
  - **pending work measured at arm**: the cache holds A's verdict, and `L` arms
    against B whose shadow has not read the followed agent's latest output
    (patched `compute_shadow_staleness` for B returns `True`). Arm measures B
    and seeds `pending_work=True`, and the loop delivers the recheck **with no
    further followed output** (drive ticks with unchanged content).
    **Overlapping `L` race:** request 1's arm-time measurement is held, and
    request 2 measures, stores its keyed recency and arms. Request 1's
    measurement then completes: it abandons silently, does not arm or
    double-notify, and **request 2's stored recency (value and key) is
    unchanged**;
  - **armed, missing followed snapshot**: `_maybe_offer_concerns` with no
    followed snapshot while armed calls the service with `snap=None`, raises
    nothing, and keeps today's pause/disarm outcome (assert the same controller
    action as HEAD for that input);
  - **tab in a window name**: a valid shadow whose window name contains a tab
    (row rejected by the parse) → evidence `complete=False` → "incomplete" →
    direct, and the direct matcher finds it. A listing whose only rejects are
    blank lines stays complete;
  - **arming gap**: the lookup returns stream evidence, then the test arms the
    loop during the awaited `capture_shadow_text` (patched).
    `_service_review_loop` is **not called**, and `_loop_baseline` and
    `_loop_last_service_at` keep their arm-time values. The next tick goes
    direct, and the real `_service_review_loop` classifies the new followed
    output as work (`classify_followed_change` against the arm baseline), so
    the work observation is not lost.
- Guarded stamp: unit tests on `_shadow_phase_stamp_args` (shape, quoting) and
  on both refresh siblings (followed passed through; empty followed → no call);
  full monitor queue/flush passes the followed id. **Live probe test** (skips
  without tmux, private socket, cleans up): a rebound shadow (target ≠ followed)
  stays unwritten; a bound shadow gets the tricky line byte-exact.
- Re-run: `tests/test_minimonitor_concern_smoke.py`,
  `tests/test_minimonitor_concern_action.py`, `tests/test_monitor_apps_subscribe.py`,
  `tests/test_monitor_client_surface.py`, `tests/test_monitor_status_client.py`,
  the frozen-ops tests that use `tmux_quote`, the shadow spawn tests,
  `tests/test_no_raw_tmux.sh`, `tests/test_control_routed_explicit_targets.py`,
  then `bash tests/run_all_python_tests.sh` (read the last line, check
  `PIPESTATUS`).

### Post-phase (risk mitigations)

- **auto_close_mutation_controls**: after the tests pass, apply each mutation
  in turn (never committed) and confirm a named test fails: (a)
  `_own_members(confirmed_only=False)`; (b) `AUTO_CLOSE_CONFIRMATIONS = 1`;
  (c) drop the own-pane check; (d) skip the late confirmation; (e) drop the
  arming-gap guard, and separately replace the skip with a `shadow_ok=False`
  call (must fail the lost-work assertion); (e2) drop the freshness discard
  (freshness-across-arming test); (e3) read the unkeyed recency in `arm()`
  (recency-before-arming test); (e3b) seed `pending_work=False` on an unknown
  pair instead of measuring (pending-work-at-arm test); (e3a) store the
  arm-time result before the lifecycle check (overlapping-`L` test); (e3c) dereference
  `snap.pane` in `_recency_for`'s caller (missing-snapshot test); (e3d) ignore
  `complete` (tab-in-window-name test); (e4) skip `normalize_shadow_target` (malformed
  marker test); (e5) build markers from `shadows` instead of the parse (frozen
  marker test); (f) treat `"incomplete"` as absent; (f2)
  accept the published record without the newest-binding check (duplicate /
  moved tests); (f3) ignore the all-scanned-enumerated half; (f4) derive
  absence from records instead of bindings (cold-start test); (g) unguarded
  `set-option` stamp. Record the mutation → failing-test table in Final
  Implementation Notes.
- **bench_fork_saving_measurement**: one round with a `probe1` arm (8 clients,
  quiet panes) and a baseline arm of the same round. Record forks per tick per
  client (expect 3.00) and the CPU delta, same-round only. Also measure, in
  process: (i) `published_shadow` per-call cost and per-generation evidence
  build cost with 12 agents (timeit, recorded), plus the encode-size delta of
  the `shadow_bindings` member; (ii) forks per tick under a persistent
  non-shadow capture failure (expect 3.00 in any session) and under a failing
  bound shadow (expect 4.00), from the lookup unit test's counters. The
  harness has no failure injection, so say so and give (ii) from the
  test-level counts. If the harness cannot run here at all, say so and point
  to the unit fork-budget assertions.

## Verification

- Pre-fix control: the new fork-budget, late-confirmation and arming-gap tests
  fail on HEAD's methods (copied module), each for the stated reason.
- Saving and behaviour: the bench post-phase above; swap check (`--swap-at`)
  and server-kill smoke (`--kill-server-at`) if the harness runs.

## Risk

### Code-health risk: medium
- Auto-close moves onto a different listing (t1446 safety path: a wrong verdict either closes companions beside live agents or never closes them); the rewritten tests could pass vacuously · severity: medium · → mitigation: inline post-phase auto_close_mutation_controls
- The phase stamp gains an `if-shell` guard around free-text quoting on a path both monitors use; a quoting slip corrupts the advisory stamp · severity: medium · → mitigation: inline post-phase auto_close_mutation_controls (mutation g) + live byte-exact probe test
- The tick shadow lookup reads stream evidence. Armed loops skip stream evidence (loop service and freshness writes); absence is proven only by published bindings across all enumerated scanned sessions, and anything else goes direct; the guarded stamp bounds a rebind. Accepted limit (user decision): a shadow moved by hand to an unscanned session is invisible to the unarmed reader path · severity: low
- Additive protocol member (`discovery.shadow_evidence`, optional) touches the parser return shape (4 call sites), producer, encoder, spec doc and client. Markers are normalized at the producer so one bad marker cannot fail a frame; mixed versions are handled by "missing member → direct" · severity: medium
- Keyed read recency changes the input to `arm()`'s pending-work seed and the loop's stale input. An unknown pair is measured at arm time (one extra option read on that `L` press, under the existing lifecycle guard), and a missing pair in the service reads as unknown · severity: low · → mitigation: inline post-phase auto_close_mutation_controls (mutations e, f)

### Goal-achievement risk: low
(Reassessed with the inline post-phases: the bench step measures the saving.)
- Scope is 5 → 3 forks, not 5 → 0 (own pane is not in discovery; option reads stay with t2421), so the measured gain is roughly the a3s + a3c share (~2.1 at 8 clients, upper bound) · severity: low · → mitigation: none (decided scope)
- The bench harness may not run in this session, leaving the saving shown only by fork-budget unit assertions · severity: medium · → mitigation: inline post-phase bench_fork_saving_measurement

### Planned mitigations
- timing: post-phase | name: auto_close_mutation_controls | type: test | priority: high | effort: low | inline_risk: low | added_complexity: low | addresses: auto-close / arming-gap / stamp tests could pass vacuously | desc: prove each new guard with a one-line mutation that fails a named test
- timing: post-phase | name: bench_fork_saving_measurement | type: performance | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: saving unmeasured | desc: same-round probe1 vs baseline bench arms, record forks/tick and CPU

## Step 9

Post-implementation per task-workflow Step 9 (current branch, commit
`performance: … (t2449)`, archive).

## Final Implementation Notes

- **Actual work done:** implemented sections 1–5 of the plan as written:
  - stream shadow verdict with producer-side binding evidence;
  - tick lookup with a source tag;
  - guarded phase stamp;
  - auto-close from the tick's own-window listing plus a late confirmation on the exit tick;
  - docs (`tui_conventions.md` route 2, `shadow_agent.md`, `monitor_status_protocol.md`).

  Section 6 (the note to t2421) was sent.

  Tests:
  - `tests/test_minimonitor_auto_close_guard.py`: layers 2 and 3 rewritten onto the own-window listing;
  - `tests/test_sitrep_window.py::test_the_minimonitor_is_not_alone_beside_the_tui`: driven through the own-window listing, with a positive control;
  - new `tests/test_minimonitor_tick_shadow_lookup.py` (45 tests);
  - new live `tests/test_shadow_phase_stamp_guard_live.py` (4 tests, private socket, both dispatch routes);
  - fixture updates in `test_minimonitor_concern_action.py`, `test_minimonitor_concern_smoke.py`, `test_monitor_status_server.py`, `test_shadow_phase_restamp.py`, `test_tmux_exec.py`.

- **Deviations from plan:**
  - **Evidence threading.** Evidence travels through the existing `enum_sink` list as a `ShadowEvidence` object, not a third `_parse_list_panes` return value. Many `discover_panes_with_shadows_async` test stubs accept only `enum_sink`. The `last_discovered_panes()` shape is unchanged.
  - **`published_shadow(followed)` takes no `session` argument.** The verdict never needs it.
  - **`tmux_quote` is a new function in `lib/tmux_exec.py`.** It was not moved out of `lib/agent_frozen_ops.py`, because that file has another session's uncommitted edits. The copy in `agent_frozen_ops.py` still lacks the `~` escape (see Issues).
  - **`ReadRecency` gained `followed` and `shadow` fields** (both defaulting to None), so every write stays a single assignment.
  - **Malformed marker on a successfully captured shadow:** the shadow branch now goes through `normalize_shadow_target`. A malformed marker means "not a shadow", which matches the direct matcher. Before this, such a pane was published keyed by the raw marker.
- **Issues encountered:** live byte-exact probes (tmux 3.8, private socket) found two pre-existing quoting gaps:
  - the control-mode route (`monitor_core._quote_arg`) expanded `$NAME` inside its double quotes;
  - a leading `~` was expanded on both routes.

  `_quote_arg` and `tmux_quote` now escape `\`, `"`, `$` and `~`. `\~` was probed literal at any position, and `#`, `#{…}`, `;` and `'` are literal inside double quotes, so no `##` escape is needed.

  Probe table: every `TRICKY` value in the live test round-trips byte-exact through both routes, `""` included. A re-bound shadow keeps its value on both routes. The unguarded negative control writes it.
- **Key decisions:**
  - An armed loop never consumes stream evidence: the service is skipped, freshness is discarded, and recency is keyed by pair.
  - Absence is proven only by published bindings, and only when every scanned session was enumerated and no row was rejected.
  - **Audit of stream-tick writes against loop inputs:** the only loop-consumed fields are `_shadow_read_recency` and the latch (`_loop_stale_false_pending` / `_pair`), and both are gated. `_shadow_stale_combined`, `_shadow_feedback_phase`, the banner and the offer de-dup are display-only.
  - `aidocs/framework/sitrep.md:1297` still holds, because it names `_check_auto_close` only.
  - The `mm_probe.py` ablation patch sites (`_check_auto_close`, `_maybe_offer_concerns`, `_update_own_window_info`) all still exist.
- **Mutation controls** (scratch copy, never in the working tree; test set: auto_close_guard, tick_shadow_lookup, shadow_phase_restamp, stamp_guard_live, sitrep_window, concern_action, concern_smoke):

  | Mutation | Failing tests |
  |---|---|
  | a `confirmed_only=False` | auto_close_guard `test_an_unverifiable_tick_resets_the_streak`, `test_a_stall_between_two_empty_ticks_defers_the_close` |
  | b `AUTO_CLOSE_CONFIRMATIONS = 1` | 13 auto_close_guard tests (e.g. `test_exit_requires_two_consecutive_verified_empty`) |
  | c drop `own_pane not in members` | none (equivalent mutant; see below) |
  | d skip the late confirmation | 7: `test_a_sibling_in_the_late_listing_prevents_the_exit`, `test_a_sibling_arriving_during_the_capture_prevents_the_exit`, `test_fork_budget`, … |
  | e `_stream_evidence_crossed_arming` → False | `test_arming_during_the_capture_skips_the_service` |
  | e-alt call the service with `shadow_ok=False` | same test (lost-work assertion) |
  | e2 drop the freshness discard | `test_a_freshness_read_finishing_after_arming_is_discarded` |
  | e3 unkeyed recency at arm | `test_a_verdict_stored_for_another_shadow_does_not_seed_the_arm`, `test_pending_work_measured_at_arm_is_delivered_without_new_output` |
  | e3b no arm-time measurement | the 2 above + `test_an_overlapping_arm_keeps_the_newer_requests_recency` |
  | e3a store before the lifecycle check | `test_an_overlapping_arm_keeps_the_newer_requests_recency` |
  | e3c dereference `snap.pane` | `test_an_armed_tick_without_a_followed_snapshot_pauses` + 4 concern_action presence tests |
  | e3d ignore `complete` | `test_a_rejected_row_is_incomplete` |
  | e4 skip normalization | `test_malformed_markers_are_dropped_everywhere`, `test_a_malformed_marker_with_a_failed_capture_keeps_frames_flowing` |
  | e5 exclude frozen markers | `test_markers_are_collected_before_classification` |
  | f incomplete → absent | 3 verdict tests |
  | f2 no newest-binding check | `test_duplicate_with_the_newest_failing_is_incomplete` |
  | f3 ignore scanned ⊆ enumerated | `test_a_scanned_session_that_did_not_list_is_incomplete` |
  | f4 absence from records | 4 verdict tests (cold start, moved shadow, frozen stand-in, …) |
  | g unguarded stamp | 3 restamp unit tests + 2 live guard tests |

  - **Mutation c is equivalent.** `parse_own_window_listing` returns `None` unless the listing contains the own pane, so a confirmed member set always contains it. The check is kept as defence in depth.
  - **e3b first hung the run instead of failing.** The race tests' spin-waits were unbounded. They now use a bounded `_until()` that fails.
- **Pre-fix control:** the new auto-close tests on HEAD's sources fail 22/37, mostly structurally (HEAD calls the poisoned `discover_window_panes_async`). The new lookup file does not import on HEAD. The per-guard attribution is the mutation table above.
- **Bench (`bench_fork_saving_measurement`):**
  - **Setup:** one round with two arms side by side, `--agents 12 --clients 8 --mode shared --panes quiet --launch probe1`, 2 valid windows each, host load ~18–20 from other sessions. Baseline = HEAD template. Patched = the same template with the seven changed source files overlaid; all of their hunks are t2449's.
  - **Forks per tick per client:** 5.00 → **3.00** (`list-panes` 3.0 → 1.0, `show-options` 2.0 unchanged), 288 ticks each.
  - **Per-client CPU** (% of one core, own + reaped children): 1.06 / 1.14 → 0.86 / 0.90. The child share went 0.37–0.39 → 0.22–0.23.
  - **Status server:** 1.08 / 1.15 → 1.13 / 1.15. The difference is within noise; the evidence build is per commit, not per client.
  - **In process:** `published_shadow` 0.41 µs per cached call; evidence build + call 1.18 µs per generation; the member adds 114 bytes to a snapshot with 4 bindings.
  - **Failure cases** (from the unit counters, because the harness has no failure injection): a persistent unrelated capture failure gives 0 direct lookups (3.00 forks/tick); a persistently failing bound shadow gives 1 direct lookup per tick (4.00).
- **Full Python suite:** `PYTHON SUITE: FAILED (runner=pytest, exit=1)` under load average ~50 (2 workers). None of the three failures involves a t2449 file:
  - `test_sitrep_tui_requests.py::SavedShortcutTests` (2 tests) pass in isolation;
  - `test_collection_parity` flags `tests/test_codebrowser_escape_selection.py`, an untracked file another session created during the run.

  All targeted modules pass: 940 tests across 15 files, plus `test_no_raw_tmux.sh`.
- **Post-review refinements:** three review rounds refined the stamp guard and the client; see "Post-Review Changes".
  - The guard is `shadow_binding_condition()`: an anchored `m/r` regex whose padding is exactly what `str.strip()` removes. Change Request 3 reverted Change Request 2's ASCII-only lookups.
  - `published_shadow` answers "incomplete" while resyncing.
  - `_quote_arg` delegates to `tmux_quote`.
  - Live pane-swap and server-kill checks were run.
- **Documentation review:**
  - `aidocs/framework/monitor_status_protocol.md`, `aidocs/framework/shadow_agent.md` and `aidocs/framework/tui_conventions.md` each came out level=findings:1 prose=ok reader=not-run(untagged) claims=ok. The two pages changed in each review round were re-reviewed. One sentence on `shadow_agent.md` was reworded for prose in the first round.
  - Unresolved, left as is: "the page sets no `depth` field" on each page. aidocs contributor design docs carry no frontmatter, and the reader-level model governs the website pages; this predates t2449.
  - No page was deleted or renamed.
- **Upstream defects identified:**
  - `.aitask-scripts/lib/agent_frozen_ops.py:491-503` — `tmux_quote` escapes `\`, `"` and `$` but not `~`. tmux expands a word-initial `~` even inside double quotes, so an `if-shell` branch it quotes (the `respawn-pane` command, the `rename-window` name) has a leading `~` replaced with the server's home. Measured on tmux 3.8 for the gateway's copy, which t2449 fixed in `tmux_exec.tmux_quote`. The frozen-ops copy was left alone because another session had uncommitted edits to that file. Fix: import the gateway's `tmux_quote`.

## Post-Review Changes

### Change Request 1 (2026-12-08 09:12)
- **Requested by user:** four review concerns, each to verify and address if valid.
  1. The guarded phase write compared the raw marker, while discovery strips it.
  2. `published_shadow` used the pre-gap state as proof during a resync.
  3. `_quote_arg` duplicated `tmux_quote`.
  4. The pane-swap and status-server-kill live checks were not recorded.
- **Changes made:** all four were confirmed and addressed.
  1. The guard is now `shadow_binding_condition(followed)`, an anchored `#{m/r:^[[:space:]]*%N[[:space:]]*$,#{@aitask_shadow_target}}`.
     - Probed on tmux 3.8. Padded, tab-wrapped and newline-wrapped targets match. `%12`, `%1 %2`, `% 1`, `x%1`, `` and `%10` do not.
     - That is exactly `normalize_shadow_target`'s verdict.
     - A tmux without `m/r` would fail open, which is the pre-t2449 unguarded behaviour.
     - Both stamp siblings now refuse a followed id that is not exactly `%N`, because it is spliced into the pattern.
  2. `published_shadow` returns "incomplete" while `_resyncing` is set, so the tick asks tmux.
  3. `_quote_arg` now delegates to `tmux_exec.tmux_quote`. The name is kept for the wire tests, and encoding stays in `_control_line`.
  4. Live arms were run on the revised code (see Change Request 1 outcomes below).
- **Tests and negative controls:**
  - new `test_monitor_status_client.py::RequestReplyTests::test_a_resync_never_proves_a_shadow_absent`: scripted gap, with a positive control before and after;
  - new live `test_shadow_phase_stamp_guard_live.py::test_the_guard_accepts_exactly_what_discovery_accepts`: both routes, 9 marker values, verdict taken from `normalize_shadow_target`;
  - `test_shadow_phase_restamp.py` asserts the new condition and the followed-id refusal for `""`, `" %1"`, `"%1 "`, `"1"`, `"%x"`, `"%1.*"` and `None`.

  Negative controls in the scratch copy:

  | Control | Fails |
  |---|---|
  | no resync check | `test_a_resync_never_proves_a_shadow_absent` |
  | exact `#{==:…}` guard | `test_the_guard_accepts_exactly_what_discovery_accepts` |
  | no followed-id check | `test_best_effort_never_raises` |

  The targeted modules pass again: 942 tests, plus `test_no_raw_tmux.sh` and `test_tmux_utf8_client_live.sh` (131).
- **Files affected:** `.aitask-scripts/monitor/monitor_core.py`, `.aitask-scripts/monitor/status_client.py`, `aidocs/framework/monitor_status_protocol.md`, `aidocs/framework/shadow_agent.md`, `tests/test_monitor_status_client.py`, `tests/test_shadow_phase_restamp.py`, `tests/test_shadow_phase_stamp_guard_live.py`.
- **Concern resolutions:**
  - (1) fixed in `monitor_core.shadow_binding_condition`; the binding-guard sentence in `shadow_agent.md` was updated.
  - (2) fixed in `status_client.published_shadow`; the subscriber rule in `monitor_status_protocol.md` and the stream-lookup paragraph in `shadow_agent.md` were updated.
  - (3) fixed. No doc states the duplication.
  - (4) addressed below.
- **Change Request 1 — live behaviour checks (concern 4).** Revised code, bench harness, 8 clients, 12 quiet agents, one 60 s window each, run side by side. Recorded separately from the CPU measurement above:
  - **Pane swap** (`--swap-at 15`): client 0's followed agent pane `%0` was exchanged with `%11` from another window.
    - The window stayed valid. All 8 clients stayed alive and none auto-closed (the swapped window still holds a sibling).
    - Every client kept exactly 1 `list-panes` + 2 `show-options` per tick (16 + 32 over 16 ticks), before and after the swap.
  - **Status-server kill** (`--kill-server-at 15`): SIGTERM to the status server.
    - The harness rejected the window as designed ("mode switch: the status server exited or was replaced"; control-child samples went non-zero in 8–13 of 600). So each client ran its local fallback for under a second.
    - One client started a replacement server (`srv_probe.py serve` 1), and every client re-subscribed. No client died or auto-closed.
    - Per-client forks over 16 ticks: `list-panes` 16–17, `show-options` 30–33, plus the reconnect's `list-sessions` 3–4 and `has-session` 1–2. The one starting client also ran `ps`/`pgrep` for the spawn.
    - The extra `list-panes` is the fallback tick's direct shadow lookup ("unserved").

### Change Request 2 (2026-12-08 09:48)
- **Requested by user:** the guard's POSIX `[[:space:]]` and the lookups' `str.strip()` disagree on Unicode spaces. U+00A0 and U+202F resolved to the expected pane but left the stamp unwritten on both routes. Align them and add those values to the live parity test.
- **Changes made:** confirmed. The lookups were aligned to the guard, not the other way round.
  - New `monitor_core.SHADOW_TARGET_WHITESPACE` holds the six ASCII whitespace characters. `normalize_shadow_target` and the direct matcher `match_shadow_pane_info` both strip exactly that set.
  - Why not widen the tmux pattern: a Unicode space cannot be put into it portably.
    - `encode_tmux_wire` sends U+00A0 as the single byte `\xa0` under a Latin-1 locale, which never matches the option's UTF-8 bytes.
    - glibc's `[[:space:]]` leaves out the no-break spaces (U+00A0, U+2007, U+202F) and includes other Unicode spaces.
  - With the ASCII set, every marker the lookups bind also passes the guard, in every locale. A UTF-8 server's class may also accept some Unicode-space padding, which only widens the guard to markers that still name the same pane.
  - `spawn_shadow` writes a bare `%N`, so no framework-written marker changes behaviour.
- **Tests:**
  - the live parity table gained ` %N` and `%N `;
  - new unit test `test_marker_whitespace_is_the_ascii_set_the_guard_can_express` covers normalize, matcher and parse parity. Listing checks skip values a listing cannot carry (a tab shifts fields; `\r \n \v \f \x1c` end a line).
- **Negative controls:**
  - `str.strip()` back in `normalize_shadow_target` fails the live parity test and the unit test;
  - `str.strip()` back in the matcher fails the unit test.
- **Test runs:** targeted plus all shadow test modules, 1438 passed.
- **Files affected:** `.aitask-scripts/monitor/monitor_core.py`, `aidocs/framework/shadow_agent.md`, `aidocs/framework/monitor_status_protocol.md`, `tests/test_shadow_phase_stamp_guard_live.py`, `tests/test_minimonitor_tick_shadow_lookup.py`.
- **Concern resolutions:** fixed in `monitor_core` (shared whitespace rule). Updated the stamp-guard sentence in `shadow_agent.md` and the `bindings` row in `monitor_status_protocol.md` ("ASCII whitespace").

### Change Request 3 (2026-12-08 09:57)
- **Requested by user:** Change Request 2's ASCII-only strip turned bindings HEAD accepted (U+00A0, U+202F, U+2003 padding) into a lookup that succeeds but matches nothing, (True, None). The launch guard would then start a second shadow, and `c` / `L` would lose the existing one.
  - Keep the lookup and duplicate-prevention behaviour.
  - Handle the phase-stamp normalization separately.
  - Add a launch-guard regression test.
- **Changes made:** confirmed. Change Request 2's approach was reverted.
  - `normalize_shadow_target` and `match_shadow_pane_info` use `str.strip()` again; the matcher is byte-identical to HEAD.
  - The phase-stamp guard alone carries the alignment. `shadow_binding_condition` pads with `[[:space:]]` OR any of `_EXTRA_MARKER_WHITESPACE` as a literal alternative.
    - `_EXTRA_MARKER_WHITESPACE` holds the 23 characters `str.isspace()` holds beyond POSIX's portable six.
    - The pattern always contains non-Latin-1 text, so `encode_tmux_wire` sends it as UTF-8 on every locale, and literal alternatives match the option's bytes whatever the server's locale.
- **Tests:**
  - the live parity table (both routes) gained U+2003/U+2007, U+3000, NEL + U+001C, U+001F, and two non-whitespace values that must not bind (U+200B, U+00AD);
  - a pin test checks the extra set plus the portable six equals `str.isspace()` (no duplicates, disjoint), and that the pattern cannot encode as Latin-1;
  - `test_marker_padding_is_str_strip_everywhere` (normalize / matcher / parse parity, Unicode padding binds);
  - new `test_minimonitor_shadow_pick.py::DuplicateGuardTests::test_a_unicode_padded_binding_still_refuses_a_duplicate` (`e` and `E`, 3 markers: no dialog, no spawn, "already running").
- **Negative controls:**

  | Control | Fails |
  |---|---|
  | CR2's ASCII-only matcher | the launch-guard regression + the parity unit test |
  | `[[:space:]]`-only guard (CR1) | the live parity test, the pin test, the restamp shape test |
  | U+00A0 dropped from the set | the live parity test + the pin test |

- **Test runs:** targeted plus all shadow modules, 1386 passed.
- **Files affected:** `.aitask-scripts/monitor/monitor_core.py`, `aidocs/framework/shadow_agent.md`, `aidocs/framework/monitor_status_protocol.md`, `tests/test_shadow_phase_stamp_guard_live.py`, `tests/test_minimonitor_tick_shadow_lookup.py`, `tests/test_shadow_phase_restamp.py`, `tests/test_minimonitor_shadow_pick.py`.
- **Concern resolutions:** fixed in `monitor_core` (lookups as at HEAD, guard widened). The "ASCII whitespace" wording added by Change Request 2 was reverted in `shadow_agent.md` (now "Unicode spaces included") and in `monitor_status_protocol.md`.
