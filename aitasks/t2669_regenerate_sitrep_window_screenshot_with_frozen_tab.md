---
priority: low
priority_changed_at: 1798491539734-628a79af
priority_reasons: [cleanup, user_facing]
priority_explanation: "Only one website picture is behind: it lacks the Frozen tab and the header styling of 2026-12-21. The page's text is correct. The sitrep redesign (t2590) will probably change this screen again, so the picture may be best redone after it."
priority_verified_at: 2026-12-28 22:58
effort: low
depends: []
issue_type: documentation
status: Ready
labels: [sitrep, website]
anchor: 2584
followup_kind: carry_over
created_at: 2026-12-28 22:16
updated_at: 2026-12-28 22:58
---

## Context
`website/static/imgs/aitasks_sitrep_tui_main_view.svg` (scene `sitrep_window`, shown on `website/content/docs/tuis/sitrep/_index.md`) was last regenerated on 2026-12-16. The sitrep TUI has since gained the **Frozen** tab, which that page and the sitrep reference now describe, so the picture and the text disagree about the tab bar.

## Goal
Replay `website/screenshots/scenes/sitrep_window.yaml` through the `aitask-docs-screenshots` review and apply flow, and replace the SVG. Read `aidocs/framework/docs_screenshots.md` first.

- The scene lists text it expects on the screen (`All 4`, `Triage 1`, and so on). Check these against the current tab bar. If the replay fails, find the route again and save the recipe with `--replace`; do not edit it by hand.
- Update the recipe's `illustrates` text, which names the tabs, so that it includes the Directions and Frozen tabs if they are visible.
- Decide whether the scene should show a frozen agent, or only the tab with its count. The overview page needs only the tab.
- t2441 did the previous regeneration of this scene. Its archived plan has the steps used for a clean capture from a committed revision.

## Verification
- `cd website && python3 check_screenshots.py` and `python3 check_links.py --build` pass.
- The tab bar in the new SVG matches the tabs named in `tuis/sitrep/_index.md`.
