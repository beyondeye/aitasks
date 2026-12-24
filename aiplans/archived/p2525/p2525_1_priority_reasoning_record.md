---
Task: t2525_1_priority_reasoning_record.md
Parent Task: aitasks/t2525_sitrep_followup_priority_assessment.md
Sibling Tasks: aitasks/t2525/t2525_2_harvest_assessment_and_question_walkthrough.md, aitasks/t2525/t2525_3_standing_priority_preferences.md, aitasks/t2525/t2525_4_on_request_assessment_and_backlog_sweeps.md, aitasks/t2525/t2525_5_standalone_aitask_priority_skill.md, aitasks/t2525/t2525_6_verified_priority_in_ls_pick_board.md, aitasks/t2525/t2525_7_verified_priority_filter_in_stats.md, aitasks/t2525/t2525_8_trail_wave_rule_for_unverified_followups.md, aitasks/t2525/t2525_9_aitask_priority_trail_mode.md
Base branch: main
Output branch: main
plan_verified: []
---

# Plan — t2525_1: priority reasoning record (simplified)

## Context

A task's `priority` is a bare word today: nothing says why it was set or whether
the user ever agreed. This task adds that to the task's frontmatter, and nothing
else.

The first version of this plan had a separate history store with its own writer,
recovery and sync rules. The user dropped it on 2026-12-24, for two reasons:
- Simplicity and low maintenance cost come first.
- **A priority describes a task's importance under present conditions.** Every
  reassessment looks at those conditions afresh, and an earlier level carries no
  weight of its own. A preference that should influence later assessments must be
  kept explicitly, as a standing preference (t2525_3). So nothing needs to read
  past decisions.

This changes requirements recorded in t2525 and its children, so the plan also
lists those edits.

## Design

**Four optional fields beside `priority`**, all in the task file:

| Field | Meaning |
|---|---|
| `priority_reasons` | list of kinds from a fixed vocabulary |
| `priority_explanation` | one line of free text, at most 500 characters |
| `priority_verified_at` | when the user last confirmed this level |
| `priority_changed_at` | change stamp for code: UTC epoch milliseconds plus a random suffix, `1766561460123-9f3a1c02` |

Kinds: `edge_case`, `blocks_in_flight`, `correctness_risk`, `cleanup`,
`user_facing`, `enables_planned`, `current_focus`, `out_of_focus`.
`priority_verified_at` is for people: local `YYYY-MM-DD HH:MM`, like the other date
fields. No code compares it with another time to decide what came first.

**The change stamp** does two jobs:
- **Order.** `updated_at` moves on every edit, so a later label change could make an
  older priority change win. Milliseconds in UTC order two changes in the same
  minute and across time zones.
- **Forcing the merge rule to run.** Our merge code is called only when git reports
  a conflict. The stamp is always the line directly after `priority:`, and every
  supported write gives it a new value, so two diverging changes always touch the
  same line. The suffix covers equal milliseconds: in sampled merges with equal
  stamps, 23 of 2957 merged cleanly without it, and 0 of 2975 with it.

**One consistency rule.** A write that changes the group clears the verification
date unless it sets one: the date vouches for the whole group as the user confirmed
it. A changed level also drops the old reasons and explanation, unless the same
call sets them. A write that changes the group or sets the date gets a new stamp,
so confirming an unchanged level counts as a change. That is all the logic there is.

**Who sets the verification date:**
- **Board**: Save with a changed priority sets it to now. Save, Commit and Revert
  otherwise work as today. The board is the only place that infers a user decision.
- **`ait update`**: only when `--priority-verified-at` is passed. Neither mode
  infers anything, so a level changed in the interactive mode loses its date.
- **Skills**: pass the flags after the user has confirmed.

**Sync: the latest priority change wins, as a whole group.**
1. Same group on both sides: keep it.
2. Only one side differs from the common ancestor: take that side. This also
   covers an edit made in a text editor, which sets no stamp.
3. Both differ: the higher stamp wins, by milliseconds, then by suffix. The same
   side wins whichever machine merges. A valid stamp beats a missing or malformed
   one. With no valid stamp on either side: remote, as today. `updated_at` is never
   used. Never a prompt, never unresolved.

The rule must read each side's own file, not the conflicted one. Git merges lines
that do not conflict before our code runs. In a test this paired one side's new
level with the other side's verification date, which reads as `verified` for a
level the user never saw.

**State reader** (Python, `priority_state(metadata)`): `verified` with a valid
date; else `unverified` when `followup_kind` is present; else `assumed`. A
malformed date is never `verified`. A bash version is left to t2525_6, its first
bash user.

## What we give up

- **No list of past decisions.** Only the current reasoning is readable. Older
  values need `./ait git log -p -- <task file>`, which is awkward for archived
  tasks. Assessments do not need them.
- **A losing change can disappear.** When two machines change the same priority,
  the older change is replaced without a warning, and may not be in git either,
  because the rebase rewrites that commit.
- **Agent recommendations are not recorded.** Nobody can later compare what was
  recommended with what the user chose.
- **No refusal when two sessions decide at once.** The later one wins.
- **The verification date is taken on trust.** Any caller can pass the flag. An
  edit in a text editor leaves an old date in place.
- **No automatic "out of date" mark on a verified priority**, only its age.
- **The board cannot confirm an unchanged level.** That needs the skill or the flag.
- **"Latest" trusts the machines' clocks.** A clock that is wrong can order two
  changes wrongly.
- **Text editor edits carry no stamp**, so git can still merge one cleanly with a
  change from another machine.

## What we remove

Compared with the previous plan: the history directory, its writer command and
locks, pending files and crash recovery, the two-session token, the pairing inside
the shared commit function, the sync sweep changes, the owner mapping, and the
board's worker, commit dialog and Revert changes. Files to change drop from 33 to
19, and new code files from 4 to 1.

## Implementation

### Pre-phase (risk mitigations)

1. [baseline_neighbour_tests] Before any edit, run the neighbour suites listed
   under Verification and record pass or fail per file in the scratchpad. After
   the change, compare per assertion: name failures that were already there, fix
   new ones.

### Main steps

1. **Revise the task files** as listed under "Requirement changes", in one
   path-scoped `aitask_task_commit.sh` commit. This covers every section of each
   file, "Decisions already taken" and the acceptance lists included. Before the
   commit, search all ten files for the old terms (history, separate store, writer,
   basis, recorded recommendation, earlier decision or reasoning, stale) and settle
   each hit: reword it, or keep it because it still holds. Inbox notes stay as they
   are.

2. **`lib/priority_state.py`** (new, stdlib only): the vocabulary, the group's
   field names in their fixed order, `priority_state(metadata)`, the stamp's
   maker and parser, `apply_user_priority_change(...)` for the board, and
   `--check-reasons <csv>` for bash.

3. **`aitask_update.sh`**, following `plan_approved_at`:
   - Parse, save/restore, emit after `priority:` with the stamp first, and pass at all three
     `write_task_file` call sites (new positionals 41–44).
   - Flags, each clearing with `""`: `--priority-reasons CSV`,
     `--priority-explanation TEXT`, `--priority-verified-at now|"YYYY-MM-DD HH:MM"`.
     `priority_changed_at` has no flag.
   - The stamp comes from `EPOCHREALTIME` (Bash 5). Where that is missing (Bash 4),
     from the Python stamp maker in `lib/priority_state.py`. Without either, the
     priority write is refused with the `ait setup` hint, never stamped in whole
     seconds.
   - Refuse before any write: unknown kinds (also when Python is missing), a
     malformed date, an explanation over the limit or with control characters.
     The explanation is written as a double-quoted YAML string.
   - One helper applies the consistency rule in batch mode and in
     `interactive_save_locked`.
   - `--project` already refuses flags outside its list; no change.

4. **`board/board_detail_screen.py`**: in `save_changes`, when the priority
   changed, call `apply_user_priority_change` before the existing save. It puts new
   keys directly after `priority`; the YAML writer would otherwise append them at
   the end, where two inserted stamps need not conflict.

5. **Sync**
   - `lib/task_automerge.sh`: extract stages 2 and 3 the way stage 1 is, and pass
     them as `--local-file` and `--remote-file`.
   - `board/aitask_merge.py`: resolve the group with the three rules above, from
     those files (from the conflicted text when they are not given). `priority`
     leaves `_PROMPTABLE_FIELDS`; `effort` is unchanged.

6. **Docs**: the format block in `CLAUDE.md` and the seed, with the generated
   instruction files; `task-format.md`, `task-management.md` (flags), `sync.md`
   (merge table), and one sentence in the board `reference.md`.

7. **Tests**
   - `test_priority_state.py`: the state table with malformed dates, the
     vocabulary, the stamp's format, and the board helper.
   - `test_priority_fields_roundtrip.sh`: the fields survive an unrelated update,
     a parent rewrite when a child completes, an interactive save and a board
     save, with quotes, `#`, `:` and non-ASCII text in the explanation. The
     consistency rule in both modes. Confirming an unchanged level twice in one
     minute gives a new stamp each time. A changed reason alone clears the date. With
     `EPOCHREALTIME` unset, as on Bash 4, the stamp still has real milliseconds, and
     falls in order between two Python stamps taken before and after; with Python
     missing too, the write is refused and the file is unchanged. Both
     writers put the stamp directly after `priority:`. A refused flag leaves the
     file byte-identical.
   - `test_aitask_merge.py`: the three rules; equal milliseconds with different
     suffixes, with the sides swapped; missing and malformed stamps. Existing cases
     that expect "remote wins" for `priority` are updated.
   - `test_sync_branch_mode_automerge.sh`, with real clones and the real writers:
     - one side changes the level, the other confirms the old level, with
       `updated_at` and the stamp's milliseconds forced equal. The merge rule runs
       and one side's whole group survives. Control: with equal suffixes too, a
       disjoint pair merges cleanly into a mix.
     - two level changes in one minute, then a later label edit on the older side:
       the newer priority wins and the label survives.
     - the stage 2/3 case above. It must fail when the driver reads the conflicted
       text instead.
   - `test_board_priority_cycle.py`: Save sets the date, Revert restores the file.

Commits, archival and merge follow task-workflow **Step 9 (Post-Implementation)**.

## Requirement changes in the parent and siblings

Three principles go into the parent, and the rows below follow from them:
- **Every assessment is fresh.** It weighs present conditions only. The current
  level and its explanation are shown as what would change, never used as evidence.
  Only standing preferences carry over.
- **A pending assessment is not history.** It is an unanswered question, and it
  lives only as sitrep's existing todo item. The stand-alone skill keeps its
  recommendation in the conversation and saves nothing until the user answers.
- **No pending recommendation is used unchecked.** t2525_2 owns one inexpensive check
  in code, and every route runs it before showing or reusing an item: harvest
  walk-through, sweep, named task, `/aitask-priority` and `--trail`. The item stores
  what the check needs:
  - the task's change stamp;
  - a digest of the task's own description, plus its `depends` value;
  - the id and status of each task its reasoning names (a blocker, work in flight).

  It is out of date when any of these changed, when a standing preference it used no
  longer applies, or after a fixed age. The digest is the one the plain-words store
  already computes (`normalize_task`, `sha256_text`). `updated_at` is not used: it
  misses an edit in the same minute and one made in a text editor. An unnecessary
  refresh now and then is accepted. An out-of-date item is marked and never offered as the default answer;
  it is assessed again first.

| Task | Change |
|---|---|
| t2525 (parent) | Add the three principles. "Dated history", "separate store" and "split storage" become: current reasoning in the frontmatter, older values in git. Drop "later reassessments must read the earlier user reasoning". "One writer and one record" becomes the `ait update` flags. A decision made elsewhere is noticed by re-reading the task, not refused by a lock. "Staleness" applies to pending questions only; verified tasks show their age. Note these exceptions beside "everything decided on 2026-12-14 still holds". |
| t2525_1 | Every section rewritten to this plan: Goal, "What to build", "Decisions already taken", "Points to settle" and acceptance. In "Decisions already taken", the separate history store, the dated entries and "future reassessments must consider previous user reasoning" are removed, and the 2026-12-24 decisions that replace them are recorded. The board bullet becomes "Save sets the date". |
| t2525_2 | Earlier user reasoning on the task is no longer evidence. The recommendation, reasons and evidence are stored in the pending sitrep item, not "through the writer of child 1". An item closes when the task is `verified` **and** its change stamp differs from the one stored in the item; dates are not compared. New acceptance cases: a confirmation in the same minute as the item closes it, also with an unchanged level; an agent's change does not close it but makes it out of date; an item whose named blocker has been finished is not reused; nor is one whose task had its description or `depends` changed, also in the same minute or in a text editor. It builds the freshness check and adds it, with the reuse of pending items, to t2525_5's procedure, which lands first. |
| t2525_3 | It becomes the only way a past answer influences a later assessment. "The reasoning stays on the task's own history" becomes the task's current reasoning. Repeated reasoning is counted over the reasons on verified tasks now, and only leads to a proposal the user must accept. Expiry marks pending questions only. |
| t2525_4 | "Reuse an existing assessment" means a pending sitrep item that passes the freshness check. Unanswered sweep results become the same items as t2525_2's. Verified tasks are offered again by age. |
| t2525_5 | Drop "earlier user decisions" from the evidence, "save the recommendation", and "record the basis and check it". A re-check of a verified task shows its current level and date, then assesses afresh. The reuse of a pending item, and its acceptance case, move to t2525_2 with the freshness check. Save the answer with the `ait update` flags. Re-read the task just before saving; if `priority_changed_at` moved since it was shown, show the new value and ask again. |
| t2525_6 | Adds the bash state reader and shows reasons and explanation in the task detail, as untrusted text. `priority_changed` is raised when an unfinished member is `verified` and its level differs from the trail's stored one. |
| t2525_7 | A re-verified task counts from its latest date only. |
| t2525_8 | None. |
| t2525_9 | A pending item is reused only after the freshness check. The trail and the importance answer go into the explanation text instead of a recorded basis. The importance answer is asked again on each run; it lasts only if the user keeps it as a standing preference. |

## Files to change

- `.aitask-scripts/lib/priority_state.py` (new)
- `.aitask-scripts/aitask_update.sh`
- `.aitask-scripts/lib/task_automerge.sh`
- `.aitask-scripts/board/aitask_merge.py`
- `.aitask-scripts/board/board_detail_screen.py`
- `CLAUDE.md`
- `AGENTS.md`
- `.codex/instructions.md`
- `.opencode/instructions.md`
- `seed/aitasks_agent_instructions.seed.md`
- `website/content/docs/development/task-format.md`
- `website/content/docs/commands/sync.md`
- `website/content/docs/commands/task-management.md`
- `website/content/docs/tuis/board/reference.md`
- `tests/test_priority_state.py` (new)
- `tests/test_priority_fields_roundtrip.sh` (new)
- `tests/test_aitask_merge.py`
- `tests/test_sync_branch_mode_automerge.sh`
- `tests/test_board_priority_cycle.py`

## Verification

- The tests above.
- Neighbours: `test_plan_approved_at_roundtrip.sh`, `test_followup_kind_*`,
  `test_integration_fields_*`, `test_update_*`, `test_sync*.sh`,
  `test_agent_instructions.sh`, then `bash tests/run_all_python_tests.sh`.
- `shellcheck` on the changed scripts; `python3 check_links.py --build` in
  `website/`.
- By hand in a scratch project: change a priority on the board and Save (date
  set, nothing committed), Revert (gone). Set all fields with `ait update`, then
  change only the level (reasons, explanation and date gone).

## Risk

### Code-health risk: medium
- `aitask_update.sh` and `aitask_merge.py` rewrite every task file; a missed call site or a wrong group rule would drop fields or change how priorities merge · severity: medium · → mitigation: inline pre-phase baseline_neighbour_tests

### Goal-achievement risk: low
- None identified. The narrower goal is the user's decision, and what it gives up is listed above.

### Planned mitigations
- timing: pre-phase | name: baseline_neighbour_tests | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: shared writer and merge driver changing behaviour | desc: Record neighbour suite results before any edit and compare after

## Post-Review Changes

### Change Request 1 (2026-12-24 17:00)
- **Requested by user:** five concerns: (1) sync falls back to the conflicted text when a side cannot be read; (2) the same explanation with different YAML quoting counts as a change; (3) impossible calendar dates are accepted; (4) the 500-character limit counts an emoji as two; (5) the board test seeded its reason in memory only.
- **Changes made:** (1) `task_automerge.sh` leaves the file a conflict and warns; `aitask_merge.py` refuses when a given side is unreadable; regressions with stage 2 and stage 3 unreadable. (2) `--requote-explanation` compares decoded text. (3) `--check-date` uses the state reader's own rule. (4) the counting rule is stated in the help, the error and the docs. (5) the reasons are seeded on disk.
- **Files affected:** `task_automerge.sh`, `aitask_merge.py`, `priority_state.py`, `aitask_update.sh`, `task-format.md`, `task-management.md`, and the tests `test_priority_state.py`, `test_priority_fields_roundtrip.sh`, `test_sync_branch_mode_automerge.sh`, `test_board_priority_cycle.py`, `test_aitask_merge.sh`.
- **Concern resolutions:** (4) fixed on `task-format.md` and `task-management.md`; the others changed no documented behaviour.

### Change Request 2 (2026-12-24 17:20)
- **Requested by user:** a direct `aitask_merge.py` call without the two sides returned `PARTIAL:priority` but had already written the mixed group.
- **Changes made:** it is now an error, before anything is written; the conflicted file stays byte-identical.
- **Files affected:** `aitask_merge.py`, `test_aitask_merge.sh`.

## Final Implementation Notes
- **Actual work done:** the four fields, `lib/priority_state.py` (vocabulary, state reader, stamp, board write, checks for the shell), three `ait update` flags with the consistency rule in `resolve_priority_group`, the board Save, and the merge of the group from git stages 2 and 3. The parent and eight child task files carry the simplified model.
- **Deviations from plan:** the driver flags are `--ours-file` / `--theirs-file`, not `--local-file` / `--remote-file`, because `--rebase` swaps what "local" means. They are required for a diverging priority: there is no fallback to the conflicted text. The merge also puts the group directly after `priority:` (`group_after_priority`); without that, keys only the remote side had were appended at the end. The planned "equal suffix" control was replaced: under the real writer's rules a search of 12879 pairs found no clean mix with equal stamps, so the control uses edits without a stamp line, which do mix.
- **Files added during implementation:** `tests/lib/test_scaffold.sh`, `tests/test_aitask_merge.sh`
- **Issues encountered:** `test_aitask_merge_boardgroup.sh` has a source guard on the name `base_args` in `task_automerge.sh`; that name was kept. `test_bounded_run.py::test_keyboard_interrupt_kills_the_child` fails when the suite is started from a background shell, also without this change, and passes alone. `test_scratchpad_app.py::test_06_fixed_retry_delay_then_recovery` failed once in a sharded run and passes alone.
- **Key decisions:** the explanation is carried as its raw YAML scalar, so an unrelated update keeps it byte for byte; only a call that sets one decodes it. An explicit date and any non-empty reasons or explanation need Python. A change stamp needs it only on Bash 4.
- **Documentation review:** `task-format.md` level=ok prose=ok claims=ok; `task-management.md` level=ok prose=findings:1 claims=ok; `board/reference.md` level=ok prose=findings:1 claims=ok; `commands/sync.md` level=findings:1 prose=findings:1 claims=ok; reader tests not run (no beginner pages). Findings, both left as is: the unchanged text of the last three pages was read only in part; `sync.md` already had status and exit-code tables on an intermediate page.
- **Upstream defects identified:** None
- **Notes for sibling tasks:**
  - Read the state with `priority_state(metadata)`; never compare `priority_verified_at` with another time. To see whether a priority changed, compare `priority_changed_at` for equality.
  - Save a confirmed answer in one call: `ait update --batch <id> --priority L --priority-reasons … --priority-explanation … --priority-verified-at now`. Without the date flag a change clears the date.
  - The explanation is untrusted text: escape it when rendering (t2525_6).
  - The kinds and labels are `PRIORITY_REASONS` in `lib/priority_state.py`; do not copy the list. Reasons are written in that order; a hand-written different order counts as a change when the same set is submitted.
  - A bash state reader does not exist yet (t2525_6).
  - Any new writer of `priority` must use `apply_user_priority` or `ait update`, so the stamp stays the line after `priority:`.
