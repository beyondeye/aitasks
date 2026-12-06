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
the tasks were written (2026-10-16). Nothing in the workflow surfaces this.

The t47 tree shows what works today and what it costs. Its plans pin aitasks at one commit
(`72bdd15db`) and run a hand-written "verified unchanged `<pin>..HEAD`" check over the ported
symbols. t47_4 had 31 commits on its cited files, and that manual check correctly showed none of
them touched the code it ports (see "Upstream drift check" in aitasks_go
`aiplans/archived/p47/p47_4_monitord_state_and_e2e.md`). That plan-level practice (a pin plus a
reviewed `<pin>..HEAD` diff) is what this task should make automatic at pick time. Raw commit
counts overstate drift, so the evidence rows must name the commits and paths for the reviewer to
judge, as the same-repo check already does.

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

1. **A separate field, not prefixed `file_references:` entries.** Recommended: a new field (working
   name `foreign_file_references:`) whose entries use the `<project>:<path>` notation from
   `aidocs/framework/cross_repo_references.md`, resolved through the project registry
   (`aitask_project_resolve.sh`), never through a sibling-directory path.
   **Why:** `file_references:` is read today by about 13 consumers, none of which knows a project
   prefix. They are `aitask_create.sh`, `aitask_update.sh`, `aitask_find_by_file.sh`,
   `aitask_fold_mark.sh`, `aitask_verification_stale.sh`, `aitask_premise_stale.sh`,
   `board/board_detail_screen.py`, `codebrowser/codebrowser_app.py`, `lib/roadmap_premise.py`,
   `lib/sitrep_crash.py`, `lib/task_premise.py`, `lib/task_yaml.py`, `lib/task_utils.sh` and
   `lib/yaml_utils.sh`. A prefixed entry would be read as a local path by every one of them except
   the new check. For example, `aitask_verification_stale.sh` would report it `never_existed`, and
   find-by-file and codebrowser would resolve it to a missing file. If planning chooses prefixed
   entries anyway, the plan must audit and change every consumer above. A separate field leaves them
   untouched.
2. **A per-project baseline.** A same-repo `premise_baseline:` names one commit, so a foreign scope
   needs its own `<sha> @ <time>` per project, for example a `foreign_premise_baselines:` map keyed by
   project name. Follow the "adding a new frontmatter field" checklist in
   `aidocs/framework/aitasks_extension_points.md`, which covers merge, sync, board and fold handling
   of the new fields.
3. **The check.** `aitask_premise_stale.sh check` runs `git log <baseline>..<foreign HEAD>` in the
   resolved foreign repo for each foreign path and emits the existing evidence rows
   (`CHANGED:`/`DELETED:`/`UNKNOWN:`), carrying the project so the replan review in `planning.md`
   §6.1 can run `git log` in the right repo.
4. **Fail closed.** An unresolvable or stale project, or a baseline sha missing from the foreign
   repo, gives `UNKNOWN:` rows with a reason (`project_unresolved`, `history_unavailable`) and never
   produces FRESH. No advance happens past an unverifiable row, the same rule as today.
5. **Advance.** An approved replan advances the foreign baseline to the foreign `CHECKED:` sha, each
   project independently.
6. **Seeding.** `aitask_create.sh` with a foreign file-reference flag seeds the foreign baseline from
   the foreign HEAD, the same way it seeds same-repo baselines today. `aitask_update.sh` can
   set/clear it.
7. **Install surface.** aitasks_go runs its own installed copy of the framework, so the feature only
   reaches it after `ait upgrade` there. The check must degrade to `SKIP` (not error) on an older
   copy of the foreign project's framework if it calls into it, or read the foreign git directly.

## Ordering and coordination (checked 2026-12-06)

The task has no hard dependencies and can be picked. The premise-staleness tree it extends
(t1663_1 to t1663_5) is archived. Before and during planning, check the following:

- **The deferred decision and t1663_6.** `aidocs/framework/task_premise_staleness.md` ("Deferred,
  each with its disposition") parks cross-repo scopes as "refuse-to-claim in v1; revisit only with a
  concrete consumer **and** evidence". The retrospective child t1663_6 (Ready) owns those
  dispositions. This task supplies both conditions: the consumer is the aitasks_go monitor port, and
  the evidence is the drift counts above. So it may proceed, but it must rewrite that Deferred
  bullet to record the decision. A note has been sent to t1663_6 so its retrospective does not
  decide the same question again.
- **t1555 (manual-verification staleness).** t1555_2 is Implementing and t1555_3 is Ready. Together
  they change `aitask_verification_stale.sh` and the Step 8c seeding of `file_references:` /
  `verification_baseline:`. With the separate field from Scope 1 the overlap is small. Any change to
  `aitask_create.sh` / `aitask_update.sh` seeding should still be made **after t1555_2 lands**. This
  is a soft ordering, not a `depends:` entry: re-check its status at planning and gate the plan on
  it if it is still in flight.
- **Shared checkout.** Other sessions have uncommitted edits to `.claude/skills/task-workflow/` and
  the task-workflow goldens. This task will touch `premise-staleness.md`, `planning.md` (§6.0b/§6.1)
  and their goldens, so check `git status` on those paths before the first edit, not just before
  committing.
- **Likely a parent with children.** With effort high, expect to split it, for example: field and
  seeding, then the check and advance, then the workflow and planning wiring with goldens, then docs.
- **Value lands later in aitasks_go.** Go tasks benefit only after a release, `ait upgrade` in
  aitasks_go, and the backfill follow-up listed under Verification. The drift guard for
  **already-ported** Go code is aitasks_go#139, which is independent of this task in both
  directions.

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
