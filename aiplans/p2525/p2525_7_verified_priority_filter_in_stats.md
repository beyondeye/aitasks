---
Task: t2525_7_verified_priority_filter_in_stats.md
Parent Task: aitasks/t2525_sitrep_followup_priority_assessment.md
Sibling Tasks: aitasks/t2525/t2525_3_standing_priority_preferences.md, aitasks/t2525/t2525_4_on_request_assessment_and_backlog_sweeps.md, aitasks/t2525/t2525_9_aitask_priority_trail_mode.md
Archived Sibling Plans: aiplans/archived/p2525/p2525_1_priority_reasoning_record.md, aiplans/archived/p2525/p2525_2_harvest_assessment_and_question_walkthrough.md, aiplans/archived/p2525/p2525_5_standalone_aitask_priority_skill.md, aiplans/archived/p2525/p2525_6_verified_priority_in_ls_pick_board.md, aiplans/archived/p2525/p2525_8_trail_wave_rule_for_unverified_followups.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2525_7: leave unverified priorities out of the backlog statistics

## Context

Many open tasks are follow-ups that a workflow created with a default priority nobody confirmed: 449 in this repository. They hide how the work you did rank is going.

t2525_1 added the date of your last confirmation (`priority_verified_at`) and one shared reader with three states: `verified`, `unverified` (a follow-up nobody confirmed) and `assumed` (any other task). After this task, the backlog level and net-flow tables can leave the unverified tasks out.

**Changed by the user during planning:** verification matters for the backlog. Finishing a task counts as confirming its priority on that day, and nothing is written to the task. Completion statistics always include every finished task, and there is no completion breakdown by state.

## Decisions

| Point | Decision |
|---|---|
| Turning the filter on | CLI: `--no-unverified-priority`, the same name as in `ait ls`. TUI: key `u`, as on the board, available only on the two backlog panes. Off by default, not remembered between runs. |
| What it applies to | Backlog level, net flow and the `--csv-backlog` export. Everything else, `--csv` included, stays exactly as today. |
| What is left out | A follow-up, for as long as it was open and unconfirmed. `assumed` tasks stay. |
| When a follow-up stops being unverified | On the day you confirmed it or the day it was finished, whichever is first, but never before its creation. A confirmation date in the future does not count yet. "Finished" uses the date the backlog tables already use. |
| Filtered net flow | A follow-up **arrives in the week it stops being unverified**. Departures do not change. One finished without confirmation arrives and departs in the same week: it never adds to the level, and the finished work stays visible. |
| Split of open work | Three rows below "of which children" in the level table: `of which verified`, `of which unverified`, `of which assumed`. They show a task moving between groups. |
| Start date | A note under the level table names the earliest confirmation still on record (here 2026-12-24). Before it, "unverified" tells nothing about your choices. It comes from the data, because other projects start later. |
| Follow-up / new-work grouping | Unchanged and separate. The grouping also recognises old follow-ups from their text; the state only reads the `followup_kind` field. Such old follow-ups stay listed under follow-ups but count as `assumed`. |

**What this simple version gives up**

- Only the latest confirmation is stored. A task confirmed again counts from the new date, and one whose priority an agent changed later counts as not verified, also in past weeks. The docs say so.
- The backlog CSV has no column per state. The unverified part is the difference between an export with and without the filter.

## Approach

`collect_stats()` still reads every task once and needs no new option. For each unverified period it also records a shift: minus one arrival in the creation week, plus one in the week the period ends. The filter adds these shifts to the arrivals. So, for every category and week:

- filtered level = full level − unverified level
- filtered departures = full departures
- this week's level − last week's level = net flow, as today

One function makes the filtered view. The existing tables, export and panes then draw it unchanged, so the CLI and the TUI cannot disagree, and `u` switches without reading files again.

## Implementation

### Pre-phase (risk mitigations)

1. [baseline_neighbour_tests] Before any edit, run the neighbouring tests listed under Verification and save each file's result in the scratchpad. Also save the text report and both CSV exports for a fixed copy of the real task files. After the change, compare: everything must be the same, apart from the additions named in this plan.

### Main steps

1. **Task file.** Rewrite Goal, "What to build", "Points" and "Acceptance" of t2525_7 to the user's decision above, in one path-scoped commit.

2. **`lib/stats_data.py`**
   - `_accumulate_backlog`, after the existing exclusion checks: read the state through `priority_state.py` and book the shift by category and by parent/child, plus the net change per state. Strip quotes and a trailing comment from the date first, because the flat scanner here keeps them.
   - New `StatsData` fields: `backlog_unverified_shift`, `backlog_scope_unverified_shift`, `backlog_state_net`, `priority_verified_since`, and `hides_unverified` (set only by the filtered view). Add them to `_empty_stats_data()` and `merge_stats_data()`: counters add up, the earliest date wins.
   - The shifts and state changes hold **negative** numbers. Combine them only with `Counter.update()`, as `merge_stats_data()` already does. `+` and `+=` between Counters drop every result that is zero or less, which would bring unverified arrivals back (checked: a merged `-2` vanished with both and survived `update()`). A comment at the fields says so.

3. **`lib/backlog_view.py`**, shared by both surfaces
   - `without_unverified(data)`: a copy with the shifted arrivals, made with `Counter.update()`. The original stays untouched, and filtering a filtered copy changes nothing. Categories that drop to zero keep their zero cells, so the CSV has the same rows with and without the filter.
   - `state_levels` on `BacklogAxis`, through the existing `backlog_levels()`.
   - The row labels, the filter text and the start-date note. The filter text gives the number left out, for example "449 open now".
   - One function, used by both surfaces, that answers "did the filter remove every open task?". It is true only when the filtered **level** is zero in every week shown and unverified tasks were open in at least one of them. The message for that case is `No open tasks shown: every task open in these weeks had an unverified priority.`
   - Each table first decides by its own rule whether it has rows, as today. Only a table **without rows** asks this function, so the message never replaces a populated table. A follow-up finished without confirmation shows why: its filtered level is zero in every week, but its arrival and departure are real and stay in the net-flow table.
   - In every other case an empty table keeps today's message. An empty net-flow table does not mean an empty backlog: when other work is still open, it keeps "No backlog arrivals or departures", below the filter line.

4. **`aitask_stats.py`**
   - The flag; the filtered view goes only to the two backlog sections and the backlog export.
   - The three level rows and the note; with the filter on, the unverified row is dropped. A line under both backlog headings then says what is left out, printed before any early return for an empty table; net flow also explains when a follow-up arrives.
   - `priority_filter` (`all` or `no_unverified`) as last column of the backlog CSV, and the filter in its "exported to" message.

5. **Stats TUI**
   - `stats_app.py`: key `u` ("Unverified"). `_show_pane` passes the filtered view to panes of the "Backlog" category only. `check_action` hides the key on every other pane, so their footers do not change.
   - `panes/backlog.py`: the three rows, the note, and with the filter on the same line above the numbers, plus `u` to show all. The line is mounted first, so the empty panes have it too.

6. **Docs**: `board-stats.md` (flag, rows, date rules, CSV column), the Stats TUI page (key, rows), `aitask-stats.md` and the `aitask-stats` skill. Link to the state definitions under `ait ls` instead of repeating them.

7. **Tests**, as listed under Verification.

### Post-phase (risk mitigations)

1. [real_corpus_reconciliation] On the same copy of the real task files, check for all recorded weeks that the three states add up to `TOTAL OPEN`, that filtered level = full level − unverified level, and that text, CSV and TUI rows agree with the filter on and off. Any difference is explained by task or fixed.

Commit by named paths, then continue with **Step 9 (Post-Implementation)** of the task workflow.

## Files to change

- `aitasks/t2525/t2525_7_verified_priority_filter_in_stats.md`
- `.aitask-scripts/lib/stats_data.py`
- `.aitask-scripts/lib/backlog_view.py`
- `.aitask-scripts/aitask_stats.py`
- `.aitask-scripts/stats/stats_app.py`
- `.aitask-scripts/stats/panes/backlog.py`
- `.claude/skills/aitask-stats/SKILL.md`
- `website/content/docs/commands/board-stats.md`
- `website/content/docs/tuis/stats/_index.md`
- `website/content/docs/skills/aitask-stats.md`
- `tests/test_stats_priority_filter.py` (new)
- `tests/test_aitask_stats_py.py`
- `tests/test_stats_backlog_panes.py`
- `tests/test_stats_backlog_panes_live.py`
- `tests/test_stats_multistage.py`
- `tests/test_backlog_view_is_single_sourced.py`

## Verification

**Acceptance**, in the new `test_stats_priority_filter.py`, on a small set of task files with expected values written out by hand:

- Filter on: follow-ups that are open and unconfirmed are missing from both backlog tables, the backlog CSV and the TUI rows, and the three agree.
- For every week, verified + unverified + assumed equals `TOTAL OPEN`.
- A follow-up created in W-5 and confirmed in W-2 is unverified up to W-3 and verified from W-2. With the filter on it arrives in W-2.
- A follow-up finished without confirmation was unverified while open. With the filter on it arrives and departs in its completion week, and its level is zero in every week. In that same project, CLI and TUI both show the net-flow table with `ARRIVALS` 1 and `DEPARTURES` 1 in that week, while the level table shows the new message.
- Every completion table and the `--csv` export are identical with the filter on and off, and no task file changes.

**Further cases**

- Confirmed after completion, before creation, or in the future; confirmed and finished in one week; malformed, quoted and commented dates; confirmed new work (moves from `assumed`, never left out).
- Filtered backlog CSV: each week's `open` minus the previous week's equals `net`, and `departed` matches the unfiltered export.
- `without_unverified()` leaves its input unchanged. 
- Two projects whose merged shift stays negative in one category and week: the negative value survives `merge_stats_data()`, and filtering the merge equals merging the filtered numbers. The same test must fail when the merge or the filter uses `+`. It compares the exported (week, category) pairs of the filtered and the unfiltered CSV as well as the numbers: two Counters count as equal when one lacks its zero entries, although the export then has 8 rows instead of 16 (checked).
- **Everything filtered away**: a project with only open, unconfirmed follow-ups and no archive.
  - CLI and TUI, level and net flow: the filter line is visible and the message is the new one, not "No open tasks found."
  - **Mixed case**: one confirmed task created twelve weeks ago and still open, plus two recent unconfirmed follow-ups. With the filter on, CLI and TUI show one open task in all eight weeks, and the net-flow table keeps its no-movement message, not the "No open tasks shown" one.
  - A truly empty backlog, and one with only excluded tasks, keep their own messages with the filter on.
  - TUI: `u` brings the table back and hides it again, also when the table had the focus.
  - `--csv-backlog` runs through the real command and writes its rows with zeros and `no_unverified`.
- TUI, running headless: `u` shows the line and changes the numbers, a second `u` restores them, `r` keeps the filter, other panes neither offer the key nor change, and both backlog panes still fit 120x40 with the line on.

**Runs**: the `test_stats_*`, `test_aitask_stats_py`, `test_priority_state`, `test_backlog_view_*`, `test_task_category`, `test_work_report_*`, `test_session_key_collision`, `test_tui_group_nav` and shortcut tests, then the full Python suite and `python3 check_links.py --build` in `website/`. Independent groups run side by side. At the end, `ait stats` with and without the flag, and the real `ait stats-tui`.

## Risk

### Code-health risk: low
- `collect_stats()` feeds every statistics table and the work report, so a booking mistake would quietly change existing numbers · severity: low (residual: addressed by inline pre-phase baseline_neighbour_tests) · → mitigation: inline pre-phase baseline_neighbour_tests

### Goal-achievement risk: low
- Small hand-made examples may miss odd dates in the real 3,700 task files, so the weekly sums could fail there · severity: low (residual: addressed by inline post-phase real_corpus_reconciliation) · → mitigation: inline post-phase real_corpus_reconciliation

### Planned mitigations
- timing: pre-phase | name: baseline_neighbour_tests | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: code-health, existing statistics changing unnoticed | desc: Record neighbouring test results and the current report and exports before any edit, and compare afterwards
- timing: post-phase | name: real_corpus_reconciliation | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: goal-achievement, odd dates in real tasks breaking the weekly sums | desc: Check weekly sums and agreement of text, CSV and TUI on a copy of the real task files

## Post-Review Changes

### Change Request 1 (2026-12-30 16:10)
- **Requested by user:** Four concerns, each to be verified first and fixed if valid. All four were valid.
- **Changes made:**
  1. The confirmation date is read with the framework's YAML reader (`_confirmed_date`) instead of a pattern of its own, which rejected `'<date>'# checked`. All date examples of `tests/test_priority_state_parity.sh` now give the same state in the statistics.
  2. The TUI tests ignore the user's own key settings. A new test covers a changed key: it works, and the hint names it.
  3. `merge_stats_data()` refuses a mix of filtered and unfiltered statistics, because the shift of the filtered parts would be applied twice.
  4. `empty_table_message()` takes the levels the caller already has. Each TUI pane calculates them once.
- **Files affected:** `lib/stats_data.py`, `lib/backlog_view.py`, `aitask_stats.py`, `stats/panes/backlog.py`, `tests/test_stats_priority_filter.py`

### Change Request 2 (2026-12-30 17:10)
- **Requested by user:** An impossible date such as `2026-02-30` stopped `ait stats` with a `ValueError`. Confirmed.
- **Changes made:** `_confirmed_date` treats every value the YAML reader cannot read as no confirmation. A probe with 60,000 odd values showed `AttributeError`, `KeyError`, `IndexError` and `RecursionError` besides `ValueError`, so the whole class is covered, not only `ValueError`. Tests for the values and through the real command.
- **Files affected:** `lib/stats_data.py`, `tests/test_stats_priority_filter.py`

## Final Implementation Notes
- **Actual work done:** As planned. `ait stats --no-unverified-priority` and the key `u` on the two backlog panes of `ait stats-tui` leave follow-ups with an unverified priority out of the backlog level, the net flow and `--csv-backlog`. The level table splits its total into verified, unverified and assumed, and names the earliest confirmation on record. Completion statistics and `--csv` did not change.
- **Deviations from plan:** `tests/test_stats_backlog_panes.py` and `tests/test_stats_backlog_panes_live.py` needed no change. The confirmation date is read with the framework's YAML reader instead of stripping quotes and comments by hand (see Change Requests 1 and 2).
- **Files added during implementation:** `.agents/skills/aitask-stats/SKILL.md`, `.opencode/skills/aitask-stats/SKILL.md` (their argument lists name the new flag)
- **Issues encountered:** The last full Python run had 18 failures, none in statistics tests. 16 were board tests reading another session's uncommitted board changes; `test_control_helper_session_live.py` and `test_sitrep_tui_frozen_tab.py` failed once each under load. All 18 passed on the last commit plus only this task's files. An earlier run also hit the known sitrep dialog race (t2613). After Change Request 2 the 30 neighbouring test files were run again, not the full suite.
- **Key decisions:** Each unverified period is booked as a shift of the arrival: minus one in the creation week, plus one in the week it ends. The filter only adds these shifts, so the existing tables, export and panes draw it without a second code path. Any value the YAML reader cannot read counts as no confirmation, because one bad task must not stop a report about all of them.
- **Documentation review:** `commands/board-stats.md`, `skills/aitask-stats.md` and `tuis/stats/_index.md`: level=ok, prose=ok, reader=not-run(not-beginner), claims=ok each; no open findings. Two inexact sentences in `board-stats.md` were corrected during the review.
- **Upstream defects identified:**
  - `.aitask-scripts/stats/panes/base.py:41` — charts are always drawn 100 columns wide, so in a terminal of about 120 columns, where the sidebar takes 30, chart lines wrap and the picture breaks up
- **Notes for sibling tasks:**
  - `backlog_unverified_shift`, `backlog_scope_unverified_shift` and `backlog_state_net` hold negative numbers. Combine them only with `Counter.update()`: `+` drops every result of zero or less.
  - Merge projects first, then call `without_unverified()`. `merge_stats_data()` refuses a mix of filtered and unfiltered statistics.
  - `task_yaml.parse_frontmatter` raises more than `YAMLError` on odd values, for example `ValueError` for `2026-02-30`.
  - Finishing a task counts as verifying its priority on that day, without writing metadata (user decision). Priority state is not a dimension of completion statistics.
