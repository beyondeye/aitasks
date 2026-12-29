---
Task: t2671_upgrade_path_for_legacy_aiscripts_layout.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2671: Upgrade path for the legacy `aiscripts/` layout

> **Not approved.** Saved on 2026-12-29 when the user deferred the task at the plan prompt. Nothing was implemented. The user confirmed two points before that: the auto-commit rule (decision 5) and the two planned risk mitigations. Review the plan, and check it against the current code, before starting.

## Context

Projects installed before v0.9.0 keep the framework in `aiscripts/`. The global shim does not see them as projects (it wants `.aitask-scripts/`), while `install.sh` says "already installed" (it accepts `./ait` alone). Each command sends the user to the other. `install.sh --force` does work, but it leaves the old scripts, a stale root `VERSION` and retired skills behind, commits nothing, and prints a false stats warning.

Outcome: every message in such a project names a command that works, and one command moves v0.1.2, v0.3.0 and v0.8.3 projects to the current layout without touching user content.

## Decisions

1. **Legacy layout** = `ait` + `aiscripts/` and no `.aitask-scripts/`. Same test in the shim and in `install.sh`.
2. **`install.sh` owns the policy and the question.** The shim only detects. On a terminal it downloads the installer and runs it without `--force`, so the installer asks. Without a terminal it prints the command and exits 1, with no download.
3. **The one command** printed everywhere: `curl -fsSL https://raw.githubusercontent.com/beyondeye/aitasks/main/install.sh | bash -s -- --force --dir <project>` (path quoted with `printf %q`), then `ait setup`.
4. **`aiscripts/` cleanup goes into the existing `retired_scripts_manifest.txt`.** `install.sh` and `ait setup` both already run it, so projects that used the workaround earlier are cleaned too. No new mechanism.
5. **Auto-commit: a tracked `aiscripts/` counts as opted in** (confirmed by the user; sentinel `aiscripts/aitask_ls.sh`, present in every release v0.1.0 to v0.8.3). Same rule as a tracked `.aitask-scripts/VERSION` today: path-scoped, never pushed, files that were dirty before are left alone. Untracked: commit nothing and point to `ait setup`, which lists the files and asks.
6. **Root `VERSION` is removed only when** the layout is legacy, `aiscripts/VERSION` is absent, and the content is exactly `0.1.0`, `0.1.2`, `0.2.0` or `0.3.0` (all values those releases wrote; v0.1.1 shipped `0.1.0`). This replaces the current condition, which could delete a project's own `VERSION` in a damaged current install.

**What we give up:** a v0.1-v0.3 project whose *own* `VERSION` happens to hold one of those four values loses that file (the installer names it when it does). A specific old version (`ait upgrade 0.20.0`) is refused in a legacy project: only the latest release is a supported target. An install interrupted during extraction is no longer "legacy" on the re-run, so its root `VERSION` stays.

## Implementation

### 1. `install.sh`

- New globals `LEGACY_LAYOUT=false`, `AIT_INSTALL_REMOVED_PATHS=()`. Helpers `_install_is_legacy_layout <dir>`, `_install_legacy_version <dir>` (`aiscripts/VERSION`, else a root `VERSION` holding one of the four values, else fail) and `_install_force_command` (decision 3).
- `check_existing_install`: legacy branch first. It sets `LEGACY_LAYOUT` and `EXISTING_INSTALL`, names the old version, and with `--force` proceeds; on a terminal asks "Migrate this project to the current layout? [Y/n]" and sets `FORCE=true`; otherwise `die`s with the one command.
- Same function, non-legacy: recommend `ait upgrade latest` only when both `ait` and `.aitask-scripts/` exist. With only one of them that command fails, so recommend `--force`.
- `show_upgrade_changelog`: version order `.aitask-scripts/VERSION`, then `_install_legacy_version` when the layout is legacy. Drop the unconditional root `VERSION` fallback.
- `main`: compute `legacy_root_version` by decision 6. On removal, print a line naming the file and version, and add `VERSION` to `AIT_INSTALL_REMOVED_PATHS`.
- `_prune_retired`: add each `PRUNED:aiscripts/...` path to `AIT_INSTALL_REMOVED_PATHS`.
- `_install_version_tracked`: use the legacy sentinel when `LEGACY_LAYOUT` is true. Its three callers (headless mode, snapshot, commit) stay in step without edits.
- `snapshot_pre_install_dirty`: add `aiscripts/` and `VERSION` to the baseline pathspecs. `commit_installed_files`: add `AIT_INSTALL_REMOVED_PATHS` to the commit pathspecs. Only files this run removed are committed; the shared path lists stay unchanged (a parity test compares them).
- `commit_installed_files`, untracked + legacy: print the `ait setup` next step.
- After the prunes, when `LEGACY_LAYOUT` and `aiscripts/` still exists: list up to 20 remaining files, "aiscripts/ was kept: it still holds N file(s) the installer did not remove. The framework no longer uses this directory."

### 2. `packaging/shim/ait` (bash 3.2 compatible)

- In the walk-up loop, stop at the nearest legacy project (`legacy_dir`). The current-layout test comes first, so a migrated project with leftovers still dispatches normally.
- Move the curl/wget download into a function shared with the existing bootstrap.
- `setup`, `upgrade [latest]` and `install [latest]` (the verb old releases advertise) on a terminal: run the installer with `--dir "$legacy_dir"`. If `.aitask-scripts/` is still absent, the user declined: exit 0. After `setup`, `exec "$legacy_dir/ait" setup` with the remaining arguments.
- Everything else (other commands, no terminal, `--help`, a specific version): name the project and its old layout, print the one command, exit 1 (0 for `--help`).

### 3. Pruner and manifests

- `retired_scripts_manifest.txt`: regenerate with the recipe run over `.aitask-scripts/ aiscripts/` (about 53 more paths, 296 blobs). Update the header.
- `retired_skills_manifest.txt`: `DIR` records for `.claude/skills/aitask-cleanold`, `aitask-create2`, `aitask-zipold`, plus their `DIRSHA` records. v0.1.x tarballs shipped them from a top-level `skills/`, so the recipe also reads `skills/<name>` and records those blobs under the `.claude/skills/` path. (Checked: these three are the only shipped Claude skills missing from the manifest.)
- `aitask_prune_retired_skills.sh`, `FILE` records:
  - after removing `X/foo.py`, remove its `X/__pycache__/foo.*.pyc`;
  - then `rmdir` the parents this left empty, upwards, never the project root. Only directories that held a pruned file are tried, and `rmdir` cannot remove a non-empty one;
  - keep a file whose real parent directory is outside the project (`KEPT:…:outside-project`), so a symlinked `aiscripts` never deletes in another checkout.

### 4. `.aitask-scripts/aitask_setup.sh`

- Mirror the removed-paths handling in `_prune_retired`, `snapshot_pre_setup_dirty` and `commit_framework_files`, so `ait setup` commits `aiscripts/` deletions too.
- `setup_model_stats_migration`: `MIGRATE_SKIPPED:all|no_registry` prints "No code-agent stats to migrate." No status line at all keeps today's warning.
- `lib/model_stats_migrate.py` `migrate()`: with no agent requested and none found, return `["MIGRATE_SKIPPED:all|no_registry"]` instead of `[]`. Document it there, in `aitask_model_stats.py` and in `aidocs/framework/model_stats_store.md`.

### 5. Docs

- `website/content/docs/installation/_index.md`: "Upgrading from a version before v0.9.0" under Upgrade: how to recognise it (`aiscripts/` in the project root), the one command, what is removed, what is kept, then `ait setup`.
- `website/content/docs/commands/setup-install.md`: a short paragraph in `ait upgrade` linking there with a `relref`.
- `aidocs/framework/aitasks_extension_points.md`: the scripts manifest covers both roots.

### 6. Tests

- **New `tests/test_install_legacy_layout_migration.sh`** (offline; fixtures from `git archive` laid out as each release installed them; scratch `HOME` and `AITASKS_HOME`):
  - v0.1.2, v0.3.0, v0.8.3, framework tracked: exit 0, current `VERSION`, no `aiscripts/`, no stale root `VERSION`, no retired skills, "Upgrading: v…" line, deletions committed, task and plan files byte-identical.
  - Survivors: a modified script, a user file and its `.pyc` under `aiscripts/`, a project-owned root `VERSION` (own value on v0.1.2; `0.2.0` on v0.8.3), a file dirty before the run (left uncommitted).
  - Untracked framework: no commit, `ait setup` next step shown.
  - No `--force`, no terminal: non-zero exit, no `ait upgrade latest` in the output, and the printed command is extracted and *executed* against a fake `curl`, in a project path containing a space.
  - Workaround project (current layout + leftover `aiscripts/`): cleaned and committed by `ait setup`'s real function sequence.
  - Version skew: this `install.sh` with the v0.46.0 tree as tarball exits 0 and reports the kept `aiscripts/`; a second run with the current tarball cleans it.
- **New `tests/test_legacy_layout_prompt_pty.py`** (`tests/lib/pty_drive.py`): installer prompt accepted and declined; shim `setup` / `upgrade` on a terminal reaches the installer with `--dir`, then `setup` with its arguments.
- **Extend** `test_global_shim.sh` (legacy messages from the root and a subdirectory, no download without a terminal, nearest project wins, leftovers still dispatch), `test_prune_retired_skills.sh` (three skills, `skills/` alias in the completeness check), `test_retired_scripts_manifest.sh` (two roots, `.pyc`, emptied parents, outside-project symlink), `test_install_changelog_preservation.sh` (Test 5 becomes a real legacy layout; new case: `.aitask-scripts/` without `VERSION` keeps the project's file), `test_install_upgrade_changelog.sh` (`aiscripts/VERSION`), `test_setup_model_stats_migration.sh` and `test_model_stats_migrate.py` (no committed registry).

### Post-phase (risk mitigations)

1. [installer_non_legacy_parity] In the scratchpad, build one tarball from this checkout and three non-legacy projects: an empty git repository, a v0.9.0 project and a v0.46.0 project (framework tracked). Run the v0.46.0 `install.sh` and the new `install.sh` on separate copies of each, with the same arguments. Compare exit status, the file tree (path, mode, hash), `git status --porcelain` and the files in the new commit. Expect no difference: the pruner and its manifests come from the shared tarball, so this isolates `install.sh` itself. Explain any difference or fix it. Separately, on the v0.9.0 project, confirm that the only skill the new manifests remove is `.claude/skills/aitask-create2`. Put the result in Final Implementation Notes.

Order: 3, 4, 1, 2, 6, 5, then the post-phase. Commit as `bug: … (t2671)`, then Step 9 (Post-Implementation) for cleanup, archival and merge.

## Files to change

- `install.sh`
- `packaging/shim/ait`
- `.aitask-scripts/aitask_prune_retired_skills.sh`
- `.aitask-scripts/retired_scripts_manifest.txt`
- `.aitask-scripts/retired_skills_manifest.txt`
- `.aitask-scripts/aitask_setup.sh`
- `.aitask-scripts/aitask_model_stats.py`
- `.aitask-scripts/lib/model_stats_migrate.py`
- `aidocs/framework/aitasks_extension_points.md`
- `aidocs/framework/model_stats_store.md`
- `website/content/docs/installation/_index.md`
- `website/content/docs/commands/setup-install.md`
- `tests/test_install_legacy_layout_migration.sh` (new)
- `tests/test_legacy_layout_prompt_pty.py` (new)
- `tests/test_global_shim.sh`
- `tests/test_prune_retired_skills.sh`
- `tests/test_retired_scripts_manifest.sh`
- `tests/test_install_changelog_preservation.sh`
- `tests/test_install_upgrade_changelog.sh`
- `tests/test_setup_model_stats_migration.sh`
- `tests/test_model_stats_migrate.py`

## Verification

1. Run each new and extended test file above; all pass.
2. Pre-fix control: run the new migration, pty and shim tests against the v0.46.0 `install.sh`, shim and manifests in a scratch checkout. The legacy cases must fail there, and each "survives" assertion is noted as a pin that passes both ways.
3. Regression: `test_install_upgrade_dirty_baseline.sh`, `test_install_failopen_probes.sh`, `test_upgrade_prunes_retired_scripts.sh`, `test_shim_extraction_parity.sh`, `test_packaging_cleanup.sh`, `test_headless_prerender_delivery.sh`.
4. `shellcheck` on `install.sh`, the shim, and the two edited scripts: no new findings. `bash -n` on the shim.
5. `cd website && python3 check_links.py --build`.

## Risk

### Code-health risk: medium
- The change deletes files in users' projects, so a wrong ownership rule loses user work · severity: medium · → mitigation: none spawned; covered by the "Survivors", symlink and pre-fix control tests in this plan
- `install.sh` is served live from `main`, so a regression reaches every install and upgrade at once · severity: low (residual — addressed by inline post-phase installer_non_legacy_parity) · → mitigation: inline post-phase installer_non_legacy_parity

### Goal-achievement risk: medium
- Until the next release, the live `install.sh` runs with the v0.46.0 tarball, whose manifests do not know `aiscripts/`: messages, version line, commit and root `VERSION` are fixed at once, the leftover scripts and retired skills only from the next release on · severity: medium · → mitigation: legacy_migration_live_release_check

### Planned mitigations
- timing: post-phase | name: installer_non_legacy_parity | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: install.sh is served live from main, so a regression reaches every install and upgrade at once | desc: Run the old and new install.sh with one tarball on fresh, v0.9.0 and v0.46.0 projects and compare the resulting trees and commits
- timing: after | name: legacy_migration_live_release_check | type: manual_verification | priority: medium | effort: low | inline_risk: high | added_complexity: low | addresses: until the next release the live installer pairs with the v0.46.0 tarball, which cannot clean up aiscripts/ | desc: After the next release, run the documented one-line command over the network on real v0.1.2, v0.3.0 and v0.8.3 projects and check that nothing is left behind
