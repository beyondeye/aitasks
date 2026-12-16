---
priority: low
effort: medium
depends: []
issue_type: performance
status: Ready
labels: [gates, monitor]
anchor: 2536
followup_kind: review_finding
created_at: 2026-12-16 17:40
updated_at: 2026-12-16 17:41
---

`lib/workflow_phase.py:phase_from_ledger_text` derives the resume point, the
stale review approval and the review request's display freshness through three
independent readers, and each one parses the whole `## Gate Runs` history.
Measured on the t2536 task: two full history parses for an ordinary REVIEW or
POSTIMPL, three when a stale approval is followed by a fresh request, and four
across `GateSummaryCache` initialisation. File-identity caching bounds the cost,
so this is low priority.

Derive all three from one ordered history: parse `parse_gate_run_blocks` once
and compute the resume point and `gate_ledger._review_cycle` from that one
list, keeping `resume_point_from_text` and the three `*_from_text` readers as
public API with their current results.

Coordinate with t2285, which also edits `phase_from_ledger_text` (its
deferred-plan marker rule runs before the REVIEW refinement).

Acceptance: the same outputs for every row of
`tests/test_workflow_phase_review.py`'s LIFETIME table, and a parse-count test
showing one history parse per call.
