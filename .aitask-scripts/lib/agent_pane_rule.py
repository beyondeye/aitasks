#!/usr/bin/env python3
"""Is this tmux pane a code agent? The one rule (t2489, t2490; reuse: t2487).

Consumers decide WHO IS THE AGENT of an agent window — `lib/minimonitor_fleet.py`
(which windows get a companion restarted or added, and beside which pane), and
the monitor listing (t2487). This module does NOT govern retention: a user's
shell beside a live agent is still a window occupant for `pane_is_helper` /
`classify_window_panes` and the cleanup rules pinned by
`tests/test_cleanup_rule_parity.sh`. Being "not the agent" never makes a pane a
helper.

THE EVIDENCE IS THE PROCESS, plus `@aitask_frozen`:

1. dead → not an agent;
2. frozen stand-in (`@aitask_frozen`) → the agent (frozen first, as every
   helper rule requires);
3. a floating pane (`#{pane_floating_flag}` exactly ``1``, tmux >= 3.8; older
   tmux expands it empty) → never the agent: a stray `prefix *` makes one, and
   splitting a companion from it squeezes both (t2490);
4. `#{pane_current_command}` — tmux's name for the terminal's FOREGROUND process
   group — names an agent → the agent;
5. the pane process is not a shell → the agent iff `agent_key_from_pane` names
   one (its own comm, then one wrapper level);
6. the pane process is a shell → only a child with its OWN process group that
   holds the terminal is a proven foreground job (`ShellJobs`). Exactly one
   such child resolving to one agent → the agent. A shell holding its terminal
   with no child in its group → not an agent (an idle shell, or one with only
   background/suspended jobs). Anything else — including a child sharing the
   shell's group, which with job control off is foreground and background
   alike — is ``unknown``.

PANE STAMPS ARE NEVER EVIDENCE. `@aitask_record` / `@aitask_agent_session`
survive `respawn-pane` (pane options do), so a stamped pane respawned into a
shell keeps them, and the session store's `pane_pid` is not kept current for a
live agent, so nothing binds a stamp to the process now running.

``unknown`` is not ``not_agent``: callers that act (spawn, restart) require
``agent`` and report the rest; none may conclude "no agent ran here" from it.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Callable

import agent_keys
import agent_sessions

AGENT = "agent"
NOT_AGENT = "not_agent"
UNKNOWN = "unknown"

#: One `display-message -p -t <pane>` read of everything the rule needs.
#: `#{pane_current_command}` is LAST: it is free text.
PANE_FACTS_FORMAT = ("#{pane_id}\t#{pane_pid}\t#{@aitask_frozen}\t#{pane_dead}"
                     "\t#{pane_floating_flag}\t#{pane_current_command}")


@dataclass(frozen=True)
class PaneFacts:
    pane_id: str
    pane_pid: int | None
    current_command: str
    frozen: bool
    dead: bool
    floating: bool


def parse_pane_facts(out: str) -> PaneFacts | None:
    """Parse one :data:`PANE_FACTS_FORMAT` line; None when malformed."""
    line = (out.splitlines() or [""])[0]
    parts = line.split("\t", 5)
    if len(parts) != 6 or not parts[0].startswith("%"):
        return None
    pane_id, pid, frozen, dead, floating, command = parts
    pid = pid.strip()
    return PaneFacts(pane_id, int(pid) if pid.isdigit() else None,
                     command.strip(), bool(frozen.strip()),
                     dead.strip() == "1", floating.strip() == "1")


def read_pane_facts(run: Callable[[list[str]], tuple[int, str]],
                    pane_id: str) -> PaneFacts | None:
    """Fresh facts for ``pane_id`` through the caller's tmux gateway ``run``.

    None when the read fails or answers for another pane (a ``-t`` that no
    longer resolves to this id is not this pane).
    """
    rc, out = run(["display-message", "-p", "-t", pane_id, PANE_FACTS_FORMAT])
    if rc != 0:
        return None
    facts = parse_pane_facts(out)
    return facts if facts is not None and facts.pane_id == pane_id else None


# Module-level probes: tests substitute them.
def _shell_process(pid: int) -> bool | None:
    return agent_sessions.shell_process(pid)


def _shell_jobs(pid: int):
    return agent_sessions.shell_jobs(pid)


def _agent_key_from_pane(command: str, pid: int | None, pane_id: str) -> str:
    return agent_keys.agent_key_from_pane(command, pid, pane_id)


def _shell_name(command: str) -> str:
    return os.path.basename((command or "").strip()).lstrip("-")


def is_shell_command(command: str) -> bool:
    """Does tmux's foreground command name a shell (``bash``, ``-bash``, …)?"""
    return _shell_name(command) in agent_sessions._PANE_SHELLS


def agent_verdict(facts: PaneFacts) -> str:
    """``agent`` / ``not_agent`` / ``unknown`` for one pane (see module doc)."""
    if facts.dead:
        return NOT_AGENT
    if facts.frozen:
        return AGENT
    if facts.floating:
        return NOT_AGENT
    if agent_keys.agent_key_from_command(facts.current_command):
        return AGENT
    if not facts.pane_pid:
        return UNKNOWN
    shell = _shell_process(facts.pane_pid)
    if shell is None:
        return UNKNOWN
    if not shell:
        key = _agent_key_from_pane(facts.current_command, facts.pane_pid,
                                   facts.pane_id)
        return AGENT if key else UNKNOWN
    jobs = _shell_jobs(facts.pane_pid)
    if jobs is None:
        return UNKNOWN
    keys = {_agent_key_from_pane("", child, "")
            for child in jobs.foreground_children()}
    keys.discard("")
    if len(keys) == 1:
        return AGENT
    if (jobs.foreground_is_shell() and not jobs.shared_group_children()
            and not jobs.foreground_children()):
        return NOT_AGENT
    return UNKNOWN


def is_idle_shell(facts: PaneFacts) -> bool:
    """A live, unfrozen shell at its prompt with NO children at all.

    Positive evidence only: an unreadable process, any child (background,
    suspended or shared-group), or a terminal held by something else is False.
    """
    if facts.dead or facts.frozen or not facts.pane_pid:
        return False
    if not is_shell_command(facts.current_command):
        return False
    jobs = _shell_jobs(facts.pane_pid)
    return (jobs is not None and not jobs.children
            and jobs.foreground_is_shell())
