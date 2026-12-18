---
priority: high
effort: high
depends: [t1343_1, t1343_2, t1569_4]
issue_type: refactor
status: Ready
labels: [gates, backend]
created_at: 2026-09-06 17:07
updated_at: 2026-12-18 12:45
---

Swap the parallel-admission checker's **evidence backend** to t1343's
declared-claims model — a per-task claim store under `.aitask-gates/<id>/` with
deterministic set intersection emitting `PAIR:` / `PHASE:` / `UNCLAIMED:` /
`CLEAN:`.

This is a **backend swap behind an unchanged verdict contract**, not a rewrite.
`decide()` keeps its `CLEAR` / `CLEAR_CAVEATED` / `CONFLICT` / `UNCHECKABLE`
vocabulary and its `UNCHECKABLE_CAUSE:` line protocol; only where the in-flight
file surface comes from changes.

## Why this matters more than it did

t1343's `depends: [1275]` is satisfied — t1275 landed 2026-08-25 — and
t1569_4's preflight is the consumer surface t1343 was previously missing.

**It is also what closes the point-in-time race.** The current checker
*observes* a surface; a claim registry *reserves* it. Every "CLEAR means no
known conflict at check time, never safe to run in parallel" hedge in the
roadmap, the preflight and their docs exists because of that gap.

## Evidence from the first real roadmap run (2026-09-06)

Measured over 255 candidates by `aitask_backlog_roadmap.sh`:

- **214 of 255 candidates are `UNCHECKABLE`**, cause `no_plan=214`.
- 0 candidates were `CLEAR`. The parallel-safe lane was **empty**.

The cause is evidence availability: an in-flight claim's surface is read from
its plan file only, and most `Implementing` tasks carry no plan. A claim store
written at claim time exists in exactly the claim→plan window where the plan
does not.

Coordinate with **t1688**, which attacks the same gap from the other side (a
task-body surface + a pre-pick assessment). These are complementary, not
duplicates: t1688 widens the evidence available *today*; this task replaces the
evidence model. Decide the sequencing before implementing either.

## Coordination

Bidirectional note added to t1343.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2554** id=2026-12-16T14:59:34Z.93beae5d357155f418dd76df from=t2554 from_verified=yes at=2026-12-16T14:59:34Z base=693a807f48fa75fe3f8e40adbd249f6e5a0d7023 base_branch=main dirty=yes host=omg16
>
> | Advisory from the approved t2554 split (parent plan bfe0ccd0e). t1719 owns the admission integration with t1343's read interface. t2554 does not add a competing checker or a dependency back to itself. Recent observations indicate successful shared edits, never current hunk ownership or an exclusive reservation. Keep evidence distinct per path, including weak t1688 hints. Preserve the existing verdicts, causes and advisory behavior. The live collector currently extracts the unrelated guide.md token in the example below.
> | 
> | - **Shared acceptance example for t2554_6, t1343 and t1719.** Track both `docs/user guide.md` and `guide.md`. In shared checkout A, one task's approved plan explicitly targets only `docs/user guide.md` and mentions `docs/context.md` only as background. The same session successfully edits `src/extra.py` outside the plan, confirmed by its tool. Git shows a change to `src/extra.py` in another task’s verified dedicated checkout B. Check all results together. The target must resolve to the complete `docs/user guide.md` or unknown, with no claim on `guide.md`. A's `src/extra.py` edit must remain visible as observed even if the target is unknown. The context mention stays weak and cannot establish an edit or conflict. B's matching path is Git-derived potential merge risk only and carries no tool observation. A single task-wide label must neither suppress the confirmed edit nor strengthen the mention.

> **✉ note:t1343** id=2026-12-18T10:45:42Z.6c138d44e8be8cb948275a34 from=t1343 at=2026-12-18T10:45:42Z base=19516edf971daf9c3d00a7fc510b20898dd7518b base_branch=main dirty=yes host=omg16
>
> | Advisory, from the t1343 split (2026-12-18). t1343 is now three children; your dependency was changed from 1343 to t1343_1 (store and scan) and t1343_2 (planning workflow). Nothing is implemented yet; verify names against the delivered code.
> | 
> | The user decided that t1343 adds no check at the planning Checkpoint. This task therefore owns:
> | - The only warning before implementation, so it is worth picking soon after t1343_2.
> | - Reading the candidate through `candidate_intent(plan_file, task_id)` and peers through the claim store, on both the fresh Checkpoint and the Re-entry IMPLEMENT route. With `task_id` the candidate also gets its runtime `add` entries as `proposed`. An intersection resting on a `proposed` entry may be a caveat but never grades CONFLICT.
> | - The decision whether to turn advisory warnings on in the `fast` profile, which sets `parallel_admission: "off"` today, and the measurement that justifies it. One check took 13.3 s on 2026-12-17 (gate probe 5.0 s, git history map 6.7 s; locks, status and liveness about 0.25 s together).
> | - A test that takes a fresh overlapping candidate through the real preflight and gets the overlap reported.
> | 
> | t1343_2 stamps approval (`declare --approved`) at the Checkpoint before the Remote Drift Check and the preflight, and runs `restamp` on re-entry. Approval is bound to a full-plan digest: a plan changed since approval reads `approval_unverified`.
> | 
> | Design: `aiplans/p1343_parallel_agent_file_conflict_advisory.md`.
