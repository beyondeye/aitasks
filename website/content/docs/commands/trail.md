---
title: "Trail"
linkTitle: "Trail"
weight: 34
description: "ait trail — which implementation trails a task is in, what is next in a trail, and whether a trail is current"
depth: [intermediate]
---

`ait trail` answers three questions about
[implementation trails]({{< relref "/docs/workflows/implementation-trails" >}}):
which trails hold a task, which of a trail's tasks are still to land, and
whether a trail still matches its tasks. It never changes a trail or a task
file; the only thing it may write is the local cache of downloaded trail
versions. To create or refresh a trail, use the
[`/aitask-trail`]({{< relref "/docs/skills/aitask-trail" >}}) skill.

## ait trail

```bash
ait trail member-of 312                          # Which trails is t312 in?
ait trail member-of 312 408_2 --format human     # The same, as a table with each trail's title
ait trail next art:trail-login-rework            # The tasks still to land, in the trail's order
ait trail drift art:trail-login-rework           # Is the trail still current?
ait trail --help                                 # Usage, then what every output line means
```

| Command | Description |
|---------|-------------|
| `member-of <id>... [--format lines\|human]` | For each task, the trails of this project that hold it. Ids may be written `312`, `t312`, `408_2` or `project#42` |
| `next <handle>` | Every task of the trail that has not landed, in the order the trail stores them, with its live status and whether it can be picked now. Also prints the trail's current title and whether the trail is still current |
| `drift <handle>` | Whether the trail still matches the tasks it was written from, and if not, why |
| `--help` | The usage, followed by the meaning of every line the three commands print |

A handle is the trail's name in the form `art:trail-<id>`; `trail-<id>` works
too. `member-of` prints the handles of the trails it finds.

Only this project's trails are searched. A task of another project, or a trail
that fails to load, makes the answer "unknown" rather than "in no trail".
`member-of --format human` shows that in its table:

```text
TASK   TRAIL                   WAVE  TITLE
t312   art:trail-login-rework  2     Login rework and session cleanup
t408   (no trail)
```

## Details

Without `--format human`, every command prints one record per line,
`PREFIX:field|field|…`, for agents and scripts. `ait trail --help` documents
every prefix and field. These rules decide how the output reads:

- `NO_TRAIL:` is the only "in no trail" answer, and it is printed only after
  every trail of the project was read. `UNKNOWN:<ref>|<reason>` means
  membership could not be established. The last line,
  `MEMBERSHIP:in=<n>|none=<n>|unknown=<n>|scan=<complete|partial|failed>|…`,
  says whether the scan was complete.
- In `next`, each task still to land is a `HIGHLIGHT:` line whose readiness
  field is `next` when the task can be picked now: nothing the trail knows
  blocks it and its status is `Ready`. A task already being worked on reads
  `in_progress`, and one waiting on another task reads `blocked`. The
  `FRESHNESS:` line is `current`, `stale` with the reasons, or `unknown` when
  the check could not run.
- Every answer exits `0`, including a single `ERROR:` line for a value that is
  not a task id or not a trail. A usage error exits `2` and prints the usage on
  stderr. A project whose configuration sets no `project.name` gets no answer
  once the command checks its configuration: it prints nothing on stdout, names
  the problem on stderr and exits `3`. `member-of` checks first; `next` and
  `drift` first fetch the trail, so a handle that cannot be fetched still
  answers with its `ERROR:` line.
