---
priority: high
effort: high
depends: [t2525_1]
issue_type: feature
status: Ready
labels: [skills, sitrep, task_metadata]
gates: [risk_evaluated]
anchor: 2525
created_at: 2026-12-24 07:59
updated_at: 2026-12-24 07:59
---

## Goal

A stand-alone skill, `/aitask-priority [ids…]`, that says in simple words what a
task is about, works out its real priority with the user, and saves it. It is
the one implementation of the assessment and the question. Sitrep (t2525_2,
t2525_4) calls the same procedures instead of having its own copy.

Agreed with the user on 2026-12-24, extending the 2026-12-14 design in t2525.

## What to build

1. **Resolve the tasks.** First source that answers wins:
   - ids given as arguments;
   - the current conversation: the `follow-ups created:` line of the
     `✔ aitask workflow complete` banner
     (`.claude/skills/task-workflow/workflow-end.md`, `## Complete`), or the
     `Created: <filepath>` lines of a skill that creates tasks without a banner;
   - the follow-up items the sitrep harvest recorded for that run, for a
     conversation that was compacted;
   - ask the user.

   Show the resolved list and its source before assessing anything. Check every
   id against the task files, drop those already picked or archived, and say so.
   Never widen the set from `anchor`: it is a topic root, not a direct origin
   (rule 1 in `lib/followup_origin.py`).
2. **Explain each task in simple words** through the plain-words store of t2524
   (`aitask_plain_words.sh begin / prepare / finish`,
   `aidocs/framework/plain_words_store.md`): show a current description, write
   one only when it is missing or refreshed. The store accepts only the
   producers `shadow` and `sitrep` (`PRODUCERS` in `lib/plain_words_store.py`),
   so add one for this skill. The saved layout and the audience rule live in
   `.claude/skills/aitask-shadow/task-summarize.md` and `round-preamble.md` §1:
   share them, do not copy them.
3. **Gather evidence** with a helper: work in flight, recently completed work,
   sitrep directions, earlier user decisions on the task (t2525_1) and, once
   t2525_3 lands, standing preferences. A project with no sitrep store still
   works; say which evidence was missing.
   This step is never skipped at the end of a workflow. The agent that just
   created the follow-ups knows them well, but not how they compare with
   everything else. Facts from the conversation may be used, named as such.
4. **Recommend, then ask.** Recommended level, reason kinds and reasoning come
   BEFORE the question. Tasks whose answer rests on facts may be confirmed as one
   batch. When the answer depends on the user's line of work or current interest,
   ask about that ("is this edge case in <area> something you care about now?"),
   not a bare "which level?".
   For each task the assessment also yields three sortable facts, which order the
   questions here and in t2525_2 and t2525_4: how many levels it differs from the
   current priority, how uncertain it is, and how much it depends on the user's
   preferences rather than on facts.
5. **Save** through t2525_1's writer: the recommendation as a recommendation, the
   answer as a user decision (which sets `priority`, the reason kinds and
   `priority_verified_at` together). Nothing changes in a task file without the
   user's confirmation. A user who stops midway keeps what was already confirmed.

6. **Record the basis and check it.** Each assessment stores what it was based on,
   and code (not the agent) decides whether that still holds. An assessment that is
   still valid is reused, including one sitrep made at harvest and the user has not
   answered yet; a stale one is shown marked and refreshed on request.

**Keep two inputs separate: which tasks, and what they are compared with.** The
assessment, question and save steps receive a task list and a comparison context and
do not know where either came from. t2525_9 adds a trail as a second source for both;
nothing trail-specific is built here.

The procedures take the caller as a parameter (skill or sitrep), for the
description's producer name and for the history entry.

## Decisions already taken

- The user starts it. The task workflow gets no new prompt, and its banner stays
  its last output.
- Manual-verification tasks are left out by default (user, 2026-12-24): they are
  checks on finished work. This goes by `issue_type: manual_verification`, not by
  `followup_kind`, because risk-mitigation and carry-over follow-ups can be the same
  kind of checklist (35 of 130 Ready ones on that date). The skill says how many it left out, and assesses one
  when the user names its id.
- A named task that is already `verified` can be checked again; the earlier decision
  is shown first.
- Works on any task, not only follow-ups (this was "one task on request" in
  t2525_4).
- t2525's rules hold: propose, then apply; reasoning before the question; never
  automatic, never display-only.

## Points the plan must settle

- Staleness basis: which changes (task file, work in flight, directions, standing
  preferences) make an assessment out of date.
- How the procedures are split into files so that sitrep loads them separately
  (t2470), and which steps are helper verbs with tests rather than prose.
- What "keep", "fold" and "no longer needed" lead to. The skill may say a task
  looks obsolete or a duplicate, but folding and dropping stay separate user
  actions.
- Headless runs: the skill needs answers, so it should refuse or only recommend.
- `AskUserQuestion`: the recommendation and reasoning must be inside the question
  text, since same-turn prose may not render.

## Also part of this task

- The stub in each agent tree, helper allowlist entries and the website skill
  page (`aidocs/framework/skill_authoring_conventions.md`, `aitask-audit-wrappers`).

## Acceptance

- When a valid unanswered recommendation exists, the skill asks from it and does
  not write a second one.
- Run right after a workflow that created follow-ups, with no arguments, it lists
  exactly those tasks, minus manual-verification ones, which it counts.
- With ids, it works in a fresh conversation, for a task that is not a follow-up.
- A fresh plain-words description is reused, and a new one shows in the board and
  minimonitor.
- A confirmed answer changes the priority, reason kinds, `priority_verified_at`
  and history in one step. A declined or abandoned one changes no task file.
