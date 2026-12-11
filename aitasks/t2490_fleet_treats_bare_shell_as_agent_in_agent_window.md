---
priority: high
effort: medium
depends: []
issue_type: bug
status: Folded
labels: [minimonitor, monitor, tmux]
gates: [risk_evaluated]
folded_into: 2489
anchor: 2487
created_at: 2026-12-11 11:30
updated_at: 2026-12-11 12:11
---

## Symptom

On 2026-12-11 the `aitasks` session's window `agent-pick-2403` (`@104`, live
`-L ait` server) held no code agent. It held a **floating** bare login shell
(`%244`, `-bash`, empty `#{pane_start_command}`, no children) and a minimonitor
(`%955`). Both panes were squeezed to 5x1 inside a 270x61 window, because the
layout had no tiled pane left. The monitor still showed it as an agent window.
The window was closed by hand with `tmux -L ait kill-window -t @104`.

## How it happened (reconstructed from journal, transcript and scratch files)

1. 2026-11-30 11:38: `/aitask-pick 2403` starts claude (pid 1856872) as the
   window's agent pane.
2. 2026-11-30 15:38:14: a **floating** pane with a bare shell is created in the
   window (systemd: "Started tmux child pane 90900 launched by process 5938").
   tmux 3.8's default bindings `prefix *` (`new-pane`) and `prefix Tab`
   (`new-pane -E …`) create exactly this. It came 8 s after the user answered
   one of the agent's AskUserQuestion prompts, so it was most likely a stray
   keypress. The pane's few lines of history are `^V` keystroke junk.
3. 2026-11-30 15:59: the agent's transcript stops mid-turn. The agent process
   lived on idle until **2026-12-03 08:21:02**, when it exited together with
   two other agent scopes during a network reconnect. The agent pane went away.
   The floating shell kept the window alive under its `agent-pick-2403` name.
4. 2026-12-08: `ait minimonitor --respawn-all` reported
   `WOULD_SPAWN:%244|aitasks:agent-pick-2403`, then `SPAWNED`. It treated the
   bare shell as the window's agent, gave it a minimonitor and armed a
   `pane-died[0]` companion-cleanup hook plus `remain-on-exit on` on it. A later
   respawn gave it the minimonitor `%955` that was found.
5. The sitrep already lists t2403 as crashed (item c242: "holder pid 1856872 is
   gone"). That recovery is separate from this task.

## Root cause (framework side)

`lib/minimonitor_fleet.py:classify()` ends with `return AGENT`. Any pane in an
agent window that is not frozen, not a companion, not marked, not dead and not a
bound helper is an AGENT. That includes a bare shell, and a floating pane.
`windows_missing_companion()` then picks `agents[0]`, the bare shell, as "the
agent" to give a companion to. `maybe_spawn_minimonitor` /
`attach_companion_cleanup_hook` (`lib/agent_launch_utils.py`) arm the agent-pane
hook on that pane with no check that it runs a code agent.

So nothing distinguishes "an agent window whose agent has gone and only a user
shell is left" from a live agent window. The fleet keeps it alive with a
companion, and the monitor keeps listing it as an agent.

## Scope

- **Shared rule.** Settle one "is this pane a code agent?" rule for agent
  windows, used by the minimonitor fleet (`classify`,
  `windows_missing_companion`) and by `maybe_spawn_minimonitor`'s choice of
  agent pane. The rule must cover an unmarked bare shell and **floating panes**
  (`#{pane_floating_flag}`, tmux >= 3.8; check it degrades safely on older
  tmux).
- **Coordinate with t2487.** It fixes the same misclassification in
  `monitor/monitor_core.py`'s listing. Use, or agree on, the same
  identification rule (agent markers `@aitask_agent_session` / `@aitask_record`
  vs. a foreground shell command). Do not create a second divergent predicate.
- **Retention stays unchanged.** A user's shell beside a **live** agent must
  still count as a window occupant for the retention rule (`pane_is_helper` /
  `classify_window_panes`, `aitask_companion_cleanup.sh`,
  `kill_agent_pane_smart`, `agent_freeze`, pinned together by
  `tests/test_cleanup_rule_parity.sh`). The fix changes only who is treated as
  *the agent*: who gets a companion and a pane-died hook.
- **Agent gone, shell left.** Decide how such a window should be surfaced:
  `--respawn-all` reporting `SKIPPED:…|no_agent`, and probably a monitor or
  sitrep signal. A window named `agent-*` with no live agent pane should not get
  a companion. Never auto-kill the user's shell.
- **Tests.** A red case: an agent window holding only a bare or floating shell
  gets no companion from `--respawn-all` and no hook. A guard case: a live agent
  plus a user shell still gets exactly one companion, armed on the agent pane.
  Also cover a framework-stamped agent pane whose foreground process is briefly
  a shell.

## Reproduce

```bash
# isolated server only, never the live -L ait server
tmux -L t_fleet new-session -d -s s -n agent-pick-999 'sleep 600'
tmux -L t_fleet split-window -t s:agent-pick-999 -d          # bare shell
tmux -L t_fleet kill-pane -t s:agent-pick-999.0              # "agent" exits
# --respawn-all against that server: it offers WOULD_SPAWN for the bare shell
```
