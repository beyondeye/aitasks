---
Task: t2494_fix_gate_dry_run_force_and_unscoped_data_pushes.md
Base branch: main
Output branch: main
---

# t2494 — refuse `--gate` + `--dry-run`; publish only the task-data ref from `./ait git push`

## Context

Two defects carried over from t2476's review:

1. `Engine.run()` (`.aitask-scripts/lib/gate_orchestrator.py:411`) returns
   `self._force_one(gate)` at :420, before the `dry_run` branch at :446. So
   `ait gates run <id> --gate X --dry-run` silently ignores `--dry-run`: the
   "preview" dispatches the verifier and appends to the ledger. t2476 only made
   the `/aitask-run-gates` skill reject the pair. The engine still accepts it.
2. `_task_push_once` (`.aitask-scripts/lib/task_utils.sh:2179`) is
   `git push --quiet` with no refspec, run in the `.aitask-data` worktree. That
   worktree shares the code checkout's git config, so `remote.<r>.push`
   refspecs or `push.default=matching` also publish `main` from it. Every
   `./ait git push` goes through it: `task_git_push` → `task_push` →
   `_task_push_once`. That includes the task-workflow procedures the task lists
   (crash-recovery, plan-approved-stop, task-data-push and the Step 9 push), and
   `task_data_converge` (task_utils.sh:3115).

Approach: fix both at the source. Refuse the flag pair in the engine. Make the
one push primitive publish **exactly `refs/heads/aitask-data`**, so every
`./ait git push` caller is fixed at once and no procedure text changes. An
invalid data-branch configuration is a **terminal refusal**: nothing is
pushed, and no retry pull or fast-forward runs. The push keeps **git's own
push destination**.

Plan review (round 1) found three blocking defects in the first draft, all
confirmed against the code:
- a same-name check let `main → origin/main` publish from `.aitask-data`;
- a refusal fell through to `task_push`'s retry `pull --rebase`, which pulled
  the misconfigured upstream into the data worktree;
- an explicit `branch.<b>.remote` silently overrode `pushRemote`/`pushDefault`.

Round 2 found three more, also confirmed:
- `config --get` read the last of several `merge` values, while git's own
  upstream resolution used another;
- a target changed between attempts (e.g. by a pre-push hook) was pulled
  before the re-check;
- a refusal detected inside `$( _task_push_once )` lost its reason with the
  subshell.

Round 3 found two more, also confirmed:
- refusing multi-valued *scalar* keys broke supported `-c` overrides;
- an `@{upstream}` string check made the push depend on local tracking-ref
  state.

Round 4 found that the explicit refspec also bypassed git's own refusals:
`push.default=nothing`, and `push.default=upstream` with a different push
remote. The resolver now evaluates the effective `push.default` as git does
whenever no push refspec is configured.

Round 5 found that the push-policy refusals also blocked converge's
incoming-only fast-forward. The resolver is now split into an incoming
identity stage, which fetch, fast-forward and pull need, and an outgoing
push-policy stage, which runs only where a push follows.

This revision addresses all ten. Earlier rounds produced:
- the single-value rule applies to `branch.aitask-data.merge` only;
- scalar keys are read at git's effective value;
- the destination is validated from config alone;
- the resolver runs in the caller and binds a key;
- the retry pull takes the checked upstream explicitly.

## Changes

### 1. Engine: refuse `--gate` with `--dry-run`

`.aitask-scripts/lib/gate_orchestrator.py`, top of `Engine.run()`, before
`_read_state()`, so the refusal does not depend on task state:

```python
if gate is not None and dry_run:
    self.reports.append(
        "--gate and --dry-run cannot be combined: --gate force-runs the gate "
        "(runs its verifier and appends to the ledger). Use --dry-run alone "
        "to preview what would be dispatched.")
    return 2
```

- Module docstring CLI line → `[--gate NAME | --dry-run]`.
- `.aitask-scripts/aitask_run_gates.sh` header comment (:11) and `--help` (:58)
  → `[--gate <name> | --dry-run]`.
- `aidocs/gates/aitask-gate-framework.md:266` → `[--gate <name> | --dry-run]`,
  plus one line saying the pair is refused.
- `website/content/docs/commands/gates.md` (`ait gates run` option table, the
  `--gate` row) and `website/content/docs/skills/aitask-run-gates.md` (the
  `--gate` row): add "Cannot be combined with `--dry-run`; the pair is refused
  and nothing runs."

### 2. Publish only the task-data ref

All in `.aitask-scripts/lib/task_utils.sh`.

**2a. One resolver, `_task_push_target`, always called in the caller's own
shell.** It is never called inside `$( )`, so its result globals are always
the caller's (review round 2, concern 3):

```bash
# _task_push_target -> 0 resolved / 1 refused. Sets:
#   _TASK_PUSH_LEGACY       1 in legacy mode (plain push, nothing else set)
#   _TASK_PUSH_UP_REMOTE    the checked upstream remote (fetch / pull side)
#   _TASK_PUSH_REMOTE       the push destination (git's precedence, see below)
#   _TASK_PUSH_SRC          the commit refs/heads/aitask-data points at now
#   _TASK_PUSH_DST          refs/heads/aitask-data
#   _TASK_PUSH_KEY          "<up_remote>|<push_remote>" — the binding identity
#   _TASK_PUSH_REFUSAL / _TASK_PUSH_REFUSAL_DETAIL   reason code + one line
_task_push_target() {
    … reset all globals …
    _ait_detect_data_worktree
    if [[ "$_AIT_DATA_WORKTREE" == "." ]]; then _TASK_PUSH_LEGACY=1; return 0; fi
    local want="refs/heads/${AIT_DATA_BRANCH_NAME}" b="branch.${AIT_DATA_BRANCH_NAME}"
    local head_ref remotes merges push_remote src pushspecs mode
    head_ref="$(_task_push_git symbolic-ref --quiet HEAD 2>/dev/null)" || head_ref=""
    [[ "$head_ref" == "$want" ]] || { _task_push_refuse push_target_invalid \
        "the task-data worktree has ${head_ref:-a detached HEAD} checked out, not ${want}"; return 1; }
    # Scalar keys (.remote, .pushRemote, remote.pushDefault): git's effective
    # value is the LAST one, with -c overrides (AIT_PUSH_GIT_OPTS) last of
    # all, which is exactly what `config --get` returns. They are never
    # refused for having several values: a saved value plus a per-call -c
    # override is the gateway's supported shape.
    remotes="$(_task_push_git config --get "${b}.remote" 2>/dev/null)" || remotes=""
    # .merge is genuinely multi-valued: pull, merge and @{upstream} read the
    # whole list, not the value --get returns. It must hold exactly one value.
    merges="$(_task_push_git config --get-all "${b}.merge" 2>/dev/null)" || merges=""
    if [[ -z "$remotes" || -z "$merges" ]]; then
        _task_push_refuse no_upstream "${AIT_DATA_BRANCH_NAME} has no upstream branch"; return 1
    fi
    if [[ "$merges" == *$'\n'* ]]; then
        _task_push_refuse push_target_invalid "${b}.merge has more than one value"; return 1
    fi
    if [[ "$remotes" == "." || "$merges" != "$want" ]]; then
        _task_push_refuse push_target_invalid \
            "${AIT_DATA_BRANCH_NAME} tracks ${remotes}/${merges#refs/heads/}, not <remote>/${AIT_DATA_BRANCH_NAME}"; return 1
    fi
    # No @{upstream} / remote-tracking-ref check here: the destination is
    # validated from CONFIG alone. A missing local tracking ref (a fresh clone,
    # a pruned ref) or a custom fetch mapping (refs/remotes/origin/task-mirror)
    # does not stop a correct push, and the push itself restores the ref. The
    # local tracking state is converge's concern, not the push's (see 2d).
    # git's own push-remote precedence for a remote-less `git push`, each key
    # at its effective (last) value.
    push_remote="$(_task_push_git config --get "${b}.pushRemote" 2>/dev/null)" || push_remote=""
    [[ -n "$push_remote" ]] || push_remote="$(_task_push_git config --get remote.pushDefault 2>/dev/null)" || push_remote=""
    [[ -n "$push_remote" ]] || push_remote="$remotes"
    [[ "$push_remote" != "." ]] || { _task_push_refuse push_target_invalid \
        "the push remote for ${AIT_DATA_BRANCH_NAME} is the local repository"; return 1; }
    # Preserve git's own REFUSALS for a remote-less push (round 4). git
    # consults push.default only when the push remote has no remote.<r>.push
    # refspec; then the effective mode (last value, -c wins, unset = simple)
    # decides:
    #   nothing  -> git refuses every remote-less push       -> refuse
    #   upstream -> refused when push_remote != the upstream remote -> refuse
    #   simple   -> central: needs a same-name upstream (already required);
    #               triangular: acts as current               -> allowed
    #   current | matching                                    -> allowed (the
    #               explicit refspec narrows matching to aitask-data alone)
    #   anything else -> git rejects the config               -> refuse
    # With a remote.<r>.push refspec present, git pushes those refspecs and
    # ignores push.default. That is not a refusal: the data branch is published,
    # and the refspec's code branches are not (the defect this task fixes).
    pushspecs="$(_task_push_git config --get-all "remote.${push_remote}.push" 2>/dev/null)" || pushspecs=""
    if [[ -z "$pushspecs" ]]; then
        mode="$(_task_push_git config --get push.default 2>/dev/null)" || mode=""
        case "${mode:-simple}" in
            nothing)
                _task_push_refuse push_target_invalid "push.default=nothing refuses a push with no refspec; nothing pushed"; return 1 ;;
            upstream|tracking)
                [[ "$push_remote" == "$remotes" ]] || { _task_push_refuse push_target_invalid \
                    "push.default=${mode} refuses pushing to '${push_remote}', which is not the upstream remote '${remotes}'; nothing pushed"; return 1; } ;;
            simple|current|matching) ;;
            *)
                _task_push_refuse push_target_invalid "push.default has an unknown value '${mode}'; nothing pushed"; return 1 ;;
        esac
    fi
    src="$(_task_push_git rev-parse --verify --quiet "${want}^{commit}")" \
        || { _task_push_refuse push_target_invalid "cannot read ${want}"; return 1; }
    _TASK_PUSH_UP_REMOTE="$remotes"; _TASK_PUSH_REMOTE="$push_remote"
    _TASK_PUSH_SRC="$src"; _TASK_PUSH_DST="$want"; _TASK_PUSH_KEY="${remotes}|${push_remote}"
}
```

**Two stages (round 5).** The sketch above is split at the push-remote line:
- **`_task_data_upstream_check`** is the *incoming* identity stage. It covers
  the branch identity, exactly one `merge` value equal to
  `refs/heads/aitask-data`, and an effective `branch.aitask-data.remote` that
  is not `.`. It sets `_TASK_PUSH_UP_REMOTE` and `_TASK_PUSH_UP_KEY` (the
  upstream remote) and refuses with the same codes. Fetch, fast-forward and
  pull need exactly this, and it says nothing about push policy.
- **`_task_push_target`** is the *outgoing* stage. It calls
  `_task_data_upstream_check` first, then resolves the push remote, applies the
  `push.default` refusals, reads the source commit and sets `_TASK_PUSH_KEY`
  (`<up_remote>|<push_remote>`). Only a path that is about to push calls it.

Helpers:
- `_task_push_refuse <code> <detail>` sets the two refusal globals.
- Every `$( )` in the sketch only *reads* config. None of them can refuse, so
  no refusal state is ever set inside a subshell.

Each rule and what it addresses:
- **Branch identity (round 1, concern 1).** The worktree must have exactly
  `refs/heads/aitask-data` checked out. This is the full symbolic ref, so a tag
  of that name cannot stand in for the branch. Upstream must be exactly
  `<remote>/aitask-data`, and a checkout on `main`, a detached HEAD or an
  upstream of another name is refused. `AIT_DATA_BRANCH_NAME` comes from
  `data_symlinks.sh:49`, already sourced.
- **Config read the way git reads it (rounds 2 and 3).**
  - `branch.aitask-data.merge` is the one multi-valued key. Pull, merge and
    `@{upstream}` consume its whole list, so it must hold **exactly one**
    value, `refs/heads/aitask-data`. A second value is refused.
  - The scalar keys (`branch.aitask-data.remote`, `.pushRemote`,
    `remote.pushDefault`) are read at git's **effective** value, the last one,
    with `-c` overrides winning. A saved `remote.pushDefault=origin` plus
    `./ait git -c remote.pushDefault=fork push` therefore pushes to `fork`,
    exactly as git would.
  - With one merge value and the effective remote checked, git's own upstream
    resolution, through whatever fetch mapping is configured, names the
    checked remote branch. So the converge fast-forward and the counts agree
    with the checked target without any string check on the local
    tracking-ref name.
- **git's push refusals are preserved (round 4).** The explicit refspec
  narrows *which refs* move. It must not override a configuration under which
  git would refuse the push. With no `remote.<pushremote>.push` refspec, the
  effective `push.default` is evaluated exactly as git does:
  - `nothing` is refused;
  - `upstream`/`tracking` is refused when the push remote differs from the
    upstream remote;
  - an unknown value is refused;
  - `simple`, `current` and `matching` are allowed.
  The `-c` overrides are honoured through `AIT_PUSH_GIT_OPTS`, like every
  other key. Every refusal comes out of the resolver, so it is terminal
  before any transfer and before any retry pull (2d). A configured
  `remote.<r>.push` refspec is not a refusal: it is the case that leaked code
  branches, and the data branch alone is published.
- **Destination validation does not depend on local tracking state (round 3,
  concern 2).** The push is validated from config alone. An absent
  `refs/remotes/origin/aitask-data` (fresh clone, pruned) or a custom fetch
  mapping does not stop a correct push. Converge keeps its existing
  `_task_push_upstream` requirement, which it needs for the fetch and the
  fast-forward, and reports `no_upstream` as it does today.
- **The push destination is preserved (round 1, concern 3).** git's precedence
  for a remote-less push: `pushRemote`, then `remote.pushDefault`, then
  `branch.aitask-data.remote`. Only the **ref set** is narrowed, never the
  repository.
- **Legacy mode is unchanged** (the project keeps legacy mode).

**2b. `_task_push_once` never resolves anything.** It pushes the target its
caller just resolved; a `$( )` subshell inherits the globals:

```bash
_task_push_once() {
    if [[ "${_TASK_PUSH_LEGACY:-}" == 1 ]]; then _task_push_git push --quiet; return; fi
    if [[ -z "${_TASK_PUSH_DST:-}" ]]; then
        echo "aitask: internal: push target not resolved; nothing pushed" >&2; return 3
    fi
    _task_push_git push --quiet --no-follow-tags --no-recurse-submodules \
        "$_TASK_PUSH_REMOTE" "${_TASK_PUSH_SRC}:${_TASK_PUSH_DST}"
}
```

The explicit refspec makes git ignore `remote.<r>.push` and `push.default`, the
same shape as `publish-data` (`aitask_web_merge.sh:563`). Return 3 is only a
fail-closed guard for a caller that forgot to resolve. Both real callers
resolve first, so no refusal reason ever lives in a subshell.

**2c. The retry pull is bound to the checked upstream (round 2, concern 2).**
`_task_pull_rebase` gains optional trailing `<remote> <ref>` arguments, passed
on to `_ait_owned_pull … pull --rebase --no-autostash --quiet <remote> <ref>`.
With an explicit source, `git pull` fetches that ref and rebases onto it, and
does not read `branch.*.merge` at all. A config change between the check and
the pull therefore cannot redirect it. `task_sync` and the gateway keep calling
it with no arguments, so their behaviour is unchanged. Before relying on this,
the implementation checks that `_ait_owned_pull` forwards trailing argv
unchanged and that its ownership evidence (orig-head, mutex, sentinels) does
not depend on argv shape. That check is recorded in the final notes, and the
retry tests below exercise it.

**2d. Refusal and target changes are terminal, decided in the caller.**
- `task_push`:
  1. **Preflight** (before the loop): `_task_push_target`. If it refuses →
     terminal. Otherwise save `bound_key=$_TASK_PUSH_KEY`.
  2. **Each attempt**: call `_task_push_target` again (picks up the new tip
     after a rebase). Terminal if it refuses or if `_TASK_PUSH_KEY !=
     bound_key`; in that case the refusal is `push_target_invalid` with "the
     push target changed during the push cycle (<old> → <new>)". Then
     `push_err="$(_task_push_once 2>&1)"`.
  3. **Before each retry pull**: the same re-validation. Then
     `_task_pull_rebase "$_TASK_PUSH_UP_REMOTE" "$_TASK_PUSH_DST"` in branch
     mode, or `_task_pull_rebase` with no arguments in legacy mode. A target
     changed by a pre-push hook during the failed attempt is caught here,
     before anything is pulled.
  4. **Terminal outcome**: `TASK_PUSH_STATUS=failed`,
     `TASK_PUSH_REASON=$_TASK_PUSH_REFUSAL` (parent globals, so `--batch`
     prints `FAILED:<that reason>:<n>`), and `TASK_PUSH_UNPUSHED` computed.
     Then `_task_push_warn " (${_TASK_PUSH_REFUSAL_DETAIL}; nothing further was
     pushed or pulled)"` and `return 0`. `_task_push_warn`'s "silent at 0
     unpushed" rule would hide a refusal, so the refusal gets its own `warn`
     line when the unpushed count is 0.
- `task_data_converge`. It separates the incoming path from the outgoing one
  (round 5):
  - **Incoming.** Run `_task_data_upstream_check` after the existing
    `_task_push_upstream` check and save `_TASK_PUSH_UP_KEY`. Repeat it with
    the key comparison **at the top of each pass**, before the fetch and before
    the `--ff-only` merge. A behind-only checkout therefore still
    fast-forwards under `push.default=nothing` or an upstream-only policy with
    a different push remote, exactly as today, and publishes nothing.
  - **Outgoing.** Run `_task_push_target` **only in the ahead arm, immediately
    before `_task_push_once`**. On its first call there, bind `_TASK_PUSH_KEY`.
    A later pass (the lost-race `continue`) must reproduce the same key.
  - A refusal or key change on either path → `failed` /
    `$_TASK_PUSH_REFUSAL`, `_task_converge_warn`, `return 0`.

  `task_push` uses `_task_push_target` throughout, since every one of its
  paths pushes. Its retry pull is bound to `_TASK_PUSH_UP_REMOTE`, which the
  outgoing stage sets through its call to the incoming stage. The
  fast-forward keeps using `$upstream` from `_task_push_upstream`. With exactly
  one `merge` value and the effective remote checked, that is git's mapping of
  the checked `<remote>/aitask-data`, whatever the local tracking ref is
  called.
- The new reason code `push_target_invalid` gets a `_task_push_reason_hint` arm:
  "the task-data worktree is not on the aitask-data branch tracking
  <remote>/aitask-data; nothing was pushed or pulled — run './ait git-health',
  and 'ait setup' to repair the data branch". The `no_upstream` refusal reuses
  its existing code and hint. Add `push_target_invalid` to the
  `FAILED:<reason>:<count>` list in `website/content/docs/commands/sync.md:308`.

### 3. Prose that becomes false after change 2

- `aitask_web_merge.sh` `cmd_publish_data` header comment (~:508-520): drop
  "`./ait git push` runs a bare push". `publish-data` stays the checked route,
  with legacy routing to `publish-main`, `--data-only` and the primary-target
  refusal.
- `.claude/skills/aitask-web-merge/SKILL.md` 6b (:460-463): the reason given
  for not using `./ait git push` becomes "it pushes without the checks below,
  and in a project that keeps its task data on `main` it is a plain push of
  `main` past the 6a check".
- `.claude/skills/aitask-wrap/SKILL.md.j2` 4e (:310-313): the same kind of
  reword (`publish-data --data-only` re-checks the framework's own worktree and
  branch at push time, and refuses rather than fall back). Then regenerate the
  six wrap goldens (`tests/golden/skills/aitask-wrap/SKILL-{default,fast,remote}-{claude,codex}.md`)
  with the `skill_template.py` loop in
  `aidocs/framework/skill_authoring_conventions.md`. Review the diff: only this
  paragraph should change.
- The task-workflow procedures keep `./ait git push`, which is now correct as
  written.

### 4. Tests

**`tests/test_gate_orchestrator.sh`:** new `test_gate_dry_run_refused`, run
after `test_gate_force`. A machine gate `g` whose stub verifier appends `pass`.
Run `orch … --gate g --dry-run`, then assert:
- exit 2,
- the output contains "cannot be combined",
- the task file is byte-identical (md5),
- `count_status … pass` is 0.
Pre-fix control: write this test first and run it before the engine edit. It
must fail there (exit 0, one `pass` block), which shows the test can see the
bug. The baseline needs no stash or restore, because the edit is not made yet.

**`tests/test_task_push.sh` — fixture migration.** `setup_branch_mode` turns
the moved clone into the real data branch. It renames `main` to `aitask-data`,
pushes it with `-u origin aitask-data`, points the bare remote's `HEAD` at
`refs/heads/aitask-data`, and deletes remote `main` and local `origin/main`.
Second clones in `advance_remote` / `force_remote_conflict` then check out and
push `aitask-data` by default. The branch-mode tests (2, 4, 7, 11, 11b, 14, 18,
18b, 27, 44, plus any others that set `_AIT_DATA_WORKTREE=".aitask-data"`) are
re-run. Any literal `main` reference they carry is retargeted, and each change
is listed in the final notes.

**`tests/test_task_push.sh` — new tests on a real linked worktree.** The
config sharing *is* the hazard, so these tests use a linked worktree, not the
moved clone. New helper `setup_linked_data_worktree`: a bare `origin` with
`main` and `aitask-data`, a clone, and `git worktree add .aitask-data
aitask-data` with upstream `origin/aitask-data`. It mirrors
`tests/test_sync_branch_mode_automerge.sh:67-95`. Each case asserts local
`HEAD`, the data worktree's file set, and the relevant remote refs before and
after:

1. **Positive, matching + push refspecs.** Set
   `remote.origin.push=refs/heads/main:refs/heads/main` and
   `push.default=matching` in the shared config, then make a local `main`
   commit and a local data commit. `task_push` → `pushed`; origin
   `aitask-data` == the local data tip; origin `main` is unchanged.
   *Control:* a raw `git -C .aitask-data push` with the same config moves
   origin `main`.
2. **Same-named tag.** Create the tag `aitask-data` on an older commit, then
   run `task_push`. Origin `aitask-data` equals the branch tip, not the tag.
3. **Negative: linked data checkout on `main`.** Check out `main` (tracking
   `origin/main`) in `.aitask-data` and make a commit there. `task_push` →
   `failed` / `push_target_invalid`. Origin `main` and origin `aitask-data`
   are unchanged, and local `HEAD` is unchanged.
4. **Negative, no retry pull: `aitask-data` tracking `origin/main`.** Put a
   main-only file on origin `main`, set `branch.aitask-data.merge
   refs/heads/main`, and make a local data commit. `task_push` → `failed` /
   `push_target_invalid`. Local `HEAD` is unchanged, the main-only file is
   absent from the data worktree, and origin `main` and `aitask-data` are
   unchanged.
5. **Same as 4, through `task_data_converge`** → `failed` /
   `push_target_invalid`. `HEAD` is unchanged and no fast-forward from `main`
   happens.
6. **No upstream.** Unset `branch.aitask-data.merge`, then run `task_push`.
   Result: `failed` / `no_upstream`, nothing pushed, `HEAD` unchanged.
7. **Two remotes, `pushRemote`.** Add a second bare remote `fork` with
   `aitask-data`, and set `branch.aitask-data.pushRemote=fork`. `task_push`
   publishes to fork's `aitask-data`; origin `aitask-data` is unchanged.
   *Control:* a raw `git -C .aitask-data push` sends to `fork` too, so the
   destination is git's own.
8. **Two remotes, `remote.pushDefault=fork`** (no `pushRemote`). Same
   assertions as 7.
9. **Multi-valued merge (round 2, concern 1).** Put a main-only file on origin
   `main`, then `git config --add branch.aitask-data.merge refs/heads/main`
   *before* the existing `refs/heads/aitask-data` value (unset, add `main`, add
   `aitask-data`), and make a local data commit. Run `task_push`, then
   `task_data_converge`. Each → `failed` / `push_target_invalid` with the
   "more than one value" detail. Local `HEAD` is unchanged, the main-only file
   is absent from the data worktree, and both origin refs are unchanged.
   Repeat with the opposite value order.
10. **Target changed mid-cycle (round 2, concern 2).** Origin `main` carries a
    main-only file. Install a `pre-push` hook in the shared hooks dir that, on
    its first run only (a marker file), sets `branch.aitask-data.merge
    refs/heads/main` and exits 1. Make a local data commit, then run
    `task_push` and `task_push_report`. Assert:
    - the batch line is exactly `FAILED:push_target_invalid:1`;
    - stderr contains "changed during the push cycle" (or the
      "tracks origin/main" detail);
    - local `HEAD` is unchanged and the main-only file is absent;
    - origin `main` and `aitask-data` are unchanged;
    - the hook ran exactly once (no second attempt).
    *Control:* the same hook with `_task_pull_rebase` called with no arguments
    and no re-validation, i.e. the pre-fix loop shape inlined in the test.
    That pulls the main-only file in. It shows the scenario reaches the hazard.
11. **Late refusal reason is the caller's (round 2, concern 3).** A
    `pre-push` hook switches `pushRemote` to `fork` and exits 1 on its first
    run. Assert the batch line is exactly `FAILED:push_target_invalid:<n>` and
    stderr names both keys of the change (`origin|origin → origin|fork`).
    Assert neither remote was pushed. This pins that the reason and detail are
    read from the parent's resolution, not from a dead subshell.
12. **Bound retry pull still reconciles.** Origin `aitask-data` advances from a
    second clone (non-conflicting), then `task_push` → `pushed` after one
    retry. This pins the `<remote> <ref>` form of `_task_pull_rebase`, which
    the existing retry tests 4/44 also exercise after the fixture migration.
13. **Saved scalar plus a command-line override (round 3, concern 1).** Save
    `remote.pushDefault=origin`, then run `./ait git -c remote.pushDefault=fork
    push --batch` through the gateway (`task_git_push`, so the override
    travels in `AIT_PUSH_GIT_OPTS`). Assert the batch line is `PUSHED`, fork's
    `aitask-data` is the local tip, and origin's `aitask-data` is unchanged.
    *Control:* a raw `git -C .aitask-data -c remote.pushDefault=fork push` also
    goes to `fork`. Repeat with a saved `branch.aitask-data.pushRemote=origin`
    plus `-c branch.aitask-data.pushRemote=fork`.
14. **No local tracking ref (round 3, concern 2).** Delete
    `refs/remotes/origin/aitask-data` locally (config untouched), make a data
    commit and run `task_push`. Result: `pushed`, origin's `aitask-data` is the
    local tip, and the tracking ref exists again afterwards.
15. **Custom fetch mapping (round 3, concern 2).** Set
    `remote.origin.fetch=+refs/heads/aitask-data:refs/remotes/origin/task-mirror`
    and fetch, then run `task_push` → `pushed` to origin's `aitask-data`.
    `task_data_converge` with origin one commit ahead → `fast-forwarded`
    through `@{upstream}` = `origin/task-mirror`.
16. **`push.default=nothing`, no push refspec (round 4).** Make a local data
    commit and run `task_push` → `failed` / `push_target_invalid`. The detail
    names `push.default=nothing`, the remote refs do not move, local `HEAD` is
    unchanged, and no retry pull runs (origin is one commit ahead with a new
    file, and the file stays absent). *Control:* a raw
    `git -C .aitask-data push` is refused too. Also pass the setting as
    `./ait git -c push.default=nothing push --batch` →
    `FAILED:push_target_invalid:1`.
17. **`push.default=upstream` + `pushRemote=fork` (round 4).** `task_push` →
    `failed` / `push_target_invalid`. Fork's and origin's `aitask-data` do not
    move and `HEAD` is unchanged. *Control:* a raw push is refused the same
    way.
18. **`push.default=upstream`, central (no pushRemote).** `task_push` →
    `pushed` to origin's `aitask-data`.
19. **`push.default=nothing` plus `remote.origin.push=refs/heads/main:refs/heads/main`.**
    The refspec makes git ignore `push.default`, so this is not a refusal.
    `task_push` → `pushed` to origin's `aitask-data`, and origin `main` does not
    move. This is case 1's guarantee under a refspec-only config. *Control:*
    a raw push moves origin `main` and not `aitask-data`.
20. **Converge, behind-only under `push.default=nothing` (round 5).** Origin's
    `aitask-data` is one commit ahead with a new file, and there are no local
    commits. `task_data_converge` → `fast-forwarded`; the file is present;
    origin's refs are unchanged. Repeat with `push.default=upstream` +
    `pushRemote=fork` → `fast-forwarded` too, and fork is unchanged.
21. **Converge, ahead-only under `push.default=nothing`.** A local data commit
    and nothing incoming. `task_data_converge` → `failed` /
    `push_target_invalid`; origin is unchanged and `HEAD` is unchanged. This
    shows the push policy applies on the outgoing path.
22. **Converge, incoming identity still enforced.** Behind-only with a
    two-valued `merge` → `failed` / `push_target_invalid`. No fetch result is
    merged, `HEAD` is unchanged and the incoming file is absent.

## Verification

```bash
bash tests/test_gate_orchestrator.sh
bash tests/test_task_push.sh               # incl. retry/auto-merge tests 4, 44, 49, 54, 58 on the bound pull
bash tests/test_web_merge_cleanup.sh        # AD control uses raw git push; must stay green
bash tests/test_ait_git_gateway_pull.sh     # real aitask-data fixture through ./ait git push
bash tests/test_sync_history_boundary.sh
bash tests/test_sync_branch_mode_automerge.sh
bash tests/test_task_git.sh
bash tests/test_pick_own_scoped_commit.sh
bash tests/test_pick_own_expect_status.sh
bash tests/test_sync_deferral_and_quarantine.sh
bash tests/test_crew_publish_upstream.sh
bash tests/test_gate_record.sh
bash tests/test_skill_render_aitask_wrap.sh
./.aitask-scripts/aitask_skill_verify.sh
shellcheck .aitask-scripts/lib/task_utils.sh .aitask-scripts/aitask_run_gates.sh .aitask-scripts/aitask_web_merge.sh
(cd website && python3 check_links.py --build)
```

Manual: `./.aitask-scripts/aitask_run_gates.sh run 2494 --gate risk_evaluated --dry-run`
prints the refusal, exits 2 and leaves the task file unchanged.

### Post-phase (risk mitigations)

1. [live_push_smoke] After the Step 8 commits, run `git fetch --quiet origin`
   and record `origin/main`. Then run `./ait git push --batch` from this real
   checkout and confirm:
   - the batch line is `PUSHED` or `NOTHING`;
   - `git -C .aitask-data rev-parse HEAD` equals `…rev-parse '@{upstream}'`
     after a fetch;
   - `origin/main` is unchanged by that push.
   Anything else means the scoped push regressed against a real config: stop
   and report. This session is on `main`, and the auto-mode policy blocks
   `./ait git push` off `dev`. If that check refuses the push, do not route
   around it. Report it, and leave the live check to the user.

## Risk

### Code-health risk: medium
- `_task_push_once` is the only push primitive behind every `./ait git push`:
  claims, plan approvals, archival and the gate ledger. A regression there would
  leave task-data commits unpushed on every route. The push is best-effort and
  reported as `FAILED:` rather than silent, but it is still widespread
  · severity: medium (residual — fixture tests plus a live push checked by
  inline post-phase live_push_smoke) · → mitigation: inline post-phase live_push_smoke
- A data worktree not on `aitask-data → <remote>/aitask-data` (detached, on
  another branch, or tracking another name) used to push and now refuses with
  `push_target_invalid`. That is the intended behaviour change. `ait setup`
  always creates `aitask-data → origin/aitask-data` (`aitask_setup.sh:2066`,
  `data_symlinks.sh:464`), so default installs are unaffected
  · severity: low · → mitigation: none
- The task_push retry pull changes from a config-driven `pull --rebase` to an
  explicit `pull --rebase <remote> refs/heads/aitask-data` through
  `_ait_owned_pull`. If that wrapper inspects argv shape (ownership evidence,
  mutex, sentinels), or explicit-source pulls behave differently (fork-point,
  remote-tracking ref update), retry reconciliation could change. The argv
  forwarding is checked in code before relying on it. Tests 4/44 (migrated),
  12, and the conflict and auto-merge retry tests (49, 54, 58) cover the bound
  form · severity: medium · → mitigation: none
- The `setup_branch_mode` fixture migration touches about ten existing
  branch-mode tests. A migration mistake could weaken what they prove. Each
  retargeted assertion is listed, and the tests must stay green with the same
  assertion counts · severity: low · → mitigation: none

### Goal-achievement risk: low
- Legacy mode (task data on the code branch) keeps its plain push. This is
  deliberate: there the push *is* the code branch's push, and the defect is
  specific to the separate data worktree · severity: low · → mitigation: none

### Planned mitigations
- timing: post-phase | name: live_push_smoke | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: code-health — push-primitive regression | desc: run ./ait git push --batch in this real checkout and confirm only the data branch moved

## Follow-ups to suggest (not in this task)

- `task_sync` (the pick-time pull) has the same exposure on its pull side. With
  `aitask-data` tracking `origin/main`, it would rebase `main` into the data
  worktree. Suggest a task that applies the same `_task_push_target` refusal
  there.
- The Codex and OpenCode `aitask-web-merge` ports do not have the
  `publish-data` route at all (a pre-existing port gap).

## Step 9

Current-branch mode: commit code (`bug: … (t2494)`) and plan/task data
separately, then archive via the standard post-implementation flow.

## Final Implementation Notes

- **Actual work done:**
  - `Engine.run()` refuses `--gate` with `--dry-run` (exit 2) before reading any state. Usage strings in `gate_orchestrator.py`, `aitask_run_gates.sh`, `aidocs/gates/aitask-gate-framework.md` and the two website pages now say so.
  - The task-data push is scoped to `refs/heads/aitask-data`, in two stages:
    - `_task_data_upstream_check` is the incoming identity check. It requires `HEAD == refs/heads/aitask-data`, exactly one `branch.aitask-data.merge` value equal to that ref, and an effective remote that is not `.`.
    - `_task_push_target` is the outgoing stage. It resolves the push remote by git's precedence, applies the `push.default` refusals, and binds `src` and the key.
  - Both stages run in the caller's shell. `_task_push_once` pushes `--no-follow-tags --no-recurse-submodules <remote> <src>:refs/heads/aitask-data`; legacy mode keeps the plain push.
  - `task_push` runs a preflight resolve and binds the key. The first attempt reuses the preflight; each retry re-resolves. A re-check runs before every retry pull, and the retry pull is bound (`_task_pull_rebase <up_remote> refs/heads/aitask-data`). `_task_push_refused` makes a refusal terminal, and it warns even at 0 unpushed.
  - `task_data_converge` checks incoming identity at each pass and before the fast-forward. The push policy is checked only in the ahead arm, where a second pass must reproduce the bound key.
  - The new reason `push_target_invalid` has its own hint.
  - Prose saying "./ait git push is a bare push" was rewritten: the `aitask_web_merge.sh` comment, `aitask-web-merge` SKILL 6b and `aitask-wrap` SKILL.md.j2 4e (6 goldens regenerated; only that paragraph changed). `commands/sync.md` documents the scoped push and its refusals.
- **Deviations from plan:**
  - The fixture-migration plan worked as written. `setup_branch_mode` renames the clone's branch to `aitask-data`, re-points the bare remote's HEAD and deletes the old branch. All 533 pre-existing assertions stayed green with the same count, and no test body needed a literal retarget.
  - Review round 1 (Step 8):
    - An explicitly empty `pushRemote` / `remote.pushDefault` now wins by presence and is refused, as git refuses it with "No configured push destination". Presence is detected through the `config --get` exit status.
    - The first attempt reuses the preflight resolution.
    - `push.default=matching` without a push refspec first gained an `ls-remote` existence probe.
  - Review round 2 showed the probe was wrong: it read the fetch URL, not the push URL(s), and it raced the push. By the user's decision, `push.default=matching` with no `remote.<r>.push` refspec is now **refused outright**. The hint says to set `push.default=simple` or `current`. The probe was removed. Matching users must change one setting; before this change, every `./ait git push` for them also published `main`.
  - Test 76's batch line is `FAILED:push_target_invalid:3`, not `:1`. The unpushed count is measured against the configured upstream, which the hook re-pointed at `origin/main`, so all three orphan data commits count.
- **Issues encountered:**
  - The `_ait_owned_pull` argv check was done before relying on it. It forwards its argv verbatim (`out="$(_ait_data_git "$@" 2>&1)"`), and its ownership evidence (orig-head, mutex, sentinels) does not depend on argv shape.
  - The pre-pull re-check and the bound pull are redundant layers. A mutant removing either one alone passes the earlier cases. Test 89 pins the binding on its own: it re-points the upstream inside the pull wrapper, after the re-check. Test 76 pins the loss of both layers.
- **Key decisions:**
  - Mutation checks run on scratch copies (never stash/restore) and pin every layer:
    - bare push → 68, 85;
    - incoming path checking push policy → 86;
    - unbound pull → 89;
    - both pull layers removed → 76;
    - the pre-fix push-remote lookup → 90;
    - matching re-allowed → 91–93.
  - Selective commit: `task_utils.sh` and `aitask-web-merge/SKILL.md` also carry another session's uncommitted hunks (`resolve_task_file` / `resolve_plan_file` / `detect_platform_from_url`, and web-merge 3c `rm_rc`). Only this task's hunks are committed. The exact commit tree was built in isolation (`git checkout-index` of a private index) and its tests passed there.
  - Final counts: test_task_push 677/677 (23 linked-worktree cases, 68–93); test_gate_orchestrator 58/58. Related suites green. Shellcheck finding set unchanged.
- **Documentation review:**
  - `website/content/docs/commands/gates.md` and `website/content/docs/skills/aitask-run-gates.md`: level=ok, prose=ok, reader=not-run(not-beginner), claims=ok.
  - `website/content/docs/commands/sync.md`: level=findings:1, prose=ok, reader=not-run(not-beginner), claims=ok. The finding is pre-existing: the intermediate page already carries the batch-protocol and exit-code tables. Left as is, out of scope.
  - `aidocs/gates/aitask-gate-framework.md`: level=findings:1 (no depth field), prose=ok, reader=not-run(untagged), claims=ok. Left as is, since aidocs pages sit outside the site's reader-level model.
  - The two pages in `website/content/docs/development/` (another session's edits) were excluded by the user.
- **Upstream defects identified:**
  - `.aitask-scripts/lib/task_utils.sh:1832` — `task_sync` (the pick-time pull) still runs a config-driven `_task_pull_rebase` with no `_task_data_upstream_check`. With `aitask-data` tracking `origin/main`, it would rebase `main` into the data worktree, the same exposure this task closed on the push side.
  - `.agents/skills/aitask-web-merge/SKILL.md` and `.opencode/skills/aitask-web-merge/SKILL.md` (no line; 0 `publish-data` references) — the Codex/OpenCode web-merge ports lack the `publish-data` route entirely.
