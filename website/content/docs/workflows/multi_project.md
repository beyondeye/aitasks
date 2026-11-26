---
title: "Multi-Project Workflow"
linkTitle: "Multi-Project"
weight: 48
description: "Register linked projects by name, keep the project registry current, and create tasks, send notes and point at files in another project"
depth: [intermediate]
---

When you work on more than one aitasks project, for example a `frontend` app and the `backend` service it calls, work in one often needs to reach into the other: file a task there, point at one of its files, or run a command inside it. You refer to the other project by its name, and each machine maps that name to wherever its own copy of the project is checked out. For why projects are named instead of given as paths, see [Cross-repo references]({{< relref "/docs/concepts/cross-repo-references" >}}).

## Register a linked project

Register each project you want to reach once on every machine you work on:

1. Give the project a name. In that project's `aitasks/metadata/project_config.yaml`, set `project.name`:

   ```yaml
   project:
     name: backend
   ```

   Without it, the project's directory name is used. Use lowercase letters, digits, `_` and `-`, and give each project a different name.
2. From that project's directory, register it:

   ```bash
   cd /home/you/work/backend
   ait projects add
   ```

   Running it again refreshes the entry. Opening the project with `ait ide` registers it too.
3. Back in your own project, run `ait projects list`. It shows `backend` with its path.
4. Use the name: [create a task there](#creating-a-task-in-a-linked-project), [send a note to one of its tasks](#sending-a-note-to-a-linked-projects-task), or [refer to its tasks and files](#referring-to-cross-project-tasks-and-files).

Every verb and option of `ait projects` is listed on the [`ait projects` reference page]({{< relref "/docs/commands/projects" >}}).

## The project registry

The list of projects registered on a machine is the project registry. Each user has one per machine. It is kept outside every repository, so it is never committed, and each machine maps the names to its own checkouts. Change it with `ait projects` rather than by editing it. Where the file lives, its format, and what happens when it cannot be read are on the reference page, under [The registry file]({{< relref "/docs/commands/projects" >}}#the-registry-file).

## How a name resolves to a path

A command finds the project behind a name in your running aitasks tmux sessions and in the project registry. Where neither has it, such as in CI or on a remote agent, set an `AITASKS_PROJECT_<name>` environment variable to the project's root directory. The order these are checked in is under [Name resolution]({{< relref "/docs/commands/projects" >}}#name-resolution).

When a name matches nothing, or points at a directory that no longer holds an aitasks project, the command reports it and stops. To fix it, register the project with `ait projects add`, or repoint the name with `ait projects update` (see [Keep the registry current](#keep-the-registry-current)). A repository is cloned only when you ask for it with `ait projects doctor --clone`.

To see where a name leads, run `ait projects resolve backend`. Its output for each case is listed under [Name resolution]({{< relref "/docs/commands/projects" >}}#name-resolution).

## Keep the registry current

When a project's checkout moves or is deleted, its entry goes stale: the name still points at the old directory, and `ait projects list` marks it as stale.

- If the project moved, point the name at its new location:

  ```bash
  ait projects update backend /home/you/work/services/backend
  ```

  The entry keeps its `git_remote` and its group.
- If the project is gone, run `ait projects prune --dry-run` to see which entries would be dropped, then `ait projects prune`, which asks before dropping each one.
- To go through the stale entries one at a time, run `ait projects doctor`. For each one it offers to prune it, update its path, keep it, or skip the rest. With `--clone` it also offers to clone the project again into its old path, for an entry whose `project_config.yaml` set `project.git_remote` when it was registered.

## Group related projects

A project group keeps related projects together in the [TUI switcher]({{< relref "/docs/tuis" >}}#navigating-between-tuis) and the [Stats TUI]({{< relref "/docs/tuis/stats" >}}), so you move through one group's projects at a time (see [Switching between projects](#switching-between-projects)).

1. Put each project in a group:

   ```bash
   ait projects group set frontend storefront
   ait projects group set backend storefront
   ```

   A group name uses lowercase letters, digits, `_` and `-`, and starts with a letter or digit.
2. Run `ait projects group list` to check. It shows each group with its projects, and the projects in no group last.

A project can also name a default group as `project.project_group` in its `project_config.yaml`. A group set with `ait projects group set` takes precedence over it. `ait projects group unset` takes a project out of its group, even one its config names. Renaming or merging a group, copying config groups into the registry, and the exact order in which a project's group is chosen are under [Project groups]({{< relref "/docs/commands/projects" >}}#project-groups).

## Run a command in a linked project

`ait projects exec` runs one command inside another project without leaving yours. It changes into that project's root directory first:

```bash
ait projects exec backend -- ./ait ls -v 5
```

If the name does not resolve, nothing runs and the error says why.

## Creating a task in a linked project

`ait create --batch --project <name>` creates a task in another linked project without leaving the one you are in. It resolves `<name>`, then runs that project's own task creation, so the new task is numbered and committed in that project.

```bash
# From inside `frontend`, file a coordination task in `backend`
ait create --batch --project backend \
    --name bump_shared_protocol --type bug --priority high \
    --desc "Bump the shared wire protocol version after the frontend change" \
    --commit
```

- `--project` requires `--batch` (non-interactive creation).
- `--project` can be combined with `--parent`, and the parent is looked up in the target project: `ait create --batch --project backend --parent 42` creates a child of `backend`'s task 42. A parent and its children always live in one project, so a task can never be the child of a task in another project. A change that spans two repos is [two parents, one per repo]({{< relref "/docs/workflows/cross_project_dependencies" >}}#planning-paired-work-across-two-repos).

The other `ait create` options are listed under [`ait create`]({{< relref "/docs/commands/task-management" >}}#ait-create).

## Sending a note to a linked project's task

When a task in another project needs context rather than new work, send it a [task note]({{< relref "/docs/workflows/task-notes" >}}#a-task-in-another-repository) with `--project`:

```bash
ait note 42 --project backend --from 349 --text "..."
```

The name resolves as described in [How a name resolves to a path](#how-a-name-resolves-to-a-path), with one difference: every place is checked. If two of them point at different checkouts, or one could not be read, the note is refused instead of being written to one of them. The other project's own tooling writes and commits the note. The recorded sender and every refusal are listed under [`ait note`]({{< relref "/docs/commands/note" >}}#sending-to-another-repository).

## Referring to cross-project tasks and files

When a plan, commit message or task description needs to point at another project's task or file, write the reference with the project's name:

```text
backend#835_3             # task 835_3 in the `backend` project (preferred)
backend#t835_3            # the leading `t` is also accepted
backend:src/protocol.rs   # a file inside the `backend` project
```

- For tasks: `<project>#<id>`, where `<id>` is a parent (`835`) or a parent-child pair (`835_3`). The `t` prefix is optional.
- For files: `<project>:<path>`, where `<path>` is relative to the project root.

Tooling resolves such a reference on every machine where the project's name resolves.

Once names resolve, see [Cross-Project Dependencies]({{< relref "/docs/workflows/cross_project_dependencies" >}}) to block tasks on another project's work, read and update its tasks with `--project`, see cross-repo links on the board, and plan a change that spans two repos.

## Switching between projects

The TUI switcher (`j` in any main TUI) lists your registered projects, including those whose tmux session is not running. Selecting one that is not running starts its session and moves you into it. A project whose path has gone stale is shown dimmed with a `(stale)` marker. Selecting it offers **Prune**, which removes the entry, and **Repoint**, which points it at the project's new location.

When project groups are set, the switcher moves along two axes:

- **Left** / **Right** cycle through the projects of the selected group, plus any running session outside that group, so active work stays reachable.
- **`[`** / **`]`** change the selected group.

The Stats TUI uses the same group navigation when it shows two or more projects. On the agent ranking panes, `[` / `]` change the time window instead.

`ait monitor` shows only projects with a running tmux session. A registered project that is not running appears in the switcher only.

## See also

- [`ait projects`]({{< relref "/docs/commands/projects" >}}): every verb, the registry file, project groups and name resolution
- [Cross-repo references]({{< relref "/docs/concepts/cross-repo-references" >}}): why projects are referred to by name
- [Cross-Project Dependencies]({{< relref "/docs/workflows/cross_project_dependencies" >}}): blocking on another project's work, and planning a change across two repos
- [Task notes]({{< relref "/docs/workflows/task-notes" >}}): sending context to a task in another project
