---
Task: t2554_3_first_observed_edit.md
Parent Task: aitasks/t2554_live_agent_edit_attribution_and_comment_policy.md
Sibling Tasks: aitasks/t2554/t2554_1_comment_guidance.md, aitasks/t2554/t2554_2_edit_hook_feasibility.md, aitasks/t2554/t2554_4_concurrent_use_evaluation.md, aitasks/t2554/t2554_5_remaining_edit_adapters.md, aitasks/t2554/t2554_6_coordination_and_retrospective.md
Archived Sibling Plans: aiplans/archived/p2554/p2554_*_*.md
Base branch: main
Output branch: main
---

# Ship one proven adapter and a usable read-only who-edits command

This is the first end-to-end pilot. Read the actual t2554_2 findings and t1343's registry contract before planning. If t1343 has split, locate its delivered registry child and narrow the dependency only after verifying the interface. Never fork the registry to bypass it. No dependency on t1719, t1344 or completion of t2510. If no native completion qualifies, replan before implementation and retain declared-only lookup as fallback.

Parent task `aitasks/t2554_live_agent_edit_attribution_and_comment_policy.md` and approved design `aiplans/p2554_live_agent_edit_attribution_and_comment_policy.md`. Dependencies are t2554_2, t1343. Read completed sibling plans under `aiplans/archived/p2554/` first.

## Scope and files

- `ait` and `.aitask-scripts/aitask_who_edits.sh` for command dispatch, help, original cwd and read-only lookup.
- Use the actual t1343 writer and reader in `.aitask-scripts/lib/`. Add only the small event-to-session and destination join required by the selected native hook. Keep the adapter under `.aitask-scripts/` or its native plugin directory as established in the probe.
- `.aitask-scripts/aitask_setup.sh` and the selected agent's owned config fragment for opt-in install, status and removal. Extend setup tests alongside `tests/test_session_hook_install.sh`.
- `tests/test_who_edits.sh`, targeted writer/adapter tests and `website/content/docs/commands/who-edits.md` for the complete pilot and user examples.

## Existing interfaces

Consult `.aitask-scripts/aitask_session_hook.sh`, `.aitask-scripts/lib/agent_sessions.py`, `lib/data_symlinks.sh`, `aitask_task_worktree.sh resolve` and the enabled `aitask_integration.sh resolve` under `.aitask-scripts/`. Use existing session/lock evidence without new liveness state. The approved plan's “Minimal design” and “Checkout policy” apply. t2122 makes same-kind nested rebinding a negative control.

## Implementation

1. [ ] Select the first adapter from the matrix. Confirm success, verified task/session identity, replay behavior and destination metadata on the installed version. Missing proof stays unknown. Keep changes silent, opt-in, bounded and independent of the normal tool result.
2. [ ] Use the shared registry's repository and target checkout key, full task ID, agent and verified session. Within one session map merge `time[path] = max(previous, confirmed_time)` under a bounded writer lock and atomically replace the file. Use local completion time only with proven synchronous nonambiguous delivery. Preserve peers and other paths on failures. No raw payload, call ledger, generations or new store.
3. [ ] Resolve the actual endpoint before bypassing capture. Only confirmed shared successes produce observations. Consult the cross-checkout cases below. Git-derived dedicated evidence stays separate. Never infer authorship from dirty paths. No occupancy watcher, commit/abort writes, outstanding state or retirement.
4. [ ] Use existing setup merge patterns. Exercise installation twice, status, disabled use and removal without harming SessionStart or unrelated entries. Reject ambiguous config edits. Include practical instructions and how to disable capture.
5. [ ] Implement `ait who-edits -- <path>` from `AIT_INVOCATION_PWD`. Show all matching sessions with short tags, independent declaration and observation times, current liveness and current Git state. Display merge hints separately and disclose unknown outstanding authorship and missing coverage. Avoid index refresh and all writes on lookup. No public schema requirement.
6. [ ] Show a realistic use before commit. Document that empty results never prove safety and that a scoped commit may include another session's hunks. Do not alter approval, staging, archival, history or Codebrowser behavior.

## Destination checks

Resolve the actual destination independently of the actor. Test the shared root and a t2510 shared integration checkout, then a framework dedicated worktree and a t2510 child's own worktree. From a dedicated cwd target a shared absolute path. Where supported include a mixed call with the same relative path in both trees, the reverse direction, ambiguous endpoints, moves and partial failures. Skip patch parsing only with proven dedicated containment. Otherwise permit minimal destination extraction and retain independently confirmed shared successes. Dedicated changes stay Git-derived merge hints. Unrecognized roles and uncertain targets stay unknown. No occupancy tracking.

- **Shared acceptance example for t2554_6, t1343 and t1719.** Track both `docs/user guide.md` and `guide.md`. In shared checkout A, one task's approved plan explicitly targets only `docs/user guide.md` and mentions `docs/context.md` only as background. The same session successfully edits `src/extra.py` outside the plan, confirmed by its tool. Git shows a change to `src/extra.py` in another task’s verified dedicated checkout B. Check all results together. The target must resolve to the complete `docs/user guide.md` or unknown, with no claim on `guide.md`. A's `src/extra.py` edit must remain visible as observed even if the target is unknown. The context mention stays weak and cannot establish an edit or conflict. B's matching path is Git-derived potential merge risk only and carries no tool observation. A single task-wide label must neither suppress the confirmed edit nor strengthen the mention.

## Verification

- Run the new focused tests and the existing session hook, change surface and approval regression tests in scratch. Verify two concurrent agents can find each other before commit. Check no source or index writes from collection, and no registry writes from lookup or commit.
- Race two callbacks for different paths in one session and two sessions on one path. Replay duplicates and older timestamps. Simulate a partial commit, abort, crash, resume, switch, corrupt registry, missing hooks and existing dirt. Preserve recent observations while showing current Git and liveness independently.
- Manually inspect the pilot output with a real confirmed success, a declared-only peer and an unrelated dirty file. Repeat after a clean commit. Record any unsupported modes for child 4.

## Completion

At review distinguish measured outcomes, exclusions and untested cases. Record decisions and deviations in the final notes. Follow task-workflow Step 9 for gates, merge if applicable, cleanup and archival. Leave other children and the parent active.
