---
priority: medium
effort: high
depends: []
issue_type: enhancement
status: Done
labels: [frozen_agents, minimonitor, archiveformat]
implemented_with: claudecode/opus5_5
created_at: 2026-12-17 12:12
updated_at: 2026-12-17 12:13
completed_at: 2026-12-17 12:13
---

Improve the UX of the minimonitor `F` (frozen agents) dialog and add a detail view.

- Distinguishable text: the header carries the total as a badge and the repo count; repository rows sit on a band with per-state coloured counts; each record's status line colours its parts (state, freeze time, window).
- Record rows become three lines so the task title has a line of its own; the record's short id is labelled `#7f3a` and, for a record without a task, leads the row so a long window name cannot clip it.
- `Enter` opens a read-only detail of the focused row (record, repository or unreadable record) with every field in full and, for a record with a task, the task's full description; closing it returns focus to the same row. Every row is focusable; marking keeps its own eligibility.
- A task-only reader serves the list titles, the detail Title and the description from one source: active, loose archived and bundled tasks; strict UTF-8 with newline normalization; a failure at a higher-priority location blocks lower-priority copies; one bundle read per bundle for all titles.
- `archive_iter`: opt-in `raw=True` byte-exact lookups, a batch `find_bundled_markdown_by_ids`, and damaged `.tar.gz` bundles reported (late `zlib.error`, silent truncation via the gzip CRC) instead of escaping or reading short.
