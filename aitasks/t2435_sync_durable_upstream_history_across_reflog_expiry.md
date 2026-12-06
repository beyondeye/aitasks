---
priority: low
effort: medium
depends: []
issue_type: enhancement
status: Ready
labels: [git, sync, concurrency, robustness]
gates: [risk_evaluated]
anchor: 1599
created_at: 2026-12-06 12:37
updated_at: 2026-12-06 12:37
---

## Context

t2407 made `ait sync` refuse to rebase, merge or push local-only commits unless the remote-tracking reflog verifies them. The task was rescoped at the user's direction: the existing remote-tracking history (the tracking ref's reflog) is the only record of past upstream commits, and durable history across reflog expiry is separate work. This is that work.

## Gap

The history check (`_sync_history_check` in `.aitask-scripts/aitask_sync.sh`, and `gm_boundary_check` in `lib/guarded_merge.sh`) sees only what the tracking reflog still holds. Two documented limitations follow, both in `website/content/docs/commands/sync.md` § "Rewound remote history" and in `aitask_sync.sh --help`:

1. **Selective expiry.** gc expires unreachable reflog entries (`gc.reflogExpireUnreachable`, 30 days by default) sooner than reachable ones. After a rewind, the entry recording the dropped tip is unreachable. It can expire while newer entries remain, so the reflog is non-empty and looks clean, and the older rewind goes undetected.
2. **A rebuilt reflog.** A reflog that was deleted or fully expired and then recreated by a later fetch holds only values from after the rebuild.

During t2407 a timestamp-based "coverage" rule (refuse unless the reflog holds an entry older than the oldest local-only commit) was tried and rejected. It deferred legitimate divergence after a rebuilt reflog, and it did not close the case when the timestamps were equal. Do not reintroduce it.

## Goal

A record of the upstream values this checkout observed that survives reflog expiry, so that an older rewind stays detectable. Design questions to settle:
- where it lives (it must not be pruned by gc);
- its bounded growth;
- how it is written on every fetch path (`ait sync`, pick-time `task_sync`, `ait git pull/push`);
- concurrency with parallel sessions;
- how a fresh clone bootstraps it (it currently defers once, until `./ait git push`).

## References

- `tests/test_sync_history_boundary.sh` (M-* cells pin the current missing-evidence behaviour)
- the archived plan for t2407
- t2434, the pick-time `task_sync` counterpart of the missing-evidence rule
