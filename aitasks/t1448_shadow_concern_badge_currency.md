---
priority: medium-low
priority_changed_at: 1798528590529-011858a6
priority_reasons: [user_facing]
priority_explanation: "Minimonitor's half is done. In ait monitor the badge still stays lit until the picker is opened, and the data to fix that is already there."
priority_verified_at: 2026-12-29 09:16
effort: medium
depends: [1420]
issue_type: enhancement
status: Ready
labels: [shadow, aitask_monitormini, tui]
gates: [risk_evaluated]
anchor: 1159
created_at: 2026-08-07 10:39
updated_at: 2026-12-29 09:16
---

## What is left (rewritten 2026-12-29)

This section governs; "Findings" and the line numbers below are from August.

**Done:** minimonitor shows a concern count with a freshness colour on its rows (t2526,
t2602), so it needs no `!` badge.

**To do, in `ait monitor` only:**

1. The `◆!` badge still stays lit until the picker is opened. Make it follow freshness.
   `get_shadow_snapshot(followed).shadow_concerns` already carries the count and the
   stale verdict for every agent, at no extra cost, and `shadow_concerns_mark` renders it.
2. The phase-based part: concerns from a plan round stop counting once the plan is
   approved. t1420, which delivers the phase signal, has landed.

It no longer waits for t1159: the round header and the shared verdict it needed are there.

## Goal

Make the shadow-concern badge (`!` appended to the shadow `◆`) reflect whether
the concerns are *still relevant*, and render it in `ait minimonitor` as well as
`ait monitor`.

Two separable defects, one shared root: the badge's only clearing edge is "the
user opened the picker".

## Findings (verified against `main` — do not re-derive)

**The glyph and its two call sites**

- `monitor_shared.py:135` — `SHADOW_CONCERN_GLYPH = "!"`, appended to
  `SHADOW_GLYPH` (`◆`) inside `format_shadow_glyph(shadow_snap, *,
  has_concerns=False)` at `:138-159`. It shares the shadow's state colour rather
  than adding a span (one marker, one style run).
- It is **not** a completion marker. Completion is signalled by *colour*
  (`bold dodger_blue1`) via `_state_color` on the `●` dot and the status text,
  and t1322 explicitly forbids `format_shadow_glyph` from ever taking a
  `completed` parameter — a shadow is advisory and has no task of its own.
- `monitor_app.py:1540-1542` passes
  `has_concerns=self._has_fresh_concerns(snap.pane.pane_id)`.
  `minimonitor_app.py:740-742` omits the keyword, so minimonitor can never show
  `!`. This asymmetry was deliberate at the time (`p1216_3` Context: *"minimonitor
  has exactly one followed agent … The monitor shows N agents, so the badge must
  be free for all of them"*) — minimonitor got the proactive
  `_maybe_offer_concerns` toast instead.
- Minimonitor's own width comment at `minimonitor_app.py:744-748` already budgets
  the name column for the worst-case row `● ◆! ≈ <name>  PROMPT 123s` — the
  comment anticipates a `!` the code never renders.

**Defect 1 — the badge is derived but never goes stale**

`monitor_app._has_fresh_concerns` (`:2052-2064`) returns
`sig in _concern_sig_latest AND sig NOT IN _concern_sig_offered`. `_offered` is
written only by `_mark_concern_sig` on the picker path. Consequence: once the
shadow has emitted a concern block, the badge stays lit through plan approval,
implementation, commit and archival, unless the user opens the picker purely to
silence it. The concern block also stays on the shadow's scrollback, so
`_concern_sig_latest` keeps re-deriving the same signature every tick.

**Defect 2 — minimonitor has the staleness signal but no badge; monitor has the
badge but does not use staleness**

Both halves already exist and are simply not joined:

- `monitor_core.compute_shadow_staleness(monitor, shadow_pane, followed_pane,
  eps)` (`:498-550`) compares the shadow's `@aitask_shadow_analyzed_at` pane
  stamp against the followed pane's last change. It returns a **tri-state**:
  `None` means *"preserve whatever the caller was showing"* (unreadable stamp,
  malformed stamp, followed pane not yet observed); only an explicit `False`
  clears a standing warning. Callers own `eps` (one refresh tick).
- Monitor already calls it twice — `monitor_app.py:1118` (the "(⚠ STALE — agent
  moved on)" toast marker) and `:2924` (the picker's red "may be stale" banner) —
  but **never for the row badge**.
- Minimonitor calls it at `:1899` to drive its `⚠ shadow feedback is stale —
  agent moved on (analyzed Ns ago)` banner (`_set_shadow_stale_banner`, `:1871`),
  but has no badge to modify.

**The right clearing signal is phase, not elapsed time.** "The plan was accepted"
and "the implementation was committed" are workflow-phase transitions, not
timeouts. `gate_ledger.resume_point(task_file)` (`lib/gate_ledger.py:1547`, pure
helper `_resume_point_from_state` at `:1570`) already returns `PLAN` /
`IMPLEMENT` / `POSTIMPL` derived back-to-front from the recorded `## Gate Runs`
ledger, and correctly demotes when a checkpoint is re-opened. It is exposed as
`./.aitask-scripts/aitask_gate.sh resume-point <id>` and already consumed by the
board (`board/aitask_board.py:1422`, `:1431`). **t1420** is chartered to surface
exactly this as an advisory signal for the shadow — this task should consume
t1420's signal rather than reach into `gate_ledger` on its own.

## Why this is sequenced behind t1159 and t1420

Declared in `depends` and load-bearing, not merely polite:

- **t1159** (`shadow_review_loop_automation`, high/high, board `now`, trail
  `art:trail-shadow-review-loop`) explicitly adds a **round number and review
  timestamp** to the concern block, and notes that the current auto-offer dedups
  on the parsed payload so an identical round-2 block produces no new hint.
  Round metadata changes what "fresh" *means* and what the badge's identity key
  should be — building a currency rule on today's payload signature would be
  rework.
- **t1420** (`advisory_workflow_phase_signal_for_shadow`, anchor 1159) delivers
  the phase signal this task needs, under a hard shape constraint from
  `aidocs/framework/shadow_agent.md:360-367`: the signal is **advisory-only** —
  a hint that changes a *default*, never a check that changes what is
  *permitted*. That constraint binds this task too: a wrong or unavailable
  phase must at most leave the badge as it is today, never hide a real concern.

Re-verify both landed designs before planning; the anchors above are as of
task creation.

## Requirements

- The badge stops signalling concerns that the followed agent has demonstrably
  moved past. At minimum, a `plan_approved` pass (for plan-round concerns) and a
  `review_approved` pass / task archival must clear it without the user opening
  the picker to silence it.
- Adopt the tri-state discipline of `compute_shadow_staleness`: "cannot tell"
  is its own state and must **preserve** the current badge, never clear it. A
  concern that might still matter is worth a false positive; silently dropping
  one is not.
- Decide, with rationale, between *clearing* the badge and *demoting* it (e.g. a
  dimmed or differently-shaped marker for "concerns exist but predate the
  current phase") — clearing loses the information that unaddressed concerns
  were raised; a second shape costs a column that `minimonitor` may not have.
- Render the badge in minimonitor's `_agent_card_text` (`minimonitor_app.py:740`)
  by passing `has_concerns=`, sourced from whatever per-tick derivation the
  monitor ends up using. Keep the non-shadowed row byte-identical (the flag is
  applied inside the `None` guard in `format_shadow_glyph` — preserve that).
- Respect the N-agent cost constraint from `p1216_3`: the monitor's badge
  derivation must stay free for N agents (no per-agent subprocess capture per
  tick). Minimonitor may afford more, but the derivation should stay shared.

## Cross-references

- **`t1351_minimonitor_row_width_audit`** (low/low, anchor 1326) — the
  minimonitor agent row already overflows at ~38 usable columns, verified by a
  40-column tmux capture. Adding `!` costs one more column on the worst-case
  row, and `minimonitor_app.py:747` already assumes that cost. Coordinate: either
  land t1351 first or fold its width budget into this task's verification.
- **`t1427_reject_shadow_concerns_suppress_next_round`** (has children) — the
  rejection store (`aitask_shadow_rejected.sh`, `ShadowRejectionsMixin` at
  `monitor_shared.py:538`) is an adjacent disposition mechanism. Check whether a
  fully-rejected block should also clear the badge; do not duplicate its store.
- **`t1159_6_minimonitor_concern_status_line`** (anchor 1159, added 2026-08-12)
  — the minimonitor-side counterpart: an always-shown status line rendering the
  concern round + review time and a staleness glyph from the same
  `(round, reviewed_at)` metadata this task keys the monitor's `!` badge on.
  Coordinate so the two surfaces' notions of "current" agree; this task's
  recorded asymmetry (minimonitor has no `!` badge) stays true — the status
  line is the minimonitor surface instead.

## Out of scope

- Changing the concern-block format or its parser contract (that is t1159).
- Making the phase signal a gate or a prerequisite on anything (barred by
  `aidocs/framework/shadow_agent.md`).
- The docked followed-agent panel in minimonitor (`_own_agent_identity_text`),
  which is static by design and renders no live glyphs (t1133).

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t1794_9** id=2026-09-22T06:09:49Z.0eb24ab5fb8af8eeb8881daa from=t1794_9 from_verified=yes at=2026-09-22T06:09:49Z base=4d1ea067ed3bb714e196165c4aea241d1b00e73a base_branch=main dirty=yes host=omg16
>
> | t1794 split the board mono-file `.aitask-scripts/board/aitask_board.py`
> | (children t1794_1..8 landed; the last extraction is commit 387d8cb20). Any
> | `aitask_board.py:NN` anchor in your body or plan is STALE: aitask_board.py is
> | now ~6.8k lines (was ~13.7k) and most classes moved. Re-derive by symbol
> | (grep the class/function name), not by line number.
> | 
> | Where symbols live now (.aitask-scripts/board/):
> | - aitask_board.py: KanbanApp (incl. action_* handlers, _do_archive,
> |   action_work_report, sync), Kanban/InFlight/Topic columns, board-only modals
> |   (delete/archive/rename/commit/settings/cross-repo/gate choice), key map,
> |   command palette provider
> | - board_task_manager.py: TaskManager (paths injected as required kw-only
> |   tasks_dir / metadata_file / gates_registry_file; no module-global reads)
> | - board_task_model.py: Task, MoveResult, MergeResult
> | - board_workflow_phase.py: workflow-phase / in-flight derivation
> | - board_widgets.py: TaskCard, ColumnHeader, PickerItem, badge/marker helpers,
> |   LoadingOverlay
> | - board_detail_screen.py: TaskDetailScreen + its field widgets and pickers
> | - board_column_dialogs.py: ColumnEdit/Select/Manage/MultiSelect screens,
> |   ColorSwatch, column confirm dialogs
> | - board_trail_view.py: pure trail rendering - trail cards/columns, trail
> |   modals (TrailDetailScreen, TrailSelectScreen, summary), TRAIL_CSS
> | - board_trail_screen.py: TrailScreenMixin (all By-Trail actions),
> |   TRAIL_BINDINGS, TrailHost protocol, TRAIL_ACTION_CAPABILITIES
> | - trails_app.py: the new stand-alone `ait trails` TUI, hosting the same mixin
> | 
> | Rules a change to these files must keep (full text: contracts C1-C3 in
> | aiplans/p1794_split_board_monofile_and_standalone_trail_tui.md; note that the
> | line ranges in that plan's "Target file map" are PRE-split mono-file anchors,
> | not current ones):
> | 1. Flat imports between board/*.py (`import board_x`), never `board.`-qualified.
> | 2. No board/*.py other than aitask_board.py reads TASKS_DIR / METADATA_FILE /
> |    etc. at import time - moved code receives paths by parameter.
> | 3. No board/*.py imports aitask_board.
> | All three are test-enforced (tests/test_board_package_contract.py,
> | tests/test_board_fixture_harness.py). Test patch targets follow the symbol:
> | patch board_task_manager.X (etc.), not aitask_board.X, for moved code.
> | 
> | Advisory, not an instruction: tree-relative claims above are as of the base
> | SHA this note records.
> | 
> | Your body (aitasks/t1448_shadow_concern_badge_currency.md) cites stale line anchors: aitask_board.py:1422.

> **✉ note:t2526** id=2026-12-14T21:19:21Z.e01771ff0910f2b0362ecd87 from=t2526 from_verified=yes at=2026-12-14T21:19:21Z base=bf31b1c4de622c5e76edab9cb49d620fb4b4a002 base_branch=main dirty=yes host=omg16
>
> | Advisory, as of commit bf31b1c4d (t2526): minimonitor's list rows now show one character after the shadow marker ◆: the count of concerns that need addressing (1-9, + for ten or more), 0 for a clean round, or ? for an unreadable block. Its colour encodes only freshness: green current, red stale, yellow unknown. Freshness is block age only (compute_block_age_staleness against get_last_change_wall), so a row costs no extra tmux calls.
> | 
> | This changes the premise in your body that "minimonitor has no `!`". Minimonitor never shows ◆!; it shows the count instead, and does not track whether the block was opened with `c`. ait monitor still shows ◆! as before.
> | 
> | The encoding lives once, in monitor_shared.shadow_concern_mark(tally, stale), rendered by format_shadow_glyph(shadow_snap, concern=mark). The `concern` keyword cannot be combined with has_concerns=True (ValueError). The tally comes from concern_parser.read_raw_concerns(raw_capture, pane_width), which rebuilds tmux soft wraps from the raw tick capture. If monitor adopts the count, those are the pieces to reuse. The per-row retained verdict (preserve rule, round identity as feedback key) is minimonitor_app._next_concern_row_record.

> **✉ note:t2586** id=2026-12-21T14:20:03Z.4b2c9ab405351754ec18dd82 from=t2586 from_verified=yes at=2026-12-21T14:20:03Z base=b5abe3ffbd6036f8f2aa373ef757f08e45a898fb base_branch=main dirty=yes host=omg16
>
> | Advisory, from t2586 (committed as b5abe3ffb; tree-relative claims below are as of that commit).
> | 
> | The concern-cell encoding that an earlier note in this inbox describes has changed in one way that matters if `ait monitor` adopts it:
> | 
> | - `monitor_shared.CONCERN_STYLE_FRESH` is now the empty string `""`, not `"green"`. A fresh count renders unstyled, so it takes the row's own text colour (the same as the agent name) and is not confused with an Active shadow's green `◆`. Stale (`"red"`) and unknown (`"yellow"`) are unchanged.
> | - The new `monitor_shared.format_concern_cell(mark)` returns the bare character when `mark.style` is empty, and `[style]c[/]` otherwise. Both `format_shadow_glyph(shadow_snap, concern=mark)` and the minimonitor `H` legend render through it.
> | - Consequence for an adopter: render the cell only through `format_concern_cell` or `format_shadow_glyph`. A hand-written `f"[{mark.style}]{mark.char}[/]"` would emit an empty `[]` tag for every fresh count, which is invalid markup.
> | 
> | The tests that pin this are `tests/test_monitor_shadow_status.py` (`ConcernCellFormatterTests`) and `tests/test_minimonitor_row_budget.py::CompositedConcernStyleTests`, which compares the fresh cell's colour with the name's on the rendered screen.
> | 
> | Nothing here changes t1448's requirements; whether to adopt the helper is still t1448's own decision.

> **✉ note:t2602** id=2026-12-24T10:38:42Z.a32cd15e7e77ce36f9f9f931 from=t2602 from_verified=yes at=2026-12-24T10:38:42Z base=e5428aba0e282f4c5aafc707b5e7de88de9955e9 base_branch=main dirty=yes host=omg16
>
> | Advisory, as of commit e5428aba0 (t2602): the producer now derives each shadow's concern tally and stale verdict once and publishes them, so `ait monitor` can adopt them without parsing anything itself.
> | 
> | - `get_shadow_snapshot(followed).shadow_concerns` is `ShadowConcerns(tally, stale)`, or None for "no verdict". Both apps get the same value, through the status server or the in-process fallback.
> | - `monitor_shared.shadow_concerns_mark(concerns)` returns the mark, and `format_shadow_glyph(snap, concern=mark)` draws it. None draws a yellow `?`.
> | - `ait monitor` still draws `◆!` from its own signature tracking; t2602 did not change that.
> | - `stale` is block age only (did the agent change after the block's review time). It knows nothing about workflow phase or gates, so the phase-based part of this task is still open.
