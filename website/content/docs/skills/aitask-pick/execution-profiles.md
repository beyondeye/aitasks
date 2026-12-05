---
title: "Execution Profiles"
linkTitle: "Execution Profiles"
weight: 15
description: "Profile schema, examples, and customization guide for /aitask-pick and related skills"
depth: [advanced]
---

Execution profiles let `/aitask-pick` and related skills pre-answer workflow questions so you can move from task selection to implementation with fewer prompts.

Profiles are YAML files stored in `aitasks/metadata/profiles/`. They are loaded at the start of `/aitask-pick` and can also be reused by related skills that share the task workflow.

## Shipped Profiles

- **default** -- All questions asked normally (empty profile, serves as a template)
- **fast** -- Skip confirmations, use userconfig email, stay on the current branch, pause for confirmation after plan approval, and skip feedback questions. It records approval checkpoints as gate runs and declares the `risk_evaluated` gate, so a task it picks gets [risk evaluation]({{< relref "/docs/workflows/risk-evaluation" >}}) when it goes through planning, unless the task's own `gates:` field leaves `risk_evaluated` out; picking a [manual-verification]({{< relref "/docs/workflows/manual-verification" >}}) task drops the gate from its enforced set
- **remote** -- Fully autonomous workflow for [`/aitask-pickrem`]({{< relref "/docs/skills/aitask-pickrem" >}}) and [`/aitask-pickweb`]({{< relref "/docs/skills/aitask-pickweb" >}}): no interactive prompts, and `rendered_gates: []`, so it runs and enforces no gates

## Standard Profile Fields

| Key | Type | Description |
|-----|------|-------------|
| `name` | string (required) | Display name shown during profile selection |
| `description` | string (required) | Description shown below the profile name |
| `skip_task_confirmation` | bool | `true` auto-confirms direct task selection |
| `default_email` | string | `"userconfig"`, `"first"`, or a literal email address |
| `create_worktree` | bool | `true` creates a separate worktree; `false` uses the current branch |
| `base_branch` | string | Branch the task branch is cut from when creating a worktree |
| `output_branch` | string | Branch the finished work is merged into; omit to merge into the resolved `base_branch` |
| `plan_preference` | string | `"use_current"`, `"verify"`, or `"create_new"` |
| `plan_preference_child` | string | Same values as `plan_preference`, but only for child tasks |
| `plan_verification_required` | int | Minimum fresh `plan_verified` entries required to skip verification when `plan_preference` is `"verify"` (default `1`) |
| `plan_verification_stale_after_hours` | int | Hours after which a `plan_verified` entry is considered stale (default `24`) |
| `post_plan_action` | string | `"start_implementation"` skips the post-plan checkpoint |
| `post_plan_action_for_child` | string | Same values as `post_plan_action`, but only for child tasks |
| `enableFeedbackQuestions` | bool | `false` disables satisfaction feedback prompts; `true` or omitted keeps them enabled. See [Verified Scores](../../verified-scores/) |
| `doc_review` | bool | `true` turns on the [documentation review]({{< relref "/docs/skills/aitask-pick/documentation-review" >}}) of the review step: the changed pages are reviewed against your doc-update guide, and nothing is committed until the documentation is the revision that was reviewed. `false` or omitted turns it off. The shipped `fast` profile sets `true` |
| `explore_auto_continue` | bool | Used by `/aitask-explore` to continue automatically after exploration |
| `explore_label_confirm` | string | `"ask"` (default), `"auto"`, or `"existing_only"` — controls how [`/aitask-explore`](../../aitask-explore/) settles the labels of the task it creates. `ask` confirms them interactively, `auto` accepts them silently, `existing_only` never mints a new label. Headless profiles must set `auto` or `existing_only` |
| `qa_mode` | string | `"ask"`, `"create_task"`, `"implement"`, or `"plan_only"` — used by [`/aitask-qa`](../../aitask-qa/) to control what happens with test proposals |
| `qa_run_tests` | bool | `true` runs discovered tests, `false` skips test execution — used by [`/aitask-qa`](../../aitask-qa/) |
| `qa_tier` | string | `"q"` (Quick), `"s"` (Standard), or `"e"` (Exhaustive) — pre-selects the [QA analysis tier]({{< relref "/docs/skills/aitask-qa" >}}#three-tiers) and skips the tier prompt |
| `shadow_impl_review_tier` | string | `"quick"`, `"default"`, `"advanced"`, or `"deep"` — pre-selects the effort tier for the [shadow's implementation review]({{< relref "/docs/skills/aitask-shadow" >}}#choosing-the-tier), skipping its tier prompt. A tier named in your ask still wins. Takes effect in the profile the shadow resolves to: the one `default_profiles.shadow` names, else `default` |
| `manual_verification_followup_mode` | string | `"ask"` (default) or `"never"` — whether the workflow offers a manual-verification follow-up task after the implementation is committed |
| `manual_verification_mode` | string | `"ask"` (default), `"manual"`, `"autonomous"`, or `"autonomous_with_plan"` — pre-answers the [Manual Verification]({{< relref "/docs/workflows/manual-verification" >}}#autonomous-verification) up-front offer to let an AI agent run the checklist. Controls only that offer; the per-item `auto` verb stays available regardless |
| `parallel_admission` | string | `"confirm"`, `"warn"` (default), or `"off"` — how loudly the [parallel-admission preflight](../parallel-admission/) surfaces a non-CLEAR verdict. **No value ever stops the workflow.** Quote `"off"`: YAML reads a bare `off` as false. Headless profiles must set it. All three shipped profiles opt out; [why](../parallel-admission/#why-all-three-shipped-profiles-ship-off) |
| `parallel_assessment` | string | `"off"` (default, and what an absent key means), `"show"`, or `"ask"` — opt into the [pre-claim parallel-safety assessment](../parallel-admission/#pre-claim-assessment-opt-in), which runs before the task is claimed. Disabled costs nothing: no checker call, no reading, no prompt. Headless profiles never prompt in either mode |
| `default_gates` | list | Gates declared by a task that has no `gates:` field of its own; the workflow also writes this list into the `gates:` field of each task its batch task creation creates under this profile (tasks created for a cross-repo split get none). A task's enforced gate set is its own `gates:` field when present (an empty `gates: []` declares nothing), otherwise this list, and in both cases only the gates that `rendered_gates` also allows. A manual-verification task keeps only `build_verified`, `tests_pass` and `lint` of those, both when it is created and when its enforced set is computed. When none of the three is in this list, the task is created with no `gates:` field; the manual-verification task offered at a split or after a commit is always created without one. Such a task falls back to this list when picked. Declaring `risk_evaluated` runs the [risk-evaluation step]({{< relref "/docs/workflows/risk-evaluation" >}}) at the end of planning. Declaring a human gate (`plan_approved`, `review_approved`, `merge_approved`) also needs `record_gates: true`, or the task can never be archived. Omit = no default gates |
| `rendered_gates` | list | The gates this profile allows. A gate outside this list is not rendered into the profile's workflow and never runs. When the task is picked, the gate is left out of the enforced set, so it does not block archival even when the task's own `gates:` field declares it. Editing a picked task's `gates:` field makes enforcement fall back to that raw field, with no `rendered_gates` or manual-verification filter, so a declared gate can then block archival. The fallback lasts while the field differs from what it was when the enforced set was computed: picking the task again recomputes the set, and setting the field back restores it. Omit = the same list as `default_gates`; an explicit `[]` allows no gates and does not fall back to `default_gates`. The shipped `remote` profile sets `[]` |
| `record_gates` | bool | `true` records approval checkpoints (plan/review/merge approval, plus build and risk evaluation when they run) as gate-run entries in the task's gate ledger — committed for cross-PC visibility and later resume; omit or `false` = disabled (opt-in, off by default) |

Omitting a key means that question is asked interactively. `enableFeedbackQuestions` is enabled by default when the key is absent. `doc_review` is off when the key is absent.

## Remote-Mode Profile Fields

Remote and web workflows recognize additional profile keys (`force_unlock_stale`, `done_task_action`, `orphan_parent_action`, `complexity_action`, `review_action`, `issue_action`, `abort_plan_action`, `abort_revert_status`). For the full table with types and defaults, see [`/aitask-pickrem` → Remote-Specific Profile Fields]({{< relref "/docs/skills/aitask-pickrem" >}}#remote-specific-profile-fields).

## Example

```yaml
name: worktree
description: Like fast but cuts a worktree from main and merges finished work into dev
skip_task_confirmation: true
default_email: userconfig
create_worktree: true
base_branch: main
output_branch: dev
plan_preference: use_current
plan_preference_child: verify
post_plan_action: start_implementation
post_plan_action_for_child: ask
enableFeedbackQuestions: true
qa_mode: ask
```

## Default Profile Configuration

Instead of selecting a profile interactively each time, you can set a default per skill in `project_config.yaml` (team-wide) or `userconfig.yaml` (personal override):

```yaml
# project_config.yaml (shared with team)
default_profiles:
  pick: fast
  review: default

# userconfig.yaml (personal, gitignored)
default_profiles:
  pick: default   # overrides team's "fast"
```

Valid skill names: `pick`, `fold`, `review`, `pr-import`, `revert`, `explore`, `pickrem`, `pickweb`, `qa`, `shadow`. Values are profile names (without `.yaml` extension) matching the `name` field in profile YAML files.

You can also configure defaults via the Settings TUI: `ait settings` → Project Config tab → Default Profiles section.

## Profile Override Argument

All skills that support profiles accept an optional `--profile <name>` argument to override both team and personal defaults:

```
/aitask-pick --profile fast
/aitask-pick 42 --profile fast
/aitask-fold --profile fast 106,108
/aitask-review --profile default
/aitask-pickrem 42 --profile remote
```

The argument is position-independent and can appear anywhere in the argument string.

### Resolution Order

1. `--profile <name>` argument (highest priority)
2. `userconfig.yaml` → `default_profiles.<skill>` (personal)
3. `project_config.yaml` → `default_profiles.<skill>` (team)
4. The `default` profile (fallback)

In `default_profiles.<skill>`, `<skill>` is one of the valid skill names above (`pick` for `/aitask-pick`). How a profile-aware skill turns the resolved profile into the instructions it follows is in [Skill Templating and Dispatch]({{< relref "/docs/development/skill-templating" >}}).

To start a profile-aware skill from the shell under a chosen profile, use [`ait skillrun`]({{< relref "/docs/commands/skillrun" >}}), for example `ait skillrun pick --profile fast 42`.

## Choosing and editing the profile in a launch dialog

The launch dialog that `ait board` and other TUIs open to start a profile-aware skill has a **Profile** row that shows the profile the run will use. Skills without profile support, such as `/aitask-work-report`, have no Profile row.

**Pr(o)file** lists the project's profiles and marks the skill's default. Choosing another profile adds `--profile <name>` to the launch command. Choosing the default again removes the flag, and the skill resolves its default itself. A profile whose name is not a single word of letters, digits, `.`, `_` or `-` is listed but cannot be chosen, because it cannot be passed as one `--profile` argument.

The launch command also unsets `PROFILES_DIR`, `LOCAL_PROFILES_DIR`, `USERCONFIG` and `PROJECT_CONFIG` for the agent, so the agent reads the same project files as the dialog, even if those variables are set where the agent starts. This holds when the dialog launches a task in another project, too.

**(E)dit** opens the selected profile in the same profile editor as `ait settings`. In a narrow pane, such as the minimonitor companion pane, the editor fills the pane and shows each field on two lines: the field name, then its current value between `◀` and `▶`. Use ←/→ to change the value. The editor has two ways to save:

- **(S)ave** writes the selected profile to `aitasks/metadata/profiles/local/`, under the file name the profile already uses. This is the user-layer override (gitignored), and it shadows the project profile of the same name for future runs. If the profile's skill variants cannot be refreshed afterwards, a warning says so; the next run of the skill refreshes them.
- **Save as (O)ne-shot** (labelled **(O)ne-shot** in a narrow pane) writes `aitasks/metadata/profiles/local/_skillrun_<unique>.yaml` and changes the launch command to `--profile _skillrun_<unique>`, the same mechanism as `ait skillrun --profile-override`. The Profile row then shows **(one-shot)** after the profile name. Choosing another profile with **Pr(o)file** discards the one-shot edits. One-shot files at least an hour old are removed, best-effort, whenever a launch dialog opens.

## Notes

- Use `enableFeedbackQuestions: false` for unattended or non-interactive profiles
- The shipped `fast` and `remote` profiles both disable feedback questions; usage of each skill is still counted
- Profiles are preserved during `install.sh --force` upgrades
- Plan approval is always required and cannot be skipped by profiles

For remote/autonomous extensions, see [`/aitask-pickrem`]({{< relref "/docs/skills/aitask-pickrem" >}}).
