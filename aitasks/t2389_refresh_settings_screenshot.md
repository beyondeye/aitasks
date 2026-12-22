---
priority: low
effort: low
depends: []
issue_type: documentation
status: Ready
labels: [tui, execution_profiles]
gates: [risk_evaluated]
anchor: 2363
followup_kind: risk_mitigation
created_at: 2026-11-27 14:40
updated_at: 2026-11-27 14:40
---

## Origin

Risk-mitigation ("after") follow-up for t2380, created at Step 8d after implementation landed.

## Risk addressed

stale home/settings.svg screenshot without the restored layer badges

- The home/settings page screenshot (`website/static/imgs/home/settings.svg`, recipe `home_settings`) will not show the restored badges until it is regenerated. The recipe's `expect` lines still match, so nothing fails, but the image goes stale against the docs text. · severity: low · → mitigation: refresh_settings_screenshot

## Goal

Regenerate the `home_settings` TUI screenshot (`website/static/imgs/home/settings.svg`, recipe `website/screenshots/scenes/home_settings.yaml`) with the `aitask-docs-screenshots` skill, so the Agent Defaults rows show the `[PROJECT]` / `[USER]` layer badges that t2380 restored (commit ea8484647). The image is used on the home page and on `website/content/docs/tuis/settings/_index.md` ("The Agent Defaults tab shows which code agent and model is configured for each operation").

- Drive the real Settings TUI on the `settings` sample dataset at the recipe's 160x40 size, preview the batch, and apply it after review.
- The recipe's existing `expect` lines (`pick:  claudecode/opus5_5`, `shadow:  codex/gpt6_2_sol`, `(inherits project)`) still match as substrings. Consider adding `[PROJECT]` / `[USER]` expectations so a future regression of the badge is caught by the recipe.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2598** id=2026-12-22T08:23:43Z.49cee8658c1348fff99e0f8e from=t2598 from_verified=yes at=2026-12-22T08:23:43Z base=09f5849d62d494f78bc155b66c7f598d3b07f130 base_branch=main dirty=yes host=omg16
>
> | Advisory (from t2598, Opus 5.6 / Sonnet 5.6 promotion): commit 09f5849d6 re-captured website/static/imgs/home/settings.svg through the aitask-docs-screenshots skill (batch 20261222T063353Z-39f51c, approved and applied). The new capture shows the [PROJECT] / [USER] layer badges on the Agent Defaults rows. The home_settings recipe was repaired with `recipe save --replace`: its route is unchanged, and its expect lines are now 'Default Code Agents for Skills', 'pick:  claudecode/opus5_6', 'shadow:  codex/gpt6_2_sol', '(inherits project)'. Your body still quotes the old 'pick:  claudecode/opus5_5' expect. What may remain for this task is the optional part, adding [PROJECT]/[USER] expectations so a badge regression is caught. Re-check the image before deciding.
