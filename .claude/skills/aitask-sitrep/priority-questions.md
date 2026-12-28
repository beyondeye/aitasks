# Priority Questions About Follow-Up Tasks

Finished runs create follow-up tasks whose priority is an agent's guess. Here each of them is
assessed, and the assessment is kept in the sitrep list as an open question until the user decides.
**Assessing** is yours and changes no task. **Deciding** is the user's.

`./.aitask-scripts/aitask_priority.sh pending --summary` counts them in one line,
`SUMMARY:<count>=<n>|…`. These counts are different things, so never add them up or call one by
another's name:

| Count | Meaning |
|---|---|
| `unassessed` | nobody has assessed it yet, so there is nothing to ask |
| `outdated` | assessed, but what the assessment rests on has changed, or it is over 7 days old |
| `waiting` | assessed, still valid, waiting for the user's decision |
| `settled` | already decided, picked, merged, finished or turned into a manual check: `settle` closes its question |
| `unchecked` | something could not be read, so its state is unknown. Say so when it is above 0. `pending` names the reason. With `decision_unknown` the priority reads confirmed and the stored assessment is damaged: do not ask, and tell the user that they can dismiss that question |

`other_project` counts follow-ups that belong to another project. They are not assessed here.

`NO_STORE:` → there is no sitrep list yet, so nothing is recorded. `SUMMARY_FAILED:<why>` → the list
could not be read. Report it, and never call that "nothing to do".

## A. Assess a batch

One call assesses one batch: at most 10 tasks, also when more remain. Nothing is asked in this part,
whoever called it.

1. Let the helper choose. It takes the oldest first, and mixes new ones with outdated ones:

       ./.aitask-scripts/aitask_priority.sh pending --batch 10 [--run <task id>]... [--skip <id>,...]

   `--run` limits it to the unassessed follow-ups of the runs the caller names. `--skip` names the
   tasks whose assessment could not be kept earlier in this session.
   It prints `ASSESS:<id>|new|outdated|<runs>|<title>` for each chosen task, then `REMAINING:` with
   what is left after them (with `--run`, only of those runs). No `ASSESS:` line → go to 4.
2. Run `./.aitask-scripts/aitask_priority.sh context <id>...` for the chosen tasks together. Then
   follow `.claude/skills/aitask-priority/assess.md` with these tasks, that output as comparison
   context, and producer `sitrep`.
3. **Keep each assessment as soon as it is ready**, so that an interruption loses only the one you
   are working on:

       ./.aitask-scripts/aitask_priority.sh keep <id> --assessed '<ASSESSED token>' \
           --priority <level> --reasons <kind,kind> --sure|--unsure \
           --depends-on facts|user:<key> [--named <id>=<status>/<level>/<state>,...] <<'KEEP'
       WHY: <the explanation>
       SCOPE: <the comparison scope in one line>
       UNCHECKED: <what you could not check, or none>
       TEXT: <what the task's text lacks or has wrong, or none>
       DUPLICATE: <why it looks like a duplicate or no longer needed, or none>
       OTHER:<level>: <what would make this level the right one>
       KEEP

   The user may be asked later, by an agent that never saw your work. What you leave out here is
   lost. `--named` lists the tasks the assessment rests on, with the status, level and state you were
   shown: every task whose status could change the recommendation, an `OTHER:` level or something
   under `UNCHECKED:`, also when you mention it only there. The question goes out of date when one of
   the named tasks changes, and only then. A task that is missing from `--named` is not watched. Give one `OTHER:` line per other plausible level, or
   none.

   | Answer | What to do |
   |---|---|
   | `KEPT:<id>\|c<N>\|<level>` | stored as question `c<N>` |
   | `CHANGED:<id>\|<what>` | it changed while you were reading: `priority`, `description`, `depends`, or `named:<id>`, a task that influenced you. Nothing was stored. Read it again and assess it anew |
   | `REFUSED:<id>\|<why>` | a part is missing or a value is not accepted → correct it. Any other reason (already confirmed, dismissed, no longer open) → leave the task out |
   | `KEEP_FAILED:<id>\|<why>` | not stored. Name it to the user, and pass it to `--skip` from now on |

4. Close with `pending --summary` and these numbers, each under its own name, for example:
   "10 assessed. Not assessed yet: 118. Out of date: 3. Waiting for your decision: 14." When
   something waits, add that `>i` goes through it.

## B. Go through the questions

1. Run `settle`, then `pending --summary`. `settle` closes the questions that are already decided
   and prints `CLOSED:<id>|<outcome>|<title>` for each, `NOT_CLOSED:<id>|<why>` for one that it could
   not close, and `SETTLED_ALL:<how many it closed>`, or `SETTLE_FAILED:<why>`. Tell the user the numbers.
2. Decide what comes first:
   - something waits **and** something is unassessed or outdated → ask once, with the numbers in the
     question: "Assess the next 10, then go through all" (first) or "Go through the <n> waiting ones
     now";
   - only something to assess → part A, then step 3 with what it kept;
   - only something waiting → step 3;
   - neither → say so and stop.
3. Get the order:

       ./.aitask-scripts/aitask_priority.sh pending --questions

   `QUESTION:<n>|<id>|<steps>|<current>|<recommended>` is one question about one task, the biggest
   disagreement first.
4. Follow `.claude/skills/aitask-priority/ask-and-save.md` with these lines as the **given order**. A
   task that it has you assess again is kept with `keep` as in A3, and then you take the order from
   `pending --questions` again. The same holds when an answer changes your mind about a task still to
   come. A task the user skipped is not asked again in this session.

   "Skip" leaves the question in the list for another time. A question the user never wants to see
   again is dismissed in the sitrep TUI (`x` by default), by the user.
5. When the questions are through, or the user stops: `settle`, `pending --summary`, and the numbers
   as in A4. While something is still unassessed or outdated and the user did not stop, offer to assess
   the next 10.
