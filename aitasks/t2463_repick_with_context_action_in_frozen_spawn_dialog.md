---
priority: medium
effort: medium
depends: [2462, 2392]
issue_type: feature
status: Ready
labels: [frozen_agents, minimonitor, monitor]
gates: [risk_evaluated]
anchor: 2462
created_at: 2026-12-09 09:04
updated_at: 2026-12-09 09:04
---

## Goal

Add a **re-pick with prior-session context** action to the frozen-agent
spawn/despawn dialog from t2462. Applied to the selected frozen agents (per
record, not per repo), it runs the same flow as the frozenagent viewer's `C`
key: `aitask_frozen.sh restore <id> --repick --with-context`, dispatched through
`tmux run-shell -b`.

## Depends on

- **t2462**: the dialog and its per-agent rows must exist.
- **t2392** (re-pick with prior-session context): still in progress. t2392_1 and
  t2392_2 landed (digest builder, handoff store, `restore --repick
  --with-context`, viewer `C`). t2392_3 (task-workflow consumption), _4 (docs),
  _5 (Codex/OpenCode) and _6 (manual verification) are pending. Do not start
  this task until t2392 is done. The action would launch agents that cannot yet
  consume the context.

## Notes

- Reuse the viewer's support gate. `C` refuses with
  `RESTORE_FAILED:<id>|context_unsupported:…` when the relaunched agent or the
  project cannot read the digest, and the viewer preflights that (see
  `frozenagent_app.action_repick_context`). The dialog should grey out or skip
  unsupported records with the reason, not fail after dispatch.
- Only records with a task (`repick_blocker` ok) are eligible. Show the blocker
  for the others.
- Re-pick launches a live agent per record. Confirm with a count, and dispatch
  them one after another, as `restore --all` does.
- Key: settle with the dialog's other action keys. Keep it consistent with the
  viewer's `C`.
- Docs: the dialog sections in the minimonitor and monitor how-to and
  reference pages, and `workflows/freeze-and-restore-agents.md`.
