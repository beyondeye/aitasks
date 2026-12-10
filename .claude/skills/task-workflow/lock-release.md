# Lock Release Procedure

Releases one task's lock. Input: `<task_num>` — any task id (`16` or `16_2`),
the one whose lock is being given up.

**Callers** — every place the workflow gives a lock back without archiving:
- Task Abort Procedure (`task-abort.md`);
- Premise Staleness Procedure (`premise-staleness.md`) — "Postpone" and the
  ownership-lost exits;
- Approved-Plan Stop Sequence (`plan-approved-stop.md`);
- `SKILL.md` Step 7 — the risk-mitigation "before" stop;
- Crash Recovery Procedure (`crash-recovery.md`) — "Pick a different task";
- the parent demotions in `planning.md` (child-task decomposition) and
  `cross-repo-child-assignment.md` Step 4, which release the **parent's** lock.

Archival does **not** use this procedure: `aitask_archive.sh` releases the locks
of the archived task (and of a parent archived with its last child) itself.

**Procedure:**

- Release the lock (best-effort, idempotent):
  ```bash
  ./.aitask-scripts/aitask_lock.sh --unlock <task_num> 2>/dev/null || true
  ```
  This is safe to call even if no lock was acquired (e.g., lock branch not initialized, or lock acquisition was skipped due to infrastructure issues). It succeeds silently in all these cases.
