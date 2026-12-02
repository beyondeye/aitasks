---
priority: medium
effort: low
depends: []
issue_type: bug
status: Implementing
labels: [tui, sitrep]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2410
followup_kind: upstream_defect
created_at: 2026-12-02 14:37
updated_at: 2026-12-02 14:45
---

## Origin

Found during testing for t2410.

## Upstream defect

`tests/test_sitrep_tui_app.py`, `TabTests.test_a_remapped_key_steps_the_tab`: the test clears the process-wide keybinding registry during cleanup. Later tests for saved switcher shortcuts then fail because the shared switcher registration is missing.

## Reproduce

Run these three tests in order and in one pytest process:

```bash
~/.aitask/venv/bin/python -m pytest -q \
  tests/test_sitrep_tui_app.py::TabTests::test_a_remapped_key_steps_the_tab \
  tests/test_sitrep_tui_requests.py::SavedShortcutTests::test_shared_switcher_on_N_moves_pick_advice_to_j \
  tests/test_sitrep_tui_requests.py::SavedShortcutTests::test_shared_switcher_on_n_moves_what_now_to_j
```

Both request tests fail in sequence on the code before t2410. The full request suite passes in a fresh pytest process. Check other sitrep tests that use the same registry reset, including the toggle-closed remap case in `tests/test_sitrep_tui_actions.py`.

## Acceptance

Preserve or restore shared registry state when the remap tests finish. The three-test sequence and the combined sitrep action, app, and request suites should pass in one pytest process.
