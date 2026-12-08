---
priority: medium
effort: high
depends: []
issue_type: feature
status: Done
labels: [minimonitor, tmux]
implemented_with: claudecode/fable5_2
created_at: 2026-12-08 23:21
updated_at: 2026-12-08 23:22
completed_at: 2026-12-08 23:22
---

Add two fleet verbs to `ait minimonitor`, acting on every session of the tmux server:

- `ait minimonitor --despawn-all [--dry-run]` stops every minimonitor wherever it runs: beside a code agent, beside another TUI, or started by hand in a shell (for that one only the process is ended, the shell pane stays).
- `ait minimonitor --respawn-all [--existing-only] [--dry-run] [--stagger SECS] [--wait SECS]` acts only on code-agent windows (named `agent-…`, or holding a frozen agent): it restarts each minimonitor in its own pane so it runs the code now on disk, then adds one to every agent window that has none.

Motivation: a long-running minimonitor keeps the code it started with (34 instances were up to 10 days old), so fixes such as t2449 do not reach them until they are restarted, and there was no way to do that for the whole server.

Neither verb touches an agent pane, a frozen stand-in, a shadow, a scratchpad or a full `ait monitor`. Includes `--help` text, unit tests and website docs.

Retroactive wrap: the work was already implemented when this task was created.
