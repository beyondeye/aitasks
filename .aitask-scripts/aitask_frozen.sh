#!/usr/bin/env bash
# aitask_frozen.sh - Freeze / restore / reconcile entry point for frozen code
# agents (t1705_4, restore added by t1705_5).
#
# A thin shell face over the two frozen-agent engines. It exists so they can be
# reached from places that can only run a command string:
#
#   * a TUI keybinding (t1705_7 wires the minimonitor / monitor keys);
#   * `tmux run-shell -b "<repo>/.aitask-scripts/aitask_frozen.sh restore <id>"`
#     (or `drop <id>`),
#     which is how a coordinator that must OUTLIVE a pane it replaces or closes
#     gets started (restore replaces the stand-in's process, drop kills the
#     stand-in pane) — a detached tmux server job, not a child of that pane.
#
# Verbs:
#   freeze <pane_id>          freeze one agent pane into a stand-in viewer
#   freeze --all              freeze every agent-facing pane on every session
#   freeze --all --dry-run    list what `freeze --all` would act on and stop
#   restore <id> [--repick] [--session NAME]
#                             relaunch one frozen agent in its stand-in's pane
#                             (a gone pane: a new window, in NAME when given)
#   restore <id> --repick --with-context [--session NAME]
#                             re-pick with a quoted digest of the frozen session
#                             (refused with RESTORE_FAILED:<id>|context_unsupported:…
#                             when the relaunched agent or project cannot read it)
#   restore --all [--repick]  relaunch every frozen agent, sequentially
#   drop <id> [--skip-harvest] [--expect-pane %N --expect-standin-pid N]
#                             harvest the capture into the sitrep store, then
#                             remove the record, its capture, and its stand-in
#                             (refused with DROP_REFUSED:<id>|harvest:… when the
#                             harvest fails; --skip-harvest discards explicitly).
#                             The expect pair binds the drop to one frozen
#                             instance: refused (not_frozen / instance_changed)
#                             unless the record is still frozen in that pane
#                             with that stand-in pid, and only that pane is
#                             killed — never its window.
#                             --expect-instance TOKEN --expect-digest SHA256
#                             (instead of the pane pair) binds it to one frozen
#                             capture, viewer open or closed: refused
#                             (not_frozen / instance_changed / digest_changed /
#                             unverified:…) before the harvest otherwise
#   close <id> [--expect-pane %N] | close <id> <id>... | close --root <path>
#                             close a frozen agent's viewer: its window's
#                             managed minimonitor, then the viewer pane. The
#                             record stays `frozen` with its location cleared
#                             and its capture kept; `reopen` brings it back
#                             (t2462_1). With --expect-pane the record must
#                             still track exactly that pane.
#   reconcile                 settle every non-`live` record from observable facts
#   gone --root <path> | --all-roots
#                             list the frozen records whose viewer is not
#                             tracked, for <path> or for every project grouped by
#                             root (read-only; `ait ide` offers them, t1847/t2039)
#   reopen <id> | --root <path> [--session NAME]
#                             bring those viewers back (the agents stay frozen)
#   companions --root <path> | --all-roots
#                             give every tracked viewer its minimonitor companion
#                             (idempotent; `ait ide` runs it at startup, t2039)
#   census --root <path> | --all-roots
#                             read-only: every frozen record with its viewer's
#                             state (open / exited / gone / stranded / survivor),
#                             grouped by root, for the frozen-viewers dialog
#                             (t2462_1)
#
# TUIs MUST invoke `restore`, `drop` and `close` through `run-shell -b`, never
# inline: each replaces or kills the very pane a TUI keybinding would be running
# in, so a child of that pane would be killed mid-transaction — leaving a
# `restoring` record for reconcile to clean up and, to the user, a dead pane.
# `run-shell -b` is a detached tmux server job and outlives the respawn
# (measured, t1705_1). When the panes `close` or `drop` removes are the server's
# LAST, the server would exit before the job saves the record, so `close` holds a
# short-lived `_ait_close_*` keepalive session until it has (t2462_1), and `drop`
# an `_ait_drop_*` one on every kill (t2495).
#
# Three engines, dispatched HERE rather than inside one module: `restore` execs
# `lib/agent_restore.py`, `gone` / `reopen` / `companions` / `census` exec
# `lib/agent_reopen.py` (t1847,
# a coordinator that reuses the restore module's session targeting), everything
# else execs `lib/agent_freeze.py`. That keeps
# each module's `main()` owning exactly its own verbs, and — the load-bearing
# half — avoids `agent_freeze` importing `agent_restore`. Reconcile is the repair
# side: it must settle an abandoned restore with NO coordinator present, so it
# cannot depend on the coordinator module.
#
# NOT SKILL-INVOKED. Callers are TUIs, sibling scripts and tmux jobs — never a
# SKILL.md — so per `aidocs/framework/aitasks_extension_points.md` this script
# needs no code-agent allow-list entries. It also has NO `ait` dispatcher case
# yet: `ait frozenagent` (the viewer) arrives with t1705_6, and whether a
# user-facing `ait frozen` verb is worth having is decided in t1705_9/10.
#
# It issues no raw `tmux` of its own — every tmux call is inside the Python
# module, which routes through the `lib/tmux_exec.py` gateway — so
# `tests/test_no_raw_tmux.sh` needs no allowlist entry for it.
#
# Exit codes:
#   0  every result succeeded (an empty batch counts as success)
#   1  at least one pane failed; its `FREEZE_FAILED:<stage>|…` /
#      `DROP_FAILED:` / `DROP_REFUSED:` / `DROP_ABORTED:` / `CLOSE_FAILED:` /
#      `CLOSE_REFUSED:` / `CLOSE_ABORTED:` / `REOPEN_FAILED:` /
#      `COMPANION_ERROR:` line says which (`gone` and `census` exit 1 only when
#      the store is unreadable; `CLOSE_SKIPPED:` is a success)
#   2  usage error
#
# Wire lines are printed verbatim on stdout, one per pane / per record, so a
# caller can parse them without re-deriving anything.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/terminal_compat.sh
source "$SCRIPT_DIR/lib/terminal_compat.sh"
# shellcheck source=lib/python_resolve.sh
source "$SCRIPT_DIR/lib/python_resolve.sh"

FREEZE_PY="$SCRIPT_DIR/lib/agent_freeze.py"
RESTORE_PY="$SCRIPT_DIR/lib/agent_restore.py"
REOPEN_PY="$SCRIPT_DIR/lib/agent_reopen.py"

usage() {
    cat >&2 <<'EOF'
Usage: aitask_frozen.sh freeze <pane_id>
       aitask_frozen.sh freeze --all [--dry-run]
       aitask_frozen.sh restore <id> [--repick [--with-context]] [--session NAME]
       aitask_frozen.sh restore --all [--repick] [--session NAME]
       aitask_frozen.sh drop <id> [--skip-harvest] [--expect-pane %N --expect-standin-pid N]
       aitask_frozen.sh drop <id> [--skip-harvest] --expect-instance TOKEN --expect-digest SHA256
       aitask_frozen.sh close <id> [--expect-pane %N]
       aitask_frozen.sh close <id> <id>...
       aitask_frozen.sh close --root <path>
       aitask_frozen.sh reconcile
       aitask_frozen.sh gone --root <path> | --all-roots
       aitask_frozen.sh reopen <id> [--session NAME]
       aitask_frozen.sh reopen --root <path> [--session NAME]
       aitask_frozen.sh companions --root <path> | --all-roots
       aitask_frozen.sh census --root <path> | --all-roots
EOF
    exit 2
}

[ $# -ge 1 ] || usage

ENGINE="$FREEZE_PY"

case "$1" in
    freeze)
        # `freeze <pane>` / `freeze --all`, the latter optionally `--dry-run`.
        # Arity is validated in the module, which owns the flag vocabulary --
        # the same split the `restore` case below states. This gate only rejects
        # the no-argument form so `usage` stays the shell's answer.
        #
        # It used to be `-eq 2`, and that was load-bearing: `agent_freeze.main()`
        # dispatched on its first argument and ignored the rest, so this gate was
        # the ONLY thing rejecting `freeze --all --typo` and `freeze <pane>
        # --dry-run` -- both of which reached a real freeze. Relaxing it is safe
        # only because the module now validates the complete grammar before it
        # enumerates or mutates anything. Do not relax one without the other.
        [ $# -ge 2 ] || usage
        ;;
    restore)
        # `restore <id>` / `restore --all`, each optionally with `--repick`.
        # Arity is validated in the module (it owns the flag vocabulary); this
        # only rejects the no-argument form so `usage` stays the shell's answer.
        [ $# -ge 2 ] || usage
        ENGINE="$RESTORE_PY"
        ;;
    drop)
        # `drop` execs the FREEZE module, not the restore coordinator: reconcile
        # (which lives there) is the repair side and must keep working with no
        # coordinator present, so nothing it depends on may reach toward
        # `agent_restore`. It harvests the capture into the sitrep store before
        # anything is killed and refuses when that fails (t2175_2);
        # `--skip-harvest` is the explicit discard. `--expect-pane` +
        # `--expect-standin-pid` bind the drop to the frozen instance a pick
        # flow approved (t2528). The module owns the full grammar (it rejects a
        # lone or repeated expect flag and a malformed value); this gate only
        # rejects the bare verb, as `close` / `gone` do.
        [ $# -ge 2 ] || usage
        ;;
    close)
        # The FREEZE module, beside `drop`, for the same reason: no import of
        # `agent_restore`. The module owns the grammar; this only rejects the
        # bare verb.
        [ $# -ge 2 ] || usage
        ;;
    reconcile)
        [ $# -eq 1 ] || usage
        ;;
    gone|reopen|companions|census)
        # The module owns the grammar (including a verbatim `--session` value
        # that may start with `-`); this gate only rejects the bare verb.
        [ $# -ge 2 ] || usage
        ENGINE="$REOPEN_PY"
        ;;
    -h|--help)
        usage
        ;;
    *)
        echo "ERROR:unknown verb: $1" >&2
        usage
        ;;
esac

# `exec` on purpose: the Python module's exit status IS this script's contract,
# and for the `run-shell -b` coordinator case there is no reason to keep a shell
# alive around it.
exec "$(require_ait_python)" "$ENGINE" "$@"
