# Releases

## v0.46.0

This release is about running several agents side by side without losing track. You can see when two of them are heading for the same files, finish off frozen agents one step at a time, and decide which follow-up tasks really matter. Claude Opus 5.6 and Sonnet 5.6 are also the new default models.

## Spot agents that want the same files

Each plan now lists the files it will change, and the minimonitor compares those lists for you. When two running tasks share files, you'll see `⇄` and the other task's number on the agent's card, and `O` shows you which files. If you want to know who has already been changing a file, `ait who-edits -- <path>` tells you. For that, turn on edit recording for Claude Code or Codex in `ait setup`, since it's off by default. None of this blocks an agent, it just tells you early.

## Finish a frozen agent step by step

The sitrep TUI has a new **Frozen** tab with every frozen agent in your repository and what each one still needs. Open one and it names the next step, whether that's a review, a question to triage or a decision, and `Enter` starts it. "May be dropped" and "finished" are now two separate facts, and every drop dialog shows both, so you know what you'd be leaving behind.

## Decide which follow-ups matter

Agents create follow-up tasks and guess their priority. The new `/aitask-priority` skill explains each task in simple words, recommends a priority with reasons, and saves the one you confirm. Sitrep does the same for the follow-ups your finished agents leave behind, and you can go through its questions with `i` in the sitrep TUI.

## Task descriptions you can actually read

When you ask the shadow for a task in plain words with `>t`, the answer is now saved. You can read it again in the board, in trails, or by pressing `w` in the minimonitor, and it tells you when the task or plan has changed since. `>tr` writes a fresh one.

## A review loop that looks for cheaper fixes

With the `L` loop armed, a review that raises a costly concern now gets a cost-benefit triage by itself, so the cheaper alternatives are ready when you pick. Concerns are numbered too, which makes it easy to match an explanation to its row in the picker. If you'd rather ask for the triage yourself, set `tmux.shadow_loop_auto_triage` to `false`.

---

## v0.45.0

This release is about knowing what your agents are up to, and what's left to do once they stop. Frozen agents are easier to manage as a group, sitrep can review one before you let it go, and the monitors now tell you when an agent is waiting on you.

## All your frozen agents in one place

Press `F` in the monitor or minimonitor to see every frozen agent, grouped by repository, along with whether its viewer is open, exited or closed. From there you can open or close viewers for a whole repository or a single agent, and `Enter` shows the task's full description. Pressing `q` in a viewer now really closes it. When you pick the next task, you can also tick a box to drop the frozen agent, and the drop only happens once the new agent is confirmed running.

## Review a frozen agent before you drop it

Sitrep's new `>a <agent>` reads through one frozen agent's session and turns anything worth keeping into sitrep items. It saves findings as it goes, so a long review picks up where it left off if the agent loses its context. From the sitrep TUI, press `v` on an item's details to ask for this review of one of its frozen sources.

## See who's waiting for your review

When an agent finishes implementing and stops at the review prompt, that's now recorded. The monitor and minimonitor show a REVIEW phase you can filter on, and the board no longer tells you to "resume implementation" for a task that is waiting on you. The done `✓` also turns blue only once the workflow has actually finished.

## Smarter shadow feedback

Each minimonitor row with a shadow now shows how many concerns need your attention, whether the review came back clean, and whether that feedback is still current. Two new shadow capabilities help you act on it: `>ct` weighs each concern's cost against its benefit, and `>pt` reviews a whole plan against one concern you name.

## Five priority levels and trail lookups

Task priority now has five levels, with `medium-low` and `medium-high` between the old three. And `ait trail member-of <id>` tells you which trails a task belongs to. When a trail member is archived, the workflow tells you what's next in that trail.

---

## v0.44.0

This release is mostly about agents you've put aside and the minimonitor that watches them. A re-picked task can now pick up where the last session left off, and minimonitors are easier to steer and cheaper to run.

## Re-pick a task with its history

When you re-pick a frozen agent's task, you no longer have to start from scratch. Press `C` in `ait frozenagent` and the new agent gets a summary of what the previous session was doing. It checks that summary against the approved plan before it continues. Plain Restore and Re-pick still work the way they always have.

## One filter for every minimonitor

The minimonitor filter is now a single cycle (all, active, the three workflow phases, inactive and a new `starred` stop). Every minimonitor on the same tmux server follows it, and the key-hint mode is shared the same way. You can also clear out or restart every minimonitor companion at once with `ait minimonitor --despawn-all` and `--respawn-all`.

## Lighter monitoring

Background maintenance now runs once per tmux server instead of in every monitor. Subscribed minimonitors have also stopped calling tmux on every tick. With many agents open, you should see noticeably less CPU use.

## Keep the "what's next" suggestion

When a child task finishes, sitrep now saves which sibling to pick next. You can close the finished agent's window without losing that suggestion. Run `ait sitrep next-sibling <parent>` whenever you want a fresh one.

## Safer Codex approvals

When Codex asks whether to always allow a command, the shadow's new `>ap` capability explains what you'd be approving. It suggests a narrow rule only when it can verify one is safe. You save the rule yourself, so nothing gets approved behind your back.

---

## v0.43.0

This release gives you a clearer view of the work piling up in sitrep and a way to decide what deserves your attention next. You can also run the sitrep agent on Codex or OpenCode.

## See how your work fits together

The new Directions tab groups related sitrep items so you can see what's moving now, what's next, and what's waiting. If a summary is stale, press `D` to ask the agent to review it. When a direction has a linked trail, press `z` to see its tasks highlighted alongside the prerequisites they depend on.

## Ask sitrep what to do next

Press `n` in sitrep or type `>n` to the agent for a short, ranked list of things you can do now. It can point you to crashed work to recover, wrap-ups to triage, or directions and trails that need attention. If you're specifically looking for a task to pick, that shortcut is now `N`.

## Choose which agent runs sitrep

If you already work in Codex or OpenCode, you can use the same agent for your sitrep window. Choose it in settings and use the usual sitrep requests to ask about items, directions, and next steps.

## Answer Codex questions in your own words

When a Codex workflow question offers Other, you can give your own answer in the form or at the ordinary prompt while the form is pending. You can also choose a listed answer and leave a note on it, which is handy when a choice needs a little context.

## Pick a task while other sessions are working

When another session has local task edits, picking a task can still sync incoming changes if they affect other files. A blocked claim now names the files in the way and shows who holds them when ownership can be verified.

---

## v0.42.1

v0.42.1 is a smaller release, mostly sitrep improvements, screenshot tooling and a few fixes you'll notice quickly.

## Sitrep tabs and badges

The sitrep TUI now splits its list into All, Triage, Tasks, Recovery and Watches tabs, each showing its count, so you can see what kind of work is waiting. Frozen agents in monitor and minimonitor now carry a badge. `drop ok` means you can drop the agent and nothing is lost; `unharvested` means sitrep hasn't read its output yet. You can also open sitrep from the TUI switcher with `Shift+S`.

## Screenshots the docs can regenerate

Every TUI screenshot on the website except the logos is now produced by driving the real TUI on a sample project. A new skill captures a batch of shots, shows you a preview and applies only the batch you approved. When a TUI changes, its screenshots can be regenerated instead of retaken by hand.

## Codex and OpenCode panes look right

Codex and OpenCode panes in monitored sessions sometimes showed black text and backgrounds because they read the wrong colours. They now read your real terminal's colours. Codex question prompts also accept small typos and differences in letter case or spacing. Answers that are ambiguous or hedged are still refused, with suggestions you can type instead.

## GPT-6.2 Sol and Astra

The new GPT-6.2 Sol and Astra models are registered for Codex, and Sol is now the default for shadow and discuss. The OpenCode model list is also refreshed.

---

## v0.42.0

v0.42.0 helps you recover interrupted agent work, keeps Codex workflow questions available until you answer, and separates model statistics from task-data updates. It also adds tools for capturing documentation screenshots from real TUIs.

## Pick up the work a crash left behind

Sitrep now collects crashed and orphaned work into recovery items, with evidence about the task, its plan and its remaining changes. You can inspect what happened, ask the sitrep agent about crashed work with `w`, and pick a crashed or orphaned task to continue. Uncertain locks stay visible with guidance to check their owner before releasing them.

## Answer Codex questions when you're ready

You can enable a dedicated question server during setup to answer Codex workflow questions in forms, or at the ordinary prompt if a form times out. Unanswered questions survive restarts, and approvals stay tied to the content or revision you reviewed. Setup explains the choice, remembers it, and gives you flags to enable or remove the server.

## Keep model statistics out of task-data traffic

Usage counts and satisfaction ratings now update their own shared store, so recording a run no longer needs to synchronize your task files. Setup and upgrades move older counters across with resumable checks. Your rankings, model picker and settings use the shared counters, and shown scores follow your recorded ratings when available.

## Capture the screen you want to explain

The new documentation capture tools launch real TUIs with sample data in an isolated tmux session, then save a recipe you can replay later. You can crop a card, add labels and callouts, or capture a whole window with several panes. SVG output and PNG previews let you inspect the result, with initial scenes for the board and monitor family included.

---

## v0.41.0

This release gives you a sitrep window for keeping track of finished agents and pending work, expands the recording-analysis tools, and lets your monitors share status collection. It also checks whether a task's assumptions still hold and follows a published release back to the issues it resolves.

## Keep the loose ends in sitrep

`ait sitrep` brings pending work, questions, push reminders and trail watches into one window, with a TUI, a Claude Code agent and a minimonitor. You can collect an agent's wrap-up before closing it, inspect the source behind an item, ask the sitrep agent about it, or jump straight to its board or trail card. The local store keeps backups, and captures that need a closer look stay available for review.

## Give your agent the right frames

Recording analysis can now flag freezes, black screens and silence, extract frames at exact times, and work from a folder of still images. You can build contact sheets or open a visual picker to select frames, add notes and mark a region before copying the selection into your agent conversation. Reports call out gaps and uncertain timing so you can see what the recording actually supports.

## Share the monitoring work

Monitor, minimonitor and applink now share a status service for each tmux server and framework version, with reconnects and a local fallback. Minimonitor also keeps unchanged cards mounted to reduce refresh work, and gives you project jumps, phase filters and collapsible key hints. After an update, `ait monitor --restart-server` lets connected clients pick up a fresh service for the installed version.

## Revisit a task's assumptions before starting

Tasks created with file references or verification targets now remember the code revision they started from. When you pick one through the shared workflow, an advisory check shows relevant changes or evidence it could not verify, so you can proceed, replan, postpone or choose another task. A baseline advances only to the revision you reviewed, so changes that arrive while you're deciding remain visible next time.

## Tell issue reporters when the fix ships

The release command now waits for the release and its required assets to be published, then runs `ait release-notify` to add release comments to resolved linked issues. Posting runs on the project's designated machine, and retries check for an existing notification before commenting again. If publication cannot be confirmed, you get a retry command.

---

## v0.40.1

v0.40.1 gives the test map real runners for your shell scripts, pytest and whole suites, keeps agents launched under mise out of endless loops, and brings lock checks on macOS up to par with Linux.

## Test-map runners that clean up after themselves

`ait testmap` now ships three built-in runners. `bash-file` runs each shell test script as its own unit. `pytest` reports every test case by its exact node id, with xdist supported. `suite` wraps a whole-suite command as one result. On Linux each runner gets its own supervisor, so a test that leaves a daemon behind can't leak it past the run: it's stopped and reaped, and the record says so.

## Code modules for the test map

The test map can now group your files into code modules, inferred from your codemap and Gradle projects. `ait testmap modules --list` shows the table, `--explain <path>` tells you which module owns a file, and `--scan --apply` writes it out. Once you've declared a table, `check` warns you when it drifts out of date or when two modules overlap.

## No more looping agents under mise

If you use mise, a self-referential `mise x` wrapper in `~/.local/bin` could leave an agent launched in tmux looping forever, depending on your shell's PATH order. Now any `~/.local/bin` entry that comes before mise's entries is moved just after them, and nothing else changes, so the pane otherwise gets exactly your PATH.

## Live lock checks on macOS

macOS now records a precise process identity for lock holders, just as Linux does. That means `ait note --with-live`, sync's live-lock pane naming and the lock gate can tell whether a holder is still alive, instead of answering "unknown". Locks taken before the upgrade read as unknown until they're taken again.

## GPT-6.1 Terra and GPT-6 Astra

Codex can now run GPT-6.1 Terra and GPT-6 Astra, and the OpenCode model list was refreshed with ten new models. GPT-5.6 Terra is recorded as superseded by GPT-6.1 Terra.

---

## v0.40.0

v0.40.0 keeps your clones lean, gets the syncer to ask for help instead of giving up, and closes a long list of ways git and agent state could quietly go wrong.

## Your artifact store stays off your fetches

If you keep artifacts on a git branch, every clone used to pull that whole store down with every routine fetch. Now `git fetch`, `ait sync`, `ait setup` and data init leave it alone, so you only download what you actually use. If the exclusion can't be confirmed, `ait sync` holds off rather than fetching the store anyway. Saving the Artifacts tab in `ait settings` re-applies it in the background, so the UI never freezes.

## The syncer asks an agent for help

Pressing `u` in `ait syncer` on your main branch now works even with uncommitted changes, as a safe fast-forward. When it can't finish on its own, because your branch has diverged, the push was rejected, or submodules are involved, you get an "Automatic update needs assistance" dialog. One click launches an agent that already knows the repository, branch, upstream and what went wrong.

## Git that never takes your work by surprise

`ait setup` and `install.sh` now refuse to commit when they can't tell which files you'd already changed, and tell you exactly which paths to commit yourself. Crew commits never commit into, finish or push a half-done merge or rebase. And a tag that happens to share a branch's name no longer turns `main` into `heads/main` and breaks merges, sync and pushes.

## Agents you start by hand come back as themselves

The session hook now records which CLI a hand-started agent is running. Restoring a frozen agent with an unknown or different CLI is refused, so you never get the wrong one, and `ait frozenagent` tells you how to re-pick instead. Codex agents typed at a shell prompt keep their session when frozen, and Codex capture now works on macOS too.

## A clearer picture in trails and minimonitor

The trail entry detail now opens with the task's header, archived tasks included, and `o` shows its description. The trails banner tells you when the trail was generated. In `ait minimonitor`, each workflow phase gets its own symbol and colour, so you can see at a glance where every agent is.

---

## v0.39.0

v0.39.0 gives every task a notes pad, adds a git-branch home for your artifacts, and makes freezing and restoring agents much harder to get wrong.

## A notes pad beside every agent

Press `o` in `ait minimonitor` to open a scratchpad pane bound to the agent you're following. It's a small notes editor tied to that task. It autosaves shortly after you stop typing, saves when you quit or close the pane, and closes when its agent does. Notes stay out of git and are cleaned up automatically when the task is archived. You can also open one directly with `ait scratchpad`.

## Artifacts on a git branch

`ait artifact` has a new `gitbranch` backend that keeps artifact blobs on a dedicated branch of your repository and shares them through `origin`. You don't need a shared drive or an extra service. Pick it as the default in the new **Artifacts** tab of `ait settings` (`k`). If you ever rename the branch, `ait artifact gitbranch-migrate` moves the store over and can resume if it's interrupted.

## Freeze and restore you can trust

A long run of fixes makes frozen agents behave. `ait ide` now brings back frozen agents from every registered project, each with its minimonitor. Restored agents can be frozen again. Kills and restarts re-check whether an agent got frozen while a dialog was open, so its capture is never lost. Restoring and re-picking now happen only in `ait frozenagent`, where re-pick is now on `P`. Codex restores are confirmed from the session they open, so they finish quickly without sending a prompt.

## Git that can't hang

Crew fetches and pushes, crew branch deletion, `ait sync`, the remote drift check and release lookups now all have a timeout and can't stop on a password or SSH prompt. `./ait git pull` and `./ait git push` now handle the git options you pass in front of them correctly, abort their own stopped merges, and report a broken remote config instead of quietly acting as if there were no remote.

## The test map keeps growing

`ait testmap` gains variant axes for tests that run once per platform or flavor, areas and kinds for scoping tests, provenance tracking for machine-written annotations, and a cost ledger. With the ledger, `ait testmap costs` reports how long your tests take and suggests a gate timeout.

---

## v0.38.0

v0.38.0 turns the test-map engine into something you can actually run, lets trails reach across projects, and stops a whole family of git operations from touching work that isn't theirs.

## The test map takes shape

`ait testmap` now has real verbs. `scan` and `check` keep the `aitestmap/` registry in step with your tests, `annotate` and `verify` manage `testmap:` covers lines in bash, Python, Go and Kotlin files, and `run` executes test units through the runners you declare, with per-unit timeouts and full process cleanup. The engine also works out what each test depends on, and `annotate --suggest` uses that to propose missing covers lines. A long series of Kotlin and Gradle fixes means the scanners no longer get tripped up by strings, backticks or multi-dollar literals. When a file can't be read safely, the engine now widens test selection instead of quietly hiding dependencies.

## Trails that cross projects

Trail cards now show when a member is blocked by a task in another registered project, with that task's live status. Press `L` in `ait trails` or the board's By-Trail view to list linked trails in other projects and jump straight to one. Its tmux session is started for you if needed. You can also open a specific trail at startup with `ait trails --trail <handle>`.

## Prune a brainstorm down to what matters

In `ait brainstorm`, press `A` → **Prune Dimensions** on a node to create a child that keeps only the dimensions you choose, either the top N of a ranked list or a hand-picked set. No agent runs, the source node stays as it was, and the new node becomes the subgraph's HEAD.

## Git that keeps its hands off your work

Sync, task pulls and crew pulls now ignore git's auto-stash settings, so they no longer stash and re-apply files other sessions are holding. `ait setup` and `ait upgrade` commit only their own changes and leave your uncommitted edits alone. Crew branches are now actually pushed to `origin`, and the crew runner finally sees stop requests sent from another machine. One thing to do: if you use the shared-directory (`dir`) artifact store, run `ait artifact init-store dir` once, because the store now refuses to write anywhere that isn't marked.

## Dialogs and monitors that behave

The agent launch dialog now scrolls on short terminals, so Run and Cancel are always reachable. It also shows the window-name field when you create a new session or pick a blank window. Window names and titles with square brackets show exactly as written instead of crashing the monitor. Elapsed-time badges are compact (`IDLE 5h`, not `IDLE 18734s`).

---

## v0.37.0

v0.37.0 brings tabs to `ait trails`, a nudge when your default models get replaced by newer ones, and an agent that can resolve task-data sync conflicts for you.

## Several trails at once in `ait trails`

`ait trails` now keeps several trails open as tabs. Switch with `[` / `]` or `1`–`9`, and close one with `ctrl+w`. Background tabs refresh on their own and show a marker when they change. You can also press `p` on a trail member to pick it, using the same dialog as the board. If an agent for that task is already running, its window is focused instead.

## Keep your default models current

When a newer model replaces one of your configured defaults, `ait upgrade` now offers to switch. You can run the same check any time with `ait codeagent check-superseded`. The Settings TUI marks these defaults too, and you switch with `o`. Lineages are recorded for Claude, Codex and OpenCode, and Claude Haiku 5.5 is registered as the successor to Haiku 4.5.

## Let an agent untangle a sync conflict

When syncing task data hits a conflict, the syncer and the board now offer to launch a code agent to resolve it. The agent works in a separate worktree, and other sessions' work is preserved. "Run in terminal" in the syncer now works as well.

## Sharper shadow agents

Ask a shadow agent `>pd` and it lists the plan's main design decisions, but only those with a real trade-off. Shadow concerns from Codex and OpenCode now reach the monitor reliably, including bullet-style markers, stripped brackets and text wrapped in the middle of a word. Every Codex pane now runs inline, so its scrollback is kept.

## Clearer endings and safer upgrades

Every task-workflow run now ends with a clear Complete or Stopped banner. Upgrades also remove script files the framework no longer ships, so stale leftovers can no longer load in place of the framework's own modules.

---

## v0.36.1

v0.36.1 is a small release with two additions: your agent can now watch a screen recording, and newer models are the defaults.

## Hand your agent a screen recording

Coding agents can read images but not video, so a bug-report clip or a motion mockup used to be a dead end. The new `/aitask-screen-recording` skill turns a recording into contact sheets, key frames and a timeline that the agent can read. For animations, it also measures duration and easing, so "match this transition" gets real numbers instead of a guess. You need ffmpeg installed, and nothing is uploaded or written into your repo.

## Sonnet 5.5 and GPT-6.1 Sol take over as defaults

Claude Sonnet 5.5 is registered, along with a 1M-context variant. It is now the default wherever Sonnet 5 was, including explain, QA, batch review, work reports and the brainstorm operations. On the Codex side, GPT-6.1 Sol replaces GPT-6 Sol for shadow and discuss agents. The older models remain registered if you want to pin them.

---

## v0.36.0

v0.36.0 is a big one: you can talk through brainstorm designs with an agent, frozen agents come back when you start `ait ide`, and notes can now reach tasks in other repos.

## Discuss your brainstorm proposals

The brainstorm TUI has a new **Discuss** operation. Pick any node, or mark a few, and an advisory-only agent opens beside you. It can compare proposals in simple words or in depth, explain one plainly, answer your questions, and check a design for structural flaws before you commit to it. It never edits anything.

## Frozen agents come back when you start `ait ide`

If you froze agents and then closed their windows or restarted your machine, `ait ide` now notices when it starts. It lists what's missing and lets you recreate the viewers, restore the agents, re-pick the tasks, or skip. Restores are also more faithful now: each agent comes back on the model it was running, the new window gets its minimonitor, and an agent can no longer lose track of its task.

## Notes that cross repositories

`ait note --project <name>` sends a durable note to a task in another registered repository, and that repository writes and commits the note itself. If you work across several aitasks projects, you can now pass context to the task that needs it, whichever repo it lives in.

## A heads-up when the session hook is missing

If an upgrade left the Claude Code session hook uninstalled, you'll now be told. Freeze and restore depend on that hook. Run `ait setup --hooks-only` to install just the hook without redoing the full setup.

## New models and a stand-alone trails view

Claude Opus 5.5 is now the default Claude Code model. Codex GPT-6 Sol and Luna are registered, and Sol now runs shadow and discuss agents. Implementation trails also have their own TUI: run `ait trails` to open them without the board.

---

## v0.35.1

v0.35.1 finishes what v0.35.0 started with frozen agents, and makes syncing and restores a lot harder to break.

## Frozen agents show up in your monitors

Frozen agents now appear in monitor and minimonitor as their own rows, with counters and a shared filter. You can restore or drop them right there. Restore also got sturdier: it works after you close the agent's window, restart tmux, or have no session open for the project, and with several Codex agents in one repo, each one comes back to its own conversation.

## Sync deferrals that tell you what to do

When a sync is held back because another session has a file, `ait syncer` now names the file, the task holding it, and that agent's tmux pane. It also says whether that agent is waiting on a question, so you know where to go. And when a rebase is blocked on a diverged data branch, sync now tries a guarded merge that only goes ahead when it is clearly safe, instead of just giving up.

## Git safety: fewer silent surprises

We went through the git checks that could treat an error as "all clear" and made them stop instead. The worst one could quietly drop a commit during a pull. `ait create` no longer commits a task file with no id when claiming the id fails. The remaining plain `git commit` instructions on `main` now name their own files, so one session can't commit what another has staged.

## Shadow shortcodes

The shadow companion now gives each capability a short `>` code and lists them all when it greets you. `>t` gives you the current task in plain words, which helps when you've just joined an agent's work and want the gist.

## Your CHANGELOG.md is safe on upgrade

`ait upgrade` used to overwrite your project's own root `CHANGELOG.md` with the framework's. That's fixed: upgrades and fresh installs now leave your changelog alone.

---

## v0.35.0

v0.35.0 is a big one. You can now park a running agent and pick it back up later, tell a task something it needs to know while nobody is working on it, and let the framework rank your backlog for you.

## Freeze an agent and come back to it

Sometimes you need a pane back but you do not want to throw away what an agent was doing. `ait frozen` freezes a running code agent in place, leaving a stand-in that holds its slot, and later you restore it into a live pane — or repick its task fresh if the world moved on. There is a viewer TUI for browsing everything you have frozen, reading its captured output, and bringing it back.

## Send a note to a task

New `/aitask-note` skill: when you learn something a task depends on — a stale assumption in its body, a wider blast radius than it thinks, a decision that changes its approach — you can send it there durably, even when nobody is working on it. The note shows up as unread when someone picks the task, and if an agent is holding the task live on your machine right now, it gets delivered straight to them.

## Let the backlog rank itself

`/aitask-backlog-roadmap` looks at your background work, weighs it against what is already in flight, and produces a conflict-aware implementation trail as a durable artifact you can refresh later. It is an advisory estimate of what is actually worth picking up next, not a decree.

## Concurrent sessions stop stepping on each other

If you run several agents against one tree, this release is mostly about that. Board operations, settings saves, cross-repo config pushes and dozens of commit sites throughout the framework now name their own paths instead of committing whatever happened to be staged. A wedged task-data worktree refuses writes rather than corrupting them, a conflicted rebase aborts cleanly, and `ait create` no longer burns a task id when its commit fails.

## macOS actually passes now

The macOS-only test failures are fixed, along with a BSD `mktemp` defect that turned up across 32 call sites, and the BSD-vs-GNU splits in `stat`, `readlink` and `mkdir -p` are documented for the next person who hits one.

---

## v0.34.1

v0.34.1 is a consolidation release — one new workflow feature, one new monitor feature, and a stack of fixes to the things that quietly went wrong while several agents worked the same tree.

## Park the agents you're not watching

Running eight agents at once means six of them are idle at any moment, and they all take up the same amount of room in `ait monitor`. You can now park an agent: cycle its mark to parked and press `P` to fold every parked agent out of the list. The session bar tells you how many are hidden, and parked agents stop being captured, previewed or offered for concerns — so parking one actually costs you less, not just visually.

## A heads-up before two tasks collide

The task workflow can now warn you, before you start implementing, that the task you just picked overlaps with something another agent already has in flight. It's deliberately advisory — it never blocks a pick — and every shipped profile has it turned off for now, because the measurements say the evidence isn't good enough yet to be worth a prompt. Turn it on per profile with `parallel_admission` if you want to see it in action.

## Sync stages every conflict you resolve, not just the first

If `ait sync` handed you more than one conflict, it staged the first file you resolved and forgot the rest, leaving the rebase wedged. Now every file you resolve gets staged, and if a stage fails you hear about it instead of finding out later.

## The docs site can no longer ship a dead link

Hugo happily builds a page full of broken relative links and dead anchors. There's now a site-wide link checker running in CI, and it found 28 broken links across 11 pages on its first pass — all repaired. From here on, a dead link blocks the deploy.

## Clicking back into minimonitor does what you meant

Alt-tabbing back to a terminal running `ait minimonitor` used to re-select the first agent card, so your first click landed on whatever had moved under your cursor — and if a dialog was open, it lost focus entirely. The focus-in handler now leaves things alone when something is already focused.

---

## v0.34.0

A big one — 81 tasks landed since v0.33.0. The headline: the framework got a lot better at not tripping over itself when several agents work the same repo at once, and `ait stats` learned to tell you whether your backlog is actually growing.

## Know whether your backlog is growing

`ait stats` and the stats TUI gained two new views. **Backlog Level** shows how many open tasks sat in each category, week by week, going back as far as you ask. **Backlog Net Flow** shows what arrived versus what closed in each of those weeks. Together they answer the question a completion count can't: are you keeping up? Both tables read chronologically with the current week last, so you can stack them, and `--csv-backlog` dumps the whole thing if you'd rather graph it elsewhere.

## Merges no longer race

If you run several agents in parallel, two of them finishing at the same moment used to mean two merges interleaving. There's now a session-anchored mutex in front of the merge step: one agent goes, the others queue and get told exactly what happened and what to do next. On top of that, every auto-commit in the framework — the claim, the fold mark, the sync sweep — was narrowed to commit only the paths it owns, skip anything a live lock is holding, and quarantine rather than publish work it can't attribute. Your neighbour's in-flight edits stay yours.

## The board knows where a task actually is

The board's In-Flight section gained a **Planned** lane for tasks whose plan is approved but whose implementation you've deliberately put off — a state that used to be invisible. Each in-flight item now shows the workflow phase it's reached, and task detail has a Gates section listing the active gates and how many have passed. When the board can't determine a phase, it says so instead of guessing.

## Trades, not just concerns

The shadow reviewer's concerns now carry an impact vector: what the change improves, what it worsens, and at what effort, over a fixed seven-dimension vocabulary. The picker renders that as a trade profile with magnitude colour-coded, plus a detail panel for whatever you're focused on — so you can see at a glance which concern buys you a lot and which one is mostly cost. You can also hit `e` to edit a concern's payload before it gets copied.

## Trails reach the board

`ait trail`'s By-Trail board view can now move work: `m` moves the focused task to a column, `M` moves the entire wave in wave order. Trail runs also end with a proper recap of what they wrote and where to look at it. And trails finally have real documentation — two new pages covering the workflow and the skill.

---

## v0.33.0

v0.33.0 is the release where the shadow reviewer stops being a Claude-only feature and trails stop being expensive to keep around.

## Your shadow reviewer works with Codex and OpenCode now

The auto-recheck review loop used to arm only for Claude panes. It now arms for Codex and OpenCode too — the framework knows what each agent's composer looks like when it's genuinely ready for input, and each CLI's native permission dialog was measured live so a dialog is never mistaken for review output. The monitors picked up the same knowledge, so an agent sitting on a question gets flagged whichever CLI it's running.

## Turn a review concern straight into a task

The concern picker already let you forward a concern or reject it for good. Now there's a third option: press `t` and the concern becomes its own aitask when you confirm. Good ideas that aren't for right now stop evaporating when you close the picker.

## Trails got lighter and easier to read

`ait trail` now defaults to lite depth — the full evidence-backed document is still there behind `--deep`, but the everyday path is fast. The board's By-Trail view gained a summary pane telling you where the trail stands (`v` expands it full-screen), trails can carry a one-paragraph overview of what they're for, and the detail view now opens on the entry you focused with only the waves, drift and evidence that actually bear on it.

## The docs gate knows what you changed

The `docs_updated` gate used to hand you everything dirty in the tree and let you sort it out. It now attributes the change surface to your task specifically — commit tags, plan scope, and a baseline captured when you claimed the task — and asks you directly about anything it can't place.

## The worktree is cut when you actually need it

Task worktrees used to be created up front, at branch resolution. Now the names get resolved in Step 5 but the fork waits until after you've approved the plan and the drift check has run. Abandon a task at plan time and there's nothing left behind to clean up.

---

## v0.32.0

v0.32.0 is a big one for anyone who lives in the board and the monitors. Columns became something you actually manage, cards learned to group themselves, and the shadow reviewer finally stops repeating objections you've already dismissed.

## Board columns you can actually manage

Press `e` on the board and you get a real Columns dialog — add, rename, recolour, reorder with `Shift+Up`/`Shift+Down`, and merge one column into another in a single move. Column creation also came to minimonitor: when a task prompt pops up, you can send it to an existing column or spin up a brand-new one right there, without ever opening the board.

## Grouped cards

Tasks now carry a `boardgroup` field, and the board renders each group under its own header. Arrow keys step over groups as single units, `x` collapses one, and collapsed state sticks across restarts — it even survives you renaming, merging or deleting the column underneath. Filter the board and each group header tells you how many of its hidden cards matched.

## Reject a concern and it stays rejected

The shadow reviewer's concern picker used to be forward-or-nothing. Now every concern has three states — forward, reject, or leave it — and rejections are remembered per task. Every review producer reads that store before it emits, so the objection you dismissed in round one doesn't come back in round four. There's a viewer for what you've rejected, in case you change your mind.

## The shadow re-reviews on its own

When the followed agent revises its plan, the shadow can now notice and re-run its review by itself. It waits for actual evidence that something changed, debounces across a few ticks, and sits out a cooldown, so it won't fire on a half-drawn screen or a spinner. Each review block is stamped with its round number, so you always know whether you're looking at fresh feedback or last round's.

## You can see what phase an agent is in

Agent cards in both monitors now show the workflow phase of whatever they're following — and whether it's sitting there waiting on you. In minimonitor that shares a single row with gate status, shedding detail gracefully as the pane narrows. The shadow reads the same signal to pick its own default mode instead of asking you first.

## Follow-up tasks say why they exist

Auto-spawned tasks now carry a `followup_kind` — risk mitigation, QA, review finding, docs gap, and so on — set automatically wherever the framework creates a task. Board cards show it as a coloured glyph, group headers roll it up, and `ait ls` will filter on it with `--followup-kind` (or `--no-followup-kind` for genuine new work only).

---

## v0.31.0

If you spend your day on the board, this one is for you. v0.31.0 makes the kanban board feel like a real tool for handling many tasks at once — and quietly fixes a whole class of "it said it worked but it didn't" failures underneath.

## Mark cards and move them in bulk

Hit `Space` on any card to mark it. The checkbox glyph is always visible, so you can see at a glance what's selected, and the selection sticks as you navigate around. Then press `m`, pick a destination column, and every marked task moves at once — with a review dialog first so you can back out.

## The board got noticeably faster

Three things landed together here. Moving a card now rewrites a single file instead of renumbering the whole column, moving a card between columns transplants the widget instead of rebuilding the board, and filtering only touches the columns that actually changed. On a big board, typing in the search box stays smooth and a two-column hop dirties nothing but the card you moved.

## Every shortcut is visible again

Board footers used to hide keys once they ran out of room, which meant half the operations were undiscoverable. The footer now wraps onto multiple rows, and you can cap how many with `footer_max_rows`.

## No more silent successes

A pile of fixes in this release share one theme: things that failed while reporting success. Task-data syncs, stale-lock cleanup, `ait lock list` on an empty branch, and the installer's upgrade step all now tell you what went wrong and what to do about it. Task and plan files are also written atomically, so a concurrent reader never catches a half-written file.

## Risk mitigations can stay in the plan

When planning surfaces a risk mitigation, you no longer have to spin it out as a follow-up task. You can inline it as a pre- or post-phase of the plan you're about to execute, decided one mitigation at a time — and the workflow will stop you from implementing if a blocking mitigation is still unfinished.

---

## v0.30.0

v0.30.0 brings the shadow companion to the full monitor, turns the syncer into a real cross-repo control panel, and adds a pile of triage shortcuts you'll wonder how you lived without.

## The shadow companion, in the full monitor

Everything the minimonitor could do with a shadow agent, the full monitor can now do too — and then some. Your shadow sits in its own column right beside the agent it's watching, with a live preview you can type into. When it raises concerns, you get a badge on the agent's card and a toast the moment they appear; hit `c` to page through them. Spawning is `e` / `E`, same as before, with a guard so you can't accidentally end up with two shadows on one agent.

## Manage every linked repo from the syncer

The syncer grew two new tabs. **Versions** shows you which framework version each of your linked repos is running and upgrades them in place — including a clean handoff when it's upgrading the repo the syncer itself is running from. **Settings** shows how any configuration value resolves across all your repos side by side, and a four-step wizard pushes one setting out to the others. Secrets get masked, writes are atomic, and a type conflict gets reported instead of quietly overwriting what was there.

## Triage that keeps up with you

Agents that have actually finished now show a COMPLETED badge instead of blending in with the merely idle ones — with their own counter and auto-switch filter. Press `space` on any agent to mark it as prioritized, and that mark follows it across every repo you're working in. Press `p` to launch a task by typing its number, and you'll get a heads-up if its dependencies aren't met yet. In the minimonitor, `I` pulls up task info for the agent you're currently following, no matter where your focus is.

## Gates that repair themselves

If your project's gate registry has drifted from the framework's — missing fields, gates that never got a verifier — `ait gates sync-registry` reconciles it for you. It fills in what's missing, reports what genuinely conflicts instead of guessing, and leaves your comments byte-for-byte intact. Nothing is committed on your behalf. And if you pick up a task whose active gate has no verifier configured, you now find out at pick time rather than at the end.

## Know what you forgot to document

The new `/aitask-docs-gap` skill looks at everything that landed since your last release, works out which changes should have shown up in the docs and didn't, and files a single documentation task covering the gaps. This release's own documentation pass came from it.

---

## v0.29.0

v0.29.0 is a big one — two brand-new planning and reporting workflows, a proper setup wizard for chat intake, and Opus 5 / Sonnet 5 wired in as defaults.

## Implementation trails

Big features rarely fit in one task, and figuring out what to do first across a dozen related tasks is a chore you end up redoing every week. `/aitask-trail` does that analysis once and stores the answer: a wave-by-wave implementation plan, backed by evidence from the actual task files, plans, and gate state. It lives as a versioned artifact, so it survives the session — and when the underlying tasks change, the trail tells you it's stale and why. The board picks it up with a new By-Trail view (`z`): waves become columns, each card shows its classification and confidence, and `enter` opens the full narrative.

## Work reports

Someone asks what you shipped this week and you go spelunking through git log. Not anymore. Hit `w` on the board, pick the columns you care about, and `/aitask-work-report` drafts a manager-facing summary: what landed, what's in flight, what's queued. Turn on the projection and it'll estimate a delivery date from your actual recent velocity — with a confidence floor, so it stays quiet when it doesn't have enough data to be honest.

## A real setup wizard for chat intake

Configuring the Discord bug-report intake used to mean hand-editing YAML and guessing at channel IDs. The `ait chatlink` TUI now has a config-check panel showing exactly what's working and what isn't, plus a `w` wizard that walks you through the whole thing. It validates your bot token against Discord live — login, privileged intents, channel visibility, permissions — then fetches your channel members and roles so you pick them from a list instead of pasting snowflake IDs. Get interrupted? It saves a token-free draft and offers to resume.

## Sharper shadow reviews

The shadow companion's implementation review now comes in four tiers — Quick, Basic, Standard, Deep — so you can ask for a hunk-level sanity check or a full adversarial interrogation. Every finding carries a disposition (blocking, follow-up, or informational) and a verdict, and the rules were reworked so a real defect can never be quietly dropped to stay under a cap. If something is omitted, the review has to say so.

## Opus 5 and Sonnet 5

Both are registered for Claude Code. Opus 5 is now the default for the heavy operations — pick, explore, learn, trail, and brainstorm — and Sonnet 5 takes over the lighter ones.

---

## v0.28.0

v0.28.0 is a big one — a whole new way to file bugs from chat, team-wide artifact sharing, Slack support, and zero-config remote access for the mobile companion.

## Report a bug from Discord, get back a ready-to-work task

Drop a bug report in Discord and a sandboxed agent takes it from there: it explores your codebase, asks you clarifying questions right in the thread, and files a structured task when it has what it needs. The agent runs in an isolated Docker container, and you watch the whole thing from the new `ait chatlink` status screen.

## Store and share artifacts with your team

The new `ait artifact` CLI gives you first-class artifacts with stable handles, full version history, and pluggable storage backends. Point it at a shared directory and your whole team resolves the same handles — no more passing build outputs around by hand.

## Slack, not just Discord

Chat-driven workflows now run on Slack too, via a new Socket Mode adapter. Everything you could do from Discord now works from your Slack workspace.

## Reach your workspace from anywhere

`ait applink --auto-tunnel` spins up a Cloudflare Quick Tunnel for you automatically, so your phone can reach the workspace from outside the LAN with zero manual tunnel wrangling. And if you're on a mesh VPN or an unusual network, the new `--advertise-*` flags let you tell the pairing QR exactly what endpoint to hand out.

---

## v0.27.1

A small follow-up release that smooths out cross-repo work and sharpens the shadow companion.

## Better cross-repo task creation

If you work across linked projects, you can now create a child task directly in another repo by pointing `ait create` at both a project and a parent. Project-routed creation also hands back an absolute path to the new task, so downstream tooling always knows exactly where it landed.

## A tidier board

The task board now hides footer actions that don't apply to whatever you've got selected. No more staring at a Commit or Brainstorm button that would just no-op — you only see the moves you can actually make right now.

## The shadow reviews your finished work

The shadow companion already helped interrogate plans before you started; now it can turn the same critical eye on a completed implementation. It reads the task, the plan, and the real diff against your final notes, then pushes back on what it finds — a second opinion right when you're wrapping up.

---

## v0.27.0

v0.27.0 is a big one — task attachments, a real quality-gate framework, and a way to teach the tool new skills all landed in the same release.

## Attach files to your tasks

You can now attach files to any task with the new `ait attach` command. Attachments are stored content-addressed and reference-counted, so the same file shared across tasks is only stored once, and blobs are garbage-collected when nothing points at them anymore — including the tricky cases where you archive or fold a task.

## Quality gates that actually run

Tasks can now declare gates — build, test, lint, risk-evaluation, and even a docs-update gate — that run automatically before a task is allowed to complete. Human approval gates (review, merge) can be signed off out-of-band with `ait gate pass`, and those signatures are bound to the exact code state, so an approval can't be quietly reused against different changes.

## Teach it a new skill

The new `/aitask-learn-skill` command turns almost anything into a reusable skill: point it at a local file, a URL, a repo path, or even a live terminal pane, and it generates a complete skill for you. The shadow companion ties in too — it can now diagnose a followed agent's errors on request and spawn a learner to capture what it's doing.

## A snappier monitor

The monitor got a round of performance work: gate summaries are cached by file modification time instead of being re-read every tick, focus switching does far less redundant rendering, and synchronous tmux calls were pulled out of the refresh path so the UI stays responsive.

---

## v0.26.1

A small but handy maintenance release that smooths out two rough edges.

## Spin Up an Agent, No Task Required

Sometimes you just want a code agent in front of you without ceremony. Hit `e` in the TUI switcher and you get a fresh agent window with nothing attached — pick the agent and model right there and start hacking. Perfect for quick experiments and one-off questions.

## Upgrades That Survive GitHub Rate Limits

If GitHub's API throttled you, `ait upgrade` used to give up with a confusing "No releases found." Now it quietly falls back to git tags and tells you the truth about where you stand, so checking for updates keeps working even when the API doesn't.

---

## v0.26.0

v0.26.0 is a big one — it lands a full gate-driven verification system, brings the mobile companion's live-terminal data plane online, and adds project groups plus a bunch of brainstorm TUI polish.

## Gate orchestration, end to end

Tasks now run their declared verification gates through a real orchestrator that handles retries, parallelism, and even detects when a gate is stuck. You can resume an interrupted task right where it left off with `aitask-resume`, `aitask-pick` surfaces in-flight tasks as resume candidates, and both the board (a new In-Flight view) and the monitor (a compact pass/pending/failed summary) show you gate progress at a glance.

## Your terminals, on your phone

The mobile companion's data plane is here. Applink streams live terminal output to the companion app as compact binary frames — full keyframes, row-level deltas for small changes, and an append fast path that sends only new lines for scrolling logs. A new headless bridge mode (`ait monitor --headless-for-applink`) runs the whole thing without a terminal UI, and a built-in firewall doctor diagnoses and offers to fix LAN issues so pairing just works.

## Project groups

You can now organize your projects into named groups with `ait projects group`. The TUI switcher and stats view gained group-aware navigation so you can cycle by group as well as by session, and there's a dedicated Project Groups tab in settings to assign, rename, and sync them.

## A calmer, sharper brainstorm TUI

The brainstorm TUI got a major layout pass: the list and graph views merged into one Browse tab, operations moved into a unified dialog and a Node Hub overlay, compare became an on-demand overlay, and session and running actions each got their own home. You can now restart or retry a whole operation group from the Running tab, and marked nodes show a clean ☑/☐ checkbox everywhere.

## Hardened mobile security

Applink got a thorough security pass — a TLS 1.2+ floor, per-IP connection and rate caps, input validation on every command verb, secure on-disk permissions, and audit logging — so the convenience of phone access doesn't come at the cost of safety.

---

## v0.25.0

v0.25.0 is a big one — it lands a whole task-gating system, opens the door to the mobile companion app, and introduces an advisory "shadow" agent that watches over your coding agents.

## Task gates that actually drive the workflow

Tasks can now carry named approval checkpoints — gates like *plan approved*, *build verified*, and *merge approved* — recorded in a durable ledger. Once you turn on `record_gates`, those gates aren't just notes: they decide when dependent tasks unblock, hold a task back from archival until everything's green, and let you pick up an in-flight task right where you left off instead of starting over. It's the connective tissue that makes the workflow resumable and dependency-aware.

## Your phone can now talk to your workspace

The new applink WebSocket listener brings up a paired, TLS-secured connection that the mobile companion app connects to over your LAN. Pairing is QR-bootstrapped, and a dedicated Devices screen lets you see what's connected and revoke any device with a keystroke.

## Meet the shadow companion

`/aitask-shadow` is a new advisory sidekick. It reads the terminal output of an agent you're following and — on demand — explains what's happening, helps you answer a prompt it's stuck on, or critically challenges its plan before you commit to it. Launch one straight from the minimonitor with the `e` key, in its own pane next to the agent it's shadowing. It's read-only and advisory by design: it never touches your work, it just makes you a better-informed driver.

## Smoother upgrades

Upgrading no longer clobbers your local model configuration. New seed models are merged in alongside whatever you've customized, so your own entries survive and the new ones simply get appended.

---

## v0.24.0

v0.24.0 is a big one — 49 tasks landed, headlined by a ground-up tmux gateway, a much nicer brainstorm experience, and some quality-of-life wins for keyboard-driven workflows.

## See your proposal while you work

The brainstorm TUI now shows the relevant proposal side-by-side as you configure your next step — in the explore wizard, in module-decompose, with a section minimap and adjustable split ratios. You can hit `Ctrl+Shift+L` to flip the preview into a syntax-highlighted, line-numbered source view. No more bouncing between screens to remember what you were building on.

## Your tmux sessions stop dying

If you've ever had a Wayland compositor restart take your agent sessions down with it, that's fixed. `ait` now runs its sessions on a dedicated, persistent tmux server placed in a systemd user slice, so they survive session teardowns and stay isolated from your everyday tmux. Under the hood this rides on a brand-new tmux gateway that centralizes every tmux call behind one chokepoint — more robust, more consistent, and guarded against regressions.

## Smarter module decomposition

module_decompose got two upgrades you'll feel immediately. There's a new "Review before apply" gate, so you can preview the proposed breakdown — and re-run it with steering notes — before anything lands. And a new "Agent-proposed" mode infers the module set straight from your plan, so you don't have to name every module up front.

## Find any shortcut, fast

Both the shortcut editor and the Settings Shortcuts tab now have a fuzzy filter box. Start typing and the keybinding you want surfaces instantly. App-scope rebinds also take effect on the live keymap right away now, instead of quietly needing a restart.

## A more capable minimonitor

The minimonitor learned two new tricks: `k` to kill the followed agent and `n` to launch its next sibling task, both right from the panel. The followed agent also gets its own dedicated card, separate from the general list, and the companion pane now holds its width when you resize the terminal.

---

## v0.23.1

v0.23.1 is a small housekeeping release that smooths out installs and setup.

## Installs that just re-run cleanly

Running the installer again won't trip over itself anymore. If the global `ait` shim is already in place, setup quietly moves on instead of bailing out — and any stray `packaging/` directory the installer used to leave behind now gets cleaned up on its own.

## Less untracked clutter from generated skills

`ait setup` now lays down the right gitignore rules so the skill variants your tools render locally stay out of your way, while the committed headless prerenders are still tracked. Your `git status` stays clean.

---

## v0.23.0

v0.23.0 is a big one — two major new capabilities land, plus a pile of macOS/portability fixes and UI polish.

## Brainstorm module decomposition

You can now split a brainstorm design into independent module subgraphs and work each one on its own track. Decompose a design into modules, merge or sync them as first-class brainstorm operations, and watch each module's status update live. When a module is ready to build, "Fast-track this module" extracts it into a linked aitask in a single pass.

## Risk evaluation in planning

Planning now sizes up risk along two separate axes — how risky the change is to code health, and how likely it is to actually hit its goal. It records both on the task, proposes mitigation follow-ups (before or after the main work), and automatically re-verifies a plan when one of those mitigations lands.

## Cross-repo planning, straight from explore

`aitask-explore` now notices when your description spans more than one repo and offers to create a cross-repo paired task — no manual wiring, the cross-repo planning flow is inherited automatically.

## A friendlier brainstorm node picker

The node action dialog now shows every operation available on a node, complete with relevance hints, and cascade delete previews exactly which nodes would go with it before you confirm.

## Smoother on macOS

Several BSD/macOS portability crashes in `ait setup` are fixed, the board now validates its Python dependencies at install time (and falls back gracefully when the fast path can't load), and the board no longer auto-refreshes by default — set an interval only if you want it.

---

## v0.22.1

A focused follow-up to v0.22.0's cross-repo release, this one is all about risk-awareness in your task workflow.

## Track risk on your tasks

Tasks can now carry a `risk` level (high/medium/low) plus a list of `risk_mitigation_tasks`. Set them straight from the CLI with `ait update --risk high`, see risk at a glance in `ait ls`, and edit it right in the board TUI. It's a lightweight way to flag the work that needs extra care before it ships.

## Risk evaluation, when you want it

A new opt-in `risk_evaluation` profile key lets you fold a risk-evaluation step into planning. Flip it on per profile or from the settings TUI — it stays out of your way until you ask for it.

---

## v0.22.0

v0.22.0 is a big one — cross-repo dependencies, fully customizable keyboard shortcuts, autonomous manual verification, and Opus 4.8 as the new default.

## Tasks that span multiple repos

You can now wire up dependencies *between* aitasks projects, not just within one. A task in your frontend repo can declare it's blocked by a task in your backend repo using the new `xdeps` fields, and the board, planner, and blocking logic all understand it. Projects are referenced by a logical name you register once — no fragile `../` paths — so cross-repo planning, task creation, and context lookups just work.

## Make every shortcut your own

The TUIs now have a full customizable-shortcuts layer. Don't like a keybinding? Open the in-TUI shortcut editor, remap it, and your override sticks across every TUI. There's also a dedicated Shortcuts tab in the settings TUI for managing them all in one place.

## Manual verification that runs itself

Manual-verification tasks no longer always need you in the loop. Turn on autonomous mode and the agent can run the checks for you — either improvising the verification on the spot or following a pre-built plan you approve. It's configurable per profile, so you decide how hands-off each workflow should be.

## Opus 4.8 is the new default

Claude Opus 4.8 is now registered and promoted to the default model, so new sessions pick it up automatically.

---

## v0.21.1

v0.21.1 is a small patch — a couple of brainstorm/monitor papercuts and a fix for the v0.21.0 release-post pipeline so the next blog post doesn't break.

## Choose-sibling picker in monitor

The monitor TUI's next-task dialog now lets you pick any ready sibling of the current task from a list, with blocked-by-sibling annotations on each row. Mid-family pivots no longer require backing out to the board.

## Brainstorm retry-apply actually retries

The `ctrl+shift+x/y/d` retry-apply bindings in brainstorm were silently doing nothing once their internal tracking set drained — typically right after the original apply ran. They now rescan the worktree for completed agents on every invocation, and surface a clear notify when there's nothing to retry.

## Release-post YAML hardening

`website/new_release_post.sh` now escapes title and description fields before writing the blog frontmatter and runs a Python YAML smoke check after generation, so a release post with inner quotes can't ship a broken page anymore (and the v0.21.0 post is now repaired).

---

## v0.21.0

v0.21.0 is a big one — a foundational refactor of how skills are authored and dispatched, the brainstorm TUI graduating from "experiment" to a real DAG-driven planning workflow, first-class cross-repo project plumbing, and a fresh mobile-companion bridge.

## Profile-aware skill templating

Every aitask skill is now authored once as a `.md.j2` Jinja template and rendered per execution profile, per agent. You stop maintaining four near-duplicate copies of each skill across Claude, Codex, Gemini, and OpenCode; the renderer fans out per-profile variants behind a thin stub. A new `ait skillrun` command lets you launch any agent with any skill at any profile (with `--profile-override` for ad-hoc tweaks and `--dry-run` previews), and the Per-Run profile editor lets you tweak the active profile right from the launch dialog. Saving a profile invalidates the right rendered variants automatically — running agents pick up the new values on next invocation.

## Brainstorm: auto-apply, DAG navigation, and operation detail

Brainstorm sessions now auto-apply agent outputs as they complete — explorer, synthesizer, and detailer all flow straight into the DAG without manual intervention, with `ctrl+shift+x/y/d` retries for the cases that fail. The Graph tab gained full 2D arrow-key navigation, an inline detail pane, `p`/`l` to peek a node's proposal or plan, `x` to pick a compare-with anchor, and clickable nodes. An `A` keybinding offers context-aware Explore / Detail / Patch actions on the focused node, and a new `OperationDetailScreen` (open with `o`) shows the operation overview plus per-agent Input / Output / log tail tabs.

## Cross-repo project registry

`ait projects` is the new home for working across multiple aitasks repos. Register projects to `~/.config/aitasks/projects.yaml` once (`add`), then list them, resolve names to paths, exec into them, prune stale entries, or run an interactive `doctor` to triage broken registrations. The TUI switcher surfaces registered-but-inactive projects with a `(stale)` marker and spawns tmux sessions on demand. `ait create --project <name>` lets you file a task into a cross-repo registry entry without leaving your current workspace.

## Mobile companion bridge

A new `ait applink` TUI generates a QR code carrying a LAN pairing URI for the mobile companion app (built in the sibling `aitasks_mobile` repo). The QR includes hostname and TLS fingerprint so pairing is one-tap. Full protocol design — WebSocket envelope, pairing flow, connection state machine, permission profiles, verb gating — is documented under `aidocs/applink/`.

## Quality-of-life

The monitor TUI finally distinguishes "agent awaiting user input" from "idle" with per-agent prompt-regex detection, surfaces a separate `awaiting` count, and prefers awaiting panes when auto-switching. Codebrowser gained an `E` keybinding to suspend into `$EDITOR` and now surfaces archived tasks that have no code commits with a dim `[no-code]` marker. `ait create` lets you fzf-pick archived task references into a new task's description. The TUI switcher auto-selects the focused agent pane's session when opened from inside monitor.

---

## v0.20.3

v0.20.3 is mostly a documentation release — a big sweep across the website to make it easier to find what you need, install the framework the way you prefer, and discover features that have been there for a while but weren't obvious.

## Linux install pages unified

The three separate install pages for Arch, Debian, and Fedora are gone. There's now a single **Linux** page with per-distro sections, and the Installation index has been reorganized into clear "Operating systems" and "Setup topics" groups. If you've ever bounced between three near-identical pages trying to find your distro, you'll like this.

## Curl-first install, with native packages as the alternative

The home page and installation pages now lead with the curl one-liner — the fastest path to getting `ait` on your machine. Native packages (Homebrew, AUR, .deb, .rpm) are still documented and recommended where they fit, but as the alternative path rather than the headline. Per-platform "Upgrade" sections now correctly point you to `ait upgrade latest` instead of suggesting (misleading) package-manager upgrades.

## A page on updating model lists

There's a new **Updating Model Lists** subpage under Installation that walks you through refreshing the supported-models list for OpenCode and the other agents, plus how to register a single known model. If you've been waiting for a way to keep your local model list current without spelunking through scripts, that's it.

## Maturity labels and mouse-support, everywhere

The sidebar maturity tag cloud now actually reflects reality: 37 doc pages got their maturity tag added or refreshed, with a new `stable` value introduced. And every TUI doc page now calls out **full mouse support** — click to select, scroll to navigate — as an alternative to keyboard. Both features have been in the framework for a while; now you can find them.

## Home page and About page polish

The home-page tour trimmed from five TUI tiles to the three most-used (Board, Code Browser, Monitor), and the About page got a refresh with a slimmer header, updated stats, and centered author/license blocks. Smaller touch-ups across Getting Started, the TUIs index, and the Overview page round out the docs sweep.

---

## v0.20.2

A polish-focused release. The website got a visual makeover, install instructions now match how you actually want to install software, and a couple of nasty bugs got squashed.

## A redesigned home page

The website home page now leads with a split hero — clear pitch on the left, a screenshot of the Board on the right — and gets straight to the point. Below that, a new "Take the tour" mosaic shows off the suite of TUIs (Board, Code Browser, Monitor, Settings, Stats) at a glance, with each tile linking through to the relevant docs. The top feature cards are clickable too, so you can jump straight into the part of the framework that interests you.

## Native installs for every platform

If you're on macOS, you can `brew install beyondeye/aitasks/aitasks`. On Arch, grab it from the AUR. On Debian/Ubuntu, install the `.deb`; on Fedora/Rocky/Alma, install the `.rpm`. The curl-based installer is still there as a fallback (and remains the recommended path on Ubuntu 20.04 / Debian 11 where Python is older), but it's no longer the only option. Each platform has its own install page now, and there's a maintainer-facing reference doc tracking what's stable, what's in progress, and what's next on the packaging roadmap.

## Code browser History screen no longer crashes

If you opened the Code Browser History screen from a cold start, it would crash with a `NoMatches` error before showing anything. Now it doesn't — the screen waits for its panes to mount before trying to populate them.

---

## v0.20.1

A quick maintenance release. The nfpm GitHub Action we relied on for building Debian and RPM packages was deleted upstream, which broke our release pipeline. v0.20.1 swaps it for a direct Docker invocation of the same tool, so .deb and .rpm packages are once again attached to every release.

---

## v0.20.0

v0.20.0 is a big one — a brand new sync TUI, package-manager installs across four ecosystems, an opt-in PyPy fast-path that makes the long-running TUIs noticeably snappier, and a wave of polish across brainstorm.

## Install via your distro's package manager

Aitasks now ships as proper packages on Homebrew, the AUR, Debian/Ubuntu (`.deb`), and Fedora/RHEL (`.rpm`). Each tag triggers a CI workflow that builds, tests, and publishes the appropriate format, so `brew install aitasks`, `yay -S aitasks`, `apt install ./aitasks_*.deb`, and `dnf install ./aitasks-*.rpm` all just work. The `ait` shim itself was extracted to a single canonical file so every package consumes the same binary.

## A dedicated syncer TUI

Run `ait syncer` and you get a live two-row view of your `main` and `aitask-data` branches: ahead/behind counts, recent commits, and the changed paths. One-key actions sync `aitask-data`, pull `main`, and push `main`; if anything fails, an in-TUI escape hatch lets you dispatch a code agent to resolve the conflict. The syncer is wired into the TUI switcher (`y`), surfaces a desync line in monitor/minimonitor, and can auto-launch via `ait ide` if you opt in.

## Opt-in PyPy fast-path

Run `ait setup --with-pypy` once and six long-running TUIs — board, codebrowser, settings, stats, brainstorm, and syncer — auto-route through PyPy 3.11. Startup and refresh are dramatically faster, with no behavior change for non-PyPy users. The `AIT_USE_PYPY` env var lets you override per invocation. Monitor and minimonitor stay on CPython for now (their bottleneck is fork+exec, not Python execution), and the stats TUI stays on CPython because of its `plotext` dependency.

## Fork-free monitor hot path

`ait monitor` and `ait minimonitor` now talk to tmux through a persistent `tmux -C` control client instead of forking a subprocess on every refresh. On a 5-pane benchmark, that's a ~10× speedup and 100% fork elimination. The control channel is supervised: when it fails, the monitor falls back to subprocess and reconnects with bounded backoff, with a status badge in the session bar showing the current state.

## Smarter agent picker and live usage stats

The agent/model picker dialog learned new tricks: cycle through Top, All, and per-agent modes with Shift+Left/Right; rank "Top by recent" using a rolling window so old high-score incumbents stop dominating; and a brand-new "Top by usage" mode shows what you actually use. Powering this is a new live usage hook that records every task completion independently of satisfaction feedback, with a `prev_month` bucket so recent-window views have data immediately on month rollover.

---

## v0.19.2

v0.19.2 is a reliability-focused release for the everyday setup and release workflows. It fixes a few sharp edges around Python environments, tmux setup, macOS docs, and stale task data during changelog generation.

## Python wrappers that actually stay inside the venv

The framework Python launchers now use wrapper scripts instead of symlink chains. That keeps `ait board` and the other Python tools inside the aitasks virtual environment, so packages like Textual, PyYAML, and linkify-it are found reliably after setup.

## Warnings before you build on stale main

After you approve a task plan, aitasks can now check whether `origin/main` moved ahead while your local branch was stale. If the remote commits touch files your plan also targets, you get a stronger warning before implementation starts, which is a much nicer time to stop and re-sync than during final merge.

## Source-tree setup gets the starter tmux config too

If you run `ait setup` directly from a source checkout, the starter tmux configuration prompt now appears correctly. That means developers working from a clone get the same mouse and truecolor-friendly tmux defaults as users running from an installed framework tree.

## macOS terminal guidance is now explicit

There is a new macOS installation page that calls out Apple Terminal's tmux limitations and points users toward truecolor-capable terminal emulators. The main installation and terminal setup pages now link into that guidance, so macOS users see the caveat before wondering why colors or right-click behavior look wrong.

## Changelog generation handles stale task data better

The changelog gather step no longer falls over when a task archive is missing locally. It falls back gracefully, and it now warns when your local task-data branch appears behind the remote so you know to sync before trusting the release notes.

---

## v0.19.1

v0.19.1 is a quick follow-up to v0.19.0 with two reliability fixes you'll appreciate if you contribute to aitasks itself or develop on macOS.

## Releases and changelogs no longer miss remote tasks

If you cut a release while local `main` was a few commits behind `origin/main`, the changelog could silently skip those tasks and the release tag could land on stale code. The release script and the `/aitask-changelog` skill now fetch and offer to pull before doing anything destructive, so you can run them confidently from any clone.

## macOS test suite is back at parity with Linux

Two long-standing portability bugs in the bash test suite have been fixed — one around BSD `sed -i` in archive-overbreadth tests, and one where macOS' tmpdir resolution made a multi-session test compare paths that should have matched. If you develop aitasks on macOS, the portability-related failures are gone.

---

## v0.19.0

v0.19.0 is mostly an infrastructure release — the Python venv story, `ait setup` on a fresh clone, and brainstorm stability all got a lot of attention. There's also a new audit-wrappers skill that closes a recurring drift class.

## A modern Python venv that installs itself

`ait setup` now requires Python ≥3.11 and will auto-install a modern interpreter for you when the system Python is too old — Homebrew on macOS, uv-managed builds on Linux. Once installed, all aitasks scripts resolve through a single helper (`lib/python_resolve.sh`) and a scoped `~/.aitask/bin` symlink, so the framework picks up the right interpreter without ever touching your shell rc files. If you've been getting "Python too old" failures on Debian or older macOS, this just works now.

## `ait setup` on a fresh clone, polished end-to-end

A whole cluster of paper-cuts in the `ait setup` flow are gone. The task-ID counter now scans the data branch on a fresh clone, so you no longer get duplicate IDs like `t1` colliding with existing tasks. `.gitignore` edits are auto-committed instead of being left dirty in your working tree, and the trailing-slash entries (`aitasks/`, `aiplans/`) that didn't actually match the data-branch symlinks are migrated to the bare form (`aitasks`, `aiplans`) so `git status` stays clean. There's also a new opt-in starter `~/.tmux.conf` for first-time tmux users, and the docs now explain the post-clone setup step explicitly.

## Brainstorm: fewer crashes, more visibility

The brainstorm TUI got a stack of fixes. Agents launched into tmux now record the actual agent PID so the Status tab stops claiming "PID dead" for a running agent. Initializer/explorer/synthesizer outputs missing `created_at` are auto-filled instead of crashing with a parse error. The agent-command screen no longer crashes on Textual ≥8.0 when you open the session/window selector, and the section minimap inside the node-detail modal is crash-free with the section jump landing on the correct row. As a bonus, each running agent now shows a 10-character progress bar in the Status tab.

## Cross-PC lock warnings

If you `ait pick` a task that's already locked by *you* on a different machine, the workflow now prompts you instead of silently re-claiming. This was the most common way to lose half-committed work when bouncing between a laptop and a workstation — now you see a "this is locked on `<other-host>`" warning and can choose whether to take it over or pick a different task.

## New skill: aitask-audit-wrappers

Adding a new skill or helper script used to mean hand-editing four parallel wrapper trees (claude/gemini/codex/opencode) and five permission-touchpoint files. The new `aitask-audit-wrappers` skill audits and ports both layers automatically — wrapper drift across agent trees and helper-script whitelist gaps across runtime/seed configs are now a one-command fix.

---

## v0.18.3

v0.18.3 is mostly a brainstorm release — the TUI got a lot more transparent and a lot more resilient when things flake out. The agent-crew state machine also took a small but breaking turn.

## Brainstorm agents run interactive by default

Every brainstorm agent type — initializer, detailer, explorer, comparator, synthesizer, patcher — now launches in a tmux pane by default instead of headless. You can watch each agent work and step in if you need to, without having to override `launch_mode` in `codeagent_config.json`. There's also a new dim-cycling activity indicator next to the initializer banner and the Status tab that flashes on each poll, so you can tell the agent is alive even when nothing visible has changed.

## Brainstorm sessions that don't get stuck

A handful of failure modes that used to leave brainstorm sessions silently broken are now recoverable. If `ait brainstorm` initializer fails, you get a scrollable error modal with the captured stderr/stdout and a "Delete branch & retry" action that handles the common stale-crew-branch case for you. `ait brainstorm delete` now actually cleans up its stale branches so the next `init` doesn't fail with "branch already exists". And the TUI no longer spuriously prompts you to apply changes on session load before the initializer has actually finished writing them.

## MissedHeartbeat is gone (and that means a small migration)

The `MissedHeartbeat` agent status that shipped in v0.18.2 has been removed. Heartbeat freshness is now decoupled from terminal status entirely — stale heartbeats no longer mutate `_status.yaml`; if you want to know whether an agent is alive, call `get_stale_agents()` or `check_agent_alive()`. **If you have crews in-flight from v0.18.2, run `ait crew cleanup --crew <id>` before resuming work** — the trimmed state machine will reject any `MissedHeartbeat` values written under the old runner.

## A friendlier `install.sh` and a hardened review prompt

`install.sh` now offers an interactive overwrite prompt when it detects an existing install in a TTY, and the non-TTY error message spells out all three recovery paths inline (`ait upgrade latest`, `bash -s -- --force`, `bash install.sh --force`) instead of leaving you to find them in the docs. On the workflow side, the Step 8 user-review prompt is now non-skippable across auto-mode and execution-profile overrides, and the workflow now offers to spin off a follow-up task for any upstream defects you flagged while patching.

---

## v0.18.2

v0.18.2 is mostly a polish release for multi-session — stats picks up every session you've got, and the monitor finally stops mixing up which project a foreign-session agent belongs to. Agent crews and brainstorm sessions also got a lot more forgiving when something flakes.

## Multi-session stats in the TUI

The `ait stats` TUI now picks up every aitasks session on your machine. A new Session panel on the left lets you cycle between them with `←` / `→` or click to jump to one. There's also a new `sessions` preset with a grouped bar chart comparing today / 7-day / 30-day activity across all of them — useful for getting a single read on where your time has been going.

## Monitor and minimonitor handle cross-session agents correctly

Previously the monitor and minimonitor TUIs would resolve task data, log paths, and "next sibling" picks against the local project even when the focused agent was running in a different aitasks session. They now route everything through the foreign session's project root, so logs open the right file and pick-next launches land in the right repo.

## Agent crews that recover instead of erroring out

Agent crews now have a new MissedHeartbeat state for transient stalls. If an agent skips a heartbeat, it goes to MissedHeartbeat first instead of straight to Error, and it'll quietly recover back to Running if the heartbeat resumes within the grace window. Errored agents can also be moved to Completed without a force override, so cleaning up after a flaky run no longer means digging into status files.

## Brainstorm sessions that heal themselves

If the initializer apply fails partway through (em-dashes in YAML were a recurring culprit), the brainstorm TUI now shows a banner instead of getting stuck, retries automatically every 30 seconds and on each reopen, and exposes `ctrl+r` for an immediate manual retry. Behind the scenes the YAML loader auto-quotes problematic scalars, and a new `ait brainstorm apply-initializer <id>` CLI gives you a clean way to recover any session that's still stuck from before this release.

---

## v0.18.1

v0.18.1 is a polish-and-fix release. The headline changes are a faster manual-verification flow, a new issue-type filter in the board, and a fix for branch-mode upgrades that were silently leaving framework files uncommitted.

## Triage manual-verification checklists in batches

Manual-verification tasks used to walk you through items one at a time. Now the skill re-renders the whole numbered checklist with state markers on every turn, and you can answer in batch through the Other field — `1 pass, 3 defer, 5 skip not applicable` lands four state changes in a single response. The single-item Pass/Fail/Skip/Defer prompt is still there for the items that actually need careful thought.

## Filter the board by issue type

The board TUI gains a new `t` view mode. Hit `t` and you get a multi-select dialog of every issue type — `feature`, `bug`, `refactor`, and the rest — pick the ones you care about, and the board narrows to those. Picks persist per project, and a summary line under the view selector tells you what's active. Pressing `t` again reopens the picker if you want to adjust.

## `ait upgrade` actually upgrades branch-mode setups now

If your project uses a separate `aitask-data` branch (the default for new setups), `ait upgrade` was silently skipping the commit of framework files — so your `.aitask-scripts/` and `.claude/` would update on disk but never make it into git. v0.18.1 fixes the symlink-handling bug at the root and adds a dedicated commit pass for the data branch's `aitasks/metadata/` and `aireviewguides/`.

## Setup tells you when there's no remote

Running `ait setup` on a repo without an `origin` remote used to silently configure branch-tracked features that quietly won't sync anywhere. Now setup pauses, explains exactly which features need a remote to work, and waits for you to acknowledge before continuing. Bonus: lock operations now distinguish "the lock branch doesn't exist on origin" from "I can't reach origin right now," so transient network blips no longer look like missing infrastructure.

---

## v0.18.0

v0.18.0 is the multi-session release. If you keep two or three aitasks projects open in separate tmux sessions, every TUI now sees them all at once instead of pretending only the current session exists.

## Your monitor and minimonitor now see every project at once

Both `ait monitor` and `ait minimonitor` now aggregate code-agent panes across every tmux session rooted in an aitasks project. No more switching sessions just to check whether the other project's agent finished — it's all one list, grouped by session under divider rows. Tap `M` in either TUI to flip back to single-session view if you want it.

## The TUI switcher teleports across sessions

The `j` switcher overlay now lists every aitasks session that's running, not just the one you're attached to. Use `←` / `→` to cycle between them, and pressing `Enter` on a TUI row (or hitting any shortcut key) will teleport tmux to that session automatically. Cross-project navigation without leaving the keyboard.

## `ait install` is now `ait upgrade`

Framework updates are now invoked with `ait upgrade` — the name `install` was lying about what it did once your project was already set up. `ait install` still works but prints a deprecation notice. While renaming, we also fixed a packaging bug that was silently omitting shared skills (`task-workflow`, `ait-git`, `user-file-select`) from release tarballs — a long-standing quiet regression now sealed up.

## Per-project tmux launch memory

The agent launch dialog used to remember the last-used tmux session and window globally — so opening project A after using project B gave you project B's session name pre-filled. Now the memory is per-project, and the dialog respects any `default_tmux_window` the caller passes in.

## `gpt-5.5` for codex and opencode

`gpt-5.5` is selectable for the codex agent directly and for the opencode agent via the OpenAI and OpenCode providers.

---

## v0.17.3

v0.17.3 is a small bug-fix release — three quality-of-life fixes aimed at people running the framework across multiple projects or starting fresh ones.

## Task IDs now start at 1

New projects used to begin at t10 because of a buffer that made room for future renumbering. The buffer is gone: `--peek` returns 1, the first `ait claim` returns 1, and fresh projects finally look the way most people expect them to.

## Tmux targeting no longer confuses sibling projects

If you had two aitasks sessions with overlapping name prefixes (e.g. `myproject` and `myproject-old`), a handful of tmux calls could silently target the wrong one because tmux falls back to prefix matching. Every session-denominated tmux command now goes through a helper that forces exact-match targeting, so cross-project bleed-through is no longer possible.

## `ait setup` adds `__pycache__/` to `.gitignore`

Python cache directories used to show up in `git status` after your first board or TUI run. `ait setup` now appends a `__pycache__/` rule to your project's `.gitignore` (or creates the file if missing) and folds it into the same approval-gated framework commit as the rest of the scaffolding.

---

## v0.17.2

v0.17.2 is mostly a stabilization release — a new way to kick off a brainstorm session, plus a handful of install and test-scaffolding fixes that have been biting people trying out the framework for the first time.

## Import a proposal when you start a brainstorm

When you run `ait brainstorm <N>` on a fresh task, the init modal now gives you three choices: Blank, Import Proposal…, or Cancel. Picking Import opens a markdown file picker (filtered to `.md` / `.markdown`), runs an initializer agent over the file you chose, and applies its output to seed the first brainstorm node — so you can bring an existing design doc or proposal straight into the tree instead of starting from scratch.

## Fresh installs actually work now

`install.sh` was shipping without `project_config.yaml` from the seed files, so the very first `ait` run on a new project could trip over missing config. That's fixed. Framework-update commits also no longer get truncated at the 20th file, which is what a lot of people were hitting after `ait update` against bigger trees.

---

## v0.17.1

v0.17.1 is a small but focused release: you can now bring your own proposal into the brainstorm engine, lazygit gets a dashboard companion, and `ait setup` is noticeably more trustworthy.

## Import proposals straight into brainstorm

If you already have a markdown spec for a feature, you no longer have to paste it into a blank brainstorm session by hand. `ait brainstorm init --proposal-file my_proposal.md` now hands the file to a new initializer agent that reformats it into the brainstorm node format — structured sections, dimension metadata, the whole shape — then auto-starts the crew runner so you can jump straight into the interactive flow.

## Lazygit with a built-in dashboard

Launch `git` from the TUI switcher and you'll get a minimonitor companion pane next to lazygit, just like the `create` and `explore` flows. The cleanup is smart about it: if you split off a shell or a codeagent into the same window, the companion sticks around when lazygit exits so your other work isn't interrupted. Close every pane and the window tears itself down cleanly.

## `ait setup` that tells you what's going on

`ait setup` in a fresh project is now a lot more honest. It installs `AGENTS.md` alongside `CLAUDE.md` and `GEMINI.md`, asks for a default tmux session name, and shows a visible three-line banner before committing framework files (with captured git errors so silent failures no longer hide). Config writes go through symlinks instead of replacing the inode, and every write is verified afterward — so if something didn't land, you get a warning pointing at the problem instead of an empty config field.

---

## v0.17.0

v0.17.0 is a workflow-and-UX release: a brand-new manual-verification loop, a full interactive stats TUI, section-aware navigation across three TUIs, and a ground-up rewrite of the website and landing page.

## Manual verification workflow

Some things you just can't test with a bash assertion — you have to load the TUI, click through it, and see whether the row reorders. v0.17.0 gives those checks a proper home: mark a task with `issue_type: manual_verification`, list the items to verify, and `/aitask-pick` walks you through a Pass / Fail / Skip / Defer loop for each one. Failures become linked bug-fix follow-ups automatically, deferred items carry over into a fresh task on archival, and the archival gate makes sure you can't forget half-finished verification runs.

## Stats TUI

`ait stats --plot` is gone. In its place, `ait stats-tui` (or just `t` from the TUI switcher) gives you twelve live stats panes across Overview, Labels, Agents, and Velocity categories — counters, charts, heatmaps, and ranked tables of your most-run operations. An inline layout picker lets you swap between presets or build your own, and layout choices persist to your user-level config without ever touching the shared project config.

## Shared section viewer across TUIs

The structured section markers that shipped in v0.16.1 for brainstorming are now a first-class navigation tool everywhere. Open a plan in the codebrowser, the Brainstorm node-detail modal, or the board's task-detail screen, and you get a minimap of sections you can click to jump to — or press `V` to pop the whole thing fullscreen with keyboard navigation. Long plans stop being a scroll-wall.

## Docs and website overhaul

The landing page, the overview, the README, and a new 12-page Concepts section have all been rewritten around a single framing: aitasks is an agentic IDE that lives in your terminal. On top of that, a systemic consistency sweep caught drift in the TUIs, Skills, Workflows, Concepts, and Commands sections, and every docs page now carries `maturity` and `depth` badges so you can see at a glance whether a feature is experimental or stable and whether a page is main-concept, intermediate, or advanced.

---

## v0.16.1

v0.16.1 ships with Claude Opus 4.7 as the new default and a pile of codebrowser TUI upgrades. Structured brainstorming lands too — you can now zoom brainstorm operations in on individual sections of a plan.

## Claude Opus 4.7 is now the default

Opus 4.7 is registered in two variants — standard and 1M context — and the 1M variant is the new default for pick, explore, and all brainstorm ops. If you want the standard variant or need to swap models later, the new `aitask-add-model` skill registers models and promotes them to defaults with a single command, including dry-run diffs so you can see exactly what it will change.

## Fuzzy file search in the codebrowser

The codebrowser gets a proper fuzzy file search box — just start typing part of a filename and it scores matches with a recursive multi-alignment algorithm borrowed from toad. No more hunting through the file tree.

## Structured brainstorming

Brainstorm plans and proposals now carry structured section markers, and the brainstorm TUI wizard has a new step that lets you pick which sections to explore, compare, detail, or patch. You can refine one part of a design without re-running the whole agent over the entire document.

## Codebrowser polish

Lots of small-but-nice codebrowser improvements: `c` copies the current file path, `w` toggles word wrap, `R` refreshes the file tree against the current tracked-file set, and the `n` shortcut (create task from selection) now works even with no file selected. Launching `ait create` from the board, codebrowser, or TUI switcher also spawns a minimonitor companion pane next to the new window automatically.

## Killable brainstorm sessions

The brainstorm TUI finally grows a "Delete" operation with a double-confirmation modal. Stale sessions are no longer permanent.

---

## v0.16.0

v0.16.0 is a big one — 46 tasks landed, headlined by interactive agents you can actually watch, a file-references system that ties tasks to specific lines of code, and smarter plan verification that stops duplicated work across agents.

## Interactive agent launch mode

You can now run agentcrew agents in `interactive` mode instead of headless, which means they spawn inside a tmux window you can attach to and watch live. Flip the mode per-agent from the brainstorm wizard, from the Status tab with `e`, or via the new `ait crew setmode` CLI — each agent type ships with a sensible default that you can override in the Settings TUI.

## File references on tasks

Tasks can now carry a `file_references` list pointing at specific files and line ranges like `foo.py:10-20^30-40`. Open the codebrowser, select a block, press `n`, and a new task is created pre-seeded with that exact range. If the new task overlaps with an existing pending task's file refs, you'll get offered an auto-merge. The board's task-detail modal shows these refs as a clickable row that jumps straight back into the codebrowser at the right line.

## Plan verification tracking

Plans now record which agents have verified them against the current codebase. Combined with the new `plan_verification_required` and `plan_verification_stale_after_hours` profile keys, a pick can skip re-verification when another agent validated the plan recently — no more repeating the same work across agent runs.

## ANSI log viewer and task restart

A new `ait crew logview` TUI tails agent log files with ANSI color rendering, live search, and a raw-mode toggle. Press `L` from the brainstorm Status tab or monitor to open it for the focused agent. And when an agent goes off the rails, `R` on an idle pane in `ait monitor` now kills the window and restarts the task cleanly.

## Monitor preview that actually stays put

The monitor preview remembers where you scrolled on each pane, freezes with a `PAUSED` badge when you scroll up from the tail, and re-engages with `t`. Tmux refreshes run async now, so arrow keys don't get eaten by refresh ticks and the whole TUI stays responsive even with a lot of agents.

---

## v0.15.1

A quick follow-up to v0.15.0 with one notable feature, a shim fix, and the final piece of the TUI switcher docs.

## Scroll back through your agent's output

The monitor preview has been pretty tight until now — you saw the last few lines and that was it. v0.15.1 gives it real scrollback: mouse-wheel through the last 200 lines, toggle a scrollbar with `b`, or cycle to an XL preset that fills the whole terminal. It still follows the tail automatically, so you only lose the auto-scroll when you actually scroll up to read something.

## `ait ide` from a fresh shell just works

If you ever ran `ait ide` and got a confusing "shim loop" error, that was the global shim leaking its recursion guard into the project-local `ait` it handed off to. That's fixed now. If you installed the shim before this release, re-run `ait setup` once to regenerate it — then it's a one-time thing and you're done.

## TUI switcher, now documented

The `j` TUI switcher shipped a few versions ago but the docs didn't catch up until now. There's a new overview page listing all the TUIs you can jump between, and the board, codebrowser, and settings how-tos each explain how `j` fits into their workflow. The monitor footer also got a small rename — "Jump TUI" is now "TUI switcher", which is what everyone was calling it anyway.

---

## v0.15.0

v0.15.0 is a big release centered on live tmux monitoring. Running several code agents in parallel is now a first-class experience, with two new monitor TUIs, a one-keystroke TUI switcher, and a single `ait ide` command to get everything going.

## One-step startup with `ait ide`

Spinning up your workspace used to take four steps: open a terminal, `cd` into the project, start tmux, then start the monitor. Now it's just `ait ide`. The new command creates (or attaches to) your project's tmux session and opens a monitor window for you — whether you're running it fresh outside tmux, inside an existing session, or on a second terminal to get another view of the same workspace.

## Live monitor TUI for agent panes

`ait monitor` is a full-screen dashboard showing every tmux code-agent pane in your session with a live preview of what each one is doing. You can forward keystrokes straight into a paused agent, kill a runaway session with `k`, pull up task context with `i`, and flip auto-switch on to let the dashboard follow whichever agent needs attention next. Preview size cycles between S/M/L so you can balance overview and detail.

## Minimonitor side panel

Every time you launch an agent, a compact minimonitor now auto-spawns right beside it as a side panel. It lists the agents running in the same window, and two bindings do the heavy lifting: Tab jumps tmux focus to the agent pane next to you, and Enter sends an Enter keystroke to that sibling pane — perfect for unsticking a paused Claude without leaving your current context.

## Jump anywhere with `j`

A new TUI switcher (`j` from any dashboard) gives you a single keystroke to hop between the board, monitor, codebrowser, settings, brainstorm, and your running code agents. It also picks up your configured git TUI (lazygit, gitui, or tig) automatically, with inline key hints showing you the one-letter shortcut for each destination.

## Pick-as-you-go workflows

Several small-but-nice workflow additions land together: press `n` in the monitor to pick the next ready sibling (or first ready child) and close out the finished agent, press `N` in the board to rename a task with a clean git commit, and hit `(A)gent` in the launch dialog to override the model for a single run without touching your defaults.

---

## v0.14.0

v0.14.0 is a big one — headlined by a full history browser, process monitoring, and a unified tmux-aware launch dialog across all TUIs.

## Browse Your Completed Tasks

The codebrowser now has a history screen (press `h`) that lets you browse every archived task. Search and filter by labels, read the full task details and implementation plans, navigate to sibling tasks, and jump straight to the source files that were changed. It's the fastest way to understand why code looks the way it does.

## Process Monitoring and Hard Kill

Both the AgentCrew dashboard and brainstorm TUI now show running agent processes with resource stats. If an agent is stuck, you can pause, kill, or hard-kill it right from the UI — no more hunting for PIDs in a terminal.

## Unified Launch Dialog with tmux Support

Every agent launch action — pick, create, explain, QA — now goes through a shared dialog with Direct and tmux tabs. Configure your preferred tmux session and split settings once in the new Tmux settings tab, and every launch respects them.

## QA Agent from History

Added `qa` as a first-class codeagent operation. Press `a` in the history screen to launch a QA agent for any completed task, or press `H` in the codebrowser to jump directly from an annotated line to its task history.

## Archives Are Now Zstandard

The entire archive system has been migrated from tar.gz to tar.zst. Compression and decompression are noticeably faster, and all existing tar.gz archives are still readable. Run `ait migrate-archives` to convert your repo.

---

## v0.13.0

v0.13.0 is a big one — the diff viewer is fully operational, brainstorming has its own TUI, and there's a dedicated QA skill so you stop forgetting to write tests.

## Diff Viewer TUI

You can now visually compare implementation plans side-by-side (or interleaved) with `ait diffviewer`. It supports classical line-by-line diffs and structural section-aware diffs, word-level highlighting so you can spot exactly what changed within a line, markdown syntax coloring, and a unified mode for comparing multiple plans at once. There's even a merge screen where you can cherry-pick individual hunks from one plan into another.

## Brainstorm Engine & TUI

The brainstorm system is taking shape. You can initialize a brainstorm session for any task, and it creates a DAG of exploration nodes — each produced by a specialized agent (explorer, comparator, synthesizer, detailer, patcher). The TUI gives you a dashboard with node details, an ASCII art DAG graph, a dimension comparison matrix, and a wizard for launching new brainstorm operations. Still a work in progress, but the foundation is solid.

## Standalone QA Skill

`/aitask-qa` replaces the old embedded test-followup step with something much more capable. It analyzes your changes, identifies test coverage gaps, optionally runs your test suite, and produces a health score. Three tiers — quick, standard, and exhaustive — let you choose how deep to go. It can even create follow-up tasks for missing test coverage automatically.

## Default Execution Profiles

Tired of picking the same profile every time you run `/aitask-pick`? You can now set default profiles per skill in your project config, and override them with `--profile` on any command. The settings TUI has a nice per-skill picker for it too.

## Numbered Archives

The archive system got a major overhaul under the hood. Instead of one giant `old.tar.gz` that grows forever, tasks are now stored in numbered per-range archives. Lookups are O(1) instead of scanning the entire archive, and parallel archiving is safe. The migration is transparent — old archives still work.

---

## v0.12.2

A quick patch release focused on macOS compatibility.

## macOS Compatibility Fix

If you're running aitasks on macOS, the codebrowser Python files now include future annotations so they work correctly with the system Python version. A small fix, but one less thing to worry about when setting up on a Mac.

---

## v0.12.1

A smaller release this time with two quality-of-life improvements — one for the board UI and one under the hood for agent reliability.

## View Implementation Plans Right in the Board

You can now toggle between viewing a task and its implementation plan directly in the TUI board detail screen. Hit `v` to switch views — the border turns orange so you always know which file you're looking at. Editing is context-aware too, so pressing edit while viewing a plan opens the plan file, not the task.

## More Reliable Satisfaction Feedback

The satisfaction feedback procedure that agents follow after completing tasks has been simplified from a 3-file chain down to a single script call with `--agent` and `--cli-id` flags. This means agents are far less likely to get lost or hallucinate script names when wrapping up tasks in long conversations.

---

## v0.12.0

v0.12.0 brings multi-agent orchestration and the ability to undo any task you've ever completed. Two big additions that change how you work with aitasks.

## AgentCrew: Run Multiple Agents in Parallel

You can now decompose a large task into subtasks and have multiple AI agents work on them simultaneously — each in its own git worktree. `ait crew init` sets up the session, `ait crew addwork` assigns subtasks with dependencies, and `ait crew runner` handles the rest: launching agents in the right order, monitoring heartbeats, and managing concurrency. There's even a full TUI dashboard (`ait crew dashboard`) so you can watch everything happen in real time.

## Revert Any Completed Task

Made a change three weeks ago that turned out to be a bad idea? `/aitask-revert` analyzes the commits, files, and code areas touched by any task, then lets you choose a complete or partial revert. For parent tasks with children, you can even pick which child tasks to keep and which to undo. The skill creates a fully-documented revert task with all the context an agent needs to safely roll back the changes.

## Smarter Contribution Management

The contribution workflow got several quality-of-life improvements: `list-issues` and `check-imported` subcommands let you query what's pending and what's already been pulled in, several crash-causing pipefail bugs are fixed, and the website now properly lists all three contribution skills in one place.

## Board TUI: Delete and Archive Obsolete Tasks

The board now has a unified Delete/Archive flow for child tasks that have become obsolete. It checks dependencies, warns you about tasks that depend on the one you're removing, and marks archived tasks as "superseded" so you know why they were shelved.

---

## v0.11.0

v0.11.0 is a big one — it introduces a complete contribution management pipeline, a satisfaction feedback system that tracks how well each AI model performs, and a bunch of board and settings TUI improvements.

## Contribution Pipeline

You can now receive external contributions as GitHub/GitLab/Bitbucket issues and have them automatically checked for overlap with your existing tasks. CI/CD templates handle the automation, and a new contribution review skill walks you through analyzing, merging, and importing contributions. You can even merge multiple related issues into a single task or update an existing task with new contribution content.

## Satisfaction Feedback & Verified Scores

Every task completion can now optionally ask you to rate how well the AI did. These ratings feed into per-model verified scores tracked across time windows — all-time, monthly, and weekly. The settings TUI shows you which models perform best for which operations, and `ait stats` now includes verified model rankings with bar chart visualizations. Over time, this helps you pick the right model for the job.

## Explain Context

The explain feature now gathers historical task context automatically. When you ask for an explanation of a file, it pulls in relevant past tasks and plans to give you richer context about why the code looks the way it does.

## Board TUI Polish

The board got several quality-of-life improvements: a pick command dialog that works cleanly in tmux/terminal multiplexers, keyboard shortcuts on all task detail buttons, and better integration with the pick workflow.

---

## v0.10.0

v0.10.0 brings a major new contribution workflow, smarter commit attribution, and a bunch of quality-of-life improvements across the board.

## Contribute Back Without Forking

The new `/aitask-contribute` command lets you open structured issues against upstream repositories directly from your local changes — no fork required. It works with GitHub, GitLab, and Bitbucket, and even parses contributor metadata when issues are imported back. If your project defines `code_areas.yaml`, you get hierarchical area drill-down to scope your contributions precisely.

## Code Agent Commit Attribution

Commit messages now automatically include accurate code-agent and model attribution. Whether you're using Claude Code, Codex CLI, Gemini CLI, or OpenCode, the `Co-Authored-By` trailer reflects the actual agent and model that wrote the code. You can customize the coauthor email domain via `project_config.yaml`.

## Code Agent and Model Statistics

`ait stats` now tracks which code agents and LLM models are doing the work. You get breakdowns by agent, by model, weekly trend tables, and four new plot histograms. Great for understanding how your team's AI tooling usage evolves over time.

## Code Area Maps

A new `code_areas.yaml` file lets you define your project's structure, and the `/aitask-contribute` workflow now supports both framework-level and project-level contributions with automatic codemap generation and area drill-down.

## Python Codemap Scanner

The codemap scanning engine has been rewritten from bash to Python, bringing better performance and new filtering options like `--include-framework-dirs` and `--ignore-file`.

---

## v0.9.0

v0.9.0 is a big one — full Gemini CLI and OpenCode support, a cleaner directory layout, and several workflow fixes that make multi-agent development smoother.

## Gemini CLI and OpenCode Are First-Class Citizens

Both Gemini CLI and OpenCode now have complete skill and command wrapper sets, matching what Claude Code and Codex CLI already had. Run `ait setup` in any project and the framework automatically detects which agents you have installed, configuring each one with the right skills, permissions, and instructions. Gemini CLI commands also moved to TOML format with automatic permission policy merging, so setup is truly hands-off.

## Model Discovery and Status Tracking

The new `ait opencode-models` command scans your OpenCode installation to discover available models and catalog them with provider-prefixed identifiers. Models can now carry an active/unavailable status — unavailable ones are dimmed in the settings TUI and excluded from the model picker, so you never accidentally select a model that's gone offline.

## Directory Rename: aiscripts to .aitask-scripts

The framework's internal scripts directory has been renamed from `aiscripts/` to `.aitask-scripts/`, keeping implementation details hidden as a dotfile. All documentation, skills, tests, and configs have been updated to match. If you have custom scripts referencing the old path, they'll need a quick update.

## Workflow Fixes

Parent tasks no longer get stuck in a locked state after creating child tasks. Child task planning checkpoints work correctly now, and agent attribution properly records which code agent did the work instead of defaulting to "claude". Small fixes, but they add up to a noticeably smoother experience when working with task hierarchies.

---

## v0.8.3

v0.8.3 is a stability and polish release focused on making Codex CLI integration rock-solid and improving the stats experience.

## Python-powered Stats with Charts

The `ait stats` command has been rewritten in Python, making it noticeably faster. Even better, you can now get visual charts right in your terminal with `--plot` — just enable the optional `plotext` dependency during `ait setup`.

## Codex CLI Gets Proper Guardrails

If you're using Codex CLI with aitasks, interactive skills now properly require plan mode before running. No more cryptic failures when Codex tries to prompt you mid-execution. We also fixed broken YAML in skill definitions and added agent attribution tracking across all remote/async workflows.

## Safer Task Ownership

Before diving into implementation, the workflow now double-checks that you actually own the task — both the status and the assigned_to field. This prevents the frustrating scenario where two agents accidentally work on the same task.

---

## v0.8.2

v0.8.2 brings Codex CLI into the aitasks family — if you use OpenAI's Codex CLI, your aitask skills now work there too.

## Codex CLI Support

All 17 aitask skills now have Codex CLI wrappers. Run them with `$skill-name` syntax just like you would in Claude Code. A shared tool mapping file handles the translation between Claude Code and Codex CLI conventions, so skills behave consistently across both agents.

## Unified Install Pipeline

Running `ait setup` now automatically detects which AI code agents you have installed and configures each one. Codex CLI gets its skills, config, and instructions assembled from a layered seed system. A new marker-based system (`>>>aitasks`/`<<<aitasks`) makes instruction injection idempotent — your existing config files stay clean, and aitasks content is neatly delimited and replaceable.

## macOS Compatibility

A sweep of all 33 bash tests on macOS caught and fixed a real symlink path bug in `ait setup` plus several stale test assertions. If you ran into issues with `ait setup` in macOS temp directories, this release fixes it.

---

## v0.8.1

A small but important patch release fixing usability issues when working without a git remote and cleaning up the auto-update experience.

## Works Without a Remote

You can now use `ait create` and task locking in repositories that don't have a remote configured yet. The task ID counter runs locally and seamlessly upgrades to the remote-based atomic counter the moment you add a remote — no manual steps needed.

## Smarter Update Checks

The auto-update notification no longer suggests "upgrading" to an older version. Version comparisons now use proper semver ordering instead of string comparison, so you'll only see update prompts when there's actually a newer release available.

---

## v0.8.0

v0.8.0 is a big one — three major features that change how you work with aitasks day-to-day, plus a ton of polish across the board.

## Pull Request Import Pipeline

You can now import pull requests directly as aitasks. Run `ait primport` and point it at a PR from GitHub, GitLab, or Bitbucket — it creates a structured task with the PR metadata, contributor info, and a ready-to-go implementation plan. When you're done and archive the task, the original PR gets closed automatically. Contributor attribution flows through to your commits too, so the original author gets credit.

## Settings TUI

No more hand-editing JSON config files. The new `ait settings` command opens a full terminal UI where you can manage profiles, board settings, model configurations, and more — all in one place. It supports layered configuration (project vs. user), export/import, and even shows verification scores for AI models so you know which ones have been tested.

## Code Agent Wrapper

aitasks now works with any AI code agent, not just Claude Code. The new `ait codeagent` command is a universal entry point that routes to whichever agent you've configured — Claude Code, Gemini CLI, Codex CLI, or others. The board and settings TUIs use it automatically, and the new `implemented_with` frontmatter field tracks which agent built each task.

## Board View Modes

The board now has All/Git/Implementing view filters so you can quickly focus on what matters — tasks with uncommitted changes, tasks currently being worked on, or everything at once. The search placeholder even updates to tell you what you're filtering by.

## Refresh Models Skill

Keeping model configs up to date used to be manual. The new `/aitask-refresh-code-models` skill researches the latest AI code agent models via the web and updates your configuration files automatically.

---

## v0.7.1

v0.7.1 introduces the code browser — a brand new TUI for exploring your codebase with full task traceability — along with a batch of board improvements and developer experience fixes.

## Code Browser TUI

The headline feature of this release is a full code browser you can launch with `ait codebrowser`. It gives you a file tree on the left and a syntax-highlighted code viewer on the right, complete with task annotation gutters that show exactly which tasks modified each line. Navigate with keyboard or mouse, select code ranges, and jump straight into the explain skill for deeper analysis.

## Task Annotations at a Glance

Every line of code now carries its history. The code browser's gutter column shows color-coded task IDs so you can instantly see who changed what and why. Click any annotated line and a detail pane shows the full task description and implementation plan — no context switching needed.

## Smarter Explain Runs

Explain runs are now automatically named after their source directory and old runs get cleaned up automatically. No more manually tracking or pruning stale explain data — just run the explain pipeline and the system handles the rest.

## Board Quality-of-Life

The board gets column collapse/expand for less clutter, optimized lock refreshes for snappier interactions, and a smarter unlock flow that resets task status and assignment in one step.

## Multi-Platform Repository Support

Review guide imports and the new repo fetch library now work seamlessly across GitHub, GitLab, and Bitbucket with automatic platform detection — no manual configuration needed.

---

## v0.7.0

v0.7.0 is a big one — this release makes aitasks work everywhere: on macOS, on remote servers, and even in Claude Code Web.

## Run Tasks from Anywhere

The new `/aitask-pickrem` skill lets you run task implementation on remote servers, CI pipelines, or SSH sessions — completely hands-free. No interactive prompts, no fzf, just autonomous execution. Pair it with the new `ait sync` command to keep your task files in sync across machines, and the auto-merge engine handles any YAML frontmatter conflicts automatically.

## Claude Code Web Support

You can now implement tasks directly in Claude Code Web with `/aitask-pickweb`. It stores task data locally to avoid branch conflicts, and when you're done, `/aitask-web-merge` brings everything back to main. The board TUI gained lock/unlock controls so you can reserve tasks before starting a Web session, preventing anyone else from grabbing them.

## Full macOS Compatibility

macOS is now fully supported. We fixed every GNU-specific `sed`, `date`, `grep`, and `mktemp` usage across all scripts and tests. A new `sed_inplace()` helper and portable date wrapper ensure everything works with macOS's BSD tools out of the box. `ait setup` now validates your tool versions too.

## Task Data Branch

Task and plan files can now live on a dedicated git branch, so your task metadata doesn't clutter feature branch diffs. The new `./ait git` command routes task file operations through this branch transparently. All scripts, the board TUI, and skills have been updated to use it.

## Smart Sync with Auto-Merge

The new `ait sync` command handles pulling and pushing task data, and when conflicts arise in YAML frontmatter, the auto-merge engine resolves them intelligently using field-specific rules. Press `S` in the board TUI to sync without leaving the interface.

---

## v0.6.0

aitasks v0.6.0 is out, and it's a feature-packed release. Here are the highlights.

## Code Explanation Skill

Ever wanted to document how a piece of code evolved over time? The new `/aitask-explain` skill generates structured code explanations with evolution tracking. Point it at a file or module, and it produces a narrative that captures not just what the code does, but how it got there — complete with data extraction pipelines and run management for iterative analysis.

## Retroactive Task Wrapping

Already made changes but forgot to create a task first? The `/aitask-wrap` skill has you covered. It looks at your uncommitted work, figures out what you did, and retroactively creates a proper task with an implementation plan — so your project history stays clean even when you code first and organize later.

## Smarter File Selection

A new internal `user-file-select` capability makes it easier for other skills to help you find the right files. It combines keyword search, fuzzy name matching, and functionality-based search, and it's already integrated into both the explain and explore workflows.

## Board Auto-Refresh

The board TUI now refreshes itself periodically, with a new settings screen where you can dial in your preferred interval. No more manual refreshes to see what your teammates (or your other Claude sessions) are up to.

---

## v0.5.0

v0.5.0 is the biggest release yet. Code review capabilities, support for all three major git platforms, and a proper documentation website.

## AI-Powered Code Reviews

The `/aitask-review` skill brings structured code reviews to your workflow. Point it at a file, a directory, or your recent changes, and it runs a review using configurable review guides — sets of rules and patterns that define what to look for. It comes with 9 seed templates out of the box, plus Google style guides for 7 languages. Findings become tasks automatically, so nothing falls through the cracks.

There's a whole ecosystem of supporting skills for managing review guides: `/aitask-reviewguide-classify` for tagging guides with metadata, `/aitask-reviewguide-merge` for combining similar ones, and `/aitask-reviewguide-import` for pulling in guides from external sources.

## GitLab and Bitbucket Support

aitasks is no longer GitHub-only. Full issue import and status update support now works with GitLab and Bitbucket too. The framework auto-detects your platform from the git remote URL, so you don't need to configure anything — just use `ait issue-import` and `ait issue-update` as before.

## Documentation Website

The project now has a proper Hugo/Docsy documentation site with structured navigation, search, and a clean landing page. All the docs that used to live in the README have been reorganized into a proper hierarchy.

## Environment Detection

The review system can now auto-detect C#, Dart, Flutter, iOS, Swift, and Hugo projects, making review guide matching smarter across a wider range of tech stacks.

---

## v0.4.0

v0.4.0 is a big one. It makes getting started easier, adds new ways to investigate your codebase, and gives you more control over how you organize tasks.

## Auto-Bootstrap for New Projects

Setting up aitasks used to require downloading the installer manually. Now just run `ait setup` in any directory and it bootstraps everything automatically — the framework files, the task directory structure, all of it. One command, done.

## Interactive Codebase Exploration

The new `/aitask-explore` skill is for when you have a vague idea and need to figure out the right approach. Point it at a problem area, and it guides you through an interactive investigation of your code — asking follow-up questions, exploring related files, and eventually creating a well-scoped task from what you discover. It even checks for existing tasks that might overlap with your idea and offers to fold them together.

## Task Folding

The `/aitask-fold` skill lets you merge related tasks into a single one. If you've accumulated a few tasks that are really about the same thing, fold them together instead of juggling duplicates. The folded tasks get marked with a `Folded` status and a pointer to the primary task, so you can always trace back to the originals.

## Board Column Customization

The board TUI now lets you add, edit, and delete columns via a command palette (Ctrl+P) or by clicking column headers. Pick from 8 colors to make your board visually distinct.

---

## v0.3.0

aitasks v0.3.0 is all about making multi-device and multi-developer workflows rock-solid.

## Atomic Task IDs

Task IDs used to be assigned locally, which meant two people creating tasks at the same time could end up with the same ID. Not anymore. IDs now come from a shared atomic counter on a separate git branch, so every task gets a unique number no matter how many PCs are creating tasks against the same repo. Tasks start as local drafts and get their final ID when you commit.

## Concurrent Task Locking

Here's a scenario that used to be annoying: you pick a task on your laptop, and your coworker picks the same task on their desktop. With the new lock mechanism, that can't happen. When you pick a task, it acquires a lock using compare-and-swap semantics on a dedicated `aitask-locks` git branch. If someone else already grabbed it, you'll know immediately.

## Framework Updater

Keeping aitasks up to date just got easier. The new `ait install` command updates the framework to the latest (or a specific) version. It also runs a daily background check and quietly notifies you when a newer release is available — no nagging, just a heads-up next time you run a command.

---

## v0.2.0

aitasks v0.2.0 lays the groundwork for a polished developer experience. Here's what's new.

## Comprehensive Documentation

The project now ships with full documentation covering installation, command reference, Claude Code skills, platform support, and the task file format. Whether you're setting up for the first time or looking up a specific command, everything is in one place.

## Execution Profiles

Tired of answering the same workflow prompts every time you pick a task? Execution profiles let you pre-configure your answers. The built-in "fast" profile skips confirmations, uses your stored email, and jumps straight to implementation. Create your own profiles by dropping a YAML file in `aitasks/metadata/profiles/`.

## Automatic Changelog Generation

The new `/aitask-changelog` skill harvests your commit messages and archived plan files to generate release notes automatically. Since `/aitask-pick` already enforces a commit convention with task IDs, the raw material for release notes is created as a side effect of your regular development work. No extra documentation effort needed at release time.

## Board Improvements

The task board TUI gets a quality-of-life improvement: pressing `x` when a child card is focused now collapses back to the parent task, making navigation more intuitive.

---
