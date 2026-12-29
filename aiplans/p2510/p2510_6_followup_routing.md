---
Task: t2510_6_followup_routing.md
Parent Task: aitasks/t2510_parent_integration_branch_for_child_tasks.md
Sibling Tasks: aitasks/t2510/t2510_10_integration_branch_docs.md, aitasks/t2510/t2510_11_retrospective.md, aitasks/t2510/t2510_7_integration_visibility.md, aitasks/t2510/t2510_8_e2e_acceptance_under_preview.md, aitasks/t2510/t2510_9_activate_integration_mode.md
Archived Sibling Plans: aiplans/archived/p2510/p2510_12_fresh_attempt_gate_verification.md, aiplans/archived/p2510/p2510_1_integration_frontmatter_fields.md, aiplans/archived/p2510/p2510_2_integration_resolver_and_worktree.md, aiplans/archived/p2510/p2510_3_child_inheritance_in_workflow.md, aiplans/archived/p2510/p2510_4_child_merge_in_integration_worktree.md, aiplans/archived/p2510/p2510_5_gated_final_merge_and_parent_archival.md
Base branch: main
Output branch: main
plan_verified:
  - claudecode/opus5_6 @ 2026-12-29 12:01
---

# t2510_6 — Route follow-ups spawned by a child of an integration parent

Task: `aitasks/t2510/t2510_6_followup_routing.md` · Parent: `aitasks/t2510_parent_integration_branch_for_child_tasks.md`
Archived sibling plans: `aiplans/archived/p2510/` · Base branch: `main` · Output branch: `main` · Current-branch mode, no worktree

## Context

A child of an *integration parent* puts its code on the parent's integration
branch, not on `main`. While such a child is being finished, the workflow can
spawn follow-up tasks. Today they all become standalone tasks on `main`, where
the code they talk about does not exist yet. Each spawn site needs one shared
answer to "where does this follow-up go?".

Two defects handed over by t2510_5 belong here as well: a new child can get the
number of an already bundled child, and two different archived children with one
id are silently counted as one.

### The routing rule (user decision, 2026-12-28; replaces D2's per-kind defaults)

The route depends on what the follow-up *is*. Work that delays the final merge
has a cost, because the branch keeps diverging from `main`.

| The follow-up is | Route | Effect |
|---|---|---|
| a missing or broken part of the feature | `child` | new child of the parent, on the integration branch; the final merge waits for it |
| an ordinary follow-up (hardening, test gap, cleanup, deferred check) | `after_merge` | standalone on `main`, `depends: [<parent>]`, held until the parent has **landed** (step 2: listings by the record, a pick by the commit itself); does not delay the merge |
| about code already on `main`, whatever happens to the feature | `standalone` | exactly as today |

The kind gives the starting point. The agent changes it when the content says
otherwise, and the user has the last word:

| Kind | Default |
|---|---|
| `verification_failure`, `manual_verification` | `child` |
| anything that blocks the spawning child ("before" mitigation) | `child`; `after_merge` is never offered |
| `risk_mitigation` ("after"), `carry_over`, `qa_test_gap`, `review_finding`, `docs_gap` | `after_merge` |
| `upstream_defect` | `standalone` |

Changes from the approved task text: "after" mitigations move from `child` to
`after_merge`, and the unnamed kinds move from `standalone` to `after_merge`.
`manual_verification` stays `child`, because it checks the feature before it lands.

**Unchanged behaviour:** with the preview gate closed, in legacy mode, or for an
undeclared parent, every site does exactly what it does today. Two exceptions, both
bug fixes for all parents: child numbering (step 1), and QA of a child whose parent is
already archived, which today asks for a child that cannot be created (step 5).

## Steps

### Pre-phase (risk mitigations)

1. [pin_undeclared_spawns] Before any script or skill edit, extend
   `tests/test_integration_undeclared_paths.sh` with a failed verification item, a
   carry-over, a follow-up verification task (`--related` and `--parent`) and the child
   number given after a loose archived child. It must pass on the unmodified code, with
   the preview off and on, and stay green through every later step.

### 1. Child numbers and archived identity

- `lib/archive_utils.sh`: new `archive_family_records <N> <archived_dir>`, taken from
  the reading loop of `archived_children()` in `aitask_integration.sh`: loose → bundled →
  loose; numbered bundle, its `.tar.gz` twin, both legacy bundles; `archive_path_for_id`
  and `_archive_list_checked`. It prints `loose|bundled`, id and record name for the
  parent and every child. A place that exists and cannot be read is an error.
- `aitask_create.sh` `get_next_child_number()`: active children plus that function. Both
  callers (`finalize_draft`, batch create) check its status and refuse through
  `_child_create_refused` before any write. Never a lower number.
- `aitask_integration.sh` `archived_children()`: use the shared function. Two *different*
  names for one id is an error naming both files. The same name seen loose and bundled is
  one child.

### 2. Dependents of an integration parent wait for the landing

Today `gate_ledger.py` releases the dependents of an active task as soon as its blocking
gates pass. The final merge runs those gates *before* it lands, so an `after_merge` task
would become ready while the code is still off `main`.

- `lib/integration_state.py` (new): the frontmatter classifier now embedded in
  `integration_fields.sh`, moved unchanged. The shell glue imports it, so there is one
  grammar. t2510_7 needs the same function.
- `lib/gate_ledger.py`: when the decision is `SATISFIED` and the task's frontmatter
  mentions integration, it stays `SATISFIED` only if the classifier says `landed`.
  Declared, `intent`, inconsistent or unreadable → `BLOCKED` with pending
  `integration_landing`. Applied in `_dependents_status_for_text` and in
  `read_task_gate_state`, which between them serve `deps-unblock`, its batch form, the
  blocking scan (`ait ls`), the board and the monitor.
- **Legacy mode is exempt**, as in `mode_for`: a declared parent whose task directory is
  not the symlinked data worktree keeps today's rule. The classifier module gets this
  check next to the grammar, judged on the path of the task file, so a TUI showing another
  project is right too. The callers pass that path through. Cannot tell → held.
- Only an upstream that declares integration is affected. `Done`, `NO_GATES`, children,
  undeclared tasks and the closed preview gate answer as today, and a text check keeps
  them from paying for a second parse.
- After the landing and before archival the normal rule applies again.

**The record is not the commit.** Task data can reach a checkout before the target branch
does, and an explicit pick never looks at `depends`. Listings stay cheap and read only the
record. The hold is enforced where work starts, with Git evidence:

- New verb `aitask_integration.sh start-check <task_id> [--at <ref> | --in <dir>]`. For each `depends`
  entry that is a declared integration parent (active or loose archived) it needs a
  `landed` record and `landing_in_target` = yes, the evidence `landing-check` uses. With
  `--at` or `--in`, the landing commit must also be contained in that ref, or in the `HEAD`
  of that checkout. Answers `OK`, or
  `NOT_AVAILABLE:<parent>|<branch>|<target>|<why>` with exit 1, and says the way out: run
  the parent's final merge, bring the target up to date, merge the target into a reused
  worktree's branch (never done for the user), or drop the dependency on purpose
  (`ait update --deps`), for example when the feature was abandoned. Unreadable → exit 1.
- **At the claim:** `aitask_pick_own.sh` runs it after its sync and before the lock, so a
  refusal writes nothing. It prints the same line and exits 1. `--force` takes over a lock
  and does not skip this. `task-workflow` Step 4 and `aitask-pickrem` read the line and
  stop with nothing claimed. All claiming routes get it, however the task was chosen. A
  task without such a dependency starts no helper.
  - `--checkout <dir>` (new) makes this same check cover the `HEAD` of `<dir>` as well, for
    a caller that already knows where it will work.
  - With `--expect-status` the claim syncs once more under the lock. The check then runs
    again after that sync; a refusal releases the lock before anything else is written.
- **In the checkout the work really runs in:** a new procedure
  `task-workflow/start-check.md` runs the verb with `--in <that directory>`:
  - `SKILL.md` Step 7, right after the worktree is reused, cut, or not needed, and before
    any later write. The integration-child fork continues here too.
  - Re-entry Routing's `IMPLEMENT` route, which skips Step 5 and runs its own list of
    Step 7 blocks: the check is added to that list, after the fork block. `POSTIMPL` has
    nothing left to implement and does not run it.
  - `manual-verification.md` §0, once `verification_dir` is known, else the current checkout.
  - Before a *new* worktree is cut, `--at <base>` runs first, so a refusal leaves no
    worktree without the feature behind.
- **Headless:** both work in the current checkout. `aitask-pickrem` passes `--checkout .`
  on every claim (plain, `--force`, and the Step 8 guard), so the check reads the task data
  as the claim's own sync left it. `aitask-pickweb` never claims or syncs there; it runs
  the verb with `--in .` in its Step 4 checks.

**A refusal is a stop, never an abort.** Missing code does not mean that the user gives up
the task. `start-check.md` therefore never enters `task-abort.md`, never touches a
worktree, and picks the stop from the table below.

**Which state it was comes from the claim, not from the caller.** `aitask-pick` and other
skills hand over the literal `previous_status: Ready`, even for a task they resume. So
`aitask_pick_own.sh` prints `PRIOR_STATUS:<status>` on every successful claim: the status
it read again under the lock, before its own write. The line comes before
`CLAIM_UNCOMMITTED:`, which must stay directly in front of `OWNED:`. `SKILL.md` Step 4 sets `previous_status` from
the **first** successful claim of the session, replacing the caller's value; later claims
(the Step 7 guard) would only see this session's own `Implementing` and do not change it.
No such line, or an unknown value → the "resumed" row, which writes nothing.

| State | Stop |
|---|---|
| refused at the claim, or by a headless skill | nothing was claimed or written: **Stopped** banner, `unchanged` |
| resumed task (`previous_status` was `Implementing`) | write nothing: status, assignment, lock, approvals, plan and worktree stay. `in-flight`, like the existing `## Evidence-preserving stop` |
| fresh pick with an approved plan | the **Approved-Plan Stop Sequence** with a new `stop_reason=code_unavailable`, on the side that **stamps** `plan_approved_at`: approval recorded, plan and claims kept, lock released, task `Ready` |
| fresh manual verification (no plan) | release the lock, back to `previous_status`; checklist and any marker untouched |

The Step 7 ownership guard and the matching guard in `aitask-pickrem` send this refusal to
the same stop instead of their abort. `aitask-pickweb` leaves `.aitask-data-updated/` alone.

### 3. The verb `followup-route`

`aitask_integration.sh followup-route <task_id> <kind> [--blocks-origin] [--origin <id>]`
prints one line:

- `NONE` — not a child, or `mode_for` says so: do as today.
- `LANDED:parent=<N>` — the parent has landed **and** its commit is in this checkout's
  target (`landing_in_target` = yes). It accepts no more children: create a
  **standalone** task, without a dependency on the parent.
- `LANDED_NOT_HERE:parent=<N>|target=<T>|<why>` — the record says landed, but this
  checkout's target does not have the commit, or that cannot be told. Create nothing; say
  to bring `<T>` up to date and to repeat the step. Shell sites treat it as an error.
- `DEFAULT:<route>|parent=<N>|routes=<comma list>|origin=<state>`
  - `routes` is `child,after_merge,standalone`, or `child,standalone` with
    `--blocks-origin`; with `after_merge` there, original → mitigation → parent →
    original would be a cycle.
  - `origin` tells a **child** follow-up what to depend on. The origin is the spawning
    task unless `--origin` names another.
    - `depend:<id>` — the origin is active: a normal dependency.
    - `done:<id>` — the origin is archived, loose or bundled alike, under one name, with
      status `Done`. The dependency is already satisfied, and would block forever once
      `ait zip-old` bundles the file, because the resolver reads loose files only. Leave
      it out and write "Follows t<id> (completed and archived)" into the description.
    - `blocks:<id>` — with `--blocks-origin`: no dependency, it would be a deadlock.

A missing, unreadable or ambiguous origin, an archived one that is not `Done`, an unknown kind
(`is_valid_followup_kind`), or an unreadable declaration exits 1 with a message, never
`NONE`. A landing of `intent` is answered normally; child creation settles it under its
lock. Dependency resolution itself gets no archive search. Update header and usage text.

### 4. New procedure `.claude/skills/task-workflow/followup-routing.md`

1. Run the verb. `NONE` → the site continues exactly as today. `LANDED` → the site's
   standalone form. `LANDED_NOT_HERE` → create nothing and say what to do.
2. Judge each follow-up with the rule above, starting from `DEFAULT`, and give the reason
   in one sentence.
3. Ask with `AskUserQuestion`, recommended route first, offering only `routes`. Say what
   each does to the final merge. For a blocking one, say that `standalone` reaches this
   child only after the integration branch is synced with `main`. For several follow-ups,
   list them with their proposed routes and ask once: apply all, or choose per item.
4. Creation parameters:
   - `child`: `mode: child`, `parent_num`, `no_sibling_dep: true`, `deps` as `origin`
     says, no `followup_of`.
   - `after_merge`: the site's standalone form, with `deps: <parent>`.
   - `standalone`: the site's standalone form.
5. **Immediately before each `child` creation, run the verb again** and use its new `origin`:
   the origin may have been archived while the question was open. What remains is an
   origin archived *and* bundled between this check and the creation; accepted.
6. Child creation refused → run the verb again and follow its new answer. The same answer
   again → show the error.

`task-creation-batch.md` gains `deps` as an optional parameter for **both** modes, as
`--deps "<ids>"` in the shared optional flags. List the procedure in
`task-workflow/SKILL.md`.

### 5. Skill spawn sites

- `upstream-followup.md` step 3.
- `risk-mitigation-followup.md` Part 2 (with `--blocks-origin`) and Part 3. The
  witness check and the adoption probe must also find child-shaped mitigations
  (`child-file <p> <c>`; `aitasks/t<parent>/t<parent>_*_<name>.md` and its archived
  form), or a resumed run creates duplicates.
- `manual-verification-followup.md`: step 2 keeps skipping children on `NONE`. For an
  integration child it skips only when an active `manual_verification` sibling already
  lists the child in `verifies`. Step 5 passes the route's arguments.
- `aitask-qa/follow-up-task-creation.md`: today's child branch runs only on `NONE` **and**
  while the parent task is active. `LANDED`, or an archived parent, uses the standalone
  branch with `followup_of`, because no child can be created there.
- `aitask-review/SKILL.md.j2`, only when the review stems from one integration child:
  - Routes come first, then the user's choice of single task / by guide / separate is
    applied **inside each route**. "Single task" therefore means one task per route in use.
  - `child`: each resulting task is a direct child of the integration parent, with no
    group parent. `after_merge` and `standalone`: one group → one task; several groups →
    their own group parent with children. For `after_merge` that group parent and every
    child of it get `deps: <parent>`.
  - Handoff (Steps 5 and 6): only a created task that `aitask_gate.sh
    deps-blocking-scan` does not list, with `SCAN_OK` present, may be offered or picked
    automatically. Automatic order: `child`, then `standalone`. An `after_merge` task is
    never eligible. None eligible → end with "saved for later".
  - Example for the text: a missing requirement → `child`; an optional cleanup →
    `after_merge`; an old bug also on `main` → `standalone`; three tasks, even under
    "Single task".
- `manual-verification.md`: say that the two helpers may print a route line, and show it.
- `planning.md` needs no change: its aggregate verification task is already a child.

### 6. Shell sites, which cannot ask

They take the default and print it. A small wrapper in `lib/integration_fields.sh`
answers `NONE` without starting the helper when the task is no child or its parent
never mentions integration (`integration_frontmatter_unmentioned`). A failing helper
stops the site before anything is created.

- `aitask_verification_followup.sh`, judged on `--from`, with the resolved origin passed
  as `--origin`: `child` → `--parent <N> --no-sibling-dep`, `--deps` as `origin` says,
  without `--followup-of`. Its description already names the origin. Prints
  `FOLLOWUP_ROUTE:child|parent=<N>`; `FOLLOWUP_CREATED:` stays the last line.
- `aitask_archive.sh` `create_carryover_task()`: `after_merge` → adds `--deps <N>` and
  keeps `--followup-of`. Prints `CARRYOVER_ROUTE:after_merge|parent=<N>`. The deferred
  checks then run on `main` once the feature is there.
- `aitask_create_manual_verification.sh`: new `--depends-on <ids>` replaces the default
  dependency (empty means none); with `--parent` it also sets `--no-sibling-dep`.

### 7. Rendered files and records

- Regenerate only the affected goldens and the three tracked remote prerender trees;
  review each diff.
- Update row D2 of the parent plan with the new rule. Send notes to t2510_8 (acceptance
  scenarios), t2510_7 (the classifier module now exists) and t2510_10 (user docs).
- `aidocs/gates/dependency-unblock-semantics.md`: the landing condition in the release rule.
  `aidocs/gates/ledger-driven-reentry.md`: the new stop reason in the marker table.

### Post-phase (risk mitigations)

1. [trial_routing_judgement] Give the finished `followup-routing.md` to fresh read-only
   agents with about eight sample follow-ups, borderline ones and one mixed review
   included, without the
   expected answers. Compare each recommended route with the rule table. Reword on a miss
   and repeat the trial on the new text, until the exact text to be committed has passed.
   Record cases and results in the Final Implementation Notes.

## Files to change

- `.aitask-scripts/lib/archive_utils.sh`
- `.aitask-scripts/lib/integration_fields.sh`
- `.aitask-scripts/lib/integration_state.py` (new)
- `.aitask-scripts/lib/gate_ledger.py`
- `.aitask-scripts/aitask_integration.sh`
- `.aitask-scripts/aitask_create.sh`
- `.aitask-scripts/aitask_pick_own.sh`
- `.aitask-scripts/aitask_archive.sh`
- `.aitask-scripts/aitask_verification_followup.sh`
- `.aitask-scripts/aitask_create_manual_verification.sh`
- `.claude/skills/task-workflow/followup-routing.md` (new)
- `.claude/skills/task-workflow/start-check.md` (new)
- `.claude/skills/task-workflow/plan-approved-stop.md`
- `.claude/skills/task-workflow/SKILL.md`
- `.claude/skills/task-workflow/task-creation-batch.md`
- `.claude/skills/task-workflow/upstream-followup.md`
- `.claude/skills/task-workflow/risk-mitigation-followup.md`
- `.claude/skills/task-workflow/manual-verification-followup.md`
- `.claude/skills/task-workflow/manual-verification.md`
- `.claude/skills/aitask-qa/follow-up-task-creation.md`
- `.claude/skills/aitask-review/SKILL.md.j2`
- `.claude/skills/aitask-pickrem/SKILL.md.j2`
- `.claude/skills/aitask-pickweb/SKILL.md.j2`
- `.claude/skills/aitask-pickrem-remote-/SKILL.md`
- `.claude/skills/aitask-pickweb-remote-/SKILL.md`
- `.agents/skills/aitask-pickrem-remote-codex-/SKILL.md`
- `.agents/skills/aitask-pickweb-remote-codex-/SKILL.md`
- `.opencode/skills/aitask-pickrem-remote-/SKILL.md`
- `.opencode/skills/aitask-pickweb-remote-/SKILL.md`
- `.claude/skills/task-workflow-remote-/followup-routing.md` (new)
- `.claude/skills/task-workflow-remote-/start-check.md` (new)
- `.claude/skills/task-workflow-remote-/plan-approved-stop.md`
- `.claude/skills/task-workflow-remote-/SKILL.md`
- `.claude/skills/task-workflow-remote-/task-creation-batch.md`
- `.claude/skills/task-workflow-remote-/upstream-followup.md`
- `.claude/skills/task-workflow-remote-/risk-mitigation-followup.md`
- `.claude/skills/task-workflow-remote-/manual-verification-followup.md`
- `.claude/skills/task-workflow-remote-/manual-verification.md`
- `.agents/skills/task-workflow-remote-codex-/followup-routing.md` (new)
- `.agents/skills/task-workflow-remote-codex-/start-check.md` (new)
- `.agents/skills/task-workflow-remote-codex-/plan-approved-stop.md`
- `.agents/skills/task-workflow-remote-codex-/SKILL.md`
- `.agents/skills/task-workflow-remote-codex-/task-creation-batch.md`
- `.agents/skills/task-workflow-remote-codex-/upstream-followup.md`
- `.agents/skills/task-workflow-remote-codex-/risk-mitigation-followup.md`
- `.agents/skills/task-workflow-remote-codex-/manual-verification-followup.md`
- `.agents/skills/task-workflow-remote-codex-/manual-verification.md`
- `.opencode/skills/task-workflow-remote-/followup-routing.md` (new)
- `.opencode/skills/task-workflow-remote-/start-check.md` (new)
- `.opencode/skills/task-workflow-remote-/plan-approved-stop.md`
- `.opencode/skills/task-workflow-remote-/SKILL.md`
- `.opencode/skills/task-workflow-remote-/task-creation-batch.md`
- `.opencode/skills/task-workflow-remote-/upstream-followup.md`
- `.opencode/skills/task-workflow-remote-/risk-mitigation-followup.md`
- `.opencode/skills/task-workflow-remote-/manual-verification-followup.md`
- `.opencode/skills/task-workflow-remote-/manual-verification.md`
- `tests/test_integration_followup_routing.sh` (new)
- `tests/test_child_number_archives.sh` (new)
- `tests/test_integration_dependents.sh` (new)
- `tests/test_integration_start_check.sh` (new)
- `tests/test_local_dep_parity.py`
- `tests/test_plan_approved_marker_contract.sh`
- `tests/test_integration_final_merge.sh`
- `tests/test_integration_undeclared_paths.sh`
- `tests/test_create_manual_verification.sh`
- `tests/test_followup_kind_seams.sh`
- `tests/test_skill_render_task_workflow.sh`
- `tests/golden/procs/task-workflow/followup-routing-default.md` (new)
- `tests/golden/procs/task-workflow/start-check-default.md` (new)
- `tests/golden/procs/task-workflow/plan-approved-stop-default.md`
- `tests/golden/procs/task-workflow/plan-approved-stop-fast.md`
- `tests/golden/procs/task-workflow/plan-approved-stop-remote.md`
- `tests/golden/procs/task-workflow/SKILL-default.md`
- `tests/golden/procs/task-workflow/SKILL-fast.md`
- `tests/golden/procs/task-workflow/SKILL-remote.md`
- `tests/golden/procs/task-workflow/task-creation-batch-default.md`
- `tests/golden/procs/task-workflow/task-creation-batch-fast.md`
- `tests/golden/procs/task-workflow/task-creation-batch-remote.md`
- `tests/golden/procs/task-workflow/risk-mitigation-followup-default.md`
- `tests/golden/procs/task-workflow/manual-verification-followup-default.md`
- `tests/golden/procs/task-workflow/manual-verification-followup-fast.md`
- `tests/golden/procs/task-workflow/manual-verification-followup-remote.md`
- `tests/golden/procs/task-workflow/manual-verification-default.md`
- `tests/golden/procs/task-workflow/manual-verification-fast.md`
- `tests/golden/procs/task-workflow/manual-verification-remote.md`
- `tests/golden/skills/aitask-review/SKILL-default-claude.md`
- `tests/golden/skills/aitask-review/SKILL-fast-claude.md`
- `tests/golden/skills/aitask-review/SKILL-remote-claude.md`
- `tests/golden/skills/aitask-pickrem/SKILL-remote-claude.md`
- `tests/golden/skills/aitask-pickweb/SKILL-remote-claude.md`
- `aiplans/p2510_parent_integration_branch_for_child_tasks.md`
- `aidocs/gates/dependency-unblock-semantics.md`
- `aidocs/gates/ledger-driven-reentry.md`

## Verification

- `bash tests/test_integration_dependents.sh` (new): an `Implementing` integration parent
  with `build_verified`, and a standalone task depending on it. Before the gate passes →
  blocked. **Gate passed, not landed → still blocked** (must fail on the current code).
  `intent` record → blocked. After the real `final-land`, not archived → released.
  Archived → released. An undeclared parent and a closed gate release on the gate, as
  today. A malformed declaration → blocked. `deps-unblock`, its batch form and
  `ait ls` agree; `tests/test_local_dep_parity.py` gets the same case for the board and
  the minimonitor. A **declared legacy parent** with a passed blocking gate and the preview
  on releases its dependents on every surface, next to a branch-mode twin that is held.
- `bash tests/test_integration_start_check.sh` (new), through the real `aitask_pick_own.sh`:
  - explicit pick of an `after_merge` task before the landing, gates passed → refused; task
    file, lock and data branch unchanged; `--force` refused too;
  - landed, but the local target reset to before the landing (the stale-target case of
    `test_integration_final_merge.sh`) → refused as `not_in_target`; the listing, by
    design, shows it as ready; target brought up to date → claimed;
  - the same through a second clone that has the task data but not the target commit;
  - **a reused worktree whose `HEAD` predates the landing, while target and base contain
    it** → the target and `--at <base>` checks pass, `--in <worktree>` refuses; after the
    target is merged into its branch → `OK`. The same for a verification checkout;
  - archived parent; a task with several dependencies;
  - **the stops keep everything**, by running the commands of the rendered procedures on a
    task with a recorded `plan_approved` and `review_approved`, `plan_approved_at`, file
    claims, a plan, and a worktree with a commit and an uncommitted file. Resumed: task
    file, ledger, lock, claims and worktree are byte-identical. Fresh: `Ready`, marker
    stamped, lock free, the rest unchanged. Verification: checklist unchanged;
  - **the previous status is the real one**: a real claim of an `Implementing` task prints
    `PRIOR_STATUS:Implementing` (own lock, dead session, `--force` over another holder), of
    a `Ready` one `PRIOR_STATUS:Ready`; a second claim in the session does not change the
    choice. Driven with the handoff values of the rendered `aitask-pick` (`Ready`) and
    `aitask-resume`: an in-flight task whose checkout is refused keeps status, lock and
    approvals on both routes. Control: with the caller's literal alone, the pick route
    would choose the fresh stop;
  - **a dependency that arrives with the claim's own sync**, target containing the landing
    and the execution checkout not: `--checkout .` refuses, and nothing is claimed; without
    the option the claim succeeds (control). The same for the sync under `--expect-status`;
  - rendered text, all profiles and the three remote trees: the `IMPLEMENT` list names the
    check after the fork block and before attribution; Step 7 has it on the plain, reused
    and integration routes; every
    `aitask-pickrem` claim passes `--checkout .`; no refusal leads to `task-abort.md` or to
    a headless abort;
  - gate closed, or legacy → claimed as today; a dependency that never mentions integration
    → claimed without starting the helper;
  - a listing of many dependents runs no Git probe per row (counted with a `git` wrapper).
- `bash tests/test_integration_followup_routing.sh` (new):
  - every kind → its default; `--blocks-origin` never offers `after_merge`; unknown kind
    and broken declaration → exit 1;
  - `NONE` for gate closed, undeclared parent, standalone task and parent id; `LANDED` for
    a landed parent that is active, and for one that is archived; `LANDED_NOT_HERE` for
    a stale target;
  - origin active → a dependency; archived loose and archived in a bundle → no dependency,
    named in the description. All three are really created and `deps-blocking-scan` is read
    afterwards. Missing, unreadable, two different records, or archived but not `Done` →
    refused;
  - **a completed origin bundled by `ait zip-old` between routing and creation** → the child
    is created and not blocked; an origin archived in between → the second reading drops
    the dependency;
  - the command blocks are taken from the rendered `task-creation-batch.md` and run with
    the parameters of the QA, "after" mitigation and review callers: `depends` in the
    created file is the parent, and the scan lists the task as blocked;
  - QA after landing, parent active and parent archived: the standalone form is created and
    anchored; the old child form is refused (control);
  - a mixed review (the example above): three tasks in the right places, and only the
    unblocked ones eligible for handoff;
  - a failed check of a verification child creates a child bug task; a carry-over depends
    on the parent and leaves `children_to_implement` empty; the final merge is then allowed;
  - `--depends-on` with `--parent` and with `--related`.
- `bash tests/test_child_number_archives.sh` (new): highest child only in the numbered
  bundle, the `.tar.gz` twin, a legacy bundle, or loose; an unreadable bundle refuses both
  creation routes and writes nothing. The bundled cases must fail on the current code.
- `tests/test_integration_final_merge.sh`, group `children`: archive a child, approve,
  `ait zip-old`, create and archive another → a new id, and the old approval answers
  `CHILDREN_CHANGED`; two different archived files with one id → refused; one child loose
  and bundled → accepted.
- `tests/test_integration_undeclared_paths.sh`, extended in the pre-phase: the
  transcript is the same with the preview on and off, before and after the change.
- Existing: `test_plan_approved_marker_contract.sh` (extended: `code_unavailable` stamps),
  `test_resource_admission*.sh`, `test_followup_kind_roundtrip.sh`, `test_followup_kind_seams.sh`,
  `test_skill_render_task_workflow.sh`, `test_archive_carryover*.sh`,
  `test_verification_followup*.sh`, `test_create_manual_verification*.sh`,
  `test_pick_own_*.sh`, `test_lock_*.sh`, `test_crash_recovery_pid_anchor.sh`,
  `test_change_surface.sh`, `test_task_sync_recovery.sh` (they read the claim's output),
  `test_parallel_child_create.sh`, `test_integration_*.sh`, `test_dependency_unblock.sh`,
  `test_deps_unblock_batch.sh`, `test_gate_ledger*.sh`, `test_gate_stale_witness_parity.sh`;
  then `bash tests/run_all_python_tests.sh`.
- `./.aitask-scripts/aitask_skill_verify.sh`; `shellcheck` on the touched scripts.

**Out of scope:** the same "bundled origin blocks forever" problem for *undeclared*
follow-ups exists today and stays; I will offer it as a separate task at the end. A
standalone task made after the landing carries no dependency, so in a stale checkout only
the ordinary remote drift check warns, as for any task on `main`.

Then Step 9 (Post-Implementation) of the task workflow: commit by path, archive, push task data.

## Risk

### Code-health risk: medium
- Child numbering changes for every project: an archive bundle that cannot be read now refuses child creation, where it was silently skipped before · severity: medium (residual — the normal numbering paths are pinned by inline pre-phase pin_undeclared_spawns) · → mitigation: inline pre-phase pin_undeclared_spawns
- Seven spawn sites, three pick routes and three rendered trees change together; a missed branch could alter ordinary, undeclared tasks · severity: low (residual — addressed by inline pre-phase pin_undeclared_spawns) · → mitigation: inline pre-phase pin_undeclared_spawns
- The claim script gains a refusal; an error there could stop ordinary picks · severity: medium (it runs only for a dependency on a declared parent; the start-check test covers ordinary, legacy and gate-closed claims) · → mitigation: none
- The shared release rule for dependents changes, and every listing reads it; an error could hold back ordinary tasks · severity: medium (only upstreams that declare integration take the new branch; parity and undeclared-parent tests cover it) · → mitigation: none

### Goal-achievement risk: low
- The route depends on an agent's judgement of "part of the feature" against "ordinary follow-up"; render tests cannot show that the text leads to the right recommendation · severity: low (residual — addressed by inline post-phase trial_routing_judgement; the user confirms every asked route) · → mitigation: inline post-phase trial_routing_judgement

### Planned mitigations
- timing: pre-phase | name: pin_undeclared_spawns | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: undeclared tasks and child numbering changing by accident | desc: Extend the undeclared-parent transcript test with the spawn sites and child numbering, green on the unmodified code first
- timing: post-phase | name: trial_routing_judgement | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: misjudged routes | desc: Trial the final routing text with fresh agents on about eight sample follow-ups and reword until the committed text passes

## Post-Review Changes

### Change Request 1 (2026-12-29 13:20)
- **Requested by user:** five concerns from a review of the diff. All five were reproduced and fixed. Each has a regression that fails on the reviewed code.
- **Changes made:**
  1. *Parent as origin.* A failed check of a verification child that verifies the parent itself created a child depending on that parent: a deadlock. `followup-route` now answers `origin=parent:<id>`; the bug task gets no dependency, names t<id> as its origin and says why.
  2. *Automatic sibling dependency.* With the new numbering, the previous child can be one that is only in a bundle, which blocks for good. `aitask_create.sh` leaves the automatic dependency out when that child is positively `Done` there (`child_done_in_bundle`). Explicit dependencies, and predecessors that are active or loose, behave as before.
  3. *Unusual `depends` spellings.* The cheap check before a claim reads only the framework's own form, one line of plain ids. Everything else that could be a `depends` key or list (escapes, other number formats, a quoted, merged or repeated key) goes to the YAML reader.
  4. *Check before an integration child's cut.* `integration-child.md` runs the start check before `ensure` creates the integration worktree (base: `drift_base=`) and before a child's own worktree is cut (base: the integration branch).
  5. *Origin identity.* An origin is validated in every case, `--blocks-origin` included. An active task whose id is also archived under another name is refused; the same name in both places is a task on its way to the archive.
- **Files affected:** `aitask_integration.sh`, `aitask_create.sh`, `aitask_verification_followup.sh`, `lib/integration_fields.sh`, `task-workflow/integration-child.md` and `start-check.md` with their rendered copies, `tests/test_child_number_archives.sh`, `tests/test_integration_followup_routing.sh`, `tests/test_integration_start_check.sh`.
- `followup-routing.md` did not change, so the trial of its text still holds.

### Change Request 2 (2026-12-29 16:35)
- **Requested by user:** two concerns from a second review of the diff. Both were reproduced and fixed, with regressions that fail on the reviewed code.
- **Changes made:**
  1. *Unreadable parent.* `integration_frontmatter_unmentioned` answered "never mentions integration" for a file that cannot be read, so a claim and a failed check took the ordinary route while the full helper refused. It now answers "unknown", and the callers ask the helper, which refuses. Fixed in the shared function, so the landing check and child creation follow the same rule; a missing file still has no keys. The claim's own task file gets the same check.
  2. *Handoff of one review task.* `aitask-review` Step 6 derived `is_child` from how the tasks were created. It now reads `is_child`, `parent_id` and `parent_task_file` from the id of the selected task, so a single direct child of an integration parent is handed over as a child.
- **Files affected:** `lib/integration_fields.sh`, `aitask-review/SKILL.md.j2` and its three goldens, `tests/test_integration_followup_routing.sh`, `tests/test_integration_start_check.sh`.

## Final Implementation Notes

- **Actual work done:** All seven steps and both inline mitigation phases, as planned.
  - Child numbers and archived identity use one reader, `archive_family_records` (`lib/archive_utils.sh`). An archive that cannot be read refuses child creation. Two different archived records with one id are an error in the resolver.
  - The frontmatter classifier moved from the shell heredoc to `lib/integration_state.py`. `gate_ledger.py` holds the dependents of an integration parent until its record says `landed` (`BLOCKED`, pending `integration_landing`). `ait ls`, board and minimonitor get this through the shared resolver.
  - `aitask_integration.sh` has two new verbs, `start-check` and `followup-route`. `aitask_pick_own.sh` runs the start check after each of its syncs, prints `NOT_AVAILABLE:` and `PRIOR_STATUS:`, and accepts `--checkout <dir>`.
  - New procedures `followup-routing.md` and `start-check.md`. Wired into the four follow-up procedures, `aitask-qa`, `aitask-review`, `aitask-pickrem`, `aitask-pickweb`, Step 4, Step 7 and Re-entry Routing. The three shell sites take the default and print it.
- **Deviations from plan:**
  - `--checkout` and the check after the second sync live in one function, `claim_start_check`.
  - A check that fails without an answer refuses as `NOT_AVAILABLE:-|||unreadable`, so callers parse one shape.
  - The routing command is repeated before `after_merge` creations too, not only before `child` ones, because the parent can land while the question is open.
- **Files added during implementation:** `.aitask-scripts/lib/dep_resolution.py` (passes the task file's path to the release rule, for the legacy exemption); `tests/test_workflow_end_banner_contract.sh` (pins the number of `outcome=unchanged` sites; Step 4 has one more); `task-workflow/integration-child.md` with its three goldens and three remote copies (the check before a cut, change request 1).
- **Issues encountered:**
  - The first version of the duplicate check matched an empty archive listing against itself, and refused families without archived children. Found by the resolver suite, fixed.
  - The Stopped-banner contract found three new exits that did not name the banner and its outcome.
  - Tests that read the rendered, git-ignored skill directories can see stale text until something renders them again.
- **Key decisions:**
  - The previous status comes from the claim, read under the lock. The calling skills pass the literal `Ready`.
  - A refusal is a stop and never enters `task-abort.md`. A resumed task's state is not written at all.
  - Listings read the landing record only; the commit itself is checked where work starts.
- **Trial of the routing text** (`trial_routing_judgement`): two rounds with two fresh read-only agents each, without the expected answers.
  - Round 1, 11 samples: every route as expected. The agents were unsure about "a defect that a user of the feature would meet" (a leftover temp folder), about which checks can wait, and about the undefined "standalone form". Reworded these, and the review text for priorities, names and the handoff question.
  - Round 2, on the exact committed text of `followup-routing.md`, 13 samples (new: a check of taste, and a docs gap about code already on `main`; both must move away from their default): both agents gave the expected route and `deps` for all 13, and offered only the unblocked review task. Results: stress test, leftover temp folder, unit test gap, check of taste, optional cleanup → `after_merge`; missing header row, layout check, blocking measurement, no PDF written, lost cell text → `child`; CSV bug, CSV docs gap, old settings crash → `standalone`.
- **Documentation review:** No user documentation changed (t2510_10 owns it). Two contributor documents were changed and reviewed: `aidocs/gates/dependency-unblock-semantics.md` (new section on the landing condition) and `aidocs/gates/ledger-driven-reentry.md` (new stop reason; two outdated lists corrected). Both: `level=findings:1` (no `depth` field; left, as in almost all of `aidocs/`), `prose=findings:1` (older passages; left, not this task's text), `reader=not-run(untagged)`, `claims=ok` against the implementation.
- **Upstream defects identified:**
  - `aitask_verification_followup.sh:262 — a failed-check follow-up of an ordinary task depends on its origin even when that origin is already bundled by ait zip-old; the resolver reads loose files only, so the new task stays blocked for good`
- **Existing defect, already listed in t1281 (no new task; the user chose not to send a note):** `lib/skill_template.py:300 — every rendered file is written through the fixed name <file>.tmp, so two concurrent renders of one profile take each other's temporary file and one of them fails (seen as a silent stop of test_skill_render_aitask_qa.sh; reproduced with six parallel renders)`
- **Notes for sibling tasks:**
  - Use `lib/integration_state.py` for every frontmatter-only question, and `aitask_integration.sh` for anything that needs Git.
  - A new spawn site calls `followup-route` before it writes anything, treats a non-zero exit as "create nothing", and asks again right before a `child` creation.
  - A child follow-up depends on its origin only while that is active: `done:<id>` in `origin=` means leave the dependency out.
  - Parse a claim's output by prefix. `CLAIM_UNCOMMITTED:` still comes directly before `OWNED:`; `PRIOR_STATUS:` comes before both.
