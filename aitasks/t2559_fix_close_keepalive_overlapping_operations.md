---
priority: medium
effort: low
depends: []
issue_type: bug
status: Ready
labels: [frozen_agents, tmux]
anchor: 2462
followup_kind: upstream_defect
created_at: 2026-12-16 12:46
updated_at: 2026-12-16 12:46
---

## Origin

Spawned from t2495 during Step 8b review.

## Upstream defect

- `.aitask-scripts/lib/agent_freeze.py:_close_keepalive` — close's
  snapshot-based keepalive (`keepalive_needed`) misses overlapping operations.
  Two concurrent closes, or a close beside a drop, on the server's last
  windows each see the other's window and skip the keepalive, so the later
  one's store write can die with the server.

## Diagnostic context

t2495 fixed the same defect for `drop`. A frozen viewer's `q` (close) and `k`
(drop) run as detached `run-shell -b` jobs, and tmux kills its jobs when the
server exits (`exit-empty`) after the last pane goes. close holds a keepalive
session only when `keepalive_needed(target, include_target=...)` says removing
the target would empty the server. That is a whole-server snapshot taken under
a per-record lease, so it cannot see another coordinator running at the same
time. With two operations on the server's last two windows:

- each snapshot sees the other's window;
- both skip the keepalive;
- the second kill shuts tmux down before its store write.

t2495 made drop's keepalive unconditional (`_drop_keepalive`,
`keepalive_start(..., verb="drop")`). Its unit suite has a pre-fix control
that reproduces exactly this interleave with close's snapshot keepalive:
`tests/test_agent_freeze.py::DropKeepaliveTests::test_control_a_snapshot_keepalive_loses_the_second_drop`.
The live overlap case is `tests/test_frozen_close_live.sh` case 10c. close
was left unchanged because it is t2462's close engine.

## Suggested fix

Make close's keepalive unconditional on every path that removes panes (as
drop's is). Keep `keepalive_needed` only if another caller needs it. Mirror
drop's tests:

- an overlap test on `WindowTmux` with a snapshot pre-fix control;
- a live case of two overlapping `q` closes (and a close beside a drop) on
  the server's last two windows.
