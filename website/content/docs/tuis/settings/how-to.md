---
title: "How-To Guides"
linkTitle: "How-To"
weight: 20
description: "Step-by-step guides for common Settings TUI tasks"
maturity: [stable]
depth: [intermediate]
---

## Mouse Support

The Settings TUI supports full mouse interaction in addition to the keyboard shortcuts:

- **Click a tab name** in the tab bar — switch to that tab (alternative to `a` / `b` / `c` / `g` / `t` / `k` / `m` / `p` / `s`).
- **Click a field row** — focus it; press **Enter** / **Space** to edit or cycle the value.
- **Click on-screen action buttons** — **Save Profile**, **Commit**, **Save Board Settings**, **Save Project Config**, **New Profile**, and dialog buttons are all clickable, no keyboard equivalent required.
- **Scroll wheel** — scroll long tab content (Profiles, Models, Project Config).

All keyboard actions documented below remain available.

## Change the Default Model for an Operation

1. Open the Settings TUI: `ait settings`
2. Press **a** to go to the **Agent Defaults** tab
3. Navigate to the row you want to change. Each operation (e.g., `pick`) has two rows, and the row you choose is the layer the new value is saved to:
   - the operation's own row -- the **project** value, saved to `codeagent_config.json` (shared, git-tracked)
   - the row below it (`└ (inherits project)` until you set one) -- your **user** override, saved to `codeagent_config.local.json` (personal, gitignored)
4. Press **Enter** to open the model picker
5. Press **Shift+Left** / **Shift+Right** to switch between its lists (top used models, top by usage for this operation, all models, or one code agent's models); type to filter the current list
6. Select a model and press **Enter**. It is saved to the layer of the row you opened the picker on, and the change takes effect immediately

> **Note:** A user override only applies to your machine. Other team members continue using the project default.

## Remove a User Override

If you previously set a per-user override and want to revert to the project default:

1. Press **a** to go to the **Agent Defaults** tab
2. Navigate to the **[USER]** row that holds your override (it shows `(d to remove)`)
3. Press **d** or **Delete**
4. The user override is removed and the project default is restored

## Switch a Superseded Default to the Newer Model

When a newer model supersedes one your defaults use, the entry shows `⚠ superseded by <agent>/<model>` underneath it.

1. Press **a** to go to the **Agent Defaults** tab
2. Navigate to the entry with the `⚠ superseded by …` note
3. Press **o**, or press **Enter** and choose **Switch to …**
4. Only that entry's layer changes: a **[PROJECT]** entry is saved and committed, a **[USER]** entry is saved to your local override file

To review every superseded default at once from the command line, run `ait codeagent check-superseded`.

## View Available Models

1. Press **m** to go to the **Models** tab
2. Browse models organized by agent
3. Check the verification scores to see which models are well-tested for each operation

The Models tab is read-only. To update model definitions, edit the `aitasks/metadata/models_<agent>.json` files directly or use the `/aitask-refresh-code-models` skill to research and update models from the web.

## Configure Board Settings

1. Press **b** to go to the **Board** tab
2. Navigate to the **User Settings** section
3. Use **Enter** or **Space** on a cycle field to toggle values:
   - **Auto-refresh (min)** -- Cycles through 0 (disabled), 1, 2, 5, 10, 15, 30
   - **Sync on refresh** -- Toggles between `yes` and `no`
4. Click **Save Board Settings** to persist

> **Note:** The Columns section at the top is read-only. To customize columns, use the [Board TUI]({{< relref "/docs/tuis/board" >}}) directly.

## Edit Project Config Values

1. Press **c** to go to the **Project Config** tab
2. Navigate to the setting you want to change:
   - `codeagent_coauthor_domain`
   - `verify_build`
3. Press **Enter** to open the editor
4. Enter the new value:
   - For `codeagent_coauthor_domain`, enter a domain such as `aitasks.io`
   - For `verify_build`, enter either a single command, a flow-style list such
     as `["npm run build", "npm test"]`, or a block list (`- …` on its own
     lines) — both list forms behave identically. An **inline-list item**
     containing a comma must use the block form instead: the inline `[a, b]`
     form splits on every comma, including one inside quotes. A single scalar
     command is unaffected — `"pytest -k 'a,b'"` is read whole.
5. Click **Save Project Config** to persist the YAML file

> **Note:** Project config values are shared and git-tracked. Changing them affects the whole team.

## Configure Artifact Storage

1. Press **k** to go to the **Artifacts** tab
2. On **default_backend**, press **←** / **→** to choose `local`, `dir` or `gitbranch`. Choosing `gitbranch` with no branch set fills in `aitask-artifacts`
3. To use a different branch, focus **gitbranch branch**, press **Enter** and type the name. A reserved name (`main`, `aitask-data`, …) or one git would refuse is rejected before the dialog closes
4. Click **Save Artifact Settings** — the block is checked by the artifact registry before anything is written, then committed

The `gitbranch` store itself is created by the first `ait artifact` write, or straight away with `ait artifact init-store gitbranch`. If a store already exists on the old branch, run `ait artifact gitbranch-migrate --from <old> --to <new>` as well; the tab shows that command when you change the branch. See [`ait artifact`]({{< relref "/docs/commands/artifact" >}}) for the backend rules.

> **Note:** Saving rewrites `project_config.yaml` without its comments.

## Set Default Execution Profiles

Default profiles let you skip the profile selection prompt by pre-assigning a profile to each skill.

### Using the Settings TUI

1. Press **c** to go to the **Project Config** tab
2. Find the **Default Profiles** section (one row per skill)
3. Press **Enter** on a skill to open the profile picker
4. Select a profile name or `<not set>` to clear
5. Click **Save Project Config** to persist

### Using YAML directly

Add `default_profiles` to `project_config.yaml` (team-wide) or `userconfig.yaml` (personal, gitignored):

```yaml
# project_config.yaml (shared with team)
default_profiles:
  pick: fast
  review: default

# userconfig.yaml (personal override)
default_profiles:
  pick: default   # overrides team's "fast"
```

Valid skill names: `pick`, `fold`, `review`, `pr-import`, `revert`, `explore`, `pickrem`, `pickweb`, `qa`, `shadow`.

### Override with `--profile`

Any skill that supports profiles accepts `--profile <name>` to override both team and personal defaults:

```
/aitask-pick --profile fast
/aitask-fold --profile fast 106,108
/aitask-pickrem 42 --profile remote
```

**Resolution order:** `--profile` argument > `userconfig.yaml` > `project_config.yaml` > interactive/auto-select.

## Edit an Execution Profile

1. Press **p** to go to the **Profiles** tab
2. Select a profile from the dropdown (e.g., `fast`, `default`, `remote`)
3. Navigate to the field you want to change
4. Edit the value:
   - **Boolean fields** -- Press **Enter** or **Space** to cycle: `true` / `false` / `(unset)`
   - **Enum fields** -- Press **Enter** or **Space** to cycle through available options + `(unset)`
   - **String fields** -- Press **Enter** to open a text editor dialog
5. Press **?** on any field to toggle between summary and expanded descriptions
6. Click **Save Profile** to persist changes -- a project-scoped profile is committed as part of the save

Setting a field to `(unset)` removes it from the profile YAML, which means the corresponding question will be asked interactively during the workflow.

## Create a New Execution Profile

1. Press **p** to go to the **Profiles** tab
2. Click **New Profile** at the bottom
3. Fill in the required fields:
   - **Name** -- A short identifier (used as the filename)
   - **Base profile** -- Optionally copy settings from an existing profile
   - **Scope** -- Project (shared) or User (local only)
4. Press **Create**
5. Edit the profile fields as needed
6. Click **Save Profile**

Project-scoped profiles are saved to `aitasks/metadata/profiles/` (git-tracked). User-scoped profiles are saved to `aitasks/metadata/profiles/local/` (gitignored).

Saving a project-scoped file commits it for you, under a message naming the file. That is deliberate: files under `aitasks/metadata/` belong to no task, so [`ait sync`]({{< relref "/docs/commands/sync" >}}) will not commit them on your behalf, and one left dirty blocks task-data sync until someone clears it. User-scoped files are gitignored and are never committed. Nothing here pushes.

If a commit fails, the settings TUI says so and names the command that clears it -- your edit is already saved to disk either way.

## Export Configuration

1. Press **e** from any tab
2. Choose an output path for the `.aitcfg.json` bundle
3. Select which config files to include (or export all)
4. The bundle is created with all selected config files

The export bundle can be shared with team members or used as a backup.

## Import Configuration

1. Press **i** from any tab
2. Select the `.aitcfg.json` file to import
3. Review the files included in the bundle
4. Select which files to import
5. Choose whether to overwrite existing files
6. Imported configs are applied immediately

## tmux integration

When you run `ait settings` inside tmux, you can jump to any other integrated TUI with a single keystroke via the **TUI switcher**:

1. Press **`j`** to open the TUI switcher dialog.
2. Select the target TUI — Monitor, Minimonitor, Board, Code Browser, or Brainstorm — or one of the running code agent windows.
3. The switcher either focuses the existing tmux window running that TUI or creates a new window and launches it.

The settings TUI also hosts the **Tmux** tab, where you can edit the integration defaults (session name, split direction, refresh interval, monitor thresholds) shared by `ait ide`, `ait monitor`, and the TUI switcher itself.

{{< static-img src="imgs/aitasks_tui_switcher_dialog.svg" alt="TUI switcher dialog listing the integrated TUIs and their shortcut keys" caption="The TUI switcher, opened with j from any main TUI." >}}

The TUI switcher requires a tmux session. If you are not running inside tmux yet, see [Terminal Setup]({{< relref "/docs/installation/terminal-setup" >}}) for how to launch one with `ait ide`.

---

**Next:** [Reference](../reference/) — keybindings, config files, profile schema.
