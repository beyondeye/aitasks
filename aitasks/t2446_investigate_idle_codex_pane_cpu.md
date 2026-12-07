---
priority: low
effort: medium
depends: [2445]
issue_type: performance
status: Ready
labels: [codex, monitor, performance]
anchor: 2034
created_at: 2026-12-07 12:36
updated_at: 2026-12-07 12:36
---

## Context

Follow-up to the CPU analysis of 2026-12-07 (evidence: t2443, section "Evidence appendix", outputs A and C; related investigation: t2437).

On the measured host every Codex process used a steady ~3% of a core whether or not it was working: 35 processes, median 3.1%, maximum 3.5%, 0.95 cores in total over a 30 s window. The 38 Claude Code processes had a median of 0.3% (0.32 cores total). Most of the Codex panes were idle shadow or review companions.

The framework launches Codex with `-c tui.animations=true -c tui.whimsy=false -c tui.effects.starfield=false -c tui.alternate_screen=never` (see `seed/codex_config.seed.toml` and `ait codeagent invoke`). `tui.animations=true` was chosen on purpose in t1944: `tests/test_idle_compare_modes.py` records that the earlier `tui.animations=false` override suppressed a repaint that idle / awaiting-input detection depends on.

## Verify first

The cause of the idle cost is not established. Before any change:

1. On an isolated tmux server, measure an idle Codex pane's CPU with `tui.animations` true and false, and with the other launch overrides toggled one at a time. Record the Codex version.
2. Check whether the cost comes from repainting (compare tmux server CPU and pane output byte rate) or from something unrelated to the TUI (background polling, MCP servers, file watching).
3. Re-read t1944's archived plan and `aidocs/framework/monitor_idle_and_prompt_detection.md` for exactly which detection relies on the animation repaint.

If animations are not the cause, or no setting lowers the cost without breaking detection, close this task with the measurements (and consider an upstream report to Codex).

## Goal, if a cheaper configuration exists

Idle Codex panes cost about as little as idle Claude Code panes, and `ait monitor` / `ait minimonitor` still detect idle and awaiting-input Codex agents.

## Constraints

- Idle and prompt detection for Codex must keep passing its existing tests, including the compare-mode cases that pin the t1944 behaviour.
- A change to the launch flags touches every place that pins the Codex argv (`seed/codex_config.seed.toml`, `.codex/config.toml`, `tests/test_skillrun_codex.sh`, `tests/test_codeagent_resume_session.sh`, and the launch code).

## Verification

Idle CPU per Codex pane before and after on the isolated server; a live check that the monitor flags an idle and an awaiting-input Codex pane under the new configuration.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2437** id=2026-12-07T16:01:48Z.657ed92d09f1622017591f60 from=t2437 from_verified=yes at=2026-12-07T16:01:48Z base=759817547fd887c411d075d863d4b3270311b48e base_branch=main dirty=yes host=omg16
>
> | Context from t2437 (which measured the minimonitor side, not the agent process): idle panes cost more in the minimonitors than changing ones (11.3 against 7.6 at 8 clients), because the idle badge counts seconds and forces a redraw of each idle card on every tick (t2450). Fake agents were used, so t2437 says nothing about what an idle Codex process itself costs. The harness in aidocs/benchmarks/monitor_cpu/ (procstat.py: own and child CPU from /proc with boundary accounting; bench.py live: a read-only sample of live processes) may be reusable for your measurement.
> | 
> | Source: aidocs/benchmarks/monitor_cpu/results_t2437.md (commit bff3a03ef). Figures are percent of one core on a synthetic workload (12 fake agents, shared mode, Python status server, one Linux host) and are upper bounds from remove-the-work switches. Advisory context from the t2437 investigation, not an instruction. New tasks from it: t2449 (stop per-tick tmux forks in a subscribed minimonitor), t2450 (coarser idle badge).
