---
title: "Reference"
linkTitle: "Reference"
weight: 30
description: "Keyboard shortcuts, configuration files, and profile schema reference"
maturity: [stable]
depth: [advanced]
---

## Keyboard Shortcuts

### Global

| Key | Action |
|-----|--------|
| **a** | Switch to Agent Defaults tab |
| **b** | Switch to Board tab |
| **c** | Switch to Project Config tab |
| **g** | Switch to Project Groups tab |
| **t** | Switch to Tmux tab |
| **k** | Switch to Artifacts tab |
| **m** | Switch to Models tab |
| **p** | Switch to Profiles tab |
| **s** | Switch to Shortcuts tab |
| **e** | Export all configs |
| **i** | Import configs |
| **r** | Reload all configs from disk |
| **j** | Open the TUI switcher |
| **?** | Open the shortcut editor (on a Profiles field it toggles the field description instead — see below) |
| **q** | Quit |

### Within Tabs

| Key | Action | Context |
|-----|--------|---------|
| **Enter** / **Space** | Edit field or cycle value | Agent Defaults, Board, Profiles |
| **Enter** | Edit the gitbranch branch (validated before the dialog closes) | Artifacts |
| **←** / **→** | Cycle the default backend | Artifacts |
| **Enter** | Assign or change selected project's group | Project Groups |
| **d** / **Delete** | Remove user override | Agent Defaults |
| **o** | Switch the selected superseded model to its newer model (on a `⚠ superseded by …` entry; **Enter** offers the same switch) | Agent Defaults |
| **h** | Assign or change selected project's group | Project Groups |
| **u** | Clear selected project's group | Project Groups |
| **n** | Rename a project-group | Project Groups |
| **y** | Sync missing groups from repo configs | Project Groups |
| **f** | Refresh groups from the registry | Project Groups |
| **?** | Toggle field description (summary/expanded) | Profiles |
| **Tab** / **Shift+Tab** | Move focus between the profile selector, search box, fields and buttons | Profiles |
| **w** | Save the selected profile (after a confirmation; only when it has unsaved changes) | Profiles |
| **v** | Revert the selected profile's unsaved changes | Profiles |
| **x** | Delete the selected profile (after a confirmation) | Profiles |
| **Enter** | Open the shortcut editor for the selected row's scope | Shortcuts |
| **d** | Reset scope — clear every override for the selected row's scope (after a confirmation) | Shortcuts |
| **l** | Lint coherence — report actions that should share a key across TUIs but have drifted apart | Shortcuts |
| **Escape** | Close dialog or cancel | Modals |

### Mouse Interactions

| Action | Effect |
|--------|--------|
| Click a tab name | Switch to that tab |
| Click a field row | Focus the row (then **Enter** / **Space** edits or cycles) |
| Click action buttons (Save, Commit, New Profile, etc.) | Activate the button |
| Scroll wheel | Scroll the focused tab content |

## Tabs

| Tab | Shortcut | Editable | Description |
|-----|----------|----------|-------------|
| Agent Defaults | **a** | Yes | Default agent/model per operation, project and user layers |
| Board | **b** | Partially | Columns (read-only), user settings (editable) |
| Project Config | **c** | Yes | Shared values from `project_config.yaml` such as coauthor domain and build verification |
| Project Groups | **g** | Yes | Per-user registered-project group membership, backed by `ait projects group` |
| Tmux | **t** | Yes | Tmux integration settings (session name, split direction, monitor options, git TUI) |
| Artifacts | **k** | Yes | The `artifacts:` block of `project_config.yaml` — the default artifact backend and the `gitbranch` branch |
| Models | **m** | No | Available models per agent with verified scores |
| Profiles | **p** | Yes | Execution profiles that pre-answer workflow questions |
| Shortcuts | **s** | Yes | Keyboard shortcuts of every TUI, with per-user overrides |

## Agent Defaults Operations

| Operation | Description |
|-----------|-------------|
| `task-pick` | Model used for picking and implementing tasks |
| `explain` | Model used for explaining/documenting code |
| `batch-review` | Model used for batch code review operations |
| `raw` | Model used for direct/ad-hoc code agent invocations (passthrough mode) |

Each operation has a **[PROJECT]** row and, under it, a **[USER]** row. When a row is wider than the terminal, the parts that do not fit (the operation name, the model name, the verified score, the `(d to remove)` hint) move whole onto the lines below, indented less when needed, so a part is cut off only when it is wider than the whole row.

## Configuration Files

| File | Scope | Editable via TUI | Description |
|------|-------|-------------------|-------------|
| `aitasks/metadata/codeagent_config.json` | Project | Yes (Agent Defaults) | Default agent/model per operation |
| `aitasks/metadata/codeagent_config.local.json` | User | Yes (Agent Defaults) | Per-user overrides (gitignored) |
| `aitasks/metadata/board_config.json` | Project | No | Board column definitions |
| `aitasks/metadata/board_config.local.json` | User | Yes (Board) | User board settings (gitignored) |
| `aitasks/metadata/project_config.yaml` | Project | Yes (Project Config, Tmux, Artifacts) | Shared workflow settings such as coauthor domain and build verification, tmux integration, and the `artifacts:` backend registry |
| `aitasks/metadata/userconfig.yaml` | User | Yes (Shortcuts) | Per-user settings, including the `shortcuts:` key overrides (gitignored) |
| `~/.config/aitasks/projects.yaml` | User | Yes (Project Groups) | Registered project paths and per-user `project_group` membership |
| `aitasks/metadata/models_claudecode.json` | Project | No | Claude Code model definitions |
| `aitasks/metadata/models_codex.json` | Project | No | Codex CLI model definitions |
| `aitasks/metadata/models_opencode.json` | Project | No | OpenCode model definitions |
| `aitasks/metadata/profiles/*.yaml` | Project | Yes (Profiles) | Execution profiles (git-tracked) |
| `aitasks/metadata/profiles/local/*.yaml` | User | Yes (Profiles) | User execution profiles (gitignored) |

## Profile Schema

Execution profiles are YAML files with the following keys. All keys are optional -- omitted keys cause the corresponding question to be asked interactively.

### Identity

| Key | Type | Options | Description |
|-----|------|---------|-------------|
| `name` | string | -- | Profile display name |
| `description` | string | -- | Brief description of what the profile does |

### Task Selection

| Key | Type | Options | Description |
|-----|------|---------|-------------|
| `skip_task_confirmation` | bool | `true`, `false` | Skip the "Is this the correct task?" confirmation |
| `default_email` | enum | `userconfig`, `first` | How to resolve the assignee email without asking |

### Branch & Worktree

| Key | Type | Options | Description |
|-----|------|---------|-------------|
| `create_worktree` | bool | `true`, `false` | Whether to create a separate git worktree for the task |
| `base_branch` | string | -- | Branch name to base the task branch on |
| `output_branch` | string | -- | Branch the finished work is merged into; defaults to `base_branch` |

### Planning

| Key | Type | Options | Description |
|-----|------|---------|-------------|
| `plan_preference` | enum | `use_current`, `verify`, `create_new` | What to do when an existing plan is found |
| `plan_preference_child` | enum | `use_current`, `verify`, `create_new` | Same as above, but specifically for child tasks (takes priority) |
| `post_plan_action` | enum | `start_implementation` | What to do after plan is saved |

### Feedback

| Key | Type | Options | Description |
|-----|------|---------|-------------|
| `enableFeedbackQuestions` | bool | `true`, `false` | Whether supported skills ask for satisfaction feedback after completion (`(unset)` behaves like `true`) |

### Exploration

| Key | Type | Options | Description |
|-----|------|---------|-------------|
| `explore_auto_continue` | bool | `true`, `false` | Auto-continue to implementation after exploration |
| `explore_label_confirm` | enum | `ask`, `auto`, `existing_only` | How [`/aitask-explore`]({{< relref "/docs/skills/aitask-explore" >}}) settles the new task's labels: confirm them, accept them silently, or restrict them to labels already in the project vocabulary |

### QA

| Key | Type | Options | Description |
|-----|------|---------|-------------|
| `qa_mode` | enum | `ask`, `create_task`, `implement`, `plan_only` | What to do with test proposals in [`/aitask-qa`]({{< relref "/docs/skills/aitask-qa" >}}) |
| `qa_run_tests` | bool | `true`, `false` | Whether to run discovered tests during QA analysis |

### Shadow Review

| Key | Type | Options | Description |
|-----|------|---------|-------------|
| `shadow_impl_review_tier` | enum | `quick`, `default`, `advanced`, `deep` | Default effort tier for the [shadow's implementation review]({{< relref "/docs/skills/aitask-shadow" >}}#choosing-the-tier). Set = a generic "review the implementation" runs at that tier with no prompt; unset = the shadow asks. A tier named in your ask always wins. Read from the profile the shadow resolves: the one `default_profiles.shadow` names, or `default` when no mapping is set |

### Manual Verification

| Key | Type | Options | Description |
|-----|------|---------|-------------|
| `manual_verification_followup_mode` | enum | `ask`, `never` | Controls task-workflow Step 8c — whether to offer a manual-verification follow-up task after committing changes |
| `manual_verification_mode` | enum | `ask`, `manual`, `autonomous`, `autonomous_with_plan` | Controls Manual Verification Step 1.5 — whether (and how) an AI agent runs the checklist before the interactive loop. The per-item `auto` verb stays available regardless |

### Lock Management

| Key | Type | Options | Description |
|-----|------|---------|-------------|
| `force_unlock_stale` | bool | `true`, `false` | Automatically force-unlock stale locks |

### Remote Workflow

These keys control behavior for the fully autonomous remote workflow (`/aitask-pickrem`):

| Key | Type | Options | Description |
|-----|------|---------|-------------|
| `done_task_action` | enum | `archive`, `skip` | What to do with tasks that have status Done |
| `orphan_parent_action` | enum | `archive`, `skip` | What to do with orphaned parent tasks |
| `complexity_action` | enum | `single_task`, `create_children` | How to handle complex tasks |
| `review_action` | enum | `commit`, `need_changes`, `abort` | What to do after implementation review |
| `issue_action` | enum | `close_with_notes`, `comment_only`, `close_silently`, `skip` | How to handle linked issues during archival |
| `abort_plan_action` | enum | `keep`, `discard` | What to do with plan files on abort |
| `abort_revert_status` | enum | `Ready`, `Editing` | Status to revert to on abort |

## Project Config Keys

| Key | Type | Description |
|-----|------|-------------|
| `codeagent_coauthor_domain` | string | Email domain used for custom code-agent commit coauthors |
| `codex_questions_server` | boolean | Written by `ait setup`. `false` records that the project declined the Codex `aitask_questions` question server, so setup neither asks again nor registers it. `ait setup --with-codex-questions` sets it back to `true`. Absent means no decision is recorded |
| `verify_build` | string or list | Shell command(s) run after implementation to verify the build |
| `test_command` | string or list | Shell command(s) for running project tests — used by [`/aitask-qa`]({{< relref "/docs/skills/aitask-qa" >}}). Auto-detects if not set |
| `lint_command` | string or list | Shell command(s) for linting project code — used by [`/aitask-qa`]({{< relref "/docs/skills/aitask-qa" >}}). Skipped if not set |
| `default_profiles` | dict | Default execution profile per skill. Maps skill names (`pick`, `fold`, `review`, `pr-import`, `revert`, `explore`, `pickrem`, `pickweb`, `qa`, `shadow`) to profile names (without `.yaml`). Users can override in `userconfig.yaml`. The `--profile` argument overrides both |

## Model Entry Schema

Each model in `models_<agent>.json`:

```json
{
  "name": "opus4_7_1m",
  "cli_id": "claude-opus-4-7[1m]",
  "notes": "Most intelligent model for agents and coding",
  "verified": {
    "pick": 80,
    "explain": 80,
    "batch-review": 0
  }
}
```

| Field | Description |
|-------|-------------|
| `name` | Internal identifier (underscored, no dots) |
| `cli_id` | Exact model ID for the CLI binary's model flag |
| `notes` | Human-readable description |
| `verified` | Per-operation starting scores: 0 = untested, 1-49 = partial, 50-79 = verified, 80-100 = highly verified. Nothing updates them; see [Shown score](#shown-score) |

### Usage and Score Counters

> See [Verified Scores]({{< relref "/docs/skills/verified-scores" >}}) for a user-facing overview of how these scores are collected and what they mean.

The counters behind the scores, `usagestats` and `verifiedstats`, are kept on the `aitask-stats` git branch, one `<agent>.json` file per code agent with an entry per model name:

```json
{
  "schema": 1,
  "models": {
    "opus4_7_1m": {
      "usagestats": {
        "pick": {
          "all_time": {"runs": 7},
          "month": {"period": "2026-03", "runs": 3},
          "prev_month": {"period": "2026-02", "runs": 2},
          "week": {"period": "2026-W11", "runs": 1}
        }
      },
      "verifiedstats": {
        "pick": {
          "all_time": {"runs": 5, "score_sum": 400},
          "month": {"period": "2026-03", "runs": 2, "score_sum": 180},
          "prev_month": {"period": "2026-02", "runs": 1, "score_sum": 80},
          "week": {"period": "2026-W11", "runs": 1, "score_sum": 100}
        }
      }
    }
  }
}
```

The branch also holds a marker per agent, `migrations/<agent>.json`, written when that agent's older counters were moved out of `models_<agent>.json`. Until an agent has its marker, its `models_<agent>.json` rows can still carry `usagestats` / `verifiedstats` from before the move, and readers add them to the branch counters. Once the marker exists, readers use the branch counters only. [Verified Scores]({{< relref "/docs/skills/verified-scores#storage" >}}) explains when the move happens and how the branch is kept up to date.

### Verified Stats Buckets

Each skill entry in `verifiedstats` contains these buckets:

| Bucket | Period Key | Description |
|--------|-----------|-------------|
| `all_time` | (none) | Cumulative stats across all ratings |
| `month` | `YYYY-MM` | Stats for the calendar month of the latest recorded run |
| `prev_month` | `YYYY-MM` | Stats for the calendar month before it |
| `week` | `YYYY-Www` | Stats for the ISO 8601 week of the latest recorded run |

Each bucket contains `runs` (number of ratings) and `score_sum` (sum of mapped scores, where raw 1-5 maps to 20-100).

The buckets roll over only when the next run for that model and skill is recorded, so a model that has not been used for a while keeps its old buckets. Readers therefore compare each bucket's `period` with today: a bucket counts as "this month", "previous month" or "this week" only when its period is that month or week. A `month` bucket from last month that has not rolled over yet counts as the previous month. "Recent" means this month plus the previous month.

`usagestats` has the same buckets with `runs` only. Its counts go up on every task completion, whether or not a satisfaction rating is collected. The model picker's top lists rank by it.

### Shown score

The score shown for a model and operation, in `ait codeagent list-models`, the model picker and the Agent Defaults and Models tabs, is the rounded `all_time` average of its `verifiedstats` entry when that entry has runs. When it has none, the shown score is the model's `verified.<skill>` value from `models_<agent>.json`. Recording a rating never changes `verified`.

Old flat-format stats (`{"runs": N, "score_sum": S}`) are migrated automatically to the bucketed format on the next update.

### All-Providers Aggregation

> See [Verified Scores]({{< relref "/docs/skills/verified-scores#provider-specific-vs-all-providers" >}}) for a user-facing explanation of provider-specific versus all-providers views.

To compute cross-provider stats for the same underlying LLM model:

1. Extract the model portion from each entry's `cli_id` by stripping the `provider/` prefix (e.g., `openai/gpt-5.4` and `opencode/gpt-5.4` both normalize to `gpt-5.4`)
2. Group entries with identical normalized model IDs across all `models_*.json` files
3. For each skill, sum `runs` and `score_sum` from the matching bucket across the group
4. For the `month`, `prev_month` and `week` windows, first resolve each provider's buckets against today (see above), then sum the resolved windows

This aggregation is performed at read time by consumers — no duplicate aggregate values are stored.

`ait settings` implements this aggregation in the Models tab (cross-provider summary lines) and the Agent Defaults tab (all-providers hints).

## Export Bundle Format

Config bundles use the `.aitcfg.json` extension and contain:

```json
{
  "_export_meta": {
    "version": 1,
    "timestamp": "2026-03-03T12:00:00",
    "file_count": 5
  },
  "codeagent_config.json": { ... },
  "models_claudecode.json": { ... }
}
```

Bundles include only the files matching the default patterns: `*_config.json`, `*_config.local.json`, `models_*.json`, `models_*.local.json`.

An export copies each `models_*.json` file as it is on disk. Once a project's usage and score counters have moved to the `aitask-stats` branch, and the `models_*.json` files without them have reached this checkout, a bundle carries no counters. A project whose counters have not moved yet still has them in `models_*.json`, so its bundles include them. That is the case when the move is turned off with `AIT_STATS_MIGRATE=0`, when it was deferred, or before `./ait sync` brings in the moved files.

An import always discards the `usagestats` / `verifiedstats` a bundle carries. When a model's row in the destination still holds counters that have not moved, the import keeps those on the imported row of the same name.

---

**Next:** [Workflows]({{< relref "/docs/workflows" >}}) — end-to-end guides for using the TUIs together.
