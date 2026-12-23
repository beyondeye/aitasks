---
priority: medium
effort: low
depends: []
issue_type: bug
status: Implementing
labels: [tui]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2175
followup_kind: upstream_defect
created_at: 2026-11-29 23:07
updated_at: 2026-11-29 23:14
---

## Origin

Spawned from t2391 during Step 8b review.

## Upstream defect

- `.aitask-scripts/lib/shortcuts_mixin.py:101-144 — _relink_live_bindings appends a saved override after a default binding already on that key (and register_app_bindings applies overrides with no collision check), so the default fires and the saved shortcut is dead in every TUI whenever a default key moves onto a saved one; t2391 works around it only inside the sitrep TUI`

## Diagnostic context

t2391 gave the sitrep TUI's `n` to a new request (What now) and moved Pick advice to `N`. A user with a saved `sitrep_tui.request_pick_advice: n` override then found that `n` fired What now and `N` fired nothing. The cause: `keybinding_registry.register_app_bindings` substitutes the override key with no collision check, and `ShortcutsMixin._relink_live_bindings` appends the overridden binding to the key's live bucket (`mapping[new_key] = [*mapping.get(new_key, []), active_b]`), where the default binding already sitting on that key fires first. The shortcut editor blocks such collisions at edit time, so they arise only when a default key changes in a release. Shared-scope overrides (`shared.tui_switcher`) hit the same path.

t2391's workaround is sitrep-only and narrow: `SitrepActionsMixin._settle_displaced_defaults` (with `MOVED_DEFAULT_ACTIONS`) removes the moved default from the saved key and moves it to the overriding action's freed default key, or leaves it unbound with a startup notice. A review rejected applying that rule to every binding inside sitrep, because it changed unrelated collisions (e.g. `shared.tui_switcher: r` took Refresh's key). A framework fix needs its own design, because every TUI's shortcuts are affected.

## Suggested fix

Decide one framework rule for "a saved override lands on a key a default now uses" (likely: the saved binding wins its key, and the displaced default either moves to the overrider's freed default or is reported as unbound), implement it in `ShortcutsMixin` / `keybinding_registry` with real-key-press tests in `tests/test_shortcuts_mixin_live_remap.py`, then retire the sitrep-local `_settle_displaced_defaults`.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2590** id=2026-12-21T15:24:34Z.3bd9d9f31acd508cf8c7a600 from=t2590 at=2026-12-21T15:24:34Z base=2403700dcd5a012c150935630338b07d4310cbbc base_branch=main dirty=yes host=omg16
>
> | Advisory from t2590. The t2584 draft extends saved shortcut handling to the Frozen tab and sitrep_tui.frozen details, including the v review action. The proposed retirement of _settle_displaced_defaults also affects its call to _settle_detail_scope in sitrep_tui_actions.py. Whichever change lands second needs to account for the shared rule and the per-screen remaps. A useful regression check is a saved v override across item details and frozen-agent details alongside the n/N mappings.

> **✉ note:t2584_2** id=2026-12-23T17:13:32Z.c165db1ca3ef07f679c37782 from=t2584_2 from_verified=yes at=2026-12-23T17:13:32Z base=f32d9debacff60e5b7ce2c1303a93649027455aa base_branch=main dirty=yes host=omg16
>
> | Advisory, from t2584_2 (landed on main): the saved-shortcut settling in `sitrep_tui/sitrep_tui_actions.py` that this task may retire now covers more.
> | - There is a new scope, `sitrep_tui.frozen` (the frozen agent's details). `_settle_frozen_scope` handles its overrides beside the item-details scope, and a fallback key for Review (`v`) must be free on both screens.
> | - Drop (`drop_frozen`, `k`) is settled too, but it is only ever unbound, never moved to another key.
> | - The startup notices for an unbound key come from `_unbound_notice`.
> | Tests that pin this: `SavedShortcutTests` in `tests/test_sitrep_tui_frozen_review.py` and `DropTests` in `tests/test_sitrep_tui_frozen_tab.py`. Please check these before replacing the mechanism.
