---
Task: t2554_live_agent_edit_attribution_and_comment_policy.md
Base branch: main
Output branch: main
---

# Live edit attribution and comment policy

This parent delivers a design and a set of independently pickable tasks. It changes no product code. The IDs below are proposed until the creation helper returns their paths. Pick a child for implementation. For an interrupted split, use the direct recovery request below. A normal parent pick switches to child selection as soon as children exist.

## Ownership and sequencing

Checked at pick on 2026-12-16. The three related tasks are Ready, with no children or active plans. These are the proposed boundaries for coordination.

- [t1343](../aitasks/t1343_parallel_agent_file_conflict_advisory.md) owns the **only** registry, normalized path API, automatic plan declarations, phase and overlap scan, unclaimed dirt and minimonitor mark, detail and count. Keep Git-derived worktree changes separate from shared-checkout observations. Include observation fields in v1 so the monitor and admission can read them before adapters ship. Keep t666's incorporated planning check. Use the existing preflight for peer conflicts. Do not add a second prompt, optional model call, hard stop or exclusive reservation. At review, recheck scope and dirt without assigning dirt to whoever entered review. The extractor fix landed in t1275 (26c4b7781).
- [t1719](../aitasks/t1719_adopt_declared_claims_backend_for_admission_checker.md) owns the in-flight evidence change in `.aitask-scripts/lib/parallel_admission_collect.py`, including batch and replay parity. It already depends on t1343 and the landed t1569_4 (2384e4a64). Preserve `decide()`, cause codes, CLI grammar and confirm/warn/off in `.claude/skills/task-workflow/parallel-admission.md`. No new blocking mode. Distinguish strong same-checkout overlaps from weaker context. Cross-checkout Git matches signal potential merge overlap only. Preserve the t1688 description fallback and its caveat. Keep the time-of-check warning.
- [t1344](../aitasks/t1344_worktree_aware_conflict_semantics_line_ranges.md) still follows t1343. Give it actual checkout identity now. It owns later hunk, line, symbol and branch-aware merge analysis. Matching paths across checkouts indicate potential merge risk only. No v1 claim that a merge will succeed.
- t2554 children own tool feasibility, session binding and observation lifecycle on that API, installation, the three adapters, lookup, shadow, guidance and evaluation. **No dependency back from t1343 or t1719 to this parent or its children.** Empty observation sets must work. If t1343 splits, depend on its shipped contract before using it. Keep t1343's earlier notes as advisory context only.
- t2510_2 is implementing shared lock and worktree resolution. Wait for it on the lifecycle path. t2536 and t2462_3 were working on review and monitor surfaces at pick. Recheck those surfaces in t1343 and use the public phase signal. No child here adds a monitor glyph or a review checkpoint. t2122 owns the nested SessionStart defect. Even with a fix, never trust the latest pane record alone.

## Evidence contract

**When to capture.** Classify the actual target checkout independently of the actor. Apply one policy in t2554_3 before any adapter records paths. Enabling an adapter does not enable per-edit capture everywhere.

- **Shared.** The normal shared root and a t2510 parent’s shared integration worktree qualify even with one current writer. Match the actual root, common directory and branch against `aitask_integration.sh resolve` and its usable worktree. A second independently verified writer in a formerly dedicated checkout also makes it shared. Only in shared mode may a supported successful tool call with a verified session produce **observed** evidence.
- **Verified dedicated.** Require a matching usable task worktree from `aitask_task_worktree.sh resolve`, an exclusive current task/session binding and no conflicting or incomplete occupancy evidence. Include a child's own separate checkout cut from an integration branch when verified. Keep task/worktree identity and declared intent. Skip per-edit capture, event persistence and patch parsing. At query or scan time use read-only Git paths from the verified merge base to HEAD plus staged, unstaged, deleted and untracked paths. Label these **Git-derived** for potential merge overlap only. Unknown bases or failed reads mean incomplete evidence. Never infer the writer, translate a Git result to observed or persist a per-edit Git history.
- **Uncertain.** A linked worktree, branch name, `USABLE` record, plan header or lack of visible peers alone cannot prove exclusivity. The t2510 `active-children` modes describe plans. Respect the resolver's rollout setting. If exclusivity becomes uncertain, invalidate the dedicated decision and recheck immediately. When neither shared nor dedicated can be established, report unknown coverage, keep any available Git evidence labeled separately and withhold per-edit attribution until sharing is established.
- Reevaluate on claim, fork, resume, handover, occupancy or worktree changes, and at the next dispatch or scan. Recheck before accepting an observation. Invalidate the capture generation on a mode transition, reject late events across it and preserve unresolved earlier observations with their original provenance. Start shared capture prospectively, without backfilling edits from a dedicated or uncertain interval. On verified return to dedicated mode stop new capture.

**One local store.** Use `<primary>/.aitask-gates/<task_id>/edit-claims/v1/<binding_hash>.json`. Discover the primary with `ait_main_worktree_root` in `.aitask-scripts/lib/data_symlinks.sh`. Verify the canonical Git common directory matches the calling checkout. This shares records across worktrees without needing writable Git internals. Require an ignored, untracked, private directory free of symlink escapes. Never fall back to a second store on ambiguous roots, permissions or unsupported layouts. Report unavailable. Keep these files separate from gate logs and `change_baseline`. Prevent broad cleanup from deleting active evidence.

Use one implementation in t1343, proposed `.aitask-scripts/lib/edit_claims.py`. The task ID includes any child suffix. A binding identifies repository, actual Git worktree (canonical root and git-dir), task, agent kind, session digest and claim generation. Branch and HEAD at bind are context. Detect recycled locations and detached or moved trees. A planned worktree is pending until confirmed. Never apply the plan header as proof of where a tool wrote. After a fork verify and rebind the target checkout without moving earlier observations.

```text
bind(identity, claim_generation, pid_anchor) -> binding | unknown(reason)
declare(binding, plan_digest, approved, targets, mentions) -> revision
observe(binding, call_digest, [(operation, path)], event_time) -> recorded | duplicate | unknown
reconcile(binding, reason, [(path, generation, observed_revision, git_state)]) -> updated | uncertain
snapshot(repo, path=None) -> {matches, coverage, unknown_reasons}
```

Use validated opaque keys. Store only identity and liveness fields, origin, phase, normalized path, operation, UTC first/last seen, digests for revision and deduplication, and outstanding state. Hash native session and call IDs, display short session tags. Exclude source, raw inputs, responses, patches, credentials and transcripts. No content hashes needed in v1. Lock per binding with a bounded wait, check generation under lock, merge, write a private sibling temporary file and atomically rename. Persist call/path/op deduplication for the binding lifetime. Each newly accepted mutation increments a durable, strictly increasing revision per (binding generation, path), even if the timestamp ties or the event arrived out of order. Use max for last seen. Keep a high-water mark through retirement so a subsequent edit cannot reuse a revision. Duplicates cannot increment the revision, refresh recency, reopen a retired binding or erase peers. Scan immutable snapshots without a global write lock. Partial reads and missed writes degrade coverage. No task-data commits on edit.

**Paths.** Resolve relative to the actual event cwd, map to the containing verified worktree, then store repository-relative literal paths. Check existing ancestors for creates and deletes. Reject traversal, ambiguous symlinks, nested foreign checkouts, Git internals, task data and framework sidecars. Preserve spaces, case and Unicode. Escape display and line-protocol delimiters. Reject lossy conversions. A verified move contributes both endpoints even when the old path is gone.

**Declared.** At plan externalization or revision derive candidates through `plan_paths.extract/classify` and heading context. Reuse the section logic in `parallel_admission_sweep.py` where suitable. Only explicit edit/create/delete targets in an approved plan qualify. Context, references, fenced commands, verification examples, task descriptions and ambiguous tokens stay separate hints. Never promote the existing heuristic called `task_declared` to an approved target. Invalidate old declarations when the substantive plan digest changes. Keep observations independent. Cover Claude's `aitask_plan_externalize.sh` and direct Codex/OpenCode saves through the scoped plan commit path, with digest validation at approval, resume and scan. Use existing plan approval evidence and its checkbox semantics. Missing approval, deferred work without a live claim or absent phase evidence cannot imply a live declaration. Ungated active tasks remain visible with unknown phase where necessary.

**Session binding for shared capture.** Bind on a successful claim or verified resume in `aitask_pick_own.sh`. Reuse `aitask_session_hook.sh`, the read side of `lib/agent_sessions.py`, the existing session writer and PID/start-time checks. A session may start before a claim or after a manual launch. Require a unique, verified association with the claiming process and task. Treat pane names, inherited environment and `fill_task` (blank fields only) as insufficient. Revalidate at each event. A pre-event may pin generation and call ID in volatile or short-lived metadata only. Reject delayed completions across switches and unverifiable daemon, nested or restored identities. Capture only paths with a proven successful native mutation. Partial or uncertain outcomes stay unknown for each unconfirmed path. No model bookkeeping, shell inference or file watcher.

Version inventory only, awaiting live trials in t2554_2. [Claude Code hooks](https://code.claude.com/docs/en/hooks) distinguish successful PostToolUse from failures. Probe Edit and Write on 2.1.346. [Codex hooks](https://developers.openai.com/codex/hooks/) expose apply_patch via tool_input.command and tool_response. Prove the success signal and path grammar on CLI 0.177.3. [OpenCode server plugins](https://opencode.ai/docs/build/plugins/server) expose execute.before and execute.after with completed and error outcomes. Verify the actual v2.5.1 API and session/call join. No minimum version or adapter support is implied by installed binaries or documentation.

**Unknown and lifecycle.** Keep the original claim baseline on resume. `aitask_change_surface.sh` provides evidence of existing dirt only. All paths can have unrelated changes even when matched. Consult staged, unstaged, untracked and deleted state using read-only Git plumbing without index refresh. For each affected binding:

- On commit, snapshot the generation and each outstanding path's observation revision under the writer lock **before** checking Git. Release the lock for the Git read. Reacquire the same lock, reload the latest record and retire only paths proven clean with unchanged (generation, path revision) and a stable Git view. Merge into the reloaded state atomically. If the token changed, preserve the edit for a fresh check. Missing or unreadable evidence never authorizes retirement. This comparison also applies to cleanup and removal of closed bindings, with an additional check for newly added paths. Preserve dirty or indeterminate paths through partial commits. Keep active intent. Never clear peer records by task or filename.
- On abort, handover, task switch or archive, end the old declaration and close its event intake. Keep unresolved observations as historical session evidence with uncertain current attribution. A resume starts a verified generation, retaining earlier evidence separately. Never transfer outstanding edits.
- On crash or uncertain PID, label stale or unknown. A missed event cannot be reconstructed from Git. Read-only queries derive current uncertainty without writing. On subsequent lifecycle writes sweep closed, proven inactive and clean bindings after a seven-day grace period. No TTL-only deletion. Retain and report unresolved records for inaccessible or removed trees. Missing or malformed stores never mean clear.
- Committed history remains with Git, task metadata, `aitask_explain_extract_raw_data.sh` and Codebrowser's `explain_manager.py`. Commit tags name recorded tasks. Neither tags nor source mentions prove who wrote individual lines.

**Lookup.** `ait who-edits [--json] [--all-worktrees] -- <path>` resolves the caller's directory via `AIT_INVOCATION_PWD`. Show every same-checkout match and separately indicate possible overlap elsewhere. Expand those other records with the flag. Include task, agent, session tag, checkout, declarations, tool observations and Git-derived changes separately, last seen, liveness, outstanding state and coverage gaps. Return 0 for a valid query including unknown, 2 for invalid arguments. Keep stable machine-readable reason codes and deterministic sorting. Example fixture for `.aitask-scripts/monitor/monitor_shared.py`:

```text
shared   t2462_3  claudecode  a72c  observed  live  20s ago
shared   t2536    codex       b192  declared  live  4m ago
unknown  pre-existing changes may remain
```

Minimonitor uses t1343's cached scan and unknown/clear/overlap states. Shadow consumes advisory signals beside its current scope evidence. No result authorizes staging, reverting, overwriting or committing. Coordinate with all matching sessions, inspect both diffs and isolate work when necessary. Even a commit scoped to one file can include another writer's hunks.

## Proposed children and acceptance

Paths under `lib/` and script names below are relative to `.aitask-scripts/`. Use explicit dependencies with `--no-sibling-dep`. Each child gets an individual plan, its own verification and a Step 9 cleanup, archive and merge checkpoint where applicable.

| ID and slug | Depends on | Responsibility and acceptance |
| --- | --- | --- |
| t2554_1 comment_guidance | none | Edit `seed/aitasks_agent_instructions.seed.md`, `aidocs/framework/code_conventions.md` and hand-maintained CLAUDE.md. Regenerate managed AGENTS.md and Codex/OpenCode mirrors through setup assembly. Test real seed distribution and repeated install in `tests/test_agent_instructions.sh`. Leave general parity work with t1478 and t1757. |
| t2554_2 edit_hook_feasibility | none | Run disposable checkout and isolated configuration trials. Add a version matrix, reproducible harness and sanitized fixtures under `tests/data/edit_hooks/`. Prove launch, manual, resume, task switch, nested/daemon, multi-file, move, delete, no-op, denied and partial failure behavior. Measure baseline vs hook latency. Publish supported combinations and explicit unknowns, including untested versions. |
| t2554_3 edit_session_lifecycle | t2554_2, t1343, t2510_2 | Add `lib/edit_binding.py` using t1343's API. Own the shared-only capture decision for all three adapters and the read-only dedicated-worktree Git comparison. Wire claim, fork, resume, commit, abort, handover and archive transitions into existing helpers. Test two writers, PID reuse, t2122, reordering, a missed event, pre-existing dirt, partial commits, crash, stale cleanup and cross-tree isolation. Require the deterministic same-generation race test below against the real t1343 writer. Preserve gate, baseline and freeze contracts. |
| t2554_4 edit_capture_setup | t2554_2 | Add one opt-in setup dispatcher and status/removal in `aitask_setup.sh` and `lib/edit_capture_setup.py`. Discover only shipped, compatible adapters through an explicit allowlist. Test missing modules, invalid config, repeated install, upgrade, conflicts and exact preservation of unrelated hooks/plugins. No shared setup edits in adapter children. |
| t2554_5 claude_edit_adapter | t2554_3, t2554_4 | Add Claude-specific adapter and config fragment. Reuse `lib/claude_hooks_merge.py`. Replay verified Edit/Write success, failure, malformed and nested calls. Prove silent exit and coexistence with SessionStart. |
| t2554_6 codex_edit_adapter | t2554_3, t2554_4 | Add Codex-specific adapter and TOML fragment. Parse native patch structure in memory, validate success and correlate the actual session. Test literal patch-like text, add/update/delete/move, multi-file failure, retries and unsupported daemon routing. |
| t2554_7 opencode_edit_adapter | t2554_3, t2554_4 | Add a version-tested server plugin and config fragment. Check supported native write operations, concurrent sessions, completed vs error and plugin coexistence. Never modify tool results. |
| t2554_8 who_edits_and_shadow | t2554_3 | Add `ait` dispatch, `aitask_who_edits.sh` and a read-only snapshot renderer. Extend `lib/shadow_scope.py` and its parser together. Test human and JSON output, coexisting declaration and observation on one path, unknown dirt, stale records and Git-only merge overlap in dedicated worktrees, exact paths and unchanged source/index/store. |
| t2554_9 coordination_docs | t2554_1, t2554_5, t2554_6, t2554_7, t2554_8, t1719 | Document supported versions, setup/status/removal, latency, shared-only capture including t2510, dedicated Git evidence, mode changes, uncertainty, coordination and partial commits under `website/content/docs/` and `aidocs/framework/shadow_agent.md`. Cross-link t1343 monitor and t1719 preflight docs. Verify examples against fixtures and build docs. |
| t2554_10 attribution_retrospective | t2554_1, t2554_2, t2554_3, t2554_4, t2554_5, t2554_6, t2554_7, t2554_8, t2554_9 | Run controlled end-to-end and regression trials and publish the measured results below. File distinct new work only for justified gaps without an existing owner. |

Recommended order is _1 and _2 alongside t1343, then _3 and _4 as their prerequisites land. t1719 can proceed as soon as t1343 lands. _8 can start after _3. _5 through _7 can proceed independently in adapter-specific files once _3 and _4 land. Finish with _9 and _10. Each adapter that fails feasibility must report unsupported status with a negative fixture and documented gap. Never substitute guesses to hit a coverage target.

## Comment guidance

Explain constraints, rationale and unusual tradeoffs. Prefer “Review is display-only because recovery has three states” over “t2536 added review”. Keep a task or plan link when it leads to a useful reproduction or design record. Remove pure attribution only while touching the comment. Preserve mandatory help source traces and the existing commit format. No marker injection, stripping or mass rewrite.

## Parent execution and recovery

**Reachable entry point.** In an ordinary Codex conversation in this same checkout, make this direct request even when only some children exist:

> Recover the t2554 split from aiplans/p2554_live_agent_edit_attribution_and_comment_policy.md. Follow “Parent execution and recovery” directly. Reconcile the approved child set only. Do not pick or implement a child.

This is a task-specific runbook, with no new command or skill. Neither parent pick (Step 0b → 2d on HAS_CHILDREN) nor parent resume (single task only) reaches this procedure in a partial split. Put the recovery request and plan path in every child description before its first commit, so it is visible from child selection. For an intact completed set, ordinary child selection is appropriate.

### 1. Acquire ownership and check approval

- On the first pass retain the parent claim. On recovery first inspect the parent, plans, ledger and child inventory read-only. If the closing notes and complete graph are already present, verify settlement and finish only outstanding bookkeeping, without reclaiming a finished parent. For an incomplete split, use the shared Step 4 ownership and crash-recovery procedure directly on 2554 before any repair. Respect live and unverifiable holders. Never force a takeover. Re-read under the claim. Check for competing writes and new dependencies.
- The local split exits before the ordinary Step 7 gate recording. On **Yes, create child tasks**, record the completed, artifact-bound `plan_approved` receipt through the Gate Recording Procedure **before the first child write**. Only that answer authorizes creation. A deferred approval follows the approved-stop procedure. Use the session and receipt returned by the attended question, never a profile override or a separate manual consume.

```bash
./.aitask-scripts/aitask_gate_record.sh 2554 plan_approved pass type=human "approval=$session_id:$receipt_id"
./.aitask-scripts/aitask_gate.sh recorded-pass 2554 plan_approved
./.aitask-scripts/aitask_gate.sh approval-check 2554 plan_approved
./.aitask-scripts/aitask_gate.sh approvals-settled 2554
```

- Check each result separately. Recording is best effort. Require the ledger pass committed for this occurrence, a matching FRESH verdict and `APPROVALS:settled|-` in the registered Codex project. A zero exit alone, an unguarded result or absent local question state is insufficient. On recovery reuse an already recorded, valid creation approval. For an interrupted recording, verify the exact completed answer and retry the same receipt only if still valid and missing from the ledger. Refusal, missing authority or stale evidence requires a new approval before creation. Never infer consent from existing children.
- Preserve the parent task requirements and approved plan bytes. Check the risk gate per the active profile. Do not use a code implementation or review commit to finish this parent.

### 2. Reconcile from disk on each entry

1. Use `aitask_query_files.sh sibling-context 2554`, active and archived task and plan paths, the parent list and `./ait git status --short` to inventory committed, staged and untracked work. Use the table's exact slug and confirmed scope as the stable key. Map its proposed ID to the actual full child ID. Count archived matches as delivered, never re-add them to the pending list. Keep a separately approved manual-verification sibling separate. Stop on ambiguity, competing edits, unexplained plans, conflicting bindings or active child work needing repair. Do not silently repurpose or overwrite them.
2. In dependency order reuse each existing match, including a valid uncommitted child. Commit verified interrupted writes by exact path. For each missing slot only, recheck inventory immediately before calling `aitask_create.sh --batch --commit --parent 2554 --status Postponed --no-sibling-dep` with its name, description, metadata and explicit `--deps` mapped from the table. Postponed keeps unfinished children out of the normal Ready list. Re-read the actual path, parent entry and commit after each call, including errors. The helper serializes allocation per child only. Never blindly retry creation.
3. Restore missing pending membership with `aitask_update.sh --batch 2554 --add-child t2554_N`. For a verified incomplete child restore missing edges via `aitask_update.sh --batch 2554_N --deps "$full_csv"`. This flag replaces the whole list. Preserve legitimate existing dependencies and stop to resolve unexpected ones. Check for cycles and commit repairs by explicit path. Verify every pending ID occurs once.
4. For every slot independently check its plan path, header, mapped dependencies and verification steps. Restore a missing tracked plan from its last verified task-data version if appropriate. Write a missing new plan from the corresponding table row, contract and task body. Preserve complete uncommitted plans and their bytes. Inspect partial or conflicting content before repair. Commit all missing or repaired plans with `aitask_task_commit.sh`, naming each file. Check for skipped paths and verify every required plan is actually tracked. Do this even when all ten children already exist.

### 3. Publish the complete split

- After all plans and edges pass, change only this split's pending Postponed children to Ready, revert the parent to Ready and clear assignment and the deferred marker. Append exactly one `## Final Implementation Notes` section at EOF with actual IDs, paths, order and checks. Leave the approved table and all preceding bytes untouched. Add no further level-one or level-two headings. Verify and commit these changes with explicit paths together. On restart, reconcile any partial status updates or pending closing write before repeating them.
- Re-run `recorded-pass`, `approval-check` and `approvals-settled` above after the closing commit. Require the matching NOTES verdict and `APPROVALS:settled|-`. Check settlement again after any aggregate sibling. The last child's archive checks the parent. A blocked result leaves the split unfinished and needs resolution before claiming success. Never bypass the guard.
- Send advisory notes on the agreed boundaries to t1343, t1719 and t1344 once, checking for existing notes. Include the same shared acceptance example from child 10's matrix below verbatim in both the t1343 and t1719 notes. Release the parent lock as the workflow specifies. Offer the aggregate manual verification sibling and child checkpoint. Leave product work to individual picks. Parent Step 9 runs with the final child.

## Verification

- In a disposable repository with isolated question state, confirm an approving but unclaimed receipt blocks with `plan_approved:not_recorded`. Record via the gate helper. Interrupt after three individual child commits, drop a dependency and parent-list entry, then re-enter directly. Interrupt again before any child plan commit with four plans written and six absent. Re-enter from disk, verify all original IDs and complete plan bytes survive, and rerun to prove zero new commits. Require FRESH before closing, NOTES and settled afterward. A new unrelated heading must block.
- In t2554_3, use two barriers and no sleeps. Pause reconciliation after a clean Git read at revision r. Commit a successful same-session observation of that path at r+1, then resume reconciliation. Assert the new observation remains outstanding after reload, while an unchanged clean sibling retires. Replay a duplicate call and verify no revision bump. Repeat across retirement and reappearance to exclude revision reuse. A generation-only comparison must fail the first case.
- Validate all ten child files and plans, dependency closure, three independent adapter branches and a second discovery pass yielding no new work. Verify scoped task-data commits. No parent source edits.
- Use a scripted matrix of known writers in one checkout and a linked worktree. Include declared-only, out-of-plan observed, concurrent same-path, unrelated dirt and unsupported tools. Require zero wrong task/session/path assignments in the matrix. Demonstrate that two live supported sessions can find each other before commit. Report untested combinations explicitly.
- Child 3 and child 10 exercise the shared root, a t2510 shared integration worktree with one then two children, and a verified dedicated child checkout based on that same branch. Replay the same operation in each. Only shared paths create observations. Verify the dedicated path remains discoverable from Git for merge overlap with no per-edit record. Simulate uncertainty, a second writer and restored exclusivity. Assert reevaluation, rejection of late events, retention of prior evidence and no retroactive attribution.
- **Shared acceptance example for t2554_10, t1343 and t1719.** Track both `docs/user guide.md` and `guide.md`. In shared checkout A, one task's approved plan explicitly targets only `docs/user guide.md` and mentions `docs/context.md` only as background. The same session successfully edits `src/extra.py` outside the plan, confirmed by its tool. Git shows a change to `src/extra.py` in another task’s verified dedicated checkout B. Check all results together. The target must resolve to the complete `docs/user guide.md` or unknown, with no claim on `guide.md`. A's `src/extra.py` edit must remain visible as observed even if the target is unknown. The context mention stays weak and cannot establish an edit or conflict. B's matching path is Git-derived potential merge risk only and carries no tool observation. A single task-wide label must neither suppress the confirmed edit nor strengthen the mention.
- Repeat with interrupted hooks, duplicate calls, invalid config, lock contention, disabled setup, pre-existing staged work, partial commits and archival. Check read-only consumers for unchanged index and source, unchanged approvals and Git history attribution. Re-run session, change-surface, admission and monitor regression suites.
- Publish denominators per tool and version for eligible shared-checkout operations, captured observations, declared targets matching actual edits, missed edits by cause and false assignments. Count dedicated Git evidence and uncertain intervals separately from missed shared edits. Report p50/p95 added latency and scan time for 15 live tasks. Treat 99% as a hypothesis. Keep live test outcomes separate from fixture coverage.

## Deferred scopes

- Measure unmapped shell, external script, formatter and generator writes before pursuing reliable attribution for them. Unknown in v1.
- Route line, hunk and symbol feasibility and finer merge risk to t1344.
- Evaluate provisional Codebrowser overlays separately, with expiry and post-commit reconciliation against historical annotations.
- Consider historical attribution-only comment cleanup separately based on evidence. Preserve rationale and mandatory source references.

## Risk

The assessment covers this parent's task-data split. Each implementation child reassesses runtime risk against the feasibility matrix and current interfaces.

### Code-health risk: low
None identified.

### Goal-achievement risk: low
None identified.
