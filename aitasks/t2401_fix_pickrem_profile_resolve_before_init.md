---
priority: medium
effort: low
depends: []
issue_type: bug
status: Ready
labels: [claudeskills]
gates: [risk_evaluated]
anchor: 2258
followup_kind: upstream_defect
created_at: 2026-11-29 21:06
updated_at: 2026-11-29 21:06
---

## Origin

Spawned from t2370 during Step 8b review.

## Upstream defect

- `.claude/skills/aitask-pickrem/SKILL.md:15` — the stub resolves the profile (`aitask_skill_resolve_profile.sh pickrem`) before task-data init, so on a fresh branch-mode clone `default_profiles.pickrem` in `aitasks/metadata/` is not there yet (the same defect t2370 fixed for pickweb).
- `website/content/docs/skills/aitask-pickrem.md:34` — says the profile is "Required, auto-selected"; profiles are resolved by `aitask_skill_resolve_profile.sh` (`--profile`, then `default_profiles`, then `default`), not auto-selected.
- `.agents/skills/aitask-pickweb/SKILL.md:19`, `.opencode/skills/aitask-pickweb/SKILL.md:17`, `.opencode/commands/aitask-pickweb.md:16` — the non-Claude pickweb stubs still resolve the profile before `aitask_init_data.sh` (the port of t2370's Claude stub fix).

## Diagnostic context

t2370 found that `/aitask-pickweb`'s stub chose its profile before the task data was set up. In a project that keeps task data on a separate branch, `aitasks/metadata/` (which holds `default_profiles.<skill>`) exists only after `aitask_init_data.sh`, so a configured default was ignored on a fresh Claude Code Web clone. t2370 fixed the Claude stub (`.claude/skills/aitask-pickweb/SKILL.md` step 1: run `aitask_init_data.sh`, continue only on `INITIALIZED` / `ALREADY_INIT` / `LEGACY_MODE`, stop on `NO_DATA_BRANCH`, any other line or a non-zero exit) and its docs. The pickrem stub has the same order, and the Codex/OpenCode pickweb stubs were not ported (CLAUDE.md: skill changes land in the Claude tree first, other agents follow as separate tasks).

## Suggested fix

Add the same "Initialize task data" first step to the pickrem stub (all agent trees) and to the `.agents`/`.opencode` pickweb stubs, keeping the stub-marker strings `tests/test_skill_render_aitask_pickweb.sh` Test 5 (and the pickrem equivalent) check; fix the pickrem docs line. Run `./.aitask-scripts/aitask_skill_verify.sh` after.
