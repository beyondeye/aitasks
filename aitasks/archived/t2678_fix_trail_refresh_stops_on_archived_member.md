---
priority: medium
priority_changed_at: 1798551543826-537735cc
priority_reasons: [correctness_risk, user_facing]
priority_explanation: "Common: 11 of 19 hand-picked trails contain a finished task (2026-12-29). Updates succeed only by a workaround that treats finished tasks differently each time."
priority_verified_at: 2026-12-29 15:39
risk_code_health: low
risk_goal_achievement: low
effort: low
depends: []
issue_type: bug
status: Done
labels: [trails, skills]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 4a36c12bb96d.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2525
followup_kind: upstream_defect
implemented_with: claudecode/opus5_6
created_at: 2026-12-29 11:22
updated_at: 2026-12-31 12:58
completed_at: 2026-12-31 12:58
archival_id: arc_0ab1ef1ca0db2542
---

## Origin

Spawned from t2525_6 during Step 8b review.

## Upstream defect

- `.aitask-scripts/lib/trail_gather.py:1329 — /aitask-trail --refresh on a trail with scope task or ad_hoc stops with ERROR:unknown_task once a member is archived, because the replayed snapshot --scope task accepts active tasks only`

## Diagnostic context

A refresh replays the trail's stored member list with
`aitask_trail_gather.sh snapshot --scope task <ids...>`. The scan looks each id up among the active
tasks and reports `unknown_task` for the others, so one archived member stops the whole refresh.
Members get archived as a trail is worked through, so most such trails reach this state. Two real
trails (`trail-crew-runner` and `trail-artifacts-and-attachments`) both did: the previews in t2525_6
had to leave the archived member out by hand.

`--allow-archived-owner` covers only the owner of a trail, not its members.

## Suggested fix

Let a refresh continue when a stored member is archived, and report that member as finished, so that
the agent can treat it as landed. An id that exists nowhere should still be an error. Check the topic
scopes too, where an archived topic root may behave differently.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2525_6** id=2026-12-29T13:39:28Z.0d7b5bf87eec578b739fb5a4 from=t2525_6 at=2026-12-29T13:39:28Z base=75d702f30d29e72585e47e79db17cd00a66192fa base_branch=main dirty=yes host=omg16
>
> | Correction to this task's text, from the priority assessment on 2026-12-29. Advisory only; the counts are as of that day, so check them again when you plan.
> | 
> | 1. "Stops" is too strong. The gatherer does answer `ERROR:unknown_task` for the replayed member list (reproduced with the stored list of `trail-crew-runner`: `ERROR:unknown_task:aitasks#2028`). But refreshes still get done: agents appear to run the snapshot again without the archived tasks. The method note of `trail-gates-framework-landing` describes exactly that ("after dropping the newly-archived t1263, which the gatherer rejects under --scope task").
> | 
> | 2. It is common. 11 of the 19 trails with scope `task` or `ad_hoc` have at least one stored member of this project that is no longer an active task.
> | 
> | 3. The damage is that trails differ afterwards. Comparing the last four versions of three trails:
> |    - `trail-monitor-status-server` and `trail-shadow-review-loop` keep entries for tasks that left `generation.inputs` (21 and 29 such entries in the current versions).
> |    - `trail-parallel-git-and-sync` has no such entry: tasks that left the inputs left the waves too.
> |    I compared inputs and entries only. I did not check why each task left, or whether anything useful was lost.
> | 
> | 4. The intended result is already written down: Step 3.3 of `.claude/skills/aitask-trail/SKILL.md.j2` says that entries of completed or archived tasks "move to a landed presentation". The same step tells the agent to replay the complete stored member set, which the gatherer then rejects. So the fix probably needs to make the gatherer accept archived members there, and to say whether they stay in `generation.inputs`.

> **👁 note:read** id=2026-12-30T15:58:29Z.d20f0a0e12518cebaeda48c6 by=t2678 at=2026-12-30T15:58:29Z mode=explicit ids=2026-12-29T13:39:28Z.0d7b5bf87eec578b739fb5a4

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-30T20:54:04Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-30T21:13:05Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-31T10:57:13Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-31T10:58:05Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:f0355181ecbaf7f8

> **✅ gate:risk_evaluated** run=2026-12-31T10:58:05Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2678/risk_evaluated_2026-12-31T10:58:05Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-31T10:58:37Z status=pass attempt=1 type=human
>
> Note: archival:arc_0ab1ef1ca0db2542
