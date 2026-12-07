---
Task: t2258_15_audit_tuis_board.md
Parent Task: aitasks/t2258_doc_audience_levels_and_readable_prose.md
Sibling Tasks: aitasks/t2258/t2258_6_*.md, aitasks/t2258/t2258_7_*.md, aitasks/t2258/t2258_8_*.md, aitasks/t2258/t2258_14_*.md, aitasks/t2258/t2258_16_*.md, aitasks/t2258/t2258_17_*.md, aitasks/t2258/t2258_18_*.md, aitasks/t2258/t2258_19_*.md
Archived Sibling Plans: aiplans/archived/p2258/p2258_*_*.md
Base branch: main
Output branch: main
plan_verified:
  - claudecode/opus5_5 @ 2026-12-06 13:15
---

# t2258_15 — TUIs audit: board

## Context

Second of the six sequential TUI audit children split from t2258_5. It audits
the three `ait board` pages against `aitasks/metadata/doc_update_guide.md`
("Reader levels", "Page types", "How a subject spans levels", "Prose rules"),
using the binding method in the task body and the tools and safeguards that
t2258_5 used (archived plan `aiplans/archived/p2258/p2258_5_audit_tuis.md`).
The pending plan was a skeleton; this is its verified, expanded form.

## Verification of the skeleton (verify path, 2026-12-06, main @ 96a89faac)

- **Shared-file gate at planning:** the three pages, `aidocs/framework/tui_conventions.md`,
  `aitasks/metadata/doc_update_guide.md` and `tests/lib/docs_vocabulary_scan.py`
  are clean against HEAD. The only dirty file under `aidocs/` is
  `aidocs/applink/monitor_port_design.md` (out of scope). The last commits to
  the board pages are t2258_11, t2258_10 and t2278_5.
- **No other session holds these pages.** Every other task whose text names
  them is `Ready`, not in flight: t1421, t1455, t1645, t1647 (and t1647_6,
  the trails docs merge), t1690, t2251 (retire Bitbucket issues, which touches
  the `BB` indicator rows), t2278, t1243_13, t1725_6, t635_18, t835_4. The
  per-file gate runs again before every write.
- **Handed-over notes, checked against the tree:**
  - t2258_3: By-Topic lanes are described on `reference.md` (L240-269); "Has
    children" is not on these pages. `tests/test_board_reference_doc_literals.py`
    pins the In-Flight lane titles, phase labels, phase names and rendered chip
    strings on `reference.md`; it runs after every edit of that page.
  - t2258_4: § "Opening file references" (reference L752-777) and the File
    Reference Picker row (L746) are present; `how-to.md` L365 states the tmux
    session requirement.
  - t2258_9: the classification glyph table and its HTML drift comment are at
    reference L299-319. The comment is not rendered and stays.
  - t2258_10: the `↗` card line (L108), "Cross-repo lines" (L116-123) and the
    `#` row (L58) are present. `how-to.md` L256 links
    `workflows/cross_project_dependencies#cross-repo-dependencies-in-implementation-trails`;
    that link is kept.
  - t2258_5: the board shows no agent cards (code check, below), so no link
    to `monitor/reference#agent-marks` / `#agent-cards` is needed.
- **Tests that read these pages:** `test_board_reference_doc_literals.py`
  (reference), and `tests/lib/docs_vocabulary_scan.py` (used by
  `test_docs_vocabulary_coverage.sh`), which anchors on the how-to line
  `- **Type:** Loaded from` and the reference row `| \`issue_type\` | string |`.
  Both anchors are kept verbatim, so neither test needs a change.
- **Inbound anchors** (Markdown grep of `website/content`, `aidocs`,
  `.claude/skills`; re-done on rendered HTML at Step 1):
  - `how-to`: `#how-to-group-tasks-in-a-column`, `#how-to-generate-a-work-report`,
    `#how-to-pick-a-task-for-implementation`, `#how-to-lock-and-unlock-tasks`,
    `#how-to-navigate-task-relationships`, `#how-to-filter-by-view-mode`;
  - `reference`: `#in-flight-lanes-and-workflow-phases`, `#gate-progress`,
    `#by-trail`, `#base-filters-radio`, `#opening-file-references`,
    `#moving-a-wave-into-a-column`, `#task-card-anatomy`,
    `#task-metadata-fields`;
  - page-level links to `tuis/board`, `/how-to` and `/reference` from about 40
    places, including `content/_index.md:69` (home page).
  All of these headings keep their text and id (outcome `kept`). No heading is
  removed, so no source outside this child needs a retarget.
- **`main-concept` page:** `board/_index` gets one fresh-reader run
  (`--budget 1`). The other two pages run with `--budget 0`.
- **Tools:** the t2258_5 set is at
  `/tmp/claude-1000/-home-ddt-Work-aitasks/341a0a00-8f31-4bf0-894d-c85439b53aba/scratchpad/tools/`
  (`gate.sh` with dotglob, `make_pathspec.sh`, `iso_check.sh`,
  `check_anchors.py`, `check_citations.py`, `check_retained.py`,
  `removed_blocks.py`, `coverage.py`, the briefs). They are copied into this
  session's scratchpad, with their state files (`gate/`, `cuts.tsv`,
  `anchors.tsv`, `commit_pathspec.*`, `iso*`, `survival/`) left behind.

### Code check at planning (13 claims, `.aitask-scripts/board/` and helpers)

Every fix below is re-checked in code at edit time. Wrong facts found:

- **`n` and Pick are out of date.** Both open a launch dialog first ("Create
  Task", `aitask_board.py:5503-5512`; "Pick Task t<N>", `build_pick_screen`,
  `:4751-4781`, `:4602-4621`). The dialog has Direct and Tmux tabs when `tmux`
  is installed (`agent_command_screen.py:531,624-631`); Tmux is preselected
  inside tmux or with `prefer_tmux` (`:676-679`). "Run in terminal" uses the
  emulator search or suspends the board (`board_trail_screen.py:2187-2199`);
  "Run in tmux" opens a window or split. Create then tries to add a
  minimonitor after either (`aitask_board.py:5519-5531`); Pick tries only
  after a new window (`:4776-4777`). Only Pick offers agent, model and
  profile choices. `p` first switches to an agent window already
  running for the task ("Switched to existing agent window for t<N>",
  `:4762`, `:5328-5336`). The operation is `pick`, not `task-pick`
  (`aitask_codeagent.sh:581`); how-to L374 and its link text change.
- **Settings storage.** The whole `settings` block (collapsed columns and
  groups, auto-refresh, sync on refresh, type filter, topic sort) is in
  `board_config.local.json`; `board_config.json` holds only `columns` and
  `column_order` (`lib/board_columns.py:144-145`,
  `board_task_manager.py:527-549`, `:1350-1363`). Wrong: how-to L140, L457;
  reference L621-644 (JSON example and settings bullets) and L809-813.
- **Default columns** are `Now ⚡`, `Next Week 📅`, `Backlog 🗄️`
  (`board_columns.py:107-112`); the file is created when missing and not
  committed (`board_task_manager.py:360-364`).
- **Sync notifications** are `Sync: Synced` / `Sync: Pushed` / `Sync: Pulled`
  (no counts), "Already up to date", "Sync: No network", "Sync: No remote
  configured", "Sync: Auto-merged conflicts", "Sync deferred: …", "Sync
  error: …", "Sync timed out" (`aitask_board.py:5192-5241`). 10 s is the per
  git network operation timeout (`aitask_sync.sh:88`); the board's limit is
  30 s (`lib/sync_action_runner.py:235`). "Sync on refresh" is always offered;
  without `.aitask-data` the board does a plain refresh (`aitask_board.py:2873`,
  `:1877-1885`). The `+ sync` subtitle shows only when auto-refresh > 0
  (`board_trail_screen.py:1081-1087`).
- **Environment.** `PYTHON` is not read by the launcher; the overrides are
  `AIT_PYTHON` and `AIT_USE_PYPY` (`lib/python_resolve.sh:14`, `:197-201`).
  The emulator search also tries alacritty, kitty, ghostty and foot, after
  `$TERMINAL` (`agent_launch_utils.py:290-293`).
- **Delete.** The button is "Delete/Archive" and opens a Delete-or-Archive
  dialog (`board_detail_screen.py:1906`, `aitask_board.py:4636-4667`). Delete
  uses `os.remove` plus a scoped commit, not `git rm`
  (`aitask_board.py:6837-6847`); the message is
  `ait: Delete task <N> and associated files` (`:6864`). Child tasks can be
  deleted (`:4638`, `:4663`); how-to L324 and L352 are wrong.
- **Column IDs:** non-ASCII removed, lowercased, every run of other characters
  becomes `_`, trimmed, cut to 20 characters, `column` when empty, `_2`, `_3`
  for duplicates (`board_columns.py:674-685`).
- **`Space`** stays visible on child cards so the board can explain the
  refusal (`aitask_board.py:2641-2657`); the reference's "parent cards only"
  context is corrected. The `m`, `w`, `e`, `T`, `C` rows match the code.
- **Switcher list** in how-to "tmux integration" is incomplete (no trails,
  frozen agent, stats, applink, chatlink, git): replaced by a link to
  `tuis#navigating-between-tuis`.
- Confirmed true: lock refresh points and the 24-hour stale note (detail only),
  status cycle, refresh intervals, the marking and move messages, the palette,
  `EDITOR` defaults, Revert's `git checkout --`, unfolding on delete. The board
  has no monitor-style agent cards.

### Plan review by the user (2026-12-06), four concerns, all confirmed in code

1. **Class X checks (blocking).** `check_citations.py` needs a site link and a
   site destination, so it cannot check a move to `aidocs/`. Addressed: X rows
   go in `moves_x.tsv`, verified by the survival check in the shipping
   `aidocs/` file, and are kept on the page when U-X is blocked (Step 1,
   post-phase, Verification).
2. **Create vs Pick (blocking).** `action_create_task` builds a plain
   `AgentCommandScreen` for `ait create` with no agent or profile choice, and
   tries `maybe_spawn_minimonitor` after a new window or a split
   (`aitask_board.py:5503-5534`). Pick offers the choices and tries it only
   for a new window (`:4776-4777`). Addressed: two separate how-to sections
   (Step 3).
3. **Sync timing (blocking).** 10 s is per git network step
   (`aitask_sync.sh:88`); the board stops the run at 30 s
   (`sync_action_runner.py:235`). Sync on refresh passes
   `show_notification=False` (`aitask_board.py:2874`), which hides the
   ordinary results but not deferrals, errors, conflicts, or the timed-out
   sync that could not be confirmed stopped (`:5176-5200`). Addressed in
   Step 2a's Sync Results.
4. **Group cleanup (blocking).** `_prune_orphan_collapsed_groups`
   (`board_task_manager.py:1420-1460`) keys on membership only. It keeps an
   entry for a missing column while tasks claim it, skips while any task file
   is unreadable, and changes memory only. Addressed in Step 2a's Group
   storage.

### Plan review by the user (2026-12-06), round 2, three concerns, all confirmed in code

5. **Class X fallback (blocking).** Step 3 makes X cuts from the how-to too,
   while the fallback named only the reference, and Verification banned the
   terms outright. Addressed: a blocked or failed cut stays on its own source
   page with a per-passage `retained.tsv` row, and the final site check
   accepts only hits matching such rows (Step 1, post-phase, Verification).
6. **Pick button (blocking).** `_on_detail_result` builds the pick screen
   directly (`aitask_board.py:4602-4621`). Only `action_pick_task` calls
   `_focus_existing_agent_window` (`:4762`). Addressed: separate routes in
   Step 3, plus a Verification bullet.
7. **Sync timeout cleanup (blocking).** When `communicate(timeout=30)`
   expires, `_stop_sync_session` stops and reaps the session before
   `SyncProcessTimeout` is raised, and it can return an unproven session
   (`sync_action_runner.py:552-622`). Addressed: 30 s is stated as the
   deadline that starts cleanup (Step 2a, Verification).

### Plan review by the user (2026-12-06), round 3, three concerns, all confirmed

8. **Retained ledger contract (blocking).** The copied `check_retained.py`
   requires seven fields and `deferred:<reason>`, and it reads the working
   file. Addressed: the existing row contract, and a copy changed to read
   shipping versions (gate `last` for written files, `HEAD` otherwise), with
   a self-test (Step 1).
9. **Deferred file claim (blocking).** `make_pathspec.sh` refuses
   `edited-unrecorded` for any existing claim whose file differs from base,
   and `release-unused` accepts only `expect-absent` claims. Addressed: the
   `begin` write marker and `release-unwritten`, which release only a claim
   provably never written. The file is left alone, and the refusal is kept
   for written or ambiguous claims (Step 1).
10. **Pick fallback (blocking).** `_on_detail_result` uses the dialog only
    when `build_pick_screen` returns one, else `run_aitask_pick`
    (`aitask_board.py:4602-4621`). Addressed: both routes try the dialog and
    can fall back to a direct launch (Step 3, Verification).

### Plan review by the user (2026-12-06), round 4, two concerns, both confirmed

11. **Pick wording (blocking).** Step 3 still said the button "always opens
    the dialog". Addressed: the phrase is removed. Both routes try the dialog
    and can fall back to a direct launch.
12. **Batch move guarantee (blocking).** `move_tasks_to_column` refuses the
    whole batch when `_resolve_parents` refuses any task, then saves each
    task with no rollback (`board_task_manager.py:1187-1202`). Addressed: the
    reference and how-to state the guarantee as a check before writing, not
    an atomic move (Step 2a).

## Inventory (measured at 96a89faac, before any edit)

rows/em/bold/### = table rows, em dashes, bold spans, `###`-or-deeper
headings. AP = Diátaxis anti-pattern.

| Page | Lines | rows/em/bold/### | depth | Type | Verdict | Violations |
|---|---|---|---|---|---|---|
| `board/_index` | 93 | 0/25/35/6 | main-concept (kept) | overview | **restructure** (condense) | AP1/AP2: a "Tutorial" section that repeats the how-to (launch, navigation keys, sync steps) and the reference (layout detail, card field list, priority colours). Above `main-concept`: the `--focus` flag, the `aitasks/*.md` path, the hex colour `#F1FA8C` and "Dracula yellow", status values (`Ready`, `📋 Ready · Planned`), the In-Flight view and gate terms used without definition, "issue platform indicator", the full base-view key list. Undefined for a new reader: task, kanban, card, column, child task, lock, sync. The opening names the framework (Textual) before saying what the board is for. Relative links (`how-to/#…`, `reference/#…`, `Next`). Prose: 25 em dashes, bold labels in lists. |
| `board/how-to` | 510 | 20/70/220/22 | intermediate (kept) | how-to | **restructure** | AP2/AP5. Reference material on a how-to: the `boardidx` gap/re-spacing mechanism (L25), the slug-identity rationale (L42), group collapse storage and rename tracking (L65), mark glyphs, hex colour and refusal messages (L74-90), the move rules and messages (L101-117), the 8-row column operations table and notes (L125-142), merge rules and the partial-failure note (L144-146), the relationship outcome table (L358-367), sync result strings (L470), the lock storage branch (L404), `git checkout`/`git rm` internals (L298, L320), terminal detection order (L304), the In-Flight lane rules and the By-Trail refresh-cost detail that the reference already lists (L200-261). Above `intermediate`: the `aitask-locks` branch and `.aitask-data` worktree paths, sync status strings. Facts to check: column collapse storage (L140 says `board_config.json`, L65 and the reference say `board_config.local.json`); `n` and Pick launch routes (terminal emulator vs tmux). Prose: 70 em dashes, 220 bold spans (much of it emphasis: "**only that task's file**", "**is**", "**Important:**", "**Marks survive filtering.**"), arguing with no one (L42, L84, L103), a duplicated Caution (L420 repeats L416), "worth reading" run-up (L146), relative `Next` link. |
| `board/reference` | 840 | 261/104/122/34 | advanced (kept) | reference | **minor + destination** | Contributor-only detail on the site: `aitask_lock.sh --list`, `git status --porcelain -- aitasks/`, `git add`, `git rm -f` with the `os.remove` fallback, "worktree-aware helper", the widget class `CycleField` (L93-94), "maintained in memory as a lock map". Structure: `#### Add-on filters` and "Locked view auto-expansion" sit after the long By-Trail subsection, away from the base filters; Board Data Fields restates three rows of Task Metadata Fields. Row inconsistency: `m` "hidden in In-Flight and By-Topic" while `Space` and `w` say "In-Flight, By-Topic and By-Trail" (checked in code). Prose: In-Flight section run-ups ("read both, because…", "Two rules that are not guessable…", "Two rules read as bugs unless you know them"), staged contrast (L479), bold for emphasis (L476, L479, L521-524, L546, L568-571, L592), 104 em dashes, relative `Next` link. Receives: the how-to's column management, marking/moving, relationship and sync detail. |

## Steps

### Step 1: Shared-file gate, tools and anchors

Copy the tools into this session's scratchpad (code only, no state) and check
each runs. Delete any `commit_pathspec.txt`, then self-test `make_pathspec.sh`
in a throwaway repo as t2258_5 did (empty → 0 entries; edited-unrecorded →
refuse; written → listed; written-but-diverged → refuse; `removed` anchor with
an unshipped source → refuse).

Units, one writer per file:

| Unit | Owner | Files | Content | Fallback when a probe fails |
|---|---|---|---|---|
| U-R | agent S (first) | `board/reference.md` | destination additions (Step 2a) + minor fixes | nothing moves to it; the how-to keeps the dependent passages (`retained.tsv`) |
| U-X | me | `aidocs/framework/tui_conventions.md` | board code map (Step 2b) | each contributor passage stays on its own source page, one `retained.tsv` row per passage |
| U-H | agent A (after U-R, U-X) | `board/how-to.md` | rewrite (Step 3) | `deferred`, ledger |
| U-I | agent B (after U-R, parallel with A) | `board/_index.md` | rewrite (Step 3) | `deferred`, ledger |
| U-L | me | any source whose link must change | retarget (expected: none) | link rows in `retained.tsv` |
| U-G | me | `aitasks/metadata/doc_update_guide.md` (via `./ait git`) | lessons (Step 5) | lessons go to Final Implementation Notes for t2258_8 |

Unit start is all-or-nothing with the evaluate-then-apply table (`probe` /
`probe-new` for unwritten files, `check` against `last` for written ones). A
and B start on disjoint file lists, asserted before launch.

**Write protocol, extended so a claim can be released safely.** Every write
is `check` → `begin` → edit → `record`. The new `gate.sh begin <file>` runs
`check`, then creates a `writing` marker in the claim directory. `record`
keeps the marker, so the marker shows that this task started at least one
write. The agent briefs require `begin` before any Edit/Write of a claimed
file.

**Releasing an existing claim this task never wrote.** Another session can
edit a clean claimed file before this task writes it. `check` then refuses
(correct), `make_pathspec.sh` refuses `edited-unrecorded`, and
`release-unused` accepts only `expect-absent` claims, so the scoped list
could not be built. A new verb, `gate.sh release-unwritten <file>`, covers
this case. It succeeds only when all of these hold:
- the state is `existing`;
- there is no `written` marker and no `writing` marker (this task never
  started a write);
- `last` equals `base` byte for byte;
- the file is not in `commit_pathspec.txt`;
- no `cuts.tsv`, `moves_x.tsv` or `anchors.tsv` row of this task depends on
  writing it (otherwise it refuses and names the rows).

It removes only the claim directory and never touches the file, so the other
session's edit stays as it is. The page then goes into the skipped-page
ledger with the dirty state seen (`git status --short`, a diff stat). A
written claim, a claim with a `writing` marker, or a mismatch between `last`
and `base` still refuses. That is the ambiguous case, and it stops for the
user. Self-test (throwaway repo), added to the `make_pathspec.sh` self-test:
- claim a clean file, edit it as "another session", release-unwritten → OK,
  the file is byte-identical to the other session's edit, `make_pathspec.sh`
  passes without it;
- the same with a `writing` marker → refuse;
- a `written` claim → refuse;
- a claim named by a `cuts.tsv` destination → refuse.

Fact classes per cut: **A** already on `board/reference` or another owning
site page (cite section + quoted sentence, link it); **B** added to
`board/reference` by U-R first, then cut; **X** contributor-only, to
`aidocs/` by U-X, never to the site.

- **A/B rows go in `cuts.tsv`** and `check_citations.py` verifies them
  against shipping versions. Its contract needs a Markdown link in the source
  page, a destination that resolves to a site page, and the quote inside the
  link's fragment section, so it applies only to site-to-site moves.
- **X rows go in a separate `moves_x.tsv`** (source page, removed passage id,
  `aidocs/` destination file and section, quoted destination sentence). No
  site link is expected, since `aidocs/` is not on the site. The post-phase
  `moved_fact_survival_check` verifies each X row: the quoted sentence must be
  in that section of the destination's shipping version (the gate's `last`
  when this task writes it, else `HEAD`). The public removal is accepted only
  after that check passes.
- **When a cut cannot land** (U-X blocked, its destination missing from the
  scoped list, or its survival or citation check failing), the passage stays
  on **the page it came from**: the how-to, the overview or the reference.
  It is never moved to another public page and never deleted early. Each
  such passage gets one `retained.tsv` row in the existing seven-field
  contract of `check_retained.py`:
  `kind  unit  file  row_id  sentence  waits_for  status`, with `kind`
  `passage` (or `link`), `file` the source page, `sentence` a distinctive
  sentence of the retained passage, `waits_for` the blocked unit(s), and
  `status` `retained` or `deferred:<reason>` (later `deferred:t2258_<n>`).
- **`check_retained.py` reads the shipping version**, not the working file.
  The copy in this session is changed so that each row's file text comes
  from the scoped list: the gate's recorded `last` bytes when the file is a
  `written` entry of a freshly regenerated `commit_pathspec.txt`, else
  `git show HEAD:<file>` (a skipped or untouched page ships as committed).
  The change is self-tested with three fixtures before first use: the
  seven-field format passes; the five-field format fails `ROW_FORMAT`; a
  `retained` sentence missing from the working copy of a skipped page but
  present at `HEAD` passes, and the reverse fails.

Anchors: build `anchors.tsv` from the rendered HTML of a plain-HEAD isolated
build (shortcode output included), every externally linked board anchor with
outcome `kept`. Positive control: `iso_check.sh control --head-only` passes.
`make_pathspec.sh` regenerates the list before every consumer reads it.

### Step 2a: U-R, `board/reference.md` (agent S)

Each added fact is checked in code before it is written
(`.aitask-scripts/board/`, `aitask_board.sh`).
- **Add `### Column Management`** (after Column Configuration): the
  operations table moved from the how-to (keyboard / mouse / command palette
  per operation), its notes (ID generation, Unsorted / Inbox position, collapse
  storage as the code has it, arrow navigation into collapsed columns, view
  restrictions) and `#### Merging columns` (bottom placement with fresh
  indices, order rules, collapse-state cleanup, Unsorted as source or
  destination, the partial-failure and save-failure cases).
- **Add `### Marking and Moving Tasks`**: what can be marked, the glyphs and
  colour, the refusal and auto-unmark messages, what clears marks (base-view
  switch) and what keeps them (search, add-ons); the `m` scopes (marked set,
  focused card, column placeholder), the review dialog's order and keys, the
  destination omissions and the "Nowhere to move to" message. The guarantee is
  scoped exactly as `move_tasks_to_column` (`board_task_manager.py:1171-1202`)
  gives it: the whole selection is checked before anything is written, and if
  any task has left the board or cannot be moved, nothing is written and the
  board names them. After that check, tasks are saved one at a time with no
  rollback, so a write that fails partway leaves the earlier tasks moved. The
  page does not call the move all-or-nothing or atomic. The how-to's
  "The move is all-or-nothing" note is reworded the same way. Link from the
  Move Tasks dialog row.
- **Add `### Task Relationships`**: the Enter-on-field outcome table from the
  how-to (Depends, Children, Parent, Folded Tasks, Folded Into, File Refs,
  Issue, Pull Request). File Refs links § Opening file references.
- **Add `### Sync Results`**, every statement from
  `aitask_board.py:5159-5250` and `lib/sync_action_runner.py:233-235,626-675`:
  - **Two limits, kept apart:** each git network step of the sync gives up
    after 10 seconds, and the result is `Sync: No network`. 30 seconds is
    the board's deadline for the whole run. When it passes, the board starts
    stopping the sync's processes and reports only after that cleanup
    (`_run_sync_process` / `_stop_sync_session`,
    `sync_action_runner.py:552-622`). So the message comes after, not at,
    30 seconds, and the cleanup may not be able to confirm that every
    process stopped (next bullet). The page must not say the sync "is
    stopped after 30 seconds".
  - **Manual `s` versus sync on refresh:** a manual sync shows every result
    (`Sync: Synced` / `Pushed` / `Pulled`, `Already up to date`,
    `Sync: Auto-merged conflicts`, `Sync: Merged — protected files left
    uncommitted`, `Sync: No network`, `Sync: No remote configured`,
    `Sync timed out`). Sync on refresh shows none of those. It always shows
    `Sync deferred: <reason>`, `Sync error: <message>`, the conflict dialog
    and `Sync script not found`.
  - **A timed-out sync that may still be running:** when its processes could
    not be confirmed stopped, the board always shows the error
    `Sync: sync timed out after 30s; its processes could not be confirmed
    stopped (session <id>)`. Later syncs are then refused with
    `Sync skipped: a timed-out sync (session <id>) may still be changing task
    data`. Exact strings and conditions are re-checked at edit time.
  - Sync on refresh is always offered in Options, but only syncs when task
    data is on the separate `aitask-data` branch; otherwise the refresh only
    reloads. The `+ sync` subtitle shows only while auto-refresh is on. The
    conflict dialog's three choices are linked from the Sync Conflict row.
- **Group storage:** add to Group Header Anatomy, from
  `board_task_manager.py:1334,1392-1418,1420-1460,1481,1589` (class B from
  how-to L65):
  - collapse state is local (`board_config.local.json`);
  - it follows a column through a rename, a merge into another column, and a
    deletion (the entry moves to Unsorted / Inbox);
  - an entry is dropped only when no parent task in that column carries that
    group slug. A group down to one member keeps its entry. An entry naming a
    column that no longer exists is kept while tasks still claim that column;
  - the check runs each time tasks are loaded and is skipped while any task
    file cannot be read. It changes only what the board shows. The cleaned
    list reaches the file at the next settings save.

  "Dropped when the board loads" is not written.
- **Structure:** move `#### Add-on filters` and "Locked view auto-expansion"
  up to sit after `#### Base filters (radio)`, before `#### By-Trail`
  (anchors unchanged). Board Data Fields keeps its three behaviour paragraphs
  but drops what Task Metadata Fields already says.
- **Contributor-only out (class X → U-X):** the git commands and fallbacks in
  Git Integration Details, `aitask_lock.sh --list` and "lock map",
  "worktree-aware helper", `CycleField`. The page keeps the behaviour in plain
  words ("commits go to the `aitask-data` branch in branch mode", "Revert
  restores the last committed version", "Delete removes the files and commits
  `ait: Delete task <N> and associated files`", lock data comes from the
  shared lock branch on every refresh).
- **Fixes (code check above):** Column Configuration's JSON example and
  bullets split into `board_config.json` (columns, order) and
  `board_config.local.json` (every `settings` key); Configuration Files table;
  default column titles; the Environment Variables table (`AIT_PYTHON`,
  `AIT_USE_PYPY` instead of `PYTHON`; the full emulator search order); the
  Task Detail dialog row (Delete/Archive) and a launch-dialog row for `n` and
  Pick; the `Space` context; the `p` row (switches to a running agent window
  first).
- **Prose:** In-Flight section run-ups and bold emphasis, em dashes as
  connectors, relref for the `Next` link. Literal strings pinned by
  `test_board_reference_doc_literals.py` stay verbatim; run it after each
  write.

### Step 2b: U-X, `aidocs/framework/tui_conventions.md` (me)

Add `### Board code map` inside "The board package (`board/`)": the git
commands the board runs (status, add, commit, `checkout --`; delete by
`os.remove` plus a scoped commit, and `git rm -f` only in the archive path for
children; empty-directory cleanup), the worktree-aware git helper, the
`PROJECT_KEYS` / `USER_KEYS` split in `lib/board_columns.py`,
the lock list call and in-memory lock map, `CycleField`. Each with file:line.

### Step 3: U-H and U-I, rewrites (agents A and B, in parallel)

One brief (`restructure_brief.md`, from t2258_5's `brief_common.md` /
`brief_AB.md`), with the guide sections inlined.

- **`board/how-to` (`intermediate`):** every section keeps its heading text
  (inbound anchors) and becomes one goal sentence plus numbered steps, with the
  decisions the reader makes. Cuts go to `board/reference` (classes A/B) or
  `aidocs/` (X):
  - Columns: steps for moving and reordering; one sentence that a move writes
    only the moved task's position, link Board Data Fields.
  - Groups: the `ait update --boardgroup` commands, collapsing, the match
    count in one sentence; slug rules and storage linked.
  - Mark / Move: steps; one sentence each on what clears marks and on the
    review step; messages and rules linked to `#marking-and-moving-tasks`.
  - Customize Columns: steps for add, edit, delete, reorder, merge, collapse
    (the keyboard route), link `#column-management` for the mouse and palette
    routes and the merge rules.
  - Edit metadata: steps kept (the `- **Type:** Loaded from` line stays
    verbatim); the reload-before-save rule in one plain sentence.
  - Filter by View Mode: the base-view and add-on steps; In-Flight: what each
    lane means to the reader and the four keys, link the lane rules; By-Trail:
    the six numbered steps, shortened, with the refresh keys named and the
    cost table linked (guide: "a table of keys … or refresh costs that a TUI
    reference page already lists").
  - **Create (`n`), its own section:** `n` opens a "Create Task" dialog for
    `ait create`, which is not a code agent, so the dialog has no agent or
    profile choice. It offers Direct ("Run in terminal": an emulator window,
    or the board suspends when none is found) and, when tmux is installed,
    Tmux ("Run in tmux": a new window or a split). The Tmux tab comes first
    inside tmux or with `prefer_tmux`. After a tmux launch the board tries to
    add a minimonitor, for a new window and for a split
    (`aitask_board.py:5503-5534`). Whether one appears depends on the spawn
    conditions: link `minimonitor/reference#lifecycle`, and say "tries".
  - **Pick, its own section, with the two routes kept apart:** `p` on a
    focused card first looks for an agent window already running for the
    task and switches to it ("Switched to existing agent window for t\<N\>",
    `aitask_board.py:4762`, `:5328-5336`). The Task Detail Pick button does
    not look for a running window (`_on_detail_result`, `:4602-4621`). So to
    rejoin a running agent, use
    `p` (or the switcher), not the button. Both routes then try to open
    "Pick Task t\<N\>", where you choose the agent, model and profile, then
    Direct or Tmux as above. After a tmux launch the board tries to add a minimonitor
    only when the launch opened a new window, never for a split
    (`aitask_board.py:4751-4781`, `:4602-4621`). On either route, when the
    pick command cannot be resolved (`build_pick_screen` returns none), the
    board skips the dialog and runs the pick directly in an emulator or with
    the board suspended (`run_aitask_pick`, `:5452-5476`). The operation is `pick`; the emulator search
    is linked.
  - Delete: the Delete/Archive dialog; child tasks can be deleted; the
    "Restrictions" bullet under child tasks corrected.
  - Commit / Revert / Child tasks / External editor / Linked issues /
    Auto-refresh: steps kept (auto-refresh is saved in your local board
    settings); git internals linked.
  - Relationships: one sentence plus a link to `#task-relationships`.
  - Work report: steps kept; the config-key paragraph kept (intermediate
    allows config keys and files the user edits).
  - Locks: when to lock (the pick skills lock for you), the steps, stale
    locks; the storage branch linked; the duplicate Caution cut.
  - Sync: steps; results, timeout and data-branch requirement linked; the
    conflict choices kept (the reader decides there).
  - tmux integration: kept; the partial TUI list replaced by a link to
    `tuis#navigating-between-tuis`.
  - relref `Next` link. Prose fixes throughout. Target: about half the length.
- **`board/_index` (`main-concept`, overview):** what the board is for, in
  words a new reader knows (a task is a markdown file describing one piece of
  work; the board shows them as cards in columns you arrange). Then: how to
  open it (`ait board`); the layout figure and a four-item list without key
  detail; a short "Reading a card" with the card figure (number and title,
  priority colour, what a few lines mean, link `reference#task-card-anatomy`);
  what you do next, as links to the how-to sections (organize, edit, pick,
  sync). No `--focus`, paths, hex colours or status vocabulary. The
  customizable-keys callout and the `static-img` lines stay. relref links.
  Target: about 50 lines.

### Step 4: Review and links

1. Independent `/aitask-docs-review <pages> --caller audit` on the three pages
   and the U-X section (`--budget 1`, which the `_index` takes); fix pass;
   re-review each fix pass until no new findings. Claim-check carried-over text
   too, not only new text (t2258_5 lesson).
2. U-L: re-grep inbound anchors in the rendered HTML; with every outcome
   `kept`, expect no retarget.
3. Shipping-site link check: `iso_check.sh` on the derived list, with
   `check_anchors.py` on the same output, exit 0; then
   `cd website && python3 check_links.py --build` (exit 0) and
   `python3 check_link_relevance.py`, opening every reported target into these
   pages.
4. Tests: `python3 -m pytest tests/test_board_reference_doc_literals.py`,
   `bash tests/test_docs_vocabulary_coverage.sh`,
   `bash tests/test_docs_review_contract.sh`.

### Post-phase (risk mitigations)

1. [moved_fact_survival_check] Before the commit, an independent sub-agent
   compares every removed block (both rewritten pages and the reference's
   removals), claim by claim with frozen-origin ids, against the shipping file
   set: `moved` (destination + quote), `already-stated`, `corrected` (code
   file:line), `dropped` (with reason) or `lost`. Every `lost` claim is
   restored in a fix pass, and each fix pass gets its own survival run.
   For every `moves_x.tsv` row it also checks that the quoted destination
   sentence is in the named `aidocs/` section of the shipping version. A row
   that fails puts its passage back on its source page, with a `retained.tsv`
   row.
   `coverage.py` and `check_citations.py` (A/B rows only) exit 0 afterwards.
2. [claim_check_carried_text] After the last fix pass and before the review
   prompt, an independent agent checks every factual claim on the three final
   pages and the U-X section against the code under `.aitask-scripts/`,
   including text carried over unchanged, and records each as `ok` (file:line)
   or `wrong` (file:line and the true statement). Every `wrong` claim is fixed
   or dropped with a reason, and that fix pass gets its own survival run and a
   re-check of its changed claims. The check ends with zero open `wrong` claims.

### Step 5: Lessons into the guide (U-G)

Only lessons this group shows that the guide lacks. Candidate: "one page says a
setting is stored in one file and another page names a different file: check
the code, then state it once on the reference page and link it". Skip anything
the existing text covers.

### Step 6: Depth, ledger close-out, prepare for review

1. `depth:` stays on all three pages.
2. Ledger close-out with the t2258_5 reopen loop: re-check every ledger entry
   and every `retained`/`deferred` row; a now-editable one is reopened (unit,
   late change set, review, survival, citations, both link checks), looping
   until a pass changes nothing (ask the user after two passes). Then, only if
   something is still blocked, create **one** `audit_deferred_pages_tuis_board`
   child of t2258 (`--no-sibling-dep`), reusing an existing one, and record its
   id in each row.
3. Regenerate `commit_pathspec.txt` with `make_pathspec.sh` (code part: the
   site pages and `aidocs/` file; data part: the guide). Put the evidence in
   this plan's Step results. Commit nothing here; never `git restore` in this
   shared worktree.
4. The commit belongs to the shared workflow's Step 8, behind its documentation
   review round, the user's approval, the commit check and the final guard,
   with the pathspec read from `commit_pathspec.txt` (sha shown at the prompt,
   re-checked at commit). Message:
   `documentation: Audit and restructure the board TUI pages (t2258_15)`.
   Plan and guide go through `aitask_task_commit.sh`.
5. Notes after the commit (Step 8e): t2258_16 (codebrowser + trails) gets any
   link-target facts it needs (e.g. new reference anchors that trails pages
   could link instead of restating board detail).

## Verification

- Inventory, moved-fact table and ledger outcomes are in this plan.
- `check_links.py --build` exits 0; the isolated shipping-site check passes
  with every `anchors.tsv` row `kept`.
- Every page of this child has `depth:` (`main-concept`, `intermediate`,
  `advanced`).
- `test_board_reference_doc_literals.py`, `test_docs_vocabulary_coverage.sh`
  and `test_docs_review_contract.sh` pass.
- Neither `how-to` nor `_index` carries a status string, an internal path, a
  full key or operations table, or a git command, and no board page names
  `CycleField`, `aitask_lock.sh`, `os.remove` or `git status --porcelain`.
  The only exceptions are passages with a `retained.tsv` row for that page;
  the check reports every hit and passes only when each one matches such a
  row (page and passage). `_index` carries no flag, hex colour or status
  vocabulary.
- `check_citations.py` (A/B rows), `check_retained.py` and `coverage.py` exit
  0 on the final shipping set; survival has no unresolved `lost` claim, and
  every `moves_x.tsv` row is verified in its shipping `aidocs/` destination or
  its passage is `retained`.
- The how-to describes Create and Pick separately: only Pick offers agent and
  profile choices, and a minimonitor is described as attempted (Create after
  a window or a split, Pick after a new window only).
- The reference keeps the two sync limits apart (10 s per network step; 30 s
  as the deadline that starts cleanup, with the result reported afterwards and
  possibly unconfirmed) and says which results sync on refresh still shows.
- Only `p` is described as switching to a running agent window. Both `p` and
  the Task Detail Pick button are described as opening the pick dialog when
  the pick command resolves, and as launching directly when it does not.
- Neither page calls the batch move all-or-nothing; both say the selection is
  checked before any write and that a failed save is not undone.
- `check_retained.py` (seven-field rows, shipping versions) and the gate's
  `begin` / `release-unwritten` passed their self-tests before first use.
- The group-collapse cleanup is stated by membership, with the unreadable-file
  skip.
- At most one `audit_deferred_pages_tuis_board` child exists.

## Risk

### Code-health risk: medium
- Cutting about 250 lines from the how-to and 40 from the overview, and moving them to the reference, could lose a rule, condition or message · severity: medium · → mitigation: inline post-phase moved_fact_survival_check
- Carried-over text is often wrong (planning already found 9 wrong facts, among them the `n`/Pick launch route, settings storage, sync messages and child-task deletion); copying a wrong fact onto the reference makes it look authoritative · severity: medium · → mitigation: inline post-phase claim_check_carried_text
- Renaming or moving a heading breaks one of the 14 externally linked anchors; `hugo build` does not catch a dead `#fragment` · severity: low · → mitigation: covered by keeping every heading (outcome `kept`) and the isolated `check_anchors.py` run
- Rewording past a literal pinned by `test_board_reference_doc_literals.py` or the vocabulary scan · severity: low · → mitigation: covered by running both tests after each write

### Goal-achievement risk: low
- The `main-concept` overview may still assume board terms a new reader lacks · severity: low · → mitigation: covered by the fresh-reader run (`--budget 1`)

### Planned mitigations
- timing: post-phase | name: moved_fact_survival_check | type: test | priority: medium | effort: medium | inline_risk: low | added_complexity: low | addresses: code-health fact loss in the cuts and fix passes | desc: claim-level comparison of every removed block with the shipping file set by an independent sub-agent, before commit
- timing: post-phase | name: claim_check_carried_text | type: test | priority: medium | effort: medium | inline_risk: low | added_complexity: low | addresses: code-health wrong carried-over facts made authoritative | desc: independent code check of every factual claim on the final pages, carried-over text included, before the review prompt

## Post-implementation

Step 8 of the shared workflow (gates, documentation review round, user review,
commit check, commit behind the final guard, plan and guide commit, Step 8e
notes). Step 9: archival of t2258_15; the parent t2258 stays open.

## Step results (implementation, 2026-12-06)

- **Step 1.** The tools are copied to this session's scratchpad
  (`/tmp/claude-1000/s/514714518804/scratchpad/tools`).
  - `gate.sh` gained two verbs, `begin` and `release-unwritten`.
  - `check_retained.py` now reads shipping versions.
  - The self-test (`selftest.sh`, throwaway repo) passes 25/25. It covers the
    `make_pathspec.sh` cases, `begin`, the four `release-unwritten` cases and
    the `check_retained.py` row-format and shipping-version cases.
  - The probe was clean for all five files at HEAD 31e52a260. 31e52a260 only
    touched `commands/sync.md`.
  - `anchors.tsv` was built from the rendered HTML of a HEAD-only isolated
    build: 19 board anchors with an inbound link from another page, all
    `kept`. The positive control `iso_check.sh control --head-only` passes,
    and `check_anchors.py` passes 19/19 on it.
- **Step 2a (U-R, agent S).** `reference.md` went from 840 to 990 lines.
  - New sections:
    - `#column-management`, with `#merging-columns`
    - `#marking-and-moving-tasks`
    - `#launch-dialogs`
    - `#task-relationships`
    - `#sync-results`
  - Group storage, by membership, is in `#group-header-anatomy`.
  - The add-on filters moved up.
  - The settings split is fixed: `board_config.json` holds the columns and
    their order; `board_config.local.json` holds every `settings` key.
  - Further corrections:
    - The command palette key is Ctrl+P, and its entry is named "Settings".
    - Only the mark glyph is coloured.
    - Empty columns are focus stops.
    - Child tasks can be deleted, and Delete commits only the listed files
      (scoped commit).
    - Archived dependencies open read-only.
    - The environment variables are `AIT_PYTHON` and `AIT_USE_PYPY`.
    - The terminal search order is corrected.
    - The two sync limits are kept apart.
  - `test_board_reference_doc_literals.py`: 10 passed.
  - No heading was renamed or removed.
- **Step 2b (U-X).** Added `### Board code map: git, locks, settings layers`
  to `aidocs/framework/tui_conventions.md`, at the end of the board package
  section. Each item carries file:line:
  - `_task_git_cmd`, the porcelain status scan, the scoped commit seam;
  - Revert `checkout --`, Delete by `os.remove` plus a scoped commit, and
    archive `git rm -f`;
  - `refresh_lock_map` / `aitask_lock.sh --list`, lock/unlock calls;
  - `PROJECT_KEYS` / `USER_KEYS`, `CycleField`.
- **Out-of-scope finding (agent S):** `website/content/docs/commands/codeagent.md`
  L305 and L311 still say `task-pick` for the board, and that the board goes
  straight to `ait codeagent invoke`. That is not this child's page. It goes
  to its owner at close-out.
- **Step 3 (U-H agent A, U-I agent B).** `how-to.md` 510 → 286 lines, every
  heading kept; `_index.md` 93 → 59 lines with `## Layout`, `## Reading a
  card`, `## Working with tasks`. Create and Pick are separate how-to
  sections; only `p` switches to a running agent window; both pick routes
  fall back to a direct launch.
- **Step 4 / post-phase.**
  - `/aitask-docs-review --caller audit` (review1: 38 findings; all applied
    except 1 and 8 (site-wide customizable-keys callout), 20 (the
    `### tmux integration` heading stays) and 22 (the By-Trail drift HTML
    comment stays, deliberate from t2258_9)).
  - moved_fact_survival_check: groups G1-G4 for the restructure, then one
    run per fix pass (P1, P2, P3, P4). Losses found and restored: 16 in
    G1-G4 (the cycle-field highlight, the no-ledger Implementing lane,
    child-card lines, `Locked t<N>`, the conflict agent's separate worktree,
    the 8-colour palette, the git-status refresh after a commit, when
    `board_config.local.json` is written, …) and 1 in P1 (the leaf-level
    limit on Locked/Free). P2, P3 and P4 lost nothing. `coverage.py`:
    681 removed blocks, 0 uncovered.
  - claim_check_carried_text: four slices over the final pages and the U-X
    section (R1, R2, R3, H) found 39 wrong claims, most carried over from
    before this audit (column navigation, match count, trail detail order
    and withholding, `z` re-entry, Needs-your-action membership, status
    cycle, double-click on a parent, collapsed detail sections,
    read-only Done/Folded, "edits are never committed", tab order, unlock
    conditions, …). Fix pass 2 fixed them; its re-check (F2) found 6 more,
    fix pass 3 fixed those; its re-check (F3) found 3, fixed directly
    (P4). Prose re-reviews after each pass: 17, 19 and 5 findings, all
    applied. The last round found no wrong claim it had not been given.
  - Checks on the final set: `check_citations.py` 74/74,
    `check_moves_x.py` 11/11, `check_retained.py` 0 rows,
    `iso_check.sh` PASS with `check_anchors.py` 19/19 kept,
    `check_links.py --build` SWEEP PASSED, link relevance: two flagged
    links opened (`commands/codeagent#operations`,
    `commands/sync#batch-output-protocol`), both relevant.
    `test_board_reference_doc_literals.py` 10 passed,
    `test_docs_vocabulary_coverage.sh` 32/32,
    `test_docs_review_contract.sh` 87/87.
- **Step 5 (U-G and aidocs).** The guide's timing example is extended with
  the batch-move guarantee ("not all-or-nothing"). Two contributor notes in
  `aidocs/framework/documentation_conventions.md`: the overview's relative
  "How to Mark Tasks" link is the `check_links.py` extractor control, and a
  bare `<N>` outside code spans disappears from the site
  (`unsafe = true`).
- **Step 6.** `depth:` is set on all three pages (`main-concept`,
  `intermediate`, `advanced`). Skipped-page ledger: empty (no page was
  dirty from another session at any write); `retained.tsv`: 0 rows; so no
  `audit_deferred_pages_tuis_board` child was created.
  `commit_pathspec.txt` sha 5e786fae794cc1af, 6 entries.

## Change request 1 (user review, 2026-12-06)

Five concerns, each verified in code before editing; all fixed:
1. how-to Auto-Refresh said **r** refreshes at any time; inside Task Detail
   `r` is Revert (`board_detail_screen.py:1482-1483`). Fixed: close the
   dialog and press **r** on the board.
2. Overview said **s** syncs with no view qualifier; `s` signs off a gate on
   a focused In-Flight card and picks a trail in By-Trail. Fixed: the bare
   key is removed; the bullet points to How to Sync with Remote for the key
   in each view.
3. Revert restores from git's index (`git checkout --`,
   `board_detail_screen.py:1970`), not necessarily the last commit. Fixed on
   the how-to and the reference; the notification text stays quoted.
4. The reload-before-save guarantee (how-to Edit metadata, reference Board
   Data Fields) is now limited to changes on disk before the reload; a write
   between reload and save can still be lost.
5. Reference Launch Dialogs opening now says the dialog opens except in the
   cases listed below the table (running agent/brainstorm window, direct
   pick fallback); the `p` row already said so.

Review round after change request 1 found three more, all confirmed and fixed:
- the palette's **Sync with Remote** runs `action_sync_remote`, so on a
  focused In-Flight card it signs off a gate too (`aitask_board.py:1939`,
  `:5150-5152`; Textual dismisses the palette before running the command).
  Stated in how-to Sync step 1 and the reference's sign-off paragraph. The
  behaviour itself is offered as a Step 8b follow-up;
- Revert (how-to and reference): `git checkout --` keeps staged changes, so
  both pages say it discards unstaged changes.
- the reference's Revert paragraph now gives the failure case: `Revert
  failed: <reason>` when git does not track the file yet but the board
  counts it as changed (checked in a scratch repo; a staged new file
  reverts cleanly).

## Change request 2 (user review, 2026-12-06)

Two concerns, both confirmed in code and fixed on the reference:
1. Board Data Fields: the reload-before-save keeps other fields already on
   disk, but re-applies the fields the operation changed over the disk value
   (`reload_and_save_board_fields`, `board_task_model.py:145-161`); stated,
   with the same-card move example.
2. The `p` row now includes the direct-launch fallback when the pick command
   cannot be resolved (`action_pick_task`, `aitask_board.py:4765-4781`).

## Moved facts

- how-to → reference (class A/B, 74 rows in `cuts.tsv`, all verified):
  column operations → `#column-management` / `#merging-columns`; marking
  rules and messages → `#marking-and-moving-tasks`; relationship outcomes →
  `#task-relationships`; sync results and limits → `#sync-results`; group
  storage → `#group-header-anatomy`; launch dialogs → `#launch-dialogs`;
  In-Flight lane rules and By-Trail costs → existing reference sections.
- overview → how-to / reference: launch, navigation keys, card field list,
  priority colours, base-view key list (22 rows).
- reference / how-to → `aidocs/framework/tui_conventions.md`
  `### Board code map: git, locks, settings layers` (class X, 11 rows in
  `moves_x.tsv`, all verified): `_task_git_cmd`, the porcelain scan, the
  scoped commit seam, `checkout --`, `os.remove` delete, archive
  `git rm -f`, `refresh_lock_map` / `aitask_lock.sh`, `PROJECT_KEYS` /
  `USER_KEYS`, `CycleField`.

## Final Implementation Notes

- **Actual work done:** the three board pages are restructured to their
  levels (overview 59, how-to 286, reference ~1050 lines), the reference
  receives the how-to's behaviour detail and five new sections plus a
  Color Palette section and a Task Detail keys paragraph, contributor-only
  detail moved to a board code map in `aidocs/framework/tui_conventions.md`,
  and about 60 wrong facts (planning, survival and claim checks) corrected.
- **Deviations from plan:** the overview's "How to Mark Tasks" link stays
  relative (link-checker control, documented in
  `documentation_conventions.md`), instead of the relref conversion the
  plan asked for on every link.
- **Issues encountered:** fix pass 1 added two bare `t<N>` placeholders that
  the site would have swallowed; caught by the re-review and recorded as a
  convention. The reference's Verifies removal had to be narrowed because
  of a code bug (below).
- **Key decisions:** review findings 1, 8, 20 and 22 kept as they were; the
  palette-sync sign-off was traced, not run, so the how-to only says to
  switch views before syncing on an In-Flight row.
- **Documentation review:** Step 8 round (key aa8b30df…, six passes on
  the frozen procedure and guide, then three more after change request 1 and one after change request 2; each pass's findings applied, then the
  edited pages re-reviewed, until a pass changed nothing but the one
  sentence it found wrong):
  - `tuis/board/_index.md`: level=ok, prose=ok, reader=not-run(cap)
    (fresh-reader runs on passes 1-3 used the budget of 3), claims=ok,
    unresolved 0.
  - `tuis/board/how-to.md`: level=ok, prose=ok, reader=not-run(not-beginner),
    claims=ok, unresolved 0.
  - `tuis/board/reference.md`: level=ok, prose=ok,
    reader=not-run(not-beginner), claims=ok, unresolved 0.
  - `aidocs/framework/tui_conventions.md`, `documentation_conventions.md`:
    prose=ok, claims=ok; one level finding each (no frontmatter `depth`),
    left as is: aidocs/ is the contributor surface and this task changed
    only the added sections.
  - No page was deleted or renamed. Excluded from the set by the user:
    `tuis/monitor/how-to.md` and `aidocs/applink/monitor_port_design.md`
    (another session's edits).
  - Late facts the review rounds added: the overview defines status and
    says locks are advisory; a sync commits task changes first but leaves
    some uncommitted, including the files of a task you locked from the
    board (its lock is anchored to the board's live tmux pane); the
    reference lists the In-Flight lane border colours and the lock reads on
    entering In-Flight; new files in an untracked directory get no
    modified marker.
- **Upstream defects identified:**
  - `.aitask-scripts/board/board_detail_screen.py:280-288` — with several Verifies entries the picker reuses DependencyPickerScreen, whose remove action on a not-found entry calls `_remove_dep_from_task` (`:1083-1088`) and edits `depends`, not `verifies`
  - `.aitask-scripts/board/aitask_board.py:2731-2735` — comment says `r` is the By-Trail refresh launch; it is `R`
  - `.aitask-scripts/board/aitask_board.py:4384` — on-screen move-refusal messages (also `:5688`) carry an internal task id, `(t1243_11)`
  - `website/content/docs/commands/codeagent.md:305` — still says `task-pick` (also L311) and that the board calls `ait codeagent invoke` directly; the operation is `pick` and the board opens a launch dialog (owner: t2258_6)
  - `.aitask-scripts/board/board_task_manager.py:779` — `git status --porcelain -- aitasks/` runs without `-uall`, so a new task file in an untracked directory (`?? aitasks/t130/`) is skipped: a parent's first uncommitted child gets no modified marker and cannot be committed with `c`
  - `.aitask-scripts/board/aitask_board.py:5150-5152` — the command palette's "Sync with Remote" (`:1939`) runs `action_sync_remote`, which on a focused In-Flight card records a human-gate sign-off (`_record_focused_human_gate("pass")`) with no confirmation instead of syncing; the palette dismisses before running the command, so focus is back on the card
- **Notes for sibling tasks:** t2258_16 (codebrowser + trails) can link the
  new board reference anchors (`#by-trail`, `#launch-dialogs`,
  `#task-relationships`, `#sync-results`) instead of restating board
  detail. Every fix pass needs its own claim re-check: each of the three
  passes here introduced a few new edge-case errors while fixing others.
