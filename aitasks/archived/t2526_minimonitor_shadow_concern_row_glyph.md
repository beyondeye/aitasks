---
priority: medium
risk_code_health: low
risk_goal_achievement: medium
effort: medium
depends: []
issue_type: feature
status: Done
labels: [minimonitor, shadow, aitask_monitormini, tui]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 1159
implemented_with: claudecode/opus5_5
created_at: 2026-12-14 11:15
updated_at: 2026-12-14 23:19
completed_at: 2026-12-14 23:19
---

## Goal

On every minimonitor agent row that has a bound shadow, show the state of the
shadow's **concerns** in a single extra character next to the shadow marker
`◆`, alongside the existing shadow activity colour (idle / waiting on a
question / active). The character must say, at a glance:

- whether the shadow has produced a concern block at all;
- the number of concerns that need addressing (blocking + follow-up;
  **informational concerns are not counted**), with "reviewed, nothing to
  address" as its own state;
- whether that feedback is **stale** (the agent has moved on since), and
  "freshness unknown" as a state distinct from both fresh and stale.

Requested by the user: the row today reports only the shadow's activity state,
and the useful question when scanning the list is "does this agent's shadow
have something for me, and is it still current?". The row is tight (~36 usable
cells at the default width), so the encoding must cost **at most one cell**
beyond today's `◆`.

## Findings (verified against `main`, 2026-12-14; re-derive by symbol, not line)

**Where the row is built**

- `minimonitor_app.py` `MiniMonitorApp._agent_card_text` (~:3262): the live
  row is `<mark> <dot>[ <shadow>] <glyph> <name>  <status>`; `shadow` comes
  from `format_shadow_glyph(self._monitor.get_shadow_snapshot(pane_id))`
  (~:3330), called **without** `has_concerns`.
- `monitor_shared.py` `format_shadow_glyph(shadow_snap, *, has_concerns=False)`
  (~:326): `◆` (`SHADOW_GLYPH`) coloured by `_state_color(shadow_snap)`, plus
  `SHADOW_CONCERN_GLYPH = "!"` when `has_concerns`. Applied inside the `None`
  guard, so a row with no shadow stays byte-identical (keep that), and it must
  never take a `completed` parameter (t1322, pinned by a test).
- Full `ait monitor` (`monitor_app.py` ~:2000) passes
  `has_concerns=self._has_fresh_concerns(...)` = "newest block not yet opened
  with `c`" (`_concern_sig_latest` / `_concern_sig_offered`).
- The row-width budget block at the top of `minimonitor_app.py` (~:260-290)
  already prices the suffix: prefix 6 cells, 8 with `◆`, 9 with `◆!`
  ("this pane never asks for it, but would pay for it automatically"). So one
  suffix cell is already budgeted. Anything wider than one cell breaks the name
  floor and needs a new budget decision.
- Docs say minimonitor never shows `!`:
  `website/content/docs/tuis/minimonitor/reference.md:66` ("Minimonitor's
  shadow marker is `◆` only: it never shows `!`."), and the legend at
  `website/content/docs/tuis/monitor/reference.md:138`. Both must change.

**The data is already in hand for every row; no new tmux reads are needed for the count**

- `get_shadow_snapshot(followed)` returns the shadow's `PaneSnapshot`, whose
  `.content` is the capture taken by the same async gather as the agents
  (full monitor's `_scan_concern_signatures` relies on exactly this: "Zero
  tmux traffic"). It is also served to subscribed clients through
  `status_client.get_shadow_snapshot`. Check that `.content` is populated in
  served mode, and not only in local/fallback mode.
- `concern_parser.parse_concerns(text)` + `needs_addressing(c)` (`False`
  only for `informational`) give the actionable count. `c.disposition` gives
  `blocking` vs `follow-up` for colour. `has_concern_block(text)` is the strict
  complete-block predicate. `parse_block_meta(text)` gives the round header.
  Watch out for the snapshot capture's width/wrap caveats: below
  `_SENTINEL_SAFE_COLS` the fences can wrap, and `monitor_app` carries the prior
  value forward instead of reading absence. Reuse that rule, and do not
  invent a second one.
- The followed agent's shadow is additionally captured `--deep` by
  `_maybe_offer_concerns` (~:7234). The per-row derivation must agree with
  what `c` / the toast report for the followed agent. If they disagree, the
  deep capture should win for the followed row.

**Staleness: one half is cheap per row, the other is not**

- Block age: `monitor_core.compute_block_age_staleness(text, last_change_wall,
  eps)` is pure. `get_last_change_wall(pane)` is an in-process lookup, and
  `status_client` implements it too. Per row this is free.
- Read recency: `compute_shadow_staleness` reads the shadow's
  `@aitask_shadow_analyzed_at` pane option, which is **one tmux call per
  shadow**. Minimonitor does this only for its followed agent (throttled,
  `_update_shadow_freshness`). Per row it would cost N tmux calls per tick, so
  decide between:
  (a) block age only for non-followed rows (`combine_staleness` with
  `read=None`, or a documented variant), with the full combined verdict
  (`_shadow_stale_combined`) for the followed row; or
  (b) the status server reads/publishes the stamp once per shadow per tick
  for all subscribers. Measure the cost first; t2485 is already moving shadow
  capture work off the minimonitor tick, so coordinate with it.
- Respect the tri-state discipline (`aidocs/framework/shadow_agent.md`,
  "Feedback freshness"): `None` = "cannot tell" is its own rendered state, and
  never clears a standing stale verdict (`_record_combined_staleness`'s
  preserve rule).
- Phase retirement (`_feedback_phase_retired`, t1573/t2283) already decides
  when the followed agent has moved past the phase the feedback was raised in.
  Decide whether a retired block renders as stale on the row.

## Proposed encoding (starting point, settle at planning)

One suffix cell after `◆`, coloured independently of `◆` (the `◆` keeps the
shadow's activity colour):

| state | char | style |
|---|---|---|
| no concern block on the shadow yet | (nothing) | row as today |
| complete block, 0 actionable (clean, or informational only) | `0` | green |
| 1–9 actionable | `1`..`9` | red if any `blocking`, else yellow |
| 10+ actionable | `+` | as above |
| any of the above, stale | same char | dim |
| any of the above, freshness unknown | same char | e.g. italic/dim-yellow (must differ from fresh and stale) |
| block present but unparseable / head-truncated | `?` | warning colour |

Open questions to settle in the plan:

- Whether the full monitor's `◆!` ("not yet opened with `c`") moves to this
  encoding, with "unopened" carried by bold or underline, or stays `!`. One
  shared helper is preferred. `format_shadow_glyph` is shared, and two
  meanings for the same suffix cell across the two TUIs would confuse users.
- Colour-only distinctions (stale vs fresh) must survive themes and
  colourblind use. Check `_state_color`/theme conventions, and say in the
  docs that dim = stale.
- Glyph font coverage: digits, `+` and `?` are ASCII and safe. Do not
  introduce a non-ASCII glyph without the `mark_glyphs.SUPPORTED_FONTS` /
  `tests/data/font_coverage.json` evidence (t1638/t1685 rules).
- Parked and frozen rows render no live glyphs; keep them free of this too
  (as `monitor_app._scan_concern_signatures` already does).

## Cross-references (coordinate; not folded)

The user decided these stay separate deliverables. They must share **one
definition of "stale"** with this task, so that this row char, the full
monitor's badge and the followed-agent status line never disagree about the
same block:

- **t1448** (`aitasks/t1448_shadow_concern_badge_currency.md`): makes the full
  monitor's `◆!` badge reflect currency (phase / staleness, tri-state). Its
  body records "minimonitor has no `!` badge" as a deliberate asymmetry. This
  task reverses that for the per-row char, so leave t1448 a note (`ait note`)
  when this lands, and reuse the same currency rule rather than writing a
  parallel one.
- **t1159_6** (`aitasks/t1159/t1159_6_minimonitor_concern_status_line.md`):
  the always-on status line for the **followed** agent (round, reviewed-at,
  staleness glyph, loop state). Its staleness glyph and this row char describe
  the same block for the followed agent and must render the same verdict.
- **t2485** (`aitasks/t2485_shadow_capture_off_minimonitor_tick.md`): moving
  shadow capture off the minimonitor tick and onto the status server. Option
  (b) above overlaps it.
- **t1351** row-width audit: the name-floor budget.

## Verification

- Unit tests for the encoding helper: every state in the table, both
  polarities of the stale / unknown distinction, the informational-only
  `0`, `+` at 10, and a byte-identical row when there is no shadow.
- Row-level tests through `_agent_card_text` at the default width (40) and
  at the narrowest supported width. The name floor must hold, per the budget
  block's rules.
- Followed-agent agreement: the row char matches the `c` picker's
  actionable count and the stale banner's verdict on the same capture.
- Render-level check in a real 40-column minimonitor (composited strip), with
  a shadow that has emitted a block, before and after the followed agent moves on.
- Update both docs pages above. Run `website/check_links.py --build`.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-14T15:50:17Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-14T21:17:38Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-14T21:19:40Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:d7d90c244673e74b

> **✅ gate:risk_evaluated** run=2026-12-14T21:19:40Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2526/risk_evaluated_2026-12-14T21:19:40Z-risk_evaluated-a1.log`
