---
Task: t2554_4_concurrent_use_evaluation.md
Parent Task: aitasks/t2554_live_agent_edit_attribution_and_comment_policy.md
Sibling Tasks: aitasks/t2554/t2554_1_comment_guidance.md, aitasks/t2554/t2554_2_edit_hook_feasibility.md, aitasks/t2554/t2554_3_first_observed_edit.md, aitasks/t2554/t2554_5_remaining_edit_adapters.md, aitasks/t2554/t2554_6_coordination_and_retrospective.md
Archived Sibling Plans: aiplans/archived/p2554/p2554_*_*.md
Base branch: main
Output branch: main
---

# Evaluate real concurrent use and decide whether to expand

Checkpoint B tests the pilot as a coordination tool before multiplying adapters. A developer needs to find the other live task before touching the file. The system makes no claim about who owns remaining hunks. Counts or absence of feedback cannot authorize expansion. Children 5 and 6 must check this decision.

Parent task `aitasks/t2554_live_agent_edit_attribution_and_comment_policy.md` and approved design `aiplans/p2554_live_agent_edit_attribution_and_comment_policy.md`. Dependencies are t2554_3. Read completed sibling plans under `aiplans/archived/p2554/` first.

## Scope and files

- `aidocs/framework/edit_attribution_evaluation.md` for setup, observed cases, user experience, data and limitations.
- `tests/data/edit_hooks/` and the pilot test harness for any small, synthetic reproductions of real failures. Keep live data out of the repository.
- After review, record the user's explicit decision in this child plan's Final Implementation Notes, using the workflow's normal closeout.

## Existing interfaces

Use the capability report from t2554_2, t2554_3's command guide and tests, the parent plan's checkpoint B and the current setup help. Distinguish real sessions from fixtures. No dependency on admission, shadow or minimonitor.

## Implementation

1. [ ] Arrange a consented trial with two live supported sessions and different tasks in an isolated shared project. Establish independent ground truth for paths and sessions. Use synthetic content for deliberate contention. Avoid overwriting or committing another person's work.
2. [ ] Before commit, have both participants inspect `ait who-edits -- <path>` and record whether they could identify whom to contact. Include an explicit declared target, an out-of-plan edit, unrelated dirt, no hooks, a clean file and stale evidence. Exercise the shared acceptance example where possible.
3. [ ] Compare hook-on and hook-off samples per version. Report p50/p95 added time, setup/removal friction, useful contacts, known peers missed, false assignments and reasons for unknowns. Separate supported shared edits from dedicated or unsupported operations. Keep human reports separate from replays.
4. [ ] Demonstrate that a partial commit, subsequent clean commit and later session do not transfer evidence. Keep prior observations and label current Git state separately. Isolate dangerous or unsupported cases in fixtures.
5. [ ] At review present the measured tradeoffs and ask for one explicit decision to expand, revise and repeat, or pause. Record the exact decision and supporting evidence in final notes. If live trials or an answer are missing, leave the decision open. On revise or pause, keep expansion postponed and identify the next experiment. Do not introduce a framework-wide gate.

## Destination checks

Resolve the actual destination independently of the actor. Test the shared root and a t2510 shared integration checkout, then a framework dedicated worktree and a t2510 child's own worktree. From a dedicated cwd target a shared absolute path. Where supported include a mixed call with the same relative path in both trees, the reverse direction, ambiguous endpoints, moves and partial failures. Skip patch parsing only with proven dedicated containment. Otherwise permit minimal destination extraction and retain independently confirmed shared successes. Dedicated changes stay Git-derived merge hints. Unrecognized roles and uncertain targets stay unknown. No occupancy tracking.

- **Shared acceptance example for t2554_6, t1343 and t1719.** Track both `docs/user guide.md` and `guide.md`. In shared checkout A, one task's approved plan explicitly targets only `docs/user guide.md` and mentions `docs/context.md` only as background. The same session successfully edits `src/extra.py` outside the plan, confirmed by its tool. Git shows a change to `src/extra.py` in another task’s verified dedicated checkout B. Check all results together. The target must resolve to the complete `docs/user guide.md` or unknown, with no claim on `guide.md`. A's `src/extra.py` edit must remain visible as observed even if the target is unknown. The context mention stays weak and cannot establish an edit or conflict. B's matching path is Git-derived potential merge risk only and carries no tool observation. A single task-wide label must neither suppress the confirmed edit nor strengthen the mention.

## Verification

- Demonstrate a real, pre-commit lookup from both sessions. Record the actual usefulness and any failures. Do not count fixtures as a live trial.
- Check the report has denominators, versions, uncertainty and negative controls. A wrong named writer requires narrowing or revisiting support.
- Verify the recorded expansion decision is discoverable by the next child. Missing, pause or revise cannot enable rollout.

## Completion

At review distinguish measured outcomes, exclusions and untested cases. Record decisions and deviations in the final notes. Follow task-workflow Step 9 for gates, merge if applicable, cleanup and archival. Leave other children and the parent active.
