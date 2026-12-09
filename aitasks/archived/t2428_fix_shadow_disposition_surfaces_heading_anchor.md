---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: low
depends: []
issue_type: bug
status: Done
labels: [shadow, testing]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 4a36c12bb96d.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2419
followup_kind: upstream_defect
implemented_with: claudecode/opus5_5
created_at: 2026-12-04 14:49
updated_at: 2026-12-09 18:22
completed_at: 2026-12-09 18:22
---

## Origin

Spawned from t2419 during Step 8b review.

## Upstream defect

- `tests/test_shadow_disposition_surfaces.py:73 — anchors on a "### Review the implementation" heading in website/content/docs/workflows/shadow-agent.md that t2258_11 (3f3727f75) changed to "##"; 2 tests fail at HEAD, independent of t2419`

## Diagnostic context

While running the shadow suites for t2419, `python3 -m pytest tests/test_shadow_disposition_surfaces.py`
failed two tests (`test_every_site_lists_all_three_dispositions`,
`test_no_site_carries_a_two_value_enumeration`) with or without t2419's changes. The
site table at line 73 pairs `WEBSITE` with the anchor `"### Review the implementation"`.
t2258_11 (`3f3727f75`, "Audit and restructure the review and quality workflow pages")
promoted that section of `website/content/docs/workflows/shadow-agent.md` to a `##`
heading, so the anchor no longer matches and the guard reads the wrong span (or none).

## Suggested fix

Point the anchor at the current heading (`## Review the implementation`), or match the
heading text regardless of level. Then confirm the disposition sentence the guard looks
for still appears in that section of the page, and that the test fails if it is removed.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-09T12:37:12Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-09T15:45:04Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-09T16:22:53Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:7546883de54062a1

> **✅ gate:risk_evaluated** run=2026-12-09T16:22:53Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2428/risk_evaluated_2026-12-09T16:22:53Z-risk_evaluated-a1.log`
