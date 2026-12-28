---
title: "Freeze and Restore Agents"
linkTitle: "Freeze and Restore Agents"
weight: 43
description: "Freeze finished agents to free their processes while keeping their output readable in place, then bring them back by restore or re-pick"
depth: [intermediate]
---

Freezing ends a code agent that has finished its task and keeps its output
readable in the same pane, so the agent stops using memory and a share of the
machine. You can bring it back later by restoring its session or by re-picking
its task.

## When to freeze

An agent can be live, parked or frozen:

| | Live | Parked | Frozen |
|---|---|---|---|
| **Process** | running | running | ended |
| **Output** | live in its pane | live in its pane | captured and replayed by the viewer |
| **Costs you** | memory, context, a share of the machine | the same; parking does not touch the process | the agent process and its context are released; the viewer holds the pane, and the capture uses some disk |
| **In the monitors** | a normal card | hidden by `P` in the monitor, or the [`active` filter]({{< relref "/docs/tuis/minimonitor/how-to" >}}#how-to-filter-the-list) in the minimonitor | hidden by `P` in the monitor, or the `active` filter in the minimonitor |
| **How you come back** | it is already there | press `Space` once | restore the session, or re-pick the task |

Park an agent you are still waiting on, and freeze one that has delivered.
Parking is one of the agent's
[marks]({{< relref "/docs/tuis/monitor/reference" >}}#pane-interaction):
**Space** cycles the mark from unmarked to prioritized to parked and back to
unmarked.
Freezing keeps an agent's mark, and **Space** still cycles it, but it never
brings a frozen agent back. The mark and filter keys, and the counters for
parked and frozen agents, are in
the [monitor reference]({{< relref "/docs/tuis/monitor/reference" >}}).

## Freeze an agent and bring it back

1. Freeze an agent that has finished. Press **f** in
   [`ait monitor`]({{< relref "/docs/tuis/monitor" >}}) on the focused card, or
   in [`ait minimonitor`]({{< relref "/docs/tuis/minimonitor" >}}) on the
   followed agent, and confirm at `Freeze this agent?`. The
   [frozen-agent viewer]({{< relref "/docs/tuis/frozenagent" >}}) takes over the
   same pane in the same window and keeps the window's name, so your layout does
   not change.
2. Read the output when you get to it. The pane is already the viewer.
   Press **G** for the closing summary, and copy a selection with **y** or
   **ctrl+c**. The copy reaches your system clipboard even from a pane you
   cannot see. The keys for search, plain text, Markdown and selecting lines
   are listed in the
   [viewer's keybindings]({{< relref "/docs/tuis/frozenagent/reference" >}}#keybindings). The
   [how-to]({{< relref "/docs/tuis/frozenagent/how-to" >}}#copy-a-spawned-task-list-out-of-a-frozen-transcript)
   shows how to copy a spawned-task list out of a transcript.
3. Copy what you want to keep before you bring the agent back. A restore or
   re-pick that the resumed agent confirms deletes the capture.
4. Choose how to bring it back. Re-picking the task usually costs less than
   restoring it:
   - **R** (restore) relaunches the agent with its recorded session. Use it when
     you want the agent's context back: a long investigation, a half-finished
     conversation. It needs a recorded session id and the CLI that ran it. An
     OpenCode agent cannot resume a session, so it can only be re-picked; which
     other agents qualify is in
     [Which CLI owns the session]({{< relref "/docs/development/framework-session" >}}#which-cli-owns-the-session).
   - **P** (re-pick) starts the task over with a fresh agent, which reads the
     task file instead of replaying a long transcript. It costs fewer tokens and
     less time, and when the task file already says everything that matters it
     loses nothing. It needs a task id on the record.
   - **C** (re-pick with context) is a re-pick whose new agent also gets a
     short summary of the frozen session. The summary can leave things out,
     and a re-pick the new agent confirms still deletes the capture, so copy
     first (step 3). See
     [Re-pick with the earlier session's context](#re-pick-with-the-earlier-sessions-context)
     for when it is worth it.
5. Press the key in the viewer. **R**, **P** and **C** belong to the viewer. From
   `ait monitor`, press **s** to switch to the frozen agent's window; from
   `ait minimonitor`, press **Tab** to move to the pane beside it. The monitors'
   own keys keep their usual meaning on a frozen agent.
6. Drop the agent when you are done with it. **k** deletes the record and its
   capture and closes the viewer's pane. It confirms first, because it is the one
   action that leaves you with neither the agent nor its output. The dialog says
   whether the drop is allowed, and separately whether the work on the agent is
   finished and what is still open
   ([Drop confirmation]({{< relref "/docs/tuis/frozenagent/reference" >}}#drop-confirmation)).

   To tell whether an agent may be dropped, look at its row in `ait monitor`
   or `ait minimonitor`. In place of the word `frozen`, the row shows what
   [sitrep]({{< relref "/docs/workflows/sitrep" >}}) has kept of the agent's
   output. The cyan `F` beside the mark still says the agent is frozen:
   - `unharvested`: its output is not in the sitrep list yet. A drop first
     saves the output into the list, and keeps the agent if that fails.
   - `drop ok`: the harvest covers the agent's current output, or there is no
     saved text to lose, because the output is empty or its file is gone. A drop
     deletes the capture itself; the items already saved from it, and what you
     need to act on them, stay in the sitrep list. A word after it says where
     the follow-ups linked to this agent stand: `triage` (a wrap-up from this
     agent is still to triage; see step 4 of
     [Keeping the list]({{< relref "/docs/workflows/sitrep" >}}#keeping-the-list)),
     `triaged` (every wrap-up linked to this agent has been triaged; other
     agents' wrap-ups may still be open), `closed` (dismissed or otherwise
     closed), `review` (output the harvest could not read is waiting for a
     review; see
     [Output the harvest could not read]({{< relref "/docs/workflows/sitrep" >}}#output-the-harvest-could-not-read)),
     or `?` (not known yet; the monitors fill it in within about 10 minutes).
     The word never holds back a drop: an open triage or review item stays in
     the sitrep list after the agent is dropped, and you act on it there.
   - `sitrep ?`: the state could not be read, so it says nothing about a drop.

   Until the state has been read, the row shows `frozen`. The badge is only a
   hint: a drop always checks again for itself.

   `drop ok` does not say that anyone has read the output, or that its text is
   kept somewhere else. An agent frozen in the middle of its work may have had
   little of it saved. The **Frozen** tab of the sitrep TUI shows what each agent
   still needs and takes you through it one step at a time, from the review to
   the drop; see
   [How to Process a Frozen Agent End to End]({{< relref "/docs/tuis/sitrep/how-to" >}}#how-to-process-a-frozen-agent-end-to-end).

The restored or re-picked agent runs in the viewer's pane.

## A viewer's lifecycle

A frozen agent and its viewer are separate. The frozen agent is a record with
its kept capture, and it stays until you drop it or a confirmed restore
consumes it. The viewer is just the window that shows it, and you can close it
and open it again as often as you like.
[**F**]({{< relref "/docs/tuis/monitor/reference" >}}#frozen-viewers-dialog-f)
in `ait monitor` or `ait minimonitor` lists every frozen agent with the state of
its viewer, and opens or closes the viewers you mark.

| Event | The viewer | Its minimonitor | The frozen agent |
|---|---|---|---|
| Open a closed viewer: **F** then **o**, or `ait ide` | a new window, in the current tmux session for the current project's agents, otherwise in the agent's project's own session | started the way any agent window gets one, so with `auto_spawn: false` there is none | kept |
| Open a stranded viewer, left by an earlier open that did not finish: **F** then **o**, or `ait ide` | adopted; moved into the current session for the current project's agents, otherwise left where it is | started the same way, when its window has none | kept |
| Close: **F** then **c** | closed, with its bound shadow and scratchpad | closes too, unless a pane other than shadows, scratchpads, monitors and minimonitors is left in the window | kept |
| **q** in the viewer | closed, as with **F** then **c** | as with **F** then **c** | kept |
| The viewer's process dies | its pane stays in the window, and **F** shows it `exited` | stays | kept. **F** then **o** restarts the viewer in the same pane; otherwise the [background maintenance]({{< relref "/docs/tuis/monitor/reference" >}}#background-maintenance) of an open monitor or minimonitor does. `ait ide` leaves it alone |
| Drop: **k** | its pane is killed, with its bound shadow and scratchpad; the window's other panes stay | closes itself once alone | deleted with its capture |

**F** and `ait ide` place viewers by the same rule and differ only on an
`exited` viewer, which `ait ide` leaves alone because its window is still there.
Wherever a scratchpad closes here, a task's saved notes stay, while a pad
opened for an agent with no task is unsaved and loses what was typed in it (see
the scratchpad [storage]({{< relref "/docs/tuis/scratchpad/reference" >}}#storage)).
The exact rule for which minimonitor a close removes is in
[What Close removes]({{< relref "/docs/tuis/monitor/reference" >}}#what-close-removes),
and a minimonitor left behind closes as
[Closing when it is alone]({{< relref "/docs/tuis/minimonitor/reference" >}}#closing-when-it-is-alone)
describes. The viewer's own keys for closing are in
[Close a viewer and open it again]({{< relref "/docs/tuis/frozenagent/how-to" >}}#close-a-viewer-and-open-it-again).

## Re-pick with the earlier session's context

A plain re-pick (**P**) already gets back most of what a task needs. The new
agent reads the task file and any saved plan, the workflow resumes from the
progress it recorded, and the code changes are in git. What it loses is
whatever the frozen agent knew but never wrote down: what it found while
exploring, the answers you gave to its questions, a draft plan it had not saved
yet, and decisions it made partway through the work.

**C** re-picks the task and hands the new agent a short summary of the frozen
session, so some of that knowledge can carry forward. It is no guarantee: the
summary is short and can leave out a particular answer or decision, and when it
cannot be prepared the re-pick runs without it. Either way, a re-pick the new
agent confirms deletes the capture, as with **P**. Copy anything you cannot
afford to lose with **y** before you press **C**.

Two situations where it pays off:

- The agent was frozen while planning, after you had already answered its
  questions about the approach.
- The agent was frozen partway through implementing, after deciding things that
  are not in the plan yet.

Most of the time **P** is enough, and it stays the default.

The summary is built from the end of the frozen agent's captured output and,
for a Claude Code or Codex agent, from its session log. The new agent treats it
as untrusted evidence about an earlier session, not as instructions:

- It asks again anything that decides the approach or the scope, including
  questions you already answered. Your earlier answer is shown next to the
  matching option as "Previously answered", and is never chosen for you.
- It checks the code before treating any step as done, whatever the summary
  says. When it resumes a task that is already being implemented, it shows you
  a table before it changes any code: each plan step, what it found in the
  code, and whether that step counts as done. A step that exists only as
  uncommitted changes counts as done after the agent has checked it again in
  the new session.
- It does not copy the summary's text into plans, task files, notes or commit
  messages.

Some runs only report the summary and do not use it: when the frozen agent had
not yet claimed the task, when the task is a manual-verification checklist, and
in a run that cannot ask you questions.

How you know the summary was read:

- The viewer shows its usual result (`restored`, `restored, unverified — capture
  kept` and so on). It never says anything about the summary.
- The new agent says so in its own output: `Prior session: digest read — …`,
  followed by where the summary came from, when it was built and its size.
- `Prior session: context was requested but could not be read (<reason>) —
  continuing as a plain re-pick` means a summary was prepared, but the agent
  could not open it, for example because it had expired.
- No `Prior session:` line at all means nothing confirmed that a summary was
  read. For example, preparing it failed or took too long, so the re-pick ran
  without one, or the agent went straight to archiving the task or worked on a
  different task.

## Before shutting down

1. Press **Z** in `ait monitor` or `ait minimonitor`. It freezes every agent on
   the machine, in every project, parked agents included. The confirmation names
   the real count, so the number is often larger than what you see on screen.
2. Shut down or reboot.
3. When the machine is back up, run `ait ide` in any project. Before it attaches,
   it lists the frozen agents whose viewer is gone, for every project, and asks
   once per project what to do:
   - **V** (the default): bring the viewers back. The agents stay frozen.
   - **R**: bring the viewers back, then restore every agent that can resume.
   - **P**: bring the viewers back, then re-pick every agent that has a task.
   - **S**: change nothing. The agents stay listed in `ait frozenagent`.

   All the questions come first; then everything runs.

This project's agents land in the session `ait ide` opens. Another project's
agents land in that project's own tmux session, and `ait ide` names those
sessions when it is done. Which projects it acts on, and the
`--no-frozen-check` option that turns the check off, are in
[The `ait ide` frozen-agent check]({{< relref "/docs/tuis/frozenagent/reference" >}}#the-ait-ide-frozen-agent-check).

To bring agents back one at a time instead, run `ait frozenagent`. It lists every
frozen record across all projects, and **R**, **P** and **C** act on the
highlighted row.

## What "unverified" means

A restore succeeds in one of two ways. It is verified when the resumed agent
confirms it is the same session, and the capture is then deleted. It is
unverified when the agent is running but nothing confirmed it resumed the same
session, so the capture is kept instead of deleted. You see it when the
[session hook]({{< relref "/docs/commands/setup-install" >}}#session-hooks) was
declined at `ait setup`, when the agent's CLI reports no session at startup, or
for a Codex agent whose session cannot be read from its process. Raising
[`frozen.restore_ack_grace`]({{< relref "/docs/tuis/frozenagent/reference" >}}#configuration)
helps only an agent that confirms itself slowly. Every message the viewer shows
is listed in [States shown]({{< relref "/docs/tuis/frozenagent/reference" >}}#states-shown),
and how a restore is confirmed is in
[Restore verification]({{< relref "/docs/development/framework-session" >}}#restore-verification).

## When something goes wrong

The viewer's messages for these cases are listed in
[States shown]({{< relref "/docs/tuis/frozenagent/reference" >}}#states-shown).

- A failed restore keeps the capture, and a new viewer takes the pane again.
  Its header gives the reason.
- A record that cannot be resumed has no session id, an agent that cannot
  resume, or a CLI that is unknown or is not the one the restore would launch.
  The viewer says so and starts nothing. You can still re-pick the task with
  **P**.
- A re-pick with context that cannot be supported is refused before anything
  starts, with `Re-pick with context is not available: <why> — use P`. The
  record and its capture are unchanged. When `<why>` names the agent the
  re-pick would launch or a project with no consumer, a plain re-pick still
  works: press the key the message names, if it shows one (it names your own
  key if you rebound re-pick). When `<why>` is `preflight:<error>`, the check
  itself failed while working out the launch, and a plain re-pick may fail the
  same way. Which
  re-picks are supported is under [Limits](#limits).
- `Prior session: context was requested but could not be read` in the new
  agent's output means the summary was prepared but the agent could not open
  it. The agent carries on as a plain re-pick, so nothing needs fixing; answer
  its questions as you would after **P**.
- A refusal that names another window means an earlier restore's agent is
  still running there. Close that window first, then try again.
- A viewer listed as `exited` in **F** has a dead process in a pane that is
  still there. Mark it and press **o** to restart it in place. `ait ide` does
  not restart it.
- A session name held by another project stops a restore that would have to
  create that session. Give the two projects different `tmux.default_session`
  values; see
  [Bring an agent back]({{< relref "/docs/tuis/frozenagent/how-to" >}}#bring-an-agent-back).
- A restore that did not start, for example because tmux could not be queried
  to find where the agent should land, left the record unchanged, so you can
  try again.
- A record that stays stuck, such as a restore still in progress when the
  viewer stops watching it, a viewer whose pane died, or an agent that came
  back but still shows as frozen, is settled by a reconcile pass. An open `ait monitor` or
  `ait minimonitor` runs one regularly. To run it yourself:

  ```bash
  ./.aitask-scripts/aitask_frozen.sh reconcile
  ```

  The script's other commands are in
  [The freeze engine]({{< relref "/docs/development/framework-session" >}}#the-freeze-engine).

## Limits

- Frozen records do not expire. A record lives until you drop it or a
  confirmed restore consumes it. A record whose capture file has gone missing is
  removed, because there is nothing left to read or restore. `ait frozenagent`
  with no arguments lists every record on the machine, which is also how you
  find what still takes up disk space.
- The capture is the tail of the scrollback. `frozen.capture_max_lines`
  (50000 by default) sets how far back a freeze reaches. The capture of a pane
  with more history than that leaves out its earliest output.
- Re-pick with context works only when the re-pick will launch Claude Code or
  Codex, into a project whose framework includes the part that reads the
  summary. The check is on the agent the re-pick will start: for a record that
  names no agent, that is the project's default agent for picking tasks,
  whatever agent was frozen.
  Anything else is refused with the reason, and **P** still works then. A
  record with no task id, or one whose launch command cannot be resolved, cannot
  be re-picked with or without context: follow what the viewer's message says
  instead. `ait ide`
  and a re-pick of every frozen agent at once offer only the plain re-pick.
- The summary is a private file readable only by your user, kept outside any
  git repository, and it is not redacted: it can quote anything the frozen session
  showed. The new agent can read it for 7 days. The agent tries to delete it
  when its run ends, but that attempt can leave it behind, for example once it
  has expired. Whatever is left is deleted by the cleanup that runs after a
  later restore or drop, but only when that cleanup succeeds and looks in the
  same place the summary was written: a summary written while
  `AITASKS_REPICK_CONTEXT_DIR` pointed elsewhere stays until a cleanup is run
  against that location. So the file can stay on disk longer than 7 days. Where it
  lives and every way it is removed are in
  [Re-pick with context handoff]({{< relref "/docs/development/framework-session" >}}#re-pick-with-context-handoff).

## See also

- [Frozen Agent]({{< relref "/docs/tuis/frozenagent" >}}): the viewer TUI, its
  keys and its messages.
- [Framework session]({{< relref "/docs/concepts/framework-session" >}}): the
  record behind all of this. What identifies an agent, what the states mean and
  where the store lives are in
  [Framework Session Store]({{< relref "/docs/development/framework-session" >}}).
- [Session hooks]({{< relref "/docs/commands/setup-install" >}}#session-hooks):
  what `ait setup` installs to make a confirmed restore possible.
- [Crash Recovery]({{< relref "/docs/workflows/crash-recovery" >}}): what to do
  when an agent died instead of being frozen.
