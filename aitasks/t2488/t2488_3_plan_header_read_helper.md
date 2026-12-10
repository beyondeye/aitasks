---
priority: medium
effort: low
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

One helper verb that reads and validates the plan header (`Base branch:`,
`Output branch:`, `Worktree:`) instead of five hand-copied sed blocks:
SKILL.md lines ~349 and ~371 (re-entry), ~572 (base agreement), ~1039 (Step 9
output branch), and `remote-drift-check.md` ~40. Estimated saving ~60
procedure lines.

## Output

`BASE_BRANCH:<b>|<provenance>`, `OUTPUT_BRANCH:<b>|<provenance>`,
`WORKTREE:<path>` or `WORKTREE:none`, or the existing refusals
`UNSAFE_BRANCH:<b>` / `UNSAFE_WORKTREE:<p>` (charset + `check-ref-format`;
absolute path and `..` segment refused). Legacy defaults (`main`, with the
"legacy plan, no … field" provenance) unchanged. Never fall back from Output
to Base.

## Verification

Fixtures: full header, legacy header, `../../outside`, `aiwork/../x`,
absolute path, unsafe branch characters, duplicate header lines (first wins).
