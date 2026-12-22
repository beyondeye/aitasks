---
Task: t2609_fix_multi_session_monitor_tests_pane_completion.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2609 — Set `_pane_completion` in the multi-session monitor test stubs

## Context

`tests/test_multi_session_monitor.sh` and `tests/test_multi_session_minimonitor.sh`
build their apps with `__new__`, skipping `__init__`. Since b6ba28d67 (t1925) the
row and session-bar renderers read `self._pane_completion` (pane id → completion
state). The stubs set only the older `_completed_pane_ids`, so rendering raises
`AttributeError`. Under `set -e` the failed `out=$(…)` ends the run with no summary.

A scratch copy with the attribute added at the five sites below ran both files to
the end: 51/51 and 39/39 passed. The crash was hiding no other failure, so no
production change is needed.

## Files to change

- `tests/test_multi_session_monitor.sh`
- `tests/test_multi_session_minimonitor.sh`

## Steps

1. Next to each existing `app._completed_pane_ids = frozenset()`, add
   `app._pane_completion = {}` at the same indentation. This matches the real
   `__init__` default and the other monitor tests (e.g.
   `tests/test_monitor_session_divider.py:280`).
   - `test_multi_session_monitor.sh`: the cross-repo mark tier (1 site).
   - `test_multi_session_minimonitor.sh`: tiers 1e, 1f, 1g (`make_app`) and 1i
     (4 sites).

   The other hand-built minimonitor apps (tiers 1b, 1c, 1h) never render rows or
   the bar, so they stay as they are.

No task id goes into the added code. Assertions are unchanged.

## Verification

- `bash tests/test_multi_session_monitor.sh` → exit 0, summary `51/51 passed`
  (the count includes real-tmux checks, so it is lower where tmux is missing).
- `bash tests/test_multi_session_minimonitor.sh` → exit 0, summary `39/39 passed`.
- `git diff -- tests/test_multi_session_m*.sh` shows exactly five added lines.
- Before the fix, both files exit 1 with the `AttributeError` (already reproduced).

Then Step 9 (Post-Implementation): commit only the two test files, run gates, archive.

## Risk

### Code-health risk: low
None identified.

### Goal-achievement risk: low
None identified.

## Final Implementation Notes
- **Actual work done:** Added `app._pane_completion = {}` beside every existing `app._completed_pane_ids = frozenset()` stub: one site in `tests/test_multi_session_monitor.sh`, four in `tests/test_multi_session_minimonitor.sh`. Both files now run to their summary: 51/51 and 39/39 passed.
- **Deviations from plan:** None.
- **Issues encountered:** None. The crash was not hiding any further failure.
- **Key decisions:** Fixed the stubs, not the renderers: the real `__init__` always sets the attribute, so a defensive read in production code would only mask a stale stub.
- **Documentation review:** No documentation changed.
- **Upstream defects identified:** None
