---
Task: t2525_8_trail_wave_rule_for_unverified_followups.md
Parent Task: aitasks/t2525_sitrep_followup_priority_assessment.md
Sibling Tasks: aitasks/t2525/t2525_1_priority_reasoning_record.md, aitasks/t2525/t2525_2_harvest_assessment_and_question_walkthrough.md, aitasks/t2525/t2525_3_standing_priority_preferences.md, aitasks/t2525/t2525_4_on_request_assessment_and_backlog_sweeps.md, aitasks/t2525/t2525_5_standalone_aitask_priority_skill.md, aitasks/t2525/t2525_6_verified_priority_in_ls_pick_board.md, aitasks/t2525/t2525_7_verified_priority_filter_in_stats.md, aitasks/t2525/t2525_9_aitask_priority_trail_mode.md
Base branch: main
Output branch: main
plan_verified: []
---

# Trail wave rule for unverified follow-ups (t2525_8)

## Context

`/aitask-trail` orders waves by hard dependencies only. Nothing tells the agent
how a follow-up or a priority should count, so auto-created follow-ups fill early
waves because they are "small and local". Example: all 11 tasks in wave 1 of
`trail-install-setup` are follow-ups, ahead of the two real prerequisites in
wave 3 (t2328, t2325).

Outcome: better scheduling judgment. A follow-up goes before new work only for a
concrete reason, the rest go to a final side-work wave, and refresh applies this to
the whole trail with live priorities.

Parent: `aitasks/t2525_*.md`. No sibling has landed yet. t2525_6 depends on this
task and later switches the rule to the verified state.

## Approach

Skill instructions only: no Python, no new command, no schema change.

**Open points of the task, settled:**

1. **Remembering a placement the user chose.** One line in the entry's existing
   `caveats` list: `Placed by user (<date>): <what they asked for>`. It is already
   valid at both depths and already shown in the board's detail view. Refresh copies
   the line verbatim and keeps the placement until the user changes it or a hard
   dependency contradicts it.
2. **Code that reports missing beneficiaries.** Not built. It could show that a reason
   was given, not that it is a good one. Reconsider only if real trails show failures
   that the instructions cannot fix.

**Priority changes, until t2525_6.** On refresh, a follow-up whose live priority
differs from its stored `snapshot.priority` gets the caveat
`Priority changed (<date>): <old> -> <new>`, and its level then counts like that of
new work. The line is needed because the next refresh sees equal levels and would
demote the task again. t2525_6 replaces this with the verified state.

A change is recorded only when **both** levels are one of the five valid ones. A
missing stored priority, or a `MEMBER:` value of `unknown` or `invalid`, is not
evidence of a change: no caveat is written, the follow-up's level stays a default, and
a valid live level simply becomes the stored one for next time.

## The instructions to add

One new section, "Wave placement", used by create and refresh at both depths. The task
ids below explain the rule to the plan's reader; the shipped text uses generic ids,
because the skill is installed in other projects.

- **Order of authority:** hard dependencies, then the user's placements, then the
  reasoning below.
- **Parent completion is part of a hard dependency.** A parent lands only after its
  remaining children, so a member that depends on a parent also waits for every
  unfinished child of it. The gatherer prints no line for this link. Recognize it by id
  (`N_M` is a child of `N`), then look for members whose `depends` lists `N`, following
  further parents and dependents the same way. If the chain reaches later new work, the
  child is a real prerequisite: it and its parent go before that work, and its rationale
  names the chain. Example: `t2520_3` is the last child of `t2520`, and `t2529` to
  `t2534` depend on `t2520`, so `t2520_3` unblocks all of them.
- **The question to ask of each early follow-up:** "If this waited until after the
  new work, what would go wrong, and for which member?" It goes earlier only when the
  answer is concrete: it unblocks that member, prevents rework in it, or makes its
  checks trustworthy.
- **Write the answer in the entry's `rationale`:** name the later member and the
  effect. Reasons that are not enough: small, independent, same files or area,
  "cheapest done together", or that it lets its own parent close when no later work
  waits for that parent (`t2211_7` and `t2211`).
- **One sentence for a whole wave is not enough.** A wave's `why_now` may claim that all
  its members avoid rework; check that claim for each follow-up in it.
- **Examples** taken from the real trails:
  - Weak: "Ordering bug between a setup question and its commit; small and local to
    setup."
  - The shape of a strong one: "t<A> moves this code; if the fix lands later it must
    be redone against the moved code." It must be true of the task: read the task file
    before claiming it.
- **Do not stretch a reason to fit.** If none is convincing, the follow-up goes to one
  final side-work wave, classified `optional` or `core`. At `--deep` it may be an
  exclusion with a reason instead.
- **Follow-ups that may stay early without this:** already `Implementing`, placed by
  the user, or with a recorded priority change.
- **Priority:** among members that dependencies leave free, higher goes earlier. A
  follow-up's level is a creation default, not evidence. A lower-priority member goes
  first only for the same kind of concrete reason. Waves stay coherent units; this does
  not mean one wave per level.
- **Out of scope:** a trail made by `aitask-backlog-roadmap` keeps its order.

## Implementation steps

1. **`SKILL.md.j2`**: add the section above and connect it at these points:
   - **2c**, in the part both depths run: form waves by "Wave placement".
   - **2d**: the proposal and the confirmation question say how many follow-ups went to
     side work and which stay early, with each one's reason. An objection under "Revise
     the analysis" is recorded as a `Placed by user` caveat.
   - **3.2**: on `CURRENT`, say that "Refresh anyway" also re-checks wave order and
     changed priorities. The rule alone never makes a trail stale.
   - **3.3, placement**: re-check every member not landed or in progress, drift reason
     or not, using live `MEMBER:` priorities for new work and follow-ups alike.
   - **3.3, text**: narrow "carry over unchanged" to text the re-check does not affect.
     Where the reasoning for a placement changes, rewrite the text that states it, also
     for entries without drift: the entry's `rationale` (and `why_order_matters`), the
     `purpose` / `why_now` / `consequence_of_delay` of the waves it left and joined, and
     the document's `overview` and `recommendation_summary`. This includes a follow-up
     that stays early on an inadequate old reason, such as t2237's "small and local to
     setup": it gets a concrete reason or it moves. All other text stays as it is.
   - **3.4**: the summary and the confirmation question both say how many follow-ups this
     refresh moves to side work, zero included. The summary lists each move with its
     reason, the old and new level where both are valid and differ, the follow-ups that
     stay early with their reasons, and the placements kept for the user. A declined move
     becomes a `Placed by user` caveat.
   - **Authoring rules**: the two caveat forms, copied verbatim on refresh.
2. **Regenerate the three goldens** in the same commit and review the diff.
3. **`tests/test_trail_skill_contract.sh`**: a few pins only: the section exists and is
   used by 2c and 3.3, a rationale must name the later member, the parent-completion
   chain counts as a dependency, refresh re-checks members without a drift reason and
   rewrites a changed rationale, a priority change needs two valid levels, both
   confirmations state the side-work count, and both caveat forms are carried over.
4. **Docs, current state only**: `aidocs/implementation_trail_design.md` (§7 rule, §8.3
   whole-trail re-check, §13 decision including why there is no checker) and the two
   website trail pages.

### Post-phase (risk mitigations)

1. [live_trail_trial] Try the changed skill on real input, before review, and judge the
   scheduling rather than the wording.
   - Run the refresh flow for `art:trail-install-setup` and `art:trail-sitrep-followups`
     up to the skill's own confirmation. A new version is written only if the user
     confirms it there.
   - For every follow-up left early, open its task file and the member it names, and
     check that the claimed effect is real. For every follow-up moved to side work,
     check that nothing later needed it.
   - Expected: neither trail opens with an unjustified follow-up, and `install-setup`
     proposes moves for members with no drift reason.
   - **Parent chain:** in `sitrep-followups`, `t2520_3` and `t2520` stay ahead of
     `t2529` to `t2534`, with the chain named in the rationale. As the contrast, `t2211_7`
     only lets `t2211` close, so it needs another reason to stay in wave 1. If these
     tasks have landed by then, rebuild the same shape in the scratch project.
   - **Text:** no moved or kept entry still carries an inadequate old rationale, no wave
     or overview text describes the old order, and unrelated text is unchanged (compare
     the draft with the loaded version).
   - **Count:** the side-work move count appears in both the refresh summary and the
     confirmation question, and matches the moves listed.
   - On a scratch project outside the repository, raise one member's priority and lower
     another's, then refresh twice. Expected: an earlier and a later wave, dependencies
     respected, and the second refresh does not undo the first. Include a follow-up with
     no stored priority and a live `high`: it must get no priority caveat and stay in
     side work.
   - Also decline one move there and refresh again: it must not be proposed again.
   - Refine the instructions from what goes wrong, regenerate the goldens and repeat.
     Record the before and after orders and the failures in the Final Implementation
     Notes. Those failures are the evidence for or against a checker later.

## Files to change

- `.claude/skills/aitask-trail/SKILL.md.j2`
- `tests/golden/skills/aitask-trail/SKILL-default-claude.md`
- `tests/golden/skills/aitask-trail/SKILL-fast-claude.md`
- `tests/golden/skills/aitask-trail/SKILL-remote-claude.md`
- `tests/test_trail_skill_contract.sh`
- `aidocs/implementation_trail_design.md`
- `website/content/docs/skills/aitask-trail.md`
- `website/content/docs/workflows/implementation-trails.md`

## Known limits

- A follow-up whose level was corrected before a trail is first created is still
  treated as a default, as the task accepts. The user can object at the confirmation.
- `ait trail next` shows side work as blocked until every `hard_prerequisite` in an
  earlier wave lands. This is existing behaviour and is not changed here.
- After landing, send notes to t2525_6 (replace the priority caveat and the
  `followup_kind` test) and t1647_4 (a trail merge must keep both caveat forms).

## Verification

```bash
bash tests/test_trail_skill_contract.sh
bash tests/test_skill_render_aitask_trail.sh
./.aitask-scripts/aitask_skill_verify.sh
(cd website && python3 check_links.py --build)
```

The live trials above are the main acceptance check. Any trail drafted in them must
also pass `aitask_trail_depth.sh validate`.

Cleanup, archival and merge follow **Step 9 (Post-Implementation)**.

## Risk

### Code-health risk: low
None identified.

### Goal-achievement risk: medium
- The rule is prose an agent follows: it could be ignored, or met with a weak reason that sounds concrete. · severity: medium · → mitigation: inline post-phase live_trail_trial

### Planned mitigations
- timing: post-phase | name: live_trail_trial | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: the rule is prose and may be ignored or met with a weak reason | desc: Run the changed refresh on two real trails and a scratch project, judge the resulting order against the task files, and refine the instructions

## Post-Review Changes

### Change Request 1 (2026-12-24 17:02)
- **Requested by user:** four concerns, all verified as valid: (1) the rule sent a
  member without `followup_kind` that only verifies finished work (such as t729) to side
  work whatever its priority; (2) the last wording changes were not covered by a trial,
  and `sitrep-followups` had run only on the first wording; (3) an ended user placement
  was still copied on refresh and could come back; (4) the how-to page required every
  early follow-up to name a task it helps, ignoring the exceptions.
- **Changes made:** (1) the demotion by kind of work is gone; every member that is not a
  follow-up is placed by dependencies, priority and, at equal priority, contribution.
  (3) the caveat of a placement that has ended is removed and the summary says why.
  (4) the how-to says "usually the later task it helps" and links the rules.
  (2) trials repeated, see the Final Implementation Notes. They led to two more edits: the "Enough" example no
  longer resembles a rare case, and the text says when a member that is not a follow-up
  may share the side-work wave.
- **Files affected:** `SKILL.md.j2`, its three goldens,
  `tests/test_trail_skill_contract.sh`, `aidocs/implementation_trail_design.md`, both
  website trail pages.
- **Concern resolutions:** (4) fixed in `workflows/implementation-trails.md`; the ended
  placement is also described in `skills/aitask-trail.md`.

## Final Implementation Notes
- **Actual work done:** a "Wave placement" section in `/aitask-trail`, used by create and
  refresh at both depths, and connected to the proposal, the refresh re-check and both
  confirmation questions. Goldens, contract pins, the design doc and two website pages
  updated. No Python, command or schema change.
- **Live trials (`live_trail_trial`):** each run was a fresh agent that saw only the
  rendered skill, never this plan. No version of a real trail was written.

  | Run | Wording | Result |
  |---|---|---|
  | `install-setup` 1 | first | 4 follow-ups early (t2205, t1620, t1478, t1387), 13 to side work; before: 11 follow-ups filled wave 1 ahead of t2328 and t2325 |
  | `install-setup` 2 | second | t2328 leads; 3 early (t2205, t1385, t1387), 14 of 17 in side work |
  | `install-setup` 3 | third | t2328 leads; 1 early (t2205), 16 of 17 in side work |
  | `install-setup` 4 | final | t2328, t2325 lead; 17 of 17 in side work |
  | `sitrep-followups` 1 | first | t2520_3 and t2520 before t2529 to t2534; t2211_7 just before t2590 |
  | `sitrep-followups` 2 | third | same chain; t2211_7 in side work, 18 of 24 there |
  | `sitrep-followups` 3 | final | same as run 2 |
  | scratch, 5 runs | first to third | raised and lowered priority moved tasks; missing stored priority got no caveat; declined move kept and not proposed again; new trail put 4 of 4 follow-ups in side work; a raised verification task without a kind moved to wave 1; a placement ended by a new dependency lost its caveat and did not return when the dependency was removed |

  A script checked both final drafts against the live `depends` lists and parent/child
  links: no member sits before one it needs (2 and 39 links).
- **Failures the trials found, all fixed in the text:** the first "Enough" example ("a
  later task moves this code") kept most of the old wave 1; a reason that held only in an
  optional case (t1385, PyPy); no statement of how early "early" is; `unknown` in the
  `followup_kind` field could be read as a follow-up; no order inside side work.
- **Evidence for or against a checker:** every failure was one of judgment. A check that a
  rationale names a later task would have passed all of them, t1385 included.
- **Known variation:** borderline follow-ups (t2205, t1387, t2211_7) changed place between
  wordings. The confirmation lists each reason, so the user can object.
- **Deviations from plan:** the strong example in the plan was replaced, see above. Added:
  the caveat of an ended placement is removed; equal priority is decided by contribution.
- **Files added during implementation:** None
- **Issues encountered:** the skill verifier takes minutes when other sessions load the machine.
- **Key decisions:** user decisions live in entry `caveats`; the final wording was fixed
  before the last two previews and has not changed since.
- **Documentation review:** `website/content/docs/skills/aitask-trail.md`: level ok, prose 1
  finding (older text: em dashes, one inflated phrase; left as it is, outside this task),
  reader not run (advanced page), claims ok. `website/content/docs/workflows/implementation-trails.md`:
  level ok, prose ok, reader not run (advanced page), claims ok.
- **Upstream defects identified:**
  - `tests/test_trail_command.sh` (section "ait route") — expects `trail` to be the last entry of the update-check skip list in `ait`, so it fails since c495e8bc8 (t2554_3) appended `claims|who-edits`
  - `.claude/skills/aitask-trail/SKILL.md.j2` (Step 3.3 and 3.5) — Step 3.3 records a `premise_invalidated` entry in `freshness.drift_reasons`, but Step 3.5 writes `state: "current"`, for which the schema describes that list as empty, so the fact has nowhere to go
- **Notes for sibling tasks:** t2525_6 replaces the `Priority changed` caveat and the
  `followup_kind` test with the verified state; both are in the skill's "Wave placement"
  section. t2525_9 must not use wave position as evidence of priority. Judge changes to
  that section by running fresh agents on real trails, and expect examples to steer more
  than rules do.
