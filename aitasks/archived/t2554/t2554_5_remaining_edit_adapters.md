---
priority: medium-high
risk_code_health: medium
risk_goal_achievement: medium
effort: high
depends: [t2554_4]
issue_type: feature
status: Done
labels: [codeagent, concurrency, testing]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 1343
implemented_with: claudecode/opus5_6
created_at: 2026-12-16 17:02
updated_at: 2026-12-28 10:24
completed_at: 2026-12-28 10:24
archival_id: arc_f90a4ff49f4ad978
---

## Context

Extend the validated pilot to the remaining supported agents.

The initial adapter is chosen by evidence. Together the pilot and this child cover Claude Code, Codex and OpenCode. On entry read the actual t2554_4 review decision in its plan. Proceed only with an explicit decision to expand. Otherwise keep this work postponed. A tool can remain unsupported with evidence. Do not equate missing measurements with lack of capability.

Parent task `aitasks/t2554_live_agent_edit_attribution_and_comment_policy.md` and approved design `aiplans/p2554_live_agent_edit_attribution_and_comment_policy.md`. Dependencies are t2554_4. Read completed sibling plans under `aiplans/archived/p2554/` first.

## Key files to modify

- Extend the t2554_3 adapter locations under `.aitask-scripts/` or native plugin directories for the two remaining agents. Reuse the existing writer and checkout policy.
- Extend `.aitask-scripts/aitask_setup.sh` and the relevant owned config fragments without changing default capture behavior.
- `tests/data/edit_hooks/` and adapter-specific replay, setup and live tests beside the pilot's tests.
- Update `website/content/docs/commands/who-edits.md` and `aidocs/framework/edit_hook_feasibility.md` with the verified support table and latency.

## Reference files for patterns

Consult archived plans for children 2, 3 and 4 before choosing files. Compare existing Claude hook merge and Codex setup behavior in `.aitask-scripts/lib/claude_hooks_merge.py` and `.aitask-scripts/aitask_setup.sh`. Verify OpenCode's installed API. No assumed common patch syntax.

## Implementation plan

1. Recheck the versions and highest-use operations of the two agents outside the pilot. Select only combinations with verifiable successful change, session-to-task association and actual destination. Document limitations and a reproducible unsupported case when an operation cannot qualify.
2. Implement each supported adapter independently against the pilot writer. Prefer a self-contained completion. Claude Edit/Write paths, Codex patch results and OpenCode completed/error events require their own evidence checks. Never make an indication of intent count as a success.
3. Classify each reliable endpoint. Keep shared results visible even when other endpoints are dedicated or ambiguous. Use the supported native format only. Do not introduce a general parser, durable call tracking or occupancy management to increase coverage.
4. Use opt-in installation, status, upgrade and exact removal through existing setup. Preserve unrelated configuration and plugins. Test invalid config, simultaneous installations, disabled capture, missing components and failure isolation.
5. Update the command guide and support table with versions, supported operations, unknown cases, installation instructions and measured cost. Pass newly measured gaps to the final evaluation.

## Destination checks

Resolve the actual destination independently of the actor. Test the shared root and a t2510 shared integration checkout, then a framework dedicated worktree and a t2510 child's own worktree. From a dedicated cwd target a shared absolute path. Where supported include a mixed call with the same relative path in both trees, the reverse direction, ambiguous endpoints, moves and partial failures. Skip patch parsing only with proven dedicated containment. Otherwise permit minimal destination extraction and retain independently confirmed shared successes. Dedicated changes stay Git-derived merge hints. Unrecognized roles and uncertain targets stay unknown. No occupancy tracking.

## Verification steps

- For each remaining agent run sanitized positive and negative fixtures and a real smoke check when available. Exercise nesting, daemon routing, delayed completion, task switches, failures, moves and partial outcomes where applicable. Record untested cases.
- Reinstall and remove each adapter with preexisting hooks or plugins. Verify supported tools continue ordinary edits on a capture failure and leave their results unchanged.
- Compare pilot and additional agent output on the same path. Verify consistent task/session identity, no cross-session replacement and no regression to the first adapter.

## Interrupted split recovery

If the parent split is incomplete, use this direct chat request before doing child work.

> Recover the t2554 split directly from aiplans/p2554_live_agent_edit_attribution_and_comment_policy.md without picking a child. Reconcile the approved child table only.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-27T10:48:37Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-27T11:42:20Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-28T08:09:55Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-28T08:24:33Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:8b4673c96a912fe1

> **✅ gate:risk_evaluated** run=2026-12-28T08:24:33Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2554_5/risk_evaluated_2026-12-28T08:24:33Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-28T08:25:14Z status=pass attempt=1 type=human
>
> Note: archival:arc_f90a4ff49f4ad978
