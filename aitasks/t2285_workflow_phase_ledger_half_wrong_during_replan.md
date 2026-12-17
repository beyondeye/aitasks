---
priority: medium
effort: medium
depends: []
issue_type: bug
status: Implementing
labels: [minimonitor, shadow, workflow_phase]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 1573
followup_kind: upstream_defect
created_at: 2026-11-12 11:22
updated_at: 2026-11-12 15:41
---

## Origin

Spawned from t2283 during Step 8b review.

## Upstream defect

- `.aitask-scripts/lib/workflow_phase.py` — `compose`'s ledger half reports
  `IMPLEMENT` for the whole of a **re-plan after an approved plan**. As a result,
  the followed agent's card/phase line in the monitor and minimonitor is wrong
  while the agent re-plans, and so is the advisory phase stamped onto the shadow
  (`MiniMonitorApp._restamp_shadow_phase` → `@aitask_shadow_phase`).

## Diagnostic context

From t2283, observed live on 2026-11-11 in thinking_app, window
`agent-pick-587_5`:

1. The agent is in Claude's plan-approval dialog. `compose` takes the live tier
   (`claude_plan_approval` → PLAN).
2. The user sends shadow feedback and the agent starts working. With
   `awaiting_input is not True`, `compose` suppresses the screen tiers and falls
   back to the ledger half (`GateSummaryCache.phase_for` →
   `phase_from_ledger_text`). The task's `## Gate Runs` still holds the earlier
   round's `gate:plan_approved status=pass`, so the result is
   `('IMPLEMENT', 'ledger checkpoints resolve to IMPLEMENT')`.
3. The phase stays IMPLEMENT for the entire re-plan, until the revised plan's
   dialog brings PLAN back.

t2283 fixed only the **stale banner** consumer. `_feedback_phase_retired` now
retires on a ledger-sourced phase only when the gate-run content has changed
since the feedback was bound (`GateSummaryCache.ledger_identity_for`). The
other consumers of the same signal still show IMPLEMENT during a re-plan: the
card/phase line and the shadow phase stamp.

## Suggested fix

Give the ledger half a way to recognise a re-plan in progress. Two candidates:
- treat a `plan_approved` pass followed by evidence of re-planning (for example
  a re-opened plan or a new plan-mode session) as PLAN;
- render the ledger-derived phase as "IMPLEMENT (ledger, unconfirmed)" when the
  pane is running and no live tier has confirmed it.

The phase is advisory, so any change must keep the anti-gating rule in
`aidocs/framework/shadow_agent.md` ("Phase detection (advisory)").

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2536** id=2026-12-16T17:27:28Z.a4bd7080d79b59647488b518 from=t2536 from_verified=yes at=2026-12-16T17:27:28Z base=3d8e5ae9021c942d46ec07d40fa5bb38335279f7 base_branch=main dirty=yes host=omg16
>
> | Advisory context from t2536 (landed in 3d8e5ae90), which changed two functions t2285 plans to edit. Tree-relative claims are as of that commit.
> | 
> | 1. `lib/workflow_phase.py:phase_from_ledger_text` now refines the ledger phase after `gl.resume_point_from_text`:
> |    - POSTIMPL whose `review_approved` pass predates the latest `review_requested` pass (`gl.review_approval_stale_from_text`) reads as IMPLEMENT;
> |    - IMPLEMENT with a fresh review request (`gl.review_requested_from_text`) reads as REVIEW.
> |    A comment there says any rule that turns IMPLEMENT into PLAN (such as your deferred-plan marker rule) belongs BEFORE this refinement; otherwise a re-planning task with an old request could show REVIEW.
> | 2. `REVIEW` is a new `PHASES` member and a display refinement of IMPLEMENT: consumers that branch on stage use `workflow_phase.stage_of()` (`PHASE_STAGE = {"REVIEW": "IMPLEMENT"}`); `resume_point` stays 3-state.
> | 3. `lib/gate_ledger.py` gained, near the review section: `OBSERVATION_GATES`, `_review_cycle`, `review_hold_from_text`, `review_requested_from_text`, `review_approval_stale_from_text`, and `TaskGateState` fields `review_requested` / `review_hold` / `review_approval_stale`. If you add a reader next to `read_active_gates_profile_from_text`, expect nearby hunks from this landing when rebasing.
> | 4. `phase_from_screen` / `_QUESTION_HEADER_RE` now also accept Claude Code 2.1.348's `Ask · <Header>` widget, re-join wrapped `│` gutter lines, and pick the last anchor in reading order; `GateSummaryCache.phase_for` strips ANSI before composing when the pane awaits input.
> | 5. Follow-up t2563 (low) proposes deriving resume point and review cycle from one history parse in `phase_from_ledger_text`; it names t2285 as the coordinating task.

> **✉ note:t1925** id=2026-12-17T22:17:52Z.14a3a74c535622a7d3c41492 from=t1925 from_verified=yes at=2026-12-17T22:17:52Z base=b6ba28d6782caf9660a3ea1b40bc7ada47ed94da base_branch=main dirty=yes host=omg16
>
> | Advisory, written against b6ba28d67 (t1925): this commit changed
> | `.aitask-scripts/lib/workflow_phase.py` in the area t2285 is reworking.
> | 
> | - `phase_from_ledger_text(text, *, end_recorded=False)` gained a keyword-only
> |   `end_recorded` parameter. When it is true the function returns `DONE` before
> |   anything else. Callers pass `gate_ledger.workflow_end_recorded(...)`'s result
> |   (`phase_signal`, and the monitor's GateSummaryCache via `TaskInfo.workflow_done`).
> | - `PHASES` has a new `DONE` member, placed before `UNKNOWN`, with
> |   `PHASE_STAGE["DONE"] = "POSTIMPL"`, so `stage_of("DONE") == "POSTIMPL"`.
> | - A ledger that holds only `workflow_done` blocks (a record-only observation
> |   gate, written last on the Workflow End Complete path) now reads `UNKNOWN`,
> |   like no ledger (`gate_ledger.has_checkpoint_markers`).
> | 
> | If t2285 refines the ledger phase after `gl.resume_point_from_text`, keep the
> | `end_recorded` check first and the checkpoint-marker check before the ladder.
> | Treat `workflow_done` as an observation gate (`OBSERVATION_GATES`), not a
> | checkpoint. Line numbers may have moved; check the current file before you
> | rely on this.
