---
priority: medium-high
effort: low
depends: []
issue_type: bug
status: Ready
labels: [task-workflow, git]
gates: [risk_evaluated]
anchor: 600
followup_kind: upstream_defect
created_at: 2026-12-17 22:46
updated_at: 2026-12-17 22:46
---

## Origin

Spawned from t2537 during Step 8b review (split out of t2575).

## Upstream defect

- .aitask-scripts/aitask_archive.sh:613 — folded_task_kept reads status with the line reader (read_task_status), so archival deletes a folded child YAML reads as Implementing/Done under a quoted "status" key or a quoted "Done" value; should resolve the status from the YAML view and refuse deletion when it cannot be established

## Diagnostic context

Archival deletes the folded tasks of the task it archives, except those it must
keep: `folded_task_kept` (Implementing and Done are kept, reported with
`FOLDED_WARNING:<id>:<status>`). t2537 made this one shared rule for the
archive's checks and its cleanup, but the rule still reads `status` with
`read_task_status`, a line-oriented reader that matches only a plain
`status:` key with a plain value.

Reproduced in review round 5 of t2537: a folded child whose valid YAML
frontmatter has either

- a quoted key: `"status": Implementing`, or
- a quoted value: `status: "Done"`

is not seen as protected. The archival deletes it, emits
`FOLDED_DELETED:<id>:<path>` and commits the deletion. The original
(pre-t2537) code behaves the same, so this is pre-existing. The impact is loss
of a task that is still being worked on or already completed, recoverable only
from git history.

## Suggested fix

Resolve the protected status through the YAML view (for example the
`task_yaml` parser that `lib/frontmatter_keys.sh` already uses), and keep the
folded task — never delete it — whenever its status cannot be established
(unreadable frontmatter, parser unavailable, conflicting readers). Cover both
repros above, plus an unquoted control, in `tests/test_writer_refusal_callers.sh`
Part B (cases B7 already pin the plain Implementing/Done keep) or a dedicated
archive test. The rule is shared, so the checks and the cleanup change together.
