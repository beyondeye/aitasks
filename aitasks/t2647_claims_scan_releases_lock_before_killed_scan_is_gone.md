---
priority: low
priority_changed_at: 1798359550158-082949d6
priority_reasons: [edge_case]
priority_explanation: "Nothing in the framework uses the scan form with this gap; only someone typing `ait claims scan --max-age` by hand can hit it. The cost is a second read-only scan beside the remains of the first, for about 21 ms."
priority_verified_at: 2026-12-27 10:19
effort: low
depends: []
issue_type: bug
status: Ready
labels: [task_workflow]
gates: [risk_evaluated]
anchor: 1343
followup_kind: upstream_defect
created_at: 2026-12-27 09:00
updated_at: 2026-12-27 10:19
---

## Origin

Spawned from t1343_5 during Step 8b review.

## Upstream defect

- `.aitask-scripts/lib/file_claims.py:1577 — a scan without the new arguments (ait claims scan --max-age) releases the scan lock when run_bounded returns, which can be before a killed scan's process group is gone; other run_bounded callers have the same gap`

The line number is that of commit 648c0b255.

## Diagnostic context

- `run_bounded` waits only for the process it started. After a timeout it kills the whole process group, but a child that ignores SIGTERM can outlive the leader for a moment. Measured in t1343_5 with such a child: the group was still alive on return in 12 of 12 runs, for up to 21 ms.
- `cached_scan` holds the scan lock only until `run_bounded` returns, so another process can start a second scan of the same checkout during that time.
- t1343_5 closed this for callers that pass `cancelled`, `grace` or `may_start`: they confirm that the group is gone (`bounded_run.wait_group_gone`) and otherwise keep the lock until it is. Callers without these arguments were left unchanged on purpose. See `aidocs/framework/file_claims.md`, "The lock outlives a killed scan".

## Suggested fix

Use the same confirmation in the default path of `_refresh`. A command-line process may exit right after the call, so check first whether a short bounded wait is enough there and whether the thread that keeps the lock is needed at all. After a normal exit, do not check the group: `git status` may have started a long-lived `fsmonitor` daemon in it. Then list the other `run_bounded` callers and decide for each whether returning early matters.
