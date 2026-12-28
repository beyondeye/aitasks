# Edit-hook feasibility: which evidence can name the task behind an edit?

Native hooks in Claude Code and Codex reliably report a finished edit and its
path. Naming the task is less certain, so the result is graded: a confirmed
task, a probable task, or an edit with no task. Declarations from approved plans
stay the fallback for every agent, including OpenCode.

The purpose is advisory conflict detection: telling a developer whom to ask
before both change a file. No level here grants permission to stage, overwrite
or revert anything, and an empty result never proves a file is free.

- Tested: Claude Code 2.1.348, Codex 0.178.0, OpenCode 2.5.1 on Linux, with
  small models. The results apply to those versions only.
- Evidence: 54 live trials (65 of 120 allowed turns), 18 synthetic replays and a
  16-case comparison of claim sources, in `tests/data/edit_hooks/`.
  `bash tests/test_edit_hook_probe.sh` recomputes every rule answer and verdict from
  them.

## Evidence levels

| Level | Shown when | What it tells the reader |
| --- | --- | --- |
| Confirmed | A tool reported the edit, and the session record and the task lock name the same task. | Ask this task. |
| Probable | A tool reported the edit, and the lock names a task, but the session record is missing or differs. | Probably this task. Show the reason beside it. |
| Edit without a task | A tool reported the edit, and that agent process holds no lock, or more than one. | Someone edited it. Show agent, session tag and time. |
| Declared | An approved plan names the path as a target. | This task intends to change it. Says nothing about an edit having happened. |

The first three grade an observed edit. Declared is a separate kind of evidence:
show both when both exist, and never let one raise, lower or hide the other.

A session record alone never names a task. It was wrong in 24 live events, 18 of
them without any induced fault: after a task switch, with two tasks held, and for
nested agents.

How the levels did on the 116 live events whose edit provably changed the file:

| Lock read from | Level | Right | Wrong, ref rewound by the harness | Wrong otherwise |
| --- | --- | --- | --- | --- |
| Local tracking ref | Confirmed | 55 | 6 | 0 |
| Local tracking ref | Probable | 34 | 1 | 0 |
| Remote, for each edit | Confirmed | 55 | 0 | 0 |
| Remote, for each edit | Probable | 41 | 0 | 0 |

The other 20 events got no task. In 12 of them that was right: the session had
claimed nothing, or the edit came from a nested agent. In 8 a task was missed, 7
of them because one session held two locks.

Seven more live events are left out of this table: three failed or refused
calls, three writes of identical content, and one operation with no clear
outcome. They still test identity, so "Results by rule" below counts all 123. A
real adapter would show the three identical writes as edits unless it compared
content.

### What the six failures mean

All six wrong names from "session record plus local lock" came from one
deliberate control. One process claimed A, released it and claimed B. The
harness then moved the local tracking ref back to the commit that still showed
A. The session record also still said A, so both sources agreed on the old task.

Ordinary use in one checkout should not produce that state. Claiming, releasing,
checking and listing locks all fetch the lock branch, and a claim or release
also moves the local ref when it pushes. The control shows that two stale sources
can agree. It does not measure how often they do.

A natural way to a stale local ref exists, but it is narrower: the task's lock is
released or taken over from another clone or machine, and this checkout has not
fetched since. The ref then still names the task the process last claimed here.

## Where ownership can be read without a fetch per edit

A fetch before every edit costs about 0.4 s per network round trip. The
alternatives are the local tracking ref, a local ownership record kept up to date
by claim and release events, and the lock branch's own history. They were
compared offline over claims, releases, a switch and a resume, all through the
real lock script. The ownership record is a small test model. It was read in two
ways: what it says now, and what it says for the time of the edit.

| Case | Local ref | Remote, now | Ownership record, now | Ownership record, at edit time | Lock history, at edit time |
| --- | --- | --- | --- | --- | --- |
| Claimed, switched, or resumed in a new process | correct | correct | correct | correct | correct |
| Released, nested agent, or old process after a resume | withheld | withheld | withheld | withheld | withheld |
| Two claims held | withheld | withheld | withheld | withheld | withheld |
| Lookup runs after a switch | **wrong** | **wrong** | **wrong** | correct | correct |
| Local ref rewound (induced) | **wrong** | correct | correct | correct | correct |
| Lookup runs after a switch, and a later lock commit came from a machine with a slow clock | **wrong** | **wrong** | **wrong** | correct | withheld |
| Another machine's lock with the same process id and start time | withheld | withheld | withheld | withheld | withheld |
| Claim event lost | correct | correct | withheld | withheld | correct |
| Release event lost | withheld | withheld | **wrong** | **wrong** | withheld |
| Released from another clone | **wrong** | withheld | **wrong** | **wrong** | withheld |
| The same, after any local fetch | withheld | withheld | **wrong** | **wrong** | withheld |

| Source | Cost | Strength | Weakness |
| --- | --- | --- | --- |
| Remote, per edit | 0.4 s or more on every edit | Current | Slow. Gives nothing offline. Wrong if the lookup runs late. |
| Local tracking ref | about 48 ms | Already updated by every claim and release here. No new state. | Stale after a change from another clone, until the next fetch. Wrong if the lookup runs late. |
| Ownership record | under 0.1 ms to read 100 entries; writing was not measured | Can cover projects with no remote, where locks do nothing. Intervals answer late lookups. | New state. A lost event or a release elsewhere stays wrong until something corrects it. |
| Lock history at lookup | one fetch per question, plus about 80 ms | No cost per edit, no new writer. Right or silent in all 16 cases. | Needs a remote. One-second resolution. Silent when commit times are out of order. |

The local costs are medians on this repository, with 37 locks held and about
5,700 commits on the lock branch. They are one-off readings and are not in
`results.json`.

### Limits of the lock history

Each lock commit carries the clock of the machine that made it. If one clock is
wrong, commit order and time order disagree. Picking the newest commit dated
before the edit then names the wrong task: with A claimed at second 0, an edit
at 5, a switch to B at 10 and an unrelated commit dated 3 on top, it names B.

So the history may answer only when every commit on one side of the edit time is
later and every commit on the other side is earlier. Otherwise it gives no task.
The lock branch of this repository has no commit out of order among about 5,700,
so the rule would rarely cost an answer here.

Two clock faults can still go unseen. A release made on another machine with a
wrong clock can fit the order and hide that the task was already released. This
machine's own clock can be reset between a claim and an edit. Agreement with the
session record and the stored local lock makes a wrong name less likely, but it
does not prove the clocks.

### Match the machine as well as the process

A process id and start time can repeat on another machine, so a lock counts only
when its `hostname` is also this machine's. A lock without a known host name
gives no task. This applies to the local ref, the remote and the history. The
live trials ran before this check was added. All their locks were made on one
machine, so it does not change their results.

### Ownership record: events it would have to handle

This table is analysis. Only the cases in the comparison above were run.

| Event | Update | If it is missed |
| --- | --- | --- |
| Claim | Add task, process id and start time, after the push succeeds. | No task is named. |
| Release, archive, stale-lock cleanup | Close the entry before the push. | The old task is still named. |
| Forced takeover | Close the old entry, then add the new one. | The old task is still named. |
| Switch | Add B. While A is open the answer is ambiguous. | Same as a missed claim or release. |
| Resume | Match nothing from the old process, even for the same conversation. | No task is named, because the process differs. |
| Agent exit | None. A process that is gone matches no new edit. | Nothing. |

`aitask_lock.sh` is the one place all claims and releases pass through. A record
used alone would repeat the weakness of the session record: it believes the last
event it saw. Compare it with the local tracking ref, and lower the level when
they disagree.

## Recommendation for the pilot

Start with Claude Code `Edit` and `Write`, launched interactively by the
framework. One event gives success, an absolute path and the session id, with no
patch parsing. Codex `apply_patch` is the natural second adapter, and needs its
patch header lines read to find the paths.

1. **At the edit, use local sources only.** In a blocking `PostToolUse` hook,
   store path, time, session tag, agent process (id and start time), the task in
   the session record and the task in the local lock ref. Match locks by host,
   process id and start time. No network.
2. **At the lookup, grade it.** `ait who-edits` fetches the lock branch once and
   reads its history for the time of the edit. It is confirmed when the history,
   the session record and the stored local lock all name the same task. If only
   the history names it, or the others differ, it is probable. If the history
   gives no answer because commit times are out of order, or there is no
   connection, use the stored local answer, call it at most probable, and say
   why.
3. **Always list declarations** from approved plans beside the observations,
   including when no observation exists.
4. **Leave the ownership record out at first.** Reconsider it if projects without
   a remote need task names, or if fetching at lookup proves too slow.

Two points need a decision in t2554_3:

- The approved design withholds uncertain names and treats a wrong named writer
  as a failed case. A probable level relaxes that. The label and its reason must
  reach the reader, and a wrong *confirmed* name should still fail the case.
- The design avoids saving process ids. Grading at lookup needs the id and start
  time stored with the observation.

The lookup's fetch should leave the tracking ref alone
(`git fetch --refmap= --no-write-fetch-head`), so that asking a question changes
no ref.

This combination was not tested live as a whole. The hook event, the local
sources and the per-edit fetch were. The lock history was tested only in the
16-case comparison. The strict rule that was tested live end to end is "both,
fetched" below: it gave a complete result (right child task, landed change,
shared destination, from one event) in 4 interactive Claude `Edit` sessions and
3 `Write` sessions, with a different child task each time.

### What was built

`ait who-edits` and its hook (see `file_claims.md`, "Observed edits") follow this
recommendation, with these choices:

- Probable names are shown, with their reason.
- Process id, start time and host name are stored in the local, gitignored record.
- The lookup is offline unless `--fetch` is given. Offline, a name is at most
  probable.
- A task is named only when the hook entry is exactly the shipped, synchronous
  one.

**Live check** of the whole combination, with Claude Code 2.1.354, a small model
and interactive sessions: 3 runs, 6 turns. In each run two sessions with
different tasks edited one shared file, and one of them then switched tasks and
edited twice more.

| Checked | Result |
| --- | --- |
| Both sessions found before any commit | 3 of 3 runs |
| Wrong names, checked per session and edit | none, confirmed or probable |
| Edits before the switch, with `--fetch` | 5 of 6 confirmed. The other was probable: the harness changed a lock in the same second |
| Edits after the switch | 6 of 6 probable: the session record still names the first task |
| Callbacks against each session's own call list | 12 callbacks, 12 different call ids; none repeated, missing, without a call, or late |

The harness compared only the set of names in each answer. Which session made
which edit was checked afterwards, from the saved answers and the sessions' own
transcripts, for all 24 rows. The harness now makes that comparison itself.

Limits of this evidence:

- It says nothing about rarer faults, other versions or larger models.
- The hook entry then had no quotes around `$CLAUDE_PROJECT_DIR`, so it could not
  run in a project whose path has a space. The entry with quotes has since passed
  one live run, in a path without a space. A path with a space is tested through a
  shell only.
- The harness ran `ait setup` with the real home folder, before its guard took
  the first snapshot. It now uses a scratch home and runs inside the guard.

The check stopped at 6 of 10 planned turns, because the harness's guard found
that the third run had written a record of its scratch project into the real
`~/.claude.json`. No trust grant was added. The likely cause: the harness then
covered this file with a private mount on the file itself, and such a mount
disappears when another live session replaces the file by rename. An offline run
of that mount script shows the effect, but the third live run itself was not
traced.

Each trial now has a home folder of its own, with a synthetic `.claude.json`, so
a rename in the real home does not affect it. `tests/test_edit_hook_probe.sh`
checks this offline, beside a control that reproduces the loss. One live
`who_edits` run (Claude Code 2.1.354) and one canary each for Codex and OpenCode
passed with this setup, and the guard found no change. No other session replaced
`~/.claude.json` during the `who_edits` run, so only the offline test covers the
rename itself. `tests/data/edit_hooks/README.md` lists the covers that can still
be lost.

Hook cost per edit, 200 replays each against a copy of this repository's lock
branch: p50 156 ms and p95 175 ms in the main checkout, p50 204 ms and p95 243 ms
for a file in a task worktree. This includes starting bash and Python.

## Approved plans as the universal fallback

Observation has gaps that no identity rule closes: shell edits, OpenCode on its
shared service, sessions without hooks, and unsupported versions. A declaration
needs none of that machinery. It comes from the approved plan, so it works for
every agent and before the first edit.

- It must stay visible when observations exist, are missing, or disagree.
- Only an explicit target in a currently approved plan counts. A path mentioned
  as context stays a weak hint.
- It cannot show edits outside the plan. Those appear only as observations.

A conflict signal can combine both kinds: one task declares a file that another
has declared or edited. The declared side belongs to t1343 and does not exist
yet, so it was not measured here.

| Agent | Best observed level | Fallback |
| --- | --- | --- |
| Claude Code, Codex | Confirmed | Declared |
| OpenCode with `--standalone` | Probable: the framework keeps no OpenCode session records | Declared |
| OpenCode on its shared service, the normal launch | Not tested. A hook there has no process link to the agent's pane. | Declared |

This is what the probe observed. What the product supports is under
[Update: shipped support](#update-shipped-support-2026-12-27).

## Update: shipped support (2026-12-27)

`ait who-edits` now records Claude Code and Codex. The rest of this document
describes the probe and its versions, and is unchanged. Runs and methods are in
`edit_attribution_evaluation.md`.

| Agent and start | Status | Version checked | Best level | Measured time per edit |
| --- | --- | --- | --- | --- |
| Claude Code, interactive | Supported | 2.1.354 | Confirmed | About 160 ms added, live |
| Codex, started by the framework | Supported, after the user accepts the hook | 0.179.0 | Confirmed | 139 ms offline for one file. Live difference not measured |
| Codex on its shared app-server, for example a plain `codex` | Edits listed without a task. Offline test only | none | Edit without a task | Not measured |
| Codex from npm, where a Node process owns the pane | Untested. Probably listed without a task | none | Unknown | Not measured |
| Claude Code and Codex, headless | Untested with the shipped hook | none | Unknown | Not measured |
| OpenCode on its shared service, the normal start | Unsupported | 2.5.1, by inspection | Declared | None |
| OpenCode with `--standalone` | Unsupported. The framework does not start it this way | 2.5.1, in this probe | Declared | None |

## Results by rule

Correct / withheld / wrong, over all 123 live events, including the seven that
changed nothing or had no clear outcome.

| Agent, tool, mode | Session | Lock (local) | Both (local) | Lock, fetched | Both, fetched |
| --- | --- | --- | --- | --- | --- |
| Claude `Edit`, interactive | 7 / 0 / **3** | 8 / 1 / **1** | 7 / 2 / **1** | 9 / 1 / 0 | 7 / 3 / 0 |
| Claude `Edit`, headless | 13 / 9 / **8** | 21 / 7 / **2** | 13 / 15 / **2** | 23 / 7 / 0 | 13 / 17 / 0 |
| Claude `Write`, interactive | 3 / 0 / 0 | 3 / 0 / 0 | 3 / 0 / 0 | 3 / 0 / 0 | 3 / 0 / 0 |
| Codex `apply_patch`, interactive | 10 / 0 / **3** | 11 / 1 / **1** | 10 / 2 / **1** | 12 / 1 / 0 | 10 / 3 / 0 |
| Codex `apply_patch`, headless | 22 / 5 / **10** | 28 / 7 / **2** | 22 / 13 / **2** | 30 / 7 / 0 | 22 / 15 / 0 |
| OpenCode `patch`, headless `--standalone` | 0 / 27 / 0 | 22 / 4 / **1** | 0 / 27 / 0 | 23 / 4 / 0 | 0 / 27 / 0 |

Where each rule goes wrong:

| Case | Session | Lock (local) | Lock, fetched | Both, fetched |
| --- | --- | --- | --- | --- |
| Task switched in the same session | **old task** | correct | correct | withheld |
| Two tasks locked by one session | **old task** | withheld | withheld | withheld |
| Session record stale and local lock ref rewound (induced) | **old task** | **old task** | correct | withheld |
| Edit by a nested agent | **outer task**, in 6 of 9 trials | withheld | withheld | withheld |
| Outer agent's next edit after a nested one | withheld, or correct | correct | correct | withheld, or correct |
| Started by hand, claimed later | withheld | correct | correct | withheld |
| Conversation resumed under another task | withheld | correct | correct | withheld |
| Claude subagent (one trial) | correct | correct | correct | correct |
| Lookup runs after a later claim (replay) | correct | **later task** | **later task** | withheld |

The plan for this probe accepted a rule only with no wrong name in any live or
replayed case. "Both, fetched" is the one rule that meets it. "Lock, fetched" was
never wrong live and covers more cases, but fails the late-lookup replay. A
blocking hook should prevent late lookups, and in the switch trials the agent
waited for its hook each time.

A candidate also fails when one of its live success reports names files that no
operation expected, differs from its own call in files, tool or id, or belongs to
a call that failed. No live trial did. Call ids can be compared for Claude and OpenCode only, because
Codex uses different ids in its hook and its call list.

## Operation results

| Operation | Claude | Codex | OpenCode (`--standalone`) |
| --- | --- | --- | --- |
| Edit | supported | supported | supported |
| Create | supported (`Write`) | supported | supported |
| Overwrite | supported (`Write`) | untested | untested |
| Multi-file, shared and task worktree in one call | no native call | supported | supported |
| Delete, move | no native call | supported | supported |
| Failed call | no event, 1 trial | no event, 1 trial | event with `status: error`, 1 trial |
| Partial patch | no native call | nothing written, no event, 2 trials | nothing written, error event, 1 trial |
| Refused call | no event, 1 trial | no event, 2 trials | error event, 2 trials |
| Identical content written | reported as success | reported as success | reported as success |

No event claimed success for a failed or refused call, or named a wrong path.

- No-op edits look like edits. A consumer must compare content if an
  unchanged file must not count.
- Shell edits are invisible. In one Codex trial the model changed four files
  with inline Python instead of `apply_patch`, although told not to. No hook
  fires for those, so some edits will always be missing from the record.

## Destinations

Claude always gave an absolute `file_path`. Codex and OpenCode give paths only
in the patch header lines, usually absolute. One of 55 Codex paths was relative
to the event's `cwd`.

Resolve the real Git root from the destination itself, never from the agent's
directory. Shared root and task worktree were told apart in both directions,
through a symlink, and in one call covering both. The integration-worktree role
was checked only offline, against a scratch copy of the uncommitted
`aitask_integration.sh`. The offline test covers it once that script is in HEAD.

## Cost

| Measurement | p50 | p95 | n |
| --- | --- | --- | --- |
| Claude edit call, probe hook on / off | 84 / 17 ms | 91 / 19 ms | 9 / 3 |
| Codex patch call, probe hook on / off | 117 / 48 ms | 251 / 75 ms | 9 / 3 |
| Handler replay: no-op / local evidence / with fetch | 9 / 46 / 60 ms | 11 / 77 / 86 ms | 200 each |
| Finding the destination | 3 ms | 5 ms | 200 |
| One read of this repository's real lock branch | 377 ms | 425 ms | 10 |

The "on" calls are from interactive sessions and the "off" calls from headless
ones, so their difference does not isolate the cost of the hook. The shipped hook,
measured on and off in the same launch mode, adds about 160 ms per edit: see
`edit_attribution_evaluation.md`.

In all but the last row above, the "remote" is a local directory. A real fetch
adds about 0.4 s per network round trip to every edit, and the probe makes two.
Reading the branch tip first and fetching only when that commit is missing
locally would usually save the second one. That variant is not measured.

With the handler disabled, exiting 2 or hanging, every edit still landed and an
unrelated hook beside it still ran. A hanging handler delays each edit by its
full timeout, so keep that short.

## Not tested

| Case | Reason |
| --- | --- |
| Live Codex daemon, shared OpenCode service | Off limits for this probe. A replay from a process outside the pane withholds. |
| Real delayed callbacks | Replay only. |
| Two machines with different clocks | Simulated with commit dates and a substituted host name. |
| Local ref going stale through ordinary use | Only induced, and reproduced with a second clone offline. |
| Grading at lookup from the lock history, in a live session | Offline comparison only. |
| Every operation except edit and create, in interactive mode | Headless only. |
| OpenCode interactive | No turns spent: it cannot reach the confirmed level. |
| OpenCode `edit` and `write` tools | The model used `patch` in every trial. |
| `/clear`, compaction, parallel tool calls, background agents | Not in the plan's cases. |
| macOS | The probe reads `/proc`. Lock anchors there use another start-time source. |
| Larger models | Small models only. They may choose tools differently. |

These trials cannot rule out a rare wrong name. "Both, fetched" was
judged on 123 live events over all agents and modes, 13 of them in the proposed
Claude interactive mode. A fault in a few percent of edits could go unseen
overall, and a more frequent one could go unseen in that mode. The field trial in
`edit_attribution_evaluation.md` found none either, in a smaller sample.
