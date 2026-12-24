---
priority: high
effort: high
depends: [2523, 2524]
issue_type: feature
status: Ready
labels: [sitrep, task_metadata]
gates: [risk_evaluated]
children_to_implement: [t2525_1, t2525_2, t2525_3, t2525_4, t2525_5, t2525_6, t2525_7, t2525_8]
created_at: 2026-12-14 10:34
updated_at: 2026-12-24 07:59
---

## Problem

A workflow run ends with a list of follow-up tasks it created. Their nominal
priority is hard to trust: is this an edge case, or does it matter for a
feature currently in the works? Today the user asks about them one by one —
"what is this task about, in simple words, and what is its actual priority?" —
and regularly gets a helpful answer that changes the nominal priority. Sitrep
exists to help handle exactly this follow-up flow and already holds the data
the answer needs (work in flight, recently completed work, directions), but
offers nothing for it. (Backlog context: t1569 measured most of the active
backlog as unpicked auto-spawned follow-ups.)

## Design (decided with the user, 2026-12-14)

**Assessment at harvest.** When sitrep harvests a finished run, each follow-up
task that run generated gets, without being asked: a plain-words description
(saved through the store of t2524) and a **recommended priority with its
reasoning**, based on sitrep data — tasks in flight, recently completed work,
directions, standing preferences.

**The user decides, later, on a shortcut.** The assessment is stored as a
pending question, not asked at harvest. A sitrep shortcut walks the user
through the pending ones, one follow-up at a time:
- ordered by disagreement with the nominal priority, then uncertainty, then how
  much the answer depends on the user's own preferences;
- the recommendation and its reasoning are shown BEFORE the question;
- the question is about what matters to the user ("is solving this edge case
  for <specific problem> actually important for you?"), not a bare "which
  level?";
- the task's priority is changed only after the user confirms (propose, then
  apply). Applying automatically and staying display-only were both rejected.

**The reasoning is recorded.** Priority can move for different reasons and
under different importance considerations, so the level alone is not enough:
- several **reason kinds** per task (a small fixed vocabulary — edge case,
  blocks work in flight, correctness risk, cleanup, … — that tools can filter
  and sort on) plus a short plain-language explanation;
- a **dated history** of priority changes that distinguishes an agent
  recommendation from a user decision;
- later reassessments must read the earlier user reasoning.
- Storage is split: current priority and reason kinds in the task frontmatter;
  the full history in a separate store.

**Preferences carry over, with limits.** A user's reasoning always stays on
the task. Sitrep proposes turning it into a standing direction only when the
same reasoning shows up repeatedly, and only with the user's agreement; the
user can also promote a decision to a standing direction immediately. Standing
directions take an optional scope and an expiry condition, so a temporary
priority does not become a permanent assumption.

**Coverage.** Automatic for follow-ups at harvest; a shortcut for any task the
user names; scoped backlog sweeps (by label, task family, age, relevance to
current work) that show significant priority changes first and reuse an
existing assessment while the context it was based on is still valid.

**Staleness.** An assessment records what it was based on. When that changed
it is shown marked out of date and refreshed on request — never silently
regenerated.

**Scale.** Recommendations use the five-level priority of t2523. Calibration of
the value written at follow-up creation is deliberately out of scope: the
priority is settled here, later, with real context.

## Children

1. Priority reasoning record — reason kinds, explanation, dated history.
2. Assessment at harvest + the pending-question walk-through shortcut.
3. Standing preferences — scope, expiry, promotion.
4. On-request assessment of any task and scoped backlog sweeps.

## Constraints that apply to every child

- Read `aidocs/framework/sitrep.md` first. Sitrep is advisory and writes its
  todo list only through its locked writer; "the agent never harvests itself".
  Applying a confirmed priority to a task file is a task-data write: it goes
  through `aitask_update.sh` and a path-scoped task commit, and only after an
  explicit user confirmation in that turn.
- Helpers report evidence; the agent judges. Facts (which follow-ups a run
  created, what is in flight, what an assessment was based on, whether it is
  stale) come from code; the recommendation and its wording come from the agent.
- t2470 (sitrep skill disclosure review) is open: new shortcut text should go
  into separately loaded procedure files, not grow the one large template.
- Skill changes land in the Claude Code version first, goldens regenerated;
  follow-up tasks for the other code agents as usual.
