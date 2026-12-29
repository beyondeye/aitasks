---
priority: low
priority_changed_at: 1798541676109-39564396
priority_reasons: [edge_case]
priority_explanation: "Needs a failing lookup of a task's parts. That was only simulated in a review; no real failure is known."
priority_verified_at: 2026-12-29 12:54
effort: low
depends: [t2525_6]
issue_type: bug
status: Ready
labels: [aitask_pick]
anchor: 2525
followup_kind: review_finding
created_at: 2026-12-29 11:06
updated_at: 2026-12-29 12:54
---

The filtered list of `/aitask-pick` (Step 2a, used when a priority filter is chosen) asks
`aitask_query_files.sh has-children` about each parent row and leaves the row out on a
`HAS_CHILDREN:` answer. Every other answer lets the row in. When the helper fails, the answer
is empty, so a parent with pending children appears as if it could be picked, and the command
still ends with exit status 0.

Seen in the review of t2525_6 with a simulated failed lookup: the normal command returned only
the Ready child, the failed one returned the child and its parent.

## Wanted

- Let a parent row in only after an explicit `NO_CHILDREN` answer.
- Report a failed lookup, so that a short or empty list is not read as "nothing matches".

## Where

- `.claude/skills/aitask-pick/SKILL.md.j2`, the command block in Step 2a and the last bullet of
  that part ("No row"). Regenerate the three goldens.
- `tests/test_ls_display_and_filters.sh` runs the command from the skill text; add a case with a
  failing `has-children`. `tests/test_skill_render_aitask_pick.sh` pins parts of the wording.
