---
priority: low
priority_changed_at: 1798563556035-65a32ab5
priority_reasons: [edge_case, user_facing]
priority_explanation: "The 'not finished' line is hidden only in windows under about 55 rows and with several related items. Dropping an unfinished agent there is refused anyway, and the sitrep redesign (t2590) will probably change this screen."
priority_verified_at: 2026-12-29 18:59
effort: low
depends: []
issue_type: bug
status: Ready
labels: [verification, bug]
gates: [risk_evaluated]
anchor: 2584
followup_kind: verification_failure
created_at: 2026-12-29 16:31
updated_at: 2026-12-29 18:59
---

## Problem

On a frozen agent's details in the `ait sitrep` TUI, the Processing line can be
scrolled out of view while the Drop line above it stays visible. The user then
sees `Drop  eligible …` as the last status, without `Processing  not finished …`
beside it. The two lines are meant to be read together, because a drop-eligible
agent is not necessarily a processed one.

## Evidence

Found during the manual verification in t2584_5, on a clean export of
`436a3b973`. The finding is outside the checklist; item 2 itself passed.

- Agent with three groups of links (linked by the harvest, may belong to this
  agent, tracked elsewhere), in a TUI pane 159 columns wide.
- TUI pane of 20 rows, which is what `ait sitrep` gives in a 200x50 window: Drop
  visible, Processing not. Scrolling the text by one line shows it.
- TUI pane of 22, 23, 24 and 26 rows: both visible.
- An agent with no links showed both lines in windows of 200x50, 160x45, 140x40
  and 120x40 (TUI pane of 16 to 20 rows).
- Seen on two agents.

## Where it comes from

`_SPLIT_CSS` in `.aitask-scripts/sitrep_tui/sitrep_tui_app.py`: the links list
(`.sp-links`) is `height: auto; max-height: 50%`, and the text above it
(`.sp-text`) gets the remaining `1fr`. When the list reaches its cap, the status
block no longer fits.

## Expected

The Drop and Processing lines are visible together when the details open, with
several link groups, at the default pane size. The fix is open: a smaller cap for
the links list, a shorter status block, or another order of the lines.

## Verification

- A mounted-app test at 159x20 with three link groups that checks both lines are
  inside the visible part of the text. It should fail before the fix.
- The links list stays usable at that size, and its selected row stays visible.
