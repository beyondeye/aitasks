---
priority: low
effort: low
depends: []
issue_type: bug
status: Ready
labels: [bash_scripts]
gates: [risk_evaluated]
anchor: 2170
followup_kind: upstream_defect
created_at: 2026-12-22 16:38
updated_at: 2026-12-22 16:38
---

## Origin

Spawned from t2170 during Step 8b review.

## Upstream defect

- `.aitask-scripts/aitask_update.sh:1556-1558` — `handle_child_task_completion` prints `$parent_num`, which is unset in that function, so the messages read "Updated parent t - remaining children…" (and abort under `set -u`)

## Diagnostic context

`handle_child_task_completion <task_id> <new_status>` gets the parent file from `parent_rewrite_target`, rewrites the parent's `children_to_implement`, and then reports:

- `success "All children of t$parent_num are complete! Parent can now be completed."`
- `info "Updated parent t$parent_num - remaining children: $new_children"`

No `parent_num` is set in that function. Its only definition is a `local` inside `resolve_task_file`, so it is empty when these lines run. The parent id is printed blank, and a caller running under `set -u` dies on the expansion after the parent was written. t2170's interactive-save tests hit this and had to run their sourced session with `set +u`.

## Suggested fix

Derive the id locally (`local parent_num="${task_id%%_*}"`, as the `not found` warning a few lines above already does), and cover both messages in a test that runs under `set -u`.
