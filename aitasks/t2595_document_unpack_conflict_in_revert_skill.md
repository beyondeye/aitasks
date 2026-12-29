---
priority: medium-low
effort: low
depends: []
issue_type: documentation
status: Folded
labels: [claudeskills, skills]
gates: [risk_evaluated]
folded_into: 2403_4
anchor: 2503
followup_kind: upstream_defect
created_at: 2026-12-21 17:04
updated_at: 2026-12-29 15:45
---

## Origin

Spawned from t2517_1 during Step 8b review.

## Upstream defect

- `.claude/skills/aitask-revert/SKILL.md.j2:28` — the skill runs `aitask_zip_old.sh unpack` and treats it as "no-op if already on filesystem". That is still true (now reported as `LOOSE_KEPT:<path>`), but the skill does not explain the new `UNPACK_CONFLICT:<id>|<kind>|<loose files>|<archived copies>` / exit 1 outcome, so a conflicted task shows up only as a failed command.

## Diagnostic context

t2517_1 made `zip-old unpack` refuse when a task has more than one loose file or archived copy to choose from: kinds `loose`, `renamed`, `archive`, `stray_child` and `nonregular`. The bundles holding the conflict stay unchanged. The user-facing description is in `website/content/docs/skills/aitask-web-merge.md`.

## Suggested fix

Tell the skill what an `UNPACK_CONFLICT:` line means and what to tell the user. Regenerate the goldens in the same commit (see `aidocs/framework/skill_authoring_conventions.md`).
