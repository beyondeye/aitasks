---
priority: medium
effort: low
depends: [2291_1]
issue_type: enhancement
status: Ready
labels: [tmp_cleanup, sitrep]
gates: [risk_evaluated]
anchor: 2291
created_at: 2027-01-01 12:42
updated_at: 2027-01-01 12:42
---

## Context

Part of t2291 (clear finished agent sessions' temporary folders). t2291_1 built the helper,
whose `summary` verb prints one line with the number of finished folders, their size and how
many are unknown. This child shows that line in sitrep, so the user notices when space can be
freed, together with the command that frees it: `/aitask-tmp-cleanup` (built in t2291_2).

User decision: sitrep **only reports**. It never deletes a folder and never drops an agent, so
the line does not depend on the automatic-cleanup setting.

t2590 will redesign this surface, so keep the change small. If t2291_2 has not landed yet, the
skill does not exist: show the figures without the command, and send t2291_2 a note to add it.

## Key Files to Modify

- `.aitask-scripts/sitrep_tui/sitrep_tui_app.py`: `_status_parts` and `_render_header`.
- `.claude/skills/aitask-sitrep/SKILL.md.j2`: the greeting in Step 0, plus its goldens in
  `tests/golden/skills/aitask-sitrep/`.
- `aidocs/framework/sitrep.md`, `website/content/docs/tuis/sitrep/reference.md`,
  `website/content/docs/skills/aitask-sitrep.md`.
- `tests/test_sitrep_tui_app.py`, `tests/test_sitrep_skill_contract.sh`.

## Reference Files for Patterns

- Other parts of `_status_parts` in `sitrep_tui_app.py`.
- `aidocs/framework/sitrep.md`, `tui_conventions.md`, and "Regenerate goldens after any
  `.md.j2` or closure edit" in `skill_authoring_conventions.md`.

## Implementation Plan

1. Read `aitask_tmp_cleanup.sh summary` off the UI thread, at start and on Refresh only. A full
   evaluation takes about 11 s, so the header must not wait for it.
2. Show for example "151 finished folders, 3.8 GiB: `/aitask-tmp-cleanup`". Show nothing at
   zero. A failed check, or one paused by an unidentified agent, says so.
3. Add the same line to the agent's greeting, without making the greeting wait.
4. Regenerate the three goldens in the same commit, and update the docs.

## Verification Steps

- `python3 -m pytest tests/test_sitrep_tui_app.py`, `bash tests/test_sitrep_skill_contract.sh`,
  `bash tests/test_skill_render_aitask_sitrep.sh`, `./.aitask-scripts/aitask_skill_verify.sh`
- A test pins that neither the line nor the greeting names `aitask_tmp_cleanup_apply.sh`.
- Tests read a stubbed `summary` or a test world, never the real folders.
- `python3 check_links.py --build` in `website/`.
