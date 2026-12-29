---
priority: medium
effort: medium
depends: []
issue_type: bug
status: Implementing
labels: [install_scripts, installation, ait_setup, ait_dispatcher]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 4a36c12bb96d.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
created_at: 2026-12-29 08:48
updated_at: 2026-12-29 08:50
---

## Problem

A project still on the pre-v0.9.0 layout (`aiscripts/` instead of `.aitask-scripts/`) has no working upgrade path that the framework's own messages point to. The two commands disagree about whether aitasks is installed, and each one sends the user to the other:

- `ait upgrade latest` -> `Error: No ait project found in any parent directory ... Run 'ait setup' to install aitasks in the current directory.`
- `ait setup` -> `Error: aitasks already installed in <dir> (found ait or .aitask-scripts/). To upgrade an existing install (recommended), run: ait upgrade latest`

Found while upgrading a real downstream project from v0.1.2 to v0.46.0.

## Root cause

The two checks use different conditions, and neither knows the old layout:

- `packaging/shim/ait:14` needs `./ait` **and** `.aitask-scripts/`. An old project fails this, so every command reports "no project".
- `install.sh:193` (`check_existing_install`) needs `./ait` **or** `.aitask-scripts/`. An old project passes this, so a run without `--force` stops.
- The rename (t326_1, v0.9.0) left no migration. `install.sh` and both retired-files manifests contain no reference to `aiscripts`.

## Affected releases

| Installed version | Local command | Framework version file |
|---|---|---|
| v0.1.0 - v0.2.0 | none (`./ait upgrade` and `./ait install` are both "unknown command") | root `VERSION` |
| v0.3.0 | `./ait install latest` | root `VERSION` |
| v0.4.0 - v0.8.3 | `./ait install latest` | `aiscripts/VERSION` |

- `./ait install latest` works from v0.3.0 and v0.8.3 (tested in throwaway repos), but the global shim cannot reach it: `ait install latest` also gives "No ait project found".
- v0.1.2's own `ait setup` tells users to update with `curl ... install.sh | bash`. Without `--force`, that hits the same "already installed" error.

## Workaround that works today

From the project root:

```bash
curl -fsSL https://raw.githubusercontent.com/beyondeye/aitasks/main/install.sh | bash -s -- --force
ait setup
```

Tested from v0.1.2: the forced install succeeded, no existing task or plan file changed, and `ait upgrade latest` then reported "Already up to date". `ait setup` was not part of the test.

## What the forced install leaves behind

1. **`aiscripts/` stays**, next to the new `.aitask-scripts/`. In the tested project all of its files were byte-identical to v0.1.2, so content-hash pruning would have been safe.
2. **Root `VERSION` stays at the old version** (v0.1.0 - v0.3.0 installs). The `legacy_root_version` probe (`install.sh:1887`) requires `.aitask-scripts/` to exist already, which is never true on this path, so the file is kept as if it belonged to the project.
3. **Retired skills stay** and still call `./aiscripts/...`. The installer printed "No retired skill surfaces present". Missing from `retired_skills_manifest.txt`:
   - `aitask-cleanold` (shipped v0.1.0 - v0.3.0)
   - `aitask-create2` (shipped v0.1.0 - v0.9.0, so v0.9.0 projects on the normal upgrade path are affected too)
   - `aitask-zipold` (shipped v0.4.0)
4. **No changelog or version line for v0.4.0 - v0.8.3.** `show_upgrade_changelog` does not look in `aiscripts/VERSION`, so it finds no current version and skips silently.
5. **Nothing is committed, even if the project tracked the framework.** `commit_installed_files` only checks whether `.aitask-scripts/VERSION` is tracked. The tested project had tracked `ait` and `aiscripts/`, and ended up with over 1,100 untracked files and one info line.
6. **Misleading stats warning:** "Code-agent stats migration did not complete - retried on the next 'ait setup' / 'ait upgrade'". Nothing failed. `migrate` exits 0 and prints nothing when no `models_*.json` is committed yet, and `setup_model_stats_migration` (`aitask_setup.sh:1571`) treats empty output as a crash. After committing the registry in a test clone, a `--dry-run` printed normal `MIGRATE_PLAN` lines.

## Suggested fix

Fix `install.sh` first. It is downloaded live from `main`, so the change reaches every stuck user at once. A shim fix only arrives with a package update, and v0.1.x - v0.2.0 users who follow their own setup message never use the new shim.

1. **`install.sh` detection and message.** Recognise the legacy layout (`./ait` + `aiscripts/`, no `.aitask-scripts/`). Do not recommend `ait upgrade latest` there. With a terminal, offer the migration; without one, print the exact `--force` command.
2. **Shim.** Recognise the same layout. For `upgrade` and `setup`, say that this is an old install and run the installer's migration path after confirmation. For other commands, print the one command that works instead of "No ait project found".
3. **Migrate the leftovers** in the forced install:
   - Remove `aiscripts/` files by content hash, as `aitask_prune_retired_skills.sh` does; keep and report anything modified or unknown.
   - Read the old version from `aiscripts/VERSION`, then from root `VERSION`.
   - Remove root `VERSION` only when it is provably the framework's: legacy layout, no `aiscripts/VERSION`, and content matching a release up to v0.3.0. From v0.4.0 on, a root `VERSION` belongs to the project (t1772).
   - Add the three retired skills to `retired_skills_manifest.txt`.
4. **Auto-commit.** Decide whether a tracked `aiscripts/` counts as having opted in to tracking the framework. If not, print a clear next step for the untracked files.
5. **Stats warning.** Tell "nothing to migrate" apart from "did not run", for example with an explicit status line or by checking the exit code.
6. **Docs.** Add a short "Upgrading from a version before v0.9.0" section to `website/content/docs/installation/_index.md` (its Upgrade section says `ait upgrade latest` works in any project) and to the `ait upgrade` section of `website/content/docs/commands/setup-install.md`.

## Acceptance criteria

- In a legacy project, no message from the shim or `install.sh` recommends a command that fails there.
- One documented command takes v0.1.2, v0.3.0 and v0.8.3 fixtures to the current layout, with no unmodified `aiscripts/` files, stale framework `VERSION` or retired skills left.
- User-modified files under `aiscripts/`, a project-owned root `VERSION`, and all task and plan files survive.
- A first install with no committed model registry prints no stats failure warning.
- Tests cover this, extending `tests/test_global_shim.sh`, `tests/test_prune_retired_skills.sh` and the `tests/test_install_*` family. Fixtures can be built with `git archive <tag>`.
