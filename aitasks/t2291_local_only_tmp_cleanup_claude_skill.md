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
updated_at: 2026-11-13 01:30
---

## Goal

Add a Claude Code skill in this repo, for local use only and **not shipped** in
releases for now. It diagnoses `/tmp` pressure and reclaims space safely when
the tmpfs fills up.

## Why

`/tmp` here is a tmpfs: 32G, `nr_inodes=1048576`, RAM/zram-backed. It ran out
twice in a few days, most likely on inodes. The `systemd-tmpfiles` policy is
`q /tmp 1777 root root 10d`, which is too slow for how fast things accumulate
(~25G and ~900k inodes in the 11 days since boot). Snapshot on 2026-11-13:

| source | bytes | inodes | why it stays |
|---|---|---|---|
| Claude Code scratchpads `/tmp/claude-<uid>/<project-slug>/<session-uuid>/` | 8.3G | ~600k (≈67% of cap) | Claude Code never deletes a session's scratchpad (166 session dirs). Worst: aitasks_go sessions that copied full aitasks checkouts (~815MB / 86k files each) |
| headless-Chrome `--user-data-dir` profiles (`geo-*`, `wb-smoke-*`) | ~13G | ~150k | animeless `smoke.js` never removes them (own task in animeless) |
| aitasks test leftovers (`tmp.*`, `roadmap_run_*`, `ait_*`…) | ~1.5G | ~60k | see t2290 |

Also: `/tmp/claude-<uid>/` has entries that are not session dirs
(`bash-edit-diff/`, `cache-break-state-*.json`) and one root-owned project dir.
Gotcha: project-slug dirs begin with `-`, so any `du`/`rm` over them needs `--`
or `./`. A plain `du -sh */` silently reports nothing.

## Required behaviour

1. **Report:** bytes *and* inodes (`df -h`, `df -i`) with the mount's caps,
   grouped by source/prefix. Group by **inode count** as well as size, because
   inodes are the usual binding limit. Include zram/swap usage, since tmpfs pages
   take up RAM.
2. **Liveness:** never propose deleting
   - a Claude session dir whose session is still running. Work out how to map
     running `claude` processes to session UUIDs, and fall back to a recent-mtime
     window when that isn't possible. Its own session included.
   - a Chrome profile still in use by a running browser (`--user-data-dir=` in
     the process list)
   - anything not owned by the user, or anything open by a process (`/proc/*/fd`)
3. **Delete only after explicit confirmation**, per category, showing the
   expected bytes and inodes freed. Use `find … -user "$USER" … -exec rm -rf {} +`
   with `--`-safe paths. Afterwards, re-measure and report what was actually
   freed.
4. **Prevention advice** (printed, never applied automatically): a
   `/etc/tmpfiles.d/tmp.conf` override with a shorter age, and pointers to the
   per-repo leak tasks.

Keep the measuring and liveness logic in a helper script so it can be tested.
The skill reads the evidence and makes the judgement calls.

## Not distributed

`.github/workflows/release.yml` ("Build skills directory from .claude/skills")
copies **every** `.claude/skills/*/` into the release, and
`tests/test_release_tarball.sh` emulates that loop. So a plain skill directory
*will* ship. The plan needs to pick a no-ship mechanism, for example a
denylist/marker honoured by `release.yml` + `install.sh` with a tarball-test
assertion that the skill is absent. Also check the other skill enumerators
(`aitask_skill_verify.sh`, `aitask-audit-wrappers`, the codex/opencode
wrapper-parity checks, seed manifests) so a deliberately unported, local-only
skill doesn't trip them. Porting to other agents is explicitly **not** wanted
for now.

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
