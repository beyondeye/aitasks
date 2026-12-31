---
priority: medium
effort: medium
depends: []
issue_type: feature
status: Implementing
labels: [skills, claudecode, tmp_cleanup]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
created_at: 2026-11-13 00:43
updated_at: 2026-12-31 08:51
---

## Goal

Reclaim the space that finished agent sessions leave in `/tmp`, automatically
where it is provably safe and by an explicit choice everywhere else. Four parts
share **one helper script** that decides, per folder, whether it may go:

1. the helper script;
2. automatic cleanup when a frozen agent is dropped, plus a regular sweep;
3. a line in sitrep that reports what is left;
4. a skill that runs the same cleanup by hand, and handles what the helper will not
   remove by itself.

Plan agreed with the user on 2026-12-31. It replaces the original scope, a
skill the user runs by hand.

## Why

`/tmp` here is a tmpfs: 32G, `nr_inodes=1048576`, RAM/zram-backed. In November it
ran out twice in a few days, most likely on inodes. On 2026-12-31 **memory** was
the limit instead: tmpfs pages kept heavy test runs in thinking_app below their
16 GiB floor for hours, and deleting two finished session folders freed ~3 GiB.
So watch bytes, inodes and `MemAvailable`.

Session folders on 2026-12-31 (331 folders, 10.5 GiB, 382k inodes):

| folder's session | folders | size |
|---|---|---|
| task `Done`, no process, no frozen agent | 193 | 9.33 GiB |
| task `Done`, no process, but a **frozen agent** that can be restored | 5 | 0.05 GiB |
| still running (6 of them on a task already `Done`) | 30 | ~1.1 GiB |
| other: no task, task not `Done`, or owner unknown | 103 | ~0 |

24 of the finished folders hold over 100 MB each. `/tmp` held another 6.7 GiB
outside `/tmp/claude-<uid>`: Chrome `--user-data-dir` profiles and test leftovers
(see t2290) were the main sources on 2026-11-13.

What removes these today: Claude Code's retention sweep deletes a scratchpad with
its transcript, after `cleanupPeriodDays` (default 30;
https://code.claude.com/docs/en/claude-directory.md#session-scratchpad-directory),
and `systemd-tmpfiles` clears `/tmp` entries unused for 10 days. Both are too slow.
Transcripts and rewind data live in `~/.claude`, so deleting a scratchpad should
not prevent a resume; the session loses its working files.

## 1. The helper script

Reports every folder with a verdict (`remove` / `keep` / `unknown`), its reason,
bytes and inodes. Everything else calls it; no caller decides for itself.

**Folder layouts.** `/tmp/claude-<uid>/s/<number>/scratchpad` (the number is not
the session UUID) and the older `/tmp/claude-<uid>/<project-slug>/<session-uuid>/`.
Slug folders begin with `-`, so any `du`/`rm` needs `--` or `./`. Other entries
(`bash-edit-diff/`, `cache-break-state-*.json`, a root-owned folder) are not
session folders.

**Finding the owner.** Number -> the transcript under `~/.claude/projects` whose
own system prompt says `Scratchpad directory: /tmp/claude-<uid>/s/<number>/scratchpad`.
A mere mention does not count: other sessions quote these paths too. Then its
`/aitask-pick` argument and cwd -> that repository's task -> its status.
Hooks receive the path directly as `scratchpad_dir`; recording it in the agent's
session record while the session runs may be simpler and more reliable.

**`remove` needs all of these:**
- one certain owner, whose task is `Done` in its own repository;
- no running process for that session;
- no frozen or restoring record for that session in
  `~/.config/aitasks/agent_sessions.json`. A frozen agent has no process but can be
  restored, so a process check alone is wrong. (On the drop path the record being
  dropped is the exception.)
- owned by this user, not a symlink, no open files and no process cwd inside;
- no Git checkout with uncommitted or unpushed work, and no worktree registered
  with a repository;
- on the sweep path, untouched for a configurable time;
- never the caller's own session.

Any check that cannot be answered gives `unknown`, which is kept and reported.
Re-check immediately before deleting, then measure again and report what was
actually freed.

## 2. Automatic cleanup (off by default)

- **On drop.** After `drop_record` (`.aitask-scripts/lib/agent_freeze.py`) has
  removed the record, run the helper for that one session. Read its session id
  before the record goes. Best effort and detached: a cleanup that fails, or keeps
  the folder, never changes the drop's own result. The existing drop confirmation
  names the folder, its task and its size, so confirming the drop confirms this too. Not on freeze (it can be
  restored), and not on task completion (agents stay in use after `Done`).
- **Record the drop**, with the setting on or off: session id, task, project and time,
  kept somewhere that outlives the agent's record. A quick search on 2026-12-31 found
  nothing that stores a drop time today; confirm that first. The skill's report needs
  it, and agents dropped earlier will show "not recorded".
- **Regular sweep**, for sessions closed in any other way and for other projects.
  It removes only `remove` verdicts. Nobody is there to ask, so turning the setting
  on is the consent, and it logs the same evidence for each folder as the skill shows.

## 3. Sitrep

One line, for example "193 finished folders, 9.3 GiB", with the command that
clears them. Sitrep **reports only**: it is advisory, and never drops an agent or
deletes a folder.

## 4. The skill: the same cleanup by hand

**It searches for the temporary data of all tasks that could be dropped** (user,
2026-12-31), not only the current task or project, and works with the setting on or
off:

- With no argument it scans every session folder on the machine and matches each to
  its task, in whichever project that task belongs to.
- It lists what can be dropped by project and task, with status, size, inodes and
  last use, largest first, and the total. What must stay is listed apart, each with
  its reason (running, frozen, unsaved Git work, unknown owner).
- The user then picks everything droppable, a project, or single tasks. Task ids or
  a project name as arguments narrow the search from the start.
- A folder whose project cannot be found or read is `unknown`. It is shown, never
  skipped silently.

**Before anything is deleted, the skill reports exactly what will go and why, then
asks** (user, 2026-12-31). For each folder:

- its full path, size and inodes, and the largest things in it;
- project, task number and title;
- proof that the task is finished: status `Done`, its completion time and its
  commit;
- proof that the agent is gone: no running process, no frozen record, when the
  session was last active, and when the agent was dropped, if that is recorded. A
  missing drop time is shown as "not recorded", never guessed.

The question names the number of folders and the total size, and only a clear yes
deletes. Anything whose evidence changed between the report and the yes is kept and
named. Afterwards it reports each folder as deleted or kept, and the space freed.

It also covers what the helper kept or could not classify, and space outside the
session folders (Chrome profiles, test leftovers):

- report bytes *and* inodes (`df -h`, `df -i`) with the mount's caps, grouped by
  source, plus zram/swap;
- never propose a Chrome profile still in use (`--user-data-dir=` in the process
  list), anything not owned by the user, or anything a process has open;
- delete only after explicit confirmation, per category, showing the expected gain;
- print prevention advice, never apply it: a shorter age in
  `/etc/tmpfiles.d/tmp.conf`, and pointers to the per-repo leak tasks.

## Shipping (decided by the user, 2026-12-31)

**It ships with aitasks, off by default, and can be run by hand through a skill.**
This replaces the original "local only, not shipped", which the file name still
says. Other projects drop agents through their own installed framework, so a local
hook would never have run for them.

- One setting turns on the automatic part: the cleanup on drop and the sweep. While
  it is off, neither ever deletes anything.
- The skill ships too and works whatever the setting says. It always asks before
  deleting.
- Sitrep's line only reports, so it does not need the setting.
- The skill therefore needs no no-ship mechanism in `release.yml` or
  `tests/test_release_tarball.sh`. Porting it to other agents was not wanted, and
  that has not changed; check that `aitask_skill_verify.sh`, `aitask-audit-wrappers`
  and the codex/opencode parity checks accept a Claude-only skill.
- Nothing shipped may assume this machine: not `/tmp` being a tmpfs, its size, a
  fixed uid, or Linux. Respect `CLAUDE_CODE_TMPDIR` and `TMPDIR`. Where the layout
  or the owner cannot be established, the verdict is `unknown` and nothing is deleted.

Still to decide at planning: where the setting lives (per project or per user), what
runs the sweep and how often, and its untouched-for time.

## Acceptance

- Fixtures cover every `remove` condition: with exactly one of them broken, the
  folder is kept and the reason names it. Include a frozen agent, a running agent
  on a `Done` task, a mention-only transcript, a dirty clone, an unpushed clone and
  a registered worktree.
- Run with no argument, the skill finds the droppable folders of finished tasks in at
  least two different projects, and its total matches what the helper reports.
- The skill deletes nothing without a yes to a report that names every folder with
  its task number, completion evidence and agent evidence. A folder whose agent
  starts, or whose files change, after the report is kept.
- With the setting off, which is the default after an install or upgrade, neither a
  drop nor a sweep deletes anything, and the skill still works.
- With it on, dropping a frozen agent whose task is `Done` removes its folder. With the helper
  failing or missing, the drop's result is unchanged.
- The sweep leaves every `keep` and `unknown` folder in place and says why.
- Sitrep shows the count and size, and has no path that deletes.

## Related

- t2292: prevention, so fewer large copies build up while sessions are open. It does
  not block this task; this one comes first.
- t2290 (Done): leaks in the framework's own tests and helpers.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t624_10** id=2026-12-31T06:44:12Z.6bcb743edb40ef78c6fa946e from=thinking_app#t624_10 from_verified=yes at=2026-12-31T06:44:12Z base=d5349de87cca619be86fc4fe8259b012402c8663 base_branch=main dirty=yes host=omg16
>
> | New evidence and one request from the user. Measured on host omg16 on 2026-12-31, read-only; the figures are as of that moment.
> | 
> | REQUEST (user, 2026-12-31): these cleanups should be automated, and should check whether the task workflow that owned a session is finished, not only whether its process is running. Whether to tie this to sitrep is an open question from the user, not a decision.
> | 
> | WHAT FILLS THE SESSION FOLDERS (331 folders under /tmp/claude-1000/s, 10.5 GiB, 382k inodes)
> | - Task Done and session not running: 198 folders, 9.38 GiB, 324k inodes. That is 89% of the space and 85% of the inodes.
> | - Session still running: 30 folders, about 1.1 GiB. Six of them belong to a task that is already Done but whose agent is still open.
> | - 24 of the 198 finished folders are over 100 MB each.
> | - Outside /tmp/claude-1000, /tmp held another 6.7 GiB.
> | Memory was the binding limit this time, not inodes: heavy test runs in thinking_app were refused for hours, short of their 16 GiB floor by 0.1 to 0.3 GiB. Deleting two finished folders freed about 3 GiB.
> | 
> | THREE THINGS IN THIS TASK'S BODY TO CORRECT
> | 1. Layout: folders are now also /tmp/claude-<uid>/s/<number>/scratchpad. The number is not the session UUID.
> | 2. "Claude Code never deletes a session's scratchpad" does not match the current docs: its retention sweep deletes the scratchpad together with the transcript, after cleanupPeriodDays (default 30). `claude purge` does not touch the temp directory. https://code.claude.com/docs/en/claude-directory.md#session-scratchpad-directory
> | 3. The docs keep transcripts and rewind data in ~/.claude, so deleting a scratchpad should not prevent a resume. The resumed session loses its working files.
> | 
> | MAPPING THAT WORKED
> | number -> the ~/.claude/projects transcript whose system prompt says "Scratchpad directory: /tmp/claude-<uid>/s/<number>/scratchpad" (do not match a mere mention: other sessions that looked at the folder quote it too) -> its /aitask-pick argument and cwd -> that repo's task status -> running `claude ... /aitask-pick <id>` processes. 1 folder was ambiguous and 11 had no transcript: treat those as unknown and keep them. Hooks also receive the path directly as `scratchpad_dir`.
> | 
> | SUGGESTIONS (not decided)
> | - Put the logic in a helper script that decides per folder, and let the skill, and any automatic trigger, call that same script.
> | - A natural automatic trigger is dropping a frozen agent: the user has just said they are finished with it, and the frozen record already stores a session id. Not freezing, because a frozen agent can be restored. Not task completion alone, because an agent often stays in use after its task is Done.
> | - Sitrep is advisory-only and must not drop agents, so it could show "N finished folders, X GiB" but should not delete. A sweep is still needed for agents closed any other way.
> | - Keep a folder, and say why, when it holds a git checkout with uncommitted or unpushed work, a registered worktree, or open files. Example: /tmp/claude-1000/s/784641533008 (t2510_5, Done, 2.0 GiB) holds clones like that and was left alone.
> | 
> | STATUS: this task is Implementing and locked since 2026-11-13, but I found no plan, branch or running session for it. The lock looks stale; please check before relying on that.
