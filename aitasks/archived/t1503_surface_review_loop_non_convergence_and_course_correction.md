---
priority: high
effort: high
depends: [t1159_6, t1159_7]
issue_type: feature
status: Done
archived_reason: obsolete
labels: [shadow, aitask_monitormini, task_workflow, review_loop]
gates: [risk_evaluated]
anchor: 1159
created_at: 2026-08-13 10:00
updated_at: 2026-12-29 09:15
completed_at: 2026-12-29 09:15
boardcol: now
boardidx: 1094
archival_id: arc_ff9ad628bbc76dde
---

Make shadow review-loop **non-convergence visible and actionable**.

A from-scratch adversarial review at every round is **not** the problem and is
**not** in scope to change. The problem is that nothing tells the user the loop
has stopped converging, or why — so no course correction is ever triggered and
rounds accumulate indefinitely.

## Evidence (live sessions, 2026-08-12/13)

- `t1159_2` reached **round 13**; `t1496` reached **round 9** — both under a
  `gpt-5.6-sol high` shadow. The implementer model does not discriminate
  (t1159_2 is `claudecode/fable5`, t1496 is `claudecode/opus5`), so this is
  structural, not a model-capability mismatch.
- **Non-convergence is unmeasured.** `rounds_fired`
  (`.aitask-scripts/monitor/review_loop.py:99`) is a display counter only: never
  compared to anything, reset to 0 on every `arm()` (`:134`), consumed solely by
  the banner string (`minimonitor_app.py:2666`). Nothing anywhere records
  whether a round produced findings that the previous round did not.
- **No cross-round memory, and no vocabulary for "addressed".**
  `DISPOSITIONS = ("blocking", "follow-up", "informational")` and
  `_VERDICTS = ("CONFIRMED", "PLAUSIBLE", "REFUTED")`
  (`concern_parser.py:169-171`). `REFUTED` is the reviewer withdrawing its own
  candidate. The one durable per-task store
  (`.aitask-shadow/<task_id>/rejected.md`, `r` in the picker →
  `monitor_shared.py:2209`) records *"this concern is INVALID"*, not *"this was
  fixed"* — `aidocs/framework/shadow_agent.md:496`: "rejection is a judgement
  about the concern, not about which round raised it". `.aitask-shadow/` was
  **empty** across all 22 observed rounds.
- **The findings-cap drip-feeds a finite pool.** Active tier is `advanced`
  (`aitasks/metadata/profiles/fast.yaml:26` via `userconfig.yaml:4-6`
  `shadow: fast`) — cap ≤8, cutting from the `informational` end, never
  truncating `blocking` (`impl-review-angles.md:269-292`). The cap rule has no
  round-awareness, so items cut in round N resurface as apparently-new concerns
  in round N+1.
- **Many findings are genuinely real, which is the point.** Round 12 on t1159_2
  reported a regression *introduced by round 11's own fix* ("moving the
  DELIVERING branch ahead of the modal pause fixes FIRED re-arming but breaks
  the modal contract"). By round 13 the reviewer had moved to repo hygiene (a
  stray 24 MB `importlib.util` file), plan-conformance (fixture file layout) and
  a pre-existing t1395 flake — all still labelled `blocking`. That trajectory
  — real defects, then fix-induced regressions, then scope expansion — is
  exactly the signal this task must surface.

## Scope

**1. Convergence telemetry — measurement, not suppression.**
Per round, record enough to answer "did this round produce findings the previous
rounds did not?". Keyed on the existing `BlockMeta(round, reviewed_at)` pair
(`concern_parser.py:216-227`). The natural substrate is a sibling of the
rejection store under `.aitask-shadow/<task_id>/` — reuse
`aitask_shadow_rejected.sh`'s proven design (monotonic never-reused ids inside
the file, `lib/registry_lock.sh` mutex, `ait_atomic_render`, git-ignored).
**Nothing here filters what the reviewer emits.**

**2. A visible non-convergence signal.**
When N consecutive rounds (default ~4-5, configurable) each still yield new
findings, say so where the user already looks — the minimonitor loop banner
and/or the concern picker. The signal must state *what* is not converging (e.g.
"round 6: 4 new blocking findings, 3rd consecutive round with new blockers"),
not merely that a threshold tripped. Non-convergence must never silently
disarm the loop.

**3. A shadow "convergence review" sub-procedure.**
A new sub-procedure in `.claude/skills/aitask-shadow/`, invocable by the user
and offered by the signal in (2), that asks the shadow to step back from
defect-hunting and judge the *trajectory*: are we over-engineering this
problem, and why? It should reason over the round history and the plan, and
recommend one of the three outcomes below with justification. It is advisory
only, like every other shadow surface.

**4. Three structured course-correction outcomes, wired to existing machinery.**
   - **(a) Accept a compromise** — deliberately limit edge-case handling now and
     spawn a follow-up task for further adversarial review. Existing seam:
     `followup_kind: review_finding` (`.aitask-scripts/lib/followup_kinds.py:36`),
     and t1159_3's per-concern spin-off triage arm.
   - **(b) Change design direction** — the current design is the defect source.
     (t1159_2 is the live example: 4 states where the plan pinned 3, 8 `tick()`
     inputs where the plan pinned 7, ~370k (input, state) configurations,
     9 return points, 7 writers of `self.streak`, and correctness encoded
     positionally — the modal rule written three times with three different
     answers depending on branch dispatch order.)
   - **(c) Accept the expanded scope, and price it** — re-evaluate
     `risk_code_health` **upward** through the existing producer
     (`.claude/skills/task-workflow/risk-evaluation.md:105`, `### Code-health
     risk: <high|medium|low>`, verified by `aitask_gate_risk.sh`) and create a
     post-implementation refactor task (`followup_kind: risk_mitigation`).
     t1159_2 currently carries `risk_code_health: medium`, which 13 rounds of
     evidence show to be understated — the concrete motivating case.

## Explicit non-goals

- Do **not** suppress, dedup, or filter what the reviewer emits.
- Do **not** stop the from-scratch review or add a baseline/delta-only mode.
- Do **not** add a silent round cap that ends the loop without the user.
- Do **not** change the configured review tier as part of this task.

## Coordination — sequenced after the rest of t1159 (2026-08-13)

`depends: [t1159_6, t1159_7]` is deliberate, not incidental. t1159_2 landed
(`afd1c5b2f`) leaving this task technically unblocked, but three of the four
remaining t1159 children own surfaces this task must **reuse rather than
duplicate**. `t1159_3` and `t1159_4` are covered transitively (`_6` → `_5` →
`_4` → `_3`).

- **t1159_7 (refactor) owns the telemetry hook site.** It is chartered to
  disentangle `_service_review_loop` — the same method convergence telemetry
  attaches to — and proposes promoting the evidence plumbing into a pure
  `EvidenceChannel`/`ObservationLog`. Feed round outcomes through whatever seam
  `_7` settles on; do not add a parallel accumulator to the service body. `_7`
  must keep ~88 existing tests green *unmodified*, so landing telemetry first
  would enlarge the surface it has to preserve.
- **t1159_6 (concern status line) owns the signal surface.** It adds the
  always-on minimonitor line carrying the round and a staleness glyph from
  `parse_block_meta`. The non-convergence indicator of scope item (2) is a
  **field on that line**, not a fourth widget — `_6` already has to decide
  whether its line subsumes the transient `#mini-shadow-stale` banner, and
  `t1159_2` added `#mini-loop-status` beside it.
- **t1159_3 (spin-off triage arm) owns outcome (a).** Its picker arm already
  creates drafts with `--followup-of <task_id> --followup-kind review_finding`
  and then calls `aitask_shadow_rejected.sh add … --producer spinoff` for loop
  hygiene. Outcome (a) must call that seam, not reimplement it.

Note that **t1159_7 is itself an instance of outcome (c)** — after seven review
rounds on t1159_2 the user accepted the expanded scope and spawned a
post-implementation refactor task by hand. That is the behaviour this task
automates, and it is the reference case for the outcome's wording.

## Notes

- Recursion worth naming: the task blocked by the non-converging loop
  (`t1159_2`) *is* the loop. Verification must not depend on that task settling.
- Accepted cost of this sequencing: the remaining t1159 children — including
  `_7`, itself a high-churn refactor — run **without** the gauge this task
  builds.
- Related but **out of scope**, worth its own task: consuming repos cannot
  receive the t1493 recheck routing at all. `thinking_backend` and
  `thinking_app` are byte-identical to tag `v0.31.0`; this repo's main is 49
  commits ahead; `.aitask-scripts/VERSION` tracks the released tag rather than
  tree content, and `aitask_upgrade.sh:126-129` short-circuits on string
  equality. There is no content-level staleness detection anywhere. Their
  shadows answer rechecks in prose with no concern block, so their pickers
  re-offer the first round's concerns indefinitely — the same felt symptom from
  a different cause.

## Closed as obsolete (2026-12-29)

The user reported that endless review rounds are much less of a problem now, and
confirmed closing this task after a check of what covers it:

- From round 2, every review ends with `on track` / `drifting` / `getting over-built`
  and what to undo (t1734).
- `>ct` proposes cheaper fixes, judges the set as a whole and says when more review is
  no longer worth it (t2527). The armed loop sends it by itself (t2651).
- `t` in the concern picker spins a concern off into its own task (t1159_3).

Given up: a mechanical count of rounds that still bring new findings, with a warning in
minimonitor, and raising a task's `risk_code_health` automatically.

Rounds seen in the saved snapshots of tasks not yet archived: at most 9 (2026-12-13);
after `>ct` landed (2026-12-15) at most 6, with 5 still common.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t1734** id=2026-09-08T09:28:54Z.022b81c6b0ca30621e105350 from=t1734 from_verified=yes at=2026-09-08T09:28:54Z base=c8aa1124ea15f0e8c5a81328f15fe50a9bea8b1f base_branch=main dirty=yes host=omg16
>
> | t1734 landed the shadow-side narrative course-correction signal that sits beside your mechanical one. From round 2 on, every shadow review producer opens with a "Where this is heading" preamble whose bottom line is one of `on track` / `drifting` / `getting over-built`, decided by a fixed rule from the impact vector (any change `not worth it`, any `nobody asked` change of noticeable size, or a goal that grew ⇒ over-built), plus an "I'd undo …" list. Spec: `.claude/skills/aitask-shadow/round-preamble.md`; doc: `aidocs/framework/shadow_agent.md` → "Where this is heading". Two things touch your evidence section: (1) the per-task store `.aitask-shadow/<task_id>/` now also holds round-keyed snapshots (`plan_r<N>.md` / `diff_r<N>.md`, verbs `snapshot` / `snapshots` on `aitask_shadow_rejected.sh`) — the "one durable per-task store records only INVALID" claim is now narrower than the store; (2) the preamble is prose-only and pre-block — `rounds_fired`, `review_loop.py` and the parser are untouched, so nothing here measures convergence; if you want the bottom line as a machine input, it would need its own emit shape. Adjacent, not folded.

> **✉ note:t2651** id=2026-12-28T17:00:38Z.694793f64fde6cf396c035af from=t2651 from_verified=yes at=2026-12-28T17:00:38Z base=4c9d14fd7234bdbb1f344fb00d6a05e507064bdf base_branch=main dirty=yes host=omg16
>
> | t2651 landed (commit 4c9d14fd7): the armed auto-recheck loop now also types `>ct` into the shadow after a costly review, so two kinds of block can follow one review. Advisory context for measuring non-convergence, as of that commit.
> | 
> | - A triage is not a round. It does not raise `rounds_fired` or enter FIRED.
> | - A triage block repeats the round header (round and time) of the review it triages. Counting it as a new round, or comparing its concerns with that review's, would look like a round in which every finding repeats. `concern_parser.is_triage_block(text)` recognises one by its label.
> | - A triage block can carry cheaper alternatives, so its texts may differ from the review's although the concerns are the same.
> | - Records in the loop's event log now carry `delivery` (`recheck` or `triage`) on holds and disarms. Successful sends are still not logged.
