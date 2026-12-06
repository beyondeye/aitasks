---
priority: medium
effort: high
depends: []
issue_type: feature
status: Ready
labels: [task_workflow, cross_repo]
gates: [risk_evaluated]
created_at: 2026-12-06 10:58
updated_at: 2026-12-06 10:58
---

## Goal

Let a task declare that its premise depends on files in **another registered repository**, pinned to
a commit of that repository. task-workflow's premise check (Step 3, Check 7) then fires at pick time
when those files have changed, exactly as it does today for same-repo `file_references:`.

The motivating case is the Go port in `aitasks_go`. Its monitor tasks (t16, t18 and t47 trees) are
written against Python sources in this repo (`.aitask-scripts/monitor/*.py`), while those sources
keep changing. On 2026-12-06, the Python files cited by t16_2 and t18_1 had 44 commits each since
the tasks were written (2026-10-16), and t47_4 had 31 commits while it was Implementing. Nothing in
the workflow surfaced this.

## Why the existing mechanisms don't catch it

- `aitask_premise_stale.sh check` reads `premise_baseline:` + `file_references:` against the
  **task's own repo** history. Cross-repo scopes are explicitly deferred: see "Topic-quality origins,
  cross-repo scopes — refuse-to-claim in v1" in `aidocs/framework/task_premise_staleness.md`.
- Tasks without a baseline return `DECISION:SKIP`. None of the aitasks_go port tasks have one.
- `xdeps` / `xdeprepo` carry status only: they unblock on the other task being Done and say nothing
  about content.
- Cross-repo `./ait note` handoffs work, but nothing prompts the sender, so coverage is accidental.
  Most aitasks_go t18 children have received no notes.

## Scope (to be designed in planning)

1. **Reference syntax.** `file_references:` entries in `<project>:<path>` form (the notation in
   `aidocs/framework/cross_repo_references.md`). Paths are resolved through the project registry
   (`aitask_project_resolve.sh`), never through a sibling-directory path.
2. **A per-project baseline.** A same-repo `premise_baseline:` names one commit, so a foreign scope
   needs its own `<sha> @ <time>` per project. Candidates are a `premise_baselines:` map keyed by
   project name, or a prefixed entry. Decide in planning, following the "adding a new frontmatter
   field" checklist in `aidocs/framework/aitasks_extension_points.md`.
3. **The check.** `aitask_premise_stale.sh check` runs `git log <baseline>..<foreign HEAD>` in the
   resolved foreign repo for each foreign path and emits the existing evidence rows
   (`CHANGED:`/`DELETED:`/`UNKNOWN:`), carrying the project so the replan review in `planning.md`
   §6.1 can run `git log` in the right repo.
4. **Fail closed.** An unresolvable or stale project, or a baseline sha missing from the foreign
   repo, gives `UNKNOWN:` rows with a reason (`project_unresolved`, `history_unavailable`) and never
   produces FRESH. No advance happens past an unverifiable row, the same rule as today.
5. **Advance.** An approved replan advances the foreign baseline to the foreign `CHECKED:` sha, each
   project independently.
6. **Seeding.** `aitask_create.sh` with `--file-ref <project>:<path>` seeds the foreign baseline from
   the foreign HEAD, the same way it seeds same-repo baselines today. `aitask_update.sh` can
   set/clear it.
7. **Install surface.** aitasks_go runs its own installed copy of the framework, so the feature only
   reaches it after `ait upgrade` there. The check must degrade to `SKIP` (not error) on an older
   copy of the foreign project's framework if it calls into it, or read the foreign git directly.

## Out of scope

- The heuristic (computed-baseline) tier that is still deferred.
- Automatically prompting a Python-side task to send notes when its diff touches files cited by a
  foreign task. That is a sensible next step once foreign references exist (reverse lookup), and
  should be a separate task.

## Verification

- Unit tests with two scratch repos registered under a scratch registry: FRESH, CHANGED, DELETED,
  unresolvable project, and a baseline sha absent from the foreign repo.
- The replan review records every foreign evidence row, and the advance refuses without that review.
- A same-repo-only task's output is byte-identical to today's (golden).
- After this ships: a follow-up in aitasks_go to backfill foreign references and baselines on the
  open monitor port tasks.
