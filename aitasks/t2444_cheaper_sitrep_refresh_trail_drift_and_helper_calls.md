---
priority: medium
effort: medium
depends: [2443]
issue_type: performance
status: Ready
labels: [sitrep, trails, performance]
anchor: 2034
created_at: 2026-12-07 12:35
updated_at: 2026-12-07 12:35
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
