# Workflow End Banner Procedure

The one fixed-format message that tells the user a task-workflow run is **over**,
and how it ended. Every run ends with exactly one banner, which is also its last
output:

- `## Complete` — the run reached its final step. Shown by `SKILL.md` **Step 10**
  after archival and push, and by `aitask-pickrem` / `aitask-pickweb` at their
  own final step.
- `## Stopped` — the run ended somewhere else. Shown at every early or alternate
  exit: a deferral, a revert to `Ready`, an abort, a split into children, or a
  stop that left the task as it was.

Before this procedure existed, a run had no closing message. Under a
feedback-disabled profile the last line on screen was a profile note, and every
early exit printed its own ad-hoc text or nothing at all. The banners are defined
here once, and every exit site *references* this file instead of copying the
text. A reference cannot drift or drop a line the way a copy can.

**The banner is a message for the user; the workflow never branches on it.** No
gate or TUI reads it. The monitor's blue DONE badge comes from the task file:
from the `workflow_done` record that **Record the workflow end** below appends,
never from the banner text. The one reader is the
sitrep harvest (`aitask_sitrep_harvest.sh`, see **Sitrep harvest** below), which
turns the closing message and banner into todo items so the agent's window can
be closed. For a child task that includes the parent's next-sibling record,
seeded from the optional `next sibling:` line (see **Next sibling** below), and
any trail handle the **Next in trail** block below names. Its grammar is pinned to the two templates below by
`tests/test_sitrep_harvest.py`, so changing a banner line means changing that
test too.

This procedure never prompts and is the same under every profile. It is safe to
reference from headless (`remote`) runs.

## Next in trail (Complete only)

When the task belongs to an implementation trail, the end of the closing
message says what comes next in that trail. Run this **first**, before the
prior-session leak check and the sitrep harvest below, so both see the closing
message as it will be displayed.

**Condition.** Run it only when **this run executed `aitask_archive.sh` for the
task and the script exited 0** (it printed `COMMITTED:` and no
`GATE_PENDING:`), whatever step of the calling skill ran it. Never for
`## Stopped`, and never for `aitask-pickweb`'s alternate outcome, which runs no
archive script.

1. List the trails, for the task and, when the archive printed
   `PARENT_ARCHIVED:`, for the parent too:
   ```bash
   ./.aitask-scripts/aitask_trail.sh member-of <task_id> [<parent_id>]
   ```
2. Group the `IN_TRAIL:` lines by handle, **keeping every archived id that
   matched it together with that line's own wave field**: the child and the
   parent may be in different trails, or in one trail at different waves. Then,
   once **per distinct handle**:
   ```bash
   ./.aitask-scripts/aitask_trail.sh next <handle>
   ```
3. Append one block per handle to the **end of the closing message**, after the
   work summary and before the banner:
   ```text
   Next in trail <handle> — <TITLE: value> (archived: t<id> wave <waves>[, t<id> wave <waves>])
     - t<id> · wave <waves> · <status> · <readiness>
     - ...
     drift: <drift line>
   ```
   - `<handle>` is copied verbatim from the `IN_TRAIL:` line. The `archived:`
     list names **only the ids whose own `IN_TRAIL:` line carries this handle**,
     each with the wave field of that line (`-` when it has none). A parent-only
     membership lists the parent, never the child; an id that is `NO_TRAIL:` is
     listed in no block.
   - Member lines are the first **5** `HIGHLIGHT:` lines **in the order
     printed** (the trail's own order; do not re-sort or filter them), each
     from its fields `<ref>|<waves>|<state>|<readiness>|<n>|<status>|…`, with
     the ref written `t<id>` for this project's tasks. When `SUMMARY:` says
     `highlighted=` more than 5, add `  - +<N> more` with N = that count − 5. With `highlighted=0` in `SUMMARY:`, the only member line
     is `  - every member has landed`.
   - The drift line comes from `FRESHNESS:<verdict>|<detail>`:

     | `FRESHNESS:` | drift line |
     |---|---|
     | `current\|-` | `drift: CURRENT` |
     | `stale\|<codes>` | `drift: STALE (<codes>) — refresh with /aitask-trail --refresh <handle>` |
     | `unknown\|<reason>` | `drift: unknown (<reason>) — could not check whether this trail is current` |

     `unknown` is a verdict the drift check could not give. Print the title and
     member lines as usual, and never call it CURRENT or STALE or suggest a
     refresh for it. A trail whose member was just archived is normally STALE
     (`task_completed`); that is expected.
4. **When there is nothing to show:**
   - Every requested id `NO_TRAIL:` → print nothing at all. With the parent
     queried too, an id that is `NO_TRAIL:` beside one that is `IN_TRAIL:`
     simply appears in no block.
   - An `UNKNOWN:` line, an `ERROR:` line or a non-zero exit (from either
     command) → instead of that block, one line:
     `trail membership (or next members) unknown: <reason>`.

This section is **read-only**: it never refreshes or writes a trail, never
writes sitrep state, and never computes an order, a readiness or a drift verdict
of its own. Nothing here blocks or changes the ending. The handle stays inside
the closing message, so the sitrep harvest below records it as a trail source
of the triage item.

## Prior-session release

Before the sitrep harvest, finish this run's prior-session handling (see
`prior-session-context.md`). It never prompts, and the banner stays the last
thing you output.

1. **Leak check, only when `prior_session.state` is `read`:** run
   `prior-session-context.md` `## Leak check` with `--stdin` on the closing
   message and banner you are about to display, and reword any line it flags.
   If the check is unavailable (`NO_PRIOR_CONTEXT:` after the read), rebuild or
   drop the digest-derived text of the closing message, and add the line
   "Prior session: leak check unavailable (`<reason>`) — closing message rebuilt
   from re-verified facts" to the closing message. Do **not** reopen or edit the
   plan: it is already committed, and usually archived.
2. **Release, always:**
   ```bash
   ./.aitask-scripts/aitask_repick_context.sh release <task_id>
   ```
   Ignore its output. It runs unconditionally, because the archive routes of
   Step 3 never reach the detection that sets `prior_session`, and it is free
   when no context was requested (`NOOP:not_requested`). In `aitask-pickrem` /
   `aitask-pickweb` runs it is always that no-op.

## Sitrep harvest (best-effort)

Immediately **before** you display the closing message and the banner, pipe
exactly that text (the closing message, then the banner, as you are about to
display them) into the harvest:

```bash
./.aitask-scripts/aitask_sitrep_harvest.sh banner --task <task_id> --skill <skill_name> <<'SITREP_EOF'
<the closing message, verbatim>

<the banner, verbatim>
SITREP_EOF
```

Keep the quoted `'SITREP_EOF'` delimiter, so the shell expands nothing in the
text. Ignore the command's output and exit status: it never prompts, a failure
changes nothing in the workflow, and you do not mention it unless the user asks.
For `## Complete`, run **Record the workflow end** below next; then display the
closing message and the banner as usual. The banner is still the last thing you
output.

## Record the workflow end (Complete only)

The **last command** of a `## Complete` ending, after the sitrep harvest and
immediately before you display the closing message and the banner. It records
that this run reached its final step for the archival it made:

```bash
./.aitask-scripts/aitask_gate_record.sh --only-if-archived-by <commit> <task_id> workflow_done pass type=human
```

`<commit>` is the archival commit from the archive script's `COMMITTED:<hash>`
line (the banner's `commit`).

**Condition.** The same as **Next in trail**: this run executed
`aitask_archive.sh` for the task and the script exited 0, whatever step of the
calling skill ran it. Run it whether or not the push succeeded
(`pushed: no` still records). Never for `## Stopped`, and never for
`aitask-pickweb`'s alternate outcome, which archives nothing. Record the task
the run archived (a child, not its parent, even when the parent was
auto-archived too).

Run it under **every** profile, with or without `record_gates`: it is an
observation, not a gate the task declares. Ignore its output and exit status,
and do not mention it unless the user asks. It is best-effort and never
prompts: a skip or a failure changes nothing in the workflow.

What it changes: the monitor and minimonitor show an archived task as `ARCH`
(umber) until this record exists, and as the blue `DONE` once it does. The
badge turns blue at this command's **local** append, while its commit and push
may still be running. A skipped or failed record leaves the task `ARCH`, which
is accurate: the run's end is not recorded. Do not try to detect or repeat it.

## Rules

- **Display the banner as a fenced `text` block, its first line verbatim.** The
  fence keeps markdown rendering from joining its lines into one paragraph. Copy
  the first line exactly as written below: no paraphrase, no reflow, no
  translation. It is the line a user scans for.
- **Exactly one banner per run, and it is the last thing you output.** Display it
  **after** the exit's own message (a closing message, a recovery hint, a
  verdict's required wording) and never **instead of** that message. If you
  display a banner and the run then continues (it should not), the next ending
  shows its own banner. A banner never ends a run that was not ending.
- **The outcome describes the task's actual state, not the exit's label.**
  `unchanged` is reserved for a run that made **no** change: nothing claimed, no
  status written, no plan saved or committed. Any exit reached after the run
  claimed the task or saved a plan takes its outcome from the task's state at
  the moment it ends. When the exit site cannot know that state statically,
  re-read `status` from the task file. Name any work that was kept, such as a
  committed plan or a retained `aitask/<task_name>` branch, in `reason` or
  `next`. Reading state for the banner is **read-only**: never release, take or
  rewrite another session's lock or assignment in order to describe it.
- **`<name>`** is the task file's stem without its `t<id>_` prefix (e.g.
  `t42_add_login.md` → `add_login`). When an exit fires before a task file was
  resolved but a task number was requested (a pre-claim refusal in
  `aitask-pickrem` / `aitask-pickweb`), use the requested `t<N>` and omit the
  name. An exit with no task number at all, such as a profile-resolution failure,
  is not a workflow run and shows no banner.

## Complete

**Input:**

| Variable | Description |
|----------|-------------|
| `task_id` | The task that completed (`16` or `16_2`). |
| `task_name` | Its name, per the Rules above. |
| `commit` | The archival commit hash, from the archive script's `COMMITTED:<hash>` line. |
| `pushed` | `yes` when the push after archival succeeded, otherwise `no`. |
| `follow_ups` | Task ids this run created: the Step 8b upstream-defect, Step 8c manual-verification and Step 8d risk-mitigation follow-ups. `none` when there are none. |
| `next_sibling` | Child tasks only, see **Next sibling** below: `t<P>_<M> — <one-line reason>`, or `none`. Omit the line when the rule below says so. |

Display:

```text
✔ aitask workflow complete — t<task_id> <task_name>
  outcome: archived (commit <commit>) · pushed: <pushed>
  follow-ups created: <follow_ups>
  next sibling: <next_sibling>
```

When the archive script also printed `PARENT_ARCHIVED:`, append
` · parent archived` to the `outcome:` line.

**Next sibling.** Add the `next sibling:` line only when the task is a **child**
(`<task_id>` is `<P>_<N>`) and the archive printed **no** `PARENT_ARCHIVED:`.
Omit it for a parent task, when the parent was archived, and in pickweb's
alternate outcome. To fill it, list the remaining siblings:

```bash
./.aitask-scripts/aitask_ls.sh -v --children <P> 99
```

Name the `Ready`, unblocked sibling that this run's work best sets up, using
what you just learned: your plan's notes for sibling tasks, the shared code you
created, the sibling your work unblocks. Write it as `t<P>_<M> — <one-line
reason>`. When no sibling is a sensible next pick, write `none` (optionally
`none — <reason>`). When the archive printed
`PARENT_INTEGRATION_PENDING:<P>|<branch>|<target>`, no sibling is left and the line reads
`none — all children done; /aitask-pick <P> runs the final merge into <target>`. The sitrep harvest records the pick on the parent's
next-sibling record. It checks the pick against the task files and the picker's
dependency rules, and falls back to a mechanical pick when the line is missing
or the pick is not pickable.

**`aitask-pickweb` alternate outcome.** pickweb never archives. Its final step
writes a completion marker for `aitask-web-merge` to apply later, so its
`outcome:` line reads
`outcome: implemented on branch <branch> · archive pending (run aitask-web-merge)`
and `pushed:` is omitted. The first line is unchanged.

## Stopped

**Input:**

| Variable | Description |
|----------|-------------|
| `task_id` | The task the run was working on, or the requested `t<N>` (see Rules). |
| `task_name` | Its name, per the Rules above. |
| `outcome` | One value from the outcome table below. |
| `reason` | One line saying why the run ended here. |
| `next` | What the user does to continue: the re-pick command, the manual step, or `nothing — the task is unchanged`. |

`outcome` is a closed vocabulary:

| `outcome` | The task after this run |
|-----------|-------------------------|
| `in-flight` | Still `Implementing` and re-enterable, e.g. archival deferred, a merge stopped, or a paused checklist. |
| `ready` | Reverted to `Ready`. `reason` says whether the approved plan was kept. |
| `aborted` | Ended by an Abort Procedure (Task Abort, or the pickrem/pickweb Abort Procedure): returned to its pre-run status. pickweb's abort has nothing to revert, because it never changed the task file. |
| `split` | Decomposed into child tasks; the parent stays `Ready` with pending children. |
| `unchanged` | Nothing was claimed or changed by this run (see the outcome-accuracy rule). |
| `postponed` | Set to `Postponed` by this run, which then released it — the premise check's "Postpone task" (`premise-staleness.md`). `next` says how to make it `Ready` again. |

Display:

```text
■ aitask workflow stopped — t<task_id> <task_name>
  outcome: <outcome>
  reason: <reason>
  next: <next>
```

Then **end the workflow**. Nothing runs after the banner.
