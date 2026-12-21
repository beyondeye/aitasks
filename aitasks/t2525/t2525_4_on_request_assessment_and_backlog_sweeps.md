---
priority: medium
effort: medium
depends: [t2525_3]
issue_type: feature
status: Ready
labels: [sitrep]
gates: [risk_evaluated]
anchor: 2525
created_at: 2026-12-14 10:35
updated_at: 2026-12-14 10:35
---

## Goal

Extend the follow-up assessment of child 2 from "follow-ups of a harvested run"
to any task the user names and to scoped sweeps of the pending backlog.

## What to build

- **One task on request**: a sitrep shortcut taking a task id — plain-words
  description, recommended priority with reasoning, then the same
  confirm-to-apply question as the walk-through. This is the direct
  replacement for asking "what is this task about, in simple words, and what
  is its actual priority?" by hand.
- **Scoped sweep**: a shortcut that assesses a set of pending tasks selected
  by label, task family (anchor / parent), age, or relevance to current work
  (related to what is in flight or to a ranked direction). Scopes combine.
- **Reuse**: an existing assessment whose basis is still valid is reused, not
  regenerated; a stale one is refreshed. The sweep reports how many were
  reused / refreshed / new.
- **Presentation**: significant priority changes first (largest level
  difference, then uncertainty and preference-dependence as in child 2);
  unchanged ones summarised in one line. Decisions go through the same
  walk-through and the same writers — no second apply path.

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
  trail as its scope) and avoid duplicating the ranking logic.
- Child tasks and tasks in other registered projects: in or out of scope.

## Acceptance

- Assessing one named task works for a task that is not a follow-up.
- A sweep scoped by label assesses only matching pending tasks, reuses valid
  assessments, and lists the largest changes first.
- No task file changes without a per-task or explicit batch confirmation.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2590** id=2026-12-21T14:44:22Z.346bbb973708fd4ded16e1f1 from=t2590 at=2026-12-21T14:44:22Z base=b5abe3ffbd6036f8f2aa373ef757f08e45a898fb base_branch=main dirty=yes host=omg16
>
> | Advisory cross-reference to t2590 (sitrep guided TUI and agent workflow redesign). Its task view anticipates a contextual action for assessing the selected task and a separately labelled sweep with visible scope. Your task owns both operations and their reuse of t2525_2's confirmation flow. The redesign can use the same shortcuts and scope checks, with task selection advice and priority changes clearly distinguished for the user.
