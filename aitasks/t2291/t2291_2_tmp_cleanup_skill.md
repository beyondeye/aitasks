---
priority: medium
effort: medium
depends: [2291_1]
issue_type: feature
status: Ready
labels: [tmp_cleanup, skills, claudecode]
gates: [risk_evaluated]
anchor: 2291
created_at: 2027-01-01 12:42
updated_at: 2027-01-01 12:42
---

## Context

Part of t2291 (clear finished agent sessions' temporary folders). t2291_1 built the helper
that decides and deletes. This child adds the skill **`/aitask-tmp-cleanup`**, which runs the
same cleanup by hand, whether or not the automatic part is switched on, and the handling of
temporary space that belongs to no session (Chrome profiles, test leftovers).

User decisions: the skill always shows exactly what will go and why, then asks; only a clear
yes deletes. It searches the tasks of every project on the machine, not just the current one.
It is for Claude Code only and ships with the framework. Porting to other agents was not
wanted.

Measured 2027-01-01: 4.24 GiB in 217 finished folders, 4.81 GiB in 18 finished folders kept
only for unsaved Git work, and 3.4 GiB in 15,000 entries outside session folders, of which
2.7 GiB passed the strict rules below.

The exact rules are in `aiplans/p2291/p2291_2_tmp_cleanup_skill.md`.

## Key Files to Modify

- `.claude/skills/aitask-tmp-cleanup/SKILL.md` (new, no wrappers in the other agent trees).
- `.aitask-scripts/lib/tmp_cleanup.py`, the two scripts and their tests: report kind `other`.
- Docs: `website/content/docs/skills/aitask-tmp-cleanup.md` (new), the skills index, the
  command reference, `aidocs/framework/tmp_cleanup.md`.
- Allowlists, for the **read** script only: `.claude/settings.local.json`,
  `.codex/rules/default.rules`, `seed/claude_settings.local.json`,
  `seed/codex_rules.default.rules`, `seed/opencode_config.seed.json`.
- `.aitask-scripts/aitask_audit_wrappers.sh`: add `aitask_tmp_cleanup_apply.sh` to
  `NEVER_ALLOWLIST_HELPERS`, and its row in `aidocs/framework/aitasks_extension_points.md`.
- `tests/test_tmp_cleanup_skill_contract.sh` (new).

## Reference Files for Patterns

- `.claude/skills/aitask-docs-review/SKILL.md` and its docs page: a Claude-only skill that
  already ships.
- `aidocs/framework/aitasks_extension_points.md`, the never-allowlist table (about line 642).
- `aidocs/framework/skill_authoring_conventions.md`, `documentation_conventions.md` and
  `aitasks/metadata/doc_update_guide.md` before writing the skill or the docs page.

## Implementation Plan

1. `scan`, then a list by project and task, largest first. What must stay is shown apart,
   each with its path and reason, and is not offered. Arguments narrow the list.
2. The user picks everything, a project or single tasks. `report` shows the evidence for each
   folder, the question names the number of folders and the total size, and a clear yes runs
   `remove --kind finished --report <id>`. Show what was deleted, what was kept, and the gain.
3. Folders kept only for unsaved Git work get a separate `git_unsaved` report and question
   that names each repository and what is unsaved in it.
4. Add report kind `other`: direct children of a temp directory only, owned by the user
   throughout, no link to any session folder whatever its verdict, nothing protected, not in
   use, unchanged for 24 hours. No overrides. One report and question per source. If sessions,
   processes or the frozen store cannot be read completely, nothing is eligible.
5. Print prevention advice (`tmpfiles.d` age, leak tasks). Never apply it.
6. Allowlist only the read script, so every deletion still needs a permission prompt.

## Verification Steps

- `bash tests/test_tmp_cleanup_skill_contract.sh`, `python3 -m pytest tests/test_tmp_cleanup.py`
- `./.aitask-scripts/aitask_skill_verify.sh` and
  `./.aitask-scripts/aitask_audit_wrappers.sh parity --strict` accept the Claude-only skill.
- `python3 check_links.py --build` in `website/`.
- On real data: run the skill with no argument, check that it finds folders in at least two
  projects and that its total equals the helper's. Decline, and check that nothing was deleted.
- Deletion is tested only in a test world (`AITASKS_TMP_CLEANUP_WORLD`, see t2291_1).
