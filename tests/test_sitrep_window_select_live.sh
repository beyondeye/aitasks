#!/usr/bin/env bash
# tests/test_sitrep_window_select_live.sh — a sitrep open WITH selection moves
# the attached client, also from another session (t2338).
#
# `tests/test_sitrep_window_live.sh` drives every spawn with select_window=False.
# This file covers the selecting call the TUIs make (`ait sitrep open` without
# `--no-select`: the switcher's Sitrep row and `S`, the monitor's `S`), against a
# real tmux server with a real terminal client attached:
#
#   1  a cold spawn for session B, made from a pane in session A: the attached
#      terminal client ends in session B, on the returned agent pane; a control
#      client (`-C`, the shape a monitor keeps on its helper session since t2051)
#      attached to a third session is not moved
#   2  the client back in A, a second call: `focused`, the client in B on the
#      same pane, and no new window
#   3  a cold spawn from a pane in B, the client in B, the user moving to another
#      window while the companion spawns (and the companion warns): the client
#      stays where the user went — the early guarded jump already moved it (the
#      jump log shows the jump BEFORE the navigation), and nothing pulls it
#      back; a mutant that focuses unconditionally turns it red
#   4  the same launch, but the user switches the client to ANOTHER SESSION
#      during startup: it stays there (the jump is decided by the session read
#      before the window is created, not after); the same mutant — whose late
#      jump is a NAMED switch, so the control does not depend on which client
#      tmux < 3.4 resolves — turns it red
#   X  mutant control: the cold jump (`switch_client_to_pane`) a no-op -> the
#      client stays in A, so case 1's assertion can fail
#   5  two terminal clients: the initiator (in A) detaches during the companion
#      spawn, a second terminal sits in D: the second terminal is not moved —
#      the jump names the initiating client; a mutant that lets tmux pick the
#      client moves the second terminal instead
#   6  the initiator CLOSES during startup and a new terminal attaches to D,
#      usually on the same freed /dev/pts name: the replacement is not moved —
#      the jump checks name AND pid; a mutant without the pid check moves it.
#      Pty reuse is the kernel's choice: when the name is not reused the run
#      says so, and the reuse logic is pinned by the unit tests instead.
#   7  the initiator read sent THROUGH a control client (the route a
#      control-routed `monitor.tmux_run` takes, t2051): `list-clients` is
#      server-wide, so the one writable terminal on the caller pane is found
#      (7a), the control clients' own rows never count, and a pane nobody
#      views is `no_client` (7b)
#   8  the initiator is replaced IN THE GAP — after the last identity read,
#      just before the switch (t2349). The fix checks and switches in one tmux
#      dispatch, so the replacement is not moved; 8X, the t2338 two-call jump
#      (a `list-clients` check, then a separate switch), moves it
#   9  the guarded jump itself, `switch_client_to_pane`: a wrong pid moves
#      nothing (9a); the right one moves the client (9b); two terminals, the
#      dispatch in the caller's context and in another session's (9c — without
#      the `#{L:}` client loop tmux checks only the client it resolves for that
#      context, so the jump is skipped there, never wrong); a destination
#      killed or moved after the id read fails with the client where it was
#      (9d), while the pre-fix three-call switch leaves it in the destination
#      session (9dX, the control — that pre-fix code lives in this file)
#   9dA/9e/9f  `switch_to_pane_anywhere` itself (t2372): ONE full-target
#      switch-client, so the same kill/move seam fails with the client where it
#      was (9dA); with a client name it moves that client (9e); with none, from
#      the caller's context, it moves the caller's client — the monitor's call
#      shape (9f)
#  10  an unviewed caller (session F, nobody on its pane), bystanders in D and
#      on B: a focus (10a), a repair whose companion is really re-created while
#      the B viewer picks another pane meanwhile (10b), and a cold spawn (10c)
#      move NOBODY and never undo the viewer's choice; controls: the old
#      implicit focus (10aX), the old active-pane restore (10bX), the old
#      selecting new-window (10cX)
#  11  no single writable viewer: two terminals on the caller pane — a focus
#      (11a) and a cold spawn (11b) move neither; 11X, the old
#      `display-message -t <pane>` read, moves the newest; a sole READ-ONLY
#      terminal on the caller pane is never the initiator (11c); 11cX lets it be
#  12  a same-session initiator replaced BEFORE the window exists: the new
#      window is created detached and the early guarded jump refuses the
#      replacement (the jump log shows it ran: `absent`, or `skipped` without
#      the client loop), which stays where it was; 12X, a selecting
#      new-window, redirects it. Every other terminal is out of B first, or
#      the inference would be `ambiguous` and no jump would run
#  13  the expected shared-view changes, pinned: the relocation's `join-pane`
#      leaves a viewer of the moved TUI on another pane of the SAME window
#      (13a; 13aX: the selecting creation redirects it instead), and a
#      cross-session jump makes the destination session's existing viewer see
#      the agent window without changing its session (13b)
#  14  a same-session initiator navigates right after the agent window is
#      created, before the stamp and the early jump — to another window of B
#      (14a) or to another session (14b): the jump tests in its own dispatch
#      that it is still on the caller pane, so it stays where it went
#      (`left`); 14aX / 14bX (client loop only) drop that test and it is
#      pulled back. 14c: a session GROUPED with B shares the caller window and
#      its active pane — with it present the jump still lands the initiator in
#      ITS session (14c-i), and a switch into it is `left` because the guard
#      also tests the client's own session; 14cX (client loop only) drops that
#      test and the grouped viewer is moved
#  15  a same-session cold spawn in a session whose NAME has a space: the
#      early guarded jump moves the initiator and keeps it there (15a), and a
#      switch away after creation is `left` (15b) — no name is ever spliced
#
# Every case and control places each terminal it asserts on (`place`) and
# asserts that placement first, so an earlier case cannot satisfy a later one.
#
# AIT_LIVE_TMUX_BIN=<path> runs every tmux of the file with that binary (e.g.
# a tmux 3.3a, which has no `#{L:}`); the run prints the version and whether the
# client loop was found, and cases 9a/9c expect the matching outcome. A relative
# path is resolved against the directory the test was started from; a path
# that is not an executable fails the run (an explicit request is never
# silently skipped).
#
# The driver runs with TMUX / TMUX_PANE of a pane in session A, the way the
# switcher's worker runs inside its host TUI pane, so `switch-client`'s
# current-client resolution follows the real call path. Seams, as in the other
# live file: the agent and TUI commands are `tail -f /dev/null`, the companion
# is a sleeper whose argv carries `minimonitor`, and the companion cleanup hook
# is stubbed. Every tmux call goes to a private server (`require_isolated_tmux`
# + its own socket).
#
# Needs `script` (util-linux) for the terminal client; skips without it.
#
# Run: bash tests/test_sitrep_window_select_live.sh
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
# AIT_LIVE_TMUX_BIN is resolved against the INVOKING directory, before the
# test moves into its scratch one (a relative `./tmux` means the caller's).
if [[ -n "${AIT_LIVE_TMUX_BIN:-}" && "$AIT_LIVE_TMUX_BIN" != /* ]]; then
    AIT_LIVE_TMUX_BIN="$PWD/$AIT_LIVE_TMUX_BIN"
fi
# shellcheck source=lib/scratch_cwd.sh
. "$PROJECT_DIR/tests/lib/scratch_cwd.sh"
enter_scratch_cwd

# The default tmux is required only when no override names one (the override
# is checked, and fails loudly, once the fixture exists).
if [[ -z "${AIT_LIVE_TMUX_BIN:-}" ]]; then
    command -v tmux >/dev/null 2>&1 || { echo "SKIP: tmux not available"; exit 0; }
fi
if ! script -qfc true /dev/null >/dev/null 2>&1; then
    echo "SKIP: util-linux script not available (needed for a terminal client)"
    exit 0
fi

# shellcheck source=lib/asserts.sh
. "$PROJECT_DIR/tests/lib/asserts.sh"
PASS=0
FAIL=0
TOTAL=0

# shellcheck source=lib/tmux_isolation.sh
. "$PROJECT_DIR/tests/lib/tmux_isolation.sh"
require_isolated_tmux

FIX="$(mktemp -d "${TMPDIR:-/tmp}/ait_sitrep_sel_XXXXXX")"
FIX="$(cd "$FIX" && pwd -P)"
export TMUX_TMPDIR="$FIX"
# AIT_LIVE_TMUX_BIN=<path>: run every tmux of this file — the server, the
# `script` terminal clients and the Python gateway — with that binary (e.g. a
# tmux 3.3a), through a `tmux` shim first on PATH. Set only AFTER
# require_isolated_tmux: its refusal probe must ask the user's server with the
# user's own tmux.
if [[ -n "${AIT_LIVE_TMUX_BIN:-}" ]]; then
    if [[ ! -f "$AIT_LIVE_TMUX_BIN" || ! -x "$AIT_LIVE_TMUX_BIN" ]]; then
        echo "FAIL: setup — AIT_LIVE_TMUX_BIN is not an executable file: $AIT_LIVE_TMUX_BIN"
        rm -rf "$FIX"
        exit 1
    fi
    mkdir -p "$FIX/bin"
    ln -s "$AIT_LIVE_TMUX_BIN" "$FIX/bin/tmux"
    export PATH="$FIX/bin:$PATH"
fi
SOCK="ait_sitrep_sel_$$"
export AITASKS_TMUX_SOCKET="$SOCK"
T() { tmux -L "$SOCK" "$@"; }
BG_PIDS=()
cleanup() {
    exec 9>&- 8>&- 2>/dev/null
    T kill-server 2>/dev/null
    local p _
    for p in "${BG_PIDS[@]}"; do kill "$p" 2>/dev/null; done
    for p in "${BG_PIDS[@]}"; do   # bounded: never hang the run on a client
        for _ in $(seq 1 40); do kill -0 "$p" 2>/dev/null || break; sleep 0.05; done
        kill -9 "$p" 2>/dev/null
    done
    rm -rf "$FIX"
}
trap cleanup EXIT

PYTHON_BIN="$(source "$PROJECT_DIR/.aitask-scripts/lib/python_resolve.sh" && require_ait_python)"

export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@t GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@t
mkrepo() { mkdir -p "$1" && git -C "$1" init -q && git -C "$1" commit -q --allow-empty -m init; }
ROOT="$FIX/repo"
ROOT_MUTANT="$FIX/repo_mutant"      # the mutant control's own repository
ROOT_SAME="$FIX/repo_same"          # case 3
ROOT_SAME_MUTANT="$FIX/repo_same_mutant"
ROOT_SWITCH="$FIX/repo_switch"      # case 4
ROOT_SWITCH_MUTANT="$FIX/repo_switch_mutant"
ROOT_DETACH="$FIX/repo_detach"      # case 5
ROOT_DETACH_MUTANT="$FIX/repo_detach_mutant"
ROOT_REUSE="$FIX/repo_reuse"        # case 6
ROOT_REUSE_MUTANT="$FIX/repo_reuse_mutant"
ROOT_GAP="$FIX/repo_gap"            # case 8
ROOT_GAP_MUTANT="$FIX/repo_gap_mutant"
ROOT_UNVIEWED="$FIX/repo_unviewed"  # case 10c
ROOT_UNVIEWED_MUTANT="$FIX/repo_unviewed_mutant"
ROOT_AMBIG="$FIX/repo_ambig"        # case 11
ROOT_AMBIG_MUTANT="$FIX/repo_ambig_mutant"
ROOT_EARLY="$FIX/repo_early"        # case 12
ROOT_EARLY_MUTANT="$FIX/repo_early_mutant"
ROOT_RELOC="$FIX/repo_reloc"        # case 13
ROOT_RELOC_MUTANT="$FIX/repo_reloc_mutant"
ROOT_DEST="$FIX/repo_dest"
ROOT_NAV="$FIX/repo_nav"            # case 14
ROOT_NAV_MUTANT="$FIX/repo_nav_mutant"
ROOT_NAVS="$FIX/repo_navs"
ROOT_NAVS_MUTANT="$FIX/repo_navs_mutant"
ROOT_GRP="$FIX/repo_grp"
ROOT_GRP_NAV="$FIX/repo_grp_nav"
ROOT_GRP_NAV_MUTANT="$FIX/repo_grp_nav_mutant"
ROOT_SP="$FIX/repo_sp"              # case 15
ROOT_SP_NAV="$FIX/repo_sp_nav"
for r in "$ROOT_UNVIEWED" "$ROOT_UNVIEWED_MUTANT" "$ROOT_AMBIG" "$ROOT_AMBIG_MUTANT" \
        "$ROOT_EARLY" "$ROOT_EARLY_MUTANT" "$ROOT_RELOC" "$ROOT_RELOC_MUTANT" "$ROOT_DEST" \
        "$ROOT_NAV" "$ROOT_NAV_MUTANT" "$ROOT_NAVS" "$ROOT_NAVS_MUTANT" \
        "$ROOT_GRP" "$ROOT_GRP_NAV" "$ROOT_GRP_NAV_MUTANT" "$ROOT_SP" "$ROOT_SP_NAV"; do
    mkrepo "$r"
done
mkrepo "$ROOT_GAP"
mkrepo "$ROOT_GAP_MUTANT"
mkrepo "$ROOT_REUSE"
mkrepo "$ROOT_REUSE_MUTANT"
mkrepo "$ROOT_DETACH"
mkrepo "$ROOT_DETACH_MUTANT"
mkrepo "$ROOT_SWITCH"
mkrepo "$ROOT_SWITCH_MUTANT"
mkrepo "$ROOT"
mkrepo "$ROOT_MUTANT"
mkrepo "$ROOT_SAME"
mkrepo "$ROOT_SAME_MUTANT"

DRIVER="$FIX/driver.py"
cat > "$DRIVER" <<'PYEOF'
"""spawn_sitrep WITH selection: prints status|pane|window|detail|tui."""
import os
import sys
from pathlib import Path

import agent_launch_utils as alu
from monitor import monitor_core as mc
from tmux_exec import TmuxClient

STANDIN = (sys.executable, "-c", "import time; time.sleep(3600)", "minimonitor")
alu._COMPANION_ARGV = STANDIN
alu._COMPANION_START_COMMAND = " ".join(STANDIN)
alu.attach_companion_cleanup_hook = lambda agent, companion: "installed"
mc.attach_companion_cleanup_hook = lambda agent, companion: "installed"
mc.resolve_dry_run_command = lambda *a, **k: "tail -f /dev/null"
mc.sitrep_tui_command = lambda root: "tail -f /dev/null"
# AIT_LIVE_JUMP_LOG=<file>: one line per guarded jump (`jump:<result>:from=<pane
# or ->`) and per simulated navigation (`navigate`), in the order they ran, so a
# case can assert that a jump was attempted, what it returned, and when.
_jump_log = os.environ.get("AIT_LIVE_JUMP_LOG", "")


def _log(event):
    if _jump_log:
        with open(_jump_log, "a", encoding="utf-8") as fh:
            fh.write(event + "\n")


if os.environ.get("AIT_LIVE_MUTANT_NO_FIRST_FOCUS") == "1":
    # The cold jump (the first one a spawn makes) reports a move it never made.
    _real_jump = mc.switch_client_to_pane
    _calls = []

    def _first_is_a_noop(pane, **kw):
        _calls.append(pane)
        return "moved" if len(_calls) == 1 else _real_jump(pane, **kw)
    mc.switch_client_to_pane = _first_is_a_noop
if os.environ.get("AIT_LIVE_MUTANT_ALWAYS_FOCUS") == "1":
    # The pre-gate behaviour: focus as if the client were always elsewhere, so
    # the jump comes late (after the companion), not at creation. Its switch is
    # the NAMED one, without the identity guard: this control is about the
    # timing alone. Through the guard, tmux < 3.4 would check only the client
    # it resolves for the caller's context — which, once the user has switched
    # sessions, may be another one, and the control would then pass or fail by
    # chance (seen once in nine 3.3a runs, t2372 review).
    _real_initiator = mc._sitrep_initiator

    def _always_elsewhere(monitor, caller_pane):
        found, why = _real_initiator(monitor, caller_pane)
        return (found._replace(session="__elsewhere__") if found else None), why
    mc._sitrep_initiator = _always_elsewhere
    mc.switch_client_to_pane = lambda pane, *, client, client_pid, from_pane=None: (
        "moved" if mc.switch_to_pane_anywhere(pane, client=client) else "failed")
if os.environ.get("AIT_LIVE_MUTANT_NO_SESSION_GUARD") == "1":
    # The early jump's guard without its session test: a grouped session
    # shares the window and its active pane, so the pane test alone passes.
    alu._client_session_condition = lambda: "1"
if os.environ.get("AIT_LIVE_MUTANT_NO_PANE_GUARD") == "1":
    # The early jump without its still-on-the-caller-pane test (t2372 review):
    # the whole where-is-it guard goes (pane and session are one pair).
    _real_with_guard = mc.switch_client_to_pane
    mc.switch_client_to_pane = (
        lambda pane, *, from_pane=None, from_session=None, **kw:
        _real_with_guard(pane, **kw))
if os.environ.get("AIT_LIVE_MUTANT_UNGUARDED_FOCUS") == "1":
    # The pre-t2372 focus: no inference at all, and the implicit switch — tmux
    # picks whichever client it finds.
    mc._sitrep_initiator = lambda monitor, caller_pane: (
        mc._SitrepClient("unused", "1", "__elsewhere__"), "")
    mc.switch_client_to_pane = (
        lambda pane, **kw: "moved" if mc.switch_to_pane_anywhere(pane) else "failed")
if os.environ.get("AIT_LIVE_MUTANT_OLD_READ") == "1":
    # The pre-t2372 client read: `display-message -t <caller pane>`, which tmux
    # answers with its best client for that session (the newest viewer).
    def _old_read(monitor, caller_pane):
        rc, out = monitor.tmux_run(
            ["display-message", "-p", "-t", caller_pane,
             "#{client_name}\t#{client_pid}\t#{client_control_mode}\t#{client_session}"])
        f = out.strip("\n").split("\t")
        if rc != 0 or len(f) != 4 or not f[0] or f[2] != "0":
            return None, "no_client"
        return mc._SitrepClient(f[0], f[1], f[3]), ""
    mc._sitrep_initiator = _old_read
if os.environ.get("AIT_LIVE_MUTANT_ALLOW_READONLY") == "1":
    # A read-only terminal accepted as a requester.
    mc._sitrep_client_can_type = lambda control, readonly: control == "0"
if os.environ.get("AIT_LIVE_MUTANT_SELECTING_CREATE") == "1":
    # The pre-t2372 creation: the new window is SELECTED in its session.
    import dataclasses
    _real_launch = mc.launch_window_pane
    mc.launch_window_pane = lambda command, cfg: _real_launch(
        command, dataclasses.replace(cfg, select_window=True))
if os.environ.get("AIT_LIVE_MUTANT_NO_PID_CHECK") == "1":
    # The name-only identity: any client holding the name counts (both stages
    # build their condition from this one function).
    alu._client_identity_condition = (
        lambda name, pid: f"#{{==:#{{client_name}},{name}}}")
if os.environ.get("AIT_LIVE_MUTANT_IMPLICIT_CLIENT") == "1":
    # The jump before the client was named: tmux picks the client itself, and
    # nothing checks the initiator.
    mc.switch_client_to_pane = (
        lambda pane, **kw: "moved" if mc.switch_to_pane_anywhere(pane) else "failed")
if os.environ.get("AIT_LIVE_MUTANT_TWO_CALL") == "1":
    # The t2338 jump, verbatim in behaviour: a `list-clients` name+pid check,
    # then the named switch as a SEPARATE call. The gap seam sits between them.
    def _two_call(pane, *, client, client_pid, from_pane=None):
        rc, out = TmuxClient().run(["list-clients", "-F", "#{client_name}\t#{client_pid}"])
        if rc != 0 or f"{client}\t{client_pid}" not in out.splitlines():
            return "absent"
        _in_gap()
        return "moved" if mc.switch_to_pane_anywhere(pane, client=client) else "failed"
    mc.switch_client_to_pane = _two_call
_navigate_to = os.environ.get("AIT_LIVE_NAVIGATE_TO", "")
_switch_client = os.environ.get("AIT_LIVE_SWITCH_CLIENT", "")   # "<tty>|<session>"
_detach_client = os.environ.get("AIT_LIVE_DETACH_CLIENT", "")   # "<tty>"
# "<tty>|<session>|<stdin fifo>|<out file>": close that terminal, then attach a
# new one to <session>; its tty and the script pid go to <out file>.
_replace_client = os.environ.get("AIT_LIVE_REPLACE_CLIENT", "")
# The same replacement, at the last moment after the last identity read and
# before the switch (t2349): immediately before the one guarded dispatch in the
# fix, between the check and the switch under AIT_LIVE_MUTANT_TWO_CALL.
_replace_in_gap = os.environ.get("AIT_LIVE_REPLACE_IN_GAP", "")


def _in_gap():
    if _replace_in_gap:
        _replace(_replace_in_gap)


def _replace(spec):
    import subprocess
    import time
    tty, target, fifo, out_file = spec.split("|", 3)
    TmuxClient().run(["detach-client", "-t", tty])
    for _ in range(100):                      # the pty is freed with its node
        if not os.path.exists(tty):
            break
        time.sleep(0.03)
    sock = os.environ["AITASKS_TMUX_SOCKET"]
    _, before = TmuxClient().run(["list-clients", "-F", "#{client_tty}"])
    proc = subprocess.Popen(
        ["script", "-qfc", f"tmux -L {sock} attach -t ={target}", "/dev/null"],
        stdin=open(fifo), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        env={**os.environ, "TERM": "xterm-256color"}, start_new_session=True)
    new = ""
    for _ in range(100):
        _, now = TmuxClient().run(["list-clients", "-F", "#{client_tty}"])
        added = sorted(set(now.split()) - set(before.split()))
        if added:
            new = added[0]
            break
        time.sleep(0.05)
    with open(out_file, "w", encoding="utf-8") as fh:
        fh.write(f"{new}|{proc.pid}\n")


if _replace_in_gap and os.environ.get("AIT_LIVE_MUTANT_TWO_CALL") != "1":
    _real_guarded = mc.switch_client_to_pane

    def _gap_then_jump(pane, **kw):
        _in_gap()
        return _real_guarded(pane, **kw)
    mc.switch_client_to_pane = _gap_then_jump

if os.environ.get("AIT_LIVE_REPLACE_BEFORE_CREATE"):
    # The initiator is replaced after the inference and BEFORE the window
    # exists (t2372): a creation that selects would redirect the replacement.
    _real_window = mc._sitrep_launch_agent_window

    def _replace_then_create(*a, **k):
        _replace(os.environ["AIT_LIVE_REPLACE_BEFORE_CREATE"])
        return _real_window(*a, **k)
    mc._sitrep_launch_agent_window = _replace_then_create

# A viewer's own pane choice during a repair: right after the REAL companion
# spawn, select the first pane of <agent>'s window that is neither the agent
# nor a companion (the TUI the repair just added). The companion is real here.
_select_other_than = os.environ.get("AIT_LIVE_SELECT_OTHER_THAN", "")
if _select_other_than:
    _real_companion_sel = mc.maybe_spawn_minimonitor

    def _companion_then_select(*a, **k):
        result = _real_companion_sel(*a, **k)
        _, rows = TmuxClient().run(
            ["list-panes", "-t", _select_other_than, "-F",
             "#{pane_id}|#{pane_start_command}"])
        for row in rows.splitlines():
            pid_, _, cmd = row.partition("|")
            if pid_ != _select_other_than and "minimonitor" not in cmd:
                TmuxClient().run(["select-pane", "-t", pid_])
                break
        return result
    mc.maybe_spawn_minimonitor = _companion_then_select

if _navigate_to or _switch_client or _detach_client or _replace_client:
    # The user moves on while the companion spawns — to another window, or
    # the client to another session — and the companion spawn warns.
    _real_companion = mc.maybe_spawn_minimonitor

    def _companion_then_move(*a, **k):
        _real_companion(*a, **k)
        if _navigate_to:
            TmuxClient().run(["select-window", "-t", _navigate_to])
            _log("navigate")
        if _switch_client:
            tty, target = _switch_client.split("|", 1)
            TmuxClient().run(["switch-client", "-c", tty, "-t", f"={target}"])
            _log("navigate")
        if _detach_client:
            TmuxClient().run(["detach-client", "-t", _detach_client])
        if _replace_client:
            _replace(_replace_client)
        return None
    mc.maybe_spawn_minimonitor = _companion_then_move

# AIT_LIVE_NAVIGATE_AFTER_CREATE=window|<window> or session|<tty>|<session>: the
# user navigates right after the agent window was CREATED and before it is
# stamped — the gap before the early same-session jump (t2372 review).
_nav_after_create = os.environ.get("AIT_LIVE_NAVIGATE_AFTER_CREATE", "")
if _nav_after_create:
    _real_create = mc.launch_window_pane

    def _create_then_navigate(command, cfg):
        result = _real_create(command, cfg)
        kind, _, arg = _nav_after_create.partition("|")
        if kind == "window":
            TmuxClient().run(["select-window", "-t", arg])
        else:
            tty, target = arg.split("|", 1)
            TmuxClient().run(["switch-client", "-c", tty, "-t", f"={target}"])
        _log("navigate")
        return result
    mc.launch_window_pane = _create_then_navigate

# Installed LAST, so it records whatever jump a mutant left in place.
if _jump_log:
    _logged_jump = mc.switch_client_to_pane

    def _log_jump(pane, **kw):
        result = _logged_jump(pane, **kw)
        _log(f"jump:{result}:from={kw.get('from_pane') or '-'}")
        return result
    mc.switch_client_to_pane = _log_jump


class Gateway:
    def __init__(self):
        self.client = TmuxClient()

    def tmux_run(self, args, timeout=5.0):
        return self.client.run(args, timeout=timeout)


# The pre-t2372 repair restore, around the whole call: read the active pane of
# <pane>'s window before, and select it back after if it changed.
_restore_of = (os.environ.get("AIT_LIVE_RESTORE_WINDOW_OF", "")
               if os.environ.get("AIT_LIVE_MUTANT_RESTORE") == "1" else "")
_before_active = ""
if _restore_of:
    _, _before_active = TmuxClient().run(
        ["display-message", "-p", "-t", _restore_of, "#{window_id}"])
    _, _before_active = TmuxClient().run(
        ["display-message", "-p", "-t", _before_active.strip(), "#{pane_id}"])
    _before_active = _before_active.strip()

# The caller pane, named the way `sitrep_open` names it (TMUX_PANE).
res = mc.spawn_sitrep(Gateway(), target_root=Path(sys.argv[1]), session=sys.argv[2],
                      select_window=True,
                      caller_pane=os.environ.get("TMUX_PANE") or None)
if _restore_of and _before_active:
    TmuxClient().run(["select-pane", "-t", _before_active])
print(f"{res.status}|{res.pane or ''}|{res.window}|{res.detail}|{res.tui or ''}")
PYEOF

JUMP="$FIX/jump.py"
cat > "$JUMP" <<'PYEOF'
"""switch_client_to_pane against the real server: prints its result (t2349).

AIT_LIVE_AFTER_IDS=kill|break kills the destination pane, or moves it to a
window of its own, right after the destination's ids were read — the window
between the lookup and the dispatch. AIT_LIVE_JUMP_MODE selects the switch:

* (unset) — `switch_client_to_pane`, the guarded jump;
* `pre_fix` — the pre-t2372 three-call switch, kept VERBATIM below (the shipped
  `switch_to_pane_anywhere` no longer makes it): the control that proves the
  seam can bite;
* `anywhere` — the shipped `switch_to_pane_anywhere(pane, client=name)`;
* `anywhere_implicit` — the shipped `switch_to_pane_anywhere(pane)`, no client
  (the monitor's call shape).
"""
import os
import sys

import agent_launch_utils as alu
from tmux_exec import TmuxClient


def pre_fix_switch(pane_id, client=None):
    """`switch_to_pane_anywhere` as it was before t2372 (two name reads, then
    switch-client, select-window and select-pane as separate calls)."""
    def _display(fmt):
        rc, out = alu._TMUX.run(["display-message", "-p", "-t", pane_id, fmt])
        if rc != 0:
            return None
        value = out.strip()
        return value or None

    sess = _display("#{session_name}")
    if not sess:
        return False
    win = _display("#{window_index}")
    if not win:
        return False
    switch = ["switch-client", "-t", alu.tmux_session_target(sess)]
    if client:
        switch[1:1] = ["-c", client]
    for args in (switch,
                 ["select-window", "-t", alu.tmux_window_target(sess, win)],
                 ["select-pane", "-t", pane_id]):
        rc, _ = alu._TMUX.run(args)
        if rc != 0:
            return False
    return True


pane, name, pid = sys.argv[1:4]
mode = os.environ.get("AIT_LIVE_JUMP_MODE", "")
pre_fix = mode == "pre_fix"
after = os.environ.get("AIT_LIVE_AFTER_IDS", "")
if after:
    _real_run = alu._TMUX.run
    # The id read is the helper's first display-message; the three-call
    # switch reads the session name and then the window index.
    _reads_before_dispatch = 2 if pre_fix else 1
    _reads = []

    def _run(args, *a, **k):
        result = _real_run(args, *a, **k)
        if args and args[0] == "display-message":
            _reads.append(args)
            if len(_reads) == _reads_before_dispatch:
                verb = (["kill-pane", "-t", pane] if after == "kill"
                        else ["break-pane", "-d", "-s", pane])
                TmuxClient().run(verb)
        return result
    alu._TMUX.run = _run
if pre_fix:
    print("moved" if pre_fix_switch(pane, client=name) else "failed")
elif mode == "anywhere":
    print("moved" if alu.switch_to_pane_anywhere(pane, client=name) else "failed")
elif mode == "anywhere_implicit":
    print("moved" if alu.switch_to_pane_anywhere(pane) else "failed")
else:
    print(alu.switch_client_to_pane(pane, client=name, client_pid=pid))
PYEOF

PYPATH="$PROJECT_DIR/.aitask-scripts:$PROJECT_DIR/.aitask-scripts/lib"
field() { local IFS='|'; local -a f; read -ra f <<<"$1"; printf '%s' "${f[$2]:-}"; }

# --- server: A (the caller's session), B (the target), C (the control client's)
T -f /dev/null new-session -d -s sel_a -x 160 -y 48 -n base -c "$ROOT" "tail -f /dev/null"
T new-session -d -s sel_b -x 160 -y 48 -n base -c "$ROOT" "tail -f /dev/null"
T new-session -d -s sel_c -x 160 -y 48 -n base -c "$ROOT" "tail -f /dev/null"
T new-session -d -s sel_d -x 160 -y 48 -n base -c "$ROOT" "tail -f /dev/null"
# F: a caller session nobody ever views (case 10).
T new-session -d -s sel_f -x 160 -y 48 -n base -c "$ROOT" "tail -f /dev/null"
CALLER_PANE="$(T display-message -p -t '=sel_a:base' '#{pane_id}')"
SOCKET_PATH="$(T display-message -p '#{socket_path}')"
SERVER_PID="$(T display-message -p '#{pid}')"
SESSION_A_ID="$(T display-message -p -t '=sel_a' '#{session_id}')"
CALLER_TMUX="$SOCKET_PATH,$SERVER_PID,${SESSION_A_ID#\$}"
B_PANE="$(T display-message -p -t '=sel_b:base' '#{pane_id}')"
B_WINDOW="$(T display-message -p -t '=sel_b:base' '#{window_id}')"
SESSION_B_ID="$(T display-message -p -t '=sel_b' '#{session_id}')"
B_TMUX="$SOCKET_PATH,$SERVER_PID,${SESSION_B_ID#\$}"
D_PANE="$(T display-message -p -t '=sel_d:base' '#{pane_id}')"
SESSION_D_ID="$(T display-message -p -t '=sel_d' '#{session_id}')"
D_TMUX="$SOCKET_PATH,$SERVER_PID,${SESSION_D_ID#\$}"
F_PANE="$(T display-message -p -t '=sel_f:base' '#{pane_id}')"
SESSION_F_ID="$(T display-message -p -t '=sel_f' '#{session_id}')"
F_TMUX="$SOCKET_PATH,$SERVER_PID,${SESSION_F_ID#\$}"

# A real terminal client in A, and a control client in C. Each client's stdin
# is a FIFO this shell holds open on fd 9 (closed by cleanup), so neither sees
# EOF while the test runs and nothing outlives it.
mkfifo "$FIX/clients.in"
TERM=xterm-256color script -qfc "tmux -L $SOCK attach -t =sel_a" /dev/null \
    >/dev/null 2>&1 <"$FIX/clients.in" &
BG_PIDS+=($!)
exec 9>"$FIX/clients.in"
mkfifo "$FIX/control.in"
tmux -L "$SOCK" -C attach -t =sel_c >/dev/null 2>&1 <"$FIX/control.in" &
BG_PIDS+=($!)
exec 8>"$FIX/control.in"

tty_session() {   # tty_session <tty> -> that terminal client's session
    T list-clients -F '#{client_tty}|#{client_session}' 2>/dev/null \
        | awk -F'|' -v t="$1" '$1 == t {print $2; exit}'
}
attach_terminal() {   # attach_terminal <session> [-r]: sets NEW_TTY to the new client's tty
    local before ro="${2:-}"
    before="$(T list-clients -F '#{client_tty}' 2>/dev/null | sort)"
    TERM=xterm-256color script -qfc "tmux -L $SOCK attach $ro -t =$1" /dev/null \
        >/dev/null 2>&1 <"$FIX/clients.in" &
    BG_PIDS+=($!)
    NEW_TTY=""
    for _ in $(seq 1 100); do
        NEW_TTY="$(comm -13 <(printf '%s\n' "$before") \
            <(T list-clients -F '#{client_tty}' 2>/dev/null | sort) | head -n1)"
        [[ -n "$NEW_TTY" ]] && return 0
        sleep 0.05
    done
    return 1
}
client_row() {   # client_row <control 0|1> -> "<tty>|<session>"
    T list-clients -F '#{client_control_mode}|#{client_tty}|#{client_session}' 2>/dev/null \
        | awk -F'|' -v c="$1" '$1 == c {print $2 "|" $3; exit}'
}
for _ in $(seq 1 100); do
    [[ -n "$(client_row 0)" && -n "$(client_row 1)" ]] && break
    sleep 0.05
done
TTY="$(field "$(client_row 0)" 0)"
if [[ -z "$TTY" || -z "$(client_row 1)" ]]; then
    echo "FAIL: setup — clients did not attach: $(T list-clients 2>&1)"
    exit 1
fi
echo "SETUP:ok (terminal client $TTY in sel_a, control client in sel_c)"
# The client loop `#{L:}` (tmux >= 3.4) — measured, never read off `tmux -V`.
# Clients are attached here, so a tmux that has it expands this non-empty.
HAS_CLIENT_LOOP=0
[[ -n "$(T display-message -p '#{L:x}')" ]] && HAS_CLIENT_LOOP=1
echo "NOTE: $(tmux -V), client loop: $HAS_CLIENT_LOOP"

spawn() {   # spawn <root> [env...] -> "<status>|<pane>|<window>|<detail>|<tui>"
    # The caller is a pane in A unless CALLER_IN_B=1 (B's base pane),
    # CALLER_IN_F=1 (F's pane, which nobody views) or CALLER_IN_SP=1 (case 15's
    # spaced-name session) is among the env words. The target session is B
    # unless SPAWN_SESSION=<name> names another.
    local root="$1"; shift
    local tmux_env="$CALLER_TMUX" pane="$CALLER_PANE" session=sel_b w
    for w in "$@"; do
        [[ "$w" == CALLER_IN_B=1 ]] && { tmux_env="$B_TMUX"; pane="$B_PANE"; }
        [[ "$w" == CALLER_IN_F=1 ]] && { tmux_env="$F_TMUX"; pane="$F_PANE"; }
        [[ "$w" == CALLER_IN_SP=1 ]] && { tmux_env="$SP_TMUX"; pane="$SP_PANE"; }
        [[ "$w" == SPAWN_SESSION=* ]] && session="${w#SPAWN_SESSION=}"
    done
    env "$@" TMUX="$tmux_env" TMUX_PANE="$pane" PYTHONPATH="$PYPATH" \
        "$PYTHON_BIN" "$DRIVER" "$root" "$session" 2>>"$FIX/spawn.err"
}
client_session() { tty_session "$TTY"; }
client_pane() { T display-message -p -c "$TTY" '#{pane_id}' 2>/dev/null; }
client_window() { T display-message -p -c "$TTY" '#{window_id}' 2>/dev/null; }
windows_in_b() { T list-windows -t '=sel_b' -F '#{window_id}' | wc -l | tr -d ' '; }
tty_pane() { T display-message -p -c "$1" '#{pane_id}' 2>/dev/null; }
tty_window() { T display-message -p -c "$1" '#{window_id}' 2>/dev/null; }
place() {   # place <tty> <pane> [<session>]: that client on EXACTLY that pane, or the run fails
    # <session> pins the session: a window shared by a session group is in
    # every session of it, and the pane read names whichever tmux resolves.
    local target sid
    target="$(T display-message -p -t "$2" '#{session_id}:#{window_id}.#{pane_id}')"
    if [[ -n "${3:-}" ]]; then
        sid="$(T display-message -p -t "=$3:" '#{session_id}')"
        target="$sid:${target#*:}"
    fi
    local err
    err="$(T switch-client -c "$1" -t "$target" 2>&1)"
    if [[ "$(tty_pane "$1")" != "$2" || ( -n "${3:-}" && "$(tty_session "$1")" != "$3" ) ]]; then
        echo "FAIL: setup — could not place $1 on $2${3:+ in $3} via '$target' (it is on '$(tty_pane "$1")' in '$(tty_session "$1")'; tmux: ${err:-no error})"
        exit 1
    fi
}
snapshot() {   # every terminal client's session, window and pane, sorted
    T list-clients -F '#{client_control_mode}|#{client_tty}|#{client_session}|#{window_id}|#{pane_id}' \
        2>/dev/null | awk -F'|' '$1 == 0' | sort
}
on_pane() {   # on_pane <pane> -> how many terminal clients are on it now
    snapshot | awk -F'|' -v p="$1" '$5 == p' | wc -l | tr -d ' '
}

# --- 1: cold spawn for B, from a pane in A -------------------------------------
place "$TTY" "$CALLER_PANE"
out="$(spawn "$ROOT")"
agent="$(field "$out" 1)"
assert_eq "1: cold spawn status" "spawned" "$(field "$out" 0)"
assert_eq "1: no warning" "" "$(field "$out" 3)"
assert_eq "1: terminal client moved to the target session" "sel_b" "$(client_session)"
assert_eq "1: terminal client on the agent pane" "$agent" "$(client_pane)"
assert_eq "1: control client not moved" "sel_c" "$(field "$(client_row 1)" 1)"
wins_after_cold="$(windows_in_b)"

# --- 2: back in A, a second call focuses the same pane ------------------------
place "$TTY" "$CALLER_PANE"
assert_eq "2: setup — client back in A" "sel_a" "$(client_session)"
out="$(spawn "$ROOT")"
assert_eq "2: repeat status" "focused" "$(field "$out" 0)"
assert_eq "2: same agent pane" "$agent" "$(field "$out" 1)"
assert_eq "2: terminal client in the target session" "sel_b" "$(client_session)"
assert_eq "2: terminal client on the agent pane" "$agent" "$(client_pane)"
assert_eq "2: no new window" "$wins_after_cold" "$(windows_in_b)"

# --- 3: same-session caller who moved on during the companion spawn ------------
# The caller pane is B's base pane, and the initiator is ON it (after case 2 it
# sat on the agent pane in another window — then it would not be the caller
# pane's viewer at all). Its early guarded jump takes it to the new window at
# creation; the user then navigates back, and nothing pulls them again.
place "$TTY" "$B_PANE"
assert_eq "3: setup — client in B" "sel_b" "$(client_session)"
rm -f "$FIX/jumps_3.log"
out="$(spawn "$ROOT_SAME" CALLER_IN_B=1 AIT_LIVE_NAVIGATE_TO="$B_WINDOW" \
    AIT_LIVE_JUMP_LOG="$FIX/jumps_3.log")"
assert_eq "3: cold spawn status" "spawned" "$(field "$out" 0)"
assert_contains "3: the companion warned" "companion_not_spawned" "$(field "$out" 3)"
assert_eq "3: the early jump moved the client, THEN the user navigated" \
    "jump:moved:from=$B_PANE|navigate" "$(paste -sd'|' "$FIX/jumps_3.log")"
assert_eq "3: the client stays in B" "sel_b" "$(client_session)"
assert_eq "3: the client stays on the window the user chose" "$B_WINDOW" "$(client_window)"
place "$TTY" "$B_PANE"
out="$(spawn "$ROOT_SAME_MUTANT" CALLER_IN_B=1 AIT_LIVE_NAVIGATE_TO="$B_WINDOW" \
    AIT_LIVE_MUTANT_ALWAYS_FOCUS=1)"
assert_eq "3X: an unconditional focus pulls the client back (control)" \
    "$(field "$out" 1)" "$(client_pane)"

# --- 4: same-session caller who switched SESSIONS during the companion spawn ---
place "$TTY" "$B_PANE"
assert_eq "4: setup — client in B" "sel_b" "$(client_session)"
rm -f "$FIX/jumps_4.log" "$FIX/jumps_4X.log"
out="$(spawn "$ROOT_SWITCH" CALLER_IN_B=1 AIT_LIVE_SWITCH_CLIENT="$TTY|sel_a" \
    AIT_LIVE_JUMP_LOG="$FIX/jumps_4.log")"
assert_eq "4: cold spawn status" "spawned" "$(field "$out" 0)"
assert_eq "4: the early jump moved the client, THEN the user switched sessions" \
    "jump:moved:from=$B_PANE|navigate" "$(paste -sd'|' "$FIX/jumps_4.log")"
assert_eq "4: the client stays in the session the user chose" "sel_a" "$(client_session)"
place "$TTY" "$B_PANE"
out="$(spawn "$ROOT_SWITCH_MUTANT" CALLER_IN_B=1 AIT_LIVE_SWITCH_CLIENT="$TTY|sel_a" \
    AIT_LIVE_MUTANT_ALWAYS_FOCUS=1 AIT_LIVE_JUMP_LOG="$FIX/jumps_4X.log")"
assert_eq "4X: ... the mutant's one jump comes after the switch" \
    "navigate|jump:moved:from=-" "$(paste -sd'|' "$FIX/jumps_4X.log")"
assert_eq "4X: a jump decided after startup pulls the client back (control)" \
    "sel_b" "$(client_session)"

# --- X: mutant control — the cold-spawn assertion can fail --------------------
place "$TTY" "$CALLER_PANE"
out="$(spawn "$ROOT_MUTANT" AIT_LIVE_MUTANT_NO_FIRST_FOCUS=1)"
assert_eq "X: mutant cold spawn status" "spawned" "$(field "$out" 0)"
assert_eq "X: without the focus the client stays in A (control)" "sel_a" "$(client_session)"

# --- 7: the initiator read through a control client ------------------------------
# (Before 5/6, while the initiating terminal client still views A; nobody views
# B at this point.) Control-mode command syntax: single-quoted arguments. The
# first %begin/%end block answers the attach itself and is empty, so take the
# lines of the first non-empty block: `list-clients` prints one per client.
place "$TTY" "$CALLER_PANE"
init_fmt="$(PYTHONPATH="$PYPATH" "$PYTHON_BIN" -c \
    'from monitor import monitor_core as mc; print(mc._SITREP_INITIATOR_FORMAT)')"
via_control() {   # via_control -> the initiator read sent through a control client
    printf "list-clients -F '%s'\n" "$init_fmt" \
        | timeout 10 tmux -L "$SOCK" -C attach -t =sel_c 2>/dev/null \
        | awk '/^%begin/ {g=1; n=0; next}
               /^%end/ {g=0; if (n) exit; next}
               g && NF {print; n++}'
}
initiator_of() {   # initiator_of <caller pane> <canned list> -> parsed:<name> | none:<why>
    CTL_OUT="$2" PYTHONPATH="$PYPATH" "$PYTHON_BIN" - "$1" <<'PYEOF'
import os
import sys
from monitor import monitor_core as mc

class Canned:
    def tmux_run(self, args, timeout=5.0):
        return 0, os.environ["CTL_OUT"] + "\n"

found, why = mc._sitrep_initiator(Canned(), sys.argv[1])
print(f"parsed:{found.name}" if found else f"none:{why}")
PYEOF
}
listed="$(via_control)"
assert_contains "7: the read through a control client lists the control clients too" \
    "$(printf '\t1\t0\t')" "$listed"
assert_eq "7a: via a control client, the one writable viewer of the caller pane is found" \
    "parsed:$TTY" "$(initiator_of "$CALLER_PANE" "$listed")"
assert_eq "7b: a pane nobody views (B's) has no initiator — no control row counts" \
    "none:no_client" "$(initiator_of "$B_PANE" "$listed")"
ctl_pane="$(printf '%s\n' "$listed" | awk -F'\t' '$3 == "1" {print $6; exit}')"
assert_eq "7b: ... not even on the control client's own pane" \
    "none:no_client" "$(initiator_of "$ctl_pane" "$listed")"
# Two control clients share that pane (the long-lived one and the one that
# sent this read): make exactly ONE of them writable.
as_terminal="$(printf '%s\n' "$listed" | awk -F'\t' -v OFS='\t' -v p="$ctl_pane" \
    '!done && $6 == p && $3 == "1" {$3 = "0"; done = 1} {print}')"
assert_contains "7b: control — the same rows with that client writable find it" \
    "parsed:" "$(initiator_of "$ctl_pane" "$as_terminal")"

# --- 9: the guarded jump itself, against the real server (t2349) --------------
# The destination is the second pane of a window in E, so a pane killed after
# the id read leaves its session and window alive.
T new-session -d -s sel_e -x 160 -y 48 -n base -c "$ROOT" "tail -f /dev/null"
dest_pane() { T split-window -d -P -F '#{pane_id}' -t '=sel_e:base' "tail -f /dev/null"; }
jump() {   # jump <pane> <client> <pid> [env...] -> result; the caller's context by default
    local pane="$1" name="$2" pid="$3"; shift 3
    env TMUX="$CALLER_TMUX" TMUX_PANE="$CALLER_PANE" "$@" PYTHONPATH="$PYPATH" \
        "$PYTHON_BIN" "$JUMP" "$pane" "$name" "$pid" 2>>"$FIX/spawn.err"
}
tty_pid() {
    T list-clients -F '#{client_tty}|#{client_pid}' | awk -F'|' -v t="$1" '$1 == t {print $2; exit}'
}
if [[ "$HAS_CLIENT_LOOP" == 1 ]]; then NOT_HIS="absent"; else NOT_HIS="skipped"; fi
T switch-client -c "$TTY" -t '=sel_a'
TTY_PID="$(tty_pid "$TTY")"
d="$(dest_pane)"
assert_eq "9a: right name, wrong pid -> $NOT_HIS" "$NOT_HIS" "$(jump "$d" "$TTY" 1)"
assert_eq "9a: ... and the client is not moved" "sel_a" "$(client_session)"
assert_eq "9b: right name and pid -> moved" "moved" "$(jump "$d" "$TTY" "$TTY_PID")"
assert_eq "9b: ... the client is in E" "sel_e" "$(client_session)"
assert_eq "9b: ... on the destination pane" "$d" "$(client_pane)"
T switch-client -c "$TTY" -t '=sel_a'

attach_terminal sel_d || { echo "FAIL: setup — 9c second terminal did not attach"; exit 1; }
SECOND="$NEW_TTY"
d="$(dest_pane)"
assert_eq "9c-i: two terminals, the caller's context -> moved" "moved" \
    "$(jump "$d" "$TTY" "$TTY_PID")"
assert_eq "9c-i: ... the initiator moved" "sel_e" "$(client_session)"
assert_eq "9c-i: ... the second terminal did not" "sel_d" "$(tty_session "$SECOND")"
T switch-client -c "$TTY" -t '=sel_a'
resolved_in_d="$(TMUX="$D_TMUX" TMUX_PANE="$D_PANE" tmux -L "$SOCK" \
    if-shell -F -t "$d" 1 "display-message -p '#{client_name}'")"
if [[ "$resolved_in_d" != "$SECOND" ]]; then
    echo "FAIL: setup — 9c-ii: D's context resolves '$resolved_in_d', not the second terminal $SECOND"
    exit 1
fi
if [[ "$HAS_CLIENT_LOOP" == 1 ]]; then
    assert_eq "9c-ii: D's context, client loop -> moved anyway" "moved" \
        "$(jump "$d" "$TTY" "$TTY_PID" TMUX="$D_TMUX" TMUX_PANE="$D_PANE")"
    assert_eq "9c-ii: ... the initiator moved" "sel_e" "$(client_session)"
else
    assert_eq "9c-ii: D's context, no client loop -> skipped" "skipped" \
        "$(jump "$d" "$TTY" "$TTY_PID" TMUX="$D_TMUX" TMUX_PANE="$D_PANE")"
    assert_eq "9c-ii: ... the initiator is not moved" "sel_a" "$(client_session)"
fi
assert_eq "9c-ii: ... the second terminal never moves" "sel_d" "$(tty_session "$SECOND")"
T switch-client -c "$TTY" -t '=sel_a'
jump "$d" "$TTY" 1 >/dev/null
jump "$d" "$TTY" 1 TMUX="$D_TMUX" TMUX_PANE="$D_PANE" >/dev/null
assert_eq "9c: a wrong pid in either context moves the initiator in neither" \
    "sel_a" "$(client_session)"
assert_eq "9c: ... nor the second terminal" "sel_d" "$(tty_session "$SECOND")"
T detach-client -t "$SECOND"

d="$(dest_pane)"
assert_eq "9d: the destination killed after the id read -> failed" "failed" \
    "$(jump "$d" "$TTY" "$TTY_PID" AIT_LIVE_AFTER_IDS=kill)"
assert_eq "9d: ... and the client is where it was" "sel_a" "$(client_session)"
d="$(dest_pane)"
assert_eq "9d: the destination moved to its own window after the id read -> failed" \
    "failed" "$(jump "$d" "$TTY" "$TTY_PID" AIT_LIVE_AFTER_IDS=break)"
assert_eq "9d: ... and the client is where it was" "sel_a" "$(client_session)"
d="$(dest_pane)"
assert_eq "9dX: the pre-fix three-call switch through the same seam fails too" "failed" \
    "$(jump "$d" "$TTY" "$TTY_PID" AIT_LIVE_AFTER_IDS=kill AIT_LIVE_JUMP_MODE=pre_fix)"
assert_eq "9dX: ... but leaves the client in the destination session (control)" \
    "sel_e" "$(client_session)"
place "$TTY" "$CALLER_PANE"
# 9dA: the shipped switch_to_pane_anywhere through the same seam — ONE
# full-target switch-client (t2372), so the client stays where it was.
for verb in kill break; do
    d="$(dest_pane)"
    assert_eq "9dA: switch_to_pane_anywhere, destination ${verb}ed after the id read -> failed" \
        "failed" "$(jump "$d" "$TTY" "$TTY_PID" AIT_LIVE_AFTER_IDS="$verb" \
            AIT_LIVE_JUMP_MODE=anywhere)"
    assert_eq "9dA: ... and the client is where it was ($verb)" "$CALLER_PANE" "$(client_pane)"
done
d="$(dest_pane)"
assert_eq "9e: switch_to_pane_anywhere(client=) -> moved" "moved" \
    "$(jump "$d" "$TTY" "$TTY_PID" AIT_LIVE_JUMP_MODE=anywhere)"
assert_eq "9e: ... the client is in E" "sel_e" "$(client_session)"
assert_eq "9e: ... on the destination pane" "$d" "$(client_pane)"
place "$TTY" "$CALLER_PANE"
# 9f: no client= at all, from the caller's context — TmuxMonitor.switch_to_pane's
# call shape: tmux resolves the caller's own client, and lands it on the pane.
# A window of its own: the splits above have used up the base window's room.
d="$(T new-window -d -P -F '#{pane_id}' -t '=sel_e:' "tail -f /dev/null")"
[[ -n "$d" ]] || { echo "FAIL: setup — 9f destination pane not created"; exit 1; }
assert_eq "9f: switch_to_pane_anywhere(pane), the caller's context -> moved" "moved" \
    "$(jump "$d" "-" "-" AIT_LIVE_JUMP_MODE=anywhere_implicit)"
assert_eq "9f: ... the caller's client is in E" "sel_e" "$(client_session)"
assert_eq "9f: ... on the destination pane" "$d" "$(client_pane)"
place "$TTY" "$CALLER_PANE"

# --- 5: the initiator detaches; a second terminal must not be moved -----------
# (Last: it detaches the initiating clients.)
attach_terminal sel_d || { echo "FAIL: setup — second terminal did not attach"; exit 1; }
OTHER_TTY="$NEW_TTY"
place "$TTY" "$CALLER_PANE"
place "$OTHER_TTY" "$D_PANE"
assert_eq "5: setup — initiator in A" "sel_a" "$(tty_session "$TTY")"
assert_eq "5: setup — second terminal in D" "sel_d" "$(tty_session "$OTHER_TTY")"
out="$(spawn "$ROOT_DETACH" AIT_LIVE_DETACH_CLIENT="$TTY")"
assert_eq "5: cold spawn status" "spawned" "$(field "$out" 0)"
assert_eq "5: the initiator is gone" "" "$(tty_session "$TTY")"
assert_eq "5: the second terminal is not moved" "sel_d" "$(tty_session "$OTHER_TTY")"
attach_terminal sel_a || { echo "FAIL: setup — replacement initiator did not attach"; exit 1; }
INIT2="$NEW_TTY"
place "$INIT2" "$CALLER_PANE"
place "$OTHER_TTY" "$D_PANE"
out="$(spawn "$ROOT_DETACH_MUTANT" AIT_LIVE_DETACH_CLIENT="$INIT2" \
    AIT_LIVE_MUTANT_IMPLICIT_CLIENT=1)"
assert_eq "5X: an implicit client moves the second terminal (control)" \
    "sel_b" "$(tty_session "$OTHER_TTY")"

# --- 6: the initiator closes; a replacement may get its pty name ---------------
reuse_case() {   # reuse_case <root> <label> <seam env> [env...] -> sets REPL_TTY, REUSED
    local root="$1" label="$2" seam="$3"; shift 3
    attach_terminal sel_a || { echo "FAIL: setup — $label initiator did not attach"; exit 1; }
    local init="$NEW_TTY" out_file="$FIX/replace_$label.out"
    place "$init" "$CALLER_PANE"
    out="$(spawn "$root" "$seam=$init|sel_d|$FIX/clients.in|$out_file" "$@")"
    assert_eq "$label: cold spawn status" "spawned" "$(field "$out" 0)"
    local repl
    repl="$(cat "$out_file" 2>/dev/null)"
    REPL_TTY="$(field "$repl" 0)"
    [[ -n "$(field "$repl" 1)" ]] && BG_PIDS+=("$(field "$repl" 1)")
    REUSED=0
    [[ -n "$REPL_TTY" && "$REPL_TTY" == "$init" ]] && REUSED=1
    if [[ -z "$REPL_TTY" ]]; then
        echo "FAIL: setup — $label replacement terminal did not attach"; exit 1
    fi
    echo "NOTE: $label: initiator $init, replacement $REPL_TTY (pty reused: $REUSED)"
}
reuse_case "$ROOT_REUSE" 6 AIT_LIVE_REPLACE_CLIENT
assert_eq "6: the replacement terminal is not moved" "sel_d" "$(tty_session "$REPL_TTY")"
reuse_case "$ROOT_REUSE_MUTANT" 6X AIT_LIVE_REPLACE_CLIENT AIT_LIVE_MUTANT_NO_PID_CHECK=1
if [[ "$REUSED" == 1 ]]; then
    assert_eq "6X: a name-only identity moves the replacement (control)" \
        "sel_b" "$(tty_session "$REPL_TTY")"
else
    echo "NOTE: 6X: pty not reused this run — the control needs a reused name;" \
        "the reuse logic is pinned by tests/test_sitrep_window.py"
fi

# --- 8: the initiator is replaced in the gap between its check and the switch --
# (t2349) The last moment after the last identity read: in the fix that is just
# before the one guarded dispatch; under the t2338 two-call mutant it is
# between that mutant's `list-clients` check and its separate switch.
reuse_case "$ROOT_GAP" 8 AIT_LIVE_REPLACE_IN_GAP
assert_eq "8: the replacement terminal is not moved" "sel_d" "$(tty_session "$REPL_TTY")"
reuse_case "$ROOT_GAP_MUTANT" 8X AIT_LIVE_REPLACE_IN_GAP AIT_LIVE_MUTANT_TWO_CALL=1
if [[ "$REUSED" == 1 ]]; then
    assert_eq "8X: a check and a switch two calls apart move the replacement (control)" \
        "sel_b" "$(tty_session "$REPL_TTY")"
else
    echo "NOTE: 8X: pty not reused this run — the control needs a reused name"
fi

# --- 10: an unviewed caller; bystanders in D and on B (t2372) ------------------
# The caller is F's pane, which no terminal views: nobody is the initiator. Each
# subcase places a terminal in D and one on B, and compares every terminal's
# session, window and pane before and after — state left by earlier cases
# cannot satisfy it.
attach_terminal sel_d || { echo "FAIL: setup — 10 D terminal did not attach"; exit 1; }
VIEW_D="$NEW_TTY"
attach_terminal sel_b || { echo "FAIL: setup — 10 B terminal did not attach"; exit 1; }
VIEW_B="$NEW_TTY"
if [[ "$(on_pane "$F_PANE")" != 0 ]]; then
    echo "FAIL: setup — 10: a terminal views F's pane"; exit 1
fi
agent_window="$(T display-message -p -t "$agent" '#{window_id}')"

place "$VIEW_D" "$D_PANE"; place "$VIEW_B" "$B_PANE"
before="$(snapshot)"
out="$(spawn "$ROOT" CALLER_IN_F=1)"
assert_eq "10a: a focus with nobody on the caller pane fails" "focus_failed" "$(field "$out" 0)"
assert_eq "10a: ... and moves nobody" "$before" "$(snapshot)"
place "$VIEW_D" "$D_PANE"; place "$VIEW_B" "$B_PANE"
out="$(spawn "$ROOT" CALLER_IN_F=1 AIT_LIVE_MUTANT_UNGUARDED_FOCUS=1)"
assert_eq "10aX: the old implicit focus moves some terminal onto the agent (control)" \
    "1" "$(( $(on_pane "$agent") >= 1 ))"

reset_repair() {   # remove $ROOT's TUI and companion; the B viewer on the agent
    local p
    for p in $(T list-panes -t "$agent" -F '#{pane_id}'); do
        [[ "$p" != "$agent" ]] && T kill-pane -t "$p"
    done
    [[ "$(T list-panes -t "$agent" -F '#{pane_id}')" == "$agent" ]] \
        || { echo "FAIL: setup — 10b: the agent window still holds other panes"; exit 1; }
    place "$VIEW_D" "$D_PANE"; place "$VIEW_B" "$agent"
}
companion_in_agent_window() {
    T list-panes -t "$agent" -F '#{pane_id}|#{pane_start_command}' \
        | awk -F'|' '/minimonitor/ {print $1; exit}'
}
reset_repair
d_before="$(snapshot | grep -F "|$VIEW_D|")"
out="$(spawn "$ROOT" CALLER_IN_F=1 AIT_LIVE_SELECT_OTHER_THAN="$agent")"
new_tui="$(field "$out" 4)"
assert_eq "10b: the repair adds the TUI" "added_tui" "$(field "$out" 0)"
assert_contains "10b: ... and re-creates the companion (the detached split ran)" \
    "%" "$(companion_in_agent_window)"
assert_eq "10b: the B viewer keeps the pane IT chose during the repair" \
    "$new_tui" "$(tty_pane "$VIEW_B")"
assert_eq "10b: ... in the same window" "$agent_window" "$(tty_window "$VIEW_B")"
assert_eq "10b: the D terminal is unchanged" "$d_before" "$(snapshot | grep -F "|$VIEW_D|")"
reset_repair
out="$(spawn "$ROOT" CALLER_IN_F=1 AIT_LIVE_SELECT_OTHER_THAN="$agent" \
    AIT_LIVE_MUTANT_RESTORE=1 AIT_LIVE_RESTORE_WINDOW_OF="$agent")"
assert_eq "10bX: the old active-pane restore undoes the viewer's choice (control)" \
    "$agent" "$(tty_pane "$VIEW_B")"

place "$VIEW_D" "$D_PANE"; place "$VIEW_B" "$B_PANE"
before="$(snapshot)"
out="$(spawn "$ROOT_UNVIEWED" CALLER_IN_F=1)"
assert_eq "10c: a cold spawn from an unviewed caller" "spawned" "$(field "$out" 0)"
assert_eq "10c: ... moves nobody (the new window is created detached)" "$before" "$(snapshot)"
place "$VIEW_D" "$D_PANE"; place "$VIEW_B" "$B_PANE"
out="$(spawn "$ROOT_UNVIEWED_MUTANT" CALLER_IN_F=1 AIT_LIVE_MUTANT_SELECTING_CREATE=1)"
assert_eq "10cX: a selecting new-window redirects the B viewer (control)" \
    "$(T display-message -p -t "$(field "$out" 1)" '#{window_id}')" "$(tty_window "$VIEW_B")"

# --- 11: no single writable viewer of the caller pane --------------------------
attach_terminal sel_a || { echo "FAIL: setup — 11 first terminal did not attach"; exit 1; }
T11A="$NEW_TTY"
attach_terminal sel_a || { echo "FAIL: setup — 11 second terminal did not attach"; exit 1; }
T11B="$NEW_TTY"
place_11() {
    place "$T11A" "$CALLER_PANE"; place "$T11B" "$CALLER_PANE"
    place "$VIEW_D" "$D_PANE"; place "$VIEW_B" "$B_PANE"
    if [[ "$(on_pane "$CALLER_PANE")" != 2 ]]; then
        echo "FAIL: setup — 11: expected exactly two terminals on the caller pane"; exit 1
    fi
}
place_11
before="$(snapshot)"
out="$(spawn "$ROOT")"
assert_eq "11a: two viewers of the caller pane: the focus fails" "focus_failed" "$(field "$out" 0)"
assert_eq "11a: ... and moves neither (nor anyone)" "$before" "$(snapshot)"
place_11
before="$(snapshot)"
out="$(spawn "$ROOT_AMBIG")"
assert_eq "11b: a cold spawn with two viewers" "spawned" "$(field "$out" 0)"
assert_contains "11b: ... warns focus_skipped" "focus_skipped" "$(field "$out" 3)"
assert_eq "11b: ... and moves nobody" "$before" "$(snapshot)"
place_11
out="$(spawn "$ROOT_AMBIG_MUTANT" AIT_LIVE_MUTANT_OLD_READ=1)"
moved_11=0
for t in "$T11A" "$T11B"; do [[ "$(tty_session "$t")" == sel_b ]] && moved_11=$((moved_11 + 1)); done
assert_eq "11X: the old display-message read moves one of the two (control)" "1" "$moved_11"
T detach-client -t "$T11A"; T detach-client -t "$T11B"
attach_terminal sel_a -r || { echo "FAIL: setup — 11c read-only terminal did not attach"; exit 1; }
RO="$NEW_TTY"
place "$RO" "$CALLER_PANE"
if [[ "$(T list-clients -F '#{client_tty}|#{client_readonly}' | awk -F'|' -v t="$RO" '$1 == t {print $2}')" != 1 ]]; then
    echo "FAIL: setup — 11c: the terminal is not read-only"; exit 1
fi
out="$(spawn "$ROOT")"
assert_eq "11c: a sole read-only viewer is not the initiator: the focus fails" \
    "focus_failed" "$(field "$out" 0)"
assert_eq "11c: ... and it is not moved" "$CALLER_PANE" "$(tty_pane "$RO")"
place "$RO" "$CALLER_PANE"
out="$(spawn "$ROOT" AIT_LIVE_MUTANT_ALLOW_READONLY=1)"
assert_eq "11cX: accepting read-only clients moves it (control)" "$agent" "$(tty_pane "$RO")"
T detach-client -t "$RO"

# --- 12: a same-session initiator replaced before the window exists ------------
alone_in() {   # alone_in <tty> <pane> <session>: every other terminal into D; <tty> alone there
    local t
    for t in $(snapshot | awk -F'|' '{print $2}'); do
        [[ "$t" == "$1" ]] || place "$t" "$D_PANE"
    done
    place "$1" "$2" "$3"
    if [[ "$(snapshot | awk -F'|' -v s="$3" '$3 == s' | wc -l | tr -d ' ')" != 1 ]]; then
        echo "FAIL: setup — expected $1 to be the only terminal in $3"; exit 1
    fi
}
alone_in_b() { alone_in "$1" "$B_PANE" sel_b; }
early_case() {   # early_case <root> <label> [env...] -> sets REPL12
    local root="$1" label="$2"; shift 2
    attach_terminal sel_b || { echo "FAIL: setup — $label initiator did not attach"; exit 1; }
    local init="$NEW_TTY" out_file="$FIX/replace_$label.out" log="$FIX/jumps_$label.log"
    # The initiator must be the caller pane's ONE writable viewer, or nothing
    # is inferred (`ambiguous`) and the guarded jump is never reached.
    alone_in_b "$init"
    rm -f "$log"
    out="$(spawn "$root" CALLER_IN_B=1 AIT_LIVE_JUMP_LOG="$log" \
        AIT_LIVE_REPLACE_BEFORE_CREATE="$init|sel_b|$FIX/clients.in|$out_file" "$@")"
    JUMPS12="$(paste -sd'|' "$log" 2>/dev/null)"
    assert_eq "$label: cold spawn status" "spawned" "$(field "$out" 0)"
    local repl
    repl="$(cat "$out_file" 2>/dev/null)"
    REPL12="$(field "$repl" 0)"
    [[ -n "$(field "$repl" 1)" ]] && BG_PIDS+=("$(field "$repl" 1)")
    [[ -n "$REPL12" ]] || { echo "FAIL: setup — $label replacement did not attach"; exit 1; }
    echo "NOTE: $label: initiator $init, replacement $REPL12 (pty reused: $([[ "$REPL12" == "$init" ]] && echo 1 || echo 0))"
}
# Every other writable viewer is out of B, so the initiator IS inferred and the
# early guarded jump really runs (t2372 review: with VIEW_B on B's pane too,
# the inference was `ambiguous` and the jump never ran). `alone_in_b` does it.
early_case "$ROOT_EARLY" 12
assert_eq "12: the early guarded jump ran and refused the replacement" 1 \
    "$([[ "$JUMPS12" == "jump:absent:from=$B_PANE" || "$JUMPS12" == "jump:skipped:from=$B_PANE" ]] \
        && echo 1 || echo "0 ($JUMPS12)")"
assert_eq "12: the replacement stays on the pane it attached to" "$B_PANE" "$(tty_pane "$REPL12")"
T detach-client -t "$REPL12"
early_case "$ROOT_EARLY_MUTANT" 12X AIT_LIVE_MUTANT_SELECTING_CREATE=1
assert_eq "12X: a selecting new-window redirects the replacement (control)" \
    "$(T display-message -p -t "$(field "$out" 1)" '#{window_id}')" "$(tty_window "$REPL12")"
T detach-client -t "$REPL12"

# --- 13: the expected shared-view changes, pinned --------------------------------
reloc_fixture() {   # reloc_fixture <root>: its TUI in an occupied window; VIEW_B on the TUI
    local r="$1" o a t
    o="$(spawn "$r" CALLER_IN_F=1)"
    a="$(field "$o" 1)"; t="$(field "$o" 4)"
    [[ "$(field "$o" 0)" == spawned && -n "$t" ]] \
        || { echo "FAIL: setup — 13: could not spawn $r ($o)"; exit 1; }
    T split-window -d -t "$a" "tail -f /dev/null"       # an unstamped occupant
    T kill-pane -t "$a"
    RELOC_TUI="$t"
    RELOC_WINDOW="$(T display-message -p -t "$t" '#{window_id}')"
    place "$VIEW_D" "$D_PANE"; place "$VIEW_B" "$t"
}
reloc_fixture "$ROOT_RELOC"
d_before="$(snapshot | grep -F "|$VIEW_D|")"
out="$(spawn "$ROOT_RELOC" CALLER_IN_F=1)"
assert_eq "13a: an occupied slot relocates the TUI" "spawned" "$(field "$out" 0)"
assert_contains "13a: ... moved, not re-created" "tui_moved" "$(field "$out" 3)"
assert_eq "13a: the viewer of the moved TUI keeps its session" "sel_b" "$(tty_session "$VIEW_B")"
assert_eq "13a: ... and its window" "$RELOC_WINDOW" "$(tty_window "$VIEW_B")"
assert_eq "13a: ... now on another pane of that window (tmux's fallback)" "1" \
    "$([[ "$(tty_pane "$VIEW_B")" != "$RELOC_TUI" && -n "$(tty_pane "$VIEW_B")" ]] && echo 1 || echo 0)"
assert_eq "13a: the D terminal is unchanged" "$d_before" "$(snapshot | grep -F "|$VIEW_D|")"
reloc_fixture "$ROOT_RELOC_MUTANT"
out="$(spawn "$ROOT_RELOC_MUTANT" CALLER_IN_F=1 AIT_LIVE_MUTANT_SELECTING_CREATE=1)"
assert_eq "13aX: a selecting creation redirects that viewer to the new window (control)" \
    "$(T display-message -p -t "$(field "$out" 1)" '#{window_id}')" "$(tty_window "$VIEW_B")"

attach_terminal sel_a || { echo "FAIL: setup — 13b initiator did not attach"; exit 1; }
T13="$NEW_TTY"
place "$T13" "$CALLER_PANE"; place "$VIEW_D" "$D_PANE"; place "$VIEW_B" "$B_PANE"
if [[ "$(on_pane "$CALLER_PANE")" != 1 ]]; then
    echo "FAIL: setup — 13b: expected exactly one terminal on the caller pane"; exit 1
fi
d_before="$(snapshot | grep -F "|$VIEW_D|")"
out="$(spawn "$ROOT_DEST")"
dest_agent="$(field "$out" 1)"
assert_eq "13b: a cold spawn from A" "spawned" "$(field "$out" 0)"
assert_eq "13b: the initiator is moved to B" "sel_b" "$(tty_session "$T13")"
assert_eq "13b: ... onto the agent" "$dest_agent" "$(tty_pane "$T13")"
assert_eq "13b: the destination viewer keeps its session" "sel_b" "$(tty_session "$VIEW_B")"
assert_eq "13b: ... and sees the agent window: B's current window is shared (expected)" \
    "$(T display-message -p -t "$dest_agent" '#{window_id}')" "$(tty_window "$VIEW_B")"
assert_eq "13b: the D terminal is unchanged" "$d_before" "$(snapshot | grep -F "|$VIEW_D|")"

# --- 14: the initiator navigates between the creation and the early jump -----
# A same-session initiator, alone in B on B's pane, moves away right after the
# agent window is CREATED — before it is stamped, so before the early jump
# (t2372 review). The jump tests, in its own dispatch, that the initiator is
# still on the caller pane, so it stays where it went (`left`, silent). 14aX /
# 14bX: without that test, the name+pid guard alone pulls it back.
attach_terminal sel_b || { echo "FAIL: setup — 14 initiator did not attach"; exit 1; }
T14="$NEW_TTY"
NAV14_WINDOW="$(T new-window -d -P -F '#{window_id}' -t '=sel_b:' 'tail -f /dev/null')"
place_14() { alone_in_b "$T14"; }
place_14
rm -f "$FIX/jumps_14a.log"
out="$(spawn "$ROOT_NAV" CALLER_IN_B=1 AIT_LIVE_NAVIGATE_AFTER_CREATE="window|$NAV14_WINDOW" \
    AIT_LIVE_JUMP_LOG="$FIX/jumps_14a.log")"
assert_eq "14a: cold spawn status" "spawned" "$(field "$out" 0)"
assert_eq "14a: navigated, THEN the early jump found the initiator elsewhere" \
    "navigate|jump:left:from=$B_PANE" "$(paste -sd'|' "$FIX/jumps_14a.log")"
assert_eq "14a: the initiator stays on the window it chose" "$NAV14_WINDOW" "$(tty_window "$T14")"
assert_eq "14a: ... silently" "" "$(grep -o 'focus_[a-z_]*' <<<"$(field "$out" 3)")"
place_14
out="$(spawn "$ROOT_NAV_MUTANT" CALLER_IN_B=1 AIT_LIVE_NAVIGATE_AFTER_CREATE="window|$NAV14_WINDOW" \
    AIT_LIVE_MUTANT_NO_PANE_GUARD=1)"
assert_eq "14aX: without the pane test the jump pulls the initiator back (control)" \
    "$(field "$out" 1)" "$(tty_pane "$T14")"

place_14
rm -f "$FIX/jumps_14b.log"
out="$(spawn "$ROOT_NAVS" CALLER_IN_B=1 AIT_LIVE_NAVIGATE_AFTER_CREATE="session|$T14|sel_a" \
    AIT_LIVE_JUMP_LOG="$FIX/jumps_14b.log")"
assert_eq "14b: cold spawn status" "spawned" "$(field "$out" 0)"
# Without the client loop, tmux checks only the client it resolves for the
# caller's context; with B unviewed that may be another one: `skipped`, which
# moves nothing either.
jumps_14b="$(paste -sd'|' "$FIX/jumps_14b.log")"
if [[ "$HAS_CLIENT_LOOP" == 1 ]]; then
    assert_eq "14b: switched sessions, THEN the early jump found it elsewhere" \
        "navigate|jump:left:from=$B_PANE" "$jumps_14b"
else
    assert_eq "14b: switched sessions, THEN the early jump moved nothing" 1 \
        "$([[ "$jumps_14b" == "navigate|jump:left:from=$B_PANE" \
              || "$jumps_14b" == "navigate|jump:skipped:from=$B_PANE" ]] && echo 1 || echo "0 ($jumps_14b)")"
fi
assert_eq "14b: the initiator stays in the session it chose" "sel_a" "$(tty_session "$T14")"
if [[ "$HAS_CLIENT_LOOP" == 1 ]]; then
    place_14
    out="$(spawn "$ROOT_NAVS_MUTANT" CALLER_IN_B=1 \
        AIT_LIVE_NAVIGATE_AFTER_CREATE="session|$T14|sel_a" AIT_LIVE_MUTANT_NO_PANE_GUARD=1)"
    assert_eq "14bX: without the pane test the jump pulls it back to B (control)" \
        "$(field "$out" 1)" "$(tty_pane "$T14")"
else
    echo "NOTE: 14bX not run: without the client loop the unguarded mutant's move depends on which client tmux resolves"
fi

# 14c: a session GROUPED with B, which shares the caller window and its active
# pane (t2372 review). The pane test alone passes in it, so the guard also
# requires the initiator's own session, and the destination is pinned to it.
T new-session -d -t =sel_b -s sel_grp14
T select-window -t "=sel_grp14:$B_WINDOW"
if [[ "$(T display-message -p -t '=sel_grp14:' '#{window_id}')" != "$B_WINDOW" ]]; then
    echo "FAIL: setup — 14c: the grouped session does not show B's window"; exit 1
fi
place_14
rm -f "$FIX/jumps_14c0.log"
out="$(spawn "$ROOT_GRP" CALLER_IN_B=1 AIT_LIVE_JUMP_LOG="$FIX/jumps_14c0.log")"
assert_eq "14c-i: with a grouped session present, the early jump moves the initiator" \
    "jump:moved:from=$B_PANE" "$(paste -sd'|' "$FIX/jumps_14c0.log")"
assert_eq "14c-i: ... onto the agent" "$(field "$out" 1)" "$(tty_pane "$T14")"
assert_eq "14c-i: ... and keeps it in ITS session (the destination is pinned)" \
    "sel_b" "$(tty_session "$T14")"
place_14
rm -f "$FIX/jumps_14c.log"
out="$(spawn "$ROOT_GRP_NAV" CALLER_IN_B=1 AIT_LIVE_NAVIGATE_AFTER_CREATE="session|$T14|sel_grp14" \
    AIT_LIVE_JUMP_LOG="$FIX/jumps_14c.log")"
assert_eq "14c: cold spawn status" "spawned" "$(field "$out" 0)"
assert_eq "14c: setup — the switch left it on the same pane, in the grouped session" \
    "sel_grp14|$B_PANE" "$(tty_session "$T14")|$(tty_pane "$T14")"
jumps_14c="$(paste -sd'|' "$FIX/jumps_14c.log")"
if [[ "$HAS_CLIENT_LOOP" == 1 ]]; then
    assert_eq "14c: switched to the grouped session, THEN the jump found it elsewhere" \
        "navigate|jump:left:from=$B_PANE" "$jumps_14c"
else
    assert_eq "14c: switched to the grouped session, THEN the jump moved nothing" 1 \
        "$([[ "$jumps_14c" == "navigate|jump:left:from=$B_PANE" \
              || "$jumps_14c" == "navigate|jump:skipped:from=$B_PANE" ]] && echo 1 || echo "0 ($jumps_14c)")"
fi
if [[ "$HAS_CLIENT_LOOP" == 1 ]]; then
    place_14
    out="$(spawn "$ROOT_GRP_NAV_MUTANT" CALLER_IN_B=1 \
        AIT_LIVE_NAVIGATE_AFTER_CREATE="session|$T14|sel_grp14" AIT_LIVE_MUTANT_NO_SESSION_GUARD=1)"
    assert_eq "14cX: without the session test the grouped viewer is moved (control)" \
        "$(field "$out" 1)" "$(tty_pane "$T14")"
else
    echo "NOTE: 14cX not run: without the client loop the mutant's move depends on which client tmux resolves"
fi
place_14    # out of sel_grp14 first: killing a client's session detaches it
T kill-session -t =sel_grp14

# --- 15: a same-session open whose session NAME has a space (t2372 review) ------
# tmux and the sitrep CLI accept such a name. The guard never splices it: the
# session's id is read with the name as an argv value, the dispatch targets ids,
# and the session test compares two tmux-expanded values.
T new-session -d -s 'sel sp15' -x 160 -y 48 -n base -c "$ROOT" "tail -f /dev/null"
SP_PANE="$(T display-message -p -t '=sel sp15:base' '#{pane_id}')"
SESSION_SP_ID="$(T display-message -p -t '=sel sp15:' '#{session_id}')"
SP_TMUX="$SOCKET_PATH,$SERVER_PID,${SESSION_SP_ID#\$}"
alone_in "$T14" "$SP_PANE" 'sel sp15'
rm -f "$FIX/jumps_15a.log"
out="$(spawn "$ROOT_SP" CALLER_IN_SP=1 'SPAWN_SESSION=sel sp15' AIT_LIVE_JUMP_LOG="$FIX/jumps_15a.log")"
assert_eq "15a: cold spawn in the spaced-name session" "spawned" "$(field "$out" 0)"
assert_eq "15a: the early guarded jump moved the initiator" \
    "jump:moved:from=$SP_PANE" "$(paste -sd'|' "$FIX/jumps_15a.log")"
assert_eq "15a: ... onto the agent" "$(field "$out" 1)" "$(tty_pane "$T14")"
assert_eq "15a: ... in its own session" "sel sp15" "$(tty_session "$T14")"
assert_eq "15a: ... with no focus warning" "" "$(grep -o 'focus_[a-z_]*' <<<"$(field "$out" 3)")"
alone_in "$T14" "$SP_PANE" 'sel sp15'
rm -f "$FIX/jumps_15b.log"
out="$(spawn "$ROOT_SP_NAV" CALLER_IN_SP=1 'SPAWN_SESSION=sel sp15' \
    AIT_LIVE_NAVIGATE_AFTER_CREATE="session|$T14|sel_a" AIT_LIVE_JUMP_LOG="$FIX/jumps_15b.log")"
assert_eq "15b: cold spawn status" "spawned" "$(field "$out" 0)"
jumps_15b="$(paste -sd'|' "$FIX/jumps_15b.log")"
if [[ "$HAS_CLIENT_LOOP" == 1 ]]; then
    assert_eq "15b: left the spaced-name session, THEN the jump found it elsewhere" \
        "navigate|jump:left:from=$SP_PANE" "$jumps_15b"
else
    assert_eq "15b: left the spaced-name session, THEN the jump moved nothing" 1 \
        "$([[ "$jumps_15b" == "navigate|jump:left:from=$SP_PANE" \
              || "$jumps_15b" == "navigate|jump:skipped:from=$SP_PANE" ]] && echo 1 || echo "0 ($jumps_15b)")"
fi
assert_eq "15b: the initiator stays in the session it chose" "sel_a" "$(tty_session "$T14")"

if [[ -s "$FIX/spawn.err" ]]; then
    echo "--- driver stderr ---"
    cat "$FIX/spawn.err"
fi

echo ""
echo "Results: $PASS passed, $FAIL failed (of $TOTAL)"
[[ "$FAIL" -eq 0 ]]
