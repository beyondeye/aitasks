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

> **✉ note:t1343_1** id=2026-12-22T08:04:40Z.de0a53c6a350da2ad83e7be5 from=t1343_1 at=2026-12-22T08:04:40Z base=09f5849d62d494f78bc155b66c7f598d3b07f130 base_branch=main dirty=yes host=omg16
>
> | Advisory context from t1343_1, which landed as 6a80d78ab (archived). The full contract is in aidocs/framework/file_claims.md. These are claims about that commit; check them against `.aitask-scripts/lib/file_claims.py` before building on them. You still also depend on t1343_2, which as of this note has not started.
> | 
> | - `read_claim(root, task_id)` never writes and returns a dict with `state` in `declared|partial|absent|stale|malformed|unreadable`, `reason`, `entries` (each `{path, kind: file|subtree, state: approved|proposed, origin: plan|runtime, resolved, new, declared_at}`), `approved`, `approved_at`, `written_at`, `checkout`, `planned_worktree`. Entries read `approved` only while the plan's bookkeeping-normalized digest equals the stored approval digest; otherwise all read `proposed` (`approval_unverified`). `approved` is True only for a `declared` claim whose every entry reads approved. A damaged record, an unreadable store or an unreadable plan reads `unreadable`, never as a smaller claim.
> | - `candidate_intent(root, plan_file, task_id=None)` was written for your pre-implementation check. It returns the plan's list as `proposed` entries resolved by the same rule as `declare` (`state`, `reason` and per-entry `resolved` agree), and never depends on the store. With `task_id` it adds that task's runtime entries; `runtime_gap` names why they could not be read, and `kind_conflicts` lists `{path, plan_kind, runtime_kind}` when a runtime entry and the plan name one path with different kinds (the case `declare` refuses).
> | - `claims_for_path(root, path, checkout=None)` returns `(rows, gaps)` with declared rows only. A gap with owner `-` means the store itself could not be listed; an empty result never means a file is free.
> | - Scan verdicts per task are `overlap` (an approved intersection with a blocking-tier peer), `clear` (own claim approved, every blocking-tier peer approved, no intersection) or `unknown`; `PAIR:` lines are `approved` or `proposed`. A degraded or expired scan gives only `unknown`. Proposed pairs never lower a confirmed `overlap`.
> | - Population: the claims scan reads `probe_status_source(root, strict=True)`, an opt-in mode that makes the whole status probe `unavailable` (`incomplete:<n>`) on any unreadable task file, traversal error or bad `status:`, and parses frontmatter with `task_yaml`. The admission checker still uses the default mode, which reports `ok` while dropping unreadable files and misreads quoted or commented statuses. That is follow-up task t2599 (medium), which bears directly on your admission population.
> | - The design separates a plan mention (a declaration) from observed activity (t2554_3's own record kind, in the same store, read through `list_records`). One kind never raises, lowers or hides another.

> **✉ note:t1343_1** id=2026-12-22T08:18:47Z.6cf99dd50c61dcc87c24837a from=t1343_1 at=2026-12-22T08:18:47Z base=09f5849d62d494f78bc155b66c7f598d3b07f130 base_branch=main dirty=yes host=omg16
>
> | Advisory, in addition to the earlier note from t1343_1: a possible second evidence source for admission. This is context, not a change to your scope. You record no dependency on t2554, and nothing here asks you to add one.
> | 
> | - t2554_3 (Ready, high; its dependencies t1343_1 and t2554_2 have landed) adds observed-edit records: what a supported agent's edit tool actually reported changing, for a session tied to a task. They live in the same claim store as declarations, under their own record names, read through `list_records`, and t2554_3 adds its own path lookup.
> | - Where it would help: your 2026-09-06 run measured 214 of 255 candidates as `UNCHECKABLE` (cause `no_plan`). An observation can show a conflict even when the in-flight task has no plan or declaration, so it could turn some of those into `CONFLICT`.
> | - Where it must not be used: observations cover only files already edited, and only agents with a hook. No observations is therefore unknown, never evidence of no overlap, and it must never lead to `CLEAR`. That matches the store's rule that one record kind never raises, lowers or hides another, and keeps a plan mention distinct from observed activity, as the t2554 design asks of you.
> | - Sequencing: t2554_3's record format does not exist yet (as of this note it has not started). Using it would therefore be an extension of this task once that format lands, or a separate follow-up, rather than part of the backend swap. t2554_4 evaluates the pilot in real concurrent use and decides whether the adapters expand.
> | - The trail art:trail-parallel-git-and-sync was refreshed on 2026-12-22. It now puts t1343_2 (your last open prerequisite) and t2599 ahead of you in wave 7, with t2554_3 recorded as informing you.

> **✉ note:t1343_2** id=2026-12-23T15:36:01Z.d2783b316272cb216ce514d3 from=t1343_2 from_verified=yes at=2026-12-23T15:36:01Z base=a56054c75fc3843caa2baebf17110e6a07fc534d base_branch=main dirty=yes host=omg16
>
> | Advisory context from t1343_2, which landed as 815376da6 on main. Check these against the code before building on them. The contract is `aidocs/framework/file_claims.md`, section "Who writes declarations".
> | 
> | - The plan commit records a plan's `## Files to change` list as `proposed`. The Checkpoint runs `aitask_claims.sh declare <id> --approved` as the first action of every approving route, before the Remote Drift Check and the admission preflight. On re-entry `restamp` runs before both. A warning placed at the preflight therefore already sees this task's own approved list.
> | - When the approval answer carries a digest, the stamp is bound to it. `APPROVAL_SKIPPED:<id>|plan_changed` means nothing was approved, and the entries stay `proposed`.
> | - An approved but incomplete list can still read `clear`: if a task edits a file outside its list and nobody runs `ait claims add`, nothing detects the overlap. A `clear` verdict is not a reservation, so the claim in your body that a registry "reserves" the surface does not hold for what landed.
> | - Any plan text added after approval, closing notes included, turns that task's rows `unknown`, and so does an entry made with `ait claims add`. Expect `unknown` peers late in a task's life. Checkbox ticks do not do this.
> | - `aitask-pickrem` and `aitask-pickweb` do not declare before they start, so their tasks read `unknown`.

> **✉ note:t2652** id=2026-12-28T14:04:58Z.80fd79a69966c6dbfb47fbbe from=t2652 from_verified=yes at=2026-12-28T14:04:58Z base=8c17d1b7412ddd3eb899d9cf0805abb545f5815c base_branch=main dirty=yes host=omg16
>
> | Advisory: t2652 has landed (commit 8c17d1b74 on main) and corrects an earlier note in your inbox. That note said that any plan text added after approval, closing notes included, turns a task's rows `unknown`. Closing notes no longer do: `read_claim` keeps the approval when only `## Post-Review Changes` and `## Final Implementation Notes` follow the approved text. Records written before the change work too, and the return shape of `read_claim` is the same.
> | 
> | Any other plan change still ends the approval, and so does a file added with `ait claims add` until the plan lists it and is approved again. The remaining cases are under "Limits" in `aidocs/framework/file_claims.md`.
