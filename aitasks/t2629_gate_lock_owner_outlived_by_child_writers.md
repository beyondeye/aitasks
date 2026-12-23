---
priority: low
effort: medium
depends: []
issue_type: bug
status: Ready
labels: [bash_scripts, concurrency]
gates: [risk_evaluated]
anchor: 2170
followup_kind: upstream_defect
created_at: 2026-12-23 12:36
updated_at: 2026-12-23 12:36
---

## Origin

Spawned from t2605 during Step 8b review.

## Upstream defect

- `.aitask-scripts/aitask_gate.sh:565` — the ledger locks name the main process while child processes do the write, so if only the main process is killed, a contender can reclaim the locks during that write

## Diagnostic context

`stale_lock.sh` treats a lock as reclaimable once its recorded PID is dead. The gate sections record the main shell's PID, but the write runs in children: `awk` or `cat` on the bash path, Python under `AIT_GATES_BACKEND=python`, and a command substitution that runs Python for `append --only-if-archived-by`. If the main process alone is killed, a surviving child can still replace the file after another writer has reclaimed the locks.

The window is one short append. On the plain bash path the final `mv` is started by the main shell, so a dead main shell normally means no replace. The Python and guarded paths replace the file inside the child and are the ones to check first. t2605 fixed the equivalent problem in `ait note`, whose whole locked section ran in a subshell. This case was not reproduced.

## Suggested fix

Reproduce it first on the Python and guarded paths. If it is confirmed, have the child that replaces the file check that its lock is still held immediately before the replace, or make the lock's recorded holder the process that writes.
