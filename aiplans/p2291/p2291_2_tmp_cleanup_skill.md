---
Task: t2291_2_tmp_cleanup_skill.md
Parent Task: aitasks/t2291_local_only_tmp_cleanup_claude_skill.md
Sibling Tasks: aitasks/t2291/t2291_1_tmp_cleanup_helper.md, aitasks/t2291/t2291_3_automatic_tmp_cleanup.md, aitasks/t2291/t2291_4_sitrep_tmp_cleanup_line.md
Archived Sibling Plans: aiplans/archived/p2291/p2291_*_*.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2291_2: the /aitask-tmp-cleanup skill

## Context

Needs t2291_1. Adds the skill that runs the same cleanup by hand, whatever the automatic
setting says, and the handling of temporary space that belongs to no session.

The steps below are the text the user approved for t2291 on 2027-01-01. The whole design, with
every decision, is in `aiplans/p2291_local_only_tmp_cleanup_claude_skill.md`. "Child N" means
t2291_N.

## What planning found out

- **Outside worktrees:** one folder holds a plain copy of this repository that still
  lists the project's six real worktrees. Their `.git` links name the original, so
  nothing depends on the copy. A list alone cannot tell the two cases apart.
- **Two folders per session:** 187 sessions have one in each layout, and none has more.
  In those pairs the older-layout folders add up to 2 MiB, the numbered ones to 12 GiB.
- **Other temporary space:** 15,000 entries outside session folders, 3.4 GiB. None has a
  task to prove finished. 2.7 GiB passes the stricter rules in child 2.
- **Test isolation:** `CLAUDE_CONFIG_DIR` does not isolate transcripts, because the
  lookup always adds `$HOME/.claude/projects`. `/tmp` is searched whatever `TMPDIR`
  says, and `test_maintenance_pass.py` runs with the real `HOME`. So a test needs one
  switch that replaces everything at once (child 1, step 8).
- **Claude-only skills** already ship (`aitask-docs-review`,
  `aitask-docs-screenshots`), so no packaging exception is needed.

## Files to change

- `.claude/skills/aitask-tmp-cleanup/SKILL.md` (new)
- `website/content/docs/skills/aitask-tmp-cleanup.md` (new)
- `tests/test_tmp_cleanup_skill_contract.sh` (new)
- `.aitask-scripts/lib/tmp_cleanup.py` (new) made by t2291_1
- `.aitask-scripts/aitask_tmp_cleanup.sh` (new) made by t2291_1
- `.aitask-scripts/aitask_tmp_cleanup_apply.sh` (new) made by t2291_1
- `tests/test_tmp_cleanup.py` (new) made by t2291_1
- `tests/lib/tmp_cleanup_world.py` (new) made by t2291_1
- `aidocs/framework/tmp_cleanup.md` (new) made by t2291_1
- `website/content/docs/skills/_index.md`
- `website/content/docs/commands/_index.md`
- `.claude/settings.local.json`
- `.codex/rules/default.rules`
- `seed/claude_settings.local.json`
- `seed/codex_rules.default.rules`
- `seed/opencode_config.seed.json`
- `.aitask-scripts/aitask_audit_wrappers.sh`
- `aidocs/framework/aitasks_extension_points.md`

## Implementation

1. `scan` first, listed by project and task, largest first, with what must stay
   shown apart with its reason. Arguments (task ids, a project) narrow it.
2. The user picks everything, a project, or single tasks. `report` then shows the
   full evidence, and the question names the folder count and total size. Only a
   clear yes runs `remove --kind finished --report <id>`. The result lists each folder
   as deleted or kept, and the space freed.
3. Finished folders kept only for unsaved Git work get their own report (`git_unsaved`)
   and question. It names each repository and what is unsaved in it.
   Everything else that stays, unfinished and unidentified tasks included, is shown
   with its path and reason, and not offered.
4. **Space that belongs to no session: report kind `other`.** It has no task to prove
   finished, and the report says so ("no task or owner known"). Each source gets its own
   report and question: Chrome profiles, test leftovers, the rest. The list also shows
   bytes, inodes, mount limits and zram/swap. An entry is eligible only if all of this
   holds, when the report is made and again right before it is deleted:
   - **Place:** a direct child of a temp directory; a plain file or folder, not a
     symlink, socket or lock directory.
   - **Ownership:** it and everything inside belong to the user.
   - **No session:** it is not, does not contain and does not lie inside a session root
     or any folder that discovery or a transcript names as a session's, whatever that
     folder's verdict. An `unknown` or protected session cannot get in this way.
   - **Nothing protected:** no frozen agent's project, no registered worktree in either
     direction, no unsaved Git work.
   - **Not in use:** no open file, process cwd or `--user-data-dir=` in it, and nothing
     in it changed for 24 hours. The digest is unchanged since the report.

   There are no overrides. If the sessions, processes or frozen store cannot be read
   completely, nothing is eligible.

   Tests: a confirmed report deletes a disposable leftover and nothing else; refused are
   a protected, an unknown and a removable session folder given directly, a parent of
   one, a session root moved there with `CLAUDE_CODE_TMPDIR`, a symlink to any of them,
   and an entry opened or changed after the report; `other` and session reports are
   refused when used as each other.
5. Prints prevention advice (`tmpfiles.d` age, leak tasks) and never applies it.
6. Allowlist only the read script. The apply script goes into
   `NEVER_ALLOWLIST_HELPERS`, so the agent's own permission prompt stays a second
   check on every deletion.

## Verification

- `bash tests/test_tmp_cleanup_skill_contract.sh`, `python3 -m pytest tests/test_tmp_cleanup.py`.
- `aitask_skill_verify.sh` and `aitask_audit_wrappers.sh parity --strict` accept the
  Claude-only skill.
- `python3 check_links.py --build` in `website/`.
- On real data, without deleting: run the skill with no argument, check that it finds
  folders in at least two projects and that its total equals the helper's, then
  decline and check that nothing was deleted.
- Deletion is tested only in a test world.

Then continue with Step 9 (Post-Implementation) of the task workflow.

## Risk

### Code-health risk: medium
- Kind `other` deletes things with no known owner · severity: high (residual low: strict place, ownership, session and activity rules, checked again right before each deletion, no overrides, one question per source) · → mitigation: none

### Goal-achievement risk: low
- None identified.
