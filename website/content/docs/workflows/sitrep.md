---
title: "Sitrep"
linkTitle: "Sitrep"
weight: 84
description: "Keep one persisted todo list per repository, so finished agent windows can be closed without losing what they said was left to do"
depth: [intermediate]
---

Sitrep keeps one todo list per repository, filled from finished agents' wrap-ups, so you can close their windows without losing what they said was left to do: the follow-up tasks they created, "push main when CI is green", the next wave of a trail. The sitrep agent keeps the list current, turns closing notes into action and watch items, and answers your questions from the sources the items point at.

The sitrep agent is advisory. It never picks a task, pushes, commits or edits code, it changes only its own list, and it never types into another pane. The one exception is a priority you confirm when the agent asks [how much a follow-up task matters]({{< relref "/docs/skills/aitask-sitrep" >}}#deciding-priorities): it saves that in the task and commits it. The [sitrep TUI]({{< relref "/docs/tuis/sitrep" >}}) types into the sitrep agent only when you press one of its request keys, and launches `/aitask-pick` for an item's task only when you press `p`.

## Keeping the list

1. Open sitrep. From inside tmux, run:

   ```bash
   ait sitrep
   ```

   The first time, this opens a window named `agent-sitrep` in your current tmux session, with three panes: the sitrep agent at the top left, which you talk to; the [sitrep TUI]({{< relref "/docs/tuis/sitrep" >}}) below it, which shows the list and does the routine work on it; and a [minimonitor]({{< relref "/docs/tuis/minimonitor" >}}) column on the right. Running `ait sitrep` again from any window, or from a linked task worktree of the same repository, takes you to that same window: there is one sitrep per repository. If the agent or the TUI is missing from the window, `ait sitrep` adds it back. When the agent exits, the TUI and the minimonitor stay; press `A` in the TUI, or run `ait sitrep`, to start a new agent.

   From the TUIs, press `S`: in [`ait monitor`]({{< relref "/docs/tuis/monitor" >}}) it opens the sitrep window of the focused agent's repository, in a minimonitor that of the agent it follows, and in the TUI switcher (`j`) that of the selected session, which the switcher's **Sitrep** row also opens. Outside tmux, `ait sitrep` refuses; `ait codeagent invoke sitrep` starts the agent in the current terminal instead, without its own window or the one-per-repository check.

   The sitrep agent runs on any supported code agent. Its code agent and model are the `sitrep` operation in [`ait codeagent`]({{< relref "/docs/commands/codeagent" >}}) and the Settings TUI.
2. Let it start. The sitrep TUI reads every finished agent's wrap-up that the list does not hold yet and adds what it finds to the list; this is the **harvest**. A harvest also runs when an agent is frozen or finishes a task workflow. The TUI then looks for agents that died mid-task (see [Crashed agents](#crashed-agents)) and re-checks every item it can verify: whether a task is still open, picked, archived or folded, whether a commit has reached the remote, and how far a trail has progressed. The sitrep agent greets you with the number of items in Pick now, Next and Waiting, the wrap-ups waiting for triage, its shortcodes, and the one thing it recommends doing next. To see what to do next, type `>n` to the agent, or press `n` in the TUI: it lists the sitrep codes to run now, in order, each with its reason, and when nothing is left to tidy it goes on to say what to pick next. You type shortcodes such as `>t`, `>q` and `>tr` to the agent, and the TUI's request keys type the same codes for you, for the selected item; every shortcode is listed under [Capabilities]({{< relref "/docs/skills/aitask-sitrep" >}}#capabilities). Press `r` in the TUI to harvest and re-check again at any time.
3. Read the list. The TUI groups the items as Now (the agent's Pick now), Next and Waiting, with one "What to do" line each. `d` also shows the done and dismissed items, and `Enter` opens an item's details and the sources it points at. An item is a task, an action, a question or a watch. For tasks, pushes and trails, the list shows the live state as the last re-check found it, and how long ago that was. A crashed-agent item instead shows how long ago its evidence last changed: a re-check that finds nothing new leaves that time as it was. An item whose state could not be verified, such as a task in a linked project that is not registered, is shown as unknown and never treated as done. The list never copies a task's content; ask for details and sitrep reads the task, plan or retained output the item points at. See [How to Read the List]({{< relref "/docs/tuis/sitrep/how-to" >}}#how-to-read-the-list).
4. Triage the wrap-ups. Every finished agent run arrives as a "Triage wrap-up of t42 …" item. Press `t` on it in the TUI to triage that one run, or type `>t` to the agent to triage every open wrap-up at once. The agent reads each run's closing message and proposes the items worth tracking:
   - **actions**: push a branch, deploy, tell someone, run something by hand. A push with a known commit is tracked against the remote and closes itself once the commit lands.
   - **watches**: CI, an external event, or an [implementation trail]({{< relref "/docs/workflows/implementation-trails" >}}) the run pointed at. A trail watch reports the trail's next wave and whether the trail is stale.

   It shows all proposals in one list and asks once before writing anything. A trail that several wrap-ups point at gets one watch, linked to all of them. Follow-up tasks a run created are already in the list as task items, so they are not proposed again. When the run finished a child task whose parent still has children left, the list also holds one item for the parent that recommends which child to pick next: the finishing agent's own suggestion when it gave one that can be picked, otherwise the lowest-numbered child that is Ready and has all its dependencies done. The item shows where its recommendation came from and when it was checked, and it keeps the first recommendation as history. To check it again, type `>ns t<parent>` to the agent, or ask in words, for example "refresh next sibling for t123". The agent re-reads the children and their blockers and updates the same item. An "Analyze unparsed agent output …" item is triaged the same way; see [Output the harvest could not read](#output-the-harvest-could-not-read).
5. Ask. Press `a` on an item to ask about it, or ask the agent in your own words: "is main pushed?", "what did the t2175 runs leave open?", "what is this trail waiting for?". Sitrep answers from the sources the items point at: task and plan files, the agents' retained closing output, commits and trails. When an answer relies on an item that was last checked more than an hour ago, it says so and suggests `r`; for a crashed-agent item it gives the age of the evidence instead. Every question and answer is kept in a dated log next to the list, which `l` opens in the TUI.

   For a stale trail, sitrep offers to refresh it with [`/aitask-trail`]({{< relref "/docs/skills/aitask-trail" >}}); on your yes, that skill asks again before it writes a new version. For what to pick next, it follows your ranked [work directions](#work-directions-and-implementation-trails) first, and then relates the Pick now items to the ranking of [`/aitask-backlog-roadmap`]({{< relref "/docs/skills/aitask-backlog-roadmap" >}}). The sitrep agent never ranks or picks a task itself; it names the `/aitask-pick` command for you to run in another agent window, and pressing `p` on the item in the TUI opens a dialog that launches it for you.
6. Dismiss what you will not do. Press `x` on an item in the TUI and give a reason. Only you dismiss: the agent may suggest it, and when you ask it to dismiss, it names the key. A dismissed item stays dismissed; later harvests and re-checks never bring it back. The one exception is a crashed-agent item: if the task is claimed again and that new claim is abandoned too, the item comes back for the new attempt.
7. Close finished agents with `h`. In [`ait monitor`]({{< relref "/docs/tuis/monitor" >}}) or a minimonitor, press `h` on a finished agent. Its output is harvested into the list first: the whole screen of a live agent, or the kept capture of a [frozen]({{< relref "/docs/workflows/freeze-and-restore-agents" >}}) one. A dialog then shows each new or already-known item, any warnings about a wrap-up that looked incomplete, and the outcome. Closing is offered when the output was read, when part of it could not be read reliably and the whole output was kept for a sitrep review (see [Output the harvest could not read](#output-the-harvest-could-not-read)), and when it held nothing new. When the output could not be captured or harvested, the dialog says why, the agent and its output are kept, and no close is offered.

   Where closing is offered, the dialog offers **Close agent** for a live agent, **Drop** for a frozen one (which also deletes its kept capture), and **Keep**. **Close agent** closes only the agent's own pane and its [shadow]({{< relref "/docs/workflows/shadow-agent" >}}) and [scratchpad]({{< relref "/docs/tuis/scratchpad" >}}) panes; other panes in the window stay, and a minimonitor companion closes itself once it is alone in the window. If the agent was frozen, restored or restarted while the dialog was open, nothing is closed and you are asked to press `h` again. On a live sitrep window, `h` harvests nothing and only offers to close it.

   To read a frozen agent's whole output before you drop it, see [Review a frozen agent before dropping it](#review-a-frozen-agent-before-dropping-it).

   For a frozen agent, the dialog also shows two facts. **Drop** says whether the drop is allowed. It is `eligible` once the harvest covers the agent's output, or when there is no saved text to lose. **Processing** says whether the work on the agent is `finished`: its output harvested and reviewed, its linked items triaged, no decision from its session still open, and nothing left that could not be checked. An agent can be eligible and still not finished, and the line then names what it needs. `unknown` means that something could not be checked, and it comes with the reason. The [Frozen tab]({{< relref "/docs/tuis/sitrep/how-to" >}}#how-to-process-a-frozen-agent-end-to-end) of the sitrep TUI shows the same two facts for every frozen agent.

   The agent's row in the monitors shows a short badge. Until the state has been read, the row says `frozen`. After that it shows, in place of `frozen`, `unharvested` or `drop ok`, sometimes followed by `triage`, `triaged`, `closed`, `review` or `?`. If the state could not be read, it shows `sitrep ?`, which says nothing about whether you can drop it. The words are explained in [Freeze and restore agents]({{< relref "/docs/workflows/freeze-and-restore-agents" >}}). Nothing has to be marked by hand: the state comes from what the harvest saved and from the list itself.

While `ait monitor` or a minimonitor is open, every frozen agent's capture that no list holds is also harvested in the background, about every 10 minutes, so those agents can be dropped. The full monitor's title bar shows `sitrep N now` while the list has open Pick now items.

## Review a frozen agent before dropping it

The harvest keeps what an agent's wrap-up says. An agent frozen in the middle of
its work has no wrap-up, so the harvest keeps little or nothing of its output
(a trail it mentions, for example), even though its row then reads `drop ok`.
Before you drop such an agent, have the sitrep agent read its whole output:

1. Open the **Frozen** tab of the sitrep TUI, select the agent and press `v`. The
   TUI types the request into the sitrep agent for you. You can also type `>a`
   there yourself, with the frozen agent's task id, window name or record id:

   ```
   >a t42
   ```

   The agent harvests that one agent, reads its linked triage items and its
   whole kept output, saving what it finds as it goes, and checks each finding
   against the list. When more than 512 KiB is left to read, it asks you
   first. An interrupted review continues from what it saved, when it had saved
   anything for this output.
2. Decide on its one proposal. It lists the items it would write, each with the
   part of the output it comes from, the linked items it would close and the
   directions whose text it would rewrite. Nothing in the proposal is written
   until you say yes. The harvest of step 1 has already run by then, and what it
   added to the list stays whatever you answer. A finding the list already tracks is shown as covered by that item.
   Change the proposal with **Let me adjust**, or decline it with **Not now**:
   the review then stays unrecorded, and the next `>a` builds the proposal
   again from the findings it saved, without reading the output again.
3. Read the verdict, then drop or keep the agent. The verdict says separately
   whether a drop is allowed, whether the review is done, and what a drop
   keeps, and from that what a drop would lose. If it would lose output you
   have not reviewed, finish `>a` or keep the agent. Drop with `h` → **Drop**
   in `ait monitor` or a minimonitor, or `k` in the frozen-agent viewer. Once the
   agent is finished, `k` on the **Frozen** tab drops it too. The sitrep agent
   never drops, restores or re-picks an agent itself.

The **Frozen** tab also shows what is left after the review, such as a decision
from the session that is still open. For the whole way from a frozen agent to its
drop, see
[How to Process a Frozen Agent End to End]({{< relref "/docs/tuis/sitrep/how-to" >}}#how-to-process-a-frozen-agent-end-to-end).

What `>a` reads, writes and reports, and what a second `>a` does, are on the
skill page: [Reviewing one frozen agent]({{< relref "/docs/skills/aitask-sitrep" >}}#reviewing-one-frozen-agent).

## Work directions and implementation trails

A **work direction** groups the sitrep items that serve one line of work: its tasks, actions, questions and watches. An [implementation trail]({{< relref "/docs/concepts/implementation-trails" >}}) records the order in which a set of tasks should land. Sitrep keeps the two apart and links them through the tasks they share.

| | Work direction | Implementation trail |
|---|---|---|
| Groups | The sitrep items of one current line of work | Tasks, in waves that land one after the other |
| Ordered by | A rank among the directions, which you confirm | The waves and dependencies inside the trail, each recorded with its evidence |
| Use it to | Decide which line of work to continue, and take its suggested next step | Decide in which order the tasks of a large set should land |

1. Ask for the directions. Type `>d` to the agent, or press `D` on the **Directions** tab of the [sitrep TUI]({{< relref "/docs/tuis/sitrep/how-to" >}}#how-to-follow-work-directions). It reads the open items and proposes which items belong to which direction, then a title, a one-line summary and a next step for each direction, and one ranked order with a reason for every position. It reuses the directions that exist before it proposes a new one. During triage it already proposes a direction for each new item.
2. Confirm once. The agent shows the whole proposal in one question. Reorder the directions or drop some of them first if you want: a direction you drop keeps what was saved for it before. Nothing is saved until you confirm, and the rank stays as you confirmed it until you change it.
3. Read the linked trails. The agent looks up, by task ID, which trails of this project contain a direction's tasks, and links those trails to the direction. A direction can use several trails, and one trail can serve several directions. Take a direction named `stabilize-ci` that holds tasks 14_2 and 31, both in the second wave of the trail `art:trail-checkout`. Task 12 is not part of the direction, but the trail lists it in its first wave as a prerequisite of the later waves, so it has to land first. The agent names task 12 as the direction's next step and says that it lies outside the direction. An earlier-wave task that the trail only recommends doing first does not block the direction, and the agent mentions it as a recommendation.
4. See the direction in its trail. On the **Directions** tab of the sitrep TUI, highlight the direction and press `z`. The agent also prints the command that does the same:

   ```bash
   ait trails --trail art:trail-checkout --highlight 14_2,31 --highlight-direction=stabilize-ci --highlight-title='Stabilize CI'
   ```

   The `★` cards are the direction's tasks. The `»` cards are the tasks that must land before them, here task 12, and a `›` card is a task the trail only recommends doing first. The marks belong to that tab: the saved trail does not change, and `h` removes them. [How to See Where a Group of Tasks Stands in a Trail]({{< relref "/docs/tuis/trails/how-to" >}}#how-to-see-where-a-group-of-tasks-stands-in-a-trail) explains each mark.
5. Keep a direction current. Press `r` in the sitrep TUI. Its re-check also compares every direction's summary with the tasks, items and trails it was written from, and reports one line per direction. When a member task closes, an item joins the direction or a linked trail changes, that line says the direction is stale. The **Directions** tab shows it as `STALE`, with the reason. Press `D` on it, or type `>d stabilize-ci`, to have that one direction summarized again; the rank of the other directions stays as it is. A direction the agent has just saved is shown as not yet checked (`unknown`) until the next re-check.

When a direction has tasks and none of them is in a trail of this project, the agent offers to create a trail with [`/aitask-trail`]({{< relref "/docs/skills/aitask-trail" >}}), and creates it only on your yes. It makes no offer when it could not read every trail or when the direction holds a task of another project, because it then cannot tell whether a trail already covers the direction.

You can ask about a direction in your own words, for example "what is blocking stabilize-ci?". The agent answers from the items and trails as they are now, and tells you first when the direction is stale. `>p` names the next step of the highest-ranked direction that has a task you can pick.

## Crashed agents

When tmux or the machine crashes, the agents die but their tasks stay `Implementing` and keep their [task locks]({{< relref "/docs/concepts/locks" >}}). A crashed agent prints no wrap-up, so the harvest finds nothing to read. Sitrep finds those tasks from their locks instead and keeps one item per task, so you can see all the crashed work in one place and resume it from there.

Sitrep checks for them when the TUI starts, on `r`, and on the monitor's regular pass, in every repository that has a sitrep list. It adds an item, titled "Recover t42 …", in three cases:

- **crashed**: the task is `Implementing` and the agent that holds its lock is gone from this machine. The item goes to Now when the task has an approved plan, and to Next otherwise.
- **orphan**: the task is `Implementing` and no lock holds it at all. The item goes to Next.
- **stale lock**: a lock was left behind. Either it never recorded the agent's process, so sitrep cannot tell whether its holder still runs, or its agent is gone and the task is no longer `Implementing`. The item goes to Waiting. Check who holds the lock before you release it.

A task whose agent might still be running, or whose lock was taken on another machine, gets no new item: sitrep never reports a crash it cannot prove. When such a task already has an item, for example because it was reclaimed on another machine, the item turns unknown. Its title and details still show the earlier crash, so read them as history, not as proof that the task is still abandoned. The same rule decides a [crash on re-pick]({{< relref "/docs/workflows/crash-recovery" >}}).

Each item records what is known about the work: the phase the agent died in (planning, implementing, or after the review), whether the task has a plan and whether that plan was approved and still matches the code, how many uncommitted files are attributed to the task, and which other in-flight tasks name the same uncommitted files. Open its details and follow its links for the full record.

1. **Resume.** Press `p` on a crashed or orphan item. It launches [`/aitask-pick`]({{< relref "/docs/skills/aitask-pick" >}}) for the task, which asks whether to reclaim it and resumes from the last checkpoint the task recorded. Ask the agent `>p` for the order to resume several in: tasks with an approved, up-to-date plan and surviving work first, then other approved plans (re-check the plan first), then draft plans, then tasks that were still planning.
2. **Keep the leftover files.** When an item says work survives in the tree, or that uncommitted files have no known owner, do not run `git restore`, `git stash` or a checkout there: those files may be the crashed agent's only copy of its work. When two items list the same file, resume one at a time.
3. **Clean up stale locks and orphans.** For a stale lock, check who holds it, then run `ait lock --unlock <N>` yourself; the TUI shows the command and never runs it. An orphan is resumed with `p`, or opened in the board with `b` to decide what to do with it.
4. **Read the summary.** Press `w` on any of these items in the TUI, or type `>w` or `>w crashed-agents` to the agent, for a short summary of all the crashed work.

An item closes by itself once a running agent on this machine holds the task again, or once no lock is left and the task is no longer `Implementing`. Press `x` to dismiss one you will not resume: it stays dismissed until the task is claimed again and that new claim crashes too.

## Output the harvest could not read

Sometimes an agent's wrap-up cannot be read reliably, for example because its closing banner is cut off. The closing banner is the short block, starting `✔ aitask workflow complete` or `■ aitask workflow stopped`, that a task workflow prints as its last output. The harvest then still writes every item it found, keeps the agent's whole output with a note of what went wrong and where, and adds one "Analyze unparsed agent output …" item. An agent frozen mid-work, with no closing banner at all, is not such a case. Every cause is listed under [Unparsed-output cases]({{< relref "/docs/tuis/sitrep/reference" >}}#unparsed-output-cases).

1. Triage the item: `t` on it in the TUI, or `>t`. Sitrep reads the kept output around each problem, proposes the follow-up tasks and actions the harvest missed, and records what it found.
2. To look at the kept output yourself, run `ait sitrep case list` for every kept case and its review state, then `ait sitrep case replay <case>` to see what the current parser would find in it now; replay writes nothing. The other case commands are in the [sitrep TUI reference]({{< relref "/docs/tuis/sitrep/reference" >}}#unparsed-output-cases).

Closing or dismissing the item never deletes the kept output, and nothing deletes it automatically.

## Where the list lives

The list belongs to the repository's main working copy; a linked task worktree uses the same list. It stays on this machine and is never committed. It cannot be rebuilt: your dismissals, the agent's derived items and the Q&A log exist nowhere else. If one of its files is damaged, the sitrep TUI shows a red warning naming the file, keeps showing the last good view, and `R` restores the file from its backup. Sitrep's own window is never harvested into the list, because its screen only shows the list back to you. The files and folders are listed under [Where the list is stored]({{< relref "/docs/tuis/sitrep/reference" >}}#where-the-list-is-stored).

## See also

- [Sitrep TUI]({{< relref "/docs/tuis/sitrep" >}}): the list view, its keys and its requests to the agent
- [`/aitask-sitrep`]({{< relref "/docs/skills/aitask-sitrep" >}}): the skill reference
- [Freeze and Restore Agents]({{< relref "/docs/workflows/freeze-and-restore-agents" >}}): freezing finished agents, whose wrap-ups sitrep harvests
- [Implementation Trails]({{< relref "/docs/workflows/implementation-trails" >}})
