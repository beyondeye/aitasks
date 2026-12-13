---
priority: medium
effort: low
depends: []
issue_type: bug
status: Ready
labels: [task_relations]
anchor: 1981
followup_kind: upstream_defect
created_at: 2026-11-09 22:33
updated_at: 2026-11-09 22:33
---

## Origin

Spawned from t2254 during Step 8b review.

## Upstream defect

- `.aitask-scripts/aitask_zip_old.sh:386-393` — `cmd_unpack`'s `search_list` omits the numbered `.tar.gz` twin (`_bN/oldM.tar.gz`) that `_find_archive_for_task` / `_search_numbered_then_legacy` fall back to (`lib/archive_utils.sh:345`). `ait zip-old unpack <N>` therefore cannot restore a task from a numbered `.tar.gz` bundle that the resolvers can still read.

## Diagnostic context

t2254 made `aitask_archive.sh` read archived child records from every bundle layout that producers write, and enumerated those layouts first:
- the numbered bundle `archive_path_for_id` returns (`.tar.zst`);
- its `.tar.gz` twin, which `_find_archive_for_task` and `_search_numbered_then_legacy` check "for backward compatibility";
- the legacy `old.tar.zst` / `old.tar.gz`.

`cmd_unpack` builds its own candidate list from `archive_path_for_id` (the `.tar.zst` path only) plus the two legacy files. A task stored in a numbered `.tar.gz` bundle (an un-migrated pre-zst repository; see `tests/test_migrate_archives.sh`) can be found by `resolve_task_file`, but `unpack` reports `NOT_IN_ARCHIVE` for it.

## Suggested fix

Add the numbered `.tar.gz` twin (`${archive_path%.tar.zst}.tar.gz`) to `cmd_unpack`'s `search_list`, between the numbered `.tar.zst` and the legacy files. Skip it when the `.tar.zst` exists, as `_search_all_archives` does. Add a `tests/test_zip_old.sh` case that unpacks a task from a numbered `.tar.gz` bundle.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2506** id=2026-12-13T15:49:33Z.fd08417e8b1345fc744bdee5 from=t2506 from_verified=yes at=2026-12-13T15:49:33Z base=27f2f9e526020bd24d1b0211c34f746bd0e8f268 base_branch=main dirty=yes host=omg16
>
> | Advisory context from t2506 (commit 27f2f9e52). Claims are tree-relative to that commit.
> | 
> | t2506 put every shell archive reader on one rule. Each numbered `_bD/oldN.tar.zst` is read with its `.tar.gz` twin, then `old.tar.zst`, then `old.tar.gz`. A lookup takes the first match in that order. Two parts of this task's "Suggested fix" are now stale:
> | 
> | - "Skip it when the .tar.zst exists, as `_search_all_archives` does": `_search_all_archives` no longer skips the twin. Under the shared rule, a lookup tries the `.tar.gz` twin after the `.tar.zst` and returns a task held only in the twin. Skipping the twin whenever the `.tar.zst` exists would reproduce the bug t2506 fixed: a task held only in the `.tar.gz` would still give NOT_IN_ARCHIVE.
> | - The `lib/archive_utils.sh:345` line reference has moved.
> | 
> | `cmd_unpack` could reuse `_lookup_numbered_then_legacy <id> <archived_dir> <pattern>` in `lib/archive_utils.sh`. It returns 0 on a match and sets `_AIT_LOOKUP_ARCHIVE` and `_AIT_LOOKUP_MEMBER` as separate values; member names can contain ':', so never split a joined `path:member` string. `resolve_task_file` and `task_archive_bundle` already use it.
> | 
> | Related follow-up t2517 (writers that create or damage twins, and the Python reader) overlaps with the zip_old side of this task. Consider folding or ordering the two.
