---
priority: medium
effort: medium
depends: [t2416_2]
issue_type: feature
status: Ready
labels: [sitrep]
gates: [risk_evaluated]
anchor: 2416
created_at: 2026-12-02 14:46
updated_at: 2026-12-02 14:46
---

## Context

The Frozen line in sitrep item details currently describes a source but cannot request a review. Wire the selected frozen record to the command delivered by t2416_2. The ordinary a key already asks a question.

## Key files to modify

- .aitask-scripts/sitrep_tui/sitrep_tui_requests.py — register a distinct request and validate the record id in its template.
- .aitask-scripts/sitrep_tui/sitrep_tui_app.py and .aitask-scripts/sitrep_tui/sitrep_tui_actions.py — expose the key in details and route it through the guarded request path.
- website/content/docs/tuis/sitrep/reference.md — document the key, supported sitrep agent and multiple-source behavior.

## Reference files for patterns

- .aitask-scripts/lib/frozen_sitrep.py FrozenSourceIndex and FrozenSource identify every source linked to an item in the current store.
- .aitask-scripts/monitor/agent_request_delivery.py implements guarded delivery. tests/test_sitrep_tui_frozen_source.py and tests/test_sitrep_tui_requests.py cover the source display and request table.

## Implementation plan

1. Choose an unused configurable key and show it with the Frozen details. Bind it to a specific source record, including on items with multiple sources. Revalidate the source and item when the user invokes it.
2. Use AGENT_REQUESTS and guarded delivery to send exactly >a <record id> to a sitrep agent supporting the command. Preserve existing handling of missing and busy targets and unsupported agents. A stale or unselected source must never submit a request.
3. Add focused TUI and request-parity coverage. Keep the optional monitor/minimonitor h-dialog button outside the required TUI work pending coordination with t2415.

## Verification steps

- Cover a single confirmed source, multiple sources, a source disappearing during selection, and a missing or busy sitrep pane. Verify successful delivery contains the chosen eight-hex record id.
- Open a linked item's details in sitrep, use the new key, and confirm the intended Claude sitrep pane receives the request and the source stays frozen. Check the TUI reference against the displayed key.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2416_1** id=2026-12-13T09:13:00Z.1fbd15038997ab6dfce2100b from=t2416_1 from_verified=yes at=2026-12-13T09:13:00Z base=95bc6e5b78e290a012eee00522f0c4cbe4822fd9 base_branch=main dirty=yes host=omg16
>
> | t2416_1 landed `ait sitrep focus` (commit 95bc6e5b7). For the TUI key (advisory): `show <agent>` uses a union match on record id, window and task id, and refuses `ambiguous` when two records match, for example when a record id is also another record's window name. `show --id <record id>` is the exact form. If the key types `>a <record id>`, the skill can resolve it with `show --id` and the request cannot become ambiguous. The full grammar is the header of `.aitask-scripts/lib/sitrep_focus.py`.
