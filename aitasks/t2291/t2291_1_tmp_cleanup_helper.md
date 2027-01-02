---
priority: medium
effort: high
depends: []
issue_type: feature
status: Implementing
labels: [tmp_cleanup, framework]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2291
created_at: 2027-01-01 12:42
updated_at: 2027-01-02 20:46
---

## Context

Finished agent sessions leave their working folders in `/tmp`, which is memory on the
user's machine. t2291 clears them: automatically where that is provably safe (off by
default), and by explicit choice through a skill. This child builds the **one helper that
decides and deletes**. The skill (t2291_2), the automatic cleanup (t2291_3) and the sitrep
line (t2291_4) only call it, so every safety rule lives here.

The plan went through several review rounds with the user. Its rules are decisions, not
suggestions. Read `aiplans/p2291/p2291_1_tmp_cleanup_helper.md` for the exact wording and
the full test list.

Facts established during planning (2026-12-31 and 2027-01-01, Claude Code on Linux):

- Transcripts (`<claude store>/projects/<slug>/<session-uuid>.jsonl`) hold a structured
  record: `type: attachment`, `attachment.type: environment`,
  `snapshot.scratchpadDirectory`. That is the owner link. Never match text: other sessions
  quote these paths.
- Two folder layouts under `<base>/claude-<uid>/`: `s/<number>/` and the older
  `<slug>/<session-uuid>/`. 187 sessions had one of each.
- `~/.claude/sessions/<pid>.json` lists running sessions (`sessionId`, `pid`, `procStart` =
  field 22 of `/proc/<pid>/stat`). `claude --chrome-native-host` is the only live `claude`
  process that was missing from it, and it is not an agent.
- Only the arguments of `/aitask-pick`, `-pickrem`, `-pickweb` and `-resume` say which task
  a session worked on. `OWNED:<id>` alone is not proof (tests claim fake ids).
- A full evaluation of 595 folders took 11 s. Folder walking is 0.7 s of that.

## Key Files to Modify

- `.aitask-scripts/lib/tmp_cleanup.py` (new, stdlib only): discovery, ownership, completion
  proof, verdicts, digest, reports, removal, the setting reader, the test world.
- `.aitask-scripts/aitask_tmp_cleanup.sh` (new): read verbs `scan`, `summary`, `report`.
- `.aitask-scripts/aitask_tmp_cleanup_apply.sh` (new): `remove --kind <kind> --report <id>`.
- `ait`: a `tmp-cleanup` verb that reaches the **read** script only.
- `aidocs/framework/tmp_cleanup.md` (new) with a pointer in `CLAUDE.md`.
- `tests/test_tmp_cleanup.py`, `tests/test_tmp_cleanup_cli.sh`,
  `tests/lib/tmp_cleanup_world.py` (new).

## Reference Files for Patterns

- `.aitask-scripts/lib/agent_sessions.py`: `_claude_store_roots` (always adds
  `$HOME/.claude/projects`), `_lsof_open_files`, `process_environ_value`, `_ps_probe`,
  `read_drop_record_strict`.
- `.aitask-scripts/lib/archive_iter.py`: `find_archived_markdown_by_id(..., errors=[])` for
  loose and bundled tasks. An empty `errors` list is what makes "not found" trustworthy.
- `.aitask-scripts/lib/gate_ledger.py`: `archival_id_from_text`.
- `.aitask-scripts/lib/task_utils.sh`: `task_git` picks the data worktree
  (`.aitask-data`) or the repository itself.
- `.aitask-scripts/lib/sitrep_focus.py`: `instance_token(rec)`, the freeze instance.
- `.aitask-scripts/lib/maintenance_pass.py`: `test_mode()` and its override convention.
- `aidocs/framework/aitasks_extension_points.md` and `shell_conventions.md` before adding
  the scripts.

## Implementation Plan

0. **Probe first** (`resume_after_delete_probe`): in a throwaway Claude session, exit,
   delete its folder, `claude --resume <id>`. If it does not continue, stop and ask.
1. Find session folders from `CLAUDE_CODE_TMPDIR`, `TMPDIR`, `/tmp` and the transcripts.
   Anything that is not one of the two layouts is never a candidate.
2. Find owner, project and task. A task counts as finished only when it is archived in its
   own project with `status: Done`, `completed_at`, and the commit that added the archived
   file, matched by `archival_id` (by `completed_at` for older tasks without one).
3. Give each folder exactly one verdict by the first failing rule. `unknown` and every
   `keep` reason except `git_unsaved` can never be overridden; `git_unsaved` is checked last,
   so such a folder has passed everything else. Includes nested sessions, worktrees in both
   directions, remotes inside temporary locations not counting as a backup, and one
   unidentified live `claude` process pausing everything.
4. During the one walk, compute a SHA-256 over path, type, device, inode, size, mtime and
   ctime. Store only the digest.
5. `scan` totals must add up to what was discovered, or it fails.
6. Reports have one fixed kind: `finished`, `git_unsaved` (by hand), `drop`, `sweep`
   (automatic). t2291_2 adds `other`. A `drop` report ignores exactly one frozen record, at
   one freeze instance, and holds the session's largest removable folder only.
7. `remove` refuses a report of another kind, evaluates every folder again, and compares
   reason, owner, completion evidence, last activity and digest. Just before each folder it
   re-reads processes, open files and the frozen store, then the digest, then (automatic
   kinds only) the setting. Setting off means stop, and keep the rest as `automation_off`.
8. One object holds every location and the process list. `AITASKS_TEST_MODE=1` together with
   `AITASKS_TMP_CLEANUP_WORLD=<dir>` replaces all of them. Either one alone is refused.
9. **Review last** (`real_scan_review`): compare every verdict and total of `scan` on the
   real folders with a separately written check, before `remove` ever touches a real folder.

Do not let `ait tmp-cleanup` reach the apply script: an allow-listed `./ait` verb would then
skip the permission prompt that t2291_2 relies on.

## Verification Steps

- `python3 -m pytest tests/test_tmp_cleanup.py` and `bash tests/test_tmp_cleanup_cli.sh`:
  one passing fixture, then one per rule with only that rule broken. The folder survives and
  the reason names the rule. The plan lists the further cases.
- `shellcheck .aitask-scripts/aitask_tmp_cleanup.sh .aitask-scripts/aitask_tmp_cleanup_apply.sh`
- `./ait tmp-cleanup scan` on real data: totals add up, and nothing is deleted.
- Nothing in this task turns the real setting on or deletes a real folder, except the
  throwaway session's own folder in step 0.
