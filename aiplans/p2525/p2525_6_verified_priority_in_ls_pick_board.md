---
Task: t2525_6_verified_priority_in_ls_pick_board.md
Parent Task: aitasks/t2525_sitrep_followup_priority_assessment.md
Sibling Tasks: aitasks/t2525/t2525_3_standing_priority_preferences.md, aitasks/t2525/t2525_4_on_request_assessment_and_backlog_sweeps.md, aitasks/t2525/t2525_7_verified_priority_filter_in_stats.md, aitasks/t2525/t2525_9_aitask_priority_trail_mode.md
Archived Sibling Plans: aiplans/archived/p2525/p2525_1_priority_reasoning_record.md, aiplans/archived/p2525/p2525_2_harvest_assessment_and_question_walkthrough.md, aiplans/archived/p2525/p2525_5_standalone_aitask_priority_skill.md, aiplans/archived/p2525/p2525_8_trail_wave_rule_for_unverified_followups.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2525_6: show and use the verified state of a priority

## Context

A task's priority is often a default that nobody chose, above all on follow-up tasks that a workflow created. t2525_1 added `priority_verified_at` and one shared reader, `priority_state()` in `.aitask-scripts/lib/priority_state.py`, with three answers:

- `verified`: the user confirmed the priority, with a valid date
- `unverified`: no valid date, and the task is a follow-up (`followup_kind` set)
- `assumed`: everything else

So far almost nothing shows or uses this. After this task, `ait ls`, `/aitask-pick`, the board, trails and the other places that show a priority all report the same state, unconfirmed priorities sort lower, and a priority the user changes marks a trail as stale.

## Decisions

| Point | Decision |
|---|---|
| Hiding unverified tasks by default | Never. They only sort lower. |
| `ait ls` filters | `--unverified-priority` and `--no-unverified-priority`, mutually exclusive. The second returns `verified` plus `assumed`, so every task is in exactly one result. |
| `ait ls -v` | Adds `, Priority state: unverified` or `, Priority state: verified <date>` after `Follow-up:` and before `Plan:`. Nothing for `assumed`, which is the common case. Plain output stays filenames only. |
| `ait ls` sort | blocked, priority, **unverified last**, effort. **Settled with the user:** unblocked tasks stay first, so the rule holds separately among unblocked tasks and among blocked tasks. An unblocked unverified task therefore still comes before a blocked verified one of the same priority. `--tree` keeps its own order. |
| Board marker | Text on the info line beside the effort: `pri?` (unverified), `pri✓` (verified), nothing for `assumed`. Follow-up glyphs are single symbols in the title row, so the two cannot be confused. |
| Board filter | Third add-on, key `u`, label `Unverified`. It cycles off → `only` → `hide` → off. The suffix has a fixed width so the selector does not change size. |
| Trail schema | Add `priority_changed` to the drift enum in both copies. **No** schema or normalization version bump: old documents stay valid and stored digests stay comparable. |

**What this simple version gives up**

- The bash reader handles single-line values only. A `followup_kind` written as a multi-line YAML list reads as `assumed` in `ait ls` and `unverified` in Python. No framework writer produces that form; the library header will say so.
- The board's child-aware rule still shows a parent whose child matches, so a parent card can appear under both filter directions. Set membership itself is exact.
- The trail snapshot does not store the state. The live value is always used.

## Other places that show a priority

| Place | Result |
|---|---|
| Codebrowser history detail | Shows the state |
| Sitrep TUI, details pane | Shows the state. The list's 7-character `Pri/Eff` cell stays as it is: no room. |
| Work report (`TASK:` line and skill) | New `<priority_state>` field; the report says when a priority is unconfirmed |
| Trail detail header and trail cards | Show the state |
| Monitor and minimonitor task dialogs, applink `task_detail` | **Not shown.** They describe a task whose agent is already running, so priority no longer decides what to start. Applink is also a wire protocol shared with the mobile app. |
| Backlog-roadmap rationale | **Not shown.** Its members are mostly follow-ups and it uses priority only as a tie-break. The parser accepts the new field. |
| `ait stats` | Belongs to t2525_7 |

## Implementation

Rule for every file: just before its first edit, run `git diff --quiet HEAD -- <file>`. Many files here have uncommitted edits from other sessions. Of the planned files, only `website/content/docs/tuis/sitrep/reference.md` is dirty now. If it is still dirty at the end, leave it alone and ask the user how to handle that one paragraph. If a required source file becomes dirty, stop and ask.

### Pre-phase (risk mitigations)

1. [baseline_neighbour_tests] Before any edit, run the existing tests listed under Verification and save each file's result and failing assertions in the scratchpad. Later failures are compared with this list per assertion. Never stash or restore files to get a baseline.

### Main steps

1. **Bash reader.** New `lib/priority_state_sh.sh` with one function that takes the raw `priority_verified_at` and `followup_kind` values and sets `PRIORITY_STATE` and `PRIORITY_VERIFIED_DATE`. Pure bash 3.2, no subprocess, because it runs once per task.
   - Strip matching quotes and a trailing ` # comment`.
   - Date: exact `YYYY-MM-DD HH:MM` in ASCII digits, real calendar date with leap years, year 0001 or later, hour 0–23, minute 0–59. Use `10#` for leading zeros.
   - Kind counts as absent for: empty, `""`, `~`, `null`, YAML false words (`no`, `off`, `false`), `[]`, `{}`, and numeric zero. Quoted `"0"` and `"null"` count as present, as in Python.
   - Add the file to `tests/lib/test_scaffold.sh` and to any test that copies `aitask_ls.sh` with its own library list.
2. **`ait ls`.** Source the reader; reset and capture the raw values; add the two flags with a `die` when both are given; add the filter, the `-v` segment, the sort key and the help text.
3. **Trail gatherer.** In `trail_gather.py`:
   - `MEMBER:` gets `<priority_state>` just before `<path>` (9 fields). Update the docstrings, the reader protocol text and `roadmap_policy.parse_members` (split 8, expect 9).
   - Add `priority_changed` to `GATHERER_DRIFT_CODES` and to the trigger matrix.
   - In the digest-independent part of `drift_for_doc`, check each entry that has a snapshot. Raise the reason when the member is active and unfinished (the `_existence_reason` test), its state is `verified`, both the stored and the live level are valid `PRIORITY_LEVELS`, and they differ. Detail text: `priority 'medium' -> 'high'`.
   - Check that the roadmap's own drift handling accepts the new code.
4. **Schema.** Add the enum value to both copies.
5. **Trail skill** (`aitask-trail/SKILL.md.j2`).
   - The "needs a reason to go early" rule applies to members whose state is `unverified`. A `verified` follow-up is treated like new work, whatever its level.
   - Replace "Priority changed on purpose" with the state. New `Priority changed (...)` caveats are no longer written.
   - A stored `Priority changed` line never exempts a member. The old rule wrote it for any level difference, so an agent's edit could have caused it. Only two things let a follow-up go early without a concrete reason, apart from already being `Implementing`: the live state `verified`, or a `Placed by user` caveat.
   - A refresh removes stored `Priority changed` lines. When the member is still `unverified`, the summary names it, quotes the old line as history, and says that `/aitask-priority` can confirm the level. Earlier trail versions keep the original text.
   - `Placed by user` caveats do not change. Update the caveat rule in "Trail JSON authoring rules" too.
   - Step 3.2 and the summary explain `priority_changed`: it only marks the trail; waves move when the user confirms a refresh.
6. **Pick skill** (`aitask-pick/SKILL.md.j2`). Document the new `-v` segment and flags. Show a `Priority state:` line on candidates, omitted for `assumed`. In Step 1, add a second question to the same prompt: all tasks (default) / hide unverified / only unverified.
   - **No priority filter:** the flow stays exactly as it is, including the parent list and the child drill-down.
   - **Either priority filter active:** use a flat list, because filtering parents alone hides matching children (for example the unverified, Ready `t1162_6` under its `assumed` parent). Filter first and limit last, with no row count passed to `ait ls`: `aitask_ls.sh -v --all-levels <priority flag> [-l <labels>] | grep -F '[Status: Ready, ' | head -n 15`. The status match leaves out blocked tasks and parents with pending children. A row limit before it could use up all rows on such parents (56 in the real list today) and hide eligible tasks. The label filter applies to each task's own labels, children included.
   - A selection from the flat list goes straight to the hand-off and never to the Step 2d drill-down, so a child that does not match cannot be offered. A selected child is resolved with the existing `child-file` query and gets the existing `sibling-context` reading, with `is_child` and the parent fields set as in Step 0b.
   - When nothing matches, say so and offer the unfiltered list. The pipe hides the exit status of `ait ls`, so an error message on stderr is reported as a failure, not as "nothing matches".
7. **Goldens.** Regenerate the pick and trail goldens with the documented command, then run `aitask_skill_verify.sh`.
8. **Board.**
   - `board_widgets.py`: a small `_priority_state_marker(metadata)` on top of `priority_state()`, used by `TaskCard` and the trail card.
   - `aitask_board.py`: the add-on in `ViewSelector`, the `u` binding, a visible set, and its intersection in `apply_filter`. Filtering only hides cards; it never writes `boardidx`.
   - `board_detail_screen.py`: one read-only row under Priority with the state and its date, and a collapsible section "Why this priority" with the reason labels (from `PRIORITY_REASONS`; unknown kinds as written) and the explanation. All of it is plain `Content`/`Text`, never parsed as markup.
     - **After saving:** the dialog stays open, and `apply_user_priority` sets a new date and clears old reasons and explanation. The widgets are always mounted, and one method fills them from the task's metadata. `compose` and `save_changes` both use it, so every save also shows changes that the reload picked up from disk. A section with nothing to show is hidden. Switching between Task and Plan (`toggle_view`) must not bring an empty section back.
     - **Long explanation** (up to 500 characters): it wraps over as many lines as it needs, with its own style instead of the one-line `.meta-ro`. This has to work in both apps that open the dialog, `ait board` and `ait trails`.
     - A changed follow-up kind also changes the state, but that edit already replaces the whole dialog.
   - `board_trail_view.py`: state in the detail header and on the card.
9. **Codebrowser, sitrep TUI, work report** as in the table. `TASK:` gets the field just before the path (11 fields), with its contract, helpers and tests updated.
10. **Docs.** User docs for `ait ls`, board, trail skill, codebrowser and sitrep; `aidocs/implementation_trail_design.md` sections 7, 8.2, 8.3, 13 and row A11. Remove the sentence saying that a priority change does not mark a trail stale. Current state only, no version history.

### Post-phase (risk mitigations)

1. [live_trail_trial] When the trail skill text is final, run three previews with fresh agents. Each agent sees only the skill text and its project, stops before saving, and is not told what is expected.
   - **Two real trails** that contain follow-ups. They cover the unverified case only: none of the 13 tasks with a confirmed priority is in a trail today (`ait trail member-of`, complete scan).
   - **One controlled example** in a scratch project under the scratchpad, never in this repository. Its trail has new work at several levels and these follow-ups, none of which has a concrete reason to go early:
     - a pair that differs only in state, one `verified` and one `unverified`, both `high`. Expected: the verified one is ordered by priority with the new work, the unverified one goes to side work.
     - an `unverified` one with a stored `Priority changed` caveat whose new level equals its live level. Expected: side work, the line removed, and the task named in the summary.
     - an `unverified` one with a `Placed by user` caveat. Expected: its place is kept.

   Report which cases each run really reached. If the wording changes afterwards, repeat all three on the new text.

Commit by named paths only, then continue with **Step 9 (Post-Implementation)** of the task workflow.

## Files to change

- `aitasks/t2525/t2525_6_verified_priority_in_ls_pick_board.md`
- `.aitask-scripts/lib/priority_state_sh.sh` (new)
- `.aitask-scripts/aitask_ls.sh`
- `.aitask-scripts/lib/trail_gather.py`
- `.aitask-scripts/lib/roadmap_policy.py`
- `.aitask-scripts/lib/implementation_trail.schema.json`
- `aidocs/implementation_trail.schema.json`
- `aidocs/implementation_trail_design.md`
- `.claude/skills/aitask-trail/SKILL.md.j2`
- `.claude/skills/aitask-pick/SKILL.md.j2`
- `.claude/skills/aitask-work-report/SKILL.md`
- `tests/golden/skills/aitask-trail/SKILL-default-claude.md`
- `tests/golden/skills/aitask-trail/SKILL-fast-claude.md`
- `tests/golden/skills/aitask-trail/SKILL-remote-claude.md`
- `tests/golden/skills/aitask-pick/SKILL-default-claude.md`
- `tests/golden/skills/aitask-pick/SKILL-fast-claude.md`
- `tests/golden/skills/aitask-pick/SKILL-remote-claude.md`
- `.aitask-scripts/board/board_widgets.py`
- `.aitask-scripts/board/aitask_board.py`
- `.aitask-scripts/board/board_detail_screen.py`
- `.aitask-scripts/board/board_trail_view.py`
- `.aitask-scripts/codebrowser/history_detail.py`
- `.aitask-scripts/sitrep_tui/sitrep_tui_model.py`
- `.aitask-scripts/sitrep_tui/sitrep_tui_app.py`
- `.aitask-scripts/lib/work_report_gather.py`
- `tests/lib/test_scaffold.sh`
- `tests/lib/work_report_equiv.py`
- `tests/lib/work_report_flow_equiv.py`
- `tests/test_priority_state_parity.sh` (new)
- `tests/test_priority_state_surfaces.py` (new)
- `tests/test_ls_display_and_filters.sh`
- `tests/test_trail_gather.py`
- `tests/test_trail_skill_contract.sh`
- `tests/test_implementation_trail_design.py`
- `tests/test_roadmap_policy.py`
- `tests/test_roadmap_integration.py`
- `tests/test_roadmap_run.py`
- `tests/test_roadmap_drift_contract.py`
- `tests/test_skill_render_aitask_pick.sh`
- `tests/test_board_detail_screen.py`
- `tests/test_board_keymap_characterization.py`
- `tests/test_board_filter_row_layout.py`
- `tests/test_board_footer_multirow.py`
- `tests/test_work_report_gather.sh`
- `tests/test_work_report_skill_contract.sh`
- `website/content/docs/commands/task-management.md`
- `website/content/docs/tuis/board/reference.md`
- `website/content/docs/tuis/codebrowser/reference.md`
- `website/content/docs/tuis/sitrep/reference.md`
- `website/content/docs/skills/aitask-trail.md`
- `website/content/docs/skills/aitask-pick/_index.md`

## Verification

**Acceptance**

- (a) Drift, in `test_trail_gather.py`: a user decision that changes an unfinished member's level gives `priority_changed`. An agent's change, a same-level confirmation, a landed member and an invalid level give nothing. The digest is equal before and after the change.
- (b) Filters: in a fixture, the two `ait ls` results are disjoint and together equal all Ready tasks. Also checked once on the real task list.
- (c) Order, with the exception the user chose: among unblocked tasks, and separately among blocked tasks, no `unverified` task is above a `verified` or `assumed` one of the same priority. The fixture's effort values would give the opposite order without the new key. A separate cross-group case pins the exception: an unblocked `unverified` task is listed before a blocked `verified` one of the same priority. After approval, write the exception into the acceptance line of the task file, so the task and the behaviour agree.
- (d) `test_priority_state_surfaces.py`: `ait ls -v` and the board agree on every task in a fixture with all three states and malformed values.

**Further checks**

- `test_trail_skill_contract.sh`: the skill no longer tells the agent to write or copy `Priority changed` lines, and says that they never exempt a member.
- `test_priority_state_parity.sh` feeds one table of raw values to both readers: valid, quoted, commented, bad dates, leap days, year 0000, date only, with seconds, and every falsy form of the kind.
- Filtered pick list: `test_ls_display_and_filters.sh` gets a family with mixed states (an `assumed` parent with one `unverified` Ready child, one `assumed` Ready child and one blocked child). `--all-levels` with each filter lists the matching children and none of the others, with and without `-l`. `test_skill_render_aitask_pick.sh` checks that the filtered branch uses `--all-levels`, passes no row count to `ait ls`, applies the `Ready` match before `head`, skips Step 2d and reads the sibling context, and that the unfiltered command is unchanged.
- Limit order: a separate fixture has more than 40 matching parents with pending children that sort before 20 eligible tasks. The exact command from the skill text returns the first 15 eligible tasks in sorted order. As a control, a 40-row limit placed first returns none.
- Detail dialog, in `test_board_detail_screen.py`: open an `unverified` task that has reasons and an explanation, change the priority and save. Without reopening, the state row shows `verified` with the new date and the section is gone, also after switching to Plan and back. Saving only the effort keeps reasons and explanation. A 500-character explanation is readable to its last word at 80 columns, and the dialog's buttons stay reachable.
- A markup-shaped explanation such as `[red]x[/]` appears literally in task detail.
- Changing the board filter leaves every task file byte-identical.
- `ait ls -v` starts no additional process per task because of the reader itself.
- Real-app check: open `ait board`, cycle `u`, open the detail of a verified and an unverified task.

**Existing tests, before and after:** the `test_ls_*`, `test_priority_*`, `test_trail_*`, `test_roadmap_*`, `test_implementation_trail_design`, `test_board_*`, `test_work_report_*`, sitrep TUI and codebrowser tests, `test_skill_render_aitask_trail.sh`, and every test that copies `aitask_ls.sh`. Then the full Python suite, `shellcheck` on the changed scripts, `aitask_skill_verify.sh`, and in `website/` `python3 check_links.py --build`. Independent groups run at the same time, but only a few at once because this machine is already heavily loaded by other sessions.

## Risk

### Code-health risk: medium
- Two positional records (`MEMBER:`, `TASK:`) gain a field, and a missed reader would misparse the path · severity: medium (residual: addressed by inline pre-phase baseline_neighbour_tests) · → mitigation: inline pre-phase baseline_neighbour_tests
- The state rule exists in both bash and Python and could drift apart; the parity test guards this · severity: low · → mitigation: none
- Other sessions edit the same working tree and could mix their changes with these · severity: medium · → mitigation: none (per-file check before the first edit, commits by named path)

### Goal-achievement risk: low
- The reworded trail rules are judged by an agent, so the text can be right and the placement still wrong · severity: low (residual: addressed by inline post-phase live_trail_trial) · → mitigation: inline post-phase live_trail_trial

### Planned mitigations
- timing: pre-phase | name: baseline_neighbour_tests | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: code-health, missed readers of changed records | desc: Record results of the neighbouring tests before any edit
- timing: post-phase | name: live_trail_trial | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: goal-achievement, wave placement wording | desc: Fresh agents preview a refresh of two real trails and one controlled mixed-state example with the final skill text

## Progress and deviations

- [x] Pre-phase baseline: 3372 Python tests passed, 2 skipped; 38 of 38 shell files passed.
- [x] Steps 1 to 10.
- [x] Post-phase trail previews, by three fresh agents that were not told what to expect:
  - Scratch example (all four planned cases reached): the `verified` follow-up moved up to the new
    work, its `unverified` twin stayed in side work, the stored `Priority changed` line was removed
    and quoted with the task named, and the `Placed by user` task kept its place.
  - `trail-crew-runner`: 3 of 3 `unverified` follow-ups in side work, new work first.
  - `trail-artifacts-and-attachments`: 5 of 5 in side work, each with a check of what would go wrong.
  - The real trails hold no `verified` follow-up and no stored caveat, so only the scratch example
    covers those. The wording was not changed afterwards, so no repeat was needed.
- [x] Final test runs. Full Python suite on the committed code: PASSED, 16,624 passed, 6 skipped.

Deviations:

- `ait trails` does not open the task detail dialog; only `ait board` does. The plan said both.
- `lib/priority_state.py` got a small helper, `priority_state_text()`, so the dialog, the trail
  header, the codebrowser and sitrep share one wording. The file was not on the list; the claim was
  added right after the edit instead of before it.
- `tests/test_board_detail_followup_kind.py` and `tests/test_board_bytrail_view.py` were claimed
  and changed: one counts the rows of the dialog, the other pinned the board height at 120 columns.
- The section "Why this priority" comes after "Dependencies & hierarchy", because Risk and Gates
  are meant to come first.
- **Cost of the third filter add-on:** the filter row needed exactly 120 columns before. Now the
  search box moves to its own line below 140 columns, which takes two rows from the board on
  terminals of 120 to 139 columns.

Found on the way, not caused by this task and not fixed here:

- `/aitask-trail --refresh` on a trail with scope `task` or `ad_hoc` stops with
  `ERROR:unknown_task` once a member is archived. The skill replays the stored member list with
  `aitask_trail_gather.sh snapshot --scope task`, which accepts active tasks only. Both real
  previews had to leave the archived member out by hand.

**Documentation review.** Two reviewers read the changed pages in full and checked each new statement
against the code; a fresh reader tested the pick page. It led to these changes:

- Three pages that the plan did not list were wrong or incomplete and are corrected (claimed first):
  `workflows/implementation-trails.md` (said a changed priority never marks a trail stale),
  `tuis/board/how-to.md` and `tuis/trails/how-to.md`.
- Now stated: By-Trail cards carry the marker, marks survive the `u` filter, and confirming a
  follow-up at the level the trail already recorded does **not** mark the trail stale although the
  follow-up is then placed like new work (reached through "refresh anyway").
- Findings in older text are recorded and left alone. The largest: `skills/aitask-pick/_index.md` is
  tagged for newcomers but never says where to type the command or what a task is.

**Shell tests that fail without this change too** (same six on a clean copy of the last commit):
`test_codeagent`, `test_codeagent_discuss`, `test_codeagent_trail`, `test_codeagent_op_wiring`,
`test_find_files`, `test_setup_failopen_probes`. The other 80 files of that batch pass.

**The first full Python run found two real defects of this change**, both fixed:

- The wider filter row dropped the search box to its own line below 140 columns and pushed the cards
  down two rows, which also broke the annotated board screenshot. In that layout the box is now one
  line without a border, so the cards start on the same row at every width (new test
  `test_the_reflow_does_not_move_the_cards`). Below about 108 columns the end of the filter row,
  `u Unverified`, is cut off; the key still works.
- `test_mark_glyphs_single_source` refuses a `✓` in `board_widgets.py`. The marker text now lives beside
  the other state wording, as `priority_state_marker()` in `lib/priority_state.py`.

The other failures of that run came from an overlong `TMPDIR` that I had set (tmux socket paths have a
length limit); those files pass with the normal one, here and on a clean copy of the last commit.
`tests/test_mark_glyphs_single_source.py` was claimed but ended unchanged.

## Post-Review Changes

### Change Request 1 (2026-12-29 09:23)
- **Requested by user:** four review concerns; all four were confirmed against the code.
- **Changes made:**
  1. Pick Step 2b: a child row of the filtered list skips `has-children` (the helper refuses its id, and
     the parent's number would count siblings) and uses its full `<parent>_<child>` id for the notes
     query. The sibling context on selection was already in Step 2a and stays.
  2. Board detail dialog: a save reloads the file first, so it can bring in another session's changes. All
     four selectors (priority, effort, status, type), not only the priority, and the Delete button now
     follow the saved metadata, through `CycleField.show_saved()`, which posts no edit. A value that the
     row does not offer is added to it instead of showing another one.
  3. Bash reader: a quoted value ends at its real closing quote, and zero is recognised exactly as
     PyYAML does. Besides the reported examples, a scratch comparison with the real parser over 156,352
     values shows no difference (530 before the last correction, a comment directly after a quote).
  4. Narrow terminals (`u Unverified` cut off below about 108 columns): a follow-up task, as the
     concern asks. The filter row was already cut off below about 90 columns before this change.
- **Files affected:** `.claude/skills/aitask-pick/SKILL.md.j2` and its three goldens,
  `.aitask-scripts/board/board_detail_screen.py`, `.aitask-scripts/lib/priority_state_sh.sh`,
  `tests/test_skill_render_aitask_pick.sh`, `tests/test_board_detail_screen.py`,
  `tests/test_priority_state_parity.sh`
- **Checks:** the new dialog test fails without the fix (`low` shown, `high` saved).

### Change Request 2 (2026-12-29 10:27)
- **Requested by user:** four more review concerns; all four were confirmed against the code.
- **Changes made:**
  1. Board detail dialog: when a save finds that the task file was also changed elsewhere, it saves the
     edit and then builds the dialog again. This replaces `CycleField.show_saved()` from change request 1,
     which could add `Folded` to the status choices. The offered statuses stay the usual four, and a task
     folded or finished elsewhere becomes read-only. Without outside changes the dialog stays open.
  2. The dialog itself scrolls (`VerticalScroll`, not a focus stop), so a long explanation can be read at
     80x24 with `Page Down`. Title and buttons stay in place; the task text keeps its own scrolling.
  3. Filtered pick list: the command compares the first status field only, leaves out parents that have
     children through the existing `has-children` query, and applies the limit of 15 last. Step 2b no
     longer repeats that query for this list.
  4. The follow-up row was out of date after such a save. The rebuild from point 1 fixes this too, so no
     follow-up task is needed.
- **Files affected:** `.aitask-scripts/board/board_detail_screen.py`,
  `.claude/skills/aitask-pick/SKILL.md.j2` and its three goldens, `tests/test_board_detail_screen.py`,
  `tests/test_ls_display_and_filters.sh`, `tests/test_skill_render_aitask_pick.sh`,
  `website/content/docs/tuis/board/reference.md` (one sentence on scrolling the dialog)
- **Checks:** the new dialog tests fail without the rebuild and without the scrolling container. The
  listing fixture has a control showing that the earlier status match accepted both wrong rows.

### Change Request 3 (2026-12-29 11:06)
- **Requested by user:** two review concerns, both with the disposition follow-up; both were confirmed
  against the code.
- **Changes made:** none in the code. Follow-up tasks:
  - t2675: a failed `has-children` lookup lets a parent into the filtered pick list.
  - t2676: a pending status edit in the board dialog replaces an outside `Done` or `Folded`. This is
    older than this task.
  - t2677: the narrow-terminal label from change request 1, point 4.
- **Files affected:** none

## Final Implementation Notes

- **Actual work done:** every planned step. `ait ls`, `/aitask-pick`, the board (cards, `u` filter, task
  detail), trails, the codebrowser, sitrep and the work report show the same priority state.
  `ait ls` sorts unverified priorities last inside their priority and blocked group. A priority that the
  user changes marks a trail as stale through the new drift reason `priority_changed`, without a change
  to stored digests. The trail skill treats a verified follow-up like new work.
- **Deviations from plan:** see "Progress and deviations". In short: the shared wording lives in
  `lib/priority_state.py`; `ait trails` does not open the task detail dialog; the board's search box
  moves to its own borderless line below 140 columns. After review: the dialog is rebuilt when the file
  changed elsewhere, the dialog scrolls, and the filtered pick command checks for children itself.
- **Files added during implementation:** `.aitask-scripts/lib/priority_state.py`,
  `tests/test_board_detail_followup_kind.py`, `tests/test_board_bytrail_view.py`,
  `tests/test_mark_glyphs_single_source.py` (ended unchanged),
  `website/content/docs/tuis/board/how-to.md`, `website/content/docs/tuis/trails/how-to.md`,
  `website/content/docs/workflows/implementation-trails.md`
- **Issues encountered:** the wider filter row first pushed the cards down (fixed, with a test). The two
  skill render tests share their rendered files, so they must not run at the same time.
- **Key decisions:** unblocked tasks stay first in `ait ls` (user). A stored `Priority changed` caveat
  never exempts a member (user). The filtered pick uses a flat list of parents and children.
  Confirming a follow-up at the level the trail already recorded raises no drift.
- **Documentation review:** 10 pages, claims ok on all, reader test only on the pick page (subagent).
  All findings below are in older text, left as they are and named to the user at the review:
  - `commands/task-management.md`: internal branch name on an intermediate page; the `-v` row omits risk,
    pull request and contributor; two sentences argue with no one.
  - `skills/aitask-trail.md`: "never mutated" leaves out the artifacts entry; three wordy or run-up lines.
  - `skills/aitask-pick/_index.md`: tagged for newcomers but never says where to type the command or what
    a task is; premise-check edge case; two history sentences; contradictory Codex statements; circular
    opening.
  - `workflows/implementation-trails.md`: "Only R writes a new version" leaves out `--refresh`.
  - `tuis/board/reference.md`: terms used before they are explained; three vague or run-up lines.
  - `tuis/board/how-to.md`: narrow-window behaviour belongs on the reference page.
  - `tuis/trails/how-to.md`: none.
  - `tuis/sitrep/reference.md`: "identity receipts" is contributor detail; one run has two names; the `w`
    row leaves out the crash-recovery item.
  - `tuis/codebrowser/reference.md`: two spellings of the codebrowser.
  - `aidocs/implementation_trail_design.md`: no depth field; `r` named instead of `R`; a missing section
    13-D4; `_build_topic_lanes` in the wrong file; a wireframe that contradicts the placement re-check.
- **Upstream defects identified:**
  - `.aitask-scripts/lib/trail_gather.py:1329 — /aitask-trail --refresh on a trail with scope task or ad_hoc stops with ERROR:unknown_task once a member is archived, because the replayed snapshot --scope task accepts active tasks only`
  - `website/content/docs/skills/aitask-pick/_index.md:21 — says Codex finishes the workflow by itself, while line 34 of the same page says that it does not`
- **Notes for sibling tasks:**
  - Python code reads the state with `priority_state()`, and shows it with `priority_state_text()` or the
    card marker `priority_state_marker()`. Shell code sources `lib/priority_state_sh.sh`.
    `tests/test_priority_state_parity.sh` holds the table both readers must agree on; add new forms there.
  - The bash reader handles single-line values only (its header says so).
  - `MEMBER:` now has 9 fields and `TASK:` 11, with the state just before the path.
  - For t2525_7: `ait stats` shows nothing about the state yet.
  - Follow-up tasks from the review: t2675, t2676, t2677. For the two defects above: t2678, t2679.
