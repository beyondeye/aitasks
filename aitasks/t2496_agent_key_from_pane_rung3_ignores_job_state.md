---
priority: medium
effort: low
depends: []
issue_type: bug
status: Ready
labels: [minimonitor, tmux, monitor]
anchor: 2460
followup_kind: upstream_defect
created_at: 2026-12-11 15:44
updated_at: 2026-12-11 15:44
---

## Origin

Spawned from t2489 during Step 8b review.

## Upstream defect

- `.aitask-scripts/lib/agent_keys.py:194 — agent_key_from_pane rung 3 accepts background/suspended shell children as the pane's agent for its other consumers (no foreground/process-group check)`

## Diagnostic context

t2489 (fleet `--respawn-all` / `--despawn-all`, with t2490 merged in) needed to
know whether a pane holds a code agent. `agent_key_from_pane` resolves an
agent key in three rungs: the tmux foreground command, the pane process's own
comm, then ONE level of children. Rung 3 takes any child of the pane process,
so a shell with `codex &` in the background, or a suspended (`C-z`) agent,
resolves to that agent key even though the shell is the pane's foreground and
the agent is not running there.

t2489 worked around this inside its own rule (`lib/agent_pane_rule.py`
`agent_verdict`). That rule checks shell children with
`agent_sessions.shell_jobs`. Only a child in its OWN process group equal to the
terminal's foreground group (tpgid), and different from the shell's group,
counts as foreground. A child sharing the shell's group (`set +m`, or a script
host) is ambiguous. The live test `tests/test_minimonitor_fleet_live.sh` (R4
background, R5 suspended, R13 `set +m`, R14 script host) pins that behaviour
for the fleet only. Other `agent_key_from_pane` consumers (monitor listing,
companion/agent cleanup, idle detection, etc.) still take rung 3 as-is.

## Suggested fix

Audit `agent_key_from_pane`'s consumers. Where "this pane's agent" must mean
the foreground job, route through `agent_pane_rule.agent_verdict` (or apply the
`shell_jobs` foreground test at rung 3) instead of accepting any child. Keep
the existing wrapper case (a non-shell pane process whose single child is the
agent) working. Note: t2487 is already told to reuse `agent_pane_rule` for the
monitor listing.
