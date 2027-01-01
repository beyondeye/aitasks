---
priority: medium-low
priority_changed_at: 1798487911332-42ef6bd4
priority_reasons: [edge_case, enables_planned]
priority_explanation: "No text is lost: an edit made during the seconds of a final merge is committed under the merge's message, as ordinary task updates and archiving do today. No task uses such a merge yet. Must be done before the mode is switched on (t2510_9), which still waits for four other tasks (2026-12-28)."
priority_verified_at: 2026-12-28 21:58
effort: medium
depends: [t2510_5]
issue_type: bug
status: Implementing
labels: [task-workflow, git]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 4a36c12bb96d.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 600
followup_kind: review_finding
created_at: 2026-12-28 17:43
updated_at: 2027-01-01 12:17
---

## Context

The final merge of a parent with an integration branch (t2510_5) records its landing in the parent's task file, in the field `integration_landing`. Every write of that record goes through `write_landing` in `.aitask-scripts/aitask_integration.sh`, which calls `aitask_update.sh --batch <parent> --integration-landing … --commit`. That commits the whole task file as it stands at that moment.

`final-land` checks once, before the first write, that the file has no uncommitted edits by a person (`only_record_edits`). An edit that arrives later is committed under the record's message.

Found and reproduced in the last review of t2510_5: an uncommitted `aitask_update.sh --batch <parent> --description …` made after the fast-forward was committed together with the `landed` record. The user deferred the fix to this task. The feature is behind `AIT_INTEGRATION_PREVIEW=1`; t2510_9 (activation) depends on this task.

## What to change

A landing-record commit contains the record and what the framework itself left in the file, and nothing else.

- Reuse the guarded commit of `aitask_gate_record.sh` (`record_guarded`) and `lib/gate_record_candidate_check.sh`. It hashes the content the writer produced and commits with `git commit --only --edit`, where the check runs as the editor and aborts unless the commit candidate is exactly that content and file mode.
- Validate unrelated edits under the existing writer locks of the task file, and capture the intended content before the lock is released.
- Refuse a commit candidate that changed after the capture. The other edit stays in the file, untouched and uncommitted.
- Keep the evidence for recovery. After a refusal the last commit still holds the earlier record, and `reconcile` must be able to settle it. The existing answers already describe these states: `LANDED_UNRECORDED`, `RECORD_NOT_COMMITTED`, `RECORD_NOT_CLEARED`, `INTENT_NOT_RECORDED`, `TASK_FILE_EDITED`.
- Cover every caller of `write_landing`: `intent`, `landed` and the clearing in `final-land`, and the three in `reconcile`, which `aitask_create.sh` also calls while it holds the child lock.

## What counts as unrelated

`written_by_people` in `aitask_integration.sh` already separates the two. The record, `updated_at`, the `active_gates` fields and the entries of `## Gate Runs` may go along, because gate runs leave them uncommitted. Everything else is somebody's edit.

## Out of scope

- No redesign of ordinary task commits (`aitask_update.sh --commit`, `aitask_task_commit.sh`).
- No new locks, no further verification rounds, no change to the merge or approval rules.

## Verification

Extend `tests/test_integration_final_merge.sh` (group `mutex` holds the related cases; `AIT_TEST_BEFORE_UPDATE` and `AIT_INTEGRATION_LAND_HOOK` run commands between the steps):

- an uncommitted description edit after the fast-forward: it is not in the record's commit, its text is still in the file, the answer names the state, and after the edit is committed `reconcile` settles the record;
- the same for `intent`, for the clearing, and for each write in `reconcile`;
- an edit between the capture and the commit is refused, not committed;
- a new gate record beside the landing record is still committed with it;
- `tests/test_integration_undeclared_paths.sh` and the gate recorder's own tests stay green.
