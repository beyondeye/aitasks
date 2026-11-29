---
priority: medium
effort: low
depends: []
issue_type: bug
status: Ready
labels: [sitrep, tmux]
gates: [risk_evaluated]
anchor: 2175
followup_kind: upstream_defect
created_at: 2026-11-29 13:15
updated_at: 2026-11-29 13:15
---

## Origin

Spawned from t2372 during Step 8b review.

## Upstream defect

- `.aitask-scripts/lib/agent_launch_utils.py:_pane_switch_target` — without a
  session pin, the destination session is read from the target pane. In a
  session group that read can name ANY session of the group (measured both ways
  on tmux 3.8 and 3.3a). So `switch_to_pane_anywhere` (the monitor, minimonitor
  and applink jumps) and the unpinned sitrep jumps (focused, cross-session,
  repair) can switch the client into a grouped session other than the one the
  caller meant.
- `tests/test_metadata_writer_inventory.py:377` — the file
  `.aitask-scripts/lib/doc_review_record.py` (landed in t2369) writes under
  `aitasks/metadata` but is not classified in the inventory, so the Python suite
  fails at HEAD (`NewWriterTripwire::test_no_unclassified_file_writes_metadata`).
  This defect is unrelated to the first; it was folded in here at the Step 8b
  offer.

## Diagnostic context

t2372 (archived plan `p2372_*`, Change Request 2) found that a session grouped
with B shares B's windows. Two things follow:

- `display-message -t <new agent pane> '#{session_id}'` named the grouped
  session in one probe run and the original in another.
- `switch-client -c C -t $S:@W.%P` lands the client in `$S`, whichever
  session that is.

t2372 fixed this only for the early same-session sitrep jump:
`switch_client_to_pane(..., from_pane=, from_session=)` pins `$S` to the source
session's id, which `_session_id(name)` reads via `tmux_session_scope_target`.
The other callers still use the pane read.

The metadata inventory failure showed up in every full Python suite run during
t2372. Its files are untouched by t2372.

## Suggested fix

- Give the remaining callers a destination session where they know one: the
  cold cross-session spawn knows `session`; the focused or repair jump knows the
  agent's place session. Pass it as the `_pane_switch_target(pane,
  session_id=)` pin.
- Decide what `switch_to_pane_anywhere` should do without a hint. One option is
  the client's current session when that session contains the window.
- Add `doc_review_record.py` to the inventory's `WIRED`, `KNOWN_UNCOMMITTED` or
  `PINNED_FILES` list, with its reason (see `aidocs/framework/tui_conventions.md`).
