#!/usr/bin/env bash
# aitask_sitrep.sh - `ait sitrep`: open the repository's sitrep agent window, and
# the read-only facts its skill reads (t2175_4).
#
# Usage:
#   ait sitrep [open] [--agent-string <a>] [--no-select] [--root <path>]
#                     [--session <name>]
#   ait sitrep root [--root <path>]
#   ait sitrep triage <id> [--root <path>]
#   ait sitrep triage --open [--root <path>]
#   ait sitrep case <verb> ...      (the review-case corpus; t2175_6)
#   ait sitrep next-sibling <P> [--root <abs>]  (a parent's next-sibling record; t2414)
#   ait sitrep tui [--root <path>]  (the sitrep TUI; t2211_1)
#   ait sitrep focus show|read|note|notes|locate|retain|harvest|complete ... (one frozen agent; t2416_1)
#
# open (the default verb) focuses the repository's sitrep agent, or launches it
# in its OWN tmux window `agent-sitrep` (`-<n>` when the session already holds
# that name): the agent, the sitrep TUI under it, and a full-height minimonitor
# companion. One agent AND one TUI per repository: the panes are stamped
# `@aitask_sitrep_root` / `@aitask_sitrep_tui_root` = <canonical root>, and a
# live lookup under a per-server lock repairs a missing role rather than spawn a
# second one. Needs tmux; the new window goes into the session holding
# $TMUX_PANE, or into `--session <name>` (which must exist; the TUIs pass the
# selected agent's session). <pane> is always the agent's pane.
#   SITREP_SPAWNED:<pane>|<session>:<window>          new window
#   SITREP_ADDED_TUI:<pane>|<session>:<window>        the TUI was missing
#   SITREP_RESPAWNED_AGENT:<pane>|<session>:<window>  the agent was missing
#   SITREP_FOCUSED:<pane>
#   SITREP_WARN:<item>    0+ lines after an exit-0 line: companion_not_spawned,
#                         tui_not_spawned:<why>, tui_moved, tui_not_moved,
#                         focus_failed, focus_skipped
#   SITREP_FOCUS_FAILED:<pane>                 exit 1 (it exists; switching to it
#                                              failed, or no single writable
#                                              terminal views the caller's pane;
#                                              --no-select never switches)
#   SITREP_REFUSED:<reason>                    exit 1
#     reasons: not_in_tmux, no_session (also an unknown --session), root:<why>,
#     lock_busy, lookup_failed, no_command, window_list_failed, launch:<why>,
#     stamp:<exited|removed|stuck>, place_unreadable, tui:<why>
#
# root prints the canonical project root (a linked or removed `aiwork/` worktree
# maps to the main worktree), then whether the cwd is it:
#   ROOT:<path>  then  CWD_OK | CWD_MISMATCH:<cwd>    (ROOT_FAILED:<why>, exit 1)
#
# triage <id> reports the mechanical facts of triaging one harvested wrap-up
# item (PASSAGE/BANNER/KEY/CAPTURE, TASK/PLAN/COMMIT, TRAIL_WATCHED /
# TRAIL_UNWATCHED, DERIVED, last TRIAGE:c<N>|<state>|<rev>); `triage --open`
# prints that block for every open triage item, then one
# BATCH_TRAIL_UNWATCHED:<handle>|c<a>,c<b> line per handle no watch carries
# (NO_TRIAGE when none is open), so one watch covers every pending wrap-up
# naming the trail. The full line contract is in lib/sitrep_cli.py. NOT_FOUND /
# NOT_TRIAGE exit 2; an unreadable store exits 4.
#
# case <verb> ... is `aitask_sitrep_harvest.sh case`: the harvest's review cases
# (uncertain output kept verbatim with its diagnostics) -- list, show, read,
# review, replay [--apply], export, check-fixture. Its contract is in
# lib/sitrep_corpus.py.
#
# next-sibling <P> [--root <abs>] is `aitask_sitrep_harvest.sh next-sibling
# --parent <P>`: re-evaluate parent t<P>'s next-sibling record now (t2414; the
# sitrep skill's `>ns`). Its wire lines are in that script's header.
#
# focus <verb> ... is lib/sitrep_focus.py: the focused review of ONE frozen
# agent (the sitrep skill's `>a <agent>`, t2416_2). `show <agent>` resolves a
# record id, window or task id to one settled frozen record of this repository
# (`show --id <id>` takes the record id exactly, the rerun after an ambiguity)
# and reports its capture identity (INSTANCE + sha256), harvest/link state,
# coverage and review marker; `read` serves the capture in bounded chunks
# (long lines in byte segments, with an explicit eof) and records coverage;
# `retain` keeps capture lines through the store writer; `harvest` runs the
# lease-bound, digest-guarded harvest of that one record; `complete` writes the
# review marker after a full read. Every verb after `show` takes
# `--instance T --digest D` and exits 3 (FOCUS_STALE) when either moved. The
# full line grammar is that module's header.
#
# tui is `aitask_sitrep_tui.sh`: the read-only sitrep TUI over the same store
# (grouped items, details with the context map, pointer following, Q&A log).
#
# Exit codes: 0 ok, 1 refused, 2 usage (incl. a `..` path; nothing read),
# 3 stale (focus only: the instance or digest moved), 4 store unusable.
#
# Callers: users (`ait sitrep`), the sitrep skill (`root`, `triage`, `case`,
# `next-sibling`, and `focus` for its `>a` action, t2416_2; hence the code-agent allow-list entries,
# aidocs/framework/aitasks_extension_points.md),
# and t2175_5's TUI keys (`S` in monitor / minimonitor / TUI switcher), which
# run `open --root <r> --session <s>`. All tmux goes through the gateways
# (lib/tmux_exec.py). See aidocs/framework/sitrep.md.
#
# `open` runs monitor/sitrep_open.py (it drives the tmux launch stack, which
# lib/ must not import); `root` and `triage` run lib/sitrep_cli.py (stdlib).
#
# `task_utils.sh` is NOT sourced (it claims the EXIT trap at source time; the
# same reason as aitask_sitrep_todo.sh).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/terminal_compat.sh
source "$SCRIPT_DIR/lib/terminal_compat.sh"
# shellcheck source=lib/python_resolve.sh
source "$SCRIPT_DIR/lib/python_resolve.sh"

CORE="$SCRIPT_DIR/lib/sitrep_cli.py"
OPEN="$SCRIPT_DIR/monitor/sitrep_open.py"

usage() {
    echo "Usage: ait sitrep [open] [--agent-string <a>] [--no-select] [--root <path>] [--session <name>]" >&2
    echo "       ait sitrep root [--root <path>]" >&2
    echo "       ait sitrep triage <id>|--open [--root <path>]" >&2
    echo "       ait sitrep case list|show|read|review|replay|export|check-fixture ..." >&2
    echo "       ait sitrep next-sibling <P> [--root <abs>]" >&2
    echo "       ait sitrep tui [--root <path>]" >&2
    echo "       ait sitrep focus show|read|note|notes|locate|retain|harvest|complete ... [--root <path>]" >&2
    exit 2
}

verb="open"
case "${1:-}" in
    open|root|triage) verb="$1"; shift ;;
    case) shift; exec "$SCRIPT_DIR/aitask_sitrep_harvest.sh" case "$@" ;;
    next-sibling)
        shift
        [[ $# -ge 1 && "$1" != --* ]] || { echo "Error: next-sibling needs a parent task id" >&2; usage; }
        parent="$1"; shift
        exec "$SCRIPT_DIR/aitask_sitrep_harvest.sh" next-sibling --parent "$parent" "$@" ;;
    tui) shift; exec "$SCRIPT_DIR/aitask_sitrep_tui.sh" "$@" ;;
    focus) shift; PY="$(require_ait_python)"; exec "$PY" "$SCRIPT_DIR/lib/sitrep_focus.py" "$@" ;;
    -h|--help) usage ;;
    ""|--*) ;;
    *) printf 'Error: unknown verb %s\n' "$1" >&2; usage ;;
esac

# `--root` is checked by the Python parsers (`sitrep_cli.root_arg`), the one
# place that sees every spelling they accept: an empty value or a `..` segment
# exits 2 before anything reads the path.

PY="$(require_ait_python)"
if [[ "$verb" == "open" ]]; then
    exec "$PY" "$OPEN" "$@"
fi
exec "$PY" "$CORE" "$verb" "$@"
