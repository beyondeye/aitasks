# Is a frozen-specific tick reduction worth it? (t2445)

Measurement phase only: no minimonitor code was changed. It compares a
frozen-window dormancy (D1) with three general designs (D2–D4) as
remove-the-work upper bounds, then scales them to this host.

## Method

- **Bench:** `bench.py arm` with 12 agents, 8 clients, `--frozen`, so 4
  clients sit beside a frozen stand-in and 4 beside a live agent. Shared
  status server, `--launch probe0`, 2 × 60 s windows. Every arm of a round ran
  concurrently (`run_matrix.py --only-extra --extra rounds_t2445.json`).
- **Framework code:** HEAD `63a0a80c2`. The template is a `git archive` of
  HEAD, so uncommitted edits elsewhere were not measured.
- **Host:** 24 CPUs, load during the rounds 1.3–4.4. All 42 windows were valid.
  Every matched pair overlapped by at least 75 %.
- **Tables:**
  `summarize.py --out B/out --groups --pair A:B …` and
  `summarize.py --out B/out --profile t2445_diag_probe1_q`.
- **Units:** all bench figures are % of one core. "Client" means
  own + child CPU. In shared mode a client's persistent child is the status
  server, which is counted once, in "server".

| Design | Ablation | What it removes |
|---|---|---|
| D1 frozen-window dormancy | `a11` (new) | every timer tick while the followed agent is frozen, after the first refresh. No visibility check and no upkeep, so it is an upper bound |
| D2 upkeep/display split | `a5a` | the display rebuild on ticks where nothing displayed changed |
| D3 skip the refresh when nothing changed | `a5b` | the whole refresh on such ticks |
| D4 centralised shared-option reads | `a3f,a3k` | the per-tick filter and key-hint reads (2 `tmux show-options` forks per tick) |

## Noise floors (A/A pair per workload, matched windows)

| Workload | Whole-arm total | Per-group client mean |
|---|---|---|
| quiet | 0.02 | ≤ 0.01 |
| changing | 0.12 | 0.01 |

t2437's same-round spreads (quiet 0.11, changing 0.17) are larger. They are
used here as a cross-check: every saving below that is called real exceeds
them as well.

## `a11` activation (counter deltas over the steady window)

| Arms | Frozen clients | Live clients | Persistence |
|---|---|---|---|
| all six arms carrying `a11` | skipped = eligible = 144/144 | 0/0 | largest gap between flushes 12.0 s (limit 15 s) |

- In the combined `a5b,a11` arms, `a11` took the frozen clients' ticks and
  `a5b` took the live clients' ticks. No tick was counted twice.

## Standalone upper bounds

Each figure is a matched-window saving, the baseline minus the switch, taken
as the mean of the two baselines.

| Design | Workload | Whole-arm total | Per frozen client (own / client) | Per live client (own / client) | tmux | server |
|---|---|---|---|---|---|---|
| D1 `a11` | quiet | 1.14 | 0.13 / 0.27 | 0.00 / 0.00 | −0.09 | 0 |
| D1 `a11` | changing | 1.14 | 0.13 / 0.27 | 0.00 / 0.00 | −0.11 | 0 |
| D2 `a5a` | quiet | 0.28 | 0.04 / 0.05 | 0.04 / 0.04 | −0.01 | 0 |
| D2 `a5a` | changing | −0.07 (noise) | 0 | 0 | 0 | 0 |
| D3 `a5b` | quiet | 2.18 | 0.12 / 0.26 | 0.12 / 0.25 | −0.20 | 0 |
| D3 `a5b` | changing | −0.16 (noise) | 0 | 0 | 0 | 0 |
| D4 `a3f,a3k` | quiet | 0.94 | 0.02 / 0.11 | 0.02 / 0.11 | −0.10 | 0 |

## Incremental upper bounds (D1 on top of a general design, measured directly)

| Pair | Workload | Whole-arm total | Per frozen client (client) | Per live client |
|---|---|---|---|---|
| `a5a` → `a5a,a11` | quiet | 1.01 | 0.23 | 0.00 |
| `a5a` → `a5a,a11` | changing | 1.17 | 0.27 | 0.01 |
| `a5b` → `a5b,a11` | quiet | 0.01 | 0.01 | 0.00 |
| `a5b` → `a5b,a11` | changing | 1.17 | 0.27 | 0.00 |

**What this shows:**
- **Quiet workload.** When nothing in view changes, D3 already removes almost
  everything D1 would.
- **Changing workload.** As soon as anything in view changes, D2 and D3 remove
  nothing, while D1 still removes about 84 % of a beside-frozen client's CPU.
- **Why one agent is enough.** A minimonitor lists every agent it can see, not
  only its own window (`_build_list_entries`). One busy agent anywhere in view
  is therefore enough to make D2/D3 ineligible for every monitor. On a host
  with live agents at work, the changing row is the realistic one.

## Where a beside-frozen tick goes (diagnostic `probe1` arm, excluded from savings)

- **Profile.** Per client-minute, the beside-frozen profile is the same as the
  beside-live one:
  - process CPU 119 ms against 118 ms;
  - `_refresh_data` 59 ms;
  - `_build_list_entries` 21 ms;
  - `_update_own_window_info` 15 ms;
  - `_agent_card_text` 14 ms;
  - `_kick_shared_filter_read` 7 ms;
  - gate lookups 6 ms.
- **Forks.** Every tick forks 3 tmux clients: `list-panes` for the own-window
  check and 2 `show-options` for the shared filter and the key hints. That is
  60 forks per client-minute, and it is where a client's child CPU goes
  (bench 0.14 %, live 0.146 %).
- **Caveats** (the same as `results_t2484.md`):
  - async sites are inclusive of whatever ran while they awaited, so sites
    overlap and do not add up;
  - work outside the timed sites is unmeasured, about half the process CPU
    (Textual's own work);
  - absolute figures from an instrumented run are inflated.

A frozen neighbour gives the monitor nothing less to do: its tick is a
live monitor's tick.

## Inproc baseline (descriptive only)

- Quiet, 8 clients scanning in process: whole arm 8.50, against 3.58 shared.
- Per frozen client: 0.53 own, 0.71 with children and the control client.
- D1 would not apply in inproc mode. The live population below has no
  in-process monitors (82 of 82 are subscribed), so that exclusion leaves
  nothing on the table today.

## This host (2026-12-13, `live_series.py groups` plus /proc sampling)

**Population:** 82 minimonitors, all subscribed to one status server.
- 62 sit beside a frozen agent (aitasks 31, thinking_backend 16,
  thinking_app 13, aitasks_go 2).
- 20 sit beside a live agent.

**Live CPU per beside-frozen monitor:**
- own CPU 0.60 % over 120 s (median 0.59);
- reaped-child CPU 0.146 % over 60 s;
- the group as a whole: 37.2 % own plus 9.1 % child, about 0.46 cores.
- Beside-live monitors: 0.72 % own and 0.56 % child.

**Cross-check against the bench.**
- **Child CPU agrees:** bench 0.14 against live 0.146.
- **Own CPU does not:** the bench reads 0.18 against 0.60 live (t2484 measured
  0.40 with 30 monitors). The bench lists 12 agents and has no attached
  terminal; live monitors list up to 82, and the cost of building lists and
  cards grows with that. The gap is left unexplained beyond that: bench-scale
  own-CPU savings understate the live ones.

**Host-level upper bounds.**
- Client-side savings are scaled per eligible subscribed monitor.
- The tmux shift is reported per server. Its per-client column assumes the
  shift is proportional to subscribed clients, as observed at 8 clients.
- The server shift was 0 in every pair.

| Design | Eligible | Bench-scaled (cores) | Live-ratio-scaled (cores) | tmux, per-client assumption (cores) |
|---|---|---|---|---|
| D1 | 62 beside frozen | 62 × 0.27 % = 0.17 | 62 × (0.72 × 0.60 + 0.146) % = 0.36 | ≈ 0.015 |
| D3 | 82, only while nothing in view changes | 82 × 0.26 % = 0.21 | – | ≈ 0.02 |
| D3 | 82, any agent in view busy | ≈ 0 | ≈ 0 | 0 |
| D4 | 82 | 82 × 0.11 % = 0.09 | – | ≈ 0.01 |

How the live-ratio column is built:
- it applies the bench's removed fraction of own CPU (0.13 / 0.18 = 72 %) to
  live own CPU;
- it applies the bench's removed fraction of child CPU (all of it) to live
  child CPU.

It is an assumption.

**t2462 (frozen viewers open/close dialog).**
- **What t2462 does:** it removes a closed viewer's minimonitor entirely, about
  0.75 % per monitor today. That beats any tick reduction for that viewer.
- **D1 at today's population:** 0.17–0.36 cores, the upper bound for all 62
  viewers.
- **Assumption: half the viewers closed.** D1's bound would halve, to
  0.08–0.18 cores. t2462 itself would save about 0.23 cores.
- How many viewers users will actually close is not measurable before t2462
  ships.

## Complexity

| Design | What it adds | Reuse |
|---|---|---|
| D1 as reviewed | dormancy state machine (5 probe outcomes), identity re-confirmation on wake, a filter gate re-armed by read sequence numbers in `SharedServerOption`, a served-mode rule | frozen windows only |
| D1 small (the reduced tick measured below) | a second writer of the identity flag that gates actions, an extended own-window listing, a per-tick baseline comparison | frozen windows only |
| D2 / D3 | upkeep/display split | t2224 (render on push), t2421 (list-only rerender). It saves only when nothing in view changes |
| D4 | one shared read of the filter and key-hint options instead of 2 forks per monitor per tick | every monitor. In tension with t2422 only if it adds client state |

## Reduced-tick proxy (`a12`), measured before any app code

The small D1 keeps both shared-option reads and the own-window listing on
every tick, so it keeps all three forks. `a12` emulates that: beside a frozen
agent, 9 of every 10 eligible ticks run only the two read kicks and the
listing. Two rounds (`t2445_q_proxy`, `t2445_c_proxy`), six concurrent arms
each, same template and flags as above. All 24 windows were valid.

**Noise floors of these rounds:** whole arm 0.01 (quiet) and 0.02 (changing);
per-group client mean ≤ 0.01.

**Activation (counters, steady window):** in all four arms carrying `a12`,
beside-frozen clients reduced 128 of 144 eligible ticks and beside-live
clients 0 of 0. The largest gap between flushes was 12.0 s.

| Pair | Workload | Whole-arm total | Per frozen client (own / client) | Per live client |
|---|---|---|---|---|
| base − `a12` | quiet | 0.28 | 0.08 / 0.08 | 0.00 |
| base − `a12` | changing | 0.32 | 0.08 / 0.08 | 0.00 |
| base − `a11` (bound, same rounds) | quiet | 1.18 | 0.13 / 0.27 | 0.00 |
| base − `a11` (bound, same rounds) | changing | 1.09 | 0.12 / 0.26 | 0.00 |
| `a3f,a3k` − `a3f,a3k,a12` | quiet | 0.39 | 0.09 / 0.09 | 0.00 |
| `a3f,a3k` − `a3f,a3k,a12` | changing | 0.25 | 0.08 / 0.06 | 0.00 |

- The reduced tick saves 0.08 % of a core per beside-frozen monitor, all
  of it own CPU. That is 30 % of the `a11` bound, and the same in both
  workloads.
- The last two rows are a proxy for D1's value once t2522 has removed the
  option reads, whose real implementation is pending: 0.06–0.09 %. D1 and D4
  remove different work, so the two add up.

**This host (62 monitors beside a frozen agent):**

| Scaling | Cores | With half the viewers closed (t2462, an assumption) |
|---|---|---|
| Bench-scaled: 62 × 0.08 % | 0.05 | 0.025 |
| Live-ratio: 62 × (0.08 / 0.18 × 0.60 %) | 0.16 | 0.08 |

The live-ratio row applies the bench's removed share of own CPU to the live
own CPU. It is an assumption.

## Decision

t2445 is closed without a change to the minimonitor. The reduced tick would
save 0.05 cores on this host at bench scale (0.16 under the live-ratio
assumption), and it would add a second writer of the identity flag that gates
kills, keystrokes and launches.

- The shared-option reads (D4) are t2522: about 0.09 cores, on every monitor,
  in both workloads.
- t2462 lets users close frozen viewers, which removes their monitors
  entirely.
