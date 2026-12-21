---
priority: medium
effort: medium
depends: []
xdeps: [63_4]
xdeprepo: aitasks_go
issue_type: feature
status: Postponed
labels: [testmap, testing, skills]
gates: [risk_evaluated]
anchor: 1852
created_at: 2026-12-15 12:02
updated_at: 2026-12-15 12:02
---

## Context

Stage 2 of the **interactive recommendation flow** of test-map onboarding (M6).
Created on 2026-12-15 by the coarse pass of aitasks_go#t63, the engine half of
t1857. Parent decision: Decision 9 in
`aiplans/p63_testmap_m6_onboarding_engine_verbs.md` of beyondeye/aitasks_go.

Three onboarding acts stay a person's: rejecting a seed, changing a test's kind
and declaring an axis (Invariants 3 and 10). By user decision (2026-12-15) the
engine automates the analysis. It generates a recommendation with its exact
change, rationale and evidence, stores it as pending during headless runs, and a
person resolves it in an attended run with **Accept, Modify, Decline or Defer**.

The prompts land in two stages, because the engine parts land in different waves:

| stage | owner | waits on | delivers |
|---|---|---|---|
| 1, level 1 | M6.5, the onboarding skill (a child of t1857, not created yet) | aitasks_go#t63_1, t63_2, t63_3 | the prompt loop, with **reject** recommendations |
| 2, levels 2–3 | **this task** | aitasks_go#t63_4 and M6.5 | **kind** and **axis** prompts, and the attended end-to-end check |

Stage 1 must not wait for this task. Until aitasks_go#t63_4 lands, the engine's
listing names only the acts it supports; the skill prompts for those, says the
others are not available yet, and finishes level 1 normally.

This task is standalone, not a child of t1857, so that t1857 still starts with its
own coarse pass.

## Dependency hold

`Postponed` for one reason: the **M6.5 child of t1857 does not exist yet**.
t1857's coarse pass adds its id to this task's `depends:` and sets this task to
`Ready`. The engine side is already encoded: `xdeps: 63_4` in aitasks_go.

## Scope

- Kind prompts (level 2) and axis prompts (level 3) in the onboarding skill, on
  the loop that stage 1 built. If stage 1 shipped without the reject prompts, add
  them here.
- Every answer names the recommendation's **identity and revision**, so it applies
  only to what the person was shown.
- **Recovery from a stale answer**, by the cause the engine reports:
  - `revised` (a refresh replaced or retired the row): list again and ask again;
  - `evidence` (the facts moved, the stored row is out of date): refresh that
    recommendation, then list and ask again. Listing alone would show the same
    stale row for ever.
- Headless runs never prompt and never resolve. They leave recommendations
  pending and finish normally.

## Key files to modify

- `.claude/skills/aitask-testmap-onboard/`: `classify.md`, `scaffold.md` and the
  shared prompt loop. M6.5 creates this tree.
- `tests/golden/skills/aitask-testmap-onboard/`: the rendered goldens, in the same
  commit.
- The ports to the other agent trees, where M6.5 ported the skill.

## Reference files for patterns

- The stage 1 prompt loop, as M6.5 landed it.
- `aidocs/framework/skill_authoring_conventions.md` and `stub-skill-pattern.md`.
- The engine contract: `goengines/README.md` in aitasks_go, the rows for the
  recommendation verbs that t63_3 and t63_4 land.

## Implementation plan

1. Reality check, before any edit: read the engine verbs as landed (listing,
   refresh, resolve, exit codes, stale causes) and the stage 1 loop. The names
   above are the parent pass's hypothesis, not a landed contract.
2. Add the kind prompts, then the axis prompts.
3. Add stale recovery for both causes, if stage 1 does not have it already.
4. Regenerate the goldens.
5. Write the end-to-end check below.

## Verification

- **End to end:** a headless run persists one recommendation per act and applies
  nothing. An attended run then answers with each of the four options. Check the
  resulting test files, `axes.yaml` and `onboard.yaml`.
- A refresh between display and answer is shown again, not applied.
- When only the evidence moved, the loop refreshes, asks again and **ends**. Cover
  also a recommendation that the refresh retires.
- A headless run with pending recommendations still finishes levels 0 and 1.
- Skill goldens are green.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t63_3** id=2026-12-21T17:25:43Z.1277763eb4410a576a6a459f from=aitasks_go#t63_3 from_verified=yes at=2026-12-21T17:25:43Z base=ab88c656d73aab8df919d8c65c514a423e61bdfc base_branch=main dirty=yes host=omg16
>
> | User decision (2026-12-21, during aitasks_go#t63_3's plan approval). As planned at aitasks_go 39d80ed; confirm against the landed tree.
> | 
> | This task's premise is void. Full automation is now a primary design goal: every decision a person can confirm must also be resolvable by a code agent, and human-only restrictions on rejection, kind changes and axis declaration are removed. As a result:
> | - There is no Decision 9 recommendation store (no recommendations[] table, no resolve verb, and no aitasks_go#t63_7).
> | - There is no human-only resolution, and headless runs no longer leave recommendations pending: in autonomous (headless) mode the agent acts directly.
> | - The reconciled shape: assisted mode keeps prompts where the person answers; autonomous mode decides directly through the existing verbs (onboard reject, classify --apply, scaffold) with --by agent:<s>. The evidence comes from read-only output (adopt --dry-run's ADOPT_PLAN / ADOPT_EVIDENCE). Do not rebuild the store.
> | - aitasks#t1857's coarse pass reconciles this task's scope before activating it (also noted there).
