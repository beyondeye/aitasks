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
by hand inside a shell pane carries a live marker but a different start command;
respawn reports it ``SKIPPED:…|started_by_hand``.

WHICH PANE IS THE AGENT is decided by `agent_pane_rule.agent_verdict` — live
process evidence or a frozen stand-in, never the window name, a pane stamp or
"whatever pane is left" (t2489, t2490). A window whose panes are only a bare
shell, a floating pane or a stale-marked leftover has NO agent: respawn reports
``SKIPPED:<pane>|<where>|no_agent`` and neither restarts nor adds a companion
there. A companion is added beside the verified agent, at the window's right
edge (tmux ``-f``) whenever the window holds any other pane, so it is never
wedged mid-row. Every refusal is reported with its reason (``no_agent``,
``agent_gone``, ``present``, ``crowded``, ``unreadable``, ``spawn_refused``…);
``--dry-run`` applies the same reads and prints the same decisions.

DESPAWNING A HAND-STARTED MINIMONITOR stops its process (SIGTERM) and then
closes the shell pane it ran in, but only when every check passes:

* before the stop, the minimonitor was the shell's ONLY job and held the
  terminal in a process group of its own (``background``, ``ambiguous_job`` —
  a job sharing the shell's group, as with ``set +m`` —, ``other_jobs`` and
  ``unreadable`` keep the shell);
* the stop is confirmed (the process is gone) — otherwise
  ``UNVERIFIED:…|stop_unconfirmed`` and exit 1;
* the SAME shell (same pid) is then idle at its prompt with no job at all;
* another live pane is still in the window (``last_pane`` otherwise) — read
  with the very tmux expansion the close guard compares against;
* the shell's jobs, re-read immediately before the close, are still none;
* ONE guarded ``if-shell -F`` re-checks, at dispatch, the same shell, the same
  server and the exact live-pane set, and only then runs ``kill-pane``
  (``guard_refused`` when it does not fire).

A bound shadow / scratchpad pane is never closed (``helper``): the binding is
read independently of the pane's monitor role, and the close guard also
requires it to be still unset at dispatch. Any failed check keeps the shell and
reports ``shell_kept:<reason>``. Two
residuals are accepted and documented: text typed at the prompt between the
monitor exiting and the close is lost with the pane; and a background job
started in the scheduling-dependent interval between the final process read and
the guarded close is not seen, and ends with the shell. The two operations are
adjacent — nothing runs between them. A minimonitor that IS its pane's process
(no shell around it) is only stopped: ``process_only``.

Idle shells already left in code-agent windows are reported, never closed:
``IDLE_SHELL:<pane>|<where>``.

RESTART IN PLACE. ``respawn-pane -k`` reruns the pane's own start command in the
pane's own directory, so the pane id, size, position, the window's focus and the
agent's ``pane-died`` cleanup hook (which names the companion by pane id) all
survive. The window is re-listed right before each restart: the pane must
still be the same companion (same process, same window, ``target_changed``
otherwise) beside a verified agent. The marker clear and the respawn then run
in ONE guarded ``if-shell`` (same process, same window, unfrozen) that also
stamps a one-off token, read back as the proof the dispatch fired
(``not_restarted`` otherwise). The marker is cleared first: the new process's
single-instance guard would otherwise read the old process's still-live marker
and exit, closing the pane. A restart is reported ``RESTARTED`` only once the pane carries a live
marker that differs from the one it had; otherwise ``UNVERIFIED``.

FILLING IN. Windows without a companion go through
`maybe_spawn_minimonitor(detached=True)`, so every gate it owns still decides —
the project's ``auto_spawn`` and window prefixes, the three-pane limit and the
per-server spawn lock — and no viewer's focus moves. Under that lock the agent
rule is checked once more (``agent_gone``). Every companion the fleet adds is
split full height (``-f``), so it lands at the window's right edge whatever the
window holds by then: no scan can decide that, since a pane can appear after any
read. The project is the one the session is attributed to; a session that
belongs to no project is skipped.

Output is one ``VERB:<pane>|<session>:<window>[|<detail>]`` line per pane or
window acted on, then ``SUMMARY:…``. Exit 1 when tmux cannot be read, a restart
stayed unverified, or a stop could not be confirmed.
"""

from __future__ import annotations

import os
import re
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
import agent_pane_rule as rule  # noqa: E402
import agent_sessions  # noqa: E402
from helper_panes import (  # noqa: E402
    BOUND_HELPER_TARGET_OPTIONS, READBACK_FORMAT, SITREP_ROOT_OPTION, all_of,
    is_bound_helper, readback_state,
)
from tmux_exec import AIT_CONTROL_SESSION  # noqa: E402
from monitor_marker import (  # noqa: E402
    MONITOR_KIND_OPTION, monitor_marker_alive, parse_monitor_marker,
)

_SEP = "\t"
#: `#{pane_current_command}` and `#{pane_start_command}` are LAST: free text;
#: the start command keeps any separator.
_FIELDS = (
    "#{pane_id}", "#{session_name}", "#{window_id}", "#{window_index}",
    "#{window_name}", f"#{{{MONITOR_KIND_OPTION}}}", "#{@aitask_frozen}",
    "#{pane_dead}", f"#{{{SITREP_ROOT_OPTION}}}", "#{pane_pid}",
    "#{pane_floating_flag}",
    *(f"#{{{opt}}}" for opt in BOUND_HELPER_TARGET_OPTIONS),
    "#{pane_current_command}", "#{pane_start_command}",
)
_FORMAT = _SEP.join(_FIELDS)
#: Positional fields before the helper targets.
_HEAD = 11

#: Window-name prefix of a code-agent window (`agent-pick-…`, `agent-raw-…`).
AGENT_WINDOW_PREFIX = "agent-"

COMPANION = "companion"      # started as `ait minimonitor`
BY_HAND = "by_hand"          # live minimonitor marker, some other start command
MONITOR = "monitor"          # a full `ait monitor` (or an unreadable marker)
AGENT = "agent"              # frozen stand-in or any other real pane
HELPER = "helper"            # shadow / scratchpad
IGNORED = "ignored"          # dead, or a stale marker's leftover pane

#: The live panes of the guarded pane's window, in tmux's own loop order. The
#: close reads its expected value with THIS expansion and the guard compares
#: against THIS expansion: `list-panes` orders a mixed tiled/floating window
#: differently (tmux 3.8), so a list rebuilt from it would never match (t2489).
LIVE_LOOP = "#{P:#{?pane_dead,,#{pane_id}/}}"
_LIVE_LIST_RE = re.compile(r"(?:%[0-9]+/)+")
_PANE_ID_RE = re.compile(r"%[0-9]+")
_WINDOW_ID_RE = re.compile(r"@[0-9]+")
#: A start command spliced into a guard condition: none of `#{},`.
_START_COMMAND_RE = re.compile(r"[A-Za-z0-9_./ -]+")
#: The guard half that holds only while no helper binding is set on the pane.
_UNBOUND = [f"#{{==:#{{{opt}}},}}" for opt in BOUND_HELPER_TARGET_OPTIONS]
#: A command name spliced into a guard condition: none of `#{},`.
_COMMAND_RE = re.compile(r"[A-Za-z0-9_.+-]+")

#: How long despawn waits for a stopped minimonitor's shell to come back idle.
_STOP_WAIT = 5.0
_STOP_STEP = 0.1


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
    pane_pid: int | None = None
    current_command: str = ""
    floating: bool = False
    helper: bool = False

    @property
    def where(self) -> str:
        return f"{self.session}:{self.window_name}"

    def facts(self) -> rule.PaneFacts:
        return rule.PaneFacts(self.pane_id, self.pane_pid, self.current_command,
                              self.frozen, self.dead, self.floating)


def classify(marker: str, frozen: str, dead: str, helper_targets: list[str],
             start_command: str) -> str:
    """One pane's role. Pure. Frozen first, as every helper-pane rule requires.

    ``AGENT`` here means only "not a companion, monitor or helper": whether the
    pane really runs an agent is `agent_pane_rule.agent_verdict`'s question.
    """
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
    """Parse a ``list-panes -F _FORMAT`` answer. Malformed lines are dropped."""
    panes: list[Pane] = []
    fixed = len(_FIELDS) - 1
    for line in out.splitlines():
        parts = line.split(_SEP, fixed)
        if len(parts) != len(_FIELDS) or not parts[0].startswith("%"):
            continue
        (pane_id, session, window_id, window_index, window_name, marker,
         frozen, dead, sitrep, pane_pid, floating) = parts[:_HEAD]
        helper_targets = parts[_HEAD:fixed - 1]
        current_command = parts[fixed - 1]
        pid = pane_pid.strip()
        kind = classify(marker, frozen, dead, helper_targets, parts[fixed])
        panes.append(Pane(
            pane_id, session, window_id, window_index, window_name, marker,
            bool(frozen.strip()), dead.strip() == "1", bool(sitrep.strip()),
            kind,
            pane_pid=int(pid) if pid.isdigit() else None,
            current_command=current_command.strip(),
            floating=floating.strip() == "1",
            # The BINDING, independent of the pane's monitor role: a shadow or
            # scratchpad pane running a hand-started minimonitor is still a
            # helper (t2489). Frozen first: a stand-in's stale target is not.
            helper=not frozen.strip() and is_bound_helper(*helper_targets),
        ))
    return panes


def read_panes() -> list[Pane] | None:
    rc, out = alu._TMUX.run(["list-panes", "-a", "-F", _FORMAT])
    return parse_panes(out) if rc == 0 else None


def _read_window(pane_id: str) -> list[Pane] | None:
    """A fresh listing of ``pane_id``'s window; None when it cannot be read."""
    rc, out = alu._TMUX.run(["list-panes", "-t", pane_id, "-F", _FORMAT])
    if rc != 0:
        return None
    members = parse_panes(out)
    return members if any(p.pane_id == pane_id for p in members) else None


def agent_windows(panes: list[Pane]) -> set[str]:
    """Window ids of the code-agent windows: a frozen stand-in, or the prefix."""
    return {p.window_id for p in panes
            if p.frozen or p.window_name.startswith(AGENT_WINDOW_PREFIX)}


def _by_window(panes: list[Pane], wanted: set[str]) -> dict[str, list[Pane]]:
    by_window: dict[str, list[Pane]] = {}
    for pane in panes:
        if pane.window_id in wanted:
            by_window.setdefault(pane.window_id, []).append(pane)
    return by_window


def _candidates(members: list[Pane]) -> list[Pane]:
    """Live occupants that could be the agent: not a companion, monitor or
    helper. A live pane with a STALE marker (kind ``IGNORED``) is one — its
    marker is never agent evidence, and it still occupies the row."""
    return [p for p in members
            if not p.dead and not p.helper and p.kind in (AGENT, IGNORED)]


def _window_agents(members: list[Pane]) -> list[Pane]:
    """The window's panes the agent rule accepts, frozen stand-ins first."""
    agents = [p for p in _candidates(members)
              if rule.agent_verdict(p.facts()) == rule.AGENT]
    return sorted(agents, key=lambda p: not p.frozen)


def idle_shells(panes: list[Pane]) -> list[Pane]:
    """Idle shells (no job at all) occupying code-agent windows: reported only."""
    wanted = agent_windows(panes)
    return [p for p in panes
            if p.window_id in wanted and p in _candidates([p])
            and rule.is_idle_shell(p.facts())]


@dataclass(frozen=True)
class FillIn:
    """One code-agent window with no companion, monitor or hand-started one."""
    rep: Pane                    # the agent, or the pane a refusal is reported on
    agent: Pane | None           # None: the window has no verified agent


def windows_missing_companion(panes: list[Pane]) -> list[FillIn]:
    """Every code-agent window that holds no companion / minimonitor / monitor.

    The agent is the frozen stand-in when there is one, else the first pane the
    agent rule accepts; ``None`` when no pane qualifies (``no_agent``).
    """
    missing: list[FillIn] = []
    for members in _by_window(panes, agent_windows(panes)).values():
        if any(p.kind in (COMPANION, BY_HAND, MONITOR) for p in members):
            continue
        agents = _window_agents(members)
        candidates = _candidates(members)
        if not agents:
            missing.append(FillIn((candidates or members)[0], None))
            continue
        missing.append(FillIn(agents[0], agents[0]))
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


def _marker_pid(marker: str) -> int | None:
    parsed = parse_monitor_marker(marker)
    return parsed[1] if parsed else None


def _terminate(pid: int) -> bool:
    """SIGTERM a minimonitor process. False when the signal could not be sent."""
    try:
        os.kill(pid, signal.SIGTERM)
    except OSError:
        return False
    return True


def _pid_exists(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        return True
    return True


def _shell_jobs(pid: int):
    """Module-level so tests substitute it."""
    return agent_sessions.shell_jobs(pid)


# Test seams: called right before the guarded close's final process read, and
# right before each window's restart / spawn. No-ops in production.
def _before_close_dispatch(pane_id: str) -> None:
    return None


def _before_window_action(window_id: str) -> None:
    return None


def precheck_by_hand(pane: Pane) -> str:
    """``close`` when the hand-started minimonitor may take its shell with it.

    Otherwise the reason the shell is kept: ``helper`` (the pane is a bound
    shadow / scratchpad: never closed here), ``unreadable``, ``other_jobs`` (the
    shell has another job, or the monitor is not its direct child),
    ``ambiguous_job`` (the monitor shares the shell's process group, as with
    job control off: foreground and background look alike) or ``background``.
    """
    if pane.helper:
        return "helper"
    pid = _marker_pid(pane.marker)
    if pid is None or not pane.pane_pid:
        return "unreadable"
    jobs = _shell_jobs(pane.pane_pid)
    if jobs is None:
        return "unreadable"
    child_pids = [c[0] for c in jobs.children]
    if child_pids != [pid]:
        return "other_jobs"
    if pid in jobs.shared_group_children():
        return "ambiguous_job"
    if pid in jobs.foreground_children():
        return "close"
    return "background"


def _live_list(pane_id: str) -> tuple[str, str] | str:
    """``(live_list, server_pid)`` read with :data:`LIVE_LOOP`, or a reason."""
    rc, out = alu._TMUX.run(["display-message", "-p", "-t", pane_id,
                             f"#{{pane_id}}\t{LIVE_LOOP}\t#{{pid}}"])
    if rc != 0:
        return "unreadable"
    fields = (out.splitlines() or [""])[0].split("\t")
    if len(fields) != 3 or fields[0].strip() != pane_id:
        return "unreadable"
    live, server = fields[1].strip(), fields[2].strip()
    if not _LIVE_LIST_RE.fullmatch(live) or not server.isdigit():
        return "unreadable"
    members = live.rstrip("/").split("/")
    if pane_id not in members:
        return "unreadable"
    if len(members) < 2:
        return "last_pane"
    return live, server


def _close_guarded(pane: Pane, facts: rule.PaneFacts) -> str:
    """The close of one idle shell. ``pane_closed`` or the reason it was kept."""
    got = _live_list(pane.pane_id)
    if isinstance(got, str):
        return got
    live, server = got
    command = facts.current_command
    if not (_COMMAND_RE.fullmatch(command) and facts.pane_pid
            and _PANE_ID_RE.fullmatch(pane.pane_id)):
        return "unreadable"
    _before_close_dispatch(pane.pane_id)
    # The final process read. NOTHING may run between it and the dispatch.
    jobs = _shell_jobs(facts.pane_pid)
    if jobs is None or jobs.children or not jobs.foreground_is_shell():
        return "not_idle"
    cond = all_of([
        "#{==:#{@aitask_frozen},}",
        *_UNBOUND,
        "#{==:#{pane_dead},0}",
        f"#{{==:#{{pane_pid}},{facts.pane_pid}}}",
        f"#{{==:#{{pane_current_command}},{command}}}",
        f"#{{==:#{{pid}},{server}}}",
        f"#{{==:{LIVE_LOOP},{live}}}",
    ])
    alu._TMUX.run(["if-shell", "-F", "-t", pane.pane_id, cond,
                   f"kill-pane -t {pane.pane_id}"])
    rc, back = alu._TMUX.run(["display-message", "-p", "-t", pane.pane_id,
                              READBACK_FORMAT])
    if readback_state(rc, back, pane.pane_id, server) == "gone":
        return "pane_closed"
    return "guard_refused"


def _project_closes(panes: list[Pane], verdicts: dict[str, str]) -> dict[str, str]:
    """Dry-run: the close each pre-checked pane would get, given the run's own
    removals — every companion, and panes projected to close earlier in
    listing order. A pane left alone in its window is ``last_pane``."""
    removed = {p.pane_id for p in panes if p.kind == COMPANION}
    out: dict[str, str] = {}
    for pane in panes:
        if verdicts.get(pane.pane_id) != "close":
            continue
        others = [p for p in panes
                  if p.window_id == pane.window_id and p.pane_id != pane.pane_id
                  and not p.dead and p.pane_id not in removed]
        if others:
            out[pane.pane_id] = "close_pane"
            removed.add(pane.pane_id)
        else:
            out[pane.pane_id] = "shell_kept:last_pane"
    return out


def despawn_all(panes: list[Pane], *, dry_run: bool) -> tuple[list[str], int]:
    lines: list[str] = []
    despawned = skipped = unverified = closed = kept = 0
    idle = idle_shells(panes)
    by_hand = [p for p in panes if p.kind == BY_HAND]
    verdicts = {p.pane_id: precheck_by_hand(p) for p in by_hand}
    if dry_run:
        projected = _project_closes(panes, verdicts)
        for pane in panes:
            if pane.kind == COMPANION:
                lines.append(f"WOULD_DESPAWN:{pane.pane_id}|{pane.where}")
            elif pane.kind == BY_HAND:
                pid = _marker_pid(pane.marker)
                if pid is not None and pid == pane.pane_pid:
                    detail = "process_only"
                else:
                    detail = projected.get(pane.pane_id) or (
                        f"shell_kept:{verdicts[pane.pane_id]}")
                    closed += detail == "close_pane"
                    kept += detail.startswith("shell_kept:")
                lines.append(f"WOULD_DESPAWN:{pane.pane_id}|{pane.where}|{detail}")
            else:
                continue
            despawned += 1
        lines += [f"IDLE_SHELL:{p.pane_id}|{p.where}" for p in idle]
        lines.append(f"SUMMARY:would_despawn={despawned} would_close={closed} "
                     f"shells_kept={kept} idle_shells={len(idle)}")
        lines.append("NOTE:close_pane is decided again after the stop and at "
                     "the close itself")
        return lines, 0

    for pane in panes:
        if pane.kind != COMPANION:
            continue
        if alu._TMUX.run(["kill-pane", "-t", pane.pane_id])[0] == 0:
            lines.append(f"DESPAWNED:{pane.pane_id}|{pane.where}")
            despawned += 1
        else:
            lines.append(f"SKIPPED:{pane.pane_id}|{pane.where}|kill_failed")
            skipped += 1

    pending: dict[str, tuple[Pane, int]] = {}
    for pane in by_hand:
        pid = _marker_pid(pane.marker)
        if pid is None or not _terminate(pid):
            lines.append(f"SKIPPED:{pane.pane_id}|{pane.where}|kill_failed")
            skipped += 1
            continue
        pending[pane.pane_id] = (pane, pid)

    stopped: set[str] = set()
    results: dict[str, str] = {}
    deadline = time.monotonic() + _STOP_WAIT
    while True:
        for pane_id, (pane, pid) in pending.items():
            if pane_id in results:
                continue
            if pane_id not in stopped:
                if _pid_exists(pid):
                    continue
                stopped.add(pane_id)
            if pid == pane.pane_pid:
                results[pane_id] = "process_only"   # no shell: the pane was it
                continue
            if verdicts[pane_id] != "close":
                results[pane_id] = f"shell_kept:{verdicts[pane_id]}"
                continue
            facts = rule.read_pane_facts(alu._TMUX.run, pane_id)
            if facts is None:
                continue                            # retried until the deadline
            if facts.pane_pid != pane.pane_pid or facts.dead or facts.frozen:
                results[pane_id] = "shell_kept:not_idle"
                continue
            if not rule.is_idle_shell(facts):
                continue
            outcome = _close_guarded(pane, facts)
            results[pane_id] = (outcome if outcome == "pane_closed"
                                else f"shell_kept:{outcome}")
        if len(results) == len(pending) or time.monotonic() >= deadline:
            break
        time.sleep(_STOP_STEP)

    for pane_id, (pane, _pid) in pending.items():
        if pane_id not in stopped:
            lines.append(f"UNVERIFIED:{pane_id}|{pane.where}|stop_unconfirmed")
            unverified += 1
            continue
        detail = results.get(pane_id, "shell_kept:not_idle")
        closed += detail == "pane_closed"
        kept += detail.startswith("shell_kept:")
        lines.append(f"DESPAWNED:{pane_id}|{pane.where}|{detail}")
        despawned += 1
    lines += [f"IDLE_SHELL:{p.pane_id}|{p.where}" for p in idle]
    lines.append(f"SUMMARY:despawned={despawned} unverified={unverified} "
                 f"skipped={skipped} panes_closed={closed} shells_kept={kept} "
                 f"idle_shells={len(idle)}")
    return lines, 1 if unverified else 0


def _same_companion(pane: Pane, members: list[Pane]) -> bool:
    """Is the fresh listing's ``pane`` still the companion that was selected:
    a companion, in the same window, running the same process?"""
    cur = next((p for p in members if p.pane_id == pane.pane_id), None)
    if cur is None or cur.kind != COMPANION or cur.window_id != pane.window_id:
        return False
    if pane.dead:
        # A companion kept by `remain-on-exit`: tmux reports no pid for it.
        # Its identity is the dead state and the companion start command
        # (kind COMPANION); anything respawned into it is alive.
        return cur.dead
    return (not cur.dead and cur.pane_pid is not None
            and cur.pane_pid == pane.pane_pid)


#: Pane option a guarded restart sets with a one-off token, as positive
#: evidence that ITS dispatch fired: a pid change alone cannot tell a restart
#: from a replacement made by someone else.
RESTART_TOKEN_OPTION = "@aitask_fleet_restart"


def _restart_guarded(pane: Pane) -> str:
    """Clear the marker and ``respawn-pane -k`` in ONE guarded dispatch.

    Still the same process (``pane_pid``) in the same window, unfrozen: a
    pane replaced after the fresh read — another process respawned into it,
    or moved — refuses, and nothing is cleared or killed. The command list
    first stamps a one-off token, then clears the marker (the new process's
    single-instance guard must not read the old process's live marker), then
    respawns. ``restarted`` only when the token reads back; ``not_restarted``
    when it does not (the guard refused); ``respawn_failed`` when the pane no
    longer answers, or answers with the token but the same process.
    """
    pid = str(pane.pane_pid or "")
    if not (_PANE_ID_RE.fullmatch(pane.pane_id)
            and _WINDOW_ID_RE.fullmatch(pane.window_id)
            and (pane.dead or pid.isdigit())):
        return "unreadable"
    token = f"{os.getpid()}-{time.time_ns()}"
    if pane.dead:
        # Still dead (nothing respawned into it), still running nothing but
        # the companion command, in the same window.
        command = alu._COMPANION_START_COMMAND
        if not _START_COMMAND_RE.fullmatch(command):
            return "unreadable"
        identity = ["#{==:#{pane_dead},1}",
                    f"#{{==:#{{pane_start_command}},{command}}}"]
    else:
        identity = ["#{==:#{pane_dead},0}", f"#{{==:#{{pane_pid}},{pid}}}"]
    cond = all_of([
        "#{==:#{@aitask_frozen},}",
        *identity,
        f"#{{==:#{{window_id}},{pane.window_id}}}",
    ])
    alu._TMUX.run(["if-shell", "-F", "-t", pane.pane_id, cond,
                   f"set-option -p -t {pane.pane_id} {RESTART_TOKEN_OPTION} {token} ; "
                   f"set-option -pu -t {pane.pane_id} {MONITOR_KIND_OPTION} ; "
                   f"respawn-pane -k -t {pane.pane_id}"])
    rc, out = alu._TMUX.run(["display-message", "-p", "-t", pane.pane_id,
                             f"#{{pane_id}}\t#{{{RESTART_TOKEN_OPTION}}}\t#{{pane_pid}}"])
    fields = (out.splitlines() or [""])[0].split("\t")
    if rc != 0 or len(fields) != 3 or fields[0].strip() != pane.pane_id:
        return "respawn_failed"
    if fields[1].strip() != token:
        return "not_restarted"
    alu._TMUX.run(["set-option", "-pu", "-t", pane.pane_id, RESTART_TOKEN_OPTION])
    new_pid = fields[2].strip()
    return ("restarted" if new_pid.isdigit() and new_pid != pid
            else "respawn_failed")


def _agent_check(pane_id: str) -> bool:
    """The agent rule on a FRESH read of ``pane_id`` (run under the spawn lock)."""
    facts = rule.read_pane_facts(alu._TMUX.run, pane_id)
    return facts is not None and rule.agent_verdict(facts) == rule.AGENT


def _occupancy_refusal(pane_id: str) -> str:
    """The split's own presence / overcrowding verdict, read ahead; "" = clear."""
    occupancy = alu.companion_window_occupancy(pane_id)
    if occupancy is None:
        return "unreadable"
    present, real_panes = occupancy
    if present:
        return "present"
    if real_panes >= alu.COMPANION_PANE_LIMIT:
        return "crowded"
    return ""


def respawn_all(panes: list[Pane], *, dry_run: bool, existing_only: bool,
                stagger: float, wait: float) -> tuple[list[str], int]:
    lines: list[str] = []
    skipped = 0
    pending: dict[str, str] = {}
    located: dict[str, Pane] = {}
    wanted = agent_windows(panes)
    windows = _by_window(panes, wanted)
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
            members: list[Pane] | None = windows[pane.window_id]
        else:
            _before_window_action(pane.window_id)
            members = _read_window(pane.pane_id)
        if members is None:
            lines.append(f"SKIPPED:{pane.pane_id}|{pane.where}|unreadable")
            skipped += 1
            continue
        if not dry_run and not _same_companion(pane, members):
            lines.append(f"SKIPPED:{pane.pane_id}|{pane.where}|target_changed")
            skipped += 1
            continue
        if not _window_agents(members):
            lines.append(f"SKIPPED:{pane.pane_id}|{pane.where}|no_agent")
            skipped += 1
            continue
        if dry_run:
            lines.append(f"WOULD_RESTART:{pane.pane_id}|{pane.where}")
            pending[pane.pane_id] = pane.marker
            continue
        restarted = _restart_guarded(pane)
        if restarted != "restarted":
            lines.append(f"SKIPPED:{pane.pane_id}|{pane.where}|{restarted}")
            skipped += 1
            continue
        pending[pane.pane_id] = pane.marker
        located[pane.pane_id] = pane
        time.sleep(stagger)

    spawned = 0
    if not existing_only:
        roots = {s.session: s.project_root
                 for s in alu.discover_aitasks_sessions()}
        for fill in windows_missing_companion(panes):
            rep = fill.rep
            if rep.session == AIT_CONTROL_SESSION:
                continue                # the framework's own control session
            if fill.agent is None:
                lines.append(f"SKIPPED:{rep.pane_id}|{rep.where}|no_agent")
                skipped += 1
                continue
            root = roots.get(rep.session)
            if root is None:
                lines.append(f"SKIPPED:{rep.pane_id}|{rep.where}|no_project")
                skipped += 1
                continue
            refusal = _occupancy_refusal(rep.pane_id)
            if refusal:
                lines.append(f"SKIPPED:{rep.pane_id}|{rep.where}|{refusal}")
                skipped += 1
                continue
            if dry_run:
                lines.append(f"WOULD_SPAWN:{rep.pane_id}|{rep.where}")
                spawned += 1
                continue
            _before_window_action(rep.window_id)
            outcome: dict = {}
            # ALWAYS full height (`-f`): the right edge whatever the window
            # holds when tmux splits. No scan can decide it, since a pane can
            # appear after any read (a manual split takes no spawn lock), and
            # in a single tiled pane `-f` splits exactly like the plain `-h`.
            companion = alu.maybe_spawn_minimonitor(
                rep.session, rep.window_name,
                window_index=rep.window_index, project_root=Path(root),
                agent_pane=rep.pane_id, full_height=True,
                detached=True, agent_check=_agent_check, outcome=outcome)
            if companion:
                lines.append(f"SPAWNED:{companion}|{rep.where}")
                spawned += 1
                time.sleep(stagger)
            else:
                reason = outcome.get("reason") or "spawn_refused"
                lines.append(f"SKIPPED:{rep.pane_id}|{rep.where}|{reason}")
                skipped += 1

    idle = idle_shells(panes)
    lines += [f"IDLE_SHELL:{p.pane_id}|{p.where}" for p in idle]
    if dry_run:
        lines.append(f"SUMMARY:would_restart={len(pending)} "
                     f"would_spawn={spawned} skipped={skipped} "
                     f"idle_shells={len(idle)}")
        lines.append("NOTE:would_spawn is an upper bound - each project's "
                     "auto_spawn, window prefixes and pane limit still decide")
        return lines, 0

    done = _await_restarts(pending, wait) if pending else set()
    for pane_id, pane in located.items():
        verb = "RESTARTED" if pane_id in done else "UNVERIFIED"
        lines.append(f"{verb}:{pane_id}|{pane.where}")
    unverified = len(pending) - len(done)
    lines.append(f"SUMMARY:restarted={len(done)} unverified={unverified} "
                 f"spawned={spawned} skipped={skipped} idle_shells={len(idle)}")
    return lines, 1 if unverified else 0


_USAGE = """\
Usage: ait minimonitor --despawn-all [--dry-run]
       ait minimonitor --respawn-all [--existing-only] [--dry-run]
                                     [--stagger SECS] [--wait SECS]

Acts on every session of this tmux server.
  --despawn-all    Stop every minimonitor, wherever it runs. A minimonitor
                   started by hand in a shell also closes that shell's pane
                   when it was the shell's only foreground job, the shell is
                   idle again and another live pane remains in the window;
                   otherwise the shell is kept and the reason reported.
  --respawn-all    In code-agent windows (live or frozen) only: restart every
                   minimonitor in its own pane, then add one to every agent
                   window that has none. A window counts only when a live
                   code agent or a frozen stand-in is verified in it
                   (otherwise: SKIPPED ... no_agent).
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
