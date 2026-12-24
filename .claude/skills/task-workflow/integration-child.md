# Integration Child Procedure

How a child task works when its parent declares an **integration branch**: the
child takes that branch as its base and its output, whatever the profile says,
and works in the parent's integration worktree (**shared** mode) or in a worktree
of its own cut from that branch (**own** mode).

`./.aitask-scripts/aitask_integration.sh` is the only place the mode is derived
(its header holds the output grammar). Never re-derive it from the parent's
frontmatter, the profile or the branch names.

**A child whose parent declares nothing never gets past the hooks.** Each hook in
`SKILL.md`, `planning.md`, `remote-drift-check.md` and `task-abort.md` falls
through on `NONE` with no open repair marker, and only then.

## Rules for every section

- **Run every helper from the main repository root** unless a section names
  another directory.
- **Capture each call in the `if` form** and keep its exit status:
  ```bash
  if cp_out="$(./.aitask-scripts/aitask_integration.sh child-plan <task_id> [--approved])"; then
    cp_rc=0
  else
    cp_rc=$?
  fi
  if rp_out="$(./.aitask-scripts/aitask_integration.sh repair-state <task_id>)"; then
    rp_rc=0
  else
    rp_rc=$?
  fi
  ```
  A non-zero exit, empty output or an unrecognised line is a **stop**, never
  `NONE`: show the helper's stderr and take `## Stop before work` when nothing
  has been worked on yet, else `## Evidence-preserving stop`.
- **Bind values again in each shell call.** `$integration_branch`, `$v_attempt` and
  `$verification_dir` below are shell variables, and shell state does not survive
  between calls: set them from the recorded values at the top of each command.
- **Work there only on proof.** Editing, verifying or committing in the
  integration worktree needs a `child-plan` answer with `AGREE`, `cut=yes`,
  `wt=USABLE` and `landing=none`. Only `## Step 7 fork` calls `ensure`.
- **The worktree and branch belong to the parent.** A child never removes them.

## Context variables

| Variable | Description |
|----------|-------------|
| `integration` | The fields of the last good `INTEGRATION:` answer, or `null` when the task is not an integration child. Set by `## Entry`. |
| `integration_mode` | `shared`, `own`, or `null` (not an integration child, or a manual-verification one). |
| `integration_phase` | `fresh`, `deferred` or `resume`. Set by `## Entry` on re-entry, else by `## Checkpoint entry`; kept once set. |
| `integration_returning` | `true` when the first `child-plan` answer of this run, in `## Entry`, was already `AGREE`; else `false`. Kept through every later header rewrite. |
| `integration_renewal` | `due` when a changed header waits for a new approval; `approved` once the user gave it in this run; else `null`. Set in `## Checkpoint entry` and by the Checkpoint's prompt, never by a profile. |
| `integration_abort` | `teardown` or `keep`, set by `## Abort guard` before the plan can be deleted. |
| `repair_paths` | The paths a verification repair wrote, relative to the integration worktree. Empty except inside a repair. |
| `verify_round` | Repair / re-verify rounds authorized in this session. Starts at 0. |
| `reservation` | Own mode, Step 9 only: `possible` or `none` — may this task hold the merge mutex? See `## Step 9 (own)`. |

## Codex restriction

An attended Codex session binds its approvals to the main checkout, so it cannot
approve work made in the integration worktree. Run:

```bash
if ./.aitask-scripts/aitask_gate.sh codex-attended; then
  ca_rc=0
else
  ca_rc=$?
fi
```

`ca_rc` = 1 → not attended; return. **Anything else counts as attended.** Then,
when the task is an integration child (the answer is not `NONE`) or its marker is
`open` / `ambiguous`:

- a fresh claim (Step 3 did not read the status `Implementing`, and the marker is
  `none` / `closed`) → `## Stop before work`;
- otherwise → `## Evidence-preserving stop`.

Reason: "integration children cannot be approved from an attended Codex session
until its approvals are checkout-aware — pick this task with another agent".

## Stop before work

Nothing has been worked on in this session, so the task goes back.

1. Execute the **Lock Release Procedure** (see `lock-release.md`).
2. Revert the status. This keeps any `plan_approved_at`:
   ```bash
   ./.aitask-scripts/aitask_update.sh --batch <task_id> --status Ready --assigned-to ""
   ./.aitask-scripts/aitask_task_commit.sh -m "ait: Revert t<task_id> to Ready (integration parent)" <task_file>
   ./ait git push
   ```
   `<task_file>` is **required**; parse the output per the **outcome contract** in
   `.claude/skills/ait-git/SKILL.md`.
3. Show the **Stopped** banner (see `workflow-end.md`) with `outcome=ready`, the
   caller's reason, next "\<the remedy the caller named\>, then
   `/aitask-pick <task_id>`", and end the workflow.

## Evidence-preserving stop

Work may exist that only this task's state explains. **Release nothing, revert
nothing, stage nothing, commit nothing and tear nothing down**: the lock stays
held and the status stays `Implementing`.

1. Show the reason, the `REPAIR:` line with the marker's path
   (`.aitask-gates/<task_id>/integration_repair` in the main checkout), the
   branch and worktree, and the `child-plan` answer.
2. Show the manual recovery:
   1. If the parent's declaration was changed or removed, restore it first.
   2. In the integration worktree, review the uncommitted edits. Some may belong
      to sibling tasks.
   3. A file that also holds a sibling's changes: agree with that task first who
      commits it. The next command takes the whole file.
      Then commit this child's own paths by name:
      `git commit -m "<type>: <description> (t<task_id>)" -- ":(literal)<path>"…`
   4. Close an `open` marker from the main checkout:
      `./.aitask-scripts/aitask_integration.sh repair-close <task_id> --commit <sha>`
      (or `--no-change` when nothing needed committing). An `ambiguous` marker
      cannot be closed: inspect the file, then delete it by hand.
   5. Re-pick the task.
3. Show the **Stopped** banner (see `workflow-end.md`) with `outcome=in-flight`,
   the reason, next "the recovery steps above, then `/aitask-pick <task_id>`",
   and end the workflow.

## Entry

The first action of Step 5 for a child task (**Step 5 route**), and of Re-entry
Routing once the branches and the worktree are resolved (**re-entry route**).

1. Run `child-plan <task_id>` — with `--approved` on the re-entry route — and
   `repair-state <task_id>`.
2. Execute `## Codex restriction`.
3. Marker `open` / `ambiguous` → `## Evidence-preserving stop`, whatever
   `child-plan` answered. Reason: "an interrupted verification repair is
   recorded".
4. `NONE` → set `integration` and `integration_mode` to `null` and **return**;
   the normal flow continues.
5. `DISAGREE:<reason>`, or `landing=` other than `none`:
   - Step 5 route → `## Stop before work`;
   - re-entry route → `## Evidence-preserving stop`.

   Name both sides (`header=` and `resolver=`), or the landing state. Never pick a
   side: either restore the parent's declaration, or re-plan the child.
6. Re-entry route only. Require `AGREE`, and the header's `Worktree:` equal to the
   path Re-entry Routing resolved. For `POSTIMPL` in shared mode also require
   `cut=yes` and `wt=USABLE`. Otherwise → `## Evidence-preserving stop`, naming
   `wt=`; `aitask_integration.sh resolve <task_id>` gives the recorded path
   (`found=`).
7. Set `integration` and `integration_returning` (`true` on `AGREE`, before any
   header is rewritten), and bind `base_branch` and `output_branch` to `branch=`.
   Display: "Parent t\<N\> declares integration branch \<branch\>; using it as
   base and output". When the profile sets `base_branch` or `output_branch`,
   append " — the parent's declaration wins over profile '\<name\>'".
8. Choose the mode:
   - **`AGREE`** → the header's `mode=`. Display: "\<mode\> mode, restored from
     the plan header". The profile's `create_worktree` is not consulted.
   - **`FRESH`** and `issue_type: manual_verification` → `integration_mode` stays
     `null`; skip item 9. `manual-verification.md` §0 picks the directory.
   - **`FRESH`** otherwise:
{# ---------- create_worktree ---------- #}{% if profile.create_worktree is defined and profile.create_worktree %}     profile '{{ profile.name }}' asks for a worktree per task → `own`.
     With `own=collision` the child cannot have a branch of its own →
     `## Stop before work`, reason "the integration branch has the name this
     child's own branch would need", remedy "pick it under a profile without
     `create_worktree: true`".
{% elif profile.create_worktree is defined or (profile.headless is defined and profile.headless) %}     profile '{{ profile.name }}' does not ask for a worktree per task →
     `shared`. Display: "working in the parent's integration worktree".
{% else %}     use `AskUserQuestion`:
     - Question: "Parent t\<N\>'s children land on '\<branch\>'. Where should this child work?"
     - Header: "Worktree"
     - Options:
       - "Shared integration worktree" (description: "Work directly on the integration branch, in \<worktree\>")
       - "Separate worktree cut from it" (description: "A branch of its own, merged into the integration branch afterwards") — omit this option when `own=collision`; with only one option left, take `shared` without asking.
{% endif %}{# ---------- end create_worktree ---------- #}9. Set `worktree_path` (`shared`: `worktree=`; `own`: `aiwork/<task_name>`) and
   use this as `<branch-flags>` in **every** externalize call, retries and Step 8
   included:
   ```
   [--profile "aitasks/metadata/profiles/<active_profile_filename>"] --integration-parent <N> --integration-worktree <mode>
   ```
   On the re-entry route also set `integration_phase=resume`. On the Step 5 route
   skip the rest of Step 5 and go to Step 6: nothing is created now.

## Checkpoint entry

Run at the top of `planning.md`'s Checkpoint, when `integration_mode` is set.

1. Keep an `integration_phase` that is already set. Otherwise: Step 3 read the
   status `Implementing` → `resume`; else the task had a `plan_approved_at` when
   it was picked → `deferred`; else `fresh`.
2. Run `child-plan <task_id>`:
   - `FRESH` — the plan was written before the child entered this mode → record
     the mode in it with `## Rewrite the plan header`.
   - `DISAGREE`, a `mode=` other than `integration_mode`, or no `AGREE` after
     the rewrite → `## Stop before work`.
3. Execute `## Sibling-concurrency warning`, unless it says not to show it again.
4. **Last, is a renewed approval due?** Only now, because items 2 and 3 can both
   rewrite the header in this same run. Run
   `./.aitask-scripts/aitask_gate.sh status <task_id>`:
   - no line starting `plan_approved: pending` → `integration_renewal` stays
     `null`; the Checkpoint goes on as the profile says.
   - such a line → a header was rewritten, in this run or an interrupted one,
     and nobody has approved the plan since.
{% if profile.headless is defined and profile.headless %}     Profile '{{ profile.name }}' cannot ask → `## Stop before work`, reason "the
     plan header changed and needs a renewed approval", remedy "pick it
     interactively".
{% else %}     Set `integration_renewal=due`. The Checkpoint's approval prompt then always
     runs, whatever the profile's `post_plan_action`. Only the user's answer
     "Start implementation" or "Approve and stop here" sets it to `approved`.
{% endif %}   - a non-zero exit → `## Stop before work`.

## Rewrite the plan header

The only way this procedure changes a header. An approval covers the header it
was given for, so an earlier one is re-opened **before** the header changes. An
interrupted rewrite then resumes at planning, never at implementation.

1. May the plan have been approved before? Yes when **any** of these holds:
   - `integration_phase` is `resume` or `deferred`;
   - `integration_returning` is `true`;
   - `./.aitask-scripts/aitask_gate.sh recorded-pass <task_id> plan_approved`
     exits 0.

   The ledger alone cannot say: a profile without `record_gates` never records an
   approval. On no → go to 3. On yes → record that a renewal is due, whatever the
   profile records:
   ```bash
   ./.aitask-scripts/aitask_gate_record.sh <task_id> plan_approved pending type=human note=integration-header-rewrite
   ```
   Then `./.aitask-scripts/aitask_gate.sh status <task_id>` must show a line
   starting `plan_approved: pending`: the recorder exits 0 even when its write
   fails. Otherwise **do not rewrite**; take `## Evidence-preserving stop`,
   reason "the earlier plan approval could not be re-opened".
2. Clear the deferred-plan marker, which claims the same approval, and commit it:
   ```bash
   ./.aitask-scripts/aitask_update.sh --batch <task_id> --plan-approved-at ""
   ./.aitask-scripts/aitask_task_commit.sh -m "ait: Re-open plan approval of t<task_id>" <task_file>
   ```
   When the task file still has a `plan_approved_at`, stop as in 1.
3. Rewrite and commit:
   ```bash
   ./.aitask-scripts/aitask_plan_externalize.sh <task_id> --force --internal "<plan_file>" <branch-flags>
   ./.aitask-scripts/aitask_task_commit.sh -m "ait: Update plan for t<task_id>" <plan_file>
   ```
   It must print `OVERWRITTEN:`, and `child-plan <task_id>` must answer `AGREE`
   with the mode in `<branch-flags>`.

The Checkpoint's approval that follows is the new one. `## Renew the approval`
settles the record.

## Renew the approval

Runs **before** anything records a plan approval: in Step 7 ahead of **Record
plan-approved gate**, and in `plan-approved-stop.md`. It runs under every profile,
because a `pending` that is never settled would ask again on every pick.

1. Run `./.aitask-scripts/aitask_gate.sh status <task_id>`. No line starting
   `plan_approved: pending` → return; nothing is due.
   With such a line and `integration_renewal` anything but `approved` → **record
   no approval**, here or in the caller: nobody approved the changed header →
   `## Evidence-preserving stop`, reason "the plan header changed and was not
   approved again".
2. Record the approval, then check that it landed:
   ```bash
   ./.aitask-scripts/aitask_gate_record.sh <task_id> plan_approved pass type=human note=integration-renewal
   ./.aitask-scripts/aitask_gate.sh recorded-pass <task_id> plan_approved
   ```
   When the second command does not exit 0, warn "The renewed approval of
   t\<task_id\> could not be recorded; the next pick asks for it again." and
   continue. When it does, the caller's own **Record plan-approved gate** is done:
   skip it.

## Sibling-concurrency warning

Advisory. It never stops, approves or records anything.

1. Run `./.aitask-scripts/aitask_integration.sh active-children <N> --exclude <task_id>`.
   A non-zero exit → say "whether a sibling is in flight is **unknown**, not none"
   and return. `NONE` as the first line → return without displaying anything.
2. List every `ACTIVE:<id>|<mode>|<plan>` sibling. Then run the checker as
   `parallel-admission-checker.md` describes, with `--plan "<plan_file>"`, and show
   only the `OVERLAP:` rows that name one of these siblings. An unusable checker
   or `UNCHECKABLE` → "likely file overlap is unknown (\<cause\>)".
3. When this child and a listed sibling are both `shared`, say that they share
   one worktree **and one Git staging area**, give the `DIRTY:` count, and state
   the rule: every commit names its own paths.
4. **May a switch to a separate worktree be offered?** Only when
   `integration_mode` is `shared`, `child-plan` says `own=ok`, and
   `./.aitask-scripts/aitask_integration.sh child-edits <task_id>`, run now, says:
   - phase `fresh` and `integration_returning` is `false` → `commits=0` and
     `repair=none` or `closed` (uncommitted entries belong to siblings);
   - anything else → `CHILD_EDITS:none`. A returning child may own the
     uncommitted entries even in phase `fresh`: a drift or overlap stop clears
     `plan_approved_at` and leaves its edits in the shared worktree.

   When it is not offered because edits have started, say so: unfinished edits are
   never moved between worktrees.
5. Ask:
{% if profile.headless is defined and profile.headless %}   profile '{{ profile.name }}' never prompts, so the display above is all. Return.
{% else %}   use `AskUserQuestion` (skip the question when only "Continue" would be left):
   - Question: the sibling lines from items 2-4, then "How would you like to proceed?"
   - Header: "Siblings"
   - Options, phase `fresh` / `deferred`:
     - "Continue to plan approval" (description: "To wait for the siblings, choose 'Approve and stop here' at the next prompt")
     - "Use a separate child worktree" — only when item 4 allows it
   - Options, phase `resume`:
     - "Continue" (description: "Go on with the implementation")
     - "Back to plan approval" (description: "Return to the plan prompt, where 'Approve and stop here' waits for the siblings")
     - "Use a separate child worktree" — only when item 4 allows it
{% endif %}
**Switching.** Set `integration_mode=own`, `worktree_path=aiwork/<task_name>`, and
`--integration-worktree own` in `<branch-flags>`, then execute
`## Rewrite the plan header`. No edits are moved.

**Where to go next:**

- phase `fresh` / `deferred` → on to the Checkpoint's approval prompt, which
  approves the header as it now reads.
- phase `resume`, "Continue" → back to the caller.
- phase `resume`, "Back to plan approval" **or after a switch** → `planning.md`'s
  **Checkpoint**, keeping `integration_phase=resume`; do not show this warning
  again on that pass. Its approval prompt always runs here, whatever the
  profile's `post_plan_action`: it is the renewed approval a changed header needs.
  "Start implementation" → Step 7, which records the new approval; skip only its
  task-creating steps, as Re-entry Routing's `IMPLEMENT` route does. "Approve and
  stop here" → a deferred stop.
  **Never go from a switch to `## Step 7 fork` without it.**

## Step 7 fork

Replaces Step 7's **Deferred worktree fork** block when `integration_mode` is set.

1. Run `child-plan <task_id> --approved`. It must be `AGREE` with the `parent=`,
   `branch=` and `mode=` that were approved. Otherwise →
   `## Evidence-preserving stop`, reason "the integration declaration changed
   after the plan was approved".
2. Cut or confirm the parent's worktree:
   ```bash
   if en_out="$(./.aitask-scripts/aitask_integration.sh ensure <N>)"; then
     en_rc=0
   else
     en_rc=$?
   fi
   ```
   - `CREATED <path>` / `EXISTS <path>`, then `DATA <state>` → continue. With
     `DATA NOT_INITIALIZED`, warn that `ait setup` repairs the task-data checkout.
   - `NOT_INTEGRATION`, `REFUSED <code>`, or any other non-zero exit →
     `## Evidence-preserving stop`, showing the recovery the helper printed on
     stderr. Never carry that recovery out yourself.
3. Run `child-plan <task_id> --approved` again: the same identity, now with
   `cut=yes`, `wt=USABLE` and `landing=none`. Otherwise →
   `## Evidence-preserving stop`.
4. **Shared** → work in `<main root>/<worktree_path>`. Leave alone every
   uncommitted entry you did not make.
5. **Own** → run Step 7's **Reuse check** for `<task_name>`. `USABLE` → execute
   `### Check a reused worktree`; `NONE` → it is cut below; any other state →
   stop as that check says. Then cut it if needed, link the data layout and
   confirm the result, in one command from the main root:
   ```bash
   wt_path="<the classifier's path for USABLE; empty for NONE>"
   own_ok=no
   if [ -n "$wt_path" ] || {
     mkdir -p "$(dirname "$worktree_path")" &&
     git worktree add -b aitask/<task_name> "$worktree_path" "refs/heads/$integration_branch"
   }; then
     [ -n "$wt_path" ] || wt_path="$worktree_path"
     if ./.aitask-scripts/aitask_init_data.sh --link-worktree "$wt_path"; then
       if own="$(./.aitask-scripts/aitask_task_worktree.sh resolve <task_name>)" &&
          [ "$own" = "USABLE $(cd "$wt_path" && pwd -P)" ]; then
         own_ok=yes
       fi
     fi
   fi
   echo "OWN_WORKTREE:$own_ok:$wt_path"
   ```
   `integration_branch` is a shell variable bound to `branch=`. The full ref name
   matters: a tag can share the short one.
   - `OWN_WORKTREE:yes:<path>` → work in `<path>`. With `NOT_INITIALIZED` above
     it, warn that `ait setup` repairs the task-data checkout.
   - `OWN_WORKTREE:no:…` → the cut failed, the link was refused, or
     `aitask/<task_name>` is not what is checked out there →
     `## Evidence-preserving stop`, showing the output. Never work in, link or
     clear a directory that was already in the way.

### Check a reused worktree

`USABLE` says only that `aitask/<task_name>` is checked out there, not that it
was cut from the integration branch.

```bash
if git merge-base --is-ancestor "refs/heads/$integration_branch" "refs/heads/aitask/<task_name>"; then
  anc_rc=0
else
  anc_rc=$?
fi
echo "ANCESTRY_RC:$anc_rc"
```

- 0 → the integration tip is in its history; reuse it. Reusing, here and below,
  means going on to item 5's command, which links it.
- 1 → the integration tip is missing. That is normal when siblings landed after
  this child was cut, and wrong when the checkout was cut from somewhere else.
{% if profile.headless is defined and profile.headless %}  Profile '{{ profile.name }}' cannot ask → `## Evidence-preserving stop`,
  naming both possibilities.
{% else %}  Show both sides, then ask:
  ```bash
  git merge-base "refs/heads/$integration_branch" "refs/heads/aitask/<task_name>"
  git log --oneline -n 20 "refs/heads/aitask/<task_name>..refs/heads/$integration_branch"
  git log --oneline -n 20 "refs/heads/$integration_branch..refs/heads/aitask/<task_name>"
  ```
  Use `AskUserQuestion`:
  - Question: "The existing worktree for t\<task_id\> does not contain the latest commit of '\<branch\>'. It may be an older fork that siblings have moved past, or a checkout cut from another branch. \<what the logs show\>. Work in it?"
  - Header: "Reuse"
  - Options:
    - "Stop and inspect" (description: "Keep everything as it is and look at the worktree first")
    - "Reuse it" (description: "It is this child's fork of the integration branch, only older")

  "Stop and inspect" → `## Evidence-preserving stop`. Never rebase or re-cut it.
{% endif %}- Anything else → the inspection failed → `## Evidence-preserving stop`.

## Step 8 commit

Step 8 runs as written, with these differences:

- `git status`, `git diff --stat`{% if profile.doc_review is defined and profile.doc_review %}, the documentation-review commands{% endif %} and the
  code commit run **in the directory Step 7 chose**. Plan and task commits stay
  at the main root. In shared mode the change summary shows siblings' uncommitted
  edits too: say which entries are this task's.
- **Never stage or commit a path you did not change.** Name every path literally:
  `":(literal)<path>"`. A plain `[id].md` pathspec also matches `i.md`.
- **Shared mode: `### Check for mixed files` runs immediately before the commit.**
- The commit:

{% if profile.doc_review is defined and profile.doc_review %}  ```bash
  if ./.aitask-scripts/aitask_doc_review.sh guard <task_id> \
       --committing <doc page in the commit that exists>... \
       --committing-deleted <doc page in the commit that was removed>... \
       -- <documentation set>...; then
    git add -- ":(literal)<untracked file>"... &&    # drop this line if all are tracked
    git commit -F - -- ":(literal)<changed file>"... <<'MSG'
  <issue_type>: <description> (t<task_id>)

  <optional imported contributor block>
  <optional code-agent trailer>
  MSG
  else
    rc=$?
    echo "DOC_GUARD_FAILED:$rc"
    exit "$rc"
  fi
  ```
{% else %}  ```bash
  git add -- ":(literal)<untracked file>"... &&    # drop this line if all are tracked
  git commit -F - -- ":(literal)<changed file>"... <<'MSG'
  <issue_type>: <description> (t<task_id>)

  <optional imported contributor block>
  <optional code-agent trailer>
  MSG
  ```
{% endif %}- Step 8e: `REV` = `--rev refs/heads/<integration branch>` in shared mode. Own
  mode keeps `--rev aitask/<task_name>`.

### Check for mixed files

A literal path commits the file **as it is in the worktree** and replaces what was
staged for it. A sibling's unstaged lines go into the commit; its staged lines go
in too, or are lost when the worktree no longer has them. For each file about to
be committed, read both halves separately:

```bash
git diff --cached -- ":(literal)<path>"    # staged
git diff -- ":(literal)<path>"             # unstaged
```

`git diff HEAD` is not enough: it hides a staged line that the worktree has put
back. Read an untracked file in full. Every change must be one this session made, or one that
this task's plan plainly calls for.

When any file holds a change that is not this task's, or you cannot tell:
**commit none of the files.** Take `## Evidence-preserving stop`, reason "\<path\>
also holds changes this task did not make", naming the lines. Never split the
file, stage part of it, or undo the other lines yourself.

## Step 9 verification (shared)

Every route into Step 9 with `integration_mode=shared` runs this instead of
Step 9's separate-branch block: the work is already on the integration branch, so
there is no merge approval, no merge and no merge reservation.

`repair_paths` starts empty and `verify_round` starts at 0.

**Step 1 — prove the workspace.** Run `child-plan <task_id> --approved` and
`repair-state <task_id>`. Require `AGREE`, `mode=shared`, the same `parent=` and
`branch=`, `cut=yes`, `wt=USABLE`, `landing=none`, and marker `none` / `closed`.
Otherwise → `## Evidence-preserving stop`. Never call `ensure` here. Set
`verification_dir` = `<main root>/<worktree_path>`.

**Step 2 — other uncommitted work.** Read the `DIRTY:` line of
`active-children <N> --exclude <task_id>`. Above 0, the verdict will also cover
uncommitted work this child does not own.
{% if profile.headless is defined and profile.headless %}Verify anyway, and note the count in the plan's Final Implementation Notes.
{% else %}Use `AskUserQuestion` with that sentence, header "Uncommitted", options "Verify
anyway" / "Stop in flight" (→ `### Stop in flight`).
{% endif %}
**Step 3 — one attempt.** In `verification_dir`, in this order:

```bash
if v_attempt="$(git rev-parse --verify --quiet "refs/heads/$integration_branch")"; then
  if ga_out="$(./ait gates run <task_id> --fresh-attempt)"; then
    ga_rc=0
  else
    ga_rc=$?
  fi
  printf '%s\n%s\nGA_RC:%s\n' "$v_attempt" "$ga_out" "$ga_rc"
else
  echo "NO_REVISION"
fi
```

- `v_attempt` is the revision this attempt verifies. Read it **before** the
  attempt, so a commit that lands during it is noticed later. Never read it again
  afterwards. `NO_REVISION` → no gate was run → `### Stop in flight`.
- `--fresh-attempt` runs every machine gate once and ignores cached passes; the
  plain run would accept a pass recorded before this change.
- Read the one `ATTEMPT:<id>|set=…|verdict=…|ran=…|not_run=…|kept=…` line. It is
  the last line. None, or more than one, is an infrastructure failure.
- `set=empty` → no gate is active. Run the block of `build-verification.md` §1 in
  `verification_dir` and classify it by its §2-§5 and §7. Do not use §6's own
  fix loop: `### Authorize round` below bounds the rounds. Record the result as
  Step 9's **Record build-verified gate** says, when `SKILL.md` has that block.

**Step 4 — act on the outcome.** The first matching row applies:

| Outcome | Then |
|---|---|
| `verdict=error`, `ga_rc` not 0, no single `ATTEMPT:` line, or build §2 | `### Stop in flight`: diagnose the verifier, not the code |
| `verdict=pending` | `### Stop in flight`, naming the gates in `not_run=` |
| `verdict=pass`, or `set=empty` with build `pass` / `skip` / `none`; `repair_paths` empty | `### Post-pass phase` |
| `fail` caused by this task | `### Authorize round` → `### Begin repair` → fix it, adding every file you write to `repair_paths` → `### Finish repair` → Step 1 |
| gate `fail`, none of it caused by this task | `### Pre-existing gate failure` |
| legacy build `fail`, not caused by this task | log it under "Build verification" in the plan's Final Implementation Notes → `### Post-pass phase` |

### Authorize round

Own mode: "Stop in flight" with `reservation=possible` goes through
`### Release, then stop`.

Runs **before** every return to Step 1. When `verify_round` is 3 or more:
{% if profile.headless is defined and profile.headless %}`### Stop in flight`.
{% else %}use `AskUserQuestion` — "Verification has already been repeated 3 times. Keep
going?", header "Rounds", options "Keep fixing — 3 more rounds" (set
`verify_round` to 0) / "Stop in flight" (→ `### Stop in flight`).
{% endif %}Then add 1 to `verify_round`.

### Begin repair

Before the first write, from the main root:

```bash
./.aitask-scripts/aitask_integration.sh repair-open <task_id>
```

It prints `REPAIR:open|<ts>|<nonce>|…`; confirm that `repair-state` prints the
same nonce. Otherwise `### Stop in flight` before writing anything. While the
marker is open nothing archives, aborts or re-plans this task.

### Finish repair

1. From the main root, sort the files the repair wrote:
   ```bash
   ./.aitask-scripts/aitask_integration.sh repair-paths <task_id> -- <every path in repair_paths>...
   ```
   Paths are relative to `verification_dir`; the helper inspects that worktree
   itself. `KEEP:<path>` is to be committed. `DROP:<reason>|<path>` is not: list
   those with their reasons. **A non-zero exit is not "nothing changed"** →
   `## Evidence-preserving stop`, showing its stderr.
2. Commit exactly the `KEEP:` paths through `## Step 8 commit`. The message is
   `<issue_type>: <description> (t<task_id>)`.
3. Close the marker from the main root, passing **all** of `repair_paths` again:
   ```bash
   ./.aitask-scripts/aitask_integration.sh repair-close <task_id> --commit <sha> -- <every path in repair_paths>...
   ```
   Use `--no-change` instead of `--commit <sha>` only when item 1 printed no
   `KEEP:` line. The helper refuses to close while any of the paths still has an
   uncommitted change.
4. On a successful close, **clear `repair_paths`**. When the commit or the close
   fails, keep `repair_paths` and take `## Evidence-preserving stop`.

### Post-pass phase

The attempt passed and no repair is uncommitted.

1. Run plain `./ait gates run <task_id>` once in `verification_dir`, and handle its
   human and procedure lines as Step 9 describes. Procedure skills run in
   `verification_dir`.
2. **When a procedure is about to write its first real file** (after its own
   applicability checks; for `docs_updated`, at the first page its Apply step
   changes), run `### Authorize round` → `### Begin repair` first.
   The files it writes join `repair_paths` → `### Finish repair` → Step 1. A
   procedure that writes nothing triggers nothing.
3. Do Step 9's plan-completeness check now, and commit the plan. Writing the
   Final Implementation Notes takes time in which a sibling can commit, so
   nothing slow may come after item 4's comparison.
4. **Archive only through this command**, from the main root: the first time, and
   again each time a gate was resolved. It compares the branch with the verified
   revision and archives in one step:
   ```bash
   v_attempt="<the revision Step 3 printed>"
   if now="$(git rev-parse --verify --quiet "refs/heads/$integration_branch")"; then
     if [ "$now" = "$v_attempt" ]; then
       ./.aitask-scripts/aitask_archive.sh <task_id>
     else
       echo "BRANCH_MOVED:$v_attempt:$now"
     fi
   else
     echo "NO_REVISION"
   fi
   ```
   `NO_REVISION` → `### Stop in flight`. `BRANCH_MOVED` → a sibling's commit landed
   after the verified revision, and nothing was archived → `### Authorize round`
   → Step 1. Otherwise read the archive script's output as Step 9 describes. On
   `GATE_PENDING:`, "Resolve now & archive" is for human and procedure gates only,
   and item 2 covers any file one writes. A listed machine gate →
   `### Authorize round` → Step 1.

A sibling's *uncommitted* edits made after the attempt are not noticed. They are
not on the branch, and that sibling's own verification covers them.

### Pre-existing gate failure

Record `./ait gate fail <task_id> <gate> --reason "…"` for each such gate, and log
it in the plan's Final Implementation Notes. **Do not archive.**
{% if profile.headless is defined and profile.headless %}`### Stop in flight`.
{% else %}Use `AskUserQuestion`, header "Gates": "Retry after fixing the cause outside this
child" (→ `### Authorize round` → Step 1) / "Defer — keep in-flight" (→
`### Stop in flight`).
{% endif %}In own mode the retry returns to the place that `## Step 9 (own)` names.

### Stop in flight

The code is committed (own mode: on `aitask/<task_name>` until it is merged); only
the ending is missing. Keep
the lock and the status. Execute the **Task-Data Push Procedure** (see
`task-data-push.md`), then **Step 9b**, then show the **Stopped** banner (see
`workflow-end.md`) with `outcome=in-flight`, the reason, next
"`/aitask-pick <task_id>` to resume at verification", and end the workflow.

## Step 9 (own)

The child's branch `aitask/<task_name>` is merged into the integration branch,
**in the parent's integration worktree** and under the merge mutex, then verified
there. The main checkout is never switched. This runs instead of Step 9's
separate-branch block.

**A fix is always made and committed in the child's own worktree, then merged
again.** Nobody edits the integration worktree here, so `repair-open`,
`handoff-repair` and `repair_paths` are not used. `verify_round` starts at 0.

**`reservation` decides how to stop.** It says whether this task may hold the
merge mutex: `possible` or `none`. Never assume it. Item 0 reads it, the first
`begin` of item 4 sets it to `possible`, and only a `finish` or `abort` that
reports the release sets it back to `none`.

- `possible` → every stop goes through `### Release, then stop`. The other stops
  release nothing, and a live session's reservation blocks every other merge.
- `none` → stop directly, with **no broker call**.

**0. Read the reservation**, before anything can stop. An earlier run of this
session may have been interrupted while holding it: `cleanup` never releases.

```bash
./.aitask-scripts/aitask_merge_task.sh status
```

- `FREE`, `FREE_GUARD_PRESENT:…`, or `HELD:` with **another** task id first →
  `none`. Leave another holder alone.
- `HELD:<task_id>|…` → `possible`, whichever session holds it.
- `HOLDER_INCOMPLETE:…`, a non-zero exit or any other line → **unknown**, never
  `none` → `### Stop in flight`, showing `merge-broker.md` `## Recovery ladder`.

**1. Prove the workspace.** Shared Step 1, with `mode=own` instead of
`mode=shared`. When it fails → `## Evidence-preserving stop`. `verification_dir` =
`<main root>/<worktree= of child-plan>`: the **integration** worktree.

**2. Is there still a branch to merge?** Look for `refs/heads/aitask/<task_name>`
with `git show-ref --verify --quiet`.

- It exists → item 3.
- Missing, and `aitask_integration.sh child-edits <task_id>` reports `commits=`
  above 0 → an earlier run merged it and cleaned up. With `reservation=none` →
  `### Verify work already merged`. With `possible`, that run stopped between
  `cleanup` and `finish`, so **settle the reservation first**:
  `./.aitask-scripts/aitask_merge_task.sh finish "<task_id>"`
  - `RELEASED` / `NOT_HELD` / `NOT_HOLDER:…` → not held by this task any more →
    `none` → `### Verify work already merged`.
  - `RETAINED:release_failed` → `### A failed release`.
  - `NOT_OWNER_SESSION:…` → another session of this task holds it. Never force it
    → `### Stop in flight`, showing the recovery ladder.
  - `HOLDER_INCOMPLETE`, or a non-zero exit → unknown → the same stop.
- Missing otherwise → `## Evidence-preserving stop`.

**3. Commit, then ask.** Prove the own worktree first: `### Restore the own
worktree`. Uncommitted work of this task there is then committed through
`## Step 8 commit`: only commits are merged.

Then run Step 9's **Probe the merge queue**, its **NON-SKIPPABLE** merge approval
and its merge-approved record, with `$output_branch` = the integration branch.
Add to the question: "This also covers merging this task's own follow-up fixes
again in this session." In attended Codex leave that sentence out: there an
approval is bound to one commit, and `### Merge a later commit` asks again. On
"No, not yet" → stop.

**4. Merge.** Execute `merge-broker.md` `## Entry — acquire the reservation and
merge` from the main root, with the integration worktree named:

```bash
./.aitask-scripts/aitask_merge_task.sh begin "<task_id>" "$integration_branch" "aitask/<task_name>" --in-worktree "<worktree= of child-plan>" --wait-secs 120
```

Its verdict table applies, with these differences:

- `verification` in its `continues-to` column means item 5. Every stop it names
  is `### Release, then stop`.
- `DIRTY_TREE` → the edits are in the **integration worktree** and belong to
  siblings working there. Never commit, stash or undo them. List them.
{% if profile.headless is defined and profile.headless %}  Then stop.
{% else %}  Use `AskUserQuestion`, header "Uncommitted": "Retry" (→ item 4) / "Stop in flight".
{% endif %}- `MERGE_CONFLICT` → resolve and commit **in the integration worktree**, or abort.
- `APPROVAL_REFUSED:…` on stderr (exit 2) → `### Merge a later commit`, once. The
  same answer again → `### Release, then stop`.
- **Any other non-zero exit is not a verdict**, and on a repeated `begin` the reservation
  can still be held → `### Release, then stop`, showing stderr.

**5. Verify.** Shared Step 3 in `verification_dir`, still holding the reservation.
This table replaces the stops and routes named there. The first matching row
applies:

| Outcome | Then |
|---|---|
| `verdict=error`, `ga_rc` not 0, no single `ATTEMPT:` line, `NO_REVISION`, or build §2 | `### Release, then stop`: diagnose the verifier, not the code |
| `verdict=pending` | `### Dispatch an unmet procedure gate`; when none can be dispatched → `### Release, then stop`, naming the gates in `not_run=` |
| `verdict=pass`, or `set=empty` with build `pass` / `skip` / `none` | item 6 |
| `fail` caused by this task | `### Fix and merge again` |
| gate `fail`, none of it caused by this task | `finish` by `merge-broker.md`'s table (`RETAINED:…` → `### A failed release`), then `### Pre-existing gate failure`; its retry returns to item 4 |
| legacy build `fail`, not caused by this task | log it under "Build verification" in the plan's Final Implementation Notes → item 6 |

**6. Human and procedure gates.** A fresh attempt never runs these, and says
`pass` when a task has no others. So run plain `./ait gates run <task_id>` once in
`verification_dir`, still holding the reservation:

- a procedure gate (`needs agent`) → `### Dispatch an unmet procedure gate`;
- a pending human gate → surface it, never self-signal → `### Release, then stop`;
- `fail`, `error` or `blocked:` → the matching row of item 5's table.

**7. Complete**, in exactly this order:

1. Step 9's plan-completeness check; commit the plan.
2. `./.aitask-scripts/aitask_gate.sh archive-ready <task_id>` must print `ALL_PASS`
   or `NO_GATES`. Otherwise → `### Release, then stop`, **before** the cleanup:
   the branch is what a later run merges.
3. `git rev-parse "refs/heads/$integration_branch"` must still be the `v_attempt`
   that Step 3 printed. Otherwise a sibling committed → `### Authorize round` →
   item 4.
4. `cleanup --task-complete`, then `finish`, by `merge-broker.md` `## Exit —
   cleanup and release`. No `--in-worktree` here: the reservation remembers it. Go
   on **only** after `CLEANED` **and** a `finish` that said `RELEASED` or
   `NOT_HELD`. A `finish` that said `RETAINED:…` → `### A failed release`. Anything
   else never archives → `### Release, then stop`.
5. The guarded archive command of `### Post-pass phase` item 4, and nothing else,
   archives. `BRANCH_MOVED` there → `### Authorize round` →
   `### Verify work already merged`. `NO_REVISION` or `GATE_PENDING:` →
   `### Stop in flight`. Otherwise read its output as Step 9 describes.

### Restore the own worktree

Run `aitask_task_worktree.sh resolve <task_name>`. `USABLE <path>` → reuse it;
`NONE` → it is added back below; any other answer → `## Evidence-preserving stop`.
In **both** cases link the task data and confirm the result, in one command from
the main root. Without the link, `./ait` and `./ait git` find no task data there.

```bash
wt_path="<the path of USABLE; empty for NONE>"
own_ok=no
if [ -n "$wt_path" ] || {
  mkdir -p aiwork && git worktree add "aiwork/<task_name>" "aitask/<task_name>"
}; then
  [ -n "$wt_path" ] || wt_path="aiwork/<task_name>"
  if ./.aitask-scripts/aitask_init_data.sh --link-worktree "$wt_path"; then
    if own="$(./.aitask-scripts/aitask_task_worktree.sh resolve <task_name>)" &&
       [ "$own" = "USABLE $(cd "$wt_path" && pwd -P)" ]; then
      own_ok=yes
    fi
  fi
fi
echo "RESTORED_WORKTREE:$own_ok:$wt_path"
```

- `RESTORED_WORKTREE:yes:<path>` → `<path>` is the own worktree. With
  `NOT_INITIALIZED` above it, warn that `ait setup` repairs the task-data checkout.
- `RESTORED_WORKTREE:no:…` → `## Evidence-preserving stop`, showing the output.
  Commit, repair and dispatch nothing there, and never clear a directory that was
  in the way.

### Fix and merge again

`### Authorize round` → fix it in the child's own worktree → `## Step 8 commit` →
`### Merge a later commit`.

### Merge a later commit

Used for **every** commit this task makes on its branch after the merge approval: a
fix, or what a procedure gate wrote. `begin` re-enters the reservation this task
already holds.

1. Ask whether the standing approval covers the branch as it is now. It only reads:
   ```bash
   ./.aitask-scripts/aitask_gate.sh merge-guard "<task_id>" "$integration_branch" "aitask/<task_name>"
   ```
   - Exit 0 (`MERGE:unguarded`, or `MERGE:approved|…`) → item 4.
   - Anything else → the approval was for another commit. Ask item 3's
     **NON-SKIPPABLE** merge approval again, naming the new commit, and record it.
     "Yes" → item 4. Never go to item 4 without it: `begin` would refuse.
2. "No, not yet", or an approval that could not be asked or recorded →
   `### Release, then stop`: the earlier merge of this run still holds the mutex.

### Dispatch an unmet procedure gate

No attempt ever runs a procedure gate. One that comes **before** a machine gate
therefore leaves every fresh attempt `pending` (`upstream_pending`) until it is
dispatched here.

1. A gate can be dispatched when **both** of these name it. The first lists the
   unmet procedure gates, the second the gates whose predecessors are met:
   ```bash
   ./.aitask-scripts/aitask_gate.sh procedure-gates <task_id>
   ./.aitask-scripts/aitask_run_gates.sh unlocked <task_id>
   ```
   A non-zero exit from either → unknown → stop. No common gate → return: what
   is missing is a human signal or a blocked gate.
2. Take the first one — **never the same gate twice** without a new commit of this
   task in between. Run `aitask_gate.sh begin-procedure <task_id> <gate>`, then
   follow its skill as Step 8 does, writing only **in the child's own worktree**.
   Before its first real write: `### Authorize round`.
3. Then, by what it recorded:
   - `pass` or `skip`, and it wrote files → commit them there through
     `## Step 8 commit` → `### Merge a later commit`, then verify them.
   - `pass` or `skip`, and it wrote nothing → item 5, with a **new** fresh attempt:
     machine gates behind it can run now.
   - `fail`, or nothing → stop, naming the gate.

### Verify work already merged

The branch was merged and cleaned up, and this task holds no reservation. **Enter
only with `reservation=none`, and make no broker call**: no `begin`, `cleanup`,
`finish` or `abort`, here or in a section this one uses. Every stop is a plain
`### Stop in flight`, the round limit of `### Authorize round` included.

Run item 1, then shared Step 3 in `verification_dir`.

- `pass` (or `set=empty` with build `pass` / `skip` / `none`, or an unrelated legacy
  build `fail` that you logged) → plain `./ait gates run <task_id>` once, as in item
  6 → item 7's steps 1, 2 and 5.
- An unmet procedure gate that can be dispatched → `### Dispatch an unmet
  procedure gate`, reading the change in `verification_dir`. **Stop before its
  first write**: no own branch is left to commit on. After a `pass` or `skip` that
  wrote nothing → this section again.
- `BRANCH_MOVED` → `### Authorize round` → this section again.
- A gate `fail` that this task did not cause → `### Pre-existing gate failure`; its
  retry returns to this section.
- **Everything else stops, and archives nothing:** `error`, `pending` with nothing
  to dispatch, no single `ATTEMPT:` line, `NO_REVISION`, a pending human gate, a
  gate that is not satisfied, or a `fail` this task caused. For that last one name
  the remedy: `git branch aitask/<task_name> refs/heads/<integration branch>`,
  then `### Restore the own worktree`, commit the fix there, re-pick.

### A failed release

A `finish` or `abort` answered `RETAINED:…`: the release was tried and failed, so
the merge mutex is **still held**. Do **not** run `finish` or `abort` again in this
run, and archive nothing. Show `merge-broker.md` `## Recovery ladder` and the
broker's `status`, which names a leaked guard and the command that clears it. Then
`### Stop in flight`, its reason saying that the mutex is still held. After the
guard is cleared, a re-pick settles the reservation in items 0 and 2.

### Release, then stop

`RETAINED:…` from any `finish` or `abort` of this run, here included →
`### A failed release` instead.

1. Run the broker's `status`. `FREE`, or `HELD:` by another task → nothing of ours
   is held → `### Stop in flight`. Unreadable → `### Stop in flight`, saying the
   mutex state is **unknown** and showing the recovery ladder.
2. Held by this task:
   - **this run** saw `MERGE_OK` or committed the conflict resolution, and no later
     `begin` parked a merge → `finish "<task_id>"`;
   - an earlier run left it, and `git -C "<verification_dir>" rev-parse -q --verify
     MERGE_HEAD` succeeds → somebody may have resolved part of that conflict. Do
     not abort it → step 4;
   - anything else, a refused repeat of `begin` included → `abort "<task_id>"`. It
     acts only on the directory the reservation records.
3. `RELEASED`, `ABORTED` or `RELEASED_NO_MERGE` → `### Stop in flight`.
4. `ABORT_FAILED` / `ABORT_UNSAFE`, or an unfinished merge from step 2 → the mutex
   is **still held**. Show the verdict and `git -C "<verification_dir>" status`.
   `force-release` refuses while this session lives, so it is no way out here.
{% if profile.headless is defined and profile.headless %}   Keep it held.
{% else %}   Use `AskUserQuestion`, header "Merge mutex":
   - "Keep it held" (description: "No other task can merge until you recover the worktree by hand and run `finish`")
   - "Release it, leave the worktree as it is" (description: "Runs `finish`. The next merge there is refused until the worktree is cleaned")
{% endif %}   Any other verdict → by `merge-broker.md`'s tables.
5. `### Stop in flight`. Its reason says what was **observed**: the mutex is
   released, or it is **still held** and how to release it.

## Early archival guard

Before **every** archival offer that Step 3 makes for a child task: Check 1
(status `Done`), and Check 4 once `archive-ready` said `ALL_PASS`, before the
review hold. Run `repair-state` and `child-plan --approved`.

`NONE` with marker `none` / `closed` → that check continues unchanged. Anything
else → make **no** archival offer: neither a `Done` status nor recorded passes
prove the integration branch as it is now. Then:

- **Check 4** → skip the rest of the check and continue to Check 5.
- **Check 1** → change nothing: no claim, no status write, no lock release. Show
  the `child-plan` answer and the `REPAIR:` line, with the recovery steps of
  `## Evidence-preserving stop` for an `open` or `ambiguous` marker. Then show the
  **Stopped** banner (see `workflow-end.md`) with `outcome=unchanged`, reason
  "Done, but its work on the integration branch is not verified", next "finish
  any open repair, set the status back to `Implementing` with
  `./.aitask-scripts/aitask_update.sh --batch <task_id> --status Implementing`,
  then `/aitask-pick <task_id>`", and end the workflow.

## Abort guard

The **first action** of `task-abort.md` for a child task, before its questions, the
lock release, the approval re-opens and the status revert.

1. Run `repair-state`. `open`, `ambiguous` or an unusable answer → **do not
   abort**. Take `## Evidence-preserving stop`.
2. `none` / `closed` → decide the scope **now**, while the plan header still
   exists: run `### Decide the scope` and set `integration_abort` to its answer.
   Deleting the plan later removes the only record that this child worked on the
   integration branch. Then return; the abort continues.

## Abort scope

At `task-abort.md`'s worktree cleanup, for a child task. Run
`### Decide the scope` again. Clean up only when **both** `integration_abort` and
this second answer are `teardown`. A `keep` from either one is final for this
abort, and so is a missing `integration_abort`.

On `keep`, **skip the teardown** and say why: `aitask/<task_name>` may be the
integration branch itself, and removing it would take the siblings' work. Report
the branch and worktree as kept. Uncommitted edits of this child stay in the
integration worktree; name the ones you made.

### Decide the scope

Run `child-plan <task_id> --approved`:

- `NONE`, or `AGREE` with `mode=own` and `own=ok` → `teardown`.
- Anything else, a non-zero exit included → `keep`.

## Manual verification

`manual-verification.md` §0, for a child task. Nothing is cut or merged on this
route, so it uses `resolve` only:

```bash
if rs_out="$(./.aitask-scripts/aitask_integration.sh resolve <task_id>)"; then
  rs_rc=0
else
  rs_rc=$?
fi
```

- `NONE` → leave `verification_dir` unset; the checklist runs as usual.
- `cut=no` → `## Stop before work`, reason "the integration branch does not exist
  yet", remedy "land a code child first".
- `wt=` other than `USABLE` → `## Stop before work`, naming `wt=` and `found=`.
- Otherwise set `verification_dir` = `<main root>/<worktree=>`. When
  `git -C "$verification_dir" status --porcelain` prints anything, warn that the
  checks also see that uncommitted work.
