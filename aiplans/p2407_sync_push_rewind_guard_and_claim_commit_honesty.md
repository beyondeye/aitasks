---
Task: t2407_sync_push_rewind_guard_and_claim_commit_honesty.md
Base branch: main
Output branch: main
---

# t2407 — sync rewind guard + honest claim commit (focused fix)

## Context

t1956 added the fork-point history check `gm_boundary_check`
(`lib/guarded_merge.sh:519`) to the pick-time sync. Two upstream defects are
left:

1. **`ait sync` republishes commits a rewound or rewritten remote dropped.**
   `aitask_sync.sh` checks no history before it rebases, merges or pushes:
   - after a pure rewind, `push origin` fast-forwards the remote straight back;
   - the guarded merge treats `merge-base(H,U)..H` as local, which resurrects
     the dropped commits;
   - `pull --rebase` fetches again by itself and, without a fork-point, replays
     the dropped patch;
   - a push that re-reads `@{u}` publishes over a rewind that lands after the
     check.

   `main` also counts `local_ahead` before the fetch and `remote_ahead` after
   it, so "local-only" is judged on stale data. The board and syncer
   background syncs run the same script.
2. **A failed claim commit still prints `OWNED:`** (`aitask_pick_own.sh:937`).
   The skills then continue as if the claim had been committed.

**Scope.** These behaviours only. The remote-tracking reflog is the only
record of past upstream commits. Durable history that survives reflog expiry
is **separate work**: it becomes a follow-up task (§7), as does the matching
pick-time hole in `task_sync`.

## Implementation

### Pre-phase (risk mitigations)

1. [characterize_sync_rebase_route] Before editing, run
   `test_sync_branch_mode_automerge.sh`, `test_sync_rebase_gate.sh`,
   `test_sync_failopen_probes.sh` and `test_sync.sh` against the unchanged
   script, and note which cells produce `CONFLICT:<files>`, `AUTOMERGED` and
   `ERROR:pull_rebase_failed`. If the batch `CONFLICT:` outcome (with the
   worktree verified clean afterwards) has no cell, add one to the new test
   file and see it pass on the unchanged script. Rerun the same set after §2.
   Tokens and post-states must be unchanged.

### 1. `aitask_sync.sh`: check history after each fetch

- **`_sync_pin_pair`** (next to `count_local_ahead`, around line 1792): resolve
  `SYNC_H` (HEAD), `SYNC_U` (`@{u}^{commit}`), `SYNC_TREF`
  (`rev-parse --symbolic-full-name @{u}`) and **`SYNC_MREF`** (the destination,
  `branch.<b>.merge`) once. These are the checked inputs, and the push uses
  `SYNC_MREF` from here; it never reads the config again. Then set `SYNC_LOCAL` and
  `SYNC_REMOTE` from `rev-list --left-right --count SYNC_H...SYNC_U`. With no
  upstream, both are 0 (today's `NOTHING`).
  - **The upstream must be on `origin`.** Sync fetches and pushes `origin`
    only, so the history it checks must be origin's. When `SYNC_LOCAL > 0`
    (there is something to check and push), require:
    - `branch.<b>.remote == origin`;
    - `SYNC_TREF == refs/remotes/origin/<short of branch.<b>.merge>`.

    Otherwise print `batch_out "ERROR:upstream_not_origin"`, with stderr
    naming the configured upstream and the fix (`./ait git branch -u
    origin/<branch>`), and exit 1 (the retry path returns 1). This happens
    before any check, converge or push, so the remote is untouched. A
    behind-only run (`SYNC_LOCAL == 0`) keeps today's behaviour.
- **`_history_gate`**: clear when `SYNC_LOCAL == 0`. Otherwise refuse when
  either of these holds:
  1. **The evidence is missing:** the tracking ref has no reflog, or it has
     none of its own entries (`git reflog exists "$SYNC_TREF"`, then
     `git reflog show --format=%H "$SYNC_TREF"` is non-empty). This is checked
     **explicitly**, because with no reflog entries `--fork-point` falls back
     to the current tip. After a rewind that tip is the rewound upstream, so it
     yields a plausible fork point that equals the merge base. A fresh clone
     (clone writes remote-tracking refs without a reflog) and a deleted or
     fully expired reflog land here.
  2. **A rewind is detected:** `gm_boundary_check "$SYNC_TREF" "$SYNC_H" "$SYNC_U"`
     refuses (the existing t1956 check).

  On refusal:
  - stdout:
    `batch_out "DEFERRED:history_unverified:${SYNC_LOCAL} local commit(s) not verified as local"`;
  - stderr (also shown in batch mode), the reason, then:
    `Nothing was pushed. Review ./ait git log @{u}..HEAD, then drop those commits or re-push them deliberately with ./ait git push.`
  - return 1.
- **`main`:** remove the pre-fetch `local_ahead` count (Step 4). Right after
  `do_fetch`, call `_sync_pin_pair` and take both counts from it. After the
  publication-quarantine exit and **before** the guarded-merge block and
  Step 7: `_history_gate || exit 0`.
- **`do_push` retry:** after the refetch, `_sync_pin_pair` replaces the two
  separate counts. Then **always** run the origin check and `_history_gate`
  on the retry's inputs before any converge. The check is never skipped
  because the commit IDs and ref names match the first check: those values do
  not capture what the tracking reflog recorded in between (for example, the
  remote advancing through X and returning to A before the retry fetch) (`|| return 2`;
  `main` maps rc 2 to "deferred, exit 0").
- **Documented limitation** (in a comment above `_history_gate`, the help text
  and the docs): the check sees only what the tracking reflog still holds.
  gc expires unreachable reflog entries sooner than reachable ones, so
  **selective expiry can erase the evidence of an older rewind** while newer
  entries remain. Sync then cannot detect it. Durable history is separate work
  (§7).

### 2. `aitask_sync.sh`: converge and push from the checked upstream

- **Fast-forward route:** `_pull_pin` takes `PULL_H`/`PULL_U` from
  `SYNC_H`/`SYNC_U` instead of reading them again. Otherwise unchanged.
- **Rebase route:** in `do_pull_rebase`, replace
  `pull --rebase --no-autostash --quiet` with
  `rebase --no-fork-point --no-autostash --quiet "$SYNC_U"`. That means no
  second fetch, and the replay set is exactly `SYNC_U..SYNC_H`, the checked
  commits, because of two checks:
  - **Before the rebase:** `rev-parse HEAD == SYNC_H`. If not, print
    `batch_out "ERROR:head_moved"` (stderr: "the branch moved after the history
    check; nothing was rebased or pushed — re-run sync") and return 1. Nothing
    changed.
  - **After the rebase**, including after automerge or interactive resolution,
    and before `SYNC_PUB` is taken: `ORIG_HEAD == SYNC_H` (git records the
    commit the rebase really started from) and
    `merge-base --is-ancestor SYNC_U HEAD`. On mismatch, print
    `batch_out "ERROR:rebase_unbound"` (stderr names both commits; what git did
    is not undone) and return 1. Nothing is pushed. The conflict
  detection, `ait_automerge_rebase_loop`, the interactive resolver and every
  abort/verify branch stay as they are: they operate on the rebase state,
  which is the same either way. Only user-facing "Pull --rebase" wording
  changes, where it names the command.
- **Guarded merge:** `_converge_by_guarded_merge` passes `"$SYNC_H" "$SYNC_U"`
  instead of `HEAD '@{u}'`.
- **The checked candidate.** Every route records the exact commit it means to
  publish, `SYNC_PUB`:
  - with no converge, `SYNC_PUB = SYNC_H`, the commit the gate checked;
  - after the rebase or the guarded merge, `SYNC_PUB` is the commit that
    converge produced, read once when it returns (the rebase's new HEAD, or
    `GM_MERGED`).

  The push never re-reads HEAD.
- **`_push_bound <pub> <u> <mref>`** replaces both `_git_with_timeout push origin`
  calls (lines 2064 and 2171):
  1. **Check the exact candidate.** Unless `<pub>` is the `SYNC_H` the gate
     already checked against `<u>`, run the history check (both rules from
     §1) on the pair `(<pub>, <u>)`. On refusal it defers exactly like the
     gate and sends nothing. Then require `merge-base --is-ancestor <u> <pub>`;
     if that fails, nothing is sent and the call returns non-zero, taking the
     same route a rejected push takes today.

     A HEAD that moved after the check is therefore never published: the push
     sends `<pub>`, not HEAD, and any converge result is checked itself before
     it is sent.
  2. Run
     `push --no-follow-tags --no-recurse-submodules --force-with-lease=<mref>:<u> origin <pub>:<mref>`,
     with `<mref>` the pinned `SYNC_MREF` of the attempt's checked inputs,
     passed in as an argument. The signature becomes
     `_push_bound <pub> <u> <mref>`.
     - `--no-follow-tags` is there because a push is not atomic across refs:
       a followed tag could publish while the branch lease fails.
     - It runs through `_git_with_timeout`, with both streams captured,
       `out="$(… 2>&1)"`. So **nothing from git reaches stdout** and the batch
       status line stays first. On failure, `out` goes to stderr.
  3. **Return codes.**
     - **3** = the candidate check refused. `DEFERRED:history_unverified` has
       already been printed and nothing was sent. `do_push` maps rc 3 on
       **either** attempt straight to its existing deferral return (`return 2`).
       It never retries and never prints `ERROR:push_failed`, so there is
       exactly one batch status line and the exit is 0.
     - Otherwise the git exit is mapped as today: 124 means `NO_NETWORK`; other
       failures on the first push take the retry path; on the retry push they
       mean `ERROR:push_failed`.

  The first push sends `SYNC_PUB` leased to the checked `SYNC_U`. The retry
  push sends the retry route's `SYNC_PUB`, leased to the retry pair's `SYNC_U`,
  which the gate always checks again after the retry fetch. A rewind or advance between the check and the push fails the lease
  and takes the retry path.

Update the header protocol comment (lines 13-31), `show_help` (150-170) and the
`do_pull_rebase` / `do_push` headers to match.

### 3. `lib/sync_action_runner.py`

Add `"history_unverified"` to `DEFERRED_REASONS` and fix the "Deliberately
four" note. The existing token-contract test goes red until this is done.

### 4. `aitask_pick_own.sh`: honest claim commit

- `commit_and_push`: rc 1 from the claim's `_commit_scoped` sets
  `CLAIM_COMMIT_FAILED=true` (initialise it to `false`; keep the warning).
- `main`: print `CLAIM_UNCOMMITTED:$TASK_ID` right before `OWNED:$TASK_ID`.
- The contributor-email commit is unchanged. Add the line to `show_help`.

### 5. Skills (the Claude source first, then rerender)

- `.claude/skills/task-workflow/SKILL.md`, Step 4: add one **"Uncommitted
  claim"** rule covering every `aitask_pick_own.sh` output that carries
  `OWNED:`. That includes the plain claim, the `--force` re-runs, the
  `LOCK_ERROR` / `STATUS_UNVERIFIED` retries, the `LOCK_REQUIRED` re-run, and
  outputs that also carry a reclaim signal.
  - When `CLAIM_UNCOMMITTED:<id>` is present, the claim commit failed. The
    status is written locally but not committed; say nothing about the lock.
  - Warn: "claim not committed — other checkouts won't see t\<N\> as
    Implementing until the task file is committed (e.g.
    `./.aitask-scripts/aitask_task_commit.sh -m "ait: Start work on t<N>: set status to Implementing" <task_file>`)".
  - Then **continue exactly as for `OWNED:`**. The local claim stands.
- Same file, Step 7's ownership guard: apply the rule at both
  `aitask_pick_own.sh` calls. Also replace the stale sentence in the
  `history_unverified` question: `./ait sync` now defers on the same condition
  rather than republishing.
- `.claude/skills/aitask-pickrem/SKILL.md.j2`: the same rule at Step 5's claim,
  its `--force` re-run, and the Step 7 guard (a headless warning, then
  continue).
- `./.aitask-scripts/aitask_skill_verify.sh`, then regenerate the goldens and
  the committed per-agent renders (`*-remote-`, `*-remote-codex-`) per
  `aidocs/framework/skill_authoring_conventions.md`, and review the diff.

### 6. Docs

In `website/content/docs/commands/sync.md`, add `history_unverified` to the
DEFERRED reasons:
- when it fires: a detected rewind or rewrite, or missing tracking history
  (for example a fresh clone with unpushed commits);
- how to resolve it;
- the selective-expiry limitation.

Write it in the present tense only. Then run
`cd website && python3 check_links.py --build`.

### Post-phase (risk mitigations)

1. [boundary_reflog_gap_cell] A quiet branch: the tracking ref has not moved,
   its reflog is fully expired, and a local commit L is made. Assert:
   - the missing-evidence deferral and its hint;
   - then `./ait git push` and sync → no deferral.

   This pins the cost of the explicit missing-evidence rule and its way out.

### 7. Follow-ups (created at Step 8b/8e, not implemented here)

- **Durable upstream history across reflog expiry.** This is separate work, at
  the user's direction: a record that survives selective expiry, so that an
  older rewind stays detectable.
- **The pick-time `task_sync` hole** (`lib/task_utils.sh:1606-1611`): its
  clean-tree fallback to `pull --rebase` can replay a dropped patch when no
  fork-point exists, and `gm_boundary_check` is fooled by a missing reflog
  there too. Adopt the explicit missing-evidence rule and the checked-upstream
  rebase.

### 8. Step 9 (Post-Implementation)

Commit the code (`bug: … (t2407)`) and the task/plan data separately, then
archive through Step 9 of the task workflow.

## Verification

New file `tests/test_sync_history_boundary.sh` (`tests/lib/sync_fixture.sh`,
plus the `pc2` / `pc2_force` / `local_commit` / `run_sync_with_seam` helpers).
Fixture preconditions are asserted, and stdout's first line is parsed through
`sync_action_runner.parse_sync_output`.

| behaviour | cell | expect |
|---|---|---|
| detected rewind | pure rewind (remote X → X^; local at X), with and without a new local L | `DEFERRED:history_unverified`, exit 0; HEAD and the remote unchanged; X not on the remote |
| detected rewrite | remote rewritten (X dropped, Y added) + local L | deferral; no rebase or merge (HEAD unchanged) |
| missing reflog | pure rewind with the tracking reflog **deleted**; again with it **expired** to empty; and a fresh `git clone` checkout with a local commit | deferral each time, with the missing-evidence reason; the remote unchanged |
| rewind between check and push | the `pre_push` seam force-resets the remote to X^ **and fetches it from another process** | the lease (bound to the checked upstream) rejects; the retry re-checks and defers; the remote stays X^ |
| HEAD moved between check and push | legitimate local L passes the gate; the `pre_push` seam then moves the branch to a known dropped commit X (the remote is rewound to X^, so X descends from it) | the push sends the checked `L`, never X: X is not on the remote. With no converge, the remote holds L. A variant where the move happens before the retry's re-pin is re-checked and deferred |
| HEAD moved before the rebase | diverged case; the `pre_pull` seam moves the branch to a dropped commit X after the gate passed on L | `ERROR:head_moved`; no rebase (HEAD = X, no copy of X onto the checked upstream), and the remote unchanged |
| rebase start mismatch | the rebase runs from a start other than `SYNC_H` (seam inside `do_pull_rebase` between the pre-check and the rebase moves HEAD) | `ERROR:rebase_unbound`; no push, and the remote unchanged |
| destination re-pointed | after the check, the `pre_push` seam changes `branch.<b>.merge` to another origin branch at the same commit, which also has a dropped commit | the push goes to the pinned `SYNC_MREF` only; the other origin branch is unchanged |
| candidate refusal routing | diverged case (so `SYNC_PUB` is the rebase result, not `SYNC_H`). A `pre_push_bound` seam (inside `_push_bound`, before the candidate check) deletes the tracking reflog on the **first** attempt; in a variant, a counter file makes it act on the **retry** attempt, after pc2 forces a lease rejection first | candidate check refuses: exactly **one** stdout status line (`DEFERRED:history_unverified:…`), exit 0, no `ERROR:push_failed`, and the remote unchanged by this run |
| same inputs, changed history (retry) | the first check passes at local X, remote A. The `pre_push` seam advances the remote through X: X is pushed, pc2 adds a descendant, and the data worktree fetches, so the reflog records X on the remote. The first push (leased to A) is rejected. A new marker-gated seam `pre_retry_fetch` (in `do_push`, before the refetch) force-resets the remote to A. The retry fetch sees the same `SYNC_H`/`SYNC_U`/refs as the first check, but the reflog now holds X | the retry gate refuses: `DEFERRED:history_unverified`, exactly one status line, exit 0; the remote stays A and X is not republished |
| non-origin upstream | data branch upstream set to `other/aitask-data` (a second remote at A); origin rewound to A, with X dropped; local holds X | `ERROR:upstream_not_origin`, exit 1; origin and `other` unchanged; X not republished |
| ordinary sync | ahead → `PUSHED`; diverged → `SYNCED` (L rebased onto the checked upstream, both on the remote); behind → `PULLED`; normal race (`pre_push` seam: pc2 pushes) → `PUSHED`, both commits on the remote | no stdout line from git; the parser status matches |
| conflict handling | a conflicting diverged edit → `CONFLICT:<file>`, worktree clean, no `rebase-merge` left behind; an auto-resolvable one → `AUTOMERGED` | unchanged from today (pre-phase baseline) |
| failed claim commit | `tests/test_pick_own_scoped_commit.sh`: a `commit-msg` hook that rejects only `Start work on t` | `CLAIM_UNCOMMITTED:1` before `OWNED:1`; the task file modified, not committed; control without the hook prints no such line |

**Pre-fix control:** the rewind, rewrite, missing-reflog, check-to-push,
HEAD-moved, HEAD-before-rebase, destination and non-origin cells must go red against the pre-change `aitask_sync.sh` (a
scratch copy via `git show HEAD:`).

**Regression:**
- `test_sync.sh`, `test_sync_guarded_merge.sh`, `test_sync_rebase_gate.sh`,
  `test_sync_deferral_and_quarantine.sh`, `test_sync_fetch_exclusion.sh`,
  `test_sync_branch_mode_automerge.sh`, `test_sync_failopen_probes.sh`;
- `test_task_sync_recovery.sh`, `test_pick_own_scoped_commit.sh`,
  `test_pick_own_expect_status.sh`, `test_lock_reclaim.sh`;
- `tests/run_all_python_tests.sh --test-dir tests`, with the verdict read
  from the last line;
- `tests/test_skill_render_*.sh` and `aitask_skill_verify.sh`;
- `shellcheck` on the two scripts, and `check_links.py --build`.

## Risk

### Code-health risk: medium
- The rebase invocation changes from `pull --rebase` to `rebase <checked U>` on
  the background-sync hot path, and the conflict and automerge branches ride
  on it · severity: medium (residual: pinned before and after by inline
  pre-phase characterize_sync_rebase_route) · → mitigation: inline pre-phase characterize_sync_rebase_route
- The explicit missing-evidence rule defers a fresh clone, or a quiet branch
  with a fully expired tracking reflog, whenever it has unpushed commits.
  Each needs one explicit `./ait git push` · severity: low (residual: pinned
  by inline post-phase boundary_reflog_gap_cell) · → mitigation: inline post-phase boundary_reflog_gap_cell
- The claim stdout grammar gains a line that is parsed in three agent trees ·
  severity: low · → mitigation: none (render/golden verification)

### Goal-achievement risk: medium
- Selective reflog expiry can erase the evidence of an older rewind. That is
  documented, and closing it is separate work (§7) · severity: medium ·
  → mitigation: none (follow-up, at the user's direction)
- The pick-time `task_sync` keeps the same class of hole until its follow-up
  lands · severity: medium · → mitigation: none (follow-up §7)

### Planned mitigations
- timing: pre-phase | name: characterize_sync_rebase_route | type: test | priority: high | effort: low | inline_risk: low | added_complexity: low | addresses: code-health risk of swapping pull --rebase for a rebase onto the checked upstream | desc: Pin the CONFLICT / AUTOMERGED / pull_rebase_failed outcomes against the unchanged script, fill a missing batch-conflict cell, rerun after the swap
- timing: post-phase | name: boundary_reflog_gap_cell | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: code-health risk of the explicit missing-evidence deferral | desc: Quiet branch with a fully expired tracking reflog and a local commit: pin the deferral, its hint and the ./ait git push recovery

## Final Implementation Notes

- **Actual work done:**
  - `aitask_sync.sh` pins the checked inputs once after every fetch (`_sync_pin_pair`: `SYNC_H/U/TREF/MREF/BRANCH/UPREMOTE`, and both counts from one `H...U` pair). Before any converge it runs `_sync_require_origin` (`ERROR:upstream_not_origin`) and `_history_gate` (`DEFERRED:history_unverified`) when there are local-only commits, in `main` and, unconditionally, after every retry refetch.
  - `_pull_pin` consumes the pinned pair (a moved HEAD gives `ERROR:head_moved`). The rebase route is `rebase --no-fork-point --no-autostash <SYNC_U>`, never `pull --rebase`. `_rebase_bound_check` (`ORIG_HEAD == SYNC_H`, `U` ancestor of the result) gates publication (`ERROR:rebase_unbound`).
  - The guarded merge is built from `SYNC_H`/`SYNC_U`.
  - Both pushes go through `_push_bound <pub> <u> <mref>`: a candidate history check when the commit is a converge result (rc 3 → deferral, one status line), an ancestry check, then `push --no-follow-tags --no-recurse-submodules --force-with-lease=<mref>:<u> origin <pub>:<mref>` with git's output captured off stdout.
  - Dead `count_local_ahead` / `count_remote_ahead` were removed.
  - `sync_action_runner.DEFERRED_REASONS` gains `history_unverified`.
  - `aitask_pick_own.sh` prints `CLAIM_UNCOMMITTED:<id>` before `OWNED:<id>` when the claim commit fails.
  - Skills: an "Uncommitted claim" rule in task-workflow Step 4, referenced at both Step 7 guard calls, plus the same rule in pickrem; the stale "`./ait sync` would republish" sentence is fixed. Goldens and the committed remote renders are regenerated. Docs: sync.md gains a "Rewound remote history" section, the new reason, and updated flow steps.
- **Deviations from plan:**
  - A timestamp "coverage" rule (refuse unless the reflog holds an entry older than the oldest local-only commit) was tried during implementation and **removed at review**. It deferred legitimate divergence after a rebuilt, non-empty reflog (git had found the true fork point), and it did not even close the case it was added for when the timestamps were equal. The approved rule stands: refuse a missing or empty reflog, then the fork-point check. A reflog lost and then rebuilt by a later fetch that only saw post-rewind values is documented as a limitation next to selective expiry (cell M-rebuilt pins the legitimate-divergence case as SYNCED).
  - The pinned-pair HEAD check applies to the fast-forward route too (it lives in `_pull_pin`). The retry skips `do_pull_rebase` when the remote has nothing new (a no-op rebase records no `ORIG_HEAD`).
- **Review fixes (Step 8):**
  - `_push_bound` returns 0 for an empty outgoing range (the candidate equals, or is inside, the upstream) before any history check. A retry that only fast-forwarded used to defer with `DEFERRED:history_unverified:0 …` (cell O5).
  - The `history_unverified` detail now carries a short reason and `review ./ait git log @{u}..HEAD`. The board and syncer show only the detail, never stderr. `expect_hist_defer` asserts this through the parser.
  - Docs and help: nothing is pushed on a deferral. A refusal at push time keeps the rebase or merge this run already made locally (B6 asserts it).
- **Issues encountered:**
  - A `reflog show | head -n1` under `pipefail` read a non-empty reflog as empty (SIGPIPE). Fixed by capturing whole / using `-n1`, with a comment.
  - Existing tests adjusted:
    - `test_sync_autostash_ignored.sh` C2/C2c now dirty t10 at the new `pre_bound_rebase` seam, which still proves the rebase never autostashes; new C2h pins `pre_pull` → `ERROR:head_moved`.
    - `test_sync_guarded_merge.sh`: the criss-cross cell now defers on `history_unverified` (fork-point and merge-base disagree with two bases), and `multiple_merge_bases` is listed as unreachable through `ait sync` (task_sync still drives it).
    - `test_sync_branch_mode_automerge.sh` Test 16's shim string is now `rebase --no-fork-point --no-autostash`.
- **Key decisions:**
  - Refuse, don't reconcile. A fresh clone with unpushed commits defers once; `./ait git push` clears it (cell M-clone).
  - Selective reflog expiry is documented as a limitation; durable history is separate work.
  - `gm_bound_apply` was not adopted in sync's guarded merge (scope; `gm_merge_converge` already verifies HEAD == candidate after the apply).
- **Verification:**
  - `tests/test_sync_history_boundary.sh`: 250/250 pass. Against the pre-review version: 36 failures (O5 and every detail assertion). With the timestamp rule re-added: only M-rebuilt fails (4).
  - Pre-fix control (`SRC=` with HEAD's `aitask_sync.sh` and `lib/guarded_merge.sh`): 102 failures, every defect cell red. The dropped commit is actually republished in R1, R2, M-deleted, M-expired, B1, B2, B7 and U1. The ordinary and conflict cells stay green (expected).
  - Existing sync and pick suites green: test_sync, autostash, guarded_merge (157), rebase_gate, branch_mode_automerge (171), failopen, deferral_and_quarantine, fetch_exclusion, protect_paths, auto_commit_scoping, task_sync_recovery, pick_own_expect_status, pick_own_scoped_commit (118, including the new Test 15), lock_reclaim, lock_force, holder_pane_live, no_unscoped_task_commit. Plus test_sync_action_runner.py (102), `aitask_skill_verify.sh`, the render tests (pickrem freshness only lags HEAD until the commit), and `check_links.py --build`. The full Python suite hung at teardown after its last test, so the run was stopped. 3 failures reproduce in isolation, all outside this task: `test_metadata_writer_inventory` (doc_review_record.py, t2369), `test_shadow_disposition_surfaces` (shadow-agent.md headings, t2419), and `test_control_routed_explicit_targets` (another session's uncommitted minimonitor_app.py edit). 2 others passed when rerun alone.
- **Documentation review:** `website/content/docs/commands/sync.md` (commands/ reference, `depth: intermediate`): level=findings:1, prose=ok, reader=not-run(not-beginner), claims=ok (basis: aitask_sync.sh, lib/guarded_merge.sh, lib/sync_action_runner.py, tests/test_sync_history_boundary.sh). The review made 4 fixes. (1) "Sync also refuses, without changing anything" contradicted the `rebase_unbound` row and became "Sync also stops without pushing". (2) "The check runs right after the fetch … and that run changes nothing" was ambiguous and was reworded. (3) The push step now names the merge result as well as the rebase result. (4) The "closed set" DEFERRED reasons table was missing `fetch_exclusion`; a row was added, linked to `ait artifact` fetch-exclusion. Unresolved finding (left as is): the new section carries status lines and an outcome table at intermediate. The page already documents the whole sync status vocabulary at this level, and moving it to an advanced Details section is a page-wide restructure outside this bug fix. The Step 8 review round ran after the code commit (an ordering miss), so its fixes land in a follow-up commit.
- **Upstream defects identified:**
  - `.aitask-scripts/lib/task_utils.sh:1606-1611` — the pick-time `task_sync` clean-tree fallback to `pull --rebase` can replay a patch a rewound remote dropped when no fork-point exists, and its `gm_boundary_check` has no explicit missing-evidence rule (an empty or missing tracking reflog yields a plausible fork point).
- **Follow-ups (Step 8b/8e):**
  - Durable upstream history across reflog expiry (separate work, at the user's direction).
  - The pick-time `task_sync` clean-tree fallback to `pull --rebase` can replay a dropped patch, and `gm_boundary_check` there has no missing-evidence rule.
