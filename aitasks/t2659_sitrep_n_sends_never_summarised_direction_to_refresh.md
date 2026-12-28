---
priority: low
priority_changed_at: 1798466476787-5dd355b2
priority_reasons: [edge_case]
priority_explanation: "Costs one extra step, and only for a new line of work without a summary. On 2026-12-28 all 13 had one. The sitrep redesign (t2590) and the skill review (t2470) will probably rework this advice."
priority_verified_at: 2026-12-28 16:01
effort: low
depends: []
issue_type: bug
status: Ready
labels: [sitrep]
gates: [risk_evaluated]
anchor: 2525
followup_kind: upstream_defect
created_at: 2026-12-28 15:16
updated_at: 2026-12-28 16:01
---

## Origin

Spawned from t2525_2 during Step 8b review.

## Upstream defect

- `.claude/skills/aitask-sitrep/SKILL.md.j2:1631-1640 — the ">n" direction tier treats a direction that has only situation text as one with a record, and names Refresh where only ">d" can help`

## Diagnostic context

`>t` and `>a` write the situation text of a new direction. That gives its block a rev, although it
has no title and no summary. The rule "rev `-` and pending members: never summarised →
`>d <direction>`" then no longer applies, and "with a record, reading `unknown` with `checked_at`
`never` and no drift → Refresh first, not `>d`" does. Several live trials of t2525_2 sent the user
to Refresh this way. From reading the code, not from a run: the refresh would then report
`never_summarized`, so the user reaches `>d` one step later.

The same trials found it unclear whether "Refresh first" also ranks Refresh above a bare `>d` that
is there for unassigned items.

## Suggested fix

Decide on "has a summary", not on "has a rev". Regenerate the sitrep goldens.
