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

## Post-Review Changes

### Change Request 1 (2026-12-25 12:36)
- **Requested by user:** Test 6 did not check that the helper leaves the missing OpenCode root absent, so a helper that recreates it passed, and the restore nested the original inside the new directory.
- **Changes made:** Test 6 asserts that the root is still absent after the helper ran, then clears whatever is there before moving the original back. Confirmed with a helper that recreates the root, in a disposable clone.
- **Files affected:** `tests/test_skill_rerender.sh`

### Coordination with t2634 (2026-12-25 12:37)
- **Found:** t2634, running in the same checkout, rewrote `tests/test_skill_verify.sh` and moved `FOREIGN_FIXTURE_PREFIXES` to the new `tests/lib/skill_checkout.sh`, without `_t777_20_test_`. Its verified note to this task says the same.
- **Decision:** `tests/test_skill_verify.sh` stays out of this task's commit. A path commit would take t2634's unfinished work, which needs a file that is not committed yet. t2634's commit removes the line.

### Change Request 2 (2026-12-25 12:56)
- **Requested by user:** the new absence check in Test 6 only caught a directory; a helper that writes a plain file at the missing root still passed.
- **Changes made:** the check now fails on any entry at that path, dangling links included. Confirmed with three helpers in disposable clones (directory, file, dangling link).
- **Files affected:** `tests/test_skill_rerender.sh`

## Final Implementation Notes
- **Actual work done:** `tests/test_skill_rerender.sh` now runs in a scratch checkout built with `hr_build_release_checkout`. Fixtures, the moved OpenCode root, the `fast` profile and all renders live there; the live trees are only listed. Test 4 seeds Codex dirs with their real `-codex-` names and checks the helper's skip lines per agent. Test 6 also checks that the helper leaves nothing at the missing root. Test 7 damages three rendered closures and requires the rerender to restore them byte for byte. `aidocs/framework/adding_a_new_codeagent.md` names the `AGENTS` array.
- **Deviations from plan:** step 3 (dropping `_t777_20_test_` from the verify suite's prefix list) is not in this task's commit. t2634 rewrote that file at the same time and landed the removal in e866d5f36; the list now lives in `tests/lib/skill_checkout.sh`, without that entry.
- **Files added during implementation:** None
- **Issues encountered:** the first attempts at the kill test did not reach the suite's process group; the valid run used `Popen(start_new_session=True)` with `os.killpg`.
- **Key decisions:** the suite keeps its own small setup instead of using t2634's `tests/lib/skill_checkout.sh`. It needs one seeded profile and no symlink handling, and the shared file did not exist when the plan was approved.
- **Verification:**
  - `tests/test_skill_rerender.sh` 46/46 with no SKIP, about 1.6 s.
  - Live tree snapshot (root inodes, `fast.yaml` and `*-fast-*` mtimes, no fixtures) unchanged by a run. Taken before the Test 6 additions, which touch only the scratch copy.
  - `kill -9` during Test 6 left the live trees intact.
  - Negative controls in disposable clones failed where expected: live-tree leak, skipped render, truncated render, Codex glob without `-codex-`, missing OpenCode root, and a helper that creates a directory, a file or a dangling link at the missing root.
  - `tests/test_skill_verify.sh` 69/69 with this task's one-line edit, before t2634's rewrite of that file. Not run again here on t2634's version.
  - `tests/test_cd_guard_lint.sh` has 2 failing checks, none in this task's files; t2644 owns them.
- **Documentation review:** `aidocs/framework/adding_a_new_codeagent.md`: level=findings:1, prose=ok, reader=not-run(untagged), claims=ok. Finding: the page sets no `depth` field; left as is, because aidocs contributor pages carry none.
- **Upstream defects identified:** None
