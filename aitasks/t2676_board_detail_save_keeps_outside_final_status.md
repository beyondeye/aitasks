---
priority: low
priority_changed_at: 1798541676581-6fb3729b
priority_reasons: [edge_case, correctness_risk]
priority_explanation: "Needs a status edit in an open board window at the moment another session finishes or merges the same task. Older behaviour, no real case known."
priority_verified_at: 2026-12-29 12:54
effort: low
depends: []
issue_type: bug
status: Ready
labels: [aitask_board]
anchor: 2525
followup_kind: review_finding
created_at: 2026-12-29 11:06
updated_at: 2026-12-29 12:54
---

In the board's task detail dialog, `save_changes()` reloads the task file and then writes every
edited field over it. If another session changed the status in the meantime, a pending status
edit replaces it without notice.

Seen in the review of t2525_6: select `Editing`, let another session write `status: Folded` with
`folded_into: 9000`, then save. The file ends with `status: Editing` and `folded_into: 9000`
still in it. The behaviour is older than t2525_6. After such a save the dialog is now built again
from the file, but the outside status is already lost by then.

## Wanted

- A status that another session set to `Done` or `Folded` survives the save.
- The user is told that their status edit was not applied, and why. Other edits made in the same
  save must not disappear silently.

## Where

- `.aitask-scripts/board/board_detail_screen.py`: `TaskDetailScreen.save_changes()`. It already
  compares the reloaded task with `_shown`, the state that the rows were built from.
- `tests/test_board_detail_screen.py`: `PriorityRecordTests` has a helper for changing the file
  behind an open dialog.
