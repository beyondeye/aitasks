---
Task: t2417_fix_sitrep_shortcut_test_isolation.md
Base branch: main
Output branch: main
---

# Isolate the sitrep shortcut remap tests

The tab and toggle-closed remap tests clear the process-wide shortcut registry. Shared defaults are registered at import time, so later sitrep apps in the same pytest process can lose the shared switcher registration.

1. In `tests/test_sitrep_tui_app.py`, update `TabTests.test_a_remapped_key_steps_the_tab` to use `mock.patch.multiple` on `keybinding_registry`. Give the test a shallow copy of `_DEFAULTS` and an `_OVERRIDES_CACHE` containing the existing `next_tab` and `prev_tab` overrides. Register the patch's `stop` with `addCleanup` so both module attributes are restored even if the async test raises. Keep the key presses and assertions.
2. In `tests/test_sitrep_tui_actions.py`, apply the same patch pattern in `test_a_remapped_key_toggles_and_relabels` with its existing `toggle_closed` override.
3. Follow the task workflow's Step 9 for archival.

## Verification

- Run the three-test reproduction from t2417 in order in one pytest process. Both saved shared-switcher tests and the tab-remap test should pass.
- Run `tests/test_sitrep_tui_actions.py`, `tests/test_sitrep_tui_app.py`, and `tests/test_sitrep_tui_requests.py` together in one pytest process. This also exercises the toggle-closed remap before the saved shortcuts.

## Risk

### Code-health risk: low

None identified. The patches are scoped to two tests and use the existing `unittest.mock` cleanup pattern.

### Goal-achievement risk: low

None identified. The ordered reproduction and combined run cover both registry resets and the tests affected by the missing shared registration.
