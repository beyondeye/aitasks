---
priority: high
risk_code_health: low
risk_goal_achievement: low
effort: high
depends: []
issue_type: feature
status: Ready
labels: [task_workflow, codeagent, concurrency, git]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 4a36c12bb96d.681bafac2cb9.d73bba2fc21f
children_to_implement: [t2554_1, t2554_2, t2554_3, t2554_4, t2554_5, t2554_6]
anchor: 1343
created_at: 2026-12-16 11:48
updated_at: 2026-12-16 17:02
---

## Purpose

Make it easy to answer “which live task or agent has been editing this file?” in a shared checkout. Keep attribution out of source code unless a reference helps a maintainer understand a decision. A second agent should be able to find the other task, see the evidence and coordinate before either session overwrites or commits the other's edits.

## On pick — finalize the design and split the work

This is an umbrella task. At the first pick, review the current implementation and related tasks, resolve the open design questions below and present a concrete design and child-task breakdown for approval. Include responsibilities, interfaces, dependencies, acceptance tests and which children can proceed independently. After approval create the actual children under this parent using the task-workflow decomposition flow. Record their IDs, links to existing work and recommended implementation order in the parent plan. Leave implementation to the children. On a later pick resume from the recorded split without duplicating children.

Reconcile these existing tasks before creating work. They are related work, not prerequisites for starting the design.

- t1343 proposes ephemeral per-task file claims, overlap detection and minimonitor advice. Reuse or extend that registry. Settle which task owns the shared implementation so there is only one store.
- t1719 proposes feeding claims to the existing parallel-admission checker. Preserve its advisory verdicts and distinguish a plan mention from observed activity.
- t1344 covers worktree-aware conflicts and evaluating line ranges. Coordinate the checkout identity now and leave finer attribution for later.
- Check current status and scope at pick time. Reference existing deliverables and add dependencies where needed instead of recreating them. Avoid circular dependencies.

## Motivation and existing evidence

During t2536, uncommitted edits in monitor_shared.py, minimonitor_app.py and minimonitor_keys.py pointed to t2462_3 because added comments mentioned the task and its active description matched. Git status alone could not identify the writer. A reference can also point to an older task, a related change or a copied example. Deletions may leave no comment at all.

A local sample at 3bf053a3a of the latest 100 non-merge commits with a trailing task tag and Python or shell changes under .aitask-scripts/ found the matching ID in added lines in 75 commits, in every changed script in only 42 commits, and in 675 of 2,860 zero-context hunks. That measures mentions, not authorship. Mandatory markers would add noise and create extra changes to strip before testing or approval.

## Agreed first release

- **Declared** means the approved plan identifies a potential edit target. Derive this automatically from the externalized plan. Preserve uncertainty for paths mentioned as context only.
- **Observed** means a supported agent tool reported a successful edit to a known path for a session associated with the task. Keep observations distinct from declarations and allow both to coexist. A session editing a file does not establish exclusive ownership of every change in it.
- **Unknown** means the available evidence cannot attribute a change. Preserve uncertainty when hooks are unavailable, calls fail, identities are ambiguous or several writers could be responsible. Never assign all dirty files to the agent that happened to run last. A filesystem watcher or a before/after Git snapshot alone cannot establish authorship.
- **Committed** history stays with Git and the existing Codebrowser pipeline. Use task-tagged commits and task metadata for historical attribution. A commit identifies the recorded task, which can differ from the writer of a particular edit in a shared checkout.
- No extra model turns, per-edit commands issued by the model, manual manifest upkeep or mandatory source markers. Framework scripts and native hooks own the updates. Keep the mechanism advisory. A clear result cannot guarantee safety or grant permission to stage, commit, revert or overwrite another session's work.

## Proposed design to validate

1. **Identity and intent.** Reuse .aitask-scripts/aitask_session_hook.sh, lib/agent_sessions.py and the existing claim-time dirty baseline in .aitask-scripts/aitask_pick_own.sh. Bind repository, actual worktree, task including child ID, agent kind and session. Handle manual starts, resumed sessions, task switches and ambiguous bindings. Refresh intent when the plan is externalized or revised. Review lib/plan_paths.py, lib/parallel_admission*.py and aitask_change_surface.sh before adding extraction logic.
2. **Shared local registry.** Evaluate the gitignored .aitask-gates/<task_id>/ location proposed in t1343. Use one shared writer and reader with small agent-specific adapters. Settle discovery across worktrees, per-session records, atomic concurrent updates, deduplication, timestamps and liveness. Store normalized repository-relative paths and minimum metadata. Consider hashes only where useful for detecting intervening edits. Avoid storing source, raw patches, tool payloads or credentials. No commits to the task-data branch per edit.
3. **Automatic edit capture.** Verify the installed and supported versions with a small feasibility experiment. Candidate events are Claude Code PreToolUse/PostToolUse for Edit and Write, Codex PreToolUse/PostToolUse for apply_patch, and OpenCode server plugin tool execution hooks. Validate paths, success and session identity for each adapter, including multi-file patches, moves and deletions where supported. A pre-event may indicate intent. Only confirmed successful writes qualify as observed. Provide opt-in installation, status and removal through setup without disturbing existing hooks or plugins. Keep the normal path silent, fast and resilient to hook failure.
4. **Lookup and coordination.** Propose a read-only command such as `ait who-edits <path>`. Show all matching tasks, agent/session, worktree, evidence type, recency and stale or unknown state. Example for the same checkout: t2462_3 observed editing monitor_shared.py, t2536 declared that path. Surface the same evidence to shadow, minimonitor and admission checks through the existing interfaces as appropriate. Distinguish live edits in a shared checkout from possible future merge conflicts in isolated worktrees. A path-scoped commit can include another writer's hunks in the same file. Explain this limitation to users.
5. **Lifecycle.** Reconcile on commit, abort, handover, resume and archival. Retire completed claims without discarding another session's records or losing evidence for remaining uncommitted edits. Mark interrupted sessions stale or uncertain. Define cleanup for abandoned records and recovery after missed events. Optional task references in added diff lines may be hints for investigation only.
6. **Comment policy.** Update distributed agent instructions and relevant conventions consistently across agents. Explain why, constraints, invariants and unusual tradeoffs. Omit identifiers whose only purpose is recording who changed the code. Keep a reference when the linked task or plan contains valuable evidence such as a reproduction or design rationale. Preserve required source-trace comments in aidocs/framework/code_conventions.md and the existing commit-message format. Prefer “Review is display-only because recovery has three states” over “t2536 added review”. When touching existing comments, remove pure attribution, retain useful explanations and keep justified references. No automatic marker injection, pre-commit stripping or repository-wide rewrite.

## Candidate child split to refine on pick

- Comment guidance, examples and distribution checks. This can proceed independently.
- Feasibility and measurements across the three agents, including actual session binding and unsupported versions.
- Shared evidence model, lifecycle, plan integration and read-only lookup coordinated with t1343.
- Thin Claude Code, Codex and OpenCode adapters with setup and fixture tests, split where independent.
- User-facing coordination and documentation, coordinated with t1343 and t1719.
- End-to-end validation and a retrospective after the preceding work. Measure hook latency, observed and declared coverage, missed edits and false attribution. Treat the suggested 99% coverage as a hypothesis, not an acceptance threshold.

## Acceptance for the child work

- [ ] Two concurrent agents in one checkout can identify each other on a shared path before commit. A declared-only task, an observed edit outside the plan and an unrelated dirty file remain distinguishable.
- [ ] Tests exercise concurrent writers, separate worktrees, duplicate and failed events, missing hooks, existing dirt, crash and resume, and partial commits. No agent acquires another session's work through an attribution guess.
- [ ] Each supported adapter demonstrates file-level attribution without model bookkeeping. Unsupported tools degrade to declared or unknown evidence and normal work continues.
- [ ] Registry cleanup preserves outstanding changes. Existing Git-based history and approval checks still work. The registry never modifies source files or the Git index.
- [ ] Documentation describes evidence limits, configuration, hook overhead, comment examples and how to coordinate when multiple sessions touch a file.

## Deferred follow-ups

Keep these out of the initial release. Record distinct follow-up scopes at decomposition time and reuse existing tasks where applicable.

- Attribution of edits made through arbitrary shell commands, external scripts, formatters and generators. Leave these unknown when no reliable evidence exists. Use measured gaps to prioritize later work.
- Fine-grained symbol, line or hunk attribution and merge-risk analysis in coordination with t1344.
- Provisional live annotations in Codebrowser, visibly distinct from historical annotations and reconciled after commit.
- Broader historical task-reference cleanup if warranted, preserving useful rationale and required source references.

## Starting references

- .aitask-scripts/codebrowser/explain_manager.py and .aitask-scripts/aitask_explain_extract_raw_data.sh for historical annotations.
- .claude/skills/task-workflow/parallel-admission.md and aidocs/framework/planning_conventions.md for integration and decomposition.
- [Claude Code hooks](https://code.claude.com/docs/en/hooks), [Codex hooks](https://developers.openai.com/codex/hooks/) and [OpenCode server plugins](https://opencode.ai/docs/build/plugins/server). Confirm event names and payloads against supported releases before implementation.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-16T14:58:58Z status=pass attempt=1 type=human
>
> Note: approval:ec5d614261364541a095f5f55c489d71:97b4fdac6ab438dc
