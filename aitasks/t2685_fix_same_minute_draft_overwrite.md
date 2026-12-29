---
priority: medium
effort: low
depends: []
issue_type: bug
status: Ready
labels: [task-archive, bash_scripts]
gates: [risk_evaluated]
anchor: 2258
followup_kind: upstream_defect
created_at: 2026-12-29 15:45
updated_at: 2026-12-29 15:45
---

## Origin

Found while planning t2403 (contribution-import defects).

## Upstream defect

- `.aitask-scripts/aitask_create.sh:711` (`get_draft_filename`) and `:719` (`create_draft_file`) —
  a draft is named `draft_<YYYYMMDD_HHMM>_<task name>.md`, and the file is written with
  `ait_atomic_render`, which replaces an existing file. Two drafts with the same task name in the
  same minute therefore leave only the second one, without a message.

Read from the code, not run. A likely way to reach it: a batch issue import without `--commit`
(`--all`, `--range`) of two issues with the same title.

## Suggested fix

Give each draft its own name, for example with a counter suffix when the name is taken, and create
the file so that an existing one is never replaced, also when two processes run at once. Check what
reads the name: `--finalize`, `--finalize-all`, the interactive draft menu and the board.

## Verification

Create two drafts with the same name in one minute, one after the other and in parallel: both
exist with their own content, and both can be finalized. Control: the old code keeps one.
