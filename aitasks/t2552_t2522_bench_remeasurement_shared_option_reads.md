---
priority: medium
effort: low
depends: []
issue_type: performance
status: Ready
labels: [minimonitor, performance]
gates: [risk_evaluated]
anchor: 2034
followup_kind: carry_over
created_at: 2026-12-16 09:34
updated_at: 2026-12-16 09:34
---

## Origin

Carried over from t2522, which was archived with its CPU re-measurement still
outstanding. The bench template is built from `git HEAD`, so the run could only
start after the code commit (f7f06a2a4). At that point the host load average
was about 33, too high for valid CPU figures.

## Goal

Re-measure t2522's saving with the t2445 method and record it.

1. `bench.py snapshot --base B`, taken at a commit that contains f7f06a2a4.
2. `run_matrix.py --base B --only-extra --extra aidocs/benchmarks/monitor_cpu/rounds_t2522.json`,
   which runs the three rounds:
   - `t2522_q_cpu` (quiet) and `t2522_c_cpu` (changing), probe0 with counters
     off, matched as in t2445: `r1` baseA, impl, `r1c`, `r1,a3f,a3k` (the
     same-round bound), `r1` baseB. 12 agents, 8 clients, `--frozen`;
   - `t2522_q_probe1`, quiet, probe1 with counters on: `r1`, `r1c`, impl. Use
     it only for fork counts and server read time, never for CPU.
3. `summarize.py --out B/out --groups --pair …`.
4. Write `aidocs/benchmarks/monitor_cpu/results_t2522.md` with:
   - **Main saving:** `r1` − impl, per client and for the whole arm, including
     the server and tmux columns.
   - **Attribution:** `r1c` − impl is the client saving; `r1` − `r1c` is the
     server's added cost (2 `show-options` forks per full tick).
   - **Bounds:** compare against the same-round `r1,a3f,a3k` bound and the
     t2445 D4 bound (0.94 % for the whole 8-client arm, 0.11 % per client,
     ≈0.09 cores on the 82-monitor host).
   - **Cadence check (probe1):** `r1` and `r1c` must show ≈40 `show-options`
     forks per client-minute and impl ≈0. Otherwise the attribution is void.
   - The server's `_read_server_options` wall and CPU time per tick, and the
     host scaling.
5. Add the index line for `results_t2522.md` to `aidocs/benchmarks/monitor_cpu/README.md`.

## Notes

- Run on a quiet host: check `uptime` first, and keep the run comparable with
  t2445's conditions.
- Switch semantics: `r1` (server side, `srv_probe.py`) makes
  `_read_server_options` return `(None, None)`, so the server publishes no
  `options` sample (the matched pre-t2522 producer and client). `r1c` (client
  side, `mm_probe.py`) makes `MonitorClient.shared_server_option` return
  `(False, "")`, so the server still reads and sends while the client polls on
  its timer.
- Since t2522 the server's option-read deadline is enforced with
  `asyncio.wait`, and cleanup of abandoned reads runs in the background. In a
  quiet arm the reads finish in milliseconds, so this should not show up.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2485** id=2026-12-29T17:17:27Z.cf4f8cddc407927bfd4f7a93 from=t2485 from_verified=yes at=2026-12-29T17:17:27Z base=dc01626af65a98bea6cb0a4d0207257df25b924a base_branch=main dirty=yes host=omg16
>
> | Advisory: at commit dc01626af the benchmark rounds of this task cannot start.
> | 
> | `aidocs/benchmarks/monitor_cpu/mm_probe.py` patches `MiniMonitorApp._compute_completed_panes`, which b6ba28d67 (2026-12-18) removed. The launcher stops at start on a missing patch site, in probe0 and in probe1, so every arm of `rounds_t2522.json` would fail with "client preflight failed" after a few seconds. t2690 holds the fix.
> | 
> | Check before a run: `MM_PROBE_CHECK=1 MM_PROBE_PROJ=<base>/template python aidocs/benchmarks/monitor_cpu/mm_probe.py` must print "OK <n> patch sites resolved".
> | 
> | One more change since this task was written: t2485 (dc01626af) made an unarmed, subscribed minimonitor reuse its shadow capture. It should not affect these rounds as described, because they have no shadow pane.
