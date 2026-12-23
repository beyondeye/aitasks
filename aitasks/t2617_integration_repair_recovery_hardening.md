---
priority: medium
effort: medium
depends: []
issue_type: enhancement
status: Ready
labels: [task-workflow, worktree]
gates: [risk_evaluated]
anchor: 600
created_at: 2026-12-23 09:10
updated_at: 2026-12-23 09:10
---

## Origin

Deferred by the approved plan of t2510_3.

## Problem

When verification in an integration worktree needs a repair, `aitask_integration.sh repair-open` writes a marker and `repair-close` closes it. If the session ends in between, the next pick reads `open` or `ambiguous` from `repair-state` and stops safely, keeping the lock and the work. Recovery is then manual: the user follows printed instructions, and an `ambiguous` marker must be inspected and deleted by hand.

## Goal

A guided recovery in `.claude/skills/task-workflow/integration-child.md`:

- show what the interrupted repair changed and let the user choose what to commit or discard;
- a confirmed reset for an `ambiguous` marker, through a helper verb instead of a manual delete;
- a history of closed and reset markers, so a later reader can see what happened.

## Constraints

- Every doubtful answer still stops with the evidence kept.
- Nothing is discarded without the user's explicit choice; no profile answers that question.
- Other sessions can share the integration worktree. Changes the marker cannot attribute to this task are listed, never touched.

## Verification

Extend `tests/test_task_workflow_integration.sh`: resume from `open` with and without changes, reset of `ambiguous` with and without confirmation, and foreign changes left untouched.
