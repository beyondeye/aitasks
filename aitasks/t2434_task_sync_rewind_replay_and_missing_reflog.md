---
priority: medium
effort: low
depends: []
issue_type: bug
status: Implementing
labels: [git, sync, concurrency, robustness]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 1599
followup_kind: upstream_defect
created_at: 2026-12-06 12:35
updated_at: 2026-12-06 12:47
---

## Origin

Spawned from t2407 during Step 8b review.

## Upstream defect

- `.aitask-scripts/lib/task_utils.sh:1606-1611` — the pick-time `task_sync` clean-tree fallback to `pull --rebase` can replay a patch a rewound remote dropped when no fork-point exists, and its `gm_boundary_check` has no explicit missing-evidence rule (an empty or missing tracking reflog yields a plausible fork point).

## Diagnostic context

t2407 hardened `ait sync` (`aitask_sync.sh`) against republishing commits a rewound or rewritten remote dropped:

- After each fetch, local-only commits are checked against the remote-tracking reflog before anything rebases, merges or pushes them. The check has two rules:
  1. **Explicit missing evidence:** the tracking ref has no reflog, or an empty one. With no reflog entries, `git merge-base --fork-point` falls back to the ref's current tip. After a rewind that tip is the rewound upstream, so the result is a plausible fork point equal to the merge base. A fresh `git clone` writes remote-tracking refs without a reflog.
  2. **Rewind detection:** `gm_boundary_check` (t1956).
- The rebase is `rebase --no-fork-point --no-autostash <checked U>` instead of `pull --rebase`. That means no second fetch, and the replay set is exactly the checked `U..H`.

The pick-time `task_sync` in `lib/task_utils.sh` keeps the same class of hole:
- its clean-tree fallback still runs `pull --rebase`, which fetches again and, without a fork-point, replays the dropped patch;
- its `gm_boundary_check` call has no missing-evidence rule, so an empty or missing reflog is fooled the same way.

Reference implementation: `_sync_history_check` / `_history_gate` in `.aitask-scripts/aitask_sync.sh`, and `tests/test_sync_history_boundary.sh`, especially the M-deleted / M-expired / M-clone / M-rebuilt cells. Durable history across reflog expiry is separate work and out of scope here.

## Suggested fix

In `task_sync`, adopt the explicit missing-or-empty reflog refusal before `gm_boundary_check`, and replace the `pull --rebase` fallback with a rebase onto the already-fetched, checked upstream. Pin both with cells modelled on the t2407 ones in `tests/test_task_sync_recovery.sh`.
