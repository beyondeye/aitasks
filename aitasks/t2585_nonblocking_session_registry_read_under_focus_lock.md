---
priority: medium
effort: low
depends: []
issue_type: bug
status: Ready
labels: [sitrep]
gates: [risk_evaluated]
anchor: 2416
followup_kind: upstream_defect
created_at: 2026-12-21 11:52
updated_at: 2026-12-21 11:52
---

## Origin

Spawned from t2544 during Step 8b review.

## Upstream defect

- `.aitask-scripts/lib/agent_sessions.py:605 — load() reads the session registry with a blocking read_text(); sitrep_focus calls it under the focus lock (snapshot → _registry), so a FIFO at the registry path would hang a locked writer`

## Diagnostic context

t2544 moved `ait sitrep focus complete` under the per-record focus lock
(`_locked_binding` in `.aitask-scripts/lib/sitrep_focus.py`), and review found
that a FIFO at a file read under that lock hangs the writer with the lock held
(another `read` then warns `ledger_unwritable:busy`, a `note`/`complete`
refuses `busy_review`). t2544 fixed every *record* file read under the lock:
`frozen_sitrep._read_versioned` now opens through an owning `open()` with an
`O_NONBLOCK` opener and refuses non-regular descriptors (capture, receipt,
store `todo.md`), and `marker_state` reads through `_open_regular`. The ledger
and findings already used `_open_regular`.

Not covered: `_rebind` → `snapshot` → `_attempt` → `_registry()` →
`agent_sessions.load()` also runs under the lock, and `load()` reads the
per-user session registry with `Path.read_text()`, which blocks on a FIFO.
`_registry()` maps any exception to `Refused("registry_unreadable")`, so a
non-blocking, regular-file-only read there keeps the existing refusal.

## Suggested fix

Open the registry non-blocking and refuse a non-regular descriptor (as
`frozen_sitrep._read_versioned` now does), raising the error `load()` already
raises for an unreadable store (`MalformedSessionsError`). Check `load_safe`
and other `read_text` readers of the same file (e.g. line ~1981) for the same
pattern, and add a bounded FIFO regression test (subprocess timeout or SIGALRM).
