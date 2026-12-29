---
priority: medium
effort: medium
depends: [2584_3]
issue_type: bug
status: Ready
labels: [verification, bug]
anchor: 2584
followup_kind: verification_failure
created_at: 2026-12-29 09:33
updated_at: 2026-12-29 09:33
---

## Failed verification item from t2584_3

> monitor h opens its harvest dialog without waiting and shows the processing line, never safe to drop beside an open triage

### Source

- **Manual-verification task:** `aitasks/t2584/t2584_5_manual_verification_sitrep_guided_frozen_agent_workflow.md` (item #11)
- **Origin feature task:** t2584_3
- **Origin archived plan:** `aiplans/archived/p2584/p2584_3_frozen_drop_surfaces_processing_line.md`

### Commits that introduced the failing behavior

- 333804bb7 feature: Show processing status on frozen-agent drop surfaces (t2584_3)

### Files touched by those commits

- aidocs/framework/sitrep.md
- .aitask-scripts/frozenagent/frozenagent_app.py
- .aitask-scripts/lib/frozen_drop_line.py
- .aitask-scripts/lib/frozen_processing.py
- .aitask-scripts/lib/frozen_sitrep.py
- .aitask-scripts/monitor/frozen_fleet_dialog.py
- .aitask-scripts/monitor/minimonitor_app.py
- .aitask-scripts/monitor/monitor_app.py
- .aitask-scripts/monitor/monitor_shared.py
- .aitask-scripts/monitor/sitrep_close.py
- .aitask-scripts/sitrep_tui/sitrep_tui_app.py
- tests/lib/scratch_registry.py
- tests/test_frozen_fleet_dialog.py
- tests/test_frozen_processing.py
- tests/test_frozen_sitrep.py
- tests/test_monitor_frozen_drop_line.py
- tests/test_monitor_frozen_filter.py
- tests/test_monitor_markup_literal_sinks.py
- tests/test_monitor_sitrep_harvest_close.py

### Next steps

Reproduce the failure locally (see the commits and files above, and the origin archived plan for implementation context), identify the offending change, and fix. This task was auto-generated from a manual-verification failure in t2584_5 item #11.
