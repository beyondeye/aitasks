---
priority: medium
effort: high
depends: []
issue_type: feature
status: Ready
labels: [task-workflow, worktree, git]
anchor: 600
created_at: 2026-12-13 12:39
updated_at: 2026-12-13 12:39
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

## Relevant files

- `.claude/skills/task-workflow/SKILL.md` (Step 5, Step 7 fork, Step 9,
  Re-entry Routing branch resolution)
- `.claude/skills/task-workflow/planning.md` (child creation, plan header)
- `.claude/skills/task-workflow/merge-broker.md`,
  `.aitask-scripts/aitask_merge_task.sh`
- `.claude/skills/task-workflow/merge-target-sync.md`,
  `.claude/skills/task-workflow/remote-drift-check.md`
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
- Tasks without the declaration behave exactly as today.
