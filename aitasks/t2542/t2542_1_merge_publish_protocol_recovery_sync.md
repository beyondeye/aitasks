---
priority: high
effort: high
depends: []
issue_type: feature
status: Implementing
labels: [task-workflow, git, worktree, merge-broker]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2542
created_at: 2026-12-18 00:00
updated_at: 2026-12-28 15:21
artifacts:
  - handle: art:t2542.1-spikebundle
    kind: spike_bundle
    name: "Publish protocol spike: scripts and results"
---

## Context

Parent t2542: unrelated uncommitted work on the root's checked-out branch must never block a
worktree merge. The merge, verification and repairs move to a broker-owned clean worktree; the
root is touched only by a short, journaled **publish** of the verified commit `M` onto the
target tip `X`. This child builds the publish protocol itself, its crash recovery, and moves
the one user-facing caller that needs it today: `sync-target` on a branch the root has checked
out (today's `DIRTY_TREE` refusal, `aitask_merge_task.sh` ~line 449).

**Full design: `aiplans/p2542_merge_workspace_publish_without_clean_root.md`** — sections
"Findings", "Publish protocol", "Recovery", "Rollback", "Index validation", "Overlap check",
"Verification". Read them before starting; this description only lists this child's slice.

## DECISION GATE — run first, before any broker change

Pre-phase mitigation `[publish_protocol_spike]` (parent plan, "Pre-phase"). In scratch repos:

1. **Checkout safety.** An ordinary `git switch <B>` in the root writes the index and releases
   `index.lock` *before* it changes HEAD, then retries `HEAD.lock` for
   `core.filesRefLockTimeout` (100 ms default). A publisher can pass every check in that gap and
   leave the merge staged on `B` (reproduced in review). Test exact, pre-fixed candidates:
   (a) `index.lock` alone (control, expected to fail);
   (b) `index.lock` + `HEAD.lock` — known NOT to publish at all as written, because
   `update-ref` on the checked-out branch also logs to HEAD and needs `HEAD.lock`; a variant
   that releases `HEAD.lock` at a fixed point is its own candidate.
   A candidate passes only if it passes BOTH:
   - **Progress:** uncontended dirty root (unrelated modified/staged/untracked edits) → publishes a
     real X→M change, unrelated edits byte-identical;
   - **Safety:** every forced interleaving, at forced and default lock timeout → completes with no
     merge content staged on any branch other than the target, or parks before changing any
     file, index entry or ref.
   **Fixture-free entry (required):** stall the switch with a raised lock timeout, `SIGSTOP` it
   after it wrote its index and released `index.lock`, REMOVE the harness `HEAD.lock` before the
   publisher starts, and `SIGCONT` the switch at every point the candidate releases any lock
   before completing (and once after). Parking on a harness-held lock counts as no result.
2. The other unproven protocol details: kill inside `read-tree`; rollback to `X`; a hard-linked
   `index.lock` seen by a concurrent `git commit`; flagged files; `read-tree -i -m X M` rebuild
   (plain `-m` refuses once the work tree is at M) + validation catching a corrupted unrelated
   entry; the **writer flock** inherited via `pass_fds` (SIGKILL the publisher during a slow
   smudge filter and during a `filter.<x>.process` helper → recovery says `WRITER_ACTIVE` until
   the last writer exits).

**Stop rules:** no candidate passes both parts → STOP: implement nothing, keep the existing
clean-root landing path, report the evidence and return the dirty-root requirement to the user
for a scope decision (t2542_2-4 stay blocked). A writer escapes the flock → stop and re-plan.
Never add a process registry, an orphan killer, or coordination of ordinary git commands.
Keep the spike scripts as the base of `tests/test_merge_publish_crash.sh`.

## Key Files to Modify (only if the gate passes)

- NEW `.aitask-scripts/lib/merge_publish.py` — journal (`<git-common-dir>/aitask-merge/publish.json`,
  phases intent/checked/tree_begin/tree_done/complete, temp+fsync+rename), publish receipt
  (`published/<task>.json`), writer flock (`writer.flock`, fd passed via `pass_fds`; children run
  with `core.fsmonitor=false gc.auto=0 maintenance.auto=false`), lock creation by `os.link` of a
  marker file, step-3 checks (target checked out in root → else `TARGET_NOT_CHECKED_OUT` /
  `PREFLIGHT_FOREIGN_WORKTREE`; `X` ancestor of `M` → else `NOT_FAST_FORWARD`; tip exactly X → else
  `TARGET_ADVANCED`, receipt → `PUBLISHED`; `ROOT_BUSY`; `ROOT_OVERLAP`; approval cutoff hook
  last), `checked` evidence incl. original type/exec bit/raw fingerprint and a **saved copy of
  original bytes** for paths whose raw bytes differ from X's blob (`--no-filters`), temp-index
  `read-tree -m -u X M`, index validation, CAS `update-ref`, `os.replace` index, receipt +
  `complete` before unlock; post-CAS `FOREIGN_CHECKOUT` report; Rollback (move-aside, provable
  cases only, otherwise `work_tree_ambiguous`); recovery rules 1-6 with preconditions.
- `.aitask-scripts/aitask_merge_task.sh` — `recover-publish [--resolve accept|forward|back|keep-reversal --expect <token>]`;
  `sync-target` checked-out case uses publish (keeps `SYNC_UP_TO_DATE`, `SYNC_DIVERGED` ahead of
  any mutation; the not-checked-out case keeps `git fetch .` unchanged); `_VERDICTS_*` block;
  `status` reports a pending journal; `force-release` refuses to free the mutex over one;
  every mutex-taking verb runs recovery first.
- `.claude/skills/task-workflow/merge-target-sync.md`; rows + recovery-ladder step in
  `.claude/skills/task-workflow/merge-broker.md` (one documented row per new verdict —
  `tests/test_merge_broker_rendered_verdicts.sh` enforces it); regenerate goldens.

## Reference Files for Patterns

- `.aitask-scripts/scratchpad/scratchpad_app.py` — `_sp_acquire_holder` (flock LOCK_EX|LOCK_NB),
  `_sp_spawn_store` (`Popen(..., pass_fds=(holder_fd,), start_new_session=True)`).
- `.aitask-scripts/lib/merge_lock.sh`, `lock_holder_liveness`, `lib/bounded_run.py`,
  `resolve_python`; broker test seams gated by the `.ait_merge_test_seams` marker file.
- `tests/test_merge_lock_broker.sh` — `new_repo`, `broker`, `spawn_anchor`, `enable_seams`,
  sync fixtures `new_sync_repo`/`advance` and Cases S1-S3 (~line 740-812).

## Verification

New `tests/test_merge_publish.sh` and `tests/test_merge_publish_crash.sh`; sync cases in
`tests/test_merge_lock_broker.sh`. Parent plan "Verification" bullets that belong here:
survival, no false refusal, overlap refusals, writer quiescence, rollback ownership, target
freshness, **sync divergence** (Case S3 unchanged + rerun with `release` checked out in a dirty
root → `SYNC_DIVERGED`, nothing touched; direct publish of a diverged M → `NOT_FAST_FORWARD`),
deterministic checkout race, rollback cases (exec bit; CRLF ambiguous with saved copy
byte-identical to the original; symlink; file↔directory), crash at every step and inside
`read-tree`, completion, roll-forward, lost-lock incomplete vs journal-only phases, resolutions
followed by a next-commit tree check, checkout identity, races, negative controls, macOS SKIPs.
Suites: `tests/test_merge_lock_broker.sh`, `tests/test_merge_lock_concurrency.sh`,
`tests/test_merge_broker_rendered_verdicts.sh`, `tests/test_skill_render_task_workflow.sh`,
`./.aitask-scripts/aitask_skill_verify.sh`, `shellcheck`; new tests once through
`tests/run_shell_test.sh`.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2510_4** id=2026-12-24T17:09:44Z.fd7cbbd58c3f34087f221870 from=t2510_4 from_verified=yes at=2026-12-24T17:09:44Z base=b785f720f09ca4da8927259a6307a7eb6e7f72c0 base_branch=main dirty=yes host=omg16
>
> | Advisory, from t2510_4 (landed as b785f720f on main). It changed `.aitask-scripts/aitask_merge_task.sh`, `lib/merge_lock.sh`, `lib/stale_lock.sh` and `aitask_task_worktree.sh`, so line numbers and some assumptions about them may be out of date. Please check against the code.
> | 
> | - `begin --in-worktree <path>` exists. It takes a registered worktree that is on the output branch, proves it again after the wait for the mutex, never switches its HEAD, and merges `refs/heads/<branch>`.
> | - Every reservation now records `merge_mode` (`root` / `linked`) and `merge_dir` (absolute path, always set). `abort`, `handoff-repair` and `force-release` enter and prove that recorded checkout, whatever directory they are called from. A record with neither field is accepted only from the main checkout on the recorded output branch.
> | - A repeated `begin` on a linked reservation must name the same directory, source and output branch; otherwise exit 2, and the reservation stays held.
> | - `aitask_task_worktree.sh remove --merged-into <branch>` exists: it deletes the task branch with `branch -d` from the worktree holding `<branch>`. The broker's `cleanup` passes it for linked merges. `cleanup --branch <ref>` must equal the recorded source.
> | - A relative `AITASKS_LOCK_DIR` / `TMPDIR` is now resolved against the main checkout in `ait_lock_dir`, so all worktrees share one mutex.
> | - A detached merge workspace is not supported by `--in-worktree`: the worktree must have the output branch checked out.

> **👁 note:read** id=2026-12-27T08:22:47Z.656280ca264dbe417d1f5f54 by=t2542_1 at=2026-12-27T08:22:47Z mode=explicit ids=2026-12-24T17:09:44Z.fd7cbbd58c3f34087f221870
