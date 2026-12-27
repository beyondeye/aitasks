---
priority: medium
effort: medium
depends: [t2525_2]
issue_type: feature
status: Ready
labels: [sitrep]
gates: [risk_evaluated]
anchor: 2525
created_at: 2026-12-14 10:35
updated_at: 2026-12-14 10:35
---

## Goal

Let a priority decision the user explained once shape later assessments,
without turning a temporary concern into a permanent assumption. This is the only
way to state a **rule** for later assessments. The priorities the user confirmed on
other tasks already influence them too, but as examples to compare with; the rest
is present conditions only (parent, "Simplified model").

## What to build

- A **standing preference** record: a statement of what matters ("edge cases in
  archive handling matter right now"), with an optional **scope** (a label, a
  task family / anchor, a sitrep direction, a subsystem) and an optional
  **expiry condition** (a date, a task or direction completing, a trail
  finishing).
- **Promotion**, two routes:
  - explicit — while answering any priority question, in `/aitask-priority`
    (t2525_5) or in the walk-through of child 2, or at any other time, the user says
    "make this a standing direction" and it is recorded immediately;
  - proposed — when sitrep sees the same reasoning on several tasks that are
    `verified` now, it proposes a standing preference; it is recorded only when the user agrees.
- **Use**: the assessment procedure of t2525_5, which children 2 and 4 also run,
  is extended once, there, to read the preferences that are in
  scope and not expired, apply them, and name them in the reasoning ("raised
  because of your standing preference …"). A preference that applies lowers
  the "depends on user preference" rank of that question.
- **Expiry**: an expired preference is no longer applied; pending questions that
  used it become out of date (the freshness check of t2525_2). Verified priorities
  are not marked. Expired preferences
  are surfaced for the user to renew or drop, never silently deleted.

## Decisions already taken (see the parent task)

- The reasoning behind the current priority stays on the task (child 1); a standing
  preference is an addition, never a replacement.
- Proposed promotion needs repetition AND user agreement; explicit promotion is
  immediate.
- Scope and expiry are optional but first-class.

## Points the plan must settle

- **Where it lives.** A sitrep "direction" today is a *line of work* (slug,
  rank, trails, next, situation text — `sitrep.md` "Directions"), not a
  statement of preference. Decide between a new record kind in the sitrep
  store and an extension of the direction record (e.g. preferences attached to
  a direction, plus direction-less ones). The user called these "standing
  directions"; keep the user-facing wording consistent with whatever is chosen.
  Written only through the store's locked writer.
- Which expiry conditions are checkable by code at refresh time; a free-text
  condition that code cannot check must be shown to the user as "check by
  hand", not treated as never expiring.
- What "the same reasoning repeatedly" means in evidence terms (e.g. the same
  reason kind on the same label / anchor on N tasks verified now): code reports
  the candidates, the agent judges and proposes.
- TUI display and editing of preferences in the sitrep TUI.

- `/aitask-priority` runs outside sitrep, so it must be able to read preferences,
  and promote one through the locked writer, without a sitrep agent running. Say
  what happens in a project that has no sitrep store.

## Acceptance

- A preference promoted in `/aitask-priority` is applied by a later sitrep
  assessment, and the other way round.
- A preference can be created by explicit promotion, with and without scope
  and expiry.
- An in-scope, unexpired preference is named in a later assessment's
  reasoning; an out-of-scope or expired one is not applied.
- Expiry marks the pending questions that used the preference out of date.
