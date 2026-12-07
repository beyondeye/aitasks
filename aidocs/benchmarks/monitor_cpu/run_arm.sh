#!/usr/bin/env bash
# run_arm.sh — one benchmark arm on an isolated tmux server.
#   run_arm.sh --selfcheck                 prove the isolation guards refuse
#   run_arm.sh snapshot --base B           build the scratch project template
#   run_arm.sh arm --base B --name N ...   see `bench.py arm --help`
# Thin wrapper over bench.py. TMUX / TMUX_PANE are dropped here as well as
# inside bench.py, so nothing below can address the tmux server it runs in.
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [[ "${1:-}" == "--selfcheck" ]]; then
  shift
  set -- selfcheck "$@"
fi
exec env -u TMUX -u TMUX_PANE "${AIT_PYTHON:-python3}" "$here/bench.py" "$@"
