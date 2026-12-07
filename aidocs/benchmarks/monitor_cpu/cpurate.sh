#!/usr/bin/env bash
# cpurate.sh — own and child CPU of processes over a window, from /proc.
#   cpurate.sh --selftest            check the collector against a fixture
#   cpurate.sh [--window S] PID...   one JSON object per pid
# Thin wrapper over procstat.py (which documents the accounting).
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
exec "${AIT_PYTHON:-python3}" "$here/procstat.py" "$@"
