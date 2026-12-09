---
priority: low
effort: medium
depends: []
issue_type: enhancement
status: Ready
labels: [monitor, minimonitor, sitrep]
gates: [risk_evaluated]
anchor: 2034
followup_kind: risk_mitigation
created_at: 2026-12-09 18:16
updated_at: 2026-12-09 18:16
---

## Origin

Risk-mitigation ("after") follow-up for t2443, created at Step 8d after implementation landed.

## Risk addressed

A project's store maintained for a whole interval by a sibling project's older framework copy.

From the plan's `## Risk`: "With one run per interval, a project's store can be maintained for a whole interval by a sibling project's older framework copy · severity: medium".

Seen on the live host on 2026-12-09 (`aidocs/benchmarks/monitor_cpu/results_t2443.md`): all projects on one tmux server at one framework version share one status server socket. After a restart the first client to reconnect was another project's, so the replacement server ran that project's older code and listed no shared job.

## Goal

Monitors from another project wait a short deference window before claiming a root-scoped maintenance step (crash check and refresh, `lib/maintenance_pass.py`) for a root that is not theirs, so a store is maintained by its own framework copy whenever one of its monitors is open. Decide in planning whether the same preference should apply to which project's code a restarted shared status server runs.
