---
priority: high
effort: medium
depends: []
issue_type: feature
status: Implementing
labels: [task_metadata, sitrep]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2525
implemented_with: claudecode/opus5_6
created_at: 2026-12-14 10:35
updated_at: 2026-12-24 15:29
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
- **`priority_verified_at: YYYY-MM-DD HH:MM` in the frontmatter** (added
  2026-12-24): when the user last confirmed this priority. Only the verb that
  records a user decision sets it, in the same write as `priority` and the reason
  kinds. An agent recommendation never does. It is a date, not a flag, because
  priority is relative and ages, and because `ait stats` (t2525_7) needs to know
  when a task became verified.
- **One shared state reader** (bash and Python, one source) that every consumer
  uses (t2525_6, t2525_7, t2525_8):
  - `verified` — a valid `priority_verified_at`;
  - `unverified` — no date and a `followup_kind`;
  - `assumed` — no date and no `followup_kind`. Existing tasks are not stamped
    in bulk, since that would claim a check nobody made.

  A malformed date is never read as `verified`.
- **Verified and up to date are separate facts.** The state above says whether the
  user decided. Whether the assessment behind it still matches its basis is the
  staleness check of t2525_5. A stale basis marks the assessment out of date and
  offers a refresh; it never turns a user decision back into `unverified`.
- **A separate store for the history**, keyed by task id: an append-only list
  of dated entries. Each entry records: timestamp, the priority before and
  after (an entry may leave it unchanged), the reason kinds, a short
  plain-language explanation, and **who it came from — an agent recommendation
  or a user decision** (the two must never be confused; a recommendation the
  user has not confirmed is not a decision). An entry also records what the
  assessment was based on, so staleness can be decided by code (t2525_5
  defines that basis; t2525_2, t2525_3 and t2525_4 consume it).
- **One locked writer** and a read verb. The verb that records a user decision
  is the only route that also changes `priority` (and the reason kinds) in the
  task file, through `aitask_update.sh` and a path-scoped task commit; the
  history entry and the task-file change must not drift apart (decide and state
  the order and the recovery when the second step fails).

- **Two sessions at once.** The user can answer about the same task in two places. A
  caller passes the record state it read, and the user-decision verb refuses when
  another decision landed since, naming it, so the caller can show it and ask again.

## Decisions already taken (see the parent task)

- Storage is split: current priority + reason kinds in the frontmatter, full
  history in a separate store. All-in-the-task-file was rejected.
- Fixed kinds AND free text AND dated history — all three.
- Future reassessments must consider previous user reasoning: the read verb
  must make the earlier user decisions easy to fetch.

- `priority_verified_at` is a frontmatter field, not a gate (reasons in the
  parent's 2026-12-24 extension).
- **A user editing the priority by hand counts as verifying it** (user,
  2026-12-24). The board's priority edit goes through the user-decision verb, so
  it sets `priority_verified_at` and adds a history entry. A change that is not a
  user decision clears the date.

## Points the plan must settle

- How a hand edit is told apart from an agent's `ait update --priority`, and what
  a hand edit records as its reason (it may have none). An edit made in a text
  editor is invisible to code: say what the state reads then.
- Sync conflicts: `priority`, the reason kinds and the date must resolve as one
  group, so that a merge never pairs one side's date with the other side's level
  (compare the `integration_*` group in `aitasks_extension_points.md`).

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

- After a user decision the state reads `verified`; after a recommendation alone
  it is unchanged.
- Reason kinds can be set and updated on a task; an unknown kind is refused.
- Recording a user decision updates the task file and appends a history entry;
  recording an agent recommendation appends an entry and leaves the task file
  untouched.
- The history of an archived task is still readable.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-24T13:29:22Z status=pass attempt=1 type=human
