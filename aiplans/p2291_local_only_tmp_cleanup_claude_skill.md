---
Task: t2291_local_only_tmp_cleanup_claude_skill.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2291: clean up finished agent sessions' temporary folders

## Context

Finished agent sessions leave their working folders in `/tmp`, which is memory on
this machine. On 2026-12-31 that memory kept heavy test runs in thinking_app from
starting for hours. Claude Code removes these folders only after 30 days.

The outcome: folders of finished work go away automatically when that is provably
safe (off by default). A skill clears them by hand, including finished folders that
hold unsaved scratch repositories, after showing exactly what goes.

**Measured 2027-01-01 with the rules below. Every discovered folder has exactly one
verdict: 198 in the current layout plus 397 in the older one, 595 in total.**

| verdict | current layout | older layout | size |
|---|---|---|---|
| `keep: git_unsaved` | 18 | 0 | 4.81 GiB |
| **`remove`** | 17 | 200 | 4.24 GiB |
| of these, untouched for 24 h | 13 | 196 | 1.01 GiB |
| `keep: running` | 29 | 29 | 1.84 GiB |
| `keep: no_task` | 60 | 58 | 0.74 GiB |
| `unknown: no_owner` | 11 | 57 | 0.10 GiB |
| `keep: frozen` | 16 | 16 | 0.08 GiB |
| `unknown: git_unreadable` | 17 | 0 | 0.01 GiB |
| `keep: task_not_done` | 15 | 16 | ~0 |
| `unknown: no_project` | 15 | 21 | ~0 |

The first measurement (2026-12-31) found 333 folders, but its table added up to 326:
it left out the 12 folders without an owner and included 5 in a second location,
`~/.cache/tmp` (the user's `TMPDIR`). It also ignored the older layout. About 140
folders have gone since, most likely through the system's daily cleanup of files
older than 10 days; that was not checked.

## Decisions (user, 2026-12-31)

- Four child tasks. Children 3 and 4 were to wait for t2673, but it landed during
  planning (f3a4ab46a) and its files are clean, so only child 1 blocks them now.
- One per-user setting for all projects, in `~/.config/aitasks/`, off by default.
- The sweep runs from the monitors' background maintenance, every 6 hours.
- The sweep leaves a folder alone until it has been untouched for 24 hours. This was
  chosen when 24 h freed 3.1 of 3.8 GiB. Today it would free 1.0 of 4.2 GiB, because
  most of the removable space is under a day old. Dropping an agent does not wait, and
  the value is a setting, so the plan keeps 24 h.

## What planning found out

- **Owner:** transcripts hold a structured record, `type: attachment`,
  `attachment.type: environment`, with `snapshot.scratchpadDirectory`. No folder had
  two owners. No text matching is needed, so a session that only mentions a path never
  counts. These records also reveal locations no default would find.
- **Older layout:** `/tmp/claude-<uid>/<slug>/<session-uuid>/` still gets `tasks/`
  and `started/`. The session id is in the path.
- **Running sessions:** `~/.claude/sessions/<pid>.json` has `sessionId`, `pid` and
  `procStart`. It covered all 31 live agents. One live `claude` process was not in
  it: the Chrome extension's helper, `claude --chrome-native-host`, which is not an
  agent and stays up permanently.
- **Task:** use the argument of `/aitask-pick`, `-pickrem`, `-pickweb` and
  `-resume`. `OWNED:<id>` output alone is not proof: agents claim fake ids such as
  300 or 9001 in test repositories.
- **Completion proof:** `task-status` returns only a status. All 63 finished tasks of
  today's sessions, in five projects, had exactly one commit adding their archived
  file, matching by `archival_id` where the task has one. One history pass costs at
  most 3.5 s per project. In a sample of 42 old tasks, 4 had no such commit.
- **Git:** session folders hold 114 repositories without a remote, 18 whose remote
  is in the same folder, 8 with a local remote outside `/tmp`, 4 with a network
  remote, and 5 bare repositories. None has its remote in another session's folder
  today.
- **Outside worktrees:** one folder holds a plain copy of this repository that still
  lists the project's six real worktrees. Their `.git` links name the original, so
  nothing depends on the copy. A list alone cannot tell the two cases apart.
- **Two folders per session:** 187 sessions have one in each layout, and none has more.
  In those pairs the older-layout folders add up to 2 MiB, the numbered ones to 12 GiB.
- **Other temporary space:** 15,000 entries outside session folders, 3.4 GiB. None has a
  task to prove finished. 2.7 GiB passes the stricter rules in child 2.
- **Test isolation:** `CLAUDE_CONFIG_DIR` does not isolate transcripts, because the
  lookup always adds `$HOME/.claude/projects`. `/tmp` is searched whatever `TMPDIR`
  says, and `test_maintenance_pass.py` runs with the real `HOME`. So a test needs one
  switch that replaces everything at once (child 1, step 8).
- **Cost:** one full evaluation took 11 s. Walking every folder takes 0.7 s of that, and
  the metadata digest below adds no measurable time.
- **Nested session folders:** none today, but nothing else below would catch one whose
  agent is frozen, since it has no process and its project can be elsewhere.
- **The drop dialogs' `ProcessingLine` is advisory:** the buttons never wait for it
  or read it. It cannot show that the user saw anything.
- **Claude-only skills** already ship (`aitask-docs-review`,
  `aitask-docs-screenshots`), so no packaging exception is needed.

## Child 1: the helper that decides (`t2291_1`), first

New: `.aitask-scripts/lib/tmp_cleanup.py` (stdlib only),
`.aitask-scripts/aitask_tmp_cleanup.sh` (reads), `.aitask-scripts/aitask_tmp_cleanup_apply.sh`
(deletes), `aidocs/framework/tmp_cleanup.md`, `tests/test_tmp_cleanup.py`,
`tests/test_tmp_cleanup_cli.sh`, `tests/lib/tmp_cleanup_world.py`. Changed: `ait`
(`tmp-cleanup` verb), `CLAUDE.md`
(pointer).

### Pre-phase (risk mitigations)
1. [resume_after_delete_probe] In a throwaway Claude session in a scratch project,
   exit, delete its folder, run `claude --resume <id>`. Record whether it continues
   and whether the folder is recreated. If it does not continue, stop and ask.

### Steps
1. **Find the folders.** Roots come from `CLAUDE_CODE_TMPDIR`, `TMPDIR`, `/tmp` and
   the paths in the transcripts, always `<base>/claude-<own uid>/`. Only the two
   known layouts are session folders; anything else is never a candidate.
2. **Find owner, project and task.** Transcript roots from
   `agent_sessions._claude_store_roots`. The project is the first `cwd`, walked up
   to the directory with `aitasks/metadata`. For a picked parent, the child claimed
   under it counts.
   - **Finished means archived and proven, in the owning project.** An active task file
     with that id means `task_not_done`. Otherwise read the archived task, loose or
     bundled, with `archive_iter.find_archived_markdown_by_id`, and take title,
     `status: Done`, `completed_at` and `gate_ledger.archival_id_from_text`.
   - **Its commit** is the one that added the archived path, from one read-only history
     pass per project over `aitasks/archived`, in the repository `task_git` uses. The
     file in that commit must carry the same `archival_id`, or the same `completed_at`
     for tasks that have no id. A task archived twice is settled by that match.
   - No commit, several that match, or an unreadable history gives
     `completion_unproven`, with the cause in words. A failed lookup gives
     `task_unreadable`. Nothing is stored, indexed or backfilled.
3. **Decide.** `remove` needs positive evidence for every rule, and each failure has
   one reason code. **Only `git_unsaved` can be overridden, and it is checked last.** A
   folder shown as `git_unsaved` has therefore passed every other rule: one that is
   also frozen or open shows that reason and is never offered. The library enforces
   this, not the skill text.

| verdict | reasons | may the user still remove it by hand? |
|---|---|---|
| `unknown` | `no_owner`, `ambiguous_owner`, `no_project`, `task_unreadable`, `completion_unproven`, `git_unreadable`, `processes_unreadable`, `store_unreadable`, `scan_incomplete` | never |
| `keep` | `running`, `frozen` (any record state but `live`), `own_session`, `open_files` (open file or process cwd inside), `encloses_project` (a frozen agent's project lies inside), `encloses_session`, `registered_worktree`, `foreign_owner`, `symlink`, `no_task`, `task_not_done` | never |
| `keep` | `git_unsaved` | yes, in its own question |

   - **No finished task, no deletion.** `no_task` and `task_not_done` cannot be
     overridden: the task demands `Done`, a completion time and a commit before the
     skill deletes anything, and these folders have none.
   - **Untouched for 24 h** is a filter the sweep adds on top of `remove`, not a verdict.
   - **Running.** The registry (pid and start time) plus `CLAUDE_CODE_SESSION_ID`
     in process environments. Without `/proc`, one `lsof -u <uid>` and `ps`, reusing
     the probes in `agent_sessions.py`.
   - **Unidentified agent.** If a live `claude` process cannot be tied to a session,
     **every** candidate becomes `processes_unreadable`, whatever its cwd, because
     the process may have moved since its session started. The reason names the pid
     and command, and the next ordinary scan tries again. The only exclusion is a
     process positively known not to be an agent: first argument exactly
     `--chrome-native-host`. No new registry, no history and no guessing.
   - **Nested sessions.** A candidate that contains another session folder is kept
     (`encloses_session`), whatever the inner verdict is. Inner folders are found both
     by the walk (`claude-<uid>` with either layout) and from transcript paths, compared
     after resolving links, and the candidate's own folder does not count. The inner
     folder is judged on its own; once it is gone, the outer one can qualify later.
   - **Unsaved Git work** is a change, an untracked file, a stash, or a commit that
     no *lasting* remote has. A remote is lasting when it is on the network, or is an
     existing local path outside every disposable root: all session folders, not just
     this one, and the temp directories. Paths are resolved first (`file://`,
     relative, `insteadOf`, symlinks). Bare repositories follow the same rule, so a
     folder holding the only pushed copy is kept too. Git runs with
     `GIT_OPTIONAL_LOCKS=0`, `core.fsmonitor=false`, no hooks and a timeout.
   - **Registered worktrees, in both directions.** Keep the folder if it holds a
     worktree of a repository outside it (the project's `git worktree list`, and `.git`
     files on disk), or if a repository inside it has a worktree outside it. For the
     second, run `git worktree list` in every repository found, bare ones included. An
     outside worktree is ignored only when its own `.git` link names another
     repository. A missing one keeps the folder; an unreadable list is `git_unreadable`.
4. **Digest.** The one folder walk also computes a streaming SHA-256 over sorted
   relative path, type, device, inode, size, mtime and ctime in nanoseconds. ctime
   catches an edit whose mtime was put back. A walk that cannot finish, or a
   filesystem without usable ctime, gives `scan_incomplete`. Only the digest is
   stored: no file list and no content hashing.
5. **Accounting.** Discovery returns a set of resolved paths, and each gets exactly one
   verdict, by the first failing rule in the order above. `scan` prints the count and
   size per verdict, layout and location, and fails if they do not add up to what was
   discovered. Anything else under a session root is listed as "not a session folder".
6. **Read verbs:** `scan`, `summary` (one line: count, bytes, inodes, and how many are
   unknown) and `report`, which filters by session, task, project or exact scanned
   folder. It saves the selection under `~/.config/aitasks/tmp_cleanup/reports/`.
   Every report has one **kind**, fixed when it is made, and never mixes kinds:
   - by hand: `finished`, `git_unsaved`, and `other` (added by child 2);
   - automatic: `drop` and `sweep`. Only these depend on the setting.

   Per folder: path, size, inodes, largest entries, digest, session, project, task
   title, `Done` status, `completed_at`, archival id, commit, and the transcript's last
   entry as "last active" (not shown when missing) with the transcript's size and mtime.
   - **Drop preview:** `report --dropping <record-id> --instance <token>` answers "what
     would the verdict be once this agent is dropped?". It leaves exactly that record
     out of the `frozen` check, and only while it is frozen with that freeze instance.
     Every other rule runs unchanged, including `frozen` for any other record of the
     same session. The report has kind `drop`, names that record and holds **one**
     folder: the session's largest removable one. Others are counted, not included.
7. **`remove --kind <kind> --report <id>`** (in the apply script): take a lock and
   evaluate each folder again.
   - **The caller names the kind.** If the report has another kind, the whole report is
     refused before anything is evaluated. `other` never accepts a session folder, and
     the other kinds accept nothing else.
   - **Automatic kinds need the setting on, read again right before each deletion.** If
     it is off, missing, damaged or unreadable, the run stops there: nothing further is
     deleted, and the folders not reached are kept as `automation_off`. Kinds chosen by
     hand never read the setting. A `sweep` report cannot be applied as `finished`, so
     an automatic selection never counts as a user's choice, or the other way round.
   - **The report is the whole selection:** exact paths, and nothing is ever added.
     `finished`, `drop` and `sweep` need a fresh `remove`; `git_unsaved` needs exactly
     `git_unsaved` again, with the same unsaved work in the same repositories. Turning
     into `frozen` or `open_files` is a change even though both are `keep`.
   - Keep and name any folder whose reason, owner, completion evidence (task, status,
     `completed_at`, commit), last activity or digest differs or can no longer be read.
   - Processes, open files and the frozen store are read again for **each** folder just
     before it goes, then its digest, then the setting for automatic kinds.
   - Delete without following links, including read-only trees such as Go module
     caches, then measure again and report what was freed. Reports expire after an hour.
   - `drop` also needs `--dropped <record-id>` naming its record, which must now be
     positively absent from the store. The fresh evaluation has no exclusion at all, and
     its `remove` must match the previewed one. If the record is still there, or is
     back, the folder is kept as `frozen`.
8. **Test world.** One object holds every location and the process list; nothing else
   in the library looks them up. With `AITASKS_TEST_MODE=1`, as in the maintenance pass,
   `AITASKS_TMP_CLEANUP_WORLD=<dir>` replaces all of it: settings, reports, log, claims,
   transcripts, session registry, frozen store, process list, and one temp directory.
   - Either variable without the other is refused. So is a world with a missing part or
     with any path that resolves outside it. Nothing falls back to real data.
   - Every test that runs a script or deletes anything uses such a world.

### Post-phase (risk mitigations)
1. [real_scan_review] Run `scan` on the real session folders and compare **every**
   verdict, not only `remove`, with a separately written check. Both must cover the
   same folders, one verdict each, with equal totals. Explain every difference before
   `remove` is used on a real folder.

**Tests.** One passing fixture, then one per rule with only that rule broken,
asserting that the folder survives and the reason names it. In particular:
- ownership and completion proof: no owner, two owners, a mention-only transcript, no
  task and an unfinished task, each also refused when asked for by hand;
- overrides: unsaved work together with each other failing rule is never offered; a
  folder approved as `git_unsaved` that is then frozen, opened or gains new unsaved work
  is kept and named;
- nesting: an otherwise removable outer folder holding a frozen, a running and an unknown
  inner session, through the sweep evaluation and through a report by hand;
- completion: a bundled task, the same id in two projects (one archived, one active), no
  history, a task archived twice, and a task without `archival_id`;
- accounting: mixed layouts and locations add up, and a folder counted twice fails;
- drop preview: frozen, then dropped, then removed; a second frozen record of the same
  session keeps the folder; the record still present or back keeps it; a preview used as
  an ordinary report is refused;
- agents: frozen; running on a `Done` task; an unidentified live process with a
  changed cwd and unreadable environment keeps every candidate; the Chrome helper
  alone keeps none;
- outside worktrees: a clean, fully pushed repository, normal and bare, with a worktree
  outside the folder; the same with the worktree missing; a plain copy whose listed
  worktrees belong to the original, which does not count;
- selection: a session with a folder in each layout, both removable and only one
  removable; a second folder that appears after the report is never touched;
- Git: dirty, unpushed, pushed only inside the folder, registered worktree, and two
  sibling session folders where one holds the other's only pushed copy: both stay,
  in one sweep and in two sweeps in a row;
- after the report: a same-size edit with its mtime restored, changed completion
  evidence, new transcript activity, an agent that started: all kept and named;
- kinds: each report kind used as each other kind is refused and deletes nothing;
- consent: for `sweep` and `drop`, the setting turned off or damaged after the report
  deletes nothing; turned off between two deletions, the first folder is gone and all
  others stay, with the reason; `finished` and `git_unsaved` still work with it off;
- test world: each variable alone, a missing part, and a transcript, store or project
  that points outside are refused; a removable folder in a second world stays;
- paths: slug names starting with `-`, a newline in a name, a nested symlink
  pointing outside, `HOME` unset.

## Child 2: the skill (`t2291_2`), after child 1

New: `.claude/skills/aitask-tmp-cleanup/SKILL.md` (Claude only),
`website/content/docs/skills/aitask-tmp-cleanup.md`, `tests/test_tmp_cleanup_skill_contract.sh`.
Changed: `lib/tmp_cleanup.py` and its tests, the skills index and command reference,
the five allowlist files, `aitask_audit_wrappers.sh`, `aitasks_extension_points.md`.

1. `scan` first, listed by project and task, largest first, with what must stay
   shown apart with its reason. Arguments (task ids, a project) narrow it.
2. The user picks everything, a project, or single tasks. `report` then shows the
   full evidence, and the question names the folder count and total size. Only a
   clear yes runs `remove --kind finished --report <id>`. The result lists each folder
   as deleted or kept, and the space freed.
3. Finished folders kept only for unsaved Git work get their own report (`git_unsaved`)
   and question. It names each repository and what is unsaved in it.
   Everything else that stays, unfinished and unidentified tasks included, is shown
   with its path and reason, and not offered.
4. **Space that belongs to no session: report kind `other`.** It has no task to prove
   finished, and the report says so ("no task or owner known"). Each source gets its own
   report and question: Chrome profiles, test leftovers, the rest. The list also shows
   bytes, inodes, mount limits and zram/swap. An entry is eligible only if all of this
   holds, when the report is made and again right before it is deleted:
   - **Place:** a direct child of a temp directory; a plain file or folder, not a
     symlink, socket or lock directory.
   - **Ownership:** it and everything inside belong to the user.
   - **No session:** it is not, does not contain and does not lie inside a session root
     or any folder that discovery or a transcript names as a session's, whatever that
     folder's verdict. An `unknown` or protected session cannot get in this way.
   - **Nothing protected:** no frozen agent's project, no registered worktree in either
     direction, no unsaved Git work.
   - **Not in use:** no open file, process cwd or `--user-data-dir=` in it, and nothing
     in it changed for 24 hours. The digest is unchanged since the report.

   There are no overrides. If the sessions, processes or frozen store cannot be read
   completely, nothing is eligible.

   Tests: a confirmed report deletes a disposable leftover and nothing else; refused are
   a protected, an unknown and a removable session folder given directly, a parent of
   one, a session root moved there with `CLAUDE_CODE_TMPDIR`, a symlink to any of them,
   and an entry opened or changed after the report; `other` and session reports are
   refused when used as each other.
5. Prints prevention advice (`tmpfiles.d` age, leak tasks) and never applies it.
6. Allowlist only the read script. The apply script goes into
   `NEVER_ALLOWLIST_HELPERS`, so the agent's own permission prompt stays a second
   check on every deletion.

## Child 3: automatic cleanup (`t2291_3`), after child 1

New: `.aitask-scripts/lib/tmp_cleanup_line.py`, `tests/test_tmp_cleanup_live.sh`. Changed: `lib/tmp_cleanup.py`,
`aitask_tmp_cleanup_apply.sh`, `lib/agent_freeze.py`, `lib/maintenance_pass.py`,
`frozenagent/frozenagent_app.py`, `monitor/monitor_shared.py`, `monitor/monitor_app.py`,
`monitor/minimonitor_app.py`, `sitrep_tui/sitrep_tui_actions.py`, their tests, and the
frozen-agent and monitor docs.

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

## Child 4: the sitrep line (`t2291_4`), after child 1

Changed: `sitrep_tui/sitrep_tui_app.py`, the sitrep `SKILL.md.j2` and its goldens,
`aidocs/framework/sitrep.md`, sitrep docs and tests.

- The TUI status row and the agent's greeting show the `summary` line, for example
  "151 finished folders, 3.8 GiB: `/aitask-tmp-cleanup`". Nothing is shown at zero;
  a failed check, or one blocked by an unidentified agent, says so.
- The TUI reads it off the UI thread, at start and on Refresh only.
- A test pins that the sitrep line and greeting never name the apply script. t2590
  redesigns this surface later, so the change stays this small.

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

## After approval

1. Create the four children and their plans, each with its own `## Files to change`.
   Dependencies: 2, 3 and 4 each on 1, not on each other. Each one checks that its
   shared files have no uncommitted edits before its first change.
2. Set t2291 back to `Ready` and release its lock.
3. Offer a manual-verification sibling, then ask whether to start child 1.

Each child ends with the normal Step 9 (Post-Implementation). The parent is archived
when its last child is.

## Verification

- `python3 -m pytest tests/test_tmp_cleanup.py`, the new shell tests, and
  `shellcheck` on the new scripts; then `aitask_skill_verify.sh` and
  `aitask_audit_wrappers.sh parity --strict` for the Claude-only skill.
- `test_maintenance_pass.py`, the frozen-drop tests (including
  `test_frozen_capture_bound_drop.py`) and the sitrep tests, run in parallel parts.
- `python3 check_links.py --build` in `website/` after the docs change.
- `bash tests/test_tmp_cleanup_live.sh`: dropping and sweeping, in a test world.
- On real data, without deleting: run the skill with no argument, check that it finds
  folders in at least two projects and that its total equals the helper's, then
  decline and check that nothing was deleted.
- **No check turns the real setting on or deletes real folders.** The one exception is
  the pre-phase probe, which deletes only the folder of the session it created.

## Risk

### Code-health risk: medium
- A wrong `remove` verdict deletes files someone still needs · severity: high (residual low: every rule needs positive evidence, unknown is never removable, and real verdicts are compared first) · → mitigation: inline post-phase real_scan_review
- The drop path, its four dialogs and the maintenance pass are used by every monitor · severity: medium (the cleanup is detached, best effort and off by default, and cannot change a drop's result) · → mitigation: none

### Goal-achievement risk: medium
- Deleting a closed session's folder might break its resume · severity: medium (residual low: tested before anything is built on it) · → mitigation: inline pre-phase resume_after_delete_probe
- Claude's transcript record and session registry are undocumented and may change; folders would then read `unknown` and stop being cleaned · severity: medium (fails safe, and `scan` and `summary` show the unknown count) · → mitigation: none
- A future Claude helper process missing from the registry would pause all cleanup, as the Chrome helper would have · severity: low (the reason names the process, so it can be added to the exclusion) · → mitigation: none

### Planned mitigations
- timing: pre-phase | name: resume_after_delete_probe | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: resume after deletion is untested | desc: Delete a throwaway session's folder and confirm claude --resume still works (in child 1)
- timing: post-phase | name: real_scan_review | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: wrong remove verdicts | desc: Compare every verdict and total of the read-only scan with an independent check before any deletion (in child 1)
