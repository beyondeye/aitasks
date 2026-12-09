---
priority: medium
effort: low
depends: []
issue_type: bug
status: Ready
labels: [codebrowser, keybindings]
gates: [risk_evaluated]
anchor: 2258
followup_kind: upstream_defect
created_at: 2026-12-09 10:38
updated_at: 2026-12-09 10:38
---

## Origin

Spawned from t2451 during Step 8b review.

## Upstream defect

- `tests/test_codebrowser_startup_focus.py:173-185` — `_booted` builds
  `CodeBrowserApp` with the inherited `TMUX` environment and no
  `_detect_tmux_session` stub. Run inside tmux, the app detects the real
  session, and its startup and periodic focus poller
  (`_consume_codebrowser_focus`, `codebrowser_app.py:577`) can consume and
  unset a live `AITASK_CODEBROWSER_FOCUS` request meant for a real
  codebrowser.

## Diagnostic context

t2451 review found the same exposure in its new
`tests/test_codebrowser_escape_selection.py`, and it was confirmed with a
mocked session: the test reached the unset command and opened the requested
file in its own fixture.

- `CodeBrowserApp.__init__` calls `_detect_tmux_session()`
  (`codebrowser_app.py:481-494`), which asks tmux for the session name
  whenever `$TMUX` is set.
- The focus poller then reads and unsets `AITASK_CODEBROWSER_FOCUS` on that
  session.
- `tests/test_codebrowser_startup_focus.py` does neither of the things that
  prevent this: it does not drop `TMUX` and does not stub the detector. Its
  module docstring even says the hot-handoff route "cannot be" tested because
  `_tmux_session` is unset, which holds only outside tmux.

t2451 fixed its own module and proved the isolation with a control: with the
isolation removed and the run inside tmux, all 11 tests stop at
`assertIsNone(app._tmux_session)` (got `'aitasks'`) before any app boots.

## Suggested fix

Use the isolation `tests/test_codebrowser_escape_selection.py` uses:
- in `setUp`, `patch.dict(os.environ, ...)` without `TMUX`/`TMUX_PANE`;
- `patch.object(CodeBrowserApp, "_detect_tmux_session", staticmethod(lambda: None))`;
- `self.assertIsNone(app._tmux_session)` in `_booted` before `run_test`.

Then update the module docstring's coverage-boundary paragraph to say the
fixture keeps `_tmux_session` unset on purpose.
