---
priority: medium
effort: low
depends: [t2462_3]
issue_type: documentation
status: Ready
labels: [frozen_agents, documentation]
gates: [risk_evaluated]
anchor: 2462
created_at: 2026-12-09 12:55
updated_at: 2026-12-09 12:55
---

## Context

This is the last child of t2462. It documents the viewer lifecycle and the `F` dialog that t2462_1-3 implement. Write current-state prose only (`aidocs/framework/documentation_conventions.md`). Parent plan: `aiplans/p2462_frozen_viewers_open_close_dialog.md` (lifecycle table, Child 4).

## Pages

- `website/content/docs/tuis/frozenagent/how-to.md` and `reference.md`:
  - `q` in the record's own stand-in closes the viewer and its minimonitor and keeps the record;
  - `q` elsewhere quits (list mode, a list-opened record, a stray viewer);
  - Ctrl+C stays the copy shortcut;
  - an exited viewer shows `exited` in F, and Open restarts it in place; otherwise reconcile restores it.
- `tuis/minimonitor/{how-to,reference}.md` and `tuis/monitor/{how-to,reference}.md`:
  - the `F` dialog: rows, keys, and the session rule;
  - which roots are selectable;
  - opening starts the minimonitor through the normal launch path, so `auto_spawn: false` means none;
  - closing removes the minimonitor unless another agent shares the window.
- `workflows/freeze-and-restore-agents.md`: the lifecycle table (open / close / q / the viewer process dies / drop).

## Verification

- `cd website && python3 check_links.py --build`
- Keep the `KEY_HELP` doc citations in step with the anchors.
