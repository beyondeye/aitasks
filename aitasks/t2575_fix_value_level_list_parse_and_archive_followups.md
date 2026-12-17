---
priority: medium
effort: medium
depends: []
issue_type: bug
status: Ready
labels: [task-workflow, git]
gates: [risk_evaluated]
anchor: 600
followup_kind: upstream_defect
created_at: 2026-12-17 22:32
updated_at: 2026-12-17 22:32
---

## Origin

Spawned from t2537 during Step 8b review.

## Upstream defect

- .aitask-scripts/aitask_update.sh:662 — value-level parse of children_to_implement keeps an inline comment in the last id (`[t81_2, t81_1] # pending` → `t81_1#pending` after a fold); same value-level gap as a block scalar on a modeled key (`priority: |`) and the key-identity collision (a key-like line inside a quoted value shadowing a real key of the same name passes the key-SET comparison at `.aitask-scripts/lib/frontmatter_keys.sh:100` and a rewrite corrupts the file)
- .aitask-scripts/aitask_archive.sh:613 — folded_task_kept reads status with the line reader (read_task_status), so archival deletes a folded child YAML reads as Implementing/Done under a quoted "status" key or a quoted "Done" value; should resolve the status from the YAML view and refuse deletion when it cannot be established
- .aitask-scripts/board/aitask_board.py:6707 — a successful cascade archive leaves the disposable child's task and plan files as staged deletions outside the archive script's scoped commit (pre-existing)
- .aitask-scripts/board/aitask_board.py:6736 — the archive's retained-folded-child warning (aitask_archive.sh:817) goes to stderr and the board's success path shows only "Archived <id> as superseded"; needs an explicit result record the board surfaces

## Diagnostic context

t2537 added a key-SET agreement preflight to the line-oriented writer
(`aitask_update.sh` + `lib/frontmatter_keys.sh`): it refuses a file whose
top-level keys YAML and the writer see differently. It deliberately compares
key sets only, so three value-level disagreements remain:

1. **Key-identity collision.** Repro (verified 2026-12-16):
   ```
   ---
   contributor: "x
   priority: high"
   "priority": low
   effort: medium
   ...
   ---
   ```
   YAML reads `priority='low'`, `contributor='x priority: high'`; the line
   parser sees `contributor`, `priority` (`high"`), no quoted key — identical
   key sets → AGREE. An unrelated `ait update --batch <id> --effort low` is
   accepted and rewrites `priority: high"`: the priority changes and the file
   no longer parses as YAML.
2. **Block scalar on a modeled key** (`priority: |`): both readers see the key,
   read the value differently.
3. **Inline comment in a child list** (review round 5): a parent with
   `children_to_implement: [t81_2, t81_1] # pending`; folding `t81_1` emits
   CHILD_REMOVED and commits `children_to_implement: [t81_2, t81_1#pending]`.

Archive (pre-existing, exposed by t2537's folded-task eligibility rule):
`folded_task_kept` (Implementing/Done are kept) reads `status` line-wise, so a
quoted `"status": Implementing` key or a quoted `"Done"` value lets the
archival delete a protected folded task (FOLDED_DELETED emitted and committed).

Board (review round 8): after a successful cascade archive (`_do_archive`), the
disposable child's task and plan files stay staged deletions in the shared
index, outside the archive commit; and when the archival keeps a folded child
because another task's file started listing it after the checks
(`handle_folded_tasks`, warning on stderr), the board reports plain success.

## Suggested fix

Value level: compare per-key positions/counts, or parse the writer's re-emitted
block with YAML and compare it with the original (as the integration glue does
for its four fields), not only the key set; strip inline comments in the list
parser. Archive: resolve the protected status through the YAML view and keep the
folded task when it cannot be established. Board: name the exact cascade
deletion paths in the scoped commit (with an unrelated-staged-entry control),
and emit an explicit archive result record (e.g. `FOLDED_KEPT:<id>:<parent>`)
that the board surfaces. These are separable; consider splitting into children
at planning.
