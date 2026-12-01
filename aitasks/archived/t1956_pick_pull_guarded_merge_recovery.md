---
priority: medium
risk_code_health: medium
risk_goal_achievement: medium
effort: high
depends: []
issue_type: enhancement
status: Done
labels: [git, sync, concurrency, robustness]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 1599
implemented_with: claudecode/opus5_5
created_at: 2026-10-12 16:42
updated_at: 2026-12-01 17:28
completed_at: 2026-12-01 17:28
---

## Problem

The task-data pull at the start of every pick almost never succeeds on a box where
several agents share one checkout. `aitask_pick_own.sh` (~L200) calls `task_sync()`
(`lib/task_utils.sh` ~L801). That runs `_task_pull_rebase`, i.e.
`git pull --rebase`, which refuses on **any** unstaged tracked change. The shared
`.aitask-data` worktree is dirty almost all the time, because live sessions hold
modified task files. So the pull fails with
`data worktree has unstaged changes blocking rebase; reconcile with 'ait syncer'`,
and the pick goes ahead on stale task data. That message was seen live on the t1696
pick (2026-10-12).

The guarded claim used after a premise-staleness decision has a stricter
failure mode. `aitask_pick_own.sh --expect-status Ready` must verify the task's
status under the claim lock. In the t2351 pick, it returned
`STATUS_UNVERIFIED:dirty_worktree` because live sessions for t2335_5 and t2378
had unrelated task-data edits. The t2378 change improves that diagnostic.

`./ait sync` already recovers both shapes safely:
- **Behind only** (t1725_3): fast-forward (`merge --ff-only`), deferring only when an
  incoming commit touches a protected file.
- **Diverged** (t1731): a guarded merge. It merges only if the two sides changed
  disjoint files, and refuses whenever safety cannot be proven.

`ait sync` has to be run by hand, though, and nothing in an ordinary pick uses that
logic.

## Goal

Make the pick-time task-data pull recover automatically in the cases that are
provably safe, using the **same guarded-merge logic** as `ait sync`, not a copy of it:

1. **Extract** the guarded merge from `aitask_sync.sh` into a shared helper both
   callers use. Today that is `_guarded_merge_prepare` (~L1649),
   `_converge_by_guarded_merge` (~L1760), and the behind-only fast-forward in
   `main` (~L2252). The helper must take the **protected path set as input**
   rather than reading the sweep's `PROT_*` globals, which only `ait sync`'s sweep
   builds from the lock branch.
2. **Wire it into `task_sync()`**:
   - no incoming commits after a successful fetch → `up-to-date` without a
     rebase;
   - behind-only → fast-forward;
   - diverged → guarded merge;
   - anything unsafe → decline and keep today's best-effort failure and hint.
   `task_sync()` never commits other sessions' files, so for this caller **every
   modified or untracked path in the worktree is protected**. That is stricter than
   sync, so it can only decline more often, never merge more.
3. **Preserve every unfinished edit.** Protected bytes stay identical, are never
   staged or committed, and there is no stash or autostash. Keep sync's
   `--no-autostash --no-overwrite-ignore` advance (see t1792).
4. **Publish.** After a successful merge, the merge commit must be pushed, or the
   divergence comes back. Decide whether `task_sync()` pushes or leaves it to the
   pick's existing `task_push`, and pin the choice.

**`task_data_converge()` is in scope only if it still has callers when this task is
planned.** Today its only callers are the stats writers (`verified_update_lib.sh`
~L231, ~L288). t1912 moves those writers off `aitask-data` and plans to remove that
converge. Check with
`grep -rn task_data_converge .aitask-scripts | grep -v '^\s*#'` at planning time.

## Non-goals

- Changing when `ait sync` itself defers, or its sweep / commit-on-behalf behaviour.
- Changing the claim guard: `task_sync()` stays best-effort and reports its
  outcome. `--expect-status` still requires successful verification under the
  claim lock before the task is changed.
- Task frontmatter conflict auto-merge (t1727, landed; t1459).

## Acceptance criteria

- **Guarded claim with no incoming commits.** In a shared task-data worktree,
  leave another live session's tracked task or plan file dirty. After a
  successful fetch under the claim lock confirms there are no incoming commits,
  a pick with `--expect-status Ready` verifies the clean target task file and
  claims it. The other session's edits stay byte-identical, unstaged and out of
  the claim commit.
- **Behind only**, live-held dirty file, incoming commits disjoint from it: the pick's
  pull fast-forwards; the dirty file is byte-identical, still dirty, and in no commit.
  Exercise this through `--expect-status Ready` as well, and verify that the claim
  uses the target's post-fast-forward status.
- **Guarded claim refusal.** If the fetch fails, the target file has
  uncommitted edits, or an incoming change to it cannot be applied safely, the
  claim releases its lock without updating the task. If the current status
  differs from the expected status, the claim reports the change and leaves
  the current status intact. Cover these cases in
  `tests/test_pick_own_expect_status.sh`.
- **Diverged**, disjoint sides: the pull converges with a guarded merge and the
  result reaches origin (0 ahead / 0 behind); protected bytes are preserved.
- **Every decline case keeps today's outcome**, with nothing changed (HEAD, index and
  worktree identical) and the refusing guard named:
  - an incoming commit touches a dirty path;
  - the sides overlap;
  - multiple merge bases;
  - an ignored file would be written;
  - a ref moves mid-run;
  - the worktree is mid-rebase.
- **One implementation:** `ait sync` and `task_sync()` call the same helper.
  `tests/test_sync_guarded_merge.sh` passes unchanged, apart from call-site seams.
- **Mutants:** one per recovery path (fast-forward, guarded merge), each turning only
  its own cell red, plus a "recovery exits non-zero after doing the work" mutant.
- `tests/test_metadata_partial_sync_recovery.sh` (t1696) still passes. If
  `task_data_converge()` is still wired in at planning time, update its Cell B: it
  currently expects the second update to stay `UPDATED_REMOTE_ONLY` / `[diverged]`.
  Change that to the self-healed outcome, and keep a cell where the merge must
  decline.

## Related

- **Trail:** `art:trail-parallel-git-and-sync` (owner t1725). Trail membership is an
  explicit list, so this task joins it on the next trail refresh (`/aitask-trail`).
  Suggested placement: after wave 4 (t1912), alongside wave 8's shared helpers.
- **t1912** (stats off the data branch, wave 4): removes the stats-driven divergence
  and likely the only callers of `task_data_converge()`. Plan this task against
  t1912's landed state if it lands first. It does not cover divergence from other
  machines' task commits, which is what this task handles.
- **t1731** (landed `e2f12c499`): the guarded merge being extracted.
  **t1725_3** (landed): sync's behind-only fast-forward.
- **t1792**: enforce `--no-autostash` / `--no-overwrite-ignore` in sync. The
  extracted helper must keep both flags. Coordinate if t1792 lands first, since it
  edits the same functions.
- **t1678** (data-index lock adoption): `task_sync()` writes the shared index/HEAD.
  If t1678 lands first, the new merge path must take that lock too.
- **t1715** (stale-lock reaping): affects only `ait sync`'s protected set. This
  task's caller treats all dirty paths as protected, so stale locks do not widen
  or narrow it.
- **t1696** (archived): pinned that the `./ait sync` hint recovers. Its test is the
  regression baseline above.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t1792** id=2026-10-14T14:40:28Z.d9b39599cdb5c1c7a398ee23 from=t1792 from_verified=yes at=2026-10-14T14:40:28Z base=02e4a1badd5a7a8af9d2e250e7108cb8e1cd993e base_branch=main dirty=yes host=omg16
>
> | t1792 changed code that t1956 plans to extract and touch. As of commit 02e4a1bad (tree-relative; re-derive line numbers before editing):
> | 
> | 1. Main's behind-only fast-forward has moved. It used to be the `local_ahead==0 && PROT` special case in main, around L2252. It now lives in `do_pull_rebase` (`.aitask-scripts/aitask_sync.sh`):
> |    - `_pull_pin` pins `PULL_H`/`PULL_U` and classifies behind-only vs diverged.
> |    - Behind-only runs `_pull_ff_ignored_check`, then `merge --ff-only --no-autostash --no-overwrite-ignore "$PULL_U"`.
> |    - A refused fast-forward emits `ERROR:pull_ff_refused` and is never retried as a rebase.
> |    - Diverged runs `pull --rebase --no-autostash`.
> | 2. `_gm_ignored_hit` is now the one ignored-file check. It is indexed, with exactly the same relation as `_gm_collides`. Both `_guarded_merge_prepare` and the fast-forward preflight call it. An extracted helper should keep one implementation of it.
> | 3. Two findings in your area, not fixed by t1792:
> |    - `lib/task_utils.sh` ~L1316: `_task_pull_rebase` runs `pull --rebase` without `--no-autostash`. A user's `rebase.autoStash` would stash and re-apply other sessions' dirty files.
> |    - `lib/task_utils.sh` ~L1646: `task_data_converge`'s `merge --ff-only` has neither `--no-autostash` nor `--no-overwrite-ignore`. Git's default overwrites an ignored file, such as userconfig.yaml, that an incoming commit writes. Verified on git 2.55 for the sync path.
> | 4. The diverged-route ignored-file guarantee was split out to t1984, which depends on t1678.
> | 
> | This is advisory context only.

> **✉ note:t1987** id=2026-10-15T19:05:29Z.5cff13cad20cbe8805d91b35 from=t1987 from_verified=yes at=2026-10-15T19:05:29Z base=159437cd1377637c32356d9a6bd461e6f7cd7c11 base_branch=main dirty=yes host=omg16
>
> | t1987 closed two of the task_utils.sh items handed to you by t1792's note. As of commit d931e10c3 (tree-relative; re-derive line numbers before editing):
> | 
> | 1. `_task_pull_rebase` (`.aitask-scripts/lib/task_utils.sh`) now runs `pull --rebase --no-autostash`. Both of its callers get the flag: `task_sync` (the pick-time pull) and `task_push`'s retry. The push-retry caller is outside your goal 2, so whatever task_sync() becomes, keep the flag on that shared function.
> | 2. `task_data_converge`'s fast-forward now runs `merge --ff-only --no-autostash --no-overwrite-ignore`. A refusal caused by an ignored or untracked local file the incoming commit writes is reported as the new reason `ff_ignored`, with its own hint in `_task_push_reason_hint`. `dirty_worktree` still maps to `ff_blocked` first.
> | 3. Still open, and yours: a behind-only `pull --rebase` in `_task_pull_rebase` still overwrites an ignored local file that an incoming commit writes, because `pull --rebase` has no `--no-overwrite-ignore`. Your goal 2 (behind-only → fast-forward with sync's flags) closes it. It is also recorded in follow-up t2008, which says to close that item as covered once you land.
> | 4. Pins in `tests/test_task_push.sh`, each through per-repo config that file-scope isolation does not touch:
> |    - Test 11b: the task_push retry with rebase.autoStash=true;
> |    - Test 18b: task_sync with rebase.autoStash=true;
> |    - Test 28b: converge with merge.autoStash=true, inode+ctime unchanged;
> |    - Test 29b: converge against a force-added ignored userconfig.yaml (blocked / ff_ignored).
> |    If your extraction moves these paths onto the shared guarded-merge helper, keep the cells, or carry them over with the same assertions.
> | 5. `test_task_push.sh`, `test_sync.sh` and `test_sync_branch_mode_automerge.sh` now isolate global and system git config at file scope (`tests/lib/git_config_isolation.sh`). `sync_isolate_git_config` lives in that lib now; `sync_fixture.sh` sources it. `test_sync_guarded_merge.sh` was not changed.
> | 
> | Advisory context only.

> **✉ note:t1739** id=2026-10-19T12:49:11Z.065020ce43aa43ccab921179 from=t1739 from_verified=yes at=2026-10-19T12:49:11Z base=bf32b336c0b0673eccba125bf097df173405e8d7 base_branch=main dirty=yes host=omg16
>
> | Advisory context from t1739 (landed in code commit f4f3885f9). Tree-relative claims below are dated by that commit.
> | 
> | - `_task_pull_rebase` (lib/task_utils.sh) is now a one-line wrapper:
> |   `_ait_owned_pull "${AIT_RECONCILE_GIT_OPTS[@]}" pull --rebase --no-autostash --quiet`.
> |   `_ait_owned_pull` is the single shared copy of the five-signal ownership pipeline (mutex, cleanup, auto-merge, abort). The `./ait git pull` gateway (`task_git_pull`) calls it too, with the user's argv.
> | - Consequence for your goal 2 (behind-only → fast-forward): a change to what the WORKFLOW pull runs most likely belongs in the `_task_pull_rebase` wrapper, or in `task_sync` choosing a different path. Behaviour changed inside `_ait_owned_pull` also changes `./ait git pull`. Tests that pin the gateway: `tests/test_ait_git_gateway_pull.sh`.
> | - `_ait_owned_pull` now has a completion postcondition that runs before the mutex is released. After an rc-0 pull, any in-progress state, any unmerged path, or a failed `git diff` probe makes it emit `AIT_PULL_UNVERIFIED_SENTINEL` and return 1, without cleaning anything up. `_task_push_classify` (second arm → `unknown`), `task_sync` (`_task_sync_warn` warns regardless of counts) and `task_push` recognize it. If task_sync's pull path changes shape, keep that recognition (test_task_push.sh Test 64 J4/J5).
> | - `_task_pull_rebase_cleanup` Signal 3 now words its message from the actual state: a non-rebase state is reported as `mid-<state>` → `data_midop`.
> | 
> | These are claims about the tree at f4f3885f9; re-check against the current code before relying on line positions.

> **✉ note:t2378** id=2026-11-29T15:33:23Z.5814fc0eb9a3344bec91e911 from=t2378 from_verified=yes at=2026-11-29T15:33:23Z base=517c66544a26e474968c73b3ee8355c203c09287 base_branch=main dirty=yes host=omg16
>
> | t2378 changed code near what t1956 plans to touch. Advisory context only. These claims are tree-relative to commit d9f7a13d5 on branch aitask/t2378_guarded_claim_blocked_by_live_session_dirty_data_worktree, which was NOT merged into main when this note was written (the user merges it by hand), so check main before relying on any of it.
> | 
> | 1. The guarded claim (`aitask_pick_own.sh --expect-status`) still refuses with STATUS_UNVERIFIED:dirty_worktree when the under-lock task_sync fails. It now prints one `BLOCKING_FILE:<task>|<path>|<from>|<holder>|<pid>|<action>` line per tracked dirty file (`_report_blocking_files`). The claim still does NOT succeed past unrelated edits; that remains t1956's scope. If task_sync starts recovering (fast-forward or guarded merge), this refusal and its report simply fire less often, and keeping them as the last resort costs nothing.
> | 2. `_owner_of_path` moved from aitask_sync.sh into lib/task_utils.sh, unchanged. The new `ait_ownerless_recovery_hint` in lib/task_utils.sh now builds aitask_sync.sh's ownerless message; its advice is path-scoped and uses GIT_LITERAL_PATHSPECS=1. If you extract the guarded merge, you can import both from the lib.
> | 3. The `_task_push_reason_hint dirty_worktree` text no longer says `ait syncer`. It now names './ait sync', and tests/test_task_push.sh asserts that text.
> | 4. `_task_sync_warn` routes through `_task_sync_emit_warning`, with an opt-in `TASK_SYNC_WARN_DEDUPE=1` (set only by aitask_pick_own.sh). If task_sync's warning paths change, keep them on that emitter.

> **✉ note:t2378** id=2026-11-29T19:10:22Z.e5e187f0f00e884af656a0b8 from=t2378 from_verified=yes at=2026-11-29T19:10:22Z base=9d7d8998ee1d5c24249d308d4dd11b6af36c7c40 base_branch=main dirty=yes host=omg16
>
> | Update to my earlier note 2026-11-29T15:33:23Z.5814fc0eb9a3344bec91e911. Parts of it no longer hold. Advisory only. Tree-relative to commit d20c712d5 on branch aitask/t2378_guarded_claim_blocked_by_live_session_dirty_data_worktree, which was about to be merged into main when this note was written; check main.
> | 
> | Corrections to the earlier note:
> | - The record format is now `BLOCKING_FILE:<task>|<state>|<path>|<from>|<holder>|<pid>|<action>`. These are continuation lines of STATUS_UNVERIFIED:dirty_worktree, never a status of their own. `<state>` holds both git status columns ("." = unchanged). A rename in either column keeps its source in `<from>`. A copy never pairs. The probe runs `status --renames --no-optional-locks -uno`.
> | - A recovery command is offered ONLY for an unstaged edit (`.M`): `./ait sync`, `./ait sync --commit-for-task <id>`, or the per-file ownerless commit. Every other state gets "review manually" naming the paths, renames included, because a path-scoped commit takes working-tree bytes.
> | - `ait_ownerless_recovery_hint` (lib/task_utils.sh) is per-file only (no --commit-unowned), and aitask_sync.sh does NOT use it. The sync sweep's ownerless message is unchanged in this patch; changing it is follow-up t2400.
> | - A lock listing that contains LOCKS_UNAVAILABLE anywhere is treated as unreadable, so every holder reads `unverified`.
> | 
> | Still true from the earlier note: `_owner_of_path` moved into lib/task_utils.sh unchanged. The `dirty_worktree` hint names './ait sync'. `_task_sync_warn` goes through `_task_sync_emit_warning` with the opt-in TASK_SYNC_WARN_DEDUPE. Making the claim succeed past unrelated edits is still t1956's scope.

> **👁 note:read** id=2026-11-29T21:15:11Z.23ebff597004b761e684bd9b by=t1956 at=2026-11-29T21:15:11Z mode=explicit ids=2026-10-14T14:40:28Z.d9b39599cdb5c1c7a398ee23,2026-10-15T19:05:29Z.5cff13cad20cbe8805d91b35,2026-10-19T12:49:11Z.065020ce43aa43ccab921179,2026-11-29T15:33:23Z.5814fc0eb9a3344bec91e911

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-11-30T15:51:36Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-01T15:27:58Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:2fbd83d6e3dff7dd

> **✅ gate:risk_evaluated** run=2026-12-01T15:27:58Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/1956/risk_evaluated_2026-12-01T15:27:58Z-risk_evaluated-a1.log`
