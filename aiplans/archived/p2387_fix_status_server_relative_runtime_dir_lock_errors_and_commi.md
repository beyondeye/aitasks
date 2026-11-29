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

## Post-Review Changes

### Change Request 1 (2026-11-29 11:05)
- **Requested by user:** two review concerns, to verify and address if valid.
  (1) [medium, blocking] With an absolute `runtime_dir()`, `status_restart.args_match`
  searches argv for the absolute spelling. A server the old code started with a
  relative `XDG_RUNTIME_DIR` (from its project root) has a relative `--socket`
  token, so `status` lost its PID, `restart` said `RETIRE_FAILED:unverified`
  and the owner-scoped upgrade retire said `SKIPPED`. (2) [low, follow-up]
  `StreamEncoder.copy()` claimed independence but shares member values, which
  `update()` also returns inside the delta.
- **Changes made:** (1) Confirmed: a control with HEAD's `status_restart.py`
  reproduced all three outcomes. In `status_restart.py`, a relative `--socket`
  token now matches when it names the absolute socket from THAT process's own
  working directory, read from the process (`/proc/<pid>/cwd`, else `lsof`).
  The cwd is looked up only for args that carry a relative token. An unreadable
  cwd matches nothing (fail closed: `unverified` or `STALE`). `Proc` carries the
  cwd. `retire_one` re-reads the cwd with the args before SIGTERM
  (`RETIRE_FAILED:<sock>|cwd_unavailable` when it is gone, and nothing is
  signalled). `pid_gone` matches against the verified cwd, so a live legacy
  server is never reported gone right after the signal. `describe` uses the
  matched index. Spellings matched: exact, `rel`, `./rel`. (2) Confirmed;
  docstring only, since the server only serializes returned state: the copy
  isolates `update()` calls, the member values are shared, and callers must
  treat returned deltas and snapshots as read-only.
- **Files affected:** `.aitask-scripts/monitor/status_restart.py`,
  `.aitask-scripts/monitor/status_protocol.py`,
  `aidocs/framework/monitor_status_protocol.md` (Restart steps 1, 3, 4),
  `tests/test_monitor_status_restart.py` (`RelativeArgvTests`, 8 tests;
  `run_cli` hoisted to module level).
- **Verification:** with HEAD's `status_restart.py`, the 3 real-process
  transition tests fail with exactly the reported outcomes (`pid '-'`,
  `RETIRE_FAILED|unverified`, `SKIPPED|unverified`). The 4 new-API tests error
  on the old signatures. The different-cwd negative (positive control) passes
  on both. With the fix: 31/31 in the restart tests, 184 across the monitor
  suites, and the restart hook 13/13.
- **Concern resolutions:** (1) fixed (status_restart.py plus spec Restart
  steps 1/3/4). (2) fixed (`StreamEncoder.copy` docstring; no isolation was
  added because no caller mutates returned state).

### Change Request 2 (2026-11-29 12:10)
- **Requested by user:** three review concerns, to verify and address if valid.
  (1) [medium, blocking] The relative matcher sliced the absolute target at the
  process's cwd prefix, so a server started with `--socket ../run/test.sock`
  was found only through the anchored spelling, not the direct absolute path
  of the same socket. (2) [low] After SIGTERM, `pid_gone` read the args against
  the saved cwd, so a reused pid with the same relative argv in another cwd was
  reported `still_running`. (3) [low] The `copy()` contract omitted `frame()`,
  which exposed the held `discovery` dict.
- **Changes made:** (1) Confirmed. `match_index` keeps the exact-spelling match
  (the only one that handles a path with whitespace). Otherwise it takes the
  token after `serve --socket` and resolves it: an absolute token as is, a
  relative one against the process's own cwd, and with no cwd no match. It is
  then compared with `<sock>` by `realpath` (`_same_path`), so every spelling
  of the same filesystem path matches, and `..`/symlinks resolve on the
  filesystem. Owner verification is unchanged (`_owned`). `_spellings` was
  removed. (2) Confirmed. `pid_gone(..., cwd_of=)` re-reads the pid's CURRENT
  cwd for relative args, and an unreadable cwd is "not gone" (conservative);
  `retire_one` passes `cwd_of`. (3) Confirmed. `frame_from_members` now
  deep-copies `discovery`, so every member it returns is detached, and the
  `copy()` docstring says `frame()` is safe to edit.
- **Files affected:** `.aitask-scripts/monitor/status_restart.py`,
  `.aitask-scripts/monitor/status_protocol.py`,
  `aidocs/framework/monitor_status_protocol.md` (Restart steps 1 and 4),
  `tests/test_monitor_status_restart.py` (+4 tests, `pid_gone` test moved to
  `cwd_of`, more `args_match` cases), `tests/test_monitor_status_server.py`
  (`EncoderCopyTests`).
- **Verification:** mutants (lexical-only `_same_path`; `frame_from_members`
  without the deep copy) fail the direct-spelling, owner-scoped direct-listing,
  `args_match` and frame-detachment tests. With the fix: 286 across the
  monitor/protocol/recording suites, the restart tests 35/35, and the restart
  hook 13/13.
- **Concern resolutions:** (1) fixed (status_restart.py plus spec Restart step 1).
  (2) fixed (`pid_gone` plus spec step 4). (3) fixed (detached in
  `frame_from_members`; docstring).

### Change Request 3 (2026-11-29 12:55)
- **Requested by user:** two review concerns, to verify and address if valid.
  (1) [medium, blocking] The alternate-spelling branch read the socket argument
  only up to the first whitespace of ps's joined args, so a legacy server under
  a relative runtime dir containing a space was found by the old exact match
  but not by `describe` on the new absolute path. (2) [low] Non-strict
  `realpath` treated a path through a nonexistent directory followed by `..`
  as the reachable direct path.
- **Changes made:** (1) Confirmed. `match_index` tries the argument at every
  token end (`_token_ends`: each whitespace boundary after the flag, and the
  end), so a path containing spaces is read whole. The owner check is applied
  per occurrence, as before. (2) Confirmed. `_same_path` (realpath) is replaced
  by `_same_file`: both paths must `stat` to one device and inode, which is
  positive evidence through the kernel's own traversal, so an untraversable
  path never matches. For the exit wait, where missing evidence must stay
  conservative, `pid_gone(..., verified=(args, cwd))` treats args identical to
  those verified before the signal, from the same current cwd, as the same
  live process, even after a graceful server unlinked its socket and `stat`
  has nothing to compare. `retire_one` passes `verified`.
- **Files affected:** `.aitask-scripts/monitor/status_restart.py`,
  `aidocs/framework/monitor_status_protocol.md` (Restart steps 1 and 4),
  `tests/test_monitor_status_restart.py` (`test_relative_spellings` moved to
  real files; +3 tests: a space in the runtime dir end to end through
  `describe` and the owner-scoped CLI, an untraversable `nope/..` spelling,
  and the verified process with its socket unlinked; two fake-path tests moved
  onto real files).
- **Verification:** three mutants, each caught by its targeted test: a
  first-space-only token, non-strict `realpath` in place of `stat`, and no
  verified-identity check. With the fix: restart 38/38, 2212
  monitor/minimonitor/applink tests, and the restart hook 13/13.
- **Concern resolutions:** (1) fixed (status_restart.py plus spec step 1).
  (2) fixed (`_same_file` plus the `verified` exit-wait identity; spec steps
  1 and 4).

### Change Request 4 (2026-11-29 13:40)
- **Requested by user:** [medium, blocking] Guessing argument boundaries at
  whitespace in ps's joined args is ambiguous: with real servers on `d/s.sock`
  and `d/s.sock x`, the lookup for one returned both pids, and a relative
  runtime dir beginning with whitespace returned no pid. Use argument
  boundaries the process itself preserves, or independent evidence, keeping
  the file-identity and ownership checks; cover distinct sockets and leading
  whitespace.
- **Changes made:** Confirmed: the round-3 matcher (kept in a scratch mutant)
  fails both new real-server tests with exactly the reported outcomes.
  `status_restart.py` now matches on the process's own evidence:
  `process_evidence(pid)` returns `(argv, cwd)` from `/proc/<pid>/cmdline`
  (NUL-separated, so arguments stay whole) and `/proc/<pid>/cwd`. It returns
  `None` when argv cannot be read, and an empty argv for a zombie.
  - `argv_index` / `argv_match` need `serve --socket <arg>` adjacent in that
    argv, with `<arg>` equal to `<sock>` or `_same_file` (stat device and inode;
    a relative arg is joined to the process's cwd and matches nothing without
    one). The owner is the argument right before `serve`.
  - `ps` only lists the candidates (rows containing `serve --socket`). For each
    one the exact argv decides when it is readable. Otherwise the HEAD-identical
    exact-spelling text match (`args_match`) is the fallback, so on a platform
    without `/proc` no alternate spelling is ever guessed (fail closed) and the
    `lsof` cwd fallback is gone.
  - `retire_one` re-verifies with the same kind of evidence
    (`RETIRE_FAILED|evidence_unavailable` when argv can no longer be read).
    `pid_gone(..., inspect=, verified=)` treats evidence identical to the
    verified evidence as the same live process, unreadable evidence as not
    gone, and an empty argv as gone. `describe` takes the script from argv.
  - `_inspector` gives a faked process table (a non-default `ps`) no real
    `/proc` evidence, which keeps the fake-ps tests hermetic.
    `InspectionFailureTests` passes `inspect=` explicitly, since it drives the
    real `run_ps`.
  - Removed: the `_token_ends` boundary guessing, the relative-token regex,
    `process_cwd` and its `lsof` fallback.
- **Files affected:** `.aitask-scripts/monitor/status_restart.py`,
  `aidocs/framework/monitor_status_protocol.md` (Restart steps 1, 3 and 4
  rewritten), `tests/test_monitor_status_restart.py` (`RelativeArgvTests` moved
  to `inspect=`; new: distinct sockets whose joined args overlap, a leading
  whitespace runtime dir, the no-`/proc` fallback, a zombie with no argv, and
  argv spelling and owner cases).
- **Verification:** the round-3 matcher fails the two new real-server tests
  (`'<pid1>,<pid2>' != '<pid1>'`, `'-' != '<pid>'`), and the earlier rounds'
  real-server tests pass on both. With the fix: restart 42/42, 2216
  monitor/minimonitor/applink tests, and the restart hook 13/13.
- **Concern resolutions:** fixed (status_restart.py, spec Restart steps 1/3/4).
  Platform note: without `/proc` (macOS), a server that the old code started
  with a relative runtime dir is reported `unverified` / `SKIPPED`, the
  fail-closed outcome, and is stopped by hand or by its idle grace.

### Change Request 5 (2026-11-29 14:20)
- **Requested by user:** (1) [medium, blocking] Without readable `/proc` argv
  (macOS), the fallback compares the absolute socket with ps text, so a
  legacy relative server loses its pid and the owner-scoped retire says
  `SKIPPED:unverified`; several real-process tests assumed `/proc` with no
  platform guard. Preserve legacy recognition with reliable process evidence
  and test both platform paths. (2) [medium, blocking] In the exit wait, with
  the relative argv readable but the cwd not, the evidence differs from the
  verified pair, `argv_match` fails, and a live process is reported gone.
- **Changes made:** (1) Confirmed. `process_evidence` now has a macOS backend:
  argv from `sysctl(KERN_PROCARGS2)` through ctypes (`_darwin_argv`), parsed by
  the pure `parse_procargs2` (native int argc, exec path, NUL padding, argc
  NUL-terminated arguments), and the cwd from `lsof -a -p <pid> -d cwd -Fn`
  (`_lsof_cwd`, the `n/<path>` field). Backend selection goes through
  `_has_proc()` / `_platform()`. A platform with neither backend keeps the
  fail-closed exact-spelling fallback. The real-process alternate-spelling
  tests carry `requires_process_evidence` (skip with a reason where the
  platform has no backend). (2) Confirmed. `pid_gone`: when a relative socket
  argument is read without a cwd, it stays unknown (not gone). When argv
  cannot be read, it falls back to ps, and only ps args without
  `serve --socket` (a zombie, a recycled pid) count as gone; unreadable ps
  stays unknown.
- **Files affected:** `.aitask-scripts/monitor/status_restart.py`,
  `aidocs/framework/monitor_status_protocol.md` (Restart steps 1 and 4),
  `tests/test_monitor_status_restart.py` (`requires_process_evidence` guard;
  partial-evidence and ps-fallback wait tests; `EvidenceBackendTests`: the
  procargs2 parser, malformed buffers, darwin plumbing with the syscall
  stubbed, no backend; `NoBackendFallbackTests`: real servers through the
  default inspector with no backend).
- **Verification:** mutants (partial-evidence branch removed; unreadable-argv
  back to a bare "not gone") each fail their targeted test. With the fix:
  restart 50/50, 2224 monitor/minimonitor/applink tests, and the restart hook
  13/13. **Not verified on macOS:** this host is Linux, so the ctypes
  `sysctl(KERN_PROCARGS2)` call itself never ran. Its parser and plumbing are
  tested with synthetic buffers and a stubbed syscall, and any failure of the
  call returns `None`, which is the fail-closed fallback.
- **Concern resolutions:** (1) fixed (macOS backend plus platform guard and
  both-path tests); the macOS syscall is unverified on real hardware.
  (2) fixed (`pid_gone` partial evidence).

### Change Request 6 (2026-11-29 14:55)
- **Requested by user:** [medium, blocking] The pre-signal recheck treated
  partial evidence (the same relative argv readable, the cwd not) as `STALE`.
  With a live legacy server it sent no signal, while the socket kept
  accepting, and the upgrade hook does not report `STALE`, so a failed restart
  passed in silence. Apply the exit wait's partial-evidence rule before
  signalling, return `RETIRE_FAILED:evidence_unavailable`, and cover it
  separately from losing the whole argv.
- **Changes made:** Confirmed: the previous recheck fails both new tests.
  `retire_one`'s recheck now treats evidence with a cwd of `None` whose argv
  does not match exactly and carries a relative socket argument (the same
  predicate as `pid_gone`) like unreadable argv: `STALE` only when
  `kill(pid, 0)` proves the pid gone, otherwise
  `RETIRE_FAILED:<sock>|evidence_unavailable`, with nothing signalled.
- **Files affected:** `.aitask-scripts/monitor/status_restart.py`,
  `aidocs/framework/monitor_status_protocol.md` (Restart step 3),
  `tests/test_monitor_status_restart.py`: a faked-table test separate from the
  whole-argv test, and a live legacy server whose cwd is withheld on the
  recheck only, asserting no signal and that the socket still accepts. The
  inspector stub is keyed by the server's pid, because discovery also inspects
  every other `serve --socket` process on the host.
- **Verification:** the mutant with the previous recheck fails both new
  tests. With the fix: restart 52/52, 2226 monitor/minimonitor/applink tests,
  and the restart hook 13/13.
- **Concern resolutions:** fixed (`retire_one` recheck plus spec step 3).

## Final Implementation Notes
- **Actual work done:** All three upstream defects are fixed as planned.
  - `status_paths.runtime_dir()` returns an anchored absolute path
    (`.absolute()`: no `..` collapsing).
  - `ensure_server` makes the project root absolute inside the spawn `try`,
    after the running-server probe, and maps a cwd-less `OSError` to
    `unsafe_runtime_dir:<e>` and a non-contention `flock` error to
    `lock_failed:<e>`.
  - `_commit` builds the next generation on `StreamEncoder.copy()` and adopts
    it only once the delta and the largest legal snapshot reply (an id of
    `MAX_ID_CHARS` control characters) both encode.

  Six review rounds then hardened a consequence the plan had not foreseen:
  `status_restart.py`'s server identification now that every caller passes an
  absolute socket. It matches on the process's own exact argv and cwd
  (`process_evidence`: `/proc` on Linux; `sysctl(KERN_PROCARGS2)` plus
  `lsof -Fn` on macOS), with `stat` device/inode identity for an alternate
  spelling, and HEAD's exact-spelling text match as the fail-closed fallback.
  Partial or missing evidence stays unknown in the pre-signal recheck
  (`RETIRE_FAILED|evidence_unavailable`) and in the exit wait (not gone).
  Evidence identical to the verified evidence means alive.
  `frame_from_members` now detaches `discovery`.
- **Deviations from plan:** The plan never touched `status_restart.py`. It was
  changed because of review Change Requests 1–6 (see Post-Review Changes);
  absolutizing `runtime_dir()` would otherwise have stopped `status`,
  `restart` and the upgrade hook from recognising servers started by the old
  code with a relative runtime dir. `StreamEncoder.copy()`'s contract and
  `frame_from_members`' detachment came from the same review.
- **Issues encountered:**
  - The `..` semantics review moved the design from `os.path.abspath` to
    `Path.absolute()`.
  - Guessing argument boundaries in ps's joined args was found ambiguous
    (overlapping socket names, leading whitespace), which led to exact argv
    from the process.
  - Non-strict `realpath` accepted untraversable paths, which led to `stat`
    identity.
  - A live-server test had to key its inspector stub by pid, because
    discovery also inspects other sessions' real monitor servers on this
    host.
  - The full Python suite reports 3 failures not caused by t2387:
    `test_metadata_writer_inventory` (also fails on HEAD) and two
    `test_shadow_disposition_surfaces` tests (another session's uncommitted
    edit to `website/content/docs/workflows/shadow-agent.md`).
- **Key decisions:**
  - `.absolute()` over `abspath` (the checked directory is the used one). This
    diverges from Go's `filepath.Abs` only for symlink-then-`..`, so an
    advisory note goes to aitasks_go#47_5.
  - The worst-case reply id is validated as a real message, not computed as
    byte arithmetic.
  - Process evidence over ps text; ps only lists candidates.
  - No untested `lsof`-only heuristics on Linux.
  - The macOS `sysctl` path is implemented but has not run on real hardware.
    Its parser and plumbing are tested with synthetic buffers and a stubbed
    syscall, and any failure falls back to fail-closed.
  - Snapshot preflight cost: a 1.35 ms median per commit on a 312 KB frame
    (30 panes + 5 shadows × ~8 KB), well under the 20 ms threshold (post-phase
    mitigation `measure_snapshot_encode_cost`, done).
  - The `path` / `status` verbs can still raise for `XDG_RUNTIME_DIR=.` or a
    relative `HOME` in a deleted cwd. They make no "never raises" promise and
    are left as they are.
- **Documentation review:** `aidocs/framework/monitor_status_protocol.md`:
  level=findings:1, prose=ok, reader=not-run(untagged), claims=ok (7 rounds,
  final evidence after Change Request 6). Unresolved finding: the page sets no
  `depth` field. Disposition: left as it is, pre-existing; none of the 35
  `aidocs/framework/*.md` design docs carry frontmatter. No page was deleted
  or renamed. The 25 dirty website pages from other sessions were excluded by
  the user.
- **Upstream defects identified:**
  - `.aitask-scripts/monitor/status_server.py:246-256 — _remove_stale_socket lets an OSError other than FileNotFoundError from lstat/unlink (e.g. EACCES on a runtime dir made unreadable) escape ensure_server, breaking its "never raises" contract (only Unavailable is caught at :406-409)`
  - `tests/test_metadata_writer_inventory.py:186 — .aitask-scripts/lib/doc_review_record.py (from t2369) writes under aitasks/metadata but is not classified in WIRED / KNOWN_UNCOMMITTED / PINNED_FILES, so NewWriterTripwire.test_no_unclassified_file_writes_metadata fails on HEAD`
