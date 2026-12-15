---
Task: t2502_fix_opencode_models_refresh_and_register_gpt6_3_astra.md
Base branch: main
Output branch: main
---

# t2502: Fix the OpenCode model refresh for opencode 2.x and register GPT-6.3 Astra (OpenCode)

## Context

`.aitask-scripts/aitask_opencode_models.sh` finds models with `opencode models --verbose`
(line 91). opencode v2.5.1 removed that flag, so every refresh, `--dry-run` and `--sync-seed`
dies. t2497 registered GPT-6.3 Astra for Codex only because of this. This task fixes the refresh
first, then registers the OpenCode 6.3 Astra variants and their supersession edges.

**What replaces `--verbose` (checked live on v2.5.1, 2026-12-14):**
- `opencode models --help` lists no flag that adds metadata.
- `~/.cache/opencode/models.json` (models.dev cache) is stale: last written Dec 6, no 6.3 entries.
  It cannot be the source.
- `opencode api model.list --param "location[directory]=$PWD"` (the server's `GET /api/model`,
  operationId `model.list`) returns `{"location":{...},"data":[...]}`. Each entry has
  `providerID`, `id`, `modelID`, `name` and `limit.context`. Of these, the code uses only
  `providerID`, `id`, `name` and `limit.context`.
  - The set `providerID + "/" + id` equals the `opencode models` output exactly (108 ids, `diff`
    empty). Use **`id`, not `modelID`**: for `openai/gpt-6.3-astra-fast`, `id` is
    `gpt-6.3-astra-fast` and `modelID` is `gpt-6.3-astra`.
  - The location param matters. Without it the server uses its own default directory
    (`/home/ddt`), not the project. The old CLI ran in the repo root, so pass `$PWD`.
  - Entries also carry `headers` (a ChatGPT account id) and `settings`. The script must never
    print or persist the raw response.
  - Errors: a bad request exits 1. The OpenAPI document calls this surface "Experimental".
- On OpenCode 1.x, `opencode [project]` takes a positional directory, so a blind
  `opencode api model.list` might launch the TUI. §24 of `aidocs/framework/adding_a_new_codeagent.md`
  says version-dependent argv must probe the binary that will run. So the path is
  **version-gated** on `opencode --version` (prints `opencode v2.5.1`).

**Built on t2342 (landed: `b505c740c`, archived).** The script now takes one registry snapshot
(`REG_SNAPSHOT`, line 387), which the guards, the pre-write merge, the dry run and the
history-rename tuples all read. `move_stats_history` (line 587) moves the aitask-stats history of
cli_id-keyed renames **before** the CAS swap. `render_refresh` (line 732) re-runs both guards
plus `final_rename_message` on every CAS snapshot. t2502 keeps all of this unchanged and only
replaces discovery and adds the review/publish flags. The shared files are clean again (`git
status`), so each path-scoped commit carries only t2502's edits. t2342's
`tests/test_opencode_models_history.sh` joins the regression set.

Work happens on the current branch (`main`, profile `fast`). The shared worktree has many
unrelated edits from other live sessions. Every commit names its paths. **Re-check ownership
before each edit and again before the commit:**
- `git status --short -- <t2502 paths>` must show only files this task changed.
- `git diff -- <path>` must hold only t2502 hunks.
- If another session dirties one of these files meanwhile, stop and coordinate. Never sweep its
  edits into a t2502 commit.

## Implementation steps

### Pre-phase (risk mitigations)

1. [real_api_fixture] Capture a sanitized real `model.list` fixture for step 3's T1:
   `opencode api model.list --param "location[directory]=$PWD" | jq '[.data[] | select(.id|test("^gpt-6\\.3-astra")) | {id, modelID, providerID, name, family, status, limit}]'`.
   This keeps the three 6.3 entries, minus `headers` / `settings` / `variants`. Write the result
   into the test as its canned `data`, then add a planted
   `"headers": {"chatgpt-account-id": "SECRET-ACCOUNT"}` to one entry by hand. Check that the
   capture holds no real account id (`grep -c chatgpt-account-id` = 0 before the planted value
   is added). The test then matches the real response shape (`id` vs `modelID`, the `limit`
   object) instead of a guess.

### 1. `aitask_opencode_models.sh`: version-gated discovery

- **Header comment (lines 1-12):** describe both sources. 2.x uses `opencode api model.list`
  (the server's model list, scoped to the project directory). 1.x uses `opencode models --verbose`.
- **`opencode_major_version`** (new): runs `opencode --version </dev/null 2>/dev/null` and
  prints the major number of the first `[0-9]+\.[0-9]+\.[0-9]+` match (`grep -oE` + `cut`).
  It handles both `opencode v2.5.1` and a bare `1.14.0`. If the output has no version, `die`
  with a message that says the version is unknown and nothing was written. It runs only after
  the existing `command -v opencode` / `jq` checks.
- **One lossless record shape for both paths.** Each discovery path emits a JSON array of
  `{cli_id, name, context}` records (`name` is a string or null; `context` is a number or null).
  No field ever goes through bash word splitting, `read` or TSV. Fields stay JSON values from the
  parser to the registry, so an empty name, or a name with a tab, newline or backslash, survives
  exactly. (A tab-only `IFS` collapses adjacent tabs: an omitted name with context 200000 was
  read back as name `200000` with no context. That was reproduced, so `@tsv` + `read` is
  rejected.)
- **`build_rows`** (new, one jq program) replaces `process_model` and the bash
  `convert_to_model_name`, so the name rule is defined once, in jq `def derive_name`:
  - **Name:** provider = the text before the first `/`, raw = the text after it (both are the
    whole id when it has no `/`, as `${cli_id%%/*}` / `${cli_id#*/}` behave), and every `-` and
    `.` in raw becomes `_`.
  - **Notes:** `"<name> (<floor(context/1000)>k context, <provider> provider)"`, or
    `"<name> (<provider> provider)"` when `context` is null. An empty name keeps today's leading
    space (`" (200k context, openai provider)"`), so the legacy output stays byte-identical.
  - **Row defaults** are unchanged (`status: active`, the zeroed `verified` map).
  - **Moved comments:** the comment block with the example names moves to `derive_name`. The
    comments that name `convert_to_model_name` are updated: the reserved and collision guard
    comments in the script, `tests/test_opencode_models_collision.sh:6`, and
    `aidocs/framework/adding_a_new_codeagent.md:622`.
- **`discover_models_legacy`**: the current `--verbose` block parser, renamed (1.x). For each
  block it emits one record. The two optional fields are extracted **independently**, so a
  malformed one never drops the other. This keeps today's behaviour: `display_name` and
  `context_limit` are read by two separate jq calls, each falling back to empty on its own.
  ```
  jq -c --arg id "$cli_id" '{cli_id: $id,
      name:    (try (.name    | if . == null or . == false then null else tostring end) catch null),
      context: (try (.limit.context | if type == "number" then .
                                      elif type == "string" then (tonumber? // null) else null end) catch null)}'
  ```
  If the block is not valid JSON at all, it emits `{cli_id, name: null, context: null}`, as
  today. All records are combined with `jq -s`. Its `die` message is unchanged.
  Example: `{"name":"Example","limit":"unknown"}` → `Example (openai provider)`, exactly as the
  current script gives (a `.limit.context` index on a string errors in jq, which `try`
  contains).
- **API path:** the per-field extraction uses the same `try … catch null` isolation.
- **`discover_models_api`** (new, 2.x):
  ```bash
  raw=$(opencode api model.list --param "location[directory]=$PWD" </dev/null 2>/dev/null) \
      || die "Failed to run 'opencode api model.list' (OpenCode ${major}.x) — run it by hand to see the error. Nothing was written."
  [[ -n "${raw//[[:space:]]/}" ]] || die "'opencode api model.list' printed nothing. Nothing was written."
  jq -s -c '
      if length != 1 then error("expected one JSON document") else .[0] end
      | if (type == "object" and (.data | type) == "array") then .data else error("no data array") end
      | map(if (.providerID | type) == "string" and (.providerID | length) > 0
                and (.id | type) == "string" and (.id | length) > 0
            then {cli_id: "\(.providerID)/\(.id)",
                  name: (if .name == null then null else (.name | tostring) end),
                  context: (if (.limit.context | type) == "number" then .limit.context else null end)}
            else error("entry without providerID/id") end)' <<< "$raw" \
      || die "Unexpected 'opencode api model.list' output (not one JSON object with a data array, or an entry without providerID/id). Nothing was written."
  ```
  The raw response is never echoed, because it holds account headers. No error message
  includes any output.
- **`discover_models`** dispatches by version (major ≥ 2 → API, else legacy) and pipes the
  records into `build_rows`. It yields the same `discovered` array as today, so the guards,
  `merge_with_existing`, the CAS write and the seed sync do not change, and the t1919 contract
  holds on both paths.
- **Review/publish flags.** These serve step 5 and are parsed with the others; the help text is
  updated. Hashing reuses `artifact_sha256` from `lib/artifact_utils.sh` (openssl / sha256sum /
  shasum, the one place that chooses the platform tool; `aitask_followup_backfill.sh` already
  sources it). Each hash is taken from a **private file copy**: those exact bytes are hashed, and
  where a parse follows, those same bytes are parsed.
  - `--dump-discovery <file>`: after discovery and the empty-discovery guard, write the
    `discovered` rows to `<file>` and exit 0. Nothing else is written, and no snapshot, guard
    or history step runs.
  - `--from-discovery <file>`: copy `<file>` once into a private temp (`DISC_COPY`, removed by
    the EXIT trap), hash `DISC_COPY` → `DISC_SHA`, and parse `DISC_COPY`. opencode is never
    called, so neither the version probe nor `command -v opencode` runs. Validation, else `die`:
    - one non-empty JSON array of objects;
    - `name` / `cli_id` / `notes` / `status` are strings and `verified` is an object;
    - every `name` equals `derive_name(cli_id)`.

    The empty-discovery guard, both identity guards, the history moves and the CAS path then
    run exactly as for live discovery.
  - `--write-receipt <file>`: only with `--dry-run --from-discovery`. It writes one `key=value`
    line per binding and prints the same lines in the report:
    - `discovery=<DISC_SHA>`;
    - `registry_before=<sha of REG_SNAPSHOT | absent>`;
    - `registry_after=<sha of printf '%s\n' "<rendered registry>">`. The rendered bytes come
      from the same render `render_refresh` would swap in (the same `jq --indent 2` sort over
      `merged`); `ait_cas_rewrite` writes the render's stdout, which is `printf '%s\n'`.
    - `sync_seed=<yes|no>`. With `yes`, also
      `seed_before=<sha of a private copy of seed/models_opencode.json | absent>` and
      `seed_after=<sha of printf '%s\n' "<strip(rendered)>">`, the writer's own `printf '%s\n'`
      from `atomic_write.sh:239`.
  - `--receipt <file>`: only on a real run, and only with `--from-discovery`. Unknown, missing or
    duplicate keys → `die`, and so does a `sync_seed` that disagrees with `--sync-seed`.
    **Checks, in this order, each with its own message:**
    1. **Before anything else:** `DISC_SHA == discovery`. Otherwise "the discovery file is not
       the one previewed. Nothing was written."
    2. **Right after `REG_SNAPSHOT` is taken,** before the guards and before
       `move_stats_history`: its sha equals `registry_before`. Otherwise "… changed since the
       preview. Nothing was written (no history was moved); re-run the preview." This is the
       **early refusal**.
    2b. **Pre-write output preflight.** Still before `move_stats_history`, right after the
        existing pre-write `merged=$(merge_with_existing "$discovered" "$REG_SNAPSHOT")`:
        - the rendered registry bytes hash to `registry_after`;
        - with `sync_seed=yes`, `strip(rendered)` hashes to `seed_after`.

        Otherwise "the rendered output differs from the preview (the script or its inputs
        changed). Nothing was written (no history was moved); re-run the preview." So a
        changed writer or renderer is caught **before** any stats rename is recorded. A single
        function, `render_registry_text <merged>` (the `jq --indent 2 '.models |=
        sort_by(.name)'` step), produces the registry text for the dry-run receipt, this
        preflight and `render_refresh`. The three can never disagree about the bytes. The
        preflight is an early exit, and the swap-time check in 3 stays.
    3. **Inside `render_refresh`, after the existing guards and after `final_rename_message`**
       (so its specific rename explanation wins whenever it applies): the CAS snapshot `$1`
       hashes to `registry_before`, and the rendered bytes hash to `registry_after`. Otherwise
       `GUARD_MSG` is set. This is the **late refusal**, and its message depends on
       `MOVED_RENAMES`:
       - **empty** → "… changed since the preview; the registry was not swapped and nothing was
         written. Re-run the preview."
       - **non-empty** → "… changed since the preview; the registry was not swapped. The
         aitask-stats history of these renames was already recorded:", followed by
         `$(earlier_rows_sentence)`, which lists each recorded `old -> new (cli_id)` tuple.
         Then: "Re-run the preview against the current registry and publish it; that refresh
         finishes the recorded renames (aidocs/framework/model_stats_store.md, \"Renames\")."

         It never says "nothing was written". This keeps the H16 distinction.
    4. **Seed** (`sync_seed=yes`):
       - Before staging: `sha(printf '%s\n' "$seed_content") == seed_after`. Otherwise warn
         "seed render differs from the preview — not synced".
       - The write's condition callback, which `ait_atomic_write_text_nofollow_if` runs **after
         staging and immediately before the rename**, becomes `seed_publish_ok`:
         `registry_unchanged` **and** the live seed (hashed through a private copy, `absent`
         when missing) equals `seed_before`. The callback records which one failed in
         `SEED_HOLD` (`registry` | `seed`), so rc 3 gives one of two warnings:
         - `registry`: today's text;
         - `seed`: "seed/models_opencode.json changed since the preview — not replaced; re-run
           the preview (it shows the seed diff again) and publish."
  - **Concurrency wording.** Code comments and step 5 describe these registry and seed
    compares as **optimistic**: compare, then rename, exactly as `registry_cas.sh` documents. A
    writer that lands between the final compare and the rename can still be overwritten. The
    history move and the swap are not atomic either (t2342). Nothing here is described as a
    lock.
  - Incompatible combinations → `die`:
    - `--dump-discovery` with any of `--from-discovery` / `--list` / `--dry-run` /
      `--sync-seed` / receipt flags;
    - `--write-receipt` without `--dry-run`;
    - `--receipt` with `--dry-run`;
    - either receipt flag without `--from-discovery`.
- **`--dry-run` field-level report**, replacing the id/status list. It diffs over the **union**
  of names on both sides, so no row can change unreported. The registry part compares
  `REG_SNAPSHOT` (before) with the rendered registry (after):
  - `[ADD] name (cli_id): notes`
  - `[REMOVE] name (cli_id): notes` — before only. The merge keeps every registry row, so this
    should never appear for the registry. It does appear for the seed, which is regenerated from
    the registry and so drops seed-only rows.
  - `[STATUS] name: active -> unavailable`
  - `[NOTES] name: "old" -> "new"`
  - `[FIELD] name.<key>: old -> new`
  - `[SAME] <n> rows unchanged`

  The `[RENAME]` lines and the totals stay. With `--sync-seed`, a second **seed** section uses
  the same format: the private seed copy (before) vs `strip(rendered)` (after). It says `no
  registry change` / `no seed change` explicitly when a side is unchanged. It is still
  write-free (the receipt file is the only output, and only when asked for).
- **Empty-discovery guard (both paths, fail closed).** Right after `discovered=…` (live or `--from-discovery`)
  and before `--dump-discovery`, `--list`, the snapshot, the guards and any write:
  if `jq 'length'` is `0`, `die` with "OpenCode reported no models (… no connected provider, or
  the listing failed silently). Refusing to mark every row of $METADATA_FILE unavailable. Nothing
  was written."
  - This is reproduced: an empty set run through the current merge turns all 165 rows
    `unavailable`.
  - A blank or empty catalog is never treated as real. The script has no independent way to
    confirm one, so it gets no override flag. If someone really disconnected every provider, the
    rows can be edited by hand.
  - This also covers the legacy path, which today would mark everything unavailable on an empty
    `--verbose` listing.

### 2. Existing tests: stubs answer `--version` as 1.x

`tests/test_opencode_models_merge.sh`, `tests/test_opencode_models_reserved.sh`,
`tests/test_opencode_models_collision.sh` and `tests/test_opencode_models_history.sh` (whose stub is
written with `printf` at line 77): each stub `opencode` gets
`[[ "${1:-}" == --version ]] && { echo "1.14.0"; exit 0; }` as its first line. In the merge test
this line goes before the hook, so the hook still runs exactly once, on the listing call. The
tests keep their `--verbose` listings: they cover the merge and guard rules, which do not depend
on the discovery path, and they now also cover the 1.x legacy path. None of them feeds an empty listing (grep
checked), so the new empty-discovery guard changes none of their outcomes. Update their header
comments (and the `listing` helper comments) to say so: "canned OpenCode 1.x `opencode models --verbose` output".

Each of the four fixtures also copies `lib/artifact_utils.sh`, which the script now sources.

**New cases in `tests/test_opencode_models_history.sh`.** They reuse its `new_project` / `bump` /
`runs` git fixture with a rename (`legacy_foo` → `opencode_foo` for `opencode/foo`):
- **H18 early refusal with a rename.** Preview, write the receipt, then change an unrelated
  registry row and apply. Assert:
  - the exit is non-zero and the message says "Nothing was written (no history was moved)";
  - the registry equals the changed file;
  - the history is **still under `legacy_foo`** (`runs` unchanged), and nothing is under
    `opencode_foo`.
- **H19 late refusal with a rename.** Preview, write the receipt, then apply with an
  `AIT_CAS_BEFORE_SWAP_HOOK` that changes an unrelated row once. The first render passes, the
  compare fails, and the retry render refuses on `registry_before`. Assert:
  - the exit is non-zero;
  - the message names the recorded tuple `legacy_foo -> opencode_foo` and does **not** contain
    "Nothing was written";
  - the registry equals the hooked bytes;
  - the history **was moved** to `opencode_foo`.

  Then re-run preview + apply from the same discovery file: it exits 0, the rename finishes,
  and the history is not doubled (as in H17).
- **H20 output mismatch with a rename.** Preview and write the receipt, then change the receipt's
  `registry_after` (a stand-in for a renderer that changed between preview and apply) and
  apply. Assert:
  - the exit is non-zero, with the output-preflight message ("no history was moved");
  - the registry is byte-identical;
  - the history is still under `legacy_foo`;
  - **the aitask-stats branch tip is unchanged**: `git rev-parse` of the stats ref, local and
    origin, is equal before and after.

  A variant with a mismatched `seed_after` (and `--sync-seed`) gives the same result.


### 3. New test `tests/test_opencode_models_discovery.sh`

Same fixture style as the merge test (throwaway project, real script plus libs, stub
`opencode` on PATH, `OPENCODE_MODELS_SCRIPT` override, `assert_*` from `tests/lib/asserts.sh`).
The stub writes each argv to `argv.log` and acts like v2.5.1: `--version` → `opencode v2.5.1`;
`api model.list …` → `api.json` (exit status from `API_RC`, default 0); `models --verbose` →
`Unrecognized flag: --verbose`, exit 1. The cases:
- **T1 API path:** `data` holds the sanitized real entries from pre-phase real_api_fixture, plus one entry without
  `limit`. Assert:
  - rows `openai_gpt_6_3_astra` / `openai/gpt-6.3-astra` and `openai_gpt_6_3_astra_fast` /
    `openai/gpt-6.3-astra-fast` (the cli_id uses `id`, not `modelID`), and `opencode_gpt_6_3_astra`
    with notes `GPT-6.3 Astra (1050k context, opencode provider)`;
  - the no-limit notes form;
  - the seed is written;
  - the logged argv has `location[directory]=<fixture dir>`;
  - `--verbose` was never called;
  - neither registry nor seed contains the stub's planted header value (`SECRET-ACCOUNT`).
- **T2 t1919 contract on the API path:** an existing row with `usagestats` / `verified` /
  `verifiedstats` for a still-listed model keeps them. A row whose model no longer appears →
  `status: unavailable`, counters kept.
- **Fixture baseline for every failure case:** the fixture starts with a registry *and* a seed.
  Each failure case asserts both files are byte-identical afterwards (`cmp` against copies taken
  before the run), with a non-zero exit.
- **T3 `opencode api` fails** (`API_RC=1`): unchanged files, the message names
  `opencode api model.list`, and `--verbose` is never tried.
- **T4 no `data` array** (`{"_tag":"InvalidRequestError"}`, exit 0), **T5 entry without `id`**,
  **T5b two JSON documents**: unchanged files.
- **T9 blank output** (empty stdout, exit 0), **T10 `{"data":[]}`**, **T11 legacy empty
  `--verbose` listing** (version 1.14.0): unchanged files, and the message says no models were
  reported. Pre-fix, T10/T11 turned every row `unavailable`.
- **T12 lossless fields:**
  - An API entry with **no `name` and `limit.context` 200000** gets notes
    `" (200k context, openai provider)"`, not a name of `200000`.
  - A name containing a tab, a backslash and an embedded newline (`"A\tB\\C\nD"` in the
    JSON) reaches `notes` with exactly those characters (`jq -e` equality on the decoded
    string).
  - A legacy-path block with no name and context 200000 gives the same notes as the API entry
    (parity between the paths).
- **T6 1.x version** (`--version` → `1.14.0` + a verbose listing): uses `models --verbose`, never
  calls `api`, and writes the expected row.
- **T7 version unknown** (`--version` → `dev`): exit is non-zero, both files are unchanged, and
  neither discovery command runs.
- **T8 `--list` on the API path** prints the sorted names and writes nothing.
- **T13 receipt round trip:** run `--dump-discovery`, the `--dry-run --sync-seed
  --write-receipt` preview, and `--receipt --sync-seed`. Assert:
  - the registry and seed hash to the receipt's `registry_after` / `seed_after`;
  - the report has `[ADD]`, `[NOTES]` (an old-notes row) and `[STATUS]` lines, plus a seed
    section;
  - the fixture seed holds a **seed-only row** (in the seed, not the registry). The seed section
    reports it as `[REMOVE]`, and after apply it is gone from the seed, matching `seed_after`.
- **T14 a different valid discovery file:** after the preview, replace the file with (a) a
  different valid row list and (b) the same rows with one `notes` edited. Both still pass row
  validation. Assert:
  - each apply refuses with "not the one previewed";
  - registry and seed are byte-identical.
- **T15 malformed `--from-discovery` file:** empty array, a row with a mis-derived name, and
  non-JSON. Each refuses, and both files stay unchanged.
- **T16 receipt misuse:** an unknown key, `sync_seed` disagreeing with `--sync-seed`, and
  incompatible flag combinations. Each refuses, and both files stay unchanged.
- **T17 seed changed after the preview:** edit the seed between preview and apply. Assert:
  - the registry is published (it hashes to `registry_after`);
  - the seed is **not** replaced (it still holds the edited bytes), and the warning names the
    seed change.

  Then the seed-only retry: the new preview reports `no registry change` and shows the seed
  diff, and applying it publishes the seed.
- **T18 seed changed after staging** (the optimistic window before the rename): this case goes
  in `tests/test_opencode_models_collision.sh`, which already has the `INJECT_AT=stage` mktemp
  wrapper. The injection edits the seed right after the staging temp is created. Assert that
  the seed is not replaced and that the warning is the `seed` one.
- **Pre-fix control:** run this file against the current script with
  `OPENCODE_MODELS_SCRIPT=<copy of HEAD script>`. T1 must fail (the old script calls
  `--verbose`, and the stub rejects it). Record which assertions fail.

### 4. Docs

- `aidocs/framework/adding_a_new_codeagent.md` §24 table, "Model discovery and id format" row:
  `aitask_opencode_models.sh` is version-gated. 2.x uses `opencode api model.list` (an
  experimental server surface, scoped with `location[directory]`, cli_id = `providerID/id`).
  1.x uses `opencode models --verbose`. Also check §2c / §3 text near line 622 for any
  `--verbose` mention and update it the same way.
- `aidocs/framework/model_reference_locations.md:84` cites a line number in the script. Update
  it if the comment moves.
- Website `website/content/docs/installation/updating-model-lists.md`, "OpenCode-only quick
  path":
  - add the reviewed refresh: capture with `--dump-discovery`, preview with `--from-discovery
    --dry-run [--sync-seed] --write-receipt`, publish with `--from-discovery --receipt`;
  - note that an empty discovery is refused.

  Follow the doc conventions: current state only, no history. Then run
  `python3 check_links.py --build` (in `website/`).
- `aidocs/framework/model_stats_store.md`, "Renames": one sentence that a receipt-refused swap
  after recorded moves is finished by the next published refresh. That is the same rule the
  section already states for interrupted runs.

### 5. Refresh (registration): review one discovery, then publish exactly what was reviewed

Discovery runs **once**. Publication goes only through the script's guarded path:
- `REG_SNAPSHOT`;
- the guards;
- `move_stats_history`;
- `ait_cas_rewrite` → `render_refresh`;
- the condition-checked seed write.

The receipt binds the published bytes to the reviewed ones. All compares are optimistic
(compare, then rename). See the concurrency note in step 1.

1. **Capture.** From the repo root, so `location[directory]` is the project:
   `bash .aitask-scripts/aitask_opencode_models.sh --dump-discovery $S/refresh/discovered.json`.
2. **Preview.** Run
   `… --from-discovery $S/refresh/discovered.json --dry-run --sync-seed --write-receipt $S/refresh/receipt.txt`.
   Show the user the full registry report, the full seed report, the `[RENAME]` lines and the
   receipt lines, then ask with `AskUserQuestion`: publish exactly this, or stop.
3. **Apply.** Run
   `… --from-discovery $S/refresh/discovered.json --receipt $S/refresh/receipt.txt --sync-seed`.
4. **Recovery:**
   - **Discovery mismatch, or early refusal:** nothing was written and no history was moved.
     Re-run step 2 with the same discovery file and ask again.
   - **Late refusal:** the registry was not swapped. If the message lists recorded history
     tuples, those moves are kept on the aitask-stats branch. Re-run step 2. The new preview's
     `[RENAME]` lines still show them, because the registry still implies them, and publishing
     that preview finishes them. Report the recorded tuples to the user either way.
   - **Registry published, seed held** (`seed` or `registry` hold, or a render mismatch): the
     seed lags the registry until it is fixed, and this step does not finish until both match.
     Re-run step 2 with the same discovery file, then route on the registry report:
     - **`no registry change`** → a seed-only approval. Show the seed diff again, against the
       current seed, ask, and apply with the new receipt.
     - **Any registry delta** (a concurrent writer changed the registry after this run published
       it) → a **full fresh review**. Show both the registry and seed reports, ask exactly as in
       step 2, and apply with the new receipt. A registry delta is never applied under a
       seed-only approval.
5. **Post-checks:**
   - The three 6.3 names are `active` in both files, and the two files hold the same set of
     names.
   - The registry and seed hash to the receipt's `registry_after` / `seed_after`.
   - The seed equals `jq -f model_stats_strip.jq` of the registry.

### 6. Supersession edges

Re-check for a 6.3 `-ultrafast` / `-flex` id. Run `--dry-run` first, then record each edge:
```bash
./.aitask-scripts/aitask_add_model.sh record-supersession --agent opencode --old openai_gpt_6_2_astra      --new openai_gpt_6_3_astra
./.aitask-scripts/aitask_add_model.sh record-supersession --agent opencode --old openai_gpt_6_2_astra_fast --new openai_gpt_6_3_astra_fast
./.aitask-scripts/aitask_add_model.sh record-supersession --agent opencode --old opencode_gpt_6_2_astra    --new opencode_gpt_6_3_astra
```
Add the `_ultrafast` edge only if a 6.3 ultrafast id has appeared. Expect a `RECORDED:` line
for each edge.

## Verification

- `bash tests/test_opencode_models_discovery.sh`, plus the existing
  `tests/test_opencode_models_{merge,reserved,collision,history}.sh`: all pass. The pre-fix control from
  step 3 fails as expected.
- `shellcheck .aitask-scripts/aitask_opencode_models.sh tests/test_opencode_models_discovery.sh`.
- **Legacy-path differential:** run the HEAD script and the new script (stub version `1.14.0`)
  with `--list`, and with a full refresh, over one `--verbose` listing. The listing has mixed ids
  (`-`, `.`, uppercase, a `/` inside the id, a block with no name, a block with invalid JSON,
  a valid block with a malformed limit `{"name":"Example","limit":"unknown"}`, and a numeric-string
  context).
  The name lists and the rendered registries must be byte-identical. This proves the jq
  `derive_name` / `build_rows` rewrite matches the bash rules it replaces.
- **Live:** the step-5 preview's active cli_id set equals `opencode models | sort` (108 ids).
- `jq . .aitask-scripts/lib/model_supersessions.json` parses. Name-set parity holds between
  seed and metadata.
- **Upgrade report:** in a scratch project, write `codeagent_config.json` with defaults
  pick=`opencode/openai_gpt_6_2_astra`, explain=`opencode/opencode_gpt_6_2_astra` and
  batch-review=`opencode/openai_gpt_6_astra_fast`, plus a copy of the updated
  `models_opencode.json`. Then run
  `python3 .aitask-scripts/aitask_model_supersession.py check --root <dir> --porcelain`.
  Expect an `OFFER:` to the matching 6.3 name for each default, including the chained
  `6_astra_fast → 6_3_astra_fast`.
  - **Negative control:** a registry copy without the 6.3 rows must offer no 6.3 target, and
    `6_astra_fast` must stop at `6_2_astra_fast`.
- `git diff --stat` touches only the intended files.

## Commits

- Code: `git commit -m "bug: Discover OpenCode 2.x models through the server model list and register GPT-6.3 Astra (t2502)" -- .aitask-scripts/aitask_opencode_models.sh tests/test_opencode_models_discovery.sh tests/test_opencode_models_merge.sh tests/test_opencode_models_reserved.sh tests/test_opencode_models_collision.sh tests/test_opencode_models_history.sh seed/models_opencode.json .aitask-scripts/lib/model_supersessions.json aidocs/framework/adding_a_new_codeagent.md aidocs/framework/model_stats_store.md website/content/docs/installation/updating-model-lists.md [aidocs/framework/model_reference_locations.md]`
- Task data: `./.aitask-scripts/aitask_task_commit.sh -m "ait: Refresh OpenCode models, add GPT-6.3 Astra (t2502)" aitasks/metadata/models_opencode.json`
- Then Step 9 (Post-Implementation): archival through the shared workflow.

## Risk

### Code-health risk: medium
- The receipt adds new state to a concurrency-sensitive writer: a second refusal point inside
  `render_refresh`, and a seed condition callback with two hold reasons. A wrong message or check
  order could misreport recorded history moves, or let a seed edited after the review be replaced.
  Coverage:
  - H18 / H19 / H20 pin the early, late and output-mismatch refusals with a real rename (H20 also checks the stats tip is unchanged);
  - T17 / T18 pin the seed hold before and after staging;
  - T14 pins that the applied discovery file is the reviewed one;
  - every existing CAS, guard and history test stays in the regression set.

  · severity: medium · → mitigation: none (covered by T13–T18, H18–H20 and the existing suites)
- Building names and notes moves from bash (`convert_to_model_name` / `process_model`) into one jq
  program shared by both paths. A slip would rename rows, which matters because the rows and the
  aitask-stats history are keyed by name. The existing merge, collision and reserved tests pin
  names and the exact notes strings, and the legacy-path differential in Verification compares
  the output byte for byte with the HEAD script. · severity: low · → mitigation: none (covered by the differential and existing assertions)
- The empty-discovery guard changes legacy behaviour on purpose: an empty `--verbose` listing now
  stops the run instead of marking every row unavailable. This is the fail-closed direction, and
  T11 pins it. · severity: low · → mitigation: none

### Goal-achievement risk: medium
- opencode's OpenAPI document marks `GET /api/model` as "Experimental", so a later 2.x release may
  change its shape. The plan fails closed (nothing written, the error names the command), but the
  refresh would break again. · severity: medium · → mitigation: none (fail-closed by design; the dependency is documented in §24 by step 4)
- The test's canned API JSON could drift from the real response shape (for example `id` vs
  `modelID`). Then tests pass while live discovery is wrong. · severity: low (residual — addressed by inline pre-phase real_api_fixture) · → mitigation: inline pre-phase real_api_fixture

### Planned mitigations
- timing: pre-phase | name: real_api_fixture | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: test canned API JSON drifting from the real model.list shape | desc: capture a sanitized real opencode v2.5.1 model.list response (6.3 Astra entries, headers/settings stripped) as the discovery test's canned data

## Post-Review Changes

### Change Request 1 (2026-12-15 08:00)
- **Requested by user:** four review concerns (receipt/dump output aliasing, seed-callback ordering, a `--sync-seed` receipt without `seed/`, null-vs-absent in the field report), each verified before editing.
- **Resolutions (each item verified, all four valid):**
  1. **Output aliasing — fixed.** `refuse_output_alias` refuses a `--write-receipt` path aliasing the registry, seed or `--from-discovery` file, and a `--dump-discovery` path aliasing the registry or seed. It catches the same inode (`-ef`: hard links, symlink targets), the same physically resolved path (`..`, symlinked dirs, an absent seed path), and output paths that are a symlink, a directory, or in a missing directory. It runs before anything is written. Covered by discovery T19 (16 refusal routes, discovery file byte-checked).
  2. **Seed callback order — fixed.** `seed_publish_ok` now hashes the live seed first and compares the registry last, so the hash work never sits between the registry compare and the rename. Covered by collision T19 (a new `cp`-wrapper injection point `INJECT_AT=seedcheck`); a mutant with the old order exits 0 and installs the stale seed, as reported.
  3. **Reviewed seed without `seed/` — fixed.** `--write-receipt` / `--receipt` with `--sync-seed` refuse up front when `seed/` is missing (no receipt written, nothing published); a `seed/` that disappears mid-publish marks the publication incomplete (non-zero). Unreviewed `--sync-seed` keeps its warn-and-exit-0 behaviour. Covered by discovery T20.
  4. **Null vs absent — fixed.** `field_report` compares key presence and value and prints `(absent)` for a missing key (also for status/notes). Covered by discovery T21.
- **Changed files:** `.aitask-scripts/aitask_opencode_models.sh`, `tests/test_opencode_models_discovery.sh`, `tests/test_opencode_models_collision.sh`, `aidocs/framework/model_reference_locations.md` (line reference 173 → 226).
- **Verification:** all five suites pass (222 + 35 + 23 + 86 + 138); a combined mutant reverting fixes 1, 3 and 4 fails T19/T20/T21 (38 assertions); shellcheck clean. The published registry/seed are unaffected (none of the fixes changes the rendered bytes).

### Change Request 2 (2026-12-15 08:40)
- **Requested by user:** two review concerns: the output paths are still written with direct redirects after a check that can be raced; the seed check hashes a private copy but never compares the live seed with it again. Both verified before editing.
- **Resolutions (both valid):**
  1. **Late output-path swap — fixed.** `--dump-discovery` and `--write-receipt` now publish through `ait_atomic_write_text_nofollow_if` (`write_output`): the content is staged beside the destination, and `output_alias_check` (the same predicate as the startup check, now non-dying with `ALIAS_REASON`) re-runs after staging and immediately before the rename. The rename never writes through a link. Covered by discovery T22: the path is swapped after the startup check (during discovery via a stub hook, or while the preview renders the seed via a `jq` wrapper hook) for a symlink to the registry, a directory swapped for the metadata dir, or a hard link to the seed. A mutant using the old direct redirect fails T22 (11 assertions) and nothing else, so the writer's bytes equal the old redirect's.
  2. **Seed replaced while its copy is hashed — fixed.** `seed_publish_ok` keeps the verified copy. After the hash matches the receipt, the final compares run back to back right before the rename: first the live seed against that copy (`cmp`, or still absent when the receipt says `absent`), then the registry. Covered by collision T20 (the `cp` wrapper's new `seedcopied` point replaces the live seed after the copy); collision T19 still covers a registry update during validation. A mutant without the live compare exits 0 and overwrites the edit, as reported.
- **Changed files:** `.aitask-scripts/aitask_opencode_models.sh`, `tests/test_opencode_models_discovery.sh`, `tests/test_opencode_models_collision.sh`, `aidocs/framework/model_reference_locations.md` (line reference 226 → 266).
- **Verification:** all five suites pass (238 + 35 + 23 + 90 + 138); shellcheck clean; no temp-file leaks under the TMPDIR guard.

### Change Request 3 (2026-12-15 09:20)
- **Requested by user:** the output writer resolves the destination directory physically before staging and renames to that path, but `write_output`'s check validated the original pathname, so a link swapped between staging and the check could send the rename to the registry. Verified before editing (valid).
- **Resolution — fixed.**
  - `write_output` resolves the destination once (`OUTPUT_PHYS`, physical directory) and checks it.
  - It passes that physical path to the writer.
  - The writer's last-moment check `output_publish_check` validates the exact pathname the rename uses. `lib/atomic_write.sh` now exposes it to the check as `AIT_ATOMIC_DEST`, a backward-compatible addition documented in the `_if` header and in `aidocs/framework/shell_conventions.md`. The pathname must equal `OUTPUT_PHYS`, must still resolve to itself (no directory on it became a link) and must alias no protected path.
  - Covered by discovery T23. New `mv` / `mktemp` wrapper hooks swap the path at the writer's probe (before it resolves) and restore it right after staging (before its check):
    - (a) the linked output directory: the write lands at the destination resolved up front;
    - (b) a directory on the path swapped for a link: refused, with no temp left behind.
  - The previous round's `write_output` fails T23 and replaces the registry, as reported. Resolving once without `AIT_ATOMIC_DEST` would still miss (b).
- **Changed files:** `.aitask-scripts/aitask_opencode_models.sh`, `.aitask-scripts/lib/atomic_write.sh`, `tests/test_opencode_models_discovery.sh`, `aidocs/framework/shell_conventions.md`, `aidocs/framework/model_reference_locations.md` (line reference 266 → 291).
- **Verification:**
  - all five opencode suites pass (249 + 35 + 23 + 90 + 138);
  - `tests/test_atomic_write_sh.sh` and `tests/test_atomic_task_file_writes.sh` pass;
  - shellcheck clean.

## Final Implementation Notes
- **Actual work done:**
  - `aitask_opencode_models.sh` discovers models through a version-gated command: on OpenCode 2.x `opencode api model.list --param location[directory]=$PWD` (cli_id = `providerID/id`), on 1.x `models --verbose`.
    - Both feed one lossless `{cli_id, name, context}` record shape. One jq `derive_name` / `build_rows` replaces `convert_to_model_name` / `process_model`.
    - The legacy path is byte-identical to HEAD on a mixed differential listing (odd ids, missing name, invalid JSON, malformed limit, numeric-string context).
    - An empty discovery is refused on both paths.
  - Reviewed refresh: `--dump-discovery`, `--from-discovery`, and `--write-receipt` / `--receipt`. The receipt is checked at these points:
    - the discovery bytes;
    - early refusal on a changed registry, before any history move;
    - an output preflight before history moves;
    - a late refusal inside `render_refresh` that names the recorded rename tuples;
    - a seed render check, then the seed write's last-moment callback.
  - `--dry-run` is a field-level report over the union of names, with an optional seed section.
  - The live refresh was published through the receipt path after your approval:
    - 177 rows (108 active); the 3 GPT-6.3 Astra rows are active in both files;
    - the registry and seed hash to the receipt values; the seed equals strip(registry); name parity holds; the active set equals `opencode models` (108).
  - Supersession edges recorded:
    - `openai_gpt_6_2_astra` → `openai_gpt_6_3_astra`;
    - `openai_gpt_6_2_astra_fast` → `openai_gpt_6_3_astra_fast`;
    - `opencode_gpt_6_2_astra` → `opencode_gpt_6_3_astra`.

    No 6.3 ultrafast or flex ids exist. The upgrade check offers all three 6.3 targets, including the chain `6_astra_fast` → `6_3_astra_fast`. The negative control (a registry without the 6.3 rows) stops at `6_2_astra_fast`.
- **Deviations from plan:**
  - The new history cases are numbered H19–H21, because H18 already existed.
  - A reviewed publish whose seed is held exits non-zero ("registry published, seed not"), so the seed-only retry route is explicit.
  - The website example shows the reviewed path without `--sync-seed` and explains adding it to both the preview and the publish, because the seed copy exists only in the framework repository. The page gained `depth: [intermediate]`.
  - Three post-review change requests hardened the output and seed writers (see Post-Review Changes). That added `refuse_output_alias` / `write_output` / `output_publish_check`, a backward-compatible `AIT_ATOMIC_DEST` exposure in `lib/atomic_write.sh` (documented in `shell_conventions.md`), the seed-first callback with a live-seed compare, the `seed/` precondition, and presence-aware field diffs.
- **Issues encountered:**
  - The unquoted test-stub heredocs expanded `${1:-}` at write time; fixed by escaping it.
  - A first attempt at the new history cases reused `$T/h18`, which was already taken.
  - The `model_reference_locations.md` line reference moved three times as the script grew (now 291).
- **Key decisions:**
  - An empty discovery has no override.
  - The raw `model.list` response, which carries account headers, is never printed or persisted. A test plants a header and checks that it is absent from every output.
  - Hashes reuse `artifact_sha256`, and every hash is taken from a private copy.
  - All compare-then-rename checks are documented as optimistic, never as locks.
- **Documentation review:**
  - `website/content/docs/installation/updating-model-lists.md`: level=ok, prose=ok, reader=not-run(not-beginner), claims=ok. Prose fixes this task made: "the discovery" became "the captured file", precise refusal wording, and an explicit `--sync-seed` pairing.
  - `aidocs/framework/adding_a_new_codeagent.md`, `model_reference_locations.md`, `model_stats_store.md` and `shell_conventions.md`: level=findings:1, prose=ok, reader=not-run(untagged), claims=ok. The one finding, "no depth field", is left as is: aidocs/ holds contributor-only design docs outside the site's reader-level model, and 240 of 241 aidocs pages set none.
  - No pages were deleted or renamed.
- **Upstream defects identified:**
  - `.aitask-scripts/aitask_opencode_models.sh:1285-1288` — the CAS-exhaustion and CAS-failure messages after `move_stats_history` say "Nothing was written" even when `MOVED_RENAMES` is non-empty (aitask-stats history already moved). Only the guard path (`GUARD_MSG` / `final_rename_message`) distinguishes this case (pre-existing from t2342).
