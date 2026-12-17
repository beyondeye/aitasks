---
priority: medium
effort: low
depends: []
issue_type: bug
status: Ready
labels: [task_workflow]
gates: [risk_evaluated]
anchor: 1913
followup_kind: upstream_defect
created_at: 2026-12-18 00:14
updated_at: 2026-12-18 00:23
---

## Origin

Spawned from t1925 during Step 8b review. The unrelated frozen-agents dialog
colour defect that was first listed here moved to t2581.

## Upstream defect

- `.aitask-scripts/aitask_archive.sh:229-232` — `archive_metadata_update`'s `updated_at` / `completed_at` rewrite is not frontmatter-bounded: a body line starting `updated_at:` is rewritten and gets a `completed_at:` line inserted after it

## Diagnostic context

t1925 made the archive script stamp `archival_id` inside a frontmatter-bounded
awk pass (`archive_set_status_done`), which replaced the old unbounded
`sed_inplace "s/^status: .*/status: Done/"`. Its body-preservation fixture in
`tests/test_workflow_done_record.sh` (an archived task whose body carries
example `archival_id:` / `updated_at:` lines) showed the neighbouring
`updated_at` rewrite (`sed_inplace "s/^updated_at: .*/…/"`) and the
`completed_at` insertion that follows it still match body lines. The fixture
was narrowed to avoid them, and the defect was left for this task.

## Suggested fix

Fold the `updated_at` rewrite and the `completed_at` insertion into the same
frontmatter-bounded awk pass as `archive_set_status_done` (or bound them with
the same `---` range), and add a body-preservation assertion to the archive
tests (the `tests/test_workflow_done_record.sh` fixture can then use a body
`updated_at:` line again).
