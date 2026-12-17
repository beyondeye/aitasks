#!/usr/bin/env bash
# test_no_lib_to_tui_import.sh — layering guard for the t1217 lib/ promotion.
#
# `.aitask-scripts/lib/` is the shared BASE layer: the TUI packages (board,
# monitor, codebrowser, …) depend on it, and it must not depend on them. Before
# t1217 that direction was inverted — `lib/work_report_gather.py` and
# `lib/trail_gather.py` each put `board/` on `sys.path` purely to import the
# shared frontmatter parser, so moving or renaming `board/task_yaml.py` silently
# broke them. t1217 moved that parser to `lib/task_yaml.py`; this test FAILS if
# any `lib/` module reaches back up into a sibling TUI package.
#
# t1217 left one real inversion standing — `lib/work_report_gather.py` reaching
# `stats/` for `collect_stats`/`DAY_NAMES` — allowlisted so it stayed visible.
# t1235 repaid it by moving that module to `lib/stats_data.py`, so the allowlist
# now holds only the reflection loader, which is not a dependency at all.
#
# The next one was repaid the same way, with no allowlist entry:
# `lib/shadow_approval.py` put `monitor/` on sys.path for the prompt-pattern
# registry and the ANSI stripper. Both moved down to `lib/agent_prompt_patterns.py`
# and `lib/ansi_strip.py`; `monitor/prompt_patterns.py` / `monitor/ansi_utils.py`
# are now aliases of them (each replaces its own sys.modules entry).
#
# A second, narrower check (Test 8) guards that repayment against the import
# shape the scan cannot see: a package-form `from monitor.prompt_patterns import`
# needs no sys.path line naming `monitor`, only the scripts root. It is scoped
# to the repaid module and the two promoted ones ON PURPOSE — other lib modules
# (agent_freeze, agent_frozen_ops, agent_reopen, agent_restore,
# pane_state_probe → monitor.monitor_core; section_viewer → brainstorm) still
# reach up in package form, and widening Test 8 to them would be a separate,
# deliberate change, not a side effect of this one.
#
# Detection scope (documented on purpose — a guard that overclaims is worse than
# one with a known boundary):
#   * A `sys.path` insert/append naming a sibling package directory, in any of
#     the idioms used in this tree: a literal `"board"` / `'board'` element, a
#     `/ "board"` pathlib join, or a `"…/board"` path fragment.
#   * NOT detected: dynamic loading via importlib/`spec_from_file_location` (how
#     `lib/shortcut_scopes.py` deliberately loads TUI modules — it is
#     allowlisted anyway), a package dir reached through a variable whose value
#     is computed at runtime, or an insert built by string concatenation.
#   * Scanned: `.aitask-scripts/lib/*.py` only. `tests/` legitimately puts TUI
#     dirs on sys.path to import the TUI under test.
#
# Run: bash tests/test_no_lib_to_tui_import.sh
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"

# shellcheck source=lib/asserts.sh
. "$PROJECT_DIR/tests/lib/asserts.sh"

PASS=0
FAIL=0
TOTAL=0

# --- Sibling packages lib/ must not reach into -----------------------------
# Every directory under .aitask-scripts/ that is a layer ABOVE lib/. Kept
# explicit rather than derived so adding a new TUI package is a deliberate,
# reviewed edit here.
TUI_PACKAGES=(
  agentcrew applink board brainstorm chat chatlink codebrowser
  diffviewer frozenagent logview monitor scratchpad settings stats syncer
)

# --- Allowlist -------------------------------------------------------------
# Entries are `<lib-relative-file>:<package>` (or `:*` for every package), each
# with the reason it is sanctioned. An entry here means "known and accepted",
# NOT "invisible". t1235 removed the last real inversion
# (`work_report_gather.py:stats`) by moving stats_data into lib/, so what
# remains is the reflection loader — a module whose sys.path setup IS its
# purpose, not a dependency. Adding a genuine dependency entry here should be a
# deliberate, argued edit.
ALLOWLIST=(
  "shortcut_scopes.py:*"        # reflection loader: imports every TUI module by
                                # path to sweep shortcut bindings; the sys.path
                                # setup is its entire purpose, not a dependency
)

# `is_allowed` consults ACTIVE_ALLOWLIST so the negative controls below can
# exercise a synthetic per-package entry without weakening the real one.
ACTIVE_ALLOWLIST=("${ALLOWLIST[@]}")

is_allowed() {
  local file="$1" pkg="$2" entry
  for entry in "${ACTIVE_ALLOWLIST[@]}"; do
    [[ "$entry" == "$file:$pkg" || "$entry" == "$file:*" ]] && return 0
  done
  return 1
}

# scan_dir LIBDIR — emit "<file>:<pkg>:<line>:<text>" for each non-allowlisted
# sys.path insert of a sibling TUI package under LIBDIR. Pure-comment lines are
# dropped so prose naming a package does not trip the guard.
scan_dir() {
  local libdir="$1" f base pkg pattern
  for f in "$libdir"/*.py; do
    [[ -e "$f" ]] || continue
    base="$(basename "$f")"
    for pkg in "${TUI_PACKAGES[@]}"; do
      is_allowed "$base" "$pkg" && continue
      # A sys.path line mentioning the package as a quoted element, a pathlib
      # join, or a path fragment.
      pattern="(\"${pkg}\"|'${pkg}'|/[[:space:]]*\"${pkg}\"|/[[:space:]]*'${pkg}'|/${pkg}[\"'/])"
      grep -nE "sys\.path\.(insert|append)" "$f" 2>/dev/null \
        | grep -vE '^[0-9]+:[[:space:]]*#' \
        | grep -E "$pattern" \
        | sed "s|^|$base:$pkg:|"
      # The two-step idiom: a loop/tuple of sibling dirs fed to sys.path below.
      # Matches `for _sub in (..., "board")` / `_sub_dir = os.path.join(X, pkg)`.
      grep -nE "(for[[:space:]]+_?sub|os\.path\.join|_SCRIPTS_DIR[[:space:]]*/)" "$f" 2>/dev/null \
        | grep -vE '^[0-9]+:[[:space:]]*#' \
        | grep -E "$pattern" \
        | sed "s|^|$base:$pkg:|"
    done
  done
}

# --- Test 1: the real lib/ is clean ----------------------------------------
violations="$(scan_dir "$PROJECT_DIR/.aitask-scripts/lib" | sort -u)"
TOTAL=$((TOTAL + 1))
if [[ -z "$violations" ]]; then
  PASS=$((PASS + 1))
  echo "PASS: no lib/ module reaches into a sibling TUI package"
else
  FAIL=$((FAIL + 1))
  echo "FAIL: lib/ reaches up into a TUI package (layer inversion):"
  printf '  INVERSION: %s\n' "$violations"
  echo "  -> move the shared code down into lib/ (as t1217 did for task_yaml),"
  echo "     or, if genuinely sanctioned, add '<file>:<pkg>' to ALLOWLIST with a reason."
fi

# --- Negative controls: prove the scanner can actually fail -----------------
# Without these, a scanner whose pattern never matches anything would pass
# Test 1 forever and pin nothing.
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
mkdir -p "$TMP/lib"

# (2) a fresh lib/ module inserting board/ is flagged.
cat >"$TMP/lib/bad_module.py" <<'PY'
import os
import sys

_SCRIPTS_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(_SCRIPTS_DIR, "board"))
from task_yaml import parse_frontmatter  # noqa: E402
PY
neg="$(scan_dir "$TMP/lib" | sort -u)"
assert_contains "negative: rogue lib/ module inserting board/ is flagged" \
  "bad_module.py" "$neg"
assert_contains "negative: the offending package is named in the report" \
  ":board:" "$neg"

# (3) exactly one file is flagged — the scanner is not matching indiscriminately.
neg_files="$(printf '%s\n' "$neg" | cut -d: -f1 | sort -u | grep -c .)"
assert_eq "negative: exactly one file flagged" "1" "$neg_files"

# (4) an allowlisted file making the SAME reach is not flagged.
cp "$TMP/lib/bad_module.py" "$TMP/lib/shortcut_scopes.py"
neg_allow="$(scan_dir "$TMP/lib" | sort -u)"
assert_not_contains "allowlisted reflection loader is not flagged" \
  "shortcut_scopes.py" "$neg_allow"

# (5) allowlisting is per-package, not per-file. The real allowlist no longer
#     carries a per-package entry (t1235 repaid the last one), so the semantics
#     are pinned against a SYNTHETIC entry via ACTIVE_ALLOWLIST rather than
#     dropped — a per-package entry added in future must still be per-package.
ACTIVE_ALLOWLIST=("${ALLOWLIST[@]}" "neg_perpkg.py:stats")

cat >"$TMP/lib/neg_perpkg.py" <<'PY'
import os
import sys

_SCRIPTS_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _sub in ("stats",):
    sys.path.insert(0, os.path.join(_SCRIPTS_DIR, _sub))
PY
neg_stats="$(scan_dir "$TMP/lib" | sort -u)"
assert_not_contains "per-package allowlist: neg_perpkg.py -> stats is not flagged" \
  "neg_perpkg.py" "$neg_stats"

cat >"$TMP/lib/neg_perpkg.py" <<'PY'
import os
import sys

_SCRIPTS_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(_SCRIPTS_DIR, "board"))
PY
neg_board="$(scan_dir "$TMP/lib" | sort -u)"
assert_contains "allowlist is per-package: neg_perpkg.py -> board IS flagged" \
  "neg_perpkg.py:board" "$neg_board"

# (5b) the t1235 repayment: with the real allowlist restored, the reach
#      work_report_gather.py used to be allowlisted for is a violation again.
#      Without this, deleting the entry could be mistaken for "the guard no
#      longer looks at work_report_gather.py".
ACTIVE_ALLOWLIST=("${ALLOWLIST[@]}")
cat >"$TMP/lib/work_report_gather.py" <<'PY'
import os
import sys

_SCRIPTS_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _sub in ("stats",):
    sys.path.insert(0, os.path.join(_SCRIPTS_DIR, _sub))
PY
neg_repaid="$(scan_dir "$TMP/lib" | sort -u)"
assert_contains "t1235: work_report_gather.py -> stats is no longer allowlisted" \
  "work_report_gather.py:stats" "$neg_repaid"

# (6) prose / comments naming a package do not trip the guard.
rm -f "$TMP/lib/bad_module.py" "$TMP/lib/work_report_gather.py" \
      "$TMP/lib/neg_perpkg.py" "$TMP/lib/shortcut_scopes.py"
cat >"$TMP/lib/innocent.py" <<'PY'
import sys

# sys.path.insert(0, "board")  <- a comment must NOT trip the guard
TUI_NAMES = ("board", "monitor")  # a data tuple must NOT trip the guard
sys.path.insert(0, "/some/other/place")
PY
neg_prose="$(scan_dir "$TMP/lib" | sort -u)"
assert_eq "comments and data tuples do not trip the guard" "" "$neg_prose"

# --- Test 7: the promoted modules live in lib/, not in a TUI package -------
# The concrete t1217 / t1235 postconditions, asserted directly rather than
# inferred from the scan.
assert_file_exists "task_yaml.py lives in lib/" \
  "$PROJECT_DIR/.aitask-scripts/lib/task_yaml.py"
assert_file_not_exists "task_yaml.py no longer lives in board/" \
  "$PROJECT_DIR/.aitask-scripts/board/task_yaml.py"
assert_file_exists "stats_data.py lives in lib/" \
  "$PROJECT_DIR/.aitask-scripts/lib/stats_data.py"
assert_file_not_exists "stats_data.py no longer lives in stats/" \
  "$PROJECT_DIR/.aitask-scripts/stats/stats_data.py"
# The prompt-pattern registry and the ANSI stripper live in lib/. Their monitor/ paths stay
# as alias shims, so — unlike task_yaml/stats_data — no "not exists" check.
assert_file_exists "agent_prompt_patterns.py lives in lib/" \
  "$PROJECT_DIR/.aitask-scripts/lib/agent_prompt_patterns.py"
assert_file_exists "ansi_strip.py lives in lib/" \
  "$PROJECT_DIR/.aitask-scripts/lib/ansi_strip.py"

# --- Test 8: the shadow_approval repayment has no package-form reach-up ------
# AST, not grep (the test_workflow_phase_standalone.sh Guard 2 precedent): a
# docstring or comment naming `monitor` is not an import. Scoped to the three
# files of the repayment — see the header for why it is not lib-wide.
PY="$(command -v python3 || true)"
# ast_monitor_imports LIBDIR FILE... — print "<file>:<module>" per import whose
# top-level module is a monitor/ package or one of its old flat module names.
# Exits non-zero when any file cannot be read or parsed: a scanner that stopped
# early has not seen the imports after the point it stopped.
ast_monitor_imports() {
  "$PY" - "$@" <<'PYEOF'
import ast
import os
import sys

libdir, names = sys.argv[1], sys.argv[2:]
banned = ("monitor", "prompt_patterns", "ansi_utils")
for name in names:
    with open(os.path.join(libdir, name), encoding="utf-8") as fh:
        tree = ast.parse(fh.read())
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            mods = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            mods = [node.module or ""]
        else:
            continue
        for mod in mods:
            if mod.split(".")[0] in banned:
                print(f"{name}:{mod}")
PYEOF
}
# ast_verdict LIBDIR FILE... — one line: CLEAN, OFFENDERS:<list>, or
# SCANNER_FAILED:<rc>. The exit status is checked HERE, before the output is
# read: output alone cannot tell "no forbidden import" from "the scanner died
# before reaching one", and only a completed scan may yield CLEAN.
ast_verdict() {
  local out rc
  out="$(ast_monitor_imports "$@" 2>/dev/null)"
  rc=$?
  if [[ $rc -ne 0 ]]; then
    echo "SCANNER_FAILED:$rc"
  elif [[ -z "$out" ]]; then
    echo "CLEAN"
  else
    echo "OFFENDERS:$(printf '%s' "$out" | tr '\n' ' ')"
  fi
}
REPAID_FILES=(shadow_approval.py agent_prompt_patterns.py ansi_strip.py)
if [[ -z "$PY" ]]; then
  echo "SKIP: Test 8 needs python3"
else
  assert_eq "repayment: no monitor import in shadow_approval / agent_prompt_patterns / ansi_strip" \
    "CLEAN" "$(ast_verdict "$PROJECT_DIR/.aitask-scripts/lib" "${REPAID_FILES[@]}")"

  # Negative controls. (a) The regression this test exists for: a package-form
  # import appended to a copy of the real file must be reported.
  mkdir -p "$TMP/ast"
  cp "$PROJECT_DIR/.aitask-scripts/lib/shadow_approval.py" "$TMP/ast/shadow_approval.py"
  printf '\nfrom monitor.prompt_patterns import PROMPT_PATTERNS_BY_AGENT  # noqa\n' \
    >>"$TMP/ast/shadow_approval.py"
  assert_eq "negative: package-form monitor import in shadow_approval.py is flagged" \
    "OFFENDERS:shadow_approval.py:monitor.prompt_patterns" \
    "$(ast_verdict "$TMP/ast" shadow_approval.py)"

  # (b) A docstring naming the module is not an import.
  printf '"""from monitor.prompt_patterns import x"""\nimport re\n' >"$TMP/ast/prose_only.py"
  assert_eq "negative: a docstring naming monitor is not an import" \
    "CLEAN" "$(ast_verdict "$TMP/ast" prose_only.py)"

  # (c) A scanner failure never yields a passing verdict. A malformed file is
  # scanned first and a forbidden import sits in the file after it, so the
  # scanner stops before ever seeing that import. The verdict must be the
  # failure, not CLEAN.
  cp "$PROJECT_DIR/.aitask-scripts/lib/agent_prompt_patterns.py" "$TMP/ast/agent_prompt_patterns.py"
  printf '\ndef broken(:\n' >>"$TMP/ast/agent_prompt_patterns.py"
  cp "$PROJECT_DIR/.aitask-scripts/lib/ansi_strip.py" "$TMP/ast/ansi_strip.py"
  printf '\nfrom monitor.ansi_utils import strip_ansi  # noqa\n' >>"$TMP/ast/ansi_strip.py"
  malformed="$(ast_verdict "$TMP/ast" agent_prompt_patterns.py ansi_strip.py)"
  assert_contains "negative: a malformed file makes the scan fail, not pass" \
    "SCANNER_FAILED:" "$malformed"
  # (d) The same for a file that does not exist.
  assert_contains "negative: a missing file makes the scan fail, not pass" \
    "SCANNER_FAILED:" "$(ast_verdict "$TMP/ast" no_such_module.py)"
fi

# --- Summary ---------------------------------------------------------------
echo "Results: $PASS passed, $FAIL failed, $TOTAL total"
if [[ $FAIL -eq 0 ]]; then
  echo "ALL TESTS PASSED"
else
  echo "SOME TESTS FAILED"
  exit 1
fi
