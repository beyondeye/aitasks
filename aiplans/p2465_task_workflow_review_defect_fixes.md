---
Task: t2465_task_workflow_review_defect_fixes.md
Base branch: main
Output branch: main
---

# t2465 — task-workflow review defect fixes

## Context

A deep review of `.claude/skills/task-workflow/` found 12 concrete defects:
stale instructions, procedures that contradict each other, unbounded fix loops,
a truncated count, and two missing backstops (a merge-target sync outside the
merge mutex, and a resource-admission hook with no timeout). Each one was
re-checked against the current files during planning (line numbers have barely
moved since `fcb2a52b384d`). This task fixes all 12 in the Claude Code tree
(source of truth), with a golden regeneration in the same commit. The ports to
`.agents/` and `.opencode/` are proposed as separate tasks.

Decision taken during planning (defect 7b): the "Sync now" branch of
`merge-target-sync.md` is routed **through the merge broker**, via a new
`aitask_merge_task.sh sync-target` verb that runs under the merge mutex.

All edits go to `.claude/skills/task-workflow/*.md` (some are Jinja templates;
the `task-workflow-<profile>-/` dirs are renders — never edit those), plus the
two scripts and the tests named below.

## Implementation

### Pre-phase (risk mitigations)

1. [baseline_broker_tests] Before touching `aitask_merge_task.sh`, run
   `bash tests/test_merge_lock_broker.sh`, `bash tests/test_merge_lock_concurrency.sh`
   and `bash tests/test_merge_broker_rendered_verdicts.sh`, and record their
   PASS/FAIL summaries in the plan's Final Implementation Notes. That baseline
   is what lets the post-change runs attribute any failure to this change.

### 1. Stale `git add` instruction (planning.md)
- `planning.md:228`: "…but before the `./ait git add`" → "…but before the plan
  commit (`aitask_task_commit.sh`, per `plan-externalization.md`)".
- `planning.md:433`: "**before** you run `./ait git add aiplans/<plan_file>`" →
  "**before** the plan commit".

### 2. Unscoped task-data commits
- `risk-mitigation-followup.md` — replace every "commit … via `./ait git`" with an
  explicit `./.aitask-scripts/aitask_task_commit.sh -m "<msg>" <path>` naming the
  file just written, plus the existing pointer to the outcome contract in
  `.claude/skills/ait-git/SKILL.md`:
  - ~342 stale-witness drop (both edits are in the plan) → `<plan_file>`, msg
    `ait: Drop stale mitigation witness t<old> for t<task_id>`;
  - ~443 and ~552 frontmatter convergence → `<task_file>`, msg
    `ait: Wire risk mitigations into t<task_id>`;
  - ~452 and ~556 plan link convergence → `<plan_file>`, msg
    `ait: Link risk mitigations in plan for t<task_id>`;
  - ~520 Part 3 witness write → "with the same per-item
    `aitask_task_commit.sh` command as Part 2 step 2.3".
- `cross-repo-child-assignment.md:89` — local child plans: commit with
  `aitask_task_commit.sh -m "ait: Add t<parent> child implementation plans"`,
  naming **every** child plan file (not the directory), as `planning.md` does.
  Cross-repo child plans: `./ait projects exec <name> -- ./.aitask-scripts/aitask_task_commit.sh -m "…" <each plan path>`.
  Step 5's first bullet: "Local task / child / plan commits use
  `aitask_task_commit.sh` with named paths (it routes through `./ait git`)".
- Completion check: `grep -n 'via `./ait git`\|ait git add\|ait git commit' .claude/skills/task-workflow/*.md`
  leaves only the historical "the old `./ait git add …` was" explanations
  (task-abort.md:72, plan-approved-stop.md:142, manual-verification.md:295) and
  the push lines.

### 3. Stale runtime steps (cross-repo-child-assignment.md)
- Delete `### Step 8 — Follow-up notes` (177–182) — it files porting tasks on every run.
- Delete `### Step 6 — Driver symmetry` (141–146) — it is an assertion with nothing to do;
  keep its one fact as a sentence in the file's intro. Renumber `Step 7` → `Step 6` and
  fix any internal "Step 7" reference in the file.

### 4 + 11. auto-verification.md — tmux isolation and the autonomous fail rule
- TUI bullet (60–67): drive the TUI on a **private tmux server, unique per run**
  (review finding: `-L` names are per user, not per project, so
  `ait_verify_<task_id>` would collide when two projects verify the same task
  number at once). Allocate it once from the run's scratch dir, which `mktemp`
  makes unique:
  ```bash
  vdir="$(mktemp -d "${TMPDIR:-/tmp}/auto_verify_<task_id>_XXXXXX")"
  printf 'ait_verify_%s\n' "$(basename "$vdir")" > "$vdir/socket"
  ```
  Every later shell call reads it back
  (`export AITASKS_TMUX_SOCKET="$(cat "$vdir/socket")"`), sources
  `.aitask-scripts/lib/tmux_exec.sh` and sends tmux commands through `ait_tmux`.
  Never use raw `tmux`, the live `-L ait` server or the user's default server
  (`aidocs/framework/tmux_gateway.md`). Cleanup kills **only that server**
  (`ait_tmux kill-server` with the variable set to the recorded name, and only
  when it is non-empty and starts with `ait_verify_`), then removes `$vdir`. The
  item's seeded fixture files live under that same `$vdir`, replacing the
  `auto_verify_<task_id>_<idx>/` path. Replace the line-number pointers with
  symbol names (`ait_tmux` / `ait_tmux_session_target` in `lib/tmux_exec.sh`) and
  point to `tests/lib/tmux_isolation.sh` as the worked isolation pattern.
- Fail branch (83–86): record `fail` only on **reproducible evidence about the
  behaviour** — the check ran to completion, the item's criterion was evaluated
  and violated, and a second run gives the same result. When the harness could
  not drive the item (crash before reaching it, empty capture, timeout, missing
  fixture) or the result does not reproduce, mark `defer` with the reason.
  The follow-up bug is filed only on the fail branch.

### 5. Bounded fix loops (bound = 3 fix-and-rerun rounds)
**Step 9 constraint (review finding):** the build and gate loops in `SKILL.md` run
inside Step 9's **Verify implementation** block, after the merge landed and
**while the broker reservation is held**. An exhaustion exit must therefore
never end the workflow or abort on its own. It returns an outcome to
`merge-broker.md` `## Re-entry — release decision`, which releases with `finish`
**alone** (no cleanup, so `aitask/<task_name>` and its worktree survive for the
`POSTIMPL` resume). A Stopped banner or the Task Abort Procedure here would
strand the mutex or take the cleanup path.

- `merge-broker.md` `### Verification outcomes`: add one row,
  `| `fail` caused by this task — fix bound reached | no | finish | verification | stop-in-flight |`,
  with its bullet: surface the failing gate or build and its log, skip cleanup,
  `finish` (a release, not a success claim), and end in flight. Next step:
  "fix, then `/aitask-pick <task_id>` (the `POSTIMPL` resume re-runs `begin`,
  which is idempotent)". Reconcile the existing **`fail` caused by this task**
  bullet with the cap, so there is one limit for both callers. It fixes and re-runs
  while holding for at most **3** rounds. After each failed round below the cap
  it asks "Keep the reservation and keep fixing" / "Release and stop here", as
  today. After the 3rd it asks "Keep fixing — 3 more rounds" / "Release and stop
  here", and a headless profile, which cannot ask, takes "Release and stop
  here". "Release and stop here" is the new fix-bound row. Check that the new row
  passes the I5/I5b invariants in `test_merge_broker_rendered_verdicts.sh`
  (no cleanup ⇒ not archival).
- **Two separate budgets for gates (review finding).** The engine has its own
  per-gate budget, `max_retries` (default `0`, a single shot), plus a "no code
  change since last failure" stopping rule. Once either is spent, `ait gates run`
  reports `blocked: exhausted …` and runs nothing, so offering "keep fixing" there
  would be an empty promise. The two engine limits are read from two different
  sources, because `unlocked` reports only one of them (review finding:
  `aitask_run_gates.sh unlocked` runs `compute_unlocked` only, while the
  stopping rule — `is_stuck` against the current code digest — is applied only
  on the run path).
  - **Attempts left: probe before offering a re-run.**
    Capture `./.aitask-scripts/aitask_run_gates.sh unlocked <task_id>` with the
    `if`-form (output plus exit status).
    - Exit 0 and the failing gate listed → attempts remain; the workflow's
      3-round cap applies as above.
    - Exit 0 and the gate not listed → the attempt budget (`max_retries`) is
      spent. Offer **no** re-run.
    - Non-zero exit → the probe failed, and eligibility is **unknown, not "yes"**.
      Offer no re-run, and report "retry eligibility for `<gate>` could not be
      checked (exit `<rc>`)".
    Both no-re-run cases take the existing `blocked:` row (surface, skip
    cleanup, `finish` alone, stop in flight).
  - **Stopping rule: read it from the real re-run's report.** After a fix, the
    `ait gates run` that follows is authoritative. If its line for the gate reads
    `blocked: exhausted (stopping heuristic — no code change since last
    failure)` or any other `blocked: …`, take the `blocked:` row (`finish`
    alone, no cleanup). It is never retried and never counted as a passing
    round.
  - Report each limit by its own name: "engine attempt budget spent
    (`max_retries`)", "engine stopping rule: no code change since the last
    failure", "retry eligibility unknown", and the workflow's "3-round cap
    reached". They must never read as one limit.
  The extension ("3 more rounds") is likewise offered only when a fresh
  `unlocked` probe still lists the gate. The legacy build path has no engine
  budget, so only the 3-round cap applies there.
- `SKILL.md` (~1122, gate `fail` caused by this task): replace "repeat until it
  passes" with "fix and re-run within the round limit that `merge-broker.md`'s
  **`fail` caused by this task** row sets. When the limit is reached, carry the
  outcome *fail caused by this task — fix bound reached* to the release decision."
  No `./ait gate fail` call: the orchestrator already recorded each run.
- `build-verification.md` step 6.1: "Repeat until it no longer fails" → at most
  **3** fix-and-rerun rounds. The procedure itself never asks and never stops:
  past the bound it returns `build_verdict = fail` with
  `build_fix_exhausted = true` (added to the return contract), and the caller
  decides.
  - `SKILL.md` Step 9 legacy-build bullet: `build_fix_exhausted` → carry the
    same *fix bound reached* outcome to the release decision. The broker row owns
    the ask and the extension, exactly as for a gate. Do not record a
    `build_verified` gate for it, because the run was not unrelated to this task.
  - `aitask-pickrem/SKILL.md.j2`, `aitask-pickweb/SKILL.md.j2`: these commit on the
    current branch, with no broker and no merge, before any commit. On
    `build_fix_exhausted` they trigger their Abort Procedure instead of
    committing broken code, matching their existing "tests cannot be fixed" rule.
- `build-verification.md:45`: `aitask_run_project_command.sh verify_build` →
  `aitask_run_project_command.sh "<config_key>"`.
- `doc-review.md:258`: "Repeat until a pass leaves every page as it found it" →
  at most 3 passes. **Review finding:** a stamp records the snapshot the audit
  read, and the final guard rejects stale pages, so findings may only be stamped
  as unresolved after a review of the **exact final bytes**. If the 3rd pass
  still edits a page, show which pages keep changing and why, then ask:
  - "Run another pass": continue the loop, one more round.
  - "Final review without edits": run steps 2–3 once more over the pages
    exactly as they stand, apply **nothing**, give each finding a step-7
    disposition (deferred to a named task/note, or left as it is with a reason),
    and stamp from that review. Any edit after it voids this option and returns
    to the loop.
  - "Stop here": leave the task paused at Step 8, uncommitted and in flight,
    with the **Stopped** banner `outcome=in-flight`, reason "documentation review
    did not converge after 3 passes", next "`/aitask-pick <task_id>`".
  It is a user decision (no profile key covers it). A non-interactive profile
  never reaches it, because `doc_review` is off there.

### 6. Crash survey counts (crash-recovery.md step 2)
Capture **one** status result with untracked files listed **per file**
(the default collapses an untracked directory to one row; a scratch repo with 25
files under one dir showed 1 row vs 25), check that the capture succeeded, then
count and sample from that same result:
```bash
if survey="$(git -C "<survey_dir>" status --porcelain --untracked-files=all)"; then
  printf '%s\n' "$survey" | awk 'NF {
      if (substr($0,1,2) == "??") u++; else { m++; if (substr($0,1,1) != " ") s++ } }
    END {printf "COUNTS:modified=%d staged=%d untracked=%d\n", m, s, u}'
  printf '%s\n' "$survey" | head -20
else
  echo "COUNTS:unknown"
fi
git -C "<survey_dir>" diff --stat HEAD | tail -1
```
`COUNTS:unknown` (git failed) is shown as "counts unknown, the survey failed",
never as zeros. When there are more than 20 rows, show "… and N more" under the
sample. This is the prompt that decides keep or abandon, so a low count must
never come from a truncated or failed survey.

### 7. merge-target-sync.md — failure branch and the mutex
**7a. One shared classification block.**
- In `remote-drift-check.md`, move step 3's "**First classify the run**"
  paragraph (complete outcomes vs incomplete run) under a named heading
  `## Classifying a helper run`, and have step 3 reference it. The text is unchanged.
- In `merge-target-sync.md` step 1: capture the exit status with the same
  `if …; then drift_rc=0; else drift_rc=$?; fi; echo "DRIFT_RC:$drift_rc"` form,
  and classify the run per that section.
- Add a step 2 bullet: `EXTRACT_FAILED` (exit 3) or an incomplete run → display
  "Merge-target check for `<output_branch>` did not complete (`<EXTRACT_FAILED | exit rc>`)
  — no verdict on whether it is behind its remote." plus the helper's stderr,
  then ask the same question. "Sync" stays on offer because it no longer relies
  on the helper's fetch: `sync-target` (7b) fetches for itself and syncs only to
  the commit **its own successful fetch** produced. That matters, because the
  helper emits `EXTRACT_FAILED` **before** it fetches (its Python check runs
  first), so after an incomplete check `origin/<b>` may be arbitrarily old.

**7b. Route "Sync now" through the broker** — new verb in
`.aitask-scripts/aitask_merge_task.sh`:
```
sync-target <task_id> <output_branch> [--wait-secs N]
```
- Same entry checks as `begin`: `BRANCH_RE` + `check-ref-format` →
  `UNSAFE_OUTPUT_BRANCH`; session anchor → `NO_SESSION_ANCHOR`.
- **Fetch first, outside the mutex, into a run-private ref, and bind the result.**
  Reading the shared `refs/remotes/origin/<b>` after `git fetch origin <b>` is
  wrong twice over (review finding): with a narrowed `remote.origin.fetch`
  mapping, the fetch succeeds and advances only `FETCH_HEAD` while
  `origin/<b>` stays stale, and a concurrent fetch can move the shared tracking
  ref between the two commands. So:
  ```bash
  run_ref="refs/aitask-sync/${task_id}-$$-$(date +%s)-$RANDOM"
  trap 'git update-ref -d "$run_ref" 2>/dev/null || true' EXIT   # chained with any existing EXIT trap
  "$py" "$SCRIPT_DIR/lib/bounded_run.py" --timeout 10 --noninteractive -- \
      git fetch --quiet --no-tags --refmap= --no-write-fetch-head \
          origin "refs/heads/$b:$run_ref"
  target="$(git rev-parse --verify --quiet "$run_ref^{commit}")"
  ```
  An explicit `src:dst` refspec alone is **not** enough (review finding, seen
  in a scratch repo): with the normal mapping, git's opportunistic
  remote-tracking update still advances `origin/<b>`, and `FETCH_HEAD` is
  written. The empty `--refmap=` disables the opportunistic update, and
  `--no-write-fetch-head` (git ≥ 2.29) leaves `FETCH_HEAD` alone. The fetch then
  writes **only** `$run_ref`. On a git older than 2.29 the unknown flag fails the
  fetch, which fails closed as `SYNC_FETCH_FAILED` (Sync is unavailable there,
  never unscoped). A non-zero exit, a timeout, or no usable Python →
  `SYNC_FETCH_FAILED:<rc>`. That includes a remote with **no such branch**:
  git exits 128 ("couldn't find remote ref"), so that case never reaches the
  private ref. `SYNC_NO_REMOTE_REF` is reserved for the defensive case of a
  fetch that reported success but left no usable `$run_ref` commit. Both
  happen before any lock is taken and change nothing. Every later comparison and
  the update itself use the bound `$target`. The run ref is deleted on every
  exit path. Check during implementation whether the script already sets an EXIT
  trap, and chain onto it if so. The drift helper's own `..origin/<b>`
  comparison has the same narrow-mapping weakness: that is pre-existing, outside
  this task, and filed as a follow-up (see the end of the plan).
- Refactor `begin`'s jittered poll loop into a shared
  `_acquire_with_wait <dir> <wait_secs> <attempt_fn> <args…>` helper (it sets the
  waited seconds; `begin` keeps `_begin_attempt` as its attempt function, and its
  verdicts are unchanged). `sync-target` attempts with plain
  `merge_lock_acquire`, so there is **no** same-owner re-entry: when this
  task+session already holds the reservation (`merge_lock_authorize` succeeds),
  it emits `SYNC_HELD_BY_SELF` and touches neither the lock nor the tree.
  Releasing a reservation a `begin` took would free a held merge. A timeout
  emits `BUSY:<holder>:<waited>`.
- Critical section (each refusal goes through `_release_and_verdict`, so a failed
  release reports `RETAINED:<verdict>`): `STALE_MERGE_RESIDUE`,
  `PREFLIGHT_MISSING`, `PREFLIGHT_FOREIGN_WORKTREE` (same checks as `begin`).
  Then read `old` = `refs/heads/$b`: `old == $target`, or `$target` an
  ancestor of `old` → `SYNC_UP_TO_DATE`; `old` not an ancestor of `$target` →
  `SYNC_DIVERGED`.
- Fast-forward to the bound `$target` with **no checkout**:
  - the root's HEAD is `<b>` → require a clean tracked tree (`DIRTY_TREE:<n>`),
    then `git merge --ff-only "$target"`;
  - otherwise → move the ref with a git command that keeps **git's own
    branch-in-use check**, never a raw `update-ref` (review finding, seen in a
    scratch repo: a linked worktree with a **paused rebase** of `<b>` lists a
    detached HEAD in `git worktree list`, so the broker's foreign-worktree
    check misses it, while git itself still treats `<b>` as in use):
    ```bash
    git fetch --quiet --no-tags --refmap= --no-write-fetch-head \
        . "$run_ref:refs/heads/$b"
    ```
    A local fetch from `.` with the run ref as its source and no `+` is
    fast-forward-only, and refuses to update a branch that any worktree has
    checked out, is rebasing or is bisecting (git's `branch_checked_out`
    check). The working tree is not touched. Afterwards, read back
    `refs/heads/$b`: it must equal `$target`, or the result is
    `SYNC_FAILED:ref not at target`. A refusal → `SYNC_FAILED:<git's
    message ≤200>`, which names the worktree and its state.
    `PREFLIGHT_FOREIGN_WORKTREE` stays as an early, readable refusal, but git's
    check in the mutation itself is the real guard.
  - success → `SYNCED:<old>:<target>`; a git failure → `SYNC_FAILED:<msg ≤200>`.
  - The verb always releases the lock: it never retains it.
- Vocabulary: add `_VERDICTS_SYNC_TARGET` to the vocabulary block, to
  `--list-verdicts` and to the usage line / dispatch.
- `merge-target-sync.md` "Sync now" branch: replace the raw
  checkout/merge with
  `./.aitask-scripts/aitask_merge_task.sh sync-target "<task_id>" "$output_branch" --wait-secs 120`
  (call timeout ≥ 240 s, as `merge-broker.md` explains), plus one bullet per
  verdict: `SYNCED` → continue to Step 9; `SYNC_UP_TO_DATE` → continue;
  `SYNC_DIVERGED` → stop and ask (no rebase, reset or force — the existing
  rule); `BUSY` → ask: retry / continue anyway / stop here;
  `SYNC_FETCH_FAILED` / `DIRTY_TREE` / `STALE_MERGE_RESIDUE` / `PREFLIGHT_*` /
  `SYNC_NO_REMOTE_REF` / `SYNC_FAILED` / `UNSAFE_OUTPUT_BRANCH` /
  `NO_SESSION_ANCHOR` → display and ask:
  continue anyway / stop here; `SYNC_HELD_BY_SELF` → a defect: display, then
  stop here (in flight); `RETAINED:<v>` → the mutex is still held: point at
  `merge-broker.md`'s `## Recovery ladder` and stop. Drop the "needs the main
  worktree for the checkout" note.
- `merge-broker.md` intro: one sentence saying the broker also owns a
  `sync-target` verb, documented in `merge-target-sync.md`.
- `tests/test_merge_broker_rendered_verdicts.sh`: exclude `sync-target` from the
  `merge-broker.md` table drift guard, and add a check that every `sync-target`
  verdict has a bullet in `merge-target-sync.md`.
- `tests/test_merge_lock_broker.sh`: new cases (fixture repo with a local bare
  `origin`) — ff of a non-checked-out branch (ref moves, HEAD and tree untouched);
  ff of the checked-out branch; `DIVERGED`; `UP_TO_DATE`;
  **missing remote branch** → `SYNC_FETCH_FAILED:128`, local branch unchanged,
  no lock dir ever created, no `refs/aitask-sync/*` left behind;
  **stale tracking ref**: the remote advanced after the last fetch, and the verb
  syncs to the *new* commit, not the stale `origin/<b>` (the freshness control);
  **narrow fetch mapping**: `remote.origin.fetch` restricted to `main`, with an
  existing stale `origin/release`. `sync-target … release` syncs to the remote's
  real `release` tip, and `origin/release` is left as it was;
  **normal fetch mapping**: a full `+refs/heads/*:refs/remotes/origin/*`
  mapping with a stale `origin/main` and `origin/release`. After `sync-target …
  release`, both tracking refs and `FETCH_HEAD` are **unchanged** (record each
  ref's value and `FETCH_HEAD`'s mtime/content before and compare after), so the
  pre-lock fetch wrote only the private ref;
  **paused rebase**: a linked worktree mid-`git rebase` on `release` (stopped on
  a conflict, so `git worktree list` shows it detached). `sync-target …
  release` → `SYNC_FAILED` naming the in-use branch, `refs/heads/release`
  unchanged, the rebase state intact;
  **unreachable remote** → `SYNC_FETCH_FAILED`, ref unchanged, no lock dir
  created; `DIRTY_TREE` only on the checked-out path. No `refs/aitask-sync/*` ref
  survives any case.
  **Lock assertions by path** (review finding — the two rules conflict
  otherwise):
  - paths that **acquired** their own reservation (`SYNCED`, `SYNC_UP_TO_DATE`,
    `SYNC_DIVERGED`, `DIRTY_TREE`, `PREFLIGHT_*`, `STALE_MERGE_RESIDUE`,
    `SYNC_FAILED`) → the lock dir is gone afterwards;
  - **contention** paths acquire nothing, so the **original holder survives**:
    `BUSY` while another task's `begin` holds it (same holder `task_id`, `pid`
    and owner token before and after), and `SYNC_HELD_BY_SELF` while this
    task's own `begin` holds it (same check; then `finish` still releases it
    normally);
  - pre-lock refusals (`SYNC_FETCH_FAILED` — including the missing-branch
    case — `UNSAFE_OUTPUT_BRANCH`, `NO_SESSION_ANCHOR`) → no lock dir was ever
    created. `SYNC_NO_REMOTE_REF` (successful fetch, no usable ref) is
    defensive: it gets no fixture of its own, only a reasoned comment in the
    verb.

### 8. lock-release.md contradiction + unify
- Delete the "child tasks where the parent is also being archived" bullet (an
  abort can never meet that condition; archival releases via `aitask_archive.sh`).
- Rewrite the header as one input (`<task_num>`, any task id) and list the real
  callers: `task-abort.md`, `premise-staleness.md`, `plan-approved-stop.md`,
  SKILL.md Step 7 (risk "before" stop), `crash-recovery.md` (reclaim declined),
  and the parent demotions in `planning.md` and `cross-repo-child-assignment.md`.
- Replace the inline copies at `crash-recovery.md:140`,
  `cross-repo-child-assignment.md:116` and `planning.md:321` with "Release the lock
  of `<id>` via the **Lock Release Procedure** (see `lock-release.md`)". The
  crash-recovery code block keeps its remaining three commands.

### 9. Resource-admission hook timeout
- `.aitask-scripts/aitask_resource_admission.sh`: run the hook via
  `lib/bounded_run.py --timeout "$timeout" --noninteractive -- bash -c "$command_str"`
  (the `aitask_remote_drift_check.sh` / `aitask_sync.sh` pattern: own process
  group, stdin `/dev/null`, the whole group killed on expiry), still appending
  stdout and stderr to the log. Timeout = `AIT_RESOURCE_ADMISSION_TIMEOUT` when it
  is a positive integer, else `60`.
  The env vars are still passed through.
  No usable Python → `diag_exit` (exit 3, fail closed).
- Exit 124 plus the `bounded_run: timed out after` line in the log →
  `emit error command_timeout "… did not finish within ${timeout}s" 2`. Add
  `command_timeout` to the header's `REASON:` vocabulary and document the
  timeout and its env override in the header.
- `resource-admission.md`, **dispatch on a classified pair, not on the exit code
  alone** (review finding: step 3 "Exit 0 otherwise → admitted" admits exit 0
  with partial output such as `DETAIL:` alone). Add one fenced classifier block
  right after the capture in step 1:
  ```bash
  verdict="$(printf '%s\n' "$out" | sed -n 's/^VERDICT://p')"
  reason="$(printf '%s\n' "$out" | sed -n 's/^REASON://p')"
  diag="$(printf '%s\n' "$out" | sed -n 's/^DIAG://p')"
  case "$rc:$verdict" in
    0:admit)  if [ -n "$reason" ]; then cls=admit; else cls=incomplete; fi ;;
    1:refuse) cls=refuse ;;
    2:error)  cls=error ;;
    3:)       if [ -n "$diag" ]; then cls=infra; else cls=incomplete; fi ;;
    *)        cls=incomplete ;;
  esac
  echo "ADMISSION_CLASS:$cls"
  ```
  (Two `VERDICT:` lines put a newline in `$verdict` and fall through to
  `incomplete`.) Steps 2–4 then branch on `ADMISSION_CLASS`:
  `admit` + `REASON:none_configured` → silent; `admit` → "admitted"; `refuse` /
  `error` / `infra` → the existing park bullets (name `command_timeout` and the
  60 s bound under `error`); new **`incomplete`** bullet (missing,
  contradictory or partial output, exit outside 0–3, a killed helper) → report
  "the resource-admission helper did not complete (exit `<rc>`)" as a wiring
  error and park through the same stop sequence. **Only `admit` admits.**
- `tests/test_resource_admission.sh` (rendered-procedure section, every
  profile): extract that fenced block from the rendered `resource-admission.md`
  and run it against fixture pairs. Expect `0` + full admit → `admit`;
  `0` + `DETAIL:` only → `incomplete`; `0` + `VERDICT:refuse` → `incomplete`;
  `1` + `VERDICT:admit` → `incomplete`; `0` + two `VERDICT:` lines →
  `incomplete`; `3` + `DIAG:` → `infra`; `3` with no `DIAG:` → `incomplete`;
  `137` + empty → `incomplete`. A vacuity guard fails if the block is not found.
- `tests/test_resource_admission.sh`: new cases — a `sleep 5` hook under
  `AIT_RESOURCE_ADMISSION_TIMEOUT=1` → `VERDICT:error`, `REASON:command_timeout`,
  exit 2, finishes in well under 5 s, and leaves no surviving `sleep`; a fast hook
  is unaffected.

### 10. Self-attested evidence count (premise review)
Drop the `Evidence rows reviewed: <n>` line and its `sed` check (decision taken
during planning; `advance` stays unchanged):
- `planning.md` §6.1 step 4: record `## Premise review` with one verdict line per
  evidence row. Delete the "…and the advance itself refuses without it" claim (line 220).
  The Premise-review guard keeps only the `grep -c '^## Premise review'` = `1`
  check, and says that it proves the section exists, not that it is complete.
- `premise-staleness.md` "Precondition — the review happened": the same single
  check. State that it is agent-run (no script verifies it).
- `aidocs/framework/task_premise_staleness.md:352–356`: same correction.
- `tests/test_premise_check_workflow.sh:583` (case L): assert
  `## Premise review` is required in the advance section instead of the count line.

### 12. Reference drift
- `profiles.md:58`: "Omitting any other key means the corresponding question is
  asked interactively" → "…uses the default stated in its row; for keys without
  one, the question is asked interactively". Add a
  `manual_verification_followup_mode` row (`"ask"` default / `"never"`; Step 8c;
  the only key that skips that prompt).
  After landing, send t1332 an `ait note` saying the key now has a row.
- `gate-recording.md`: already correct (planning.md delegates). Fix SKILL.md:1339:
  "and `planning.md` Checkpoint (plan_approved)" → "and `plan-approved-stop.md`
  (plan_approved, for both approved-plan stop branches)".
- `build-verification.md:45`: done in item 5.
- `risk_mitigations_planned`: one definition — "`true` iff either `## Risk`
  subsection lists at least one risk (any bullet other than `None identified.`)".
  Use it in `risk-evaluation.md` (Return contract + step 3) and in
  `risk-mitigation-followup.md:108`.
- `manual-verification-followup.md` (~69): when all four sources yield nothing,
  write no `TODO:` stub. The step 4 question then says "No candidate items were
  found", with options "No, skip" (Recommended) / "Yes, I'll write the items"
  (creates an empty `<tmp_checklist>` for the user to fill, then step 5). Step 5
  refuses to seed from a checklist that is still empty and returns to step 4.

### Post-phase (risk mitigations)

1. [golden_diff_audit] After regenerating the goldens below, review
   `git diff --stat tests/golden` and then each golden's diff hunk by hunk
   against the edit list above. Record in Final Implementation Notes, per golden
   file, "matches items N…", and name any hunk no item explains. An unexplained
   hunk blocks the commit until it is understood.

### Goldens, prerenders, docs
- Regenerate the procedure goldens with the loop in
  `tests/test_skill_render_task_workflow.sh`; regenerate the pickrem / pickweb
  entry-point goldens (`tests/golden/skills/aitask-pick{rem,web}`) and any other
  entry-point goldens whose closure includes an edited procedure (run every
  `tests/test_skill_render_*.sh` to find them). Review the diff per file: it
  must contain only the edits above.
- `./.aitask-scripts/aitask_skill_verify.sh`; if it reports a stale committed
  headless prerender, run `aitask_skill_rerender.sh remote` and commit it.
- `website/content/docs/development/merge-mutex.md`: document `sync-target`
  (checked again in the Step 8 doc review).

## Verification
- `shellcheck .aitask-scripts/aitask_merge_task.sh .aitask-scripts/aitask_resource_admission.sh`
- `bash tests/test_merge_lock_broker.sh`, `test_merge_lock_concurrency.sh`,
  `test_merge_broker_rendered_verdicts.sh` (compare with the pre-phase baseline)
- `bash tests/test_resource_admission.sh` (incl. the timeout case and the
  classifier fixtures), `test_resource_admission_stop.sh`
- Step 9 routing check (read the rendered `SKILL-*.md` / `merge-broker`
  goldens): every new exhaustion exit inside **Verify implementation** names the
  broker's *fix bound reached* row, and none ends the workflow or calls the
  Task Abort Procedure directly. `grep -n 'Stopped\|task-abort' ` over the
  Step 9 verification block adds no new hit.
- Crash survey: in a scratch repo with 25 untracked files under one directory,
  the step-2 block reports `untracked=25`, and with `-C` pointed at a
  non-repo it prints `COUNTS:unknown`.
- `bash tests/test_premise_check_workflow.sh`
- `bash tests/test_skill_render_task_workflow.sh` and every `tests/test_skill_render_*.sh`
- `./.aitask-scripts/aitask_skill_verify.sh`
- Completion greps: no pathspec-less `./ait git` commit instruction under
  `task-workflow/`; `grep -n 'until it\|until a pass' .claude/skills/task-workflow/*.md`
  shows only the bounded loops; `grep -n 'tmux_bootstrap.sh:\|monitor_app.py:'`
  returns nothing.
- `cd website && python3 check_links.py --build` if merge-mutex.md changes.
- Step 9 (Post-Implementation) handles archival. Follow-ups to propose:
  - `.agents/` and `.opencode/` ports of the changed procedures;
  - a bug task for `aitask_remote_drift_check.sh`: it fetches `origin <b>` and
    then compares against the shared `origin/<b>`, so a narrowed
    `remote.origin.fetch` mapping (or a concurrent fetch) gives a stale verdict.
    This is the same defect class 7b fixes with a run-private ref. It is
    pre-existing and outside this task's scope.

## Risk

### Code-health risk: medium
- Refactoring `begin`'s jittered acquire loop into a shared `_acquire_with_wait` helper touches the load-bearing merge mutex; a slip there regresses every Step 9 merge · severity: medium · → mitigation: inline pre-phase baseline_broker_tests
- Wide golden churn (~15 procedure goldens plus the pickrem/pickweb entry-point goldens) lets an unrelated rendering shift be approved without anyone noticing · severity: low · → mitigation: inline post-phase golden_diff_audit

- The fix-round cap adds a verification-outcome row and changes the options of an existing held-reservation prompt; if routed wrong it could strand the merge mutex or delete the task branch on an in-flight exit · severity: medium · → mitigation: None (designed out — exhaustion returns to the broker's release decision, `finish` alone; I5/I5b in `test_merge_broker_rendered_verdicts.sh` pin no-cleanup-unless-archival)

### Goal-achievement risk: low
- The 60 s default hook timeout could park a legitimately slow resource probe as `error` (fail-closed, with `AIT_RESOURCE_ADMISSION_TIMEOUT` as the override) · severity: low · → mitigation: None (documented override)

### Planned mitigations
- timing: pre-phase | name: baseline_broker_tests | type: test | priority: high | effort: low | inline_risk: low | added_complexity: low | addresses: code-health — begin acquire-loop refactor | desc: run the three broker tests before editing aitask_merge_task.sh and record the baseline
- timing: post-phase | name: golden_diff_audit | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: code-health — golden churn | desc: per-golden hunk review against the edit list, recorded in Final Implementation Notes

## Post-Review Changes

### Change Request 1 (2026-12-09)
- **Requested by user:** five review concerns (four blocking, one follow-up).
- **Resolutions (each verified before editing):**
  1. *Cross-repo plan publishing* — confirmed: `aitask_task_commit.sh` never
     pushes and the counterpart plans were committed after the children's
     `--commit` push. Fixed in `cross-repo-child-assignment.md` Step 2: a
     `./ait projects exec <name> -- ./ait git push` after the plan commit, with
     Step 5's push-failure warning; Step 6's "pushed by its own `--commit`"
     sentence now names both pushes.
  2. *Timeout reason* — confirmed (`printf progress >&2; sleep` → `command_error`).
     Fixed in `aitask_resource_admission.sh`: bounded_run's stderr is captured
     apart from stdout and the timeout needs rc 124 AND the marker line as the
     exact END of that stream (suffix match), then the stderr is appended to the
     log in its old order. Tests t7 (unterminated stderr → `command_timeout`,
     log keeps "progress") and t8 (marker text not at the end + exit 124 →
     `command_error`). Mutant control (old `grep '^bounded_run:'` check in an
     isolated copy): `command_error` vs `command_timeout` with the fix.
  3. *Admission classifier* — confirmed. The fenced block now counts
     `VERDICT:`/`REASON:`/`DIAG:` lines (exactly one verdict + one reason, no
     DIAG; on exit 3 no verdict, one DIAG, reason absent or `not_scalar`) and
     matches `rc:verdict:reason` against the helper's emitted pairs. Seven new
     fixtures per rendered profile (admit+refused, admit + empty duplicate
     VERDICT, two REASONs, error+admitted, error/command_error,
     3+not_scalar+DIAG → infra, 3+VERDICT → incomplete); the four "incomplete"
     ones failed on the previous render (natural negative control).
  4. *Sync lock reporting* — confirmed. `merge-target-sync.md` no longer says
     "the mutex is free": it says this call holds no reservation, which
     refusals never touched the mutex and which released their own, that none
     reports the current holder, and points at `aitask_merge_task.sh status`.
  5. *Crash-survey sample* (follow-up disposition, fixed inline since it is a
     one-token change) — confirmed: with 20 000 untracked files the `head -20`
     form exits 141 under `set -euo pipefail`; `sed -n '1,20p'` exits 0 with
     identical counts and sample. The procedure states why.
- **Goldens:** procedure goldens regenerated (cross-repo-child-assignment,
  crash-recovery, merge-target-sync, resource-admission families); remote
  prerenders re-rendered. `aitask_skill_rerender.sh remote` re-created the three
  `related-task-discovery.md` orphans t2430 removed (reached via the
  explore/fold closures); they were deleted again — follow-up candidate.
- **Docs:** the three pages whose sources changed re-passed their claim check
  (`claims_pending` → `current`); no page text changed.

### Change Request 2 (2026-12-09)
- **Requested by user:** two follow-up concerns on Change Request 1.
- **Resolutions (both verified first):**
  1. *Hook reason ordering* (blocking) — confirmed: separate capture put all
     stderr after stdout, so `echo initial >&2; echo final; exit 2` gave
     `DETAIL:initial`. Fixed in `aitask_resource_admission.sh`: the bounded child
     is `bash -c 'exec 2>&1; exec bash -c "$1"' bash "$command_str"`, so the
     hook's two streams share one pipe in written order, and bounded_run's own
     stderr (diagnostics + timeout marker only) is captured apart and appended.
     New t9 (stderr→stdout, stdout→stderr, ADMISSION_REASON across streams —
     the later line wins); t7/t8 kept. Mutant control (old invocation, isolated
     copy): `DETAIL:initial` vs `DETAIL:final`. Admission suite 248/248.
  2. *Sync verdict wording* (follow-up, fixed inline) — confirmed:
     `SYNC_NO_REMOTE_REF` is emitted (broker line 406) before the acquire
     (line 412); added to the pre-lock list in `merge-target-sync.md`.
- Remote prerenders re-rendered (the three `related-task-discovery.md` orphans
  re-created by `aitask_skill_rerender.sh remote` deleted again); skill verify
  OK; doc pages re-passed their claim check.

### Change Request 3 (2026-12-09)
- **Requested by user:** in-flight stop paths released the merge mutex with
  repair edits left in the shared root (MERGE_OK → uncommitted repair →
  `finish` RELEASED → next `begin` DIRTY_TREE:1). Design given: keep the loop;
  move only this task's pending repair edits into its own worktree, verify both
  ends before `finish`, keep the lock held and report on any failure; add a
  regression test.
- **Verified:** reproduced as test case H0 (control): `finish` after a root
  repair → RELEASED, then another task's `begin` → `DIRTY_TREE:1`.
- **Fix:** new broker verb `aitask_merge_task.sh handoff-repair <task_id>
  <task_name> -- <path>...` (authorized holder only, never releases). Order:
  validate paths (relative, changed) → refuse unless every tracked root change
  is named (`REPAIR_UNNAMED_DIRTY`) → resolve the task worktree from git's
  record (`REPAIR_NO_WORKTREE`), require it clean for those paths → write a
  binary patch via a private index to `<git-common-dir>/aitask-repair/` →
  `git apply --3way` in the worktree, unstage (failure: roll the worktree back,
  `REPAIR_APPLY_FAILED`) → verify the worktree (byte-exact where the task branch
  and HEAD agree on the path; otherwise changed and conflict-free) → only then
  restore the root paths to HEAD → verify the root clean →
  `HANDED_OFF:<worktree>:<patch>`. `NOTHING_TO_HAND_OFF` for a clean root with
  nothing named.
- **Procedure (`merge-broker.md`):** new `## Repair hand-off` section with one
  bullet per verdict; every in-flight row (fix bound reached, `error`/`blocked:`/
  `pending`, `gates_rc`) runs it before `finish`; any refusal ends with the
  reservation held, the edits' location named, and recovery via `finish` from
  the session or `## Recovery ladder`. The fix-bound "Next" now says the repair
  must be committed on `aitask/<task_name>` before the resume (`begin` merges
  only committed work). Exit section notes the held exception.
- **Tests:** `test_merge_lock_broker.sh` H0–H4 (232/232): H1 is the requested
  regression — repair survives byte-exact in the task worktree (plus a created
  file), root clean, lock still held until `finish`, then another task merges
  and the repair is still in the worktree. H2 unnamed change, H3 conflicting
  repair (worktree rolled back, root keeps it, patch exists, lock held), H4
  pre-move refusals. Mutant controls in isolated copies: skipping the root
  restore fails 4 H1 assertions (incl. the next merge → DIRTY_TREE:1); skipping
  the apply fails 6 (H1 worktree checks, H3). `test_merge_broker_rendered_verdicts.sh`
  Test 4 (every verdict has a bullet in the section; every in-flight row names
  the hand-off) with negative controls I and J (37/37; J was first vacuous —
  the row body ran into the new section heading — and now stops at the
  paragraph end).
- **Docs:** `merge-mutex.md` "The reservation lasts the whole merge" gains one
  paragraph (reviewed, claims checked against the verb and procedure).
- **Known limit (follow-up):** the archival path after a *successful* repair
  round still has no defined commit of the repair edits before cleanup/finish —
  pre-existing, outside this change request.

### Change Request 4 (2026-12-09)
- **Requested by user:** three `handoff-repair` defects, all verified.
  1. *Staged changes* — the patch was built from working files, so staged
     content was dropped, and a staged-only change gave `NOTHING_TO_HAND_OFF`
     then `DIRTY_TREE:1`. Fix: any staged change in the root is refused first
     (`REPAIR_STAGED:<n>`), nothing written, lock held. Tests H5a (staged ≠
     working: refused, index + file + worktree unchanged, no patch) and H5b
     (staged-only: refused, not nothing-to-hand-off).
  2. *Literal paths* — `fix[1].txt` also carried `fix1.txt`. Fix: the verb sets
     `GIT_LITERAL_PATHSPECS=1` for every git call, and refuses directories (in
     the tree or at HEAD, at either end) and paths ending in `/`. Test H6: the
     unnamed glob match enters neither the patch nor the worktree and stays in
     the root; a directory argument is `REPAIR_PATH_INVALID`.
  3. *Symlinks* — a dangling link crashed with exit 128 after the patch. Fix:
     symbolic links are refused before anything is written, at the root, the
     worktree, or HEAD (`REPAIR_PATH_SYMLINK`); `_ho_hash` never follows a link
     and maps read errors to `?` (`REPAIR_PATH_UNREADABLE` up front, a verify
     mismatch later); an ERR trap turns any unexpected failure into
     `REPAIR_INTERNAL_ERROR:<line>:<patch|none>` with the lock held. Tests H7
     (dangling link: structured refusal, no patch, link intact, lock held) and
     H8 (mode-000 file: `REPAIR_PATH_UNREADABLE`).
- **Controls:** mutants in isolated copies — no staged check: 6 failures (H5);
  no literal pathspecs: 2 (H6); no symlink check: 1 (H7 falls back to
  `REPAIR_PATH_UNREADABLE`, still structured). ERR-trap proof (manual, isolated
  copy with an injected `false` after the patch write):
  `REPAIR_INTERNAL_ERROR:line 937:<patch>`, root kept the edit, lock held until
  `finish` → RELEASED. Broker suite 254/254; rendered verdicts 37/37.
- `merge-broker.md` `## Repair hand-off` gains bullets for the four new
  verdicts; goldens and prerenders regenerated; skill verify OK.

### Change Request 5 (2026-12-09)
- **Requested by user:** a failed apply's blanket rollback deleted an ignored
  file that already sat at the destination in the task worktree (the
  destination check missed ignored files). Verified.
- **Fix:** (1) the destination check now runs `status --ignored` and also
  checks the filesystem for any file where the task branch has none, so an
  occupied destination is `REPAIR_WORKTREE_DIRTY` before anything is written;
  (2) the rollback (`_ho_wt_restore`) is removed — a failed apply is reported,
  never undone: `REPAIR_APPLY_FAILED:<n>:<patch>`, `<n>` = named paths the
  apply changed in the worktree (0 = untouched). `merge-broker.md` bullets
  updated.
- **Tests:** H9 (ignored `local.cfg` in the worktree, the repair creates the
  same path): refused, the existing bytes survive, root keeps the repair, no
  patch, lock held. H3 now pins the reported count (`1`: the 3-way conflict is
  left as `UU shared.txt` with markers, probed by hand). Broker suite 260/260.
- **Controls:** old destination check with no rollback → H9 gets
  `REPAIR_APPLY_FAILED:0` but the bytes survive (2 failures); old check plus the
  old rollback → the bytes are deleted (3 failures, the reported loss).

### Change Request 6 (2026-12-10)
- **Requested by user:** (low, follow-up disposition; fixed inline) the
  `REPAIR_APPLY_FAILED` bullet implied a nonzero count meant conflict markers
  only; a reviewer reproduced `REPAIR_APPLY_FAILED:2` with one clean (staged)
  apply and one conflict. Verified against the verb (the count is every named
  path the failed apply changed). The bullet now says the count can mix clean
  (staged) applies and conflicts, and directs recovery to
  `git -C <worktree> status`. Goldens/prerenders regenerated; verify OK.

## Final Implementation Notes
- **Actual work done:** all 12 planned defects fixed in the Claude Code tree
  (`.claude/skills/task-workflow/` sources, `aitask-pickrem`/`aitask-pickweb`
  templates), the two scripts and the tests the plan named. Defect 7b landed
  as the `aitask_merge_task.sh sync-target` verb under the merge mutex
  (`_acquire_with_wait` now shared with `begin`). Six review rounds then added
  the items under "Post-Review Changes": the cross-repo plan push, the
  resource-admission timeout marker (marker only on bounded_run's own stderr;
  hook streams merged in order), a stricter admission classifier, the sync
  verdict wording, the `sed -n '1,20p'` survey sample, and a new broker verb
  `handoff-repair` that moves Step 9 repair edits from the shared root into the
  task worktree before any in-flight `finish` (hardened against staged changes,
  glob pathspecs, symlinks, unreadable files, occupied/ignored destinations; no
  rollback on a failed apply; ERR-trap fallback verdict).
- **Deviations from plan:** `handoff-repair` and its `## Repair hand-off`
  procedure section were not in the plan — added at the user's request
  (Change Request 3) with the user's design. Website pages beyond
  `merge-mutex.md` were updated in the Step 8 review because their facts
  changed: `resource-admission.md` (time limit), `build-verification.md`
  (bounded fix loop), `crash-recovery.md` (per-file counts, sync through the
  mutex). The `merge-broker.md` verdict tables were left untouched; the two new
  verbs are covered by bullet lists checked by Tests 3 and 4 of
  `test_merge_broker_rendered_verdicts.sh`.
- **Issues encountered:** a nested heredoc inside a Python heredoc broke one
  edit command (nothing stray written; edit scripts moved to the scratchpad);
  the banner contract and reentry drift tests pinned moved text and needed
  allowlist/anchor updates; `aitask_skill_rerender.sh remote` re-creates three
  `related-task-discovery.md` orphan prerenders every run (deleted each time —
  see Upstream defects); a rendered-verdict negative control (J) first passed
  vacuously because the row body ran into the new section heading, fixed by
  ending the body at the paragraph.
- **Key decisions:** the sync fetches into a run-private ref with `--refmap=`
  and `--no-write-fetch-head` and moves a non-checked-out branch with a local
  ff-only `git fetch .`, keeping git's own branch-in-use check (covers a paused
  rebase). `handoff-repair` never releases the reservation; every refusal keeps
  it held and names where the edits are, and the root is touched only after the
  worktree is verified. A failed apply is reported, never rolled back.
- **Baseline (pre-phase mitigation):** before editing the broker:
  `test_merge_lock_broker.sh` 138/138, `test_merge_lock_concurrency.sh` 42/42,
  `test_merge_broker_rendered_verdicts.sh` 25/25. Final:
  260/260, 42/42, 37/37 (the additions are the new S/H cases and Tests 3–4).
- **Golden audit (post-phase mitigation):** every regenerated procedure golden
  and the two entry goldens were diffed hunk by hunk against the edit list; all
  hunks map to a numbered item or a change request; none unexplained.
- **Verification:** shellcheck clean except SC1091 source notices;
  `aitask_skill_verify.sh` OK; render 383/383, aitask-pick 209/209;
  resource admission 248/248 and stop 22/22; premise, run-project-command,
  reentry drift, banner contract (44/44), cross-repo planning (36/36), crash
  recovery pid anchor all pass; `check_links.py --build` SWEEP: PASSED. The
  pickrem/pickweb freshness checks pass only once the prerenders are committed
  (expected). Mutant controls for every new guard are recorded per change
  request above.
- **Documentation review:** `website/content/docs/development/merge-mutex.md`
  level=ok prose=ok reader=not-run(not-beginner) claims=ok;
  `website/content/docs/skills/aitask-pick/resource-admission.md` ok/ok/
  not-run(not-beginner)/ok; `website/content/docs/skills/aitask-pick/build-verification.md`
  ok/ok/not-run(not-beginner)/ok; `website/content/docs/workflows/crash-recovery.md`
  ok/ok/not-run(not-beginner)/ok; `aidocs/framework/task_premise_staleness.md`
  level=findings:1 prose=ok reader=not-run(untagged) claims=ok — finding "the
  page sets no `depth` field", disposition: left as it is (aidocs design docs
  sit outside the site's reader-level model; 35 of 36 aidocs/framework pages
  carry none). Excluded by the user as another session's work: the
  monitor/sitrep/benchmark docs. No page deleted or renamed.
- **Upstream defects identified:**
  - `.aitask-scripts/aitask_remote_drift_check.sh` — fetches `origin <b>` and
    then compares against the shared `origin/<b>`, so a narrowed
    `remote.origin.fetch` mapping or a concurrent fetch gives a stale verdict
    (the defect class `sync-target` avoids with a run-private ref).
  - `tests/test_skill_errexit_capture.sh` fails on
    `.claude/skills/aitask-web-merge/SKILL.md:216` (unmodified file, last
    committed 10 days ago) — pre-existing.
  - `.aitask-scripts/aitask_skill_rerender.sh remote` writes
    `task-workflow-remote*/related-task-discovery.md` (reached through the
    explore/fold closures) that `aitask_skill_verify.sh` reports as
    `PRERENDER_ORPHAN` — the two disagree about the headless closure (t2430
    deleted the files; every rerender re-creates them).
  - Step 9's archival path after a *successful* repair round has no defined
    commit of the repair edits before `cleanup`/`finish`, so they stay
    uncommitted in the shared root (pre-existing; `handoff-repair` covers only
    the in-flight exits).
