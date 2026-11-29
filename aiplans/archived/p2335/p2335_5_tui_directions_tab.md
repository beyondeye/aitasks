---
Task: t2335_5_tui_directions_tab.md
Parent Task: aitasks/t2335_sitrep_work_directions.md
Sibling Tasks: aitasks/t2335/t2335_6_manual_verification_work_directions.md
Archived Sibling Plans: aiplans/archived/p2335/p2335_*_*.md
Base branch: main
Output branch: main
---

# t2335_5 — the sitrep TUI's Directions tab

## Context

Children 1–4 of t2335 landed the direction records (store format 4), their
computed freshness, the trails highlight overlay and the skill's `>d` code.
Nothing in the sitrep TUI shows them yet: the situation pane prints only the
situation text per slug. This child adds the **Directions** tab to the
item-type tab strip from t2334. It shows ranked direction rows with freshness,
next step and open-item count, plus an "N items in no direction" line. It also
adds a details screen, `z` to open a direction's tasks highlighted in `ait
trails`, and a request key that types `>d` / `>d <direction>` into the agent.

The sibling notes (acknowledged, advisory) were checked against the code:
`store.directions`, `st.known_directions / direction_members /
pending_members / unassigned_items`, `sitrep_direction.VOCABULARY /
UNKNOWN_CODES`, `launch_or_focus_trails(…, highlight=, direction=, title=)`
all exist as described. Contract check r (`tests/test_sitrep_skill_contract.sh`)
requires the skill's "Requests from the sitrep TUI" section to list `>d` in the
same change as the new `AGENT_REQUESTS` row (and refuses a documented code the
table lacks).

## Decisions taken in this plan (review at approval)

- **Request key `D`, footer label "Summarise".** It is free in every sitrep
  scope (`d` is Show/Hide done). Typed line: `>d <slug>` on a direction row or
  the direction details. The store-wide `>d` is typed in the empty state, and
  also on the "N items in no direction" row, because bare `>d` is the skill's
  "propose the whole set", which is how unassigned items get a direction.
- **Row layout follows the file's convention:** fixed cells first, free text
  last, cut by the list's CSS ellipsis (`row_text`'s rule), rather than the
  task's mock order. Line 1:
  `rank · freshness · checked age · N items · next: <ref> · title`. Line 2,
  indented: the summary, or when STALE the first drift reason in plain words.
  `#st-columns` shows a direction header on this tab.
- **A direction with members but no block** (no record) reads `STALE` with
  reason `never summarised`. This is the refresh's own verdict for it
  (`no_record` → stale/never_summarized). A format-3 block or a just-saved
  block shows what is stored (`unknown`, `—`).
- **The situation pane is hidden while the Directions tab is active** (the
  details screen shows each direction's situation text). This gives a 40%
  pane its rows back; `s` is hidden there.
- **The tab is view-only for items.** Item keys (`t a w T x p b P`) and `d f F`
  are hidden on it; `r`, `n`, `l`, `z`, `D`, `Enter`, the arrows, `?`, `j`, `q`
  stay.
- The "no direction" filter on the All tab is per-session view state. It
  composes with the label filter, is named in the header, is cleared by `F`
  ("Clear filter") and by any tab switch.

## Implementation

### Pre-phase (risk mitigations)

1. [verify_two_line_option_render] Before step 3, write a throwaway script in
   the session scratchpad (not the repo). It runs a minimal Textual `App` under
   `run_test(size=(80, 20))`, with one `OptionList` styled exactly like
   `#st-list` (`height: 1fr; text-wrap: nowrap; text-overflow: ellipsis`).
   The list holds a two-line `Text` option whose two lines are both
   longer than 80 cells, plus a one-line option. Then confirm, from
   `render_line` output:
   (a) the two-line option occupies exactly 2 rows;
   (b) each row is cut with `…` and is no wider than the list's content width;
   (c) highlighting the option highlights both rows.
   Run it with the repo's Python (`require_ait_python`). If (a)–(c) hold, keep
   the single-option design of step 3. If not, change step 3's rows to one
   selectable option (line 1, id `dir:<slug>`) plus a disabled continuation
   option (line 2, id `dirx:<slug>`). Keep the highlight/open logic keyed on
   `dir:` ids only, and record the outcome in the plan's Final Implementation
   Notes.

### 1. Model: `.aitask-scripts/sitrep_tui/sitrep_tui_directions.py` (new, pure, never raises at render time)

- `REASON_TEXT: dict` — one plain-words entry for **every** code in
  `sitrep_direction.VOCABULARY` (never_summarized → "never summarised",
  baseline_too_large → "too many inputs to check", baseline_unreadable → "the
  saved inputs could not be read", check_incomplete → "the last check did not
  finish", trail_unreadable → "a linked trail could not be read",
  task_unreadable → "a task could not be read", member_added → "item added",
  member_closed → "item closed", member_removed → "item removed",
  task_completed → "task completed", task_archived → "task archived",
  task_deleted → "task deleted", trail_stale → "trail drifted",
  trail_new_version → "trail has a new version", next_invalid → "next step no
  longer valid", inputs_changed → "inputs changed").
- `reason_text((code, count, keys))` → `REASON_TEXT.get(code, code)` (an
  unknown code is shown **raw**, never dropped), then `: k1, k2` when there are
  keys, ` (+N more)` when `count > len(keys)`, ` (N)` for a keyless count > 1.
- `FRESHNESS_WORD = {"current": "current", "stale": "STALE", "unknown":
  "unknown"}` (anything else → raw).
- `@dataclass(frozen=True) DirectionView`: slug, rev (0 = none), has_record,
  title (`record.title or slug`), rank (0 = unranked), freshness, checked_at,
  next, summary, drift (tuple), situation (tuple), trails (tuple of handles),
  pending (tuple of nums), members (tuple of nums).
- `direction_views(store) -> list[DirectionView]` in `st.known_directions`
  order (ranked by rank, then the unranked by slug). It builds
  `st.direction_members(store)` once. A block-less slug gives
  `has_record=False, freshness="stale", drift=(("never_summarized", 0, []),)`.
  A `None` store gives `[]`.
- `needs_attention(views) -> bool`: any freshness other than `current` (drives
  the tab mark).
- `direction_task_ids(store, slug) -> (ids, unsendable)`: the highlight set,
  reconciled with the **launcher's own grammar**. For each **pending** member,
  in member order, take its task ref: a local `t<N>[_<M>]`, a cross-repo
  `<proj>#[t]<N>[_<M>]` (`st.LOCAL_REF_RE` / `st.XREF_RE`), or
  `recover:t<N>` (`st.parse_recover_ref`). Each candidate goes through
  `agent_launch_utils.normalize_highlight_id`, the real validator the launcher
  applies; it is imported, never copied.
  - A ref it accepts joins `ids` (duplicates collapsed in order).
  - A ref the sitrep grammar accepts but the launcher refuses goes to
    `unsendable`, as the original ref, never rewritten or lowercased: the
    project name is identity. Examples: `Mobile#42`, `mobile.app#42`.
  - Any other ref is not a task and is skipped.

  The launcher refuses a whole set over one bad id, so filtering here is what
  keeps the valid highlights.
- `highlight_title(view) -> str | None`: the record's own `title` when it is
  non-empty and `agent_launch_utils.valid_highlight_title` accepts it. Else
  None. **The display fallback (the slug) is never sent as a title**: a valid
  121-character slug would break the 120-character title rule. With no title,
  the trails banner falls back to the slug that `direction=` carries, as long
  as the launcher keeps it (512 characters at most).
- Columns, shared by header and rows so they align by construction (the
  `_cells` pattern): `DIR_COLUMNS = (("#", 2), ("Fresh", 7),
  ("Checked", model.AGE_CELL_W), ("Items", 9), ("Next", 10), ("Direction", 0))`.
  `direction_header_text()`; `direction_row_text(view, now) -> str` returns two
  lines joined by `\n`. Line 1 is the cells: rank or `-`; the freshness word;
  `model.age_cell(checked_at, now)`; `1 item` / `N items` over the pending
  members; next cut to 10 cells with `…`, or `—`; then the title. Line 2 is
  `"   " + text`, where the text is `reason_text(drift[0])` when the freshness
  is stale and drift is set. Otherwise it is the summary, or `(no summary yet)`.
- `unassigned_text(n)` → `"N items in no direction"` (`1 item …`).

### 2. Tab descriptor + strip (`sitrep_tui_model.py`, `sitrep_tui_widgets.py`)

- `ListTab` gains `kind: str = "items"`. `holds()` returns False when
  `kind != "items"`. Append
  `ListTab("directions", "Directions", "Dir", "D", None, kind="directions")`
  **last** in `LIST_TABS`. Update the module comment (no longer "every tab
  filters items").
- `tab_counts`: count items only for `kind == "items"` tabs; `directions` =
  `len(st.known_directions(store))` (0 for a `None` store; stays in the
  never-raises `try`).
- `strip_segments`: rows may carry an optional 7th element `flag` (default
  `""`, so every 6-tuple caller and test is unchanged). Each candidate renders
  `count + flag` (` Directions 4! `, `Dir4!`, `D4!`), and the capped layout
  budgets `cell_len(mark) + cell_len(flag)`. The docstring states that six tabs
  fit from 23 cells (6×3+5) in the capped layout, and that 30 columns remains
  the documented minimum.
- App `_render_tabs`: passes `flag="!"` for the directions row when
  `needs_attention(direction_views(store))`.

### 3. App: the tab view (`sitrep_tui_app.py`)

- `_apply`: also compute `self._dir_views = dirs.direction_views(self.store)` and
  `self._unassigned = frozenset(st.unassigned_items(self.store))` (empty when
  `store is None`).
- `_rebuild_list`: when `model.tab_by_id(self._tab).kind == "directions"`,
  delegate to a new `_rebuild_directions(tab_switched)` and return.
  - One option per view: `Option(Text(direction_row_text(v, now)),
    id=f"dir:{v.slug}")`. Ids never start with `c`, so `_selected_cid()` stays
    None and every item action is hidden by construction.
  - The empty state is a disabled `Option("No directions yet — press <D> to
    ask the agent to propose them (>d).", id="dirnone")`, with the effective key
    from `key_for("request_directions")`.
  - Then always a final `Option(unassigned_text(n), id="unassigned",
    disabled=(n == 0))`.
  - Highlight kept **by option id** (else clamped to the old position). On
    `tab_switched` it goes to the first selectable row. Record
    `self._dir_revs = {slug: v.rev}` and `self._dir_labels = {id: plain}` for
    the drawn generation. `_order` stays `[]`.
  - `#st-columns` gets `dirs.direction_header_text()`. Call `_render_tabs()` and
    `refresh_bindings()` as the item path does.
- `_refresh_ages`: on the Directions tab, recompute each row and
  `replace_option_prompt` where its text changed (the "age label refreshed like
  the other ages" rule).
- `_render_situation`: the pane is hidden while the Directions tab is active.
  `_select_tab` re-renders it.
- `_passes`: add the no-direction filter: `self._unassigned_only` → `item.num in
  self._unassigned`. `_visibility_note` appends
  ` · in no direction (<F> clears)`. `_select_tab` clears `_unassigned_only`.
  `action_clear_label_filter` clears both filters. `check_action` lets
  `clear_label_filter` show when either filter is on (item tabs only).
- Opening rows: a helper `_open_row(option_id)`, used by **both**
  `action_open_item` and `on_option_list_option_selected` (the one open path):
  - `c<N>` → `open_item` (unchanged);
  - `dir:<slug>` → `open_direction(slug)`;
  - `unassigned` → `self._tab = "all"`, `_unassigned_only = True`, rebuild
    (`tab_switched=True`), and re-render the header.

  `check_action("open_item")` is true for a selected cid, or (Directions tab) a
  highlighted enabled `dir:` / `unassigned` row.
- `check_action`: on the Directions tab, `toggle_closed`, `filter_labels`,
  `clear_label_filter` and `toggle_situation` → False.

### 4. App: `DirectionDetailScreen` (in `sitrep_tui_app.py`, beside `ItemDetailScreen`)

- `_OpenLinkMixin, ShortcutsMixin, GuardedDismissMixin, Screen`,
  `_shortcuts_scope = "sitrep_tui.direction"`, `_links_id = "dd-links"`,
  `_SPLIT_CSS`, `_SPLIT_BINDINGS`. Snapshot identity: `direction_slug` and
  `direction_rev` properties.
- Title: `Direction: <title> (<slug>)`. Body (`Content` via `_section` /
  `_field`, store text plain, never markup):
  - Direction section: Rank (`N` / `unranked`); Freshness (word, plus
    `checked <age>` / `never checked`); Next (`—` when empty); Items (`N open,
    M in all`); Trails (`N linked` / `none linked`); `No record yet` when
    `has_record` is false.
  - Summary section: the full text, or `No summary yet.`
  - Drift section: one line per reason (`reason_text`), shown only when there
    is drift.
  - Situation section: every situation line, or `No situation text.`
  - `refresh_ages(now)` re-renders the body (age only; the snapshot is
    unchanged).
- Links list:
  - The pending members grouped by slot. Iterate `st.SLOTS` (`(slot, heading)`
    pairs, as `model.group_items` does), skip the closed slots, and use
    `model.group_label(slot, heading)`: with the heading argument it yields
    **Now / Next / Waiting**, while `group_label(slot)` alone gives `""` for
    next and waiting. A disabled heading row per non-empty group, then rows
    `c<N> — <title>` with id `item:<N>`. Enter → `app.open_item(N)` (the usual
    item details).
  - Then one row per linked trail, `Trail: <handle>`, with id
    `trail:<handle>`. Enter → `app.open_direction_trail(screen, handle)`.
  - With no linked trail, one disabled row: `No linked trail — <D> asks the
    agent to re-summarise (>d <slug>)`.
  - With no members and no trails, a disabled `No open items or trails`.
- `highlighted_trail()` returns the highlighted trail handle, as
  `ItemDetailScreen` does.
- `app.open_direction(slug)`: refuse with a toast when the slug is no longer
  known; else push `DirectionDetailScreen(view, store snapshot)`.
- `lib/shortcut_scopes.py`: add `"sitrep_tui.direction"` to the
  `sitrep_tui_app` scopes tuple. The module is already listed, so the sweep
  needs no new entry; `tests/test_shortcut_scopes.py` confirms it.

### 5. Request key (`sitrep_tui_requests.py`, `sitrep_tui_actions.py`)

- `AgentRequest` gains `bare: str = ""`. New row, last in the table:
  `AgentRequest("request_directions", "D", "Summarise", ">d {direction}",
  bare=">d")`. It is not an `ITEM_REQUESTS` member.
- `build_request(req, item=None, store=None, text="", direction=None)`: a
  non-None `direction` replaces the item-derived field and must match
  `st.DIRECTION_RE`, else `""`. When the template needs `{direction}` and it is
  empty, use `req.bare` if set, else `""`. The final line still goes through
  `delivery.request_line_error`.
- `ACTION_BINDINGS` picks the row up automatically (it is built from the
  table). `action_request_directions` → `_start_request`.
- `_start_request` / `check_action`: also allowed on `DirectionDetailScreen`
  (so `n` works there too; the item requests stay hidden because no item is in
  context). For `request_directions` the gate is: the Directions tab is the
  active main view, or a `DirectionDetailScreen` is on top; plus
  `request_available()` and a usable store; `None` (shown, disabled) while a
  request is in flight.
- **Target resolution, synchronous, at key press.** The target comes from
  what the user saw:
  - a `dir:<slug>` row: `(slug, self._dir_revs[slug])`, the rev **as drawn**;
  - a `DirectionDetailScreen`: `(direction_slug, direction_rev)`, the rev **as
    opened**;
  - the `unassigned` row or the empty state: the store-wide `>d`, with no rev.
- **Fast fail at the key press (no disk read):** compare the seen rev with
  `self.store`. A mismatch → refuse with a toast, and trigger the ordered
  reload below. This only spares a delivery that is already known to be stale.
- **The authoritative check runs inside the delivery, at its after-readiness
  checkpoint, immediately before the guarded paste.** `self.store` is the last
  2-second poll. The real delivery then resolves the pane and drains the
  composer (`COMPOSER_DRAIN_SECONDS`, 0.5 s) before it types. A check made
  before delivery would therefore miss a write during either window.
  - `monitor/agent_request_delivery.py`: `deliver_sitrep_request(..., precheck=None)`.
    `precheck` is an optional async callable, awaited **after** readiness
    passed and after the `after_readiness` pause seam, as the last step
    before `guarded_paste_text`.
    - It returns `""` to go on, or a reason; a reason →
      `_refused(R_STALE_TARGET, reason, text)` with nothing typed.
    - A `precheck` that raises is the same refusal, with detail `precheck_error`.
      It fails closed: an unproven target is never typed.
    - Add `R_STALE_TARGET = "stale_target"` and its `_REFUSALS` sentence: `the
      direction changed since the key was pressed — nothing typed`.
    - Without `precheck` every call behaves exactly as today.
  - The TUI's `deliver` seam (`_tmux_seams`) passes `precheck` through:
    `async def deliver(line, precheck=None)`. `_deliver_flow` passes it for `D`
    only.
  - The TUI's precheck for `>d <slug>` (`_direction_precheck(slug, seen_rev)`)
    does a **fresh read**:
    `await asyncio.to_thread(model.load_snapshot, self.store_dir)`, with no
    prev digest, so it always parses the bytes it hashed. It returns a reason
    for:
    - an unusable read (`todo_error`, or no store): `store_unreadable:<err>`;
    - the slug no longer known: `gone`;
    - a rev ≠ seen rev: `rev_moved:<seen>-><now>`.
    Otherwise `""`. **Its snapshot is never applied** (see the ordering rule).
  - Residual window: the few tmux calls between the precheck and the paste.
    The skill re-reads the store fresh on every request ("Read fresh first"),
    which covers that window. The docs say so.
- **Ordering: one serialized reload path, never a side-channel apply.**
  - `_poll_store` does its read **and** its `_apply` under one
    `asyncio.Lock` (`self._reload_lock`), so applies happen in read order and an
    older read can never overwrite a newer applied store.
  - A `D` refusal (fast fail, or `stale_target` from the precheck) calls
    `await self._reload_now()`, which is the same locked `_poll_store` body.
  - Details are replaced afterwards **from `self.store` as then applied**,
    never from the precheck's own read. Then the toast `<slug> changed since
    the row was drawn / these details were opened — press <D> again`.
  - The result panel is shown for `stale_target`, as for every non-submitted
    result.
- The inflight flag is cleared exactly once on every path, raising or not
  (the existing `finally` in `_deliver_flow`).
- The store-wide `>d` has no rev and no precheck; it is sent as `>p` is.
- The precheck is added for `D` only. `t/a/w/T` keep their existing
  `self.store` re-check (unchanged behaviour, out of scope).
- `_KEY_PLACEHOLDERS` / `model.DEFAULT_KEYS`: add `"k_directions":
  "request_directions"` / `"D"` so the rows' and details' hint texts name the
  effective key (`test_how_text_defaults_follow_the_bindings` pins the pair).

### 6. `z` on a direction (`sitrep_tui_actions.py`, `sitrep_tui_trails.py`)

- `_direction_context()` returns the `(slug, rev)` in view: a
  `DirectionDetailScreen` on top, or a highlighted `dir:` row on the Directions
  tab. Otherwise None.
- `check_action("open_in_trails")`: when a direction is in context, it is
  shown whenever the store is usable (a direction with no trail says so on
  press). This branch runs **before** the `ITEM_ACTIONS` branch; the item path
  is unchanged.
- `action_open_in_trails`: with a direction in context →
  `_open_direction_trails(slug, chosen=highlighted_trail() on details)`:
  - Re-resolve against the **current** store (the slug must still be known).
    Its trails are the current record's handles. Compute
    `(ids, unsendable) = direction_task_ids(store, slug)`.
  - No trail → warning toast `<title> has no linked trail — press <D> to ask
    the agent: >d <slug>`. Nothing is launched.
  - **Anything known before the launch that limits the highlight is
    explained BEFORE the jump, in a dialog in this TUI.** After the jump the
    user may be in another tmux session, and `_jump_in_project_session` returns
    no notices after a successful cross-session switch. On the trails side,
    the banner may be generic: an untitled direction with a slug over 512
    characters loses both name fields at the launcher and reads only
    "highlight". So neither a toast nor the trails banner is relied on.
    - A dedicated **`DirectionTrailDialog`** (`GuardedModalScreen`, in
      `sitrep_tui_trails.py` beside `TrailPickerDialog`), **not**
      `ConfirmDialog`. ConfirmDialog wraps its title and body and has no docked
      buttons, so a long slug or ref list pushes the warning and both buttons
      off a 16-row pane. Its layout follows `AskAgentDialog`'s short-pane rules,
      top to bottom:
      - the title, **one line** (`height: 1; text-wrap: nowrap; text-overflow:
        ellipsis`): `Show <title or slug> in trail <name>`, elided;
      - the **warning**: short, **fixed** lines that never include the
        direction name, a ref or a trail name. Those live in the elided title
        and the scrolling list only. Each line is at most 24 cells, so it fits
        unwrapped in the 26-cell body of a 30-column pane:
        - bare: `No task to highlight.` / `Old highlight stays;` /
          `h in trails clears it.`;
        - partial: `<N> refs not sendable.`, where N ≤ 9999 still fits.

        These live in `DIALOG_WARNING_BARE` / `dialog_warning_partial(n)`, are
        drawn with `height: auto`, and are never in the scrolling part;
      - the skipped refs, in a `VerticalScroll` with `height: 1fr` that takes
        only what is left and may shrink to nothing. It shows at most
        `DIALOG_REFS_SHOWN = 5` refs, one per line, each cut by `nowrap` +
        `ellipsis` (a project name is unbounded in the store grammar), then
        `… and K more (N in all)`. The count is also in the fixed warning line,
        so it survives even when the list area is zero rows. The longer
        explanation (the kept-highlight sentence of the bare case) sits at the
        top of this scrolling area, as optional reading;
      - the buttons `Open trail` / `Cancel`, docked at the bottom (`dock:
        bottom; height: 3`). Container `max-height: 100%; padding: 0 1`. Esc /
        Cancel → nothing launched. The focus starts on Cancel.

      It is shown when either of these holds:
      - **Empty highlight set** (`ids` empty: every member closed, or the
        only refs left are unsendable). A linked trail is still a valid link,
        so the trail opens with a bare jump (`highlight=None`). The question
        says: `None of the open items of <title> has a task that can be
        highlighted, so the trail opens without a new highlight. If that
        trail's tab already shows a highlight, it is from an earlier request
        and stays; Clear Highlight (h) in ait trails removes it.` A bare jump
        **keeps the overlay the tab already has**
        (`TrailsApp._deliver_trail_focus`). There is no clear request in the
        protocol, and adding one would change t2335_3's wire format; it is not
        done here.
      - **Some refs cannot be sent** (`unsendable` non-empty, `ids` not
        empty). The question names them, and the rest are highlighted.
    - **On `Open trail` the launch is recomputed and compared with what the
      dialog showed.** The dialog carries the shown state: `mode`
      (`partial` / `bare`) and `skipped` (the tuple of unsendable refs).
      - The callback first runs the ordered reload (`usable = await
        self._reload_now()`), so a membership change made while the dialog was
        open is seen.
        - `_reload_now()` returns True only when, after its locked read+apply,
          `self.store is not None` **and** `self.todo_error == ""`. On a parse
          failure `_apply` keeps the **last good** store and sets `todo_error`,
          and an unchanged digest applies nothing. Neither case proves the
          store current, so a launch is never allowed from the cached copy.
        - `usable` False → **no launch**. Restore (`restore_store`) is a
          main-screen action (`MAIN_ACTIONS`; `check_action` refuses it on a
          sub-screen), so the toast depends on where the dialog returns:
          - to the main list: `the store could not be read — nothing opened;
            press <R> to restore`;
          - to a `DirectionDetailScreen`: `the store could not be read —
            nothing opened; go back to the list (<Back>) and press <R> to
            restore`.

          `<R>` is the **effective** Restore key (`key_for("restore_store")`,
          user overrides included). `<Back>` is the effective key of the
          details screen's `close` binding, through
          `keybinding_registry.resolve_key("sitrep_tui.direction", "close",
          "escape")`. The main list's banner shows the error. §8 asserts both
          wordings, with a remapped Restore key.
        - Then it re-resolves the direction and the handle (gone → toast, no
          launch, as the picker does), and recomputes `(ids, unsendable)` from
          `self.store`.
      - The same usable-reload requirement applies to the `D` refusal path in
        §5: when the reload after a refusal is unusable, the details are
        **not** replaced from the cached store. The request was refused
        anyway, and the toast names the store error.
      - Same `mode` and same `skipped` → launch with the recomputed `ids`.
        Which ids is not part of the promise; how many cannot be sent, and
        whether any highlight is sent, is.
      - Different, and the new state still needs a dialog → **re-present** a
        new `DirectionTrailDialog` with the recomputed text, plus a notice
        line `The direction changed while this was open.` Nothing launches
        until that one is confirmed (the same rule again).
      - Different, and the new state needs no dialog (every ref is sendable
        now) → no launch, and the toast `<title> changed while the dialog was
        open — press z again`.
    - More than `HIGHLIGHT_MAX` ids is the launcher's own warning (the trail
      still opens, and its banner says `showing 256 of N`). It needs no
      dialog.
  - **After the launch:** a same-session launch toasts the launcher's
    warnings, as `open_in_trails` does. After a cross-session switch, nothing
    is shown in this TUI, and nothing needs to be: everything known before the
    launch was already in the dialog.
  - One trail, or a highlighted details row → launch. Several →
    `TrailPickerDialog`. Generalise it with an optional `title=` kwarg (default
    unchanged: `Show t<id> in which trail?`). Rows are `TrailRef(handle, name)`,
    where the name comes from the last membership scan when known (else the
    handle). The callback re-resolves the direction and that the handle is
    still linked.
  - `app.open_direction_trail(screen, handle)` (Enter on a details trail row)
    does the same re-check for that handle.
- Launch (thread worker) runs the new
  `open_direction_in_trails(root, handle, ids, slug, title)` in
  `sitrep_tui_actions.py` through `_jump_in_project_session`:
  `alu.launch_or_focus_trails(dest, project, handle, highlight=ids,
  direction=slug, title=highlight_title(view))`, or with `highlight=None`
  (and no direction or title) for the empty set. The launcher bounds a slug
  over 512 characters itself, with a warning. The cold hint is
  `./ait trails --trail <handle> --highlight=<ids> --highlight-direction=<slug>`,
  plus `--highlight-title=<title>` only with a title, or `--trail <handle>`
  alone for the empty set. The shown message is
  `Showing <title or slug> in trail <name>`. The launcher's joined warning
  string is shown as is, as a warning: truncation to 256, a dropped long slug,
  and an old running trails all arrive in it.

### 7. Skill text + goldens

- `.claude/skills/aitask-sitrep/SKILL.md.j2`, "Requests from the sitrep TUI":
  - Add two list lines: `` `>d <direction>` — re-summarise that direction
    (`>d`); `` and `` `>d` — propose the directions (`>d`). ``
  - In the fresh-read paragraph: "for `>d`, the reads of its step 1".
  - Add a check bullet: `` `>d <direction>` — a direction `directions`
    lists (`directions <direction>` is not `NOT_FOUND:`); a bare `>d` needs no
    check. ``
  - Check that "these are the only lines it types" is still true.
- Regenerate `tests/golden/skills/aitask-sitrep/SKILL-{default,fast,remote}-claude.md`
  with the documented command (`skill_authoring_conventions.md`, "Regenerate
  goldens"), and review the diff: it must contain only these lines. Then run
  `./.aitask-scripts/aitask_skill_verify.sh`. The Codex and OpenCode stubs
  render from the same `.j2`, so no port task is needed.

### 8. Tests

- `tests/test_sitrep_tui_app.py`:
  - **Model tests** (in-memory `st.TodoStore` and the writer fixture):
    - rank order, with unranked directions after the ranked ones;
    - each freshness state: current, stale with drift, unknown, block-less →
      STALE `never summarised`, format-3 block → unknown;
    - `REASON_TEXT` keys == `set(sitrep_direction.VOCABULARY)`;
    - an unknown code is rendered raw, and keys / `(+N more)` / count render;
    - the row is two lines and line 2 follows the stale/summary rule;
    - header/row column alignment;
    - `direction_task_ids` (local, xref, recover, dedupe, closed members
      skipped);
    - `tab_counts` gains `directions`, and the descriptor test admits the
      non-item tab;
    - every item stays in exactly one *item* type tab, and the Directions tab
      holds none.
  - **Update the five-tab pins** to six: marks/shorts distinct, `TAB_MEMBERS`,
    `_strip_rows`, the layout and mnemonic tables at 100/45/30/19 cells, and the
    arrow-cycle test (after **Watches** comes **Directions**, then **All**).
  - **App tests:**
    - the tab is last, and its label counts directions with `!` when one is not
      current (none when all are current);
    - the empty state names the effective `D` key;
    - the no-direction line, Enter on it → All tab with exactly the unassigned
      items, header note, `F` clears, a tab switch clears;
    - Enter → `DirectionDetailScreen`: sections, member groups, trail rows,
      no-trail row; Enter on a member opens its item details;
    - a direction with pending members in **all three** slots shows the
      visible headings `Now`, `Next` and `Waiting` (the exact labels, none
      empty);
    - the situation pane is hidden on the tab;
    - item keys and `d f F s` are hidden on the tab;
    - the age label refreshes on the tick;
    - a reload keeps the highlighted direction by id;
    - **80-column geometry**: at `(80, 20)` and `(80, 16)`, every direction
      option renders exactly 2 lines, each ≤ the list width, with long
      titles/summaries cut by `…` (rendered lines via `render_line`, as
      `TabTests.rendered_line` does);
    - the strip fits at 30 columns with six tabs;
    - `tests/fixtures/sitrep/store_v3` (format 3) and a store with situation
      text but no direction fields both render the tab without error.
- `tests/test_sitrep_tui_requests.py`:
  - `build_request` for `request_directions`: `>d alpha`, bare `>d`, an invalid
    slug → `""`, `{}` in a slug impossible by grammar;
  - the binding matrix: shown on the Directions tab (direction row, unassigned
    row, empty state) and on direction details; hidden on item tabs and item
    details, and while the agent is not running; disabled in flight;
  - sends `>d alpha` / `>d`;
  - **stale-rev refusal against the disk, not the poll**: the app runs with a
    reload interval far beyond the test. `FakeDeliver` gains a `precheck`
    hook: it awaits the passed `precheck` at its simulated after-readiness
    point, and types the line only when the precheck returns `""`, like the
    real delivery.
    - **A write during readiness.** `FakeDeliver` runs a callback inside its
      readiness window, before it calls `precheck`, which changes the
      direction on disk with the real writer (`direction-set alpha
      --expect-rev <rev> --title …`, rev moves). Press `D`: the key-press fast
      check passes, because nothing has polled. Then **no** line is typed,
      the result is `refused:stale_target`, and after the ordered reload the row
      shows the new rev.
    - The same on details: they are replaced from the applied store, and
      nothing is typed.
    - **Positive control**: no disk write → `>d alpha` is typed.
    - An unusable fresh read (todo.md corrupted on disk during readiness) →
      nothing typed, `stale_target` with `store_unreadable`.
    - The inflight flag is cleared on every one of these paths (a second `D`
      works).
  - **Completion order (ordering rule).**
    - The precheck's read is made slow (the loader patched to wait on an
      Event), and meanwhile a disk write (rev 3) plus `_poll_store()` applies
      rev 3.
    - Then the precheck finishes, from its read at rev 2.
    - Assert: the applied revs, recorded by wrapping `_apply`, never decrease.
      `self.store` holds rev 3, and the replaced details show rev 3, never 2.
    - Also two concurrent `_poll_store()` calls apply in read order (the lock).
  - the parity test picks up the row; `test_no_key_collides` covers `D`.
- `tests/test_sitrep_request_delivery.py` (`OrchestratorTests`, the real
  `deliver_sitrep_request` with `FakeMon`):
  - `precheck` is awaited after both readiness captures and the mode read,
    and after the `after_readiness` pause, before `load-buffer`;
  - a reason → `refused:stale_target`, with no `load-buffer` / `paste` in
    `mon.events` and `mon.stdin` empty;
  - a raising precheck → the same, detail `precheck_error`;
  - `precheck=None` → the exact existing event sequence (regression pin);
  - **a write during readiness with the real delivery**: `pause` at
    `after_readiness` writes the store on disk with the real writer (rev
    moves), and the precheck is the TUI's own `_direction_precheck` reading a
    real store dir. Result: nothing typed, `stale_target`.
- `tests/test_sitrep_tui_trails_actions.py`:
  - `z` on a direction with one trail → `launch_or_focus_trails` mocked,
    called with `highlight=[ids]`, `direction=slug`, `title=title`;
  - two trails → the picker with the direction title, and its callback
    re-check;
  - no trail → a toast naming `>d <slug>` and no launch;
  - Enter on a details trail row launches that handle;
  - **empty highlight set, after a populated one on the same trail**: z on a
    direction with tasks launches with `highlight` / `direction` / `title`, and
    no dialog appears.
    - Then Enter on the trail row of a direction with no highlightable task,
      linked to the **same** trail, shows the `DirectionTrailDialog` **before**
      any launch. The mock still records one call, and the question names the kept
      highlight and `h`.
    - `Open trail` → a second call, with `highlight=None`.
    - Cancel → no second call.
    - The same for `z` on that direction;
  - **`DirectionTrailDialog` layout at the required pane sizes** `(80, 16)` and
    `(80, 20)`, and at `(30, 16)` as the TUI's documented minimum width. The
    cases:
    - an untitled direction with a valid **513-character** slug;
    - **99** skipped refs (valid sitrep xrefs the launcher refuses, e.g.
      `Mobile#1` … `Mobile#99`);
    - one 400-character project-name ref.

    For each case, assert from the rendered screen:
    - both buttons' regions lie fully inside the screen region and are not
      covered by another widget (`screen.get_widget_at` at each button's
      centre returns that button);
    - **the essential text is painted**, for each fixed warning line (bare:
      all three; partial: the count line):
      - for **every cell row** of the warning widget's region,
        `screen.get_widget_at(x, y)` returns the warning widget, so the docked
        buttons cover none of it;
      - that widget's rendered lines (`render_line`) contain each fixed line
        in full, unwrapped and not elided;
    - the title is exactly one rendered line and ends with `…` when cut;
    - the list shows at most 5 refs plus the `… and 94 more (99 in all)` line,
      when the list area has rows for them;
  - **membership change while the dialog is visible**:
    - members `t10` (sendable) + `Mobile#42` (not) → the dialog says partial.
      While it is open, close `t10`'s item on disk with the real writer. Then
      `Open trail` → **no** launch, and a re-presented dialog that now
      describes the bare jump, with the "changed while this was open" notice.
      Its `Open trail` → a launch with `highlight=None`;
    - the skipped refs change (a second unsendable ref added) → re-presented,
      no launch;
    - the skip set becomes empty (the `Mobile#42` item closed, `t10` still
      open) → no launch, and the "press z again" toast;
    - nothing changed → a launch with the recomputed ids;
    - **a parse failure while the dialog is visible**: corrupt `todo.md` on
      disk, so the mode and skipped refs of the cached last-good store still
      match. Then `Open trail` → **no** launch, the store-error toast, and
      `todo_error` set. Positive control: the same flow without the corruption
      launches;
    - `D` refusal path with an unusable reload: the details are not replaced,
      and nothing is typed;
  - **the successful cross-session jump path**: patch `alu.current_tmux_session`
    / `session_owned_by` / `live_project_session` / `switch_client_to` so that
    the destination is another session and the switch succeeds.
    `open_direction_in_trails` then returns `[]`, so no notice can reach the
    user. Assert that the explanation was already on screen (the dialog was
    pushed, and its text checked) before the launcher mock ran: order the
    events with a shared recorder;
  - **launcher boundary with the REAL validator** (no mocked acceptance).
    Feed what the TUI would send through
    `agent_launch_utils._prepare_trails_highlight(ids, slug, title)` and
    assert `error is None`:
    - members `t10`, `Mobile#42`, `mobile.app#42`, `aitasks#t12_3` →
      `ids == ["10", "aitasks#12_3"]`, `unsendable == ["Mobile#42",
      "mobile.app#42"]`. The pre-jump dialog names both, and after `Open trail`
      the launch carries the two ids;
    - an untitled direction with a **513-character** slug: the dialog is not
      triggered by the slug itself (that is the launcher's warning). The
      launcher's own `_prepare_trails_highlight` drops the slug with its
      warning, and the call still succeeds. This pins the "generic banner" case
      that the toast/banner design could not cover;
    - an untitled direction with a valid **121-character** slug →
      `highlight_title` is None, and the validator accepts the slug (the
      launcher's 512 bound is not reached);
    - a 120-character title is accepted and sent;
    - **negative control**: passing the slug fallback as `title` makes the
      same validator return the title error (proves the check bites);
    - a direction whose only task refs are unsendable → the dialog names
      them, and `Open trail` → the bare jump (`highlight=None`);
  - an `OpenDirectionInTrailsTests` unit set mirroring `OpenInTrailsTests`
    (own session, other session switch, launcher warning passthrough).
- `tests/test_sitrep_tui_actions.py` (named by the task; it covers refresh,
  the item bindings, stale details and the label filter, all of which share
  paths changed here):
  - the no-direction filter composes with the label filter (both on → the
    intersection);
  - `F` clears both, and its footer entry follows either filter;
  - `r` refresh and `x` dismiss still work from the All tab while the
    no-direction filter is on;
  - the stale-details replacement (`_replace_details`) is unchanged for item
    details.

  The existing suite runs unchanged.
- Run: every test file above — `test_sitrep_tui_app.py`,
  `test_sitrep_tui_actions.py`, `test_sitrep_tui_requests.py`,
  `test_sitrep_tui_trails_actions.py`, `test_sitrep_request_delivery.py`.
  Also run `test_sitrep_tui_trails.py`,
  `test_sitrep_tui_frozen_source.py`, `test_sitrep_tui_field_label.py` and
  `tests/test_shortcut_scopes.py`; `bash tests/test_sitrep_skill_contract.sh`;
  the sitrep skill-render golden test (`tests/test_skill_render_*` covering
  aitask-sitrep); `shellcheck` is not needed (no shell edits).

### 9. Docs

- `aidocs/framework/sitrep.md`, "The sitrep TUI":
  - Views: a **Directions tab** bullet (the descriptor `kind`, the count and
    `!` mark, row grammar, reason table, the block-less/format-3 rule, the
    situation pane hidden, the no-direction filter);
  - details: the new `sitrep_tui.direction` scope;
  - Actions: `z` on a direction (highlight set rule, picker, no-trail message);
  - Requests table: a `D` row (`>d <direction>` / `>d`). Its text covers the
    as-drawn/as-opened rev, the delivery `precheck` at the after-readiness
    point, and its residual window. The delivery phase list and the results
    table get `refused:stale_target`.
  - Shared with other sessions: written only under §10. There is no partial
    staging or temp index.
- `website/content/docs/tuis/sitrep/`:
  - `reference.md`: Main list keys `D` and `z` (direction meaning), the
    `→`/`←` wrap text (Directions last), a Direction details key table, the
    Tabs section, the Shortcut scope list, the Requests table row;
  - `how-to.md`: a new "How to Follow Work Directions" section, and the tab
    list in "How to Show One Kind of Item";
  - `_index.md`: a sentence only if the overview lists the tabs.
- `website/content/docs/workflows/sitrep.md` "Work directions and
  implementation trails": steps 1, 4 and 5 name the TUI's `D` and `z` and the
  Directions tab (current-state wording, no history).
- Run `cd website && python3 check_links.py --build`.

### 10. Coordination with other live sessions (shared files)

`git commit -o -- <paths>` commits each path's **working-tree** content. So a
path-scoped commit is correct only when `git diff HEAD -- <path>` is entirely
this task's, and another session's whole-file commit absorbs whatever I wrote
into that file. No check-then-write sequence can **serialize** two writers in
one shared checkout: a foreign write between my check and my write, or after
my last check, gets through. Therefore:

- **Serialization is by explicit handover, agreed BEFORE any implementation
  edit,** not by a guard during the work.
- **The checks only detect.** A detection stops the work without giving the
  task up.

**Why not an isolated checkout:** this runs under `fast` (`create_worktree:
false`). `aitask_plan_externalize.sh` refuses `--worktree` there, and the
landing (merge broker `DIRTY_TREE` gate, or a merge into this checkout) has to
write the same shared files in this same checkout anyway, so isolation would
only move the collision to the landing.

**Allowlist** (every file this task writes; from §1–§9): the new
`sitrep_tui_directions.py`, `sitrep_tui_app.py`, `sitrep_tui_actions.py`,
`sitrep_tui_model.py`, `sitrep_tui_widgets.py`, `sitrep_tui_requests.py`,
`sitrep_tui_trails.py`, `lib/shortcut_scopes.py`,
`monitor/agent_request_delivery.py`, the test files of §8
(`test_sitrep_tui_app.py`, `test_sitrep_tui_actions.py`,
`test_sitrep_tui_requests.py`, `test_sitrep_tui_trails_actions.py`,
`test_sitrep_request_delivery.py`), `SKILL.md.j2` and its three goldens, the
four website pages, and `aidocs/framework/sitrep.md`.

**Shared with live sessions:**
- `aidocs/framework/sitrep.md`: **dirty now** with t2372's uncommitted hunks
  ("The sitrep window": the focus contract / inferred initiator; `p2372_…`
  defines it). t2372 is `Implementing`.
- t2391 (`Implementing`, sitrep next-action advisor) names `SKILL.md.j2` ("Requests
  from the sitrep TUI"), `sitrep_tui_requests.py` (`AGENT_REQUESTS`),
  `sitrep_tui_model.py` and `aidocs/framework/sitrep.md` as its edit
  targets. They are clean vs HEAD now, but it may write them at any time.

**Readiness — ALL of these must hold before the first implementation edit of
ANY file.** The pre-phase spike is exempt: it writes only the scratchpad.

1. **Each other task that touches a shared path either has ended, or has an
   editing order the user confirmed.** This applies to t2372 for
   `aidocs/framework/sitrep.md`, and to t2391 for its four named files.
   - **Ended** means `Done` or archived (`aitask_query_files.sh
     archived-task <id>`, or status `Done`). It does not mean "not
     `Implementing`": a `Ready` or `Postponed` task can be picked again a
     moment after the check.
   - Otherwise the user confirms in chat an **explicit order** for those
     paths: which task edits them first, and that the other writes none of
     them until the first one's commit has landed. The order is restated in
     the plan's Final Implementation Notes.
   - `ait note --with-live` reports a live endpoint. It is not an
     acknowledgment and reserves nothing, so it never counts as a handover.
   - For t2372 there is a further condition when it goes first: its commit is
     in HEAD. That means `git diff --quiet HEAD -- aidocs/framework/sitrep.md`
     passes, and `git show HEAD:aidocs/framework/sitrep.md` contains its hunks
     (`grep -qF` on `**Focus contract.**` and `The initiator is inferred`).
   - The note below is sent either way.
2. **Every allowlist path is clean, with the polarity stated per kind:**
   - an **existing** path P: `git diff --quiet HEAD -- P` exits **0** (no
     staged or unstaged change);
   - a **new** path P (`sitrep_tui_directions.py`): all three probes must
     report **absent**:
     - `git cat-file -e HEAD:P` exits **non-zero**;
     - `git ls-files -s -- P` prints **nothing** (no staged entry);
     - `[ ! -e P ]` holds (no untracked file).

     Any one of them reporting present is a collision, and the gate fails.
   - The gate script's self-test (scratch repo) covers both polarities:
     - an existing path: clean → pass; staged → fail; unstaged → fail;
     - a new path: clean-absent → **pass**; untracked file → fail; staged
       new file → fail; committed → fail.

**Where readiness is decided:**
- **At the planning Checkpoint.** Its question text states the current
  readiness: today (1) fails. Neither t2372 nor t2391 has ended, no order has
  been confirmed, and `sitrep.md` holds t2372's uncommitted hunks. "Approve and stop here" is the
  recommended choice while (1) fails. It leaves **no** implementation edit in
  the checkout and defers the task (Approved-Plan Stop Sequence) with the
  approved plan.
- **Again in Step 7, after the ownership guard and before the first edit.** A
  failure there also exits through the Approved-Plan Stop Sequence
  (`stop_reason=deferred`). This is still safe, because no edit exists yet.

**Once the first implementation edit exists, the task never gives up
ownership to stop.** The Approved-Plan Stop Sequence (lock release, revert to
Ready) is no longer allowed. Instead:
- **Detector, not serializer.** For each allowlist path:
  - record sha256 and `HEAD:P` (or absent) right after each of my writes;
  - before every later write and before the commit, re-verify both, plus
    `git diff --cached --quiet -- P`.

  The script lives in the scratchpad; its failing arms are self-tested in a
  scratch repo first.
- **On a mismatch,** stop writing. The task stays `Implementing` with its lock
  held, and the partial work stays in the checkout under this task's
  ownership. Report which path changed and how (`git diff` of the foreign
  delta vs my last recorded state), then ask the user: wait for the other
  session's commit, or agree a new handover. Never commit, revert or
  overwrite the foreign delta.

**Note to t2391**, sent in Step 7 before readiness check (1) is decided, so
t2391 learns about the overlap even if this task is deferred:

```bash
./ait note 2391 --from 2335_5 --with-live --file - <<'EOF'
...
EOF
```

It says that t2335_5 will add:
- the `request_directions` row (key `D`, a `bare=">d"` field on
  `AgentRequest`, a `direction=` argument of `build_request`);
- the `precheck` seam of `deliver_sitrep_request`;
- the Directions tab descriptor in `sitrep_tui_model.LIST_TABS`;
- two `>d` lines plus a check bullet in "Requests from the sitrep TUI";
- a "Requests into the agent" `D` row in `aidocs/framework/sitrep.md`.

It asks t2391 to leave those files alone until t2335_5's commit lands, or to
follow whatever order the user confirms. The note is advisory; the handover
itself is the user's confirmed order (readiness 1).

**Commit:** `git commit -F - -- <allowlist>`, with no `git add` and no
`reset`. A new untracked file gets `git add -- <that path>` in the same
command. Right before committing:
- the detector check passes for every path;
- the suites of the committed test files are re-run.

After it, check `git show --stat HEAD` against the allowlist count, and that
`git status --porcelain -- <allowlist>` is empty.

### 11. Step 9 (Post-Implementation)

- Commit code, tests, skill and goldens as
  `feature: Add the sitrep TUI Directions tab with details, trails highlight and the >d request key (t2335_5)`,
  per §10.
- Plan file via `./ait git`. Then archive per Step 9 (child task; the
  t2335_6 sibling remains).

## Verification

1. Run each test file listed in §8 directly, and read each file's own
   PASS/FAIL line.
2. `bash tests/test_sitrep_skill_contract.sh` passes, with no
   `UNDOCUMENTED_REQUEST` / `STALE_DOC_CODE` lines.
3. `./.aitask-scripts/aitask_skill_verify.sh` passes, and the golden diff
   contains only the `>d` lines.
4. `python3 check_links.py --build` (in `website/`) is clean.
5. Manual walk: in a scratch repo, `ait sitrep tui` at 80 columns in a 40%
   pane. This is left to t2335_6, which carries the checklist; mention it at
   the end.

## Risk

### Code-health risk: medium
- `_rebuild_list`, `check_action` and the open paths are shared by every tab; the directions branch and the new gate branches could regress item-tab behaviour (Enter, key gating, highlight keeping) · severity: medium · → mitigation: none (the existing app / requests / trails suites run unchanged in §8, plus the new tab-specific pins)
- Six tabs change the narrow strip layouts; every five-tab pin must move to six without loosening what it asserts · severity: low · → mitigation: none (tables updated value-for-value in §8)
- Shared files with live sessions: `aidocs/framework/sitrep.md` carries t2372's uncommitted hunks, and t2391 names `SKILL.md.j2`, `sitrep_tui_requests.py`, `sitrep_tui_model.py` and `sitrep.md`. A path-scoped commit takes working-tree content, and no check in a shared checkout serializes writers · severity: medium · → mitigation: none (§10: explicit handovers plus a clean allowlist BEFORE any implementation edit, decided at the Checkpoint and re-checked in Step 7 with a deferral exit while nothing is edited; after the first edit, detect only, stop without releasing ownership, never touch a foreign delta)
- The `precheck` seam adds a step to the shared delivery path; a mistake could change the event sequence for every request · severity: low · → mitigation: none (`precheck=None` keeps the exact existing sequence, pinned by an §8 regression test; a raising precheck fails closed)
- The serialized reload (a lock around read+apply) changes the poll path every view depends on · severity: low · → mitigation: none (§8 completion-order and concurrent-poll tests; the existing reload suites run unchanged)

### Goal-achievement risk: medium
- The t2372 / t2391 handovers may not be available now; the whole task then waits (the readiness gate blocks all edits, not only the doc) · severity: medium · → mitigation: none (§10: decided at the Checkpoint, with "Approve and stop here" as the clean, edit-free deferral)
- A zero-highlight direction can only open its trail bare; an overlay left on that tab by another direction stays visible · severity: low (residual — explained before the jump in a confirm dialog in this TUI, since a cross-session switch shows no notice and the trails banner can be generic; pinned in §8 including the successful cross-session path) · → mitigation: none
- Requests are still re-checked only up to the precheck; a write in the last few tmux calls before the paste is not caught by the TUI · severity: low (residual — the skill re-reads the store fresh on every request) · → mitigation: none
- The trails launcher accepts a narrower id/title grammar than the sitrep store; a mismatch would refuse whole highlight sets · severity: low (residual — reconciled with the launcher's own validator in §1, tested through the real `_prepare_trails_highlight` with a negative control in §8) · → mitigation: none
- The "two lines per direction, elide never wrap" geometry depends on how Textual's OptionList renders a multi-line prompt under `text-wrap: nowrap; text-overflow: ellipsis` · severity: low (residual — addressed by inline pre-phase verify_two_line_option_render) · → mitigation: inline pre-phase verify_two_line_option_render
- Interpretive choices (bare `>d` also on the no-direction row, situation pane hidden on the tab, fixed-cells-then-title row order, block-less direction shown STALE) may differ from intent · severity: low · → mitigation: none (listed under "Decisions taken", reviewed at approval)

### Planned mitigations
- timing: pre-phase | name: verify_two_line_option_render | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: two-line OptionList prompt geometry (goal-achievement) | desc: scratchpad Textual render check of a two-line nowrap/ellipsis OptionList prompt at 80 columns, with a two-option fallback

## Post-Review Changes

### Change Request 1 (2026-11-29 14:30)
- **Requested by user:** five review findings: (1) `_reload_now` read the cached store after `_poll_store` swallowed a failed read, so a confirmed jump could launch from the old store; (2) a direction slug that makes `>d <slug>` exceed the 400-character delivery limit left an enabled `D` key with only a generic warning; (3) the no-tmux fallback `./ait trails` command passed every highlight id and the raw slug, which the trails parser refuses (257 ids, 513-char slug); (4) the two-cell rank column cut ranks ≥ 100 to `1…`; (5, follow-up) the trail action rebuilt every direction view and rescanned membership.
- **Changes made:** (1) `_reload_once` returns its own attempt's result (False on an exception, on `todo_error`, or no store); `_poll_store` stays non-raising; `_reload_now` returns it. (2) `D` on such a direction opens `ManualRequestDialog` (why, the exact line, Copy / Close); the delivery limit is unchanged. (3) `direction_trails_command` builds the fallback under `alu._prepare_trails_highlight` (256 ids + `--highlight-total`, slug over 512 left out, title only when valid, each part shell-quoted). (4) `rank_width(views)` widens the rank column to the widest rank (minimum 2) for the header and all rows. (5) the trail flow reuses `self._dir_views` (the applied generation) and `direction_task_ids(..., pending=view.pending)`; after the confirmation reload the views are the freshly applied ones.
- **Files affected:** `.aitask-scripts/sitrep_tui/sitrep_tui_app.py`, `sitrep_tui_actions.py`, `sitrep_tui_directions.py`; tests `test_sitrep_tui_app.py` (failed-attempt reload, wide ranks), `test_sitrep_tui_requests.py` (manual request), `test_sitrep_tui_trails_actions.py` (failed reload in the dialog; fallback parsed by the real `trails_app.main` with an unbounded-form negative control); docs `website/content/docs/tuis/sitrep/reference.md`, `aidocs/framework/sitrep.md`.
- **Concern resolutions:** (1)-(4) fixed as above; (5) fixed inline (low effort, same files) rather than deferred.

### Change Request 2 (2026-11-29 17:30)
- **Requested by user:** four review findings: (1) `ManualRequestDialog` kept the flow layout, so Copy / Close went unpainted at 80×16, 80×20 and 30×16 for a 513-character slug; (2) `_apply` set the digest and store before deriving `_dir_views`, so a failure there left a new store beside old views, and the retry skipped the same bytes as already applied; (3) `test_sitrep_tui_app.tearDownModule` removed `_Fixture`'s template without forgetting it, so a later module in the same pytest process copied a deleted directory (FileNotFoundError when the suites ran together); (4) an attempt that raised (no `todo_error`) still produced the Restore hint, though Restore is disabled without a store error.
- **Changes made:** (1) the dialog follows `DirectionTrailDialog`'s short-pane rules: a one-line elided title (the full slug), fixed `MANUAL_WARNING` lines (≤ 24 cells), the explanation and the line in a `1fr` scrolling area, buttons docked. (2) `_apply` derives checks, task metas, direction views and the unassigned set from the new store first, then commits them with the store, the digest last; `_reload_once` forgets the digest on any failure (so a render failure after the commit is redrawn too) and records `_reload_error`. (3) `cleanup_fixtures()` in the app test module removes AND resets both templates (and their facts / ids); the app and actions modules' teardowns call it. (4) both reload callers (`_recheck_direction_jump`, `_after_direction_refusal`) name Restore only for a diagnosed problem (`todo_error` or no store); a transient failure says "could not be re-read just now … press <z / D> to try again".
- **Files affected:** `.aitask-scripts/sitrep_tui/sitrep_tui_app.py`, `sitrep_tui_actions.py`; tests `test_sitrep_tui_app.py` (failed apply retried against the same bytes; failed render redrawn on retry; `cleanup_fixtures`), `test_sitrep_tui_actions.py` (teardown), `test_sitrep_tui_requests.py` (manual dialog geometry + exact Copy at the three sizes; transient read failure after `D`; `FakeDeliver` fails closed on a raising precheck as the real delivery does), `test_sitrep_tui_trails_actions.py` (transient failure: retry hint, Restore not offered, the retry launches); docs `website/content/docs/tuis/sitrep/reference.md`, `aidocs/framework/sitrep.md`.
- **Concern resolutions:** all four fixed. Negative control for (1): the pre-fix geometry (shared flow CSS, 8-row line area, no dock) fails the new layout test at 80×16 (`#mr-copy` outside the screen); the docked buttons alone or the `1fr` area alone each keep it passing.

## Final Implementation Notes
- **Actual work done:** As planned in §1–§9. The new pure model is `sitrep_tui/sitrep_tui_directions.py`: `REASON_TEXT` (one entry per `sitrep_direction.VOCABULARY` code, pinned by a test), `DirectionView`, `direction_views`, `direction_task_ids` (filtered through `alu.normalize_highlight_id`), `highlight_title`, and the row and column helpers with `rank_width`. The Directions tab is last in `LIST_TABS` (`ListTab.kind`, with `holds()` False for it), and the strip shows a `!` flag (optional 7th `strip_segments` element). The tab has two-line rows, the "N items in no direction" line (Enter → All tab filtered, cleared by `F` or any tab switch), and a `DirectionDetailScreen` (scope `sitrep_tui.direction`, members grouped Now / Next / Waiting via `model.group_label(slot, heading)`, trail rows). `z` on a direction uses `DirectionTrailDialog`, which explains a bare or partial highlight BEFORE the jump and recomputes the launch on Open. `D` types `>d <slug>` / `>d`: a fast check at the key press, then the authoritative `precheck` seam in `deliver_sitrep_request` (after readiness, before the paste, `refused:stale_target`). An ordered reload (`_reload_lock` around read+apply) backs both flows. The skill's "Requests from the sitrep TUI" lists `>d`, and the 3 goldens were regenerated.
- **Deviations from plan:** Additions made during review:
  - `ManualRequestDialog`: a `>d <slug>` over `REQUEST_MAX_CHARS` is handed over to type by hand.
  - `direction_trails_command`: the no-tmux fallback, bounded by `_prepare_trails_highlight`.
  - `rank_width`.
  - The "transient vs diagnosed" reload hint (`_reload_error`).
  - `_apply`, which commits a whole generation with the digest last.
  - The test-fixture cleanup `cleanup_fixtures()`.

  The contract test's stale-code mutant (`tests/test_sitrep_skill_contract.sh`) had to be re-anchored on the new `>d` line, so that file joined the commit.
- **Issues encountered:** These were all fixed in the same change:
  - From the two review rounds (Change Requests 1–2):
    - a reload that failed still counted as usable;
    - an over-long request line;
    - an unbounded fallback command;
    - the rank cut at 100 or more;
    - the dialog buttons going off screen in short panes;
    - a store/views mismatch after a failed apply;
    - a shared test fixture deleted by one module's teardown;
    - a Restore hint shown for a transient failure.
  - Fixture facts: the format-3 fixture has no `crashed-agents` direction (its recovery item names `sitrep`), and the model tests needed `AITASK_SITREP_NOW`.
- **Key decisions:**
  - **Spike (verify_two_line_option_render):** a single two-line `Text` option under `text-wrap: nowrap; text-overflow: ellipsis` renders exactly 2 rows, each cut with `…` and highlighted together. The single-option design was kept, without the two-option fallback.
  - **Negative controls:**
    - Removing the reload lock fails the read-order test.
    - Undocking `DirectionTrailDialog`'s buttons alone does not fail its layout test: the `1fr` area keeps them in place. The long-warning control does fail it.
    - For `ManualRequestDialog`, the pre-fix geometry fails the new layout test at 80×16. Docking alone, or the `1fr` area alone, each keeps it passing.
  - **Editing order (plan §10, readiness 1):** confirmed by the user at the planning checkpoint: "2372 landed and 2391 is in planning phase and I will hold it". t2335_5 edits the shared files first (`SKILL.md.j2`, `sitrep_tui_requests.py`, `sitrep_tui_model.py`, `aidocs/framework/sitrep.md`). t2391 writes none of them until this commit lands. The detector check ran before every later write and before the commit, and never fired.
- **Documentation review:** `website/content/docs/tuis/sitrep/_index.md`, `how-to.md`, `reference.md`, `website/content/docs/workflows/sitrep.md` and `aidocs/framework/sitrep.md` each got `level=ok`, `prose=ok`, `reader=not-run(not-beginner)` and `claims=ok`. No unresolved findings, and no page was deleted or renamed. `check_links.py --build` → SWEEP: PASSED.
- **Upstream defects identified:** None
- **Notes for sibling tasks (t2335_6, manual verification):**
  - Walk the Directions tab at 80 columns in a 40% pane.
  - A direction just saved by `>d` reads `unknown` (freshness `—`) until a refresh (`r`) computes it. A direction with members but no block reads `STALE` / `never summarised`.
  - The situation pane is hidden on the Directions tab, so each direction's situation text is on its details screen.
  - Check `z` on a direction:
    - with one trail;
    - with several trails (the picker);
    - with no trail (a toast naming `>d <slug>`);
    - with no task to highlight (the dialog: the old highlight stays, `h` in trails clears it);
    - with a `Mobile#42`-style ref (partial dialog).
  - Check `D` from a row, from the details, and on the "in no direction" line (bare `>d`).
  - A direction changed during the readiness wait gives `refused:stale_target`, then "press D again".
  - The trails banner of an untitled direction with a slug over 512 characters reads only "highlight". That is the launcher's own bound.
