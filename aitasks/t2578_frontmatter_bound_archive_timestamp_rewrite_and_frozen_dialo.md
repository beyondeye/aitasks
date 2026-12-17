---
priority: medium
effort: low
depends: []
issue_type: bug
status: Ready
labels: [monitor, task_workflow]
gates: [risk_evaluated]
anchor: 1913
followup_kind: upstream_defect
created_at: 2026-12-18 00:14
updated_at: 2026-12-18 00:14
---

## Origin

Spawned from t1925 during Step 8b review.

## Upstream defect

- `.aitask-scripts/aitask_archive.sh:229-232` — `archive_metadata_update`'s `updated_at` / `completed_at` rewrite is not frontmatter-bounded: a body line starting `updated_at:` is rewritten and gets a `completed_at:` line inserted after it
- `.aitask-scripts/monitor/frozen_fleet_dialog.py:64` — `"bold bright_blue"` is a Rich colour name Textual cannot parse, so the style is silently inert; fails `tests/test_textual_markup_colours.py::test_no_unparsable_style_token_outside_the_waivers`

## Diagnostic context

t1925 made the archive script stamp `archival_id` inside a frontmatter-bounded
awk pass (`archive_set_status_done`), which replaced the old unbounded
`sed_inplace "s/^status: .*/status: Done/"`. Its body-preservation fixture in
`tests/test_workflow_done_record.sh` (an archived task whose body carries
example `archival_id:` / `updated_at:` lines) showed the neighbouring
`updated_at` rewrite (`sed_inplace "s/^updated_at: .*/…/"`) and the
`completed_at` insertion that follows it still match body lines. The fixture
was narrowed to avoid them, and the defect was left for this task.

The second defect showed up in t1925's full Python-suite run: the only
non-flaky failure was `test_textual_markup_colours`, pointing at the
`"gone": "bold bright_blue"` style in `frozen_fleet_dialog.py` (added by
t2570, commit 7fb93df56). It predates t1925 and is unrelated to it.

## Suggested fix

- Archive: fold the `updated_at` rewrite and the `completed_at` insertion into
  the same frontmatter-bounded awk pass as `archive_set_status_done` (or bound
  them with the same `---` range), and add a body-preservation assertion to the
  archive tests.
- Frozen dialog: replace `bright_blue` with a hex colour Textual parses (e.g. a
  value from the monitor palette) and confirm `test_textual_markup_colours`
  passes.
