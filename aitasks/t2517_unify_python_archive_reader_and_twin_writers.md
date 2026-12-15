---
priority: medium
effort: medium
depends: []
issue_type: bug
status: Implementing
labels: [documentation]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
children_to_implement: [t2517_1, t2517_2]
assigned_to: dario-e@beyond-eye.com
anchor: 2503
followup_kind: upstream_defect
created_at: 2026-12-13 17:33
updated_at: 2026-12-15 09:43
---

## Origin

Spawned from t2506 during Step 8b review.

## Upstream defect

- `.aitask-scripts/lib/archive_iter.py:196-232 — _numbered_archive_paths skips a .tar.gz with a .tar.zst twin and iter_legacy_archive reads only the first legacy archive, while find_bundled_markdown_by_id reads the twin: the same three-rule split in the Python reader (6 consumers; sitrep_refresh.py:632 already works around it)`
- `.aitask-scripts/aitask_migrate_archives.sh:122-126 — convert_numbered_archive with --delete-old deletes a .tar.gz whose .tar.zst target already exists without merging it, losing tasks held only in the .tar.gz`
- `.aitask-scripts/aitask_zip_old.sh:223-262 — _archive_single_bundle writes the .tar.zst bundle without merging an existing .tar.gz twin at the same path, creating twins`
- `.aitask-scripts/aitask_revert_analyze.sh:445-475 — the deep-archive lookup reads only legacy old.tar.zst/old.tar.gz and never the numbered _bN bundles`

## Diagnostic context

t2506 unified the **shell** archive readers on one rule. Every numbered `_bD/oldN.tar.zst` is read with its `_bD/oldN.tar.gz` twin, then `old.tar.zst` and `old.tar.gz`. Lookups return the first match in that order. Iterators read both twins but skip a `.tar.gz` member that the `.tar.zst` twin also holds: the comparison key strips leading `./`, and the member is printed in its own spelling. The implementation is in `lib/archive_utils.sh`: `_all_archive_paths`, `_archive_members_unique` and `_lookup_numbered_then_legacy`. The latter returns the archive path and the member name separately, because hand-named members can contain `:`. The user scoped t2506 to the bash readers and docs only, so the four defects above were left for this task:

- **Python reader** (`lib/archive_iter.py`) still has the old split, used by stats, trail discovery, relations, sitrep and codebrowser. Applying the same rule needs a per-member dedupe across twins. `archived_markdown_sources` yields per-bundle "units" that trail discovery caches on, so check how a twin unit with a filtered member set fits that cache. Remove the `sitrep_refresh.py:632` workaround once the reader is fixed.
- **Writers create or damage twins.** `aitask_zip_old.sh` writes a new `.tar.zst` beside an existing `.tar.gz` instead of merging it in, which is the realistic way twins appear. `aitask_migrate_archives.sh --delete-old`, when the `.tar.zst` target already exists, skips the conversion and deletes the `.tar.gz` source, which loses any task only that `.tar.gz` holds. That is data loss.
- **`aitask_revert_analyze.sh`** has its own deep-archive lookup that never reads the numbered bundles. It should use `_lookup_numbered_then_legacy`.

Docs: `website/content/docs/development/task-format.md` ("Archive Storage") currently scopes the read rule to "the shared shell libraries' lookups and scans". Widen it once the Python reader follows the rule.

## Suggested fix

- Apply the t2506 rule in `archive_iter.py`, with a twin fixture mirroring `tests/test_archive_scan.sh` Test 13 and `tests/test_archive_utils.sh` Group L (empty, large, spelling).
- Make `zip_old` and `migrate` merge a `.tar.gz` twin into its `.tar.zst` before writing or deleting.
- Switch `revert_analyze` to the shared lookup.

These may be worth splitting into children: the writer data-loss fix first.
