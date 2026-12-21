#!/usr/bin/env python3
"""Store-wrapper and tmux plumbing shared by the frozen-agent engines (t1738).

Imported by `lib/agent_freeze.py` (the freeze transaction + the §C reconcile
repair table) and by `lib/agent_restore.py` (the restore coordinator, t1705_5).
It exists so the two engines *share* the store's wire protocol rather than
forking it: the verb names, the argument shapes, the `NONCE_MISMATCH` /
`TRANSITION_REFUSED` / `LEASE_HELD` exit codes and the failure-injection seam
names are defined once, here.

**The dependency arrow runs ONE way.** This module must never import
`agent_freeze` or `agent_restore` — and it deliberately does not import
`agent_sessions` either. `agent_freeze.py`'s reconcile has to keep settling
abandoned restores with **no coordinator present**, so nothing it depends on may
reach back toward the coordinator.

Two hard boundaries, both load-bearing, are owned here:

1. **Every tmux call goes through `TmuxClient`** (`lib/tmux_exec.py`), the
   sanctioned gateway. `tests/test_no_raw_tmux.sh` enforces it.
2. **Every store WRITE goes through the shell wrapper**
   (`aitask_agent_sessions.sh`), never by importing `agent_sessions`' mutators.
   The wrapper is the store's sole writer because it holds the mutex around the
   read-modify-write; importing the transition functions would write unlocked
   and lose updates. Reads (`show` / `list`) go through the same wrapper for one
   parsing path, even though they take no lock.

THE SEAM RULE — state and behaviour through the module; pure names by import.
:data:`_TMUX` and :func:`store` are **swapped in place** by the unit tests
(`tests/test_agent_frozen_ops.py`, `tests/test_agent_freeze.py`) so the engines
can run with no tmux and no store file. Both are looked up as *this* module's
globals at call time, so one swap redirects every consumer — including
:func:`store_show` and :func:`store_records`, which call `store(...)`, and every
helper that calls :func:`run`.

Consequently an engine must call these functions **through the module**::

    import agent_frozen_ops as frozen_ops
    rc, out = frozen_ops.store("show", record_id)     # correct

and must NEVER import-alias the swapped names::

    from agent_frozen_ops import store as _store      # WRONG: binds the
                                                      # original object and
                                                      # silently misses the swap

`tests/test_agent_frozen_ops.py` enforces that rule directly: it fails if any
engine module holds a global bound to the original `store` / `_TMUX` object.
Constants (:data:`SESSIONS_SH`, the `EXIT_*` codes, :data:`PANE_FACT_FORMAT`,
:data:`PANE_FACT_KEYS`, :data:`WINDOW_FACT_FORMAT`, :data:`WINDOW_FACT_KEYS`) and
the :class:`StageFailure` class are never swapped and may be imported by name.

Test seams, honoured **only** under ``AITASKS_TEST_MODE=1``:

* :func:`make_fail_at` builds a per-engine ``fail_at`` bound to one environment
  variable — ``AITASKS_FREEZE_FAIL_AT`` for the freeze engine,
  ``AITASKS_RESTORE_FAIL_AT`` for the restore coordinator — so each engine's
  injected failures cannot fire in the other;
* :func:`pause_at` reads the shared ``AITASKS_FROZEN_PAUSE_AT``, which names a
  stage in whichever engine is running.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import signal
import subprocess
import sys
from pathlib import Path

_LIB_DIR = Path(__file__).resolve().parent
_SCRIPTS_DIR = _LIB_DIR.parent
for _p in (str(_SCRIPTS_DIR), str(_LIB_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from session_pane_options import (  # noqa: E402
    AGENT_SESSION_OPTION,
    FROZEN_OPTION,
    RECORD_OPTION,
    RESPAWN_TOKEN_OPTION,
    STANDIN_READY_OPTION,
)
from monitor.monitor_core import (  # noqa: E402
    FROZEN_AWARE_PANE_FORMAT,
    classify_window_panes,
    count_other_real_agents,
)
from tmux_exec import (  # noqa: E402
    TmuxClient,
    session_bounce_hook,
    session_scope_target,
    session_target,
)
import helper_panes  # noqa: E402
from config_utils import load_yaml_config  # noqa: E402

#: The gateway client. SWAPPED BY TESTS — read it through :func:`run` (or as a
#: module global from inside this file), never by import-aliasing it elsewhere.
_TMUX = TmuxClient()

#: The store's sole writer. Invoked as a subprocess, never imported (see the
#: module docstring).
SESSIONS_SH = _SCRIPTS_DIR / "aitask_agent_sessions.sh"

#: Wrapper exit codes the engines branch on. The full table is in
#: `aitask_agent_sessions.sh`'s header.
EXIT_LOCK_BUSY = 3
EXIT_TRANSITION_REFUSED = 5
EXIT_NONCE_MISMATCH = 6
EXIT_SESSION_MISMATCH = 7
EXIT_LEASE_HELD = 8
EXIT_HARVEST_REQUIRED = 9   # drop of unharvested capture text (t2175_2)


class StageFailure(Exception):
    """Injected failure at a named stage (test seam only)."""

    def __init__(self, stage: str) -> None:
        super().__init__(f"injected failure at {stage}")
        self.stage = stage


# --- the restore acknowledgement grace --------------------------------------

#: Seconds a `restoring` record is given to be VERIFIED before it may be
#: liveness-confirmed instead (§C/§D). Two kinds of evidence verify it: the
#: replacement agent's SessionStart hook ack, or, for a codex resume, the session
#: of the rollout the resumed process holds open (t2040). Both verify the resumed
#: session id, which is what permits deleting the only copy of the capture, so
#: confirming early would trade the strong signal for the weak one. A codex
#: resume fires its hook only at the user's first turn, so for codex the rollout
#: is the evidence that normally arrives inside this window.
RESTORE_ACK_GRACE = 20.0


def restore_ack_grace(root: "str | os.PathLike | None" = None) -> float:
    """`frozen.restore_ack_grace`, with a TEST-ONLY env seam (t1705_5).

    Precedence: ``AITASKS_RESTORE_ACK_GRACE`` (only under
    ``AITASKS_TEST_MODE=1``) > ``frozen.restore_ack_grace`` in the project's
    ``aitasks/metadata/project_config.yaml`` > :data:`RESTORE_ACK_GRACE`.
    Non-positive and unparseable values at either layer fall back to the default.

    **It lives here, in the SHARED module, on purpose.** Both the restore
    coordinator (`agent_restore`) and reconcile (`agent_freeze`) read it, and
    they must not be able to disagree: if reconcile used a longer grace than the
    coordinator, it could liveness-confirm a record the coordinator is still
    polling for, moving it to `live` behind the coordinator's back so its next
    verb fails `NONCE_MISMATCH` and the user's restore is silently lost. Hosting
    it in `agent_freeze` instead would force the coordinator to import the repair
    module for one function — the exact one-way-arrow violation this module
    exists to prevent (t1738; parent-plan amendment B6).

    The env seam is gated on test mode for the same reason
    ``agent_sessions._stale_op_grace`` is: a stray variable in a developer's
    shell must never reconfigure a real coordinator's ack window. It shortens
    only the *waiting* half — it is not a way to skip the hook ack, which is
    still strictly preferred whenever it arrives first.
    """
    if test_mode():
        raw = os.environ.get("AITASKS_RESTORE_ACK_GRACE", "")
        try:
            value = float(raw)
        except (TypeError, ValueError):
            value = 0.0
        if value > 0:
            return value

    base = Path(root) if root else Path.cwd()
    cfg_path = base / "aitasks" / "metadata" / "project_config.yaml"
    try:
        cfg = load_yaml_config(cfg_path, {})
    except Exception:
        # Broad on purpose, mirroring `agent_freeze.capture_max_lines`: this runs
        # mid-restore, and a malformed or unreadable project config must degrade
        # to the default rather than abort a transaction that has already
        # respawned the user's agent pane.
        return RESTORE_ACK_GRACE
    section = cfg.get("frozen") if isinstance(cfg, dict) else None
    if not isinstance(section, dict):
        return RESTORE_ACK_GRACE
    try:
        configured = float(section.get("restore_ack_grace", RESTORE_ACK_GRACE))
    except (TypeError, ValueError):
        return RESTORE_ACK_GRACE
    return configured if configured > 0 else RESTORE_ACK_GRACE


#: Slack added on top of dispatch + ack grace before a watcher gives up on a
#: restore. It absorbs the store write and the watcher's own poll cadence, not
#: the coordinator's waiting — that part is :func:`restore_ack_grace`.
RESTORE_SETTLE_SLACK = 10.0

#: Re-pick with context (t2392): how long a `--with-context` restore may spend,
#: inside its lease, re-reading the record and building + publishing the digest
#: (`agent_restore._prepare_context` → `repick_context.prepare_context`). ONE
#: budget, the single constant every party reads: the coordinator enforces it as
#: one deadline, and a viewer adds it to a with-context dispatch's settle timeout
#: only — `R`, `P` and the dispatch grace are untouched. Like `BOOTSTRAP_TIMEOUT`
#: it runs inside the lease, far below the stale-op grace, with the owner alive.
CONTEXT_BUILD_DEADLINE = 4.0
CONTEXT_BUILD_REAP = 1.0
CONTEXT_BUILD_BUDGET = CONTEXT_BUILD_DEADLINE + CONTEXT_BUILD_REAP


def restore_settle_timeout(root: "str | os.PathLike | None" = None, *,
                           dispatch_grace: float) -> float:
    """How long a UI may watch a dispatched restore before reporting a stall.

    A watcher's deadline must be derived from the coordinator's OWN waiting,
    never fixed: `agent_restore` gives a `restoring` record up to
    :func:`restore_ack_grace` seconds to be acknowledged by its replacement
    agent's SessionStart hook before it may be liveness-confirmed instead. A
    watcher whose deadline is shorter than that grace warns and stops its timer
    while the restore is still legitimately in flight, so a project that raised
    the grace gets a spurious "still restoring" on every successful restore and
    never sees the success.

    At the default grace this returns exactly the 40.0s the first watcher
    hardcoded (10 dispatch + 20 ack + 10 slack) — the value was right for the
    default and wrong as a constant.
    """
    return dispatch_grace + restore_ack_grace(root) + RESTORE_SETTLE_SLACK


# --- seams ------------------------------------------------------------------


def test_mode() -> bool:
    return os.environ.get("AITASKS_TEST_MODE") == "1"


def make_fail_at(env_var: str):
    """Build a ``fail_at(stage)`` seam bound to ``env_var``.

    Each engine gets its own variable (`AITASKS_FREEZE_FAIL_AT`,
    `AITASKS_RESTORE_FAIL_AT`) so a test injecting a failure into one engine
    cannot trip the other — the two run in the same process during a live
    freeze-then-restore sequence.
    """

    def fail_at(stage: str) -> None:
        """Raise when the fail seam names this stage. No-op outside test mode."""
        if test_mode() and os.environ.get(env_var) == stage:
            raise StageFailure(stage)

    fail_at.env_var = env_var       # introspectable; nothing branches on it
    return fail_at


def pause_at(stage: str) -> None:
    """SIGSTOP self when the pause seam names this stage.

    Stopping THIS process (rather than sleeping) is what makes the paused-owner
    lease case honest: `_pid_alive` is fail-closed and a stopped process is
    alive, so a concurrent `reconcile` must refuse takeover no matter how much
    grace has elapsed. A sleep would prove the same thing only by accident.
    """
    if test_mode() and os.environ.get("AITASKS_FROZEN_PAUSE_AT") == stage:
        os.kill(os.getpid(), signal.SIGSTOP)


# --- tmux gateway -----------------------------------------------------------


def run(args: list[str], timeout: float | None = None) -> tuple[int, str]:
    """`TmuxClient.run` through the swappable module-level client.

    The one place the engines reach tmux. Passing ``timeout=None`` uses the
    client's own default rather than forcing a value, so the gateway keeps
    ownership of that policy.
    """
    if timeout is None:
        return _TMUX.run(args)
    return _TMUX.run(args, timeout=timeout)


# --- store wrapper ----------------------------------------------------------


def store(*argv: str, timeout: float = 20.0) -> tuple[int, str]:
    """Run the store wrapper. Returns ``(rc, output)``; never raises.

    The wrapper folds its stderr into stdout already, so one stream carries both
    the success line and the refusal line. A spawn failure is reported as
    ``(1, "ERROR:...")`` rather than propagating, because every caller is
    mid-transaction and needs to reach its rollback rather than a traceback.
    """
    try:
        proc = subprocess.run(
            [str(SESSIONS_SH), *argv],
            capture_output=True, text=True, timeout=timeout,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return 1, f"ERROR:{exc}"
    out = (proc.stdout or "") + (proc.stderr or "")
    return proc.returncode, out.strip()


def store_show(record_id: str, *, timeout: float | None = None) -> dict[str, str]:
    """``show <id> --json`` as a dict; ``{}`` when the record is gone or unreadable.

    Every value is the stored one, verbatim (t2067): the ``--json`` form is one
    ``RECORD:<json>`` line, so a value with surrounding whitespace or a line
    break in it reaches the action as stored. Anything but exactly one decodable
    record is ``{}`` — the same answer as a refusal, never a partial record.

    ``timeout`` bounds the wrapper call; without one the call is exactly the
    pre-t2392 one (`store`'s own default). A caller with a tighter budget (the
    with-context re-read) passes one, and a read that runs out is ``{}`` like
    any other unreadable record.
    """
    if timeout is None:
        rc, out = store("show", record_id, "--json")
    else:
        rc, out = store("show", record_id, "--json", timeout=timeout)
    if rc != 0:
        return {}
    records = [_decode_record(line) for line in out.splitlines()
               if line.startswith("RECORD:")]    # folded stderr noise is skipped
    if len(records) != 1 or records[0] is None:
        return {}
    return records[0]


def _decode_record(line: str) -> dict[str, str] | None:
    """One ``RECORD:<json>`` line as :func:`store_show`'s shape (every value a
    str); None when it is not a JSON object."""
    try:
        raw = json.loads(line[len("RECORD:"):])
    except ValueError:
        return None
    if not isinstance(raw, dict):
        return None
    return {str(k): str(v) for k, v in raw.items()}


def store_records(*filters: str) -> list[dict[str, str]] | None:
    """``list <filters> --full`` as full records: :func:`store_show`'s shape for
    every matching record, from ONE store read (t2041).

    None when the store could not be read, and None when the batch did not
    parse: a listing that cannot be read whole is never a partial one. Values
    are the stored ones verbatim, exactly as :func:`store_show` reads them.
    """
    rc, out = store("list", *filters, "--full")
    if rc != 0:
        return None
    records: list[dict[str, str]] = []
    for line in out.splitlines():
        if not line.startswith("RECORD:"):
            continue                    # folded stderr noise, never a record
        record = _decode_record(line)
        if record is None:
            return None
        records.append(record)
    return records


def usable_identifier(value: str) -> bool:
    """Whether a stored ``codeagent_session_id`` / ``task_id`` can be launched with.

    THE rule the `ait ide` offer and the restore / freeze actions share (t2067):
    non-empty, every character printable, no whitespace. Reads are verbatim, so
    a stored ``" "`` or ``"\nsess"`` arrives as such; it names no session and no
    task, and is treated exactly like a blank — refused, never launched.
    """
    return (bool(value) and value.isprintable()
            and not any(c.isspace() for c in value))


def nonce_from(line: str) -> str:
    """The nonce in a ``FREEZING:<id>|<nonce>`` / ``LEASED:<id>|<nonce>`` line."""
    _, _, tail = line.partition("|")
    return tail.strip()


# --- tmux helpers -----------------------------------------------------------

PANE_FACT_FORMAT = "\t".join([
    "#{session_name}", "#{window_name}", "#{pane_id}", "#{pane_pid}",
    "#{pane_dead}", "#{pane_current_path}",
    f"#{{{RECORD_OPTION}}}", f"#{{{FROZEN_OPTION}}}",
    f"#{{{STANDIN_READY_OPTION}}}", f"#{{{AGENT_SESSION_OPTION}}}",
])
PANE_FACT_KEYS = (
    "session", "window", "pane_id", "pane_pid", "pane_dead", "path",
    "record", "frozen", "standin_ready", "agent_session",
)


def pane_facts(pane_id: str) -> dict[str, str]:
    """Every fact a transaction needs about a pane, in ONE round trip.

    `display-message -p` against a specific `-t` target is the shape
    `aitask_shadow_capture.sh` established for self-identification: one call, a
    tab-joined format, positional read. Returns ``{}`` when the pane is gone —
    which is a legitimate observation, not an error.
    """
    rc, out = run(["display-message", "-p", "-t", pane_id, PANE_FACT_FORMAT])
    if rc != 0:
        return {}
    line = out.splitlines()[0] if out.splitlines() else ""
    parts = line.split("\t")
    if len(parts) != len(PANE_FACT_KEYS):
        return {}
    facts = _facts(PANE_FACT_KEYS, parts)
    # tmux answers a GONE target with rc 0 and every pane field empty (measured
    # on 3.8a, t2495) — not with rc≠0. Without this a vanished pane read as a
    # pane with empty facts.
    if not facts["pane_id"]:
        return {}
    return facts


def _facts(keys: tuple[str, ...], parts: list[str]) -> dict[str, str]:
    """A tab-split tmux read as a dict: every field stripped but ``window``.

    A window NAME may legally begin or end with spaces, and it is compared
    against the record's stored name, which is read verbatim (t2067). Stripping
    it here would make a renamed window fail its own verification.
    """
    return {k: v if k == "window" else v.strip() for k, v in zip(keys, parts)}


def pane_location(pane_id: str) -> tuple[str, int]:
    """``(pane_id, pane_pid)`` after a respawn; ``("", 0)`` when the pane is gone.

    ``("", 0)`` is exactly the gone-pane pair `freeze-commit` documents, so the
    caller can pass this through unmodified.
    """
    rc, out = run(["display-message", "-p", "-t", pane_id,
                   "#{pane_id}\t#{pane_pid}"])
    if rc != 0:
        return "", 0
    parts = (out.splitlines() or [""])[0].split("\t")
    if len(parts) != 2 or not parts[0].strip():
        return "", 0
    try:
        return parts[0].strip(), int(parts[1].strip())
    except ValueError:
        return "", 0


def set_option(pane_id: str, option: str, value: str) -> bool:
    rc, _ = run(["set-option", "-p", "-t", pane_id, option, value])
    return rc == 0


def unset_option(pane_id: str, option: str) -> bool:
    rc, _ = run(["set-option", "-pu", "-t", pane_id, option])
    return rc == 0


#: `TmuxClient.run`'s rc when tmux could not be reached AT ALL —
#: `FileNotFoundError` / `OSError` / timeout. Distinct from a non-zero rc, which
#: is tmux answering "no such pane". See :func:`probe_pane`.
TMUX_UNREACHABLE = -1

#: The three facts :func:`probe_pane` reads, as one tab-joined format.
PROBE_PANE_FORMAT = "\t".join(
    ["#{pane_id}", f"#{{{FROZEN_OPTION}}}", "#{pane_dead}"])
PROBE_PANE_KEYS = ("pane_id", "frozen", "dead")


def probe_pane(pane_id: str) -> tuple[str, dict[str, str] | None]:
    """Ask tmux about ONE pane. Returns ``(verdict, facts)``.

    Verdicts: ``"present"`` (facts are the pane's), ``"gone"`` (tmux answered
    that no such pane exists — including "no server running", which means the
    same thing), or ``"unknown"`` (tmux could not be reached at all).

    The three are kept apart deliberately. Collapsing ``unknown`` into ``gone``
    is the mistake that reintroduces V9: a coordinator that cannot reach tmux
    would conclude the stand-in is already gone, skip the kill, and delete the
    record and its only capture while a live stamped viewer is still sitting in
    that pane — the one state `reconcile` cannot repair, because it iterates
    records and that pane no longer has one. The restore router (t1773) needs
    the same distinction for the mirror-image reason: reading an unreachable
    tmux as "gone" would launch a SECOND agent into a new window while the
    original stand-in is still alive.

    Asking about the pane directly, rather than looking for it in a window
    listing, also means the answer does not depend on the record's `session` /
    `window` fields still being current: those are display values, and a tmux
    restart or a rename makes a window-scoped lookup miss a pane that is very
    much alive.

    Shared surface (t1773): `agent_freeze.drop_record` preflights its
    destructive kill with this, and `agent_restore.restore` routes on it. It
    lives here because `agent_restore` must not import `agent_freeze`.
    """
    rc, out = run(["display-message", "-p", "-t", pane_id, PROBE_PANE_FORMAT])
    if rc == TMUX_UNREACHABLE:
        return "unknown", None
    if rc != 0:
        return "gone", None
    parts = (out.splitlines() or [""])[0].split("\t")
    if len(parts) != len(PROBE_PANE_KEYS) or not parts[0].strip():
        return "gone", None
    return "present", {k: v.strip() for k, v in zip(PROBE_PANE_KEYS, parts)}


def tmux_quote(s: str) -> str:
    r"""Quote a command string for tmux's OWN lexer.

    `if-shell` takes its branch as a single string that the tmux server then
    parses as commands, so a command that has already been shell-quoted needs
    one more level. The double-quote form with backslash escaping of ``\``,
    ``"`` and ``$`` was measured (t1773) to round-trip a command containing
    ``'``, ``"``, ``$``, ``;`` and ``>`` into the pane's `pane_start_command`
    unchanged. tmux single-quotes are fully literal with no escape, so they
    cannot carry a command that itself contains a single quote — which the
    agent command strings routinely do.
    """
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace("$", "\\$") + '"'


# --- restore-attempt identity (t1875) ---------------------------------------
#
# A gone-pane restore starts its agent in a NEW window. Until the record tracks
# that pane, the pane is identified by marks ON THE PANE, never by the record's
# `pane_id` — that field is a hint, and a restarted server renumbers from `%0`,
# so a surviving attempt can sit at exactly the `%N` a record remembers.
#
#   * the ATTEMPT NAME, set atomically by `new-window -n`, claims the window
#     from its first instant;
#   * the ATTEMPT MARK (`@aitask_restore_attempt=<id>:<nonce8>`), set once the
#     pane is identified, keeps the claim after the window is renamed to its
#     `agent-…` name (monitor and companion key on that prefix).
#
# A live pane claiming record R through either is a SURVIVOR — a restore-launched
# agent R does not track — unless it proves it is R's viewer with
# `@aitask_standin_ready == R`. Only a mounted stand-in writes that mark, and
# every respawn INTO an agent clears it in the same dispatch, so it is evidence
# the pane itself produced. Restore, reopen and drop all apply this one rule.

#: The attempt mark's pane option.
RESTORE_ATTEMPT_OPTION = "@aitask_restore_attempt"

#: The attempt window name: record id, then the first 8 of the lease nonce.
#: Deliberately NOT `agent_reopen.ATTEMPT_RE` (`aitask-reopen-…`): a restore
#: attempt runs an AGENT, and reopen must never read it as a viewer attempt.
RESTORE_ATTEMPT_RE = re.compile(r"^aitask-restore-([0-9a-f]{8})-([0-9a-f]{8})$")

#: The attempt mark's value shape, `<record id>:<nonce8>`.
_RESTORE_MARK_RE = re.compile(r"^([0-9a-f]{8}):([0-9a-f]{8})$")


def restore_attempt_name(record_id: str, nonce: str) -> str:
    return f"aitask-restore-{record_id}-{nonce[:8]}"


def restore_attempt_value(record_id: str, nonce: str) -> str:
    """The attempt mark's value. Hex and `:` only, so safe in a `#{==:…}`."""
    return f"{record_id}:{nonce[:8]}"


def restore_attempt_record(window_name: str, mark: str) -> str:
    """The record id a pane claims through a restore attempt, or ``""``.

    The mark wins over the name: after the rename the name no longer says
    anything, and before the mark is set the name is all there is.
    """
    m = _RESTORE_MARK_RE.match((mark or "").strip())
    if m:
        return m.group(1)
    m = RESTORE_ATTEMPT_RE.match((window_name or "").strip())
    return m.group(1) if m else ""


def is_restore_survivor(record_id: str, window_name: str, mark: str,
                        ready: str, dead: bool) -> bool:
    """Is this pane a LIVE restore-launched agent that ``record_id`` does not track?

    There is no "unless it is the record's own pane" clause, by design: the
    recorded `pane_id` is a hint a recycled `%N` can match. The only exemption
    is the pane's own proof that a stand-in of this record is mounted there.
    """
    if dead or not record_id:
        return False
    if restore_attempt_record(window_name, mark) != record_id:
        return False
    return (ready or "").strip() != record_id


#: One row of :func:`find_restore_survivors`' scan.
_SURVIVOR_FORMAT = "\t".join([
    "#{pane_id}", "#{pane_pid}", "#{pane_dead}", "#{session_name}",
    "#{window_name}", f"#{{{RESTORE_ATTEMPT_OPTION}}}",
    f"#{{{STANDIN_READY_OPTION}}}",
])
_SURVIVOR_ARITY = 7


def run_checked(args: list[str]):
    """`TmuxClient.run_checked` through the swappable client.

    A test fake that only implements ``run`` is adapted: rc 0 is ``ok`` and
    anything else is ``failed`` — the fail-closed reading, since a fake cannot
    say "no server".
    """
    checked = getattr(_TMUX, "run_checked", None)
    if checked is not None:
        return checked(args)
    rc, out = _TMUX.run(args)
    return _CheckedAnswer("ok" if rc == 0 else "failed", rc, out, "")


class _CheckedAnswer:
    """The `TmuxResult` shape, for adapted fakes (no import of tmux_exec's)."""

    def __init__(self, outcome: str, rc: int, stdout: str, stderr: str) -> None:
        self.outcome, self.rc, self.stdout, self.stderr = outcome, rc, stdout, stderr


def find_restore_survivors(record_id: str) -> list[dict[str, str]] | None:
    """Every pane that is a restore survivor of ``record_id``, dead ones included.

    ONE `list-panes -a` pass over the whole server — never a probe of the
    record's `pane_id`, which misses the ordinary shape (the survivor in another
    pane, the record naming a gone one). Each hit is a dict with ``pane_id``,
    ``pane_pid``, ``dead`` (``"1"``/``"0"``), ``session`` and ``window``.

    Returns ``None`` when tmux could not be read: callers fail CLOSED on it,
    because "could not look" must never pass for "no survivor". "No server
    running" is a definite answer — no panes at all — and returns ``[]``: a
    restore after a machine restart must still be able to bootstrap one.

    Dead panes are reported (with ``dead="1"``) so the caller can remove them;
    :func:`is_restore_survivor` decides only the LIVE question.
    """
    result = run_checked(["list-panes", "-a", "-F", _SURVIVOR_FORMAT])
    if result.outcome in ("no_server", "no_tmux"):
        return []
    if result.outcome != "ok":
        return None
    hits: list[dict[str, str]] = []
    # NOT `stdout.strip().splitlines()`: the trailing fields are options that
    # are empty on most panes, and a whole-buffer strip eats the last row's tabs.
    for line in result.stdout.splitlines():
        parts = line.split("\t")
        if len(parts) != _SURVIVOR_ARITY:
            continue
        pane_id, pid, dead, session, window, mark, ready = (p.strip() for p in parts)
        is_dead = dead == "1"
        if restore_attempt_record(window, mark) != record_id:
            continue
        if not is_dead and not is_restore_survivor(record_id, window, mark,
                                                   ready, False):
            continue            # a mounted stand-in of this record: a viewer
        if is_dead and ready == record_id:
            continue            # a dead viewer is reconcile's, not ours
        hits.append({"pane_id": pane_id, "pane_pid": pid,
                     "dead": "1" if is_dead else "0",
                     "session": session, "window": window, "mark": mark})
    return hits


def survivor_detail(hit: dict[str, str]) -> str:
    """``restore_survivor:<session>:<window>|pane:<id>`` — the shared wire tail."""
    session = hit.get("session", "").replace("|", "/")
    window = hit.get("window", "").replace("|", "/")
    return f"restore_survivor:{session}:{window}|pane:{hit.get('pane_id', '')}"


def clear_restore_attempt(pane_id: str, value: str) -> None:
    """Unset the attempt mark on ``pane_id`` ONLY if it still carries ``value``.

    One `if-shell -F` dispatch. A bare `set-option -pu` would be a separate call
    that a server restart can land on a recycled `%N` — another record's attempt,
    whose mark is its ONLY claim once its window was renamed. ``value`` names the
    record and the attempt nonce, so it matches nothing but the pane that attempt
    created.
    """
    if not pane_id or not _RESTORE_MARK_RE.match(value or ""):
        return
    run(["if-shell", "-F", "-t", pane_id,
         f"#{{==:#{{{RESTORE_ATTEMPT_OPTION}}},{value}}}",
         f"set-option -pu -t {pane_id} {RESTORE_ATTEMPT_OPTION}"])


def clear_restore_attempt_claiming(pane_id: str, record_id: str,
                                   pane_pid: int) -> None:
    """Unset whatever attempt mark on ``pane_id`` claims ``record_id``.

    The recovery half of :func:`retire_restore_marks` (t2066). That one derives
    the mark's value from a nonce, and a reconcile pass that leased the record
    and failed to settle it replaced `op_nonce` with its own: the next pass's
    derived value then matches no mark. So the value is read off the pane.

    The read is only a proposal. The unset is ONE `if-shell -F` dispatch whose
    condition re-checks the mark value AND ``pane_pid``, because a server
    restart between the read and the unset can land on a recycled `%N`. The pid
    half is what confines this to the pane the record now tracks — a mark naming
    this record on any other process is a survivor, and stays. Neither half is
    pre-checked here: the dispatch is the guard.
    """
    if not pane_id or pane_pid <= 0 or not re.fullmatch(r"[0-9a-f]{8}",
                                                         record_id or ""):
        return
    facts = window_facts(pane_id)
    if not facts:
        return
    mark = facts.get("mark", "")
    # The empty name is deliberate: only a MARK is recovered, and a value
    # `restore_attempt_record` accepts is hex and `:` only — safe in a `#{==:…}`.
    if restore_attempt_record("", mark) != record_id:
        return
    run(["if-shell", "-F", "-t", pane_id,
         f"#{{&&:#{{==:#{{{RESTORE_ATTEMPT_OPTION}}},{mark}}},"
         f"#{{==:#{{pane_pid}},{pane_pid}}}}}",
         f"set-option -pu -t {pane_id} {RESTORE_ATTEMPT_OPTION}"])


def clear_stamp_if(pane_id: str, record_id: str, pane_pid: int = 0) -> None:
    """Unset ``@aitask_frozen`` on ``pane_id`` ONLY if it is ``record_id``'s.

    Same single-dispatch shape as :func:`clear_restore_attempt`, for the same
    recycled-`%N` reason: an unguarded unset could strip another record's stamp.

    With ``pane_pid`` the condition also requires the pane to still run that
    process (t2062). A record id is reused across freeze cycles, so the stamp
    alone cannot tell a stale stamp on the agent a restore brought back from the
    legitimate stamp of a stand-in the SAME record got when it was frozen again
    — and a clear issued late would strip the latter. Every caller retiring a
    stamp after the record went `live` knows that agent's pid and passes it.
    """
    if not pane_id or not re.fullmatch(r"[0-9a-f]{8}", record_id or ""):
        return
    condition = f"#{{==:#{{{FROZEN_OPTION}}},{record_id}}}"
    if pane_pid > 0:
        condition = f"#{{&&:{condition},#{{==:#{{pane_pid}},{pane_pid}}}}}"
    run(["if-shell", "-F", "-t", pane_id, condition,
         f"set-option -pu -t {pane_id} {FROZEN_OPTION}"])


def restore_marks_left(pane_id: str, record_id: str, pane_pid: int) -> str:
    """What of ``record_id``'s is still on its `live` agent's pane, read back.

    Run AFTER a caller's whole retirement sequence (t2062): `if-shell` answers 0
    even when its branch fails, so only a re-read proves a clear took. Returns
    ``""`` when nothing is left (or the pane is gone, or no longer runs
    ``pane_pid`` — whatever is on it then is not this agent's),
    ``marks_retained:<stamp|mark|stamp,mark>`` when something is, and
    ``marks_unverified`` when tmux could not be read. The mark counts whatever
    its nonce: a mark from an earlier attempt that the t2066 recovery did not
    clear is just as left behind.
    """
    if not pane_id:
        return ""
    facts = window_facts(pane_id)
    if facts is None:
        return "marks_unverified"
    if not facts or (pane_pid > 0
                     and int_or_zero(facts.get("pane_pid")) != pane_pid):
        return ""
    left = []
    if facts.get("frozen") == record_id:
        left.append("stamp")
    if restore_attempt_record("", facts.get("mark", "")) == record_id:
        left.append("mark")
    return f"marks_retained:{','.join(left)}" if left else ""


def retire_restore_marks(pane_id: str, record_id: str, nonce: str,
                         pane_pid: int = 0) -> None:
    """Retire a restored pane's marks: the stamp, and this attempt's mark.

    Both are GUARDED single dispatches (t1875). A bare unset is a separate call
    a server restart can land on a recycled `%N` — another record's pane — and
    strip its stamp, or its attempt mark, which after the rename is the only
    claim a gone-pane attempt has. The mark's value is derived from the nonce
    `restore-begin` minted for the attempt, so it matches nothing else; on a
    same-pane restore no pane carries it and the dispatch is a no-op.

    Shared by every engine that settles a restore as `live`: the coordinator
    (`agent_restore`) and reconcile's recovery of an abandoned one
    (`agent_freeze`, t2045). A `live` record whose pane keeps its stamp cannot
    be frozen again until reconcile repairs it (t2062).

    ``pane_pid`` is the restored agent's: it confines the stamp clear to that
    process (see :func:`clear_stamp_if`). This only dispatches; whether the
    clears took is :func:`restore_marks_left`'s question, asked once the caller
    has finished every clear of its own.
    """
    if pane_id:
        clear_stamp_if(pane_id, record_id, pane_pid)
        clear_restore_attempt(pane_id, restore_attempt_value(record_id, nonce))


# --- window-name primitives (t1883) ------------------------------------------
#
# The tmux half of the attempt-identity protocol that `agent_restore` (a gone-pane
# launch) and `agent_reopen` (a fresh viewer) both run: find a window by its
# per-attempt name, kill it only while a claim still holds, rename it only while
# it is stamped. They live here because `agent_reopen` imports `agent_restore`,
# so neither coordinator can hold them for the other. What stays in each
# coordinator is its own seam and its own labelling of a kill that did not take.

#: `display-message` read of an attempt/viewer pane — the union of the facts
#: either coordinator reads, so both parse one shape.
WINDOW_FACT_FORMAT = "\t".join([
    "#{pane_id}", "#{pane_pid}", "#{session_name}", "#{window_name}",
    "#{window_id}", f"#{{{FROZEN_OPTION}}}", f"#{{{RESTORE_ATTEMPT_OPTION}}}",
])
WINDOW_FACT_KEYS = ("pane_id", "pane_pid", "session", "window", "window_id",
                    "frozen", "mark")


def window_facts(pane_id: str) -> dict[str, str] | None:
    """The pane's window facts; ``{}`` when it is gone; None when tmux is unreachable."""
    rc, out = run(["display-message", "-p", "-t", pane_id, WINDOW_FACT_FORMAT])
    if rc == TMUX_UNREACHABLE:
        return None
    if rc != 0:
        return {}
    parts = (out.splitlines() or [""])[0].split("\t")
    if len(parts) != len(WINDOW_FACT_KEYS) or not parts[0].strip():
        return {}
    return _facts(WINDOW_FACT_KEYS, parts)


def find_pane_by_window_name(session: str, name: str) -> tuple[str, str, int]:
    """``(verdict, pane_id, pane_pid)`` of the window named ``name`` in ``session``.

    ``found`` / ``none`` / ``unknown``. Filtered in Python rather than by a
    ``session:window`` target, because a window target cannot address a name
    containing `.` or `:`; the session is targeted as ``=<s>:``, which cannot
    resolve as a window of another session (t1874). More than one pane under a
    per-attempt name is not a state either coordinator produces, so it is
    ``unknown`` rather than guessed.
    """
    rc, out = run([
        # `=<s>:`, never a bare `=<s>`: see "Target formatting" in
        # aidocs/framework/tmux_gateway.md.
        "list-panes", "-s", "-t", session_scope_target(session),
        "-F", "#{window_name}\t#{pane_id}\t#{pane_pid}"])
    if rc == TMUX_UNREACHABLE:
        return "unknown", "", 0
    if rc != 0:
        return "none", "", 0
    hits = [p for p in (ln.split("\t") for ln in out.splitlines())
            if len(p) == 3 and p[0] == name]
    if not hits:
        return "none", "", 0
    if len(hits) > 1:
        return "unknown", "", 0
    try:
        return "found", hits[0][1].strip(), int(hits[0][2].strip())
    except ValueError:
        return "unknown", "", 0


def window_name_condition(name: str) -> str:
    """The ``if-shell -F`` condition "this pane's window is still named ``name``"."""
    return f"#{{==:#{{window_name}},{name}}}"


def kill_window_read(pane_id: str, condition: str
                     ) -> tuple[str, str, dict[str, str] | None]:
    """`kill-window` on ``pane_id``'s window only if ``condition`` holds there.

    Check and kill are ONE `if-shell -F` dispatch, then an after-read — the
    verdict contract of :func:`kill_if_stamped`: ``gone`` / ``present`` /
    ``unknown``. ``condition`` always names a per-attempt value, so a recycled
    `%N` in a restarted server cannot match it.

    Returns ``(verdict, reason, after)``. A surviving window is always
    ``present`` / ``kill-failed`` here, with ``after`` holding its facts, so a
    caller can say WHY without another tmux call; ``after`` is None otherwise.
    """
    before = window_facts(pane_id)
    if before is None:
        return "unknown", "tmux unreachable", None
    if not before:
        return "gone", "pane-gone", None
    run(["if-shell", "-F", "-t", pane_id, condition, f"kill-window -t {pane_id}"])
    after = window_facts(pane_id)
    if after is None:
        return "unknown", "tmux unreachable", None
    if not after:
        return "gone", "", None
    return "present", "kill-failed", after


def kill_window_if(pane_id: str, condition: str) -> tuple[str, str]:
    """:func:`kill_window_read` without the after-read facts."""
    verdict, reason, _after = kill_window_read(pane_id, condition)
    return verdict, reason


def rename_window_if_stamped(pane_id: str, record_id: str, final: str, *,
                             dispatch: bool = True) -> bool:
    """Stamp-guarded rename of ``pane_id``'s window, verified by a re-read.

    ``dispatch=False`` skips the rename and only verifies — a caller's seam.
    """
    if dispatch:
        run(["if-shell", "-F", "-t", pane_id,
             f"#{{==:#{{{FROZEN_OPTION}}},{record_id}}}",
             f"rename-window -t {pane_id} {tmux_quote(final)}"])
    after = window_facts(pane_id)
    return bool(after) and after.get("window") == final


#: Sentinel :func:`_pre_read` returns as the server pid when tmux could not be
#: reached at all (never a real pid, which is numeric).
TMUX_UNREACHABLE_MARK = "unreachable"

#: What both stamp-conditional dispatches read BEFORE dispatching: the pane id
#: and the server pid. Pane-scoped first, because that field is the only one
#: that says whether the pane exists.
PRE_READ_FORMAT = "#{pane_id}\t#{pid}"


def _pre_read(pane_id: str) -> tuple[str, str]:
    """``(pane_id, server_pid)`` before a dispatch; ``("", ...)`` when gone.

    `display-message -p -t <gone pane>` exits ZERO, and a server-scoped format
    like ``#{pid}`` still expands — only the pane-scoped fields come back empty
    (measured on tmux 3.6a, `tests/test_frozen_respawn_atomic_live.sh` K4). So
    neither the exit status nor the server pid says whether the pane is there;
    the pane id is the signal, exactly as :func:`pane_facts` / :func:`probe_pane`
    validate theirs. The server pid rides along so a later after-read can name a
    restart. ``server_pid`` is :data:`TMUX_UNREACHABLE_MARK` when tmux could not
    be reached at all — distinct from "no such pane", for the same V9 reason
    :func:`probe_pane` keeps its three verdicts apart.
    """
    rc, out = run(["display-message", "-p", "-t", pane_id, PRE_READ_FORMAT])
    if rc == TMUX_UNREACHABLE:
        return "", TMUX_UNREACHABLE_MARK
    if rc != 0:
        return "", ""
    parts = (out.splitlines() or [""])[0].split("\t")
    if len(parts) != 2 or not parts[0].strip():
        return "", ""
    return parts[0].strip(), parts[1].strip()


#: The four FIXED after-facts :func:`respawn_if_stamped` reads in ONE round
#: trip. The caller's stamp option is appended per call as a fifth field (t1783),
#: so a miss can say whether the pane is still the caller's.
RESPAWN_PROBE_FORMAT = "\t".join(
    [f"#{{{RESPAWN_TOKEN_OPTION}}}", "#{pane_id}", "#{pane_pid}", "#{pid}"])


def respawn_if_stamped(
    pane_id: str,
    command: str,
    *,
    option: str,
    expect: str,
    env: dict[str, str] | None = None,
    unset: str | None = None,
    dispatched: dict | None = None,
    require_dead: bool = False,
) -> tuple[bool, str, int, str]:
    """`respawn-pane -k`, but ONLY if the pane still carries ``option == expect``.

    Returns ``(fired, pane_id, pane_pid, reason)``.

    THE CHECK AND THE KILL TRAVEL AS ONE DISPATCH. `if-shell -F` makes the
    server evaluate the stamp and run the branch inside a single command-queue
    execution, so nothing can interleave between them. A two-call
    probe-then-respawn leaves a window a tmux SERVER RESTART can slip through:
    pane ids are monotonic within a server and never reused, but a restarted
    server renumbers from ``%0``, so a recorded ``%N`` can come back owned by an
    unrelated live agent — and `respawn-pane -k` would kill it.

    `if-shell` exits 0 whether or not its branch ran, so "did it fire" needs
    evidence. **A pid delta is NOT that evidence.** The same restart window
    makes the before-read describe the old stamped pane and the after-read an
    unrelated recycled ``%N``, so a correctly REJECTED dispatch still shows a
    changed pid. A caller that read that as success would record a stranger's
    pid as `launch_pid`, and `restore-confirm` would then liveness-confirm
    somebody else's agent as the restored one.

    The evidence is therefore POSITIVE and BRANCH-SPECIFIC: a fresh per-call
    token written by a `set-option` that is the LAST command of the matched
    branch. Pane options die with the pane, so a recycled ``%N`` cannot carry
    it; a rejected branch never runs it; and an `if-shell` sequence aborts after
    a failing command, so the token also proves the respawn ahead of it
    succeeded. **Absent token ⇒ nothing was touched**, and the caller is handed
    no location at all — ``("", 0)`` — so it cannot adopt a stranger's pane even
    by accident.

    ``reason`` names why a non-firing dispatch did not fire —
    ``stamp-mismatch``, ``server-restarted``, ``pane-gone`` or
    ``respawn-failed``. The token alone decides *whether it fired*; the reason
    carries one further contract a caller may act on (t1783):
    ``respawn-failed`` means the after-read found the pane still carrying
    ``expect`` on the same server — the branch matched and the respawn itself
    did not take, so the pane is STILL THE CALLER'S. It is the only miss on
    which a caller may unstamp or retry. Every other miss means nothing of the
    caller's is in that pane (gone, or a recycled ``%N`` under a stranger), and
    touching it — even to clear a stamp — would be acting on somebody else's.

    ``unset`` clears one pane option inside the same branch, ahead of the
    respawn (the stand-in-ready mark, which survives `respawn-pane` and would
    otherwise read as "this cycle's viewer is already up").

    ``dispatched`` (optional out-parameter, t2392): set to ``{"sent": True}``
    immediately before the `if-shell` goes out, and left untouched when the
    pre-read finds no pane. A non-firing result does NOT prove nothing ran:
    ``pane-gone`` is returned both before any dispatch and after one whose
    after-read failed, and ``server-restarted`` only after one. A caller that
    must know whether a replacement could have started reads this, never the
    reason string alone.

    ``require_dead`` (t2462_1) is for RECOVERING an exited viewer, where the
    caller observed the pane dead some time ago and a live viewer may have been
    restarted in it since. It changes three things, and nothing else:

    * the dispatch condition also requires ``#{pane_dead}``, so a live pane is
      never respawned, even one carrying the identical stamp. A miss on the same
      server with our stamp still there and the pane alive is ``pane-live``;
    * ``pane-gone`` means VERIFIED absence only. The pre-read goes through
      :func:`_pre_read_verdict`, and an inconclusive pre-read (unreachable,
      rc≠0, malformed) is ``unknown`` with no dispatch;
    * an after-read that fails or does not parse is ``unknown`` too (the
      ``dispatched`` out-parameter says whether the dispatch went out), and
      one that shows the pane gone on the same server is ``pane-gone``.

    Without it every condition, read and reason is exactly as above.
    """
    if require_dead:
        verdict, pre_pane, server_before = _pre_read_verdict(pane_id)
        if verdict == "unknown":
            return False, "", 0, "unknown"
        if verdict == "absent":
            return False, "", 0, "pane-gone"
    else:
        pre_pane, server_before = _pre_read(pane_id)
        if not pre_pane:
            return False, "", 0, "pane-gone"

    token = secrets.token_hex(8)
    inner: list[str] = []
    if unset:
        inner.append(f"set-option -pu -t {pane_id} {unset}")
    respawn_cmd = ["respawn-pane", "-k"]
    for name, value in (env or {}).items():
        respawn_cmd += ["-e", f"{name}={value}"]
    respawn_cmd += ["-t", pane_id, tmux_quote(command)]
    inner.append(" ".join(respawn_cmd))
    # LAST, so its presence also proves the respawn ahead of it succeeded.
    inner.append(f"set-option -p -t {pane_id} {RESPAWN_TOKEN_OPTION} {token}")

    condition = f"#{{==:#{{{option}}},{expect}}}"
    if require_dead:
        condition = f"#{{&&:{condition},#{{pane_dead}}}}"
    pause_at("respawn_dispatch")
    if dispatched is not None:
        dispatched["sent"] = True
    run(["if-shell", "-F", "-t", pane_id, condition, " ; ".join(inner)])

    after_format = RESPAWN_PROBE_FORMAT + f"\t#{{{option}}}"
    if require_dead:
        after_format += "\t#{pane_dead}"
    rc, out = run(["display-message", "-p", "-t", pane_id, after_format])
    miss = "unknown" if require_dead else "pane-gone"
    if rc != 0:
        return False, "", 0, miss
    parts = (out.splitlines() or [""])[0].split("\t")
    if len(parts) != (6 if require_dead else 5):
        return False, "", 0, miss
    seen_token, new_pane, new_pid, server_after, stamp = (
        p.strip() for p in parts[:5])
    if seen_token and seen_token == token:
        unset_option(pane_id, RESPAWN_TOKEN_OPTION)
        if require_dead and not (new_pane == pane_id and parts[5].strip() == "0"
                                 and int_or_zero(new_pid) > 0):
            # The branch ran, but the replacement is already dead (or the read
            # names no live process): nothing to record. Recovery must stay
            # retryable — our stamp is still on the dead pane, so the next
            # reconcile or open tries again (t2462_1 review).
            return False, "", 0, "respawn-failed"
        return True, new_pane, int_or_zero(new_pid), ""
    if require_dead and not server_after:
        return False, "", 0, "unknown"
    if server_after != server_before:
        return False, "", 0, "server-restarted"
    if require_dead and not new_pane:
        # Same server, the pane-scoped field empty: verified gone.
        return False, "", 0, "pane-gone"
    if stamp == expect:
        if require_dead and parts[5].strip() != "1":
            # Our stamp, same server, and the pane is ALIVE: a viewer was
            # restarted here since the caller saw it dead. Not ours to touch.
            return False, "", 0, "pane-live"
        # Same server, our stamp still on it, no token: the branch matched and
        # the respawn did not take. The pane is still ours — say so.
        return False, "", 0, "respawn-failed"
    return False, "", 0, "stamp-mismatch"


def kill_if_stamped(
    pane_id: str,
    *,
    option: str,
    expect: str,
    window: bool = False,
    window_id: str | None = None,
) -> tuple[str, str]:
    """`kill-pane` (or `kill-window` when ``window``) on ``pane_id``, but ONLY
    if the pane still carries ``option == expect``. Returns ``(verdict, reason)``.

    ``window_id`` (t2462_1) additionally binds the kill to one window: the
    dispatch condition then also requires ``#{window_id} == window_id``, so a
    pane moved to another window (`join-pane` / `break-pane` keep its id and
    options) is not killed there. A caller that decided something about the
    pane's window (close removed that window's minimonitor) passes it. ``None``
    leaves the condition exactly as it has always been.

    Verdicts:

    * ``"gone"`` — the pane no longer exists: our branch fired, or the server
      that held it restarted (or it was already gone before the dispatch —
      reason ``pane-gone``). Either way there is nothing left to kill.
    * ``"present"`` — the pane is untouched. ``reason`` says why:
      ``kill-failed`` (still carrying ``expect`` — the branch matched and the
      kill did not take), ``server-restarted`` or ``stamp-mismatch``.
    * ``"unknown"`` — tmux could not be reached at all. Decide NOTHING on it:
      the pane may be alive and stamped, and a caller that read this as "gone"
      would delete a record whose only capture a live viewer still guards.

    THE CHECK AND THE KILL TRAVEL AS ONE DISPATCH, for the same reason as
    :func:`respawn_if_stamped`: a tmux server restart between a probe and a kill
    can hand the kill an unrelated agent's recycled ``%N`` (t1773, t1783).

    A kill needs DIFFERENT evidence than a respawn. The branch-token trick
    cannot apply here: the token would be a pane option on the very pane the
    branch just killed. But a kill also needs less. The *safety* property —
    never kill a ``%N`` that is not ours — is delivered by the single
    `if-shell -F` dispatch on its own. The *outcome* a caller needs is "the
    pane is gone", which one after-read answers; whether it went because our
    branch fired or because the server that held it restarted changes nothing
    the caller does next. So the after-read carries the stamp and the server
    pid only to NAME a non-firing dispatch, never to decide it.

    ``-t <pane>`` resolves to that pane's window for `kill-window`, so the
    caller's sibling count and its kill cannot mean different windows
    (`other_real_agents`). Pinned in
    `tests/test_frozen_respawn_atomic_live.sh` (K3).
    """
    pre_pane, server_before = _pre_read(pane_id)
    if server_before == TMUX_UNREACHABLE_MARK:
        return "unknown", "tmux unreachable"
    if not pre_pane:
        return "gone", "pane-gone"

    verb = "kill-window" if window else "kill-pane"
    condition = f"#{{==:#{{{option}}},{expect}}}"
    if window_id is not None:
        if not re.fullmatch(r"@[0-9]+", window_id):
            raise ValueError(f"not a tmux window id: {window_id!r}")
        condition = f"#{{&&:{condition},#{{==:#{{window_id}},{window_id}}}}}"
    pause_at("kill_dispatch")
    run(["if-shell", "-F", "-t", pane_id, condition, f"{verb} -t {pane_id}"])

    rc, out = run(["display-message", "-p", "-t", pane_id,
                   "\t".join(["#{pane_id}", f"#{{{option}}}", "#{pid}"])])
    if rc == TMUX_UNREACHABLE:
        return "unknown", "tmux unreachable"
    if rc != 0:
        return "gone", ""
    parts = (out.splitlines() or [""])[0].split("\t")
    if len(parts) != 3 or not parts[0].strip():
        return "gone", ""
    _, stamp, server_after = (p.strip() for p in parts)
    if stamp == expect:
        return "present", "kill-failed"
    if server_after != server_before:
        return "present", "server-restarted"
    return "present", "stamp-mismatch"


def respawn(pane_id: str, command: str, env: dict[str, str] | None = None) -> bool:
    """`respawn-pane -k` the pane into ``command``.

    ``-k`` kills whatever is running there first. t1705_1 measured that this
    fires NO `pane-died` hook — window, companion pane and the pane id all
    survive — which is why the freeze can reuse the agent's own pane at all.

    ``env`` adds one ``-e NAME=value`` flag per entry (t1705_5), which is how the
    restore coordinator delivers the four ``AITASK_RESTORE_*`` identity variables
    and ``AITASK_AGENT_STRING`` (t1802) to the replacement agent. tmux sets them
    in the spawned process's own
    environment, so the command string carries no wrapper and nothing execs
    through ``env`` — and crucially ``#{pane_pid}`` still names the agent itself,
    which is the property the task-lock liveness anchor depends on (t1465).
    Measured for one variable by spike Case 3b and for four repeated flags by
    Case 3c; the ``env VAR=… <cmd>`` command-string prefix remains the proven
    fallback for a tmux build without ``-e``.
    """
    args = ["respawn-pane", "-k"]
    for name, value in (env or {}).items():
        args += ["-e", f"{name}={value}"]
    args += ["-t", pane_id, command]
    rc, _ = run(args)
    return rc == 0


# --- record-field parsing ---------------------------------------------------


def int_or_zero(value) -> int:
    """Coerce a store record's numeric field; ``0`` for missing or malformed.

    Zero is the store's own "not recorded" pid, so an unparsable field and an
    absent one degrade to the same value the state machine already treats as
    "no evidence".
    """
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


# --- window occupancy (moved from agent_freeze, t2462_1) ---------------------


def other_real_agents(pane_id: str) -> int | None:
    """Sibling count for the kill rule; ``None`` when it could not be taken.

    **Enumerated from the TARGET PANE, never from the record's stored
    `session` / `window`.** Those two fields are display values: a pane can be
    moved (`break-pane`, `join-pane`) or its window renamed, and the old name
    can be taken by a different window entirely. Counting siblings in window A
    and then issuing `kill-window -t <pane in window B>` — which is what a
    stored-name lookup permits — reads "no siblings" for a window that is not
    the one about to die, and destroys the live agents in the one that is.
    `list-panes -t <pane-id>` resolves to that pane's own window, so the count
    and the kill can never disagree about which window they mean.

    Shared by `drop` (window vs pane) and `close`'s minimonitor step, so the
    two cannot count occupants differently (t2462_1).

    `monitor_core.classify_window_panes` is the one definition of "does this
    pane keep the window alive". Calling it here makes the coordinator a second
    CALL SITE of that rule rather than a fourth implementation of it — there are
    already three (`aitask_companion_cleanup.sh`, `kill_agent_pane_smart`, and
    the fixture in `tests/test_cleanup_rule_parity.sh`, which exists *because*
    of that duplication).

    ``None`` is not 0. A failed listing that counted as "no siblings" would
    collapse a window that may still hold a live agent; the caller downgrades to
    `kill-pane` instead, which is the conservative half of the same rule.
    """
    rc, out = run(
        ["list-panes", "-t", pane_id, "-F", FROZEN_AWARE_PANE_FORMAT]
    )
    if rc != 0:
        return None
    panes = classify_window_panes(out)
    if not any(wp.pane_id == pane_id for wp in panes):
        # The listing did not contain the pane we are about to kill, so it is
        # not that pane's window. Fail conservative rather than count it.
        return None
    return count_other_real_agents(
        [(wp.pane_id, wp.is_helper) for wp in panes], pane_id
    )


# --- positive absence evidence (t2462_1) -------------------------------------
#
# `probe_pane` and `_pre_read` read "gone" from a non-zero rc and from a
# malformed reply as well as from real absence, and their callers rely on that.
# The readers below are for callers that CLEAR a stored location on "gone"
# (close; the exited-viewer respawn): for them only a well-formed rc-0 reply
# with an empty pane field and a server pid is absence — the measured answer of
# tmux 3.6a and 3.8 for a pane that does not exist. Anything else is "unknown".

_PANE_ID_RE = re.compile(r"%[0-9]+")
_WINDOW_ID_RE = re.compile(r"@[0-9]+")


def _strict_pane_read(pane_id: str, fields: list[str]
                      ) -> tuple[str, list[str]]:
    """``(verdict, values)`` for ``display-message -t <pane>`` over ``fields``.

    The format is ``#{pane_id}``, then ``fields``, then ``#{pid}``.

    * ``"present"`` — the pane answered with its own id; ``values`` are the
      ``fields`` in order;
    * ``"gone"`` — rc 0, exactly the expected field count, an empty pane field
      and a numeric server pid; ``values`` is empty;
    * ``"unknown"`` — anything else: unreachable, rc≠0, the wrong field count,
      an empty or non-numeric server pid, a different pane id.
    """
    fmt = "\t".join(["#{pane_id}", *fields, "#{pid}"])
    rc, out = run(["display-message", "-p", "-t", pane_id, fmt])
    if rc != 0:
        return "unknown", []
    line = out.split("\n", 1)[0]
    parts = line.split("\t")
    if len(parts) != len(fields) + 2:
        return "unknown", []
    found, server_pid = parts[0].strip(), parts[-1].strip()
    if not server_pid.isdigit():
        return "unknown", []
    if not found:
        return "gone", []
    if found != pane_id:
        return "unknown", []
    return "present", [p.strip() for p in parts[1:-1]] + [server_pid]


#: The facts :func:`probe_pane_strict` reads, in order.
STRICT_PROBE_KEYS = ("frozen", "dead", "window_id", "server_pid")


def probe_pane_strict(pane_id: str) -> tuple[str, dict[str, str] | None]:
    """:func:`probe_pane`'s question with a strict ``gone``.

    ``("present", facts)`` with ``pane_id`` / ``frozen`` / ``dead`` /
    ``window_id`` / ``server_pid``; ``("gone", None)`` only on positive
    evidence; ``("unknown", None)`` otherwise. For close (t2462_1), which clears
    the stored location on ``gone``. `probe_pane` itself is unchanged.
    """
    verdict, values = _strict_pane_read(
        pane_id, [f"#{{{FROZEN_OPTION}}}", "#{pane_dead}", "#{window_id}"])
    if verdict != "present":
        return verdict, None
    facts = dict(zip(STRICT_PROBE_KEYS, values))
    facts["pane_id"] = pane_id
    return "present", facts


def _pre_read_verdict(pane_id: str) -> tuple[str, str, str]:
    """``(verdict, pane_id, server_pid)`` before a ``require_dead`` dispatch.

    ``present`` / ``absent`` / ``unknown`` — :func:`_strict_pane_read`'s
    verdicts, ``gone`` spelled ``absent``. Used only by
    ``respawn_if_stamped(require_dead=True)``; :func:`_pre_read` and its
    callers are unchanged.
    """
    verdict, values = _strict_pane_read(pane_id, [])
    if verdict == "present":
        return "present", pane_id, values[-1]
    if verdict == "gone":
        return "absent", "", ""
    return "unknown", "", ""


# --- the instance-bound drop (t2528) ------------------------------------------
#
# An opt-in drop from a pick flow names the EXACT frozen instance the user
# approved: ``(record id, pane id, stand-in pid)`` — `frozen_sitrep.instance_of`.
# A record id alone is not that: a restore + re-freeze keeps it, and an in-place
# restore leaves the stored pane and stand-in pid behind while the pane now runs
# a live agent. These two helpers are the live-pane half of that check and the
# kill it licenses; the store half lives in `agent_freeze.drop_record`.

#: Prefix of the per-call, SERVER-scoped acknowledgement
#: :func:`kill_standin_acked`'s matched branch writes as its last command.
KILL_ACK_OPTION_PREFIX = "@aitask_kill_ack_"


def standin_identity(pane_id: str, record_id: str, pid: int
                     ) -> tuple[str, str]:
    """Is ``pane_id`` still the approved stand-in? ``(verdict, window_id)``.

    One strict read (:func:`_strict_pane_read`, whose ``gone`` is positive
    evidence only). ``"match"`` — present, stamped ``record_id``, running
    ``pid`` and not dead; ``window_id`` is the pane's window then, and empty
    otherwise. ``"mismatch"`` — verified gone, or present with any of those
    three facts different (a restore, a re-freeze, a recycled ``%N``).
    ``"unknown"`` — tmux unreachable or an unreadable answer: decide nothing.
    """
    verdict, values = _strict_pane_read(
        pane_id, [f"#{{{FROZEN_OPTION}}}", "#{pane_pid}", "#{pane_dead}",
                  "#{window_id}"])
    if verdict == "gone":
        return "mismatch", ""
    if verdict != "present" or len(values) != 5:
        return "unknown", ""
    stamp, pane_pid, dead, window_id, _server = values
    if not _WINDOW_ID_RE.fullmatch(window_id):
        return "unknown", ""
    if stamp != record_id or int_or_zero(pane_pid) != pid or dead != "0":
        return "mismatch", ""
    return "match", window_id


def kill_standin_acked(pane_id: str, *, record_id: str, pid: int,
                       window_id: str) -> tuple[str, str]:
    """Close the approved stand-in pane — and ONLY that pane. ``(verdict, why)``.

    For the instance-bound drop (t2528). It differs from :func:`kill_if_stamped`
    in the two ways that drop needs, and leaves that function untouched:

    * **Pane only.** It never issues ``kill-window`` and takes no window flag.
      Drop's window rule decides ``kill-window`` from a separate sibling count
      (:func:`other_real_agents`), and a pane joined to the window between that
      count and the dispatch keeps the viewer's stamp and pid — so the guard
      fires and the window takes the newcomer with it (reproduced on tmux
      3.8a). The window instead closes with its last pane, and a minimonitor
      left alone retires itself (`MiniMonitorApp._check_auto_close`).
    * **Positive evidence.** ``kill_if_stamped`` answers ``gone`` from its
      pre-read before dispatching anything, and a later "absent" cannot say
      the absence was ours or on the same server. Here the matched branch ends
      with ``set-option -s <ack> 1``: the LAST command, so — an ``if-shell``
      sequence stops at a failing command — the ack proves the condition
      matched AND the kill succeeded. It is server-scoped, so it survives the
      killed pane (a pane option cannot) and dies with a restarted server,
      which makes it the same-server evidence too. The option name carries a
      fresh token, so concurrent drops cannot read each other's ack.

    The condition binds the stamp, the stand-in pid and ``window_id`` (a viewer
    moved since the caller's read is not killed in its new window).

    Verdicts: ``"killed"`` (ack seen, and a strict read says the pane is
    gone), ``"not-fired"`` (no ack: the pane vanished first, a condition
    mismatch, or a server restart), ``"unverified"`` (ack seen but the pane
    still answers, or the after-read is unreadable), ``"unknown"`` (tmux
    unreachable). Only ``"killed"`` licenses deleting anything.

    Measured on tmux 3.8a (private server, t2528 spike): ``set-option -s @x``
    accepts a user option at server scope; the branch's trailing set-option
    runs after its ``kill-pane`` of the very target; ``show-options -sqv`` on
    an unset option is rc 0 and empty; an ``if-shell -t`` on a gone pane is
    rc 1 and runs nothing.
    """
    if not _PANE_ID_RE.fullmatch(pane_id):
        raise ValueError(f"not a tmux pane id: {pane_id!r}")
    if not _WINDOW_ID_RE.fullmatch(window_id):
        raise ValueError(f"not a tmux window id: {window_id!r}")
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
        raise ValueError(f"not a positive pid: {pid!r}")
    if not _PLAIN_NAME_RE.fullmatch(record_id):
        raise ValueError(f"not a record id: {record_id!r}")
    ack = f"{KILL_ACK_OPTION_PREFIX}{secrets.token_hex(8)}"
    condition = (f"#{{&&:#{{==:#{{{FROZEN_OPTION}}},{record_id}}},"
                 f"#{{&&:#{{==:#{{pane_pid}},{pid}}},"
                 f"#{{==:#{{window_id}},{window_id}}}}}}}")
    branch = f"kill-pane -t {pane_id} ; set-option -s {ack} 1"
    pause_at("kill_acked_dispatch")
    rc, _ = run(["if-shell", "-F", "-t", pane_id, condition, branch])
    if rc == TMUX_UNREACHABLE:
        return "unknown", "tmux unreachable"
    rc, out = run(["show-options", "-sqv", ack])
    if rc == TMUX_UNREACHABLE:
        return "unknown", "tmux unreachable"
    if rc != 0:
        return "unverified", "ack unreadable"
    if out.strip() != "1":
        return "not-fired", "no ack"
    run(["set-option", "-su", ack])          # best-effort; a leftover is inert
    after, _values = _strict_pane_read(pane_id, [])
    if after == "gone":
        return "killed", ""
    if after == "present":
        return "unverified", "pane still present"
    return "unverified", "after-read unknown"


# --- the last-pane keepalive (t2462_1) ----------------------------------------
#
# A viewer's `q` runs `close` as a detached `run-shell -b` job. When the panes
# close removes are the LAST panes on the server, the server exits (`exit-empty`)
# as soon as the last one goes, and takes the job with it — before it can verify
# the kill and save the record (measured on tmux 3.8). So close holds the server
# up with a short-lived session of its own for exactly that stretch.
#
# `drop` (t2495) has the same exposure — the viewer's `k` and the monitors' drop
# run it detached too — and holds its own keepalive (``verb="drop"``). Drop takes
# one UNCONDITIONALLY: a "would this empty the server?" snapshot cannot see a
# second drop running beside it (leases are per record), so two drops of the
# server's last two windows would each see the other's window and both skip it.

#: Session option carrying the keepalive's per-close token.
KEEPALIVE_OPTION = "@aitask_close_keepalive"

#: How long the keepalive's own process lives. It is removed long before this
#: by `keepalive_stop`; the lifetime only bounds a close that died first.
KEEPALIVE_SECS = 120

_PLAIN_NAME_RE = re.compile(r"[A-Za-z0-9_]+")


class KeepaliveError(Exception):
    """The keepalive could not be created and verified; ``why`` says where."""

    def __init__(self, why: str) -> None:
        super().__init__(why)
        self.why = why


class Keepalive:
    """A held keepalive session: its ids, its name and its token."""

    def __init__(self, session_id: str, pane_id: str, name: str,
                 token: str) -> None:
        self.session_id = session_id
        self.pane_id = pane_id
        self.name = name
        self.token = token

    def __repr__(self) -> str:   # pragma: no cover - debugging aid
        return (f"Keepalive({self.session_id!r}, {self.pane_id!r}, "
                f"{self.name!r})")


def keepalive_secs() -> int:
    """:data:`KEEPALIVE_SECS`, or ``AITASKS_CLOSE_KEEPALIVE_SECS`` under test mode.

    The name predates drop's keepalive (t2495); it governs both verbs."""
    if test_mode():
        raw = os.environ.get("AITASKS_CLOSE_KEEPALIVE_SECS", "")
        if raw.isdigit() and int(raw) > 0:
            return int(raw)
    return KEEPALIVE_SECS


def keepalive_disabled() -> bool:
    """The test-only pre-fix control: ``AITASKS_CLOSE_NO_KEEPALIVE=1``.

    The name predates drop's keepalive (t2495); it disables both verbs'."""
    return test_mode() and os.environ.get("AITASKS_CLOSE_NO_KEEPALIVE") == "1"


def keepalive_needed(target: str, *, include_target: bool) -> bool | None:
    """Would removing ``target`` and the helpers bound to it empty the server?

    One whole-server ``list-panes -a`` in `helper_panes.bound_helper_sweep_format`
    — the very listing ``kill_bound_helpers`` parses — validated IN FULL: any
    rc≠0, or any row of the wrong arity or with a malformed id or pid, is
    ``None`` (unverified), never a skipped row.

    The target's own row is then removed before the listing reaches
    `helper_panes.helpers_bound_to`, which deliberately answers ``[]`` while the
    target is still listed (its sweep runs after the kill, and a listed target
    means the kill did not take). ``include_target`` says which side of the kill
    this is: True before the viewer kill (its row must be there), False on
    close's ``already_gone`` path (it must not be). Either mismatch is ``None``.

    True iff every other pane on the server is a helper bound to ``target``.
    """
    if not _PANE_ID_RE.fullmatch(target or ""):
        return None
    fmt = helper_panes.bound_helper_sweep_format(FROZEN_OPTION)
    arity = len(fmt.split("\t"))
    rc, out = run(["list-panes", "-a", "-F", fmt])
    if rc != 0:
        return None
    lines = out.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    rest: list[str] = []
    seen_target = 0
    by_pane: dict[str, str] = {}
    for line in lines:
        parts = line.split("\t")
        if len(parts) != arity:
            return None
        pane, pane_pid, server_pid = (p.strip() for p in parts[:3])
        # An empty pane pid is a DEAD pane (real tmux renders it empty). It is
        # never a helper (`helpers_bound_to` skips it), so it stays, and keeps
        # the server up — the conservative reading.
        if not (_PANE_ID_RE.fullmatch(pane)
                and (pane_pid.isdigit() or not pane_pid)
                and server_pid.isdigit()):
            return None
        # A window linked into several sessions lists each of its panes once
        # per link: the same physical pane, an IDENTICAL row. Count it once;
        # two different rows for one pane id are inconsistent → unverified.
        if pane in by_pane:
            if by_pane[pane] != line:
                return None
            continue
        by_pane[pane] = line
        if pane == target:
            seen_target += 1
        else:
            rest.append(line)
    if seen_target != (1 if include_target else 0):
        return None
    bound = {c.pane_id for c in helper_panes.helpers_bound_to(
        "\n".join(rest), target)}
    return all(line.split("\t")[0].strip() in bound for line in rest)


#: The coordinators that hold a keepalive; the verb names the session.
KEEPALIVE_VERBS = ("close", "drop")


def keepalive_start(record_id: str, nonce: str, *,
                    verb: str = "close") -> Keepalive:
    """Create, configure and verify a keepalive session. Raises :class:`KeepaliveError`.

    Creation and every local setting travel in ONE tmux command queue. With an
    inherited ``destroy-unattached on`` a detached session is reaped before a
    second, separate call can reach it (measured on tmux 3.8), so the local
    ``destroy-unattached off`` and ``remain-on-exit off`` must land in the same
    queue. They are addressed to the fresh session's exact name, unique per
    record and lease; a duplicate name fails ``new-session``, which aborts the
    rest of the queue. ``remain-on-exit off`` is what makes the keepalive
    self-limiting: when its ``sleep`` ends the pane, and so the session, goes.

    The read-backs are separate calls by the ids the ``-P`` line returned.

    ``verb`` (one of :data:`KEEPALIVE_VERBS`) only names the session —
    ``_ait_<verb>_<record>_<nonce8>`` — so a listing says which coordinator
    holds it (t2495).
    """
    if verb not in KEEPALIVE_VERBS:
        raise KeepaliveError("setup:verb")
    name = f"_ait_{verb}_{record_id}_{nonce[:8]}"
    if not _PLAIN_NAME_RE.fullmatch(name):
        raise KeepaliveError("setup:name")
    token = secrets.token_hex(8)
    target = session_target(name) + ":"
    rc, out = run([
        "new-session", "-d", "-P", "-F", "#{session_id}\t#{pane_id}",
        "-s", name, "-c", "/", f"sleep {keepalive_secs()}",
        ";", "set-option", "-t", target, "destroy-unattached", "off",
        ";", "set-option", "-p", "-t", target, "remain-on-exit", "off",
        ";", "set-option", "-t", target, KEEPALIVE_OPTION, token,
        ";", "set-hook", "-t", target, "client-session-changed",
        session_bounce_hook(name),
    ])
    parts = out.split("\n", 1)[0].split("\t")
    session_id = parts[0].strip() if len(parts) == 2 else ""
    pane_id = parts[1].strip() if len(parts) == 2 else ""
    ids_ok = bool(re.fullmatch(r"\$[0-9]+", session_id)
                  and _PANE_ID_RE.fullmatch(pane_id))
    keep = Keepalive(session_id, pane_id, name, token)
    if rc != 0 or not ids_ok:
        if ids_ok:
            _keepalive_teardown(keep)
        raise KeepaliveError(f"setup:create rc={rc}")

    checks = (
        (["show-options", "-qv", "-t", f"{session_id}:", KEEPALIVE_OPTION],
         token, "marker"),
        (["show-options", "-pqv", "-t", pane_id, "remain-on-exit"],
         "off", "remain-on-exit"),
        (["show-options", "-qv", "-t", f"{session_id}:", "destroy-unattached"],
         "off", "destroy-unattached"),
        (["display-message", "-p", "-t", pane_id, "#{session_id}"],
         session_id, "session"),
    )
    for argv, want, what in checks:
        rc, out = run(argv)
        if rc != 0 or out.split("\n", 1)[0].strip() != want:
            _keepalive_teardown(keep)
            raise KeepaliveError(f"setup:{what}")
    return keep


def _keepalive_teardown(keep: Keepalive) -> None:
    """Remove a keepalive whose setup failed, guarded on its unique name."""
    run(["if-shell", "-F", "-t", keep.pane_id,
         f"#{{==:#{{session_name}},{keep.name}}}",
         f"kill-pane -t {keep.pane_id}"])


def keepalive_stop(keep: Keepalive | None) -> None:
    """Remove a held keepalive. Best effort; never raises.

    ONE guarded dispatch: the pane is killed only while its session still
    carries this coordinator's token, so nothing that is not this keepalive is ever
    removed. Killing its only pane ends the session; if it was the server's
    last, the server exits — which is why the caller does this LAST.
    """
    if keep is None:
        return
    try:
        run(["if-shell", "-F", "-t", keep.pane_id,
             f"#{{==:#{{{KEEPALIVE_OPTION}}},{keep.token}}}",
             f"kill-pane -t {keep.pane_id}"])
    except Exception:  # noqa: BLE001 - the close's verdict is already decided
        pass


# --- the window's managed minimonitor (t2462_1) --------------------------------

#: Per-row facts of a window listing for close: the frozen-aware occupancy
#: fields, then window id, member count and server pid, and the start command
#: LAST (it is free text).
_WINDOW_ROW_FORMAT = "\t".join([
    FROZEN_AWARE_PANE_FORMAT, "#{window_id}", "#{window_panes}", "#{pid}",
    "#{pane_start_command}",
])
_FROZEN_AWARE_FIELDS = len(FROZEN_AWARE_PANE_FORMAT.split("\t"))
_MONITOR_KIND_FIELD = 3     # FROZEN_AWARE_PANE_FORMAT's `@aitask_monitor_kind`


class _WindowRow:
    def __init__(self, line: str, parts: list[str]) -> None:
        n = _FROZEN_AWARE_FIELDS
        self.aware = "\t".join(parts[:n])
        self.pane_id = parts[0].strip()
        self.pane_pid = parts[1].strip()
        self.marker = parts[_MONITOR_KIND_FIELD].strip()
        self.frozen = parts[4].strip()
        self.dead = parts[5].strip() == "1"
        self.window_id = parts[n].strip()
        self.window_panes = parts[n + 1].strip()
        self.server_pid = parts[n + 2].strip()
        self.start_command = "\t".join(parts[n + 3:]).strip()


def _window_rows(target: str) -> list[_WindowRow] | None:
    """One window's rows, validated in full; None for any inconclusive answer."""
    rc, out = run(["list-panes", "-t", target, "-F", _WINDOW_ROW_FORMAT])
    if rc != 0:
        return None
    lines = out.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    rows = []
    for line in lines:
        parts = line.split("\t")
        if len(parts) < _FROZEN_AWARE_FIELDS + 4:
            return None
        row = _WindowRow(line, parts)
        # A DEAD pane (`remain-on-exit`) renders `#{pane_pid}` EMPTY on real
        # tmux (measured, 3.8) — an exited viewer is exactly that row, so an
        # empty pid is well-formed there and nowhere else.
        pid_ok = row.pane_pid.isdigit() or (row.dead and not row.pane_pid)
        if not (_PANE_ID_RE.fullmatch(row.pane_id) and pid_ok
                and _WINDOW_ID_RE.fullmatch(row.window_id)
                and row.window_panes.isdigit() and row.server_pid.isdigit()):
            return None
        rows.append(row)
    if not rows:
        return None
    first = rows[0]
    if any(r.window_id != first.window_id or r.server_pid != first.server_pid
           or r.window_panes != str(len(rows)) for r in rows):
        return None
    return rows


class WindowSnapshot:
    """A verified anchor: the stamped viewer, its window and server."""

    def __init__(self, anchor: str, stamp: str, window_id: str,
                 server_pid: str) -> None:
        self.anchor = anchor
        self.stamp = stamp
        self.window_id = window_id
        self.server_pid = server_pid


def window_snapshot(anchor: str, *, expect_stamp: str
                    ) -> tuple[str, "WindowSnapshot | str"]:
    """``("ok", WindowSnapshot)`` or ``("unknown", why)``. Fails closed.

    ``unknown`` when the window cannot be listed or a row is malformed, when the
    anchor is not in its own window's listing, or when it does not carry
    ``expect_stamp`` (a recycled or moved ``%N`` carries no matching stamp).
    """
    rows = _window_rows(anchor)
    if rows is None:
        return "unknown", "listing"
    me = next((r for r in rows if r.pane_id == anchor), None)
    if me is None:
        return "unknown", "anchor_missing"
    if me.frozen != expect_stamp:
        return "unknown", "anchor_unstamped"
    return "ok", WindowSnapshot(anchor, expect_stamp, me.window_id,
                                me.server_pid)


def _is_managed_minimonitor(row: _WindowRow, start_command: str) -> bool:
    from monitor_marker import monitor_marker_alive, parse_monitor_marker
    if row.dead or row.start_command != start_command:
        return False
    if not row.marker:
        return True     # booting: split, not yet stamped by its app
    parsed = parse_monitor_marker(row.marker)
    return (parsed is not None and parsed[0] == "minimonitor"
            and monitor_marker_alive(row.marker))


def close_minimonitor(snap: WindowSnapshot, *, exclude: set[str]
                      ) -> tuple[str, str]:
    """Remove the managed minimonitor of ``snap``'s window. ``(verdict, pane)``.

    Definitive verdicts: ``closed`` (dispatched, and the strict after-read
    proves the pane absent), ``none`` (a successful fresh listing holds no
    managed minimonitor), ``kept:other_agents`` (another real occupant keeps the
    window, so its minimonitor stays). Everything else is inconclusive and the
    caller must not go on: ``unknown:listing`` / ``unknown:server_changed`` /
    ``unknown:viewer_moved`` / ``unknown:after_read`` /
    ``present:window_changed`` / ``present:identity_changed``.

    The candidate comes from a FRESH listing of the window by id; the snapshot
    supplies only the verified anchor, the window id and the server pid. A
    candidate is the framework's own companion: start command exactly
    ``ait minimonitor``, alive, and either a live ``minimonitor`` marker or no
    marker yet (still booting). A ``monitor``-kind marker, a hand-started
    minimonitor in a shell or a stale marker is never one.

    The kill is ONE guarded dispatch that re-checks, at dispatch time, the
    server, the window, its member count, the pane's process, start command and
    marker. Residual: a pane joining while another leaves at the same instant
    keeps the member count equal.
    """
    from agent_launch_utils import _COMPANION_START_COMMAND

    rows = _window_rows(snap.window_id)
    if rows is None:
        return "unknown:listing", ""
    if rows[0].server_pid != snap.server_pid:
        return "unknown:server_changed", ""
    if not any(r.pane_id == snap.anchor and r.frozen == snap.stamp
               for r in rows):
        return "unknown:viewer_moved", ""
    others = [r for r in rows if r.pane_id not in exclude]
    candidates = [r for r in others
                  if _is_managed_minimonitor(r, _COMPANION_START_COMMAND)]
    # The candidates are companions by their own launch command; the rest go
    # through the one occupancy rule (`classify_window_panes`), so a booting
    # companion whose process the cmdline rung cannot yet recognise is not
    # miscounted as a real agent.
    cand_ids = {r.pane_id for r in candidates}
    rest = [r for r in others if r.pane_id not in cand_ids]
    # `classify_window_panes` skips a row whose pid does not parse, and a DEAD
    # pane's pid is empty: another dead pane here (an exited viewer of another
    # record, say) would vanish from the count. Keep the window for it.
    if any(r.dead for r in rest):
        return "kept:other_agents", ""
    panes = classify_window_panes("\n".join(r.aware for r in rest) + "\n")
    if count_other_real_agents(
            [(wp.pane_id, wp.is_helper) for wp in panes], "") > 0:
        return "kept:other_agents", ""
    if not candidates:
        return "none", ""
    count = str(len(rows))
    verdict = "closed"
    for cand in candidates:
        cond = helper_panes.all_of([
            f"#{{==:#{{pid}},{snap.server_pid}}}",
            f"#{{==:#{{window_id}},{snap.window_id}}}",
            f"#{{==:#{{window_panes}},{count}}}",
            f"#{{==:#{{pane_pid}},{cand.pane_pid}}}",
            f"#{{==:#{{pane_start_command}},{_COMPANION_START_COMMAND}}}",
            f"#{{==:#{{@aitask_monitor_kind}},{cand.marker}}}",
        ])
        pause_at("minimonitor_dispatch")
        run(["if-shell", "-F", "-t", cand.pane_id, cond,
             f"kill-pane -t {cand.pane_id}"])
        after, values = _strict_pane_read(
            cand.pane_id,
            ["#{window_id}", "#{window_panes}", "#{pane_pid}",
             "#{@aitask_monitor_kind}"])
        if after == "gone":
            # Verified absent: the window now holds one pane fewer, and the
            # NEXT candidate's guard must expect exactly that.
            count = str(int(count) - 1)
            continue
        if after == "unknown":
            return "unknown:after_read", cand.pane_id
        window_id, panes_now, pane_pid, marker, _server = values
        same = (window_id == snap.window_id and pane_pid == cand.pane_pid
                and marker == cand.marker)
        if same and panes_now != count:
            return "present:window_changed", cand.pane_id
        return "present:identity_changed", cand.pane_id
    return verdict, candidates[0].pane_id


# --- the exited-viewer respawn core (t2462_1) ----------------------------------


class Outcome:
    """What :func:`respawn_standin_in_place` did. ``kind`` is one of
    ``moved`` / ``respawned`` / ``pane_live`` / ``pane_gone`` /
    ``respawn_failed`` / ``unknown`` / ``store_failed`` / ``bad_command``."""

    def __init__(self, kind: str, pane: str = "", pid: int = 0,
                 detail: str = "") -> None:
        self.kind = kind
        self.pane = pane
        self.pid = pid
        self.detail = detail

    def __repr__(self) -> str:   # pragma: no cover - debugging aid
        return f"Outcome({self.kind!r}, {self.pane!r}, {self.pid}, {self.detail!r})"


def respawn_standin_in_place(pane_id: str, record_id: str, nonce: str, *,
                             require_dead: bool, command_for) -> Outcome:
    """Respawn a frozen record's stand-in into ``pane_id`` and record it.

    The caller holds the lease (``nonce``). ``command_for(record_id)`` builds
    the stand-in command (``agent_sessions.standin_command``; passed in because
    this module does not import `agent_sessions`) and may raise ``ValueError``.

    ``require_dead`` (keyword, no default) is True only for RECOVERING an
    exited viewer — reconcile's `frozen` row and `reopen` of an exited viewer.
    Then, before any tmux call, the record is re-read UNDER THE LEASE: it must
    still be `frozen` and still track ``pane_id``, else ``moved`` (an
    unreadable re-read is ``unknown``). Nobody can move it between that read and
    the write, because every verb that could needs this lease. The dispatch then
    requires the pane to still be dead (:func:`respawn_if_stamped`), and every
    outcome that commits nothing releases the lease.

    ``require_dead=False`` is the freeze-completion and rollback path: no
    re-read, the old stamp-only dispatch, and no lease release — byte-identical
    to what `agent_freeze._respawn_standin` always did.

    Outcomes: ``moved``; ``respawned`` (fired, ``standin-respawned`` committed);
    ``pane_live`` (no write); ``pane_gone`` (verified absent, the gone-pane pair
    committed); ``respawn_failed`` (no write); ``unknown`` (``detail`` is
    ``reread`` / ``before_dispatch`` / ``after_dispatch``; no write, location
    kept); ``store_failed`` (fired, the write failed); ``bad_command``.
    """
    def _release() -> None:
        if require_dead:
            store("lease-release", record_id, "--nonce", nonce)

    if require_dead:
        rec = store_show(record_id)
        if not rec:
            _release()
            return Outcome("unknown", detail="reread")
        if rec.get("state") != "frozen" or rec.get("pane_id", "") != pane_id:
            _release()
            return Outcome("moved")
    try:
        command = command_for(record_id)
    except ValueError as exc:
        _release()
        return Outcome("bad_command", detail=str(exc))
    pause_at("respawn_in_place")
    sent: dict = {}
    fired, new_pane, new_pid, why = respawn_if_stamped(
        pane_id, command, option=FROZEN_OPTION, expect=record_id,
        unset=STANDIN_READY_OPTION, dispatched=sent,
        **({"require_dead": True} if require_dead else {}))
    if not fired:
        if why == "respawn-failed":
            _release()
            return Outcome("respawn_failed")
        if why == "pane-live":
            _release()
            return Outcome("pane_live")
        if why == "unknown":
            _release()
            return Outcome("unknown", detail=("after_dispatch" if sent
                                              else "before_dispatch"))
        new_pane, new_pid = "", 0
    rc, out = store("standin-respawned", record_id, "--nonce", nonce,
                    "--pane", new_pane, "--pane-pid", str(new_pid))
    if rc != 0:
        if fired:
            _release()
            return Outcome("store_failed", new_pane, new_pid, out)
        _release()
        return Outcome("store_failed", detail=out)
    if fired:
        return Outcome("respawned", new_pane, new_pid)
    return Outcome("pane_gone")
