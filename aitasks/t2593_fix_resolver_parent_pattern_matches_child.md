---
priority: medium
effort: low
depends: []
issue_type: bug
status: Ready
labels: [task-archive, bash_scripts]
gates: [risk_evaluated]
anchor: 2503
followup_kind: upstream_defect
created_at: 2026-12-21 17:04
updated_at: 2026-12-21 17:04
---

## Origin

Spawned from t2517_1 during Step 8b review.

## Upstream defect

- `.aitask-scripts/lib/task_utils.sh:4209,4268,4317` — the `resolve_task_file` / `task_archive_bundle` / `resolve_plan_file` parent pattern `(^|/)t<N>_.*\.md$` also matches `t<N>/t<N>_<M>_*.md`, so a parent lookup in an archive can return a child task.

## Diagnostic context

Found while switching `aitask_revert_analyze.sh` to the shared numbered-then-legacy lookup in t2517_1. t2517_1 added `archive_parent_member_regex <prefix> <id>` (`^(\./)*<p><id>_([^0-9/][^/]*|[0-9]+([^0-9_/][^/]*)?)\.md$`) and `archive_child_member_regex` to `lib/archive_utils.sh`. `task_utils.sh` was out of that task's scope, so it still uses the old pattern.

## Suggested fix

Use `archive_parent_member_regex` in the three lookups. Add a regression: a parent held only in a lower archive while its child sits in a higher one must resolve to the parent.
