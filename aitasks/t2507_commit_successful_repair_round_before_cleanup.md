---
priority: medium
effort: medium
depends: []
issue_type: bug
status: Ready
labels: [task-workflow, skills]
anchor: 2464
followup_kind: upstream_defect
created_at: 2026-12-13 10:42
updated_at: 2026-12-13 10:42
---

## Origin

Split out of t2486 at planning (the user chose to fix t2486's items 1 and 2 there
and spawn this one as a standalone task). Originally found in t2465's Step 8b
review.

## Upstream defect

Step 9's archival path after a **successful** repair round has no defined commit
of the repair edits before `cleanup --task-complete` / `finish`. The edits stay
uncommitted in the shared repository root, so the next task's `begin` refuses
the root with `DIRTY_TREE`.

## Diagnostic context

- `.claude/skills/task-workflow/merge-broker.md` `## Re-entry — release decision`.
  The "`fail` caused by this task" row re-runs verification **while holding** the
  merge reservation; the fixes made in a round are edits in the shared root,
  where the output branch is checked out with the merge commit.
- t2465 added `## Repair hand-off` (`aitask_merge_task.sh handoff-repair`). It
  moves repair edits out of the root into the task worktree, but **only on the
  in-flight rows** (fix bound reached, `error`/`blocked:`/`pending`,
  `gates_rc` nonzero).
- When a re-run round makes verification pass, the flow takes the archival row
  ("all `pass`/`skip`" → `## Exit — cleanup and release`: `cleanup
  --task-complete` → `finish` → archive). Nothing commits the repair edits on
  that path: `cleanup` deletes `aitask/<task_name>` and its worktree, and
  `finish` releases the mutex with the root still dirty.
- The same gap applies to the legacy build path:
  `build-verification.md` fix rounds that end in a pass.

## Coordination

- **t2466 item 13** (merge-broker `release` verb, `--outcome complete|inflight
  [--repair-paths …]`) says this fix "may land here". Decide at planning whether
  this task lands first, as a procedure fix that item 13 then absorbs into its
  `complete` outcome, or whether it is folded into t2466. If it lands first,
  leave a note on t2466 saying how, so item 13 keeps it.
- t2467 (merge-broker slimming) edits the same sections.

## Suggested fix

On the archival row reached after ≥1 repair round, commit the repair edits
**on the output branch in the root, path-scoped and while the reservation is
held**, before `cleanup --task-complete`. Use a code commit naming every edited
path (`<issue_type>: Fix … found in merge verification (t<id>)`, never a bare
`git commit`). Surface it to the user, because it is code that landed after the
Step 8 review. Alternatively, route it through a broker verb that commits and
verifies the root is clean. Cover it with a test in
`tests/test_merge_lock_broker.sh` or the rendered-verdicts test.
