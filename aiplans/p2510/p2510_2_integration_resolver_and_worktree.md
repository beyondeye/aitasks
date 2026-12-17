---
Task: t2510_2_integration_resolver_and_worktree.md
Parent Task: aitasks/t2510_parent_integration_branch_for_child_tasks.md
Sibling Tasks: aitasks/t2510/t2510_*_*.md
Archived Sibling Plans: aiplans/archived/p2510/p2510_*_*.md
Base branch: main
Output branch: main
plan_verified:
  - claudecode/opus5_5 @ 2026-12-16 09:48
---

# t2510_2 — integration resolver and worktree (verified 2026-12-15)

## Context

Every later t2510 child asks one helper whether a task is in integration mode.
This child adds that helper (`aitask_integration.sh`: `resolve`, `ensure`,
`active-children`, `final-status`), the `--branch` option the worktree
classifier needs for a non-`aitask/<task_name>` branch, and one lock namespace
for the whole repository. Without that namespace, a session in a linked
worktree takes different locks than the root.

Design source: `aiplans/p2510_parent_integration_branch_for_child_tasks.md`,
**as amended by t2510_1** (archived plan `aiplans/archived/p2510/p2510_1_*.md`,
"Notes for sibling tasks"):

- There are four fields, not five. `integration_branch|base|target`, plus one
  self-describing record:
  `integration_landing: <intent|landed> <sha> @ <ts> on <branch> into <target>`.
  The `integration_intent` / `integration_landed` wording in the parent plan
  and in this task's description no longer applies.
- The mode is read **only** through `integration_state <file>`
  (`lib/integration_fields.sh`). Its answers are `NONE` | `DECLARED:` |
  `LANDING:` | `INCONSISTENT:` | `UNREADABLE:`. `INCONSISTENT` and `UNREADABLE`
  are never `NONE`; the reader refuses with the reason.
- Reuse `ait_task_data_is_legacy` (0 legacy, 1 branch, 2 unknown), and the
  no-Python fast path `integration_frontmatter_unmentioned`.

Rollout gate: until t2510_9 lands, `resolve` answers `NONE` unless
`AIT_INTEGRATION_PREVIEW=1`. Legacy mode always answers `NONE`. Tasks without
the declaration behave exactly as today.

**Mode:** current branch (`fast` profile). The root carries other sessions'
uncommitted edits, but none are on a path this task touches. Commits name their
paths.

## Findings from verification (2026-12-15)

- `lib/stale_lock.sh:87`:
  `_AIT_STALE_LOCK_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd -P)"`.
  It is consumed only by `ait_lock_dir` (cksum → `${TMPDIR}/aitask-locks-<uid>-<cks>`).
  All `ait_lock_dir` users share this one base: `child_<N>` (aitask_create),
  `merge` (merge_lock.sh), `emails`, `data_index`, and the ledger namespaces.
  No script invokes another checkout's copy of the scripts (grep: no
  `$AIT_WT_MAIN_ROOT/.aitask-scripts` calls), so sharing the namespace adds no
  cross-copy nested acquisition.
- `lib/data_symlinks.sh` already has the validated topology helpers:
  - `ait_linked_worktree_roots <dir>` returns 0 for a linked worktree, 1 for
    "not linked" (primary, submodule, or not a repo), and 2 for indeterminate,
    and sets `AIT_WT_TOPLEVEL` / `AIT_WT_MAIN_ROOT`.
  - `ait_main_worktree_root` is parse-free and canonical (`pwd -P`).
  - `task_utils.sh` sources `data_symlinks.sh` before `stale_lock.sh`.
- `tests/test_stale_lock.sh:361-364` pins the default base as the cksum of
  `$PROJECT_DIR`. That holds in a primary checkout. Run from a linked worktree,
  it will expect the worktree path and fail after this change.
- `aitask_task_worktree.sh`:
  - Line 104 hard-codes `BRANCH="aitask/$TASK_NAME"`.
  - `classify_record` matches `branch $BRANCH_REF`.
  - `remove` tries the conventional fallback `"$MAIN_ROOT/aiwork/$TASK_NAME"`,
    which is the integration worktree path when `TASK_NAME` is the parent's
    task name.
- `website/content/docs/development/merge-mutex.md:19` says the lock base is
  "checksum of the repository root". It will need one sentence for linked
  worktrees.
- Sibling plans t2510_3–t2510_11 quote the `INTEGRATION:` prefix verbatim. New
  fields are **appended**, so their parsers keep working.

## Review concerns addressed (2026-12-15)

All three were verified against the tree and are fixed in the steps below.

1. **Explicit branch cleanup:** `--branch` removal never adds the
   conventional-path fallback (step 2).
2. **Unreadable task files:** absence is concluded only from a successful
   snapshot read, for the parent and the child (step 3, `mode_for` step 4).
3. **Ensure lock:** `stale_lock_acquire` gets its full signature, following
   `acquire_child_lock`, with the token kept for a checked release (step 3,
   `ensure` step 2).

Round 2, also verified and fixed:

4. **Alias and adoption:** `mode_for` rejects a branch equal to the base or
   the target. `ensure` accepts an existing workspace only as `USABLE` at the
   canonical parent path with the declared branch, and refuses
   `BRANCH_EXISTS` / `ELSEWHERE` / `PATH_EXISTS` with manual-recovery text.
   It no longer adopts a branch that has no worktree (that recovery is given
   up on purpose).
5. **Indeterminate topology:** this now fails lock resolution unless
   `AITASKS_LOCK_DIR` is set. It never silently falls back to a private
   namespace.
6. **Stale settings in `ensure`:** it takes `child_<N>`, the lock the landing
   writer and child creation already hold, re-reads the declaration and the
   landing under it, and refuses `CHANGED` before touching anything.

Round 3, also verified and fixed:

7. **First topology probe:** the lock root no longer trusts
   `ait_linked_worktree_roots`'s rc 1. The `.git`-file path probes
   `--git-dir` / `--git-common-dir` itself, and any probe failure is
   indeterminate. The git shim covers three failing probes.
8. **Resolver ownership:** `resolve` and `ensure` share
   `owned_worktree_state`. `worktree=` is always the expected path, a foreign
   record is reported as `wt=ELSEWHERE` with `found=`, and only `wt=USABLE` is
   usable (relayed to t2510_3).
9. **Contention test ordering:** a `sleep` shim barrier proves each `ensure`
   reached the lock wait before the test mutates or releases; a missing
   barrier entry is a FAIL.
10. **Override expectation:** `merge_lock_dir` under `AITASKS_LOCK_DIR`
    resolves to `…/merge`.

Round 4, also verified and fixed:

11. **Main-relative paths:** `E_rel` is used for output and headers only;
    every filesystem or Git operation uses `E_abs` from the validated main
    root. Tested from a second linked checkout with its own scripts.
12. **Symlink alias:** a symlinked or dangling leaf at the expected path is
    `PATH_EXISTS`, checked before the canonical comparison.
13. **Sibling contract:** the handoff notes and the risk text carry the final
    grammar (`found=`, the nine `wt=` values, the `REFUSED` codes, the
    `DIRTY:unknown:*` spellings).

Each has dedicated test cases under Verification.

## Pre-phase (risk mitigations)

1. [lock_namespace_characterization] Write `tests/test_lock_namespace_worktrees.sh`
   **before** touching `stale_lock.sh`. Run it on the unmodified tree and
   record which assertions are red. That red run is the control.
   - **Fixture:** `copy_framework_tree` into a scratch repo, then commit it on
     `main`. That gives every linked worktree its **own copy** of the scripts.
     Add two linked worktrees with `git worktree add`. Use a private `TMPDIR`
     and unset `AITASKS_LOCK_DIR`.
   - **Characterization (must be green before and after):** in the primary
     checkout, `ait_lock_dir foo` equals
     `$TMPDIR/aitask-locks-$(id -u)-<cksum of pwd -P of root>/foo`.
   - **Target (red before, green after):**
     - `ait_lock_dir foo`, sourced from each worktree's own
       `lib/stale_lock.sh` in a fresh `bash -c`, equals the primary's value.
     - `merge_lock_dir` from each worktree's own `lib/merge_lock.sh` equals the
       primary's.
     - `ait_lock_dir child_5` is the same from all three checkouts.
   - **Unchanged by the fix:**
     - `AITASKS_LOCK_DIR` still wins inside a worktree.
     - A copy of `lib/` outside any repository resolves its own root (today's
       value).
     - A second, unrelated repository resolves a different base.
     - The value is unaffected by an ambient `GIT_DIR` pointing at another
       repository.
   - **Injected topology failures (red before, green after):** inside a
     linked worktree, put a `git` shim first on `PATH`. It passes every call
     through except the one selected by `$SHIM_FAIL`, which exits 1. Three
     variants: `rev-parse --git-dir`, `rev-parse --git-common-dir`, and
     `rev-parse --show-toplevel`.
     - In every variant, `ait_lock_dir foo` and `merge_lock_dir` return
       non-zero with empty stdout and the warning.
     - With `AITASKS_LOCK_DIR` set, `ait_lock_dir foo` returns
       `$AITASKS_LOCK_DIR/foo` and `merge_lock_dir` returns
       `$AITASKS_LOCK_DIR/merge` (it delegates to `ait_lock_dir merge`,
       `lib/merge_lock.sh:133`).
     - The same shim in the **primary** checkout changes nothing: the fast
       path runs no git.
     - A genuine independent checkout (`git init --separate-git-dir`, which
       has a `.git` file with `gitdir == common`) still resolves its own root
       with no shim.
     - Pre-fix control: today's code returns the worktree-local base in all
       three variants.

## Implementation steps

### 1. `lib/stale_lock.sh` — one namespace per repository

- Keep line 87's value as `own`. Only when `"$own/.git"` is a **file**, resolve
  in a subshell. A file there means a linked worktree, a submodule or a
  `--separate-git-dir` checkout; a directory means a primary checkout.

  ```bash
  _AIT_STALE_LOCK_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd -P)"
  if [[ -f "$_AIT_STALE_LOCK_ROOT/.git" ]]; then
      _AIT_STALE_LOCK_ROOT="$(_ait_stale_lock_shared_root "$_AIT_STALE_LOCK_ROOT")"
  fi
  ```

- `_ait_stale_lock_shared_root <own>` runs in a `( … )` subshell, so no global
  changes. It first runs
  `unset GIT_DIR GIT_WORK_TREE GIT_COMMON_DIR GIT_INDEX_FILE`.
- It does **not** rely on `ait_linked_worktree_roots`'s return code. That
  helper returns 1 both for "not linked" and for a failed first
  `rev-parse --git-dir` probe (`data_symlinks.sh:146-147`), so its 1 is not
  evidence of independence (review round 3, concern 1, reproduced by the
  reviewer). Instead it probes explicitly, reusing `ait_canon_path` /
  `ait_main_worktree_root` from `data_symlinks.sh`, which is sourced when not
  yet loaded:
  1. `gitdir="$(cd "$own" && git rev-parse --git-dir)"`, then
     `common="$(cd "$own" && git rev-parse --git-common-dir)"`. **Either**
     failing or empty → indeterminate. A `.git` file is present here, so this
     path is meant to be a checkout, and "not a repository" is a broken
     pointer, not independence.
  2. Canonicalize both against `own` (`ait_canon_path`); a failure →
     indeterminate.
  3. `gitdir == common` → **confirmed independent** (a submodule's primary or
     a `--separate-git-dir` checkout): print `own`, exit 0. That is today's
     value.
  4. They differ → linked. Then `git -C "$own" rev-parse --show-toplevel`,
     canonicalized, must equal `own`, and `ait_main_worktree_root "$own"` must
     return 0 with a root different from `own`. Then print `$AIT_WT_MAIN_ROOT`,
     exit 0. Anything else → indeterminate.
  5. Indeterminate, or `data_symlinks.sh` unavailable → print nothing,
     **exit 2**.
- Only the `.git`-is-a-directory fast path (primary) and the no-`.git` path
  (not a repository: copies of `lib/` in fixtures) give `own` without probing,
  exactly as today.
- The capture sets `_AIT_STALE_LOCK_ROOT=""` and
  `_AIT_STALE_LOCK_ROOT_ERR="cannot determine this checkout's worktree topology"`.
  It is written errexit-safe (`|| rc=$?`) because `stale_lock.sh` is sourced
  by `set -e` scripts.
- `ait_lock_dir`: if `AITASKS_LOCK_DIR` is set, nothing changes; the explicit
  directory always wins, even when topology is indeterminate. Otherwise, an
  empty root → `warn "stale_lock: $_AIT_STALE_LOCK_ROOT_ERR — set AITASKS_LOCK_DIR to override"`
  and return 1. That is the same failure path as a refused base, which every
  caller already handles:
  - `merge_lock_dir` callers → `infra`;
  - `acquire_child_lock` and `ledger_block` → `die`;
  - `aitask_sync.sh:1048` exits under errexit;
  - the best-effort `emails` / `release_issue_ledger` sites keep their
    existing `|| return 0`.
  So a linked worktree whose topology cannot be established never gets a
  private merge or child lock.
- The result:
  - A primary checkout spawns no git and gets a byte-identical value.
  - Not-a-repository and confirmed-independent checkouts keep today's value.
  - Indeterminate topology fails lock resolution instead of silently
    splitting the namespace.
- Update the header comment at lines 84-86 and invariant 5 to say: per-user,
  per-**repository** (all worktrees of a repository share one base).
- `tests/test_stale_lock.sh:362`: compute the expected root as the **main**
  checkout of `$PROJECT_DIR`, using `git -C "$PROJECT_DIR" rev-parse
  --git-common-dir` resolved to its parent. In a primary checkout that is the
  same value, so the assertion is unchanged there. It is the only edit to an
  existing test. It keeps the file green when run from a task worktree.

### 2. `aitask_task_worktree.sh --branch <ref>`

- Accept `--branch <name>` for `resolve` and `remove`. `<name>` is a branch
  name (not `refs/heads/…`).
- Validate it after the environment checks: it must match
  `^[A-Za-z0-9._/-]+$` and pass `git check-ref-format --branch`. Otherwise it is
  a usage error, exit 2, with empty stdout.
- Set `BRANCH="${BRANCH_OPT:-aitask/$TASK_NAME}"`. The six states, the
  three-line `remove` output and exit codes 0/1/2/3 stay the same.
- **Explicit-branch removal touches only the matching registered worktree**
  (review concern 1, confirmed at `aitask_task_worktree.sh:306-310`). Today
  `cmd_remove` also queues `$MAIN_ROOT/aiwork/$TASK_NAME` whenever that
  directory exists. If the requested branch lives elsewhere or nowhere, and a
  *different* branch's worktree sits at the conventional path, that worktree
  would be removed too, and `--force` would discard its edits.
  - With `--branch`, the conventional-path candidate is **never** added. The
    only candidate is `REC_PATH` of a `USABLE` record bound to the requested
    branch, which git's registry proves is owned by that branch. `NONE` with
    `--branch` → `WORKTREE_NONE`, and the branch step runs as today.
  - The forced-fallback `rm -rf` branch for an unregistered conventional
    leftover is therefore unreachable with `--branch`.
  - Without `--branch`, behaviour is exactly today's, conventional fallback
    included.
- Document the option, and the no-fallback rule, in the header and in `usage`.
- `tests/test_task_worktree_helper.sh` must pass unchanged. New cases go in
  `tests/test_integration_resolver.sh` (see Verification).

### 3. New `.aitask-scripts/aitask_integration.sh`

Standard header (`#!/usr/bin/env bash`, `set -euo pipefail`). It sources
`terminal_compat.sh`, `task_utils.sh` and `lib/integration_fields.sh`.

**Shared conventions:**
- Task ids are `N` or `N_M`; a leading `t` is accepted.
- Exit 0 = result. Exit 1 = refusal or error, with the reason on stderr and
  stdout empty unless stated. Exit 2 = usage.
- Branch names are always bound to variables, never pasted into commands. Git
  calls use `refs/heads/$var`.
- Local refs only: no verb fetches.

**`mode_for <task_id>`** (internal; the only place the mode is derived):

1. If `AIT_INTEGRATION_PREVIEW` is not `1`, the answer is `NONE`. Nothing is
   read, so a malformed file cannot change today's behaviour.
2. `ait_task_data_is_legacy`: 0 → `NONE`; 2 → error ("cannot determine
   legacy/branch mode").
3. Resolve the parent's file: the task's own file when it is a parent, else
   `t<parent>`. Use `resolve_task_file`, which looks in active, then archived,
   then bundles. A missing file is an error.
4. **Absence needs a successful read** (review concern 2, confirmed:
   `integration_frontmatter_unmentioned` returns 0 for an unreadable or vanished
   file, `lib/integration_fields.sh:346`, while `integration_state` reports
   `UNREADABLE:io_error`).
   - Take **one snapshot** per file: `snap="$(mktemp -d)"` (removed by the EXIT
     trap), then `cp -- "$file" "$snap/$(basename -- "$file")"`.
   - The basename is preserved because `integration_state`'s
     `declared_on_child` test reads the filename.
   - Any failure of `cp` (unreadable, vanished, a directory) is an error
     naming the file. Never `NONE`.
   - The fast path and the classifier both read the **snapshot**, so they see
     the same bytes and a read failure can no longer turn into "absent".
   - This applies to the parent file and to a child id's own file.
   - The preview-off shortcut (step 1) reads nothing and is kept.
5. For a child id, check the child's own snapshot. If it mentions integration
   and `integration_state` is not `NONE`, refuse
   (`INCONSISTENT:declared_on_child`).
6. If `integration_frontmatter_unmentioned` holds for the parent snapshot →
   `NONE` (no Python).
7. Otherwise run `integration_state` on the snapshot:
   - `NONE` → `NONE`
   - `DECLARED` / `LANDING` → the declaration plus the landing state
   - `INCONSISTENT:*` / `UNREADABLE:*` → error naming the reason and the fix
     (`ait update --integration-*`); never `NONE`.
8. **Alias refusal** (review round 2, concern 1): `integration_branch` equal to
   `integration_base` or to `integration_target` is an error
   (`alias:branch_is_base` / `alias:branch_is_target`). The isolation the
   feature exists for would otherwise be bypassed: children would commit
   straight onto the base or target. Because it lives in `mode_for`, `resolve`
   and every other verb refuse it; it is never `NONE`. (Base equal to target is
   the normal case and stays allowed.)

**`resolve <task_id>`** prints `NONE`, or:

```
INTEGRATION:<branch>|<base>|<target>|parent=<id>|worktree=<path>|cut=<yes|no>|wt=<STATE>|landing=<none|intent|landed>|found=<path?>
```

Possible `wt=` values: `NONE`, `USABLE`, `ELSEWHERE`, `BRANCH_EXISTS`,
`PATH_EXISTS`, `STALE`, `LOCKED`, `MAIN`, `UNSAFE`.

- The prefix up to `cut=` is the documented contract. `wt=`, `landing=` and
  `found=` are appended (Notes for siblings).
- **Two spellings of the expected path** (review round 4, concern 1):
  - `E_rel = aiwork/<parent_task_name>` is used **only** for output
    (`worktree=`, the `CREATED` / `EXISTS` / `REFUSED` path) and for plan
    headers;
  - `E_abs = "$AIT_WT_MAIN_ROOT/aiwork/<parent_task_name>"` comes from a
    validated `ait_main_worktree_root "."` (rc 0, else an error) and is used
    for **every** filesystem and Git operation: `-e` / `-L` tests,
    `mkdir -p "$(dirname "$E_abs")"`, `git worktree add … "$E_abs" …`,
    `git -C "$E_abs" status`, `aitask_init_data.sh --link-worktree "$E_abs"`.
  - No operation ever uses `E_rel`, so running from a linked checkout (whose
    cwd is not the main root) can never create or inspect a nested
    `aiwork/`.
- `cut=yes` iff `refs/heads/<branch>` exists.
- `wt=` is the **ownership verdict** from `owned_worktree_state` (below). It
  is the same function `ensure` uses (review round 3, concern 2): a reader can
  never be told `USABLE` for a workspace that `ensure` would refuse.
  **`wt=USABLE` is the only value that licenses working in `worktree=`**;
  every other value is non-usable.
- `worktree=` is **always** `E_rel`, relative to the main checkout root (the
  same form as a plan header's `Worktree:`). It is never the path of a record
  belonging to someone else.
- `found=` (the last field) is the path of the registered record for the
  declared branch when the state is not `USABLE`: the moved or foreign
  worktree, as evidence. Otherwise it is empty. It is percent-encoded when it
  contains `|` or control characters.

**`owned_worktree_state <parent_task_name> <branch>`** (internal; shared by
`resolve` and `ensure`). It never changes the generic helper's six states; it
maps them:

- Call `aitask_task_worktree.sh resolve <parent_task_name> --branch "$branch"`
  and keep the exit status. A non-zero exit or an unknown state is an error.
- **The expected leaf must not be a symlink** (review round 4, concern 2):
  `ait_canon_path` resolves links with `pwd -P`. If `E_abs` were a symlink to
  parent A's registered worktree, canonical equality would hand A's workspace
  to parent B as `USABLE`. So `[[ -L "$E_abs" ]]` is tested **first**, and a
  symlink (dangling or not) → `PATH_EXISTS`, whatever the record says. Only
  then is the record's path compared with `ait_canon_path "$E_abs"`. Git
  records the real path; a symlinked parent directory `aiwork/` is a
  legitimate setup and is left alone.
- Then map the classifier's state:
  - `USABLE` with the record path equal to the canonical `E_abs` → `USABLE`
  - `USABLE` elsewhere → `ELSEWHERE`, with `found=` set
  - `STALE` / `LOCKED` / `MAIN` / `UNSAFE` → the same name, with `found=` set
  - `NONE` and `refs/heads/<branch>` exists → `BRANCH_EXISTS`
  - `NONE` and `E_abs` is occupied (`[[ -e "$E_abs" || -L "$E_abs" ]]`, so a
    dangling link counts) → `PATH_EXISTS`
  - `NONE` otherwise → `NONE` (cuttable)
- `landing=` comes from `LANDING:<state>`.
- Note 1 ("any place resolve / final-status would report landed-ness reads the
  single record and its state") is honoured here.

**`ensure <parent_id>`** (a parent id only):

1. Mode must be `INTEGRATION`; otherwise print `NOT_INTEGRATION` and exit 1.
2. Take the **parent's child-creation lock, `child_<N>`**: the lock
   `acquire_child_lock` (`aitask_create.sh:434-447`) takes. Using it, rather
   than a new lock, is the coordination rule (review round 2, concern 3):
   - the parent plan's final-landing writer (t2510_5 `final-land` /
     `reconcile`) already holds `child_<N>` while it writes the
     `integration_landing` intent and landed records;
   - child creation takes it too;
   - so `ensure`, child creation and the landing writer are serialized, and a
     landing state read under this lock is authoritative.

   `stale_lock_acquire` takes
   `<lock_dir> <retries> <sleep_s> <label> [<gc_window>]` (review round 1,
   concern 3: the shorthand fails under nounset). Same retries and gc window as
   `acquire_child_lock`, so the lock dir keeps its one window:

   ```bash
   lock_dir="$(ait_lock_dir "child_${parent_num}")" \
       || die "cannot resolve the child lock base for parent $parent_num"
   stale_lock_acquire "$lock_dir" 20 0.5 "child lock for parent $parent_num (integration ensure)" \
       "$_STALE_LOCK_GC_WINDOW_DEFAULT" \
       || die "could not acquire the child creation lock for parent $parent_num$(stale_lock_describe "$lock_dir")"
   _INT_LOCK_DIR="$lock_dir"; _INT_LOCK_TOKEN="$STALE_LOCK_TOKEN"
   ```

   - The call is made from the main script process, never inside `$( )`, so
     the token is not stranded.
   - An EXIT trap releases it with
     `stale_lock_release "$_INT_LOCK_DIR" "$_INT_LOCK_TOKEN"` (a no-op when
     already released).
   - The normal path releases it explicitly, and a release failure is an error
     (the `release_child_lock_checked` rule).
   - With step 1's shared namespace, an `ensure` run from any worktree contends
     on the same lock.
3. **Re-read under the lock, reject changed inputs** (review round 2,
   concern 3).
   - The step-1 answer is pre-lock, and the acquire can wait about 10 s.
     Before touching anything, run `mode_for` again: a fresh snapshot of the
     parent file and a fresh `integration_state`.
   - If the mode is no longer `INTEGRATION`, or `branch|base|target|landing`
     differs from the step-1 tuple, print `REFUSED CHANGED <field>` and exit 1.
     No branch and no worktree are created; re-run to act on the new
     settings.
   - All decisions below use the re-read values.
4. Under the lock, decide from **conservative ownership evidence only**
   (review round 2, concern 1). Automatic recovery of a moved or removed
   workspace is deliberately given up; there is no ownership metadata or
   branch registry.
   - `landing` is not `none` → `REFUSED LANDING <path>`. Reconcile is
     t2510_5's.
   - Classify with `owned_worktree_state`, the same function `resolve` uses:
     - `USABLE` → `EXISTS <path>`: the ordinary idempotent retry.
     - `ELSEWHERE` → `REFUSED ELSEWHERE <found>`. This covers a moved
       worktree, or another parent's integration worktree holding this branch
       (two parents declaring one branch).
     - `STALE`, `LOCKED`, `MAIN` or `UNSAFE` → `REFUSED <STATE> <found>`.
       Nothing is repaired or pruned.
     - `BRANCH_EXISTS` → `REFUSED BRANCH_EXISTS <branch>`. The branch may be
       unrelated (for example, an earlier `aitask/<parent>` task branch), so it
       is never adopted.
     - `PATH_EXISTS` → `REFUSED PATH_EXISTS <path>` (another branch's worktree
       or a leftover).
   - `NONE` (no branch, `E_abs` absent):
     - `refs/heads/$base` must exist, else `REFUSED BASE_MISSING <base>`;
     - `mkdir -p "$(dirname "$E_abs")"`;
     - `git worktree add -b "$branch" "$E_abs" "refs/heads/$base"`;
     - print `CREATED <path>`.
   - Every `REFUSED` line exits 1 and is followed on stderr by the manual
     recovery. For example: `BRANCH_EXISTS` → "inspect the branch; if it is
     this parent's integration branch, run
     `git worktree add <E_abs> <branch>` and re-run; otherwise declare a
     different `integration_branch`".
     - The printed command carries the **validated absolute** `E_abs`, so it
       is correct from any checkout. A main-relative spelling never appears in
       recovery text.
     - Every path and branch interpolated into a printed command is escaped
       with `printf '%q'`, the pattern of `ait_ownerless_recovery_hint`
       (`lib/task_utils.sh:1319-1322`). Never literal single quotes, which an
       apostrophe in the path breaks.
     - Every recovery path printed on stderr is absolute for the same reason.
     - Test: a fixture whose main root path contains a space and an
       apostrophe (e.g. `…/it's here/repo`) with an unrelated pre-existing
       branch. The `BRANCH_EXISTS` recovery line's command passes `bash -n`.
       Evaluated with a `git` shell function that prints its arguments one per
       line, it yields exactly `worktree`, `add`, `<E_abs>` and `<branch>`,
       with `E_abs` byte-identical to the expected absolute path. `ELSEWHERE` → "move the worktree back
     with `git worktree move`, or fix the declaration". The STALE / LOCKED
     remedies are as in Step 7.
5. On **both** `CREATED` and `EXISTS`, still under the lock, run
   `aitask_init_data.sh --link-worktree "$E_abs"`, which is idempotent and
   repairs a reused worktree. Print a second line `DATA <LINKED|ALREADY_LINKED|NOT_INITIALIZED>`.
   A non-zero exit is reported verbatim, exit 1, and the worktree is kept
   (a re-run gives `EXISTS` and retries).

**`active-children <parent_id> [--exclude <child_id>]`** — evidence only:

- For each active child file `aitasks/t<N>/t<N>_*_*.md` whose `status` is
  `Implementing` (minus the excluded one), print
  `ACTIVE:<child>|<shared|own|none|unknown>|<plan path>`.
- The mode comes from the sibling plan header's `Worktree:` (first frontmatter
  block only):
  - equals the integration worktree path → `shared`
  - another non-empty value → `own`
  - empty → `none`
  - no plan → `unknown`, with an empty path
- With no active children, print `NONE` instead.
- Then **always** one dirtiness line:
  - `DIRTY:<n>`, only when `owned_worktree_state` is `USABLE`: staged +
    unstaged + untracked entries of
    `git -C "$E_abs" status --porcelain=v1 -z --untracked-files=all`, counted per
    record; a rename or copy consumes its extra field.
  - `DIRTY:no_worktree` when the state is `NONE`.
  - `DIRTY:unknown:<state>` for any other state (a foreign or broken record is
    never counted), or `DIRTY:unknown:git_failed`. Unknown is never 0.

**`final-status <parent_id>`** — evidence lines, no verdict:

- `CHILD:<id>|<status>` for each active child file, then `PENDING:<n>`.
- `INTEGRATION_TIP:<sha|missing>` and `TARGET_TIP:<sha|missing>`.
- `TARGET_IN_INTEGRATION:<yes|no|unknown>`, from
  `merge-base --is-ancestor target integ`.
- `AHEAD_BEHIND:<ahead>|<behind>` (integration vs target, from
  `rev-list --left-right --count`), or `unknown`.
- `LANDING:<none|intent|landed>|<sha>|<ts>`.
- `LANDING_IN_TARGET:<yes|no|n/a|unknown>`: whether the target contains the
  recorded sha. This is the evidence t2510_5's reconcile needs.

**`--help` / header:** the verb list, every output line grammar, the exit
codes, the preview gate and legacy rule, and "local refs only". `followup-route`
/ `final-land` / `reconcile` are named as coming in t2510_6 / t2510_5.

### 4. Whitelist the helper (5 touchpoints)

Run `./.aitask-scripts/aitask_audit_wrappers.sh apply-helper-whitelist aitask_integration.sh`,
then `audit-helper-whitelist aitask_integration.sh` must print no `MISSING:`.
The touchpoints are `.claude/settings.local.json`, `.codex/rules/default.rules`,
`seed/claude_settings.local.json`, `seed/codex_rules.default.rules` and
`seed/opencode_config.seed.json`.

Skill callers arrive with t2510_3. The task spec requires the whitelist now
(per `aidocs/framework/aitasks_extension_points.md`).

### 5. Docs

`website/content/docs/development/merge-mutex.md:19`: add that every worktree
of a repository resolves the **main checkout's** root, so a session in a linked
worktree shares the root's mutex. Run `python3 check_links.py --build` in
`website/`. The integration user docs stay with t2510_10.

## Post-phase (risk mitigations)

1. [worktree_lock_sweep] From a scratch linked worktree of the working tree,
   rerun the lock-taking shell tests against that worktree's own copy:
   - Create it with `git worktree add --detach <scratch> HEAD`, copy the
     uncommitted change set in, and run `aitask_init_data.sh --link-worktree`.
   - Run `test_stale_lock.sh`, `test_gate_lock_characterization.sh`,
     `test_gate_lock_single_winner.sh`, `test_create_email_lock.sh`,
     `test_registry_lock.sh`, `test_merge_lock_broker.sh` and
     `test_lock_namespace_worktrees.sh`.
   - Record the results.
   - Remove the scratch worktree afterwards with `git worktree remove`, never
     prune.
   - This proves the shared namespace introduces no hang or cross-test
     contention in a worktree.
2. [sibling_contract_notes] After the Step 8 commit, send one `ait note` each
   to t2510_3 and t2510_5 (`./ait note <id> --from 2510_2 --file -`). Each note
   carries the final output grammar, copied from the shipped script header:
   - the full `INTEGRATION:` line with the appended `wt=` / `landing=` /
     `found=` fields;
   - the nine `wt=` values, of which only `USABLE` is usable;
   - `worktree=` always `aiwork/<parent_task_name>`, relative to the main
     root;
   - `ensure`'s `CREATED|EXISTS <path>`, the `REFUSED` codes (`CHANGED`,
     `LANDING`, `ELSEWHERE`, `BRANCH_EXISTS`, `PATH_EXISTS`, `BASE_MISSING`,
     `STALE`, `LOCKED`, `MAIN`, `UNSAFE`) and the `DATA` line;
   - `active-children`'s `ACTIVE:` / `NONE` lines and
     `DIRTY:<n>|no_worktree|unknown:<state>|unknown:git_failed`;
   - the `final-status` line set;
   - "ensure never repairs or adopts". For t2510_3 specifically (its
   manual-verification route calls `resolve` without `ensure`): use
   `worktree=` **only when `wt=USABLE`**; every other `wt=` value is
   non-usable and must stop with its recovery text. For t2510_5 specifically: `ensure`
   serializes on `child_<N>`, and it relies on `final-land` / `reconcile`
   writing every `integration_landing` change while holding that lock. Confirm a `NOTE_APPENDED:` line for each. Write the
   same content into the Final Implementation Notes' "Notes for sibling tasks".

## Verification

- **New `tests/test_integration_resolver.sh`** (branch-mode fixture adapted
  from `build_repo` in `tests/test_integration_fields_roundtrip.sh`; that
  helper was traced: tracked `.gitignore` on main, `.aitask-data` worktree,
  framework committed so linked worktrees carry their own scripts). It covers:
  - `NONE` without `AIT_INTEGRATION_PREVIEW` for a declared parent, a declared
    parent's child, and a parent with a **malformed** declaration. These match
    the output and exit of an undeclared task exactly.
  - `NONE` for undeclared tasks with preview on.
  - A child id inherits its parent's declaration (`parent=`, `cut=no`,
    `wt=NONE`, `landing=none`).
  - Legacy-mode fixture: a hand-edited declaration resolves `NONE` even with
    preview on.
  - `INCONSISTENT` (partial declaration, `HEAD` branch, declaration on a child)
    and `UNREADABLE` → non-zero exit with empty stdout, never `NONE`.
  - `ensure`, in a fixture where `integration_base` (`dev`) differs from
    `integration_target` (`main`):
    - it cuts from `dev`: the branch's merge-base equals `dev`'s tip, and a
      commit only on `dev` is reachable;
    - `CREATED` then `EXISTS` on a re-run; `DATA LINKED` then `ALREADY_LINKED`;
    - `cut=yes` / `wt=USABLE` afterwards;
    - it refuses `LOCKED` (`git worktree lock`) and `STALE` (directory moved
      away) with nothing changed (worktree list and branch tip unchanged);
    - it refuses with preview off, and refuses a landed parent.
  - **Unreadable input (concern 2):** with preview on, an unreadable parent
    file (`chmod 000`), and separately an unreadable child file for a child id
    → non-zero exit and empty stdout, never `NONE`. The `chmod` cases are
    skipped with a message when running as uid 0. With preview off, the same
    fixture → `NONE`; the shortcut reads nothing.
  - **`ensure` under real contention (concern 3):**
    - The test sets `AITASKS_LOCK_DIR` to a private dir and takes `child_<N>`
      itself by sourcing the fixture's own `lib/stale_lock.sh` with the full
      argument list.
    - **Observable barrier** (review round 3, concern 3).
      `stale_lock_acquire` waits with the external `sleep "$sleep_s"`
      (`stale_lock.sh:567`). The `ensure` processes run with a `sleep` shim
      first on `PATH`. It appends its `$PPID` to `$BARRIER/waiting` and then
      runs the real `sleep`. That append can only happen after a failed
      acquire, i.e. after `ensure`'s pre-lock read.
    - It starts two `ensure` processes in the background. It polls, bounded at
      15 s, until `$BARRIER/waiting` names **two distinct** PIDs; if it never
      does, that is a FAIL, not a skip. While it still holds the lock it checks
      that neither has cut: no `refs/heads/<branch>`, no worktree record.
    - It then releases. Both exit 0: exactly one prints `CREATED`, the other
      `EXISTS`, with the same path. One worktree record, and the branch tip
      equals the base tip.
    - A third serial run prints `EXISTS`.
    - A mutant without the lock is run once to confirm the assertion can fail
      (record the outcome; contention without the lock can lose the race
      either way).
  - **Settings changed while `ensure` waits (round 2, concern 3):** the test
    holds `child_<N>` and starts `ensure` in the background with the same
    `sleep` shim. It waits, bounded, for the barrier entry: the proof that the
    pre-lock snapshot was taken and the process is blocked on the lock. Only
    then does the test rewrite the parent's `integration_base` (variant a) or adds an
    `integration_landing: intent …` record (variant b), then releases. In both
    variants `ensure` prints `REFUSED CHANGED <field>` and exits 1, with no
    `refs/heads/<branch>` and no worktree record. A re-run in variant a creates
    the worktree from the **new** base.
  - **Aliases (round 2, concern 1):** `integration_branch` equal to
    `integration_base`, and separately equal to `integration_target`, makes
    `resolve` exit non-zero with empty stdout and makes `ensure` refuse, with
    nothing created. Base equal to target resolves normally.
  - **Conservative reuse (round 2, concern 1):**
    - An unrelated pre-existing `refs/heads/<branch>` with no worktree →
      `REFUSED BRANCH_EXISTS`; the branch tip is unchanged and no worktree is
      added.
    - Parent B declaring the branch already held by parent A's integration
      worktree:
      - `resolve <B>` and `resolve <B's child>` print `wt=ELSEWHERE`,
        `worktree=aiwork/<B name>`, `found=<A's path>`. Never `wt=USABLE`.
      - B's `ensure` prints `REFUSED ELSEWHERE <A's path>`.
      - A's worktree is untouched, and `resolve <A>` still prints
        `wt=USABLE`.
      - **Symlink alias variant:** `aiwork/<B name>` is a symlink to A's
        worktree, and separately a dangling symlink. `resolve <B>` prints
        `wt=PATH_EXISTS`, never `USABLE`. B's `ensure` prints
        `REFUSED PATH_EXISTS` and creates nothing; A's worktree and the link
        are untouched.
  - **From a second linked checkout using its own scripts** (round 4,
    concern 1):
    - Fixture linked checkout `W` (framework committed, data-linked).
    - With cwd `W`, `W/.aitask-scripts/aitask_integration.sh ensure <P>`
      creates the worktree at `<main root>/aiwork/<P name>`.
      `W/aiwork` does not exist afterwards, and the record path is the
      main-root path.
    - From `W`, `resolve <P>` then prints `wt=USABLE` with
      `worktree=aiwork/<P name>`.
    - From `W`, `active-children <P>` counts `DIRTY:<n>` in the main-root
      worktree (a file created there is counted; a file created under
      `W/aiwork/<P name>` is not).
    - The declared branch's worktree moved to another path →
      `REFUSED ELSEWHERE`.
    - A different branch's worktree at B's expected path (B's branch not cut)
      → `REFUSED PATH_EXISTS`.
    - Normal reuse: `CREATED`, then `EXISTS` on each re-run.
  - **Lock-namespace topology failure:** covered in
    `tests/test_lock_namespace_worktrees.sh` (pre-phase, git shim).
  - **Explicit-branch removal (concern 1)**, each with a *different* branch's
    worktree at `aiwork/<parent_task_name>` holding an uncommitted edit:
    - The requested branch is registered at a **moved** path:
      `remove --branch` removes only the moved worktree. The conventional
      worktree, its branch and its edit survive; the same holds with `--force`.
    - The requested branch has **no** worktree, or does not exist:
      `remove --branch` → `WORKTREE_NONE`, and the conventional worktree is
      untouched with and without `--force`.
    - Control: without `--branch`, the existing conventional-fallback
      behaviour is unchanged (covered by `test_task_worktree_helper.sh`).
  - A non-default `integration_branch` (`feat/x`) resolves.
    `aitask_task_worktree.sh remove <parent_task_name> --branch feat/x` then
    removes it (`WORKTREE_REMOVED`, `BRANCH_DELETED`/`PRESERVED`), and without
    `--branch` the helper does not see it (`NONE`).
  - `active-children`: two `Implementing` siblings (shared + own plan
    headers), `--exclude` drops one, `DIRTY:<n>` counts an untracked file plus a
    modified file, and `DIRTY:no_worktree` before `ensure`.
  - `final-status` line set before the cut (missing tips) and after (tips,
    containment, `LANDING:none`).
  - Every refusal is mutant-checked once (e.g. the preview gate removed → the
    gate-closed assertions fail).
- `tests/test_lock_namespace_worktrees.sh` (pre-phase): red control recorded,
  green after.
- Unchanged and passing: `bash tests/test_task_worktree_helper.sh`,
  `tests/test_merge_lock_broker.sh`, `tests/test_merge_lock_concurrency.sh`,
  `tests/test_stale_lock.sh` (the one-line expectation change only),
  `tests/test_integration_fields_roundtrip.sh`, plus a sweep of
  `tests/test_*lock*.sh`.
- `shellcheck` on `aitask_integration.sh`, `aitask_task_worktree.sh`,
  `lib/stale_lock.sh` and both new tests.

## Risk

### Code-health risk: medium
- The lock-root change alters the namespace of every `ait_lock_dir` lock for
  scripts living in a linked worktree (task, crew and brainstorm worktrees).
  The intent is correct, but a nested cross-checkout acquisition would now
  self-block. Grep found none. The primary checkout stays byte-identical.
  · severity: medium · → mitigation: inline pre-phase lock_namespace_characterization, inline post-phase worktree_lock_sweep
- `stale_lock.sh` is sourced by nearly every script. The new path adds git
  spawns at startup, but only when `.git` is a file (linked worktrees and
  submodules). · severity: low · → mitigation: TBD

- `ensure` holds `child_<N>` across `git worktree add` and the data link (a
  few seconds), so a concurrent child creation for that parent waits on it.
  Child creation's own 20 × 0.5 s budget covers this; integration mode is
  preview-only until t2510_9. · severity: low · → mitigation: TBD
- Indeterminate topology now **fails** lock resolution in a linked worktree,
  where it used to give a private namespace. A checkout that hits it sees an
  error naming `AITASKS_LOCK_DIR`, not silent splitting. · severity: low
  · → mitigation: inline pre-phase lock_namespace_characterization

### Goal-achievement risk: medium
- The output choices made here (the `wt=` / `landing=` / `found=` fields and
  the nine `wt=` values, a root-relative `worktree=`,
  `DIRTY:no_worktree|unknown:<state>|unknown:git_failed`, the `REFUSED` codes,
  the `final-status` line set) are
  consumed by t2510_3/4/5, which are not yet written. A shape that misfits them
  costs a later revision. · severity: medium · → mitigation: inline post-phase sibling_contract_notes

### Planned mitigations
- timing: pre-phase | name: lock_namespace_characterization | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: lock-root change alters every worktree lock namespace | desc: characterization + worktree-equality test written and run red before the stale_lock.sh change
- timing: post-phase | name: worktree_lock_sweep | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: lock-root change alters every worktree lock namespace | desc: rerun the lock-taking shell tests from a scratch linked worktree
- timing: post-phase | name: sibling_contract_notes | type: documentation | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: output shapes consumed by unwritten siblings | desc: ait notes to t2510_3/t2510_5 with the final output grammar

## Step 9 (Post-Implementation)

Review, then commit code by path as `feature: <description> (t2510_2)`. Commit
the plan with `./.aitask-scripts/aitask_task_commit.sh`. Archive with
`./.aitask-scripts/aitask_archive.sh 2510_2` and push with `./ait git push`.
The Final Implementation Notes include "Notes for sibling tasks": the full
output grammar, the appended fields, the lock-namespace rule, and the fact that
`ensure` never repairs.

## Post-Review Changes

### Change Request 1 (2026-12-16 12:17)
- **Requested by user:** two review concerns, both verified (reproduced) before fixing.
  1. Explicit `--branch` removal run inside a submodule deleted the
     superproject's namesake worktree and branch (no `--force`): the
     classifier's `MAIN_ROOT=dirname(common-dir)` is `<super>/.git/modules`,
     and `cmd_remove` cd's there, so every git call hit the superproject. A
     linked checkout of a repo whose `--separate-git-dir` gitdir sits inside
     another repo resolved that OTHER repo's lock base (dirname of the gitdir is
     a valid toplevel of a different repository).
  2. `active-children` / `final-status` turned an inaccessible child directory
     into `NONE` / `PENDING:0`, hid an unreadable or quoted `Implementing`
     status, and read a quoted shared `Worktree:` as `own`.
- **Changes made:**
  1. `lib/data_symlinks.sh` `ait_main_worktree_root` gains an opt-in
     `--same-repo` second argument: the chosen root's canonical
     git-common-dir must equal the original's, else state 2. Used by
     `lib/stale_lock.sh` (linked-root selection), `aitask_task_worktree.sh`
     (only with `--branch`: the checked root replaces `dirname(common-dir)`;
     unprovable → exit 3) and `aitask_integration.sh` (`E_ABS`). Other
     callers unchanged; the override and the independent-checkout fast path
     are kept.
  2. `aitask_integration.sh`: one Python scan per invocation
     (`task_yaml.parse_frontmatter`, `require_mapping=True`) shared by both
     verbs. A missing child dir / plan stays distinct (zero children /
     `unknown`); any failed read or parse exits 1 and nothing is published.
     Fields are `\x1f`-separated (a tab IFS collapsed empty fields — caught by
     the new test).
- **Files affected:** `.aitask-scripts/lib/data_symlinks.sh`,
  `.aitask-scripts/lib/stale_lock.sh`, `.aitask-scripts/aitask_task_worktree.sh`,
  `.aitask-scripts/aitask_integration.sh`, `tests/test_integration_resolver.sh`
  (submodule + nested gitdir + scan cases), `tests/test_lock_namespace_worktrees.sh`
  (nested gitdir case).
- **Verification:** resolver 162/162, namespace 53/53; mutants M11–M14
  (drop `--same-repo` in stale_lock / the `--branch` root / the dir-error
  propagation / the same-repo comparison) each turn the suite red — M12
  reproduces the reported superproject deletion.

### Change Request 2 (2026-12-16 18:31)
- **Requested by user:** eight review concerns, each reproduced before fixing.
- **Changes made:**
  1. Submodule primary: `classify_record` counts records; the first one git
     lists is always the main worktree → `MAIN` whatever its path (a
     submodule's main record names its gitdir under the superproject's
     `.git/modules`).
  2. Swapped / moved directories: a `USABLE` record must agree three ways
     (registered admin dir == the checkout's `--absolute-git-dir`, HEAD ==
     the branch); a mismatch is `STALE` (existing remedy: "moved by hand →
     git worktree repair"), refused everywhere, including forced removal.
  3. Data branch: `--branch aitask-data` is a usage error; a record at a
     protected path (git common dir or inside it, an ancestor of it or of
     the main root, the `.aitask-data` worktree) is `UNSAFE`, and the
     forced fallback re-checks the same set. `integration_branch_name_ok`
     returns 5 for the data branch (writer refusal), and `mode_for` refuses
     it in branch, base or target (`reserved:data_branch`).
  4. Scan: a directory is absent only when nothing (not even a dangling
     link) is there and its parent is a real directory.
  5. `mode_for` resolves the same-repo main root before the legacy probe.
  6. `owned_worktree_state`: registered but the ref is gone →
     `BRANCH_MISSING` (new `wt=` value and `REFUSED` code).
  7. `--exclude` is applied inside the scan, before anything is read.
  8. `test_stale_lock.sh` derives the expected root independently
     (git-dir vs common-dir; core.worktree else parent; accepted only when
     its own common dir matches, otherwise the refusal is asserted).
- **Not changed (scope):** no new classifier state (all six consumers and
  task-abort.md's remedy list keep working); plain `remove` without
  `--branch` still takes `dirname(common-dir)` as the main root — a
  pre-existing submodule defect, recorded below as an upstream defect.
- **Verification:** resolver 213/213; stale_lock passes in a primary (134),
  an independent separate-git-dir checkout (134), a linked worktree of one
  (130, refusal asserted) and a linked worktree of an ordinary repo (134);
  mutants M15–M24 each turn the suite red.

### Change Request 3 (2026-12-16 23:21)
- **Requested by user:** four review concerns (three blocking, one
  follow-up), each reproduced or confirmed before fixing.
- **Changes made:**
  1. Relative registrations (`worktree.useRelativePaths` /
     `--relative-paths`): `admin_dir_for` resolves a relative gitdir
     pointer against its admin dir and compares canonically (the literal
     absolute match stays for a target that no longer exists). Swap
     protection is unchanged.
  2. Crew worktrees: the protected-path policy moved to one shared function,
     `ait_worktree_path_protected` in `lib/data_symlinks.sh`, which adds the
     AgentCrew area (`.aitask-crews/`, lib/agentcrew_utils.sh) to the git dir,
     its ancestors, the main root and `.aitask-data`. The classifier and the
     integration helper both call it.
  3. Destination check: `owned_worktree_state` reports `UNSAFE` when
     `aiwork/<name>` would land in a protected place (judged by its
     nearest existing ancestor, so a symlinked external `aiwork/` stays
     allowed); `ensure` refuses before cutting a branch or adding a worktree.
  4. (follow-up disposition, done inline — 3 lines) `ait_task_data_is_legacy`
     takes an optional validated root; `mode_for` passes its same-repo root.
- **Verification:** resolver 235/235; mutants M25–M27 each turn it red.

### Change Request 4 (2026-12-17 10:07)
- **Requested by user:** five review concerns (three blocking, two
  follow-up), each verified before fixing.
- **Changes made:**
  1. Crew layout under any checkout: `ait crew init` creates
     `.aitask-crews/crew-<id>` relative to the checkout it runs in, so
     `ait_worktree_path_protected` now protects any path with a
     `.aitask-crews` component (raw or canonical). Branch names are never
     consulted (`crew-like` stays an ordinary task branch).
  2. Nested registrations: `classify_record` keeps every record path;
     `cmd_remove` refuses a target with another registered worktree
     strictly beneath it (`WORKTREE_KEPT nested_worktree <path>`) before
     `git worktree remove` or the rm fallback — with or without `--branch`.
  3. Destination check runs for every classifier state; a protected
     destination yields `UNSAFE` (found= keeps any foreign record as
     evidence) and `REFUSED UNSAFE <worktree= path>`, so no
     `git worktree move` into it is ever suggested.
  4. (follow-up, done inline) Identity check is constant-cost: the admin dir
     is located from the checkout and validated against trusted metadata
     (direct child of <common>/worktrees, relative-aware `gitdir` backlink
     == this checkout, admin `HEAD` == `ref: <branch>`). The registry scan
     remains only as the forced-fallback admin-cleanup fallback. Measured:
     3 resolves 82 → 71 ms with 50 extra worktrees, 66 ms with none
     (old helper ~40 ms; the residual is the fixed rev-parse + canon cost).
  5. (follow-up, done inline) The relative-registration fixture is gated on a
     plain-git probe in a throwaway repo, with a SKIP line.
- **Open documentation item:** the new removal reason `nested_worktree` is
  documented in the helper header but not yet in
  `.claude/skills/task-workflow/task-abort.md`'s remedy list — that file holds
  another session's uncommitted edits, so it is left untouched here.
- **Verification:** resolver 250/250; mutants M28–M30, and M16b/M25b re-run
  against the new identity code, each turn it red.

### Change Request 5 (2026-12-17 11:06)
- **Requested by user:** two concerns (one blocking, one follow-up).
- **Changes made:**
  1. Reftable: `record_identity_ok` keeps the containment and backlink
     validation, then asks `git --git-dir=<validated admin> symbolic-ref -q
     HEAD` (a reftable repo leaves `ref: refs/heads/.invalid` in the admin
     HEAD file). Capability-gated reftable fixture (integration ensure /
     resolve / re-run, task worktree resolve / remove); mutant M31 (the literal
     file read) turns it red; swap mutant M16c still red.
  2. (follow-up, done inline — the other session's edits to task-abort.md are
     now committed, t2536) `.claude/skills/task-workflow/task-abort.md`:
     `unsafe_path` split into malformed vs protected with separate remedies;
     new `nested_worktree` reason and remedy. The three tracked remote
     prerenders were refreshed by rendering `aitask-pick` for the remote
     profile per agent (only the three task-abort.md copies changed);
     `aitask_skill_verify.sh` OK, `test_skill_render_task_workflow.sh` 411/411.
- **Verification:** resolver 256/256.

### Change Request 6 (2026-12-17 11:20)
- **Requested by user:** two concerns on the round-5 doc text (one blocking,
  one follow-up), both confirmed.
- **Changes made:**
  1. `task-abort.md` `nested_worktree` remedy: a crew workspace is cleaned
     from the enclosing checkout, `(cd <path> && ./ait crew cleanup --crew
     <id>)` (crew paths resolve against the cwd), then the abort is re-run
     from the primary root; crews are never `git worktree move`d (cleanup
     only finds `.aitask-crews/crew-<id>`); generic move advice is kept for
     other nested checkouts. Three remote prerenders re-rendered.
  2. (follow-up, done inline) The helper header and the remedy now promise
     only that the NAMED worktree is kept; other candidates in the same run
     (an unregistered conventional leftover) are still processed.
- **Verification:** `aitask_skill_verify.sh` OK; prerender diffs identical
  to the source diff.

### Change Request 7 (2026-12-17 12:20)
- **Requested by user:** one blocking concern, confirmed: the remedies said
  "re-run (the abort)", which replays the lock release / status revert after
  the task may already have been picked again.
- **Changes made:** `task-abort.md` gains one rule, "Retrying the teardown
  after a remedy: the teardown only, never the abort", and every remedy
  (locked, unsafe_path malformed/protected, nested_worktree crew/other) now
  says "retry the teardown". The retry runs only the worktree helper from the
  primary root, after (1) proving the task was not re-picked — the strict
  `aitask_lock.sh --list --batch` verdict (`LOCKS_OK`/`LOCKS_UNINITIALIZED`,
  no `LOCK:<N>|` line; `--check` fails open on an unreadable lock branch),
  plus reverted status and empty assignee; any doubt keeps the checkout — and
  (2) retrying without `--force` first, forcing only on the user's explicit
  confirmation that the dirty changes belong to the aborted task. Three remote
  prerenders re-rendered (diffs identical to the source).
- **Verification:** `aitask_skill_verify.sh` OK; render tests 411/411.

### Change Request 8 (2026-12-17 12:40)
- **Requested by user:** two blocking concerns on the retry rule, confirmed.
- **Changes made (task-abort.md):** a retry runs
  `aitask_task_worktree.sh remove <task_name> --branch aitask/<task_name>`
  (registry-bound only, never the conventional-directory fallback, which may
  by now hold something else — the resolver test's moved-worktree +
  occupied-conventional-path case covers that helper behaviour), and a retry
  is never forced: a `dirty` result stops and keeps the checkout, leaving any
  discard to the user by hand (no stale-check-then-force window). Three remote
  prerenders re-rendered (diffs identical to the source).
- **Verification:** `aitask_skill_verify.sh` OK; render tests 411/411.

### Change Request 9 (2026-12-17 15:03)
- **Requested by user:** one blocking concern, confirmed: any check-then-remove
  retry races a concurrent claim once the abort has released ownership (a
  non-forced remove still deletes a checkout holding only ignored files).
- **Changes made (task-abort.md):** the retry rule is replaced by "After
  `RESIDUE`, recovery is the user's, never an automatic retry": the agent
  reports each kept item with its remedy and never retries the teardown or
  re-runs any part of the abort; every remedy ends with "remove what is left by
  hand", done by the user once sure the task has not been picked up again.
  Three remote prerenders re-rendered.
- **Verification:** `aitask_skill_verify.sh` OK; render tests 411/411.

## Final Implementation Notes
- **Actual work done:**
  - `lib/stale_lock.sh`: one lock namespace per repository. A checkout whose
    `.git` is a FILE resolves the main checkout's root (`--git-dir` vs
    `--git-common-dir` probes + `ait_main_worktree_root --same-repo`); an
    independent checkout keeps its own root; an indeterminate layout makes
    `ait_lock_dir` fail with a warning naming `AITASKS_LOCK_DIR` (the
    override still wins). A primary checkout spawns no git.
  - `lib/data_symlinks.sh`: `ait_main_worktree_root <dir> --same-repo`
    (opt-in: the chosen root's common dir must equal ours) and the shared
    protected-path policy `ait_worktree_path_protected <path> <main> <common>`
    (git dir and inside it, ancestors of it / the main root, `.aitask-data`,
    any `.aitask-crews` component; non-existent paths judged by their nearest
    existing ancestor).
  - `aitask_task_worktree.sh`: `--branch <name>` for resolve/remove (no
    conventional-path fallback; reserved `aitask-data` refused; main root via
    `--same-repo`, unprovable → exit 3). Classifier hardening for every caller:
    first record = `MAIN`; a USABLE record must pass a constant-cost identity
    check (admin dir from the checkout, contained in `<common>/worktrees`,
    relative-aware `gitdir` backlink == this checkout, HEAD via
    `git --git-dir=<admin> symbolic-ref` — reftable-safe), else `STALE`;
    protected paths → `UNSAFE`; removal refuses a target with another
    registered worktree beneath it (`WORKTREE_KEPT nested_worktree`); the
    forced fallback re-checks the protected set.
  - `aitask_integration.sh` (new): `resolve`, `ensure`, `active-children`,
    `final-status` — grammar below.
  - `lib/integration_fields.sh`: `integration_branch_name_ok` returns 5 for
    the task-data branch (writer refusal); `ait_task_data_is_legacy [root]`.
  - `.claude/skills/task-workflow/task-abort.md` (+3 remote prerenders):
    `unsafe_path` split into malformed/protected, new `nested_worktree`
    remedy (crew cleanup from the enclosing checkout), and after `RESIDUE`
    recovery is the user's by hand — the agent never retries the teardown.
  - Whitelist (5 touchpoints) and `merge-mutex.md` (one paragraph).
- **Deviations from plan:** nine review rounds widened the scope well past the
  plan (see Post-Review Changes 1–9): the classifier hardening, the shared
  protected-path policy, the YAML child scan, `BRANCH_MISSING`, and the
  task-abort.md remedies were not in the approved plan.
- **Issues encountered:** a tab IFS collapsed empty scan fields (switched to
  `\x1f`); `ait_canon_path` only accepts directories (protected check placed
  after the STALE test); `check_lock` fails open, so the abort text first used
  `--list --batch` — later superseded by removing automatic retries entirely.
  The shared working tree held another session's uncommitted hunk in
  `lib/integration_fields.sh` (the YAML glue import change); this task's
  commit carries only its own hunks (temp index), verified in an isolated
  worktree.
- **Key decisions:** no new classifier state (six consumers + task-abort.md
  keep working) — identity mismatch maps to `STALE`, protected paths to
  `UNSAFE`; crews identified by path layout, never by branch name; a retry
  after a released abort cannot be made race-free, so it is not automated.
- **Documentation review:** `website/content/docs/development/merge-mutex.md`
  — level=ok, prose=ok (one staged-contrast phrasing fixed),
  reader=not-run(not-beginner), claims=ok (re-stamped after the stale_lock.sh
  changes), 0 unresolved. Other-session doc pages excluded at the user's choice.
- **Upstream defects identified:**
  - `.aitask-scripts/aitask_task_worktree.sh:140 — without --branch, MAIN_ROOT is dirname(git-common-dir), which is <super>/.git/modules inside a submodule, so plain resolve/remove there runs against the superproject (the --branch path uses the checked --same-repo root)`
  - `tests/test_task_workflow_reentry_drift.sh — 4/96 guards fail on a clean HEAD checkout (pa-reentry-preflight-is-on-the-implement-arm, pa-postimpl-explains-the-omission; a sed expression error), independent of this task`
- **Notes for sibling tasks:**
  - **Mode is derived only by `aitask_integration.sh`.** With
    `AIT_INTEGRATION_PREVIEW` unset every verb answers as for an undeclared
    task and reads nothing; legacy mode is always `NONE`. Exit 0 result,
    1 refusal/error (stdout empty unless stated), 2 usage.
  - `resolve <id>` →
    `NONE` | `INTEGRATION:<branch>|<base>|<target>|parent=<N>|worktree=<path>|cut=<yes|no>|wt=<STATE>|landing=<none|intent|landed>|found=<path>`.
    `worktree=` is always `aiwork/<parent_task_name>` relative to the main
    root. `wt=` values: `NONE USABLE ELSEWHERE BRANCH_EXISTS BRANCH_MISSING
    PATH_EXISTS STALE LOCKED MAIN UNSAFE` — **only `USABLE` licenses working
    in `worktree=`**. `found=` is the registered record's path when not
    USABLE (percent-encoded on `|`/control chars).
  - `ensure <parent>` → `CREATED|EXISTS <path>` then
    `DATA <LINKED|ALREADY_LINKED|NOT_INITIALIZED|LEGACY_MODE>`, or
    `NOT_INTEGRATION`, or `REFUSED <code> …` with codes `CHANGED LANDING
    ELSEWHERE STALE LOCKED MAIN UNSAFE BRANCH_EXISTS BRANCH_MISSING
    PATH_EXISTS BASE_MISSING` (recovery on stderr, absolute `printf %q`
    paths). It never repairs, prunes or adopts.
  - `active-children <parent> [--exclude <child>]` →
    `ACTIVE:<child>|<shared|own|none|unknown>|<plan>` lines or `NONE`, then
    one `DIRTY:<n>|no_worktree|unknown:<state>|unknown:git_failed`.
    `final-status <parent>` → `CHILD:` lines, `PENDING:`, `INTEGRATION_TIP:`,
    `TARGET_TIP:`, `TARGET_IN_INTEGRATION:`, `AHEAD_BEHIND:`, `LANDING:`,
    `LANDING_IN_TARGET:`. Any unreadable child dir/file/plan → exit 1, nothing
    printed.
  - **Locks:** every worktree of a repository shares one `ait_lock_dir`
    base (the main checkout's). `ensure` serializes on `child_<N>`; t2510_5's
    `final-land`/`reconcile` must write every `integration_landing` change
    while holding `child_<N>`.
  - **t2510_3:** a route that calls `resolve` without `ensure` uses
    `worktree=` only when `wt=USABLE`; every other value stops with its
    recovery text.
  - **Worktree classifier:** use `--branch <integration_branch>` for the
    integration worktree; it never touches the conventional path, refuses
    `aitask-data`, protected paths and nested registrations.
