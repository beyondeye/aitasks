---
priority: medium
effort: low
depends: []
issue_type: bug
status: Ready
labels: [docs]
anchor: 2525
followup_kind: upstream_defect
created_at: 2026-12-29 11:22
updated_at: 2026-12-29 11:22
---

## Origin

Spawned from t2525_6 during Step 8b review.

## Upstream defect

- `website/content/docs/skills/aitask-pick/_index.md:21 — says Codex finishes the workflow by itself, while line 34 of the same page says that it does not`

## Diagnostic context

The documentation review of t2525_6 found two statements that contradict each other:

- Line 21 (the Codex CLI note): Codex carries the workflow through implementation, commit and archive
  on its own; a prompt is needed only if it stops short.
- Line 34 (step 10, "Post-implementation"): in Codex wrappers you will most of the time need to
  continue to this phase explicitly.

t2525_6 did not check which of the two describes the current behaviour.

## Suggested fix

Find out what Codex does with the question server that `ait setup` registers, keep the correct
statement in one place, and remove the other. Look for the same sentence on other skill pages.
