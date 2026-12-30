---
priority: low
priority_changed_at: 1798644208271-5a816438
priority_reasons: [edge_case, correctness_risk]
priority_explanation: "Rarely used: only one undo task was found, from March 2026. Records deleted by mistake can be restored from git."
priority_verified_at: 2026-12-30 17:23
effort: medium
depends: []
issue_type: bug
status: Ready
labels: [claudeskills, task-archive]
gates: [risk_evaluated]
folded_tasks: [2595]
anchor: 2258
created_at: 2026-12-29 15:44
updated_at: 2026-12-30 17:23
---

## Context

`/aitask-revert` finds a finished task, shows what it changed and creates a task that reverts it.
It rejects child ids, unpacks archive bundles before the user confirms anything, and loses the
children of a bundled parent. Its instructions for the original task files can also delete
children that were kept, or reopen a child that can then never be archived.

This task includes t2595 (explain `UNPACK_CONFLICT:` in the skill), which is folded into it.

Parent: t2403, split into four independent children (any order). The approved parent plan is
`aiplans/p2403_fix_changelog_release_and_contribution_import_defects.md`; it was reviewed in five
rounds, so keep its decisions unless the code has changed. Line numbers below were read on
2026-12-28/29 and can move: search for the function name first.

## Key Files to Modify

- `.aitask-scripts/aitask_revert_analyze.sh`: `get_child_ids` (159), `cmd_task_children_areas`
  (319), `_find_file_location` (411), `cmd_find_task` (545); new `--show-task`,
  `--check-disposition`, location type `unreadable`.
- `.aitask-scripts/aitask_zip_old.sh`: `cmd_unpack`; new `--commit`, child ids.
- `.claude/skills/aitask-revert/SKILL.md.j2`: Steps 1, 2, 3a, 3b, 4 and all templates.
- `tests/golden/skills/aitask-revert/` (three files, regenerated).
- Tests and docs named in the plan below.

## Reference Files for Patterns

- `.aitask-scripts/lib/archive_utils.sh`: `_lookup_numbered_then_legacy` (read order),
  `_archive_list_checked`, `archive_parent_member_regex`, `archive_child_member_regex`,
  `_extract_from_archive`.
- `.aitask-scripts/aitask_integration.sh:866`: a checked listing in a reader.
- `_zip_old_preflight` in `aitask_zip_old.sh`: the dirty-bundle check to reuse.
- `.claude/skills/aitask-web-merge/SKILL.md:537`: how a family unpack is committed today.
- `aitask_update.sh --add-child t<id>` and `--validate-only`; `archive_child_preflight` in
  `aitask_archive.sh` needs the parent as an active task that lists the child.
- `.claude/skills/ait-git/SKILL.md`: outcome contract of `aitask_task_commit.sh`.
- `tests/test_revert_analyze.sh:287` builds numbered bundles and twins.
- Measured on real data: `--task-children-areas 176` prints `NO_CHILDREN` for a bundled parent.

## Implementation Plan

The skill unpacks a whole family from its bundle before the user has confirmed anything. The
restored files are needed only when the revert task updates or deletes the original task, which
can be much later. So the skill only reads, and the revert task unpacks.

1. **Lookup.** Step 1 (direct argument) and Path C use
   `aitask_revert_analyze.sh --find-task <id>`, which already accepts `42` and `42_3` in every
   storage location. `aitask_query_files.sh resolve` rejects `42_3`. The original id, child or
   parent, is kept for the whole analysis.
2. **Checked lookup.** An unreadable bundle is now skipped, so `--find-task` can answer
   `not_found` or return an older copy from a lower bundle. In this script, list bundles with
   the existing `_archive_list_checked` (`lib/archive_utils.sh`) and add a location type
   `unreadable`: it is returned when a bundle fails to list before a match was found.
   `not_found` then means that every candidate was read. The preview and the child list below
   use the same lookup; an unreadable bundle is reported, never shown as "no children". The
   shared lookup used by other scripts stays with t2594.
3. **Read-only preview.** New verb `--show-task <id>` prints the task file from wherever
   `--find-task` found it, without writing. Step 2 uses it. `resolve_task_file` is not used here:
   for a bundled parent it can return a child (measured with t176; owned by t2593).
4. **Bundled children in the analysis.** `get_child_ids` lists loose files only, so a bundled
   parent reports `NO_CHILDREN` and loses its children's commits (measured with t176). Make it
   list bundled children too, with their names. Paths A and B already have this defect today.
5. **Remove the unpack from the skill.** Browsing, cancelling, reselecting and creating the
   revert task leave the archive untouched.
6. **Disposition check.** A read-only verb in `aitask_revert_analyze.sh`,
   `--check-disposition <delete|keep|ready> <id> [--partial [<affected child id>…]]`, finds each required
   record with the `--find-task` code and prints `RECORD:<id>|<task|plan>|<location>|<path>`
   lines and one result: `OK`, `NEEDS_UNPACK:<parent>` or `REFUSED:<reason>`.

   | Disposition | Required records |
   |---|---|
   | Delete | the task and its plan; for a parent, also every child's task and plan |
   | Keep archived | the task |
   | Move back to Ready | the task and its plan; for a child, also its **active** parent |

   - A partial revert of a parent also needs the task of each affected child, whatever the
     disposition, because each one gets revert notes.
   - Task and plan are checked separately: either can be loose while the other is bundled.
   - A missing task and any `unreadable` record are refused. A missing plan is accepted only as
     `not_found`, that is, after every candidate was read.
   - **A partial revert of a parent cannot use "Delete".** The present text removes the whole
     archived family, including the children that were kept, and then has nothing to add revert
     notes to. The skill does not offer it, the check refuses it, and the partial templates drop
     the text. A complete revert may still delete the family, but not while a child is active.
   - **Reopening a child** needs an active parent without uncommitted changes, and
     `aitask_update.sh --batch <parent> --add-child t<id> --validate-only` must accept it. If the
     parent is archived, the result is `REFUSED` and the user is offered "Keep archived".
     Without this, archiving the reopened child fails later: its parent no longer exists as an
     active task, or no longer lists it.
   - The skill runs the check before Step 3a's question, so it does not offer "Move back to
     Ready" when that would be refused.
7. **Order inside the revert task.** One shared "Post-Revert" block, used by all templates:
   1. Run the check. On `REFUSED`, change nothing and ask the user.
   2. On `NEEDS_UNPACK`, run `aitask_zip_old.sh unpack --commit <parent>`, then the check again.
   3. If a record is still bundled or unreachable, stop. Name it and its location, and say what
      to do (for example, a family split over two bundles needs a second unpack).
   4. Edit, move or delete the files at the paths from the last check.
   5. For a reopened child, run the same `--add-child`, which keeps its siblings in the list, and
      include the parent file in the disposition commit.

   The task records ids, not bundle paths, because `zip-old` may move files in between.
   **Not in scope:** reopening an archived parent automatically, general archive repair, a new
   archive command, or rollback.
8. **`unpack --commit`** (`aitask_zip_old.sh`):
   - Accepts a child id and restores its parent's family.
   - Refuses before any write when the affected bundles or records have uncommitted changes.
   - Commits every restored task and plan and every rewritten or deleted bundle together, by
     name, in one commit. On a conflict or failed commit it exits non-zero and lists the changed
     paths. Plain `unpack` is unchanged.
   - The skill text explains `UNPACK_CONFLICT:` and stops there. This is all of **t2595**, so
     fold t2595 into this task.
9. **Child ids in the disposition text.** "Move back to Ready" moves a child task to
   `aitasks/t<parent>/`, not `aitasks/`.
10. **Tests** (`test_revert_analyze.sh`, `test_zip_old.sh`, `test_skill_render_aitask_revert.sh`):
   - A child id from lookup through commits, areas and preview, for active, loose archived and
     bundled tasks. Direct and manual entry share these commands; the render test checks that
     both name them and that no `unpack` appears before Step 4.
   - A bundled parent reports its children and their commits.
   - After every read-only verb, the archive is byte-identical and `git status` is clean. This
     covers cancel and reselect, which run nothing else.
   - Disposition check, then unpack, then check again:
     - a child of an archived parent: `ready` is refused before any write, `keep` works;
     - a child of an active parent with siblings: after reopening, the parent lists the child and
       all its siblings, and the child can be archived again;
     - a loose task with a bundled plan, and a loose parent with a bundled affected child: both
       give `NEEDS_UNPACK`, and `OK` after it;
     - a record that stays bundled stops the flow with its name;
     - an unreadable bundle is refused, also when a lower bundle holds an older copy; a plan
       that really does not exist gives `OK`;
     - a parent with one reverted and one kept child: `delete --partial` is refused, `keep` adds
       notes to the reverted child only, and the kept child's task and plan are unchanged.
   - `unpack --commit`: a clean tree afterwards, a later `zip-old` runs, a dirty bundle and a
     conflict are refused, and another session's staged file stays out of the commit.
   - Regenerate the `tests/golden/skills/aitask-revert` goldens.
11. **Docs**: `skills/aitask-revert.md`, and the `zip-old` command page for `--commit`.
12. **Note** to t2474 (deep review of the same skill), t1553 (same analysis script) and t2594
    (`--find-task` no longer uses the shared lookup's unchecked listing).

## Working rules

- Shell style: `aidocs/framework/shell_conventions.md`. Skill edits:
  `aidocs/framework/skill_authoring_conventions.md`. Doc pages:
  `aidocs/framework/documentation_conventions.md` (describe current behaviour only).
- No task ids in source comments. Commit only named paths.
- Edit only the Claude skill source; Codex and OpenCode render it.
- Each regression test has a control showing that the old code fails it. Run the old code from a
  scratch copy (`git show HEAD:<path>`), never with `git stash` or `git restore`.

## Verification Steps

- `bash tests/test_revert_analyze.sh`, `bash tests/test_revert_analyze_batch.sh`
- `bash tests/test_zip_old.sh`
- `bash tests/test_skill_render_aitask_revert.sh`, `./.aitask-scripts/aitask_skill_verify.sh`
- `shellcheck` on the edited scripts
- `cd website && python3 check_links.py --build`
- Tests run in scratch projects only: never unpack or rewrite this repository's own bundles.

## Merged from t2595: document unpack conflict in revert skill


## Origin

Spawned from t2517_1 during Step 8b review.

## Upstream defect

- `.claude/skills/aitask-revert/SKILL.md.j2:28` — the skill runs `aitask_zip_old.sh unpack` and treats it as "no-op if already on filesystem". That is still true (now reported as `LOOSE_KEPT:<path>`), but the skill does not explain the new `UNPACK_CONFLICT:<id>|<kind>|<loose files>|<archived copies>` / exit 1 outcome, so a conflicted task shows up only as a failed command.

## Diagnostic context

t2517_1 made `zip-old unpack` refuse when a task has more than one loose file or archived copy to choose from: kinds `loose`, `renamed`, `archive`, `stray_child` and `nonregular`. The bundles holding the conflict stay unchanged. The user-facing description is in `website/content/docs/skills/aitask-web-merge.md`.

## Suggested fix

Tell the skill what an `UNPACK_CONFLICT:` line means and what to tell the user. Regenerate the goldens in the same commit (see `aidocs/framework/skill_authoring_conventions.md`).

## Folded Tasks

The following existing tasks have been folded into this task. Their requirements are incorporated in the description above. These references exist only for post-implementation cleanup.

- **t2595** (`t2595_document_unpack_conflict_in_revert_skill.md`)
