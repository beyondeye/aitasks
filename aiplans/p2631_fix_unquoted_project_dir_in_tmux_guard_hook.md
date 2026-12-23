---
Task: t2631_fix_unquoted_project_dir_in_tmux_guard_hook.md
Base branch: main
Output branch: main
plan_verified: []
---

# Quote the project dir in the tmux guard hook command (t2631)

## Context

`.claude/settings.json:9` runs the `PreToolUse` guard as
`$CLAUDE_PROJECT_DIR/.claude/hooks/guard_live_tmux.py`, without quotes. Claude
Code runs hook commands through a shell, so in a checkout whose path has a space
the word is split and the shell exits 127. That does not block the tool call, so
the tmux guard is silently off. t2621 fixed the same mistake in the `SessionStart`
hook next to it. This entry is only in this repository's settings, not in a seed.

`tests/test_guard_live_tmux.sh` runs the guard by its path, so it never exercises
the configured command.

## Files to change

- `.claude/settings.json`
- `tests/test_guard_live_tmux.sh`

## Steps

1. In `tests/test_guard_live_tmux.sh`, add a section before the SUMMARY block,
   "the configured command runs in a project path with a space". It follows Group
   C3 of `tests/test_session_hook_install.sh`:
   - Create a scratch root with `mktemp -d`, removed by an `EXIT` trap. Copy the
     real guard to `<root>/guard with space/.claude/hooks/`, keeping it executable.
   - Read the command from the real `.claude/settings.json`: the `PreToolUse`
     hook whose command contains `guard_live_tmux.py`.
   - `run_configured <project dir> <command>`: from `<root>`, pipe the hook JSON
     for a bare `tmux kill-server` into
     `CLAUDE_PROJECT_DIR="$1" sh -c "$2"`, and print the exit status plus
     `deny` or `no decision`. The payload is only judged; no tmux command runs.
   - Control: with the quotes stripped and the relative project dir
     `./guard with space`, expect `127 no decision`. The relative path makes the
     first word always `./guard`, which does not exist, whatever `TMPDIR` is.
   - Main assertion: the configured command with the absolute project dir gives
     `0 deny`.
   - The section runs in the main shell, not in `( … )`, so the in-process
     counters stay correct.
2. Run the test before the fix. The main assertion must fail and the control pass.
3. In `.claude/settings.json:9`, set the command to
   `"\"$CLAUDE_PROJECT_DIR\"/.claude/hooks/guard_live_tmux.py"`, the same form as
   the `SessionStart` entry.

No doc change: `aidocs/framework/tui_conventions.md` names the hook but does not
quote the command.

## Verification

- `bash tests/test_guard_live_tmux.sh` fails only on the main assertion before
  step 3 and passes after it.
- `bash tests/test_session_hook_install.sh` still passes.
- `python3 -m json.tool .claude/settings.json` succeeds.
- `shellcheck tests/test_guard_live_tmux.sh` reports nothing new.

Then Step 9 (Post-Implementation) of the task workflow: gates, archival and push.
The work is on the current branch, so there is no merge.

## Risk

### Code-health risk: low
None identified.

### Goal-achievement risk: low
None identified.

## Post-Review Changes

### Change Request 1 (2026-12-23 18:42)
- **Requested by user:** verify two concerns about the new test section and fix the valid ones. Both were reproduced.
  1. With a relative `TMPDIR`, `mktemp -d` returns a relative path, so the main assertion failed with the correct configuration.
  2. The decision check matched the exact JSON text, whitespace included, so compact JSON would fail it.
- **Changes made:** The scratch root is made absolute, and the test exits 1 when it cannot be created. The JSON parsing in `decision_for` moved into `decision_of`, which `run_configured` also uses; the control now reads `127 allow`.
- **Files affected:** `tests/test_guard_live_tmux.sh`

## Final Implementation Notes
- **Actual work done:** The `PreToolUse` guard command in `.claude/settings.json` quotes `$CLAUDE_PROJECT_DIR`. `tests/test_guard_live_tmux.sh` runs the configured command through `sh -c` in a project path with a space, next to an unquoted control. The main assertion failed before the fix and passes after it.
- **Deviations from plan:** The control reads `127 allow`, not `127 no decision`, because the section uses the shared `decision_of` parser (Change Request 1).
- **Files added during implementation:** None
- **Issues encountered:** The first version of the test failed under a relative `TMPDIR`; fixed in Change Request 1.
- **Key decisions:** The test reads the command from the real `.claude/settings.json`, so it covers the configuration and not only the script.
- **Documentation review:** No documentation changed
- **Upstream defects identified:** None
