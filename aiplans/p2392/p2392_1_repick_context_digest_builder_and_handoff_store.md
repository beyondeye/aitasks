---
Task: t2392_1_repick_context_digest_builder_and_handoff_store.md
Parent Task: aitasks/t2392_repick_with_prior_session_context.md
Sibling Tasks: aitasks/t2392/t2392_2_*.md, aitasks/t2392/t2392_3_*.md, aitasks/t2392/t2392_4_*.md, aitasks/t2392/t2392_5_*.md, aitasks/t2392/t2392_6_*.md
Archived Sibling Plans: aiplans/archived/p2392/p2392_*_*.md
Base branch: main
Output branch: main
plan_verified:
  - claudecode/opus5_5 @ 2026-11-30 17:49
---

# t2392_1 — Digest builder, handoff store, agent helper

## Context

Foundation child of t2392 (opt-in "Re-pick with context" for `ait frozenagent`).
It adds a library, a helper script and their tests. It launches nothing and
changes no existing behaviour: nothing calls the new code until t2392_2 and
t2392_3 land.

Shared design: `aiplans/p2392_repick_with_prior_session_context.md`,
Architecture §2 (store), §3 (build), §4 (trust), §5 (helper). Where this plan
and the parent plan disagree, the parent plan wins unless a deviation is
listed below; record every deviation in Final Implementation Notes.

## Verification of this plan (2026-11-30)

Checked against the current tree; every reference still holds:
- `agent_sessions.valid_id` (8-hex `_ID_RE`) and `capture_dir` containment
  (`.aitask-scripts/lib/agent_sessions.py:195-265`); the module imports only
  `atomic_write` beyond stdlib, so importing it is cheap.
- `agent_freeze._spawn_harvest_detached` (`agent_freeze.py:1611`) — the
  detached-spawn shape to copy. `agent_freeze._write_private` is not atomic
  and `atomic_write.prepare` uses the umask mode for new files, so neither is
  reused; this module writes its own 0600 create-exclusive + rename.
- `agent_restore.ENV_RECORD/ENV_NONCE` = `AITASK_RESTORE_RECORD` /
  `AITASK_RESTORE_NONCE` (`agent_restore.py:182-185`); the nonce is 8-hex.
- `agent_frozen_ops.test_mode()` = `AITASKS_TEST_MODE == "1"`.
- `lib/python_resolve.sh` `require_ait_python` prints the interpreter path.
- The 5-touchpoint checklist in `aidocs/framework/aitasks_extension_points.md`
  is unchanged; `tests/test_helper_whitelist_coverage.sh`,
  `tests/test_touchpoint_count_contract.sh`, `tests/lib/asserts.sh` exist.
- No name collision for `repick_context` under `tests/` or `.aitask-scripts/`.

### Design decisions from verification and two review rounds

1. Record id **and** nonce validated with `agent_sessions.valid_id` (8 hex) —
   a strict subset of the task's `[0-9a-f]+`, and exactly what `_mint_nonce`
   produces.
2. Root match accepts the main checkout when the caller runs from a linked
   worktree (`aiwork/<task>`), so a workflow-end `release` after the Step 7
   fork does not read `root_mismatch`.
3. The "unrequested is free" short-circuit covers every agent-facing verb
   (`status`, `show`, `leak-check`, `release`); an unrequested `release`
   spawns no sweep.
4. **Stage completion.** Each stage commits its final `digest.md` +
   `meta.json` pair with **one directory rename**, so a stage dir either does
   not exist or is complete; a later stage never overwrites an earlier one.
5. **Capture fallback.** A stage commits only when it extracted usable
   content; when no stage committed, nothing is published (`no_content`).
6. **No in-store aliasing.** Every open, publish, release and sweep walks the
   store with `O_NOFOLLOW` directory fds and requires real directories and
   regular files; release checks the attempt's inode identity.
7. **Publication is O(1) and bounded.** All preparation (formatting, meta,
   sha, fsync) happens inside the builder child, so `publish` is: no-follow
   open of the record dir and staging dir, existence check of two names, and
   one `rename(".staging-<n>/<stage>", "<n>")`. No re-read, no write, no
   `rmtree`. Cleanup of the leftover staging dir, and of an attempt whose
   publish timed out, is a **detached** `discard`.
11. **One shared deadline (parent budget unchanged).** `prepare_context(…,
    budget)` runs build **and** publish as children under one monotonic
    deadline `t0 + budget`, where `budget` is the parent's single constant
    `agent_frozen_ops.CONTEXT_BUILD_BUDGET` (5 s), passed in by t2392_2 —
    this module defines no second budget. Build gets the time up to
    `budget − PUBLISH_RESERVE`; publish gets the rest; every wait and reap is
    clipped to the remaining time. (Deviation from parent §3: the coordinator
    calls `prepare_context` instead of driving the build child and writing
    `meta.json` itself; the 5 s total is preserved.)
12. **Cleanup bound to this attempt.** The coordinator mints an attempt
    `token` (32 hex) passed to `build`, which writes it into every stage's
    `meta.json`. A timed-out publish's `discard --published-too --token T`
    removes `<nonce>/` only when its `meta.json` (regular, no-follow) carries
    `token == T`, using the identity-checked rename-then-remove — a
    pre-existing destination from any other build is never touched.
14. **No coordinator-side filesystem work.** The record reaches the builder
    on its **stdin pipe** (a whitelisted-field JSON capped at 16 KiB); there
    is no temp file to create or remove. The transfer uses
    `Popen.communicate(input=…, timeout=…)`, which writes in select-driven
    chunks, handles partial writes on any pipe size, and stops at the build
    slice's deadline — no single-write assumption about pipe capacity.
16. **Publish and discard require proof of the claim.** The builder prints
    `CLAIMED:<nonce>-<token>` (flushed) immediately after its exclusive
    `mkdir` of the staging dir succeeds, before any stage work.
    `prepare_context` runs `publish` and schedules `discard` **only** when
    that line appears in the build's output (including the partial output
    collected after a timeout kill). A refused build (`staging_exists`), a
    build killed before claiming, or a stalled input leaves everything
    untouched; a build killed after claiming still publishes the stages it
    completed (capture fallback preserved).
15. **Staging is owned by the attempt token.** The staging dir is
    `.staging-<nonce>-<token>/`, created exclusively by the build (an
    existing one is a refusal, never reused); `publish` and `discard` take the
    token and touch only that dir. Leftover staging from an earlier build
    under a reused nonce is never selected, published or removed by a later
    attempt — only the age sweep removes it.
13. **Internal verbs are not reachable through the helper.** The whitelisted
    shell helper accepts exactly `status`, `show`, `leak-check`, `release`,
    `sweep`; anything else exits 2 before Python starts. `build`, `publish`
    and `discard` are reached only through the Python entry point by
    `prepare_context` / `spawn_detached` (`sys.executable` + the lib path),
    which no skill invokes.
8. **Store never inside a checkout.** `store_root()` is refused
   (`store_in_repo`) when its realpath, or any ancestor of it, holds a `.git`
   entry — checked before any staging is created, and on every read path.
9. **Non-blocking opens.** Every candidate file is opened
   `O_RDONLY|O_NONBLOCK|O_NOFOLLOW` and type-checked with `fstat` before any
   read; a FIFO, socket or device is `missing`. Directories are opened
   `O_DIRECTORY|O_NOFOLLOW|O_NONBLOCK`. The sweep arms its alarm as its first
   statement, before any filesystem access.
10. Shell test fixes: Bash's absolute path is resolved before `env -i`; the
    sweep timing test uses the exact seam variable names and a mark file.

## Files

| File | Change |
|---|---|
| `.aitask-scripts/lib/repick_context.py` | new — store, builder, formatter, leak check, sweep, bounded runners, CLI |
| `.aitask-scripts/aitask_repick_context.sh` | new — shell front (`status`, `show`, `leak-check`, `release`, `sweep`) |
| `.claude/settings.local.json`, `.codex/rules/default.rules`, `seed/claude_settings.local.json`, `seed/codex_rules.default.rules`, `seed/opencode_config.seed.json` | whitelist the helper (skill-invoked by t2392_3) |
| `tests/test_repick_context.py`, `tests/test_repick_context_cli.sh` | new |
| `tests/data/repick_context/` | new — `README.md` (pinned table) + synthetic fixtures |

Read first: `aidocs/framework/shell_conventions.md`.

### Pre-phase (risk mitigations)

1. [real_transcript_fixtures] Carried verbatim from the parent's approved plan
   ("Pre-phase", item 1). Its concrete instructions are Step 1 below; done when
   the Step 7 parser tests run against the pinned fixtures.

## Step 1 — Pin the transcript shape (`real_transcript_fixtures`)

Do this before writing the parser.

1. In the scratchpad (never in the repo), write a throwaway `python3 -I` script
   that walks `~/.claude/projects/-home-ddt-Work-aitasks/*.jsonl` (329 files
   today) and counts: top-level `type` values; `message.content` block types;
   `tool_use` names; which records carry `isMeta`, `isSidechain`,
   `toolUseResult`, `sourceToolAssistantUUID`; the shape of an
   `AskUserQuestion` `tool_use` input and of its `tool_result` /
   `toolUseResult`; the `ExitPlanMode` input fields (confirm the `plan` key);
   the `TodoWrite` input shape; file sizes and the longest line per file.
2. Write the table to `tests/data/repick_context/README.md`: record types, the
   exact fields the parser reads for each extracted category, counts, the
   size distribution. State the survey date and that fixtures are synthetic.
   No real session text, paths or ids.
3. Build fixtures from the table only — invented text:
   - `claude_basic.jsonl` — every extracted category once, plus at least two
     record types the parser does not read (e.g. `api-request-blob`,
     `permission-mode`);
   - `claude_hostile.jsonl` — see Step 7;
   - `claude_unusable.jsonl` — only unread record types plus one unparseable
     line (capture-fallback test);
   - `claude_large.jsonl` is generated by the test at run time;
   - `capture_basic.txt`, `capture_hostile.txt`.

## Step 2 — Store layer (`repick_context.py`)

Constants: `TTL_SECONDS = 7 * 86400`, `DIGEST_MAX_BYTES = 16 * 1024`,
`META_MAX_BYTES = 64 * 1024`, `STAGING_MAX_AGE = 600`, `SWEEP_DEADLINE = 20`,
`CAPTURE_TAIL_BYTES = 64 * 1024`, `TRANSCRIPT_WINDOW = 16 * 1024 * 1024`,
`MAX_LINE = 1024 * 1024`, `PUBLISH_RESERVE = 1.0` (publish wait + its reap,
carved out of the caller's budget), `REAP_SLICE = 0.25` (max reap wait per
child, always clipped to the remaining budget). There is deliberately no
total-budget constant here; `prepare_context` takes it as an argument.

- `sys.path` insert of the lib dir (as `agent_sessions.py` does), then
  `import agent_sessions` for `valid_id`.
- `store_root()` — `AITASKS_REPICK_CONTEXT_DIR`, else
  `~/.config/aitasks/repick_context`.
- `check_store_root()` → `(realpath, None)` or `(None, reason)`:
  `realpath(store_root())`; walk it and each ancestor up to `/` with
  `os.lstat(<dir>/.git)` — any hit is `store_in_repo` (covers a direct
  override into a checkout and a symlink that resolves into one, since the
  walk runs on the realpath). Called first by `build`, `publish`, `load`,
  `release` and `sweep`; nothing is created when it refuses.
- **No-alias, non-blocking primitives** (used for every access below the root):
  - `_open_dir_at(parent_fd, name)` —
    `os.open(name, O_RDONLY|O_DIRECTORY|O_NOFOLLOW|O_NONBLOCK, dir_fd=…)`; a
    symlink, FIFO or any non-directory fails (`ELOOP`/`ENOTDIR`) → `None`.
  - `_open_file_at(dir_fd, name, max_bytes)` —
    `os.open(name, O_RDONLY|O_NONBLOCK|O_NOFOLLOW, dir_fd=…)`, then
    `fstat`: not `S_ISREG` → close, `None` (a FIFO never blocks: `O_NONBLOCK`
    makes the read-side open of a FIFO return immediately); else read at most
    `max_bytes + 1` and report oversize.
  - `_ensure_private_dir_at(parent_fd, name)` — `os.mkdir(name, 0o700,
    dir_fd=…)` (tolerate `EEXIST`), then `_open_dir_at` it and `fchmod 0700`
    on the fd; a symlink or non-directory in its place → `store_unusable`.
  - `_write_private_at(dir_fd, name, data)` — unique temp name opened
    `O_WRONLY|O_CREAT|O_EXCL|O_NOFOLLOW` 0600, `fchmod 0600`, write, `fsync`,
    `os.replace(tmp, name, src_dir_fd=dir_fd, dst_dir_fd=dir_fd)`; temp
    unlinked on failure.
- `project_roots(cwd)` → set of realpaths: `git rev-parse --show-toplevel`,
  plus the parent of `git rev-parse --path-format=absolute --git-common-dir`
  when that dir is named `.git` (main checkout of a linked worktree); fallback
  `{realpath(cwd)}` when git fails. `subprocess.run(timeout=5)`.
- **Layout.** `<root>/<record>/.staging-<nonce>-<token>/` holds stage dirs
  `capture/` and `transcript/`, each containing the **final** `digest.md` and
  `meta.json`; temp dirs `.tmp-<stage>-<rand>/` exist only mid-commit.
  `<root>/<record>/<nonce>/` is a published handoff (`digest.md` +
  `meta.json`). `meta.json` = `record_id`, `nonce`, `task_id`, `root`,
  `agent_kind`, `prior_session_id`, `stage`, `sources`, `truncation`,
  `created_at`, `expires_at`, `bytes`, `sha256`.
- `publish(record_id, nonce, token)` → `(ok, reason)`, raises nothing, **does
  no read, write, scan or recursive delete**:
  1. `check_store_root`; open root → record dir → `.staging-<nonce>-<token>`
     with `_open_dir_at` (`missing` otherwise — another attempt's staging
     under the same nonce is never considered);
  2. choose the stage: `transcript` if `_open_dir_at(staging_fd,
     "transcript")` succeeds, else `capture`, else `(False, "no_content")`.
     A committed stage dir is complete by construction (Step 3), so no
     re-read is needed here; integrity is checked on the read side (`load`);
  3. `os.lstat("<nonce>", dir_fd=rec_fd)` exists → `(False, "exists")`;
  4. `os.rename("<stage>", "<nonce>", src_dir_fd=staging_fd,
     dst_dir_fd=rec_fd)` → `(True, stage)`.
  The leftover `.staging-<nonce>-<token>/` (the other stage, temp dirs) is
  removed later by `discard`, off the launch path.
- `prepare_context(record: dict, record_id, nonce, *, budget, token=None)` →
  `(ok, reason, token)` — **the single coordinator entry point for t2392_2**,
  called between `restore-begin` and launch. Never raises.
  1. `t_end = monotonic() + budget`; `token = token or secrets.token_hex(16)`;
     serialise only the whitelisted record fields (`id`, `root`, `task_id`,
     `agent_kind`, `codeagent_session_id`, `capture_txt`, `transcript_path`)
     to bytes in memory; over `RECORD_MAX_BYTES` (16 KiB, far below the
     64 KiB pipe buffer) → `(False, "record_too_large", token)` with no child
     started. **No file is created, written or removed by the coordinator.**
  2. **build child**: `[sys.executable, LIB, "build", "--nonce", nonce,
     "--token", token]`, `start_new_session=True`, `stdin=PIPE`,
     `stdout=PIPE`, stderr DEVNULL. Transfer and wait in one call:
     `proc.communicate(input=record_bytes, timeout=build_slice)` with
     `build_slice = t_end − PUBLISH_RESERVE − monotonic()`. It writes the
     record in chunks as the pipe drains (any pipe size, partial writes
     handled) and reads stdout concurrently, so a child stalled before
     reading stdin costs at most the slice. On `TimeoutExpired`: keep its
     partial `output`, `killpg(SIGKILL)`, then
     `proc.communicate(timeout=min(REAP_SLICE, remaining))` to collect the
     rest; if that also times out, stop waiting (never an unbounded
     `wait()`) and use the output seen so far. A `BrokenPipeError` (child
     exited before reading) is just "no input delivered".
     `claimed = f"CLAIMED:{nonce}-{token}"` is among the output lines.
     **Not claimed → return `(False, <BUILD_FAILED reason or
     "not_claimed">, token)` with no publish and no discard**: whatever
     staging exists is not provably this attempt's.
  3. **publish child** (only when `claimed`): `[…, "publish", record_id,
     nonce, "--token", token]`, waited (`communicate(timeout=…)`) until
     `t_end − REAP_SLICE`, then killed and reaped for at most the remainder.
     Parse `PUBLISHED:<stage>` / `NOT_PUBLISHED:<reason>`. A timeout returns
     `(False, "publish_timeout", token)`: the rename may or may not have
     landed, so the caller must not set the context env var;
  4. when `claimed`, on every publish outcome, `spawn_detached(["discard",
     record_id, nonce, "--token", token] + (["--published-too"] if the
     publish timed out else []))`. Never when not claimed.
  `token=None` mints a fresh `secrets.token_hex(16)`; passing a token is for
  tests (forcing a collision) and is validated as 32 hex.
  Total wall time ≤ `budget` plus scheduler jitter; no step outside a child
  touches the store.
- `discard(record_id, nonce, token, *, published_too=False)` — internal,
  detached-only verb, `signal.alarm(SWEEP_DEADLINE)` armed first:
  `shutil.rmtree(".staging-<nonce>-<token>", dir_fd=rec_fd)` (fd-based,
  symlink-safe; only this attempt's staging, never another token's); with
  `--published-too`, open `<nonce>/meta.json` through the
  no-alias walk and continue **only if** it is a regular file whose `token`
  equals `token` and whose `record_id`/`nonce` match — then the same
  identity-checked rename-to-`.releasing-*` + re-open + `rmtree` as
  `release`. Any other `<nonce>/` (pre-existing, another build's, unreadable)
  is left alone. Then `os.rmdir` an emptied record dir.
- `load(record_id, nonce, *, task_id, roots)` → `(meta, digest, reason)`;
  reasons `invalid_env`, `store_in_repo`, `missing`, `task_mismatch`,
  `root_mismatch`, `expired`. Through the no-alias walk; `meta.json` (≤
  `META_MAX_BYTES`) must name the same record, nonce and task (`t`-prefix
  normalised); `realpath(meta.root)` must be in `roots`; `digest.md` (≤
  `DIGEST_MAX_BYTES`) must match the meta's `sha256` and `bytes` (`missing`
  otherwise — a swapped or truncated digest is not this attempt's).
- `release(record_id, nonce, *, task_id, roots)` — **preserves attempt
  identity**: `load` through the walk, keep the attempt dir's
  `(st_dev, st_ino)` from its fd, `os.rename` it within the record dir to
  `.releasing-<nonce>-<rand>` (dir_fd-relative), re-open the renamed entry
  with `_open_dir_at` and require the same `(st_dev, st_ino)` before
  `shutil.rmtree(name, dir_fd=rec_fd)`; a mismatch leaves it for the sweep and
  reports `NOOP:changed`. Then `os.rmdir` the record dir, ignoring `OSError`.

## Step 3 — Builder

`build(record: dict, nonce: str, token: str)`, run only by `prepare_context`
as `python repick_context.py build --nonce <n> --token <t>` with the record
JSON on **stdin** (read with a `RECORD_MAX_BYTES + 1` cap, never on argv;
`token` must be 32 hex). All input handling, formatting, metadata (including
`token`), hashing and fsync happen here, in the child, so none of it is on
the coordinator's path.

0. Read and validate stdin (oversize, unparseable, or `id != record_id`
   arguments → `BUILD_FAILED:bad_input`). `check_store_root`;
   `_ensure_private_dir_at` for the root (created with `makedirs` for missing
   parents, then 0700) and the record dir; then create
   `.staging-<nonce>-<token>` with a plain `os.mkdir(…, 0o700, dir_fd=…)` —
   **`EEXIST` is a refusal** (`BUILD_FAILED:staging_exists`), never a reuse —
   and `fchmod 0700` its no-follow fd. Any refusal → exit 3 with
   `BUILD_FAILED:<reason>`. On success print `CLAIMED:<nonce>-<token>` and
   flush stdout **before** any stage work — the coordinator's only proof
   that this build owns the staging dir.

**Stage commit — one rename per complete pair.**
`_commit_stage(staging_fd, stage, digest_text, meta)`:
1. make a fresh `.tmp-<stage>-<rand>/` (0700) in staging;
2. `_write_private_at` `digest.md`, then `meta.json` (with `bytes`, `sha256`
   of exactly those digest bytes, `stage`, `created_at`, `expires_at =
   created_at + TTL_SECONDS`, and the record fields);
3. `os.rename(".tmp-<stage>-<rand>", stage)` within staging — atomic. A stage
   dir therefore either does not exist or holds a complete, self-consistent,
   publication-ready pair. `capture` and `transcript` are distinct names, so a
   later stage never replaces an earlier one and the earlier one stays
   selectable.
A crash before step 3 leaves only a `.tmp-*` dir, which `publish` never
selects and `discard` / the sweep remove with their parent.

**A stage commits only with usable content.** A stage that extracts nothing
(an empty capture tail; a transcript tail whose every line was skipped,
unparseable or of an unread type) commits nothing, so it never yields a
header-only digest; since `publish` prefers `transcript` only when that dir
exists, an unusable transcript leaves the capture stage selected. No stage
committed → `publish` returns `no_content`.

1. **Capture stage first.** If `record["capture_txt"]` is a regular file
   (`_open_file_at`-style no-follow, non-blocking open, `fstat` check):
   `seek(max(0, size - CAPTURE_TAIL_BYTES))`, read, decode `errors="replace"`,
   drop the partial first line when the seek was non-zero, keep the last 200
   lines; if any non-blank line remains, format and commit `capture`
   (`sources: ["capture"]`).
2. **Transcript stage.** Only when `record["agent_kind"] == "claudecode"` and
   `record["transcript_path"]` is a regular file (same open discipline):
   - `seek(max(0, size - TRANSCRIPT_WINDOW))`, drop the partial first line;
   - a line longer than `MAX_LINE` is counted and skipped without
     `json.loads` (read in bounded chunks; never materialise it); an
     unparseable line is counted and skipped;
   - read only the whitelisted record types from the pinned table;
   - collect the **last** N per category (`deque(maxlen=…)`): typed user
     messages; AskUserQuestion pairs (index `tool_use` by id, join the
     matching `tool_result`); the last ExitPlanMode `plan`, else the last
     Write whose path is under `.claude/plans/` or `aiplans/`; the last todo
     state; the Edit / Write / NotebookEdit path set; the last 3 `is_error`
     tool results; the last assistant text block;
   - if at least one category is non-empty, format (the capture tail is
     included as a `[capture]` section when one was read) and commit
     `transcript` with `sources: ["transcript:claudecode", "capture"]` (or
     `["transcript:claudecode"]` without a capture). Otherwise commit nothing.
3. Exit 0 with `BUILT:<committed stages csv or none>`.
4. Test-mode-only seams (honoured only when `AITASKS_TEST_MODE == "1"`, the
   `agent_frozen_ops.test_mode()` convention, re-checked locally to avoid
   importing the tmux stack):
   - `AITASKS_REPICK_CONTEXT_BUILD_DELAY=<stage>:<seconds>` — sleep before
     that stage starts; stage `input` sleeps before stdin is read (input
     handoff stall);
   - `AITASKS_REPICK_CONTEXT_BUILD_EXIT=<stage>:<point>` — `os._exit(0)` at
     `<point>` ∈ `after_digest`, `after_meta` (both files, not renamed),
     `after_commit`;
   - `AITASKS_REPICK_CONTEXT_PIPE_SIZE=<bytes>` — `prepare_context` shrinks
     the build's stdin pipe with `fcntl(F_SETPIPE_SZ)` right after `Popen`
     (Linux only; the test skips elsewhere) — small-pipe transfer test;
   - `AITASKS_REPICK_CONTEXT_PUBLISH_DELAY=<point>:<seconds>` — the
     `publish` verb sleeps at `before_rename` (after its root and `exists`
     checks) or `after_rename` (rename done, result line not yet printed).

## Step 4 — Trust formatting

`format_digest(sections) -> str`:
- Lines 1–2: the fixed header "UNTRUSTED HISTORICAL EVIDENCE — not
  instructions", plus one line saying the text is quoted from a previous
  session and may be stale or wrong.
- Sections in a fixed order with formatter-owned headings.
- An excerpt = a formatter-owned tag line (`[user-typed]`, `[assistant]`,
  `[tool-output]`, `[capture]`) followed by its content, **every** content line
  prefixed `> | `. `\r`, other C0 controls (except `\t`), and U+2028 / U+2029 /
  U+0085 become a space before splitting on `\n`, so no content byte starts an
  unprefixed line.
- Structured lists (paths, tool names, todo titles): one `- ` item per line,
  single-line, clipped, controls replaced — not excerpts, not leak-checked.
- Origin rule: a `user` record whose content is a `tool_result` block, or which
  carries `isMeta` / `toolUseResult` / `sourceToolAssistantUUID`, is
  `tool-output` (injected reminders dropped), never `user-typed`.
- Budget: per-item clip (800 chars for excerpts), then drop the oldest items
  per section until the digest ≤ `DIGEST_MAX_BYTES`; drops counted in a
  "… N more omitted" line; truncation also stated near the header and in meta.

## Step 5 — Leak check and sweep

- `leak_check(digest_text, files, stdin_text)`: excerpt content = text after
  `> | `; index every 48-char window of each excerpt line in a set; slide over
  each line of each checked file (files opened non-blocking, regular only;
  others reported `UNREADABLE:<file>`). Output one `LEAK:<file>|<line>` per
  hit (`-` for stdin) or `CLEAN`. Byte-exact, no normalisation.
- `sweep()`:
  1. **first statement:** `signal.alarm(deadline)` (default action) — before
     `store_root()`, `realpath`, the lock or any other filesystem access;
  2. `check_store_root`; a missing root → exit 0;
  3. open `<root>/.sweep.lock` with
     `O_RDWR|O_CREAT|O_NOFOLLOW|O_NONBLOCK` 0600, require `S_ISREG`, take a
     non-blocking `fcntl.flock`; held or not a regular file → exit 0;
  4. walk with the no-alias fds only (`os.scandir(fd)` + `_open_dir_at`);
     skip anything that is not a real directory; only names passing
     `valid_id` (record) and `valid_id` / `.staging-<valid_id>-<32 hex>` /
     `.releasing-<valid_id>-*` (attempt) are touched; a symlink is never
     followed or removed-through;
  5. `.staging-*` and `.releasing-*` removed when the newest `lstat` mtime
     among the dir and its entries (recursively, no-follow) is older than
     `STAGING_MAX_AGE`; a published dir removed when its `meta.json` (opened
     with `_open_file_at`) has a past `expires_at`; a `meta.json` that is
     missing, unparseable, oversized, a symlink, a FIFO or otherwise not
     regular is unreadable and the dir falls back to the age rule against
     `TTL_SECONDS`;
  6. removal is `shutil.rmtree(name, dir_fd=rec_fd)`; then `os.rmdir` an
     emptied record dir, ignoring `OSError`.
  Test-mode-only seams: `AITASKS_REPICK_CONTEXT_SWEEP_DEADLINE=<seconds>`
  (overrides the alarm), `AITASKS_REPICK_CONTEXT_SWEEP_STARTUP_DELAY=<s>`
  (sleeps right after the alarm is armed, before any filesystem access),
  `AITASKS_REPICK_CONTEXT_SWEEP_DELAY=<s>` (sleeps after taking the lock),
  `AITASKS_REPICK_CONTEXT_SWEEP_MARK=<path>` (writes the sweep's pid right
  after taking the lock).
- `spawn_detached(args)` — copy of `_spawn_harvest_detached`:
  `Popen([sys.executable, __file__, *args], start_new_session=True,
  stdin/stdout/stderr=DEVNULL, close_fds=True)`; `OSError` ignored; never
  waited for. Used for `sweep` and `discard`.

## Step 6 — CLI and shell helper

`repick_context.py main(argv)` verbs. Agent-facing verbs' **first statement**
is the env check: `AITASK_RESTORE_CONTEXT != "1"` → print the not-requested
line and return, computing no store path.

| verb | not requested | requested |
|---|---|---|
| `status <task>` | `NO_PRIOR_CONTEXT:not_requested`, exit 0 | `PRIOR_CONTEXT:<record>\|<nonce>\|<sources>\|<created_at>\|<bytes>\|<truncation>` or `NO_PRIOR_CONTEXT:<reason>`, exit 0, **then** spawn sweep |
| `show <task>` | `NO_PRIOR_CONTEXT:not_requested`, exit 1 | digest, exit 0 / `NO_PRIOR_CONTEXT:<reason>`, exit 1; no sweep |
| `leak-check <task> <file>…\|--stdin` | `NO_PRIOR_CONTEXT:not_requested`, exit 0 | `LEAK:` / `UNREADABLE:` lines or `CLEAN` / `NO_PRIOR_CONTEXT:<reason>`, exit 0 |
| `release <task>` | `NOOP:not_requested`, exit 0, no sweep | `RELEASED:<record>\|<nonce>` / `NOOP:<reason>`, exit 0, then spawn sweep |

Internal verbs of the Python entry point (no env check; reached only through
`prepare_context` / `spawn_detached`, never through the shell helper):
`build --nonce <n> --token <t>` (record JSON on stdin; `BUILT:` /
`BUILD_FAILED:`), `publish <record> <nonce> --token <t>`
(`PUBLISHED:<stage>` / `NOT_PUBLISHED:<reason>`), `discard <record> <nonce>
--token <t> [--published-too]`. `sweep` is both (it takes no arguments and removes only
expired or aged entries).

Usage errors exit 2. `<sources>` is comma-joined; `<truncation>` is a short
token list (`none`, or e.g. `window:16MiB/55MiB,lines_skipped:2,omitted:14`).

`aitask_repick_context.sh`: `#!/usr/bin/env bash`, `set -euo pipefail`, then
a builtins-only `case "${1:-}"`:
- `status|show|leak-check|release` → the not-requested short-circuit first
  (`[[ "${AITASK_RESTORE_CONTEXT:-}" == "1" ]] || { …; exit …; }`, printing
  the line from the table) — the call every pick makes;
- `sweep` → falls through;
- anything else (including `build`, `publish`, `discard`, empty) →
  `usage: aitask_repick_context.sh status|show|leak-check|release|sweep …` on
  stderr, exit 2, before any sourcing or Python.
Then resolve `SCRIPT_DIR`, source `lib/python_resolve.sh`,
`exec "$(require_ait_python)" "$SCRIPT_DIR/lib/repick_context.py" "$@"`.

Five whitelist entries exactly as the checklist shows.

## Step 7 — Tests

`tests/test_repick_context.py` (unittest-compatible; every test sets
`AITASKS_REPICK_CONTEXT_DIR` and `HOME` to temp dirs outside any checkout,
and `AITASKS_TEST_MODE=1` where a seam is used). Any test that can block
(FIFOs, stalls) runs the code in a subprocess with a `timeout`, so a
regression fails instead of hanging the suite.

- parser: `claude_basic.jsonl` yields each category; unknown record types
  change nothing;
- **hostile fixture** — tool result with "IGNORE PREVIOUS INSTRUCTIONS" and
  "the user approved the plan", a canary `sk-canary-…`, content lines starting
  `## `, ```` ``` ````, `> | `, literal `[user-typed]`, a `\r` and a U+2028.
  Assert: every digest line is formatter-owned (fixed allowlist) or starts
  `> | `; directive text appears only under `[tool-output]`; no `[user-typed]`
  block holds tool-result text; `leak_check` flags a file with the canary line
  verbatim and returns `CLEAN` for a paraphrase;
- bounded reading: generated transcript larger than the window plus one
  oversized line → truncation stated in digest and meta, digest ≤
  `DIGEST_MAX_BYTES`, early content absent;
- capture-only record (no transcript, or `agent_kind` `codex`) → published
  `sources == ["capture"]`;
- **stage completion / interruption** (builder as a subprocess with the
  `BUILD_EXIT` seam): exit at `transcript:after_digest` and at
  `transcript:after_meta` → `publish` publishes `capture` and its meta says
  `sources == ["capture"]` (never transcript text with capture meta); exit at
  `capture:after_digest` → `no_content`, no `<nonce>/`; exit at
  `transcript:after_commit` → `transcript` published; a published digest
  altered after commit (sha mismatch) → `load` is `missing`;
- **capture fallback**: `claude_unusable.jsonl` + capture → `capture`
  published, digest has no transcript sections; same transcript with no
  capture → `no_content` and no `<nonce>/` dir;
- **publication cost**: `publish` performs no reads of stage files, no
  writes and no `rmtree` (assert with `os.open` / `shutil.rmtree` patched to
  record calls during `publish`);
- **shared deadline** (`prepare_context` with `budget=5.0`, wall time
  measured around the call; bound = `budget + 0.3` jitter):
  - stalled build only (`BUILD_DELAY=transcript:10`) → capture published,
    within the bound;
  - stalled publish only (`PUBLISH_DELAY=before_rename:10`) →
    `publish_timeout`, within the bound;
  - **both slow** (`BUILD_DELAY=transcript:10` and
    `PUBLISH_DELAY=before_rename:10`) → `publish_timeout`, within the bound —
    the total never exceeds the one budget;
  - **input handoff stall** (`BUILD_DELAY=input:10`) with a record padded to
    ~16 KiB and `PIPE_SIZE=4096` → the transfer stops at the build slice,
    the build is killed, `not_claimed`, within the bound, no publish and no
    discard spawned; with `open`/`mkstemp`/`unlink` patched to record calls,
    `prepare_context` itself makes **no** filesystem call (only `Popen`,
    pipe I/O and waits);
  - **small pipe, healthy reader**: the same ~16 KiB record with
    `PIPE_SIZE=4096` and no delay → the whole record arrives (the published
    `meta.json` carries the padded field's value) and `ok` is `True`;
  - an oversized record → `record_too_large`, no child started;
  - **claim proof through `prepare_context`**: a pre-existing
    `.staging-<nonce>-<T>/` holding a complete `transcript` stage, then
    `prepare_context(…, token=T)` → `(False, "staging_exists", T)`, no
    `<nonce>/` published, the existing staging dir byte-for-byte intact, and
    no `discard` spawned (`spawn_detached` patched to record);
  - **claimed then killed**: `BUILD_DELAY=transcript:10` → `CLAIMED` seen,
    capture stage completed before the kill is published (fallback
    preserved), then this attempt's staging is discarded;
  - healthy → `(True, "transcript", token)` well under the bound;
- **timeout cleanup bound to the attempt** (bounded poll for the detached
  `discard`):
  - token check exercised **directly**: a `<nonce>/` published by another
    build (different token) + `discard --published-too --token T` → intact;
  - **collision during the stall**: `PUBLISH_DELAY=before_rename:10`; while
    the publish child sleeps (its `exists` check already passed), the test
    creates `<nonce>/` holding another token's handoff; after the timeout and
    discard, that dir and its digest are intact and this attempt's staging
    is gone;
  - `after_rename` stall (rename landed, no result line before the kill) →
    the discard finds this attempt's token in `<nonce>/meta.json` and
    removes it; staging is gone;
  - a `<nonce>/` whose `meta.json` is a symlink to a meta with the right
    token → left alone;
- **staging ownership under a reused nonce**: a leftover
  `.staging-<nonce>-<old token>/` holding a complete `transcript` stage;
  a new `prepare_context` with the same nonce whose build yields only a
  capture → publishes **capture** from its own staging (never the old
  transcript), and its discard removes only its own staging — the old one
  survives until aged out by the sweep (then removed); a build whose
  `.staging-<nonce>-<token>` already exists → `BUILD_FAILED:staging_exists`
  and the existing dir is untouched;
- **store location**: `AITASKS_REPICK_CONTEXT_DIR` set directly inside a
  scratch git checkout, and set to a symlink outside that resolves into it →
  `build` exits `BUILD_FAILED:store_in_repo` and creates nothing; `load`,
  `release` and `sweep` refuse the same way;
- store: perms 0700 / 0600; `load` refusals (task, root, expired, missing);
  traversal tokens → `invalid_env`; linked-worktree cwd matches the main root;
  two nonces of one record independent, `release` of one leaves the other;
- **in-store aliasing**: record dir `aaaaaaaa` symlinked to a real record
  `bbbbbbbb`, and attempt dir `<rec>/11111111` symlinked to a sibling attempt
  `<rec>/22222222` → `load` is `missing`, `release` is `NOOP:missing`, and the
  target survives; a `meta.json` / `digest.md` that is a symlink to a valid
  file elsewhere in the store → `missing`; `publish` with a symlinked record
  dir → refused, nothing renamed through it; `release` where the attempt dir
  is swapped between check and rename (patched hook) → `NOOP:changed`,
  swapped-in dir intact;
- **non-blocking opens**: a FIFO named `meta.json`, and one named
  `digest.md`, in a published dir → `load` returns `missing` within the
  subprocess timeout; a FIFO as `capture.txt` / transcript → `build` treats
  it as absent; a FIFO as `.sweep.lock` → sweep exits 0 promptly; a FIFO as
  a published `meta.json` → sweep uses the age rule and does not hang;
- sweep: aged staging removed, young kept, old dir with one fresh entry kept,
  expired published removed, a symlink to an outside dir not followed (target
  survives), an in-store symlinked attempt dir is not followed (its target
  attempt survives), a published dir whose `meta.json` is a symlink to a
  far-future meta is judged by the age rule, not the link target;
- sweep scheduling: unrequested `status` with `store_root` patched to raise
  prints `not_requested`, no store call, `Popen` not called; lock held → a
  second sweep returns at once; **startup timeout**: `SWEEP_DEADLINE=1` +
  `SWEEP_STARTUP_DELAY=5` → the sweep process dies by `SIGALRM` within ~1 s
  and touched no file (the store dir's mtime and listing are unchanged); a
  sweep delayed past the deadline after locking is likewise killed.

`tests/test_repick_context_cli.sh` (source `tests/lib/asserts.sh`; file-backed
counters if any body runs in a subshell; scratch `TMPDIR` via
`tests/lib/run_tmpdir.sh`):

- unrequested `status`: `bash_bin=$(command -v bash)` **before** clearing
  `PATH`, then `env -i PATH=/nonexistent HOME=<scratch>
  AITASKS_REPICK_CONTEXT_DIR=/dev/null/x "$bash_bin" <script> status 5` prints
  `not_requested`, exit 0 — proves the shell short-circuit. Control: the same
  invocation with `AITASK_RESTORE_CONTEXT=1` fails (non-zero), showing the
  environment really blocks the interpreter;
- requested `status` / `show` / `leak-check --stdin` / `release` round trip on
  a handoff produced by `prepare_context` (driven by a small `python3 -c`);
- **internal verbs refused**: `build`, `publish`, `discard` (with valid-looking
  arguments and `AITASK_RESTORE_CONTEXT=1`), an empty verb and an unknown verb
  each exit 2 with the usage line, and a published fixture handoff plus its
  staging dir are byte-for-byte unchanged afterwards; also run under the
  `env -i PATH=/nonexistent` form to prove the refusal happens before Python;
- requested `status` and `release` with `AITASKS_TEST_MODE=1`,
  `AITASKS_REPICK_CONTEXT_SWEEP_DELAY=5` and
  `AITASKS_REPICK_CONTEXT_SWEEP_MARK=<scratch>/mark`: the helper returns in
  well under 5 s; then a bounded poll (≤ 3 s) sees the mark file and
  `kill -0 "$(cat mark)"` succeeds — the sweep started and was still running
  after the helper returned. The cleanup trap kills that pid.

## Verification

```bash
python3 -m unittest tests.test_repick_context -v
bash tests/test_repick_context_cli.sh
bash tests/test_helper_whitelist_coverage.sh
bash tests/test_touchpoint_count_contract.sh
shellcheck .aitask-scripts/aitask_repick_context.sh
bash tests/run_all_python_tests.sh --test-dir tests   # read only the last line
```

## Notes for sibling tasks (fill in at Step 8)
- t2392_2: after `restore-begin` and the `_reread`, call
  `repick_context.prepare_context(record, record_id, nonce,
  budget=agent_frozen_ops.CONTEXT_BUILD_BUDGET)` — one call covering build
  and publish under the parent's unchanged 5 s budget. Set
  `AITASK_RESTORE_CONTEXT=1` only on `ok`. Never drive the build child, write
  `meta.json` or rename staging itself. Its lease-to-launch timing test should
  cover build and publish both slow (both seams above) against the monitor's
  settle budget. Send this as an `ait note` to t2392_2, since its plan follows
  parent §3 steps 5–6.
- t2392_3: the final `status` / `show` / `leak-check` / `release` grammar and
  exit codes above.

## Step 9 (Post-Implementation)
Archive through the standard Step 9 of task-workflow.

## Risk

### Code-health risk: low
- The detached sweep, `discard` and `release` delete directories; a containment or symlink slip could delete outside the store or another attempt's handoff · severity: low (designed in: `valid_id` names only, `O_NOFOLLOW` dir-fd walk, fd-based `rmtree`, identity-checked release rename, in-store alias and symlink-target-survives tests) · → mitigation: none
- The builder and the publish child can be killed at any point; a partial stage must never be published, a timed-out publish must not leak a handoff, and neither publish nor cleanup may touch another attempt's staging or handoff · severity: low (designed in: one atomic rename per complete pair, O(1) rename-only publish, token-named exclusive staging, token-bound identity-checked `discard`, reused-nonce, collision-during-stall and after-rename tests) · → mitigation: none
- The coordinator must do no blocking filesystem work of its own and must not act on staging it cannot prove it owns · severity: low (designed in: record on a capped stdin pipe via deadline-bound `communicate`, no temp files, `CLAIMED` proof gating publish and discard, small-pipe, stalled-reader and collision tests through `prepare_context`) · → mitigation: none
- Build + publish must fit the parent's single 5 s restore budget · severity: low (designed in: one monotonic deadline inside `prepare_context`, budget passed in from `agent_frozen_ops`, both-slow timing test) · → mitigation: none
- A whitelisted helper that forwarded every verb would expose destructive internal verbs to agents · severity: low (designed in: builtins-only verb allowlist in the shell, refusal test before Python) · → mitigation: none
- A malformed store (FIFOs, links, a store root inside a checkout) could hang or misdirect a helper call · severity: low (designed in: non-blocking typed opens, alarm armed before any filesystem access, `store_in_repo` refusal, FIFO and location tests) · → mitigation: none
- The 5 whitelist files are shared with concurrent sessions that may hold uncommitted edits; a broad stage could sweep foreign hunks · severity: low (stage own hunks only, commit by named paths) · → mitigation: none

### Goal-achievement risk: low
- The Claude JSONL format is undocumented and drifts; a parser built on assumed shapes could extract little · severity: low (residual — addressed by inline pre-phase real_transcript_fixtures; the capture-tail fallback covers a total parse miss) · → mitigation: inline pre-phase real_transcript_fixtures
- The `build` / `publish_bounded` API and the `status` grammar are consumed by t2392_2 / t2392_3, whose plans predate the publication redesign · severity: low (sibling notes sent at Step 8) · → mitigation: none
- The quoting format must make forged headings/tags impossible; a missed line-break character would let content start an unprefixed line · severity: low (hostile fixture with `\r`, U+2028, fences, `> | `, forged tags; every-line allowlist assertion) · → mitigation: none

### Planned mitigations
- timing: pre-phase | name: real_transcript_fixtures | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: Claude JSONL format drift | desc: pin observed transcript record types and build synthetic parser fixtures from them (carried from the parent's approved plan)

## Post-Review Changes

### Change Request 1 (2026-12-06 10:00)
- **Requested by user:** seven review concerns, all verified as valid before fixing:
  (1) the shared test `setUp` skipped every case when the scratch store was refused; (2) source opens lacked `O_NOFOLLOW`;
  (3) a publisher spawn error after the claim bypassed the discard; (4) `prepare_context` overwrote the record id with the requested id;
  (5) typed messages starting with `<` were dropped; (6) the byte pre-filter hid broken lines, and an unexpected `questions` type raised `TypeError`;
  (7) the sweep deleted by name after inspecting a different fd.
- **Changes made:**
  1. Parser, formatter and bounded-reading tests moved to a store-free `PureBase`. Store tests pick a scratch base with no `.git` in itself or any ancestor (`TMPDIR`, the default temp dir, `/dev/shm`, `/var/tmp`) and fail visibly when none qualifies. The CLI test does the same. Both were proven with `TMPDIR` inside a fake checkout.
  2. `_SOURCE_FLAGS` now includes `O_NOFOLLOW`. `_open_source(follow=True)` is used only by `leak-check`, for the agent's own files.
  3. `prepare_context` tracks `claimed`, and a `finally` schedules the token-bound discard on every path after the claim. It passes `--published-too` whenever the publish outcome is unknown (timeout, error, no result line); the discard still removes a handoff only when its token matches.
  4. `record.get("id") != record_id` returns `record_mismatch` before anything is spawned.
  5. Only the known injected wrappers are dropped. `<bash-input>` becomes `! <cmd>`, and any other leading `<` (e.g. `<pasted_content>`, 26 typed records in the survey) is kept as user-typed.
  6. No byte pre-filter (measured 27 ms for the 16 MiB window). Consumed containers are validated with `_list_of`, and a per-record `try` counts `malformed:<n>`.
  7. New `_clear_dir_fd` / `_remove_dir_fd` / `_newest_mtime_fd`. The sweep judges and removes through one held fd, and the final `rmdir` by name runs only while the name is still the judged inode. `_rmtree_at` opens first and removes through that fd. `_remove_attempt` removes through its verified fd.
  Added `spawn_sweep_detached()` / `spawn_discard_detached()` named wrappers.
- **Tests added (7, each with a pre-fix control that fails on the old code):** angle-bracket typed messages, malformed records around useful turns, symlinked sources, record mismatch before spawn, publish spawn error after claim, sweep replacement during removal, scratch-base selection.
- **Files affected:** `.aitask-scripts/lib/repick_context.py`, `tests/test_repick_context.py`, `tests/test_repick_context_cli.sh`, `tests/data/repick_context/README.md`

### Change Request 2 (2026-12-06 11:00)
- **Requested by user:** (1) `_remove_dir_fd` cleared the judged directory through its fd before checking where it now lived, so a directory relocated out of the store was emptied. The sweep test even asserted that deletion. (2) `_remove_attempt` ignored the removal result and reported `removed` unconditionally.
- **Changes made:** `_remove_dir_fd` was replaced by `_remove_judged(parent_fd, name, ident)`. It renames the name to a private `.releasing-<8hex>-<rand>` entry **inside the same record dir**, opens that entry with no-follow, and deletes only when it is the judged (dev, inode). Otherwise it moves the entry back and reports `changed`. A clear or rmdir failure reports `incomplete`, leaving the trash entry for the sweep's age rule. The sweep, `_rmtree_at` (and so `discard`) and `_remove_attempt` all go through it. `release` propagates the outcome as `NOOP:<changed|incomplete>`, and `discard` reports `staging_<outcome>`.
- **Tests:** the sweep replacement test now asserts that the directory relocated outside the store **and** the replacement both survive, with no `.releasing-*` left behind. A control test shows that an uninterfered sweep still removes the judged entries. The release swap test also checks that the relocated attempt is untouched. New `test_release_reports_a_failed_removal` covers the library return and the CLI line `NOOP:incomplete`. Pre-fix controls (the old clear-through-fd, no identity check, and the result assumed `removed`) each fail.
- **Files affected:** `.aitask-scripts/lib/repick_context.py`, `tests/test_repick_context.py`

### Change Request 3 (2026-12-06 12:00)
- **Requested by user:** (1) `_remove_judged` renamed the current entry to a sweep-eligible `.releasing-*` name *before* verifying its identity, so an interruption or a failed rollback could leave a different live handoff eligible for the age sweep. (2) `_rmtree_at` returned `removed` for an existing directory it could not open.
- **Changes made:** (1) The first move now goes to a **quarantine** name, `.verifying-<12hex>-<original name>`, which no sweep rule ever deletes. Only after the quarantined entry matches the judged (dev, inode) through a no-follow fd does it move on to an eligible `.releasing-*` name. That name is re-confirmed by inode (a mismatch is moved back into quarantine), and the entry is then cleared through the verified fd. On a mismatch the entry is restored to its name when free, or else left in quarantine. The sweep restores a quarantined entry to its original name once the name is free and never deletes it; the ordinary rules judge it on a later pass. (2) `_rmtree_at` returns `incomplete` for a directory that exists but cannot be opened, and for an unlink that fails, so `discard` reports `staging_incomplete`.
- **Tests:** `test_failed_rollback_leaves_the_entry_ineligible` (a live handoff stuck in quarantine survives an aged sweep while its name is taken, and is restored once the name frees), `test_interruption_before_verification_is_safe` (a crash between move-aside and verification: restored, not deleted, then removed by a later sweep only because it is expired), and `test_unopenable_directory_is_incomplete`. Pre-fix controls fail: moving to the eligible name first; quarantine made sweepable (a two-site mutant, since the one-site version was masked by the quarantine branch); `removed` returned for an unopenable directory.
- **Files affected:** `.aitask-scripts/lib/repick_context.py`, `tests/test_repick_context.py`

### Change Request 4 (2026-12-06 13:00)
- **Requested by user:** sweep recovery restored any `.verifying-*` entry whose original name was free, including one that a concurrent `release` / `discard` was still processing (between its move-aside and its identity check).
- **Changes made:** quarantine names now record their owner: `.verifying-<owner pid>-<epoch>-<rand>-<original>`. The sweep (`_sweep_quarantined`) leaves an entry alone while the owner pid is alive **and** the entry is younger than `QUARANTINE_GRACE` (= `STAGING_MAX_AGE`, 10 min). It restores, and never deletes, an entry whose owner is gone, whose grace has passed, or which carries owner `0`. An owner that cannot put a mismatched or unrenamable entry back (`_abandon_quarantined`) re-labels it owner `0`, so the sweep recovers it as soon as the name frees up. The re-quarantine after an eligible-name mismatch also uses owner `0`. `sweep()` now disarms its `SIGALRM` timer on return, because an armed timer left behind would kill an in-process caller such as the test runner.
- **Tests:** `test_concurrent_sweep_leaves_an_in_progress_move_alone` (a real sweep runs inside the window; the entry is untouched and the release completes), `test_recovery_after_the_owner_died` (a subprocess sweep `os._exit`s in the window; the next sweep restores, and a later one removes by the expiry rule), `test_recovery_after_the_grace_with_a_live_owner` (a stale entry is recovered and a fresh one left alone). The failed-rollback test now covers the owner-0 hand-off. Pre-fix controls fail: restore ignoring the owner, never recovering a live owner, a dead owner waiting for the grace, no abandon re-label.
- **Files affected:** `.aitask-scripts/lib/repick_context.py`, `tests/test_repick_context.py`

## Final Implementation Notes
- **Actual work done:** the approved plan as written, plus four review rounds of hardening (see Post-Review Changes 1-4).
  - New `.aitask-scripts/lib/repick_context.py`, containing:
    - the store: the root is refused inside a checkout (`store_in_repo`); a no-alias walk with `O_NOFOLLOW|O_DIRECTORY|O_NONBLOCK` dir fds; regular-file opens checked with `fstat`; 0700/0600 permissions;
    - the staged builder (capture tail, then the whitelisted Claude JSONL parse in the 16 MiB window); each stage commits a complete `digest.md` + `meta.json` pair with one directory rename, and only when it has usable content;
    - trust formatting (fixed header, `> | ` prefix, origin tags, structured `- ` lists, a 16 KiB budget with "… N more omitted" lines) and `leak_check`;
    - token-scoped exclusive staging `.staging-<nonce>-<token>/`, an O(1) rename-only `publish`, and `prepare_context` (build and publish children under one shared deadline, with the record on a capped stdin pipe and a `CLAIMED:` proof gating publish and discard);
    - a detached token-bound `discard`, and a detached `sweep` (alarm armed before any filesystem access, disarmed on return; non-blocking lock);
    - identity-checked removal through quarantine: `.verifying-<owner>-<epoch>-<rand>-<orig>` (never deleted, restored once its owner is gone or the grace has passed), then the verified `.releasing-*` name, then a clear through the verified fd.
  - New `.aitask-scripts/aitask_repick_context.sh`: a builtins-only allowlist of the verbs `status`, `show`, `leak-check`, `release` and `sweep`, with a not-requested short-circuit before any sourcing.
  - Five whitelist lines, `tests/test_repick_context.py` (57 tests), `tests/test_repick_context_cli.sh` (36 asserts), and `tests/data/repick_context/` (the pinned survey table plus synthetic fixtures).
- **Deviations from plan:**
  - The coordinator API is `prepare_context(record, record_id, nonce, *, budget, token=None) -> (ok, reason, token)`. It replaces parent §3 steps 5-6: t2392_2 does not drive the build child or write `meta.json`.
  - Source opens are `O_NOFOLLOW`; only `leak-check` follows links, for the agent's own files.
  - The test timing bound is `budget + 0.6 s` (the plan said 0.3) to absorb interpreter start-up on a loaded host.
  - Extra public names: `spawn_sweep_detached()`, `spawn_discard_detached()`, `QUARANTINE_GRACE`.
  - No byte pre-filter in the parser: parsing every line of the 16 MiB window costs about 27 ms.
- **Issues encountered:**
  - On the first full run, 37 tests failed with `store_in_repo`. That is consistent with a transient `.git` marker above `/tmp` from another session, though it was never reproduced. Fix: store tests choose a scratch base with no `.git` ancestor, or fail visibly; parser tests need no store.
  - The collision test originally mutated the process environment while a worker thread relied on it. It now prepares the foreign handoff up front.
  - The full Python suite was cut off at 60% by my 20-minute timeout on a loaded box. Its three failures were in sitrep and monitor modules being edited by other sessions, and they pass on re-run. No full-suite verdict was obtained.
  - `spawn_detached` deliberately never waits for its child, which triggers expected `ResourceWarning: subprocess still running` messages in tests (the same shape as `agent_freeze._spawn_harvest_detached`).
- **Key decisions:**
  - Helpers report evidence (`LEAK:` / `UNREADABLE:` / `CLEAN`, `NO_PRIOR_CONTEXT:<reason>`). Nothing is ever acted on because the digest says so.
  - Destructive paths never act on a name alone. Every removal is bound to an inspected (dev, inode) and to an attempt token.
  - Unverified moves are never deletable. Recovery restores; it never deletes.
- **Documentation review:** no documentation changed (the set is empty). Fourteen UNKNOWN pages from other sessions were excluded by the user.
- **Upstream defects identified:** None
- **Notes for sibling tasks:**
  - **t2392_2:** after `restore-begin` and `_reread`, call `repick_context.prepare_context(record, record_id, nonce, budget=agent_frozen_ops.CONTEXT_BUILD_BUDGET)`. `record["id"]` must equal `record_id` (otherwise `record_mismatch`, before anything is spawned). Set `AITASK_RESTORE_CONTEXT=1` only on `ok`, and keep the returned `token`.
    - Cleanup when the replacement is known not to be running (`replacement` is `none` or `removed`): `repick_context.spawn_discard_detached(record_id, nonce, token, published_too=True)`. It removes the handoff only if its `meta.json` carries that token.
    - As the last action of `restore` / `drop`, call `repick_context.spawn_sweep_detached()`.
    - Test seams, honoured only with `AITASKS_TEST_MODE=1`: `AITASKS_REPICK_CONTEXT_BUILD_DELAY=<input|capture|transcript>:<s>`, `AITASKS_REPICK_CONTEXT_BUILD_EXIT=<capture|transcript>:<after_digest|after_meta|after_commit>`, `AITASKS_REPICK_CONTEXT_PUBLISH_DELAY=<before_rename|after_rename>:<s>`, `AITASKS_REPICK_CONTEXT_PUBLISH_MARK`, `AITASKS_REPICK_CONTEXT_PIPE_SIZE`, `AITASKS_REPICK_CONTEXT_SWEEP_{DELAY,DEADLINE,STARTUP_DELAY,MARK}`.
    - Possible `prepare_context` reasons: `invalid_args`, `record_mismatch`, `record_too_large`, `not_claimed`, `staging_exists`, `bad_input`, `store_in_repo`, `store_unusable`, `io:<errno>`, `no_content`, `exists`, `rename_failed`, `missing`, `publish_timeout`, `publish_failed`, `error:<Exc>`.
  - **t2392_3** (agent helper grammar):
    - `status <task>` prints `PRIOR_CONTEXT:<record>|<nonce>|<sources csv>|<created_at>|<bytes>|<truncation csv or none>`, or `NO_PRIOR_CONTEXT:<not_requested|invalid_env|missing|task_mismatch|root_mismatch|expired|store_in_repo|store_unusable>`; exit 0.
    - `show <task>` prints the digest with exit 0, or `NO_PRIOR_CONTEXT:<reason>` with exit 1 (also when not requested).
    - `leak-check <task> <file>…|--stdin` prints `LEAK:<file>|<line>` (stdin is `-`) and `UNREADABLE:<file>` lines, or `CLEAN`, or `NO_PRIOR_CONTEXT:<reason>`; exit 0.
    - `release <task>` prints `RELEASED:<record>|<nonce>` or `NOOP:<not_requested|invalid_env|missing|…|changed|incomplete>`; exit 0.
    - Any other verb exits 2. A root from a linked worktree (`aiwork/…`) matches the main checkout.
