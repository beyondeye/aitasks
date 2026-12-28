---
priority: medium
effort: medium
depends: [t2525_3]
issue_type: feature
status: Ready
labels: [sitrep]
gates: [risk_evaluated]
folded_tasks: [2661]
anchor: 2525
created_at: 2026-12-14 10:35
updated_at: 2026-12-28 16:17
---

## Goal

Run the assessment of t2525_5 over scoped sweeps of the pending backlog, and give
sitrep a shortcut for one named task.

## What to build

- **One task on request**: only the sitrep shortcut taking a task id. The
  capability itself is `/aitask-priority <id>` (t2525_5, since 2026-12-24), and
  the shortcut runs that skill's procedures.
- **Scoped sweep**: a shortcut that assesses a set of pending tasks selected
  by label, task family (anchor / parent), age, or relevance to current work
  (related to what is in flight or to a ranked direction). Scopes combine.
  Tasks with `issue_type: manual_verification` are left out unless the scope asks for
  them, as in t2525_5.
- **Skip what is decided**: a `verified` task is not asked about again. Those
  verified long ago are offered as a separate group, by the age of
  `priority_verified_at` (parent task, "One decision, whichever route it came
  from"). A sweep over a trail uses t2525_9.
- **Reuse**: a pending question that passes the freshness check of t2525_2 is
  reused; one that is out of date is assessed again. The sweep reports how many were
  reused / refreshed / new. Results the user does not answer become pending questions
  of the same kind; nothing else is stored.
- **Presentation**: significant priority changes first (largest level
  difference, then uncertainty and preference-dependence as in child 2);
  unchanged ones summarised in one line. Decisions go through the same
  walk-through and the same `ait update` flags — no second apply path. Each task in a sweep
  is assessed by the procedure of t2525_5.

## Decisions already taken (see the parent task)

- Coverage is follow-ups + any task on request + scoped sweeps.
- Never apply a priority without a confirmation, sweeps included.

## Points the plan must settle

- **Cost bound.** A sweep reads many tasks: require a scope or an explicit
  "all", show the candidate count before starting, and cap or batch the run.
  Consider delegating per-task reading to subagents and what that does to the
  quality of "relevance to current work".
- **Selection is code**: one helper resolves a scope to task ids (reuse
  `aitask_ls.sh` / existing backlog view helpers; do not write a parallel
  scanner). "Relevance to current work" needs a definition code can compute
  (relations store, shared anchor, shared labels with in-flight tasks) —
  evidence for the agent, not a verdict.
- Overlap with `aitask-backlog-roadmap` and t1569 (ranking the follow-up
  backlog into a trail): the roadmap ranks what to pick up next; this sets the
  priority field with the user's reasoning. State how the two feed each other
  (the roadmap should read the reasoned priority; a sweep may take a roadmap
  trail as its scope) and avoid duplicating the ranking logic. The roadmap uses
  `priority` only as a last tie-break because it is mostly a creation default
  (`aidocs/framework/background_work_roadmap.md`, "Scoring"). Decide here whether
  a `verified` priority should count for more; no other child owns that change.
- Child tasks and tasks in other registered projects: in or out of scope.

## Acceptance

- The shortcut assesses one named task with the same result as
  `/aitask-priority <id>`, and a decision made there closes any pending question.
- A sweep scoped by label assesses only matching pending tasks, reuses pending
  questions that pass the freshness check, and lists the largest changes first.
- No task file changes without a per-task or explicit batch confirmation.

## Merged from t2661: named priority lookup without full survey


## Origin

Review finding on t2525_2, kept out of that change on purpose.

## Problem

`aitask_priority.sh pending <id>...` runs the complete `survey()` of
`.aitask-scripts/lib/priority_pending.py` and judges every harvested follow-up to answer for the
named ones. Measured on this repository on 2026-12-28: 103 to 105 task lookups and about 0.4 s for
one task. The call runs directly before every priority question, and a backlog sweep (t2525_4) would
repeat it far more often.

## Proposed change

An optional set of requested ids that is applied before `_judge`. Discovery (banners, created lines,
review items, open questions) and the eligibility rules stay shared, so a named lookup cannot
disagree with the full survey. Without the argument nothing changes: `--summary`, `--questions`,
`--batch` and the plain listing still judge everything.

## Verification

- For every follow-up in a store, the named answer equals its line in the full survey, in all five
  states, and also for a dismissed question and for a task that is no follow-up.
- The number of task lookups for one id no longer grows with the number of follow-ups.

## Folded Tasks

The following existing tasks have been folded into this task. Their requirements are incorporated in the description above. These references exist only for post-implementation cleanup.

- **t2661** (`t2661_named_priority_lookup_without_full_survey.md`)

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2590** id=2026-12-21T14:44:22Z.346bbb973708fd4ded16e1f1 from=t2590 at=2026-12-21T14:44:22Z base=b5abe3ffbd6036f8f2aa373ef757f08e45a898fb base_branch=main dirty=yes host=omg16
>
> | Advisory cross-reference to t2590 (sitrep guided TUI and agent workflow redesign). Its task view anticipates a contextual action for assessing the selected task and a separately labelled sweep with visible scope. Your task owns both operations and their reuse of t2525_2's confirmation flow. The redesign can use the same shortcuts and scope checks, with task selection advice and priority changes clearly distinguished for the user.

> **✉ note:t2525_2** id=2026-12-28T13:16:59Z.0cf2281746d5183c48dde6d5 from=t2525_2 from_verified=yes at=2026-12-28T13:16:59Z base=0f5d47278df55e7a5269e2b5221c00cbe950ec12 base_branch=main dirty=yes host=omg16
>
> | Context from t2525_2, landed as 0f5d47278 (advisory; check against the code).
> | 
> | - The pending question and the freshness check your "Reuse" point refers to are in
> |   `.aitask-scripts/lib/priority_pending.py`, verbs `pending`, `keep` and `settle` of
> |   `aitask_priority.sh`. `aitask-priority/assess.md` already asks `pending <ids>` first, so any
> |   caller of that procedure reuses a valid stored assessment.
> | - The check directly before each question lives only in `aitask-priority/ask-and-save.md` and covers
> |   every stored assessment. An unanswered sweep result that you store with `keep` is covered too.
> | - One pass assesses at most 10. `next_batch()` alternates between unassessed and out-of-date ones,
> |   oldest first. It knows harvested follow-ups only; a sweep over other tasks needs its own selection.
> | - `keep` refuses confirmed tasks, manual verification tasks and dismissed questions.
> | - `pending <id>` judges every harvested follow-up to answer for one task (103 lookups, 0.4 s on
> |   2026-12-28). t2661 is the task for a filter; a sweep would gain most from it.
> | - `--named` must hold every task whose status could change the result. In the trials, siblings of one
> |   batch that name each other were assessed again after the first answer. Larger sweeps meet that more.
