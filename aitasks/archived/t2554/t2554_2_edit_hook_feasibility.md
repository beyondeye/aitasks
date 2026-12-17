---
priority: high
risk_code_health: low
risk_goal_achievement: medium
effort: medium
depends: []
issue_type: test
status: Done
labels: [codeagent, testing, concurrency]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 1343
implemented_with: claudecode/fable5_2
created_at: 2026-12-16 17:02
updated_at: 2026-12-17 12:02
completed_at: 2026-12-17 12:02
---

## Context

Prove which native completions can support a trustworthy pilot.

This is checkpoint A. Start alongside t1343 and the independent comment work. The first usable adapter is undecided. Verify the event, task identity and destination before committing to a common writer. Documentation and tool versions alone establish no working combination. This child should leave a reproducible capability report, not a production capture stack.

Parent task `aitasks/t2554_live_agent_edit_attribution_and_comment_policy.md` and approved design `aiplans/p2554_live_agent_edit_attribution_and_comment_policy.md`. This child has no prerequisites.

## Key files to modify

- `tests/data/edit_hooks/` for minimal synthetic success, failure and ambiguous fixtures with version and invocation mode.
- `tests/test_edit_hook_probe.sh` or the repository's equivalent isolated live harness for reproducible trials, with clear skip reasons.
- `aidocs/framework/edit_hook_feasibility.md` for the operation matrix, measurements, recommended pilot and unresolved gaps. Use the final child plan notes to link the decision.

## Reference files for patterns

Read `.aitask-scripts/aitask_session_hook.sh`, `.aitask-scripts/lib/agent_sessions.py` and `tests/test_session_hook_live.sh` for pane identity and fixture isolation. Account for t2122 (same-kind nesting), daemon routing and blank-only fill_task. Check [Claude Code](https://code.claude.com/docs/en/hooks), [Codex](https://developers.openai.com/codex/hooks/) and [OpenCode](https://opencode.ai/docs/build/plugins/server) against installed versions. Planning inventory was 2.1.346, 0.177.3 and v2.5.1 respectively.

## Implementation plan

1. Use disposable projects, isolated config and synthetic files. Record version, mode and opt-in installation route. Keep source, raw tool payloads, transcripts and credentials out of artifacts. Do not disturb personal setup or live sessions.
2. Exercise Claude Edit and Write, Codex apply_patch and supported OpenCode file tools. Inspect pre and completion semantics for edits, creates, no-op, refused, failed, partial, duplicated, deleted, moved and multi-file calls. Require a reliable mutation outcome per claimed endpoint.
3. Check whether the native session can be tied uniquely to the correct task including child suffix at completion. Cover framework and manual starts, task switches, nested same-kind and different-kind sessions, resume, daemon delivery and delayed callbacks. Never use a pane or the last active task alone.
4. Record final destination metadata available before parsing, absolute and rewritten paths, guaranteed containment, path base, and whether mixed worktree operations are allowed. Reproduce the cross-checkout cases below where supported. Reject guesses and full general-purpose parsing.
5. Collect sample sizes and p50/p95 added time versus hooks disabled. Separate actual trials from synthetic replays. Classify supported, unsupported and untested per version and operation. Keep setup coexistence and identity costs visible.
6. Recommend the most useful reliable common operation with the least setup and correlation. Prefer a self-contained successful completion. Justify any temporary join by measured need. Coordinate the minimum evidence with t1343 and record the decision for child 3. If none qualify, document the gap and require replanning before shipping observations.

## Destination checks

Resolve the actual destination independently of the actor. Test the shared root and a t2510 shared integration checkout, then a framework dedicated worktree and a t2510 child's own worktree. From a dedicated cwd target a shared absolute path. Where supported include a mixed call with the same relative path in both trees, the reverse direction, ambiguous endpoints, moves and partial failures. Skip patch parsing only with proven dedicated containment. Otherwise permit minimal destination extraction and retain independently confirmed shared successes. Dedicated changes stay Git-derived merge hints. Unrecognized roles and uncertain targets stay unknown. No occupancy tracking.

## Verification steps

- Run the probe with and without each available binary and replay sanitized controls. Confirm disabled or broken hooks leave ordinary editing and existing config unchanged.
- Inspect per-operation results for wrong task, wrong path and false success. A single false named writer disqualifies that combination. Report unavailable live cases explicitly.
- Verify at least one recommended case on a real native completion before marking it supported. If none qualify, state this explicitly instead of promoting a fixture.

## Interrupted split recovery

If the parent split is incomplete, use this direct chat request before doing child work.

> Recover the t2554 split directly from aiplans/p2554_live_agent_edit_attribution_and_comment_policy.md without picking a child. Reconcile the approved child table only.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-16T21:39:17Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-16T22:14:58Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-17T09:41:43Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-17T10:02:32Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:7a7da7c274a8cab7

> **✅ gate:risk_evaluated** run=2026-12-17T10:02:32Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2554_2/risk_evaluated_2026-12-17T10:02:32Z-risk_evaluated-a1.log`
