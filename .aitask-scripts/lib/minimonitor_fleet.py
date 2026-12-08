#!/usr/bin/env python3
"""Despawn / respawn every minimonitor companion on the tmux server.

Reached through `aitask_minimonitor.sh`:

* ``ait minimonitor --despawn-all`` — stop EVERY minimonitor, wherever it runs:
  beside a code agent, beside another TUI, or started by hand;
* ``ait minimonitor --respawn-all`` — in CODE-AGENT WINDOWS ONLY: restart every
  companion in its own pane (so it runs the code now on disk), then give a
  companion to every agent window that has none. ``--existing-only`` stops
  after the restarts. A minimonitor beside another TUI is left as it is.

Both act on EVERY session of the gateway's tmux server, take ``--dry-run``, and
never touch an agent pane, a frozen stand-in, a bound helper or a full
`ait monitor`.

A CODE-AGENT WINDOW holds a frozen stand-in, or is named with the agent prefix
(:data:`AGENT_WINDOW_PREFIX`) — live code agents and frozen ones alike.

WHAT COUNTS AS A COMPANION. A pane whose start command is the companion command
(`agent_launch_utils._COMPANION_START_COMMAND`) — the same evidence the spawn
path uses for a companion that is still booting. A minimonitor somebody started
by hand inside a shell pane carries a live marker but a different start command:
closing or respawning that pane would take the user's shell with it. Despawn
therefore ends only its PROCESS (SIGTERM to the marker's pid; the pane stays),
and respawn reports it ``SKIPPED:…|started_by_hand``.

RESTART IN PLACE. ``respawn-pane -k`` reruns the pane's own start command in the
pane's own directory, so the pane id, size, position, the window's focus and the
agent's ``pane-died`` cleanup hook (which names the companion by pane id) all
survive. The marker is cleared first: the new process's single-instance guard
would otherwise read the old process's still-live marker and exit, closing the
pane. A restart is reported ``RESTARTED`` only once the pane carries a live
marker that differs from the one it had; otherwise ``UNVERIFIED``.

FILLING IN. Windows without a companion go through
`maybe_spawn_minimonitor(detached=True)`, so every gate it owns still decides —
the project's ``auto_spawn`` and window prefixes, the three-pane limit and the
per-server spawn lock — and no viewer's focus moves. The project is the one the
session is attributed to; a session that belongs to no project is skipped.

Output is one ``VERB:<pane>|<session>:<window>[|<detail>]`` line per pane or
window acted on, then ``SUMMARY:…``. Exit 1 when tmux cannot be read or any
restart stayed unverified.
"""

from __future__ import annotations

import os
import signal
import sys
import time
from dataclasses import dataclass
from pathlib import Path

_LIB_DIR = Path(__file__).resolve().parent
_SCRIPTS_DIR = _LIB_DIR.parent
for _p in (str(_SCRIPTS_DIR), str(_LIB_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import agent_launch_utils as alu  # noqa: E402
from helper_panes import (  # noqa: E402
    BOUND_HELPER_TARGET_OPTIONS, SITREP_ROOT_OPTION, is_bound_helper,
)
from tmux_exec import AIT_CONTROL_SESSION  # noqa: E402
from monitor_marker import (  # noqa: E402
    MONITOR_KIND_OPTION, monitor_marker_alive, parse_monitor_marker,
)

_SEP = "\t"
#: `#{pane_start_command}` is LAST: it is free text and keeps any separator.
_FIELDS = (
    "#{pane_id}", "#{session_name}", "#{window_id}", "#{window_index}",
    "#{window_name}", f"#{{{MONITOR_KIND_OPTION}}}", "#{@aitask_frozen}",
    "#{pane_dead}", f"#{{{SITREP_ROOT_OPTION}}}",
    *(f"#{{{opt}}}" for opt in BOUND_HELPER_TARGET_OPTIONS),
    "#{pane_start_command}",
)
_FORMAT = _SEP.join(_FIELDS)

#: Window-name prefix of a code-agent window (`agent-pick-…`, `agent-raw-…`).
AGENT_WINDOW_PREFIX = "agent-"

COMPANION = "companion"      # started as `ait minimonitor`
BY_HAND = "by_hand"          # live minimonitor marker, some other start command
MONITOR = "monitor"          # a full `ait monitor` (or an unreadable marker)
AGENT = "agent"              # frozen stand-in or any other real pane
HELPER = "helper"            # shadow / scratchpad
IGNORED = "ignored"          # dead, or a stale marker's leftover pane


@dataclass(frozen=True)
class Pane:
    pane_id: str
    session: str
    window_id: str
    window_index: str
    window_name: str
    marker: str
    frozen: bool
    dead: bool
    sitrep: bool
    kind: str

    @property
    def where(self) -> str:
        return f"{self.session}:{self.window_name}"


def classify(marker: str, frozen: str, dead: str, helper_targets: list[str],
             start_command: str) -> str:
    """One pane's role. Pure. Frozen first, as every helper-pane rule requires."""
    if frozen.strip():
        return AGENT
    if start_command.strip() == alu._COMPANION_START_COMMAND:
        return COMPANION
    if marker:
        if not monitor_marker_alive(marker):
            return IGNORED
        parsed = parse_monitor_marker(marker)
        return BY_HAND if parsed and parsed[0] == "minimonitor" else MONITOR
    if dead.strip() == "1":
        return IGNORED
    if is_bound_helper(*helper_targets):
        return HELPER
    return AGENT


def parse_panes(out: str) -> list[Pane]:
    """Parse a ``list-panes -a -F _FORMAT`` answer. Malformed lines are dropped."""
    panes: list[Pane] = []
    fixed = len(_FIELDS) - 1
    for line in out.splitlines():
        parts = line.split(_SEP, fixed)
        if len(parts) != len(_FIELDS) or not parts[0].startswith("%"):
            continue
        (pane_id, session, window_id, window_index, window_name, marker,
         frozen, dead, sitrep) = parts[:9]
        helper_targets = parts[9:fixed]
        panes.append(Pane(
            pane_id, session, window_id, window_index, window_name, marker,
            bool(frozen.strip()), dead.strip() == "1", bool(sitrep.strip()),
            classify(marker, frozen, dead, helper_targets, parts[fixed]),
        ))
    return panes


def read_panes() -> list[Pane] | None:
    rc, out = alu._TMUX.run(["list-panes", "-a", "-F", _FORMAT])
    return parse_panes(out) if rc == 0 else None


def agent_windows(panes: list[Pane]) -> set[str]:
    """Window ids of the code-agent windows: a frozen stand-in, or the prefix."""
    return {p.window_id for p in panes
            if p.frozen or p.window_name.startswith(AGENT_WINDOW_PREFIX)}


def windows_missing_companion(panes: list[Pane]) -> list[tuple[Pane, bool]]:
    """``(agent_pane, full_height)`` per agent window with an agent and no monitor.

    The agent pane is the frozen stand-in when there is one, else the window's
    first real pane. A window holding any companion, hand-started minimonitor or
    full monitor is not missing one.
    """
    wanted = agent_windows(panes)
    by_window: dict[str, list[Pane]] = {}
    for pane in panes:
        if pane.window_id in wanted:
            by_window.setdefault(pane.window_id, []).append(pane)
    missing: list[tuple[Pane, bool]] = []
    for members in by_window.values():
        if any(p.kind in (COMPANION, BY_HAND, MONITOR) for p in members):
            continue
        agents = [p for p in members if p.kind == AGENT and not p.dead]
        if not agents:
            continue
        agent = next((p for p in agents if p.frozen), agents[0])
        missing.append((agent, any(p.sitrep for p in members)))
    return missing


def _marker(pane_id: str) -> str | None:
    rc, out = alu._TMUX.run(
        ["display-message", "-p", "-t", pane_id, f"#{{{MONITOR_KIND_OPTION}}}"])
    return out.strip() if rc == 0 else None


def _await_restarts(pending: dict[str, str], timeout: float) -> set[str]:
    """Pane ids whose marker became live and different from the old one."""
    done: set[str] = set()
    deadline = time.monotonic() + timeout
    while True:
        for pane_id, old in pending.items():
            if pane_id in done:
                continue
            now = _marker(pane_id)
            if now and now != old and monitor_marker_alive(now):
                done.add(pane_id)
        if len(done) == len(pending) or time.monotonic() >= deadline:
            return done
        time.sleep(0.5)


def _terminate(marker: str) -> bool:
    """SIGTERM the minimonitor a marker names. The pane, a shell, is left alone."""
    parsed = parse_monitor_marker(marker)
    if parsed is None:
        return False
    try:
        os.kill(parsed[1], signal.SIGTERM)
    except OSError:
        return False
    return True


def despawn_all(panes: list[Pane], *, dry_run: bool) -> tuple[list[str], int]:
    lines: list[str] = []
    closed = skipped = 0
    for pane in panes:
        if pane.kind not in (COMPANION, BY_HAND):
            continue
        detail = "|process_only" if pane.kind == BY_HAND else ""
        if dry_run:
            lines.append(f"WOULD_DESPAWN:{pane.pane_id}|{pane.where}{detail}")
        elif not (_terminate(pane.marker) if pane.kind == BY_HAND else
                  alu._TMUX.run(["kill-pane", "-t", pane.pane_id])[0] == 0):
            lines.append(f"SKIPPED:{pane.pane_id}|{pane.where}|kill_failed")
            skipped += 1
            continue
        else:
            lines.append(f"DESPAWNED:{pane.pane_id}|{pane.where}{detail}")
        closed += 1
    verb = "would_despawn" if dry_run else "despawned"
    lines.append(f"SUMMARY:{verb}={closed} skipped={skipped}")
    return lines, 0


def respawn_all(panes: list[Pane], *, dry_run: bool, existing_only: bool,
                stagger: float, wait: float) -> tuple[list[str], int]:
    lines: list[str] = []
    skipped = 0
    pending: dict[str, str] = {}
    located: dict[str, Pane] = {}
    wanted = agent_windows(panes)
    for pane in panes:
        if pane.window_id not in wanted:
            continue                    # beside another TUI: not ours to restart
        if pane.kind == BY_HAND:
            lines.append(f"SKIPPED:{pane.pane_id}|{pane.where}|started_by_hand")
            skipped += 1
            continue
        if pane.kind != COMPANION:
            continue
        if dry_run:
            lines.append(f"WOULD_RESTART:{pane.pane_id}|{pane.where}")
            pending[pane.pane_id] = pane.marker
            continue
        # Clear first: the new process's guard must not read the old marker.
        alu._TMUX.run(["set-option", "-pu", "-t", pane.pane_id, MONITOR_KIND_OPTION])
        rc, _ = alu._TMUX.run(["respawn-pane", "-k", "-t", pane.pane_id])
        if rc != 0:
            lines.append(f"SKIPPED:{pane.pane_id}|{pane.where}|respawn_failed")
            skipped += 1
            continue
        pending[pane.pane_id] = pane.marker
        located[pane.pane_id] = pane
        time.sleep(stagger)

    spawned = 0
    if not existing_only:
        roots = {s.session: s.project_root
                 for s in alu.discover_aitasks_sessions()}
        for agent, full_height in windows_missing_companion(panes):
            root = roots.get(agent.session)
            if root is None:
                if agent.session == AIT_CONTROL_SESSION:
                    continue            # the framework's own control session
                lines.append(f"SKIPPED:{agent.pane_id}|{agent.where}|no_project")
                skipped += 1
                continue
            if dry_run:
                lines.append(f"WOULD_SPAWN:{agent.pane_id}|{agent.where}")
                spawned += 1
                continue
            companion = alu.maybe_spawn_minimonitor(
                agent.session, agent.window_name,
                window_index=agent.window_index, project_root=Path(root),
                agent_pane=agent.pane_id, full_height=full_height,
                detached=True)
            if companion:
                lines.append(f"SPAWNED:{companion}|{agent.where}")
                spawned += 1
                time.sleep(stagger)

    if dry_run:
        lines.append(f"SUMMARY:would_restart={len(pending)} "
                     f"would_spawn={spawned} skipped={skipped}")
        lines.append("NOTE:would_spawn is an upper bound - each project's "
                     "auto_spawn, window prefixes and pane limit still decide")
        return lines, 0

    done = _await_restarts(pending, wait) if pending else set()
    for pane_id, pane in located.items():
        verb = "RESTARTED" if pane_id in done else "UNVERIFIED"
        lines.append(f"{verb}:{pane_id}|{pane.where}")
    unverified = len(pending) - len(done)
    lines.append(f"SUMMARY:restarted={len(done)} unverified={unverified} "
                 f"spawned={spawned} skipped={skipped}")
    return lines, 1 if unverified else 0


_USAGE = """\
Usage: ait minimonitor --despawn-all [--dry-run]
       ait minimonitor --respawn-all [--existing-only] [--dry-run]
                                     [--stagger SECS] [--wait SECS]

Acts on every session of this tmux server.
  --despawn-all    Stop every minimonitor, wherever it runs.
  --respawn-all    In code-agent windows (live or frozen) only: restart every
                   minimonitor in its own pane, then add one to every agent
                   window that has none.
  --existing-only  With --respawn-all: restart only, add none.
  --dry-run        Print what would happen and change nothing.
  --stagger SECS   Pause between starts (default 0.5).
  --wait SECS      How long to wait for the restarts to come up (default 60)."""


def main(argv: list[str]) -> int:
    args = list(argv)
    if not args or args[0] in ("-h", "--help"):
        print(_USAGE)
        return 0 if args else 2
    verb, args = args[0], args[1:]
    if any(arg in ("-h", "--help") for arg in args):
        print(_USAGE)
        return 0
    opts = {"dry_run": False, "existing_only": False, "stagger": 0.5, "wait": 60.0}
    while args:
        arg = args.pop(0)
        if arg == "--dry-run":
            opts["dry_run"] = True
        elif arg == "--existing-only" and verb == "--respawn-all":
            opts["existing_only"] = True
        elif arg in ("--stagger", "--wait") and verb == "--respawn-all" and args:
            try:
                value = float(args.pop(0))
            except ValueError:
                value = -1.0
            if value < 0:
                print(_USAGE, file=sys.stderr)
                return 2
            opts[arg[2:]] = value
        else:
            print(_USAGE, file=sys.stderr)
            return 2
    if verb not in ("--despawn-all", "--respawn-all"):
        print(_USAGE, file=sys.stderr)
        return 2

    panes = read_panes()
    if panes is None:
        print("ERROR:tmux server not reachable", file=sys.stderr)
        return 1
    if verb == "--despawn-all":
        lines, status = despawn_all(panes, dry_run=opts["dry_run"])
    else:
        lines, status = respawn_all(panes, **opts)
    for line in lines:
        print(line)
    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
