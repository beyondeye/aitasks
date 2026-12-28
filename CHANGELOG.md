# Changelog

## v0.46.0

### Features

- **File claims and `ait claims`** (t1343_1): Each running task can now declare the files it plans to edit. `ait claims scan` compares those lists and shows which running tasks intend to touch the same files. Claims are advisory and never block an edit.
- **Plans record their file list** (t1343_2): Plans now carry a `## Files to change` list. The workflow records it as proposed, marks it approved when you approve the plan, and removes it on abort or archival. Planning also checks for overlap with sibling tasks.
- **File overlap mark in minimonitor** (t1343_3): Agent cards show `⇄`, `⇄⇄` or `⇄⇄⇄` with the other task's number when two running tasks list the same files, and a dim `?` when that is unknown. Press `O` for the shared files and the tasks involved.
- **One overlap scan for all minimonitors** (t1343_5): The shared status server compares the file claims once and sends the result to every minimonitor, instead of each one scanning by itself.
- **Children inherit the integration branch (preview)** (t2510_3): A child of a parent that declares an integration branch now takes that branch as its base and output, and works either in the parent's integration worktree or in its own. The integration-branch workflow is off unless `AIT_INTEGRATION_PREVIEW=1` is set.
- **Child merges in the integration worktree (preview)** (t2510_4): A child with its own branch merges into its parent's integration branch inside the integration worktree, where it is verified and cleaned up. Your main checkout is not touched.
- **Landing an integration branch (preview)** (t2510_5): Archiving the last child no longer archives a parent that has an integration branch. `/aitask-pick <parent>` then asks for approval, verifies the branch together with its target, lands it once and archives the parent. An interrupted landing can be resumed from any session.
- **`ait gates run --fresh-attempt`** (t2510_12): Runs every machine gate at most once, ignoring earlier passes and spent retry budgets, and ends with one verdict line. Unknown or conflicting `ait gates run` options are now refused instead of ignored.
- **Saved plain-words descriptions** (t2524_1): Added a per-task store for plain-words task descriptions, which knows when a description is out of date because the task or its plan changed.
- **The shadow saves its `>t` description** (t2524_2): `>t` now shows the saved description of a task instead of writing it again each time, and says when it is out of date. The new `>tr` writes it afresh.
- **Plain-words description in the board and trails** (t2524_3): The board's task details and the trail details show the saved description, with a mark when it is out of date.
- **Plain-words key in minimonitor** (t2524_4): Press `w` in the minimonitor to read the followed agent's saved task description without scrolling through the shadow pane.
- **Priorities with reasons** (t2525_1): A task can now record why it has its priority, in words and as reason kinds, and when you confirmed it. Set these with `ait update --priority-reasons`, `--priority-explanation` and `--priority-verified-at`.
- **Priority questions in sitrep** (t2525_2): Sitrep now assesses the follow-up tasks that finished agents leave behind and keeps a priority question for each. Go through them with `>i`, or with `i` in the sitrep TUI. A stored assessment is redone when the facts behind it have changed.
- **`/aitask-priority`** (t2525_5): A new skill that explains tasks in simple words, looks at the project around them, recommends a priority with reasons, and saves the one you confirm.
- **`ait who-edits`** (t2554_3): Shows which agent sessions have been changing a file, next to the plans that list it, its git state and possible merge overlaps. Edits are recorded by an opt-in Claude Code hook, which is off until you turn it on in `ait setup`.
- **Codex edits in `ait who-edits`** (t2554_5): Edits that Codex makes with `apply_patch` can be recorded too, through its own opt-in hook that you accept once in Codex. OpenCode is not supported.
- **Processing status of a frozen agent** (t2584_1): Sitrep can now tell "may be dropped" apart from "finished processing" for a frozen agent, by looking at its harvest, review, triage and open decisions.
- **Frozen tab in the sitrep TUI** (t2584_2): A new **Frozen** tab lists every frozen agent of the repository with what it still needs. Its details name one next step at a time, start it with `Enter`, and offer a guided drop once the agent is finished.
- **Processing status in the drop dialogs** (t2584_3): The drop confirmations in `ait frozenagent`, the monitor and the minimonitor, the `h` result and the `F` details now open at once and show both whether the agent may be dropped and whether it is finished.
- **Claude Opus 5.6 and Sonnet 5.6** (t2598): Registered both models and made them the defaults in place of 5.5. Projects that use the older models are offered the switch on `ait upgrade`.
- **Concern counts and loop state shared by all minimonitors** (t2602): Every minimonitor now shows the same shadow concern count and freshness. `∞` on an agent's row shows that its auto-recheck loop is armed, whichever minimonitor armed it.
- **Automatic triage in the review loop** (t2651): When a review raises a costly concern, the armed `L` loop now sends `>ct` to the shadow by itself, so cheaper alternatives are ready when you pick. Set `tmux.shadow_loop_auto_triage` to `false` to turn it off.

### Bug Fixes

- **Notes and gate runs lost during `ait update`** (t2170): `ait update` now holds the task's note and gate locks while it writes, so a note or gate run recorded at the same moment is kept.
- **Repick-context tests under load** (t2457): The tests no longer fail on a busy machine or when a sandbox briefly creates `/tmp/.git`.
- **Archive bundles in two formats** (t2517_1): When the same tasks are archived in both a `.tar.zst` and a `.tar.gz` bundle, the archive commands now merge the two instead of losing one. Archive writers take turns, and a new bundle replaces the old one in a single step.
- **Archived tasks counted once** (t2517_2): Statistics, codebrowser history, trails and sitrep now read twin archive bundles by the same rule, and count each archived task once.
- **Stale review mark in sitrep focus** (t2544): An old review session can no longer overwrite the finished mark of a newer review of the same agent, and an oversized number is refused instead of crashing.
- **Clipped messages in the sitrep TUI** (t2548): The sitrep TUI now measures its real pane size, so messages and the footer are no longer cut off. The board overview page now explains the six views and what you can do in each.
- **Headless trail previews** (t2549): `/aitask-trail` without a task id now stops with guidance in a headless run instead of waiting for an answer, and a preview ends after it is printed. The test runner no longer deletes the temporary directory of a run in another sandbox.
- **Web merge cleanup test** (t2569): The test no longer copies cached Python files into the temporary directory.
- **Library code reaching into the TUIs** (t2577): Removed the remaining imports from shared code into the monitor, guarded against new ones, and gave the "gone" state in the frozen agents dialog its missing colour.
- **Re-entry drift tests** (t2580): Two tests find the post-implementation step of the workflow again, and now fail clearly when they cannot.
- **Frozen viewer polls after shutdown** (t2600): The frozen agent viewer's timers no longer run after its window has been torn down, which made a test fail now and then.
- **Simultaneous notes and gate runs** (t2605): `ait note` and the gate commands now hold both of a task's locks when they add a record, so neither can drop the other's.
- **Multi-session monitor tests** (t2609): The multi-session monitor and minimonitor tests run to the end again.
- **Profiling tool self-test** (t2610): The live-stacks self-test accepts the current refusal message and passes again.
- **Skill verifier tests in the live checkout** (t2615): The tests now run in a scratch checkout, so they no longer create or delete files in the live skill directories.
- **Session hook in paths with spaces** (t2621): The Claude Code session hook that `ait setup` installs now works in a project whose path contains a space. Projects that already have the hook keep the old command; if their path has a space, put quotes around `$CLAUDE_PROJECT_DIR` in `.claude/settings.json`.
- **Concern severity taken from the wrong row** (t2624): An unreadable row in a shadow review no longer changes the severity of the concern above it, which could hide a blocking concern from the minimonitor count.
- **tmux guard hook in paths with spaces** (t2631): This repository's guard against commands on the live tmux server now also runs in a checkout whose path contains a space.
- **Commit check misread templates** (t2633): The check for commits without a path list now recognises code blocks that start behind a template tag.
- **Skill render tests in the live checkout** (t2634): Four more test suites now keep their fixtures out of the live skill directories.
- **Skill rerender test moved live skills** (t2635): The test no longer renames the live OpenCode skills directory while it runs.
- **Frozen drop test** (t2636): The live test now waits for the launched command before it checks its process id.
- **Trail command test** (t2637): The test no longer depends on where `trail` sits in the list of commands that skip the update check.
- **Disproved premises in a refreshed trail** (t2638): When a trail refresh finds that a premise no longer holds, it now keeps that finding in the trail's text instead of dropping it.
- **Interrupt test in background runs** (t2639): The test passes again when the suite is started as a background job.
- **Worktree cleanup deleted other checkouts** (t2642): Removing a task's worktree no longer deletes a different checkout that happens to sit at `aiwork/<task_name>`, and reports why it was kept.
- **Unguarded `cd` in tests** (t2644): Guarded the remaining directory changes in test scripts, so the check that looks for them passes again.
- **Claims lost their approval during review** (t2652): Adding the closing notes to a plan no longer turns its approved file claims back into proposed ones.
- **Codex question forms not detected** (t2656): The monitor and minimonitor now flag every open Codex question form at once, including the form with an "Other" field, which went unnoticed for about five minutes.
- **`ait setup` stopped on a broken `opencode.json`** (t2657): Setup now names the file and the problem, leaves the file as it was, and goes on.

### Improvements

- **Frozen sitrep badge computed once** (t2352): The sitrep badge of frozen agents now comes from the shared status server, instead of each monitor working it out by itself.
- **Follow-ups in trails** (t2525_8): `/aitask-trail` now places an automatically created follow-up before new work only when a later task needs it. The others go to a final side-work wave, and a refresh applies the same rule to the whole trail.
- **Edit capture for Claude Code and Codex in one place** (t2554_7): `ait setup` asks about recording edits for each agent separately, right after the Codex setup. Both default to No.
- **Fresh concern count colour** (t2586): A fresh concern count in the minimonitor now has the same colour as the agent's name, so it no longer looks like part of the shadow's status.
- **Numbered shadow concerns** (t2608): Every shadow review now numbers its concerns, and the picker highlights the same number next to the checkbox, so you can match an explanation to its row.
- **Plain replies to Codex multi-select questions** (t2649): Questions with several answers now take replies such as `1,3`, `all` or `none` in Codex instead of JSON. Questions with one or two options are shown as a pick-list.

### Documentation

- **Frozen viewer lifecycle** (t2462_4): Documented how frozen viewers are opened and closed, what `q` does in a viewer, and the `F` dialog of the monitor and minimonitor.
- **Guided frozen-agent workflow** (t2584_4): Documented how to take a frozen agent from finding it to dropping it, and how "may be dropped" differs from "finished".

### Performance

- **Frozen agent actions no longer block the monitors** (t2556): Dropping a frozen agent, or opening and closing viewers from the `F` dialog, no longer freezes the monitor or minimonitor while tmux is slow to answer.

### Style Changes

- **Sitrep TUI header** (t2583): The title, the status line and the situation pane are now easy to tell apart, and problems come first in the status line.
- **Next-sibling dialog spacing** (t2589): The narrow next-sibling dialog in the minimonitor has a blank row above its buttons.

### Tests

- **`ait who-edits` field trial** (t2554_4): Tried the command with several agents working in one checkout. The result led to support for Codex.
- **Live edit-hook trials isolated** (t2611): Live test runs can no longer reach your real `~/.claude.json`.

## v0.45.0

### Features

- **agy (Antigravity CLI) groundwork** (t835): Added a measured reference for agy 1.5, covering its skill precedence, permission settings and how it handles large skills, and marked the older migration guide as out of date.
- **Screenshot preview and apply** (t2278_5): The docs screenshot tooling can now preview a whole batch of regenerated screenshots on one page, then apply the approved batch safely. A failed apply rolls back. New sample datasets cover the board's locks view, trails and brainstorm.
- **Re-pick with context for Codex** (t2392_5): Re-pick with prior-session context (`C` in `ait frozenagent`) now works for Codex agents too, reading their session transcript. OpenCode and agy remain unsupported.
- **Focused review of a frozen agent** (t2416_1): `ait sitrep focus` reviews one frozen agent's captured session before you drop it, with guards that stop the review if the capture changes underneath it.
- **Sitrep `>a` agent review** (t2416_2): The sitrep skill's new `>a <agent>` capability walks through one frozen agent's session and turns what it finds into sitrep items.
- **Request a frozen-agent review from the sitrep TUI** (t2416_3): Press `v` on a sitrep item's details to pick one of its frozen sources and ask sitrep to review it. The source is re-checked before the request is sent.
- **`q` closes a frozen viewer** (t2462_2): Pressing `q` in a frozen agent's viewer now closes its stand-in window, instead of leaving the window behind for the next reconcile to restart.
- **Frozen fleet dialog** (t2462_3): Press `F` in the monitor or minimonitor to see every frozen agent, grouped by repository, with each viewer's state. You can open or close viewers for whole repositories or single records from there.
- **Register GPT-6.3 Astra for Codex** (t2497): Added `gpt-6.3-astra` to the Codex model list. Projects that use an older Astra model are offered the upgrade.
- **Integration branch fields** (t2510_1): Parent tasks can now record an integration branch, the branch it is cut from and the branch it lands on (`integration_branch`, `integration_base`, `integration_target`). `ait create` and `ait update` validate them, and the board shows them.
- **Integration resolver** (t2510_2): A new helper reports whether a task is in integration mode and can create its integration worktree. Linked worktrees of one repository now share a single lock namespace.
- **Shadow concern marker in minimonitor** (t2526): A cell next to the shadow's `◆` shows how many concerns need your attention, whether the review came back clean, and whether that feedback is still current.
- **Shadow concern triage** (t2527): The shadow's new `>ct` capability weighs each open concern's cost against its benefit and says which are worth acting on.
- **Drop the frozen agent when you pick the next task** (t2528): The pick flows (minimonitor `n` / `p`, monitor `n`) have an opt-in "drop frozen agent" box. The frozen agent is dropped only after the new agent is confirmed running in its own pane.
- **Review phase and review hold** (t2536): An agent waiting at the review prompt is now recorded, so the monitor and minimonitor show a REVIEW phase (and can filter on it), the board stops telling you to resume implementation, and a review hold survives a crash or respawn.
- **`ait trail member-of` and "next in trail"** (t2540): `ait trail member-of <id>` lists the trails a task belongs to, and `ait trail next` shows what comes next. When a trail member is archived, the task workflow prints the next task in that trail, and the trail skill checks membership before creating a duplicate trail.

### Bug Fixes

- **Stats history follows renamed OpenCode models** (t2342): When an OpenCode model's id changes, its usage statistics now move to the new id instead of being lost.
- **Drift check left tracking refs stale** (t2486): The remote drift check now fetches into a private ref, so it no longer moves `origin/<branch>` or misses drift when a narrowed fetch mapping is configured. It still works on git older than 2.29.
- **Minimonitor fleet shell leftovers** (t2489): `--despawn-all` and `--respawn-all` no longer leave shells that look like frozen minimonitors, and no longer add a companion to a window that has no agent.
- **Remote rerender orphans** (t2493): Rendering the remote profile no longer recreates leftover copies of the related-task discovery procedure.
- **Gate dry run and task-data pushes** (t2494): `ait gates run --gate` combined with `--dry-run` is now refused up front. Task-data pushes go only to the `aitask-data` branch, and a misconfigured push target is reported instead of pushing somewhere unexpected.
- **Dropping the last window; unreadable session store** (t2495): Dropping a frozen agent in the last window of a session no longer takes the session down, and an unreadable session store is reported as such rather than as "not found".
- **OpenCode model refresh** (t2502): The OpenCode model refresh works again on OpenCode 2.x, with a reviewable dump-then-apply mode. GPT-6.3 Astra is registered for OpenCode.
- **Site build on Hugo 0.156+** (t2504): The documentation site builds again on Hugo 0.156 and later, and the link checker accepts the link forms newer Hugo emits.
- **Archive lookup across bundle formats** (t2506): Every archive reader now checks both the `.tar.zst` and `.tar.gz` bundles in the same order, so a task archived in either format is always found.
- **Test fixture overwrote the caller's git index** (t2511): The headless release test fixture no longer inherits git selectors such as `GIT_INDEX_FILE` from its caller.
- **Shadow tests dropped `/usr/bin`** (t2513): The shadow tests that hide `codex` no longer strip `/usr/bin` from `PATH`.
- **Prior-session reconciliation shown** (t2519): When a task is re-picked with context, the agent now shows its reconciliation table in the reply before it changes any code.
- **cd guards in tests** (t2535): Fixed the test scripts that changed directory without a guard, so a failed `cd` stops the test instead of running in the wrong place.
- **Task update writer** (t2537): `ait update` now refuses before writing anything, adds `--validate-only`, accepts only a full commit id for `--premise-baseline`, and refuses a task file whose keys it would read differently from a YAML parser.
- **Board sync wording and sitrep screenshot** (t2539): Clarified what a board sync commits, and fixed the sitrep screenshot recipe that failed under the test runner.
- **tmux subprocess cleanup on repeated cancel** (t2551): A tmux call cancelled twice now still reaps its subprocess.
- **Codex question forms on MCP 2026-07-28** (t2553): Codex question forms work again with the MCP 2026-07-28 protocol, alongside the older protocol versions.
- **Claude Code 2.1.348 permission footer** (t2564): The monitor recognises the new permission-prompt footer of Claude Code 2.1.348.
- **Next-sibling dialog height and child titles** (t2566): The minimonitor next-sibling dialog now fits tall panes, and child task titles no longer keep part of their number.
- **Layer inversion in shadow approvals** (t2572): Moved the prompt-pattern registry and ANSI stripping into the shared library, so library code no longer reaches into the monitor TUI.

### Improvements

- **Blue done mark only after the workflow ends** (t1925): A task's done `✓` turns blue only once the workflow records that it finished. Archived tasks get their own badge, and the post-implementation phase has its own colour.
- **Sitrep focus findings list** (t2520_1): `ait sitrep focus` can save findings as it reads (`note`, `notes`, `locate`), so a long review keeps its progress.
- **Sitrep `>a` survives a lost context** (t2520_2): The `>a` review saves its findings chunk by chunk and resumes where it left off after the agent loses its context.
- **Five priority levels** (t2523): Task priority now has five levels: `low`, `medium-low`, `medium`, `medium-high` and `high`. Effort stays at three.
- **Codex question matching** (t2561): Codex question answers no longer have to start a word to match an option, so replies like `no skip` or `n` are accepted.
- **Shadow targeted plan review** (t2567): The shadow's new `>pt` capability reviews a whole plan against one concern you name.
- **Simpler concern triage** (t2568): `>ct` no longer asks a follow-up decline question, and it says how it selected the concerns it triaged.
- **Frozen fleet dialog readability** (t2570): The `F` dialog is restyled, gives each task title its own line, labels the record id, and has an `Enter` detail view with the task's full description.

### Documentation

- **Re-pick with context docs** (t2392_4): Documented the `C` (Re-pick with context) key: when to use it over plain re-pick, how to tell the summary was read, and its limits.
- **Sitrep screenshot** (t2441): Regenerated the sitrep window screenshot.
- **Adding a new code agent** (t2499): Added a website page that points to the add-a-code-agent checklist, and corrected the checklist.
- **Development docs cleanup** (t2503): The development section index is now a short overview, and the architecture overview has its own page.
- **Model supersession in the code-agent guide** (t2505): Documented how the model supersession registry works and how to record a new model as replacing an old one.
- **Rendered skills need no port tasks** (t2550): Clarified that skill changes reach Codex and OpenCode automatically, and named the agent-specific surfaces that still need their own work.
- **Task-ID comment guidance** (t2554_1): Agent instructions now say to keep task ids out of source comments and record them in the commit message instead.

### Performance

- **Minimonitor CPU beside frozen agents** (t2445): Measured how much CPU the minimonitor spends next to frozen agents, and compared four ways to reduce it. This led to t2522.
- **Live minimonitor CPU profiling** (t2484): Added tooling that attributes a running minimonitor's CPU use, with partial results.
- **Fewer forks per minimonitor tick** (t2522): The status server now samples the shared minimonitor filter and key-hint settings once per tick and shares them, so subscribed minimonitors no longer call tmux for them.

### Tests

- **Edit hook feasibility** (t2554_2): Measured whether Claude Code, Codex and OpenCode can each run a hook at every file edit, with a capability report and a recommended pilot.

## v0.44.0

### Features

- **Re-pick with prior-session context: digest and handoff store** (t2392_1): Added a private store that records what a frozen agent's last session was doing (recent terminal output and conversation), so a re-picked task can start from it.
- **Re-pick with prior-session context: restore and `C` key** (t2392_2): `ait frozenagent` has a new `C` key ("Re-pick with context") that hands the prior-session summary to the new agent. Plain Restore (`R`) and Re-pick (`P`) work as before.
- **Re-pick with prior-session context: task workflow** (t2392_3): When a task is re-picked with context, the task workflow reads the summary, checks it against the approved plan, and releases it when the task ends.
- **Sitrep next-sibling record** (t2414): When a child task finishes, sitrep saves a "which sibling next?" suggestion for its parent, so closing the agent's window no longer loses it. To refresh it, run `ait sitrep next-sibling <parent>`.
- **Shadow advice for Codex approvals** (t2419): The shadow's new `>ap` capability explains a live Codex command-approval dialog. It suggests a narrow saved rule only when it can verify one is safe. Saving the rule is a separate command you run yourself.
- **Starred filter in minimonitor** (t2427): The minimonitor list filter has a new `starred` stop that shows only the agents you starred. It is one `shift+left` press from `all`.
- **Minimonitor despawn-all / respawn-all** (t2460): `ait minimonitor --despawn-all` and `--respawn-all` remove or restart every minimonitor companion at once. A restart happens in place and keeps pane size and focus.
- **Close and list frozen viewers** (t2462_1): New engine commands close a frozen agent's viewer window without deleting its record, list frozen records per repository, and restart an exited viewer in place.

### Bug Fixes

- **Non-UTF-8 process names** (t2404): Agent detection no longer crashes when a process's command line contains bytes that are not valid UTF-8.
- **OpenCode status row** (t2405): The monitor now reads OpenCode's two-field status row as idle instead of as an open dialog. It also no longer mistakes the project path drawn beside the input box for composer text.
- **Codex command rules** (t2406): Codex ignored the rules table in `config.toml`, so the protective command rules now ship in `default.rules`. Setup adds any missing rules and removes the retired tables from your config.
- **Sync after a rewound remote** (t2407): `ait sync` no longer republishes commits that a rewound remote history dropped. A failed claim commit is now reported instead of passing silently.
- **Screen-recording skill accuracy** (t2408): The screen-recording skill, its reference and its generated warnings now match what the analysis code does.
- **Sitrep refresh progress and dialog buttons** (t2410): The sitrep TUI shows refresh progress in three stages, and dialog buttons stay visible while long content scrolls.
- **Harvest failure details** (t2415): The Harvest failure dialog now shows the actual error message and keeps its dismiss button visible in small panes.
- **Unreadable task files** (t2426): A malformed task file no longer stops the monitor or the dependency scan. The file is marked as unreadable instead.
- **Orphaned skill prerenders** (t2430): Removed leftover pre-rendered copies of a skill procedure from the remote profile. Skill verification now fails if such leftover copies appear.
- **Test guards and parallel-lane stall** (t2438): Fixed stale test guards. The parallel Python test lane now fails when a worker crashes instead of hanging.
- **Board fixes from the docs audit** (t2439): The palette's "Sync with Remote" now only syncs. Before removing a dependency or verifies link, the board asks for confirmation and re-checks the files on disk.
- **tmux target audit** (t2442): The tmux target audit test now counts only targets that tmux actually parses.
- **Follow-up row advice** (t2448): Task Detail's Follow-up row no longer suggests reverting pending edits. It now tells you to save first.
- **Codebrowser Escape** (t2451): Escape now clears the codebrowser line selection.
- **Doc-review `--basis` wording** (t2452): The documentation-review procedure now describes `--basis` as optional and repeatable.
- **Doc-review digest paths** (t2453): `digest` now applies the same path check as `--basis`, so the paths it prints are always accepted back.
- **Companion placement beside a shadow** (t2461): A minimonitor added next to a shadow or helper pane now opens as a full-height column on the right instead of to the left of the shadow.
- **Task-workflow review fixes** (t2465): Fixed 12 task-workflow defects. The fixes include safer syncing and handing repair edits over to the task's worktree during merges.
- **Stale skill statements** (t2476): Fixed 18 out-of-date or contradictory statements across the skills.

### Improvements

- **Opt-in documentation review** (t2388): A new `doc_review` profile key turns the Step 8 documentation review on or off. The `fast` profile turns it on, and other profiles leave it off.
- **Codex choice matching** (t2411): Replies to Codex questions now match choices by the start of words in the choice label, so abbreviations work. Typo-tolerant matching is gone.
- **Unified minimonitor filters** (t2418): The minimonitor filter is now one six-stop cycle (all, active, PLAN, IMPLEMENT, POSTIMPL, inactive), shared by every minimonitor on the tmux server. The `P` key is removed from minimonitor.
- **Shared key-hint mode** (t2432): The minimonitor key-hint mode is now shared across instances, like the filter.

### Documentation

- **Monitor and minimonitor pages** (t2258_5): Restructured the monitor and minimonitor pages by reader level and added a minimonitor reference page.
- **Board pages** (t2258_15): Restructured the board overview, how-to and reference pages and corrected about 60 wrong facts.
- **Codebrowser and trails pages** (t2258_16): Rewrote the codebrowser reference with full key tables, turned its how-to into step-by-step guides, and corrected the trails pages.
- **Minimonitor screenshots** (t2424): Regenerated the minimonitor screenshots so they no longer show the removed `P` hint.

### Performance

- **Minimonitor CPU benchmark** (t2437): Added a reusable benchmark that measures CPU per minimonitor and ranks which work to share across instances or skip.
- **Maintenance once per host** (t2443): Monitor maintenance now runs once per tmux server instead of in every monitor. The status server runs it, or a single monitor when no status server is running.
- **Maintenance-pass measurement** (t2444): Measured the CPU cost of the maintenance pass after t2443. No code changed.
- **Fewer tmux calls in minimonitor** (t2449): A minimonitor subscribed to the status server no longer calls tmux on every tick for its shadow and auto-close checks.
- **Coarser idle badge** (t2450): After the first minute, the idle badge counts in whole minutes, so agent cards are redrawn less often.

### Maintenance

- **Dart Sass for website builds** (t2409): Website builds now use a checksum-verified Dart Sass release instead of the Snap package.

## v0.43.0

### Features

- **Sitrep on Codex and OpenCode** (t2199): You can configure the sitrep agent to run on Codex or OpenCode as well as Claude Code.
- **Free-text answers to Codex workflow questions** (t2329): Supported choice questions can offer an Other option for your own answer. You can also add a note to a listed choice and enter your own answer at the ordinary prompt when a form is pending.
- **Work directions in sitrep** (t2335_1): Sitrep can group related items under a named direction and save its rank, summary, and next item. Existing groupings carry forward when sitrep upgrades the store.
- **Direction freshness checks** (t2335_2): Refresh checks whether direction summaries still match their items, tasks, and linked trails. Sitrep can also recheck those inputs before saving a proposed update.
- **Direction highlights in Trails** (t2335_3): Highlight a direction's tasks on a trail and see which prerequisites must land first. Trails suggests a next task when it can verify the trail and its dependencies.
- **Direction advice from the sitrep agent** (t2335_4): Use `>d` to review a direction or ask about the full set of directions. The agent checks trail membership and asks before saving proposed updates to a direction and its situation text.
- **Directions tab in sitrep** (t2335_5): Browse ranked directions, inspect their members and freshness, or find items with no direction. Press `z` to open a linked trail with the direction highlighted or `D` to ask the agent about the selection.
- **What to do next in sitrep** (t2391): Press `n` or ask the sitrep agent `>n` for a ranked shortlist of next actions based on recovery items, triage, directions, stale summaries, and trails. The agent's greeting now includes a recommendation, and `N` opens pick advice.

### Bug Fixes

- **Preserve arguments during archive cleanup** (t2332): Exit handlers now receive the original script arguments when bundled-archive cleanup runs first.
- **More room for frozen agent names** (t2354): Frozen-agent lists in monitor and minimonitor show the sitrep badge in place of the word “frozen” when a badge is available, leaving more room for the agent name.
- **Readable recovery item details** (t2357): Sitrep shows the recovery episode in item details and keeps a space between long field labels and their values.
- **Frozen badges fit docked minimonitor cards** (t2359): Docked cards shorten the timestamp and prioritize the sitrep badge when the frozen status line has limited room.
- **Preserve custom archive cleanup handlers** (t2362): Re-arming bundled-archive cleanup preserves custom exit handlers even when their text resembles the cleanup command.
- **Profile selection in the agent launch dialog** (t2363): Choose and edit an execution profile for the target project from the launch dialog. The editor fits narrow panes, and the launch command updates when you choose a different profile.
- **Reliable Codex headless skills after setup and upgrades** (t2365): Installs, upgrades, and setup keep pre-rendered headless skills aligned with the release. Setup reports local changes that block a safe update.
- **Quick and detailed shadow decision help** (t2368): Use `>q` for a short answer and `>qd` for pros and cons for each visible choice. Plan-design reviews with `>pd` now give pros and cons for each design decision.
- **Recoverable web merges and consistent cross-project commands** (t2370): Web merge preserves the source branch if archival stops, and a rerun can finish work whose merge already landed. The fix also applies web-pick profiles before initializing gates and corrects cross-project command behavior and help.
- **Literal text in settings rows** (t2371): Profile and settings values with brackets display as entered and no longer break the settings screen or the profile editor.
- **Reliable pane focus from sitrep** (t2372): Opening sitrep moves only the tmux client that initiated the request when that client can be identified. The full pane switch happens in one operation, so a vanished pane cannot leave you halfway through a jump.
- **Accurate tmux reconnect status** (t2373): Monitor now uses the result of the failed session listing to tell whether the tmux server is gone. A server that starts again immediately no longer masks that result.
- **Shared spending limits for shadow benchmarks** (t2376): Paid benchmark commands lock a batch for the duration of a run, preventing concurrent runs from exceeding the same invocation budget.
- **Actionable explanations for blocked claims** (t2378): A guarded claim blocked by task-data edits identifies the blocking files, reports owners when it can verify them, and suggests recovery steps based on the file state.
- **Unreadable tasks in dependency scans** (t2379): Invalid UTF-8 in a task file no longer stops the scan or leaves the task looking ready. The listing marks its dependencies unverified.
- **Project and user badges in Agent Defaults** (t2380): Settings shows `[PROJECT]` and `[USER]` again, with wrapping that keeps the source of each setting visible in narrow panes.
- **More reliable shared monitor status** (t2387): The status server works with relative runtime-directory settings, reports startup lock failures, and preserves the last readable status if it cannot encode an update.

### Improvements

- **Guarded task-data sync when picking tasks** (t1956): Task picking can update task data around unrelated local edits through a guarded fast-forward or merge. It resolves supported conflicts in an isolated checkout and stops when it cannot verify remote history.
- **Guarded tmux focus when opening sitrep** (t2349): Sitrep checks that the initiating tmux client is still in the expected place at the moment of the switch. If it moved, sitrep leaves it where it is and reports the skipped jump.
- **Frozen-source hints in sitrep** (t2350): Triage item details show when a linked source agent is still frozen, so you know when it is available to restore for follow-up.
- **Documentation review after feedback** (t2369): The task workflow rechecks changed documentation against the project guide before each review round. The commit checks that the documentation review still applies to the current changes.

### Documentation

- **Cross-project and remote workflow guides** (t2258_10): Reworked the guides for linked projects, cross-project dependencies, and remote agents into shorter procedures, with detailed command and trail behavior in reference pages.
- **Review and quality workflow guides** (t2258_11): Shortened the guides for shadow, manual verification, upstream defects, QA, explanations, and code review. Updated risk-evaluation guidance to match the current gate rules.
- **Git workflow guides** (t2258_12): Simplified the guides for contributions, pull requests, issue trackers, reverts, and releases, including how to publish releases in your own project.
- **Screen-recording workflow guides** (t2258_13): Rewrote the walkthroughs as focused procedures and added a reference for frame selection, timing, motion measurements, and freeze, black-screen, and silence detection.
- **Freeze recovery and trail freshness notes** (t2289): Corrected maintainer guidance on when frozen-agent recovery runs, which platforms support Codex capture, and what changes make a trail stale.
- **What frozen-agent badges mean** (t2351): The freeze-and-restore guide explains the words after `drop ok` and points to where open triage and review items remain available in sitrep.
- **What a work direction is** (t2364): The sitrep workflow guide explains how directions group related items and how the agent proposes a grouping for you to confirm.

### Tests

- **Stable concern-picker colour tests** (t2331): The colour-ramp tests now check the intended colours even when the test runner inherits `NO_COLOR`.

## v0.42.1

### Features

- **Generated documentation screenshots** (t2278_5): A new `aitask-docs-screenshots` skill generates the website's TUI screenshots: it drives each real TUI on a sample project, previews a batch of captures for review and applies only the approved batch. A batch that changed after review is refused, and a failed apply rolls back. The skill is available for Claude Code only. Board-lock, trails and brainstorm sample datasets were added, and 13 docs images now come from recorded capture steps.
- **GPT-6.2 Sol and Astra models** (t2333): Registered the Codex `gpt6_2_sol` and `gpt6_2_astra` models and made `gpt6_2_sol` the default for shadow and discuss. The OpenCode model list was refreshed, and usage counters were kept.
- **Sitrep item-type tabs** (t2334): The sitrep TUI's main list now has All, Triage, Tasks, Recovery and Watches tabs, each with an item count. Empty tabs show an explanation.
- **Sitrep state badge for frozen agents** (t2337): Monitor and minimonitor show whether a frozen agent's output has reached sitrep. `unharvested` means it has not. `drop ok` means it is safe to drop, followed by whether triage or review is still open. A state that cannot be confirmed is shown as unknown.

### Bug Fixes

- **Safer OpenCode model refreshes** (t1885): An OpenCode model refresh that would merge two models under one name now stops and explains how to recover without losing usage history. The unavailable-model hint now names a command that exists.
- **Correct terminal colours in Codex and OpenCode panes** (t2051): Codex and OpenCode panes now read the real terminal's colours, fixing black text and backgrounds. Agents that are already running keep their startup colours until you restart them.
- **More forgiving Codex question answers** (t2330): Choice answers typed at the prompt now accept small typos, different letter case and extra spacing. Replies that are ambiguous or hedged are refused, along with suggestions that will work.
- **Readable brainstorm briefs** (t2339): Brainstorm session briefs and root-node descriptions no longer show task frontmatter, including in sessions created before this fix. Task text with brackets displays as written. Shell helpers honour `AIT_PYTHON` when there is no framework virtual environment.
- **TUI switcher in narrow panes** (t2340): The TUI switcher now fits panes narrower than the dialog, such as minimonitor's, and keeps the highlighted row in view.
- **Accurate Recently Opened count** (t2343): The codebrowser history's "Recently Opened" header now updates as soon as you open a task.
- **Handle a missing HOME** (t2347, t2348): Startup, Python lookup and the engine commands no longer crash or fall back to system paths when HOME is unset or empty. Setup and the commands that need a home directory refuse with a clear message, and commands that do not need one still work.

### Improvements

- **Regenerated documentation screenshots** (t2278_6): All website TUI screenshots other than the logos are now regenerated from recorded capture steps on sample data. The settings model-picker images and the "Change the Default Model for an Operation" guide now show how the picker works today.
- **Reclaim leftovers from killed test runs** (t2301): A test run's temporary directory left behind after the run was killed is removed on the next run. This happens only when nothing can still be using the directory. Otherwise the directory is kept and the reason is reported.
- **Sitrep in the TUI switcher** (t2338): The TUI switcher has a Sitrep row (`Shift+S`), and minimonitor shows `S:sitrep` on its switcher hint line. Opening sitrep from another tmux session moves you to the new sitrep window.

### Maintenance

- **Refresh the Go engine export** (t25): Updated the Go engine sources copied in from the separate engine repository, including new, not yet enabled, Go terminal-UI sources.

## v0.42.0

### Features

- **Durable Codex workflow questions** (t2281): Attended Codex workflows can ask questions through forms, keep unanswered questions open across timeouts and restarts, and accept answers at the ordinary prompt. Approvals bind the content or revision you reviewed, with checks before committing, merging and archiving.
- **Sitrep crash recovery** (t2299_1, t2299_2, t2299_3): Sitrep detects crashed or orphaned work and uncertain locks, gathers recovery evidence, and keeps one recovery item per task. Monitor maintenance and the TUI refresh these items, preserve dismissals for the same incident, and offer task picking for crashed or orphaned work while reporting incomplete checks.
- **Shared model statistics and migration** (t1912_1, t1912_5): Model usage and satisfaction counters now have a dedicated shared store, separating routine statistics updates from task-data synchronization. Setup and upgrades migrate older counters with resumable checks, and model registration and configuration imports keep statistics separate from model definitions.
- **Repeatable documentation screenshots** (t2278_1, t2278_2, t2278_3, t2278_4): Capture real TUIs in isolated tmux sessions with sample data, save and replay capture recipes, and produce SVG images with PNG previews. Added crops, labels, callouts and multi-pane captures, initial board and monitor-family scenes, and checks for screenshot placeholders and image ownership.

### Bug Fixes

- **Correct board work-report shortcut** (t1363): Documentation now identifies lowercase `w` as the board's work-report key.
- **Accurate switcher documentation** (t2176): Monitor and minimonitor guides link to one complete switcher list, removing stale entries and including App Linker.
- **Visible task-data staging failures** (t2271): Failed task-data staging now reports the cause and names paths left staged when a git operation prevents cleanup. Corrected premise-check instructions that failed the scoped-commit check.
- **Inspect uncertain staged work** (t2277): `ait git-health` lists staged task-data entries whose ownership is uncertain and explains what to inspect before continuing, aborting or cleaning up. An unreadable index is reported as unknown.
- **Keep stale shadow feedback visible** (t2283): Minimonitor no longer hides stale-feedback warnings during replanning solely because an older gate record indicates another phase. Warnings retire only when supported by new phase evidence.
- **Follow-up grouping and procedure gates** (t2284): New follow-ups and children trace existing anchors to the topic root, with warnings for malformed or cyclic chains. Forcing a procedure gate now reports that an agent is needed without recording a failed machine attempt.
- **Correct Chat Linker invitation permissions** (t2286): Discord bot invitations request the ten required permissions, with message management documented as optional. Corrected related setup examples and headless-launch guidance.
- **Clean up temporary files and processes** (t2290, t2295, t2302): Fixed temporary-file and process leaks in helpers and tests, including interrupted runs. Test runners isolate temporary resources per run, report leftovers and offer a strict mode that fails when resources remain.
- **Working archive recovery instructions** (t2300): Wrap and web-merge skills now give valid archival commands, including the required gate-materialization recovery steps for web merges.
- **Complete rename and unusual-path tracking** (t2304, t2310): Change tracking and shadow review include both the old and new paths of renames. Filenames containing spaces, Unicode, quotes or control characters retain their identity when matched against task plans and claim baselines.
- **Brainstorm command help** (t2305, t2308): The three `apply-*` commands now provide help before checking Python dependencies and reject invalid arguments clearly. `ait brainstorm list --help` shows list-specific usage.
- **Readable recording-sheet labels** (t2306): Recording contact sheets fall back to an available font when the default cannot render text, and size label bands using the selected font. Rendering failures retain useful diagnostics.
- **Validate sitrep task statuses** (t2307): Sitrep reports missing or invalid task statuses as unreadable evidence instead of treating them as valid task facts.
- **Read full process identities** (t2311): Agent discovery, companion filtering and process-identity fallbacks request full-width process output, avoiding failures caused by inherited terminal-width limits.
- **Statistics from nested directories** (t2315): Statistics commands and readers find the repository's model registry when launched from a subdirectory or given a nested root.
- **Reliable screenshot previews** (t2316): Chromium previews use a short private temporary directory, avoiding socket-path crashes under long temporary paths. Preview scratch files are cleaned up, with failures reported explicitly.
- **Accurate stale-lock guidance** (t2317): Sitrep distinguishes a lock with an uncheckable holder from one whose holder is known to be gone, and asks you to verify ownership before releasing it.
- **Clean up interrupted statistics migration** (t2319): Statistics migration removes its scratch files after helper failures, signals or a killed subprocess while preserving the caller's shared lock namespace.
- **Run immediately after opening a pick dialog** (t2323): A Run request made while tmux session and window controls are mounting waits for them to finish, then launches once. Dismissing the dialog cancels the queued request.
- **Reliable Codex approval enforcement** (t2324): Approval checks recognize equivalent TOML server-registration spellings. When registration cannot be inspected reliably, receipt checks remain enforced.
- **Verify dependency-repair tests** (t2321): Setup tests now cover question-server dependencies and require an actual repair installation before declaring recovery successful across all five dependency tiers.
- **Preserve cleanup around registry locks** (t2322): Registry locking preserves the caller's exit cleanup and restores it on release, retaining exit status and arguments when cleanup runs.

### Improvements

- **Consistent model rankings and scores** (t1912_2): Statistics, model pickers, settings and `list-models` read the shared counters consistently. Shown scores use the recorded all-time average when ratings exist, retaining the configured starting score otherwise.
- **Statistics updates leave task data alone** (t1912_4): Usage and satisfaction updates write directly to the statistics store and report whether a count was recorded. A recorded update whose total cannot be read is reported without prompting a duplicate retry.
- **Explicit task-data publication** (t1912_3): Workflows publish saved task changes at their stop and completion points, including deferred work, QA and model updates. A failed push leaves a clear retry reminder.
- **Safer agent request submission** (t2275): Minimonitor rechecks and sitrep requests share submission checks that verify the intended prompt remains in the composer before pressing Enter. Changed or unreadable drafts hold submission, and uncertain post-submit content produces a warning without a duplicate retry.
- **Choose Codex question-server setup** (t2297): Setup explains the question server, offers a separate choice and remembers it, with explicit install and removal flags. Codex skill entry points load the tool mapping first, and projects without the server ask workflow questions in ordinary prose.
- **Guard shadow recheck submission** (t2309): Minimonitor verifies the shadow agent's run identity and mode when sending Enter. Frozen or unreadable targets hold the recheck, while replaced runs or unacknowledged submission stop automatic retries with an explanation.
- **Discuss crash recovery from sitrep** (t2318): Press `w` on a recovery item to ask the sitrep agent about crashed work, including items without an explicit discussion theme.
- **Simpler TUI switcher list** (t2320): Diff Viewer no longer appears in the TUI switcher.

### Documentation

- **Brainstorm recovery and deletion** (t1879): Added recovery steps for stuck agent output, command-line deletion guidance, the full subcommand reference and the Running-tab retry key.
- **Model statistics storage and scores** (t1912_6): Explained the shared statistics store, migration messages, starting and shown scores, and how model updates and configuration transfers handle counters.
- **Clearer concepts and task workflows** (t2258_3, t2258_4): Restructured concept and task-workflow pages around their intended readers, with focused references for advanced details. Added command references for Chat Linker and skill runs, and corrected behavior claims against the code.
- **Focused parallel-work guides** (t2258_9): Shortened freeze-and-restore, trail and sitrep workflows into focused procedures, with detailed behavior moved to their references and failed-restore guidance corrected.
- **Sitrep crash-recovery guide** (t2299_4): Documented recovery categories, evidence age, resume ordering and incomplete refresh results. The sitrep agent can discuss crashed work while leaving recovery-item maintenance to the detector and refresh tools.

### Tests

- **Statistics documentation drift checks** (t1591): Added checks that documented layouts, CSV columns and report sections match the statistics commands.
- **Shadow prompts at narrow widths** (t2280): Added measured composer captures and regression coverage at common shadow-pane widths for Claude Code, Codex and OpenCode. Corrected prompt matching for genuine hyphen wrapping while rejecting inserted line breaks.

## v0.41.0

### Features

- **Check whether a task's premise still holds** (t1663_1, t1663_2, t1663_3, t1663_4): Tasks with file references or verification targets now record a code baseline when created. When you pick one through the shared workflow, an advisory check shows relevant changes and unresolved evidence so you can continue, replan, postpone or choose another task; baseline updates require verified task ownership.
- **Freeze, black-screen and silence triage** (t1893_2): Screen-recording bug analysis now highlights freezes, black frames and silent intervals, with duration bounds when the recording ends before an interval does.
- **Exact frame extraction** (t1893_3): Extract native-resolution frames at chosen times or across a range, with crop geometry and timestamps you can use for follow-up analysis. Reports also flag extraction limits and image-reading budgets.
- **Contact sheets from image folders** (t1893_4): Turn a folder of screenshots or edited frames into labelled contact sheets with natural ordering, readable labels and warnings about missing or changed frames.
- **Visual frame picker** (t1893_5): Build a self-contained browser page to select frames, add notes and mark regions. Copy the selection back into an agent conversation, with source coordinates when the frame geometry can be verified.
- **Analyze image sequences** (t1893_6): Run bug or animation analysis on a folder of still images using timestamped names or a supplied frame rate. Reports identify gaps, mixed image sizes and timing estimates that the sequence cannot support reliably.
- **Task relations and related-work checks** (t1981_1, t1981_3, t1981_5): `ait relations` stores and explains connections between tasks, and the shared workflow uses available relations to surface related work and offer context notes to affected tasks. The opt-in analysis worker includes spending limits, but its built-in candidate generator and automatic analysis triggers are still pending.
- **Review potentially obsolete tasks** (t1981_6): `ait obsolete` shows evidence that a task may already be covered or no longer needed, and lets you review or dismiss assessments. Completed work can trigger new assessments when analysis is enabled; suggestions remain advisory.
- **Shared monitor status service** (t2034_3, t2037_1, t2037_2, t2037_3, t2037_4): Monitor, minimonitor and applink now share a status service per tmux server and framework version, with reconnects and a local fallback. Status streams can also be recorded and replayed for diagnosis.
- **Searchable trail selector** (t2173_2): Choose a trail in a two-pane dialog with title search and a scrollable preview, and rescan where supported.
- **Add a minimonitor from the switcher** (t2174): Press `M` in the TUI switcher to open a minimonitor beside the selected TUI, including when automatic companions are disabled.
- **Persistent repository sitrep** (t2175_1, t2175_2, t2175_3, t2175_4): `ait sitrep` keeps pending work, questions, push reminders and trail watches in a local store with backups. It collects finished agents' wrap-ups, refreshes task and push status, and opens a dedicated window with a Claude Code sitrep agent.
- **Harvest an agent before closing it** (t2175_5): Press `h` in monitor or minimonitor to collect an agent's wrap-up, review the result and then close that same run. Press `S` to open sitrep; monitor also shows its current action count.
- **Sitrep TUI** (t2211_1, t2211_2, t2211_3): The sitrep window now includes a TUI beside its agent and minimonitor. Browse items, sources and Q&A, refresh or dismiss items, restore damaged stores, respawn the agent, launch a task or open its board card.
- **Send requests from sitrep** (t2211_4): Request triage, explanations, trail work or a custom answer from the sitrep TUI. Delivery checks the target agent and its input before submitting a request, and reports when it cannot confirm delivery.
- **Jump from sitrep to a trail card** (t2211_10): Open a task's trail from sitrep with its card focused. Compatible running trails windows accept the same focused-task request.
- **Collapsible minimonitor help** (t2212): Press `x` to collapse the key hints to one line, with the choice remembered between launches. Press `H` for the full key-help dialog.
- **Minimonitor project jumps and phase filters** (t2217): Shift+Up/Down jumps between project groups. Shift+Left/Right cycles through planning, implementation, post-implementation, parked and frozen agents.
- **Find contributions from external authors** (t2235): GitHub contribution discovery now finds issues by their embedded contribution metadata as well as their label. The CI workflow handles newly opened issues and adds the label when possible; setup can refresh an unchanged older GitHub workflow.
- **Notify issues after a release is published** (t2261_1, t2261_2): The release command now waits for publication and runs `ait release-notify` to comment on resolved linked issues. Notifications require the designated machine and a published release with its required assets; completed notifications are tracked and existing comments are checked before retrying.
- **Fable 5.2 model choices** (t2268): Registered Claude Code Fable 5.2 and its 1M-context variant. Fable 5.1 is marked as superseded by Fable 5.2.

### Bug Fixes

- **Unreadable project registries** (t2163): Discovery keeps running when a project registry or configuration is not valid UTF-8. `ait projects` refuses to rewrite an unreadable registry.
- **Brainstorm appears once in the switcher** (t2166): A running brainstorm window no longer appears in both the TUI and agent lists.
- **Merge-lock contention** (t2167): Waiting merges poll less aggressively with staggered delays, so waiters no longer starve the current holder's lock release.
- **Standalone engine integrity builds** (t2171): Export-integrity checks no longer fail when Go tries to read VCS information from a scratch copy.
- **Setup and upgrade ignore rules** (t2177, t2178, t2184, t2185, t2188, t2191, t2197): Upgrades install missing local-store ignore rules, and setup repairs missing task-data rules individually, including CRLF files. Task-data patterns are anchored to the repository root, and unusable ignore files are refused or reported before they can cause a hang or an unsafe write.
- **Deeply nested trails** (t2177): Invalid trails with excessive nesting now produce a validation error instead of crashing the reader.
- **Switcher shortcuts and remapped keys** (t2180): The git shortcut now checks availability in the selected project. Remapped keys containing markup characters display literally and no longer break the switcher's hints.
- **Strict archive scanning** (t2190): Sitrep no longer silently skips archived records that lack frontmatter; the three legacy records in this repository were migrated so scans remain complete.
- **Model-picker statistics** (t2194, t2200): Recent model rankings now follow the calendar correctly, and the most-used list counts usage across operations. `ait codeagent list-models` reads all-time scores from the newer bucketed statistics format.
- **Agent helper permissions** (t2198): Corrected parallel-admission helper permissions and added the missing gate-record permission, avoiding unnecessary permission prompts.
- **Accurate recording summaries** (t1896, t2202): Animation summaries only claim an edge signal when one exists. Segment windows stop at the normalized video end, including videos with a nonzero start time or longer audio.
- **File references preserve YAML values** (t2209): File references containing commas, brackets or other special characters now survive reads, updates, folds and archives without being split or rewritten incorrectly.
- **Valid task labels and large artifact listings** (t2214): Label entry rejects words YAML would interpret as numbers, booleans or null. Git-branch artifact listings no longer overflow the argument limit because of inherited exported variables.
- **Readable recording contact sheets** (t2219): Labels no longer overlap for narrow crops. Sheets adapt their layout and report the frames each sheet contains.
- **Minimonitor follows the correct pane** (t2227): Following and agent actions now use confirmed pane membership, so window renumbering cannot make a minimonitor target another agent.
- **Switcher targets survive renumbering** (t2230): Switching windows and adding companions now use stable window or pane identities. Failed selections keep the switcher open and show a warning.
- **UTF-8 tmux clients** (t2236): Framework tmux clients now explicitly use UTF-8, preserving non-ASCII text and terminal output under non-UTF-8 launching locales.
- **Name undecodable images** (t2238): Image-folder analysis identifies the file FFmpeg cannot decode and explains when an animated WebP must be replaced with a still image.
- **Extract large frame selections** (t2239): Large frame requests no longer exceed FFmpeg's expression-depth limit. Extraction runs in bounded batches and retries when a batch boundary cannot be established reliably.
- **GitLab contribution visibility** (t2241, t2250): Contribution discovery now finds metadata-bearing GitLab issues whose labels were silently dropped. Creation warnings also recognize work-item links and HTTP installations.
- **Exact tmux control sessions** (t2242, t2245): Monitor control connections no longer attach to a similarly named session or continue serving a different session after tmux switches the client.
- **Contribution checks handle backend failures** (t2247): GitLab checks stop when the required token is missing. Retired Bitbucket contribution checking now reports its removal, and setup warns about leftover CI jobs.
- **Complete contribution comment lookups** (t2252): GitLab overlap checks read every comment and label page, avoiding duplicate comments caused by incomplete reads or broken pipes. Contribution review reports partial reads.
- **Child archive reasons stay on the child** (t2254): Archiving a child as obsolete or otherwise dropped no longer gives its automatically archived parent the same reason. Parent completion and related-work notifications reflect which children actually landed.
- **Monitor client lifecycle** (t2259, t2267): Cancelling one caller's startup wait no longer cancels shared monitor startup. A closed client cannot restart itself or open another connection on a later read.
- **Restarting an older monitor version** (t2262): Restarting a status server for a different framework version only retires it; the current installation no longer starts its own code under that older version's identity.
- **Reject malformed artifact identifiers** (t2269): Artifact handles, hashes and backend names ending in a newline are refused consistently, including by attachment and trail commands.

### Improvements

- **Independent monitor views** (t2034_2): Each monitor client keeps its own session filter and parked-agent view while sharing status collection. A minimonitor or applink subscription can keep its followed panes captured.
- **Review uncertain sitrep captures** (t2175_6): Captures the wrap-up parser cannot confidently interpret are retained for sitrep review, with commands to inspect, replay and export cases.
- **Sitrep agent focuses on discussion** (t2211_5): Routine refresh, dismissal and restore actions now belong to the TUI. The agent concentrates on triage, explanations, trail work and answering questions, including requests for a selected item.
- **Clearer sitrep lists and details** (t2211_8, t2211_9): Items show what to do next, how to do it, creation time, priority and effort. Click selects without opening; label filters and visible done/hidden counts make larger lists easier to navigate, and source Markdown has rendered and raw views.
- **Monitor server status and restart** (t2246): `ait monitor --server-status` shows running shared status servers, and `--restart-server` retires a verified server and ensures a replacement for the installed version. Existing clients reconnect, and upgrades print a restart hint.
- **Outdated GitLab CI hints** (t2249): Setup warns when an existing contribution-check job would miss unlabeled issues or use unsupported date commands, while leaving your CI configuration for you to update.
- **Documentation review skill** (t2258_2): Added `/aitask-doc-review` and integrated it into the documentation-update gate. Reviews check the intended reader level and prose, with fresh-reader tests and review results shown before saving.

### Documentation

- **Premise-staleness guide** (t1663_5): Added guidance on when the advisory check runs, how to read its evidence, how baselines are seeded and what unattended workflows do.
- **Task-relations design and search analysis** (t1981): Documented the relations and obsolescence design, plus an analysis of task-search approaches for future implementation.
- **Sitrep window and TUI guides** (t2211_6): Added how-to and reference pages for the three-pane sitrep window, its actions and agent requests, with board and trail navigation examples.
- **Shared monitor service guide** (t2256): Explained status sharing, reconnects, version-specific servers and restart commands across monitor, minimonitor and applink.
- **Reader levels and prose guidance** (t2258_1): Defined documentation reader levels, page types and prose rules so introductory pages and detailed references serve their intended readers.

### Performance

- **Cached trail discovery** (t2173_1): Trail discovery now reuses a persistent cache keyed by content, avoiding repeated archive scans while invalidating changed inputs.
- **Less minimonitor redraw work** (t2183): Unchanged cards stay mounted, changed cards update in place where possible, and scroll restoration runs only when layout can change. This reduces CPU use during routine refreshes.

### Tests

- **Project registry and lock coverage** (t2164, t2165): Added regression coverage for releasing project locks on errors and fixed registry fixtures under temporary paths containing spaces.
- **Shadow wording experiment** (t2179_1): Added a reproducible harness and pilot for comparing the shadow skill's question wording, with replay fixtures and evaluation records.
- **Frozen-agent and applink fixtures** (t2181, t2189, t2232): Updated fixtures to match current agent identity and applink status requirements, restoring checks that previously failed before completion.
- **Portable test imports** (t2195): Corrected test bootstraps so sibling test helpers import consistently in isolated runs.
- **Live harvest-and-close coverage** (t2206, t2207): Added live tmux coverage for harvesting before close, refusal cases and replacement-agent protection, and corrected temporary-path expectations on macOS.
- **Reliable TUI readiness checks** (t2210, t2218, t2220, t2225, t2233): UI tests now wait for the state they assert and isolate shortcut registries, process arguments and startup conditions instead of depending on timing or test order.
- **Shell test reliability** (t2215, t2240): Fixed assertion helpers that could misreport under pipefail and guarded test directory changes so a failed change cannot run checks in the wrong directory.
- **Clean framework fixtures** (t2226): Test fixtures exclude Python bytecode caches, and engine-build failures now produce an explicit failed check.
- **Image-input compatibility** (t2229): Verified image-folder analysis on FFmpeg 5.1.1, 7.0.2 and 9.0.2, confirming the documented FFmpeg 5.1 minimum for this mode.
- **Meaningful UI latency checks** (t2267, t2270): Scratchpad and frozen-agent tests measure key handling and painting without including the test driver's idle waits. Added controls for unnecessary redraws, stale search highlighting and incomplete selection cleanup.

### Maintenance

- **Refresh the Go engine export** (t22): Updated the exported engine sources from the dedicated engine repository and removed development-only tests and benchmarks from the export.
- **Retire legacy engine checks** (t2172): Removed post-cutover checks that now belong to the engine repository and documented which public interface evidence remains mirrored here.

## v0.40.1

### Features

- **Supervised test-map runs** (t1854_6): On Linux, each `ait testmap` runner now runs under its own dedicated supervisor. Processes a test leaves behind are stopped and reaped when the runner finishes, including daemons that detach into their own session. Each record states its containment, and a supervisor failure stops the whole run rather than letting it continue unsupervised.
- **Built-in bash-file runner** (t1854_8): The new `bash-file` builtin runner treats each tracked shell test script as one unit. It runs each script under its timeout and records pass or fail plus per-unit logs. Linux only.
- **Built-in pytest runner** (t1854_9): The new `pytest` builtin runner reports every test case by its exact pytest node id, including modules skipped at collection and setup or teardown errors. It works with pytest-xdist and needs pytest 8.x on CPython 3.10 or newer.
- **Built-in suite runner** (t1854_12): The new `suite` builtin runner runs a whole-suite command with `bash -c` as a single aggregate unit. It refuses any configuration where its result would be silently dropped.
- **Test-map code modules** (t2131_3): `ait testmap` now has a code modules table, inferred from your codemap and Gradle projects, and a `modules` verb (`--list`, `--explain <path>`, `--scan [--apply]`, `--json`). Once you declare a table, `check` reports `MODULES_DRIFT` when the table is out of date and `MODULE_CONFLICT` when modules overlap.
- **GPT-6.1 Terra and GPT-6 Astra** (t2159): Codex can now use `gpt6_1_terra` and `gpt6_astra`. The OpenCode model list was refreshed with 10 new models, including GPT-6.1 Terra. GPT-5.6 Terra is recorded as superseded by GPT-6.1 Terra.

### Bug Fixes

- **Agent panes find the right tools under mise** (t1689, t2144): A self-referential `mise x` wrapper in `~/.local/bin` can no longer send a tmux-launched agent into an endless loop, whatever PATH order the launching shell had. The fix moves only `~/.local/bin` entries that come before mise's entries to just after them. In every other case the pane gets exactly your PATH.
- **Metadata pushes retry only on a real race** (t2134): When updating task metadata, a push is now retried only when someone else pushed first. Any other rejection, such as a refusing hook, fails at once with git's message. When retries run out, you see the last push error.
- **Setup repairs venvs whose version check fails** (t2135): When `ait setup` cannot check package versions in one of its Python environments, it now repairs that environment instead of treating it as healthy. If the repair does not fix it, setup reports "version check failed".
- **Stats TUI: Enter on Cancel and Tab cycling** (t2155): In the stats TUI's pane selector, Enter on the Cancel button now cancels instead of saving. Tab and Shift+Tab cycle between panels again, now including the content pane. While a dialog is open, Tab stays in the dialog.
- **Runners refuse `#` and `@` in test paths** (t2145): The bash-file and pytest runners now refuse a test file whose path contains `#` or `@`, and name that file. Before, they listed it as a unit that could never pass.
- **Tests pass on macOS** (t2142, t2146, t2151): Live tmux tests no longer fail on macOS because of an over-long socket path. Live-holder tests now expect the result that matches the process token macOS records. The sync scan-failure test injects its fault in a way that also works on macOS.
- **Go engine tests reliable on CI and any git** (t2148, t2158, t2160): The process-supervision tests no longer leave processes running on hosted runners where `/bin/sh` is dash. `TestHistory` now passes with any git version. Hang-guarded tests no longer stall under `-race`: the builtin runner tests went from about 11 minutes to 39 seconds.

### Improvements

- **Live-holder checks work on macOS** (t2152): macOS now records a precise process identity for lock holders. `ait note --with-live`, sync's live-lock pane naming and the lock gate can therefore tell whether a holder is still alive, as on Linux. Locks taken before this release keep reading as unknown until they are taken again.
- **Wrapper-directory limitation documented** (t2153): The tmux gateway docs now state that only `~/.local/bin` wrappers are handled, and list the PATH orderings that were tested.

### Tests

- **Slow-start retries in bounded-run tests** (t2147): Tests that read a fixture's pid after it exits now retry with longer deadlines when the fixture starts slowly, instead of flaking.
- **Local dash-parity check** (t2154): `goengines/ci/dashcheck.sh` runs the Go engine suite in a container set up like the hosted CI runner, with dash as `/bin/sh`. This lets you catch CI-only failures locally. It needs docker.

### Maintenance

- **Go engines as an export target** (t2138): CI now runs in one of two modes, chosen by `goengines/EXPORT.txt`. A new export-integrity check verifies that the exported engine source matches its record and builds on its own.

## v0.40.0

### Features

- **Routine fetches skip the artifact store** (t2099): In a repository using the `gitbranch` artifact backend, `git fetch`, `ait sync`, `ait setup` and data init no longer download the artifact store branch. The new `ait artifact fetch-exclusion apply` sets this up, and `ait settings` re-applies it when you save. When the exclusion cannot be confirmed, `ait sync` defers with `DEFERRED:fetch_exclusion:<reason>` instead of fetching the store.
- **Syncer offers an agent when main needs help** (t2126): In `ait syncer`, `u` on the main branch now works on a dirty tree, as a fast-forward that never overwrites ignored files. A diverged pull, a rejected push, or a repository with recursive submodules opens an "Automatic update needs assistance" dialog that can launch an agent with the repository, branch, upstream and reason filled in.
- **Test-map per-case results** (t1854_2): Runners can now declare `accounting: cases` and report a result for each test case. `ait testmap run` checks those results against the cases the runner listed and prints `DISCOVERY:`, `CASES:` and `RUN_ACCOUNTING:` lines. A stale or replaced report is refused.
- **Test-map recursion guard** (t1854_7): An `ait testmap` run started from inside a test that another `ait testmap` run is executing for the same repository is now refused with `RUN_ERROR:recursion|<root>`, instead of recursing.

### Bug Fixes

- **Setup and install never commit your unverified changes** (t1747_4, t2116): When `ait setup` or `install.sh` cannot verify which files were already modified before it ran, for example because git fails to read the index, it now refuses its framework commit instead of possibly sweeping your uncommitted work into it.
- **Commit-refusal hints name the paths** (t2120): Those refusals, and the related "not committed" warnings, now tell you to commit the listed paths yourself. Re-running setup would leave them uncommitted.
- **Crew git never strands or concludes an unfinished merge** (t2028): Crew add-work, set-mode and runner commits now refuse to commit into, conclude or push a crew worktree that is mid-merge or mid-rebase. A stopped rebase is left in place and reported.
- **Crew runner status conflicts merge automatically** (t2029): A crew pull whose only conflict is the runner's `_runner_alive.yaml` status file is now resolved and merged, instead of deferred.
- **Freeze keeps a Codex session started at a shell** (t2077): Freezing a Codex agent that you started by typing `codex` at the pane's shell prompt now records its session instead of clearing it. A Codex suspended with Ctrl-Z is not mistaken for one that is gone.
- **Shadow pane bound to the pane it launched** (t2087): A shadow is now bound to exactly the pane its launch created. When that pane cannot be confirmed, you get a warning or an error, never a binding to the wrong pane.
- **Claude panes with a version as their command** (t2096): Claude panes whose tmux command shows a version number (such as `2.1.306`) are now recognised as Claude. The minimonitor's `L` refusal now says whether the followed agent could not be identified or is not supported.
- **Engine home rollback survives a closed output** (t2106): An interrupted `ait engine home --migrate` now finishes its rollback with the right exit status even when nothing is reading its output. A blocked rollback saves its restore steps to `$AITASKS_HOME/.home_restore` and announces them with `HOME_RECORD:`.
- **Hand-started agents record their CLI** (t2109): The session hook now records which CLI a hand-started agent runs, taken from the session's own transcript. Restoring a frozen agent whose CLI is unknown or different is refused instead of launching the wrong one, and `ait frozenagent` explains why and names the re-pick key.
- **Branch names read correctly beside a same-named tag** (t2123, t2132): Detecting the primary branch, and every place that reads the current branch name, now uses the full ref. A tag named like a branch no longer turns `main` into `heads/main` and breaks merges, worktree checks, sync, pulls and pushes.
- **Plan headers record the right branch** (t2124): Plans written on the current branch now record the branch actually checked out, and plans under `--worktree` record the task branch, instead of the detected primary branch.
- **Single-branch clones get a working data branch** (t2127): `ait setup` and data init in a `--single-branch` clone now create `aitask-data` with a working upstream. They use the data-branch layout, and `ait sync` really pulls task data.
- **Syncer failure output shown verbatim** (t2129): The syncer's failure dialog no longer swallows bracketed git output such as `[rejected]`.
- **TUIs no longer hang on zero-width characters** (t2133): `ait setup` now installs `rich` 14.3.3 or newer, which fixes a hang when rendering text with zero-width characters, such as some Markdown tables. `ait upgrade` reports outdated Python dependencies and points you to `ait setup`.
- **Sync timeouts contained on macOS** (t2113): On macOS, a sync action that times out once again stops every process it started.
- **Tests pass on macOS** (t2095): Nine shell test files that failed on macOS now pass.

### Improvements

- **Setup moves the legacy per-user root** (t1939): `ait setup` now moves the legacy `~/.aitask` root into `$AITASKS_HOME` (`~/.aitasks` by default) as its last step. Opt out with `--no-home-migration` or `AIT_HOME_MIGRATE=0`. `install.sh` and `ait upgrade` only print a hint.
- **Codex session capture on macOS** (t2048): Freezing a Codex agent now verifies and captures its session on macOS, as it does on Linux.
- **Trail detail shows the task** (t2111): The trail entry detail in `ait trails` and the board's By-Trail view now opens with a task header (title, status, priority, effort, type and labels), archived tasks included. Press `o` to read the task description.
- **Trail generation time in the banner** (t2112): The trails banner now shows when the trail was generated, in your local time.
- **Minimonitor phase symbols and colours** (t2128): Each workflow phase in `ait minimonitor` now has its own symbol and colour, in the agent list and on the pinned card. IMPLEMENT is green.
- **Shared hang guard for engine tests** (t1854_5): The test-map engine's hang watchdog for process-starting tests is now shared by every engine package, and preflight checks each package that uses it.

### Documentation

- **Test-map code modules design** (t2131_1): The test-map design proposal now describes flat code modules (from a codemap, Go, Python and Gradle) and the `--widen-modules` flag.

### Performance

- **Settings save stays responsive** (t2125): Saving the Artifacts tab in `ait settings` now applies the fetch exclusion in the background, so the UI does not freeze. A newer save supersedes an older one, and an apply that hangs is stopped after 30 seconds.

### Maintenance

- **Artifact storage lifecycle decisions** (t1890): Recorded the design for artifact storage: what gets downloaded, routing, pinning, cleanup and compaction. The artifact command docs gained a "What gets downloaded" section.

## v0.39.0

### Features

- **Git-branch artifact backend** (t1231_1): `ait artifact` can now keep artifact blobs on a dedicated branch of your repository (the `gitbranch` backend), shared through `origin`. `ait artifact gitbranch-migrate --from <old> --to <new>` moves a store to a new branch and leaves the old one readable but closed to writes. If it fails partway, it prints a command to resume.
- **Artifacts tab in Settings** (t1231_2): `ait settings` has a new **Artifacts** tab (`k`) where you choose the default artifact backend and the `gitbranch` branch name. Branch names are checked before saving, and changing one shows the exact migrate command to run.
- **Test-map variant axes** (t1853_4): Runners can now declare a variant axis, so one test unit runs once per value (such as a platform or flavor). The new `ait testmap axes` command lists, explains and checks the declared axes. A change to a value that is not declared never selects fewer tests.
- **Test-map scopes, areas and classify** (t1853_5): Test annotations can now give a test a kind and scope it to named areas. `ait testmap areas` lists areas and imports them from a codemap, and `ait testmap classify --suggest` proposes kinds. `scan` records the scoped rows, and `check` reports dead, conflicting or invalid scopes.
- **Test-map adoption tables** (t1853_6): Covers lines written by `annotate` and `verify` now get provenance rows, written before the test file. `ait testmap check` prints `SEEDED:` / `ADOPTED:` summaries and reports shadowed, rejected or orphaned rows.
- **Test-map cost ledger** (t1854_4): `ait testmap run` now records how long each test unit takes. The new `ait testmap costs` command reports per-unit estimates, the full-suite p95 and a suggested gate timeout. Only runs on a tree that can be trusted count toward these numbers.
- **Gate verifier errors and environment** (t1859_1): A build or test command run by a gate can now report an error, which is distinct from a failure: exit 75 means refused, exit 3 means errored. Commands also receive `AIT_GATE_TASK_ID`, `AIT_GATE_RUN_ID` and `AIT_GATE_RESULT_FILE`. A one-line result written to that file appears in the gate ledger, cleaned and capped at 200 characters.
- **Scratchpad notes store** (t2073_1): Each task can now have a private notes store, kept out of git and deleted automatically when the task is archived.
- **`ait scratchpad` notes editor** (t2073_2): Added `ait scratchpad`, a small notes editor for a task. It autosaves shortly after you stop typing, saves when you quit (`ctrl+q`) or close the pane, and opens read-only if another pad already holds the notes.
- **Notes pane from minimonitor** (t2073_4): Press `o` in `ait minimonitor` to open a notes pane bound to the agent you're following. It closes with its agent and never appears in agent lists. Its position and height are set with `tmux.scratchpad_position` and `tmux.scratchpad_height`.

### Bug Fixes

- **`./ait git pull` cleans up after itself** (t1739): `./ait git pull` now always runs without autostash. It carries your `-c` options through every step and warns when it cannot confirm that the pull finished cleanly. It refuses options it cannot handle safely: interactive rebase, `--edit`, `--autostash`, and `-C` / `--git-dir` / `--work-tree`.
- **`./ait git -c … push` works** (t2063): Pushes with options in front, such as `./ait git -c http.proxy=… push`, now go through the normal best-effort push with your config applied. A repository config that git cannot read is reported as a failure, not as "no remote".
- **Merge-mode pulls abort their own stopped merge** (t2064): With `pull.rebase=false`, a `./ait git pull` whose merge stops (on a conflict or a signing failure, for example) is now aborted, so the data worktree is not left mid-merge. A deliberate `--no-commit` pause is left as it is.
- **Sync reports a failed remote check** (t2070): When `git remote` itself fails, for example on a config git cannot read, `ait sync` and task-data convergence now report a failure with git's error. Before, they silently treated the repository as having no remote.
- **Archive temp dirs always cleaned up** (t2032): Commands that read a task from an archive bundle no longer leave temporary directories behind when they set up their own exit handlers. `ait note` and `ait gate` now refuse a task that exists only inside an archive bundle.
- **Exit handlers see the real exit status** (t2071): Cleanup steps added in front of a transaction's exit handler now receive the command's real exit status instead of a reset one.
- **Remote drift check reports its own failures** (t2061): When the remote drift check before implementation cannot run (`EXTRACT_FAILED` or an incomplete run), the workflow now says so and asks how to proceed. It no longer reads that as drift or as no drift, and the deferred-plan marker is cleared.
- **Drift check status survives errexit** (t2085): The remote drift check step now records its exit status even under `set -e`, so a failing check reports its result instead of stopping early.
- **`ait ide` restores every project's frozen agents** (t2039): `ait ide` now offers frozen agents from every registered project, grouped by project with a prompt for each, and every restored agent gets its minimonitor. Two minimonitors are no longer spawned for the same window.
- **Task title on frozen agent rows** (t2042): Frozen agents in `ait monitor` and `ait minimonitor` now show their task title, just like live ones.
- **Restored agents can be frozen again** (t2045): An agent whose restore was confirmed during reconcile no longer refuses a new freeze with "already frozen".
- **Restore checks that frozen marks were cleared** (t2062): A restore now confirms that the pane's frozen stamp and attempt mark were actually removed, and reports any that remain. Reconcile repairs a stale stamp on a live agent, so the agent can be frozen again.
- **Attempt mark cleared after a retried reconcile** (t2066): A restore confirmed after an earlier failed reconcile attempt now also clears the pane's restore-attempt mark.
- **Frozen-agent records read exactly** (t2067): Restore, reopen and drop now read stored agent records exactly as written. Values with spaces, newlines or `|` (such as a window name padded with spaces) are no longer changed.
- **Codex freeze for daemon-routed agents** (t2046): Freezing a hand-started Codex agent that runs through Codex's shared app-server daemon no longer keeps a session id it cannot verify. Such agents come back by re-picking the task, as the freeze docs now explain.
- **Frozen restore keys only in the viewer** (t2054): You now restore or re-pick a frozen agent only from `ait frozenagent`. The minimonitor's `R` and the monitor's `p` are gone, and the monitors point you to the viewer instead. Picking a task while following a frozen agent no longer offers to kill it.
- **Monitors stop treating frozen agents as running** (t2057): The pick dialog no longer warns that a frozen task is "already running", and picking the next task never kills a frozen stand-in. If the frozen state cannot be checked, nothing is killed.
- **Frozen agents protected at kill and restart** (t2065): An agent that gets frozen while a kill or restart confirmation is open is no longer killed, which would have lost its capture. Applink refuses remote kills of frozen panes.
- **Restart never starts a duplicate** (t2075): In `ait monitor`, if the old agent cannot be killed during a restart, you get a warning and nothing new is launched.
- **Failed sibling-pick kill reported** (t2078): When picking a sibling task cannot kill the old agent, `ait monitor` and `ait minimonitor` now say so and keep focus on that agent.
- **Helper panes close with their agent** (t2088): Killing an agent directly from the monitors, or dropping a frozen agent, now also closes its shadow and scratchpad panes. Each kill re-checks the pane first, so a pane that was re-bound or reused in the meantime is left alone.
- **Shadow phase stays on its own tmux server** (t2043): A shadow's phase lookup no longer picks up a value from a pane on another tmux server that happens to have the same pane id.
- **Minimonitor returns to its width** (t2050): When its window grows, the minimonitor pane now goes back to its configured width instead of staying wide.
- **Trail card double-click crash fixed** (t2089): Double-clicking a parent card in `ait trails` or the board's By-Trail view no longer crashes with an `expanded_tasks` error.
- **Kotlin shebang scripts scanned correctly** (t2030): `ait testmap` now skips a leading `#!` line in `.kt` and `.kts` files instead of letting it hide the file's dependencies. A file with lone carriage-return line endings is flagged as one the scanner cannot analyse.
- **Test-map runs from a subdirectory registry** (t2080): When `aitestmap/` lives in a subdirectory, `ait testmap run` now records modified files relative to that directory, so such repositories get cost estimates. Changes outside the registry root still keep a run out of the estimates.
- **Count checks pass on macOS** (t1751): Several tests no longer fail on macOS because BSD `wc -l` pads its counts with spaces.
- **Test suites no longer leak temp dirs** (t2031, t2055): The docs-vocabulary test and 20 more test suites no longer leave fixture directories in the temp folder after each run. A repo-wide check stops new leaks.
- **Pipefail test checks no longer flaky** (t2053, t2056): Test checks in 19 files no longer fail at random because `grep -q` exits early and the writer feeding it dies of SIGPIPE under `pipefail`.
- **Stale test guards fixed** (t2060, t2079): The merge-driver guard now finds the driver wherever it is called. Three tests now pass the cd-guard lint.

### Improvements

- **Crew git can't hang or prompt** (t2024): Every crew fetch and push now has a timeout (`AIT_CREW_GIT_TIMEOUT`, 10s by default) and can no longer stop on a password or SSH prompt. On a timeout, brainstorm's add-work reports the state it left behind. Release blog posts are now dated by the exact release time, so a late-night release no longer gets a post dated in the future.
- **Crew branch deletion can't hang** (t2036): Deleting crew branches on `origin` (crew cleanup, brainstorm delete, and the brainstorm TUI) now times out instead of hanging on a remote it cannot reach.
- **Sync and drift check use the shared git timeout** (t2035): `ait sync`, the remote drift check and release lookups now run git through the shared time-limited runner. It kills hung transports and blocks credential prompts. Set `AIT_SYNC_ALLOW_PROMPT=1` to allow prompts for `ait sync`.
- **Codex restores confirmed from the open session** (t2040): A restored frozen Codex agent is now confirmed by the session it opens, so the restore finishes quickly without sending a prompt. A late hook acknowledgement is never refused.
- **Session hook records only its own pane** (t2047): The SessionStart hook now records a session only when it fires from inside its pane's own process tree. Codex agents routed through the shared app-server daemon are no longer recorded against the wrong pane.
- **Frozen-agent viewer re-pick key is now `P`** (t2049): In `ait frozenagent`, re-pick moved from `p` to `P`.
- **Shadow `>q` helps you decide** (t2094): The shadow's `>q` is now "Help me decide what to do now". It explains the situation in simple words, then gives options and a suggestion when a question is on screen, or next moves and a recommendation otherwise. `>e` now only explains.
- **Shadow concern blocks labelled** (t2072): Each shadow concern block now has a line above it naming the kind of review: plan challenge, plan assumptions, error diagnosis or implementation.
- **One rule for helper panes** (t2073_3): Shadow and scratchpad panes are now recognised by one shared rule, so they never show up as agents. The minimonitor's sibling fallback skips them too.
- **Test-map eligibility covers implicit inputs** (t2081): Cost tracking now accounts for files a test reads without naming them, such as Python `__init__` / `conftest` files, Go module and package files and Gradle scripts, and for dynamic `source` / `exec`. A run is never counted toward estimates when such an input has changed.

### Documentation

- **Artifact docs** (t1231_3): New concept and command pages cover `ait artifact` and its `local`, `dir` and `gitbranch` backends. The settings docs now describe the Artifacts tab and list all nine tabs.
- **Settings key reference completed** (t2068): The settings reference now lists the Profiles and Shortcuts tab keys.
- **Scratchpad docs** (t2073_5): New pages document the scratchpad notes pane, how to open it from the minimonitor, its keys and how autosave works.

### Performance

- **Faster frozen-agent listing** (t2041): Listing frozen agents across projects now reads the session store once instead of once per agent. With 100 agents, this takes about 0.2s instead of 6s.

### Tests

- **Exhaustive merge-driver guard** (t2069): The merge-driver guard test now catches every call to the driver in the framework's shell scripts. Any call it cannot classify fails the test.

## v0.38.0

### Features

- **Test-map registry with scan and check** (t1853_1): Added the test-map registry (the `aitestmap/` files) and the `ait testmap scan` and `ait testmap check` commands. `scan` reconciles the registry with the test units found in the repository; `check` validates it (ownership, duplicate rules, expired waivers, drift) and reports problems by severity, with `--strict` failing on more of them.
- **Test-map annotations with annotate and verify** (t1853_2): Tests can declare what they cover in `testmap:` comment annotations in bash, Python, Go and Kotlin files. `ait testmap annotate` adds a stamped covers line and `ait testmap verify` re-stamps it after the source changes, touching only lines proven to be comments and keeping the file's mode and line endings.
- **Test-map dependency scanners** (t1853_3): The test-map engine now works out which files each test depends on, scanning bash, Python, Go, Kotlin, Java and Gradle sources plus external scanner plugins, with results cached by file content. `ait testmap annotate --suggest` proposes missing covers lines, and `--from-body` writes them for one test member (`--dry-run` previews).
- **Test-map run command and runners** (t1854_1): Added `ait testmap run`, which runs test units through project runners declared in `aitestmap/runners.yaml`, with per-unit timeouts and cleanup of every process a runner starts. Each run records its start and end commit and the files changed; `scan` and `check` now take their unit lists from these runners.
- **Cross-repo blockers on trail cards** (t1957_1): Trail cards in the board's By-Trail view and in `ait trails` now show when a member is blocked by a task in another registered project. Members from another project show their live status, or UNREACHABLE, from a background check.
- **Open a trail by handle** (t1957_2): `ait trails --trail <handle>` opens that trail at startup, and a running `ait trails` in tmux can be told to switch to a given trail.
- **Find linked trails in other projects** (t1957_3): Added the search behind the linked-trail jump: it finds trails in other registered projects that share members or cross-repo dependencies with the current one, and says so when it could not fully search a project instead of reporting no links.
- **Jump to a linked trail** (t1957_4): Press `L` in the board's By-Trail view or in `ait trails` to list linked trails in other projects. Picking one starts that project's tmux session if needed, opens the trail in its `ait trails`, and switches you there.
- **Prune dimensions in brainstorm** (t1983): On the Browse tab of `ait brainstorm`, press `A` → **Prune Dimensions** to create a child node that keeps only the dimensions you choose — the top N of a ranked list or a hand-picked set. No agent runs; the new node becomes the subgraph's HEAD and the source node is left unchanged.

### Bug Fixes

- **Worktrees no longer left dirty by `.aitask-data`** (t1711): Linked worktrees no longer show `.aitask-data` as untracked, which blocked worktree removal and task archiving. New installs get the correct ignore rule, and `ait setup` repairs existing ones.
- **Setup `.gitignore` commits stay scoped** (t1959): The `.gitignore` steps in `ait setup` now commit only `.gitignore`, so work another session has staged no longer rides along. If you had already edited `.gitignore`, the new rule is left on disk uncommitted.
- **Data-branch setup commits only its own changes** (t1963): When `ait setup` moves task data to a separate branch, its commit on main contains only its own `.gitignore` rules and the removal of `aitasks/` and `aiplans/`. A failed commit now warns instead of aborting setup.
- **Setup protects pre-existing changes in more cases** (t1972): `ait setup` now records your uncommitted changes whenever it might commit, so task-metadata edits on the data branch and a staged `.gitignore` in a repo with no commits are no longer swept into its commits. A staged rename in framework files is no longer turned into an added file.
- **Upgrades leave your uncommitted edits alone** (t1964): `ait upgrade` no longer puts your uncommitted edits to framework files or task metadata into its commits; it lists them as left alone. Upgrades now also apply the symlink-safe `.gitignore` repair, so linked task worktrees stop showing `.aitask-data` as untracked.
- **Sync never auto-stashes or overwrites ignored files** (t1792): `ait sync` now ignores git's auto-stash settings, so it no longer stashes and re-applies files held by live sessions. A behind-only fast-forward refuses with a clear error rather than overwrite local ignored files such as `userconfig.yaml`.
- **Task-data pulls never autostash** (t1987): With `rebase.autoStash` set, the task-data pull when you pick a task, and the retry after a rejected push, no longer stash and re-apply other sessions' task files. The fast-forward refuses to overwrite an ignored local file and tells you to move it aside and run `./ait sync`.
- **Crew pulls leave others' files alone** (t2008): `ait crew addwork`, `ait crew setmode` and the crew runner no longer stash and re-apply other agents' uncommitted heartbeat, status and command files when `rebase.autoStash` or `merge.autoStash` is on.
- **Crew branches published to origin** (t2016): `ait crew init`, `addwork`, `setmode`, the runner and `ait crew status set` now push the crew branch to `origin` with an upstream. A failed push shows git's own error, and a repository with no `origin` skips the push quietly.
- **Crew runner sees remote stop requests** (t2018): The crew runner now pulls before writing its heartbeat, so a stop request pushed from another machine is merged and honoured. Pulls never leave a half-done merge in the crew worktree, and merging diverged crew histories needs git 2.38 or newer.
- **Dir artifact store refuses a bad root** (t1283): The `dir` artifact backend now stops with a clear error when its store directory is unset, missing or not marked as a store, instead of writing blobs into an empty, unmounted share. Run `ait artifact init-store dir` once to mark a store — existing dir stores need this step too.
- **Safer shared-directory artifact store** (t1960): The `dir` store no longer writes into the empty mount point when the share is unmounted mid-operation, and no longer reports a file as deleted when the store itself has vanished.
- **Artifact rm cleans up moved artifacts' blobs** (t1286): `ait artifact rm` now deletes leftover local blobs even after the artifact was moved to another backend. If a blob it would delete has local edits or unusual git index flags, it refuses with a repair hint and changes nothing.
- **Artifacts with newlines in file names** (t1967): `ait artifact create` and `ait attach` no longer fail on a file whose name contains a newline.
- **Artifacts attach only to active tasks** (t2004): `ait artifact create` now refuses an archived owner task and names the archived file or bundle in its error. `ls`, `get` and `rm` still accept archived owners.
- **Attach refuses archived tasks** (t2011): `ait attach add` now refuses an archived task with a clear error, instead of committing into the archived file or failing with a confusing "outside repository" error. `ls` and `get` still accept archived tasks.
- **Archived-task lookups clean up temp files** (t2023): Commands that read a task packed into an archive bundle no longer leave a temporary directory behind. `ait attach rm` and `ait artifact rm` on such a task now say plainly that it is packed and cannot be edited.
- **Truncated archive bundles are skipped** (t1978): The board, stats, codebrowser and trails no longer crash on a truncated `.tar.gz` archive bundle; they skip it and keep reading the others.
- **Engine check handles unusual file names** (t1970): Verifying the test-map engine binary during install no longer fails when its path contains a newline or backslash.
- **Folding keeps folded tasks' history separate** (t1962): Folding no longer copies the folded tasks' notes and gate runs into the primary task as if they were its own; they go into a separate `## Folded History` section, and file paths in them no longer count as files the task touches.
- **Older folded tasks keep their requirements** (t1966): In tasks folded with the older layout, requirements after the notes or gate-run sections are counted again by trails and by overlap and scope checks, and folding such a task again keeps them as requirements.
- **Board edits and syncs no longer overlap** (t1947): The board refuses to open an editor while a sync is running, and a sync waits until the editor closes. A timed-out sync is stopped along with all its git processes.
- **Board and syncer wait out running syncs** (t1955): When the board suspends itself to run an agent or an interactive sync, it now refuses with a notice if a sync is running or a timed-out sync may still be changing task data. `ait syncer` blocks new syncs and recovery agents for that repo until such a sync is gone.
- **Syncer interactive sync refreshes after finishing** (t1961): In `ait syncer`, an interactive sync run from the conflict dialog without a separate terminal no longer errors when it finishes.
- **Board task operations no longer dropped** (t1994): A sync or agent launch started at the same moment can no longer silently cancel an archive, delete, rename or commit you confirmed on the board, which also left a loading overlay stuck on screen.
- **Trail jumps and launches no longer stall** (t1988): In the board's trail view and `ait trails`, a background sync or dialog command can no longer cancel a linked-trail jump, an agent launch or a refresh, which used to leave later jumps refused or `R` disabled until restart.
- **Trail owners checked consistently** (t1989): `/aitask-trail` can now refresh a trail whose owner task was archived, and creating a trail refuses an owner that is archived, in another project (`proj#42`) or nonexistent. After a refusal, the skill asks you to choose a live owner from the trail's own tasks.
- **Brainstorm focus and switcher stay in your session** (t1951): Opening a brainstorm from the board no longer jumps to another project's brainstorm window with the same task number, and the TUI switcher (`j`) no longer mistakes a session on another tmux server for yours.
- **Codebrowser focus stays in this project** (t1952): Opening a file reference in the codebrowser from a board task targets only this project's tmux session and warns instead of guessing when there is none. The launch runs in the background, so the board stays responsive.
- **Switcher agent dialogs use the selected session** (t1953): In the TUI switcher (`j`), the explore (`X`) and agent (`e`) dialogs now preselect the session chosen with Left/Right, and launching into another session moves you there.
- **Narrow launch dialog shows Run/Cancel** (t2013): In `ait minimonitor`, the narrow agent launch dialog now fits its Run in tmux and Cancel buttons on screen, and scrolls when the content is still too tall.
- **Wide launch dialog scrolls on short terminals** (t2020): The agent launch dialog in the board, monitor, codebrowser, trails, brainstorm and the TUI switcher now scrolls on short terminals, so Tab or the mouse wheel reaches Run and Cancel.
- **Window name shown for a new tmux session** (t2025): In the agent launch dialog, choosing "+ Create new session" keeps the window-name field visible, so you can see and edit the new window's name.
- **Window name shown for a blank window choice** (t2027): Choosing the blank window entry on an existing session now shows the window-name field, and the launch uses the name typed there instead of a hidden default.
- **Bracketed window names no longer crash monitor** (t2006): `ait monitor` now shows window names and task titles exactly as written in agent cards, the preview header and the kill dialog. A name like `agent-[/]x` no longer crashes the TUI, including on `k` in minimonitor.
- **Monitor shows all user text literally** (t2017): `ait monitor` and `ait minimonitor` now show session names, task titles and pane commands exactly as written in dialogs, bars, rows and toasts, without square brackets being swallowed as styling.
- **Closed shadow pane no longer reads as fresh** (t1971): The monitors no longer treat a shadow pane that has just closed as a fresh, never-analysed shadow, which could clear a standing staleness verdict.
- **Review loop waits out shadow copy-mode** (t2001): In `ait minimonitor`, the auto-recheck loop (`L`) no longer types into a shadow pane in tmux copy-mode, where the keys ran as copy-mode commands and disarmed the loop. It now holds, stays armed, and sends the recheck once you leave the mode.
- **Auto-recheck hold survives a stale delivery** (t2009): Disarming and re-arming the auto-recheck loop while a recheck is being delivered no longer resets the new loop's hold banner to ARMED, or records its next hold twice.
- **Brainstorm refreshes after section decompose** (t1995): In `ait brainstorm`, Module Decompose "From section markers" now refreshes the node list, the DAG and the module status as soon as it finishes, including after a partial failure.
- **Failed section decompose no longer stuck waiting** (t2005): A from-sections Module Decompose now checks every module's section before writing anything, and one message names every missing module. A partial failure marks the operation Error with the step it reached, instead of Waiting forever.
- **Brainstorm prune names an incomplete node** (t2019): If pruning dimensions fails while the new node is being created, the error and the operation record now call that node incomplete instead of created.
- **Settings survives mistyped config files** (t1945): Settings no longer crashes when a config file holds a value of the wrong type (such as `"defaults": null`); it names the bad file and keeps its current state. A broken file at startup gives a one-line error instead of a traceback.
- **Frozen-agent viewer selection and copy fixes** (t2003): In `ait frozenagent`, selected text is readable again, the `/` search box shows what you type, and `ctrl+c` and `y` copy the same way, showing in the footer only while something is selected.
- **Crew log viewer search box visible** (t2014): Pressing `/` in `ait crew logview` now shows the search box and what you type. Remapping a shortcut onto a key a TUI already uses no longer changes that key for other copies of the same screen.
- **Test-map annotations respect byte-order marks** (t1969): The test-map engine reads `testmap:` annotations in files that start with a UTF-8 byte-order mark, and never inserts an annotation above the mark, which used to break such Python files.
- **Gradle scanning reads strings correctly** (t1975): `ait testmap` no longer drops Gradle project dependencies, or marks a build file as dynamic, when a string contains `/*` or `//` such as a glob or URL. A file it cannot read safely is flagged so it widens test selection rather than hiding dependencies.
- **Kotlin constructor parameters not indexed** (t1976): `ait testmap` no longer records constructor parameters, as in `data class X(val email: String)`, as top-level declarations, which made `annotate --from-body` attach tests to the wrong files.
- **Delegated Kotlin properties named correctly** (t1977): A delegated property such as `val retrofit by lazy { … }` is now indexed as `retrofit`, not `lazy`, so imports of it resolve and no phantom `lazy` symbol appears.
- **Kotlin multi-dollar strings fail safely** (t1980): `ait testmap` no longer silently skips Kotlin code after a multi-dollar string such as `$$"…"`; such a file is flagged as one it cannot analyse, so it widens test selection.
- **Kotlin multi-dollar strings in test annotations** (t1990): `ait testmap` now understands Kotlin 2.2 multi-dollar strings when it reads and writes test annotations, so an annotation edit can no longer land inside a raw string.
- **Kotlin `fun interface` recorded once** (t1997): The Kotlin dependency scanner records `fun interface X` as one declaration, and no longer reads a backticked name such as `` `fun` `` as a keyword.
- **Backticked Kotlin string templates read correctly** (t1999): The scanners for `.kt` and `.gradle.kts` files now read a `` $`name` `` template inside a string, so a quote in the name no longer hides later declarations or `project(...)` dependencies.
- **Backticked Kotlin keywords no longer misread** (t2002): A backticked `` `import` ``, `` `package` `` or modifier name is no longer treated as the keyword, which could record a phantom import, set the wrong package or hide the next declaration.
- **Kotlin inline checks see past annotations** (t2012): `ait testmap` now flags Kotlin `inline` functions and `const` values even when an annotation or another modifier sits between keyword and declaration (e.g. `inline @JvmSynthetic fun`).
- **Kotlin scanner ignores brackets in strings** (t2022): The Kotlin scanner no longer reads brackets, dots or `?` inside string literals as code, which had hidden DI annotations, declarations and references. Inline properties and accessors are now flagged like inline functions.
- **Sync recovery hint pinned by a test** (t1696): Added a regression test confirming that the `./ait sync` hint shown after a partial metadata update really recovers, even while other agents hold edited task files.
- **Resume-session test survives model refreshes** (t1949): A test that broke whenever the OpenCode model list was refreshed now reads its model from a fixed test registry.
- **Markup scanner test passes again** (t2021): A test fixture's deliberately broken title was flagged by the repo-wide markup check, failing the Python suite; it is now split so the check passes.

### Improvements

- **Gate lock exit handling unified** (t1692): The gate commands now release their lock through the shared, guarded exit handler, so a later edit cannot make a failed step report success. No behaviour change.
- **Compact elapsed time on monitor cards** (t1996): The PROMPT/DONE/IDLE badge in `ait monitor` and `ait minimonitor` now shows elapsed time in at most four characters (`IDLE 5h` instead of `IDLE 18734s`), so it no longer wraps a minimonitor card.
- **Continue prompt names the new task** (t2015): After `/aitask-explore`, `/aitask-pr-import`, `/aitask-revert` or `/aitask-review` creates a task, the "continue or save for later" prompt now names it; when review creates several, it names their parent.

### Documentation

- **Trail skill explains uncommitted-file refusal** (t1709): The `/aitask-trail` skill now says what to do when creating a trail is refused because of uncommitted changes: commit or revert the file the error names.
- **Cross-repo trail docs** (t1957_5): Documented cross-repo blockers on trail cards, `ait trails --trail` and the `L` linked-trail jump on the cross-project dependencies page, linked from the trails and board pages.
- **Auto-recheck holds documented** (t2010): The minimonitor how-to now lists every auto-recheck hold banner and what to do about it, the causes that disarm the loop, and how to review past holds with `ait minimonitor --loop-log`.

### Performance

- **Faster agent-window focus** (t1950): Pressing `p` or `g` on the board, or `p` in `ait trails`, now searches only your own tmux session and the default one for an existing agent window, instead of every session on the server.
- **Repeated `L` presses don't pile up searches** (t1979): Pressing `L` repeatedly in By-Trail or `ait trails` runs one linked-trail search at a time, and only the newest result is shown.

### Tests

- **Directory-guard lint passes again** (t1965): Fixed the nine test-script sites the `cd`-guard lint flagged, so the lint passes again.
- **Trails live test ignores your tmux config** (t1974): The `ait trails` live test now starts its private tmux server without the developer's tmux configuration.
- **Hung runner tests fail fast** (t1985): A watchdog makes a hung test-map runner test fail within its own time limit with a clear `HANG:` message, instead of stalling the run for 10 minutes, and cleans up the processes it left behind.
- **Annotation conformance test suite** (t1991): Added 189 bash, Python, Go and Kotlin cases that run through the real path `ait testmap` uses to read and write annotations, kept identical to the research corpus by a CI check.
- **Watchdog reads test output in chunks** (t1993): The hang watchdog reads test output in fixed-size chunks instead of loading whole logs into memory twice.
- **Hang guard enforced for runner tests** (t1998): `ait engine test` and CI now fail when a runner test that starts processes is not protected by the hang watchdog, before the full suite can hang.

### Maintenance

- **Minimonitor rows fit 40 columns** (t1351): Minimonitor agent cards no longer wrap at 40 columns: names are clipped by on-screen width (CJK included), the shared agent prefix is dropped (`agent-pick-1351_12` shows as `pick-1351_12`), and room is kept for the scrollbar.
- **Parser research harness and baseline** (t1954_1): Added a research harness and a 213-file, 8-language corpus to measure how safely the test-map engine reads and writes `testmap:` annotations, with baselines for the current readers and three native tools.
- **Tree-sitter parsers evaluated** (t1954_2): Measured three tree-sitter runtimes as annotation readers; all were 1.3–3× over the 300 ms scan budget, and the pure-Go one refused about a quarter of real Kotlin files.
- **Highlighters, compilers and LSPs evaluated** (t1954_3): Measured syntax highlighters, native parsers, ANTLR lexers, language servers and sidecar files as annotation readers. Highlighters cannot safely authorise writes; compiler front ends are accurate but need a runtime the release does not ship.
- **Annotation-parser research report** (t1954_4): The test-map engine keeps its own readers for bash, Python, Go and Kotlin, since none of the twelve alternatives tested was safe, runtime-free and within budget. More languages wait for a reader that passes the onboarding contract.
- **Kotlin lexers pinned to the real lexer** (t1992): Measured `ait testmap`'s three Kotlin readers against the real Kotlin lexer and kept them separate, with a shared test table that fails if any of them drifts from it.

## v0.37.0

### Features

- **Test-map engine launcher** (t1852_4): Added the `ait testmap` command. It finds the test-map engine and checks that the engine's version matches your framework version before handing over.
- **Test-map engine installed by setup and upgrade** (t1852_5): `ait setup` and `ait upgrade` now download the engine for your exact framework version and verify its checksum. New flags (`--local-engine`, `--engine-from-source`, `--force-engine`, `--no-testmap`) and developer verbs (`ait engine build|test|cross|prune`) control how it is installed.
- **Framework home report and migration** (t1852_6): `ait engine home` shows where the framework's home directory lives. `ait engine home --migrate` moves the legacy `~/.aitask` root into `$AITASKS_HOME` and leaves a symlink behind; if any step fails, it rolls the move back.
- **Tabbed multi-trail sessions** (t1895): `ait trails` can keep several trails open as tabs. Switch with `[` / `]` or `1`–`9` and close with `ctrl+w`. Background tabs refresh on their own and show a marker when they change.
- **Pick a task from a trail** (t1946): Press `p` in `ait trails` to open the same `/aitask-pick` dialog as the board for the focused trail member. If an agent window for that task already exists, it is focused instead.
- **Newer models offered for superseded defaults** (t1910): When a default model in your config has a newer replacement, `ait upgrade` offers to switch. `ait codeagent check-superseded` runs the same check on demand.
- **Code agent for data sync conflicts** (t1911): When a task-data sync conflicts, the conflict dialog in the syncer and the board can launch a code agent to resolve it. The agent works in a separate worktree, and other sessions' work is preserved.
- **Claude Haiku 5.5** (t1916): Registered Claude Haiku 5.5 and its 1M-context variant, recorded as the successor to Haiku 4.5.
- **Superseded defaults in the Settings TUI** (t1921): The Settings TUI marks code-agent defaults that a newer model replaces. Press `o` or Enter on a marked row to switch it.

### Bug Fixes

- **Plan-path extraction keeps multi-part extensions** (t1889): A path like `SKILL.md.j2` is no longer cut down to `SKILL.md`. Trail and parallel-work conflict checks therefore report fewer false overlaps.
- **Codex bullet concern markers parsed** (t1892): Codex renders concern markers as `•` bullets, and monitor and minimonitor now pick those up.
- **Two shadow findings no longer merge into one** (t1897): A marker split across lines now stops rejoining at the next item, whatever its bullet glyph.
- **Codex shadows launch inline** (t1900): Codex shadows now run without the alternate screen, so their output stays readable. A leftover update dialog in the scrollback no longer makes the pane look like it is waiting for input.
- **Codex 0.160 update dialog detected** (t1904): The monitor recognizes the update dialog's new wording in codex-cli 0.160.
- **OpenCode shadow concerns reach the monitor** (t1908): OpenCode's renderer strips square brackets, so OpenCode shadows now wrap their concern markers in code spans. Rows that still arrive without brackets are reported instead of silently dropped.
- **Hard-wrapped concern text rejoined correctly** (t1914): A line break in the middle of a word (`history.csv`, `follow-up`) no longer corrupts the concern text or loses its disposition and effort fields.
- **Syncer "Run in terminal" works** (t1915): This button used to do nothing. It now runs the command you edited, in the right repository. The sync dialogs also no longer close a different dialog by mistake.
- **Co-author trailer for 1M and major-only Claude IDs** (t1918): Commits now say "Claude Opus 5.5" instead of the raw model id for `[1m]` and major-only Claude models.
- **One stray pane no longer remaps a tmux session** (t1922): A single pane that changes directory into another repository no longer moves its whole session to that project in the monitors. `ait ide` also refuses to take over a session that belongs to another project.
- **Upgrades remove retired framework scripts** (t1926): `ait upgrade` and `ait setup` now delete script files that the framework no longer ships. The TUIs refuse to start if a stale module would load in place of the framework's own.
- **No lost updates in the model registry** (t1928): The OpenCode model refresh and the usage and verified-score counters no longer overwrite each other's changes when they run at the same time.
- **Codebrowser "Run in terminal" runs your edited command** (t1929): The command you edited in the dialog is the one that runs. Projects whose path contains spaces also work now.
- **Settings reload with no profiles** (t1930): Pressing `r` in Settings no longer crashes when there are no execution profiles.
- **Retired-skill pruning is path-aware** (t1932): The pruner no longer deletes your own file just because its contents match a file the framework once shipped.
- **Session field-list test updated** (t1933): A test that pins the fields of a tmux session object was updated to include a recently added field.
- **Verified-score test isolated** (t1937): The verified-score flags test no longer commits and pushes junk scores to the real model registry.
- **Settings reload survives a malformed config** (t1938): Reloading with a broken config file now shows an error that names the file. The TUI keeps running.
- **Codebrowser open-in-editor hardened** (t1936): A missing `$EDITOR` program no longer crashes codebrowser, an `$EDITOR` with arguments (such as `code -w`) now works, and opening the editor no longer cancels annotation loading.
- **Board editor launch hardened** (t1943): The board's editor launch gets the same fixes and shares the same `$EDITOR` parsing rule.
- **Codex working timer ticks again** (t1944): Animations are back on in Codex panes; only the starfield effect is disabled.

### Improvements

- **Shadow `>pd` plan-decisions shortcode** (t1894): Ask a shadow agent to list a plan's main design decisions, with the alternatives and reasons behind each. The shadow docs now include a shortcode reference table.
- **`>pd` reports only real trade-offs** (t1901): `>pd` now lists only choices that have a real downside, instead of filling a fixed number of entries.
- **All Codex launches run inline** (t1902): Every Codex pane the framework starts now runs without the alternate screen, so scrollback is kept.
- **Profiles can turn off satisfaction feedback** (t1907): A profile can turn off the end-of-task rating question, and the `fast` profile now does. Usage stats are still recorded.
- **Explicit workflow end banners** (t1913): Every task-workflow run now ends with a clear Complete or Stopped banner that states the task's outcome.
- **Model lineage at registration** (t1927): The add-model skill asks which model a new one replaces. Lineages were also filled in for older Claude and Codex models.
- **OpenCode model lineages** (t1940): Offers to switch superseded default models now cover OpenCode, with 54 recorded lineages.

### Documentation

- **Simpler concept pages** (t1891): The shadow-agent, implementation-trails, task-notes and cross-repo concept pages were rewritten in a plain what / why / how structure. Their detailed internals moved to the workflow pages.
- **Screen-recording docs** (t1893_1): Added a reference page for the screen-recording skill, plus workflow guides for bug reports, animation timing and recording tips.

### Maintenance

- **OpenCode concern rendering measured** (t1899): Recorded how OpenCode renders shadow concern blocks. This measurement led to the t1908 fix.
- **OpenCode model registry refresh** (t1919): Added 25 OpenCode models, including the Claude 5.5 family. Refreshing the registry no longer resets usage counters.
- **OpenCode add-model wrapper** (t1920): The OpenCode add-model wrapper now lists the `--no-supersession` flag.

## v0.36.1

### Features

- **Screen-recording analysis skill** (t1887): The new `/aitask-screen-recording` skill turns a screen recording (.mp4, .mov, .webm, .mkv) into contact sheets, key frames, a timeline and measured animation timing that a coding agent can read. Use it for video bug reports, or to get the duration and easing of a transition you need to implement (requires ffmpeg).
- **Sonnet 5.5 and GPT-6.1 Sol are the new defaults** (t1886): Registered Claude Sonnet 5.5, its 1M-context variant, and Codex GPT-6.1 Sol. Sonnet 5.5 replaces Sonnet 5 as the default for explain, QA, batch review, work reports and brainstorm operations, and GPT-6.1 Sol now runs shadow and discuss agents.

## v0.36.0

### Features

- **Brainstorm Discuss operation** (t1823_1, t1823_2, t1823_3, t1823_4): A new "Discuss" operation in the brainstorm TUI launches an advisory-only agent that compares proposals, explains one in plain words, answers questions and checks a design for structural flaws. It works on any node, including the root, and on a marked set of nodes.
- **Bring back frozen agents when `ait ide` starts** (t1847): `ait ide` now spots frozen agents whose viewer window is gone and offers to recreate their viewers, restore them, re-pick them, or skip. Agents that survived without a window are adopted, not duplicated. `--no-frozen-check` turns the offer off.
- **Cross-repository task notes** (t1869): `ait note --project <name>` sends a note to a task in another registered repository, and `ait note read --project` reads it back. The target repository writes and commits the note itself.
- **Test map engine foundation** (t1852, t1852_1, t1852_2, t1852_3): Added the test map engine proposal, a per-user `AITASKS_HOME` root that `ait setup` creates, and a skeleton of the Go-based `ait-testmap` engine. CI now builds, checks and releases prebuilt binaries for it.
- **Opus 5.5 is the default Claude Code model** (t1865): Registered Claude Opus 5.5 and made it the default code agent model.

### Bug Fixes

- **Missing Claude Code session hook after upgrade** (t1849): `ait upgrade` and `ait ide` now warn you when the Claude Code session hook is missing. The new `ait setup --hooks-only` installs just the hook.
- **Restored agents keep their model** (t1850): A restored frozen agent now comes back on the model it was running before, not the current default.
- **Restore into a new window starts the minimonitor** (t1851): Restoring a frozen agent into a new window now also opens its minimonitor companion.
- **Restore never loses track of an agent** (t1875): When a restore's original pane is gone and the launch only partly succeeds, the agent is still tracked.
- **Freezing an unrecorded agent keeps its task** (t1848): Freezing an agent that had no session record now saves its task id, so restore reopens the right task.
- **Ambiguous Claude sessions are refused** (t1820): Freeze refuses to guess when several Claude conversations match the same project, and it reports a refused record update instead of going on silently.
- **`ait ide` session name checks** (t1811, t1825, t1828): `ait ide` rejects session names that tmux cannot address, both on the command line and in the configured default. It reads `tmux.default_session` only when the YAML parser would read it the same way, and it reports whole-file YAML errors clearly.
- **Session-wide tmux lookups** (t1874): Session-wide pane listings now always target the whole session, so a session whose name looks like a window name no longer resolves to the wrong place.
- **Board fixes** (t1816, t1839): Closing a dialog quickly no longer crashes when the screen has already changed. The By-Trail view no longer leaves focus on a card that disappeared after a refresh.
- **Fast preview keeps parked snapshots** (t1769): The fast-preview capture no longer overwrites snapshots of parked agents.
- **Shadow reviews only the followed agent's changes** (t1873): The shadow agent's implementation review now covers only the followed task's own changes, not unrelated edits in the same tree.
- **Model registration fixes** (t1868, t1884): The add-model manual-review checklist lists the right files again. A fallback agent string in a reserved namespace now parses, and the Opus 5.5 1M-context variant is registered.
- **OpenCode commands for templated skills** (t1831): OpenCode command wrappers for profile-aware skills now render the correct profile variant.
- **Documentation corrections** (t1862, t1864): The gate design docs now describe the enforced gate set, and the `ait attach` help line no longer describes outdated behaviour.
- **Test isolation and correctness** (t1735, t1815, t1826, t1837, t1871, t1876): Tests no longer leak fixture task files into the live tree or run from an unguarded directory. The cd-guard lint now works on macOS, and several assertions that could never fail were fixed.

### Improvements

- **Parallel-safety check before claiming a task** (t1688_2): `/aitask-pick` can optionally check whether a task is safe to run next to work already in flight before claiming it. It is off in all shipped profiles.
- **Codex GPT-6 models** (t1866): Registered Codex GPT-6 Sol and Luna. Sol is now the default for shadow and discuss agents.
- **Remote drift check finds more overlaps** (t1877): The drift check now scans every path mentioned in a plan when it looks for overlap with remote changes, and it reports weaker matches separately.
- **Phase-neutral concern clipboard text** (t1840): Concerns copied from monitor and minimonitor now end with a phase-neutral request, so they also work outside planning.
- **Parallel-admission precision measurement** (t1814): The admission sweep now measures how precise the file lists declared in tasks are.
- **Go engine benchmark gate** (t1872): The Go engine's benchmark gate now adjusts for host speed, so a slower machine does not report false regressions.
- **Board split and stand-alone `ait trails`** (t1794_4, t1794_5, t1794_6, t1794_7, t1794_8): Finished splitting the board into modules and added `ait trails`, a stand-alone TUI for implementation trails.
- **Frozen-agent internals** (t1767, t1881, t1883): Freeze-All listing and freezing now share one eligibility rule, and restore and reopen share their tmux helpers.

### Documentation

- **New Concepts pages** (t1687_1, t1687_2, t1687_3, t1687_4, t1687_5): Added Concepts pages for gates, attachments (plus an `ait attach` reference), task notes, cross-repo references, implementation trails and the shadow agent, and reorganized the Concepts index.
- **Freeze and restore docs** (t1705_10, t1778): Documented the freeze/restore workflow, the framework session, the shared restore watch deadline, and restore when tmux is unreachable.
- **`ait trails` and board package docs** (t1794_10, t1794_11): Documented the stand-alone `ait trails` TUI and the board package layout.
- **Brainstorm Discuss docs** (t1823_5): Documented the Discuss operation and its skill.

### Performance

- **Minimonitor reads sessions once** (t1765): The minimonitor's own panel now caches the sessions store instead of re-reading it on every tick.

### Tests

- **Multi-session monitor test snapshots** (t1880): The multi-session monitor tests now build their snapshots from the real snapshot type.

### Maintenance

- **Test registration** (t1846): Registered the board detail-screen tests with the migrated-module list.
- **OpenCode model refresh** (t1867): Added GPT-6 Astra and the GPT-5.6 fast variants to the OpenCode model list.

## v0.35.1

### Features

- **Frozen agents in monitor and minimonitor** (t1705_7): Both monitors now show frozen agents as their own rows, with counters, a shared filter, and keys to restore or drop them.
- **Holder pane and prompt state in sync deferrals** (t1725_4): When a sync is deferred because another session holds a file, the report names that agent's tmux pane and says whether it is waiting on a question.
- **Shadow shortcodes and task-in-plain-words** (t1771): Each shadow companion capability now has a short `>` code, listed in the greeting, and a new `>t` summarizes the task in plain words on request.

### Bug Fixes

- **Codex update prompt detected** (t1522): The monitors now flag Codex's "update available" screen as waiting for input.
- **Per-file sync deferral reports** (t1725_3): `ait syncer` now shows which file was deferred, which task holds it, and what would clear it, instead of a single summary count.
- **Automerge never drops a commit on a failed probe** (t1747_2): If the automerge step can't read the conflict state during a pull/rebase, it stops instead of assuming it is safe to skip the commit.
- **Sync permission checks fail safe** (t1747_3): Four git checks in `ait sync` now refuse when they error, instead of treating the error as permission to go ahead.
- **`ait create` aborts on a failed id claim** (t1755): Create no longer writes and commits a task file with no id when claiming the id fails.
- **Scoped `git commit` sites on main** (t1762): The 26 places where procedures told agents to run a plain `git commit` on `main` now name their paths.
- **Pre-existing Python suite failures fixed** (t1763): Fixed three failing test modules; no production code changed.
- **Frozen-agent viewer honors restore grace** (t1766): The viewer's restore deadline now follows the project's `frozen.restore_ack_grace` instead of a hardcoded 40s.
- **Link-relevance self-check hardened** (t1770): `check_link_relevance.py` now runs its self-check controls before reporting.
- **Upgrade keeps your CHANGELOG.md** (t1772): `ait upgrade` and fresh installs no longer overwrite or delete the project's own root `CHANGELOG.md`.
- **Restore after the window was closed** (t1773): A frozen agent whose window was closed, or whose tmux server was restarted, now restores into a new window.
- **Minimonitor bottom-pin test deflaked** (t1774): This test no longer fails intermittently when the parallel test lane is under load.
- **Frozen-drop dialog wording** (t1777): The drop dialog's wording and button label now match across the monitors and the viewer.
- **Docs README links** (t1782): Rewrote `docs/README.md` as a section index with working links.
- **Safer freeze-side pane kills** (t1783): Freeze and drop only kill or respawn a tmux pane after confirming the pane still belongs to that agent.
- **Restore with no session for the project** (t1784): A frozen agent can now be restored even when no tmux session exists for its project.
- **Automerge loop tests deflaked** (t1789): Git's rerere and background maintenance are now turned off while task data is being merged, fixing tests that failed under load.
- **Codex idle animation no longer defeats idle detection** (t1797): Codex's animated idle screen no longer keeps its pane looking active in the monitors and the shadow companion.
- **Parallel-admission fixture date rot** (t1799): Replay fixtures no longer start failing as calendar time passes.
- **Blank `default_session` handled consistently** (t1800): A blank, null, or commented `default_session` now resolves to the same tmux session name in every part of the framework.
- **Restore keeps the agent string** (t1802): Restoring an agent no longer clears the agent string on its stored record.
- **Session-hook install test counts every assertion** (t1803): The test now counts the assertions that run inside subshells, so a failure there can no longer pass unnoticed.
- **Codex restore picks its own session** (t1804): With several Codex agents in one repo, freeze now records each agent's own session, so restore no longer resumes another agent's conversation.
- **Freeze keeps the stored session id** (t1807): Freezing an agent whose session hook has not run yet no longer clears the stored session id.
- **Trail plans in linked worktrees** (t1809): Trail gathering no longer rejects valid plan references when run from a linked worktree.

### Improvements

- **Parallel admission reads task descriptions** (t1688_1): The parallel-admission checker now works out which files an in-flight task will touch from its description when the task has no plan yet.
- **Diverged data branch converges** (t1731): When a rebase is blocked, `ait sync` now tries a guarded merge (only when both sides changed different files and the merge is clean) instead of deferring.
- **Link-relevance checker decisions** (t1768): Decided, from measurements, to keep the link-relevance report separate from `check_links.py`. Added a subject-of-page label and a script that replays the check against past versions of the docs.
- **Board split: package contract** (t1794_1): Laid the groundwork for splitting the board into modules: guard tests, a characterization golden, and a size baseline.
- **Board split: widgets** (t1794_2): Moved the board's general-purpose widgets into their own module.
- **Board split: trail view** (t1794_3): Moved the pure By-Trail view code into its own module.

### Documentation

- **Notes documentation** (t1657_6): Website and internal docs for task notes and the `/aitask-note` skill.
- **Frozen-agent TUI docs** (t1705_9): New website pages for the frozen-agent viewer.
- **Fail-open git probe audit** (t1747_1): An internal doc listing every git check that treats an error as permission, with the rule and the fix for each.
- **Docs gaps since v0.34.1** (t1760): Filled the documentation gaps found for recent releases.

### Tests

- **Frozen agents acceptance test** (t1705_8): An end-to-end acceptance suite for the freeze and restore flows.

### Maintenance

- **Dead-end link sweep** (t1759): Added `check_link_relevance.py`, which reports doc links whose target page never mentions what the link names, and fixed the links it found.

## v0.35.0

### Features

- **Backlog roadmap skill and trail authoring** (t1569_6): New `/aitask-backlog-roadmap` skill ranks your background backlog into a conflict-aware implementation trail and publishes it as a durable artifact you can refresh.
- **Trail merged-from provenance** (t1647_2): Implementation trails now record where a merged task came from, so a folded task's origin survives and can be recovered.
- **Note read receipts and pick surfacing** (t1657_3): Notes sent to a task now show up as unread when you pick it, and are marked read once acknowledged.
- **Live endpoint resolution** (t1657_4): A note can now report whether its target task is currently held by a live agent on this machine, and deliver to it.
- **`/aitask-note` skill** (t1657_5): Send durable context to a task that already exists — wired into the task workflow and QA so it is offered at the right moment.
- **Framework session store** (t1705_2): Tracks each code agent's session id, state, and lease — the foundation for freezing and restoring agents.
- **Session id capture hooks** (t1705_3): `ait setup` can now install agent hooks that capture the session id, behind a consent prompt.
- **Freeze engine** (t1705_4): New `ait frozen` freezes a running code agent's pane, leaving a stand-in that holds its slot.
- **Restore and repick flows** (t1705_5): Bring a frozen agent back into a live pane, or repick its task fresh.
- **Frozen-agent viewer TUI** (t1705_6): Browse frozen agents, read their captured output, and restore them from one screen.
- **Shadow plain words and round preamble** (t1734): The shadow companion now speaks in plain words, opens each review round with a "where this is heading" summary, and snapshots the plan or diff it reviewed.

### Bug Fixes

- **Bounded release lookup** (t1244): `git ls-remote` in the release fallback no longer hangs forever on a stalled network — it is bounded by `AIT_GIT_LSREMOTE_TIMEOUT` and its process tree is cleaned up.
- **Attach-lock callback errors** (t1675): Failures inside an attachment-lock callback no longer pass silently.
- **Metadata writers commit their own files** (t1677): Settings, board, and profile saves commit only the files they changed instead of whatever else was staged.
- **Attach/artifact transaction boundary** (t1698): `ait attach` and `ait artifact` refuse to start on a dirty path and roll back cleanly on failure.
- **Board commits are scoped** (t1702): Board delete, rename, and commit now name their own paths rather than committing the shared index.
- **Cross-repo config push** (t1704): Refuses to write into a destination repo that is mid-rebase or mid-merge, and commits through that repo's own scoped helper.
- **Fold re-arm pinned** (t1707): Removed two dead documentation links and pinned the fold cleanup trap with a regression test.
- **Clean worktree with `.aitask-data`** (t1711): The `.gitignore` entry no longer leaves the worktree reporting as dirty.
- **Extension-points touchpoint count** (t1717): Corrected a stale count, and the add-an-agent checklist now tells you to update it.
- **Unnumbered task files** (t1721): `ait ls` skips and warns about a task file whose name carries no task number instead of rendering a broken row.
- **Drift check overlap** (t1724): The remote drift check no longer inflates the overlap count by diffing against the wrong base.
- **Conflicted pull/rebase abort** (t1725_1): A conflicted rebase in the task-data worktree is aborted cleanly instead of left wedged.
- **Wedged-worktree writes and burned ids** (t1725_2): Task-data writes are refused on a wedged worktree, and `ait create` no longer burns a task id when its commit fails.
- **Audit-wrappers doc pointers** (t1726): Fixed two stale references in the skill's overview and see-also.
- **More scoped commits in scripts** (t1728): Three further `./ait git commit` sites now name their paths.
- **macOS suite failures** (t1729): Fixed the macOS-only test failures, plus a BSD `mktemp` defect across 32 call sites.
- **Vocabulary scan covers the archive writer** (t1732): `archived_reason` is now checked by the scan and documented in the task format reference.
- **Fold amend guard** (t1733): Refuses when it cannot read HEAD, instead of failing open and allowing the amend.
- **Ledger append cannot truncate a task file** (t1741): A failed append is now a typed error rather than a silently truncated file.
- **Lazy fake-agent fallback** (t1744): The test fixture only pays for its compile step when the fast path has actually failed.
- **Derived startup closure** (t1745): Fixtures derive the shell startup source set from the scripts instead of a hand-maintained list.
- **Tests run under the right bash** (t1746): Generated shell drivers run under the suite's own bash, not whatever is first on `PATH`.
- **Scoped commits in skill procedures** (t1748): Swept 36 unscoped `./ait git commit` sites across 24 files, with a guard keeping them scoped.

### Improvements

- **Latent unscoped commits swept** (t1599_4): All 15 remaining unscoped commit sites in the framework scripts now go through a scoped seam, protected by a tripwire test.
- **Task sync auto-merges frontmatter** (t1727): `ait task sync`'s pull/rebase resolves frontmatter conflicts the same way `ait sync` already did.
- **Freeze store helpers extracted** (t1738): Shared frozen-agent operations moved into their own module.

### Tests

- **Frozen stand-in spike** (t1705_1): A permanent probe covering stand-in isolation and session-id capture, reused as live acceptance for the freeze engine.
- **`respawn-pane -e` probe** (t1716): Measures how environment variables reach a respawned pane, settling the mechanism the restore flow uses.

### Maintenance

- **Unsocketed tmux calls denied** (t1701): A hook now denies `tmux` commands that do not name their own socket, so an agent probe cannot reach the live server.
- **macOS install data-dirs verification** (t1206): Verified on macOS; recorded the `mkdir -p` dangling-symlink errno split between BSD and GNU.
- **macOS atomic-write portability audit** (t1397): Verified on macOS; documented the `stat` and `readlink` BSD-vs-GNU splits.

## v0.34.1

### Features

- **Parallel-admission preflight** (t1569_4): The task workflow can now check, before implementation starts, whether an in-flight task is likely to collide with the one you picked. It ships advisory-only — it never blocks — and all three execution profiles opt out by default; enable it per profile with `parallel_admission`.
- **Park code agents** (t1685): Agents in `ait monitor` and `ait minimonitor` can be parked with a tristate mark, so idle or long-lived ones stop crowding the list. `P` hides and re-shows parked agents, the session bar reports how many are parked, and parked agents are skipped by capture, concerns and previews.

### Bug Fixes

- **Only the first resolved conflict was staged during sync** (t1676): Resolving more than one conflict in `ait sync` staged just the first file and left the rebase wedged. Every resolved file is now staged, and a failed stage is reported instead of swallowed.
- **Dead internal documentation links** (t1682): 28 broken links across 11 documentation pages are repaired, and a new site-wide link checker runs in CI, so a dead link now blocks the deploy instead of building green.
- **Terminal focus-in stole the first click in minimonitor** (t1683): Alt-tabbing back to a window with `ait minimonitor` open re-selected the first agent card, so your first click landed somewhere else — and could yank focus out of an open dialog. Focus is now left alone whenever something is already focused.
- **A shell-hosted companion pane looked like an agent** (t1686): A monitor or shadow pane started under a shell wasn't recognised as a companion and appeared in the agent list. Companions are now identified by their tmux marker. This also fixes a related defect where the last pane in a window could be dropped from the pane list, letting a "kill the window" action fire with a live agent still in it.
- **`ait add-model` changed destination file permissions** (t1684): Writing a model registry reset each destination to default permissions and replaced symlinked destinations with regular files. Each destination now keeps its own mode, symlinks are followed rather than replaced, and a failed write no longer strands temp files.
- **A chained cleanup handler lost a failing exit status** (t1681): A ledger-locked section whose exit trap ran other cleanup first reported success even when it failed. The trap now detects that spelling, warns, and accepts an explicit status from callers that need to chain.
- **Invalid ledger namespaces were interpolated silently** (t1669): A namespace outside the documented charset could produce a ledger block that no reader can ever match. All five entry points now reject it up front.

### Improvements

- **Monitor panes ordered by window name** (t1679): Both monitors group panes by window name with natural ordering, so `agent2` sorts before `agent10` and windows stay in a stable, readable order.
- **Trail discovery promoted to a shared library** (t1647_1): The board's trail-discovery helpers moved into a reusable library module so other trail tooling builds on the same code instead of reaching into the board.

### Documentation

- **Premise-staleness Tier B scope corrected** (t1673): The design record now states that any task carrying an exact origin is eligible, not only follow-ups. The `--verifies` help text in `ait create`, `ait update` and the command docs no longer claims the field is manual-verification-only.

### Tests

- **Nested-repository boundary pinned** (t1674): New coverage for a nested checkout or a real submodule inside a branch-mode project, asserting each resolves to its own legacy mode rather than walking up into the parent's task data.

## v0.34.0

### Features

- **Backlog statistics** (t1544_2, t1544_3, t1544_4, t1544_5): `ait stats` and the stats TUI gained two backlog surfaces — Backlog Level (how many open tasks sat in each category week by week) and Backlog Net Flow (what arrived versus what closed). Categories unify issue types with follow-up kinds, and `--csv-backlog` exports the whole axis.
- **Serialized Step 9 merges** (t1560_1, t1560_2): Two agents finishing a task no longer race each other's merge. A session-anchored mutex brokers the merge, queueing the losers and handing each one a documented disposition instead of letting two merges interleave.
- **In-Flight Planned lane and workflow phases** (t1603_1, t1603_2, t1603_3): The board now distinguishes a task whose plan is approved but not yet started. Cards carry a deferred-plan badge, and each in-flight item shows the workflow phase it has reached, degrading honestly when the evidence isn't there.
- **Gate progress in task detail** (t1603_4): The board's task detail pane gained a Gates section listing the task's active gates and how many have passed.
- **Move tasks to a board column from a trail** (t1210_5): In the By-Trail view, `m` moves the focused task and `M` moves the whole wave — in wave order, through the same review dialog as an ordinary move.
- **Richer trail run summaries** (t1644): Every `ait trail` run now ends with a structural recap of what it wrote and a pointer to the board view for it.
- **Shared parallel-admission checker** (t1569_1, t1569_2, t1569_3, t1569_5): New shared machinery for deciding whether two tasks can safely run in parallel — a common gatherer for in-flight and planned facts, batch file-set and origin resolution, and roadmap scoring with dual freshness, premise drift and lanes.
- **`ait note`** (t1657_2): Tasks gained an `## Inbox` section and a writer for it, so a note can be appended to any task with validated input, merge-aware ordering, and an outcome always reported on stdout.
- **Task premise staleness design record** (t1561): Recorded the accepted design for generalising staleness detection from manual-verification tasks to any task — the `premise_baseline:` field, the check protocol, and the orthogonal scope/baseline axes.
- **Fable 5.1 registered** (t1680): `claudecode/fable5_1` is now in the seed model registry.

### Bug Fixes

- **Drift check never overlapped in installed projects** (t1275): The remote drift check filtered a plan's referenced paths through a hardcoded list of this repository's own top-level directories, so in any other project it silently reported no overlap. The allowlist is gone.
- **Local dependency resolution differed per surface** (t1527): `ait ls`, the board and the gate ledger each decided independently whether a task's dependencies were satisfied. All three now share one resolver, so a task can't look ready in one place and blocked in another.
- **Auto-commits swept up other sessions' work** (t1599_1, t1599_2, t1599_3): The claim, fold-mark and sync commits staged broad paths and could publish another agent's in-flight edits. Each now commits only the paths it owns, skips files held by a live lock, and quarantines rather than publishes anything it can't attribute.
- **Contributor address writes could be lost** (t1608, t1614, t1626): Appends to the contributor list were unlocked, could be masked by a failed write, and could be left uncommitted. They're now serialized, chained so a failure surfaces, and guaranteed a commit.
- **Data-branch and task-worktree setup** (t1616, t1624, t1627, t1631, t1658_1, t1658_2): Failed remote probes, fetches, copies and commits no longer pass silently; task worktrees are git-ignored and get the data symlinks; a bare `ait init-data` inside a task worktree is classified instead of failing obscurely; a setup git can't perform reports git's own error and refuses; the local data branch converges after an off-branch push; and data-worktree resolution is anchored to the repo root rather than the current directory.
- **`ait setup` overwrote a hand-maintained CLAUDE.md** (t1607, t1612): Setup appended a marked block to a `CLAUDE.md` that declared itself hand-maintained. It now honours the sentinel, and CLAUDE.md is regenerated alongside AGENTS.md through the same path.
- **Gate exit-status handling** (t1605, t1610, t1621, t1642): A project command exiting 2 is recorded as a gate skip rather than a fail; the legacy verify-build path honours the same exit contract; the gate dispatch's exit status survives `set -e`; and the board's gate helpers respect the task's active gate set and its skips.
- **Block-list YAML items kept their quotes** (t1609): A quoted item in a block-list frontmatter value resolved differently from the same item written inline. Both now go through one rule.
- **Review loop disarmed for no reason** (t1606): The auto-recheck loop disarmed on ambiguity, recycled event identities across lifecycles and mis-capped its retention. Disarms now carry a readable reason, ambiguity no longer disarms, and unrecorded holds are surfaced.
- **Minimonitor startup stalls and lost scroll position** (t1598, t1622, t1653, t1660): The first refresh ran on the app's message pump so keystrokes queued behind it, mount and refresh made blocking subprocess calls, and the bottom-of-list pin was lost on every refresh. All three are fixed, and the latency test now counts event-loop turns instead of wall time so it holds up in a loaded test lane.
- **Agent panes sorted lexicographically** (t1659): Both monitors sorted tmux panes as text, putting window 10 before window 2. They now sort numerically.
- **Multi-select marks could render as blanks** (t1638): The TUI multi-select glyphs are single-sourced onto codepoints the terminal fonts actually cover.
- **Shadow capture mangled output under a non-C locale** (t1637): The ANSI strip is pinned to `LC_ALL=C`.
- **Concern picker lost its key hints at 40 columns** (t1648): The picker's height cap evicted the help tier on short screens; height tiers are now measured against the laid-out children.
- **Stats tables showed raw type names** (t1577): Issue types in the stats type table and the TUI bar chart render through the canonical display names.
- **Frozen backlog footnote** (t1590): The backlog footnote quoted a percentage frozen at write time, and the stats preset defaults were pinned to it. Both are gone.
- **`ait lock --list` mixed prose into stdout** (t1641): Degenerate cases printed notes alongside the records; the notes now go to stderr.
- **`plan_approved_at` survived a decomposition** (t1640): Splitting a task into children left the parent's plan-approved marker in place. It's now cleared.
- **Fold-mark aborts were not transactional** (t1668): An abort before the fold commit could leave partial mutations on disk. The fold's mutations now roll back as one.
- **Codex and OpenCode instruction mirrors had drifted** (t1601): Regenerated from the canonical source, with a drift guard added.
- **Project config values were re-parsed as YAML** (t1672): Settings saved from the board's project-config editor are stored as their declared type instead of being round-tripped through a YAML guess.
- **`--no-worktree` branch-field docs were wrong** (t1578), and the sync auto-merge test now uses a portable ANSI strip (t1646).

### Improvements

- **Concern impact vectors and trade profiles** (t1636_1, t1636_2, t1636_3, t1636_4, t1651): A shadow-review concern now carries an impact vector — what it improves, what it worsens, and at what effort — over a closed seven-dimension vocabulary. All four producers emit it, and the picker renders it as a trade profile with magnitude colour-encoded and a detail panel for the focused concern.
- **Edit a concern before copying it** (t1582): `e` in the concern picker opens the payload for editing before it's copied.
- **Deferred-plan marker** (t1595): A task whose plan is approved but whose implementation is deliberately deferred records `plan_approved_at`, shown in `ait ls -v` and filterable with `--plan-approved` / `--no-plan-approved`.
- **Pre-implementation resource admission hook** (t1597): The workflow can run a project-defined check before implementation starts and decline to proceed when the resources it needs aren't available.
- **Filter `ait ls` by board column** (t1630): `ait ls --boardcol <col>`.
- **Minimonitor header names the followed session** (t1580).
- **Backlog level columns run chronologically** (t1588): The Backlog Level table reads oldest week first with `Now` last, matching Net Flow so the two can be read stacked.
- **Fold-mark output buffered until the commit lands** (t1661): The fold's structured records are emitted only after the commit succeeds, so a failed commit can't report mutations that didn't persist.
- **Shared backlog view helper** (t1586) and **shared ledger-block substrate** (t1657_1): `ait stats` and the stats TUI now share one backlog implementation, and the gate ledger, gate script and board merge build on one ledger-block implementation.

### Documentation

- **Implementation trails documented** (t1210_6): Two new pages cover the trail workflow and the `aitask-trail` skill, with the board reference and how-to corrected for the new move commands.
- **Backlog stats documented** (t1544_6): The stats reference describes all thirteen rendered sections, the widened CSV format, and the two separate clocks the backlog and completion figures run on.
- **Merge mutex documented** (t1560_3): The locks page names both locks and explains what the merge mutex covers, what it excludes, and how a queued merge resolves.
- **Board Planned lane and gate surface documented** (t1603_5).
- **Shadow trade profile documented** (t1636_7): How to read a concern's trade profile in the picker.
- **Artifact, attachment and cross-repo dependency fields documented** (t1666): The frontmatter table gained `artifacts`, `attachments`, `xdeps` and `xdeprepo` rows plus a nested-field example, and the `issue_type` vocabulary was corrected across the docs.

### Performance

- **Backlog category resolved once per collection** (t1585): The archived tree is classified once rather than per statistic.
- **Lazy plan-existence probe** (t1656): The board's workflow-phase seam only touches the filesystem for a plan when the phase actually depends on it.

### Tests

- **Hub threshold swept against a landed-file oracle** (t1643): The parallel-admission threshold is measured against real landed file sets rather than assumed.

## v0.33.0

### Features

- **Spin a review concern off as its own task** (t1159_3): The shadow reviewer's concern picker gained a third disposition — `t` marks a concern for spin-off, and the picker creates a real task for each marked concern on confirm, alongside forwarding and rejecting.
- **Codex and OpenCode prompt detection** (t1467): The monitors now recognise Codex and OpenCode question and permission prompts, so an agent waiting on you is flagged whichever CLI it is running. Detection is scoped per agent, so one CLI's wording can no longer be read off another's pane.
- **Follow-up kind in the work report, sibling chooser and trail** (t1468_5): A task's follow-up kind now travels into the work report, the sibling chooser and the trail, so genuine new work is distinguishable from risk mitigations and QA spin-offs everywhere tasks are listed.
- **Edit a task's follow-up kind from the board** (t1468_8): The board's task detail pane shows a `Follow-up:` row and opens a colour-coded picker to change it.
- **By-Trail summary pane** (t1505_1): The board's By-Trail view gained a summary pane showing where the trail stands, and `v` expands it full-screen. The trail's depth is labelled so you can tell a lite trail from a deep one.
- **Trail overview paragraph** (t1505_3): A trail can carry an optional one-paragraph overview stating what it is for, surfaced in the summary pane.
- **Lite trails by default** (t1505_4): `ait trail` now creates and refreshes at lite depth by default, with `--deep` for the full evidence-backed document. The depth is recorded and validated, and every run ends with a summary of what it did.
- **Shadow readiness for Codex and OpenCode** (t1509, t1520): The auto-recheck loop can now tell when a Codex or OpenCode shadow's composer is genuinely ready for input, instead of assuming Claude's.
- **Review loop for Codex and OpenCode panes** (t1518): The auto-recheck review loop is no longer Claude-only. Codex and OpenCode followed panes arm it too, with each agent's native permission dialogs measured live and anchored so a dialog is never mistaken for review output.
- **Manual-verification staleness check** (t1538, t1555, t1555_1): A manual-verification task that carries a curated file list and a recorded baseline can now be checked before you verify, warning you when the files under verification have moved on since the baseline was taken. The baseline survives archival carry-over and concurrent board merges.

### Bug Fixes

- **Minimonitor's top chrome did not render** (t1499): The own-agent panel, staleness banner and loop status were docked in a way that left them invisible. They now render, and collapse gracefully on short panes so the pane list always keeps a floor of rows.
- **Minimonitor chrome ordering and sizing** (t1566): The followed agent now leads the chrome, the own panel is bounded to a fixed height with long window names wrapped, and the session bar ships hidden.
- **Minimonitor list scrolled back to the top on every refresh** (t1539).
- **Shadow staleness banner warned without evidence** (t1573): The banner is now gated on real feedback from the shadow, instead of firing whenever the phase could not be confirmed.
- **Shadow recheck never submitted** (t1525): The auto-recheck loop typed its prompt and sent Enter without checking it landed. It now waits for the composer to settle, verifies the submit from a fresh capture, retries once, and disarms with a clear message rather than leaving text sitting in the composer.
- **"Do you want to proceed?" matched mid-line** (t1557, t1540): Claude's permission prompt is now anchored to a whole line, measured live across seven pane geometries, so prose that merely mentions the phrase no longer reads as a permission dialog.
- **Pick-confirm dialog's bottom chrome overlapped** (t1563): The button row and footer now dock as one widget, so the narrow layout no longer eats the last row.
- **Codebrowser dead end outside a git repo** (t1500): The search box is no longer mounted when there is no project, so focus cannot land somewhere with no way out.
- **`ait artifact rm` left a dangling key** (t1515): Removing the last artifact left an empty `artifacts:` header in the task's frontmatter. Any frontmatter list emptied by a remove now drops its key.
- **Task abort missed a moved worktree** (t1548): Abort now resolves a task's worktree from the recorded worktree list rather than guessing its path, so a worktree that has been moved is still cleaned up.
- **Step 5 still said it was creating the worktree** (t1558): After the fork was deferred to plan approval, three surfaces in the workflow's Step 5 still announced a worktree being created.
- **Plan headers recorded the wrong base branch** (t1277): The plan header now records the base branch that was actually resolved, and the base-branch example uses a neutral placeholder.
- **Trail drift blamed a child's plan on its parent** (t1532): A parent task's plan pattern absorbed its children's plans, so drift was attributed to the wrong task.
- **Duplicate session records** (t1544_1): Session discovery could return the same repository more than once, duplicating entries in the monitors and the TUI switcher ring.
- **Test-suite reliability fixes** (t1327, t1487, t1510, t1512): Restored stale pane-discovery test coverage, stopped board tests running real background workers into teardown, made the board-movement benchmark robust to machine contention, and replaced a racy dead-PID fixture with a shared helper.

### Improvements

- **The `docs_updated` gate knows what your task changed** (t1263): The gate now attributes the change surface per task — commit tags, plan scope and a claim baseline — instead of showing everything dirty in the tree, and asks you about anything it cannot attribute.
- **Trail detail starts from the entry you focused** (t1505_2): The detail view shows the focused entry first with only the waves, drift, observations and evidence that bear on it; `a` reveals the whole document.
- **Registry lock on the shared stale-lock core** (t1507): The project-registry lock now delegates to the framework's single stale-lock implementation rather than carrying its own, with single-winner behaviour proven under contention.
- **Worktree fork deferred until after plan approval** (t1536): The task workflow resolves branch names in Step 5 but does not cut the worktree until the plan is approved and the drift check has run — so abandoning a task at plan time leaves nothing behind.

### Documentation

- **Shadow review loop, round headers and spin-off arm documented** (t1159_4): The shadow companion docs, the concern format reference and the monitor how-to pages were brought in line with the review loop's current behaviour, including the round header, the spin-off arm and the new keybindings.

### Maintenance

- **Follow-up kind backfilled** (t1468_6): A new backfill script classified and stamped `followup_kind` on 167 existing active tasks in one revertible commit.

## v0.32.0

### Features

- **Grouped board columns — data model** (t1243_8): Added a `boardgroup` task field so cards can be grouped inside a board column, with merge-aware resolution so concurrent edits from two sessions no longer clobber each other.
- **Grouped board columns — focus and rendering** (t1243_9): The board now draws a header for each group, and arrow-key navigation moves over groups as single units. `x` collapses or expands the focused group.
- **Grouped board columns — collapse and filtering** (t1243_10): Collapsed groups stay collapsed across restarts and survive column renames, merges and deletions. While a filter is active, each group header shows how many of its cards match.
- **Move a task to a column from minimonitor** (t1377_2): The minimonitor task prompt now offers "move to a board column" alongside picking the task, with a column picker showing each column in its own colour.
- **Create a new column from minimonitor** (t1377_3): You can create a brand-new board column on the spot and move the task straight into it, without leaving minimonitor or opening the board.
- **Column merge engine** (t1377_4): Merging one or more columns into another moves all their tasks in a single operation, refusing cleanly rather than half-applying when the board has changed underneath you.
- **Board column management dialog** (t1377_5): `e` on the board opens a Columns dialog — add, edit, reorder with `Shift+Up`/`Shift+Down`, and merge columns, all from one place.
- **Workflow phase on agent cards** (t1420): The monitors now show which workflow phase a followed agent is in and whether it is waiting on you. The shadow companion uses the same signal to pick its default mode instead of asking.
- **Review round headers** (t1159_1): Shadow review blocks now carry a `Round: N @ <time>` header, so repeat review rounds are told apart — notifications name the round, and a clean round clears the previous round's badges instead of leaving them stuck.
- **Automatic shadow re-review** (t1159_2): The shadow can now re-run its review automatically when the followed agent revises its plan, waiting for real evidence of a change and honouring a cooldown so it never fires on stale or half-drawn output.
- **Reject a concern so it stays rejected** (t1427_1, t1427_2, t1427_3): The concern picker gained a three-state mark — forward, reject, or neither — with `r`/`R` and a viewer for what you have already rejected. Rejected concerns are stored per task and suppressed by every review producer, so the same objection stops coming back round after round.
- **Follow-up kind on tasks** (t1468_1, t1468_2): New `followup_kind` field records *why* an auto-spawned follow-up exists (risk mitigation, QA, review finding, docs gap, …), set automatically at every one of the twelve places the framework creates a task.
- **Follow-up kind on the board** (t1468_3): Board cards show a coloured glyph for their follow-up kind, and collapsed group headers roll the kinds of their members up into the header.
- **Follow-up kind in `ait ls` and pick** (t1468_4): `ait ls` now always shows a task's type, shows its follow-up kind when it has one, and gained `--type`, `--followup-kind` and `--no-followup-kind` filters. Task picking surfaces the same information.

### Bug Fixes

- **Board showed no cards when relaunched in the same pane** (t1491): Relaunching the board in a pane that had just run it left every column looking empty. Also, a column emptied by a filter now says so instead of claiming it is empty.
- **Startup focus audit across all TUIs** (t1495): Audited every Textual TUI live for the same startup-focus defect and fixed the one other affected surface (codebrowser on a non-git branch).
- **Lock reclaim reported crashes that never happened** (t1465): The lock's process anchor recorded the short-lived claim script rather than the session, so re-claiming a task always announced a crash. It now anchors to the real session and reports `alive`, `dead`, or `unknown` honestly.
- **Claiming a task held by a live session was silent** (t1466): Acquiring a lock held by a still-running session of your own now refuses with a clear message and distinct exit codes, instead of quietly stealing it.
- **Gate lock stale reclaim race** (t1496): Two sessions reclaiming the same stale lock could both win. Reclaim is now single-winner, scoped per repository and per user, and never displaces a live holder.
- **Gate attempt counter advanced by two** (t1262): Each gate procedure attempt was counted twice, so retry budgets burned at double speed.
- **`ait setup --help` ran a full install** (t1435): `--help` and `-h` now print usage and exit, both for `ait setup` and for the bootstrap shim in a fresh directory.
- **Broken-pipe error storms from YAML output** (t1444): Readers that exit early — `head`, a closed pager — no longer make the YAML emitters flood the terminal with write errors, while genuine disk-full failures stay loud.
- **Minimonitor quit on a transient tmux hiccup** (t1446): Auto-close now requires two consecutive confirmed-empty observations; any tmux failure or partial listing resets the count instead of exiting.
- **Shadow staleness read a tmux failure as "all clear"** (t1451): A failed pane query is now reported as unknown rather than silently suppressing the staleness warning. Companion-pane cleanup also became marker-driven.
- **Stale review concerns after a recheck** (t1493): The concern picker kept showing the previous round's items after a recheck, with no indication they were out of date. It now tracks block age and shows a distinct banner when staleness cannot be determined.
- **Wrong colour names left TUI styling inert** (t1453): Four unresolvable colour names silently rendered as unstyled text across the monitors and TUI switcher; sixteen duplicated literals were collapsed into named constants with a scan guard against regressions.
- **Literal brackets rendered as markup** (t1486): `[size: N]`, `[AUTO]` and issue/PR indicators could be swallowed or mis-styled by the markup parser in the board, monitor and log viewer.
- **Log viewer header went stale on a quiet log** (t1489): Toggling raw mode or reloading a log that was not being appended to left the header showing the old state.
- **Parent card disappeared when only its child matched** (t1469): Filtering the board now keeps a parent card visible when one of its children matches the filter.
- **Stale prompt patterns missed waiting agents** (t1474): Agents sitting on a trust-folder prompt were not flagged as awaiting input; hyperlink escape sequences in captured output are now stripped correctly.
- **Test scaffolding reported false passes** (t1207): Shell test files whose bodies run in subshells reported zero failures and exited clean no matter what failed. Eleven suites now use a fail-closed counter.
- **Test-fixture and dead-code cleanups** (t1480, t1482, t1485, t1488): Removed dead board-settings persistence code, regenerated four stale skill goldens, deleted an unreachable branch in brainstorm archival, and fixed a test scaffold that copied an incomplete module set.
- **Rejected-entry format comment** (t1464): Two comments documented the wrong field layout for rejected concern records.

### Improvements

- **Merged gate and phase into one minimonitor row** (t1479): Gate status and workflow phase now share a single row that sheds detail gracefully as the pane narrows, instead of costing two lines.
- **Distinguishable session dividers** (t1449): Repository session dividers in both monitors are now bold cyan, clearly distinct from the section headers above them.
- **Stale gate witnesses shown everywhere** (t1416): Gate summaries, dependency status and archive checks all now agree on when a signed gate has gone stale, instead of only the enforcing path knowing.
- **Trail gathering uses the shared record protocol** (t1436): Replaced a private copy of the delimiter-safety logic with the shared implementation.

### Performance

- **Batched dependency checks for `ait ls`** (t1472): `ait ls` now resolves dependency-unblock status for every task in one call instead of one call per task.

### Documentation

- **Column management docs** (t1377_6): Documented the new Columns dialog, column merging and the minimonitor move-to-column flow across the board and minimonitor guides.
- **Concern rejection docs** (t1427_4): Documented rejecting a concern, removed three passages describing the old picker, and added a rejection-store section to the shadow reference.
- **Docs gaps since v0.31.0** (t1504): Documented board groups, the merged gate/phase status row, follow-up kind glyphs and the gate skills across eleven website pages.

### Maintenance

- **Gate skills ported to the other agents** (t635_23): The three gate skills now ship for Codex CLI and OpenCode as well as Claude Code, and the "Claude-only" prose they carried was retired.

## v0.31.0

### Features

- **Board multi-select marking** (t1243_6): Press `Space` on the board to mark cards with a checkbox glyph, building a selection that survives navigation and is pruned automatically when tasks disappear.
- **Bulk move to column** (t1243_7): A new `m` key and command-palette entry moves every marked task to a column you pick, with a review dialog and a stale-selection guard.
- **Headless board columns** (t1377_1): Board column reads and moves are now available from a standalone command, so scripts and agents can query or change a task's column without opening the board TUI, and `--boardcol` values are validated everywhere.

### Bug Fixes

- **Silent task-data sync failures** (t1269): Syncing task data now reports when a pull or push actually failed instead of always claiming success, with a specific reason and recovery hint per failure class — including a missing upstream.
- **`gate pass` missing from help** (t1270): `ait --help` now lists the `gate pass` subcommand alongside the rest of the gate family.
- **By-Trail misses a new trail** (t1365): The board's By-Trail view now sees trails created while the board is open, warns about trail files it can't read, and renders a newly activated trail's members as real cards.
- **Trail selector focus and scrolling** (t1366): The trail picker — and every other picker dialog on the board — now shows a visible focus highlight and scrolls the focused row into view.
- **Silent lock-cleanup failures** (t1370): Stale-lock cleanup during task pick now reports why it failed and what the consequence is, instead of swallowing the error and exiting successfully.
- **Torn frontmatter writes** (t1371): Frontmatter patches are written atomically, so a concurrent reader can never see a half-written task file.
- **Torn task-file writes** (t1379): The shell-side task, plan, gate-witness and issue-import writers are atomic too, preserving file mode and never leaving a truncated file behind.
- **Setup leaves a broken environment** (t1374): A failed optional `pip install` during `ait setup` no longer leaves a half-built venv; setup degrades in clear escalating steps and tells you what to do.
- **`ait lock list` on an empty branch** (t1378): Listing locks no longer aborts when the task-data branch has no lock files, and incomplete lock records show `unknown` fields instead of being dropped.
- **Resume drift and plan-approval gaps** (t1380): Resuming an in-flight task now runs the same branch-resolution and drift checks as a fresh run, and records plan approval on every stop path.
- **Renamed agent windows** (t1382): Companion panes are classified correctly even after a window is renamed, and the minimonitor groups non-agent panes under an "other" section instead of hiding them.
- **Stale human gate signatures** (t1409): A human gate signed before later code changes is now detected as stale — archive readiness reports it as blocked instead of accepting an out-of-date signature.
- **Installer aborts silently** (t1414): A fresh-directory install no longer ends silently partway through — the upgrade-changelog step can no longer terminate the installer with a stray exit status.

### Improvements

- **Board gap indexing** (t1243_3): Moving a card no longer renumbers a whole column — a move rewrites one file instead of several, so concurrent board edits stop fighting each other.
- **No-verifier warning in the parse contract** (t1272): The task workflow now warns when a gate can't be verified because no verifier or registry entry is configured, in both the interactive and autonomous lanes.
- **Shared shadow helpers** (t1289): The minimonitor's duplicate shadow wrappers were removed so both monitors run exactly the same shadow capture and formatting code.
- **Concern parse diagnostics** (t1293): When a shadow concern block can't be parsed, `u` opens the raw text that was lost, and the dialog adapts down to very narrow terminals.
- **Shadow self-binding** (t1319): The shadow's capture step resolves its own target pane instead of taking it as an argument, and refuses to act when it is unbound or on another tmux server.
- **Minimonitor mark for the followed agent** (t1383): `Space` in the minimonitor now marks the agent you are following whatever card has focus, and the docked panel shows its mark state live.
- **Multi-row footer** (t1418): TUI footers wrap onto several rows instead of hiding shortcuts, so every board operation is discoverable; the row cap is configurable via `footer_max_rows`.
- **Inline risk mitigations** (t1419): Risk mitigations chosen during planning can now be inlined as pre- or post-phases of the plan itself instead of always becoming follow-up tasks, with a per-mitigation prompt, reconciliation of already-created tasks, and a stop signal when a blocking mitigation is unfinished.
- **Trail drift covers more edges** (t1429): Trail refresh now detects drift from `risk_mitigation_tasks` and `verifies` relations, including tasks that point at a trail member from the outside.
- **Shared record protocol** (t1433): The delimited-record encoding used by the work-report and board-column tools moved into one shared module, so sanitizing and record-breaking checks behave identically everywhere.

### Documentation

- **Docs gaps since v0.30.0** (t1432): Documented board marking and bulk move, the monitor's concern picker, and the parallel Python test lane across the board, monitor and development doc pages.

### Performance

- **Scoped board filtering** (t1243_4): Board search and filtering touch only the columns that changed and reuse a cached search string per task, so typing in the filter stays responsive on large boards.
- **Card moves without a rebuild** (t1243_5): Moving a card between columns transplants the existing widget instead of recomposing the board.
- **Batch moves scale linearly** (t1369): Moving many marked tasks to a column computes the whole run of positions from one scan instead of rescanning per task.
- **Board test fixture migration** (t1354_2): The remaining board test modules moved onto the shared fixture, replacing self-skipping tests with real assertions.
- **Parallel test lane** (t1354_3): `ait setup --with-dev` installs an optional pytest tier, after which the Python suite runs across parallel workers with a small serial carve-out.
- **Load-aware worker count** (t1354_4): The parallel test lane picks its worker count from the machine's load instead of a fixed default, backed by a full measurement campaign.
- **Board move cost attribution** (t1395): The board's movement profiler gained nested span attribution to pin down what remains of a card move's cost; board behaviour is unchanged.

### Tests

- **Concern display contract guard** (t1294): A new guard pins which concern fields each display surface reads, so one surface can't silently diverge from the others.
- **Inherited-test duplication guard** (t1384): A new structural guard catches test classes that re-run an inherited suite, which was inflating collection counts.

## v0.30.0

### Features

- **Monitor shadow zone** (t1216_2): The full monitor now shows the shadow agent side by side with the agent it follows, with its own live preview, key forwarding and a grace window so a brief capture blip doesn't make the panel vanish.
- **Monitor concern picker** (t1216_3): Shadow concerns now surface in the full monitor with a per-agent badge, an automatic toast when new concerns appear, and a `c` picker for reviewing them.
- **Monitor shadow spawn** (t1216_4): The `e` / `E` shadow-spawn keys work in the full monitor, not just the minimonitor, with a duplicate guard so you can't accidentally launch a second shadow for the same agent.
- **Syncer version tab** (t1223_3): The syncer gained a Versions tab that shows the framework version installed in each linked repo and can upgrade them, including a clean self-handoff when the syncer upgrades the repo it is running from.
- **Cross-repo settings seam** (t1223_4): Configuration can now be merged into another repo safely — writes are atomic, type conflicts are reported instead of silently overwriting, and a partial import tells you exactly what landed.
- **Syncer settings tab** (t1223_5): A new Settings tab shows how each configuration value resolves across your linked repos and adds a four-step wizard for pushing one setting to other repos, with masking for sensitive values.
- **Pick a task by number** (t1310): Press `p` in the minimonitor to launch a task by typing its number, with a confirmation dialog that warns you about unmet dependencies first.
- **COMPLETED agent status** (t1322): The monitor and minimonitor now distinguish agents that finished their task from those that are merely idle, with a dedicated badge, counter and auto-switch filter.
- **Cross-repo agent marks** (t1326): Press `space` in either monitor to mark an agent as prioritized; marks are shared across repos, so an agent you flag in one project stays flagged everywhere.
- **Release docs-gap skill** (t1355): A new `aitask-docs-gap` skill reviews everything landed since the last release, classifies which changes are missing documentation, and files a single documentation task covering the gaps.

### Bug Fixes

- **Python suite verdict** (t1179): The Python test suite now ends with an unmissable pass/fail banner derived from the real exit status, so a failing run can no longer look like a passing one.
- **Codex skill launch** (t1221): Launching a skill through Codex now validates its arguments across every operation and refuses malformed input instead of composing a broken command.
- **Verified-parity baseline** (t1232): Fixed a test that compared shipped model scores against live project config, so local model customizations no longer break the suite.
- **Board field persistence** (t1243_2): Saving a board change now writes only the fields the caller actually changed, instead of rewriting the whole set and clobbering concurrent edits.
- **Board filter row width** (t1247): The board's filter row now measures its own width and reflows the search box vertically on narrow terminals instead of overflowing.
- **Board scroll jump** (t1248): Navigating the board no longer jumps unexpectedly when the focused card is off-screen — movement is re-anchored to what you can actually see, and focus scrolls immediately.
- **Plain-bullet verification checklists** (t1264): A verification checklist written with plain bullets is no longer unrecoverable — a new `convert` action turns them into proper checkbox items without losing text or indentation.
- **Silent push failures** (t1265): `ait git push` now reports when a task-data push actually pushed nothing, instead of exiting successfully and leaving you to discover it later.
- **By-Trail refresh** (t1268): The By-Trail board view gained a clear refresh ladder (local, freshness, agent), per-card drift markers and accurate per-view key/footer labels.
- **Board header row** (t1278): The board's header row is drawn again, and the trail freshness marker survives resizing instead of being truncated away.
- **Double-tapped refresh** (t1279): A double-tapped `R` on the By-Trail agent refresh no longer fires the dialog twice.
- **Followed-agent task info** (t1282): A new `I` shortcut in the minimonitor opens task info for the agent you are following, even when a different card has focus.
- **Board error handling** (t1302): The board now degrades gracefully on any filesystem error during refresh, and board keys keep a stable position in task frontmatter instead of shuffling on every save.
- **Shadow review gate** (t1311): Fixed the shadow's implementation-review gate, which previously refused to review on a false "too early" premise, and added a configurable review depth per profile.
- **Board dialog errors** (t1314): Board dialogs no longer crash on unexpected subprocess errors, and the loading overlay is always dismissed.
- **Skill surface guards** (t1325): The skill verification guards no longer validate themselves against their own output, so a missing skill surface is actually caught.

### Improvements

- **Gate registry sync** (t635_34): A new `ait gates sync-registry` reconciles an installed project's gate registry with the framework reference — filling in missing fields, reporting conflicts and preserving your comments — plus a warning at pick time when an active gate has no verifier configured.
- **Shared shadow seam** (t1216_1): The shadow capture and snapshot logic moved out of the minimonitor into shared code so both monitors behave identically, with proper ordering guarantees when a shadow is rebound.
- **Configurable merge target** (t1233): A new `output_branch` profile key lets a task's final merge target be something other than your default branch, recorded in the plan header and drift-checked before the merge.
- **Stats module promotion** (t1235): Statistics data loading moved to the shared library layer, removing a path hack that made the work-report tooling reach into the stats TUI.
- **Syncer arrow navigation** (t1266): Arrow keys now move between the syncer's tab bar and its content, so you can navigate the whole TUI without reaching for other keys.
- **Shared narrow-terminal breakpoint** (t1251): The narrow/normal/wide terminal breakpoints are now defined once and shared, so TUIs adapt consistently at the same widths.
- **Structured concern dispositions** (t1274): Shadow concerns are now grouped by disposition in the picker, informational items are dimmed, untitled rows show a placeholder, and unrecovered markers are called out instead of silently dropped.
- **Shadow pane-id hardening** (t1307): The shadow skill no longer breaks when a pane id is truncated, and it can recover the right target through its own binding or an exact-match lookup.
- **Explore label handling** (t1312): Labels suggested during explore are now added to your project vocabulary and confirmed with you first, with a new profile key controlling whether that happens automatically, on request, or not at all.

### Documentation

- **Syncer documentation** (t1223_6): The syncer docs now cover all three tabs, the arrow-key navigation model, framework-version inspection and upgrades, and the cross-repo settings push wizard.
- **Docs gaps since v0.29.0** (t1361): Added a full reference page for the `ait gates` command family and documented the By-Trail board view, the COMPLETED agent status and the verification-checklist convert action.

### Performance

- **Board test fixture harness** (t1354_1): A shared board test fixture replaces per-file setup in the slowest board test files, cutting suite runtime and removing tests that used to skip themselves.

### Tests

- **Isolated Python test lane** (t1236): The Python test runner no longer leaks its own import path into tests, and a new lane imports each test file in a clean interpreter to catch hidden bootstrap assumptions.
- **Board movement baseline** (t1243_1): Added a characterization suite and performance baseline for board card movement, pinning current behaviour before reordering work begins.
- **Restored isolation lane** (t1306): Recovered the Python isolation lane and supporting files that a history rewrite had dropped.
- **Skill dispatch smoke test** (t1317): A new test checks every templated skill against all four agent surfaces, and the missing OpenCode stub it found was added.
- **Derived agent defaults** (t1318): Tests now derive expected code-agent defaults instead of pinning model names, so adding a model no longer breaks unrelated suites.
- **Label frontmatter characterization** (t1321): Pinned how `--batch --labels` normalizes, dedupes and sanitizes labels across all three task-creation paths.
- **Live shadow spawn smoke** (t1353): A live isolated-tmux smoke test now exercises monitor shadow spawn end to end against a real tmux server.

## v0.29.0

### Features

- **Implementation trails** (t1210, t1210_1–t1210_4): New `/aitask-trail` command builds a durable, wave-structured implementation plan across a topic's tasks — evidence-backed sequencing stored as a versioned artifact, with automatic drift detection when the underlying tasks change. The board gained a By-Trail view (`z`) that renders the waves as columns with drift badges and a detail view.
- **Work reports** (t1162_1–t1162_4): New `/aitask-work-report` drafts a manager-facing report from selected board columns — what shipped, what's in flight, and an opt-in delivery projection based on your recent velocity. Launch it from the board with `w`.
- **Chatlink config panel and setup wizard** (t1149_2, t1149_3): The `ait chatlink` TUI now shows a live config-check panel (transport / runtime / operation) and ships a step-by-step setup wizard (`w`) that writes your Discord config for you instead of hand-editing YAML.
- **Live Discord validation** (t1149_5): The wizard verifies your bot token against Discord for real — login, privileged intents, channel visibility, and channel permissions — before you save.
- **Four-tier shadow implementation review** (t1158): The shadow companion's implementation review now offers Quick / Basic / Standard / Deep tiers with explicit correctness and cleanup angles, verdicts, and a per-finding disposition (blocking / follow-up / informational).
- **Explore with an agent picker** (t1148): `X` in the TUI switcher launches `/aitask-explore` after letting you pick the agent and model.
- **Shadow with an agent picker** (t1152): `E` in the minimonitor launches a shadow companion with an agent/model picker, alongside the existing `e`.
- **Framework version model** (t1223_2): Groundwork for in-app upgrades — the framework can now read its installed version, resolve the latest release, detect whether the target workspace is busy, and hand off an upgrade request safely.
- **Opus 5 and Sonnet 5** (t1241): Registered for Claude Code and promoted to the defaults for the heavier operations (pick, explore, learn, trail, brainstorm).

### Bug Fixes

- **`ait setup` misses Codex config seeds** (t1185): A clean setup now populates the four agent config seeds into `aitasks/metadata/` instead of leaving them absent.
- **Install through dangling symlinks** (t1193): `install.sh` now repairs (or diagnoses) a dangling `aitasks`/`aiplans` symlink instead of aborting mid-install.
- **Install commits sweeping unrelated work** (t1145): The installer now path-scopes its commits, so your other staged changes are never swept into a framework commit.
- **Crew runner config never delivered** (t1196): The crew runner config template is now actually installed and seeded, matching what the docs claimed.
- **Applink secrets not ignored** (t1132): `ait setup` now seeds the applink `.gitignore` entries so TLS keys and session files aren't committed.
- **Seeded gate registry drift** (t1147): The gate registry now has one canonical source shared by install, setup, and the live data branch, with a drift guard.
- **Manual-verification tasks got the risk gate** (t1156): Manual-verification tasks are now restricted to gates they can actually reach, so they no longer stall on a code-health risk gate.
- **Explore output invisible on Fable 5** (t1150): The explore skill now embeds its progress summary in the question widget, so it stays visible on agents that don't render pre-tool prose.
- **Agent/model picker truncated in narrow panes** (t1153): The picker adapts to narrow hosts like the minimonitor, Esc reliably cancels, and the switch hint no longer clips.
- **Shadow review dropped findings** (t1200): The review's disposition rubric and cap rules were reworked so a genuine defect can never be silently omitted; omissions must be disclosed.
- **Shadow concerns lost to line wrapping** (t1167, t1187): Concern markers split across wrapped terminal rows are now rejoined, and truncated capture blocks are detected with a deeper retry.
- **Clipboard copies from hidden tmux panes** (t1161): Copying from a TUI in a non-visible tmux pane now reaches the system clipboard.
- **Verification checklist em-dash truncation** (t1208): Checklist items containing an em dash are no longer cut short when annotations are stripped.
- **Board: empty columns unfocusable** (t1209): Empty columns now carry a focusable placeholder, so you can navigate to and act on them.
- **Board: collapsed placeholder focus shade** (t1212): The collapsed-column placeholder uses the accent focus shade instead of flipping to gray.
- **Board: double-click bypassed action gating** (t1245): Double-clicking a task card no longer toggles children in views where the action is disabled.
- **Board: dialog "run" ignored branch overrides** (t1225): All six dialog run paths now go through one dispatcher, so branch/command overrides apply consistently.
- **Settings dropped unknown default profiles** (t1219): Profile keys the settings UI doesn't recognize are now shown read-only and preserved on save instead of being deleted.
- **Chatlink live-check hints** (t1189): Failure hints now include a bot-invite URL and a link to the public docs instead of internal paths.
- **Chatlink wizard stale picker rows** (t1204): A failed member/channel refresh now marks the affected picker stale rather than silently showing outdated rows.
- **Gate lock stale reclaim race** (t1188): Reclaiming a stale gate lock is now single-winner and TOCTOU-safe.
- **Internal test-suite fixes** (t1143, t1160, t1211, t1240): Python 3.14 module-loading crash in the shortcut sweep, drift in the quick-jump table, cross-test module identity leakage, and monitor tests renaming your real tmux windows.

### Improvements

- **Gate activation resolved at render time** (t635_33, t635_35): A task's enforced gate set is now materialized once when the task is claimed — with provenance for which profile and inputs produced it — and read through one validated path everywhere, including the remote and web lanes.
- **`docs_updated` gate uses the config resolver** (t1110): The doc-update guide is located through the standard config resolver, so a configured path with quotes or comments resolves correctly.
- **Chat authorization modes** (t1186_1): Explicit `deny_all` / `open_members` / `restricted` postures for who may file bug reports, with a pinned precedence and warnings for ignored lists.
- **Allowlist picker in the wizard** (t1186_2, t1186_4): The wizard fetches your Discord channel members and roles and lets you pick them from a filterable list instead of typing IDs.
- **Wizard resumes a partial setup** (t1190): An interrupted wizard run saves a token-free draft and offers to resume where you left off.
- **Wizard step order** (t1186_3): Token and live check now come before the allowlist step, so the fetched pickers are available when you need them; step numbering is derived, not hardcoded.
- **Shadow review tier names** (t1169): Tiers renamed to clearer names, with the old names kept as permanent aliases; the Codex two-stage chooser was dropped.
- **No plan mode injected for Codex agents** (t1171): Codex launches in its default mode; ~550 lines of plan-mode injection machinery and the `pexpect` dependency are gone.
- **Work report consolidation** (t1226): The report is consolidated before the satisfaction rating step.
- **Sonnet 5 as the default for lighter operations** (t1242).
- **Tabbed syncer** (t1223_1): The syncer TUI is now a tabbed shell (Branches / Versions / Settings), with actions gated to the active tab.
- **Internal restructuring** (t1149_1, t1217): Chatlink preflight checks extracted into a reusable module; `task_yaml` promoted out of the board package into `lib/` with a layering guard.

### Documentation

- **Work report docs** (t1162_5): New skill and workflow pages, plus board reference/how-to updates.
- **Agent attribution prose** (t1181): Replaced a stale plan-mode example with wording that holds for every supported code agent.

### Tests

- **Gate lock characterization** (t1183): 36 assertions pinning the gate mutex's serialization, key derivation, and stale-reclaim behavior ahead of an upcoming change.
- **Seed manifest drift guards** (t1194, t1197): New guards catch seed files that install or setup fail to deliver, including installers wired after the seed cleanup.
- **Zero-collection test guard** (t1229): Every `tests/test_*.py` must collect at least one test and import cleanly, so a silently-empty suite can't pass.

### Maintenance

- **Retired the pickn staging experiment** (t635_36): Removed the `task-workflown` fork and `aitask-pickn` stubs, with an upgrade migration that prunes them from already-installed projects.

## v0.28.0

### Features

- **Bug-report intake from chat** (t1120_1–t1120_7): Report a bug straight from Discord and a sandboxed agent explores your codebase, asks clarifying questions back in the thread, and files a structured, ready-to-work task. Ships as the `ait chatlink` TUI/daemon with Docker-isolated agent execution.
- **Artifact storage & sharing** (t1076_1–t1076_3): New `ait artifact` CLI backed by a shared storage substrate — stable handles, version history, and pluggable backends (including a shared-directory backend) for storing and sharing build artifacts across a team.
- **Slack support** (t1074_3): New Slack chat adapter (Socket Mode) so chat-driven workflows run on Slack alongside Discord.
- **Auto Cloudflare tunnel for applink** (t1061_3): `ait applink --auto-tunnel` spins up a Cloudflare Quick Tunnel automatically, letting your phone reach the workspace from outside the LAN with no manual tunnel setup.
- **Custom pairing endpoints for applink** (t1061_1): New `--advertise-*` flags and `advertised_*` config keys let you override the endpoint advertised in the pairing QR, so pairing works over mesh VPNs and custom network topologies.
- **Cross-repo syncer** (t1138): The syncer TUI now spans multiple repositories — one row per repo×ref with per-repo sync/pull/push.
- **Shadow-agent status glyph** (t1133): The monitor and minimonitor now show a shadow-agent indicator (`● ◆`) next to each agent.
- **GPT-5.6 models** (t1146): Added GPT-5.6 Sol, Terra, and Luna to the Codex and OpenCode model registries.

### Bug Fixes

- **Safer `ait setup` on a dirty tree** (t1128): Non-interactive setup no longer sweeps unrelated uncommitted work into a framework commit; also fixed Discord silently dropping message attachments.
- **Monitor window mislabeling** (t1130): The monitor no longer renames an unrelated window when `TMUX_PANE` is absent.
- **Minimonitor switcher dialog** (t1122): The raw-agent dialog now adapts to the narrow minimonitor switcher.
- **Shadow doc parsing** (t1123): Fixed a shadow doc that triggered a false concern-block match.

### Documentation

- **Bug-report intake docs** (t1120_7): New user + runtime documentation for the chatlink bug-report intake workflow.
- **Phase-2 tunnel how-to** (t1061_2): New guide for reaching applink across networks via tunnels, organized by the TLS certificate the phone sees.

### Performance

- **Monitor refresh offload** (t1111_4): Monitor capture/classification CPU work now runs off the UI thread, removing UI freezes.
- **Preview render offload** (t1111_5): The monitor's focused-pane preview render is now offloaded off the UI thread, keeping window switching instant.

## v0.27.1

### Bug Fixes

- **Cross-repo child creation** (t1117): You can now create a child task in a linked project by combining `--project` and `--parent`, and project-routed creation returns an absolute path to the new task.
- **Inapplicable board footer actions hidden** (t1112): The board no longer offers footer actions (Commit, Pick, Brainstorm, Cross-repo, Toggle Children, etc.) that don't apply to the current selection or focus.

### Improvements

- **Shadow implementation review** (t1119): The shadow companion can now critically interrogate a finished implementation — reviewing the task, plan, and real diff against the final notes — as a new adversarial review mode alongside its planning-stage checks.

## v0.27.0

### Features

- **Machine-verified quality gates** (t635_12): Build, test, and lint gates now run automatically before a task can complete; each gate is skipped when its command isn't configured for the project.
- **Async human gates** (t635_15): Sign off on review/merge approval gates out-of-band with `ait gate pass`, using code-bound signatures so an approval can't be silently reused against different code.
- **Documentation gate** (t635_19): New `docs_updated` gate walks you through updating project docs as part of finishing a task.
- **Multi-stage completion stats** (t635_20): Stats now track in-flight (done-but-awaiting-gates) tasks and per-phase pipeline timings.
- **Task attachments** (t1030_1, t1030_2, t1030_3): New `ait attach` command attaches files to tasks — content-addressed storage, reference counting, garbage collection, and correct handling across archive and fold.
- **Learn a skill from anywhere** (t1071_2): New `/aitask-learn-skill` command generates a complete skill from a local file, URL, repo path, or a live terminal pane.
- **Shadow error diagnosis & learner spawning** (t1071_1, t1071_5): The shadow companion can diagnose a followed agent's errors on request and spawn a learner agent to capture a skill from what it's doing.
- **Applink scrollback history** (t1057): The mobile companion can request older terminal scrollback beyond the live viewport.
- **Platform-agnostic chat abstraction** (t1074_1): Added a ChatAdapter core (with a full mock) as the foundation for chat-platform integrations.
- **Unified artifact storage design** (t1065): Landed the design for native artifact storage/sharing built on a stable-handle / mutable-manifest model.

### Bug Fixes

- **Reliable installs & upgrades** (t1075): Downloads release tarballs from the CDN instead of the rate-limited API, and honors an explicitly requested version.
- **Clearer ID-counter errors** (t1077, t1087): A counter fetch failure is now distinguished from a genuinely uninitialized setup on both the claim and peek paths.
- **ID counter drift hardening** (t1079): Task ID assignment self-heals against counter drift.
- **Attachment reference cleanup** (t1093, t1096): Hard-deleting a task now releases (or rebinds, for folded tasks) attachment references so blobs aren't orphaned.
- **TUI session identity collisions** (t1099): Session identity is keyed on project path, fixing collisions between repos that share a default session name.
- **Applink viewport-only rows** (t1054): Live terminal frames stream only the visible viewport, fixing row misalignment.
- **Applink pause verb** (t1055): The mobile client can pause the content stream.
- **Project registry race** (t1073): Concurrent registry writes no longer lose group assignments.
- **`ait stats tui`** (t1083): Now routes to the stats TUI instead of erroring.
- **Stats TUI registered repos** (t1098): Shows all registered repos.
- **Model picker ranking** (t1082): Recently-verified models rank ahead of legacy fallbacks.
- **Board in-flight card polish** (t635_22): Fixed op-hint brackets being swallowed and clarified empty-gate copy.
- **Fail-closed folded-task delete** (t1102): The board fails closed if unfolding children during a delete errors.
- **Agent launch window default** (t1115): Agent/create launches default to a new tmux window instead of reusing a remembered one.
- **Minor fixes** (t1002, t1095): Silenced a benign shellcheck info; fixed a stale shadow-spawn test assertion.

### Improvements

- **Unified gate declaration** (t635_14): Profiles declare their gates via a single `default_gates` list.
- **Risk evaluation gate** (t635_13): Verifies a task's plan documents code-health and goal-achievement risk.
- **Concurrent gate-ledger merges** (t635_21): Gate records made on different machines auto-merge on sync instead of conflicting.
- **Board by-topic sort modes** (t1035): By-Topic view offers recency, topic-id, size, and alphabetical sorting (press `o`).
- **Shadow feedback staleness indicator** (t1104): Shows when the shadow's analysis is stale relative to the followed agent's current screen.
- **Deeper shadow plan review** (t1071_3): A `--deep` flag captures more scrollback during plan review.
- **Configurable skill-authoring guide** (t1071_6): The learn-skill flow uses a configurable authoring-standards guide.
- **Optional learn-skill wrappers/commit** (t1100): Cross-agent wrappers and committing are now optional when generating a skill.
- **Applink history depth limit** (t1092): History capture depth is configurable and bounded independently of live monitoring.
- **Applink pane titles** (t1114): Mobile pane status includes task titles.
- **Attachment metadata layout** (t1030_5): Evaluated and settled on per-blob attachment metadata.

### Documentation

- **Topic anchoring concepts** (t1034): Documented anchor/topic grouping.
- **Learn & shadow docs** (t1071_7): Added website docs for the learn-skill command and shadow agent.

### Performance

- **Focused-pane content streaming** (t1045): Applink streams binary terminal content only for the focused/subscribed pane.
- **Monitor gate-summary cache** (t1111_1): Caches gate summaries by file mtime instead of re-reading every tick.
- **Faster focus switching** (t1111_2): Reduced redundant re-rendering when switching focus in the monitor.
- **Non-blocking monitor refresh** (t1111_3): Removed synchronous tmux calls from the monitor refresh path.

### Tests

- **Git-tag resolver drift guard** (t1084): Guards parity between the installer and library git-tag resolvers.
- **Remove geminicli from fixtures** (t1086): Fixtures updated to only expect supported agents.

### Maintenance

- **Applink data-plane limits** (t1007): Hardened applink with resource limits (frame size, pane counts, keyframe cadence).
- **Port learn-skill cross-agent** (t1071_4): Ported the learn-skill command to Codex and OpenCode.

## v0.26.1

### Features

- **Launch a bare code agent from the TUI switcher** (t1070): The TUI switcher gained an `e` shortcut to start a code agent in a fresh window with no task attached, letting you pick the agent and model on the spot for ad-hoc work.

### Bug Fixes

- **Resilient `ait upgrade` under GitHub rate limiting** (t1069): `ait upgrade` and `ait setup` now handle GitHub API rate limits gracefully — falling back to git tags and reporting accurate status instead of failing with a misleading "No releases found" message.

## v0.26.0

### Features

- **Gate orchestrator engine** (t635_11): Added a gate orchestrator that runs a task's declared verification gates — handling retries, parallelism, and stuck-detection — plus `ait gates run` and gate-authoring scaffolding.
- **Resume in-flight tasks** (t635_6): Added an `aitask-resume` command that re-enters an interrupted task at its last checkpoint, driven by the recorded gate ledger.
- **Gate-aware task picking** (t635_7): `aitask-pick` now surfaces in-flight tasks as resume candidates and routes a picked task straight back to where it left off.
- **Shared gate-ledger parser** (t635_8): Added a shared parser for gate-run state so TUIs and tools read task progress from one consistent source.
- **Board In-Flight view** (t635_9): The board gained an In-Flight view listing actively implementing tasks with their gate state and a one-key resume launch.
- **Monitor gate status** (t635_10): The monitor now shows a compact gate summary (passed/pending/failed) for each running agent.
- **Mobile live terminal streaming** (t822_8): Applink can stream live terminal snapshots to the mobile companion as compact binary keyframes.
- **Mobile delta streaming** (t822_9): Terminal updates stream as row-level deltas, sending only changed lines to the mobile app.
- **Mobile append fast path** (t822_10): Scrolling output uses an append fast path that sends just the new bottom rows, cutting bandwidth for log-like panes.
- **Mobile task-action handshakes** (t822_11): Added confirm/suggest handshakes for restarting a task or picking the next sibling from the mobile app.
- **Headless applink bridge** (t822_13): `ait monitor --headless-for-applink` runs the mobile bridge without the terminal UI, printing an ASCII-QR pairing block — ideal for servers.
- **Device name in pairing QR** (t822_5): The mobile pairing QR now carries the host's name so the companion app can label the connection.
- **Applink firewall doctor** (t1043): Applink diagnoses LAN firewall issues at launch and offers a guided, consent-based fix so pairing isn't silently blocked.
- **Project groups** (t1025_1): Projects can be organized into named groups via `ait projects group`, with an explicit ungrouped bucket and slug validation.
- **Two-axis project navigation** (t1025_2): The TUI switcher and stats view added group-aware navigation, letting you cycle by project group as well as by session.
- **Project Groups settings tab** (t1025_3): The settings TUI gained a Project Groups tab to assign, clear, rename, and sync groups, with create-on-type support.
- **Topic anchor field** (t1016_1): Tasks can carry an `anchor` field grouping them under a root topic, with `--anchor`/`--followup-of` flags on create and update.
- **Board By-Topic view** (t1016_4): The board gained a By-Topic view (`y`) that groups tasks into topic lanes by their anchor, with an editable anchor field in task detail.
- **Shadow concern format** (t1037_1): Defined a structured concern-block format and parser so a shadow agent's plan critiques can be machine-read.
- **Shadow emits concerns** (t1037_2): The shadow agent now emits its plan challenges and assumption checks as a structured, prioritized concern block.
- **Concern picker** (t1037_3): Added a picker modal to select among a shadow agent's surfaced concerns and copy them for the followed agent.
- **Forward shadow concerns** (t1037_4): minimonitor can capture a shadow agent's concerns (`c`), offer them automatically, and copy the selected ones to the clipboard.

### Enhancements

- **Restart operations from Running tab** (t1018_2): The brainstorm Running tab can re-run a whole operation group fresh (`n`) or retry-apply it (`i`), with one-call group cleanup.
- **Double-click to open group detail** (t1018_3): Double-clicking a group row in the brainstorm Running tab opens its detail, and a focused+hovered row keeps the accent color.
- **Cross-group project browsing** (t1036): Session cycling in the switcher and stats walks a cross-group ring, re-pointing the group axis as you move.
- **Auto-refresh In-Flight board** (t1024): Switching to the board's In-Flight view reloads task and gate state automatically.
- **DAG node marks** (t1004): Marked nodes in the brainstorm graph show a ☑/☐ checkbox glyph, matching the list view.
- **Follow-up anchor provenance** (t1016_3): Auto-created follow-up tasks inherit their origin via `--followup-of`, keeping them grouped with the originating topic.
- **Richer concern framing** (t1037_6): Shadow concern bodies carry full framing (problem, why it bites, how to confirm) rather than a bare one-liner.

### Improvements

- **Unified Browse tab** (t983_3): Merged the brainstorm list and graph tabs into a single Browse tab with a toggle and one shared node-detail panel.
- **Operations dialog** (t983_4): The node-action dialog became a unified Operations dialog with selection-aware ops, a target summary, and in-modal help.
- **Node Hub overlay** (t983_5): Pressing Enter on a node opens a Node Hub overlay combining detail view with an Operations entry point.
- **Pre-seeded operation wizard** (t983_6): Launching an operation from a node or marked set pre-seeds the wizard, skipping the redundant node-selection step.
- **Compare overlay** (t983_7): The brainstorm Compare tab became an on-demand overlay reachable from the Node Hub and Browse.
- **Session tab** (t983_8): Split session-lifecycle actions into their own Session tab, keeping the operations picker focused on design ops.
- **Running tab + status strip** (t983_9): Renamed the Status tab to Running, added an always-on runtime strip, and added agent cleanup/retry actions.
- **Operation wizard as overlay** (t983_11): Moved the multi-step operation wizard out of a tab into a dedicated modal screen.
- **Footer keybinding hygiene** (t1018_1): Scoped brainstorm retry actions to their owning tab and replaced undeliverable chord shortcuts with working ones.
- **Single Browse cursor state** (t1003): Consolidated the brainstorm Browse cursor onto a single selection model.
- **Modularized brainstorm code** (t1048): Split the large brainstorm TUI module into focused submodules, shrinking the main file by ~39% with no behavior change.
- **Named project registry records** (t1029): Project registry rows are parsed into named records for clearer, safer field access.
- **Shared group-cycle logic** (t1033): Centralized the project-group cycling logic shared by the switcher and stats views.

### Bug Fixes

- **Cross-repo & archived board relations** (t1021): The board resolves archived tasks in cross-repo, child, and folded relations.
- **Board detail actions from dependencies** (t1062): Fixed board detail actions being dropped when a task was opened from a dependency.
- **Parent/child task resolution** (t1026): A parent id no longer wrongly matches an active child.
- **Primary-branch detection in sync** (t1027): Sync/desync detects the repo's primary branch instead of assuming `main`.
- **Primary-branch in contribute/externalize** (t1031): Fixed hardcoded `main` assumptions in the contribute and plan-externalize flows.
- **Brainstorm comparator lifecycle** (t1020): Gave the comparator a proper completion lifecycle so results apply reliably.
- **Brainstorm crew status** (t1041): Fixed stale crew status by deriving the rollup on read.
- **Brainstorm tab-switch keys** (t1060): Tab-switch keys fire from any tab, not just Browse.
- **Brainstorm wizard/preview UX** (t1047): Fixed several node-operation wizard and preview-checkbox UX bugs.
- **Brainstorm config mount timing** (t1050): Hardened config mounting so the proposal preview populates reliably.
- **Root node delete guard** (t1010): Guarded against deleting the root node in a brainstorm graph.
- **Brainstorm footer scoping** (t1039): The footer no longer shows actions that don't apply to the current tab.
- **Brainstorm cycle-field contrast** (t1019): Fixed low-contrast text on a focused cycle field.
- **Focused-row hover color** (t1038): Fixed focused brainstorm rows losing their accent color on hover.
- **Applink empty subscribe** (t1044): An empty applink subscribe expands to all panes instead of subscribing to none.
- **Monitor pane resize** (t981): Fixed monitor pane resize to use the subprocess path, restoring correct geometry.
- **Narrow agent-command dialog** (t1012): Fixed the minimonitor agent-command dialog to render correctly in narrow panes.
- **Codex plan helper readiness** (t1006): The Codex plan helper waits for the composer to be ready before sending the prompt.
- **Codex/OpenCode mirror markers** (t1028): Fixed duplicated instruction markers in the Codex and OpenCode mirrors.
- **Helper-script permission drift** (t1001): Restored a missing helper-script permission entry that caused approval drift.
- **Pre-existing test failures** (t1014): Fixed pre-existing board and workflow test failures.
- **Multi-session monitor test** (t987): Fixed a multi-session monitor test by isolating its tmux environment.

### Documentation

- **Brainstorm TUI docs** (t929_3): Added a code-verified brainstorm TUI documentation set (overview, how-to, reference).
- **Brainstorm agent defaults** (t968): Documented brainstorm per-agent model defaults and stopped the settings UI from rendering orphaned agent rows.
- **Project group docs** (t1025_4): Added code-verified documentation for project groups and the new navigation behaviors.
- **Anchor docs** (t1016_2): Documented the new task `anchor` field across all schema, skill, and website surfaces.
- **Shadow agent docs** (t986_6): Documented the shadow companion agent across the framework docs and website.
- **Shadow concern picker docs** (t1049): Documented the shadow concern-forwarding flow and the minimonitor `c` picker.
- **Applink permissions docs** (t822_12): Synced the applink permission/verb gating table with the canonical command inventory.
- **Monitor design doc refresh** (t1013): Refreshed the applink monitor-port design doc to drift-proof symbol references.

### Maintenance

- **Applink security hardening** (t985): Hardened applink security — TLS 1.2+ floor, connection/rate caps, input validation on all verbs, secure file permissions, and audit logging.
- **Applink push scheduler resilience** (t822_14): Hardened the push scheduler against send failures and added resilience tests.
- **Brainstorm stale-ref cleanup** (t1008): Removed stale references to retired brainstorm detail/patch operations.

## v0.25.0

### Features

- **Gate ledger substrate** (t635_1): Tasks can now carry named approval checkpoints ("gates") recorded in a durable ledger — the foundation for gate-aware dependency, archival, and resume behavior.
- **Task-workflow checkpoint recording** (t635_2): With the new `record_gates` profile option, the task workflow records its approval checkpoints (plan approved, risk evaluated, build verified, review approved, merge approved) as gate runs. Enabled by default on the `fast` profile.
- **Dependency-unblock semantics** (t635_3): A task's dependents are now released as soon as its integration gates pass, rather than waiting for the task to fully complete.
- **Gate-guarded archival** (t635_4): A task that declares gates won't archive until all of them pass, with an in-session "resolve now & archive" offer and an `--ignore-gates` escape hatch.
- **Ledger-driven re-entry** (t635_5): The task workflow is now re-entrant — picking up an in-flight task resumes it at the right point (planning, implementation, or post-implementation) based on its recorded checkpoints.
- **Applink WebSocket listener** (t822_7): Added the applink control plane — a paired, TLS-secured `wss://` listener that lets the mobile companion app connect, plus a Devices screen for viewing and revoking paired devices.
- **Shadow context fetch** (t986_3): Added a helper that resolves a task's file and most-recent plan (and optionally sibling context) to feed the shadow companion.
- **Shadow companion command** (t986_4): Added `/aitask-shadow`, an advisory companion that reads a followed agent's terminal output to explain it, help answer a prompt, or critically challenge its plan.
- **Minimonitor shadow trigger** (t986_5): The minimonitor can now launch a shadow companion for the followed agent (the `e` key), with a configurable agent/model and same-window-vs-separate-window placement.

### Bug Fixes

- **Preserve local models on upgrade** (t982): Upgrading now merges new seed models into your model configuration instead of overwriting it — local entries are kept and new ones appended.
- **Monitor refresh benchmark** (t984): Fixed the monitor-refresh benchmark to patch the current monitor internals instead of a removed symbol.
- **Cross-repo deps in board detail** (t990): The board detail view now shows cross-repo dependencies, and opening a linked cross-repo task renders its metadata and body correctly instead of raw YAML.
- **Project resolver whitelist** (t991): Whitelisted the project-resolver helper so code agents can resolve cross-repo project names without a permission prompt.
- **Archived tasks in board dialogs** (t992): Board relation dialogs (Depends / Verifies) now resolve and open archived tasks read-only instead of failing to find them.
- **Narrow-pane sibling dialogs** (t998): Fixed cramped rendering of the minimonitor's next-sibling dialogs in narrow panes — they now widen and stack their buttons vertically.

### Enhancements

- **Minimonitor shadow layout** (t994): Improved the minimonitor shadow pane (placement and configurable width), reorganized the footer, added an `r` refresh binding, and wrapped the task description onto two lines.
- **Trim kill-confirm dialog** (t995): Trimmed the minimonitor's kill-confirmation dialog so it fits in narrow panes.
- **Shadow startup greeting** (t997): The shadow companion now greets you with its capabilities at startup and proactively surfaces relevant observations after each capture.

### Improvements

- **Extract monitor core** (t822_6): Extracted a Textual-free headless monitor core module — the shared substrate for the monitor TUIs and the new applink listener (no user-visible behavior change).
- **Brainstorm node detail panel** (t983_1): Refactored the brainstorm node-detail view into a reusable panel widget.
- **Brainstorm node-selection model** (t983_2): Added a headless node-selection model (primary cursor + marked set) for the brainstorm TUI.
- **Pane-keyed monitor state** (t986_1): Re-keyed monitor state by pane so multiple agents per window — and shadow panes — are tracked and excluded correctly.

### Tests

- **Multi-session monitor test update** (t999): Aligned the multi-session monitor test suite with the monitor_core package and the new shadow-target pane field.

### Maintenance

- **Stale test comment fix** (t915): Fixed a stale comment in the skill-render test suite.
- **Port shadow to Codex** (t988): Ported the `/aitask-shadow` command to Codex CLI.
- **Port shadow to OpenCode** (t989): Ported the `/aitask-shadow` command to OpenCode.

## v0.24.0

### Features

- **Gates framework roadmap** (t635): Locked the design decisions and roadmap for an upcoming task-gates framework, including a documentation track and a `docs_updated` gate.
- **Kill & next commands in minimonitor** (t944): The minimonitor can now kill the followed agent (`k`) or launch its next sibling task (`n`) directly, and shows the followed agent in its own dedicated panel separate from the general list.
- **Reusable proposal preview pane** (t945_1): Added a side-by-side proposal preview to the brainstorm TUI, with a section minimap and adjustable split ratios.
- **Proposal preview in the explore wizard** (t945_2): The brainstorm explore wizard now shows the source node's proposal side-by-side as you configure the next step.
- **Source-node choice & preview in decompose** (t945_3): The module-decompose wizard now lets you pick the source node and previews its proposal side-by-side, with full Tab navigation across inputs, minimap, and proposal.
- **Fable 5 model for Claude Code** (t966): Registered the Fable 5 (`claude-fable-5`) model so it can be selected for Claude Code agents.

### Enhancements

- **Review module decomposition before applying** (t929_1): module_decompose now offers a "Review before apply" gate where you can preview the proposed breakdown and re-run it with steering notes before it lands.
- **Agent-proposed module sets** (t929_2): module_decompose gained an "Agent-proposed" mode that infers the module breakdown from the plan instead of requiring you to name modules up front.
- **Tmux sessions survive compositor restarts** (t943): Agent tmux sessions now launch in a persistent systemd user slice, so they survive a session/compositor teardown (e.g., a Wayland compositor restart).
- **Dedicated tmux server** (t953): `ait` now runs its tmux sessions on a dedicated, persistent socket isolated from your default tmux server, with a configurable opt-out and a legacy-attach offer.
- **Line-numbered proposal view** (t954): Added a `Ctrl+Shift+L` toggle that switches the brainstorm proposal preview to a syntax-highlighted, line-numbered source view.
- **Hardened tmux server creation** (t956): New tmux servers spawned by agent launches now land in a persistent slice (with setsid/plain fallbacks), making detached agent sessions more robust.
- **Fuzzy search for shortcuts** (t958): The shortcut editor and the Settings Shortcuts tab now have a fuzzy filter box for quickly finding keybindings.

### Bug Fixes

- **Codebrowser ANSI-file hang** (t940): Fixed the codebrowser hanging on files containing raw ANSI/control characters; those bytes now render as visible control-picture glyphs.
- **Monitor window rename** (t941): The monitor now renames only its own tmux window on startup instead of an untargeted rename that could hit the wrong window.
- **TUI switcher default project from minimonitor** (t947): Opening the TUI switcher from the minimonitor now defaults to the followed agent's project, regardless of list focus.
- **Dead minimap Tab binding** (t949): Removed a dead minimap class carrying a misleading, latent Tab binding.
- **tmux test bitrot** (t951): Fixed two broken tmux tests (a relative-import failure and a stale field assertion).
- **stats-tui missing from help** (t963): `ait help` now lists the `stats-tui` command.
- **App-scope shortcut remapping** (t964): Custom App- and modal-scope keybinding overrides now take effect on the live keymap immediately, instead of silently requiring a restart.
- **Settings shortcuts test isolation** (t972): Fixed a test-ordering failure in the Settings Shortcuts tab caused by shared label-case cache state.
- **Detached TUI-spawned agents** (t974): Agents launched from a TUI (board, codebrowser, sync) now run in their own session and survive quitting the TUI that spawned them.
- **History progressive-load fixes** (t975): Fixed the codebrowser History view dropping child tasks during progressive loading and serving stale data; it now reconciles the window and auto-refreshes on open.
- **Minimonitor pane width on resize** (t978): The minimonitor companion pane now stays pinned to its target width when the terminal is resized.

### Improvements

- **Brainstorm: drop detail/patch ops** (t891_2): Removed the brainstorm `detail`/`patch` operations and the detailer/patcher agents as part of the move to a proposal-only model.
- **Brainstorm: remove plan data model** (t891_3): Removed the brainstorm plan data model and the plan-tab TUI surfaces.
- **Brainstorm: finalize exports a proposal** (t891_4): Brainstorm "finalize" now exports the node's proposal to `aiplans/` and blocks if a decomposed module still needs syncing.
- **Brainstorm initializer cleanup** (t672): Simplified the brainstorm initializer's error handling, removing a stale slow-watcher path.
- **Editable Settings tab-switch keys** (t896): The Settings tab-switch keys are now driven by the keybinding registry — editable, reflected in footer hints, and shown in each tab title.
- **NodeDetailModal minimap pane** (t946): Moved the NodeDetailModal section minimap into a fixed sibling pane with exact-heading scrolling.
- **Tmux command gateway** (t952_1, t952_2, t952_3, t952_4, t952_5): Centralized all tmux invocations (Python and shell) behind a single gateway that owns socket policy and exact-match targeting, re-pointed the monitor's control mode through it, and added a lint guard preventing new raw tmux calls.
- **Shared numbered source view** (t959): Extracted a shared line-numbered source-view widget used by both the codebrowser and the brainstorm proposal preview.
- **Single projects.yaml registry reader** (t970): Collapsed the projects.yaml registry reader to a single authoritative implementation shared by the read and write paths.
- **Dead-code cleanup** (t976): Removed a dead `find_terminal` helper from the codebrowser.

### Documentation

- **Monitor-to-applink port design** (t822_3): Added a design doc mapping the monitor's headless core and protocol verbs for the mobile companion port.
- **Brainstorm architecture v2** (t891_1): Authored a proposal-only brainstorm engine architecture doc and archived the v1 (two-level plan) design.
- **AgentCrew docs** (t917): Documented `ait crew` and the AgentCrew concept on the website, including all subcommands and the dashboard/logview TUIs.
- **tmux pane-switching shortcuts** (t948): Documented native tmux pane-switching shortcuts and how to focus the minimonitor from the agent pane.
- **Wish/SSH transport evaluation** (t950): Added an evaluation of SSH-based serving (charmbracelet/wish) as a complementary access path alongside the native mobile transport.
- **Persistent tmux workspace docs** (t957): Documented how to keep a self-launched tmux server alive across a compositor restart on Linux/Wayland.
- **Module design doc reconciliation** (t971): Updated the module-decomposition design doc to reflect the as-implemented (post-t756) proposal-only reality.
- **tmux gateway architecture** (t980): Documented the tmux gateway chokepoint, its centralized policies, and the raw-tmux freeze/allowlist.

### Tests

- **Run tmux tests alongside a live session** (t936): tmux tests now run against an isolated socket so they no longer refuse to run when a live tmux session is present.
- **CodeViewer render regression tests** (t960): Added render-contract regression tests for the CodeViewer after the shared numbered-source-view refactor.

### Maintenance

- **Hide migrate-archives from help** (t918): The one-time, upgrade-only `migrate-archives` command is now hidden from `ait help` (the command itself remains available).

## v0.23.1

### Bug Fixes

- **Cleaner installs and repeatable setup** (t938): Re-running the installer no longer aborts when the global `ait` shim is already present, and an untracked `packaging/` directory left behind by the installer is now removed automatically (a git-tracked `packaging/` is preserved).
- **Reliable test Python resolution** (t935): The test suite now invokes the project's resolved virtual-environment Python instead of a bare `python3`, preventing spurious `ModuleNotFoundError` failures when the system Python is missing `yaml`/`textual`.

### Enhancements

- **Rendered skill-closure ignore rules installed by setup** (t939): `ait setup` now writes gitignore rules that hide locally rendered skill-closure directories under `.claude`, `.agents`, and `.opencode` while still tracking the committed headless prerenders — so generated skill variants no longer show up as untracked clutter.

## v0.23.0

### Features

- **Brainstorm module decomposition** (t756): Break a brainstorm design into independent module subgraphs. Decompose, merge, and sync modules as first-class brainstorm operations, view per-module fluid status, and use the "Fast-track this module" preset to extract a module into a linked aitask in a single pass.
- **Risk evaluation in task planning** (t884): Planning now assesses two risk dimensions separately — code-health risk and goal-achievement risk — records them on the task, auto-creates before/after mitigation follow-up tasks, and force re-verifies a plan when a mitigation lands.
- **Cross-repo paired planning in explore** (t832_11): `aitask-explore` auto-detects cross-repo scope from your description and can create a cross-repo paired task that inherits the cross-repo planning flow.
- **Brainstorm node action dialog** (t925): The node picker surfaces all node operations — including cascade delete with a casualty preview — each with relevance hints.

### Bug Fixes

- **Explicit agent args beat the env var** (t703): `--agent`/`--cli-id` now take precedence over `AITASK_AGENT_STRING`, which acts only as a default.
- **macOS/BSD setup crashes fixed** (t931): `ait setup` no longer silently crashes on BSD; added seed fallbacks and POSIX-portable parsing.
- **Remaining macOS sed portability** (t932): Replaced GNU-only sed quantifiers with portable `-E` forms.
- **Board fast-path fallback** (t933): venv Python dependencies are validated at install time, with the PyPy fast-path falling back to CPython when deps are missing.
- **Risk evaluation reaches the verify path** (t909): the risk step now runs on the plan verify path, not just fresh planning.
- **Config-aware op-help hint** (t921): the brainstorm op-help hint shows the live keybinding instead of a hardcoded key.
- **Headless prerender freshness** (t894, t907): generalized the skill-verify headless prerender check and repaired git-equalized prerender drift via content diffing.
- **Drop minijinja from PyPy venv** (t930): removed an unneeded dependency from the PyPy install line.
- **Harden test assert helpers** (t920): guarded assert-grep calls against dash-prefixed needles.

### Improvements

- **Opt-in headless mode** (t778): `claude` headless `--print` is now gated behind an explicit `--headless` flag to reduce billing surprises.
- **Redesigned Settings → Execution Profiles tab** (t900): fixed selector, name filter, dirty-state-aware Save/Revert, and keyboard navigation.
- **Larger board task-detail dialog** (t904): taller dialog with collapsible metadata sections.
- **Board auto-refresh off by default** (t927): the board no longer auto-refreshes unless you set an interval (existing configured values are preserved).
- **Single-source level enum** (t911): priority/effort/risk levels now come from one canonical definition shared across bash and Python.
- **Internal refactors** (t898, t923, t937): declarative brainstorm wizard step machine; consolidated the test assert helpers into one shared library; switched fragile test `sed -i` calls to the `sed_inplace` helper.

### Documentation

- **`ait` command reference completed** (t914): added missing TUI, cross-repo, and maintenance command docs.
- **aidocs reorganized** (t901): loose docs moved into `framework/`, `packaging/`, and `codeagents/` subjects.
- **Codex workflow-compliance caveats** (t916): documented reasoning-effort guidance for workflow step compliance.
- **macOS awk/sed portability class** (t934): documented the BSD/macOS portability bug class for contributors.

### Performance

- **Slimmer CLAUDE.md** (t924): moved on-demand sections into `aidocs/`, cutting always-loaded context by ~30%.

### Tests

- **Brainstorm module-ops coverage** (t906, t913, t922): added apply-hardening, module-sync contract, and module-status compute contract tests.

### Maintenance

- **macOS compatibility audit** (t926): clean periodic audit; filed follow-ups.
- **pickn/workflown hardening sandbox** (t928): staging copies with stricter fail-closed gates.
- **Regenerate stale planning renders** (t903): refreshed drifted prerenders and goldens.

## v0.22.1

### Enhancements

- **Task risk fields** (t884_1): Tasks now support a `risk` field (high/medium/low) and a `risk_mitigation_tasks` list. Set them with `ait update --risk <level>` / `--risk-mitigation-tasks "a,b,c"`; risk is shown in `ait ls` and is viewable/editable in the board TUI.
- **`risk_evaluation` profile key** (t884_2): Added an opt-in `risk_evaluation` execution-profile key (in the Planning group) that gates risk evaluation during the planning step. Configure it per profile or from the settings TUI; it's off unless enabled.

### Bug Fixes

- **Board detail dialog arrow navigation** (t893): Restored up/down arrow-key field navigation in the board's task-detail dialog, while keeping arrow-key support in the shortcut editor's table.

### Documentation

- **AI-enhanced workflows homepage highlight** (t892): Added a fourth homepage feature highlight linking to the workflows docs, with the highlights reflowed into a 2×2 grid.

## v0.22.0

### Features

- **Cross-repo task dependencies** (t832): Tasks can now depend on tasks in *other* aitasks projects via new `xdeps`/`xdeprepo` frontmatter, with cross-repo blocking logic, a parallel cross-repo planning procedure, `ait board` picker support, interactive cross-repo task creation, cross-repo `explain-context`, and cross-project `aitasks#835_3` notation. Linked projects are referenced by logical name, not directory path.
- **Customizable keyboard shortcuts** (t848): Per-user keyboard-shortcut overrides now work across all TUIs, with an in-TUI shortcut editor modal, a Shortcuts tab in the settings TUI, and case-aware mnemonic label rendering.
- **Autonomous manual-verification mode** (t843, t845): Manual-verification tasks can run their checks autonomously — choose an impromptu or pre-built strategy, configurable per profile and from the settings TUI.
- **Claude Opus 4.8** (t853): Added Opus 4.8 to the model registry and promoted it to the default agent model.
- **Codex request-user-input flag** (t861): Added a Codex feature flag that enables request-for-user-input behavior.

### Bug Fixes

- **Compare-wizard improvements** (t873): Fixed glob dimension link expansion and badge counts, section scroll-to-position accuracy, added expandable dimension descriptions in the detail pane, and scoped/grouped/labeled the wizard's dimensions.
- **TUI task-directory handling** (t877, t881): The keybinding registry, user-config path, and TUI module/metadata loading now honor a non-default task directory.
- **YAML config guards** (t863, t864, t865): Hardened YAML loading/writing in the keybinding registry, user-config writer, and shortcut persistence against parse failures and style collisions.
- **Brainstorm nested sections** (t878): Fixed nested-section parsing and navigation in the brainstorm TUI.
- **TUI switcher overlay shortcuts** (t876): The TUI switcher overlay's shortcuts are now properly registered.
- **Board cross-repo picker navigation** (t886): Fixed keyboard navigation in the board's cross-repo reference picker.
- **add-model default target** (t852): Fixed the target of the default-agent-string update in `aitask-add-model`.
- **Stale Gemini note in CLAUDE.md** (t839): Removed an outdated Gemini reference from the Codex root note.
- **Test-fixture fixes** (t883, t890): Repaired the desync test fixture's Python resolution and the PR-contributor fixture's cross-repo re-exec scaffold.

### Improvements

- **Board task filtering** (t850): Reworked board filtering into an independent base-filter plus git and type toggles, with broader locked/free visibility rules.
- **Re-verification prompt** (t885): When a task plan is already verified, you're now asked whether to re-verify.
- **Eager subscope registration & mnemonic labels** (t848_9, t848_10): Shortcut subscopes register eagerly and labels render case-aware mnemonics.
- **Terminology cleanups** (t849, t859): Renamed "impromptu" → "autonomous" and the `manual_verification_auto_mode` profile key to clearer names across skills and docs.

### Documentation

- **Multi-project & cross-repo workflow docs** (t826_3, t832_12): New website pages covering the multi-project registry workflow and cross-project dependencies/planning.
- **Manual-verification & shortcuts docs** (t846, t848_6): Documented autonomous manual-verification mode and the customizable-shortcuts layer.
- **Codex limitations & model-default refs** (t862, t854): Refreshed Codex limitations docs and updated stale model-default references.
- **Memory-to-aidocs audit** (t869): Promoted durable authoring conventions from Claude memories into `aidocs/`.

### Tests

- **AGENTS.md idempotency** (t875): Added tests for `AGENTS.md` creation and marker idempotency.

### Maintenance

- **Codex profile/prompt cleanups** (t860, t866, t870): Removed redundant default-profile prompt-suppression keys, relaxed forced Codex plan mode for analysis skills, and deleted orphaned Codex interactive prerequisites.

### Removals

- **Remove Gemini CLI Support** (t812): Removed `geminicli` from the framework: agent identity layer, skill rendering and templating, setup/install/release pipeline, and all current-state documentation. Google is sunsetting Gemini CLI in favor of Antigravity CLI (agy); see t813 and t814 for the agy migration path. Existing CHANGELOG / blog references to Gemini CLI are preserved as historical record. `aidocs/adding_a_new_codeagent.md` was expanded into a reusable add-an-agent checklist along the way.

## v0.21.1

### Bug Fixes

- **Fix Brainstorm Retry Apply Drained Set** (t841): The `ctrl+shift+x/y/d` retry-apply bindings in brainstorm now rescan the worktree for completed explorer/synthesizer/patcher/detailer agents instead of consuming a one-shot in-memory set, so retries no longer silently no-op after the original apply ran. Surfaces a "No completed agents to retry" notify when the worktree is empty.
- **Fix v0.21.0 Blog YAML and Release Post Quoting** (t844): Repaired the v0.21.0 blog frontmatter (unescaped inner quotes broke the YAML parse) and hardened `website/new_release_post.sh` to escape title/description fields plus run a Python YAML smoke check after generation, preventing future release posts from shipping broken frontmatter.

### Enhancements

- **Improve Dialog for Next in Monitor** (t840): The monitor TUI's next-task dialog now offers a "Choose sibling" picker listing every ready sibling of the current task with blocked-by-sibling annotations, so you can pivot mid-family without backing out to the board.
- **Textual 8.2.7 Floor**: Bumped the minimum `textual` version to 8.2.7 across `ait setup` and the applink reference docs to pick up upstream text-selection improvements in TUI screens.

## v0.21.0

### Features

- **Brainstorm Apply Explorer Output** (t739): Brainstorm now auto-applies explorer agent outputs into DAG nodes when they complete, with a `ctrl+shift+x` retry binding and an `apply-explorer` CLI fallback for failure recovery.
- **Brainstorm Apply Synthesizer Output** (t740): Brainstorm auto-applies synthesizer agent outputs to create hybrid nodes linked to multiple parents, with a `ctrl+shift+y` retry binding and an `apply-synthesizer` CLI fallback.
- **Brainstorm Apply Detailer Output** (t741): Brainstorm auto-applies detailer agent outputs, writing the detailed plan into the node and updating its `plan_file` reference, with a `ctrl+shift+d` retry binding.
- **Operation Detail Screen** (t749_5): Added an `OperationDetailScreen` modal to the brainstorm TUI showing an operation Overview plus per-agent Input / Output / log tail tabs.
- **Aitask Skill Render Subcommand** (t777_2): Added the renderer that produces per-profile skill variants from `.md.j2` templates, with skip-if-fresh caching and cross-skill include resolution.
- **Stub Skill Design and Gitignore** (t777_3): Established the canonical "stub + per-profile render" model so each agent's skill surface dispatches to a profile-specific rendered variant, with a `*-/` gitignore convention for the generated dirs.
- **Aitask Skill Verify and Precommit** (t777_4): Added `aitask_skill_verify.sh` to validate that `.md.j2` templates render cleanly across all profiles and agents and that per-agent stubs carry the canonical dispatch markers.
- **Aitask Skillrun Wrapper Dispatcher** (t777_5): Added `ait skillrun` for launching any code agent with a profile-aware aitask skill, including `--profile-override` for ad-hoc YAML merges and `--dry-run` previews.
- **Per Run Profile Edit in AgentCommandScreen** (t777_17): The launch dialog now has an `(E)dit` button to tweak the active execution profile for either a one-shot run or persistent save, propagated through to the rendered prompt.
- **Profile Modification Invalidation** (t777_20): Saving a profile from the settings or launch TUIs now eagerly re-renders all affected per-profile skill variants so running agents see the new values on next invocation.
- **Extend Renderer for Uniform Recursive Rendering** (t777_22): The skill renderer now walks the full reference closure of a template, rewriting cross-skill `.md` references per agent root and tracking staleness across the entire dependency graph.
- **Support Open in Editor in Codebrowser** (t781): Added an `E` keybinding to the codebrowser TUI that suspends to `$EDITOR` on the currently-viewed file, then refreshes annotations on return.
- **Clickable Nodes in DAG** (t793): Brainstorm Graph-tab DAG nodes are now click-focusable, mirroring arrow-key focus behavior; actions still require keyboard confirmation.
- **Detailed Operation Description in Wizard** (t796): The brainstorm Actions wizard now shows the operation label plus a brief description on every step beyond Step 1, with `?` reachable from any wizard step.
- **Allow Archived Tasks in Task Dependencies in Create** (t798): `ait create` now offers a fzf-based picker for adding archived task references inline into a task description.
- **Context Aware Operations in Brainstorm** (t819): Added an `A` keybinding on the brainstorm Graph/Dashboard tabs that pops a picker for Explore / Detail / Patch on the focused node and pre-seeds the Actions wizard with the choice.
- **Applink TUI QR** (t822_2): Added the `ait applink` TUI which generates a QR code carrying a LAN pairing URI for the mobile companion app, including hostname and TLS-fingerprint fields.
- **Applink QR Add Hostname Field** (t822_5): The applink QR pairing URL now includes an optional `name=` field carrying the local hostname for friendly device identification on the mobile side.
- **Registry Resolver Projects Cmd and Create Flag** (t826_1): Added the cross-repo project registry at `~/.config/aitasks/projects.yaml` plus the `ait projects` command (list/add/resolve/exec) and `ait create --project <name>` flag for cross-repo task creation.
- **TUI Switcher Show Inactive Projects** (t826_2): The TUI switcher's Session row now surfaces registered-but-inactive projects; selecting one transparently spawns a tmux session for it on demand.
- **Ait Projects Remove Update Verbs** (t826_7): Added `ait projects remove` (with `--force`) and `ait projects update` verbs to manage entries in the cross-repo registry.
- **Ait Projects Prune Verb** (t826_8): Added `ait projects prune` to bulk-remove stale registry entries whose marker file is gone, with `--dry-run` and `--yes` modes.
- **Ait Projects Doctor Verb** (t826_9): Added `ait projects doctor` for interactive triage of stale registry entries with options to prune, repoint, or clone the missing project back.
- **Switcher Stale Inline Render and Race** (t826_10): The TUI switcher dims stale registry entries with a `(stale)` suffix and pops an inline Prune / Repoint modal when one is selected, including the race-condition path when an entry goes stale mid-session.

### Bug Fixes

- **Template Completeness and Resolver Key** (t777_26): Dropped the runtime profile-resolution fallback in templated skills and fixed the resolver-key mismatch between stubs and bodies so per-profile dispatch lands on the correct variant.
- **Graph Tab Breaks Tab Navigation** (t788): Pressing Up on the brainstorm Graph tab's top layer now escalates focus back to the tab row instead of trapping the user inside the DAG view.
- **Missing Shortcuts from TUI Switcher Footer** (t789): The TUI switcher footer is now pinned to the bottom of the dialog and stays visible regardless of list size, so keyboard shortcuts remain discoverable.
- **Status Update Error in Explorer Agent** (t791): Crew agents can now use `-m` as a short alias for `--message` on the heartbeat command, and the generated instructions show the message syntax explicitly.
- **Brainstorm Explore Progress** (t792): Brainstorm now force-canonicalizes each agent's `created_by_group` on apply, defends graph-tab consumers against historical drift, and shows a group-level aggregate progress bar in the Status tab.
- **Brainstorm Explorer Input Missing Node ID** (t795): Brainstorm now assigns the node ID to each explorer/synthesizer/patcher agent at registration time, so parallel siblings cannot collide on the same generated node.
- **Disallow Patch for Node Without Plan** (t797): The brainstorm UI now shows a `has plan` / `no plan` indicator on each node and disables the patch operation for nodes without a plan, preventing silent failures.
- **Aitask Explore With Codex** (t801): `ait setup` now installs `pexpect` so the `aitask explore` workflow launches Codex without import errors on fresh installs.
- **Add Codex Rules Allowlist Support** (t802): Added runtime and seed Codex allow-rules so the `codex` agent can be launched through aitasks without hand-editing rules files.
- **Keybinding in Wizard for Node Selection** (t806): The brainstorm Hybridize / Compare wizards now offer a fuzzy filter plus Tab group cycling and arrow-key checkbox navigation, with checked rows always visible.
- **Synthetize or Hybridize** (t807): Renamed the brainstorm DAG merge operation from `hybridize` to `synthesize` across code, tests, and docs, with a backward-compat alias so in-flight sessions still render correctly.
- **Fix Patcher CLI Next Node ID Assertion** (t810): Fixed a brainstorm patcher CLI test that wrongly asserted `next_node_id` would advance on apply — the apply path is correct, the assertion was off-by-one.
- **Fix Aitask Update Multiline YAML List Parsing** (t813): YAML frontmatter parsers now correctly join multi-line flow-list values (e.g. wrapped `folded_tasks`, `verifies`) so `ait update`, archive, and crew tools no longer truncate them.
- **TUI Switch Multiproject Hide Brainstorms** (t814): The TUI switcher's brainstorm session discovery is now scoped to the selected project's `.aitask-crews/`, so multi-project switches don't surface cross-project brainstorms.
- **Dedup Read YAML Field Definition** (t815): Consolidated two competing `read_yaml_field` definitions into a single shared `yaml_utils.sh` lib, eliminating a silent function-collision risk at archive time.
- **Fix Skill Dep Walker SKILL.md Collision** (t817): The skill dep-walker now skips self-referencing `SKILL.md` prose mentions and raises a loud collision error if two distinct sources ever map to the same target path.
- **Brainstorm Ops Fail to Write Output** (t820): Crew `_instructions.md` now tells the agent to read the pre-existing `<agent>_output.md` placeholder before writing, preventing accidental overwrites that produced empty operation results.
- **Detailer Final Output Parsing Seems Not Work** (t821): Brainstorm's auto-apply scan now tracks in-flight agents (not just Completed ones) and prunes terminally-failed ones from polling, so detailer/patcher output is reliably picked up.
- **Fix TUI Switcher Desync Line Stale Across Sessions** (t823): The desync helper now resolves the repo root from cwd rather than the script's install location, so the switcher's desync line reflects the active project in multi-project setups.
- **Fix Test Desync State Copy Changelog Missing YAML Utils** (t824): Added the missing `yaml_utils.sh` to the changelog-test scaffold's file list so the test no longer crashes on missing-source errors.
- **Idle State Not Detected** (t825): The monitor TUI now distinguishes "agent awaiting user input" from "idle" via per-agent prompt regex patterns, surfaces a separate `awaiting` count, and prefers awaiting panes when auto-switching.
- **Fix Test Codeagent Scaffold Missing Agent String** (t827): Added `agent_string.sh` to the codeagent test scaffold so the test suite no longer fails on a missing source library.
- **Obsolete AgentCommand Dialog in Monitor** (t830): The per-run profile edit now propagates through to launch dialogs in monitor, codebrowser, and history-screen TUIs, not just the board.
- **Add Back Support for PyPy for Ait Board** (t831): Restored the optional PyPy fast path scoped to `ait board` only (the four other TUIs stay on CPython), with `AIT_PYTHON=` documented as the ad-hoc override for A/B testing.
- **Fix Tmux Monitor Relative Import** (t833): Aligned a stray `tmux_monitor` test with the canonical `monitor.tmux_monitor` import path used by all peer tests, fixing three test errors.
- **Fix Failed Verification t787 Item3** (t837): The `ctrl+shift+x` retry binding in brainstorm now rescans the worktree for completed explorer agents instead of consuming an in-memory set, with a clear notify when no candidates exist.

### Enhancements

- **2D Arrow Navigation** (t748_1): The brainstorm Graph tab DAG now navigates with all four arrow keys (prev/next layer plus prev/next column with nearest-center snap), replacing the prior `j`/`k`-only flow.
- **Inline Detail Pane** (t748_2): The brainstorm Graph tab now has a right-side inline detail pane that updates as you navigate the DAG, plus Tab/Shift+Tab to toggle focus between the DAG and the detail.
- **View Proposal Plan Keys** (t748_3): Added `p` and `l` bindings on the brainstorm Graph tab to view the focused node's proposal or plan in the section viewer.
- **Compare With Picker** (t748_4): The brainstorm Graph tab now has an `x` binding to pick a compare-with anchor (highlighted in Dracula orange), `enter` to confirm, and `escape` to cancel, opening the Compare tab with the diff matrix.
- **O Keybinding Open Screen** (t749_6): Added the `o` binding on brainstorm DAG and NodeRow widgets to open the `OperationDetailScreen` for the focused node's generating group.
- **Minijinja Comments** (t786): Wrapped Jinja conditionals in templated skills with a documented same-line comment ruler convention, making profile-aware blocks easier to scan without disturbing rendered output.
- **Brainstorm Op Modal Loading Indicator** (t794): The brainstorm `OperationDetailScreen` now shows a loading indicator while it gathers content, eliminating the previous blank-modal pause when opening.
- **Defer Explore Sync to Step 2b** (t800): The `aitask-explore` skill defers its remote sync to Step 2b so the first user prompt fires faster, with sync still happening before any task creation.
- **Extend Profile Rendering with Agent Suffix** (t834): Rendered skill dirs in shared roots (currently codex) now carry an extra `-<agent>-` suffix so multiple agents sharing one root cannot collide on the same target path.
- **Auto Select Session in TUI Switcher** (t836): Opening the TUI switcher from a focused agent pane in monitor/minimonitor now pre-selects that pane's session instead of always starting on the attached session.
- **Codebrowser Show Tasks Without Code Commits** (t838): The codebrowser history now surfaces archived tasks that have no `(tNN)` code commits, anchored on their archival commit or file mtime, with a dim `[no-code]` marker.

### Improvements

- **Test Scaffold Helper for Fake Aitask Repo** (t734): Consolidated the per-test "copy these libs into a fake aitask repo" boilerplate into a shared `setup_fake_aitask_repo()` helper, reducing per-test duplication across 43 tests.
- **Convert Aitask Pick Template and Stubs** (t777_6): Piloted converting `aitask-pick` to the stub + `.md.j2` template model, producing the rename + golden-file playbook reused by sibling skill conversions.
- **Convert Task Workflow Shared Procs** (t777_7): Staged a templated copy of the shared `task-workflow` procedure files with Jinja-wrapped profile checks, in a parallel `task-workflown/` dir to avoid disturbing live skill execution.
- **Convert Aitask Explore** (t777_8): Converted `aitask-explore` to the templated stub + per-profile `.md.j2` model with the canonical `explore_auto_continue` profile wrap.
- **Convert Aitask Review** (t777_9): Converted `aitask-review` to the templated stub + per-profile `.md.j2` model, wrapping `review_default_modes` and `review_auto_continue` profile checks.
- **Convert Aitask Fold** (t777_10): Converted `aitask-fold` to the templated stub + per-profile `.md.j2` model with its `explore_auto_continue` profile wrap.
- **Convert Aitask QA** (t777_11): Converted `aitask-qa` to the templated stub model (including its own procedure-file closure) with wraps for `qa_tier`, `qa_mode`, `qa_run_tests`, and `skip_task_confirmation`.
- **Convert Aitask PR Import** (t777_12): Converted `aitask-pr-import` to the templated stub + per-profile `.md.j2` model with its `explore_auto_continue` wrap.
- **Convert Aitask Revert** (t777_13): Converted `aitask-revert` to the templated stub + per-profile `.md.j2` model, preserving its `user-file-select` closure references.
- **Convert Aitask Pickrem** (t777_14): Converted the remote/headless `aitask-pickrem` skill to a templated model with pre-committed remote-profile renders so headless agents pick up the right variant without a runtime render step.
- **Convert Aitask Pickweb** (t777_15): Converted `aitask-pickweb` to the templated model with pre-committed remote-profile renders and fixed the OpenCode skill-registry leftover that misrouted pickweb to the wrong agent root.
- **Extract Profile Editor Widget** (t777_16): Extracted the profile-editor widgets, schema, and `ProfileEditScreen` modal from `settings_app.py` into a shared `lib/profile_editor.py` so other TUIs can mount the same modal.
- **Refactor Stubs Direct Helper Paths** (t777_25): Removed the `ait skill` subcommands; profile-aware skill stubs now invoke the helper scripts (`aitask_skill_render.sh`, `aitask_skill_verify.sh`) directly.
- **Dedup Template Branches Common Proc and Macros** (t777_28): Deduplicated the Continue / Save-for-later decision-point block across 4 skill templates via a shared Jinja macro, plus inlined the parent/child confirmation prompt as a macro inside `aitask-pick`.
- **Fix OpenCode Skill Legacy Pointers** (t777_29): Rewrote 8 OpenCode `.opencode/skills/<skill>/SKILL.md` files as proper dispatch stubs so OpenCode skill auto-discovery routes through the correct agent root for templated skills.
- **Retire PyPy Fast Path Consolidate on CPython** (t785): Removed the PyPy fast path from the framework (launchers, resolver, installer, env vars, tests, docs) after empirical evidence showed PyPy was slower than CPython for most TUI workloads. (Note: t831 later restored a board-only PyPy path.)
- **Gate Agent Specific Blocks in Skills Via Jinja** (t803): Converted `aitask-wrap` to the templated stub model, gating its "Recent Claude Plans" check on `{% if agent == "claude" %}` so other agents see a cleaner skill body.
- **Brainstorm Reconcile Patcher Into Apply Node Output** (t808): Reconciled the brainstorm patcher apply path into the shared `_apply_node_output` core with a parser-strategy hook, so explorer/synthesizer/patcher all share one error-handling and validation site.
- **Prune Redundant Skill Render Goldens** (t809): Pruned 51 byte-identical agent-variant goldens from the skill-render test suite and added byte-equality cross-checks, so divergence is caught loudly rather than carried as redundant fixtures.
- **Align Detailer Planning Plan Contract** (t818): Added a shared `skill_templates/` fragments dir bridging minijinja-rendered skill templates and bash-resolved brainstorm templates, exercised by both pipelines.
- **Status Aware Read Registry Index** (t826_6): The project-registry reader now classifies each entry as OK or STALE up front, surfacing stale registry rows to the TUI switcher and CLI doctor flows.

### Documentation

- **Docs Update CLAUDEmd and Website** (t777_18): Added a "Skill templating and per-profile dispatch" section to CLAUDE.md plus a new `concepts/skill-templating` website page covering the stub + render flow, per-agent surfaces, and Jinja patterns.
- **Audit Claude Memory Promote to Claude MD** (t779): Promoted 19 durable rules from per-user Claude memory into CLAUDE.md, organized into Skill / Shell / TUI / Planning / Testing / Code Conventions plus a Reusable Helpers section.
- **Task Workflow AskUserQuestion Non Optional** (t782): Added explicit `⚠️ NON-SKIPPABLE` banners at the Step 8b/8c/9/9b workflow gates documenting which (and only which) profile keys may legitimately opt out.
- **Document Golden Regen on Template Edit** (t805): Added a "regenerate goldens after any `.md.j2` or closure edit" rule to the skill-authoring docs and fixed 12 stale goldens that the audit surfaced.
- **Applink Protocol Design** (t822_1): Added `aidocs/applink/` design docs covering the WebSocket protocol, message envelope, pairing flow, connection state machine, permission profiles, and verb gating table for the mobile companion.

### Performance

- **Verify PyPy for Monitor Minimonitor** (t718_5): Benchmarked PyPy vs CPython for the monitor/minimonitor hot path; PyPy was slower at every realistic pane count so both TUIs stay on CPython.
- **Verify PyPy for Board and Codebrowser** (t718_6): Benchmarked PyPy vs CPython for board and codebrowser; kept board on PyPy (13.6% faster) and reverted codebrowser to CPython (PyPy was 16.6% slower for its render-heavy hot path).
- **Compact CLAUDE MD** (t783): Compacted CLAUDE.md from 397 lines to 286 (-76% bytes) by extracting six specialist topics into `aidocs/` files referenced via "read when…" pointers, reducing always-loaded context size.

### Maintenance

- **Minijinja Dep Renderer Paths Resolver** (t777_1): Added the foundation for profile-aware skill rendering: `minijinja` dependency, the `lib/skill_template.py` renderer, agent-skill path helpers, and the profile resolver helper.
- **Swap Task Workflown to Task Workflow** (t777_23): Promoted the staged `task-workflown/` template skill back to the live `task-workflow/` skill name, completing the conversion started in t777_7.

### Tests

- **Recover Runtime Skills and Parity Tests** (t777_27): Added a parity test suite that renders the converted skills against frozen pre-rewrite fixtures and asserts each profile produces the expected per-profile user-visible text, guarding against silent rewrite drift.
- **Fix Test OpenCode Setup Glob Mismatch** (t828): Pinned the OpenCode setup test's install set to the `git ls-files` tracked skills so it no longer fails when locally-rendered profile-variant dirs are present.

## v0.20.3

### Improvements

- **Regroup installation pages and unify Linux** (t766): Consolidated the separate Arch / Debian / Fedora install pages into a single Linux page with per-distro sections, and reorganized the Installation index into clear "Operating systems" and "Setup topics" groups for easier navigation.

### Documentation

- **About page redesign** (t763): Refreshed the About page with a slim header, updated project stats (37 releases, 26 skills, 80+ CLI scripts), and centered author and license blocks for a cleaner look.
- **Only main TUIs on the home page** (t764): Trimmed the home page tour from five tiles to three (Board, Code Browser, Monitor) so the spotlight stays on the most-used TUIs.
- **Render overview "See also" refs as links** (t765): The cross-references on the Overview page now render as clickable links instead of bare shortcodes.
- **Getting Started: simpler install pointer** (t767): Replaced the inline per-platform install command table with a single pointer to the Installation guide so the page stays focused on first-run steps.
- **Codebrowser task-creation mention on TUIs page** (t768): The TUIs index now highlights that the Code Browser can create tasks tied to specific line ranges (press `n`), with optional auto-merge of existing tasks referencing the same file.
- **Updated maturity labels across TUI and skill docs** (t769): Added or refreshed the maturity tag on 37 doc pages and introduced a new `stable` maturity value, so the sidebar maturity cloud accurately reflects each TUI and skill.
- **Full mouse support documented across TUI docs** (t771): Every TUI doc page (and the home page tour) now calls out full mouse support — click to select, scroll to navigate — as an alternative to keyboard.
- **Installation subpage for updating model lists** (t772): New "Updating Model Lists" page under Installation explains how to refresh the supported-models list for OpenCode and friends, and how to register a single known model.
- **Lead with curl install; point upgrades to `ait upgrade`** (t773): Install pages now lead with the curl one-liner and present native packages as an alternative; per-platform "Upgrade" sections point to `ait upgrade latest` instead of suggesting (misleading) package-manager upgrades.

### Maintenance

- **Bump deprecated Node 20 actions** (t758): Updated `actions/checkout` to v6 and `softprops/action-gh-release` to v3 in release workflows to drop the deprecated Node 20 runtime.
- **Refresh OpenCode supported-models list** (t770): Refreshed `models_opencode.json` (and the seed copy) with the current set of active models — 50 active plus 11 retained as unavailable for score history — so new projects ship with an up-to-date model list.

## v0.20.2

### Bug Fixes

- **Code browser History screen crash** (t761): Fixed a crash when opening the History screen from a cold start; the screen now properly waits for its panes to mount before populating them.
- **Release packaging tests on Rocky Linux 9** (t759): Fixed the `test-rpm` CI job, which was failing on Rocky Linux 9 due to a `curl` / `curl-minimal` package conflict.

### Documentation

- **Per-platform install instructions** (t623_6): The README and website now document native install methods for each OS — Homebrew on macOS, AUR on Arch, `.deb` for Debian/Ubuntu, `.rpm` for Fedora/Rocky/Alma — alongside the curl fallback. Each platform has its own install page, and a new packaging-status reference doc tracks limitations and roadmap.
- **Redesigned home page** (t760): The website home page now opens with a split hero (text and screenshot side-by-side) and a "Take the tour" mosaic of TUI screenshots (Board, Code Browser, Monitor, Settings, Stats). Several feature sections gained inline screenshots.
- **Linked home page feature cards** (t762): The three top feature cards on the home page are now clickable, linking to the tour mosaic, agent memory docs, and the git workflows section.

## v0.20.1

### Bug Fixes

- **Release packaging workflow restored** (t757): The .deb and .rpm build jobs now invoke `nfpm` directly via its official Docker image, replacing the deleted `goreleaser/nfpm-action` GitHub Action so release packaging runs again.

## v0.20.0

### Features

- **Homebrew tap with CI auto-bump** (t623_2): A Homebrew formula template and reusable `release-packaging.yml` workflow auto-bump the tap on every tag, so macOS users can `brew tap beyondeye/aitasks && brew install aitasks`.
- **Arch AUR package with CI auto-bump** (t623_3): A PKGBUILD template and AUR publishing job auto-bump the AUR package on every tag, so Arch users can install via `yay -S aitasks` once the maintainer secrets are configured.
- **Debian/Ubuntu .deb packaging** (t623_4): `.deb` packages are now built and tested across Ubuntu 22.04/24.04 and Debian 12 in CI, attached to each release for `apt install ./aitasks_*.deb`.
- **Fedora/RHEL .rpm packaging** (t623_5): `.rpm` packages are now built and tested across Fedora 41/42 and Rocky Linux 9 in CI, attached to each release. Rocky/RHEL/AlmaLinux users need EPEL enabled first.
- **Syncer TUI** (t713_1, t713_2, t713_3, t713_5): A new `ait syncer` TUI surfaces ahead/behind state for `main` and `aitask-data` with one-key sync, pull, and push actions. Failures open an in-TUI escape hatch to dispatch a code agent for resolution.
- **Syncer integrated into switcher and monitors** (t713_4): The TUI switcher gains a `y` shortcut for the syncer and shows a desync line; monitor and minimonitor session bars surface a compact desync indicator. Optional `tmux.syncer.autostart` auto-launches it via `ait ide`.
- **Improved agent chooser dialog** (t716): The agent/model picker now cycles between Top, All, and per-agent modes via Shift+Left/Right, with a "use previous agent" shortcut that only remembers non-default picks.
- **Live usage statistics** (t717_2): Each task completion now records a usage entry independently of satisfaction feedback, building per-skill, per-agent run counts that survive month rollovers via a new `prev_month` bucket.
- **Recent-window modes in agent picker** (t717_3): The agent/model picker now ranks Top by a rolling recent window (this month + last month) and adds a new "Top by usage" mode, so old high-score incumbents stop dominating.
- **Stats TUI usage pane and time-window cycling** (t717_4): A new "Usage rankings" pane joins the Agents preset, and `[`/`]` cycle between recent / all-time / month / prev_month / week windows on both rankings panes.
- **Brainstorm patcher output applies automatically** (t743): When a patcher agent finishes, brainstorm now auto-creates the new node and shows an impact banner. A CLI fallback (`ait brainstorm apply-patcher`) handles cases where auto-apply fails.
- **Persisted brainstorm operation history** (t749_1, t749_2): Every brainstorm design op is now recorded in `br_groups.yaml` with agents, nodes created, and timestamps, with an `OpDataRef` reader for inputs/outputs/logs.
- **Module-decomposition design for brainstorm** (t754): A design doc lays out new `decompose`, `sync`, and `merge` operations for splitting umbrella plans into module subgraphs, syncing implementation status back, and re-merging — implementation in follow-up phases.
- **Brainstorm dashboard redesign** (t721): The dashboard detail pane now groups dimensions by category with proposal-section badges and Tab/Shift+Tab navigation between panes; node detail gains a `home`/`m` shortcut to jump to the inline minimap.
- **Crash recovery in `ait pick`** (t723): When a task lock is held by a dead process on the same host, `ait pick` now detects the crash via PID liveness, surveys in-progress work, and offers a guided reclaim or decline.
- **Syncer footer scopes bindings to selected row** (t736): The syncer footer now only shows `s` for `aitask-data` rows and `u`/`p` for `main` rows, with a loading indicator on long operations.
- **Brainstorm patch wizard step 3 instructions** (t737): The patch-request step now shows an instructional label and disables Next until the user types a request.
- **Context-aware brainstorm footer + tab key shortcuts** (t745_1, t745_2, t745_4): Tab keys (`d`/`g`/`c`/`a`/`s`) are embedded in tab labels rather than the footer; tab-scoped actions (`r` regenerate compare, `D` open diff) only show in the relevant tab. Compare select modal gains a `c` confirm shortcut and disables the button until 2–4 nodes are picked. The Compare tab's "Diff" action now opens the diffviewer screen in-app instead of a backgrounded subprocess.
- **Compact compare matrix with inline word-diff** (t745_3): 2-node compare rows now collapse equal values to `← same` and render differing values as inline word-diffs, making diffs much easier to scan.
- **Operation badges in brainstorm DAG** (t749_3): Each DAG node box now shows a colored op badge (e.g. `INITIALIZER`, `EXPLORER`, `PATCHER`) so you can see at a glance how each node was generated.
- **"Generated by" block in brainstorm dashboard** (t749_4): The dashboard detail pane now shows the operation, agents, and timestamp that produced each node, with a hint to drill into operation details.
- **Brainstorm node-detail dialog: full-screen view, export, navigation** (t753): The node-detail dialog now surfaces `v` (full-screen view) and `e` (export) shortcuts in the footer, with a sub-modal for exporting Proposal/Plan to user-chosen directories. Tab focuses the inline minimap.

### Bug Fixes

- **Codex auto-launches in plan mode** (t714): Codex-spawned skill agents (pick, explain, qa, explore) now start in `/plan` mode automatically; `raw` and `batch-review` continue to bypass it.
- **Detect idle Codex CLI agents in monitor** (t715): Monitor and minimonitor now strip ANSI escapes for idle comparison, so Codex agents are no longer reported as running while idle. A `d` shortcut cycles per-pane comparison mode and an `≈`/`=` glyph shows the active mode.
- **Test setups missing `lib/aitask_path.sh` + `lib/python_resolve.sh`** (t724, t732_5): Restored these libs to four test fixtures so verification, manual-verification, brainstorm-CLI, explain-context, migrate-archives and task-push tests run green.
- **Keep selected agent visible in monitor** (t726): When the preview pane is focused, the previously-selected pane card now stays highlighted, so you don't lose track of which agent you were inspecting.
- **`ait setup --with-pypy` works on Linux** (t727, t728, t731): Fixed the uv binary path discovery, made the `pypy*` candidate list honor `AIT_PYPY_PREFERRED`, and validated `sys.implementation.name == 'pypy'` on every PATH candidate so a misnamed CPython on PATH can't be falsely accepted.
- **Agent command screen "blank" pick crash** (t730): The agent/model dialog no longer crashes on empty-selection ticks under newer Textual versions.
- **Cluster A: Textual TUI test API drift** (t732_1): Fixed multi-session minimonitor and TUI switcher tests against current Textual; the switcher's desync label is now resilient to query-before-mount.
- **Cluster B: Python resolver test wrapper** (t732_2): The `python_resolve` test now resolves through `sys.executable`, surviving `HOME` overrides that broke the framework Python wrapper indirection.
- **Cluster C: branch-mode and upgrade test scaffolds** (t732_3): Test scaffolds now copy `lib/python_resolve.sh` and include `packaging/` in synthetic upgrade tarballs, restoring 30/30 init-data, 16/16 branch-mode-upgrade, and 17/17 t167-integration tests.
- **Cluster D: codex model registry drift + gemini venv path** (t732_4): The codex model registry refresh dropped 3 deprecated entries and added 2 new ones, with the test now sourced from `models_codex.json` and gating on calibration semantics; the gemini setup test strips `~/.aitask/bin` from PATH under HOME overrides.
- **Cluster F: codemap help text** (t732_6): The `aitask_codemap.sh` help test now matches the new "framework Python resolved by lib/python_resolve.sh" wording.
- **Monitor reconnect on tmux control channel failure** (t733): The monitor now detects tmux control-channel failures, falls back to subprocess, and reconnects with bounded backoff. A control-state badge surfaces the current state in the session bar.
- **Multi-session minimonitor scaffold** (t735): Test scaffolds now initialize `_refresh_timer` and `_monitor.control_state` so post-t733 tear-down and bar-rendering paths run.
- **Monitor finds task descriptions for archived tasks** (t738): Monitor and minimonitor now fall back to `aitasks/archived/` and `aiplans/archived/` when looking up a task's description, so completed-task panes no longer show empty info.
- **Up/down arrows navigate brainstorm Compare modal** (t746): The compare-node-select modal now responds to arrow keys for checkbox navigation.
- **Up arrow on brainstorm Compare tab** (t747): Up-arrow now navigates table rows on the Compare tab instead of jumping straight to the tab bar.
- **Board view-mode filters apply** (t751): Pressing `i` (Implementing), `g` (Git), or `a` (All) on the board now actually filters cards instead of leaving the previous view.
- **Brainstorm op-help shortcut** (t752): A `?` key on the Actions wizard step 1 now opens an op-specific help modal explaining what each operation does and what input it needs.
- **Stats TUI no longer crashes on PyPy** (t755): The stats TUI now stays on CPython because its `plotext` dependency only ships in the CPython venv. PyPy fast-path users no longer hit an import error.

### Improvements

- **Extracted shared sync action runner** (t713_8): Sync logic shared between the board and syncer TUIs now lives in `lib/sync_action_runner.py`, eliminating duplicated conflict-screen and status-handling code.
- **`prev_month` bucket in verifiedstats** (t717_1): Verified stats now retain last-month data when rolling into a new month, so recent-window views (added in t717_3/t717_4) have data immediately rather than waiting a month.
- **Deduped verify-path model self-detection** (t717_6): The pick-verify and agent-attribution flows now share a single Model Self-Detection call via `detected_agent_string`, eliminating a redundant detection round-trip.
- **User-action tmux calls routed through control client** (t722): Sync user actions (kill, send-keys, switch-pane, capture-pane) now go through the persistent `tmux -C` client instead of forking subprocesses, eliminating fork overhead on the hot path.

### Documentation

- **Syncer TUI documentation** (t713_6): A full website page covers the syncer TUI's actions, failure handling, switcher integration, autostart, and configuration, with cross-links from monitor/minimonitor/sync-command pages.
- **PyPy runtime documentation** (t718_3): A new `installation/pypy.md` page documents the opt-in PyPy fast-path runtime, the `AIT_USE_PYPY` precedence table, the 6 fast-path TUIs, and which TUIs stay on CPython.
- **Crash recovery workflow page** (t725): A new workflow page explains the same-host-crash, multi-PC, and lock-anomaly cases, with the in-progress work survey and the reclaim/decline prompt walked end-to-end.

### Performance

- **Opt-in PyPy runtime infrastructure** (t718_1): `ait setup --with-pypy` now installs PyPy 3.11 (via Homebrew on macOS, uv on Linux) and creates a parallel venv for fast-path TUIs.
- **Long-running TUIs use PyPy when installed** (t718_2): The board, codebrowser, settings, stats, brainstorm, and syncer TUIs now auto-route through PyPy when `ait setup --with-pypy` has been run, dramatically reducing startup and refresh latency.
- **Persistent tmux control client** (t719_1): A new `TmuxControlClient` opens a single `tmux -C` session and multiplexes commands, returning replies via async futures — the foundation for fork-free monitor refresh.
- **Monitor refresh routed through control client** (t719_2): Hot-path monitor refresh now uses the persistent control client, achieving a ~10× speedup and 100% fork elimination on a 5-pane benchmark.

### Tests

- **Pre-flight guard on destructive tmux tests** (t750): Eight tests that destructively manipulate tmux now refuse to run inside a tmux session or alongside live aitasks tmux servers, preventing client crashes during local test runs.

### Maintenance

- **Packaging strategy and shim extraction** (t623_1): The `ait` global shim is now a standalone file at `packaging/shim/ait`, uploaded as a release asset and consumed by every PM (Homebrew/AUR/.deb/.rpm). A new `aidocs/packaging_strategy.md` is the single source of truth for downstream packaging children.

## v0.19.2

### Features

- **Warn user about remote changes after planning** (t708): Added a post-planning drift check that warns when `origin/main` has moved ahead before implementation starts. The warning is stronger when remote-only commits touch files referenced in the approved plan, helping users avoid stale-base work and late merge surprises.

### Bug Fixes

- **Fix aitask bin python symlink masks venv packages** (t706): Replaced framework Python symlinks with wrapper scripts so `ait board` and other Python tools consistently run inside the aitasks virtual environment. The update-check cache now also recovers cleanly from corrupt version data instead of printing shell arithmetic errors.
- **Fix test python resolve hardcoded bash path** (t707): Made the Python resolver test suite use the available `bash` on the host instead of assuming `/usr/bin/bash`, restoring portability on Apple Silicon macOS.
- **Fix setup starter tmux conf dev tree** (t709): `ait setup` now offers the starter tmux configuration from source-tree checkouts as well as installed framework trees, so developers running directly from a clone get the same mouse and truecolor setup prompt.
- **Fix changelog gather aborts on unresolvable task** (t712): The changelog gather command no longer aborts when a task archive is missing from local task data. It now falls back gracefully and warns when local task data appears behind `origin/aitask-data`.

### Documentation

- **macos installation subpage terminal compat** (t711): Added a macOS installation guide that explains terminal emulator compatibility for the tmux-based `ait ide` workflow. The installation and terminal setup docs now point macOS users toward truecolor-capable terminals and explain Apple Terminal limitations.

## v0.19.1

### Bug Fixes

- **Sync with origin before release and changelog** (t705): `create_new_release.sh` and the `/aitask-changelog` skill now sync with `origin/main` before pushing tags or gathering release data, so released versions and changelog entries no longer miss tasks merged on remote.

### Maintenance

- **macOS bash test suite portability audit** (t658): Two macOS-portability bugs fixed in the test suite — BSD `sed -i` calls in `test_archive_no_overbroad_add.sh` and a `mktemp` path-canonicalization mismatch in `test_multi_session_primitives.sh`. Both tests now pass on macOS, bringing parity with Linux for portability-related failures.

## v0.19.0

### Features

- **Agent progress bar in brainstorm** (t683): The brainstorm Status tab now shows a 10-character progress bar next to each running agent, so you can see how far along an agent is.
- **Cloning aitasks-enabled repos documented** (t685): The installation docs now explain that `./ait setup` is required after cloning a repo that already uses aitasks, with the symptoms you'll see if you skip it.
- **Counter scans real tasks on fresh clones** (t686): `ait setup` now consults the data branch before initializing the task-ID counter, so a fresh clone of an established project continues numbering from the next available ID instead of restarting at 1.
- **Auto-commit `.gitignore` after setup** (t687): `ait setup` now commits the `__pycache__/` rule it adds to `.gitignore` immediately, so your working tree stays clean after a fresh setup.
- **Starter `~/.tmux.conf` in setup** (t688_3): `ait setup` now offers to drop a sensible starter `~/.tmux.conf` (true-color, 50k history, focus events, sane escape-time) so first-time tmux users get a comfortable default.
- **aitask-audit-wrappers skill — Phase 1 (skill wrappers)** (t691_1): A new `aitask-audit-wrappers` skill audits and ports skill-wrapper files across the claude/gemini/codex/opencode trees, closing wrapper drift in one command.
- **aitask-audit-wrappers — Phase 2 (helper-script whitelists)** (t691_2): The audit now also covers helper-script whitelists across all five permission touchpoints, so adding a new helper script no longer means hand-editing five separate files.

### Bug Fixes

- **Whitelist bare `ait crew` form** (t674): Code-agent permission lists now allow both `./ait crew` and bare `ait crew`, so crew agents stop prompting for permission on routine heartbeat/status calls.
- **Capture real PID for tmux-launched agents** (t675): Brainstorm/crew agents launched into tmux now record the agent's actual PID, so the Status tab no longer shows "PID dead" for an agent that is in fact running.
- **Auto-fill `created_at` in brainstorm initializer** (t676): Brainstorm initializer/explorer/synthesizer outputs missing `created_at` no longer crash with a parse error — the field is auto-filled at apply time.
- **Fix PR contributor metadata test regression** (t682): Restore silent test coverage for pull-request / contributor metadata writes that was masked by a missing test fixture dependency.
- **Fix revert-analyze test regression** (t684): Same class of silent test-fixture drift, fixed by mirroring the full `.aitask-scripts/` tree into the test sandbox.
- **Fix `Select.set_options` crash on Textual 8** (t688_1): The brainstorm agent-command screen no longer crashes when opening the tmux session/window selector on Textual ≥8.0.
- **Fix brainstorm minimap crash and section-jump overshoot** (t690): Clicking or tabbing the minimap inside the node-detail modal no longer crashes, and the section jump now lands on the correct row.
- **Warn when reclaiming a self-locked task across PCs** (t692): `ait pick` now prompts when you try to pick a task already locked by you on a different machine, rather than silently re-claiming it.
- **Copy `archive_scan.sh` into three test fixtures** (t693): Restore silent test coverage for data-branch migration, issue-import contributor, and parallel-child-create flows.
- **Fix `.gitignore` trailing slashes vs symlinks** (t699): `ait setup` now writes bare `aitasks` / `aiplans` entries so the data-branch symlinks are actually ignored and don't show as untracked after setup. Existing installs are auto-migrated.

### Improvements

- **Centralized Python resolver helper** (t695_1): A new `lib/python_resolve.sh` consolidates how scripts find a usable Python interpreter (cached lookup + version enforcement), eliminating ad-hoc probe logic.
- **Upgrade venv Python to ≥3.11 with auto-install** (t695_2): `ait setup` now auto-installs a modern Python (Homebrew on macOS, uv-managed on Linux) when system Python is too old, instead of failing with a manual-install message.
- **`~/.aitask/bin` symlink with scoped PATH** (t695_3): A sourced lib prepends `~/.aitask/bin` only inside aitasks subprocesses — no more global shell-rc edits, and aitasks Python tools resolve to the framework venv automatically.
- **Migrate Python callers to the resolver helper** (t695_4): 25 caller scripts now route through `require_ait_python` / `require_python` for unified version enforcement; ~70 lines of dead version-check code removed.
- **Robust upstream-defect reporting** (t698): The task workflow now requires all related defects in the canonical "Upstream defects identified" bullet, with a sanity-check re-read for older plans that didn't follow the contract.

### Documentation

- **aitask-audit-wrappers docs page** (t691_3): New framework-development skills subsection on the docs site, with a dedicated page for `aitask-audit-wrappers` and cross-links from `aitask-add-model`.
- **Upstream-defect follow-up workflow page** (t704): New docs page explaining the post-task upstream-defect follow-up flow, with cross-links from the workflows index and follow-up-tasks page.

### Tests

- **Dynamic skill-count expectations in setup tests** (t679): Setup tests now derive expected skill/command counts from the source dirs instead of hard-coding numbers, so adding a new skill no longer breaks them.
- **Skip codex-model-detect when codex unavailable** (t680): The test now prints `SKIP` and exits 0 when `codex` or `jq` aren't installed, instead of failing on hosts that lack the tool.
- **Refresh stale assertions** (t681): Updated `test_brainstorm_cli` and `test_verified_update_flags` after upstream behavior changes.

### Maintenance

- **Use aitask venv Python in tests** (t677): 11 tests that depend on yaml/textual/rich now invoke the framework venv Python explicitly, so they stop silently using whatever `python3` is on PATH.
- **`cp -R` test fixture pattern** (t678): Replaced hand-curated copy lists in three test fixtures with a recursive `cp -R` of `.aitask-scripts/`, eliminating a recurring drift class where new lib dependencies broke tests silently.
- **Surface textual upgrade in setup** (t688_2): `ait setup` now prints "Upgraded textual: A → B" when it bumps the venv's Textual version, so a stale-venv re-run shows visible recovery output.

## v0.18.3

### Features

- **Polling activity indicator widget** (t653_5): The brainstorm TUI now shows a small dim-cycling indicator next to the initializer banner and Status tab that flashes briefly on each poll, so you can tell the agent is alive even when nothing visible has changed.
- **Brainstorm code-agents default to interactive** (t659): All six brainstorm agent types (initializer, detailer, explorer, comparator, synthesizer, patcher) now launch in interactive (tmux pane) mode by default, so you can watch and intervene during a brainstorm session.
- **Step 8 upstream-defect follow-up offer** (t667): After completing a task, the workflow now offers to spin off a follow-up task for any upstream defects you flagged during implementation, so root-cause issues uncovered while patching aren't lost.

### Bug Fixes

- **Push terminal status from agent crews** (t653_3): Terminal status changes from agent crews (Completed/Aborted/Error) are now committed and pushed to the remote immediately, and an `Error` agent can recover back to `Running` instead of being stuck.
- **Hide `M` shortcut and rebind auto-switch in monitor** (t657): The unused `M` (toggle multi-session) shortcut is hidden from the `ait monitor` footer, and the auto-switch toggle is rebound from `a` to `A` for case-consistency with the other capital-letter modal toggles (`R`, `M`, `L`).
- **Persistent error modal on brainstorm init failure** (t660): `ait brainstorm` no longer silently exits when the initializer fails. A scrollable error modal now surfaces captured stderr/stdout with Retry, Quit, and a "Delete branch & retry" action for the common stale-crew-branch case.
- **Remove `b` scrollbar-toggle shortcut from monitor** (t661): The `b` shortcut on `ait monitor` has been removed; the vertical scrollbar is now always visible.
- **Brainstorm delete cleans up stale crew branches** (t662): `ait brainstorm delete` now correctly prunes the worktree before deleting the branch, so subsequent `ait brainstorm init` calls no longer fail with "branch already exists".
- **Always forward `--launch-mode` in brainstorm addwork** (t663): `ait brainstorm` plan import now always forwards the `--launch-mode` flag to crew workers, so agents launch in the configured mode instead of silently falling back to the default.
- **Brainstorm `n000_needs_apply` requires all four delimiters** (t670): The brainstorm TUI no longer spuriously offers to apply changes on session load; it now requires all four initializer delimiters to be present before reporting "ready to apply".
- **Improve `install.sh` "already installed" error** (t673): `install.sh` now shows an interactive overwrite prompt when run in a TTY against an existing install, and the non-TTY error message spells out all three recovery paths (`ait upgrade latest`, `bash -s -- --force`, `bash install.sh --force`).

### Improvements

- **Separate heartbeat freshness from agent terminal status** (t671): Stale heartbeats no longer mutate `_status.yaml`. The `MissedHeartbeat` status (introduced in v0.18.2) has been removed; consumers should call `get_stale_agents()` / `check_agent_alive()` to observe heartbeat freshness instead. **Migration:** clean any in-flight crews with `ait crew cleanup --crew <id>` before resuming work — values written under the prior runner will be rejected by the trimmed state machine.

### Documentation

- **Encode user-feedback rules into `CLAUDE.md`** (t665): Added 7 conventions covering pane-internal cycling (← / →), TUI-switcher selected-session semantics, single tmux session per project, companion pane auto-despawn, the context-variable pattern over template substitution engines, full install-flow testing for setup helpers, and `ait setup` vs `ait upgrade` verb conventions.
- **Make Step 8 review prompt non-skippable** (t668): The task-workflow Step 8 user-review prompt is now non-skippable — auto-mode and execution-profile overrides do not bypass it, and explicit acceptance is required every iteration.

## v0.18.2

### Features

- **Multi-session aggregate stats** (t655): The `ait stats` TUI now detects multiple aitasks sessions on your machine and shows a Session panel for cycling between them with Left/Right or click. A new `sessions` preset displays a grouped bar chart comparing today/7d/30d activity across all sessions.
- **MissedHeartbeat state for agent crews** (t652): Agent crews now distinguish between transient missed heartbeats and hard failures — agents go to MissedHeartbeat first and can recover back to Running automatically. Errored agents can also be recovered to Completed without requiring manual force overrides.

### Bug Fixes

- **Self-healing brainstorm TUI on initializer failures** (t653_1): When the initializer apply fails, the brainstorm TUI now shows a persistent banner with a `ctrl+r` retry shortcut and re-attempts the apply automatically every 30 seconds and on session reopen, instead of getting stuck.
- **Tolerant initializer YAML and retry CLI** (t653_2): The initializer apply now auto-quotes problematic scalar values (em-dashes, special characters) so brainstorm sessions don't get stuck on YAML parse errors. A new `ait brainstorm apply-initializer <id>` CLI lets you manually retry stuck sessions.
- **Cross-session monitor and minimonitor** (t656): The monitor and minimonitor TUIs now correctly resolve task data, log paths, and next-sibling launches for code agents running in foreign aitasks sessions, instead of looking them up in the wrong project.
- **`ait crew` whitelist across all code agents** (t650_1): The `./ait crew` subcommand is now properly whitelisted for Claude Code, Gemini CLI, and OpenCode (both runtime and seed configs), eliminating the per-invocation permission prompts.
- **Brainstorm template procedure references** (t650_2): Brainstorm templates now reference the heartbeat, progress, and status procedures by their explicit section name instead of pseudo-verb shorthand, so code agents reliably execute the documented procedures during brainstorm runs.

## v0.18.1

### Features

- **Manual-verification render-then-ask flow** (t639): The manual-verification skill now re-renders the full numbered checklist with state markers on every iteration and accepts batch updates (e.g. `1 pass, 3 defer`) through the Other field, so you can triage many items in one answer instead of stepping through them individually.
- **Issue-type filter view in the board TUI** (t645): A new `t` view mode in `ait board` opens a multi-select dialog to filter tasks by issue type (feature/bug/refactor/etc.). Picks persist per-project and a summary line under the view selector shows the active filter; pressing `t` again reopens the picker.
- **`ait setup` warns and requires acknowledgment when no git remote** (t648): When `origin` is missing during setup, the ID-counter and lock-branch steps now surface a one-time warning explaining that branch-tracked features won't sync, and require an explicit acknowledgment before continuing. Lock operations also now distinguish "branch missing on remote" from transient "remote unreachable" failures.

### Bug Fixes

- **`ait upgrade` now commits framework files in branch-mode setups** (t644): Upgrades on projects using a separate `aitask-data` branch were leaving framework files uncommitted because the install script's symlink handling skipped them. Upgrades now correctly commit `.aitask-scripts/`, `.claude/`, etc. on the main branch and `aitasks/metadata/` + `aireviewguides/` on the data branch.
- **Crew runner restored; TUI surfaces launch failures** (t647): Fixed a silent crash where the crew runner couldn't import its `lib/` modules. The TUI now also captures runner launch logs and verifies the process is actually alive before reporting success, so future launch failures show as an error toast instead of a silent no-op.
- **TUI switcher uses the selected session's project root** (t649): When switching between aitasks sessions and spawning a new TUI window, the switcher now passes `-c <project_root>` to tmux based on the *selected* session, so cross-session launches no longer inherit the wrong project's working directory.
- **`tests/test_crew_runner.sh` no longer hangs** (t651): The test fixture now copies the full `.aitask-scripts/` tree instead of cherry-picking files, fixing a hang caused by missing helper modules pulled in after the test was written.

## v0.18.0

### Features

- **Multi-session tmux primitives** (t634_1): Foundation for cross-session awareness across aitasks TUIs — discovery of tmux sessions rooted in aitasks projects and teleport-style pane focus helpers.
- **Multi-session `ait monitor`** (t634_2): The monitor TUI now aggregates code-agent panes across every aitasks session by default. Sessions are grouped under divider rows, and an `M` binding toggles multi-session view on and off.
- **Cross-session TUI switcher** (t634_3): The TUI switcher overlay (`j`) now lists every running aitasks session. `←` / `→` cycles between them, and `Enter` (or any shortcut key) teleports tmux to the selected session automatically.
- **Multi-session `ait minimonitor`** (t634_4): The minimonitor now aggregates agent panes across every aitasks session by default, with session divider rows and the same `M` toggle as the full monitor. The title bar gains a compact `multi: Ns · Ma N idle` summary.
- **Register `gpt-5.5` for codex and opencode** (t636): `gpt-5.5` is selectable for the codex agent directly and for the opencode agent via the OpenAI and OpenCode providers.

### Bug Fixes

- **Respect default session in agent launch dialog** (t640): The launch dialog now honors the caller's `default_tmux_window` and remembers the last-used tmux session and window **per project** instead of sharing a single global memory across all projects.
- **Rename `ait install` → `ait upgrade`; fix skills missing from release tarball** (t641): Framework updates now use `ait upgrade` (`ait install` remains as a deprecated alias). Also fixes a packaging bug where skills whose names didn't start with `aitask-` (e.g. `task-workflow`, `ait-git`, `user-file-select`) were silently excluded from release tarballs and installer copies.

### Documentation

- **Multi-session documentation polish** (t634_5): Monitor, minimonitor, and TUIs index docs now describe cross-session aggregation, the `M` toggle, session divider rows, and cross-session teleport behavior.

### Style Changes

- **Remove redundant magenta session prefix in `ait monitor`** (t643): Monitor pane rows no longer emit a magenta `[project]` tag prefix; session grouping is conveyed by the divider rows alone.

## v0.17.4

### Bug Fixes

- **Preserve project settings on `ait install`** (t637): `ait install --force` no longer clobbers user-edited seed configs. `project_config.yaml`, `codeagent_config.json`, `models_*.json`, and execution profiles are deep-merged (existing values win, new seed keys are added); `task_types.txt`, `reviewtypes.txt`, `reviewlabels.txt`, and `reviewenvironments.txt` use line-union semantics; existing review-guide `.md` files are never overwritten.
- **Auto-commit framework updates only when tracked** (t637): `ait install` now gates its safety-net commit on whether `.aitask-scripts/VERSION` is already tracked. If tracked, framework updates (adds **and** modifications) are committed with a version-stamped message (`ait: Update aitasks framework to vX.Y.Z`); if untracked, the installer never touches git. The installer never pushes on its own.
- **Ship scoped `.gitignore` inside `.aitask-scripts/`** (t637): A framework-owned `.aitask-scripts/.gitignore` is now installed alongside the framework to keep `__pycache__/`, `*.pyc`, and `*.pyo` artifacts out of downstream project repos. The auto-commit path also opportunistically drops any previously-tracked `__pycache__` paths from the project's index.

## v0.17.3

### Bug Fixes

- **Exact tmux session targeting** (t632): Fixed a cross-project bug where tmux commands could target the wrong session when session names shared a common prefix; all session-denominated tmux calls now use exact-match targeting.
- **Task IDs start at 1** (t631): Task IDs in new projects now start at 1 instead of 10 — the initial buffer that forced fresh projects to begin at t10 has been removed.
- **`__pycache__/` added to `.gitignore` during setup** (t630): `ait setup` now automatically adds `__pycache__/` to your project's `.gitignore`, preventing Python cache directories from being committed.

### Documentation

- **Initializer brainstorm agent type** (t573_4): Added documentation for the `initializer` brainstorm agent type, covering how it's registered and the "initialize from an imported proposal" flow that triggers it.

## v0.17.2

### Features

- **Import proposal flow in brainstorm init (t573_3)**: When starting a new brainstorm session you can now pick an existing markdown proposal instead of starting blank. The init modal offers a three-way choice (Blank / Import Proposal… / Cancel); the import path opens a markdown-filtered file picker, runs an initializer agent, and applies its output to seed the session.

### Bug Fixes

- **Test scratch-repo setup (t626)**: Fixed test scaffolds that copied `task_utils.sh` without the companion `archive_utils.sh`, which caused several test suites to fail at source time. All 11 affected tests now set up scratch repos correctly.
- **`install.sh` missing seed config (t628)**: `install.sh` now installs `project_config.yaml` from the seed files when bootstrapping a new project, fixing missing-config errors on fresh installs.
- **`commit_framework_files` stopping at 20 files (t629)**: Fixed a SIGPIPE that caused framework-file commits to terminate after the 20th file — all framework files are now committed on update.

## v0.17.1

### Features

- **Initializer brainstorm agent** (t573_1): New `initializer` agent type and `apply_initializer_output()` ingestion helper that bootstrap a brainstorm session's root node from an imported markdown proposal, reformatting it into a structured node with dimension metadata.
- **`--proposal-file` flag for brainstorm init** (t573_2): `ait brainstorm init` now accepts a `--proposal-file` flag to seed a brainstorm session from an external markdown document, auto-registering the initializer agent and starting the crew runner.
- **Minimonitor companion in git TUI window** (t622): The TUI switcher now spawns a minimonitor companion pane alongside the git TUI (lazygit) window, with smart cleanup that preserves the companion when other panes are still active in the same window.

### Bug Fixes

- **`ait setup` reliability fixes** (t624): Multiple improvements to `ait setup` — installs `AGENTS.md` with the shared aitasks layer, prompts for a default tmux session name, includes more framework files in the initial commit with a more visible confirmation and captured error output, writes config files through symlinks instead of replacing inodes, and adds post-write verification so silent failures surface as actionable warnings. Also refreshes the seed `CLAUDE.md`/`GEMINI.md`/`AGENTS.md` content with Folded Task Semantics and Manual Verification sections.

## v0.17.0

### Features

- **Manual verification workflow** (t583_1, t583_2, t583_3, t583_5, t583_7): Added a full Pass/Fail/Skip/Defer manual-verification loop with a new `verifies` frontmatter field, follow-up task helpers, archival gate with automatic carry-over, and plan/implementation-time prompts for generating follow-up tasks.
- **Stats TUI** (t597_2, t597_3, t597_4): New `ait stats-tui` interactive statistics TUI (switcher shortcut `t`) with 12 panes across Overview/Labels/Agents/Velocity categories, including counters, charts, heatmaps, ranking tables, and an inline layout picker with user-only persistence.
- **More zoom levels in monitor** (t598): Added three XL zoom levels to the monitor TUI that size the agent list to fit exactly 3, 6, or 9 agents on screen.
- **Missing profile keys in settings TUI** (t611): Added five previously-missing execution-profile keys (child plan action, manual-verification follow-up mode, review modes and auto-continue, QA tier) to the settings TUI.

### Bug Fixes

- **Section viewer rendering and bindings** (t571_11): Fixed rendering glitches and broken Tab/arrow navigation in the shared section viewer, with a richer two-line row format in fullscreen mode.
- **Context-aware codebrowser footer** (t584): The codebrowser footer now reorders keybindings based on the currently focused pane.
- **Monitor shortcut in TUI switcher** (t596): The Monitor TUI is now reachable via `m` in the TUI switcher.
- **Stuck data-worktree detection** (t599): Added detection for a stuck `.aitask-data` worktree state with a new `./ait git-health` command and clear recovery hints when commits or pushes would fail.
- **Verified-rankings pane default** (t603): The stats TUI verified-rankings pane now defaults to the highest-run operation, with left/right arrow navigation to cycle through operations.
- **Carry-over task description** (t605): Fixed a bug where manual-verification carry-over task creation silently dropped the description; silent-mode stdout now reliably emits only the new task path.
- **Duplicate verification checklist heading** (t619): Fixed a bug where the manual-verification task wrapper emitted a duplicate `## Verification Checklist` heading.
- **GitHub username in website docs** (t620): Fixed incorrect GitHub username in website links across five pages so they now point to the correct `beyondeye/aitasks` repository.

### Improvements

- **Shared section viewer across TUIs** (t571_5, t571_8, t571_9, t571_10): New shared section-navigation widget library with minimap, click-to-scroll, and `V` fullscreen shortcut, integrated into the codebrowser detail/history panes, Brainstorm node-detail modal, and board task-detail screen.
- **Codebrowser footer binding order** (t586): The codebrowser footer now displays keybindings in a stable primary order with pane-specific extensions, keeping related keys adjacent.
- **Consolidated YAML-list helper** (t587): Consolidated duplicated YAML-list formatting logic into a single shared helper for more consistent task file output.
- **Stats data module split** (t597_1): Split stats data-collection logic into a dedicated module in preparation for the stats TUI, with no change to CLI behavior.
- **Centralized TUI registry** (t601): Centralized the TUI registry so the monitor correctly recognizes the stats TUI as a managed window; TUI-name config now merges over defaults.
- **Reliable manual-verification follow-up prompt** (t602): Moved the follow-up prompt to a reliable post-implementation step with richer discovery, added a new `manual_verification_followup_mode` profile key, and skipped the prompt in fast/remote profiles.
- **Verification parser skips section headers** (t604): Verification parsing now skips section-header bullets, carry-over task slugs use `_carryover`, and the verification loop gained a Stop-here pause option.
- **Unified verify/pause prompt** (t617): Merged the manual-verification pause prompt into the main Pass/Fail/Skip/Defer question with an "Other" free-text branch for intent-based abort routing.

### Documentation

- **Landing page and docs overhaul** (t585_1, t585_2, t585_3, t585_4, t585_5): Redesigned the website landing page around the "agentic IDE in your terminal" positioning, added a new 12-page Concepts section, rewrote the overview and top-level README around the shared 6-theme structure, and swept remaining legacy references.
- **Website-wide consistency sweep** (t594_1, t594_2, t594_3, t594_4, t594_5, t594_6): Swept the TUIs, Skills, Workflows, Concepts, and Commands sections for drift; documented five missing frontmatter fields and 16 missing `ait create`/`ait update` flags; reorganized Workflows into four categories; unified cross-cutting wording; and added consistent "Next" footers across the onboarding path.
- **Per-page maturity and depth labels** (t594_7): Added Hugo `maturity` and `depth` taxonomies with per-page badges across 89 docs pages so readers can see experimental/stabilizing and main/intermediate/advanced labels at a glance.
- **Brainstorm design docs update** (t571_6): Updated the brainstorm engine architecture docs to describe structured sections, the shared section viewer, and how section targeting flows through the wizard and agent prompts.
- **Manual verification workflow docs** (t583_4, t583_8): Added a new manual-verification workflow procedure to the task-workflow skill, a website workflow page, and documented the 5-touchpoint whitelisting convention for new helper scripts in CLAUDE.md.
- **README documentation map** (t595): Updated the README map to match the current website sidebar, adding Overview, Concepts, and TUI Applications entries.
- **Claude memory consolidated into CLAUDE.md** (t612): Consolidated per-memory Claude Code notes into CLAUDE.md so canonical conventions live with the project docs.

### Tests

- **Manual-verification issue type and tests** (t583_6): Registered the `manual_verification` issue type and added a test suite covering the verification follow-up helper across five scenarios.

### Maintenance

- **Remove `ait stats --plot` flag** (t597_5): Removed the deprecated `ait stats --plot` flag and interactive-chart code paths in favor of the new stats TUI, and added a Stats TUI documentation page.
- **Simplify pycache gitignore** (t621): Simplified the repo's gitignore to ignore Python `__pycache__` directories repo-wide.

## v0.16.1

### Features

- **Fuzzy file search in codebrowser** (t566): Added an in-TUI fuzzy file search box so you can quickly jump to any tracked file by partial name using recursive multi-alignment scoring.
- **Delete session from brainstorm TUI** (t568): Added a "Delete" session operation with double-confirmation modal so brainstorm sessions can be killed directly from the TUI.
- **Copy file path in codebrowser** (t570): Press `c` to copy the currently open file's relative or absolute path to the clipboard.
- **Word wrap toggle in codebrowser** (t572): Press `w` to toggle between truncate and wrap modes for long lines in the file view.
- **Minimonitor companion pane for `ait create`** (t574): Launching `ait create` from the board, codebrowser, or TUI switcher now automatically spawns a minimonitor companion pane alongside the new window.
- **`aitask-add-model` skill** (t579_2): New skill for registering AI code models and promoting them to defaults, with dry-run diffs, shared config/seed sync, and manual-review reporting.
- **Claude Opus 4.7 registered and promoted to default** (t579_3): Added both `opus4_7` and `opus4_7_1m` (1M context) variants; `opus4_7_1m` is now the default for pick, explore, and brainstorm ops.

### Bug Fixes

- **Enable brainstorm button for folded tasks** (t561): The brainstorm button in the board TUI is no longer disabled for folded tasks (only for Done/read-only/locked ones).
- **Fix `n` shortcut in codebrowser with no file selected** (t567): `n` now works with no file selected, defaults to the full file range, and opens the new window in the current tmux window.
- **Fix stale tmux window index in codebrowser** (t575): The codebrowser re-detects its tmux window index at action time, so `ait create` companion spawns always target the correct window.
- **Sync monitor preview after refresh** (t576): The monitor's content preview now updates correctly after focus is restored during auto-refresh.
- **Fix minimonitor auto-selection on window switch** (t577): The minimonitor now re-selects its own window's agent whenever the pane regains focus.
- **File tree refresh in codebrowser** (t580): Press `R` to refresh the codebrowser file tree against the current tracked-file set, picking up newly created or deleted files.

### Improvements

- **Section parser for brainstorm plans** (t571_1): New parser and validator for structured section markers in brainstorm proposal/plan files.
- **Structured section markers in brainstorm templates** (t571_2): Brainstorm agents now emit and consume structured section markers so downstream operations can target individual sections.
- **Section-aware brainstorm operations** (t571_3): `target_sections` parameter threaded through explore/compare/detail/patch operations for focused refinement.
- **Section selection in brainstorm TUI wizard** (t571_4): New wizard step lets you pick which sections of a proposal or plan to explore, compare, detail, or patch — enabling focused refinement of individual parts of a design.
- **Shared section-format reference for crew templates** (t578): Crew templates now support include directives, with the section-format reference extracted to a single shared partial reused by all brainstorm agents.
- **Add-model skill design audit** (t579_1): Catalogued every model reference in the repo and designed the `aitask-add-model` skill API.
- **Externalized brainstorm agent defaults** (t579_5): Brainstorm agent defaults now come from `codeagent_config.json` — model swaps only touch one file.

### Documentation

- **Document the aitask-from-file workflow** (t565): New "Create Tasks from Code" workflow page covering the `file_references` field, the codebrowser `n` flow, auto-merge safety layers, and reverse navigation from the board's File Refs row.
- **Update tests and docs for Opus 4.7 default** (t579_4): Updated all tests, aidocs, and user-facing documentation to reflect `opus4_7_1m` as the new default Claude Code model.

### Maintenance

- **Migrate persistent guidance from auto-memory to CLAUDE.md** (t582): Consolidated 13 durable team conventions and project facts from auto-memory into the project `CLAUDE.md` for reliable in-context guidance.

## v0.16.0

### Features

- **Interactive agent launch mode** (t461_1–t461_9): Agentcrew agents can now run in `interactive` mode (spawned in a tmux window you can attach to) alongside the existing `headless` mode. Brainstorm wizard gains a launch-mode toggle on the confirm screen, the Status tab shows an `e` shortcut to edit an agent's mode, per-agent-type defaults are configurable in the Settings TUI, and a new `ait crew setmode` CLI flips a Waiting agent between modes. Also introduces two new `openshell_headless` / `openshell_interactive` modes (launch semantics tracked as follow-up).
- **File references frontmatter field** (t540_1–t540_8): Tasks can now carry a `file_references` list pointing at specific files (and optional line ranges like `foo.py:10-20^30-40`). Codebrowser gains an `n` keybinding to create a task from the current selection or cursor line, an opened-file history pane, and a focus mechanism for jumping to specific ranges. The board TaskDetail modal shows a File Refs row that launches the codebrowser on press. Creating a task with `--file-ref` can auto-merge related pending tasks that touch the same file, and folds union file references across merged tasks.
- **Plan verification tracking** (t547_1–t547_3, t550): Plans now carry a `plan_verified` list recording which agents verified them against the current codebase. Profile keys `plan_verification_required` and `plan_verification_stale_after_hours` (exposed as int fields in the Settings TUI) let picks auto-skip verification when a plan has been validated recently by another agent.
- **ANSI log viewer** (t461_6): New `ait crew logview` TUI renders agent log files with ANSI color support, live tailing, search, and raw-mode toggle. Launchable via `L` from the brainstorm Status tab and monitor.
- **Task restart from monitor** (t556): Press `R` on an idle agent pane in `ait monitor` to kill the window and re-launch the task in a fresh agent.
- **Opened-file history in codebrowser** (t541): New left-sidebar recent-files list (capped at 15) persists across sessions. Three-way focus cycling between recent list, file tree, and code viewer.
- **Jump from minimonitor to full monitor** (t534): Press `m` in minimonitor to open `ait monitor` with the companion agent pane pre-focused.
- **Cascade archive/delete for parent tasks** (t531): Archiving or deleting a parent task from the board now cascades to its children with a transparent confirm dialog listing each affected file and its fate.
- **Use labels from previous task** (t540_6): Interactive task creation offers a `>> Use labels from previous task` menu entry that seeds the picker with your last selection, persisted per-user in `userconfig.yaml`.
- **Brainstorm TUI task context** (t537): The brainstorm TUI title bar now shows the owning task ID and name.
- **Refresh codebrowser history** (t552): Press `r` in the codebrowser history screen to reload archived task data with a progress modal and completion toast.
- **Plan externalize --force flag** (t542): The plan-externalize helper gains `--force` to overwrite an existing external plan file, used proactively at Step 6 while Step 8 remains idempotent.
- **Child task border style** (t554): Child task cards on the board use a dashed border (parents stay solid) for at-a-glance hierarchy visibility.

### Bug Fixes

- **Claude Code plan externalization** (t440): Claude's internal plan file is now externalized to `aiplans/` before archival via a shared `aitask_plan_externalize.sh` helper, preventing plan loss when Claude forgets.
- **Monitor preview per-pane scroll** (t532, t548, t553): Scroll position is now preserved per-pane when switching focus in `ait monitor`, anchored by top-line text so it survives content refresh. Preview freezes with a `PAUSED` badge when you scroll away from the tail, and a `t` key re-engages tail-follow. An async tmux refresh (t544) and an in-place fast rebuild path (t545) eliminate freezes and arrow-key loss during refresh ticks.
- **Narrow git add in archive script** (t533): `aitask_archive.sh` no longer stages unrelated sibling task/plan changes during archival — each file is added by explicit path.
- **Agentcrew import error from any cwd** (t536, t539): `ait crew status`, `dashboard`, and `report` now resolve imports correctly regardless of working directory; all four agentcrew scripts share a single package-style import pattern.
- **Codebrowser tab focus cycling** (t549): Fixed focus loops between sidebar, file tree, code viewer, and detail pane.
- **Fast profile stops after plan approval** (t555): The `fast` execution profile now defaults to `post_plan_action: ask` so you can approve or abort a plan before implementation starts.
- **Disable runner buttons after press** (t447_5): Brainstorm Status tab Start/Stop runner buttons are immediately disabled on press to prevent double-clicks.
- **Brainstorm launch-mode layout** (t546): Settings TUI indents the per-agent-type launch-mode rows and adds specific labels so they visually nest under the parent setting.
- **Draft finalize test harness** (t543): Fixed `test_draft_finalize.sh` regression caused by missing helper lib copies.
- **Script whitelists** (t538, t551): Added `aitask_fold_*`, `aitask_plan_externalize.sh`, and `aitask_plan_verified.sh` to Claude, OpenCode, and Gemini CLI whitelists.

### Improvements

- **Centralized launch mode vocabulary** (t461_8): Single source of truth in `lib/launch_modes.py` + `lib/launch_modes_sh.sh` so adding a new launch mode requires touching one file.
- **Minimonitor lifecycle on agent kill/restart** (t557): Introduced `kill_agent_pane_smart` so killing, restarting, or moving to a sibling agent correctly tears down the agent window (and its minimonitor companion) vs just the pane, depending on sibling count.

### Maintenance

- **Unify agentcrew package imports** (t539): All four agentcrew scripts use `from agentcrew.<module> import ...` with consistent sys.path setup.

## v0.15.1

### Features

- **Monitor preview scrollback and zoom** (t529): The monitor TUI preview now supports mouse-wheel scrolling through 200 lines of scrollback, an XL zoom preset that fills the terminal, and a `b` toggle for the scrollbar. Tail-follow keeps the view pinned to the latest output unless you scroll up.

### Bug Fixes

- **Fix shim active guard leak** (t530): The global `ait` shim no longer leaks `_AIT_SHIM_ACTIVE` into the project-local `ait` it execs, fixing spurious shim-loop errors when chaining commands like `ait ide`. Existing users should re-run `ait setup` to regenerate their installed shim.

### Documentation

- **TUI switcher docs and footer label** (t519_6): New "Available TUIs" overview page lists all built-in TUIs, and board/codebrowser/settings how-to pages now document the `j` TUI switcher. The monitor footer label is renamed from "Jump TUI" to "TUI switcher" for clarity.

## v0.15.0

### Features

- **Monitor TUI** (t475_1–t475_4, t477, t485, t486, t487, t490–t492, t501, t504, t505, t516, t518): New `ait monitor` command opens a full-screen dashboard listing tmux code-agent panes with a live content preview. Supports zone-based navigation, direct keystroke forwarding (Tab/Enter), kill-agent via `k`, inline task titles and a task detail dialog, preview size cycling, auto-switch to agents needing attention, and a live task name in the preview footer.
- **Minimonitor TUI** (t496_1–t496_3, t511, t524, t526): New compact `ait minimonitor` companion pane auto-spawns alongside agent windows. Shows a narrow agent list with Tab to focus the sibling agent pane and Enter to send Enter to it.
- **TUI switcher** (t475_2, t475_4, t479, t495, t510, t514): Reusable `j` keybinding opens a TUI switcher overlay across board, monitor, minimonitor, codebrowser, settings, and brainstorm. Includes inline shortcut hints, wrap-around navigation, dynamic brainstorm session discovery, and prioritized ordering.
- **`ait ide` launcher** (t519_1): New `ait ide` subcommand starts a tmux session (or attaches to an existing one) and opens an `ait monitor` window in a single step.
- **Explore operation and shortcut** (t480_1, t480_2): New `explore` codeagent operation, launchable via `x` in the TUI switcher to spin up an exploration agent window.
- **Git TUI integration** (t507_1–t507_4): Configure lazygit, gitui, or tig as a first-class TUI. Auto-detected during `ait setup` (with lazygit install prompt), selectable in the Settings TUI, and launchable via `g` from the switcher.
- **Brainstorm from board** (t497, t509): Launch brainstorm sessions directly from the board TUI with automatic tmux window dedup and a lock guard.
- **Rename task from board** (t500, t503): New `N` keybinding in the board TUI opens a modal to rename tasks with git commit and sync; disabled for locked tasks.
- **Per-run agent/model override** (t521_2, t521_3): The launch dialog gains `(A)gent` and `(U)se last` buttons so you can pick a different agent/model per run, wired through board, codebrowser, history, and monitor launch flows.
- **Pick next sibling from monitor** (t506, t525): Press `n` in monitor to pick the next ready sibling or child task. Works for both parent and child tasks and auto-kills the current agent pane when moving on.
- **Better folding support** (t520): Skills and scripts now support ad-hoc folding and folding of child tasks into unrelated parents.

### Bug Fixes

- **Fix tmux pick arg loss** (t478): Dry-run output now preserves task arguments via `printf '%q'` quoting.
- **Fix tmux session target ambiguity** (t483): Launching tmux windows now disambiguates session vs window targets correctly.
- **Fix board pick dialog** (t493): Arrow keys work in the Select dropdown, window targets are valid, tmux errors are surfaced, the dialog defaults to "New window", and the board auto-switches to the target window after split.
- **Fix child task rename path** (t502): `aitask update` now correctly handles child task file paths during rename.
- **Fix tmux detection in board** (t512): Board now correctly pre-selects the tmux tab when running inside a tmux session.
- **Fix tmux settings save** (t515): Saving tmux settings no longer wipes unrelated keys like `git_tui` or the `monitor` sub-dict.
- **Fix `tar_match` unbound variable** (t527): `task_utils.sh` no longer crashes under `set -u` when archive lookups return empty.
- **Monitor TUI fixes** (t482, t488, t492, t501, t504, t508): Arrow keys in modal dialogs, crash guards during widget rebuild, footer hides when preview is focused, panel vs pane terminology disambiguated, stable panel border, and delayed preview refresh after sending Enter.
- **Minimonitor fixes** (t513, t517, t523): No more auto-switch on arrow navigation, correct window index after tmux window moves, and stable agent selection across refreshes.
- **TUI switcher visual fixes** (t484): Higher-contrast `bright_green` for selected items.

### Improvements

- **Extract monitor shared widgets** (t496_1): Shared monitor components moved to `monitor_shared.py` for reuse by the minimonitor.
- **Extract agent model picker** (t521_1): `AgentModelPickerScreen` extracted to `lib/agent_model_picker.py` so other TUIs can reuse it.

### Documentation

- **Terminal setup rewrite** (t519_2): Terminal setup page now focuses on the `ait ide` workflow, clarifies terminal emulator vs multiplexer, and calls out the shared-session gotcha.
- **Getting started + tmux-ide workflow** (t519_3): Getting-started guide uses `ait ide` as the primary entry point, and a new `workflows/tmux-ide` page walks through a daily session end-to-end.
- **Monitor TUI docs** (t519_4): New `tuis/monitor/` section with overview, how-to, and reference pages.
- **Minimonitor TUI docs** (t519_5): New `tuis/minimonitor/` section with overview and how-to pages.

### Maintenance

- **Fold helper scripts** (t481, t522_1, t522_2, t528): New `aitask_fold_validate.sh`, `aitask_fold_content.sh`, `aitask_fold_mark.sh` scripts with shared `read_yaml_field` helper; Claude Code fold callers migrated to invoke them directly. Monitor session bar now includes an inline Tab hint. Added `aitask-contribution-review` wrappers for alt-agent frontends.

## v0.14.0

### Features

- **Completed tasks history browser** (t448_1–t448_5, t455, t458, t460): New history screen in the codebrowser TUI (`h` to open) for browsing archived tasks with a searchable list, detail view with plan toggling, label filtering, sibling navigation, left/right arrow cycling, and file navigation back to source code.
- **Process monitoring and hard kill** (t462_1–t462_4): View running agent processes and resource usage in both dashboard (`o` key) and brainstorm (Status tab) TUIs. Pause, kill, or hard-kill unresponsive agents directly from the UI.
- **Unified agent launch dialog with tmux support** (t468_1–t468_5): All agent launch actions (pick, create, explain, QA) now use a shared dialog with Direct and tmux execution tabs. Configure defaults in the new Tmux settings tab.
- **Runner control in brainstorm TUI** (t447_2): View runner status and start/stop the crew runner from the brainstorm Status tab with color-coded indicators.
- **Crew worktree auto-push** (t447_3): Crew worktree changes are automatically pushed after adding work, enabling cross-machine collaboration.
- **Reset errored agents in brainstorm** (t459): Press `w` to reset agents stuck in Error state back to Waiting from the brainstorm Status tab.
- **Brainstorm keyboard navigation** (t464, t466): Letter-key tab shortcuts (d/g/c/a/s), improved wizard navigation, tab-bar focus cycling, and consistent arrow key navigation throughout.
- **QA agent integration** (t465_1–t465_3): Added `qa` as a codeagent operation. Press `a` in the history screen to launch a QA agent, or `H` in the codebrowser to jump to the history entry for the task at the current line.
- **Prompt file passing in agentcrew** (t453): Agent prompts are now passed via temporary files with a "Your Files" section mapping shorthand names to file paths.
- **Archive migration command** (t470_6): New `ait migrate-archives` command converts existing tar.gz archives to the faster tar.zst format.

### Bug Fixes

- **Fix crew runner startup** (t447_4): Fixed `ModuleNotFoundError` preventing the crew runner from starting.
- **Fix plan retrieval from tar archives** (t448_7): Plans inside tar archives now display correctly in the history view.
- **Fix agent stale detection on launch** (t451): Agents write a heartbeat immediately on launch, preventing false stale warnings during startup.
- **Reset errored agents on runner restart** (t452): Agents in Error state are automatically reset to Waiting when the runner restarts, with manual reset via `w` in the dashboard.
- **Fix history screen focus issues** (t463): Fixed focus loss after back navigation, sibling selection, and child task navigation.
- **Fix archived child task queries** (t467): Archived task queries now correctly resolve child task IDs.
- **Fix board expand/collapse** (t476): Fixed children not expanding or collapsing after initial board load.

### Improvements

- **Migrate archives to tar.zst** (t469–t471, t470_1–t470_4): Migrated the entire archive system from tar.gz to Zstandard compression for faster performance. All bash and Python utilities updated with full backward compatibility for existing tar.gz archives.
- **Extract shared modules** (t447_1, t468_1–t468_2): Runner control and agent launch functionality extracted into reusable shared modules used across dashboard, brainstorm, and codebrowser TUIs.

### Documentation

- **History view documentation** (t448_6): Comprehensive docs for the codebrowser history feature including keyboard shortcuts, how-to guides, and screenshots.
- **Settings in getting started guide** (t449): Added settings reference to the getting started documentation.
- **QA and history navigation docs** (t465_4): Updated codebrowser reference and how-to docs with QA agent and history navigation features.

### Performance

- **Per-column board refresh** (t472): Column updates refresh only the affected column instead of the entire board, eliminating visual flicker.
- **Adjacent task DOM swap** (t473): Moving tasks within a column uses efficient DOM-level widget swapping instead of full column rebuilds.

### Tests

- **Fix brainstorm tests** (t450): Updated test expectations to match post-t434 session initialization behavior.

### Maintenance

- **Add zstd dependency** (t470_5): Added zstd to `ait setup` dependency installation and website documentation.
- **Run archive migration** (t470_7): Converted all repository archive bundles from tar.gz to tar.zst format.

## v0.13.0

### Features

- **Diff Viewer TUI** (t417): Added a complete plan diff viewer with classical and structural diff modes, side-by-side and interleaved layouts, word-level intra-line highlighting, markdown syntax highlighting, unified multi-comparison view, plan merge with selective hunk acceptance, and a file browser for plan selection.
- **Brainstorm Engine** (t419) *(WIP)*: Built the brainstorm engine with a DAG operations library, session management CLI, agent type templates (explorer, comparator, synthesizer, detailer, patcher), configurable agent model settings, and TUI scaffolding with tabbed navigation.
- **Brainstorm TUI** (t423) *(WIP)*: Added a full brainstorm TUI with a dashboard showing node list and detail pane, ASCII art DAG visualization, node detail modal with metadata/proposal/plan tabs, dimension comparison matrix, an actions wizard for launching brainstorm operations, and crew/agent status monitoring.
- **QA Skill** (t428): Introduced `/aitask-qa` as a standalone skill for analyzing test coverage gaps, with tiered testing modes (quick/standard/exhaustive), a health score system, verification gate, and configurable profile keys in the settings TUI.
- **Default Execution Profiles** (t426): Added support for default profile assignment per skill in project config, `--profile` override argument on all 8 interactive and auto-select skills, and a per-skill profile picker in the settings TUI.
- **Agent Log Browsing** (t439) *(WIP)*: Added log capture for agent subprocesses, shared log utilities, and log browsing screens in both the AgentCrew Dashboard and Brainstorm TUI.
- **Loading Indicators** (t421): Added loading overlay animations for async board operations like sync, commit, lock, unlock, archive, and delete.
- **Brainstorm Delete** (t441) *(WIP)*: Added `ait brainstorm delete` subcommand for cleaning up brainstorm sessions with proper branch and worktree removal.
- **Test and Lint Commands in Settings** (t428_4): Added `test_command` and `lint_command` configuration keys to project settings with preset support in the TUI.
- **AgentCrew Operation Groups** (t419_2) *(WIP)*: Added operation groups to AgentCrew for organizing and scheduling agents by group with priority ordering.

### Bug Fixes

- **Parallel Task Creation Race Condition** (t429): Fixed race condition when creating child tasks in parallel by adding POSIX `mkdir`-based locking around the critical section.
- **Brainstorm TUI Bootstrap** (t434): Fixed brainstorm TUI failing to create a root node on init, added brief preview display, and fixed wizard click handling.
- **Task Data Push Conflicts** (t436): Added retry-rebase logic to task push/sync for handling concurrent pushes to the aitask-data branch.
- **Task Creation Batch Procedure** (t435): Refactored task creation invocation into a shared procedure to prevent agents from struggling with shell quoting in batch mode.
- **DAG Tab Crash** (t430): Fixed crash in DAG tab caused by method name conflicting with Textual internals.
- **Enter Key in Dialogs** (t425): Added Enter key confirmation to all TUI modal dialogs with text input fields.
- **SIGPIPE in Recent Archived** (t442): Fixed crash when piping sorted output under `set -euo pipefail` in the recent-archived query.
- **Crew Init Orphan Branches** (t445): Changed AgentCrew worktrees to use orphan branches, avoiding unnecessary history from the main branch.
- **Git Log in Branch Mode** (t446): Fixed bare `git log` commands in skills to use `./ait git log` when task data lives on a separate branch.
- **Diff Viewer Visual Tweaks** (t417_13): Added colored line numbers and content padding to the diff viewer display.

### Improvements

- **Numbered Archive Scheme** (t433): Replaced the single monolithic `old.tar.gz` with numbered per-range archives for faster lookups, parallel-safe archiving, and O(1) task resolution.
- **Decouple Test Followup** (t428_2): Removed the embedded Step 8b test-followup from the task workflow, replaced by the standalone `/aitask-qa` skill.
- **Avoid Duplicate Agent Query** (t432): Eliminated redundant agent/model detection by passing the resolved agent string through the task workflow context.

### Documentation

- **Brainstorm Engine Architecture** (t419_1) *(WIP)*: Published the complete architecture specification for the brainstorm engine covering data formats, templates, context assembly, and orchestration flow.
- **Default Profiles Documentation** (t426_6): Added documentation for default profile configuration, `--profile` override, and resolution order.
- **QA Skill Documentation** (t428_5): Added skill reference page, QA testing workflow guide, and updated settings documentation.

### Tests

- **Archive Library Tests** (t433_2): Added comprehensive tests for the v2 archive path library.
- **Archive Integration Tests** (t433_6): Added end-to-end integration tests for the v2 archive system.

### Maintenance

- **Organize aidocs** (t418): Moved documentation files into brainstorming and agentcrew subdirectories.
- **Pin Dependencies** (t420): Pinned all Python dependency versions and upgraded to Textual 8.x.
- **Remove Deprecated Step 8b** (t431): Deleted the deprecated test-followup-task procedure file.

## v0.12.2

### Maintenance

- **Review scripts for macOS compat** (t416): Added `from __future__ import annotations` to codebrowser Python files to ensure compatibility with macOS system Python.

## v0.12.1

### Features

- **Plan visualization in board** (t415): The TUI board detail screen now supports toggling between task content and the associated implementation plan, with a visual border color indicator and context-aware editing.

### Bug Fixes

- **Simplified satisfaction feedback procedure** (t414_1): Agent and CLI ID can now be passed directly as flags to the verified update script, replacing the error-prone 3-file chain that agents frequently failed to follow in context-heavy conversations.

## v0.12.0

### Features

- **AgentCrew data model and initialization** (t386_1): Added `ait crew init` and `ait crew addwork` commands to create and populate multi-agent crew sessions with task decomposition, dependency tracking, and worktree management.
- **AgentCrew status and heartbeat system** (t386_2): Added `ait crew status` and `ait crew command` for monitoring agent health, tracking heartbeats, and sending commands to running agents.
- **AgentCrew runner orchestrator** (t386_3): Added `ait crew runner` to automatically launch, monitor, and manage agents through their lifecycle with DAG-aware scheduling, configurable concurrency limits, and graceful shutdown.
- **AgentCrew reporting and cleanup** (t386_4): Added `ait crew report` with summary/detail/output views and `ait crew cleanup` for tearing down completed crew sessions.
- **AgentCrew TUI dashboard** (t386_5): Added `ait crew dashboard` with real-time auto-refreshing crew list, agent card views sorted by dependency order, and runner management controls.
- **Task revert analysis** (t398_1): Added commit, file, and area analysis capabilities for identifying the scope and impact of task changes before reverting.
- **Task revert skill** (t398_2): Added `/aitask-revert` interactive skill for safely reverting completed task changes, supporting both complete and partial reversions with detailed impact analysis.
- **Post-revert integration** (t398_3): Enhanced the revert skill with task/plan file resolution and refined disposition templates for handling archived artifacts after revert.
- **Partial revert child mapping** (t398_6): Enhanced partial revert to support child-task-level selection for parent tasks, showing per-child area breakdowns for granular revert decisions.
- **Historical context gathering in planning** (t369_3): Added `gather_explain_context` profile key to control how many historical task explanations are gathered during the planning phase.
- **Satisfaction feedback in explore** (t390): Added satisfaction feedback prompt to the "Save for later" path in `/aitask-explore`.
- **Verified skill stats and build presets** (t393): Added verified skill statistics display and a `verify_build` preset editor with 17 common project type presets to the settings TUI.

### Bug Fixes

- **Wrong skill references in contribute** (t375): Fixed incorrect skill reference in `/aitask-contribute` summary message pointing to non-existent skills.
- **Instructions template CLI syntax** (t386_11): Fixed 6 incorrect CLI syntax examples in the AgentCrew auto-generated agent instructions template.
- **Contribution review list and dedup** (t388): Added `list-issues` and `check-imported` subcommands to `/aitask-contribution-review` for querying open issues and detecting already-imported contributions.
- **Check-imported crash** (t389): Fixed a pipefail crash in `check-imported` when no matching task files exist.
- **Find-related grep crash** (t391): Fixed a pipefail crash in `find-related` when no `#N` references exist in task files.
- **Silent mode exit code** (t392): Fixed incorrect exit code in contribution check's silent mode that could mask failures.
- **Obsolete child task management** (t400): Added unified Delete/Archive flow to the board TUI for managing obsolete child tasks, with dependency checking and superseded status tracking.
- **Agent detection encapsulation** (t401_1): Encapsulated model JSON lookup into a reusable script, replacing inline detection logic across all agent instruction files.
- **Archived task querying** (t403): Added `archived-task` subcommand and tar.gz archive unpacking support for the revert skill to access completed task data.
- **Smart test follow-up** (t406): The test follow-up question now auto-skips when tests were already created during the current task implementation.
- **Crew script permissions** (t411): Fixed missing execute permissions on crew scripts and added crew help text to `ait help`.
- **Folded task cleanup** (t413): Fixed folded task cleanup and consolidated YAML list parsing for more reliable task folding.

### Improvements

- **Deduplicated commit attribution** (t385): Removed duplicated commit format rules from the Code-Agent Attribution procedure by referencing the canonical Contributor Attribution section.
- **Modular procedures** (t395): Split the monolithic procedures file into individual procedure files for easier maintenance and cross-referencing.
- **Shared profile selection** (t402): Extracted execution profile selection into shared procedure files referenced by all skills, eliminating duplicated instructions.
- **Consolidated lock pre-check** (t405): Merged the lock pre-check logic directly into the pick workflow, reducing an extra script invocation during task claiming.
- **Reverted historical context feature** (t407): Removed the `gather_explain_context` planning feature introduced in t369_3 after it proved unnecessary.
- **Deferred profile selection in explore** (t412): Moved execution profile selection in `/aitask-explore` from the start to after task creation, so the profile is only selected when actually needed.

### Documentation

- **Contribution flow documentation** (t355_7): Added comprehensive contribution flow docs covering fingerprint metadata, overlap scoring, review skill workflow, and per-platform CI/CD setup.
- **Verified scores reference** (t365_5): Added a dedicated verified scores reference page with cross-links from 6 existing documentation pages.
- **AgentCrew architecture guide** (t386_6): Added architecture documentation covering the full AgentCrew system design, file schemas, status state machines, and a work2do operational guide.
- **Revert skill documentation** (t398_4): Added website skill reference page and workflow guide for `/aitask-revert` with comparison table and example walkthroughs.
- **Explore workflow documentation** (t404): Added `/aitask-explore` references to the idea capture and terminal setup documentation pages.
- **Contribution skills index** (t409): Added missing contribution skills (`/aitask-contribute`, `/aitask-contribution-review`) to the website skills index page.

### Maintenance

- **Revert skill whitelist registration** (t398_5): Added whitelist entries and skill wrappers for `/aitask-revert` across all supported code agents (Claude Code, Gemini CLI, Codex CLI, OpenCode).

## v0.11.0

### Features

- **Verified score updater** (t303_1): Added a score updater that records user satisfaction feedback per AI model and skill, building rolling averages over time.
- **Satisfaction feedback procedure** (t303_2): Added a reusable feedback workflow that prompts users to rate task completion quality, with profile-based control via `enableFeedbackQuestions`.
- **Feedback in task workflow skills** (t303_3): Integrated satisfaction feedback into all shared-workflow skills so every task completion can optionally collect quality ratings.
- **Model refresh feedback preservation** (t303_4): Model refresh now preserves verified feedback history and displays aggregated stats when listing models.
- **Feedback in standalone skills** (t303_5): Added satisfaction feedback prompts to standalone skills like explain, changelog, and review guide management.
- **Contribution fingerprint metadata** (t355_1): Contribution issues now include fingerprint metadata (affected areas, file paths, change type) for smarter overlap detection.
- **Fingerprint metadata parser** (t355_2): Extended the contribution metadata parser to read fingerprint fields for downstream overlap analysis.
- **Contribution overlap checking** (t355_3): Added automated overlap checking that detects when incoming contributions duplicate existing tasks, with GitHub, GitLab, and Bitbucket support.
- **Contribution CI/CD templates** (t355_4): Added CI/CD templates for GitHub Actions, GitLab CI, and Bitbucket Pipelines to automatically check contributions on new issues.
- **Merge issues in import** (t355_5): Added `--merge-issues` to combine multiple related contribution issues into a single task with cross-references and contributor attribution.
- **Contribution review skill** (t355_6): Added a new skill for reviewing incoming contributions, discovering related issues, and importing them as grouped or single tasks.
- **Time-windowed verified stats** (t365_2): Verified stats now track performance across time windows (all-time, monthly, weekly) with automatic migration from the previous format.
- **Verified score discoverability in settings** (t365_3): The settings TUI now shows verified scores per model with time-window breakdowns, cross-provider aggregation, and a top-verified model picker.
- **Verified rankings and plots in stats** (t365_4): Added verified model rankings and bar chart visualizations to `ait stats` output.
- **Pick command dialog in board** (t367): Added a pick command dialog to the board TUI, making it easy to launch task picks from terminal multiplexers.
- **Task detail keyboard shortcuts** (t368): Added keyboard shortcuts for all buttons in the board's task detail dialog.
- **Explain format context formatter** (t369_1): Added a Python formatter for historical task context used by the explain feature.
- **Explain context orchestrator** (t369_2): Added a shell orchestrator for gathering and caching historical context for file explanations.
- **Optional test follow-up tasks** (t372): Added an optional post-implementation step to automatically create follow-up testing tasks, controlled via execution profiles.
- **Task overlap detection in contribution review** (t376_2): Added task overlap detection to contribution review and extracted shared fold procedures for consistent merge behavior across skills.
- **Update existing task from contributions** (t376_3): Contribution review can now update existing tasks with new contribution content instead of always creating new tasks.
- **CI workflow Node.js fix** (t387): Upgraded CI workflow actions to fix Node.js 20 deprecation warnings and added missing `jq` dependency.

### Bug Fixes

- **Gemini CLI allowlist setup** (t361): Fixed Gemini CLI policy setup with proper per-skill activation entries and a consent-based global allowlist installation flow.
- **Skip reviewguide in setup** (t364): Added a skip option when selecting review guides during `ait setup`.
- **OpenCode provider mapping** (t365_1): Fixed OpenCode model attribution to use correct provider-aware naming instead of legacy aliases.
- **Verified stats display** (t366): Fixed verified stats not appearing in settings by correcting the internal operation key mismatch.
- **Pick for OpenCode/Codex** (t371): Fixed task pick command generation for OpenCode and Codex CLI agents.
- **Unsafe die patterns** (t378): Fixed 23 unsafe `cmd || die` patterns across 8 scripts that could cause silent exits under `set -e`.
- **Double commenting on contributions** (t381): Fixed contribution check workflow firing twice on issue creation by switching to label-only event triggers.
- **Duplicate overlap comment parsing** (t382): Fixed overlap comment parsing to correctly handle duplicate overlap comments by using the last one.
- **Missing feedback in child decomposition** (t383): Fixed satisfaction feedback being skipped when tasks are decomposed into child tasks during pick.

### Improvements

- **Rename aiexplains directory** (t370): Renamed `aiexplains/` to `.aitask-explain/` for consistency with the `.aitask-*` naming convention.
- **Extract related task discovery** (t376_1): Extracted related task discovery into a shared reusable procedure for explore, fold, and contribution review skills.

### Maintenance

- **macOS compatibility review** (t351): Fixed macOS compatibility issues in awk multiline handling, Python type syntax, and updated stale test assertions across all scripts.

## v0.10.0

### Features

- **Upstream contribution workflow** (t321_1, t321_2, t321_4, t321_6): Added `/aitask-contribute` command to open structured issues against upstream repositories directly from local changes, with multi-platform support for GitHub, GitLab, and Bitbucket. Issue imports now parse contributor metadata from contribution issues.
- **Agent commit coauthor support** (t339_1, t339_2, t339_3, t339_4, t339_6): Commit messages now include accurate code-agent and model attribution for all supported agents (Claude Code, Codex CLI, Gemini CLI, OpenCode). The coauthor domain is configurable via `project_config.yaml`.
- **Project config editing in settings** (t339_7): Added regression tests for the Settings TUI Project Config tab's YAML helpers.
- **Code area maps and project contributions** (t341_1, t341_2, t341_3): Added `code_areas.yaml` for defining project structure, automatic codemap generation, and dual-mode contribute workflow supporting both framework and project-level contributions with hierarchical area drill-down.
- **Code agent and model statistics** (t353): `ait stats` now shows breakdowns by code agent and LLM model, including weekly trends and plot histograms.
- **AI agent whitelist updates** (t362): Updated agent configuration whitelists to include newly added scripts.

### Bug Fixes

- **Codex CLI model resolution** (t340): Fixed model identification for Codex CLI agents by adding config-file fallback when environment detection fails.
- **Seed execution profiles out of sync** (t342): Synced seed execution profiles (`fast.yaml`, `remote.yaml`) with the canonical metadata versions.
- **Consolidated duplicate create skills** (t347): Merged `aitask-create` and `aitask-create2` into a single unified skill with full batch mode support.
- **Child task sorting in board** (t350): Fixed child tasks sorting lexicographically instead of numerically in the board TUI.
- **Contribution label failure** (t354): Contributions no longer fail when the target repository lacks the expected issue label; the script retries without the label automatically.
- **OpenCode planning detail** (t357_1): Enhanced OpenCode plan mode requirements to produce more detailed implementation plans with explicit file paths and code snippets.
- **Agent confusion with symlinked directories** (t358): Added repo-structure documentation to prevent code agents from misinterpreting `aitasks/` and `aiplans/` symlinks.
- **Stats plot title and spacing** (t359): Fixed chart titles and sizing in `ait stats --plot` output with terminal-aware rendering and visual spacing between charts.
- **Workflow skipping review after child creation** (t360): Fixed the task workflow incorrectly proceeding to review/archive steps after creating child tasks instead of stopping.

### Documentation

- **Multi-agent documentation review** (t320): Updated 26 documentation pages to remove Claude-only narration and align with the multi-agent architecture.
- **Contribution workflow documentation** (t321_3): Added skill docs, workflow guide covering all three contribution paths, and README updates.
- **Documentation site links** (t336): Updated all README links from GitHub Pages to the new `aitasks.io` domain.
- **Agent commit attribution docs** (t339_5): Added dedicated commit attribution documentation explaining how agent coauthors work across all supported agents.
- **Gemini CLI and Codex CLI known issues** (t356): Documented known limitations for Gemini CLI and Codex CLI agents on the installation known-issues page.
- **OpenCode plan mode caveats** (t357_2): Added OpenCode-specific known issues including plan mode locking skip and shallow plan workarounds.
- **Contribute docs for project repos** (t363): Updated contribution documentation to reflect support for both framework and project-level contributions.

### Performance

- **Python codemap scanner** (t348): Rewrote the codemap scanning from bash to Python for better performance, with new filtering options and framework directory exclusion.

## v0.9.0

### Features

- **Gemini CLI skill wrappers** (t131_1): Added 17 skill wrappers for Gemini CLI, enabling the full aitasks skill set to work natively with Gemini CLI.
- **Gemini CLI command wrappers** (t131_2): Added 17 command wrappers for Gemini CLI, providing slash-command access to all aitasks workflows.
- **Gemini CLI setup/install/release pipeline** (t131_3): Integrated Gemini CLI into the setup, install, and release pipelines so new projects get Gemini CLI support out of the box.
- **OpenCode skill wrappers** (t319_1): Added 17 skill wrappers for OpenCode, bringing full aitasks skill coverage to the OpenCode agent.
- **OpenCode setup/install pipeline** (t319_2): Integrated OpenCode into the setup and install pipelines with automated config merging and seed file deployment.
- **OpenCode model discovery** (t319_4): Added `ait opencode-models` command to discover and catalog available OpenCode models with provider-prefixed identifiers.
- **Model status field support** (t319_5): Models can now be marked as active or unavailable, with unavailable models dimmed in the TUI and excluded from selection.
- **OpenCode command wrappers** (t323): Added 17 command wrappers and plan-mode prerequisites for OpenCode, completing slash-command support.
- **Gemini CLI TOML migration and permission policies** (t335): Migrated Gemini CLI commands from Markdown to TOML format and added automatic permission policy merging during setup.

### Bug Fixes

- **Child task checkpoint and agent attribution** (t322): Fixed child tasks skipping the planning checkpoint and agent attribution incorrectly defaulting to "claude" instead of the actual code agent.
- **Test data branch setup failures** (t328): Fixed missing seed file copy in `setup_data_branch()` that caused 7 test failures.
- **Parent task locked after child creation** (t330): Parent tasks are now properly unlocked when child tasks are created, preventing the parent from remaining stuck in a locked state.
- **Skill definition conflicts** (t332): Consolidated Gemini CLI and Codex CLI skill wrappers into a single unified set under `.agents/skills/`, eliminating file conflicts during setup.

### Improvements

- **Rename aiscripts to .aitask-scripts — core** (t326_1): Renamed the `aiscripts/` directory to `.aitask-scripts/` to keep framework internals hidden as a dotfile directory.
- **Rename aiscripts to .aitask-scripts — docs and configs** (t326_2): Updated all skill files, documentation, seed templates, and website content to reference the new `.aitask-scripts/` path.
- **Rename aiscripts to .aitask-scripts — tests and cleanup** (t326_3): Updated all test files, removed the backward-compatibility symlink, and fixed three functional bugs the symlink had been masking.

### Documentation

- **Gemini CLI website documentation** (t131_4): Added Gemini CLI to the installation page, updated the overview to highlight multi-agent support, and updated the about page.
- **OpenCode documentation update** (t319_3): Updated the skills overview, getting started guide, and homepage to document OpenCode's invocation syntax and wrapper layout.
- **Terminal setup workflow** (t327): Moved terminal setup and git authentication documentation into dedicated installation sub-pages for easier discovery.
- **Agent known issues** (t329): Added an installation known-issues page documenting Claude Code and Codex CLI caveats.
- **Remove OpenCode recommendation** (t333): Removed the outdated suggestion to use OpenCode as an alternative for OpenAI models from the installation docs.
- **Homepage code agent copy** (t334): Refined the homepage feature card to describe workflow-oriented agent integration rather than invocation syntax details.

### Maintenance

- **OpenCode release packaging** (t324): Extended the release pipeline to bundle OpenCode command wrappers and plan-mode prerequisite files.
- **Agent instruction seed cleanup** (t331): Trimmed Gemini CLI, Codex CLI, and OpenCode seed files to contain only agent identification, removing duplicated preamble content.

## v0.8.3

### Bug Fixes

- **Exclude Python cache from setup commits** (t309): The `ait setup` framework commit scan no longer accidentally stages `__pycache__` and `.pyc` files.
- **Fix Codex skill YAML frontmatter** (t310): Fixed invalid YAML in the `aitask-explain` skill definition that broke Codex CLI wrapper parsing.
- **Require plan mode for Codex interactive skills** (t311): Added plan mode prerequisites to 14 interactive Codex CLI skill wrappers, preventing runtime failures in non-plan contexts.
- **Add agent attribution to wrap/pickrem/pickweb** (t314): Agent attribution is now recorded for tasks completed via `aitask-wrap`, `aitask-pickrem`, and `aitask-pickweb` workflows.
- **Pre-implementation ownership guard** (t316): Task workflow and pickrem now verify task ownership (status and assigned_to) before starting implementation, preventing accidental work on tasks owned by another user.

### Performance

- **Migrate ait stats to Python** (t222): Rewrote the stats command in Python for better performance, with optional `plotext`-based chart rendering configurable via `ait setup`.

### Documentation

- **Update code agent skill docs** (t130_3): Website documentation now covers multi-agent invocation syntax, distinguishing Claude `/skill` from Codex `$skill` commands.
- **Tool extraction scripts** (t312): Added scripts for extracting Claude Code and OpenCode tool definitions for reference documentation.
- **Refresh tool references** (t313): Updated Codex and Gemini CLI tool description references in `aidocs/`.
- **Document stats plot and setup flow** (t315): Clarified `--plot` usage, missing-dependency warnings, and the setup prompt for enabling plot support.
- **Document Codex continue guidance** (t317): Added explicit continuation guidance to skill docs for Codex CLI's post-implementation flow.

## v0.8.2

### Features

- **Codex CLI skill wrappers** (t130_1): Added 17 Codex CLI skill wrappers with a shared tool mapping file and a layered instructions architecture, enabling aitask skills to work natively with OpenAI's Codex CLI using `$skill-name` syntax.
- **Codex CLI install pipeline** (t130_2): Added end-to-end install pipeline for Codex CLI support, including release packaging, `ait setup` integration, TOML config merging, and a unified marker-based instruction management system (`>>>aitasks`/`<<<aitasks`) for idempotent agent configuration across all supported CLIs.

### Improvements

- **Refactored agent setup** (t308): Extracted agent-specific setup into dedicated methods (`setup_claude_code()`, `setup_codex_cli()`, etc.) with automatic CLI detection, so each agent is only configured when its CLI is installed.

### Tests

- **macOS bash test fixes** (t307): Fixed 7 failing bash tests on macOS, including a real symlink path resolution bug in `ait setup` and stale assertions from recent behavior changes.

## v0.8.1

### Bug Fixes

- **Task creation and locking without git remote** (t305): Task creation and locking now work in repositories without a configured remote. The ID counter operates locally and automatically upgrades to remote-based coordination when a remote is later added.
- **Auto-update version comparison** (t306): Fixed the auto-update check incorrectly suggesting downgrades by replacing string comparison with proper semver ordering.

### Documentation

- **Project root requirement clarity** (t302): Improved documentation and script messaging to clearly explain that `ait setup` and the curl installer must be run from the git repository root directory.

## v0.8.0

### Features

- **No-recurse flag for extract script** (t195_11): Added a `--no-recurse` flag to the code extraction script, allowing single-directory processing without traversing subdirectories.
- **PR contributor metadata fields** (t260_1): Tasks now track pull request URL, contributor name, and contributor email in frontmatter metadata.
- **PR/contributor display in board** (t260_2): The board TUI shows PR links and contributor information for imported tasks.
- **PR import script** (t260_3): New `ait primport` command imports pull requests from GitHub, GitLab, and Bitbucket as structured aitasks.
- **PR review skill** (t260_4): Added a skill to create aitasks directly from pull request reviews.
- **PR close/archive integration** (t260_5): Closing or archiving a PR-originated task now automatically closes the associated pull request.
- **Contributor attribution** (t260_6): PR-originated task commits include contributor attribution from the original pull request author.
- **Dynamic search placeholder** (t260_8): Board search placeholder text updates dynamically based on the active view mode.
- **Code agent wrapper** (t268_1): New `ait codeagent` command provides a unified entry point for invoking any supported AI code agent.
- **Per-user config overrides** (t268_2): Added `*.local.json` support for user-specific configuration that won't be committed to git.
- **Shared config library** (t268_3): New shared config library handles layered configuration loading across all TUI applications.
- **Code agent TUI integration** (t268_5): Board and settings TUIs now use the codeagent wrapper instead of hardcoded agent commands.
- **Settings TUI** (t268_6): New `ait settings` command launches a centralized TUI for managing all configuration — profiles, board settings, models, and more.
- **Implemented-with tracking** (t268_7): Task frontmatter now records which code agent was used for implementation via the `implemented_with` field.
- **Refresh code models skill** (t268_9): New skill that researches the latest AI code agent models and updates model configuration files automatically.
- **View mode filter** (t273): Board now supports All/Git/Implementing view modes to quickly filter tasks by status.
- **Bitbucket Cloud support** (t278): Fixed and validated PR import and close workflows for Bitbucket Cloud repositories.
- **Verified model scores** (t280): The settings TUI model selector now shows verification scores for tested models.
- **User-scoped profiles and revert** (t281): Profiles tab supports user-scoped profiles and a revert button to undo unsaved changes.
- **Profile save confirmation** (t284): Added a confirmation dialog before saving profile changes to prevent accidental overwrites.
- **Mouse click for CycleField** (t286_1, t286_2): CycleField widgets in both settings and board TUIs now respond to mouse clicks for easier interaction.
- **Updated project description** (t296): README now lists all supported AI code agents in the project description.
- **Board settings revert** (t299): Added a revert button to the board settings tab in the settings TUI.

### Bug Fixes

- **Settings TUI navigation fixes** (t272): Fixed tab navigation, model picker display, and configuration layer indicators in the settings TUI.
- **Keyboard hints in settings** (t275): Fixed settings TUI navigation shortcuts and added keyboard hint bars to all tabs.
- **Agent identifier rename** (t276_1, t276_2): Renamed internal agent identifiers from `claude`/`gemini` to `claudecode`/`geminicli` for clarity across scripts, configs, skills, and docs.
- **GitLab cross-repo imports** (t277_1): Fixed `glab api` flag handling and added `--repo` override for importing PRs from other repositories.
- **Cross-repo PR operations** (t277_2): Added `--repo` support to PR close and issue update commands for cross-repo GitLab workflows.
- **Settings refresh crash** (t283): Fixed a DuplicateIds crash that occurred when refreshing the settings TUI.
- **Tab switching shortcuts** (t285): Fixed tab switching keyboard shortcuts and keyboard hint placement in the settings TUI.
- **Missing scripts in whitelist** (t294): Added 5 missing scripts to the seed setup whitelist.
- **PR import interactive mode** (t295): Fixed the draft/commit flow in interactive PR import and improved UX prompts.
- **Issue import finalization** (t298): Fixed task finalization behavior when importing issues interactively.
- **Folded task archival** (t301): Fixed handling of folded tasks during child and transitive archival operations.

### Improvements

- **Board config split** (t268_4): Split board configuration into separate project and user layers for cleaner config management.
- **Profiles tab redesign** (t279): Redesigned the Profiles tab with a selector, groups, and field descriptions for better usability.
- **Settings export/import** (t292): Hardened and finalized the settings TUI export/import functionality.
- **Remove pr-close from dispatcher** (t297): Removed the standalone `pr-close` command, consolidating functionality into the archive workflow.

### Documentation

- **PR import workflow docs** (t260_7): Documented the complete PR import workflow and related commands.
- **Code agent and settings docs** (t268_8): Added documentation for the codeagent wrapper and settings TUI.
- **Parallel task planning guide** (t288): New guide explaining the parallel task planning workflow for complex multi-step tasks.
- **Codeagent wrapper docs** (t290): Updated website documentation with codeagent wrapper references and cross-links.
- **Board filtering docs** (t291): Documented view mode filtering and PR metadata display in board documentation.
- **README license fix** (t293): Removed duplicate LICENSE reference from README.
- **Skills page reorganization** (t300): Documented the refresh-models skill and reorganized the skills documentation page.

### Performance

- **Explain generation optimization** (t195_10): Improved code browser explain generation with commit limiting, cache staleness detection, pre-caching on directory expansion, and a progress timer.

### Maintenance

- **Profile path resolution** (t282): Updated skills to resolve local profile paths from the active profile context variable.

## v0.7.1

### Features

- **Code browser TUI** (t195_1): Added a new code browser TUI application with a two-pane layout for browsing project files alongside syntax-highlighted code.
- **File tree browser** (t195_2): The code browser displays a file tree of git-tracked files, filtering out hidden files and build artifacts.
- **Syntax highlighting** (t195_3): Code viewer automatically detects file languages and renders syntax highlighting with line numbers.
- **Explain data auto-generation** (t195_4): The code browser integrates with the explain data pipeline to display task history and annotations for each line of code.
- **Task annotation overlay** (t195_5): A gutter column shows which tasks modified each line of code, with color-coded task IDs for quick visual reference.
- **Cursor navigation and selection** (t195_6): Added keyboard navigation and text selection with smart viewport scrolling in the code browser.
- **Claude Code explain integration** (t195_7): Select code ranges in the code browser and launch the explain skill directly with context about the selected code.
- **Multi-platform repo fetch library** (t214_1): Built a repository file fetching library supporting GitHub, GitLab, and Bitbucket with automatic platform detection and graceful fallbacks.
- **Board unlock resets assignment** (t248): Unlocking a task in the board now prompts to reset the task status back to "Ready" and clear the assignment.
- **Click-to-select in code browser** (t250): Added mouse support for clicking to move the cursor and click-dragging to select code ranges.
- **Task detail pane** (t251): Added a detail pane showing task and plan content for the task that annotated the current line, with automatic updates as you navigate.
- **Foolproofing task name input** (t253): When creating a task, entering a long description in the name field prompts to use it as the description instead.
- **Binary file support in code browser** (t255_2): The code browser now recognizes binary files and displays their commit history instead of attempting to show unreadable content.
- **Explain cleanup command** (t258_1): Added a cleanup command to remove old explain run directories, keeping only the newest version of each source directory's data.
- **Explain auto-naming** (t258_2): Explain runs are now automatically named based on the source directory for easier organization and cleanup.
- **Updated peripheral scripts** (t258_4): Updated related scripts and documentation to work with the new explain run naming scheme and automatic cleanup.

### Bug Fixes

- **Multi-platform reviewguide import** (t214_3): The review guide import workflow now supports repositories on GitHub, GitLab, and Bitbucket instead of only GitHub.
- **Separate git operations for code and plans** (t239): Fixed workflow to use separate git commands for code changes and plan files, preventing failed commits when task data lives on a separate branch.
- **Eliminated permission prompts for child tasks** (t246): Consolidated file queries to eliminate repeated permission prompts when Claude Code discovers child tasks.
- **Dotfiles visible in code browser** (t252): Fixed the file tree to show git-tracked dotfiles like `.claude/` while still hiding `.git/` and untracked hidden files.
- **Binary file handling in extraction** (t255_1): Fixed the explain data extraction pipeline to detect and skip binary files instead of producing corrupt output.
- **Responsive code browser layout** (t256): Made the code browser layout responsive so all columns remain visible on smaller terminal widths.
- **Simplified explain manager** (t258_3): Removed duplicate directory naming logic from the Python explain manager, now that the shell script handles it.
- **Phantom tasks in board** (t264): Fixed a bug where archived tasks would reappear as corrupted stubs in the board after being moved to the archive.

### Improvements

- **Refactored task workflow skill** (t244): Split the large task-workflow skill into multiple files for better maintainability while keeping the core workflow accessible.

### Documentation

- **Documented setup.sh design** (t214_4): Documented why certain code in setup.sh is intentionally duplicated rather than sourced, making maintenance clearer.
- **Automated latest releases on website** (t243): The website landing page now automatically shows the three latest releases, eliminating manual updates after each release.
- **Reorganized ait help output** (t245): Reorganized the `ait` command help output into logical categories (TUI, Task Management, Integration, Reporting, Tools, Infrastructure) for improved discoverability.
- **Updated task querying docs** (t254): Updated documentation to describe how to query and update existing tasks during implementation.
- **Updated explain skill docs** (t258_5): Updated all documentation to reflect automatic explain run cleanup and the new directory naming convention.
- **Code browser documentation** (t267): Added code browser TUI tutorials and keyboard reference, and reorganized the website to group both board and code browser under a new "TUIs" section.

### Performance

- **Large file viewport windowing** (t195_9): Optimized rendering for large files (2000+ lines) by displaying only a 200-line viewport window, enabling smooth navigation in very large codebases.
- **Optimized board lock refresh** (t261): Lock status now refreshes only when needed (on mount, manual refresh, or after sync) instead of on every board operation. Also added Ctrl+Up/Ctrl+Down shortcuts to move tasks to column top/bottom.
- **Column collapse/expand** (t262): Added column collapse/expand to the board so you can hide columns to reduce clutter, with keyboard shortcut and command palette support.

### Tests

- **Code viewer rendering hardening** (t195_8): Improved handling of edge cases including binary files, very long lines, empty files, and fixed mouse drag selection when scrolled.

### Maintenance

- **Replaced raw ls in skills** (t247): Replaced remaining raw `ls` commands in skills with a structured query script, preventing permission prompts and improving reliability.
- **Verified seed whitelist** (t249): Ensured all scripts referenced by skill workflows are whitelisted in the seed configuration, preventing permission prompts in new installations.

## v0.7.0

### Features

- **Configurable build verification** (t51): Build verification is now configurable via `project_config.yaml`, allowing each project to define custom build/test commands that run automatically during task implementation.
- **Wrap skill reuses Claude plans** (t207): `/aitask-wrap` now detects and reuses existing Claude Code plan files, avoiding duplicate planning when wrapping uncommitted changes.
- **macOS version checks in setup** (t208): `ait setup` now validates tool versions (bash, git, Hugo, etc.) and warns about missing or outdated dependencies on macOS.
- **Remote task execution** (t215): New `/aitask-pickrem` skill enables fully autonomous task implementation in non-interactive environments (CI, SSH, remote servers) with zero user prompts.
- **Remote sync** (t216_1, t216_2, t216_3): New `ait sync` command synchronizes task and plan files with the remote repository. The board TUI supports sync via the `S` keybinding with conflict resolution dialogs.
- **Remote data branch initialization** (t225): `/aitask-pickrem` now automatically initializes the data branch on first run, removing a manual setup step.
- **Claude Code Web workflow** (t227_1, t227_2, t227_3, t227_4, t227_5, t227_6): New `/aitask-pickweb` and `/aitask-web-merge` skills enable task implementation directly in Claude Code Web. Added task locking with board TUI lock/unlock controls and lock-aware picking. Introduced `userconfig.yaml` for per-user settings.
- **Auto-merge for sync conflicts** (t228_1, t228_2, t228_3, t228_4, t228_5): New auto-merge engine intelligently resolves YAML frontmatter conflicts in task files during sync, with field-specific merge rules. Integrated into `ait sync` and the board TUI.
- **Double-click to expand parent tasks** (t229): Double-clicking a collapsed parent task in the board now expands it to show child tasks instead of opening the detail view.
- **AI agent config file detection** (t234): Environment detection now recognizes AI agent configuration directories (`.claude/`, `.gemini/`, `.codex/`, etc.) when scanning projects.
- **Public `ait lock` command** (t238): Exposed task locking as a public CLI command with email auto-detection and bare task-ID shortcut syntax.

### Bug Fixes

- **Labels included in task commits** (t68): Task creation now correctly includes `labels.txt` changes in git commits, fixing cases where label modifications were silently dropped.
- **sed portability on macOS** (t209): Fixed 7 GNU-specific `sed` usages across 4 scripts that caused failures on macOS. Added `sed_inplace()` helper for portable in-place editing.
- **Stats command macOS compatibility** (t211): Fixed `aitask stats` on macOS by replacing 16 GNU `date -d` calls with a portable date wrapper.
- **Test suite macOS portability** (t212): Fixed test portability issues on macOS including whitespace handling and hardcoded paths.
- **Task ownership on Claude Web** (t220): Fixed task claiming on Claude Code Web with structured exit codes, `--force` flag for stale locks, and a diagnostic script.
- **Child task auto-implementation prevented** (t224): Child task creation no longer triggers automatic implementation, preventing unintended workflow execution.
- **`ait git` permission whitelist** (t226): Added `./ait git` to the default permission whitelist so it works without manual approval.
- **README redesign** (t231): Redesigned README with themed logo, badges, emoji section titles, and updated installation instructions.

### Improvements

- **Shortened remote skill name** (t219): Renamed `aitask-pickremote` to `aitask-pickrem` for consistency.
- **Task data branch support** (t221_1, t221_2, t221_3, t221_4, t221_5): Introduced `./ait git` command and `task_git()` shell helper to route task/plan file operations through a dedicated data branch, enabling parallel development workflows. Updated all scripts, the board TUI, skills, and documentation.
- **Shared YAML utilities** (t228_1): Extracted YAML frontmatter parsing from the board TUI into a shared `task_yaml.py` module for reuse by other Python tools.
- **Renamed own script** (t240): Renamed `aitask_own.sh` to `aitask_pick_own.sh` for clearer naming.
- **Optimized profile scanning** (t241): Added `aitask_scan_profiles.sh` helper to optimize how execution profiles are selected during task implementation.

### Documentation

- **Release blog and RSS feed** (t186): Added a blog section with release posts, RSS feed, and automated blog post generation to the documentation site.
- **Redesigned About page** (t187): Redesigned the About page with hero cover, origin story, project stats badges, and contributor profiles.
- **Explore skill file selection docs** (t199): Updated explore skill documentation to cover the new file selection modes.
- **Explain skill file selection docs** (t200): Added file selection documentation to the explain skill page.
- **Project root directory guidance** (t204): Added guidance across 12 skill pages about running Claude from the project root directory.
- **Development dependencies** (t210): Documented ShellCheck and Hugo as development dependencies with platform-specific install instructions.
- **macOS fully supported** (t213): Comprehensive macOS compatibility audit — fixed remaining portability issues and updated docs to mark macOS as fully supported.
- **Workflow cross-references** (t232): Added workflow cross-references to all skill documentation pages and standardized section naming.
- **Apache 2.0 license** (t233): Changed the project license from MIT to Apache License 2.0.
- **Remote execution docs** (t235): Created comprehensive documentation for the `/aitask-pickrem` skill.
- **Claude Web docs** (t236): Created documentation for `/aitask-pickweb` with comparison tables and workflow diagrams.
- **Board lock documentation** (t237): Documented the board's lock/unlock feature including pre-lock workflow and multi-agent coordination guides.
- **Board screenshot images** (t242): Added board SVG screenshots to the documentation site with click-to-zoom functionality.

### Tests

- **Task git and migration tests** (t221_6): Created test suites for the task git helper and data branch migration, verified no regressions across all test suites.
- **Auto-merge unit tests** (t228_5): Added 25 Python unit tests for the auto-merge script covering conflict parsing, merge rules, and body merging.

## v0.6.0

### Features

- **Code explanation skill** (t91): Added the `/aitask-explain` skill for generating code explanations with evolution tracking, including data extraction, processing pipeline, and run management.
- **HTML/CSS environment detection** (t178): Added automatic detection of HTML/CSS projects (including SCSS, Sass, and Less) for review guide matching.
- **File selection skill** (t189): Added a reusable `user-file-select` skill with keyword search, fuzzy name matching, and functionality search for use by other skills.
- **Board auto-refresh** (t193): Added periodic auto-refresh and a settings screen to the board TUI with configurable refresh intervals.
- **Wrap skill** (t196_1): Added the `/aitask-wrap` skill for retroactively documenting uncommitted changes as tracked tasks with implementation plans.

### Bug Fixes

- **Hugo site deployment** (t188): Fixed the documentation site not rebuilding automatically when a new release is published.
- **Internal skill visibility** (t201): Fixed the `user-file-select` skill being incorrectly listed as user-invocable.
- **File selection digit conflict** (t202): Fixed digit input conflicts in user-file-select when selecting files via AskUserQuestion.
- **Gemini CLI batch mode** (t203): Fixed the Gemini CLI tools extraction script launching interactive mode instead of batch mode.
- **Install missing directory** (t205): Fixed installation failure caused by a missing `aireviewguides` directory.
- **Install PATH on macOS** (t206): Fixed `ait` command not being found after curl-pipe installation on macOS due to missing PATH configuration.

### Improvements

- **Explain file selection** (t190): Integrated user-file-select into aitask-explain for better file discovery.
- **Explore area selection** (t191): Integrated user-file-select into aitask-explore for better codebase area selection.

### Documentation

- **Explain runs command** (t192): Added the `explain-runs` command to the ait dispatcher and website documentation.
- **Explain skill docs** (t194): Added skill reference and workflow guide for the aitask-explain skill.
- **Wrap skill docs** (t196_2): Added skill reference page and retroactive tracking workflow guide for aitask-wrap.
- **Wrap usage guide** (t196_3): Added detailed walkthroughs and usage scenarios to the retroactive tracking workflow guide.
- **CLI tool extraction** (t197): Added extraction scripts and reference documentation for Codex CLI and Gemini CLI tools.
- **Settings screen docs** (t198): Added documentation for the board auto-refresh and settings screen features.

## v0.5.0

### Features

- **Review modes infrastructure** (t129_3): Added 9 seed review guide templates and an interactive setup wizard for installing review guides into projects.
- **Code review skill** (t129_4): Added the `/aitask-review` skill for performing structured code reviews with configurable review guides, multiple target selection modes, and automatic task creation from findings.
- **GitLab support** (t136): Added full GitLab support for importing issues as tasks and updating issues with task status, with automatic platform detection from git remotes.
- **Bitbucket support** (t146): Added full Bitbucket support for importing issues as tasks and updating issues with task status.
- **Additional task types** (t162): Added `chore`, `style`, and `test` task types with full support across the CLI, board, stats, and documentation.
- **Review vocabulary files** (t163_1): Added review types and labels vocabulary files for standardized review guide classification.
- **Review guide metadata** (t163_2): Added `reviewtype` and `reviewlabels` metadata fields to all review guide files for better categorization.
- **Review guide scan script** (t163_3): Added a scan script for analyzing review guide metadata completeness and finding similar guides.
- **Review guide classify skill** (t163_4): Added the `/aitask-reviewguide-classify` skill for assigning metadata to review guide files and finding similar existing guides.
- **Review guide merge skill** (t163_5): Added the `/aitask-reviewguide-merge` skill for comparing and merging similar review guides, with both single-pair and batch modes.
- **Review guide import skill** (t169): Added the `/aitask-reviewguide-import` skill for importing external content (files, URLs, or GitHub directories) as review guides.
- **New environment detection** (t175): Added environment detection for C#, Dart, Flutter, iOS, and Swift projects.
- **Hugo documentation site** (t176_1): Created a Hugo documentation website with the Docsy theme for hosting project documentation.
- **Documentation migration** (t176_2): Migrated all existing documentation to the new Hugo website with proper cross-links and navigation.
- **Landing page** (t176_3): Added a branded landing page with feature highlights, quick install instructions, and project logo.
- **Site deployment workflow** (t176_4): Added automated Hugo site deployment to GitHub Pages on release tag pushes.
- **Implementing children visibility** (t180): Parent task cards in the board now show which child tasks are currently being implemented.

### Bug Fixes

- **Internal skill visibility** (t164): Fixed the `/aitask-create2` skill being incorrectly listed as user-invocable when it's an internal-only skill.
- **Folded task issue updates** (t165): Fixed folded tasks with linked issues not getting updated during archival.
- **Setup commit handling** (t167): Fixed framework files not being committed to git during initial project setup.

### Improvements

- **Remove aitask-zipold skill** (t151): Removed the redundant `/aitask-zipold` skill in favor of the `ait zip-old` CLI command.
- **Standardized commit messages** (t157): Standardized commit message prefixes across all scripts and skills to use the `<type>: <description> (tNN)` format.
- **Review skill helper scripts** (t158): Extracted review skill logic into reusable helper scripts for commit fetching and environment detection.
- **Review guides directory structure** (t159): Reorganized review guide files from a flat directory into a categorized tree structure with subdirectories and gitignore-based filtering.
- **Board typing modernization** (t160): Replaced deprecated `typing.List` and `typing.Dict` imports with built-in `list` and `dict` in the board TUI.
- **Remove legacy metadata format** (t168): Removed support for the legacy single-line task metadata format, keeping only YAML frontmatter.
- **Reviewmode to reviewguide rename** (t172_1, t172_2, t172_3, t172_4, t172_5): Renamed all "reviewmode" references to "reviewguide" across directories, scripts, skills, and documentation for consistent terminology.

### Documentation

- **Exploration-driven development guide** (t129_5): Added a workflow guide for exploration-driven development with use cases and a concrete walkthrough.
- **Code review walkthrough** (t129_6): Added a walkthrough and practical tips to the code review workflow guide.
- **Board TUI documentation** (t148): Added comprehensive documentation for the `ait board` TUI covering tutorials, how-to guides, and feature reference.
- **Board docs cross-references** (t161): Added cross-references to board documentation across all relevant doc files.
- **Code review skills documentation** (t171): Added documentation pages for all four code review skills and the code review workflow.
- **Review guide format reference** (t174): Added a reference page documenting the review guide file format, directory structure, and environment detection algorithms.
- **Documentation restructure** (t176_5): Restructured all documentation into Hugo subpages with a new hierarchy, navigation, and getting started guide.
- **Website fixes** (t181): Fixed documentation navigation links, added an overview page, and corrected various website content issues.
- **Task folding workflow** (t182): Added a task consolidation (folding) workflow guide and updated related documentation.
- **Multi-platform references** (t183): Updated documentation to reference GitHub, GitLab, and Bitbucket where multi-platform support exists.
- **Board prerequisites cleanup** (t184): Removed the manual prerequisites section from board documentation since dependencies are handled automatically.
- **Releases workflow** (t185): Added a releases workflow documentation page covering the full release pipeline.

### Performance

- **Post-implementation speedup** (t166): Consolidated post-implementation archival operations into a single script for faster task completion.
- **Task startup improvement** (t173): Consolidated task ownership operations into a single script for faster task startup.

### Maintenance

- **Google style guides** (t179): Added 8 Google style guide review templates for C++, C#, Dart, Go, HTML/CSS, JavaScript, and TypeScript.

## v0.4.0

### Features

- **Auto-bootstrap new projects** (t127): Running `ait setup` in a directory without aitasks now automatically bootstraps the framework, eliminating the need to manually download and run the installer.
- **Interactive codebase exploration** (t129_2): Added `/aitask-explore` skill for investigating problems, exploring code areas, scoping ideas, or reviewing documentation — with guided follow-up questions and automatic task creation.
- **Task deletion in board** (t137): Added a delete action to the board TUI with confirmation prompts, child task detection, and read-only display for completed tasks.
- **Folded task navigation in board** (t142): Folded tasks are now displayed in the board task detail view with read-only navigation to view their contents.
- **Task folding skill** (t143_1): Added `/aitask-fold` skill to identify and merge related tasks into a single task, reducing duplication and organizing work.
- **Archive fallback for task/plan resolution** (t144_2): Task and plan file lookups now search inside tar.gz archives, so references to archived tasks still resolve correctly.
- **Safety-aware archive selection** (t144_3): Rewrote the zip-old selection logic to preserve archived files that are siblings of active parent tasks or dependencies of active tasks.
- **Folded status and folded_into property** (t145): Added a `Folded` status and `folded_into` metadata field so folded tasks are clearly marked and traceable to their target task.
- **Board column customization** (t147): Board columns can now be added, edited, and deleted via a command palette (Ctrl+P) or by clicking column headers, with color selection from an 8-color palette.

### Bug Fixes

- **Missing changelog in help** (t104): Added the `changelog` command to the `ait` help text.
- **Setup file handling fixes** (t128): Fixed `ait setup` to relocate VERSION into `aiscripts/`, remove CHANGELOG.md from installs, and auto-commit framework files.
- **Duplicate task prevention in explore** (t135): The `/aitask-explore` skill now discovers related existing tasks and offers to fold them instead of creating duplicates.
- **Execution profile loss during handoff** (t141): Fixed the execution profile being lost when transitioning from task selection to implementation by adding a profile refresh step.
- **Exit trap corrupting exit codes** (t150): Fixed an EXIT trap in bash scripts that was overwriting the intended exit code, causing `create_new_release.sh` to misreport failures.

### Improvements

- **Shared workflow extraction** (t129_1): Extracted the common implementation workflow (steps 3-9) into a reusable `task-workflow` skill, reducing duplication across skills.
- **Renamed clear-old to zip-old** (t144_1): Renamed the `clear-old` command and script to `zip-old` across the entire codebase for clarity.

### Documentation

- **Windows/WSL install notes** (t106): Added inline Windows/WSL guidance and authentication cross-references to the install documentation.
- **Context monitoring docs** (t107): Documented the context monitoring workflow with a claude-hud recommendation in the workflows guide.
- **README restructure** (t133): Restructured the README from 1155 lines into a concise landing page plus 6 focused documentation files under `docs/`.
- **Windows docs corrections** (t134): Moved authentication section to README, fixed terminal recommendation order, and trimmed outdated known issues.
- **Folded tasks documentation** (t140): Documented the `folded_tasks` frontmatter field, exploration workflow, and parallel exploration patterns.
- **Fold skill documentation** (t143_2): Added complete `/aitask-fold` reference documentation to the skills guide.
- **Post-release archival step** (t149): Added a zip-old step to the release process documentation.

## v0.3.0

### Features

- **Framework updater** (t85_11): Added `ait install` command for updating aitasks to the latest or a specific version, with automatic daily update checks that notify when a newer release is available.
- **Atomic task ID counter** (t108): Task IDs are now assigned from a shared atomic counter on a separate git branch, preventing duplicate IDs when multiple PCs create tasks against the same repo. Tasks are created as local drafts first and finalized with a real ID on commit.
- **Atomic task locking** (t110): Added a lock mechanism that prevents two PCs from picking the same task simultaneously, using compare-and-swap semantics on a separate `aitask-locks` git branch.

### Bug Fixes

- **Git init in setup** (t102): `ait setup` now detects when the project directory is not a git repository and offers to initialize one with an initial commit of framework files.
- **Windows install fix** (t105): Fixed `install.sh` failing silently when piped via `curl | bash` on Windows/WSL by adding TTY detection to all interactive prompts in setup.

### Documentation

- **Typical workflows** (t100): Added a "Typical Workflows" section to README covering idea capture, task decomposition, GitHub issue workflow, parallel development, multi-tab terminal setup, and monitoring during implementation.
- **Draft workflow docs** (t109): Documented the draft/finalize task creation workflow and atomic task ID counter behavior in README.
- **Follow-up task workflow** (t111): Documented how to create follow-up tasks during or after implementation, leveraging Claude Code's full session context.
- **Task locking docs** (t125): Documented the atomic task locking mechanism in the README Development section.

## v0.2.0

### Features

- **Comprehensive README** (t85_10): Added full project documentation covering installation, command reference, Claude Code skills, platform support, and task file format.
- **Terminal compatibility detection** (t89): Added automatic detection of terminal capabilities on Windows/WSL with helpful upgrade suggestions for unsupported terminals.
- **Execution profiles** (t92): Added YAML-based execution profiles for task picking that pre-answer workflow prompts, with built-in "default" and "fast" presets.
- **Centralized task types** (t94): Added "refactor" issue type and moved all task type definitions into a single configuration file for easy customization.
- **Skills as source of truth** (t95): Release workflow now builds distributable skills from `.claude/skills/`, ensuring the repository is the single source of truth.
- **Default Claude Code permissions** (t96): New installations automatically configure Claude Code tool permissions, with interactive merge during `ait setup`.
- **Changelog generation** (t97): Added `aitask-changelog` skill to generate release notes from completed tasks and archived plans, with a shared task utilities library.
- **Board child collapse** (t101): The 'x' shortcut now works when a child card is focused in the task board, collapsing back to the parent task.

### Bug Fixes

- **Board create shortcut** (t93): Fixed the 'n' keyboard shortcut in the task board that failed to launch task creation due to an incorrect script path.
- **Missing documentation type** (t98): Added the "documentation" task type to seed and active task type definitions.

### Documentation

- **CRUD commands and skills** (t99_1): Documented `ait create`, `ait ls`, and `ait update` commands with interactive workflows and batch mode options.
- **Utility commands and skills** (t99_2): Documented `ait setup`, `ait board`, `ait stats`, and `ait clear-old` commands and related skills.
- **Integration commands and changelog skill** (t99_3): Documented `ait issue-import`, `ait issue-update`, `ait changelog` commands and the `/aitask-changelog` skill.
- **Pick skill documentation** (t99_4): Expanded `/aitask-pick` documentation with a full workflow overview and key capability descriptions.
- **Architecture documentation** (t99_5): Added architecture overview, directory layout, and library script reference to the Development section.
- **README consolidation** (t99_6): Merged all documentation snippets into a comprehensive README, growing from 314 to ~720 lines.
- **README corrections** (t103): Added table of contents, fixed section hierarchy, and updated release process documentation.
