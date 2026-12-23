---
priority: medium
effort: high
depends: [t2468_1]
issue_type: refactor
status: Ready
labels: [shadow, skills, skill_optiomizations]
gates: [risk_evaluated]
anchor: 2464
created_at: 2026-12-18 13:13
updated_at: 2026-12-18 13:13
---

## Context

Child 2 of t2468 (the `aitask-shadow` deep review). `impl-challenge.md` is
7,202 words and loads whole for every effort tier, although the Quick tier's
own method is about 200 words (`quick → 1 diff pass → no verify → ≤4
findings`). It handles these findings:
- **3:** split it so each tier loads what it needs;
- **5:** the "do NOT spawn subagents" ban with no reason;
- **6:** fixed quotas. The user decided to keep the quotas, state their basis,
  and spin the measured eval into a follow-up task;
- **10:** the disposition rubric appears five times;
- **12:** history narration.

Depends on t2468_1. Read its archived plan first: whether arm B shipped decides
whether `concern-emit.md` exists, and **if arm A shipped, the producers' emit
text may receive only forced citation and authority-location edits** (e.g.
`impl-challenge.md:604` "The catalog's rubric in `impl-review-angles.md` stays
authoritative" becomes a pointer to the rubric's new home), with every
duplicate placement and the substance unchanged.

Detailed steps: `aiplans/p2468/p2468_2_shadow_impl_challenge_restructure.md`
and the parent plan `aiplans/p2468_shadow_skill_unhobbling_deep_review.md`
(section "t2468_2").

## Key files to modify

- `.claude/skills/aitask-shadow/impl-challenge.md`: core (inputs, review-state
  assessment, tier selection, findings presentation, emit pointer).
- `.claude/skills/aitask-shadow/impl-review-angles.md`: keeps the angle texts,
  verdict ladder, recall addendum and gap sweep. The shared reporting rules
  move out of it.
- `tests/test_shadow_disposition_surfaces.py` (`SITES` move with the rules),
  `tests/test_skill_render_aitask_shadow.sh` (Tests 1p, 2, 2g), and the
  impl-challenge goldens (× 3 profiles + OpenCode).
- New: `tests/test_shadow_rule_citations.py`. Narrow scope: shipped
  skill-document references, plus the relocated rule destinations only; never
  runtime files like `plan_r1.md`. Include a missing-heading negative control.

## Must-keep rules (inventory before moving)

These are shared reporting rules that every tier depends on. Today the catalog
owns them (`impl-review-angles.md` "## Ordering, caps, and the
no-silent-omission rule" and "## Disposition rubric"):
- the disposition rubric;
- partition order;
- the cap cutting informational first, then follow-up;
- the **cap-overflow rule** (blocking is never truncated);
- mandatory omission disclosure, with REFUTED as the only silent drop;
- the anti-drop rule;
- the ownership treatment ("the diff" means the task's scoped composite).

They must be reachable from Quick without the catalog. Check with two isolated
subagent spot runs (a scratch fixture checkout bound with
`aitask_shadow_scope.sh --checkout`):
- five blocking bugs: Quick reports all five and states the blocking overflow;
- 2 blocking + 4 follow-up: Quick reports 2 + 2 and discloses "2 follow-up
  omitted (cap)".

## Reference files

- `aidocs/codeagents/claudecode_builtin_prompts.md`: the stated basis for the
  quotas.
- `./.aitask-scripts/aitask_explain_context.sh --max-plans 5
  .claude/skills/aitask-shadow/impl-challenge.md
  .claude/skills/aitask-shadow/impl-review-angles.md`: history of the subagent
  ban.

## Planned mitigation carried here

`quota_eval_followup` (timing: after): a seeded-bug recall/precision eval of
the per-angle quotas and the separate verify pass, against "cover these angles,
verify before reporting", possibly on the t2186 harness. Create it at this
child's Step 8d.

## Verification

- `bash tests/test_skill_render_aitask_shadow.sh`
- `python3 tests/test_concern_parser.py`
- `python3 tests/test_shadow_disposition_surfaces.py`
- `python3 tests/test_shadow_rule_citations.py`
- `bash tests/test_shadow_boundary_inventory.sh`
- `./.aitask-scripts/aitask_skill_verify.sh`, with goldens regenerated
- the two Quick spot runs
- the per-tier loaded-word table, before and after

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2608** id=2026-12-23T11:02:05Z.f09f85d8a2667ee3c570b368 from=t2608 from_verified=yes at=2026-12-23T11:02:05Z base=63767254e66da0688b681faf18bd9e97afe486b4 base_branch=main dirty=yes host=omg16
>
> | Advisory: t2608 landed as commit 63767254e. All four concern producers (plan-challenge, plan-assumptions, plan-diagnose-errors, impl-challenge) now carry a 'Give every concern an id' directive before the plain-words directive, a 'Concern id' bullet in the rules list, a sentence after the rejection-store consult, and numbered example rows. TestProducerConcernIdRule in tests/test_concern_parser.py requires the rule in both the prose step and the rules list of every known producer. impl-challenge.md also says that tentative-ownership items continue the same numbering. Its goldens under tests/golden/procs/aitask-shadow/ were regenerated, so line numbers and quotes taken before that commit may be stale.
