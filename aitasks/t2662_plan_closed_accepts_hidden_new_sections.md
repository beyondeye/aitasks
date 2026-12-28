---
priority: low
priority_changed_at: 1798467479478-2bf7651c
priority_reasons: [edge_case]
priority_explanation: "Only plans approved through Codex's own question form go through this check, and only after the work is done and reviewed. None of 573 saved plans with closing notes was found to hide a new section or was turned away wrongly (2026-12-28). File claims, where the gap could hide a shared file, are already fixed."
priority_verified_at: 2026-12-28 16:17
effort: low
depends: []
issue_type: bug
status: Ready
labels: [concurrency]
gates: [risk_evaluated]
anchor: 1343
followup_kind: upstream_defect
created_at: 2026-12-28 16:04
updated_at: 2026-12-28 16:17
---

## Origin

Spawned from t2652 during Step 8b review.

## Upstream defect

- `.aitask-scripts/aitask_questions/projection.py:234 — plan_closed ends a fence at any fence marker and sees no heading indented by one to three spaces, so a new plan section after the closing notes can pass as closing notes and the archival check accepts the plan (verdict NOTES)`

## Diagnostic context

`plan_closed` is the rule `plan-closing-notes/v1`: the live plan is the approved plan, followed only by `## Post-Review Changes` and `## Final Implementation Notes`. Its docstring says that the added part cannot smuggle a new plan section in. Each of these added texts after the closing notes is accepted although it does:

- a `## New requirement` between two blocks that each open with four backticks and hold a line of three backticks;
- the same heading between two `~~~` blocks that each hold a line of three backticks;
- a `##` heading indented by two spaces, or a `#` heading indented by three;
- a heading between two lines that each start with one-line code in three backticks;
- a heading written as text underlined with `---`.

It also rejects two harmless cases: an approved plan whose last line ends in spaces or tabs, and a four-backtick block in the notes that shows a three-backtick block with a `##` heading in it.

t2652 fixed the first four for declared file claims only, with `_adds_a_section` in `.aitask-scripts/lib/file_claims.py`. It left the shared rule and the archival decision alone on purpose, because the rule is versioned.

## Suggested fix

Give the rule a real fence tracker (`_lines_outside_fences` in `file_claims.py` is one) and let it see indented headings. Decide whether this needs a new rule version. Then check whether `_adds_a_section` is still needed. Of the plans in `aiplans/`, 503 had closing sections that the rule accepted on 2026-12-28, so compare the verdicts on them before and after.
