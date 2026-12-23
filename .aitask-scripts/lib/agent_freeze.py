#!/usr/bin/env python3
"""Freeze engine for frozen code agents (t1705_4).

Turns a live code-agent pane into a **frozen stand-in**: capture its scrollback,
stamp the pane, drive the store's lease-owned states, and `respawn-pane -k` the
agent's own pane into the stand-in viewer command — while the companion
minimonitor and the window survive.

Three entry points, all reachable through `aitask_frozen.sh`:

* :func:`freeze_pane`  — one pane, the §C transaction below;
* :func:`freeze_all`   — every agent-facing pane on every aitasks tmux session;
* :func:`reconcile`    — the §C repair table, run from the monitor maintenance
  pass and by hand (`aitask_frozen.sh reconcile`); neither freeze nor restore
  calls it.

Two hard boundaries, both load-bearing, are **enforced in
`lib/agent_frozen_ops.py`** — the module this engine shares with the restore
coordinator (`lib/agent_restore.py`, t1705_5) so the two cannot fork the store's
wire protocol (t1738):

1. **Every tmux call goes through `TmuxClient`** (`lib/tmux_exec.py`), the
   sanctioned gateway, reached here as `frozen_ops.run(...)`.
   `tests/test_no_raw_tmux.sh` enforces it.
2. **Every store WRITE goes through the shell wrapper**
   (`aitask_agent_sessions.sh`), never by importing `agent_sessions`' mutators.
   The wrapper is the store's sole writer because it holds the mutex around the
   read-modify-write; importing the transition functions here would write
   unlocked and lose updates. Reads (`show` / `list`) go through the same
   wrapper for one parsing path, even though they take no lock.

The shared helpers are called **through the module** (`frozen_ops.store(...)`,
never `from agent_frozen_ops import store`): the tests swap
`agent_frozen_ops.store` and `agent_frozen_ops._TMUX` in place, and an
import-time alias would bind the original object and miss the swap. See that
module's docstring for the full seam rule.

THE STAND-IN VIEWER is `ait frozenagent --record <id>` (t1705_6), which is what
`standin_command()` names; `AITASKS_FROZEN_STANDIN_CMD` remains a test seam for
suites that want a harmless process instead. Reconcile still treats "stamped, no
ready mark, no known pid" as **indeterminate** rather than as failure: a viewer
that boots slowly looks exactly like one that never will, and only positive
evidence (`@aitask_standin_ready`, or a pid match) distinguishes them.

Test seams, honoured **only** under ``AITASKS_TEST_MODE=1``. They are built from
`agent_frozen_ops`' shared factory, so the restore coordinator's
``AITASKS_RESTORE_FAIL_AT`` cannot fire in this engine and vice versa:

* ``AITASKS_FREEZE_FAIL_AT=capture|begin|stamp|respawn|commit`` — raise at that
  stage so the rollback branch can be exercised
  (`frozen_ops.make_fail_at`, bound below as ``_fail_at``);
* ``AITASKS_FROZEN_PAUSE_AT=<stage>`` — ``SIGSTOP`` this process at that stage,
  so a test can run a concurrent ``reconcile`` against a held lease and then
  ``SIGCONT``;
* ``AITASKS_STALE_OP_GRACE`` (in ``lib/agent_sessions.py``) — shorten the lease
  grace so takeover races finish in seconds.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

_LIB_DIR = Path(__file__).resolve().parent
_SCRIPTS_DIR = _LIB_DIR.parent
for _p in (str(_SCRIPTS_DIR), str(_LIB_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import agent_frozen_ops as frozen_ops  # noqa: E402
import agent_sessions  # noqa: E402
from monitor.monitor_core import task_ref_from_window_name  # noqa: E402
# Re-exported names only — never swapped, so an import alias is safe. Every
# shared FUNCTION is called as `frozen_ops.<name>(...)` instead (seam rule).
from agent_frozen_ops import (  # noqa: E402,F401
    EXIT_HARVEST_REQUIRED,
    EXIT_LEASE_HELD,
    EXIT_LOCK_BUSY,
    EXIT_NONCE_MISMATCH,
    EXIT_SESSION_MISMATCH,
    EXIT_TRANSITION_REFUSED,
    SESSIONS_SH,
    StageFailure as _StageFailure,
)
from agent_launch_utils import (  # noqa: E402
    discover_aitasks_sessions,
    tmux_session_scope_target,
)
from config_utils import load_yaml_config  # noqa: E402
from tmux_exec import tmux_os_path  # noqa: E402  (policy 5: tmux path -> OS path)
from ansi_strip import strip_ansi  # noqa: E402
from helper_panes import kill_bound_helpers  # noqa: E402
from session_pane_options import (  # noqa: E402
    AGENT_SESSION_OPTION,
    FROZEN_OPTION,
    RECORD_OPTION,
    STANDIN_READY_OPTION,
)
from monitor.monitor_core import PaneCategory, TmuxMonitor  # noqa: E402

#: This engine's failure-injection seam, bound to its own environment variable
#: so the restore coordinator's `AITASKS_RESTORE_FAIL_AT` cannot fire here.
_fail_at = frozen_ops.make_fail_at("AITASKS_FREEZE_FAIL_AT")

#: `drop`'s own failure seam, bound to its own variable so a test injecting into
#: the freeze transaction cannot trip the drop protocol (the two run in the same
#: process during a freeze-then-drop sequence).
_drop_fail_at = frozen_ops.make_fail_at("AITASKS_DROP_FAIL_AT")

#: `drop`'s stages, in order. Named so the seams and the wire lines agree on one
#: vocabulary, exactly as :data:`STAGES` does for freeze.
DROP_STAGES = ("claim", "preflight", "kill", "verify", "store")

#: `close`'s own failure seam and stages (t2462_1), in execution order: the
#: window's minimonitor goes BEFORE the viewer, so every crash point is a state
#: a retry repairs (see `close_record`).
_close_fail_at = frozen_ops.make_fail_at("AITASKS_CLOSE_FAIL_AT")
CLOSE_STAGES = ("claim", "preflight", "minimonitor", "kill", "store")

#: The minimonitor verdicts after which close may remove the viewer. Anything
#: else is uncertain, and the viewer then stays so a retry starts from a
#: verified anchor.
_CLOSE_MINIMONITOR_OK = ("closed", "none", "kept:other_agents")

#: Default scrollback cap. Overridden by `frozen.capture_max_lines` in the
#: project's `aitasks/metadata/project_config.yaml`; the shipped config has no
#: `frozen:` section, so this default is the normal path.
DEFAULT_CAPTURE_MAX_LINES = 50000

# The restore ack grace lives in `agent_frozen_ops` (t1705_5, amendment B6), not
# here: the restore COORDINATOR needs it too, and hosting it in this module would
# make the coordinator import the repair engine for one accessor — the one-way
# dependency arrow the shared module exists to protect. Read it as
# `frozen_ops.restore_ack_grace()`.

#: `reconcile`'s own list-panes format. Deliberately NOT `_LIST_PANES_FORMAT`:
#: reconcile must observe EVERY pane of a window — companions, stand-ins and
#: dead panes included — to emit complete `PANE` observation rows, whereas
#: `_LIST_PANES_FORMAT` feeds an agent-facing view that filters helpers out.
#: The two passes have opposite requirements; do not unify them.
_RECONCILE_FORMAT = "\t".join([
    "#{session_name}", "#{window_name}", "#{pane_id}", "#{pane_pid}",
    "#{pane_dead}", "#{pane_current_path}",
    f"#{{{FROZEN_OPTION}}}", f"#{{{STANDIN_READY_OPTION}}}",
    f"#{{{RECORD_OPTION}}}",
])
_RECONCILE_ARITY = 9

#: Stages of the §C freeze transaction, in order. Named so the fail/pause seams
#: and the `FREEZE_FAILED:<stage>` wire line agree on one vocabulary.
STAGES = ("resolve", "capture", "begin", "stamp", "respawn", "commit")


@dataclass
class FreezeResult:
    """One pane's outcome. ``line`` is the wire line callers print."""

    record_id: str
    ok: bool
    stage: str
    line: str


# --- capture ----------------------------------------------------------------


def capture_max_lines(root: str | os.PathLike | None = None) -> int:
    """`frozen.capture_max_lines` from the project config, else the default.

    Read with the real YAML parser (`config_utils.load_yaml_config`), never
    hand-parsed. A missing file, a missing section, or a non-positive value all
    resolve to :data:`DEFAULT_CAPTURE_MAX_LINES` — a cap of 0 would capture
    nothing and silently make every freeze lossy.
    """
    base = Path(root) if root else Path.cwd()
    cfg_path = base / "aitasks" / "metadata" / "project_config.yaml"
    try:
        cfg = load_yaml_config(cfg_path, {})
    except Exception:
        # Broad on purpose: this runs mid-freeze, and a malformed or unreadable
        # project config must degrade to the default cap rather than abort a
        # transaction that is about to respawn the user's agent pane.
        return DEFAULT_CAPTURE_MAX_LINES
    section = cfg.get("frozen") if isinstance(cfg, dict) else None
    if not isinstance(section, dict):
        return DEFAULT_CAPTURE_MAX_LINES
    try:
        value = int(section.get("capture_max_lines", DEFAULT_CAPTURE_MAX_LINES))
    except (TypeError, ValueError):
        return DEFAULT_CAPTURE_MAX_LINES
    return value if value > 0 else DEFAULT_CAPTURE_MAX_LINES


def _capture(pane_id: str, record_id: str, cap: int) -> tuple[str, str, int]:
    """Capture the pane's scrollback. Returns ``(ansi_path, txt_path, lines)``.

    ``-e`` keeps escape sequences (the viewer replays colour), ``-J`` rejoins
    wrapped lines, ``-S -<cap>`` starts ``cap`` lines back in history. The
    stripped ``.txt`` sibling is what greps and diffs read.

    Both files are written 0600 inside the 0700 per-record directory: a capture
    is a verbatim transcript of someone's coding session, including whatever
    secrets scrolled past.
    """
    rc, out = frozen_ops.run(
        ["capture-pane", "-p", "-e", "-J", "-t", pane_id, "-S", f"-{cap}"],
        timeout=30.0,
    )
    if rc != 0:
        raise OSError(f"capture-pane failed for {pane_id}")
    directory = agent_sessions.ensure_capture_dir(record_id)
    ansi_path = directory / "capture.ansi"
    txt_path = directory / "capture.txt"
    _write_private(ansi_path, out)
    _write_private(txt_path, strip_ansi(out))
    # tmux ends the buffer with a newline; count real lines, not the split's
    # trailing empty element.
    return str(ansi_path), str(txt_path), len(out.splitlines())


def _write_private(path: Path, text: str) -> None:
    """Write 0600. The mode is set explicitly — `open` is masked by the umask."""
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
    except Exception:
        raise
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


# --- record resolution ------------------------------------------------------


def _walk_up_to_project(path: str) -> str:
    """Nearest ancestor of ``path`` holding `aitasks/metadata/project_config.yaml`.

    Falls back to the realpath of ``path`` itself: an `upsert` still needs a
    root, and a wrong-but-stable root produces a record that reconcile can find
    and purge, whereas no root at all loses the agent entirely.
    """
    # ``path`` is a tmux ``#{pane_current_path}`` read: into the OS
    # representation before the filesystem walk (identity on a UTF-8 host;
    # tmux_gateway.md policy 5, t2236).
    path = tmux_os_path(path) if path else path
    try:
        current = Path(os.path.realpath(path or os.getcwd()))
    except OSError:
        return os.path.realpath(os.getcwd())
    for candidate in [current, *current.parents]:
        if (candidate / "aitasks" / "metadata" / "project_config.yaml").is_file():
            return str(candidate)
    return str(current)


#: The canonical cli-id -> agent-string resolver. The models JSON is never
#: parsed here (encapsulation rule); this script owns that lookup.
_RESOLVE_AGENT_SH = _SCRIPTS_DIR / "aitask_resolve_detected_agent.sh"

#: Misses that are positive evidence the pane's process is NOT running the
#: recorded codex session. `MISS_NO_PROCESS` is deliberately absent: it means
#: the process could not be inspected at all (no `/proc` and no `ps`/`lsof`
#: answer), which is absence of evidence and must never clear a stored id.
#:
#: `MISS_NO_MATCH` belongs here because a RESUMED codex opens its rollout at
#: launch, before any turn (measured, codex 0.154 -- t1804). So "codex process,
#: no rollout open" cannot be a restored agent still holding the recorded
#: conversation; a never-turned FRESH agent has no recorded id to lose either.
#:
#: It stays here for a codex TUI routed through the shared app-server daemon,
#: which holds no rollout itself (t2046). Since t2047 the hook records nothing
#: for such an agent, so an id on its record is stale or came from the
#: pre-t2047 hook, which reported the daemon's STARTING pane for every routed
#: session. The daemon holds every routed pane's rollout, so its fds cannot
#: attribute a conversation to one pane either. Such an agent is re-picked.
_CODEX_DISPROVING_MISSES = (
    agent_sessions.MISS_NO_MATCH,
    agent_sessions.MISS_AMBIGUOUS,
    agent_sessions.MISS_NOT_CODEX,
)

#: The subset that also proves the process IS codex, so its open fds disprove
#: any session id for the pane, the hook's pane stamp included. `MISS_NOT_CODEX`
#: is absent: it disproves only a stored CODEX id, and the pane may be running
#: another agent whose hook-stamped id is valid.
_CODEX_FD_DISPROOFS = (
    agent_sessions.MISS_NO_MATCH,
    agent_sessions.MISS_AMBIGUOUS,
)


def _codex_agent_string(cli_id: str, root: str) -> str:
    """``codex/<model>`` for a live codex process's ``-m`` value, else ``""``.

    Identity is NOT decided here -- `agent_sessions.codex_session_for_pid` has
    already proved the process is codex; this only names its model.

    Why the capture is gated on it: a record's `agent_string` is what
    `agent_restore.build_resume_argv` resolves the binary from, and with a blank
    one it falls back to the project's `raw` default -- `claudecode/*` in the
    shipped config. Recording a codex session id WITHOUT the agent string would
    therefore turn today's clean `no_session` refusal into
    `claude --resume <codex-uuid>`: a restore that kills the stand-in and then
    fails.

    Only an exact ``AGENT_STRING:`` match counts. ``AGENT_STRING_FALLBACK:``
    means the cli id is absent from `models_codex.json`; the reserved
    ``unregistered_*`` name it echoes names no registered model, so a restore
    could not resolve a real model id from it.
    """
    return _resolve_cli_model("codex", cli_id, root)


def _resolve_cli_model(agent: str, cli_id: str, root: str) -> str:
    """``<agent>/<model>`` for a live process's model id, else ``""``.

    Only an exact ``AGENT_STRING:`` match whose kind is ``agent`` counts; see
    :func:`_codex_agent_string` for why a fallback is refused.
    """
    if not agent or not cli_id:
        return ""
    env = {name: value for name, value in os.environ.items() if name != "TASK_DIR"}
    try:
        proc = subprocess.run(
            [str(_RESOLVE_AGENT_SH), "--agent", agent, "--cli-id", cli_id],
            capture_output=True, text=True, timeout=15, cwd=root, env=env,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    if proc.returncode != 0:
        return ""
    value = ""
    for line in (proc.stdout or "").splitlines():
        if line.startswith("AGENT_STRING:"):
            value = line.split(":", 1)[1].strip()
            break
    return value if agent_sessions.agent_kind_of(value) == agent else ""


def _recover_agent_string(pane_pid: str, root: str) -> str:
    """The live agent's agent string, from the only evidence left, else ``""``.

    t1850: TUI launches used to start agents without `AITASK_AGENT_STRING`, so
    their records carry a blank string, and once the process is killed it can
    never be learned again. In order:

    1. `AITASK_AGENT_STRING` in the process's environ, when well-formed and not
       contradicted by argv0 (a launch through the fixed path carries it);
    2. argv0's agent kind plus its `--model`, resolved via the models JSON;
    3. nothing. A launch that named no model gives no evidence of which one ran.
    """
    pid = frozen_ops.int_or_zero(pane_pid)
    if pid <= 0:
        return ""
    kind, cli_id = agent_sessions.process_model_evidence(pid)
    from_env = agent_sessions.process_environ_value(
        pid, "AITASK_AGENT_STRING") or ""
    env_kind = agent_sessions.agent_kind_of(from_env)
    if env_kind and (not kind or env_kind == kind):
        return from_env
    return _resolve_cli_model(kind, cli_id, root)


def _backfill_agent_string(
    record_id: str, facts: dict[str, str], root: str
) -> None:
    """Best-effort: fill a still-blank record's agent string from the live agent.

    Kept SEPARATE from the codex conversation capture on purpose.
    `_observe_codex_session` returns before it ever reads the model whenever it
    cannot prove a conversation (e.g. no rollout before the first turn), and a
    blank record then re-picks on the project default despite readable model
    evidence.

    It runs against the record AS STORED: re-read here, after the codex capture
    and after any creating upsert. That upsert may have selected an existing
    record by pane identity, and the store keeps an omitted session id, so what
    the caller sent says nothing about what the record holds.

    Two rules keep it from making a record lie:

    * it fills a blank only, and never overwrites a stored value;
    * it never pairs a model with a session id recorded under another kind or
      under none (t2109), and never a codex model with any id. The record's
      kind is the evidence for WHOSE session the id is (the hook's transcript
      shape, or an agent string); the pane process's argv0 says only what runs
      in the pane now. A blank-kind id came from a hook nothing could
      attribute, and older codex never fires one interactively while codex
      0.163.0 fires it only at the first turn. Filling in `claudecode/…` or
      `codex/…` for such an id would make the restore
      `claude --resume <someone else's id>`. A codex id is the codex capture's
      to label: it proves the conversation from the live process first.

    Model only: no `--session-id` / `--transcript`, so a cleared or unverified
    id is never brought back. Never raises and never fails the freeze.
    """
    try:
        stored = frozen_ops.store_show(record_id)
        if not stored or stored.get("agent_string", ""):
            return
        value = _recover_agent_string(facts.get("pane_pid", "0"), root)
        if not value:
            return
        if stored.get("codeagent_session_id", ""):
            recovered = agent_sessions.agent_kind_of(value)
            if recovered == "codex" or recovered != stored.get("agent_kind", ""):
                return
        rc, out = frozen_ops.store(
            "upsert", "--id", record_id,
            "--root", stored.get("root") or root,
            "--window", stored.get("window") or facts.get("window", ""),
            "--pane", facts.get("pane_id", ""),
            "--pane-pid", facts.get("pane_pid", "0"),
            "--agent-string", value,
        )
        lines = out.splitlines()
        last = lines[-1] if lines else ""
        # `UPSERT_REFUSED` exits 0, so the LINE is the success test, not `rc`.
        if rc != 0 or not last.startswith("UPSERTED:"):
            print(f"WARNING:{record_id}|agent string recovery failed: "
                  f"{last or rc}", file=sys.stderr)
    except Exception as exc:  # noqa: BLE001 - must never break a freeze
        print(f"WARNING:{record_id}|agent string recovery skipped: {exc}",
              file=sys.stderr)


def _backfill_task_ref(record_id: str, facts: dict[str, str]) -> None:
    """Fill a record's blank operation / task id from its window, or refuse.

    The SessionStart hook derives the pair from the window name at launch
    (`aitask_session_hook.sh` step 6). When the hook never ran, the fallback
    upsert creates a record with neither, and a frozen record with no task id
    and no session id can be neither resumed nor re-picked (t1848). This runs
    the same derivation, through the same pattern.

    Like :func:`_backfill_agent_string` it reads the record AS STORED and fills
    blanks only — through the store's `fill-task` verb, never `upsert`, because
    the fallback upsert may have selected an existing record by pane identity
    and `upsert` would overwrite whatever the hook recorded. The record's own
    window is preferred over the pane's, since that is the name it is keyed by.

    FAILS CLOSED, unlike the agent-string backfill: when the window names a
    task, the record must end up holding a task id, verified by a re-read, or
    this raises ``OSError`` and the freeze fails at ``resolve`` — before the
    capture and ``freeze-begin``, with the agent still running. Warning and
    carrying on would freeze exactly the record this exists to prevent: a store
    lock timeout on the fill leaves it blank, and the freeze is the last moment
    its task is still readable from a live window. A window naming no task has
    nothing to recover and is left alone. "Holding a task id" means one restore
    can re-pick: :func:`agent_frozen_ops.usable_identifier`, the rule restore's
    `repick_blocker` applies.
    """
    stored = frozen_ops.store_show(record_id)
    ref = task_ref_from_window_name(
        stored.get("window") or facts.get("window", ""))
    if ref is None:
        return
    if stored.get("operation", "") and frozen_ops.usable_identifier(
            stored.get("task_id", "")):
        return
    operation, task_id = ref
    rc, out = frozen_ops.store("fill-task", record_id,
                               "--operation", operation,
                               "--task-id", task_id)
    lines = out.splitlines()
    last = lines[-1] if lines else ""
    if rc != 0 or not last.startswith(("FILLED:", "FILL_NOOP:")):
        raise OSError(f"task id recovery failed: {last or rc}")
    # The line says what the verb did; the RECORD says whether the freeze can
    # proceed. `FILL_NOOP` on a record that is still blank is not success.
    if not frozen_ops.usable_identifier(
            frozen_ops.store_show(record_id).get("task_id", "")):
        raise OSError(f"task id recovery failed: t{task_id} not recorded")


def _observe_codex_session(
    pane_pid: str, root: str, stored: dict[str, str]
) -> tuple[str, str, str, str, bool]:
    """``(session_id, transcript, agent_string, miss, unnameable_model)``.

    The last value distinguishes the two ways an agent string can come back
    empty, which are opposite kinds of evidence:

    * argv named NO model -> nothing is contradicted (the record's own label,
      when it has one, still describes this agent);
    * argv named a model this framework cannot map -> the record's label is
      positively CONTRADICTED; it names a model the agent is demonstrably not
      running, so the recorded pair must not survive.

    Runs while the agent is still alive -- stage 5 respawns the pane and the
    process is gone for good, so this is the only moment the correlation exists.

    A stored `agent_string` may supply the MODEL LABEL only when the cmdline
    names NO model, and never the identity: `codex_observe_pid` proved that
    from the live process before we get here.

    ONE call reads the session and the model, so both come from the same
    process -- for a codex typed at a shell prompt, the shell's foreground
    child (t2077). Two separate probes could each pick a different child and
    pair one process's session with another's model.
    """
    pid = frozen_ops.int_or_zero(pane_pid)
    session_id, transcript, cli_id, miss = agent_sessions.codex_observe_pid(pid)
    if miss or not session_id:
        return "", "", "", miss, False
    if cli_id:
        # The live model is stated, so it DECIDES. When it resolves to nothing
        # -- a model absent from `models_codex.json` -- the honest answer is no
        # capture: inheriting the record's older label would file this session
        # under a model the agent is not running, and the restore would then
        # launch that conversation with the wrong one. No capture keeps the
        # recoverable re-pick path instead.
        agent_string = _codex_agent_string(cli_id, root)
        return session_id, transcript, agent_string, "", not agent_string
    return _with_remembered_label(
        (session_id, transcript, "", "", False), stored)


def _with_remembered_label(
    observation: tuple[str, str, str, str, bool], stored: dict[str, str]
) -> tuple[str, str, str, str, bool]:
    """``observation`` with ``stored``'s codex label filled in, when allowed.

    Only an argv that names no model at all may fall back to the record's own
    label: it describes the same agent and nothing contradicts it. An argv that
    named an unmapped model (``unnameable_model``) is a contradiction, and a
    miss has no session to label.
    """
    session_id, transcript, agent_string, miss, unnameable_model = observation
    if not session_id or agent_string or unnameable_model:
        return observation
    remembered = stored.get("agent_string", "")
    if agent_sessions.agent_kind_of(remembered) != "codex":
        return observation
    return session_id, transcript, remembered, miss, False


def _capture_codex_session(
    record_id: str, stored: dict[str, str], facts: dict[str, str], root: str,
    observation: tuple[str, str, str, str, bool] | None = None,
) -> None:
    """Best-effort: keep a known record's codex session id true to its process.

    ``observation`` is an :func:`_observe_codex_session` result the caller
    already holds. Pass it rather than letting this probe again: a second read
    can come back inconclusive (the process exited or turned unreadable in
    between), and `MISS_NO_PROCESS` must not undo a disproof already obtained.

    Four outcomes, and the difference between them is the whole point (t1804):

    * a usable observation that differs from the record -> RECORD it, so the
      restore resumes the conversation this agent is actually in;
    * a DISPROVING miss on a record that holds a codex id -> CLEAR it. The
      observation ran and could not prove the stored id belongs to this process
      (a `/new` in the TUI, a recycled pane, a daemon-routed TUI whose id no
      evidence can attribute to this pane -- t2046), and an id-less record
      degrades to re-pick -- recoverable, unlike resuming a stranger's session;
    * a VERIFIED session this code cannot record safely -> CLEAR it too, both
      when the conversation differs and when argv names an unmapped model (the
      session id survives a resume, so a matching id proves nothing about the
      model). Being unable to record the replacement does not make the stored
      pair true again;
    * anything else (including `MISS_NO_PROCESS`, i.e. "could not look") ->
      change nothing.

    A record holding an id under NO agent kind is in scope too (t2077). Its id
    came from a SessionStart hook run outside the wrapper -- a codex typed at a
    shell prompt carries no `AITASK_AGENT_STRING` -- so it may be codex's or
    another agent's. Only a POSITIVE observation settles it: a live codex
    holding a session records it with its agent string, or, when no model can
    be named, clears the id, because an id with a blank agent string restores
    under the project's `raw` default (`claude --resume <codex-uuid>`). A miss
    proves nothing about whose id it is, so it leaves such a record alone.

    Never raises and never fails the freeze: the agent is live and its pane is
    untouched at this stage, so a capture problem must not cost the user a
    freeze. Failures are reported on stderr instead.
    """
    try:
        stored_id = stored.get("codeagent_session_id", "")
        stored_kind = stored.get("agent_kind", "")
        stored_is_codex = stored_kind == "codex"
        # An id under no agent kind: whose it is, only a live codex can say.
        stored_unlabelled = bool(stored_id) and not stored_kind
        if stored_id and stored_kind and not stored_is_codex:
            # A hook-owned record for another agent. Not ours to touch -- and
            # not even to look at, so a claude pane costs nothing here.
            return

        session_id, transcript, agent_string, miss, unnameable_model = (
            observation if observation is not None
            else _observe_codex_session(facts.get("pane_pid", "0"), root, stored))

        if miss in _CODEX_DISPROVING_MISSES:
            if not (stored_id and stored_is_codex):
                return
            # NOT `--session-id ""`: the store reads a blank as "not supplied"
            # (t1807), so it would silently keep the stale id. The explicit flag
            # is the only thing that forgets a recorded session.
            fields = ["--clear-session-id"]
            action = f"cleared unprovable session id ({miss})"
        elif session_id and agent_string:
            # The MODEL and the rollout path are part of what the record
            # promises, not just the id. A session resumed under a different
            # `-m` keeps its id, so comparing ids alone would leave the record
            # naming the previous model and a restore would launch that
            # conversation with it. Refresh whenever any of the three differs.
            if (session_id == stored_id
                    and stored_is_codex
                    and stored.get("agent_string", "") == agent_string
                    and stored.get("transcript_path", "") == transcript):
                return
            fields = ["--session-id", session_id, "--transcript", transcript,
                      "--agent-string", agent_string]
            action = f"recorded codex session {session_id}"
        elif session_id and (unnameable_model or session_id != stored_id
                             or stored_unlabelled):
            # A VERIFIED session this code cannot record safely, for one of
            # three reasons — and each disproves what the record says:
            #
            # * the process is in a different conversation from the stored one;
            # * argv names a model absent from `models_codex.json`, so the
            #   stored label describes a model the agent is demonstrably NOT
            #   running. A resume keeps the session id, so the ids matching
            #   proves nothing about the model — restoring would relaunch this
            #   conversation under the old label;
            # * the record has no agent kind at all (t2077): the live codex
            #   proves the id is codex's, and with no model to record, the
            #   blank label would restore it under the `raw` default.
            #
            # Being unable to record the replacement does not make the stored
            # pair true again. Forget it and let the restore re-pick.
            if not (stored_id and (stored_is_codex or stored_unlabelled)):
                return
            fields = ["--clear-session-id"]
            if stored_unlabelled and session_id == stored_id:
                action = "cleared codex session id the record cannot name a model for"
            elif unnameable_model:
                action = "cleared session id contradicted by an unnameable model"
            else:
                action = "cleared session id superseded by an unnameable session"
        else:
            # `MISS_NO_PROCESS` (could not look), or an argv that names no model
            # at all against a record that already agrees. Nothing is disproved.
            return

        rc, out = frozen_ops.store(
            "upsert", "--id", record_id,
            "--root", stored.get("root") or root,
            "--window", stored.get("window") or facts.get("window", ""),
            "--pane", facts.get("pane_id", ""),
            "--pane-pid", facts.get("pane_pid", "0"),
            *fields,
        )
        lines = out.splitlines()
        last = lines[-1] if lines else ""
        # `UPSERT_REFUSED` exits 0, so the LINE is the success test, not `rc`.
        if rc != 0 or not last.startswith("UPSERTED:"):
            print(f"WARNING:{record_id}|session capture: {action} failed: "
                  f"{last or rc}", file=sys.stderr)
        elif miss == agent_sessions.MISS_AMBIGUOUS:
            print(f"WARNING:{record_id}|session capture: {action}",
                  file=sys.stderr)
    except Exception as exc:  # noqa: BLE001 - must never break a freeze
        print(f"WARNING:{record_id}|session capture skipped: {exc}",
              file=sys.stderr)


def _resolve_record(facts: dict[str, str]) -> tuple[str, str]:
    """``(record_id, wire_line)`` for the pane described by ``facts``.

    Two paths, in the §C order:

    1. the pane carries `@aitask_record` and the store still knows that id —
       use it. This is the normal case: the SessionStart hook (t1705_3) recorded
       the agent at launch.
    2. otherwise `upsert` a record and stamp the pane (amendment A8). The hook
       may never have fired (an agent started before the hook shipped, a CLI
       without hook support), and freezing an unrecorded agent must still work.

    A stamped id the store does NOT know falls through to (2) deliberately: the
    stamp is a dangling join — the record was dropped, or the store was reset —
    and reusing the id would `freeze-begin` a record that does not exist.

    BOTH paths also capture the agent's codex session while it is still running
    (t1804) — see :func:`_capture_codex_session` — and then fill a still-blank
    agent string from the live process (t1850), see
    :func:`_backfill_agent_string`, and a still-blank task id from the window
    name (t1848), see :func:`_backfill_task_ref` — the one step here that can
    fail the freeze, so an unrecorded agent is never frozen un-re-pickable.
    Codex 0.153.4 fired no
    SessionStart hook in the interactive TUI, and codex 0.163.0 fires it only at
    a session's first turn. For those agents, and for a `/new` the hook did not
    report, this is the last moment the live process can say which conversation
    it holds: stage 5 respawns the pane, and the process is gone.
    """
    root = _walk_up_to_project(facts.get("path", ""))
    stamped = facts.get("record", "")
    if stamped and agent_sessions.valid_id(stamped):
        stored = frozen_ops.store_show(stamped)
        if stored:
            _capture_codex_session(stamped, stored, facts, root)
            _backfill_agent_string(stamped, facts, root)
            _backfill_task_ref(stamped, facts)
            return stamped, f"RECORD:{stamped}|stamped"

    # `@aitask_agent_session` is unset until the hook's stamp, which interactive
    # codex reaches only at its first turn (0.163.0) or never (0.153.4). So for
    # codex the live observation is often the only source.
    session_id = facts.get("agent_session", "")
    transcript = ""
    agent_string = ""
    observation = _observe_codex_session(facts.get("pane_pid", "0"), root, {})
    observed_id, observed_path, observed_agent, miss, _unnameable = observation
    if observed_id and observed_agent:
        session_id, transcript, agent_string = (
            observed_id, observed_path, observed_agent)
    elif miss in _CODEX_FD_DISPROOFS:
        # The process is verified codex and its open fds disprove any id, so
        # the pane stamp must not travel into the record (t2046). That covers
        # a daemon-routed TUI too: since t2047 its hook records nothing, so a
        # stamp on its pane is stale or came from the pre-t2047 hook, which
        # reported the daemon's STARTING pane. `MISS_NOT_CODEX` keeps the
        # stamp: the pane runs another agent, whose hook id this path carries.
        session_id = ""
    elif observed_id:
        # A live codex holds a session this observation cannot label: its
        # argv names no model (or an unmapped one) and there is no record to
        # borrow one from yet. The pane stamp must not travel either -- an id
        # with a blank agent string restores under the project's `raw`
        # default (t2077). The capture below re-decides against whatever
        # record the upsert selects, which may carry a codex label.
        session_id = ""

    args = [
        "upsert",
        "--root", root,
        "--window", facts.get("window", ""),
        "--pane", facts.get("pane_id", ""),
        "--pane-pid", facts.get("pane_pid", "0"),
        "--session", facts.get("session", ""),
    ]
    # An empty `--session-id` is NOT "not supplied": the CLI passes `""` through
    # and `_apply_upsert_fields` overwrites with it. This upsert can select an
    # existing record by pane identity, so sending a blank would wipe a
    # hook-captured id and silently downgrade a resumable agent to re-pick.
    if session_id:
        args += ["--session-id", session_id]
    if transcript:
        args += ["--transcript", transcript]
    # A blank agent string, by contrast, IS "not supplied" to the store (t1802),
    # so this stays unconditional — it never overwrites a good stored value.
    args += ["--agent-string", agent_string]
    rc, out = frozen_ops.store(*args)
    if rc != 0:
        raise OSError(f"upsert failed: {out}")
    # `UPSERTED:<id>|<how>`. `UPSERT_REFUSED:<id>|<reason>` also exits 0 and
    # carries a valid id, so the PREFIX is the success test: parsing it as a
    # record id would stamp the pane and fail later at `freeze-begin` with an
    # error that hides the refusal.
    lines = out.splitlines()
    payload = lines[-1] if lines else ""
    if payload.startswith("UPSERT_REFUSED:"):
        raise OSError(f"upsert refused: {payload}")
    if not payload.startswith("UPSERTED:"):
        raise OSError(f"upsert returned no usable record id: {out!r}")
    _, _, rest = payload.partition(":")
    record_id = rest.partition("|")[0].strip()
    if not agent_sessions.valid_id(record_id):
        raise OSError(f"upsert returned no usable record id: {out!r}")

    # A8: the store never touches tmux, so establishing the join is the
    # caller's obligation — and only after a success line, which is why this
    # sits below the rc check rather than beside the upsert.
    frozen_ops.set_option(facts.get("pane_id", ""), RECORD_OPTION, record_id)
    # The upsert can SELECT an existing record by pane identity, and that
    # record may still hold an id this observation disproves (t2046). Apply
    # the stamped path's capture rules to it, in the stamped path's order, on
    # THIS observation: a re-probe could read inconclusive and undo the
    # disproof. A disproving miss carries no session, so the observation made
    # with no stored record decides exactly as one made with it would. An
    # unlabelled session is the one thing the selected record can change: its
    # own codex label may name the model (t2077), so it is applied here --
    # still without re-probing.
    if miss in _CODEX_DISPROVING_MISSES or (observed_id and not observed_agent):
        selected = frozen_ops.store_show(record_id)
        _capture_codex_session(
            record_id, selected, facts, root,
            observation=_with_remembered_label(observation, selected))
    # Against the record the upsert actually SELECTED, not what it was sent:
    # see `_backfill_agent_string` for why the guard has to read the store.
    _backfill_agent_string(record_id, facts, root)
    _backfill_task_ref(record_id, facts)
    return record_id, f"RECORD:{record_id}|created"


# --- freeze -----------------------------------------------------------------


def freeze_pane(pane_id: str, *, cap: int | None = None) -> FreezeResult:
    """Freeze one agent pane. Implements §C 1-6 in order.

    Each step is persisted before the next irreversible one, so every crash
    point leaves a state `reconcile` can settle from server-observable facts
    alone. The rollback for each stage is stated inline; the shape is always
    "undo what this process did, leave the agent running".
    """
    facts = frozen_ops.pane_facts(pane_id)
    if not facts:
        return FreezeResult("", False, "resolve",
                            f"FREEZE_FAILED:resolve|{pane_id}|pane not found")
    if facts.get("frozen"):
        return FreezeResult(facts["frozen"], False, "resolve",
                            f"FREEZE_SKIPPED:{facts['frozen']}|already frozen")

    # --- 1. resolve the record ---------------------------------------------
    try:
        _fail_at("resolve")
        record_id, _line = _resolve_record(facts)
    except (_StageFailure, OSError) as exc:
        return FreezeResult("", False, "resolve",
                            f"FREEZE_FAILED:resolve|{pane_id}|{exc}")
    frozen_ops.pause_at("resolve")

    # --- 2. capture ---------------------------------------------------------
    # BEFORE `freeze-begin`, because `freeze-begin` persists the capture paths
    # and the line count. A failure here has nothing to undo but temp files.
    if cap is None:
        cap = capture_max_lines(_walk_up_to_project(facts.get("path", "")))
    try:
        _fail_at("capture")
        ansi_path, txt_path, lines = _capture(pane_id, record_id, cap)
    except (_StageFailure, OSError, ValueError) as exc:
        agent_sessions.remove_captures(record_id)
        return FreezeResult(record_id, False, "capture",
                            f"FREEZE_FAILED:capture|{record_id}|{exc}")
    frozen_ops.pause_at("capture")

    # --- 3. freeze-begin: state `freezing`, lease minted --------------------
    # `--owner-pid` is THIS process (A7): the coordinator that outlives the
    # respawn. Never a subshell's `$$` — a pid that is already dead collapses
    # the lease's staleness test to a bare timer and lets a later reconcile
    # seize this very freeze.
    try:
        _fail_at("begin")
    except _StageFailure as exc:
        agent_sessions.remove_captures(record_id)
        return FreezeResult(record_id, False, "begin",
                            f"FREEZE_FAILED:begin|{record_id}|{exc}")
    rc, out = frozen_ops.store(
        "freeze-begin", record_id,
        "--owner-pid", str(os.getpid()),
        "--capture-ansi", ansi_path,
        "--capture-txt", txt_path,
        "--lines", str(lines),
    )
    if rc != 0:
        agent_sessions.remove_captures(record_id)
        return FreezeResult(record_id, False, "begin",
                            f"FREEZE_FAILED:begin|{record_id}|{out}")
    nonce = frozen_ops.nonce_from(out.splitlines()[-1])
    frozen_ops.pause_at("begin")

    # --- 4. stamp the pane --------------------------------------------------
    # `@aitask_frozen` is the authoritative classifier; clearing
    # `@aitask_standin_ready` first matters because pane options SURVIVE
    # `respawn-pane`, so a ready mark from a previous freeze/restore cycle
    # would read as "this cycle's viewer is already up".
    try:
        _fail_at("stamp")
        if not frozen_ops.set_option(pane_id, FROZEN_OPTION, record_id):
            raise OSError(f"could not stamp {FROZEN_OPTION} on {pane_id}")
        frozen_ops.unset_option(pane_id, STANDIN_READY_OPTION)
    except (_StageFailure, OSError) as exc:
        # Unlike the shadow spawner (which kills the pane when its stamp
        # fails), the freeze must leave the AGENT RUNNING: nothing has been
        # respawned yet, and the user's session is still live in that pane.
        frozen_ops.unset_option(pane_id, FROZEN_OPTION)
        frozen_ops.store("freeze-abort", record_id, "--nonce", nonce)
        return FreezeResult(record_id, False, "stamp",
                            f"FREEZE_FAILED:stamp|{record_id}|{exc}")
    frozen_ops.pause_at("stamp")

    # --- 5. respawn into the stand-in --------------------------------------
    # ONE dispatch: the stamp written in step 4 is re-checked by the server in
    # the same command-queue run as the `respawn-pane -k`, so a tmux restart
    # landing between the two steps cannot hand the kill a recycled `%N`
    # (t1773, t1783). A miss that is not `respawn-failed` means the pane is not
    # ours any more (restart / recycled id) — unstamping it would clear a
    # stranger's, possibly another record's, stamp.
    pane_ours = True
    try:
        _fail_at("respawn")
        command = agent_sessions.standin_command(record_id)
        fired, _, _, why = frozen_ops.respawn_if_stamped(
            pane_id, command, option=FROZEN_OPTION, expect=record_id)
        if not fired:
            pane_ours = why == "respawn-failed"
            raise OSError(f"respawn-pane not fired for {pane_id} ({why})")
    except (_StageFailure, OSError, ValueError) as exc:
        if pane_ours:
            frozen_ops.unset_option(pane_id, FROZEN_OPTION)
            frozen_ops.unset_option(pane_id, STANDIN_READY_OPTION)
        frozen_ops.store("freeze-abort", record_id, "--nonce", nonce)
        return FreezeResult(record_id, False, "respawn",
                            f"FREEZE_FAILED:respawn|{record_id}|{exc}")
    frozen_ops.pause_at("respawn")

    # --- 6. freeze-commit ---------------------------------------------------
    # The stand-in's location is read AFTER the respawn: `respawn-pane`
    # preserves the pane id but replaces the process, so `#{pane_pid}` is the
    # only thing that proves the swap happened.
    new_pane, new_pid = frozen_ops.pane_location(pane_id)
    frozen_ops.pause_at("commit")
    try:
        _fail_at("commit")
    except _StageFailure as exc:
        # Deliberately NO rollback: the agent is already gone (step 5 killed
        # it), so aborting here would strand a `live` record with no agent.
        # Leaving the record `freezing` is the correct state — reconcile
        # commits it once the lease goes stale.
        return FreezeResult(record_id, False, "commit",
                            f"FREEZE_FAILED:commit|{record_id}|{exc}")
    rc, out = frozen_ops.store(
        "freeze-commit", record_id,
        "--nonce", nonce,
        "--pane", new_pane,
        "--pane-pid", str(new_pid),
    )
    if rc == EXIT_NONCE_MISMATCH:
        # reconcile already resolved this record. Report and exit WITHOUT
        # touching the pane: whatever settled it owns the pane's state now, and
        # a second actor writing here is exactly what the nonce prevents.
        return FreezeResult(record_id, False, "commit",
                            f"NONCE_MISMATCH:{record_id}")
    if rc != 0:
        # LOCK_BUSY and friends: the record stays `freezing` and reconcile
        # finishes it. Not a rollback — the swap already happened.
        return FreezeResult(record_id, False, "commit",
                            f"FREEZE_FAILED:commit|{record_id}|{out}")
    return FreezeResult(record_id, True, "commit", f"FROZEN:{record_id}")


# --- freeze all -------------------------------------------------------------


def _agent_panes_for(session: str) -> list:
    """Agent-facing panes of one session, via the documented discovery contract.

    **`TmuxMonitor.discover_panes()`, never `list-panes` + `classify_pane`.**
    `classify_pane` reads only the WINDOW NAME, so every pane in an `agent-*`
    window classifies as AGENT — including the companion minimonitor that
    `maybe_spawn_minimonitor` splits into that same window. Selecting on the
    category alone would make Freeze-All `respawn-pane -k` the companion of
    every agent it froze, destroying the exact pane the freeze design goes out
    of its way to preserve. Companion exclusion is a separate identity check
    (`_is_companion_pane`) applied inside `_parse_list_panes`, and
    `discover_panes()` is the contract that applies both it and the shadow
    filter — plus the correct `-t tmux_session_scope_target()` targeting.
    """
    monitor = TmuxMonitor(session=session, all_sessions=False)
    # The caller's own pane is excluded explicitly (t2034_2). The producer used
    # to do it — `exclude_pane=""` fell back to `$TMUX_PANE`, so passing "" never
    # meant "exclude nothing" — and that is what keeps `ait freeze --all` run
    # from an agent pane from respawning the pane that is running it.
    own_pane = os.environ.get("TMUX_PANE") or None
    return [p for p in monitor.discover_panes() if p.pane_id != own_pane]


def _eligible_by_session() -> Iterator[tuple[str, list | None, Exception | None]]:
    """THE Freeze-All eligibility rule: ``(session, eligible_panes, error)`` per session.

    Stated once and read by both :func:`freeze_all_eligible` (the listing) and
    :func:`freeze_all` (the mutation), so a UI that shows a confirmation count
    cannot drift from what confirming actually does.

    Lazy, one session at a time: `freeze_all` freezes a session's panes before
    this scans the next one. A session that vanished mid-scan yields
    ``(session, None, exc)`` — what that means is the CALLER's policy: a listing
    skips it, a mutation reports it.
    """
    for session in discover_aitasks_sessions():
        try:
            panes = _agent_panes_for(session.session)
        except Exception as exc:   # a session that vanished mid-scan
            yield session.session, None, exc
            continue
        yield session.session, [
            pane for pane in panes
            if pane.category == PaneCategory.AGENT
            and not pane.frozen_record          # already a stand-in
        ], None


def freeze_all_eligible() -> list:
    """Every pane `freeze --all` would act on, in the order it would act.

    The listing view of :func:`_eligible_by_session`, which holds the rule;
    `freeze_all` below reads the same selector.

    Note how much wider this is than any monitor's view: it spans EVERY aitasks
    session on the machine, and it does not exclude parked agents — parking is a
    concept a TUI publishes to its own `TmuxMonitor`, and the one built here has
    no parked set. A caller counting its own snapshots would understate a
    destructive operation.

    A session that vanishes mid-scan is skipped rather than raising: the batch
    must not be abandoned because one session went away.
    """
    eligible = []
    for _session, panes, error in _eligible_by_session():
        if error is None:
            eligible.extend(panes)
    return eligible


def freeze_all() -> list[FreezeResult]:
    """Freeze every live agent pane on every aitasks session.

    Sequential: each freeze is one `respawn-pane`, and parallel respawns are not
    worth the tmux churn. Per-pane failures are reported and the batch
    continues — one unfreezable agent must not strand the rest.

    A session that vanishes mid-scan is reported here (unlike in
    :func:`freeze_all_eligible`, which is a listing): the caller asked for a
    mutation and is owed the news that one session's worth did not happen.
    """
    results: list[FreezeResult] = []
    for session, panes, error in _eligible_by_session():
        if error is not None:
            results.append(FreezeResult(
                "", False, "resolve",
                f"FREEZE_FAILED:resolve|{session}|{error}"))
            continue
        for pane in panes:
            results.append(freeze_pane(pane.pane_id))
    return results


# --- reconcile --------------------------------------------------------------


@dataclass
class _Observed:
    """One pane as reconcile saw it."""

    session: str
    window: str
    pane_id: str
    pane_pid: int
    pane_dead: bool
    path: str
    frozen: str
    standin_ready: str
    record: str


def _enumerate_session(session: str) -> tuple[bool, list[_Observed]]:
    """``(ok, panes)`` for one session's EXPLICITLY TARGETED `list-panes -s`.

    **`-t` is not optional.** An untargeted `list-panes -s` resolves to the
    *current* session, and reconcile runs detached (`run-shell -b`, or a plain
    shell with no attached client) where "current" is arbitrary or absent — so
    the loop would enumerate one session N times. The consequence is data loss,
    not merely missed repair: `purge` drops any `live` record whose root is in
    `observed.roots` but whose window was not observed, so a `ROOT` row written
    for an unenumerated root deletes every live record in every other project.

    ``ok`` is the rc of that call and nothing else. It is what the caller uses
    to decide whether the root may be asserted as covered.
    """
    rc, out = frozen_ops.run([
        "list-panes", "-s", "-t", tmux_session_scope_target(session),
        "-F", _RECONCILE_FORMAT,
    ])
    if rc != 0:
        return False, []
    panes: list[_Observed] = []
    # NOT `out.strip().splitlines()`: the format's last field is an option that
    # is empty on every unstamped pane, and a whole-buffer strip would eat the
    # final tab and drop the last record (the t1686 shape).
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) != _RECONCILE_ARITY:
            continue
        dead = parts[4].strip() == "1"
        # A DEAD pane (`remain-on-exit`) renders `#{pane_pid}` EMPTY on real
        # tmux (measured, 3.8). Skipping that row hid every exited viewer from
        # reconcile (`KEEP|pane_gone` instead of a respawn, t2462_1). Only a
        # FROZEN-STAMPED dead row is kept (read as pid 0, which matches no
        # recorded pid): that is the shape the stamped-and-dead rows of the
        # §C table exist for. An UNSTAMPED dead row stays skipped, exactly as
        # before — an agent that died before its freeze stamped it must still
        # read as gone, so `_reconcile_freezing` commits the gone-pane pair
        # instead of waiting forever on an unclassifiable pid.
        if dead and not parts[3].strip():
            if not parts[6].strip():
                continue
            pane_pid = 0
        else:
            try:
                pane_pid = int(parts[3])
            except ValueError:
                continue
        panes.append(_Observed(
            session=parts[0], window=parts[1], pane_id=parts[2],
            pane_pid=pane_pid, pane_dead=dead,
            path=parts[5], frozen=parts[6].strip(),
            standin_ready=parts[7].strip(), record=parts[8].strip(),
        ))
    return True, panes


def _write_observation(
    roots: dict[str, bool], panes_by_root: dict[str, list[_Observed]]
) -> str:
    """Write the observation file `purge --observed` consumes.

    Protocol (a superset of the marks one): ``ROOT``, ``WINDOW``, ``PANE``,
    ``INCOMPLETE``.

    **Fail-closed rule.** A ``ROOT`` row is an ASSERTION OF COVERAGE, not a list
    of roots we meant to visit. It is emitted only for a root every one of whose
    sessions returned ``rc == 0``; any failure suppresses the row and writes
    ``INCOMPLETE`` instead, which suppresses every sweep. Without this, a
    targeting regression would not merely under-report — it would present an
    unenumerated root as fully observed and let `purge`'s `dead_window` rule
    delete another project's live records.
    """
    fd, path = tempfile.mkstemp(prefix="ait_reconcile_", suffix=".obs")
    incomplete = any(not ok for ok in roots.values())
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        for root, ok in sorted(roots.items()):
            if not ok:
                continue
            handle.write(f"ROOT\t{root}\n")
            windows: dict[str, list[_Observed]] = {}
            for pane in panes_by_root.get(root, []):
                windows.setdefault(pane.window, []).append(pane)
            for window, panes in sorted(windows.items()):
                handle.write(f"WINDOW\t{root}\t{window}\n")
                for pane in panes:
                    handle.write(
                        f"PANE\t{root}\t{window}\t{pane.pane_id}"
                        f"\t{pane.pane_pid}\t{1 if pane.pane_dead else 0}\n"
                    )
        if incomplete:
            handle.write("INCOMPLETE\n")
    return path


class _LeaseUnavailable(Exception):
    """A lease could not be taken; ``line`` is what reconcile should report."""

    def __init__(self, line: str) -> None:
        super().__init__(line)
        self.line = line


class _Lease:
    """A LAZY ``lease-take``, taken at most once, only when a verb is due.

    Leasing every non-`live` record up front looks tidier and is wrong in two
    ways. `lease-take` WRITES — it mints a nonce, stamps this process as owner
    and resets `op_started_at` — so a reconcile pass that merely observes a
    healthy `frozen` record and reports ``KEEP`` would still rewrite it every
    600 s. Worse, nothing clears that lease: reconcile exits, its pid dies, and
    the record is left leased by a dead owner. Any real coordinator needing a
    nonce for that record (a `standin-respawned` on a `frozen` record, say) then
    gets `LEASE_HELD` until the grace elapses — reconcile would be locking out
    the very work it exists to enable.

    So the §C rule "every reconcile ACTION on a leased record is preceded by
    `lease-take`" is read literally: no action, no lease. Each handler asks for
    the nonce at the point it is about to issue a verb.
    """

    def __init__(self, record_id: str) -> None:
        self._record_id = record_id
        self._nonce: str | None = None
        self.taken = False

    def __call__(self) -> str:
        """The nonce, taking the lease on first use.

        Raises :class:`_LeaseUnavailable` when the lease is held by a live
        coordinator (`LEASE_HELD`, exit 8 — a normal outcome, not a failure) or
        when the store refused for any other reason.
        """
        if self._nonce is not None:
            return self._nonce
        rc, out = frozen_ops.store("lease-take", self._record_id,
                         "--owner-pid", str(os.getpid()))
        if rc == EXIT_LEASE_HELD:
            raise _LeaseUnavailable(f"LEASE_HELD:{self._record_id}")
        if rc != 0:
            raise _LeaseUnavailable(
                f"RECONCILE_FAILED:{self._record_id}|{out}")
        self._nonce = frozen_ops.nonce_from(out.splitlines()[-1])
        self.taken = True
        return self._nonce


def _respawn_standin(pane_id: str, record_id: str, lease: _Lease, *,
                     require_dead: bool) -> str:
    """Clear the ready mark, respawn the stand-in, record the new location.

    The order is fixed: `@aitask_standin_ready` must be cleared BEFORE the
    respawn, or the previous viewer's mark would make the next pass believe the
    new one is already up. Both ride in ONE `if-shell -F` dispatch, gated on the
    pane still carrying this record's stamp (`frozen_ops.respawn_if_stamped`,
    t1773 / t1783): reconcile enumerated the pane a moment ago, and a tmux
    restart in that moment can hand the same `%N` to an unrelated agent. Being
    inside the branch also means the clear is not applied to a pane the
    dispatch declines to touch.

    The lease is taken FIRST, before anything is touched: a respawn we cannot
    then acknowledge would leave the record describing a stand-in that no longer
    exists.

    A miss that is not `respawn-failed` means the pane stopped being ours
    between enumeration and dispatch. Nothing was touched, and the gone-pane
    pair is committed so the record stays restorable into a NEW window — the
    same pair `agent_restore._rollback` commits for its mirror-image miss.
    `respawn-failed` (the branch matched, the respawn did not take) keeps the
    pane ours and the failure retryable on the next pass.

    The work is `frozen_ops.respawn_standin_in_place` (t2462_1), shared with
    `reopen` of an exited viewer. ``require_dead`` is keyword-only with no
    default and True ONLY from `_reconcile_frozen`: that recovery observed the
    pane dead before taking the lease, and the record may since have moved or a
    viewer been restarted in the same pane. Then the core re-reads the record
    under the lease and requires the pane to still be dead at dispatch, and
    this answers ``KEEP:<id>|moved`` / ``KEEP:<id>|pane_live`` /
    ``RECONCILE_FAILED:<id>|outcome unknown:<where>`` for what it declined.
    The freezing, restoring-rollback and aborting rows pass False: they must
    still replace a LIVE restore process, and their lines, dispatch and lease
    behaviour are exactly what they always were.
    """
    nonce = lease()
    out = frozen_ops.respawn_standin_in_place(
        pane_id, record_id, nonce, require_dead=require_dead,
        command_for=agent_sessions.standin_command)
    if out.kind == "respawned":
        return f"STANDIN:{record_id}"
    if out.kind == "pane_gone":
        return f"STANDIN:{record_id}|pane_gone"
    if out.kind == "respawn_failed":
        return f"RECONCILE_FAILED:{record_id}|respawn refused"
    if out.kind == "moved":
        return f"KEEP:{record_id}|moved"
    if out.kind == "pane_live":
        return f"KEEP:{record_id}|pane_live"
    if out.kind == "unknown":
        return f"RECONCILE_FAILED:{record_id}|outcome unknown:{out.detail}"
    return f"RECONCILE_FAILED:{record_id}|{out.detail}"


def _reconcile_freezing(rec: dict, observed: _Observed | None, lease: _Lease) -> str:
    """The `freezing` rows of the §C table.

    Three of the table's rows deliberately make NO transition. That is the
    contract, not an oversight: a stamped pane with no ready mark and no
    recognisable pid may be a viewer that is still booting, and transitioning it
    would either abort a freeze that is about to succeed or commit one whose
    viewer never arrives. They are re-checked on the next pass.
    """
    record_id = rec["id"]
    if observed is None:
        # Pane gone (the whole window was closed): commit with the gone-pane
        # pair so the record becomes restorable into a NEW window.
        rc, out = frozen_ops.store("freeze-commit", record_id, "--nonce", lease(),
                         "--pane", "", "--pane-pid", "0")
        return (f"FROZEN:{record_id}|pane_gone" if rc == 0
                else f"RECONCILE_FAILED:{record_id}|{out}")

    stamped = observed.frozen == record_id
    ready = observed.standin_ready == record_id
    agent_alive = observed.pane_pid == frozen_ops.int_or_zero(rec.get("pane_pid"))

    if stamped and ready:
        rc, out = frozen_ops.store("freeze-commit", record_id, "--nonce", lease(),
                         "--pane", observed.pane_id,
                         "--pane-pid", str(observed.pane_pid))
        return (f"FROZEN:{record_id}" if rc == 0
                else f"RECONCILE_FAILED:{record_id}|{out}")

    if stamped and observed.pane_dead:
        return _respawn_standin(observed.pane_id, record_id, lease,
                                require_dead=False)

    if agent_alive and not ready:
        # The agent is still running: the freeze died before the respawn. Undo
        # both stamps and put the record back to `live` — captures deleted.
        # The lease FIRST: the two unstamps below are visible to every other
        # observer, so taking them before we know we may act would leave a pane
        # unstamped under a live coordinator's freeze.
        nonce = lease()
        frozen_ops.unset_option(observed.pane_id, FROZEN_OPTION)
        frozen_ops.unset_option(observed.pane_id, STANDIN_READY_OPTION)
        rc, out = frozen_ops.store("freeze-abort", record_id, "--nonce", nonce)
        return (f"LIVE:{record_id}" if rc == 0
                else f"RECONCILE_FAILED:{record_id}|{out}")

    return f"INDETERMINATE:{record_id}|freezing"


def _reconcile_frozen(rec: dict, observed: _Observed | None, lease: _Lease) -> str:
    """The `frozen` rows: keep a gone pane, respawn a dead stand-in."""
    record_id = rec["id"]
    if observed is None:
        return f"KEEP:{record_id}|pane_gone"
    if observed.frozen == record_id and observed.pane_dead:
        # Observed BEFORE the lease: the record may move, or a viewer restart
        # in this very pane, before `_respawn_standin` takes it (t2462_1).
        frozen_ops.pause_at("reconcile_pre_lease")
        return _respawn_standin(observed.pane_id, record_id, lease,
                                require_dead=True)
    return f"KEEP:{record_id}|frozen"


def _reconcile_restoring(
    rec: dict, observed: _Observed | None, lease: _Lease, now: float
) -> str:
    """The `restoring` rows of the §C table.

    The restore COORDINATOR is `lib/agent_restore.py`; this is only the repair
    side, for a restore still pending after its coordinator stops (no
    confirm/abort ran, and no valid startup ack has settled the record). It
    checks the restore using server-observable evidence, takes the lease only
    before it attempts a repair, and may leave the restore pending. It lives
    here because reconcile owns the whole §C table.

    Every branch that gives up ends the same way: `restore-abort` (→ `aborting`,
    still owned by this nonce), then get the STAND-IN back and
    `standin-respawned` (→ `frozen`). The record stays restorable and the
    capture survives — a failed restore must never cost the user the session it
    was trying to bring back.

    Confirming requires POSITIVE evidence: `launch_pid` must be set and must
    equal the observed pid. A viewer, a shell, or an unrelated process in that
    pane is not a restored agent, and the store refuses to treat it as one.
    """
    record_id = rec["id"]
    launch_pid = frozen_ops.int_or_zero(rec.get("launch_pid"))
    standin_pid = frozen_ops.int_or_zero(rec.get("standin_pid"))
    agent_pid = frozen_ops.int_or_zero(rec.get("pane_pid"))
    last_error = rec.get("last_error", "")
    # `last_error` is stamped with the ORIGINAL coordinator's nonce, which is
    # why `rec` must be the PRE-lease read: after `lease-take` the record's
    # `op_nonce` is ours and the prefix would never match.
    mismatch = bool(last_error) and last_error.startswith(
        f"{rec.get('op_nonce', '')}:")
    # The same PRE-lease read is the only place the coordinator's nonce
    # survives, and the attempt mark a gone-pane restore set was derived from
    # it — the lease's own nonce matches no mark. If an earlier reconcile pass
    # leased this record and failed to settle it, this is that pass's nonce
    # instead; `_retire_marks` then recovers the mark from the pane (t2066).
    coordinator_nonce = rec.get("op_nonce", "")

    def _retire_marks(pane_id: str, pane_pid: int) -> str:
        """Every clear, then ONE read-back; the success line's suffix (t2062)."""
        frozen_ops.retire_restore_marks(pane_id, record_id, coordinator_nonce,
                                        pane_pid)
        # Guarded on `launch_pid` in the same dispatch: only the pane this
        # record now tracks gives its mark up, never a recycled `%N` (t1875).
        frozen_ops.clear_restore_attempt_claiming(pane_id, record_id, launch_pid)
        # LAST, after the recovery above: a mark it failed to clear is as left
        # behind as one the nonce-derived clear missed.
        detail = frozen_ops.restore_marks_left(pane_id, record_id, pane_pid)
        return f"|{detail}" if detail else ""

    def _abort_back_to_frozen(pane_id: str | None) -> str:
        nonce = lease()
        rc, out = frozen_ops.store("restore-abort", record_id, "--nonce", nonce)
        if rc != 0:
            return f"RECONCILE_FAILED:{record_id}|{out}"
        if pane_id is None:
            rc, out = frozen_ops.store("standin-respawned", record_id, "--nonce", nonce,
                             "--pane", "", "--pane-pid", "0")
            return (f"STANDIN:{record_id}|pane_gone" if rc == 0
                    else f"RECONCILE_FAILED:{record_id}|{out}")
        return _respawn_standin(pane_id, record_id, lease,
                                require_dead=False)

    if observed is None:
        # The window is gone. Abort and record the gone-pane location so the
        # record stays restorable into a NEW window.
        return _abort_back_to_frozen(None)

    if mismatch:
        # The hook reported a DIFFERENT session in `resume` mode. The record is
        # the coordinator's only return channel, and this is what it said:
        # never liveness-confirm past it.
        return _abort_back_to_frozen(observed.pane_id)

    if observed.pane_dead:
        return _abort_back_to_frozen(observed.pane_id)

    if standin_pid and observed.pane_pid == standin_pid:
        # The viewer is still in the pane: the coordinator died before or during
        # its respawn, whether or not the ready mark survived.
        return _abort_back_to_frozen(observed.pane_id)

    if launch_pid and observed.pane_pid == launch_pid:
        # The replacement agent is here. Confirm only once the ack grace has
        # elapsed — before that the hook may still be about to ack, and a
        # liveness confirm would discard the stronger evidence.
        # Through the shared module (t1705_5, amendment B6): the restore
        # coordinator reads the SAME accessor, so the two engines cannot
        # disagree about how long the hook has to ack. A longer grace here would
        # let reconcile confirm a record its coordinator is still polling for.
        if _epoch(rec.get("state_at", "")) + frozen_ops.restore_ack_grace() > now:
            return f"INDETERMINATE:{record_id}|restoring_ack_grace"
        # The lease FIRST, then re-read (t2040). `mismatch` above came from the
        # PRE-lease snapshot, and the replacement's hook can persist one after
        # that read and before the takeover. `lease-take` carries such an error
        # over to our nonce in the same locked write, and from then on the
        # hook's ack is a NONCE_MISMATCH that writes nothing. So this read is
        # final, and it is the only one that can see that window.
        nonce = lease()
        current = frozen_ops.store_show(record_id)
        if current.get("last_error", "").startswith(f"{nonce}:"):
            return _abort_back_to_frozen(observed.pane_id)
        # A resumed codex holds its rollout open from launch, so its session is
        # provable from the process itself (t2040). The store compares it: a
        # match is a VERIFIED confirm, a mismatch is persisted and aborts. No
        # evidence (not codex, re-pick, not inspectable, no rollout yet) leaves the
        # liveness confirm, which keeps the captures.
        evidence = agent_sessions.codex_resume_evidence(rec, observed.pane_pid)
        if evidence:
            rc, out = frozen_ops.store("restore-confirm", record_id, "--nonce", nonce,
                             "--pane", observed.pane_id,
                             "--pane-pid", str(observed.pane_pid),
                             "--rollout-session", evidence)
            if rc == 0:
                retained = _retire_marks(observed.pane_id, observed.pane_pid)
                return f"LIVE:{record_id}|rollout{retained}"
            if rc == EXIT_SESSION_MISMATCH:
                return _abort_back_to_frozen(observed.pane_id)
            return f"RECONCILE_FAILED:{record_id}|{out}"
        rc, out = frozen_ops.store("restore-confirm", record_id, "--nonce", nonce,
                         "--pane", observed.pane_id,
                         "--pane-pid", str(observed.pane_pid))
        if rc != 0:
            return f"RECONCILE_FAILED:{record_id}|{out}"
        # A confirmed record is `live`: retire the marks NOW, as the
        # coordinator would have (t2045), or the agent cannot be frozen again
        # (`FREEZE_SKIPPED … already frozen`) until `_repair_live_stamp` runs.
        retained = _retire_marks(observed.pane_id, observed.pane_pid)
        return f"LIVE:{record_id}|liveness{retained}"

    if not launch_pid and observed.pane_pid not in (standin_pid, agent_pid):
        # Nothing was recorded as launched and the pane holds something we do
        # not recognise: the respawn may be mid-flight. Indeterminate until
        # TWICE the grace, then give up and put the viewer back.
        if _epoch(rec.get("state_at", "")) + 2 * _stale_grace() > now:
            return f"INDETERMINATE:{record_id}|restoring"
        return _abort_back_to_frozen(observed.pane_id)

    return f"INDETERMINATE:{record_id}|restoring"


def _reconcile_aborting(rec: dict, observed: _Observed | None, lease: _Lease) -> str:
    """The `aborting` rows: get the stand-in back, then `frozen`."""
    record_id = rec["id"]
    if observed is not None and observed.standin_ready == record_id:
        rc, out = frozen_ops.store("standin-respawned", record_id, "--nonce", lease(),
                         "--pane", observed.pane_id,
                         "--pane-pid", str(observed.pane_pid))
        return (f"STANDIN:{record_id}" if rc == 0
                else f"RECONCILE_FAILED:{record_id}|{out}")
    if observed is None:
        rc, out = frozen_ops.store("standin-respawned", record_id, "--nonce", lease(),
                         "--pane", "", "--pane-pid", "0")
        return (f"STANDIN:{record_id}|pane_gone" if rc == 0
                else f"RECONCILE_FAILED:{record_id}|{out}")
    return _respawn_standin(observed.pane_id, record_id, lease,
                            require_dead=False)


def _repair_live_stamp(record_id: str) -> str:
    """The one `live` shape reconcile repairs: the agent's OWN pane still stamped.

    A restore that went `live` but whose stamp clear did not take (t2062) leaves
    a running agent that every consumer reads as a frozen stand-in: `freeze`
    skips it as already frozen, `freeze --all` and the monitors pass it over.
    Nothing else revisits a `live` record, so this pass is the way back.

    Repairs only when the pane runs the very process the record says is its
    agent (`pane_pid`), alive, and stamped with THIS record. A stand-in or a
    reopened viewer runs another process, so a `frozen` record's mounted
    viewer is never touched — nor is any record that is not `live`.

    **Order is the guard.** The stamp is read BEFORE the deciding store read:
    `freeze-begin` moves a record off `live` before its freeze stamps the pane,
    so a stamp seen first and a `live` read after it cannot be an in-flight
    freeze's. The clear is ONE dispatch on the stamp AND that pid: the record id
    is reused across freeze cycles, and a late clear — another pass already
    repaired the pane and the agent was frozen again — must leave the new
    stand-in's stamp alone. Residual (safe direction): a freeze that stamps the
    pane between the store read and the clear, before its respawn, loses the
    stamp; its stamp-guarded respawn then misses, it reports
    `FREEZE_FAILED:respawn`, and the agent is untouched.

    No lease: nothing here writes the store. Returns ``""`` when there is
    nothing to repair (or the pane stopped being this agent's after the clear).
    """
    pane_id = frozen_ops.store_show(record_id).get("pane_id", "")
    if not pane_id:
        return ""
    facts = frozen_ops.pane_facts(pane_id)
    if (facts.get("frozen") != record_id
            or frozen_ops.int_or_zero(facts.get("pane_dead"))):
        return ""
    rec = frozen_ops.store_show(record_id)
    pane_pid = frozen_ops.int_or_zero(rec.get("pane_pid"))
    if (rec.get("state") != agent_sessions.STATE_LIVE
            or rec.get("pane_id", "") != pane_id or not pane_pid
            or frozen_ops.int_or_zero(facts.get("pane_pid")) != pane_pid):
        return ""
    frozen_ops.clear_stamp_if(pane_id, record_id, pane_pid)
    after = frozen_ops.window_facts(pane_id)
    if after is None:
        return f"RECONCILE_FAILED:{record_id}|stale_stamp:unverified"
    if not after or frozen_ops.int_or_zero(after.get("pane_pid")) != pane_pid:
        return ""
    if after.get("frozen") == record_id:
        return f"RECONCILE_FAILED:{record_id}|stale_stamp:retained"
    return f"REPAIRED:{record_id}|stale_stamp"


def _epoch(iso: str) -> float:
    """`agent_sessions`' timestamp parser, reused rather than re-derived."""
    return agent_sessions._epoch(iso or "")


def _stale_grace() -> float:
    """The store's lease grace, honouring its test seam (t1705_4 step 4a)."""
    return agent_sessions._stale_op_grace()


# --- drop -------------------------------------------------------------------


#: The sitrep harvest (t2175_2). Run before a drop deletes the capture, and
#: best-effort after a freeze. Not imported: it is a separate entry point that
#: writes another store through its own writer.
_HARVEST_SH = _SCRIPTS_DIR / "aitask_sitrep_harvest.sh"
#: Budgets (seconds). The drop path runs in a detached `run-shell -b`
#: coordinator, so it can afford the larger one; the freeze path must not hold
#: a `freeze --all` hostage. `AITASK_SITREP_HARVEST_TIMEOUT` overrides both.
HARVEST_TIMEOUT_DROP = 120.0
HARVEST_TIMEOUT_FREEZE = 60.0


def _harvest_timeout(default: float) -> float:
    raw = os.environ.get("AITASK_SITREP_HARVEST_TIMEOUT", "")
    try:
        value = float(raw) if raw else default
    except ValueError:
        return default
    return value if value > 0 else default


def _harvest_record(record_id: str, timeout: float) -> tuple[bool, str]:
    """Run `aitask_sitrep_harvest.sh record <id>`. ``(ok, reason)``; never raises.

    Started in its own process group and KILLED AS A GROUP on timeout, so a
    cancelled harvest leaves no writer running behind the caller's back. A
    cancelled harvest writes no receipt, so the store's `drop` / `purge` gates
    then refuse -- cancellation can only fail closed.
    """
    # TEST SEAM: AITASK_SITREP_HARVEST_CMD replaces the helper path (a test
    # can substitute a deliberately slow command). Production never sets it.
    helper = Path(os.environ.get("AITASK_SITREP_HARVEST_CMD") or _HARVEST_SH)
    if not helper.is_file():
        return False, "harvest helper missing"
    try:
        proc = subprocess.Popen(
            [str(helper), "record", record_id],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True, start_new_session=True,
        )
    except OSError as exc:
        return False, f"spawn:{exc}"
    try:
        out, _ = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proc.pid, 9)
        except OSError:
            pass
        proc.communicate()
        return False, f"timeout after {timeout:g}s"
    last = ""
    for line in (out or "").splitlines():
        if line.startswith(("HARVESTED:", "HARVEST_NONE:", "HARVEST_FAILED:")):
            last = line
    if proc.returncode == 0 and last and not last.startswith("HARVEST_FAILED:"):
        return True, last
    return False, (last.partition("|")[2] if "|" in last else last) or f"exit {proc.returncode}"


def _spawn_harvest_detached(record_id: str) -> bool:
    """Start the post-freeze harvest as an independent process; never wait.

    The freeze verb's callers bound the WHOLE freeze (the monitor allows 90 s
    and reads stdout to EOF), so a synchronous harvest would spend their budget
    and, if they gave up, outlive them untracked. Instead the harvest runs in its
    own session with no inherited stdio -- the caller's pipe closes as soon as
    the `FROZEN:` lines are printed -- and enforces its own budget through
    `harvest-after-freeze` (`_harvest_record`, which kills its process group on
    timeout). It is best-effort: a harvest that never finishes leaves no
    receipt, so the drop / purge gates refuse until one does.
    """
    try:
        subprocess.Popen(
            [sys.executable, str(Path(__file__).resolve()),
             "harvest-after-freeze", record_id],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, start_new_session=True, close_fds=True,
        )
    except OSError:
        return False
    return True


def _spawn_context_sweep() -> None:
    """Start the detached re-pick-context store sweep (t2392); never waited for.

    The `drop` CLI's last action, after its result line: a dropped record can
    leave a retained handoff behind, and this is one of the two triggers (with
    `restore`) that age such leftovers out. `repick_context` is standalone, so
    importing it here does not couple this engine to the restore coordinator.
    """
    try:
        import repick_context
        repick_context.spawn_sweep_detached()
    except Exception:  # noqa: BLE001 — housekeeping must never fail a drop
        pass


def _standin_preflight(record_id: str, pane_id: str, *, probe=None,
                       unknown_detail: str = "preflight:tmux unreachable"
                       ) -> tuple[bool, str, dict | None, tuple[str, str] | None]:
    """drop's read-only steps 0b and 1, shared with close (t2462_1).

    Returns ``(must_kill, verdict, facts, fail)``. ``fail`` is None or
    ``(kind, detail)`` with ``kind`` ``"refused"`` (a live restore survivor)
    or ``"failed"`` (tmux could not answer); each caller turns it into its own
    verb. ``verdict`` / ``facts`` are the probe's answer for ``pane_id``
    (``"none"`` / None when there is no pane id).

    0b. A RESTORE SURVIVOR blocks the operation (t1875): an agent an earlier
    gone-pane restore left running, that no record tracks but this one's
    session. A whole-server scan, not a probe of `pane_id`: the ordinary
    survivor sits in ANOTHER pane — drop would kill nothing and then delete
    the record and its capture while that agent keeps running — and after a
    server restart one can sit at the very `%N` recorded here, stamped like
    the stand-in, where the kill would close it. No race between this scan and
    the store write: only a restore of THIS record can create its survivor,
    which needs the lease the caller holds, and a server restart destroys
    every pane that predates it.

    1. Resolve the target against what the SERVER says, never the record
    alone: `pane_id` is durable but not authoritative (see `drop_record`). A
    present pane is ours to kill only while it carries our stamp — a recycled
    `%N` cannot, because pane options die with the pane (§B).

    ``probe`` is the pane probe, resolved at CALL time (the tests swap
    `frozen_ops` members in place): `frozen_ops.probe_pane` by default, which
    keeps drop byte-identical; close passes `probe_pane_strict`, whose ``gone``
    is positive evidence only. ``unknown_detail`` names an ``unknown`` probe.
    """
    survivors = frozen_ops.find_restore_survivors(record_id)
    if survivors is None:
        return False, "unknown", None, ("failed", "preflight:tmux unreachable")
    live = [hit for hit in survivors if hit["dead"] != "1"]
    if live:
        return False, "present", None, (
            "refused", frozen_ops.survivor_detail(live[0]))
    if not pane_id:
        return False, "none", None, None
    verdict, facts = (probe or frozen_ops.probe_pane)(pane_id)
    if verdict == "unknown":
        return False, "unknown", None, ("failed", unknown_detail)
    must_kill = (verdict == "present" and bool(facts)
                 and facts["frozen"] == record_id)
    return must_kill, verdict, facts, None


def _capture_mismatch(record_id: str, nonce: str, instance: str,
                      digest: str) -> str:
    """Why the record leased with ``nonce`` is not the frozen capture that was
    approved (a ``DROP_REFUSED`` detail), or ``""``.

    `sitrep_focus`'s own leased read (`snapshot` + `check_bound`): the record is
    still ``frozen`` under our lease, at the same freeze instance, and its
    capture has the same bytes. The repository and store are the record's own,
    canonical. Imported here, so a drop without the expectation needs none of it.
    """
    import sitrep_focus
    import sitrep_harvest

    rec = frozen_ops.store_show(record_id)
    if not rec:
        return "record_gone"
    if rec.get("state", "") != agent_sessions.STATE_FROZEN:
        return "not_frozen"
    try:
        root = sitrep_harvest.canonical_root(rec.get("root") or "")[0]
        snap = sitrep_focus.snapshot(
            record_id, root, os.path.join(root, sitrep_harvest.STORE_NAME),
            nonce=nonce)
        sitrep_focus.check_bound(snap, instance, digest)
    except sitrep_harvest.HarvestFailure as exc:
        return f"unverified:root:{exc}"
    except sitrep_focus.Stale as exc:
        return exc.reason
    except sitrep_focus.Refused as exc:
        return f"unverified:{exc}"
    except Exception as exc:  # noqa: BLE001 — unproven is refused, lease freed
        return f"unverified:{type(exc).__name__}"
    return ""


def drop_record(record_id: str, *, skip_harvest: bool = False,
                expect_pane: str = "", expect_standin_pid: int = 0,
                expect_instance: str = "", expect_digest: str = "") -> str:
    """Remove a frozen record, its capture, and its stand-in pane.

    THE ORDER IS THE DESIGN. `drop` deletes the only copy of an agent's output,
    so the irreversible step goes LAST and every intermediate state is one
    reconcile already repairs:

      0. **claim** the record (`lease-take`). Atomic under the store's write
         lock, and it already encapsulates the staleness rule — held by a live
         coordinator => `LEASE_HELD`, held by a dead one => taken over, so a
         crash can never make a record permanently undroppable.
      0a. **harvest** the capture into the repo's sitrep store (t2175_2), with
         the lease held (so no restore can change the capture meanwhile) and
         BEFORE anything is killed: a refused drop must cost the user nothing,
         not even the viewer. Failure or timeout => `DROP_REFUSED:<id>|harvest:`
         with the lease released. The store's own `drop` re-checks the receipt
         (step 3), which is what covers the monitor's kill path.
         ``skip_harvest`` is the explicit user discard.
      0b. **refuse a restore survivor** (t1875) — a whole-server scan for an
         agent a gone-pane restore left running that no record tracks. Deleting
         the record past one leaves that agent with no record at all, and at a
         recycled `%N` the kill below would close it. Refused, not repaired.
      1. **preflight** the live pane inventory to resolve the target. The
         record's `pane_id` is durable but NOT authoritative: `_reconcile_frozen`
         returns `KEEP:<id>|pane_gone` and writes nothing, so after a tmux
         restart every retained record still names a `%N` that no longer exists.
         Keying "nothing to kill" on an empty `pane_id` would make exactly those
         records undroppable.
      1b. **keepalive** (t2495), before anything is killed: a short-lived
         `_ait_drop_*` session (`frozen_ops.keepalive_start`) held until after
         the store write. Drop runs as a detached `run-shell -b` job, and when
         the viewer is the server's last pane its kill empties the server,
         whose exit kills the job before the store write. Taken
         UNCONDITIONALLY: a "would this empty the server?" snapshot cannot see
         another drop running beside this one, and two drops of the server's
         last two windows would each see the other's window and both skip it.
         A keepalive that cannot be set up fails the drop with nothing killed.
      2. **kill** the stand-in PANE — stamp check and kill as ONE `if-shell -F`
         dispatch (`frozen_ops.kill_if_stamped`), so a tmux restart between the
         preflight and the kill cannot hand it a recycled `%N` (t1773, t1783).
         Pane options are pane-scoped and die with the pane, so this retires
         all three stamps with no unstamp step to fail. A failed or declined
         kill changes NOTHING: the user keeps a working viewer and an intact
         capture. **Never `kill-window`** (t2495, the instance-bound drop's rule
         since t2528): choosing it from a sibling count read before the
         dispatch lets a pane joined in between die with the window (reproduced
         on tmux 3.8a — see `frozen_ops.kill_standin_acked`). The window closes
         with its last pane instead, and a minimonitor left alone in it closes
         itself (`MiniMonitorApp._check_auto_close`).
      2a. **verify** with a STRICT read (`frozen_ops.probe_pane_strict`, t2495):
         `kill_if_stamped`'s own after-read counts a failed or malformed reply
         as gone, so a declined kill followed by a failed readback — or a
         server that vanished under this job — would otherwise delete a live
         viewer's record. Only positive absence proceeds; anything else is
         `DROP_FAILED:<id>|kill:…` with everything kept.
      2b. **helpers** (t2088), only once the stand-in is verified gone: the
         shadow / scratchpad panes bound to it. `kill-pane` fires no
         `pane-died`, so cleanup job 1 never retires them on this path. Each
         is its own guarded dispatch (`helper_panes.kill_bound_helpers`) and
         best-effort: a helper left behind never changes the verdict.
      3. **store**, and only after the target is verified gone, with the claimed
         nonce. A `NONCE_MISMATCH` here means somebody minted a new lease while
         we were killing — the record and capture survive, which is the point.

    Losing a replaceable viewer is the right trade against losing the only
    copy of a session's output: do not reorder the store write ahead of the
    kill.

    ``expect_pane`` + ``expect_standin_pid`` (given together, t2528) make this
    an INSTANCE-BOUND drop: see :func:`_drop_record_bound`. Without them every
    step above is exactly as it always was.

    ``expect_instance`` + ``expect_digest`` (given together, and not with the
    pane pair) bind the drop to one CAPTURE instead of one viewer, so they also
    fit a record whose viewer is closed: once the lease is held and before the
    harvest, `_capture_mismatch` must find the approved freeze and bytes, else
    ``DROP_REFUSED`` with the lease released. Nothing after that changes: the
    lease keeps a restore or re-freeze out, and the harvest and the store's own
    receipt check cover the bytes.
    """
    if bool(expect_instance) != bool(expect_digest):
        raise ValueError("expect_instance and expect_digest go together")
    if expect_instance and expect_pane:
        raise ValueError("bind a drop to a pane or to a capture, not both")
    if bool(expect_pane) != bool(expect_standin_pid):
        raise ValueError("expect_pane and expect_standin_pid go together")
    if expect_pane:
        return _drop_record_bound(record_id, skip_harvest=skip_harvest,
                                  expect_pane=expect_pane,
                                  expect_standin_pid=expect_standin_pid)
    lease = _Lease(record_id)
    try:
        _drop_fail_at("claim")
        nonce = lease()
    except _LeaseUnavailable as exc:
        if exc.line.startswith("LEASE_HELD:"):
            return f"DROP_REFUSED:{record_id}|in_flight"
        return f"DROP_FAILED:{record_id}|claim:{exc.line}"
    except frozen_ops.StageFailure as exc:
        return f"DROP_FAILED:{record_id}|{exc.stage}"

    def _release() -> None:
        """Give the claim back so a retry is immediate, not grace-delayed."""
        frozen_ops.store("lease-release", record_id, "--nonce", nonce)

    keep = None
    try:
        if expect_instance:
            why = _capture_mismatch(record_id, nonce, expect_instance,
                                    expect_digest)
            if why:
                _release()
                return f"DROP_REFUSED:{record_id}|{why}"
        if not skip_harvest:
            ok, why = _harvest_record(record_id,
                                      _harvest_timeout(HARVEST_TIMEOUT_DROP))
            if not ok:
                _release()
                return f"DROP_REFUSED:{record_id}|harvest:{why}"
        _drop_fail_at("preflight")
        rec = frozen_ops.store_show(record_id)
        if not rec:
            _release()
            return f"DROP_FAILED:{record_id}|no_record"
        pane_id = rec.get("pane_id", "")

        # 0b. A RESTORE SURVIVOR blocks the drop (t1875): an agent an earlier
        # gone-pane restore left running, that no record tracks but this one's
        # session. A whole-server scan, not a probe of `pane_id`: the ordinary
        # survivor sits in ANOTHER pane — drop would kill nothing and then
        # delete the record and its capture while that agent keeps running —
        # and after a server restart one can sit at the very `%N` recorded here,
        # stamped like the stand-in, where the kill below would close it.
        # No race between this scan and the store write: only a restore of THIS
        # record can create its survivor, which needs the lease held here, and a
        # server restart destroys every pane that predates it.
        must_kill, _verdict, _facts, fail = _standin_preflight(
            record_id, pane_id)
        if fail is not None:
            _release()
            kind, detail = fail
            verb = "DROP_REFUSED" if kind == "refused" else "DROP_FAILED"
            return f"{verb}:{record_id}|{detail}"

        if must_kill:
            _drop_fail_at("kill")
            # 1b.
            keep, why = _drop_keepalive(record_id, nonce)
            if why:
                _release()
                return f"DROP_FAILED:{record_id}|keepalive:{why}"
            frozen_ops.pause_at("drop_keepalive_held")
            # 2. Pane only — never kill-window (see the docstring).
            verdict, why = frozen_ops.kill_if_stamped(
                pane_id, option=FROZEN_OPTION, expect=record_id)

            # 2a. `present` (declined, or the kill did not take), `unknown`
            # (tmux unreachable) and a lenient `gone` the strict read cannot
            # confirm all fail closed: the record and its capture survive.
            _drop_fail_at("verify")
            after, _facts = frozen_ops.probe_pane_strict(pane_id)
            if not (verdict == "gone" and after == "gone"):
                _release()
                if after == "unknown":
                    return f"DROP_FAILED:{record_id}|kill:unverified"
                return (f"DROP_FAILED:{record_id}|kill:pane not verified gone "
                        f"({why or after})")
            kill_bound_helpers(frozen_ops.run, pane_id,
                               frozen_option=FROZEN_OPTION)

        frozen_ops.pause_at("drop_pre_store")
        _drop_fail_at("store")
        rc, out = frozen_ops.store(
            "drop", record_id, "--nonce", nonce,
            *(["--skip-harvest"] if skip_harvest else []))
        if rc == EXIT_NONCE_MISMATCH:
            # Somebody minted a new lease over ours while we were killing. The
            # record and its capture SURVIVE — that is what the leased form
            # buys, and what a snapshotted `(state, op_nonce)` comparison could
            # not: an `aborting -> frozen` recovery clears the nonce and would
            # have restored the identical pair.
            return f"DROP_ABORTED:{record_id}|raced"
        if rc == EXIT_HARVEST_REQUIRED:
            # The receipt step 0a wrote no longer matches the capture (or was
            # never written by a skipped harvest). The record and capture
            # survive; the viewer is already gone, which reconcile keeps as a
            # benign `frozen | pane gone` row.
            _release()
            return f"DROP_REFUSED:{record_id}|harvest:required"
        if rc != 0:
            _release()
            return f"DROP_FAILED:{record_id}|store:{out.strip()}"
        return f"DROPPED:{record_id}"
    except frozen_ops.StageFailure as exc:
        _release()
        return f"DROP_FAILED:{record_id}|{exc.stage}"
    finally:
        # LAST, after the store write: stopping it may end the server.
        frozen_ops.keepalive_stop(keep)


def _drop_keepalive(record_id: str, nonce: str):
    """``(keepalive | None, failure | "")`` for a drop about to kill (t2495).

    Unconditional, unlike close's (`_close_keepalive`): see `drop_record` step
    1b. ``None, ""`` only under the test-only ``AITASKS_CLOSE_NO_KEEPALIVE``.
    """
    if frozen_ops.keepalive_disabled():
        return None, ""
    try:
        return frozen_ops.keepalive_start(record_id, nonce, verb="drop"), ""
    except frozen_ops.KeepaliveError as exc:
        return None, exc.why


def _parse_drop_args(rest: list[str]
                     ) -> tuple[str, bool, str, int] | None:
    """``drop <id> [--skip-harvest] [--expect-pane %N --expect-standin-pid N]``.

    ``(record_id, skip_harvest, expect_pane, expect_standin_pid)``, or None for
    a usage error. Without the expect flags this accepts exactly what the
    grammar always did (`<id>` or `<id> --skip-harvest`, in that order). The
    two expect flags come together, each once, with a ``%N`` pane id and a
    positive pid, and then the record id must be canonical (it reaches a tmux
    format string).
    """
    if not rest:
        return None
    record_id, tail = rest[0], rest[1:]
    if not tail:
        return record_id, False, "", 0
    if tail == ["--skip-harvest"]:
        return record_id, True, "", 0
    skip = False
    expect: dict[str, str] = {}
    i = 0
    while i < len(tail):
        arg = tail[i]
        if arg == "--skip-harvest" and not skip:
            skip = True
            i += 1
            continue
        if arg in ("--expect-pane", "--expect-standin-pid") and arg not in expect:
            if i + 1 >= len(tail):
                return None
            expect[arg] = tail[i + 1]
            i += 2
            continue
        return None
    if set(expect) != {"--expect-pane", "--expect-standin-pid"}:
        return None
    pane, pid_text = expect["--expect-pane"], expect["--expect-standin-pid"]
    if not re.fullmatch(r"%[0-9]+", pane):
        return None
    if not re.fullmatch(r"[1-9][0-9]*", pid_text):
        return None
    if not agent_sessions.valid_id(record_id):
        return None
    return record_id, skip, pane, int(pid_text)


def _split_capture_expectation(rest: list[str]
                               ) -> tuple[list[str], str, str] | None:
    """Take ``--expect-instance <token> --expect-digest <sha256>`` out of a
    drop's arguments: ``(the other arguments, instance, digest)``, both ``""``
    when neither is given, or None for a usage error. The two come together,
    each once, never with the pane pair; the rest is `_parse_drop_args`'s."""
    names = ("--expect-instance", "--expect-digest")
    if not any(arg in names for arg in rest):
        return rest, "", ""
    import sitrep_focus
    found: dict[str, str] = {}
    others: list[str] = []
    i = 0
    while i < len(rest):
        if rest[i] in names:
            if rest[i] in found or i + 1 >= len(rest):
                return None
            found[rest[i]] = rest[i + 1]
            i += 2
            continue
        others.append(rest[i])
        i += 1
    if (set(found) != set(names) or "--expect-pane" in others
            or not others or not agent_sessions.valid_id(others[0])
            or not sitrep_focus.INSTANCE_RE.match(found[names[0]])
            or not sitrep_focus.DIGEST_RE.match(found[names[1]])):
        return None
    return others, found[names[0]], found[names[1]]


def _bound_store_check(record_id: str, rec: dict | None, expect_pane: str,
                       expect_standin_pid: int) -> str | None:
    """The store half of the instance check: a failure line, or None on match."""
    if not rec:
        return f"DROP_FAILED:{record_id}|no_record"
    if rec.get("state", "") != agent_sessions.STATE_FROZEN:
        return f"DROP_REFUSED:{record_id}|not_frozen"
    if (rec.get("pane_id", "") != expect_pane
            or frozen_ops.int_or_zero(rec.get("standin_pid"))
            != expect_standin_pid):
        return f"DROP_REFUSED:{record_id}|instance_changed"
    return None


def _bound_live_check(record_id: str, expect_pane: str,
                      expect_standin_pid: int) -> tuple[str | None, str]:
    """``(failure line | None, window_id)`` from `frozen_ops.standin_identity`."""
    verdict, window_id = frozen_ops.standin_identity(
        expect_pane, record_id, expect_standin_pid)
    if verdict == "match":
        return None, window_id
    if verdict == "mismatch":
        return f"DROP_REFUSED:{record_id}|instance_changed", ""
    return f"DROP_FAILED:{record_id}|instance:unverified", ""


def _drop_record_bound(record_id: str, *, skip_harvest: bool,
                       expect_pane: str, expect_standin_pid: int) -> str:
    """The INSTANCE-BOUND drop (t2528): only the frozen viewer the user approved.

    An opt-in drop from a pick flow is approved against ``(record id, pane id,
    stand-in pid)`` — the identity `frozen_sitrep.instance_of` uses — and runs
    seconds later in a detached job. A record id alone cannot carry that
    approval: a restore + re-freeze keeps it, and an IN-PLACE restore sets the
    record ``live`` with the very same ``pane_id`` / ``standin_pid`` and clears
    the stamp. The bare path would then see nothing to kill and delete a live
    agent's record and its retained capture. So, on top of the bare drop's
    claim / harvest / survivor scan / nonce-gated store write:

      0c. **after the claim, before harvest**: the store record is ``frozen``
          with ``pane_id == expect_pane`` and ``standin_pid ==
          expect_standin_pid``, and the live pane is that instance
          (`frozen_ops.standin_identity`: stamped, same pid, not dead).
          ``not_frozen`` / ``instance_changed`` refuse; an unreadable tmux
          fails. Nothing has been touched yet.
      0d. **after harvest** (which can take seconds): the same two checks
          again, then the survivor scan, and the preflight must say
          ``must_kill``. A lost or unstamped viewer refuses here — it never
          falls through to the store delete, as a bare drop's stale location
          does.
      4a. the **keepalive** (`_drop_keepalive`, unconditional since t2495 —
          see `drop_record` step 1b), so the kill's ack can always be read
          back and the store write always runs.
      5.  **pane-only, acknowledged kill** (`frozen_ops.kill_standin_acked`):
          never ``kill-window``, bound to the stamp, the stand-in pid and the
          window the 0d read saw. A window left holding only its minimonitor
          is that app's to close (its solitude auto-close).
      0e. **only a ``killed`` verdict** reaches the bound helpers and the
          store write; anything else is ``DROP_FAILED`` with the record, the
          capture and the window untouched.

    What the lease covers between those reads: restore and re-freeze both need
    it, and the nonce-gated store write aborts if it was taken over. What it
    cannot cover — the tmux side changing — is what 0d and the kill's own
    condition re-read.
    """
    lease = _Lease(record_id)
    try:
        _drop_fail_at("claim")
        nonce = lease()
    except _LeaseUnavailable as exc:
        if exc.line.startswith("LEASE_HELD:"):
            return f"DROP_REFUSED:{record_id}|in_flight"
        return f"DROP_FAILED:{record_id}|claim:{exc.line}"
    except frozen_ops.StageFailure as exc:
        return f"DROP_FAILED:{record_id}|{exc.stage}"

    def _release() -> None:
        frozen_ops.store("lease-release", record_id, "--nonce", nonce)

    def _instance(stage: str) -> tuple[str | None, str]:
        _drop_fail_at(stage)
        fail = _bound_store_check(record_id, frozen_ops.store_show(record_id),
                                  expect_pane, expect_standin_pid)
        if fail is not None:
            return fail, ""
        return _bound_live_check(record_id, expect_pane, expect_standin_pid)

    keep = None
    try:
        # 0c.
        line, _window = _instance("expect")
        if line is not None:
            _release()
            return line

        if not skip_harvest:
            ok, why = _harvest_record(record_id,
                                      _harvest_timeout(HARVEST_TIMEOUT_DROP))
            if not ok:
                _release()
                return f"DROP_REFUSED:{record_id}|harvest:{why}"
        frozen_ops.pause_at("drop_expect_post_harvest")

        # 0d.
        line, window_id = _instance("preflight")
        if line is not None:
            _release()
            return line
        must_kill, _verdict, _facts, fail = _standin_preflight(
            record_id, expect_pane, probe=frozen_ops.probe_pane_strict,
            unknown_detail="preflight:pane state unverified")
        if fail is not None:
            _release()
            kind, detail = fail
            verb = "DROP_REFUSED" if kind == "refused" else "DROP_FAILED"
            return f"{verb}:{record_id}|{detail}"
        if not must_kill:
            _release()
            return f"DROP_REFUSED:{record_id}|instance_changed"
        frozen_ops.pause_at("drop_expect_post_revalidate")

        # 4a.
        keep, why = _drop_keepalive(record_id, nonce)
        if why:
            _release()
            return f"DROP_FAILED:{record_id}|keepalive:{why}"

        # 5.
        _drop_fail_at("kill")
        frozen_ops.pause_at("drop_expect_pre_kill")
        verdict, why = frozen_ops.kill_standin_acked(
            expect_pane, record_id=record_id, pid=expect_standin_pid,
            window_id=window_id)

        # 0e.
        _drop_fail_at("verify")
        if verdict != "killed":
            _release()
            return f"DROP_FAILED:{record_id}|kill:{verdict}:{why}"
        kill_bound_helpers(frozen_ops.run, expect_pane,
                           frozen_option=FROZEN_OPTION)

        frozen_ops.pause_at("drop_pre_store")
        _drop_fail_at("store")
        rc, out = frozen_ops.store(
            "drop", record_id, "--nonce", nonce,
            *(["--skip-harvest"] if skip_harvest else []))
        if rc == EXIT_NONCE_MISMATCH:
            return f"DROP_ABORTED:{record_id}|raced"
        if rc == EXIT_HARVEST_REQUIRED:
            _release()
            return f"DROP_REFUSED:{record_id}|harvest:required"
        if rc != 0:
            _release()
            return f"DROP_FAILED:{record_id}|store:{out.strip()}"
        return f"DROPPED:{record_id}"
    except frozen_ops.StageFailure as exc:
        _release()
        return f"DROP_FAILED:{record_id}|{exc.stage}"
    finally:
        frozen_ops.keepalive_stop(keep)


# --- close (t2462_1) ----------------------------------------------------------


def close_record(record_id: str, *, expect_pane: str | None = None) -> str:
    """Close a frozen record's viewer: its window's minimonitor, then the viewer.

    The record stays `frozen` with its location cleared, and its capture stays
    (no harvest, nothing deleted): `reopen` brings the viewer back. It never
    runs `kill-window` — the window goes with its last pane.

    THE ORDER IS THE DESIGN, as in `drop_record`:

      1. **claim** (`lease-take`): `LEASE_HELD` → ``CLOSE_REFUSED:<id>|in_flight``.
      2. the record must exist and be `frozen`; with ``expect_pane`` (the pane
         `q` runs in, or the census pane F shows) it must still track exactly
         that pane, else ``CLOSE_REFUSED:<id>|not_tracked_pane`` with nothing
         touched. Every kill below names that same pane, stamp-guarded.
      3. **preflight** (`_standin_preflight` with the STRICT probe): a restore
         survivor refuses; an inconclusive probe fails with the location kept.
         No pane → ``CLOSE_SKIPPED:<id>|already_closed``. A pane verified gone,
         or present without our stamp (a recycled ``%N``), is a stale location:
         straight to the write → ``CLOSED:<id>|already_gone``. Only a verified
         gone pane gets the bound-helper sweep (no live pane can be bound to an
         id that no longer exists; a recycled one can).
      4. **minimonitor**, as a gate: a verified window snapshot, then
         `frozen_ops.close_minimonitor`. Only ``closed`` / ``none`` /
         ``kept:other_agents`` go on; anything else is a retryable
         ``CLOSE_FAILED:<id>|minimonitor:<verdict>`` with the viewer untouched.
      5. **keepalive**: if the viewer and its bound helpers are the server's
         last panes, a short-lived session holds the server up until the
         record is saved (`frozen_ops.keepalive_start`). Removed LAST, on every
         path.
      6. **kill** the viewer: stamp-guarded AND bound to the snapshot's window
         (a viewer moved after its minimonitor was judged is not killed in its
         new window), then a strict probe. Gone only when both say so; a viewer
         found in another window is ``kill:viewer_moved``. Then the helpers
         bound to it.
      7. **store**: ``standin-respawned --pane ""`` — reconcile's gone-pane
         write, a legal `frozen → frozen` that releases the lease.

    Every crash point leaves a state a retry repairs: before the minimonitor
    kill nothing changed; after it, a viewer without a minimonitor (a normal
    shape); after the viewer kill, a record naming a gone pane (the
    ``already_gone`` retry sweeps helpers and writes).
    """
    lease = _Lease(record_id)
    try:
        _close_fail_at("claim")
        nonce = lease()
    except _LeaseUnavailable as exc:
        if exc.line.startswith("LEASE_HELD:"):
            return f"CLOSE_REFUSED:{record_id}|in_flight"
        return f"CLOSE_FAILED:{record_id}|claim:{exc.line}"
    except frozen_ops.StageFailure as exc:
        return f"CLOSE_FAILED:{record_id}|{exc.stage}"

    def _release() -> None:
        frozen_ops.store("lease-release", record_id, "--nonce", nonce)

    keep = None
    mv = ""
    try:
        rec = frozen_ops.store_show(record_id)
        if not rec:
            _release()
            return f"CLOSE_FAILED:{record_id}|no_record"
        state = rec.get("state", "")
        if state != agent_sessions.STATE_FROZEN:
            _release()
            return f"CLOSE_SKIPPED:{record_id}|state:{state}"
        pane_id = rec.get("pane_id", "")
        if expect_pane is not None and pane_id != expect_pane:
            _release()
            return f"CLOSE_REFUSED:{record_id}|not_tracked_pane"

        _close_fail_at("preflight")
        must_kill, verdict, _facts, fail = _standin_preflight(
            record_id, pane_id, probe=frozen_ops.probe_pane_strict,
            unknown_detail="preflight:pane state unverified")
        if fail is not None:
            _release()
            kind, detail = fail
            verb = "CLOSE_REFUSED" if kind == "refused" else "CLOSE_FAILED"
            return f"{verb}:{record_id}|{detail}"
        if not pane_id:
            _release()
            return f"CLOSE_SKIPPED:{record_id}|already_closed"

        if not must_kill:
            # A stale location. Only a VERIFIED gone pane gets the sweep, and
            # the sweep may remove the server's last panes: hold it up first.
            if verdict == "gone":
                keep, why = _close_keepalive(record_id, nonce, pane_id,
                                             include_target=False)
                if why:
                    _release()
                    return f"CLOSE_FAILED:{record_id}|keepalive:{why}"
                kill_bound_helpers(frozen_ops.run, pane_id,
                                   frozen_option=FROZEN_OPTION)
            return _close_commit(record_id, nonce, f"CLOSED:{record_id}|already_gone")

        # --- the window's minimonitor, as a gate ---------------------------
        _close_fail_at("minimonitor")
        sv, snap = frozen_ops.window_snapshot(pane_id, expect_stamp=record_id)
        if sv != "ok":
            _release()
            return f"CLOSE_FAILED:{record_id}|minimonitor:unknown:{snap}"
        mv, _mm_pane = frozen_ops.close_minimonitor(snap, exclude={pane_id})
        if mv not in _CLOSE_MINIMONITOR_OK:
            _release()
            return f"CLOSE_FAILED:{record_id}|minimonitor:{mv}"

        # --- hold the server up if these are its last panes ----------------
        keep, why = _close_keepalive(record_id, nonce, pane_id,
                                     include_target=True)
        if why:
            _release()
            return f"CLOSE_FAILED:{record_id}|keepalive:{why}|minimonitor:{mv}"
        frozen_ops.pause_at("close_keepalive_held")

        # --- the viewer ----------------------------------------------------
        frozen_ops.pause_at("close_pre_kill")
        _close_fail_at("kill")
        kv, kwhy = frozen_ops.kill_if_stamped(
            pane_id, option=FROZEN_OPTION, expect=record_id, window=False,
            window_id=snap.window_id)
        after, facts = frozen_ops.probe_pane_strict(pane_id)
        if not (kv == "gone" and after == "gone"):
            if (after == "present" and facts
                    and facts.get("frozen") == record_id
                    and facts.get("window_id") != snap.window_id):
                why = "viewer_moved"
            elif after == "unknown":
                why = "unverified"
            elif kv == "gone":
                why = "pane not verified gone(present)"
            else:
                why = kwhy or kv
            _release()
            return f"CLOSE_FAILED:{record_id}|kill:{why}|minimonitor:{mv}"
        kill_bound_helpers(frozen_ops.run, pane_id, frozen_option=FROZEN_OPTION)
        return _close_commit(record_id, nonce,
                             f"CLOSED:{record_id}|{pane_id}|minimonitor:{mv}")
    except frozen_ops.StageFailure as exc:
        _release()
        suffix = f"|minimonitor:{mv}" if mv else ""
        return f"CLOSE_FAILED:{record_id}|{exc.stage}{suffix}"
    finally:
        frozen_ops.keepalive_stop(keep)


def _close_keepalive(record_id: str, nonce: str, pane_id: str, *,
                     include_target: bool):
    """``(keepalive | None, failure | "")`` for the removals close is about to make."""
    if frozen_ops.keepalive_disabled():
        return None, ""
    needed = frozen_ops.keepalive_needed(pane_id, include_target=include_target)
    if needed is None:
        return None, "unverified"
    if not needed:
        return None, ""
    try:
        return frozen_ops.keepalive_start(record_id, nonce), ""
    except frozen_ops.KeepaliveError as exc:
        return None, exc.why


def _close_commit(record_id: str, nonce: str, success: str) -> str:
    """close's store write: the gone-pane pair, which also releases the lease."""
    frozen_ops.pause_at("close_pre_store")
    _close_fail_at("store")
    rc, out = frozen_ops.store("standin-respawned", record_id, "--nonce", nonce,
                               "--pane", "", "--pane-pid", "0")
    if rc == EXIT_NONCE_MISMATCH:
        return f"CLOSE_ABORTED:{record_id}|raced"
    if rc != 0:
        frozen_ops.store("lease-release", record_id, "--nonce", nonce)
        return f"CLOSE_FAILED:{record_id}|store:{out.strip()}"
    return success


def close_root(root: str) -> list[str]:
    """Close every frozen viewer of ``root``. One line per record.

    Records with no location are already closed and are reported without a
    lease (`lease-take` writes). The listing is the store's own `--root`
    filter; `agent_freeze` does not import the reopen census (it imports
    `agent_restore`, which this module must not).
    """
    records = frozen_ops.store_records("--state", agent_sessions.STATE_FROZEN,
                                       "--root", root)
    if records is None:
        return ["CLOSE_FAILED:*|store unreadable"]
    lines = []
    for rec in records:
        rid = rec.get("id", "")
        if not agent_sessions.valid_id(rid):
            continue
        if not rec.get("pane_id", ""):
            lines.append(f"CLOSE_SKIPPED:{rid}|already_closed")
            continue
        lines.append(close_record(rid))
    return lines


_CLOSE_USAGE = ("usage: agent_freeze.py close <record-id> [--expect-pane %N]"
                " | close <record-id> <record-id>... | close --root <path>")
_CLOSE_FAILURE_PREFIXES = ("CLOSE_FAILED:", "CLOSE_REFUSED:", "CLOSE_ABORTED:")


def _close_main(rest: list[str]) -> int:
    args = list(rest)
    if args[:1] == ["--root"]:
        if len(args) != 2 or not args[1]:
            print(_CLOSE_USAGE, file=sys.stderr)
            return 2
        lines = close_root(os.path.realpath(args[1]))
    else:
        expect = None
        if "--expect-pane" in args:
            i = args.index("--expect-pane")
            if i + 1 >= len(args) or not re.fullmatch(r"%[0-9]+", args[i + 1]):
                print(_CLOSE_USAGE, file=sys.stderr)
                return 2
            expect = args[i + 1]
            args = args[:i] + args[i + 2:]
        if (not args or not all(agent_sessions.valid_id(a) for a in args)
                or (expect is not None and len(args) != 1)):
            print(_CLOSE_USAGE, file=sys.stderr)
            return 2
        lines = [close_record(a, expect_pane=expect) for a in args]
    for line in lines:
        print(line)
    return 1 if any(ln.startswith(_CLOSE_FAILURE_PREFIXES) for ln in lines) else 0


def reconcile() -> list[str]:
    """Resolve every non-`live` record from server-observable facts (§C).

    Plus ONE `live` shape: a record whose own agent pane still carries its
    frozen stamp, which only this pass can repair (`_repair_live_stamp`, t2062).

    Idempotent and safe to call every 600 s (t1705_7 dispatches it from the
    monitor maintenance tick). Returns the wire lines it produced.

    The whole §C table is here, `restoring` rows included, even though the
    restore COORDINATOR is `lib/agent_restore.py`, which creates `restoring`
    records through `restore-begin`. Such a record is normally settled directly:
    by the coordinator's own confirm/abort, or by a valid startup ack from the
    relaunched agent (`upsert --restore-of`: the nonce must match, and in resume
    mode so must the previous session id), which makes it `live` and clears the
    lease. For a restore still pending after its coordinator stops — including
    an agent that survived but has not acked yet (interactive codex acks only at
    its first turn) — reconcile checks it using server-observable evidence,
    takes the lease only before it attempts a repair, and may leave the restore
    pending.
    """
    lines: list[str] = []
    now = agent_sessions._now()

    # 1. One explicitly targeted pass per session; remember which SUCCEEDED.
    roots: dict[str, bool] = {}
    panes_by_root: dict[str, list[_Observed]] = {}
    observed_by_pane: dict[str, _Observed] = {}
    for session in discover_aitasks_sessions():
        root = os.path.realpath(str(session.project_root))
        ok, panes = _enumerate_session(session.session)
        # A root covered by two sessions is fully observed only if BOTH
        # enumerations succeeded — `and` never upgrades a prior failure.
        roots[root] = roots.get(root, True) and ok
        if not ok:
            continue
        panes_by_root.setdefault(root, []).extend(panes)
        for pane in panes:
            observed_by_pane[pane.pane_id] = pane
    stamped_ids = {p.frozen for p in observed_by_pane.values() if p.frozen}

    # 2. Apply the §C table to every non-`live` record whose lease is takeable,
    #    and repair a `live` record whose own pane kept its stamp.
    rc, out = frozen_ops.store("list")
    if rc != 0:
        lines.append(f"RECONCILE_FAILED:list|{out}")
    else:
        for line in out.splitlines():
            if not line.startswith("SESSION:"):
                continue
            fields = line[len("SESSION:"):].split("|")
            if len(fields) < 2:
                continue
            record_id, state = fields[0], fields[1]
            if state == agent_sessions.STATE_LIVE:
                # Only a record some observed pane is stamped with can be the
                # stale-stamp shape: every other `live` record costs no read.
                if record_id in stamped_ids:
                    repaired = _repair_live_stamp(record_id)
                    if repaired:
                        lines.append(repaired)
                continue
            # READ BEFORE LEASING. `lease-take` overwrites `op_nonce`, and the
            # `restoring` mismatch row matches `last_error` against the ORIGINAL
            # coordinator's nonce — after a lease that comparison can never
            # match, and a reported session mismatch would be silently ignored.
            rec = frozen_ops.store_show(record_id)
            if not rec:
                continue
            observed = observed_by_pane.get(rec.get("pane_id", ""))
            # LAZY: the handlers take the lease only if they are about to issue
            # a verb, so a healthy `frozen` record is observed and reported
            # without being written to. See `_Lease`.
            lease = _Lease(record_id)
            try:
                if state == agent_sessions.STATE_FREEZING:
                    lines.append(_reconcile_freezing(rec, observed, lease))
                elif state == agent_sessions.STATE_FROZEN:
                    lines.append(_reconcile_frozen(rec, observed, lease))
                elif state == agent_sessions.STATE_RESTORING:
                    lines.append(_reconcile_restoring(rec, observed, lease, now))
                elif state == agent_sessions.STATE_ABORTING:
                    lines.append(_reconcile_aborting(rec, observed, lease))
            except _LeaseUnavailable as exc:
                # A live coordinator owns this record (or the store refused).
                # Reported, never worked around.
                lines.append(exc.line)

    # 3. Retire dead records. LAST, so the repairs above are already reflected.
    obs_path = _write_observation(roots, panes_by_root)
    try:
        rc, out = frozen_ops.store("purge", "--observed", obs_path)
        if rc == 0:
            lines.extend(out.splitlines())
        else:
            lines.append(f"RECONCILE_FAILED:purge|{out}")
    finally:
        try:
            os.unlink(obs_path)
        except OSError:
            pass
    return lines


# --- CLI --------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        print("usage: agent_freeze.py freeze <pane>|--all | drop <id> | "
              "close <id> [--expect-pane %N] | close --root <path> | reconcile",
              file=sys.stderr)
        return 2
    verb, rest = argv[0], argv[1:]

    if verb == "freeze":
        # VALIDATE THE WHOLE GRAMMAR BEFORE ENUMERATING OR MUTATING ANYTHING.
        #
        # This used to dispatch on `rest[0]` alone and silently ignore every
        # trailing argument, which made `freeze --all --dry-rnu` a REAL freeze of
        # every agent on the machine and `freeze <pane> --dry-run` a real freeze
        # of that pane. Nothing here rejected them: the only thing that did was
        # the wrapper's `[ $# -eq 2 ]` arity gate, and `--dry-run` needs that gate
        # relaxed. So the rejection has to move here, and it has to cover the
        # whole grammar rather than just recognising one new spelling.
        #
        # Supported, exhaustively:
        #     freeze --all
        #     freeze --all --dry-run
        #     freeze <pane_id>            (never `-`-prefixed)
        args = list(rest)
        dry_run = False
        if args and args[-1] == "--dry-run":
            dry_run = True
            args = args[:-1]
        target = args[0] if len(args) == 1 else None
        if (target is None
                or (target != "--all" and target.startswith("-"))
                or (dry_run and target != "--all")):
            print("usage: agent_freeze.py freeze <pane_id> | --all "
                  "[--dry-run]", file=sys.stderr)
            return 2

        if dry_run:
            # Reuses `freeze_all`'s OWN eligibility rule rather than restating
            # it, so a caller's confirmation count can never drift from what the
            # button actually does.
            eligible = freeze_all_eligible()
            for pane in eligible:
                print(f"WOULD_FREEZE:{pane.pane_id}|{pane.session_name}"
                      f"|{pane.window_name}")
            print(f"FREEZE_ELIGIBLE:{len(eligible)}")
            return 0

        results = freeze_all() if target == "--all" else [freeze_pane(target)]
        for result in results:
            print(result.line)
        sys.stdout.flush()
        # Best-effort sitrep harvest (t2175_2), DETACHED so no freeze caller
        # waits on it (see `_spawn_harvest_detached`). Never changes the exit
        # status: a failed harvest only means the later drop/purge gates
        # refuse until one succeeds.
        for result in results:
            if result.ok and result.record_id:
                _spawn_harvest_detached(result.record_id)
        # An empty batch is a success: there was nothing to freeze.
        return 0 if all(r.ok for r in results) else 1

    if verb == "harvest-after-freeze":
        # Internal: the detached half of the freeze verb. Its own budget, its
        # own process group; the result is the receipt (or its absence).
        if len(rest) != 1 or not re.match(r"^[0-9a-f]{8}$", rest[0]):
            print("usage: agent_freeze.py harvest-after-freeze <record-id>",
                  file=sys.stderr)
            return 2
        ok, _why = _harvest_record(rest[0], _harvest_timeout(HARVEST_TIMEOUT_FREEZE))
        return 0 if ok else 1

    if verb == "drop":
        split = _split_capture_expectation(rest)
        parsed = _parse_drop_args(split[0]) if split is not None else None
        if parsed is None:
            print("usage: agent_freeze.py drop <record-id> [--skip-harvest] "
                  "[--expect-pane %N --expect-standin-pid N | "
                  "--expect-instance TOKEN --expect-digest SHA256]",
                  file=sys.stderr)
            return 2
        record_id, skip, expect_pane, expect_pid = parsed
        line = drop_record(record_id, skip_harvest=skip,
                           expect_pane=expect_pane,
                           expect_standin_pid=expect_pid,
                           expect_instance=split[1], expect_digest=split[2])
        print(line)
        sys.stdout.flush()
        _spawn_context_sweep()          # the last action, never waited for
        return 0 if line.startswith("DROPPED:") else 1

    if verb == "close":
        return _close_main(rest)

    if verb == "reconcile":
        for line in reconcile():
            print(line)
        return 0

    print(f"unknown verb: {verb}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
