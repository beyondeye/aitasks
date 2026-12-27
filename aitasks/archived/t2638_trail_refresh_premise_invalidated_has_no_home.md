---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: low
depends: []
issue_type: bug
status: Done
labels: [trails, skills]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2525
followup_kind: upstream_defect
implemented_with: claudecode/opus5_6
created_at: 2026-12-24 18:40
updated_at: 2026-12-27 10:53
completed_at: 2026-12-27 10:53
archival_id: arc_af2584768566f085
---

## Origin

Spawned from t2525_8 during Step 8b review.

## Upstream defect

- `.claude/skills/aitask-trail/SKILL.md.j2` (refresh, Step 3.3 and Step 3.5) — Step 3.3 tells the agent to record a disproved premise as a `premise_invalidated` entry in `freshness.drift_reasons`, but Step 3.5 writes `freshness.state: "current"` with the consumed reasons removed, and the schema describes that list as empty when the state is current, so the fact has nowhere to go

## Diagnostic context

Reported by fresh agents that followed the rendered refresh flow in the live trials of t2525_8. Following both steps drops the evidence for the disproved premise from the version that is written. The text predates t2525_8.

## Suggested fix

Decide where the fact should be kept, then make both steps say the same. One option is to treat it as consumed by the refresh, like every other drift reason: show it in the diff-style summary, and state it in the affected wave's narrative or the entry's `caveats`. Regenerate the goldens and update the contract test and `aidocs/implementation_trail_design.md` if they describe the old behaviour.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-27T07:00:07Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-27T07:05:27Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-27T08:53:05Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-27T08:53:24Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:a7c30fdc812da57a

> **✅ gate:risk_evaluated** run=2026-12-27T08:53:24Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2638/risk_evaluated_2026-12-27T08:53:24Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-27T08:53:52Z status=pass attempt=1 type=human
>
> Note: archival:arc_af2584768566f085
