---
Task: t2468_4_shadow_round_preamble_and_cleanup.md
Parent Task: aitasks/t2468_shadow_skill_unhobbling_deep_review.md
Sibling Tasks: aitasks/t2468/t2468_1_*.md, aitasks/t2468/t2468_2_*.md, aitasks/t2468/t2468_3_*.md, aitasks/t2468/t2468_4_*.md
Archived Sibling Plans: aiplans/archived/p2468/p2468_*_*.md
Base branch: main
Output branch: main
---

## Context

Child of t2468, the deep review of `aitask-shadow` (42,370 words in 17 files).
The parent plan `aiplans/p2468_shadow_skill_unhobbling_deep_review.md` was
approved after five review rounds (2026-12-17/18), and this child's steps are
copied from it verbatim. Read the archived plans of earlier siblings first:
t2468_1's decision (arm A or arm B) constrains every later child.

## Steps — t2468_4: `round-preamble.md` and the low-priority items; final cut list (findings 7, 8, 12)

1. **`round-preamble.md:77`.** Give the reason for the fixed bottom-line rule
   (round-to-round comparability), or relax it if no reason holds. Check its
   history first.
2. **`:35`.** Replace the compose-then-restate order with the outcome it
   protects: the plain-words line says what the forwarded body says.
3. **"load-bearing" (28 occurrences).** Keep it only where a reason follows;
   elsewhere replace it with the reason or drop it.
   - Exception: the `load-bearing for minimonitor's parser` marker phrase stays
     if the tests still key on it.
4. **`plan-diagnose-errors.md:274–283`.** Verify the orphaned-body claim
   (Step 5's mis-indented opening). Fix it, or record why it is not orphaned.
5. **Cut list.** Write the final cut list (words before → after per file) and
   the boundary inventory status into this child's plan. Confirm the parent's
   completion criteria and run the full test set.


## Verification (every child)

- `bash tests/test_skill_render_aitask_shadow.sh`
- `python3 tests/test_concern_parser.py`
- `python3 tests/test_shadow_disposition_surfaces.py`: `aitask_skill_verify.sh`
  does not run it, so run it explicitly. It is required for children 1 and 2,
  which move its anchored headings, and for child 4, whose "load-bearing" sweep
  edits the same files.
- `python3 aidocs/benchmarks/shadow_emit/test_scorer.py` (child 1: scorer
  negative examples)
- Child 1, if B ships: the rendered-surface identity check (Claude-fast
  re-render vs the measured arm-B tree, empty `diff -r` on B's files).
- `python3 tests/test_shadow_rule_citations.py`, from child 2 onward.
- `python3 tests/test_concern_dimensions.py`
- `python3 tests/test_concern_picker_modal.py`
- `bash tests/test_shadow_boundary_inventory.sh`
- `./.aitask-scripts/aitask_skill_verify.sh`, with goldens regenerated in the
  same commit
- `shellcheck` on any changed `.sh`
- Child 1 additionally: `aidocs/benchmarks/shadow_emit/report.md` with the
  decision. If any doc under `website/content/` changes, also run
  `website/check_links.py`.
- Step 9 (Post-Implementation) archives each child and then the parent.


Step 9 (Post-Implementation) archives this child, and then the parent t2468.

## Risk

### Code-health risk: low
- The "load-bearing" sweep could change pinned or emit-section wording · severity: low · → mitigation: covered by the arm-A restriction and the pinning tests

### Goal-achievement risk: low
None identified.
