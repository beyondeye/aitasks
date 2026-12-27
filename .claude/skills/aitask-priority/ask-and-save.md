# Asking the User and Saving the Answer

Takes the results of `assess.md`, asks the user about each task and saves what they confirm.

**Limits.** Only an answer the user gives you is a confirmation: no question, no save. What is saved
is what the user was shown, or said. You save a priority with its reasons and nothing else: you do
not fold, drop or rewrite tasks, and you do not commit, revert or stash anybody's edits.

## 1. Order the questions

One line per task on stdin:

    ./.aitask-scripts/aitask_priority.sh order <<'TASKS'
    <id>|<recommended level>|<sure|unsure>|<facts|user:<key>>
    TASKS

| Line | Meaning |
|---|---|
| `NEXT:<n>\|ask\|<id>` | a question about one task |
| `NEXT:<n>\|batch\|<ids>` | up to five tasks you are sure about, in one question |
| `NEXT:<n>\|user\|<ids>` | tasks that depend on the same thing only the user knows, in one question |
| `DISTANCE:<id>\|<steps>\|<current>\|<recommended>` | how far apart the two levels are |
| `GONE:<id>\|<reason>` | no longer open: tell the user and leave it out |

The biggest differences come first. Before the first question, tell the user the comparison scope in
its one line.

## 2. Ask

Ask with `AskUserQuestion`, one `NEXT:` line at a time. **The question has to stand on its own**: the
user may see nothing but the question. So its text says, in simple words, what the task is about, the
level it has now, what you recommend, why, and what you could not check. Name a task that
materially influenced the recommendation, with its level and date. Refer to a task by what it is
about, with its id beside it. The user reads all this in a small dialog, so keep to what the
decision turns on and offer the rest on request.

**One task (`ask`).** Print its whole description first. Then the options:

- the recommended level first. When it is the level the task already has, the option says that it
  keeps and confirms it;
- any other level you find plausible, if there is one, with what would make it right;
- "Skip": nothing is saved, and the priority stays as it is.

Each level option shows what it saves: the reason kinds and the explanation.

**Several you are sure about (`batch`).** The question has one entry per task: what it is about,
current level → recommended level, reason kinds, and the explanation. Options: "Save all", "Go
through them one by one", "Skip all". The user may also accept only some of them.

**Something only the user knows (`user`).** Ask about that very thing, such as what they want to
focus on, what they are planning or who relies on a feature, not about a level. Each option is a
possible answer and says which level every affected task then gets, with its reason kinds and
explanation, so that the answer is the confirmation. "Skip" is an option here too.

With several tasks in one question, what each is about takes a sentence or two. Say that the whole
descriptions can be shown.

**The user answers in their own words**, or gives a reason of their own for a level you offered. When
that settles the level, save it with reasons that say what they said, and show them the saved line.
When it does not, think again with what they told you and ask again. Do not guess a level from it. A
question back gets an answer first.

**A task that looks like a duplicate or no longer needed:** the question says so and why, and offers
to leave it as it is, unsaved.

## 3. Save right after each answer

One call per confirmed task, with the `SHOWN` token of what the user was shown:

    ./.aitask-scripts/aitask_priority.sh save <id> --shown <token> \
        --priority <level> --reasons <kind,kind> <<'WHY'
    <the explanation, as shown>
    WHY

| Answer | What to do |
|---|---|
| `SAVED:<id>\|<level>\|<state>\|<date>\|<kinds>` | tell the user in one short line, and go on |
| `CHANGED:<id>\|priority` | someone changed the priority since you read it. Nothing was saved. Show the new value (`CURRENT:`) and ask again, with the new `SHOWN:` token |
| `CHANGED:<id>\|description` or `\|both` | the task was rewritten, so the answer was about another text. Nothing was saved, and the answer does not carry over. Read the task again, assess it afresh with `assess.md` (its description needs a refresh) and ask again |
| `DEFERRED:<id>\|uncommitted_edits` | the task file holds an edit that somebody has not committed yet, and saving would publish it. Nothing was saved. Tell the user, keep the answer and its token, and go on |
| `DEFERRED:<id>\|status_unreadable` | the same, when it could not be checked |
| `GONE:<id>\|<reason>` | the task was picked, finished or removed meanwhile. Nothing was saved |
| `REFUSED:<id>\|<message>` | nothing was saved, and the message says why. Correct a value that was not accepted, and ask again if that changes what the user confirmed. For any other reason, tell the user |
| `WRITTEN_NOT_COMMITTED:<id>\|<file>\|<message>` | the answer is in the file, but the commit failed. Tell the user both |
| `SAVE_FAILED:<id>\|<file>\|<message>` | tell the user what was reported, and do not call it saved |

## 4. Learn from the answer

Each answer tells you something about what the user values, above all one that differs from your
recommendation. Consider what it means for the tasks still to come. When a recommendation changes,
run `order` again for the remaining tasks before you ask the next question, and say in that question
what changed your mind.

## 5. Finish

When the user wants to stop, stop: what was saved stays saved, and the rest stays as it was.

Try each deferred save **once more, with the same token**. The answers in the table hold there too. Still
deferred, or `CHANGED:` and the user does not want to answer again → it is not saved.

Return to the caller, for each task: the level before, the answer, and whether it was saved or why
not.
