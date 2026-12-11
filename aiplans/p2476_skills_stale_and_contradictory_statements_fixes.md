---
Task: t2476_skills_stale_and_contradictory_statements_fixes.md
Base branch: main
Output branch: main
---

# Plan: t2476 — fix stale and contradictory statements in the smaller skills

## Context

A skills review (and a `/doctor prompt-audit` run) found 18 statements in
framework skills that are wrong against the code or contradict themselves. Each
fix is a local wording change. The goal: every item corrected against the code
it describes, with the settling script/line named in the Final Implementation
Notes. All edits are in the Claude Code tree (`.claude/skills/`). The `.agents/`
and `.opencode/` wrappers only delegate to these files and carry none of the
affected text (grep-checked), so no port tasks are needed for items 1–17.

The t2464 note's extra pointer (`task-workflow/auto-verification.md:65-66`,
stale `tmux_bootstrap.sh:158` / `monitor_app.py:84` references) is already gone
from the current tree — nothing to do.

Current-branch mode (profile `fast`). None of the files below is in the
session's pre-existing dirty set.

**Exception to "Claude tree only":** items 16–17 edit shared `task-workflow/`
sources that the headless `remote` prerenders render into six tracked files
(`{.claude,.opencode}/skills/task-workflow-remote-/` and
`.agents/skills/task-workflow-remote-codex-/` × `code-agent-commit-attribution.md`,
`plan-approved-stop.md`). Step 20 refreshes them in the same commit;
`aitask_skill_verify.sh:333` (headless prerender freshness) fails otherwise.

## Plan-review changes (user concerns, all verified)

1. Wrap publication (item 11): `./ait git push` is a bare `git push --quiet` from
   the data worktree (`lib/task_utils.sh:2179` `_task_push_once`), so a shared
   `remote.<r>.push` / `push.default=matching` can publish `main`, and in legacy
   mode the archive and code commits share `main`. Item 11 now publishes only
   the task-data ref via `aitask_web_merge.sh publish-data`
   (`aitask_web_merge.sh:499-530`), skips the push in legacy/unknown mode, and
   reports the real result in Step 5.
2. Headless renders (items 16–17): Step 20 added.
3. Human gate guidance (item 1): `aitask_gate_pass.sh:72` refuses gates without a
   file-touch `signal_target` (`plan_approved`, `gates.yaml:135-139`). Item 1 now
   splits the two cases.
4. QA red-green (item 6): the red-side run moves to a standalone scratch
   clone, in both the cycle text (`:37-40`) and the tier-e follow-through (`:44-47`).
   Round 2: the scratch tree is **not** linked to live task data
   (`data_symlinks.sh:307`); a red result needs a verified buggy baseline (fix
   commits in HEAD, clean revert, failure on the expected assertion), else it
   is unverified. QA finds fix commits with `git log --all`
   (`change-analysis.md:29`), so HEAD may not contain them.
7. Round 3: the QA red side uses a standalone scratch clone with `origin`
   removed. An unlinked worktree still resolves the live `.aitask-data` (rung 3).
   Step 20 renders into an isolated `git archive HEAD` copy, checks the six
   outputs against HEAD, and copies back only those six. Fifteen other prerenders
   were already dirty from another session.
6. Wrap push result (round 2): `PUBLISH_DATA_FAILED` → "push failed, publication
   unconfirmed" (multi-pushurl partial update); `PUBLISH_DATA_REFUSED` → refused
   before any push attempt.
5. Fold pagination (item 5): an inline single-select pagination rule replaces the
   reference to `related-task-discovery.md`, whose rule accumulates multi-selections.

## Implementation steps

1. **`ait gate pass` exists** (settled by `ait:353` → `aitask_gate_pass.sh`,
   the human's tool), but only for human gates with a file-touch
   `signal_target` (`aitask_gate_pass.sh:72` refuses the rest).
   - `aitask-run-gates/SKILL.md:68-69`: replace "Signal *creation* tooling …
     (t635_15); for now, surface the pending state and stop." with two cases,
     read from the gate's entry in `aitasks/metadata/gates.yaml`:
     - **has a `signal_target`** (e.g. `review_approved`, `merge_approved`):
       the human signs it with `ait gate pass <task-id> <gate>` — their
       command, never yours. Surface the pending state, name the command, stop.
     - **no `signal_target`** (attended-only, e.g. `plan_approved`): there is
       nothing to sign. Its pass is recorded only by the matching approval
       prompt of the task workflow (`/aitask-pick <id>` or `/aitask-resume <id>`
       re-enters it). Say so and stop.
   - `aitask-resume/SKILL.md.j2:110`: the same two-case correction, condensed
     to a pointer at the same rule.

2. **`aitask-run-gates/SKILL.md` retry knobs** (settled by
   `lib/gate_orchestrator.py:189,211,424` reading `max_retries` from the
   registry, and `aitask_run_gates.sh:14,34-46` reading `max_parallel_gates`
   from the profile).
   - `:42-44`: "runs the unlocked machine-gate verifiers in parallel within their
     retry budgets (`max_retries` per gate in `aitasks/metadata/gates.yaml`;
     `max_parallel_gates` from the active profile caps how many run at once)".
   - `:24-26` `--gate`: add "only when the user asks for it" — a force-run
     ignores the retry budget (`_force_one`, `gate_orchestrator.py:473`), so it
     is the user's call, not a retry loop the agent drives.

3. **`aitask-resume/SKILL.md.j2:13-15` vs `:98-100`.** Replace the "does not
   run gate verifiers … seed of the future orchestrator" sentence with the
   current fact: it does not re-derive resume logic, and it runs a gate only
   when `--gate <name>` asks, through the `aitask-run-gates` engine
   (`aitask_run_gates.sh`), never a second engine.

4. **`aitask-changelog/SKILL.md:85-93`** — add the two missing types: map
   `enhancement` → `### Improvements` (with `refactor`; recent releases
   v0.40–v0.43 use only `Improvements`), and state that `manual_verification`
   entries get no section — omit them (they record a verification, not a
   change; such tasks commit with `ait:` and normally never carry a `(tNN)`
   commit, `aitask_changelog.sh:27`).

5. **`aitask-fold/SKILL.md.j2:61`** — replace "same pattern as Step 1c" with a
   self-contained single-select rule, not a pointer to
   `related-task-discovery.md:71` (that rule accumulates multi-selections, but
   Step 2 picks one primary): 3 tasks per page plus a "Show more tasks" option
   while more remain, up to 4 on the last page. Selecting a task ends the
   prompt, and that task is the primary.

6. **`aitask-qa`**
   - `SKILL.md.j2:109` Notes: drop "it is read-only analysis"; say instead that
     it never claims or changes the task, and that the only path that writes
     code is Step 5b "Implement tests now" (writes and commits tests; `:67`).
   - `test-plan-proposal.md:37-40` (cycle) and `:44-47` (tier-e
     follow-through): the red side runs in a **standalone scratch clone**
     (recipe below — never a worktree of this repository),
     never in the shared checkout (a stash takes other sessions' edits, and a
     temporary revert exposes them to broken code and overlapping edits).
     Shape:
     - Use a **standalone scratch clone**, not a worktree of this repository.
       Even an unlinked linked worktree shares the repository and resolves the
       primary's live `.aitask-data` (`lib/task_utils.sh:97-125`, rung 3, pinned
       by `tests/test_task_git.sh` 13d). `--link-worktree` links it there
       explicitly (`lib/data_symlinks.sh:307`). So:
       ```bash
       red="<scratch>/qa-red"   # outside the repository
       git clone --quiet --no-hardlinks "$(git rev-parse --show-toplevel)" "$red"
       git -C "$red" remote remove origin       # nothing can push back to the live repo
       git -C "$red" checkout --quiet --detach "$(git rev-parse HEAD)"
       ```
       The clone has its own `.git` and no `.aitask-data`, so `./ait git` and
       task-writing helpers inside it operate on the clone alone. A test that
       needs task data builds scratch-owned fixtures there.
     - **Establish a verified buggy state** before trusting a red result. The
       fix commits come from Step 2b (`git log --all --grep`), so they may not be
       in HEAD:
       every fix commit must be an ancestor of HEAD
       (`git merge-base --is-ancestor <c> HEAD`), and
       `git revert --no-commit <fix commits, newest first>` in the scratch tree
       must apply without conflict. No commits, a commit not in HEAD, or a
       conflict → the red side is **unverified** (say which). Never improvise a
       baseline.
     - Copy the new test in and run it there. It counts as **red** only when it
       fails on the regression assertion the test was written for. A build
       error, import or setup failure, or any other assertion leaves it
       **unverified**. If it passes, the test does not catch the bug: report it.
     - Remove the scratch clone (`rm -rf "$red"`, a directory this run
       created). The green side runs in the normal checkout, which the red run
       never touches.
     - Report one of: verified (red on the expected assertion, green with the
       fix), does not catch the bug, or unverified (<reason>).
     The tier-e text "Offer to temporarily revert the fix … Restore the fix"
     becomes "Offer to run the red side in a standalone scratch clone, using
     the recipe in the red-green cycle above". Both places name the same
     recipe, and no wording in either says "worktree".

7. **`aitask-explorechat/SKILL.md:3-4`** — `user-invocable: true` is required:
   `aitask_codeagent.sh:658` launches it as the slash command
   `/aitask-explorechat`. Reword the description's ending from "Not a user task
   command." to "Launched by the chatlink gateway (user-invocable only so the
   gateway can start it as a slash command); not for direct use."

8. **`aitask-contribute/SKILL.md:301`** — make the count unambiguous against
   `:31` and the script (`aitask_contribute.sh:88` prints
   `AREA|name|path|desc|parent`; `:472` prints `AREA|name|dirs|desc`):
   "four fields after the `AREA` tag — name, path, description, parent — where
   framework mode has three: name, dirs, description".

9. **`aitask-add-model/SKILL.md:261,274`** — replace the line-number pin
   `aidocs/codeagents/claudecode_tools.md:5` with
   `aidocs/codeagents/claudecode_tools.md  (the **Model:** header line)`; replace
   "Broader audit: … — currently stale; where it disagrees with this list, this
   list is authoritative." with "Background: … records the original audit;
   where it disagrees with this list, this list is authoritative." (drop the
   time-relative claim).

10. **`aitask-audit-wrappers/SKILL.md:190-195`** output table — add every
    prefix the skill consumes (from `aitask_audit_wrappers.sh`):
    `HELPER:<basename>` (`:573`), `MISSING:<touchpoint>:<helper>` (`:599`),
    `FORBIDDEN:<touchpoint>:<helper>` and its `:unverified` form (`:590-592`),
    and the Phase 2 `WROTE:<touchpoint>:<helper>:<file>` (`:747`) beside the
    Phase 1 `WROTE:<path>`. Name the subcommand that emits each.

11. **`aitask-wrap/SKILL.md.j2` step 4e** — both pushes are unscoped. A bare
    `git push` publishes whatever `main` points at, including other sessions'
    local commits. `./ait git push` is a bare push from the data worktree
    (`task_utils.sh:2179`), so shared push config can publish `main` too. In
    legacy mode the archive and code commits share `main`. Replace 4e with
    publication of the task-data ref only:
    ```bash
    code_top=$(git rev-parse --show-toplevel) || code_top=""
    data_top=$(./ait git rev-parse --show-toplevel) || data_top=""
    if [ -n "$code_top" ] && [ -n "$data_top" ] && [ "$code_top" != "$data_top" ]; then
      ./.aitask-scripts/aitask_web_merge.sh publish-data
    else
      echo "PUSH_SKIPPED:no_separate_task_data_branch"
    fi
    ```
    (`./ait git` passes through to plain git in legacy mode, so equal toplevels
    mean the task data lives on the code branch. Never call `publish-data` there:
    in legacy mode it falls through to `publish-main`.) Parse:
    `PUBLISHED_DATA:<remote>|<branch>|<sha>` → pushed;
    `PUBLISH_DATA_REFUSED:<reason>` → refused **before any push attempt**,
    nothing sent (every refusal precedes the push at `aitask_web_merge.sh:522`);
    `PUBLISH_DATA_FAILED:<rc>:…` → **the push failed and publication is
    unconfirmed**: with several push URLs one endpoint may have been updated
    before another failed. Show git's output and never call it "not pushed";
    `PUSH_SKIPPED:` → nothing pushed, because the archive and code commits are
    on the code branch and publishing it is the user's call. Wrap never pushes
    the code commit. Step 5's summary replaces "Pushed to remote" with
    the actual result — "Task data: pushed to <remote>/<branch>" | "not pushed
    (refused: <reason>)" | "push failed, publication unconfirmed (<rc>)" | "not
    pushed (no separate task-data branch)" — and "Code commit: local — push
    when ready".

12. **`aitask-gate-template/SKILL.md:59-65`** "A verifier MUST" — settled by
    the scaffold (`:76-104`, never reads the task file) and
    `gate_orchestrator.py:296-313` `reconcile_terminal` (the engine appends the
    terminal block when the verifier did not). Rewrite the list as:
    run its check (reading the task file only when the check needs task
    context); write full output to `.aitask-gates/<task-id>/<gate>_<run-id>.log`;
    exit the code for its result. Keep the existing "MAY append its own terminal
    block (status MUST equal exit code)" paragraph — it already states the
    optional append the scaffold demonstrates.

13. **`aitask-reviewguide-import/SKILL.md:146`** — drop the hard-coded
    `bugs, code-smell, …` list; "Select the single best-fitting value from the
    `reviewtypes.txt` read above."

14. **`aitask-reviewguide-classify/SKILL.md:149`** — renumber item 7 → 6.

15. **`aitask-qa/SKILL.md.j2:110`** — delete the "(formerly Step 8b in
    task-workflow, now deprecated)" line (Step 8b is now Upstream Defect
    Follow-up, `task-workflow/SKILL.md:900`).

16. **`task-workflow/code-agent-commit-attribution.md:23`** — state the rule
    without a model name: the resolver trailer replaces the agent's own default
    `Co-Authored-By:` trailer, and no other coauthor trailer is added.

17. **`task-workflow/plan-approved-stop.md:18-20`** — keep the reason, drop the
    history: "Keeping the sequence in one file is deliberate: a caller that
    reproduced only the numbered steps would drop the gate recording above
    them, and a reference cannot drop a step the way a copy can."

18. **Stray `_skillrun_` render dirs.**
    - *Cause (found):* the board's agent-launch dialog writes a one-shot
      override profile `_skillrun_<pid>_<ms>` (`lib/agent_command_screen.py:1399`;
      `ait skillrun --profile-override` does the same,
      `aitask_skillrun.sh:191`). The stub renders that profile into
      `<skill>-_skillrun_<id>-/` dirs. The override YAML is pruned after 1 h
      (`_prune_stale_skillrun_overrides`, `:131`) or on exit, but the rendered
      dirs never are. This defect is already owned by **t1581** (Postponed),
      which documents this exact pair.
    - *Here:* remove the two orphaned dirs
      (`.claude/skills/aitask-pick-_skillrun_416236_1779701547729-/`,
      `.claude/skills/task-workflow-_skillrun_416236_1779701547729-/`) after
      confirming no `profiles/local/_skillrun_416236_1779701547729.yaml` exists.
      They are gitignored render output from 2026-05-25, so nothing gets committed.
      The pruning **mechanism** stays with t1581: automatic deletion is a
      separate decision (as with t2453 → t2478). Send t1581 a note that its
      reproduction pair is gone and must be seeded in its test.
    - *Investigate only:* whether rendered variants (`-default-`, `-fast-`,
      `-remote-`, …) can be kept out of the model's skill list without
      breaking stub dispatch. Stubs dispatch by **Read** of the rendered
      `SKILL.md`, not by skill name, so variants need not be listed. But the
      committed headless prerenders (`lib/headless_prerenders.sh:47-52`) and the
      codex/opencode trees need checking, plus Claude Code's
      `disable-model-invocation` semantics. Record the findings in the Final
      Implementation Notes and propose a follow-up task. Make no renderer change
      here: it would re-render every variant and every golden.

19. **Regenerate goldens in the same commit** (per
    `aidocs/framework/skill_authoring_conventions.md` "Regenerate goldens…"):
    `tests/golden/skills/{aitask-resume,aitask-fold,aitask-qa,aitask-wrap}/`
    (3 profiles × claude), `tests/golden/procs/aitask-qa/test-plan-proposal-default.md`,
    `tests/golden/procs/task-workflow/plan-approved-stop-{default,fast,remote}.md`
    Review each golden diff: it must contain only the edits above.
    **Regenerate these files by explicit path only, never by a sweep.**
    Another session has uncommitted edits in
    `task-workflow/{SKILL,crash-recovery,cross-repo-child-assignment,planning,workflow-end}.md`
    and their goldens. Those files and their goldens are not touched or
    committed here. A `test_skill_render_task_workflow.sh` failure on them is
    reported as that session's pending work, not fixed. The goldens this task
    owns (`plan-approved-stop-*`, `test-plan-proposal-default`, and the four
    entry skills') must all pass.

20. **Refresh the six committed headless prerenders from an isolated baseline.**
    Do not run the profile-wide in-place `aitask_skill_rerender.sh remote`. At
    planning time, 15 other tracked files in these prerender trees
    (`task-workflow-remote{,-codex}-/{SKILL,crash-recovery,cross-repo-child-assignment,planning,workflow-end}.md`)
    were already modified by another session's in-flight work. A post-render
    listing cannot separate those from this task's outputs, and the renderer
    could rewrite them. Instead:
    1. **Before writing:** record that the six targets are clean in the
       checkout — `git diff --quiet HEAD -- <six paths>` (stop if not: someone
       else owns pending edits there).
    2. **Isolated render:** `git archive HEAD | tar -x -C <scratch>/render`
       (a plain directory, not linked to this repo), copy in only this task's two
       edited sources (`task-workflow/code-agent-commit-attribution.md`,
       `task-workflow/plan-approved-stop.md`), then for each agent in
       `claude codex opencode` and each entry in `aitask-pickrem aitask-pickweb`:
       `python .aitask-scripts/lib/skill_template.py walk-write <scratch>/render/.claude/skills/<entry>/SKILL.md.j2 aitasks/metadata/profiles/remote.yaml <agent> <scratch>/render`
       (`skill_template.py:554`, explicit `<repo_root>`; the live profile is only read).
    3. **Verify against the baseline:** for each of the six, `diff` HEAD's
       committed copy against the scratch render. The difference must be exactly
       this task's source edit. Anything else means HEAD's prerender was already
       stale: stop and report, don't absorb it.
    4. Copy only the six scratch outputs into the checkout and commit them
       by path. The other 15 modified prerenders are never touched.
    5. `aitask_skill_verify.sh` runs over the whole tree, so the other session's
       dirty prerenders can still make it fail. Attribute each reported drift:
       a hit on the six must be zero, and a hit elsewhere is reported as
       pre-existing, not fixed.

Recorded as a finding, not fixed here (Final Implementation Notes → Step 8b):
the same unscoped `./ait git push` is used by task-workflow Step 9 ("Push after
archival") and other procedures, so they share item 11's push-config hazard.

## Verification

- `./.aitask-scripts/aitask_skill_verify.sh` — clean.
- `bash tests/test_skill_render_aitask_resume.sh`, `…_aitask_fold.sh`,
  `…_aitask_qa.sh`, `…_aitask_wrap.sh`, `tests/test_skill_render_task_workflow.sh` — all PASS.
- Grep for leftovers: `grep -rn "t635_15)\|seed of the future\|Step 1c\|formerly Step 8b\|Claude Opus 4.6\|t1380 Defect 1\|currently stale\|claudecode_tools.md:5" .claude/skills --include=*.md --include=*.j2` over tracked files (`git ls-files`) — no hits in the edited passages.
- Tests that mention nearby strings (`test_gate_cli_wiring.sh`, `test_gate_pass.sh`,
  `test_gate_orchestrator.sh`, `test_plan_approved_marker_contract.sh`,
  `test_resource_admission_stop.sh`, `test_no_unscoped_task_commit.sh`) — run, PASS.
- `ls -d .claude/skills/*_skillrun_*` — none.
- Wrap 4e probe: run the two `rev-parse --show-toplevel` lines here (branch
  mode) → toplevels differ; `aitask_web_merge.sh publish-data` is **not** run
  (no wrap in progress). Confirm by reading `cmd_publish_data` that the output
  tokens parsed in 4e match it.
- After Step 20: `git diff HEAD -- <six paths>` shows only this task's edits,
  and `git diff --stat` on the other 15 pre-modified prerenders is byte-identical
  to the snapshot taken before Step 20.

## Step 9

Current-branch mode: no merge. Commit code (`bug: … (t2476)`) by pathspec, plan
via `aitask_task_commit.sh`, then archive with `aitask_archive.sh 2476`.

## Risk

### Code-health risk: low
None identified.

(Edits are prose in skill files plus regenerated goldens and prerenders, each
diff reviewed in steps 19–20. No script changes. Wrap now calls the existing
`aitask_web_merge.sh publish-data` verb, as `aitask-web-merge/materialize-gates.md`
already does. That couples wrap to the verb's output tokens, which step 11 parses
and the verification step checks against `cmd_publish_data`.)

### Goal-achievement risk: low
None identified.

(Item 18's pruning mechanism is deliberately left to its existing owner t1581.
That is stated above, so it is visible at approval rather than being a coverage gap.)

## Post-Review Changes

### Change Request 1 (2026-12-11 10:05)
- **Requested by user:** three verified concerns — wrap mapped a failed toplevel lookup to `no_separate_task_data_branch` and claimed the archive was on the code branch; `aitask-run-gates` advertised `--gate` with `--dry-run` although the engine runs a forced gate before its dry-run check; the pending-human bullet still opened with "the reviewer creates the signal target".
- **Changes made:** wrap 4e emits `PUSH_SKIPPED:layout_unknown` on a failed lookup and makes no branch claim (Step 5 gained "not pushed (task-data layout unknown)"); run-gates makes the two flags mutually exclusive and stops with a message when both are given; the blanket sentence is removed, keeping the self-signing prohibition and the two `signal_target` cases.
- **Files affected:** `.claude/skills/aitask-wrap/SKILL.md.j2`, `.claude/skills/aitask-run-gates/SKILL.md`, wrap goldens (claude + codex).
- **Concern resolutions:** wrap page claims re-checked (still true); no other page touched.

### Change Request 2 (2026-12-11 10:20)
- **Requested by user:** wrap's pre-check cannot stop `publish-data` from falling back to `cmd_publish_main` when its own re-detection resolves `.` (reproduced by moving the data worktree after the check).
- **Changes made:** `aitask_web_merge.sh publish-data --data-only` — with no task-data worktree it refuses (`no_data_worktree`) instead of running `publish-main`; unknown arguments refused; unflagged behaviour unchanged. Wrap 4e calls it. Tests in `tests/test_web_merge_cleanup.sh` AD (legacy, present, moved-away + pre-fix control that publishes main, unknown arg).
- **Files affected:** `.aitask-scripts/aitask_web_merge.sh`, `tests/test_web_merge_cleanup.sh`, `.claude/skills/aitask-wrap/SKILL.md.j2`, wrap goldens.

### Change Request 3 (2026-12-11 10:35)
- **Requested by user:** under `--data-only`, `data_upstream` used whatever branch was checked out in `.aitask-data` (reproduced: `release` checked out → `PUBLISHED_DATA:origin|release|…`).
- **Changes made:** strict path runs `ait_data_dir_for_checkout` (`lib/data_symlinks.sh:189`: same repository, worktree root, `aitask-data` checked out) → `data_worktree_invalid:<check>`; the detected worktree must equal the validated dir → `data_worktree_mismatch`; after reading the upstream, source branch must be `aitask-data` (`data_branch_not_aitask_data:`) and target `refs/heads/aitask-data` (`data_upstream_not_aitask_data:` — stricter than the framework, which leaves a non-standard upstream alone). Tests: wrong branch, wrong upstream (each with an unflagged control that publishes), foreign-repo data dir. 151/151 pass.
- **Files affected:** `.aitask-scripts/aitask_web_merge.sh`, `tests/test_web_merge_cleanup.sh`, `.claude/skills/aitask-wrap/SKILL.md.j2`, wrap goldens.

## Final Implementation Notes
- **Actual work done:** all 18 items as planned. Settling code per item:
  1. `ait:353` → `aitask_gate_pass.sh:72` (refuses gates without a file-touch `signal_target`; `gates.yaml` `plan_approved` has none).
  2. `lib/gate_orchestrator.py` `max_retries` reads + `_force_one` (budget ignored); `aitask_run_gates.sh` reads `max_parallel_gates`.
  3. `aitask-resume` runs a gate only via `--gate` through `aitask_run_gates.sh`.
  4. changelog: `enhancement`/`refactor` → `### Improvements`; `manual_verification` omitted (`ait:` commits, `aitask_changelog.sh:27` greps `(tNN)`).
  5. fold Step 2: inline single-select pagination (3 + "Show more", 4 on last page).
  6. qa Notes (Step 5b is the only code-writing path) + `test-plan-proposal.md` red side in a standalone scratch clone with `origin` removed, verified buggy state (`merge-base --is-ancestor`, clean `revert --no-commit`), red only on the expected assertion; an unlinked worktree still resolves the live `.aitask-data` (`lib/task_utils.sh` rung 3, `tests/test_task_git.sh` 13d).
  7. explorechat: `aitask_codeagent.sh:658` launches `/aitask-explorechat`.
  8. contribute: `aitask_contribute.sh:88` (`AREA|name|path|desc|parent`) vs `:472` (`AREA|name|dirs|desc`).
  9. add-model: line pin → "**Model:** header line"; time-relative "currently stale" dropped.
  10. audit-wrappers: output table with "Emitted by" column from `aitask_audit_wrappers.sh` (`:573`, `:590-599`, `:747`).
  11. wrap 4e: task-data-only publication via `aitask_web_merge.sh publish-data --data-only`; code commit never pushed; three-way layout decision; real push result in Step 5.
  12. gate-template MUST list vs scaffold (`:76-104`) and `gate_orchestrator.py` `reconcile_terminal`.
  13–15. reviewguide-import reads `reviewtypes.txt`; classify item renumbered; qa "formerly Step 8b" deleted (Step 8b is Upstream Defect Follow-up).
  16–17. `code-agent-commit-attribution.md` model-free rule; `plan-approved-stop.md` reason kept, history dropped — six headless prerenders refreshed from an isolated `git archive HEAD` render (diff vs HEAD = only these edits; the other 15 dirty prerenders hashed identical before/after).
  18. Two orphaned `_skillrun_416236_1779701547729-` dirs deleted (gitignored, no source YAML). Mechanism stays with t1581; note sent (`NOTE_APPENDED:2026-12-11T09:53:48Z.3010f61da10bcd205a752e91`, `LIVE_NONE:unlocked`).
- **Deviations from plan:** website pages `skills/aitask-wrap.md` (push wording) and `skills/aitask-qa.md` ("read-only", red-run location) repeated corrected statements and were updated. Wrap's codex goldens also needed regeneration (wrap keeps per-agent goldens). Review rounds added the `publish-data --data-only` publisher mode and run-gates flag exclusivity (Change Requests 1–3).
- **Issues encountered:** a transient `aitask_skill_verify.sh` failure was caused by a concurrent session's `_t777_4_test_*` stub dirs; re-run clean. I skipped the doc-review "mark presented" step once; the commit check refused and the approval prompt was re-issued.
- **Key decisions:** goldens and prerenders regenerated by explicit path only (another session has pending edits in five `task-workflow` files, their goldens and 15 prerenders — untouched). `--data-only` refuses a non-`aitask-data` upstream although the framework tolerates one.
- **Item 18 investigation (hiding rendered variants):** per Claude Code docs (code.claude.com/docs/en/skills), `disable-model-invocation: true` removes a skill's description from the model's context while keeping `/name`; `user-invocable: false` hides it from the `/` menu only, description stays in context. The combination and whether Read-by-path still works are undocumented. Stubs dispatch by Read of the rendered `SKILL.md`, so `disable-model-invocation: true` in rendered variants is the candidate; it must be verified by a stub dispatch test, and the committed headless prerenders and codex/opencode trees checked. Proposed as a follow-up, no renderer change here.
- **Documentation review:** `website/content/docs/skills/aitask-wrap.md` — level=ok prose=ok reader=not-run(not-beginner) claims=ok (basis: wrap `SKILL.md.j2`, `aitask_web_merge.sh`); `website/content/docs/skills/aitask-qa.md` — level=ok prose=ok reader=not-run(not-beginner) claims=ok (basis: qa `SKILL.md.j2`, `test-plan-proposal.md`). No unresolved findings. Three `aidocs/benchmarks/monitor_cpu/*` paths excluded from scope by the user (another session's work).
- **Upstream defects identified:**
  - `.aitask-scripts/lib/gate_orchestrator.py:420 — Engine.run() returns through _force_one(gate) before the dry_run check at :446, so --gate with --dry-run runs the verifier and appends to the ledger`
  - `.claude/skills/task-workflow/crash-recovery.md:167 — unscoped ./ait git push (a bare push from the data worktree; a shared remote.<r>.push or push.default=matching publishes main); same pattern in plan-approved-stop.md:136, task-data-push.md:30 and Step 9's post-archival push`
