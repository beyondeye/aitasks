---
Task: t2258_5_audit_tuis.md
Parent Task: aitasks/t2258_doc_audience_levels_and_readable_prose.md
Sibling Tasks: aitasks/t2258/t2258_6_*.md, aitasks/t2258/t2258_7_*.md, aitasks/t2258/t2258_8_*.md, aitasks/t2258/t2258_14_*.md
Archived Sibling Plans: aiplans/archived/p2258/p2258_*_*.md
Base branch: main
Output branch: main
plan_verified:
  - claudecode/opus5_5 @ 2026-12-04 09:57
---

# t2258_5 — TUIs audit: monitor + minimonitor (the rest split into siblings)

## Context

This child audits `website/content/docs/tuis/` against the level model in
`aitasks/metadata/doc_update_guide.md` ("Reader levels", "Page types", "How a
subject spans levels", "Prose rules"). It uses `/aitask-docs-review` (named
`aitask-docs-review`, not `aitask-doc-review`; note from t2258_2) and the binding
method in the task body. The pending plan was a skeleton.

## Verification of the existing plan (verify path, 2026-12-03, main @ ef1db06ae)

- **The section is far too large for one session, so it is split** (user
  decision, 2026-12-03: six parts by TUI family, strictly sequential). It has
  35 pages and about 8,600 lines. For comparison, t2258_13 needed a full session
  and ten fix passes for 9 pages and 755 lines. This child keeps **monitor +
  minimonitor** (5 pages, 1,604 lines, plus one new page). It is first because
  the task names its example (`minimonitor/how-to` auto-despawn), the t2258_1
  and t2258_11 notes target these pages, and `monitor/reference` owns the
  shadow concern picker that other TUI pages link to.
- **Minimonitor has no reference page.** Its 544-line how-to carries the full
  key table, card anatomy, the phase table, the auto-recheck banner tables, the
  loop-log fields, mark storage and filter-sharing rules. The t2258_1 note
  assumes `tuis/minimonitor/reference.md` exists; it does not. This child
  creates it (`advanced`), mirroring `monitor/reference.md`'s front matter.
- **Auto-close is described wrongly** in both `minimonitor/how-to.md:23` and
  `minimonitor/_index.md:68`, and verified against the code: it needs
  `AUTO_CLOSE_CONFIRMATIONS = 2` consecutive *verified* solitary sightings
  (`.aitask-scripts/monitor/minimonitor_app.py:185-194`, `_check_auto_close`
  `:2449-2486`). A failed or incomplete listing, or a listing without its own
  pane, or another pane still present resets the count. No check runs in the
  first 5 s after mount (`:2339-2341`). No deadline holds.
- **There are two close routes, not one** (plan review 2026-12-03, concern 1,
  confirmed in code). The self-close above is the **backstop**. The main route
  is the agent pane's `pane-died` hook. `maybe_spawn_minimonitor` arms it after
  every split (`.aitask-scripts/lib/agent_launch_utils.py:3265-3275`), and
  `attach_companion_cleanup_hook` (`:2739-2800`) sets `remain-on-exit on` plus
  a pane-scoped hook running `.aitask-scripts/aitask_companion_cleanup.sh`.
  When the agent pane dies, that script:
  - kills every shadow and scratchpad bound to it, session-wide;
  - counts the *real* agent siblings left in the window. Companions
    (`@aitask_monitor_kind`) and bound helpers do not count; a frozen stand-in
    does;
  - with none left, kills the minimonitor at once, even though other panes
    (companions, helpers) were still present when it ran;
  - with a real sibling left (a user shell, another agent), keeps the
    minimonitor;
  - abstains entirely when the dying pane is a frozen stand-in.

  The hook is armed only when the split ran and the agent pane was identified
  (`:3265-3275`). A minimonitor started by hand, or one whose hook was never
  armed, has only the self-close. The self-close counts **every** other pane in
  its window, shadow, scratchpad and companions included
  (`discover_window_panes_async`, `monitor_core.py:3734-3747`, unfiltered;
  `minimonitor_app.py:2482`). The two routes therefore count panes differently
  (plan review round 2, concern 1).
- **"A new one opens with the next agent you launch" is not guaranteed.**
  `maybe_spawn_minimonitor` (`:3117-3283`) skips the split in these cases:
  - `tmux.minimonitor.auto_spawn: false` (unless the request is explicit, as
    with the switcher's Shift+M);
  - the window name does not start with one of
    `tmux.minimonitor.companion_window_prefixes`, which defaults to `agent-`
    and `create-` and is **not** the monitor's agent prefix, as both pages say;
  - the window has a TUI name or starts with `brainstorm-`;
  - the window lookup fails or the per-server spawn lock times out;
  - the check-and-split refuses because a companion is present or the pane
    limit is reached.

  Callers of the spawner (round 2): board, trails and the board's trail screen,
  codebrowser and its history screen, brainstorm, syncer, monitor, minimonitor
  `p`, the sitrep TUI, the TUI switcher, frozen-agent restore and reopen
  (`lib/agent_restore.py`, `lib/agent_reopen.py`), shadow and sitrep spawns in
  `monitor_core.py`, and the interactive agentcrew runner
  (`agentcrew/agentcrew_runner.py:472`). The pages' four-item list is
  incomplete. Each of these facts is checked again in code at edit time.
- **Shared-file gate at planning:** every page in this section is clean
  (`git status --porcelain website/content/docs/tuis aidocs` is empty). The
  dirty files in the worktree (`.codex/config.toml`, `CLAUDE.md`, `.mark`,
  `sitrep_close.py`, a sitrep test) are out of scope. In-flight tasks whose text
  names these pages: t2424 (minimonitor screenshots), t2415 (harvest key),
  t2352 (frozen sitrep badge), t2285 (phase ledger), t1576 (shadow stale
  banner). The per-file gate runs before every write. These pages carry no
  `<!-- screenshot: -->` markers; `static-img` lines are left untouched.
- **Inbound anchors** (grep of `website/content aidocs .claude/skills`): 23
  distinct anchors into these pages, among them `monitor/reference#the-shadow-concern-picker` (5),
  `monitor/how-to#how-the-shared-status-server-works` (4),
  `minimonitor/how-to#how-to-read-the-agent-list`, `#how-to-run-the-auto-recheck-loop`,
  `#how-to-mark-an-agent-as-prioritized`, `#how-to-add-a-minimonitor-beside-any-tui`,
  `#how-to-pick-shadow-concerns`, `#how-to-launch-a-shadow-agent` and
  `#how-to-open-a-scratchpad`. A heading that is renamed or moved has every one
  of its inbound links retargeted in the same unit. The grep runs again before
  any rename.
- **Facts from earlier children** (acknowledged notes): t2258_9 says the
  frozen cyan `F` is on both how-tos but not on `monitor/reference`, and the
  `h` row is too long for a table cell. t2258_11 moved the picker rules into
  `monitor/reference#the-shadow-concern-picker` and deferred findings on
  `minimonitor/how-to` L221-245, L289-306, L312, L243/L254 and em dashes;
  `minimonitor/_index` L84; `monitor/how-to` L186-222, L218, L178/L216 bold, em
  dashes; `monitor/reference` bold at L80/99/115/119/159 and em dashes at
  L131-132/147-148.
- **No `main-concept` page** in this child. All are `intermediate` or `advanced`,
  so `--budget 0` (no fresh-reader runs).
- **Tools:** the t2258_13 scratchpad set survives at
  `/tmp/claude-1000/-home-ddt-Work-aitasks/ca28a0e5-a4ff-40b2-a66b-9c216d4c0aa9/scratchpad/`
  (`gate.sh` with `probe`/`probe-new`/`refresh`/`release-unused`,
  `check_citations.py`, `check_retained.py`, `coverage.py`). They are copied into
  this session's scratchpad. If they are missing, rebuild them from p2258_13
  Step 1.

### Plan review by the user (2026-12-03), four concerns, all confirmed

1. **Minimonitor lifecycle (blocking).** The `pane-died` cleanup hook is a
   second close route. It can close the minimonitor while companion or helper
   panes remain, and automatic spawning can be skipped. Confirmed in
   `agent_launch_utils.py` and `aitask_companion_cleanup.sh`. Addressed in the
   verification bullets above, Steps 2b, 2c, 3 and 5, and Verification.
2. **Inbound anchor moves (blocking).** `commands/setup-install.md:132` links
   `monitor/how-to#how-the-shared-status-server-works` from outside this
   child's units. Addressed by Anchor preservation (pointer by default) and
   `check_anchors.py` on shipping versions (Step 1, Step 4.2, Verification).
3. **Sibling dependency (blocking).** The t2258_6 rewire was never committed.
   Addressed in Step 0.3–0.4 (scoped commit, check from `HEAD`).
4. **Late page reopen (blocking).** A page that becomes editable at close-out
   could skip review, survival and link checks. Addressed by the Step 6.2
   reopen loop over the late change set.

### Plan review by the user (2026-12-03), round 2, three concerns, all confirmed

5. **Lifecycle wording (blocking).** The exit cleanup applies only when its
   hook is installed. It does not count companions or bound helpers, while the
   standalone self-close counts every pane. The agentcrew runner and several
   other non-listed launches also spawn companions. Addressed in the
   verification bullets, Step 2b's Lifecycle (opening and the two routes as
   separate subsections), Step 3's how-to wording and Step 5's guide
   correction.
6. **Anchor verification (blocking).** Verification required every old anchor
   to resolve, which contradicted a legal removal. Addressed by
   `check_anchors.py`'s per-outcome rules over actual shipping hrefs, with a
   self-test of both cases (Step 1, Verification).
7. **Follow-up creation (blocking).** The reopen loop could create duplicate
   deferred children. Addressed by creating one child after the loop settles,
   reusing any existing one and recording its id (Step 6.2).

### Plan review by the user (2026-12-04), round 3, two concerns, both confirmed

8. **Shipping link check (blocking).** A Markdown scan misses shortcode links
   (`content/_index.md:71`, `tour-tile href="/docs/tuis/monitor/"`).
   Addressed by the isolated shipping-site build. `check_links.py` builds from
   its own directory, so a HEAD export plus the planned files works, with a
   plain-HEAD positive control. Anchor outcomes are read from rendered HTML,
   and the P/R cases and P′/R′ mutants are kept (Step 1, Step 4, Verification).
9. **Commit after review (blocking).** Step 6 committed before Step 8's
   approval, commit check and final documentation guard. Step 6 now only
   prepares the pathspec and evidence; the commit and notes run in Step 8 /
   8e, and Step 9 is post-commit work (Step 6.3–6.5, Post-implementation).

### Plan review by the user (2026-12-04), round 4, two concerns, both confirmed

10. **Review file list (blocking).** `commit_pathspec.txt` was written once,
    so a "Need more changes" round could add a page that neither the
    verification nor the scoped commit covered. Addressed: the list is derived
    from gate state by `make_pathspec.sh` with refusal checks, regenerated
    before every review prompt, fed to every consumer, and sha-bound between
    the prompt and the commit (Step 6.3–6.4, Verification).
11. **Reuse rendered output (follow-up, applied here).** Confirmed
    `check_links.py:341-349`: `--build --public <dir>` keeps the build.
    The anchor check now reads that same fresh output directory instead of a
    second Hugo render (Step 1).

### Plan review by the user (2026-12-04), round 5, one concern, confirmed

12. **First file-list use (blocking).** Steps 1 and 4 consumed
    `commit_pathspec.txt` before Step 6.3 first generated it, and could read a
    stale list from an earlier attempt. Addressed: `make_pathspec.sh` is
    created and self-tested in Step 1, any old list is deleted, and every
    consumer regenerates the list from current gate records before reading it.
    The final regeneration before each review prompt is kept (Step 1,
    Step 6.3).

## Inventory (measured at ef1db06ae, before any edit)

rows/em/bold/### = table rows, em dashes, bold spans, `###` headings. AP =
Diátaxis anti-pattern.

### This child (monitor + minimonitor)

| Page | Lines | rows/em/bold/### | depth | Type | Verdict | Violations |
|---|---|---|---|---|---|---|
| `minimonitor/how-to` | 544 | 55/169/241/30 | intermediate (kept) | how-to | **restructure** | AP2/AP5. Mechanism: auto-despawn (`exit()`, refresh cycle, 5 s grace) and auto-spawn helper conditions. Reference material on a how-to: the 6-row phase table, card anatomy, the `<t>` format, narrow-width shedding order, header counter rules, two banner tables (auto-recheck states and holds), the loop-log fields and the `~/.config/aitasks/review_loop_events/` path plus env var, mark storage path and env vars, TTL and cleanup rules, filter sharing and save-failure rules, the `minimonitor_key_hints` userconfig key, the full key table and inherited config keys. Picker rules restated (L212-251) that `monitor/reference` owns. Prose: 169 em dashes, bold for emphasis, "news, not noise" staged contrast, a run-up (L254), arguing with no one (L243), "Three behaviours are worth knowing". |
| `monitor/how-to` | 460 | 5/80/154/23 | intermediate (kept) | how-to | **restructure** | AP2/AP5. Status-server explanation (mechanism) and the `--server-status` / `--restart-server` status lines (`SERVER:`, `RETIRED:`, `STARTED:`, `REPLACEMENT:`, `RETIRE_ONLY:`, `RETIRE_FAILED:`, `NO_SERVER`), which are a vocabulary on an `intermediate` page. Picker rules restated (L186-222). Mark storage and cleanup rules. Status-badge table and `<t>` format (reference). `tmux switch-client`/`kill-pane`/`send-keys` internals. Prose: em dashes, bold emphasis, "news, not noise", "Three consequences worth knowing". |
| `monitor/reference` | 412 | 109/44/61/14 | advanced (kept) | reference | **minor + destination** | Contributor-only detail on the site: `discover_panes()` in `tmux_monitor.py`, widget classes (`VerticalScroll`, `PaneCard`, `PreviewPanel`, `ScrollableContainer`), `SessionRenameDialog`, `monitor_app.py`. The `h` row is a paragraph in a table cell. The frozen `F` glyph and the card's badges are missing (they live only on the how-tos). Relative `Next` link. Prose: bold emphasis (L80, 99, 115, 119, 159), em dashes (L131-132, 147-148). Receives: the status server, the agent card, agent marks, harvest. |
| `monitor/_index` | 92 | 0/23/26/4 | intermediate (kept) | overview | **restructure** (condense) | A "Tutorial" section that repeats the how-to (launching, zone keys) and the reference (classification list, layout). An overview says what the TUI is for and links out. Relative links (`reference/#…`, `how-to/#…`). Em dashes, bold labels. |
| `minimonitor/_index` | 96 | 15/23/16/0 | intermediate (kept) | overview | **restructure** (condense) | Auto-despawn mechanism (`exit()`, polling, 5 s grace), stated wrongly. The auto-spawn helper's conditions. A 13-row comparison table full of key-level detail. The shadow and picker paragraphs repeat the how-to (L84-88; L84 staged contrast with an em dash). Relative links. |
| new `minimonitor/reference` | — | — | advanced | reference | **create** | Destination for minimonitor's behaviour detail (Step 2). |

### Split siblings (each writes its own verdicts)

| Child | Pages (lines, depth) | Notes handed over |
|---|---|---|
| A `audit_tuis_board` | `board/_index` 93 main-concept; `how-to` 510 intermediate; `reference` 840 advanced | t2258_3: By-Topic view moved onto `board/reference`, `tests/test_board_reference_doc_literals` checks it. t2258_4: "Opening file references" and the File Reference Picker row; fact fixes on `board/how-to`. t2258_9: By-Trail glyph table and its drift comment. t2258_10: `↗` card line, Cross-repo lines paragraph, `#` row; `board/how-to.md:256` still links workflow anchors. |
| B `audit_tuis_codebrowser_trails` | `codebrowser/_index` 126, `how-to` 217 (intermediate), `reference` 180 (advanced); `trails/_index` 53, `how-to` 115 (intermediate), `reference` 346 (advanced) | t2258_4: codebrowser "Creating a task from the viewer" / "Opening a file at a line range"; fact fixes on `_index`/`how-to`. t2258_10: trails reference `## Cross-repo entries` and `## Linked trails and the jump`; `trails/_index.md:24` still links workflow anchors; unverified whether `#` works in `ait trails`. |
| C `audit_tuis_sitrep_frozenagent_scratchpad` | `sitrep/_index` 50, `how-to` 125 (intermediate), `reference` 611 (advanced); `frozenagent/_index` 171 main-concept, `how-to` 128 intermediate, `reference` 240 advanced; `scratchpad/_index` 118 main-concept, `how-to` 108 intermediate, `reference` 145 advanced | t2258_9: sitrep reference "Where the list is stored", "Unparsed-output cases", the monitor-sweep timing bullet, and "collect-and-re-check" against the workflow's "harvest"; frozenagent "The `ait ide` frozen-agent check", the failed-restore wording, the outcome-string table on the `main-concept` `_index`, `how-to.md:105` `restore failed: respawn:…` unproven. |
| D `audit_tuis_settings_brainstorm` | `settings/_index` 181, `how-to` 210 (intermediate), `reference` 326 (advanced); `brainstorm/_index` 135, `how-to` 184 (intermediate), `reference` 237 (advanced) | — |
| E `audit_tuis_syncer_stats_applink_index` | `syncer/_index` 383 intermediate (single page); `stats/_index` 138 intermediate (single page); `applink/_index` 69 main-concept, `how-to` 67 and `reference` 108 (**no depth**); `tuis/_index` 96 (**no depth**; has content of its own) | t2258_4: `tuis/_index.md:29` omits the chatlink check panel and the `w` wizard (chatlink keys live on `commands/chatlink.md` § "Status TUI"). Owns the section-wide `depth:` check as the last TUI child. Never add `diffviewer`. |

## Steps

### Step 0: Create the five sibling children and rewire the chain (first, so the split is durable)

1. Create each child with
   `./.aitask-scripts/aitask_create.sh --batch --commit --parent 2258 --no-sibling-dep --deps <prev> --gates risk_evaluated`,
   type `documentation`, priority `medium`, labels
   `documentation,web_site,doc_quality`, effort `high` (E: `medium`). Order and
   deps: A (`t2258_5`) → B (A) → C (B) → D (C) → E (D). Use the existing deps
   format (`t2258_5`); check it on the first creation with `grep '^depends:'`.
   Each description stands alone for a fresh session:
   - **Context:** child of t2258, split from t2258_5 at its planning
     (2026-12-03), and why.
   - **Pages:** its rows of the split table above, with lines and depth.
   - **Method:** the binding seven-step method from the t2258_5 task body,
     with `aitask-docs-review` named correctly.
   - **Read first:** the parent task and plan, the archived plans of t2258_3,
     t2258_13 (method, tools, citation check) and t2258_5 (the TUI split), and
     the guide sections.
   - **Notes handed over:** the paraphrased, still-relevant content of the
     notes this task acknowledged (split table, right column), marked as
     advisory claims to check against the tree.
   - **The `tuis/_index.md` rule:** only E edits it.
   - **Ledger:** any deferred-page follow-up is named
     `audit_deferred_pages_tuis_<group>`.
   - **Verification:** as in this task.
2. Write a short plan for each at `aiplans/p2258/p2258_<n>_<name>.md`, shaped
   like the existing pending sibling plans, and commit all five by name with
   `./.aitask-scripts/aitask_task_commit.sh`.
3. Rewire t2258_6 to run after the last TUI child, and commit that change by
   path (plan review concern 3). Without the commit, another checkout would
   see the five new siblings while t2258_6 still depends on t2258_5, and could
   start it early:
   `./.aitask-scripts/aitask_update.sh --batch 2258_6 --deps t2258_<E>`, then
   `./.aitask-scripts/aitask_task_commit.sh -m "ait: Make t2258_6 wait for the last TUI audit child (t2258_5)" aitasks/t2258/t2258_6_audit_skills_and_commands.md`.
   Parse the commit's outcome contract (`.claude/skills/ait-git-fast-/SKILL.md`).
   A `SKIPPED:` line for that path is a failure: stop and fix it before Step 1.
   Push the task data (`./ait git push`) together with the sibling commits.
   t2258_7 and t2258_8 already wait transitively.
4. Check the graph **from committed task data**, never only from the working
   tree:
   - `./ait git show HEAD:aitasks/t2258/t2258_6_audit_skills_and_commands.md | grep '^depends:'`
     prints `t2258_<E>`;
   - the same `git show HEAD:` check for each new child's `depends:` (A on
     `t2258_5`, B on A, …);
   - the parent's committed `children_to_implement` lists the five new ids;
   - `./ait git status --short aitasks/t2258/` is clean for these files;
   - `./.aitask-scripts/aitask_ls.sh -v --children 2258 99` shows only t2258_5
     (Implementing) and t2258_14 (its own dependency) as not blocked by the
     chain.
5. Notes (`./ait note … --from 2258_5`): **t2258_8**, the TUI audit is now
   t2258_5 plus the five new ids, so its ledger reconciliation and reader-test
   sample must cover them. **t2258_6**, it now depends on the last TUI child,
   and why.
6. Append one note row to the parent plan's child table listing the new
   children (task-data commit, by path).

### Step 1: Shared-file gate and tools

Copy `gate.sh`, `check_citations.py`, `check_retained.py` and `coverage.py`
from the t2258_13 scratchpad and check each runs. Units, one writer per file:

| Unit | Owner | Files | Content | Fallback when a probe fails |
|---|---|---|---|---|
| U-R | agent S (first) | `monitor/reference.md` | destination additions (Step 2a) + minor fixes | nothing moves to it; sources keep the dependent passages (`retained.tsv`) |
| U-M | agent S (after U-R) | new `minimonitor/reference.md` | destination (Step 2b) | page not created; minimonitor how-to keeps its reference material |
| U-X | me | `aidocs/framework/tmux_gateway.md` | contributor-only facts (Step 2c) | the facts stay where they are, recorded `retained` |
| U-H1 | agent A | `monitor/how-to.md`, `monitor/_index.md` | rewrites (Step 3) | `deferred`, ledger |
| U-H2 | agent B | `minimonitor/how-to.md`, `minimonitor/_index.md` | rewrites (Step 3) | same |
| U-L | me, after U-H1/U-H2 | every file holding an inbound link to a moved anchor | retarget | link rows in `retained.tsv` |
| U-G | me | `aitasks/metadata/doc_update_guide.md` (via `./ait git`) | lessons (Step 5) | lessons go to Final Implementation Notes for t2258_8 |

Unit start is all or nothing, using p2258_13's evaluate-then-apply table
(`probe`/`probe-new` for unwritten files, `check` against `last` for written
ones). `check` runs before every write and `record` after it. A and B start
only after U-R, U-M and U-X have landed or reported their fallbacks, and on
disjoint file lists, which I assert before launching.

**Fact classes** (each cut fact's row in `cuts.tsv`):
- **A** already stated on the owning reference page (`monitor/reference`,
  `minimonitor/reference` once U-M lands, a skill page): the cut cites the
  section, quoting the sentence, and the source links that section.
- **B** behaviour detail stated nowhere else: added by U-R/U-M first, then cut.
- **X** contributor-only: added to `aidocs/` by U-X, never to the site.

`check_citations.py` checks every cut against the version that ships (this
task's recorded `last`, or `HEAD` for a destination it does not commit). It runs
before each agent's cuts are accepted, after every fix pass, and at the commit
gate.

**Anchor preservation (plan review concern 2).** An existing anchor URL keeps
working in what ships, whatever happens to its link sources. Each inbound-linked
heading in the rewritten pages (the inventory list, re-grepped at Step 1 into
`scratchpad/anchors.tsv`: anchor, every source file:line, the source's owner
unit) follows one of two outcomes:
- **pointer (the default):** the heading stays at its anchor, with a short body
  (one or two sentences in the page's level) and a link to the section that
  now owns the detail. Examples: `monitor/how-to#how-the-shared-status-server-works`
  keeps "Monitor and minimonitor read pane status from one shared background
  server; see [The shared status server](reference#…)". Its inbound sources
  include `commands/setup-install.md:132`, a page owned by t2258_6 and outside
  this child's units.
- **removed:** only when **every** source of that anchor ships the retarget in
  this task's commit. Every source must pass its gate, be retargeted by U-L,
  and be recorded `written` with `check` passing at the commit gate. When any
  source is dirty, gate-refused or left out of the pathspec, the outcome stays
  **pointer**.

**The scoped file list exists from the start (plan review round 5).**
`scratchpad/make_pathspec.sh` (spec in Step 6.3) is written and self-tested
here in Step 1, before any consumer can run:
- **Self-test:** an empty gate state gives an empty list. A `written` claim
  appears in it. A claim that fails `check` makes it refuse. A `removed` anchor
  row whose source is not `written` makes it refuse.
- **No stale list:** any `commit_pathspec.txt` already in the scratchpad (left
  by an earlier attempt) is deleted, and the first run happens right after
  `gate.sh` is set up.
- **Regenerate-then-read, at every consumer:** every check that uses the list
  calls `make_pathspec.sh` itself first and reads the file it just wrote, never
  a file from an earlier run. That covers the isolated site build, the Step 4
  review page set, the survival check's shipping set and
  `check_citations.py` / `check_retained.py`. A consumer stops if the
  regeneration refuses. The list therefore always reflects the current gate
  records, including files a unit claimed or wrote since the last check, and
  the sha each consumer logs is the sha of the list it really used.
- The final regeneration before every user review prompt (Step 6.4) stays as
  written.

**Shipping-site link check (plan review round 3, concern 1).** Links are
verified in **rendered HTML of the site that will ship**, never by re-creating
Hugo's link and ID resolution from Markdown. A Markdown scan would miss
shortcode-generated links, such as the home page's
`{{< tour-tile href="/docs/tuis/monitor/" … >}}` (`website/content/_index.md:71`).
- **Isolated shipping site** (`scratchpad/iso/`, rebuilt for every run):
  `git archive HEAD website | tar -x -C scratchpad/iso/`, then overlay **only**
  the files in the planned commit pathspec, each at its shipping version (this
  task's gate `last`, which must equal the working file: `gate.sh check`
  passes). Nothing else from the working tree enters, so another session's
  dirty page is seen as committed. The overlay list is read from
  `commit_pathspec.txt`, the single scoped list (Step 6.3). `node_modules` is
  symlinked from the live `website/`. Then run the copy's own checker with a
  **fresh, empty** output directory:
  `python3 scratchpad/iso/website/check_links.py --build --public scratchpad/iso_public.<run>`.
  It builds from its own directory (`cwd=HERE`, `check_links.py:183-191`),
  keeps the rendered site in that directory (`:341-349`), and must exit 0. The
  directory is never reused: `--public` only `mkdir`s it, so an old build's
  files would be swept too.
- **Positive control first:** the same copy built from plain `HEAD`, with no
  overlay, must build and pass. That proves the isolated build itself works,
  so a later failure is caused by the overlay.
- **Anchor outcomes**, read from **the same rendered output** that
  `check_links.py` just swept (round 4, concern 2: one render, so both checks
  inspect the same files). A scratchpad `check_anchors.py` parses
  `scratchpad/iso_public.<run>` with `html.parser` and checks each
  `anchors.tsv` row:
  - **pointer:** the rendered page still carries the original
    `id="<anchor>"`, and its section (up to the next heading of the same or
    higher level) contains at least one `<a href>`. Since `check_links.py`
    already resolved every href in the build, that link works.
  - **removed:** the rendered page has no such ID, and no rendered href
    anywhere targets `<page>#<anchor>`, shortcode output included. A removal is
    legal only if every recorded source is `written` and in the commit
    pathspec.
- **Kept verification cases** (scratch builds only, nothing in the repository
  changes): for the real anchor `monitor/how-to#how-the-shared-status-server-works`,
  - **P** (retained pointer: `commands/setup-install.md:132` not retargeted,
    heading kept as pointer) must pass, and its mutant **P′** (pointer heading
    deleted) must fail;
  - **R** (full retarget: setup-install and every other source retargeted in
    the overlay, heading removed) must pass, and its mutant **R′** (one source
    still linking the old ID) must fail.

  P and R are both built even though only one of them ships, so each outcome
  rule is shown to accept and to reject.

The isolated check runs after U-H1/U-H2, after U-L, after every fix pass and at
the review-readiness gate (Step 6). The plain working-tree
`cd website && python3 check_links.py --build` still runs at each of those
points, as the mandatory check the task names.

### Step 2a: U-R, `monitor/reference.md` (agent S)

- **Add `### The shared status server`** (public architecture, `advanced`):
  one server per tmux server and framework version, started on demand, exits
  about 30 s after its last client, the fallback and `AITASKS_MONITOR_SERVER=0`,
  per-instance overrides, and stale code after a framework change. Then the
  `--server-status` / `--restart-server` / `--version` output lines with what
  each field and outcome means, and the manual `kill` recovery. All of it comes
  from `monitor/how-to` (class B). Every fact is checked against the code before
  it is written (`ait monitor` launcher and status-server entry points;
  `aidocs/framework/monitor_status_protocol.md` § Restart).
- **Add `### Agent cards`:** the status badges and dot colours, the `<t>` format
  and its caps, PROMPT over DONE precedence, DONE from task status or archival,
  the `◆` / `◆!` shadow marker, the mark column, the parked card shape, and the
  frozen card with the cyan `F` and the sitrep state (t2258_9 gap). The
  `CODE AGENTS` legend line. Sources: `monitor/how-to` "How to Read the Pane
  List" and "How to Park…".
- **Add `### Agent marks`:** the store path and `AITASKS_AGENT_MARKS_FILE`, the
  (project root, window name) key, cross-project visibility, the TTL and
  `AITASKS_AGENT_MARK_TTL_DAYS`, departed-agent cleanup, and what parked changes
  (counters, auto-switch, `P` filter). **Fact check:** the two how-tos disagree
  on whether parked marks expire by age (minimonitor: every mark; monitor:
  parked never). Read the marks module and write the true rule.
- **Move the `h` row's paragraph** into a `#### Harvest (h)` subsection under
  Pane Interaction and leave a short row that links it.
- **Contributor-only out (class X):** `discover_panes()` / `tmux_monitor.py`,
  widget class names, `SessionRenameDialog`, `monitor_app.py`. The page keeps
  the behaviour (zone names, rules, the dialog's decision logic), with plain
  names.
- **Prose:** the t2258_11 findings above; relref for the `Next` link.

### Step 2b: U-M, new `minimonitor/reference.md` (agent S)

Front matter like `monitor/reference.md` (`title: "Feature Reference"`,
`linkTitle: "Reference"`, `weight: 20`, `maturity: [stable]`,
`depth: [advanced]`). Sections, each holding class-B facts from
`minimonitor/how-to` and `_index`, checked in the code
(`.aitask-scripts/monitor/minimonitor_app.py` and the keys it binds):
- `### Keyboard shortcuts`: the full key table (moved), plus the picker-key
  pointer to `monitor/reference#keys`.
- `### Agent list`: section order and session dividers (link
  `monitor/reference#pane-order`), card anatomy, the phase table, the
  narrow-width shedding order, the `other` card, the header counters (link
  `monitor/reference#multi-session-view` for the shared counter rules) and the
  pinned card (including the frozen line and its shedding order).
- `### Lifecycle`, with behaviour detail only (user-observable rules, no hook,
  script or counter names). Opening and the two close routes are separate
  subsections. Each route states when it applies and which panes it counts,
  because the two count differently (plan review round 2, concern 1).
  - **`#### When one opens`:** a launch spawns a minimonitor only when it is
    **eligible**. Every eligible launch goes through one spawner, and it splits
    only when all of these hold:
    - automatic spawning is on (`tmux.minimonitor.auto_spawn`), or the request
      is explicit (the switcher's Shift+M);
    - the window name starts with one of
      `tmux.minimonitor.companion_window_prefixes` (default `agent-`,
      `create-`) and is not a TUI name or `brainstorm-*` (Shift+M and the git
      TUI companion skip these two checks);
    - the window has no monitor or minimonitor yet, live or still starting;
    - the window is under its pane limit;
    - the spawn lock is free within its timeout (a busy spawn spawns nothing).

    The launches that ask the spawner, each checked at its call site:
    `ait board` (pick, resume, create and its other launch paths), `ait trails`
    and the board's trail screen, `ait codebrowser` and its history screen,
    `ait brainstorm`, `ait syncer`, `ait monitor` (`n` and pick), minimonitor's
    `p`, the sitrep TUI, the TUI switcher (explore, git TUI, Shift+M), a
    frozen-agent restore or reopen, and the interactive agentcrew runner
    (`.aitask-scripts/agentcrew/agentcrew_runner.py:472`). An agent started
    any other way gets none. A manual `ait minimonitor` has its own
    single-instance guard per window.
  - **`#### Closing when its agent exits`** (applies only when the exit
    cleanup is installed). It is installed when the spawner split a minimonitor
    beside an identified agent pane, and also by the shadow launch and the git
    TUI companion. When that agent pane exits:
    - its bound shadow and scratchpad panes close, anywhere in the session;
    - the remaining panes of the window are counted. Monitor and minimonitor
      companions and bound helpers (shadow, scratchpad) are **not** counted.
      A frozen stand-in **is**, and so is any other pane (a shell you opened,
      another agent);
    - with none counted, every companion in the window closes at once, the
      minimonitor included; with one or more, they stay;
    - nothing happens when the exiting pane is a frozen stand-in, and freezing
      an agent does not trigger it.
  - **`#### Closing when it is alone`** (applies to every minimonitor,
    including one started by hand or one whose exit cleanup was never
    installed). It closes after two refreshes in a row each find **no other
    pane at all** in its window. This check counts every pane, a shadow,
    scratchpad or other companion included. A failed or incomplete check, or
    any other pane, starts the count again, and repeated failures never close
    it. No check runs in its first 5 seconds, and no deadline is stated.
  - A short closing line on what keeps one open: a counted pane for the first
    route, any pane for the second. Quit with `q`.
- `### Auto-recheck loop`: both banner tables, the disarm reasons, the
  supported agents and refusals, the byte-identical-revision limit, and the
  loop log (`--loop-log [N]`, fields, directory, `AITASKS_REVIEW_LOOP_LOG_DIR`,
  `(not recorded)`).
- `### List filter`: the cycle, what each stop shows, server-wide sharing,
  first-read wait, save failures and the quit wait.
- `### Key hints`: `minimonitor_key_hints` in `userconfig.yaml`, the collapsed
  line, rebinding forms, auto-compaction.
- `### Shadow picker in minimonitor`: one paragraph and a link to
  `monitor/reference#monitor-and-minimonitor`. No rules repeated.
- `### Configuration` and `### Command-line options`:
  `tmux.minimonitor.auto_spawn` / `width`, the inherited `tmux.monitor.*` keys
  (link `monitor/reference#configuration`), `--interval`, `--loop-log`.
- Marks: a link to `monitor/reference#agent-marks` plus the one minimonitor
  rule (Space marks the followed agent).

Every class-A fact already on `monitor/reference` (picker, multi-session,
counters, pane order) is linked, never restated.

### Step 2c: U-X, `aidocs/framework/tmux_gateway.md` (me)

Add `## Minimonitor lifecycle and monitor code map` after "Multiple real agents
per window". Facts only, each with file:line:
- **Close route 1:** `maybe_spawn_minimonitor` arms
  `attach_companion_cleanup_hook`, which sets `remain-on-exit on` and an
  append-only pane-scoped `pane-died[N]` hook that never overwrites. The hook
  runs `aitask_companion_cleanup.sh <agent> <companion>`. The script's two jobs
  are helper kills by target option and the real-sibling count. Companions are
  discovered by `@aitask_monitor_kind`, with the argument only as a fallback.
  It abstains for a frozen dying pane, and its frozen-sibling rule must match
  `monitor_core.kill_agent_pane_smart` (pinned by
  `tests/test_cleanup_rule_parity.sh`). The shadow spawn and the git-TUI
  companion path arm the same hook.
- **Close route 2 (backstop):** the own-window `list-panes -t $TMUX_PANE`
  query, `_empty_window_streak` and `AUTO_CLOSE_CONFIRMATIONS`, the `exit()`
  call, and the 5 s mount check.
- **Spawn gates:** `_companion_spawn_lock`, `_companion_check_and_split`,
  `force_companion` / `explicit`.
- **Code map:** `discover_panes()` in `tmux_monitor.py`, the zone widgets,
  `SessionRenameDialog`, `monitor_app.py`.

Link the section from `aidocs/framework/tmux_gateway.md`'s `@aitask_*`
inventory rows for `@aitask_monitor_kind` and `@aitask_frozen` only if those
rows already point to sections. Otherwise leave the table alone.

### Step 3: U-H1 / U-H2, rewrites (agents A and B, in parallel)

One brief for both (`restructure_brief.md`, from p2258_13's). Each how-to stays
an `intermediate` how-to: one goal sentence per section, numbered steps where
the reader acts, the reader's decisions kept, behaviour detail cut with a link
to the reference section that holds it. Every cut is conditional on its
destination's shipping version (fact classes above). Headings with inbound links
keep their text unless the section moves; a moved section's links are listed
for U-L.

- **`minimonitor/how-to`:** cut the reference material listed in the inventory
  to `minimonitor/reference` / `monitor/reference`. Replace the auto-despawn
  note with `intermediate` sentences that keep the two routes apart, say which
  panes keep it open, and use eligible-launch wording rather than "every ait
  TUI launch". For example: "When the agent it sits beside exits, minimonitor
  usually closes with it. A pane you opened yourself in that window, such as a
  shell, keeps it open. A minimonitor you started by hand closes once it is the
  last pane in its window. Your next agent gets a new one when its launch is
  eligible for a companion; see [Lifecycle](reference#lifecycle) for which
  launches are, and for the exact rules." The guide's "Reader levels" example
  (`doc_update_guide.md`, the minimonitor Before/After) states only the
  self-close and promises a new one with every launch. U-G corrects it to the
  same facts (Step 5). Cut the restated picker rules to one paragraph that
  links `monitor/reference#the-shadow-concern-picker`, keeping the steps (`c`,
  tick, confirm, paste) and the decisions (forward, reject, spin off, edit).
  Keep the auto-recheck job (arm, read the banner, what to do on a hold) and
  link the tables. Drop the key table and link the reference. Prose fixes
  throughout. Target is roughly half the length.
- **`minimonitor/_index`:** a short overview: what it is for, where it appears,
  how it relates to monitor (a small table of differences that matter to a
  reader choosing, not every key), links. Lifecycle as the same two plain
  sentences as the how-to (both close routes, respawn qualified). relref links.
- **`monitor/how-to`:** move the detail of "How the Shared Status Server Works"
  and the restart output to `monitor/reference` (U-R). The heading stays as a
  **pointer** (Anchor preservation, Step 1). The how-to keeps "How to Restart
  the Shared Status Server" as a when/steps section: run `--restart-server`,
  check `--server-status` if it still looks stale, link the reference for the
  output lines and manual recovery. Picker section cut to steps plus the
  reference link. Marks: steps plus the reference link. Badge table → link to
  `monitor/reference#agent-cards`, keeping one sentence on which cards need you.
  Prose fixes.
- **`monitor/_index`:** drop the "Tutorial" heading and its how-to duplicates.
  Keep what monitor is for, the layout figure and list, a short paragraph on
  zones, and links to how-to and reference. relref links.

### Step 4: Review and links

1. Independent `/aitask-docs-review <pages> --caller audit --budget 0` over the
   six pages and the U-X section; fix pass; re-review of each fix pass until no
   new findings.
2. U-L: re-grep inbound anchors, and also grep the rendered HTML of the
   isolated site so shortcode-generated links are found. Retarget each source
   that passes its gate to the section that now owns the detail. A gate-refused
   source is left alone, and its anchor's outcome stays **pointer**.
3. The shipping-site link check (Step 1): positive control, isolated
   `check_links.py --build` and `check_anchors.py`, all exit 0. Then the plain
   `cd website && python3 check_links.py --build` (must exit 0) and
   `python3 check_link_relevance.py`, opening every reported target.
4. `bash tests/test_docs_review_contract.sh`,
   `bash tests/test_docs_vocabulary_coverage.sh`, and any test that pins these
   pages' text (`grep -rl 'tuis/\(mini\)\?monitor' tests/`).

### Step 5: Lessons into the guide (U-G)

- **Correct the "Reader levels" example** (a fact error, not a style lesson).
  Its After and its list of moved facts state only the self-close, and its
  After promises a new minimonitor with every launch. Restate it with the same
  facts as the how-to (Step 3) and `minimonitor/reference#lifecycle`:
  - the After keeps the two routes apart and uses eligible-launch wording;
  - the behaviour-detail list names, per route, when it applies and which
    panes count;
  - the contributor list names the exit hook and cleanup script, the counter
    and the `exit()` call, and the spawn gates.

  The example's point stays the same: state timing only as far as the code
  guarantees it, and contributor detail goes to `aidocs/`.
- Add only lessons this group shows that the guide does not already cover, for
  example "a TUI with no reference page gets one before its how-to is cut", or
  "a behaviour can have more than one code path; trace each before stating
  it". Skip anything the existing text covers.

### Post-phase (risk mitigations)

1. [moved_fact_survival_check] Before the commit, an independent sub-agent
   compares every removed block (from both how-tos, both `_index` pages and
   `monitor/reference`), claim by claim with frozen-origin claim ids, against
   the shipping file set. It records each claim as `moved` (with destination
   and quote), `already-stated`, `corrected` (code file:line) or `lost`. Every
   `lost` claim is restored or moved in a fix pass, followed by a re-run on the
   fix pass's own removals. `coverage.py` and `check_citations.py` exit 0
   afterwards.

### Step 6: Depth, ledger close-out and commit

1. Every leaf page of this child has `depth:` (the new page included). The
   section-wide check belongs to child E.
2. **Ledger close-out, with a reopen loop (plan review concern 4).** Re-check
   every ledger entry, every `retained`/`deferred` row of `retained.tsv` and
   every **pointer** row of `anchors.tsv` whose source was gate-refused, using
   the Step 1 evaluate-then-apply table.
   - **Still blocked** → record it `blocked` for this pass and create nothing
     yet (plan review round 2, concern 3). Deferred children are created once,
     after the loop settles (below).
   - **Now editable** → **reopen**, do not just audit:
     1. Run the blocked unit (destination or rewrite). Then run the units and
        passages that depend on it: the `retained` passages it unblocks (now
        cut), the `link` rows (now added), and the anchor retargets (U-L) that
        can now ship.
     2. Collect the **late change set**: every file written in this loop, plus
        every source whose retained passage or link changed because of it.
     3. Re-run on the shipping versions of the late change set:
        - Step 4 review (`/aitask-docs-review --caller audit --budget 0`) and
          its fix passes;
        - the post-phase `moved_fact_survival_check` over the late removals
          (frozen-origin claim ids, so earlier verdicts stay valid);
        - `check_citations.py`, `check_retained.py` and `coverage.py`;
        - the shipping-site link check (isolated build and `check_anchors.py`),
          the plain `check_links.py --build`, and `check_link_relevance.py`
          for any new or retargeted link.
     4. Loop back to the start of this step, since the late work can unblock or
        newly block another entry. The loop ends when one pass changes
        nothing. If it has not settled after two passes, ask the user whether
        to defer the rest to the follow-up child.
   - **After the loop settles, create the follow-up once.** If any entry is
     still `blocked`, create **one** child, `audit_deferred_pages_tuis_monitor`
     (child of t2258, `--no-sibling-dep`), listing every blocked page, its
     violations, the retained passages and pointer anchors that wait on it, and
     the reason. Write its id into each such ledger row
     (`follow-up t2258_<n>`) in the same step. Before creating it, look for an
     existing child of that name (`aitask_ls.sh -v --children 2258 99`); one
     left by an earlier pass or session is **reused** and its description
     updated, never duplicated. A later re-run of this step reads the recorded
     id and reuses it too.
   - Final Implementation Notes record each entry's outcome (`audited`, or
     `follow-up t2258_<n>`, the same id for every page deferred) and which
     checks ran on the late change set.
3. **Prepare for review; commit nothing here** (plan review round 3,
   concern 2).
   - **One scoped list, derived, never hand-kept** (round 4, concern 1).
     `scratchpad/make_pathspec.sh` (created and self-tested in Step 1, and
     run by every consumer before it reads the list) writes
     `scratchpad/commit_pathspec.txt`
     from `gate.sh status`: every claim in state `written` (existing files and
     created ones), split into the code part (site and `aidocs/`) and the task
     data part (the guide, via `./ait git`). It refuses, exiting non-zero,
     when:
     - any listed file fails `gate.sh check`;
     - any `anchors.tsv` row marked `removed` has a source missing from the
       list;
     - any file this task changed (by gate state) is missing from the list, or
       the list names a file this task never wrote.
   - **The same list feeds everything that follows:** the isolated site
     overlay, the Step 4 doc-review page set, the survival check's shipping
     set, `check_citations.py` / `check_retained.py`, and the Step 8 guarded
     commit's pathspec. Each consumer reads the file, and none keeps a copy.
     The file records its own sha256 and the time it was generated, and each
     check logs the sha it ran against.
   - Put the evidence in this plan's Step results: inventory, moved-fact table,
     survival counts, citation/retained/anchor results, both link checks, the
     ledger, and the list's sha. Then stop at the end of implementation. Never
     `git restore` in this shared worktree.
4. **The commit belongs to the shared workflow's Step 8**, behind its gates,
   in its order:
   - the procedure-backed gates, then the Documentation Review Procedure's
     `## Review round` and the user's review prompt;
   - on "Commit changes", the `## Commit check`;
   - then the code commit by name behind the `## Final commit guard`:
     `documentation: Audit and restructure the monitor and minimonitor TUI pages (t2258_5)`,
     pathspec read from `commit_pathspec.txt`;
   - and the plan and guide commit through `aitask_task_commit.sh` (task data).

   **Before every review prompt**, first and after each "Need more changes"
   round, the order is fixed:
   1. Every edit of the round goes through the gate (`check` before writing,
      `record` after, `claim`/`claim-new` for a newly touched page or a newly
      needed link source).
   2. **Regenerate `commit_pathspec.txt`** with `make_pathspec.sh`. Stop if it
      refuses.
   3. If its sha changed, or any listed file changed, re-run on the new list:
      the affected Step 4 checks, the shipping-site link check (fresh isolated
      build from the new list) and the survival check over the round's
      removals.
   4. Issue the prompt, showing the list's sha.

   At "Commit changes", the `## Commit check` and the final guard receive
   exactly that list. If the list's sha differs from the one the prompt showed
   (anything regenerated it in between), nothing is committed and the loop
   returns to the top of Step 8. The final guard validates the paths it is
   given but never adds one, which is why the list must already be complete.
   (Step 0's task-data commits are not part of this: they make the split
   durable before the audit starts.)
5. **Notes to other tasks go after the Step 8 commit**, through Step 8e
   ("Note an Existing Task"). The board child A gets
   `monitor/reference#agent-marks` and `#agent-cards` as link targets; t2424
   gets a note if its screenshot pages changed shape. Step 9 is then
   post-commit work only: archival of t2258_5 (children of t2258 stay open, so
   the parent stays).

## Moved-fact table

Condensed; the per-claim record is the survival ledger
(`scratchpad/tools/survival/verdicts*.jsonl`, 1,220 base claims + fix-pass
claims).

| Source | Lines (HEAD → now) | Moved to |
|---|---|---|
| `monitor/how-to` | 460 → 200 | `monitor/reference` (#agent-cards, #agent-marks, #the-shared-status-server, #harvest-h, #the-shadow-concern-picker), `aidocs/framework/tui_conventions.md` (code map) |
| `monitor/_index` | 92 → 48 | `monitor/how-to`, `monitor/reference` (#pane-classification, #zone-model) |
| `minimonitor/how-to` | 544 → 240 | new `minimonitor/reference` (234 lines: keys, agent list, lifecycle, auto-recheck loop, list filter, key hints, configuration), `monitor/reference` (marks, picker), `aidocs/framework/shadow_agent.md` (loop-log fields, already there) |
| `minimonitor/_index` | 96 → 50 | `minimonitor/how-to`, `minimonitor/reference` |
| `monitor/reference` (contributor names) | 412 → 583 | `aidocs/framework/tui_conventions.md` § "Monitor code map" |

244 class-A/B cut citations in `cuts.tsv`, all verified against the shipping
versions (`check_citations.py` failed=0).

## Skipped-page ledger

Empty at planning and at close-out: every unit's probe passed, no page was
deferred, so no `audit_deferred_pages_tuis_monitor` child was created. The
Step 6 reopen loop had nothing to reopen.

## Verification

- Inventory, moved-fact table, survival counts and ledger outcomes are in this plan.
- `check_links.py --build` exits 0; `test_docs_review_contract.sh` and
  `test_docs_vocabulary_coverage.sh` pass.
- Every page of this child has `depth:`.
- Neither how-to nor `_index` page carries a status line, a banner table, an
  internal path, an env var list or a full key table, except passages in a
  `retained`/`deferred` row of `retained.tsv`.
- `minimonitor/reference.md` exists at `advanced` and appears in the built
  site's minimonitor section. Its Lifecycle section states both close routes
  and every spawn skip condition as the code does (no deadline), checked
  against `agent_launch_utils.py`, `aitask_companion_cleanup.sh` and
  `minimonitor_app.py`. Neither how-to nor `_index` page promises a new
  minimonitor without the qualifier.
- No site page names `discover_panes`, `_check_auto_close`, `exit()`,
  `aitask_companion_cleanup.sh`, `pane-died` or a widget class for these TUIs.
  The aidocs section states both close routes with file:line.
- The shipping-site link check passed:
  - the plain-`HEAD` positive control built and passed;
  - the isolated copy (HEAD plus only the planned commit's files) passes its own
    `check_links.py --build`;
  - `check_anchors.py` on its rendered HTML passes: each `pointer` row keeps its
    original ID with a link in its section, and no rendered href (shortcode
    output included) targets a `removed` ID;
  - cases P and R passed, and mutants P′ and R′ failed.

  For example, `monitor/how-to#how-the-shared-status-server-works` is `pointer`
  unless `commands/setup-install.md:132` ships its retarget in this commit.
- No commit was made before Step 8's approval. The documentation commit went
  through the commit check and the final documentation guard, with the
  pathspec from `commit_pathspec.txt`. That list was regenerated before the
  last review prompt, and its sha matches the one that prompt showed and the
  one the last isolated build, review and survival runs logged.
- The isolated `check_links.py` sweep and `check_anchors.py` read the same
  fresh `--public` output directory (one render per run).
- At most one `audit_deferred_pages_tuis_monitor` child exists, and every
  deferred ledger row names its id.
- `check_citations.py`, `check_retained.py` and `coverage.py` exit 0, on the
  final shipping set including any late change set from the Step 6 reopen loop.
- Five new t2258 children exist with the A→E chain, and t2258_6 depends on E,
  all read from committed task data (`./ait git show HEAD:…`).

## Post-implementation

Step 8 (the shared workflow): procedure gates, documentation review round, user
review, commit check, the code commit behind the final documentation guard, the
plan and guide commit, then Step 8e notes. Step 9: post-commit work only,
archival of t2258_5 (children of t2258 remain open, so the parent stays).

## Risk

### Code-health risk: medium
- Restructuring could lose a rule, condition or exception while about 500 lines are cut from four pages and moved to two reference pages and `aidocs/` · severity: medium · → mitigation: inline post-phase moved_fact_survival_check
- Moving or renaming sections breaks some of the 23 inbound anchors; `hugo build` does not catch a dead `#fragment`, and a dirty source outside the commit is invisible to a working-tree build · severity: low · → mitigation: covered by Step 1 anchor preservation (pointer default) and `check_anchors.py` on shipping versions
- Pages documenting one lifecycle route when the code has two (found at plan review: the `pane-died` cleanup hook) · severity: medium · → mitigation: covered by Step 2b/2c tracing both routes in code, and the guide example correction (Step 5)
- Another session commits to these pages mid-run (t2424, t2415, t2352 name them) · severity: low · → mitigation: covered by the per-file gate and the ledger

### Goal-achievement risk: medium
- Facts moved to the reference pages may be wrong (the pages already contradict each other on mark expiry, and auto-close was wrong), and copying them makes them look authoritative. Each moved fact is checked in code; the survival check confirms preservation only · severity: medium · → mitigation: inline post-phase moved_fact_survival_check
- The split children lack context for a fresh session · severity: low · → mitigation: covered by Step 0's self-contained descriptions and per-child plans

### Planned mitigations
- timing: post-phase | name: moved_fact_survival_check | type: test | priority: medium | effort: medium | inline_risk: low | added_complexity: low | addresses: code-health fact loss in the cuts and fix passes; goal-achievement stale moved facts | desc: claim-level comparison of every removed block with the shipping file set by an independent sub-agent, before commit

## Step results (implementation, 2026-12-04)

### Step 0 (done)
- Created t2258_15 `audit_tuis_board` (deps t2258_5), t2258_16
  `audit_tuis_codebrowser_trails` (t2258_15), t2258_17
  `audit_tuis_sitrep_frozenagent_scratchpad` (t2258_16), t2258_18
  `audit_tuis_settings_brainstorm` (t2258_17), t2258_19
  `audit_tuis_syncer_stats_applink_index` (t2258_18), each with its plan
  (`aiplans/p2258/p2258_1[5-9]_*.md`), committed by path.
- t2258_6 rewired to `depends: [t2258_19]`, committed by path. Verified from
  `./ait git show HEAD:` for all six files; parent `children_to_implement`
  lists t2258_15–19.
- Notes sent: t2258_8 (ledger/sample now covers six TUI children), t2258_6
  (new dependency, setup-install pointer).
- Parent plan row "15–19" added and committed.
- **Deviation:** the plan's "push the task data together with the sibling
  commits" was not run mid-workflow; the task-data push happens once at
  Step 9.

### Step 1 (done)
- Tools copied from the t2258_13 scratchpad; new: `make_pathspec.sh`,
  `iso_check.sh`, `check_anchors.py` (with a `kept` outcome added: a heading
  that stays a full section must keep its id).
- `make_pathspec.sh` self-test (throwaway repo): empty → 0 entries;
  edited-unrecorded → refuse; written → listed; written but diverged → refuse;
  `removed` anchor with an unshipped source → refuse; both shipped → pass.
- Positive control: plain-HEAD isolated build, `check_links.py` 0 broken,
  SWEEP PASSED.
- Cases on `monitor/how-to#how-the-shared-status-server-works`: P (pointer
  kept) PASS; P′ (heading deleted) FAIL in both checkers; R (heading removed,
  every source retargeted) PASS; R′ (setup-install not retargeted) FAIL in
  both checkers. The first R fixture missed a link in `monitor/reference.md`
  written in a different source form; the rendered-HTML scan found it.
- `anchors.tsv`: 30 externally linked anchors from the rendered HTML
  (shortcode output included); outcome `kept` for all but
  `monitor/how-to#how-the-shared-status-server-works` (`pointer`).
- Gate: all unit files probed clean and claimed at 60f5b7ed9 (no commits to
  these pages or the lifecycle code since planning).

### Step 2c (U-X, done; deviation)
- **Deviation:** the facts went into `aidocs/framework/tui_conventions.md`
  § "Companion pane auto-despawn" as the new subsection "Minimonitor: when one
  spawns, and the self-close backstop", not into a new `tmux_gateway.md`
  section. That section already documents the hook and the cleanup script; a
  second section in `tmux_gateway.md` would have duplicated it.
  `tmux_gateway.md` stays claimed but unwritten.

### Step 5 (U-G, guide example corrected)
- "Reader levels" example: the After now keeps both close routes apart and
  qualifies the respawn; the behaviour list is one rule per route plus the
  spawn conditions; the contributor list names the hook, script, counter,
  `exit()` and spawn lock; added "a behaviour can have more than one code
  path; trace each one before stating it".

### Steps 2a, 2b, 3 (done)
- Agent S: `monitor/reference` gained "Harvest (h)", "Agent cards", "Agent
  marks" and "The shared status server"; contributor names removed. New
  `minimonitor/reference.md` (`depth: [advanced]`, weight 20).
- Agents A and B rewrote both how-tos and both `_index` pages (104 + 140
  class-A cuts). `monitor/how-to#how-the-shared-status-server-works` kept as a
  pointer section (inbound link from `commands/setup-install.md:132`).
- Wrong facts found and fixed in code: auto-close needs two solitary checks;
  companion prefixes `agent-`/`create-`; only prioritized marks expire;
  auto-switch is `A`; `k` is a smart kill; the status bar is hidden by
  default; `capture_lines` default 200; `s`, not Enter, jumps across
  sessions; preview/shadow zones forward every key but Tab/Shift+Tab; the exit
  cleanup belongs to the agent's pane (it also closes a hand-started
  minimonitor); the session-rename dialog is unreachable (MonitorApp
  `multi_session=True` default, `main()` never passes it); `ait ide` never
  passes `--session` to monitor.

### Step 4 and post-phase (done)
- Review rounds: round 1 (~45 findings) → fix pass 1; round 2 + base
  survival → fix pass 2; round 3 → fix pass 3; then each fix pass got its
  own independent survival + re-review agent (passes 3–6), with findings
  shrinking to one low item (fix pass 7: a one-sentence move inside
  monitor/how-to's session-name section, its survival verdicts written by
  the orchestrator with a mechanical quote check). Fix passes 3–7 settled the
  session-name passages: monitor never compares session names (dialog
  unreachable), `ait ide` refusal and `--session` behaviour, the `TMUX` row,
  the missing-task retry gaps (5/15/60 s, then 5 min), the phase-suffix
  rules, and the picker's 24-column rationale (removed from the site: it was
  wrong there; the contributor fact is the `_SENTINEL_SAFE_COLS` row in
  `tui_conventions.md`).
- Survival (`moved_fact_survival_check`, three independent agents over the
  base removals + one per fix pass): base 1,220 claims (moved 950,
  already-stated 58, corrected 65, dropped 104, lost 43). All 43 lost claims
  were restored in fix pass 2 or deliberately not restored (timing hedges the
  code does not guarantee, the Freeze button's styling, the inaccurate
  "agent windows are started via `ait codeagent`", four mechanism details).
  Fix pass 2: 150 claims, lost 0; it found one unbacked new sentence (the
  picker's 24-column rationale), removed in fix pass 3. Passes 3–7: 64/49/30/
  22/3 claims, lost 1/6/0/0/0 — the pass-3 loss (a `monitor_core.py` line
  pointer) restored as the exact symbol `TaskInfoCache.find_next_sibling`
  without a line number (that file's numbers differ between HEAD and another
  session's uncommitted copy); the six pass-4 losses (the unreachable dialog's
  decision steps and buttons) restored in aidocs' "Monitor code map".
- Totals: 1,538 claim records; `coverage.py` 714 removed blocks, 666 covered
  directly, 48 by equivalence, 0 uncovered; `check_citations.py` 244 rows,
  failed 0; `check_retained.py` no ledger rows.
- Tooling bug found at close-out: `gate.sh status` and `make_pathspec.sh`
  globbed `gate/*/`, which skips the dot-named record of
  `.aitask-scripts/monitor/minimonitor_keys.py`, so the scoped list missed
  that file. Fixed with `shopt -s dotglob`; self-test with a mutant control
  (old code lists 0 entries, fixed code lists the dot-path).
- Links: `check_links.py --build` SWEEP PASSED; isolated shipping site
  (HEAD + the 9 listed files, runs 2–6) 0 broken, `check_anchors.py` 30 rows
  failed=0 (the renamed heading `Session Selection {#session-name-fallback-dialog}`
  keeps its id, confirmed in the rendered HTML);
  `check_link_relevance.py` reports one link into these pages
  (`skills/aitask-shadow.md:20` → `monitor/how-to#how-to-launch-a-shadow-agent`),
  target opened, relevant (label names the TUI).
- Tests: `test_docs_review_contract.sh` 87/87,
  `test_docs_vocabulary_coverage.sh` 32/32,
  `test_check_link_relevance.py` 78 passed,
  `test_minimonitor_key_hints_modes.py` 28 passed.

### Step 6 (prepared)
- `depth:` present on all six leaf pages.
- `tmux_gateway.md`: claimed, never written; not in the list.
- Follow-ups to file after the commit: the unreachable session-rename dialog
  (bug); `ait ide --session NAME` for a session that does not exist creates
  the default-named session and then fails to attach (bug,
  `aitask_ide.sh:229`/`:235`, `tmux_bootstrap.sh:913-929`); stale claims
  that `ait ide` passes an explicit session name (`aitask_ide.sh:37-39`,
  `installation/terminal-setup.md:37`).


### Step 8 formal review (done)
- Documentation Review Procedure, one review key (`30c6022d…`), frozen guide
  and procedure copies. Rounds 1–6 before the first approval prompt: each
  fix pass got a fresh snapshot, a review of the whole page, a claim check
  of the changed claims (implementation digests taken before verifying) and
  an independent survival check of that pass's removals. Wrong facts fixed
  after round 1: about 25. Among them: the loop log records only the loop's
  own disarms (not `L`); the filter-quit warning also comes when a share fails
  during the wait; `n` suggests the lowest-numbered Ready sibling (a parent's
  first Ready child) and offers Choose sibling over the same set;
  `prefer_tmux` (inside tmux the tmux tab is always preselected); the harvest
  freeze warning depends on whether monitor has seen the freeze; applink's
  `kill_window` and the restore/reopen rollback kills run no helper sweep
  (aidocs claim narrowed to the three sweeping paths).
- Survival: passes P8–P19, every pass lost 0 or had its losses restored in
  the next pass (P11's two "first Ready child" losses restored on the
  reference `n` row).

## Post-Review Changes

### Change Request 1 (2026-12-05)
- **Requested by user:** five review concerns (minimonitor Tab/Enter target;
  hand-started minimonitor close time; monitor `n` closing the old pane; key
  forwarding in the preview/shadow zones; session counters).
- **Changes made:** all five verified in code and fixed, then re-reviewed
  (rounds 7–9) with survival P13–P15.
- **Files affected:** monitor/{_index,how-to,reference}.md,
  minimonitor/{how-to,reference}.md.
- **Concern resolutions:**
  - Tab/Enter: fixed (both minimonitor pages), then superseded by CR2.
  - Close time: fixed (minimonitor/reference Lifecycle). The "a few seconds"
    estimate is removed; it depends on `--interval` and successful checks.
  - `n` old pane: fixed (monitor/how-to). It is killed only when
    `_kill_target_state` proves it live. A frozen or unconfirmed pane gets a
    warning, a failed kill gets an error, and the dialog always opens.
  - Key forwarding: fixed (monitor _index, how-to, reference key table, Note
    and zone table). Only keys `translate_key` maps are sent.
  - Counters: fixed (monitor/reference). They never overlap and can sum to
    less than the agent count (working agents, `ASKED?` panes). The user marked
    this one follow-up; it was a one-sentence fix on an in-scope page, so it
    was done here.

### Change Request 2 (2026-12-06)
- **Requested by user:** Tab/Enter can pick a shell even when an agent is
  present; describe the condition.
- **Changes made:** the first fix (a confirmed-vs-unconfirmed window
  distinction) was found WRONG by the round-10 claim check. Both lookup rungs
  pick the same pane, because pane category comes from the window name
  (`monitor_core.py` `classify_pane`), so in an `agent-*` window a shell is an
  AGENT pane too. Rewritten as the positional rule: the followed pane is the
  first pane in the window, in tmux's pane order, that is not minimonitor, a
  shadow, a scratchpad, another companion or the sitrep TUI. It is stated once
  on minimonitor/reference § The pinned card; the Tab row links to it, the
  how-to has the short form, and both "followed agent" definitions say
  "normally the agent there". Rounds 10–13, survival P16–P19.
- **Files affected:** minimonitor/{how-to,reference}.md.
- **Concern resolutions:** fixed (both minimonitor pages).

## Final Implementation Notes
- **Actual work done:** The monitor and minimonitor TUI pages were audited
  against the doc guide's level model and restructured:
  - both how-tos cut to jobs and steps;
  - both `_index` pages condensed to overviews;
  - behaviour detail moved to `monitor/reference` (Harvest, Agent cards,
    Agent marks, The shared status server) and to the new
    `minimonitor/reference.md` (`advanced`: key table, agent list, pinned
    card, lifecycle with both close routes, auto-recheck loop, filter, key
    hints, configuration);
  - contributor detail moved to `aidocs/framework/tui_conventions.md`
    (minimonitor spawn and self-close backstop, Monitor code map, bound-helper
    sweep scope).

  The task was split into five sibling children (A–E) by TUI family, and
  t2258_6 was rewired after E. The guide's "Reader levels" example was
  corrected. `minimonitor_keys.py` gained source comments only.
- **Deviations from plan:** contributor facts went into `tui_conventions.md`,
  not `tmux_gateway.md` (avoids duplicating its despawn section). The formal
  Step 8 review ran 13 rounds, because the claim check kept finding wrong facts
  in pre-existing text the restructure carried over.
- **Issues encountered:** the dotglob gap in the scratch `gate.sh` /
  `make_pathspec.sh` (fixed, mutant-controlled). The follow-up text for a user
  concern was itself wrong once (CR2) and was caught by the independent claim
  check before the prompt.
- **Key decisions:**
  - pointer sections keep every inbound anchor (30 rows, all pass);
  - `monitor_core.py` line numbers kept in aidocs only where they match at
    both HEAD and the working copy;
  - accepted simplifications are recorded as findings with dispositions;
  - no deferred-page follow-up child (the ledger stayed empty).
- **Documentation review:** all 7 pages level=ok, reader=not-run(not-beginner).
  - `monitor/_index`: prose=ok, claims=findings:1, left as is (LIVE/PAUSED
    simplification; `reference#zone-model` has the full rule).
  - `monitor/how-to`: prose=ok, claims=findings:2. The same LIVE/PAUSED item
    is left as is; the CR1 fixes are corrected.
  - `monitor/reference`: prose=ok, claims=findings:4. Corrected: prefer_tmux,
    the harvest freeze warning, and the CR1 key forwarding and counters.
    Accepted: the ◆! clean-round case.
  - `minimonitor/_index`: prose=ok, claims=ok.
  - `minimonitor/how-to`: prose=ok, claims=findings:2. Accepted: the short `n`
    clause. Corrected: Tab/Enter target.
  - `minimonitor/reference`: prose=findings:1, accepted ("gives the rule" after
    the pinning clause). claims=findings:4, all corrected.
  - `aidocs/framework/tui_conventions.md`: prose=ok, claims=findings:2. The
    sweep claim is scoped. Line numbers are kept (all correct).
  - No page deleted or renamed. Heading "Status bar" became "Session bar" (no
    inbound links).
  - Final totals: survival 1,434 removed blocks, 0 uncovered, 0 unresolved
    losses; citations 244 rows, 0 failed; isolated shipping site `ISO:PASS`
    (30 anchors); `check_links.py --build` SWEEP PASSED; tests 87/87 and 32/32.
- **Upstream defects identified:**
  - `.aitask-scripts/monitor/monitor_app.py:807` — the session-rename dialog is unreachable: `MonitorApp` defaults `multi_session=True` (`:588`) and `main()` never passes it, so the name check never runs.
  - `.aitask-scripts/aitask_ide.sh:229` — `ait ide --session NAME` for a session that does not exist creates the default-named session (`tmux_bootstrap.sh:913-929` `spawn_session_detached`) and then fails to `attach -t =NAME` (`:229`/`:235`).
  - `.aitask-scripts/aitask_ide.sh:37-39` — help text claims `ait ide` passes an explicit session name to monitor; it does not (same stale claim in `website/content/docs/installation/terminal-setup.md:37`).
  - `.aitask-scripts/applink/router.py:661-674` — applink's `kill_window` verb calls `TmuxMonitor.kill_window` (`monitor_core.py:4670-4678`) with no `kill_bound_helpers` sweep, so shadows/scratchpads bound to an agent in that window but placed in another window survive.
  - `.aitask-scripts/monitor/minimonitor_app.py:2622-2654` — the followed pane is positional: pane category comes from the window name (`monitor_core.py` `classify_pane`), so a shell placed before the agent's pane in an `agent-*` window becomes the followed agent, and Tab/Enter/`k`/`n`/`e`/`c` act on the shell.
  - `.aitask-scripts/monitor/monitor_shared.py:4981` — the `_PICKER_MIN_COLS` comment says it is "the floor the docs quote"; the site no longer quotes it.
- **Notes for sibling tasks:**
  - Run the claim check on carried-over text, not only on new text: most wrong
    facts were pre-existing.
  - Trace a key's target through the classifier before describing it (window
    name decides category).
  - Give every fix pass its own survival check, from snapshots taken before the
    pass.
  - The scratch tool set (`gate.sh` with dotglob, `make_pathspec.sh`,
    `iso_check.sh`, `check_citations.py`, `removed_blocks.py`, `coverage.py`)
    is in this session's scratchpad. Rebuild it from Steps 1/4 if it is gone.
  - Children B–E inherit this method; link-target facts for them are sent as
    task notes at Step 8e.
