---
priority: medium
effort: medium
depends: []
issue_type: bug
status: Ready
labels: [task-workflow]
gates: [risk_evaluated]
anchor: 600
followup_kind: upstream_defect
created_at: 2026-12-23 09:10
updated_at: 2026-12-23 09:10
---

## Origin

Deferred by the approved plan of t2510_3, which stopped using this digest because of these gaps.

## Defect

`code_digest()` in `.aitask-scripts/lib/gate_ledger.py` can return the same digest for different code states, so a human gate signed on one state may still read as current on another:

- **Quoted untracked paths:** `git ls-files --others` is read without `-z`. Git quotes names with special characters, so `open()` fails and the content is skipped.
- **Unreadable files:** `OSError` is swallowed; only the name enters the digest.
- **Binary changes:** `git diff HEAD` runs without `--binary`, so the output holds no content. Whether its `index` line always tells two edits apart (abbreviated object ids) needs checking first.
- **Failed diff:** a failed `git diff` or `git ls-files` counts as empty output. `_git()` also decodes as text, so check what non-UTF-8 output does.

## Suggested fix

Read NUL-separated names and bytes, use full object ids or `--binary`, and return an explicit "unknown" when a part cannot be read. Reproduce each case first.

## Migration

Signed witnesses store the old digest. Changing the algorithm makes every existing signature look stale unless the digest carries a version. Consumers to check: `gate_ledger.py`, `gate_orchestrator.py`, `sitrep_crash.py`, `board/board_task_manager.py`.
