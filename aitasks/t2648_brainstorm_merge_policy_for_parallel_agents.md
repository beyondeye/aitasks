---
priority: medium-high
effort: high
depends: []
issue_type: enhancement
status: Implementing
labels: [brainstorm, task_workflow, git, testing, testmap]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 4a36c12bb96d.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
created_at: 2026-12-27 09:43
updated_at: 2026-12-27 10:09
---

## Brainstorm a common merge policy for parallel agents

Decide how ordinary task branches and parent integration branches can reach the target safely when verification is expensive and many agents work concurrently. Produce a design proposal and a staged rollout recommendation. This is independent design work. It can run alongside t2542 and t2510_5 and does not change their approvals or block either task.

## Starting points

- Trace the current Step 9 workflow and merge broker. Distinguish shipped behavior from the plans below. Compare verifying after merge under the shared lock with verifying a candidate before publication.
- t2510_5 binds final approval to the integration commit, target commit and child list. Preserve the parent-specific requirements for completed children, recovery and archival. Identify any changes requiring a new parent design decision.
- t2542_1 has a safety experiment that may rule out publishing into a dirty checkout. Cover both outcomes. t2542_2 proposes a clean merge workspace. t2542_3 re-merges and re-verifies on target movement, retains valid approval for the same source and target branch, and asks the user after three rounds. t2542_4 activates the workflow. Check their actual state before proposing changes.
- Read the testmap design in aidocs/testing_engine/n014_explorer_006_proposal.md, the completion policy and workflow tasks t1859 and t1860, and aitasks_go#t61 (selection, freshness and feedback) and aitasks_go#t65 (completion policy). Reuse the existing gate interface where possible.

## Questions and trade-offs

1. Separate what a person approves, what must be verified and what the broker can publish. Give a decision table for target-only advances, changed source, changed children, repairs, conflicts, revoked approval and interrupted publication. Keep the requirement to re-verify a changed candidate even after a conflict-free merge. Explicitly flag any proposed relaxation for a user decision.
2. Compare serialized verification, optimistic retries with a bound and a fallback, a fair queue and batching. Include direct commits to main that can bypass the broker. Show how slow merges make progress without holding a lock while waiting for human input.
3. Assess how ait testmap can reduce the cost per attempt. Define the change set for the combined candidate, including interactions between the original task and intervening changes. Distinguish selecting tests to run again from reusing earlier results. Specify freshness and coverage evidence, mandatory checks, full-suite cadence and conservative fallback for missing, stale or insufficient mappings. Include projects without testmap.
4. Model a ten-minute verification while main advances every three minutes, plus quiet and bursty workloads. Compare time to land, throughput, lock time, wasted test minutes, approval prompts, regression risk and maintenance cost. State assumptions and distinguish estimates from measurements.

## Deliverable

Recommend a default and document rejected alternatives, remaining decisions and the smallest changes needed in each repository. Include a validation plan for concurrency, stale results and recovery, with a migration path from whichever parts of t2542 and t2510 have shipped. Identify what can be revised later without reworking publication safety. Leave implementation to separately scoped tasks.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2510_5** id=2026-12-28T09:49:21Z.285875e12e70c569e5d6bc1d from=t2510_5 from_verified=yes at=2026-12-28T09:49:21Z base=c8deab5057f3cc808d20e1218a2286e70ceccfc7 base_branch=main dirty=yes host=omg16
>
> | Advisory, from t2510_5 (final merge of a parent integration branch). Its plan was approved by the user on 2026-12-28; the code is not written yet. Your task text says that t2510_5 binds the approval to the integration commit, the target commit and the child list. That is no longer the design. Please check against `aiplans/p2510/p2510_5_gated_final_merge_and_parent_archival.md`.
> | 
> | What an approval covers now (decided by the user):
> | - the approved commit of the integration branch, the target BRANCH and the child list, plus clean merges of the target into that branch;
> | - only the target moved: merged in and verified again, the user is not asked again;
> | - any other new commit (a fix, a conflict resolution, somebody else's commit): verified, then asked about again, showing only those commits;
> | - child list or declaration changed: asked again in full / the run stops;
> | - at most 3 further rounds for any reason, then the user decides. Nobody is asked while the run holds the merge mutex.
> | 
> | How this differs from t2542 as planned:
> | - merge and verification: in the integration worktree on the integration branch | t2542: in the broker's detached workspace, starting at the target tip
> | - proof of verification: remembered in the run only | t2542: a stored round, and publish accepts only matching evidence
> | - merge mutex: released after verification, taken again to land | t2542: held from the merge through publish
> | - child-creation lock: taken before the mutex | t2542: would have to be taken while the mutex is held
> | - refusal at landing: the parent stays in flight | t2542: parked and resumed
> | - fixes after approval: asked about again | t2542: kept under the same approval
> | 
> | Two findings for your question 2 (progress without holding a lock while waiting for human input). At this commit, two existing procedures ask the user while they hold the merge mutex:
> | - Step 9's fix rounds (`merge-broker.md`, "Verification outcomes": "Keep the reservation and keep fixing" / "Keep fixing - 3 more rounds");
> | - `integration-child.md`, own mode: `### Authorize round`, `### Release, then stop`, and procedure gates such as `docs_updated`, which ask questions of their own.
> | t2510_5 avoids this in its own procedure and does not change those two.
> | 
> | Known gap, left open for the preview by the user's decision: when a session dies during a landing, its reservation can be taken over while its git process still writes. Ordinary merges have the same exposure. t2510_8 has to test it, and t2510_9 has to settle it before activation.
