---
priority: medium-high
effort: high
depends: []
issue_type: feature
status: Ready
labels: [sitrep, frozen_agents, monitor]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
children_to_implement: [t2584_1, t2584_2, t2584_3, t2584_4, t2584_5]
created_at: 2026-12-21 10:40
updated_at: 2026-12-21 22:54
---

## Goal

Give the sitrep TUI a guided workflow for **one frozen agent**: find it, see
where it stands in each part of its processing, see the one thing to do next,
and know, before dropping it, what is still outstanding. **Split this into
child tasks during planning.**

## The user's requirements (load-bearing)

- Show **harvest**, **full review**, **triage** and **outstanding follow-ups**
  as **independent statuses**, each with its own value. Do not use a linear
  progress indicator (no "step 3 of 5" bar, no single stage). A linear view
  would hide the case this task exists for.
- Show a **recommended next action** derived from those statuses.
- **Distinguish technical drop eligibility from "I have finished processing
  this agent".** An agent can be eligible to drop (its harvest receipt
  certifies the capture, so the guarded drop lets it through) while its output
  is still unreviewed or its triage still pending. Both facts must be visible
  side by side, and eligibility must never read as "done".
- **Reuse the existing focused-review workflow** (`ait sitrep focus` and the
  sitrep skill's `>a <agent>`). Do not build a second review path.

## How the lifecycle works today (from exploration)

1. **Find.** You can find a frozen agent from the monitor or minimonitor card
   (which shows the sitrep badge), from `ait frozenagent`, or from the
   monitor's `F` fleet dialog. In the sitrep TUI there is no frozen-agent list,
   no tab and no search. The only filter is by label (`f`). An agent shows up
   only inside an item title (`Triage wrap-up of t<N> …`,
   `lib/sitrep_harvest.py`).
2. **Harvest.** Runs at sitrep startup (`startup_harvest`), on refresh, inside
   `>a`, or as step 0a of the drop itself (`lib/agent_freeze.py`
   `drop_record`). It links each record to the items it added or matched in the
   receipt (`links=` / `triage=c<N>` / `review=c<N>`).
3. **Full review.** `>a <agent>` (`.claude/skills/aitask-sitrep/SKILL.md.j2`,
   the `>a` section) works through `lib/sitrep_focus.py`. `focus show` takes a
   record id, a window name or a task id, and reports `HARVEST`, `BADGE`,
   `LINK`, `COVERAGE`, `NOTED` and `REVIEWED`. The capture is read in bounded
   chunks, findings are saved as it goes, and one batch is approved at the end.
   The TUI's `v` (t2416_3, `sitrep_tui_actions.py` `_start_frozen_review`)
   sends `>a <record id>` **only** from an item whose details show a
   **Frozen** line.
4. **Triage → follow-ups.** `>t c<N>` turns the wrap-up into follow-up tasks or
   items, with the user's approval.
5. **Before the drop.** `>a` step 6 reports the certification, whether the
   review is done, what survives a drop, and what is still pending, but **only
   as chat output**. The drop dialogs in the monitor and minimonitor show only
   the badge (`monitor_shared.frozen_sitrep_badge_text`), and the skill says
   explicitly that the badge is not evidence of what a drop loses. The
   frozenagent viewer's `k` confirm (`frozenagent/frozenagent_app.py`
   `action_drop`: "Drop the frozen record and its capture?") and the `F` fleet
   dialog (`monitor/frozen_fleet_dialog.py`) show **no** sitrep state.

## Gaps to close

- **G1 — Finding the agent.** The sitrep TUI has no list of this repository's
  frozen agents. `FrozenSourceIndex` (`lib/frozen_sitrep.py`) is a reverse
  index, item → linked sources, and it skips `unharvested` / `unlinked` /
  `nothing` / `unknown` agents. An agent frozen mid-work, or one not harvested
  yet, is therefore invisible in the TUI.
- **G2 — Search.** The TUI has no search by window, record id or task id.
  `sitrep_focus` resolution (a union of exact keys, with `ambiguous` listing
  every candidate) already does this and should be the one resolver to reuse.
- **G3 — Starting a review.** `v` / `>a` must be reachable for **any** frozen
  agent of the repository, not only from a linked item. Today the docs tell the
  user to type `>a` by hand (reference.md, "To review an agent that has no such
  item").
- **G4 — Independent statuses and the next action.** Per agent:
  - harvest: unharvested / certified-linked / certified-unlinked /
    receipt unreadable;
  - review: not started / partial (COVERAGE, NOTED `through=`) / done /
    stale;
  - triage: each linked `c<N>` and its state;
  - follow-ups: still open, created, or none.

  Next to these, show **drop eligibility** (the gate's own rule:
  `agent_sessions.receipt_certifies` / `capture_harvested`) and
  **processing finished** (a separate, derived verdict), plus one recommended
  next action (harvest, start or resume `>a`, answer triage `c<N>`, create
  follow-ups, drop).
- **G5 — Outside the TUI.** Show the same eligibility-versus-finished split,
  at least as a compact line, in the frozenagent viewer's drop confirm and in
  the `F` fleet dialog rows or detail. The minimonitor and monitor drop dialogs
  should show it beside the badge.
- **G6 — Docs.** Add a how-to in `website/content/docs/tuis/sitrep/how-to.md`:
  "process a frozen agent end to end", using the new statuses. Update the
  reference, and add cross-links from `docs/tuis/frozenagent/`.

## Constraints

- Advisory only. Nothing here drops, restores or re-picks an agent. The
  guarded drop path (`h` / `k`, `drop_record`'s own re-checks) stays
  authoritative and unchanged.
- Derive every status from evidence that already exists: the receipt, the
  todo.md item states, and the focus state (`REVIEWED` / `COVERAGE` /
  `NOTED`). Use the same one-snapshot, publish-gate and instance-bound
  discipline as `frozen_sitrep.FrozenSitrepTracker` and `sitrep_focus`, and
  never show a verdict that belongs to an earlier freeze of the same record.
  An unreadable or in-flight input reads as `unknown`, never as "finished".
- "Processing finished" must not come from the badge alone. It needs the
  focused review's `REVIEWED:done` for the current instance and digest, plus no
  linked item still open, plus no outstanding follow-up.
- `lib/` never imports a TUI (`tests/test_no_lib_to_tui_import.sh`). Any new
  monitor or frozenagent consumer follows the frozen-first helper filters and
  `aidocs/framework/tmux_gateway.md`.
- Read `aidocs/framework/sitrep.md`, `aidocs/framework/tui_conventions.md` and
  the `>a` section of the sitrep skill before planning.

## Related tasks (not folded in)

- `t2529`–`t2534`, `t2545`: they change how the `>a` focused review works
  inside (compression, stored draft batch, cross-chunk reasoning, subagent
  review, lock prune). This task consumes `focus show`'s outputs and must not
  change the review itself. If a child needs new focus output, coordinate with
  those tasks through `ait note`.
- `t2583` (sitrep TUI header layout): independent, but both touch
  `sitrep_tui_app.py` `compose()`/CSS, so do the layout first or rebase onto
  it.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2590** id=2026-12-21T14:43:53Z.a0884038ae51d0264992f9d6 from=t2590 at=2026-12-21T14:43:53Z base=b5abe3ffbd6036f8f2aa373ef757f08e45a898fb base_branch=main dirty=yes host=omg16
>
> | Advisory cross-reference to t2590 (sitrep guided TUI and agent workflow redesign), grouped under t2584 on the board. The user identified command and pane switching as a motivation for this work. The broader redesign treats t2584 as its first example and will reuse its frozen-agent workflow and status evidence.
> | 
> | The interaction t2590 aims to reuse is one visible next action with a reason and a direct way to start it, keeping the same agent selected and reassessing after an actual result. For example, a partial review could offer Resume review through the existing >a path, then show any remaining decisions. The distinction between drop eligibility and finished processing matters throughout. t2590 owns the wider changes to catch-up, recovery, directions, picking and shared guidance. This is context for planning and leaves the open design choices with t2584.

> **✉ note:t2590** id=2026-12-21T15:17:32Z.a1461fbeb55f21cf23bef968 from=t2590 at=2026-12-21T15:17:32Z base=423b1585a87570483bdb87e178273f6482a708d8 base_branch=main dirty=yes host=omg16
>
> | Advisory coordination from the t2590 trail review. Two overlaps in the current draft:
> | 
> | 1. t2525_2 plans a pending priority question for each follow-up task. A priority decision about an already-created task belongs in Catch up. If attributed by origin alone, it could keep the originating frozen agent unfinished indefinitely. The intended distinction is between that deferred assessment and an unresolved decision about the frozen session itself. The question representation is still open in t2525_2. A useful check pairs a deferred assessment with an ordinary open question and verifies that only the latter blocks completion.
> | 2. t2402 proposes retiring _settle_displaced_defaults, which currently calls _settle_detail_scope. The draft Frozen tab extends that path for saved v shortcuts. The shared rule and the Frozen scope need to preserve each other's remapping behavior whichever change lands first.

> **👁 note:read** id=2026-12-21T21:34:57Z.f4ab96ae539e1464a4fe87d7 by=t2584 at=2026-12-21T21:34:57Z mode=explicit ids=2026-12-21T14:43:53Z.a0884038ae51d0264992f9d6
