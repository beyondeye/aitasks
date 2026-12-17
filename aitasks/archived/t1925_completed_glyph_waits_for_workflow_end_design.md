---
priority: medium
risk_code_health: medium
risk_goal_achievement: low
effort: high
depends: [2536]
issue_type: enhancement
status: Done
labels: [monitor, minimonitor, task_workflow, gates]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
risk_mitigation_tasks: [2579]
assigned_to: dario-e@beyond-eye.com
anchor: 1913
implemented_with: claudecode/opus5_5
created_at: 2026-10-08 23:19
updated_at: 2026-12-18 00:18
completed_at: 2026-12-18 00:18
archival_id: arc_70347106347d94a8
---

## Problem

The monitor/minimonitor COMPLETED badge fires as soon as `aitask_archive.sh`
writes `status: Done` or moves the task file to `aitasks/archived/`.
`is_task_completed()` (`.aitask-scripts/monitor/monitor_core.py` ~L6430,
re-exported by `monitor_shared`) is used by both apps' `_compute_completed_panes`
and by the headless status server (`monitor/status_server.py` `_completed`, the
`completed` member of the applink status protocol). Archival happens partway
through task-workflow Step 9, so the blue DONE badge lights while the agent
still has to handle issue/PR follow-ups, the push, Step 9b and the Step 10 end
banner.

The user reported: "the completed glyph mark in the agent list is triggered
BEFORE the task workflow actual last step".

t1913 split this goal off and shipped the user-facing complete/stopped banners
only, with the monitor logic deliberately unchanged. This task designs a
**reliable** signal for "the workflow reached its last step".

### A second, earlier source of blue (found 2026-12-16)

The minimonitor phase row paints the POSTIMPL mark `◉` in the same blue
(`monitor_shared.PHASE_MARKS["POSTIMPL"]` reuses `STATE_COLOUR_DONE`, #1e90ff).
POSTIMPL is derived from the gate ledger as soon as `review_approved` passes
(`gate_ledger._resume_point_from_state`: PLAN → IMPLEMENT → POSTIMPL), so blue
appears even before archival. The user's words: "the postimpl gate that is
linked also to minimonitor different color for codeagent status in codeagent
lists, is NOT the end of task work, after impl there is still many other steps,
i would like to introduce a DONE gate when the task workflow is actually
completed that will be associated with the blue color for the agent status
bullet".

## Goal (user decisions, 2026-12-16)

1. **A record-only `workflow_done` gate** (name to confirm in planning) in the
   gate registry (`.aitask-scripts/gates_reference.yaml`, then the live
   `aitasks/metadata/gates.yaml` per its EDIT PROTOCOL; drift test
   `tests/test_gates_reference_drift.sh`). Same shape as t2536's
   `review_requested`: `type: human`, no verifier, no signal,
   `blocks_dependents: false`, an observation excluded from gate summaries
   (`gate_ledger.OBSERVATION_GATES`), never declared in a task's `gates:` and
   never part of archival or dependents readiness.
2. **Record it under every profile, and only when the workflow succeeds.**
   - It is written only on the `## Complete` path of the Workflow End Banner
     Procedure (`.claude/skills/task-workflow/workflow-end.md`, task-workflow
     Step 10). That path runs only when this run executed `aitask_archive.sh`
     and the script exited 0 (it printed `COMMITTED:` and no `GATE_PENDING:`).
   - It is never written for `## Stopped`, an abort, a deferral, a revert to
     `Ready`, a split into children or any other early exit.
   - **A failed push still counts as success** (user decision, 2026-12-16): a
     `## Complete` run with `pushed=no` still records `workflow_done`. The
     archive succeeded and the run ended; the unpushed state is reported by
     the banner, not by withholding DONE.
   - It is **not** behind `record_gates`. Only the `fast` profile sets
     `record_gates: true`, so a guarded record would never be written under
     `default` or `remote`. Use a direct, unguarded call, like the one
     `task-abort.md` makes to `aitask_gate_record.sh`, and document the
     exception in `gate-recording.md` next to that one.
   - Archived task files stay writable for gate records (`aitask_gate.sh`
     ~L163, `task_file_is_loose_archived`). Check the bundled-archive case
     (`old.tar.zst`) too.
   - Cover every skill that ends a run with `## Complete`:
     `aitask-pickrem` / `aitask-pickweb` at their own final steps. pickweb's
     alternate outcome runs no archive script, so it gets no record. Decide how
     `aitask-web-merge`'s later archival relates to it.
3. **A DONE display phase.** Add `DONE` to `workflow_phase.PHASES`, derived from
   the ledger (`workflow_done` pass) through a new named reader on
   `gate_ledger` (like t2536's `review_requested_from_text`).
   `_resume_point_from_state` / `resume-point` stay 3-state
   (`PLAN|IMPLEMENT|POSTIMPL`). Map DONE onto the POSTIMPL stage through
   t2536's `PHASE_STAGE` / `stage_of()`, so consumers that do not know DONE
   treat it as POSTIMPL, never as UNKNOWN. There is **no live-screen tier** for
   DONE: matching the banner on screen is rejected approach 2 below.
4. **Blue belongs to DONE only.**
   - `PHASE_MARKS` gains a DONE entry in `STATE_COLOUR_DONE`.
   - **POSTIMPL gets a new, non-blue colour.** Measure it the way the comment on
     `PHASE_COLOUR_IMPLEMENT` and t2536's REVIEW colour (`#a0359c`) were
     measured: WCAG contrast on the focused-card orange (#ffa62b), on dark and
     on light backgrounds; a luminance difference from the IMPLEMENT green,
     REVIEW, DONE blue, PROMPT magenta and IDLE yellow; and a
     composited-screen check (`tests/test_markup_colour_contract.py`).
   - The agent's own `●` (`_state_color(..., completed=True)`), the `DONE <t>`
     status badge, and the `N done` / `Nd` session-bar terms come from the
     `completed` set. Rebase that set onto the `workflow_done` record, in
     **one** shared predicate that replaces `is_task_completed` for monitor,
     minimonitor and status_server alike.
5. **Minimonitor filter.** Add a DONE stop to `_STATUS_FILTERS` /
   `_PHASE_FILTERS` after POSTIMPL. Make sure the shared-filter validation
   (`_validate_shared_filter`, `@aitask_minimonitor_filter`) accepts it, and
   that an older peer minimonitor that reads it degrades safely and never
   writes it back. Add DONE to the `minimonitor_keys.py` help.
6. **Other consumers.** Audit every consumer of phase values, following the
   list in t2536's plan (§7–§8): `review_loop.py` (via `stage_of`), the shadow
   PHASE list in `aitask-shadow/SKILL.md.j2` (regenerate goldens),
   `SHADOW_PHASE_OPTION`, `monitor_app.py`, `board/board_workflow_phase.py`
   (keep `LANE_FOR_PHASE` total; the board's `post_impl` "reviewed —
   post-implementation" label) and `lib/trail_gather.py`.

## Required: a reliable signal for legacy and crashed runs

Not optional, and it must not reintroduce idle or on-screen heuristics as
completion evidence (see the rejected approaches). Runs that will never write
`workflow_done` include:

- runs from a rendered skill older than this change, or from another code agent;
- runs that crashed or were killed after archival but before Step 10;
- tasks archived by a path other than the task-workflow (`aitask-wrap`,
  `aitask-web-merge`, a manual `ait archive`).

The design must say, for each case, exactly what the agent dot, the badge and
the phase row show, and must never show blue without a `workflow_done`
record. Candidates to evaluate in planning (not decisions):

- **A claim-time capability stamp.** The run's claim (Step 4,
  `materialize-active`) records that this workflow version will write
  `workflow_done`. When the stamp is present, a missing record means "not yet
  finished" (still running, or crashed). When it is absent, it is a legacy run.
  This gives a reliable split between legacy and current runs, unlike a guess.
- **Pane lifecycle as evidence.** An agent process that has exited, or a dead
  pane, is a fact, not a heuristic like idle.
- **A distinct, non-blue "archived, end not recorded" state** for what remains,
  so the user can see it and act on it rather than having it guessed blue.

## Rejected approaches (t1913 plan review, with reasons)

1. **Archived and pane idle** (`snap.is_idle and not awaiting_input`).
   Rejected: `is_idle` only means the pane content has not changed for
   `idle_threshold` (5 s, `monitor_core.py` ~L2819). A quiet push, a metadata
   update, or an agent with animations disabled satisfies it mid-run. Idle is
   not evidence of completion.
2. **Matching the end banner on screen** (`aitask workflow complete — t<id>` in
   the capture tail). Rejected: a substring in the tail cannot tell an emitted
   ending from a quoted example, from tool output, or from a stale banner left by
   an earlier run of the same task.
3. **A per-pane end record** (`.aitask-gates/<id>/workflow_end`, `pending`
   before archival and `complete` at Step 10, with idle-window fallbacks for
   legacy and crashed runs: 60 s / 600 s). Rejected as still leaning on idle
   heuristics for the fallbacks. The user then descoped detection from t1913
   entirely: "A reliable glyph change needs a separate design."

## Constraints to respect

- Keep a working signal for runs that never reach the new step (older rendered
  skills, other code agents, crashed sessions) without reintroducing idle or
  screen heuristics as completion evidence. See the required section above.
- **Relaxed 2026-12-16:** no gate may be added to any task's `gates:`. The
  record-only registry gate `workflow_done` is allowed, because it is never
  declared, enforced or counted. `resume-point` and `archive-ready` stay
  unchanged. `workflow-phase` consumers **may** change to add the DONE display
  phase (`lib/workflow_phase.py`, `board/board_workflow_phase.py`,
  `monitor/review_loop.py`, `lib/trail_gather.py`), with a fallback through
  `stage_of()` for every consumer that does not distinguish it.
- The completed set must remain the sole source for cards, bars and auto-switch
  in both apps (`aidocs/framework/monitor_idle_and_prompt_detection.md`, "Where
  completed comes from").
- The user-facing docs currently describe DONE as tracking archival:
  `website/content/docs/tuis/monitor/how-to.md` and
  `website/content/docs/tuis/minimonitor/how-to.md`. Update them, along with
  `minimonitor/reference.md` (glyph and filter tables), `monitor/reference.md`
  and `board/reference.md`, only once behaviour actually changes. Run
  `website/check_links.py --build`.

## Planning decisions to settle

- The gate name (`workflow_done` / `workflow_complete` / `done`).
- Where the record lands relative to that push. Step 10 runs after it, so the
  record is a local, unpushed task-data commit unless Step 10 pushes again. The
  local monitor reads it either way, but other PCs and applink do not.
- The DONE glyph: a single cell, covered by both Nerd Fonts, not an emoji;
  add it to `regen_font_coverage.py` / `font_coverage.json`.
- Whether the record carries the run's pane or agent identity, so a later
  re-pick of the same task never inherits an old DONE.

## Coordination

- **Depends on t2536** (Implementing: `review_requested` + REVIEW phase). It
  introduces `PHASE_STAGE` / `stage_of()`, `OBSERVATION_GATES`, the REVIEW
  `PHASE_MARKS` entry and filter stop that this task builds next to, and it
  edits the same files: `gates_reference.yaml`, `gate_ledger.py`,
  `workflow_phase.py`, `monitor_shared.py`, `minimonitor_app.py`,
  `minimonitor_keys.py`, `board_workflow_phase.py`, the task-workflow skill and
  its goldens. Follow its glyph/colour evidence and peer-degradation checks
  rather than redoing them.
- **t2536's reply (2026-12-16, its uncommitted working tree at that moment;
  re-check against what actually lands):**
  - `workflow_phase.PHASE_STAGE = {"REVIEW": "IMPLEMENT"}`,
    `stage_of(p) = PHASE_STAGE.get(p, p)`. This is a general many-to-one map,
    so add `"DONE": "POSTIMPL"`.
  - `PHASES = ("PLAN","IMPLEMENT","REVIEW","POSTIMPL","UNKNOWN")`. DONE goes
    after POSTIMPL.
  - `gate_ledger.OBSERVATION_GATES = frozenset({"review_requested"})`, which
    is excluded from `compact_gate_summary`. Add `workflow_done` to it.
  - `phase_from_ledger_text` runs refinements after `resume_point_from_text`.
    The POSTIMPL→DONE refinement goes beside t2536's IMPLEMENT→REVIEW one.
  - Its minimonitor filter and `PHASE_MARKS` edits were not done yet: they wait
    on t2462_3's uncommitted changes to `monitor_shared.py`,
    `minimonitor_app.py` and `minimonitor_keys.py`. No shared
    peer-degradation helper existed yet.
  - The REVIEW colour is `#a0359c`, with a measured luminance ratio of 1.86
    against `#1e90ff`. Re-measure it once POSTIMPL moves off blue.
- t2130 (phase-row glyph / waiting glyph) and t2422 / t2421 / t2423 (minimonitor
  shared-filter state) touch the same minimonitor surfaces.

## Starting points

- `.claude/skills/task-workflow/workflow-end.md` is the run's single final
  step, both its `## Complete` display and its Step 10 call site. It is a natural
  place to emit any durable evidence the design chooses.
- `aiplans/p2536_review_requested_checkpoint_and_review_phase.md`: the
  template for a record-only gate, a display phase, the marks, the filter stops
  and the consumer audit.
- Also relevant: the task window name → task id mapping
  (`monitor_core.task_id_from_window_name`), the session → project-root mapping
  (see t1922 for a discovery bug there), and `TaskInfoCache` freshness rules.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2537** id=2026-12-17T20:37:35Z.ab3184a96ceeba7d362fb3db from=t2537 from_verified=yes at=2026-12-17T20:37:34Z base=465a019ab7b329fcd7b769c4878f3a642322b488 base_branch=main dirty=yes host=omg16
>
> | Advisory, from t2537 (verify before relying on it).
> | 
> | aitask_archive.sh is no longer dirty from t2537: t2537 committed it in 465a019ab, and the file matched HEAD when this note was written. That is a moment-relative reading -- re-run `git diff --quiet HEAD -- .aitask-scripts/aitask_archive.sh` yourself before editing, per your plan's Coordination rule.
> | 
> | - The body of `archive_metadata_update()` was not changed by t2537 (no hunk in it); its line number moved (~line 213 at 465a019ab).
> | - Archival now decides everything before its first write: gates, approvals and the folded-child parent checks (`validate_folded_parent_rewrites` / `archive_child_preflight`) run in main() before `verification_gate_and_carryover create` and the archival itself.
> | - A new `--validate-only` flag exits 0 (`VALIDATED:<id>`) just before `verification_gate_and_carryover create`, so it never reaches `archive_metadata_update`. If the archival_id generation stays in that function, validate-only runs will not generate one; keep it in the write path.
> | - The board's cascade archive (`_do_archive`) now runs `aitask_archive.sh --validate-only --superseded` first when there is a cascade.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-17T13:25:41Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-17T22:08:46Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-17T22:11:47Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-17T22:18:37Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:d4946c088f0c8989

> **✅ gate:risk_evaluated** run=2026-12-17T22:18:37Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/1925/risk_evaluated_2026-12-17T22:18:37Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-17T22:19:15Z status=pass attempt=1 type=human
>
> Note: archival:arc_70347106347d94a8
