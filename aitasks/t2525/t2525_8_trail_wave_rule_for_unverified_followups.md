---
priority: medium-high
effort: low
depends: []
issue_type: enhancement
status: Ready
labels: [trails, skills]
gates: [risk_evaluated]
anchor: 2525
created_at: 2026-12-24 07:59
updated_at: 2026-12-24 07:59
---

## Goal

Stop implementation trails from putting follow-up tasks in early waves only
because they are small and independent. Agreed with the user on 2026-12-24.

## Why

`/aitask-trail` receives each member's `priority` and `followup_kind`, but its
analysis step (`.claude/skills/aitask-trail/SKILL.md.j2`, "2c: Analyze") uses only
hard dependencies to constrain wave order. Nothing says how priority or an
unverified follow-up should count.

Measured 2026-12-24 on the first version of 23 multi-wave trails (backlog roadmap
excluded, manual-verification tasks left out of the counts):

| | Follow-ups | New work | Follow-up share |
|---|---|---|---|
| Wave 1 | 41 | 34 | 55% |
| Later waves | 64 | 179 | 26% |

Of the 41 in wave 1, 19 are classified as a predecessor of other work and 21 as
`core` or `optional`. 17 sit before new work that has a higher priority and no
recorded dependency on them. Typical reasons are "small and local" or "same
files"; one says the task is "not sitrep work" and "independent of every other
member".

## What to build

- A placement rule at both depths. A follow-up goes before new work only when its
  rationale names the later member it helps and how: it unblocks it, prevents
  rework, or makes its checks trustworthy. Being cheap, independent or in the same
  files is not enough by itself.
- Follow-ups that do not meet it go in a final side-work wave, or are left out
  with a reason where the depth allows exclusions.
- Priority counts among members that dependencies leave free to move. A
  follow-up's priority is treated as a default, not as evidence.
- The proposal shown for confirmation says how many follow-ups were moved to side
  work, so the user can object.
- A follow-up already in progress may stay early.

Until t2525_1 lands, "unverified" means "has a `followup_kind`". This task does not
wait for it. t2525_6 switches the rule to the verified state later.

## Points the plan must settle

- Refresh: whether existing trails are re-ordered or only new and changed members
  follow the rule. Proposed: only on request.
- Whether code can report placements that lack a named beneficiary, as evidence
  for the agent and the user rather than a refusal.
- `aitask-backlog-roadmap` ranks follow-ups on purpose and is out of scope.

## Acceptance

- Trails regenerated for `install-setup` and `sitrep-followups` no longer open with
  follow-ups whose rationale names no beneficiary.
- A follow-up that really unblocks later work still comes first.
- Goldens regenerated; `aidocs/implementation_trail_design.md` and the website
  trail page describe the rule.
