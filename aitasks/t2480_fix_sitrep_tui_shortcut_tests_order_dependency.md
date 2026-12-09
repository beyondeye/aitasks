---
priority: medium
effort: low
depends: []
issue_type: bug
status: Ready
labels: [sitrep, testing]
gates: [risk_evaluated]
anchor: 2034
followup_kind: upstream_defect
created_at: 2026-12-09 18:16
updated_at: 2026-12-09 18:16
---

## Origin

Spawned from t2443 during Step 8b review.

## Upstream defect

- `tests/test_sitrep_tui_requests.py:906` and `:916` — `SavedShortcutTests.test_shared_switcher_on_N_moves_pick_advice_to_j` and `test_shared_switcher_on_n_moves_what_now_to_j` fail whenever `tests/test_sitrep_tui_app.py` ran earlier in the same process. The whole Python suite then reports `PYTHON SUITE: FAILED` under `--dist loadfile` whenever both files land on one xdist worker.

## Diagnostic context

Two full runs of `bash tests/run_all_python_tests.sh` on 2026-12-09 (14188 passed, 2 failed) both failed exactly these two tests, on a worker that had run `tests/test_sitrep_tui_app.py` before. Each file passes when run alone. The pair reproduces it:

```bash
~/.aitask/venv/bin/python -m pytest -q tests/test_sitrep_tui_app.py tests/test_sitrep_tui_requests.py
```

The assertion reads `['request_pick_advice'] != ['tui_switcher']`: the saved override `{"shared": {"tui_switcher": "N"}}` did not take effect. The tests inject it with `mock.patch.object(keybinding_registry, "load_user_overrides", ...)` in `make_app_with` (`tests/test_sitrep_tui_requests.py:846`). Running `tests/test_monitor_sitrep_harvest_close.py` or `tests/test_monitor_frozen_filter.py` first does not trigger it. Neither test file nor the sitrep TUI was changed by t2443.

## Suggested fix

Not established. First check whether `test_sitrep_tui_app.py` leaves the app holding a different `keybinding_registry` module object or a cached overrides value than the one the later test patches.
