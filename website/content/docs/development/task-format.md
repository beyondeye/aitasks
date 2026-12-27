---
title: "Task File Format"
linkTitle: "Task Format"
weight: 10
description: "YAML frontmatter schema and conventions for task files"
depth: [advanced]
---

## File Structure

Tasks are markdown files with YAML frontmatter in the `aitasks/` directory. Task files use the naming convention `t<number>_<name>.md`. Executed task files are stored in `aitasks/archived/` and their associated plan files in `aiplans/archived/`.

The number in the filename is the task's identity, so the convention is load-bearing rather than cosmetic: it is how a listing row, a board card, a lock, an archive entry and a dependency reference all resolve back to the file. `ait create` always assigns one. A file written into `aitasks/` by hand can end up without it, and such a file is unaddressable: [`ait ls`]({{< relref "/docs/commands/task-management" >}}#ait-ls) skips it and warns rather than listing a row nothing can act on, and a name further from the convention is not listed at all. Either way the file is invisible to the tooling, so the fix is to rename it to the convention.

```yaml
---
priority: high
effort: medium
depends: []
issue_type: feature  # See aitasks/metadata/task_types.txt for valid types
status: Ready
labels: [ui, backend]
created_at: 2026-01-15 10:00
updated_at: 2026-01-15 10:00
---

## Task description here

Detailed description of what needs to be done.
```

### Frontmatter Fields

| Field | Values | Description |
|-------|--------|-------------|
| `priority` | `high`, `medium-high`, `medium`, `medium-low`, `low` | Task priority for sorting |
| `priority_changed_at` | `<UTC milliseconds>-<8 hex digits>` | When the priority, its reasons, its explanation or its verification date last changed. The board and `ait update` write it on every such change, and [sync]({{< relref "/docs/commands/sync" >}}#merge-rules) uses it to find the latest change when two machines changed the same priority. There is no flag for it; never set it by hand |
| `priority_reasons` | `edge_case`, `blocks_in_flight`, `correctness_risk`, `cleanup`, `user_facing`, `enables_planned`, `current_focus`, `out_of_focus` | A list of one or more reasons for the current priority. `current_focus` and `out_of_focus` say whether the task belongs to what you are working on now. Set with `ait update --priority-reasons` |
| `priority_explanation` | one line of text, at most 500 characters (an emoji counts as two) | The reasons in plain words. Set with `ait update --priority-explanation` |
| `priority_verified_at` | `YYYY-MM-DD HH:MM` | When you last confirmed the current priority. Set by the board when you save a changed priority, by [`/aitask-priority`]({{< relref "/docs/skills/aitask-priority" >}}) when you accept or choose a priority there, and by `ait update --priority-verified-at`. Any other change `ait update` makes to the priority, its reasons or its explanation removes it; an edit in a text editor leaves it in place. Absent ⇒ nobody confirmed this priority |
| `effort` | `low`, `medium`, `high` | Estimated implementation effort |
| `depends` | `[1, 4]` | List of task numbers this depends on |
| `xdeprepo` | project name | The one linked project this task coordinates with, as a logical name from the registry. Set with `ait create --xdeprepo` / `ait update --xdeprepo`. Setting it alone declares an intent to coordinate without blocking, and is what opts the task into paired cross-repo planning. See [Cross-repo references]({{< relref "/docs/concepts/cross-repo-references" >}}) for what a cross-repo reference is and [Cross-project dependencies]({{< relref "/docs/workflows/cross_project_dependencies" >}}) for the workflow |
| `xdeps` | `[42, 16_2]` | Blocking dependencies on tasks **in `xdeprepo`**, written the way that project numbers them locally. Set with `--xdeps` on either command. Requires `xdeprepo` — `xdeps` alone is rejected at create and update time, because task IDs are meaningless without a project to resolve them against |
| `issue_type` | `bug`, `chore`, `documentation`, `enhancement`, `feature`, `manual_verification`, `performance`, `refactor`, `style`, `test` | Type of work (from `task_types.txt`) |
| `status` | `Ready`, `Editing`, `Implementing`, `Postponed`, `Done`, `Folded` | Current status |
| `labels` | `[ui, backend]` | Categorization labels |
| `created_at` | `YYYY-MM-DD HH:MM` | Creation timestamp |
| `updated_at` | `YYYY-MM-DD HH:MM` | Last modification timestamp |
| `completed_at` | `YYYY-MM-DD HH:MM` | Completion timestamp (set on archival) |
| `archived_reason` | `superseded`, `obsolete` | Why the task was archived for a reason other than completion. Written only by `./.aitask-scripts/aitask_archive.sh --superseded` or `--obsolete` (the latter from `ait obsolete review`, after an explicit confirmation), on the task the flag names; a parent that is auto-archived with its last child takes the reason only when none of its children was completed; absent ⇒ archived as completed. Distinct from folding — a folded task is **merged** into its primary (see [Folded tasks]({{< relref "/docs/concepts/folded-tasks" >}})), not superseded |
| `archival_id` | `arc_` + 16 lowercase hex digits | The identity of one archival. Written by `./.aitask-scripts/aitask_archive.sh` in the archive commit, on every task file it archives; any later rewrite of the task through `ait update` drops it. A task-workflow run records its end (the `workflow_done` gate run) against this value, and the monitors show an archived task as `DONE` only when that record matches the current `archival_id`; otherwise it reads `ARCH`. Never hand-written. When a merge finds it changed on both sides, or has no common version to compare two different values against, the merged task keeps neither |
| `assigned_to` | email address | Developer working on the task |
| `issue` | URL | Linked GitHub/GitLab/Bitbucket issue |
| `children_to_implement` | `[t10_1, t10_2]` | Remaining child tasks (parent tasks only) |
| `boardcol` | column ID | Board UI column placement |
| `boardidx` | integer | Board UI sort index within column |
| `boardgroup` | slug (`[a-z0-9_]+`), or `""` | Board UI group membership within a column. Set with `ait update --boardgroup` (update-only — there is no creation flag). An invalid slug is **rejected, not coerced**, because the slug *is* the group's identity. `""` is an explicit "ungrouped" tombstone, distinct from the field being absent. See [Board groups]({{< relref "/docs/tuis/board/how-to" >}}#how-to-group-tasks-in-a-column). |
| `folded_tasks` | `[138, 129_5]` | Task IDs folded into this task by `/aitask-explore` or `/aitask-fold` (deleted on archival) |
| `folded_into` | task number | Task this was folded into (set by `/aitask-fold` or `/aitask-explore`) |
| `anchor` | task id (`130`, `130_2`) | Topic-group key pointing at a subject's **root** task, so loosely-related and follow-up tasks cluster together. Absent ⇒ the task is its own root. See [Topic anchoring]({{< relref "/docs/concepts/topic-anchoring" >}}). |
| `followup_kind` | `manual_verification`, `risk_mitigation`, `upstream_defect`, `verification_failure`, `carry_over`, `qa_test_gap`, `review_finding`, `docs_gap` | Marks the task as an **auto-spawned follow-up** and records which seam spawned it. Absent ⇒ genuine new work. Orthogonal to `issue_type`, which stays the task's real type (an upstream defect is still a `bug`). Clearing it removes the key — there is no empty-value form. `manual_verification` additionally requires `issue_type: manual_verification`. |
| `file_references` | `[path, path:N, path:N-M, path:N-M^N-M]` | Structured pointers to source files / line ranges. 1-indexed, inclusive; `^` joins several ranges on one path (`lib/login.py:10-20^30-40`). Exact-string dedup, so `foo.py:10-20` and `foo.py:10-20^30-40` are two entries; entries keep the order they were added in. Each path is relative to the project root. Values given to `--file-ref` are validated as described after the table. Pending tasks that name a path are listed by [`aitask_find_by_file.sh`](#finding-tasks-by-file-reference). A YAML flow list: an entry YAML would misread — one holding a comma, bracket, `#` or space, or a word such as `on` or `null` — is written double-quoted (`["a,b.py"]`), and only string entries are read as paths. See [Creating Tasks from Code]({{< relref "/docs/workflows/create-tasks-from-code" >}}) |
| `artifacts` | list of mappings | **Nested.** Versioned, handle-addressed artifacts attached to the task. Each entry carries `handle` (`art:<id>`), `kind`, and an optional `name` — nothing else: the current version, the version history and the backend live in the artifact manifest, so a new version never rewrites the task file. Written by `ait artifact create` / `rm`, never by hand — and because those commands commit the whole task file, they refuse to run while it has uncommitted changes, so commit or revert your edits first. `create` also refuses an archived task, because a new artifact must attach to an active one. `ls` keeps working on any archived owner, and `rm` on one whose file is still under `aitasks/archived/` (not one packed into a numbered archive). See the [nested-field example](#nested-fields-artifacts-and-attachments) |
| `attachments` | list of mappings | **Nested.** Content-addressed file attachments. Each entry carries `hash`, `name`, `mime`, `size`, `added_at` and `backend`. Written by `ait attach add` / `rm`, never by hand — and because those commands commit the whole task file, they refuse to run while it has uncommitted changes, so commit or revert your edits first. `add` also refuses an archived task, because a new attachment must go on an active one. `ls` keeps working on any archived task, and `rm` on one whose file is still under `aitasks/archived/` (not one packed into a numbered archive). See the [nested-field example](#nested-fields-artifacts-and-attachments) and [Attachments]({{< relref "/docs/concepts/attachments" >}}) |
| `verifies` | `[t10_1, t10_2]` | Task IDs this task verifies (used by `manual_verification` sibling tasks that gate release on human-checked behavior) |
| `verification_baseline` | `<sha> @ YYYY-MM-DD HH:MM` | The commit a `manual_verification` checklist is known to match. Set with `ait update --verification-baseline` (update-only). Together with a curated `file_references` list it enables the advisory staleness pre-check, which warns when a named file changed since this commit; absent ⇒ the check silently skips. Inherited (not reset) by a deferred-item carry-over task |
| `plan_approved_at` | `YYYY-MM-DD HH:MM` | Marks a task whose plan was approved and whose implementation was **deliberately deferred** (the "Approve and stop here" checkpoint option), so it is distinguishable from a never-planned task. Written and cleared by the workflow only — it is cleared when implementation starts, on a replan or abort, when the task is decomposed into children, and when a remote-drift stop demands re-verification; absent ⇒ no such plan. Shown by `ait ls -v` as `Plan: approved <ts>` and listable with `ait ls --plan-approved`. A display and prompting signal only: it never changes how the workflow routes, and the post-plan remote drift check runs regardless |
| `premise_baseline` | `<sha> @ YYYY-MM-DD HH:MM` | The commit at which the task's premise was last known valid. Recorded automatically when a task is created, or a draft finalized, with `file_references` or `verifies` (the commit the task was created at), and inherited (not reset) by a deferred-item carry-over task. Set or cleared with `ait update --premise-baseline`: the value must be a full commit id that exists in the repository (a bare id is stamped with the current time), and symbolic revisions such as `HEAD` are rejected; `""` clears it. Read by the advisory [premise staleness check]({{< relref "/docs/workflows/premise-staleness" >}}), which reports whether the files in the task's scope changed since this commit; absent ⇒ the check skips the task |
| `integration_branch` | `aitask/t130_x` | The branch a parent task's children integrate into. Parent tasks only, never together with `xdeprepo`, and present together with `integration_base` and `integration_target` or not at all. A git branch name |
| `integration_base` | `main` | The branch the integration branch is cut from. Same rules as `integration_branch` |
| `integration_target` | `main` | The branch the integration branch lands on. Same rules as `integration_branch` |
| `integration_landing` | `intent <sha> @ YYYY-MM-DD HH:MM on <branch> into <target>` | Reserved for the framework: never set it by hand. Records that the integration branch is about to land (`intent`) or has landed (`landed`), with the full commit id and the branch and target the record was made for, which must match `integration_branch` and `integration_target` |
| `risk_code_health` | `high`, `medium`, `low` | Code-health risk (stability, quality, maintainability, blast-radius) assigned by the [risk-evaluation planning step]({{< relref "/docs/workflows/risk-evaluation" >}}); display-only, omitted unless evaluated |
| `risk_goal_achievement` | `high`, `medium`, `low` | Goal-achievement risk (whether the plan will deliver the requested goals) assigned by the [risk-evaluation planning step]({{< relref "/docs/workflows/risk-evaluation" >}}); display-only |
| `risk_mitigation_tasks` | `[884_4, 890]` | Task IDs created to mitigate risks identified during planning (dropped on fold) |
| `implemented_with` | `<agent>/<model>` | Agent and model that implemented the task (e.g., `claudecode/opus4_7_1m`). See [Agent attribution]({{< relref "/docs/concepts/agent-attribution" >}}) |
| `pull_request` | URL | Linked pull request URL (mirrors `issue`) |
| `contributor` | name | External contributor credited on the commit (used by PR-import flow) |
| `contributor_email` | email | Email for the contributor's `Co-Authored-By` trailer |
| `gates` | `[risk_evaluated, tests_pass]` | Declared gate set — the task's gating **intent**. Registered gates live in `aitasks/metadata/gates.yaml`. An explicit `[]` is an opt-out (never backfilled from a profile). See [Gates]({{< relref "/docs/concepts/gates" >}}) |
| `also_blocks_dependents` | `[merge_approved]` | Extra gates that must pass before this task's dependents unblock, beyond the registry's `blocks_dependents` defaults. Set with `--also-blocks-dependents` on both `ait create` and `ait update` |
| `active_gates` | `[risk_evaluated]` | **Framework-derived — never hand-edit.** The profile-filtered *enforced* gate set, materialized at pick/claim time (`resolve(gates, profile default_gates) ∩ profile rendered set`). May be `[]` (fully filtered). Written atomically with the three fields below |
| `active_gates_filtered` | `[docs_updated]` | **Framework-derived.** Gates the profile ceiling removed (declared but not enforced) |
| `active_gates_profile` | profile name | **Framework-derived.** Provenance stamp: the execution profile that produced the active set |
| `active_gates_digest` | `<g>.<p>.<o>` | **Framework-derived.** Three-part integrity digest over the resolve inputs and stored outputs; on mismatch (e.g. a later `gates:` edit) enforcement falls back to the raw `gates:` field until the next pick re-materializes |

`--file-ref` (on `ait create` and `ait update`) and `--remove-file-ref` (on `ait update`) check each
`file_references` value against
`^[^:]+(:[0-9]+(-[0-9]+)?(\^[0-9]+(-[0-9]+)?)*)?$`, and refuse control
characters and bytes that are not UTF-8. An invalid value stops the command
before anything is written.

### Nested fields: `artifacts` and `attachments`

Every other field above is a flat scalar or a flat list. These two are lists of
mappings, and they are the only place the header nests:

```yaml
artifacts:
  - handle: art:trail-shadow-review-loop
    kind: implementation_trail
    name: "Shadow review-loop automation: landing order"
attachments:
  - hash: sha256:1f8b034f74a1…
    name: crash-log.txt
    mime: text/plain
    size: 4821
    added_at: 2026-08-14 09:12
    backend: local
```

Neither is hand-edited. `artifacts` entries are written by
[`ait artifact`]({{< relref "/docs/commands/artifact" >}}), which commits the
blob, the artifact's manifest and the task file as one commit, and
`attachments` entries by [`ait attach`]({{< relref "/docs/commands/attach" >}}),
which commits them as described under
[Where attachment blobs live](#where-attachment-blobs-live). Editing the block
by hand desynchronises it from the store.

For what an attachment is and why it is identified by its hash, see
[Attachments]({{< relref "/docs/concepts/attachments" >}}).

#### `attachments:` entry fields

A task never refers to an attachment by path or URL. It refers to it by
`hash`, whose `sha256:` prefix names the digest algorithm. Each entry's fields
belong either to this task or to the blob, the stored copy of the bytes that
every task attaching the same bytes shares:

- `hash` (blob): `sha256:<64 hex digits>`; the identity.
- `name` (this task): display label; defaults to the file's basename, unique per task.
- `added_at` (this task): when it was attached (`YYYY-MM-DD HH:MM`).
- `mime` (blob): detected content type.
- `size` (blob): size in bytes.
- `backend` (blob): where the stored copy lives.

Because the name lives in the task file and not with the blob, two tasks that
attach the same bytes can each give them their own name.

#### Where attachment blobs live

In branch mode (task data on its own branch, checked out in `.aitask-data/`),
blobs and their ledger files live in the task data worktree, beside `aitasks/`
and `aiplans/`, sharded by the first two hex digits of the hash:

```text
.aitask-data/
  attachments/
    blobs/<first 2 hex>/<remaining 62 hex>        the file's bytes
    meta/<first 2 hex>/<remaining 62 hex>.json    reference ledger for that blob
    .attach.lock                                  serializes every change
```

In legacy mode the same `attachments/` tree sits at the repository root.

A blob's storage path and its cache key are both derived from its hash, so no
lookup table maps names to files. A blob's ledger file lists the tasks that
reference it (`refs`); when the last reference is removed, it records the time
the blob became orphaned. How each command and task operation changes
`refs`, and when `ait attach gc` deletes a blob, is on the
[`ait attach`]({{< relref "/docs/commands/attach" >}}#references-over-a-tasks-life) page.

`ait attach add` writes the blob, the blob's ledger file and the task file, and
commits all three together as one `ait:` commit, so they cannot drift apart.
`ait attach rm` commits the ledger file and the task file the same way. Only one
`ait attach add` or `rm` runs at a time in a repository; one started meanwhile
waits up to 30 seconds, then stops with an error asking you to retry.

`local`, this layout committed with the task data, is the only backend
`ait attach add` accepts, and `ait attach move` is not implemented. Each machine also keeps a cache under
`~/.cache/ait/artifacts/<hash>`, or under `$XDG_CACHE_HOME/ait/artifacts/<hash>`
when `XDG_CACHE_HOME` is set; for the local backend a cache entry is a link to
the stored blob.

### Fields the workflow writes for you

Some rows above are marked **Framework-derived** or "written by the workflow
only" — `active_gates` and its three companions, `risk_code_health`,
`risk_goal_achievement`, `risk_mitigation_tasks`, and `plan_approved_at`. The
`ait update` flags that write them exist but are deliberately **not documented**:
they are internal surfaces the workflow calls at defined points, and setting one
by hand produces a value the next pick recomputes or clears. Where a field *is*
meant to be set by a person, the flag is named in its own row — see
`verification_baseline`, `premise_baseline` and `boardgroup`.

## Finding tasks by file reference

`aitask_find_by_file.sh` lists the pending tasks whose `file_references` name a
given file. `ait` has no command for it, so call the script directly:

```bash
./.aitask-scripts/aitask_find_by_file.sh [--project <name>] <path>
```

It prints one `TASK:<task_id>:<task_file>` line per matching task, for example
`TASK:42:aitasks/t42_fix_login.md` or
`TASK:16_2:aitasks/t16/t16_2_cleanup.md`, and prints nothing when no task
matches. It reads parent tasks in `aitasks/` and child tasks one directory
below, and returns only tasks whose status is `Ready` or `Editing`: archived
tasks and tasks in any other status are never listed.

Matching compares the path part of each entry only. The line range and any
`^` ranges are stripped from the entry, so `lib/auth.py`, `lib/auth.py:42` and
`lib/auth.py:10-20^30-40` all match `lib/auth.py`. Pass `<path>` without a
range, because it is compared as written. A task whose `file_references` holds
something other than path strings is matched on its readable entries, with a
warning on stderr.

`--project <name>` runs the same search inside a linked project, resolved
through the [project registry]({{< relref "/docs/workflows/multi_project" >}}#the-project-registry);
it must come before `<path>`.

The exit status is 0 on success, including when nothing matches, and 1 for a
missing or invalid argument. It is 2 when the `file_references` fields could
not be read, for example because no Python with PyYAML is available.

`ait create` runs this search to find the tasks that
[`--auto-merge`]({{< relref "/docs/commands/task-management" >}}#folding-tasks-that-reference-the-same-files)
can fold into a new task.

---

## Topic Anchoring

The optional `anchor` field groups related tasks around a topic root without
making them children of that root (what a topic is for:
[Topic anchoring]({{< relref "/docs/concepts/topic-anchoring" >}})). A root task
omits the field; its own task id is its topic key. A related task stores the
root id in bare form:

```yaml
---
priority: medium
effort: low
status: Ready
anchor: 130
---
```

Task ids are normalized when they are written: `--anchor t130` and
`--anchor 130` both store `anchor: 130`, and child ids use the same bare form,
such as `130_2`. The target must exist, and a completed or archived task is a
valid root, so a long-running topic keeps collecting follow-ups after its
original root has been archived.

Anchors are written by `aitask_create.sh --anchor <id>` or derived with
`--followup-of <source_id>`; the flag rules are under
[`ait create`]({{< relref "/docs/commands/task-management" >}}#ait-create):

```bash
./.aitask-scripts/aitask_create.sh --batch --commit \
  --name polish_search_errors \
  --type enhancement \
  --anchor 130 \
  --desc "Improve the search error messages discovered while working on t130."
```

```bash
./.aitask-scripts/aitask_create.sh --batch --commit \
  --name add_search_latency_metrics \
  --type enhancement \
  --followup-of 130_2 \
  --desc "Track latency for the search path touched by t130_2."
```

A child created in batch mode with `--parent P` inherits `anchor = P.anchor`
when the parent has one; otherwise it inherits `anchor = P`. So a topic can
include a parent, its child tasks and loose follow-ups in one board lane.

A child can still have no `anchor:` line. Interactive `ait create` (without
`--batch`) writes no anchor for any task, child or not, and
`ait update --anchor ""` clears a child's anchor like any other task's. The
board's By-Topic view places such a child in its parent's topic: the parent's
`anchor` when the parent has one, else the parent's id. Clearing the field
therefore makes a standalone task its own root again, while an anchorless child
stays in its parent's topic.

Use `aitask_update.sh --batch <id> --anchor <root>` to move a task to a topic,
or `--anchor ""` to clear the field.

## Status Workflow

```
Ready → Editing → Implementing → Done → Archived
                              ↘ Folded (merged into another task)
```

- **Ready** — Task is defined and available for implementation
- **Editing** — Task is being refined (description, requirements)
- **Implementing** — Active development in progress (assigned to someone)
- **Postponed** — Deferred for later
- **Folded** — Task was merged into another task via `/aitask-fold` or `/aitask-explore`; deleted on archival of the primary task
- **Done** — Finished. Archiving sets this status in the same step that moves the task file, so archived tasks keep it
- **Archived** — Task and plan files moved to `archived/` directories

The workflow makes these transitions when it picks, archives or aborts a task; the logic is in [`aitask_pick_own.sh`](https://github.com/beyondeye/aitasks/blob/main/.aitask-scripts/aitask_pick_own.sh), [`aitask_archive.sh`](https://github.com/beyondeye/aitasks/blob/main/.aitask-scripts/aitask_archive.sh) and the [task abort procedure](https://github.com/beyondeye/aitasks/blob/main/.claude/skills/task-workflow/task-abort.md).

---

## Parent-Child Hierarchies

Tasks support parent-child hierarchies for breaking complex work into subtasks:

- **Parent tasks** live in `aitasks/` (e.g., `aitasks/t10_implement_auth.md`)
- **Child tasks** live in `aitasks/t<parent>/` (e.g., `aitasks/t10/t10_1_add_login.md`)
- **Child plans** live in `aiplans/p<parent>/` (e.g., `aiplans/p10/p10_1_add_login.md`)

Parent tasks track remaining children via the `children_to_implement` frontmatter field. When all children are complete, the parent is automatically archived. The parent counts as completed work when any of its children was completed; it gets a superseded or obsolete `archived_reason` (see [Frontmatter Fields](#frontmatter-fields)) only when none was.

Child task IDs use the format `t<parent>_<child>_<name>.md` where both parent and child identifiers are numbers only. Do not insert tasks "in-between" (e.g., no `t10_1b`). If you discover a missing step, add it as the next available number and adjust dependencies.

---

## Plan Files

A task's plan is a markdown file in `aiplans/`, named after its task with `p`
in place of `t`: the plan for `aitasks/t130_add_login.md` is
`aiplans/p130_add_login.md`, and child plans live in `aiplans/p<parent>/` as
described above. The agent writes the plan while it plans the task, and you
approve it before any code changes. Each plan opens with a header:

```markdown
---
Task: t16_2_add_login.md
Parent Task: aitasks/t16_implement_auth.md
Sibling Tasks: aitasks/t16/t16_1_*.md, aitasks/t16/t16_3_*.md
Archived Sibling Plans: aiplans/archived/p16/p16_*_*.md
Worktree: aiwork/t16_2_add_login
Branch: aitask/t16_2_add_login
Base branch: main
Output branch: main
---
```

| Field | Meaning |
|-------|---------|
| `Task` | The task file the plan implements |
| `Parent Task`, `Sibling Tasks`, `Archived Sibling Plans` | Child plans only: where the parent, the other children and the finished children's plans are |
| `Worktree` | The separate checkout the task works in, when it has one; omitted otherwise |
| `Branch` | The branch the work is committed on; omitted when that is the primary branch |
| `Base branch` | The branch the task branch is cut from |
| `Output branch` | The branch the work is merged into when the task is done |

A task worked on the current branch, with no worktree, records the checked-out
branch in both `Base branch` and `Output branch`. After the header come the context, the
implementation steps, the files to change and how to verify the result; as the
task runs, the agent adds what it did differently, the changes asked for at
review and its final notes. The full rules, including how an existing plan is
checked again before it is reused, are in
[`task-workflow/planning.md`](https://github.com/beyondeye/aitasks/blob/main/.claude/skills/task-workflow/planning.md)
on GitHub.

---

## Archive Storage

Completed tasks move through the archive lifecycle:

1. **Archived directory** — `aitasks/archived/t150_feature.md` (loose files, recent)
2. **Numbered archives** — `aitasks/archived/_b0/old1.tar.zst` (compressed bundles)

The numbering scheme groups tasks by hundreds:

| Task IDs | Bundle | Directory | Archive Path |
|----------|--------|-----------|-------------|
| 0–99 | 0 | 0 | `archived/_b0/old0.tar.zst` |
| 100–199 | 1 | 0 | `archived/_b0/old1.tar.zst` |
| 900–999 | 9 | 0 | `archived/_b0/old9.tar.zst` |
| 1000–1099 | 10 | 1 | `archived/_b1/old10.tar.zst` |

**Computation:**
- `bundle = task_id / 100` (integer division)
- `directory = bundle / 10` (integer division)
- `path = archived/_b{directory}/old{bundle}.tar.zst`

Older `old{bundle}.tar.gz` bundles are still read. When a `.tar.zst` and a `.tar.gz` bundle exist at the same path, every archive reader in the framework, in the shell libraries and in Python, reads both: a file held in both comes from the `.tar.zst` one, and a file held only in the `.tar.gz` one is still found. The legacy `old.tar.zst` and `old.tar.gz` archives are read the same way. [Framework Architecture]({{< relref "/docs/development/architecture#libarchive_scansh" >}}) states the rule and the library functions that follow it.

The `_b` prefix on directory names avoids collision with task child directories (`t<N>/`).

Child tasks are archived with their parent's bundle (e.g., `t130/t130_2_subtask.md` goes into `old1.tar.zst` alongside `t130_feature.md`).

Plan archives follow the same scheme under `aiplans/archived/`.

---

## Customizing Task Types

Valid issue types are defined in `aitasks/metadata/task_types.txt` (one type per line, sorted alphabetically). The default types are:

```
bug
chore
documentation
enhancement
feature
performance
refactor
style
test
manual_verification
```

To add a custom type, simply add a new line to the file. All scripts (`ait create`, `ait update`, [`ait board`](../../tuis/board/), `ait stats`) read from this file dynamically.

---

**Next:** [Review Guide Format]({{< relref "/docs/development/review-guide-format" >}})
