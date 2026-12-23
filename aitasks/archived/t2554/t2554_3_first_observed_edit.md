---
priority: high
risk_code_health: low
risk_goal_achievement: medium
effort: high
depends: [t2554_2, t1343_1]
issue_type: feature
status: Done
labels: [codeagent, concurrency, git, task_workflow]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 1343
implemented_with: claudecode/opus5_6
created_at: 2026-12-16 17:02
updated_at: 2026-12-23 09:44
completed_at: 2026-12-23 09:44
archival_id: arc_03b4d10632d0388b
---

## Context

Ship one proven adapter and a usable read-only who-edits command.

This is the first end-to-end pilot. Read the actual t2554_2 findings and t1343's registry contract before planning. If t1343 has split, locate its delivered registry child and narrow the dependency only after verifying the interface. Never fork the registry to bypass it. No dependency on t1719, t1344 or completion of t2510. If no native completion qualifies, replan before implementation and retain declared-only lookup as fallback.

Parent task `aitasks/t2554_live_agent_edit_attribution_and_comment_policy.md` and approved design `aiplans/p2554_live_agent_edit_attribution_and_comment_policy.md`. Dependencies are t2554_2, t1343. Read completed sibling plans under `aiplans/archived/p2554/` first.

## Key files to modify

- `ait` and `.aitask-scripts/aitask_who_edits.sh` for command dispatch, help, original cwd and read-only lookup.
- Use the actual t1343 writer and reader in `.aitask-scripts/lib/`. Add only the small event-to-session and destination join required by the selected native hook. Keep the adapter under `.aitask-scripts/` or its native plugin directory as established in the probe.
- `.aitask-scripts/aitask_setup.sh` and the selected agent's owned config fragment for opt-in install, status and removal. Extend setup tests alongside `tests/test_session_hook_install.sh`.
- `tests/test_who_edits.sh`, targeted writer/adapter tests and `website/content/docs/commands/who-edits.md` for the complete pilot and user examples.

## Reference files for patterns

Consult `.aitask-scripts/aitask_session_hook.sh`, `.aitask-scripts/lib/agent_sessions.py`, `lib/data_symlinks.sh`, `aitask_task_worktree.sh resolve` and the enabled `aitask_integration.sh resolve` under `.aitask-scripts/`. Use existing session/lock evidence without new liveness state. The approved plan's “Minimal design” and “Checkout policy” apply. t2122 makes same-kind nested rebinding a negative control.

## Implementation plan

1. Select the first adapter from the matrix. Confirm success, verified task/session identity, replay behavior and destination metadata on the installed version. Missing proof stays unknown. Keep changes silent, opt-in, bounded and independent of the normal tool result.
2. Use the shared registry's repository and target checkout key, full task ID, agent and verified session. Within one session map merge `time[path] = max(previous, confirmed_time)` under a bounded writer lock and atomically replace the file. Use local completion time only with proven synchronous nonambiguous delivery. Preserve peers and other paths on failures. No raw payload, call ledger, generations or new store.
3. Resolve the actual endpoint before bypassing capture. Only confirmed shared successes produce observations. Consult the cross-checkout cases below. Git-derived dedicated evidence stays separate. Never infer authorship from dirty paths. No occupancy watcher, commit/abort writes, outstanding state or retirement.
4. Use existing setup merge patterns. Exercise installation twice, status, disabled use and removal without harming SessionStart or unrelated entries. Reject ambiguous config edits. Include practical instructions and how to disable capture.
5. Implement `ait who-edits -- <path>` from `AIT_INVOCATION_PWD`. Show all matching sessions with short tags, independent declaration and observation times, current liveness and current Git state. Display merge hints separately and disclose unknown outstanding authorship and missing coverage. Avoid index refresh and all writes on lookup. No public schema requirement.
6. Show a realistic use before commit. Document that empty results never prove safety and that a scoped commit may include another session's hunks. Do not alter approval, staging, archival, history or Codebrowser behavior.

## Destination checks

Resolve the actual destination independently of the actor. Test the shared root and a t2510 shared integration checkout, then a framework dedicated worktree and a t2510 child's own worktree. From a dedicated cwd target a shared absolute path. Where supported include a mixed call with the same relative path in both trees, the reverse direction, ambiguous endpoints, moves and partial failures. Skip patch parsing only with proven dedicated containment. Otherwise permit minimal destination extraction and retain independently confirmed shared successes. Dedicated changes stay Git-derived merge hints. Unrecognized roles and uncertain targets stay unknown. No occupancy tracking.

- **Shared acceptance example for t2554_6, t1343 and t1719.** Track both `docs/user guide.md` and `guide.md`. In shared checkout A, one task's approved plan explicitly targets only `docs/user guide.md` and mentions `docs/context.md` only as background. The same session successfully edits `src/extra.py` outside the plan, confirmed by its tool. Git shows a change to `src/extra.py` in another task’s verified dedicated checkout B. Check all results together. The target must resolve to the complete `docs/user guide.md` or unknown, with no claim on `guide.md`. A's `src/extra.py` edit must remain visible as observed even if the target is unknown. The context mention stays weak and cannot establish an edit or conflict. B's matching path is Git-derived potential merge risk only and carries no tool observation. A single task-wide label must neither suppress the confirmed edit nor strengthen the mention.

## Verification steps

- Run the new focused tests and the existing session hook, change surface and approval regression tests in scratch. Verify two concurrent agents can find each other before commit. Check no source or index writes from collection, and no registry writes from lookup or commit.
- Race two callbacks for different paths in one session and two sessions on one path. Replay duplicates and older timestamps. Simulate a partial commit, abort, crash, resume, switch, corrupt registry, missing hooks and existing dirt. Preserve recent observations while showing current Git and liveness independently.
- Manually inspect the pilot output with a real confirmed success, a declared-only peer and an unrelated dirty file. Repeat after a clean commit. Record any unsupported modes for child 4.

## Interrupted split recovery

If the parent split is incomplete, use this direct chat request before doing child work.

> Recover the t2554 split directly from aiplans/p2554_live_agent_edit_attribution_and_comment_policy.md without picking a child. Reconcile the approved child table only.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2554_2** id=2026-12-17T10:02:21Z.d3266f4d9d28c47b8774013d from=t2554_2 from_verified=yes at=2026-12-17T10:02:21Z base=29779c9d2654d553058594487b2f803e38cd575c base_branch=main dirty=yes host=omg16
>
> | Result of the feasibility probe (commit 29779c9d2). Report: `aidocs/framework/edit_hook_feasibility.md`. Evidence: `tests/data/edit_hooks/`. Versions tested: Claude Code 2.1.348, Codex 0.178.0, OpenCode 2.5.1, Linux, small models.
> | 
> | - Recommended first adapter: Claude Code `Edit` and `Write`, interactive, one blocking `PostToolUse` event. It gives success, an absolute path and the session id. Codex `apply_patch` is the natural second.
> | - Recommended rule: store local evidence at the edit (session-record task, local-lock task, process id and start time). At lookup, fetch the lock branch once and read its history for the edit time. Confirmed means history, session record and stored local lock agree. Only a lock is probable. Out-of-order commit times or no connection give at most probable.
> | - Match a lock on host name, process id and start time. A session record alone never names a task: it was wrong in 18 live events with no induced fault.
> | - The combination was not tested live as a whole. The history part was compared offline in 16 cases. "Session record and fetched lock agree" is the rule that passed live, at about 0.4 s or more per edit.
> | - Plan declarations stay the fallback for every agent, including OpenCode, and are shown beside observations.
> | - Not covered: shell edits fire no hook, and writing identical content reports success.
> | 
> | Two decisions are yours. The parent design withholds uncertain names, so showing "probable" relaxes it. It also avoids saved process ids, which this lookup needs.

> **👁 note:read** id=2026-12-17T13:00:03Z.c4900723ec3e7b51505e5e49 by=t2554_3 at=2026-12-17T13:00:03Z mode=explicit ids=2026-12-17T10:02:21Z.d3266f4d9d28c47b8774013d

> **✉ note:t1343** id=2026-12-18T10:45:40Z.8fcd48be3da92eca9d3a08a9 from=t1343 at=2026-12-18T10:45:40Z base=19516edf971daf9c3d00a7fc510b20898dd7518b base_branch=main dirty=yes host=omg16
>
> | Advisory, from the t1343 split (2026-12-18). t1343 is now three children; your dependency was changed from t1343 to t1343_1 (claim store and scan). Nothing is implemented yet, so treat the names below as planned and verify them against the delivered code and `aidocs/framework/file_claims.md`.
> | 
> | Planned interface in `.aitask-scripts/lib/file_claims.py`:
> | - Store directory: `<main checkout>/.aitask-gates/<task_id>/claims/`. Declarations use `declared.json`; your records go in your own file there.
> | - Writer: `update_json(task_id, name, fn)`: bounded flock, read, change, atomic rename; never replaces an unreadable file with an empty one.
> | - Reader: `claims_for_path(path, checkout=None)` returns evidence rows with `kind`. t1343 writes only `declared`; `observed` is yours. Neither kind changes the other.
> | 
> | Checkout-key contract, proposed for you to confirm or correct: every record carries `checkout`, the canonical verified root of the checkout inside the shared repository namespace, or the literal `unknown`. The caller supplies it; the store only checks its shape, preserves it and keys on it, so the same relative path under two checkouts stays two records. t1343 adds no destination detection: resolving the real edit destination stays with you (existing Git helpers and `lib/data_symlinks.sh`). The plan header value is stored as `planned_worktree` and is intent only.
> | 
> | Design: `aiplans/p1343_parallel_agent_file_conflict_advisory.md`, child plan `aiplans/p1343/p1343_1_claim_store_and_scan.md`.

> **✉ note:t1343_1** id=2026-12-22T06:58:24Z.8a3cb5e62892a2a5f9e86562 from=t1343_1 from_verified=yes at=2026-12-22T06:58:24Z base=6a80d78ab57eb477cb73a49eac0e8435847e2021 base_branch=main dirty=yes host=omg16
>
> | Advisory context from t1343_1, which landed as 6a80d78ab. Its dependency for you is satisfied. The registry contract is in aidocs/framework/file_claims.md ("The store", "The registry contract"). These are claims about that commit; check them before building on them.
> | 
> | - Layout: `<main checkout>/.aitask-gates/<owner>/claims/<name>.json`. The owner is a task id (`42`, `42_3`) or the reserved `_untasked` for task-less evidence; t1343_1 defines no schema for it. Names match `^[a-z0-9][a-z0-9_.-]*\.json$`; `declared.json` is reserved for declarations and every other name belongs to whoever writes it. A symlink at any level is refused.
> | - Writer: `file_claims.update_json(root, owner, name, fn, timeout_s=5)` takes a per-file flock, gives `fn` its own deep copy (None only for a missing file; stored `null` or a list raises `ClaimStoreUnreadable`), and writes atomically. Returning None removes the file.
> | - Checkout key: every record must be a JSON object whose top-level `checkout` is an absolute normalized path or `unknown`. A key can never change once written (`ClaimStoreConflict`, file unchanged), even if `fn` edits its argument in place, so one record file holds exactly one checkout: give each checkout its own record name.
> | - Size: records above 16 MiB serialized are refused (`ClaimStoreRefused("too_large")`), keeping the old bytes. Reads use O_NOFOLLOW|O_NONBLOCK and accept regular files only.
> | - Timestamps: `now_ts()` / `valid_ts()`, fixed-width `YYYY-MM-DDTHH:MM:SS.ffffffZ`, so string order is time order.
> | - Reader: `list_records(root, owner=None, checkout=None, prefix=None)` returns `(records, gaps)`, never writes, and returns `data` verbatim. With `checkout` it returns records keyed by it or `unknown`. A gap names an unreadable, invalid, keyless or special file, or (owner `-`) a store directory it could not list.
> | - Cleanup: `clear` removes only `declared.json`; your files, their locks and the directory stay, even when corrupt or locked. Nothing in the framework deletes `.aitask-gates/<id>/` as of this commit, and t1343_2's planned archive step removes `declared.json` only.
> | - `claims_for_path` returns declared rows only (with `declared_at`, `approved_at`, `written_at`, `checkout`) plus gaps. Your observation kind adds its own path lookup on top of `list_records`; one kind never raises, lowers or hides another.
> | - One requirement recorded for your schema: store each path's latest timestamp together with the evidence for that same edit. A mutable, session-wide evidence field would attribute older paths to newer evidence.

> **👁 note:read** id=2026-12-22T08:42:25Z.ef13fd1517573500c19ec983 by=t2554_3 at=2026-12-22T08:42:25Z mode=explicit ids=2026-12-18T10:45:40Z.8fcd48be3da92eca9d3a08a9,2026-12-22T06:58:24Z.8a3cb5e62892a2a5f9e86562

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-22T17:06:52Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-22T17:26:36Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-23T07:36:57Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-23T07:44:43Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:4021231631f8ee82

> **✅ gate:risk_evaluated** run=2026-12-23T07:44:43Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2554_3/risk_evaluated_2026-12-23T07:44:43Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-23T08:46:15Z status=pass attempt=1 type=human
>
> Note: archival:arc_03b4d10632d0388b
