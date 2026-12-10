---
priority: medium
effort: medium
depends: []
issue_type: refactor
status: Ready
labels: [task-workflow, skills]
gates: [risk_evaluated]
anchor: 2464
created_at: 2026-12-10 10:09
updated_at: 2026-12-10 10:09
---

## Goal

Replace the hand-assembled guarded commit in `doc-review.md`
`## Final commit guard` (133 lines) and its copy in SKILL.md Step 8 with one
helper command (e.g. `aitask_doc_review.sh commit` or a new
`aitask_code_commit.sh`). Estimated saving ~120 procedure lines.

## What moves

- Derive the doc pages among the named paths; split into `--committing` /
  `--committing-deleted`.
- Run the guard; on success `git add` only untracked named paths and
  `git commit -F - -- <paths>` (message on stdin) — never a pathspec-less
  commit.
- One result line: `COMMITTED:<sha>`, `GUARD_BLOCKED:<reason>` (with the stale
  PAGE/COMMIT_PATH lines), or `GUARD_FAILED:<rc>` when the guard printed no
  verdict. Nothing staged on failure.
- Cover the `aitask_gate.sh commit-approved` route (`--receipt`) the same way.

## Verification

Tests: guard clean → one commit with exactly the named paths while another
path is staged in the index; guard blocked → no commit, nothing staged;
guard binary missing → GUARD_FAILED with its status; untracked path added.
