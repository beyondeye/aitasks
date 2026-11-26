---
title: "Cross-Project Dependencies"
linkTitle: "Cross-Project Deps"
weight: 49
description: "Block, read, update, and plan tasks across linked aitasks projects with cross-repo dependencies and the --project flag"
depth: [intermediate]
---

Once your projects know each other by name, a task in one project can wait on work in another, you can read and update the other project's tasks from where you are, follow the links on the board and in implementation trails, and plan one change across two repos. The projects' names must resolve first, usually by registering them as [Multi-Project]({{< relref "/docs/workflows/multi_project" >}}) describes; the `backend#42` task notation and the `backend:path` file notation come from there too. What a cross-repo reference is, and why it names a project instead of a path, is on the [Cross-repo references]({{< relref "/docs/concepts/cross-repo-references" >}}) concept page.

## Block a task on another project's work

1. Name the other project and the tasks to wait on in your task's frontmatter:

   ```yaml
   xdeprepo: backend        # the linked project, by its name
   xdeps: [42, 16_2]        # task IDs in backend, in backend's own numbering
   ```

   A task names one linked project. Set the fields when you create the task, with `ait create --batch --xdeprepo backend --xdeps 42,16_2`, or later with `ait update --batch <id> --xdeprepo backend --xdeps 42,16_2`. Both refuse a project name that does not resolve on this machine, or that resolves to a stale path (see [How a name resolves to a path]({{< relref "/docs/workflows/multi_project" >}}#how-a-name-resolves-to-a-path)), and an ID that does not exist in that project. `ait create` refuses `--xdeps` without `--xdeprepo`. `ait update` accepts `--xdeps` alone when the task already has an `xdeprepo`, and checks the IDs in that project.
2. Check the block with `ait ls -v`. The task stays in the list, after the unblocked tasks, and its status names the first linked task it still waits on, such as `backend#42`. The exact status text is in the [Task Management reference]({{< relref "/docs/commands/task-management" >}}#details).

3. Finish the linked tasks in `backend`. Your task unblocks once every one of them is `Done`; any other status, `Implementing` and `Postponed` included, keeps it blocked.

The task list of `/aitask-pick` comes from the same listing, so the task appears there as blocked, after the unblocked tasks. Picking it by number with `/aitask-pick <id>` does not check the block, so make sure the linked tasks are done first.

You can set `xdeprepo` without `xdeps`. The task then records that it coordinates with `backend` without waiting on any task yet, and it is opted into [paired planning](#planning-paired-work-across-two-repos).

If `backend` does not resolve on this machine, or resolves to a stale path, the dependency cannot be checked, and the task stays blocked: not knowing whether the work is done counts as not done. A linked task that does not exist in `backend` blocks it the same way, and the listing marks the entry as unreachable. Register the project from its checkout with `ait projects add`, or repoint it with `ait projects update` (see [How a name resolves to a path]({{< relref "/docs/workflows/multi_project" >}}#how-a-name-resolves-to-a-path)).

## Seeing cross-repo references on the board

In `ait board`, a card with cross-repo dependencies has its own `↗` line with each linked task's live status, such as `↗ backend#42 [Implementing]`, and shows `🌐 blocked (cross-repo)` while any of them is not done. Press `#` on the card to read the linked task in a read-only popup. It also offers each `backend#42` reference written in the task's description, and when there are several, a list to pick from comes first. The popup takes no lock and starts no pick. Every form the `↗` line can take is in the board reference, under [Task Card Anatomy]({{< relref "/docs/tuis/board/reference" >}}#task-card-anatomy).

## Cross-repo dependencies in implementation trails

An [implementation trail]({{< relref "/docs/workflows/implementation-trails" >}}) can hold members that wait on another project's work, and members that live in another project. Both show in the board's By-Trail view (`z`) and in [`ait trails`]({{< relref "/docs/tuis/trails" >}}). A trail card of a waiting member carries the same `↗` line as a board card. A member from another project shows as a read-only ghost card with its status read live from that project, and it is struck through once that project reports it `Done`.

An `xdeps` entry added on disk reads as not checked until the next check; press `d` to run one. Every state an entry can show, and when the checks run, is in [Cross-repo entries]({{< relref "/docs/tuis/trails/reference" >}}#cross-repo-entries) in the trails reference.

## Jumping to a linked trail in another project

When two projects coordinate, each usually keeps its own trail for its side of the work. Two trails are linked when a member of one depends on, or is, a member of the other. To open the other project's trail:

1. With a loaded trail on screen, in the board's By-Trail view or in `ait trails`, press `L`. The search runs in the background over the registered projects and the projects the trail's members name.
2. In the **Linked trails** dialog, move to a trail and press `Enter`, or press `Esc` to cancel. Each row names the project, the trail's [handle]({{< relref "/docs/skills/aitask-trail" >}}#storage) and its name, and the lines under it say why the trail is linked. When a project could not be searched completely, the dialog says the list may be incomplete and names the problems.
3. If a dialog appears before the switch, read it and choose **Switch** or **Stay here**. It appears when the other project runs an older aitasks (run `ait upgrade` there), or when its tmux session had to be started under another name.

The trail opens in the other project's own `ait trails`, in that project's tmux session, and your terminal switches there. A trail stays owned by its own project, so a trail from another project never shows inside this one.

Outside the aitasks tmux server nothing is started or switched. The notice gives the command to run instead:

```bash
ait projects exec backend -- ./ait trails --trail art:trail-wire-protocol
```

The link rules, every line the dialog can show and every notice of the jump are in [Linked trails and the jump]({{< relref "/docs/tuis/trails/reference" >}}#linked-trails-and-the-jump).

## Reading another project's tasks and files

Read-side commands take `--project <name>`. The name is resolved each time (see [How a name resolves to a path]({{< relref "/docs/workflows/multi_project" >}}#how-a-name-resolves-to-a-path)), so the same command works on any machine where `backend` resolves, wherever its checkout lives.

List another project's tasks:

```bash
ait ls --project backend
```

Trace the task and plan history behind a file in another project with `--project <name>:<path>`, and repeat it to cover several projects in one report. `--max-plans` sets how many plans to show per file and is required:

```bash
./.aitask-scripts/aitask_explain_context.sh --max-plans 3 --project backend:src/protocol.rs
```

## Updating a task in another project

`ait update --batch --project <name>` makes an administrative edit to a task in a linked project, such as setting the other side of a cross-repo dependency, changing its priority or moving its card:

```bash
# From frontend: point backend's task 42 at frontend's task 7
ait update --batch --project backend 42 --priority high --xdeps 7 --xdeprepo frontend
```

The `--xdeps` IDs are checked in `frontend`, so `frontend` must resolve on this machine too.

Starting or finishing work goes through that project's own `/aitask-pick`, and folding and renaming are done from that project too, so all of them are refused from here. An update to a task that is locked from another host or by another user is refused too; pick the task there to release the lock, or wait. The fields you can set and every refusal are listed in [Updating a task in another project]({{< relref "/docs/commands/task-management" >}}#updating-a-task-in-another-project).

## Declaring cross-repo links when creating a task

The interactive `ait create` (run with no flags) asks for a cross-repo project after the dependency question. It offers only registered projects that resolve. Choosing one writes `xdeprepo: <name>` to the new task and adds two entries to the reference menu while you write the description:

- **Add cross-repo archived task reference (from backend)**: pick one of the project's archived tasks and append a `backend#42` reference.
- **Add cross-repo file reference (from backend)**: pick one of the project's files and append a `backend:src/Login.kt` reference.

The interactive flow sets only `xdeprepo`. To add blocking `xdeps` when you create the task, use batch mode, which checks the IDs against the linked project:

```bash
ait create --batch \
    --name wire_new_protocol --type feature --priority high \
    --desc "Adopt the bumped wire protocol" \
    --xdeps 42,16_2 --xdeprepo backend --commit
```

The options are described under [Cross-repo options]({{< relref "/docs/commands/task-management" >}}#cross-repo-options), and the `backend#42` and `backend:path` forms under [Referring to cross-project tasks and files]({{< relref "/docs/workflows/multi_project" >}}#referring-to-cross-project-tasks-and-files).

## Planning paired work across two repos

A change that spans two repos is planned as two parents, one in each repo, joined by cross-repo dependencies. No parent has children in both repos, so each project's task hierarchy stays complete on its own.

1. Give the task an `xdeprepo`, with or without `xdeps`. Register this project as well (`ait projects add` here), so that the other repo's children can depend back on it.
2. Pick the task with `/aitask-pick`. During planning, it asks whether to plan the task as paired cross-repo work. Answering no plans it in this repo only and keeps `xdeprepo`.
3. The planning reads both repos and designs one set of children, each assigned to the repo it belongs to. Approve the plan as usual; nothing is created before you approve it.
4. After approval, the workflow creates a counterpart parent in the other repo, then the children one by one in dependency order, so each child's cross-repo dependencies point at tasks that already exist. Your task becomes this repo's parent. Each repo commits its own tasks and plans. If the push in the other repo fails, you are warned, and you run `./ait git push` there yourself.
5. Choose **Start first child**, or **Stop here** to pick the children later.

Assessing the complexity, splitting into children and writing each child's plan work as in [Parallel Planning]({{< relref "/docs/workflows/parallel-planning" >}}).

## See also

- [Cross-repo references]({{< relref "/docs/concepts/cross-repo-references" >}}): what a cross-repo reference is, and why it names a project instead of a path.
- [Multi-Project]({{< relref "/docs/workflows/multi_project" >}}): registering projects, `ait projects`, creating a task in a linked project, and the reference notation.
- [Task Management]({{< relref "/docs/commands/task-management" >}}): the `--project`, `--xdeps` and `--xdeprepo` options of `ait create`, `ait ls` and `ait update`.
- [Parallel Planning]({{< relref "/docs/workflows/parallel-planning" >}}): splitting a complex task into children, which paired planning does in two repos.
- [Implementation Trails]({{< relref "/docs/workflows/implementation-trails" >}}): creating, reading and refreshing trails.
- [Trails reference]({{< relref "/docs/tuis/trails/reference" >}}): the cross-repo entry states, the linked-trail search and the jump.
