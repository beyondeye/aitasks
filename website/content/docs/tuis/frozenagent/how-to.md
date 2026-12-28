---
title: "How-To Guides"
linkTitle: "How-To"
weight: 20
description: "Reading, copying and reviving a frozen code agent"
maturity: [experimental]
depth: [intermediate]
---

## Read a frozen agent's summary

The pane a frozen agent left behind is already the viewer — you do not need to
launch anything. Move to that tmux window and the captured output is there, in
the place the agent's own output used to be.

1. Press **G** to jump to the bottom, where an agent's closing summary is.
2. If the colours look wrong or you want to copy plain text, press **r** to
   switch to the stripped view.
3. Press **m** to render the capture as Markdown when the agent's output was
   markdown to begin with — a plan, a report, a task list.

To find a frozen agent whose window you have lost, run `ait frozenagent` with no
arguments: it lists every frozen record on the machine, including ones from other
projects. Press **Enter** on a row to read it.

## Copy a spawned-task list out of a frozen transcript

This is the common case: the agent finished, spawned four follow-up tasks, and
you want their numbers.

1. Press **/**, type part of the line you are looking for (`Created task`, for
   example), and press **Enter**. Press **n** to walk through the hits.
2. With the cursor on the first line you want, hold **shift** and press **↓**
   until the range covers the block.
3. Press **y** (or **ctrl+c**). **Copy** appears in the footer once something
   is selected.

The text goes to your system clipboard, and inside tmux it also lands in a tmux
paste buffer that is forwarded to every attached client — so the copy works even
from a pane that is not currently visible. You can also drag with the mouse
instead of step 2, then press **y** or **ctrl+c**.

## Bring an agent back

There are three ways to bring a frozen agent back. Re-picking the task usually
costs less than restoring it:

- **R — restore** relaunches the agent with its recorded session. Use it when the
  agent's context is the thing you want back: a long investigation, a
  half-finished conversation.
- **P — re-pick** starts the task over with a fresh agent. Use it when the task
  file already says everything that matters. It is usually cheaper than replaying
  a long transcript.
- **C — re-pick with context** starts the task over too, and gives the fresh
  agent a short summary of the frozen session. Use it when the frozen agent knew
  things it never wrote down; see
  [Re-pick with its earlier context](#re-pick-with-its-earlier-context).

Each route needs one thing the other does not, and the record may carry only one
of them:

- **Re-pick needs a task id.** Without one the viewer refuses and points you the
  other way: `This record has no task id — restore instead`.
- **Restore needs a recorded session id, and the CLI it belongs to.** When the
  agent's session was never captured there is nothing to resume. When nothing
  could tell which CLI ran it, or the restore would launch a different CLI, it
  cannot be resumed either. The viewer checks this before it starts anything,
  leaves the record untouched, and says why, for example
  `cannot restore: no session was recorded for this agent — re-pick it instead (P)`.
  Re-pick is the way back here, and is the reason it exists.

Neither asks for confirmation, because neither can leave you with nothing: a failed
attempt keeps the capture. Watch the header:
it reads `dispatching…` while the attempt is in flight, then settles.

**A successful, verified restore or re-pick does delete the capture.** Once the
resumed agent identifies itself, the transcript has served its purpose and the
record drops it — that is the `restored` outcome. If you want to keep any of the
captured output, copy it out with **y** *before* pressing **R**, **P** or **C**.

`restored, unverified — capture kept` is a **success**. It means the new agent is
running but nothing positively confirmed it resumed the same session, so the
capture is deliberately kept rather than deleted. You lose nothing; you simply
still have the transcript. Agents whose CLI does not report a session on startup
reach this outcome every time.

If the attempt fails, the capture is intact and a new viewer takes the pane
again. Its header reads `last restore failed: <reason> — capture kept`.

**Your scratchpad stays where it was.** A
[scratchpad]({{< relref "/docs/tuis/scratchpad" >}}) opened beside the agent
stays open beside the viewer while the agent is frozen, and is still beside it
after a restore that reuses the pane. Its notes belong to the task, so wherever
the agent comes back, pressing **o** in its minimonitor opens the same notes.
[Closing the viewer](#close-a-viewer-and-open-it-again) closes its scratchpad.
A task's saved notes stay, and **o** beside the reopened viewer opens them
again. A pad opened for an agent with no task is unsaved, so what was typed in
it is lost; see the scratchpad
[storage]({{< relref "/docs/tuis/scratchpad/reference" >}}#storage).

**Where the agent comes back.** While the stand-in viewer is still in its pane,
a restore reuses that pane. When the pane is gone — its window was closed, or
tmux itself restarted — the agent comes back in a new window of the project's
tmux session, under its recorded window name. If the project has no tmux session
at all (after a tmux restart, before you have run `ait ide`), the restore
creates it the way `ait ide` would: named by `tmux.default_session`, with a
`monitor` window beside the agent. Running `ait ide` in the project afterwards
attaches to it. If tmux cannot be queried to tell whether the old pane is still
there, the restore does not guess: it stops before touching the record, and the
viewer reports `restore did not start — run 'ait frozenagent' or reconcile`.

A restore never borrows a session it did not create. If another project already
holds the configured session name, the restore leaves that session alone and
fails with
`restore failed: respawn:no_session_for_root:<root>|bootstrap:session_name_taken:<name> — capture kept`.
Give the two projects different `tmux.default_session` values, then restore
again.

### Re-pick with its earlier context

Use **C** when a plain re-pick would lose something the frozen agent knew but
never wrote down: it was planning and you had already answered its questions,
or it was partway through the work and had made decisions that are not in the
plan yet.

1. Select the record (or open its viewer) and press **C**. The header reads
   `checking context support…` while the viewer checks that this re-pick can
   take a summary.
2. If it cannot, the viewer says why and starts nothing. What to do next
   depends on the message:
   - `Re-pick with context is not available:` followed by "this record would
     relaunch as …", "the agent the re-pick would launch is unknown" or "this
     project has no consumer" is about the summary alone, and a plain re-pick
     still works. For example,
     `Re-pick with context is not available: this record would relaunch as opencode — use P`.
     If the message names a key, press it: **P**, or the key you bound to
     re-pick instead.
   - `Re-pick with context is not available: preflight:<error>` means the
     check itself failed while working out what the re-pick would launch. A
     plain re-pick works that out the same way, so it may fail too.
   - `This record has no task id — restore instead` and
     `cannot re-pick: the agent command could not be resolved` stop a plain
     re-pick as well. Restore with **R** for the first. After the second, no
     re-pick of either kind can start for this record.

   Only a re-pick that launches Claude Code or Codex, into a project that has
   the part of the framework that reads the summary, can take a summary.
3. Otherwise the re-pick runs like **P**, and the header settles on the usual
   result. The viewer never tells you whether the summary was read.
4. Look at the new agent's own output. It says
   `Prior session: digest read — …` when it read the summary, or
   `Prior session: context was requested but could not be read (<reason>) — continuing as a plain re-pick`
   when a summary was prepared but it could not open it. No `Prior session:`
   line means nothing confirmed that a summary was read. For example, preparing
   it failed or took too long, so the re-pick ran without one, or the agent
   went straight to archiving the task.

The agent treats the summary as untrusted evidence. It asks again about
anything that decides the approach, showing your earlier answer as "Previously
answered", and checks the code before it counts any step as done. When the
frozen agent had not yet claimed the task, on a manual-verification checklist,
and in a run that cannot ask you questions, it only reports the summary and
does not use it. Why and when to choose **C** over **P** is in
[Re-pick with the earlier session's context]({{< relref "/docs/workflows/freeze-and-restore-agents" >}}#re-pick-with-the-earlier-sessions-context).

## Close a viewer and open it again

Close a viewer you are done reading for now, to free its window. The frozen
agent stays: its record and its capture are kept.

1. In the viewer, press **q**. It closes without asking. The frozen record
   and its capture are kept, but its bound shadow and scratchpad close with
   it. A task's scratchpad keeps its saved notes; a pad opened for an agent
   with no task is unsaved, so copy anything you typed there before you press
   **q**. The minimonitor beside the viewer closes too, unless a pane other
   than shadows, scratchpads, monitors and minimonitors is left in the window;
   the exact rule is in
   [What Close removes]({{< relref "/docs/tuis/monitor/reference" >}}#what-close-removes).
   **ctrl+q** does the same.
2. To read it again, press **F** in `ait monitor` or `ait minimonitor`, mark
   the agent, and press **o**. The viewer opens in a new window. **c** in the
   same dialog closes several viewers at once; see
   [How to Close and Reopen Frozen Viewers]({{< relref "/docs/tuis/monitor/how-to" >}}#how-to-close-and-reopen-frozen-viewers).

**q** closes only the viewer that runs in the frozen agent's own pane. In the
list (`ait frozenagent` with no arguments), in a record opened from it, and in
a viewer the record no longer tracks, **q** quits as usual. **ctrl+c** never
quits: it copies.

If **q** cannot confirm that this pane is the frozen agent's viewer, or a
restore is in progress, the viewer stays open and its header says why. Every
message is listed in
[Closing a viewer]({{< relref "/docs/tuis/frozenagent/reference" >}}#closing-a-viewer).

**A viewer whose process died.** If the viewer itself crashes or is killed,
its pane stays in the window, and **F** lists it as `exited`. **o** there
restarts it in the same pane. Otherwise the
[background maintenance]({{< relref "/docs/tuis/monitor/reference" >}}#background-maintenance)
of an open `ait monitor` or `ait minimonitor` restarts it, within about 10
minutes. `ait ide` does not restart it, because
its window is still there; it brings back only `closed` and `stranded` viewers
(see [A viewer's lifecycle]({{< relref "/docs/workflows/freeze-and-restore-agents" >}}#a-viewers-lifecycle)).

## Drop a frozen record

Closing a viewer keeps the record; dropping deletes it. Press **k**, then confirm at
`Drop the frozen record and its capture? This cannot be undone.`

Read the lines below the question before you confirm. **Drop** says whether the
drop is allowed, and **Processing** says whether the work on this agent is
finished or what it still needs
([Drop confirmation]({{< relref "/docs/tuis/frozenagent/reference" >}}#drop-confirmation)).
When something is open, cancel and take the agent through the
[Frozen tab]({{< relref "/docs/tuis/sitrep/how-to" >}}#how-to-process-a-frozen-agent-end-to-end)
of the sitrep TUI.

Dropping deletes the retained capture along with the record, and closes the
stand-in pane — and any scratchpad bound to it, whose task notes stay on disk
until the task is archived. Other panes in the window stay; a minimonitor left
alone there closes itself. It is the only action that discards the record *and* its
transcript while leaving you nothing running.

It is not, however, the only way the capture goes away: a **verified** restore or
re-pick deletes it too, once the resumed agent has identified itself. The capture
survives only a failed restore or a liveness-only one. So if the transcript is
what you want to keep, copy it out with **y** first — choosing **R**, **P** or
**C** is not a way to preserve it.

What the capture retains is the **tail** of the pane's scrollback, not
necessarily everything the agent ever printed: a freeze reaches back
`frozen.capture_max_lines` lines (50000 by default), so a longer-running pane can
have earlier output already out of reach before it is frozen.
