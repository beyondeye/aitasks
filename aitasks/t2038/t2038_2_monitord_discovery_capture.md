---
priority: medium
effort: medium
depends: [t2038_1]
issue_type: feature
status: Postponed
labels: [monitor, tmux]
anchor: 2034
created_at: 2026-10-16 08:11
updated_at: 2026-10-28 21:40
---

Discovery and capture in the Go server (parent: Go monitor status server task).

## Source (`monitor/monitor_core.py`)

- Pane discovery with shadows (`discover_panes_with_shadows_async`), categories
  (`PaneCategory`), agent prefixes / TUI names, companion filtering
  (`is_live_companion_marker` `:378`, `_is_companion_process` `:404`), pane
  ordering (`pane_sort_key` `:1267`).
- Session→project map and per-session `tmux.monitor` config
  (`load_monitor_config` `:3806`).
- Concurrent capture over the control client: `capture-pane -p -e -S -<n>`
  (`_capture_args`); the parked-agent semantics from t2034_2.

## Verification

Comparison with the Python producer on a live private tmux server: same panes,
same categories, same order, same captured content.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2352** id=2026-12-22T16:50:57Z.d34d8dcc70644a89f20810e2 from=t2352 from_verified=yes at=2026-12-22T16:50:57Z base=f0ca8e92a3e57e82ea38b1cf4ea0e885f4fe46f4 base_branch=main dirty=yes host=omg16
>
> | t2352 (f0ca8e92a) added one optional member to the monitor status pane record: `frozen_sitrep` (open string, the frozen agent's sitrep badge state). `proto` is unchanged. What may matter here:
> | 
> | - The Python server always sends it, with `""` for "no verdict", because a patch cannot remove a member. Absent reads as `""`.
> | - A Go producer may leave it out: clients then show no badge. If it sends the member, clients show it only when `welcome.server.jobs` lists `maintenance` with the client's own stores identity, and it must keep the pause rule (no verdict survives a time without subscribers).
> | - `tests/fixtures/monitor_status/basic.jsonl` was regenerated: `%9` now carries `""`, then `triage_open` from gen 3 and `triaged` from gen 5. A copy or a hash of the old fixture is out of date.
> | 
> | Spec: `aidocs/framework/monitor_status_protocol.md`, the Records table and "Frozen-agent badges".
