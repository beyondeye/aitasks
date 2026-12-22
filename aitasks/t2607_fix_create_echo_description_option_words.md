---
priority: low
effort: low
depends: []
issue_type: bug
status: Ready
labels: [bash_scripts]
gates: [risk_evaluated]
anchor: 2170
followup_kind: upstream_defect
created_at: 2026-12-22 16:38
updated_at: 2026-12-22 16:38
---

## Origin

Spawned from t2170 during Step 8b review.

## Upstream defect

- `.aitask-scripts/aitask_create.sh:686`, `:832`, `:2353` — the description is written with `echo "$description"`, so a description of `-n`, `-e` or `-E` is taken as an echo option and written empty (the same defect t2170 fixed in `aitask_update.sh`)

## Diagnostic context

Each of the three task-file writers in `aitask_create.sh` ends its frontmatter block with `echo "---"`, `echo ""`, then `echo "$description"`. Bash's builtin `echo` reads a sole argument of `-n`, `-e` or `-E` as an option, so a task created with exactly that description gets an empty body.

t2170 hit the same pattern in `aitask_update.sh`'s `_ait_write_task_file_body`. It replaced `echo "$description"` with `printf '%s\n' "$description"`, and `tests/test_update_ledger_lock.sh` 7j checks `-n`, `-e` and `-E` through `--desc-file -`.

## Suggested fix

Use `printf '%s\n' "$description"` at all three sites, and add a create-side test for the three option-like descriptions (via `--desc` and `--desc-file -`).
