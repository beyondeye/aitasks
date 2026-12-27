---
Task: t2525_2_harvest_assessment_and_question_walkthrough.md
Parent Task: aitasks/t2525_sitrep_followup_priority_assessment.md
Sibling Tasks: aitasks/t2525/t2525_3_standing_priority_preferences.md, aitasks/t2525/t2525_4_on_request_assessment_and_backlog_sweeps.md, aitasks/t2525/t2525_6_verified_priority_in_ls_pick_board.md, aitasks/t2525/t2525_7_verified_priority_filter_in_stats.md, aitasks/t2525/t2525_9_aitask_priority_trail_mode.md
Archived Sibling Plans: aiplans/archived/p2525/p2525_1_priority_reasoning_record.md, aiplans/archived/p2525/p2525_5_standalone_aitask_priority_skill.md, aiplans/archived/p2525/p2525_8_trail_wave_rule_for_unverified_followups.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2525_2 — Priority questions in sitrep: assess harvested follow-ups, then walk through them

## Context

Finished runs create follow-up tasks whose priority is an agent's guess. t2525_5 built
`/aitask-priority`, which assesses tasks, asks the user and saves the confirmed level. Nothing yet
applies it to the follow-ups sitrep harvests, and an assessment is lost if the user does not answer
in that conversation.

After this task, a harvested follow-up is **eligible for assessment as soon as it is harvested**,
whichever way its run is triaged. Assessing it stores a **pending priority question** in the sitrep
list, and a new shortcut **`>i`** ("is it important?", key `i` in the sitrep TUI) goes through them.
A pending question is reused only while the facts behind it still hold. One helper answers "what is
eligible and in which state", for `>t`, `>a`, `>i`, `>n`, the refresh, and later t2590's Catch up.

## The states of a follow-up

Computed by one function, `survey()`, from the harvest's records, the task files as they are now, and
the stored questions. Each eligible follow-up is in exactly one state:

| State | Meaning | Who acts |
|---|---|---|
| `unassessed` | nobody has assessed it; no question exists | the agent |
| `outdated` | a question exists, but its facts changed or it is over 7 days old | the agent, again |
| `waiting` | assessed and still valid: **awaiting the user's decision** | the user |
| `settled` | already decided, picked, folded or finished; the next refresh closes the question | nobody |
| `unchecked` | its files cannot be read now; never reported as zero work | shown with the reason |

**Eligible** = an open task of this project that harvest's own records show as created by a run
(banner `follow-ups created`, or a `Created:` line in the item's own passage), or a task item the
agent wrote from an approved `>t` / `>a` review because the harvest missed it. Left out: `verified`
tasks, `manual_verification`, tasks or questions the user dismissed, other projects (counted).
Whether the run was triaged, and whether its frozen agent still exists, plays **no part**. Nor does
the task item being `done`: a task that was picked and then released becomes eligible again.

## Decisions

| Point | Decision |
|---|---|
| Where the assessment runs | In the sitrep agent's turn, through **one shared procedure** called from three places: the end of `>t`, the end of `>a`, and `>i`. Harvest and refresh stay free of model calls |
| `>a` and frozen agents | The assessment comes **after** `focus complete` and after the verdict, so it can never delay either. A priority question counts as `tracked`, never as an open decision: the agent reads finished and can be dropped with every question still open. Eligibility rests on the store, so dropping the agent loses nothing |
| `>t` / `>a` declined ("Not now") | No assessment then. The follow-ups stay `unassessed`, and `>n` and `>i` still find them |
| Limit | 10 assessments per pass. The helper picks them: oldest first, alternating between `unassessed` and `outdated`, unused places going to the other kind. New arrivals queue behind, and neither kind can starve the other |
| `>n` | One **optional** line for `>i` whenever `unassessed`, `outdated` or `waiting` is above 0, also with no question in the list. It is no tier: it takes none of the five entries, does not affect "clean", and never stops `>n` from going on with `>p` |
| Order of the questions | **One question per task**, in the sorted order: levels of disagreement, then uncertainty, then preference. No batches and no combined question for a shared preference key. (`order` groups: tried on real tasks, it put one 4 levels off into a batch with one 0 off, ahead of one 2 off.) `/aitask-priority` on its own keeps its batches |
| Item shape | `kind=question`, `derived=agent`, `group=next`, ref `priority:t<N>[_<M>]`: a machine-readable mark, one item per task. Store format 4 → 5, as for the `push:` and `recover:` refs |
| Where the recommendation lives | In one retained passage (`priority question v1`, `key=value` lines) that the item's context points at. Nowhere else |
| Out-of-date question | Stays open; refresh writes `out of date: <what changed>` as its outcome, which the list and TUI show. It is never offered as a default answer |

**Out of scope:** the redesign and any TUI counts (t2590); one named task, scoped sweeps, storing
unanswered `/aitask-priority` results and roadmap scoring (t2525_4); standing preferences (t2525_3).
**Given up, on purpose:** the last check covers every question that comes from a stored
assessment; a standalone `/aitask-priority` assessment that was never stored is not checked again, and
neither is a change while the user is reading that one question (`save` still catches a changed
priority or text); a replaced passage stays on disk unread; a task named in the reasoning that
moves into an old archive bundle causes one unnecessary re-assessment.

## Steps

### Pre-phase (risk mitigations)

1. [pin_resolve_run_before_refactor] Before editing `priority_assess.py`, copy the live store and
   task tree to the scratchpad and save `resolve --run <task>` for every run named in that list. Run
   it again on the same copy right after the refactor in step 2. The answers must be identical. Save
   the output of `order` for a fixed set of lines the same way.

### 1. Store: the `priority:` ref (`lib/sitrep_todo.py`, `aitask_sitrep_todo.sh`)

1. `PRIORITY_REF_FORMAT = 5`, `parse_priority_ref`, a branch in `normalize_ref`, and the "needs
   format=5" refusal in `parse_todo`, each beside its `recover:` counterpart.
2. `_check_item_values`: a `priority:` ref needs `kind=question`. `add` and `update` refuse the ref.
3. New verb `priority-apply --ref --expect-rev absent|<rev> --title --context-file -`, modelled on
   `op_recovery_apply`: one atomic write that creates the item, replaces its context, or reopens a
   `done` one. A `dismissed` item is left alone (`KEPT:c<N>|dismissed`). Closing uses `set-state`.
4. `unassigned_items` leaves these items out; they are not lines of work and would inflate `>d`.

### 2. One shared helper (new `lib/priority_pending.py`)

It imports `priority_assess.py`, never the other way round; `aitask_priority.sh` sends the three new
verbs to it. The refresh, the skills and a future TUI use the same functions.

**What a stored assessment holds.** A reused question must be answerable in a conversation that
never saw the assessment, so everything `ask-and-save.md` needs is either stored or reread:

| Needed to ask | Source on reuse |
|---|---|
| recommended level, reason kinds, explanation, `sure\|unsure`, `facts\|user:<key>` | stored |
| other plausible levels, each with what would make it right | stored |
| comparison scope line, and when the assessment was made | stored; shown as "Assessed on <date>: compared with …" |
| tasks that influenced it: id, status, level, confirmation date | stored, and compared with their files: a difference makes the question outdated, so what is shown is also current |
| what could not be checked; what the task's text lacks or has wrong; duplicate or no longer needed, and why | stored, `none` when there is nothing |
| what the task is about | reread from the plain-words store (written again there if missing) |
| current level, `SHOWN` token for `save`, titles | reread with `facts` |

**Freshness of the judgement itself.** The `SHOWN` token does not cover `depends` (it hashes the
priority group, the creation time and the text without frontmatter). `facts` therefore prints one
more line, `ASSESSED:<id>|<token>` = the `SHOWN` token plus a digest of `depends`, taken when the
agent starts to read. `keep` requires that token and compares it before storing. `SHOWN` and `save`
stay as they are.

Functions:

- `render` / `parse` of the passage: the stored fields above, the `ASSESSED` token and
  `priority_changed_at` (or `none`). t2525_3 adds its preference line here.
- `out_of_date(question, task, named, now) -> [reasons]`: the token's three parts (priority,
  description, `depends`), each influencing task's status, level and confirmation date, and the age.
  An unreadable passage is out of date. The assessed task's dates are never compared.
- `settled(question, task, why) -> outcome | None`: task archived, folded, finished or picked, or
  `verified` **and** `priority_changed_at` differs from the stored one.
- `survey() -> Survey`: every follow-up with its state, runs, evidence, item ids and reasons, plus
  the counts. Raises when the store cannot be read; it never returns zeros for that.
- `next_batch(survey, limit, runs=None, skip=()) -> (chosen, remaining)`: the queue rule above.

Verbs, `KEY:field|…` like the existing ones:

- `pending [<id>...]`: one line per follow-up (`UNASSESSED:` / `OUTDATED:` / `WAITING:` / `SETTLED:`
  / `UNCHECKED:`), each `WAITING:` followed by its stored fields; then
  `QUESTION:<n>|<id>|<steps>|<current>|<recommended>`, one per waiting task in asking order; then
  `SUMMARY:unassessed=…|outdated=…|waiting=…|settled=…|unchecked=…|other_project=…`.
- `pending --summary`: only the `SUMMARY:` line. An unusable store answers
  `SUMMARY_FAILED:<why>`; no store yet answers `NO_STORE`.
- `pending --batch 10 [--run <task>]... [--skip <id>,...]`: `ASSESS:<id>|new|outdated|<run>|<title>`
  per chosen task, then `REMAINING:unassessed=…|outdated=…` for what the pass leaves. With `--run`
  it takes only the `unassessed` follow-ups of those runs.
- `keep <id> --assessed <token> --priority … --reasons … --sure|--unsure --depends-on
  facts|user:<key> [--named <id>=<status>/<level>,…]`. The rest comes on stdin as `WHY:`, `SCOPE:`,
  `OTHER:<level>:`, `UNCHECKED:`, `TEXT:` and `DUPLICATE:` lines. All keys but `OTHER` are required
  (`none` is an answer), so a forgotten part is refused, not lost. `--named` carries status and level
  as `facts` or `context` printed them; `keep` compares them with the files. One mapping covers their
  different words: `archived`, `finished` and `Done` all mean closed, an `IN_FLIGHT:` line stands
  for `Implementing`, a `RECENT:` line for `finished`. `assess.md` states it, a test covers each.
  `CHANGED:<id>|<priority, description, depends or named:<id>>` → nothing stored, assess again.
  Refuses in code: verified, manual verification, dismissed, gone, no store.
- `settle`: closes every settled question through `set-state --batch` with revs.

**Two small extractions in `priority_assess.py`, answers unchanged:**

- `cmd_order` splits into the sort and the grouping. `order` still does both; `QUESTION:` lines use
  the sort only.
- `_run_banner` / `_run_created_lines` become one collector that keeps the **evidence per run** and
  decides nothing: every completion banner with its value (an explicit `none` is kept apart from no
  banner) and time; every item with its own `Created:` line; every task item from an approved review
  (`derived=agent`, origin `skill=aitask-sitrep`, with a `capture:` passage); and what could not be
  read. Each caller applies its own rule:
  - `resolve --run`, as today: the newest banner wins, `none` is an answer, other created lines are
    `NOT_INCLUDED`, a readable banner is used beside a damaged list, review items are not looked at;
  - `survey()`: everything the harvest or an approved review recorded, each with its evidence
    (`banner`, `created_line`, `review`) and all its runs; a damaged list is a failure.

### 3. Refresh (`lib/sitrep_refresh.py`)

New check `priority` using `settled()` and `out_of_date()`: settled → `done` with the reason, else
`open` with an empty or `out of date: …` outcome. Unreadable or failed → `unverified`, nothing
written (the parent's skip rule for `recovery` widened to `priority`). It creates no questions.

### 4. Frozen agents (`lib/frozen_processing.py`)

`_attribute()` puts an item with a `priority:` ref under `tracked` before any other rule: named by
the review marker, related, or carrying the agent's task or window as origin. Module doc updated. The
drop gate itself does not read the list and is not touched.

### 5. Sitrep TUI (only what the new item needs)

- `NEXT_STEPS["priority"]`: `Decide how much {ref} matters{outcome}`; How: press `{k_priority}` to go
  through the questions with the agent (`>i`). `classify`, `CLASS_ITEM_TYPE`, `DEFAULT_KEYS` follow.
- `AgentRequest("request_priorities", "i", "Priorities", ">i")`, store-wide, shown where `>n` is, in
  `CHANGED_DEFAULT_ACTIONS` so a saved shortcut on `i` is settled. `v` is not offered on these items.

### 6. Skills

- New `.claude/skills/aitask-sitrep/priority-questions.md`, no template markers:
  - **A. Assess a batch** (shared by `>t`, `>a`, `>i`): `pending --batch 10`, with `--run` from `>t`
    and `>a`; `context`; `aitask-priority/assess.md` with producer `sitrep`; `keep` each result as
    soon as it is ready, so an interruption loses at most one. `CHANGED:` → assess that one again. Nothing is asked. A result that could
    not be kept is named and passed to `--skip` for the rest of the session. Closes with the
    numbers, always apart: "10 assessed. Not assessed yet: 118. Out of date: 3. Waiting for your
    decision: 14."
  - **B. Walk through (`>i`)**: `settle`, then the counts. Something waiting **and** something to
    assess → one question: "Assess the next 10, then go through all" (default) / "Go through the 14
    waiting ones now". Only one of the two → do that. Then `pending`, and
    `aitask-priority/ask-and-save.md` with its `QUESTION:` lines as the given order: one question per
    task. The check before each question is that procedure's own (below); here, a task assessed again
    is stored with `keep` and the order is taken from `pending` again. The same when an answer
    changes a later recommendation. Recommendation and reasoning stand **inside** the question text.
    Stopping is possible at any point. At the end: `settle`, the counts, and the offer of the next
    batch while any remain.
- `SKILL.md.j2`:
  - `>i` capability, `>?`, greeting menu, request list, allowed verbs;
  - `>t`: last step runs A for the triaged runs;
  - `>a`: new last step after the verdict runs A for this agent's run, also on the "review already
    done" path, so an interrupted assessment resumes. A failure there changes nothing in the verdict.
    An agent without a task has no run to filter by: its follow-ups are eligible (run `-`) and are
    left to `>i`, and `>a` says so;
  - `>n`: one more read (`pending --summary`) and the optional line, with the three counts apart. If
    that read fails, the optional line says so; the list may still be clean;
  - guardrail: one stated exception, a priority the user just confirmed, through
    `aitask_priority.sh save`.
- `aitask-priority/assess.md`: before judging, `pending <ids>`; a `WAITING:` answer with its fields
  is the complete hand-over for that task, everything else is assessed. `/aitask-priority` now,
  t2525_4 and t2525_9 later, get the same check. The hand-over list also names the `ASSESSED` token,
  and for each influencing task its id, status and level as printed.
- `aitask-priority/ask-and-save.md`: "**When the caller gives an order**, skip `order`: ask one
  question per task in exactly that order, also for tasks that share a `user:` key." A reused
  assessment is asked with its own date and comparison scope. Without a given order the grouping
  stays as it is.
- `aitask-priority/ask-and-save.md`, **the last check before every question**, for every caller. Its
  one owner is this file; sitrep's text only refers to it. Directly before showing a question, run
  `pending <ids>` for each task in it whose question comes from a **stored pending assessment**, all
  members of a `batch` or `user` question included. Only the source counts, not when or by whom it
  was stored: also one kept minutes ago in this conversation, and one kept again after a
  re-assessment. In sitrep that is every question:
  - `WAITING:` → still valid;
  - `SETTLED:` → leave the task out and say why (decided elsewhere, picked, finished);
  - anything else (`OUTDATED:`, `UNCHECKED:`, no line, a failed read) → assess it again with
    `assess.md`. Sitrep stores the result with `keep`, so it is checked again before it is asked.
    Standalone does not store it; its question then comes from the fresh assessment, which is exempt.
  When a task was left out or assessed again, do not show the prepared question: order the remaining
  tasks again (`order`, or the caller's order), build the question anew and check that one.
- `aitask-priority/SKILL.md` says the sitrep question closes by itself.
- Regenerate the three sitrep goldens; `aitask_skill_verify.sh`.

### 7. Docs and hand-over

- `aidocs/framework/sitrep.md`: item kind, format 5, the state table, refresh rule, `>t` / `>a` /
  `>n` / `>i`, tests. A short "For other surfaces" paragraph: use `survey()` or `pending --summary`,
  never re-derive eligibility.
- Website pages of the sitrep skill, sitrep TUI and `/aitask-priority`. t2584_4 owns two of them right
  now (`tuis/sitrep/how-to.md`, `reference.md`): check their git status before editing; with foreign
  uncommitted edits there, do every other file first and ask before touching these two.
- After landing, notes to t2590 (the helper, the counts, `>i`), t2525_4 (reuse, batch rule) and
  t2584_4 (priority questions never keep an agent unfinished).

### Post-phase (risk mitigations)

1. [trial_priority_questions_on_sample_run] In a scratch project with really harvested runs, have a
   fresh agent follow the final skill text, with the user's answers supplied by the trial: `>t`, `>a`
   alone, `>n` with no question yet, and `>i` in two passes over more than 10 follow-ups, the second by
   a new agent that only has the stored questions. Also standalone `/aitask-priority` over reused
   assessments, with a blocker finished between two questions. In the first `>i` pass, where the same
   agent assesses, stores and asks, a blocker named by the last question finishes after the first
   answer; once that task was re-assessed and stored, its `depends` changes too. Both times it must be
   assessed again before it is asked. Check:
   nothing is asked while assessing; no task file changes before an answer; an outdated question is
   assessed again first; one question per task, in the given order; reasoning is inside the question
   text; the three counts are kept apart;
   `>n` still goes on with `>p`. Correct the text and repeat until a trial passes on the exact final
   wording.

## Files to change

- `.aitask-scripts/lib/sitrep_todo.py`
- `.aitask-scripts/aitask_sitrep_todo.sh`
- `.aitask-scripts/lib/priority_pending.py` (new)
- `.aitask-scripts/lib/priority_assess.py`
- `.aitask-scripts/aitask_priority.sh`
- `.aitask-scripts/lib/sitrep_refresh.py`
- `.aitask-scripts/lib/frozen_processing.py`
- `.aitask-scripts/sitrep_tui/sitrep_tui_model.py`
- `.aitask-scripts/sitrep_tui/sitrep_tui_requests.py`
- `.aitask-scripts/sitrep_tui/sitrep_tui_actions.py`
- `.claude/skills/aitask-sitrep/SKILL.md.j2`
- `.claude/skills/aitask-sitrep/priority-questions.md` (new)
- `.claude/skills/aitask-priority/SKILL.md`
- `.claude/skills/aitask-priority/assess.md`
- `.claude/skills/aitask-priority/ask-and-save.md`
- `aidocs/framework/sitrep.md`
- `website/content/docs/skills/aitask-sitrep.md`
- `website/content/docs/skills/aitask-priority.md`
- `website/content/docs/tuis/sitrep/reference.md`
- `website/content/docs/tuis/sitrep/how-to.md`
- `tests/golden/skills/aitask-sitrep/SKILL-default-claude.md`
- `tests/golden/skills/aitask-sitrep/SKILL-fast-claude.md`
- `tests/golden/skills/aitask-sitrep/SKILL-remote-claude.md`
- `tests/fixtures/sitrep/build_store.sh`
- `tests/fixtures/sitrep/store/todo.md`
- `tests/fixtures/sitrep/store_v4/todo.md` (new)
- `tests/fixtures/sitrep/expected_list_v4.txt` (new)
- `tests/test_priority_pending.py` (new)
- `tests/test_priority_assess.py`
- `tests/test_sitrep_todo.sh`
- `tests/test_sitrep_todo_format.py`
- `tests/test_sitrep_refresh.py`
- `tests/test_frozen_processing.py`
- `tests/test_sitrep_skill_contract.sh`
- `tests/test_skill_render_aitask_sitrep.sh`
- `tests/test_sitrep_tui_app.py`
- `tests/test_sitrep_tui_requests.py`

## Verification

**Integration regressions** (real harvest, writer, focus and refresh in scratch repositories):

1. **Frozen-agent-only triage.** Freeze an agent whose run created follow-ups; complete its review and
   linked triage through the `>a` commands, never `>t`. `pending --batch 10 --run <task>` names its
   follow-ups. With every question kept and still open, the status is finished, the next action is
   drop, and the real drop succeeds. After the drop the questions are still `waiting`. Control:
   without the `tracked` rule the agent reads unfinished.
2. **Refresh without triage.** Harvest and refresh only: the follow-ups are `unassessed`, the triage
   question stays open, and no question was created and no model was called.
3. **More than 10.** 25 follow-ups: three passes give 10, 10 and 5, oldest first, with `REMAINING`
   15, 5 and 0. New follow-ups arriving between passes queue behind. With 12 outdated ones added,
   each pass contains both kinds. A kept one moves from `unassessed` to `waiting`; a skipped one
   does not block the rest.
4. **`>n` before any question.** In a store with harvested follow-ups and no `priority:` item, the
   exact command the skill's `>n` names reports the unassessed count. The contract test also pins
   that the line is optional, stands outside the tiers and the clean rule, and that an unusable store
   reads as failed, not as zero.

5. **Order.** Confident tasks 4, 2 and 0 levels off, an unsure one, and two sharing a `user:` key:
   the `QUESTION:` lines give one task each, in the sorted order. The same input to `order` still
   gives its batches (existing `OrderTests` unchanged).
6. **Edits around `keep`.** `depends` edited between `facts` and `keep` → `CHANGED:…|depends`,
   nothing stored; edited after storing → outdated. The same pair for the description, the priority,
   and an influencing task's status and level. Control: with only the `SHOWN` token, the first case
   is wrongly stored.
7. **Reuse without context.** `keep` in one process, `pending <id>` in another: every row of the
   "Needed to ask" table comes back word for word or from its named source. `keep` refuses each
   missing part. The trial below repeats it with a second agent that never saw the assessment.
8. **A blocker finishes between two questions**, standalone `/aitask-priority`, no sitrep step
   involved: two stored questions are reused and both read `WAITING`; the first is saved; then the
   blocker named by the second is finished. The check answers `OUTDATED:…|named:<id>` for the second.
   Control: `save` with its unchanged `SHOWN` token would still have been accepted, so the check is
   what catches it. The same for changed `depends`, for one member of a `batch` and of a `user`
   question (only that member is outdated, and `order` over the new values gives the rebuilt
   question), and for a member settled elsewhere. A text test pins the check in `ask-and-save.md` for
   all three question kinds, and that sitrep's file does not carry its own copy.
9. **Run evidence.** `ResolveRunTests` pass unedited. New: a task only an approved review found is
   eligible in `survey()` with evidence `review`, while `resolve --run` for the same run answers
   exactly as before; and a run whose banner says `none` beside a `Created:` line.

**Acceptance of the task:** manual-verification tasks never eligible; no task file changed by `keep`
(byte compare); archived or picked follow-up closed; decided through `save` before or after
the question existed, in the same minute and with the level kept; an agent's priority change makes it
outdated, not closed; blocker finished, `depends` or description changed in the same minute by a
plain write; notes, gate records and ticked boxes change nothing; both sides of 7 days; damaged
passage; dismissed question; released task; reused child number; a follow-up only the review found.
Each freshness reason has a control that fails with that comparison removed.

**Other suites:** store (format 4 reads and upgrades; format 5 content under `format=4` refused),
refresh, frozen, TUI, contract and render tests; `aitask_skill_verify.sh`; `shellcheck` on both
wrappers; `tests/run_all_python_tests.sh`; `check_links.py --build` in `website/`.

**On this repository, read only:** `pending --summary` and `pending --batch 10` against the real list,
a sample of the lines checked by hand, and the time it takes (it runs in every `>n`).

Then Step 9 (Post-Implementation) of the task workflow: commit, archive, push of task data.

## Risk

### Code-health risk: medium
- The first write upgrades this repository's sitrep list to format 5; sitrep TUIs, monitors and worktrees still running older code refuse to read it until restarted or updated (same as the three earlier upgrades) · severity: medium · → mitigation: none, restart them after landing
- `resolve --run` is refactored to share follow-up detection, and `/aitask-priority` depends on it · severity: low · → mitigation: inline pre-phase pin_resolve_run_before_refactor

### Goal-achievement risk: medium
- The skill text decides whether the agent really assesses at the end of `>t` and `>a`, re-checks before asking and puts the reasoning inside the question; scripted tests cannot show that · severity: medium · → mitigation: inline post-phase trial_priority_questions_on_sample_run

### Planned mitigations
- timing: pre-phase | name: pin_resolve_run_before_refactor | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: resolve --run refactor | desc: Compare resolve --run answers for all harvested runs before and after the refactor
- timing: post-phase | name: trial_priority_questions_on_sample_run | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: skill text behaviour | desc: Fresh-agent trial of the final skill text on harvested sample runs, including >a alone, >n and two >i passes
