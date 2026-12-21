---
Task: t2462_4_docs_frozen_viewer_lifecycle.md
Parent Task: aitasks/t2462_frozen_viewers_open_close_dialog.md
Sibling Tasks: aitasks/t2462/t2462_5_manual_verification_frozen_viewers_open_close_dialog.md
Archived Sibling Plans: aiplans/archived/p2462/p2462_*_*.md
Base branch: main
Output branch: main
plan_verified:
  - claudecode/opus5_5 @ 2026-12-18 13:08
---

# t2462_4 — docs: frozen viewer lifecycle and the `F` dialog

## Context

t2462_1–3 have landed:
- the engine verbs `close` and `census`, and `reopen` restarting an exited viewer in place;
- `q` in a record's own stand-in closing the viewer;
- the `F` frozen-viewers dialog in monitor and minimonitor.

None of it is documented. The `F` dialog appears on no page. The frozenagent `q` row still says "Quit". The freeze-engine command table has no `close` or `census` row. This task writes the current-state user docs. It changes no behaviour.

This plan was extracted from the approved parent plan (`aiplans/p2462_frozen_viewers_open_close_dialog.md`, "Child 4"). It is re-verified here against the shipped code and the siblings' Final Implementation Notes. Two advisory notes were acknowledged at pick time: t2462_2 (the `q` / Ctrl+Q semantics and the fail-closed messages) and t2495 (drop retires the viewer by a pane kill, with a keepalive session). Every fact below was checked against the code.

### Verification findings (what changed vs the extracted plan)

- **Scope addition.** `website/content/docs/development/framework-session.md` (The freeze engine) needs `close` and `census` rows, and the `reopen` row's split between the individual and bulk forms (below). It is the page that owns engine commands, and the lifecycle table links to it. t2495 already rewrote its `drop` row, which stays as is.
- **Individual vs bulk reopen** (`lib/agent_reopen.py`). Only `reopen <id>` (`reopen_one`) restarts an exited viewer in place. `reopen --root <path>` (`reopen_all`) iterates `classify(root)`, which yields only `gone` / `stranded` / `survivor` records, so it leaves exited viewers alone. `tests/test_agent_reopen.py` `test_root_reopen_leaves_exited_viewers_alone` pins this. `ait ide` uses the `--root` form, so it does not restart an exited viewer. F dispatches `reopen <id>` per marked record (`plan_dispatch`), so F's Open does restart one, even when a whole repository is marked. Background maintenance's `reconcile` (`maintenance_pass` → `aitask_frozen.sh reconcile` → `agent_freeze._reconcile_frozen`, `require_dead=True`) also restarts it.
- **Where an opened viewer lands: three cases** (`reopen_one`):
  1. **Exited** (a tracked, dead viewer) — restarted in place, in the same pane, window and session. This is decided before any session is resolved, so `--session` has no effect.
  2. **Stranded** (an untracked viewer left by an earlier open) — adopted where it is. With `--session NAME` it is moved into `NAME`, which must belong to the record's project. Without `--session` it stays in its current session (`test_without_a_session_the_viewer_stays_where_it_is`).
  3. **Closed** (no viewer) — a fresh window, in `--session NAME` when given (and it must belong to the record's project), else the project's own tmux session (`agent_restore._resolve_target_session`, created when missing).

  **F and `ait ide` share one placement rule.** Both pass `--session <the current session>` only for the current project: F through `plan_dispatch`, and `ait ide` through `lib/ide_frozen_offer.sh`, which passes `<session>` for this project and none for the others.
  - A closed viewer of the current project opens in the current session; a stranded one is adopted and moved into it.
  - A closed viewer of another project opens in that project's own session; a stranded one is adopted where it is.
  - They differ only on exited viewers. F dispatches `reopen <id>`, which restarts them in place. `ait ide` runs `reopen --root`, which recovers closed and stranded viewers and leaves exited ones alone.

  The docs state this once, as one closed / stranded / exited rule (owner: monitor reference step 1, with the `ait ide` column covered by the workflow table, step 7). Steps 6 and 7 must not contradict it.
- **Ctrl+Q.** Textual's hidden priority Ctrl+Q runs the same Quit action, so it also closes a stand-in (`frozenagent_app.action_quit`). Ctrl+C stays copy.
- **What `q` shows, in three kinds** (`frozenagent_app.action_quit` / `_quit_route` / `_poll_close`):
  1. **On dispatch, a header note only** — `Closing viewer — record kept…` (`_set_note`, no toast). Usually the pane dies before anything else is shown.
  2. **Header note plus toast** (`_set_note` + `notify`):
     - the three "stay" refusals, which keep the viewer open: `tmux could not be read — not closing`, `could not read the session store — not closing; try <key> again`, `record is <state> — a restore is in progress`;
     - every settled `close_verdict` outcome, via `_finish`.
  3. **Toast only** — `close in flight — wait for it to finish`, when `q` is pressed again during a close. The header keeps the dispatch note.
- **Which minimonitor a close removes** (`agent_frozen_ops.close_minimonitor` + `_is_managed_minimonitor`; occupancy from `monitor_core.classify_window_panes` / `pane_is_helper`).
  - **What it removes:** the framework's own companion, meaning a live pane started exactly as `ait minimonitor` that carries a live `minimonitor` marker or none yet (still booting).
  - **When it keeps it** (`kept:other_agents`): when, apart from the closed viewer, the window still holds any **dead pane** or any **non-helper pane**. A non-helper is a live agent, another frozen viewer, a shell, or any other pane. Helpers never keep it: shadows and scratchpads bound to an agent, live-marked monitors and minimonitors, and companion processes.
  - **What it never kills:** a hand-started minimonitor (run from a shell) or a full monitor. Afterwards only a minimonitor closes itself, under its solitude rule (`MiniMonitorApp._check_auto_close`; minimonitor reference `#closing-when-it-is-alone`). `MonitorApp` has no equivalent, so a monitor left in the window stays open.
  - **What else the close takes:** the shadow and scratchpad panes bound to the closed viewer (`helper_panes.kill_bound_helpers`, after the viewer kill). Drop does the same in both its forms (`agent_freeze.py` ~1853 and ~2087, `DropHelperSweepTests`).
  - **What happens to scratchpad contents** (scratchpad reference `#storage` / `#autosave-timing`). A task pad keeps its last saved notes, and its pane starts a best-effort final save as tmux closes it. An unsaved pad (`minimonitor_app.action_open_scratchpad` gives one to an agent with no task) writes nothing, so its contents are lost. The docs never promise more than "a task's saved notes".

  The owner paragraph (step 1) carries this rule in full. Every other page uses the short form "its minimonitor closes too unless a pane other than shadows, scratchpads and monitors is left in the window", plus a link.
- **Close result lines** (`agent_freeze`):
  - `CLOSED:<id>|<pane>|minimonitor:<verdict>` or `CLOSED:<id>|already_gone`;
  - `CLOSE_SKIPPED:<id>|…` (`already_closed`, `state:<s>`);
  - `CLOSE_REFUSED:<id>|<reason>`, where `<reason>` is one of `in_flight` (an operation holds the record), `not_tracked_pane` (`--expect-pane` does not match), or `restore_survivor…` (an earlier restore's agent is still running; `_standin_preflight`, `test_a_restore_survivor_is_refused`);
  - `CLOSE_FAILED:<id>|…`;
  - `CLOSE_ABORTED:<id>|raced`: the record changed under the lease (a nonce mismatch at the final store write).

  `_CLOSE_FAILURE_PREFIXES` = FAILED / REFUSED / ABORTED, and any of them makes the exit status 1.
- **`q` outcome notes** (`agent_sessions.close_verdict`):
  - `Closing viewer — record kept…`, then `viewer closed — record kept` (usually never seen, because the pane dies);
  - warnings such as `record now tracks another viewer (…) — not closed` and `close did not complete (refused or failed) — record unchanged`;
  - `viewer closed but its location was not recorded — reopen from F or run close again`.
- **`F` dialog facts** (`monitor/frozen_fleet_dialog.py`, `monitor_shared.AgentMarksMixin`):
  - Rows: one header per repository, with counts (`open · exited · closed`, plus `stranded` / `survivor` / `unreadable` when non-zero). Each record row has three lines: kind + short id + window, the task title, and the viewer state.
  - Keys: Space mark, Enter details, `a` all (toggles), `o` open, `c` close, `r` reload, `q` / Esc back. With nothing marked, `o` / `c` warn `Nothing marked — Space marks a row`.
  - States, as `KIND_MEANING` describes them:
    - open;
    - exited (the window is still there, and Open restarts it in place);
    - closed (Open brings it back);
    - stranded (from an earlier failed open; Open adopts it, and Close skips it);
    - survivor (an agent an earlier restore left running; it cannot be marked).
  - Selectable: records in registered, healthy repositories, plus every record of THIS app's own project. Never a survivor (`root_actionable` / `record_selectable`).
  - Session rule: see "Where an opened viewer lands" above. F passes `--session` only for its own project, and exited, stranded and closed viewers each land differently.
  - Open needs no confirmation. Close asks `Close <n> viewer(s)?`, with the body text from `close_confirmation()`, and warns when a selected viewer is in this TUI's window.
  - The outcome toast has a headline `Opened|Closed k/n viewer(s)`, then one line per project:
    - `N opened|closed`;
    - `N not yet moved`;
    - `N outcome unknown (…)`;
    - `N no longer frozen (…)`;
    - `N record no longer exists`;
    - `skipped …`.
    When the poll gives up it adds `Stopped watching after the time limit.`
  - Other notices:
    - `No frozen agents`;
    - `Could not list frozen agents: <why>`;
    - `The frozen agents dialog is already open`;
    - `A frozen-viewer batch is still running — wait for its report`;
    - `Nothing to open|close: <reasons>`.
  - Monitor footer label `Frozen`; minimonitor hint `F:frozen`; full help entry "Frozen viewers".
- **Minimonitor on open.** Open starts the companion through `maybe_spawn_minimonitor`, the normal launch path, so the existing "When one opens" gates apply (`auto_spawn: false` means none). On close, see "Which minimonitor a close removes" above.
- **Exited viewer.** F shows `exited` right away. F's Open, or `aitask_frozen.sh reopen <id>`, restarts it in place. Otherwise the monitors' background maintenance (every 10 minutes) restarts it. `ait ide` and `reopen --root` do not.

## Implementation

Write current-state prose only (`aidocs/framework/documentation_conventions.md`), at each page's reader level (`aitasks/metadata/doc_update_guide.md`). Each fact has one owner page; other pages link to it.

1. **`website/content/docs/tuis/monitor/reference.md`** — owner of the dialog reference.
   - Pane Interaction table: add an `F` row: "Open the [frozen viewers dialog](#frozen-viewers-dialog-f)".
   - New section `### Frozen viewers dialog (F)`, placed after `### Harvest (h)`. It is shared by both apps, the way the harvest section is. Subsections:
     - rows and states, as a state table;
     - keys;
     - which records can be marked;
     - where Open puts a viewer: a three-row table (exited / stranded / closed), as in "Where an opened viewer lands" and "F and `ait ide` share one placement rule". It also says the minimonitor is started through the normal launch path, linking to minimonitor reference `#when-one-opens`;
     - what Close removes. **This paragraph is the owner wording; the full occupancy rule lives only here.** It says:
       - the viewer pane, and the shadow and scratchpad panes bound to it. A task's scratchpad keeps what it last saved, plus a best-effort final save as its pane closes. An unsaved pad (an agent with no task) loses its contents. Link to scratchpad reference `#storage` and `#autosave-timing`;
       - the window's framework-started minimonitor, including one still starting, unless the window still holds a dead pane or a pane that is not a helper. Helpers are shadows and scratchpads bound to an agent, and monitors or minimonitors. A pane that is not a helper is a live agent, another frozen viewer, a shell, or anything else;
       - a minimonitor started by hand, or a full monitor, is never closed by F or `q`. Afterwards only a minimonitor applies its own solitude rule and closes itself once it is alone (link to minimonitor reference `#closing-when-it-is-alone`). A monitor has no such rule and stays open.

       Then the confirmation text, noting that its "unless another agent shares its window" wording is the short form of this rule;
     - the outcome report and notices.
2. **`website/content/docs/tuis/monitor/how-to.md`**
   - New `### How to Close and Reopen Frozen Viewers`, after "How to Freeze an Agent Instead of Parking It". It is a short numbered procedure: F, mark, `o` / `c`, confirm, read the report. It links to the reference section.
   - Add one sentence to the freeze how-to pointing to it.
3. **`website/content/docs/tuis/minimonitor/reference.md`**
   - Keyboard table: add an `F` row linking to monitor's `#frozen-viewers-dialog-f`.
   - Lifecycle → "When one opens": add "opening a frozen agent's viewer from **F**" to the route list.
   - "Closing when its agent exits": add one sentence. When a viewer is closed by **F** or by `q` in the viewer, its minimonitor closes too, unless a pane other than shadows, scratchpads and monitors is left in the window. Link to the monitor reference's close paragraph for the full rule. "Closing when it is alone" covers any minimonitor left behind.
4. **`website/content/docs/tuis/minimonitor/how-to.md`**: in "How to Freeze the Agent You Are Done With", add a bullet: "**F** lists every frozen agent and opens or closes their viewers", linking to the monitor how-to and reference.
5. **`website/content/docs/tuis/frozenagent/reference.md`**
   - Keybindings `q` row: "Close this viewer in the record's own pane; quit elsewhere". The note says: the record is kept and F's Open brings it back; it quits in list mode, in a record opened from the list, and in a viewer the record does not track; Ctrl+Q does the same.
   - Add the `ctrl+c` row's existing "stays copy" wording, unchanged.
   - New `### Closing a viewer` subsection under "States shown", with two parts:
     - a lead sentence: on dispatch the header reads `Closing viewer — record kept…`, a header note only and no toast; usually the viewer is gone before anything else shows;
     - a table of the messages that set the header **and** show a toast: the three "stay" refusals (the viewer stays open) and the settled `close_verdict` outcomes;
     - a closing sentence: pressing `q` again while a close runs shows only a warning toast, `close in flight — wait for it to finish`, and the header keeps the dispatch note.
6. **`website/content/docs/tuis/frozenagent/how-to.md`**: new `## Close a viewer and open it again`, before "Drop a frozen record". It covers:
   - `q` in the stand-in closes the viewer and keeps the record. Its bound shadow and scratchpad close with it. Its minimonitor closes too, unless a pane other than shadows, scratchpads and monitors is left in the window (link to the monitor reference's close paragraph). Also add one sentence to the existing "Your scratchpad stays where it was" paragraph:
     - closing the viewer closes its scratchpad;
     - a task's saved notes stay, and **o** in a minimonitor beside the reopened viewer opens them again;
     - an unsaved pad (an agent with no task) loses what was typed in it;
     - link to scratchpad reference `#storage`;
   - opening it again from F;
   - when `q` just quits;
   - Ctrl+C copies, never quits;
   - a viewer whose process died shows `exited` in F. F's Open restarts it in place, or the monitors' background maintenance does within about 10 minutes. `ait ide` recovers closed and stranded viewers but not an exited one, because its window is still there (link to the workflow lifecycle table).

   In "Drop a frozen record", keep t2495's paragraph. Add "Closing (above) keeps the record; dropping deletes it."
7. **`website/content/docs/workflows/freeze-and-restore-agents.md`**: new `## A viewer's lifecycle` section after "Freeze an agent and bring it back". It holds the lifecycle table, with columns Event | Viewer | Its minimonitor | Record, and these rows:

   | Event | Viewer | Its minimonitor | Record |
   |---|---|---|---|
   | Open a closed viewer (F → `o`, or `ait ide`) | a new window: in the current session for the current project's records, else in the record's project's own session | started the normal way, so `auto_spawn: false` means none | kept frozen; location set |
   | Open a stranded viewer (F → `o`, or `ait ide`) | adopted; moved into the current session for the current project's records, else left where it is | started the normal way when its window has none | kept frozen; location set |
   | Close (F → `c`) | closed, with its bound shadow and scratchpad | closes too, unless a pane other than shadows, scratchpads and monitors is left in the window | kept frozen; no location |
   | `q` in the viewer | closed | same as Close | kept frozen; no location |
   | The viewer process dies | stays as a dead pane; F shows `exited` | stays | kept frozen. F's Open restarts it in place, in the same pane, otherwise background maintenance does. `ait ide` leaves it alone |
   | Drop (`k`) | its pane is killed, with its bound shadow and scratchpad; the window's other panes stay | closes itself when left alone | deleted with its capture |

   One sentence directly under the table, which stays contiguous, states the shared rule: F and `ait ide` place viewers the same way and differ only on exited viewers. A second sentence covers scratchpads: wherever this table closes a scratchpad, the saved notes of a task pad stay, but an unsaved pad loses its contents. It links to scratchpad reference `#storage`.

   The minimonitor cells link to the monitor reference's close paragraph and to minimonitor `#closing-when-it-is-alone`; they do not restate the rule. Each row links to its owner page. Also add one line to "When something goes wrong": an `exited` viewer comes back with F's Open, not with `ait ide`.
8. **`website/content/docs/development/framework-session.md`** (The freeze engine table):
   - Add a `close <id> [--expect-pane %N]` / `close <id> <id>...` / `close --root <path>` row. It closes the viewer, its bound shadows and scratchpads, and the window's framework-started minimonitor. The minimonitor stays when a dead pane or a pane that is not a helper remains; the row links to the monitor reference's close paragraph. The record stays `frozen` with no location and its capture kept. `--expect-pane` refuses unless the record still tracks exactly that pane. It holds an `_ait_close_*` keepalive session when the viewer is the server's last pane. Result lines:
     - `CLOSED:<id>|…`, `CLOSE_SKIPPED:<id>|…`: success, exit 0;
     - `CLOSE_REFUSED:<id>|<reason>`, with the reasons listed separately: `in_flight`, `not_tracked_pane`, `restore_survivor…`;
     - `CLOSE_FAILED:<id>|…`;
     - `CLOSE_ABORTED:<id>|raced`: the record changed while the close held it, and nothing was written. Any of the last three makes the exit status 1.
   - Add a `census --root <path>` / `census --all-roots` row: read-only, every frozen record with its viewer's state (`open` / `exited` / `gone` / `stranded` / `survivor`); the F dialog's data source.
   - Rewrite the `reopen` text to distinguish the two forms:
     - `reopen <id>` restarts an `exited` viewer in place, adopts a stranded one, or creates a closed one in a new window;
     - `reopen --root <path>` covers only that project's closed and stranded viewers and leaves exited ones alone.

     Extend the `--session NAME` sentence below the table: it places a new window and moves an adopted viewer, and it has no effect on an in-place restart. Without it, an adopted viewer stays in its current session and a new window goes into the project's own session.
   - Leave the `drop` row untouched (t2495).
9. **`.aitask-scripts/monitor/minimonitor_keys.py`** (keep the `KEY_HELP` citations in step): replace the `frozen_fleet` entry's `# Source: t2462_3 — …` comment with `# Source: website/content/docs/tuis/monitor/reference.md — "Frozen viewers dialog (F)"; monitor how-to.md — "How to Close and Reopen Frozen Viewers"`. Comment only; the `HelpEntry` text stays as is (it already matches the docs).

### Post-phase (risk mitigations)

1. [claims_audit] After writing, re-read every new or changed sentence against the code paths cited in "Verification findings" (`frozen_fleet_dialog.py`, `monitor_shared.py`, `frozenagent_app._quit_route` / `action_quit`, `agent_sessions.close_verdict`, `aitask_frozen.sh` usage, `agent_freeze` close result lines, `agent_reopen.reopen_one` / `reopen_all`, `agent_frozen_ops.close_minimonitor`). Specifically grep the new prose for three claims:
   - any claim that `ait ide` / `reopen --root` restarts an exited viewer — there must be none;
   - any unqualified "unless another agent shares the window" or "only when nothing else remains" in new prose — none may remain outside the quoted confirmation text;
   - any session-placement claim that does not distinguish exited / stranded / closed, or that makes F and `ait ide` differ on anything but exited viewers;
   - `Closing viewer — record kept…` described as a toast — it is a header note only;
   - any scratchpad promise beyond "a task's saved notes" (an unsaved pad loses its contents);
   - any claim that a monitor (as opposed to a minimonitor) closes itself when alone;
   - the lifecycle table rendered as one contiguous Markdown table (check the built HTML has one `<table>` there). Correct any claim the code does not support. Record the audit in the Final Implementation Notes.

## Plan review concerns (round 1, all verified and addressed)

| Concern | Verified against | Addressed in |
|---|---|---|
| Reopen: individual vs bulk | `agent_reopen.reopen_all` → `classify` (no `tracked`); `test_root_reopen_leaves_exited_viewers_alone` | findings; steps 6, 7, 8 |
| Session placement: three cases | `reopen_one` order (exited → stranded → fresh); `test_without_a_session_the_viewer_stays_where_it_is` | findings; steps 1, 7, 8 |
| Minimonitor retention | `close_minimonitor` `kept:other_agents` for another frozen viewer or a dead pane; tests at `test_agent_frozen_ops.py` ~1683 / ~1710; minimonitor solitude rule | findings; one owner paragraph in step 1, linked from steps 3, 6, 7 |
| `CLOSE_ABORTED:<id>\|raced` | `agent_freeze.py:2285`, `_CLOSE_FAILURE_PREFIXES` | step 8 |
| `close in flight` is a toast only | `frozenagent_app.action_quit` first branch | findings; step 5 |

## Plan review concerns (round 2, all verified and addressed)

| Concern | Verified against | Addressed in |
|---|---|---|
| Minimonitor retention overcorrected | `close_minimonitor`: kept for any dead pane, or for a non-helper by `classify_window_panes` / `pane_is_helper`; `_is_managed_minimonitor` accepts a booting companion with no marker | findings; the full rule in step 1, a short form plus link in steps 3, 6, 7, 8. Also added: close kills the viewer's bound helpers (`kill_bound_helpers`) |
| `ait ide` recovery contradicted between steps 6 and 7 | `reopen_all` adopts stranded viewers; `lib/ide_frozen_offer.sh` passes `--session` for this project only | findings ("F and `ait ide` share one placement rule"); steps 6, 7 |
| `CLOSE_REFUSED` reasons | `restore_survivor` from `_standin_preflight` (`test_a_restore_survivor_is_refused`); the reasons are alternatives | findings; step 8 |
| Header-only dispatch note | `frozenagent_app.py:1340` `_set_note` with no `notify` | findings; step 5 |

## Plan review concerns (round 3, all verified and addressed)

| Concern | Verified against | Addressed in |
|---|---|---|
| Scratchpad persistence overpromised | scratchpad reference `#storage` ("An unsaved pad writes nothing at all") and `#autosave-timing` (best-effort save on pane close) | findings; steps 1, 6, 7 — "a task's saved notes", unsaved pads lose their contents, with links |
| Solitude auto-close attributed to the monitor (round 4) | `_check_auto_close` exists only in `minimonitor_app.py`; none in `monitor_app.py` / `monitor_shared.py` | findings; step 1; claims_audit grep |
| The Drop row misses the helper sweep; the table was split | `agent_freeze.py` ~1853 / ~2087 `kill_bound_helpers`; `DropHelperSweepTests` (tests/test_agent_freeze.py:4172) | step 7: Drop row qualified, explanatory sentences moved below the table |

## Verification

- `cd website && python3 check_links.py --build`, which must pass. Every new anchor (`#frozen-viewers-dialog-f`, `#how-to-close-and-reopen-frozen-viewers`, `#close-a-viewer-and-open-it-again`, `#a-viewers-lifecycle`, `#closing-a-viewer`) must resolve.
- `cd website && hugo build --gc --minify`.
- `python3 -m pytest tests/test_minimonitor_key_hints_modes.py -q` should be unaffected, because the change is comment-only.
- `bash tests/test_shortcuts_registry_coverage.sh`.
- Step 8 documentation review (doc-review procedure) over the changed pages.

## Step 9 (Post-Implementation)

Follow the normal Step 9: review, commit (docs as `documentation: … (t2462_4)`, plan via `aitask_task_commit.sh`), archive. Work stays on the current branch (main) with no worktree. The parent stays open until t2462_5, the manual-verification sibling, is archived.

## Risk

### Code-health risk: low
None identified.

### Goal-achievement risk: low
- Doc claims could drift from the shipped behaviour, for example a message string, a selectability rule or the maintenance timing. · severity: low · → mitigation: inline post-phase claims_audit

### Planned mitigations
- timing: post-phase | name: claims_audit | type: documentation | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: goal-achievement — doc claims drifting from shipped behaviour | desc: re-read every new or changed doc sentence against the cited code paths and fix unsupported claims

## Post-Review Changes

### Change Request 1 (2026-12-21)
- **Requested by user:** seven review concerns, all verified against the code and all valid.
- **Changes made (one resolution per item):**
  1. Fixed, frozenagent how-to step 1 and reference "Closing a viewer". "No confirmation because nothing is deleted" is replaced by the exact guarantee: the record and capture are kept; bound shadow and scratchpad close; a task pad keeps its saved notes; an unsaved pad (no task) loses its content. The how-to tells the reader to copy it before pressing **q**.
  2. Fixed, monitor how-to step 3. The in-window warning text is shared, but only a minimonitor can close as a result: a monitor stays open (`close_minimonitor` never kills a monitor, and `MonitorApp` has no solitude rule).
  3. Fixed, monitor how-to step 4. The report gives counts per project, with a reason where one is known. Unresolved viewers show as `not yet moved`, and pressing **F** again checks them.
  4. Fixed, monitor reference Keys. `The frozen agents dialog is already open` appears only while the census is still being read (the `_fleet_offering` guard in `monitor_shared.action_frozen_fleet`). Once the modal is up, `F` does not reach the app action.
  5. Fixed, monitor reference Rows. A project that cannot be marked shows its reason and `not selectable` instead of counts. The window name sits on line 3 only for an agent with a task; a taskless agent shows it on line 1.
  6. Fixed, monitor reference placement table. The window takes the recorded name, or the name with `-2`, `-3`, … when another window in the session holds it (`agent_reopen._final_name` → `unique_window_name`). This applies to both new windows and adopted viewers.
  7. Fixed, framework-session `reopen --root` row. A restore-survivor record is listed but never acted on: it gets `REOPEN_FAILED:` naming the pane, counts in the `REOPEN_ALL:` total, and makes the exit status 1 (`reopen_all` / `_survivor_line`).
- **Files affected:**
  - `website/content/docs/tuis/frozenagent/how-to.md` and `reference.md`;
  - `website/content/docs/tuis/monitor/how-to.md` and `reference.md`;
  - `website/content/docs/development/framework-session.md`.

### Change Request 2 (2026-12-21)
- **Requested by user:** the Rows sentence about projects that cannot be marked was too broad.
- **Changes made:** fixed in the monitor reference Rows section. The reason plus `not selectable` replaces the counts only for a project that is itself ineligible (`_FleetRootRow.lines`, `actionable=False`). An eligible project whose records are all survivors or unreadable keeps its counts and shows no mark box.
- **Files affected:** `website/content/docs/tuis/monitor/reference.md`

## Final Implementation Notes
- **Actual work done:** current-state docs for the frozen-viewer lifecycle and the `F` dialog, across eight pages, plus one source comment.
  - `tuis/monitor/reference.md` owns the dialog: an `F` key row and a new `### Frozen viewers dialog (F)` section. Its subsections are Rows, Keys, What can be marked, Where Open puts a viewer, What Close removes (the single owner of the occupancy rule), and The report.
  - `tuis/monitor/how-to.md`: a new `### How to Close and Reopen Frozen Viewers` and a pointer from the freeze how-to.
  - `tuis/minimonitor/reference.md`: an `F` key row, the F route in "When one opens", and a short-form sentence plus link in "Closing when its agent exits".
  - `tuis/minimonitor/how-to.md`: an F bullet.
  - `tuis/frozenagent/reference.md`: the `q` row rewritten, and a new `### Closing a viewer` with the header-only dispatch note, a table of the header-plus-toast messages (every `close_verdict` outcome plus the three stay refusals), and the toast-only in-flight note.
  - `tuis/frozenagent/how-to.md`: a new `## Close a viewer and open it again` (including the exited-viewer paragraph), scratchpad caveats in "Your scratchpad stays where it was", and "Closing keeps the record; dropping deletes it" in Drop.
  - `workflows/freeze-and-restore-agents.md`: a new `## A viewer's lifecycle` (one contiguous six-row table, then the shared-rule, scratchpad and link sentences), plus a "When something goes wrong" bullet for exited viewers.
  - `development/framework-session.md`: `reopen` split into `<id>` and `--root` rows; new `close` and `census` rows; the `--session` paragraph rewritten; a `close` result-line table; the summary-line sentence now lists six forms (it adds `REOPEN_ALL:` and `CENSUS_COUNT:`); the exit-status exceptions now include `census`.
  - `.aitask-scripts/monitor/minimonitor_keys.py`: the `frozen_fleet` HelpEntry `# Source:` comment now cites the doc sections.
- **Deviations from plan:** two fixes beyond the plan on `framework-session.md`, found when verifying the page's existing sentences against `aitask_frozen.sh` and `agent_reopen.py`:
  - the stale "Four forms end with a summary line" sentence, which missed `reopen --root` → `REOPEN_ALL:` and `census` → `CENSUS_COUNT:`;
  - the exit-status note, where `census` also exits 1 only when the store is unreadable.

  The review rounds also added these, all verified against the code:
  - window-name suffixes (`-2`, `-3`, …);
  - restore survivors under `reopen --root`;
  - the timing of the `already open` notice;
  - row rendering for ineligible and empty projects.
- **Issues encountered:** two rounds of user review concerns (8 items), all valid and fixed; see Post-Review Changes. The concurrent sessions' uncommitted edits to `agent_freeze.py`, `agent_frozen_ops.py`, `agent_reopen.py`, `agent_restore.py`, `frozen_fleet_dialog.py` and `monitor_core.py` were inspected. They are import moves to `lib/session_pane_options.py` plus a colour change, and change no documented behaviour. They are not part of this commit.
- **Key decisions:**
  - Each fact has one owner. The full minimonitor-on-close rule lives only in the monitor reference's "What Close removes"; every other page carries a short form plus a link.
  - Background-maintenance timing ("within about 10 minutes") is stated only for an open monitor or minimonitor.
  - Claims audit (post-phase mitigation, run inline): every grep in the plan's list came back clean.
    - No claim that `ait ide` or `reopen --root` restarts an exited viewer.
    - No unqualified "shares the window" outside the quoted confirmation text.
    - Placement always distinguishes exited, stranded and closed.
    - `Closing viewer — record kept…` is called a header note with no notification.
    - Scratchpad claims are limited to a task's saved notes; an unsaved pad loses its contents.
    - No monitor self-closes.
    - The built HTML shows one `<table>` with 7 `<tr>` under `#a-viewers-lifecycle`.
- **Documentation review:** guide `aitasks/metadata/doc_update_guide.md`, three rounds, all 8 pages `current`, 0 open findings.
  - `development/framework-session.md` (advanced): level=ok prose=ok reader=not-run(not-beginner) claims=ok
  - `tuis/frozenagent/how-to.md` (intermediate): level=ok prose=ok reader=not-run(not-beginner) claims=ok
  - `tuis/frozenagent/reference.md` (advanced): level=ok prose=ok reader=not-run(not-beginner) claims=ok
  - `tuis/minimonitor/how-to.md` (intermediate): level=ok prose=ok reader=not-run(not-beginner) claims=ok
  - `tuis/minimonitor/reference.md` (advanced): level=ok prose=ok reader=not-run(not-beginner) claims=ok
  - `tuis/monitor/how-to.md` (intermediate): level=ok prose=ok reader=not-run(not-beginner) claims=ok
  - `tuis/monitor/reference.md` (advanced): level=ok prose=ok reader=not-run(not-beginner) claims=ok
  - `workflows/freeze-and-restore-agents.md` (intermediate): level=findings:1 prose=ok reader=not-run(not-beginner) claims=ok.
    - Finding: the lifecycle table is an event-to-result table, a kind the guide keeps off intermediate pages.
    - Disposition: left as is. The task specifies this table on this page; it holds no status lines, exit codes or internal paths; it mirrors the page's existing Live/Parked/Frozen table; and it links each rule to the advanced monitor reference.
  - Prose fixes applied in round 1:
    - the full state list trimmed in the monitor how-to;
    - maintenance timing tied to an open monitor or minimonitor, with links to `#background-maintenance`.
- **Upstream defects identified:** None
- **Notes for sibling tasks:** for t2462_5 (manual verification), the docs now state these as checkable behaviour:
  - the monitor reference's "Where Open puts a viewer" table (exited → in place; stranded → adopted and moved only for the current project; closed → a new window in the current session for the current project, else the project's own session, with a `-N` suffix on a name collision);
  - "What Close removes" (when a minimonitor stays; a monitor never closes; an unsaved scratchpad loses its text);
  - every `q` message in `frozenagent/reference.md#closing-a-viewer`;
  - `ait ide` leaving `exited` viewers alone.

  Any mismatch found in manual verification is a doc or code defect against those anchors.
