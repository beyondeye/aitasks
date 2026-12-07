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
