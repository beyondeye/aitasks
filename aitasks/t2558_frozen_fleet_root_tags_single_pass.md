---
priority: low
effort: low
depends: []
issue_type: refactor
status: Ready
labels: [frozen_agents, monitor]
anchor: 2462
followup_kind: review_finding
created_at: 2026-12-16 12:43
updated_at: 2026-12-16 12:43
---

## Problem

In `.aitask-scripts/monitor/frozen_fleet_dialog.py`, `parse_census` computes the
root tags twice: it calls `root_labels(pairs)`, which calls `root_tags(pairs)`
internally, and then calls `root_tags(pairs)` again to fill `CensusRoot.tag`.
Since t2462_3's final review round, the dialog's root rows use
`visible_root_headers` and no longer read `CensusRoot.tag`. Only the outcome
report's label (`CensusRecord.root_label`, built from the tags) and the tests
use it.

No behaviour is affected. This is routine cleanup.

## Wanted

- Compute the tags once in `parse_census`, e.g. have `root_labels` take the
  tags, or derive the labels from a single `root_tags` result.
- Drop the stored `CensusRoot.tag` field if nothing but tests reads it, and
  move those tests onto `root_tags` / `root_labels` directly.

## Verification

- `python3 -m pytest tests/test_frozen_fleet_dialog.py` passes, including the
  two-root collision tests for the report and the rendered headers.
