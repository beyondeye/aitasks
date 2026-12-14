#!/usr/bin/env bash
# Regenerate the real-tmux soft-wrap goldens for t2526.
#
# For every fixture in fixtures/*.txt and every width W in WIDTHS, this prints
# the fixture into a detached pane on a PRIVATE tmux server and records two
# captures of the same pane:
#
#   <fixture>_<W>_<mode>.raw     capture-pane -p -e  (the tick capture's argv,
#                                TmuxMonitor._capture_args, minus -t/-S)
#   <fixture>_<W>_<mode>.joined  capture-pane -p -J  (the -J shape
#                                concern_parser's forgiving readers expect)
#
# <mode> is `written` (the pane was W wide when the text was printed) or
# `reflowed` (printed at 80 columns, then the window resized to W — how a
# shadow pane actually acquires soft wraps). Run from anywhere:
#
#     bash tests/data/concern_wrap/generate.sh
#
# Isolation: its own `-L` socket under a scratch TMUX_TMPDIR, `-f /dev/null`,
# and `kill-server` on that socket only. It never touches the user's server.
# Test data tooling, not framework code — the tmux gateway rule
# (tests/test_no_raw_tmux.sh) scopes `.aitask-scripts/` only.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WIDTHS=(80 40 32 31 30)
SOCK="ait_t2526_$$"
SCRATCH="$(mktemp -d "${TMPDIR:-/tmp}/concern_wrap.XXXXXX")"
export TMUX_TMPDIR="$SCRATCH"
unset TMUX

t() { tmux -L "$SOCK" -f /dev/null "$@"; }

cleanup() {
  t kill-server >/dev/null 2>&1 || true
  rm -rf "$SCRATCH"
}
trap cleanup EXIT

# Wait until the pane shows the fixture's last line, so the capture is complete.
wait_for() {
  local target=$1 needle=$2 i
  for ((i = 0; i < 100; i++)); do
    if grep -qF -- "$needle" <<<"$(t capture-pane -p -J -t "$target" -S -200)"; then
      return 0
    fi
    sleep 0.05
  done
  echo "timed out waiting for '$needle' in $target" >&2
  return 1
}

capture() {
  local target=$1 out=$2
  t capture-pane -p -e -t "$target" -S -200 >"$out.raw"
  t capture-pane -p -J -t "$target" -S -200 >"$out.joined"
}

n=0
for fixture in "$HERE"/fixtures/*.txt; do
  name="$(basename "$fixture" .txt)"
  last="$(tail -n 1 "$fixture")"
  for w in "${WIDTHS[@]}"; do
    n=$((n + 1))
    # written: the pane is W wide while the text is printed.
    t new-session -d -s "w$n" -x "$w" -y 60 "cat '$fixture'; exec sleep 600"
    wait_for "w$n" "$last"
    capture "w$n" "$HERE/${name}_${w}_written"
    t kill-session -t "w$n"
    # reflowed: printed at 80, then resized to W.
    t new-session -d -s "r$n" -x 80 -y 60 "cat '$fixture'; exec sleep 600"
    wait_for "r$n" "$last"
    t resize-window -t "r$n" -x "$w" -y 60
    sleep 0.2
    capture "r$n" "$HERE/${name}_${w}_reflowed"
    t kill-session -t "r$n"
  done
done

echo "wrote $((n * 4)) captures under $HERE with $(tmux -V)"
echo "(update the tmux version recorded in README.md if it changed)"
