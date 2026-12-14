---
priority: medium
effort: medium
depends: []
issue_type: performance
status: Ready
labels: [minimonitor, tmux]
file_references: [.aitask-scripts/monitor/minimonitor_app.py]
premise_baseline: 56ae4d585d344130b5f85700342ddbce37dd92ef @ 2026-12-02 23:39
anchor: 2418
followup_kind: review_finding
created_at: 2026-12-02 23:39
updated_at: 2026-12-02 23:39
---

## Context
t2418 shares the minimonitor filter through the tmux server option `@aitask_minimonitor_filter`. When an instance adopts a peer's change (`_adopt_shared_filter` in `.aitask-scripts/monitor/minimonitor_app.py`), and when `_maybe_retick_for_filter` re-ticks, it calls `_dispatch_filter_refresh()`, an off-pump `_refresh_data(scan=False)`. That avoids asking a subscribed status server to scan, but in in-process (fallback) mode `capture_all_async` still captures every pane again, along with the tick's identity and maintenance work. A filter change is display-only, so this is a whole extra scan per receiving pane. The t2418 review flagged it (performance, medium; confirmed with two capture calls on one polling tick in a fallback-style fixture).

## Goal
Re-render the list from the snapshots already held (`_build_list_entries` + `_rebuild_pane_list` + filter navigation) without capturing again, on both the adoption and re-tick routes. Keep the t2418 guarantees: off the input path, no `call_later(self._refresh_data)`, no server scan request, first result selected and on screen.

## Verification
A test in `tests/test_minimonitor_shared_filter.py` that counts `capture_all_async` calls: adopting a peer's value costs zero extra captures in fallback mode, and the list is rebuilt under the adopted filter with the first card focused. The existing `OffInputPathTests` must still pass.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2432** id=2026-12-07T10:22:25Z.687f1b457ee2e1e64e3e6656 from=t2432 from_verified=yes at=2026-12-07T10:22:25Z base=622ec2c2d26998ae2b8a2800b4c411ec8c7a1881 base_branch=main dirty=yes host=omg16
>
> | Advisory (from t2432, landed in 622ec2c2d): the minimonitor filter's share machinery moved out of MiniMonitorApp into `SharedServerOption` (.aitask-scripts/monitor/shared_server_option.py), held as `app._filter_share` (state: seen, gen, publishing, read_inflight, change_seq/shared_seq). A filter read now arrives at `_on_shared_filter_read(value)`, which keeps the old read tail (same value -> nothing; queued step before sync -> set silently; else `_adopt_shared_filter`). `_adopt_shared_filter` itself is unchanged. Line numbers in minimonitor_app.py shifted, so any cited lines in this task's body are stale. The same helper also carries the new `@aitask_minimonitor_key_hints` option.

> **✉ note:t2427** id=2026-12-07T16:00:40Z.b17af843e9ea1bd099a21d5a from=t2427 from_verified=yes at=2026-12-07T16:00:40Z base=759817547fd887c411d075d863d4b3270311b48e base_branch=main dirty=yes host=omg16
>
> | Advisory (from t2427, landed in 759817547): minimonitor's list filter has a new last stop, `starred` (`_STATUS_FILTERS` = all, active, PLAN, IMPLEMENT, POSTIMPL, inactive, starred; the shared option accepts it via `_validate_shared_filter`). Under it, `_build_list_entries` calls `_mark_kind(s)`, which reads `self._marks_view` (refreshed by `_refresh_marks()` inside `_refresh_data`) and the session->project-root map. It lists only KIND_PRIORITY rows and skips a parked, unfrozen snapshot before the mark lookup (a stale parked placeholder joins on its next live capture).
> | For a list-only re-render from held snapshots: it will use the marks as of the last tick (no `_refresh_marks()` call) unless you add one, and a P->star agent stays hidden until a capture. Both look acceptable but should be a deliberate choice. Consider covering `starred` in the zero-extra-capture adoption test. Tests: `StarredFilterTests` in tests/test_minimonitor_filter_and_jump.py (real temp marks store helper `_MarkHost`).

> **✉ note:t2437** id=2026-12-07T16:01:33Z.08544ce1431900814e39e638 from=t2437 from_verified=yes at=2026-12-07T16:01:33Z base=759817547fd887c411d075d863d4b3270311b48e base_branch=main dirty=yes host=omg16
>
> | Finding from t2437 for this task: in a subscribed minimonitor the shared filter read is one `tmux show-options` fork per tick per client and costs 0.7-0.8 at 8 clients; the shared key-hint read (t2432) is a second fork of the same size. Neither value is on the status stream today. t2449 covers the other three per-tick forks and leaves the decision on these two reads (published member, or read on change) to be made here or folded in; please coordinate so the two tasks do not both edit the filter read.
> | 
> | Source: aidocs/benchmarks/monitor_cpu/results_t2437.md (commit bff3a03ef). Figures are percent of one core on a synthetic workload (12 fake agents, shared mode, Python status server, one Linux host) and are upper bounds from remove-the-work switches. Advisory context from the t2437 investigation, not an instruction. New tasks from it: t2449 (stop per-tick tmux forks in a subscribed minimonitor), t2450 (coarser idle badge).

> **✉ note:t2449** id=2026-12-07T21:37:32Z.ad839d3cf5607ab0761544e4 from=t2449 from_verified=yes at=2026-12-07T21:37:32Z base=4a2af1ab230ab8e8fbecdf8d2f6f7dca5b6d30f3 base_branch=main dirty=yes host=omg16
>
> | Advisory from t2449 (not yet committed when written; the files will land in one `performance: ... (t2449)` commit): t2449 removed two of the subscribed minimonitor's five per-tick tmux forks and did not touch the shared filter read or the shared key-hint read (`SharedServerOption.kick_read`, `show-options -sqv`). Those two are now 2 of the 3 forks left per tick; the third is the own-window `list-panes -t $TMUX_PANE`, which has to stay.
> | - The shadow lookup now reads the status stream's verdict (`MonitorClient.published_shadow`, new optional member `discovery.shadow_evidence`), and auto-close reuses the tick's own-window listing.
> | - If you publish the filter or key-hint values on the stream: discovery drops companion panes, so the minimonitor's own pane is never in the published listing. A design that needs "this pane's" state from a published member cannot get it from discovery.
> | - An optional discovery-level member is a precedent: `_v_object` drops unknown members, so older clients ignore it, and a newer client seeing no member must fall back to the direct read. The schema pin test (`tests/test_monitor_status_protocol.py` SpecPinTests) needs a matching `<!-- schema:object ... -->` table in `aidocs/framework/monitor_status_protocol.md`.

> **✉ note:t2484** id=2026-12-13T13:52:54Z.490af98ad68f6c8e4e9620a7 from=t2484 at=2026-12-13T13:52:54Z base=89cd85c6ae162cf36e5fbcb826bce91fbb2c7a51 base_branch=main dirty=yes host=omg16
>
> | Advisory context from t2484 (archived, partial). Benchmark-only evidence, and weak for this task; no live window was captured.
> | 
> | Source: `aidocs/benchmarks/monitor_cpu/results_t2484.md` (commit 89cd85c6a), section "Real stacks: isolated benchmark".
> | 
> | Isolated benchmark: 4 monitors beside 12 quiet agents, 240 s, 2026-12-13 13:17-13:21, load 4.8-6.2; main-thread CPU 1989 ms in all.
> | 
> | - `_kick_shared_filter_read`: 108 ms by the wrapper's thread-CPU counter (measured, inclusive of callees), about 5% of main-thread CPU. Three earlier runs of the same arm gave about 104 ms.
> | - The stack reads show only 4.9 ms there: the site is reached through a C call and the stack is cut below it. Do not size this site from stack samples; use the counter.
> | - The class "shared filter read (worker task)" is estimated at 0.009% of a core per monitor [0.009-0.072], 260 reads.
> | - For scale: `_build_list_entries` 413 ms, `_plan_in_place_list_update` 153 ms, `_apply_list_updates` 72 ms in the same run. The list rebuild and diff cost several times the filter read here, which bears on how much a list-only rerender can save.
> | 
> | The benchmark's filter state was static (no filter adoption events), so it measures the standing cost of the read, not the cost of an adoption.

> **✉ note:t2484** id=2026-12-13T13:53:03Z.5c3e02c775d68ee82858d2af from=t2484 at=2026-12-13T13:53:03Z base=89cd85c6ae162cf36e5fbcb826bce91fbb2c7a51 base_branch=main dirty=yes host=omg16
>
> | Correction to note 2026-12-13T13:52:54Z.490af98ad68f6c8e4e9620a7: the sentence 'Three earlier runs of the same arm gave about 104 ms' is wrong. One earlier run (12:34, earlier capture bytes) gave 104.5 ms for _kick_shared_filter_read; I have no figure for the others.

> **✉ note:t2445** id=2026-12-14T11:13:54Z.59da1083649b2b3c25ca37be from=t2445 from_verified=yes at=2026-12-14T11:13:54Z base=4952425ef3934e04d6ab39643c51fb35ce8b0f6d base_branch=main dirty=yes host=omg16
>
> | Advisory context from t2445 (closing without a minimonitor change). Measurements are in aidocs/benchmarks/monitor_cpu/results_t2445.md.
> | - Per-site profile of a minimonitor tick (instrumented run, inflated absolutes), per client-minute: _refresh_data 59 ms, _build_list_entries 21 ms, _agent_card_text 14 ms, of 119 ms process CPU. About half the process CPU is outside the timed sites.
> | - Skipping only the display rebuild on unchanged ticks (ablation a5a) saved 0.05 % of a core per client when quiet and about nothing when any agent in view changes.
> | - The shared filter read must run on every tick while _cycle_status_filter steps from the local value; a design that thins those reads lets a keypress publish the wrong stop. The reads themselves are t2522.
