---
Task: t2522_minimonitor_shared_option_reads_without_per_tick_forks.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2522 — Minimonitor shared-option reads without per-tick forks

## Context

Every minimonitor forks two `tmux show-options -sqv` clients on every 3 s tick:
one for the shared status filter (`_kick_shared_filter_read`), one for the shared
key-hint mode (`_key_hints_share.kick_read()`), both via `SharedServerOption`
(`.aitask-scripts/monitor/shared_server_option.py`). The values change only on a
keypress somewhere, so nearly every read returns what the monitor already holds.
t2445 (D4, ablation `a3f,a3k`) bounds the saving at 0.11 % of a core per client,
0.94 % for the 8-client arm, ≈0.09 cores on the 82-monitor host — a saving that
does not vanish when an agent is busy.

Goal: a subscribed minimonitor learns both values without forking per tick and
still adopts a peer's change promptly.

## Premise review

Protocol: `BASELINE:72eef9496bd3…`, `CHECKED:4952425ef393…`, one evidence row.

| Row | Verdict |
|---|---|
| `CHANGED:aidocs/benchmarks/monitor_cpu/results_t2445.md\|2\|2445` (commits `0ac3a1b9e`, `4952425ef`, both t2445) | Premise holds. The D4 `a3f,a3k` figures the task cites are unchanged (0.94 whole-arm, 0.02/0.11 per client, 82 × 0.11 % ≈ 0.09 cores); only bold formatting was dropped. Added: a Decision section that closes t2445 with no minimonitor change and names t2522 as the D4 follow-up, and an `a12` proxy showing D1 would add 0.06–0.09 % on top once t2522 removes the reads ("D1 and D4 remove different work"). Consequence for this plan: none on the design; the re-measurement reports against the unchanged `a3f,a3k` bound. `shared_server_option.py` did not change. |

## Design

**The server samples the options once per full tick, the stream carries a dated
sample, and a client reads only on a mismatch or when no fresh sample vouches.**

### 1. Server: two isolated subprocess reads per full tick, published atomically with the generation

- **Cancellation.** `TmuxClient.run_async` now kills and reaps an
  already-started child on cancellation, then re-raises, so a server `close()`
  mid-read leaves no tmux child behind (step 3).
- **Transport.** The reads use a **subprocess, never the control connection**.
  A new public `TmuxMonitor.tmux_run_subprocess_async(args, timeout)` wraps
  `self._tmux.run_async`, in the same pattern as the existing `tmux_run_input`
  ("always a subprocess, never the control client"). `TmuxClient.run_async` kills
  and reaps the child on timeout, so a slow or stalled read can neither tear down
  the shared FIFO control client nor queue ahead of or behind any capture or
  single-pane refresh.
- **Cost.** This is 2 forks per **server** tick, shared by every client, against
  2 per client per tick today.
- **Order.** After `commit_snapshots` succeeds, `_tick_locked` awaits
  `_read_server_options()`, an `asyncio.gather` of one read per option, each with
  `timeout=OPTION_READ_TIMEOUT = 0.5 s`.
  - The tick waits at most 0.5 s (the reads run concurrently), typically a few
    milliseconds.
  - Nothing outlives the tick: there are no background tasks and no bookkeeping.
  - A read that failed, timed out or returned rc ≠ 0 is **omitted** from the
    sample, which publishes it as unknown.
- **Sample.** The sample is `{ts, ttl, age, values}`:
  - `ts` is the wall clock when the reads started (informational);
  - `ttl = 2 × interval + OPTION_READ_TIMEOUT`;
  - `age` is the seconds since the reads started on the server's monotonic
    `self._clock`, as of the commit;
  - `values` maps `{name: raw}` and passes through `sp.options_member`, which
    drops non-str, over-`MAX_TEXT_CHARS` and surrogate values, so a garbage
    option can never fail an encode.
- **Atomic publication.** The candidate sample is passed into this commit's
  frame: `_commit(options=candidate)`. **Only after** the encoder copy has been
  adopted, which happens after its delta and its worst-case snapshot both
  encoded, does the server store `self._published_options` and its monotonic
  read start `self._published_options_at`. If `_commit` raises, the encoder and
  the published sample both stay on the previous generation.
- **Failed and partial ticks.** A failed full tick publishes no new sample.
  Partial `refresh` commits rebuild the frame with **the exact published dict**
  (same `age`), so `options` is unchanged and absent from their deltas: they
  never look like a fresh read.
- **Snapshots** (subscribe and resync replies, `_snapshot_for`) rebuild the
  published sample's `age` **at send time** from `_published_options_at`. If the
  sample has reached `ttl`, they omit `options` altogether and keep the
  generation's `ts`. A reconnect that receives the same old generation after its
  sample expired therefore learns nothing stale.
  - The worst-case check in `_commit` still calls `encoder.snapshot(id=…)` first
    (the shape `srv_probe.py` intercepts), then applies the same post-processing,
    and tolerates a reply without `options`.

### 2. Wire: optional top-level member `options`

`options` is `{ts, ttl, age, values}`, optional in both `snapshot` and `delta`,
and a member of `TOP_LEVEL_MEMBERS`. Every successful full tick publishes a new
sample (a new `ts`), so it is in that tick's delta. It is absent from
partial-refresh deltas and from heartbeats after failed ticks.

### 3. Client: freshness counts from the read, never from unrelated traffic

- `MonitorClient._on_applied` runs before its first-snapshot early return. When
  `"options" in applied.members_changed`:
  - with a member present, it sets `_options_fresh_until = clock() +
    min(ttl, 180) − age`;
  - with the member absent (a snapshot that omitted it), it sets the deadline to
    unknown.
- Nothing else renews the deadline: no ping, delta without `options`, or partial
  refresh does. A fallback switch or a new link resets it.
- `shared_server_option(name) → (known, raw)` returns `(True, raw)` only while
  serving, `clock() < _options_fresh_until`, and `name in values`.
- So on a live link whose full ticks stop succeeding, direct polling resumes
  within one `ttl` of the last read (≈6.5 s at the default 3 s interval).

### 4. Minimonitor: the sample is a trigger, never adopted

`SharedServerOption.kick_read_if_stale(current, *, only_if_known=False)`:

- **Known sample:** skip the read when `validate(raw)` is `None` or equals the
  caller's current local value. Otherwise call the existing `kick_read()`.
- **Unknown sample:** `kick_read()`. With `only_if_known=True`, do nothing.

The update listener uses `only_if_known=True`. It adds no reads when no sample
vouches (fallback, the `r1`/`r1c` bench arms, a snapshot that omitted
`options`), so the timer keeps the old cadence there. Adoption still goes
exclusively through `_read`'s generation and publishing guards.

### The t2418 guarantees

The publisher, `gen`, `seen`, `_publish_failed`, `newest_shared`, the quit wait
and `on_answered` are untouched. A stale sample can only cause one extra real
read, which the existing guards then discard or find equal to `seen`.

- **The first read still gates the filter.** Until `_filter_synced`,
  `_kick_shared_filter_read` keeps the unconditional `kick_read()` (startup only).
- **A failed publish is still reconciled.** The local value then differs from the
  server's, so the mismatch triggers the reconciling read.
- **The check is level-triggered.** It runs every client tick against the latest
  fresh sample, so a missed notification still converges.

### Latency and the value a keypress steps from

The server's full ticks are spaced `interval` **after the previous tick
completed** (`_tick_loop`: `due = last_full_tick + interval`). The period is
therefore `interval + tick duration`: capture time, plus milliseconds for the
reads, plus at most 0.5 s on a stall.

The listener runs the check as soon as the tick's delta is applied. A peer's
change is therefore adopted within **one server period plus one tmux read**.
That is ≈3 s plus the capture time at the default interval, against ≤ 3 s today
(the client's fixed-rate timer). It is slower by at most one tick duration.

If the listener cannot start the read, the worst case is one server period plus
one client tick. The value `_cycle_status_filter` steps from is no staler than
today's, beyond that same tick duration. Fallback (in-process) mode is unchanged
and reads every tick.

### Cost and t2422

**Steady-state cost:** a subscribed client issues 0 `show-options` forks per
tick (was 2). The server adds 2 forks per full tick, shared by all clients. A
change costs each client one read. No sibling overlap arm is needed: t2445
closed with no minimonitor change.

**t2422** (Ready): this plan adds **no minimonitor or `SharedServerOption`
state**. The new method compares against the caller's current value, not `seen`,
so t2422 can still remove `seen` and `want_seq` on its own. The land order is
free.

## Implementation steps

1. **`.aitask-scripts/monitor/shared_server_option.py`**
   - Make the option names canonical here (`MINIMONITOR_FILTER_OPTION`,
     `MINIMONITOR_KEY_HINTS_OPTION`) plus `SERVER_READ_OPTIONS`. The module is
     pure, so the headless server can import it.
   - Add `kick_read_if_stale(current, *, only_if_known=False)` and
     `_server_value()`. The latter does a late-bound `getattr(self._app._monitor,
     "shared_server_option", None)`. Any exception, a result that is not
     `(bool, str)`, or a missing method gives `(False, "")`, so test fakes and
     MagicMocks keep per-tick reads.
   - Update the docstring.
2. **`.aitask-scripts/monitor/minimonitor_app.py`**
   - Re-export the option constants under the existing names.
   - `_kick_shared_filter_read(*, only_if_known=False)`: when synced, call
     `kick_read_if_stale(self._status_filter, only_if_known=…)`; otherwise call
     `kick_read()`, unless `only_if_known`. Keep the name, because the bench's
     `a3f` switch patches it.
   - Add `_kick_shared_key_hints_read(*, only_if_known=False)`.
   - In `_refresh_data`, call both with the default.
   - In `_start_monitoring`, register `_on_monitor_update` through
     `getattr(monitor, "add_update_listener", None)`. It calls both with
     `only_if_known=True` when `"options" in applied.members_changed`, and
     suppresses exceptions.
   - Update the section comments.
3. **`.aitask-scripts/monitor/monitor_core.py`**: add
   `TmuxMonitor.tmux_run_subprocess_async(args, timeout)`, which calls
   `self._tmux.run_async`, with a docstring naming why (a timeout must not touch
   the shared control client). It is a gateway-compliant method, so
   `tests/test_no_raw_tmux.sh` is unaffected.
   **`.aitask-scripts/lib/tmux_exec.py`**: `TmuxClient.run_async` currently
   kills and reaps the child only on `TimeoutError`, so a cancelled call (the
   server's `close()` cancelling a tick mid-read) returns with the child still
   running. Add an `except asyncio.CancelledError:` branch: `proc.kill()`
   (suppress `ProcessLookupError`), reap with a suppressed `await proc.wait()`
   (a second cancellation still leaves the child killed), then re-raise. This
   fixes every caller of the gateway, not only this one.
4. **`.aitask-scripts/monitor/status_protocol.py`**
   - `StreamFrame.options: dict | None = None`, omitted from the member form when
     `None`.
   - Add `"options"` to `TOP_LEVEL_MEMBERS`. The encoder's diff uses
     `new.get(name) != old.get(name)` and never emits a removal of an optional
     member; snapshots carry the truth.
   - Add `OPTIONS_SCHEMA = {ts: REQ _v_ts, ttl: REQ _v_num, age: REQ _v_num,
     values: REQ _v_map(_v_str(), _v_str(MAX_TEXT_CHARS))}`, and add `"options":
     (OPT, _v_object(OPTIONS_SCHEMA))` to `snapshot` and `delta`.
   - Handle the member in `_frame_members`, `frame_from_members`, and
     `StreamState.apply` (via `msg.get`), and add a `StreamState.options`
     property.
   - Add `options_member(ts, ttl, age, values)`, which drops invalid entries, and
     `snapshot_options(msg, sample_age, *, expire=True) -> msg`, which sets
     `age`. With `expire=True` (every real reply), it drops `options` once
     `age ≥ ttl`. With `expire=False` (only the worst-case size check), it
     **keeps** the member and only substitutes the age.
   - Every `age` and `ttl` goes through `_round_s` (3 decimals). The server's
     `ttl` is at most `2 × 60 + 0.5`, and an expired sample is dropped, so any
     `age` a reply can carry encodes in at most 7 characters.
   - Add `WORST_CASE_OPTIONS_AGE = 99999.999` (9 characters), the value the
     worst-case size check encodes with.
5. **`.aitask-scripts/monitor/status_server.py`**
   - Add `OPTION_READ_TIMEOUT = 0.5`, plus `self._published_options: dict | None`
     and `self._published_options_at: float | None`.
   - `async _read_server_options()` returns a candidate sample: it records
     `t0 = self._clock()` and the wall clock, gathers the subprocess reads,
     filters the values, and sets `age = clock() − t0`. It returns
     `(candidate, t0)`.
   - In `_tick_locked`, after `commit_snapshots` succeeds:
     `candidate, t0 = await self._read_server_options(); gen =
     self._commit(options=(candidate, t0))`.
   - `_commit(options=None)`:
     - builds the frame with the candidate if given, else with
       `self._published_options`;
     - runs the existing adopt-after-encode sequence;
     - only after `self._encoder = encoder`, stores the candidate and `t0`;
     - routes its worst-case check through `snapshot_options` with
       `WORST_CASE_OPTIONS_AGE` and **`expire=False`**, so the size-check frame
       keeps the sample and reserves the widest `age` any later reply can carry.
       Expiry applies only to actual replies (`_snapshot_for`). A reply whose sample ages after the commit therefore never
       exceeds the size the commit proved, and every later subscribe stays
       answerable.
   - `_snapshot_for` calls `snapshot_options` with `age = clock() −
     _published_options_at`.
   - The partial refresh calls `_commit()` with no candidate.
6. **`.aitask-scripts/monitor/status_client.py`**
   - Inject `clock` (default `time.monotonic`) if the client has none.
   - Add `_options_fresh_until`: set in `_on_applied` before the early return,
     and reset on a fallback switch or a new link.
   - Add `shared_server_option(name)`, list it in `READ_SURFACE_NAMES`, and add
     it to the docstring.
7. **Spec**: update `aidocs/framework/monitor_status_protocol.md`.
   - Add `options` rows to the `schema:message snapshot` and `delta` tables, and
     a new `<!-- schema:object options -->` table.
   - Add a "Top-level members" bullet:
     - a key is present only when its read succeeded in this tick;
     - a receiver may rely on the sample for `ttl − age` after receipt, and only
       as a trigger: it re-reads before adopting;
     - snapshots carry a send-time `age` and omit an expired sample;
     - partial refreshes never renew it.
   - In "Ticks", describe the subprocess reads after the capture, the 0.5 s
     timeout, and publication only with an adopted generation.
   - In the minimonitor consumer section, describe the latency with the real
     cadence, the expiry, the listener and fallback.
   - Regenerate `tests/fixtures/monitor_status/basic.jsonl` with
     `python3 tests/lib/monitor_status_scenarios.py --write`, after adding to the
     scenario a sample with a value change and one with an omitted key. Add the
     matching coverage-table rows.
8. **Bench switches.** Add these to `ABLATIONS` in
   `aidocs/benchmarks/monitor_cpu/mm_probe.py`:
   - `r1` is the matched **pre-change producer and client**. It is server-side
     in `srv_probe.py`: `StatusServer._read_server_options` is patched to return
     `(None, None)` with no tmux call, and `_commit` then never publishes
     `options`. The wire matches pre-change, and the client, seeing no member,
     polls on its timer only, with the listener inert.
   - `r1c` is **client-only attribution**, in `mm_probe.py`:
     `MonitorClient.shared_server_option` returns `(False, "")`. The server still
     reads, sends and the client decodes the sample, but the listener is inert and
     the timer polls at the old cadence.
   - Add `_read_server_options` to `srv_probe.py`'s patch-site list and its timed
     sites, and `shared_server_option` to `mm_probe.py`'s.
   - Add the rounds file `aidocs/benchmarks/monitor_cpu/rounds_t2522.json`:
     - **CPU rounds (`launch probe0`, counters off, matched as t2445):** per
       workload (quiet, changing), one round `[r1 baseA, impl, r1c, r1+a3f+a3k
       (same-round bound), r1 baseB]`, with 12 agents, 8 clients and `--frozen`.
     - **Instrumented check (`launch probe1`, counters on, separate round, quiet
       only):** `[r1, r1c, impl]`. It is used only for `show-options` fork counts
       per client-minute (`CountingPopen`, by `fork_label`) and the server's
       `_read_server_options` wall/CPU time. Its CPU figures are not used for
       the saving.
9. **Results**: write `aidocs/benchmarks/monitor_cpu/results_t2522.md` and add an
   index line to the README.
   - **Main saving:** `r1` − impl, per client and whole-arm, including the server
     and tmux columns.
   - **Attribution:** `r1c` − impl is the client saving, and `r1` − `r1c` is the
     server cost.
   - **Bounds:** compare against the same-round and the t2445 `a3f,a3k` bounds.
   - **Cadence check (from the probe1 round):** `r1` and `r1c` must show the old
     ≈40 `show-options` forks per client-minute and impl ≈0; otherwise the
     attribution is void.
   - Also report the options read time per server tick and the host scaling.

### Post-phase (risk mitigations)

10. **live-server-options**: add a live case to
    `tests/test_monitor_status_server_live.py`, using that file's harness: a real
    `StatusServer` on a scratch tmux socket.
    - Set both options with `set-option -s` and assert the next tick's delta
      carries them in `options.values`.
    - Set a garbage value (tab-laden and over `MAX_TEXT_CHARS`) and assert the
      tick still commits (`gen` advances) with that key omitted.

    This is the one real-server proof of the subscribed path.

## Verification

- **Existing minimonitor tests:** `python3 tests/test_minimonitor_shared_filter.py`
  (including the stale-read race test, its negative control and the quit tests),
  `tests/test_minimonitor_shared_key_hints.py`,
  `tests/test_minimonitor_key_hints_modes.py`, and the two `*_live.py` shared
  tests.
- **New `tests/test_minimonitor_shared_option_stream.py`.** It uses the real app,
  a fake monitor with `shared_server_option`, and a `tmux_run_async` that counts
  calls. It checks:
  - a steady tick that is synced, with a fresh sample equal to the local value →
    **0** `show-options` calls;
  - a peer's filter change in the sample → 1 read → adopted. The same for the
    key-hint mode;
  - a stale sample after our own publish → the read happens and does not revert
    the change;
  - a failed publish while the sample holds another value → the reconciling read
    adopts it;
  - an unknown or expired sample, or no method at all → a read on every tick;
  - an unsynced filter → an unconditional read;
  - the listener: with a known, differing sample → a read without a tick; with
    an unknown sample → **no** read;
  - **negative control:** with `kick_read_if_stale` patched to always read, the
    steady-tick assertion fails.
- **Server, `tests/test_monitor_status_server.py`, fake monitor, injected clock:**
  - a tick fills `options` from `tmux_run_subprocess_async`, and **never** calls
    the control path (`tmux_run_async`) for options;
  - a failed read omits its key;
  - a garbage value never fails the tick;
  - **a stalled read** (sleeps past the timeout) → the tick commits within
    capture + 0.5 s, its pane updates are in that tick's delta, and the key is
    omitted;
  - **a forced commit failure** (the encode of the next delta raises) → the
    encoder and the published sample both stay on the previous generation. A
    following partial refresh's delta carries no `options`, and a resync
    snapshot carries the previous sample, with `age` measured from that
    sample's read;
  - **after a tick, with the clock advanced past `ttl` and no successful tick**
    → `_snapshot_for` omits `options` and keeps the generation `ts`; before
    expiry it carries the send-time `age`.
- **Gateway, `tests/test_monitor_core*` or the server test:**
  `tmux_run_subprocess_async` dispatches to `TmuxClient.run_async`, never to the
  control backend.
- **Cancellation:** `TmuxClient.run_async`, with `_launch` patched to run a
  long `sleep` in the test's scratch area. Cancel the call, then assert that the
  `CancelledError` propagates **and** the child is dead and reaped (its
  `returncode` is set and the pid is gone). The pre-fix control is the same test
  without the branch, where the child is still alive. Server side: `close()`
  while a full tick is pending in `_read_server_options` (a stalled fake read
  through the real gateway) leaves no child process behind.
- **Snapshot size bound:** extend the existing snapshot-size test in
  `tests/test_monitor_status_server.py`. Build a frame whose worst-case reply is
  at the line limit with a sample committed at `age` 0.1, then age the clock to
  just under `ttl`, e.g. 4.999 with `ttl` 6.5, which is the case the reviewer
  reproduced. Assert that:
  - the **size-check frame contains `options`** with the worst-case age;
  - its encoded length is **≥** the aged reply's;
  - `_snapshot_for` still encodes.

  Controls:
  - a check reserving only the commit-time `age` would have accepted a frame
    whose aged reply fails;
  - a check that applied expiry (`expire=True`) to the size-check frame would
    have dropped the member.
- **Client, `tests/test_monitor_status_client.py`, injected clock:**
  - a sample is known until `ttl − age` after receipt;
  - **a live stream whose full ticks stop succeeding** (deltas without `options`,
    plus pings) → unknown after expiry, so the app polls;
  - a resync snapshot without `options` → unknown;
  - a fallback switch → unknown.
- **Protocol and surface tests:**
  - `tests/test_monitor_status_protocol.py`: the spec tables, `options`
    encode/diff (absent → present → unchanged), a snapshot without `options`
    decodes to `None`, and `options_member` drops garbage;
  - `tests/test_monitor_status_recording.py`: the fixture is byte-identical;
  - `tests/test_monitor_client_surface.py`: if it scans only the apps, add
    `shared_server_option.py` to its scanned files;
  - `bash tests/test_no_raw_tmux.sh`.
- **Whole suite:** `bash tests/run_all_python_tests.sh`; read the verdict on the
  last line.
- **Bench:** after the commit (the template is HEAD), run `bench.py snapshot`,
  `run_matrix.py --only-extra --extra rounds_t2522.json` (CPU rounds plus the
  probe1 check), and `summarize.py --out B/out --groups --pair …`. Report the
  saving against the `a3f,a3k` bound, with the cadence check.

## Post-implementation

Step 9 (Post-Implementation): review, commit and archival per the shared workflow.

## Risk

### Code-health risk: medium
- The new `options` wire member spans the codec, encoder, `StreamState`, the spec's pinned tables and the committed fixture. A validation slip could fail every server tick at encode time or break decoding for all subscribers (monitor, minimonitor, applink) · severity: medium · → mitigation: inline post-phase live-server-options
- The server now publishes producer-side state (the sample) beside the encoder generation, so they must move together · severity: low · → mitigation: none (atomic publication and the forced-commit-failure test are in the plan)
- The cancellation branch in `TmuxClient.run_async` changes a gateway every async caller uses. A cancelled call now kills its child instead of leaving it running, which is the intended direction but is visible to every caller · severity: low · → mitigation: none (the cancellation test with its pre-fix control is in the plan, and the whole suite runs)
- The update listener runs app code from the `MonitorClient` reader task. A failure there is only logged, and the tick re-runs the same check · severity: low · → mitigation: none (tick backstop in the design)

### Goal-achievement risk: low
- The measured saving lands below the `a3f,a3k` bound by construction: the server adds two forks per tick, and reads still happen on each change and at startup · severity: low · → mitigation: none (the re-measurement reports it, with the `r1c` attribution and the probe1 cadence check)

### Planned mitigations
- name: live-server-options · timing: inline post-phase · inline_risk: low · added_complexity: low · addresses: code-health risk 1 (a wire-member slip failing ticks or decoding) · what: a live `StatusServer` test on a scratch tmux socket — the options are carried in the delta, and a garbage value is omitted without failing the tick

## Post-Review Changes

### Change Request 1 (2026-12-15 19:40)
- **Requested by user:** three forwarded review concerns: (1) an `options`
  sample that alone pushes the delta / worst-case snapshot over
  `MAX_SERVER_LINE_BYTES` fails the whole generation; (2) the option reads can
  hold the producer lock past the stated 0.5 s, because `TmuxClient.run_async`
  starts its timeout after launch and then waits for kill + reap (reproduced:
  0.78 s with a 0.28 s launch delay); (3) the reads run even with no minimonitor
  subscribed.
- **Changes made:**
  - (1) Verified. `_commit` now encodes through `_encode_generation` and, on
    `FramingError` with a sample present, commits the same frame without
    `options` and clears the published sample, so snapshots omit it and clients
    expire the held one within its `ttl`. New test
    `OptionsSizeBoundTests.test_a_sample_that_alone_overflows_is_dropped_not_the_generation`,
    which includes an in-test control proving that the frame with the sample
    does not fit.
  - (2) Verified. `_read_server_options` now waits with
    `asyncio.wait(..., timeout=OPTION_READ_TIMEOUT)` measured before launch.
    Reads still pending are cancelled and parked in `_option_stragglers`, whose
    kill + reap finishes in the background. `close()` cancels and awaits them,
    then clears the set. New test `OptionsDeadlineTests` covers a 0.28 s launch
    delay and a 0.3 s reap delay: the wait stays under 0.75 s and the children
    are dead after `close()`.
  - (3) Verified: `subscribe` carries no client kind, so the fix needs a wire
    field. Per the reviewer's "follow-up" disposition, it is recorded as t2547.
  - Docs: in `monitor_status_protocol.md`, the "Ticks" bullet gives the deadline
    semantics, a new "The sample never costs a generation" bullet describes the
    fallback, and the consumers section gives the degraded-latency bound.
- **Pre-fix controls:** both new tests fail against the previous implementation
  (`gather` with no deadline: 1.086 s; commit with no fallback: error instead of
  delta). Scratch script: `prefix_control2.py`.
- **Files affected:** `.aitask-scripts/monitor/status_server.py`,
  `tests/test_monitor_status_server.py`,
  `aidocs/framework/monitor_status_protocol.md`.

### Change Request 2 (2026-12-16)
- **Requested by user:** forwarded concern: `close()` cancelled the
  already-cancelled overdue reads again. A second cancel landing while the
  gateway awaits `proc.wait()` aborts the reap (`suppress(BaseException)` and
  then re-raise), so `close()` could return with the PIDs still in `/proc` and
  `returncode` None (reproduced in 1 of 6 runs).
- **Changes made:**
  - Verified. `close()` now only awaits `_option_stragglers` and never cancels
    them again.
  - The same race existed between the deadline's single cancel and the
    gateway's own timeout reap, because both were 0.5 s. Each read therefore
    passes a later backstop, `OPTION_GATEWAY_BACKSTOP = 2 × OPTION_READ_TIMEOUT`,
    to the gateway, which leaves the deadline's one cancel as the only cleanup
    route.
  - New deterministic test
    `OptionsDeadlineTests.test_close_during_the_reap_waits_for_it`: a started
    server, a real subscriber, the real gateway and production timeouts, with a
    0.3 s observed reap. It asserts every reap completed before `close()`
    returned. Pre-fix control (the second cancel restored) fails 2/2
    (`prefix_control3.py`).
  - The earlier close test now patches the backstop as well.
- **Files affected:** `.aitask-scripts/monitor/status_server.py`,
  `tests/test_monitor_status_server.py`.

## Final Implementation Notes
- **Actual work done:** implemented as planned.
  - The status server samples `@aitask_minimonitor_filter` and
    `@aitask_minimonitor_key_hints` once per full tick through two subprocess
    reads (`TmuxMonitor.tmux_run_subprocess_async`, never the control
    connection).
  - It publishes them as the optional `options` member `{ts, ttl, age, values}`
    together with the adopted generation. Snapshots re-age it at send time and
    drop it once expired.
  - `MonitorClient.shared_server_option(name)` reports a sample as known only
    while it is fresh (`ttl − age`, capped at 180 s). Only an applied `options`
    member renews it.
  - The minimonitor treats the sample as a trigger
    (`SharedServerOption.kick_read_if_stale`): it reads only on a mismatch, an
    unknown sample, or before the filter's first read. An update listener runs
    the same check as soon as a delta carrying `options` is applied.
  - `TmuxClient.run_async` now kills and reaps its child on cancellation.
  - Spec, fixture, bench switches (`r1`, `r1c`, `rounds_t2522.json`) and tests
    landed as listed in the plan. The user-facing minimonitor reference and
    how-to pages were corrected: they still said every minimonitor reads on
    every refresh.
- **Deviations from plan:**
  - The `options` read is bounded by the server's own deadline (`asyncio.wait`,
    0.5 s from before launch). The gateway gets a later backstop
    (`OPTION_GATEWAY_BACKSTOP`), and abandoned reads finish their kill and reap
    in `_option_stragglers`, which `close()` awaits without cancelling again.
  - A generation that fits only without its sample is committed without it.
  - Both changes came from review (Change Requests 1–2).
  - The bench re-measurement (`results_t2522.md`) runs after this commit,
    because `bench.py snapshot` builds its template from `git HEAD`.
- **Issues encountered:**
  - `RealProducerCase` would have forked a real `tmux show-options`, so it now
    stubs `tmux_run_subprocess_async`.
  - The `srv_probe` commit wrapper and the `mm_probe` `a3f` lambda needed
    `*a, **k`.
  - The client-surface scan could not see `self._app._monitor`, so its
    extractor was extended.
  - `minimonitor_app.py` waited for t2528 to land.
  - The full suite reported 3 failures, all unrelated: a collection-count race
    caused by editing a test file mid-run, plus two timing flakes under load.
    All pass in isolation and in full-module runs.
- **Key decisions:**
  - The sample is never adopted, only used to decide whether to read, so all
    t2418 guards are unchanged and no state that t2422 must remove was added.
  - Latency: a peer's change is adopted within one server period (interval +
    tick duration) plus one tmux read. When no sample is published, it is
    adopted one client tick after the held sample expires (about `ttl`).
    Fallback mode is unchanged.
  - Monitor-only and applink deployments still pay 2 forks per server tick:
    follow-up t2547.
- **Documentation review:**
  - `aidocs/framework/monitor_status_protocol.md`, `aidocs/framework/tmux_gateway.md`
    and `aidocs/benchmarks/monitor_cpu/README.md`: level=findings:1 (the page
    sets no depth; left as is, because `aidocs/` design docs sit outside the
    site's reader-level model), prose=ok, reader=not-run(untagged), claims=ok.
  - `website/content/docs/tuis/minimonitor/reference.md` (advanced) and
    `how-to.md` (intermediate): level=ok, prose=ok,
    reader=not-run(not-beginner), claims=ok.
  - No pages were deleted or renamed.
- **Upstream defects identified:**
  - `.aitask-scripts/lib/tmux_exec.py:833 — TmuxClient.run_async's reap after kill (timeout and cancellation branches) is aborted by a further cancellation, so a caller that cancels twice can return before the child is reaped (the status server now avoids this by cancelling once and awaiting)`
