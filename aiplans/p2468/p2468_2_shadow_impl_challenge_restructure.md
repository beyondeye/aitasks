---
Task: t2468_2_shadow_impl_challenge_restructure.md
Parent Task: aitasks/t2468_shadow_skill_unhobbling_deep_review.md
Sibling Tasks: aitasks/t2468/t2468_1_*.md, aitasks/t2468/t2468_2_*.md, aitasks/t2468/t2468_3_*.md, aitasks/t2468/t2468_4_*.md
Archived Sibling Plans: aiplans/archived/p2468/p2468_*_*.md
Base branch: main
Output branch: main
---

## Context

Child of t2468, the deep review of `aitask-shadow` (42,370 words in 17 files).
The parent plan `aiplans/p2468_shadow_skill_unhobbling_deep_review.md` was
approved after five review rounds (2026-12-17/18), and this child's steps are
copied from it verbatim. Read the archived plans of earlier siblings first:
t2468_1's decision (arm A or arm B) constrains every later child.

## Steps — t2468_2: `impl-challenge.md` restructure (findings 3, 5, 6, 10, history in 12)

1. **Load by tier.** Keep `impl-challenge.md` as the shared core: inputs,
   review-state assessment, tier selection, presentation, and the emit pointer.
   - **First, take inventory of the shared reporting rules** that the catalog
     owns today but every tier depends on. Today the only home of the
     partition, cap-overflow and no-silent-omission rules is
     `impl-review-angles.md` "## Ordering, caps, and the no-silent-omission
     rule". The inventory covers:
     - the disposition rubric (classification);
     - partition order: blocking → follow-up → informational, severity within;
     - the cap cutting informational first, then follow-up;
     - the cap-overflow rule (the blocking partition is never truncated; the
       other partitions are omitted when it overflows);
     - mandatory omission disclosure (count, partition, reason); REFUTED as the
       only silent drop;
     - the anti-drop rule;
     - the ownership treatment ("the diff" means the task's scoped composite,
       never every dirty file).
   - Move these rules into the core's `## Findings presentation (all tiers)`,
     which every tier loads, or into `concern-emit.md` where they are emit
     rules. The catalog keeps only what the larger tiers use: the angle texts,
     the verdict ladder, the recall addendum and the gap sweep. Quick then needs
     no catalog read, and its "≤4 findings" wording points at the cap-overflow
     rule instead of standing alone. Default reads S0–S2 from the catalog.
   - **Checks for the Quick tier:**
     - a static render test that the core states each inventoried rule, that the
       Quick section names no catalog dependency, and that the cap-overflow rule
       is reachable from Quick;
     - two subagent spot runs, isolated exactly like child 1's `>i2` cell (a
       scratch fixture checkout, `--checkout`, arm-tree paths): (a) a diff
       seeding **five blocking** bugs, where Quick must report all five and
       state that the cap was exceeded by the blocking overflow; (b) a
       mixed-priority diff (2 blocking + 4 follow-up), where Quick must report
       the 2 blocking + 2 follow-up and disclose "2 follow-up omitted (cap)".

       A failing run blocks the child.
   - Decide whether the shared-checkout ownership block (~1,300 words) can load
     only when foreign changes exist. Keep the ownership boundary itself always
     loaded.
   - Report the words loaded per tier, before and after.
2. **Finding 5.** Find the reason for the "do NOT spawn subagents" rule. Check
   with `aitask_explain_context.sh` on `impl-challenge.md` and
   `impl-review-angles.md`, and check Codex/OpenCode subagent availability.
   Either state that reason once, in the catalog, or replace the rule with a
   when-to-delegate rule. Remove the uppercase ban, and make
   `impl-review-angles.md:17` consistent with the result.
3. **Finding 6.** Keep the quotas and state their basis in one sentence (the
   extracted `/code-review` prompt, `aidocs/codeagents/claudecode_builtin_prompts.md`).
   Create the follow-up eval task (spawned "after" mitigation
   `quota_eval_followup`; see Risk).
4. **Finding 10.** Keep the disposition rubric in one place that every tier
   loads: the core's findings-presentation section, or `concern-emit.md` if
   child 1 created it. It must not stay in the catalog, because Quick no longer
   reads the catalog. Make every other copy a pointer, and merge the two copies
   inside the catalog. Then update `tests/test_shadow_disposition_surfaces.py`
   `SITES` to the surviving homes. The two catalog sites
   (`## Disposition rubric`, `## Ordering, caps, …`) move with the rules. Keep
   the proximity / stale-enumeration rule and the rendered-fast check.
5. **Finding 12.** Delete the history narration (`:13–17`, `:540–542`).
5b. **References resolve after the move, in either arm.** Add
   `tests/test_shadow_rule_citations.py`. Its scope is deliberately narrow: only
   references to **shipped skill documents**, never a general `*.md` scan. The
   skill also names runtime files (`plan_r1.md` snapshots, the rejected store,
   draft-plan placeholders), and those are out of scope. It scans the shadow
   authoring sources and the Claude-fast render, and checks two things:
   - every reference to a file in the shipped skill-document set (the
     `PROC_FILES` inventory plus `SKILL.md`, and `concern-emit.md` /
     `aidocs/framework/shadow_concern_format.md` where they exist) points at a
     file that exists;
   - every **relocated rule** is defined under a heading at its cited
     destination. These are the rules moved by children 1–2: disposition
     rubric, partition order, cap-overflow rule, no-silent-omission rule,
     anti-drop rule, the ownership treatment, and "Rejected-concern
     suppression".

   Run it on the tree as it stands in either arm. It catches pointers like
   `impl-challenge.md:604` that still name `impl-review-angles.md` after the
   rubric moves. Include a negative control: a synthetic citation to a missing
   heading must fail. Producer emit text gets only the forced
   citation/authority-location edits, with duplicate placements and substance
   unchanged.
6. Update the impl-challenge goldens (× 3 profiles + OpenCode), Tests 1p, 2, 2g,
   and the boundary inventory test.


## Verification (every child)

- `bash tests/test_skill_render_aitask_shadow.sh`
- `python3 tests/test_concern_parser.py`
- `python3 tests/test_shadow_disposition_surfaces.py`: `aitask_skill_verify.sh`
  does not run it, so run it explicitly. It is required for children 1 and 2,
  which move its anchored headings, and for child 4, whose "load-bearing" sweep
  edits the same files.
- `python3 aidocs/benchmarks/shadow_emit/test_scorer.py` (child 1: scorer
  negative examples)
- Child 1, if B ships: the rendered-surface identity check (Claude-fast
  re-render vs the measured arm-B tree, empty `diff -r` on B's files).
- `python3 tests/test_shadow_rule_citations.py`, from child 2 onward.
- `python3 tests/test_concern_dimensions.py`
- `python3 tests/test_concern_picker_modal.py`
- `bash tests/test_shadow_boundary_inventory.sh`
- `./.aitask-scripts/aitask_skill_verify.sh`, with goldens regenerated in the
  same commit
- `shellcheck` on any changed `.sh`
- Child 1 additionally: `aidocs/benchmarks/shadow_emit/report.md` with the
  decision. If any doc under `website/content/` changes, also run
  `website/check_links.py`.
- Step 9 (Post-Implementation) archives each child and then the parent.


Step 9 (Post-Implementation) archives this child.

## Risk

### Code-health risk: medium
- Moving Quick off the catalog could hide a fifth blocking defect behind the ≤4 cap · severity: medium · → mitigation: covered in step 1 (reporting rules moved to the core, plus the two Quick spot runs)
- A pointer to a moved rule could go stale (e.g. `impl-challenge.md:604`) · severity: medium · → mitigation: covered in step 5b (`test_shadow_rule_citations.py`)

### Goal-achievement risk: low
- The quota question (finding 6) stays unmeasured · severity: low · → mitigation: quota_eval_followup

### Planned mitigations
- timing: after | name: quota_eval_followup | type: test | priority: low | effort: high | inline_risk: low | added_complexity: high | addresses: finding 6 quotas stay unmeasured | desc: seeded-bug recall/precision eval of impl-challenge per-angle quotas and the separate verify pass vs "cover these angles, verify before reporting" (possibly on the t2186 harness)
