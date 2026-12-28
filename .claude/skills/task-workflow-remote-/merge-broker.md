# Merge Broker Procedure

Owns Step 9's merge critical section. The merge runs in the **shared repo root**,
so every concurrently-merging task drives one HEAD, one index and one working
tree. `./.aitask-scripts/aitask_merge_task.sh` is the only sanctioned way to
perform it: one process holds the merge mutex across checkout + merge and
**retains** the reservation through conflict resolution, verification and
cleanup, releasing only on an explicit `finish` / `abort`.

Invoked from `SKILL.md` **Step 9**, which keeps the merge-approval banner, the
approval question and the verification block. Control crosses between the two
files four times; the named section headings below are the handoff anchors, and
`## Carried state` is what must remain true at every crossing.

The broker has one more verb, `sync-target`, which fast-forwards the merge
target to its remote tip under the same mutex and always releases it. It is
called only from the POSTIMPL **Merge-Target Sync Pre-flight Procedure**, which
documents it and its verdicts (`merge-target-sync.md`); this procedure never
calls it.

## Carried state

Four values must be valid at **every** hop, in both directions:

| name | meaning |
|---|---|
| `task_id` | the task being merged (`16` or `16_2`) |
| `task_name` | the filename stem — the task branch is `aitask/<task_name>` |
| `$output_branch` | the merge target, **bound and validated** by Step 9 from the plan header; never substituted as a literal |
| `lock` | `none` · `ours-held` · `not-ours` |

**A hop that cannot state the current `lock` value must stop and say so rather
than guess.** Reporting a released lock that is in fact held is the failure this
whole procedure exists to prevent: the next task then merges into a tree someone
else is still using.

## Preconditions

- **Worktree mode only.** Invoke this procedure solely under Step 9's
  `**If a separate branch was created:**` gate. The broker has **no**
  no-task-branch guard of its own: `begin` with `task_branch` equal to
  `output_branch` merges as "Already up to date" and returns `MERGE_OK`
  **with the reservation held**, so invoking it in current-branch mode acquires
  a lock that nothing in the workflow will ever release.
- `$output_branch` is already bound and validated by Step 9. Pass the **quoted
  variable** to every broker call; never paste the branch name.
- The broker requires a resolvable **session anchor**. Without one it refuses
  before acquiring anything (`NO_SESSION_ANCHOR`).
- **An integration child** (`integration-child.md` `## Step 9 (own)`) merges into a
  branch that another worktree has checked out. Its `begin` adds
  `--in-worktree <path>`: the path of that worktree, relative to the main checkout.
  The mutex is the same one. The reservation **records the directory**, so
  `cleanup`, `abort`, `handoff-repair` and `force-release` act there without being
  told, whichever directory they are run from. The main checkout's branch and
  edits do not matter and are never touched. A path that is not the registered
  worktree of the output branch is refused with exit 2, before the mutex.
- **The final merge of a parent's integration branch** (`integration-final-merge.md`)
  never calls the landing `begin` itself: `aitask_integration.sh final-land` does, with
  the exact commits and its own child lock, and passes this table's verdicts on as
  `NOT_LANDED:<verdict>`. That procedure says what follows each of them, and never
  asks the user anything while the mutex is held.

## Invariant

> Every path on which the broker reported the lock **held** ends in exactly one
> `finish` or `abort`. Every path on which it is **not** held calls neither, and
> never proceeds to verification, cleanup or archival.

The disposition tables below are the executable form of that sentence: the
`lock`, `terminal-release` and `terminal-lock` columns say, per verdict, whether
the reservation is ours and what discharges it.

## Output contract

**Exit status is disjoint from the verdict** (the same contract `ait gates run`
uses):

- `0` — a verdict was produced, **including** `BUSY` and `MERGE_CONFLICT`.
- `1` — infrastructure failure only. **Nothing on stdout.**
- `2` — usage error.

Exactly one verdict line on **stdout**; `WAITING:<holder>:<elapsed>` progress
goes to **stderr**, so stdout parses as data. A **nonzero exit is not a verdict**
— stop and diagnose; never fall through to any branch below.

### Reading the disposition tables

Every verdict the broker can emit has exactly one row, qualified by verb. The
columns are closed vocabularies:

| column | values |
|---|---|
| `lock` (at verdict time) | `ours-held` · `not-ours` · `none` |
| `terminal-release` | `finish` · `abort` · `ladder` · `none` |
| `lock-through` | `n/a` · `immediate` · `verification` · `verification+cleanup` |
| `continues-to` | `approval` · `verification` · `archival` · `caller-path` · `stop-in-flight` · `stop` · `recovery` |
| `terminal-lock` | `released` · `held-ladder` · `n/a` |

`terminal-release` is the verb that **terminates** the path — not one to call on
receipt of the verdict. `lock-through` is what says *when*: it names the stages
the reservation must span **before** that release. `ladder` means the reservation
is held and this branch makes **no further broker release call**; it hands the
user the `## Recovery ladder`. `caller-path` means resume whatever path called
the verb.

**Ending the session — the banner.** Every path that ends the run from this
procedure finishes with the **Stopped** banner (see `workflow-end.md`), shown
**after** the row's own required wording and never instead of it. The task is
still `Implementing` in each case, so the outcome is always `outcome=in-flight`:

- `continues-to` `stop-in-flight` — always ends the run. The reason names the
  verdict, plus whether the merge landed ("merged; archival pending") and whether
  `aitask/<task_name>` was retained. `next` is `/aitask-pick <task_id>`, which
  resumes at `POSTIMPL`.
- `continues-to` `stop` / `recovery` — these stop to ask or to hand over the
  `## Recovery ladder`. Show the banner only when the session actually ends there:
  the user declines to continue, or the ladder is left for the user to run. For
  `recovery`, the reason opens with "merge mutex still held". `next` is the ladder
  step or the re-pick command.

**Alternation.** A cell may carry `;`-separated alternatives. All alternating
cells in a row have the same arity, and alternative *i* of each column pairs
positionally with alternative *i* of the others.

## Probe — report the queue holder

Read-only; acquires nothing. Run it **before** Step 9's approval question so the
question can name the task it is queued behind.

```bash
./.aitask-scripts/aitask_merge_task.sh status
```

### `status` verdicts

| verdict | lock | terminal-release | lock-through | continues-to | terminal-lock |
|---|---|---|---|---|---|
| `FREE` | none | none | n/a | approval | n/a |
| `FREE_GUARD_PRESENT:<dir>.gc` | none | none | n/a | approval | n/a |
| `HELD:<t>\|<pid>\|<live>\|<branch>\|<at>` | not-ours | none | n/a | approval | n/a |
| `HOLDER_INCOMPLETE:<pid>\|<live>` | not-ours | none | n/a | approval | n/a |

#### status / FREE

Nothing is queued. `terminal-release` is `none`; `continues-to` is `approval` —
return to Step 9 and ask the approval question with no queued clause.

#### status / FREE_GUARD_PRESENT

The mutex is free but a `.gc` guard leaked at the named path, which will block
the next acquisition. `terminal-release` is `none`; `continues-to` is `approval`.
Tell the user the guard path and the cure (`rmdir '<dir>.gc'/h.* '<dir>.gc'` —
**never** `rm -rf`) before asking, so a subsequent `LOCK_UNAVAILABLE` is not a
surprise. Note the merge lock is the one lock dir that deliberately does **not**
auto-reclaim a recordless guard: this file runs `git merge --abort` and
`git reset --hard` under that guard, so no age window can dominate a legitimate
hold (t1598).

#### status / HELD

Another task holds the merge mutex. Parse the pipe-separated fields; the first is
the holder's task id. `terminal-release` is `none`; `continues-to` is `approval`
— return to Step 9 and append `Queued behind t<N>.` to the **end** of the
approval question, naming that holder. Do not skip or auto-answer the question.

#### status / HOLDER_INCOMPLETE

A lock exists but records no task id, so no holder can be named.
`terminal-release` is `none`; `continues-to` is `approval` — say plainly that the
mutex is held by an unidentifiable holder and point at the `## Recovery ladder`,
then ask the approval question without a queued clause.

## Entry — acquire the reservation and merge

Entered from Step 9 **after** the approval question was answered "Yes".
In: `lock: none`.

```bash
./.aitask-scripts/aitask_merge_task.sh begin "<task_id>" "$output_branch" "aitask/<task_name>" --wait-secs 120
```

`--wait-secs 120` lets a short queue drain without a prompt. While the mutex is
held the broker re-tries roughly every 30 seconds (jittered), printing one
`WAITING:<holder>:<elapsed>` line to stderr per retry, and makes a final attempt
at the deadline — so it never overruns the budget by a whole retry interval.

**Give this call enough time.** `begin` can block for the whole `--wait-secs`
budget and then run the merge. If your shell tool enforces a per-command
timeout, set this call's timeout to at least `--wait-secs` + 120 seconds (240
for 120, 420 for 300). A timeout that kills `begin` after it acquired the mutex
leaves a reservation held that you do not know you own.

### `begin` verdicts

| verdict | lock | terminal-release | lock-through | continues-to | terminal-lock |
|---|---|---|---|---|---|
| `MERGE_OK:<sha>` | ours-held | finish | verification+cleanup | verification | released |
| `MERGE_CONFLICT:<paths>` | ours-held | finish;abort | verification+cleanup;immediate | verification;stop-in-flight | released;released |
| `MERGE_FAILED:<msg>` | ours-held | abort | immediate | stop-in-flight | released |
| `RETAINED:<inner>` | ours-held | finish | immediate | stop-in-flight | released |
| `BUSY:<holder>:<waited>` | none | none | n/a | stop-in-flight | n/a |
| `STALE_MERGE_RESIDUE` | none | none | n/a | stop | n/a |
| `DIRTY_TREE:<n>` | none | none | n/a | stop | n/a |
| `PREFLIGHT_MISSING:<b>` | none | none | n/a | stop | n/a |
| `PREFLIGHT_FOREIGN_WORKTREE:<p>` | none | none | n/a | stop | n/a |
| `PREFLIGHT_CHECKOUT_FAILED:<msg>` | none | none | n/a | stop | n/a |
| `PREFLIGHT_HEAD_MISMATCH:<b>:<head>` | none | none | n/a | stop | n/a |
| `UNSAFE_OUTPUT_BRANCH:<b>` | none | none | n/a | stop | n/a |
| `NO_SESSION_ANCHOR` | none | none | n/a | stop | n/a |
| `LOCK_UNAVAILABLE` | none | none | n/a | stop | n/a |
| `WOULD_OVERWRITE:<paths>` | none | none | n/a | stop | n/a |
| `CHILD_LOCK_LOST` | none | none | n/a | stop | n/a |
| `SOURCE_CHANGED` | none | none | n/a | stop | n/a |
| `TARGET_ADVANCED` | none | none | n/a | stop | n/a |
| `NOT_FAST_FORWARD` | none | none | n/a | stop | n/a |

#### begin / MERGE_OK

The merge landed at the reported sha and the reservation is **ours-held**.
`terminal-release` is `finish`, but **not now**: `lock-through` is
`verification+cleanup`, so the reservation spans Step 9's gates run *and*
cleanup. Releasing here would hand the shared tree to another task while
`ait gates run` is reading it, which is precisely the contamination this mutex
prevents. `continues-to` is `verification` — go to
`## Return to Step 9 — Verify implementation`.

#### begin / MERGE_CONFLICT

The merge is parked on conflicts in the reported paths and the reservation is
**ours-held** — that retention is the fix: the tree stays reserved while a human
resolves. Show the paths and ask "Resolve conflicts now" / "Abort the merge".

- **Resolve** → the user resolves and commits, then `terminal-release` `finish`
  with `lock-through` `verification+cleanup`; `continues-to` `verification`.
- **Abort** → `terminal-release` `abort` with `lock-through` `immediate`;
  `continues-to` `stop-in-flight`. Go to `## Exit — cleanup and release` and run
  `abort`, then end the workflow with the task in-flight and its branch retained
  (**Stopped** banner, `workflow-end.md`, `outcome=in-flight`).

#### begin / MERGE_FAILED

The merge failed **after** the reservation was taken, so it is **ours-held**.
Surface the message. `terminal-release` is `abort`, `lock-through` `immediate` —
go to `## Exit — cleanup and release`, run `abort`, and branch on **its**
verdict. `continues-to` is `stop-in-flight`: no verification, no cleanup, no
archival, whatever `abort` reports.

#### begin / RETAINED

**The reservation is still held**, even though the wrapped inner verdict reads
like a release. The broker could not release after a pre-merge refusal — a leaked
`.gc` guard makes this reachable — and reports `RETAINED:<inner>` precisely so
the caller does not conclude the lock is free.

Attempt **exactly one** `finish` (`terminal-release` `finish`, `lock-through`
`immediate`, `continues-to` `stop-in-flight`, `terminal-lock` `released`), then
**branch on that call's own verdict via the `finish` table** — do not assume the
outcome. `finish` can report four things that are *not* "still held", and
treating them as such would state a falsehood and start the wrong recovery:

- `RELEASED` → released; end in-flight as normal.
- `RETAINED:release_failed` → **this** is the still-held case; it routes to
  `## Recovery ladder` via its own row.
- `NOT_HELD` → the reservation is **gone**, not held. Surface as a defect.
- `NOT_HOLDER` / `NOT_OWNER_SESSION` / `HOLDER_INCOMPLETE` → the lock is **not
  ours**. Surface as a defect; never force another session's reservation.

Never report a released lock as held, or a held lock as released.

#### begin / BUSY

Another task holds the mutex; nothing was acquired, so `terminal-release` is
`none`. Name the holder and the seconds waited, then ask "Wait and retry" /
"Stop here".

- **Wait and retry** → re-run `begin` with `--wait-secs 300`, with a shell
  timeout of at least 420 seconds (see `## Entry`). Bounded: after **3**
  declines, stop.
- **Stop here** → `continues-to` `stop-in-flight`: end the workflow, task and
  branch retained, re-enterable at `POSTIMPL` (**Stopped** banner,
  `workflow-end.md`, `outcome=in-flight`).

#### begin / STALE_MERGE_RESIDUE

A `MERGE_HEAD` from an earlier, abandoned merge is present. The lock was
released, so `terminal-release` is `none` and `continues-to` is `stop`. Surface
the residue and the `force-release --abort-merge --yes` remedy from
`## Recovery ladder`; do not merge. With `--in-worktree` the residue is in the
integration worktree and no reservation points there any more: the user inspects it,
then runs `git -C <worktree> merge --abort`.

#### begin / DIRTY_TREE

The shared tree has the reported number of modified tracked files. The lock was
released: `terminal-release` `none`, `continues-to` `stop`. List the files and
ask the user to commit or stash them. **No automatic retry.** With
`--in-worktree` the count is of the integration worktree, and the edits belong to
sibling tasks: do not ask anybody to stash them, follow `## Step 9 (own)`.

#### begin / PREFLIGHT_MISSING

`$output_branch` does not exist as a local branch. The lock was released:
`terminal-release` `none`, `continues-to` `stop`. Stop and ask the user — fetch
it, create it, pick a different target, or abort. Never let `git checkout` DWIM a
tracking branch into existence unnoticed. The broker fully qualifies the ref
(`refs/heads/`) for a reason: a bare name resolves tags **above** heads, so a tag
named `dev` would pass a bare check and the checkout would land in detached HEAD,
committing the merge onto no branch at all.

#### begin / PREFLIGHT_FOREIGN_WORKTREE

Another worktree, at the reported path, holds `$output_branch`, so checkout would
refuse. The lock was released: `terminal-release` `none`, `continues-to` `stop`.
Surface the path and ask. The broker rejects **only** when that path differs from
the repo root — the root is itself listed among the worktrees, and the case where
the root already holds the output branch is a safe no-op, not a conflict. With
`--in-worktree` the compared directory is the integration worktree.

#### begin / PREFLIGHT_CHECKOUT_FAILED

`git checkout` of `$output_branch` failed; the reported message is git's own,
truncated. **The lock was released** — this verdict exists precisely so it is not
confused with `MERGE_FAILED`, which retains. `terminal-release` is `none`:
calling `abort` here would run held-lock recovery against a free lock.
`continues-to` is `stop`. "merge worktree changed while waiting" means that the
`--in-worktree` directory stopped being the output branch's worktree during the
wait: nothing was merged, there or anywhere else.

#### begin / PREFLIGHT_HEAD_MISMATCH

After checkout, HEAD is not on `$output_branch` (the reported value is the actual
head, or `DETACHED`). Merging would move another branch, or none. A landing, and a
merge in an integration worktree, look again right before merging, so it can also mean
that somebody switched that checkout meanwhile. **The lock was
released**, exactly as for `PREFLIGHT_CHECKOUT_FAILED`: `terminal-release`
`none`, `continues-to` `stop`.

#### begin / UNSAFE_OUTPUT_BRANCH

The reported branch name — the output branch or the task branch — is not
shell-safe or is not a valid ref. Nothing was acquired: `terminal-release`
`none`, `continues-to` `stop`. Report the offending value and do not merge; a
plan header recording such a name is untrustworthy about where work lands.

#### begin / NO_SESSION_ANCHOR

The broker could not resolve a session anchor, so it refused **before**
acquiring: a reservation whose owner cannot be proven could never be released
safely. `terminal-release` `none`, `continues-to` `stop`. Name both remedies —
set `AIT_AGENT_PID` to a live process, or run inside a tmux pane — then re-run.

#### begin / LOCK_UNAVAILABLE

The lock infrastructure itself is unavailable. Nothing was acquired:
`terminal-release` `none`, `continues-to` `stop`. Surface the reason and stop.
(The shipped broker emits this only from `force-release`; the branch exists
because `begin` declares it in its vocabulary.)

#### begin / WOULD_OVERWRITE

The merge would replace files that git does not track, ignored ones included, and git
does not always warn about those. Nothing was merged and the lock was released:
`terminal-release` `none`, `continues-to` `stop`. List the named files (stderr has the
full list) and ask the user to move them away or delete them. **Never delete them
yourself.** "(not checked …)" instead of paths means that there is no answer about the
files: git could not compute the merge result, or somebody committed to the output
branch during the check. The text says which. After such a commit there is nothing to
move away; the same `begin` can simply run again. Only a merge with `--in-worktree` and
a parent's landing answer this.

#### begin / CHILD_LOCK_LOST

Only a parent's landing: the child-creation lock it was started under has another
owner by now, so its `final-land` is gone and somebody else decides about the landing
record. Nothing was merged and the lock was released: `terminal-release` `none`,
`continues-to` `stop`. The next pick of the parent settles the record.

#### begin / SOURCE_CHANGED

Only a parent's landing: the integration branch is not at the verified commit any
more. Nothing was merged and the lock was released: `terminal-release` `none`,
`continues-to` `stop`. `integration-final-merge.md` syncs and verifies again.

#### begin / TARGET_ADVANCED

Only a parent's landing: the target is not at the commit the verification included.
Nothing was merged and the lock was released: `terminal-release` `none`,
`continues-to` `stop`. `integration-final-merge.md` syncs and verifies again, without a
new approval.

#### begin / NOT_FAST_FORWARD

Only a parent's landing: the target is not part of the verified commit, so landing it
would need a merge that nobody verified. Nothing was merged and the lock was released:
`terminal-release` `none`, `continues-to` `stop`. The final merge starts over with its
sync.

## Return to Step 9 — Verify implementation

Out: `lock: ours-held`, and it **stays** `ours-held` for the whole of Step 9's
verification block. Return to `SKILL.md` Step 9 and run
**Verify implementation (build / tests / lint)** now. The reservation spanning
that block is what makes the verdict attributable: nothing else can check out,
merge into, or mutate the tree the build is reading.

When it finishes, come back to `## Re-entry — release decision` with the outcome.

## Re-entry — release decision

In: `lock: ours-held`, plus the outcome of Step 9's verification block.

`abort` is valid on **no** row here — the merge commit already exists, and
`git merge --abort` cannot undo a completed merge. `finish` on an in-flight row
is a **release, not a success claim**; say so plainly, and say that the merge
landed and archival is pending.

**Cleanup is a completion step, never an in-flight one.** `cleanup` deletes
`aitask/<task_name>` and its worktree, so running it on a path that leaves the
task in-flight would destroy the very branch the `POSTIMPL` resume must re-merge.
Every in-flight row below therefore calls `finish` **alone** and retains the
branch and worktree.

**A repair never stays in the root.** The fixes made by a re-run round are
edits in the shared repository root, and the next task's `begin` refuses a root
with tracked changes (`DIRTY_TREE`). So on every in-flight row, run the
**`## Repair hand-off`** below **before** `finish`, naming every path you
edited, created or deleted since `MERGE_OK` (none, if no round edited
anything). Call `finish` only after `HANDED_OFF` or `NOTHING_TO_HAND_OFF`. Any
other hand-off verdict ends with the reservation **still held**, as that
section says.

### Verification outcomes

| outcome | cleanup | terminal-release | lock-through | continues-to |
|---|---|---|---|---|
| all `pass`/`skip`, or no declared gates and `verify_build` passed | `--task-complete` | finish | verification+cleanup | archival |
| `fail` caused by this task | no | none | verification | re-run |
| `fail` caused by this task — fix bound reached | no | finish | verification | stop-in-flight |
| `fail` pre-existing / unrelated | `--task-complete` | finish | verification+cleanup | archival |
| `error` / `blocked:` / `pending` | no | finish | verification | stop-in-flight |
| `gates_rc` nonzero | no | finish | verification | stop-in-flight |

- **all `pass`/`skip`** — the normal path. Go to `## Exit — cleanup and release`,
  run `cleanup`, then `finish`, then archive.
- **`fail` caused by this task** — fix and re-run **while holding**; that is
  what the reservation is for, since nothing else can move the tree under the
  re-run. The re-run is `./ait gates run <task_id>` for a gate, or the **Build
  Verification Procedure** (`build-verification.md`) on the legacy path. This
  row is the **one round limit** both paths follow — at most **3**
  fix-and-re-run rounds:
  - After a failed gate round below the limit, ask "Keep the reservation and
    keep fixing" / "Release and stop here". (The legacy build path runs its
    rounds inside `build-verification.md` without asking, and reaches this row
    only when that procedure returns `build_fix_exhausted`.)
  - After the 3rd failed round (or when `build-verification.md` returns
    `build_fix_exhausted`), ask "Keep fixing — 3 more rounds" / "Release and
    stop here". A headless profile cannot ask and takes "Release and stop
    here".
  - "Release and stop here" is the **fix bound reached** row below.
  - **For a gate, the engine has budgets of its own**, and a re-run is offered
    only while it still allows one. Before each offer, probe the attempt budget
    (`max_retries`):

    ```bash
    if unl_out="$(./.aitask-scripts/aitask_run_gates.sh unlocked <task_id>)"; then
      unl_rc=0
    else
      unl_rc=$?
    fi
    ```

    `unl_rc` 0 with the failing gate on its own line in `unl_out` → attempts
    remain, offer as above. `unl_rc` 0 without it → the engine's attempt
    budget is spent; `unl_rc` non-zero → eligibility is **unknown**, never
    "yes". In both cases offer **no** re-run and take the `blocked:` row. The
    probe does **not** see the engine's other limit — its stopping rule ("no
    code change since the last failure"), applied only when it runs — so that
    one is read from the real re-run's report: a `blocked: …` line for the
    gate there takes the `blocked:` row too, and is never counted as a round.
  - Name each limit separately when surfacing it: "engine attempt budget for
    `<gate>` spent (`max_retries`)", "engine stopping rule: no code change since
    the last failure", "retry eligibility for `<gate>` could not be checked
    (exit `<rc>`)", "workflow round limit (3) reached". They are different facts.
- **`fail` caused by this task — fix bound reached** — the round limit above was
  reached and the user (or a headless profile) chose to stop. Surface the
  failing gate or build and its log (`./ait gate log <task_id> <gate>`, or
  `build_log`), **skip cleanup entirely**, run the **Repair hand-off**, then
  `finish` — a release, not a success claim — and end with the task in flight.
  Next: finish the fix in the task worktree the hand-off named, commit it on
  `aitask/<task_name>`, then `/aitask-pick <task_id>`. The `POSTIMPL` resume
  re-runs `begin`, which merges only what is **committed** on the branch, and is
  idempotent (see below).
- **`fail` pre-existing / unrelated** — record
  `./ait gate fail <task_id> <gate> --reason "…"`, note it in the plan's Final
  Implementation Notes, then `cleanup --task-complete` → `finish` → archive.
- **`error` / `blocked:` / `pending`** — not minutes-scale. Surface, **skip
  cleanup entirely**, run the **Repair hand-off**, then `finish` to release, and
  end with the task in-flight. If the hand-off moved a repair, say where it is,
  as for the fix-bound row.
- **`gates_rc` nonzero** — infrastructure. Same as above: surface, skip cleanup,
  run the **Repair hand-off**, `finish`, stop. **Never archive.**

Releasing early is recoverable, because `begin` is idempotent: a `POSTIMPL`
re-entry re-runs it against the retained `aitask/<task_name>`, git reports
"Already up to date", and the broker returns `MERGE_OK` with no new commit — the
tree is re-reserved for the retried verification.

## Repair hand-off

In: `lock: ours-held`, on an in-flight row of `## Re-entry — release decision`,
before its `finish`. It moves this task's repair edits out of the shared root
into the task's own worktree, so the root is left clean for the next task and
the edits survive for the resume:

```bash
./.aitask-scripts/aitask_merge_task.sh handoff-repair "<task_id>" "<task_name>" -- <path>...
```

Name each path relative to the repository root — every file a re-run round
edited, created or deleted. Name nothing when no round edited a file. The verb
refuses unless every tracked change in the root is among the named paths, so a
change you did not make is never carried into this task, and a path you forgot
is reported rather than left behind. It first writes the edits to a patch file
under the repository's git directory, applies that patch to the task worktree,
checks that the worktree holds them, and only then puts those paths in the root
back to the merged commit and checks that the root is clean. It **never
releases** the reservation. Exactly one verdict line comes back on stdout:

- `HANDED_OFF:<worktree>:<patch>` → the edits are now uncommitted changes in
  `<worktree>` (also saved as `<patch>`), and the root is clean. Run `finish`.
  Tell the user where the edits are and that they must be committed on
  `aitask/<task_name>` before the resume, because `begin` merges only committed
  work.
- `NOTHING_TO_HAND_OFF` → no path was named and the root has no tracked
  changes. Run `finish`.
- `REPAIR_STAGED:<n>` → `<n>` paths in the root have staged changes. The patch
  is built from the files as they are on disk, so staged content would be lost:
  the user decides what to keep (unstage it, or fold it into the file).
  Nothing was moved.
- `REPAIR_UNNAMED_DIRTY:<n>` → `<n>` tracked changes in the root are not among
  the named paths. Nothing was moved.
- `REPAIR_PATH_INVALID:<path>` / `REPAIR_PATH_UNCHANGED:<path>` → a named path
  is absolute, leaves the repository, is a directory (name the files in it),
  or holds no change. Nothing was moved.
- `REPAIR_PATH_SYMLINK:<path>` / `REPAIR_PATH_UNREADABLE:<path>` → a named path
  is a symbolic link (in the root, the task worktree or the merged commit), or
  could not be read. Symbolic links are never moved by this verb. Nothing was
  moved.
- `REPAIR_NO_WORKTREE:<branch>` → the task has no worktree of its own to receive
  the edits. Nothing was moved.
- `REPAIR_WORKTREE_DIRTY:<n>` → in the task worktree, `<n>` of those paths
  already have uncommitted changes, or already hold a file where the task
  branch has none (an ignored file counts), so the edits would mix or
  overwrite it. Nothing was moved.
- `REPAIR_PATCH_FAILED:<detail>` → the patch could not be written. Nothing was
  moved.
- `REPAIR_APPLY_FAILED:<n>:<patch>` → the edits do not apply to the task
  branch (it differs from the merged commit there, and the change conflicts).
  The edits are still in the root, and in `<patch>`. The worktree is left as the
  failed apply left it, never rolled back: `<n>` is how many of the named paths
  it changed there. `0` means the worktree is untouched. Any other count can mix
  edits that applied cleanly (the 3-way apply stages them) with conflicted
  files, so read `git -C <worktree> status` there before resolving or
  discarding anything.
- `REPAIR_VERIFY_FAILED:worktree:<path>:<patch>` → after the apply, the
  worktree does not hold the edit for `<path>`. The root was not touched: the
  edits are in the root, in `<patch>`, and possibly partly in the worktree.
- `REPAIR_VERIFY_FAILED:root:<patch>` → the edits are in the worktree and in
  `<patch>`, but the root is still not clean.
- `REPAIR_INTERNAL_ERROR:<where>:<patch>` → the verb failed unexpectedly at
  `<where>`. `<patch>` is the saved copy, or `none` when it failed before
  writing one. The root may still hold the edits: check it, and the worktree,
  before anything else.
- `STALE_MERGE_RESIDUE` / `TARGET_MISMATCH:<recorded>` → the root is mid-merge,
  or the reservation records a different task branch. Nothing was moved.
- `NOT_HELD` / `NOT_HOLDER:<t>` / `NOT_OWNER_SESSION:<t>:<pid>` /
  `HOLDER_INCOMPLETE` → this session does not hold the reservation, so this
  procedure has nothing to release either. Report it and stop in flight.

On every verdict except the first two and the last group, **do not call
`finish`**. The reservation stays held by this task, which is the state the user
must hear about in plain words: say that the merge mutex is **still held**, say
where the edits are (the root paths, the worktree, the patch, as the verdict
says), and stop with the task in flight. After recovering the edits, the user
releases with `./.aitask-scripts/aitask_merge_task.sh finish "<task_id>"` from
this session. If the session has ended, use `## Recovery ladder`.

## Exit — cleanup and release

Terminal state is `lock: none` on the archival path **and on every ordinary
in-flight exit** (released; task and branch retained). A `## Repair hand-off`
refusal is not ordinary: it ends with the reservation held, as that section
says.

**Rows whose `continues-to` is `recovery` are exempt.** Their terminal state is
`held-ladder`: the reservation is still held, the agent must say so in plain
words, must **not** report a released lock, and must **not** take ordinary
in-flight routing. They leave via `## Recovery ladder`.

```bash
./.aitask-scripts/aitask_merge_task.sh cleanup "<task_id>" "<task_name>" --task-complete
./.aitask-scripts/aitask_merge_task.sh finish "<task_id>"
./.aitask-scripts/aitask_merge_task.sh abort "<task_id>"
```

`cleanup` **never releases** the mutex — `finish` does. `--task-complete` is
required: without it the broker refuses and changes nothing, which is what stops
an in-flight path from deleting the branch its resume needs.

### `cleanup` verdicts

| verdict | lock | terminal-release | lock-through | continues-to | terminal-lock |
|---|---|---|---|---|---|
| `CLEANED` | ours-held | finish | immediate | archival | released |
| `CLEANED_PARTIAL:<remains>` | ours-held | finish | immediate | stop-in-flight | released |
| `CLEANUP_UNLANDED_COMMITS:<n>` | ours-held | finish | immediate | stop-in-flight | released |
| `CLEANUP_REQUIRES_COMPLETION` | ours-held | finish | immediate | stop-in-flight | released |
| `TARGET_MISMATCH:<recorded>` | ours-held | finish | immediate | stop-in-flight | released |
| `NOT_HELD` | none | none | n/a | stop-in-flight | n/a |
| `NOT_HOLDER:<t>` | not-ours | none | n/a | stop-in-flight | n/a |
| `NOT_OWNER_SESSION:<t>:<pid>` | not-ours | none | n/a | stop-in-flight | n/a |
| `HOLDER_INCOMPLETE` | not-ours | none | n/a | stop-in-flight | n/a |

**A deliberate narrowing of "any refusal verdict → still `finish`".** That rule
holds where the broker reports **our** lock still held
(`CLEANUP_REQUIRES_COMPLETION`, `TARGET_MISMATCH`). Where it reports the lock
absent (`NOT_HELD`) or foreign (`NOT_HOLDER` / `NOT_OWNER_SESSION` /
`HOLDER_INCOMPLETE`), `terminal-release` is `none`: a second call cannot change
the outcome, and releasing another task's reservation is never correct.

#### cleanup / CLEANED

The worktree and `aitask/<task_name>` are gone. `terminal-release` `finish`,
`continues-to` `archival` — run `finish`, then return to Step 9 for archival.

#### cleanup / CLEANED_PARTIAL

Teardown was incomplete and the reservation is **kept**. Surface exactly what
remains (the reported `WORKTREE_KEPT=<reason>` / `BRANCH_KEPT=<reason>` pairs, or
`cleanup_did_not_run` when the delegate never produced a well-formed result) and
offer "Retry cleanup" / "Release and stop in-flight".

For `WORKTREE_KEPT=other_worktree`, `unregistered_checkout` or
`symlink_to_checkout`, what sits at `aiwork/<task_name>` is not this task's, and a
retry alone repeats the answer. Give the user the remedy for that reason from the
`RESIDUE` list in `task-abort.md`, and retry once they have applied it, instead of
removing the rest by hand. The verdict carries no path: for
`unregistered_checkout` it is `aiwork/<task_name>`, or the directory that a symlink
there points to. For `symlink_to_checkout`, only the link is removed, never the
checkout it points to.

- **Retry cleanup** → run `cleanup` again and branch on the **new** verdict.
  Only a fresh `CLEANED` reaches archival.
- **Release and stop in-flight** → `terminal-release` `finish`, `continues-to`
  `stop-in-flight`.

**Never archive over residue.** A surviving worktree or `aitask/<task_name>` is
exactly the state the `POSTIMPL` resume needs in order to finish the job;
archiving the task would close the only route back to it, and would contradict
the teardown contract this delegates to, where **only** `CLEAN` is a success.
Whichever option is taken, the reservation is released, so the ladder terminates
— but a partial cleanup is never reported as success and never completes the
task.

#### cleanup / CLEANUP_UNLANDED_COMMITS

Only for a parent's integration branch (`--branch`). It has `<n>` commits that the
target does not contain (`unknown` when git cannot say). Nothing was removed, the
worktree included, and the reservation is **kept**: `terminal-release` `finish`,
`continues-to` `stop-in-flight`. `recover-cleanup / CLEANUP_UNLANDED_COMMITS` says how
to find the cause and what repairs it.

#### cleanup / CLEANUP_REQUIRES_COMPLETION

`--task-complete` was not passed, so nothing was touched. This is a **defect in
the call site** — this procedure always passes it. Surface it as such. The lock
is still ours: `terminal-release` `finish`, `continues-to` `stop-in-flight`. Do
not archive over an unclean teardown.

#### cleanup / TARGET_MISMATCH

The reservation records a different task branch than `aitask/<task_name>`, so the
broker refused rather than tear down the wrong task's work. Surface the recorded
branch as a defect; do **not** retry with another name. The lock is still ours:
`terminal-release` `finish`, `continues-to` `stop-in-flight`.

#### cleanup / NOT_HELD

The reservation is gone — it should not be, on a path that reached cleanup.
Surface it as a defect. `terminal-release` is `none` (a `finish` would report the
same thing and change nothing); `continues-to` `stop-in-flight`.

#### cleanup / NOT_HOLDER

The mutex is held by the reported **other** task. Surface as a defect;
`terminal-release` `none` — never release another task's reservation.
`continues-to` `stop-in-flight`.

#### cleanup / NOT_OWNER_SESSION

The mutex records this task id but a different session, so this process cannot
prove ownership. Surface with the reported holder and pid; `terminal-release`
`none`, `continues-to` `stop-in-flight`. `## Recovery ladder` covers a genuinely
dead session.

#### cleanup / HOLDER_INCOMPLETE

The lock records no task id, so ownership can never be matched. Surface;
`terminal-release` `none`, `continues-to` `stop-in-flight`, and point at
`## Recovery ladder`.

### `recover-cleanup` verdicts

| verdict | lock | terminal-release | lock-through | continues-to | terminal-lock |
|---|---|---|---|---|---|
| `CLEANED` | none | none | n/a | caller-path | n/a |
| `CLEANED_PARTIAL:<remains>` | none | none | n/a | stop-in-flight | n/a |
| `CLEANUP_UNLANDED_COMMITS:<n>` | none | none | n/a | stop-in-flight | n/a |
| `BUSY:<holder>:<waited>` | none | none | n/a | stop-in-flight | n/a |
| `NO_SESSION_ANCHOR` | none | none | n/a | stop | n/a |
| `RETAINED:<inner>` | ours-held | ladder | immediate | recovery | held-ladder |

Removes the worktree and branch of a parent whose integration branch **has landed**,
from any session. It takes a reservation of its own, never one that is held, and
always releases it. It removes nothing unless the target contains the landed commit
and everything on the branch. Only `integration-final-merge.md` calls it.

#### recover-cleanup / CLEANED

The worktree and the branch are gone, or were gone already. `terminal-release` `none`,
`continues-to` `caller-path`: the final merge goes on to the archive.

#### recover-cleanup / CLEANED_PARTIAL

Something remains, reported as for `cleanup / CLEANED_PARTIAL`, but the mutex is free:
`terminal-release` `none`, `continues-to` `stop-in-flight`. A `BRANCH_KEPT` can mean that
the target is checked out nowhere. Fix the reason, then retry; only `CLEANED` reaches
archival.

#### recover-cleanup / CLEANUP_UNLANDED_COMMITS

Nothing was removed: `terminal-release` `none`, `continues-to` `stop-in-flight`. The
branch has `<n>` commits that the local target does not contain (`unknown` when git
cannot say). The number does not tell why, and the two causes need different repairs:

- `final-status <parent_id>` says `LANDING_IN_TARGET:yes` → somebody committed to the
  branch after the landing. Show them with `git log <target>..<branch>`; the user
  decides where they belong.
- anything else → the local target does not contain the recorded landing, so it is
  behind, or was moved back. The branch is as it should be: bring the target up to
  date, then retry.

#### recover-cleanup / BUSY

Another task holds the mutex, or a live session of this parent. Nothing was removed:
`terminal-release` `none`, `continues-to` `stop-in-flight`. Try again when it is done.

#### recover-cleanup / NO_SESSION_ANCHOR

As for `begin / NO_SESSION_ANCHOR`: nothing was acquired or removed.
`terminal-release` `none`, `continues-to` `stop`.

#### recover-cleanup / RETAINED

The work is done, or was refused, as the wrapped verdict says, but the release
**failed**: the mutex is still held. `terminal-release` `ladder`, `continues-to`
`recovery`, `terminal-lock` `held-ladder`. Go to `## Recovery ladder`.

### `finish` verdicts

| verdict | lock | terminal-release | lock-through | continues-to | terminal-lock |
|---|---|---|---|---|---|
| `RELEASED` | none | none | n/a | caller-path | n/a |
| `NOT_HELD` | none | none | n/a | caller-path | n/a |
| `NOT_HOLDER:<t>` | not-ours | none | n/a | caller-path | n/a |
| `NOT_OWNER_SESSION:<t>:<pid>` | not-ours | none | n/a | caller-path | n/a |
| `HOLDER_INCOMPLETE` | not-ours | none | n/a | caller-path | n/a |
| `RETAINED:release_failed` | ours-held | ladder | immediate | recovery | held-ladder |

#### finish / RELEASED

The reservation is released. `terminal-release` `none` — it has just been
discharged. `continues-to` `caller-path`: resume whatever brought you here
(archival on the completion path, or the in-flight stop).

#### finish / NOT_HELD

There was no reservation to release. Surface as a defect — this path believed it
held one. `terminal-release` `none`, `continues-to` `caller-path`.

#### finish / NOT_HOLDER

The mutex is held by the reported other task, so nothing was released. Surface as
a defect; `terminal-release` `none` — never force another task's lock from here.
`continues-to` `caller-path`.

#### finish / NOT_OWNER_SESSION

The mutex records this task id but a different session (reported holder and pid),
so release was refused. `terminal-release` `none`, `continues-to` `caller-path`.
Point at `## Recovery ladder` if that session is genuinely gone.

#### finish / HOLDER_INCOMPLETE

The lock records no task id and can never be matched. `terminal-release` `none`,
`continues-to` `caller-path`; point at `## Recovery ladder`.

#### finish / RETAINED

The release was attempted and **failed** — the reservation is still held. Do
**not** call `finish` again: `terminal-release` is `ladder`, `continues-to` is
`recovery`, `terminal-lock` is `held-ladder`. Say plainly that the merge mutex is
still held, and go to `## Recovery ladder`.

### `abort` verdicts

| verdict | lock | terminal-release | lock-through | continues-to | terminal-lock |
|---|---|---|---|---|---|
| `ABORTED` | none | none | n/a | stop-in-flight | n/a |
| `RELEASED_NO_MERGE` | none | none | n/a | stop-in-flight | n/a |
| `ABORT_FAILED:<msg>` | ours-held | ladder | immediate | recovery | held-ladder |
| `ABORT_UNSAFE:<state>:<remedy_flag>` | ours-held | ladder | immediate | recovery | held-ladder |
| `NOT_HELD` | none | none | n/a | stop-in-flight | n/a |
| `NOT_HOLDER:<t>` | not-ours | none | n/a | stop-in-flight | n/a |
| `NOT_OWNER_SESSION:<t>:<pid>` | not-ours | none | n/a | stop-in-flight | n/a |
| `HOLDER_INCOMPLETE` | not-ours | none | n/a | stop-in-flight | n/a |
| `RETAINED:<inner>` | ours-held | ladder | immediate | recovery | held-ladder |

#### abort / ABORTED

The merge was aborted, the tree verified clean, and the reservation released.
`terminal-release` `none`, `continues-to` `stop-in-flight`: end the workflow with
the task in-flight and `aitask/<task_name>` retained (**Stopped** banner,
`workflow-end.md`, `outcome=in-flight`).

#### abort / RELEASED_NO_MERGE

There was nothing to abort — the merge failed before touching anything — and the
reservation was released. This is the normal outcome after `MERGE_FAILED`.
`terminal-release` `none`, `continues-to` `stop-in-flight`.

#### abort / ABORT_FAILED

`git merge --abort` ran but the tree did not reach a clean state, so **the
reservation was deliberately kept** rather than handing a broken tree to the next
caller. `terminal-release` is `ladder`, `continues-to` `recovery`,
`terminal-lock` `held-ladder`. Surface the message and go to
`## Recovery ladder`.

#### abort / ABORT_UNSAFE

The tree is in a state this session did not create (the reported `<state>`), so
the broker refused to discard it and **kept the reservation**.
`terminal-release` is `ladder`, `continues-to` `recovery`, `terminal-lock`
`held-ladder`.

**Echo the remedy flag the broker named.** The verdict's second field is the
flag to pass to `force-release`; render it from the parsed verdict, never from a
fixed string. The broker owns the state-to-remedy mapping, and a command naming
the wrong remedy for the observed state sends the user to a refusal that touches
nothing. Then go to `## Recovery ladder`.

#### abort / NOT_HELD

There was no reservation to abort. Surface as a defect; `terminal-release`
`none`, `continues-to` `stop-in-flight`.

#### abort / NOT_HOLDER

The mutex is held by the reported other task. `terminal-release` `none` — never
abort into another task's reservation. `continues-to` `stop-in-flight`.

#### abort / NOT_OWNER_SESSION

The mutex records this task id but a different session (reported holder and pid).
`terminal-release` `none`, `continues-to` `stop-in-flight`; point at
`## Recovery ladder` if that session is gone.

#### abort / HOLDER_INCOMPLETE

The lock records no task id and can never be matched. `terminal-release` `none`,
`continues-to` `stop-in-flight`; point at `## Recovery ladder`.

#### abort / RETAINED

The abort succeeded but the release did not — **the reservation is still held**,
despite the wrapped inner verdict reading like a release. `terminal-release` is
`ladder`, `continues-to` `recovery`, `terminal-lock` `held-ladder`. Do not call
`finish` afterwards; go to `## Recovery ladder`.

## Recovery ladder

Reached only from a `recovery` row, where `terminal-lock` is `held-ladder`. State
first, in plain words, that **the merge mutex is still held** and that no other
task can merge until it is cleared. Then:

1. **Describe the holder.**

   ```bash
   ./.aitask-scripts/aitask_merge_task.sh status
   ```

2. **If `FREE_GUARD_PRESENT`** — a `.gc` guard leaked and is blocking recovery.
   Remove it with `rmdir '<dir>.gc'/h.* '<dir>.gc'`. **Never** `rm -rf`: `rmdir`
   is structurally incapable of destroying a lock's contents, which is exactly
   why it is the prescribed cure. Two arguments because the guard now carries a
   holder record (`h.<pid>.<nonce>`), so a bare `rmdir '<dir>.gc'` returns
   ENOTEMPTY. If `status` reported a holder pid, check that process is really
   gone first — a guard whose holder is alive is never stale.

3. **Dry-run the release** to see the holder, the tree residue, the remedy flag
   the broker itself derives, and a copy-safe armed command bound to this exact
   holder:

   ```bash
   ./.aitask-scripts/aitask_merge_task.sh force-release
   ```

4. **Run the armed command the dry run printed, verbatim.** It carries the
   `--expect <token>` that pins the holder, so a holder that changed in between
   is refused rather than silently overridden. Where a verdict named a remedy
   flag (`ABORT_UNSAFE`), that flag is the one to use — take it from the verdict
   or the dry run, never from memory.

   The dry run also names the **merge directory** the remedy acts on. When that is
   an integration worktree, `--reset-hard` discards the uncommitted edits of
   **every** task working there: have the user confirm each entry it lists first.
   `RECOVERY_FAILED:merge worktree is not the recorded one` means that another
   branch or repository is there now, and nothing was reset. Check the output
   branch out there again, or move that directory away, then repeat step 3.
   `RECOVERY_FAILED:the reservation record does not prove which tree …` means that
   the lock's `merge_mode` / `merge_dir` fields are damaged, or belong to an older
   version and prove nothing from this checkout. Nothing was reset. The dry run
   says what the fields must hold; never guess them.

`force-release` refuses a provably live holder, and its own verdicts are the
human's to read — they are documented with the lock model rather than rendered
here. The ladder terminates: either the mutex is released, or the tool names the
specific reason it will not act on it.
