---
priority: medium
effort: low
depends: []
issue_type: bug
status: Ready
labels: [sitrep, testing]
gates: [risk_evaluated]
anchor: 2524
followup_kind: upstream_defect
created_at: 2026-12-23 08:43
updated_at: 2026-12-23 08:43
---

## Origin

Spawned from t2524_4 during Step 8b review. t2524_4 did not touch the sitrep code.

## Upstream defect

- `.aitask-scripts/sitrep_tui/sitrep_tui_actions.py:442 — ResultDialog.on_mount calls query_one("#rd-close"), which raised NoMatches once under load`

## Diagnostic context

- Seen once, on 2026-12-22, in a full `bash tests/run_all_python_tests.sh` run with 4 workers: `tests/test_sitrep_tui_actions.py::RestoreTests::test_a_repair_while_the_dialog_is_open_is_never_rolled_back` failed with `NoMatches: No nodes match '#rd-close' on ResultDialog()`. The log also had an asyncio slow-task warning for that test.
- The previous full run passed. Afterwards the test passed 3 of 3 alone, on the t2524_4 tree and on a clean HEAD checkout. The failure was not reproduced.
- The button is yielded by `compose`, inside nested containers. The cause is not established. One possibility is that `on_mount` ran before the nested button was mounted; another is that the dialog was already being torn down.

## Suggested fix

Find out which case it is first. If the button is not mounted yet, focus it after the first refresh; if the dialog is closing, do nothing. Check the other dialogs in that module that focus a child from `on_mount`. Add a test that forces the ordering rather than relying on load.
