---
Task: t2387_fix_status_server_relative_runtime_dir_lock_errors_and_commi.md
Base branch: main
Output branch: main
---

# t2387 — status server: relative runtime dir, flock errors, commit-before-encode

## Context

Three defects in `.aitask-scripts/monitor/status_server.py` were found while
porting it to Go (aitasks_go#t47_5). Each was re-verified against the current
tree (line numbers below are current):

1. **Relative runtime dir.** `status_paths.runtime_dir()` returns
   `Path(xdg)/"aitasks"` (or `expanduser("~/.aitask/run")`) unchanged, so a
   relative `XDG_RUNTIME_DIR` / `HOME` stays relative. `ensure_server`
   (`status_server.py:363-371`) probes and locks it in its own cwd. Then
   `_spawn_server` (`:319-341`) starts `serve --socket <relative>` with
   `cwd=project_root`. The child binds a different (usually missing)
   directory, and `ensure` reports `server_failed`. The same thing happens to a
   relative `project_root`: the child gets `--project-root rel` **and**
   `cwd=rel`, so it reads `rel/rel`.
2. **Non-contention flock error.** `_try_lock` (`:227-234`) re-raises anything
   except EWOULDBLOCK/EAGAIN/EACCES. Nothing in `ensure_server` (`:384`) catches
   it, so the "never raises" contract breaks and `ensure` prints a traceback
   instead of an `UNAVAILABLE:` line.
3. **Commit before encode.** `_commit` (`:1029-1044`) calls
   `self._encoder.update(...)` (gen advances) before `sp.encode(delta)` can
   raise `FramingError` (over 64 MiB). Every subscriber is then missing that
   gen, so the next delta is a `StreamGap`. Meanwhile `_tick_locked` logs "tick
   failed" and its comment claims "the encoder did not advance". The spec
   (`aidocs/framework/monitor_status_protocol.md:880`) says the same: a failed
   tick commits nothing.

Intended outcome: match the Go port's fixed behaviour (`EffectiveRuntimeDir`,
`UNAVAILABLE:lock_failed:<detail>`, update-a-clone-then-adopt).

## Implementation

1. **`runtime_dir()` returns an anchored absolute path, with no lexical
   normalization** (`.aitask-scripts/monitor/status_paths.py`). Keep the
   existing `os.path.isdir(xdg)` check on the original string, then return
   `(Path(xdg) / RUNTIME_SUBDIR).absolute()`. The fallback becomes
   `Path(os.path.expanduser(FALLBACK_RUNTIME_DIR)).absolute()`.
   - `Path.absolute()` only prefixes the cwd. It never collapses `..`, so for
     `link/..` the directory used is the directory `isdir` checked. (Review
     finding: `os.path.abspath` would collapse `..` lexically and pick a
     different directory, even for an absolute input.)
   - The check stays on the original string, so a relative XDG in a deleted
     cwd still falls back exactly as before.
   - Docstring: "anchored to the caller's working directory (no `..`
     collapsing), so a server started in another cwd binds the same path;
     raises `OSError` only when the cwd cannot be determined."
   - This one site fixes every consumer: `ensure_server`, the `path` and
     `status` verbs, and `status_restart.py:266` (the upgrade hook; still
     stdlib-only). An absolute, `..`-free `XDG_RUNTIME_DIR` gives exactly the
     same path as today.
   - **Go parity divergence:** Go's `lifecycle.EffectiveRuntimeDir` uses
     `filepath.Abs`, which runs `Clean`, so the two ports disagree only for a
     symlink followed by `..`. At Step 8e, send `./ait note 47_5 --project
     aitasks_go` saying so, so the Go side can choose (advisory, not work for
     this task).

2. **`ensure_server` absolutizes and stays total**
   (`.aitask-scripts/monitor/status_server.py`):
   - **project root:** move the `root` resolution out of the function head and
     into the existing spawn `try` (after the running-server probe, so a caller
     whose server already runs never needs it):
     ```python
     try:
         root = Path(project_root).absolute() if project_root else _SCRIPTS_DIR.parent
         proc = _spawn_server(..., project_root=root, ...)
     except OSError as exc:
         return EnsureResult("UNAVAILABLE", reason=f"spawn_failed:{exc.strerror}")
     ```
     Use `.absolute()` for the same `..` reason as step 1. `_SCRIPTS_DIR` is
     already resolved. A relative root in a deleted cwd is now
     `UNAVAILABLE:spawn_failed:No such file or directory`, not a traceback.
   - **runtime dir:** move the `runtime_dir()` call into the existing
     `ensure_runtime_dir` try, and also catch `OSError` →
     `UNAVAILABLE:unsafe_runtime_dir:<strerror>`. The only trigger is
     `getcwd()` failing.
   - **flock:** replace `while not _try_lock(fd):` with a loop that catches
     `OSError` from `_try_lock`:
     `return EnsureResult("UNAVAILABLE", reason=f"lock_failed:{exc.strerror or exc}")`.
     The `finally: os.close(fd)` still runs. `_try_lock` keeps its contract
     (False on contention, raise otherwise), so `_hold_lock` in `serve` is
     unchanged.
   - The `path` / `status` verbs can still raise in the degenerate case of
     `XDG_RUNTIME_DIR=.` or a relative `HOME` in a deleted cwd. They make no
     "never raises" promise, so they are left as they are (noted, out of scope).

3. **`StreamEncoder.copy()`** (`.aitask-scripts/monitor/status_protocol.py`):
   a method that returns a new encoder sharing `_members` / `_gen` / `_ts`.
   Its docstring states why sharing is safe: `update()` builds a new members
   dict and never mutates the held one in place.

4. **`_commit` adopts only an encodable generation** (`status_server.py`):
   ```python
   # The largest legal reply: a subscribe/resync snapshot carrying a
   # MAX_ID_CHARS id of control characters (each escapes to 6 bytes).
   _WORST_CASE_REPLY_ID = "\x00" * sp.MAX_ID_CHARS      # module constant

   encoder = self._encoder.copy()
   delta = encoder.update(self._build_frame(), ts=time.time())
   full = sp.encode(delta, direction=sp.SERVER)          # FramingError → caller's failed tick
   sp.encode(encoder.snapshot(id=_WORST_CASE_REPLY_ID), direction=sp.SERVER)
   self._encoder = encoder
   # broadcast loop as today, reusing `full` for full-view subscribers
   ```
   - **Why the worst-case ID.** `_snapshot_for` attaches the request's `id` to
     subscribe and resync replies. A legal id is any string of up to
     `MAX_ID_CHARS` = 128 characters, and a control character encodes as
     `\u00XX` (6 bytes). That adds up to 776 bytes (`,"id":` + quotes + 768).
     An integer id (at most `MAX_INT` digits) is smaller.
   - Validating that exact shape is the largest legal reply, so this involves
     no byte arithmetic. It makes "adopted ⇒ every legal subscribe or resync
     reply encodes" true. Any filtered delta or snapshot is no larger, because
     filtering only strips.
   - (Review finding: an id-less snapshot preflight would let a generation
     through that then returned `internal` to a full-view subscriber sending a
     long id.)
   - Update the docstring. The `_tick_locked` comment then holds.
     `_partial_refresh_locked` already treats an exception as no generation.

5. **Spec** (`aidocs/framework/monitor_status_protocol.md`):
   - Socket path → Directory: a relative directory is anchored to the caller's
     working directory, with no `..` collapsing, before any file name is
     derived. The `--project-root` passed to the spawned server is anchored the
     same way.
   - "A failed tick": a generation whose delta, or whose largest legal
     snapshot reply (full content with a `MAX_ID_CHARS`-character id), would
     exceed the server line limit is a failed tick. The encoder state is
     adopted only after both encode, so `gen` does not advance.
   - The `lock_failed:<e>` reason also covers a non-contention `flock` error.
   - The `StreamEncoder` API row: mention `copy()`.

## Tests

`tests/test_monitor_status_server.py` (unit; each one fails on the old code):
- `EnsureContractTests` (`unittest.TestCase`). Shared fixture: chdir into a
  tmpdir (restored by `addCleanup`), `mock.patch.dict(os.environ, …)` for
  `XDG_RUNTIME_DIR` / `HOME`. Patch `ss.tmux_socket_path` → a fixed absolute
  string, `ss.probe` → `None`, and `ss._spawn_server` → a recorder returning a
  proc whose `poll()` is 1. **The real `runtime_dir` helper is never stubbed**
  (review finding: a stub would bypass the fix under test).
  - `test_runtime_dir_is_absolute_for_relative_xdg_and_home`:
    `runtime_dir({"XDG_RUNTIME_DIR": "rel"})` with `rel/` present equals
    `<tmp>/rel/aitasks`. With `HOME=relhome` and no XDG, it is absolute.
  - `test_runtime_dir_keeps_filesystem_meaning_of_dotdot`: create
    `<tmp>/real/sub` and a symlink `<tmp>/link` → `real/sub`. For both
    `XDG_RUNTIME_DIR=<tmp>/link/..` (absolute) and `link/..` (relative), the
    result is absolute and `realpath(result.parent) == realpath(<tmp>/real)`.
    It is not `<tmp>/aitasks`, which is what lexical collapsing would give.
  - `test_spawn_gets_absolute_socket_and_project_root`: env
    `XDG_RUNTIME_DIR="xdg"` (relative, created), then
    `ensure_server(project_root="relproj", deadline=1)`. The recorded
    `paths.socket` and `project_root` are absolute and under `<tmp>`.
  - `test_relative_project_root_in_deleted_cwd_is_unavailable`: XDG absolute
    (a tmp dir). chdir into `<tmp>/gone` and rmdir it. `ensure_server(project_root="rel")`
    returns `UNAVAILABLE:spawn_failed:No such file or directory`, and the spawn
    recorder is never called.
  - `test_non_contention_flock_error_is_unavailable`: XDG absolute, and
    `ss.fcntl.flock` raises `OSError(errno.ENOLCK, "No locks available")`. The
    line is `UNAVAILABLE:lock_failed:No locks available`, with no exception.
- `CommitEncodingTests(ServerCase)`:
  - `test_oversized_delta_commits_nothing_and_leaves_no_gap`: subscribe and
    refresh to gen 1. Set a large `%1` content and patch
    `sp.MAX_SERVER_LINE_BYTES` low. The `refresh` gets the error reply and
    `_encoder.gen` stays 1. Restore the limit and the small content. The next
    `refresh` delta is gen 2 and `StreamState.apply` accepts it (no gap).
  - `test_unsnapshottable_state_is_not_adopted`: two panes, each with content
    of size S. Set the limit between S and 2S, so the second pane's delta
    encodes but the snapshot does not. Expect the error reply, gen unchanged,
    and a re-subscribe still gets a snapshot.
  - **Long-id boundary (real subscribe):**
    - Commit a state with `%1` content `"b"*N` and no limit (gen 1), then
      measure `L = len(sp.encode(server._encoder.snapshot(), …))`.
    - Toggling the content between `"a"*N` and `"b"*N` changes the snapshot
      only by gen/ts digits, within ±10 bytes.
    - `test_long_id_reply_boundary_refuses_below`: limit = `L + 776 - 50`. A
      content-toggle `refresh` gets the error reply and gen stays 1. An id-less
      preflight would adopt it, so this assertion pins the review fix.
    - `test_long_id_reply_boundary_serves_above`: limit = `L + 776 + 50`. The
      toggle refresh is adopted (gen 2). A second client then subscribes with
      `id="\x00"*128` and gets `type == "snapshot"` (not `error`/`internal`)
      at gen 2, carrying that id.

`tests/test_monitor_status_server_live.py` → `EnsureTests`:
- `test_relative_xdg_runtime_dir_starts`: env `XDG_RUNTIME_DIR="run"`
  (relative to `self.base`), cwd `self.base`, default project root (the repo,
  a different cwd). `ensure` reports `STARTED` with
  `sock == <self.base>/run/aitasks/...`, and `path` prints the same absolute
  path. On the old code this was `UNAVAILABLE:server_failed`.

### Post-phase (risk mitigations)

1. [measure_snapshot_encode_cost] Time `sp.encode(encoder.snapshot())` with a
   realistic frame: 30 agent panes × ~8 KB content plus shadows, built with the
   test helpers. Use `timeit`, take the median of 20 runs, and record the
   number in Final Implementation Notes. If it is over 20 ms per commit, stop
   and report to the user before committing. Do not add an optimization
   silently.

## Verification

- `python3 -m pytest tests/test_monitor_status_server.py tests/test_monitor_status_server_live.py tests/test_monitor_status_restart.py tests/test_monitor_status_client.py -q`
  (or unittest when pytest is absent), plus `bash tests/test_monitor_server_restart_hook.sh`.
- Pre-fix control: export HEAD's `.aitask-scripts/` into a scratch directory
  (`git archive HEAD .aitask-scripts | tar -x -C <scratch>`), copy the new test
  files there, and run them against the old code. Never stash and never
  git-restore the shared tree. Each test is classified as follows; a
  regression test must fail on its own assertion, not on an import or fixture
  error, and a positive control must pass on both versions:

  | test | old code | new code | class |
  |---|---|---|---|
  | `runtime_dir_is_absolute_for_relative_xdg_and_home` | fail | pass | regression |
  | `runtime_dir_keeps_filesystem_meaning_of_dotdot`, relative input (`link/..`) | fail (relative result) | pass | regression |
  | `runtime_dir_keeps_filesystem_meaning_of_dotdot`, absolute input | pass | pass | positive control: guards against an `abspath` rewrite |
  | `spawn_gets_absolute_socket_and_project_root` | fail | pass | regression |
  | `relative_project_root_in_deleted_cwd_is_unavailable` | fail (spawns with a relative root) | pass | regression |
  | `non_contention_flock_error_is_unavailable` | fail (raises) | pass | regression |
  | `oversized_delta_commits_nothing_and_leaves_no_gap` | fail | pass | regression |
  | `unsnapshottable_state_is_not_adopted` | fail | pass | regression |
  | `long_id_reply_boundary_refuses_below` | fail | pass | regression |
  | `long_id_reply_boundary_serves_above` | pass | pass | positive control: the reserve is not over-strict |
  | live `relative_xdg_runtime_dir_starts` | fail (`server_failed`) | pass | regression |

  The `..` test is split into two methods, one per input, so the table's rows
  map to separate test results.
- `bash tests/run_all_python_tests.sh --test-dir tests` and check the last
  verdict line.
- Step 9 (Post-Implementation): archival on the current branch (no merge).

## Risk

### Code-health risk: low
- `_commit` now encodes the full snapshot on every tick and partial refresh, so each commit costs more CPU · severity: low · → mitigation: inline post-phase measure_snapshot_encode_cost
- `runtime_dir()` is shared with the stdlib-only restart hook (`status_restart.py`). Absolutizing it changes that consumer's paths too, but only for relative environments, and it stays stdlib-only · severity: low · → mitigation: none

### Goal-achievement risk: low
- Keeping the filesystem meaning of `..` diverges from Go's `filepath.Abs`
  (lexical `Clean`) for symlink-then-`..` runtime dirs. The two ports would
  then pick different socket paths in that rare environment · severity: low ·
  → mitigation: none (Step 8e advisory note to aitasks_go#47_5)

### Planned mitigations
- timing: post-phase | name: measure_snapshot_encode_cost | type: performance | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: per-commit full-snapshot encode CPU cost | desc: time the snapshot encode on a realistic 30-pane frame; report before committing if over 20 ms per commit
