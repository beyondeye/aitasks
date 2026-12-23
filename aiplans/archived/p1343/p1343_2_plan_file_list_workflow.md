---
Task: t1343_2_plan_file_list_workflow.md
Parent Task: aitasks/t1343_parallel_agent_file_conflict_advisory.md
Sibling Tasks: aitasks/t1343/t1343_3_minimonitor_overlap_mark.md, aitasks/t1343/t1343_4_manual_verification_parallel_agent_file_conflict_advisory.md
Archived Sibling Plans: aiplans/archived/p1343/p1343_1_claim_store_and_scan.md
Base branch: main
Output branch: main
plan_verified:
  - claudecode/opus5_6 @ 2026-12-22 19:02
---

# t1343_2: Plan file list and claim recording in the workflow

Written at the parent split on 2026-12-18, then verified against the code and revised on 2026-12-22. Parent design: `aiplans/p1343_parallel_agent_file_conflict_advisory.md`. Delivered interface: `aidocs/framework/file_claims.md`.

## Context

Several agents edit one checkout, and `git status` cannot say which task changed a file. t1343_1 shipped a store and a scan for declared file claims (`ait claims`), but nothing calls them yet. This task makes the workflow do it: planning writes a `## Files to change` list, the plan commit records it, the Checkpoint approves it, and abort and archive remove it. It also adds the sibling-overlap planning check merged from t666. It unblocks t1719.

Decisions from the parent that bind this task: claims come only from the list, never from prose; there is no approved claim before plan approval; the signal is advisory and never blocks; the warning before implementation belongs to t1719.

## Verification findings (2026-12-22)

- The split-time design holds.
- **t2510_3 is in flight in four of these files.** It has uncommitted edits in `planning.md`, `SKILL.md`, `plan-approved-stop.md` and `task-abort.md`, and a new `integration-child.md`. Implementation of this task waits for that work to be committed (see the pre-phase), then builds on it.
- Earlier today other sessions had uncommitted edits in `aitask_gate.sh`, `aitask_update.sh`, `gate_orchestrator.py`, the board, `tests/lib/test_scaffold.sh` and `website/content/docs/commands/{gates,task-management}.md`. This task touches none of those.
- `restamp` shipped with t1343_1, so the only addition to `file_claims.py` is the optional expected digest (change 8).

Changes from the split-time plan:

1. **Abort order becomes commit, clear, worktree cleanup, release** (release only when this session holds the lock). The abort commit names the plan file, so the new hook would re-create a claim cleared earlier. Today the lock is released first, so a new claimant could publish a declaration that the aborting run then deletes.
2. **The hook shares one time budget with the commit.** `lib/task_commit.py` (the board) kills the whole helper after 15 s and reports `failed` without reading what was already printed. A slow commit followed by a stalled hook would therefore look like a failed commit. The hook gets only what is left of a 10 s budget measured from the helper's start, and the Python caller honours a `COMMITTED:` line that was printed before a timeout.
3. **The hook reports `malformed` and `partial` on stderr**, so an agent sees a bad list before approval. `absent` stays silent, because older plans have no list.
4. **The five helper allowlist entries are done here.** t1343_1 left them out because no skill called the helper yet.
5. **Archive clears at all four sites**: parent, child, auto-archived parent and folded task. These are the sites that already call `prune_plain_words`.
6. **A new `commands/claims.md` page**, plus current-state wording in `file_claims.md`.
7. **Agents that write plans directly need their own commit step.** `planning.md` tells every agent except Claude Code to skip `plan-externalization.md`, which holds the only pre-Checkpoint plan commit. Neither tool mapping (Codex, OpenCode) adds one. Without a fix the hook would never fire for them before approval. The same gap exists for Claude Code's manual-write fallback (`NOT_FOUND:no_internal_files` / `no_internal_dir`).
8. **An approval covers only the text that was approved.** A plan edited between the approval answer and the stamp would otherwise be stamped as approved. An attended question result already carries the bound plan's raw SHA-256 in `manifest`, so the stamp can compare it.
9. **Abort must prove ownership before it destroys anything.** `aitask_lock.sh --unlock` removes a lock by task id, whoever holds it. `--check` returns the same failure for a failed fetch and for no lock, so the ownership proof reports an outage as "no lock held". Today an abort run after another session took the task reverts that session's task and drops its lock.
10. **`aitask-pickrem` and `aitask-pickweb` stay unchanged.** They have their own planning steps and no Checkpoint. Their tasks read `unknown`, which is the safe direction. The docs say so.

## Files to change

- `.claude/skills/task-workflow/planning.md`
- `.claude/skills/task-workflow/SKILL.md`
- `.claude/skills/task-workflow/plan-approved-stop.md`
- `.claude/skills/task-workflow/task-abort.md`
- `.claude/skills/task-workflow/premise-staleness.md`
- `.claude/skills/task-workflow-remote-/planning.md`
- `.claude/skills/task-workflow-remote-/SKILL.md`
- `.claude/skills/task-workflow-remote-/plan-approved-stop.md`
- `.claude/skills/task-workflow-remote-/task-abort.md`
- `.claude/skills/task-workflow-remote-/premise-staleness.md`
- `.agents/skills/task-workflow-remote-codex-/planning.md`
- `.agents/skills/task-workflow-remote-codex-/SKILL.md`
- `.agents/skills/task-workflow-remote-codex-/plan-approved-stop.md`
- `.agents/skills/task-workflow-remote-codex-/task-abort.md`
- `.agents/skills/task-workflow-remote-codex-/premise-staleness.md`
- `.opencode/skills/task-workflow-remote-/planning.md`
- `.opencode/skills/task-workflow-remote-/SKILL.md`
- `.opencode/skills/task-workflow-remote-/plan-approved-stop.md`
- `.opencode/skills/task-workflow-remote-/task-abort.md`
- `.opencode/skills/task-workflow-remote-/premise-staleness.md`
- `tests/golden/procs/task-workflow/planning-default.md`
- `tests/golden/procs/task-workflow/planning-fast.md`
- `tests/golden/procs/task-workflow/planning-remote.md`
- `tests/golden/procs/task-workflow/SKILL-default.md`
- `tests/golden/procs/task-workflow/SKILL-fast.md`
- `tests/golden/procs/task-workflow/SKILL-remote.md`
- `tests/golden/procs/task-workflow/plan-approved-stop-default.md`
- `tests/golden/procs/task-workflow/plan-approved-stop-fast.md`
- `tests/golden/procs/task-workflow/plan-approved-stop-remote.md`
- `tests/golden/procs/task-workflow/premise-staleness-default.md`
- `.aitask-scripts/aitask_task_commit.sh`
- `.aitask-scripts/aitask_archive.sh`
- `.aitask-scripts/lib/task_commit.py`
- `.aitask-scripts/lib/file_claims.py`
- `.aitask-scripts/aitask_claims.sh`
- `.aitask-scripts/aitask_premise_stale.sh`
- `tests/test_file_claims.py`
- `.agents/skills/codex_tool_mapping.md`
- `.claude/settings.local.json`
- `.codex/rules/default.rules`
- `seed/claude_settings.local.json`
- `seed/codex_rules.default.rules`
- `seed/opencode_config.seed.json`
- `tests/test_claims_workflow.sh` (new)
- `aidocs/framework/file_claims.md`
- `website/content/docs/commands/claims.md` (new)
- `website/content/docs/commands/_index.md`
- `website/content/docs/concepts/plans.md`
- `website/content/docs/concepts/locks.md`

## Implementation

### Pre-phase (risk mitigations)

1. [baseline_shared_helper_tests] Before the first edit, re-check `git status` on the files above. While t2510_3's edits in the four workflow files are uncommitted, do not edit those files, and do not commit, stash or restore them. Stop and ask: wait, or use "Approve and stop here". The same applies to any other listed file that another session has changed. Once t2510_3 lands, re-read the four files and re-check this plan's insertion points. Then run these and record each summary line in the scratchpad: `tests/test_task_commit_scoped.sh`, `tests/test_no_unscoped_task_commit.sh`, `tests/test_staged_entry_ownership.sh`, every `tests/test_archive_*.sh`, `tests/test_gate_codex_approvals.sh`, `tests/test_claims_cli.sh`, `tests/test_file_claims.py`, `tests/test_board_scoped_task_commit.py`, `tests/test_gate_plan_approval_transitions.sh`, `tests/test_premise_check_workflow.sh`, `tests/test_task_worktree_helper.sh`, `tests/test_lock_reclaim.sh`, `tests/test_integration_resolver.sh`, `tests/test_codex_entrypoints_tool_mapping.sh`, `tests/test_skill_render_task_workflow.sh`, `tests/test_plan_approved_marker_drift.sh`, `tests/test_parallel_admission_preflight.sh`, `tests/test_resource_admission_stop.sh`, `tests/test_workflow_end_banner_contract.sh` and `tests/test_helper_whitelist_coverage.sh`. Never stash or restore to get the baseline. After the work, compare per assertion.

### 1. `planning.md`

**§6.1, the list.** In the "Create a detailed, step-by-step implementation plan" bullets, add: every plan that will be implemented carries one `## Files to change` section.
- One bullet per file, with the exact repository path in the bullet's first code span. `(new)` follows a file that does not exist yet, and a trailing `/` claims a whole directory (prefer single files).
- Include tests, generated files and docs. `- none` as the only bullet means that nothing changes.
- Step checklists go in another section, because a bullet without a code span makes the list malformed.
- A parent that only splits into children omits the section. Each child plan carries its own.
- The verify path adds the section to an older plan that lacks it.
- Point to `aidocs/framework/file_claims.md` for the grammar.

**Complexity Assessment, sibling-overlap check (from t666).** This is a new first item under "If creating child tasks", before the subtasks are described:
1. List the labels and components that the planned children touch.
2. Run `./.aitask-scripts/aitask_ls.sh -v -l <label> 99` for each label, and `grep -rlE '<component>' aitasks/ --include='t*.md' --exclude-dir=archived`.
3. For each likely parent, read its child task files, not only its frontmatter.
4. On overlap, drop the redundant child, or defer with `depends: [<other>]` and say so in Context. Keep an overlapping child only when it adds protection that the other fix lacks.
5. Worked example: t653 proposed an `agentcrew` heartbeat fix while t650 already had three children on it.

**Save Plan to External File, the plan commit for direct writers.** Add a **Commit a directly written plan** paragraph after the header rules and before the risk guard. It applies to every agent that does not run the Plan Externalization Procedure, and to Claude Code's manual-write fallback:
- After the plan is written (and after any verify-path append and leak check), run `./.aitask-scripts/aitask_task_commit.sh -m "ait: Add plan for t<task_id>" aiplans/<plan_file>` (`Update` when the file already existed), and read the result per the outcome contract. This records the proposed claims before the Checkpoint asks.
- It runs on **every** pass through this section, so a revised plan is committed and re-declared too. "Revise plan" step 5 says so explicitly.
- Claude Code's normal route keeps its commit in `plan-externalization.md`. The text says not to commit twice.
- Reword the sentence "Other code agents … skip this step" so that it points to this paragraph, and reword the verify-path sequence so that its "before the plan commit" covers both routes.

**`NOCHANGE` on either save route.** Next to that paragraph, one rule common to the Claude externalization commit and the direct-write commit: when the plan commit reports `NOCHANGE`, the hook did not run, so run `./.aitask-scripts/aitask_claims.sh declare <task_id>` (best effort). An unchanged plan with no local declaration then still gets one. `plan-externalization.md` itself is not edited.

**Checkpoint, the approval stamp.** Define it once, directly under the `## Checkpoint` heading and outside any Jinja conditional:

> **Approve the file claims (every approving route, before anything below reads them):**
> `./.aitask-scripts/aitask_claims.sh declare <task_id> --approved`
> Advisory. On a non-zero exit, or a `malformed` or `partial` state, show the line and continue. Never edit the approved plan to fix it: the list changes only through "Revise plan". Skip when `cross_repo_planned` is true.
>
> **When the approval answer binds the plan** (its result has a `manifest` entry for the plan file with a `sha256`), append `--expect-plan-sha256 <that value>`. Take it from the answer; never compute it from the file. `APPROVAL_SKIPPED:<id>|plan_changed` means the plan changed after it was approved: show it and continue. Without such evidence (a profile that pre-answers, other agents), run the plain form.

Then name it as the first action on each approving route:
- `start_implementation`, in **both** Jinja branches, before the Remote Drift Check;
- "Start implementation", before the Remote Drift Check;
- "Approve and stop here", after the premise advance and before the stop sequence.

It is not wrapped in `record_gates`.

### 2. `SKILL.md`

- **Re-entry Routing, `IMPLEMENT`:** add a **Re-stamp the file claims** paragraph after t2510_3's sibling-concurrency warning (which may return to the Checkpoint) and before "Remote drift check (re-entry)". Run `./.aitask-scripts/aitask_claims.sh restamp <task_id>`. Both `RESTAMPED:…|approved|…` and `…|unverified|…` continue, and so does an error, which is shown. State that `unverified` is normal outside Codex, and that an unchanged plan keeps its earlier approval. Update the route's lead sentence, "first run the remote drift check", to match.
- **Step 7, "Follow the approved plan":** add an item 3. Before editing a file that the plan's list does not cover, run `./.aitask-scripts/aitask_claims.sh add <task_id> <path>...`. Never edit the list itself, because that would void the approval. A refusal (`widens_plan_entry`) is shown and work continues. Step 7 does not stamp again.
- **Step 8, Final Implementation Notes template:** add "**Files added during implementation:** \<paths added with `ait claims add`, or None\>".

### 3. `plan-approved-stop.md` and `task-abort.md`

- **Stop:** add one note. The claim is kept on every `stop_reason`. The plan commit in this sequence re-declares it without changing its approval, and the released lock takes the task out of the scan.
- **Abort, new order:** integration abort guard (t2510_3, stays first) → ask both questions → **ownership guard** → delete the plan file if chosen → re-open approvals → revert the status → commit → clear the claim → integration abort scope (t2510_3) → worktree cleanup → ownership re-check → release the lock (owned route only) → inform the user. State why. Asking first keeps the time between the guard and the writes short, and nothing is deleted before the guard.
- **Abort, ownership guard:** run `./.aitask-scripts/aitask_premise_stale.sh abort-check <task_file> --owner "<email>"` (3b) and branch on its one line:
  - `ABORT_OWNED` → this session holds the lock. Continue on the **owned route**.
  - `ABORT_LOCKLESS` → no lock exists and the task is still ours (or the project has no locks). Continue on the **lockless route**.
  - `ABORT_FOREIGN:<detail>` → execute `## Ownership lost` in `premise-staleness.md` (terminal). The task, plan, declaration, lock and worktree all stay.
  - `ABORT_UNAVAILABLE:<detail>`, a non-zero exit, or any other output → change nothing. Ask "Retry" / "Stop without changes". Stop shows the state-derived **Stopped** banner and names `aitask_lock_diag.sh`.
  - `ABORT_UNVERIFIABLE:<detail>` → the lock names this user and host, but the session cannot be proven (for example, outside tmux). Show the detail and ask "Stop without changes" (first) / "Retry" / "No other session is working on it: abort". Only that explicit answer continues, on the owned route: the lock is then this user's own on this host.
- **Owned route, after the commit:** clear the claim (`./.aitask-scripts/aitask_claims.sh clear <task_id> || true`), attempt the worktree cleanup, prove ownership again, and **then** run the existing Lock Release step.
  - **Why last:** `aitask_task_worktree.sh remove --force` deletes the checkout. If the lock were free by then, a new claimant could already be working in it, because Step 7 reuses a `USABLE` worktree.
  - **Ownership re-check, immediately before the release:** run `abort-check` again with `--after-revert`. `--unlock` removes a lock by task id, and the same user on another host can take the lock over without `--force` (`LOCK_RECLAIM`).
    - `ABORT_OWNED` → release.
    - `ABORT_UNVERIFIABLE` → release only if the user gave the explicit "abort" answer at the guard. Otherwise keep the lock.
    - `ABORT_FOREIGN` → do not release. Report the new holder.
    - `ABORT_LOCKLESS` → nothing to release.
    - `ABORT_UNAVAILABLE`, a non-zero exit, or any other output → do not release. Report that the lock may still be held, and name `aitask_lock_diag.sh` and, once the user has confirmed that it is theirs, `aitask_lock.sh --unlock <task_id>`.
    - Whenever the lock was kept, do not say that the task is available.
  - **Every path reaches the re-check**, whatever came before it: a failed commit or clear, a cleanup that is `CLEAN`, `PRESERVED` or `RESIDUE`, one that did not run at all, or one skipped by the integration scope. None of these is a reason to keep the lock. No question is asked between the cleanup and the release.
  - **Integration children:** `integration-child.md` `## Abort scope` still decides whether the cleanup runs. Its two hooks keep their text and their place relative to the cleanup. `## Abort guard` still ends the abort with the lock kept, so the release is not reached.
  - **"After `RESIDUE`" text:** reword it to the new order. The kept items are reported after the release step, and by the time the user acts on them another session may have the task. The rule stays: no automatic retry, and recovery is the user's.
- **Lockless route, after the commit:** **never run the Lock Release step.** This session took no lock, so any lock that exists now belongs to someone else. First run `abort-check` again with `--after-revert`:
  - `ABORT_LOCKLESS` → clear the claim, then clean up the worktree.
  - Anything else → another session may have picked the task up. Skip the clear and the forced worktree cleanup, and name what was kept. Do not say that the task is available.
- **Remaining windows, accepted:** no check here is atomic with the write after it.
  - **Owned route:** an explicit force-claim, or a reclaim by the same user from another host, can take the lock after the guard. The re-check catches it before the release. Two gaps stay: a transfer in the moment between the re-check and `--unlock` still loses its lock, and one between the guard and the revert still has its status overwritten.
  - **Lockless route:** a new claimant can appear between a check and the write after it. It never loses its lock, and the next plan commit or Checkpoint declares its claim again.
  - Closing these needs a conditional unlock in `aitask_lock.sh`. That is out of scope: no new lock, token or generation is added. The procedure text states the owned-route gap.
- **`premise-staleness.md`:** add the abort guard to the "Reached when" sentence of `## Ownership lost`. Its rules do not change.

### 3b. `aitask_premise_stale.sh`: the `abort-check` verb

Read-only. It combines two existing checks, so the skill text does not have to. It prints one line and exits 0 for every content state. Misuse exits non-zero.

1. Run `aitask_lock.sh --list --batch`, which tells an outage from an absence:
   - `LOCKS_UNINITIALIZED` (no remote or no lock branch: single-user) → `ABORT_LOCKLESS`. There is no lock to release.
   - `LOCKS_UNAVAILABLE`, a failure, or no recognised verdict → `ABORT_UNAVAILABLE`.
2. `LOCKS_OK` **with** a `LOCK:` line for this task: run the existing `_owner_proof`.
   - `OK` → `ABORT_OWNED`. `owner_unverifiable` → `ABORT_UNVERIFIABLE`. `not_owner` naming a holder → `ABORT_FOREIGN`.
   - "No lock held" → `ABORT_UNAVAILABLE`, because the two reads disagree.
3. `LOCKS_OK` **without** a line for this task (the user chose "Continue without lock"): `ABORT_LOCKLESS` only if the task is still `Implementing` and assigned to `<email>`. Otherwise `ABORT_FOREIGN`, naming the current status and assignee.
4. **Empty `<email>`** never hides a holder:
   - With a `LOCK:` line, run `_owner_proof` with the lock's own email, so that the host and session decide. `OK` → `ABORT_OWNED`, `not_owner` → `ABORT_FOREIGN`. `owner_unverifiable` → `ABORT_UNAVAILABLE`, not the confirmable outcome, because the holder may be another user.
   - Without one, `ABORT_LOCKLESS` only if the task is `Implementing` and has no assignee. With an assignee, `ABORT_UNAVAILABLE`.
5. **`--after-revert`** skips the status and assignee test, because the abort has just changed both. It prints `ABORT_LOCKLESS` only for `LOCKS_UNINITIALIZED`, or for `LOCKS_OK` without a line for this task. With a line, rules 2 and 4 apply unchanged. Both routes use this form for their re-check.

`owner`, `advance` and `aitask_lock.sh` do not change.

### 3a. `file_claims.py`: the optional expected digest

- `declare <id> --approved --expect-plan-sha256 <hex>`. The value must be 64 lowercase hex digits and needs `--approved`; anything else exits 2.
- The plan is read once. The SHA-256 of that raw buffer is compared with the expected value, and the same buffer is passed to `declare(plan_bytes=…)`, the way `restamp` does it.
- **Match:** the approved declaration, as today. **Mismatch:** an ordinary `declare` that grants nothing. It prints the usual `DECLARED:` line, then `APPROVAL_SKIPPED:<id>|plan_changed`, and exits 0.
- Without the option, behaviour and output are unchanged. No receipt is consumed, no store is opened, no prompt is added, and gate recording stays where it is.
- `codex_tool_mapping.md`, "Approval gates": one bullet saying that the plan answer's `manifest` supplies this value for the Checkpoint stamp.
- Update the usage header in `aitask_claims.sh`.

### 4. `aitask_task_commit.sh`: the declare hook

In `main`, on `rc` 0, print `COMMITTED:` first, then call `declare_committed_plans "${paths[@]}" || true`, then return 0.

- **Selection:** only paths that are regular files on disk and match `$PLAN_PREFIX` + `p<N>_*.md` (id `N`) or `p<N>/p<N>_<C>_*.md` (id `N_C`, with both `N` equal). `archived/`, task files and deleted plans never match.
- **Skipped entirely** when `$SCRIPT_DIR/aitask_claims.sh` or `lib/bounded_run.py` is missing, or no Python resolves. Test scaffolds rely on this.
- **Bound, against total elapsed time:** `SECONDS` counts from the helper's start, so it includes the commit. The budget is 10 s. Before each plan, `t = min(4, 10 - SECONDS - 1)`; if `t < 1`, stop. Each call runs as `AIT_BOUNDED_RUN_GRACE=1 "$py" lib/bounded_run.py --timeout "$t" --noninteractive -- aitask_claims.sh declare <id>`. The helper therefore ends by about 11 s when the commit itself is quick enough, and a commit that takes 9 s or more gets no hook at all. That leaves about 4 s of margin under the board's 15 s. Plans left out are named on stderr. The constant's comment names `DEFAULT_TIMEOUT_SECONDS` as the limit it must stay under.
- **Output:** the child's stdout is captured and never forwarded. `declared` and `absent` print nothing. `malformed`, `partial` and failures each print one `warn` line naming the task and `./ait claims show <id>`.
- Document the hook in the file header, including that it never changes stdout or the exit status.

**`lib/task_commit.py`:** on `TimeoutExpired`, look for a complete `COMMITTED:` line in `exc.output` (bytes, even in text mode; checked). If there is one, return `committed` with its subject. Otherwise return `failed`, as now. This covers a machine so loaded that the budget is not enough. Share the line parsing with the normal path.

### 5. `aitask_archive.sh`

Add `prune_file_claims <id>`, modelled on `prune_plain_words`: a dry-run message, otherwise `aitask_claims.sh clear "$id" >/dev/null 2>&1 || true`. Call it at the four `prune_plain_words` sites. `clear` removes only `declared.json`.

### 6. Allowlists

Add `aitask_claims.sh` to the five files, copying the shape and position of the neighbouring `aitask_plain_words.sh` entries.

### 7. Goldens and prerenders

Regenerate the ten goldens with the loop in `tests/test_skill_render_task_workflow.sh`, and the three `remote` prerender trees with `aitask_skill_rerender.sh`. Review the diff: only the intended text may change. If the re-render changes a file that is not listed above, run `ait claims add` for it and say so.

### 8. Docs

- `commands/claims.md` (`depth: [intermediate]`, next to `lock` and `note`): what a claim is, the list format with an example, each verb with its output, the scan verdicts, and the limits below. `_index.md` gets a table row and an example.
- `concepts/plans.md`: a short paragraph on the list and what it is for, linking to the commands page.
- `concepts/locks.md`: a file claim is not a lock. It blocks nobody.
- `file_claims.md`: document `--expect-plan-sha256`, replace the "t1343_2 adds" wording with the current state, and add a "Who writes declarations" section: the hook, the Checkpoint, restamp, add, abort and archive.
- Follow `aitasks/metadata/doc_update_guide.md`. Use `relref` links.

Limits to state:
- The signal starts mostly `unknown`. A task with **no** declaration reads `unknown`, and one undeclared live peer prevents `clear`.
- An approved but **incomplete** list can still read `clear`. Example: task A's approved list is `src/a.py` and task B's is `src/b.py`. A then also edits `src/b.py` without running `ait claims add`. Both tasks still read `clear`, although they now edit the same file. Nothing detects this. `file_claims.md` carries the same example.
- It shows intent, not edits.
- Nothing warns before implementation yet.
- Text appended to a plan turns its rows `unknown` until the next approval.
- Only tasks in this machine's checkout are covered.
- Headless picks (`aitask-pickrem`, `aitask-pickweb`) do not declare before they start.

### Post-phase (risk mitigations)

1. [hook_failure_isolation_test] In `tests/test_claims_workflow.sh`, run the commit helper from a symlink farm whose `aitask_claims.sh` is a stub. Cases: exits 1, prints junk to stdout, sleeps past the bound, and is missing. In each case stdout is byte-identical to a run without the hook, the exit status is 0, the commit exists, and the total time stays under 12 s, including a batch of three plans against the sleeping stub. Negative control: a stub that records its call proves that the hook ran.
2. Same mitigation, **through the Python caller**: call `commit_task_paths` with its default 15 s timeout.
   - A real `pre-commit` hook sleeps 6 s, so the commit is slow but succeeds, and then the claims stub hangs. The result is `committed`, the commit exists, and the call ends in under 14 s.
   - With the `pre-commit` sleep at 10 s, the stub is never called and the result is `committed`.
   - With a caller timeout shorter than the stub's hang, a printed `COMMITTED:` still returns `committed`. Control: a timeout during the commit itself, before that line, returns `failed`.
   - The timed cases run in parallel, in separate scratch repositories, so the file stays near a minute.

## Tests: `tests/test_claims_workflow.sh`

Hermetic scratch repositories and question state, in the style of `tests/test_claims_cli.sh` and `tests/test_gate_codex_approvals.sh`. If bodies run in subshells, use the file-backed counters.

- **Hook:** a parent plan and a child plan each get the right id with `proposed` entries. A task-only, archived-plan, deleted-plan, refused, no-change and failed commit creates no claim. A malformed list warns on stderr only.
- **Checkpoint order, fresh task:** a peer holds an approved claim on the same file. After the plan commit the scan prints `PAIR:…|proposed|…`. After the stamp it prints `PAIR:…|approved|…`, and `candidate_intent` returns the list. A later plain re-commit keeps the approval.
- **Re-entry:** `restamp` with no earlier claim, under a verified Codex approval, gives the approved pair.
- **`restamp` boundaries:** an unverified session with a changed plan keeps the old digest and reads `approval_unverified`. Under `APPROVAL:PROFILE`, an unchanged plan stays approved and a changed plan does not. A direct Checkpoint stamp under that profile approves.
- **Rendered text, all three profiles:** on every approving route the stamp comes before the drift check and the preflight, and before the stop sequence. `restamp` comes before both checks on re-entry. The stamp is present with and without `record_gates`. A synthetic profile without `post_plan_action` covers the second Jinja branch. In the abort text, the guard comes before the first `rm`, ledger append or status write, and then the order is commit, clear, integration scope, cleanup, re-check, release on the owned route. The integration guard stays first.
- **Rendered plan-save routes:** render for `claude`, `codex` and `opencode` in all three profiles. In each, the direct-write commit comes before the Checkpoint and applies to agents that skip externalization and to the manual fallback, and "Revise plan" routes back through it. The Claude externalization commit is still there. Then run the commands of each route, first save and revision: `./ait claims show` lists the entries as `proposed` before any stamp, a revision that adds a path shows it, and on both save routes an unchanged plan with no local declaration gets one after `NOCHANGE`.
- **Expected digest** (unit cases in `tests/test_file_claims.py`, plus one end-to-end case here):
  - With the digest from a real question-store `manifest`, an unchanged plan is stamped `approved`.
  - A plan edited after the answer, with an added path or only changed prose, prints `APPROVAL_SKIPPED` and gives a peer no approved pair.
  - An earlier approval's digest is not replaced by a mismatch. A malformed digest, or one without `--approved`, exits 2. Without the option the output is unchanged.
  - The rendered Checkpoint and the Codex mapping both name the option.
- **Unexpected file, real Codex checks** (assert on printed verdicts, never on the exit status):
  - Approve, tick a checkbox, run `add` and edit the file: `FRESH` or `BOOKKEEPING`, `resume-point` = `IMPLEMENT`, and the plan is unchanged apart from checkboxes.
  - Append Final Implementation Notes: `NOTES`; `resume-point` is `PLAN` before a review approval and `POSTIMPL` after; `approvals-settled` reports settled.
  - Negative control, editing the list: `STALE` and `PLAN`.
- **Abort ownership**, with a real bare `origin` and lock branch, running the commands of the rendered abort in order:
  - **Foreign holder** (another user, another host, or another live session of the same user): `ABORT_FOREIGN`. The lock record, the task's status and assignee, the plan file and the declaration are all byte-identical afterwards.
  - **Evidence unavailable** (`origin` unreachable, or the two reads disagree): `ABORT_UNAVAILABLE`, and everything survives. Control: `owner` alone reports "no lock held" for the same outage.
  - **No session anchor:** `ABORT_UNVERIFIABLE`, and everything survives without the explicit answer.
  - **Single user** (no remote, and a remote without a lock branch): `ABORT_LOCKLESS`, and the abort completes.
  - **Continued without a lock:** `ABORT_LOCKLESS` while the task is still ours; `ABORT_FOREIGN` once it is reassigned or no longer `Implementing`.
  - **A lock appears after the lockless guard:** a second session takes the lock normally and declares a claim, once right after the guard and once after the commit. Its lock record, declaration and worktree survive the rest of the abort. Control: running `--unlock` at that point removes the lock.
  - **Lock data unreachable at the recheck:** the claim is kept and no release runs.
  - **Empty email:** a foreign lock gives `ABORT_FOREIGN`, an unprovable one `ABORT_UNAVAILABLE`, and this session's own lock `ABORT_OWNED`.
  - **Rendered text:** the Lock Release step appears only on the owned route.
  - **Owned:** commit, clear, cleanup, release. While the cleanup runs, a second session's claim is refused; after the release it succeeds.
  - **Release after a bad cleanup:** the lock is released after `PRESERVED` (unmerged commits), after `RESIDUE` (a locked worktree), after a cleanup that exits 2 or 3, after an integration-scope skip, and after a failing `clear` or commit.
  - **Reclaim from another host during the cleanup:** with the `hostname` shim from `tests/test_lock_reclaim.sh`, the same email takes the lock from a second host without `--force`. The re-check gives `ABORT_FOREIGN`, and the new lock record is byte-identical after the abort. Control: running `--unlock` without the re-check deletes it.
  - **Other re-check results:** with `origin` unreachable, no release runs and the lock stays. `ABORT_UNVERIFIABLE` releases after the explicit answer and not without it.
  - **Rendered text:** the re-check stands directly before the Lock Release step.
  - **Integration child:** the scope hook still comes before the cleanup, and a shared integration worktree survives the abort. An open repair marker stops the abort with the lock kept.
- **Cleanup:** the abort sequence (commit, then clear) leaves no declaration, and the reversed order leaves one (control). Archiving a parent, a child, the last child with its parent, and a task with a folded task clears each id. A foreign record in `claims/` survives. A failing `clear` does not fail the archive. `--dry-run` clears nothing.

## Verification

- `bash tests/test_claims_workflow.sh`, then every test in the pre-phase list, compared with the baseline.
- `./.aitask-scripts/aitask_skill_verify.sh`; every `tests/test_skill_render_*.sh`; `shellcheck .aitask-scripts/aitask_premise_stale.sh .aitask-scripts/aitask_task_commit.sh .aitask-scripts/aitask_archive.sh`.
- `bash tests/run_all_python_tests.sh` (read the last-line verdict), because the board calls the commit helper.
- In `website/`: `python3 check_links.py --build`.
- Run independent test files in parallel, at most four at a time, so the shared machine is not overloaded.
- By hand: commit this plan through the helper; `./ait claims show 1343_2` lists `proposed` entries. Run the stamp and they read `approved`.
- Finish with task-workflow **Step 9 (Post-Implementation)**.

## Risk

### Code-health risk: medium
- The commit helper and the workflow text are used by every session. A hook that leaks into stdout, changes the exit status or runs long would break the board and other skills · severity: medium (residual: low, addressed by the inline post-phase) · → mitigation: inline post-phase hook_failure_isolation_test
- Editing `lib/task_commit.py` changes how the board reads a timeout · severity: low · → mitigation: inline post-phase hook_failure_isolation_test
- t2510_3 is changing the same four workflow files. Editing them now would mix two tasks' changes, and its final text may move the insertion points · severity: medium · → mitigation: inline pre-phase baseline_shared_helper_tests (its wait-for-commit check)
- Other sessions have uncommitted changes in nearby gate and update scripts, so a failure could be blamed on the wrong change · severity: low (residual, addressed by the inline pre-phase) · → mitigation: inline pre-phase baseline_shared_helper_tests
- The abort now stops when ownership cannot be proven, so a user outside tmux gets one more question before an abort · severity: low · → mitigation: none (single-user mode is unaffected, and the abort-ownership tests cover each state)

### Goal-achievement risk: medium
- The stamp order and the Codex approval rules are easy to get wrong, and a wrong order gives peers unapproved intent · severity: medium · → mitigation: none beyond the checkpoint-order, rendered-text and verdict tests above
- An agent may not write the list at all. The task then reads `unknown`, and its peers cannot read `clear` · severity: low · → mitigation: none (the safe direction)
- An agent may edit an unlisted file without running `add`. The approved list is then incomplete, and two disjoint lists keep reading `clear` over a real overlap · severity: medium · → mitigation: none here; an accepted limitation, documented with an example. Observed edits are t2554_3

### Planned mitigations
- timing: pre-phase | name: baseline_shared_helper_tests | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: misattributed regressions in shared helpers | desc: record pass/fail summaries of the commit-helper, archive, approval and skill-render tests before the first edit and compare afterwards
- timing: post-phase | name: hook_failure_isolation_test | type: test | priority: high | effort: low | inline_risk: low | added_complexity: low | addresses: the hook leaking into the commit helper's contract | desc: stub the claims helper to fail, print junk, hang or be missing, and assert stdout, exit status, commit and time bound are unaffected, including a slow commit plus a hanging stub through task_commit.py

## Post-Review Changes

### Change Request 1 (2026-12-23 15:55)
- **Requested by user:** four review concerns: the owned abort route deleted a new owner's claim and worktree before checking for a takeover; the verify path and the child-plan step finish before the file-list rule; the unexpected-file and closing-notes cases ran on different tasks; `file_claims.md` guaranteed more than the abort checks.
- **Changes made:** the abort now checks ownership again after its commit on both routes, and keeps the claim and the worktree when ownership is lost or unreadable; the final check before the release stays. The verify path and both child-plan steps (this repository and cross-repo) name the file list. Four gaps are covered by new tests: a real forced takeover (with a control), an outage and a lost lock after the commit, and both approval edits on one task.
- **Files affected:** `task-abort.md`, `planning.md`, `cross-repo-child-assignment.md`, their goldens and `remote` prerenders, `tests/test_claims_workflow.sh`, `aidocs/framework/file_claims.md`.
- **Concern resolutions:** (1) fixed in `task-abort.md`; (2) fixed in `planning.md`, and in `cross-repo-child-assignment.md`, which also writes child plans; (3) fixed in the `codex` test section; (4) fixed in `file_claims.md`, "Who writes declarations".

### Change Request 2 (2026-12-23 16:45)
- **Requested by user:** a session without an anchor reused its explicit "abort" answer after another session of the same user had picked the task normally, and then deleted that session's files, claim and lock.
- **Changes made:** `abort-check` prints a `<record>` value with `ABORT_UNVERIFIABLE`: the git blob id of the lock record that `_owner_proof` already reads. The abort remembers it with the answer and passes it to both later checks as `--confirmed-record`. Only an unchanged record gives `ABORT_CONFIRMED`; a changed or unreadable one voids the answer for the rest of the abort. No new state, lock field or remote read.
- **Known limit at that point:** two locks taken outside tmux within one minute had identical records (closed by Change Request 3).
- **Files affected:** `aitask_premise_stale.sh`, `task-abort.md` and its `remote` prerenders, `tests/test_claims_workflow.sh`, `aidocs/framework/file_claims.md`.
- **Concern resolutions:** fixed in `aitask_premise_stale.sh` and `task-abort.md`; `file_claims.md` updated to match.

### Change Request 3 (2026-12-23 17:05)
- **Requested by user:** two sessions of one user, both outside tmux, can write identical lock records within a minute, so the comparison from Change Request 2 still confirmed the wrong lock.
- **Changes made:** for a lock without a session anchor, `<record>` now also covers `LOCKS_REF`, the lock-branch commit in the snapshot that `abort-check` already reads. A missing reference gives `ABORT_UNAVAILABLE`. A lock with an anchor is still compared by its record alone.
- **Trade-off:** for a lock without an anchor, any lock taken or released in the project between the answer and a check voids the answer. The abort then keeps the claim, the worktree and the lock, and names the commands that release it by hand.
- **Files affected:** `aitask_premise_stale.sh`, `task-abort.md` and its `remote` prerenders, `tests/test_claims_workflow.sh`, `aidocs/framework/file_claims.md`.
- **Concern resolutions:** fixed in `aitask_premise_stale.sh`; `task-abort.md` and `file_claims.md` updated to match.

## Final Implementation Notes
- **Actual work done:** everything in the plan. Planning writes `## Files to change`; `aitask_task_commit.sh` records it as proposed; the Checkpoint approves it, bound to the approved bytes when the answer carries a digest; re-entry restamps; Step 7 adds unlisted files; abort and archive clear. The sibling-overlap check from t666 is in the Complexity Assessment. The abort proves ownership through `aitask_premise_stale.sh abort-check` before it writes, before the clear and the cleanup, and before the release, which now comes last. The five allowlists have the helper, and the website has a `commands/claims.md` page.
- **Deviations from plan:**
  - The abort checks ownership again after its commit on the owned route too. The plan did that on the lockless route only.
  - `ABORT_UNVERIFIABLE` carries a `<record>`, and the explicit answer counts only while `--confirmed-record` still matches (`ABORT_CONFIRMED`).
  - `cross-repo-child-assignment.md` also writes child plans, so it names the file list as well.
  - The abort-order check in t2510_3's `tests/test_task_workflow_integration.sh` was updated: the lock release now follows the worktree cleanup.
- **Files added during implementation:** `tests/test_task_workflow_integration.sh`; `cross-repo-child-assignment.md` in `.claude/skills/task-workflow/`, in the three `remote` prerenders and as its golden.
- **Issues encountered:** t2510_3 was editing the same workflow files, so the text edits waited as a draft until it was committed. Six assertions in three test files fail on a clean copy of its commit `9fcfddea9`; they are listed below and were not fixed here. `test_frozen_reopen_live.sh` and `test_skill_render_task_workflow.sh` each failed once in parallel runs and passed when repeated.
- **Key decisions:** the commit hook shares one 10 s budget with the commit, because the board kills the helper at 15 s. The file-list rule sits in `planning.md`, after the shared plan-contract include. For a lock without a session anchor, the confirmation also covers the lock-branch commit, so any lock activity in the project voids it; the user accepted that trade-off.
- **Documentation review:** `commands/claims.md` level ok, prose ok, no reader test (intermediate), claims ok. `commands/_index.md` ok, ok, no level set (link list), claims ok. `concepts/locks.md` ok, ok, sub-agent reader (tested again after a fix), claims ok; two findings about older text left as they are. `concepts/plans.md` ok, ok, not tested again after one reworded sentence (the user's choice), claims ok; one finding about older text left as it is. `aidocs/framework/file_claims.md` has no reader level, like the other design docs; prose and claims ok. No page was deleted.
- **Upstream defects identified:**
  - `tests/test_prior_session_context_procedure.sh:293 — looks for the old POSTIMPL lead "first run the merge-target sync", which t2510_3 reworded in SKILL.md, so 3 assertions fail; tests/test_task_workflow_reentry_drift.sh:282 and :293 look for the same text, so 2 more fail`
  - `.claude/skills/task-workflow/integration-child.md:437 — test_no_unscoped_task_commit.sh reports this commit instruction as unscoped although it has a pathspec, so 1 assertion fails; either the instruction or the scanner needs a change`
  - `tests/test_task_workflow_reentry_drift.sh:430 — its negative controls edit the real workflow files in place, so tests that run beside it can fail, and other sessions can briefly read broken text`
- **Notes for sibling tasks:**
  - t1719: approved intent comes from `candidate_intent` or `ait claims scan`. The stamp runs before the drift check and the preflight on every approving route, so a warning placed at the preflight already sees this task's approved list.
  - t1343_3: a task that used `ait claims add` reads `unknown` (`own_runtime_proposed`), and so does any task whose plan changed after approval, closing notes included. Expect many `unknown` rows near the end of a task.
  - The rendered-text checks in `tests/test_claims_workflow.sh` (section `text`) pin the order of the abort and the Checkpoint. Run one section with `bash tests/test_claims_workflow.sh <section>`.
