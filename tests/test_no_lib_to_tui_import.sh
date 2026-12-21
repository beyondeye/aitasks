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
# A second check (Test 8) guards the import shape the scan cannot see: a
# package-form `from monitor.monitor_core import …` needs no sys.path line
# naming `monitor`, only the scripts root. It parses every `lib/*.py` (AST, so
# prose is never an import) and flags any top-level import of a TUI_PACKAGES
# package or of the old flat names `prompt_patterns` / `ansi_utils`. The
# package-form reach-ups that remain are listed in AST_ALLOWLIST by exact
# `<file>:<module>`, each with its reason, and an entry that no longer matches
# an import fails the test, so a repayment must delete its entry. The
# session-store pane options moved down to `lib/session_pane_options.py`, which
# is why agent_reopen / agent_restore are not on that list.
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
  diffviewer frozenagent logview monitor scratchpad settings sitrep_tui stats
  syncer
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
assert_file_exists "session_pane_options.py lives in lib/" \
  "$PROJECT_DIR/.aitask-scripts/lib/session_pane_options.py"

# --- Test 8: no package-form reach-up anywhere in lib/ ----------------------
# AST, not grep (the test_workflow_phase_standalone.sh Guard 2 precedent): a
# docstring or comment naming `monitor` is not an import.
PY="$(command -v python3 || true)"

# Package-form imports that are known and accepted, as `<file>:<module>`.
# Per module, not per file: the same file importing any other TUI module is
# still flagged.
AST_ALLOWLIST=(
  "agent_freeze.py:monitor.monitor_core"       # drives a TmuxMonitor and reads
                                               # PaneCategory: the monitor engine
  "agent_frozen_ops.py:monitor.monitor_core"   # the frozen-aware pane format and
                                               # classifier are monitor_core's own
  "pane_state_probe.py:monitor.monitor_core"   # a CLI probe of the monitor's own
                                               # _classify_one, by design
  "section_viewer.py:brainstorm.brainstorm_sections"  # renders brainstorm
                                               # sections; moving the parser also
                                               # drags brainstorm_schemas
)

# ast_tui_imports LIBDIR — print "<file>:<module>" per top-level import, in
# any `LIBDIR/*.py`, whose first dotted component is a TUI package or an old
# flat monitor module name. Exits non-zero when any file cannot be read or
# parsed: a scanner that stopped early has not seen the imports after the
# point it stopped.
ast_tui_imports() {
  "$PY" - "$1" "${TUI_PACKAGES[@]}" prompt_patterns ansi_utils <<'PYEOF'
import ast
import glob
import os
import sys

libdir, banned = sys.argv[1], set(sys.argv[2:])
for path in sorted(glob.glob(os.path.join(libdir, "*.py"))):
    name = os.path.basename(path)
    with open(path, encoding="utf-8") as fh:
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

# ast_verdict LIBDIR [ALLOW...] — one line: CLEAN, OFFENDERS:<list>,
# STALE_ALLOW:<list>, or SCANNER_FAILED:<rc>. The exit status is checked HERE,
# before the output is read: output alone cannot tell "no forbidden import"
# from "the scanner died before reaching one", and only a completed scan may
# yield CLEAN. Offenders are reported before stale entries.
ast_verdict() {
  local libdir="$1" out rc hit entry offenders="" stale="" found
  shift
  out="$(ast_tui_imports "$libdir" 2>/dev/null)"
  rc=$?
  if [[ $rc -ne 0 ]]; then
    echo "SCANNER_FAILED:$rc"
    return
  fi
  out="$(printf '%s\n' "$out" | grep . | sort -u)"
  while IFS= read -r hit; do
    [[ -z "$hit" ]] && continue
    found=0
    for entry in "$@"; do
      [[ "$entry" == "$hit" ]] && { found=1; break; }
    done
    [[ $found -eq 0 ]] && offenders+="$hit "
  done <<<"$out"
  for entry in "$@"; do
    grep -qxF -- "$entry" <<<"$out" || stale+="$entry "
  done
  if [[ -n "$offenders" ]]; then
    echo "OFFENDERS:${offenders% }"
  elif [[ -n "$stale" ]]; then
    echo "STALE_ALLOW:${stale% }"
  else
    echo "CLEAN"
  fi
}

if [[ -z "$PY" ]]; then
  echo "SKIP: Test 8 needs python3"
else
  assert_eq "lib/ has no package-form TUI import outside AST_ALLOWLIST" \
    "CLEAN" "$(ast_verdict "$PROJECT_DIR/.aitask-scripts/lib" "${AST_ALLOWLIST[@]}")"

  # Negative controls, each on its own scratch lib dir under $TMP/ast/.
  mkdir -p "$TMP/ast"

  # (a) A package-form import appended to a copy of a real, non-allowlisted
  # file must be reported.
  mkdir -p "$TMP/ast/a"
  cp "$PROJECT_DIR/.aitask-scripts/lib/shadow_approval.py" "$TMP/ast/a/"
  printf '\nfrom monitor.prompt_patterns import PROMPT_PATTERNS_BY_AGENT  # noqa\n' \
    >>"$TMP/ast/a/shadow_approval.py"
  assert_eq "negative: package-form monitor import in shadow_approval.py is flagged" \
    "OFFENDERS:shadow_approval.py:monitor.prompt_patterns" \
    "$(ast_verdict "$TMP/ast/a")"

  # (b) A docstring naming the module is not an import.
  mkdir -p "$TMP/ast/b"
  printf '"""from monitor.prompt_patterns import x"""\nimport re\n' >"$TMP/ast/b/prose_only.py"
  assert_eq "negative: a docstring naming monitor is not an import" \
    "CLEAN" "$(ast_verdict "$TMP/ast/b")"

  # (c) A scanner failure never yields a passing verdict. The malformed file
  # sorts first and a forbidden import sits in the file after it, so the
  # scanner stops before ever seeing that import.
  mkdir -p "$TMP/ast/c"
  cp "$PROJECT_DIR/.aitask-scripts/lib/agent_prompt_patterns.py" "$TMP/ast/c/"
  printf '\ndef broken(:\n' >>"$TMP/ast/c/agent_prompt_patterns.py"
  cp "$PROJECT_DIR/.aitask-scripts/lib/ansi_strip.py" "$TMP/ast/c/"
  printf '\nfrom monitor.ansi_utils import strip_ansi  # noqa\n' >>"$TMP/ast/c/ansi_strip.py"
  assert_contains "negative: a malformed file makes the scan fail, not pass" \
    "SCANNER_FAILED:" "$(ast_verdict "$TMP/ast/c")"

  # (d) The same for a file that cannot be read.
  mkdir -p "$TMP/ast/d"
  ln -s "$TMP/ast/d/no_such_target.py" "$TMP/ast/d/dangling.py"
  assert_contains "negative: an unreadable file makes the scan fail, not pass" \
    "SCANNER_FAILED:" "$(ast_verdict "$TMP/ast/d")"

  # (e) The repayment is pinned: the old reopen import, re-created in a copy of
  # the real file, is flagged, since reopen is not on the allowlist. (The real
  # entries are stale in this scratch dir; offenders are reported first.)
  mkdir -p "$TMP/ast/e"
  cp "$PROJECT_DIR/.aitask-scripts/lib/agent_reopen.py" "$TMP/ast/e/"
  printf '\nfrom monitor.monitor_core import FROZEN_OPTION  # noqa\n' >>"$TMP/ast/e/agent_reopen.py"
  assert_eq "negative: agent_reopen.py importing monitor.monitor_core is flagged" \
    "OFFENDERS:agent_reopen.py:monitor.monitor_core" \
    "$(ast_verdict "$TMP/ast/e" "${AST_ALLOWLIST[@]}")"

  # (f) Every TUI package is banned, not just monitor.
  mkdir -p "$TMP/ast/f"
  printf 'from board.task_card import x  # noqa\n' >"$TMP/ast/f/rogue.py"
  assert_eq "negative: a package-form board import is flagged" \
    "OFFENDERS:rogue.py:board.task_card" "$(ast_verdict "$TMP/ast/f")"

  # (f2) sitrep_tui is a TUI package too: a package-form import of its app is
  # flagged.
  mkdir -p "$TMP/ast/f2"
  printf 'from sitrep_tui.sitrep_tui_app import SitrepTuiApp  # noqa\n' >"$TMP/ast/f2/rogue.py"
  assert_eq "negative: a package-form sitrep_tui import is flagged" \
    "OFFENDERS:rogue.py:sitrep_tui.sitrep_tui_app" "$(ast_verdict "$TMP/ast/f2")"

  # (g) The allowlist is per module: an allowlisted file is not flagged for its
  # entry, but the same file importing a different TUI module is.
  mkdir -p "$TMP/ast/g"
  printf 'from monitor.monitor_core import TmuxMonitor  # noqa\n' >"$TMP/ast/g/agent_freeze.py"
  assert_eq "allowlisted file:module is not flagged" \
    "CLEAN" "$(ast_verdict "$TMP/ast/g" "agent_freeze.py:monitor.monitor_core")"
  printf 'from monitor.monitor_app import MonitorApp  # noqa\n' >>"$TMP/ast/g/agent_freeze.py"
  assert_eq "negative: the allowlist is per module, not per file" \
    "OFFENDERS:agent_freeze.py:monitor.monitor_app" \
    "$(ast_verdict "$TMP/ast/g" "agent_freeze.py:monitor.monitor_core")"

  # (h) An entry that matches no import is stale and fails, so a repayment must
  # delete its entry.
  mkdir -p "$TMP/ast/h"
  printf 'import re\n' >"$TMP/ast/h/agent_freeze.py"
  assert_eq "negative: a stale allowlist entry fails" \
    "STALE_ALLOW:agent_freeze.py:monitor.monitor_core" \
    "$(ast_verdict "$TMP/ast/h" "agent_freeze.py:monitor.monitor_core")"
fi

# --- Summary ---------------------------------------------------------------
echo "Results: $PASS passed, $FAIL failed, $TOTAL total"
if [[ $FAIL -eq 0 ]]; then
  echo "ALL TESTS PASSED"
else
  echo "SOME TESTS FAILED"
  exit 1
fi
