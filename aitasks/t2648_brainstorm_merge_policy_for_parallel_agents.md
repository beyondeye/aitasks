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
