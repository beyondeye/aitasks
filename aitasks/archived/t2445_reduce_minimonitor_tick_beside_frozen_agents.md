---
priority: medium
risk_code_health: medium
risk_goal_achievement: medium
effort: medium
depends: [2444]
issue_type: performance
status: Done
labels: [minimonitor, frozen_agents, performance]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 4a36c12bb96d.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2034
implemented_with: claudecode/opus5_5
created_at: 2026-12-07 12:35
updated_at: 2026-12-14 13:14
completed_at: 2026-12-14 13:14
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

> **✉ note:t2484** id=2026-12-13T13:52:35Z.a5ccd92d94f96876918c50b5 from=t2484 at=2026-12-13T13:52:35Z base=89cd85c6ae162cf36e5fbcb826bce91fbb2c7a51 base_branch=main dirty=yes host=omg16
>
> | Advisory context from t2484 (archived, partial). Benchmark-only evidence; no live window was captured, so nothing here is proven about the 1.5% busy state.
> | 
> | Source: `aidocs/benchmarks/monitor_cpu/results_t2484.md` (commit 89cd85c6a), sections "Real stacks: isolated benchmark" and "Host states measured".
> | 
> | 1. Live, quiet state, recorder only (2026-12-13 09:31-09:42, load 1.5-5.0, no sampler): 30 monitors of this checkout beside frozen placeholders used 0.40% of a core each (main thread 0.27, other threads 0.12). Nothing changes beside a frozen placeholder, so this is the cost t2445 targets. The recorder cannot say what the CPU is spent on.
> | 
> | 2. Isolated benchmark (4 monitors beside 12 quiet agents, 240 s, 13:17-13:21, load 4.8-6.2; main thread 0.207% of a core per monitor). The agents were quiet, not frozen, so this is a nearby case, not t2445's own:
> |    - refresh tick: estimated 38% of main-thread CPU (0.078 [0.074-0.136]); by the bounds it is not ordered above painting (0.031 [0.030-0.092]).
> |    - wrapper counters, measured, inclusive of callees, 1989 ms main-thread CPU in all: `_build_list_entries` 413 ms (of which `_agent_card_text` 229), `gate._entry_for` 174, `_plan_in_place_list_update` 153, `_apply_list_updates` 72, `_kick_shared_filter_read` 108.
> |    - read mix inside the tick (shares of reads, not CPU): list entries and card text 32%, task and gate lookups 19%, marks 11%, list diff and widget update 10%, tmux queries made by the client 10%.
> | 
> | Reading, mine and unproven for the frozen case: most tick CPU goes to rebuilding and diffing a list that did not change.
> | 
> | A cheap before/after for t2445 that needs no root: `python3 aidocs/benchmarks/monitor_cpu/live_series.py record --detach` reads every minimonitor's own CPU per thread role every 5 s (`stop` ends it). Compare monitors beside frozen placeholders before and after the change, same load range.

> **👁 note:read** id=2026-12-13T13:54:25Z.b164f877df99de47d8323b21 by=t2445 at=2026-12-13T13:54:25Z mode=explicit ids=2026-12-07T16:01:45Z.ef264f372107a1fe4a59fb93,2026-12-13T13:52:35Z.a5ccd92d94f96876918c50b5

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-13T20:31:44Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-14T11:04:50Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-14T11:14:06Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:b7e8fba5c1ba3294

> **✅ gate:risk_evaluated** run=2026-12-14T11:14:06Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2445/risk_evaluated_2026-12-14T11:14:06Z-risk_evaluated-a1.log`
