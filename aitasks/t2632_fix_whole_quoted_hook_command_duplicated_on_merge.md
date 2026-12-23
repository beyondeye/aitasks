---
priority: medium
effort: low
depends: []
issue_type: bug
status: Ready
labels: [codeagent]
gates: [risk_evaluated]
anchor: 1343
followup_kind: upstream_defect
created_at: 2026-12-23 17:27
updated_at: 2026-12-23 17:27
---

## Origin

Spawned from t2621 during Step 8b review.

## Upstream defect

- `.aitask-scripts/lib/claude_hooks_merge.py:36 — norm() keeps the closing quote of a command quoted as a whole ("$CLAUDE_PROJECT_DIR/.aitask-scripts/x.sh"), so a hook the user quoted that way is not recognized and ait setup adds a second copy`

## Diagnostic context

`norm()` reduces a hook command to the part from `.aitask-scripts/` on. For `"$CLAUDE_PROJECT_DIR"/.aitask-scripts/aitask_session_hook.sh` that works. For a command with the quotes around the whole path, the result ends in a stray `"`, does not equal the seed's identity, and the hook reads as MISSING. `ait setup` then adds a second entry and the hook runs twice per session. Checked by calling `norm()` on both forms.

Users can reach this state by repairing the unquoted command by hand: t2621 fixed the shipped command but does not migrate existing installations.

## Suggested fix

Drop the shell quotes in `norm()` before the comparison. Add tests for the whole-quoted form to `tests/test_session_hook_install.sh` (not duplicated) and `tests/test_claude_hook_status.sh` (INSTALLED). t2622 works on `merge_claude_hooks` in `aitask_setup.sh`, which calls this helper.
