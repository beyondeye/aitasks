---
Task: t2486_fix_drift_check_stale_tracking_ref_and_related.md
Base branch: main
Output branch: main
---

# t2486 — Drift check reads a run-private ref; web-merge errexit capture

## Context

t2465's review found four separate pre-existing defects. **Scope decision (user,
at planning):** this task fixes **1** and **2**. Defects **3** and **4** become
two standalone follow-up tasks, created after the plan is approved (Step 7 below).

1. `aitask_remote_drift_check.sh` runs `git fetch origin <b>` and then reads the
   shared `origin/<b>`. With a narrowed `remote.origin.fetch` mapping, that fetch
   moves only FETCH_HEAD, so `origin/<b>` stays stale. A concurrent fetch can also
   move `origin/<b>` between the fetch and the read. Either way the check reports
   a wrong `UP_TO_DATE`. `aitask_merge_task.sh sync-target` (t2465) avoids this:
   it fetches into a run-private ref with `--refmap=` and `--no-write-fetch-head`.
2. `tests/test_skill_errexit_capture.sh` Test 4 fails (65/66, confirmed now) on
   `.claude/skills/aitask-web-merge/SKILL.md:216`:
   `git rm … ; echo "RM_RC:$?"`. Under `set -e` the `echo` never runs when the
   `git rm` fails.

Inbox note from t2466 (claimed, advisory): t2466 item 14 would also edit
`aitask_remote_drift_check.sh`, so whichever lands second must re-read the
script. Item 13 may absorb defect 4. Both points go to t2466 as a note (Step 8e).

## Implementation

### Pre-phase (risk mitigations)

- **prefix_control_19a.** Write Test 19a (step 4) **first** and run it against
  the pre-fix helper. Copy `.aitask-scripts/` from `HEAD` into the scratchpad
  with `git archive HEAD .aitask-scripts | tar -x -C <scratch>`, and point
  `HELPER` at that copy for one run. It must report `UP_TO_DATE`, which is the
  defect. If it does not, stop and redesign 19a before changing the helper.
  Record the output in Final Implementation Notes. The control is not committed.

### 1. `.aitask-scripts/aitask_remote_drift_check.sh` — fetch into a run-private ref

Follow `cmd_sync_target` in `.aitask-scripts/aitask_merge_task.sh:312-410`:

- Bind `DRIFT_RUN_REF="refs/aitask-drift/$$-$(date +%s)-$RANDOM"` and
  `remote_tmp=""` just before the fetch.
- Use one cleanup function, `_drift_cleanup`, that runs
  `git update-ref -d "$DRIFT_RUN_REF"` (`|| true`) and `rm -f` on `remote_tmp`
  when it is set. Install it with `trap _drift_cleanup EXIT` followed by
  `ait_archive_rearm_exit_trap`, the same pattern the script already uses. Install
  it **before** the fetch, so every exit after the fetch drops the private ref.
  Remove the later `trap 'rm -f "$remote_tmp"' EXIT` at line 251, which this
  function replaces.
- **Git compatibility (review concern 1).** Focal is a documented install path
  (`website/content/docs/installation/linux.md:86-88`, curl install). It keeps
  the stock Git 2.25.1, and `--no-write-fetch-head` arrived in 2.29. Both drift
  callers suppress `FETCH_FAILED`, so an unconditional flag would make the check
  silently inert there. Instead, add `_drift_fetch_head_flag`: it prints
  `--no-write-fetch-head` only when `git --version` parses as ≥ 2.29, using the
  integer major.minor compare from `afx_git_supports_negative_refspec`
  (`lib/artifact_fetch_exclusion.sh:69-82`). It is copied as a ~6-line local
  function, because sourcing that lib pulls in `registry_lock.sh`. On older or
  unparseable versions it prints nothing, and the fetch then writes FETCH_HEAD,
  exactly as the pre-fix helper did. The **comparison stays safe on every
  version**: `--refmap=` (git 2.1+) and the explicit `refs/heads/<b>:<private>`
  refspec mean only the private ref is read. No new minimum, no new protocol token.
- **Submodules (review concern 2).** Add `--no-recurse-submodules`. This is a
  superproject-only comparison, and an inherited `fetch.recurseSubmodules` /
  `submodule.recurse` with an unreachable submodule remote makes the fetch exit 1
  after it has already written the private ref, which would report
  `FETCH_FAILED` over a real drift.
- Change `_git_fetch_with_timeout` to run (still through `bounded_run.py --noninteractive`):
  `git fetch --quiet --no-tags --no-recurse-submodules --refmap= $(_drift_fetch_head_flag) origin "refs/heads/$BASE_BRANCH:$DRIFT_RUN_REF"`
  Expand the flag through an array (`fetch_flags+=(…)`), never an unquoted
  substitution. A remote with no such branch still exits non-zero, so it still
  reports `FETCH_FAILED`.
- **Missing fetched commit (review concern 4).** A bare `remote_tip=$(…)` exits
  the script under `set -e` before any verdict. Guard it as `cmd_sync_target`
  does:
  `remote_tip="$(git rev-parse --verify --quiet "${DRIFT_RUN_REF}^{commit}" 2>/dev/null || true)"`.
  An empty value reports `FETCH_FAILED`, exit 0. This is the defensive branch,
  and it never reads a shared ref in its place.
- **One local input (review concern 3).** Resolve the local side **once**, right
  after `remote_tip`:
  `local_tip="$(git rev-parse --verify --quiet "refs/heads/${BASE_BRANCH}^{commit}" 2>/dev/null || true)"`.
  An empty value (the branch was deleted mid-run) reports `LOCAL_BRANCH_MISSING`,
  exit 0. Then the ahead count is
  `git rev-list --count "${local_tip}..${remote_tip}"` and the remote file list
  is `git diff --name-only -z "${local_tip}...${remote_tip}"`. Both commits are
  bound, so a branch that moves between the two commands can no longer pair
  `AHEAD:<n>` with an empty file list, which would hide an `OVERLAP` under
  `strong-only`.
- Update the header comment, the `--help` text and the comment above the fetch.
  The helper never reads or writes `refs/remotes/origin/<b>`. It leaves
  FETCH_HEAD alone on git ≥ 2.29, writes it on older git (as before), and never
  reads it.
- Output protocol and exit codes are **unchanged**, so `remote-drift-check.md`'s
  classifier and its callers need no protocol edit.

### 2. Procedure prose that describes the old comparison

Two procedure docs say the helper compares `<branch>..origin/<branch>`. Change
that to "against the remote tip its own fetch writes to a run-private ref":
- `.claude/skills/task-workflow/remote-drift-check.md` (Notes, worktree bullet, ~line 138)
- `.claude/skills/task-workflow/merge-target-sync.md` (Notes, ~line 173)

The "local `origin/<branch>` may be arbitrarily old" sentences (~132, ~64) stay.
They are now true after every run, not only after an incomplete one, so adjust
the wording only if it reads as tied to the failure case.

These files are in the task-workflow render closure, so after editing:
- Run `bash tests/test_skill_render_task_workflow.sh` and regenerate the
  procedure goldens it flags, using the loop in that test
  (`tests/golden/procs/task-workflow/remote-drift-check-default.md`, and any
  `merge-target-sync` golden). Review the diff: it must be exactly the prose edit.
- Refresh the committed remote prerenders **only through the headless closures**
  (`aitask_skill_render.sh aitask-pickrem|aitask-pickweb --profile remote --agent claude|codex|opencode`).
  Do **not** use `aitask_skill_rerender.sh remote`: that is defect 3, and it
  would re-create the three `related-task-discovery.md` orphans.
- Run `./.aitask-scripts/aitask_skill_verify.sh`. It must pass, with no
  `PRERENDER_ORPHAN`.

### 3. `.claude/skills/aitask-web-merge/SKILL.md` §3c — errexit-safe status capture

Replace line 216 with:

```bash
rm_rc=0
git rm -r -f -q --ignore-unmatch -- .aitask-data-updated/ || rm_rc=$?
echo "RM_RC:$rm_rc"
```

The `RM_RC:0` prose below it is unchanged. Only the Claude tree has this line
(grep confirmed), and the file is not a template, so there is no golden.

### 4. Tests — `tests/test_remote_drift_check.sh`, new Test 19 (before the Summary)

Use the existing fixtures (`make_branch_mode_pair`, `mark_branch_mode`,
`write_plan_file`, `register_cleanup`):

Shared fixture for 19a–19g: in `local`, commit a change to
`.aitask-scripts/aitask_archive.sh` (which `write_plan_file` references), push
it, then `git reset --hard HEAD~1` and
`git update-ref refs/remotes/origin/<b> HEAD`, so the tracking ref is stale. The
expected verdict is the **exact** two lines
`AHEAD:1` / `OVERLAP:.aitask-scripts/aitask_archive.sh`, never just "some
verdict" (review concern 3).

Tests 19e–19g use one **PATH git wrapper** fixture: a `git` script in a scratch
bin dir, placed first on `PATH`, which `exec`s the real git, resolved with
`command -v git` before `PATH` changes. A mode env var selects the fault it
injects. Check first that `lib/bounded_run.py` runs `git` through `PATH` (it is
an argv exec). If it does not, inject at the `_git_fetch_with_timeout` seam.

- **19a: narrowed fetch mapping.** Set
  `remote.origin.fetch=+refs/heads/zz-none:refs/remotes/origin/zz-none`. Expect
  the exact `AHEAD:1` / `OVERLAP:…` output and exit 0.
- **19b: tracking ref never written. Uses a fresh shared fixture with the
  default mapping restored, not 19a's narrowed one.** The tracking ref is
  deliberately stale (the shared fixture's `update-ref`). After the run,
  `refs/remotes/origin/<b>` must still equal that stale commit, and the output
  must be the exact `AHEAD:1` / `OVERLAP:…`. Under the narrowed mapping, a
  regression that drops `--refmap=` would also leave the tracking ref alone, so
  it would pass. Only the default mapping makes git's opportunistic update
  advance the ref when `--refmap=` is missing.
- **19c: FETCH_HEAD preserved — modern-git path only.** Write a sentinel to
  `.git/FETCH_HEAD`, run, and compare. Gate on the **real** git:
  `_drift_fetch_head_flag` (sourced, or the same version parse) must print the
  flag. Otherwise print `SKIP 19c: git < 2.29 writes FETCH_HEAD by design` and
  record no assertion. On the old-git path FETCH_HEAD is overwritten by design,
  and 19e covers that path.
- **19d:** `git for-each-ref refs/aitask-drift` is empty after an `AHEAD` run
  and after an `UP_TO_DATE` run.
- **19e: old git (review concern 1).** This is the post-phase below.
- **19f: submodule recursion (review concern 2).** Build a superproject with a
  submodule and set `fetch.recurseSubmodules=on-demand` in `local`. The remote
  commit also bumps the submodule gitlink to a commit that exists only in the
  submodule's origin, and that origin is then made unreachable (`mv` its bare
  repo away). Expect the exact `AHEAD:1` / `OVERLAP:…` output, exit 0, and no
  leftover `refs/aitask-drift`.
- **19g: missing fetched commit (review concern 4).** Wrapper mode
  `fetch-noop`: for a `fetch` argv, exit 0 and write nothing. Expect exactly
  `FETCH_FAILED` and exit 0. A helper killed by `set -e` would print nothing and
  exit 1.
- **19h: the local branch moves between the count and the diff (review
  concern 3).** Wrapper mode `move-after-revlist`: after a real
  `rev-list --count`, run real `git update-ref refs/heads/<b> <remote tip>`.
  Expect the exact `AHEAD:1` / `OVERLAP:…` output. Without the single binding,
  the diff runs on the moved branch, lists nothing, and prints `NO_OVERLAP`.
  Verify that with a one-off control against an interim build that still reads
  `refs/heads/<b>` twice; record it in Final Notes, do not commit it.
- Attribution per assertion. 19a discriminates the original defect (pre-phase
  control). 19f, 19g and 19h each discriminate the review concern they name.
  19b, 19c and 19d pin the new contract. 19b discriminates a missing
  `--refmap=` (default mapping). 19c discriminates a missing
  `--no-write-fetch-head` on modern git, and also fails against the pre-fix
  helper, which wrote FETCH_HEAD.

### 5. Follow-up tasks for defects 3 and 4 (Step 7, after approval)

Create two standalone tasks with `aitask_create.sh --batch` (`issue_type: bug`,
`anchor: 2464`, labels `[task-workflow, skills]`). Each body carries the
diagnostic context from t2486 and what planning found:

- **Defect 3: headless-closure disagreement.** Root cause found here: profile
  `remote` serves both as the headless profile and as an ordinary render profile.
  Rendering a non-headless skill (explore, fold) under `remote` writes its
  closure, including `task-workflow-remote*/related-task-discovery.md`, into the
  committed headless prerender dirs. `aitask_skill_rerender.sh remote` does this
  for every local `*-remote-` dir, and so does a plain stub render.
  `aitask_skill_verify.sh` counts only the `prerender_for_headless` closures,
  untracked files included. Design options to decide there:
  - the rerender driver renders only the headless closures for a headless profile;
  - the verifier accepts untracked files that some legitimate closure renders;
  - a shared target-set helper used by both.
- **Defect 4: commit a successful repair round before cleanup/finish.** Point it
  at `merge-broker.md` `## Re-entry — release decision` (the archival row after a
  passing re-run) and at t2466 item 13.

Final Implementation Notes record one more **upstream defect** for Step 8b
(review concern 1 applies there too): `aitask_merge_task.sh` `sync-target`
(lines 393 and 455) and `aitask_web_merge.sh` `fetched_ref_sha` (line 340) pass
`--no-write-fetch-head` unconditionally. On Focal's Git 2.25.1, "Sync now" and
the web-merge verification therefore always fail. They fail visibly, unlike the
drift check, but they still fail.

### 6. Step 9

Current-branch mode, with no separate branch: commit, then archive per
task-workflow Step 9.

### Post-phase (risk mitigations)

- **old_git_compat_test** (Test 19e; this replaces the earlier fail-closed
  design, per review concern 1). Wrapper mode `old-git`:
  - `git --version` prints `git version 2.25.1`;
  - any argv containing `--no-write-fetch-head` exits 129 with git's
    "unknown option" message;
  - everything else goes to the real git.

  On the shared AHEAD fixture, with the **default** mapping and a stale tracking
  ref (as in 19b), assert:
  - the exact output `AHEAD:1` / `OVERLAP:.aitask-scripts/aitask_archive.sh`
    and exit 0: the user still gets a drift verdict, not a silent `FETCH_FAILED`;
  - no `refs/aitask-drift/*` ref is left;
  - `refs/remotes/origin/<b>` still holds the stale commit: `--refmap=` is
    honoured on the fallback path too, and the comparison never fell back to the
    shared ref.

  FETCH_HEAD **is** rewritten on this path, by design. Assert that it now names
  the remote tip, which proves the fallback fetch really ran without the flag,
  and that the verdict is still the exact overlap.

  Also run the `UP_TO_DATE` case under the same wrapper. Add a unit check of
  `_drift_fetch_head_flag` over these versions:
  - `2.28.0` → empty;
  - `2.29.0` → the flag;
  - `3.0` → the flag;
  - an unparseable string → empty.

## Verification

- `bash tests/test_remote_drift_check.sh`: all pass, including Test 19.
- `bash tests/test_task_workflow_reentry_drift.sh`, `bash tests/test_plan_approved_marker_drift.sh`, `bash tests/test_plan_paths_seam.sh`: still pass.
- `bash tests/test_skill_errexit_capture.sh`: 66/66.
- `bash tests/test_skill_render_task_workflow.sh`: green after regenerating goldens.
- `./.aitask-scripts/aitask_skill_verify.sh`: passes.
- `shellcheck .aitask-scripts/aitask_remote_drift_check.sh`
- Manual run against this repo: `./.aitask-scripts/aitask_remote_drift_check.sh main <plan>` → a valid verdict, and `git for-each-ref refs/aitask-drift` is empty afterwards.

## Risk

### Code-health risk: low
- The helper no longer refreshes `refs/remotes/origin/<b>` as a side effect. A user who relied on the drift check to update `git status`'s "behind by N" sees a stale count until their next fetch or pull. The verdict itself is now correct. · severity: low · → mitigation: none (accepted; documented in the helper's header)
- On git < 2.29 (Focal's stock 2.25.1, a documented install path) `--no-write-fetch-head` does not exist. The version gate omits it there, so the fetch writes FETCH_HEAD as the pre-fix helper did. The comparison still reads only the private ref. Risk: a wrong version parse sends the flag to an old git, which reports a silent `FETCH_FAILED`. An unparseable version therefore omits the flag. · severity: low · → mitigation: inline post-phase old_git_compat_test
- New fault paths (submodule recursion, a fetch that writes no ref, a local branch moving mid-run) each change a verdict. Each is pinned by its own test (19f, 19g, 19h). · severity: low · → mitigation: none (covered by step 4 tests)
- Refreshing the committed remote prerenders through the wrong driver would re-create the defect-3 orphans. The plan renders only the headless closures, and `aitask_skill_verify.sh` gates it. · severity: low · → mitigation: none (handled in step 2)

### Goal-achievement risk: low
- Test 19a discriminates only if git's narrowed-mapping fetch really leaves `origin/<b>` stale. If the pre-fix helper does not report `UP_TO_DATE`, the test proves nothing about the defect. · severity: low · → mitigation: inline pre-phase prefix_control_19a

### Planned mitigations
- timing: pre-phase | name: prefix_control_19a | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: goal-achievement — Test 19a may not discriminate | desc: Run Test 19a against the pre-fix helper first; it must report UP_TO_DATE
- timing: post-phase | name: old_git_compat_test | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: code-health — git < 2.29 compatibility | desc: Test 19e: an old-git wrapper (2.25.1, rejects --no-write-fetch-head) still yields the exact AHEAD/OVERLAP verdict, leaves no private ref and does not touch origin/<b>; plus a unit check of _drift_fetch_head_flag

(Reassessed with both inline phases in place: code-health low, goal-achievement low.)

## Post-Review Changes

### Change Request 1 (2026-12-13)
- **Requested by user:** (a) cancellation: a fetch still running under `bounded_run.py` could write the private ref after the EXIT trap deleted it (blocking); (b) 19c was gated on the helper's own version detector, so a detector regression skipped it (follow-up); (c) the `EXTRACT_FAILED` prose claimed it always precedes the fetch, but a scan failure after `AHEAD:<n>` is post-fetch (follow-up).
- **Changes made:** (a) the fetch runs as a direct background child (`FETCH_PID`) that is waited on; INT/TERM/HUP traps (`_drift_on_signal`) forward the signal, wait until `bounded_run.py` has reaped its process group, then delete the ref and exit 128+n. Tests 19i (SIGTERM mid-fetch) and 19j (a TERM-ignoring fetch that writes the ref late). (b) 19c is gated on `git fetch -h` listing `write-fetch-head`. (c) `remote-drift-check.md` separates the pre-fetch no-Python case from the post-fetch scan failure; golden and remote prerenders regenerated.
- **Files affected:** `.aitask-scripts/aitask_remote_drift_check.sh`, `tests/test_remote_drift_check.sh`, `.claude/skills/task-workflow/remote-drift-check.md`, `tests/golden/procs/task-workflow/remote-drift-check-default.md`, the three `task-workflow-remote*/remote-drift-check.md` prerenders.
- **Concern resolutions:** (c) fixed in `remote-drift-check.md` (procedure, not a doc-guide page).

### Change Request 2 (2026-12-13)
- **Requested by user:** a signal between `… &` and `FETCH_PID=$!` found no PID, skipped the wait and deleted the ref too early (blocking).
- **Changes made:** `DRIFT_LAUNCHING` marks the launch window; a signal in it is recorded (`DRIFT_PENDING_SIG`, first wins) and replayed once the PID is bound. The handler's `kill -0` poll loop was replaced by a single `wait` (signals are ignored there, so it cannot be interrupted, and a poll could spin on a recycled PID). Test 19k: a scratch copy of the helper signals itself right before `FETCH_PID=$!`.
- **Files affected:** `.aitask-scripts/aitask_remote_drift_check.sh`, `tests/test_remote_drift_check.sh`.

### Change Request 3 (2026-12-13)
- **Requested by user:** 19k could signal before the TERM-ignoring fixture had armed its trap, killing the fixture itself (blocking).
- **Changes made:** the injected line polls (bounded) for the wrapper's started marker, written after `trap '' TERM`, before signalling; `FETCH_PID` stays unassigned throughout.
- **Files affected:** `tests/test_remote_drift_check.sh`.

## Final Implementation Notes
- **Actual work done:** Defect 1: `aitask_remote_drift_check.sh` fetches `refs/heads/<b>` into a run-private `refs/aitask-drift/<pid>-<time>-<rand>` with `--no-tags --no-recurse-submodules --refmap=` and, on git ≥ 2.29 only, `--no-write-fetch-head`; it binds `remote_tip` / `local_tip` once (both guarded), never reads or updates `origin/<b>`, and removes the private ref on every exit, including signal-driven cancellation (wait for the fetch first, launch window covered). Output protocol and exit codes are unchanged. Defect 2: `aitask-web-merge/SKILL.md` §3c captures `git rm`'s status with `|| rm_rc=$?`. Procedure prose in `remote-drift-check.md` and `merge-target-sync.md` updated; golden and the six committed remote prerenders refreshed through the pickrem/pickweb headless closures only. Tests 19a–19k added to `tests/test_remote_drift_check.sh`.
- **Deviations from plan:** Defects 3 and 4 were planned as two new tasks. Defect 3 already had an owner, in-flight **t2493** (same root cause), so no duplicate was created; defect 4 became **t2507**. Post-review rounds added the cancellation design (Change Requests 1–3).
- **Issues encountered:** Pre-phase control `prefix_control_19a`: the pre-fix helper reported `UP_TO_DATE` (rc 0) under a narrowed `remote.origin.fetch`, reproducing the defect; with the default mapping it reported the drift but advanced `origin/<b>`. Mutant controls (each in a scratch copy) were each caught by their targeted assertions: pre-fix helper (19a, 19b, 19e×3, 19f, 19g, 19h); no `--refmap=` (19b, 19e tracking); no `--no-recurse-submodules` (19f); unguarded `remote_tip` (19g); diff on `refs/heads/<b>` (19h); unconditional flag (19e×3); flag never passed (19c); detector returns empty (19c); no signal traps (19i, 19j×2, 19k×2); no wait before exit (19j×2, 19k×2); no launch-window deferral (19k×2). One live run returned `FETCH_FAILED` from a transient 10s network timeout; repeated runs returned `UP_TO_DATE` with no leftover ref.
- **Key decisions:** Old git (Focal 2.25.1) keeps a working check: the version gate omits `--no-write-fetch-head` there and FETCH_HEAD is written as before but never read; an unparseable version also omits it (a flag old git rejects would turn the check into a silent `FETCH_FAILED`). Remote prerenders must be refreshed with `aitask_skill_render.sh aitask-pickrem|aitask-pickweb --profile remote`, never `aitask_skill_rerender.sh remote` (t2493). The handler ignores further signals while it reaps; `bounded_run.py`'s SIGKILL escalation bounds that wait.
- **Documentation review:** No documentation changed (no task-owned page under `website/content/docs/` or `aidocs/`); nine dirty pages from other sessions were excluded by the user.
- **Upstream defects identified:**
  - `.aitask-scripts/aitask_merge_task.sh:393,455 — sync-target passes --no-write-fetch-head unconditionally, so "Sync now" always fails on git < 2.29 (Ubuntu Focal's 2.25.1, a documented install path)`
  - `.aitask-scripts/aitask_web_merge.sh:340 — fetched_ref_sha passes --no-write-fetch-head unconditionally, so web-merge's remote verification always fails on git < 2.29`
  - `.aitask-scripts/aitask_skill_rerender.sh — a remote rerender re-creates task-workflow-remote*/related-task-discovery.md (PRERENDER_ORPHAN); owned by t2493`
  - `.claude/skills/task-workflow/merge-broker.md — the archival row after a successful repair round leaves the repair edits uncommitted in the root; owned by t2507`
