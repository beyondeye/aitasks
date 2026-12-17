---
Task: t2524_4_minimonitor_plain_words_key.md
Parent Task: aitasks/t2524_cached_plain_words_task_description.md
Sibling Tasks: aitasks/t2524/t2524_1_*.md, aitasks/t2524/t2524_2_*.md, aitasks/t2524/t2524_3_*.md
Archived Sibling Plans: aiplans/archived/p2524/p2524_*_*.md
Base branch: main
Output branch: main
---

# Plan — t2524_4: minimonitor key `w` ("words")

## Context

Fourth child of t2524 (parent plan:
`aiplans/p2524_cached_plain_words_task_description.md`). t2524_1 provides
`read_entry(root, task_id)` in `.aitask-scripts/lib/plain_words_store.py`
(never raises; `root` explicit). Read `aidocs/framework/plain_words_store.md`
and `aidocs/framework/tui_conventions.md` first.

### Library API for the TUIs

`read_entry(root, task_id) -> Entry(state, reasons, text, generated_at, producer, plan_source)`.

- It never raises: an exception becomes `unknown` with `read_error`.
- `root` is always explicit. Bare ids collide across projects, and this is what
  lets the minimonitor read via `_root_for_snap`.

### Rendering rule

- The text is agent-written. Every surface renders it as plain text, with
  `Static(Content(text))` or `markup=False`. Never as Rich markup or Markdown.
- The stale mark names the reasons in plain words and says how to refresh:
  "open a shadow on the agent working this task (`e`) and type `>tr`".

## Implementation


- `w` is free in both monitor and minimonitor.
- `action_show_plain_words` follows `action_open_scratchpad`:
  1. get the snapshot;
  2. resolve the task id and validate it;
  3. resolve the root with `_root_for_snap(snap)`;
  4. call `read_entry` in a worker.
- The view is a `GuardedModalScreen` sized for 40 columns, modelled on
  `HarvestResultDialog`.
- With no entry, it notifies with `markup=False`: "no saved description — open
  a shadow (`e`) and type `>t`".
- **Key band:** add a `HintSeg` on band line 7 (`c:concerns p:pick w:words`)
  within the 10-row and 38-cell budgets, plus a `KEY_HELP` entry.
- Update the minimonitor reference and how-to docs.
- Offer a manual-verification sibling for the live surfaces at the child
  checkpoint.

Details found during parent planning (re-check; they drift):
- BINDINGS in `monitor/minimonitor_app.py` (~:1704-1763). Free in both apps
  at planning time: `a b g l u v w y`. Re-check `w` against monitor too,
  since the shortcut registry is shared.
- Model actions: `action_open_scratchpad` (~:5676), `action_launch_shadow`
  (~:5597). Task id: `self._task_cache.get_task_id_for_pane(snap.pane)`.
  Root: `self._root_for_snap(snap)`.
- Modal template: `HarvestResultDialog` (`monitor/sitrep_close.py` ~:357),
  a `GuardedModalScreen` rendering with `Content(text)`.
- Key tables: `monitor/minimonitor_keys.py` — `FULL_HINT_LINES` (line 7 is
  `c:concerns p:pick`), `KEY_HELP`; budgets 10 rows at width 40, lines ≤38
  cells.
- Reuse the state/reason wording helper that t2524_3 put in the store library,
  so all three surfaces say the same thing.

## Verification

- the board and trails tests;
- `tests/test_minimonitor_key_hints_modes.py`;
- the row-budget tests;
- `check_links.py --build` after the docs edits.
- **End to end** (the last child's checkpoint, or the manual-verification
  sibling):
  - one `>t`, then board, trails and minimonitor show the text;
  - editing the task body shows "out of date" on all three;
  - a draft appearing and being observed shows "out of date" on all three;
  - archiving removes the store entry.

- New tests listed in the task description (modal with text and stale mark
  from a fixture store under an explicit root; literal bracket; no entry →
  notify; root from `_root_for_snap`).
- At this child's checkpoint, offer the manual-verification sibling for the
  end-to-end checks above if the user did not add one at the parent split.

## Risk

### Code-health risk: low
- **Minimonitor key band.** Adding the key spends row and cell budgets that
  tests pin, and a band edit can break the 40-column layout.
  - severity: low
  - → mitigation: none (the existing budget tests already pin it)

### Goal-achievement risk: low
- **Wrong project's entry.** Bare ids collide across projects; reading with
  the minimonitor's own root would show another project's text.
  - severity: low
  - → mitigation: none (the root-from-`_root_for_snap` test is part of this
    child)
