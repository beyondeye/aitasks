---
priority: medium
effort: medium
depends: []
issue_type: enhancement
status: Ready
labels: [task_workflow, doc_review, doc_quality, skills]
gates: [risk_evaluated]
created_at: 2026-11-29 09:31
updated_at: 2026-11-29 09:31
---

## Goal

Give task-workflow's **plan phase** the same documentation discipline that t2369
gave Step 8. Feedback and forwarded shadow concerns that affect documentation, or
a plan's documentation steps, are checked against the code and the project's
doc-update guide before they go into the plan. Every such item gets a recorded
resolution.

## Problem (found while exploring, 2026-11-29)

- **Step 8 already does this, but only after implementation.** `doc-review.md`
  `## Applying feedback to documentation` (referenced from `SKILL.md` Step 8
  "Need more changes", ~line 845) treats every item, whether a shadow concern or
  typed feedback, as a finding to investigate. It verifies factual claims against
  the implementation, treats offered wording as advisory, and puts a confirmed fix
  on the page that owns that kind of detail, under the guide's page-type and
  reader-level rules. It logs one resolution per item (`Concern resolutions:` in
  the Post-Review Changes entry).
- **Plan revision applies feedback as given.** `planning.md` `## Checkpoint
  (after plan is saved)` → "Revise plan" step 3 says: "If the user already named
  a specific modification … apply it directly." Feedback given when a plan is
  rejected in plan mode (`ExitPlanMode`) has no procedure at all. Shadow plan
  concerns (`>pc` `plan-challenge.md`, `>pa`, `>ps`, forwarded through the
  minimonitor concern picker) arrive through these routes and go into the plan
  with no check against the guide and no resolution log.
- **Planning never reads the guide.** `planning.md` §6.1 and the plan contract
  `.aitask-scripts/skill_templates/_planning_plan_contract.md` have no
  documentation item. The guide's `## Change-kind → doc-area map`
  (`aitasks/metadata/doc_update_guide.md`, ~line 277) is not used at planning. The
  only rule of this kind is `aidocs/framework/planning_conventions.md` §"User-facing
  features: docs are a plan deliverable" (~line 118). It covers TUI features
  only, and the skill does not load it.
- **Concrete case: t2258_11** (Workflows audit, Review & Quality group) is a
  docs restructure bound to the guide by its "Method (binding)": the
  detail-placement boundary (behaviour detail → reference page, public
  architecture → `development/`, contributor-only → `aidocs/`), page types,
  prose rules, and "rule refinements go back into the guide". The user forwards
  concerns to it at plan time, and some of them can go against those rules
  (e.g. "move this script output to aidocs/" when the site tells readers to call
  that script). Today the plan would simply absorb them.

## Proposed scope

1. **A plan-phase concern-intake rule.** Put it in one shared place:
   preferably a new section of `doc-review.md`, or a sibling procedure that
   shares its wording with `## Applying feedback to documentation`, so the two do
   not drift. Reference it from every plan-revision route:
   - `planning.md` Checkpoint "Revise plan" (steps 3–4);
   - feedback given when `ExitPlanMode` is rejected (state the rule in §6.1
     "While in plan mode");
   - the verify path when it is driven by forwarded concerns, if that applies.

   The rule applies when an item affects, or may affect, documentation or the
   plan's documentation steps. Decide during planning whether every plan-time
   concern should get the verify-first treatment, or only documentation ones.
   For each such item:
   - verify its factual claims against the code (and the guide), not the
     concern's own framing;
   - treat offered wording as advisory;
   - **check it against the guide's rules** (placement boundary, page types,
     reader levels, prose rules). When a concern conflicts with a guide rule,
     do not silently follow it or drop it. State the conflict (which rule,
     where), recommend an option, and let the user decide. A user override is
     recorded with its reason. When the task binds "rule refinements go back
     into the guide" (the t2258 audit children do), the override is also
     recorded as a guide-refinement candidate;
   - record **one resolution per item** in the plan (a section such as
     `## Plan review resolutions`): adopted (where in the plan) / already
     covered / incorrect (evidence) / conflicts with guide rule X → user
     decision / deferred (disposition).
2. **Optional (decide in planning): a guide-driven documentation item in the
   plan contract.** When the plan changes user-facing behaviour, the plan names
   the doc pages it will touch, using the guide's Change-kind → doc-area map, so
   Step 8's review has a planned target and the gap is not found only after
   coding. Keep this light. It must not turn into a second review.
3. **Out of scope here (suggest separate tasks):** a doc-rules angle in the shadow
   `plan-challenge.md` (sender side). The forward-payload preamble is already
   t2384, which stays separate (it was not folded); cross-reference it.

## Coordination with t2388 (REQUIRED)

t2388 (`make_step8_doc_review_profile_configurable`, Implementing when this task
was created) adds an execution-profile key, proposed `doc_review` (bool, missing
= on, `fast` ships `true`). With the key off, the Step 8 doc-review sites render
away, including the "Need more changes" documentation-feedback rule. The new
plan-phase rule should switch with the **same** key, so that one knob turns
documentation review on or off across both phases.

- **At this task's planning, check t2388's status.**
  - **If it is still open**, send it a note with `/aitask-note` (or
    `./ait note 2388 --from <this task id> --with-live --file -`). Say that a
    plan-phase intake rule is coming, which sites it adds (planning.md
    Checkpoint / §6.1, and possibly the plan contract), and ask that the key's
    name, description and profiles.md/settings text cover the plan phase too
    (not only "Step 8"). Agree which task gates the new sites.
  - **If it has landed**, gate the new sites directly on its key, extend its
    profiles.md / `profile_editor.py` help text and docs to cover the plan
    phase, and add `doc_review: false` / missing-key render assertions for the
    new sites next to t2388's.
- Record in this task's plan which path was taken.

## Starting points

- `.claude/skills/task-workflow/doc-review.md` (`## Applying feedback to documentation`)
- `.claude/skills/task-workflow/planning.md` (§6.1 "While in plan mode", `## Checkpoint (after plan is saved)` "Revise plan")
- `.claude/skills/task-workflow/SKILL.md` Step 8 (~lines 742–860) for the pattern
- `.aitask-scripts/skill_templates/_planning_plan_contract.md`
- `aitasks/metadata/doc_update_guide.md` (`## How a subject spans levels`, `## Page types`, `## Change-kind → doc-area map`)
- `aidocs/framework/planning_conventions.md` (~line 118)
- `.claude/skills/aitask-shadow/plan-challenge.md`, `concern-format.md` (how concerns are produced and forwarded)
- `aitasks/t2258/t2258_11_audit_workflows_review_quality.md` (motivating case)
- `aitasks/t2388_make_step8_doc_review_profile_configurable.md`, `aitasks/t2384_shadow_concern_preamble_for_documentation.md`

## Conventions

- Skill changes go to the Claude Code tree first. `planning.md` is a Jinja
  template: run `./.aitask-scripts/aitask_skill_verify.sh` and regenerate the
  affected goldens (`tests/golden/procs/task-workflow/…`) in the same commit
  (`aidocs/framework/skill_authoring_conventions.md`). Suggest follow-up tasks for
  the Codex / OpenCode ports.
- Contract tests: extend `tests/test_doc_review_step8_contract.sh`, or add a
  sibling plan-phase contract test, to pin the new references.
- Website: `website/content/docs/skills/aitask-pick/documentation-review.md`
  should say the rule also applies at plan revision. Run
  `website/check_links.py --build`.
