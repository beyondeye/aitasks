---
priority: medium
effort: high
depends: []
issue_type: feature
status: Ready
labels: [task-workflow, worktree, git]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 4a36c12bb96d.681bafac2cb9.d73bba2fc21f
children_to_implement: [t2510_3, t2510_4, t2510_5, t2510_6, t2510_7, t2510_8, t2510_9, t2510_10, t2510_11, t2510_12]
anchor: 600
created_at: 2026-12-13 12:39
updated_at: 2026-12-21 18:11
---

Let a parent task that splits into children own one integration branch. Each
child's work lands on that branch, and the branch is merged into the parent's
output branch (normally `main`) once, after the last child is done.

## Why

Some work must reach `main` all at once or not at all. t600, the Hugo/Docsy
upgrade, is the first case: other tasks keep editing website pages and running
`check_links.py --build` from the main checkout, so `main` must never hold a
partly upgraded toolchain. If t600 is split into children, nothing in the
framework today collects their work and keeps it off `main` until the whole
upgrade passes.

## What the framework does today

- **Per task:** a worktree (`create_worktree`) plus a base and an output branch
  (`base_branch` / `output_branch` in profiles), recorded in the plan header as
  `Base branch:` / `Output branch:` / `Worktree:`. A resumed session reads them
  from the header, not from the profile.
- **Parents never fork:** the branch and worktree are cut at the top of Step 7,
  after plan approval, so a parent that splits into children never gets one.
- **Children choose alone:** each child resolves its own base and output branch.
  Nothing makes it inherit anything from its parent.
- **Merges happen in the main checkout:** Step 9 runs `aitask_merge_task.sh begin`
  in the shared repo root, which checks out the output branch there and merges
  the task branch.
  - If a child's output branch were a shared integration branch, every child's
    Step 9 would switch the main checkout, which every concurrent session uses,
    onto that branch.
  - `begin` also stops with `DIRTY_TREE` when any tracked file in the root has
    uncommitted changes, which is the usual state while other sessions work.
- **Nothing merges at the end:** when the last child is archived, the parent is
  archived too, but that is a metadata step only. No step merges an
  integration branch into the parent's output branch.

## What to build

1. **Declare it.** A parent records that its children share an integration
   branch, and which branch it finally merges into. Decide where this lives
   (plan header, parent frontmatter, or both), in line with how `Base branch:`
   and `Output branch:` are read on resume.
2. **Cut the branch once.** It is cut from the parent's base when the children
   are created or when the first child starts. Re-picking a child or resuming
   never cuts it again.
3. **Children inherit it.** A child of such a parent uses the integration branch
   as its base and its output, whatever the profile says. Show it in the child's
   plan header. When the child's own profile or answers would choose a
   different branch, the parent's declaration wins, and the workflow says so.
4. **Merge children without touching the main checkout.** A child's Step 9 must
   not check out the integration branch in the shared root. Options to weigh:
   - merge inside a dedicated integration worktree;
   - a fast-forward or `fetch`-style ref update, where the history allows it;
   - a merge done in a temporary worktree.

   Keep the merge mutex and the verdict vocabulary of `aitask_merge_task.sh`.
5. **Final merge, gated.** After the last child is archived, offer one merge of
   the integration branch into the parent's output branch. It runs only when:
   - every child is Done;
   - the integration branch contains current `main` (sync first);
   - the parent's acceptance checks pass on that merged result.

   It runs under the same mutex and `DIRTY_TREE` rules as Step 9. When the
   root is dirty, the parent stays in flight and can be resumed for the merge,
   never stashing or committing other sessions' files.
6. **Make it visible.** The board and monitor should show that a parent's work
   is on an integration branch that has not landed yet, so archived children do
   not read as "on main".
7. **Docs and other agents.** Document the mode in the task-workflow docs and
   the profile reference. Port the skill changes to the Codex and OpenCode trees
   in follow-up tasks, as CLAUDE.md requires.

## Design decisions to settle in planning

This changes the core task-workflow procedure, not one step of it. The
decisions below each come with a recommended answer. Planning confirms or
overturns each one with the user before any code is written, and records the
result in the plan. If the result is too large for one task, split it into
children along these decisions.

### D1. How a child finds its parent's integration branch

The child must find the branch on its own, at pick time and again on every
resume, without anyone retyping a branch name.

- **Where the declaration lives.** Recommended: in the **parent's frontmatter**,
  as a single source, e.g. `integration_branch:` plus `integration_target:`.
  It is written when the parent is split, or set on the parent beforehand.
  Children look it up from the parent; it is never copied into each child's
  frontmatter, so children created later inherit it too and nothing goes stale.
  A new frontmatter field: follow `aidocs/framework/aitasks_extension_points.md`.
- **Where the lookup runs.** Recommended: one helper, e.g.
  `resolve <task_id>` printing `INTEGRATION:<branch>|<target>|parent=<id>` or
  `NONE`, called in exactly two places:
  - Step 5, **before** the profile's `create_worktree` / `base_branch` /
    `output_branch` are read;
  - Re-entry Routing's branch resolution.

  No other step re-derives it.
- **Precedence.** Recommended: the parent's declaration beats the profile and
  any interactive answer, and the workflow displays that it did, e.g.
  "Parent t600 declares integration branch X; using it as base and output".
- **What the plan header records.** The child's plan header records the
  branch as `Base branch:` / `Output branch:`, plus a marker naming the parent,
  so a resume under another profile keeps the mode.
- **Header and parent disagree on resume.** This happens when the declaration
  was removed or changed since the child was planned. Recommended: stop and
  ask; never pick one silently.
- **Where the child's code is written.** The main checkout stays on `main`, so a
  child can never work on "the current branch" there. Decide between:
  - **(a)** each child gets its own worktree cut from the integration branch,
    and is merged into it inside a dedicated **integration worktree**, which
    owns that branch, so the shared root's `DIRTY_TREE` state does not matter;
  - **(b)** children work directly in the one integration worktree, with no
    per-child branch and no per-child merge.

  Recommended: (a), because it is the only one that supports parallel children
  (`no_sibling_dep`). (b) is simpler if parallel children are ruled out.
- **Cross-repo children.** Children assigned to another repository cannot share
  this branch. Recommended: refuse the combination at split time, with a clear
  message.

### D2. Follow-ups spawned while a child is in flight

Steps 8b (upstream defect), 8c (manual verification) and 8d (risk mitigation),
the QA and review skills, verification failures and carry-overs can all create
tasks while a child is being finished. Where such a task's code lands depends
on what it is about:

- **About code that exists only on the integration branch**: manual
  verification of the child's change, a mitigation of a risk in it, or a fix
  for a failed check of it. This cannot land on `main` before the final merge,
  because the code it touches is not there yet.
- **About code already on `main`**: for example an upstream defect in an
  unrelated helper. This should land on `main` on its own and not wait for the
  integration.

Recommended:

- **Integration-only follow-ups become new children of the integration
  parent.** They then inherit the branch through D1, and the final merge's
  "every child Done" condition waits for them. This reuses existing machinery
  instead of adding a second membership field.
- **Follow-ups about code on `main` stay standalone** and land on `main`.
- **Follow-ups that must touch integration code but must not block the final
  merge** (nice-to-haves) are standalone tasks that `depend` on the parent.
  They are picked after the final merge has landed, so they work on `main`.
- **Each spawn site offers the three routes,** with a default by kind:
  `manual_verification`, `risk_mitigation` and `verification_failure` default to
  child; `upstream_defect` defaults to standalone. The user can override.
  Every spawn site uses one shared routing helper, so no site carries its own
  copy of the rule.
- **Child numbering.** A follow-up added as a child takes the next free child
  number, never an in-between one. Decide its sibling dependency: it normally
  depends on the child that spawned it.

### D3. When the parent is archived

Today `aitask_archive.sh` archives the parent automatically when its last child
is archived (`PARENT_ARCHIVED:`). That is a metadata step only: with an
integration branch, it would mark the parent Done while its work is still off
`main`.

Recommended: for an integration parent, archiving the last child leaves the
parent in flight. The parent is archived only by its own final-merge step (item
5 above), after the merge has landed.

## Relevant files

- `.claude/skills/task-workflow/SKILL.md` (Step 5, Step 7 fork, Step 9,
  Re-entry Routing branch resolution)
- `.claude/skills/task-workflow/planning.md` (child creation, plan header)
- `.claude/skills/task-workflow/merge-broker.md`,
  `.aitask-scripts/aitask_merge_task.sh`
- `.claude/skills/task-workflow/merge-target-sync.md`,
  `.claude/skills/task-workflow/remote-drift-check.md`
- `.claude/skills/task-workflow/upstream-followup.md`, `manual-verification-followup.md`,
  `risk-mitigation-followup.md`, `task-creation-batch.md` (follow-up routing, D2)
- `aidocs/framework/aitasks_extension_points.md` (new frontmatter field, D1)
- `.aitask-scripts/aitask_task_worktree.sh`, `aitask_plan_externalize.sh`,
  `aitask_archive.sh` (parent archival when the last child finishes)
- `.claude/skills/task-workflow/profiles.md`

## Acceptance criteria

- A parent with an integration branch can have children implemented one after
  another, each landing on the integration branch.
- The main checkout's branch never changes, and nothing lands on `main` until
  the final merge.
- The final merge runs only after every child is Done and the parent's checks
  pass on a branch synced with `main`. A dirty root leaves the parent in flight
  and resumable.
- Resuming a child or the parent in a later session, under a different profile,
  keeps the integration-branch behaviour.
- Tests cover inheritance, the child merge that leaves the root untouched, the
  gated final merge, and the dirty-root refusal.
- A child picked or resumed under any profile finds the parent's integration
  branch through the one resolver (D1), and says so. A header that disagrees
  with the parent stops the workflow instead of choosing silently.
- A follow-up spawned while a child is in flight is routed by D2:
  - an integration-only follow-up becomes a child, and the final merge waits
    for it;
  - a follow-up about code on `main` lands on `main`;
  - a non-blocking follow-up waits for the merge through its `depends`.
- The parent is not archived until its final merge lands (D3).
- Tasks without the declaration behave exactly as today.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2542** id=2026-12-17T22:03:22Z.41a19dea91804a3a158bcb50 from=t2542 at=2026-12-17T22:03:22Z base=8aa0e8148490c61bbdeceac794d6b11deab13588 base_branch=main dirty=yes host=omg16
>
> | Coordination from t2542: t2542_2 plans the generic `--in-worktree <path>` broker option, which t2510_4 needs (note sent to t2510_4). It is subject to t2542_1's decision gate, so check t2542's status before depending on it.
