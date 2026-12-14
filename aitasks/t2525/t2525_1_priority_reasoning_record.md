---
priority: high
effort: medium
depends: []
issue_type: feature
status: Ready
labels: [task_metadata, sitrep]
gates: [risk_evaluated]
anchor: 2525
created_at: 2026-12-14 10:35
updated_at: 2026-12-14 10:35
---

## Goal

Give a task's priority a recorded reason and a history, so a level is never a
bare word and a later reassessment can see why it was set.

## What to build

- **Reason kinds in the task frontmatter**: a new list field holding one or
  more values from a small fixed vocabulary (starting set to refine in the
  plan: edge case, blocks work in flight, correctness risk, cleanup,
  user-facing, enables planned work). Several kinds per task are allowed.
  Single source of truth for the vocabulary in code (bash + Python mirror, as
  `lib/followup_kinds.py` does for `followup_kind`); orthogonal to
  `issue_type` and `followup_kind`.
- **A separate store for the history**, keyed by task id: an append-only list
  of dated entries. Each entry records: timestamp, the priority before and
  after (an entry may leave it unchanged), the reason kinds, a short
  plain-language explanation, and **who it came from — an agent recommendation
  or a user decision** (the two must never be confused; a recommendation the
  user has not confirmed is not a decision). An entry also records what the
  assessment was based on, so staleness can be decided by code (child 2 and 4
  define and consume that basis).
- **One locked writer** and a read verb. The verb that records a user decision
  is the only route that also changes `priority` (and the reason kinds) in the
  task file, through `aitask_update.sh` and a path-scoped task commit; the
  history entry and the task-file change must not drift apart (decide and state
  the order and the recovery when the second step fails).

## Decisions already taken (see the parent task)

- Storage is split: current priority + reason kinds in the frontmatter, full
  history in a separate store. All-in-the-task-file was rejected.
- Fixed kinds AND free text AND dated history — all three.
- Future reassessments must consider previous user reasoning: the read verb
  must make the earlier user decisions easy to fetch.

## Points the plan must settle

- Which store (compare the relations store on its own branch —
  `aidocs/framework/task_relations.md` — with `ait artifact` and a task-data
  directory). The history is NOT derivable, unlike the cached description of
  t2524: it holds user decisions, so it must be committed and survive
  archival of the task (decide what happens to it at archival and when a task
  is folded into another).
- Read `aidocs/framework/aitasks_extension_points.md` for adding a frontmatter
  field: every reader/writer, board display, `ait ls` filtering, `seed/`,
  docs, `CLAUDE.md` task format block.
- Text in the history is agent- or user-written: untrusted when rendered.

## Acceptance

- Reason kinds can be set and updated on a task; an unknown kind is refused.
- Recording a user decision updates the task file and appends a history entry;
  recording an agent recommendation appends an entry and leaves the task file
  untouched.
- The history of an archived task is still readable.
