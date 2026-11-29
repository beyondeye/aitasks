---
priority: medium
effort: low
depends: []
issue_type: bug
status: Ready
labels: [monitor]
gates: [risk_evaluated]
anchor: 2387
followup_kind: upstream_defect
created_at: 2026-11-29 14:05
updated_at: 2026-11-29 14:05
---

## Origin

Spawned from t2387 during Step 8b review.

## Upstream defect

- `.aitask-scripts/monitor/status_server.py:246-256 — _remove_stale_socket lets an OSError other than FileNotFoundError from lstat/unlink (e.g. EACCES on a runtime dir made unreadable) escape ensure_server, breaking its "never raises" contract (only Unavailable is caught at :406-409)`
- `tests/test_metadata_writer_inventory.py:186 — .aitask-scripts/lib/doc_review_record.py (from t2369) writes under aitasks/metadata but is not classified in WIRED / KNOWN_UNCOMMITTED / PINNED_FILES, so NewWriterTripwire.test_no_unclassified_file_writes_metadata fails on HEAD`

## Diagnostic context

- t2387 made `ensure_server` total over two other environment failures (a
  relative runtime dir in a vanished cwd → `UNAVAILABLE:unsafe_runtime_dir:<e>`,
  a non-contention flock error → `UNAVAILABLE:lock_failed:<e>`). While
  auditing the same function for its "Never raises for an environment
  problem" contract, `_remove_stale_socket` stood out: it catches only
  `FileNotFoundError` around `os.lstat` and around `os.unlink`, so a
  permission error (or any other `OSError`) on the runtime dir or the leftover
  socket propagates out of `ensure_server`, and `status_server.py ensure`
  prints a traceback instead of an `UNAVAILABLE:` line. The caller at
  `:406-409` catches `Unavailable` only. Re-verify the line numbers; they are
  as of t2387's commit `deb207a06`.
- The full Python suite (`bash tests/run_all_python_tests.sh`) run during
  t2387 reported `NewWriterTripwire.test_no_unclassified_file_writes_metadata`
  failing. Running HEAD's `.aitask-scripts/` exported into a scratch dir
  reproduces it, so it predates t2387: `doc_review_record.py` arrived with
  t2369 (`251595ebb`) and was never added to the writer inventory. (Two
  `test_shadow_disposition_surfaces` failures in the same run came from
  another session's uncommitted edit to
  `website/content/docs/workflows/shadow-agent.md`, not from HEAD, and are
  not part of this task.)

## Suggested fix

- `_remove_stale_socket`: map any other `OSError` to
  `Unavailable("unsafe_socket_path", exc.strerror)` (the reason is already in
  the spec's `UNAVAILABLE` list), and add a unit test with `os.lstat` /
  `os.unlink` raising `PermissionError`.
- Classify `doc_review_record.py` in `tests/test_metadata_writer_inventory.py`
  (WIRED if it commits through the seam, else KNOWN_UNCOMMITTED /
  PINNED_FILES with a reason), per `aidocs/framework/tui_conventions.md`.
