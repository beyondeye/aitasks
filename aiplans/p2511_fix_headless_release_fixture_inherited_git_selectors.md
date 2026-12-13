---
Task: t2511_fix_headless_release_fixture_inherited_git_selectors.md
Base branch: main
Output branch: main
---

# t2511 — headless release fixture must ignore inherited git repository selectors

## Context

`hr_build_release_checkout` (`tests/lib/headless_release_fixture.sh:19`) runs
`git -C "$src" ls-files`, `git -C "$out" init/add -A/commit` with whatever git
repository selectors the caller inherited. With `GIT_INDEX_FILE` pointing at
another repository's index, `add -A` + commit write to *that* index (reproduced
in t2493: exit 0, caller's staged-only entry removed); `ls-files` also reads the
wrong index, so the release file list is wrong too. With an inherited `GIT_DIR`
the init/add/commit land in the caller's repository.

t2493 cleared the selectors only in its own test
(`tests/test_remote_rerender_prerender_clean.sh:27-40`, inline loop over
`git rev-parse --local-env-vars`). The helper itself and its other user,
`tests/test_headless_prerender_delivery.sh`, are still exposed. Goal: the helper
is safe by construction, both callers clear selectors before any git call, and a
regression test pins it.

## Implementation

1. **New `tests/lib/git_selectors.sh`** (sourced, function only):
   `clear_git_local_env_vars` — reads `git rev-parse --local-env-vars`; if the
   listing fails or is empty, prints `FATAL: …refusing to run with possibly
   inherited git selectors` to stderr and returns 1 (fail closed, same rule as
   t2493); otherwise unsets every listed name, **checking each `unset`** and
   then re-checking `[[ -z ${!v+x} ]]` for every listed name. Any name that is
   still set (a `readonly` selector — verified: `unset` fails rc=1 and leaves
   it set, even inside a subshell) → print
   `FATAL: cannot clear inherited git selector <name> (readonly?)` to stderr and
   return 1. Return 0 only when every listed name is provably unset. Header
   comment: why (t2493/t2511), that git itself names the set, that it fails
   closed, and that a caller wanting the clearing confined uses it inside a
   `( … )` subshell.

2. **`tests/lib/headless_release_fixture.sh`**:
   - source `git_selectors.sh` relative to `${BASH_SOURCE[0]}`'s dir.
   - make `hr_build_release_checkout`'s body a subshell: `( clear_git_local_env_vars || exit 1; …existing body… )`
     so every git call in it (src `ls-files` included) sees no inherited
     selector, while the caller's own environment is left untouched (no unset
     leaks out). The clearing runs first, before `rm -rf "$out"` or any write,
     so a refusal touches nothing.
   - fail-closed body, every step checked:
     - `list="$(mktemp)" || exit 1`, then `trap 'rm -f "$list"' EXIT` inside
       the subshell, so the list file is removed on every exit path.
     - output dir setup: `rm -rf "$out"` and `mkdir -p "$out"` each
       `|| exit 1`, plus a post-check that `$out` is an empty directory
       (`[[ -d $out && -z $(ls -A "$out") ]]`) — before any copy or git call on
       the output, so a stale tree is never committed on top of.
     - `git -C "$src" ls-files -co --exclude-standard -- <roots> > "$list.raw"`
       checked on its own (its status is currently masked by the `while`
       filter).
     - the `-f && ! -L` filter reads `$list.raw` into `$list` with the skip as
       an explicit success path and the write checked:
       `while IFS= read -r f; do if [[ -f $src/$f && ! -L $src/$f ]]; then printf '%s\n' "$f" || exit 1; fi; done < "$list.raw" > "$list" || exit 1`
       (verified: the current `[[ … ]] && printf` form returns 1 whenever the
       last entry is a skipped symlink / deleted tracked file, so guarding it
       as written would reject a valid checkout). The trap removes both files.
     - `tar -C "$src" -cf - -T "$list" | tar -xf - -C "$out"` followed by
       `st=("${PIPESTATUS[@]}")`; fail if **either** element is non-zero
       (verified: a failed writer is masked by a succeeding reader).
     - `git init`, `add -A`, `commit` each `|| exit 1`.
     Each failure prints `FATAL: hr_build_release_checkout: <step> failed` to
     stderr.
   - update the header doc for `hr_build_release_checkout` to state it ignores
     inherited selectors and returns non-zero on failure.
   - `hr_build_tarball` makes no git call — unchanged.

3. **`tests/test_headless_prerender_delivery.sh`**: before `enter_scratch_cwd`,
   source `git_selectors.sh` and `clear_git_local_env_vars || exit 1` (so the
   scratch-cwd repository check and every later fixture git call run clean);
   change `hr_build_release_checkout "$PROJECT_DIR" "$RC_DIR"` to
   `… || { echo "FATAL: release checkout"; exit 1; }`, matching the adjacent
   `hr_build_tarball` lines.

4. **`tests/test_remote_rerender_prerender_clean.sh`**: replace the inline
   clearing block (lines 27-40) with the shared function (same semantics, same
   placement before `enter_scratch_cwd`, comment kept short and pointing at the
   lib); in `make_checkout`, `hr_build_release_checkout … || { echo "FATAL: release checkout $d"; exit 1; }`.

5. **New regression `tests/test_headless_release_fixture_git_selectors.sh`**
   (clears its own inherited selectors, `enter_scratch_cwd`, `asserts.sh`,
   `mktemp -d` + EXIT trap, `GIT_CONFIG_GLOBAL=/dev/null`/`GIT_CONFIG_NOSYSTEM=1`).
   Fixtures are synthetic and small (fast, never `$PROJECT_DIR`):
   - `src`: a repo with `ait`, `.aitask-scripts/a.sh` committed, a root
     `.gitignore` containing `*.gen`, and **`.aitask-scripts/tracked.gen`
     force-added and committed** (tracked but matching an ignore rule), plus an
     untracked-not-ignored `seed/u.txt`, an untracked ignored `seed/x.gen`, and
     a file outside the shipped roots. `tracked.gen` is what tells the two
     indexes apart: under src's own index it is cached → shipped; under any
     foreign index it is untracked + ignored → dropped. (Without it, git
     rediscovers every src file as untracked-not-ignored and the list is the
     same either way — so a fix clearing selectors only for the output writes
     would pass.)
   - `victim`: a disposable repo with a commit and a **staged-only** entry
     `victim_only.txt`.
   Cases:
   - **G1 `GIT_INDEX_FILE`=victim's index**: run
     `GIT_INDEX_FILE="$victim/.git/index" hr_build_release_checkout "$src" "$out"`.
     Assert exit 0; victim's index byte-identical to a pre-copy (`cmp`) and
     still lists `victim_only.txt` as staged; `$out` has its own `.git`, one
     commit, and `git -C $out ls-files` = exactly src's shipped files
     (`ait`, `.aitask-scripts/a.sh`, `seed/u.txt`; no `victim_only.txt`, no
     out-of-root file).
   - **G2 absolute `GIT_DIR`=victim's .git**: same call with `GIT_DIR`. Assert
     exit 0; victim's HEAD sha, `refs` listing and index unchanged; `$out`
     correct as in G1.
   - In G1/G2 the expected `$out` list is exactly
     `.aitask-scripts/a.sh .aitask-scripts/tracked.gen ait seed/u.txt`
     (no `seed/x.gen`, no `victim_only.txt`, no out-of-root file).
   - **G4 readonly selector refused**: in a child `bash -c` that sources the
     fixture lib, `export GIT_INDEX_FILE=<victim index>; readonly GIT_INDEX_FILE`,
     then call the helper. Assert non-zero exit, stderr names
     `GIT_INDEX_FILE`, victim index byte-identical, and `$out` was not created
     (refused before any write).
   - **G5 copy failure is not masked**: a `src` whose shipped-root file is
     unreadable to tar (`chmod 000` on a tracked file; skip with a note when
     running as root, where 0000 is readable) → helper exits non-zero, stderr
     names the copy step, `$out` has no commit (`git -C $out rev-parse HEAD`
     fails or `.git` absent), and no `mktemp` list file is left behind
     (run under a private `TMPDIR` and assert it is empty afterwards).
   - **G6 skipped last entry is valid**: a `src` whose lexically last shipped
     path is a tracked symlink (`seed/zz_link -> u.txt`) and which also has a
     tracked file deleted from the worktree → helper exits 0, `$out` excludes
     both, includes the rest.
   - **G7 output removal failure refused**: `$out` pre-populated with
     `stale.txt` and left **fully writable**. The failure is injected into the
     removal alone: in a child `bash -c` that sources the fixture lib, define
     `rm() { if [[ $1 == -rf && $2 == "$G7_OUT" ]]; then return 1; fi; command rm "$@"; }`
     (the helper's subshell inherits the function; every other `rm`, including
     the trap's, goes to the real binary). Assert: helper exits non-zero,
     `stale.txt` still present, no `.git` in `$out`. Against the old helper the
     same setup returns 0 and commits `stale.txt` (mkdir -p, copy, init, add,
     commit all succeed over the stale tree). This, not a read-only `$out`,
     tells the old and fixed helpers apart: with `chmod 555` the old helper
     already fails at the copy/`git init` (exit 128) and passes every
     assertion.
   - **G3 caller env untouched**: after a call with `GIT_INDEX_FILE` exported in
     the test's own shell, the variable is still set to the same value (proves
     the clearing is confined to the subshell). Unset it afterwards.
   No subshell-run test bodies, so no file-backed counters needed; standard
   PASS/FAIL footer with `exit 1` on failure.

### Considered, not done: clearing inside `enter_scratch_cwd`
343 test files source it. Universally unsetting `GIT_CONFIG_PARAMETERS` /
`GIT_CONFIG_COUNT` etc. changes the environment of every test (e.g. drops
harness-injected `-c safe.directory=…`) and reverses its current deliberate
"refuse when GIT_DIR resolves to a repo" behaviour — a wide, separate decision.
Will offer it as a follow-up task at Step 8 rather than fold it in here.

## Verification

- `bash tests/test_headless_release_fixture_git_selectors.sh` — all PASS.
- **Pre-fix control**: copy the new test to the scratchpad with its fixture
  `source` line pointed at `git show HEAD:tests/lib/headless_release_fixture.sh`
  (also in scratchpad); G1/G2 must FAIL there (victim index rewritten /
  victim repo gets a commit / `tracked.gen` missing from `$out`), G4/G5 must
  FAIL (helper exits 0), G7 must FAIL (old helper exits 0 and commits
  `stale.txt` — check this explicitly, not just "some assertion failed"),
  G6 passes on both (it pins the non-regression of the filter rewrite), G3
  vacuous. Not committed.
- **Partial-fix control**: also run G1 against a scratchpad variant that clears
  selectors only around the output-side git calls (src `ls-files` still
  inherits); G1 must FAIL on the `tracked.gen` assertion — proves the fixture
  distinguishes the two indexes.
- `bash tests/test_remote_rerender_prerender_clean.sh` and
  `bash tests/test_headless_prerender_delivery.sh` — still PASS (latter slow;
  run in background).
- Hostile-env run of both callers: `GIT_INDEX_FILE=<disposable repo index>`
  set; disposable repo byte-identical afterwards.
- `shellcheck` on the new/changed shell files; `bash tests/test_cd_guard_lint.sh`.
- Step 9 (Post-Implementation): archive task + plan, commit on current branch.

## Risk

### Code-health risk: low
None identified.

### Goal-achievement risk: low
None identified.
