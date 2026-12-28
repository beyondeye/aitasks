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
