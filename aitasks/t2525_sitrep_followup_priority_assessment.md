---
priority: high
effort: high
depends: [2523, 2524]
issue_type: feature
status: Ready
labels: [sitrep, task_metadata]
gates: [risk_evaluated]
children_to_implement: [t2525_2, t2525_3, t2525_4, t2525_5, t2525_6, t2525_7, t2525_9]
created_at: 2026-12-14 10:34
updated_at: 2026-12-24 19:05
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
under different importance considerations, so the level alone is not enough. The
task's frontmatter holds the current reasoning (revised by the user 2026-12-24, see
"Simplified model" below):
- several **reason kinds** per task (a small fixed vocabulary — edge case,
  blocks work in flight, correctness risk, cleanup, … — that tools can filter
  and sort on) plus a short plain-language explanation;
- the date of the user's last confirmation.

**Preferences carry over, with limits.** The reasoning behind the current
priority stays on the task. Sitrep proposes turning it into a standing direction only when the
same reasoning shows up repeatedly, and only with the user's agreement; the
user can also promote a decision to a standing direction immediately. Standing
directions take an optional scope and an expiry condition, so a temporary
priority does not become a permanent assumption.

**Coverage.** Automatic for follow-ups at harvest; a shortcut for any task the
user names; scoped backlog sweeps (by label, task family, age, relevance to
current work) that show significant priority changes first and reuse a
pending question while the context it was based on is still valid.

**Staleness.** A pending question records what it was based on. When that changed
it is shown marked out of date, and the task is assessed again before the question
is asked. A verified priority carries no such mark, only the age of its date.

**Scale.** Recommendations use the five-level priority of t2523. Calibration of
the value written at follow-up creation is deliberately out of scope: the
priority is settled here, later, with real context.

## Extension (agreed with the user, 2026-12-24)

- **Verified priority is visible to every tool.** The frontmatter also carries
  `priority_verified_at`, set only by a user decision. A follow-up without it is
  `unverified`; any other task without it is `assumed`. It is a field and not a
  gate: an unmet gate would block archival of finished work, gates are enforced
  only once a task is claimed, and a passed gate is permanent while a priority is
  relative and ages.
- **The assessment does not belong to sitrep.** It lives in a stand-alone skill,
  `/aitask-priority`, usable right after a workflow run or on any task. Sitrep's
  shortcuts call the same procedures.
- **Consumers are in scope**: `ait ls`, pick, the board, `ait stats` and the wave
  order of implementation trails.

- **One decision, whichever route it came from.** The routes are: the skill after a
  workflow run, the skill on named tasks, the skill on a trail (t2525_9), and sitrep
  (harvest walk-through, one named task, sweeps). They differ only in which tasks
  they take and what they compare them with. They share one assessment procedure and
  save an answer the same way, with the priority flags of `ait update` (t2525_1),
  under these rules:
  - a pending question that passes the freshness check is reused, not written again;
  - a decision made on one route closes the question on the others;
  - a route that collects tasks by itself (after a run, trail, harvest, sweep) does
    not ask again about a `verified` task. Verified tasks may be listed separately by
    the age of their date, as an offer. Naming a task always allows a re-check, which
    shows the current level and date and then assesses afresh;
  - a decision that landed on another route in the meantime is noticed by re-reading
    the task just before saving: when its `priority_changed_at` moved since it was
    shown, the new value is shown and the question asked again. There is no lock.

## Simplified model (decided with the user, 2026-12-24)

Simplicity and low maintenance cost come first. Where this section differs from the
two above, it wins; everything else decided on 2026-12-14 still holds.

- **No priority history.** Only the current priority, reason kinds, explanation,
  verification date and change stamp are kept, in the task frontmatter. Older values
  are in git. Do not add equivalent infrastructure under another name.
- **Every assessment is fresh.** A priority is a task's importance under present
  conditions, so a reassessment weighs those conditions only. The current level and
  its explanation are shown as what would change, never used as evidence. The
  priorities the user confirmed on *other* tasks are evidence: examples to compare
  with, weighed by how relevant and how recent they are. A preference that should
  hold as a rule is kept explicitly, as a standing preference (t2525_3).
- **A pending assessment is not history.** It is an unanswered question, and it lives
  only as a sitrep todo item (t2525_2). The stand-alone skill keeps its
  recommendation in the conversation and saves nothing until the user answers.
- **No pending recommendation is used unchecked.** t2525_2 owns one inexpensive
  freshness check, and every route runs it before showing or reusing an item.
- **Only the board infers a user decision**, from a changed priority on Save.
  `ait update` never does: skills pass `--priority-verified-at` after the user has
  confirmed.
- **On sync the latest priority change wins**, whoever made it, and the whole group
  of fields comes from that side.

## Children

1. Priority reasoning record — reason kinds, explanation, verified date and change
   stamp in the frontmatter, and the shared state reader.
2. Assessment at harvest + the pending-question walk-through shortcut (uses 5).
3. Standing preferences — scope, expiry, promotion.
4. Scoped backlog sweeps, and the sitrep shortcut for one named task (uses 5).
5. `/aitask-priority` — the stand-alone skill that owns the assessment and the
   question.
6. Verified priority in `ait ls`, pick, the board and other listings.
7. Verified-priority filter in `ait stats`.
8. Trail wave rule for unverified follow-ups.
9. `/aitask-priority --trail` — verify a trail's priorities in its own context.

Order: 1 → 5 → 2 → 3 → 4. 9 needs only 5, 7 needs only 1, 6 needs 1 and 8, and 8 needs nothing and
can land first.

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
- Skill changes are made in the Claude Code version, goldens regenerated. The other
  agents render from it, so there are no port tasks; a new skill's stubs and
  allowlist entries belong to the task that adds it.
