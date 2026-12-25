---
Task: t2634_fix_skill_render_test_fixtures_in_live_tree.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2634: run the four skill render/dispatch suites outside the live skill trees

## Context

Four suites create fixture skills in the project checkout and remove them on exit:

- `tests/test_skill_render.sh` (`_t777_2_test_*`, plus a scratch profile in the live `aitasks/metadata/profiles/`)
- `tests/test_skill_render_uniform.sh` (`_t777_22_test_*`)
- `tests/test_skill_template.sh` (`_t777_22_test_unit_*`)
- `tests/test_skill_dispatch_contract.sh` (`_t1317_ctrl*`; it also renders every real skill into the live `*-default-` dirs)

While they run, any suite or `aitask_skill_verify.sh` call that walks the trees can
pick the fixtures up, and a killed run leaves them behind. t2615 fixed the same
defect in `tests/test_skill_verify.sh`.

Outcome: the four suites write nothing in the live checkout, delete nothing there,
and still check the same things.

## Approach

The scripts under test derive their root from their own location, so running a
copy's scripts is enough. No production script changes. Each suite gets the
smallest scratch root that it needs:

| Suite | Scratch root | Why |
|---|---|---|
| render, render_uniform | **scripts-only**: `.aitask-scripts`, the live top-level profiles, empty skill roots | they render only their own fixtures. Not reading the live skill trees also means that another suite cannot break the copy |
| dispatch_contract | **full**: the checkout `test_skill_verify.sh` builds | it discovers and renders the real skills |
| template | a bare directory under its existing `$TMP_DIR` | `discover_refs` takes `repo_root` as an argument |

Two suites now need `test_skill_verify.sh`'s setup, so it moves to a shared file,
as the task asks.

**One deliberate difference from the task text.** The task says to drop each fixed
suite's entry from `FOREIGN_FIXTURE_PREFIXES`. The entries stay, relabelled as
leftovers. A killed run of an older version leaves authoring templates that git
does not ignore, so a scratch copy would pick them up as real skills, and the new
suites no longer pre-clean the live trees. The filter only ever deletes from the
copy.

## Files to change

- `tests/lib/skill_checkout.sh` (new)
- `tests/test_skill_verify.sh`
- `tests/test_skill_render.sh`
- `tests/test_skill_render_uniform.sh`
- `tests/test_skill_template.sh`
- `tests/test_skill_dispatch_contract.sh`

## Implementation steps

### Pre-phase (risk mitigations)

1. [coordinate_t2635] Just before the first edit, re-check t2635: its plan file,
   `aitask_claims.sh show 2635`, `git log` and `git status` for `tests/`.
   - It already added shared scratch-checkout helpers → build on them, do not add a
     second set, and adapt steps 1 and 2.
   - Its edits to `tests/test_skill_verify.sh` are uncommitted → edit only the
     lines this plan names, and commit only this task's hunks.
   - Otherwise → send `./ait note 2635 --from 2634 --with-live` naming
     `tests/lib/skill_checkout.sh` and its functions. Say that
     `FOREIGN_FIXTURE_PREFIXES` moved there, and that its entries are kept as
     leftovers for the reason above.

### Main steps

1. **`tests/lib/skill_checkout.sh`** (sourced after `PROJECT_DIR` is set; installs no
   trap in the caller's shell). It sources `headless_release_fixture.sh`,
   `framework_copy.sh` and `.aitask-scripts/lib/headless_prerenders.sh`.
   - `SKILL_SURFACE_ROOTS`: the four surface roots (today `SURFACE_ROOTS` in the verify suite).
   - `project_path <path>`: moved unchanged.
   - `FOREIGN_FIXTURE_PREFIXES` and `drop_foreign_fixtures <root>`: moved, all five
     entries kept. `_t777_20_test_` is still written live (t2635); the other four
     are commented as leftovers of killed runs of older versions. Exact prefixes
     only, as today.
     - The last entry is `"$TEST_SKILL_PREFIX"` today, which only the verify suite
       sets. Here it becomes the literal `_t777_4_test_`: with an empty value the
       delete glob would match every skill in the copy.
     - Before it deletes anything, the function checks the whole list and returns
       non-zero with a `FATAL:` line when an entry does not match `_t<digit>*` (so
       an empty one too) or when `<root>` is empty.
     - It also removes matching files from `<root>/aitasks/metadata/profiles/`. A
       leftover scratch profile would otherwise be copied in as a real profile.
   - `carry_symlinks <src> <dst>`: moved with its comment and messages unchanged.
     The body becomes a subshell that clears the git selectors, makes its own
     `mktemp` list and removes it in a subshell EXIT trap, so it no longer needs
     the caller's `$TMP`.
   - `fixture_paths <root> <prefix>`: moved; the prefix becomes an argument.
   - `fixture_state <root> <prefix>` (new): every directory, file and link under
     those paths, sorted, with a `cksum` for each file and the target for each link.
     Names alone miss an overwritten or replaced file.
   - `clear_skill_env_overrides` (new): unsets `PROFILES_DIR`, `LOCAL_PROFILES_DIR`,
     `USERCONFIG` and `PROJECT_CONFIG` in the calling shell. The profile scanner and
     the resolver honour them, so an inherited value would send reads outside the
     scratch root.
   - `skill_checkout_full <src> <out>`: `hr_build_release_checkout`, then
     `.gitignore`, `aitasks/metadata/profiles/*.yaml`, `carry_symlinks` and
     `drop_foreign_fixtures`. Runs in a subshell with `GIT_CONFIG_GLOBAL=/dev/null`
     and `GIT_CONFIG_NOSYSTEM=1`. Every step is checked; it prints `FATAL:` and
     returns non-zero on failure.
   - `skill_checkout_scripts <src> <out>`: `copy_framework_tree` for
     `.aitask-scripts`, the same profiles, `mkdir -p` of the four surface roots, and
     `drop_foreign_fixtures`. Same failure rule. It never reads the live skill trees.

2. **`tests/test_skill_verify.sh`**
   - Source the new file, delete the moved definitions, call
     `clear_skill_env_overrides` and `skill_checkout_full`, and pass
     `$TEST_SKILL_PREFIX` to `fixture_paths`.
   - Test 4 compares the live trees with `fixture_state` instead of `fixture_paths`.
   - All its tests stay. Add one case to Test 0: a small git repository with a real
     skill, a profile, and a stale `_t1317_ctrl/SKILL.md.j2` and
     `_t777_2_test_x/SKILL.md.j2`. After `skill_checkout_full`, the copy has the real
     skill, its profile and neither stale template, and the source's `fixture_state`
     is unchanged. The source also holds a stale `_t777_2_test_testprofile.yaml`,
     which is not in the copy either.
   - Add a second case: in a fresh `bash` process with `TEST_SKILL_PREFIX` unset,
     source the shared file and run `drop_foreign_fixtures` on a small tree. A real
     skill, command and profile survive and the listed fixtures go. Then, with an
     empty entry added to the list, it returns non-zero and deletes nothing, listed
     fixtures included.

3. **Common edit for render, render_uniform and dispatch_contract**
   - Resolve Python from the live tree as today and keep the minijinja SKIP. Then
     `PYTHON="$(project_path "$PYTHON")"; export AIT_PYTHON="$PYTHON"`, because the
     working directory changes. Call `clear_skill_env_overrides`.
   - Replace the `cleanup` / pre-clean block:
     ```bash
     TMP_DIR="$(mktemp -d)"
     trap 'rm -rf "$TMP_DIR"' EXIT
     ROOT="$TMP_DIR/checkout"
     skill_checkout_scripts "$PROJECT_DIR" "$ROOT" || { echo "FATAL: scratch checkout"; exit 1; }
     LIVE_BEFORE="$(fixture_state "$PROJECT_DIR" "$PREFIX")"
     cd "$ROOT" || exit 1
     ```
     Every `RENDER` / `RESOLVE` / `skill_template.py` path and every repo-root
     argument uses `$ROOT`. The fixtures already use relative paths.
   - **Isolation assertions**, just before the summary, while every fixture still
     exists (they now live until the EXIT trap): `fixture_paths "$ROOT"` lists a
     named fixture, which proves that the lister works, and
     `fixture_state "$PROJECT_DIR"` equals `LIVE_BEFORE`.
   - Update the header comments.

4. **`tests/test_skill_render.sh`** only: the scratch profile goes to
   `$ROOT/aitasks/metadata/profiles/`, and `cleanup_with_profile` goes away.
   Before the first fixture, record the state of the live file of that name: absent,
   or its `cksum`. Before the summary, assert that the state is identical, and
   separately that the scratch profile exists in `$ROOT` with this run's content. A
   leftover of an old killed run therefore does not fail the suite.
   Test 18 (whitelists) reads `"$PROJECT_DIR/$wlf"`, since the copy has no
   `.claude/settings.local.json` or `.codex/`.

5. **`tests/test_skill_dispatch_contract.sh`** only
   - Clear the git selectors before `enter_scratch_cwd`, as the verify suite does,
     and use `skill_checkout_full`.
   - Source `agent_skills_paths.sh` from `$ROOT`; the `CTRL_*` paths use `$ROOT`.
   - Assert that the fresh checkout has no `*-default-` or `*-default-codex-` dirs.
     Today a stale live render can satisfy check 3 or 4; now each render is proven
     to come from this run. If this exposes a real closure gap, report it as its own
     finding and do not weaken the check.
   - The project and user configs are not copied, so check 5 no longer depends on
     one machine's `userconfig.yaml`. `test_skill_template.sh` section 5 covers
     config precedence.

6. **`tests/test_skill_template.sh`**: call `clear_skill_env_overrides` near the top
   (section 5 runs the resolver). In section 6 set `UNIT_ROOT="$TMP_DIR/unit"`,
   create `UNIT_A` and `UNIT_B` under `$UNIT_ROOT/.claude/skills/`, and pass
   `UNIT_ROOT` as `repo_root` in `disco_call` (`sys.path` keeps the live lib). Remove
   `REAL_SK_DIR`, `unit_cleanup` and its trap; the first trap already removes
   `$TMP_DIR`. Add the two isolation assertions.

## Verification

**The old suites are never run in this checkout.** All of this happens in two
disposable shallow clones in the session scratchpad. Each gets the live
`aitasks/metadata/profiles/*.yaml` copied in, because that directory lives on the
task data branch and a clone does not have it. Print `PROJECT_DIR` before each run
to confirm that it is the clone.

- **Baseline clone** (HEAD): run the five old suites and record their assertion counts.
- **Changed clone** (HEAD plus this task's six files):
  - **Counts.** Each suite passes with its baseline count plus the assertions this
    task adds, listed per suite. No prefix entry is removed, so Test 3 of the verify
    suite keeps its two assertions per entry. If t2635 removes one first, expect two
    fewer there. Compare the assertion labels too, so that a lost case cannot hide
    behind a new one.
  - **Leftovers.** Add stale `_t1317_ctrl/SKILL.md.j2` and
    `_t777_2_test_stale/SKILL.md.j2` to the clone. The dispatch and verify suites
    pass, and neither name is discovered.
  - **Sentinels.** Create files at paths that the old suites overwrite or delete:
    `_t777_2_test_basic/SKILL.md.j2`, `_t777_22_test_a/SKILL.md.j2`,
    `_t777_22_test_unit_a/SKILL.md`, `_t1317_ctrl/SKILL.md`, and the scratch profile.
    Take a `sha256sum` manifest of the three skill trees, the OpenCode commands and
    the profiles, ignored files included. It is identical after all five suites, and
    all five pass with every sentinel in place, the scratch profile included.
  - **Overrides.** Run the five suites with `PROFILES_DIR`, `LOCAL_PROFILES_DIR`,
    `USERCONFIG` and `PROJECT_CONFIG` exported to files and directories that hold
    wrong values. All pass.
  - **Negative controls.** In each of the four suites, add one write of a new fixture
    to `"$PROJECT_DIR/.claude/skills/<prefix>leak"`, then separately one overwrite of
    a sentinel. Each run fails on exactly the isolation assertion. In the render
    suite, also overwrite and then separately delete the live scratch-profile
    sentinel: each fails on exactly the profile-state assertion.
  - **Kill test.** `kill -9` the render and dispatch suites while fixtures exist. The
    manifest is unchanged.
- **In this checkout, only after the clone runs pass:** the five new suites pass.
  Render, render_uniform and dispatch also pass when run at the same time.
  `test_skill_verify.sh` takes about 15 minutes, so run it in the background.
- `test_headless_release_fixture_git_selectors.sh`, `test_framework_copy.sh` and
  `test_cd_guard_lint.sh` give the same result as in the baseline clone.
- `shellcheck` on the six files reports nothing new.

Then Step 9 (Post-Implementation) handles gates, archival and push. The work is on
the current branch, so there is no merge.

## Risk

### Code-health risk: low
- `t2635` is being worked on by another session in this same working tree. It edits `FOREIGN_FIXTURE_PREFIXES` in `tests/test_skill_verify.sh` and may extract the same helpers, which would leave two copies · severity: low (residual — addressed by inline pre-phase coordinate_t2635) · → mitigation: inline pre-phase coordinate_t2635

### Goal-achievement risk: low
None identified.

### Planned mitigations
- timing: pre-phase | name: coordinate_t2635 | type: chore | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: concurrent t2635 edits and duplicated helpers | desc: Re-check t2635 before the first edit, reuse its helpers if present, otherwise send it a note naming the shared file

## Post-Review Changes

### Change Request 1 (2026-12-25 12:39)
- **Requested by user:** three verified concerns: (1) `disco_call` put paths inside Python source, so an apostrophe in `TMPDIR` broke the template suite; (2) `rendered_dirs` took an authoring dir such as `choose-default-profile` for a generated variant; (3) `fixture_state` missed changes to a file with a newline in its name and returned 0 when a read failed.
- **Changes made:** all three reproduced first, then fixed. (1) Paths go to Python through `sys.argv`; the suite's own scratch root now has an apostrophe in its name, so every run checks it. (2) `rendered_dirs` globs the exact name `agent_skill_dir` gives and lists directories only, with its own check. (3) `fixture_state` walks with globs, quotes names with `%q`, returns non-zero on any failed read, and ends with a `complete` line only on success. The suites stop when the first state fails, so a later failed read can never equal it, also when neither state lists a fixture. `path_state` does the same for the render suite's scratch profile. Six new checks in Test 0 of the verify suite.
- **Files affected:** `tests/lib/skill_checkout.sh` and the five suites.

## Final Implementation Notes
- **Actual work done:** `tests/lib/skill_checkout.sh` holds the scratch-checkout helpers, most of them moved out of `tests/test_skill_verify.sh`. The render and render_uniform suites run in a scripts-only copy, the dispatch suite in the same full copy the verify suite uses, and the template suite's section 6 under its own temp root. Each suite checks, while its fixtures exist, that the live skill trees are unchanged; the render suite also checks the live scratch profile. No production script changed.
- **Deviations from plan:**
  - `FOREIGN_FIXTURE_PREFIXES` has four entries, not five. `_t777_20_test_` is left out because t2635 removes it: those fixtures are git-ignored renders, so a copy never holds them. The verify suite therefore has two assertions fewer there. The commit includes t2635's uncommitted one-line removal of that entry, since the array moved.
  - An accepted prefix must match `_t<digits>_`, a little stricter than the planned `_t<digit>*`.
  - Developed and tested in a scratch clone and copied into the shared checkout only when ready for review, so other sessions never saw half-made suites.
  - `fixture_state` became stricter than planned, and `path_state` was added (Change Request 1).
- **Files added during implementation:** None beyond the plan's list.
- **Issues encountered:** The three defects of Change Request 1, all in code this task added. The first kill test proved nothing for lack of a process group; it was repeated with one, and both suites died with exit 137 while fixtures existed.
- **Key decisions:** The old suites were run only in a disposable clone. Assertion counts, old → new: render 28 → 32, render_uniform 37 → 39, template 39 → 41, dispatch 73 → 78, verify 71 → 86 (17 added, 2 removed). Negative controls: a new fixture and an overwritten sentinel in each of the four suites, a profile overwrite and delete, and a failed later read each fail on the isolation assertions only.
- **Documentation review:** No documentation changed.
- **Upstream defects identified:**
  - `tests/test_integration_resolver.sh:487 — unguarded or unconfined cd calls make tests/test_cd_guard_lint.sh fail (90 of 92); also reported in test_integration_fields_roundtrip.sh, test_integration_fields_sync.sh, test_merge_lock_broker.sh, test_review_hold_pick_sequence.sh, test_sync_branch_mode_automerge.sh, test_task_worktree_helper.sh, test_update_ledger_lock.sh, test_zip_old.sh and lib/integration_fixture.sh, and test_archive_utils.sh, test_frozen_fleet_batch_live.sh, test_session_hook_install.sh, test_stale_lock.sh and test_who_edits.sh never call enter_scratch_cwd`
