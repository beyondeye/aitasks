---
Task: t2621_fix_unquoted_project_dir_in_session_hook_command.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2621 — Quote the project dir in the shipped session hook command

## Context

`seed/claude_settings.hooks.json` ships
`$CLAUDE_PROJECT_DIR/.aitask-scripts/aitask_session_hook.sh`. Claude Code runs it
through a shell, so in a project whose path has a space the path is split and
the hook never runs. The edit-capture hook already uses the correct form,
`"$CLAUDE_PROJECT_DIR"/.aitask-scripts/...`.

## Out of scope: existing installations

By the user's decision, projects that already have the unquoted entry are **not
migrated**. This replaces the task's "Suggested fix" text about recognizing and
replacing the old command.

- Consequence: the merge treats both spellings as the same hook, so `ait setup`
  and `ait setup --hooks-only` report "already installed" and keep the old
  command. It still works in paths without spaces. In a path with a space, the
  user must quote the command by hand in `.claude/settings.json`. Deleting the
  entry and re-running setup is not a reliable repair: setup installs from
  `aitasks/metadata/claude_settings.hooks.json`, and `ensure_agent_config_seeds`
  never overwrites that file, so a source checkout can still hold the old command.
- No second hook is added, because both spellings already compare as equal.
- Unchanged: installation detection, merge logic, consent, `install.sh`,
  `ait ide`, and all other hooks, including the unquoted `guard_live_tmux.py`
  entry in this repository's settings.

## Files to change

- `seed/claude_settings.hooks.json`
- `.claude/settings.json`
- `tests/test_session_hook_install.sh`

## Steps

1. **Seed:** the command becomes
   `"\"$CLAUDE_PROJECT_DIR\"/.aitask-scripts/aitask_session_hook.sh"`.
2. **`.claude/settings.json`:** the same change to the SessionStart entry only.
3. **`tests/test_session_hook_install.sh`:**
   - Group 0 strips the literal prefix `$CLAUDE_PROJECT_DIR/` from the seed
     command. Change it to the quoted prefix.
   - New group: install through `setup_claude_hooks` into a fixture whose path has
     a space, with a stub `aitask_session_hook.sh` that writes a marker. Read the
     command from the installed `settings.json` and run it with `sh -c`, with
     `CLAUDE_PROJECT_DIR` set, from another directory. Expect exit 0 and the
     marker.
   - Control in the same group: the same command without its quotes exits 127 and
     writes no marker.

## Verification

- Run in parallel: `test_session_hook_install.sh`, `test_claude_hook_status.sh`,
  `test_setup_hooks_only.sh`, `test_edit_capture_setup.sh`. They pass before the
  change (45 / 51 / 56 / 135).
- `shellcheck tests/test_session_hook_install.sh`, compared with its state before.
- The worktree holds other sessions' uncommitted edits. Commit only the three
  paths above.

Then Step 9 (Post-Implementation) of the task workflow: gates, archival, push.

## Risk

### Code-health risk: low
- None identified.

### Goal-achievement risk: low
- None identified.

## Post-Review Changes

### Change Request 1 (2026-12-23 16:47)
- **Requested by user:** the C3 control assumed exit 127, but a split absolute path can name an existing directory, and the shell then returns 126.
- **Changes made:** the control uses the relative project dir `./c3 with space` from the test root, so its first word is always the missing `./c3`. The positive case keeps the absolute path.
- **Files affected:** `tests/test_session_hook_install.sh`

## Final Implementation Notes
- **Actual work done:** The shipped session hook seed and this repository's `.claude/settings.json` quote `$CLAUDE_PROJECT_DIR`. Group C3 in `tests/test_session_hook_install.sh` installs the hook into a project path with a space and runs the installed command through `sh -c`. Its control runs the same command without quotes and expects 127.
- **Deviations from plan:** The control uses a relative project dir (Change Request 1).
- **Files added during implementation:** None
- **Issues encountered:** None. With the old seed, C3 and the Group 0 seed check fail, so the test catches the defect.
- **Key decisions:** Existing installations are not migrated, by the user's decision. See "Out of scope: existing installations".
- **Documentation review:** No documentation changed
- **Upstream defects identified:**
  - `.claude/settings.json:9 — the PreToolUse guard command does not quote $CLAUDE_PROJECT_DIR, so guard_live_tmux.py cannot run in a checkout whose path has a space, and the tmux guard is silently off`
  - `.aitask-scripts/lib/claude_hooks_merge.py:36 — norm() keeps the closing quote of a command quoted as a whole ("$CLAUDE_PROJECT_DIR/.aitask-scripts/x.sh"), so a hook the user quoted that way is not recognized and ait setup adds a second copy`
