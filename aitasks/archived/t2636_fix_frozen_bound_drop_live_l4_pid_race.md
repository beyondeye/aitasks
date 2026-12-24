---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: low
depends: []
issue_type: bug
status: Done
labels: [testing, tmux]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2584
followup_kind: upstream_defect
implemented_with: claudecode/opus5_6
created_at: 2026-12-23 19:13
updated_at: 2026-12-24 19:15
completed_at: 2026-12-24 19:15
archival_id: arc_fdfcf3c869c084a5
---

## Origin

Spawned from t2584_2 during Step 8b review.

## Upstream defect

- `tests/test_frozen_bound_drop_live.sh:228 — L4 fails on unmodified HEAD too: it got tmux's own command line instead of 'sleep 2', apparently reading the pane pid's command before tmux execs the launched one`

## Diagnostic context

Seen while re-verifying t2584_2, which changed `lib/agent_freeze.py`. The test failed in all three runs on 2026-12-23: twice with that change, and once in an export of the commit before it (`git archive HEAD`). Each time 30 of 31 checks passed and only L4 failed:

    FAIL: L4: the reported pid is the launched command (expected 'sleep 2', got '/usr/bin/tmux new-session -d -s p sleep 3000')

L4 reads `ps -o args= -p "$pid"` once. The cause (the forked child has not exec'd yet) is inferred from the output, not proven. L5, which checks that the pid is that pane's, passed.

## Suggested fix

Confirm the cause first. If it is the fork/exec window, poll for the expected command with a bounded wait instead of reading it once, and keep a wrong pid failing.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-24T16:50:27Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-24T16:51:32Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-24T17:14:02Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-24T17:15:32Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:df1939b4adbb54ff

> **✅ gate:risk_evaluated** run=2026-12-24T17:15:32Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2636/risk_evaluated_2026-12-24T17:15:32Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-24T17:15:47Z status=pass attempt=1 type=human
>
> Note: archival:arc_fdfcf3c869c084a5
