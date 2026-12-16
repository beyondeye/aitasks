---
priority: medium
effort: low
depends: []
issue_type: bug
status: Ready
labels: [frozen_agents, monitor]
anchor: 2462
followup_kind: upstream_defect
created_at: 2026-12-16 12:55
updated_at: 2026-12-16 12:55
---

## Origin

Spawned from t2462_3 during Step 8b review.

## Upstream defect

- `.aitask-scripts/frozenagent/frozenagent_app.py:1023` — `_run_frozen` builds `run-shell -b <shlex.join(...)>` without escaping `#` as `##` and without `-t`, so a `#` in the script path or an argument (e.g. a `--session` name) is format-expanded by tmux before the shell runs it.

## Diagnostic context

From t2462_3's Final Implementation Notes (`aiplans/archived/p2462/p2462_3_frozen_fleet_dialog.md` after archival):

- tmux format-expands a `run-shell` command before the shell sees it. Reproduced in review: a `--session trial-#I` argument reached the script as `trial-0`. `new-session -s` expands the same way: `-s trial-#I` creates a session named `trial-`.
- The `-t` target of `run-shell` is NOT format-expanded, but `run-shell -t` is CANFAIL: a missing target is accepted and the job runs anyway, so rc proves nothing. `#{session_name}` inside the job expands against the target, which proves the target resolved.
- A `run-shell` job dispatched by a command-line client runs in the CLIENT's cwd.
- t2462_3 fixed this for the monitor/minimonitor side with `monitor_shared.frozen_detached_batch_args(session, argvs)`: it shlex-joins each argv, joins them with ` ; `, escapes `#` → `##` on the payload, and passes `-t tmux_session_scope_target(session)` as a separate argument. `frozenagent_app._run_frozen` (the frozen-agent viewer's own restore / drop / close dispatch) still builds the raw form.

## Suggested fix

Route `_run_frozen` through the shared builder (or the same `##` escape), with a `-t` session target if the viewer knows its session. Pin it with a unit test on the argv, and with a row in a live probe modelled on `tests/test_frozen_fleet_batch_live.sh`: an isolated tmux, a stub script in a path containing `#`, exact-argv assertions, and an unescaped control that must fail.
