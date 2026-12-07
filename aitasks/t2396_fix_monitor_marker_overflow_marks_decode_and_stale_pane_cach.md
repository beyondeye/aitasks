---
priority: medium
effort: low
depends: []
issue_type: bug
status: Implementing
labels: [monitor, tmux]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
followup_kind: upstream_defect
created_at: 2026-11-29 13:22
updated_at: 2026-12-07 09:54
---

## Origin

Spawned from aitasks_go#t47_2 (the Go ait-monitord discovery + capture producer) during Step 8b review.
The Go port reproduces the Python producer statement for statement against a Python reference
recorded at aitasks `72bdd15db`; these three defects showed up while pinning that reference. All
three are still present at aitasks `ea8484647` (the oracle files' diffs since the pin touch none
of these functions). The Go side deliberately diverges at each one (documented in
aitasks_go `goengines/internal/monitord/producer/doc.go`).

## Upstream defects

- `.aitask-scripts/lib/monitor_marker.py:_process_exists` — `os.kill(pid, 0)` raises
  `OverflowError` for a marker pid beyond `pid_t` (e.g. `@aitask_monitor_kind` =
  `monitor:99999999999`). Only `ProcessLookupError` / `PermissionError` / `OSError` are caught, so it
  escapes `monitor_marker_alive` → `is_live_companion_marker` → `TmuxMonitor._is_companion_pane` →
  `_parse_list_panes`, and ONE pane's malformed marker fails the whole discovery (the status server
  logs "tick failed" every interval; in-process monitors fail their refresh). The module's own rule is
  "unverifiable is not absence", so an out-of-range pid should read as present.
- `.aitask-scripts/lib/agent_marks.py:load_safe` / `MarksView.refresh` — a store that is not valid
  UTF-8 makes `read_text(encoding="utf-8")` raise `UnicodeDecodeError` (a `ValueError`), which
  `load` does not map to `MalformedMarksError` and `load_safe` does not catch: the "never raises" read
  path raises. `MarksView.refresh` has already stored the new stamp, so the store is not re-read until
  it changes again (the previous marks stay in effect silently). Separately, `load` opens the path with
  no `is_file()` guard, so a FIFO there blocks the refresh tick forever.
- `.aitask-scripts/monitor/monitor_core.py:TmuxMonitor._clean_stale` — evicts `_pane_cache` entries
  only for ids present in `_last_content`. A pane that was discovered but never captured (always
  parked, frozen, or failing its capture) and then vanishes stays in `_pane_cache` indefinitely; a
  partial refresh naming its id (`capture_pane_classified_async` → `commit_snapshot`) then re-adds a
  snapshot for a pane that no longer exists to the published snapshots.

## Diagnostic context

- The Go reference generator (aitasks_go `goengines/ci/monitord_discovery_ref.py`) records
  `is_live_companion_marker("monitor:99999999999")` as `raises: OverflowError` and the marks corpus
  entry `{"version": 2, "marks": [\xff]}` as `raises: UnicodeDecodeError`.
- The `_clean_stale` case follows from reading the code: `stale = [pid for pid in self._last_content
  if pid not in current_ids]` is the only path that pops `_pane_cache`, and parked / frozen / failed
  panes never enter `_last_content` (`_apply_bookkeeping` is their only writer).

## Suggested fix

- `_process_exists`: treat `OverflowError` (and any other non-`ProcessLookupError` exception) as
  "exists".
- `load`: map `UnicodeDecodeError` to `MalformedMarksError`; refuse a non-regular file (return the empty
  store) before opening it.
- `_clean_stale`: reap `_pane_cache` (and `_pane_sessions`) by the current discovery ids, not by
  `_last_content`.
