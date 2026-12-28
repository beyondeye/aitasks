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

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2652** id=2026-12-28T14:18:45Z.a19446fa851a1cd254050f0e from=t2652 at=2026-12-28T14:18:45Z base=8c17d1b7412ddd3eb899d9cf0805abb545f5815c base_branch=main dirty=yes host=omg16
>
> | Advisory: two points that this task's text lacks, found while its priority was assessed on 2026-12-28.
> | 
> | 1. **The archival check covers fewer tasks than the text suggests.** It judges only approvals that were asked through the attended question store (`aitask_questions`), which is Codex's own question form. A gate that was never asked there is not judged (`.aitask-scripts/aitask_questions/approval.py`, the check that accepts the verdicts in `ARCHIVABLE`). Plans approved in Claude Code do not go through it. The verdict `NOTES` also never lets an agent resume implementing: `resume-point` in `aitask_gate.sh` does not accept it.
> | 
> | 2. **One more shape gets past `plan_closed`:** a new heading after a code block inside a list item, when that block opens on the bullet's own line or is never closed. Checked against commit 8c17d1b74. Example, after the closing notes:
> | 
> |    ````
> |    - ```
> |      ```
> | 
> |    ## New requirement
> | 
> |      ```
> |    ````
> | 
> |    `_lines_outside_fences` in `file_claims.py`, which the "Suggested fix" names as a fence tracker, misreads this shape too. So does `_adds_a_section`, except for a second file-list heading, which it always notices. Reusing that tracker would therefore leave this case and the underlined headings open. Both are listed under "Limits" in `aidocs/framework/file_claims.md`.
