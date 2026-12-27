---
Task: t1343_3_minimonitor_overlap_mark.md
Parent Task: aitasks/t1343_parallel_agent_file_conflict_advisory.md
Sibling Tasks: aitasks/t1343/t1343_4_manual_verification_parallel_agent_file_conflict_advisory.md, aitasks/t1343/t1343_6_use_observed_edits_to_refine_overlap_warnings.md
Archived Sibling Plans: aiplans/archived/p1343/p1343_1_claim_store_and_scan.md, aiplans/archived/p1343/p1343_2_plan_file_list_workflow.md, aiplans/archived/p1343/p1343_5_status_server_overlap_results.md
Base branch: main
Output branch: main
plan_verified:
  - claudecode/opus5_6 @ 2026-12-24 15:17
  - claudecode/opus5_6 @ 2026-12-27 12:46
---

# t1343_3: Minimonitor overlap mark and detail view

## Context

Many agents edit one shared checkout. t1343_1 added a scan that compares the files each running task declared, t1343_2 made plans record those lists, and t1343_5 (landed 2026-12-25) made the shared status server compute the overlaps once for all clients. Nothing shows them yet. This task draws the result on every minimonitor agent card. It is advisory: nothing here blocks, sends keys, changes a task or stops an agent.

This task contains no scan, checkout lookup or snapshot code. The levels, the named peer and `+N` are defined in the docstring of `lib/claims_overlap.py`, the only code that applies them.

After this task come t1343_4 (manual verification) and t1343_6 (use observed edits to refine the levels). t1343_6 owns every change to how a level is chosen.

## What the check of 2026-12-27 changed

The approach and the look approved on 2026-12-24 are unchanged. These points did not match today's code:

| Point | Old plan | Now |
|---|---|---|
| Key hint band | `O:overlap` gives 29 rows at width 15, "exactly its limit" | Measured: the band then renders 34 rows on a 30-row screen and covers other parts. Single spaces on the `k`/`n`/`e`/`o` line buy the row back: 28 rows at width 15, 10 at width 40 |
| 12-cell name floor | A mark on the name line keeps it | It no longer does. t2602's loop mark used the last spare cells, so the widest row would keep 10. On such a row the status drops its elapsed time (`PROMPT 240m` becomes `PROMPT`), as the width budget's own rule 3 says |
| Project key | Ask with the project the title was read from | Ask with this tick's raw session mapping. `_strict_root_for_snap` returns a resolved path, which would miss the server's key behind a symlink. The resolved form is used only for comparing |
| Pinned card built before the session is mapped | Not covered | Record the project the title was really read from (`_root_for_snap`, fallback included), or the card would show `?` for its whole life |
| A session changes project during a refresh | Not covered | The mapping is read before several awaits and the panes after them, so a new pane could get the old project's title and mark. On the pinned card that title would stay for good. In shared-server mode the mapping in memory is read again right after the capture |
| Pane resized while the mark stays the same | "Corrected at the next refresh" | Not true for a pinned card without a phase line: nothing that the repaint check compares would change. The width now belongs to that comparison |
| Detail view: "session is live" | Expected from the server | The answer has no such field. The view says `agent open here` when this minimonitor sees an agent on that task, and nothing otherwise |
| Detail view: expired scan | Shows its reason | `overlap_detail` answers `unavailable` both for an expired scan and for no answer. One message covers both |
| Session bar counter | Not stated | The bar is off by default (`tmux.minimonitor.session_bar`), so most users see only the cards |
| Orange | Not chosen | `#d75f00`. CSS dark orange has a contrast of 1.19 on the orange background of a focused card, so the mark would disappear there. `#d75f00` has 1.94; yellow has 1.82 and red 2.05 |

**What users will see today.** The live scan of 2026-12-27 lists 15 tasks and all of them are unknown: 13 have no list and 2 changed their plan after approval. No card would show arrows or a blank yet. Approvals do hold during implementation: t2638's approved plan matched its committed version until notes were added. Old leftover tasks do not block "clear"; live tasks that are still planning do.

## The mark

| Shown | Meaning |
|---|---|
| nothing | The scan confirmed no declared overlap |
| dim `?` | Unknown: no fresh scan, no approved list, an undeclared peer, or only a possible (proposed) overlap |
| yellow `⇄ t2510_4` | Low: 1 shared file |
| orange `⇄⇄ t2631+1` | Medium: 2 or 3 shared files, or a shared directory |
| red `⇄⇄⇄ t2602+2` | High: 4 or more shared files |

```text
★ ● ◆2 ≈ pick-1343_3  Active
  Minimonitor overlap mark
  ◕ IMPLEMENT · 3/5     ⇄⇄⇄ t2602+2
```

### Fitting one line (34 cells in the list, 36 on the pinned card)

The mark ends at the right edge, at least 2 cells after the text. Steps, in order, until it fits:

1. Shorten the gate summary (`3/5 pass` to `3/5`). This keeps every count.
2. Drop `+N`.
3. Drop the task ID. An ID is shown whole or not at all, never cut.
4. Keep one coloured `⇄` instead of two or three.
5. Shorten the phase word, through `_gate_phase_parts`. The gate counts stay longest.

An empty space means "confirmed clear", so an overlap or a `?` must never disappear for lack of room. When nothing else fits, the mark alone is kept.

- **No phase line** (for example a newly picked task): the mark goes at the right end of the last title line, and the title is shortened. No row is ever added.
- **No title and no phase line** (the task file cannot be read): the mark goes at the right end of the name line.
  - List card: one coloured `⇄` or a dim `?` after the status, 2 cells. When that leaves the name fewer than 12 cells, the status drops its elapsed time.
  - Pinned card: the last name line, with the same fitting steps. The name is shortened if needed.
- **Mismatch:** a mark is drawn only when the agent's current project **and** task are the ones the card shows. Otherwise it is `?`. The pinned card keeps its original name and title through a rename or a project change, so the new agent's overlap would otherwise appear beside the old title.
- **No mark** on parked, frozen and `other` list cards, on a frozen pinned card, and where neither the window nor the card names a task.
- **Pinned card, two special cases.** A parked followed agent is still captured and keeps its live phase line, so it keeps its mark. A pinned card that names a task but whose window is no longer an agent window shows `?`.
- **Narrow panes:** the right edge uses the smaller of the configured and the actual pane width. After a resize the line can wrap until the next refresh, about 3 s, which then draws it for the new width. Lines without a mark stay as they are; t2007 owns their width.

## Files to change

- `.aitask-scripts/monitor/claims_dialog.py` (new)
- `.aitask-scripts/monitor/minimonitor_app.py`
- `.aitask-scripts/monitor/minimonitor_keys.py`
- `.aitask-scripts/monitor/monitor_shared.py`
- `tests/test_minimonitor_claims_mark.py` (new)
- `tests/test_minimonitor_row_budget.py`
- `tests/test_minimonitor_gate_phase_row.py`
- `tests/test_mark_glyphs_single_source.py`
- `tests/tools/regen_font_coverage.py`
- `tests/data/font_coverage.json`
- `website/content/docs/tuis/minimonitor/_index.md`
- `website/content/docs/tuis/minimonitor/how-to.md`
- `website/content/docs/tuis/minimonitor/reference.md`

## Implementation

The monitor files were clean on 2026-12-27 and no running task names them. Check `git status` again right before the first edit. t2584_4 is running and will edit `reference.md` of the minimonitor docs, so check that page again right before step 6 and commit only this task's lines. If a file is dirty, stop and ask.

1. **Check how `⇄` renders.**
   - The three installed terminals (foot, ghostty, alacritty) use JetBrainsMono Nerd Font, which lacks the symbol. Fontconfig falls back to Noto Sans Mono CJK, whose symbols can be two cells wide. `cell_len("⇄⇄⇄")` is 3, so the layout arithmetic is right, but the drawn arrows could overlap or be cut.
   - Print `⇄`, `⇄⇄`, `⇄⇄⇄ t2602+2` and `★` in each terminal at its normal size, take a screenshot and inspect it. This briefly opens windows on the desktop.
   - If three in a row are not clearly readable, stop and show the user the screenshots before building on them.
   - Record the result with the other glyph evidence: add `0x21C4` to `regen_font_coverage.py`, regenerate the manifest, and add a test that it is uncovered but not emoji-capable, like `★`.

2. **Symbols, `monitor_shared.py`.**
   - One table with the arrows and style of each level, and `claim_mark(overlap) -> ClaimMark(style, forms)`. `forms` runs from widest to narrowest (`⇄⇄⇄ t2602+2`, `⇄⇄⇄ t2602`, `⇄⇄⇄`, `⇄`). `None` gives a dim `?`, `clear` gives no forms.
   - `format_pane_status(..., elapsed=True)`: with `False` the badge has no time. The default output does not change.
   - A legend block in `agent_line_legend()`, built from the same table.

3. **Cards and bar, `minimonitor_app.py`.**
   - Pass `overlaps=True` to `build_monitor_client`.
   - **Mapping check after the capture.** Right after `capture_all_async` returned snapshots, and before `_project_snapshots` (which reads the same mapping), read `monitor.get_session_to_project_mapping()` again. Do this only when the client's mode is `SERVER` or `REPLAY`: there it is a memory read of the same state as the snapshots, with no await in between. In local mode the same call can run tmux, so it is skipped. Whenever the result differs, publish it through `update_session_mapping` and `_set_session_root_map`, as at the start of the refresh. **That includes an empty mapping:** it means the projects are no longer known, so the marks must become `?`. Keeping the old mapping would show a blank, meaning "clear", from a result that no longer belongs to a known project. The helper sits next to `_set_session_root_map` in `monitor_shared.py`. Nothing else is added: no generation tracking, server change or tmux call. A server frame that is itself inconsistent belongs to t2646. `ait monitor` reads in the same order and is not changed here; it shows no overlaps, and its titles are right again at the next refresh.
   - **One map per refresh.** Right after `_pane_completion` is computed, fill `self._claim_marks` (pane id to `Overlap` or `None` for unknown; a pane without a mark is absent). It asks `overlap_for(root, task)` once per live agent with a task. The cards, the pinned card and the bar all read this map, so they cannot disagree. The map is a class-level empty default, because several tests build the app with `__new__`. The method is looked up with `getattr`, like `add_update_listener`, so test monitors without it draw no marks; a test with the real `MonitorClient` pins that it is called.
   - **Which project and task.** `root` is `self._session_root_map.get(session)`, the mapping that this refresh also gave to the title cache, after the check above. The shown task is `get_task_id_for_pane`, which the title uses. The answer is unknown when the session is not mapped, or when `pane_still_holds_task` says that the window now names another task. Do not add cache invalidation: `update_session_mapping` already clears titles when a project changes.
   - **Pinned card.** When the panel is built, record the pane, the project (`_root_for_snap`) and the task ID of its title. From then on the map entry of that pane needs the current mapped project (compared in resolved form) and the current task to match the record. Do not change the card's existing rename behaviour.
   - **Joining.** One pure function joins a line and a `ClaimMark` by the steps above. `format_gate_phase_markup` and `format_phase_markup` use it, and so do the title and name lines. Without a mark the output is byte-identical to today's. On a list card the mark must first close the `[dim]` span that `_title_row` leaves open. On the pinned card the mark is added to the last line of the `Content`, never by parsing user text.
   - **Repaint of the pinned card.** Add two values to `_refresh_own_live_state`'s comparison: the mark's data (level, peer, `+N`, or unknown) and the effective width. Do not compare the finished `Content`: its equality ignores colour, so a lone `⇄` going from yellow to red would count as unchanged. List cards need nothing extra, because their text is rebuilt and compared at every refresh. Also update the "ONLY things this panel refreshes" text in `_own_card_text`.
   - **Session bar:** `N⇄` when N is above zero, in the colour of the highest level, straight after the agent count: `multi: 4s · 32a 2⇄ 3 awaiting …`. The bar is one row of 38 cells and busy ones already reach about 70. In single-session mode the session name is shortened when needed so that the name, the count and the counter fit together. With no overlap the bar text is unchanged.
   - Update the width budget comment block.

4. **Detail view, `claims_dialog.py`, key `O`.** Follow `PlainWordsDialog` and `action_show_plain_words`: exclusive worker, never cover another dialog, close on the bound key. Send one `overlap_detail` request. It is answered from memory, so no scan starts.

   **Identity.** Read the project from `await get_session_to_project_mapping_async()`, as the raw string of the session's entry. Do not use `project_root_of`: in local mode it runs tmux on the UI loop when the 10 s session cache has expired, and a worker does not prevent that. An unmapped session is declined, never replaced by this minimonitor's own project. Each read takes the mapping first and then pane and task without another await, so the three belong together. The pane lookup uses `confirmed_only=False`, because a refresh in flight withdraws the confirmation and would look like a changed agent; the view never acts on the pane.

   Before sending anything, compare the followed pane's current task (`_current_task_id`) and project with what the pinned card shows. When they differ, say so, name both with their projects, and list no peers. When the answer arrives, read project, pane and task again in the same way. If any changed, show only that the agent changed and the details are unknown.

   Otherwise show:
   - the state in words. For clear, "No declared overlap", never "safe";
   - each overlapping task with its phase, `agent open here` when this minimonitor sees an agent on that task in the same project, and its shared paths. The answer holds at most 200 per peer. When there are more, the heading says "Partial list: 200 of 201 shared files" and the list ends with "1 more not shown";
   - possible overlaps, from the `proposed` entries, with the same limits;
   - the tasks with no approved list, when the reason names them (`peer_unapproved:<ids>`);
   - the time of the scan.

   Other answers: `unavailable` says that there is no current scan result or the status server did not answer, and to press the key again in a moment. `recording` says that details are not part of a recording. The dialog never scans by itself.

   Put the reasons into plain words (`own_no_declaration`, `own_…approval_unverified`, `peer_unapproved`, `proposed_overlap`, `not_listed`, `scan_…`) and show the raw reason for a new one. Render everything as plain `Content`, never markup.

5. **Key table, `minimonitor_keys.py`.** Add `O:overlap` to the `c`/`p`/`w` line, change the `k`/`n`/`e`/`o` line to single spaces, add a help entry, and extend the measurements in the comment.

6. **Docs.** Follow `aitasks/metadata/doc_update_guide.md`.
   - Reference: the `O` row, the mark table, the pinned card, list cards and session bar.
   - How-to: how to read the mark and what to do about it. `_index.md`: one line.
   - State these limits: most cards show `?` at first, because one live task without an approved list prevents "clear"; the mark shows declared intent, not edits; adding notes to an approved plan turns it back to `?`; it covers this machine's checkout only; the level counts files, not how risky the edits are; the detail view lists at most 200 files per task.
   - Also state: an expired mark turns to `?` at the next screen refresh, so up to about 3 s after the 30 s limit, and a `refresh_seconds` above about 10 s makes `?` more frequent. A status server that was already running needs `ait monitor --restart-server` once; until then each minimonitor scans for itself.
   - The page's screenshot stays valid: its recipe expects text only. It shows no mark until someone refreshes it with `/aitask-docs-screenshots`; that is not part of this task.

7. **Tell t1343_4.** Its checklist still names `w`, `~` and a "clear mark". Send it a note with the new key, symbols and expected results.

## Verification

- `tests/test_minimonitor_claims_mark.py`, on rendered text:
  - every state and level, the named peer, `+N`, and an unknown level shown as `?`;
  - two projects that use the same task ID do not mix, also when the session moves from project A task 42 to project B task 42 while a detail request is waiting: the dialog shows neither project's peers. The same for a changed task and a changed followed pane;
  - the pinned card's pane moves from project A task 42 to project B task 42 and B's result has already arrived: the card shows `?` beside A's title, the counter leaves it out, and `O` opened afterwards lists no peers. Moving back shows A's result again;
  - a pinned card built while its session was unmapped shows the real mark once the session maps to the same project;
  - a project behind a symlink gets its mark;
  - **a session changes project during a refresh.** Shared mode, real `StatusServer` and `MonitorClient`: hold the refresh after its first mapping read, move the session from project A task 42 to project B task 42, then let it capture. The list card shows B's title with B's result in that same refresh, and a pinned card first built in it shows and records B. The local monitor's mapping is never asked. The control without the check must show A's title;
  - **the last mapping is lost during a refresh.** Same setup, but the state received during the capture still holds the pane and its fresh result, with no mapped session. The list card and the pinned card show `?` and the bar has no counter, once with a held clear result and once with an overlap. When the mapping returns, the next refresh shows the result again. The control that ignores an empty mapping must fail. The test feeds this state to the client directly instead of provoking the server fault, so it stays valid after t2646;
  - in local mode the refresh skips that check: synchronous session discovery is patched to raise and is never called;
  - **one running app, 40 to 30 to 40 columns**, with an unchanged overlap, no phase line and a short title, one refresh after each resize: on both cards the mark is visible at the right edge of the same line and the row count is unchanged. The control without the width in the comparison must fail on the pinned card;
  - at a width with room for one arrow only, a change from low to high repaints the colour;
  - **`O` in local mode** with the session cache expired before the request and again before the answer: synchronous discovery is patched to raise and is never called, and the dialog lists the peers. The control with `project_root_of` must fail;
  - `O` pressed while a refresh is in flight does not report a changed agent;
  - a peer with 201 shared files is shown as partial with the omitted count, and one with 200 is not;
  - missing task metadata, on both card types: a confirmed overlap still shows `⇄`, unknown still shows `?`, and no row is added;
  - a window renamed between two tasks that overlap with different peers shows `?` on both card types, and the dialog lists neither task's peers;
  - a pinned task card whose window stops being an agent window shows `?`, and a frozen one shows nothing;
  - a clear card turns `?` when its result expires and no new one arrives;
  - a full session in shared mode, with the real `MonitorClient`, asks for overlaps, does not import `file_claims` and starts no process for them;
  - bar counter, cards and pinned card agree;
  - the dialog shows a path containing `[/]` and `|` literally.
- **Fitting:** every phase, gate summary and mark at budgets 0 to 40. The line never exceeds its budget, an ID is never cut, and an overlap or `?` is never lost at a budget of 1 or more.
- **Name floor** (`test_minimonitor_row_budget.py`): the widest list row with a mark on the name line keeps at least 12 cells of the name.
- **Key hints:** the rendered band is at most 29 rows at width 15 and exactly 10 at width 40. The control without the single-space change must fail.
- **Composited screen** at width 40: the same number of rows with and without a mark, on both cards. In a pane narrower than configured: never more rows than without a mark. The orange mark is visible on a focused card.
- **Composited session bar** at width 40, in multi-session and single-session mode, with a long session name and the awaiting, idle, done, parked, frozen, desync and control-state terms all present: the counter is visible.
- `bash tests/run_all_python_tests.sh`, then `python3 check_links.py --build` in `website/`.
- By hand, in a scratch project: two tasks approved on the same file both show `⇄` with each other's ID, and `O` names the file.
- Finish with task-workflow **Step 9 (Post-Implementation)**.

## Risk

### Code-health risk: low
- Every card's phase line passes through a new joining function. Output without a mark must stay byte-identical · severity: low · → mitigation: none
- A refresh can now publish the session mapping twice. Only in shared mode, from memory, and only when it changed · severity: low · → mitigation: none

### Goal-achievement risk: medium
- `⇄` comes from a fallback font and may draw badly three in a row. Step 1 checks this first · severity: medium · → mitigation: none
- Most cards will show `?` until more tasks carry approved lists: 15 of 15 today. Users may learn to ignore the mark · severity: medium · → mitigation: measure_unknown_overlap_marks
- An empty space means "clear", so a missing mark would mislead. Absent results read as `?`, and the fitting tests forbid losing a mark · severity: medium · → mitigation: none

### Planned mitigations
- timing: after | name: measure_unknown_overlap_marks | type: chore | priority: medium | effort: low | inline_risk: high | added_complexity: medium | addresses: most cards show `?` until more tasks carry approved lists | desc: After about a week of use, count how often minimonitor cards show `?` and why (no list, notes added to an approved plan, peers still planning), then recommend whether to relax a rule or leave it. | created: t2650

## Post-Review Changes

### Change Request 1 (2026-12-27 22:05)
- **Requested by user:** four concerns, all marked blocking: `O` can show a renamed agent's old task; the mark wraps on a card without a title at widths 16 and 17; two dialog texts name causes that the scan cannot know; the colour test fails with `NO_COLOR=1`.
- **Changes made:** all four were confirmed first (the first two reproduced on the unfixed code) and fixed:
  1. `O` could list a renamed agent's old task, because the app's snapshot is older than the client's state until the next refresh. In a subscribed mode `_read_followed` now takes the pane's session, category and window name from the client (`get_pane`, memory only) before asking and again when the answer arrives. A missing pane or one that is no longer an agent counts as no followed agent. In-process nothing changed, because a fresh read would run tmux there.
  2. On a card without a readable title the mark wrapped to a second row at widths 16 and 17. The name row now has a hard budget: an empty name's gap goes, then the status is cut.
  3. Dialog texts named causes that the scan cannot know. All reasons were checked, not only the two reported: `approval_unverified`, `proposed_overlap`, `peer_unapproved`, `section_changed` and `absent` were reworded, and a test builds the counterexamples with a real scan.
  4. The colour test failed with `NO_COLOR=1`. `ScreenTests.setUp` now isolates the environment.
- **Files affected:** `minimonitor_app.py`, `monitor_shared.py` (`reads_shared_state`, legend), `claims_dialog.py`, `tests/test_minimonitor_claims_mark.py`, `website/content/docs/tuis/minimonitor/reference.md`
- **Concern resolutions:** 3 fixed, also on the reference page (the `?` row and the details list); 2 fixed, the reference page now says that a very narrow pane shortens the status; 1 and 4 fixed, no documentation affected.

## Final Implementation Notes

- **Actual work done:** Every live agent card in minimonitor, and the pinned card, ends its last line with the overlap mark: nothing (confirmed clear), dim `?` (unknown), `⇄` yellow, `⇄⇄` orange, `⇄⇄⇄` red, with the peer's task ID and `+N`. `O` opens the details, the session bar counts the overlapping agents, and the key hints, key help, legend and docs cover all of it. The symbols live in one table in `monitor_shared.py` (`CLAIM_LEVELS`, `claim_mark`), the fitting in one pure function in `minimonitor_app.py` (`fit_claim`), the wording in `claims_dialog.py`. `_compute_claim_marks` fills one map per refresh that cards, pinned card and bar all read. `_recheck_session_roots` publishes the mapping again right after the capture, in server and replay mode only, an empty mapping included.
- **Deviations from plan:**
  - The docs do not say that a `refresh_seconds` above about 10 s makes `?` more frequent. The plan asked for it, but it is wrong: the client's fallback scan and the server's publishing (`OVERLAP_PUBLISH_ABOVE`) both run on their own 1 s loops, so the refresh interval does not make a result older.
  - The docs also say that a file added during the work (`ait claims add`) turns an empty mark into `?`, which the plan did not mention.
  - `tests/test_minimonitor_gate_phase_row.py` was listed but not changed. The fitting tests are in `tests/test_minimonitor_claims_mark.py`, next to the function's other tests.
- **Files added during implementation:** `website/content/docs/commands/claims.md` (its page said that nothing warns about an overlap; it now points to minimonitor for running agents)
- **Issues encountered:**
  - `Content` equality ignores colour, so the pinned card compares the mark's data and the effective width, never the finished text.
  - A first version of the mapping check skipped an empty mapping. An empty mapping means that the projects are no longer known, so it must be published: otherwise a card keeps showing "clear" for a project nobody can name.
  - One mutant (the check running in local mode) survived until the test let the session cache expire in the middle of a refresh.
  - A live check must not redirect a TUI's stderr: Textual draws there.
- **Key decisions:**
  - Unknown is always drawn, because an empty space means "confirmed clear". A mark is therefore the last thing a narrow line gives up.
  - The overlap is asked with the raw project root of the session mapping, which is how the server keys its results. The resolved form is only compared.
  - The pinned card records the project and task that its title was read from. Any difference later shows `?`, and `O` then lists no peers.
- **Verification:** 50 tests in the new module with in-file negative controls; 27 mutants in scratch copies, all caught; live check with a real minimonitor on a private tmux server, with the shared server (overlap after 5 s, `?` 15 s after a plan change, no mark 16 s after re-approval) and without it (5 s, 24 s, 20 s); full Python suite, run before change request 1: 16,339 passed, 6 skipped, 4 failed. The 4 failures are in `tests/test_edit_observations.py` and not from this task: another session changed `lib/edit_observations.py` and, six minutes later, that test, and the run read the state in between. The module passes in the shared checkout afterwards (55 of 55) and on `HEAD` plus only this task's files (39 of 39). After change request 1: 6,500 passed in every test module that touches the changed code, the two live minimonitor modules (10 passed) and the live check again in both modes; the full suite was not repeated.
- **Documentation review:** `commands/claims.md`, `tuis/minimonitor/_index.md`, `how-to.md` and `reference.md`: level ok, prose ok, reader not-run (none is at beginner level), claims ok, no unresolved findings. The review removed the wrong `refresh_seconds` statement and corrected six imprecise sentences on the reference page. After change request 1 the reference page was reviewed again and the claims of the other three were checked again.
- **Upstream defects identified:** None. (The server frame that can be inconsistent with its own mapping was already tracked as t2646.)
- **Notes for sibling tasks:**
  - t1343_4 (manual verification): the key is `O`, unknown is a dim `?`, and there is no clear mark. The bar needs `tmux.minimonitor.session_bar: true`. A server that was already running needs `ait monitor --restart-server`.
  - t1343_6 (observed edits): levels are chosen only in `lib/claims_overlap.py`. A new level needs one row in `CLAIM_LEVELS`; until then a level this version does not know shows as `?`. The marks compare the whole plan, so notes added to an approved plan turn them to `?`.
  - Editing an approved plan during implementation, also for notes, ends its approval. Keep notes outside the plan until Step 8.
