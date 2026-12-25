---
Task: t2637_fix_trail_command_test_skip_list_pattern.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2637: trail skip-list test must not depend on where `trail` sits in the list

## Context

`tests/test_trail_command.sh` fails on main (112 passed, 1 failed). Section 4
checks that `trail` is on the update-check skip list in `ait`, but it depends on
the order of the entries in two ways:

- Line 158 matches `\|trail\)`, so `trail` must be the last entry. The list now
  ends in `|trail|claims|who-edits)`, so the check fails although `trail` is
  still listed.
- Line 157 finds the list by its opening entries, `help|--help|-h|--version`. An
  entry placed first or second makes the extraction come back empty.

The product is correct. Only the test needs the fix. No other test reads the skip
list out of `ait`.

## Implementation

In `tests/test_trail_command.sh`, section 4, replace lines 157-158:

1. **Extraction.** Find the skip list by its role, not its entries: it is the
   `case` arm directly above `*) check_for_updates ;;`, which occurs once in
   `ait`.

   ```bash
   # The skip list is the case arm right above the check_for_updates fallback.
   skip_line="$(awk '/^[[:space:]]*\*\)[[:space:]]+check_for_updates/ { print prev } { prev = $0 }' "$PROJECT_DIR/ait")"
   ```

2. **Match.** Accept `trail` as a whole entry in any position: after the
   indentation or a `|`, and before a `|` or the closing `)`.

   ```bash
   assert_contains_re "trail is on the update-check skip list" '(^|[[:space:]|])trail[|)]' "$skip_line"
   ```

If the `case` is ever restructured so that the extraction finds nothing, the
assertion fails and does not pass silently. `ait` is not changed.

## Files to change

- `tests/test_trail_command.sh`

## Verification

- `bash tests/test_trail_command.sh` reports 113 passed, 0 failed.
- Run the two edited statements, taken from the test file itself, against scratch
  copies of `ait` whose skip list is changed as below. The same six cases already
  gave these results in a read-only trial during planning.

  | Skip list | Expected |
  |---|---|
  | current | match |
  | `trail` last | match |
  | `trail` first | match |
  | `trail` second | match |
  | `trail` removed | no match |
  | `trail` replaced by `trails` | no match |

- `shellcheck tests/test_trail_command.sh` reports nothing new.

Afterwards: Step 9 (Post-Implementation) for gates, archival and push.

## Risk

### Code-health risk: low
- None identified.

### Goal-achievement risk: low
- None identified.

## Post-Review Changes

### Change Request 1 (2026-12-24 19:37)
- **Requested by user:** The extraction took the physical line above the fallback, so a commented-out copy of the list made the check pass although `trail` was no longer listed. Skip comment and blank lines, and verify that negative case with the others.
- **Changes made:** The `awk` extraction ignores blank and comment lines. The match is also limited to the text before the arm's first `)`, so a trailing comment on the arm cannot satisfy it either. Verified on eleven variants of `ait`: the six planned ones, a commented copy (with and without a blank line after it), the whole arm commented out, a trailing comment, and a comment between the arm and the fallback.
- **Files affected:** `tests/test_trail_command.sh`

## Final Implementation Notes
- **Actual work done:** `tests/test_trail_command.sh` finds the update-check skip list as the last active line above the `*) check_for_updates ;;` fallback, and matches `trail` as a whole entry in any position of that `case` arm. The test reports 113 passed, 0 failed.
- **Deviations from plan:** The extraction also ignores comment and blank lines, and the match stops at the arm's first `)` (Change Request 1).
- **Files added during implementation:** None
- **Issues encountered:** The planned extraction printed the physical line above the fallback, so a commented-out copy of the list could satisfy the check. Fixed in review.
- **Key decisions:** The list is located by its role in the dispatcher, not by its entries. If the `case` is restructured so that nothing is found, the assertion fails.
- **Documentation review:** No documentation changed
- **Upstream defects identified:** None
