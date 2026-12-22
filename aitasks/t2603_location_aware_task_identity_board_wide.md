---
priority: low
effort: high
depends: []
issue_type: refactor
status: Ready
labels: [board, trails]
gates: [risk_evaluated]
anchor: 2524
followup_kind: upstream_defect
created_at: 2026-12-22 15:02
updated_at: 2026-12-22 16:13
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

## Goal

Make task identity come from one rule (the file's location) across the board and trail code. The filename parser is no longer an identity source. Fixing each call site on its own is not enough: when this task is done, new code cannot pick the wrong rule by accident.

## Scope

1. **Make `task_own_id` location-aware.** It derives the id through `task_location_id` (from `.filepath`). It falls back to the filename only when the object has no path or the location gives no id. With that change, every existing `task_own_id` caller gets the location rule.
2. **Retire the filename parser as an identity source.**
   - Route `TaskCard._parse_filename` and the board's direct `parse_task_filename` calls through `task_location_id` / `task_location_parts`.
   - Where the parser stays (as the fallback, or to split a display name), its docstring says it is not an identity source.
   - Remove `TaskCard._parse_filename` if nothing needs it any more.
3. **Pass task objects, not bare filenames.** Rework the call sites that only have a filename string (rename/delete, gate resume, `run_codeagent_operation`, the detail screen's ids, the `run_aitask_pick(filename, task_id)` fallback) so they receive the `Task` (or its path). Location identity is then available there. Remove the `task_id=None` fallback from `run_aitask_pick` once every caller passes the id.
4. **Audit `lib/trail_discovery.py`**, especially its path-based parsing at :243/:260/:457. Make it use `task_id_for_file`.
5. **Add a guard against regressions.** Add a static test, in the style of `tests/test_no_raw_tmux.sh`, that fails when board or trail code calls `parse_task_filename` / `_parse_filename` for an id outside an allowlisted set of sites.

## Acceptance

- A numeric-prefix parent (`t42_2026_release.md`) and a filename collision (`t42_1_release.md` beside `t42/t42_1_login.md`) are treated as the right task by every board surface: By-Topic grouping, card child flag and expansion, In-Flight gate resume, `T`, rename/delete, the detail screen, and trail discovery.
- Each surface has a regression test. Copy the patterns in `tests/test_plain_words_display.py`: `TaskLocationIdTests`, `TrailLiveMappingTests` and `BoardLaunchTargetTests`.
- The By-Topic parity fixtures stay green: `tests/test_board_topic_group.py` and the trail_gather matrix-A.
- The static guard is in place, and a pre-fix control shows that it fails.
- Full Python suite PASSED.
