---
Task: t2291_3_automatic_tmp_cleanup.md
Parent Task: aitasks/t2291_local_only_tmp_cleanup_claude_skill.md
Sibling Tasks: aitasks/t2291/t2291_1_tmp_cleanup_helper.md, aitasks/t2291/t2291_2_tmp_cleanup_skill.md, aitasks/t2291/t2291_4_sitrep_tmp_cleanup_line.md
Archived Sibling Plans: aiplans/archived/p2291/p2291_*_*.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2291_3: automatic cleanup on drop and by sweep

## Context

Needs t2291_1. Adds the automatic part, off by default: cleanup when a frozen agent is
dropped, and a sweep every 6 hours from the monitors' maintenance pass.

The steps below are the text the user approved for t2291 on 2027-01-01. The whole design, with
every decision, is in `aiplans/p2291_local_only_tmp_cleanup_claude_skill.md`. "Child N" means
t2291_N.

## What planning found out

- **Two folders per session:** 187 sessions have one in each layout, and none has more.
  In those pairs the older-layout folders add up to 2 MiB, the numbered ones to 12 GiB.
- **Test isolation:** `CLAUDE_CONFIG_DIR` does not isolate transcripts, because the
  lookup always adds `$HOME/.claude/projects`. `/tmp` is searched whatever `TMPDIR`
  says, and `test_maintenance_pass.py` runs with the real `HOME`. So a test needs one
  switch that replaces everything at once (child 1, step 8).
- **Cost:** one full evaluation took 11 s. Walking every folder takes 0.7 s of that, and
  the metadata digest below adds no measurable time.
- **The drop dialogs' `ProcessingLine` is advisory:** the buttons never wait for it
  or read it. It cannot show that the user saw anything.
- **Drop dialogs:** exactly the four named below. `frozen_fleet_dialog.py` also shows a
  `ProcessingLine`, but on a details view that never drops.
- **The real `HOME`:** `test_maintenance_pass.py` is why the helper refuses to run with
  `AITASKS_TEST_MODE=1` and no test world.

## Files to change

- `.aitask-scripts/lib/tmp_cleanup_line.py` (new)
- `tests/test_tmp_cleanup_live.sh` (new)
- `.aitask-scripts/lib/tmp_cleanup.py` (new) made by t2291_1
- `.aitask-scripts/aitask_tmp_cleanup_apply.sh` (new) made by t2291_1
- `tests/test_tmp_cleanup.py` (new) made by t2291_1
- `aidocs/framework/tmp_cleanup.md` (new) made by t2291_1
- `ait`
- `.aitask-scripts/lib/agent_freeze.py`
- `.aitask-scripts/lib/maintenance_pass.py`
- `.aitask-scripts/frozenagent/frozenagent_app.py`
- `.aitask-scripts/monitor/monitor_shared.py`
- `.aitask-scripts/monitor/monitor_app.py`
- `.aitask-scripts/monitor/minimonitor_app.py`
- `.aitask-scripts/sitrep_tui/sitrep_tui_actions.py`
- `tests/test_maintenance_pass.py`
- `tests/lib/maintenance_live_driver.py`
- `tests/test_frozen_capture_bound_drop.py`
- `tests/test_monitor_frozen_drop_line.py`
- `tests/test_frozenagent_app.py`
- `tests/test_sitrep_tui_frozen_tab.py`
- `website/content/docs/tuis/frozenagent/reference.md`
- `website/content/docs/tuis/monitor/reference.md`
- `website/content/docs/tuis/minimonitor/reference.md`
- `website/content/docs/commands/_index.md`

## Implementation

1. **Setting:** `~/.config/aitasks/tmp_cleanup/settings.json`, changed with
   `ait tmp-cleanup auto on|off|status`. Only a literal `true` means on. A missing
   file means off; a damaged one means off and says so. Child 1 brings the reader, this
   child the command.
2. **What the user approves.** With the setting on, the four drop dialogs (monitor,
   minimonitor, frozen-agent viewer, sitrep) get their own cleanup line, separate
   from the advisory `ProcessingLine`. It sits above the buttons, outside the
   scrolling text, and starts as "Temp folder: checking…". A worker then makes a
   child-1 **drop preview** for that one session, bound to the record id and its freeze
   instance (`sitrep_focus.instance_token`), and shows the one folder it holds with its
   path, task and size, or why nothing goes. A second folder of the session is only
   mentioned ("1 more left for the sweep") and is not part of the approval. Only after
   those details are painted and fully visible does the line hold an **approval**, which
   is the report's id. The dialog reads it at the moment of confirmation.
   - Confirmed early, timed out, hidden or unreadable: no approval. The drop goes
     ahead exactly as today and the folder is left for the sweep.
   - With the setting off: no line and no extra work. Check the 40x20 dialog.
3. **The drop carries the approval:** `drop <id> … --cleanup-report <report-id>`.
   Under the existing lease, after the harvest and before the kill, `drop_record` and
   `_drop_record_bound` compare the leased record's session id and freeze instance
   with the report. A mismatch only cancels the cleanup, never the drop.
4. **After `DROPPED:`**, and only with a matched approval, start
   `remove --kind drop --report <id> --dropped <record-id>` detached with `Popen`, next
   to `_spawn_context_sweep`. It requires the record gone from the store, runs every
   check of child 1 again, including the digest, and reads the setting last. The drop's
   output and exit status never change.
5. **Sweep:** a third unit `tmp` in the maintenance pass, with its own 6-hour
   interval and one claim per user rather than per tmux server. It runs before the
   long `sessions` unit. It makes a `sweep` report of the folders untouched for 24 hours
   and applies it, which reads the setting again before every folder. The setting is
   the consent here, as the task says.
6. **Log:** `log.jsonl` keeps the same evidence as the skill's report for every
   deleted folder, and the reason for every one kept, with a size limit. A sweep that
   stopped because the setting was turned off is logged as such.

**Tests.** Setting off or damaged deletes nothing on drop and on sweep. Setting on:
confirming after the details are shown removes the folder shown, and only that one, also
when the session has a second folder or gains one after the confirmation. These drop
the agent but keep the folder: confirming immediately, a check that times out, a line
that is not visible, a record frozen again or with another session id since the dialog,
a second frozen record for the same session, a folder changed since the dialog, a
helper that is missing, fails or hangs. In each, the drop's result line and exit status
equal those of a drop without cleanup. Two passes
at once sweep once. The cleanup survives the exit of the process that started it.

**Live test, in a test world only.** `test_tmp_cleanup_live.sh` starts the real monitor
on a private tmux server, as `test_frozen_close_live.sh` and `maintenance_live_driver.py`
do. `AITASKS_MAINTENANCE_SCRIPTS_DIR` points to stubs for every helper except this one.
It turns the setting on inside the world, then drops one agent after its folder line
appears, one before, and one with the setting off. It runs one full sweep, and one in
which the setting is turned off after the first deletion. Before and after,
it checks that the real setting file is unchanged and that a removable folder in a second
world is untouched. The existing maintenance tests get a stub for the new unit.

### Also

`auto on` and `auto off` must not be reachable through an allow-listed read command, so that
an agent cannot switch automatic deletion on without a permission prompt.

Related open tasks in the same code: t2546 (bare drop of a live record), t1818 (confirm dialog
overflow at 40 columns), t2482, t2491 and t2492 (maintenance pass). Check each shared file with
`git diff --quiet HEAD -- <file>` before the first edit.

## What we give up

- No sweep while no monitor is open; the skill still works then.
- Drops without a dialog that showed the folder leave it to the sweep: `ait frozen
  drop` typed in a shell, the pick flow's automatic drop, and killing a frozen pane.
- Folders of unfinished or unidentified tasks (149 today, 0.7 GiB) cannot be removed
  with this tool, not even by hand. The skill lists them with their paths.
- Leftovers outside session folders are not offered while they are under a day old or
  hold unsaved Git work (at most 0.7 GiB today).
- A drop removes one folder. The session's other one, usually a few KB, waits for the
  sweep.
- Scratch repositories with unsaved work (4.8 GiB today) are never removed
  automatically, only by hand.
- Folders with an unknown verdict (121 today, 0.1 GiB) are never removed by this tool,
  including those of old tasks whose archiving commit cannot be found. Claude Code or
  the system clears them later.
- One unidentified live `claude` process pauses all session cleanup until it ends.
- A clone made with `--shared` from another session's folder is not detected (none
  today).
- Turning the setting off stops a sweep before its next folder. The folder being deleted
  at that moment is still finished.
- A session could start in the instant between the last check and the deletion.
  The gap is made small, not closed.
- No entry in the Settings TUI.

## Verification

- `python3 -m pytest` on `test_tmp_cleanup.py`, `test_maintenance_pass.py`,
  `test_frozen_capture_bound_drop.py`, `test_monitor_frozen_drop_line.py`,
  `test_frozenagent_app.py` and `test_sitrep_tui_frozen_tab.py`, in parallel parts.
- `bash tests/test_tmp_cleanup_live.sh`: dropping and sweeping, in a test world.
- All four dialogs fit at 40x20 with the line shown.
- `python3 check_links.py --build` in `website/`.
- **No check turns the real setting on or deletes real folders.** An open monitor would
  sweep real folders within minutes.

Then continue with Step 9 (Post-Implementation) of the task workflow.

## Risk

### Code-health risk: medium
- The drop path, its four dialogs and the maintenance pass are used by every monitor · severity: medium (the cleanup is detached, best effort and off by default, and cannot change a drop's result) · → mitigation: none

### Goal-achievement risk: low
- Users who confirm before the line appears get no cleanup on drop · severity: low (the sweep takes the folder after 24 hours) · → mitigation: none
