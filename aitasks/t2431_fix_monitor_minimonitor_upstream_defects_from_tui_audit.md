---
priority: medium
effort: medium
depends: []
issue_type: bug
status: Implementing
labels: [monitor, minimonitor, tmux, applink]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2258
followup_kind: upstream_defect
created_at: 2026-12-06 10:12
updated_at: 2026-12-06 10:49
---

## Origin

Spawned from t2258_5 during Step 8b review (the monitor/minimonitor TUI docs
audit). Each item was found while checking the docs' claims against the code;
the docs now describe the current behaviour, so a fix here also needs the
matching doc update (pages named per item).

## Upstream defect

- `.aitask-scripts/monitor/monitor_app.py:807` — the session-rename dialog is unreachable: `MonitorApp` defaults `multi_session=True` (`:588`) and `main()` never passes it, so the name check never runs.
- `.aitask-scripts/aitask_ide.sh:229` — `ait ide --session NAME` for a session that does not exist creates the default-named session (`tmux_bootstrap.sh:913-929` `spawn_session_detached`) and then fails to `attach -t =NAME` (`:229`/`:235`).
- `.aitask-scripts/aitask_ide.sh:37-39` — help text claims `ait ide` passes an explicit session name to monitor; it does not (same stale claim in `website/content/docs/installation/terminal-setup.md:37`).
- `.aitask-scripts/applink/router.py:661-674` — applink's `kill_window` verb calls `TmuxMonitor.kill_window` (`monitor_core.py:4670-4678`) with no `kill_bound_helpers` sweep, so shadows/scratchpads bound to an agent in that window but placed in another window survive.
- `.aitask-scripts/monitor/minimonitor_app.py:2622-2654` — the followed pane is positional: pane category comes from the window name (`monitor_core.py` `classify_pane`), so a shell placed before the agent's pane in an `agent-*` window becomes the followed agent, and Tab/Enter/`k`/`n`/`e`/`c` act on the shell.
- `.aitask-scripts/monitor/monitor_shared.py:4981` — the `_PICKER_MIN_COLS` comment says it is "the floor the docs quote"; the site no longer quotes it.

## Diagnostic context

All six were confirmed by reading the code during the formal documentation
review of t2258_5 (see the archived plan `aiplans/archived/p2258/p2258_5_audit_tuis.md`,
"Step results", "Post-Review Changes" and "Final Implementation Notes").

- Session-rename dialog: `monitor/how-to` § "How to Handle a Session-Name
  Mismatch" and `monitor/reference` § "Session Selection" say monitor watches
  a session of any name and never asks to rename it. The dead code path is
  recorded in `aidocs/framework/tui_conventions.md` § "Monitor code map".
- Followed pane: `minimonitor/reference` § "The pinned card" now states the
  positional rule (first pane in tmux's pane order that is not minimonitor, a
  shadow, a scratchpad, another companion or the sitrep TUI).
- applink sweep: `aidocs/framework/tui_conventions.md` ("Direct kills sweep the
  helpers themselves") lists the unswept kills.

These are independent; split into children if the fixes diverge.

## Suggested fix

- Dialog: either wire `multi_session` from `main()`/config or delete the
  dialog and its code path.
- `ait ide --session`: create the session under NAME (or refuse a missing
  NAME) instead of the default name.
- Help text / terminal-setup.md:37: correct the claim.
- applink `kill_window`: route through the guarded sweep like
  `kill_agent_pane_smart`'s window branch.
- Followed pane: prefer the pane whose process is an agent (or the pane the
  launch recorded) over pane order; update `minimonitor/reference` and
  `minimonitor/how-to` with the new rule.
- Comment: drop "the docs quote".
