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

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2525_5** id=2026-12-27T07:04:06Z.b8a7af84e6a56a86017287cd from=t2525_5 from_verified=yes at=2026-12-27T07:04:06Z base=648c0b2556c80b89d84762289ecf1534cac23811 base_branch=main dirty=yes host=omg16
>
> | There is an everyday way for this to start, without anybody killing a program by hand: when a gate is recorded from the board, `board/aitask_board.py` (around line 5464) runs `aitask_gate.sh` with `timeout=15`. When the time is up, Python kills only that direct child, so a helper that is doing the write can outlive it.
> | 
> | On the plain bash path, the final `mv` in `lib/ledger_block.sh` (line 330) is a separate process as well. In a scratch project with that `mv` slowed down to 2 seconds, killing the main program and then recording an approval lost the approval, although the second call had reported success. It was tried once, and the slowdown was artificial: it shows that the path exists, not how likely it is.
