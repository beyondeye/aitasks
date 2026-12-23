---
Task: t2615_fix_skill_verify_test_fixtures_in_live_tree.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2615: run test_skill_verify.sh against a scratch checkout

## Context

`tests/test_skill_verify.sh` writes fixture skills (`_t777_4_test_*`) and OpenCode
command files into the live `.claude`, `.agents` and `.opencode` trees and removes
them in an EXIT trap. While it runs, any suite or `aitask_skill_verify.sh` call
that walks those trees can pick the fixtures up, and a killed run leaves them
behind. Its pre-clean also deletes `_t777_2_test_*`, which belongs to a running
`tests/test_skill_render.sh`.

Outcome: the suite writes nothing in the live checkout and deletes nothing there,
and still checks the same things.

## Approach

The verifier derives its root from its own location (`REPO_ROOT="$SCRIPT_DIR/.."`),
so running the copy inside a scratch checkout is enough; the verifier itself does
not change. The scratch checkout comes from the existing
`hr_build_release_checkout` (`tests/lib/headless_release_fixture.sh`), used the way
`tests/test_remote_rerender_prerender_clean.sh` uses it. It must be a git
repository: the verifier's orphan guard runs `git ls-files`, and
`aitask_audit_wrappers.sh` uses `git rev-parse --show-toplevel`.

## Files to change

- `tests/test_skill_verify.sh`

## Implementation steps

1. **Header and environment.** Before `enter_scratch_cwd`, source
   `tests/lib/git_selectors.sh` and run `clear_git_local_env_vars || exit 1`. After
   `asserts.sh`, source `tests/lib/headless_release_fixture.sh`. Export
   `GIT_CONFIG_GLOBAL=/dev/null` and `GIT_CONFIG_NOSYSTEM=1`, so that only the
   project's ignore rules apply. Update the header comment to say that the suite
   works in a scratch checkout.

2. **Python.** Resolve it from the live `python_resolve.sh` as today, keep the
   minijinja SKIP, and `export AIT_PYTHON="$PYTHON"` for the scratch scripts. Drop
   the `cd "$PROJECT_DIR"`.

3. **Scratch checkout**, replacing the current workspace block:

   ```bash
   TMP="$(mktemp -d)"
   trap 'rm -rf "$TMP"' EXIT
   ROOT="$TMP/checkout"
   hr_build_release_checkout "$PROJECT_DIR" "$ROOT" || { echo "FATAL: scratch checkout"; exit 1; }
   cp "$PROJECT_DIR/.gitignore" "$ROOT/.gitignore"
   mkdir -p "$ROOT/aitasks/metadata/profiles"
   cp "$PROJECT_DIR"/aitasks/metadata/profiles/*.yaml "$ROOT/aitasks/metadata/profiles/"
   carry_symlinks "$PROJECT_DIR" "$ROOT" || { echo "FATAL: copying symlinks"; exit 1; }
   drop_foreign_fixtures "$ROOT"
   VERIFY="$ROOT/.aitask-scripts/aitask_skill_verify.sh"
   cd "$ROOT" || exit 1
   ```

   - The live top-level profiles are copied (not `seed/profiles/`), because they
     are what the baseline test checks today.
   - The copy holds tracked and untracked-but-not-ignored files, so Test 1 still
     checks uncommitted edits.
   - **`carry_symlinks <src> <dst>`** (local to this suite). The builder skips
     symlinks on purpose (`headless_release_fixture.sh:50`), but the verifier's
     orphan guard counts them, dangling ones included
     (`aitask_skill_verify.sh:101`). That guard lists only the dirs of
     `ait_headless_prerender_dirs`, and this suite never writes a fixture there. So:
     1. List `.claude/skills`, `.agents/skills` and `.opencode` in `<src>` with
        `git ls-files -z -co --exclude-standard` into a file, exit status checked,
        and keep the symlinks.
     2. A link strictly inside a prerender dir is recreated with `cp -P`, target
        text unchanged, and the verifier judges it. Before `mkdir -p`, refuse when
        the destination already exists or when any existing component of its parent
        path under `<dst>` is a symlink.
     3. Any other link is **rejected**: print `FATAL: unsupported symlink: <path>`
        and return non-zero. This covers a linked skill root, commands dir, skill
        dir, wrapper, or prerender dir itself. Recreating one could route fixture
        writes and cleanup outside the scratch tree; dropping it silently could
        hide a wrapper from the parity check. The repository has no such link today.

     The suite exits on a refusal, before the first fixture is written. The scratch
     tree therefore holds no link on any path that the suite writes or removes. The
     shared builder stays as it is: its other users model release tarballs.
   - **`drop_foreign_fixtures <root>`** removes, **from the scratch copy only**, the
     fixtures that other suites had in the live tree at copy time. It matches an
     exact prefix list, under the three skill roots and `.opencode/commands`:
     `_t777_2_test_` (render), `_t777_20_test_` (rerender), `_t777_22_test_`
     (render_uniform, template), `_t1317_ctrl` (dispatch_contract) and this suite's
     own `_t777_4_test_` (leftovers of older killed runs, which today's pre-clean
     removes too). Each entry names its suite in a comment. Any other skill whose
     name starts with `_t<digits>` stays under verification. This replaces the live
     `_t777_2_test_*` pre-clean.

4. **`cleanup` becomes `reset_fixtures`.** It removes `${TEST_SKILL_PREFIX}*` under
   `$ROOT` only. The EXIT trap removes `$TMP`. The calls between tests change name;
   the fixture helpers already write relative paths, which now resolve in `$ROOT`.

5. **Test 9** (`walk-targets`) uses the scratch `skill_template.py` and passes
   `$ROOT` as the root.

6. **Test 10** (whitelist touchpoints) stays a read of the live files: grep
   `"$PROJECT_DIR/$f"`, labels unchanged. `.claude/settings.local.json` and
   `.codex/` are not in the scratch copy.

7. **Isolation regression check.** Add `fixture_paths <root>`, which lists
   `${TEST_SKILL_PREFIX}*` entries under the four surfaces of a root.
   - Snapshot `fixture_paths "$PROJECT_DIR"` before the first fixture is written.
   - In Test 4, **while the fixture exists**, assert that the live listing equals
     the snapshot and that `fixture_paths "$ROOT"` has 4 entries. The second
     assertion proves the lister finds fixtures. A check after cleanup would pass
     on the old code too.

8. **Tests for the two copy helpers.**
   All symlink cases use small git repositories under `$TMP`.
   - *Carried link:* a dangling symlink and a regular file under
     `.claude/skills/task-workflow-remote-/`. The link arrives with the same target,
     and this helper does not copy the regular file.
   - *Linked directory:* `.opencode/commands` is a symlink to an external dir under
     `$TMP` that holds a sentinel file. `carry_symlinks` returns non-zero and names
     the path, the destination has no `.opencode/commands`, and the external dir's
     listing and sentinel content are unchanged. Same for a linked skill dir.
   - *Filter:* in Test 3, before the `nostub` fixture is written, create one probe
     dir per listed prefix and one probe skill that the filter must keep. The kept
     probe gets a generated name, `mktemp -d "$ROOT/.claude/skills/_t42_XXXXXX"`,
     and the test stops if that name exists on any of the other three surfaces. Give
     it a clean template and no stubs, then run `drop_foreign_fixtures`. Assert that
     the prefix probes are gone and that the verifier reports the missing stub for
     the kept probe. Afterwards remove only that generated dir. No extra verifier
     run is needed.

## Follow-up tasks (not done here)

`tests/test_skill_render.sh` needs the same change, and so do other suites I found.
As the task asks, these are recorded as their own tasks at Step 8b:

- `test_skill_render.sh` (which also writes a scratch profile into the live
  `aitasks/metadata/profiles/`), `test_skill_render_uniform.sh`,
  `test_skill_template.sh` and `test_skill_dispatch_contract.sh` write fixtures in
  the live skill trees.
- `test_skill_rerender.sh:131-142` does that too, and also **moves the live
  `.opencode/skills` directory away** and back. A killed run leaves the checkout
  without it.

Until those land, one of these suites can still change the live tree at the moment
this suite copies it. That window exists today for the whole run; it shrinks to the
copy step.

## Verification

- `bash tests/test_skill_verify.sh` passes, with the 4 surfaces and every current
  assertion kept.
- `git status --short` for the skill trees is the same before and after the run.
- Killed run: start the suite, `kill -9` it during a fixture test, and confirm that
  no `_t777_4_test_*` path exists in the live trees.
- Other suite's fixture: put a `_t777_2_test_probe` dir in a **scratch clone's**
  skill tree, run that clone's suite, and confirm that the dir survives and the
  suite passes.
- Negative control for step 7, in a **disposable clone only**. Never set `ROOT` to
  the project dir: the builder starts with `rm -rf "$out"`
  (`headless_release_fixture.sh:38`), so equal source and destination would delete
  the clone before any assertion runs. Instead let the scratch checkout build
  normally, and in the clone's copy of the suite add one Test 4 fixture write to
  `"$PROJECT_DIR/.claude/skills/${TEST_SKILL_PREFIX}leak"`. First print
  `PROJECT_DIR` to confirm it is the clone. The run must fail on exactly the
  isolation assertion.
- Symlink control, same clone: add an untracked dangling link in
  `.claude/skills/task-workflow-remote-/`. Test 1 must fail with
  `PRERENDER_ORPHAN` naming it.
- `bash tests/test_remote_rerender_prerender_clean.sh`,
  `bash tests/test_cd_guard_lint.sh` and `bash tests/test_framework_copy.sh` pass.
- `shellcheck tests/test_skill_verify.sh` reports nothing new.

Then Step 9 (Post-Implementation) handles gates, archival and push. The work is on
the current branch, so there is no merge.

## Risk

### Code-health risk: low
None identified.

### Goal-achievement risk: low
None identified.

## Post-Review Changes

### Change Request 1 (2026-12-23 17:15)
- **Requested by user:** three verified review concerns: relative `AIT_PYTHON`, ignored-but-tracked links, duplicated path walk.
- **Changes made:**
  1. A relative `AIT_PYTHON` is made absolute against `PROJECT_DIR` before the resolver runs (`project_path`, links not followed, so a venv stays a venv).
  2. `carry_symlinks` adds each carried link to the scratch index with `git add -f`, so the orphan guard still lists a tracked link that matches an ignore rule.
  3. `_has_linked_component` is gone; the suite uses `ait_headless_ancestor_state`, plus an explicit check of the leaf.
- **Files affected:** `tests/test_skill_verify.sh`

## Final Implementation Notes
- **Actual work done:** `tests/test_skill_verify.sh` builds a scratch checkout with `hr_build_release_checkout`, adds `.gitignore`, the live profiles and any prerender-dir symlinks, and runs that copy's verifier. All fixtures are written and removed there. New Test 0 covers the copy helpers, Test 3 the fixture filter, and Test 4 the isolation of the live trees.
- **Deviations from plan:** the changes in "Post-Review Changes". The parent-path check reuses `ait_headless_ancestor_state` instead of a local walk.
- **Files added during implementation:** None
- **Issues encountered:** a full run takes about 15 minutes, because it calls the verifier ten times and one call on the live tree took about 97 s. The number of calls did not change. `test_cd_guard_lint.sh` reports 2 failures in other suites and does not name this file.
- **Key decisions:** only links inside a committed prerender dir are copied; any other link stops the suite, because fixture writes could follow it out of the copy. Other suites' fixtures are filtered by exact prefix.
- **Verification:** full suite 71/71. A run killed with `kill -9` mid-fixture left nothing live. In disposable clones: a deliberate write to the source checkout failed only the isolation assertion, a stray dangling link was reported as `PRERENDER_ORPHAN`, and another suite's fixture was left alone. `test_remote_rerender_prerender_clean.sh` passed 50/50 before the post-review changes.
- **Documentation review:** No documentation changed
- **Upstream defects identified:**
  - `tests/test_skill_render.sh:42 — writes _t777_2_test_* fixture skills into the live skill trees and a scratch profile into the live aitasks/metadata/profiles; tests/test_skill_render_uniform.sh:50, tests/test_skill_template.sh:177 and tests/test_skill_dispatch_contract.sh:76 write fixtures into the live skill trees the same way`
  - `tests/test_skill_rerender.sh:131 — moves the live .opencode/skills directory away during a test (and writes _t777_20_test_* fixtures live), so suites beside it see no OpenCode skills and a killed run leaves the checkout without them`
