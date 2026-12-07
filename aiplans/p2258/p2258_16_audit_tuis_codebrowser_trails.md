---
Task: t2258_16_audit_tuis_codebrowser_trails.md
Parent Task: aitasks/t2258_doc_audience_levels_and_readable_prose.md
Sibling Tasks: aitasks/t2258/t2258_6_*.md, aitasks/t2258/t2258_7_*.md, aitasks/t2258/t2258_8_*.md, aitasks/t2258/t2258_14_*.md, aitasks/t2258/t2258_17_*.md, aitasks/t2258/t2258_18_*.md, aitasks/t2258/t2258_19_*.md
Archived Sibling Plans: aiplans/archived/p2258/p2258_*_*.md
Base branch: main
Output branch: main
plan_verified:
  - claudecode/opus5_5 @ 2026-12-07 11:58
---

# t2258_16 — TUIs audit: codebrowser + trails

## Context

This is the third of the six sequential TUI audit children that were split from
t2258_5. It audits the three `ait codebrowser` pages and the three `ait trails`
pages against `aitasks/metadata/doc_update_guide.md`. It uses the method in the
task body and the tools and safeguards of t2258_5 and t2258_15 (archived plan
`aiplans/archived/p2258/p2258_15_audit_tuis_board.md`, the direct template). The
pending plan was a skeleton; this is its verified, expanded form.

## Verification of the skeleton (verify path, 2026-12-07, main @ 3a607a439)

- **Shared-file gate at planning:** the six pages are clean against HEAD. So
  are the other files this plan writes: `aidocs/framework/tui_conventions.md`,
  `aidocs/framework/model_reference_locations.md`,
  `workflows/create-tasks-from-code.md`, `tuis/board/reference.md` and the
  guide. The dirty files in the tree (sitrep pages and helpers, `CLAUDE.md`,
  `shadow_agent.md`, `sitrep.md`) are out of scope. The last commits to these
  pages are t2258_11, t2335_3 and t2258_10.
- **Handed-over notes, checked:**
  - t2258_4: the codebrowser reference has § "Creating a task from the viewer"
    (L87) and § "Opening a file at a line range" (L110). The code check below
    confirms the `n` table.
  - t2258_10: `## Cross-repo entries` (L111) and `## Linked trails and the jump`
    (L227) are present. `#` is **not** a key in `ait trails`
    (`trails_app.py` binds none; the board declares it, `aitask_board.py:2315-2327`).
  - t2258_15 note (acknowledged): `tuis/board/reference.md` has
    `### Launch Dialogs` (L882), `### Sync Results` (L967),
    `### Column Management` (L696), `### Marking and Moving Tasks` (L755),
    `### Task Relationships` (L900) and `#### By-Trail` with its refresh-cost
    table (L295). The anchors exist. The codebrowser's `e` / `a` / `n` and
    trails' `T` / `R` / `p` dialogs link `board/reference#launch-dialogs`
    instead of restating it.
- **Inbound anchors** (Markdown grep; redone on the rendered HTML in Step 1):
  - `codebrowser#creating-tasks-from-code` (`workflows/create-tasks-from-code.md:64`)
    is the **only** heading this plan removes. The source ships a retarget
    to `codebrowser/how-to#how-to-create-a-task-from-a-selection` in the same
    commit (unit U-L).
  - `codebrowser/reference#creating-a-task-from-the-viewer`,
    `#opening-a-file-at-a-line-range`;
  - `trails/how-to#how-to-see-where-a-group-of-tasks-stands-in-a-trail`,
    `#how-to-move-a-wave-onto-the-board`;
  - `trails/reference#cross-repo-entries`, `#in-the-trail-selector`,
    `#linked-trails-and-the-jump`, `#what-each-refresh-reads`, `#tabs`, plus
    the internal anchors (`#task-highlight`, `#blocked-members`, `#the-jump`,
    `#when-the-checks-run`, `#launch-and-environment`, `#shortcut-scope`, and
    the dialog key sections).

  All of these keep their heading text (outcome `kept`). Page-level links
  come from about 30 places, including `content/_index.md`, and stay valid.
- **Pointers outside the site:**
  - `aidocs/framework/model_reference_locations.md:95` cites
    `codebrowser/how-to.md` line 197 for the `qa` default sentence. It is
    already stale: it quotes `sonnet4_6`, and the page now says `sonnet5_5`.
  - `.claude/skills/aitask-add-model/SKILL.md:258` names the same page with
    no line number.

  The `qa` default sentence stays on the how-to. The aidocs row is updated in
  Step 6 against the **final** how-to (after every review and fix pass): the
  line is found by grep and the text quoted from that version (U-X2).
- **No `main-concept` page.** All six pages are `intermediate` (`_index`,
  `how-to`) or `advanced` (`reference`). So the review runs with
  `--budget 0`, and no fresh-reader run is needed.
- **Tools:** I copied t2258_15's code into
  `/tmp/claude-1000/s/701426656259/scratchpad/tools/`. That covers `gate.sh`
  (with the `begin` and `release-unwritten` verbs), `make_pathspec.sh`,
  `iso_check.sh`, `check_anchors.py`, `check_citations.py`,
  `check_moves_x.py`, `check_retained.py` (shipping-version reader),
  `coverage.py`, `removed_blocks.py`, `inbound.py` and the briefs. No state
  files came with them.

### Code check at planning (two independent read-only agents; all ~130 claims)

Every fix below is re-checked in code when it is made.

**Codebrowser: wrong**

- `e` (explain) and history `a` (QA) do not open a terminal straight away.
  Both open the shared launch dialog first: `Explain <path>[ (lines a-b)]`
  (`codebrowser_app.py:1529-1555`) and `QA for t<id>`
  (`history_screen.py:402-450`). The dialog has Direct and Tmux tabs; the Tmux
  tab appears only when `tmux` is installed. Terminal-or-suspend applies only
  to **Run in terminal**, and to the direct launch used when the command
  cannot be resolved (`:1555`, `:450`).
- `PYTHON` is not read; the launcher overwrites it (`aitask_codebrowser.sh:12`).
  The override is `AIT_PYTHON`, and `AIT_USE_PYPY` is ignored
  (`require_ait_python`).
  - Resolution order: `$AIT_PYTHON`, then `~/.aitask/venv/bin/python`, then
    `~/.aitask/bin/python3`, then `python3` (`lib/python_resolve.sh:68-84`).
  - Python 3.11 or newer is required.
  - Missing `textual` / `pyyaml` **stops** the launch with "Missing Python
    packages … Run 'ait setup'"; it does not just warn.
- The info bar text is `Annotations: Generating... (N.Ns)`, then
  `Generated in N.Ns`, then `Annotations: <timestamp>`, plus
  `(outdated - r to refresh)` (`codebrowser_app.py:985-1030`). It is not
  `(generating...)`.
- The switcher list in how-to "tmux integration" is wrong: there is no
  Minimonitor entry, and Trails, Frozen Agent, Statistics, App Linker,
  Syncer and others are missing. Replace the list with a link to
  `tuis#navigating-between-tuis`.
- "For child tasks, sibling tasks and child task lists are shown": a child
  gets a Siblings section, and a parent gets a Children list
  (`history_detail.py:747-759`).
- `s` for siblings works only while the sibling-count field has focus
  (`history_detail.py:271`). The overview phrases it as working anywhere.
- Label filter: `o` and `r` are ignored while the search box has focus, which
  it has when the dialog opens. Press Down first
  (`history_label_filter.py:156-159,316-326`).
- **Escape clearing a selection (likely wrong; probe at edit time).** The
  app's priority Escape binding (`codebrowser_app.py:416,749-764`) takes the
  key first and only clears a non-empty file-search box. So the viewer's
  clear-selection (`code_viewer.py:87`) never runs, and a single click is
  what clears the selection.
  - The probe is a scratch Textual `run_test` script, not part of the repo.
  - If confirmed, the pages say "click a line to clear the selection", and the
    shadowed binding goes to Upstream defects.
  - If refuted, the Escape rows stay.
- The reference says the codebrowser needs a git repository. A non-git branch
  exists (`aidocs/framework/tui_conventions.md:186-199`). Check at edit time
  what non-git mode shows; state it, or keep the requirement.

**Codebrowser: incomplete**

- The Tab cycle is Recent Files → tree → search box → code viewer → detail
  (when visible) → Recent Files (`codebrowser_app.py:1312-1386`).
- The left sidebar has a **Recent Files** list (at most 15, kept in
  `.aitask-history/recently_opened_files.json`) above the tree, and a
  "Search files..." box. Neither is documented.
- Directories expand on Enter or a click, not on arrow keys.
- `n` and `a` are bound screen-wide, not only in the viewer or the detail
  pane.
- `D` does nothing while the pane is hidden.
- History: chunks of 20; `▼ Load more (N remaining) ▼`; "Commit date";
  Recently Opened holds at most 10; a background reload when the cache is
  older than 5 s ("History updated").
- Keys missing from the reference:
  - main screen: `R` (reset the tree), `V` (fullscreen plan), `w` (wrap),
    `c` (copy path, with `a` / `r` / Escape), `j`, `?`, and Escape clearing
    the search;
  - detail pane: Tab into the minimap, `Home` / `m`;
  - search box, history screen (`q`, `r`) and the history rows and fields;
  - label filter (Enter / Space toggles), sibling picker typing;
  - the launch-dialog keys, which link the board's `#launch-dialogs`.
- Undocumented environment variables: `EDITOR` (default `nano`) and
  `AIT_SKIP_TERMINAL_CHECK`.

**Codebrowser: confirmed true**

- The tree exclusions, dotfiles, widths, Monokai, the 8-colour palette,
  `D` widths and the plan-first detail pane.
- `H` resolution, `E`, `--focus` (span, clamping, warnings), the `n` table
  and dialog, the overlap fold, the cache layout, `dir_key` and `_root_`.
- Stale-run cleanup, `ait explain-runs`, the `TERMINAL` order, the
  legacy-terminal warning, and the `qa` default `claudecode/sonnet5_5`.

**Trails: wrong**

- `_index` table, "Writes `board_config.json` — Yes (board layout and
  settings)": the board writes columns and order to `board_config.json` and
  its settings to `board_config.local.json` (`board_task_manager.py:500-565`).
  `ait trails` writes neither.
- "The same lanes, cards and keys": the board's By-Trail view also has `#`,
  `b`, `n`, `c` and a search box (`aitask_board.py:2315-2327,2506-2510`);
  `ait trails` has none of them. This fact is also on
  `board/reference.md` L309 ("`m`, `M` and `S` exist only on the board"),
  which U-L corrects.
- `T`: on a ghost card it warns `T needs a live local task under focus`. With
  nothing focused the key is hidden (`trails_app.py:903,1166-1168`). This is
  wrong on the how-to (L84) and the reference (L28).
- `L` on a trail that is loading or failed: the key is hidden. The
  `Trail not loaded — nothing to search from` notice is reached only through
  a remap or the palette (`trails_app.py:1162-1165`).
- The refresh table says `s` / `Ctrl+R` read no task files. In fact the scan
  reads and hashes every active task file, parses again only the changed
  ones, and saves its discovery cache under `.aitask-cache/`
  (`lib/trail_discovery.py:356-390`, `board_trail_screen.py:1581`). Opening a
  newly chosen trail re-reads all task files (`:1743`).
- **Scan cost and "read-only", one wording everywhere.** Every place that
  describes the scan cost keeps the distinction between reading every task
  file and parsing only the changed ones: the trails how-to L81, the reference
  refresh paragraph (L87), and `board/reference.md` By-Trail `s` row, which
  already says it and is the model. Every read-only claim (`_index` Purpose
  L22-24, reference "Read-only" bullet L344) is scoped to what is actually
  never written: tasks, stored trails and the board's configuration files.
  The scan cache in `.aitask-cache/` is named as the one thing the scan
  writes.
- "Only a task read as `Done` stops being waited for": a released task (its
  required gates passed) also satisfies `depends:` edges. It still holds back
  later waves (`lib/trail_critical_path.py:31-35`).
- The "outside the trail" sentence has the direction reversed: it counts
  tasks that a highlighted or `»` task waits for
  (`trail_critical_path.py:508-511`).
- Banner `next`:
  - it names at most 2 tasks, then `+N`;
  - stale reads `next t12 (trail stale — R refreshes)`, with no `?`;
  - the others read `next? t12 (…)` (`lib/trail_overlay.py:208-223`).
- `--highlight-total`: the banner reads `(showing <count> of <n>)`, and a
  total below the id count is refused.
- `--highlight-direction`: the id must start with a letter or digit
  (`^[a-z0-9][a-z0-9_-]*`) and has at most 512 characters.

**Trails: omitted**

- Detail screen: `o` (description viewer), the Description and Close buttons,
  and `a` working only when something is withheld.
- A double-click on a card opens the detail screen.
- Linked-trails dialog: the Cancel button, and a click on a row.
- The `?` editor's extra rows.
- The jump notice `Jump to <handle> failed: <error>`.
- The `--task` outcome `t<id> not shown: trail <handle> did not load`.
- The checks after an `R` reload.

**Trails: confirmed true**

- Every other key and context, the selector, the tab marks, closing tabs,
  the single `R` watch, the cross-repo strings and the 10 s timeout.
- The highlight markers and texts, the 256 cap, the 120-character title.
- The link rules, 4 projects at a time with 30 s each, all dialog, notice
  and jump strings.
- The launch refusals, `TASK_DIR`, `j` → `i`.
- The read-only claims.
- `p` switching to a running agent window.

## Inventory (measured at 3a607a439, before any edit)

rows/em/bold/### = table rows, em dashes, bold spans, and `###`-or-deeper
headings. AP = Diátaxis anti-pattern.

| Page | Lines | rows/em/bold/### | depth | Type | Verdict | Violations |
|---|---|---|---|---|---|---|
| `codebrowser/_index` | 126 | 0/17/51/8 | intermediate (kept) | overview | **restructure** (condense) | AP1/AP2: a "Tutorial" (L18-113) repeats the how-to section by section (launching, layout, browsing, annotations, detail pane, history, explain, create) and the reference (tree exclusions, widths, Monokai, palette, history key list). Wrong facts: `e` launch, "(generating...)", child/sibling lists, `s` anywhere. The opening names Textual before the purpose. A "useful when…" run-up (L107). 17 em dashes, bold labels. Relative `Next` links. |
| `codebrowser/how-to` | 217 | 0/14/85/11 | intermediate (kept) | how-to | **restructure** | AP2: "How to Navigate Code" is a key list the reference owns; a "How it works" mechanism paragraph (git blame/log, cache path) belongs on the reference; dialog and placeholder strings; the history section is a long key tour (L138-187). Wrong: `e` and `a` launch routes, Escape, the label-filter focus, the switcher list, directories expanding on navigation. Prose: "This is the recommended workflow" (L106), "This is useful after…" (L65), bold step labels. Relative `Next` link. |
| `codebrowser/reference` | 180 | 64/6/7/14 | advanced (kept) | reference | **fix + destination** | Missing keys (see the code check), Tab cycle, the sidebar (Recent Files, search). Wrong: `PYTHON`, missing packages "warns", git requirement (to check). Contributor-only: the `ExplainManager` class name, the full `--gather` invocation, `git rev-parse` / `git ls-files`. Receives: layout facts, the history screen's behaviour, the annotation status texts, the launch-dialog link. |
| `trails/_index` | 53 | 11/16/8/0 | intermediate (kept) | overview | **minor** | A wrong table row (board config files); the "same keys" claim. The "Purpose" read-only paragraph lists four keys' behaviour that the reference owns (L24). 16 em dashes, relative links. |
| `trails/how-to` | 115 | 0/24/57/10 | intermediate (kept) | how-to | **minor + prose** | Wrong `T` no-focus warning. "How to Keep a Trail Current" restates part of the refresh table: keep the what-changed decisions and link the table. L81 "a repeat scan … re-reads only the task files and trails that changed" is wrong. The scan reads and hashes every active task file, parses again only the changed ones, and fetches only changed trails (`lib/trail_discovery.py:356-390`). This is fixed to the read-versus-parse wording. 24 em dashes, emphasis bold ("**what changed**", "**only after you confirm**", "**neither…**"), "Pressing only r" closing line. Relative links. |
| `trails/reference` | 346 | 145/47/12/14 | advanced (kept) | reference | **fixes** | The nine wrong facts and the omissions above; "Not available here" gains `#`, `b`, `n`, `c` and the search box. 47 em dashes as connectors; the "Why not here" column repeats itself ("Same —"). Relative links. |

## Steps

### Step 1: Shared-file gate, tools and anchors

Run the copied tools from the scratchpad and check that each one runs.
Re-run the t2258_15 self-test cases for `make_pathspec.sh`, `begin`,
`release-unwritten` and `check_retained.py` in a throwaway repo before first
use.

Units, one writer per file:

| Unit | Owner | Files | Fallback when a probe fails |
|---|---|---|---|
| U-CR | me | `codebrowser/reference.md` | nothing moves to it; the dependent passages stay on their source pages (`retained.tsv`) |
| U-TR | me | `trails/reference.md` | fixes deferred, ledger |
| U-X | me | `aidocs/framework/tui_conventions.md` (new `### Codebrowser code map`) | X passages stay on their source page, one `retained.tsv` row each |
| U-X2 | me (Step 6, last) | `aidocs/framework/model_reference_locations.md` (row L95) | row left as is, noted in the Final Implementation Notes |
| U-CH, U-CI | agent A (after U-CR, U-X) | `codebrowser/how-to.md`, `codebrowser/_index.md` | `deferred`, ledger |
| U-TH, U-TI | agent B (after U-TR, parallel with A) | `trails/how-to.md`, `trails/_index.md` | `deferred`, ledger |
| U-L | me | `workflows/create-tasks-from-code.md` (L64 retarget), `tuis/board/reference.md` (L309 key list) | `_index` keeps a `### Creating Tasks from Code` pointer heading; the board line goes in the ledger |
| U-G | me | `aitasks/metadata/doc_update_guide.md` (via `./ait git`) | lessons go to the Final Implementation Notes for t2258_8 |

Every write is `check` → `begin` → edit → `record`. A and B start on disjoint
file lists, asserted before they launch.

Fact classes, as in t2258_15:
- **A**: already on an owning site page; cite and link it.
- **B**: added to a reference first, then cut.
- **X**: contributor-only, to `aidocs/`.

A/B rows go in `cuts.tsv` (`check_citations.py`), and X rows in
`moves_x.tsv` (`check_moves_x.py` plus survival). A cut that cannot land
stays on its source page, with a seven-field `retained.tsv` row.

Anchors: build `anchors.tsv` from the rendered HTML of a HEAD-only isolated
build, with every externally linked codebrowser and trails anchor. All are
`kept` except `codebrowser#creating-tasks-from-code`, which is `removed`, with
its retarget source in the scoped list (`make_pathspec.sh` refuses
otherwise). Positive control: `iso_check.sh control --head-only`.

### Step 2a: U-CR, `codebrowser/reference.md` (me)

Each added fact is checked in code before it is written.

- **Keyboard Shortcuts:**
  - add the missing main-screen keys (`R`, `V`, `w`, `c` with its dialog, `j`,
    `?`, and Escape on the search box);
  - add a `#### File Search` table and a `#### Detail Pane` minimap row;
  - add the History Screen `q` / `r` and the row keys;
  - add the label filter's Enter / Space toggle and its focus rule;
  - add sibling-picker typing.
  - Correct the contexts of `n` and `a` (screen-wide), and of Escape, per the
    probe.
  - The launch dialog row links `board/reference#launch-dialogs` (same
    screen; guide: one reference page owns a shared screen).
- **Add `### Layout`** (class B from `_index`):
  - the sidebar (Recent Files, at most 15, and the tree), the tracked-files
    rule and exclusions, the dotfiles;
  - the width tiers (35/28/22), Monokai, the 8-colour gutter palette;
  - the info bar's annotation texts, the detail pane widths (30 columns, half
    the screen, the 80-column code floor), the Tab cycle.
- **Add `### Launching agents`** (class B): what `e` and `a` open (titles,
  Direct/Tmux, the window names `agent-explain-<file>` / `agent-qa-<id>`), the
  pre-flight binary check message, and the direct-launch fallback.
- **Add `### History Screen`** (class B from `_index` / how-to):
  - the two panes and Recently Opened (persistent, at most 10);
  - chunks of 20 and `Load more`;
  - the detail fields (Commit date; Siblings for a child, Children for a
    parent);
  - the state that `h` restores and `H` does not;
  - the background reload.
- **Annotation Data Pipeline:** keep the run-directory layout, `dir_key` and
  `_root_`, and the cleanup. Replace the `ExplainManager` name and the full
  `--gather` invocation with plain words ("the codebrowser runs the explain
  extractor on the directory's own files"); those move to U-X (class X).
- **Environment Variables:** replace `PYTHON` with `AIT_PYTHON` (the
  resolution order; PyPy is not used); add `EDITOR` (default `nano`) and
  `AIT_SKIP_TERMINAL_CHECK`.
- **Requirements:**
  - Python 3.11 or newer; missing packages stop the launch, and `ait setup`
    installs them;
  - the git repository requirement as the probe finds it;
  - drop the `git rev-parse` / `git ls-files` commands (moved to U-X).
- Prose: em dashes as connectors; relref `Next` link.

### Step 2b: U-TR, `trails/reference.md` (me)

- Fix the nine wrong facts and add the omitted keys, buttons and notices
  listed in the code check:
  - the `T` and `L` contexts;
  - the refresh table's `s` / `Ctrl+R` task-files cells, plus the sentence
    that opening a newly chosen trail re-reads the task files;
  - the released-task rule, with the `hard_prerequisite` exception, and the
    direction of "outside the trail";
  - the banner `next` (at most 2 plus `+N`, the stale form);
  - `--highlight-total` and `--highlight-direction`;
  - the detail screen `o` and buttons, the double-click, the linked-trails
    dialog's Cancel and click;
  - `Jump to <handle> failed: <error>`;
  - the `--task` "did not load" outcome;
  - the checks after an `R` reload;
  - the `?` editor rows.
- **Not available here:** add `#`, `b`, `n`, `c` and the search box. Rewrite
  the "Why not here" cells so they do not repeat each other.
- Prose: em dashes used as connectors (47) go; relref for the
  relative links.
- Headings keep their text (inbound anchors).

### Step 2c: U-X (me)

- `aidocs/framework/tui_conventions.md`: add `### Codebrowser code map`, after
  the codebrowser startup-focus material. It holds:
  - `ExplainManager` (`explain_manager.py`) with the exact extractor call
    (`--gather --source-key <dir_key> --no-recurse --max-commits 30`,
    `AITASK_EXPLAIN_DIR=.aitask-explain/codebrowser`);
  - the per-generation `aitask_explain_cleanup.sh` call and the startup
    cleanup;
  - the tree's `git rev-parse --show-toplevel` / `git ls-files`;
  - the priority Escape binding versus the viewer's clear-selection, if the
    probe confirms it.

  Each item carries file:line.
- The model-reference row is not touched here (U-X2, Step 6).

### Step 3: Rewrites (agents A and B, in parallel)

One brief per agent, built from t2258_15's `restructure_brief.md`, with the
guide sections and this plan's code-check lists inlined. Agents write only
after `gate.sh begin`.

- **`codebrowser/_index` (`intermediate`, overview), agent A:**
  - what the code browser is for, in one paragraph: reading a file beside the
    tasks that shaped it, and making a task from the lines you are reading;
  - the screenshot and the customizable-keys callout;
  - `## Launching` (`ait codebrowser`, one line on `ait setup`);
  - `## Layout`: four short items, no widths, theme or exclusion list, with a
    link to `reference#layout`;
  - `## What you can do`: one line each, linking the how-to sections
    (annotations, detail pane, history, explain, create a task, QA);
  - See also; relref `Next`.

  The `### Creating Tasks from Code` heading goes (U-L retargets its one
  inbound link). Target: about 50 lines.
- **`codebrowser/how-to` (`intermediate`), agent A:** every heading kept. Each
  section has a goal sentence and numbered steps with the reader's decisions.
  - Navigate Code: two steps, with the key list linked.
  - Select Lines: steps; clearing as the probe finds it.
  - View annotations: steps and the info-bar status in plain words; "How it
    works" cut to one sentence plus a link to `reference#annotation-data-pipeline`.
  - Detail pane: steps, with the strings linked.
  - Explain and QA: steps through the launch dialog (Direct or Tmux), with
    `board/reference#launch-dialogs` linked; the QA default sentence kept.
  - Create a task: steps kept (the reader decides the range and the
    `--auto-merge` edit).
  - History: steps for open, browse, details, open links, files, siblings,
    labels, with the per-field key tour linked to `reference#history-screen`
    and the label filter's Down-first step fixed.
  - tmux integration: the partial list replaced by a link to
    `tuis#navigating-between-tuis`.
  - relref `Next`. Prose fixes. Target: about 60% of the length.
- **`trails/_index` (`intermediate`), agent B:**
  - fix the table row (which files the board writes, and that trails writes
    neither) and add a row for the board-only By-Trail keys;
  - shorten the read-only paragraph to what the reader needs, linking the
    reference. The TUI never changes a task, a stored trail or the board's
    configuration files. The claim stays scoped that way, so it does not
    contradict the scan cache in `.aitask-cache/`.
  - The launch keys are described separately:
    - `T` / `R` start trail authoring, which shows its proposal and writes a
      trail only after you confirm;
    - `p` starts `/aitask-pick`, which claims the task (sets it to
      `Implementing`). Depending on the execution profile, that can happen
      without a further prompt.

    The same scoping applies to the trails how-to "How to Pick a Member" and
    the reference's `p` row and "Read-only" bullet. Check the current text
    there ("The launched workflow claims the task and plans it with you"; "`T`,
    `R` and `p` launch code-agent workflows, and those workflows write only
    after their own confirmations"); the second one is wrong for `p` and is
    corrected;
  - relref links; prose.
- **`trails/how-to` (`intermediate`), agent B:**
  - fix `T` (a warning on a ghost card; no effect with nothing focused);
  - L81: a repeat scan still reads every task file, but parses again only
    the changed ones and fetches only changed trails;
  - in Keep a Trail Current, keep the what-changed list as the reader's
    decision, cut the cost detail and link `reference#what-each-refresh-reads`,
    and drop the closing restatement;
  - fix emphasis bold and em dashes; relref links.

### Step 3b: U-L (me)

- `workflows/create-tasks-from-code.md:64`: the link and its text now point to
  `tuis/codebrowser/how-to#how-to-create-a-task-from-a-selection`.
- `tuis/board/reference.md:309`: change "`m`, `M` and `S` exist only on the
  board" to name `#`, `b`, `n` and `c` too. Re-check that line in code first.

### Step 4: Review and links

1. Independent `/aitask-docs-review <6 pages + U-X sections> --caller audit
   --budget 0`; then a fix pass; then re-review each fix pass until no new
   findings. Claim-check carried-over text as well as new text.
2. U-L: re-grep the inbound anchors in the rendered HTML.
3. Shipping-site link check: `iso_check.sh` on the derived list with
   `check_anchors.py` (exit 0); then `cd website && python3 check_links.py
   --build` (exit 0) and `python3 check_link_relevance.py`, opening every
   reported target into these pages.
4. Tests: `bash tests/test_docs_review_contract.sh`,
   `bash tests/test_docs_vocabulary_coverage.sh`,
   `python3 -m pytest tests/test_board_reference_doc_literals.py` (U-L touches
   the board reference). Then `grep -rn 'tuis/\(codebrowser\|trails\)' tests/`
   for any other test that pins these pages, and run it.

### Post-phase (risk mitigations)

1. [moved_fact_survival_check] Before the commit, an independent sub-agent
   compares every removed block (all six pages) claim by claim, with
   frozen-origin ids, against the shipping file set. Each claim is `moved`,
   `already-stated`, `corrected` (code file:line), `dropped` (with a reason)
   or `lost`.
   - Every `lost` claim is restored in a fix pass, and each fix pass gets its
     own survival run.
   - `moves_x.tsv` rows are verified in their shipping `aidocs/` sections.
   - `coverage.py`, `check_citations.py` and `check_moves_x.py` exit 0.
2. [claim_check_carried_text] After the last fix pass, an independent agent
   checks every factual claim on the six final pages and the U-X section
   against `.aitask-scripts/`, carried-over text included. Each `wrong` claim
   is fixed or dropped with a reason. Each fix pass gets a re-check of its
   changed claims, ending with zero open `wrong`.

### Late-change rule (binding from Step 4 to the commit; carried from t2258_5)

The checks above certify file **contents**, not just a file list. Any of
these events makes them stale:
- a write to a listed file after its last check: a review fix pass, a Step 6
  reopen, U-X2, a Step 8 review edit or a change request;
- a file added to or removed from `commit_pathspec.txt`;
- a `gate.sh check` that finds a file differing from its recorded `last`.

After any such event, before the commit prompt:

1. Regenerate `commit_pathspec.txt` with `make_pathspec.sh`. It refuses
   unrecorded edits. Record the new sha.
2. Re-run on the **late change set**, read from the shipping versions (the
   gate's `last` for written files, `HEAD` otherwise):
   - `removed_blocks.py` / `coverage.py` on the changed pages;
   - `check_citations.py` (A/B rows) and `check_moves_x.py`;
   - `check_retained.py`;
   - a survival run over the blocks that edit removed;
   - a claim re-check of the claims it changed;
   - `/aitask-docs-review` on the changed pages.
3. Re-run the isolated shipping-site link check (`iso_check.sh` with
   `check_anchors.py`) on the regenerated list, then
   `check_links.py --build`, and `check_link_relevance.py` when a link was
   added or retargeted.
4. Re-run any test that pins a changed page (Step 4 item 4).
5. **QA citation re-read (once U-X2 has run).** Any change to the shipping
   `codebrowser/how-to.md` triggers this, whatever the change is, because an
   insertion above the sentence shifts its line without changing any claim.
   Grep the `qa` default sentence again and compare its line number and text
   with `model_reference_locations.md` L95. Refresh the row if they differ;
   that refresh is itself a late change and goes through steps 1-4. The
   final verification and the commit guard both repeat this comparison.

The Step 8 documentation review and the commit guard take their file set
from that same regenerated `commit_pathspec.txt`, never from a hand-typed
list.

**Content evidence, not list evidence.** `commit_pathspec.meta`'s sha covers
only the list of paths. Editing a listed file keeps that sha, and `record`
overwrites the gate's `last`, so neither one can show that a check saw the
bytes that ship. A new scratch tool closes this gap:

- **`content_manifest.sh`** (Step 1, self-tested) writes
  `content_manifest.tsv`, one `path<TAB>sha256` row per entry of a freshly
  regenerated `commit_pathspec.txt`. Each sha is of the file's shipping
  bytes: the working file, which must also pass `gate.sh check`. It prints
  `MANIFEST:<sha256 of the tsv>`.
- **One final validation record, `final_validation.txt`.** Written by a final
  validation pass that runs, in one go and with no edit in between, every
  check that certifies shipping content:
  - `check_citations.py`, `check_moves_x.py`, `check_retained.py`,
    `coverage.py`;
  - `iso_check.sh` with `check_anchors.py`, then `check_links.py --build`;
  - the Step 4 tests;
  - the QA citation comparison.

  The record holds the snapshot those checks saw:
  - `base=<HEAD commit>`: `iso_check.sh` builds the rest of `website/` from
    HEAD, so a commit landing in between changes the site under the check
    without changing any manifest row;
  - `overlay=<MANIFEST>`: the content manifest of the files laid over that
    base, which are exactly the `code` entries `iso_check.sh` overlaid;
  - one `PASS` line per check.

  Judgement checks (survival, claim check, docs review) are not replayed
  here. They are covered by the late-change rule, which re-runs them on
  every change after their last run, so the final pass runs only after the
  last of them.
- **Commit guard, working-tree inputs.** The Step 8 commit stays
  path-scoped (`git commit -- <paths>`), which takes the working-tree content
  of tracked paths. Nothing is staged by hand in this shared checkout, and the
  index is not compared. Just before the commit, the guard recomputes the
  manifest from the working-tree files and requires that HEAD still equals
  `base`. If it does not, `git diff --quiet <base> HEAD -- website/` must
  hold. Otherwise the final validation pass is re-run on the new base before
  the commit. A manifest mismatch sends the change back through steps 1-4.
  The existing documentation guard of the shared workflow runs unchanged.

Self-test of `content_manifest.sh`, in a throwaway repo:
- edit a listed file after `record`: the manifest changes while the pathspec
  sha does not;
- leave the files untouched: the manifest is stable;
- leave an unrecorded edit: the tool refuses;
- a path-scoped `git commit -- <path>` with an index still holding older
  text commits the working-tree bytes the manifest names.

### Step 5: Lessons into the guide (U-G)

Add only what this group shows and the guide lacks. Candidate: "when two TUIs
open the same launch dialog, state the dialog once on the owning reference
page; a page that says a key 'opens a terminal' usually predates the dialog".
Skip it if the existing "two TUIs share one screen" text already covers it.

### Step 6: Depth, ledger close-out, prepare for review

1. `depth:` stays on all six pages.
2. Ledger close-out with the t2258_5 reopen loop.
   - Re-check every ledger entry and every `retained` / `deferred` row.
   - Reopen any entry that has become editable.
   - Loop until a pass changes nothing; ask the user after two passes.
   - Only if something is still blocked, create one
     `audit_deferred_pages_tuis_codebrowser_trails` child of t2258
     (`--no-sibling-dep`), reusing an existing one.
3. U-X2: with every page final, find the `qa` default sentence in the
   shipping `codebrowser/how-to.md` by grep. Update
   `model_reference_locations.md` L95 to that line number and that quoted text,
   then confirm both by re-reading the shipping how-to at that line. This is
   a late change, so the late-change rule applies.
4. Regenerate `commit_pathspec.txt` with `make_pathspec.sh` and record the
   evidence in this plan's Step results. Then apply the late-change rule to
   everything changed since the Step 4 checks. Commit nothing here, and never
   `git restore` in this shared worktree.
5. The commit happens at Step 8 of the shared workflow. It uses the pathspec
   from `commit_pathspec.txt`, and the late-change rule governs any review
   edit made there. The message is
   `documentation: Audit and restructure the codebrowser and trails TUI pages (t2258_16)`.
   Plan and guide go through `aitask_task_commit.sh`.
6. Upstream defects for Step 8b: the shadowed Escape binding, if the probe
   confirms it. Notes for Step 8e: t2258_17 (sitrep), since sitrep's `z`
   opens trails with `--task` / `--highlight` and the reference sections it
   can link are `#task-highlight` and `#launch-and-environment`.

## Verification

- The inventory, the moved-fact table and the ledger outcomes are in this
  plan.
- `check_links.py --build` exits 0. The isolated shipping-site check passes,
  with every `anchors.tsv` row `kept`, or `removed` with its retarget
  shipped.
- All six pages carry `depth:` (`intermediate` × 4, `advanced` × 2).
- No codebrowser page says `e` or `a` opens a terminal directly, and none
  names `PYTHON`, `(generating...)`, a Minimonitor switcher entry, or
  `ExplainManager`.
- No trails page says the board writes its settings to `board_config.json`,
  or that `T` warns with nothing focused.
- Every scan-cost statement keeps the distinction between reading every task
  file and parsing only the changed ones. Every read-only claim is scoped to
  tasks, stored trails and board configuration.
- The model-reference row (L95) names the line and quotes the text of the
  shipping `codebrowser/how-to.md`. It is re-compared at final verification
  and again by the commit guard, after any later how-to change.
- `final_validation.txt` records `base` (HEAD) and `overlay` (the per-file
  content manifest, not the pathspec list sha) with a `PASS` for every
  content check, and no judgement check ran after it. Immediately before the
  path-scoped `git commit -- <paths>`, the guard finds the working-tree
  manifest equal to `overlay`, and HEAD equal to `base` or with no
  `website/` change since it. Otherwise the final pass is re-run first.
- The trails pages promise a confirmation before writing only for trail
  authoring (`T`, `R`). `p` is described as starting a pick workflow that
  claims the task, which may happen without a further prompt under a
  profile that auto-confirms the selection.
- The reference's "Not available here" lists `#`, `b`, `n`, `c`.
- `check_citations.py`, `check_moves_x.py`, `check_retained.py` and
  `coverage.py` exit 0 on the final shipping set. Survival has no unresolved
  `lost`; the claim check has no open `wrong`.
- `test_docs_review_contract.sh`, `test_docs_vocabulary_coverage.sh` and
  `test_board_reference_doc_literals.py` pass.
- At most one `audit_deferred_pages_tuis_codebrowser_trails` child exists.

## Risk

### Code-health risk: medium
- Cutting the codebrowser overview's tutorial (~75 lines) and about 40% of the how-to could lose a key, string or condition · severity: medium · → mitigation: inline post-phase moved_fact_survival_check
- Planning already found ~20 wrong facts carried over from older text (launch routes, `PYTHON`, status texts, the waiting rule); copying one onto a reference makes it look authoritative · severity: medium · → mitigation: inline post-phase claim_check_carried_text
- Removing `codebrowser#creating-tasks-from-code` or renaming another heading breaks an inbound `#fragment` that `hugo build` does not catch · severity: low · → mitigation: covered by the U-L retarget, `anchors.tsv` and the isolated `check_anchors.py` run

### Goal-achievement risk: low
- The Escape claim rests on reading code; stating it wrong in either direction misleads readers · severity: low · → mitigation: covered by the Textual `run_test` probe before the claim is written

Reassessed after inlining both post-phases: levels unchanged (fact loss and
wrong carried facts are reduced, not removed).

### Planned mitigations
- timing: post-phase | name: moved_fact_survival_check | type: test | priority: medium | effort: medium | inline_risk: low | added_complexity: low | addresses: fact loss in the cuts and fix passes | desc: claim-level comparison of every removed block with the shipping file set by an independent sub-agent, before commit
- timing: post-phase | name: claim_check_carried_text | type: test | priority: medium | effort: medium | inline_risk: low | added_complexity: low | addresses: wrong carried-over facts made authoritative | desc: independent code check of every factual claim on the final pages, carried-over text included, before the review prompt

## Post-implementation

Step 8 of the shared workflow: gates, the documentation review round, user
review, the commit check, the commit behind the final guard, the plan and
guide commit, and the Step 8e notes. Step 9 archives t2258_16; the parent
t2258 stays open.

## Step results (implementation, 2026-12-07)

- **Rewrites:** codebrowser `_index` 126 → 61 lines (Tutorial removed,
  including `### Creating Tasks from Code`; its inbound link retargeted in
  `workflows/create-tasks-from-code.md`); codebrowser how-to 217 → 135 lines,
  every heading kept; codebrowser reference rewritten (Keyboard Shortcuts
  with nine subsections, new Layout, Launching agents, History Screen); trails
  `_index`, how-to and reference fixed in place.
- **U-X:** `aidocs/framework/tui_conventions.md` § Codebrowser code map
  (contributor facts moved out of the reference; 4 `moves_x.tsv` rows).
- **U-G:** `doc_update_guide.md` gained the scoped read-only / per-launch
  write-claim rule.
- **U-X2:** `model_reference_locations.md` row → how-to line 122, quoting
  `sonnet5_5`; verified against the shipping how-to.
- **Escape probe:** confirmed. The app's priority Escape binding
  (`codebrowser_app.py:416`) shadows the viewer's clear-selection
  (`code_viewer.py:87`); pages say "click a line to clear the selection".
- **Checks, Step 4:** docs review (2 prose findings, fixed); survival over
  372 removed blocks, 1 lost fact (the no-file detail-pane placeholder),
  restored; claim checks: 24 wrong in the first round, then 7, 5 on the fix
  passes, all fixed (three fix passes, each re-checked under the late-change
  rule).
- **Ledger:** `tuis/board/reference.md` was dirty from another session at
  claim and at close-out; its one-line change (name `#`, `b`, `n`, `c` as
  board-only By-Trail keys) went to the new child t2258_20. After t2439
  (f4387a6f9) committed that session's edits, the page was reopened per the
  ledger rule and both t2258_20 changes landed here (Change Request 3);
  t2258_20 was merged into t2258_16.

### Deviations from the plan

- The codebrowser search box sits at the top of the code pane, not in the
  sidebar; the reference states the code's layout.
- There is no per-generation `aitask_explain_cleanup.sh` call; cleanup runs
  only at startup. The code map omits it.
- U-L's `board/reference.md` edit was deferred, then made in this task once
  the page became editable (Change Request 3).
- The trails reference no longer mentions the `Trail not loaded — nothing to
  search from` notice: no key, remap or palette entry reaches it
  (`check_action` hides `L`; no palette command), so it is a defensive guard.
- A few edge cases were narrowed rather than spelled out after review rounds
  kept widening them (history `Tab` with an empty Recently Opened; `V` with
  a hidden pane).

### Upstream defects (Step 8b)

- `codebrowser_app.py:416` — the app's priority Escape binding shadows
  `code_viewer.py:87`, so Escape never clears a line selection.
- `board_trail_screen.py:1321-1322` — the comment says the palette and a
  remap reach `action_trail_linked` directly; neither does (`check_action`
  gates both, and no palette command exists), so the notice it guards is
  unreachable.

## Post-Review Changes

### Change Request 1 (2026-12-07 13:40)
- **Requested by user:** verify four review concerns and fix the valid ones:
  trails task-file reads by `d` / `R`; scan-cache savings stated as
  unconditional; the code map's Escape description; the codebrowser "does not
  use PyPy" claim.
- **Changes made:** trails reference refresh table (`d`, `R`, `s`, `Ctrl+R`
  rows) and a new sentence separating the three kinds of task-file read (cards
  by `r`, the freshness check, highlight states); scan paragraph states the
  default cache directory, `AIT_TRAIL_CACHE_DIR`, `AIT_TRAIL_CACHE=0` and when
  work is done again; trails `_index` and how-to qualifiers; codebrowser
  reference Python line; aidocs code map Escape description. t2258_20 gained
  the matching board By-Trail `s` row.
- **Files affected:** `website/content/docs/tuis/trails/{reference,_index,how-to}.md`,
  `website/content/docs/tuis/codebrowser/reference.md`,
  `aidocs/framework/tui_conventions.md`; task file t2258_20.
- **Concern resolutions:**
  - Trails refresh reads — fixed (trails/reference.md `#what-each-refresh-reads`):
    the drift check runs `aitask_trail_gather.sh drift`
    (`board_trail_view.py:501-502`), started by `_start_session_drift`
    (`board_trail_screen.py:1779-1787`), which reloads the task trees.
  - Trails scan cache — fixed (trails/reference.md, `_index`, how-to):
    `trail_discovery_cache.py` docstring and `:103`, `:180-184`.
  - Codebrowser Escape — fixed (aidocs/framework/tui_conventions.md code map):
    `codebrowser_app.py:749-764` has no main-screen branch.
  - Codebrowser Python — fixed (codebrowser/reference.md environment
    variables): `aitask_codebrowser.sh:12` calls `require_ait_python`, not
    `require_ait_python_fast` (`python_resolve.sh:197-209`).
- **Follow-up checks on the fixes (late-change rule):** the re-checks of the
  change-request edits found the new wording itself too broad, fixed in two
  more passes: the freshness check redraws the cards (adds the freshness
  marks) but does not change their statuses; the "three purposes" sentence was
  narrowed to the freshness check's own read, with "When the checks run" as the
  trigger list (now also naming the fetch after a started `T` launch); the `R`
  fetch follows a started launch only; the reload happens within about 30
  minutes under the watch rules in Tabs; "every trail fetched" applies to any
  checkout the cache cannot place, such as a linked worktree without its own
  `.aitask-data`; a scan's only write is in the working tree, while a trail on
  the git-branch artifact backend can be fetched from `origin` into the
  repository; in a highlight tab `r` starts the cross-repo check, not the
  freshness check; loading a file also resets a codebrowser selection. Final
  survival: 463 removed blocks, 0 uncovered, 0 lost; final claim check: 0
  wrong.

### Change Request 2 (2026-12-07 15:30)
- **Requested by user:** verify that the trails `R` row overstates "no
  re-fetch when the launch fails".
- **Changes made:** the `R` row now gives the reload timing per launch route
  (**Run in terminal**: as soon as the command is handed over, before it is
  known whether the agent starts; **Run in tmux**: once its window is created;
  a tmux launch that fails at once fetches nothing); the two trigger lists say
  "the fetch that follows an `R` / `T` launch" instead of "a started launch".
- **Files affected:** `website/content/docs/tuis/trails/reference.md`.
- **Concern resolutions:** Trails R launch failure — fixed (trails/reference.md
  `#what-each-refresh-reads`): `_finish_trail_launch`
  (`board_trail_screen.py:2121-2138`) skips the re-fetch only when `launch()`
  returns `False`, which only an immediate tmux error does (`:2072-2078`); a
  Direct launch returns a Worker and counts as launched.

### Change Request 3 (2026-12-07 15:45)
- **Requested by user:** after t2439 (f4387a6f9) committed the other session's
  board-page edits, `tuis/board/reference.md` became editable; the user chose
  to make the two deferred lines in t2258_16 (ledger reopen rule) instead of
  leaving them to t2258_20.
- **Changes made:** `board/reference.md` By-Trail intro names `#`, `b`, `n`,
  `c` and the search box as board-only keys (links
  `trails/reference#not-available-here`) and says "In `ait trails`" where the
  old "There" was ambiguous; the By-Trail `s` cost row qualifies the cache
  saving (default location, usable entries, which checkouts fetch every
  trail; links `trails/reference#what-each-refresh-reads`). t2258_20 was
  merged into t2258_16 (`aitask_fold_mark.sh`, commit a9c2c32c3); its file is
  deleted at archival.
- **Files affected:** `website/content/docs/tuis/board/reference.md`; task
  files t2258_16, t2258_20.
- **Concern resolutions:** none (a scope decision, not a concern).

## Final Implementation Notes
- **Actual work done:** the six codebrowser and trails pages were audited
  against the doc-update guide. Codebrowser `_index` and how-to were
  restructured: the overview tutorial was removed and the how-to now has goal
  sentences and numbered steps. The codebrowser reference was rewritten (full
  key tables, Layout, Launching agents, History Screen, environment and
  requirements fixed). The trails pages were fixed in place (refresh table,
  scan cache, `T` / `L` contexts, highlight banner, released tasks, Not
  available here). Contributor-only facts moved to the
  `aidocs/framework/tui_conventions.md` codebrowser code map. Also changed:
  - the inbound link in `workflows/create-tasks-from-code.md`, retargeted;
  - the `model_reference_locations.md` row, now at how-to line 122;
  - two board reference lines (board-only By-Trail keys, `s` cache
    condition);
  - one guide rule on scoped read-only and write claims.
- **Deviations from plan:** see "Deviations from the plan" above. The board
  lines were deferred, then done here. The unreachable `L` notice was dropped.
- **Issues encountered:**
  - Claim checks kept finding wrong facts, in carried-over text and in fixes
    alike: 24 in the first round, then 7, 5, and later small ones. Every fix
    pass was re-checked under the late-change rule.
  - Review rounds kept widening edge-case wording. It was narrowed instead,
    for example the rebinding paragraph names the `?` editor as the authority.
  - Another session's edits held `board/reference.md` until t2439 landed.
  - HEAD advanced four times. Each time the commit check passed, and when
    `website/` had changed the final validation was re-run.
- **Key decisions:**
  - One launch-dialog description, owned by `board/reference#launch-dialogs`
    and linked from both TUIs.
  - The Escape behaviour was settled by a `run_test` probe: click to clear a
    selection.
  - t2258_20 was merged into t2258_16 instead of being left open (user
    choice).
- **Documentation review:** 10 pages in the set, all `SET:current`, 0 open
  findings at commit.
  - codebrowser `_index` / how-to / reference, trails `_index` / how-to /
    reference, `tuis/board/reference.md` (only this task's two edits were
    judged), `workflows/create-tasks-from-code.md`, `tui_conventions.md` and
    `model_reference_locations.md`.
  - Every page: level=ok, prose=ok, reader=not-run(not-beginner) (no
    beginner-level page), claims=ok.
  - Unresolved findings: none.
  - Deleted or renamed pages: none. The one removed heading,
    `codebrowser#creating-tasks-from-code`, has its only inbound link
    retargeted.
  - Final checks:
    - survival: 470 removed blocks, 0 uncovered, 0 lost;
    - claim check: 0 wrong;
    - final validation on base 759817547 with overlay ca599b73…: 11/11 PASS
      (citations, moves, retained, coverage, isolated anchors, check_links,
      four doc tests, QA citation).
- **Upstream defects identified:**
  - `.aitask-scripts/codebrowser/codebrowser_app.py:416` — the priority
    Escape binding takes the key before `CodeViewer`'s own `escape` →
    `clear_selection` binding (`code_viewer.py:87`), which is therefore dead;
    Escape never clears a line selection.
  - `.aitask-scripts/board/board_trail_screen.py:1321-1322` — the comment
    claims the palette and a remap reach `action_trail_linked` directly.
    Neither does (`check_action` hides `L`, and no palette command exists),
    so the `Trail not loaded` notice it guards is unreachable.
- **Notes for sibling tasks:**
  - Claim-check carried-over text as well as new text: most wrong facts came
    from older pages.
  - Narrow wording when review rounds widen an edge case, and link the
    reference section that owns it.
  - A shared screen (the agent-launch dialog) is described once, on
    `board/reference#launch-dialogs`.
  - For t2258_17 (sitrep): sitrep's `z` opens trails with `--task` /
    `--highlight`. Link `trails/reference#task-highlight` and
    `#launch-and-environment` instead of restating them.
  - A page held by another session goes in the ledger; reopen it as soon as
    it is clean (here after t2439).
