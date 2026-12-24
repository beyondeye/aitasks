---
priority: medium
risk_code_health: medium
risk_goal_achievement: low
effort: high
depends: []
issue_type: feature
status: Done
labels: [minimonitor, shadow, monitor, review_loop]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
implemented_with: claudecode/opus5_6
created_at: 2026-12-22 13:23
updated_at: 2026-12-24 12:38
completed_at: 2026-12-24 12:38
archival_id: arc_881ba55bee8b647b
---

Compute each shadow's concern count and stale verdict once per tmux server, share the `L` auto-recheck loop state the same way, and show the loop state on the agent line of every minimonitor.

## Today (verified in the source, 2026-12-22)

- **Only the pane capture is shared.** The status server captures each shadow pane once per tick and publishes its text in the `shadows` records (`status_server._build_frame`, `status_protocol.monitor_pane_record`).
- **Count and stale verdict are derived in every minimonitor.** `MiniMonitorApp._shadow_concern_mark` runs `read_raw_concerns` and `compute_block_age_staleness` for each listed row, each tick. The verdict carried across ticks lives in the per-process `_concern_row_state` (`_next_concern_row_record`), so two minimonitors can show different verdicts, for example when one has just started.
- **Cost, one live sample:** parsing 23 live shadow panes took about 22 ms in total (0.3 to 1.9 ms each, last 200 lines). Every minimonitor listing all of them repeats that each tick. This is not a before/after benchmark.
- **Loop state is private.** `ReviewLoopController` and `_loop_hold_reason` exist only in the minimonitor that armed the loop, and are shown only in its `#mini-loop-status` banner. Nothing publishes them.

## Goal

1. **Concerns:** derive the tally and stale verdict once, in the producer, and publish them on the shadow record. Clients only render them.
2. **Loop state:** the minimonitor that owns the loop publishes its state; the producer reads it once and every minimonitor displays it.
3. **Indicator:** show two glyphs on armed rows, nothing when the loop is off.

## Indicator (decided with the user)

`∞` = loop armed, placed after the shadow's concern cell, followed by one status glyph:

| Glyph | Meaning | Source state |
|---|---|---|
| `·` | armed, waiting | `WAITING`, including `holding_for_shadow` (routine settling) |
| `→` | delivering the recheck | `DELIVERING` |
| `…` | recheck sent, waiting for the shadow | `FIRED` |
| `!` | holding: a delivery was refused and will be retried | `WAITING` with a live `_loop_hold_reason` that has a banner |

Example: `◆2∞·`. Colour only reinforces the status; the glyphs must be readable without it.

- Checked with `fc-list`: `∞ · → … !` are all in both `mark_glyphs.SUPPORTED_FONTS` families, in no emoji font, and one cell wide by Rich's `cell_len`. `∞ · → …` are East Asian Ambiguous, like the existing `◆`. Record the evidence in `tests/data/font_coverage.json` and pin it by test.
- `⟳ ↻ ↺ ⥁ ⇄ ⇆` are in neither font. `~` was rejected because it sits before the `≈` compare-mode glyph.
- An armed row costs two more cells. At the default width, the name on a row with `◆` and a concern cell goes from 14 to 12 cells. Update the row width budget comment in `minimonitor_app.py` and check it at render level.
- Keep the encoding in one place in `monitor_shared.py`, beside `shadow_concern_mark`, and add it to `agent_line_legend()` (the `H` help).

## Suggested design (confirm in planning)

- **Producer layer, not server-only.** Minimonitors scan in-process when the server is unavailable or disabled, so the derivation belongs where both the server and `TmuxMonitor` use it.
- **Loop state channel:** a pane option on the shadow pane (for example `@aitask_shadow_loop`), written only when the state changes and read as one more field of `_LIST_PANES_FORMAT`, so no extra tmux call is needed. Append the field and extend `_LIST_PANES_ARITIES` in the same change: a missed arity makes discovery return no agents at all.
- **Binding guard:** write through an `if-shell` on `shadow_binding_condition(followed_pane)`, as `refresh_shadow_phase_stamp` does. Do not block the Textual event loop.
- **Wire:** new optional record members, no `proto` bump. Update the schema tables and `aidocs/framework/monitor_status_protocol.md` together (pinned by `tests/test_monitor_status_protocol.py`). A client that sees no member (an older server) must treat it as unknown, never as "no concerns" or "loop off" evidence. Decide whether it falls back to local derivation.

## Constraints

- **No false armed mark.** The published state must identify its owner process. If that minimonitor crashed, quit or was replaced, the indicator must disappear. Clear it on manual disarm, auto-disarm and normal exit; owner validation covers the abnormal exits.
- **A failed write must not leave a stale status standing** without a retry on a later tick.
- **Display only.** The published state must never arm, disarm or drive a loop. `ReviewLoopController` stays the only authority, and its own banner stays.
- **Keep the concern rules of `_next_concern_row_record`:** a standing stale verdict is never cleared by "cannot tell", a rebind drops the old record, and a narrow pane carries the tally forward. Move its tests with it.
- The block-age tolerance uses the refresh interval (`_shadow_freshness_eps`); the producer needs one defined value.
- An unknown status from a newer producer renders as unknown, never as waiting.
- `→` lasts only while a delivery is in flight, so other minimonitors may miss it between ticks. That is acceptable.

## Tests

- One derivation per producer tick whatever the number of clients, and two clients (one freshly started) showing the same verdict.
- Each state maps to its glyph pair; rows without an armed loop are byte-identical to today.
- Owner death, normal exit, auto-disarm and a shadow re-bound to another agent all remove the indicator.
- Server mode and in-process fallback give the same rows.
- Rendered width of the longest-prefix armed row at the default width.

## Docs

`aidocs/framework/shadow_agent.md`, `aidocs/framework/monitor_status_protocol.md`, and the minimonitor pages under `website/content/docs/`.

## Coordination

- **t2352** (Implementing): moves the frozen sitrep badge into the same producer and record schema. Check its state before editing the shared files and reuse its pattern.
- **t2485**: stops the followed minimonitor's own per-tick shadow capture and option write. Related, but not covered here.
- **t1159_6**: an always-on status line for the followed agent, including loop state. It should read the same loop state encoding.
- **t1448**: concern badge relevance in `ait monitor`, which could consume the published tally.
- **t2038**: the Go status server must publish the same members.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-24T09:05:55Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-24T09:45:28Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-24T10:11:05Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-24T10:38:47Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:db6e933e82269000

> **✅ gate:risk_evaluated** run=2026-12-24T10:38:47Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2602/risk_evaluated_2026-12-24T10:38:47Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-24T10:39:14Z status=pass attempt=1 type=human
>
> Note: archival:arc_881ba55bee8b647b
