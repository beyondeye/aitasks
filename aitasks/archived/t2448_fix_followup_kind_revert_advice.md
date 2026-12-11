---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: low
depends: []
issue_type: bug
status: Done
labels: [board, tui]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 4a36c12bb96d.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2258
followup_kind: upstream_defect
implemented_with: claudecode/opus5_5
created_at: 2026-12-07 15:27
updated_at: 2026-12-11 11:47
completed_at: 2026-12-11 11:47
---

## Origin

Spawned from t2439 during Step 8b review.

## Upstream defect

- `.aitask-scripts/board/board_detail_screen.py:829` (`FollowupKindField` blocked
  message) — "Save or revert your pending changes first" advises Revert, which
  runs `git checkout` on the file (discarding unrelated unstaged changes) and is
  disabled when the only changes are pending in the form; pinned by
  `tests/test_board_detail_followup_kind.py:378`.

## Diagnostic context

t2439 added a pending-edit guard to the Depends/Verifies removal paths in Task
Detail (`_removal_blocked` in `board_detail_screen.py`). Plan review rejected
"revert" in that warning: Task Detail's **Revert** runs `git checkout` on the
task file, so it discards unrelated unstaged changes on disk, and it can be
disabled when the only changes are the ones pending in the form. t2439's warning
therefore says "Save your pending changes first, or close and reopen Task Detail
to discard them". `FollowupKindField`, which consults the same
`TaskDetailScreen.has_unsaved_edits()`, still gives the old "Save or revert"
advice.

## Suggested fix

Reuse t2439's wording (or `_removal_blocked`'s message shape) in
`FollowupKindField`'s blocked notice, update the pinned assertion at
`tests/test_board_detail_followup_kind.py:378`, and check the board reference
page for any doc text quoting the old message.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-09T15:48:40Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-11T09:44:31Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-11T09:47:50Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:ee50179bcd7c3092

> **✅ gate:risk_evaluated** run=2026-12-11T09:47:50Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2448/risk_evaluated_2026-12-11T09:47:50Z-risk_evaluated-a1.log`
