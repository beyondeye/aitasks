---
Task: t2370_fix_web_merge_recovery_and_cross_repo_cli_defects.md
Base branch: main
Output branch: main
---

# t2370 — Fix web-merge recovery, pickweb profile order, and cross-repo CLI defects

## Context

The t2258_10 docs audit found 16 places where skills or CLI help say something
the code does not do. The worst three are in `/aitask-web-merge`. After an
archival stop, the run still pushes and deletes the remote branch that the
recommended re-run needs. A re-run then fails at the Step 3d commit, because the
merge is already done ("Already up to date", exit 1). The manual repair text also
leaves out two steps. Because of this, the docs currently say the dependable
finish is a manual one. This task fixes the skills and scripts, then brings the
two web-merge docs pages back in line. One task, implemented directly on `main`
(current-branch profile). The changes are many but each one is small.

User decisions (2026-11-27):
- `ait update --project`: **enforce** the documented allow-list. Today only the
  refusals are enforced.
- Re-rendering `task-workflow-remote-` (3 agents) is approved, **including** the
  uncommitted hunks already in the working tree. They look like the never-committed
  re-render of t1912_3's `task-data-push.md`. Verify they match a fresh render of
  the HEAD templates first (pre-phase below), and stop if they do not.

## Implementation

### Pre-phase (risk mitigations)

1. [verify_render_baseline] **Read-only. Nothing is rendered into the shared
   checkout until this passes.**
   a. Confirm the render *inputs* equal HEAD:
      `git diff --quiet HEAD -- .claude/skills/task-workflow/ .claude/skills/aitask-pickweb/ .claude/skills/aitask-pickrem/`,
      no untracked files under those template dirs
      (`git ls-files --others --exclude-standard <dirs>` empty), and
      `./ait git diff --quiet HEAD -- aitasks/metadata/profiles/remote.yaml`.
      Any input change stops here: the baseline would not be the HEAD render.
   b. For every committed remote prerender entry (`aitask-pickweb`,
      `aitask-pickrem`, and any other `prerender_for_headless: true` template
      whose closure reaches `task-workflow-remote-`) × agent
      (claude/codex/opencode), run
      `python .aitask-scripts/lib/skill_template.py walk-verify <entry SKILL.md.j2> aitasks/metadata/profiles/remote.yaml <agent> <repo_root>`.
      This renders in memory and compares each target in the closure with the
      working-tree file, without writing anything.
   c. Exit 0 for every pair means the uncommitted hunks (including the
      untracked `task-data-push.md`) are exactly what a fresh render writes, so
      re-rendering destroys nothing and the edits can proceed. Any drift or
      missing target means **stop and ask the user**; leave those files alone.
   d. Record each command and its exit status in Final Implementation Notes.

### A. web-merge skill — stop paths and re-run (`.claude/skills/aitask-web-merge/`)

0a. **`SKILL.md` Step 3 (very first) — refuse an open merge.** Run
   `git rev-parse -q --verify MERGE_HEAD >/dev/null`. If it succeeds, a merge
   is already in progress in this checkout, perhaps from an earlier branch or a
   session left at "Resolve manually". Stop this branch **before pulling**:
   "a merge is already in progress (MERGE_HEAD=<sha>) — conclude or
   `git merge --abort` it, then re-run". Never commit it under this task's
   message.
0. **`SKILL.md` Step 3 (first) — refuse a task that is no longer active.**
   Before pulling or merging, resolve the marker's task:
   `aitask_query_files.sh task-file <N>` (parent) or `child-file <p> <c>` (child).
   If that finds nothing, check `aitask_query_files.sh archived-task <id>` and
   `aiplans/archived/`. If any copy is archived, the task is archived or
   mid-archival. Stop this branch **before Step 4**, because Step 4 would write
   the live plan back next to an archived task. Report it, keep the remote
   branch, and point to `./ait git status --short -- aitasks aiplans` (see
   item 4, exit-1 post-move case). Not found anywhere means stop with "task not
   found".
1. **`SKILL.md` Step 3 — skip an already-merged branch.** Add a sub-step between 3a and 3b:
   ```bash
   git merge-base --is-ancestor origin/<branch> HEAD
   ```
   Exit 0 means this branch's code is already on `main` (a re-run after a stop).
   Display "`<branch>` is already merged into main by an earlier run — skipping
   the merge", skip 3b–3d and go to Step 4. Exit 1 means proceed to 3b. Any
   other exit means stop this branch and report the error.
1b. **`SKILL.md` 3b — classify a failed merge before the Conflict prompt.**
   Exit 1 does not always mean the branch is new. After a first run, `main` has
   deleted `.aitask-data-updated/`, so a later repair commit that changes the
   marker or plan on the web branch makes 3b stop with a **modify/delete
   conflict** before the 3c strip. Before running 3b, record
   `branch_tip=$(git rev-parse origin/<branch>)`. When `git merge` exits non-zero:
   ```bash
   merge_head=$(git rev-parse -q --verify MERGE_HEAD || true)
   unmerged=$(git diff --name-only --diff-filter=U)
   ```
   - `merge_head` empty: git refused to start, for example because local
     changes would be overwritten. Show its output and stop this branch.
   - `merge_head` ≠ `branch_tip`: this is not the selected branch's merge (a
     backstop: 0a should have caught it). Stop this branch and commit nothing.
   - `merge_head` = `branch_tip`, `unmerged` **non-empty**, and **every** line
     under `.aitask-data-updated/`: a metadata-only conflict. Display "conflict
     confined to `.aitask-data-updated/` — resolved by the strip step", then
     continue to 3c. Its `git rm -rf .aitask-data-updated/` removes every stage
     for those paths. Then re-check that `git diff --name-only --diff-filter=U`
     is empty before 3d, and stop if it is not.
   - `merge_head` = `branch_tip` with `unmerged` empty: unexpected. Stop and
     show `git status`. This is never the metadata route.
   - `merge_head` = `branch_tip` with any unmerged path outside the metadata
     directory: the existing Conflict prompt (Resolve manually / Abort merge),
     unchanged. After a manual resolution, 3c still strips and resolves any
     metadata conflicts.
   3d's `MERGE_HEAD` backstop also requires `MERGE_HEAD` = `branch_tip`.
2. **`SKILL.md` 3d — backstop.** Before the commit block, add prose saying to
   commit only while a merge is in progress
   (`git rev-parse -q --verify MERGE_HEAD >/dev/null`). With no `MERGE_HEAD`,
   nothing was merged, so skip the commit. Keep the
   `<!-- unscoped-commit-ok: … -->` marker line directly above the `git commit`
   block, as it is now (`tests/test_no_unscoped_task_commit.sh` reads it per line).
3. **`SKILL.md` 4d.** Treat `NOCHANGE` (exit 2) from `aitask_task_commit.sh` as
   "plan already committed by an earlier run — continue".
4. **`SKILL.md` Step 5 — "Archival-stop backstop"** (replaces "Gate-guard
   backstop"). If `aitask_archive.sh` exits non-zero, archival did not happen.
   Do not parse success lines, and **do not run Step 6 for this branch**: no
   push and no `git push origin --delete`, because the remote branch and its
   marker are what a re-run needs. Then go to 6e (next branch / done). Branch on
   the stop line:
   - `GATE_PENDING:<csv>`: keep the current guidance (reviewer passes the gates,
     then re-runs `/aitask-web-merge`; never self-signal a human gate).
   - `VERIFICATION_PENDING` / `VERIFICATION_DEFERRED`: this is a
     manual-verification task whose checklist is not terminal. Finish it locally
     with `/aitask-pick <task_id>`, which runs the checklist, offers the
     carry-over for deferred items, and archives. Then push `main` and the task
     data and delete the web branch; re-running web-merge would find an
     already-archived task.
   - any other **exit 2** (`APPROVAL_PENDING`, …): show the output and stop
     this branch. Every exit-2 guard runs before any write
     (`aitask_archive.sh` `main()` L1202-1204, and the child path's parent
     `approval_guard` L708), so the task is untouched and a re-run is safe.
   - **exit 1**: **never recommend a re-run.** Exit 1 cannot be told apart
     from a mid-archival failure. Before `archive_move`, `archive_parent` has
     already run `handle_folded_tasks` (L491: deletes and stages folded tasks
     and plans) and `archive_metadata_update` (L495: rewrites the task file).
     A failure after either leaves the task still "active" with no archived
     copy, yet partly archived. A re-run would skip the already-missing folded
     files, and its scoped commit would leave them in HEAD. Only the exit-2
     guards are confirmed pre-write. So every exit 1 is handled as
     **uncertain**, whether or not anything moved. **The skill does not repair
     it.** The complete change is known only inside the
       archive script. It covers the task and plan, a parent's
       `children_to_implement` edit or a parent archived with its last child,
       folded tasks **and their plans**: folded plans go into
       `FOLDED_DELETED_PATHS` (L659/L665) but are never printed, since
       `FOLDED_DELETED:` names the task only (L668). Depending on where the run
       died, destinations may be untracked (failure before the `task_git add`
       lines, L522-533) or deletions already staged. Any reconstruction by the
       skill could commit a partial move. The skill therefore:
       1. reports the state verbatim: the archive output, the stop line, and
          `./ait git status --short -- aitasks aiplans`;
       2. **keeps the web branch** and skips Step 6 for this branch (no push,
          no delete). It says not to re-run until `./ait git status` shows the
          task data clean for this task, its plan and its folded tasks; item 0
          refuses outright once the task is archived;
       3. points to the manual recovery in the web-merge docs (section B),
          then continues to 6e.
       No commit, push or branch deletion happens on this path.
   Update the Step 6 header and 6e so they say Step 6 runs only after a
   successful archive. Change the Overview flow line to match.
5. **`materialize-gates.md:33` — "Abort this branch".** Shorten the option
   description to: the merge and plan commits stay local, the task stays
   unarchived, and Step 6 is skipped, so the web branch stays. After the
   options, add a "Finishing an aborted branch" paragraph with two routes:
   - a re-run after fixing the profile, or after pushing a fixed marker to the
     branch (the merge step skips or merges only the marker change);
   - a full manual repair: `materialize` until `WEBMAT_OK`/`WEBMAT_SKIP:no-profile`
     → `aitask_update.sh --batch <id> --implemented-with "<v>"` when the marker
     has it → `aitask_archive.sh <id>` → the **Issue Update Procedure** for each
     `ISSUE:`/`PARENT_ISSUE:` line → `git push`, `./ait git push`,
     `git push origin --delete <branch>`.

### B. Docs for A (`website/content/docs/`)

6. `skills/aitask-web-merge.md`: Step-by-Step items 3, 6 and 7 (already-merged
   skip; archive stops = gates **or** pending/deferred manual verification;
   Step 7 never runs after any stop). Rewrite "When archival stops". Abort
   repair: re-run now finishes, and the manual route keeps the issue update.
   Pending-gates: the run keeps the branch, and the finish is pass the gates,
   then re-run. Add a short "manual-verification items are open" case. Rewrite
   "Re-running after a stop": the branch survives every stop, the merge is
   skipped, the plan commit is a `NOCHANGE`, materialize is idempotent, then
   archive. Keep the line saying other branches' pushes carry the stopped
   branch's commits.
7. `workflows/claude-web.md` "If something goes wrong": the gates bullet (the
   run no longer deletes the branch) and the closing paragraph (re-run is the
   finish; manual finish is an alternative).
   Both pages also cover: a marker or plan repair pushed to the web branch
   merges as a metadata-only conflict the skill resolves itself; a re-run
   refuses a task that is already archived or mid-archival; a run refuses to
   start while another merge is open in the checkout; and after any archive
   exit 1, the run stops with the web branch kept, because exit 1 can follow
   partial writes (folded deletions, metadata update) even when nothing moved.
   A re-run is offered only after an exit-2 refusal. The docs
   give the manual recovery:
   - inspect `./ait git status --short -- aitasks aiplans`;
   - finish the moves;
   - `./ait git add` any untracked archived destination;
   - make one `./ait git commit -m … -- <paths>` naming every moved-from and
     archived path, including folded tasks, folded plans and parent changes;
   - confirm with `./ait git show --stat HEAD` that the originals are gone
     and the archived copies are present;
   - then push `main` and the task data and delete the web branch.
   Name `aitask_task_commit.sh` as unsuitable here: it skips staged deletions
   of files that are gone from disk.
   Follow `aidocs/framework/documentation_conventions.md`: describe the current
   state only, with no "previously".

### C. pickweb (`.claude/skills/aitask-pickweb/`)

8. **Stub `SKILL.md`.** Add a new first step before "Resolve active profile":
   run `./.aitask-scripts/aitask_init_data.sh`. Non-zero means show the error
   and stop. The reason: `default_profiles.pickweb` lives in
   `aitasks/metadata/`, which exists only after data-branch init. Renumber the
   steps. The template's Step 0a stays, since init is a no-op when already
   initialized. Keep every Test 5 marker string in
   `tests/test_skill_render_aitask_pickweb.sh`.
9. **`SKILL.md.j2` Profile Schema (L376-385).** `name` → "Recorded in the
   completion marker as `profile`". `description` → move to the ignored list.
   `post_plan_action` → "Accepted, with no effect: web mode always continues to
   implementation". This matches the docs page table.
10. **`SKILL.md.j2` L137/L147 (Done / orphaned parent).** Replace "use
    `aitask-web-merge` locally" (it only handles marker-bearing branches) with
    "archive it locally with `/aitask-pick <N>`, which offers archival for it".
    Apply the same change to the banner `next`.
11. Re-render `aitask-pickweb --profile remote` for claude, codex and opencode
    (`aitask_skill_render.sh … --force`). Regenerate
    `tests/golden/skills/aitask-pickweb/SKILL-remote-claude.md` per
    `aidocs/framework/skill_authoring_conventions.md`, "Regenerate goldens…".
12. Docs `skills/aitask-pickweb.md`: L49, L56 and L133 (profile chosen after task
    data setup, so `default_profiles.pickweb` is honoured; `--profile remote`
    still needed when nothing is configured, since `default` cannot render on
    Web). L60 (Done/orphaned → `/aitask-pick` locally).

### D. task-workflow auto-select text (renders into `task-workflow-remote-`)

13. `task-workflow/execution-profile-selection-auto.md` header: no shipped skill
    runs it. `aitask-pickrem`/`aitask-pickweb` choose their profile in the stub
    (`aitask_skill_resolve_profile.sh`: `--profile`, then `default_profiles`,
    then `default`) and run the variant rendered for it. Keep the
    `workflow-end.md` references (banner-contract test, L226).
14. `task-workflow/SKILL.md:1272` bullet: same correction.
    `task-workflow/profiles.md:277` "4. Interactive selection / auto-select" →
    "4. The profile named `default`". This is the same stale claim as the seed.
15. Re-render `task-workflow` remote for 3 agents. Regenerate the goldens
    `tests/golden/procs/task-workflow/SKILL-{default,fast,remote}.md` and any
    other affected golden. Run `./.aitask-scripts/aitask_skill_verify.sh`.

### E. Cross-repo CLI help and messages

16. **`aitask_update.sh` `main()` allow-list (L2460+).** While walking argv,
    classify each token. Allowed value flags (consume 2 tokens): `--priority|-p`,
    `--effort|-e`, `--status|-s`, `--deps`, `--xdeps`, `--xdeprepo`,
    `--labels|-l`, `--add-label`, `--remove-label`, `--assigned-to|-a`,
    `--boardcol`, `--boardidx`. Allowed bare flags: `--batch`, `--commit`,
    `--silent`, `--help|-h`. Positional tokens are allowed. Record the first
    other `-`-prefixed token as `cross_disallowed`. `forwarded` is built exactly
    as today, so non-project calls are unchanged. In project mode, after the
    `--batch`/`--name` checks, `cross_disallowed` means die: "'<flag>' is not
    supported with --project: only administrative fields can be updated in
    another project (<list>)". Keep the tailored Implementing/Done/Folded
    messages, and add a `*)` for any other non-empty status outside
    Ready|Editing|Postponed. All refusals happen before resolve/re-exec. Update
    `--help` L311-324 to say anything else is refused.
    Docs: rewrite `commands/task-management.md` L287-293, replacing "Only those
    refusals are checked…".
17. **Unresolved-project message.** Add `project_unresolved_msg <name>` to
    `lib/terminal_compat.sh`, which every affected script already sources. It
    returns: "Project '<n>' did not resolve: no running tmux session, registry
    entry or AITASKS_PROJECT_<n> variable names it. Register it with
    `cd /path/to/<n> && ait projects add`." Use it at every resolver-`NOT_FOUND`
    site: `lib/task_utils.sh:3020` (split its `""` case into "resolver produced
    no output"), `aitask_update.sh:2529`, `aitask_create.sh:2719`,
    `lib/cross_repo_reexec.sh:77`, `aitask_explain_context.sh:301`,
    `aitask_projects.sh:759`. Mirror the wording in `board/aitask_board.py:1448`.
    Leave `aitask_projects.sh` 449/510/801 alone if, as expected, they are
    registry-membership checks; confirm while editing. Update the tests that pin
    "is not registered" for resolver NOT_FOUND: `test_aitask_update_xdeps.sh:134`,
    `test_create_project_flag.sh:82`, `test_query_files_cross_repo.sh:118`,
    `test_update_cross_repo.sh` case 6, plus any others a grep finds.
18. `aitask_create.sh:133-135`: `--xdeprepo` alone records the intent to
    coordinate; `--xdeps` requires `--xdeprepo`.
19. `--project` position: `aitask_ls.sh:68-71`, `aitask_find_by_file.sh:56` and
    `aitask_query_files.sh:55` → "May appear anywhere in the argument list". All
    three use `cross_repo_reexec_or_continue`, which strips it anywhere.
20. `aitask_explain_context.sh`: default `MAX_PLANS=""`. After `parse_args`:
    empty → `die "--max-plans is required (0 = no-op)…"`; non-integer → die;
    `0` → exit 0 as today. The only caller (`brainstorm_crew.py:987`) passes it.
    Add a test case in `tests/test_explain_context.sh`.
21. `aitask_projects.sh:222-237` `load_registry_or_die`: when `resolve_python`
    returns empty, die with "No Python interpreter is available to read the
    project registry … — left unchanged. Run `ait setup`." Release the lock
    first when locked. Keep the current message for a real read failure. Add a
    case to `tests/test_projects_unreadable_registry.sh` (force no interpreter:
    `AIT_PYTHON=/nonexistent`, scratch `HOME`, PATH without python). Skip with a
    note if the scaffold cannot isolate it.
22. `aitask_project_resolve.sh:89` help, and `aidocs/framework/cross_repo_references.md:144`:
    NOT_FOUND = "No resolution tier (tmux session, registry, AITASKS_PROJECT_<name>
    env var) matched."
23. `seed/project_config.yaml:444` → "4. The profile named `default` (fallback)".

### F. Tests for E16

24. `tests/test_update_cross_repo.sh`: refusal cases `--desc-file -`,
    `--implemented-with x`, `--gates a`, `--type bug`, `--status Blocked`. Each
    asserts the message and that the sister stub was **not** invoked. Redirect
    cases `--commit` and `--silent` and `-p high` still re-exec.

### Post-phase (risk mitigations)

1. [fixture_webmerge_rerun] Write a scratchpad script that builds a bare
   `origin`, a clone on `main` and a web branch. The branch carries a code
   change plus `.aitask-data-updated/{plan_t1.md,completed_t1.json}`. The script
   then runs the **new** Step 3 commands verbatim (3a ancestor check → 3b
   `git merge origin/<b> --no-ff --no-commit` plus the 1b classification → 3c
   `git rm -rf .aitask-data-updated/` → 3d MERGE_HEAD check + commit) across
   these scenarios. Assert:
   - run 1 (fresh branch): ancestor exit 1, `MERGE_HEAD` present, commit exit 0,
     and `.aitask-data-updated/` absent from HEAD;
   - run 2 (no new commits): ancestor exit 0, so merge is skipped;
   - a forced 3b on the up-to-date branch prints "Already up to date" and leaves
     no `MERGE_HEAD` (the backstop skips 3d);
   - control: the **old** unconditional 3d `git commit` on that state exits 1
     (reproduces the defect);
   - run 3 (**marker-only repair commit** pushed to the web branch after run 1):
     ancestor exit 1, merge exits non-zero, `MERGE_HEAD` present, and every
     `--diff-filter=U` path is under `.aitask-data-updated/` (the modify/delete
     conflict is reproduced). Then 3c resolves it (`--diff-filter=U` empty),
     3d commits with exit 0, and `.aitask-data-updated/` is absent from HEAD;
   - run 4 (repair commit that changes **code plus marker** and conflicts with
     a `main` edit to the same code line): classification yields an unmerged
     path outside `.aitask-data-updated/`, so the Conflict-prompt route is
     taken (assert the classifier's verdict only; then `git merge --abort`).
   - run 5 (**earlier merge still open**), two variants:
     - 5a: leave a conflicting merge of another branch **unresolved**;
     - 5b: same, but resolve and `git add` the earlier conflict **without
       committing**. This is the state where `MERGE_HEAD` belongs to the
       earlier merge and the unmerged-path list is **empty**.
     For each: the new Step 3 stops at 0a before 3a/3b. Then bypass 0a and run
     3b directly. Assert that git refuses and that `MERGE_HEAD` still equals
     the *other* branch's tip (≠ `branch_tip`), so the classifier yields
     "stop" and never the metadata route. In 5b also assert
     `git diff --name-only --diff-filter=U` is empty. Control (5b): the earlier
     classifier (any MERGE_HEAD + vacuous "every path") would have taken the
     metadata route and committed the earlier merge;
   - archive exit-code shape (read-only evidence, no fixture): quote
     `aitask_archive.sh` L1202-1204 (guards before writes), L491/L495/L498
     (folded deletions and metadata update before the move), L222/L559 (`mv`
     before `die "archive commit failed"`) and L648-668 (folded plans tracked
     but not printed) in the notes. Item 4's exit-1 split, and its refusal to
     auto-repair, rest on them.
   Paste the script and its output verbatim into the plan's Final
   Implementation Notes so the closure evidence is durable.

## Verification

- Shell: `shellcheck` on every edited `.aitask-scripts/*.sh`/`lib/*.sh`, then
  `bash tests/<t>.sh` for `test_update_cross_repo`, `test_aitask_update_xdeps`,
  `test_create_project_flag`, `test_query_files_cross_repo`,
  `test_aitask_create_xdeprepo_alone`, `test_xdeps_validation`,
  `test_explain_context`, `test_explain_context_cross_repo`,
  `test_projects_unreadable_registry`, `test_projects_cmd`, `test_project_resolve`,
  `test_web_merge`, `test_web_merge_materialize`, `test_no_unscoped_task_commit`.
- Skills: `test_skill_render_aitask_pickweb`, `test_skill_dispatch_contract`,
  `test_workflow_end_banner_contract`, `./.aitask-scripts/aitask_skill_verify.sh`,
  and the golden tests.
- Board message: any Python test that pins the board's NOT_FOUND text (grep), via
  `bash tests/run_all_python_tests.sh --test-dir` on the matching subset.
- Website: `cd website && hugo build --gc --minify && python3 check_links.py --build`.
- Step 9 (Post-Implementation) handles commit, archival and push (current-branch
  mode, no merge).

## Follow-ups (create after implementation)

- Port the pickweb stub change (init before resolve) to `.agents/skills/aitask-pickweb/SKILL.md`,
  `.opencode/skills/aitask-pickweb/SKILL.md` and `.opencode/commands/aitask-pickweb.md`.
  The web-merge wrappers in other trees point at the Claude skill, so they need
  no port.
- `aitask-pickrem`: its stub has the same resolve-before-init order, and its
  docs (`skills/aitask-pickrem.md:39`) still say "auto-selects a profile".

## Risk

### Code-health risk: medium
- Re-rendering `task-workflow-remote-` / `aitask-pickweb-remote-` commits uncommitted hunks already in the working tree. If they are not a clean render of the HEAD templates, another session's work rides along · severity: medium · → mitigation: inline pre-phase verify_render_baseline
- Enforcing the `--project` allow-list in `aitask_update.sh` refuses a flag some cross-repo caller relies on. Only one in-repo caller exists (`cross-repo-child-assignment.md`: `--xdeps/--xdeprepo/--commit`) and no Python caller · severity: low · → mitigation: none (covered by the step 24 tests)
- The shared unresolved-project message changes strings that 4+ tests pin; a missed site keeps the old wording · severity: low · → mitigation: none (a grep for "is not registered" at each resolver NOT_FOUND site is part of step 17)

### Goal-achievement risk: medium
(Reassessed after the inline phases and the review rounds. The fixture covers the merge mechanics. The partial-archive case is now a report-and-stop with manual recovery in the docs, so the outcome is safe but not automated.)
- The web-merge stop/re-run fixes are skill prose that no test runs. The re-run could still fail at a step not walked, for example if a `--no-ff` merge ancestor check or a `MERGE_HEAD` left on an up-to-date merge behaves differently than assumed · severity: medium · → mitigation: inline post-phase fixture_webmerge_rerun
- Re-run edge cases. A marker or plan repair pushed to the branch conflicts (modify/delete) before the strip step. An earlier open merge could be committed under this task's message. An archive failure leaves files partly or fully moved, and any skill-side reconstruction of the change could commit a partial move · severity: high · → mitigation: inline post-phase fixture_webmerge_rerun (runs 3-5 plus the quoted archive evidence) and items 0a, 0, 1b and 4. Item 4 deliberately does no auto-repair (report state, keep branch)
- pickweb init-before-resolve: `aitask_init_data.sh` already runs in the template's Step 0a, so moving it earlier changes only the order · severity: low · → mitigation: none

### Planned mitigations
- timing: pre-phase | name: verify_render_baseline | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: code-health — pre-existing render hunks | desc: confirm render inputs equal HEAD, then read-only walk-verify of every remote prerender (3 agents) against the working tree before any re-render
- timing: post-phase | name: fixture_webmerge_rerun | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: goal-achievement — web-merge re-run untested | desc: scratch git fixture running the new Step 3 commands for a first run, a re-run, a marker-only repair conflict, a code conflict, and an earlier open merge, each with a pre-fix control

## Post-Review Changes

### Change Request 1 (2026-11-27 14:10)
- **Requested by user:** four review concerns, each confirmed against the code:
  (1) branch deletion after `./ait git push`, which prints `FAILED:<reason>:<n>`
  and still exits 0 (`task_push` returns 0; `task_push_report`,
  `lib/task_utils.sh:1631-1638`); (2) child-archive retry advice:
  `archive_child` edits the parent's `children_to_implement` (L749) before the
  folded deletions and the moves, so unchanged child files prove nothing;
  (3) the `aitask_update.sh` pre-parser's `-?*` let a bare `-` reach the other
  project; (4) `aitask_explain_context.sh` kept the arithmetic `-eq 0` zero
  check (`08` octal error, a 20-digit count wrapping to 0).
- **Changes made:**
  - web-merge Step 6: `./ait git push --batch`, and delete the remote branch
    only when `git push` exited 0 and the last line is
    `PUSHED`/`NOTHING`/`NO_REMOTE`; otherwise keep it and warn. The same
    condition applies at the 3-pre-2 hint, the VERIFICATION_* finish and the
    materialize-gates manual repair.
  - Step 5 exit 1: no re-run advice at all (only exit-2 refusals are known to
    happen before any write); the inspection names the parent task for a child.
  - Docs: the same push gating; the manual recovery inspects the parent too; the
    "nothing changed" case is finished by running `aitask_archive.sh` by hand
    (not by a skill re-run); claude-web.md says other archive errors are
    finished by hand, not by a re-run.
  - `aitask_update.sh`: `-*` (matches parse_args); tests for a standalone `-`
    refused and `--labels -` forwarded.
  - `aitask_explain_context.sh`: `^0+$` string test for the no-op; tests for
    `000` (no-op) and `08` (no octal error).
- **Files affected:** `.claude/skills/aitask-web-merge/SKILL.md`,
  `.claude/skills/aitask-web-merge/materialize-gates.md`,
  `website/content/docs/skills/aitask-web-merge.md`,
  `website/content/docs/workflows/claude-web.md`,
  `.aitask-scripts/aitask_update.sh`, `.aitask-scripts/aitask_explain_context.sh`,
  `tests/test_update_cross_repo.sh`, `tests/test_explain_context.sh`.
- **Concern resolutions:** (1) fixed (skill Step 6/5, materialize-gates, both
  pages); (2) fixed (skill Step 5 exit 1, web-merge page "The archive script
  fails", claude-web page); (3) fixed (`aitask_update.sh`, two tests);
  (4) fixed now instead of as a follow-up (`aitask_explain_context.sh`, two
  tests).

### Change Request 2 (2026-11-27 15:05)
- **Requested by user:** two review concerns, both confirmed:
  (1) the push commands' tokens are not evidence that the work reached the remote:
  a task-data worktree with no remote prints `NO_REMOTE`, and a push
  configuration that updates only `main` reports `PUSHED` while the archive
  commit stays local; (2) the no-change manual retry ran `aitask_archive.sh` and
  jumped to cleanup without requiring it to succeed and commit.
- **Changes made:**
  - web-merge Step 6c is now a **publication check** on the remote refs:
    `branch_tip` (recorded in 3a-bis, now also on the skipped-merge path; 3b
    merges that recorded sha) is an ancestor of main's fetched upstream; the
    `ARCHIVED_TASK:` path exists on the task-data upstream and the original task
    path does not. A missing upstream, a failed fetch or missing evidence fails
    it, and the branch is kept. 6b no longer treats its tokens as confirmation;
    the retry warning tells the reader to re-run the check. Every manual
    deletion path (3-pre-2 hint, VERIFICATION_* finish, materialize-gates
    repair) uses the same check; a manual finish sets `branch_tip` from a fresh
    fetch, so later commits on the web branch fail it.
  - materialize-gates manual repair and both doc manual paths go on only when
    `aitask_archive.sh` exits 0 and prints `COMMITTED:`; another exit is a stop
    of its own.
  - Docs: new "Before the web branch is deleted" section on the web-merge page
    (the check, and why push tokens are not evidence) linked from Step 7 and
    every manual finish; claude-web.md says the branch is deleted only once the
    remote holds both.
- **Verification:** new fixture `fixture_publication_check.sh`, 7/7, run
  against a bare origin with `main` + `aitask-data` and a linked data worktree:
  (A) nothing pushed → fails; (B) data worktree without upstream → fails;
  (C) `remote.origin.push` limited to main: the data push exits 0 yet the check
  fails (archive absent on remote); (D) code pushed, data not → fails;
  (E) both published → passes; (F) a commit pushed to the web branch after the
  merge, with a manual `branch_tip` → fails. `cat-file -e` on a missing path
  returns 128, and a bad ref also fails the archived-path test on the same ref,
  so a bad ref can never read as a pass. The merge fixture was updated for the
  sha merge and still passes 25/0.
- **Files affected:** `.claude/skills/aitask-web-merge/SKILL.md`,
  `.claude/skills/aitask-web-merge/materialize-gates.md`,
  `website/content/docs/skills/aitask-web-merge.md`,
  `website/content/docs/workflows/claude-web.md`.
- **Concern resolutions:** (1) fixed (Step 6b/6c, every manual path, both
  pages); (2) fixed (web-merge page no-change paragraph and abort repair,
  materialize-gates step 3).

### Change Request 3 (2026-11-29 10:30)
- **Requested by user:** eight review concerns, all confirmed against the code:
  (1) the unconditional `git push origin --delete` could remove a newer
  unmerged tip pushed after verification; (2) Step 6c used the current
  checkout's upstream without checking that it is the primary branch tracking
  `refs/heads/<primary>`; (3) one candidate per marker, but deletion removes the
  whole branch, including the recovery branch of a sibling task on it; (4) the
  path-based archive check passed on an older archive published independently;
  (5) tracking refs were trusted, so a stale `origin/aitask-data` outlived a
  deleted remote branch; (6) the marker (Step 1), the merge (3a-bis) and the
  plan (Step 4) each dereferenced `origin/<branch>` separately, across a pull
  that fetches; (7) the active-task check ran before the pull, but in legacy
  mode the pull can bring in the archival; (8) pickweb's stub stopped only on a
  non-zero exit, while `aitask_init_data.sh` prints `NO_DATA_BRANCH` with exit 0
  when fetching the data branch fails.
- **Design change:** instead of skill prose, the evidence and the deletion live
  in `aitask_web_merge.sh`, as two tested verbs.
  - `destination` → `DEST_OK:<remote>|<branch>` / `DEST_INVALID:<reason>`:
    HEAD is `detect_primary_branch()` and tracks `refs/heads/<it>` on a real
    remote.
  - `cleanup <branch> <branch_tip> <archive_commit>` → `DELETED:` /
    `KEPT:<reason>`. It requires exactly one `completed_*` marker at the tip,
    the destination check, the tip on the remote primary, and the archive
    commit on the remote branch the data worktree tracks. Remote refs are read
    by `ls-remote --exit-code <exact ref>`, then that ref is fetched and the
    object checked (never a tracking ref). The delete runs under
    `--force-with-lease=refs/heads/<branch>:<tip>`.
- **Skill:**
  - Step 1 records `branch_tip` per candidate and reads the marker from it.
  - 3-pre-0 runs `destination`.
  - 3a-post-1 stops the branch if `origin/<branch>` moved during the pull.
  - 3a-post-2 is the active-task check, now after the pull.
  - 3b and Step 4 use `branch_tip`.
  - Step 5 records `archive_commit` from `COMMITTED:` (none → keep).
  - 6c runs `cleanup`.
  - Every manual path (VERIFICATION_* finish, archived-task stop,
    materialize-gates repair) removes the branch only through `cleanup`.
- **pickweb:** the stub continues only on `INITIALIZED` / `ALREADY_INIT` /
  `LEGACY_MODE`, and the template's Step 0a now aborts on `NO_DATA_BRANCH`
  (re-rendered for 3 agents, golden regenerated).
- **Docs:**
  - web-merge.md: Steps 1/3/7; a "Before the web branch is deleted" section
    with the command, its conditions and a reason table; manual paths routed
    to it.
  - claude-web.md: destination stop and kept-branch bullets.
  - pickweb.md: `NO_DATA_BRANCH` stop.
- **Verification:** new `tests/test_web_merge_cleanup.sh`, 22/22:
  - destination OK / web-tracking checkout refused / no upstream refused;
  - (A) nothing published → `code_not_published`;
  - (B) data worktree without upstream → `data_no_upstream`;
  - (C) push config limited to main, where the data push exits 0 →
    `archive_not_published`;
  - (D) older archive at the same path published independently (setup witness:
    the path exists on the remote) → `archive_not_published`;
  - (E) remote data branch deleted while its tracking ref survives (witness:
    the tracking ref still holds the archive) → `data_ref_unreadable`;
  - (F) two markers → `markers_at_tip:2`, branch kept;
  - (G) all published → `DELETED`, branch gone;
  - (H) newer tip pushed after verification → `delete_refused`, newer tip still
    on the remote; control: the old unconditional delete removes it;
  - (I) bad args fail closed.
  - Also run: `test_web_merge`, `test_web_merge_materialize`,
    `test_no_unscoped_task_commit`, `test_workflow_end_banner_contract`,
    `test_skill_dispatch_contract`, `aitask_skill_verify.sh`, `check_links`.
- **Files affected:** `.aitask-scripts/aitask_web_merge.sh`,
  `tests/test_web_merge_cleanup.sh` (new),
  `.claude/skills/aitask-web-merge/SKILL.md`,
  `.claude/skills/aitask-web-merge/materialize-gates.md`,
  `.claude/skills/aitask-pickweb/SKILL.md`, `.claude/skills/aitask-pickweb/SKILL.md.j2`,
  the three `aitask-pickweb-remote-` renders,
  `tests/golden/skills/aitask-pickweb/SKILL-remote-claude.md`,
  `website/content/docs/skills/aitask-web-merge.md`,
  `website/content/docs/workflows/claude-web.md`,
  `website/content/docs/skills/aitask-pickweb.md`.
- **Concern resolutions:** (1)-(7) fixed as above; (8) fixed now rather than as a
  follow-up (stub and template).

### Change Request 4 (2026-11-29 11:40)
- **Requested by user:** six review concerns, all confirmed:
  (1) `remote_ref_sha` took the first `ls-remote` line (the pattern also matches
  refs that only end in `refs/heads/main`), and its fetch was not bound to that
  sha; (2) ancestry alone passed after the archival was reverted;
  (3) `./ait git push --batch` rebases on a non-fast-forward, so the pre-push
  `COMMITTED:` hash is not the published commit; (4) 6e looped whenever branches
  remained, not only for "Process all"; (5) the manual multi-marker deletion had
  no lease; (6) Plan File Handling showed `origin/<branch>` instead of the
  pinned tip.
- **Changes made:**
  - `fetched_ref_sha`: one `fetch --no-write-fetch-head <remote> +<exact ref>:<private ref>`
    (unique per call, deleted afterwards), and the sha is read from that private
    ref. No `ls-remote`, tracking ref or FETCH_HEAD. Needs git ≥ 2.29; on an
    older git the fetch fails and `cleanup` keeps the branch.
  - `archive_published`: the archive commit, or its rebased twin (same stable
    patch-id in `merge-base..remote`).
  - `archive_state_holds`: every path the archive commit added (`A`) exists in
    the remote tree and every path it deleted (`D`) is absent. New reason
    `archive_not_current`.
  - `cleanup <branch> <tip> <archive_commit>...`: the marker count must equal
    the number of archive commits (reason `markers_at_tip:<n>:archives_given:<m>`),
    so a multi-task branch has a leased, verified route.
  - Skill 6c documents all of this plus the multi-task route ("never a plain
    `git push origin --delete`"); 6e loops only for "Process all sequentially",
    otherwise it asks.
  - Docs: the cleanup section (conditions, rebased copy, state check, reason
    table) and Plan File Handling (pinned tip).
- **Verification:** `tests/test_web_merge_cleanup.sh` 29/29.
  - The fixture's archive now mirrors `aitask_archive.sh` (stamps the task,
    moves task and plan), so an independently published older archive differs
    from it (case D).
  - New cases:
    - F: both archive commits given → DELETED;
    - J: look-alike `refs/a/refs/heads/main` listed first by `ls-remote`
      (control) → `code_not_published`;
    - K: archival reverted on the remote (witness: the archive commit is still
      in the history) → `archive_not_current`;
    - L: data push rebased the archive (control: the original hash is not on
      the remote) → DELETED via the rebased twin.
  - Isolated mutants: disabling the state check fails only K; disabling the
    twin search fails only L.
  - Also run: `test_web_merge`, `test_web_merge_materialize`,
    `test_no_unscoped_task_commit`, `test_workflow_end_banner_contract`,
    `test_skill_dispatch_contract`, `aitask_skill_verify.sh`, `check_links`.
- **Files affected:** `.aitask-scripts/aitask_web_merge.sh`,
  `tests/test_web_merge_cleanup.sh`, `.claude/skills/aitask-web-merge/SKILL.md`,
  `website/content/docs/skills/aitask-web-merge.md`.
- **Concern resolutions:** (1)-(4) fixed as above; (5) and (6) fixed now rather
  than as follow-ups.

### Change Request 5 (2026-11-29 13:00)
- **Requested by user:** four review concerns, all confirmed:
  (1) marker count versus argument count did not bind the proof to the
  markers' task ids, so the same t1 archive passed twice, or an unrelated commit,
  returned DELETED; (2) stable patch-id changes when an unrelated edit sits
  inside the hunk context, so a correct rebased child archive was refused;
  (3) the state check ignored modified paths, so a restored
  `children_to_implement` entry passed; (4) the manual `git log -1` recipe could
  pick a later edit rather than the archive commit.
- **Design change (swap, not another patch):** each round found a new hole in
  "prove it through one archive commit", so `cleanup` no longer takes or traces
  an archive commit. It is now `cleanup <branch> <branch_tip>` and proves:
  (a) the local task-data HEAD is an ancestor of the freshly fetched remote
  task-data branch, so everything this checkout committed (plan copy, archive,
  any rebase of them) is published; and (b) for every `completed_t<id>.json` at
  the tip, the task is archived in the remote tree **now**: no active task file,
  archived task file present, no active plan, archived plan present, and for a
  child the active parent's `children_to_implement` no longer lists `t<p>_<c>`.
  `archive_published`, `_patch_id` and `archive_state_holds` are removed. A
  multi-task branch needs no extra arguments: its last task's cleanup deletes
  it. Concern (4) disappears with the argument.
- **Skill/docs:**
  - Step 5 no longer records `archive_commit`.
  - 6c describes the new proof; the multi-task route is "process the other
    candidates; the last cleanup deletes".
  - The VERIFICATION_*, archived-task and materialize-gates manual paths call
    `cleanup <branch> <branch_tip>`.
  - The docs section and reason table are rewritten (`data_not_published`,
    `task_not_archived:t<id>:<fact>`, `no_markers_at_tip`, `bad_marker`,
    `data_tree_unreadable`, `data_head_unreadable`).
- **Verification:** `tests/test_web_merge_cleanup.sh` rewritten, 31/31.
  - The fixture archives like `aitask_archive.sh`: stamp, move task and plan,
    drop a child from its parent.
  - Cases A-E and G-J kept.
  - (F) two tasks, one archived → `task_not_archived:t2:active_task_present`;
    after t2 is archived → DELETED.
  - (K) remote revert → `task_not_archived:t1:active_task_present`.
  - (L) rebased archive → DELETED (control: the pre-push hash is not on the
    remote).
  - (M) a published commit that archives nothing → `task_not_archived`.
  - (N) child archive rebased over a non-adjacent parent edit inside the hunk
    context (control: stable patch-id differs) → DELETED; a restored parent
    entry → `still_listed_in_parent`.
  - Isolated mutants: skipping the published check fails only C and D;
    skipping the parent check fails only N's restore case; skipping the
    per-task loop fails F, K, M and N.
  - Also run: `test_web_merge`, `test_web_merge_materialize`,
    `test_no_unscoped_task_commit`, `test_workflow_end_banner_contract`,
    `test_skill_dispatch_contract`, `aitask_skill_verify.sh`, `check_links`,
    shellcheck (no new findings).
- **Files affected:** `.aitask-scripts/aitask_web_merge.sh`,
  `tests/test_web_merge_cleanup.sh`, `.claude/skills/aitask-web-merge/SKILL.md`,
  `.claude/skills/aitask-web-merge/materialize-gates.md`,
  `website/content/docs/skills/aitask-web-merge.md`.
- **Concern resolutions:** (1)-(3) fixed by the state-based proof; (4) fixed
  by removing the argument (no recipe needed).

### Change Request 6 (2026-11-29 14:20)
- **Requested by user:** four review concerns, all confirmed:
  (1) only the archived plan's path was checked, so an older plan archived
  under the same id passed; (2) `cleanup` took the task id from the marker
  filename while the skill takes it from the JSON, so `completed_t1.json` with
  `task_id: 2` was proved by t1; (3) only the first physical line of
  `children_to_implement` was read, so wrapped flow lists and block lists were
  missed; (4) archives already packed into `old*.tar.zst` were not recognised.
- **Changes made:**
  - `marker_task_id` (verb `marker-id <tip> <marker>` → `MARKER:<id>` /
    `MARKER_INVALID:<reason>`): filename id and JSON `task_id` (via the resolved
    Python) must agree. The skill's Step 1 and `cleanup` use the same check; a
    disagreeing or unreadable marker drops the candidate, and `cleanup` keeps
    the branch (`bad_marker:<name>:<reason>`).
  - `task_archived_in`: the single archived plan's blob must equal the blob of
    `plan_t<id>.md` at the pinned tip (`archived_plan_differs` /
    `archived_plan_ambiguous` / `web_plan_missing` / `archived_plan_unreadable`).
    Step 4c now writes the plan with `git show … > <path>` so the bytes match.
  - The parent is read from the remote tree into a temp file and parsed with
    `read_yaml_list` (wrapped flow and block lists); a failed read is
    `parent_unreadable`.
  - Bundled archives: documented route in the skill and the reference.
    `aitask_zip_old.sh unpack <id>` restores loose copies (prints
    `UNPACKED_TASK:` / `UNPACKED_PLAN:`); commit them with
    `aitask_task_commit.sh`, push, re-run `cleanup`.
- **Verification:** `tests/test_web_merge_cleanup.sh` 39/39.
  - The fixture now carries real marker JSON and web plans, and copies the plan
    like Step 4.
  - New cases: (O) stale archived plan → `archived_plan_differs`; (P)
    `marker-id` agreeing / disagreeing, and `cleanup` → `bad_marker:…:id_mismatch:1:2`;
    (Q) wrapped flow list and block list naming t5_1 on a continuation line
    (controls: the first physical line does not name it) →
    `still_listed_in_parent`.
  - Isolated mutants: plan compare → only O; marker agreement → only P; the
    old first-line list reader → only Q (both forms).
  - Also run: `test_web_merge`, `test_web_merge_materialize`,
    `test_no_unscoped_task_commit`, `test_workflow_end_banner_contract`,
    `test_skill_dispatch_contract`, `aitask_skill_verify.sh`, `check_links`,
    shellcheck (no new findings).
- **Files affected:** `.aitask-scripts/aitask_web_merge.sh`,
  `tests/test_web_merge_cleanup.sh`, `.claude/skills/aitask-web-merge/SKILL.md`,
  `website/content/docs/skills/aitask-web-merge.md`.
- **Concern resolutions:** (1)-(3) fixed; (4) fixed by documenting the existing
  unpack route in the skill and the reference (the follow-up disposition
  allowed either).

### Change Request 7 (2026-11-29 15:10)
- **Requested by user:** three review concerns, all confirmed:
  (1) Step 4c's `git show … > <plan>` truncated an existing plan before git read
  the source, so a failed read left a zero-byte plan; (2) the raw blob
  comparison failed when staging normalized the copied plan (CRLF under
  `core.autocrlf=true`); (3) the unpack instructions passed a task id
  (`aitask_zip_old.sh unpack` takes a parent number and restores the whole
  family) and committed only the restored files, though unpack also rewrites or
  deletes the bundle.
- **Changes made:**
  - Step 4c: read into a `mktemp` file, then `mv` it over the plan only after a
    successful read; on failure `PLAN_COPY_FAILED` stops the branch with the
    plan untouched.
  - `task_archived_in`: when the raw blobs differ, compare with
    `git cat-file blob <web> | task_git hash-object --path=<archived plan> --stdin`,
    i.e. the blob staging would store for that path. A stale plan still differs.
  - Unpack route (skill and reference): `unpack <parent number>`, then one
    scoped commit naming the restored files **and** the rewritten or deleted
    bundles (`./ait git status --short -- aitasks/archived aiplans/archived`
    lists them).
  - Docs: the plan comparison wording and the temp-file plan copy.
- **Verification:**
  - `tests/test_web_merge_cleanup.sh` 41/41. New case R: a CRLF web plan
    copied with `core.autocrlf=true` (control: the raw blobs differ) → DELETED.
    O (stale plan) is still kept.
  - Scratch check of the new 4c command: with the pinned plan missing it prints
    `PLAN_COPY_FAILED` and `plan.md` keeps its notes; control: the old redirect
    leaves it at 0 bytes.
  - Also run: `test_web_merge`, `test_web_merge_materialize`,
    `test_no_unscoped_task_commit`, `test_workflow_end_banner_contract`,
    `test_skill_dispatch_contract`, `aitask_skill_verify.sh`, `check_links`,
    shellcheck (no new findings).
- **Files affected:** `.aitask-scripts/aitask_web_merge.sh`,
  `tests/test_web_merge_cleanup.sh`, `.claude/skills/aitask-web-merge/SKILL.md`,
  `website/content/docs/skills/aitask-web-merge.md`.
- **Concern resolutions:** (1) and (2) fixed; (3) fixed now in both the skill
  and the reference.

### Change Request 8 (2026-11-29 15:50)
- **Requested by user:** two review concerns, both confirmed:
  (1) Step 4c staged the plan in `$TMPDIR`, which can sit on another
  filesystem, where `mv` copies over the plan instead of renaming, so a failure
  part-way damages it; (2) the staged-blob fallback used the cleanup checkout's
  own conversion settings, so toggling `core.autocrlf` alone flipped the
  verdict on identical published refs.
- **Changes made:**
  - Step 4c: `mktemp "$(dirname "$dest")/.webmerge_plan.XXXXXX"`, then
    `mv -f` (a same-directory rename); `PLAN_COPY_FAILED` on any failure.
  - `norm_blob_hash`: `cat-file blob | sed 's/\r$//' | git hash-object --no-filters --stdin`
    for both committed blobs, so the comparison is the same on every checkout
    and any non-line-ending difference still fails.
  - Skill 6c and reference wording updated accordingly.
- **Verification:**
  - `tests/test_web_merge_cleanup.sh` 42/42. New: R with `core.autocrlf=false`
    on the same published refs → DELETED. Control: the previous
    `hash-object --path` comparison fails exactly that case.
  - Scratch check of the new 4c through a symlinked plans directory: a failed
    read prints `PLAN_COPY_FAILED` and keeps `notes`; a good read writes the web
    plan; no temp file is left in either case.
  - Also run: `test_web_merge`, `test_web_merge_materialize`,
    `test_no_unscoped_task_commit`, `test_workflow_end_banner_contract`,
    `test_skill_dispatch_contract`, `aitask_skill_verify.sh`, `check_links`,
    shellcheck (no new findings).
- **Files affected:** `.aitask-scripts/aitask_web_merge.sh`,
  `tests/test_web_merge_cleanup.sh`, `.claude/skills/aitask-web-merge/SKILL.md`,
  `website/content/docs/skills/aitask-web-merge.md`.
- **Concern resolutions:** (1) and (2) fixed.

### Change Request 9 (2026-11-29 16:30)
- **Requested by user:** three review concerns, all confirmed:
  (1) the hand-rolled same-directory `mv` in Step 4c bypassed
  `lib/atomic_write.sh`: it moved the temp *inside* a directory at the plan path
  and left a new plan at mode 0600; (2) the new test used bare `sed -i`, which
  stops on BSD/macOS sed; (3) `sed 's/\r$//'` also stripped a lone CR at EOF,
  so a plan differing only by that byte passed.
- **Changes made:**
  - New verb `aitask_web_merge.sh copy-plan <branch_tip> <task_id> <dest>` →
    `PLAN_COPIED:<dest>` / `PLAN_COPY_FAILED:<reason>`, writing through
    `ait_atomic_render` (staged beside the destination, mode kept, directory
    refused, empty output refused). Step 4c calls it; the reference documents
    it.
  - `norm_blob_hash` rewrites only `\r\n` byte pairs (resolved Python,
    `bytes.replace`), so a lone CR and final-newline presence stay significant.
  - Test: sources `terminal_compat.sh` and uses `sed_inplace` everywhere. The
    fixture's Step 4 simulation now calls the real `copy-plan`.
- **Verification:** `tests/test_web_merge_cleanup.sh` 50/50.
  - New (S) `copy-plan`: byte-exact copy, mode 0644 kept, missing web plan
    refused with the existing file untouched, a directory at the destination
    refused with nothing moved inside it.
  - New (T) a web plan ending in a lone CR, archived without it →
    `archived_plan_differs`. Control: the old `sed` normalization fails T.
  - Also run: `test_web_merge`, `test_web_merge_materialize`,
    `test_no_unscoped_task_commit`, `test_workflow_end_banner_contract`,
    `test_skill_dispatch_contract`, `aitask_skill_verify.sh`, `check_links`,
    shellcheck (no new findings).
- **Files affected:** `.aitask-scripts/aitask_web_merge.sh`,
  `tests/test_web_merge_cleanup.sh`, `.claude/skills/aitask-web-merge/SKILL.md`,
  `website/content/docs/skills/aitask-web-merge.md`.
- **Concern resolutions:** (1) and (2) fixed; (3) fixed now rather than as a
  follow-up.

### Change Request 10 (2026-11-29 17:05)
- **Requested by user:** two review concerns, both confirmed:
  (1) `copy-plan` replaced the plan without the framework's task-data write
  preflight, so with the data worktree mid-merge it overwrote the plan and then
  the plan commit was refused; (2) the source check accepted any object and the
  renderer used `git show`, so a tree at `plan_t<id>.md` wrote a tree listing
  over the plan.
- **Changes made:** `cmd_copy_plan` requires `git cat-file -t` = `blob` (else
  `PLAN_COPY_FAILED:web_plan_not_a_file:<type>`) and renders with
  `git cat-file blob`. Before writing it runs `assert_task_data_writable` in a
  subshell (`AIT_GIT_SKIP_STATE_CHECK` honoured) and reports
  `PLAN_COPY_FAILED:task_data_not_writable:<state>`. Skill 4c and the reference
  are updated.
- **Verification:** `tests/test_web_merge_cleanup.sh` 55/55. New S cases: a
  tree at the plan path, and the data worktree mid-merge on a conflict (setup
  witness: MERGE_HEAD present); both refuse with the existing plan untouched.
  Controls in isolated copies: the old existence check plus `git show` fails
  the tree case, and no preflight fails the mid-merge case. Also run:
  `test_web_merge`, `test_web_merge_materialize`,
  `test_no_unscoped_task_commit`, `check_links`, shellcheck (no new findings).
- **Files affected:** `.aitask-scripts/aitask_web_merge.sh`,
  `tests/test_web_merge_cleanup.sh`, `.claude/skills/aitask-web-merge/SKILL.md`,
  `website/content/docs/skills/aitask-web-merge.md`.
- **Concern resolutions:** (1) and (2) fixed.

### Change Request 11 (2026-11-29 12:50, external edit found at the commit check)
- **What happened:** after the round-11 approval prompt was shown, another
  writer edited `.aitask-scripts/aitask_web_merge.sh`,
  `tests/test_web_merge_cleanup.sh`, `.claude/skills/aitask-web-merge/SKILL.md`
  and `website/content/docs/skills/aitask-web-merge.md` (mtimes
  12:40:38–12:41:25), and the documentation commit check refused the commit
  (`PAGE:changed`). Nothing was committed.
- **The edit:** `regular_web_plan_blob` reads the pinned plan entry with
  `git ls-tree --full-tree` and accepts only modes 100644/100755. A symlink
  (120000, which git also stores as a blob) or a tree fails with
  `web_plan_not_a_file:<type>`. Both `copy-plan` and the cleanup plan check use
  it. New test case U covers a symlink at the plan path, refused by both even
  when the archived bytes match. The docs table and Plan File Handling item 2
  were reworded to match.
- **Verified here:** `tests/test_web_merge_cleanup.sh` 59/59; shellcheck shows
  no new findings; `test_web_merge`, `test_web_merge_materialize`,
  `test_no_unscoped_task_commit`, `test_workflow_end_banner_contract` and
  `check_links` pass. A doc review round re-reviewed the changed page and
  re-checked claude-web.md's claims.

### Change Request 12 (2026-11-29 13:30)
- **Requested by user:** four review concerns, all confirmed:
  (1) the archived plan was resolved by object id without its tree-entry mode,
  and the archived task was checked by name only, so a symlink entry whose
  bytes equal the web plan passed; (2) Step 3d continued when `MERGE_HEAD` was
  absent even if the tip was still unmerged (a merge aborted by hand after a
  conflict); (3) Step 3c discarded `git rm` failures, and under an index lock
  the merge commit carried the completion marker; (4) `--short` symbolic refs
  turned `main` into `heads/main` when a tag `main` existed, and `destination`
  accepted a remote that is not configured.
- **Changes made:**
  - `regular_entry_blob <runner> <tree> <path> <label>`: one regular-file
    check (mode 100644/100755) for the web plan, the archived plan and the
    archived task (`*_not_a_file:<type>`, `archived_task_ambiguous`).
  - Full `refs/heads/` names in both worktrees; `destination` adds
    `DEST_INVALID:remote_missing:<r>`, and `cleanup` adds
    `KEPT:data_remote_missing:<r>`.
  - Skill 3c runs `git rm -r -f -q --ignore-unmatch` and requires `RM_RC:0`, no
    unresolved paths, and an empty `git ls-files -- .aitask-data-updated/`.
    Skill 3d, when `MERGE_HEAD` is absent, continues only if the tip is an
    ancestor of HEAD, and otherwise stops the branch.
  - The docs reason table and wording are updated.
- **Verification:**
  - `tests/test_web_merge_cleanup.sh` 66/66. New cases:
    - V: the archived plan as a symlink entry with the web plan's blob
      (control: the blobs are equal); the archived task as a symlink entry;
    - W: a tag `main` → still `DEST_OK` and `DELETED`; a missing main remote →
      `remote_missing`; a missing data remote → `data_remote_missing`.
  - Controls in isolated copies: the old archived-plan lookup fails V; the old
    `--short` lookup fails W.
  - Step 3 mechanics: the scratch fixture below, verbatim, with its output.
    The earlier scratch fixtures (`fixture_webmerge_rerun.sh`,
    `fixture_publication_check.sh`) were lost when the scratchpad was cleared.
    Their scenarios are superseded: publication by the committed
    `tests/test_web_merge_cleanup.sh`, merge mechanics by this fixture.
- **Files affected:** `.aitask-scripts/aitask_web_merge.sh`,
  `tests/test_web_merge_cleanup.sh`, `.claude/skills/aitask-web-merge/SKILL.md`,
  `website/content/docs/skills/aitask-web-merge.md`.
- **Concern resolutions:** (1)-(4) fixed.

#### Step 3 fixture (closure evidence)

```bash
#!/usr/bin/env bash
# fixture_step3.sh — t2370: the aitask-web-merge Step 3 commands as SKILL.md
# now states them (3-pre-1 open merge, 3a-bis ancestry skip, 3b merge + failed
# merge classification, 3c checked removal, 3d MERGE_HEAD + ancestry backstop),
# run against a scratch origin/clone. Each scenario prints the verdict the
# skill would act on; controls show the earlier commands' behaviour.
set -uo pipefail
PASS=0; FAIL=0
chk() { if [[ "$2" == "$3" ]]; then PASS=$((PASS+1)); echo "PASS: $1"; else FAIL=$((FAIL+1)); echo "FAIL: $1 (expected '$2', got '$3')"; fi; }
ROOT="$(mktemp -d "${TMPDIR:-/tmp}/wm_step3.XXXXXX")"; trap 'rm -rf "$ROOT"' EXIT
export GIT_AUTHOR_NAME=f GIT_AUTHOR_EMAIL=f@x GIT_COMMITTER_NAME=f GIT_COMMITTER_EMAIL=f@x GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1
B=claude/web1

fresh() {
    rm -rf "$ROOT"/{o.git,w,l}
    git init -q --bare -b main "$ROOT/o.git"; git clone -q "$ROOT/o.git" "$ROOT/w" 2>/dev/null; cd "$ROOT/w"
    printf 'base\n' > code.txt; git add . && git commit -qm init && git push -q origin main
    git checkout -qb "$B"; printf 'web\n' > code.txt; mkdir -p .aitask-data-updated
    printf 'plan\n' > .aitask-data-updated/plan_t1.md; printf '{"task_id":"1"}\n' > .aitask-data-updated/completed_t1.json
    git add . && git commit -qm web && git push -q origin "$B"
    git clone -q "$ROOT/o.git" "$ROOT/l" 2>/dev/null; cd "$ROOT/l"
}

# step3 — the SKILL.md Step 3 sequence after 3a. Echoes one verdict.
step3() {
    git rev-parse -q --verify MERGE_HEAD >/dev/null && { echo OPEN_MERGE; return; }
    git fetch -q origin; branch_tip=$(git rev-parse "origin/$B")
    local rc=0; git merge-base --is-ancestor "$branch_tip" HEAD || rc=$?
    [[ $rc -eq 0 ]] && { echo SKIP_MERGED; return; }
    [[ $rc -eq 1 ]] || { echo ANCESTOR_ERR; return; }
    if [[ "${SKIP_MERGE:-}" != 1 ]] && ! git merge "$branch_tip" --no-ff --no-commit >/dev/null 2>&1; then
        local mh un
        mh=$(git rev-parse -q --verify MERGE_HEAD || true); un=$(git diff --name-only --diff-filter=U)
        [[ -n "$mh" ]] || { echo STOP_REFUSED; return; }
        [[ "$mh" == "$branch_tip" ]] || { echo STOP_FOREIGN; return; }
        [[ -n "$un" ]] || { echo STOP_EMPTY_UNMERGED; return; }
        grep -qv '^\.aitask-data-updated/' <<<"$un" && { echo CODE_CONFLICT; return; }
    fi
    # 3c
    local rmrc=0; git rm -r -f -q --ignore-unmatch -- .aitask-data-updated/ || rmrc=$?
    [[ $rmrc -eq 0 ]] || { echo "STOP_RM_FAILED:$rmrc"; return; }
    [[ -z "$(git diff --name-only --diff-filter=U)" ]] || { echo STOP_UNRESOLVED; return; }
    [[ -z "$(git ls-files -- .aitask-data-updated/)" ]] || { echo STOP_METADATA_IN_INDEX; return; }
    # 3d
    local mh2; mh2=$(git rev-parse -q --verify MERGE_HEAD || true)
    if [[ -z "$mh2" ]]; then
        git merge-base --is-ancestor "$branch_tip" HEAD && { echo NOTHING_TO_COMMIT; return; }
        echo STOP_NOT_MERGED; return
    fi
    [[ "$mh2" == "$branch_tip" ]] || { echo STOP_FOREIGN; return; }
    git commit -qm "feature: web (t1)" && echo COMMITTED
}

echo "=== 1: first run, then re-run ==="
fresh
chk "1: first run commits" COMMITTED "$(step3)"
chk "1: marker not in HEAD" no "$(git cat-file -e HEAD:.aitask-data-updated/completed_t1.json 2>/dev/null && echo yes || echo no)"
chk "1: re-run skips the merge" SKIP_MERGED "$(step3)"

echo "=== 2: index lock while 3c removes the metadata ==="
fresh
git merge "$(git rev-parse origin/$B)" --no-ff --no-commit >/dev/null 2>&1
touch .git/index.lock
rmrc=0; git rm -r -f -q --ignore-unmatch -- .aitask-data-updated/ 2>/dev/null || rmrc=$?
chk "2: git rm fails under the lock" 128 "$rmrc"
chk "2 control: the unresolved-path listing is empty anyway" "" "$(git diff --name-only --diff-filter=U)"
chk "2: the metadata is still in the index (3c's last check catches it)" yes \
    "$([[ -n "$(git ls-files -- .aitask-data-updated/)" ]] && echo yes || echo no)"
rm -f .git/index.lock
# Control: the earlier 3c (`git rm … 2>/dev/null || true` + unresolved-path
# check only) would go on to commit the marker.
touch .git/index.lock; git rm -rf .aitask-data-updated/ 2>/dev/null || true; rm -f .git/index.lock
[[ -z "$(git diff --name-only --diff-filter=U)" ]] && git commit -qm "old 3d" >/dev/null 2>&1
chk "2 control: the earlier 3c commits the completion marker" yes \
    "$(git cat-file -e HEAD:.aitask-data-updated/completed_t1.json 2>/dev/null && echo yes || echo no)"

echo "=== 3: conflict, merge aborted by hand, then the flow resumes at 3c ==="
fresh
printf 'main edit\n' > code.txt && git commit -qam "main edits code"
git merge "$(git rev-parse origin/$B)" --no-ff --no-commit >/dev/null 2>&1 || true
git merge --abort
chk "3: no MERGE_HEAD after the abort" no "$(git rev-parse -q --verify MERGE_HEAD >/dev/null && echo yes || echo no)"
chk "3: resuming at 3c/3d stops, the tip is not merged" STOP_NOT_MERGED "$(SKIP_MERGE=1 step3)"

echo; echo "RESULT: $PASS passed, $FAIL failed"; [[ $FAIL -eq 0 ]]
```

Output:

```
=== 1: first run, then re-run ===
PASS: 1: first run commits
PASS: 1: marker not in HEAD
PASS: 1: re-run skips the merge
=== 2: index lock while 3c removes the metadata ===
PASS: 2: git rm fails under the lock
PASS: 2 control: the unresolved-path listing is empty anyway
PASS: 2: the metadata is still in the index (3c's last check catches it)
PASS: 2 control: the earlier 3c commits the completion marker
=== 3: conflict, merge aborted by hand, then the flow resumes at 3c ===
PASS: 3: no MERGE_HEAD after the abort
PASS: 3: resuming at 3c/3d stops, the tip is not merged

RESULT: 9 passed, 0 failed
```

### Change Request 13 (2026-11-29 14:05)
- **Requested by user:** two review concerns, both confirmed:
  (1) the scan, the Step 1 pin, the 3a revalidation and the manual cleanup
  instructions used the shorthand `origin/<branch>`, which a local branch of
  that literal name shadows (it resolved to an older commit with exit 0);
  (2) the active parent was read with `git show` without its tree-entry mode, so
  a symlink entry handed the list parser the link target's name and cleanup
  returned DELETED.
- **Changes made:**
  - The scan iterates `git for-each-ref refs/remotes/origin/` and reads
    `refs/remotes/origin/<branch>:.aitask-data-updated/`.
  - The skill pins and revalidates with
    `git rev-parse --verify "refs/remotes/origin/<branch>^{commit}"`, and says
    why the shorthand is never used. The materialize-gates and reference manual
    paths do the same.
  - The parent goes through `regular_entry_blob` (`parent_not_a_file:<type>`)
    and is read with `cat-file blob`.
  - Found while testing (2): the parent lookup took the first of several files
    matching `aitasks/t<p>_*.md`. It now refuses that case as `parent_ambiguous`.
  - The docs reason table is updated.
- **Verification:** `tests/test_web_merge_cleanup.sh` 70/70. New cases:
  - Y: the parent as a symlink entry to a committed file that still lists the
    child → `parent_not_a_file:symlink`; two active t5 files →
    `parent_ambiguous`.
  - X: a local branch `origin/claude/web1` at an older commit (control: the
    shorthand resolves to it) → the scan still reports the remote marker.

  Controls in isolated copies: without the parent regular-file check, Y fails;
  with the shorthand scan, X fails. The Step 3 fixture still passes 9/9. Also
  run: `test_web_merge`, `test_web_merge_materialize`,
  `test_no_unscoped_task_commit`, `test_workflow_end_banner_contract`,
  `test_skill_dispatch_contract`, `aitask_skill_verify.sh`, `check_links`,
  shellcheck (no new findings).
- **Files affected:** `.aitask-scripts/aitask_web_merge.sh`,
  `tests/test_web_merge_cleanup.sh`, `.claude/skills/aitask-web-merge/SKILL.md`,
  `.claude/skills/aitask-web-merge/materialize-gates.md`,
  `website/content/docs/skills/aitask-web-merge.md`.
- **Concern resolutions:** (1) and (2) fixed.

### Change Request 14 (2026-11-29 14:40)
- **Requested by user:** two review concerns, both confirmed:
  (1) 3a-post-1 compared the cached `refs/remotes/origin/<branch>` after a pull
  from main's configured remote, which need not be `origin`, so a newer origin
  tip went undetected; (2) a conflict resolution committed by hand carried
  `.aitask-data-updated/` into HEAD, and every later check still passed (index
  clean, no MERGE_HEAD, tip an ancestor).
- **Changes made:**
  - New verb `aitask_web_merge.sh remote-tip <branch>` → `REMOTE_TIP:<sha>` /
    `REMOTE_TIP_UNREADABLE:<reason>`, using the same exact-ref private fetch as
    `cleanup`. 3a-post-1 requires it to equal the pin.
  - "Resolve manually" now tells the user to stage the resolutions without
    committing.
  - New Step 3e: every route that continues (fresh merge commit, 3a-bis
    already merged, 3d up to date) requires
    `git ls-tree -r --name-only HEAD -- .aitask-data-updated/` to be empty,
    and otherwise stops before anything is pushed, with a path-scoped removal
    commit as the fix.
  - The docs' Step 3 description is updated.
- **Verification:**
  - `tests/test_web_merge_cleanup.sh` 73/73. New case Z: origin's web branch
    moved after the local tracking ref (control: the tracking ref is still the
    old tip) → `REMOTE_TIP:<newer>`; an unknown branch →
    `REMOTE_TIP_UNREADABLE`.
  - The Step 3 fixture (below, updated verbatim) passes 12/12. New scenario 4:
    a resolution committed by hand with the marker stops at 3e, both on
    re-entry and when resuming at 3c/3d.
  - Also run: `test_web_merge`, `test_web_merge_materialize`,
    `test_no_unscoped_task_commit`, `test_workflow_end_banner_contract`,
    `test_skill_dispatch_contract`, `aitask_skill_verify.sh`, `check_links`,
    shellcheck (no new findings).
- **Files affected:** `.aitask-scripts/aitask_web_merge.sh`,
  `tests/test_web_merge_cleanup.sh`, `.claude/skills/aitask-web-merge/SKILL.md`,
  `website/content/docs/skills/aitask-web-merge.md`.
- **Concern resolutions:** (1) and (2) fixed.

#### Step 3 fixture, current version (closure evidence; supersedes the Change Request 12 copy)

```bash
#!/usr/bin/env bash
# fixture_step3.sh — t2370: the aitask-web-merge Step 3 commands as SKILL.md
# now states them (3-pre-1 open merge, 3a-bis ancestry skip, 3b merge + failed
# merge classification, 3c checked removal, 3d MERGE_HEAD + ancestry backstop),
# run against a scratch origin/clone. Each scenario prints the verdict the
# skill would act on; controls show the earlier commands' behaviour.
set -uo pipefail
PASS=0; FAIL=0
chk() { if [[ "$2" == "$3" ]]; then PASS=$((PASS+1)); echo "PASS: $1"; else FAIL=$((FAIL+1)); echo "FAIL: $1 (expected '$2', got '$3')"; fi; }
ROOT="$(mktemp -d "${TMPDIR:-/tmp}/wm_step3.XXXXXX")"; trap 'rm -rf "$ROOT"' EXIT
export GIT_AUTHOR_NAME=f GIT_AUTHOR_EMAIL=f@x GIT_COMMITTER_NAME=f GIT_COMMITTER_EMAIL=f@x GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1
B=claude/web1

fresh() {
    rm -rf "$ROOT"/{o.git,w,l}
    git init -q --bare -b main "$ROOT/o.git"; git clone -q "$ROOT/o.git" "$ROOT/w" 2>/dev/null; cd "$ROOT/w"
    printf 'base\n' > code.txt; git add . && git commit -qm init && git push -q origin main
    git checkout -qb "$B"; printf 'web\n' > code.txt; mkdir -p .aitask-data-updated
    printf 'plan\n' > .aitask-data-updated/plan_t1.md; printf '{"task_id":"1"}\n' > .aitask-data-updated/completed_t1.json
    git add . && git commit -qm web && git push -q origin "$B"
    git clone -q "$ROOT/o.git" "$ROOT/l" 2>/dev/null; cd "$ROOT/l"
}

# step3 — the SKILL.md Step 3 sequence after 3a. Echoes one verdict.
step3() {
    git rev-parse -q --verify MERGE_HEAD >/dev/null && { echo OPEN_MERGE; return; }
    git fetch -q origin; branch_tip=$(git rev-parse "origin/$B")
    local rc=0; git merge-base --is-ancestor "$branch_tip" HEAD || rc=$?
    [[ $rc -eq 0 ]] && { step3e SKIP_MERGED; return; }
    [[ $rc -eq 1 ]] || { echo ANCESTOR_ERR; return; }
    if [[ "${SKIP_MERGE:-}" != 1 ]] && ! git merge "$branch_tip" --no-ff --no-commit >/dev/null 2>&1; then
        local mh un
        mh=$(git rev-parse -q --verify MERGE_HEAD || true); un=$(git diff --name-only --diff-filter=U)
        [[ -n "$mh" ]] || { echo STOP_REFUSED; return; }
        [[ "$mh" == "$branch_tip" ]] || { echo STOP_FOREIGN; return; }
        [[ -n "$un" ]] || { echo STOP_EMPTY_UNMERGED; return; }
        grep -qv '^\.aitask-data-updated/' <<<"$un" && { echo CODE_CONFLICT; return; }
    fi
    # 3c
    local rmrc=0; git rm -r -f -q --ignore-unmatch -- .aitask-data-updated/ || rmrc=$?
    [[ $rmrc -eq 0 ]] || { echo "STOP_RM_FAILED:$rmrc"; return; }
    [[ -z "$(git diff --name-only --diff-filter=U)" ]] || { echo STOP_UNRESOLVED; return; }
    [[ -z "$(git ls-files -- .aitask-data-updated/)" ]] || { echo STOP_METADATA_IN_INDEX; return; }
    # 3d
    local mh2; mh2=$(git rev-parse -q --verify MERGE_HEAD || true)
    if [[ -z "$mh2" ]]; then
        git merge-base --is-ancestor "$branch_tip" HEAD && { step3e NOTHING_TO_COMMIT; return; }
        echo STOP_NOT_MERGED; return
    fi
    [[ "$mh2" == "$branch_tip" ]] || { echo STOP_FOREIGN; return; }
    git commit -qm "feature: web (t1)" || { echo COMMIT_FAILED; return; }
    step3e COMMITTED
}
# 3e — every route that continues ends with HEAD free of web metadata.
step3e() { [[ -z "$(git ls-tree -r --name-only HEAD -- .aitask-data-updated/)" ]] && echo "$1" || echo STOP_METADATA_IN_HEAD; }

echo "=== 1: first run, then re-run ==="
fresh
chk "1: first run commits" COMMITTED "$(step3)"
chk "1: marker not in HEAD" no "$(git cat-file -e HEAD:.aitask-data-updated/completed_t1.json 2>/dev/null && echo yes || echo no)"
chk "1: re-run skips the merge" SKIP_MERGED "$(step3)"

echo "=== 2: index lock while 3c removes the metadata ==="
fresh
git merge "$(git rev-parse origin/$B)" --no-ff --no-commit >/dev/null 2>&1
touch .git/index.lock
rmrc=0; git rm -r -f -q --ignore-unmatch -- .aitask-data-updated/ 2>/dev/null || rmrc=$?
chk "2: git rm fails under the lock" 128 "$rmrc"
chk "2 control: the unresolved-path listing is empty anyway" "" "$(git diff --name-only --diff-filter=U)"
chk "2: the metadata is still in the index (3c's last check catches it)" yes \
    "$([[ -n "$(git ls-files -- .aitask-data-updated/)" ]] && echo yes || echo no)"
rm -f .git/index.lock
# Control: the earlier 3c (`git rm … 2>/dev/null || true` + unresolved-path
# check only) would go on to commit the marker.
touch .git/index.lock; git rm -rf .aitask-data-updated/ 2>/dev/null || true; rm -f .git/index.lock
[[ -z "$(git diff --name-only --diff-filter=U)" ]] && git commit -qm "old 3d" >/dev/null 2>&1
chk "2 control: the earlier 3c commits the completion marker" yes \
    "$(git cat-file -e HEAD:.aitask-data-updated/completed_t1.json 2>/dev/null && echo yes || echo no)"

echo "=== 3: conflict, merge aborted by hand, then the flow resumes at 3c ==="
fresh
printf 'main edit\n' > code.txt && git commit -qam "main edits code"
git merge "$(git rev-parse origin/$B)" --no-ff --no-commit >/dev/null 2>&1 || true
git merge --abort
chk "3: no MERGE_HEAD after the abort" no "$(git rev-parse -q --verify MERGE_HEAD >/dev/null && echo yes || echo no)"
chk "3: resuming at 3c/3d stops, the tip is not merged" STOP_NOT_MERGED "$(SKIP_MERGE=1 step3)"

echo "=== 4: conflict resolved and COMMITTED by hand, metadata included ==="
fresh
printf 'main edit\n' > code.txt && git commit -qam "main edits code"
git merge "$(git rev-parse origin/$B)" --no-ff --no-commit >/dev/null 2>&1 || true
printf 'resolved\n' > code.txt && git add -A && git commit -qm "manual resolution"
chk "4: setup — the manual commit carries the marker" yes "$(git cat-file -e HEAD:.aitask-data-updated/completed_t1.json 2>/dev/null && echo yes || echo no)"
chk "4: re-entering Step 3 stops at 3e" STOP_METADATA_IN_HEAD "$(step3)"
chk "4: resuming at 3c/3d stops at 3e too" STOP_METADATA_IN_HEAD "$(SKIP_MERGE=1 step3)"

echo; echo "RESULT: $PASS passed, $FAIL failed"; [[ $FAIL -eq 0 ]]
```

Output:

```
=== 1: first run, then re-run ===
PASS: 1: first run commits
PASS: 1: marker not in HEAD
PASS: 1: re-run skips the merge
=== 2: index lock while 3c removes the metadata ===
PASS: 2: git rm fails under the lock
PASS: 2 control: the unresolved-path listing is empty anyway
PASS: 2: the metadata is still in the index (3c's last check catches it)
PASS: 2 control: the earlier 3c commits the completion marker
=== 3: conflict, merge aborted by hand, then the flow resumes at 3c ===
PASS: 3: no MERGE_HEAD after the abort
PASS: 3: resuming at 3c/3d stops, the tip is not merged
=== 4: conflict resolved and COMMITTED by hand, metadata included ===
PASS: 4: setup — the manual commit carries the marker
PASS: 4: re-entering Step 3 stops at 3e
PASS: 4: resuming at 3c/3d stops at 3e too

RESULT: 12 passed, 0 failed
```

### Change Request 15 (2026-11-29 15:20)
- **Requested by user:** one review concern, confirmed. Step 3e checked only
  HEAD's tree, and then went on to 6e, which processes another candidate and
  pushes `main`. A later clean merge passed 3e, but its push published the
  earlier merge with the marker in `main`'s first-parent history. A removal
  commit on top cannot undo that.
- **Changes made:**
  - New verb `aitask_web_merge.sh unpublished-metadata` → `METADATA_CLEAN` /
    `METADATA_IN_UNPUBLISHED:<sha>,…` / `METADATA_UNVERIFIABLE:<reason>`. It
    checks every **first-parent** commit in `<tracking ref>..HEAD` (the
    destination's own remote and branch) for a `.aitask-data-updated/` entry.
    Second parents (the web branch's own commits) carry the directory by design
    and are not checked. A missing tracking ref fails closed.
  - Step 3e runs the verb, and on anything but `METADATA_CLEAN` **stops the
    whole run** (no further candidate, no Step 6, nothing pushed). The
    affected commits must be rewritten (for the newest commit alone:
    `git rm -r -q -- .aitask-data-updated/ && git commit --amend --no-edit -- .aitask-data-updated/`,
    path-scoped; verified in scratch on a merge commit: marker gone, parents
    kept, another session's staged file left out)
    before a re-run.
  - The docs' Step 3 description is updated.
- **Verification:**
  - `tests/test_web_merge_cleanup.sh` 79/79. New case AA: a normal unpublished
    merge is clean (control: its second-parent web commits carry the
    directory); two candidates where the first carries the marker and HEAD's
    tree is clean (control: the earlier HEAD-only 3e passes it) →
    `METADATA_IN_UNPUBLISHED:<first>`; nothing unpublished → clean; no
    tracking ref → `METADATA_UNVERIFIABLE`.
  - Controls in isolated copies: without `--first-parent` the normal merge is
    flagged; checking HEAD only misses the earlier commit.
  - The Step 3 fixture (below, the current version) passes 14/14. New
    scenario 5 is the two-candidate case.
  - Also run: `test_web_merge`, `test_web_merge_materialize`,
    `test_no_unscoped_task_commit`, `test_workflow_end_banner_contract`,
    `test_skill_dispatch_contract`, `aitask_skill_verify.sh`, `check_links`,
    shellcheck (no new findings).
- **Files affected:** `.aitask-scripts/aitask_web_merge.sh`,
  `tests/test_web_merge_cleanup.sh`, `.claude/skills/aitask-web-merge/SKILL.md`,
  `website/content/docs/skills/aitask-web-merge.md`.
- **Concern resolutions:** fixed.

#### Step 3 fixture, current version (closure evidence; supersedes the earlier copies)

```bash
#!/usr/bin/env bash
# fixture_step3.sh — t2370: the aitask-web-merge Step 3 commands as SKILL.md
# now states them (3-pre-1 open merge, 3a-bis ancestry skip, 3b merge + failed
# merge classification, 3c checked removal, 3d MERGE_HEAD + ancestry backstop),
# run against a scratch origin/clone. Each scenario prints the verdict the
# skill would act on; controls show the earlier commands' behaviour.
set -uo pipefail
PASS=0; FAIL=0
chk() { if [[ "$2" == "$3" ]]; then PASS=$((PASS+1)); echo "PASS: $1"; else FAIL=$((FAIL+1)); echo "FAIL: $1 (expected '$2', got '$3')"; fi; }
ROOT="$(mktemp -d "${TMPDIR:-/tmp}/wm_step3.XXXXXX")"; trap 'rm -rf "$ROOT"' EXIT
export GIT_AUTHOR_NAME=f GIT_AUTHOR_EMAIL=f@x GIT_COMMITTER_NAME=f GIT_COMMITTER_EMAIL=f@x GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1
B=claude/web1

fresh() {
    rm -rf "$ROOT"/{o.git,w,l}
    git init -q --bare -b main "$ROOT/o.git"; git clone -q "$ROOT/o.git" "$ROOT/w" 2>/dev/null; cd "$ROOT/w"
    printf 'base\n' > code.txt; git add . && git commit -qm init && git push -q origin main
    git checkout -qb "$B"; printf 'web\n' > code.txt; mkdir -p .aitask-data-updated
    printf 'plan\n' > .aitask-data-updated/plan_t1.md; printf '{"task_id":"1"}\n' > .aitask-data-updated/completed_t1.json
    git add . && git commit -qm web && git push -q origin "$B"
    git clone -q "$ROOT/o.git" "$ROOT/l" 2>/dev/null; cd "$ROOT/l"
}

# step3 — the SKILL.md Step 3 sequence after 3a. Echoes one verdict.
step3() {
    git rev-parse -q --verify MERGE_HEAD >/dev/null && { echo OPEN_MERGE; return; }
    git fetch -q origin; branch_tip=$(git rev-parse "origin/$B")
    local rc=0; git merge-base --is-ancestor "$branch_tip" HEAD || rc=$?
    [[ $rc -eq 0 ]] && { step3e SKIP_MERGED; return; }
    [[ $rc -eq 1 ]] || { echo ANCESTOR_ERR; return; }
    if [[ "${SKIP_MERGE:-}" != 1 ]] && ! git merge "$branch_tip" --no-ff --no-commit >/dev/null 2>&1; then
        local mh un
        mh=$(git rev-parse -q --verify MERGE_HEAD || true); un=$(git diff --name-only --diff-filter=U)
        [[ -n "$mh" ]] || { echo STOP_REFUSED; return; }
        [[ "$mh" == "$branch_tip" ]] || { echo STOP_FOREIGN; return; }
        [[ -n "$un" ]] || { echo STOP_EMPTY_UNMERGED; return; }
        grep -qv '^\.aitask-data-updated/' <<<"$un" && { echo CODE_CONFLICT; return; }
    fi
    # 3c
    local rmrc=0; git rm -r -f -q --ignore-unmatch -- .aitask-data-updated/ || rmrc=$?
    [[ $rmrc -eq 0 ]] || { echo "STOP_RM_FAILED:$rmrc"; return; }
    [[ -z "$(git diff --name-only --diff-filter=U)" ]] || { echo STOP_UNRESOLVED; return; }
    [[ -z "$(git ls-files -- .aitask-data-updated/)" ]] || { echo STOP_METADATA_IN_INDEX; return; }
    # 3d
    local mh2; mh2=$(git rev-parse -q --verify MERGE_HEAD || true)
    if [[ -z "$mh2" ]]; then
        git merge-base --is-ancestor "$branch_tip" HEAD && { step3e NOTHING_TO_COMMIT; return; }
        echo STOP_NOT_MERGED; return
    fi
    [[ "$mh2" == "$branch_tip" ]] || { echo STOP_FOREIGN; return; }
    git commit -qm "feature: web (t1)" || { echo COMMIT_FAILED; return; }
    step3e COMMITTED
}
# 3e — every route that continues: no unpublished FIRST-PARENT commit of HEAD
# carries web metadata (as `aitask_web_merge.sh unpublished-metadata` checks).
step3e() {
    local c
    for c in $(git rev-list --reverse --first-parent origin/main..HEAD); do
        [[ -z "$(git ls-tree -r --name-only "$c" -- .aitask-data-updated/)" ]] || { echo STOP_METADATA_IN_HEAD; return; }
    done
    echo "$1"
}

echo "=== 1: first run, then re-run ==="
fresh
chk "1: first run commits" COMMITTED "$(step3)"
chk "1: marker not in HEAD" no "$(git cat-file -e HEAD:.aitask-data-updated/completed_t1.json 2>/dev/null && echo yes || echo no)"
chk "1: re-run skips the merge" SKIP_MERGED "$(step3)"

echo "=== 2: index lock while 3c removes the metadata ==="
fresh
git merge "$(git rev-parse origin/$B)" --no-ff --no-commit >/dev/null 2>&1
touch .git/index.lock
rmrc=0; git rm -r -f -q --ignore-unmatch -- .aitask-data-updated/ 2>/dev/null || rmrc=$?
chk "2: git rm fails under the lock" 128 "$rmrc"
chk "2 control: the unresolved-path listing is empty anyway" "" "$(git diff --name-only --diff-filter=U)"
chk "2: the metadata is still in the index (3c's last check catches it)" yes \
    "$([[ -n "$(git ls-files -- .aitask-data-updated/)" ]] && echo yes || echo no)"
rm -f .git/index.lock
# Control: the earlier 3c (`git rm … 2>/dev/null || true` + unresolved-path
# check only) would go on to commit the marker.
touch .git/index.lock; git rm -rf .aitask-data-updated/ 2>/dev/null || true; rm -f .git/index.lock
[[ -z "$(git diff --name-only --diff-filter=U)" ]] && git commit -qm "old 3d" >/dev/null 2>&1
chk "2 control: the earlier 3c commits the completion marker" yes \
    "$(git cat-file -e HEAD:.aitask-data-updated/completed_t1.json 2>/dev/null && echo yes || echo no)"

echo "=== 3: conflict, merge aborted by hand, then the flow resumes at 3c ==="
fresh
printf 'main edit\n' > code.txt && git commit -qam "main edits code"
git merge "$(git rev-parse origin/$B)" --no-ff --no-commit >/dev/null 2>&1 || true
git merge --abort
chk "3: no MERGE_HEAD after the abort" no "$(git rev-parse -q --verify MERGE_HEAD >/dev/null && echo yes || echo no)"
chk "3: resuming at 3c/3d stops, the tip is not merged" STOP_NOT_MERGED "$(SKIP_MERGE=1 step3)"

echo "=== 4: conflict resolved and COMMITTED by hand, metadata included ==="
fresh
printf 'main edit\n' > code.txt && git commit -qam "main edits code"
git merge "$(git rev-parse origin/$B)" --no-ff --no-commit >/dev/null 2>&1 || true
printf 'resolved\n' > code.txt && git add -A && git commit -qm "manual resolution"
chk "4: setup — the manual commit carries the marker" yes "$(git cat-file -e HEAD:.aitask-data-updated/completed_t1.json 2>/dev/null && echo yes || echo no)"
chk "4: re-entering Step 3 stops at 3e" STOP_METADATA_IN_HEAD "$(step3)"
chk "4: resuming at 3c/3d stops at 3e too" STOP_METADATA_IN_HEAD "$(SKIP_MERGE=1 step3)"

echo "=== 5: two candidates, the first committed by hand with the marker ==="
fresh
printf 'main edit\n' > code.txt && git commit -qam "main edits code"
git merge "$(git rev-parse origin/$B)" --no-ff --no-commit >/dev/null 2>&1 || true
printf 'resolved\n' > code.txt && git add -A && git commit -qm "candidate 1, resolution committed by hand"
git rm -r -q --cached .aitask-data-updated && rm -rf .aitask-data-updated && git commit -qm "candidate 2 (clean tree)"
chk "5 control: HEAD's own tree is clean" "" "$(git ls-tree -r --name-only HEAD -- .aitask-data-updated/)"
chk "5: 3e stops on the earlier unpublished commit" STOP_METADATA_IN_HEAD "$(step3e CONTINUE)"

echo; echo "RESULT: $PASS passed, $FAIL failed"; [[ $FAIL -eq 0 ]]
```

Output:

```
=== 1: first run, then re-run ===
PASS: 1: first run commits
PASS: 1: marker not in HEAD
PASS: 1: re-run skips the merge
=== 2: index lock while 3c removes the metadata ===
PASS: 2: git rm fails under the lock
PASS: 2 control: the unresolved-path listing is empty anyway
PASS: 2: the metadata is still in the index (3c's last check catches it)
PASS: 2 control: the earlier 3c commits the completion marker
=== 3: conflict, merge aborted by hand, then the flow resumes at 3c ===
PASS: 3: no MERGE_HEAD after the abort
PASS: 3: resuming at 3c/3d stops, the tip is not merged
=== 4: conflict resolved and COMMITTED by hand, metadata included ===
PASS: 4: setup — the manual commit carries the marker
PASS: 4: re-entering Step 3 stops at 3e
PASS: 4: resuming at 3c/3d stops at 3e too
=== 5: two candidates, the first committed by hand with the marker ===
PASS: 5 control: HEAD's own tree is clean
PASS: 5: 3e stops on the earlier unpublished commit

RESULT: 14 passed, 0 failed
```

### Change Request 16 (2026-11-29 17:50)
- **Requested by user:** three review concerns, all confirmed.
  1. Step 3e checked against the tracking remote, but Step 6a ran a bare
     `git push`. With `remote.pushDefault` naming another remote, the check
     said `METADATA_CLEAN` against `upstream/main` while the push sent a
     metadata-bearing commit to `origin/main`. HEAD could also move between
     3e and 6a.
  2. `cmd_unpublished_metadata` dropped `rev-list` errors (process
     substitution) and read a failed `ls-tree` as empty output, so an
     injected read failure gave `METADATA_CLEAN`.
  3. The recovery `git rm` had no `--ignore-unmatch`, so it exited 128 once 3c
     had staged the removal. The hits were also listed newest first, so "the
     first listed one" named the wrong repair start.
- **Changes made:**
  - `aitask_web_merge.sh`: one shared check, `metadata_verdict <commit>`, sets
    `VERDICT`/`PUB_REMOTE`/`PUB_BRANCH`.
    - The remote and branch come from `check_destination`.
    - The remote branch is read through `fetched_ref_sha`, from each
      `remote.<r>.pushurl` when any is set, else from the remote, and never
      from a tracking ref.
    - A `url.*.pushInsteadOf` rewrite is refused with
      `METADATA_UNVERIFIABLE:push_url_rewrite`.
    - `rev-list --reverse --first-parent <commit> --not <tips>` and every
      `ls-tree --full-tree` are captured with their exit status checked. A
      failure gives `rev_list_failed` or `tree_read_failed:<sha>`.
    - Hits are listed oldest first.
  - `unpublished-metadata` runs that check on HEAD.
  - New verb `publish-main`: reads HEAD once, checks it, then runs a plain
    `git push <remote> <sha>:refs/heads/<branch>` to the checked target only.
    It prints `PUBLISHED:<remote>|<branch>|<sha>`,
    `PUBLISH_REFUSED:<METADATA_* line>` (nothing pushed) or
    `PUBLISH_FAILED:<rc>:…`.
  - `SKILL.md`:
    - 3e now has the oldest-first list and the two repairs: when the only
      listed commit is HEAD, the `--ignore-unmatch` amend; otherwise rebuild
      from `<first sha>^1`.
    - 6a uses `publish-main`, never a bare `git push`. A refusal stops the
      whole run, and the finish by hand is `publish-main` until it prints
      `PUBLISHED:`, then 6b, then 6c `cleanup`, because the task is already
      archived.
    - 6b is skipped when the task data lives on `main` (no `.aitask-data`
      worktree), where `./ait git push` would be a bare `git push`.
    - The Step 5 VERIFICATION route and the `materialize-gates.md` manual
      finish publish `main` the same way.
  - Docs: `skills/aitask-web-merge.md` Step-by-Step items 3 and 7, plus the
    manual-verification and abort manual finishes.
- **Verification:**
  - Scratch check of the recipe in the post-3c state:
    - without `--ignore-unmatch` the command exits 128;
    - with it, rc is 0, HEAD's tree is clean, the merge keeps 3 parent words,
      and another session's staged file is left out.
  - `tests/test_web_merge_cleanup.sh` passes 105/105.
    - AA adds four cases:
      - shim-injected `rev-list` and `ls-tree` failures give UNVERIFIABLE with
        exit 1 (control: the shim makes the listing fail);
      - two hits come out oldest first;
      - a deleted tracking ref is not consulted.
    - New case AB covers:
      - the recipe in the post-3c state (control: rc 128 without
        `--ignore-unmatch`);
      - two remotes with `pushDefault=origin` (control: a bare push targets
        origin), where `publish-main` pushes to `upstream` and leaves origin
        untouched;
      - a `pushurl` mirror that lacks the commit, which is flagged and refused,
        with the mirror untouched;
      - a `pushInsteadOf` rewrite, which is refused;
      - a metadata commit landing after a clean check, which `publish-main`
        refuses without pushing;
      - a normal publish;
      - a remote that moved, which gives `PUBLISH_FAILED`.
  - Pre-fix control: an isolated copy with the CR15 function restored fails
    8 assertions: both read failures return `METADATA_CLEAN` with exit 0, the
    order is newest first, the tracking ref is still read, the pushurl case
    comes back clean, and the pushInsteadOf case comes back clean.
  - Other tests:
    - `test_web_merge` 10/10;
    - `test_web_merge_materialize` 62/62;
    - `test_no_unscoped_task_commit` 103/103;
    - the Step 3 fixture 14/14, its 3e loop now `--reverse`;
    - `check_links.py --build` PASSED.
  - Doc review round 18:
    - `skills/aitask-web-merge.md`: full review.
      - Fixes from the review:
        - the rejected-alternative sentence about a bare `git push` now
          states the behaviour instead (`pushDefault`, `pushRemote` and
          `push.default` are ignored);
        - "Otherwise the skill goes on" makes it clear that the data push
          does not follow a refusal;
        - "fix the cause" also covers an UNVERIFIABLE refusal.
      - Stamped level=ok, prose=ok, reader=not-run(not-beginner), claims=ok.
        The legacy `./ait git push` claim was checked as a bare
        `git push --quiet` (`task_git`, `_task_push_once`).
    - `workflows/claude-web.md`: claims re-checked, ok.
    - Result: all 5 pages current, `OPEN_FINDINGS:0`.

### Change Request 17 (2026-11-29 18:40)
- **Requested by user:** three review concerns, all confirmed.
  1. `metadata_verdict` excluded commits reachable from **any** pushurl tip.
     With two pushurls, `publish-main` published to the mirror that lacked
     the commit. Two `url` values with no pushurl had the same hole: a fetch
     reads only the first url, but a push writes to both.
  2. Step 6b's `./ait git push --batch` is a bare push from the data worktree.
     The worktrees share one config, so `remote.<r>.push` refspecs for main
     and aitask-data published a newer, unchecked, metadata-bearing main.
  3. `remote_branch_unreadable` printed the raw push URL, credential included.
- **Changes made:**
  - `push_endpoints <runner> <remote>`: lists each pushurl when any is set,
    else each url.
    - A remote with exactly one url and no pushurl is still read by its name,
      so every `remote.<r>.*` fetch setting is kept and existing reasons are
      unchanged.
    - Labels are positions (`@pushurl#2`, `@url#1`), never URLs.
    - The `|` separator is split at its first occurrence. A tab separator was
      tried first: IFS stripped the leading tab and every loop was skipped.
      The test suite caught it (30 failures).
    - Every loop now fails closed when it checked no endpoint
      (`no_endpoint_checked`).
    - A pushInsteadOf rewrite or a remote with no url is refused.
  - `metadata_verdict` checks each endpoint's unpublished first-parent range on
    its own. On one first-parent chain each unpublished set is the newest
    segment, so the longest list holds the others, and its trees are the ones
    read.
  - `cleanup` verifies code and task data at every endpoint, with suffixed
    reasons. The data-upstream resolution moved into `data_upstream`, which
    `publish-data` shares.
  - New verb `publish-data`: `task_git push <dremote> <sha>:<dmerge>`, which
    pushes only that ref.
    - Output: `PUBLISHED_DATA:` / `PUBLISH_DATA_FAILED:<rc>:…` /
      `PUBLISH_DATA_REFUSED:<reason>`.
    - In legacy mode it runs `publish-main`.
  - `SKILL.md`:
    - 6b uses `publish-data`. On a failure it runs `./ait git pull`, then
      retries once.
    - The 6c checks note the per-endpoint reads, and the KEPT warning, the
      unpack route and 3e use the new verbs.
  - `materialize-gates.md` manual finish uses `publish-main` and then
    `publish-data`.
  - Docs `skills/aitask-web-merge.md`: item 7, the manual finishes, the unpack
    route, and the "Before the web branch is deleted" evidence text and
    per-endpoint reasons.
- **Verification:**
  - `tests/test_web_merge_cleanup.sh` passes 122/122.
  - New case AC:
    - two pushurls in either order, where the mirror lacking the commit
      refuses the push and stays untouched;
    - two urls, where the second lacks the commit (control: `ls-remote` reads
      the first url, which holds it) and the push is refused, the second url
      untouched;
    - `cleanup` with a stale second url gives
      `KEPT:code_not_published:origin/main@url#2`;
    - an unreadable pushurl containing `SECRET-TOKEN` is reported as
      `@pushurl#1`, with the URL absent.
  - New case AD:
    - with push refspecs for both branches, `publish-data` pushes aitask-data
      only and main stays (control: a bare push from the data worktree
      publishes the unchecked main);
    - no data upstream gives `PUBLISH_DATA_REFUSED`;
    - a legacy clone's `publish-data` gives `PUBLISHED:origin|main|<sha>`.
  - Pre-fix control: an isolated copy with the CR16 `metadata_verdict` fails
    7 assertions: both multi-endpoint pushes go through and the URL is
    printed.
  - Other tests:
    - `test_web_merge` 10/10;
    - `test_web_merge_materialize` 62/62;
    - `test_no_unscoped_task_commit` 103/103;
    - the Step 3 fixture 14/14;
    - shellcheck clean (warnings);
    - `check_links.py --build` PASSED.
  - Doc review round 19:
    - `skills/aitask-web-merge.md`: full review. One prose fix: the
      parenthetical about `./ait git push` described a rejected alternative,
      and now states the behaviour ("no other ref, whatever push settings…").
      Stamped ok/ok/not-run(not-beginner)/ok.
    - `workflows/claude-web.md`: claims re-checked, ok.
    - Result: all 5 pages current, `OPEN_FINDINGS:0`.

### Change Request 18 (2026-11-29 19:20)
- **Requested by user:** three review concerns, all confirmed.
  1. A relative pushurl `mirror` that is also the name of a remote: the
     verification `git fetch mirror` read the remote, while
     `git push origin` wrote to the `./mirror` directory.
  2. `publish-data` accepted any `refs/heads/` upstream. A task-data branch
     tracking `origin/main` was published onto the primary branch,
     unchecked.
  3. `push.followTags=true` pushed a local annotated tag along with the
     scoped push (a follow-up concern, fixed here).
- **Changes made:**
  - `push_endpoints`:
    - A local-path value (no `://`, no `host:` before the first `/`) is made
      absolute against the runner's `rev-parse --show-toplevel`. A scratch
      check confirmed that git resolves a relative push URL against the
      pushing worktree's top level: from a subdirectory it wrote to the root's
      `mirror`, and from a linked worktree to that worktree's own `mirror`.
    - A `url.*.insteadOf` value matching such a path is refused
      (`url_rewrite_on_path:<remote>@<kind>#<n>`).
  - `publish-data` refuses an upstream equal to `refs/heads/<primary>`
    (`detect_primary_branch`) with `PUBLISH_DATA_REFUSED:target_is_primary:<remote>/<primary>`.
  - Both scoped pushes now run with `--no-follow-tags --no-recurse-submodules`.
  - `SKILL.md` 3e, 6a and 6b, the docs (item 7 and the cleanup evidence
    paragraph) and `--help` are updated to match.
- **Verification:**
  - `tests/test_web_merge_cleanup.sh` passes 131/131.
  - Case AC adds:
    - a relative `mirror` pushurl next to a remote named `mirror` that holds
      the commit (control: `ls-remote mirror` reads the named remote). The
      push is refused and the directory left untouched;
    - an insteadOf rewrite on a path, which is refused;
    - `push.followTags=true`, where the tag stays local (control: a plain push
      sends it).
  - Case AD adds a data upstream of `refs/heads/main`, which is refused with
    main untouched.
  - Pre-fix control: an isolated copy with the three changes reverted fails
    5 assertions:
    - the directory receives the push;
    - the insteadOf case comes back clean;
    - the tag is pushed;
    - the primary target is not refused. In that fixture the push then fails
      only because the histories are not a fast-forward.
  - Other tests:
    - `test_web_merge` 10/10;
    - `test_web_merge_materialize` 62/62;
    - `test_no_unscoped_task_commit` 103/103;
    - shellcheck clean;
    - `check_links.py --build` PASSED.
  - Doc review round 20:
    - `skills/aitask-web-merge.md`: full review. One prose fix: the repeated
      "whatever … says" became "It pushes no tag, even with `push.followTags`
      set". Stamped ok/ok/not-run(not-beginner)/ok.
    - `workflows/claude-web.md`: claims re-checked, ok.
    - Result: all 5 pages current, `OPEN_FINDINGS:0`.

### Change Request 19 (2026-11-29 19:50)
- **Requested by user:** one review concern, confirmed. The local-path rewrite
  guard had two holes:
  - it checked only the raw path, so a rule matching only the absolute form
    redirected the verification fetch;
  - it parsed `git config --get-regexp` by cutting at the first space, so a
    `<base>` containing a space hid its rule. That rule redirected the push.

  Both cases returned `PUBLISHED`.
- **Changes made:**
  - `push_endpoints` reads `git config -z --get-regexp '^url\..*\.insteadof$'`
    into a temp file (bash variables cannot hold NUL). It splits each record at
    its first newline (key, then value).
  - A config read that fails with an exit status other than 0 or 1 is refused
    with `rules_unreadable`.
  - A path endpoint is refused when any rule's value is a prefix of its raw
    **or** its absolute form.
  - The `SKILL.md` 3e wording now says "as written or made absolute".
- **Verification:**
  - `tests/test_web_merge_cleanup.sh` passes 135/135. Case AC adds:
    - a rule matching only `$L/mirror`, which is refused;
    - a rule whose base is `$ROOT/with space/m.git` (control: the plain
      listing shows the key split at its space), which is refused, with the
      directory untouched.
  - Pre-fix control: an isolated copy with the CR18 guard restored fails 3
    assertions:
    - the absolute-only rule gives `PUBLISHED`;
    - the directory receives the commit;
    - the space rule is not refused.
  - Other tests:
    - `test_web_merge` 10/10;
    - `test_web_merge_materialize` 62/62;
    - `test_no_unscoped_task_commit` 103/103;
    - shellcheck clean.
  - Doc review round 21: no page text changed. Claims re-checked for
    `skills/aitask-web-merge.md` and `workflows/claude-web.md`: ok (stamp-claims).
    All 5 pages current, `OPEN_FINDINGS:0`.

## Final Implementation Notes
- **Actual work done:** All 16 defects (sections A–F) are fixed.
  - **web-merge (A)**
    - Step 3 checks run in this order:
      - 3-pre-0: `destination` check;
      - 3-pre-1: refuse an open merge;
      - 3a: pull;
      - 3a-post-1: the `remote-tip` pin check;
      - 3a-post-2: the task-still-active check;
      - 3a-bis: skip when already merged;
      - 3b: classify a failed merge;
      - 3c: checked metadata removal;
      - 3d: `MERGE_HEAD`/ancestry backstop;
      - 3e: `unpublished-metadata`, which stops the whole run.
    - Step 4: `NOCHANGE` is fine, and the plan is copied through `copy-plan`.
    - Step 5: archival-stop backstop (exit-2 refusals vs. uncertain exit 1).
    - Step 6:
      - 6a: `publish-main`;
      - 6b: `publish-data`;
      - 6c: verified, leased `cleanup`;
      - 6e loops automatically only for "Process all".
    - `materialize-gates.md` "Abort this branch" now has both finish routes.
    - The verbs live in `aitask_web_merge.sh`:
      - `destination`, `remote-tip`, `marker-id`;
      - `copy-plan`, `unpublished-metadata`;
      - `publish-main`, `publish-data`, `cleanup`.
    - `tests/test_web_merge_cleanup.sh` (new, 135 assertions) covers them.
  - **Docs (B)**
    - `skills/aitask-web-merge.md` and `workflows/claude-web.md` rewritten to
      match: stop and re-run behaviour, manual finishes, "Before the web
      branch is deleted" with the reason table, and plan-file handling.
  - **pickweb (C)**
    - Stub runs `aitask_init_data.sh` before resolving the profile.
    - Template schema text corrected.
    - Done/orphaned tasks now point to `/aitask-pick <N>`.
    - Re-rendered for 3 agents, and the golden regenerated.
    - Docs page updated.
  - **task-workflow (D)**
    - Auto-select text fixed in `execution-profile-selection-auto.md`,
      `SKILL.md` and `profiles.md`.
    - Remote variants re-rendered for 3 agents.
    - Goldens `SKILL-{default,fast,remote}.md` regenerated.
  - **Cross-repo CLI (E/F)**
    - `ait update --project` allow-list enforced, with a `cross_disallowed`
      refusal before resolve.
    - Shared `project_unresolved_msg` at every resolver-NOT_FOUND site, plus
      the board text.
    - Help fixes in create, ls, find_by_file, query_files and project_resolve.
    - `--max-plans` is now required in `aitask_explain_context.sh`.
    - `ait projects` has a dedicated no-Python message.
    - Seed and aidocs text fixed.
    - Tests updated.
- **Deviations from plan:** The 19 review rounds (Change Requests 1–19
  above) moved most of the web-merge logic out of skill prose and into
  tested script verbs. The planned "push, then `git push origin --delete`"
  became `publish-main` / `publish-data` / `cleanup`, which check the
  remote's own refs:
  - at every push endpoint;
  - through exact-ref fetches into private refs;
  - under a `--force-with-lease` deletion.
  Archival proof is state-based: the task is archived on the remote as it
  stands now, which replaced an attempted commit-provenance/patch-id proof.
  A partial archive (exit 1) is report-and-stop with a manual recovery
  documented. The skill does no auto-repair, as planned.
- **Issues encountered:**
  - An index.lock on the first plan commit; a retry worked.
  - An external edit during the commit check (CR11), accepted and logged.
  - `test_no_unscoped_task_commit` flagged an unscoped `--amend` recipe,
    which is now path-scoped.
  - A tab-separated endpoint list was silently skipped by IFS whitespace
    stripping. The suite caught it, and every endpoint loop now fails
    closed on zero endpoints.
  - Several fixture mistakes, listed in the CRs.
- **Key decisions:**
  - Helpers report evidence lines (`KEPT:<reason>`, `METADATA_*`,
    `PUBLISH_*`) and the skill branches on them.
  - Nothing is trusted from tracking refs, `ls-remote` or `FETCH_HEAD`.
  - Endpoints are labelled by position, never by URL, because a URL can
    carry credentials.
  - Local-path endpoints are made absolute against the pushing worktree's
    top level, and an insteadOf rule matching either form is refused. Rules
    are read from NUL-delimited records.
  - Bundled (`old*.tar.zst`) archives need the documented unpack route.
- **Pre-phase evidence (verify_render_baseline)** was taken before any
  re-render. The render inputs equalled HEAD:
  `git diff --quiet HEAD -- .claude/skills/task-workflow/ .claude/skills/aitask-pickweb/ .claude/skills/aitask-pickrem/`
  printed `TEMPLATES_CLEAN`; no files were untracked (`untracked:[]`); and
  `./ait git diff --quiet HEAD -- aitasks/metadata/profiles/remote.yaml`
  printed `PROFILE_CLEAN`. Then
  `python .aitask-scripts/lib/skill_template.py walk-verify <entry SKILL.md.j2> aitasks/metadata/profiles/remote.yaml <agent> <repo_root>`
  ran (PY=`~/.aitask/venv/bin/python`):
  ```
  WALK_VERIFY aitask-pickweb claude rc=0
  WALK_VERIFY aitask-pickweb codex rc=0
  WALK_VERIFY aitask-pickweb opencode rc=0
  WALK_VERIFY aitask-pickrem claude rc=0
  WALK_VERIFY aitask-pickrem codex rc=0
  WALK_VERIFY aitask-pickrem opencode rc=0
  ```
  So the pre-existing remote-variant hunks were exactly a fresh render of the
  HEAD templates.
- **Post-phase evidence (fixture_webmerge_rerun):** the Step 3 fixture
  ("Step 3 fixture, current version" under Change Request 15, identical to
  the final script) passes 14/14. The archive exit-code shape was quoted from
  `aitask_archive.sh` in Pre-phase item 4 and post-phase notes:
  - guards before writes at L1202-1204;
  - folded deletions and the metadata update before the move at
    L491/L495/L498;
  - `mv` before `die` at L222/L559;
  - folded plans tracked but not printed at L648-668.
- **Final verification:**
  - `test_web_merge_cleanup` 135/135;
  - `test_web_merge` 10/10;
  - `test_web_merge_materialize` 62/62;
  - `test_no_unscoped_task_commit` 103/103;
  - the cross-repo CLI tests (per the earlier CRs);
  - shellcheck clean at warning level;
  - `check_links.py --build` PASSED.
- **Documentation review:** round 21 (the last full review was round 20).
  - `website/content/docs/skills/aitask-web-merge.md`: level=ok, prose=ok,
    reader=not-run(not-beginner), claims=ok, unresolved 0.
  - `website/content/docs/workflows/claude-web.md`: level=ok, prose=ok,
    reader=not-run(not-beginner), claims=ok, unresolved 0.
  - `website/content/docs/skills/aitask-pickweb.md`: level=ok, prose=ok,
    reader=not-run(not-beginner), claims=ok, unresolved 0.
  - `website/content/docs/commands/task-management.md`: level=ok, prose=ok,
    reader=not-run(not-beginner), claims=ok, unresolved 0.
  - `aidocs/framework/cross_repo_references.md`: level=findings:1,
    prose=ok, reader=not-run(untagged), claims=ok, unresolved 1. The
    finding is "no `depth` field", left as it is: `aidocs/` pages are
    contributor docs with no frontmatter level model.
  - No page was deleted or renamed.
- **Upstream defects identified:**
  - `.claude/skills/aitask-pickrem/SKILL.md:15` — the stub resolves the
    profile (`aitask_skill_resolve_profile.sh pickrem`) before task-data
    init. On a fresh branch-mode clone `default_profiles.pickrem` in
    `aitasks/metadata/` is not there yet. This is the same defect this task
    fixed for pickweb.
  - `website/content/docs/skills/aitask-pickrem.md:34` — says the profile is
    "Required, auto-selected". Profiles are resolved by
    `aitask_skill_resolve_profile.sh` (`--profile`, then `default_profiles`,
    then `default`), not auto-selected.
  - `.agents/skills/aitask-pickweb/SKILL.md:19`,
    `.opencode/skills/aitask-pickweb/SKILL.md:17`,
    `.opencode/commands/aitask-pickweb.md:16` — the non-Claude pickweb stubs
    still resolve the profile before `aitask_init_data.sh` (the port of this
    task's Claude stub fix).
