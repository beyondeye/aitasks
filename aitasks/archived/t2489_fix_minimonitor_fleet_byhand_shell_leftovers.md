---
priority: high
risk_code_health: medium
risk_goal_achievement: medium
effort: medium
depends: []
issue_type: bug
status: Done
labels: [minimonitor, tmux, monitor]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
folded_tasks: [2490]
assigned_to: dario-e@beyond-eye.com
anchor: 2460
implemented_with: claudecode/opus5_5
created_at: 2026-12-11 08:21
updated_at: 2026-12-11 15:45
completed_at: 2026-12-11 15:45
---

## Symptom

After `ait minimonitor --despawn-all` / `--respawn-all` (t2460), agent windows keep
"strange", broken-looking panes, and it happens every time. Example: window
`aitasks:agent-pick-2406` holds claude `%530`, its shadow `%559`, a bare shell `%814`
(65 cols, still showing a minimonitor footer) and a fresh companion `%967` beside it.
The user has closed a few of these panes by hand, and many are still there.

## Root cause (verified on the live server, 2026-12-11)

1. **The leftover panes are shells that hosted a hand-started minimonitor.** Each one
   was created on Dec 9 as a plain split with an empty `#{pane_start_command}` and a
   `-bash` pane pid. `ait minimonitor` was then typed in it (the user's bash history
   has many such lines). Every one of them shows bash's job message
   `Terminated   ait minimonitor`, and the last minimonitor frame is still on screen.
   Found in: `aitasks` %814 (2406), %815 (2434), %836 (2416_1), %792 (explore-1),
   %820 (2448); `aitasks_go` %821 (61_3); `thinking_back` %808 (330);
   `thinkingapp` %800 (598_6).
2. **`despawn_all`** (`.aitask-scripts/lib/minimonitor_fleet.py`) classifies such a pane
   as `BY_HAND` and only SIGTERMs the marker's pid (`|process_only`). It keeps the pane
   on purpose, so the user's shell is not lost. The result is an idle shell that looks
   like a frozen minimonitor.
3. **`respawn_all` fill-in** then runs `windows_missing_companion()`, where `classify()`
   returns `AGENT` for "any other real pane", and that includes an idle shell.
   `maybe_spawn_minimonitor` likewise counts the shell toward `real_panes` (fewer than 3,
   so the spawn goes ahead). A new companion is added next to the leftover shell. The
   window then has 4 panes, or the companion sits in the middle of the row: in
   `aitasks:agent-explore-1` the split of the frozen stand-in's cell put it at col 148,
   between the stand-in and the shell.
4. **The same gap gives a companion to a window that has no agent at all.**
   `aitasks:agent-pick-2403` holds only a stray 5x1 bash `%244` (Nov 30, typed garbage).
   Because it is named `agent-*` and has one "real" pane, `windows_missing_companion`
   picked the shell as the "agent", and the companion `%955` was spawned at 5x1.

A side observation, not in scope unless it turns out to be the same issue:
`thinkingapp:agent-pick-630` `%1018` is again a shell-hosted minimonitor, started
2026-12-11 07:58 after the 07:52 respawn-all had given that window `%1009` (now gone).
So hand-started companions are still being created after a fleet respawn. Find out why
the user (or something else) needs to start them by hand.

## Expected

- `--despawn-all` never leaves a pane that looks like a dead minimonitor. Options to
  weigh while planning:
  - close the pane when its shell has no foreground job other than the terminated
    minimonitor (for example, an idle login shell whose only job was `ait minimonitor`);
  - or clear the screen and report a distinct `LEFTOVER_SHELL:` line;
  - or offer an explicit opt-in (`--close-shells`).
  Keep the t2460 guarantee that a shell the user is actively using is never killed.
  Decide which evidence (`pane_current_command`, child processes, start command)
  proves that a pane is safe to close.
- `--respawn-all` fill-in gives a companion only to a window with an actual agent: a
  live code-agent process, or a frozen stand-in (`@aitask_frozen`). An idle shell or
  another non-agent pane is never "the agent". A window with no agent is reported, for
  example `SKIPPED:<pane>|<where>|no_agent`, and gets no companion.
- When a non-agent extra pane (such as a leftover shell) is present, either the
  companion is still placed at the window's right edge (`-f`, as `beside_helper` does
  since t2461) or the spawn is skipped and the reason is reported. A companion must
  never be wedged mid-row.
- `--dry-run` reflects the same decisions.

## Pointers

- `.aitask-scripts/lib/minimonitor_fleet.py`: `classify`, `windows_missing_companion`,
  `despawn_all`, `respawn_all`, `_terminate`
- `.aitask-scripts/lib/agent_launch_utils.py`: `maybe_spawn_minimonitor`,
  `_scan_companion_window` (`real_panes`, `has_helper`), the split argv near line 3320
- Tests for t2460: the minimonitor fleet tests under `tests/`
- Read `aidocs/framework/tmux_gateway.md` (all tmux calls go through `lib/tmux_exec.py`)
  and the "helper filters carry frozen-first" rule.
- Cleaning up the current leftover panes is a manual step for the user. The fix should
  make them visible in the output (for example in `--dry-run`), not kill them silently.

## Merged from t2490: fleet treats bare shell as agent in agent window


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

## Folded Tasks

The following existing tasks have been folded into this task. Their requirements are incorporated in the description above. These references exist only for post-implementation cleanup.

- **t2490** (`t2490_fleet_treats_bare_shell_as_agent_in_agent_window.md`)

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-11T10:11:34Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-11T13:43:48Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-11T13:45:28Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:23ba6f76fa742a1b

> **✅ gate:risk_evaluated** run=2026-12-11T13:45:28Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2489/risk_evaluated_2026-12-11T13:45:28Z-risk_evaluated-a1.log`
