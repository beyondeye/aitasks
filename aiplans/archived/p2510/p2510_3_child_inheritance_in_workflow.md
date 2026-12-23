---
Task: t2510_3_child_inheritance_in_workflow.md
Parent Task: aitasks/t2510_parent_integration_branch_for_child_tasks.md
Sibling Tasks: aitasks/t2510/t2510_*_*.md
Archived Sibling Plans: aiplans/archived/p2510/p2510_*_*.md
Base branch: main
Output branch: main
plan_verified:
  - claudecode/opus5_5 @ 2026-12-21 18:10
---

# t2510_3 — child inheritance in workflow

## Context

A child of an integration parent must take the parent's integration branch as
base and output, whatever the profile says. It works in the parent's
integration worktree (shared, the default) or in its own worktree cut from that
branch (own). It keeps that mode on every later pick, gets an advisory
sibling-concurrency warning, follows the cut-state rule in the drift check, and
runs manual verification in the integration worktree. The externalize helper
gets the integration flags. Design source:
`aiplans/p2510_parent_integration_branch_for_child_tasks.md`.

Everything stays behind `AIT_INTEGRATION_PREVIEW=1`. With it unset the resolver
answers `NONE`, and every new hook falls through to today's flow.

**Existing contracts used** (t2510_1, t2510_2):
- `aitask_integration.sh resolve <id>` →
  `NONE | INTEGRATION:<branch>|<base>|<target>|parent=<N>|worktree=<rel>|cut=<yes|no>|wt=<STATE>|landing=<none|intent|landed>|found=<path>`.
  Only `wt=USABLE` licenses work there.
- `ensure <parent>`, `active-children <parent> [--exclude <c>]` and the
  `count_dirty` / `owned_worktree_state` internals.

Line numbers in the task have drifted, so everything is located by heading.

## Scope

| item | where | blocks t2510_3? |
|---|---|---|
| Inheritance, modes, re-pick restore, sibling warning, cut-state drift refs, MV directory, externalize flags, shared Step 9 route, abort/archival guards, repair marker (open/closed + strict parse), attended-Codex restriction | **this child** | — |
| `ait gates run --fresh-attempt` (every machine gate re-run once per attempt, bypassing cached passes, budgets and the stuck heuristic; per-attempt verdict line) | **new prerequisite child** (expected id t2510_12, captured from the create output): independent, orchestrator-only, reusable | **Yes, deliberately.** It is a genuine prerequisite and lands first. Today the orchestrator ignores an unknown trailing flag (it prints `No gates declared` and exits 0), so no interim compatibility branch is safe. t2510_3 gets it as a dependency, its plan is approved and deferred ("Approve and stop here"), and it is re-picked once the prerequisite is archived. t2510_9 (activation) also depends on it. |
| Automated interrupted-repair recovery (selection UI, confirmed marker reset, marker history) | **hardening follow-up** (Step 8c) | **No.** Meanwhile an `open` / `ambiguous` marker gives a safe in-flight stop with manual instructions. |
| Checkout-aware attended-Codex approvals (`approval.py` binds the original checkout; `foreign_project`) | **dependency follow-up** (Step 8c); t2510_9 depends on it | **No.** This child refuses integration children under attended Codex. |
| Renewed `plan_approved` receipt after an older pass (`settled` → `not_recorded`) | **follow-up** (general defect, not integration-specific) | **No.** It only matters under attended Codex, which is refused here. |
| `gate_ledger.code_digest` blind spots (quoted untracked paths, unreadable files, binary diffs) | **follow-up** (affects human-gate staleness; needs a witness migration) | **No.** This child no longer uses a digest. |

## Invariants (preserved by the steps below)

1. **Preview isolation.** Every hook falls through unchanged on `NONE` with no
   repair marker. `plan-approved-stop.md`, `parallel-admission.md` and
   `resource-admission.md` keep their behaviour.
2. **Parent declaration wins.** Base = output = the integration branch. The
   mode comes from the plan header once written. A header or resolver
   disagreement stops; the workflow never picks a side.
3. **Workspace ownership.** Work, verification, commits and recovery happen
   only with a fresh `AGREE` + `cut=yes` + `wt=USABLE` + `landing=none`.
   `ensure` is called only in Step 7. A parent's worktree is never torn down by
   a child, including on a branch-name collision.
4. **No sibling commits.** Every named path goes through `":(literal)<path>"`.
   Repairs are an explicit `repair_paths` list. Unclaimed dirty paths are never
   staged.
5. **No lost repairs.** A durable local marker brackets every repair. While it
   is `open` / `ambiguous`, nothing archives, aborts (the guard is the abort's
   first action), releases the lock or re-plans.
6. **Fresh verification.** A shared child archives only after a passing
   attempt that ran every machine gate (or the configured legacy build) in the
   integration worktree, with no uncommitted repair, and while the
   integration branch still points at the revision captured immediately before
   that attempt.
7. **Bounded rounds.** One counter, `verify_round`, is checked **before** each
   round is authorized (≥3 → "Keep fixing — 3 more" / stop; headless: stop).
8. **Attended Codex refused** for integration children until the
   checkout-aware dependency lands.

### Pre-phase (risk mitigations)

1. [baseline_workflow_tests] Before editing, record the pass/fail sets of:
   - `test_task_workflow_reentry_drift.sh`
   - `test_skill_render_task_workflow.sh`
   - `test_plan_externalize.sh`
   - `test_integration_resolver.sh`
   - `test_gate_plan_approval_transitions.sh`
   - `test_gate_codex_approvals.sh`
   - `test_parallel_admission_preflight.sh`

   Save them to the scratchpad. t2510_2 reports 4 pre-existing reentry-drift
   failures. After implementation, no new failing assertion is allowed.

## Implementation steps

### 0. Create the prerequisite child, then defer this one (this session)

This runs after plan approval and before the Checkpoint's post-plan action:

1. Create the child:
   ```bash
   ./.aitask-scripts/aitask_create.sh --batch --parent 2510 --name fresh_attempt_gate_verification --type feature --priority high --effort medium --no-sibling-dep --commit --desc-file - <<'EOF'
   <body: the "Moved to the prerequisite child" section below>
   EOF
   ```
   - `--no-sibling-dep` keeps it from depending on t2510_11, which would form
     a cycle with t2510_9. `--commit` claims a real id.
   - Capture the **actual** id from the output; the expected id is t2510_12.
     Every later step uses the captured id.
2. Add the dependency without dropping existing ones (`--deps` replaces the
   whole list). Re-read each task's `depends:` first, then:
   - t2510_3: currently `[t2510_2]` → `--deps 2510_2,<new>`;
   - t2510_9: currently `[t2510_8]` → `--deps 2510_8,<new>`.

   Use `aitask_update.sh --batch … --deps …`, then re-read both files to
   confirm the lists, and commit them with `aitask_task_commit.sh`.
3. At the Checkpoint, choose **"Approve and stop here"** (`stop_reason=deferred`):
   the plan is approved and kept, the task goes back to Ready, and it is
   re-picked after the prerequisite is archived. Steps 1–7 below are carried
   out on that re-pick.

### 1. `aitask_integration.sh`: read-only verbs plus the repair marker

The grammar goes in the header block and the dispatch lines in the `case`.
Every verb exits 2 on usage errors.

**`child-plan <child_id> [--approved]`** compares the resolver answer with the
child's plan header (`aiplans/p<N>/p<N>_<M>_*.md`) and, unless `--approved` is
given, with the task's `plan_approved_at`. It reads the header even with the
gate closed. Every plan today lacks the integration line, so they answer
`NONE`.

- Answers:
  - `NONE`: no declaration and no `Integration parent:` line.
  - `INTEGRATION:<FRESH|AGREE>|mode=<shared|own|->|branch=|base=|target=|parent=|worktree=|cut=|wt=|landing=|own=<ok|collision>|drift_base=<ref>|drift_output=<ref|->`.
    - `FRESH` = declared, and the plan is absent or the line is missing while
      the plan is unapproved.
    - `AGREE` = the line matches `parent=` and base = output = branch. The
      mode comes from the header:
      - shared: `Worktree:` = `worktree=` and `Branch:` = the branch;
      - own: `aiwork/<stem>` and `aitask/<stem>`.
  - `DISAGREE:<declaration_removed|declaration_added_after_approval|parent_changed|branch_changed|mode_unrecognised|branch_collision>|header=…|resolver=…`.
- `own=collision` ⇔ the branch is `aitask/<child stem>`.
- Drift refs:
  - `cut=no` → `drift_base=<base>`, plus `drift_output=<target>` when it
    differs.
  - `cut=yes` → `drift_base=<branch>`, `drift_output=-`.
- Exit 0 for every answer. Exit 1, with empty stdout, on a read or resolver
  error.

**`child-edits <child_id>`** →
`NONE | CHILD_EDITS:<none|started|unknown>|uncommitted=<n|unknown>|commits=<n|unknown>|repair=<none|open|closed|ambiguous>`.

- uncommitted: `count_dirty` when `wt=USABLE`; `0` when never created;
  otherwise `unknown`.
- commits: subjects ending `(t<id>)` in `refs/heads/<base>..refs/heads/<branch>`;
  `0` when `cut=no`.
- A marker that is `open` / `ambiguous` forces `started`.

**Repair marker.** The file is `<main root>/.aitask-gates/<id>/integration_repair`
(gitignored, local). That is the right scope: the repair edits it brackets are
local too.

- `repair-open <id>` requires a fresh `AGREE` with `mode=shared` and
  `wt=USABLE`.
  - It atomically writes (temporary file in the same directory, then `mv`)
    exactly `open <iso> <12-hex nonce> <branch> <worktree-rel>\n`, with
    validated fields that contain no whitespace.
  - It refuses (exit 1) if a marker is already `open` / `ambiguous`.
- `repair-close <id> (--commit <sha> | --no-change)` is valid only from
  `open`. It atomically rewrites the marker to `closed <iso> <sha|no-change>\n`.
  `--commit` requires a sha reachable from the integration branch.
- `repair-state <id>` → `REPAIR:none | open|<ts>|<nonce>|<branch>|<wt> | closed|<ts>|<sha> | ambiguous|<reason>`.
  - The parse is strict: one newline-terminated line that fully matches the
    grammar. Anything else (truncated, extra lines, a non-file at the path, an
    unreadable file) is `ambiguous`, never `none`.
  - It reads the file **regardless of the resolver answer**: it works with
    the gate closed or the declaration removed.

### 2. `aitask_gate.sh codex-attended`

A new read-only verb that exits with `codex_attended_approvals`'s status (0 =
attended, fail-closed). It reuses the existing predicate, adds a usage line,
and makes no other change.

### 3. Externalize helper: `--integration-parent <N> --integration-worktree shared|own`

In `.aitask-scripts/aitask_plan_externalize.sh`:

- The two flags require each other. Both are exclusive with `--base-branch*`,
  `--output-branch*`, `--worktree` and `--no-worktree`. `--profile` is still
  accepted, but its branch and worktree keys are ignored.
- After the `PLAN_EXISTS` short-circuit, it requires `IS_CHILD`,
  `PARENT_NUM == N` and `resolve` → `INTEGRATION:` with `parent=N`.
  - Otherwise it dies with `integration parent mismatch`.
  - `own` with `own=collision` also dies.
- The header gets:
  - `Base branch:` = `Output branch:` = the branch;
  - `Worktree:` / `Branch:` per mode;
  - a new `Integration parent: t<N>` line after `Output branch:`.
- `splice_header_branches` gains a 7th argument, `ip_claim`: `set:<v>`, `none`
  or empty. `--worktree` / `--no-worktree` pass `none`, which drops a stale
  line.

### 4. New procedure `.claude/skills/task-workflow/integration-child.md`

Every `child-plan` / `repair-state` call is captured in an `if` form. A
nonzero exit or unparseable output is a stop, never `NONE`.

- **`## Codex restriction`**: applies when `codex-attended` exits 0 (any
  nonzero other than 1 is treated as attended) **and** the task is an
  integration child or has an `open` / `ambiguous` marker.
  - A fresh claim (`previous_status` ≠ `Implementing`, no marker) →
    `## Stop before work`.
  - Otherwise → `## Evidence-preserving stop`.
  - The reason names the checkout-aware follow-up.
- **`## Stop before work`**: Lock Release, then `aitask_update.sh --batch <id>
  --status Ready --assigned-to ""`, which keeps any `plan_approved_at`. Then
  the task commit, `./ait git push`, and the Stopped banner with
  `outcome=ready`.
- **`## Evidence-preserving stop`**: the lock stays held, the status stays
  `Implementing`, and nothing is released, reverted, staged, committed or
  torn down. The Stopped banner says `outcome=in-flight` and carries the
  marker state and path, the branch and worktree, the `child-plan` answer, and
  **manual recovery**:
  1. In \<worktree\>, review the uncommitted edits.
  2. Commit this child's own paths with
     `git commit -m "<type>: … (t<id>)" -- ":(literal)<path>"…`.
  3. Run `aitask_integration.sh repair-close <id> --commit <sha>` (or
     `--no-change`). For an `ambiguous` marker, inspect it, then delete the
     marker file by hand.
  4. Re-pick.

  If the declaration was changed or removed, restore it first.
- **`## Entry`** is the first action from Step 5 (`is_child`) and from Re-entry
  Routing. The Step 5 route is the fresh / `PLAN` one; the Re-entry route is
  `IMPLEMENT` / `POSTIMPL`, run after branch and worktree resolution.
  1. Run `child-plan <id>` (with `--approved` on re-entry) and `repair-state`.
  2. `## Codex restriction`.
  3. A marker that is `open` / `ambiguous` → `## Evidence-preserving stop`,
     whatever the answer.
  4. `NONE` → return; today's flow continues.
  5. `DISAGREE` / `landing≠none`:
     - on Step 5 → `## Stop before work`, naming both sides;
     - on re-entry → `## Evidence-preserving stop`.
  6. On re-entry, also require `AGREE` with the header's worktree, and for
     `POSTIMPL` shared also `cut=yes` + `wt=USABLE`. Otherwise →
     `## Evidence-preserving stop` with the classifier remedies.
  7. Bind `integration`, set base = output = branch, and display "Parent
     t\<N\> declares integration branch \<b\>; using it as base and output",
     plus, when a profile sets `base_branch` / `output_branch`, "— the
     parent's declaration wins over profile '\<name\>'".
  8. The mode:
     - `AGREE` → the header's mode ("restored from the plan header — the
       profile's create_worktree is not consulted").
     - `FRESH` (Step 5 only):
       - `manual_verification` skips the choice;
       - Jinja on `create_worktree`: `true` → own (a collision → `## Stop
         before work`); `false` → shared; absent → `AskUserQuestion` "shared
         integration worktree" (first) / "separate worktree cut from it"
         (omitted on a collision).
  9. Set `worktree_path` and `<branch-flags>` =
     `[--profile …] --integration-parent <N> --integration-worktree <mode>`.
     On re-entry, set `integration_phase=resume`.
- **`## Checkpoint entry`** runs from planning.md's Checkpoint before "Determine
  effective post-plan action":
  - Run `child-plan <id>`. `FRESH` (a pre-written plan reached through
    `use_current` / `SKIP`) → `aitask_plan_externalize.sh <id> --force
    --internal "<plan_file>" <branch-flags>` (it must print `OVERWRITTEN:`),
    then commit; `child-plan` must now `AGREE`. `DISAGREE`, or a mode that
    differs from `integration_mode` → `## Stop before work`.
  - **Phase:** keep a carried `integration_phase`. Otherwise:
    `previous_status = Implementing` → `resume`; else a `plan_approved_at`
    marker → `deferred`; else `fresh`.
  - Then `## Sibling-concurrency warning`.
- **`## Sibling-concurrency warning`** is advisory: it never stops, approves or
  records.
  - Run `active-children <parent> --exclude <id>`. Exit 1 → "unknown, not
    none". `NONE` → return.
  - List the siblings and their modes, plus the `OVERLAP:` rows from the
    parallel-admission checker. `UNCHECKABLE` → "unknown" with the cause.
  - Both shared → name the shared worktree **and index**, the `DIRTY:` count,
    and the rule that every commit names its own paths.
  - **Switch offered** only when `integration_mode=shared`, `own=ok`, and,
    with `child-edits` called at that moment:
    - `fresh` → `commits=0` and `repair` none/closed (uncommitted paths belong
      to others);
    - `resume` / `deferred` → `CHILD_EDITS:none`.
  - Waiting is the Checkpoint's existing **"Approve and stop here"**
    (`stop_reason=deferred`). On resume, "Back to plan approval" returns to
    the Checkpoint with the phase kept.
  - Headless → display only.
  - Otherwise `AskUserQuestion` (only when there is more than one option):
    - fresh / deferred: "Continue to plan approval" / "Use a separate child
      worktree";
    - resume: "Continue" / "Back to plan approval" / "Use a separate child
      worktree".
  - **Switch** → externalize `--force --internal` with `own`, commit, then
    update the mode, path and flags. No edits are moved. Then the return:
    - **fresh / deferred:** continue to the Checkpoint's approval prompt,
      which approves the switched header.
    - **resume:** the switch, and "Back to plan approval", go to planning.md's
      **Checkpoint** with `integration_phase=resume` kept. Its approval prompt
      is the **renewed approval required before any fork**: "Start
      implementation" → Step 7 (whose pre-ensure check compares against this
      newly approved header), or "Approve and stop here" → a deferred stop.
      An `IMPLEMENT` re-entry never reaches Step 7 after a switch without
      this approval.
- **`## Step 7 fork`** replaces the generic worktree block:
  1. `child-plan --approved` must `AGREE` with the approved `parent` /
     `branch` / `mode`; otherwise `## Evidence-preserving stop` ("the
     declaration changed after approval").
  2. `ensure <parent>`: `CREATED|EXISTS` + `DATA` → continue
     (`NOT_INITIALIZED` → warn). `NOT_INTEGRATION`, `REFUSED <code>` (show the
     stderr recovery) or exit 2 → stop.
  3. `child-plan --approved` again: same identity, plus `cut=yes` and
     `wt=USABLE`.
  4. Shared → work in `<main root>/<worktree=>`.
  5. Own → the generic reuse check, then `git worktree add -b aitask/<name>
     "$worktree_path" "$integration_branch"`, then `aitask_init_data.sh
     --link-worktree`.
- **`## Step 8 commit`**:
  - Run `git status` / `git diff --stat` / the guarded commit in the Step 7
    directory, with every named path as `":(literal)<path>"` in `git add --`
    and `git commit -F - --`. The full literal form of Step 8's guarded block
    is shown.
  - Never stage a path you did not change. Plan and task commits stay at the
    main root.
  - Step 8e `REV` in shared mode: `--rev <integration branch>`.
- **`## Step 9 verification (shared)`** (every route into Step 9; no merge and
  no reservation):
  1. Fresh `child-plan --approved` → `AGREE`, `mode=shared`, the same identity,
     `cut=yes`, `wt=USABLE`, `landing=none`, and `repair-state` none/closed.
     Otherwise → `## Evidence-preserving stop`. Never call `ensure`.
     `verification_dir` = `<main root>/<worktree=>`.
  2. `DIRTY:` > 0 → "the verdict also covers uncommitted work this child does
     not own": "Verify anyway" / "Stop in flight" (headless: verify, and note
     it).
  3. One attempt, with `verification_dir` as cwd:
     - **Immediately before the attempt**, record
       `V_attempt=$(git rev-parse refs/heads/<integration branch>)`; a failure
       → stop in flight. This is the revision the attempt verifies, and a
       commit landing *during* the attempt is therefore detected later.
     - `if ga_out="$(./ait gates run <id> --fresh-attempt)"; then ga_rc=0; else ga_rc=$?; fi`
       (the prerequisite has landed, so the flag exists).
     - Bind the single last `ATTEMPT:` line. A missing line is
       infrastructure (stop in flight), which also covers an orchestrator
       without the flag.
     - `set=empty` → `build-verification.md` §1's block, classified by §2–§5
       and §7 only (§6's internal loop is not used).
  4. Outcomes, terminal rows first:

     | outcome | then |
     |---|---|
     | `verdict=error`, `ga_rc≠0`, missing or duplicate `ATTEMPT:`, build §2 | stop in flight (Task-Data Push, Step 9b, `in-flight` banner) |
     | `verdict=pending` | stop in flight, naming the gates |
     | pass (`verdict=pass`, or `set=empty` with build pass/skip/none) and `repair_paths` empty | **post-pass phase** |
     | `fail` caused by this task | `### Authorize round` → `### Begin repair` → fix, recording `repair_paths` → `### Repair paths` → `## Step 8 commit` with exactly that list → `repair-close --commit <sha>` (empty list: `--no-change`). On a successful close, **clear `repair_paths`** → step 1. A failed close keeps `repair_paths` and stops in flight |
     | gate `fail`, all pre-existing | `./ait gate fail … --reason` per gate, plus a note. **No archival.** "Retry after fixing the cause outside this child" (`### Authorize round` → 1) / "Defer — keep in-flight" (headless: defer) |
     | legacy build `fail`, pre-existing | a "Build verification" note → archival |

  - **Post-pass phase:**
    0. The passing attempt's `V_attempt` is the verified revision (it is not
       re-sampled after the attempt).
    1. Plain `./ait gates run <id>` once, with Step 9's existing per-line
       human/procedure handling. The procedure skills run in
       `verification_dir`.
    2. At a procedure's **first actual destination write** (after its own
       applicability checks; for docs, the first "unchanged" row of
       `### 5. Apply`): `### Authorize round` → `### Begin repair`. The files
       written then join `repair_paths` → filter → Step 8 → `repair-close`
       (empty: `--no-change`). On a successful close, **clear `repair_paths`**
       → step 1. A failed close keeps it and stops in flight.
       A procedure that writes nothing triggers nothing.
    3. **Before every archive-script run** (the first, and each one after a
       resolution), `git rev-parse refs/heads/<branch>` must equal `V_attempt`.
       If it differs (a sibling's commit landed after the verification) →
       `### Authorize round` → step 1. A failed `rev-parse` → stop in flight.
    4. Archive script. On `GATE_PENDING`, "Resolve now & archive" is allowed
       only for human/procedure gates; any file written follows rule 2. A
       listed machine gate → `### Authorize round` → step 1.
    - **Accepted residual:** a sibling's *uncommitted* edits made after the
      passing attempt are not detected. They are not on the branch, not this
      child's, and the next landing child's own verification covers them. The
      `code_digest` follow-up records the stronger option.
  - **`### Authorize round`:** `verify_round >= 3` → "Keep fixing — 3 more
    rounds" (reset to 0) / "Stop in flight" (headless: stop). Otherwise
    `verify_round += 1`. Step 1 is never re-entered after round 0 except
    through here.
  - **`### Begin repair`:** `repair-open`, confirmed by `repair-state` → `open`
    with the same nonce. Otherwise stop in flight before writing.
  - **`### Repair paths`:** keep a path only if it is inside
    `verification_dir`, not under `.aitask-gates/` / `aitasks/` / `aiplans/` /
    `.aitask-data/`, `git check-ignore -q -- <path>` exits 1, and
    `git status --porcelain -z -- ":(literal)<path>"` is non-empty. List the
    dropped paths.
  - Nothing is cleaned up: the worktree and branch belong to the parent.
- **`## Step 9 (own)`:** the merge into the integration branch is t2510_4's.
  Until then the broker answers `PREFLIGHT_FOREIGN_WORKTREE`, and the task
  stays in flight. Say so.
- **`## Early archival guard`** (Step 3 Check 4 `ALL_PASS`, before the review
  hold, `is_child`): run `repair-state` and `child-plan --approved`. An `open`
  / `ambiguous` marker, or any non-`NONE` answer → no offer, continue to
  Check 5. `NONE` with marker none/closed → Check 4 unchanged.
- **`## Abort guard`**: task-abort's **first action**, for `is_child` tasks,
  before the plan question, the lock release, the approval re-open and the
  status revert. Run `repair-state`. If it is `open` / `ambiguous` → do not
  abort: go to `## Evidence-preserving stop`, which keeps the lock, the status
  and the worktree and prints the manual recovery. Otherwise return, and the
  abort continues.
- **`## Abort scope`** (still at task-abort's worktree cleanup, `is_child`):
  run `child-plan --approved`. The teardown runs only on `NONE`, or on `AGREE`
  own with `own=ok`. Every other case skips it, keeps the worktree and reports
  why.
- **`## Manual verification`** (MV §0): `resolve` only.
  - `NONE` → unset.
  - `cut=no` → `## Stop before work` ("verify after a code child landed
    work").
  - `wt≠USABLE` → `## Stop before work`, naming `wt=` / `found=`.
  - Otherwise `verification_dir` = the worktree; warn on dirty paths.

### 5. Hook lines (each falls through on `NONE` with no marker)

- `SKILL.md`:
  - Context Requirements: `integration`, `integration_mode`,
    `integration_phase`.
  - Check 3: one sentence (an integration child's checklist runs in the
    integration worktree).
  - Check 4: `## Early archival guard`.
  - Step 5: first bullet, `## Entry`.
  - Re-entry Routing, after the worktree intent: `## Entry` (re-entry). Then
    `IMPLEMENT` → the sibling warning (`resume`) before the drift check, and
    `POSTIMPL` shared → skip Merge-Target Sync → Step 9.
  - Step 7: `## Step 7 fork`.
  - Step 8: `## Step 8 commit`, plus the 8e `REV`.
  - Step 9: shared → `## Step 9 verification (shared)`; own →
    `## Step 9 (own)`.
  - The Procedures inventory.
- `planning.md`:
  - Checkpoint → `## Checkpoint entry` first.
  - Save Plan → one sentence on the integration `<branch-flags>`.
- `remote-drift-check.md` step 2, for every child task, whichever caller:
  `child-plan --approved` → `NONE` gives today's flow; `AGREE` gives a base
  pass on `drift_base` plus an `--unsynced` pass on `drift_output` when it is
  not `-` (bound with `IFS='|' read`). Anything else is an incomplete run.
- `merge-target-sync.md`: an input note (own child: the branch is cut by
  construction; a shared child never reaches it).
- `manual-verification.md`: a new §0, then "Look in: \<dir\>" on every human
  item.
- `auto-verification.md`: a `verification_dir` input; checks run in
  `( cd "$verification_dir" && … )`.
- `plan-externalization.md`: a `<branch-flags>` bullet.
- `task-abort.md`: `## Abort guard` as the first bullet (before
  "Ask about plan file"), and `## Abort scope` before the worktree cleanup.
- `plan-approved-stop.md`: a Notes bullet only (on resume, the parent worktree
  exists and is never removed). The table and recording are unchanged.

### 6. Tests

The integration fixture is shared: the `tests/test_integration_resolver.sh`
helpers (`mk_repo`, `parent`, `child`, `plan`, `pdecl`, `run_int`,
`run_int_off`) are extracted into `tests/lib/integration_fixture.sh`, and the
resolver test sources it unchanged. The parent has `base=dev` and
`target=main`.

**New `tests/test_task_workflow_integration.sh`** is behavioural throughout,
on the real helpers. It uses file-backed counters if it uses subshells.

- **`child-plan`:**
  - `NONE` (undeclared; gate closed without the line);
  - `FRESH` (no plan; pre-written plan without the line);
  - `AGREE` shared and own (after externalizing);
  - every `DISAGREE` reason, including `branch_changed` between approval and
    Step 7;
  - `own=collision`;
  - the drift refs: `dev`+`main` at `cut=no`, then the branch alone after
    `ensure`.
- **Externalize:**
  - shared and own headers;
  - gate closed → dies;
  - the no-flag header is byte-identical to an undeclared parent's;
  - mismatch dies; own+collision dies;
  - the shared→own splice; `--no-worktree` drops the line; exclusive flags
    die.
- **Re-pick restore:**
  - own and shared plans, reverted to Ready with `plan_approved_at` →
    `AGREE <mode>`;
  - `child-edits` evidence: `none` (fresh, no siblings); a fresh child with a
    dirty sibling → `commits=0`, `repair=none` (the switch is offered by the
    fresh rule);
  - a reclaimed `Implementing` child with its own uncommitted edit →
    `started` (the resume rule: no switch).
- **Abort collision:** the parent's `integration_branch: aitask/t5_1_c1`,
  plus an untracked sibling file → `AGREE shared`, `own=collision`; the
  documented abort-scope decision skips the teardown. Control: a bare
  `remove t5_1_c1 --force` destroys the worktree.
- **Repair marker:**
  - lifecycle `none → open → closed → open`;
  - refusals: open over open, close from none, close with an unreachable sha,
    open with `wt≠USABLE`, open with a whitespace path;
  - the strict parse → `ambiguous` for a truncated line, a missing newline,
    two lines, a bad sha, a directory at the path and an unreadable file
    (skipped as root);
  - `repair-state` with the gate closed and with the declaration removed
    still reports `open`;
  - `child-edits` → `started` on open/ambiguous;
  - the gate ledger is byte-identical across every marker operation.
- **Evidence-preserving routes:** an `open` marker combined with each of:
  declaration removed, branch changed, gate closed, worktree STALE (moved, or
  swapped repository), and `PATH_EXISTS` (the resolver fixture's
  construction).
  - The helper answers drive the documented decision to the
    evidence-preserving stop.
  - After its commands: status `Implementing`, lock held, marker
    byte-identical, nothing staged, no new commit, worktree present.
- **Literal paths:** `[id].md` and `i.md` both modified.
  - Control: the plain pathspec selects both.
  - The documented `":(literal)[id].md"` filter and commit land only
    `[id].md`; `i.md` stays dirty.
- **Repair filter:** a docs-procedure lifecycle with `.aitask-gates/` drafts,
  `.base`, `.reader_budget`, a new page, an edited page and an unchanged
  page.
  - The filter keeps exactly the two real pages, and the literal commit lands
    them.
  - Control: the unfiltered list is refused by the guarded commit.
- **Shared verification:**
  - an ungated `verify_build: test -f integ_only.txt` passes in the worktree
    and fails at the main root;
  - a failing check → `fail`;
  - one `aitask_run_project_command.sh` call runs the command exactly once;
  - a repair committed with `repair_paths` while a sibling edits a clean file
    lands only the repair;
  - Gated cases run through the real `--fresh-attempt`, which exists
    because the prerequisite landed:
    - a stale downstream pass is re-run;
    - a repair that breaks a passing predecessor is caught;
    - `set=empty` hands off to the failing legacy build.
- **Archival decisions** through the real verbs:
  - a gated child with a recorded `fail` → `archive-ready` `BLOCKED:<g>`, and
    `aitask_archive.sh` gives `GATE_PENDING`;
  - an ungated child → `NO_GATES` and it archives;
  - the early-archival fixture: approvals seeded, `ALL_PASS`, `review-hold`
    exits 1, but the guard's `child-plan` → `AGREE`, so no offer; also with an
    `open` marker on a `NONE` answer;
  - `resume-point` variants: `PLAN` (no approvals), `IMPLEMENT` (plan only),
    `POSTIMPL` (both).
- **Retry bound:** a small executable model of `### Authorize round` (sharing
  the pinned constant 3) with a verifier that passes only after the 3rd
  repair. Repairs 1–3 are authorized and verified, and the 4th verify passes
  with no prompt. An always-failing verifier → a prompt after the 3rd
  verified repair.
- **Codex restriction:** `aitask_gate.sh codex-attended` exits 0 with
  `CODEX_THREAD_ID` plus a scratch registration, and 1 without either (the
  fixtures of `test_gate_codex_approvals.sh`).
- **MV directory:** a file only on the integration branch exists under the
  worktree and not in the main checkout.
- **Ordering pins (the only prose pins, each with a mutation control** that
  deletes or reorders the line in a scratch copy, re-renders, and requires the
  guard to fail):
  1. `## Entry` runs `## Codex restriction`, then the marker check, **before**
     its `NONE → return` and every route line, in all three renders.
  2. The Step 5 and Re-entry hooks call `## Entry` first.
  3. remote-drift-check binds `drift_base` / `drift_output` from `child-plan`.
  4. Shared verification calls `--fresh-attempt` and never the plain run for
     machine gates.
  5. Every "→ step 1" in the shared route is preceded by
     `### Authorize round`.
  6. task-abort's `## Abort guard` line precedes its lock-release and
     status-revert bullets.
  7. The resumed switch and "Back to plan approval" route to the Checkpoint,
     and no path from them reaches `## Step 7 fork` without it.

- **Verified-revision check:** the documented sequence (`V_attempt` before
  the attempt, then the attempt, then the pre-archive comparison) on the real
  integration branch.
  - (a) A sibling commits **during** the attempt, through a verifier script
    that commits on the branch and then passes: the comparison gives
    `≠ V_attempt`, so the route re-verifies. Control: sampling after the
    attempt (the old rule) gives equality, which is the reproduced bug.
  - (b) A sibling commits after the pass, before archival: `≠`.
  - (c) No commit: equality, and the route archives.
- **Repair-list reset:** after a successful `repair-close` on either route,
  `repair_paths` is empty, so the next passing attempt matches the pass row.
  After a failed close (`repair-close` refused) it is kept and the route
  stops. This is pinned in the rendered table rows and the post-pass rule
  (ordering pin 5's grep also asserts "clear `repair_paths`" after each
  successful close).
- **Abort with a marker:** with an `open` marker, the documented first action
  stops. After its commands, the lock is held, the status is `Implementing`,
  `plan_approved` is not re-opened, and the worktree is present.
- **Prerequisite creation (this session, step 0):** after creation and the
  update, `depends:` reads `[t2510_2, t2510_<new>]` for t2510_3 and
  `[t2510_8, t2510_<new>]` for t2510_9. The new child depends on nothing. A
  dependency-cycle check runs through the existing dependency resolver,
  `aitask_query_files.sh` / `ait ls` (verify that no cycle is reported).

- `tests/test_skill_render_task_workflow.sh`: add `integration-child.md` to
  `WRAPPED_FILES_VARYING`. Regenerate in the same commit the goldens for
  `SKILL`, `planning`, `manual-verification`, `auto-verification`,
  `plan-approved-stop`, `remote-drift-check`, `task-abort` (if it has a
  golden) and the new `integration-child-{default,fast,remote}.md`.

### 7. Re-render and verify

- `./.aitask-scripts/aitask_skill_rerender.sh remote` (all three trees), plus
  the local fast/default renders.
- `./.aitask-scripts/aitask_skill_verify.sh`.
- `shellcheck` on `aitask_integration.sh`, `aitask_gate.sh`,
  `aitask_plan_externalize.sh` and the new test and lib files.

### Post-phase (risk mitigations)

1. [undeclared_render_diff] Render `SKILL.md`, `planning.md`,
   `remote-drift-check.md`, `task-abort.md` and `plan-approved-stop.md` for
   `fast`, before (`git show HEAD:…`) and after, and diff them. Every hunk an
   undeclared task reads must be a hook that falls through on `NONE` with no
   marker, an inventory row or a context row. `parallel-admission.md` and
   `resource-admission.md` must show zero hunks. Record the hunk count in the
   Final Implementation Notes.

## Moved to the prerequisite child (its body)

`ait gates run <id> --fresh-attempt` (`lib/gate_orchestrator.py`, plus the
`aitask_run_gates.sh` passthrough):

- The active set is classified first: `set=empty` → `verdict=none`, nothing
  run; `set=nonmachine` → `pass`; `set=machine` → run.
- Every `type: machine` gate with a shell verifier (not `kind: procedure`) runs
  once, in topological order, ignoring the ledger status, `max_retries` and the
  stuck heuristic.
  - A gate runs only when its predecessors are satisfied in **this** attempt
    (machine predecessors) or in the ledger (human/procedure predecessors).
  - Otherwise it is `not_run:<upstream_failed|upstream_error|upstream_pending>`.
- There is no fallback to normal dispatch. Human and procedure gates are never
  run.
- `attempt_id = <iso>-fa-<token_hex(6)>`. Run ids carry that suffix;
  `_run_machine_gate` takes a `run_tag` and returns the terminal status (an
  unresolvable verifier → `error`).
- Last line:
  `ATTEMPT:<id>|set=…|verdict=<none|pass|fail|error|pending>|ran=…|not_run=…|kept=…`.
  Exit 0 for any verdict, 1 on read failure, 2 on usage (also when combined
  with `--gate` / `--dry-run`).
- Tests use explicit budgets and ledgers, exact invocation counts and full
  `archive-ready` lists:
  - `max_retries` 0 and 1 controls (the plain run loops internally: Δ1/Δ2,
    then Δ0 with `blocked: exhausted` plus the dependents' `blocked: upstream`
    lines; the fresh attempt still runs Δ1);
  - both dependency directions (stale downstream pass; a predecessor broken by
    the repair → `BLOCKED:g_build,g_test`);
  - interrupted re-entry;
  - kept approvals;
  - error vs fail;
  - upstream pending;
  - set classification;
  - id uniqueness with `iso_now` patched;
  - an unknown flag on `run` now exits 2 (today the trailing flag is ignored
    silently).

## Verification

- `bash tests/test_task_workflow_integration.sh`
- `bash tests/test_integration_resolver.sh`
- `bash tests/test_plan_externalize.sh`
- `bash tests/test_task_workflow_reentry_drift.sh`
- `bash tests/test_skill_render_task_workflow.sh`
- `bash tests/test_gate_plan_approval_transitions.sh`
- `bash tests/test_gate_codex_approvals.sh`
- `bash tests/test_parallel_admission_preflight.sh`
- `./.aitask-scripts/aitask_skill_verify.sh`
- No new failing assertion against the pre-phase baseline.
- With the preview variable unset, an undeclared task's render differs only by
  falling-through hooks.

## Risk

### Code-health risk: medium
- Hook lines in SKILL.md (Steps 3/5/7/8/9, Re-entry), planning.md,
  remote-drift-check.md and task-abort.md can break pinned-string guards across
  three profiles and three trees · severity: low (residual — addressed by
  inline pre-phase baseline_workflow_tests) · → mitigation: inline pre-phase
  baseline_workflow_tests
- New flags and a 7th splice argument in `aitask_plan_externalize.sh` can
  regress the precedence for every task · severity: medium · → mitigation:
  none (the byte-identical no-flag header test plus the existing
  `test_plan_externalize.sh`)
- The fixture extraction can silently change the resolver suite · severity:
  low · → mitigation: none (re-run it; same counts)
- More always-read prose raises context cost for undeclared tasks · severity:
  low (residual — addressed by inline post-phase undeclared_render_diff) · →
  mitigation: inline post-phase undeclared_render_diff
- `child-plan` and `repair-state` read files with the gate closed · severity:
  low · → mitigation: none (a header without the line and a missing marker both
  answer as today; tested)

### Goal-achievement risk: medium
- Most behaviour is agent-followed prose · severity: medium · → mitigation:
  none (t2510_8 end-to-end under preview)
- t2510_3 now waits for the prerequisite child, and own children stop in
  flight until t2510_4 · severity: medium · → mitigation: none (a deferred
  approved plan with a declared dependency; activation t2510_9 depends on
  both)
- Interrupted repairs need manual recovery until the hardening follow-up ·
  severity: low · → mitigation: none (a safe stop with exact commands; nothing
  is lost)
- Integration children are refused under attended Codex until the
  checkout-aware follow-up · severity: medium · → mitigation: none (an explicit
  refusal)
- Shared verification can include a sibling's uncommitted work · severity:
  low · → mitigation: none (detected via `DIRTY:` and surfaced as a choice)

### Planned mitigations
- timing: pre-phase | name: baseline_workflow_tests | type: test | priority: high | effort: low | inline_risk: low | added_complexity: low | addresses: pinned-string guard regressions | desc: record pass/fail sets of the seven workflow/helper suites before editing; no new failing assertion after
- timing: post-phase | name: undeclared_render_diff | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: prose growth for undeclared tasks | desc: diff the fast render of SKILL.md/planning.md/remote-drift-check.md/task-abort.md/plan-approved-stop.md before vs after; every hunk an undeclared task reads falls through on NONE with no marker; parallel/resource-admission show zero hunks

## Step 9 (Post-Implementation)

- Commit the code by path as `feature: <description> (t2510_3)` and the plan
  with `ait:`.
- At Step 8c, propose these follow-ups (each with its reproduction):
  - checkout-aware attended approvals (t2510_9 depends on it);
  - interrupted-repair recovery hardening (automated selection, confirmed
    reset, marker history);
  - the renewed `plan_approved` receipt;
  - the `code_digest` blind spots.
- Archive with `./.aitask-scripts/aitask_archive.sh 2510_3`, then push.
- Final Implementation Notes, "Notes for sibling tasks":
  - t2510_4: the `## Step 9 (own)` hook, and `own=collision`;
  - t2510_5: declared parents picked directly keep today's flow, and
    `landing≠none` stops children;
  - t2510_6: follow-up children enter through `FRESH`;
  - t2510_8: the routes the end-to-end run must drive, including the marker
    stops;
  - the prerequisite child: the shared route's call site and the `ATTEMPT:` fields it
    binds.

## Post-Review Changes

### Change Request 1 (2026-12-22 19:09)
- **Requested by user:** eleven review concerns, all marked blocking; each was checked against the source and found valid.
- **Changes made:**
  1. Abort: the teardown decision is taken before the plan can be deleted (`integration_abort`) and an early `keep` is final; the last check must agree too.
  2. `## Rewrite the plan header` is the only header rewrite. It re-opens `plan_approved` and clears `plan_approved_at` first, so an interrupted rewrite resumes at `PLAN`. It also covers the `FRESH` rewrite in `## Checkpoint entry`. `## Checkpoint entry` reads a leftover `pending` approval and then always asks (headless: stops), so a profile that starts implementation without asking cannot renew it silently.
  3. New `aitask_integration.sh repair-paths`, which reads the marker's own worktree; an inspection failure or unknown path is an error, never a drop. `repair-close … -- <paths>` refuses while one is still uncommitted.
  4. `### Check for mixed files` before every shared commit; stop, never split.
  5. The commit block follows the profile's `doc_review`.
  6. Step 3 Check 1 (status `Done`) runs the early archival guard.
  7. `integration_returning`: a child whose header already agreed needs `CHILD_EDITS:none` to switch.
  8. `### Check a reused worktree`: ancestry check, then ask; headless stops.
  9. The drift check's child block makes both helper calls itself, on the resolver's refs.
  10. `child-edits` searches the whole branch history.
  11. The fork and Step 8e's `--rev` use `refs/heads/<branch>`.
- **Files affected:** `aitask_integration.sh`; `integration-child.md`, `task-abort.md`, `SKILL.md`, `remote-drift-check.md` with their renders and goldens; `tests/test_task_workflow_integration.sh`; count pins in `tests/test_task_workflow_reentry_drift.sh` (captures 2 → 4) and `tests/test_workflow_end_banner_contract.sh` (unchanged exits 8 → 9).
- **Undeclared render diff after this round (fast):** SKILL 13, planning 1, remote-drift-check 1, task-abort 2, plan-approved-stop 1 = 18 hunks; parallel-admission and resource-admission 0.

### Change Request 2 (2026-12-22 22:52)
- **Requested by user:** five review concerns, all marked blocking; each was checked against the source and found valid.
- **Changes made:**
  1. `### Check for mixed files` reads the staged and unstaged halves separately; `git diff HEAD` hid a staged line that the worktree had put back.
  2. `## Rewrite the plan header` records `plan_approved pending` whenever the plan may have been approved before (phase `resume` / `deferred`, a returning child, or a recorded pass), not only after a recorded pass. New `## Renew the approval` settles it under every profile, from Step 7 and from `plan-approved-stop.md`.
  3. `repair-paths` and `repair-close … -- <paths>` use the resolver's registered-worktree check. The manual close without paths still works.
  4. They read `git status` before the ignore rules, so a staged deletion of a now-ignored file is kept.
  5. The verification attempt runs the gates only when the revision was read; the branch-moved check has the same form.
- **Files affected:** `aitask_integration.sh`; `integration-child.md`, `SKILL.md`, `plan-approved-stop.md`, `gate-recording.md` with renders and goldens; `tests/test_task_workflow_integration.sh`.

### Change Request 3 (2026-12-22 23:21)
- **Requested by user:** five review concerns, all marked blocking; each was checked against the source and found valid.
- **Changes made:**
  1. The own-worktree fork is one guarded command: cut, link, then confirm through the classifier. A failed cut never links; it prints `OWN_WORKTREE:yes|no`.
  2. The plan-header parser strips trailing whitespace (CRLF included) and a leading BOM, so such a plan is still read as an integration plan.
  3. The renewal check is the last item of `## Checkpoint entry`, after every rewrite of the same run. New `integration_renewal`: only the user's answer sets it to `approved`; headless stops. `## Renew the approval` now runs before **Record plan-approved gate** and before the stop sequence's own record, and refuses to record without that answer.
  4. Plan completeness comes first; the branch comparison and the archive script are one command, used for every archive attempt.
  5. A reused own worktree goes through the same command, at the classifier's path, so it is linked too.
- **Files affected:** `aitask_integration.sh`; `integration-child.md`, `SKILL.md`, `planning.md`, `plan-approved-stop.md` with renders and goldens; `tests/test_task_workflow_integration.sh`.

- **Undeclared render diff after change request 3 (fast):** SKILL 14, planning 2, remote-drift-check 1, task-abort 2, plan-approved-stop 2 = 21 hunks; parallel-admission and resource-admission 0.

### Change Request 4 (2026-12-23 00:00)
- **Requested by user:** one blocking concern and two low ones marked follow-up; all three were found valid and are fixed here, since each touches only this task's files.
- **Changes made:**
  1. `aitask_plan_externalize.sh` recognises the same headers as `child-plan` (CR, trailing blanks, BOM), writes the header back in canonical form and copies the body byte for byte. A header that is never closed is refused before anything is written, and `child-plan` refuses to read it. Re-entry Routing, Step 7, Step 9 and the drift check strip trailing whitespace from header values.
  2. The integration suite counts an unchecked failing command as a failure; the two redundant setup commands are gone.
  3. `ledger-driven-reentry.md` names integration children as the exception to "no new prompt" and to the empty ledger.
- **Files affected:** `aitask_plan_externalize.sh`, `aitask_integration.sh`; `SKILL.md`, `remote-drift-check.md` with renders and goldens; `aidocs/gates/ledger-driven-reentry.md`; `tests/test_task_workflow_integration.sh`.

### Change Request 5 (2026-12-23 08:47)
- **Requested by user:** two blocking concerns and one low one marked follow-up; all three were found valid and are fixed here.
- **Changes made:**
  1. Header normalisation strips trailing blanks only from the delimiters, the branch and worktree fields and the `plan_verified` list. Any other header line loses only a CR, so literal-block values survive.
  2. The embedded ordering test compiles under Python 3.11, the project's minimum; every embedded block was compiled with CPython 3.11.18.
  3. The body fixture generates its trailing spaces, so the whitespace check is clean.
- **Files affected:** `aitask_plan_externalize.sh`; `tests/test_plan_externalize.sh`, `tests/test_task_workflow_integration.sh`.

## Final Implementation Notes
- **Actual work done:** A child of a parent that declares an integration branch now takes that branch as base and output, works in the parent's integration worktree (`shared`) or a worktree cut from it (`own`), and is verified there. New procedure `task-workflow/integration-child.md`, reached through short hooks in `SKILL.md`, `planning.md`, `remote-drift-check.md`, `merge-target-sync.md`, `manual-verification.md`, `auto-verification.md`, `plan-externalization.md`, `plan-approved-stop.md` and `task-abort.md`. New verbs in `aitask_integration.sh`: `child-plan`, `child-edits`, `repair-open` / `repair-paths` / `repair-close` / `repair-state`. New `aitask_gate.sh codex-attended`. New externalize flags `--integration-parent` / `--integration-worktree`. Everything stays behind `AIT_INTEGRATION_PREVIEW=1`; without it `child-plan` answers `NONE` and every hook falls through.
- **Deviations from plan:**
  - `repair-open` also requires that the parent has no landing record, and creates the task's `.aitask-gates/` directory.
  - Step 9 (own) does not start the merge. The plan expected the broker to refuse it; the procedure stops first.
  - The plan header is read as literal lines, not as YAML, with tolerance for CRLF, trailing blanks and a BOM. `aitask_plan_externalize.sh` writes such a header back in canonical form and refuses one that is never closed.
  - `repair-paths` is a helper verb; the plan had this filter as prose.
  - The review added: renewed approval after a header rewrite (`## Rewrite the plan header`, `## Renew the approval`), the mixed-file check, the reused-worktree check, and one guarded command each for the fork and for archiving. See the five change requests above.
  - `aidocs/gates/ledger-driven-reentry.md` was updated; the plan listed no documentation.
- **Issues encountered:** Suites that rewrite skill files in the live tree gave false failures when run beside others, so they ran in separate copies. `test_frozen_reopen_live` and `test_parallel_admission_cli` each failed under parallel load and passed alone.
- **Key decisions:** Every doubtful answer keeps the lock and the work (`## Evidence-preserving stop`). A decision to keep a worktree is taken before the plan can be deleted and is final for that abort. Only the user's answer, never a profile, renews an approval. Orderings the prose must keep are pinned with mutation controls, and command blocks are executed from the rendered procedure in the tests.
- **Documentation review:** `aidocs/gates/ledger-driven-reentry.md`: level=findings:1, prose=findings:1, reader=not-run(untagged), claims=ok. Level: the page sets no depth level; left as it is, since reader levels apply to the website. Prose: older text overuses bold and em dashes; left as it is, outside this change.
- **Upstream defects identified:**
  - `tests/test_task_workflow_reentry_drift.sh:282,293` and `tests/test_prior_session_context_procedure.sh:293` — anchors look for "`POSTIMPL` → first run the merge-target sync", which t2536 (3d8e5ae90) reworded; 5 assertions fail on a clean checkout
  - `tests/test_task_workflow_reentry_drift.sh:448` — its negative controls rewrite the live skill sources in place, so any suite running beside it can read broken text
  - `tests/test_skill_verify.sh` — creates `_t777_4_test_*` fixture skills in the live skill trees, which other suites running beside it can pick up
- **Notes for sibling tasks:**
  - t2510_4 (own-mode merge): replace `## Step 9 (own)`, which stops today. `own=collision` means the child's branch name is the integration branch, so own mode is refused.
  - t2510_5 (landing): a parent picked directly keeps today's flow. Any `landing=` other than `none` already stops its children.
  - t2510_6: a follow-up child added later enters through `child-plan` = `FRESH`.
  - t2510_8 (end-to-end): cover the shared and own routes, the marker stops, an interrupted header switch, the `Done` shortcut and the abort veto.
  - t2510_12: Step 9 (shared) is the first caller of `ait gates run --fresh-attempt` and reads the `ATTEMPT:` line's `set`, `verdict` and `not_run`.
  - Render diff an undeclared task sees (fast): 21 hunks, all of which fall through on `NONE`.
