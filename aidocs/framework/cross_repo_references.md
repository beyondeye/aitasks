# Cross-Repo Project References

Authoring-reference for the cross-repo project registry and resolver
introduced by t826_1. Read this when:

- Designing a feature that needs to reach into a sibling aitasks project
  (create a task there, reference a file/spec, coordinate work).
- Writing a plan, commit message, or task description that mentions a
  cross-repo project's task ID.
- Modifying the resolver / registry / `ait projects` / `aitask_create.sh
  --project` surfaces.

## Why

Cross-repo coordination tasks used to hardcode sibling paths like
`../aitasks/`. That broke whenever the sibling layout on disk differed
(another machine, a cloud agent, a re-clone into a fresh dir). The
registry replaces the implicit "wherever-on-disk" assumption with an
explicit logical name that the resolver maps to a path at call time.

## Project identity

Each aitasks project declares its logical identity in
`aitasks/metadata/project_config.yaml`:

```yaml
project:
  name: aitasks
  git_remote: https://github.com/beyondeye/aitasks.git
  project_group: framework
```

| Field        | Required | Notes |
|--------------|----------|-------|
| `name`       | No (default: directory basename) | Logical key. Lowercase, `[a-z0-9_-]`. Must be unique across the user's registered projects. |
| `git_remote` | No       | Canonical clone URL. `ait projects add` copies it into the registry, `list` shows it, and `ait projects doctor --clone` clones a stale entry from it after confirmation. Nothing clones automatically on `NOT_FOUND`. |
| `project_group` | No | Optional fallback group slug for this repo. Valid slugs match `^[a-z0-9][a-z0-9_-]*$`. |

`ait projects add` reads this block; if `project.name` is absent it falls
back to `basename(project_root)`.

## Registry file

Per-user index at `~/.config/aitasks/projects.yaml` (override with the
`AITASKS_PROJECTS_INDEX` env var). Flat list of entries:

```yaml
projects:
  - name: aitasks
    path: /home/ddt/Work/aitasks
    git_remote: https://github.com/beyondeye/aitasks.git
    last_opened: 2026-05-25
    project_group: framework
  - name: aitasks_mobile
    path: /home/ddt/Work/aitasks_mobile
    last_opened: 2026-05-25
    project_group: apps
```

Managed by `ait projects add` (atomic write, idempotent). The file lives
outside every repository (per-user, machine-specific), so it is never
committed. Edit by hand at your own risk — `ait projects add` is the
canonical interface.

**Write path.** Every mutating verb in `aitask_projects.sh` (`add`,
`remove`, `update`, `prune`, `doctor`, `group set|unset|rename|sync`) holds
the registry mutex `${REGISTRY_FILE}.lockd` (`lib/registry_lock.sh`, an
adapter over `lib/stale_lock.sh`; 10 s acquire timeout, t1073) across a
whole-file read-modify-write: a strict re-read inside the lock
(`agent_launch_utils.py --list-registry-strict`), a full rebuild from the five
fields (`build_registry_yaml`, which drops comments and unknown keys), and
`ait_atomic_write_text`. The full rebuild is why an unreadable registry dies
instead of reading as empty (t2163): an empty read would rewrite the file with
no entries. `remove` takes the lock only after its confirmation prompt and
re-reads inside it, so the mutex is never held across a prompt. The mutex is
released by the EXIT trap `registry_lock_acquire` installs, so the script must
not install another `trap … EXIT` (t2164). The bootstrap's silent `add`
(`lib/tmux_bootstrap.sh`, `… >/dev/null 2>&1 || true`) swallows a lock
timeout, skipping one `last_opened` refresh.

## Project groups

A `project-group` is a per-user grouping layer over registered projects. It is
used by the TUI switcher and stats TUI to keep related repos together while
still keeping live out-of-group sessions reachable.

Membership resolution is defined by the current registry/discovery code:

1. A registry entry with `project_group: <slug>` is authoritative.
2. A registry entry with `project_group: -` is explicitly ungrouped and does
   not fall back to the repo config.
3. A registry entry with no `project_group` falls back to that repo's
   `project.project_group`, if present and valid.
4. Missing, empty, invalid, or sentinel config values resolve to ungrouped.

Valid user slugs match `^[a-z0-9][a-z0-9_-]*$`. The `-` sentinel is reserved
for the registry's explicit-ungrouped state and is not a valid user slug.

Manage groups through `ait projects group`, not by editing the registry by hand:

| Command | Effect |
|---------|--------|
| `ait projects group list` | Print registered projects grouped by effective project-group, with `(ungrouped)` last. |
| `ait projects group set <name> <group>` | Assign a registered project to a validated slug. |
| `ait projects group unset <name>` | Write the `-` sentinel so the project is explicitly ungrouped. |
| `ait projects group rename <old> <new>` | Rename every registry row with `<old>` to `<new>`; if `<new>` exists, memberships merge. |
| `ait projects group sync` | Backfill absent registry groups from repo configs; existing groups and `-` sentinels are left unchanged. |

## Resolver

`./.aitask-scripts/aitask_project_resolve.sh <name>` is the internal
resolver. The user-facing entry point is `ait projects resolve <name>`,
which re-emits the resolver's output verbatim.

**Resolution order:**

1. **Live tmux scan** — `discover_aitasks_sessions()` in
   `.aitask-scripts/lib/agent_launch_utils.py:255` enumerates currently
   live tmux sessions. Matches `<name>` against `project_name` (basename
   of the project root) first, then `session`. Each session's root comes
   from its `@aitask_project_root` ownership stamp (set when `ait ide` /
   the bootstrap claims the session), else a pane-cwd vote, else the
   legacy tmux global env var `AITASKS_PROJECT_<sess>` —
   `discover_aitasks_sessions()` applies all three internally (t1922).
2. **Per-user index** — `~/.config/aitasks/projects.yaml` (above). The
   single-name lookup (`index_lookup_path`) is a lean awk reader, kept off
   Python for resolve latency and pinned to `--resolve-index` by
   `tests/test_registry_reader_parity.sh`. It skips a registry path that is
   not a regular file and reads non-UTF-8 bytes as they are, which is why
   `resolve` / `exec` / `create --project` keep working on a registry that
   the strict reader (and so every mutating verb) refuses. The first entry
   with the name wins, and a STALE hit returns `STALE:` without consulting
   tier 3.
3. **Process env var** — `AITASKS_PROJECT_<name>` set in the calling
   shell environment. Useful as a manual override for non-tmux contexts
   (CI, remote agents). This is the *process* env var, not the tmux
   global with the same shape (the tmux global is consumed by step 1).

**Output protocol** (always exit 0, exactly one line on stdout):

| Line                      | Meaning |
|---------------------------|---------|
| `RESOLVED:<absolute-path>`| Project found; path is a valid aitasks project root. |
| `NOT_FOUND:<name>`        | No resolution tier matched: no running tmux session, registry entry or `AITASKS_PROJECT_<name>` variable names it. |
| `STALE:<name>:<path>`     | Registered, but `<path>` no longer contains `aitasks/metadata/project_config.yaml`. |

Consumers parse on the prefix and treat unknown prefixes as failure.

**`candidates <name>` — every match, for a mutating consumer.** The named
resolve stops at the first hit, so it cannot report a conflict, and `list`
folds an unavailable interpreter into empty output. A consumer that **writes
into** the resolved repository must not pick silently, so this additive mode
enumerates every match in every tier plus a completeness verdict:

| Line | Meaning |
|------|---------|
| `CANDIDATE:<tier>:<RESOLVED\|STALE>:<path>` | One match; `<tier>` is `tmux`, `registry` or `env`. Zero or more lines. |
| `CANDIDATES_COMPLETE` | Last line: every tier was read. |
| `CANDIDATES_INCOMPLETE:<tier>[,<tier>]` | Last line: a tier could not be enumerated, so a conflict there cannot be ruled out. |

A missing registry **file** is a definite answer, not an incomplete one; a
registry that exists but cannot be read (permissions, a directory at the path,
a dangling symlink, an I/O or decode error) is **incomplete** — and so is one
whose parent directory cannot be searched. Absence is proven with `stat()`
(only `FileNotFoundError` counts); `exists()` / `lexists()` / `[[ -e ]]` answer
"absent" on a permission error too, so neither mode uses them. Both modes read it through
`_parse_registry_records_strict()` (CLI: `--list-registry-strict`, exit 3 on a
read failure) — the permissive `_parse_registry_records()` behind `list` and
`--list-registry` folds such a failure into "no entries", which is exactly the
false completeness these modes exist to refuse. The
tmux tier uses `discover_aitasks_sessions_checked()`, which runs the same walk
as the default discovery over `TmuxClient.run_checked` and reports
`complete=False` for any tmux failure that is not a definite "nothing there"
(no server, a vanished session, an unset variable). It targets each session as
`=<session>:` — on tmux 3.7c a bare `=<session>` is resolved as a window and
falls back to the most recent session. `AIT_PROJECT_RESOLVE_ENUM_FAIL=<tier>`
is the test seam for the incomplete branch.

**`bindings <path>` — the reverse question.** Which *declared* names point at
this root: `BINDING:<registry|env>:<name>` lines, then `BINDINGS_COMPLETE` or
`BINDINGS_INCOMPLETE:registry`. A tmux session name is incidental rather than
declared, so it is never offered. The registry enumeration's exit status is the
completeness witness.

## Consumers

**`ait projects exec <name> -- <cmd>`** — resolves `<name>`, `cd`s into
the root, then `exec`s `<cmd>`. Errors on `NOT_FOUND` / `STALE`.

**`ait create --batch --project <name> ...`** (`aitask_create.sh
--project`) — re-execs the sibling project's own `aitask_create.sh`
with `--project <name>` stripped from argv. Requires `--batch`. May be
combined with `--parent <id>` to create a child under an existing parent
inside the sibling project. In `--silent` mode, project-routed create calls
print exactly one stdout line: the absolute path to the created task file in
the sibling project.

```bash
# From inside aitasks_mobile, spawn a coordination task in aitasks:
ait create --batch --project aitasks \
    --name fix_shared_protocol --type bug --priority high \
    --desc "Bump applink wire version after mobile change X" --commit
```

**`ait note <id> --project <name>` / `ait note read <id> --project <name>`**
(`aitask_note.sh`, t1869) — sends a note to, or acknowledges notes of, a task in
the sibling project by running that project's own `aitask_note.sh` from inside
it. It resolves with `candidates` (two distinct roots → `project-ambiguous`, an
unread tier → `project-resolution-incomplete`), finds its own name with
`bindings`, and records the sender as `<project>#t<id>`. See
`aidocs/framework/task_note_mailbox.md` ("Cross-repository sends").

## Cross-repo task ID notation

When a task or plan needs to point at another project's task, use:

```
aitasks#835_3            # preferred
aitasks#t835_3           # accepted; the `t` prefix is tolerated
```

Pattern: `^([a-z0-9_-]+)#t?([0-9]+(?:_[0-9]+)?)$`

- The part before `#` is a registry key (matches `project.name` from the
  sibling's `project_config.yaml`).
- The part after `#` is a parent ID (`835`) or a parent-child pair
  (`835_3`). Tooling parses both, matching the in-project convention.

Tooling that consumes this notation is out of scope for t826_1 (the
notation is documented; parsers come in later siblings). Use it in
plans / commit messages / task descriptions so the convention spreads
ahead of the tooling.

## Cross-repo file path notation

For pointing at a file inside a registered cross-repo project, use:

```
aitasks_mobile:Sources/Login.kt
```

Pattern: `^([a-z0-9_-]+):([^:].*)$`

- The part before `:` is the registry key (same project namespace as
  the `#` task notation above).
- The part after `:` is the file path relative to the project root.

The colon separator is unambiguous because POSIX file paths cannot
contain `:` and project names cannot contain `:` either. The
`aitask_create.sh` interactive flow emits this notation when a user
picks a file from the cross-repo project via the "Add cross-repo
file reference" menu item.

Like the `#` task notation, this is authoring-only — downstream
tooling that resolves the path lives in follow-up tasks.

## Failure modes & escalation

| Resolver output | Recommended caller behavior |
|-----------------|-----------------------------|
| `RESOLVED:` | Proceed. |
| `NOT_FOUND:` | Show a `cd /path/to/<name> && ait projects add` hint. Never auto-clone (out of scope; the user picked the name explicitly and is the source of truth). |
| `STALE:` | Show the stale path; suggest running `ait projects add` from the project's current location. |

## What is NOT in scope (planned for follow-ups)

- Cross-project parent linkage (`--project X --parent Y`).
- Auto-clone from `git_remote` on `NOT_FOUND`.

## See also

- User-facing workflow guide:
  `website/content/docs/workflows/multi_project.md` — the registry,
  `ait projects`, cross-repo task creation, and notation, written for end
  users.
- User-facing workflow guide:
  `website/content/docs/workflows/cross_project_dependencies.md` — cross-repo
  dependencies (`xdeps`/`xdeprepo`), `--project` data retrieval and mutation,
  board surfacing, and paired cross-repo planning, written for end users.
