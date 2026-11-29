---
priority: medium
effort: low
depends: []
issue_type: bug
status: Ready
labels: [sync, robustness]
gates: [risk_evaluated]
anchor: 2378
followup_kind: upstream_defect
created_at: 2026-11-29 17:31
updated_at: 2026-11-29 17:31
---

## Origin

Spawned from t2378 during Step 8b review.

## Upstream defect

- `.aitask-scripts/aitask_task_commit.sh:80 — paths are passed to git as ordinary (glob) pathspecs, so a path containing '*', '?' or '[' also matches siblings; callers must set GIT_LITERAL_PATHSPECS=1 (aitask_metadata_commit.sh:106-178 has the same shape)`

## Diagnostic context

t2378 added recovery advice for task-data files that no session owns
(`ait_ownerless_recovery_hint` in `lib/task_utils.sh`, used by the guarded
claim's refusal report and by `aitask_sync.sh`'s ownerless message). During its
review a scratch repository showed that shell quoting alone does not make a
path literal for git: a quoted filename `a*b` passed after `--` also selected
`axb`. Neither `aitask_task_commit.sh` nor `aitask_metadata_commit.sh` sets
literal pathspec matching, so every `git ls-files` / `status` / `add` /
`commit` call they make with a caller's path globs. t2378 worked around it in
its advice text by prefixing each suggested command with
`GIT_LITERAL_PATHSPECS=1` (the helpers use no pathspec magic, checked with a
grep for `:(`). Every other caller of these helpers still passes glob
pathspecs. Task and plan file names are framework-generated and normally free
of glob characters, so the risk is limited to hand-named files.

## Suggested fix

Have both helpers export `GIT_LITERAL_PATHSPECS=1` for their own git calls
(the `:(literal)` prefix would break their `aitasks/` scope check). Add a test
that commits a path containing `*` next to a sibling the glob would match, and
asserts that only the named path is committed.
