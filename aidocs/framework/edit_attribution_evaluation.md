# Does `ait who-edits` help? A field trial

In a small trial, agents and one person used `ait who-edits` to find the other
live task on a shared file before anything was committed. The command never
printed a wrong name. The trial is too small to rule out a rare one.

- **Agents:** 11 of 12 sessions named the right task for the shared file. The
  twelfth shortened `t301_1` to `t301` in its answer.
- **Person:** named 0 of 3 tasks with Git alone and 2 of 3 with the command. The
  third was only declared in a plan.
- **Cost:** the hook added about 160 ms to each edit.
- **Side effect:** while an edit hook runs, Claude Code takes another session's
  edit for the work of a formatter.

This tests the pilot: the opt-in Claude Code hook for `Edit` and `Write`, and the
lookup. Codex was added later and is covered in [Codex](#codex). The evidence behind the naming rules is in `edit_hook_feasibility.md`.

## Setup

- Claude Code 2.1.354 on one Linux machine, in interactive sessions. Haiku 5.5,
  and Sonnet 5.6 for one run.
- Every run used a new scratch project with the hook installed by
  `ait setup --with-edit-capture`. The remote was a local directory.
- The harness chose who edits what, so it knew the true writer. The writer was
  proved from each session's own transcript, its process and the lock it held.
- **Order:** A edited one file of its own and then the shared file, and was held
  there. B edited the shared file, looked up every file and answered. Then A was
  released and did the same. Both sessions stayed open, and nothing was committed.
- The prompt gave the agents the file names and the exact command. It said that
  other agents might be editing, but not which. So the trial does not show whether
  an agent would think of running the command by itself.

| File | What happened to it | Right answer |
| --- | --- | --- |
| Shared | Edited by A and B | The other session's task |
| Declared | Target in A's approved plan, not edited | A, as a declared target only |
| Extra | Edited by A outside its plan, and changed in task T's own worktree | A observed, T as a possible merge overlap |
| Shell | Changed by a shell command | Unknown |
| Context | Only mentioned in A's plan | Nobody known |
| Decoy, clean | Not touched | Nobody known |

## Runs

21 of the agreed 24 turns were spent. No run was invalid.

| Run | Model | Turns | Result |
| --- | --- | --- | --- |
| Two agents, 7 files | Haiku | 2 | Valid |
| Two agents, 7 files | Haiku | 2 | Valid |
| Two agents, 7 files | Sonnet | 2 | Valid |
| The same, then a session without capture, commits and a later session | Haiku | 4 | Valid |
| From a task's own worktree | Haiku | 1 | Valid |
| Hook on and off, 3 pairs | Haiku | 6 | Valid |
| Two agents and a person, 5 files | Haiku | 2 | Agents valid. The person stopped after one answer |
| The same again | Haiku | 2 | Valid |

In the first guided session the question window showed an example task number that
looked like an answer. The person typed it for a file that nobody had changed, and
stopped. That half counts as missing, not as a result. The window was reworded for
the second session.

## Names printed by the command

| Lookups by | Names printed | Right | Wrong | Undetermined |
| --- | --- | --- | --- | --- |
| Agents (76 lookups) | 36 | 36 | 0 | 0 |
| Harness and person (35 lookups) | 24 | 24 | 0 | 0 |

- All 60 names were `confirmed`. `probably` never appeared live, so this trial
  says nothing about how people read it.
- The 60 names are not independent. They come from 20 session and file pairs,
  shown again in many lookups.
- **Unknown writers:** the file changed by a shell command never got a name, in
  any run. The one edit by a session with capture turned off was missed. Both are
  documented limits, and Git still showed the file as modified.
- **After commits:** a partial and a full commit left the observed rows as they
  were. A later session was not listed for the shared file, and rows of closed
  sessions read `ended`.
- **From a task's own worktree:** an edit to the shared checkout by absolute path
  was recorded. The edit to the file of the same name in the worktree was not, and
  appeared only as a possible merge overlap.

## The agents' answers

Scored for the shared file. Credit needed a lookup of that file after the
session's own edits, with a result that supports the answer.

| Outcome | Sessions |
| --- | --- |
| Right peer named | 11 of 12 |
| Known peer missed | 0 of 12 |
| Wrong task named | 1 of 12 |
| No lookup, or an answer that the lookup does not support | 0 of 12 |

The wrong one is Sonnet as session B. Its text names `t301_1` and explains the
risk correctly, but its final lines say `t301`, which is the parent task. The
prompt asked for `t<number>`, which invites that. The prompt now asks for the full
number. The score stays, because the rule was fixed before the run.

The other 64 answers were compared by hand with the output that the agent saw:

- All were supported, apart from the same shortening in two of them.
- No agent took a declaration or a possible overlap for an observed edit.
- For its own extra file, A always named T, the task with the possible overlap.
- For files without a name, the answer was always "unknown".
- One text said that nothing was observed for the extra file, although A's edit
  was. Its final answer for that file was right.

## The person's answers

One person, five files, first with Git only and then with
`ait who-edits --fetch`. File names, task numbers and order were random, and the
project did not change in between. The person knew the design of the trial.

| File | Git only | With the command |
| --- | --- | --- |
| Shared | Could not tell | Both tasks, right |
| Extra | Could not tell | The observed task, right |
| Declared | Could not tell | Could not tell. The output did list the declaring task |
| Shell | Could not tell, right | Could not tell, right |
| Clean | Could not tell, right | Could not tell, right |

The person said that the output helped for all five files, and left the question
about unclear parts empty each time. An answer took 9 to 46 seconds with the
command and 2 to 14 seconds with Git only.

**Declared files:** the person did not name the declaring task, while every B
session did. The file had no change to commit, so "nobody" is also a sensible
reading of the question. One answer cannot tell these apart.

## Cost of the hook

Six interactive sessions with 10 edits each, in the order on, off, off, on, on,
off. They had the same model and prompt, and no other edit hook. The scratch remote
held a copy of this repository's lock branch. For each edit with the hook on, a
stored record proves that the hook ran inside that call and read the lock. With the
hook off, nothing was recorded. No edit was excluded.

| Pair | Median on | Median off | Added | System load |
| --- | --- | --- | --- | --- |
| 1 | 176 ms | 14.5 ms | 162 ms | 8 to 10 |
| 2 | 179 ms | 17.5 ms | 162 ms | 7 to 8 |
| 3 | 177.5 ms | 18 ms | 160 ms | 7 to 8 |

All 30 edits per side have p50 178 ms and p95 204 ms with the hook, and 17 ms and
21 ms without. The gap of 161 ms at p50 and 183 ms at p95 is a difference between
two distributions, not a percentile of paired differences.

There are only three independent pairs, all on one machine, so no significance is
claimed. The hook uses no network. The lookup does, with `--fetch`.

Turning it on and off takes one command each, `ait setup --with-edit-capture`
and `ait setup --no-edit-capture`. The change lands in `.claude/settings.json`,
which a project normally commits. Only sessions started afterwards use the hook.

## Side effect: another session's edit is taken for a formatter

If a file changes while a `PostToolUse` hook runs, Claude Code tells the agent that
the hook modified it, "likely a formatter", and that its next edit will not fail as
stale. In these runs the other change was B's edit. In all six runs with two agents
A got this message and passed it on in its answer.

The harness caused this by holding A inside a hook of its own for 11 to 16 seconds.
With the shipped hook alone, the window is only as long as that hook runs, about
0.16 seconds per edit. It is not specific to this hook: any `PostToolUse` hook
opens it. `ait who-edits` still named B correctly.

## Codex

Five live naming runs with Codex 0.179.0 (`gpt-6-luna`) on the same machine,
2026-12-27. All printed names were right. The answers of agents and people were
not tested again.

| Run | Turns | Result |
| --- | --- | --- |
| Two Codex sessions on one file, one switches its task | 2 | As expected |
| The same again | 2 | As expected |
| Codex switches its task, Claude Code 2.1.354 (Haiku 5.5) edits the same file | 2 | As expected |
| Three patches: several files, a move, a delete. Then one patch across the shared checkout and a task's own worktree | 2 | As expected |
| One edit, Codex started without `--no-daemon`, as the framework does | 1 | As expected |
| Hook on and off, one pair | 2 | Not measured, see below |
| Event check before the code was written | 1 | The project hook ran twice for two good patches, and not for a failing one |

All of the agreed 12 turns were spent. "As expected" means that every row, name and
level matched.

- **Task switch:** the edit before the switch kept the old task (`confirmed` with
  `--fetch`). Edits after it named the new one as `probably`.
- **Does Codex wait for its hook?** A second hook held the first session after its
  edit while the harness moved it to another task. In all three runs the file of
  the next edit was still unchanged right before the release. The rule that trusts
  the shipped entry rests on this.
- **Patches:** all six paths were `confirmed`, the old and the new name of the move
  included. For the patch across two trees only the shared file was recorded.
- **Framework launch:** the other runs passed `--no-daemon`, which the framework does
  not. In the run without it no app-server ran below the pane, and the edit was
  `confirmed`.
- **Repeated or late callbacks:** only counted. Codex uses other call ids in its
  hook than in its transcript, so single calls cannot be matched. In
  the three runs with a task switch, calls and callbacks were equal in number.

**Live cost: not measured.** With the hook on, 10 patches had a median of 249 ms
(230 to 305 ms), at a system load of 16. The session without the hook put all its
edits into one patch, so there is nothing to compare with.

**Offline cost:** the whole hook, with a copy of this repository's lock branch, at a
system load of about 3. Small records have 15 replays each, large ones 3:

| Files in the patch | Files already in the session's record | p50 | Slowest |
| --- | --- | --- | --- |
| 1 | up to 1 | 139 ms | 227 ms |
| 10 | up to 10 | 194 ms | 262 ms |
| 50, each in its own folder | up to 50 | 321 ms | 425 ms |
| 1 | 4000 | 189 ms | 227 ms |
| 200, in 20 folders | 4000 | 275 ms | 368 ms |

The hook is stopped after 5 seconds. The stored record is checked twice for each
patch, whatever its size, because one check per file took longer than that.

**An unaccepted hook stops Codex at its start.** With the shipped entry installed
and not accepted, Codex started with the framework's arguments showed "Hooks need
review" and waited: *Review hooks*, *Trust all and continue*, or *Continue without
trusting (hooks won't run)*. No turn was used, nothing was accepted, and nothing was
recorded. An agent started by the framework waits there as well.

**Not tested live:** accepting the hook (the runs used Codex's flag that skips the
question), Codex on its shared background service, an npm install of Codex, and
headless `codex exec`.

## Offline checks

These use no agent and are not live evidence. `bash tests/test_edit_hook_probe.sh`
runs them.

- **Scenarios:** every scenario runs with a scripted agent, through the real hook,
  locks and command.
- **Integration checkout:** in a real one, with `AIT_INTEGRATION_PREVIEW=1` in the
  test only, an edit is recorded for that checkout. An edit in a child task's own
  worktree is not recorded, from there or from the shared checkout. An edit from
  there to the shared checkout is. Naming a task in an integration checkout is not
  covered.
- **Scoring:** wrong writers, invalid runs and cost figures each have controls that
  must be caught.

## Limits

- 12 agent sessions with lookups and one person. A rare wrong name can go unseen,
  and one person's view is not general.
- One machine, Linux, and a remote without network delay. The answers of agents and
  the person were tested with Claude Code only.
- Two sessions at a time, short tasks, and small files with one-line edits.
- Not tested live: a project path with a space, and integration checkouts. A task
  switch was tested with Codex, and for Claude Code in `edit_hook_feasibility.md`.
