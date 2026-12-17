---
Task: t2542_1_merge_publish_protocol_recovery_sync.md
Parent Task: aitasks/t2542_merge_workspace_publish_without_clean_root.md
Sibling Tasks: aitasks/t2542/t2542_2_*.md, aitasks/t2542/t2542_3_*.md, aitasks/t2542/t2542_4_*.md
Archived Sibling Plans: aiplans/archived/p2542/p2542_*_*.md
Base branch: main
Output branch: main
---

# t2542_1 — publish protocol, recovery, `sync-target`

The design is in the parent plan,
`aiplans/p2542_merge_workspace_publish_without_clean_root.md`. This child
implements its sections **Publish protocol**, **Index validation**, **Overlap
check**, **Recovery**, **Rollback** and **When the user must decide**, and moves
the checked-out case of `sync-target` onto them. Read those sections first; the
steps below say what to build and in which order. They do not restate every rule.

## Step 0 — decision gate: `[publish_protocol_spike]` (before any broker change)

Work in scratch repos under the session's TMPDIR. Keep the scripts; they become
the base of `tests/test_merge_publish_crash.sh`.

1. **Checkout safety.** Fix each candidate as an exact sequence of locks and
   commands **before** running it:
   - (a) `index.lock` only: the control, expected to fail;
   - (b) `index.lock` + `HEAD.lock`: known not to publish at all, because
     `update-ref` on the checked-out branch also needs `HEAD.lock`;
   - any (b) variant that releases `HEAD.lock` at a fixed point counts as a new
     candidate.

   Harness for the user's `git switch <B>` (with `B` at `X`, and `B` elsewhere):
   - raise `core.filesRefLockTimeout`, so the switch waits on `HEAD.lock`;
   - `SIGSTOP` the switch once its index is written and `index.lock` is gone;
   - remove the harness's own `HEAD.lock` before the publisher starts;
   - `SIGCONT` the switch at every point where the candidate releases a lock,
     and once more after the candidate completes.

   Run the same cases at the default lock timeout. A candidate passes only with
   **both** of these:
   - **Progress**: in an uncontended dirty root it publishes a real `X` → `M`,
     and every unrelated edit stays byte-identical.
   - **Safety**: in every interleaving, either no merge content ends up staged
     on any branch other than the target, or the candidate parks before any
     mutation.

   A park caused by a lock the harness still holds is **not** a pass.
2. **Other probes**, each run in a scratch repo:
   - kill inside `read-tree`;
   - rollback to `X`;
   - a hard-linked `index.lock` against a concurrent `git commit`;
   - flagged files;
   - plain `read-tree -m X M` refuses once the work tree is at `M`, while
     `read-tree -i -m X M` succeeds for modified, added, deleted and
     file ↔ directory paths;
   - index validation catches a corrupted unrelated entry;
   - the writer flock is inherited through `pass_fds` (scratchpad pattern):
     SIGKILL the publisher during a slow smudge filter and during a
     `filter.<x>.process` helper. Recovery must answer `WRITER_ACTIVE` until the
     last writer exits.
3. **Stop rules.**
   - No candidate passes both checkout criteria: stop. Change nothing in the
     broker, keep the clean-root landing, and write the evidence into this plan's
     Final Implementation Notes. Then ask the user for a scope decision: should
     the dirty-root requirement stay? t2542_2-4 stay blocked.
   - A writer escapes the flock: stop and re-plan.
   - Never add a process registry, an orphan killer, or coordination of ordinary
     git commands.
4. Record the passing candidate's exact lock sequence here. Step 2 of the
   protocol uses it.

## Step 1 — `lib/merge_publish.py`

New `.aitask-scripts/lib/merge_publish.py`. A Python CLI invoked by the broker
through `resolve_python`; it loads everything up front. It has five parts.

1. **State helpers.** Everything lives under `<git-common-dir>/aitask-merge/`.
   Each write goes to a temp file, then fsync, then rename. The files:
   - journal `publish.json`, with phases `intent`, `checked`, `tree_begin`,
     `tree_done`, `complete`, plus the `lock_lost` flag;
   - receipt `published/<task>.json`;
   - `writer.flock`;
   - `rollback/<nonce>/` and `original/<nonce>/`.
2. **The `publish` command**, following protocol steps 0-6:
   - **Writer flock.** Take it (bounded wait, else `WRITER_ACTIVE`). Every
     mutating git child inherits it through `pass_fds` and runs with
     `-c core.fsmonitor=false -c gc.auto=0 -c maintenance.auto=false` and
     `GIT_OPTIONAL_LOCKS=0`.
   - **Intent.** Journal `intent`, with nothing about the index.
   - **Locks.** Take the validated locks with `os.link` of a marker file;
     bounded retry, else `ROOT_LOCKED`.
   - **Checks, in this order:**
     1. `TARGET_NOT_CHECKED_OUT` or `PREFLIGHT_FOREIGN_WORKTREE`;
     2. `NOT_FAST_FORWARD`;
     3. tip is exactly `X`, else `TARGET_ADVANCED` (a matching receipt answers
        `PUBLISHED` instead);
     4. `ROOT_BUSY:<op>`;
     5. `ROOT_OVERLAP:<paths>` (tracked check plus the `lstat` walk table);
     6. the approval-cutoff hook (a no-op for `sync-target`; filled in by
        t2542_2).
   - **`checked`.** Journal the index evidence plus each affected path's
     original type, executable bit and raw fingerprint, and whether its raw
     bytes equal `X`'s blob (`--no-filters`). Where they do not, save and fsync
     a copy of the original into `original/<nonce>/` first.
   - **Temp index.** Run `read-tree -m -u X M` on a temp index, then validate
     it. A failure triggers Rollback and answers `PUBLISH_FAILED:<reason>`.
   - **Ref.** `update-ref` CAS from `X` to `M`. A failure triggers Rollback and
     answers `TARGET_ADVANCED`.
   - **Finish.** `os.replace` the index and fsync the directory. Write the
     receipt, then journal `complete`, all before unlocking. Then unlock, clear
     the journal and release the flock.
   - **After the CAS.** Re-list the worktrees and report
     `FOREIGN_CHECKOUT:<path>` if any has the target checked out.
   - **Signals.** Hold back INT, TERM and HUP during steps 4-6.
3. **The `recover` command.** It runs under the broker mutex and takes the
   writer flock first. It applies, in order:
   - rules 1-2, which depend on the journal alone;
   - three preconditions: unbroken lock, same checkout, no operation in
     progress;
   - rules 3-6, with the rule 4 rebuild `read-tree -i -m X M` followed by
     validation.

   Anything else answers `RECOVERY_NEEDS_USER:<reason>` with the evidence and a
   token.
4. **The `resolve` command**, `accept | forward | back | keep-reversal` with
   `--expect <token>`. Before acting:
   - mark `lock_lost`;
   - retake the lock;
   - re-read the evidence and re-check the token.

   Then apply the allowed-when table. `accept` is refused with
   `ACCEPT_UNSAFE:staged_reversal:<paths>` when a staged reversal exists; the
   refusal names the `git restore --staged -- <paths>` remedy.
5. **Rollback.**
   - Move each path aside, then judge it against the provable-case table.
     Writes use a temp file plus `os.link`.
   - Anything not provable is kept and reported as `work_tree_ambiguous`,
     naming its backup and saved original.
   - Backups are never deleted.

## Step 2 — broker wiring (`aitask_merge_task.sh`)

- Add `recover-publish [--resolve <r> --expect <token>]`.
- Every verb that takes the mutex runs recovery first. While a journal is
  pending, any verb that would publish answers `RECOVERY_NEEDS_USER`.
- `status` reports a pending journal.
- `force-release` refuses to free the mutex while a journal is pending.
- `sync-target`, case where the branch is checked out in the root. Keep today's
  order:
  1. read `X`;
  2. `SYNC_UP_TO_DATE`;
  3. `SYNC_DIVERGED:<X>:<remote>` unless `X` is an ancestor of the remote tip;
  4. only then publish the remote tip as `M`.

  This replaces the `DIRTY_TREE` refusal (~line 449). The case where the branch
  is not checked out keeps `git fetch .` byte-for-byte.
- Add the new verdicts to the `_VERDICTS_*` block.
- Test seams: one named kill point per protocol step, reachable only with the
  `.ait_merge_test_seams` marker.

## Step 3 — docs and goldens

- `merge-target-sync.md`: the checked-out case now publishes.
- `merge-broker.md`: one row per new verdict, and the recovery-ladder step for
  `recover-publish`.
- Regenerate the goldens and run `aitask_skill_verify.sh`.

## Verification

New `tests/test_merge_publish.sh`, new `tests/test_merge_publish_crash.sh`, and
sync cases in `tests/test_merge_lock_broker.sh`. Parent-plan Verification items
covered here:

- survival;
- no false refusal;
- refusal;
- writer quiescence;
- rollback ownership;
- target freshness;
- sync divergence: the S3 case unchanged, then S3 rerun with `release` checked
  out in a dirty root; also a direct `NOT_FAST_FORWARD`;
- deterministic checkout race;
- rollback cases (exec bit; CRLF with the saved copy byte-identical to the
  original; symlink; file ↔ directory);
- crash;
- completion;
- roll-forward;
- lost lock, incomplete phases;
- lost lock, journal-only phases;
- resolutions, then the next commit;
- checkout identity;
- races;
- controls;
- macOS SKIPs.

Suites:

- `bash tests/test_merge_lock_broker.sh`
- `bash tests/test_merge_lock_concurrency.sh`
- `bash tests/test_merge_broker_rendered_verdicts.sh`
- `bash tests/test_skill_render_task_workflow.sh`
- `./.aitask-scripts/aitask_skill_verify.sh`
- `shellcheck .aitask-scripts/aitask_merge_task.sh`
- the new tests once through `tests/run_shell_test.sh`

## Risk

### Code-health risk: high
- The publish writes the root's index, work tree and target ref while other sessions work there · severity: high · → mitigation: inline pre-phase publish_protocol_spike

### Goal-achievement risk: high
- The checkout gate may show that no Git-native lock is safe; the goal then goes back to the user · severity: high · → mitigation: inline pre-phase publish_protocol_spike (decision gate)

### Planned mitigations
- timing: pre-phase | name: publish_protocol_spike | type: test | priority: high | effort: low | inline_risk: low | added_complexity: low | addresses: a publish protocol bug could lose root edits or revert a merge | desc: the checkout-safety gate, then the unproven publish and recovery steps; stops this child if the gate fails
