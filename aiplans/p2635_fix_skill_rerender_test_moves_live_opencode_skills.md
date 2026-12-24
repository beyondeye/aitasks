---
Task: t2635_fix_skill_rerender_test_moves_live_opencode_skills.md
Base branch: main
Output branch: main
plan_verified: []
---

# Run the skill rerender tests in a scratch checkout (t2635)

## Context

`tests/test_skill_rerender.sh` works directly on the live checkout:

- Test 6 (lines 131-142) renames the live `.opencode/skills` away and back. Suites
  running beside it see no OpenCode skills, and a `kill -9` leaves the checkout
  without them.
- Tests 4-6 write `_t777_20_test_*` fixture dirs into the live skill trees.
- Test 7, not named in the task, touches the live
  `aitasks/metadata/profiles/fast.yaml` with a future mtime and re-renders every
  live `*-fast-` closure.

Outcome: the suite only reads the live checkout. All fixtures, the rename, the
profile and the renders happen in a scratch copy, as `tests/test_skill_verify.sh`
does since t2615.

## Files to change

- `tests/test_skill_rerender.sh`
- `tests/test_skill_verify.sh`
- `aidocs/framework/adding_a_new_codeagent.md`

## Reused pieces

- `hr_build_release_checkout` (`tests/lib/headless_release_fixture.sh`): copies the
  tracked and untracked-not-ignored files, uncommitted edits included. It skips
  symlinks, so no linked directory can route a fixture write out of the copy. The
  verifier's `carry_symlinks` step is not needed here: the rerender helper has no
  orphan guard that counts links.
- `clear_git_local_env_vars` (`tests/lib/git_selectors.sh`).
- `agent_skill_root` and `agent_skill_dir`
  (`.aitask-scripts/lib/agent_skills_paths.sh`): the rendered-dir name per agent.
  Codex dirs end in `-<profile>-codex-`, the others in `-<profile>-`.
- `seed/profiles/fast.yaml`: part of every checkout, unlike the live profile.

The helper needs no change. It walks skill roots relative to its working directory,
and it renders through the `aitask_skill_render.sh` next to it, which uses its own
repository root. Running the scratch copy's helper from the scratch root therefore
keeps both inside the copy.

## Steps

### 1. `tests/test_skill_rerender.sh`: setup

1. Extend the header comment: fixtures and the moved agent root live in a scratch
   copy; the live trees are only read.
2. Before `enter_scratch_cwd`, source `git_selectors.sh` and run
   `clear_git_local_env_vars || exit 1`. Source `headless_release_fixture.sh`.
   Export `GIT_CONFIG_GLOBAL=/dev/null` and `GIT_CONFIG_NOSYSTEM=1`, and unset
   `PROFILES_DIR` and `LOCAL_PROFILES_DIR`, which would point the renderer outside
   the copy.
3. Make a relative `AIT_PYTHON` absolute against `PROJECT_DIR`, without following
   links. The suite used to run from the project root, so a relative value worked.
4. Replace `cd "$PROJECT_DIR"`, the live `HELPER` and the restoring trap with:

   ```bash
   TMP="$(mktemp -d)"
   trap 'rm -rf "$TMP"' EXIT
   ROOT="$TMP/checkout"
   hr_build_release_checkout "$PROJECT_DIR" "$ROOT" || { echo "FATAL: scratch checkout"; exit 1; }
   mkdir -p "$ROOT/aitasks/metadata/profiles"
   cp "$ROOT/seed/profiles/fast.yaml" "$ROOT/aitasks/metadata/profiles/fast.yaml"
   HELPER="$ROOT/.aitask-scripts/aitask_skill_rerender.sh"
   LIVE_BEFORE="$(fixture_paths "$PROJECT_DIR")"
   cd "$ROOT" || exit 1
   ```

   **Right after the copy, before any fixture is written**, check that
   `<root>/aitask-pick/SKILL.md` exists in the copy for all three agent roots, and
   stop with `FATAL: scratch checkout lacks <path>` if one is missing. Checking a
   committed stub, not just the directory, also rejects an empty root.
5. Replace the literal `AGENT_ROOTS` with `AGENTS=(claude codex opencode)`. Source
   the copy's `agent_skills_paths.sh` and derive the roots with `agent_skill_root`.
6. `cleanup` becomes `reset_fixtures`, which removes `${TEST_PREFIX}*` under
   `${ROOT:?}` only. `OPENCODE_ROOT_BAK` goes away.
7. Add `fixture_paths <root>`: lists `${TEST_PREFIX}*` entries under the three agent
   roots of `<root>`.

### 2. `tests/test_skill_rerender.sh`: cases

1. **Tests 1-3, 5, 8:** same assertions, now against the scratch helper.
2. **Test 4, seeding:** build every orphan and decoy path with
   `agent_skill_dir <agent> <skill> <profile>`, so the Codex dirs carry the
   `-codex-` suffix that the helper searches for. Today they do not, so the helper
   never sees them. Create them with plain `mkdir`, without `-p`: seeding must never
   create a missing agent root.
3. **Test 4, assertions:** the survival checks use the same paths. In addition:
   - for each agent, the helper's output names both orphan dirs in a
     `Skipping orphaned rendered dir` line, which proves that the case ran for that
     agent, and does not name the decoy dir;
   - while the fixtures exist, `fixture_paths "$ROOT"` has 9 entries (3 dirs in each of 3 roots), which proves
     that the lister sees fixtures;
   - at the same point, `fixture_paths "$PROJECT_DIR"` equals `LIVE_BEFORE`.
4. **Test 6:** move `$ROOT/.opencode/skills` to `$TMP/opencode-skills`, run the
   helper, move it back. While it is away, assert that it is missing in the scratch
   copy and that the live `.opencode/skills` still exists. The move is
   unconditional: the setup check already stopped on a missing root, and seeding cannot
   recreate one.
5. **Test 7:** the scratch copy has no rendered `aitask-pick-fast-` (it is
   gitignored), so the current gate would always skip. Instead:
   - Render `aitask-pick` with profile `fast` for `claude`, `codex` and `opencode`
     using the scratch renderer, and assert that each run succeeds.
   - Check that each rendered `SKILL.md` is non-empty and save a copy under `$TMP`.
   - Append a marker line to each of them (`.claude/skills/aitask-pick-fast-`, `.agents/skills/aitask-pick-fast-codex-`,
     `.opencode/skills/aitask-pick-fast-`) and assert that each now differs from its
     saved copy.
   - Run the helper for `fast`. Assert exit 0, a `RERENDERED:` line, and that all
     three files are byte-identical to their saved copies (`cmp`). A missing,
     truncated or wrong output fails, which a marker-is-gone check would accept.

   This replaces the `after >= before` mtime check, which passes even when nothing is
   re-rendered. The only remaining skip is a missing `minijinja`, tested by importing
   it with the resolved interpreter.

### 3. `tests/test_skill_verify.sh`

Drop the `_t777_20_test_          # test_skill_rerender.sh` line from
`FOREIGN_FIXTURE_PREFIXES`. The Test 3 loops iterate over the array, so nothing else
changes.

### 4. `aidocs/framework/adding_a_new_codeagent.md`

Line 1088 describes this suite's `AGENT_ROOTS` array as the place to extend. Change
it to the `AGENTS` array.

## Out of scope

- The other suites that write live fixtures (`test_skill_render.sh` and the ones
  t2615 listed with it) belong to t2634. That task is `Ready` and may edit
  neighbouring lines of the same array.
- Moving the scratch setup shared with `test_skill_verify.sh` into a library. The
  shared part is already `hr_build_release_checkout`.

## Verification

- `bash tests/test_skill_rerender.sh` passes with no SKIP line on this machine.
- The live trees are unchanged by a run: compare the `.opencode/skills` inode, the
  mtime of `aitasks/metadata/profiles/fast.yaml`, the mtimes of the rendered
  `*-fast-` files, and the absence of `_t777_20_test_*` paths.
- Killed run: `kill -9` the suite during Test 6. The live `.opencode/skills` is
  present and no fixture is left in the live trees. Remove the leftover temp dir.
- Negative controls, in a **disposable clone only**, after printing `PROJECT_DIR` to
  confirm that it is the clone:
  - one extra fixture written to `"$PROJECT_DIR/.claude/skills/"` in Test 4 fails
    exactly the live-tree assertion;
  - a helper that skips the render call, and one that truncates its output, each fail
    the Test 7 byte comparisons;
  - a helper whose Codex glob lacks the `-codex-` part fails the Codex assertions of
    Test 4;
  - a clone without `.opencode/skills` stops at the setup check, before any test.
- `bash tests/test_skill_verify.sh` passes (about 15 minutes, run in the background).
- `bash tests/test_cd_guard_lint.sh` reports nothing new for either file.
- `shellcheck` reports nothing new for either file.

Then Step 9 (Post-Implementation) handles gates, archival and push. The work is on
the current branch, so there is no merge.

## Risk

### Code-health risk: low
None identified.

### Goal-achievement risk: low
None identified.
