---
Task: t2554_3_first_observed_edit.md
Parent Task: aitasks/t2554_live_agent_edit_attribution_and_comment_policy.md
Sibling Tasks: aitasks/t2554/t2554_4_concurrent_use_evaluation.md, aitasks/t2554/t2554_5_remaining_edit_adapters.md, aitasks/t2554/t2554_6_coordination_and_retrospective.md
Archived Sibling Plans: aiplans/archived/p2554/p2554_1_comment_guidance.md, aiplans/archived/p2554/p2554_2_edit_hook_feasibility.md
Base branch: main
Output branch: main
plan_verified:
  - claudecode/opus5_6 @ 2026-12-22 18:54
---

# Ship the first observed-edit adapter and `ait who-edits` (t2554_3)

## Context

When several agents share one checkout, `git status` shows a dirty file but not who changed it. t2554_2 showed that Claude Code reports each finished `Edit` and `Write` with its path and session. t1343_1 (6a80d78ab) delivered the shared claim store. This task joins the two:

1. an opt-in Claude Code hook that records each successful edit in the store;
2. `ait who-edits -- <path>`, a read-only lookup that shows observed edits, plan declarations, Git state and possible merge overlap, each separately.

Everything is advisory. A missing name is acceptable. A wrong *confirmed* name is a failure. Parent design: `aiplans/p2554_live_agent_edit_attribution_and_comment_policy.md`.

### What verification changed in the existing plan

| Finding (2026-12-22) | Effect |
| --- | --- |
| The store is delivered. One record file holds one checkout key, and each path's time must be stored with the evidence for that same edit. | One record file per session and checkout. Evidence is stored per path, not per session. |
| A session record alone was wrong in 18 live events with no induced fault. | It never names a task. It only raises or lowers a name that the task lock gives. |
| `aitask_integration.sh` is in HEAD but closed unless `AIT_INTEGRATION_PREVIEW=1`. | Follow the setting as it stands. Never force the preview. |
| `ait` runs an update check that writes a cache and may use the network. | Add `who-edits` to its skip list, or a lookup would write. |
| `claude_hooks_merge.py` treats a foreign project's path, an `FOO=1` prefix and a wrapper script as our own command (reproduced). | Too loose for removal. Edit capture gets its own strict settings editor, and the session-hook merger stays unchanged. |
| In a blobless partial clone, `git cat-file` downloads missing objects even with `--no-optional-locks` (reproduced). | Block lazy fetching in every offline Git call, nested ones included. |
| `claims_for_path` also returns proposed, stale and unverified entries, all with checkout `unknown`. | Show each row's own strength and never print a bare "declared". |
| `git ls-files -- 'ai[t]'` matches `ait` (reproduced). | Use `git --literal-pathspecs` for every query about a path. |
| After `git fetch --refmap= --no-write-fetch-head`, the tracking ref still shows a lock released elsewhere, while the fetched commit does not (reproduced). | Keep offline and fetched history apart. Fetched history reads the exact remote commit. |
| The hook payload carries no edit time. The live Claude 2.1.348 fixtures show no repeated call id: 44 callbacks (38 `Edit`, 6 `Write`) with 44 distinct ids. Two nested Codex events in the same file are not counted. | No repeat was seen, but that is not a guarantee. Check it again live and state the limit. |
| Claude Code is now 2.1.354. The probe tested 2.1.348. | Confirm with a small live check. |

### Decisions by the user

- **Probable names are shown**, marked as such and with the reason.
- **Process id, start time and host name are stored** with each edit. The record is local and gitignored.
- **Lookup is offline by default** and writes nothing. `--fetch` contacts the remote once. Without it, a name is at most *probable*.
- **At most 10 live Claude turns**, small model, isolated scratch project.

## Files to change

- `.aitask-scripts/lib/edit_observations.py` (new)
- `.aitask-scripts/aitask_edit_hook.sh` (new)
- `.aitask-scripts/aitask_who_edits.sh` (new)
- `.aitask-scripts/lib/claude_edit_hook.json` (new)
- `.aitask-scripts/lib/claude_edit_hook.py` (new)
- `.aitask-scripts/aitask_setup.sh`
- `ait`
- `tests/test_edit_observations.py` (new)
- `tests/test_who_edits.sh` (new)
- `tests/test_edit_capture_setup.sh` (new)
- `tests/lib/edit_hook_live.py`
- `tests/test_edit_hook_probe.sh`
- `website/content/docs/commands/who-edits.md` (new)
- `website/content/docs/commands/_index.md`
- `website/content/docs/commands/setup-install.md`
- `aidocs/framework/file_claims.md`
- `aidocs/framework/edit_hook_feasibility.md`

None of these is dirty now. Other sessions have uncommitted work in this checkout, so re-check each file before editing it and commit only these paths. `file_claims.py` needs no change.

## Design

### The record

Written with `file_claims.update_json(main_root, owner, name, fn, timeout_s=1)`:

- **Owner:** the task named by the local lock at the edit, or `_untasked`. After a task switch, one session therefore has one record per task.
- **Name:** `observed-<12 hex of agent+session>-<12 hex of checkout>.json`.

```json
{"schema": 1, "kind": "observed", "agent": "claudecode", "session": "<id>",
 "checkout": "/abs/root",
 "paths": {"src/extra.py": {"at": "<now_ts>", "tool": "Edit",
   "host": "h", "pid": 123, "start": "456", "start_kind": "proc",
   "session_task": "42_3", "lock_task": "42_3", "lock_state": "read"}}}
```

The merge replaces a path's **whole** entry, and only when the new `at` is later. Replays and older events change nothing. Other paths and peers are untouched. No content, patch, transcript path or raw payload is stored.

### Naming the task

| Case at lookup | Shown |
| --- | --- |
| `--fetch` gave the exact remote commit, and **its** history at the edit time, the session record and the stored lock all name the same task | confirmed |
| Lock history names one task, but the lookup was offline, the fetch failed, or another source is missing or differs | probable, with the reason |
| History gives no answer (no ref, commit in the same second, commit times out of order), but a lock was stored | probable, with the reason |
| History is readable and shows no lock, or more than one, for that process | edit without a task: agent, session tag, time |

A lock matches only on host name, process id and a strong start time. The history rule is the probe's `read_lock_history`: it answers only when commit times separate cleanly around the edit.

**Two history sources, never mixed.** The reader takes the commit to read as a required argument and has no default ref:

- *Offline:* the commit that `origin/aitask-locks` points to now. At most probable.
- *Fetched:* the commit id that `ls-remote` returned for the lock branch. The fetch leaves the tracking ref alone on purpose, so that ref is never read as fetched evidence.

If that exact commit, its history or a lock object in it is unavailable, the lookup uses the offline source, says so, and shows at most probable. When both are readable and disagree, the fetched one decides.

### Delivery: what is and is not guaranteed

- **Guaranteed:** merging by time. An event with an equal or older `at` changes nothing.
- **Not guaranteed:** recognizing a callback that Claude Code itself delivers again. It would get a new time and look like a new edit, and after a task switch it could name the new task.
- **Supported:** Claude Code `Edit` and `Write`, interactive, through the exact synchronous hook entry that setup installs, on the versions tested live.
- **Withheld:** the edit is recorded without a task (`lock_state: "delivery_unverified"`) when the installed entry is not that exact entry (for example `async` was added), or when no `claude` process is an ancestor of the hook. The lookup then never derives a name from history.

No call ids are stored, and there is no ledger or deduplication store.

### Where an edit landed

Resolve the real path, then the Git root of its nearest existing parent. The agent's directory is never used.

| Destination | Hook |
| --- | --- |
| Main checkout | record |
| Integration checkout confirmed by `aitask_integration.sh resolve` | record |
| Task's own worktree, confirmed by `aitask_task_worktree.sh resolve` | no record; the lookup reads Git instead |
| `.git`, `.aitask-gates`, task data, another repository, unclear role | no record |

### Git calls

All Git calls go through one helper, used by the hook and the lookup:

- **Offline:** `GIT_NO_LAZY_FETCH=1`, plus an empty `GIT_ALLOW_PROTOCOL` that blocks every transport on Git versions without the first setting. Both are environment variables, so the resolver scripts and their Git calls inherit them.
- **Read-only:** `--no-optional-locks`. **Literal:** `--literal-pathspecs`.
- A missing object, reported as `missing` or as a failed command, is *unavailable* evidence. It never reads as "no lock", "clean" or "no overlap".
- Only `--fetch` lifts the network block, and only for its own two commands and the lock objects they need.

## Implementation

### Pre-phase (risk mitigations)

1. [characterize_hook_merge] `claude_hooks_merge.py` now stays byte-identical, so this step became smaller. Run its existing tests before and after the change, and add one case with both hooks in the same settings file: session-hook install and status must give the same result whether or not edit capture is present.

### Main steps

1. **`lib/edit_observations.py`: shared core.** Port the small, tested pieces from `tests/lib/edit_hook_probe.py` (process ancestry, `held_by`, `read_lock_history`, `classify_root`). Production code must not import from `tests/`.
   - `resolve_destination(path)` returns main root, checkout, relative path and role. The hook and the lookup both use it, so they cannot disagree about a path.
   - Read locks with one `git cat-file --batch` call instead of one `git show` per lock. The commit is always passed in: see "Two history sources".
   - `session_task()` uses `agent_sessions.load` and needs exactly one record with this session id and this project root. A damaged store gives no task.
   - The acting agent is the nearest `claude` process above the hook, so a nested agent never inherits the outer agent's lock. Without `/proc` (macOS), the edit is recorded without a task.
   - `observations_for_path()` builds on `list_records(prefix="observed-")`. It validates each record as a whole and reports a damaged one as a gap.

2. **`aitask_edit_hook.sh`: the adapter.** A thin wrapper that runs the module's `capture` verb.
   - Always exit 0, print nothing on stdout, never change the tool result.
   - Accept only `PostToolUse` for `Edit` or `Write` with a session id and an absolute `file_path`. The edited file must belong to this script's own repository.
   - Take the time at the start of the handler. It stands for the edit time only under synchronous delivery. The hook checks its own settings entry with `claude_edit_hook.py` and withholds the task when it is not the exact one.
   - `AIT_EDIT_CAPTURE=0` turns capture off for a session.
   - A busy or damaged store loses that observation, with one line on stderr.

3. **`ait who-edits [--fetch] -- <path>`.** Resolve the path from `AIT_INVOCATION_PWD`. Missing files are allowed. Directories and paths outside the repository exit 2. Example:

   ```text
   src/extra.py   (checkout /home/me/proj)
   Git now:  modified, not staged

   Observed edits
     t42_3  probably   Claude Code, session 1a2b3c4d, 4 min ago, still running
            reason: remote locks not checked (use --fetch)
     no task           Claude Code, session 9f8e7d6c, 2 h ago, ended
   Declared in plans
     t51    approved target, declared 1 h ago
     t52    proposed: was approved, but the plan has changed since
     t53    proposed: added while working, not in the plan
     (declarations do not record which checkout they mean)
   Possible merge overlap
     t60    changed in aiwork/t60_parser (from Git, not an observed edit)

   Not covered: shell edits, other agents, sessions without the hook.
   No entry here does not mean the file is free. A commit of this file
   includes every session's changes in it.
   ```

   - **Observed** lists every matching session. Running, ended or unknown comes from `parallel_admission_collect.lock_holder_liveness`, asked only when the host matches.
   - **Declared** comes from `claims_for_path`, and each row keeps its effective state, origin and reason. Only a row that reads `approved` is called an approved target. The others say *proposed* and why: never approved, plan changed since approval, plan section changed or plan missing (stale), or added at runtime. A subtree entry shows the subtree. An `unknown` checkout is stated and never assumed to be the queried one. Neither kind hides or changes the other. A name that the declaration grammar rejects reads "cannot be checked", not "none".
   - **Overlap** checks other task-owned worktrees for this path, both uncommitted and against the merge base. An unreadable worktree is reported as unknown.
   - Store gaps are always printed. Control characters in names are escaped.
   - `--fetch` runs `ls-remote`, then fetches only if that commit is missing locally, with `--refmap= --no-write-fetch-head --no-tags`, automatic maintenance off, no credential prompt and a 5 s limit for each command. It moves no ref. History is then read from the commit `ls-remote` returned, never from the tracking ref.

4. **Setup.** Three standalone modes, each skipping all other setup steps like `--hooks-only` does:
   - `ait setup --with-edit-capture` installs the hook. The flag itself is the consent.
   - `ait setup --no-edit-capture` removes it.
   - `ait setup --edit-capture-status` prints installed, missing, ambiguous (naming the entry), disabled (`disableAllHooks`) or invalid, and writes nothing.

   A plain `ait setup` neither installs nor asks. The fragment ships in `.aitask-scripts/lib/`, so `install.sh` needs no new seed step. It targets `PostToolUse` with matcher `Edit|Write` and a 5 s timeout, in `.claude/settings.json`, where the session hook already lives. That file is normally committed, so setup says that the choice applies to everyone using the project, and leaves the change uncommitted for review.

   `lib/claude_edit_hook.py` owns only an **exact** match: event `PostToolUse`, our matcher, and an entry equal to the fragment in every key.

   | Entry that names `aitask_edit_hook.sh` | Install | Remove |
   | --- | --- | --- |
   | Exact match, once | already installed | removed, with any group this leaves empty |
   | Only a path to another project's script | ignored | kept |
   | Anything else: `async` or another added key, other timeout, matcher or event, environment prefix, wrapper, absolute path to this project's script, duplicate | refused, entry named | refused, entry named |

   A refusal leaves the file byte-identical. Everything else in the file is preserved. Writes use the same read-only check and `ait_atomic_write_text` as the session hook.

5. **Dispatcher.** Add the help line, the `who-edits` route, and the update-check skip with its reason in the comment.

6. **Docs.**
   - `who-edits.md`: turning capture on and off, the example above, a "before you commit" walk-through, what each level means, and the limits, including the supported delivery and versions.
   - `_index.md` and `setup-install.md`: the command and the flags.
   - `file_claims.md`: the observation record under the registry contract, and the "stays invisible until t2554_3" limit corrected.
   - `edit_hook_feasibility.md`: which options were chosen, and the live results.

7. **Live check, at most 10 turns.** Reuse the isolation, guard and turn ledger from `tests/lib/edit_hook_live.py`, on a scratch copy that includes these changes. Two interactive sessions with different tasks edit the same shared file, and each must be found by `ait who-edits` **before** any commit. Then switch tasks in one session, edit again, commit, and look again. Compare every name with the harness log. In the same turns, reuse the harness's call-id comparison to look for repeated callbacks, a callback with no matching call, and one that arrives after the task switch.

   Two harness details make this comparison valid:
   - **One transcript per session.** `transcript_calls()` reads only the last transcript in the store, which is wrong for two sessions. Give it an optional native session id, taken from the launched pane's own record, and select the single store record with that id. No match, or more than one, makes the comparison *untested*. It never falls back to another transcript. Check each session's calls against its own callbacks, separately, and require both to have at least one. Existing callers keep their behaviour.
   - **The real hook runs.** Install it in the scratch project with `ait setup --with-edit-capture`, so its entry is the exact one. The harness's capture hook runs beside it and supplies the call ids, which the real hook does not store.

   Any wrong confirmed name stops the task and comes back to you. Report the number of callbacks and the version, and claim nothing beyond them. A repeated or late callback also comes back to you. If the protected setup cannot run, record the check as untested.

## Verification

**Offline tests**, in scratch repositories with a local bare remote and the real lock script:

- **Shared acceptance example:** `docs/user guide.md` declared, `docs/context.md` only mentioned, `src/extra.py` edited outside the plan and also changed in another task's worktree. All four stay distinct, with no claim on `guide.md`.
- **Identity:** task switch, two locks held, nested agent, resumed session, missing or damaged session store, another host with the same process id, rewound lock ref, commit times out of order, failed fetch. Re-run the probe's ownership cases against the production history reader. None may give a wrong confirmed name.
- **Stale tracking ref:** a second clone releases the lock, and in another case takes it over, *before* the edit, while the local ref still shows the old owner. With `--fetch` the old owner is never confirmed, and never named when the fetched history shows otherwise. Offline it is at most probable. All refs are unchanged. With the remote commit made unavailable, the result drops to at most probable.
- **Delivery:** equal and older times change nothing. An `async` entry, a changed entry and a hook without a `claude` ancestor each record the edit without a task. One test documents that a redelivered event with a new time is *not* recognized.
- **Live harness, offline:** with two sessions in one store, each id selects its own transcript in either order. An unknown or duplicate id gives *untested*.
- **Destinations:** from a dedicated worktree to a shared absolute path and the reverse, integration checkout with the preview on and off, symlinks, spaces, a new file in a new directory, another repository, task data.
- **Concurrency:** two callbacks for different paths in one session, two sessions on one path, duplicates and older times. No entry is lost.
- **Evidence survives** a full commit, partial commit, abort and crash. Git state and liveness change independently.
- **No writes or network:** hash the store, the object directory, the index, all refs and the update-check cache around an offline lookup. With `--fetch`, refs, index and store stay identical.
- **Partial clone:** in a blobless clone with a missing lock object, a lookup, a capture and a nested resolver call make no remote attempt (checked through a logging `upload-pack`) and add no objects. The name reads as unavailable or falls back to the stored lock. Repeat with only the protocol block, as on an older Git.
- **Declarations:** an approved plan edited afterwards, a runtime-only entry, a removed plan and an unknown checkout, each beside an observation of the same path. Each keeps its own wording, and the observation is unchanged.
- **Literal names:** `ai[t].py`, `a*.py` and `:(top)x` beside matching decoys, in the shared checkout and in a task worktree. Only the exact file's state and overlap appear.
- Capture changes no source file or index.
- **Setup:** install twice, status, remove, remove when absent; other hooks, `SessionStart` and permissions unchanged; every row of the ownership table, plus invalid and read-only files, with refusals byte-identical.
- **Hook failures:** bad JSON, busy lock, damaged record and `AIT_EDIT_CAPTURE=0` all exit 0 with empty stdout.
- **Negative controls:** remove the host check, the "later time wins" rule, the update-check skip, the lazy-fetch block and the literal-path option, and make the fetched reader use the tracking ref, in a scratch copy. Each must make a test fail.

**Regressions:** `test_session_hook.sh`, `test_session_hook_install.sh`, `test_setup_hooks_only.sh`, `test_claude_hook_status.sh`, `test_file_claims.py`, `test_claims_cli.sh`, `test_edit_hook_probe.sh`, `test_change_surface.sh`, the approval tests and `test_no_raw_tmux.sh`. Compare any failure with an unmodified copy. Run `shellcheck` on the shell files and `check_links.py --build` for the docs.

**Cost:** report p50 and p95 of the hook over 200 replays, for the main checkout and for a task worktree.

**By hand:** inspect the output for a real confirmed edit, a declared-only peer and an unrelated dirty file, and again after a clean commit. List unsupported modes for t2554_4.

## Out of scope

Codex and OpenCode adapters (t2554_5), shell edits, line-level attribution, a public JSON format, pruning old records, and any change to approval, staging, archival or Codebrowser.

## Completion

Follow task-workflow **Step 9 (Post-Implementation)** for gates, cleanup and archival. Work is on the current branch, so there is no merge. Before that, separate measured results from untested cases in the final notes. Leave the parent and the other children active.

## Risk

### Code-health risk: low
- Edit capture writes the same `.claude/settings.json` that holds the session hook, so a mistake could damage it · severity: low (residual: exact ownership, refusal by default, session-hook merger unchanged) · → mitigation: inline pre-phase characterize_hook_merge
- Once enabled, the hook adds time to every edit, and more in a task worktree, where resolver scripts run. It is opt-in, limited to 5 s and measured · severity: low · → mitigation: none needed

### Goal-achievement risk: medium
- Offline lookups never say "confirmed", so users may discount correct names. The reason line points to `--fetch`, and t2554_4 measures usefulness · severity: medium · → mitigation: none needed here
- A rare wrong name could go unseen in so few live turns. The same holds for a callback delivered twice. The strict rule for "confirmed" limits this, and t2554_4 keeps looking · severity: medium · → mitigation: none needed here

### Planned mitigations
- timing: pre-phase | name: characterize_hook_merge | type: test | priority: high | effort: low | inline_risk: low | added_complexity: low | addresses: edit capture and the session hook share one settings file | desc: Prove session-hook install and status are unaffected by edit capture

## Post-Review Changes

### Change Request 1 (2026-12-22)

Seven forwarded concerns, each checked against the code first. All were valid.

1. **Settings race: fixed.** Install and removal go through `lib/registry_cas.sh`: up to 3 attempts, then refusal with nothing written. Interleaved updates are tested in both directions.
2. **Live harness isolation: fixed within the requested scope.** Setup gets a scratch HOME without `AITASKS_HOME` and runs inside the guard. `who_edits` prints SKIP and starts nothing. The wider repair is t2611, which t2554_4 now depends on.
3. **Unquoted project path: fixed.** The shipped entry quotes `$CLAUDE_PROJECT_DIR`. The installed command is run in a project whose path has a space.
4. **Names judged without the session: fixed.** `judge_rows` compares session, edit order and path. All 24 saved rows were judged again against the sessions' own transcripts: no wrong name.
5. **Impossible dates: fixed.** Such a record is a gap, stays on disk and hides no other record.
6. **Task guessed from a folder name: fixed.** Only the framework's resolvers name a worktree's task. Otherwise the row shows `?`.
7. **Second Git record ignored: fixed.** A staged deletion with the file still present is shown as such.

**Added by the user:** the full `ait setup` asks "Enable edit capture for ait who-edits? [y/N]" right after the session hook question. The default is No, also without a terminal. This replaces the plan's rule that a plain setup never asks.

### Change Request 2 (2026-12-22)

Four forwarded concerns, all valid.

1. **Live parser dropped parent-task rows: fixed.** Every task number and level is now kept and judged. The 24 saved rows were judged again.
2. **Installed but `disableAllHooks` set: fixed.** Install says that nothing is recorded yet, from the prompt and from the flag. The policy itself is not changed.
3. **Setup suite inherited `AITASKS_HOME`: fixed.** It is unset beside the scratch HOME.
4. **Ignored copy after `git rm --cached`:** deferred to t2612, as the concern proposed.

### Change Request 3 (2026-12-23)

**Record validation checked types, not contents: valid, fixed.** An unpaired surrogate in the session and a NUL in the process start crashed the lookup, and records with an unsupported agent or tool were shown as Claude Code edits. Now only values that `capture` can write pass: agent, tool, printable session and host, and a process with a sane id and numeric start time. Anything else is a gap beside the healthy rows, and the file is left alone. The writer applies the same check before it stores. Tested with the real liveness probe, and through the real command with and without `--fetch`.

### Change Request 4 (2026-12-23)

**Storing an edit validates the record twice: valid, no code change.** The cost only matters for sessions with thousands of edited paths. Deferred to its own follow-up task, as the concern proposed.

## Final Implementation Notes

- **Actual work done:** An opt-in Claude Code `PostToolUse` hook records each finished `Edit` and `Write` in the claim store. `ait who-edits [--fetch] -- <path>` shows observed edits, plan declarations, Git state and possible merge overlap, each separately. Setup has three standalone flags and one question with the default No. Docs: `who-edits.md` (new), `setup-install.md`, `_index.md`, `file_claims.md` ("Observed edits"), `edit_hook_feasibility.md` ("What was built").
- **Deviations from plan:**
  - The full `ait setup` asks about edit capture. The user added this at review; the plan said it never asks.
  - `tests/data/edit_hooks/README.md` was not in the file list. It now names the harness's known gap.
  - Settings are written through `lib/registry_cas.sh`, not `ait_atomic_write_text` alone.
  - The live check used 6 of 10 turns and stopped at a guard finding.
  - The inspection also reads `.claude/settings.local.json`, because a second copy there would run too.
- **Issues encountered:**
  - The third live run wrote a scratch-project record into the real `~/.claude.json`, without a trust grant. The likely cause is a cover lost when another session replaces that file; that run was not traced. `who_edits` is switched off until t2611 is done. The record was left in place.
  - An early version of `test_who_edits.sh` ran the lock script from the real repository. A check right afterwards showed no lock and no commit from it on the real lock branch. The test now works inside its scratch folder only.
  - `file_claims.md` and `commands/_index.md` also held uncommitted edits of t1343_2. Only this task's hunks were committed.
- **Key decisions:**
  - A session record alone never names a task. `confirmed` needs the fetched lock history, the stored lock and the session record to agree.
  - Only an entry equal to the shipped one is owned. Anything else that names the script is refused with its position.
  - A callback that Claude Code itself repeats gets a new time and is not recognized. No call ledger was added.
  - A record passes only with values that `capture` can write, and the writer applies the same check.
- **Measured:** Claude Code 2.1.354, small model, 3 runs with 24 displayed rows: no wrong name, 12 callbacks with 12 different ids. Before a task switch 5 of 6 edits were `confirmed` with `--fetch`; after it 6 of 6 were `probably`. Hook cost p50/p95: 156/175 ms in the main checkout, 204/243 ms in a task worktree.
- **Not tested or not supported:** the quoted hook command in a live session, headless sessions live, macOS (edits are listed without a task), a Claude Code started through node or npm, shell edits, Codex, OpenCode, larger models. A lock change in the same second as an edit keeps the name at `probably`.
- **Test results:** the task's own suites and the regressions pass on a clean copy of the commit. `test_setup_failopen_probes.sh` has one failure and `test_frozen_agents_acceptance.sh` times out, both on unmodified HEAD too. The second therefore says nothing about freeze and restore.
- **Documentation review:** `who-edits.md`, `setup-install.md`: level ok, prose ok, reader not-run(not-beginner), claims ok. `_index.md`: level ok, prose ok, reader not-run(untagged), claims ok. `file_claims.md`, `edit_hook_feasibility.md`: prose ok, reader not-run(untagged), claims ok, one level finding each (no `depth`), left as it is because contributor pages carry no frontmatter.
- **Upstream defects identified:**
  - `seed/claude_settings.hooks.json:9 — the session hook command does not quote $CLAUDE_PROJECT_DIR, so the hook cannot run in a project whose path has a space`
  - `.aitask-scripts/aitask_setup.sh:4051 — merge_claude_hooks reads, merges and replaces .claude/settings.json without checking for a change in between, so a concurrent write is lost`
  - `.aitask-scripts/aitask_setup.sh (snapshot_pre_setup_dirty) — the _ait_list_framework_changes call has no unverified: tag, so tests/test_setup_failopen_probes.sh fails on HEAD`
- **Notes for sibling tasks:**
  - t2554_4: do t2611 first (it is in `depends`). `judge_rows` in `edit_hook_live.py` judges names per session, edit and path. Measure how often `probably` is still useful.
  - t2554_5: a second agent needs its name in `AGENT`/`TOOLS`, `_agent_kind`, `record_problem` and the lookup text, which assume Claude Code today. Codex needs patch headers parsed for paths.
  - Follow-ups: t2611 (harness cover), t2612 (ignored copy after `git rm --cached`), t2619 (validate only the new entry).
