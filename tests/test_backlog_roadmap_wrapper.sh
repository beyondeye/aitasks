#!/usr/bin/env bash
# test_backlog_roadmap_wrapper.sh - aitask_backlog_roadmap.sh's provenance label.
#
# The trail's generator.agent_string comes from --agent-string. roadmap_run.py
# has no literal default for it (a literal goes stale on every model bump); the
# WRAPPER injects the framework's DEFAULT_AGENT_STRING ahead of the caller's
# argv, relying on argparse keeping the LAST value of a repeated option.
#
# A parser unit test cannot see a wrapper that forgets the injection or places
# it after "$@", so this runs the real wrapper with AIT_PYTHON pointed at a stub
# interpreter. The stub hands the argv the wrapper built to the REAL
# roadmap_run.build_parser() and prints the agent_string it resolves to — the
# provenance value the real pipeline would record — without running the
# pipeline itself.
#
# ROADMAP_WRAPPER_UNDER_TEST (optional) names another copy of the wrapper; it
# exists only so a pre-fix / mutant control can be run against this file.
#
# Run: bash tests/test_backlog_roadmap_wrapper.sh
set -u

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck source=lib/asserts.sh
. "$PROJECT_DIR/tests/lib/asserts.sh"
# shellcheck source=../.aitask-scripts/lib/python_resolve.sh
. "$PROJECT_DIR/.aitask-scripts/lib/python_resolve.sh"

PASS=0
FAIL=0
TOTAL=0

WRAPPER="${ROADMAP_WRAPPER_UNDER_TEST:-$PROJECT_DIR/.aitask-scripts/aitask_backlog_roadmap.sh}"
REAL_PY="$(resolve_python)"
[[ -n "$REAL_PY" ]] || { echo "FATAL: no python interpreter"; exit 1; }
export REAL_PY

WORK="$(mktemp -d "${TMPDIR:-/tmp}/roadmap-wrapper-XXXXXX")"
trap 'rm -rf "$WORK"' EXIT

# The stub: interpreter probes (-c, --version) go straight to the real python;
# a script invocation is parsed by that script's own build_parser().
cat > "$WORK/python" <<'STUB'
#!/usr/bin/env bash
if [[ "${1:-}" == -* ]]; then exec "$REAL_PY" "$@"; fi
exec "$REAL_PY" - "$@" <<'PY'
import importlib.util
import os
import sys

script = sys.argv[1]
sys.path.insert(0, os.path.dirname(script))
spec = importlib.util.spec_from_file_location("roadmap_run_under_test", script)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
print("AGENT_STRING:" + mod.build_parser().parse_args(sys.argv[2:]).agent_string)
PY
STUB
chmod +x "$WORK/python"

# run_wrapper [args...]: the wrapper under the stub, with dummy required args
# (parse_args opens none of them). Extra env comes from the caller.
run_wrapper() {
    AIT_PYTHON="$WORK/python" bash "$WRAPPER" \
        --narrative "$WORK/n.json" --owner t1 --out "$WORK/o.json" "$@" 2>&1 \
        | grep '^AGENT_STRING:' || true
}

# --- (a) the shared default is injected ---------------------------------------
out="$(DEFAULT_AGENT_STRING=claudecode/sentinel_x run_wrapper)"
assert_eq "(a) no --agent-string: the shared default is the provenance" \
    "AGENT_STRING:claudecode/sentinel_x" "$out"

# --- (b) the caller's override wins over the injected default ----------------
out="$(DEFAULT_AGENT_STRING=claudecode/sentinel_x run_wrapper --agent-string claudecode/override_y)"
assert_eq "(b) an explicit --agent-string wins over the injected default" \
    "AGENT_STRING:claudecode/override_y" "$out"

# --- (c) unset env: the value lib/agent_string.sh ships ------------------------
shipped="$(env -u DEFAULT_AGENT_STRING bash -c 'source "$1"; printf %s "$DEFAULT_AGENT_STRING"' \
    _ "$PROJECT_DIR/.aitask-scripts/lib/agent_string.sh")"
assert_exit_zero "(c) lib/agent_string.sh defines a default" test -n "$shipped"
out="$(env -u DEFAULT_AGENT_STRING AIT_PYTHON="$WORK/python" bash "$WRAPPER" \
    --narrative "$WORK/n.json" --owner t1 --out "$WORK/o.json" 2>&1 | grep '^AGENT_STRING:' || true)"
assert_eq "(c) unset env: the shipped default is the provenance" \
    "AGENT_STRING:$shipped" "$out"

echo ""
echo "Results: $PASS passed, $FAIL failed, $TOTAL total"
[[ "$FAIL" -eq 0 ]]
