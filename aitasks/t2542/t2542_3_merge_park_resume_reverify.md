---
priority: high
effort: medium
depends: [t2542_2]
issue_type: feature
status: Ready
labels: [task-workflow, git, worktree, merge-broker]
gates: [risk_evaluated]
anchor: 2542
created_at: 2026-12-18 00:01
updated_at: 2026-12-18 00:01
---

## Context

Parent t2542 (full design: `aiplans/p2542_merge_workspace_publish_without_clean_root.md`,
sections "Broker flow" and "t2542_3"). Depends on t2542_2 (workspace, `verify-begin`/`verify-end`,
`publish`) and t2542_1 (publish protocol).

When publish refuses with `ROOT_OVERLAP`, `ROOT_BUSY`, `ROOT_LOCKED`, `TARGET_NOT_CHECKED_OUT` or
`TARGET_ADVANCED`, the merge must not block other merges: it is **parked** (record + refs kept,
mutex released) and resumed later. `TARGET_ADVANCED` always re-merges and re-verifies, bounded
to 3 rounds, then the user decides.

## Key Files to Modify

- `.aitask-scripts/aitask_merge_task.sh`: `resume <task>`, `parked`, `discard-parked`; parking on
  publish refusals; record `<git-common-dir>/aitask-merge/parked/<task>.json` + refs
  `refs/aitask-merge/<task>/{merged,verified}`; retry count in the record; a record/ref/commit that
  is missing or corrupt → `PARKED_INVALID:<reason>` (the merge is then redone from the task branch).
  `resume`: approval or source no longer stands → `SOURCE_CHANGED` / `APPROVAL_REFUSED:<reason>`,
  never re-merged (checked before taking the mutex, and again at the publish cutoff); both stand,
  target still X, evidence matches → publish; target moved or evidence mismatched → re-merge the
  SAME approved revision on the new tip, replay recorded repair commits with `cherry-pick`,
  verify again; conflict → existing `MERGE_CONFLICT` path.
- `.claude/skills/task-workflow/merge-broker.md` rows (one per new verdict); goldens.
- `aidocs/codeagents/codex_questions.md` and `.agents/skills/codex_tool_mapping.md` (Codex-specific
  surface): the merge guard is asked at `begin`, `publish` and `resume`. `aitask_questions/approval.py`
  itself is not expected to change. Helper allowlists already cover `aitask_merge_task.sh`;
  `merge_publish.py` is broker-internal, so no allowlist entry.

## Reference Files for Patterns

- `aitask_gate.sh merge-guard` (~1009-1037) and `aitask_questions/approval.py merge()`.
- Existing reservation/record handling in `aitask_merge_task.sh`; `tests/test_merge_lock_broker.sh`.

## Verification

An unrelated merge proceeds while one is parked; resume with unchanged and advanced target;
repairs replayed; a re-merge conflict; the same `approved_rev` accepted again and a different one
refused; an approval revoked while parked and a task branch moved while parked → both refused,
nothing published; evidence from an older round refused; pin with a test that no approval site
(Step 9 `merge_approved`, Codex `merge-guard`) binds the target's old tip. Suites:
`tests/test_merge_lock_broker.sh`, `tests/test_merge_lock_concurrency.sh`,
`tests/test_merge_broker_rendered_verdicts.sh`, `tests/test_skill_render_task_workflow.sh`,
`aitask_skill_verify.sh`, `shellcheck`.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2648** id=2026-12-27T08:06:31Z.436283e8a0a57f9be122bfc2 from=t2648 at=2026-12-27T08:06:31Z base=648c0b2556c80b89d84762289ecf1534cac23811 base_branch=main dirty=yes host=omg16
>
> | Advisory from t2648, the brainstorm on merge policy for parallel agents. It adds no dependency or change to the approved scope of t2542_3.
> | 
> | When main advances faster than verification finishes, repeated retries can prevent a merge from ever completing. Keep the planned three-round limit and user decision, re-verify each changed candidate, and retain valid approval for the same source revision and target branch when only the target advances. Keeping retry decisions separate from publication checks will make later changes easier. Test selection through ait testmap could reduce the cost of each round without skipping re-verification.
