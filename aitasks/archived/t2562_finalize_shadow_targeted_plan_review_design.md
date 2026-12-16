---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: medium
depends: []
issue_type: enhancement
status: Done
labels: [shadow, skills, review_loop]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 4a36c12bb96d.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
implemented_with: codex/gpt6_3_astra
created_at: 2026-12-16 17:22
updated_at: 2026-12-16 23:39
completed_at: 2026-12-16 23:39
---

## Goal

Finalize the design of an optional, targeted final review of a whole plan in `aitask-shadow`. A user should be able to choose what matters for this particular design, evaluate the current plan, give the coding agent a coherent improvement request, and judge the revision against the same criteria. Deliver a decision-complete design in the task plan that a later implementation task can use. Keep implementation for that later task.

## Why this deserves a separate pass

Keep the current plan challenge (`>pc`), recheck (`>r`), cost-benefit triage (`>ct`) and “Where this is heading” drift assessment. They answer useful questions about individual weaknesses, the cost of their remedies and the direction of successive rounds. A sequence of sensible fixes can still produce a fragile design. A user may want to step back and ask whether the design needs the machinery that produced those concerns in the first place. The new pass should work on demand, including after an apparently clean review, without adding a mandatory checkpoint or overhead to ordinary reviews.

## Worked case to reproduce

During t2554, the ordinary reviews found real problems and called the plan on track. A separate question about overengineering led to a focused assessment of architecture, simplicity, maintainability and first-release scope. The feedback asked the agent to justify each mechanism against the user’s actual goal, consider a smaller alternative, preserve correctness guarantees and explain disagreements. The user relayed it. Shadow evaluated the revision against the original criteria.

Read the two historical versions from task data, so the example still works after archive.

```bash
./ait git show d52ff5ccf:aiplans/p2554_live_agent_edit_attribution_and_comment_policy.md
./ait git show bfe0ccd0e:aiplans/p2554_live_agent_edit_attribution_and_comment_policy.md
```

The original goal was helping agents coordinate before changing a shared file. The baseline tracked outstanding edits, reconciled partial commits and monitored changing worktree occupancy. The revision kept the most recent confirmed edit per file and session, displayed Git state separately, used configured checkout roles and tested one adapter before expansion. The split went from ten children to six. Removing commit-time retirement eliminated a race that earlier reviews had proposed guarding with extra state.

The session’s illustrative judgments were architecture 8→9, simplicity 4→8, maintainability 5→8 and first-release scope 5→9, all out of ten. These are subjective assessments. Use the reasoning behind the changes to test the procedure. The historical numbers are neither targets nor evidence of production performance.

## Decisions to settle

1. **Invocation and boundaries.** Choose the user-facing request, possible shortcode, typical point of use and behavior on a first assessment versus a reassessment. Specify how to reuse existing plan capture and snapshots and coexist with concern rounds, rejection handling and forwarding. Keep the ordinary workflows available independently.
2. **Task-specific criteria.** Decide how the user supplies priorities in plain language, how Shadow proposes a small set from the task and plan when needed, and how users refine them. Define what good and poor performance mean for each criterion, relevant evidence, tradeoffs, and protected requirements. Explain the choice of scoring scale or qualitative ratings, weighting if any, and treatment of unknowns. Avoid averaging away a correctness regression or rewarding a smaller plan for dropping required behavior.
3. **Baseline.** Specify how to identify the exact plan revision and task goal, record the chosen criteria and reasons, separate measurements from estimates, and explain the main design costs and benefits to the user. Identify the minimum information needed for a fair later comparison.
4. **Feedback for the coding agent.** Design one editable, self-contained prompt the user can forward. Include the objective, constraints to preserve, evidence behind weak ratings, priorities, questions about assumptions and simpler alternatives, and the requested response. Invite reasoned disagreement and an explanation of tradeoffs. Keep the user in control of sending and approval. Shadow remains advisory and never drives the followed pane.
5. **Reassessment.** Define how to fetch the revision, compare it with the baseline using the same definitions, show before/after judgments with concrete reasons, flag regressions and missing evidence, and decide when another pass has little value. Handle an unchanged plan, a missing baseline, a new session, and changed user priorities without silently moving the goalposts. Decide whether any additional persistence is justified.
6. **Smallest useful implementation.** Compare plausible approaches, choose one and explain what is deferred. Identify the existing skill files, helpers and tests to reuse, any necessary interface changes and the likely cost in user interaction and context. Prefer a procedure that can be demonstrated from existing material before adding tools or storage.

## Acceptance

- [ ] Record the selected end-to-end procedure, the reasons for key decisions and the alternatives declined. Resolve outstanding product choices with the user before closing the design.
- [ ] Provide a worked t2554 transcript with an initial assessment, a ready-to-forward prompt and a comparison of the two revisions. Explain how the targeted pass reached a useful conclusion alongside the generic on-track verdict.
- [ ] Demonstrate a second case with different priorities where additional complexity is justified or a smaller revision loses a required capability. Show what the user sees when the evidence is inconclusive.
- [ ] Specify how to evaluate the added value over the ordinary review alone, including actionable design changes, preserved requirements, user effort and repeatability. Include a stop condition and implementation-ready acceptance scenarios.
- [ ] Keep the result scoped to design. Identify a bounded implementation handoff and retain existing advisory, concern-triage and drift-review behavior.

## Starting points

Read `.claude/skills/aitask-shadow/SKILL.md.j2`, `plan-challenge.md`, `concern-triage.md`, `round-preamble.md`, `plan-decisions.md` and `concern-format.md` in that skill. See `aidocs/framework/shadow_agent.md` for t1734 and t2527, `.aitask-scripts/aitask_shadow_rejected.sh` for snapshots and `.aitask-scripts/monitor/concern_parser.py` for the existing user-mediated handoff. Coordinate with t2468’s work on skill size if relevant. t2554 is a case study, with no dependency on its implementation.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-16T17:15:49Z status=pass attempt=1 type=human
>
> Note: approval:6f5053ab210c403dbbe2dfa40381b412:ca2fe8dfcb40f3e6

> **✅ gate:review_requested** run=2026-12-16T17:16:35Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-16T17:42:09Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:b0b7e7e2a19dd0ba

> **✅ gate:risk_evaluated** run=2026-12-16T17:42:09Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2562/risk_evaluated_2026-12-16T17:42:09Z-risk_evaluated-a1.log`
