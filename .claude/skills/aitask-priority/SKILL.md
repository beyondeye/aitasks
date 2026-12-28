---
name: aitask-priority
description: Assess how much tasks matter to the user right now. Explains each task in simple words, looks at the project around it, recommends a priority with reasons, asks the user and saves the confirmed answer. Use after a workflow created follow-up tasks, or for any tasks whose priority nobody has confirmed yet.
user-invocable: true
---

# Assess Task Priorities

**Read `.claude/skills/aitask-priority/assess.md` now, from its first line.** It opens with
the purpose of everything below. This file only decides which tasks the two procedures get and
how the run ends.

Arguments: task ids, all optional, in any form (`123`, `t123`, `123_4`).

All helper calls run from the project root:

    ./.aitask-scripts/aitask_priority.sh <verb> ...

Every line it prints is `KEY:field|field|…`, with free text percent-encoded (`%7C` is `|`, `%0A`
a line break, `%25` a percent sign). Exit 0 means it answered, also when it refused something.

## Step 1 — Which tasks

Take the first source that gives an answer.

1. **Ids given as arguments** → `resolve <id>...`
2. **This conversation**, when a workflow finished in it. The follow-ups are the tasks that this
   workflow **created**: the list after `follow-ups created:` in its completion banner. Only when
   the conversation holds no such banner, use the `Created: <file>` lines that its task-creation
   commands printed. Tasks that are merely mentioned are not follow-ups: the next steps of a
   trail, the next sibling, a related task, a task that got a note.
   → `resolve --from conversation <id>...`
3. **The recorded wrap-up of a finished run**, when the conversation was compacted and you still
   know which task it worked on → `resolve --run <that task's id>`
4. **The user.** Ask which tasks to look at → `resolve --from user <id>...`

`follow-ups created: none`, in the conversation or in a recorded wrap-up, is an answer too: the
run created nothing. Say so, add that any task can be named, and stop.

What `resolve` prints:

| Line | Meaning |
|---|---|
| `SOURCE:<source>` | `args`, `conversation` or `user`, as you passed it. For `--run`: `banner` (the run's own list) or `created_lines` (the wrap-up itself was not recorded; these are the tasks whose creation was) |
| `TASK:<id>\|<level>\|<state>\|<title>` | a task to assess |
| `SKIPPED:<given>\|<reason>\|…` | left out: `picked` (someone is working on it), `done`, `archived`, `folded`, `not_found` (also: archived long ago), `unreadable`, `other_project`, `bad_id`; and on routes 2 and 3 also `manual_verification` (a manual check) and `verified` (the user already confirmed its priority; level and date follow) |
| `NOT_INCLUDED:<id>\|created_line` | the run created it, but its own list does not name it |
| `COUNT:<n>\|manual_verification=<n>\|verified=<n>` | tasks to assess, and how many of the last two kinds were left out |
| `EVIDENCE:created_lines\|unusable\|…` | the run's own list was read, but whether it created more could not be checked |
| `NO_RUN:<id>\|<why>` | nothing recorded for that run → go to source 4 |

**Show the user the list before you assess anything:** each task with its title and current level,
where the list came from, and what was left out and why. For tasks left out because their priority
is already confirmed, give the level and the date. Say that naming a task that was left out for
these two reasons includes it. Mention `NOT_INCLUDED` tasks the same way.

No task left → say why and stop.

## Step 2 — Assess

Run `./.aitask-scripts/aitask_priority.sh context <id>...` for all `TASK:` ids together. Then
follow `.claude/skills/aitask-priority/assess.md` with:

- **task list** — the `TASK:` ids;
- **comparison context** — the output of that call;
- **producer** — `priority`.

A task the user named although its priority is already confirmed: show what was confirmed and when,
then assess it afresh.

## Step 3 — Ask and save

Follow `.claude/skills/aitask-priority/ask-and-save.md` with the results.

**When no question can be asked** (a run without a user, or no way to ask one), leave that procedure
out. Print, for each task, what it is about, the current level, the recommendation with its reasons,
and what could not be checked. Save no priority, and say that none was saved. Descriptions may be
saved: they are not a decision of the user.

## Step 4 — Closing summary

Short, one line per task:

- saved: the level before and after, or that the level was kept and is now confirmed;
- **not** saved, and why: skipped, not reached, still held back by someone else's uncommitted
  edit, or a failed save, with what the user can do about it;
- tasks that looked like duplicates or no longer needed: the command that takes it further,
  `/aitask-fold <id> <id>` or `./ait obsolete review`;
- what you found that a task's own text lacks or has wrong. `/aitask-note <id>` can leave it there
  for whoever picks the task.

Running any of these commands is the user's decision.

A task that also has a priority question in the project's sitrep needs nothing more: that question
closes by itself once the priority is confirmed.

Saved answers are local commits. They reach other machines with the next `./ait sync`.
