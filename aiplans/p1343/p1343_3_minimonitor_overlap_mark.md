---
Task: t1343_3_minimonitor_overlap_mark.md
Parent Task: aitasks/t1343_parallel_agent_file_conflict_advisory.md
Sibling Tasks: aitasks/t1343/t1343_4_manual_verification_parallel_agent_file_conflict_advisory.md, aitasks/t1343/t1343_5_status_server_overlap_results.md
Archived Sibling Plans: aiplans/archived/p1343/p1343_1_claim_store_and_scan.md, aiplans/archived/p1343/p1343_2_plan_file_list_workflow.md
Base branch: main
Output branch: main
plan_verified:
  - claudecode/opus5_6 @ 2026-12-24 15:17
---

# t1343_3: Minimonitor overlap mark and detail view

## Context

Many agents edit one shared checkout. t1343_1 added a scan that compares the files each running task declared, and t1343_2 made plans record those lists. This work shows the result on every minimonitor agent card. It is advisory: nothing here blocks, sends keys, changes a task or stops an agent.

About 90 minimonitors run at once. The earlier plan had each of them find its checkout, watch the scan file and compete to refresh it. The user asked for the opposite: **the shared status server does the work once and every minimonitor only draws the result**, as with the frozen-agent badges.

Read first: `aidocs/framework/monitor_status_protocol.md` ("Shared jobs", "Frozen-agent badges"), `aidocs/framework/file_claims.md`, `aiplans/p1343_parallel_agent_file_conflict_advisory.md`.

## Where this fits

Split on 2026-12-24. Order: t1343_5 (server, protocol, client, local fallback) → **t1343_3 (this task)** → t1343_4 (manual verification). **Do not start before t1343_5 has landed**, and read its archived plan first: the client calls used below come from it. If its load measurement missed a limit, the user decides before this task starts.

This task contains no scan, checkout lookup or snapshot code. It replaces the plan of 2026-12-18 (row 1 mark, `·` and `~`, key `w`, own snapshot reader).

## Architecture

```text
 file_claims.cached_scan        one per checkout, every 15-20 s
        |                       (shared snapshot + lock, unchanged)
 OverlapService                 lib/claims_overlap.py, the only implementation
        |
        +-- status server ------ "overlaps" in snapshot/delta ---> 90 minimonitors
        |                  \---- "overlap_detail" on O ----------> the one that asked
        |
        +-- a minimonitor's own client, only while no capable server covers it
```

### Overlap rules

This is the complete calculation contract. `claims_overlap.py` is the only code that applies it.

- **State** comes from the scan's `TASK:` verdict. `overlap` gives a level and `clear` gives clear. Everything else is unknown: any other verdict, a task the scan does not list, a scan that is not `SCAN:ok`, and a result that is not current.
- **Current** means `0 <= now - generated < 30` seconds.
- **What counts:** only `PAIR:` lines marked `approved` that name the task. `proposed` pairs never raise a level; they appear only in the detail view. A path shared with several peers counts once.
- **Level** is the number of distinct shared paths over all peers:

  | Level | Shared paths |
  |---|---|
  | `low` | 1 file |
  | `medium` | 2 or 3, or any shared directory |
  | `high` | 4 or more |

  A shared directory counts as one path and gives at least `medium`.
- **Named peer:** the one sharing the most distinct paths with this task. A tie goes to the lowest task ID, compared as numbers (parent, then child), so it does not flicker.
- **`more`** is the number of other peers with at least one approved shared path.
- **An `overlap` verdict without a matching approved pair** is contradictory and gives unknown.
- **The thresholds are measured.** Over 90 days of commits, among tasks that landed within 6 h of another task and shared a file with it, 33% shared 1 file, 37% shared 2 or 3, and 30% shared 4 or more.

### Compared with the frozen-agent badges

| Point | Badges | Overlaps |
|---|---|---|
| Runs | After each tick's commit | On its own 1 s timer, because a scan has its own 15 s rhythm |
| Attached to | A pane record | A project root and task ID, in one top-level member. One entry serves every pane and survives a pane change |
| Stale results | Undated, so the server must erase them before a new first subscriber | Each result carries its scan time, so it expires by itself after a pause, restart or hang. No erase step is needed |

**Trade-offs**

- A new dependency: if the server is up but its scans fail, every card shows `?`. Clients do not scan for themselves then, because 90 of them would repeat the same failure.
- A running server keeps its old code. Until `ait monitor --restart-server`, new minimonitors use the local fallback, which works but costs more.
- The mark can appear one server tick later than with a direct read, about 3 s.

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

The levels, the named peer and `+N` follow "Overlap rules" in the Architecture section. This part only draws them.

### Fitting one line (34 cells in the list, 36 on the pinned card)

The mark ends at the right edge, at least 2 cells after the text. Steps, in order, until it fits:

1. Shorten the gate summary (`3/5 pass` to `3/5`). This keeps every count.
2. Drop `+N`.
3. Drop the task ID. An ID is shown whole or not at all, never cut.
4. Keep one coloured `⇄` instead of two or three.
5. Shorten the phase word. Its glyph and the gate counts stay.

Step 5 is the one exception to "the phase comes first". An empty space means "confirmed clear", so an overlap or a `?` must never disappear for lack of room. Below about 8 usable cells the mark alone is kept.

- **No phase line** (for example a newly picked task): the mark goes at the right end of the last title line, and the title is shortened. No row is ever added.
- **No title and no phase line** (the task file cannot be read, for example while it is being moved): the mark goes at the right end of the name line.
  - On a list card it is one coloured `⇄` or a dim `?` after the status. That costs 2 cells, so the widest row keeps exactly the 12-cell name floor.
  - On the pinned card it uses the last name line and the same fitting steps. The name is shortened if needed.
- **Mismatch:** a mark is drawn only when the agent's current project **and** task are the ones the card shows. Otherwise it is `?`. The pinned card keeps its original name and title through a rename or a project change, so the new agent's overlap would otherwise appear beside the old title.
- **No mark** only on parked, frozen and `other` cards, and on agents where neither the window nor the card names a task. A live card with a task is therefore blank only when the scan confirmed it clear.
- **Narrow panes:** the right edge uses the smaller of the configured and the actual pane width. Otherwise a padded line would wrap in a pane narrower than configured.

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

Before the first edit, check `git status` on the three existing monitor files and look for in-flight plans that name them. t2602 has landed since this plan was first written, so re-read the code it touched. t2624 works in this area and had no plan yet. If any of the files is dirty, stop and ask.

1. **Check how `⇄` renders.**
   - Neither JetBrainsMono nor CaskaydiaMono Nerd Font has it. On this machine fontconfig falls back to Noto Sans Mono CJK, whose symbols can be two cells wide. `cell_len("⇄⇄⇄")` is 3, so the layout arithmetic is right, but the drawn arrows could overlap or be cut.
   - Print `⇄`, `⇄⇄`, `⇄⇄⇄ t2602+2` and `★` in foot, ghostty and alacritty with the user's font at normal size, take a screenshot of each and inspect it. This briefly opens windows on the desktop.
   - If three in a row are not clearly readable, stop and show the user the screenshots before building on them.
   - Record the result with the other glyph evidence: add `21C4` to `regen_font_coverage.py`, regenerate the manifest, and add a test that it is uncovered but not emoji-capable, like `★`.

2. **Symbols, `monitor_shared.py`.** Add one table for the level styles and `claim_mark_forms(mark)`, which returns the forms from widest to narrowest. Add a legend block to `agent_line_legend()` built from the same table.

3. **Cards and bar, `minimonitor_app.py`.**
   - In `_refresh_data`, after the capture, ask `overlap_for()` once per live agent with a task and store the answers in `self._claim_marks` (pane id to mark). The cards, the pinned card and the bar all read this map, so they cannot disagree. The minimonitor passes its opt-in when it builds the client and contains no scan code.
   - The map is a class-level empty default, because several tests build the app with `__new__`.
   - **List cards:** ask with the project the title was read from in this same refresh, and compare the cached task ID behind the title using `pane_still_holds_task`. The title cache already clears when a session's project changes. Do not add other cache invalidation.
   - **Pinned card:** when the panel is built, record the project its title was read from and the task ID of its name and title. A mark or the `O` dialog needs the pane's current strict project and current task to match both. An unknown current project never matches. Do not change the card's existing rename behaviour.
   - Add one pure function that joins a phase line and a mark by the steps above. Both cards use it, on top of `_gate_phase_parts` and `_phase_head`. With no mark the output is byte-identical to today's.
   - Add the mark to `_refresh_own_live_state`'s change comparison, and update the "only things this panel refreshes" text in `_own_card_text`.
   - Session bar: `N⇄` when N is above zero, in the colour of the highest level. The bar is one row of 38 cells and busy ones already reach about 70, so the counter goes straight after the agent count: `multi: 4s · 32a 2⇄ 3 awaiting …`. In single-session mode the session name is shortened when needed so that the name, the count and the counter fit together. The later terms are cut at the right edge as today. With no overlap the bar text is unchanged.
   - Update the width budget comment block.

4. **Detail view, `claims_dialog.py`, key `O`.** Follow `PlainWordsDialog` and `action_show_plain_words`: exclusive worker, never cover another dialog, close on the bound key. Send one `overlap_detail` request. It is answered from memory, so no scan starts. 

   **Identity:** the request is tied to the followed pane, its project root and its task ID. When the answer arrives, read all three again from the current state. If any differs, or the answer names another project or task, show no peers, only that the agent changed and the details are unknown. Otherwise show:
   - the state in words. For clear, "No declared overlap", never "safe";
   - each overlapping task with its phase, whether its session is live, and its shared paths. The server sends at most 200 per peer. When there are more, the peer's heading says "Partial list: 200 of 201 shared files" and the list ends with "1 more not shown". The same applies to possible overlaps;
   - possible overlaps, from the proposed pairs;
   - tasks with no approved list;
   - the time of the scan. An expired scan shows only the unknown state and its reason;
   - "The status server did not answer" if the request fails. It never scans by itself then.

   Before sending anything, apply the pinned card's own check. When the project or task differs from what the card shows, say so and name both, project included. Do not list any peers.

   Put the scan's reasons into plain words and fall back to the raw reason for a new one. Render all paths as plain `Content`, never markup.

5. **Key table, `minimonitor_keys.py`.** Add `O:overlap` to the `c`/`p`/`w` line with a help entry. By estimate the hint band reaches 29 rows at width 15, exactly its limit, and stays at 10 rows at width 40. Measure it in the rendered app and update the comment.

6. **Docs.**
   - Reference: the `O` row, the mark table, the pinned card, list cards and session bar.
   - How-to: how to read the mark and what to do about it. `_index.md`: one line.
   - State these limits: most cards show `?` at first, because one undeclared live peer prevents "clear"; the mark shows declared intent, not edits; adding notes to an approved plan turns it back to `?`; it covers this machine's checkout only; the level counts files, not how risky the edits are; the detail view lists at most 200 files per task.
   - Also state: an expired mark turns to `?` at the next screen refresh, so up to about 3 s after the 30 s limit, and a `refresh_seconds` above about 10 s makes `?` more frequent.

7. **Tell t1343_4.** Its checklist still names `w`, `~` and the name-floor check. Send it a note with the new key, symbols and expected results.

## Verification

- `tests/test_minimonitor_claims_mark.py`, on rendered text:
  - every state and level, the named peer, `+N`, and an unknown level shown as `?`;
  - two projects that use the same task ID do not mix, also when the session moves from project A task 42 to project B task 42 while a detail request is waiting: the dialog shows neither project's peers. The same for a changed task and a changed followed pane;
  - the pinned card's pane moves from project A task 42 to project B task 42 and B's result has already arrived: the card shows `?` beside A's title, the counter leaves it out, and `O` opened afterwards lists no peers. Moving back shows A's result again;
  - a list card in the same move shows B's title with B's result, never a mix, also when the change arrives during a refresh;
  - a peer with 201 shared files is shown as partial with the omitted count, and one with 200 is not;
  - missing task metadata, on both card types: a confirmed overlap still shows `⇄`, unknown still shows `?`, and no row is added;
  - a window renamed between two tasks that overlap with different peers shows `?` on both card types, and the dialog lists neither task's peers;
  - a clear card turns `?` when its result expires and no new one arrives;
  - a full session in shared mode imports no scan module and starts no process for overlaps;
  - bar counter, cards and pinned card agree;
  - the dialog shows a path containing `[/]` and `|` literally.
- Fitting: every phase, gate summary and mark at budgets 0 to 40. The line never exceeds its budget, an ID is never cut, and an overlap or `?` is never lost at a budget of 1 or more.
- Composited screen at width 40, and in a pane narrower than configured: the same number of rows with and without a mark, on both cards.
- `bash tests/run_all_python_tests.sh`, then `python3 check_links.py --build` in `website/`.
- Composited session bar at width 40, in multi-session and single-session mode, with a long session name and the awaiting, idle, done, parked, frozen, desync and control-state terms all present: the counter is visible on screen.
- By hand, in a scratch project: two tasks approved on the same file both show `⇄` with each other's ID, and `O` names the file.
- Finish with task-workflow **Step 9 (Post-Implementation)**.

## Risk

### Code-health risk: low
- Every card's phase line passes through a new joining function. Output without a mark must stay byte-identical · severity: low · → mitigation: none

### Goal-achievement risk: medium
- `⇄` comes from a fallback font and may draw badly three in a row. Step 1 checks this first · severity: medium · → mitigation: none
- An empty space means "clear", so a missing mark would mislead. Absent results read as `?`, and the fitting tests forbid losing a mark · severity: medium · → mitigation: none
- Most cards will show `?` until more plans carry approved lists · severity: low · → mitigation: none
