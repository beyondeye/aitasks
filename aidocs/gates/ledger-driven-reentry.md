---
title: Ledger-Driven Re-entry
category: design
tags: [aitasks, gates, re-entry, resume, task-workflow, crash-recovery, ledger, deferred-archival]
sources: [aitask-gate-framework.md, integration-roadmap.md, gate-guarded-archival.md]
confidence: high
created: 2026-06-15
updated: 2026-08-03
---

# Ledger-Driven Re-entry

Phase 2 of the gate-framework roadmap ([[integration-roadmap]], decision
**D3** — re-entry is priority #1). This is the companion to
[[gate-guarded-archival]] (t635_4): that doc decides *when a gated task may
archive*; this one decides *where a re-entered in-flight task resumes*.

## Problem

A task left `Implementing` — a crash, a lost session, multi-day work, or
gate-guarded archival deferring at workflow end (t635_4) — should resume from
the first unmet checkpoint, skipping what is already done. Today re-entry state
lives only in the conversation: the crash-recovery path (task-workflow Step 4)
reclaims the lock, but the workflow then re-runs Step 6 (for child tasks,
re-verifies the plan) and Step 7 from the top. That is wasteful and lossy — the
durable record of "plan approved, code reviewed" exists in the ledger but is
not consulted.

## Criterion

Re-entry keys off the **recorded `## Gate Runs` checkpoints** (t635_2:
`plan_approved` → `review_approved`), **not** the task's gate set (neither the
declared `gates:` field nor the enforced `active_gates` tuple). This is the
crucial contrast with [[gate-guarded-archival]]'s `archive_status`, which reads
the enforced active set (t635_33): archival asks "is every *active* gate
satisfied?"; re-entry
asks "how far did the *recorded workflow* get?". The two derivations are
deliberately separate functions in `lib/gate_ledger.py` and must not be
conflated.

`resume_point(task_file)` derives a 3-state result via the same back-to-front
last-block-wins rule (decision **D6**, `derive_status`) — so a re-opened
checkpoint (`pass` → `fail`) correctly demotes the resume stage:

| Result | Condition | Resume target |
|--------|-----------|---------------|
| `PLAN` | `plan_approved` not `pass` (incl. empty ledger) | Plan from scratch (today's flow) |
| `IMPLEMENT` | `plan_approved` pass, `review_approved` not pass | Step 7 implementation body |
| `POSTIMPL` | `review_approved` pass | Step 9 (merge / build / archive) |

`risk_evaluated` (a quick post-approval write) and `build_verified` /
`merge_approved` (which live inside Step 9) are **not** re-entry boundaries —
the workflow cannot act on them as distinct resume points, so they collapse into
the three stages above.

Surfaced as `aitask_gate.sh resume-point <task-id>` (python-delegated, degrades
to `PLAN` if Python is absent — safe: plan from scratch as today).

### Finer-grained consumers must not redefine re-entry

The advisory workflow-phase signal (`lib/workflow_phase.py`, t1420) reuses this
derivation through the public `gate_ledger.resume_point_from_text`, but it is a
**different question** and must stay one:

- it adds a fourth value, `UNKNOWN`, for "no ledger at all" — a distinction
  re-entry does not need (an empty ledger correctly resumes at `PLAN`) but a
  display surface does, since under a profile without `record_gates` the ledger
  is normally empty and reporting `PLAN` would be a confident fabrication;
- it composes a **live** half from the followed pane, which re-entry has no
  access to and no use for;
- it refines `IMPLEMENT` into `REVIEW` when a review request is recorded (see
  "The review cycle" below), a display distinction routing never reads.

Neither changes the three-state re-entry contract above. A consumer that wants a
finer phase reads the phase signal; the workflow's resume decision keeps reading
`resume-point`, and the two stay separate functions for the same reason
`archive_status` and `resume_point` do.

## Re-entry flow (task-workflow)

1. **Step 3 Check 5** reads `status`; if `Implementing`, runs `resume-point`.
   `PLAN` → no-op (normal flow). `IMPLEMENT` / `POSTIMPL` → set the
   `resume_point` context variable and show a banner with the recorded state and
   resume target. It then **proceeds to Step 4** — ownership must be (re)claimed
   before any work resumes.
2. **Step 4** claims/reclaims ownership exactly as today (the crash-recovery
   reclaim prompt, now ledger-enriched, is the confirmation).
3. **Re-entry Routing** (end of Step 4) resolves the plan's branches from the
   plan header, then routes by `resume_point`: `IMPLEMENT` → Remote Drift Check
   → Step 7's implementation body; `POSTIMPL` → Merge-Target Sync Pre-flight →
   Step 9. See "Branch resolution on re-entry" and "Remote checks on re-entry"
   below.

### Routing is gated on `resume_point`, not on the reclaim branch

`aitask_pick_own.sh` emits a `RECLAIM_*` signal only when the task was already
`Implementing` **and** assigned to the same email. A force-unlock takeover of
someone else's in-flight task returns plain `OWNED` with no reclaim signal — so
binding the routing to crash-recovery's `reclaim` return would silently lose the
resume on that path. The Re-entry Routing gate therefore fires at the end of
Step 4 on **any** ownership-success path, keyed only on the `resume_point`
context variable.

### `IMPLEMENT` resumes at the implementation body, not Step 7's top

Step 7's pre-implementation gates include two **non-idempotent task creators** —
Cross-Repo Child Assignment and Risk-mitigation "before" creation — each of
which *ends the workflow* when it fires. A task that is still a normal
`Implementing` single task is therefore necessarily *past* them; re-running Step
7 from the top would double-create. So `IMPLEMENT` resumes at the "Follow the
approved plan" body, re-running only the idempotent ownership guard and Agent
Attribution (which re-records the resuming agent).

### A parent whose integration branch is due does not use this routing

Its state is on branches and in its landing record, not in the gate ledger. So
`SKILL.md` Step 3 asks `aitask_integration.sh final-status` first (Check 0). When the
children are finished, Checks 4 and 5 are skipped, and after Step 4 the workflow goes
to `integration-final-merge.md` instead of Re-entry Routing.

Every run starts by settling what an interrupted one left, from evidence:

| Left behind | What the next pick does |
|---|---|
| landing record `intent` | `reconcile`: the target contains the commit → recorded as landed, without a second merge; proven not landed → the record is cleared; not decidable → stop |
| landing record `landed` | `reconcile` first commits the record, if only the file has it; then the worktree and branch are removed and the parent is archived. Commits made on the branch after the landing, or a local target that does not contain the landing → nothing is removed, stop |
| the sync's merge reservation | releases it, or stops when a merge or edits are unfinished |
| the landing's merge reservation, with an `intent` that cannot be settled | releases nothing: the old process could still be running, so the user checks first |

Approval and verification are not kept across sessions: a run that stopped before the
landing asks and verifies again.

## Branch resolution on re-entry

A resumed session carries none of the Step 5 branch variables, and may run under
a **different profile** than the one that planned the task. Re-entry Routing
therefore resolves both branches **from the plan header only**, never from
`profile.base_branch` / `profile.output_branch` — the same rule Step 9 already
states for the merge target, and for the same reason.

The rule is two-rung and validated: `Base branch:` / `Output branch:` when
present, else `main`; the output branch **never** falls back to `Base branch:`
(a plan written before that field existed merged to `main`, so reading its base
would retroactively move in-flight work). Each value is bound to a shell
variable rather than substituted, and screened with
`grep -qE '^[A-Za-z0-9._/-]+$'` plus `git check-ref-format --branch`; an
`UNSAFE_BRANCH:` result **stops the resume** rather than defaulting, because an
unsafe header value means the plan is untrustworthy about where work lands.

## Remote checks on re-entry

Re-entry originally ran **no** remote check at all: the Remote Drift Check was
dispatched from `planning.md`'s Checkpoint, and Re-entry Routing bypasses Step 6
entirely. That inverted the risk — a resumed task is by construction the one
whose plan is *oldest* relative to `origin/<base>` and `origin/<output>`, and it
was the only one that got no check.

The two routes need different checks, because they are in different states:

| Route | Check | Why |
|---|---|---|
| `IMPLEMENT` | **Remote Drift Check Procedure** (`remote-drift-check.md`) | The plan is about to be followed, so drift in the files it targets is exactly what matters. Its "Stop and re-verify plan" branch — release, revert to `Ready`, pull and re-pick — is the right recovery before any code exists. |
| `POSTIMPL` | **Merge-Target Sync Pre-flight** (`merge-target-sync.md`) | The code is committed and reviewed; only the merge remains. |

A child whose parent declares an integration branch
(`integration-child.md`) differs in two ways. At `IMPLEMENT` the drift check
takes its refs from `aitask_integration.sh child-plan`, because the integration
branch may not have been cut yet. At `POSTIMPL` a child that works in the shared
integration worktree skips the sync: its commits are already on that branch, so
Step 9 merges nothing.

**Why `POSTIMPL` is not just given the drift check.** Two reasons, one of which
also corrects a tempting-but-false exemption argument:

- *The base branch is irrelevant* at `POSTIMPL` — the plan is no longer being
  followed — and the drift check's only actionable branch reverts the task to
  `Ready`, which is wrong for work that is already reviewed and committed.
- *"Step 9's own merge surfaces the divergence" is false.* **Step 9 never
  fetches.** Its pre-flight checks only that `refs/heads/<output_branch>` exists
  locally and is not held by another worktree, and `git merge` is purely local.
  When `origin/<output_branch>` has advanced, the merge **succeeds cleanly**,
  the local branch quietly diverges, and the problem appears only at push time
  as a non-fast-forward rejection. So an exemption cannot rest on the merge; the
  pre-flight has to actually fetch.

The pre-flight reuses the same detector (`aitask_remote_drift_check.sh
--unsynced`) and swaps in post-implementation-appropriate recovery:
fast-forward-only sync (`git merge --ff-only`, refusing on real divergence —
never rebase, reset or force), continue-anyway with an explicit
push-will-be-rejected warning, or stop **without reverting** (the task stays
`Implementing` at `POSTIMPL` and re-picking resumes here).

**The stop→pull→re-pick loop terminates.** "Stop and re-verify plan" reverts the
task to `Ready`, so the re-pick fails Check 5's `Implementing` status gate,
never reaches Re-entry Routing, and runs the normal planning path — whose
Checkpoint runs the check once more against the now-pulled branches. The check
that sent the user away is not the one they land back on.

The same staleness affects the **non-resumed** Step 9 path. Wiring the pre-flight
in there unconditionally would add a network fetch and a possible prompt to every
task's merge — a behaviour change for every user, tracked separately rather than
folded in.

## "Approved and stopped" is not a routing signal

`planning.md`'s "Approve and stop here", `remote-drift-check.md`'s "Stop and
re-verify plan" and `resource-admission.md`'s park all record `plan_approved`
`pass` — and all then revert the task to `Ready`. Since Check 5 only consults the ledger for a task whose status
is `Implementing`, that recorded entry **cannot** drive routing, and prose
calling it "the resume signal" was simply wrong.

It is kept as an **audit record of the approval**, and the claim is corrected.
There are deliberately two different resume mechanisms:

| Task state on re-pick | What resumes it |
|---|---|
| `Implementing` (crashed / session lost / deferred archival) | Check 5 → `resume_point` → Re-entry Routing |
| `Ready` (approved and stopped) | §6.0's existing-plan preference (`plan_preference` / `plan_preference_child`) |

The second is the better path for an approved-and-stopped task, not a
consolation prize: it reaches the Checkpoint, so it re-runs the Remote Drift
Check — which is precisely what a task that stopped *because of* drift needs.

### The state is visible, and visibility is not routing (t1595)

The ledger entry is no longer the only trace of an approved-and-stopped task. The
stop sequence also stamps a task-frontmatter marker, `plan_approved_at:
<YYYY-MM-DD HH:MM>`, so the state is legible on surfaces that never read the
ledger — `ait ls -v` renders `Plan: approved <ts>`, `ait ls --plan-approved`
filters on it, and `planning.md` §6.0 names it in the existing-plan prompt and
recommends "Use current plan". Being frontmatter rather than ledger, it also works
under profiles without `record_gates`, where the ledger is normally empty.

It changes **nothing** about routing, and that is deliberate — it is the *visible*
form of this section's claim, not a repeal of the rejected alternative below. A
`Ready` task carrying it still resumes through §6.0's plan preference, still
reaches the Checkpoint, and still gets the Remote Drift Check. §6.0a's
force-reverify outranks the marker's recommendation.

Its lifecycle is what keeps it honest — it means "approved **and deliberately
deferred**, not since invalidated", so it is written by the stops that leave the
plan intact and awaiting implementation, and cleared everywhere that stops being
true:

| Event | Marker |
|---|---|
| "Approve and stop here" (`stop_reason=deferred`) | set |
| Resource-admission park (`stop_reason=resource_admission`) | set — the plan is approved and awaiting implementation; only the *host* said not now |
| "Stop and re-verify plan" (`stop_reason=drift`) | **cleared**, never refreshed — the flow stopped *because* re-verification is required |
| "Stop and re-verify plan" after the drift check could not run (`stop_reason=drift_check_failed`) | **cleared** — the plan was never verified against the remote |
| Parallel-admission "Stop and re-plan" (`stop_reason=parallel_admission`) | **cleared** — the plan must be re-checked against in-flight work |
| Step 7 implementation body entered | cleared (consumed) |
| Decomposition into children (single-repo or cross-repo) | cleared (no single-task plan any more) |
| Risk-mitigation "before" stop | **retained** — approved and awaiting implementation, merely blocked |
| Replan (§6.0 "create from scratch") / abort | cleared |

All the stop branches share one implementation, `plan-approved-stop.md`, and its
`stop_reason` vocabulary is closed — the exhaustiveness sentence in that file
owns the list, and a reason it does not name is refused. That extraction is the
structural fix for the original defect: the sequence lived inline in
`planning.md` with the gate recording *above* its numbered list, and
`remote-drift-check.md` copied only the numbered steps — silently dropping the
recording. A reference cannot drop a step the way a copy can, and the shared
file uses bullets rather than a numbered list so nothing reads as optional
preamble.

## Abort demotes a recorded `plan_approved`

An abort rejects the plan, so `task-abort.md` re-opens any recorded approval by
appending `plan_approved` `fail` (`note=aborted`). Because the ledger derives
last-marker-wins, that demotes `resume_point` back to `PLAN`.

Previously nothing did this, and the safety was **incidental**: abort reverts
the status, so Check 5's status gate skipped the stale entry. That made the
protection an accident of the revert rather than an invariant — and it would
have evaporated the moment anyone relaxed Check 5's status condition, letting a
task aborted at Step 8 resume straight into implementation on the very plan the
abort rejected. (The plan-existence guard would not catch it either: abort
offers "Keep for future reference" for the plan file.)

The demotion is conditional on **ledger content** (`aitask_gate.sh
recorded-pass`), **not** on `record_gates`. A task recorded under `fast` can be
aborted under `default`, and a Jinja guard would render the demotion away in
exactly the case where a stale entry exists. Conditioning on the entry makes it
a no-op wherever nothing was ever recorded, so `record_gates: false` behaviour
is unchanged.

## The workflow-end record: `workflow_done`

`workflow_done` is a second record-only observation (`OBSERVATION_GATES`),
written by the last command of `workflow-end.md`'s `## Complete` path:
`aitask_gate_record.sh --only-if-archived-by <commit> <id> workflow_done pass`.
It never moves `resume_point`, `archive-ready` or any gate count, and it is
written under every profile (not behind `record_gates`).

- **Bound to one archival.** `aitask_archive.sh` writes `archival_id: arc_<16
  hex>` into every task file it archives, inside the required status rewrite
  (`archive_set_status_done`, frontmatter only): a failure to generate an id
  leaves none and archival proceeds, while a failed write leaves the file
  unchanged and stops archival before anything reads Done. The record's note is
  `archival:<id>`, with the id read from `<commit>`'s copy of the file. A
  revert drops the id (`aitask_update.sh` does not carry it), and a re-archival
  writes a new one, so an old pass is stale even within the same
  `updated_at` minute. The base-aware merge (`board/aitask_merge.py`) leaves an
  ambiguous id absent.
- **Reader.** `gate_ledger.workflow_end_recorded(text, path, bundled=)` is
  true when the task is archived, its id is valid, and its last well-formed
  `workflow_done` block is a `pass` with that note. It is the only source of the monitors' DONE badge and of the
  `DONE` display phase (`workflow_phase.phase_from_ledger_text(...,
  end_recorded=)`; `stage_of("DONE") == "POSTIMPL"`). A ledger holding nothing
  but `workflow_done` blocks reads like no ledger (`UNKNOWN` phase), and
  `aitask_query_files.sh inflight` skips such a task.
- **Writer, best-effort and append-only.** `aitask_gate.sh append
  --only-if-archived-by` accepts only `workflow_done pass` (the path skips the
  attended-approval evidence check, so no other gate may use it). Under the gate
  lock it checks that the task resolves to a loose archived file whose index
  entry equals `HEAD`'s blob and whose path `git diff` shows clean against
  `HEAD`, staged and unstaged, so a file-mode change counts too (else
  `target_dirty`), then
  `gate_ledger.append_guarded` opens it `O_APPEND|O_NOFOLLOW` without
  `O_CREAT`, requires the bytes read from that descriptor to hash to the same
  `HEAD` blob (an uncommitted draft is never carried into the record's commit),
  validates `status: Done` and the id on them, and writes the block in one
  `write()`. A mismatch, a replaced inode or a short write records nothing (a
  partial block is rejected by the reader); there is no rollback or
  truncation. It prints `GATE_APPENDED:<path>|<blob>`, the git blob the file
  must then hash to.
- **Commit.** The recorder commits only when the file still hashes to that
  blob, its index entry is still `HEAD`'s and the file keeps `HEAD`'s mode
  (the candidate helper checks blob and mode), with `commit --only --edit` and `lib/gate_record_candidate_check.sh` as
  `GIT_EDITOR` checking git's temporary index for exactly that blob, so a
  concurrent edit is never committed under the record's message; it then
  pushes best-effort.
- **Accepted bound.** A move or replacement between the descriptor's identity
  check and its write can leave one stale observation on the moved inode. It
  can never read as DONE (that copy is active or carries another id) and is
  never in-flight-eligible. Wider writer coordination belongs to the data-index
  lock adoption and ledger lock work, not to this record.

## The review cycle: `review_requested`, the review hold, invalidation (t2536)

Under a gate-recording profile, task-workflow Step 8 records a
`review_requested` pass once per session, immediately before its approval
question. It is an **observation**, not a sign-off: registry `type: human`, no
verifier, never declared in a task's `gates:`, excluded from every gate count
(`gate_ledger.OBSERVATION_GATES`), and it never moves `resume_point`. Without
it, a task waiting at Step 8 is indistinguishable on disk from one still being
coded, and a crash there leaves a task whose active gates can all pass (say
`gates: [tests_pass]`) offered for archival at the next pick with no review
approval recorded.

Three predicates read one ordered history (`parse_gate_run_blocks`, file
order). `Lreq` is the latest `review_requested` block with status `pass`, and
`Lapp` the latest `review_approved` block with status `pass`:

| predicate | holds when | read by |
|---|---|---|
| **hold** (`review_hold_from_text`, `aitask_gate.sh review-hold`) | `Lreq` exists and no approval stands after it: no `Lapp` after it, or the current `review_approved` is not `pass` | Check 4, the pick Step 2.0 label, the board's archive advice |
| **display freshness** (`review_requested_from_text`, `aitask_gate.sh review-requested`) | no `Lapp` after `Lreq`, and the current `plan_approved` and `review_requested` are both `pass`, the request after the plan approval | the `REVIEW` phase; the Re-entry `IMPLEMENT` display re-open |
| **stale approval** (`review_approval_stale_from_text`) | no `Lapp` after `Lreq` while the current `review_approved` is `pass` | display/board read it as `IMPLEMENT`; the Re-entry `POSTIMPL` self-heal |

The hold ignores `plan_approved`, and `pending` / `fail` / `skip` blocks never
release it. Its second arm keeps an explicitly re-opened approval from
releasing it: once an abort or Step 8's invalidation has re-opened the approval
that followed a request, that sign-off no longer stands, so the hold is on
again until a new approval. `POSTIMPL` needs a current `review_approved` pass,
so there the hold and the stale approval coincide. The hold's lifetime:

| event | hold | display | `resume-point` |
|---|---|---|---|
| first request | set | `REVIEW` | `IMPLEMENT` |
| Re-entry display re-open (`review_requested pending`), any number of interruptions | kept | `IMPLEMENT` | `IMPLEMENT` |
| plan re-approved | kept | `IMPLEMENT` | `IMPLEMENT` |
| abort | kept | `PLAN` | `PLAN` |
| `review_approved pass` after the latest request | released | `POSTIMPL` | `POSTIMPL` |
| that approval re-opened: abort, re-plan, or Step 8's invalidation before the new request | set | `PLAN`, then `IMPLEMENT` | `PLAN`, then `IMPLEMENT` |
| new cycle: Step 8 invalidates the old approval, then requests | set | `REVIEW` | `IMPLEMENT` |
| a commit of any kind | no effect | — | — |

**What the hold does.** It withholds archival advice and nothing else. Check 4
consults `review-hold` before its `ALL_PASS` prompt and resumes instead, the
pick Step 2.0 label says so, and the board's action line replaces its archive
and plain-resume advice. `resume-point`, `archive-ready` and `INFLIGHT:` lines
are unchanged, and Steps 8 and 9 never consult the hold. It is released
only through the normal Step 8 approval, so no profile gains a new
`review_approved pass` write. Under a profile without gate recording, a hold
recorded earlier persists until the task is archived in-session. Commit history
is never read: a commit is not an approval.

**Invalidation: a new cycle never inherits an old approval.** Step 8's question
is reached only from Step 7 (Re-entry `POSTIMPL` skips Steps 6–8), so a
`review_approved` pass that is current when Step 8 starts belongs to an earlier
cycle. Three writes keep it from surviving into the new one. Each is
ledger-conditional, profile-invariant and a non-pass status, on the same
reasoning as the abort demotion above:

1. **Step 8 top** re-opens it (`review_approved pending note=new-review-cycle`).
2. **`task-abort.md`** re-opens it next to its `plan_approved` demotion
   (`note=aborted`).
3. **Re-entry `POSTIMPL`**, once per session, repairs a ledger whose approval
   predates the latest request (`note=superseded-by-review-request`). Such a
   ledger comes only from a hand edit or a failed write. The route then re-runs
   `resume-point` and follows the value it actually returns: `PLAN` (attended
   Codex demotes a plan approval that no longer stands) → Step 5; `IMPLEMENT` →
   the `IMPLEMENT` route; `POSTIMPL` (the write did not land) → stop
   `outcome=in-flight` with the repair command, never Step 9.

**Writes are verified on the ledger.** `aitask_gate_record.sh` is best-effort
and exits 0 when its append fails, so every write a later step depends on is
re-read through a decision verb. The Step 8 request is confirmed by comparing
the `review_requested:` line of `aitask_gate.sh status` before and after: a
landed `pass` always raises its `attempt` (attempts number terminal runs;
`pending` does not advance them). Neither `recorded-pass review_requested` (an
earlier cycle's request keeps it at 0 after a failed append) nor display
freshness (it also needs a recorded plan approval) can stand in for that.

**Re-entry `IMPLEMENT` display re-open.** When `review-requested` exits 0, the
route records `review_requested pending note=reentered-implementation` before
Step 7, so the monitors stop showing `REVIEW` while the work is redone. The
hold is unaffected. A failed re-open is cosmetic and is not verified further.

Both new verbs are Python-only, because the predicates need history order.
Without an interpreter they exit 1: no hold, so archival is offered as for a
task that never requested a review, and no re-open.
The Step 8 confirmation reads the bash `status` path, so it never depends on
them.

## Folds into the existing reclaim confirmation

Re-entry itself introduces **no new prompt**. The crash-recovery reclaim prompt already
asks "Reclaim and continue?" and surveys uncommitted changes; it is enriched to
show the resume target. This keeps the conservative-by-default posture: a stale
ledger cannot cause silent harm because `IMPLEMENT` lands at Step 7 (which
re-runs implementation anyway) and `POSTIMPL` lands at Step 9 (whose merge
approval is NON-SKIPPABLE).

An integration child is the exception. Its procedure can ask about siblings in
flight, and it asks for the plan approval again after the plan header changed. A
headless profile asks neither: it shows the sibling warning and goes on, and it
stops where the approval would be needed. See `integration-child.md`, sections
"Sibling-concurrency warning" and "Checkpoint entry".

## Live immediately (contrast with t635_4 dormancy)

Unlike gate-guarded archival — dormant until t635_14 populates the `gates:`
field — re-entry keys off the **recorded** ledger, which `record_gates: true`
already populates. So it goes **live immediately for the `fast` profile**: a
re-picked in-flight `fast` task with recorded checkpoints resumes from the first
unmet one. It stays inert where the ledger is empty (profiles without
`record_gates`, or a task that crashed before `plan_approved`): `resume-point`
returns `PLAN` and the flow is exactly today's. An integration child can have
ledger entries under any profile: a changed plan header is recorded as
`plan_approved pending`, and the renewed approval as `pass`. A plan-existence
guard falls back to `PLAN` if a checkpoint was recorded but no plan was
externalized.

## Crash-recovery generalization

`crash-recovery.md` now treats the gate ledger as the **primary** progress
signal: its survey runs `aitask_gate.sh status` and reports the resume target,
with the old plan-file-marker heuristic kept as a fallback for empty ledgers.
Its `reclaim` / `decline` return contract is unchanged — routing is driven by the
`resume_point` context variable at the end of Step 4, so crash-recovery only
surveys and displays; it does not route.

## Rejected alternatives

- **A finer resume stage per recorded gate.** `risk_evaluated` /
  `build_verified` / `merge_approved` are not workflow re-entry boundaries
  (risk is a post-approval write; build/merge live inside Step 9), so per-gate
  stages add states the workflow cannot act on. The 3-state collapse is exact.
- **A separate "resume here?" AskUserQuestion.** Redundant with the reclaim
  prompt the user already answers; re-entry folds into it instead.
- **Gating the skill edits behind `record_gates` (Jinja).** Re-entry keys off
  ledger *presence*, not the recording profile key; an empty ledger already
  derives to `PLAN`, so the prose is profile-invariant and inert without a
  ledger (mirrors t635_4 Check 4).
- **Binding routing to crash-recovery's `reclaim` branch.** Loses the resume on
  the plain-`OWNED` takeover path (see above).
- **Re-running Step 7 from the top on `IMPLEMENT`.** Double-creates the
  non-idempotent post-approval tasks (see above).
- **Relaxing Check 5's `Implementing` status gate** so a `Ready` task carrying a
  recorded `plan_approved` routes to `IMPLEMENT`. It would make the recorded
  entry genuinely load-bearing, but it routes *around* the Step 6 Checkpoint and
  therefore around the Remote Drift Check — on exactly the path that needs it,
  since an approved-and-stopped task typically stopped *because of* drift. It
  would also make the abort demotion the sole barrier between an aborted task
  and resuming into a rejected plan. §6.0's existing-plan preference already
  resumes these tasks, and does so through the Checkpoint.

## See also

- [[integration-roadmap]] — Phase 2, decision D3 (re-entry priority #1).
- [[gate-guarded-archival]] — the companion archival-timing decision (t635_4);
  the deferred-`Implementing` state is exactly the in-flight resume signal this
  doc keys on.
- [[aitask-gate-framework]] — "Decision tree (re-entry)" and "Re-entry contract";
  the stateful re-entrant orchestrator (t635_11) reuses the same derivation.
