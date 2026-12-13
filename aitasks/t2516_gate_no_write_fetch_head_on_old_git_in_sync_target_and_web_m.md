---
priority: medium
effort: low
depends: []
issue_type: bug
status: Ready
labels: [task-workflow, skills]
anchor: 2464
followup_kind: upstream_defect
created_at: 2026-12-13 16:05
updated_at: 2026-12-13 16:05
---

## Origin

Spawned from t2486 during Step 8b review.

## Upstream defect

- `.aitask-scripts/aitask_merge_task.sh:393,455 — sync-target passes --no-write-fetch-head unconditionally, so "Sync now" always fails on git < 2.29 (Ubuntu Focal's 2.25.1, a documented install path)`
- `.aitask-scripts/aitask_web_merge.sh:340 — fetched_ref_sha passes --no-write-fetch-head unconditionally, so web-merge's remote verification always fails on git < 2.29`

Already owned elsewhere (cross-reference only, not part of this task):
- `.aitask-scripts/aitask_skill_rerender.sh` — remote rerender re-creates `task-workflow-remote*/related-task-discovery.md` (PRERENDER_ORPHAN) → t2493
- `.claude/skills/task-workflow/merge-broker.md` — successful repair round left uncommitted before cleanup → t2507

## Diagnostic context

t2486 moved `aitask_remote_drift_check.sh` onto the same run-private-ref fetch
pattern that `cmd_sync_target` uses (`--refmap=` + an explicit
`refs/heads/<b>:<private ref>` refspec + `--no-write-fetch-head`). In review it
turned out that `--no-write-fetch-head` only exists from git 2.29.
`website/content/docs/installation/linux.md:86-88` documents the curl install on
Ubuntu Focal, whose stock git is 2.25.1: git rejects the unknown option (exit
129), so on that path:
- `sync-target` always fails → the merge-target "Sync now" action never works;
- `fetched_ref_sha` always fails → web-merge's remote verification fails.
Both fail visibly (unlike the drift check, whose callers suppress
`FETCH_FAILED`), but they still fail every time.

t2486 solved it for the drift helper with a version gate,
`_drift_git_version` + `_drift_fetch_head_flag <version>` in
`aitask_remote_drift_check.sh`: pass the flag only when `git --version` parses
as ≥ 2.29; on older or unparseable versions omit it. FETCH_HEAD is then written
as before but never read, and `--refmap=` (git ≥ 2.1) still keeps the shared
tracking ref untouched. `tests/test_remote_drift_check.sh` Test 19e shows the
test pattern: a PATH git wrapper that reports 2.25.1 and exits 129 on
`--no-write-fetch-head`, plus unit checks of the gate (2.28.0, 2.29.0, 3.0,
`windows.1`, empty).

## Suggested fix

Share the version gate (e.g. move it into a small lib used by all three
scripts) and apply it at `aitask_merge_task.sh:393,455` and
`aitask_web_merge.sh:340`; add an old-git wrapper test for `sync-target` and for
`fetched_ref_sha`. Check that nothing reads FETCH_HEAD on those paths.
