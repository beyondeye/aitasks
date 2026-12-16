---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: low
depends: []
issue_type: bug
status: Done
labels: [task_metadata]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2523
followup_kind: upstream_defect
implemented_with: claudecode/opus5_5
created_at: 2026-12-15 00:09
updated_at: 2026-12-16 09:13
completed_at: 2026-12-16 09:13
---

## Origin

Spawned from t2523 during Step 8b review.

## Upstream defect

- `website/content/docs/tuis/board/_index.md` (Working with tasks, sync bullet) — "A sync first commits your uncommitted task changes, though it leaves some uncommitted" reads as self-contradictory to a new reader (fresh-reader test, 2 runs).
- `tests/test_screenshots_session_live.py::AgentsDatasetTests::test_the_shipped_multi_pane_recipes_replay` — fails on unmodified HEAD: the `sitrep_window` recipe's step 2 waits for `'harvest'`, which never appears within 30s.

## Diagnostic context

- The board overview page (`depth: main-concept`) went through two fresh-reader tests during t2523's documentation review. Both readers flagged the sync bullet as contradicting itself: it says a sync commits the uncommitted task changes and in the same sentence that it leaves some uncommitted, deferring which ones to the how-to page. The first reader also found that "select" means two things on that page: the single card under the cursor ("c commits the selected task") and the marked set ("select (mark) several cards"). Neither sentence was touched by t2523.
- The full Python suite failed `test_screenshots_session_live.py::AgentsDatasetTests::test_the_shipped_multi_pane_recipes_replay` on two runs. A control run of the same test in a detached scratch worktree at the then-current HEAD (before t2523's commit) failed identically: `FAILED:sitrep_window|step 2|'harvest' never appeared within 30s`. The other recipes in the batch staged normally. The sitrep work landing around then (t2416_3, sitrep TUI frozen-agent review key) is the likely place the window's text changed.

## Suggested fix

- Board page: say which task changes a sync leaves uncommitted, or drop the clause and leave the detail to the how-to link; use "mark" consistently for the multi-card selection.
- Screenshot recipe: check what the sitrep window now shows at step 2 and update the recipe's wait text (or the sitrep window, if `harvest` disappearing was unintended).

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-15T16:00:08Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-15T17:31:38Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-16T07:13:47Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:9ce87f8feb171b5f

> **✅ gate:risk_evaluated** run=2026-12-16T07:13:47Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2539/risk_evaluated_2026-12-16T07:13:47Z-risk_evaluated-a1.log`
