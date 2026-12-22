---
priority: medium
effort: medium
depends: []
issue_type: bug
status: Ready
labels: [board, trails]
gates: [risk_evaluated]
anchor: 2524
followup_kind: upstream_defect
created_at: 2026-12-22 15:02
updated_at: 2026-12-22 15:02
---

## Origin

Spawned from t2524_3 during Step 8b review.

## Upstream defect

- `.aitask-scripts/lib/topic_semantics.py:93` (`task_own_id`) / `.aitask-scripts/board/board_widgets.py:336` (`TaskCard._parse_filename`): board-wide task identity parses the filename, so a parent named `t<N>_<digits>_*.md` (e.g. `t42_2026_release.md`, `t42_1_release.md`) is read as child `N_<digits>`. About 50 call sites are affected:
  - By-Topic grouping (`board_task_manager.py:166`);
  - card `is_child` and child expansion (`aitask_board.py:921`, `:5589`);
  - In-Flight gate resume (`aitask_board.py:5396`) and `run_codeagent_operation`;
  - the board's `T` (`_trail_task_target`, `aitask_board.py:4995`);
  - rename/delete and the detail screen's own ids (`board_detail_screen.py`);
  - `lib/trail_discovery.py:243/260/457`.

## Diagnostic context

- `parse_task_filename` tries the child pattern `^(t\d+_\d+)_(.+)$` first, so `t42_2026_release.md` parses as `('t42_2026', 'release')`. The plain-words store (and `find_task`) resolve by location instead: inside `t<P>/` a `t<P>_<C>_*.md` is `P_C`, and every other `t<N>_*.md` is `N`.
- t2524_3 added `topic_semantics.task_id_for_file(path)`, `task_location_id(task)` and `task_location_parts(task)`. They take the id from where the file lives and fall back to the filename parser when the location gives no id.
- They are used so far on the trail surface only:
  - the By-Trail mapping (`board_trail_screen._live_tasks_by_id`);
  - the trail cards' child flag, card title and detail-modal title;
  - `ait trails`' `p` / `T` id;
  - the board's Pick and Brainstorm, from the card, from the detail dialog, and the `run_aitask_pick(filename, task_id)` fallback.
- Every other board site still uses the filename parser. A numeric-prefix parent is therefore grouped, labelled, resumed and renamed as a child elsewhere on the board.
- Test patterns to copy are in `tests/test_plain_words_display.py`: `TaskLocationIdTests`, `TrailLiveMappingTests` (a real By-Trail card for `t9731_2026_release.md` and the `t9732_1_release.md` / `t9732/t9732_1_login.md` collision), and `BoardLaunchTargetTests` (`MagicMock` app, nothing launches).

## Suggested fix

Route the remaining board sites through `task_location_id` / `task_location_parts`. Possibly make `task_own_id` location-aware once every caller passes objects with `.filepath`, keeping the By-Topic parity fixtures (`tests/test_board_topic_group.py`, trail_gather matrix-A) green. Also audit `trail_discovery`'s path-based parsing.
