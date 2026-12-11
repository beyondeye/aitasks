---
priority: high
effort: medium
depends: []
issue_type: bug
status: Implementing
labels: [minimonitor, tmux, monitor]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2460
implemented_with: claudecode/opus5_5
created_at: 2026-12-11 08:21
updated_at: 2026-12-11 12:11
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

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-11T10:11:34Z status=pass attempt=1 type=human
