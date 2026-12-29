---
priority: medium
priority_changed_at: 1798551543826-537735cc
priority_reasons: [correctness_risk, user_facing]
priority_explanation: "Common: 11 of 19 hand-picked trails contain a finished task (2026-12-29). Updates succeed only by a workaround that treats finished tasks differently each time."
priority_verified_at: 2026-12-29 15:39
effort: low
depends: []
issue_type: bug
status: Ready
labels: [trails, skills]
anchor: 2525
followup_kind: upstream_defect
created_at: 2026-12-29 11:22
updated_at: 2026-12-29 15:39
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
