---
priority: low
effort: low
depends: []
issue_type: chore
status: Ready
labels: [task_workflow, claudeskills]
gates: [risk_evaluated]
anchor: 2392
followup_kind: risk_mitigation
created_at: 2026-12-13 13:02
updated_at: 2026-12-13 13:02
---

## Origin

Risk-mitigation ("after") follow-up for t2493, created at Step 8d after implementation landed.

## Risk addressed

installed projects keep an inert copy of the old task-workflow/related-task-discovery.md

- Installed projects keep an inert copy of the old `.claude/skills/task-workflow/related-task-discovery.md` (additive install; nothing references it after the change) · severity: low

## Goal

t2493 moved `.claude/skills/task-workflow/related-task-discovery.md` to
`.claude/skills/aitask-fold/related-task-discovery.md`. Install and upgrade copy
files additively, so projects installed before the move keep the old file. It is
inert, because no skill references the old path any more, but it is dead weight
and could mislead a reader.

Add a FILE record for `.claude/skills/task-workflow/related-task-discovery.md`,
plus the SHA of every blob ever shipped at that path, to
`.aitask-scripts/retired_skills_manifest.txt`. Then upgrades prune the old copy
only when it is byte-identical to a shipped version, and keep a user-edited
copy. Add a case to `tests/test_prune_retired_skills.sh`: the pristine old file
is removed, a modified copy is kept, and the new `aitask-fold/` file is
untouched.

This was spawned rather than inlined because pruning is kept out of bug fixes.
