---
Task: t1956_pick_pull_guarded_merge_recovery.md
Base branch: main
Output branch: main
---

# t1956 — pick-time task-data pull: guarded fast-forward / merge recovery

## Context

Every pick runs `task_sync()` (`lib/task_utils.sh` ~L1391), which runs
`_task_pull_rebase` (`git pull --rebase --no-autostash`). The pull refuses on
**any** unstaged tracked change, and the shared task-data checkout almost always
holds other live sessions' edits. So the pick works from stale data, and the
guarded claim (`aitask_pick_own.sh --expect-status`) refuses with
`STATUS_UNVERIFIED:dirty_worktree` even when nothing is incoming. This pick hit
exactly that.

`./ait sync` already recovers safely: a protected fast-forward when behind-only
(`do_pull_rebase`), and a guarded merge when diverged (`_guarded_merge_prepare`
/ `_converge_by_guarded_merge`, t1731). This task extracts that logic into one
shared helper and has `task_sync()` use it. For task_sync, **every**
dirty or untracked path is protected.

### Decisions

- `task_data_converge()` is **out of scope**:
  `grep -rn task_data_converge .aitask-scripts | grep -v '^\s*#'` finds only its
  definition (callers are tests only).
- **Legacy mode** (user choice): the "no incoming → up-to-date" route and the
  protected fast-forward. A diverged legacy branch keeps today's
  `_task_pull_rebase` **unchanged**, with its known exposures, which belong to
  t1984, so a pick never writes or pushes a merge commit onto the user's code
  branch.
- **Branch mode, diverged → the guarded merge.** The pick never starts a
  rebase that the analysis has not proven safe. A rebase replays local history:
  its writes are not the tip-to-tip diff (replaying an add-then-delete of an
  ignored path deletes the unsaved file), and `pull --rebase` picks its replay
  range by fork-point while a pinned `rebase U` uses the merge-base, so the two
  diverge after an upstream rewrite. The merge replays nothing: it writes exactly
  `diff H..c`, where `c` is built from `merge-tree`. Today's `_task_pull_rebase`
  is kept for **one** branch-mode shape only, a **pristine** worktree (no
  tracked, untracked or ignored file present, as listed). There, nothing unsaved
  exists that any replay range or fetched tip could overwrite, and keeping it
  preserves t1727's frontmatter auto-merge for that shape.
- **Known task conflicts still auto-resolve** (user decision). When the plain
  guarded merge declines for `sides_overlap` / `merge_conflict`, the **existing
  resolver** (`ait_automerge_files` → `board/aitask_merge.py`, t1727) runs on
  **committed versions in an isolated checkout**: a temporary detached linked
  worktree at `U`, with `merge --no-commit H`. That is the rebase's orientation
  (ours = upstream, theirs = local), so the driver's `--rebase` semantics hold.
  The result tree becomes the merge commit `c` (parents U, H). `c` is applied and
  published only through the same guarded checks as the plain merge: protected
  paths unwritten, no ignored-file collision, a start-bound `--ff-only
  --no-overwrite-ignore` apply, and the protected diff unchanged. If any file
  stays unresolved, the result is a decline (`unresolved_conflict`). The real
  worktree is never touched before the apply, and the temporary worktree is
  always removed.
- **Upstream-rewrite boundary** (all of task_sync's merge routes, and any result
  with local commits ahead): the merge treats `merge-base(H,U)..H` as "local". A
  superseded upstream commit in that range would be resurrected, and an
  ahead-only "no incoming" result would keep and later publish it, as in a
  **remote rewind** to an ancestor. Whenever `ahead > 0`, require
  `merge-base --fork-point <tracking-ref> H == merge-base H U` **before**
  accepting `none` or attempting any merge. Otherwise the history cannot be
  verified: legacy mode and a pristine branch-mode worktree go to today's pull,
  which reconciles a rewind through the fork-point; anything else is declined
  with `boundary_unverified`, which fails closed. An unavailable fork-point
  counts as unverified.
- **Publish** (user choice): `task_sync()` pushes the guarded merge itself, in a
  single attempt: a compare-and-swap push (`--force-with-lease=<ref>:<U>`) of
  the exact candidate, proven to fast-forward from `U`, to the explicit upstream,
  **before** the local apply.
- t1678 (writer lock) has not landed, so there is no writer lock to adopt. The
  pull mutex is held from the fetch through the apply (Concurrency boundary
  below).

### Plan-review findings (each confirmed, and where addressed)

1. A stale tracking ref after a no-argument fetch → explicit-source fetch, `U`
   pinned from it (Design §T3).
2. Branch-mode clean divergence fell through to `pull --rebase` without an
   ignored check → branch-mode divergence now uses the guarded merge (with its
   ignored check), and the rebase is kept only for a pristine worktree that has
   no ignored file (§T5).
3. A bare push could publish beyond the verified merge → `<merge-sha>:<merge-ref>`
   to the explicit remote, non-force (§T6).
4. `git status` hides assume-unchanged/skip-worktree edits → a blob comparison of
   the target (§P).
5. A clean flagged target can't persist a claim → any index flag refuses before
   any write (§P).
6. The rebase fallback fetched again → removed. The merge applies exactly the
   pinned `U`, and the pristine rebase has nothing unsaved to lose (§T5).
7. A move of HEAD to an ancestor → every apply is bound to H: a pre-apply
   recheck plus an `ORIG_HEAD` binding (§Lib, Concurrency).
8. Rebase replay paths are not the tip diff → no rebase on any non-pristine tree.
   The merge's write set is exactly `diff H..c` (§T5). An add-then-delete fixture
   pins it.
9. A different replay boundary after an upstream rewrite → no pinned rebase. The
   merge gets the fork-point boundary check (§T5), and the spike compares trees.
10. Same-SHA branch switch → the expected **branch ref** is part of both the
    pre-check and the post-check (§Lib). Detection only, stated as such.
11. A remote rewind yields `behind=0` and kept the dropped commit → the boundary
    check runs whenever `ahead > 0`, before `none` is accepted (§T5). A rewind
    guarded-claim fixture asserts that the task is neither claimed nor published.
12. The pristine-only gate lost t1727's auto-merge with `userconfig.yaml` present
    → per the user's decision, the resolver runs in an isolated checkout and its
    result goes through the guarded apply (§Lib `gm_resolve_isolated`, §T5).
14. A fatal isolated merge produced a candidate that dropped the local edit →
    an exact merge-state proof (rc 1, `MERGE_HEAD == H`, `HEAD == U`, a
    successful non-empty conflict scan) and a result-consistency proof against
    `H`, `U` and the merge base. Everything else fails closed (§Lib).
15. A non-force push of the candidate republished removed content after a remote
    rewind → a `--force-with-lease=<ref>:<U>` compare-and-swap push of a candidate
    proven to fast-forward from `U`, **published before the local apply**, so a
    refused publish leaves the local branch at `H` and the claim refuses (§T6).
16. A repo-wide `worktree prune` could drop another checkout's registration →
    the cleanup removes only this invocation's checkout and reports a failed
    removal (§Lib).
17. An ordinary pick could republish rewound content through its usual
    `task_push` or the workflow's later push → every claim stops on
    `history_unverified` before it claims or pushes anything. After a refused
    CAS publish the pick continues only on a proven normal advance (§T7, user
    decision: no persistent block). Manual pushes and `ait sync`'s own push are
    the stated, pre-existing gap, given a follow-up.
20. The oracle ran `merge-tree H U` while the merge merges H into U, which is not
    symmetric under `merge=union` → the oracle runs `merge-tree U H` inside the
    temporary checkout, with the same config and attributes as the merge (§Lib
    2b).
18. A clean same-file overlap (merge rc 0) was rejected, and git-clean
    overlapping paths were misclassified → a `merge-tree` oracle: rc 0 is
    accepted when the oracle agrees, non-conflicted paths must match the
    oracle's tree, and conflicted paths must be driver-resolved (§Lib).
19. The protections were stale after the publish network gap → the dirty set
    and collision checks are refreshed under the re-acquired mutex before the
    local apply (§T6 step 3).
13. The no-incoming route skipped the branch recheck → before *any* success
    return, the route rechecks the symbolic branch and its commit, and exports
    them. `verify_expected_status` rechecks both again right before reading the
    status (§T5, §P).

Inbox notes folded in: keep `--no-autostash` on `_task_pull_rebase` (t1987);
never edit `_ait_owned_pull` (t1739); keep `AIT_PULL_UNVERIFIED_SENTINEL`
recognition (Test 64 J4/J5); warnings on `_task_sync_emit_warning` with the
`./ait sync` hint (t2378); keep `BLOCKING_FILE` reporting as the last resort;
one `_gm_ignored_hit` (t1792).

## Design

### §Lib — new `.aitask-scripts/lib/guarded_merge.sh`

A **move** of sync's guarded-merge machinery, re-parameterized so it reads no
`PROT_*` global. Guard: `_AIT_GUARDED_MERGE_LOADED`. It uses `_ait_data_git` and
`task_git`.

Moved **verbatim**: the `GM_*` globals, `_gm_refuse`, `_gm_show`, `_gm_names_into`,
`_gm_collides`, `_gm_ignored_hit`, and `_sync_test_seams_enabled` /
`_sync_test_seam` (same names, same marker file, same `AIT_SYNC_SEAM_*`).

```bash
# _gm_report_refusal [<prefix>]          default "sync" (sync text unchanged)
#
# _guarded_merge_prepare <la> <ra> <unknown 0|1> <head-rev> <upstream-rev> [protected…]
#   Today's body; PROT_STATE-unknown → $3; GM_H/GM_U pin <head-rev>/<upstream-rev>
#   (sync passes HEAD '@{u}' = today; task_sync passes its checked SHAs);
#   PROT_PATH loop → "$@" after shift 5.
#
# gm_merge_build <la> <ra> <msg> <unknown> <head-rev> <upstream-rev> [protected…]
#   The decide-and-build half of today's _converge_by_guarded_merge:
#   _guarded_merge_prepare, then commit-tree GM_TREE -p GM_H -p GM_U.
#   0 GM_CANDIDATE=c / 1 declined / 2 failed (GM_ERROR=guarded_merge_failed).
#   Writes nothing but objects.
#
# gm_merge_converge <la> <ra> <msg> <unknown> <head-rev> <upstream-rev> [protected…]
#   sync only: gm_merge_build, then today's seam pre_guarded_ff, the unbound
#   gm_ff_apply c, and today's post-check (HEAD == c, protected diff). The return
#   contract is today's: 0 merged (GM_MERGED) / 1 declined / 2 failed. task_sync
#   never calls it; it calls gm_merge_build and then check → publish → bound apply.
#
# gm_ff_check <H> <U> <unknown> [protected…]         0 clear / 1 refused
#   unknown → unknown_state; a protected path _gm_collides with ANY H..U path
#   (--no-renames, deletions included) → protected_written; GM_WRITTEN = H..U
#   --diff-filter=d → _gm_ignored_hit: hit → ignored_written, 2 / listing
#   failure → unknown_state (sync's two message texts, verbatim).
#
# gm_ff_apply <T>    task_git "${AIT_RECONCILE_GIT_OPTS[@]}" merge --ff-only
#   --no-autostash --no-overwrite-ignore --quiet "$T" inside $( ).
#   0 / 1 (GM_SLUG=ff_refused, GM_FF_ERR, GM_REFUSAL).
#
# gm_bound_apply <branch-ref B> <expected-start H> <target T>
#   1. pre-check: `symbolic-ref -q HEAD` == B AND `rev-parse --verify B` == H,
#      else _gm_refuse head_moved (names which half failed); return 1, nothing written.
#   2. _sync_test_seam pre_bound_apply            (tests: inside the window)
#   3. gm_ff_apply T                             (rc 1 → decline ff_refused)
#   4. post-check: `symbolic-ref -q HEAD` == B, `rev-parse B` == T, and
#      ORIG_HEAD == H. Else return 2, GM_ERROR=apply_unbound, with the observed
#      branch/start/end in GM_ERROR_DETAIL. Never a decline: something may have
#      been written, and that cannot be undone.
#
# gm_boundary_check <tracking-ref> <H> <U>    0 verified / 1 refused
#   fp=$(merge-base --fork-point <tracking-ref> H) must succeed and equal
#   $(merge-base H U); else _gm_refuse boundary_unverified (names fp vs base,
#   or "fork-point unavailable"). Read-only.
#
# gm_resolve_isolated <H> <U> <message>        0 resolved (GM_RESOLVED=c) /
#                                              1 declined / 2 failed
#   Requires _ait_load_automerge (missing → _gm_refuse resolver_unavailable).
#   Exactly one merge base (else multiple_merge_bases). All in one subshell,
#   so no global leaks; the parent reads the one result line from stdout:
#   1. tmp=$(mktemp -d); `_ait_data_git -c core.hooksPath=/dev/null worktree
#      add --detach --quiet "$tmp/wt" "$U"`. A fresh checkout of committed
#      content only, with no dirty, untracked or ignored file in it.
#   2. _AIT_DATA_WORKTREE="$tmp/wt" (subshell-scoped), so _ait_data_git and
#      ait_automerge_conflict_path address the isolated checkout;
#      `_ait_data_git "${AIT_RECONCILE_GIT_OPTS[@]}" -c core.hooksPath=/dev/null
#      merge --no-ff --no-commit --no-autostash --quiet "$H"`, rc captured.
#      The user's merge config (e.g. merge.verifySignatures) is honoured,
#      never overridden.
#   2b. **Independent oracle, same order and same effective settings as the
#      merge.** Inside the temporary checkout at U, after `worktree add` and
#      before the merge, run `_ait_data_git "${AIT_RECONCILE_GIT_OPTS[@]}"
#      -c core.hooksPath=/dev/null merge-tree --write-tree -z --name-only U H`.
#      This is **U first, then H**, exactly like checking out U and merging H, and
#      it reads the same attributes (U's `.gitattributes`, e.g. `merge=union`)
#      and the same repository config the merge will read. rc 0 → clean, giving
#      the oracle tree OT with conflict set OC = ∅. rc 1 → OT (with markers) plus
#      the conflicted names OC. Any other rc or unparseable output → FAILED
#      (oracle_unavailable). The oracle writes only objects.
#   3. **Merge-state proof, fail closed.** Proceed only when ALL hold, else print
#      "FAILED <what>" (→ rc 2, nothing is ever committed):
#      - merge rc ∈ {0, 1}, and it must **agree with the oracle**: rc 0 only
#        when OC = ∅ (a clean overlap, i.e. same file, different lines; this
#        is accepted, exactly as today's pull accepts it), and rc 1 only when
#        OC ≠ ∅. rc ≥ 2 (fatal, e.g. a signature refusal) → "FAILED merge_rc=<n>";
#      - `rev-parse --verify MERGE_HEAD` == H exactly (with `--no-commit`, rc 0
#        leaves MERGE_HEAD too), and `rev-parse HEAD` == U;
#      - the conflict scan `diff --name-only -z --diff-filter=U` exited 0, and its
#        set equals OC exactly (∅ for rc 0). A failed scan is FAILED, never
#        "nothing to resolve".
#   4. Only when OC ≠ ∅: ait_automerge_files "<OC>" (same driver, same --rebase
#      orientation: ours = upstream U, theirs = local H). Anything remaining →
#      "UNRESOLVED <files>". Then `ls-files -u -z` must exit 0 and be empty (else
#      UNRESOLVED / FAILED). The driver-resolved set DR must equal OC.
#   5. tree=$(write-tree), then the **result-consistency proof** against the
#      oracle, which separates git-clean paths from driver-resolved ones:
#      - every path **not in OC** (local-only, remote-only, identical on both
#        sides, and git-clean overlaps alike) must be byte-identical (mode and
#        blob) between `tree` and OT: `diff --quiet OT "$tree" -- . ':(exclude)…OC'`,
#        with the exclusions passed as literal pathspecs;
#      - every path **in OC** must be in DR (driver-resolved and staged) and
#        must no longer carry conflict markers. The oracle's marker version is
#        never accepted, so `tree` must differ from OT at every OC path.
#      A candidate built from an untouched U index (the local edit dropped) or one
#      that rewrote a git-clean path fails this. A mixed candidate (one clean
#      overlap plus one driver-resolved conflict) passes. Then
#      c=$(commit-tree "$tree" -p "$U" -p "$H" -m "<message>" [+ " (auto-merged
#      N task file(s))" when DR ≠ ∅]) → print "RESOLVED <c>".
#   6. Cleanup of **this invocation's checkout only** (subshell EXIT trap):
#      `merge --abort` inside it if a MERGE_HEAD remains, then
#      `worktree remove --force "$tmp/wt"` and `rm -rf "$tmp"`. **No repo-wide
#      `git worktree prune`**: it would remove the registration of any other
#      linked checkout that happens to be unavailable. If the remove fails, warn
#      `task data sync: could not remove the isolated checkout <path>: <git line>
#      — remove it with './ait git worktree remove --force <path>'`, and the
#      parent's result becomes rc 2 (resolve_cleanup_failed), so a leftover is
#      never silent.
#   The parent maps: RESOLVED → 0 with GM_RESOLVED=c; UNRESOLVED →
#   _gm_refuse unresolved_conflict "<files>" → 1; FAILED, a missing line, or a
#   failed cleanup → 2 with GM_ERROR=resolve_failed and the reason. The real
#   worktree, its index and HEAD are never touched by this function.
#
# gm_apply_commit <B> <H> <c> <unknown> [protected…]   0 / 1 / 2
#   The ONE guarded apply for any merge commit c built from committed content
#   (the plain guarded merge's and the resolver's alike):
#   written = diff --name-only -z --no-renames H c; protected collision →
#   protected_written; _gm_ignored_hit over the --diff-filter=d set →
#   ignored_written (2 → unknown_state); then gm_bound_apply B H c; then the
#   protected diff `diff --quiet H c -- <protected>` (else 2,
#   guarded_merge_unverified). task_sync uses it for both the plain and the
#   resolved candidate, so the two share one apply. It is split into
#   gm_apply_check (the read-only collision part) and the apply proper, so that
#   task_sync can check, then publish, then apply.
#
# gm_publish_cas <remote> <merge-ref> <expected-remote U> <candidate c>  0 / 1 / 2
#   1. prove c is a fast-forward from U: `merge-base --is-ancestor U c` (else
#      2, publish_not_ff);
#   2. `_task_push_git push --quiet --force-with-lease=<merge-ref>:<U>
#      "<remote>" "<c>:<merge-ref>"`. The lease is a compare-and-swap: the
#      remote ref is updated only if it is still exactly U. Since c descends
#      from U, the update is a fast-forward; the lease never forces anything,
#      it only refuses a moved remote (advanced or rewound);
#   3. rc 0 → published; a lease or non-ff rejection → _gm_refuse remote_moved
#      → 1, with nothing published; any other failure → 2 (network, auth),
#      also with nothing published.
```

Slugs gain `head_moved`, `boundary_unverified`, `unresolved_conflict`,
`resolver_unavailable` and `remote_moved`, all reachable only from task_sync. In
test_sync_guarded_merge.sh the completeness scan changes in two call-site-seam
ways only: it reads `lib/guarded_merge.sh`, and its `UNREACHABLE` map gains those
five slugs, each with the reason "task_sync only; ait sync uses neither the bound
apply, the boundary check, the isolated resolver nor the CAS publish".

### Concurrency boundary

| Concurrent writer | Excluded? | Protection |
|---|---|---|
| Other **managed pulls** on this host (`task_sync`, `task_push`'s retry, `./ait git pull`) | **Yes**: the pull mutex is held from the fetch through the apply and the post-check | — |
| `aitask_sync.sh` (no pull mutex), framework writers (`task_git` commits, `aitask_update.sh`, …; t1678's lock not landed), raw `git` (reset, checkout/switch) | **No** | Detection only: (1) the pre-check (branch ref + SHA) refuses with nothing written; (2) git's `index.lock` serializes the checkout itself; (3) a descendant move (a commit, which is what framework writers do) is a non-ff that git refuses, so a decline; (4) an ancestor move or a same-SHA branch switch **inside** the residual window is caught by the post-check (branch == B, B == T, ORIG_HEAD == H) and reported `failed`/`unknown`, naming what moved. The checkout it allowed is **not** undone. (5) Throughout, `--no-overwrite-ignore` and git's dirty/untracked refusals keep file bytes from being overwritten. |

The **remote** is the exception, because there git does offer a
compare-and-swap. The publish uses `--force-with-lease=<ref>:<U>`, so any
concurrent writer to the remote branch (another machine, `ait sync`, another
pick), whether it advances or rewinds it, makes the publish fail with nothing
published, and the local apply never runs.

No porcelain takes an expected HEAD or branch, and git has no lock spanning two
commands, so (4) is detection by design. Full exclusion is t1678's writer lock;
once it lands, this path must take it (Related list in the task).

### `aitask_sync.sh` — behaviour-preserving call-site swap

- Source `lib/guarded_merge.sh` after task_utils.sh, and delete the moved definitions.
- `_converge_by_guarded_merge` becomes a wrapper: unknown from PROT_STATE,
  non-empty PROT_PATH as args, the same message with `n=${#PROT_REASON[@]}`, and
  `gm_merge_converge … HEAD '@{u}' "${paths[@]}"`. rc 2 → today's
  `batch_out "ERROR:$GM_ERROR"` + same `warn`; rc 0 → same `sync: guarded merge`
  line.
- `_pull_ff_ignored_check` → `gm_ff_check "$PULL_H" "$PULL_U" 0`;
  `ignored_written` → `ERROR:pull_overwrites_ignored` + today's text;
  `unknown_state` → `_pull_refuse_unverified "$GM_REFUSAL"`.
- `do_pull_rebase` behind-only: `gm_ff_apply "$PULL_U"`, with the same
  `ERROR:pull_ff_refused` + text using `GM_FF_ERR`.
- Everything else in sync is unchanged. Adopting the start binding in sync is a
  follow-up suggestion, not this task.

The only behaviour change visible in sync is **none**. The merge's ff now
carries `AIT_RECONCILE_GIT_OPTS` (rerere/maintenance pins), matching sync's own
behind-only ff.

### §T — `lib/task_utils.sh`: `task_sync()` recovery pre-step

1. `_ait_load_guarded_merge`: a lazy loader (the `_ait_load_automerge` pattern).
   With the lib missing, today's pull runs unchanged (fixtures that copy
   task_utils.sh alone stay on today's path).
2. New outcome globals, reset on entry: `TASK_SYNC_ROUTE`
   (`none|ff|merge|resolved|rebase|""`), `TASK_SYNC_DECLINED` (slug|""),
   `TASK_SYNC_MERGE_PUBLISHED` (`yes|no|""`), `TASK_SYNC_BRANCH_REF` and
   `TASK_SYNC_HEAD` (set only on a recovery-path success).
3. **Upstream identity + verified fetch.** `_task_sync_upstream` resolves the
   branch ref `B` (`symbolic-ref -q HEAD`, full `refs/heads/…`),
   `branch.<b>.remote`, `branch.<b>.merge` and the tracking ref
   (`rev-parse --symbolic-full-name @{u}`, which must be `refs/remotes/…`).
   Anything missing, or the remote being `.`, → not applicable (today's pull).
   `_task_sync_fetch` = `_ait_data_git "${AIT_RECONCILE_GIT_OPTS[@]}" fetch --quiet
   "<remote>" "+<merge-ref>:<tracking-ref>" 2>&1`. With an explicit source, a
   deleted remote branch fails the fetch instead of leaving a stale ref. `U` is
   pinned from the tracking ref read right after an rc-0 fetch; every later step
   uses the pinned SHAs, never `@{u}`. It is its own function, so the fixture can
   fail it.
4. `_task_sync_dirty_set`: `_TS_PROT` (paths), `_TS_TRACKED` (0/1) and
   `_TS_UNKNOWN` come from
   `_ait_data_git --no-optional-locks status --porcelain=v1 -z
   --untracked-files=all --no-renames` (both ends of a rename). A failure →
   unknown, which fails closed.
5. `_task_sync_recover` (after the no-remote check; one exit, always releases
   the mutex): **0** = outcome set, **1** = not applicable → today's pull,
   **2** = failed with `_TS_ERR` and an optional `_TS_REASON`.
   - Lib missing → 1. In-progress state at `_data_wedge_gitdir` → 1 (today's
     `rebase_in_progress`/`data_midop`). Upstream not applicable → 1.
   - Mutex busy → 2 (today's "another session is reconciling…" → `pull_locked`).
     Fetch fails → 2 (classified as today: `remote_unreachable`, or `unknown`
     with git's line for a deleted upstream).
   - Seam `post_fetch` (tests: a branch switch after the fetch). Pin
     `H` = `rev-parse --verify B`. `behind`=H..U, `ahead`=U..H.
   - **Boundary first, whenever `ahead > 0`:** `gm_boundary_check <tracking-ref>
     H U`. On refusal, legacy mode or a pristine branch-mode worktree → 1
     (today's pull, which reconciles a rewind or rewrite through the
     fork-point); otherwise → decline `boundary_unverified`. This runs before the
     `none` route below, so a remote **rewind** (behind = 0, with the dropped
     upstream commit still in H) is never accepted as up-to-date.
   - `behind == 0` → **branch recheck**, then `up-to-date`, route `none`. The
     recheck requires `symbolic-ref -q HEAD == B` and `rev-parse B == H`; a
     failure is `failed`/`unknown` with "the data checkout moved during sync".
     The same recheck is the last step of every success return (the ff and merge
     routes already end in `gm_bound_apply`'s post-check). On success, export
     `TASK_SYNC_BRANCH_REF=B` and `TASK_SYNC_HEAD=<final HEAD>`; both are reset
     on entry and empty on the today's-pull path, where the caller keeps today's
     behaviour.
   - `ahead == 0` → **ff** (both modes): `gm_ff_check H U $unk "${_TS_PROT[@]}"`
     → seam `pre_pull_apply` → `gm_bound_apply B H U` → `diff --quiet H U --
     <protected>`. 0 → `synced`, route `ff`.
   - diverged, **legacy** → 1 (today's pull, unchanged; a comment names t1984's
     exposure so the missing preflight is not read as an oversight).
   - diverged, **branch**:
     - **Pristine** (`_TS_PROT` empty, not unknown, and
       `ls-files -z -o -i --exclude-standard` lists nothing and succeeds) → 1:
       today's `_task_pull_rebase` with its auto-merge. With nothing unsaved in
       the worktree, no replay range or refetched tip can overwrite anything. The
       residual is a file created between this check and the pull (t1984's
       write-time scope), named in the comment.
     - Otherwise (the boundary is already verified above) → the **plain guarded
       merge**: `gm_merge_build ahead behind "ait: Merge <U12> into aitask-data
       — pick-time pull" $unk H U "${_TS_PROT[@]}"` → candidate `c`, route
       `merge`. 2 → failed (`unknown`, `GM_ERROR_DETAIL`); 1 with any slug other
       than `sides_overlap` / `merge_conflict` → decline.
     - Plain build declined for `sides_overlap` / `merge_conflict` → **isolated
       resolution**: `gm_resolve_isolated H U "ait: Merge <U12> into
       aitask-data — pick-time pull"` → candidate `c = GM_RESOLVED`, route
       `resolved`. 1 → decline (`unresolved_conflict`, …); 2 → failed.
     - Either candidate then goes through §T6: `gm_apply_check` (an overlap on a
       **dirty** path resolves in isolation but declines here at
       `protected_written`, so the unsaved bytes win) → CAS publish → bound local
       apply.
   - **Decline** → `TASK_SYNC_DECLINED=$GM_SLUG`. Reason: `ff_ignored` for
     `ignored_written`; `dirty_worktree` when `_TS_PROT` is non-empty (today's
     outcome); `local_diverged` for a branch-mode merge decline with no dirty path
     (its hint already says "reconcile with './ait sync'"); otherwise `unknown`.
     Emit `task data sync: guarded <fast-forward|merge> not possible (<slug>):
     <text>` through `_task_sync_emit_warning`. **Honesty check:** if
     `rev-parse B` ≠ H or the branch changed after a non-success, report
     `failed`/`unknown` "moved during recovery", never "nothing changed".
6. **Publish first, apply second** (routes `merge` and `resolved`). This is
   still the user's "task_sync pushes it, one attempt". The order changes so
   that no local state can ever hold a candidate the remote refused:
   1. Under the mutex: build `c` (merge-tree for `merge`; `gm_resolve_isolated`
      for `resolved`), then `gm_apply_check B H c $unk <protected>`, which
      declines on a protected or ignored collision before anything is
      published. Then release the mutex: no network I/O is done while holding it.
   2. Seam `pre_publish`, then `gm_publish_cas <remote> <merge-ref> U c`, one
      attempt. If the remote moved after `U` was pinned (advanced, or **rewound**
      to an ancestor), the lease rejects the push. Then **nothing is published
      and nothing is applied locally**, `TASK_SYNC_MERGE_PUBLISHED=no`, and one
      fresh refetch classifies the refusal (§T7a): a proven normal advance
      (`U ⊑ new tip`) → decline `remote_moved`, reason `local_diverged`, and the
      pick continues as today; a rewind, a rewrite or a failed refetch → reason
      `history_unverified`, and **every** pick (guarded or not) stops with
      `STATUS_UNVERIFIED:history_unverified` before it claims or pushes
      anything (§T7b). Since the local branch is still `H`,
      no later push can carry `c`, and so cannot republish what the rewind
      removed. A network failure → `failed`/`remote_unreachable`, nothing applied.
   3. Published → re-acquire the mutex → **refresh the live protections**:
      rerun `_task_sync_dirty_set` and `gm_apply_check B H c $unk
      <fresh protected>` against the state as it is **now**. The set from
      step 1 is stale after the network gap. A path staged in the gap with
      content identical to `c`'s version is something `merge --ff-only` would
      treat as a no-op, silently clearing the staged change. The refresh makes
      it protected, so the apply declines `protected_written`. Then seam
      `pre_bound_apply`, `gm_bound_apply B H c` (the pre-check requires the
      checkout still at `B`=`H`), the protected diff over the **fresh** set, and
      the recheck → `synced`, `TASK_SYNC_MERGE_PUBLISHED=yes`. If the local apply then
      declines (`head_moved`, `ff_refused`, mutex busy), the remote already
      holds `c`, which is correct merged committed content, and this checkout
      catches up with a plain fast-forward on the next sync. The report says
      exactly that: `failed`, with the slug and
      "merge <c12> is published; this checkout has not applied it yet". This is
      never `synced`.
7. **Unverified history: stop the pick, and block every later push durably.**
   A remote rewind or rewrite can leave `H` holding commits the remote dropped.
   Any push from `H` (the claim's push, or the workflow's later `./ait git push`
   in a separate process) would republish them. Two layers:

   **(a) Classification.** Reason `history_unverified` (new; it joins the
   classifier vocabulary and gets a `_task_push_reason_hint` arm that never
   points at `./ait sync`, which would push them too):
   - `gm_boundary_check` refused **and** no reconciliation followed. Today's
     fallback pull, when it ran and succeeded, reconciles the rewind through the
     fork-point, and then nothing is blocked;
   - the CAS publish was refused **and** a single explicit refetch shows the new
     remote tip does **not** descend from the pinned `U` (a rewind or rewrite).
     A refetch showing a plain advance (`U ⊑ new tip`) is an ordinary race,
     reported as `remote_moved`/`local_diverged`, and blocks nothing.

   **(b) The pick stops** (user decision: no persistent block and no release
   switch). `aitask_pick_own.sh` checks for `TASK_SYNC_REASON ==
   history_unverified` right after `sync_remote`, **before the lock**, for every
   claim, guarded or not, and again right after the under-lock sync for guarded
   claims. It prints `STATUS_UNVERIFIED:history_unverified` and exits 1. Nothing
   is claimed, no lock is taken (or it is released), and nothing is written or
   pushed. In `--sync`-only mode it prints `SYNC_FAILED:history_unverified`, as
   any failed sync does today. After a CAS refusal, the pick continues only when
   the fresh refetch proves a normal advance (`remote_moved`; the claim then
   proceeds exactly as today); a rewind, a rewrite or a failed refetch is
   `history_unverified`, and the pick stops.

   Scope note (stated in the sync doc paragraph and as a follow-up suggestion):
   this stops the *pick*. A push the user runs by hand later, or `ait sync`'s own
   push (which is the board's background sync), is not gated by this task. sync
   already republishes after a rewind today, independently of any pick.

   **Skill text** (`.claude/skills/task-workflow/SKILL.md.j2`, Step 4): the
   `STATUS_UNVERIFIED:<reason>` bullet stops saying "only with
   `--expect-status`" for this reason. A `history_unverified` sub-bullet is added
   with its question text: "The remote task-data branch was rewound or rewritten,
   and this checkout still holds commits the remote dropped. Nothing has been
   claimed, and pushes are blocked so those commits are not republished.
   Review './ait git log @{u}..HEAD'." The options are "Retry" and "Pick a
   different task", as for the other reasons. Render, regenerate the affected
   goldens, and run `aitask_skill_verify.sh`. Every other skill that parses
   `aitask_pick_own.sh` output (grep for `aitask_pick_own.sh` and
   `STATUS_UNVERIFIED` under `.claude/skills/`, e.g. pickrem) gets the same
   reason in its Claude version. Follow-up tasks are suggested for the
   Codex/OpenCode trees that are not rendered from these templates.
8. The counts are sampled after recovery, as today. The header comment is updated:
   after a recovery-path fetch the unpulled count is current. The warning text is
   unchanged.
9. Shared failure tail: a preset `_TS_REASON` wins over `_task_push_classify`.

### §P — `aitask_pick_own.sh`: guarded claim target

In `verify_expected_status`, after a successful sync and before reading the
status, two checks run:
- **Checkout recheck:** when `TASK_SYNC_BRANCH_REF` is set, `symbolic-ref -q
  HEAD` must equal it and `rev-parse HEAD` must equal `TASK_SYNC_HEAD`. Otherwise
  the lock is released and the result is `STATUS_UNVERIFIED:unknown`: the status
  would be read from a checkout that is not the one synced. The residual window
  from this recheck to the status read is a few reads long, and the same
  concurrency boundary applies.
- `_target_matches_head <rel>`. All its reads use `--no-optional-locks`
  through `_ait_data_git`:
- **Flag first:** `ls-files -v -- ":(literal)<rel>"`. A lower-case letter means
  assume-unchanged and `S` means skip-worktree. Either flag **refuses before any
  write**, even when the content matches. `git add` and the scoped commit cannot
  persist a claim on such an entry, and the pick prints `OWNED` anyway.
- Then `Hb` = `rev-parse --verify -q "HEAD:<rel>"`; exactly one stage-0
  `ls-files -s -z` entry gives `Ib`; a regular file at `<rel>` gives
  `Wb` = `hash-object --path="<rel>" -- "<rel>"`. Clean iff `Hb == Ib == Wb`.

A flag or a mismatch → `STATUS_UNVERIFIED:dirty_worktree` plus
`_report_blocking_files "<rel>" "<state>" "<flag>"`. A probe that cannot run →
`STATUS_UNVERIFIED:unknown`. Both release the lock first and change nothing: no
flag is cleared and no byte is touched.

`_report_blocking_files [<forced path> <state> <flag>]`: when status did not list
the target, it still gets one `BLOCKING_FILE:` record. Its state comes from the
blob comparison (`M.`, `.M`, `MM`, or `..` when only the flag blocks). Its action
is always `review manually:` and names the flag, suggesting
`./ait git update-index --no-assume-unchanged|--no-skip-worktree -- <path>` and
then a retry. It never suggests a commit command. The wire grammar and the reason
vocabulary are unchanged, so the skill text, goldens and other-agent ports need
no change.

### Docs (current-state prose)

- `website/content/docs/workflows/parallel-development.md` (~L52): when other
  sessions hold uncommitted edits, the pick's sync still catches up where that is
  provably safe. It fast-forwards when it has no commits of its own. On the data
  branch it merges and pushes when both sides changed different files, and it
  resolves the task-file conflicts that sync already auto-merges, working on a
  separate checkout and applying the result only when no unsaved or ignored file
  is touched. Otherwise it warns and points at `./ait sync`.
- `website/content/docs/commands/sync.md` ("Sync then tries two other ways"): one
  sentence saying the pick-time sync uses the same two routes and treats every
  uncommitted file as protected.
- `cd website && python3 check_links.py --build`.

## Implementation steps

### Pre-phase (risk mitigations)

1. [baseline_regression_sweep] Before any code edit, run each file of the
   Verification regression list, plus `test_task_push.sh`,
   `test_pick_own_expect_status.sh` and `test_sync_guarded_merge.sh`, on the
   unmodified tree, one file at a time. Save each file's `Results:` line and its
   `FAIL:` lines to `<scratchpad>/t1956_baseline/<file>.txt`. Never stash and
   never `git restore`: the tree is shared with live sessions, so if another tree
   state is needed, use a throwaway `git worktree add` at HEAD. After
   implementation, rerun the set and diff the FAIL lines per file. Each new or
   vanished FAIL is either traced to an intended change named here or fixed.
   Baseline failures are recorded as pre-existing in the Final Implementation
   Notes.

### Main steps

1. (Covered by the pre-phase.)
2. **Spike** (a disposable repo in the scratchpad, with the plan's exact argv),
   transcript kept for the notes:
   - (a) a deleted remote branch with an intact tracking ref → the
     explicit-source fetch exits non-zero and leaves the ref untouched;
   - (b) the normal fetch rewrites the tracking ref;
   - (c) a forced remote rewind is still fetched;
   - (d) `merge --ff-only --no-autostash --no-overwrite-ignore <T>` writes
     `ORIG_HEAD` = the HEAD it really started from, including after a reset to
     an ancestor, and after a same-SHA branch switch it advances the other branch;
   - (e) after an upstream force-push that drops a commit `S` already in H, the
     fork-point differs from `merge-base H U`, while without a rewrite they are
     equal. Also compare the trees and replayed commits of `pull --rebase`,
     `fetch + rebase U` and the guarded merge, to document why the merge needs
     the boundary;
   - (f) the add-then-delete history with an ignored file at the path: the
     guarded merge's write set excludes it, while `rebase U` deletes it.
   - (g) the isolated resolver, run on test_sync_branch_mode_automerge.sh's
     Test 1 fixture (adjacent-line frontmatter conflict): `worktree add
     --detach` at U, `merge --no-commit H`, then `ait_automerge_files` with
     `_AIT_DATA_WORKTREE` scoped to the temporary worktree. It must resolve, and
     the resulting task file must equal what today's `pull --rebase` +
     auto-merge produces in a twin clone. A difference is recorded; if the
     driver's `--rebase` orientation proves asymmetric for merges, stop and
     re-plan.
   - (h) `worktree add` then `remove --force` (no `prune`) leaves no
     `.git/worktrees/<name>` entry and no directory behind; an unrelated,
     temporarily unavailable worktree's registration survives with
     `gc.worktreePruneExpire=now`; and `core.hooksPath=/dev/null` stops a repo
     `post-checkout` hook from running.
   - (i) `push --force-with-lease=<ref>:<U> <remote> <c>:<ref>`: accepted when the
     remote is at `U` and `c` descends from `U`; rejected with nothing changed
     when the remote was rewound to an ancestor, or advanced, after `U` was
     pinned.
   - (j) the isolated `merge --no-commit H` under `merge.verifySignatures=true`
     with an unsigned `H` exits 128 with no `MERGE_HEAD` and an empty conflict
     list, which is exactly the state the merge-state proof must reject.
   - (k) a same-file, different-lines overlap: `merge-tree` exits 0 and the
     isolated `merge --no-commit` exits 0 with `MERGE_HEAD == H`, with identical
     trees. A frontmatter conflict: `merge-tree` exits 1 and lists the file, and
     the isolated merge exits 1 listing the same set. Also confirm the
     `merge-tree -z --name-only` output format on this git, so the parser is
     written against what is actually printed.
   - (l) staging content identical to an incoming path, then
     `merge --ff-only`: rc 0, and the staged entry is gone. This confirms the
     hazard the refresh guards against.

   If any probe disagrees, stop and re-plan before writing task_sync code.
3. Create `lib/guarded_merge.sh` and swap `aitask_sync.sh` onto it. Make the two
   scan edits in test_sync_guarded_merge.sh. The sync suite must match the
   baseline exactly.
4. task_utils.sh: loader, globals, `_task_sync_upstream`, `_task_sync_fetch`,
   `_task_sync_dirty_set`, `_task_sync_recover` (boundary-first, `none` recheck,
   ff, plain merge, isolated resolution), publish, failure-tail preset, comments.
   The lib gains `gm_boundary_check`, `gm_resolve_isolated` and
   `gm_apply_commit` in step 3.
5. aitask_pick_own.sh: `_target_matches_head`, the forced record in
   `_report_blocking_files`, and the `history_unverified` stop (§T7b). The
   task-workflow skill: `SKILL.md.j2` text, then render, regenerate the goldens,
   and run `aitask_skill_verify.sh`.
6. Tests (below), then docs. `shellcheck` on every touched script.

### Post-phase (risk mitigations)

1. [sync_token_inventory_parity] Build a static inventory from HEAD
   (`git show HEAD:.aitask-scripts/aitask_sync.sh`) and from the tree
   (`aitask_sync.sh` + `lib/guarded_merge.sh`). It covers every `batch_out "…"`
   literal up to its first `$`, every `_gm_refuse <slug>`, every
   `_sync_test_seam <point>`, and the first 40 characters of every
   `warn`/`iwarn`/`_warn_verbatim`/`echo "sync: …" >&2` message. Sort and diff
   the two. The only allowed differences are the file location and the
   task_sync-only additions: the slugs `head_moved`, `boundary_unverified`,
   `unresolved_conflict`, `resolver_unavailable` and `remote_moved`, and the seams
   `pre_bound_apply`, `post_fetch`, `pre_publish` and `post_publish`. Paste the verdict into the Final
   Implementation Notes.

## Tests

**New `tests/test_task_sync_recovery.sh`.** It takes an `SRC` override for
isolated mutant runs, uses `tests/lib/asserts.sh`, isolates git config through
`tests/lib/git_config_isolation.sh`, and sets a scratch `AITASKS_LOCK_DIR` for
the seam marker. Fixture: a bare remote, a branch-mode clone, and a second
"other" clone (test_task_push.sh pattern). Every cell asserts `STATUS`, `ROUTE`,
`DECLINED` and `REASON`, and for each protected file: sha256, inode+ctime, still
dirty, not staged, and in no commit.
- **none**: no incoming, plus another session's dirty tracked file →
  `up-to-date`/none, HEAD unchanged (branch and legacy). Also an ahead-only
  variant.
- **ff**: behind-only with a disjoint dirty file → `synced`/ff, HEAD = remote tip
  (branch and legacy).
- **merge**: diverged and disjoint, with a dirty tracked file → `synced`/merge,
  2 parents, 0 ahead / 0 behind, `MERGE_PUBLISHED=yes`.
- **merge with only an ignored file present** (clean tracked state, an ignored
  `aitasks/metadata/userconfig.yaml`) → route merge (not rebase), and its bytes
  are unchanged.
- **pristine diverged** (branch mode, nothing dirty or ignored) → route
  `rebase`; the result tree and HEAD equal what plain `git pull --rebase`
  produces in a twin clone.
- **legacy diverged + dirty** → today's `failed`/`dirty_worktree`, route
  `rebase`, HEAD unchanged, no merge commit.
- **add-then-delete history** (branch mode, clean tracked): local commits add
  then delete `P`, and `P` then exists as an ignored file with unsaved bytes;
  the incoming change is disjoint → route merge, `P`'s bytes unchanged. A
  pre-fix control in a throwaway copy with `rebase U` shows `P` deleted at rc 0.
- **upstream rewrite**: the other clone force-pushes the upstream without a
  commit `S` that H already contains. With a dirty file present → decline
  `boundary_unverified`, nothing changed, and `S`'s removed task file is not
  resurrected. The pristine twin goes through today's pull (route rebase, which
  uses the fork-point), and its tree equals a plain `git pull --rebase` twin.
- **supported frontmatter conflict resolves, with userconfig present**
  (the user's requested cell): branch mode, the normal ignored
  `aitasks/metadata/userconfig.yaml` present, and a local commit and a remote
  commit editing adjacent frontmatter lines of one task (the
  test_sync_branch_mode_automerge Test 1 shape) → route `resolved`, `synced`,
  `MERGE_PUBLISHED=yes`, 0 ahead / 0 behind, and the task file carries both
  edits. `userconfig.yaml` is byte-identical (sha256) and was never rewritten
  (inode+ctime). `git worktree list --porcelain` is unchanged and no temporary
  directory is left. A twin with another session's dirty `t2` also present →
  `resolved`, with `t2` preserved.
- **resolved but the overlap is dirty**: the conflicting task file also has an
  unsaved edit → decline `protected_written` after the isolated resolution,
  nothing changed, and the worktree list unchanged.
- **unsupported conflict** (a body conflict the driver reports as PARTIAL) →
  decline `unresolved_conflict` naming the file, nothing changed, the temporary
  worktree removed, and no `MERGE_HEAD` anywhere.
- **guarded claim through resolution** (in test_pick_own_expect_status.sh's
  branch-mode variant, or this file through `aitask_pick_own.sh`): the
  supported-conflict fixture with userconfig present → `OWNED:1`, the claim
  commit on top of the published resolved merge.
- **remote rewind** (behind = 0): the other clone force-pushes the upstream back
  to `S~1`, dropping a commit `S` (which created task `t5`) that the local
  branch already has. With a dirty file present → decline
  `boundary_unverified`, route not `none`, nothing changed, nothing pushed.
  Pristine → today's pull, which drops `S` exactly like a plain
  `git pull --rebase` twin.
- **merge fetch race**: an ignored file `P` is present from the start, and at seam
  `post_fetch` the other clone pushes a commit force-adding `P`. The candidate is
  built from the pinned `U`, so `P` is untouched. The CAS publish is refused
  (`remote_moved`), nothing is published or applied, `P` is byte-identical, and
  the racer's commit is not in HEAD. On the next sync that commit is visible,
  and the candidate declines as `ignored_written`.
- **declines** (each asserts the slug on stderr and that HEAD, `git diff`,
  `git diff --cached` and `git status --porcelain` are byte-identical):
  incoming touches the dirty path (ff and merge → `protected_written`); sides
  overlap; multiple merge bases (criss-cross); an ignored file would be written
  (ff and merge → `ignored_written`, reason `ff_ignored`); mid-rebase
  (`rebase_in_progress`, the state left untouched).
- **start binding**, for ff and merge:
  - (a) at the seam **before** the pre-check: `reset --keep H~1` → decline
    `head_moved`, no apply attempted.
  - (b) at `pre_bound_apply`, **inside** the window: `reset --keep H~1` →
    `failed`/`unknown`, naming start and end, never `synced`, protected bytes
    unchanged.
  - (c) a same-SHA **branch switch** at `pre_bound_apply` (`switch -c other`) →
    `failed`/`unknown`, naming the branch; `refs/heads/<b>` is still at H. The
    report states that the other branch was advanced, which cannot be undone.
  - (d) a descendant commit at the seam → decline (`head_moved` or
    `ff_refused`), nothing changed.
- **publish**:
  - A `pre-receive` hook rejects the push → `failed`, `MERGE_PUBLISHED=no`,
    local HEAD still `H` (nothing applied), and the remote unchanged.
  - A local commit at `pre_publish` → the publish still pushes exactly `c`. The
    local apply then declines (`head_moved`: the checkout is no longer at `H`)
    with "published; not applied yet". The remote equals `c`, and the extra local
    commit is not on the remote. `push.default=matching` with a second branch
    pushes nothing else.
  - **Rewind at `pre_publish`**: the other clone force-pushes the remote back to
    an ancestor of `U` that drops a task file → the lease rejects the push →
    the refetch shows a non-descendant tip → `failed`, reason
    `history_unverified`. The remote stays at the rewound commit
    (`rev-parse` on the bare repo), the dropped task file is not republished,
    local HEAD is `H`, and the protected bytes are unchanged.
  - **Advance at `pre_publish`**: the other clone pushes a new commit → lease
    rejects → the refetch proves a normal advance → `remote_moved`, reason
  `local_diverged`, and nothing is published or applied.
  - **Refetch fails after the refusal** (the remote made unreachable at a
    post-refusal seam) → `history_unverified`, nothing published or applied.
- **resolver fails before `MERGE_HEAD`**: set `merge.verifySignatures=true`
  in the fixture, with H unsigned, so the isolated merge exits 128 → `failed`
  (`resolve_failed`, merge_rc=128). No candidate is built, nothing is published
  (the remote is unchanged), nothing is applied (HEAD is `H`, and the local edit
  is present in HEAD's tree), and the temporary checkout is removed. A
  pre-fix control in a throwaway copy without the merge-state proof shows a
  candidate that drops the local edit.
- **result-consistency guard**: a test-only hook makes the resolver commit the
  untouched `U` index after a real conflict (simulating a driver that
  silently does nothing) → `failed` (`resolve_failed`, consistency), and
  nothing published or applied.
- **clean same-file overlap**: local and remote edit different, non-adjacent
  lines of one task file's body, with a dirty `t2` and userconfig present →
  the plain build declines `sides_overlap`, then the isolated merge exits 0, the
  oracle agrees → route `resolved` with no driver call (DR = ∅). Both edits
  are present, the merge is published, and `t2` and userconfig are preserved.
- **mixed candidate**: one task file with a clean overlap plus a second task file
  with a supported frontmatter conflict → `resolved`. The clean file equals the
  oracle's version and the conflicted one equals the driver's result. A
  test-only hook that rewrites the clean file after the driver runs → `failed`
  (consistency).
- **late staged entry** (refresh before the local apply): at seam
  `post_publish` (after the CAS push, before the mutex is re-acquired), stage a
  path from `c`'s write set with content byte-identical to `c`'s version →
  decline `protected_written` with "merge <c12> is published; this checkout has
  not applied it yet". The staged entry is still in `git diff --cached` with the
  same blob, and HEAD is `H`.
- **ordinary pick after a rewind** (unguarded, end-to-end): the remote is
  rewound below the common base, dropping `S`/`t5`, which A has, and A has a
  dirty `t2` → `aitask_pick_own.sh 1` (no `--expect-status`) →
  `STATUS_UNVERIFIED:history_unverified`, exit 1. Nothing is claimed: the lock
  is free, there is no claim commit, the task file and contributor list are
  unchanged, and nothing is pushed (the remote still equals the rewound commit,
  so `t5` is absent). A twin where the rewind happens at `pre_publish` (CAS
  refused, the refetch shows a non-descendant tip) gives the same. A twin
  where the refetch itself fails gives the same. A twin where the remote merely
  **advances** at `pre_publish` → `remote_moved`, and the ordinary claim
  proceeds as today (`OWNED:1`). A pre-fix control in a throwaway copy without
  the stop shows the claim push republishing `t5`.
- **order-sensitive clean merge**: the data repo has `.gitattributes`
  `notes/*.txt merge=union`; both sides append different lines to
  `notes/log.txt`, and a dirty `t2` forces the merge route → the plain build
  declines `sides_overlap`, then the isolated merge exits 0, and the oracle
  (`merge-tree U H` in the temporary checkout) agrees → `resolved`. The file's
  line order equals the oracle's (U's line before H's), and the consistency
  proof passes. A control oracle computed as `merge-tree H U` produces the other
  order. That shows the cell is order-sensitive, and **M-oracle-order** (the
  H U order) turns it red.
- **cleanup scope**: a second linked worktree of the same repository is made
  unavailable (its directory moved aside) with `gc.worktreePruneExpire=now`.
  After a resolution runs, that worktree's `.git/worktrees/<name>`
  registration still exists, and this run's own checkout is gone. A cleanup
  failure (simulated by making the temporary checkout's directory immutable for
  removal) → `failed` (`resolve_cleanup_failed`) with the
  `./ait git worktree remove --force <path>` hint.
- **deleted upstream with an intact tracking ref** → `failed`/`unknown` (git's
  "couldn't find remote ref" line); HEAD, index, worktree and tracking ref
  unchanged. A control shows a no-argument fetch returns 0 on the same fixture.
- **degrade**: a copy without `guarded_merge.sh` → today's `dirty_worktree` on
  the no-incoming shape.

**`tests/test_pick_own_expect_status.sh`.** Add `lib/guarded_merge.sh` to the copy
list. The fixture override wraps `_task_sync_fetch`, failing while the mark
exists, alongside `_task_pull_rebase`, so case 2 still fails under the lock. New
cases:
- **10a**: dirty `t2`, no incoming → `OWNED:1`; `t2` byte-identical, unstaged,
  absent from `git show --name-only HEAD`.
- **10b**: B pushes t1 → `Postponed` while `t2` is dirty →
  `STATUS_CHANGED:Postponed|Ready`, status intact. A control where B touches
  only `aitasks/t3_x.md` → `OWNED:1`, t1 read from the post-ff tree.
- **10c**: fetch fails → `STATUS_UNVERIFIED:`; t1 dirty →
  `STATUS_UNVERIFIED:dirty_worktree` plus a BLOCKING_FILE line for t1; an incoming
  commit touches the dirty `t2` → `STATUS_UNVERIFIED:dirty_worktree`. Each uses
  `assert_refused`.
- **10d**: deleted upstream with an intact tracking ref → `STATUS_UNVERIFIED:unknown`,
  `assert_refused`, HEAD and tracking ref unchanged.
- **10e**: t1 is modified and then marked assume-unchanged (and a skip-worktree
  twin) → `STATUS_UNVERIFIED:dirty_worktree` plus
  `BLOCKING_FILE:1|.M|…|review manually: …flag…`, `assert_refused`; bytes and flag
  are preserved. A control without the flag shows that status itself sees the
  edit.
- **10f**: t1 is clean but flagged skip-worktree (and an assume-unchanged twin) →
  refused with `BLOCKING_FILE:1|..|…`, `assert_refused`, bytes identical,
  `HEAD:<t1>` still Ready, flag unchanged, nothing staged. A pre-fix control in a
  throwaway copy shows `OWNED:1` while `HEAD:<t1>` is still Ready.
- **10g** remote rewind (rewind-only): B pushes a commit `S` creating `t5`, and
  A syncs (A now has `S`). B then force-pushes the remote back to `S~1`.
  Another session's `t2` is dirty in A. The guarded claim of `t5` →
  refused (`STATUS_UNVERIFIED:…`), with `assert_refused` and nothing pushed: the
  remote still equals `S~1`, so `S` is not republished. A pristine twin →
  today's pull drops `S`, and the claim reports `STATUS_CHANGED:missing|Ready`.
  Either way `t5` is not claimed.
- **10h** branch switch after the fetch: A has a second branch `other`, where t1
  is `Postponed`, while t1 is `Ready` on the synced branch. At seam `post_fetch`
  the checkout switches to `other` → `STATUS_UNVERIFIED:unknown`,
  `assert_refused`, t1 unchanged on both branches (`git show
  <branch>:<t1>` byte-identical), and no claim commit on either branch. A second
  variant switches after `task_sync` returns: the fixture override wraps
  `task_sync` to switch right after it returns, and the
  `verify_expected_status` checkout recheck catches it with the same
  assertions.
- **10i** rewind during publication (branch-mode variant through
  `aitask_pick_own.sh` with the guarded claim): diverged-disjoint with a dirty
  `t2`, and at seam `pre_publish` the remote is rewound to an ancestor that drops
  a task file → `STATUS_UNVERIFIED:history_unverified`, exit 1, before any
  claim or push: `assert_refused` (contributor list unchanged, no claim commit,
  lock free), the task file is byte-identical, and the remote still equals the
  rewound commit after the pick exits, so neither the merge nor any claim commit
  republished the dropped file. The same cell runs without `--expect-status`
  (an ordinary pick) with identical expectations.
- **9-series** (9, 9b–9j): add `incoming_touch <tmp> <path>` (B commits to the
  case's blocking path and pushes) to each case, so the refusal premise still
  holds. The BLOCKING_FILE assertions are unchanged.

**`tests/test_task_push.sh`**: Tests 18 and 18b use `advance_remote init.txt`, so
the incoming commit touches the dirty file and the flagship refusal stays a
decline. The stale `TASK_SYNC_UNPULLED (0)` becomes `1`, because the fetch now
runs first; a comment explains why. Every other cell must pass unchanged. Where a
cell's fixture now takes a new route instead of the pull it was written for
(check Test 64 J4/J5 and Tests 6, 7 and 19), make that fixture pristine-diverged,
which is still today's pull. Never weaken an assertion.

**Mutants** (isolated copies through `SRC=`; record per-cell red in the Final
Implementation Notes). Each must turn only the named cells red:
- **M-ff**: the ff route returns "not applicable" → the ff cells.
- **M-merge**: merge rc 0 is treated as a decline → the merge cells.
- **M-rc**: `gm_ff_apply` returns 1 after a successful ff → the ff cell
  (honesty check: `unknown`).
- **M-pristine**: any branch-mode diverged tree goes to today's pull →
  add-then-delete, merge-with-ignored and merge fetch race.
- **M-boundary**: skip the fork-point check → upstream rewrite (dirty variant).
- **M-unbound**: skip `gm_bound_apply`'s pre-check and post-check → start
  binding (a), (b) and (c).
- **M-precheck-only**: drop the post-check → (b) and (c) only.
- **M-branch**: compare SHAs only, not the branch ref → (c) only.
- **M-fetch**: restore the no-argument fetch → the deleted-upstream cells
  (recovery and 10d).
- **M-publish**: restore a bare `push --quiet` → publish exactness and the
  rewind-at-`pre_publish` cell.
- **M-lease**: drop `--force-with-lease` and keep the explicit refspec → the
  rewind-at-`pre_publish` cell only (an advance is still refused by git's own
  non-fast-forward check).
- **M-apply-first**: apply locally before publishing → the rewind-at-publish
  cell (local HEAD ≠ H) and the 10i guarded-claim cell.
- **M-merge-state**: skip the merge-state proof → the fails-before-MERGE_HEAD
  cell.
- **M-consistency**: skip the result-consistency proof → the
  result-consistency cell only.
- **M-prune**: add a repo-wide `worktree prune` to the cleanup → the
  cleanup-scope cell only.
- **M-pick-stop**: the pick does not stop on `history_unverified` → the
  ordinary-pick rewind cells only.
- **M-advance-classify**: treat every CAS refusal as a rewind → only the
  "remote merely advances" twin goes red.
- **M-oracle-order**: the oracle uses `merge-tree H U` → the order-sensitive
  cell only.
- **M-clean-rc**: reject merge rc 0 → the clean same-file overlap cell only.
- **M-oracle**: compare against the U/H sides instead of the merge-tree oracle →
  the mixed-candidate cell.
- **M-stale-protect**: skip the refresh before the local apply → the late
  staged entry cell only.
- **M-target**: drop `_target_matches_head` → 10c target-dirty, 10e and 10f.
- **M-status-only**: replace it with a `git status` emptiness check → 10e and
  10f.
- **M-flag**: skip the flag refusal → 10f.
- **M-resolve**: skip `gm_resolve_isolated`, so an overlap declines → the
  resolution cells (supported conflict, dirty twin, guarded claim through
  resolution).
- **M-resolve-unguarded**: apply `GM_RESOLVED` with a bare `gm_ff_apply` instead
  of `gm_apply_commit` → "resolved but the overlap is dirty" only (git's own
  refusal may still save the bytes, so the expected red is the slug and route
  assertion; this is recorded either way).
- **M-rewind**: run the boundary check only for diverged (behind > 0) → the
  rewind cells (recovery and 10g dirty variant).
- **M-none-recheck**: drop the `none`-route branch recheck → 10h first variant
  only.
- **M-claim-recheck**: drop `verify_expected_status`'s checkout recheck → 10h
  second variant only.

## Verification

- `bash tests/test_task_sync_recovery.sh`, `bash tests/test_task_push.sh`,
  `bash tests/test_pick_own_expect_status.sh`,
  `bash tests/test_sync_guarded_merge.sh`.
- Regression list, compared against the baseline: `test_sync.sh
  test_sync_rebase_gate.sh test_sync_deferral_and_quarantine.sh
  test_sync_autostash_ignored.sh test_sync_branch_mode_automerge.sh
  test_sync_failopen_probes.sh test_sync_fetch_exclusion.sh
  test_sync_protect_paths.sh test_sync_auto_commit_scoping.sh
  test_pick_own_scoped_commit.sh test_lock_*.sh test_crash_recovery_pid_anchor.sh
  test_remote_drift_check.sh test_premise_check_workflow.sh
  test_ait_git_gateway_pull.sh test_task_git.sh test_task_data_writer_guard.sh
  test_no_raw_tmux.sh`.
- `shellcheck` on `aitask_sync.sh`, `aitask_pick_own.sh`, `lib/task_utils.sh` and
  `lib/guarded_merge.sh`.
- `cd website && python3 check_links.py --build`.
- Live: `./.aitask-scripts/aitask_pick_own.sh --sync` on this checkout, with other
  sessions' dirty files present → `SYNCED` when nothing collides.

## Step 9 (Post-Implementation)

Commit the code by path only (`enhancement: … (t1956)`), then archive through
Step 9. At archival, close t2008 as covered if it still exists. Hand off out of
scope at Step 8b/8e:
- An unguarded claim still prints `OWNED` after a failed best-effort commit.
  This becomes a follow-up task, or a note to an existing owner.
- Suggest adopting the start binding and fork-point boundary in `ait sync`'s own
  guarded merge (follow-up).
- **High-priority follow-up:** `ait sync`'s `do_push` (and with it the board's
  background sync) republishes rewound content on its own. It should detect a
  rewind (the same fork-point boundary) before pushing.
- The task-workflow and pickrem skill text changes (Claude versions): suggest
  port tasks for the Codex/OpenCode trees that are not rendered from these
  templates.

## Risk

### Code-health risk: medium
- Moving the guarded merge could change a sync token, message or seam that the
  syncer TUI or tests pin. · severity: low (residual — addressed by inline
  post-phase sync_token_inventory_parity and the pre-phase baseline) · →
  mitigation: inline post-phase sync_token_inventory_parity
- `task_sync` runs on every pick. Full-framework fixtures now take the
  fetch-first route, and indirect legacy-mode tests (lock, crash-recovery, premise
  and drift suites) can change outcome. · severity: medium (residual — every
  changed assertion is attributed against the baseline) · → mitigation: inline
  pre-phase baseline_regression_sweep
- In-flight tasks (e.g. t2287) may edit `aitask_pick_own.sh` or `task_utils.sh`.
  The Parallel-Admission Preflight at the checkpoint covers this. · severity:
  low · → mitigation: none

### Goal-achievement risk: medium
- t1727 auto-merge now resolves once at the tip, as a merge in an isolated
  checkout, where today's rebase resolves commit by commit. For a supported
  frontmatter conflict the driver sees the same orientation and three versions,
  but a multi-commit replay could reach a different (still supported) result.
  An unsupported case declines (`unresolved_conflict`) rather than guessing.
  · severity: medium (residual — spike (g) compares the result with today's on
  the reference fixture and stops on an asymmetry; the requested cell pins the
  ordinary userconfig-present case) · → mitigation: none
- The isolated checkout adds a linked worktree to the shared repository for the
  duration of a resolution. A crash could leave an admin entry that later
  `worktree add`s would trip over. · severity: low (subshell EXIT trap plus
  `worktree prune`; spike (h); the cells assert the worktree list is unchanged) ·
  → mitigation: none
- The freshness, binding and boundary rules rest on git behaviour that is
  assumed until shown. · severity: low (residual — the step 2 spike proves each
  one before any task_sync code is written, and stops for a re-plan otherwise) ·
  → mitigation: none
- In legacy mode, the ff now advances the user's code branch while they have
  disjoint uncommitted edits. This is the user's choice, git refuses any
  overwrite, and the docs state it. · severity: low · → mitigation: none

### Planned mitigations
- timing: pre-phase | name: baseline_regression_sweep | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: indirect-test outcome changes + extraction regressions | desc: per-file pre-change baseline of the regression list, diffed per assertion after implementation
- timing: post-phase | name: sync_token_inventory_parity | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: extraction changing a pinned sync token/message/seam | desc: static HEAD-vs-tree inventory diff of sync tokens, slugs, seams and message heads

## Final Implementation Notes

- **Actual work done:** New `.aitask-scripts/lib/guarded_merge.sh` (the guarded
  merge machinery moved out of `aitask_sync.sh`, plus `gm_ff_check`,
  `gm_ff_apply`, `gm_bound_apply`, `gm_boundary_check`, `gm_merge_build`,
  `gm_apply_check`, `gm_publish_cas`, `gm_resolve_isolated`). `aitask_sync.sh`
  sources it; `_converge_by_guarded_merge`, `_pull_ff_ignored_check` and the
  behind-only fast-forward are thin wrappers with unchanged tokens/messages.
  `lib/task_utils.sh::task_sync` gained the recovery pre-step
  (`_task_sync_recover` + helpers, new `TASK_SYNC_ROUTE/DECLINED/
  MERGE_PUBLISHED/BRANCH_REF/HEAD`, reason `history_unverified` + hint,
  `_task_sync_emit_warning` dedupe over every message). `aitask_pick_own.sh`:
  `history_unverified` stop before the lock, checkout recheck and
  `_target_matches_head` in `verify_expected_status`, forced
  `_report_blocking_files` record. Skill text: task-workflow Step 4 and
  pickrem (+ goldens, pickrem headless renders). Docs: parallel-development,
  sync.
- **Deviations from plan:** (1) Seam names: the isolated resolver's seam is
  `pre_resolved_check` (before the consistency proof, editing `tree` directly)
  instead of `pre_resolved_apply`; no `AIT_GM_TEST_TREE`. (2) The
  "result-consistency" cell uses a fixture with a local-only edit outside the
  conflicted file: replacing the candidate with U's tree is indistinguishable
  from a legitimate "upstream wins" resolution when the only local change is in
  the conflicted file itself, so the proof (correctly) cannot reject that case.
  (3) The driver keeps the LOCAL `boardcol` (today's pull + auto-merge does the
  same, test_sync_branch_mode_automerge.sh:227); the resolve cells assert that,
  plus a twin cell proving the isolated resolution is byte-identical to today's
  pull + auto-merge (spike (g)). (4) The "cleanup failure" cell (immutable temp
  dir) was not built: it needs chattr/root; the code path warns and returns
  rc 2. (5) `unknown` stays silent at 0/0 (existing policy, pinned by Test 64
  J4 control); `_task_sync_moved` therefore warns directly. (6) Test 64 J4 and
  its control declare the recovery not applicable via a function stub, so they
  keep pinning today's pull path (their fixture is behind-only and would now
  fast-forward).
- **Issues encountered:** `declare -A` in a lib sourced from inside a function
  (the lazy loader) creates locals. A first fix used `declare -gA`, which the
  post-review round replaced (Bash 4.0 floor, below): the sets are now plain
  indexed globals plus a function-local `-A` for membership. `$( )` strips NULs — the resolver's oracle and conflict
  scan go through files. `shellcheck -x` reports info-level SC2031 at sync's
  `_AIT_DATA_WORKTREE` readers because the resolver subshell re-points it;
  the project lint (`shellcheck .aitask-scripts/aitask_*.sh`) is unaffected.
- **Spike transcript (step 2):** scratchpad `spike/spike.sh`; all probes as
  designed: (a) no-arg fetch rc 0 / explicit-source fetch rc 128 "couldn't find
  remote ref", tracking ref unchanged; (b)(c) explicit fetch tracks advance and
  forced rewind; (d) ORIG_HEAD == start on a clean ff, != H after an ancestor
  reset, same-SHA switch advances `other` and leaves main at H; (e) fork-point
  == merge-base without rewrite, != after rewrite and after a rewind (behind 0,
  ahead 2); pull --rebase drops the rewound S, `rebase U` keeps it; (f) merge
  write set excludes the ignored path, `rebase U` deletes it (rc 0); (i) lease
  rejects after a rewind, accepts at U and updates the tracking ref; (j)
  verifySignatures: rc 128, no MERGE_HEAD, empty conflict list; (k)
  merge-tree U H rc 0 for different lines, rc 1 + name for a conflict, isolated
  merge agrees; (h) remove --force keeps an unrelated unavailable worktree's
  admin entry; (l) staged identical content is cleared by a successful ff;
  union order U-then-H = isolated merge.
- **Live check:** `./.aitask-scripts/aitask_pick_own.sh --sync` on this
  checkout with 4 other sessions' dirty task-data files → `SYNCED`.
- **Sync token parity (post-phase):** HEAD vs tree inventory of batch_out
  tokens, `_gm_refuse` slugs, `_sync_test_seam` points and message heads: no
  token, slug, seam or message removed or renamed. Differences are only moved
  text behind an identically-rendering variable ("HEAD is …" now in
  GM_ERROR_DETAIL; `${c}` → `${GM_MERGED}`; the refusal line in
  `_gm_report_refusal` with default prefix `sync`; `ERROR:guarded_merge_failed|
  unverified` now `ERROR:${GM_ERROR}` with exactly those two values) and the
  task_sync-only additions (slugs head_moved, boundary_unverified,
  unresolved_conflict, resolver_unavailable, remote_moved; seams
  pre_bound_apply, pre_resolved_check; the cleanup warning).
- **Mutants** (each an isolated copy through `SRC=`, scratchpad
  `mutants/mutate.py` + `run_mutants.sh`; red cells by label):
  M-ff → ff, ff/ignored, ff/touches-dirty, bind/ff-*; M-merge → merge-route
  cells only (merge, merge+uc, add-then-delete, publish/*, late-staged, race,
  bind/merge-window, 10i); M-rc → ff/merge success cells (honesty check
  reports `unknown`); M-pristine → every non-pristine diverged cell; M-boundary
  → rewrite/dirty, rewind, rewind/ordinary; M-unbound (pre-check off) →
  bind/ff-before, bind/ff-descendant, publish/exact; M-precheck-only (post-check
  off) → bind/ff-window, bind/ff-switch, bind/merge-window; M-branch (branch
  half of the pre-check off) → bind/ff-switch-before only; M-fetch →
  deleted-upstream only; M-publish → publish/merge/resolve cells; M-lease →
  publish/rewind, 10i only; M-merge-state → verifysig only; M-consistency →
  consistency only; M-prune → cleanup-scope only; M-advance-classify →
  publish/advance only; M-stale-protect → late-staged only; M-oracle-order →
  union only; M-clean-rc → clean-overlap, union; M-pick-stop → 10i,
  rewind/ordinary, 10g/dirty ordinary; M-target → 10c/target, 10e, 10f;
  M-status-only → 10e, 10f; M-flag → 10f only; M-claim-recheck → 10h/after_sync
  only. Survivors resolved: M-none-recheck survived because the `none`-route
  recheck was redundant (the post-pin recheck already covers it, nothing runs
  between) — the duplicate was removed. The branch half of gm_bound_apply's
  POST-check is likewise covered by its commit half (a ff on another branch
  leaves B ≠ T); it is kept as cheap defence, and the branch half of the
  PRE-check is the load-bearing one (new cell bind/ff-switch-before).
- **Regression sweep:** baseline (unmodified tree, throwaway worktree
  aiwork/t1956_baseline) vs after: every file green both times. Count changes
  all attributed: test_sync_guarded_merge 147→157 (+10: five new UNREACHABLE
  slugs × two scan assertions); test_task_push 532→533 (+1: the guard-name
  assertion in Test 18); test_pick_own_expect_status 185→302 (new cases 10a–10h
  and the 9-series guard line); test_task_sync_recovery new (254).
  test_skill_render_aitask_pickrem's Test 6 compares fresh renders to HEAD, so it
  passes only once the regenerated renders are committed with the template.
  After the review rounds below: test_task_sync_recovery 323, every other file
  unchanged and green (second sweep identical to the first).
- **Post-review change requests (Step 8, two rounds, every finding confirmed by
  a mutant that restores the old code and turns exactly its new cells red):**
  1. *Push retry bypassed the guards.* `commit_and_push` → `task_push` retried
     through the unguarded `_task_pull_rebase` after task_sync had refused the
     same update (an incoming force-added `userconfig.yaml` was overwritten and
     republished). task_sync now sets `TASK_SYNC_GUARD_INCOMPLETE` on EVERY rc-2
     outcome of the guarded recovery, declines and errors alike (round 2: a
     fatal isolated resolution and a hook-refused publish left
     `TASK_SYNC_DECLINED` empty, so a guard keyed on it still retried — the
     retry overwrote `userconfig.yaml` / replayed an add-then-delete that deleted
     the ignored file). task_push then pushes once, never retries through a pull,
     and names the outcome. Cells: uc-pick, verifysig-pick, hook-pick (whole
     ordinary pick, ignored file byte- and inode-identical). Mutants R-retry,
     R-declined-only.
  2. *Guarded claim committed a stale path.* `main()` resolved `task_file`
     before the under-lock sync; a rename in between left the claim uncommitted
     while `OWNED` printed. `verify_expected_status` now exports
     `_VERIFIED_TASK_FILE`; the write, the scoped commit and the reclaim inputs
     use it. Cell: rename (HEAD's renamed file committed as Implementing).
     Mutant R-verified-path.
  3. *Bash 4.0 floor.* `declare -gA` (4.2) and `local -n` (4.3) removed; every
     new empty-array expansion guarded (pre-4.4 `set -u`). Verified in a real
     bash 4.0.44 container (podman `bash:4.0` + git/python3): recovery 323,
     pick_own 302, task_push 533, guarded_merge 157; control: `declare -gA` /
     `local -n` are "invalid option" there.
  4. *push.followTags.* `gm_publish_cas` now passes `--no-follow-tags
     --no-recurse-submodules` (aitask_web_merge.sh's single-ref exclusions).
     publish/exact gained an annotated-tag control. Mutant R-followtags.
  5. *`--` sentinel.* `_gm_protected_collision` took `<written…> -- <protected…>`;
     a tracked path named `--` split the lists wrongly. It now reads the written
     set from `GM_WRITTEN` and takes only the protected paths. Cell: dashdash
     (staged blob and HEAD survive). Mutant R-dashdash.
  6. *Failed recheck fixture.* refetch-fail/{guarded,ordinary}: the lease
     refuses the publish (remote advanced) and the refetch fails (fetch url cut,
     pushurl kept) → `history_unverified`, no claim, lock free, nothing applied.
     Mutant R-refetch.
- **Key decisions:** (a) The isolated resolver works in the rebase orientation
  (checkout U, merge H), so the existing driver's `--rebase` semantics apply
  unchanged and its result matches today's pull + auto-merge byte for byte
  (twin cell). (b) The merge is published (CAS lease on the pinned U) BEFORE it
  is applied locally, so no local state ever holds a candidate the remote
  refused; after a refusal only a refetch proving a normal advance lets the pick
  continue. (c) No persistent push block (user decision): the pick stops on
  `history_unverified`; manual pushes and `ait sync`'s own push stay out of
  scope (follow-up). (d) The no-retry rule is carried in-process only
  (`TASK_SYNC_GUARD_INCOMPLETE`, reset per sync); a later `./ait git push` in a
  separate process keeps today's retry (t1984's exposure).
- **Documentation review:** `website/content/docs/commands/sync.md` —
  level=ok prose=ok reader=not-run(not-beginner) claims=ok;
  `website/content/docs/workflows/parallel-development.md` — level=ok prose=ok
  reader=not-run(not-beginner) claims=ok. Review edits: the pick-time pull facts
  moved into sync.md's "Task-data pull before task selection" section (their
  owner) instead of the auto-commit section; a "routes"/"ways" term clash fixed;
  the rewind claim corrected (branch mode stops for any non-pristine checkout,
  userconfig.yaml included; a pristine or legacy checkout falls back to
  `git pull --rebase`); "unsaved" → "uncommitted"; parallel-development keeps one
  bullet plus a link. Claims re-checked after each review round's code change.
  Unresolved findings: none.
- **Upstream defects identified:**
  - `.aitask-scripts/lib/task_utils.sh:2069 — task_push's retry runs the unguarded _task_pull_rebase in every process that did not run the guarded recovery (e.g. a later ./ait git push), which can overwrite an ignored file or replay an add-then-delete over it (t1984's write-time exposure)`
  - `.aitask-scripts/aitask_sync.sh — do_push republishes commits a rewound/rewritten remote dropped (no fork-point boundary check before pushing); the board's background sync inherits it`
  - `.aitask-scripts/aitask_pick_own.sh:commit_and_push — an unguarded claim prints OWNED after a failed best-effort claim commit`
