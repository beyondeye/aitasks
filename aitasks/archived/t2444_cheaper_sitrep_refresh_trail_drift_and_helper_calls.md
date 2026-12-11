---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: medium
depends: [2443]
issue_type: performance
status: Done
labels: [sitrep, trails, performance]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 4a36c12bb96d.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2034
implemented_with: claudecode/opus5_5
created_at: 2026-12-07 12:35
updated_at: 2026-12-11 12:36
completed_at: 2026-12-11 12:36
---

## Context

Follow-up to the CPU analysis of 2026-12-07 (evidence: t2443, sections "Measured evidence" and "Evidence appendix", outputs A and B; related investigation: t2437).

Inside the sitrep refresh (`.aitask-scripts/lib/sitrep_refresh.py`), the trail drift check is the hot spot. `_drift_output` runs `aitask_trail_gather.sh drift --trail <handle>` as a subprocess per trail item and per direction (`run_drift`, `drift_facts`). Sampled on the live host: about 1.1 CPU-s per call, 136 calls per minute, 2.45 cores in a 120 s window (with 86 monitors each running the refresh). The refresh of the aitasks root costs 9.9 CPU-s per run, most of it apparently drift.

The rest of the pass is mostly Python interpreter start-up for many short helper calls. Sampled launch rates: `sitrep_harvest.py plan record ... --backfill-links` about 295/min at ~0.06 CPU-s each, `aitask_artifact.sh get` about 287/min, `agent_sessions.py show` about 209/min, `tmux_bootstrap` about 182/min. About 70 processes per second were created host-wide.

## Verify first

These numbers were taken while every monitor repeated the pass. After the dependency lands the same work should run once per interval, so re-measure before changing anything:

1. Record CPU-s per refresh run per root and per `harvest all` run, and the count and cost of `drift` calls inside one run (e.g. `py-spy` or `cProfile` on one `trail_gather.py drift` call, and a count of subprocesses per run).
2. If the whole pass is below a threshold worth chasing (suggest: under 0.1 cores averaged over the interval on a host like the one measured), close this task with the measurement and no code change.

## Candidate changes, if the measurement justifies them

- Cache the drift verdict keyed on everything the drift reads (trail content hash plus the task-data state it compares against), so an unchanged trail against unchanged task data is not recomputed. The key must cover every consumed input.
- Call the drift and harvest logic in-process from the refresh worker instead of one interpreter per item, keeping the per-call cap (`DRIFT_CAP`) and the kill-the-group deadline behaviour.
- Batch the per-record helper calls (`plan record`, `artifact get`, `agent_sessions show`) into one invocation per pass.
- Profile what one `drift` call spends its 1.1 CPU-s on before choosing among these.

## Constraints

- The refresh's verdict texts (`drift CURRENT`, `drift STALE (<n>)`, `drift unavailable`, `drift error`) and the "hash and verdict describe one version of the trail" rule in `drift_facts` must not change.
- A cached verdict must never be served when its inputs cannot be read.

## Verification

Before/after CPU-s per refresh run per root on the same store state, plus the existing sitrep refresh and trail gather tests.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2437** id=2026-12-07T16:01:42Z.96b24bd18f7216814b16788e from=t2437 from_verified=yes at=2026-12-07T16:01:42Z base=759817547fd887c411d075d863d4b3270311b48e base_branch=main dirty=yes host=omg16
>
> | Finding from t2437 for this task: one shadow pane added about 2.1 at 4 clients (one replicate): one aitask_shadow_capture.sh and one set-option per tick, plus 0.57 in the status server. Separately, the per-tick shadow lookup (`list-panes -a` in the maintenance worker) runs in every subscribed minimonitor even when no shadow pane exists and costs 1.2-1.4 at 8 clients; t2449 covers that lookup.
> | 
> | Source: aidocs/benchmarks/monitor_cpu/results_t2437.md (commit bff3a03ef). Figures are percent of one core on a synthetic workload (12 fake agents, shared mode, Python status server, one Linux host) and are upper bounds from remove-the-work switches. Advisory context from the t2437 investigation, not an instruction. New tasks from it: t2449 (stop per-tick tmux forks in a subscribed minimonitor), t2450 (coarser idle badge).

> **✉ note:t2443** id=2026-12-09T16:17:11Z.1735567266699a5bf9dbd159 from=t2443 from_verified=yes at=2026-12-09T16:17:10Z base=8f433bc3e0149961e1b482b79706cb4cd5889113 base_branch=main dirty=yes host=omg16
>
> | Advisory, from t2443 (landed in 8f433bc3e). Three things relevant to making the sitrep refresh cheaper:
> | 
> | 1. The refresh is no longer started by each monitor. It runs inside the maintenance pass (`.aitask-scripts/lib/maintenance_pass.py`, `_roots`), once per project root per 600 s per tmux server, with `--budget` clamped by the pass's deadline (60 s when there is time). The old `_maybe_refresh_sitrep` in `monitor/monitor_shared.py` is gone, so line references to it are stale.
> | 2. Under a pass the refresh receives `AITASK_MAINTENANCE_LOCK_FDS`: its item and direction workers get the descriptors via `pass_fds`, and the writer runs behind `maintenance_pass.py deadline`. A change to those spawn sites in `lib/sitrep_refresh.py` must keep both; Tests 23 and 24 of `tests/test_sitrep_refresh.sh` pin them.
> | 3. Measurement: `aidocs/benchmarks/monitor_cpu/maint_children.py <seconds>` attributes CPU per helper, root and parent; results in `aidocs/benchmarks/monitor_cpu/results_t2443.md`. On 2026-12-09 one `sitrep_refresh.py run` for root `aitasks` cost 7 to 25 CPU-seconds, and it was the largest single item (2.5 to 2.7 of about 4 cores host-wide while older framework copies still ran it per monitor). Those per-run figures were taken on a loaded host and are not a benchmark.

> **👁 note:read** id=2026-12-09T18:21:57Z.d25a03996765f21382e15c68 by=t2444 at=2026-12-09T18:21:57Z mode=explicit ids=2026-12-07T16:01:42Z.96b24bd18f7216814b16788e,2026-12-09T16:17:11Z.1735567266699a5bf9dbd159

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-10T08:14:12Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-11T10:35:52Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-11T10:36:53Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:162901bc9b0e20e8

> **✅ gate:risk_evaluated** run=2026-12-11T10:36:53Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2444/risk_evaluated_2026-12-11T10:36:53Z-risk_evaluated-a1.log`
