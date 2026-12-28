---
priority: medium-low
priority_changed_at: 1798467253444-29a54a87
priority_reasons: [correctness_risk, user_facing]
priority_explanation: "A saved explanation can wrongly say that a task is still waiting. Rare so far: none of the 10 saved before 2026-12-28 mentions another task's progress. A small fix may be enough."
priority_verified_at: 2026-12-28 16:14
effort: low
depends: []
issue_type: bug
status: Ready
labels: [sitrep, shadow]
gates: [risk_evaluated]
anchor: 2525
followup_kind: upstream_defect
created_at: 2026-12-28 15:16
updated_at: 2026-12-28 16:14
---

## Origin

Spawned from t2525_2 during Step 8b review.

## Upstream defect

- `.aitask-scripts/lib/plain_words_store.py:122 — a saved plain-words description reads "fresh" although a related task it describes changed, for example a blocker that is now done`

## Diagnostic context

Freshness is a digest of the task's own text and plan. A description also states facts about
other tasks ("this cannot start yet, the new sync is still being built"). In the live trials of
t2525_2 the blocker finished and `facts` still answered `DESCRIPTION:<id>|fresh|show`, and
`prepare` said "It is up to date". The agents noticed and worded their question around it, but
the false text stayed in the store, for the shadow's `>t` as well.

The status of the tasks in `depends` is the smallest input that would have caught every case seen.

## Suggested fix

Either let the basis include the status of the tasks in `depends`, or have the writing rules
(`_plain_words_layout.md`) keep the state of other tasks out of a saved description. Decide which
in the plan; the second needs no change to the store.
