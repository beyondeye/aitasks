---
Task: t2450_coarser_idle_badge_to_skip_per_tick_card_layout.md
Base branch: main
Output branch: main
---

# t2450 — Coarser idle badge: whole minutes from 60 s

## Context

The PROMPT / DONE / IDLE / ASKED? badge on every monitor and minimonitor card
renders `format_elapsed_compact(snap.idle_seconds)`, which shows seconds up to
`999s`. An idle card's text therefore changes on every 3 s tick for its first
~16 minutes, so the list is diffed, updated and laid out again although nothing
else changed. t2437 measured the `a10` ablation (whole minutes from 60 s) at 3.1
% of a core saved at 8 clients on quiet panes (26 % of the total). It also
unblocks t2224 (render on push), which needs idle ticks to change nothing.

**Decided with the user (planning):** `0s`…`59s`, then whole minutes
`1m`…`240m`, then whole hours capped at `999h` (unchanged), always rounded down.
The idle threshold, the badge labels and their priority order are untouched.

## Implementation

1. `.aitask-scripts/monitor/monitor_shared.py` — `format_elapsed_compact`:
   ```python
   s = int(max(0.0, seconds))
   if s < 60:
       return f"{s}s"
   m = s // 60
   if m <= 240:
       return f"{m}m"
   return f"{min(s // 3600, 999)}h"
   ```
   Update the docstring: `0s`…`59s`, then whole minutes up to `240m`, then
   hours; say why (the badge text changes at most once a minute after the first
   minute, so an idle card is not rebuilt every tick — t2450). The
   `PANE_STATUS_MAX_CELLS = 11` comment stays correct (`PROMPT 240m` / `ASKED? 240m`
   are now the widest, still 11 cells).

2. `.aitask-scripts/monitor/minimonitor_app.py:275` — layout comment
   `(`PROMPT 999s`)` → `(`PROMPT 240m`)`.

3. `website/content/docs/tuis/monitor/reference.md:156` — "seconds up to
   `999s`, then whole minutes up to `240m`" → "seconds up to `59s`, then whole
   minutes up to `240m`" (current-state prose only). Run
   `python3 check_links.py --build` in `website/`.

4. Tests:
   - `tests/test_monitor_elapsed_badge.py`: module docstring table (`0–59 s`,
     `1m…240m`); boundaries `59.99→59s`, `60→1m`, `119→1m`, `120→2m`,
     `999.9→16m`, `1000→16m`, rest unchanged; add `60` to the 4-char sweep
     thresholds; rename `test_idle_at_the_seconds_ceiling` to use `59.0 → IDLE 59s`
     and add `999.0 → IDLE 16m` (the old ceiling is now minutes — negative
     control for the pre-change form); add a test that every whole second in
     `[60, 120)` renders `1m` and every second in `[120, 180)` renders `2m`
     (the text is stable within a minute — the property the saving depends on).
   - `tests/test_monitor_completed_status.py` and
     `tests/test_markup_colour_contract.py`: fixtures use `idle_seconds=412.0`;
     update expected text `412s` → `6m` (the leading docstring line describing
     the historical `IDLE 412s` bug stays).
   - `tests/test_minimonitor_row_budget.py`: the worst-case row used
     `seconds=999.0` for the widest badge (`PROMPT 999s`, 11 cells); change the
     `_snap` default to `14400.0` and expected strings `PROMPT 999s` →
     `PROMPT 240m` (lines ~298, 310, 486, 600); add `59, 60, 5999, 6000` to
     `StatusBoundTests._SECONDS` so the reserve-equals-widest sweep covers the
     new boundaries.

5. Commit: `performance: Show the idle badge in whole minutes after the first minute (t2450)`.

## Verification

- `python3 tests/test_monitor_elapsed_badge.py`, `tests/test_monitor_completed_status.py`,
  `tests/test_markup_colour_contract.py`, `tests/test_minimonitor_row_budget.py`,
  `tests/test_minimonitor_gate_phase_row.py`; then the whole monitor/minimonitor
  subset (every `tests/test_monitor_*.py` / `tests/test_minimonitor_*.py`
  except `_live` modules), checking each exit status.
- Saving — **one matched quiet-pane pair, plain launches, pre-change vs shipped
  commit, side by side in one round** (harness: `aidocs/benchmarks/monitor_cpu/`;
  the full matrix is not run). Runs after the step-5 commit `C`:
  1. `bench.py snapshot` builds its template from `git archive HEAD` of the
     checkout `bench.py` lives in (`REPO = HERE.parents[2]`), so build each
     template from a detached scratch worktree:
     `git worktree add --detach $S/wt_pre C^` and `$S/wt_post C`
     (`$S` = session scratchpad; the harness files are untouched by C, so both
     checkouts hold the same harness). Then, with `PY=~/.aitask/venv/bin/python`:
     `$PY $S/wt_pre/aidocs/benchmarks/monitor_cpu/bench.py snapshot --base $S/b_pre`
     and the same from `wt_post` into `$S/b_post`. Check each
     `template/.bench_template.json` `head` is `C^` / `C`.
  2. Preflight once: `bash aidocs/benchmarks/monitor_cpu/run_arm.sh --selfcheck`.
  3. Run both arms **concurrently** (same round — between-round drift is up to
     1.0 against 0.11 same-round noise, `results_t2437.md:69,416`), each from
     its own worktree's `bench.py`:
     `bench.py arm --base $S/b_pre --name t2450_pre_q8 --agents 12 --clients 8 --mode shared --panes quiet --launch plain`
     and `--base $S/b_post --name t2450_post_q8` likewise. ~5 min; panes are
     80–200 s idle during the windows, inside the 60–999 s range the change
     affects.
  4. **Pair windows by time, not by arm.** Each arm waits for its own readiness,
     so two concurrent arms can each report valid 60 s windows that sampled
     different stretches of host load. A scratch script reads both
     `out/<name>.json` and, per window, `t0`, `t1`, `valid` (`bench.py:521,579`)
     and the window total computed exactly as `summarize.py:arm_cpu` does per
     row (`clients_own + clients_child + control_clients + status_server
     (+children) + tmux`; `control_clients` is 0 in shared mode). It pairs
     **valid** pre windows with **valid** post windows one-to-one, largest
     overlap first, where overlap = `min(t1) − max(t0)`; a pair is
     **comparable** only when the overlap is ≥ 75 % of the shorter window
     (≥ 45 s of 60). Record every window's `t0`/`t1`/valid/total and each
     pair's overlap.
  5. **Pre-registered rule** (after `results_t2437.md:215-222`), over the
     comparable pairs only: saving = mean pre total − mean post total.
     Confirmed when it exceeds the same-round noise (0.11 quiet) **and** is
     ≥ 10 % of the mean pre total; expected ≈ 3.1 (a10, 26 %).
     - **No comparable pair** (no overlap ≥ 75 %, or a side has no valid
       window): rerun **both** arms concurrently with **fresh names**
       (`t2450_pre_q8_r2` / `t2450_post_q8_r2` — `bench.py:290` refuses a name
       already used under the base). Still no comparable pair →
       report the result as **inconclusive**; claim no saving.
     - Comparable pairs, but the saving is inside the noise → **not
       confirmed**: run one **counters-on pair** (`--launch probe1`, fresh
       names, same pairing rule) and compare the list diff / update sites'
       per-tick time (4.8 ms/tick today) to find where the saving is lost;
       report it, claim no saving.
  6. Clean up: `git worktree remove $S/wt_pre $S/wt_post`; `bench.py reap` if an
     arm was killed. Record the figures (commands, heads, totals, verdict) in
     the plan's Final Implementation Notes so the closure evidence survives
     archival, and add one line to the README `a10` row: shipped as the default
     by t2450, so the switch is now a no-op, with the pair's result.
- Formatter: a scratch sweep comparing the shipped formatter with the `a10`
  lambda (`mm_probe.py:333`) over `0…20000` s in 0.5 s steps — expect
  differences only in `(999, 1000)`, where `a10` fell back to `999s`.
- Step 9 (Post-Implementation): archival per the workflow.

## Risk

### Code-health risk: low
- None identified.

### Goal-achievement risk: low
- None identified. (The saving is measured directly by the matched pair above;
  a result inside the noise is reported as not confirmed, never as a saving.)

## Final Implementation Notes

- **Actual work done:** as planned. `format_elapsed_compact` shows `0s`…`59s`,
  then whole minutes to `240m`, then hours (cap `999h`). Comment in
  `minimonitor_app.py`, the monitor reference doc sentence, four test modules,
  and a note under the README ablation table.
- **Deviations from plan:** the benchmark's "post" template was built from a
  scratch detached worktree at HEAD `8f433bc3e0149961e1b482b79706cb4cd5889113`
  with the code diff committed there (`35270e4510dc453296ab3c134326144f1bbdca90`,
  never on `main`) instead of the real task commit, because Step 8 forbids
  committing before user review. "Pre" = `8f433bc3e…` itself. The two templates
  differ only by this task's code diff (checked: `if s <= 999:` vs `if s < 60:`
  in each template's `monitor_shared.py`; `.bench_template.json` heads as above).
- **Benchmark evidence (matched quiet-pane pair, same round):**
  - Commands (PY=~/.aitask/venv/bin/python, S=session scratchpad):
    `$PY $S/wt_pre/aidocs/benchmarks/monitor_cpu/bench.py snapshot --base $S/b_pre`,
    same from `wt_post` into `$S/b_post`; `run_arm.sh --selfcheck` PASS (9/9);
    then concurrently
    `bench.py arm --base $S/b_pre --name t2450_pre_q8 --agents 12 --clients 8 --mode shared --panes quiet --launch plain`
    and the same with `--base $S/b_post --name t2450_post_q8`.
  - Windows (t relative to the first window's t0; percent of one core):
    pre #0 +0.0–60.0 s valid total 7.7467; pre #1 +60.0–120.1 s valid 7.9635;
    post #0 +0.0–60.0 s valid 5.3312; post #1 +60.0–120.1 s valid 5.4979.
  - Pairs: pre#0/post#0 overlap 60.0 s (100%), pre#1/post#1 overlap 60.0 s
    (100%) — both comparable (≥ 75 %).
  - Result: pre mean 7.855, post mean 5.415, saving 2.441 = 31.1 % of pre
    (> 0.11 noise and ≥ 10 %) → **confirmed**. Per pair 2.42 and 2.47.
  - Host was busy (1-min loadavg 9.2–11.8 during the windows, other agents
    running), so absolute totals are below t2437's (~11.9 pre); the relative
    saving (31 %) is in line with a10's 26 %.
- **Formatter sweep:** shipped formatter vs the a10 lambda over 0…20000 s in
  0.5 s steps: 1 difference, at 999.5 s (a10 fell back to `999s`), as expected.
- **Tests:** the 5 targeted modules pass; all 75 non-live
  `tests/test_monitor_*.py` / `tests/test_minimonitor_*.py` modules pass;
  `website/check_links.py --build` SWEEP: PASSED.
- **Issues encountered:** none in the change itself.
- **Key decisions:** badge format chosen by the user at planning (59s, then 1m…).
- **Documentation review:** `website/content/docs/tuis/monitor/reference.md`
  (advanced reference): level=ok, prose=ok, reader=not-run(not-beginner),
  claims=ok (basis `monitor_shared.py`). `aidocs/benchmarks/monitor_cpu/README.md`:
  level=findings:1 (no `depth` field — left as is: `aidocs/` pages normally carry
  no frontmatter; the depth model governs the site's pages), prose=ok (a first
  draft opened with "Since t2450…" history; reworded to current state),
  reader=not-run(untagged), claims=ok (basis `monitor_shared.py`, `mm_probe.py`).
  No page deleted or renamed.
- **Upstream defects identified:** None

## Post-Review Changes

### Change Request 1 (2026-12-11)
- **Requested by user:** two forwarded concerns: (1) the README said `a10` differs from the current formatter between 999 and 1000 s, but with `a10` patched over the shipped formatter it is a no-op; the 999.5 s difference came from comparing against the old formatter. (2) The formatter docstring said an idle card is no longer diffed every refresh, but minimonitor still builds and compares entries every refresh; equal text skips only the widget update and its layout.
- **Changes made:** (1) README note rewritten: `a10` is a no-op on a snapshot that includes t2450 (sweep: 0 differences over -5…20000 s with `a10` patched over the shipped formatter); the 999–1000 s difference is attributed to the t2437 runs, which fell back to the old formatter. (2) Docstring now says entries are still built and compared every refresh; equal text skips the widget update and any layout it would trigger (`minimonitor_app.py` `_plan_in_place_list_update`).
- **Files affected:** `aidocs/benchmarks/monitor_cpu/README.md`, `.aitask-scripts/monitor/monitor_shared.py`
- **Concern resolutions:** (1) fixed, in the README note under the ablation table — verified by reading `mm_probe.py:333` (`orig_fmt` is the snapshot's own formatter) and by the sweep; (2) fixed, in the `format_elapsed_compact` docstring — verified at `minimonitor_app.py:4037-4047`.
