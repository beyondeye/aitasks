---
priority: medium
priority_changed_at: 1798528589732-1f9854b4
priority_reasons: [user_facing]
priority_explanation: "Other agents' rows show concern count, freshness and loop state, but your own agent's card does not, and round and time are missing. Smaller than first planned."
priority_verified_at: 2026-12-29 09:16
effort: medium
depends: []
issue_type: feature
status: Ready
labels: [shadow, aitask_monitormini]
anchor: 1159
created_at: 2026-08-12 17:14
updated_at: 2026-12-29 09:16
---

Add an always-shown concern status line to minimonitor: a persistent line showing (1) the shadow's current concern round and its review date/time, (2) a glyph reflecting the concern staleness state (stale vs fresh), and (3) the auto-recheck loop's armed/disarmed state (see "Scope addition" below). Requested by the user during t1159_2 plan review (2026-08-12); routed to a dedicated sibling so t1159_2 stays focused on the auto-recheck loop.

## What is left (rewritten 2026-12-29)

This section governs; the sections below are the original request, and their line numbers
and some of their premises are old.

**Already there, but only for the agents in the list:** concern count, freshness colour
and a short loop mark on every row (t2526, t2602). The followed agent is not in that
list. Its docked card shows none of this, and neither the round nor the review time
appears anywhere but in the picker and the toasts.

**To do:** show, for the **followed agent**,

1. concern count and freshness,
2. round and review time,
3. whether the auto-recheck loop is on, including a visible mark when it is **off**.

**Reuse:** `monitor_shared.shadow_concerns_mark`, `format_concern_cell`,
`format_loop_mark` and `review_loop.published_status`. Round and time still need
`parse_block_meta`; `concern_parser.is_triage_block` tells a triage from a review. Decide
whether to use the stale banner's combined verdict or the rows' block-age verdict: the
two can differ.

**Open point:** the rows show no mark when the loop is off (t2602's choice). The request
below asks for a visible "off" here. `format_loop_mark` has no such mark yet.

**No dependency on t1159_5:** that was only the automatic sibling order.

**Documentation, in this task:** update the state and card tables in
`website/content/docs/tuis/minimonitor/reference.md`, and
`aidocs/framework/shadow_agent.md` where it describes these surfaces. Take every quoted
text from the code, not from memory.

## Context

- Data is already in hand each minimonitor tick — no new tmux traffic needed:
  - Round + review time: `parse_block_meta(text)` (`.aitask-scripts/monitor/concern_parser.py:485`, landed by t1159_1) over the tick's shadow capture (`capture_shadow_text` result in `_maybe_offer_concerns`). `BlockMeta(round, reviewed_at)`; `None` for absent/invalid header — the line must render a "no round yet" state for that.
  - Staleness glyph: `self._shadow_feedback_stale` (tri-state `bool | None`, cached in `_maybe_offer_concerns`; `None` = indeterminate — render as its own state, never as fresh or stale; see the derived-state and tri-state discipline in `aidocs/framework/shadow_agent.md` "Feedback freshness").
- Minimonitor today has only *transient* banners: `#mini-shadow-stale` (stale warning, `$error`, empty ⇒ 0 rows) and — after t1159_2 — `#mini-loop-status` (auto-recheck loop state, `$warning`). The always-on status line is a **separate, third widget** (t1159_2's coordination note pins that its banner design does not foreclose this one). Decide at planning time whether the always-on line subsumes the transient stale banner or coexists with it.
- Follow the existing banner pattern: recorded-attribute DOM-free test seam (`_set_shadow_stale_banner` stores `_shadow_stale_banner_text` before `query_one().update()`), CSS `height: auto`, mounted in `compose`.
- Glyph conventions: checkbox-style glyphs preferred for marks; render-level verification required for TUI changes (composited strips, narrow widths — minimonitor targets ~40 columns).

## Scope addition — the auto-recheck loop's armed state must be visible (2026-08-16)

Requested by the user after running the loop live: **minimonitor never says
whether the auto-recheck loop is on.** Verified on `main`:

- `#mini-loop-status` (t1159_2) is written only from the two loop paths —
  `_arm` (`minimonitor_app.py:2581`) and `_service_review_loop`
  (`:2782-2790`, which returns immediately when `not ctrl.armed`, `:2597`).
  Every disarm path sets it to `""` (`:2427`, `:2502`, `:2744`, `:2764`), and
  the CSS is `height: auto` on an empty Static ⇒ **0 rows**. So DISARMED and
  "loop widget not mounted / never used" are pixel-identical: the absence of a
  banner is the only signal, which is no signal at all.
- The sole standing hint that the feature exists is `L:auto-recheck loop` in
  `KEY_HINTS_TEXT` (`:282`), which says nothing about the current state.
- Consequence in practice: the user cannot tell an armed-and-quiet loop from a
  loop that was never armed, or from one that auto-disarmed while the toast
  (`_loop_auto_disarm`, `:2428`) was missed — and auto-disarm is a real,
  reachable outcome (verified absence of agent/shadow, or a mid-loop shadow
  swap to an agent with no readiness detector).

Requirement: this always-on line must carry the loop state as **a field on the
line**, not a fourth widget. Both polarities must be pinned by tests:
DISARMED must render a *positive* mark, not an empty string, and the
ARMED/DELIVERING/FIRED/
"holding for shadow" distinctions t1159_2's banner already draws must not be
lost when this line subsumes or coexists with `#mini-loop-status`.

Whichever way the subsume-vs-coexist decision goes, record it here: it now governs three widgets (`#mini-shadow-stale`,
`#mini-loop-status`, this line) rather than two. If the line subsumes
`#mini-loop-status`, its transient states must survive the move; if the two
coexist, this line's loop field is the *always-on* half and `#mini-loop-status`
stays the transient detail.

Width note: minimonitor targets ~40 columns and the line already has to fit the
round, the reviewed-at time and the staleness glyph. Budget the loop field as a
compact glyph/short token (render-level verification at narrow widths, per the
TUI conventions), not prose.

**Not in scope here:** the Codex `Enter`-swallow delivery bug — the loop
believes it fired while the prompt sits unsubmitted in the shadow composer.
That is **t1525** (`aitasks/t1525_fix_failed_verification_t1523_item4.md`,
live-measured: 0s inter-key delay ⇒ not submitted, 0.25s/1.0s ⇒ submitted).
This task must not paper over it with a status field: t1525 owns making the
delivery *verify* submission. Note the two touch the same method — t1525 refers
to it as `_deliver_recheck`, but on `main` it is `_fire_shadow_recheck`
(`minimonitor_app.py:2792`).

## Key files

- `.aitask-scripts/monitor/minimonitor_app.py` — new always-on Static + per-tick update from `_maybe_offer_concerns` (the one place that already holds capture text and staleness), CSS block, compose mount.
- `tests/test_minimonitor_concern_action.py` — status-line seam tests (round shown, no-round state, stale/fresh/indeterminate glyph states).

## Cross-references

- **t1448** (shadow concern badge currency, depends: [1159, 1420]) keys the full monitor's `!` badge freshness off the same `(round, reviewed_at)` pair — coordinate the two so their notions of "current" agree; do not duplicate its badge logic. t1448 records minimonitor's lack of a `!` badge as a deliberate asymmetry; this status line is the minimonitor-side surface instead.
- **t1159_2** (auto-recheck loop) adds `#mini-loop-status`; this line is a separate widget beside it.
- **t1525** (Codex shadow never submits the injected recheck) shares
  `_fire_shadow_recheck` with the state this line displays, and is the reason
  the "loop is armed but nothing is happening" case is currently
  indistinguishable from "loop is off". Land t1525's delivery fix independently;
  this line only has to report the state honestly, never compensate for it.
- **t1493** (recheck rounds leave stale concerns in picker): its consumer-side block-age freshness check may share display logic with this line's staleness glyph.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2526** id=2026-12-14T21:19:24Z.81850c122a36661eba729708 from=t2526 from_verified=yes at=2026-12-14T21:19:24Z base=bf31b1c4de622c5e76edab9cb49d620fb4b4a002 base_branch=main dirty=yes host=omg16
>
> | Advisory, as of commit bf31b1c4d (t2526): minimonitor list rows now show a concern count after ◆ for every agent whose shadow has a complete concern block. List rows never include the followed agent, because _build_list_entries excludes it and the docked own-agent panel shows no shadow glyph. So the row cell does not cover your status line's subject, and the two cannot disagree on the same agent.
> | 
> | For the count, reuse concern_parser.read_raw_concerns(raw_capture, pane_width), which returns a display-only tally (counted/unreadable, actionable, blocking) and the validated round identity, plus monitor_shared.shadow_concern_mark(tally, stale) for the character and colour. Colour means freshness only: green current, red stale, yellow unknown. The row helper uses block-age staleness only (no read recency), because read recency costs a tmux read per shadow. A status line on the followed agent, which already has a deep capture, may want the stale banner's combined verdict instead.

> **✉ note:t2602** id=2026-12-24T10:38:40Z.67141908e42781bac0a76130 from=t2602 from_verified=yes at=2026-12-24T10:38:40Z base=e5428aba0e282f4c5aafc707b5e7de88de9955e9 base_branch=main dirty=yes host=omg16
>
> | Advisory, as of commit e5428aba0 (t2602): the per-row concern count and stale verdict moved out of minimonitor into the producer.
> | 
> | - They are on the shadow snapshot now: `get_shadow_snapshot(followed).shadow_concerns` is `ShadowConcerns(tally, stale)`, or None for "no verdict". `MiniMonitorApp._shadow_concern_mark` and `_concern_row_state` no longer exist.
> | - `monitor_shared.shadow_concerns_mark(concerns)` turns it into the row's mark. The published verdict does not carry the round or the review time, so a line showing those still needs `parse_block_meta`.
> | - If the status line should also show the auto-recheck loop, `monitor_shared.format_loop_mark(status)` renders the short form (`∞·`, `∞→`, `∞…`, `∞!`) and `review_loop.published_status(ctrl, hold_reason)` gives the status for this minimonitor's own controller.
> | - The row verdict uses block age only. The banner's combined verdict (`_shadow_stale_combined`) is unchanged and separate, so the two can differ.

> **✉ note:t2651** id=2026-12-28T17:00:35Z.c84cfccf85db8d2c0a7a4417 from=t2651 from_verified=yes at=2026-12-28T17:00:35Z base=4c9d14fd7234bdbb1f344fb00d6a05e507064bdf base_branch=main dirty=yes host=omg16
>
> | t2651 landed (commit 4c9d14fd7): the armed auto-recheck loop now also types `>ct` (a request for cheaper alternatives) into the shadow after a costly review. Advisory context for the status line's loop field, as of that commit.
> | 
> | - No published loop status was added. `LOOP_DELIVERING` and `LOOP_HOLDING` now cover both requests, and their wording says "request" instead of "recheck". `ReviewLoopController.delivery_kind` tells which one is in flight.
> | - A triage is not a review round. It does not raise `rounds_fired`, does not enter the FIRED state and does not start the 45-second pause, so `#N` stays the same.
> | - The transient banner has one new text while waiting: `⟳ triage sent — waiting for shadow`, shown while the review that `>ct` was sent for is still the newest block (`last_triage_round`). If this line replaces `#mini-loop-status`, that distinction and the triage hold reasons would need a place on it.
> | - The round header on screen can belong to a triage block, which repeats the identity of the review it triages. `concern_parser.is_triage_block` tells the two apart.

> **✉ note:t2485** id=2026-12-29T17:17:31Z.4511d05d3bf9c8e5404ca6f2 from=t2485 from_verified=yes at=2026-12-29T17:17:31Z base=dc01626af65a98bea6cb0a4d0207257df25b924a base_branch=main dirty=yes host=omg16
>
> | Advisory, from t2485 (commit dc01626af): "the tick's shadow capture" in `_maybe_offer_concerns` is no longer always a new capture.
> | 
> | - The tick now gets its text from `MiniMonitorApp._tick_shadow_text(followed, shadow_pane)`. While the status stream reports no change of the shadow pane, a subscribed minimonitor with an unarmed loop returns the stored text, for at most 30 s (`SHADOW_TEXT_MAX_AGE`). The local variable `text` is still there on every tick, so parsing round and review time from it works as planned.
> | - The change signal is approximate: a change above the server's capture window that keeps the number of rows is seen only when the stored text expires. So the line could show an older round for up to about 30 s in that case.
> | - If the status line reads the shadow pane directly somewhere, and the result reaches the toast, the banner or the feedback phase, call `_drop_shadow_text()` after the successful read, as `action_pick_concerns` does. Otherwise the next tick can put the older block back.
> | 
> | Rules and reasons: `aidocs/framework/shadow_agent.md`, "When a tick captures the shadow". Line numbers of `minimonitor_app.py` in this task's body have probably moved too; not checked.
