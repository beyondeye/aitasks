---
priority: medium
effort: medium
depends: [2444]
issue_type: performance
status: Ready
labels: [minimonitor, frozen_agents, performance]
anchor: 2034
created_at: 2026-12-07 12:35
updated_at: 2026-12-07 12:35
---

## Context

Follow-up to the CPU analysis of 2026-12-07 (evidence: t2443, section "Evidence appendix", outputs A and B; related investigation: t2437).

On the measured host 45 of the 81 minimonitor panes sat beside a frozen-agent placeholder (`frozenagent_app`, pane option `@aitask_frozen`). The placeholders themselves cost nothing (0.02 cores for all 45), but each companion minimonitor kept its normal tick: 1.7% of a core per instance on average, about 0.75 cores for the 45, before counting the maintenance pass each of them also ran.

## Verify first

1. The 1.7% figure is the average over all 81 instances. Measure minimonitors beside frozen panes separately from those beside live agents, in shared-server mode and in in-process fallback, after the maintenance dedupe has landed.
2. Profile one such instance (e.g. `py-spy`) to see what the tick spends its time on: snapshot decoding, `_compute_completed_panes`, task and gate file reads, marks and shared-option polling, card formatting.
3. Check what t2437's ranked follow-ups, t2352 (frozen sitrep badge in the status server) and t2224 (render on push) already cover. If they cover the measured cost, close this task pointing at them.

## Goal, if a gap remains

A minimonitor whose own window holds only a frozen agent does much less periodic work, without becoming stale in ways the user can see.

## Design questions

- A minimonitor lists other agents' panes too, not only its own window's, so "my agent is frozen" does not mean "nothing I show changes". Decide between a slower tick, change-driven updates only (push from the status server), or pausing while the window is not visible to any client.
- Restore must bring the normal cadence back at once; the frozen state is read from `@aitask_frozen`, and every filter on helper panes checks frozen first.
- Keyboard actions must stay immediate and keep their fresh identity checks.
- The frozen sitrep badge and the freeze/restore poll (`_FROZEN_POLL_INTERVAL`) have their own timers; account for them.

## Verification

Per-instance CPU for a minimonitor beside a frozen pane before and after, on an isolated tmux server with a fixed set of frozen and live agents; restore latency unchanged; existing minimonitor live tests pass.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2437** id=2026-12-07T16:01:45Z.ef264f372107a1fe4a59fb93 from=t2437 from_verified=yes at=2026-12-07T16:01:45Z base=759817547fd887c411d075d863d4b3270311b48e base_branch=main dirty=yes host=omg16
>
> | From t2437: the arms with frozen placeholders allow no conclusion, because no unfrozen arm ran in the same round and drift between rounds (up to 1.0) exceeds the difference seen. The live sample was not grouped by frozen neighbour either. You deferred to the t2437 ranking: it ranks t2449 (per-tick forks, 45-61% at 8 clients) first and t2450 (idle badge, 26% on idle panes) second; both apply beside frozen agents too, and neither replaces a slower tick there. Halving the tick saved 36-39% in general.
> | 
> | Source: aidocs/benchmarks/monitor_cpu/results_t2437.md (commit bff3a03ef). Figures are percent of one core on a synthetic workload (12 fake agents, shared mode, Python status server, one Linux host) and are upper bounds from remove-the-work switches. Advisory context from the t2437 investigation, not an instruction. New tasks from it: t2449 (stop per-tick tmux forks in a subscribed minimonitor), t2450 (coarser idle badge).
