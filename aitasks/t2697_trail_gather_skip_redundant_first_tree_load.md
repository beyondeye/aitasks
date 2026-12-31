---
priority: low
priority_changed_at: 1798714993550-178f06c7
priority_reasons: [cleanup]
priority_explanation: "Saves about half a second of computer time per trail check. It costs no agent context or tokens, the board checks in the background, and the results are correct."
priority_verified_at: 2026-12-31 13:03
effort: low
depends: []
issue_type: performance
status: Ready
labels: [trails, performance]
anchor: 2525
followup_kind: review_finding
created_at: 2026-12-31 12:52
updated_at: 2026-12-31 13:03
---

## Goal

Stop `aitask_trail_gather.sh` from reading every involved project's task tree one more
time than it needs.

## What happens today

`_gather` (shared by `snapshot` and `replay`) and `cmd_drift` in
`.aitask-scripts/lib/trail_gather.py` call `load_tree` for each project while they resolve
the project roots. The stable read then loads the same trees twice more. The first load
is mostly used for `tree.root` only.

Measured on 2026-12-31 on a stored copy of `art:trail-docs-improvement` (908 active tasks): three loads for
each of `replay`, `snapshot` and `drift`, about 0.35 to 0.65 s each depending on machine
load. The extra load is older than t2678, which kept the pattern when it moved the
`snapshot` body into `_gather`.

An in-memory experiment that kept only the resolved roots and both stable reads gave
identical `replay` output. `snapshot` and `drift` were not part of that experiment.

## What to keep

- Both reads of `stable_records`: they detect a repository that changes during the run.
- `unresolved_project:` errors, reported before any other work, all together.
- `snapshot --with-inflight`: `emit_inflight` receives the tree of the first load. Give it
  a tree from the accepted scan, or show that it needs less than a tree.
- `drift` also uses the first load: `_contained_plan_path` needs the project's root and
  plan directory (see its docstring for linked worktrees and an outside `PLAN_DIR`).

## Verification

- A test that counts `load_tree` calls per project: two for `snapshot`, `replay` and `drift`.
- Output of `snapshot` (with and without `--with-inflight`), `replay` and `drift` is the
  same before and after, on the existing fixtures and on the live trails.
- `tests/test_trail_gather.py` and the trail consumer suites pass.
