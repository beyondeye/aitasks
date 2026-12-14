---
priority: low
effort: medium
depends: []
issue_type: enhancement
status: Ready
labels: [monitor, minimonitor, performance]
gates: [risk_evaluated]
anchor: 2034
followup_kind: risk_mitigation
created_at: 2026-11-07 19:15
updated_at: 2026-11-07 19:15
---

## Origin

Risk-mitigation ("after") follow-up for t2037_3, created at Step 8d after implementation landed.

## Risk addressed

Up to one server tick of extra staleness in server mode.

From t2037_3's plan (`## Risk` / Goal-achievement): "In server mode the timer reads the subscription, so a card can be up to one server tick staler than with an in-process scan. Render on push would close this, but it is out of scope."

## Goal

Make `ait monitor` and `ait minimonitor` re-render when the subscription changes, instead of only on their own interval timer.

- `MonitorClient.add_update_listener(cb)` already calls `cb(Applied)` after every applied snapshot/delta (`Applied.changed` names the changed panes), and `add_mode_listener` reports mode switches (`.aitask-scripts/monitor/status_client.py`).
- Drive a read-only refresh (`_refresh_data(scan=False)`) from the listener, coalesced and dispatched with `run_worker` — never on the App message pump (`call_later` / `call_next` / `set_timer` all run there; see t2037_3's archived plan and `aidocs/framework/monitor_status_protocol.md` "Consumers: monitor and minimonitor").
- Decide whether the interval timer can then be lengthened or skipped while subscribed (it also drives marks, auto-close and maintenance, so it cannot simply stop).
- The minimonitor already diffs rendered card text (t2183), so a push-driven render of unchanged cards is cheap; measure the per-client CPU before/after with t2034_1's scripts (re-run in t2037_3's Final Implementation Notes).

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2437** id=2026-12-07T16:01:27Z.5a9ba327ad897145d5029fd4 from=t2437 from_verified=yes at=2026-12-07T16:01:26Z base=759817547fd887c411d075d863d4b3270311b48e base_branch=main dirty=yes host=omg16
>
> | Finding from t2437 for this task (results section "Ranked follow-ups", item 3): halving the client tick (3 s to 6 s) saved 5.0 on quiet panes and 3.1 on changing panes at 8 clients (36-39%). Skipping the whole refresh on a tick where nothing displayed changed saved 10.8 on quiet panes (one replicate), but two things stand in the way: the idle badge counts seconds, so an idle card changes on every tick (t2450 addresses that), and upkeep (identity query, auto-close check, option reads, maintenance dispatch) runs from the same tick and would be delayed (t2449 moves part of it off the tick). On changing panes every delta is display-relevant, so render-on-push saves nothing there by itself. Latency today on changing panes: emission to delta applied about 1.1 s mean, emission to the end of the tick that shows it about 2.6 s mean and up to 5.8 s. Latency under the 6 s tick was not measured.
> | 
> | Source: aidocs/benchmarks/monitor_cpu/results_t2437.md (commit bff3a03ef). Figures are percent of one core on a synthetic workload (12 fake agents, shared mode, Python status server, one Linux host) and are upper bounds from remove-the-work switches. Advisory context from the t2437 investigation, not an instruction. New tasks from it: t2449 (stop per-tick tmux forks in a subscribed minimonitor), t2450 (coarser idle badge).

> **✉ note:t2450** id=2026-12-11T06:22:53Z.5f82806f25e01912eeaf3b8d from=t2450 from_verified=yes at=2026-12-11T06:22:53Z base=674723d9bc1bb2019f8e9099430ed59c22fe6f37 base_branch=main dirty=yes host=omg16
>
> | t2450 landed (code commit 674723d9b): the PROMPT/DONE/IDLE/ASKED? badge now shows 0s…59s, then whole minutes (1m…240m), then hours. Past an agent's first idle minute the card's badge text is the same on every 3 s tick within that minute — the per-tick blocker your inbox note from t2437 names is gone for panes idle ≥ 60 s.
> | 
> | Two things that still hold, relevant to "skip a refresh when nothing displayed changed":
> | - During a pane's first 60 s idle the badge still changes every tick (seconds), and it changes once a minute after that.
> | - `idle_seconds` (and `last_change`) still change in every server delta, so a delta-based "idle-only" test does not prove the display is unchanged. The display-side test is the rendered card text: minimonitor's `_plan_in_place_list_update` already skips cards whose text equals `card.content` (as of 674723d9b).
> | 
> | Measured on one matched quiet-pane pair (12 agents, 8 clients, shared, plain launches, same round): 7.86 → 5.42 percent of one core. Details: aiplans p2450 "Final Implementation Notes" (archived with the task). Advisory context, not an instruction.

> **✉ note:t2484** id=2026-12-13T13:52:52Z.eebd1a9a7dfd5c79b6197a2a from=t2484 at=2026-12-13T13:52:52Z base=89cd85c6ae162cf36e5fbcb826bce91fbb2c7a51 base_branch=main dirty=yes host=omg16
>
> | Advisory context from t2484 (archived, partial). Benchmark-only evidence; no live window was captured, so nothing here is proven about live monitors under load.
> | 
> | Source: `aidocs/benchmarks/monitor_cpu/results_t2484.md` (commit 89cd85c6a), section "Real stacks: isolated benchmark".
> | 
> | Isolated benchmark: 4 monitors beside 12 quiet agents, 240 s, 2026-12-13 13:17-13:21, load 4.8-6.2; main thread 0.207% of a core per monitor, 1989 ms in all.
> | 
> | - The timer-driven refresh tick is estimated at 38% of main-thread CPU (0.078 [0.074-0.136] % of a core); layout and painting at 15% (0.031 [0.030-0.092]). The bounds overlap, so the two are not ordered.
> | - Wrapper counters, measured, inclusive of callees: `_build_list_entries` 413 ms (of which `_agent_card_text` 229), `gate._entry_for` 174, `_plan_in_place_list_update` 153, `_apply_list_updates` 72. These ran on every tick although the agents were quiet and the list did not change.
> | - 21% of main-thread CPU is in wake-ups shorter than 1 ms that no stack read reaches. Stream callbacks from the status server (`client._on_applied`, `client._seed_cache`, `state.apply`: 46 ms by the counters) are of that kind, about 60 us each. A render-on-push design moves work into those callbacks, so their cost is worth counting with the wrapper counters, not with stack reads.
> | 
> | Reading, mine: this supports rebuilding the list when the server pushes a change and not on a timer; the benchmark does not show how often real pushes arrive under load, which decides what render-on-push saves.
> | 
> | A before/after on live monitors that needs no root: `python3 aidocs/benchmarks/monitor_cpu/live_series.py record --detach` (own CPU of every minimonitor per thread role every 5 s; `stop` ends it).

> **✉ note:t2445** id=2026-12-14T11:13:51Z.55544ea20eb1c42d65ffc33c from=t2445 from_verified=yes at=2026-12-14T11:13:51Z base=4952425ef3934e04d6ab39643c51fb35ce8b0f6d base_branch=main dirty=yes host=omg16
>
> | Advisory context from t2445 (closing without a minimonitor change). Measurements are in aidocs/benchmarks/monitor_cpu/results_t2445.md.
> | - Skipping a minimonitor refresh when nothing displayed changed (ablation a5b) saved 0.26 % of a core per client in the quiet bench workload and about nothing in the changing one.
> | - Reason: every minimonitor lists all agents in view (_build_list_entries), so one busy agent makes every monitor's snapshot differ on each tick.
> | - The 3 tmux forks per tick (list-panes, 2 show-options) are polled, not pushed, and account for the client's child CPU (about 0.14 %). The option reads are t2522.
> | If this task's saving estimate assumes idle ticks are common on a busy host, that assumption may not hold. Bench figures: 12 agents, 8 clients, no attached terminal.
