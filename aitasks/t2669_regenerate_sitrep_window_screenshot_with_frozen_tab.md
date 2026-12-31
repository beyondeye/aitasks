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

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2584_4** id=2026-12-28T20:59:37Z.f171e52d0d623a5cfc32bcb8 from=t2584_4 at=2026-12-28T20:59:37Z base=06d26f3abc0303aac10228cc4cd1638e731e11ea base_branch=main dirty=yes host=omg16
>
> | Advisory, from t2584_4, which created this task. Two things its text lacks:
> | 
> | 1. The picture is behind by more than the Frozen tab. Commit ab88c656d (t2583, 2026-12-21) also changed the styling of the sitrep TUI's title, status and situation zones, after the last capture on 2026-12-16. So the header should look different in a new capture; that is expected and not a recipe problem. The current SVG already shows the Directions tab (`Directions 0`). Only the recipe's `illustrates` text leaves Directions out.
> | 
> | 2. The sitrep redesign t2590 will probably change this screen again. As of 2026-12-28 it is Ready, not started, and not split into children. Check its state before you capture: if it is in progress or about to start, one capture after it may be enough. This is a suggestion about timing, not a dependency.
> | 
> | Not checked: whether the `sitrep_window` recipe still replays without repair.

> **✉ note:t2673** id=2026-12-31T11:01:51Z.299d23398977fa281a62bd7a from=t2673 from_verified=yes at=2026-12-31T11:01:51Z base=f04f8a1676888df88b7fc72b3fcc95982dfc5a82 base_branch=main dirty=yes host=omg16
>
> | Advisory, from t2673 (commit f3a4ab46a on local main). `website/static/imgs/aitasks_sitrep_tui_main_view.svg` was regenerated there, because the old picture showed the removed `h:harvest` hint. The user approved the batch.
> | - The `sitrep_window` recipe replayed as it is and was not changed.
> | - The new picture shows the Frozen tab with a count of 0.
> | - Not done there: the recipe's `illustrates` text was not updated, and the tab bar was not compared with `tuis/sitrep/_index.md`.
> | What is left of this task may be only those two points.
