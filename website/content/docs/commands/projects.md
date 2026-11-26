---
title: "Projects"
linkTitle: "Projects"
weight: 39
description: "ait projects command for the per-user registry of linked projects: registering, resolving, grouping and repairing project names"
depth: [advanced]
---

## ait projects

Maintain the per-user registry that maps a logical project name to the checkout of that project on this machine, and resolve a name to its path. Every cross-repo command (`ait create --project`, `ait note --project`, cross-repo dependencies) looks names up through the same three sources (see [Name resolution](#name-resolution)). For the steps to link two projects, see the [Multi-Project workflow]({{< relref "/docs/workflows/multi_project" >}}); for why names are used instead of paths, see [Cross-repo references]({{< relref "/docs/concepts/cross-repo-references" >}}).

```bash
cd /home/you/work/backend && ait projects add     # Register the project in this directory
ait projects list                                 # Every entry with LIVE / OK / STALE
ait projects resolve backend                      # RESOLVED:/home/you/work/backend
ait projects exec backend -- ./ait ls -v 5        # Run a command inside backend
ait projects update backend /home/you/work/services/backend   # Repoint a moved project
ait projects prune --dry-run                      # Show the stale entries prune would drop
ait projects group set frontend storefront        # Put a project in a group
ait projects group rename storefront shop         # Rename a group, or merge it into an existing one
```

### Verbs

| Command | Description |
|---------|-------------|
| `ait projects list` | List every registered project: name, status (`LIVE`, `OK` or `STALE`, see the end of [Name resolution](#name-resolution)), path, and the `git_remote` in parentheses when one is recorded. With no registry file it prints a hint to run `ait projects add` |
| `ait projects add [<path>]` | Register the project at `<path>`, default the current directory. The path must hold `aitasks/metadata/project_config.yaml`. The entry's name, `git_remote` and group come from that file (see [Project identity](#project-identity)), and `last_opened` is set to today (UTC). Re-running it refreshes the entry. An entry with the same name is replaced, so registering a second checkout under a name that is already taken repoints that name |
| `ait projects remove <name> [--force]` | Drop one entry. Asks for confirmation unless `--force`. `rm` is accepted as an alias. An unregistered name is an error |
| `ait projects update <name> <new_path>` | Repoint a registered entry at a new root, which must hold `aitasks/metadata/project_config.yaml`. Refreshes `last_opened` and keeps the entry's `git_remote` and group |
| `ait projects prune [--dry-run] [--yes]` | Drop every `STALE` entry. Asks for each entry unless `--yes` (or `-y`). `--dry-run` prints each stale name and path and changes nothing |
| `ait projects doctor [--clone]` | Walk every `STALE` entry, show its path, last-opened date and `git_remote`, and ask what to do: **p**rune, **u**pdate (asks for the new path), **c**lone, **k**eep, or **s**kip the remaining entries. Clone is offered only with `--clone` and only for an entry that has a `git_remote`. It asks for confirmation, then clones into the registered path; the entry stays `STALE` when the clone fails or holds no aitasks project. An unrecognized answer keeps the entry |
| `ait projects resolve <name>` | Print the resolver's answer for `<name>` as one line: `RESOLVED:<path>`, `NOT_FOUND:<name>` or `STALE:<name>:<path>`. Always exits 0 once a name is given |
| `ait projects exec <name> -- <command>` | Resolve `<name>`, change into its root and run `<command>` there, with that command's exit status. The `--` is optional. On `NOT_FOUND` it stops with the `ait projects add` hint, and on `STALE` with the stale path |
| `ait projects group list` | Print the registered projects under their effective group (see [Project groups](#project-groups)). Groups are sorted and `(ungrouped)` comes last. A stale member is shown as `<name> [STALE]` |
| `ait projects group set <name> <group>` | Assign a registered project to a group. The slug must match `^[a-z0-9][a-z0-9_-]*$` |
| `ait projects group unset <name>` | Mark a registered project as explicitly ungrouped |
| `ait projects group rename <old> <new>` | Rename a group in every registry entry that holds it. If `<new>` already exists, the two groups merge. Both must be valid slugs, and it is an error when no entry holds `<old>` |
| `ait projects group sync` | Fill each entry that has no group from its project's `project.project_group`, and report how many entries changed |

When `ait projects` itself refuses (a validation or registry error), it prints one `Error:` line on stderr and exits 1; `exec` otherwise exits with the status of the command it runs. The errors are an unregistered name, a path that does not exist or holds no aitasks project, an invalid group slug, an unreadable registry file, and a missing Python interpreter. Every verb except `resolve` and `exec` reads the registry through the framework's Python, which `ait setup` installs. When another `ait` process is changing the registry, a writing verb waits up to 10 seconds for it, then stops with "Registry is locked by another ait process — try again."

Starting a project's tmux session with `ait ide` also runs `ait projects add` for it, which registers the project or refreshes its entry. That step is best-effort: if it fails, the session still starts.

### Project identity

A project declares its logical identity in the `project:` block of `aitasks/metadata/project_config.yaml`:

```yaml
project:
  name: backend
  git_remote: https://example.com/acme/backend.git
  project_group: storefront
```

| Field | Required | Notes |
|-------|----------|-------|
| `name` | No. Defaults to the project directory's name | The logical name every cross-repo command uses. It must be unique among your registered projects, because `ait projects add` replaces an entry with the same name. `ait projects add` does not check its characters, but the `<project>#<id>` notation and `ait note --project` accept only lowercase letters, digits, `_` and `-`, so keep the name to those |
| `git_remote` | No | The canonical clone URL. `ait projects add` copies it into the registry, `list` shows it, and `doctor --clone` clones from it |
| `project_group` | No | The group this project falls back to when its registry entry has none. Must match `^[a-z0-9][a-z0-9_-]*$`. `ait projects add` and `group sync` read it only for an entry with no registry group, and stop with an error when it is invalid. The TUIs ignore an invalid value |

`ait projects add` reads this block each time it runs, so a changed `git_remote` is picked up by running `add` again.

### The registry file

The registry is `~/.config/aitasks/projects.yaml`. Set `AITASKS_PROJECTS_INDEX` to a file path to use another location. The file is per-user and per-machine: it lives outside every repository, so it is never committed, and each machine keeps its own. It is a flat list:

```yaml
projects:
  - name: frontend
    path: /home/you/work/frontend
    git_remote: https://example.com/acme/frontend.git
    last_opened: 2026-05-31
    project_group: storefront
  - name: backend
    path: /home/you/work/backend
    last_opened: 2026-05-31
    project_group: storefront
```

Each entry has `name` and `path`, and `git_remote`, `last_opened` and `project_group` when they have a value. Change it with `ait projects`, not by hand: every writing verb rewrites the whole file from these five fields, so comments and any other keys added by hand are dropped. Writes replace the file in one step, and two `ait` processes never write it at the same time.

If the file cannot be read (for example, a hand edit saved it in an encoding other than UTF-8, or a directory sits at its path), `list`, `add`, `remove`, `update`, `prune`, `doctor` and every `group` subcommand stop with "Cannot read the project registry … left unchanged" and do not touch the file. Fix or remove it, then retry. `resolve` and `exec` do not stop: a path that is not a regular file counts as no registry, and other files are read for whatever entries they hold. The TUIs treat an unreadable registry as empty until it is fixed, and live tmux sessions are still listed.

### Project groups

A project group keeps related registered projects together in the [TUI switcher]({{< relref "/docs/tuis" >}}#navigating-between-tuis) and the [Stats TUI]({{< relref "/docs/tuis/stats" >}}), so you can cycle through one set of projects at a time. A project's effective group is decided in this order:

1. A group slug in its registry entry wins.
2. The reserved marker `-` in its registry entry, written by `group unset`, means explicitly ungrouped. The project's config is then not consulted.
3. An entry with no group falls back to the project's own `project.project_group`, if that value is a valid slug.
4. Anything else is ungrouped.

`ait projects add` keeps an entry's existing registry group, including the `-` marker, when it re-registers a project. For a new entry it copies `project.project_group`. `group rename` and `group sync` work on the registry values only: `rename` leaves alone a project whose group comes from its config alone (assign it with `group set` first), and `sync` fills only entries with no group, never overwriting a group or the `-` marker.

### Name resolution

To turn a name into a path, the resolver tries three sources in order and stops at the first match:

1. Running tmux sessions on the current tmux server: an aitasks session whose project directory has that name, then a session whose tmux session name is that name.
2. The registry: the first entry with that name.
3. The environment: an `AITASKS_PROJECT_<name>` variable in the calling shell, holding the project root. Use it as a manual override where there is no tmux and no registry, such as CI or a remote agent.

A match from the registry or the environment is checked for `aitasks/metadata/project_config.yaml` at its path. A stale registry entry stops the search, so it hides an environment variable with the same name.

| `resolve` output | Meaning |
|------------------|---------|
| `RESOLVED:<path>` | The name maps to an aitasks project on disk, from any of the three sources |
| `NOT_FOUND:<name>` | No source knows the name |
| `STALE:<name>:<path>` | The name is known, but its path no longer holds an aitasks project (the project moved or was deleted) |

The `list` status describes registry entries and is worked out separately from the resolver: `LIVE` when a running aitasks tmux session belongs to a project directory with the entry's name, otherwise `OK` when the entry's path holds an aitasks project, and `STALE` when it does not. A name that resolves only from a tmux session or an environment variable has no registry entry, so `list` does not show it.

A name that does not resolve is reported, never repaired for you. A command that needs it stops: on `NOT_FOUND` it prints how to register the project (`cd /path/to/<name> && ait projects add`), and on `STALE` it prints the stale path. Nothing clones a repository to make a name resolve, because only you know which checkout a name should mean. Cloning happens only through `ait projects doctor --clone`.

`ait note --project` uses the same three sources with one difference: it checks every source, and refuses the note when two of them point at different checkouts or one could not be read. See [Sending to another repository]({{< relref "/docs/commands/note" >}}#sending-to-another-repository).
