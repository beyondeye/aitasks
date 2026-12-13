---
priority: medium
effort: low
depends: []
issue_type: bug
status: Ready
labels: [skills, gates]
gates: [risk_evaluated]
anchor: 2464
followup_kind: upstream_defect
created_at: 2026-12-13 21:52
updated_at: 2026-12-13 21:52
---

## Origin

Spawned from t2494 during Step 8b review.

## Upstream defect

- `.aitask-scripts/lib/task_utils.sh:1832` — `task_sync` (the pick-time pull) still runs a config-driven `_task_pull_rebase` with no `_task_data_upstream_check`. With `aitask-data` tracking `origin/main`, it would rebase `main` into the data worktree, the same exposure t2494 closed on the push side.
- `.agents/skills/aitask-web-merge/SKILL.md` and `.opencode/skills/aitask-web-merge/SKILL.md` — the Codex/OpenCode web-merge ports lack the `publish-data` route entirely (0 references). They predate the route and were never ported.

## Diagnostic context

t2494 scoped the task-data push (`task_push` / `task_data_converge` in `lib/task_utils.sh`) to `refs/heads/aitask-data`, in two stages:

- `_task_data_upstream_check` is the incoming identity check. It requires `HEAD == refs/heads/aitask-data`, exactly one `branch.aitask-data.merge` value equal to that ref, and an effective `branch.aitask-data.remote` that is not `.`.
- `_task_push_target` is the outgoing push-policy stage.

A refusal is terminal (`push_target_invalid`): nothing is pushed or pulled. The push cycle's retry pull is also bound to the checked upstream (`_task_pull_rebase <up_remote> refs/heads/aitask-data`).

`task_sync` was out of scope. It calls `_task_pull_rebase` with no arguments (config-driven) and never runs the incoming identity check. A data worktree whose `aitask-data` branch tracks `origin/main` (or holds two `merge` values) is therefore still pulled from the wrong branch at pick time. t2494's tests 71, 75 and 76 show the shape of the hazard, and the "76 control" case shows the unchecked config-driven pull importing `main`.

## Suggested fix

In `task_sync`, run `_task_data_upstream_check` before pulling, and pass the checked `<remote> refs/heads/aitask-data` to `_task_pull_rebase`. Make a refusal terminal, with the `push_target_invalid` reason and hint. Reuse t2494's `setup_linked_data_worktree` fixture in `tests/test_task_push.sh`. For the ports, port the `publish-data` step (6b) of `.claude/skills/aitask-web-merge/SKILL.md` to the Codex and OpenCode trees, or split it into its own task.
