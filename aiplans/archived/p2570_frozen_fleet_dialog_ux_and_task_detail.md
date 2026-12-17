---
Task: t2570_frozen_fleet_dialog_ux_and_task_detail.md
Created by: aitask-wrap (retroactive documentation)
---

## Summary

The minimonitor `F` frozen agents dialog (`FrozenFleetModal`) was hard to read:
every piece of information had the same plain style, the per-record status
line mixed state, an unlabelled short record id ("the hash"), the freeze time
and the window name, and the task title shared a line with the task id inside
a 40-column pane. There was no way to see a row's full information.

The change restyles the dialog, gives the title its own line, labels the id,
and adds an `Enter` detail view (with the task's full description) that
returns focus to the row it was opened from. Several review rounds then
hardened the task reader behind the titles and description, and the shared
archive reader it relies on.

## Files Modified

- `.aitask-scripts/monitor/frozen_fleet_dialog.py`
  - Styling: `KIND_STYLE` (one colour per census kind, shared by counts,
    status line and detail), `root_counts_text` (bold coloured non-zero
    counts, dim zeros), a header badge with `repo_count_text` (`≥N repos`
    when an unprintable root's records are counted), a `$boost` band behind
    repository rows (own `DEFAULT_CSS`: a base class's CSS is scoped to it).
  - Rows: `_FleetRow.LINES`; `_FleetRecordRow` is three lines — `t<id>  #<short id>`
    (a taskless record leads with `#<short id>` then the window), the title
    in italics, then `state · MM-DD HH:MMZ · window`. Error rows use the short
    id. Every row is focusable; `selectable` alone governs Space marking.
  - Detail: `FrozenDetailModal` (Enter / q / Esc close; one-line clipped
    heading; fields in a scroll), `record_detail` / `root_detail` /
    `error_detail` / `not_selectable_reason`, `Recorded window` and
    `Viewer pane` labels, a "Task description" Markdown section loaded off the
    UI thread, re-titled from the same read (`record_heading`, `title_text`).
    `FrozenFleetModal.show_detail` pushes it and restores focus on dismiss.
  - Task reader: `TaskBody(state, text, title)`, `load_task_bodies` (batch) /
    `load_task_body`, `task_title`, `_body_of` — task files only (never plans),
    active → loose archived → bundle, strict UTF-8 then CRLF/CR normalization,
    a failure at a location blocks every later copy, a guard so an unexpected
    bundle failure costs only bundled tasks. `resolve_titles` uses it, one
    batch per repository.
  - Help line lists `Enter details` (double-space separators so it fits 80
    columns).
- `.aitask-scripts/lib/archive_iter.py`
  - `raw=True` on `find_archived_markdown_by_id` / `find_bundled_markdown_by_id`:
    the matched file's byte-exact bytes (decoders `_decode_replace` /
    `_keep_bytes`, threaded through `_iter_single_archive` and a private
    `_iter_legacy`). The default path still reads loose files in text mode
    (newline normalization) with `errors="replace"`.
  - `BundledLookup` + `find_bundled_markdown_by_ids`: per-id answers equal to
    the single lookup, each bundle read once (closed on early stop), failures
    charged only to the ids still unfound in that bundle.
  - `_iter_single_archive` catches `zlib.error` (raw on Python 3.11 / PyPy;
    wrapped only by newer `tarfile` during the header scan) and, for `.tar.gz`
    with an errors list after a complete read, drains the gzip stream so its
    CRC check reports damage `tarfile` would otherwise read as a shorter
    archive.
- `.aitask-scripts/monitor/minimonitor_keys.py` — the `F` help entry mentions
  Enter.
- `tests/test_frozen_fleet_dialog.py` — layout expectations updated (2/3-line
  rows, header text, all rows focusable vs markable); new `FleetDetailTests`,
  `RootDetailActionsTests`, `TaskBodyLoaderTests` (real files, real `zstd`
  bundles, deterministic damaged `.tar.gz` fixtures with stored deflate
  blocks), and a taskless identity case at 40×20.

## Probable User Intent

Make the frozen agents dialog readable at the minimonitor's 40-column width
and let the user inspect any frozen agent — including its task's full
description — without losing their place in the list; then make the
information it shows trustworthy (no blank titles, no "no description" for an
unreadable task, no stale archived copy, no silently truncated bundle).

## Final Implementation Notes

- **Actual work done:** as listed above; 107 tests in
  `tests/test_frozen_fleet_dialog.py` pass on CPython 3.14 and PyPy 3.11, as do
  every suite using `archive_iter` (characterization, consolidated, local dep
  parity, relations consume, trail discovery cache, trail task states, trail
  links, sitrep refresh, board archived relation lookup) and the minimonitor
  fleet / key-hint / frozen-filter suites.
- **Deviations from plan:** N/A (retroactive wrap — no prior plan existed)
- **Issues encountered:** N/A (changes were already made before wrapping).
  Notable findings during the review rounds: Textual scopes a base widget's
  `DEFAULT_CSS`, so subclass rules must live on the subclass; `TaskInfoCache`
  reads plans with only `OSError` caught, so a non-UTF-8 plan raises out of
  it (left unchanged — the dialog no longer uses it); `tarfile` reads the
  first garbage header after the start as end-of-archive, so most damaged
  `.tar.gz` bundles read short with no error.
- **Key decisions:** titles are loaded in one batch per repository before the
  list opens (bundle-level sharing) rather than after it, so the list appears
  complete and the caller is unchanged; strict decoding is applied only to the
  matched archive member (`raw=True`), never to a whole bundle, so a badly
  encoded neighbour cannot fail a lookup; every fix was checked with negative
  controls (each test fails against the pre-fix behaviour).
