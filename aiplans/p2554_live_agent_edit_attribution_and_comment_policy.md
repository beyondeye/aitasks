---
Task: t2554_live_agent_edit_attribution_and_comment_policy.md
Base branch: main
Output branch: main
---

# Who recently edited this file?

Help a developer find the other task to coordinate with before editing or committing a shared file. A successful native edit is evidence of a past action. It says nothing about which hunks are still present. Show current Git state and session liveness independently. Keep every result advisory, including an empty result.

This parent delivers the design, coordination notes and child plans only. The proposed six children replace the ten slots in draft 058bf1078 before any children were created. The original three agents remain in scope. Implementation belongs to child picks.

## Simplicity assessment

| Dimension | Previous draft | Recommended first release |
| --- | --- | --- |
| Persistent state | Binding and capture generations, calls, timestamps, outstanding paths, revisions and tombstones | One last success time per literal path in a task/session/checkout map in t1343’s store. Reuse its identity and declaration data. |
| Lifecycle | Claim, fork, handover, commit, partial commit, abort, resume, archive, mode changes and cleanup | Two stored cases per path, absent or timestamped. Upsert on success. Read age and liveness on demand. No commit transitions. |
| Hook correlation | Potential pre/post pairs, replay ledger and transition checks across three adapters | Prefer a self-contained completion. Prove one common operation first. Unsupported combinations stay unknown. |
| Worktrees | Dynamic occupancy and mode transition logic | Configured role of each verified destination. No occupancy tracking. |
| Dependencies | Lifecycle waited on t2510_2. Documentation waited on t1719. Three separate adapter tracks. | Only t1343’s usable registry is external to the pilot. Consume t2510 when available. Other consumers proceed separately. |
| Runtime | Per-event checks plus Git reconciliation and cleanup on lifecycle changes | Usually one completion, identity and destination checks, one small local update per affected shared checkout. Query Git on demand. |
| Maintenance | Cross-product of workflow transitions, agent versions and edit states | One observation rule, feature-tested adapters, one read interface. Keep version tests and safe config merges. |
| Reliability | Attempts to infer outstanding edits despite overlapping authors | Stronger, narrower claim about a successful operation. May show a recently committed edit or miss an unsupported edit. |
| Unsupported | Arbitrary shell writes, generators, uncertain sessions | Also exceptional sharing of dedicated trees, ambiguous destinations, unverified replay and complex partial operations. |
| First usable result | Separate lifecycle, setup, adapter and lookup deliverables | Child 3 ships a working command, one adapter, opt-in setup and docs after the probe and registry. Child 1 is independent. |

**Evidence and estimates.** The comparison describes proposed work. No elapsed delivery time, native coverage or production speedup has been measured. In a local scratch directory, 200 uncontended in-process Python read/merge/temporary-file/rename updates under a file lock took median/p95 0.159/0.188 ms at 100 paths and 0.258/0.294 ms at 1,000 paths. Starting an empty Python interpreter 60 times took 7.583/9.303 ms. These warm component samples exclude fsync, agent dispatch, session lookup and Git. They suggest minimizing launches before optimizing storage. Measure the full hook in child 2 and real use in child 4.

## What to keep and why

Likelihoods here are engineering estimates for ordinary use, except where a reproduction is cited. Each row states the harm, cheaper fallback and ongoing cost.

| Decision | Failure and likelihood | Consequence, existing support and cost |
| --- | --- | --- |
| Reuse t1343’s local repository namespace and actual checkout key | Mixed worktrees are normal. A relative name alone collides across checkouts. | A merge concern could look like an immediate writer. Resolve through Git and existing worktree helpers. Unknown roots stay unknown. Cost is one destination check per distinct root when possible. |
| Keep task ID including child suffix, agent kind and one opaque session key | Multiple agents and successive tasks are ordinary. Same-kind nested rebinding is a known t2122 edge case. | A pane or last task alone can name the wrong person. Reuse existing session records and claim evidence. Require an unambiguous event-to-task association or omit the observation. Reuse a stable session identifier when proven, otherwise one digest of the native identity, never both. Cost is validating this join for each supported version. |
| Keep exact path and last successful edit time | Repeated edits are routine. A wrong filename was reproduced with the current extractor. | Losing path boundaries implicates another file. Without age a finished edit looks live forever. Normalize literal destinations, store one UTC time and show uncertainty on clock anomalies. Cost is one entry per distinct path. |
| Serialize a session map merge and publish atomically | Parallel native calls can share a session. A crash during writing is occasional. | A blind file replacement loses sibling paths, a torn write loses the whole map. Reuse t1343’s bounded writer lock and atomic rename. Separate session keys prevent cross-writer replacement. Never overwrite a malformed map with an empty one. Cost is a short critical section and one small rewrite. |
| Require reliable success, actor and destination together | Failures, wrappers and incomplete payloads vary by version. | A false named writer is worse than an unknown. Use native successful completion semantics proven by negative controls. Skip unsupported cases. Cost is a small fixture set per supported operation. |
| Read session liveness and Git state separately | Commits during a session and interrupted agents are common possibilities. | Otherwise an old observation looks like an active owner. Use existing session/lock evidence and read-only Git. Report unknown if either fails. Cost is query-time work, with no new heartbeat or saved PID. |
| Opt-in setup with status and removal | Existing user hooks are expected. | Blind configuration writes can disable other tools. Reuse established setup merge patterns, preserve unrelated entries and refuse ambiguous removal. Cost is version-specific install and round-trip tests only for shipped adapters. |

## What the user sees

```text
.aitask-scripts/monitor/monitor_shared.py  (shared checkout)
t2462_3  Claude Code  a72c  observed edit  2m ago  active
t2536    Codex        b192  declared       5m ago  active
Working tree modified
Who wrote the outstanding changes is unknown.
```

Illustrative output. `ait who-edits -- <path>` uses `AIT_INVOCATION_PWD` and lists every matching session, including multiple writers and both forms of evidence on one path. Show a short session tag, task, agent, checkout, age when known, and live, inactive or unknown status. Separate other worktrees under potential merge overlap. Show missing capture, stale evidence, Git errors and incomplete coverage explicitly. A clean file can have recent observations. A dirty file can have none. A single path-scoped commit can include someone else's hunks. Coordinate with matching tasks and inspect the changes first. Nothing here authorizes staging, overwriting, reverting or committing.

- **Declared** is an explicit target of a currently approved plan. t1343 refreshes intent automatically on plan changes and approval, including direct plan saves. An unapproved or changed plan, description, fenced command or context reference cannot establish confirmed intent or an edit. Existing weak hints stay weak. The baseline in `aitask_change_surface.sh` is context only.
- **Observed** means a supported tool successfully edited this path in this checkout during a session reliably associated with this task at the time. Preserve the original task and session, even after handover.
- **Git-derived** describes file state or possible merge overlap. No writer is inferred. Committed history stays with Git, task-tagged commits and Codebrowser’s existing `explain_manager.py` and `aitask_explain_extract_raw_data.sh` pipeline.
- **Unknown** is a useful answer. An empty, stale, absent or unreadable registry never establishes safety. Display observations and declarations independently of any coverage gap.

## Minimal design, subject to the probe

**Storage.** t1343 owns the only shared, local, gitignored registry. Prefer its proposed `<primary>/.aitask-gates/<task_id>/` with a private namespace separate from gate sidecars, resolved through `ait_main_worktree_root` with same-repository validation. Respect its eventual layout. No second store, database, new daemon or per-edit task-data commits. No source, patch, transcript, raw payload, credential or content hash. Refuse unsafe roots and symlink escapes.

Conceptually, within one repository and actual destination checkout, key a map by task, agent and verified session. Its only observation value is `literal path → latest confirmed edit time`. This is a requirement on semantics, not a frozen adapter API. After the probe, agree with t1343 on the smallest writer that merges a batch under its lock and the smallest read-only path lookup. Return independent evidence rows and coverage gaps. Consumers need no lifecycle events. The first command can render text directly. Defer a public JSON schema until there is a caller.

**Write once per successful call and shared target checkout.** Take the maximum verified event time per path. Identical deliveries are idempotent. If no stable event time is available, accept a local observation time only for a proven synchronous completion without ambiguous retries. Do not let a replay or late callback invent a new actor or refresh a stale observation. Unsupported delivery semantics stay unknown. Keep hooks silent and bounded. Do not block, alter tool output, launch another model turn, ask a model to record edits, or write source or the index. A timeout or failed capture loses coverage. Even a healthy installation cannot promise complete delivery.

**No outstanding-edit state.** Commits, partial commits, aborts, handovers, resumes and archives do not rewrite or retire observations. Read liveness independently using verified matches in `lib/agent_sessions.py` and existing local lock evidence where available. A reused pane, PID alone, inherited environment, `fill_task` or latest session record is insufficient. If a late event could span a task switch, withhold attribution. A fresh session never inherits another's map. Use t1343's existing stale-record policy for inactive sessions, keeping observations distinct from retired declarations. For the pilot, prefer explicit age over a new expiry timer. Retain uncertain records and exclude stale ones from live conflict claims. No sweeping another session's data, no new cleanup worker and no pruning on lookup.

Removing commit-time retirement eliminates the clean-read/new-edit race. The former generation-only model lost the newer edit in 100 forced interleavings. A revision guard protected it in that model, but now there is no retirement write to guard. Test that commits leave the map untouched and concurrent successful observations survive. This result says nothing about which edits are still in the file.

## Checkout policy

Classify the destination using the framework's configured role. Occupancy is outside this feature.

| Verified destination | Behavior |
| --- | --- |
| Normal primary shared checkout | Capture supported successful edits when enabled. |
| t2510 shared parent integration worktree | Same, even if only one child is active. Match the actual root and branch with the enabled `aitask_integration.sh resolve` result. |
| Framework task's dedicated checkout, including a t2510 child's own checkout | Skip observation writes. Retain task/worktree identity. Use available Git data for potential merge overlap only. |
| Unrecognized, ambiguous, unavailable or contradictory configuration | Unknown attribution. Never assume a linked checkout is shared or dedicated. |

`aitask_task_worktree.sh resolve` reports where a task branch is usable. The t2510 resolver distinguishes the parent worktree from a child's own checkout. Match actual repository, registered path and branch to the configured role. Respect preview settings. The existing integration resolver suite passed 162 checks in this checkout. Those checks cover resolver behavior, not exclusive occupancy. No need to prove exclusivity. Concurrent use of a dedicated checkout by multiple agents is unsupported. Report uncertainty on known contradictions. Re-resolve configuration for new destinations or changed bindings without counting writers, switching modes on arrivals or departures, or running a watcher.

**Target first.** Actor cwd and lexical path prefixes can both mislead. A scratch Git fixture reproduced identical relative names under nested linked roots with the same common directory. Use verified complete destination metadata first. If all affected endpoints are proven dedicated, skip parsing entirely. Otherwise extract only enough supported destination information in memory to resolve each endpoint independently, including moves, absolute targets and batches. Use the tool's verified base for relative paths. Resolve actual Git roots, including existing ancestors for new or deleted files. Preserve spaces and literal names, exclude Git internals, framework data and foreign repositories. If reliable resolution needs a general parser, skip that operation and expose the gap. Never redirect evidence to the actor's checkout. Retain independently confirmed shared results alongside unknowns.

## Responsibilities and dependencies

Checked on 2026-12-16. t1343, t1719 and t1344 were Ready with no active plans or children. t2510_2 was Implementing. Recheck before creation.

- [t1343](../aitasks/t1343_parallel_agent_file_conflict_advisory.md) owns storage, declarations, deterministic overlap scan, existing phase evidence and minimonitor. Ask it to expose the registry and read seam independently of its UI. It can start with declarations while t2554_2 runs. Do not prescribe an event lifecycle or require a t2554 dependency. Do not widen claims from dirty files. Reuse `lib/plan_paths.py` conservatively. The drift extractor fix t1275 landed in 26c4b7781.
- [t1719](../aitasks/t1719_adopt_declared_claims_backend_for_admission_checker.md) owns admission behind the existing verdicts, cause codes and advisory preflight. Reuse t1569_4 and the t1688 fallback. Do not promote a task-wide weak hint to a confirmed edit. Do not add another checkpoint or admission schema. No t2554 child depends on admission changes.
- [t1344](../aitasks/t1344_worktree_aware_conflict_semantics_line_ranges.md) owns advanced merge analysis. Let t1343 and t1344 handle cross-tree Git comparisons. The command may display their available hints and local Git state. Never invent a clean merge verdict when comparisons are unavailable.
- [t2510](../aitasks/t2510_parent_integration_branch_for_child_tasks.md) owns configured integration semantics. Consume its resolver when enabled. Missing or indeterminate integration support leaves that checkout unknown, without delaying primary-root use. Test available resolver outputs via fixtures and retest live when enabled. No worktree management here.
- [t2122](../aitasks/t2122_session_hook_same_kind_nested_agent_rebinds_pane_record.md) owns the nested hook defect. Exclude any affected binding that cannot be distinguished reliably. No hard dependency on its fix.

**Dependency tradeoff.** A real shared writer is the one external requirement for production capture. Until t1343 exposes a narrower independently delivered registry task, name t1343 on child 3. If a registry child exists at creation, use its actual ID instead. If it appears later, narrow the edge before child 3 planning once the contract is confirmed. This may delay the pilot while t1343 is monolithic. Building a temporary second registry would leave two writers to reconcile. Probe and comment work can proceed immediately. Neither t1343 nor t1719 should wait on this umbrella.

## Proposed children and acceptance

Use the actual IDs returned by the batch helper. The table defines intentional edges. Disable automatic previous-sibling dependencies. Paths beginning with `lib/` and script names refer to `.aitask-scripts/`. Each child receives a detailed plan and its own Step 9 cleanup, archive and merge steps where applicable.

| ID and slug | Depends on | Deliverable and decision |
| --- | --- | --- |
| t2554_1 comment_guidance | none | Update `seed/aitasks_agent_instructions.seed.md`, hand-maintained CLAUDE.md and `aidocs/framework/code_conventions.md`. Regenerate managed instruction mirrors through setup. Check actual seed distribution, idempotence, source traces and commit examples in `tests/test_agent_instructions.sh`. Leave general drift fixes with t1478 and t1757. |
| t2554_2 edit_hook_feasibility | none | Run isolated live probes for all three agents. Deliver the supported-operation matrix, sanitized fixtures under `tests/data/edit_hooks/`, repeatable measurements and a recommended first adapter. Decide the minimum usable event with t1343 before defining a shared writer. |
| t2554_3 first_observed_edit | t2554_2, t1343 | Deliver a complete pilot. Use the chosen native completion, verified session join, shared registry and read-only `ait who-edits` in `ait` and `aitask_who_edits.sh`. Add opt-in setup, status, safe removal and a short user guide with that adapter. Test two concurrent sessions, ambiguous calls, dedicated bypass, missing hooks and unchanged Git state. |
| t2554_4 concurrent_use_evaluation | t2554_3 | Exercise the pilot during real concurrent development with consent, measure usefulness and overhead and record the explicit expansion decision below. Include the staged and partial commit cases without retiring observations. |
| t2554_5 remaining_edit_adapters | t2554_4 | Apply the field decision to the other two agents using their tested capabilities. Reuse the pilot setup and query. Add independent fixtures, upgrade and removal checks, latency measurements and docs for each. Document unsupported operations or versions with reproductions. Do not redesign the core to fit an unproven adapter. |
| t2554_6 coordination_and_retrospective | t2554_1, t2554_2, t2554_3, t2554_4, t2554_5 | Run the final matrix. Add a small read-only shadow hint through `lib/shadow_scope.py` and its parser if field evidence justifies it. Verify available consumers without holding release for unrelated UIs. Complete the coordination guide under `website/content/docs/`, cross-link owner tasks for pending integrations, and publish measured gaps and recommendations. |

Order 1 and 2 independently alongside t1343, then 3 → 4 → 5 → 6. Keep the agent-specific implementations together after the pilot because the remaining supported operations and shared setup changes are unknown today. Avoid speculative adapter packages, a generic installation framework and new permanent workflow gates.

**Comment policy.** Explain constraints, rationale and unusual tradeoffs. Prefer “Review is display-only because recovery has three states” over “t2536 added review”. Retain links to useful reproductions or design evidence. When touching existing comments remove pure attribution only. Preserve mandatory help source traces and commit formats. No automatic marker insertion, stripping or repository-wide rewrite.

### Checkpoint A: capability evidence

Installed version inventory only. [Claude Code hooks](https://code.claude.com/docs/en/hooks) document successful PostToolUse and absolute Edit/Write file paths. Probe 2.1.346. [Codex hooks](https://developers.openai.com/codex/hooks/) document apply_patch, tool_input.command and tool_response. Probe CLI 0.177.3. [OpenCode server plugins](https://opencode.ai/docs/build/plugins/server) expose execute.after with completed and error outcomes. Probe v2.5.1. Documentation and binary versions establish no working combination by themselves.

For each agent/version and common operation, record actual success and failure indicators, native session identity and claim association, authoritative final destinations available before parsing, rewritten targets, containment guarantees, timestamp or replay behavior, install coexistence and latency. Include normal and manual starts, nested agents, daemon routing, task switches, resume, denied/failed/no-op actions, duplicate delivery, multi-file patches, moves, deletes and partial outcomes. Use isolated config, synthetic files and sanitized fixtures. Never persist real payloads. A verified single-file success is sufficient to start. Do not require every operation.

Select the first adapter with reproducible success, actor and path, no false attribution in negative controls, high expected use from the available sample and the least correlation/installation burden. Prefer a self-contained post event. A short-lived pre/post join needs evidence that a common case otherwise fails and that the join is reliable. Mark unsupported and untested distinctly. If none qualify, report the gaps and replan the pilot before implementation. Preserve declaration-only lookup as a useful fallback. Do not ship inferred observations.

### Checkpoint B: practical usefulness

Child 4 must demonstrate a real lookup before commit with two concurrent sessions, alongside controlled negative cases. Record whether the user could identify whom to contact, how often known peers were missed, stale or misleading results, latency relative to hooks disabled, and configuration friction. Keep a human account separate from fixture results. If live trials are unavailable, leave the decision open.

Present the findings at child 4 review and ask explicitly whether to expand, revise and repeat the pilot, or pause expansion. Record the answer in its final notes. Proceed with children 5 and 6 only on an explicit expand decision. Otherwise leave expansion postponed and document the next experiment. Child 5 checks this decision on entry. No automatic promotion from test counts or absence of feedback.

## Verification

- Child 3 and child 6 check simultaneous writers on the same path, concurrent writes to different paths in one session map, repeated and out-of-order delivery, corrupt or absent stores, disabled setup, partial commits, existing staged and unrelated dirt, clean files, crash, task switch and resume. Keep existing peer evidence. Prove no source or index change by the collector, no registry writes on lookup or commit, silent hook failure and unchanged approval, archival and historical attribution tests.
- Cover primary and t2510 shared destinations and both kinds of dedicated checkout. From a dedicated cwd target an absolute shared path and, where supported, a mixed operation with the same relative name in both checkouts. Reverse the direction. Only a proven shared success produces an observation. Check zero patch parses with proven dedicated containment, unknown ambiguous targets and independent partial results. No occupancy transition tests required.
- **Shared acceptance example for t2554_6, t1343 and t1719.** Track both `docs/user guide.md` and `guide.md`. In shared checkout A, one task's approved plan explicitly targets only `docs/user guide.md` and mentions `docs/context.md` only as background. The same session successfully edits `src/extra.py` outside the plan, confirmed by its tool. Git shows a change to `src/extra.py` in another task’s verified dedicated checkout B. Check all results together. The target must resolve to the complete `docs/user guide.md` or unknown, with no claim on `guide.md`. A's `src/extra.py` edit must remain visible as observed even if the target is unknown. The context mention stays weak and cannot establish an edit or conflict. B's matching path is Git-derived potential merge risk only and carries no tool observation. A single task-wide label must neither suppress the confirmed edit nor strengthen the mention.
- Use that same example in the pilot, field trial where possible, final matrix and planned advisory notes. Report successful operations and file counts per tool/version, supported and overall observed coverage, declared-target precision and coverage, misses by reason, false assignments, unknown rates, p50/p95 added latency and sample size. Separate dedicated and unsupported cases from eligible shared edits. Treat 99% as a hypothesis. A wrong named writer fails the case. Narrow support instead of guessing.

## Complexity deferred until evidence warrants it

| Mechanism omitted | Why uncertainty suffices now | Trigger for reconsideration |
| --- | --- | --- |
| Outstanding flags, commit/abort/archive callbacks, path revisions and high-water marks | Partial commits are routine, ownership is unknowable and callbacks risk erasing new evidence. Keep timestamps and show Git separately. | Users repeatedly act on stale observations despite age and clean-state labels. First test clearer presentation. Any future retirement needs a deterministic concurrent-write test and revision guard. |
| Claim/capture generations, handover state, new PID checks, persistent call IDs and replay ledgers | Nested, switched and delayed events may name the wrong task. Withhold those cases. Existing identity/liveness readers already cover normal launches. Additional state would require versioned recovery across agents. | Measured common edits are lost due to those specific ambiguities and a trustworthy event token can resolve them. Disable any path that falsely attributes immediately. |
| Continuous occupancy checks, second-writer detection and automatic mode changes | Exceptional dedicated sharing is unsupported. A poll cannot prove exclusivity. Avoid watchers, transition races and another liveness system. | Repeated real incidents from shared use of dedicated trees. Prefer an explicit shared configuration before dynamic inference. |
| General patch parser, shell and generator attribution, per-agent compatibility layers | Complex partial operations are variable and unproven. Prefer explicit gaps over false names and format drift. | A measured material gap plus a reliable native success and path signal. |
| New caches, cleanup jobs, database and public machine schema | No demonstrated size or speed problem. Reuse t1343 housekeeping and read results. | Measured p95 delay, stale clutter or storage growth affects use, or a specific consumer needs a stable external format. |
| Finer hunk attribution, provisional Codebrowser overlays and historical comment cleanup | File-level coordination is the immediate need. Leave committed history intact. | Refer repeated merge ambiguities to t1344. Consider overlays only after demonstrated demand for live lookup and separate history semantics. Consider cleanup only for measured maintenance costs. |

## Parent execution and interrupted splits

1. After approval to create children, verify ownership. Before the first child write use the existing Gate Recording Procedure with the completed, plan-bound receipt. The ordinary local split exits before Step 7. Recording can fail despite exit zero. Check the committed ledger pass, matching occurrence, FRESH standing and settled result separately. A deferred approval does not authorize creation.

```bash
./.aitask-scripts/aitask_gate_record.sh 2554 plan_approved pass type=human "approval=$session_id:$receipt_id"
./.aitask-scripts/aitask_gate.sh recorded-pass 2554 plan_approved
./.aitask-scripts/aitask_gate.sh approval-check 2554 plan_approved
./.aitask-scripts/aitask_gate.sh approvals-settled 2554
```

2. Recheck related work. Send one advisory note each to t1343, t1719 and t1344 about their boundaries, including the shared acceptance example verbatim in the first two. Check for prior notes before retrying. Use the workflow batch helper with `--parent 2554 --status Postponed --no-sibling-dep`, explicit dependencies and full child descriptions. Map slots to returned IDs. Verify each scoped commit. Write detailed child plans and commit them together naming every file. Verify all six slugs, dependencies, parent membership and tracked plans before publishing Ready.
3. Return the parent to Ready, unassigned with the deferred marker cleared. Preserve the approved plan byte-for-byte and append only `## Final Implementation Notes` with actual paths, order and results. Commit status changes and closing notes by explicit path. Require a recorded pass for the same occurrence, NOTES standing and `APPROVALS:settled|-` after closing and any optional sibling. Never substitute an unguarded answer. Release the lock, follow the manual verification offer and child checkpoint, and leave parent archival to the last child.

**Recovery entry.** Include this direct chat request in child descriptions. Parent pick routes to child selection on HAS_CHILDREN and resume refuses that parent.

> Recover the t2554 split directly from aiplans/p2554_live_agent_edit_attribution_and_comment_policy.md without picking a child. Reconcile the approved child table only.

Re-enter by reading active, archived and uncommitted children and plans. Verify a completed split without writing. Otherwise reacquire ownership through Step 4 with crash recovery, recheck the recorded creation approval and match unique slugs and scope. Stop on disputed ownership, ambiguous work or invalid approval. Reuse existing IDs, restore missing pending membership with `--add-child`, repair verified missing edges via `--deps` with the full list, and create only absent slots. Preserve complete uncommitted plans, recover missing plans and verify tracked paths even if all children exist. Finish pending publication once. Never re-add archived children or duplicate closing notes. A generic interrupted-split entry point and automatic parent receipt handling belong in shared task-workflow work if this recurs. No t2554 recovery program.

**Recovery test.** In isolated task and approval state, check that an unclaimed receipt blocks. Interrupt after three helper commits, remove edges and parent membership, then interrupt again with four uncommitted plans. Verify repaired edges, original IDs and bytes, six tracked plans, settled closing notes, rejection of an unrelated heading and zero new commits on rerun.

## Risk

Assessment limited to recording the parent split. The pilot and field checkpoints explicitly leave native coverage, usability and overhead open for child planning.

### Code-health risk: low
None identified.

### Goal-achievement risk: low
None identified.

## Final Implementation Notes

On 2026-12-16 the approved design (bfe0ccd0e) was split into six children. The parent approval was recorded before creation (fdfda326d). The six plans landed together in a819ebd98. No implementation took place in the parent.

| Task | Plan | Depends on |
| --- | --- | --- |
| [t2554_1](../aitasks/t2554/t2554_1_comment_guidance.md) | [Explain decisions in comments across all distributed agent instructions](p2554/p2554_1_comment_guidance.md) | None |
| [t2554_2](../aitasks/t2554/t2554_2_edit_hook_feasibility.md) | [Prove which native completions can support a trustworthy pilot](p2554/p2554_2_edit_hook_feasibility.md) | None |
| [t2554_3](../aitasks/t2554/t2554_3_first_observed_edit.md) | [Ship one proven adapter and a usable read-only who-edits command](p2554/p2554_3_first_observed_edit.md) | t2554_2, t1343 |
| [t2554_4](../aitasks/t2554/t2554_4_concurrent_use_evaluation.md) | [Evaluate real concurrent use and decide whether to expand](p2554/p2554_4_concurrent_use_evaluation.md) | t2554_3 |
| [t2554_5](../aitasks/t2554/t2554_5_remaining_edit_adapters.md) | [Extend the validated pilot to the remaining supported agents](p2554/p2554_5_remaining_edit_adapters.md) | t2554_4 |
| [t2554_6](../aitasks/t2554/t2554_6_coordination_and_retrospective.md) | [Validate coordination across supported agents and publish measured limits](p2554/p2554_6_coordination_and_retrospective.md) | t2554_1, t2554_2, t2554_3, t2554_4, t2554_5 |

Start t2554_1 and t2554_2 independently alongside t1343. Follow with t2554_3, then t2554_4. Only an explicit expansion decision at the field trial enables t2554_5 and the final t2554_6 evaluation. The adapter choice and actual hook coverage remain open.

Advisory notes were recorded on t1343, t1719 and t1344. The first two include the same mixed-evidence example as the pilot and retrospective. The active tasks, tracked plan headers, original proposed order, dependency graph and parent membership were checked. A scratch rehearsal recovered an interruption after three commits and another before the plan batch, restoring missing edges and two absent plans without duplicating children.
