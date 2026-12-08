---
priority: high
risk_code_health: medium
risk_goal_achievement: low
effort: medium
depends: []
issue_type: performance
status: Done
labels: [minimonitor, monitor, performance]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2034
implemented_with: claudecode/opus5_5
created_at: 2026-12-07 18:00
updated_at: 2026-12-08 10:05
completed_at: 2026-12-08 10:05
---

## Context

Follow-up 1 of the t2437 investigation. Evidence: `aidocs/benchmarks/monitor_cpu/results_t2437.md` (commit bff3a03ef), sections "Ablations" and "Ranked follow-ups", item 1. Harness: `aidocs/benchmarks/monitor_cpu/README.md`.

A minimonitor subscribed to the shared status server has no control connection of its own, so every tmux query it still makes is a `tmux` fork. t2437 counted 5.00 forks per tick per client (3 s tick): three `list-panes` (own-window query, auto-close check, shadow lookup in the maintenance worker) and two `show-options` (shared filter, shared key-hint mode).

## Measured gain (upper bound, synthetic workload)

Percent of one core, 12 fake agents, shared mode, Python status server, one Linux host:

- all five removed: 4.4–5.0 at 8 clients (45% of the total on idle panes, 61% on changing panes), 2.9 at 4 clients; about 0.55–0.62 per client;
- shadow lookup alone: 1.2–1.4 at 8 clients. It is the largest part and runs even when no shadow pane exists;
- each of the other four: 0.7–0.9 at 8 clients.

The switches that produced these numbers removed the work outright. A real change keeps some of it, so the real gain is smaller.

## Work to share or skip

- The server already publishes what three of the five ask for: window membership with pane ids and liveness (the `discovery` member) covers the own-window query and the auto-close observation, and the `shadows` records cover the shadow lookup.
- The two shared options (filter, key hints) are not on the stream. They need a published member, or a read on change instead of on every tick. t2421 owns the shared filter's refresh: decide that part there, or fold it in.
- Suggested order: shadow lookup first (largest, least tied to freshness), then own-window and auto-close, then the two option reads.

## Behaviour that must stay

- Close, navigation and Enter confirm the followed agent against a fresh listing. A published listing is up to one server tick old, so the action-time check stays a direct query.
- Auto-close exits only on a positively observed empty window, twice in a row.
- Fallback mode (no status server) has no stream and keeps today's queries.

## Verification

- Saving: `bench.py arm --clients 8 --launch probe1` shows forks per tick per client in the counters (5.00 today); compare CPU against a baseline arm of the same round, as the `a3*` arms do. Compare only arms of one round (drift between rounds was up to ten times the in-round noise).
- Behaviour: `tests/test_minimonitor_*` for identity confirmation and auto-close; the harness's server-kill smoke arm (`--kill-server-at`) for fallback; the swap check (`--swap-at`) for a pane change under the followed agent.

## Related tasks

- t2437 — the investigation this comes from.
- t2421 — shared filter adoption and re-render; owns the filter read.
- t2224 — render on push; moving upkeep off the tick interacts with where these queries run.
- t2443 — maintenance once per host; t2437's owner recommendation (status server for per-tick derived data) is in the results file.
- t2444 — sitrep refresh helper cost; a shadow pane adds one `aitask_shadow_capture.sh` per tick, measured in t2437.
- t2445 — tick beside frozen agents.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-07T21:16:22Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-08T08:03:21Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-08T08:05:51Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:d91f9fdb9f7a97eb

> **✅ gate:risk_evaluated** run=2026-12-08T08:05:51Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2449/risk_evaluated_2026-12-08T08:05:51Z-risk_evaluated-a1.log`
