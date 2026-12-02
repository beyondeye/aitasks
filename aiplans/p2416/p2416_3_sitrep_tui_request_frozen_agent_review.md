---
Task: t2416_3_sitrep_tui_request_frozen_agent_review.md
Parent Task: aitasks/t2416_sitrep_focused_frozen_agent_review.md
Sibling Tasks: aitasks/t2416/t2416_*_*.md
Archived Sibling Plans: aiplans/archived/p2416/p2416_*_*.md
Base branch: main
Output branch: main
---

## Goal

The Frozen line in sitrep item details currently describes a source but cannot request a review. Wire the selected frozen record to the command delivered by t2416_2. The ordinary a key already asks a question.

## Implementation

1. Choose an unused configurable key and show it with the Frozen details. Bind it to a specific source record, including on items with multiple sources. Revalidate the source and item when the user invokes it.
2. Use AGENT_REQUESTS and guarded delivery to send exactly >a <record id> to a sitrep agent supporting the command. Preserve existing handling of missing and busy targets and unsupported agents. A stale or unselected source must never submit a request.
3. Add focused TUI and request-parity coverage. Keep the optional monitor/minimonitor h-dialog button outside the required TUI work pending coordination with t2415.

Inspect the details modal binding scope and request-action enablement before choosing a key. Associate the selected source with its frozen instance as well as its record id. If there is more than one source, offer an explicit choice, then revalidate it.

Document that the first supported sitrep skill is Claude. Test with a fake tmux gateway that no paste or Enter is issued for unsupported or stale targets and that the existing ask-agent key continues to work.

## Files and existing patterns

- .aitask-scripts/sitrep_tui/sitrep_tui_requests.py — register a distinct request and validate the record id in its template.
- .aitask-scripts/sitrep_tui/sitrep_tui_app.py and .aitask-scripts/sitrep_tui/sitrep_tui_actions.py — expose the key in details and route it through the guarded request path.
- website/content/docs/tuis/sitrep/reference.md — document the key, supported sitrep agent and multiple-source behavior.
- .aitask-scripts/lib/frozen_sitrep.py FrozenSourceIndex and FrozenSource identify every source linked to an item in the current store.
- .aitask-scripts/monitor/agent_request_delivery.py implements guarded delivery. tests/test_sitrep_tui_frozen_source.py and tests/test_sitrep_tui_requests.py cover the source display and request table.

## Verification

- Cover a single confirmed source, multiple sources, a source disappearing during selection, and a missing or busy sitrep pane. Verify successful delivery contains the chosen eight-hex record id.
- Open a linked item's details in sitrep, use the new key, and confirm the intended Claude sitrep pane receives the request and the source stays frozen. Check the TUI reference against the displayed key.

## Completion

Record the reviewed change and verification outcome, then follow Step 9 for cleanup and archival of the completed child and, when eligible, the parent.
