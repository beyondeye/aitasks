---
priority: medium
effort: high
depends: []
issue_type: refactor
status: Ready
labels: [task-workflow, skills]
gates: [risk_evaluated]
anchor: 2464
created_at: 2026-12-10 10:09
updated_at: 2026-12-10 10:09
---

## Goal

Collapse the Step 9 release sequencing in `merge-broker.md` (verification
outcomes ~76, repair hand-off ~80, exit ~22, cleanup/finish/abort verdict
sections) into one broker verb, and let the broker print next-step text so the
~50 short per-verdict "display and stop" sections can shrink to a table.
Estimated saving ~200 procedure lines.

Do this child LAST and alone: it touches the merge mutex every Step 9 merge
depends on.

## Approach

- `aitask_merge_task.sh release <task_id> --outcome complete|inflight
  [--repair-paths …]`: inflight → `handoff-repair` (when paths are named) then
  `finish`, never cleanup; complete → `cleanup --task-complete` then `finish`.
  One result line; any refusal keeps the lock held and says where edits are
  (same guarantees as t2465's `handoff-repair`).
- Add a `NEXT:` line to verdicts whose only action is "display and stop", and
  replace those sections with a table row.
- Also close t2486's fourth item if not already done there: commit a
  successful repair round's edits before cleanup.

## Verification

Baseline `test_merge_lock_broker.sh`, `test_merge_lock_concurrency.sh`,
`test_merge_broker_rendered_verdicts.sh` before editing. Keep the I5/I5b
invariants (no cleanup unless archival). New cases: in-flight release with
repair edits; complete release; refusal at each stage keeps the lock.
