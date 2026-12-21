---
Task: t2583_sitrep_tui_distinct_header_sections.md
Base branch: main
Output branch: main
---

# t2583 — Sitrep TUI: distinct title / status / situation zones

## Context

On the sitrep TUI's main screen, the title (`Sitrep · <root>`), the status line
(counts · `read` · agent · `refreshed`) and the situation pane all look alike.
Title and status are one two-line `Static` (`#st-header`) on one `$boost`
background. The situation pane (`#st-situation`) has no frame, and each
direction starts with a literal `#### <slug>` line. The goal is that each zone
is easy to tell apart at a glance, with the same vertical budget and the same
behaviour as now.

Work on the current branch (`main`), profile `fast`. No worktree.

## Implementation

### Pre-phase (risk mitigations)

1. [border_title_probe] Before editing any repository file, write a throwaway
   probe in the scratchpad (not the repo). It is a minimal Textual `App` with a
   `VerticalScroll` styled `height: auto; max-height: 6; border-top: solid
   $accent 50%; border-title-align: left` that holds a 10-line `Static`, and
   sets `border_title = "Situation · 2 directions"`. Run it under
   `App.run_test(size=(60, 12))` on `~/.aitask/venv/bin/python` (Textual 8.2.7).
   Check that the rendered top row contains `Situation · 2 directions` and that
   the widget's outer height is 6. If either check fails, use step 3's one-row
   `Static` fallback instead of the border title, and record that in the plan
   notes.

### 1. `.aitask-scripts/sitrep_tui/sitrep_tui_app.py` — widgets and CSS

- `compose()`: replace `Static("", id="st-header")` with two widgets:
  `Static("", id="st-title")` and `Static("", id="st-status")`. Order and
  everything else stay as they are (progress, banner, situation, tabs, columns,
  list, footer).
- `SitrepApp.CSS`: replace the `#st-header` rule with:
  ```css
  #st-title  { height: 1; padding: 0 1; background: $accent 30%; text-style: bold;
               text-wrap: nowrap; text-overflow: ellipsis; }
  #st-status { height: 1; padding: 0 1; background: $boost; color: $text-muted;
               text-wrap: nowrap; text-overflow: ellipsis; }
  #st-situation { height: auto; max-height: 6; padding: 0 1;
                  border-top: solid $accent 50%; border-title-color: $accent;
                  border-title-style: bold; border-title-align: left; }
  ```
  `max-height: 6` already includes the border, because Textual sizes widgets
  border-box. The top rule costs one row, so the pane shows up to 5 text rows
  and scrolls past that. The banner and `.hidden` rules stay unchanged. All
  colours are theme variables.

### 2. `_render_header()` → two updates, actionable states first

The problem (from the review): a realistic unhealthy status line runs to about
129 characters. For example: `4 items · 2 open in Now · 1 done, 0 dismissed
hidden · read 10:46:20 · agent: not running — press A · refreshed 10:47 with
errors`. A one-row status at 100 columns cuts exactly the agent recovery hint
and the refresh failure. Fix it by ordering, while keeping the one-row budget:

- Add a small builder `_status_parts() -> tuple[list[str], list[str]]`,
  returning `(alerts, rest)`:
  - `alerts`, in this order:
    1. `self.agent_header()` when `self.agent_state != "running"`. **Key
       first:** `agent_header()` (`sitrep_tui_actions.py`, whose only caller
       is this status row) changes its absent text from `agent: not running —
       press A` to `press A: agent not running`. That is 26 cells, so on a
       30-column pane (28 usable cells) the key and the whole phrase come before
       the ellipsis, and with a longer rebound key (e.g. `ctrl+a`) the key is
       still the first thing on the row. `agent: unknown` (no key) is unchanged;
    2. `refreshed HH:MM with errors` when `_last_refresh` is set and not ok.
  - `rest`: `<state>` (with `_visibility_note()`) · `read HH:MM:SS` ·
    `agent: running` (only when running) · `refreshed HH:MM ok` (only when ok).
- `#st-status` text = `" · ".join(alerts + rest)`: the alerts lead, so they are
  the last thing the ellipsis reaches. The healthy layout reads as before
  (state first). The **full text** stays the Static's content, because the cut
  is render-only CSS. Build it **once** as a plain `Content`
  (`status = _text(" · ".join(alerts + rest))`), and pass that **same
  object** to `#st-status.update(status)` and to `#st-status.tooltip =
  status`, so hovering shows what was cut. A `str` tooltip would be parsed as
  Textual markup, and the status carries repository-derived label names
  (`filtered by: <labels>`), so the tooltip must be the `Content`, never a
  string.
- `#st-status.set_class(bool(alerts), "alert")`, with CSS
  `#st-status.alert { color: $text-warning; text-style: bold; }`. This is a
  theme variable, so an unhealthy row also differs visibly from a healthy dim
  one.
- Write `_text(f"Sitrep · {self.root}")` to `#st-title`. Both writes go through
  `self._main().query_one(...)`, the existing pattern (see the `query_one`
  gotcha in `aidocs/framework/tui_conventions.md`), and stay plain `Content`,
  never markup. Apart from the key-first absent text above, `agent_header()`
  is unchanged, and both `_render_header()` call sites (including the agent-poll one in `sitrep_tui_actions.py`) keep
  calling the same method.

### 3. `_render_situation()` → real headings + pane title

- Build a `Content`, not a joined string. For each direction that has situation
  text, add a heading line `Content.assemble((slug, "bold underline"))` (the
  same style as the existing `_section()` helper), followed by
  `Content(line)` for each line of text. Join them with
  `Content("\n").join(parts)`. Store text stays plain `Content`, never markup
  (t2017 rule).
- Set `pane.border_title = f"Situation · {n} direction{'s' if n != 1 else ''}"`,
  where `n` is the number of directions that have text (the ones shown). It
  holds only a count, no store text.
- The visibility logic stays as it is (`lines and self._show_situation`, hidden
  on the Directions tab). `s` and the Directions-tab hide keep working.
- Fallback if the border title does not render with `border-top` alone on
  Textual 8.2.7: put a one-row `Static` (`#st-situation-title`) as the first
  child of the pane, styled bold `$accent` on `$panel`, with the same text, and
  drop the border. The budget does not change (1 row).

### 4. Tests

- `tests/test_sitrep_tui_app.py`:
  - The header helper (≈l.1886) and the other `#st-header` reads (l.1022,
    1364, 2528) read `#st-status` (the counts and state live there).
  - The `#st-situation-text` assertions (l.1025, 1053) change from
    `"#### sitrep\nHarvest is next."` to `"sitrep\nHarvest is next."`, plus a
    check that the literal `####` is gone. Add a check that the slug span is
    bold, and that `pane.border_title` names the direction count.
  - New test: `#st-title` and `#st-status` are distinct widgets. The title holds
    `Sitrep · <root>` and no counts, the status holds the counts and no
    `Sitrep ·`, and each is exactly 1 row high, also at a narrow width (30
    cols), where the text is cut with an ellipsis.
  - `test_a_short_pane_with_a_wrapped_header_keeps_every_tab` (≈l.2072) relied
    on a wrapping header to overflow the screen and force a scrollbar. Keep the
    test's intent, a strip narrower than the screen because a scrollbar takes
    cells. Force the overflow another way: a smaller height, measured so the
    stack still overflows. Rename it and update its docstring. Replace the
    "header wrapped" assertion with a check that the screen really scrolls
    (`max_scroll_y > 0` or the scrollbar is shown). If no layout overflows any
    more because every row is fixed, say so and keep only the parts that still
    apply. Do not keep a test that passes vacuously.
  - New test, actionable states survive the cut: at 100×16, with
    `agent_state = "absent"`, `_last_refresh = ("10:47", False)` and the
    closed groups hidden, `_render_header()` gives an `#st-status` that is 1
    row high, carries the `alert` class, and whose **rendered** row (read it
    from the widget's render or the pilot's screen, not `.content`) contains
    `press A` and `with errors`. Its `.content` still holds every part
    (`open in Now`, `read`). A healthy control (`running`, ok refresh) gives no
    `alert` class and a row that starts with the item count. Run the same
    unhealthy case again at **30×16**: the rendered row must contain `press A:`
    (the recovery key survives the cut).
  - New test, literal tooltip: apply a label filter whose label contains markup
    (e.g. `[bold]x[/]`, through the existing label-filter fixture path), then
    assert that `#st-status.tooltip` is a `Content` (the same object as the
    widget's content) whose `.plain` contains the literal `[bold]x[/]`.
  - `tests/test_sitrep_tui_actions.py` l.1092: the assertion becomes
    `"press A: agent not running"`.
  - New test, situation overflow in the real app: extend the fixture with a
    direction whose situation text is about 12 lines (written through the
    existing `writer(...)` helper, as the format-4 test does). At 100×16, assert
    that `#st-situation` has an outer height of exactly 6, that
    `border_title == "Situation · N directions"` with N matching the fixture,
    that the title text appears in the pane's rendered top row, and that the
    pane scrolls (`max_scroll_y > 0`; `scroll_end()` brings the last line into
    view). Check that the list still gets rows (`#st-list` height ≥ 1).
  - The Directions-tab hide test (l.2603) is unchanged.
- `tests/test_sitrep_tui_actions.py`: the `#st-header` reads (l.540, 1086,
  1568, 2068) read `#st-status`. The focus test on `#st-situation` (l.1623) is
  unchanged.
- Run `grep -rn 'st-header' .aitask-scripts tests website` → no hits left.

### 5. Docs (`website/content/docs/tuis/sitrep/`)

- `reference.md` "### Header": "The first line is…" becomes the **title row**
  `Sitrep · <repository root>`, and the **status row** below it is
  `<state> · read …`. Each row is one line, cut with `…` when the pane is
  narrow. Document the ordering: when the agent is not running or unknown, or
  the last run had errors, those parts come **first** and the row turns warning
  colour, so they stay visible on a narrow pane. Hovering the row shows the
  full text.
- Recovery wording: `how-to.md` l.119–120 ("The header reads `agent: not
  running — press A`" / "`agent: unknown`") becomes "The status row starts
  with `press A: agent not running`" / "… starts with `agent: unknown`".
  `reference.md` l.629 ("the header reads `agent: unknown`") and the
  `<agent>` value list in "### Header" (`agent: not running — press A` →
  `press A: agent not running`) change to match.
  `how-to.md` l.43 ("The header shows when the last run ended and whether it
  had errors") says that a run with errors is shown first on the status row. Add a sentence about the **Situation** panel: a frame titled
  `Situation · N directions`, each direction's name in bold above its text, up
  to 5 lines, then it scrolls.
- `how-to.md` l.22: "The header line shows…" → "The status row under the title
  shows…". "the **situation** text" → "the **Situation** panel, framed and
  titled with its number of directions, gives…".
- Use current-state prose only (`aidocs/framework/documentation_conventions.md`).
- Screenshots: no `<!-- screenshot: -->` marker covers the main view. The
  `_index.md` image is a bare `static-img` from the `sitrep_window` scene. The
  recipe's waits (`search results`, `refreshed`, …) still match the new layout.
  The image will look outdated, so I will ask at review whether to regenerate
  it through `aitask-docs-screenshots`. It is not part of this commit by
  default.
- Run `cd website && python3 check_links.py --build` and
  `python3 check_screenshots.py`.

### Post-phase (risk mitigations)

1. [short_pane_overflow_control] After rewriting the short-pane tab-strip test
   (step 4), run a negative control once. Temporarily set its `run_test` size
   to one that does not overflow (for example `(30, 40)`), run only that test,
   and confirm that its new scroll/overflow assertion **fails**. Then restore
   the real size and confirm that it passes. Do this edit-and-restore in the
   test file only, never by `git restore`/stash, and check that `git diff`
   shows no trace of the control size afterwards. Record both outcomes in the
   plan's Final Implementation Notes.

## Verification

1. Run the two affected modules:
   `~/.aitask/venv/bin/python -m pytest tests/test_sitrep_tui_app.py tests/test_sitrep_tui_actions.py -q`,
   plus `tests/test_sitrep_tui_*.py` for the other sitrep TUI modules.
2. A visual check of the real TUI in an isolated tmux session (not the user's
   main one) at 100×16 and 30×16: the title row is accent-tinted and bold, the
   status row is dim, the situation pane has a titled rule and bold slugs, `s`
   toggles it, and it is hidden on the Directions tab. Capture the pane to show
   it at review.
3. The website checks from step 5.

## Step 9 reference

After review, commit with `style: Distinguish sitrep TUI title, status and
situation zones (t2583)`, then run Step 9 (post-implementation: archival on the
current branch).

## Risk

### Code-health risk: low
- The short-pane tab-strip test loses its overflow trigger once the header
  cannot wrap. Rewriting it badly could leave it passing vacuously. · severity: low (residual — addressed by inline post-phase short_pane_overflow_control) · → mitigation: inline post-phase short_pane_overflow_control

- (Plan review) A fixed one-row status cut the agent recovery hint and the
  refresh failure at 100 columns. Fixed in the design: the actionable parts
  come first, the full text stays in the content and the tooltip, and a new
  rendered-row test covers it. · severity: low (residual) · → mitigation: none (addressed by step 2 + its test)

### Goal-achievement risk: low
- `border-top` alone with a `border_title` may not draw the title, or may draw
  it poorly, on Textual 8.2.7. · severity: low (residual — addressed by inline pre-phase border_title_probe) · → mitigation: inline pre-phase border_title_probe

### Planned mitigations
- timing: pre-phase | name: border_title_probe | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: goal-achievement — border title rendering with border-top only | desc: headless probe of border-top + border_title on Textual 8.2.7 before choosing the pane-title mechanism
- timing: post-phase | name: short_pane_overflow_control | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: code-health — rewritten short-pane test passing vacuously | desc: negative control showing the rewritten overflow assertion fails at a non-overflowing size
