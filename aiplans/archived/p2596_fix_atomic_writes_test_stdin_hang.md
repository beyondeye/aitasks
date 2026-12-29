---
Task: t2596_fix_atomic_writes_test_stdin_hang.md
Base branch: main
Output branch: main
plan_verified: []
---

# Plan: t2596 — stop the atomic-writes test from hanging on stdin

## Context

`tests/test_atomic_task_file_writes.sh` hangs forever when its stdin is an open
pipe or socket (a parallel `xargs` runner, an agent's background job). It stops
in the case `aitask_projects.sh: registry rewrite`.

The same lines have two more problems, both in the check "an existing registry's
mode survives a rewrite":

- When stdin is empty the test finishes, but no rewrite happens, so the check
  tests nothing.
- The check expects 640. A writer that loses the old mode falls back to
  `0666 & ~umask`, which **is** 640 under umask 027 (and 026, 036, 037, …). There
  the check would pass even with a broken writer.

Measured on 2026-12-29 with a scratch registry:

| Call | stdin | Result |
|---|---|---|
| whole test, today | open pipe | rc 124 (timeout), stops at the registry case |
| `add <root>` | open pipe | returns 0, does not read stdin |
| `remove alpha` | `/dev/null` | prints "Aborted", same inode, `alpha` still there |
| `remove alpha --force` | open pipe | returns 0, new inode, `alpha` gone, mode kept |

So:

- The call that waits is `remove alpha` (line 603), not `add` as the task's
  Origin section says. `cmd_remove` asks "Remove 'alpha' from registry? [y/N]"
  (`.aitask-scripts/aitask_projects.sh:456-467`), and the test hides the question
  with `>/dev/null 2>&1`.
- `< /dev/null` is the wrong fix: the empty answer counts as "no", and the
  registry is not rewritten.
- The task asks whether `add` should read stdin in a non-interactive call. It
  does not read it, so `aitask_projects.sh` needs no change.
- A search of `tests/*.sh` found no other unforced `remove` that leaves stdin
  open: the others feed their answer on purpose.

## Files to change

- `tests/test_atomic_task_file_writes.sh`

## Implementation

1. In `tests/test_atomic_task_file_writes.sh`, section "1. mode" of the registry
   case (lines 602-605), replace

   ```bash
   chmod 640 "$reg"
   AITASKS_PROJECTS_INDEX="$reg" "$PROJECTS_SH" remove alpha >/dev/null 2>&1
   assert_eq "projects: an existing registry's mode survives a rewrite" \
       "640" "$(file_mode "$reg")"
   ```

   with

   ```bash
   # 740, not 640: a writer that loses the mode falls back to 0666 & ~umask, which
   # is 640 under umask 027. It never has an execute bit, so 740 always differs.
   chmod 740 "$reg"
   # --force: without it `remove` waits for an answer on stdin, and an empty stdin
   # counts as "no", which leaves the registry unwritten. The two asserts before
   # the mode check prove that a rewrite really happened.
   rm_rc=0
   AITASKS_PROJECTS_INDEX="$reg" "$PROJECTS_SH" remove alpha --force >/dev/null 2>&1 || rm_rc=$?
   assert_eq "projects: remove --force succeeds" "0" "$rm_rc"
   assert_eq "projects: the removed entry is gone from the registry" "no" \
       "$(grep -q 'name: alpha' "$reg" && echo yes || echo no)"
   assert_eq "projects: an existing registry's mode survives a rewrite" \
       "740" "$(file_mode "$reg")"
   ```

   - Mode 740 was chosen over `umask 022` in a subshell around the removal. Both
     make the kept mode differ from the fallback. 740 does it for every umask and
     needs no subshell, and it also differs from `mktemp`'s 0600.
   - `|| rm_rc=$?` is needed because the file runs under `set -e`: a failing
     `remove` would otherwise end the test with no FAIL line and no summary.
   - "Gone" cannot pass because `alpha` was never there: `remove` exits non-zero
     for a name that is not registered, so the rc check covers that. A missing
     registry file is caught by the mode check.
   - The two residue checks that follow now also cover the temp file of this
     rewrite.

   The comments carry no task ID (CLAUDE.md, "Commit Message Format").

2. Commit as `test: ... (t2596)`, then follow **Step 9 (Post-Implementation)** of
   the shared workflow: archive t2596, which also cleans up the merged t2668.

**Not changed here:** `tests/test_atomic_write_sh.sh` also starts from mode 640, in
the fixtures at line 92 (checked at line 94) and line 336 (checked at line 338), so
both checks have the same umask 027 gap. That is a separate file and defect. It is
offered as its own follow-up task at Step 8b.

## Verification

Independent runs, started together. Mutants run only in a scratch copy of
`.aitask-scripts/` and `tests/`, never in the shared working tree.

1. Fixed test, open pipe:
   `timeout 40 bash tests/test_atomic_task_file_writes.sh < <(sleep 45)` →
   rc 0, `Total: 69`, `Fail: 0` (it was rc 124).
2. Fixed test, `< /dev/null`, under umask 022 and again under umask 027 → rc 0,
   `Total: 69`, `Fail: 0` (it was 67 checks). If another case fails under umask
   027, run today's version there too, to see whether that is an older problem.
3. Control A, scratch copy: remove `--force` again, run with `< /dev/null` → only
   "the removed entry is gone from the registry" fails.
4. Control B, scratch copy: make `ait_file_mode` in `lib/atomic_write.sh` print
   nothing, so a rewrite loses the old mode. Look at the registry mode check only:

   | Test version | umask 022 | umask 027 |
   |---|---|---|
   | fixed (740) | fails | fails |
   | same, but with mode 640 | fails | passes (the gap from the review) |
   | today's version | passes | passes (no rewrite at all) |

5. `bash -n`, and `shellcheck` on the test: no new findings against `HEAD`.

## Risk

### Code-health risk: low
- None identified.

### Goal-achievement risk: low
- None identified.

## Post-Review Changes

### Change Request 1 (2026-12-29 11:05)
- **Requested by user:** the check "the removed entry is gone from the registry"
  used `grep -q … && echo yes || echo no`, which reads a grep error (exit 2) as
  "no match". Assert grep's exit status instead.
- **Changes made:** the status is captured in `grep_rc` and must be exactly 1.
  Control in a scratch copy (entry left in the registry, `grep` forced to exit
  2): the previous form passed 69/69, the new form fails with "expected '1', got
  '2'". Control A (no `--force`) still fails on this check only.
- **Files affected:** `tests/test_atomic_task_file_writes.sh`

## Final Implementation Notes
- **Actual work done:** in the registry-rewrite case of
  `tests/test_atomic_task_file_writes.sh`, `remove alpha` became
  `remove alpha --force`, which ends the hang on an open stdin. Two new checks
  prove that the registry really was rewritten (exit code 0, `alpha` gone), and
  the mode check now starts from 740 instead of 640. The test has 69 checks, was 67.
- **Deviations from plan:** the "entry is gone" check asserts grep's exit status
  (exactly 1) instead of a yes/no string; see Change Request 1.
- **Files added during implementation:** None
- **Issues encountered:** another session (t2672) was editing
  `.aitask-scripts/aitask_projects.sh` in the shared checkout during the runs. The
  fixed test was therefore also run against a clean export of `HEAD`: 69/69 with
  an open pipe and with `/dev/null` under umask 027. All controls in the
  Verification section gave the planned result.
- **Key decisions:** `--force`, not `< /dev/null`: an empty answer cancels the
  removal. `aitask_projects.sh` is unchanged, because `add` never reads stdin.
  Mode 740, because the fallback `0666 & ~umask` never has an execute bit.
- **Documentation review:** No documentation changed
- **Upstream defects identified:**
  - `tests/test_atomic_task_file_writes.sh:165 — "update: mode preserved" starts from mode 644, which is also the fallback of a writer that loses the mode under the usual umask 022, so the check passes with a broken writer`
  - `tests/test_atomic_task_file_writes.sh:487 — "externalize: mode preserved on overwrite" starts from mode 644 and has the same gap`
  - `tests/test_atomic_write_sh.sh:92 — "an existing file's mode survives the rewrite" starts from mode 640, which is the fallback under umask 027`
  - `tests/test_atomic_write_sh.sh:336 — "an existing regular file's mode survives" starts from mode 640 and has the same gap under umask 027`
