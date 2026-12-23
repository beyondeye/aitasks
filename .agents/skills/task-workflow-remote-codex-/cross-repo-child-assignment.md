# Cross-Repo Child Assignment Procedure (creation)

Creates the cross-repo parent and assigns the children of a paired cross-repo
plan to their parents — local children under the current task, cross-repo
children under a newly created counterpart parent. It is the **creation**
half of cross-repo planning; the **design** half (read-only, runs during
planning) lives in `planning-cross-repo.md`.

**This procedure runs only after the paired plan is approved.** It is
dispatched from task-workflow **Step 7 (Implement)** when `cross_repo_planned`
is `true` (set by `planning-cross-repo.md` via `planning.md` §6.1). Creation
is deliberately deferred to here because planning runs in plan mode
(read-only) — no task may be created during Step 6. This mirrors the
single-repo decomposition flow, where children are created after the plan is
approved.

The paired output is the same whichever repository drives the decomposition:
parent creation and child iteration are repo-agnostic, and the "cross-repo
parent first" rule applies on either side.

## Input context (from Step 7)

| Variable | Description |
|----------|-------------|
| `current_task_id` | The **local** parent (this task). |
| `cross_repo_name` | The cross-repo project `<name>` (from the approved plan / `xdeprepo`). |
| approved design | The paired decomposition recorded in the local parent's plan by `planning-cross-repo.md` Step 6 — the per-child `label / side / nominal parent / in-repo deps / cross-repo deps / description` table, plus the mirrored cross-repo parent title. |

## Prior-session leak check (with-context re-picks)

After approval this procedure writes **new** text — the mirrored-parent
description, each child description, and the local and foreign child plans —
and commits it (and pushes the foreign repository) before any release, so the
approved plan's leak check does not cover it. If `prior_session.state` is
`read`, run `prior-session-context.md` `## Leak check` on each artifact's
**actual text** before it is written or committed, at the points marked below.
Always run it in **this** (local) repository — the one whose session holds the
handoff — with `<current_task_id>` (the local parent), never through
`./ait projects exec`: the helper's root check refuses there, and the other
repository holds no handoff. Name foreign files by absolute path, resolved with
`./ait projects resolve <cross_repo_name>`. If a check is unavailable, follow the
procedure's **child-writes** branch: rebuild the text from re-verified facts and
set `prior_session_child_scan` for the Step 6 checkpoint (no Final
Implementation Notes entry — this split never reaches the parent's Step 8).

## Return contract

Returns `cross_repo_executed: true`, `cross_repo_name`,
`cross_repo_parent_id`, `cross_repo_parent_path`, `local_children: [(id,
path), ...]`, `cross_repo_children: [(id, path), ...]`.

---

### Step 1 — Create the cross-repo parent first

Creating B's parent first means its ID is known before any child needs it as
an `--xdeprepo`/`--parent` target. Write the parent description (heredoc per
`task-creation-batch.md`). **Prior-session leak check:** check that description
with `--stdin` first (see above). Then run:

```bash
./.aitask-scripts/aitask_create.sh --project <name> --batch \
  --name "<mirrored_title>" --priority <p> --effort <e> \
  --type <t> --labels "<labels>" --commit --silent \
  --desc-file -
```

`--silent` prints **only** the created filepath on stdout (the commit message
goes to stderr). For project-routed create calls, that filepath is absolute so
it remains usable from the caller repo. Capture that line and derive
`<B_parent_id>` from the basename: strip the leading `t`, the `.md` suffix, and the trailing `_<slug>`
(keep the numeric ID prefix; e.g. `t77_mirror_login.md` → `77`). Base
`<mirrored_title>` on the local task — typically `"<local title> (cross-repo
counterpart)"` unless the user supplied an override during the design's
confirmation step.

### Step 2 — Create and assign children one-by-one (local + cross-repo)

The **local** parent is `<current_task_id>`. Iterate the planned children in
dependency order (topological sort over the design's labels), resolving each
symbolic label dep to the real ID captured as creation proceeds. Write each
child's description (heredoc). **Prior-session leak check:** check each child
description with `--stdin` before its `aitask_create.sh … --commit` call below
(the call commits at once and, for a cross-repo child, publishes on its push).
Then:

- **If owning side is local (assign under the local parent):**
  ```bash
  ./.aitask-scripts/aitask_create.sh --parent <current_task_id> --batch \
    --name "<child_name>" --priority <p> --effort <e> \
    --type <t> --labels "<labels>" \
    --deps "<resolved_local_sibling_ids>" \
    --xdeps "<resolved_cross_repo_sibling_ids>" --xdeprepo "<name>" \
    --commit --silent --desc-file -
  ```
  - For in-repo dependencies pass `--deps "<ids>"` directly (merged with the
    automatic prior-sibling dep). Omit `--deps` when there are none.
  - When there are no cross-repo deps, **omit both** `--xdeps` and
    `--xdeprepo` (the validator enforces both-or-neither).

- **If owning side is cross-repo (assign under the cross-repo parent):**
  ```bash
  ./.aitask-scripts/aitask_create.sh --project <name> --parent <B_parent_id> --batch \
    --name "<child_name>" --priority <p> --effort <e> \
    --type <t> --labels "<labels>" \
    --xdeps "<resolved_local_sibling_ids>" --xdeprepo "<local_project_name>" \
    --commit --silent --desc-file -
  ```
  Same both-or-neither rule for `--xdeps`/`--xdeprepo`.

Capture each created child's filepath (absolute for project-routed cross-repo
children), derive its ID from the basename, and record the `label → id` mapping so later children resolve their deps. Also
write each child's **plan file**: `aiplans/p<parent>/p<parent>_<N>_<name>.md`
for local children; `aiplans/p<B_parent_id>/...` for cross-repo children
(written under `<B-root>`). Use the child plan naming + metadata header
conventions from `planning.md` (Save Plan to External File), and give each plan its
own `## Files to change` section, with paths relative to the repository that owns
the child (`planning.md` §6.1, **File list**).

**Prior-session leak check:** before both commits below, check every local plan
path and every foreign plan by its absolute path (see above). The foreign push
comes after its commit, so it is covered too.

Commit them path-scoped, naming **every** plan file you wrote — never the
`aiplans/p<parent>/` directory, which would also take whatever else sits there:

```bash
# local children
./.aitask-scripts/aitask_task_commit.sh -m "ait: Add t<parent> child implementation plans" \
    aiplans/p<parent>/p<parent>_1_<name>.md aiplans/p<parent>/p<parent>_2_<name>.md ...
# cross-repo children — the counterpart project's own helper, in its own root
./ait projects exec <cross_repo_name> -- ./.aitask-scripts/aitask_task_commit.sh \
    -m "ait: Add t<B_parent_id> child implementation plans" \
    aiplans/p<B_parent_id>/p<B_parent_id>_1_<name>.md ...
```

Parse each output per the **outcome contract** in `.agents/skills/ait-git-remote-codex-/SKILL.md`:
a `SKIPPED:unknown:` line naming a plan you wrote means it is missing from the
commit, even at exit 0.

`aitask_task_commit.sh` never pushes. The cross-repo children were pushed by
their own `--commit`, but their plans were committed after that push, so
publish the counterpart's plan commit now:

```bash
./ait projects exec <cross_repo_name> -- ./ait git push
```

A non-zero exit takes the **push-failure handling** in Step 5: show its warning
and do not retry silently. The local plans are pushed later, with this
repository's task data (Step 6).

### Step 3 — Forward-reference back-fill (rare)

If a topologically earlier child needed an `xdeps` reference to a
later-created child, back-fill after both exist:

```bash
./.aitask-scripts/aitask_update.sh --project <name> --batch <B_child_id> \
  --xdeps "<resolved_ids>" --xdeprepo <local_project_name>
```

The "cross-repo parent first" rule plus the topological sort usually avoid
this. Detect when it is needed and run the back-fill silently; abort with a
clear error on an unbreakable cycle.

### Step 4 — Demote the local parent to a parent-of-children

The local task is now a parent whose children carry the work — only the
children get implemented. Mirror the single-repo decomposition cleanup:

```bash
./.aitask-scripts/aitask_update.sh --batch <current_task_id> --status Ready --assigned-to "" --plan-approved-at ""
```

Then release `<current_task_id>`'s lock via the **Lock Release Procedure** (see
`lock-release.md`).

`--plan-approved-at ""` clears any deferred-plan marker: this task's single-task
plan has become a paired decomposition, so it no longer describes implementable
work and must not be advertised as an approved plan awaiting implementation.
(A no-op when the task never carried one.) Its single-repo twin — the
decomposition cleanup in `planning.md`'s Complexity Assessment — clears it for
the same reason; the two sites must not drift.

`aitask_ls.sh` then shows it as "Has children". Do not set it to "Blocked".

### Step 5 — Commit-ordering protocol

- Local task / child / plan commits name their paths:
  `aitask_task_commit.sh` (it routes through `./ait git` to the separate
  aitask-data branch in non-legacy mode) — never a pathspec-less commit, which
  takes whatever a concurrent session has staged.
- Cross-repo commits and pushes happen inside the cross-repo project's own
  `./ait git`, driven by `aitask_create.sh --project ... --commit` and
  `aitask_update.sh --project ... --commit`.
- **Push-failure handling:** if a cross-repo `--commit` lands locally but its
  internal `./ait git push` fails, surface a clear warning and do **not**
  retry silently:

  > `WARN: cross-repo commits landed in <B-root> but push failed — run \`cd <B-root> && ./ait git push\` to publish.`

### Step 6 — Return contract and child checkpoint

Return the contract: `cross_repo_executed: true`, `cross_repo_name`,
`cross_repo_parent_id`, `cross_repo_parent_path`, `local_children`,
`cross_repo_children`.

Then present the cross-repo child checkpoint (mirrors the single-repo child
checkpoint) via `AskUserQuestion`:
- Question: "Created the cross-repo parent in `<name>` plus N children across
  both repos. How would you like to proceed?" When `prior_session_child_scan`
  is set, add the line "Prior session: leak check unavailable
  (`<prior_session_child_scan>`) for the child writes — digest-derived text
  rebuilt from re-verified facts" to the question text and to the "Stop here"
  display.
- Header: "Children"
- Options:
  - "Start first child" (description: "Continue to pick and implement the first child task")
  - "Stop here" (description: "All paired tasks + plans are written — pick children later in fresh contexts")
- **"Start first child":** if `prior_session` is set and not `released`, first
  run `prior-session-context.md` `## Release` with `<current_task_id>` (the
  local parent) — the restarted pick works on the child's id and cannot release
  this handoff. Then restart with `/aitask-pick <current_task_id>_1`.
- **"Stop here":** execute the **Task-Data Push Procedure** (see
  `task-data-push.md`) — the local children and plans are otherwise still
  local. It pushes this repository only: the cross-repo project's task commits were
  pushed by its own `--commit` (Step 5), and its plan commit by the push after
  it (Step 2). Then collect the **Satisfaction
  Feedback Procedure** (see `satisfaction-feedback.md`) with `skill_name` from
  context, then show the **Stopped** banner (see `workflow-end.md`) with
  `outcome=split`, reason "decomposed into paired children across `<name>` and
  this repo", next "`/aitask-pick <current_task_id>_1`" (prefixed as
  `task-data-push.md` defines when `task_data_pushed` is `no`), and END the
  workflow.

In both cases the workflow does **not** continue to the normal Step 8 code
review — the "work" was paired task creation, already committed in Steps 1-5.
