---
priority: medium
effort: high
depends: []
issue_type: enhancement
status: Implementing
labels: [task-workflow, worktree]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 600
created_at: 2026-12-23 09:09
updated_at: 2027-01-01 12:17
---

## Origin

Deferred by the approved plan of t2510_3. t2510_9 (activating integration mode) depends on this task.

## Problem

Attended Codex approvals are bound to the checkout that asked the question. `_eligible()` in `.aitask-scripts/aitask_questions/approval.py` answers `foreign_project` when the session's `project` differs from `store.project`. A child of a parent with an integration branch is reviewed and committed in the integration worktree, a different checkout from the main one that holds the task data.

t2510_3 therefore refuses integration children under attended Codex: `aitask_gate.sh codex-attended`, used by `.claude/skills/task-workflow/integration-child.md`.

## Goal

An attended Codex session can ask, claim and commit an approval for a change that lives in a linked worktree of the same repository, and the receipt records which checkout and branch it covers.

## Points to settle in planning

- Which identity replaces the plain project path. A linked worktree of the same repository must be accepted; an unrelated checkout must still be refused.
- `commit-approved` must land on the reviewed checkout's branch, never on the main checkout's.
- Existing receipts must stay readable.
- Then remove the refusal in `integration-child.md` with its tests, regenerate the renders and goldens, and check the rules in `.agents/skills/codex_tool_mapping.md`.

## Verification

- A linked-worktree approval commits on that worktree's branch and records its gate.
- An unrelated checkout still answers `foreign_project`.
- The integration suite's attended-Codex refusal tests are replaced by tests of the working route.
