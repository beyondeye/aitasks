---
priority: medium
effort: low
depends: []
issue_type: documentation
status: Folded
labels: [documentation, web_site, doc_quality]
folded_into: 2258_16
anchor: 2258
created_at: 2026-12-07 12:55
updated_at: 2026-12-07 17:19
---

## Context

Deferred from t2258_16 (TUIs audit: codebrowser + trails). One line on
`website/content/docs/tuis/board/reference.md` was in that task's plan (unit
U-L) but could not be edited: the file had uncommitted edits from another
session at claim time and still had them at the ledger close-out.

## Change

In the `#### By-Trail` section (around line 308 at t2258_16's commit), the
sentence

> It uses these same trail keys; `m`, `M` and `S` exist only on the board.

is incomplete. The board's By-Trail view also has `#`, `b`, `n`, `c` and the
search box, and `ait trails` has none of them (code: `aitask_board.py`
By-Trail bindings around 2315-2327 and 2506-2510; `trails_app.py` binds none).
Name them too, and link
`{{< relref "/docs/tuis/trails/reference" >}}#not-available-here`, which lists
every board-only key with its reason.

## Second change (same page, By-Trail cost table)

The `s` row says the last scan is kept in `.aitask-cache/`, "so only changed
task files are parsed again and, in most checkouts, only changed trails" are
fetched. The saving holds only for usable cache entries: a missing or invalid
entry, an entry for a file or trail the scan could not read cleanly, or a
cache turned off with `AIT_TRAIL_CACHE=0` means the work is done again, and
failures are never cached (`lib/trail_discovery_cache.py` module docstring;
the default directory is `.aitask-cache/trail_discovery/`, moved by
`AIT_TRAIL_CACHE_DIR`). Qualify the row the way
`website/content/docs/tuis/trails/reference.md#what-each-refresh-reads` does
after t2258_16.

## Before editing

- Confirm the file is clean against HEAD (`git status --short` on it). If it
  is still dirty, do not edit it; find which task owns the uncommitted edits
  and hand this change to that task with `./ait note`.
- Re-check the key list in code (the board may have changed).
- Run `python3 check_links.py --build` in `website/` and
  `python3 -m pytest tests/test_board_reference_doc_literals.py`.
