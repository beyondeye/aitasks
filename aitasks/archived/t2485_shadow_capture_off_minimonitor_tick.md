---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: medium
depends: []
issue_type: performance
status: Done
labels: [minimonitor, shadow, performance]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2034
implemented_with: claudecode/opus5_6
created_at: 2026-12-09 20:29
updated_at: 2026-12-29 19:17
completed_at: 2026-12-29 19:17
archival_id: arc_fa618b205c58a874
---

## Context

t2437 measured one followed agent with a shadow pane against the same round without one, 4 minimonitors on 12 synthetic agents: the whole set used 7.06% of a core instead of 4.94% (+2.1). Of that, +1.25 was the following client's children, one `aitask_shadow_capture.sh` run and one tmux `set-option` on every 3 s tick, and +0.57 was the status server (`aidocs/benchmarks/monitor_cpu/results_t2437.md`, section "Shadow pane"; one replicate, the second was discarded). The finding was sent to t2444 as a note, but t2444 is about the sitrep refresh, so the cost has no owning task.

The capture path is `monitor_core.capture_shadow_text` (runs `aitask_shadow_capture.sh --deep`), called from `minimonitor_app.py` (around lines 7060 and 7289). Which of those calls run on every tick, and what the per-tick `set-option` writes, was not checked when this task was written.

## Live measurement of the helper processes (2026-12-29)

Measured on the live host (omg16, 24 cores, other agents and tests running), code at 436a3b973. One 50 s window over all 33 minimonitors, polling `/proc/<pid>/task/*/children` about every 1.5 ms. CPU per launch is the mean of 20 separate runs. One sample, not a controlled benchmark: the figures do not replace the `bench.py` comparison below.

It answers the open question in Context: both the capture and the option write run on **every** 3 s tick, with no check for a change. 23 of the 33 minimonitors had a shadow pane, and each of them ran the capture 10 times in a 30 s window.

| helper | launches/s | CPU ms per launch | % of a core |
|---|---|---|---|
| `aitask_shadow_capture.sh --deep --any-pane` | 7.7 | 16.7 | ~12.8 |
| `tmux list-panes` (`_update_own_window_info`; every minimonitor, with or without a shadow) | 9.4 | 1.4 | ~1.3 |
| `tmux if-shell … set-option` (phase stamp) | 7.5 | ~1.4 (assumed, not measured) | ~1.0 |
| `tmux show-options @aitask_shadow_analyzed_at` (freshness, every other tick) | 3.3 | 1.3 | ~0.4 |
| all reaped children, from the parents' counters | | | 16.6 |

The minimonitors' own processes used 30.2% of a core in the same window, so the capture script was about 27% of their total (own + children).

- Per-tick call site: `minimonitor_app.py:8212`, right after `_restamp_shadow_phase`. The calls at 7152 (arming the loop), 7976 and 7985 (concern picker) are user actions.
- One capture run starts at least 12 processes (bash subshells, `dirname`, two `sed`, `awk`, two tmux calls). A single tmux call costs about 1.4 ms, so most of the 16.7 ms is probably shell and process start-up. That split was not measured.
- A smaller step than the two options under Goal: one `tmux capture-pane -p -J` call with the cleaning done in Python. It should remove most of the cost per run but keeps the capture on every tick. The cleaned text must stay identical to the script's, because the concern parser depends on it.
- The `list-panes` call is outside this task's shadow scope and is listed only for completeness.

## Suggested direction (2026-12-29, advisory)

From reading the code at 436a3b973 plus one sample; not implemented or tested. Planning may choose otherwise.

**Most captures re-read the same text.** `capture-pane -p -J -S -400` on 22 live shadow panes, 8 rounds 3 s apart: 0 of 154 consecutive pairs differed. It is a short sample (about 21 s) in which no shadow was writing.

**The change signal already reaches the client.** The status server captures each shadow pane, and every shadow record on the stream carries a required `last_change`. `MonitorClient.get_last_change_wall(<shadow pane id>)` returns it (`_record_for` indexes shadows by their own pane id). No server or protocol change looks necessary.

1. Subscribed: run the deep capture only when the shadow's `last_change` moves; otherwise reuse the previous text.
2. Fallback (no server): one plain `tmux capture-pane -p -J`, and clean and parse only when the raw text differs from the last read.
3. Phase stamp: write only when the value changes. `shadow_loop_publisher.py` does this for another pane option, including the read-back that `if-shell` makes necessary.

Upper bound of the saving while shadows are idle: the capture (~12.8% of a core) plus the phase stamp (~1.0%), out of ~47% for all 33 minimonitors.

Points to settle in the plan:

- **Signal, not replacement text.** The server's capture is `-p -e`, 200 lines by default, without `-J`; the minimonitor's is 400 lines, joined. Check that every change that matters in the deep text moves `last_change`, including a pane resize and a change of `SHADOW_PLAN_CAPTURE_LINES`.
- **Compare with a tolerance.** `last_change` is recomputed from the monotonic clock for each record and rounded to 1 ms, so an unchanged pane may show a slightly different value.
- **A failed read is not "unchanged".** Take the change time before the capture and remember it only after a successful one. A `None` (not observed, not served) means capture.
- **Identity.** Key the remembered text on the shadow pane and the followed pane, so a replacement shadow never inherits old text.
- **Skip only the capture.** `_refresh_shadow_stale_banner` must still run on every tick (a block goes stale while the shadow's text stays the same), and so must `_service_review_loop`.
- **Armed auto-recheck loop.** It deliberately ignores the stream and asks tmux directly (`_tick_shadow_lookup`), because a published listing can be a tick old. Decide explicitly whether an armed tick may reuse text; keeping its capture is the safe default.
- **User actions keep a fresh capture:** the concern picker (`c`) and arming the loop (`L`).

## Goal

Stop paying a capture and an option write on every tick for a shadow pane whose content has not changed:

- confirm which work runs per tick and why (concern badge, phase stamp, freshness);
- either let the status server capture each shadow pane once per tmux server and publish the result to its subscribers (in fallback mode the minimonitor keeps capturing), or capture only when the shadow pane's content changed (for example from a cheap change signal tmux already reports);
- keep every behaviour that depends on fresh shadow text: the concern picker, the `e` trigger, plan-review depth (`--deep`, t1187), and the action-time checks.

## Verification

- Re-run t2437's shadow comparison (`bench.py`, `shadow_k4` against `noshadow_k4` in one round, two replicates) before and after.
- The minimonitor shadow and concern tests (`tests/test_minimonitor_concern_*`, `tests/test_shadow_*`).

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2602** id=2026-12-24T10:38:45Z.fb7a5fa64e7005c41a89e50d from=t2602 from_verified=yes at=2026-12-24T10:38:45Z base=e5428aba0e282f4c5aafc707b5e7de88de9955e9 base_branch=main dirty=yes host=omg16
>
> | Advisory, as of commit e5428aba0 (t2602): one per-tick consumer of shadow text left minimonitor, but not the one this task measured.
> | 
> | - The list rows' concern cell no longer parses shadow captures in minimonitor. The producer parses each shadow capture once per tick and publishes the verdict (`shadow_concerns`), so N minimonitors do not repeat it.
> | - Not touched: the followed agent's own path, i.e. `capture_shadow_text` (`aitask_shadow_capture.sh`) and the phase stamp's `set-option`. The +1.25 this task cites comes from those, so it should still be there. It was not measured again.
> | - Line numbers in minimonitor_app.py moved.
> | - A pattern that may help with the per-tick option write: `monitor/shadow_loop_publisher.py` writes a pane option only when the wanted state changes, confirms it by reading the pane back, and then sends nothing while the producer's listing agrees.

> **👁 note:read** id=2026-12-29T07:39:19Z.998105a90bb3aeb4aa85c7bb by=t2485 at=2026-12-29T07:39:19Z mode=explicit ids=2026-12-24T10:38:45Z.fb7a5fa64e7005c41a89e50d

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-29T14:26:54Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-29T15:34:30Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-29T16:37:27Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-29T17:17:38Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:83029ab91b542be7

> **✅ gate:risk_evaluated** run=2026-12-29T17:17:38Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2485/risk_evaluated_2026-12-29T17:17:38Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-29T17:18:12Z status=pass attempt=1 type=human
>
> Note: archival:arc_fa618b205c58a874
