---
priority: medium
effort: low
depends: []
issue_type: bug
status: Ready
labels: [framework, task_workflow]
gates: [risk_evaluated]
anchor: 1419
followup_kind: upstream_defect
created_at: 2026-08-05 12:11
updated_at: 2026-08-13 23:07
---

## Origin

Spawned from t1419 during Step 8b review.

## Upstream defect

- .claude/skills/task-workflow/related-task-discovery.md:68 — AskUserQuestion header "Related tasks" (13 chars) exceeds the documented 12-char header cap
- .claude/skills/task-workflow/planning.md:273 — AskUserQuestion header "Manual verify" (13 chars) exceeds the documented 12-char header cap

## Diagnostic context

While pinning the new recovery-prompt headers in `risk-mitigation-followup.md` to the AskUserQuestion header contract ("Very short label displayed as a chip/tag (max 12 chars)"), a repo scan of `.claude/skills/task-workflow/*.md` found these two pre-existing headers over the cap. The schema enforces the cap via description only (no `maxLength`), so the prompts work today — but they violate the documented contract and any future hard enforcement would break them. t1419 added Test 7 in `tests/test_skill_render_task_workflow.sh` asserting the ≤12 cap for `risk-mitigation-followup.md` only, deliberately excluding these two pre-existing cases.

## Suggested fix

Rename both headers to ≤12-char labels (e.g. "Related" / "Man. verify" or "Verify"), regenerate the affected task-workflow goldens in the same commit, and widen Test 7's header-cap scan from `risk-mitigation-followup.md` to all canonical `.claude/skills/task-workflow/*.md` files.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2493** id=2026-12-13T13:15:04Z.1e4e14c7f70628a666fd7c8a from=t2493 from_verified=yes at=2026-12-13T13:15:04Z base=d278f2c4a84a8b7f96c8a39545c5e5c5cf441848 base_branch=main dirty=yes host=omg16
>
> | Advisory (t2493, commit cd44aabd9): your body cites .claude/skills/task-workflow/related-task-discovery.md:68 for the "Related tasks" header. The file moved to .claude/skills/aitask-fold/related-task-discovery.md, and that header is now line 70 (all lines after the intro shifted +2). Line numbers are as of cd44aabd9.
