---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: medium
depends: [t2517_1]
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
updated_at: 2026-12-22 09:09
completed_at: 2026-12-22 09:09
archival_id: arc_250ba12291c4ae91
---

## Context

Child 2 of t2517. t2506 gave the **shell** archive readers one twin read rule
(`lib/archive_utils.sh`):

- each numbered `_bD/oldN.tar.zst` is read with its `_bD/oldN.tar.gz` twin, then
  `old.tar.zst`, then `old.tar.gz`;
- lookups return the first match;
- iterators read both twins but skip a gz member whose key (the name with
  leading `./` stripped) the zst twin also holds.

The Python reader `.aitask-scripts/lib/archive_iter.py` still splits three
ways:

- `_numbered_archive_paths` (l.196-207) drops any `.tar.gz` that has a
  `.tar.zst` twin, so gz-only records are invisible;
- `iter_legacy_archive` (l.220-231) reads only the first of `old.tar.zst` and
  `old.tar.gz`;
- `find_bundled_markdown_by_id` already reads twins.

`lib/sitrep_refresh.py` (l.632-636) works around the gap with an extra
gz-twin loop.

Sibling t2517_1 fixes the shell writers. Either child is safe to land alone:
neither changes an output format the other parses.

**Exclusion rule for failed reads:** a zst member hides its gz copy **only when
the zst copy was read in full** (the "delivered" keys). A truncated or
unreadable zst member, or an unreadable zst twin, never hides the gz copy. A
failure therefore yields a duplicate, never a loss, and it is still reported
through `errors`.

## Key Files to Modify

- `.aitask-scripts/lib/archive_iter.py`:
  - new public `twin_of(archive)`;
  - `_member_key`;
  - `exclude` / `delivered` parameters on `_iter_single_archive`, and `exclude`
    on `iter_archive_file`;
  - new public `delivered_member_keys(path, fileobj=None, *, errors=None)`;
  - `_read_bundles(archives, errors)`, which tracks delivered keys per zst;
  - `_numbered_archive_paths`: all zst, then all gz (no twin skip);
  - `iter_legacy_archive`: reads both legacy archives;
  - `iter_numbered_archives`, `iter_all_archived_tar_files` and
    `iter_all_archived_markdown`: moved onto `_read_bundles`;
  - `archived_markdown_sources`: now yields gz twin units;
  - the module docstring states the rule and the boundary. Renamed records
    (same id, different names) are yielded once per filename.
- `.aitask-scripts/lib/trail_discovery.py` `_read_archived_unit` (l.276-327),
  for a bundle unit with a twin:
  - the digest covers the unit's bytes, then `b"\0twin\0"`, then the twin's
    bytes;
  - on a cache miss, the exclusion set comes from `delivered_member_keys(twin)`;
  - a twin open failure other than `FileNotFoundError` → no exclusion, the error
    noted in `unit_errors`, and nothing cached;
  - the result is cached only when `unit_errors` is empty.
- `.aitask-scripts/lib/sitrep_refresh.py`: delete the workaround loop at
  l.632-636. Keep the ranks: loose=1, zst=2, gz=3, legacy=4.
- `website/content/docs/development/task-format.md` ("Archive Storage", around
  l.367): widen "the shared shell libraries' lookups and scans" to cover the
  Python reader too.

## Reference Files for Patterns

- The shell twin: `lib/archive_utils.sh` `_all_archive_paths` and
  `_archive_members_unique`.
- Consumers that already read twins correctly: `lib/relations_store.py`
  (l.443-450) and `lib/relations_consume.py` (l.398-406).
- `lib/trail_discovery_cache.py`: `OWNER_IDENTITY` already hashes the sources
  of `archive_iter` and `trail_discovery`, so old cache entries invalidate
  themselves.

## Implementation Plan

Follow `aiplans/p2517/p2517_2_python_archive_reader_twin_rule.md`. It gives:

- the per-reader expected lists for the new `TestTwinReadRule` in
  `tests/test_archive_iter_consolidated.py`;
- the characterization update: `t200_g.md` is appended to `EXPECTED_ALL` and
  `EXPECTED_NUMBERED` in `tests/test_archive_iter_characterization.py`;
- the trail-discovery red fixture and the unreadable-twin test;
- the sitrep regression;
- the post-phase `trail_cache_twin_mutant`.

## Verification

```bash
python3 -m pytest -q tests/test_archive_iter_consolidated.py tests/test_archive_iter_characterization.py \
  tests/test_trail_discovery.py tests/test_trail_discovery_cache.py tests/test_trail_discovery_sequencing.py \
  tests/test_sitrep_refresh.py tests/test_trail_links.py
bash tests/run_all_python_tests.sh        # read only the final verdict line
(cd website && python3 check_links.py --build)
```

Also on the real repo: with a fresh `AIT_TRAIL_CACHE_DIR` for each run, the
sorted trail owner records must be identical before and after the change.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-21T17:15:30Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-21T20:04:08Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-22T06:58:47Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-22T07:09:29Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:4eb1998ffadcdec0

> **✅ gate:risk_evaluated** run=2026-12-22T07:09:29Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2517_2/risk_evaluated_2026-12-22T07:09:29Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-22T07:11:10Z status=pass attempt=1 type=human
>
> Note: archival:arc_250ba12291c4ae91
