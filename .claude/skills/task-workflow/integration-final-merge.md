# Integration Final Merge Procedure

How a parent task with an **integration branch** ends: when no child is left, the
branch is brought up to date with its target, verified, merged into the target
once, and only then is the parent archived.

Referenced from `SKILL.md` Step 3 (**Check 0**) and Step 4, for parent ids only.
A parent that declares nothing never gets past Check 0.

It covers what is special about a parent. The merge broker's calls and answers
are in `merge-broker.md`; reading a gate attempt is in `integration-child.md`.

## Rules for every section

- **Run every command from the main repository root** unless a section names
  another directory. `<parent_name>` is the task file's name without `.md`, and the
  integration worktree is `aiwork/<parent_name>`.
- **Keep the exit status** of each helper call, with the `if out="$(…)"; then rc=0;
  else rc=$?; fi` form. A non-zero exit, empty output or an unknown line is a
  **stop**, never "nothing to do".
- **Bind branch names to shell variables** and pass them quoted, never pasted:
  `integration_branch` and `target`, from the `DECLARED:` line (its first and third
  field). Shell state does not survive between calls: set them again in each one.
- **An approval covers** the approved commit of the integration branch, the
  target branch and the list of children, plus clean merges of the target into that
  branch. Nothing else. `final-land` checks this itself; never argue around its
  answer.
- **Nobody is asked anything while this run may hold the merge mutex.** That is what
  `### Let go first` is for. Other tasks cannot merge while it is held.
- Never stash, commit or undo another session's files.

## Context variables

| Variable | Description |
|----------|-------------|
| `final_merge` | `true` when Step 4 is followed by `## Final merge`. Set by `## Before the claim`. |
| `approved` | What the user approved: `commit`, `declaration` and `children`. |
| `candidate` | The verified candidate: `source`, `target_tip`, `verify_key` and `since`, all from **one** `final-status` answer. |
| `passed_key` / `failed_key` | `VERIFY_KEY` of this run's last passing attempt, and of the last one that failed because of the work. |
| `verify_round` | Repetitions so far. 0 at the start of a run. |

## Before the claim

Step 3, before any other check. Nothing is changed here.

1. ```bash
   ./.aitask-scripts/aitask_integration.sh resolve <parent_id>
   ```
   `NONE` → return: the parent is an ordinary task. An error → the last bullet of 2.
2. ```bash
   ./.aitask-scripts/aitask_integration.sh final-status <parent_id>
   ```
   Read its `NEXT:` line:
   - `NOT_SPLIT` or `CHILDREN_PENDING` → return: it is planned, or its children are
     picked, as usual.
   - `READY`, `LANDED` or `UNRECONCILED` → go on with 3.
   - anything else, or an error → show the **Stopped** banner (see
     `workflow-end.md`) with `outcome=unchanged`, the state as the reason, and as
     `next` what repairs it, then `/aitask-pick <parent_id>`. End the workflow.

     | `NEXT:` | What repairs it |
     |---|---|
     | `CHILDREN_DISAGREE:<ids>` | The parent's `children_to_implement` and the child files name different children. Archive a child that is Done; correct the parent's list for one that is gone. |
     | `NOT_CUT` | The integration branch does not exist, although children are finished. Look for it under another name or on a remote. |
     | `TARGET_MISSING` | The target is not a local branch. Create or fetch it. |
     | `WORKTREE:<state>` | `aitask_integration.sh ensure <parent_id>` prints the recovery for this state. |
     | `WORKTREE_DIRTY:<n>` | List them with `git -C aiwork/<parent_name> status`. Commit, move or finish what is there. |
3. The approval needs somebody who can answer.
{% if profile.headless is defined and profile.headless %}   Profile '{{ profile.name }}' cannot ask → show the **Stopped** banner (see
   `workflow-end.md`) with `outcome=unchanged`, reason "the final merge needs an
   approval", next "`/aitask-pick <parent_id>` in an attended session", and end the
   workflow.
{% else %}   Run `./.aitask-scripts/aitask_gate.sh codex-attended`. Exit 1 → fine. **Anything
   else counts as an attended Codex session**, whose approvals are bound to the main
   checkout → show the **Stopped** banner (see `workflow-end.md`) with
   `outcome=unchanged`, reason "the final merge cannot be approved from an attended
   Codex session", next "`/aitask-pick <parent_id>` with another agent", and end the
   workflow.
4. Set `final_merge=true` and return. Skip Checks 1, 2, 4, 5, 7 and 8; Check 6 still
   runs, then Step 4 claims the task.

## Final merge

Runs right after Step 4 instead of Re-entry Routing and Steps 5 to 8. Set
`verify_round` to 0.

### 1. Settle what an earlier run left

```bash
./.aitask-scripts/aitask_merge_task.sh status
./.aitask-scripts/aitask_integration.sh final-status <parent_id>
```

**`LANDING:intent|…` or `LANDING:landed|…`: a landing was started, and its record may
not be settled.** A record that says `landed` may never have been committed, and what
is removed next is the evidence for it. Do this first, whoever holds the mutex:

```bash
./.aitask-scripts/aitask_integration.sh reconcile <parent_id>
```

- `RECONCILED:landed` / `RECONCILED:promoted` → `### 8. Clean up and archive`.
- `RECONCILED:cleared` / `RECONCILED:none` → go on below.
- `REFUSED RECORD_NOT_COMMITTED` → the work **has landed**, but that is not on record.
  Remove nothing. When `status` names this parent, one `finish <parent_id>`, handled by
  its row in `merge-broker.md`. Then `### Stop in flight`, showing stderr: once the task
  file can be committed, the next pick finishes it.
- any other `REFUSED …`, and `status` names **this parent** as the holder → an old landing
  process could still be running. **Release nothing**, whichever session holds it.
  Show `status` and stderr, say that the merge mutex is still held, and →
  `### Stop in flight` with this as `next`: "check that no `git merge` or `aitask_merge_task.sh` for
  this parent is running; then `./.aitask-scripts/aitask_merge_task.sh abort
  <parent_id>` in the session that holds it, or `merge-broker.md` `## Recovery
  ladder` when that session is gone; then `/aitask-pick <parent_id>`".
- any other `REFUSED …` → `### Stop in flight`, showing what the helper printed on
  stderr. It names the way out.

**`LANDING:none`**, and `status` names this parent as the holder → an earlier run
stopped while it held the mutex:

```bash
./.aitask-scripts/aitask_integration.sh release-sync <parent_id>
```

- `NOT_HELD` / `RELEASED` → go on.
- `UNRESOLVED:…` → somebody may have resolved part of a conflict, or left a fix
  there. Nothing is aborted → `### Stop in flight`, saying that the mutex is still
  held and what is unfinished in `aiwork/<parent_name>`. `next`: finish and commit
  it, or give it up with `release-sync <parent_id> --stop`; then
  `/aitask-pick <parent_id>`.
- `LANDING_HELD`, `STILL_HELD:…`, `UNKNOWN:…` → `### Stop in flight`, saying that the
  mutex is still held or that its state is unknown, with `status` and
  `merge-broker.md` `## Recovery ladder`.

### 2. Is it ready?

Read `final-status <parent_id>` again.

- `NEXT:` is not `READY` → `### Stop in flight` with the repair from
  `## Before the claim`.
- `ROOT_DIRTY:` above 0 → the landing would be refused, so ask **now**, before a
  verification is spent. List `git status --porcelain --untracked-files=no`, then use
  `AskUserQuestion`, header "Uncommitted": "The main checkout has \<n\> changed
  files. The final merge needs it clean." with "Retry" (→ this section) / "Stop in
  flight" (→ `### Stop in flight`).

### 3. Risk levels

A parent that was split never had its levels written, so its own `risk_evaluated`
gate would block the archive. When the task file has no `risk_code_health` or no
`risk_goal_achievement`:

1. Take both levels from the headings of the parent plan's `## Risk` section
   (`### Code-health risk: <level>`, `### Goal-achievement risk: <level>`). Without
   such a section, run Steps 1 to 3 of `risk-evaluation.md` on the parent plan and
   commit the plan.
2. ```bash
   ./.aitask-scripts/aitask_update.sh --batch <parent_id> --risk-code-health <level> --risk-goal-achievement <level> --commit
   ```

### 4. Approve

Read `final-status <parent_id>` once. **Everything the question says comes from that
one answer**: target, branch and base from `DECLARED:`, the commit from
`INTEGRATION_TIP:`, the children from `CHILDREN:`. For the size run
`git diff --shortstat <TARGET_TIP>...<INTEGRATION_TIP>` with its two commits.

**⚠️ NON-SKIPPABLE — auto mode and execution profiles do NOT bypass this approval.**
The rules of `SKILL.md` Step 9's merge approval apply, its queue probe included.

Use `AskUserQuestion`:
- Question: "Proceed with merge of code changes into the `<target>` branch (declared
  by t\<parent_id\>)? This lands `<integration_branch>` at \<short commit\>: \<size\>,
  children \<children\>. Updates of `<target>` are merged in and verified without
  asking again. Any other new commit is shown to you first."
- Header: "Final merge"
- Options: "Yes, proceed with merge" / "No, not yet" (→ `### Stop in flight`)

"Yes" sets `approved` from the same answer: `commit` = `INTEGRATION_TIP`,
`declaration` = `DECLARATION`, `children` = `CHILDREN`.
{%- if profile.record_gates is defined and profile.record_gates %}

**Record it:** execute the **Gate Recording Procedure** (see `gate-recording.md`)
with `task_id=<parent_id>`, `gate_name=merge_approved`, `status=pass`,
`fields="type=human"`.
{%- endif %}

### 5. Sync

Merge the target into the integration branch, in the integration worktree and
under the mutex. Give the call a shell timeout of at least 240 seconds:

```bash
./.aitask-scripts/aitask_merge_task.sh begin "<parent_id>" "$integration_branch" "$target" --in-worktree "aiwork/<parent_name>" --wait-secs 120
```

- `MERGE_OK:…` → `### 6. Verify`, still holding the mutex.
- `MERGE_CONFLICT:<paths>` → resolve and commit **in the integration worktree**, then
  `### 6. Verify`. When it needs a decision from the user → `### Safe stop`, which
  aborts it. The resolution is a new commit, so it is shown to the user before it
  lands.
- `BUSY:…` → `### Next round`, then back to item 5.
- `DIRTY_TREE:…`, `STALE_MERGE_RESIDUE`, `WOULD_OVERWRITE:…` → nothing was merged and the
  mutex is free. List the files, or the reason after "not checked" →
  `### Stop in flight`.
- anything else, or a non-zero exit → `### Safe stop`, showing it.

### 6. Verify

One attempt at a time, holding the mutex.

**Step 1 — read the candidate.** Always a new reading, least of all an old one after
a repair:

```bash
./.aitask-scripts/aitask_integration.sh final-status <parent_id> --approved <approved commit>
```

| Must hold | Otherwise |
|---|---|
| `DECLARATION:` as approved | `### Safe stop` |
| `CHILDREN:` as approved | `### Let go first`, then as `CHILDREN_CHANGED` in item 7 |
| `NEXT:READY` | `### Safe stop`, naming the state |
| `TARGET_IN_INTEGRATION:yes` | `### Next round`, then back to item 5 |

Its `VERIFY_KEY:` is `passed_key` → Step 4: nothing about it changed. It is
`failed_key` → Step 3.

**Step 2 — run the gates**, in `aiwork/<parent_name>`:

```bash
if ga_out="$(./ait gates run <parent_id> --fresh-attempt)"; then
  ga_rc=0
else
  ga_rc=$?
fi
printf '%s\nGA_RC:%s\n' "$ga_out" "$ga_rc"
```

Read the one `ATTEMPT:` line as `integration-child.md` `## Step 9 verification
(shared)` Step 3 says. With `set=empty`, run and classify `build-verification.md` as
it says there, in the same directory. No attempt runs a human or procedure gate, so
after one that did not fail run plain `./ait gates run <parent_id>` there once, and
look for a procedure gate as `### Dispatch an unmet procedure gate` item 1 of
`integration-child.md` does. The first matching row applies:

| Result | Then |
|---|---|
| `verdict=error`, `GA_RC` not 0, no single `ATTEMPT:` line, or build §2 | `### Safe stop`: diagnose the verifier, not the code |
| `fail`, caused by the work | `failed_key` = the candidate's `VERIFY_KEY` → Step 3 |
| a gate `fail`, not caused by the work | `### Let go first`, then record and ask as `integration-child.md` `### Pre-existing gate failure` does. "Retry" → `### Next round`, then back to item 5. "Defer" → `### Stop in flight` |
| a procedure gate can be dispatched | **A procedure gate**, below. When the verdict was `pass`, first set `passed_key` as in the last row |
| a human gate other than `merge_approved` is pending, or a gate is blocked | `### Safe stop`, naming it. Never signal it yourself |
| `pass`, or a build that is `pass`, `skip` or `none` | `passed_key` = the candidate's `VERIFY_KEY` → Step 4 |
| a build `fail`, not caused by the work | log it under "Build verification" in the parent plan's Final Implementation Notes, then as the row above |

**A procedure gate** may ask the user. `### Let go first`, then
`./.aitask-scripts/aitask_gate.sh begin-procedure <parent_id> <gate>`, then follow its
skill, writing only in the integration worktree. Commit what it wrote there, by path,
as `integration-child.md` `## Step 8 commit` says.
- It wrote something → `### Next round`, then back to item 5.
- It wrote nothing → back to item 5 without a new round.
- It recorded `fail`, or nothing → `### Stop in flight`, naming the gate.

Never run the same gate twice without a new commit in between.

**Step 3 — a failure caused by the work.** `### Next round`, then fix it in the
integration worktree and commit it there by path, as `<issue_type>: <description>
(t<parent_id>)`. Then Step 1, never Step 2: the candidate is a different commit now.

**Step 4 — all passed.** `./.aitask-scripts/aitask_gate.sh archive-ready <parent_id>`
must say `ALL_PASS` or `NO_GATES`, or list only `merge_approved`. Anything else →
the matching row of Step 2.

Then read `final-status <parent_id> --approved <approved commit>` **once more**, with
the checks of Step 1. The same `VERIFY_KEY:` as in Step 1 → this second reading is the
**verified candidate**: `source` = `INTEGRATION_TIP`, `target_tip` = `TARGET_TIP`,
`verify_key` = `VERIFY_KEY`, `since` = `SINCE_APPROVAL`. Another key → the pass was for
another commit → `### Next round`, then Step 1.

### 7. Land

`### Let go first`. Then by the candidate's `since`:

- `none` → land it.
- a list of commits → content nobody approved. **⚠️ NON-SKIPPABLE.** The mutex is free
  after `### Let go first`; use `AskUserQuestion`, header "New commits": "Proceed with
  merge of code changes into the `<target>` branch? \<n\> commits are new since your
  approval, and verified." with `git log --oneline` of exactly the listed commits.
  "Yes, proceed with merge" → `approved.commit` = the candidate's `source`{% if profile.record_gates is defined and profile.record_gates %}, recorded as in
  item 4{% endif %}. "No, not yet" → `### Stop in flight`.
- `rewritten` → the approved commit is not in the branch any more →
  `### Next round`, then back to item 4.

**The landing.** `approved` supplies the first three values, the candidate the last
two. `### Let go first` must have answered `NOT_HELD` or `RELEASED`:

```bash
./.aitask-scripts/aitask_integration.sh final-land <parent_id> --declaration <approved.declaration> --children <approved.children> --approved <approved.commit> --source <candidate.source> --target-tip <candidate.target_tip>
```

It locks out new children, compares everything again, records the attempt, merges and
records the result. It never releases the mutex.

| Answer | Mutex | Then |
|---|---|---|
| `LANDED:<sha>` | held | item 8 |
| `LANDED_UNRECORDED:<sha>` | held | `reconcile <parent_id>`: `RECONCILED:landed` or `RECONCILED:promoted` → item 8. Anything else: remove nothing, one `finish <parent_id>`, handled by its row in `merge-broker.md`, then `### Stop in flight`, saying that the work **has landed** and that the next pick finishes it |
| `TARGET_ADVANCED`, `SOURCE_CHANGED` | free | `### Next round`, then back to item 5. The approval stands |
| `NOT_LANDED:BUSY:<holder>:<secs>` | free | the same |
| `CHILDREN_CHANGED` | free | read `final-status`. `NEXT:` is not `READY` → `### Stop in flight`, naming the child to finish. Else `### Next round`, then back to item 4: the approval was for other children |
| `NOT_LANDED:DIRTY_TREE:<n>`, `NOT_LANDED:WOULD_OVERWRITE:<paths>` | free | `### Let go first`, list the files, then use `AskUserQuestion`, header "Files": "Retry" (→ the landing again) / "Stop in flight" |
| `NOT_LANDED:MERGE_FAILED:<msg>` | held | `abort <parent_id>` at once. By its row in `merge-broker.md`: `### Stop in flight`, or first the recovery ladder with the mutex still held |
| `NOT_LANDED:RETAINED:<inner>` | held | exactly one `finish <parent_id>`, then the row for its answer, likewise |
| `NOT_LANDED:NO_VERDICT:<exit>` | unknown | `### Landing left open`. The merge may have happened, or may still be running |
| `DECLARATION_CHANGED` | free | `### Safe stop`. It is another merge now; pick the parent again |
| `REFUSED <code>` | free | `### Safe stop`, showing stderr: it names the way out |
| `NOT_LANDED:` with `NOT_FAST_FORWARD`, `CHILD_LOCK_LOST`, `STALE_MERGE_RESIDUE`, `PREFLIGHT_MISSING`, `PREFLIGHT_FOREIGN_WORKTREE`, `PREFLIGHT_CHECKOUT_FAILED`, `PREFLIGHT_HEAD_MISMATCH`, `UNSAFE_OUTPUT_BRANCH`, `NO_SESSION_ANCHOR`, `LOCK_UNAVAILABLE` | free | `### Safe stop`, showing it with its section in `merge-broker.md` |
| `NOT_LANDED:MERGE_CONFLICT:<paths>`, any other line, or a non-zero exit without `REFUSED` | unknown | `### Landing left open`, showing it |

### 8. Clean up and archive

The work is on the target. What is left can be repeated from any session.

1. When `./.aitask-scripts/aitask_merge_task.sh status` names this parent, its landing
   still holds the mutex:
   ```bash
   ./.aitask-scripts/aitask_merge_task.sh cleanup "<parent_id>" "<parent_name>" --task-complete --branch "$integration_branch"
   ```
   - `NOT_OWNER_SESSION:…`, `NOT_HELD`, `NOT_HOLDER:…` or `HOLDER_INCOMPLETE` → the
     reservation is not this session's. Run no `finish` → 2, which says whether it is
     still in the way.
   - anything else → `./.aitask-scripts/aitask_merge_task.sh finish "<parent_id>"`.
     `RETAINED:…` → its row in `merge-broker.md`: the recovery ladder. Otherwise → 3.
2. Otherwise, and for a retry (`<sha>` is the commit of the `LANDING:` line in
   `final-status`):
   ```bash
   ./.aitask-scripts/aitask_merge_task.sh recover-cleanup "<parent_id>" "<parent_name>" --branch "$integration_branch" --landed "<sha>" --target "$target" --wait-secs 120
   ```
   Its answers are in `merge-broker.md` `### recover-cleanup verdicts`.
3. By the last answer of `cleanup` or `recover-cleanup`:
   - `CLEANED` → go on.
   - `CLEANED_PARTIAL:<what>` → `### Let go first`, name what is left, why, and
     the remedy from `merge-broker.md` `cleanup / CLEANED_PARTIAL`, then use
     `AskUserQuestion`, header "Cleanup": "Retry" (→ 2) / "Stop in flight" (→
     `### Stop in flight`).
   - `CLEANUP_UNLANDED_COMMITS:<n>` → nothing was removed. The number does not say why,
     so read `LANDING_IN_TARGET:` in `final-status <parent_id>` first:
     - `yes` → the work **has landed**, and somebody committed to the integration branch
       afterwards → `### Stop in flight`, with
       `git log --oneline "$target..$integration_branch"`. `next`: keep those commits on
       a branch of their own and set the integration branch back to the landed commit, or
       bring them to the target as separate work; then `/aitask-pick <parent_id>`.
     - `no`, `unknown`, or no such line → the record says landed, but the **local**
       `<target>` does not contain that commit. It is behind, or was moved back. Nothing
       is wrong with the integration branch, so suggest no change to it →
       `### Stop in flight`. `next`: bring `<target>` up to date (`git fetch`, then
       fast-forward it), then `/aitask-pick <parent_id>`. When the remote does not have
       the commit either, the clone that landed it has to push first.
   - anything else → `### Stop in flight`, showing it with its section in
     `merge-broker.md`, and saying that the work **has landed**.
4. Continue at `SKILL.md` Step 9 **Run the archive script** as a parent task, with its
   gate guard and output handling, then Steps 9b and 10. There is no merge or
   verification left for Step 9 to do.

## Rules this procedure shares

### Let go first

Give up the sync's reservation, and learn whether the mutex is really not ours. Run it
before **every** question, **every** procedure gate and the landing, from item 5 on.
It looks at who holds the mutex now, so there is nothing to remember:

```bash
./.aitask-scripts/aitask_integration.sh release-sync <parent_id>
```

- `NOT_HELD` (free, or another task's by now) or `RELEASED` → go on.
- `UNRESOLVED:…` → `### Safe stop`.
- anything else → ask nothing, run no gate, land nothing. `### Stop in flight`, saying
  that the merge mutex is **still held** (`LANDING_HELD`, `STILL_HELD:…`) or that its
  state is **unknown** (`UNKNOWN:…`), with the broker's `status` and `merge-broker.md`
  `## Recovery ladder`.

### Next round

Every repetition goes through here, whatever caused it.

- `verify_round` below 3 → add 1 and go where you were going. The mutex stays as it is.
- At 3 → `### Let go first`, then use `AskUserQuestion`, header "Rounds": "The final
  merge has been repeated 3 times (\<the last reason\>). Keep going?"
  - "3 more rounds" → set `verify_round` to 0, then back to item 5, or to item 4 when
    that was the destination. The resumed round is the first of the three: a repair is
    counted when item 6 Step 3 is reached, anything else now. Item 5 takes the mutex
    again and merges whatever landed meanwhile, and item 6 reads a new candidate.
    Use no earlier reading.
  - "Stop in flight" → `### Stop in flight`. The mutex is already free.

### Safe stop

Ends the run without asking, and without leaving the mutex behind:

```bash
./.aitask-scripts/aitask_integration.sh release-sync <parent_id> --stop
```

- `NOT_HELD` / `RELEASED` → `### Stop in flight`. An unfinished merge was aborted: the
  worktree is clean at its last commit.
- `RELEASED:merge_left` / `RELEASED:edits_left` → `### Stop in flight`, naming the files.
  Nothing merges into the integration worktree until somebody settles them, and the
  next pick says so. Other tasks merge elsewhere, so releasing was safe.
- `LANDING_HELD` → the reservation is a landing's → `### Landing left open`.
- `STILL_HELD:…` / `UNKNOWN:…` → `### Stop in flight`, saying exactly that, with the
  recovery ladder.

### Landing left open

A landing whose answer is lost or unknown, or whose reservation is still there. The
target and the record decide, not a retry. Run it **once**:

```bash
./.aitask-scripts/aitask_integration.sh reconcile <parent_id>
```

- `RECONCILED:landed` / `RECONCILED:promoted` → it has landed →
  `### 8. Clean up and archive`, which also lets the mutex go.
- `REFUSED RECORD_NOT_COMMITTED` → as in item 1.
- `RECONCILED:cleared` / `RECONCILED:none` → it did not land → `### Stop in flight`.
- anything else → **release nothing** → `### Stop in flight`, showing stderr.

Both stops end the run: no second landing, and no `release-sync`, which never lets a
landing go. When the mutex is still held by this parent, `next` is item 1's way to
release it.

### Stop in flight

The children's work is safe on the integration branch; the parent stays
`Implementing` and locked. Look at the mutex **now**, whatever led here:

```bash
./.aitask-scripts/aitask_merge_task.sh status
```

- `FREE`, or `HELD:` by **another** task → the **Task-Data Push Procedure** (see
  `task-data-push.md`), then **Step 9b**.
- `HELD:` by this parent, or anything else → other tasks may be waiting for it, so
  **ask nothing**. Say first that the merge mutex is still held, or that its state is
  unknown, and how it is released. Then the **Task-Data Push Procedure**, and of the
  Satisfaction Feedback Procedure (see `satisfaction-feedback.md`) **only its Step 0**,
  which records the usage. Its Step 1 is a question: skip it, under every profile.

Then show the **Stopped** banner (see `workflow-end.md`) with `outcome=in-flight`, the
reason, and `next` as the caller gave it, else "`/aitask-pick <parent_id>` to resume the
final merge". When the mutex is held or unknown, the reason opens with that. End the
workflow. The next pick verifies again and asks for the approval again: neither is kept
across sessions.
{% endif %}
