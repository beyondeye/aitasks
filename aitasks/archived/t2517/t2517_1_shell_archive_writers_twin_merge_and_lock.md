---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: high
depends: []
issue_type: bug
status: Done
labels: [documentation]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2503
implemented_with: claudecode/opus5_5
created_at: 2026-12-15 09:43
updated_at: 2026-12-21 16:59
completed_at: 2026-12-21 16:59
archival_id: arc_3d5b1808c6f3af5f
---

## Context

Child 1 of t2517. t2506 gave every shell archive reader one rule, in
`.aitask-scripts/lib/archive_utils.sh`:

- each numbered `_bD/oldN.tar.zst` is read with its `.tar.gz` twin, then
  `old.tar.zst`, then `old.tar.gz`;
- lookups return the first match;
- iterators skip a gz member whose key (the name with leading `./` stripped) the
  zst twin also holds.

The archive **writers** still create, damage or lose twins. This child fixes
every shell writer first; these are the data-loss fixes. Child 2 (t2517_2)
brings the Python reader onto the same rule. Each child is safe to land
without the other.

Precedence that every writer applies, highest first:

1. a loose archived file;
2. the numbered `.tar.zst`;
3. the numbered `.tar.gz`;
4. `old.tar.zst`;
5. `old.tar.gz`.

**Record identity is the task or plan id, not the filename.** A renamed task can
leave `t170_old_title.md` in one archive and `t170_new_title.md` in another.

Defects to fix:

- **`aitask_migrate_archives.sh --delete-old`** skips the conversion when the
  `.tar.zst` target exists, then deletes the `.tar.gz`. Records held only in the
  gz are lost.
- **`rebucket_legacy_archive`** has two precedence breaks:
  - it overlays the staged legacy files over the extracted numbered zst, so
    stale legacy copies win;
  - it ignores `old.tar.zst` when moving records out of `old.tar.gz`.
- **`aitask_zip_old.sh` `_archive_single_bundle`**:
  - it writes a `.tar.zst` beside an existing `.tar.gz` without merging it,
    which is how twins appear;
  - it writes the live bundle in place with `zstd -f -o`, so the write is not
    atomic;
  - it runs inside `$( )`, where errexit is cleared, and its failures are
    ignored, so loose files get deleted and committed after a failed write;
  - a corrupt bundle is `mv`'d to `.bak`, which overwrites an existing backup.
- **`cmd_unpack` (`aitask_zip_old.sh unpack`)**:
  - it misses numbered gz twins;
  - it clobbers `old.tar.zst` with `zstd -f`;
  - it is not rerun-safe: it overwrites loose files and can duplicate renamed
    records;
  - it falls through to a stale lower archive when a higher one cannot be
    listed.
- **`aitask_revert_analyze.sh` `_find_file_location`**: its deep lookup reads
  only the legacy archives. Its parent pattern also matches child files.
- **The writers are not serialized.** Migrate and zip-old can interleave, and a
  stale bundle can then be published over a fresh one. The lock must cover
  linked worktrees (`aitask_init_data.sh --link-worktree`) that share one data
  store.

## Key Files to Modify

- `.aitask-scripts/lib/archive_utils.sh` — new helpers:
  - `_archive_publish_dir`: atomic sibling publish. The temp is
    `.<stem>.tmp.$$.tar.zst`, listed explicitly as zstd with pipefail, its member
    set compared exactly against the staged files, then `mv`'d into place.
  - `_archive_list_checked`, `_archive_extract_checked`.
  - `_archive_stack_dirs`: the layer stack. The highest layer is copied whole;
    each lower layer contributes only its MERGE members.
  - `_archive_classify_lower`: MERGE/DUP/AMBIG by key and record id.
  - `archive_writer_lock_dir`: the lock path, derived from the git admin dir of
    the canonical archive data store.
  - `archive_writer_lock_acquire` / `archive_writer_lock_release`, plus the
    test hook `AIT_ARCHIVE_WRITER_HOOK`.
  - `archive_parent_member_regex`, `archive_child_member_regex`.
- `.aitask-scripts/aitask_migrate_archives.sh`:
  - convert merges through the stack (zst, gz) and keeps the gz on AMBIG;
  - rebucket runs Steps A-D: filter against `old.tar.zst`, group by bundle,
    stack `num_zst num_gz staged`, keep `old.tar.gz` on AMBIG;
  - extraction fails closed;
  - the whole run holds the lock.
- `.aitask-scripts/aitask_zip_old.sh`:
  - `_archive_single_bundle` follows the four-row input table, including the
    gz-only case;
  - a corrupt bundle is backed up by copy to the first free `.bak[.N]`;
  - every staging step is checked, and the bundle is published atomically
    before any deletion;
  - `archive_files` and `main` propagate failure (`|| die`).
- `cmd_unpack`:
  1. a preflight with `_archive_list_checked` that fails closed;
  2. one logical bundle per location;
  3. a read-only per-id decision pass over both raw extractions;
  4. any conflict leaves the location's pair byte-identical (`UNPACK_CONFLICT`,
     exit 1);
  5. existing loose records are kept (`LOOSE_KEPT`), and new ones are published
     atomically;
  6. the lock is held throughout.
- `.aitask-scripts/aitask_revert_analyze.sh`: the deep lookup goes through
  `_lookup_numbered_then_legacy` with the new regexes. The output format is
  unchanged.
- Docs:
  - `website/content/docs/commands/issue-integration.md` (`ait zip-old` items
    4-5, plus the lock sentence);
  - `website/content/docs/skills/aitask-web-merge.md` (l.124, unpack
    behaviour).

## Reference Files for Patterns

- `lib/archive_utils.sh`: the t2506 read-rule helpers `_all_archive_paths`,
  `_archive_members_unique`, `_lookup_numbered_then_legacy` and
  `_search_numbered_then_legacy`.
- `lib/stale_lock.sh`: the mutex protocol. `ait_pull_mutex_acquire` in
  `lib/task_utils.sh` is the precedent for a lock placed in the data git admin
  dir.
- `aitask_create.sh` `acquire_child_lock`: the acquire/release shape.
- `tests/test_task_git.sh` test 12: the linked-worktree fixture
  (`setup_data_branch` + `--link-worktree`).

## Implementation Plan

Follow `aiplans/p2517/p2517_1_shell_archive_writers_twin_merge_and_lock.md`. It
gives:

- every helper contract;
- the rebucket Steps A-D;
- the zip_old input table;
- the unpack steps 1-7;
- the full test list, pre-fix control first;
- the post-phase `writer_member_set_sweep`.

Do NOT edit `.aitask-scripts/lib/task_utils.sh` or
`.claude/skills/aitask-web-merge/SKILL.md`: other sessions have uncommitted
edits there. Record the upstream defects listed in the plan instead.

## Verification

```bash
bash tests/test_archive_utils.sh
bash tests/test_migrate_archives.sh
bash tests/test_zip_old.sh
bash tests/test_archive_writer_lock.sh
bash tests/test_revert_analyze.sh
bash tests/test_revert_analyze_batch.sh
bash tests/test_archive_obsolete.sh
bash tests/test_task_data_writer_guard.sh
bash tests/test_archive_scan.sh
bash tests/test_resolve_tar_zst.sh
shellcheck .aitask-scripts/lib/archive_utils.sh .aitask-scripts/aitask_migrate_archives.sh .aitask-scripts/aitask_zip_old.sh .aitask-scripts/aitask_revert_analyze.sh
(cd website && python3 check_links.py --build)
```

On the real repo, `./ait migrate-archives --dry-run` and `./ait zip-old
--dry-run` must give identical output before and after the change.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-18T11:07:16Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-21T06:56:13Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-21T14:54:27Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-21T14:59:32Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:d112d771a92fac4b

> **✅ gate:risk_evaluated** run=2026-12-21T14:59:32Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2517_1/risk_evaluated_2026-12-21T14:59:32Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-21T15:00:40Z status=pass attempt=1 type=human
>
> Note: archival:arc_3d5b1808c6f3af5f
