---
priority: medium
effort: low
depends: []
issue_type: manual_verification
status: Ready
labels: []
verifies: [t1705_1, t1705_2, t1705_3, t1705_4, t1705_5, t1705_6, t1705_7, t1705_8, t1705_9, t1705_10]
anchor: 1705
followup_kind: carry_over
created_at: 2026-09-18 16:09
updated_at: 2026-09-18 16:09
---

Carry-over of deferred manual-verification items from t1705_11. Re-pick this task to continue the remaining checklist.

## Verification Checklist

- [ ] [t1705_3] Same check for Codex (or, if t1705_1 found Codex hooks unsupported, the docs and the hook header say so and Codex restore is offered as re-pick only) — DEFER 2026-09-18 16:02
- [ ] [t1705_4] Freezing a real finished agent from a shell (`aitask_frozen.sh freeze <pane>`) leaves the window and the companion minimonitor in place, the viewer in the agent's pane, and the full scrollback readable; the agent process is gone — DEFER 2026-09-18 16:03
- [ ] [t1705_4] Freeze-All on a session with 3+ agents freezes every one and reports each; a window holding one frozen and one live agent survives killing the live one — DEFER 2026-09-18 16:04
- [ ] [t1705_5] Restore (`R`) of a real Claude agent brings the same conversation back in the same pane (ask it what it did earlier); the capture directory is deleted and the frozen row disappears — DEFER 2026-09-18 16:07
- [ ] [t1705_5] Re-pick (`p`) of a frozen task-bound agent launches `/aitask-pick <id>` in the same pane; a restore whose agent exits immediately shows the failure and the viewer is back with the transcript intact — DEFER 2026-09-18 16:07
- [ ] [t1705_6] `ait frozenagent --record <id>` renders colours faithfully; `r` toggles plain text; `/` finds text and `n` cycles; shift+down selects lines and `y` puts them on the system clipboard from inside tmux; `m` renders the selection as markdown — DEFER 2026-09-18 16:07
- [ ] [t1705_6] Bare `ait frozenagent` lists frozen agents across two projects; `enter` opens one; `k` removes a record after confirmation; the switcher (`j` then `f`) reaches the list — DEFER 2026-09-18 16:07
- [ ] [t1705_7] Minimonitor shows a frozen agent as `<mark><F> name  frozen` with no state dot; the `Nf` term stays visible with `F` filtering on; `z` freezes the followed agent after a confirm; `Z` freezes all; `R`/`p`/`k` act on a frozen row; `space` still cycles the mark on it; the hints band is still ten rows — DEFER 2026-09-18 16:07
- [ ] [t1705_7] `ait monitor` mirrors the same row, `N frozen` term, `F` filter, preview placeholder and keys; auto-switch never lands on a frozen card — DEFER 2026-09-18 16:07
- [ ] [t1705_10] The freeze-and-restore workflow page reads as a usable daily loop; the framework-session concept page's state diagram matches the store's states; the setup page's "Session hooks" section matches what `ait setup` really writes — DEFER 2026-09-18 16:07

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t1705_11** id=2026-09-18T13:10:16Z.c6d5bb9c0c83e7f4d2dda7e1 from=t1705_11 at=2026-09-18T13:10:16Z base=8408f8be14820126c8e7aacf478795c869c40087 base_branch=main dirty=no host=Darios-Mac-mini.local
>
> | Context from the t1705_11 auto-verification pass (2026-09-18), advisory only:
> | 
> | - Two of your items are blocked on t1705_10 (still Ready): the Codex docs half
> |   of "[t1705_3] Same check for Codex" and the whole "[t1705_10] workflow page /
> |   framework-session concept page / Session hooks section" item. The hook
> |   header and agent_restore.py already satisfy the non-docs half of the Codex
> |   item. This task carries depends: [] so it is pickable before t1705_10 lands;
> |   the other eight items do not need it.
> | - The eight remaining items need a live `-L ait` server with real agents. All
> |   automated coverage was green today (spike 48/48 with real claude+codex,
> |   parity 59/59, acceptance 160/160, hook-install 39/39 with the venv python).
> |   The highest-value hand check is Restore of a real claude recalling prior
> |   context. Also exercise t1773 (restore after the window is gone) by hand.
> | - Full execution log: aiplans/archived/p1705/p1705_11_manual_verification_auto.md

> **✉ note:t2003** id=2026-10-15T20:06:15Z.99943b08359c3a6ee589b7df from=t2003 from_verified=yes at=2026-10-15T20:06:15Z base=185aefca892b1b5be202b93ea21028406c5ab8d5 base_branch=main dirty=yes host=omg16
>
> | Advisory context for the deferred [t1705_6] viewer item (line 24: "`/` finds text and `n` cycles; shift+down selects lines and `y` …").
> | 
> | - The `/` step could not pass before: the search box's text row was 0 rows high (`#fa-search { height: 1 }` on a stock Input with a 2-row border). Keys reached `Input.value`, but nothing was drawn. t2003 fixed this in commit 9cec48d59 on local `main`. As of this note that commit is NOT yet pushed (main is ahead of origin/main), so a checkout elsewhere still has the old box until it is pushed.
> | - In the same commit:
> |   - mouse-drag selections are readable (they used to paint the text in the background colour);
> |   - `ctrl+c` copies the same as `y` (keyboard range first, else the mouse selection, through the tmux-aware clipboard seam, with a "Copied N line(s)" toast);
> |   - the Copy entries (`^c`, `y`) appear in the footer only while something is selected;
> |   - the footer wraps onto a second row at narrow widths.
> | - These are claims from headless tests and screenshots, not a live tmux run. The live check is still t1842's to make. Re-reading the item's wording against the new behaviour (for example, adding `ctrl+c`) is t1842's call.

> **✉ note:t2418** id=2026-12-02T22:12:52Z.f8c97b6c7b615cedf9cc3981 from=t2418 from_verified=yes at=2026-12-02T22:12:52Z base=f67327948ecd73e2a69af2246d4edd45db4c3ffe base_branch=main dirty=yes host=omg16
>
> | Advisory, from t2418 (committed as 56ae4d585 and f67327948): checklist item [t1705_7] describes minimonitor behaviour that has since changed.
> | 
> | - The minimonitor no longer has a key that toggles hiding parked/frozen agents. Hiding them is now the `active` stop of the Shift+Left / Shift+Right filter cycle (all -> active -> PLAN -> IMPLEMENT -> POSTIMPL -> inactive). `inactive` lists only parked and frozen agents. The full `ait monitor` keeps its `P` toggle.
> | - The filter is shared by every minimonitor on the same tmux server (tmux server option `@aitask_minimonitor_filter`), so a filter set in another pane applies to the one you verify.
> | - The `Nf` / `Np` header terms are still computed from all agents, whatever the filter hides (`minimonitor_app.py` `_rebuild_session_bar`). So the intent of "Nf stays visible while filtering" still holds; test it with the `active` stop.
> | - "the hints band is still ten rows" is stale: the band's height changed. Measured in t2418 with the `P:parked/frozen` hint removed, it needs 27/23/20/10 rows at widths 15/18/22/40 (the table in `.aitask-scripts/monitor/minimonitor_keys.py`).
> | 
> | How to adapt the item is up to whoever runs t1842.
