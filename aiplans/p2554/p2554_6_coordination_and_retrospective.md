---
Task: t2554_6_coordination_and_retrospective.md
Parent Task: aitasks/t2554_live_agent_edit_attribution_and_comment_policy.md
Sibling Tasks: aitasks/t2554/t2554_1_comment_guidance.md, aitasks/t2554/t2554_2_edit_hook_feasibility.md, aitasks/t2554/t2554_3_first_observed_edit.md, aitasks/t2554/t2554_4_concurrent_use_evaluation.md, aitasks/t2554/t2554_5_remaining_edit_adapters.md
Archived Sibling Plans: aiplans/archived/p2554/p2554_*_*.md
Base branch: main
Output branch: main
---

# Validate coordination across supported agents and publish measured limits

Final in-scope retrospective for t2554. Read the completed sibling plans and verify the explicit expand decision in t2554_4. If absent, retain the pause. Coordinate through a small read interface. t1343 owns the store and minimonitor, t1719 owns admission and t1344 owns finer merge analysis. Their unrelated UI work must not block the final report.

Parent task `aitasks/t2554_live_agent_edit_attribution_and_comment_policy.md` and approved design `aiplans/p2554_live_agent_edit_attribution_and_comment_policy.md`. Dependencies are t2554_1, t2554_2, t2554_3, t2554_4, t2554_5. Read completed sibling plans under `aiplans/archived/p2554/` first.

## Scope and files

- `tests/data/edit_hooks/` and the pilot's end-to-end tests for the final supported matrix and mixed evidence regression.
- `website/content/docs/commands/who-edits.md` and `aidocs/framework/edit_attribution_evaluation.md` for instructions, measurements, user experience and supported limitations.
- Only if the field decision justifies a shadow hint, update `.aitask-scripts/lib/shadow_scope.py`, its consuming skill/template, `tests/test_shadow_scope.sh` and `aidocs/framework/shadow_agent.md` together.

## Existing interfaces

Use t1343's read-only interface, the actual admission preflight in `.claude/skills/task-workflow/parallel-admission.md`, `.aitask-scripts/lib/parallel_admission_collect.py` and the existing Git historical pipeline. Compare the approved parent plan's deferred triggers with the recorded observations.

## Implementation

1. [ ] Combine the actual support and field findings. Verify real and scripted outcomes separately for all three agents. Check recent successful edit evidence, declared-only intent, weak mentions, independent Git state and incomplete coverage. Preserve the shared acceptance case verbatim below.
2. [ ] Exercise two writers, concurrent calls in one map, dirty baseline, missing hooks, crashes, stale identities, partial and complete commits, handover, duplicates, failed events and read-only lookup. Ensure no collector changes source or index, no cleanup erases a peer and no dedicated edit is labeled observed.
3. [ ] Verify any available minimonitor and admission evidence through their existing contracts. Cross-link missing owner work without declaring it delivered. Only add a narrow read-only shadow signal if pilot feedback shows a practical need. Keep its parser and tests in step and never convert a hint into permission.
4. [ ] Publish sample sizes per tool and operation, confirmed file coverage, declared precision and coverage, missed edit causes, false assignments, unknowns, p50/p95 overhead and the user response. Treat 99% as a hypothesis. Keep unsupported, untested and dedicated cases separate.
5. [ ] Finish configuration, removal and coordination docs including the same-file commit hazard, comment examples and uncertainty. Reuse t1344 for finer merge questions. Recommend new lifecycle, storage or coverage work only with measured evidence and no existing owner. Leave historical annotations and broader comment cleanup separate.

## Destination checks

Resolve the actual destination independently of the actor. Test the shared root and a t2510 shared integration checkout, then a framework dedicated worktree and a t2510 child's own worktree. From a dedicated cwd target a shared absolute path. Where supported include a mixed call with the same relative path in both trees, the reverse direction, ambiguous endpoints, moves and partial failures. Skip patch parsing only with proven dedicated containment. Otherwise permit minimal destination extraction and retain independently confirmed shared successes. Dedicated changes stay Git-derived merge hints. Unrecognized roles and uncertain targets stay unknown. No occupancy tracking.

- **Shared acceptance example for t2554_6, t1343 and t1719.** Track both `docs/user guide.md` and `guide.md`. In shared checkout A, one task's approved plan explicitly targets only `docs/user guide.md` and mentions `docs/context.md` only as background. The same session successfully edits `src/extra.py` outside the plan, confirmed by its tool. Git shows a change to `src/extra.py` in another task’s verified dedicated checkout B. Check all results together. The target must resolve to the complete `docs/user guide.md` or unknown, with no claim on `guide.md`. A's `src/extra.py` edit must remain visible as observed even if the target is unknown. The context mention stays weak and cannot establish an edit or conflict. B's matching path is Git-derived potential merge risk only and carries no tool observation. A single task-wide label must neither suppress the confirmed edit nor strengthen the mention.

## Verification

- Run the final matrix and existing session, change-surface, approval, archive and history checks. Inspect actual command output before and after a commit. Fail any false named writer and narrow that combination.
- Check consumer behavior where available, including t2510 shared integration versus dedicated child checkouts. Test shadow changes only if made. Verify no verdict grants commit or overwrite permission.
- Build affected documentation with the repository's current command and check example output, setup round trips, sample sizes, known gaps and links to related work.

## Completion

At review distinguish measured outcomes, exclusions and untested cases. Record decisions and deviations in the final notes. Follow task-workflow Step 9 for gates, merge if applicable, cleanup and archival. Check the parent’s approval settlement before any last-child archival.
