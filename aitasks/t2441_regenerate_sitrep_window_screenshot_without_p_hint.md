---
priority: low
effort: low
depends: []
issue_type: documentation
status: Ready
labels: [sitrep, minimonitor, website]
anchor: 2418
followup_kind: carry_over
created_at: 2026-12-07 11:48
updated_at: 2026-12-07 11:48
---

## Context
t2418 removed the minimonitor's `P:parked/frozen` key hint. t2424 regenerated the two minimonitor screenshots, but `website/static/imgs/aitasks_sitrep_tui_main_view.svg` (scene `sitrep_window`, page `website/content/docs/tuis/sitrep/_index.md`) still shows `P:parked/frozen` in its full-height minimonitor pane. It was left out of t2424 because the sitrep TUI, monitor code and sitrep pages carried other sessions' uncommitted edits at the time, and the screenshot tool copies `.aitask-scripts` from the checkout it runs in.

## Goal
Replay `sitrep_window` through the `aitask-docs-screenshots` review/apply flow (read `aidocs/framework/docs_screenshots.md` first), carrying over the gates t2424 used (see `aiplans/archived/p2424_*.md`):
- Capture from a clean detached worktree at a committed revision R (`git worktree add --detach aiwork/<name> R`), run every verb through `website/screenshots.sh --staging <main>/website/screenshots/.staging/<task> --static <main>/website/static`, staging kept outside the worktree.
- Staging gate by scene id (`STAGED:` ids == expected, no `FAILED:<scene id>`). A render failure (`PNG_UNAVAILABLE:` / `FAILED:png|`) goes to the browser preview fallback, not to recipe repair.
- Before apply: the page section and the destination SVG unchanged vs R in the main checkout, destination sha256 equal to the batch manifest's recorded state. Derive any retry set from the `APPLIED:` ids, and give every batch its own preview and approval.
- A repaired recipe stays private until its scene is approved and `APPLIED:`.

## Verification
`aitasks_sitrep_tui_main_view.svg` contains no `parked/frozen`; `python3 website/check_screenshots.py` and `(cd website && python3 check_links.py --build)` pass; the image still matches the sitrep page text, alt and caption.
