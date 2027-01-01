---
priority: low
priority_changed_at: 1798798400819-7bb06655
priority_reasons: [edge_case]
priority_explanation: "Needs an unusual shell setting or unwritable temporary space, and even then only the report is lost: the kept files stay protected."
priority_verified_at: 2027-01-01 12:13
effort: low
depends: []
issue_type: bug
status: Ready
labels: [skills, setup, install]
gates: [risk_evaluated]
anchor: 2365
followup_kind: upstream_defect
created_at: 2027-01-01 07:40
updated_at: 2027-01-01 12:13
---

## Origin

Spawned from t2381 during Step 8b review.

## Upstream defect

- `.aitask-scripts/lib/headless_prerenders.sh::_ait_headless_print_list — reads its list through a here-string; when bash backs it with a temporary file that cannot be written (BASH_COMPAT=50, a file-size limit), the preserved/issue report is lost while the paths stay protected (review round 3, concern 5, follow-up disposition): walk the list in shell, as the sync's protection loop does, and assert in H1 that a protected path and its reason stay visible`

## Diagnostic context

During t2381's review rounds, every list consumer in the delivery path that read
through a here-string or a process substitution was rewritten to capture the list
first (checking the producer's status) and walk it in shell, because a here-string
can be backed by a temp file (e.g. under `BASH_COMPAT=50`) and a failed one feeds the
loop nothing, silently. Test H1 in `tests/test_headless_prerender_delivery.sh`
reproduces that limit (with a control) for the classifier. `_ait_headless_print_list`,
which prints the "Pre-existing changes" / issue report, was left on a here-string.
Protection itself is unaffected; only the user-visible report can disappear.

## Suggested fix

Walk the list with the same newline split the sync's protection loop uses (or an
IFS=newline, noglob split with both restored), and extend H1 to assert a protected
path and its reason are still printed under the limit.
