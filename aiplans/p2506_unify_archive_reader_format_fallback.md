---
Task: t2506_unify_archive_reader_format_fallback.md
Base branch: main
Output branch: main
---

# t2506 — One read rule for every bash archive reader

## Context

The bash archive readers follow three different rules when a numbered `.tar.zst`
bundle and its `.tar.gz` twin both exist (and when both legacy `old.tar.zst` and
`old.tar.gz` exist):

| reader | numbered twin `.tar.gz` | legacy archives |
|---|---|---|
| `search_archived_task` (`lib/archive_scan.sh`), `_search_numbered_then_legacy` (`lib/archive_utils.sh`) | read | both |
| `iter_all_archived_files`, `scan_max_task_id` (`archive_scan.sh`), `_search_all_archives` (`archive_utils.sh`) | **skipped** | **first only** (`break`) |
| `resolve_task_file` / `resolve_plan_file` Tier 3 (`lib/task_utils.sh`, via `_find_archive_for_task`) | **skipped** | both |

So a task held only in the `.tar.gz` twin is found by one reader and invisible to
the others. `scan_max_task_id` can then under-count, and that count feeds the
ID-counter resync in `aitask_claim_id.sh`. Twins are not only hypothetical:
`aitask_zip_old.sh` writes a new `.tar.zst` beside an existing `.tar.gz`
without merging it, and `aitask_migrate_archives.sh` without `--delete-old` leaves
both.

**Scope (user-confirmed):** the bash readers and the two doc pages only. The
Python reader (`lib/archive_iter.py`) and the writer defects are recorded as
upstream defects for follow-up tasks.

## The rule (one policy, every reader)

Every reader considers every archive that exists, in this order:

1. numbered `_bD/oldN.tar.zst`, then its `_bD/oldN.tar.gz` twin;
2. legacy `old.tar.zst`, then `old.tar.gz`.

- **Lookups** return the first match in that order (a `.tar.zst` wins over its twin).
- **Iterators** visit both twins, but skip a `.tar.gz` member that its `.tar.zst`
  twin also holds. Each member is reported once, and the `.tar.zst` copy wins.
  This matters because a migration without `--delete-old` leaves two identical
  bundles.

The twin of any `.tar.gz` is `${archive%.tar.gz}.tar.zst`. That works for both
numbered and legacy paths, so one helper covers both cases.

## Implementation

### 1. `lib/archive_utils.sh` — shared helpers

- **New `_all_archive_paths <archived_dir>`.** Prints the existing archives one
  per line: every `_b*/old*.tar.zst`, then every `_b*/old*.tar.gz`, then
  `old.tar.zst`, then `old.tar.gz`. Uses the same globs as today, with `-f`
  checks and no twin skip.
- **New `_archive_members_unique <archive>`.** Lists the archive's members, like
  `_archive_list`. When `<archive>` is a `.tar.gz` and its `.tar.zst` twin
  exists, it drops the members the twin also holds. Two requirements, both
  verified as real failure modes during review:
  - **The two inputs are told apart explicitly, never by `NR==FNR`.** That idiom
    treats the *gzip* listing as the first file whenever the zstd listing is
    empty, which drops every gzip-only member.
  - **Both listings are passed as streams, never through the environment or
    argv.** A single environment string is capped at 128 KiB on Linux
    (`MAX_ARG_STRLEN`), so a large legacy listing fails with E2BIG before awk
    starts. Shape:

    ```bash
    awk 'FILENAME == ARGV[1] { k=$0; while (sub(/^\.\//,"",k)); seen[k]=1; next }
         { k=$0; while (sub(/^\.\//,"",k)); if (!(k in seen)) print }' \
        <(_archive_list "$twin") <(_archive_list "$archive")
    ```

    When the first stream has zero records, no line matches
    `FILENAME == ARGV[1]`, so every gzip line is still printed.
  - **Compare on a normalized key, print the original spelling.** The key is
    the member name with every leading `./` stripped
    (`k=$0; while (sub(/^\.\//,"",k));`). Re-packing can turn `./t150_a.md` into
    `t150_a.md`. The line printed is the gzip member's own spelling, because
    that is the name extraction must use.

  This stays bash-3-safe: no associative arrays, and no temp files.
- **`_search_all_archives`.** Keeps its current, documented scope: numbered
  bundles only. Drop the twin skip, and search each archive through
  `_archive_members_unique | grep -E | head -1`, so a twin reports only members
  that only it holds.
- **`_search_numbered_then_legacy`.** Already follows the rule. Only refresh its
  comment so it names the rule.
- **`_find_archive_for_task`.** Unchanged (Group K tests pin it). Update its
  comment to say it returns *one* bundle path and is not a lookup: lookups go
  through `_search_numbered_then_legacy`.

### 2. `lib/archive_scan.sh`

- **`scan_max_task_id`.** Replace the numbered loop and the legacy loop with one
  loop: `while read archive; … done < <(_all_archive_paths "$archived_dir")`,
  with the same `t[0-9]+` extraction. No twin skip and no `break`. Duplicates
  cannot change a max, so the plain `_archive_list` is enough.
- **`search_archived_task`.** Replace its body after the id parsing with
  `hit=$(_search_numbered_then_legacy "$bucket_id" "$archived_dir" "$pattern")`.
  Then echo `ARCHIVED_TASK_ARCHIVE:$hit`, or `NOT_FOUND`. The output format is
  unchanged. A non-numeric id still falls through to legacy only (the empty
  `archive_path_for_id` result is already handled there), and Test 10 keeps
  stderr clean. This removes the duplicated copy of the lookup.
- **`iter_all_archived_files`.** Iterate `_all_archive_paths` and read members
  via `_archive_members_unique`, keeping the existing `.`, `./` and `*/` entry
  filters.
- **Header comments.** Update them to state the rule once.

### 3. `lib/task_utils.sh` — `resolve_task_file` / `resolve_plan_file` Tier 3

Replace each of the four Tier-3 blocks (the parent and child branches of both
functions) with the same shape:

```bash
local hit="" archive_path="" tar_match=""
hit=$(_search_numbered_then_legacy "<num>" "<ARCHIVED_DIR|ARCHIVED_PLAN_DIR>" "<pattern>") || true
if [[ -n "$hit" ]]; then
    archive_path="${hit%:*}"; tar_match="${hit##*:}"
    _extract_from_archive "$archive_path" "$tar_match"
    files="$_AIT_EXTRACT_RESULT"
fi
```

The member patterns stay exactly as they are today. The split mirrors
`task_archive_bundle` (`${hit%:*}`); member names never contain `:`. Update the
comment above `resolve_task_file` that lists the primitives.

### 4. Tests

- **`tests/test_archive_scan.sh`, new Test 13 (coexisting twins).** Bundle
  paths come from `archive_path_for_id` / the existing `create_numbered_archive`
  helper, never hand-written. IDs 150 and 199 live in `_b0/old1`, not `_b1`
  (an earlier draft got this wrong). Add a small `create_numbered_archive_gz`
  sibling that computes the path the same way and swaps in the `.tar.gz`
  suffix. The fixture has:
  - `_b0/old1.tar.zst` holding `t150_a.md`;
  - `_b0/old1.tar.gz` holding `t150_a.md` (a duplicate) and `t199_gzonly.md`;
  - `old.tar.zst` holding `t10_x.md`;
  - `old.tar.gz` holding `t5000_legacygz.md` and `t10_x.md` (a duplicate).

  Assertions:
  - `scan_max_task_id` returns 5000, so the second legacy archive is read.
  - `search_archived_task 199` resolves to the `.tar.gz` twin.
  - `search_archived_task 150` resolves to the `.tar.zst`.
  - `iter_all_archived_files` reports each of `t150_a`, `t199_gzonly`, `t10_x`
    and `t5000_legacygz` exactly once (count 4), and `t150_a` comes from the
    `.tar.zst`.
- **`tests/test_archive_utils.sh`, extend Group G and Group K.**
  - `_search_all_archives` finds a member that only the `.tar.gz` twin holds,
    and does not report a duplicate member twice.
  - `_all_archive_paths` lists all four archive kinds.
  - `_archive_members_unique` drops the shared members.
  - **Empty-twin case:** the `.tar.zst` twin is a valid tar with **zero
    records**, built from an empty file list
    (`tar -cf - -T /dev/null | zstd -q -o …`). Do not tar an empty directory:
    that lists `./`, and the old `NR==FNR` filter passes it by accident. The test
    first asserts that `_archive_list` of the twin prints nothing, then that
    every gzip member is still listed.
  - **Large-twin case:** the `.tar.zst` twin's listing is over 128 KiB (e.g.
    ~2000 members with long names, generated in the test's temp dir). The gzip
    twin holds one shared member and one gzip-only member. Assert that the
    gzip-only member is listed and the shared one is not. This guards the
    stream-passing requirement.
  - **Spelling case:** the `.tar.zst` is built with `tar -C dir .`, so its
    members read `./t150_a.md`. The `.tar.gz` is built from a file list, so they
    read `t150_a.md`. The shared member is reported once, and a gzip-only member
    keeps its own spelling and extracts with `_extract_from_archive`.
- **`resolve_task_file` / `resolve_plan_file`.** Add a twin case to
  `tests/test_resolve_tar_zst.sh`, following its existing fixture pattern: a
  task (and a plan) held only in the `.tar.gz` twin resolves, and its content
  is extracted. If that file's setup does not fit, add the case to
  `test_archive_utils.sh` by sourcing `task_utils.sh` the way the existing
  resolver tests do.
- **Pre-fix control.** Run each new case against the unmodified libraries first
  and record which assertions fail. The expected failures are the
  scan-max-5000, iterate-count, `_search_all_archives`-gz-only and
  resolve-gz-only assertions. `search_archived_task 199` should already pass,
  since that function already reads the twin.

### 5. Docs (same change, as the task requires)

- **`website/content/docs/development/architecture.md`, "lib/archive_scan.sh".**
  - Replace the three-rules text with the single rule, stated once **as the rule
    of the shell libraries** (`archive_scan.sh`, `archive_utils.sh` and the
    `task_utils.sh` resolvers), and reference it from each function bullet.
  - Drop the "found by one but not the others" paragraph.
  - Also fix the `resolve_task_file` bullet (l.46), which says "a legacy single
    `old.tar.zst` or `old.tar.gz` archive". It must name the shared rule
    instead: the numbered bundle and its `.tar.gz` twin, then `old.tar.zst` and
    `old.tar.gz`. `resolve_plan_file` (l.48) already says "the same places", so
    it follows.
  - Describe the current state only (`documentation_conventions.md`).
- **`website/content/docs/development/task-format.md`, "Archive Storage".**
  Replace "most readers use only the `.tar.zst` one…" with wording **scoped to
  the shell readers**: the `ait` shell lookups and scans read both bundles, the
  `.tar.zst` copy wins for a file held in both, and the same holds for
  `old.tar.zst` / `old.tar.gz`. Do not claim it for every reader, because the
  Python readers keep their current behaviour (a recorded follow-up). Keep the
  relref to architecture for the per-function detail.
- Run `python3 check_links.py --build` (in `website/`).

### 6. Upstream defects to record in Final Implementation Notes (for Step 8b follow-ups)

- `.aitask-scripts/lib/archive_iter.py`: `_numbered_archive_paths` and
  `iter_legacy_archive` still skip the `.tar.gz` twin and the second legacy
  archive, while `find_bundled_markdown_by_id` reads the twin. These are the
  same three rules in Python, across 6 consumers, and
  `sitrep_refresh.py:632` already works around them.
- `.aitask-scripts/aitask_migrate_archives.sh` (`convert_numbered_archive`):
  `--delete-old` deletes a `.tar.gz` whose `.tar.zst` target already exists
  without merging it, so tasks held only in the `.tar.gz` are lost.
- `.aitask-scripts/aitask_zip_old.sh` (`_archive_single_bundle`): it writes the
  `.tar.zst` bundle without merging an existing `.tar.gz` twin, which creates
  twins.
- `.aitask-scripts/aitask_revert_analyze.sh` (~l.445/468): the deep-archive
  lookup reads only the legacy `old.tar.*` and never the numbered bundles.

### Post-phase (risk mitigations)

- **resolver_regression_sweep** (addresses the code-health risk below). After
  steps 1–5:
  - Run every suite that touches the archived-lookup path:
    `test_resolve_tar_zst.sh`, `test_archive_utils.sh`, `test_archive_scan.sh`,
    `test_archive_carryover.sh`, `test_archive_carryover_anchor.sh`,
    `test_archive_folded.sh`, `test_query_files_inflight.sh` and
    `test_query_files_cross_repo.sh`.
  - **Smoke-test the rewritten resolvers directly, on real bundled entries.**
    `aitask_query_files.sh resolve` / `plan-file` only look at active paths, and
    both print `NOT_FOUND` for an archived task, so they never reach Tier 3.
    Source `lib/task_utils.sh` in a `bash -c` from the repo root and call:
    - `resolve_task_file 1504` (a bundled parent in
      `aitasks/archived/_b1/old15.tar.zst`);
    - `resolve_task_file 1505_1` (a bundled child in the same bundle);
    - `resolve_plan_file 899` (a bundled parent plan in
      `aiplans/archived/_b0/old8.tar.zst`);
    - `resolve_plan_file 891_5` (a bundled child plan in the same bundle).

    For each, `cat` the returned file and record a `sha256sum` of the
    **content**, not the temp path, which changes every run. Capture this before
    editing `task_utils.sh` and again after, and require identical digests. Each
    call must have resolved to a temp extraction: its path must not be under
    `aitasks/` or `aiplans/`.
  - Separately, check the public archive lookup:
    `./.aitask-scripts/aitask_query_files.sh archived-task 1505_1` and
    `archived-task 1504` print the same lines before and after.
  - If anything differs, fix it before Step 8.

## Verification

```bash
bash tests/test_archive_scan.sh
bash tests/test_archive_utils.sh
bash tests/test_resolve_tar_zst.sh
bash tests/test_claim_id.sh
bash tests/test_zip_old.sh
bash tests/test_migrate_archives.sh
bash tests/test_query_files_inflight.sh
bash tests/test_archive_carryover.sh
shellcheck .aitask-scripts/lib/archive_scan.sh .aitask-scripts/lib/archive_utils.sh .aitask-scripts/lib/task_utils.sh
(cd website && python3 check_links.py --build)
```

For the resolver smoke checks on the real bundles (before/after content
digests of `resolve_task_file` / `resolve_plan_file`, plus `archived-task`), see
the post-phase above.

Step 9 (Post-Implementation): archive the task and plan per the shared workflow.
The work stays on the current branch (`main`), and commits name their paths only:
the working tree has unrelated changes from other sessions.

## Risk

### Code-health risk: low
- `resolve_task_file` / `resolve_plan_file` are load-bearing (every archived task or plan lookup). Rewriting the four Tier-3 blocks risks a `path:match` split or pattern slip that breaks archived lookups · severity: medium · → mitigation: inline post-phase resolver_regression_sweep

(Reassessed after the inline mitigation: the level was medium before the sweep was added, and is low with it.)

### Goal-achievement risk: low
- None identified.

### Planned mitigations
- timing: post-phase | name: resolver_regression_sweep | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: code-health — Tier-3 resolver rewrite | desc: run all archived-lookup suites plus before/after smoke lookups on the real bundles

## Post-review changes

### Change request 1 (Step 8 review, 2026-12-13)
- **Colon split (blocking):** the plan's note that member names never contain `:` was wrong for hand-named members (`t150_before:after.md`). The resolvers' last-colon split of `path:member` then extracted the wrong name and returned empty files. Resolution, fixed: new `_lookup_numbered_then_legacy` in `lib/archive_utils.sh` sets `_AIT_LOOKUP_ARCHIVE` / `_AIT_LOOKUP_MEMBER` separately. `_search_numbered_then_legacy` is now a wrapper that keeps its printed `path:member` output, and `search_archived_task`'s public output is unchanged. The four resolver Tier-3 blocks and `task_archive_bundle` (same pre-existing `${hit%:*}` split) use the separate values. Tests: Test 16 in `test_resolve_tar_zst.sh` gains colon-named parent and child tasks and plans, plus a `task_archive_bundle` path assertion. All 5 fail against the old split (scratch mutant).
- **Test 13 could not see the numbered `.tar.gz` (follow-up → done here):** the 5000 maximum came from the legacy archive alone. Resolution, fixed: assert `scan_max_task_id` = 199 before the legacy fixtures are created. A scratch mutant that skips numbered `.tar.gz` bundles in `scan_max_task_id` now fails it.
- Re-ran the sweep (14 suites), the resolver smoke check (identical digests) and shellcheck (same findings as HEAD). The doc claims were re-checked against the changed files; they still hold.

## Final Implementation Notes
- **Actual work done:** One archive read rule for every shell reader: each numbered `.tar.zst` and its `.tar.gz` twin, then `old.tar.zst` and `old.tar.gz`. Lookups return the first match; iterators read both twins and skip a `.tar.gz` member the `.tar.zst` twin also holds.
  - `lib/archive_utils.sh` gained `_all_archive_paths`, `_archive_members_unique` (stream-fed awk with a `FILENAME == ARGV[1]` split and a `./`-normalized key; it prints the member's own spelling) and `_lookup_numbered_then_legacy` (sets `_AIT_LOOKUP_ARCHIVE` / `_AIT_LOOKUP_MEMBER`). `_search_numbered_then_legacy` is now a printing wrapper around it. `_search_all_archives` reads twins (numbered bundles only, as before).
  - `lib/archive_scan.sh`: `scan_max_task_id` and `iter_all_archived_files` iterate `_all_archive_paths`; `search_archived_task` delegates to the shared lookup (same output).
  - `lib/task_utils.sh`: the four `resolve_task_file` / `resolve_plan_file` Tier-3 blocks and `task_archive_bundle` use `_lookup_numbered_then_legacy`.
  - Tests: Test 13 in `test_archive_scan.sh`, Group L in `test_archive_utils.sh` (empty, large, spelling and shared twins) and Test 16 in `test_resolve_tar_zst.sh` (twin-only, both copies, colon-named members).
  - Docs: `development/architecture.md` (rule stated once in "lib/archive_scan.sh", resolver bullet aligned) and `development/task-format.md` ("Archive Storage", scoped to the shell libraries).
- **Deviations from plan:** (1) The plan split the joined `path:member` at its last colon; Step 8 review showed a hand-named member containing `:` breaks that. The lookup now returns the two values separately, and `task_archive_bundle` (same pre-existing split) moved to it too. (2) Test 13 also asserts max=199 before the legacy fixtures exist. (3) `_find_archive_for_task` is kept (Group K pins it) but no longer has production callers.
- **Issues encountered:** `lib/task_utils.sh` carries another session's uncommitted `task_push` / `task_data_converge` edits. Only this task's hunks were committed, through a temporary index. Pre-fix controls and mutants (the `NR==FNR` filter, the env-var listing, the last-colon split, skipping numbered `.tar.gz` in scan-max) each fail at least one new assertion.
- **Key decisions:** Scope is the bash readers and docs only (user choice); the Python reader and the writer defects become follow-ups. The iterator dedupe is per member, with the `.tar.zst` copy winning, because a migration without `--delete-old` leaves two identical bundles. Listings never travel through argv or the environment (`MAX_ARG_STRLEN`).
- **Documentation review:** `website/content/docs/development/architecture.md`: level=ok prose=ok reader=not-run(not-beginner) claims=ok. Fixed in review: dropped the mention of private helpers and the `./` comparison detail (contributor-only), made the order statement apply to lookups only, and unified the term "the `.tar.gz` bundle at the same path". `website/content/docs/development/task-format.md`: level=ok prose=ok reader=not-run(not-beginner) claims=ok. Wording scoped to the shared shell libraries, not to every script. No unresolved findings. Three gate-docs pages from another session were excluded from scope by the user.
- **Upstream defects identified:**
  - `.aitask-scripts/lib/archive_iter.py:196-232 — _numbered_archive_paths skips a .tar.gz with a .tar.zst twin and iter_legacy_archive reads only the first legacy archive, while find_bundled_markdown_by_id reads the twin: the same three-rule split in the Python reader (6 consumers; sitrep_refresh.py:632 already works around it)`
  - `.aitask-scripts/aitask_migrate_archives.sh:122-126 — convert_numbered_archive with --delete-old deletes a .tar.gz whose .tar.zst target already exists without merging it, losing tasks held only in the .tar.gz`
  - `.aitask-scripts/aitask_zip_old.sh:223-262 — _archive_single_bundle writes the .tar.zst bundle without merging an existing .tar.gz twin at the same path, creating twins`
  - `.aitask-scripts/aitask_revert_analyze.sh:445-475 — the deep-archive lookup reads only legacy old.tar.zst/old.tar.gz and never the numbered _bN bundles`
