---
Task: t2403_4_revert_child_lookup_and_deferred_unpack.md
Parent Task: aitasks/t2403_fix_changelog_release_and_contribution_import_defects.md
Sibling Tasks: aitasks/t2403/t2403_1_release_skills_base_tag_sync_and_commit.md, aitasks/t2403/t2403_2_contribution_import_matching_and_dedupe.md, aitasks/t2403/t2403_3_platform_detection_and_gitlab_contributor.md
Archived Sibling Plans: aiplans/archived/p2403/p2403_*_*.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2403_4: Revert reads first and unpacks only when needed

The task file's "Implementation Plan" holds the required behaviour (items 1 to 12). This plan gives
the order of work and the code details.

## Steps

1. **Checked lookup** in `aitask_revert_analyze.sh`: `_checked_bundle_lookup <parent> <dir>
   <regex>` walks the same candidates as `_lookup_numbered_then_legacy` (numbered `.tar.zst`, its
   `.tar.gz` twin, `old.tar.zst`, `old.tar.gz`), but lists with `_archive_list_checked`. Return 0
   for a match, 1 for none after reading all, 2 for a failed listing before a match.
   `_find_file_location` maps 2 to `unreadable|<bundle path>`. `--find-task` still prints exactly
   two lines and exits 0.
2. **Children.** `get_child_ids` joins loose children with those listed in **every** candidate
   bundle, because a family can be split. An unreadable bundle gives a warning on stderr and an
   `INCOMPLETE|<bundle>` line in the children output, never `NO_CHILDREN`. Take the child name
   from the member name when there is no loose file.
3. **`--show-task <id>`** prints the file found by step 1, extracting one exact member to stdout.
   Nothing is written in the archive.
4. **`--check-disposition`** builds on steps 1 to 3 and follows item 6 of the task:
   - Collect the required records, print all `RECORD:` lines, then one result. `REFUSED` wins
     over `NEEDS_UNPACK`.
   - For `ready` on a child: active parent file, no uncommitted changes in it, then
     `aitask_update.sh --batch <parent> --add-child t<id> --validate-only`.
   - `delete` with `--partial` on a parent, or with an active child, is refused.
5. **`unpack --commit`** in `aitask_zip_old.sh`: take the parent number from a child id. Check
   the bundles and loose files of the family for uncommitted changes first, reusing the status
   check of `_zip_old_preflight`. Collect the restored paths from the `UNPACKED_*` output and the
   bundle paths from the changed state, and commit them through `aitask_task_commit.sh` with every
   path named. Read its output by the outcome contract. With nothing to unpack, commit nothing and
   exit 0.
6. **`SKILL.md.j2`**: Steps 1 and Path C use `--find-task`; Step 2 uses `--show-task`; no unpack
   before Step 4; the disposition questions offer only what the check allows; one shared
   "Post-Revert" block replaces the copies in the templates. Explain `UNPACK_CONFLICT:` there
   (from t2595). Fix the target directory for a child in "Move back to Ready".
7. **Goldens**: regenerate the three files in `tests/golden/skills/aitask-revert/` in the same
   commit, and render the Codex and OpenCode variants to check that they still build.
8. **Tests** (item 10), docs (item 11), notes to t2474, t1553 and t2594 (item 12).

## Files to change

- `.aitask-scripts/aitask_revert_analyze.sh`
- `.aitask-scripts/aitask_zip_old.sh`
- `.claude/skills/aitask-revert/SKILL.md.j2`
- `tests/golden/skills/aitask-revert/SKILL-default-claude.md`
- `tests/golden/skills/aitask-revert/SKILL-fast-claude.md`
- `tests/golden/skills/aitask-revert/SKILL-remote-claude.md`
- `tests/test_revert_analyze.sh`
- `tests/test_zip_old.sh`
- `tests/test_skill_render_aitask_revert.sh`
- `website/content/docs/skills/aitask-revert.md`
- `website/content/docs/commands/issue-integration.md`

## Verification

- `test_revert_analyze.sh`, `test_revert_analyze_batch.sh`, `test_zip_old.sh` and
  `test_skill_render_aitask_revert.sh` pass; each new case fails on the old code.
- `--task-children-areas 176` in this repository lists the bundled children, and
  `./ait git status --short -- aitasks/archived aiplans/archived` is the same before and after.
- `shellcheck`, `./.aitask-scripts/aitask_skill_verify.sh` and `check_links.py --build` are clean.

## Completion

Evaluate the risk of this plan when the task is picked and add a `## Risk` section (the
`risk_evaluated` gate needs it). After implementation follow **Step 9 (Post-Implementation)** of
the task workflow for cleanup, archival and merge.
