---
priority: medium
effort: medium
depends: []
issue_type: performance
status: Ready
labels: [monitor, performance, sitrep]
anchor: 2034
created_at: 2026-12-11 12:14
updated_at: 2026-12-11 12:14
---

## Observation (t2444, 2026-12-11)

t2444 traced three complete scheduled maintenance passes for tmux key `2d0b888256e321e6` (this checkout) with `aidocs/benchmarks/monitor_cpu/pass_trace.py`. The results are in `aidocs/benchmarks/monitor_cpu/results_t2444.md`. Two passes were under the 0.1-core threshold; the third was well over it:

| | Window A (2026-12-09) | Window B (2026-12-10) | Window C (2026-12-11 11:52–12:04) |
|---|---|---|---|
| Whole pass | 54.8 CPU-s (0.091 cores), sampled, no upper bound | 47.6–53.3 CPU-s (0.079–0.089) | **at least 99.2 CPU-s (0.165)**: read at exit, counted from first sighting |
| Roots served | 5 | 5 | 4 (no `animeless`) |
| 1-minute load | 9–13 | 31 → 3.6 | 41–43 |
| crash check, `aitasks` | 2.0 | 0.4 | **29.1** |
| `harvest all` | 6.9 | 5.9 | **13.7** |
| frozen reconcile | 4.2 | 3.4 | **7.6** |
| refresh, all roots | 38.1 | 33.9 | at least 34.3 |

The refresh, t2444's subject, did not grow. The increase came from three steps:

- **Crash check for `aitasks`** (`aitask_sitrep_harvest.sh crashed --root …/aitasks`): 36 s wall, 29.1 CPU-s. Under it the trace counted 76 `aitask_sitrep_todo.sh retain` calls (10.0 CPU-s with their `sitrep_todo.py retain`, 1.3) and 52 `aitask_sitrep_todo.sh recovery-apply` calls (9.8, plus 2.2 in `sitrep_todo.py recovery-apply`). Windows A and B had nothing like these counts. This looks like a crash-recovery batch: many agents found crashed at once.
- **`harvest all`**: 13.7 against 6–7, with 57 `sitrep_harvest.py plan` launches (5.0–5.6 CPU-s).
- **Frozen reconcile** (`agent_freeze.py reconcile`): 7.6 against 3–4.

Window C ran at load 41–43, which inflates every per-process figure somewhat. Load alone does not explain the 15× crash-check growth, because that growth comes with new call counts.

## Goal

Find out what the crash check, `harvest all` and the frozen reconcile cost during a recovery batch, and cut what is per-item interpreter start-up or repeated work. Keep a whole pass under about 0.1 cores averaged over the 600 s interval, even during a batch.

## Steps

1. **Record the state first.** Do this before changing anything. Record the number of crashed or orphaned items the crash check processed in window C, from `.aitask-sitrep/` state and its receipts and harvest records. Confirm that a batch of that size explains 76 `retain` and 52 `recovery-apply` calls: one call per item, or several. If it is not a batch, the cause is open.
2. **Reproduce on an isolated socket with HEAD.** Seed N crashed agents in a scratch project and run one pass with `pass_trace.py --tmux-key <key>`. Scale N to find the per-item cost of each of the three steps. Never point this at live task data.
3. **Look for per-item subprocess launches** in the crash check (`aitask_sitrep_harvest.sh crashed` → `sitrep_todo.sh retain` / `recovery-apply`), in `harvest all` (`sitrep_harvest.py plan` per agent) and in the reconcile. The candidates are batching several items into one helper call, or one in-process call per root. Keep each helper's locked-writer and receipt semantics: the sitrep todo list is written only through its locked writer (see `aidocs/framework/sitrep.md`).
4. **Measure again** with `pass_trace.py` on a live pass after the change. Report the whole pass with its `exit=` state, as `results_t2444.md` does.

## Not in scope

- The refresh's trail drift calls (about 20–26 CPU-s per pass). t2444 covers them and records how to cut them ("What would reopen this"). On the measured (sampled, lower-bound) figures, even if the per-run dedupe avoided every direction-worker call (about 12 CPU-s; their overlap with the item worker's trails was not measured), window C would be left at about 0.145 cores: a scenario, not a bound.
- The passes that do no observed work, and the client-path launch rate: t2491.
- The other projects' monitors running pre-t2443 framework copies: t2482 and upgrading those copies.
