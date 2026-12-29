---
priority: low
priority_changed_at: 1798541677076-5636063c
priority_reasons: [edge_case, user_facing]
priority_explanation: "Only the label is cut off in narrow windows; the key works and is documented."
priority_verified_at: 2026-12-29 12:54
effort: low
depends: [t2525_6]
issue_type: enhancement
status: Ready
labels: [aitask_board, ui]
anchor: 2525
followup_kind: review_finding
created_at: 2026-12-29 11:06
updated_at: 2026-12-29 12:54
---

The board's `u Unverified` filter stands at the right end of the filter row. In a terminal
narrower than about 108 columns its label is cut off. The key still works, but a user cannot see
that the filter exists. Raised in the review of t2525_6. The row was already cut off below about
90 columns before that filter was added.

## Wanted

- The filter, and whether it is on, can be seen in narrower terminals, for example through a
  shorter label or a different place.
- The cards keep their position at every width. t2525_6 fixed a shift of the cards that a
  two-line filter row had caused.

## Where

- `.aitask-scripts/board/aitask_board.py`: `ViewSelector`, the `#filter_area` styles including
  `.narrow`, and `FILTER_SEARCH_MIN_WIDTH`.
- `tests/test_board_filter_row_layout.py`, with `test_the_reflow_does_not_move_the_cards`.
- `website/content/docs/tuis/board/reference.md`, if the label changes.
