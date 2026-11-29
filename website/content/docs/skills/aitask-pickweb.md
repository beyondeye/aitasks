---
title: "/aitask-pickweb"
linkTitle: "/aitask-pickweb"
weight: 12
description: "Pick and implement a task on Claude Code Web — sandboxed skill with local metadata storage"
maturity: [experimental]
depth: [advanced]
---

A sandboxed version of [`/aitask-pickrem`]({{< relref "/docs/skills/aitask-pickrem" >}}) designed specifically for **Claude Code Web**, where the environment has no push access to `aitask-locks`, `aitask-data`, or `main` branches. It combines task selection and implementation into a single flow with **zero `AskUserQuestion` calls** — all decisions are driven by an execution profile. The only interactive step is **plan approval** via `ExitPlanMode`, and it happens only when the skill writes or re-checks a plan: with an existing plan and `plan_preference: use_current` (the shipped `remote` profile), it implements that plan without asking.

All task metadata (plans, completion markers) is stored in `.aitask-data-updated/` on the current working branch. After the Claude Web session completes, run [`/aitask-web-merge`](../aitask-web-merge/) locally to merge code to main and archive the task.

> **Claude Code Web branch restrictions:** Claude Web can only push to the implementation branch — not to `aitask-locks`, `aitask-data`, or `main`. This means task locking, status updates, and archival cannot happen during the Web session. It is recommended (but not required) to pre-lock the task from your local machine using `ait board` or `ait lock <task_id>` before starting a Claude Web session, to prevent another agent from picking the same task.

**Usage:**
```
/aitask-pickweb 42        # Parent task (no children)
/aitask-pickweb 42_2      # Child task
```

A task ID argument is **required** — there is no interactive task browsing.

> **Note:** Must be run from the project root directory. See [Skills overview](..) for details.
>
> **Codex CLI note:** With the question server that `ait setup` registers, Codex asks every workflow question as a form and carries the workflow through implementation and finalization (commit, archive) on its own. If it ever stops short, prompt it to continue — e.g., `Good, now finish the workflow` or `Good, now continue`.

## Key Differences from /aitask-pickrem

| Aspect | /aitask-pickrem | /aitask-pickweb |
|--------|-----------------|-----------------|
| Lock handling | Acquires lock via `aitask_pick_own.sh` | Read-only lock check only (informational) |
| Status updates | Updates task status to Implementing | No status changes |
| Archival | Full archival via `aitask_archive.sh` | Writes completion marker instead |
| Git operations | Uses `./ait git` (cross-branch) | Uses regular `git` (current branch only) |
| Plan storage | `aiplans/` directory | `.aitask-data-updated/` directory |
| Issue handling | Updates/closes linked issues | Deferred to `/aitask-web-merge` |
| Post-completion | Done — task archived and pushed | Requires follow-up with `/aitask-web-merge` |

## Key Differences from /aitask-pick

| Aspect | /aitask-pick | /aitask-pickweb |
|--------|-------------|-----------------|
| Task selection | Interactive browsing with pagination | Task ID is a required argument |
| Lock handling | Locks the task when you pick it | Read-only lock check; lock beforehand with `ait lock` |
| User prompts | Multiple interactive decision points | Zero `AskUserQuestion` calls; plan approval is interactive whenever a plan is written or re-checked |
| Worktree/branch | Optionally creates worktree on separate branch | Always works on current branch |
| Review loop | User reviews before committing | Auto-commits after implementation |
| Profile | Chosen when the skill starts: `--profile`, then `default_profiles.pick`, then `default` | `--profile`, then `default_profiles.pickweb`, then `default`; on Claude Code Web use `remote` ([Execution Profiles](#execution-profiles)) |
| Branch access | Full access to all branches | Implementation branch only |
| Archival | Full archival process | Completion marker + `/aitask-web-merge` |
| Post-completion | Locked, implemented, committed, archived and pushed in one session | Requires `/aitask-web-merge` on your local machine |

## Step-by-Step

1. **Profile selection** — Sets up the task data (stopping when it is not available, for example because the task-data branch could not be fetched), then chooses the execution profile: a `--profile` argument, then `default_profiles.pickweb`, then `default`. The run stops when the chosen profile's variant is missing and cannot be rendered ([Execution Profiles](#execution-profiles))
2. **Initialize data branch** — Ensures aitask-data worktree and symlinks are ready (required when `ait setup` hasn't been run). No-op for legacy repos
3. **Task resolution** — Validates the task ID argument, loads the task file. Parent tasks with children are rejected (must specify a child ID directly). For child tasks, gathers sibling context from archived plan files
4. **Read-only lock check** — Informational only. Reports any lock on the task, your own included, and always proceeds. Does not acquire or modify locks
5. **Task status checks** — Detects Done-but-unarchived tasks and orphaned parents. Unlike `/aitask-pickrem`, these cases abort with a message to archive the task locally with `/aitask-pick <N>`, which offers archival for both (archival needs cross-branch operations, and `/aitask-web-merge` handles only branches that carry a completion marker)
6. **Planning** — With an existing plan and `plan_preference: use_current`, uses that plan as it is and goes straight to implementation, with no approval prompt. Otherwise uses `EnterPlanMode`/`ExitPlanMode` to write or re-check the plan, and the user approves it (no profile key skips that approval). Plan is saved to `.aitask-data-updated/plan_t<task_id>.md`. Always implements as single task (no child creation in web mode)
7. **Implementation** — Follows the approved plan, runs tests and build verification if configured
8. **Auto-commit** — Stages all changes (including `.aitask-data-updated/` files), commits with the standard `<issue_type>: <description> (t<task_id>)` format
9. **Write completion marker** — Creates `.aitask-data-updated/completed_t<task_id>.json` as the signal for `/aitask-web-merge` to detect and process this branch

### Abort Handling

Since no cross-branch operations are performed during the Web session, abort is simple: display the error, optionally clean up `.aitask-data-updated/` files, and stop. No status revert or lock release is needed.

## Completion and Merging

A Claude Code Web session cannot write to the task data branch, so `/aitask-pickweb` keeps its task data in a `.aitask-data-updated/` directory on the implementation branch:

| File | When it is written | Purpose |
|------|--------------------|---------|
| `plan_t<task_id>.md` | After plan approval, or copied from an existing plan; updated during implementation and committed with the code | The implementation plan, which `/aitask-web-merge` copies to `aiplans/` |
| `completed_t<task_id>.json` | Last, in its own commit `ait: Add completion marker for t<task_id>` | The **completion marker**: it tells `/aitask-web-merge` that the branch is ready |

The completion marker for child task `42_2`:

```json
{
  "task_id": "42_2",
  "task_file": "aitasks/t42/t42_2_add_login.md",
  "plan_file": ".aitask-data-updated/plan_t42_2.md",
  "is_child": true,
  "parent_id": "42",
  "issue_type": "feature",
  "implemented_with": "claudecode/opus5_5",
  "profile": "remote",
  "profile_filename": "remote.yaml",
  "completed_at": "2026-02-24 15:30",
  "branch": "claude-web/t42_2"
}
```

- `parent_id` is the parent task number for a child task and `null` otherwise.
- `implemented_with` is the code agent and model that did the work. `/aitask-web-merge` writes it to the task's `implemented_with` field.
- `profile` and `profile_filename` are the `name` and the file (in `aitasks/metadata/profiles/`) of the execution profile the session ran under. `/aitask-web-merge` sets the task's enforced gates from exactly that file before it archives the task, and stops if the pair fails validation ([When archival stops]({{< relref "/docs/skills/aitask-web-merge" >}}#when-archival-stops)).

`/aitask-pickweb` commits its work but does not push it. `/aitask-web-merge` scans remote branches only, so the branch must be pushed before the next step.

Then run [`/aitask-web-merge`]({{< relref "/docs/skills/aitask-web-merge" >}}) on your local machine. It:
- merges the implementation branch into main, leaving `.aitask-data-updated/` out of the merge;
- copies the plan file to `aiplans/`;
- sets the task's enforced gates from the marker's profile, then archives the task, and its parent when this was the last child. The gates step, or an enforced gate that is still pending, can stop the run before archival ([When archival stops]({{< relref "/docs/skills/aitask-web-merge" >}}#when-archival-stops));
- offers to update or close linked issues;
- pushes main and the task data, then deletes the remote implementation branch, which takes `.aitask-data-updated/` with it.

## Suggested Workflow

```
Local machine          Claude Code Web                          Local machine
─────────────          ───────────────                          ─────────────
1. ait lock 42         2. /aitask-pickweb 42 --profile remote   3. /aitask-web-merge
   (lock task)            (implement + commit)                     (merge + archive)
```

1. **(Recommended)** Pre-lock the task from your local machine using `ait board` or `ait lock <task_id>` to prevent concurrent work
2. Run `/aitask-pickweb <task_id> --profile remote` in Claude Code Web to implement the task
3. After the Web session completes, run `/aitask-web-merge` locally to merge code to main and archive the task

## Execution Profiles

The skill first sets up the task data (`aitask_init_data.sh`, a no-op when it is already set up). It continues only on `INITIALIZED`, `ALREADY_INIT` or `LEGACY_MODE`; `NO_DATA_BRANCH`, which the helper prints when there is no task-data branch or fetching it failed, stops the run before a profile is chosen. It then chooses its execution profile in this order:

1. a `--profile <name>` argument, as in `/aitask-pickweb 42 --profile remote`;
2. `default_profiles.pickweb` in `aitasks/metadata/userconfig.yaml`, then in `aitasks/metadata/project_config.yaml`;
3. otherwise the profile named `default`.

It then runs the skill variant rendered for that profile, `.claude/skills/aitask-pickweb-<profile>-/SKILL.md`. Only the `remote` variant is committed to the repository. Any other profile is rendered on demand, which needs the template renderer that `ait setup` installs, and a Claude Code Web session has not run `ait setup`.

On Claude Code Web, run with the `remote` profile: pass `--profile remote`, or set `default_profiles.pickweb: remote` in `aitasks/metadata/project_config.yaml`. Because the task data is set up first, that setting is read even in a project that keeps its task data on a separate branch. Without either, the choice falls through to `default`, whose variant is not committed and cannot be rendered on Claude Code Web.

When the chosen variant is missing and cannot be rendered, the render step fails, for example with `skill_render: profile '<name>' not found` when no profile has that name. The aitasks installer puts `remote.yaml`, together with `default.yaml` and `fast.yaml`, into `aitasks/metadata/profiles/` and keeps an existing copy. The committed `remote` variant does not read `remote.yaml` on Claude Code Web, but `/aitask-web-merge` does: the file named by the marker's `profile_filename` must exist locally with the same `name`.

A profile's values are fixed into its variant when the variant is rendered, and the skill does not re-render a variant that already exists. After editing `remote.yaml`, re-render the variant with `./.aitask-scripts/aitask_skill_render.sh aitask-pickweb --profile remote --agent claude --force` and commit it ([rendered directories]({{< relref "/docs/development/skill-templating" >}}#rendered-directories-and-gitignore)).

The shipped `remote.yaml` serves both `/aitask-pickrem` and `/aitask-pickweb`. Web mode uses the same profile format as `/aitask-pickrem`, reads these keys and ignores the rest:

| Key | Type | Default | Effect in web mode |
|-----|------|---------|--------------------|
| `name` | string | (required) | Recorded in the completion marker as `profile` |
| `plan_preference` | string | `use_current` | What happens when the task already has a plan: `use_current` uses it as it is, `verify` re-checks it in plan mode, `create_new` plans from scratch |
| `post_plan_action` | string | `start_implementation` | Accepted, with no effect: web mode always continues to implementation after planning |

**Fields that web mode ignores:** `description`, `default_email`, `force_unlock_stale`, `done_task_action`, `orphan_parent_action`, `review_action`, `issue_action`, `abort_plan_action`, `abort_revert_status`, `create_worktree`, `base_branch`, `output_branch`, `enableFeedbackQuestions`.

See [`/aitask-pick` Execution Profiles]({{< relref "/docs/skills/aitask-pick/execution-profiles" >}}) for the full profile reference and [Default Profile Configuration]({{< relref "/docs/skills/aitask-pick/execution-profiles" >}}#default-profile-configuration) for `default_profiles`.

## Build Verification

The skill can optionally verify the build after implementation. See [Build Verification](../aitask-pick/build-verification/) for configuration details.

## Workflows

For the full end-to-end workflow guide, see [Claude Code Web](../../workflows/claude-web/).
