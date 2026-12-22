---
Task: t2524_3_board_trails_plain_words_display.md
Parent Task: aitasks/t2524_cached_plain_words_task_description.md
Sibling Tasks: aitasks/t2524/t2524_1_*.md, aitasks/t2524/t2524_2_*.md, aitasks/t2524/t2524_4_*.md
Archived Sibling Plans: aiplans/archived/p2524/p2524_*_*.md
Base branch: main
Output branch: main
plan_verified:
  - claudecode/opus5_5 @ 2026-12-22 09:02
---

# Plan — t2524_3: board and trails plain-words display

## Context

Third child of t2524 (parent plan
`aiplans/p2524_cached_plain_words_task_description.md`). t2524_1 shipped the
per-task plain-words store (`.aitask-scripts/lib/plain_words_store.py`,
contract `aidocs/framework/plain_words_store.md`); t2524_2 made the shadow's
`>t` / `>tr` write it and added the shared wording (`STATE_LABELS`,
`describe_state`, `describe_reason`, `describe_source`). This child shows the
saved description in the `ait board` task detail and in the trail detail modal
(shared by the board's By-Trail view and `ait trails`), with its staleness
mark.

Folded in from the two sibling notes (acknowledged at pick): `read_error` and
`record_unreadable` are ordinary `unknown` reasons; `REASON_TEXT` already
covers every code, so no new per-reason wording; for `read_error` a refresh
does not help until the file is readable, so it gets a different hint.

**Decisions.**
- **Expanded by default** (user, plan review).
- **Placed inside the `#md_view` scroll container, above the task body**, not
  as a fixed-height meta section before it. Measured with a Textual
  reproduction of the dialog CSS at 120×40: the Collapsible costs ~4 rows of
  chrome, and with five collapsed meta sections the existing dialog already
  leaves `#md_view` only 3 visible rows — any fixed block above it pushes the
  body under the docked buttons (`md_view_visible = 0`), even a bounded
  `max-height: 6`. Inside `#md_view` the scroll container keeps exactly its
  baseline geometry (measured: same region with and without the section), and
  both the summary and the body are reachable by scrolling.
- **Hidden in the Plan view** (`toggle_view`), restored in the Task view: it
  describes the task, and inside the scroll container it would shift the
  minimap's line-ratio section jumps (`estimate_section_y`).
- **`unknown` with no text** (record unreadable / unreachable): the section
  shows the mark only — a record exists and something is wrong.
- **Identity from the file, confirmed by the store.** `parse_task_filename`
  reads `t42_2026_release.md` as child `42_2026` (verified). The candidate id
  comes from the file's *location* (inside `t<P>/` with name `t<P>_<C>_…` →
  `P_C`; else top-level `t<N>_…` → `N`, the store's own rule), and is accepted
  only when the store's `find_task(root, id)` resolves to **that same file**
  (`os.path.samefile`). This also rejects archived files.
- **Bound to the displayed object's incarnation.** `samefile` proves only
  that two paths name one file now, not that the `Task` object on screen is
  that file's incarnation: a child deleted and recreated at the same path
  between board refreshes would show the new child's description beside the
  old object. The caller passes the object's `created_at` (store convention,
  `created_at_of`), and it must equal both the live file's and the record's
  `task_created_at` — the store's `(task_id, task_created_at)` identity.
- **Absent first**, as `read_entry` / `show` document: when no record exists,
  nothing else is read and nothing is shown, so a task-lookup error never
  mounts an "unknown" section for a task with no record.
- **Project root = the process cwd** (`Path(".")`): the store CLI and every
  producer write under `os.getcwd()` (`ait` runs everything from the repo
  root), and the board/trails already pass `project_root=Path(".")` to their
  agent launches. Deriving it from `tasks_dir` would pick `.aitask-data/` when
  `TASK_DIR=.aitask-data/aitasks`. A task-dir alias still resolves: the
  `samefile` check accepts `.aitask-data/aitasks/t42_x.md` for the store's
  `aitasks/t42_x.md`.
- **Archived tasks never show an entry**: archival may succeed while pruning
  fails (`tests/test_archive_plain_words_prune.sh`), so a leftover record must
  not surface with an unusable refresh hint. Guarded twice: the host skips a
  `Task` with `archived=True`, and the identity check refuses any file that is
  not the active one.

### Rule C1 / C2
- `board_detail_screen.py` gets a 4th injected provider,
  `plain_words_provider` (zero-arg, like the other three), bound by
  `aitask_board.make_task_detail_screen()` to a board helper. The editor
  imports nothing new from the board and resolves no path.
- `TrailDetailScreen` resolves nothing: the host
  (`TrailScreenMixin._open_trail_entry_detail`) computes the display and
  passes it as a new `plain_words=` kwarg.

## Implementation

1. **`.aitask-scripts/lib/plain_words_store.py`**
   - Wording block (after `describe_source`):
     ```python
     REFRESH_HINT = ("To refresh it, open a shadow on the agent working this "
                     "task (e) and type >tr.")
     READ_ERROR_HINT = "Refreshing will not help until that file can be read again."
     Display = namedtuple("Display", "state label mark text")

     def display_entry(entry):
         """What a surface shows for an Entry; None = show nothing."""
         if entry is None or entry.state == "absent":   # incl. other_incarnation
             return None
         label = STATE_LABELS.get(entry.state, entry.state)
         if entry.state == "fresh":
             mark = describe_state("fresh", entry.reasons) if entry.reasons else None
         else:
             hint = READ_ERROR_HINT if "read_error" in entry.reasons else REFRESH_HINT
             mark = f"{describe_state(entry.state, entry.reasons)} {hint}"
         return Display(entry.state, label, mark, entry.text or None)
     ```
   - Library API block (next to `read_entry`):
     ```python
     _CHILD_FILE_RE = re.compile(r"^t(\d+)_(\d+)_.*\.md$")
     _PARENT_FILE_RE = re.compile(r"^t(\d+)_.*\.md$")
     _CHILD_DIR_RE = re.compile(r"^t(\d+)$")

     def task_id_for_file(path):
         """Candidate id from the file's LOCATION, or None. A child lives in
         t<P>/ as t<P>_<C>_*.md; every other t<N>_*.md is parent N."""
         p = Path(path)
         d = _CHILD_DIR_RE.match(p.parent.name)
         m = _CHILD_FILE_RE.match(p.name)
         if d and m and m.group(1) == d.group(1):
             return f"{m.group(1)}_{m.group(2)}"
         m = _PARENT_FILE_RE.match(p.name)
         return m.group(1) if m and not d else None

     def created_at_of(meta):
         """The incarnation half of (task_id, task_created_at) from parsed
         frontmatter — the one convention `_created_at` and the TUIs share."""
         created = meta.get("created_at") if isinstance(meta, dict) else None
         return "" if created is None else str(created)

     _UNKNOWN = Entry("unknown", ("read_error",), None, None, None, None)

     def display_for_task_file(root, task_path, created_at):
         """Never raises. The Display for the task the caller SHOWS — its file
         and its incarnation (`created_at`, from `created_at_of` over the
         displayed object's metadata) — or None.

         Absent first, like `read_entry` / `show`: with no record nothing else
         is read, so a task-lookup error never mounts a section for a task
         that has no record. Then the identity of what may be displayed:
         `task_path` must be the active file the store resolves for its id
         (archived / foreign files → None), and the displayed object's
         incarnation must be both the live file's and the record's (a stale
         object after a delete-and-recreate → None). A failed lookup with a
         record present is unknown, never an absence."""
         try:
             tid = task_id_for_file(task_path)
             if tid is None:
                 return None
             if load_record(str(root), tid)[0] == "absent":
                 return None
             live = Live(str(root), tid)
             if live.task_state == "missing":
                 return None
             if live.task_path is None:          # lookup error: identity unknown
                 return display_entry(_UNKNOWN)
             if not os.path.samefile(live.task_path, task_path):
                 return None
             if live.task_state == "ok" and live.created_at != created_at:
                 return None                     # the displayed object is another incarnation
             state, reasons, rec = record_verdict(str(root), tid, live)
             if rec is not None and rec["task_created_at"] != created_at:
                 return None                     # covers a task file that could not be read
             return display_entry(_entry_from(state, reasons, rec))
         except Exception:
             return display_entry(_UNKNOWN)
     ```
     - `_created_at(raw)` is refactored to return `created_at_of(meta)`, so the
       store and the TUIs cannot drift on the convention (the board's `Task`
       parses with the same `task_yaml.parse_frontmatter`).
     - `_entry_from(state, reasons, rec)` is extracted from `read_entry` (which
       keeps its behaviour) and shared.
     - One `Live` is built and handed to `record_verdict`, so the task and plan
       are read once; a record that vanishes between the two reads reads
       `absent` → None.
     - `samefile` raising for a vanished file lands in the `except` → unknown.

2. **`.aitask-scripts/board/aitask_board.py`**
   - `import plain_words_store` (lib is on `sys.path`).
   - Board helper:
     ```python
     def _plain_words_display(task):
         """The plain-words Display for a task's detail, or None. Archived
         tasks never show one (their store entry is pruned at archival, and a
         leftover after a failed prune is obsolete)."""
         if task is None or getattr(task, "archived", False):
             return None
         return plain_words_store.display_for_task_file(
             Path("."), task.filepath, plain_words_store.created_at_of(task.metadata))
     ```
   - `make_task_detail_screen`: add
     `plain_words_provider=lambda: _plain_words_display(task)`; docstring
     "three helpers" → four.
   - CSS next to `#md_view`: `#sec_plain_words { margin-bottom: 1; }`,
     `.plain-words-mark { color: $warning; }`.

3. **`.aitask-scripts/board/board_detail_screen.py`**
   - `from textual.content import Content`.
   - `__init__`: new required keyword-only `plain_words_provider`, stored as
     `self._plain_words_provider`; module docstring C1 bullet lists it.
   - `compose()`: inside `with VerticalScroll(id="md_view"):`, before
     `yield Markdown(...)`:
     ```python
     pw = self._plain_words_provider()
     if pw is not None:
         title = "Plain words" if pw.mark is None else f"Plain words — {pw.label}"
         with Collapsible(title=title, collapsed=False, id="sec_plain_words"):
             if pw.mark:
                 yield Static(Content(pw.mark), classes="plain-words-mark")
             if pw.text:
                 yield Static(Content(pw.text), id="plain_words_text")
     ```
     (`Content(str)` is plain text: no markup parsing.)
   - `toggle_view`: `for w in self.query("#sec_plain_words"): w.display = not self._showing_plan`
     in both branches; the minimap keeps mounting `before="Markdown"`.

4. **`.aitask-scripts/board/board_trail_view.py`** — `TrailDetailScreen`:
   `__init__(…, plain_words=None)` → `self.plain_words` (docstring: handed
   over by the host, never looked up, C2). In `_sections()`, inside
   `if self.entry is not None:` right after the `_task_header()` rows and
   before `head(f"Entry …")`:
   ```python
   pw = self.plain_words
   if pw is not None:
       head("Plain words" if pw.mark is None else f"Plain words — {pw.label}")
       if pw.mark:
           text.append(pw.mark + "\n", style="italic")
       if pw.text:
           text.append(pw.text.rstrip("\n") + "\n")
   ```
   The task body is still not inlined.

5. **`.aitask-scripts/board/board_trail_screen.py`** —
   `_open_trail_entry_detail`: for a **live** task only (`view.task is not
   None` and not `archived`; an `archived` ghost / cross-repo / missing ghost
   gets none), `plain_words = display_for_task_file(Path("."), view.task.filepath, created_at_of(view.task.metadata))`
   (`from plain_words_store import created_at_of, display_for_task_file`),
   passed as `plain_words=`.

6. **Docs**
   - `aidocs/framework/plain_words_store.md` "Library API for the TUIs":
     `display_for_task_file(root, task_path, created_at)` (absent first;
     identity from location + `samefile` against the store's lookup; the
     displayed object's incarnation must match the live file and the record;
     root is the project root the producers write under, never derived from
     `tasks_dir`), `created_at_of`, `task_id_for_file`,
     `display_entry`, `REFRESH_HINT` / `READ_ERROR_HINT`, the
     unknown-without-text rule, archived → nothing.
   - `website/content/docs/tuis/board/reference.md`: new `#### Plain words in
     Task Detail` after "Gates in Task Detail": shown at the top of the task
     body, expanded, scrolls with it; title states; absent when none is saved
     and for archived tasks; refresh route `e` then `>tr` (relref
     `/docs/skills/aitask-shadow`); hidden in the Plan view.
   - `website/content/docs/tuis/trails/how-to.md` (detail paragraph) and
     `.../trails/reference.md` (detail screen): one sentence each.
   - Current-state prose only.

## Tests

- **Update** `tests/test_board_detail_screen.py` `PROVIDERS`: add
  `"plain_words_provider": "_plain_words_display"` (the required-kwonly and
  factory-binding tests then cover the new provider).
- **New** `tests/test_plain_words_display.py`; fixture records written with the
  store's in-process cores (`_inputs_lines` → `BASIS:`, `_save_lines`) against
  real task files, so verdicts are the production ones.
  - *Helper:* `task_id_for_file` — child in `t42/` → `42_1`;
    `t42_2026_release.md` top-level → `42`; child-shaped name outside its
    dir → parent id; non-task → `None`. `display_entry` — absent /
    `other_incarnation` → `None`; fresh → no mark; fresh + `plan_partial` →
    mark, no hint; stale `plan_appeared` → "out of date" + reason + `>tr`;
    unknown `read_error` → `READ_ERROR_HINT`, no `>tr`; `record_unreadable`
    (corrupt record) → text `None`, mark present. `display_for_task_file` —
    numeric-prefix parent `t42_2026_release.md` reads record `42`; an
    archived copy (`aitasks/archived/t43_x.md`) with a leftover record for
    `43` and no active file → `None`; task-dir alias (symlink
    `alias/aitasks` → `aitasks`, path through the alias) → the same record;
    patched `record_verdict` raising → unknown display, no exception.
    *Incarnation:* child `t9/t9_1_x.md` created `X` with a record → shown for
    `created_at="X"`; delete and recreate it at the same path with `Y` and
    save a record for `Y` → the stale object (`"X"`) gets `None`, the fresh
    object (`"Y"`) gets the `Y` text; recreated with `Y` but only the `X`
    record left → `None` for both (`other_incarnation` / mismatch);
    `created_at_of` equals `_created_at` on the same raw text (datetime-typed
    and string YAML values). *Absent first:* no record + an unlistable
    `aitasks/t9/` (chmod 000) → `None`, and the store's `find_task` is never
    called (patched spy); a record present + the same unlistable dir →
    unknown display with `READ_ERROR_HINT`.
  - *Board stale object:* a `Task` object built before the file is
    recreated (new `created_at`, new record) opens with no section.
  - *Board (live, `bf.FixtureBoardTestBase`, like `GateSectionMountTests`):*
    no record → no `#sec_plain_words`; fresh → present, `collapsed is
    False`, title `"Plain words"`, inside `#md_view` before its `Markdown`;
    stale → `"Plain words — out of date"`, mark contains `>tr`;
    `"[bold]x[/bold] [red]y"` renders literally; numeric-prefix parent
    (`t9542_2026_release.md` with record `9542`) shows its text; archived
    task object (`Task.from_text(..., archived=True)`) with a leftover record
    → no section; `toggle_view()` hides it, toggling back shows it.
  - *Board geometry at 120×40 with a long (~3 KiB) description:* `#md_view`
    region equals the region with no entry; `#md_view` bottom ≤
    `#detail_buttons_area` top; after `scroll_to_widget(Markdown)` the
    body's region intersects `#md_view`'s (reachable).
  - *Trails (`_sections().plain`, no App):* block after the task header,
    before `Entry …`; stale mark; body marker still not inlined;
    `plain_words=None` → no block; literal brackets.
  - *Host wiring (`tests/test_board_bytrail_view.py`):* alongside
    `test_board_wires_the_live_task_and_opens_its_description`, write a
    record for the focused live task and assert `screen.plain_words.text`;
    an archived ghost opens with `plain_words is None`; a numeric-prefix
    parent task wires its own record.

## Verification

- `python3 -m pytest tests/test_plain_words_display.py -v`
- Existing: `tests/test_plain_words_store.py`, `tests/test_plain_words_flow.py`,
  `tests/test_board_detail_screen.py`, `tests/test_board_detail_gates_section.py`,
  `tests/test_board_bytrail_view.py`, `tests/test_trails_app.py`,
  `tests/test_board_package_contract.py`, `tests/test_board_detail_nested_actions.py`,
  `tests/test_board_plan_approved_marker.py`.
- `bash tests/run_all_python_tests.sh` — last-line verdict.
- `cd website && python3 check_links.py --build`.
- Step 9 (Post-Implementation): commit and archival per the shared workflow.

Out of scope (pre-existing, noted only): at 120×30 with five meta sections the
dialog already pushes `#md_view` under the buttons without this change.

## Risk

### Code-health risk: low
None identified.

### Goal-achievement risk: low
None identified.

## Post-Review Changes

### Change Request 1 (2026-12-22 11:55)
- **Requested by user:** three concerns from review.
  1. `_live_tasks_by_id` keys live tasks with the filename parser (`task_own_id`). A trail reference to `42` left `t42_2026_release.md` a missing ghost, and a reference to `42_1` resolved to a parent `t42_1_release.md` instead of the child in `t42/`. Use location-aware identity and test a real trail card.
  2. The trail integration test read a fresh record. Give it a real stale (`plan_appeared`) verdict and assert the rendered mark and reason.
  3. `tui_conventions.md` C1 still said `make_task_detail_screen` binds "three" helpers.
- **Changes made:**
  - Moved the location rule `task_id_for_file(path)` from `plain_words_store.py` to `lib/topic_semantics.py`; the store re-exports it. Added `task_location_id(task)` there: the id from `.filepath`, falling back to `task_own_id` when there is no path or the location gives no id, so the old tolerance is kept.
  - Every trail-surface site now uses `task_location_id`:
    - `board_trail_screen._live_tasks_by_id` (the By-Trail mapping);
    - the wave-lane child classification in `board_trail_screen` (~l.1264);
    - `TrailTaskCard`'s `is_child` in `board_trail_view`;
    - `trails_app._live_member_id`, the id `p` / `T` launch for. Fixing the mapping alone would have made a numeric-prefix parent a live card that launches `42_2026`, so this site was in scope too.
  - New tests:
    - `TaskLocationIdTests`: location wins over the parser; the fallback; `TrailsApp._live_member_id` returns `42`.
    - `TrailLiveMappingTests`, through the real projection and a real By-Trail card: ids by location (no `9731_2026`; `9732` is the parent `t9732_1_release.md`; `9732_1` is the child); the child reference reaches the child card with `is_child`; Enter on the numeric-prefix parent card opens the modal with a real stale `plan_appeared` record, asserting `Plain words — out of date`, the reason text and `>tr`.
  - Pre-fix controls: restoring the parser at the mapping fails 3 tests, at `is_child` 1, and at the launch id 1. Clean: 52 pass.
  - Removed the hardcoded helper count from `tui_conventions.md` and from the `make_task_detail_screen` docstring.
  - `aidocs/framework/plain_words_store.md`: says where `task_id_for_file` lives and that the trail surfaces key live tasks by the same rule.
- **Files affected:** `.aitask-scripts/lib/topic_semantics.py`, `.aitask-scripts/lib/plain_words_store.py`, `.aitask-scripts/board/board_trail_screen.py`, `.aitask-scripts/board/board_trail_view.py`, `.aitask-scripts/board/trails_app.py`, `.aitask-scripts/board/aitask_board.py`, `tests/test_plain_words_display.py`, `aidocs/framework/tui_conventions.md`, `aidocs/framework/plain_words_store.md`.
- **Concern resolutions:**
  - 3: fixed in `aidocs/framework/tui_conventions.md`, with the count removed.
  - 1: the doc side is fixed in `aidocs/framework/plain_words_store.md`, which now records the trail-surface identity rule.
  - The other board surfaces that still use `task_own_id` (By-Topic grouping in `board_task_manager.py:166`, card `is_child` in `aitask_board.py:921` / `:5004`, `trail_discovery.py:243/260/457`) are a pre-existing defect, recorded under Upstream defects for Step 8b.

### Change Request 2 (2026-12-22 12:40)
- **Requested by user:** two more concerns.
  1. With the trail mapping fixed, numeric-prefix parents are newly actionable in the board's By-Trail view, but `action_pick_task`, its `run_aitask_pick` fallback and `action_brainstorm_task` still parse the filename: `t42_1_release.md` would launch `42_1`. Use location-aware identity and test the targets without launching.
  2. `TrailTaskCard.compose` and `TrailDetailScreen._task_title` still show the parser's number and name. Derive both from the location and assert them on the numeric-prefix regression test.
- **Changes made:**
  - `topic_semantics.task_location_parts(task)`: `(task_num, task_name)` with the number from the file's location; falls back to `parse_task_filename`.
  - `TrailTaskCard.compose` and `TrailDetailScreen._task_title` use it.
  - Board launches use `task_location_id`:
    - `action_pick_task` and `action_brainstorm_task`;
    - the detail dialog's `pick` / `brainstorm` results in `_on_detail_result`. These are the same launches reached from the dialog's buttons, so they were in scope too.
  - `run_aitask_pick(filename, task_id=None)` takes the resolved id from both callers; it still parses `filename` when no id is given.
  - `tests/test_board_dialog_run_dispatch.py`: the two fallback assertions now expect `(TASK_FILE, "42")`.
  - New `BoardLaunchTargetTests` (`MagicMock` app, `build_pick_screen` stubbed, nothing launches): pick from the card and from the dialog; brainstorm from both; the worker runs the given id, or parses the filename without one. The real numeric-prefix card test also asserts the card title and `_task_title()` read `t9731 2026 release`.
  - Pre-fix controls: restoring the parser at pick-card, brainstorm-detail, card title and detail title fails 1 test each. Clean: 56 pass.
- **Files affected:** `.aitask-scripts/lib/topic_semantics.py`, `.aitask-scripts/board/board_trail_view.py`, `.aitask-scripts/board/aitask_board.py`, `tests/test_plain_words_display.py`, `tests/test_board_dialog_run_dispatch.py`, `aidocs/framework/plain_words_store.md`.
- **Concern resolutions:** `aidocs/framework/plain_words_store.md` now lists the title and launch sites that share the rule. The board still has about 50 other `_parse_filename` sites (By-Topic grouping, In-Flight gate resume, board `T`, child expansion, rename/delete). They predate this task and the trail cards do not reach them, so they stay with the upstream defect for Step 8b.

## Final Implementation Notes
- **Actual work done:** The saved plain-words description is shown in the board's Task Detail and in the trail detail modal.
  - **Board:** a `Plain words` Collapsible, expanded by default, sits inside `#md_view` above the body and is hidden in the Plan view.
  - **Trail modal:** a block follows the task header, for live local cards only.
  - **Shared wording:** both surfaces render the store's `display_for_task_file` (absent first, file identity from location plus `samefile`, the displayed object's incarnation, cwd root) through `display_entry`, which supplies the label, the mark and `REFRESH_HINT` / `READ_ERROR_HINT`.
  - **Board injection:** the board injects it as a fourth provider (C1). The trail host passes it as `plain_words=` (C2).
  - **Identity fix on the trail surface (review rounds 1–2):** `topic_semantics.task_id_for_file` / `task_location_id` / `task_location_parts` now drive:
    - the By-Trail mapping;
    - the trail cards' child flag;
    - the card and detail titles;
    - `ait trails`' `p` / `T` id;
    - the board's Pick and Brainstorm, from the card, from the detail dialog, and the `run_aitask_pick(filename, task_id)` fallback.
  - Docs: the board reference (new "Plain words in Task Detail"), the trails how-to and reference, `aidocs/framework/plain_words_store.md` and `aidocs/framework/tui_conventions.md`.
- **Deviations from plan:**
  - The host-wiring tests live in `tests/test_plain_words_display.py`, not `tests/test_board_bytrail_view.py`. `_trail_doc` is session-backed, so the fake-card tests set `active_trail_handle` first.
  - `task_id_for_file` moved from the store to `topic_semantics`; the store re-exports it.
  - The two review rounds widened the scope from display into trail and launch identity (see Post-Review Changes).
- **Issues encountered:**
  - Measuring at 120x40 showed that any fixed block above `#md_view` pushes the body under the buttons. Hence the in-scroll placement.
  - The first full-suite rerun failed once in `test_relations_analysis_cli::test_now_wait_is_bounded`, with a teardown `OSError` on a spool directory still being written. That code is not touched by this task, and the test passed 3/3 alone and 24/24 with its module.
  - A later run hit my 1800 s timeout at 88% under load 9. The final run: `PYTHON SUITE: PASSED`.
- **Key decisions:**
  - Expanded by default (user).
  - An `unknown` entry with no text shows the mark alone.
  - Archived tasks never show an entry.
  - The location rule falls back to the filename parser when a path gives no id (old tolerance kept).
  - Only the trail surface and its reachable launches were converted, not the whole board.
- **Documentation review:**
  - `website/content/docs/tuis/board/reference.md`: level=ok, prose=ok, reader=not-run(not-beginner), claims=ok. Two claims in the title-state table were corrected during review: the `Plain words — up to date` row for a partly visible plan, and the extra `cannot be checked` reasons.
  - `website/content/docs/tuis/trails/how-to.md`: level=ok, prose=ok, reader=not-run(not-beginner), claims=ok.
  - `website/content/docs/tuis/trails/reference.md`: level=ok, prose=ok, reader=not-run(not-beginner), claims=ok. The wording was changed to the page's own "live local card" / "ghost card" terms.
  - `aidocs/framework/plain_words_store.md` and `aidocs/framework/tui_conventions.md`: level=findings:1, prose=ok, reader=not-run(untagged), claims=ok. The finding (no `depth` field) is left as it is: aidocs contributor docs carry no site frontmatter.
  - No pages deleted or renamed.
- **Upstream defects identified:**
  - `.aitask-scripts/lib/topic_semantics.py:93 (task_own_id) / .aitask-scripts/board/board_widgets.py:336 (TaskCard._parse_filename) — board-wide task identity parses the filename, so a parent named t<N>_<digits>_*.md (e.g. t42_2026_release.md, t42_1_release.md) is read as child N_<digits>.` About 50 call sites are affected:
    - By-Topic grouping (`board_task_manager.py:166`);
    - card `is_child` and child expansion (`aitask_board.py:921`, `:5589`);
    - In-Flight gate resume (`aitask_board.py:5396`) and `run_codeagent_operation`;
    - the board's `T` (`_trail_task_target`, `aitask_board.py:4995`);
    - rename/delete and the detail screen's own ids (`board_detail_screen.py`);
    - `lib/trail_discovery.py:243/260/457`.
- **Notes for sibling tasks:**
  - Use `plain_words_store.display_for_task_file(Path("."), task.filepath, created_at_of(task.metadata))` for any new surface. It never raises and returns `None` to mean "show nothing".
  - Render `Display.mark` / `.text` as plain text (`Content(str)` / Rich `Text.append`).
  - For any task id derived from a task object, prefer `topic_semantics.task_location_id` / `task_location_parts` over `parse_task_filename`.
  - Live trail-session state (`_trail_doc`) needs `active_trail_handle` set first.
