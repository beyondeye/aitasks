#!/usr/bin/env bash
# Live test of the maintenance pass ownership and handoff (t2443).
#
# Real `ait monitor` / `ait minimonitor` entry points and the real status
# server on throwaway tmux servers, with scratch HOME and stores and stub
# helper scripts. Arms A-F and the isolation rules are described in
# tests/lib/maintenance_live_driver.py, which does the work.
#
# Run individually (several minutes; not part of the Python suite):
#   bash tests/test_monitor_maintenance_live.sh
#   ARMS="A D" bash tests/test_monitor_maintenance_live.sh

set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"

if ! command -v tmux >/dev/null 2>&1; then
    echo "SKIP: tmux not installed"
    exit 0
fi

AIT_PYTHON="$(source "$PROJECT_DIR/.aitask-scripts/lib/python_resolve.sh" && require_ait_python)"
exec "$AIT_PYTHON" "$PROJECT_DIR/tests/lib/maintenance_live_driver.py"
