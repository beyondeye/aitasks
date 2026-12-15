---
priority: medium
risk_code_health: low
risk_goal_achievement: medium
effort: high
depends: []
issue_type: feature
status: Done
labels: [shadow, shadow-concern, minimonitor]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 4a36c12bb96d.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
implemented_with: claudecode/fable5_2
created_at: 2026-12-14 12:05
updated_at: 2026-12-15 18:51
completed_at: 2026-12-15 18:51
---

## Goal

Add an on-demand **second-pass triage** capability to the shadow agent
(`/aitask-shadow`). Given concerns the shadow already emitted for a followed
agent's plan or implementation, it challenges each concern's cost-benefit
ratio, proposes cheaper alternatives that keep most of the value, checks for
reuse, and recommends a verdict — so the user can decide what to forward
without the followed agent over-building and without review rounds widening
the task.

## Problem

Concerns that are valid get forwarded as written, and the followed agent
addresses them in full. The plan or diff then grows far beyond what the value
justifies, and each further round adds machinery to answer the previous one.
The existing trailers (Improves / Worsens / Effort, Disposition) price a
concern but do not offer a smaller way to get most of its value.

## Requirements (from the requirements interview with the user, 2026-12-14)

### Trigger and input
- Own shortcode in the Step 3 capability list, optionally followed by concern
  numbers (e.g. triage `2 5`).
- After a producer round that contains costly concerns, the shadow adds one
  line offering the triage. It never runs unasked. Not part of the
  auto-recheck loop; no picker key.
- Input is the shadow's own latest block, limited to: the concerns the user
  names, or — when none are named — the **costly** ones. Cheap concerns pass
  through untouched.
- **Costly** = `Effort` medium or higher OR `Worsens: simplicity` medium
  or higher. A concrete touch list (files, call sites, new state/helpers,
  tests) is a bonus when cheap to produce, not a requirement.
- One procedure for plan concerns and implementation concerns; only the
  evidence differs (plan text vs diff).

### Per-concern analysis
- Verdict per concern: accept as is / reject / reframe / needs clarification.
- The triage may conclude that **no cheaper alternative is viable** — the
  full fix is the right one — when it supports that with evidence. It must
  not invent a weaker variant just to have one.
- For a valid but expensive concern: keep the original and add one or two
  cheaper alternatives. Recommend the best cost-benefit option, stating
  implementation effort, value retained, residual risk and reuse
  opportunities.
- Distinguish **rejecting the concern itself** from **rejecting an expensive
  proposed solution** (the concern stands, the fix is too costly).
- Reuse check, with investigation effort scaled to the estimated
  implementation cost: prefer existing infrastructure in the codebase first,
  then look at concrete pending aitasks that need similar machinery. No
  speculative generalization: recommend shared machinery (a separate task or
  a note to the owning task) only when its incremental cost is justified by
  identifiable reuse.
- Missing information: investigate proportionately from code / plan / task;
  ask the user directly for product and scope decisions.
- Suggest a follow-up task only when the remaining value justifies it.

### Output
- A new triaged concern block that replaces the earlier one in the picker:
  originals preserved, alternatives as separate rows, each independently
  forwardable.
- Related variants share a visible identifier (e.g. 3, 3a, 3b); the
  recommended variant is clearly marked.
- Grouped selection logic in the picker (choosing one deselects its siblings)
  is deliberately deferred until usage shows a need.
- A forwarded alternative carries an explicit scope boundary ("do only X; do
  not add Y") so the followed agent cannot grow it back into the full fix.
- Rejections are written to the rejection store only when the user explicitly
  confirms them. Unresolved concerns stay available for a later triage.

### Whole-task view
- Reuse the existing round-preamble drift analysis
  (`round-preamble.md`) rather than building a second one.
- Report the cumulative cost of the recommended set against the original
  task's value.
- Identify cases where one smaller change resolves several concerns.
- Flag concerns that exist only because of machinery added in an earlier
  round, and offer reverting that addition as an alternative.
- Explicitly recommend simplification, reverting unnecessary machinery, or
  stopping review when marginal benefit becomes negligible.
- All recommendations stay advisory. Unresolved correctness risks are listed
  separately and are never folded into a "stop reviewing" recommendation.

## Existing machinery to build on (do not duplicate)
- Concern block format, impact vector, dispositions:
  `.claude/skills/aitask-shadow/concern-format.md`,
  `.aitask-scripts/monitor/concern_parser.py`, `concern_dimensions.py`.
- Rejection store: `.aitask-scripts/aitask_shadow_rejected.sh`.
- Spin-off triage arm in the picker (draft follow-up tasks).
- Round preamble / drift signal: `round-preamble.md`.
- Architecture doc: `aidocs/framework/shadow_agent.md`.

## Implementation constraints (user decision, 2026-12-14)
- Standalone task, implemented as **one task** (not a child of t1159, not
  split into children up front).
- Prioritize a **skill-only implementation**: new/edited procedure text that
  reuses the existing concern format, parser, picker and rejection store
  unchanged.
- Any infrastructure change (format, `concern_parser.py`, picker, rejection
  store helper) requires explicit justification in the plan: what the
  skill-only route cannot deliver and why that is worth the cost.

## Open design questions for planning
- How variant identifiers (3 / 3a / 3b) and the "recommended" mark are
  represented in the block so the parser and picker stay compatible, and how
  the round header / block signature behave for a triage block.
- How "reject the solution, keep the concern" is recorded versus a rejection
  of the concern, given the store suppresses by substantive similarity.

## Notes
- The skill is a stub + `.md.j2` pair with rendered sub-procedures: read
  `aidocs/framework/skill_authoring_conventions.md` and
  `aidocs/framework/shadow_agent.md`, run `aitask_skill_verify.sh`, and
  regenerate goldens in the same commit.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-15T10:39:59Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-15T16:15:07Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-15T16:50:58Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:ae33c2fcbd995451

> **✅ gate:risk_evaluated** run=2026-12-15T16:50:58Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2527/risk_evaluated_2026-12-15T16:50:58Z-risk_evaluated-a1.log`
