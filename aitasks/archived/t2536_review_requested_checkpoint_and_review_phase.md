---
priority: medium
risk_code_health: medium
risk_goal_achievement: medium
effort: high
depends: []
issue_type: feature
status: Done
labels: [gates, minimonitor, task_workflow, aitask_board]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
risk_mitigation_tasks: [2565]
assigned_to: dario-e@beyond-eye.com
implemented_with: claudecode/opus5_5
created_at: 2026-12-14 18:04
updated_at: 2026-12-16 19:27
completed_at: 2026-12-16 19:27
---

## Context

The gate ledger records `review_approved` (human gate) only when the user
approves the change at task-workflow Step 8. Nothing is saved when the
implementation is complete and the agent is waiting at the Step 8 review. As a
result:

- `gate_ledger._resume_point_from_state` (`.aitask-scripts/lib/gate_ledger.py`,
  ~line 1997) derives just `PLAN` / `IMPLEMENT` / `POSTIMPL`. A task that is
  waiting for review reads as `IMPLEMENT`, the same as a task still being coded.
- `lib/workflow_phase.py` already recognizes the Step 8 prompt on screen
  (`WORKFLOW_PROMPTS` entry `step8_review`, "Implementation complete. Please
  review and test the changes"). It maps that prompt to `IMPLEMENT` + `WAITING`,
  and only while the prompt is visible in a live pane. A crashed or scrolled
  session loses the fact.
- The minimonitor shift+left/right filter (`_STATUS_FILTERS` / `_PHASE_FILTERS`
  in `.aitask-scripts/monitor/minimonitor_app.py`, ~line 1276) matches on
  `PhaseSignal.phase`. So there is no way to list only the agents/tasks waiting
  for implementation review.
- Board's `awaiting_review` phase (`board/board_workflow_phase.py`) covers only
  pending human gates, failed gates and stale signatures, which is the
  unattended case. The attended Step 8 wait never sets it.

User request: add an "implementation review reached" gate and make it visible
in minimonitor, which already shows plan / implement / post_impl, and in the
other phase consumers. Minimonitor's shift+arrow task filter must also be able
to select tasks in the implementation-review phase.

## Goal

1. **New record-only checkpoint gate `review_requested`.** Add it to the gate
   registry (`.aitask-scripts/gates_reference.yaml`). Refresh the live copy
   `aitasks/metadata/gates.yaml` per the file's EDIT PROTOCOL; the drift test
   `tests/test_gates_reference_drift.sh` must pass. Type: probably `machine`,
   with no verifier and `blocks_dependents: false`. It is an observation
   ("the workflow reached Step 8"), not a sign-off. Like `plan_approved`, it is
   recorded by the workflow and never enforced for archival unless a task
   declares it.
2. **Record it at Step 8 entry** in `.claude/skills/task-workflow/SKILL.md`,
   right before the "Implementation complete. Please review…" question. Use the
   Gate Recording Procedure (`gate-recording.md`), behind `record_gates` like
   the other checkpoints. Add the gate to the checkpoint list in
   `gate-recording.md`. Record it once: a "Need more changes" loop must not
   append a new block each round.
3. **A REVIEW display phase.** Add `REVIEW` to `workflow_phase.PHASES`. It
   derives from:
   - the ledger: `plan_approved` pass AND `review_requested` pass AND
     `review_approved` not pass;
   - the live screen: remap the `step8_review` workflow prompt to `REVIEW` +
     `WAITING`.
   The drift guard `tests/test_workflow_phase_prompt_drift.sh` stays green.
4. **Do not change the resume-point contract.** `resume_point` /
   `aitask_gate.sh resume-point` stay 3-state (`PLAN|IMPLEMENT|POSTIMPL`).
   About 92 files reference POSTIMPL, including the re-entry procedures, goldens,
   `aitask_query_files.sh` INFLIGHT lines and crash-recovery. REVIEW is a
   display/phase-signal value only. Add a separate named reader on
   `gate_ledger` (e.g. `review_requested_from_text`) for the REVIEW display
   phase to call; do not widen `_resume_point_from_state`.
5. **Minimonitor.** Give REVIEW its own glyph and colour in
   `monitor_shared.PHASE_MARKS` (`.aitask-scripts/monitor/monitor_shared.py`
   ~line 269). Pick a colour that is legible on the focused-card orange, as the
   comment there requires for IMPLEMENT, and check the glyph against the
   Nerd-Font coverage concerns raised in t2130. Add `REVIEW` as a stop in
   `_STATUS_FILTERS` (between IMPLEMENT and POSTIMPL) and in `_PHASE_FILTERS`.
   Make sure the shared server filter validation (`_validate_shared_filter`,
   `@aitask_minimonitor_filter`) accepts the new stop. Check that a peer
   minimonitor running older code degrades safely when it reads it.
6. **Other phase consumers.** Audit every consumer of `workflow_phase` phase
   values: `monitor/review_loop.py` (~line 1736 branches on `IMPLEMENT` /
   `POSTIMPL`), the shadow phase option (`monitor_core.SHADOW_PHASE_OPTION`), and
   `monitor_app.py`. Also cover the board in-flight phase model
   (`board_workflow_phase.py`: decide whether attended review maps onto the
   existing `awaiting_review` phase/`human` lane or onto a new phase; keep
   `LANE_FOR_PHASE` total) and `board_detail_screen.py`. A consumer that does
   not know REVIEW must treat it like IMPLEMENT, never as UNKNOWN.

## Planning decisions to settle

- Gate name (`review_requested` vs `review_reached` / `impl_review_reached`)
  and its `type`.
- Stale record. If `plan_approved` is reopened (pass → fail) or implementation
  restarts after a crash, the `review_requested` record goes stale. Resolve it
  by the last-block-wins order relative to `plan_approved`, or by re-recording
  `fail`. Walk through the crash-resume path: IMPLEMENT re-runs Step 7, then
  Step 8 records again.
- Optional, may be left for a follow-up: let crash-recovery resume a task that
  has `review_requested` pass straight to the Step 8 review instead of re-running
  implementation. This touches the re-entry procedures and goldens, so it can
  be split out.
- Profiles without `record_gates` (`default`, `remote`) get REVIEW only from the
  live screen tier. Accept that, or document it.

## Coordination

These tasks touch the same files but have different goals, so nothing is
folded in:
- t2422 (minimonitor shared filter state simplification)
- t2421 / t2423 (filter adoption)
- t2130 (phase-row glyph / waiting glyph)
- t1925 (completed glyph timing)
- t2374 (exploration of Step 8 specialized review gates; any gate this task
  adds should fit its design)

## Acceptance

- Gate registry drift test passes; `aitask_skill_verify.sh` passes and the
  task-workflow goldens are regenerated after the SKILL.md edit.
- A `fast`-profile task waiting at Step 8 shows a distinct REVIEW mark in
  minimonitor from the ledger alone, with no visible prompt, e.g. after the
  pane is respawned.
- shift+right/left reaches a REVIEW filter stop that lists only those agents.
- `resume-point` output is unchanged for every existing ledger fixture
  (`tests/test_gate_reentry.sh`, `tests/test_query_files_inflight.sh`).
- Tests cover: ledger-derived REVIEW, the live-prompt REVIEW, the
  reopened-plan / stale cases, the filter stop, and consumers falling back to
  IMPLEMENT behaviour for REVIEW.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t1925** id=2026-12-16T08:37:49Z.bef2b6d9ee61e6e6c424918b from=t1925 at=2026-12-16T08:37:49Z base=3bf053a3ab4b7b44ce76f79f69b74904dee89046 base_branch=main dirty=yes host=omg16
>
> | Advisory context from t1925 (completed glyph waits for workflow end), updated 2026-12-16; it now depends on t2536.
> | 
> | t1925 plans to add a DONE display phase next to your REVIEW phase:
> | - a record-only `workflow_done` gate (the same shape as your `review_requested`: type human, no verifier, an observation excluded from summaries), written at task-workflow Step 10 `## Complete` under every profile;
> | - `DONE` in `workflow_phase.PHASES`, derived from the ledger through a named `gate_ledger` reader. `resume-point` stays 3-state;
> | - DONE mapped to the POSTIMPL stage through your `PHASE_STAGE` / `stage_of()`, so consumers that do not know DONE treat it as POSTIMPL;
> | - a DONE stop after POSTIMPL in `_STATUS_FILTERS` / `_PHASE_FILTERS`, plus a DONE `PHASE_MARKS` entry in `STATE_COLOUR_DONE` blue. POSTIMPL moves to a new non-blue colour.
> | 
> | Why it may matter to your design (as of your plan at this tree; you decide):
> | - If `stage_of()` / `PHASE_STAGE` stay a general many-to-one mapping rather than a REVIEW-only special case, the DONE entry needs no rework.
> | - POSTIMPL's colour will change later, so your REVIEW colour's measured luminance separation from POSTIMPL (`#1e90ff` today) will need re-checking then. Nothing to do now.
> | - Peer-degradation and shared-filter validation for a new filter stop will be repeated for DONE; a reusable shape or test helper would help.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-16T08:30:23Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-16T11:59:16Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-16T17:22:35Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-16T17:27:53Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:b0b7e7e2a19dd0ba

> **✅ gate:risk_evaluated** run=2026-12-16T17:27:53Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2536/risk_evaluated_2026-12-16T17:27:53Z-risk_evaluated-a1.log`
