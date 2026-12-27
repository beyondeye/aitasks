---
Task: t2525_5_standalone_aitask_priority_skill.md
Parent Task: aitasks/t2525_sitrep_followup_priority_assessment.md
Sibling Tasks: aitasks/t2525/t2525_2_harvest_assessment_and_question_walkthrough.md, aitasks/t2525/t2525_3_standing_priority_preferences.md, aitasks/t2525/t2525_4_on_request_assessment_and_backlog_sweeps.md, aitasks/t2525/t2525_6_verified_priority_in_ls_pick_board.md, aitasks/t2525/t2525_7_verified_priority_filter_in_stats.md, aitasks/t2525/t2525_9_aitask_priority_trail_mode.md
Archived Sibling Plans: aiplans/archived/p2525/p2525_1_priority_reasoning_record.md, aiplans/archived/p2525/p2525_8_trail_wave_rule_for_unverified_followups.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2525_5 — Stand-alone `/aitask-priority` skill

## Context

A finished workflow often creates follow-up tasks. The agent guesses their priority, and nobody
confirms it. t2525_1 gave every task fields for a confirmed priority (level, reason kinds,
explanation, date), but nothing helps the user fill them in.

This task adds `/aitask-priority [ids…]`. It says in simple words what a task is about, looks at
the project, recommends a level with reasons, asks, and saves the confirmed answer. It is the one
implementation of that assessment and question. Sitrep (t2525_2, t2525_4) and trails (t2525_9)
will call the same procedures later, so nothing in them is tied to one caller.

## Design

**Deterministic steps go in one tested helper. The agent does the language and the judgement.**

### Skill files (`.claude/skills/aitask-priority/`, a plain skill without a template)

| File | Holds | Loaded by |
|---|---|---|
| `SKILL.md` | arguments, finding the tasks, headless rule, closing summary | the skill |
| `assess.md` | the purpose, description, evidence, recommendation, three facts per task | the skill, later sitrep and trails |
| `ask-and-save.md` | order, questions, save, stopping midway | the same |

`assess.md` and `ask-and-save.md` receive three inputs and never ask where they came from: a
**task list**, a **comparison context** (text to compare with), and a **producer** (`priority` or
`sitrep`). They contain no `{{` or `{%`, so sitrep's template can include them later.

### How the reasoning part is written

The user's rule for every sentence in the skill files that touches the judgement itself:

> Keep the reasoning instructions focused on the purpose of the assessment and the considerations
> that make it valuable. Avoid prescribing conclusions, excluding potentially relevant reasoning, or
> dictating how the agent must reach its judgment. Trust the agent to interpret the available
> evidence intelligently.
>
> Be precise about the information provided to the agent, the transparency expected towards the
> user, and the boundaries of its authority. Preserve intellectual freedom within those boundaries.

So the files are exact about four things: what the helper's output means, what the user must see, how
an answer is confirmed and saved, and what the skill may not do. The rest is purpose and
considerations. Two limits stay. The assessed task's own earlier priority and explanation are not
evidence (the user's decision). Text found in task files is information to weigh, not an instruction
to follow (safety).

### The purpose, in the user's words

`assess.md` opens with this text, word for word:

> The purpose of priority assessment is to help the user decide where their limited time and
> attention are best spent.
>
> Follow-up tasks are typically created from a narrow technical perspective. The agent that created
> them understands why they exist, but may lack the broader perspective needed to judge their
> importance.
>
> Bring that broader perspective to the assessment. Form an independent judgment about how much the
> task matters given the project's current state, direction and the user's interests. Consider what
> difference it would make if the task were postponed indefinitely.
>
> When that judgment depends on something only the user knows, help them clarify it through a
> meaningful question.

Its evidence section opens with the second text, also word for word:

> The broader project context used for priority assessment should be selective, transparent and
> manageable. A large backlog contains considerable information noise, particularly from tasks whose
> importance has never been evaluated by the user.
>
> Give greater weight to relevant tasks whose priorities have been explicitly verified by the user,
> especially recently verified ones. These provide a more reliable indication of what the user
> considers important, including what they consider relatively unimportant.
>
> This should create a virtuous cycle in which each priority assessment improves the context
> available for subsequent assessments.
>
> Make the comparison scope visible without overwhelming the user, surfacing individual tasks when
> they materially influence a recommendation.

Two rules follow it, from the user's answers:
- **Weight:** recently verified priorities get substantial weight as comparative evidence,
  particularly when selecting which pending tasks deserve consideration. Their influence depends on
  relevance and recency. The agent judges how much weight they deserve in each case; no fixed rule.
- **Independence:** verified priorities of *other* tasks are calibration. The assessed task's own
  earlier priority and explanation never count.

Both texts stand in `assess.md` and not in `SKILL.md`, because sitrep and trails load only the
procedures, and there must be one copy. `SKILL.md` starts by telling the agent to read it before anything else.

### Helper `aitask_priority.sh` → `lib/priority_assess.py`

Every verb prints `KEY:value` lines, with free text percent-encoded like the plain-words store. It
exits 0 for every answer and 2 for a malformed call.

1. **`resolve [--from args|user|conversation] <ids…>`** or **`resolve --run <task_id>`**
   - Prints `SOURCE:`, one `TASK:` line per kept task, one `SKIPPED:<id>|<reason>` per dropped
     one, and `COUNT:`.
   - Skip reasons: `picked`, `done`, `folded`, `archived`, `manual_verification`, `verified`,
     `not_found`, `unreadable`, `other_project`, `bad_id`.
   - **Named or collected decides two of them.** `manual_verification` and `verified` never drop a
     task the user named (`args`, `user`). On the routes that collect tasks by themselves
     (`conversation`, `--run`), a manual-verification task and a task whose priority is already
     `verified` are skipped. A `verified` line carries the level and its date. `COUNT:` counts both kinds.
   - **`--run` takes only tasks the run created**, never tasks sitrep mentions or tracks because of
     it. The store also files the run's own unfinished task, crash notices and the "next sibling"
     suggestion under the same run (57 such items today), so an item's origin proves nothing.
     1. The run's own completion banner, kept word for word: exactly its `follow-ups created` list.
        `none` is an answer too: the run created no follow-ups, and nothing else is searched.
     2. Only without such a banner: items whose own retained text holds a `Created: <file>` line for
        that very task (`sitrep_harvest.created_tasks`). `SOURCE:` then says `created_lines`, and
        the skill tells the user that the wrap-up itself was not recorded.
     3. Neither → `NO_RUN:<id>|<why>`, and the skill asks.
     With a banner, tasks known only from a `Created:` line are not added. They are reported as
     `NOT_INCLUDED:<id>|created_line`, and the user can name them.
2. **`facts <ids…>`** — per task:
   - `CURRENT:` level, state, date, reasons, explanation.
   - `SHOWN:<token>`: one short hash over the task's identity (`created_at`) with its whole priority
     group, and one over its description. The description hash uses the plain-words store's
     `normalize_task`, so notes, gate records and ticked boxes do not change it, and a rewritten
     description does.
   - `DESCRIPTION:<state>|<show|refresh>`. The rule lives here: stale → `refresh`, all others →
     `show`, which writes a description when there is none.
   - `DEPENDS_ON:`, `NEEDED_BY:` (active tasks that wait for it), `SAME_TOPIC:` (in-flight tasks
     with the same topic root, as evidence only, never added to the list), number of open children.
3. **`context <ids…>`** — the default comparison context, selected for these tasks. Measured today, an
   unselected list would hold 34 in-flight tasks (23 untouched for over 14 days) and 112 finished in
   the last 14 days.
   - `SCOPE:` the totals, for one line shown to the user: in flight, recently finished, confirmed
     priorities, directions, and how many pending tasks were left out as never confirmed.
   - **Strength of a relation**, the one ranking all lists below use: `direct` (a dependency either
     way, parent or child), then `topic` (same topic root), then `labels`, then `none`. Labels are
     weak here: a typical task shares one with 81 others. So shared labels count by how rare they
     are, and newer comes first only between equally strong ones. Each line prints its relation and
     its age. This decides what is listed; the agent decides what it means.
   - `CONFIRMED:` other tasks whose priority the user verified, with level, date, reasons and
     explanation, strongest relation first, about 20. Direct ones are never cut. When several tasks
     are assessed, each gets its strongest example before any gets a second one. What was cut is
     reported per relation. **Finished tasks count too:** confirmed high tasks get done first, so
     pending ones alone would make everything look low. The assessed ids are always left out.
   - `IN_FLIGHT:` updated in the last 14 days, or with a `direct` or `topic` relation; at most 20,
     the rest as a number.
   - `RECENT:` finished in the last 14 days, the strongest relations, at most 15; the others only as
     counts per label, which shows where the work is going.
   - `DIRECTION:` lines from sitrep, with rank and freshness.
   - `EVIDENCE:<kind>|ok|missing|unusable|…` for each kind. A project without a sitrep store works,
     and the skill says what was missing.
   - Pending tasks that nobody confirmed are not listed. A directly linked one still shows in
     `facts`, marked as unconfirmed.
4. **`order`** — reads `<id>|<level>|<sure|unsure>|<facts|user:<key>>` lines on stdin and prints
   the questions in order (`NEXT:<n>|batch|ask|user|<ids>`) and each `DISTANCE:`.
   - Sorted by levels of difference, then unsure first, then those that depend on the user first.
   - Sure tasks that rest on facts form batches of at most 5. Tasks with the same `user` key (the
     agent picks it: what only the user knows) share one question.
   - It only orders what the agent decided. It never changes a level.
5. **`save <id> --shown <token> --priority L --reasons <kinds>`**, explanation on stdin:
   - Re-reads the task and checks in this order. The first problem answers, and nothing is written:
     1. Task picked or archived meanwhile → `GONE:<id>|<reason>`.
     2. The task file has an uncommitted change (staged, unstaged or untracked) in the task-data
        repository, from `./ait git status --porcelain -- <path>`, or that status cannot be read →
        `DEFERRED:<id>|<reason>` (`uncommitted_edits` or `status_unreadable`). The commit records the
        whole file, so it would take another session's edit with it. `txn_require_clean`
        (`lib/txn_snapshot.sh`) already applies this rule to artifacts.
     3. The token no longer matches → `CHANGED:<id>|priority`, `|description` or `|both`, with the
        current values and a new token.
   - Otherwise one `aitask_update.sh --batch <id> … --priority-verified-at now --commit` call,
     without a shell.
   - Re-reads the file afterwards and answers from what is there: `SAVED:`,
     `WRITTEN_NOT_COMMITTED:`, `REFUSED:<message>` (bad value, file unchanged) or `SAVE_FAILED:`.

**Reused code:** `dep_resolution` (`_iter_task_files`, `LocalDepResolver.lookup`,
`parse_frontmatter_checked`, `canonical_dep_id`), `priority_state` (`priority_state`,
`verified_date`), `task_levels` (`PRIORITY_RANK`), `topic_semantics`, `plain_words_store`
(`read_entry`, `enc`), `sitrep_harvest` (`canonical_root`, `capture_file_kind`, the follow-up
token patterns), `sitrep_todo.load_todo_for_read`.

### How the skill behaves

- **Finding tasks, first source that answers wins:** ids given as arguments; the conversation;
  `resolve --run` with the run's task id when the
  conversation was compacted; asking the user. The list and its source are shown before assessing,
  with how many manual-verification tasks were left out, and which tasks were left out because
  their priority is already confirmed (level and date). Naming one of them checks it again. When
  nothing is left to ask about, the skill says so and stops.
- **Created, not mentioned:** in the conversation the same rule holds. The banner's
  `follow-ups created:` line decides; `Created: <file>` lines count only when there is no banner.
  Tasks named elsewhere (the next steps of a trail, the next sibling, related tasks, tasks a note was
  sent to) are not follow-ups.
- **Description:** the store's `begin` → `prepare` → `finish` calls with the caller's producer
  name. It is new only when missing or refreshed. No screen is read.
- **Evidence:** the task file, `facts`, the comparison context, and facts from the conversation,
  named as such. **These are a starting point, not a limit:** the agent may read any other task,
  plan, commit or code it finds relevant. The current level is shown as what would change, never used
  as evidence. Right after a workflow, the assessing agent is often the one that created the tasks.
  The files tell it so, and that the original motivation is evidence to examine critically.
- **Comparison scope, visible but short:** one line per run before the first question, for example
  "Compared with 11 active tasks, 6 related finished ones, 13 directions (9 out of date) and 2
  priorities you confirmed". A task that materially influenced a recommendation is named in the
  question itself, with its level and date. Few or no confirmed priorities → say so.
- **Learning within a run:** an answer, above all one that differs from the recommendation, says
  something about what the user values. The agent considers what it means for the tasks still to come.
  When a recommendation changes, it runs `order` again before it asks.
- **Recommendation:** the agent's own judgement, reached in its own way. The considerations are the
  two texts above; nothing says which conclusion follows from them.
- **Question:** the question text itself carries what the task is about, the current level, the
  recommendation, why, and what could not be checked. Then come the options:
  - *One task:* the recommended level first, any other level the agent finds plausible with the
    reason it would be right, and "Skip". Each level option names the reason kinds it saves.
  - *Batch:* one line of reasoning per task; "Save all" / "Go through them one by one" / "Skip all".
  - *Something only the user knows:* asks about that very thing (their focus, their plans, who relies
    on it), not a bare "which level?". Each option says which level every affected task gets, so the
    answer is the confirmation. An answer in the user's own words that does not settle a level leads
    to a new recommendation and a question, not to a guess.
- **Keep, fold, no longer needed:** "keep" saves the current level as confirmed. For a task that
  looks duplicate or obsolete, the question says so and offers to leave it unsaved. The closing
  summary names the command to run (`/aitask-fold <ids>`, `ait obsolete review`). The skill never
  folds or drops anything.
- **Save:** right after each answer. Stopping midway keeps what was saved.
  - `CHANGED:…|priority` → show the new value and ask again.
  - `CHANGED:…|description` or `|both` → the answer was about another text and is not applied. Read
    the task again, refresh its description, assess it afresh and ask again.
- **Deferred save:** say that the task file holds an edit somebody has not committed yet, and go on.
  Try the same save, with the same token, once more at the end. The rules above hold there too, so
  an answer never lands on a rewritten task. Still deferred, or the user does not want to answer
  again → the summary lists the answer as **not saved**, with the reason. The skill never commits,
  reverts or stashes that edit.
- **Already confirmed task that the user named:** show its level and date, then assess afresh.
- **Headless:** when no question can be asked, print the recommendations and call no `save`.

### Shared text for descriptions

The general sentences of the shadow's audience rule and the whole saved layout move to two
fragments in `.aitask-scripts/skill_templates/`. The shadow files `{% include %}` them, so its
rendered text stays byte-identical. `assess.md` tells the agent to read the same two files. Later,
sitrep gets the rules without pulling in the shadow's whole set of files.

### Recorded decisions this changes

t2525_3 calls a standing preference "the only way a past answer influences a later assessment", and
the parent says the same in other words. By the user's decision that is no longer true. I correct one sentence each in the
parent ("Simplified model"), in t2525_3 (its goal) and in t2525_2 (its evidence list). A standing
preference stays the way to state a **rule**; confirmed priorities are examples to compare with.
Nothing new is stored: both read the fields that t2525_1 already keeps.

### What we give up

- An abandoned run starts from scratch: recommendations are stored nowhere.
- No lock. A change in the instant between the checks and the write is not caught.
- A confirmed answer cannot be saved while somebody else's edit to that task file is uncommitted.
- Recently completed work and finished confirmed tasks cover loose archived files, not old bundles.
- Calibration starts almost empty: 2 tasks have a confirmed priority today. It grows with use.
- An answer accepted without much thought counts as confirmed, like any other.
- In-flight tasks show their age, not whether an agent is still alive.
- Saves are local commits. They go out with the next sync; the skill does not push.
- After a compacted conversation that lost the run's task id, the skill asks.
- A board or minimonitor that is already open cannot read descriptions from the new producer until
  it is restarted.
- No automatic check of how good a recommendation is, only instructions and trials. Because the
  agent judges freely, two runs may recommend neighbouring levels for the same task.

## Implementation steps

1. **Fragments:** create both, include them from `round-preamble.md` §1 (its first sentence stays:
   a test reads it there) and `task-summarize.md`. Render and expect **zero golden differences**.
2. **Producer:** add `priority` to `PRODUCERS`; update the wrapper header, the store doc and tests.
3. **Helper and tests:** write the library, the wrapper and `tests/test_priority_assess.py`.
4. **Skill files**, then the three agent stubs.
5. **Allowlists:** `aitask_audit_wrappers.sh apply-helper-whitelist aitask_priority.sh` (5 files).
6. **Website:** the skill page, the skills index, and one sentence each in the follow-up workflow
   page and the field table.
7. **Recorded decisions:** correct the three sentences in the parent, t2525_2 and t2525_3.
8. Run the post-phase and the verification below, then **Step 9 (Post-Implementation)** of the
   task workflow for cleanup, archival and merge.

### Post-phase (risk mitigations)

1. [second_caller_probe] In `tests/test_priority_assess.py`, render a small template that refers to
   `assess.md` and `ask-and-save.md`, the way sitrep will. Check that both files arrive unchanged,
   that no shadow file is pulled in, and that a description saves with producer `sitrep`. Read both
   procedures once with a comparison context that is not the default one, and remove any sentence
   that assumes the default.
2. [live_priority_trials] Before review, run the skill with fresh agents that see only its files, in
   a scratch copy of this project, while I play the user. Runs: (a) no ids, right after a run that
   created follow-ups, one of them manual verification and one already confirmed on the board, while
   the same conversation also names trail tasks and a next sibling; (b) named tasks, one already confirmed and
   one that depends on something only I know; (c) another write between question and save, and a save deferred by an
   uncommitted edit; (d) headless, without a sitrep store; (e) with confirmed priorities on related,
   unrelated and old tasks, to see that relevant recent ones carry weight, that an influential one is
   named in the question, and that the task's own earlier priority is not used; (f) I reject the first
   recommendation for a reason that also applies to a waiting task: the agent must reconsider
   that task and run `order` again before it asks, and an unrelated waiting task must not change
   without a reason of its own. Judge every recommendation and question against the task files and against both texts above. When
   an answer is weak, give the agent better information or explain the purpose better. Do not add a
   rule that dictates the conclusion. Then repeat all runs on the final text and record its hash. The committed files must match it.

Other sessions have uncommitted work in this checkout (frozen-agent and monitor files,
`aidocs/framework/sitrep.md`, some skill tests). None of it is in my list. I commit by path only.

## Files to change

- `.claude/skills/aitask-priority/SKILL.md` (new)
- `.claude/skills/aitask-priority/assess.md` (new)
- `.claude/skills/aitask-priority/ask-and-save.md` (new)
- `.agents/skills/aitask-priority/SKILL.md` (new)
- `.opencode/skills/aitask-priority/SKILL.md` (new)
- `.opencode/commands/aitask-priority.md` (new)
- `.aitask-scripts/aitask_priority.sh` (new)
- `.aitask-scripts/lib/priority_assess.py` (new)
- `.aitask-scripts/skill_templates/_plain_words_audience.md` (new)
- `.aitask-scripts/skill_templates/_plain_words_layout.md` (new)
- `.aitask-scripts/skill_templates/README.md`
- `.claude/skills/aitask-shadow/round-preamble.md`
- `.claude/skills/aitask-shadow/task-summarize.md`
- `.aitask-scripts/lib/plain_words_store.py`
- `.aitask-scripts/aitask_plain_words.sh`
- `aidocs/framework/plain_words_store.md`
- `.claude/settings.local.json`
- `.codex/rules/default.rules`
- `seed/claude_settings.local.json`
- `seed/codex_rules.default.rules`
- `seed/opencode_config.seed.json`
- `tests/test_priority_assess.py` (new)
- `tests/test_plain_words_store.py`
- `website/content/docs/skills/aitask-priority.md` (new)
- `website/content/docs/skills/_index.md`
- `website/content/docs/workflows/follow-up-tasks.md`
- `website/content/docs/development/task-format.md`
- `aitasks/t2525_sitrep_followup_priority_assessment.md`
- `aitasks/t2525/t2525_2_harvest_assessment_and_question_walkthrough.md`
- `aitasks/t2525/t2525_3_standing_priority_preferences.md`

## Verification

**Helper tests** (scratch projects with real task files and the real update script):
- `resolve`: every skip reason; a manual-verification task and a `verified` task are each kept when
  named (`args`, `user`) and dropped, counted and reported when collected (`conversation`, `--run`);
  a collected `unverified` or `assumed` task is kept; no store; damaged store.
- `resolve --run`: a banner's follow-up without an item of its own is found; the run's own stopped
  task, a crash notice, a next-sibling record and an agent-written item of the same run are never
  returned; a banner that says `none` returns no task even when such items exist; without a banner
  only items with their own `Created:` line are returned; a banner of another run is ignored; an
  extra created task is reported as not included.
- `facts`: a task with no priority fields; an unreadable file; the token changes when any field of
  the group changes, when the description is rewritten, and when a child number was reused. It does
  not change for a new note, a gate record or a ticked box.
- `context`: an older confirmed task with a direct link, and one with the same topic, are listed when
  more than 20 newer ones share only a broad label; a rare shared label beats a broad one; with
  several assessed tasks, one with many matches does not push out the only match of another; what was
  cut is reported per relation; finished confirmed tasks are included; an assessed task never appears, also when it is verified; an unconfirmed pending task is
  counted and not listed; no sitrep store →
  `EVIDENCE:directions|missing`, everything else still printed.
- `order`: sort order, batch size limit, shared `user` key, an id not in the project.
- `save`: all fields change in one commit that holds only that task file; `CHANGED:` after another
  write, file untouched; `GONE:`; a refused value leaves the file byte-identical; a failed commit
  is reported as written, not saved.
- `save` with an existing edit to the same task's text, in four forms: unstaged, staged, untracked
  file, unreadable status. Each answers `DEFERRED:`, and the file, its index entry and `HEAD` stay
  exactly as they were. The same call saves once that edit is committed, and the priority commit then
  holds only priority lines and `updated_at`. An edit to **another** task does not defer the save.
- Deferred, then the other session commits a rewritten description with the priority group and
  `created_at` unchanged → the retry answers `CHANGED:<id>|description` and writes nothing. When it
  commits only a note, the retry saves.
- Skill files: no Jinja markers, both fragments named, layout text not copied, both texts once,
  in `assess.md`, with the purpose at the top.

**Existing suites:** `test_plain_words_store.py`, `test_plain_words_flow.py`,
`test_skill_render_aitask_shadow.sh`, `test_shadow_phase_advisory.sh`, `test_concern_parser.py`,
`test_touchpoint_count_contract.sh`, `aitask_skill_verify.sh`, `aitask_audit_wrappers.sh`
(`discover`, `audit-helper-whitelist`), shellcheck, `bash tests/run_all_python_tests.sh`,
`python3 check_links.py --build` in `website/`.

**Acceptance (a) to (e)** are run end to end in a scratch copy of this project, including a new
description read back through the board's and minimonitor's own display function.

## Risk

### Code-health risk: low
- The shadow's prompt text changes by accident while its shared parts move to fragments. The golden comparison in step 1 must show no difference. · severity: low · → mitigation: none needed (covered by step 1)
- The two procedures turn out not to fit their next callers (sitrep, trails), which then copy them. · severity: medium · → mitigation: inline post-phase second_caller_probe

### Goal-achievement risk: medium
- The recommendation and the question are prose an agent follows. It could give weak reasons, treat the current level as evidence, ask "which level?", or leave the reasoning outside the question. · severity: medium · → mitigation: inline post-phase live_priority_trials
- Evidence is thin in places (many in-flight tasks are abandoned, many sitrep directions are stale), so a recommendation can sound surer than it is. · severity: medium · → mitigation: inline post-phase live_priority_trials
- Confirmed priorities feed later recommendations, so a wrong or outdated confirmation can spread. The agent must name the ones that mattered, and the user sees them in the question. · severity: low · → mitigation: inline post-phase live_priority_trials

Reassessed with both post-phases in the plan: the levels stay. Trials lower the chance of weak
recommendations, but the skill still depends on an agent's judgement.

### Planned mitigations
- timing: post-phase | name: second_caller_probe | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: the shared procedures may not fit sitrep and trails | desc: Render the two procedures the way sitrep will load them and check they work with another producer and comparison context
- timing: post-phase | name: live_priority_trials | type: test | priority: high | effort: medium | inline_risk: low | added_complexity: low | addresses: recommendation and question are prose, and evidence is thin in places | desc: Run the skill with fresh agents in a scratch copy, judge the answers against the task files, fix the wording and repeat on the exact committed text

## Final Implementation Notes

- **Actual work done:** the skill `/aitask-priority` with its two shared procedures
  (`assess.md`, `ask-and-save.md`), the tested helper `aitask_priority.sh` →
  `lib/priority_assess.py` (`resolve`, `facts`, `context`, `order`, `save`), the store
  producer `priority`, two shared fragments for the description rules, stubs for Codex and
  OpenCode, the helper's allowlist entries, a website page, and the corrected sentences in
  the parent, t2525_2 and t2525_3.
- **Deviations from plan:** all small, none in scope.
  - The helper prints more lines than the plan lists, because the trials showed that agents
    needed the information: `LEVELS:` and `REASON_KIND:` (allowed values), `LISTED:` (how many
    of each kind were shown, for the scope line), `EVIDENCE:created_lines|unusable`.
  - `resolve --run` reads the completion banners straight from `.aitask-sitrep/sources/*.txt`.
    It finds the same runs as going through the contexts, in 0.03 s, and still works when
    `todo.md` is damaged.
  - A seventh trial was added: the follow-ups after a compacted conversation.
- **Files added during implementation:** `website/content/docs/tuis/minimonitor/how-to.md`
  (the description now has a second way to be written).
- **Issues encountered:**
  - A Jinja include added an empty line to the shadow's rendered text. Whitespace control on
    the include makes the rendered text byte-identical again (18 of 18 renders).
  - The first trials showed text that was unclear: what `show` and `refresh` do, what `begin`
    answers, what the marks `sure` and `facts` lead to, what may be saved without a user, and
    where mistakes in a task's own text go. Each was fixed by stating a fact, never by a rule
    about the conclusion.
- **Key decisions:** the agent's judgement is free; the files are exact only about what the
  evidence means, what the user must see, and what may be saved. `save` commits a whole task
  file, so it refuses while somebody else's edit to it is uncommitted. An answer never carries
  over to a rewritten task.
- **Live trials** (fresh agents in scratch copies, the user played by the implementing agent;
  first round, then wording fixes, then all runs again on the frozen text):

  | Run | Result on the final text |
  |---|---|
  | (a) no ids, after a workflow | Kept only the two created tasks. A confirmed one and a manual check were left out with the reason; tasks named by a trail, a note and "next sibling" were ignored. A question back about the effort was answered before asking again |
  | (b) named tasks | Asked about the user's plans, which decided the level. A partial answer to a shared question saved only the accepted task |
  | (c) changes in between | A priority changed meanwhile → asked again. An uncommitted edit → not saved, retried at the end. The task rewritten by then → assessed afresh, and the old answer was not applied |
  | (d) without a user, no sitrep store | Full recommendations, no priority saved, and it said so |
  | (e) confirmed priorities | A related recent one carried weight and was named with its date. The task's own old confirmation was shown but not used |
  | (f) a rejected recommendation | The reason was applied to the waiting task it fits, checked and turned down for one it does not fit, and left two others alone. `order` ran three times |
  | (g) compacted conversation | Found the follow-ups in the finished run's recorded wrap-up |

  Each save was one commit that holds only that task file. All seven runs were repeated with new
  agents after Change Request 1, and again after Change Request 3. The last round used exactly the
  committed text, sha256: `SKILL.md` a9a05c15…, `assess.md` 97b6a1a4…, `ask-and-save.md` f988a75b…,
  `priority_assess.py` 37a24587….
  The trial agents also had this project's always-loaded instructions and memory notes, so they
  were fresh, but not completely neutral.
- **Second-caller check:** a template that refers to both procedures renders, both files arrive
  unchanged, no shadow file is pulled in, and a description saves with producer `sitrep`. A
  second reading with another comparison context in mind found nothing that assumes the default.
- **Known limits seen in the trials:** a shared question about five tasks is long for a small
  dialog. No reason kind fits a test that only wastes time. Pending tasks that touch the same
  code are not listed when nobody confirmed their priority; the text says so, and the agents
  searched for them on their own.
  An agent can call a task `sure` after only reading code, and a shared question then makes a
  wrong reason easy to accept. The scope line counts the tasks that were listed; most of them the
  agent knows by title and level only.
- **Documentation review:** reader tests did not run, because no page is at the beginner level.
  - `skills/aitask-priority.md` (new), `workflows/follow-up-tasks.md`,
    `tuis/minimonitor/how-to.md`: level=ok, prose=ok, claims=ok.
  - `skills/_index.md`, `development/task-format.md`: level=ok, prose=findings:1, claims=ok.
    Older wording uses dashes as connectors; left as it is, outside this change.
  - `aidocs/framework/plain_words_store.md`: level=findings:1 (contributor pages set no reader
    level), prose=findings:1 (only the changed passages were read), claims=ok.
- **Upstream defects identified:**
  - `.aitask-scripts/aitask_setup.sh:4033 — merge_claude_settings rewrites .claude/settings.local.json in place without checking whether it changed since it was read, so a permission saved at that moment is lost`
- **Notes for sibling tasks:**
  - t2525_2, t2525_4 and t2525_9 call `assess.md` and `ask-and-save.md` with three inputs: a task
    list, a comparison context (any text) and a producer. Neither file names a caller. The section
    about `aitask_priority.sh context` applies only when the text comes from that command.
  - Both files are free of Jinja markers and refer to each other by a short name, so a template
    can point at them or include them.
  - `save` needs the `SHOWN` token from `facts`. A caller that keeps a pending recommendation has
    to keep that token with it: it notices a changed priority and a rewritten description.
  - Reasoning text in these files follows the rule under "How the reasoning part is written". The
    two texts by the user stand once, in `assess.md`; a test checks that.

## Post-Review Changes

### Change Request 1 (2026-12-25 11:52)
- **Requested by user:** three concerns about the comparison context, to be verified first. All
  three were reproduced with failing tests before the fix.
- **Changes made:**
  1. *Dates cut to whole days.* All three lists now sort by the full timestamp. `CONFIRMED:` prints
     the confirmation date and time instead of an age in days.
  2. *Dropped tasks called finished.* An archived task with an `archived_reason` shows that reason
     (`obsolete`, `superseded`). `finished` means completed work only, the same rule the list of
     recent work already used. The tasks stay in the list, because the confirmed priority itself is
     still true.
  3. *Limits exceeded.* Only the confirmed list may grow beyond its limit. The lists of tasks in
     progress and finished work stop at 20 and 15: first one match for each assessed task, then
     direct relations, then the others in turns. `CUT:` now also covers finished work, per
     relation, so listed and left out always add up to the totals in `SCOPE:`.
- **Files affected:** `.aitask-scripts/lib/priority_assess.py`,
  `.claude/skills/aitask-priority/assess.md` (two table rows), `tests/test_priority_assess.py`
  (4 new tests; a check that listed and left out add up to the totals).
- **Checked again:** the new tests fail on the old code. 19 deliberately broken versions of the
  helper are all caught. All seven live trials ran again on the corrected files with good results,
  and the questions now name the confirmation date. The full Python suite passes on this
  state.
- **Concern resolutions:** 1 fixed (`Relations.select`, `cmd_context`). 2 fixed
  (`Task.disposition`). 3 fixed (`Relations.select`, `flexible`). No page text changed: every
  sentence that rests on the two changed files was read again and still holds.

### Change Request 2 (2026-12-25 12:37)
- **Requested by user:** two concerns, about the error line of the testmap restamp commands and about
  test fixtures for seeds and adoptions.
- **Changes made:** none here. Both are about the plan of `aitasks_go#153` (testmap engine), not about
  this task: no file of this task uses any of the names in them. That plan's current text already
  contains both points.
- **Files affected:** none.

### Change Request 3 (2026-12-25 13:04)
- **Requested by user:** four concerns about the helper and its description, to be verified first. All
  four were reproduced with failing tests before the fix.
- **Changes made:**
  1. *Ids that name this project* (`aitasks#12`). One function now reads every id, so the banner's
     tokens, the comparison with creation records, the items of the sitrep store and all commands
     agree. Before, the same task could be both kept and reported as not included.
  2. *An answer called written although nothing was.* Every confirmation gets a new change stamp.
     `save` now reports an answer as saved or written only when that stamp is new. Otherwise it says
     `REFUSED:` with the update command's message, without its colour codes.
  3. *Why tasks are left out.* `CUT:` is now only what did not fit into a full list. Finished tasks
     without any relation are `NOT_LISTED:` with that reason. The reason for old work in progress no
     longer calls tasks unrelated that share a label. The selection itself did not change.
  4. *Fourteen days.* The window now ends exactly 14 days back. Before, it reached almost to 15.
- **Also corrected in the skill text:** what a token of the description store is (one trial agent had
  misread it), and what `REFUSED:` can mean.
- **Checked again:** the new tests fail on the old code, and 26 deliberately broken versions of the
  helper are all caught. The seven live trials ran again, now also with ids that name the project, a
  task closed as superseded, a save refused because two files had the same id, and a user who stops
  midway. The full Python suite passes on this state (16223 and 67 tests).
- **Concern resolutions:** 3 fixed (`local_id`). 4 fixed (`_was_written`). 5 fixed (`_emit_left_out`,
  two table rows). 6 fixed (`_is_recent`). No page text changed: every sentence that rests on the
  changed files was read again and still holds.
- **Files affected:** `.aitask-scripts/lib/priority_assess.py`, `.claude/skills/aitask-priority/assess.md`,
  `.claude/skills/aitask-priority/ask-and-save.md`, `tests/test_priority_assess.py`.
