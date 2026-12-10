---
priority: medium
effort: medium
depends: []
issue_type: bug
status: Ready
labels: [minimonitor, monitor, tmux]
created_at: 2026-12-10 10:01
updated_at: 2026-12-10 10:01
---

## Symptom

The minimonitor lists one task twice whenever its `agent-*` window also holds a
plain interactive shell pane. Seen in a downstream project (thinking_app,
2026-12-10). Each of the four windows `agent-pick-630`, `agent-pick-624_2`,
`agent-pick-598_6` and `agent-pick-632` had:

- the agent pane (claude, with `@aitask_agent_session` and `@aitask_record`),
- a shadow pane (codex, `@aitask_shadow_target` → agent pane),
- **a bare `bash` pane** opened by the user with a plain tmux split-window
  (empty `#{pane_start_command}`, no child processes, **no `@aitask_*` options**),
- the minimonitor companion (`@aitask_monitor_kind minimonitor:<pid>`).

Each of those windows showed two `pick-<id>` cards. The second card is the shell
pane: it has no ◆ marker, an `IDLE`/`DONE` age, and an inferred phase line such
as `◌ unknown?` or `◕ IMPLEMENT?`. Windows that held only agent + shadow +
minimonitor (`agent-pick-636`, `agent-pick-640`) were listed once, which
isolates the shell pane as the cause.

## Root cause

In `monitor/monitor_core.py`, the pane-row parser that feeds
`discover_panes*` (the loop that builds `panes`/`shadows`, around the
`category = self.classify_pane(window_name, session_name)` line) derives a
pane's category from the **window name alone**. It then drops only:

- the sitrep TUI (`is_sitrep_tui_pane`),
- scratchpads (`@aitask_scratchpad_target`),
- shadows (`@aitask_shadow_target`, routed to `shadows`),
- companions (`_is_companion_pane`: marker first, cmdline second).

Every other pane in an `agent-*` window becomes an AGENT card, including a bare
shell the user opened for ad-hoc commands.

## Fix direction (to be settled in planning)

Stop listing an unmarked bare interactive shell in an agent window as an agent
card, while keeping it a **real window occupant**. A user's shell beside an agent
must still keep the window alive for the retention rule (`pane_is_helper` /
`classify_window_panes`, `aitask_companion_cleanup.sh`,
`kill_agent_pane_smart`, `agent_freeze`, which are pinned together by
`tests/test_cleanup_rule_parity.sh`). This is the same split the sitrep TUI
already has: "not an agent for anything that LISTS agents, but an occupant for
anything that decides whether a window still holds one" (see
`SITREP_TUI_ROOT_OPTION` in `lib/helper_panes.py`). Do NOT make it a helper.

Points the plan must decide and justify:

- **Identifying a shell pane.** Options include a foreground command in a shell
  set (`bash`, `zsh`, `fish`, `sh`, `-bash`, …) combined with the absence of an
  agent marker (`@aitask_agent_session` / `@aitask_record`), versus a pure
  marker rule. Agents launched by the framework are stamped. Check which launch
  paths stamp them and whether any legitimate agent pane can be unstamped (for
  example a raw/manual agent launch, or an agent started by hand from a shell
  inside the pane, whose `pane_current_command` is then the agent, not the
  shell).
- **An agent that exits back to a shell.** If an agent was started from a shell
  inside the pane and has exited, the pane is a shell again. Decide whether it
  should disappear from the list or stay visible as a finished agent.
- **Every listing consumer.** These include the minimonitor list, the full
  monitor, the sibling-to-follow lookup (`_find_sibling_pane_id`), the `h`
  harvest target, the "this agent" header and the `n` next-agent navigation.
  None of them should pick the shell, and none of the occupancy/retention
  callers should change.
- **Tests.** Cover a red case (an agent window with an unmarked shell pane lists
  exactly one card) and a guard case (the same shell still counts as an occupant,
  so killing the agent pane does not collapse a window the shell still holds).
  Add a case for a framework-stamped agent pane whose foreground process is
  transiently a shell, if the chosen rule reads `pane_current_command`.

## Reproduce

```bash
# in any project with a running agent window agent-pick-<N>
tmux split-window -t <session>:agent-pick-<N> -d   # plain shell, no markers
# minimonitor now shows two "pick-<N>" cards for that window
```
