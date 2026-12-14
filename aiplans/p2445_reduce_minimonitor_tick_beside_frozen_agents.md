---
Task: t2445_reduce_minimonitor_tick_beside_frozen_agents.md
Base branch: main
Output branch: main
---

# t2445 — Reduced tick beside a frozen agent (small D1)

## Context

The measurement phase is done and committed (`72eef9496`,
`aidocs/benchmarks/monitor_cpu/results_t2445.md`). What it found:

- A minimonitor beside a frozen agent does exactly a live monitor's tick. On
  this host 62 of 82 monitors are in that position, at about 0.46 cores.
- Skipping those ticks entirely (`a11`) removes 0.27 % of a core per monitor
  on the bench: 0.13 own CPU and 0.14 for the 3 tmux forks.
- The general designs do not replace it: skipping unchanged ticks saves about
  nothing while any agent in view is busy.

The user chose a **deliberately small** D1, plus a separate general task for
the shared-option reads (created: t2522).

**This plan replaces the dormancy state machine reviewed earlier.** It adds no
input hook, no stream listener and no timer. It does not change the shared
filter or key-hint code.

## Design

Beside a frozen agent, in a window nobody views, most ticks skip the display
rebuild and the upkeep. They keep the three tmux queries a tick makes today.

| | Full tick (today, unchanged) | Reduced tick (new) |
|---|---|---|
| Own-window listing, identity confirmation | yes | yes, the same two statements |
| Shared filter read, shared key-hint read | yes | **yes, unchanged** |
| List, cards, gates, marks, capture read, maintenance, auto-close | yes | no |
| tmux forks | 3 | 3 |

**The shared reads stay.** A filter keypress steps from the local value once
the first read has answered (`_cycle_status_filter`). Skipping reads would let
a peer's change go unseen and make the next keypress publish the wrong stop.
With the reads kept, a peer's change is adopted within one tick as today, and
the adoption triggers a full refresh. The two forks go away for every monitor
when t2522 lands.

**So the saving is own CPU only.** The estimate is about 0.08 % of a core per
beside-frozen monitor on the bench, roughly 30 % of the `a11` bound. Step 0
measures it before any app code is written.

### When a tick may be reduced

**Armed by a completed full refresh.** While the app follows a frozen agent
and is subscribed, the full refresh issues its own-window listing in an
extended format: the same single query, plus `window_active_clients` and each
pane's `@aitask_frozen`. The refresh arms reduced ticks only if all of this
holds at its end:

- the listing validated, and the identity is confirmed;
- no client views the window (`window_active_clients` is `0`);
- the window holds exactly two panes: this one and the followed agent's;
- that pane's `@aitask_frozen` is non-empty and equals the `frozen_record_id`
  of the snapshot this refresh displayed;
- the own card shows frozen (`_own_frozen_state is not None`);
- the client is subscribed (`ClientMode.SERVER`), and no modal is open.

The refresh stores that listing as the **baseline**: window id, index, name,
pane ids, viewer count and the frozen values.

**Each reduced tick re-checks.** It issues the same extended listing and is
quiet only if the listing equals the baseline exactly, the client is still
subscribed and no modal is open. Otherwise the same tick runs the full
refresh.

Consequences:
- A change made right after the full refresh is caught by the first reduced
  tick: a pane swap, a new frozen record, a rename.
- A viewed window is never armed, so it is never probed twice. Its ticks stay
  at three forks.
- A tick that leaves the reduced phase issues the listing twice: once per
  transition.

**Bound.** At most 9 reduced ticks follow a full refresh
(`QUIET_FULL_REFRESH_EVERY = 10`), so a full refresh runs every 30 s at the
default tick. That keeps the upkeep alive.

**Any refresh request ends the reduced phase.** Every `_refresh_data` call
clears the budget and the baseline on entry: a key action, the scan worker, a
filter or key-hint adoption.

### How each task requirement is met

| Requirement | How |
|---|---|
| No visible staleness | A viewed window never has reduced ticks. After a client switches to an unviewed one, the next tick (≤ 3 s) is full. Until then the list can be up to 30 s old. This is the one accepted limit |
| Restore returns to normal cadence at once | Restore re-spawns the agent in the same pane and unsets `@aitask_frozen`. The next reduced tick sees the difference from the baseline and runs the full refresh: ≤ 1 tick, as today |
| Keyboard actions immediate, identity fresh | Actions are untouched. Identity is re-checked on every tick, so a confirmation is never older than one tick, as today |
| Shared filter and key hints fresh | Both reads run on every tick, as today |
| Timers accounted for | See the table below |

| Timer or periodic work | Effect |
|---|---|
| Refresh interval (`set_interval`) | unchanged: one timer, same period |
| Freeze/restore poll (`_FROZEN_POLL_INTERVAL`, 1 s) | unchanged. It runs only during a flow the user started in this pane, which needs a viewer |
| Frozen sitrep badge (`_kick_frozen_sitrep`) | kicked from full refreshes only: every 30 s while unviewed, every tick once viewed |
| Maintenance dispatch | from full refreshes only. A pass already runs once per tmux server (t2443) |
| Filter-sync and scroll-lock one-shots | unchanged: user flows |

### In-process (fallback) mode is excluded

In fallback the tick itself scans the panes, and a change is timestamped when
it is observed. Reduced ticks would distort other agents' idle times. All 82
live monitors are subscribed, so the exclusion costs nothing today.

## Steps

### 0. Measure a proxy first, then ask (`aidocs/benchmarks/monitor_cpu/` only)

The saving estimate fell when the shared reads were kept. So the achievable
figure is measured before any app code.

- **`mm_probe.py`: ablation `a12`.** On a timer tick beside a frozen agent, 9
  of every 10 ticks run only what a reduced tick would: both read kicks, then
  the withdraw-and-confirm of `_update_own_window_info`.
  - It counts `ticks_reduced`.
  - It sits in the existing wrapper, before `a11` and `a5b`, with the same
    flush check.
- **Two rounds**, quiet and changing, all arms concurrent,
  `--frozen --launch probe0`: `baseA`, `baseB`, `a12`, `a11`, `a3f,a3k`,
  `a3f,a3k,a12`.
- **Report** (`summarize.py --groups --pair`), against each workload's A/A
  floor:
  - `a12` per beside-frozen client and for the whole arm, and as a share of
    `a11` from the same round;
  - `a3f,a3k` minus `a3f,a3k,a12`: what D1 still saves once the option reads
    are gone. This is a **proxy** for D1's value after t2522, whose real
    implementation is pending;
  - host scaling as in `results_t2445.md`, with the t2462 halving;
  - activation from counters, by neighbour group.
- Append the section to `results_t2445.md` and commit the tooling and results.
- **Stop and ask the user**, with the table: implement steps 1–6, or close
  t2445 on the measurements. No app code before the answer.

### 1. Check the viewer signal on a real tmux server (one-off, before any app code)

The unit tests feed simulated viewer counts and the bench has no attached
client. Neither shows that `window_active_clients` sees a real viewer. A false
`0` would leave a viewed monitor rebuilding only every 30 s.

- **Setup.** A private socket (`tmux -L ait_t2445_vis_<pid> -f /dev/null`),
  with `TMUX` and `TMUX_PANE` stripped from every call. Only that server is
  killed at the end.
- **Query.** The exact one the app will issue:
  `list-panes -t <pane> -F OWN_WINDOW_QUIET_FORMAT`.
- **Cases.** Each is read for a window with two panes:

  | Case | Expected viewer count |
  |---|---|
  | Detached session | `0` |
  | A client attached directly, this window current | `≥ 1` |
  | The same client, another window current | `0` |
  | A client attached through a grouped session (`new-session -t`), this window current there | `≥ 1` |
  | That grouped client, another window current | `0` |
  | Two clients viewing the window, then one leaves | `2`, then `1` |

  The clients are real attached clients on a pty, not control-mode clients.
- **Also read:** `#{@aitask_frozen}` per pane, set on one pane and unset on
  the other.
- **Record** the tmux version and the table in `results_t2445.md`.
- **If any case reads a false `0`: stop and report.** The signal is then not
  usable as planned, and no app code is written on it.

### 2. Extended listing (`.aitask-scripts/monitor/minimonitor_app.py`)

Read first, as `CLAUDE.md` requires: `aidocs/framework/tui_conventions.md`,
`aidocs/framework/tmux_gateway.md`, `aidocs/framework/testing_conventions.md`.

- Add `OWN_WINDOW_QUIET_FORMAT`: `#{window_active_clients}`, a tab,
  `#{@aitask_frozen}`, a tab, then the existing `OWN_WINDOW_LISTING_FORMAT`.
  The new fields lead, so `window_name` stays last.
- Add `split_quiet_listing(stdout)`. It strips the two leading fields from
  every record and returns the remaining text, the viewer count and a
  `{pane_id: frozen value}` map.
  - It returns `None` when a record lacks the two leading fields, or when the
    records disagree on the viewer count.
  - A viewer field that is not all digits yields "unknown", which never arms.
    An old tmux expands an unknown format to an empty string.
- `parse_own_window_listing` and `OWN_WINDOW_LISTING_FORMAT` are **not
  changed**. The remaining text goes through the existing parser.
- `_update_own_window_info(self, *, quiet_facts: bool = False)`: with the flag
  it issues the extended format, splits, then validates as today. It stores
  this query's facts in `_own_window_quiet_facts`, or `None` on any failure.
- `_refresh_data` passes `quiet_facts=True` only while
  `_own_frozen_state is not None` and the mode is `SERVER`. Otherwise the
  query is byte-for-byte today's.
  - The mode is read with `getattr(self._monitor, "mode", None)`, so a test
    double without it never changes format.
  - Two suites build a `SERVER`-mode monitor
    (`test_minimonitor_startup_input_latency.py`,
    `test_minimonitor_tick_shadow_lookup.py`). Check whether either follows a
    frozen agent. If so, its fake answers the requested format.

### 3. The reduced tick (same file)

- Extract the body of `_refresh_data`'s `finally` (reset `_refresh_inflight`,
  `_maybe_retick_for_filter`, `_maybe_rerun_refresh`) into
  `_end_refresh_round()`.
- `_refresh_data`:
  - on entry, before its guards: `_quiet_ticks_left = 0` and
    `_quiet_baseline = None`;
  - at the end of a completed round: if every arming condition holds, store
    the baseline and set `_quiet_ticks_left = QUIET_FULL_REFRESH_EVERY - 1`.
    A round that returned early never arms.
- Add `async def _quiet_tick(self) -> bool`:
  1. Return `False` if `_refresh_inflight` is set, there is no monitor, the
     mode is not `SERVER` or a modal is open.
  2. Set `_refresh_inflight`. Withdraw `_own_identity_confirmed` **before the
     first await** (the t2227 rule).
  3. Kick both shared reads, exactly as the full refresh does.
  4. `ok = await self._update_own_window_info(quiet_facts=True)`.
  5. Quiet iff `ok` and this query's facts equal the baseline. **Only then**
     set `_own_identity_confirmed = True`. Otherwise it stays withdrawn, and
     the full refresh that follows confirms against its own listing.
  6. `finally: self._end_refresh_round()`, so a scan request or a filter key
     that arrived during the await is re-dispatched as after a full tick.
- `_tick_refresh`:
  ```python
  if self._quiet_ticks_left > 0:
      self._quiet_ticks_left -= 1
      if await self._quiet_tick():
          return
  await self._refresh_data(scan=False)
  ```

### 4. Tests (`tests/test_minimonitor_quiet_tick.py`, new)

Trace the fixtures of `tests/test_minimonitor_own_identity_renumber.py` and
`tests/test_minimonitor_shared_filter.py` before reusing them. Each wake cause
has a control that fails when its condition is removed.

- **Parser:** leading fields stripped; a tab in a name survives; a short
  record → `None`; an empty or non-digit viewer field → unknown.
- **Quiet:** conditions hold → no display rebuild, no capture read, one
  `list-panes` and two `show-options`.
- **Identity:** the confirmation is `False` while the reduced tick's query is
  awaited (mirrors `RefreshWithdrawsConfirmationTests`). It stays `False`
  after a failed query and after a non-quiet answer.
- **Wake, full refresh in the same tick.** Each cause is tested twice: on the
  first reduced tick after a full refresh, and between two reduced ticks.
  - a viewer appears;
  - `@aitask_frozen` emptied (restore);
  - the frozen value changed;
  - the followed pane swapped for another frozen pane;
  - a third pane;
  - window renamed;
  - window renumbered;
  - query failed.
- **Wake, other causes:** mode not `SERVER`; modal open; the 10th tick.
- **Viewed window:** with a viewer present over several ticks, every tick is
  full and issues exactly one `list-panes` and two `show-options`. No reduced
  tick is attempted.
- **Shared filter:** a peer publishes `PLAN` during reduced ticks. This
  monitor adopts it within one tick, and an immediate `Shift+Right` then
  publishes `IMPLEMENT`, not `active`. Control: with the reduced tick's read
  kick removed, the test fails.
- **Reset:** any `_refresh_data` call clears the budget and the baseline,
  including one the re-entrancy guard drops.
- **Rerun:** a scan request arriving during the reduced tick's await is
  re-dispatched.
- **Fallback negative control:** in-process mode never takes the reduced path
  and never issues the extended format.

### 5. Measure the implementation (`aidocs/benchmarks/monitor_cpu/`)

- Two templates:
  - **before:** `bench.py snapshot` of HEAD;
  - **after:** a second snapshot, with the changed framework file copied in
    from the working tree. The results record its sha256 and `git diff --stat`.
- One round per workload, all arms concurrent, `--frozen --launch probe0`:
  - before × 2 (the A/A floor) and after × 2;
  - before and after with `a3f,a3k` on both: D1's remaining benefit once the
    option reads are gone, the same proxy as step 0.
- One `probe1` arm on the after template for activation evidence
  (`summarize.py --profile`): beside-frozen clients show about 2
  `_build_list_entries` calls per minute against 20. Beside-live clients are
  unchanged.
- The bench has no attached client, so it cannot show the viewed-window case.
  Step 4's query-count test covers that.
- Append an "After the change" section to `results_t2445.md`, comparing with
  step 0's `a12` proxy.

### 6. Documentation

- `website/content/docs/tuis/minimonitor/reference.md`: one short paragraph
  beside the refresh and auto-close text. It says that a subscribed
  minimonitor beside a frozen agent, in a window no client views, rebuilds its
  display on every 10th tick and only checks its window and the shared
  settings on the others. Current-state wording
  (`aidocs/framework/documentation_conventions.md`).
- Run `python3 check_links.py --build` in `website/`.

## Verification

- Step 0: `summarize.py --selftest`, `run_arm.sh --selfcheck`; valid windows;
  pairs ≥ 75 % overlap; `a12` active only beside frozen agents.
- Step 1: every case of the viewer table reads as expected on the real tmux
  server, including the grouped-session viewer. The table is in
  `results_t2445.md`.
- `python3 tests/test_minimonitor_quiet_tick.py`, then the neighbouring
  suites: `test_minimonitor_own_identity_renumber.py`,
  `test_minimonitor_auto_close_guard.py`, `test_minimonitor_shared_filter.py`,
  `test_minimonitor_startup_input_latency.py`,
  `test_minimonitor_tick_shadow_lookup.py`.
- `bash tests/run_all_python_tests.sh` (includes the live minimonitor
  modules). Read the last line only.
- `bash tests/test_no_raw_tmux.sh`: the query goes through `tmux_run_async`.
- Restore latency: the "`@aitask_frozen` emptied" tests prove the full refresh
  runs in the same tick.

## Risk

### Code-health risk: medium
- The reduced tick is a second writer of `_own_identity_confirmed`, the flag
  that gates kills, keystrokes and launches (t2227). · severity: medium ·
  → mitigation: none (in-plan: it takes the same guard, withdraws before its
  first await, confirms only on an exact baseline match and is pinned by the
  identity tests of step 4)

### Goal-achievement risk: medium
- The saving is an estimate, and the bench reads own CPU about 3× lower than
  live monitors do. · severity: medium · → mitigation: inline post-phase
  live_before_after

### Post-phase (risk mitigations)
- **live_before_after:** record every monitor's own CPU with
  `live_series.py record --detach` for 10 minutes, and compare the
  beside-frozen group with this session's reading (0.60 % own, 0.146 %
  child). The comparison holds only for monitors started on the new code, so
  the results say how many those are.

## Step 9 reference

- **Step 0 answer "close":** Step 8 commits nothing further (the tooling and
  results are already committed in step 0), then Step 9 archives.
- **Step 0 answer "implement":** Step 8 commits the app change and tests as
  `performance:` (t2445), then the plan file. Step 9 archives.
- t2522 carries the general shared-option reads.

## Final Implementation Notes
- **Actual work done:** measurement only; the minimonitor was not changed.
  - Benchmark tooling under `aidocs/benchmarks/monitor_cpu/`: ablations `a11`
    (tick skipped beside a frozen agent) and `a12` (reduced-tick proxy) in
    `mm_probe.py`, with activation counters and a flush on skipped ticks;
    `client_meta` in `bench.py`; `summarize.py --groups / --pair / --profile`;
    `run_matrix.py --only-extra`; `rounds_t2445.json`.
  - `results_t2445.md`: standalone and incremental upper bounds for four
    designs, a per-site profile by neighbour group, the inproc baseline, host
    scaling, the proxy rounds and the decision.
  - t2522 was created for the shared-option reads (D4).
- **Deviations from plan:** step 0 of this plan ran; steps 1–6 did not. The
  user closed the task at step 0's go/no-go question. An earlier,
  measurement-only plan (commit `72eef9496`) preceded this one, and this plan
  replaced it after the user chose a small D1.
- **Issues encountered:**
  - Keeping the shared filter read on reduced ticks is required for
    correctness (`_cycle_status_filter` steps from the local value), and it
    cut the achievable saving from the 0.27 % bound to 0.08 % per monitor.
  - The bench reads own CPU about 3× lower than live monitors (0.18 % against
    0.60 %), so bench-scaled savings understate live ones. Child CPU agrees.
  - The first results draft said 44 valid windows; the count is 42. Corrected
    in the documentation review.
- **Key decisions:**
  - Closed without an app change: 0.05 cores at bench scale (0.16 under the
    live-ratio assumption) for 62 monitors does not justify a second writer of
    `_own_identity_confirmed`.
  - The post-phase `live_before_after` was not run: it measures an
    implementation that was not built.
  - A reduced-tick design, should the population grow, is specified in this
    plan and needs the step 1 viewer-signal check first.
- **Documentation review:** `aidocs/benchmarks/monitor_cpu/README.md` and
  `aidocs/benchmarks/monitor_cpu/results_t2445.md`: level=findings:1, prose=ok,
  reader=not-run(untagged), claims=ok. Unresolved finding on each: no `depth`
  level set; left as it is, because pages under `aidocs/benchmarks` carry no
  frontmatter and the level field is read on the site pages.
- **Upstream defects identified:** None
