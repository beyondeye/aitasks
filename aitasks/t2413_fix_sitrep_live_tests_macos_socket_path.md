---
priority: medium
effort: low
depends: []
issue_type: test
status: Ready
labels: [tests, tmux, sitrep, macos]
anchor: 2412
followup_kind: upstream_defect
created_at: 2026-12-02 11:17
updated_at: 2026-12-02 11:17
---

Two sitrep window live tests cannot start their private tmux server on macOS.
The socket path they build is longer than the AF_UNIX `sun_path` limit
(about 104 bytes), so every `tmux -L <sock>` call fails with
`error connecting to … (File name too long)`. This is the t1729 / t2142
problem that `tests/lib/tmux_isolation.sh` already documents and works around.

Found while running the c256 live tmux tests (t2412) on macOS (Darwin 24.6.0,
tmux 3.6a, commit 95f617310b6b2dcabd8be4d611920f2aae2bb82c).

## Affected tests

- `tests/test_sitrep_window_hook_live.sh` (lines 51-55). It **fails** with
  `Results: 4 passed, 4 failed, 8 total`. The 4 passes are vacuous: with no
  server, `list-panes` prints nothing, so "the dead agent pane is removed" and
  "the TUI and the companion stay" compare empty to empty and pass.
- `tests/test_sitrep_window_live.sh` (lines 80-83). It has the same pattern and
  a socket name of the same length. Every case fails, and case C then **hangs
  forever**: it waits for the held spawn's `spawn:after_lookup` handshake, but
  that spawn never ran. It was stopped after 37 minutes.

## Cause

```bash
FIX="$(mktemp -d "${TMPDIR:-/tmp}/ait_sitrep_hook_XXXXXX")"
FIX="$(cd "$FIX" && pwd -P)"          # /var -> /private/var adds 8 bytes
export TMUX_TMPDIR="$FIX"
SOCK="ait_sitrep_hook_$$"
```

macOS `$TMPDIR` is `/var/folders/<hash>/<hash>/T/`. After `pwd -P` the socket is
`/private/var/folders/fm/8d6tp68547b7g9dx6q79wzzw0000gn/T/ait_sitrep_hook_Mo9T8x/tmux-501/ait_sitrep_hook_97869`,
which is 110 bytes.

The four frozen-agents / cleanup-parity live tests use `${TMPDIR:-/tmp}` too,
but they pass on the same machine because their socket paths are shorter.

## Evidence that the test body is sound

The same machine and commit, with `TMPDIR=/tmp bash tests/test_sitrep_window_hook_live.sh`,
gives `Results: 8 passed, 0 failed, 8 total`.

## Suggested fix

Put the fixture dir that becomes `TMUX_TMPDIR` under `/tmp` (not `$TMPDIR`), as
`tmux_isolation.sh` does for its own socket dir. Or keep only the tmux socket
dir under a short `/tmp/ait_*` path and leave the repo fixture where it is.
Keep the trap cleanup.

Also consider these, in scope for this task:
- A fail-fast check after `T new-session`: if the private server did not start,
  print a clear FAIL and exit instead of running the cases against nothing. That
  removes the vacuous passes and the case-C hang.
- A sweep for the same pattern in the other `*live*.sh` tests that export
  `TMUX_TMPDIR="$(mktemp -d "${TMPDIR:-/tmp}/…")"` with a long socket name. They
  pass today only because their paths happen to be short.

## Verification

- On macOS with the default `$TMPDIR`, both tests pass with no `TMPDIR`
  override, from a plain terminal with the `-L ait` server stopped.
- Pre-fix control: the current code fails or hangs as described above.
