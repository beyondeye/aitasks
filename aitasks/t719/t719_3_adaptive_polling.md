---
priority: medium
effort: medium
depends: [t719_2]
issue_type: performance
status: Postponed
labels: [performance, monitor, tui]
created_at: 2026-04-30 10:27
updated_at: 2026-06-01 11:56
---

## Context

Phase 2 of t719. Builds on `t719_2` (hot-path integration). Reduces tmux load further when agents are idle by ramping up the refresh interval, then snapping back to base on first change. Independent of the control-client architecture itself — operates on the existing `_last_change_time` deltas already maintained by `TmuxMonitor._finalize_capture`. Sibling auto-dep on `t719_2`.

## Key Files to Modify

- **MODIFY** `.aitask-scripts/monitor/tmux_monitor.py`
  - Track per-tick "anything changed since previous tick?" flag derived from `_last_change_time` deltas inside `_finalize_capture`.
  - Maintain a "consecutive-idle-ticks" counter that increments each tick where nothing changed and resets to zero on any change.
  - Expose `current_poll_interval(base: float) -> float` that returns `base * 2**min(idle_ticks // K, max_doublings)` where `K` and `max_doublings` come from config.
- **MODIFY** `.aitask-scripts/monitor/monitor_app.py`
  - Replace `set_interval(self._refresh_seconds, self._refresh_data)` with a re-arming `set_timer` driven by `self._monitor.current_poll_interval(self._refresh_seconds)`. After each refresh, schedule the next at the freshly-computed interval.
- **MODIFY** `.aitask-scripts/monitor/minimonitor_app.py`
  - Same swap of `set_interval` → re-arming `set_timer`.
- **MODIFY** `aitasks/metadata/project_config.yaml` (and the seed copy)
  - Add `tmux.monitor.adaptive_idle_doublings_max` (default `3` → up to 8× base).
  - Add `tmux.monitor.adaptive_change_resets` (default `true`).
  - Add `tmux.monitor.adaptive_idle_ticks_per_doubling` (default `5`).
- **NEW** `tests/test_adaptive_polling.sh` — unit-style test that drives synthetic snapshots through `_finalize_capture` and asserts interval doublings + resets.

## Reference Files for Patterns

- `.aitask-scripts/monitor/tmux_monitor.py:414-442` — current `_finalize_capture` implementation; the change-detection signal is `prev != compare_value` on line ~424. Hook the per-tick aggregate at the end of `capture_all_async` (line 495), not inside `_finalize_capture` (which is per-pane).
- `.aitask-scripts/monitor/tmux_monitor.py:702-740` — current `load_monitor_config` reads from `aitasks/metadata/project_config.yaml`. Extend it to read the three new keys with sensible defaults.
- `seed/project_config.yaml` — mirror new keys here so fresh installs get them.

## Implementation Plan

### 1. Per-tick change signal

Inside `TmuxMonitor`, add:

```python
self._idle_ticks: int = 0
self._tick_had_change: bool = False
```

Set `self._tick_had_change = True` from `_finalize_capture` whenever `prev != compare_value` (an actual content change). At the end of `capture_all_async` and `capture_all`:

```python
if self._tick_had_change:
    self._idle_ticks = 0
else:
    self._idle_ticks += 1
self._tick_had_change = False
```

### 2. Adaptive interval

```python
def current_poll_interval(self, base: float) -> float:
    if not self._adaptive_change_resets:
        return base
    doublings = min(self._idle_ticks // self._adaptive_idle_ticks_per_doubling,
                    self._adaptive_idle_doublings_max)
    return base * (2 ** doublings)
```

Defaults read in `__init__` from `load_monitor_config`'s extended return.

### 3. Re-arming timer in monitor_app.py

Replace:

```python
self.set_interval(self._refresh_seconds, self._refresh_data)
```

With:

```python
self._reschedule_refresh()

# elsewhere:
def _reschedule_refresh(self) -> None:
    interval = self._monitor.current_poll_interval(self._refresh_seconds) if self._monitor else self._refresh_seconds
    self.set_timer(interval, self._refresh_and_reschedule)

async def _refresh_and_reschedule(self) -> None:
    await self._refresh_data()
    self._reschedule_refresh()
```

### 4. minimonitor_app.py

Same pattern in `_start_monitoring` (line 205 in current file).

### 5. Config plumbing

Extend `load_monitor_config` (line 702) to read:

```yaml
tmux:
  monitor:
    adaptive_idle_doublings_max: 3
    adaptive_change_resets: true
    adaptive_idle_ticks_per_doubling: 5
```

Pass these as kwargs to `TmuxMonitor.__init__`.

### 6. Test (`tests/test_adaptive_polling.sh`)

Driver runs a Python helper that:
- Constructs a `TmuxMonitor` directly (no real tmux required for this logic-level test).
- Manually invokes `_finalize_capture` with synthetic content sequences.
- Asserts `current_poll_interval(3.0)` returns 3.0 initially, 6.0 after K=5 idle ticks, 12.0 after 10, 24.0 after 15, capped at 24.0 (max 3 doublings) thereafter, and snaps back to 3.0 after a change tick.

Skip if `tmux` is unavailable only if the test path also invokes capture (it doesn't in the unit-style test).

## Verification Steps

- `bash tests/test_adaptive_polling.sh` — passes locally on Linux.
- `bash tests/test_tmux_control.sh` (from `t719_1`) — still passes.
- `python3 aidocs/benchmarks/bench_monitor_refresh.py` (from `t719_2`) — still reports the speedup; the benchmark uses fixed N iterations at fixed-interval-equivalent so adaptive logic doesn't affect it.
- Manual smoke: launch `ait monitor` against an idle session; observe interval grow over ~30 seconds (visible via `--debug` log line if added, or by infrequent capture-pane subprocesses in `strace` / `dtruss`); type into an agent → next tick fires at base interval again.
- Deeper manual verification deferred to `t719_5`.
- `git diff --stat` confined to: tmux_monitor.py, monitor_app.py, minimonitor_app.py, project_config.yaml, seed/project_config.yaml, plus one new test.
- **No new whitelisting needed** (no new `.aitask-scripts/aitask_*.sh` helper). Confirm by `grep -rn "test_adaptive_polling" .claude/ seed/` returning nothing.

## Coordination — t1111 (monitor UI-thread offload)

t1111 (`ait monitor` UI-thread offload, decomposed into t1111_1..t1111_6) deliberately **deferred tiered polling** (full 200-line capture + ANSI render only for the focused pane; a minimal status probe for non-focused agents) to coordinate here rather than duplicate. When implementing this task, fold in that per-focus / tiered-capture idea (see `aiplans/p1111_monitor_ui_thread_offload_perf.md` "Deferred follow-ups"). t1111 lands the thread-offload + gate mtime-cache + sync-tmux removal on the existing full-capture loop; the capture-volume reduction is this task's lane.\n

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2437** id=2026-12-07T16:01:54Z.797f4ae34a2b784409bc3ea3 from=t2437 from_verified=yes at=2026-12-07T16:01:54Z base=759817547fd887c411d075d863d4b3270311b48e base_branch=main dirty=yes host=omg16
>
> | Context from t2437 for adaptive polling: with the shared status server, doubling the client tick (3 s to 6 s) saved 36-39% at 8 clients; update latency under the longer tick was not measured. Two things defeat an "anything changed since the last tick" test today: the server sends a delta on every tick even on quiet panes (growing idle time), and the idle badge counts seconds, so every idle card changes text each tick (t2450). In shared mode the scan itself is done once by the server (about 1.1 with 12 agents, flat in the number of clients), so slowing the scan saves little there; the per-client tick is where the cost is.
> | 
> | Source: aidocs/benchmarks/monitor_cpu/results_t2437.md (commit bff3a03ef). Figures are percent of one core on a synthetic workload (12 fake agents, shared mode, Python status server, one Linux host) and are upper bounds from remove-the-work switches. Advisory context from the t2437 investigation, not an instruction. New tasks from it: t2449 (stop per-tick tmux forks in a subscribed minimonitor), t2450 (coarser idle badge).

> **✉ note:t2450** id=2026-12-11T06:23:00Z.1679ef8a41a3c485d90ad772 from=t2450 from_verified=yes at=2026-12-11T06:23:00Z base=674723d9bc1bb2019f8e9099430ed59c22fe6f37 base_branch=main dirty=yes host=omg16
>
> | t2450 landed (code commit 674723d9b): the PROMPT/DONE/IDLE/ASKED? badge now shows 0s…59s, then whole minutes (1m…240m), then hours. The display-side "anything changed" test is no longer defeated on every tick by an idle card's seconds counter once the pane has been idle for 60 s: within each minute the badge text is identical.
> | 
> | Limits as of that commit: during a pane's first 60 s idle the badge still changes every tick, and once a minute after that; `idle_seconds` / `last_change` still change in every status-server delta, so an adaptive-polling decision based on deltas alone will still see "change" — compare rendered card text instead (minimonitor's `_plan_in_place_list_update` already does that per card). Advisory context, not an instruction.
