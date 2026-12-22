---
priority: low
effort: low
depends: [2554_3]
issue_type: enhancement
status: Ready
labels: [codeagent]
anchor: 1343
created_at: 2026-12-22 23:50
updated_at: 2026-12-22 23:50
---

## Context

`ait who-edits` shows the queried file's Git state (`git_state` in `.aitask-scripts/lib/edit_observations.py`). After `git rm --cached` of a file that stays on disk, Git normally prints two records (`D ` and `??`), and the lookup says that the deletion is staged but the file is still there.

When `.gitignore` covers that file, Git prints only the staged deletion. The lookup then says `deleted, staged`, although the file is still on disk. That is correct as Git state, but it can mislead somebody looking into the file.

## What to do

- When the only record is a staged deletion, check whether the path still exists, and say that an ignored copy remains.
- `overlap` uses the same function for other worktrees: keep its result unchanged apart from the wording.
- Test: a tracked file covered by `.gitignore`, then `git rm --cached`, with the file present and after it is deleted.
