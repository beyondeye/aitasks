---
priority: medium
effort: medium
depends: []
issue_type: bug
status: Ready
labels: [git, testing]
gates: [risk_evaluated]
anchor: 2503
followup_kind: upstream_defect
created_at: 2026-12-21 16:55
updated_at: 2026-12-21 16:55
---

## Origin

Spawned from t2517_1 during Step 8b review.

## Upstream defect

- `.aitask-scripts/lib/task_utils.sh:4209,4268,4317` — the `resolve_task_file` / `task_archive_bundle` / `resolve_plan_file` parent pattern `(^|/)t<N>_.*\.md$` also matches `t<N>/t<N>_<M>_*.md`, so a parent lookup can return a child; switch to `archive_parent_member_regex`.
- `.claude/skills/aitask-revert/SKILL.md.j2:28` — the skill runs `aitask_zip_old.sh unpack` as "no-op if already on filesystem" (still true via `LOOSE_KEPT`) but does not explain the new `UNPACK_CONFLICT:`/exit 1 outcome, so a conflicted task surfaces only as a failed command.
- `.aitask-scripts/lib/archive_utils.sh:_lookup_numbered_then_legacy / _search_archive` — a listing failure is treated as a non-match and the lookup falls through to lower-precedence archives, so an unreadable numbered bundle can make `resolve_task_file` / `revert_analyze --find-task` return a stale legacy copy; distinguish it with `_archive_list_checked`.
- `.aitask-scripts/lib/task_utils.sh:1217,1147` — `ait_commit_paths_staging_untracked` records a path in `AIT_STAGED_BY_US` before its `add`; when that `add` fails, `ait_unstage_staged_by_us` runs `reset -- <path>`, which restores the index entry from HEAD and undoes a deletion another session had staged; record a path only after its `add` succeeds.
- `tests/test_atomic_task_file_writes.sh:579` — the `aitask_projects.sh` registry case blocks forever when the test's stdin is an open pipe (the script reads it); redirect its stdin from `/dev/null`.

## Diagnostic context

From t2517_1's Final Implementation Notes:

- The parent-pattern and lookup-fallthrough defects were found while switching `aitask_revert_analyze.sh` to the shared numbered-then-legacy lookup. t2517_1 added `archive_parent_member_regex` / `archive_child_member_regex` and `_archive_list_checked` in `lib/archive_utils.sh`, but left `task_utils.sh` (shared, out of scope) on the old pattern.
- `UNPACK_CONFLICT:<id>|<kind>|<loose files>|<archived copies>` (exit 1) and `LOOSE_KEPT:<path>` are new `zip-old unpack` outputs from t2517_1; the revert skill does not mention them yet. Editing the skill needs golden regeneration.
- The commit-helper reset was reproduced in `tests/test_zip_old.sh` W16f: a deletion staged after zip-old's manifest classification made the helper's `add` fail, and its cleanup then restored the index entry from HEAD.
- The stdin hang showed up only in a parallel `xargs` runner; with `< /dev/null` the test passes in about 2 s, and alone with an open pipe it hangs at the `aitask_projects.sh: registry rewrite` case.

## Suggested fix

Use `archive_parent_member_regex` in the three `task_utils.sh` lookups. Make the shared lookup tell a failed listing from a proven non-match. Move the `AIT_STAGED_BY_US+=` after a successful `add`. Document the two new unpack outputs in the revert skill, then regenerate the goldens. Give the test's `aitask_projects.sh` calls `< /dev/null`.
