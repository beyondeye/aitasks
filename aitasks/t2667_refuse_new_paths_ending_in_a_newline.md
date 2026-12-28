---
priority: low
priority_changed_at: 1798491458177-6df935d9
priority_reasons: [edge_case]
priority_explanation: "Only a new file whose name ends in a line break is affected. No framework file has such a name, and nothing is overwritten."
priority_verified_at: 2026-12-28 22:57
effort: low
depends: []
issue_type: bug
status: Ready
labels: [shell, robustness]
gates: [risk_evaluated]
anchor: 1343
followup_kind: upstream_defect
created_at: 2026-12-28 21:47
updated_at: 2026-12-28 22:57
---

## Origin

Spawned from t2657 during Step 8b review.

## Upstream defect

- `.aitask-scripts/lib/atomic_write.sh:70 — a new file or a dangling link whose name ends in a newline is created without the newline, because the identity check accepts two paths that both do not exist`

## Diagnostic context

`ait_atomic_resolve` reads paths through `$( )`, which strips trailing newlines. t2657 added `_ait_atomic_same_file`, which refuses when the given path and the resolved one are different files. When neither exists yet it cannot compare them and accepts. The write then creates `name` where `name` plus a newline was asked for, and reports success. Nothing is overwritten.

The behaviour is older than t2657. No framework file has such a name, so no real case is known. The no-follow writer already refuses a file name that ends in a newline.

## Suggested fix

Refuse in `ait_atomic_resolve` when the given path, or the target of a link it follows, has a component that ends in a newline. Cover both a new file and a dangling link in the "names that end in a newline" section of `tests/test_atomic_write_sh.sh`.
