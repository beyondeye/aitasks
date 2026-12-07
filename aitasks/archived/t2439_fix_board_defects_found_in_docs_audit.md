---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: low
depends: []
issue_type: bug
status: Done
labels: [board, tui]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2258
followup_kind: upstream_defect
implemented_with: claudecode/opus5_5
created_at: 2026-12-07 09:52
updated_at: 2026-12-07 17:15
completed_at: 2026-12-07 17:15
---

## Origin

Spawned from t2258_15 (TUIs audit: board) during Step 8b review. Each item was
found while checking the board documentation claim by claim against the code.

## Upstream defect

- `.aitask-scripts/board/aitask_board.py:5150-5152` — the command palette's "Sync with Remote" (`:1939`) runs `action_sync_remote`, which on a focused In-Flight card records a human-gate sign-off (`_record_focused_human_gate("pass")`) with no confirmation instead of syncing; the palette dismisses before running the command (Textual `command.py`: `dismiss()` then `call_later(command)`), so focus is back on the card
- `.aitask-scripts/board/board_detail_screen.py:280-288` — with several Verifies entries the picker reuses DependencyPickerScreen, whose remove action on a not-found entry calls `_remove_dep_from_task` (`:1083-1088`) and edits `depends`, not `verifies`
- `.aitask-scripts/board/board_task_manager.py:779` — `git status --porcelain -- aitasks/` runs without `-uall`, so a new task file in an untracked directory (`?? aitasks/t130/`) is skipped: a parent's first uncommitted child gets no modified marker and cannot be committed with `c`
- `.aitask-scripts/board/aitask_board.py:2731-2735` — comment says `r` is the By-Trail refresh launch; it is `R`
- `.aitask-scripts/board/aitask_board.py:4384` — on-screen move-refusal messages (also `:5688`) carry an internal task id, `(t1243_11)`

(A sixth item, `website/content/docs/commands/codeagent.md:305` still saying
`task-pick`, belongs to t2258_6 and was sent there as a note, not here.)

## Diagnostic context

The board docs now describe the current behaviour of each item and must be
updated with any fix:
- `website/content/docs/tuis/board/how-to.md` "How to Sync with Remote" step 1
  and `reference.md` (the In-Flight sign-off paragraph) warn that the palette's
  Sync with Remote signs off a gate on a focused In-Flight card.
- `reference.md` "Modified tasks" says a new task file inside a directory git
  does not track yet is not marked modified; the Revert paragraph relies on it.
- `reference.md` quotes the move-refusal message including `(t1243_11)`
  (`tests/test_board_reference_doc_literals.py` may pin it).

## Suggested fix

- Palette sync: make `action_sync_remote` sign off only when invoked by the `s`
  key (a separate action for the In-Flight `s` binding), so the palette entry
  always syncs; or ask for confirmation before recording the sign-off.
- Verifies picker: give the multi-entry Verifies picker its own remove handler
  that edits `verifies`.
- Status scan: add `-uall` (or `--untracked-files=all`) to the porcelain call.
- Comment and message: correct the comment; drop the internal id from the
  user-facing messages and update the reference quote with it.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-07T09:46:36Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-07T13:26:50Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-07T15:15:32Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:9256054cb1986ca5

> **✅ gate:risk_evaluated** run=2026-12-07T15:15:32Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2439/risk_evaluated_2026-12-07T15:15:32Z-risk_evaluated-a1.log`
