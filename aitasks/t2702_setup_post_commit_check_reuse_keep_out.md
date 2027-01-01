---
priority: low
priority_changed_at: 1798798400404-104c4fdf
priority_reasons: [edge_case, user_facing]
priority_explanation: "Only a misleading warning, and only after setup distrusted the shipped-file record or found a folder where a shipped file belongs. What setup commits is correct."
priority_verified_at: 2027-01-01 12:13
effort: low
depends: []
issue_type: bug
status: Ready
labels: [setup]
gates: [risk_evaluated]
anchor: 2365
followup_kind: upstream_defect
created_at: 2027-01-01 07:40
updated_at: 2027-01-01 12:13
---

## Origin

Spawned from t2381 during Step 8b review.

## Upstream defect

- `.aitask-scripts/aitask_setup.sh::commit_framework_files post-commit check — "Some framework files remain untracked after commit" subtracts only AIT_SETUP_DIRTY_BASELINE with exact matching, while the selection uses the effective keep_out (rejected scope included) and directory-aware matching, so deliberately kept-out files (a directory destination's contents, a mapping excluded by a rejected manifest) are reported as leftovers (review round 4, concern 7, follow-up disposition): reuse keep_out and _ait_tree_select there, and assert D1 and the rejected-manifest case report none`

## Diagnostic context

t2381 changed how `commit_framework_files` selects what to commit: the keep-out set is
the dirty baseline plus, under a rejected manifest, the rejected-scope filter's output;
and `_ait_tree_select` matches at component boundaries, so a protected directory keeps
its descendants (including git C-quoted names) out of the commit. The post-commit
check that warns about framework files still untracked after the commit was not
updated: it still uses `_ait_subtract "$AIT_SETUP_DIRTY_BASELINE"` with exact matching.
Files the selection deliberately kept out are therefore reported as leftovers: the
contents of a directory sitting where a shipped file goes (test D1), and a mapping doc
kept out under a rejected manifest (B3). The commit itself is correct; only the
warning is wrong, and it can make a user think setup failed.

## Suggested fix

Compute the leftovers with the same keep-out list and `_ait_tree_select drop` the
selection used, and assert in D1 and the rejected-manifest case that no leftover
warning is printed.
