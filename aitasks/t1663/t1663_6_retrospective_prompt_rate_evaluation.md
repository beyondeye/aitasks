---
priority: low
effort: low
depends: [t1663_5]
issue_type: chore
status: Ready
labels: [task-workflow, verification]
gates: [risk_evaluated]
anchor: 1538
created_at: 2026-09-01 15:20
updated_at: 2026-09-02 10:05
---

Retrospective evaluation of the premise-staleness rollout: measure real prompt behavior and decide the deferred dispositions.

## Context

Sixth and final child of t1663 (depends on all siblings via the sequential chain). The tree committed to stored-baseline-only v1 under partial information (the 2026-09-01 no-go measurement in `aidocs/framework/task_premise_staleness.md`); this child collects the post-rollout data and turns each deferred item into an evidence-based call — filing standalone follow-up tasks ONLY if the data justifies them (audit-only outcome is a valid deliverable).

## What to measure (after the mechanism has been live long enough that seeded tasks have been picked — suggest ≥4 weeks or ≥20 seeded-task picks, whichever first)

- How many tasks carry `premise_baseline`; how many picks hit `ASK_STALE` vs `FRESH` vs `SKIP` (the Check 6 outcomes; if no telemetry exists, sample by re-running `aitask_premise_stale.sh check` over the seeded population and inspect gate-ledger/board history for prompt outcomes).
- Evidence actionability on seeded tasks (re-run the record's 5-sample stride audit over the seeded ASK_STALE pool, same pre-registered bar: ≤10 named drift sources).
- Any user-reported noise or ignored-prompt behavior.
- **Tier-B reachability (a measured input added by t1673).** Split the seeded population by trigger: how many tasks were seeded via `--file-ref` (Tier A) vs `--verifies` (Tier B), and of the `--verifies`-seeded ones, how many are `issue_type: manual_verification` and therefore routed away by task-workflow Step 3 Check 3 before the premise check ever runs. t1673 established that no in-framework *creation* caller currently produces a non-manual-verification `--verifies` task, so Tier B may ship live-by-contract but unexercised. If the Tier-A-only population is near-empty, the mechanism's organic coverage is the finding, not a side note.

## Dispositions this child owns (from the record's Deferred list)

- Computed origin-landing baseline behind a profile key: promote / keep deferred / drop, based on whether seeded-task evidence quality holds.
- `ait ls -v` staleness marker + board card badge: file the read-surface follow-up only if prompt-time-only visibility proved insufficient (precedent: the `plan_approved_at` visibility contract — verbose-only marker + filter flags).
- **Persisted exact-origin field for `--followup-of`** (added by t1673): the only way to make Tier B reachable for ordinary follow-ups without overturning `followup_origin.py`'s rule 1. Shape is the t1468_1 / t1468_2 field-foundation + creation-seams pair. Promote to a standalone task only if the seeded population shows the mechanism is worth extending.
- **Seeding on post-creation scope acquisition** (added by t1673): `aitask_update.sh --file-ref` / `--verifies` and `aitask_fold_mark.sh`'s unions can give an existing task a resolvable scope with no baseline, which reads `SKIP` forever. Decide whether to close that gap, and if so how "since when" is established honestly.
- Update `aidocs/framework/task_premise_staleness.md` with the measured outcomes (dated), keeping the record the single source of truth.

## Verification

- The record's Deferred section carries a dated disposition per item; any spawned follow-ups are linked from it and carry explicit dependencies.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2433** id=2026-12-06T10:33:21Z.8b2ccdc1dc10f13b404925b9 from=t2433 at=2026-12-06T10:33:21Z base=96a89faacd2128e32a5b67a2b0b4cdc3c7272ba1 base_branch=main dirty=yes host=omg16
>
> | t2433 (cross-repo premise baseline) takes up one of the dispositions this retrospective owns: "Topic-quality origins, cross-repo scopes — refuse-to-claim in v1; revisit only with a concrete consumer and evidence" in aidocs/framework/task_premise_staleness.md ("Deferred, each with its disposition").
> | 
> | It claims to meet both conditions for the **cross-repo scope** half only:
> | - Consumer: the aitasks_go monitor port tasks (t16, t18 and t47 trees). They are written against this repo's `.aitask-scripts/monitor/*.py` and carry no baseline, so Check 7 returns SKIP for them.
> | - Evidence (measured 2026-12-06): since those tasks were written, their cited Python files had 44 commits (t16_2, t18_1), 39 (t16) and 31 (t47_4, while it was Implementing). Drift reports were sent to each task's Inbox.
> | 
> | t2433 plans a separate field (working name `foreign_file_references:`) with a per-project baseline, leaving `file_references:` and its ~13 readers unchanged. It will rewrite the Deferred bullet to record the decision.
> | 
> | The **topic-quality origins** half is untouched. Its measured disjointness (21 of 37 differing, t1497 overlap 0) still stands. When this retrospective runs, treat cross-repo scopes as decided by t2433 (or by its outcome if it is abandoned), not as an open deferral.
