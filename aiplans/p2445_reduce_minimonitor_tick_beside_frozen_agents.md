---
Task: t2445_reduce_minimonitor_tick_beside_frozen_agents.md
Base branch: main
Output branch: main
---

# t2445 — Measurement phase: is a frozen-specific tick reduction worth it?

## Context

t2445 asks whether minimonitors beside frozen-agent placeholders waste enough
CPU to justify special handling. Three review rounds turned the candidate
design into the following:
- a dormancy state machine with five probe outcomes;
- read sequence numbers in `SharedServerOption`;
- a re-armable filter gate;
- served-mode conditions.

The measured benefit does not yet support that. The latest live reading
(`results_t2484.md:417`) is 30 such monitors at 0.120 cores in total. If half
their main-thread work disappeared, that would save about 0.04 cores, before
counting subprocess and tmux CPU.

**This plan is the measurement phase only. It ends with a decision.** No
minimonitor app code changes. The decision is to be taken from measured
absolute savings, including subprocess, tmux and status-server CPU, in
three ways:
- set against the complexity each design adds;
- with priority to general improvements that t2224 (render on push) and
  t2421 (list-only rerender) can reuse;
- accounting for t2462 (frozen viewers open/close dialog), which reduces how
  many frozen viewers stay open.

t2445 stays open until that decision.

**Designs to compare** (as upper bounds from remove-the-work ablations in
`aidocs/benchmarks/monitor_cpu/mm_probe.py`):

| Design | Ablation | Scope | Status |
|---|---|---|---|
| D1 frozen-specific dormancy (the reviewed plan) | **new `a11`**: after the first full refresh, skip every tick while the followed agent is frozen | beside-frozen clients only | upper bound: it also ignores visibility, so it skips at least as much as the real design would |
| D2 upkeep/display split: skip display rebuild when nothing displayed changed | `a5a` (existing) | every client | general; reusable by t2224, t2421 |
| D3 skip the whole refresh when nothing displayed changed | `a5b` (existing) | every client | general, broader bound for D2 |
| D4 no per-tick shared filter / key-hint reads (centralize them) | `a3f,a3k` (existing) | every client | general |

The bench workload has quiet agents or changing agents. On a quiet workload
D1–D3 overlap. On a **changing** workload, D2 and D3 skip little, while D1
still skips every tick beside a frozen agent. That pair shows what the
frozen-specific design adds on top of the general one.

## Steps

### M0. Tooling (benchmark only — `aidocs/benchmarks/monitor_cpu/`)

1. `mm_probe.py`: add ablation `a11` to `ABLATIONS` ("tick skipped while the
   followed agent is frozen, after the first full refresh; upper bound for
   frozen-window dormancy").
   - **Where it goes.** It is implemented **inside the existing `refresh`
     wrapper** (`mm_probe.py` ~line 411), next to the `a5b` skip, so that the
     tick counters still see every timer tick. Patching `_tick_refresh` would
     bypass the counters and the flush.
   - **The skip.** On a timer tick (`scan=False`, no `_request_scan`), with
     `self._own_frozen_state is not None` and `_probe_rendered >= 1`, it bumps
     `ticks_skipped_frozen` and returns.
   - **The flush.** Before returning it runs the same
     `P.flush()`-when-10-s-due check the `finally` runs. The `a5b` early
     return gets that flush check too, a fix to an existing gap: today a
     skipped interval persists no record.
   - **Activation counter.** Independently of any switch (whenever `counters
     or abl`), it bumps `ticks_eligible_frozen` on every timer tick where
     **exactly the `a11` pre-skip conditions** hold: a timer tick,
     `_own_frozen_state is not None`, and `_probe_rendered >= 1`. Activation is
     therefore observable apart from the skip, and the expected count needs
     no initialization offset.
   - **Order.** The `a11` check runs **before** `a5b`'s. In combined arms,
     each skipped tick is attributed to exactly one switch.
   - **A bound, not the design.** The ablation has no visibility check: the
     real design would skip only in windows nobody views.
2. `summarize.py`: add a grouping by the arm's `beside_frozen` flag
   (`bench.py:383`). It must **keep the existing accounting** (`summarize.py`
   ~line 40):
   - **Per-client figure:**
     - in shared mode, `own_pct + child_pct`. A shared client's
       `persistent_pct` is the status server itself, which is excluded,
       exactly as `summarize.py` already does;
     - in inproc mode, `own_pct + child_pct + persistent_pct`, where the
       persistent child is the client's own control client.
   - **Whole-arm total:** reuse the existing total function unchanged:
     clients, plus tmux, plus the status server and its children, each counted
     **once**. The grouping only re-slices the client part, and a self-check
     asserts that the groups sum to the existing client total.
   - `own_pct` is also reported on its own per group, because the live
     0.40 %/monitor reading (`results_t2484.md`) is own-process CPU only.

### M1. Baseline and noise (shared mode, quiet, `--frozen`)

1. Build the template from a scratch detached worktree at HEAD
   (`bench.py snapshot`, the t2450 method).
2. Run **one A/A pair per workload**, each pair concurrently:
   ```
   bench.py arm --base <tpl> --name t2445_aa_<quiet|changing>_<a|b> --agents 12 \
       --clients 8 --mode shared --panes <quiet|changing> --frozen --launch probe0
   ```
   Use `--launch probe0`, so that every comparison arm shares the probe
   launcher with zero ablations; `plain` cannot carry ablations.
   - Each workload's A/A matched-window difference gives its own floors: one
     for the **whole-arm total**, one for each **per-group** mean.
   - Every M2 claim is judged against the floor of its **own** workload.
   - t2437's same-round spreads (quiet 0.11, changing 0.17,
     `results_t2437.md:69`) are reported alongside as a cross-check only.
4. **Profile of frozen-neighbour instances (task §Verify first 2; diagnosis
   only).**
   - Run one arm with `--launch probe1 --frozen --panes quiet --mode shared`.
     It records the existing timing sites (the `_refresh_data` wrapper and the
     `mm_probe.py` site list at ~line 55: `_kick_shared_filter_read`,
     `_build_list_entries`, gate lookups and the others).
   - Report per-site counts and CPU **grouped by `beside_frozen`**, frozen
     neighbours separately from live ones.
   - Carry the `results_t2484.md` caveats: inclusive counters that span an
     `await` include other tasks' CPU and are not comparable; work outside the
     sites is unmeasured; the instrumented run's absolute CPU is inflated.
   - This run is **excluded from every savings comparison**. It only names
     reusable targets, for example what the D2 split would skip.
3. Inproc baseline (`--mode inproc`, quiet, the same flags), grouped by
   `beside_frozen`. This is descriptive only: section 1 of the task asks for
   it, and no savings are claimed from it. D1 would not apply in inproc mode
   (no shared server), and the figure says what that exclusion leaves on the
   table.

### M2. Ablation pairs (each run concurrently with a base arm, matched windows)

All arms use the same flags as M1 plus `--abl <x>`:

**Standalone pairs** (base vs one design):

| Pair | Workload | Answers |
|---|---|---|
| base vs `a11` | quiet, changing | D1 standalone bound |
| base vs `a5a` | quiet, changing | D2 standalone bound |
| base vs `a5b` | quiet, changing | D3 standalone bound |
| base vs `a3f,a3k` | quiet | D4 standalone bound |

**Incremental pairs** (D1's marginal bound once a general design is in place,
measured directly, never by subtracting standalone figures):

| Pair | Workload | Answers |
|---|---|---|
| `a5a` vs `a5a,a11` | quiet, changing | what D1 adds on top of D2 |
| `a5b` vs `a5b,a11` | quiet, changing | what D1 adds on top of D3 |

The removed work overlaps between designs, and `a11` touches only
beside-frozen clients while `a5a` and `a5b` touch every client. That is why
standalone figures are never subtracted from each other. The existing
comma-separated `MM_ABL` mechanism carries the combined arms.

How each pair is read:
- **Saving.** The saving is the first arm minus the second, as a whole-arm
  total and per group. It is valid only for matched windows with ≥ 75 %
  overlap, and it counts only above **that workload's** A/A floor.
- **Upper bounds only.** Every figure is labelled an **upper bound from a
  remove-the-work ablation**, never an achievable production saving. `a11`
  ignores visibility and upkeep, and `a5a`/`a5b` skip on bench-defined
  eligibility.
- **Reporting.** Standalone and incremental bounds are reported in separate
  tables.
- **Bench scale.** Everything is first stated at bench scale: 8 clients, 4 of
  them beside frozen, one shared server.

### M3. Scale to this host, and the t2462 adjustment

- Population: read it live with `live_series.py` snapshot grouping (monitors
  beside frozen, beside live, with a shadow, per framework copy). Use the
  latest recorder data if a recorder is running; otherwise take one
  snapshot.
- Scale **client-side** savings per eligible subscribed client only:
  - D1: monitors beside frozen agents that are subscribed to a shared server;
  - D2, D3 and D4: every subscribed monitor.

  Monitors that scan in-process are excluded from every extrapolation.
- **Shared costs are not multiplied.** The status server's and tmux's shift
  is a per-server figure at bench scale (one server, 8 clients). Report it
  once, per server, with the assumption stated, for example "assumes the
  server-side shift is proportional to subscribed clients, observed at 8".
  Never multiply it by the number of monitors.
- Cross-check the bench's beside-frozen **`own_pct`** against the live
  0.40 %/monitor, which is own-process CPU only. The cross-check uses no
  child or server CPU.
- **t2462.** Read its task file, then state how many frozen-viewer
  minimonitors would remain if users close the viewers they do not watch.
  - The fraction is not measurable now. Give D1's host-level saving for the
    current population and for a hypothetical reduced one: "if half the
    frozen viewers were closed". Mark the reduced figure as an assumption.

### M4. Results and decision brief

- Write `aidocs/benchmarks/monitor_cpu/results_t2445.md`:
  - method, arms, windows and load range;
  - the A/A floor;
  - for each design, its saving as a whole-arm total and per group, its
    host-scaled saving and the t2462 adjustment;
  - a **complexity column**:
    - D1: the reviewed dormancy plan (state machine, identity re-confirmation,
      filter gate with read sequence numbers, served-mode rule);
    - D2/D3: the upkeep/display split, reusable by t2224 and t2421;
    - D4: centralized shared-option reads, in tension with t2422 only if it
      adds state.
- Add a README pointer line.
- Then **stop and ask the user** (`AskUserQuestion`), with the table in the
  question text and one recommended option. The options are:
  1. Close t2445 without an app change, and create a general task (D2/D3,
     and/or D4) or fold it into t2224/t2421.
  2. Keep t2445 open for D1, re-planned as a smaller design, only if M2
     shows substantial extra savings over D2/D3.
  3. Other.

  No follow-up task is created and no app code is changed before that
  answer.

## Verification

- `bench.py selfcheck` / `run_arm.sh --selfcheck` passes before the runs.
- Every reported window is `valid` (no reject reasons), and every pair
  overlaps ≥ 75 %.
- **Activation evidence for `a11`, from the counters, never from the CPU
  shift.** Check it in every standalone and combined arm, per client:
All the counts below are **counter deltas over the steady measurement
window**, between the first and last flushed records inside it, so
initialization falls outside the window.
  - **Beside-frozen clients:** Δ`ticks_skipped_frozen` equals
    Δ`ticks_eligible_frozen`, and both are non-zero.
  - **Beside-live clients:** both deltas are `0`.
  - **Combined arms:** `ticks_skipped_whole` (`a5b`) and
    `ticks_skipped_frozen` never count the same tick. The order rule
    guarantees this, and the deltas must sum to at most Δ`ticks_timer`.
  - **Persistence:** flushed records span the window with no gap greater than
    the flush interval plus one tick plus scheduling tolerance, that is
    10 s + 3 s + 2 s = **15 s**. A flush is checked only when a callback runs,
    so a regular 3 s tick normally flushes at about 12 s.

  Interpreting the result:
  - An activated switch with a small saving is a **valid result**, and it is
    reported as such.
  - A beside-live CPU shift is reported against its A/A floor. On its own it
    proves no leakage while the counters show `0` skips for those clients.
- `website/check_links.py` is not needed: no website page changes.

## Risk

### Code-health risk: low
None identified. Only the benchmark tooling under
`aidocs/benchmarks/monitor_cpu/` changes, and no framework or app code.

### Goal-achievement risk: medium
- The bench workload (12 fake agents, `@aitask_frozen` set on a quiet fake
  agent, no attached clients) may not represent the live host, so a
  bench-scale saving may mis-state the host-level one. · severity: medium ·
  → mitigation: none (the M3 cross-check against the live 0.40 %/monitor;
  any disagreement is reported, not reconciled away)

## Step 9 reference

The decision in M4 decides what follows:
- **Close:** Step 8 commits the tooling and results (`performance:` type,
  as t2444 did), then Step 9 archival.
- **Continue:** a re-plan of t2445 before any implementation.
