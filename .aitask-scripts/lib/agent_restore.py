#!/usr/bin/env python3
"""Restore coordinator for frozen code agents (t1705_5).

Turns a frozen stand-in pane back into a running code agent: relaunch the
captured session with `claude --resume <sid>` / `codex resume <sid>` (or, with
``--repick``, a fresh `/aitask-pick <task_id>`), then wait for a **verified
acknowledgement** that the agent which came up is the one that was asked for.

Two entry points, both reached through `aitask_frozen.sh restore`:

* :func:`restore`     — one record, the §D two-phase transaction below;
* :func:`restore_all` — every `frozen` record, sequentially; one failure never
  stops the batch.

THREE PROPERTIES MAKE THIS SAFE, and each one is easy to break:

1. **A restore never runs inside the pane it replaces.** The caller detaches it
   with ``run-shell -b``, which t1705_1 measured to outlive the pane that
   started it, so this process survives respawning the very pane its caller was
   in. There is deliberately no ``setsid``: ``run-shell -b`` already detaches,
   and staying in the foreground means a shell user sees the result line.
2. **tmux accepting the respawn proves nothing.** `respawn-pane` succeeds
   whether the agent starts, exits instantly, or resumes the *wrong* session.
   Evidence is the resumed session id, compared by the store against the one
   asked for, from one of two sources:

   * the replacement's own SessionStart hook, which forwards the record id and
     nonce (``ack=hook``);
   * for a codex resume, the rollout the launched process holds open
     (``ack=rollout``, t2040). Interactive codex fires its hook only at the
     user's first turn, so it never acks within the grace. But a process
     started with `codex resume <sid>` holds that session's rollout from
     launch. `codex_session_for_pid` verifies argv0 is codex, reads only that
     process's own fds and refuses to choose between two sessions. The pid is
     the ``launch_pid`` the nonce-bound `restore-launched` recorded, and the
     store compares the session exactly as it compares a hook's. A resume that
     silently started another session holds a different id (an abort) or none
     (no evidence, so liveness as before).

   That is why the captures are deleted **only** on a verified ack; a liveness
   confirm keeps them.
3. **A REFUSED store verb is not a failure.** Every transitional verb is
   state-guarded, and the replacement agent's hook can legitimately win the race
   and move the record `restoring -> live` before this process finishes its
   `display-message` round-trip. `restore-launched` is then refused with
   ``TRANSITION_REFUSED``. Reading that as failure would send this code down the
   rollback branch and ``respawn-pane -k`` the pane back to the stand-in —
   **killing an agent that was just successfully restored**, which is strictly
   worse than never restoring at all. So: check the exit status of every store
   verb, and on any non-zero exit RE-READ the record before deciding anything.

The store's wire protocol and all tmux plumbing come from the SHARED module
`lib/agent_frozen_ops.py` (t1738), which the freeze engine imports too, so the
two engines cannot fork the protocol. Those helpers are called **through the
module** (``frozen_ops.store(...)``) and never import-aliased: the tests swap
``agent_frozen_ops.store`` and ``agent_frozen_ops._TMUX`` in place, and an alias
would bind the original object and miss the swap. `tests/test_agent_frozen_ops.py`
enforces that rule against this module by name.

This module must NOT import `agent_freeze`. Reconcile is the repair side and has
to settle abandoned restores with no coordinator present; the dependency arrow
runs one way, into `agent_frozen_ops` only. (That is also why the ack grace lives
there — parent-plan amendment B6.)

WHERE A GONE-PANE RESTORE LANDS (t1784). With the recorded pane gone, the
replacement starts in a new window of the project's own tmux session. After a
server restart there may be none, so `_launch_into_new_window` creates it
through `tmux_bootstrap.sh --create-only` — and uses only a session discovery
attributed to the root before anything changed, or one this call created. A
session name already held by another project is refused and left untouched,
never adopted: discovery's registry fallback would otherwise let a clobbered
`AITASKS_PROJECT_<session>` entry hand this restore a stranger's session.

PARTIAL LAUNCHES AND SURVIVORS (t1875). A new-window launch can half-succeed:
tmux creates the window but its `-P` answer is lost, or the gateway times out
(rc -1) after the server already acted. So the window is created under a
per-attempt NAME, identified by that name when the answer is unusable, then
stamped and given a per-attempt MARK before it is renamed — see the protocol
comment above `_launch_into_new_window`. Once identified, the new pane IS the
attempt's pane: a rollback puts the stand-in back into it, as on the same-pane
branch. Anything a failure still leaves behind is a *restore survivor* — an
agent no record tracks — and `restore` refuses to launch past one (a
whole-server scan, before the recorded-pane probe and again under the lease),
as do `agent_reopen` and `agent_freeze.drop_record`: acting past a survivor
would either start a second agent on its session or mistake it for a viewer.

RE-PICK WITH CONTEXT (t2392_2). ``restore <id> --repick --with-context`` relaunches
a fresh `/aitask-pick` that can read a quoted digest of the frozen session:

* **Support gate, read-only, before anything is written** (:func:`context_blocker`):
  the agent the re-pick will ACTUALLY launch — read off the command's own
  ``env AITASK_AGENT_STRING=<v>`` prefix by :func:`repick_launch`, never the
  record's kind — must be a consumer (`CONTEXT_CONSUMER_KINDS`), and the
  record's root must ship that kind's consumer (`CONTEXT_CONSUMER_MARKERS[kind]`,
  plus the versioned tokens in `CONTEXT_CONSUMER_CAPABILITIES[kind]`). A refusal
  is ``RESTORE_FAILED:<id>|context_unsupported:<…>``; it never silently
  downgrades to a plain re-pick.
* **Build + publish under the lease** (:func:`_prepare_context`): after the
  under-lease survivor scan, from a bounded RE-READ of the record, through
  `repick_context.prepare_context`, all within one
  `agent_frozen_ops.CONTEXT_BUILD_BUDGET`. Any failure continues the re-pick
  without context (a ``WARNING`` on stderr); only a published digest sets
  ``AITASK_RESTORE_CONTEXT=1``.
* **Disposal follows positive evidence** (:class:`_Attempt`): one
  ``replacement`` fact per launch candidate, changed only where a call site
  KNOWS nothing started (``none``) or a started replacement was removed
  (``removed``). The handoff is discarded only when every candidate has such
  evidence; anything uncertain keeps it for the replacement that may be reading
  it, and expiry or the workflow's own release removes it later.
* **The detached sweep is the CLI's last action** (:func:`_spawn_sweep`): after
  the final result line, never waited for.

Plain ``R`` / ``--repick`` are untouched: the context path adds keyword
arguments only when context was asked for, so a plain restore makes exactly
the calls it always made.

Test seams, honoured **only** under ``AITASKS_TEST_MODE=1``:

* ``AITASKS_RESTORE_FAIL_AT=begin|respawn|ack`` — raise at that stage. Bound from
  the shared factory to THIS engine's variable so a freeze-engine injection
  cannot fire here and vice versa;
* ``AITASKS_RESTORE_FAIL_AT=<stage>[,<stage>…]`` for the gone-pane launch —
  ``launch_uncertain`` (dispatch ``new-window``, then report rc -1 with no
  output), ``identify`` (discard the ``-P`` answer), ``lookup`` (the name lookup
  reports tmux unreachable), ``stamp`` (the stamp+mark dispatch does not run),
  ``cleanup`` (the guarded kill is skipped and reported ``present``) and
  ``abandon`` (return an error after the rename with NO cleanup — the end state
  of a coordinator that died there);
* ``AITASKS_FROZEN_PAUSE_AT=respawn|ack|aborting`` — ``SIGSTOP`` this process
  there, so a test can run a concurrent ``reconcile`` against a held lease. The
  ``ack`` stage is the strongest of the three: `launch_pid` is already recorded
  and the replacement is running, so reconcile's liveness row genuinely wants to
  act and must be refused by the live owner alone;
* ``AITASKS_RESTORE_ACK_GRACE`` — shorten the acknowledgement window
  (`agent_frozen_ops.restore_ack_grace`).
"""

from __future__ import annotations

import os
import re
import secrets
import shlex
import stat
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

_LIB_DIR = Path(__file__).resolve().parent
_SCRIPTS_DIR = _LIB_DIR.parent
for _p in (str(_SCRIPTS_DIR), str(_LIB_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import agent_frozen_ops as frozen_ops  # noqa: E402
import agent_sessions  # noqa: E402
from tmux_exec import is_reserved_session_name  # noqa: E402
# Re-exported names only — never swapped, so an import alias is safe. Every
# shared FUNCTION is called as `frozen_ops.<name>(...)` instead (seam rule).
from agent_frozen_ops import (  # noqa: E402,F401
    EXIT_LEASE_HELD,
    EXIT_LOCK_BUSY,
    EXIT_NONCE_MISMATCH,
    EXIT_TRANSITION_REFUSED,
    StageFailure as _StageFailure,
)
from agent_launch_utils import (  # noqa: E402
    discover_aitasks_sessions,
    discover_aitasks_sessions_checked,
    maybe_spawn_minimonitor,
    pick_launch_argv,
    resolve_agent_string,
    resolve_dry_run_command,
    tmux_window_target,
    unique_window_name,
)
from monitor.monitor_core import (  # noqa: E402
    FROZEN_OPTION,
    STANDIN_READY_OPTION,
)

#: This engine's failure-injection seam, bound to its own environment variable
#: so the freeze engine's `AITASKS_FREEZE_FAIL_AT` cannot fire here.
_fail_at = frozen_ops.make_fail_at("AITASKS_RESTORE_FAIL_AT")

_FAIL_ENV = "AITASKS_RESTORE_FAIL_AT"


def _seam(stage: str) -> bool:
    """The gone-pane launch's seams (t1875): a COMMA-SEPARATED stage set.

    A live test needs pairs (``identify,lookup``), which `_fail_at`'s equality
    cannot express. The stage names are disjoint from `_fail_at`'s
    (begin/respawn/ack), so the two readings of the one variable never collide.
    """
    if not frozen_ops.test_mode():
        return False
    return stage in {s.strip() for s in os.environ.get(_FAIL_ENV, "").split(",")}


#: How often the ack poll re-reads the record. Small enough that a hook ack is
#: noticed promptly, large enough not to spin on the store's lock.
POLL_INTERVAL = 0.5

#: The four identity variables handed to the replacement agent. Only RECORD and
#: NONCE are actually consumed — `aitask_session_hook.sh` forwards them as
#: `--restore-of` / `--nonce`, and the store reads the mode and the expected
#: session id off the RECORD, not off the environment (parent amendment B3).
#: MODE and EXPECT_SESSION are exported anyway, as **diagnostics**: they cost two
#: extra `-e` flags and they make a restoring pane's environment self-describing
#: when someone has to debug a restore by hand.
ENV_RECORD = "AITASK_RESTORE_RECORD"
ENV_NONCE = "AITASK_RESTORE_NONCE"
ENV_MODE = "AITASK_RESTORE_MODE"
ENV_EXPECT_SESSION = "AITASK_RESTORE_EXPECT_SESSION"

#: The fifth variable is not an identity variable: it is the one the wrapper
#: exports on a real launch (`aitask_codeagent.sh` `cmd_invoke`). The
#: replacement runs the argv the wrapper's `--dry-run` resolved, which returns
#: BEFORE that export. Since t1850 `resolve_dry_run_command` asks for it back
#: (`--with-agent-env`), so the argv already starts with `env
#: AITASK_AGENT_STRING=…`. This delivery stays as a second line of defence: it
#: carries the RECORD's value, which is the same one the argv was resolved
#: with. Without either, the hook acks with `--agent-string ""` and the
#: restored agent's own model self-detection loses its authoritative source
#: (t1802). Delivered only for a well-formed value; see `_restore_env`.
ENV_AGENT_STRING = "AITASK_AGENT_STRING"

#: Set to ``1`` only when this attempt published a digest (t2392). A FIXED token:
#: `respawn_if_stamped` splices every ``-e NAME=value`` unquoted into tmux's
#: ``if-shell`` branch, so nothing variable may ride here. The agent-side helper
#: (`aitask_repick_context.sh`) finds the handoff from RECORD + NONCE.
ENV_CONTEXT = "AITASK_RESTORE_CONTEXT"

#: The agents whose workflow consumes a prior-session digest, gated on the
#: LAUNCH agent. A kind enters only after a recorded live run in which a
#: replacement of that kind read the digest (Codex: t2392_5). OpenCode and agy
#: stay out until they have that proof (`aidocs/framework/agent_session_store.md`).
CONTEXT_CONSUMER_KINDS = ("claudecode", "codex")

#: What the record's own root must ship for a with-context re-pick to be
#: useful, PER LAUNCH KIND: the agent-side helper, the workflow procedure that
#: reads it, and whatever that kind needs to reach the procedure. A root on an
#: older framework lacks them, and a digest nobody reads is only a privacy cost.
#: Codex renders its task-workflow from the same `.claude/skills/` procedure
#: source, so that file is a Codex precondition too; Codex also needs its pick
#: stub and its tool mapping. A kind with no entry here has no consumer.
CONTEXT_CONSUMER_MARKERS: dict[str, tuple[str, ...]] = {
    "claudecode": (
        ".aitask-scripts/aitask_repick_context.sh",
        ".claude/skills/task-workflow/prior-session-context.md",
    ),
    "codex": (
        ".aitask-scripts/aitask_repick_context.sh",
        ".claude/skills/task-workflow/prior-session-context.md",
        ".agents/skills/aitask-pick/SKILL.md",
        ".agents/skills/codex_tool_mapping.md",
    ),
}

#: Versioned capability tokens a kind's destination files must CONTAIN, on top
#: of existing. A file's presence proves only that the framework has the
#: consumer, not that it has the consumer behaviour the kind's live proof ran
#: against: a Codex destination with an older tool mapping lets a re-pick
#: resume the frozen session's open question and skip Step 4, so it never
#: reads the digest (t2392_5 live run 2). Each token sits beside the rule it
#: certifies; changing that rule means bumping the token here and in the file.
CONTEXT_CONSUMER_CAPABILITIES: dict[str, tuple[tuple[str, str], ...]] = {
    "codex": (
        (".agents/skills/codex_tool_mapping.md",
         "ait-capability: repick-new-invocation-not-restart-v1"),
        (".claude/skills/task-workflow/prior-session-context.md",
         "ait-capability: repick-survey-line-verbatim-v1"),
    ),
}

#: Upper bound on the bytes read from one capability file. The real files are
#: a few KiB; anything larger is not a framework file and is refused.
_CAPABILITY_READ_MAX = 512 * 1024


def _file_has_token(path: str, token: str) -> bool:
    """True when ``path`` is a regular file (no symlink) of bounded size that
    contains ``token`` as a COMPLETE token: no token character (letter, digit,
    ``_``, ``-``, ``.``) directly before or after it, so ``…-v10`` never
    satisfies a ``…-v1`` requirement. Anything unreadable is "no"."""
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
                     | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_CLOEXEC", 0))
    except OSError:
        return False
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_size > _CAPABILITY_READ_MAX:
            return False
        data = os.read(fd, _CAPABILITY_READ_MAX + 1)
    except OSError:
        return False
    finally:
        os.close(fd)
    pattern = (rb"(?<![A-Za-z0-9_.-])" + re.escape(token.encode("utf-8"))
               + rb"(?![A-Za-z0-9_.-])")
    return re.search(pattern, data) is not None

#: The handoff store's location variable (`repick_context.STORE_ENV`). A
#: published handoff is readable only from the store it was written to, and the
#: replacement runs in the TMUX SERVER's environment, not this coordinator's —
#: so the store this coordinator used is pinned onto the launch command.
ENV_STORE = "AITASKS_REPICK_CONTEXT_DIR"

#: Upper bound on the under-lease re-read that feeds the build. It runs INSIDE
#: `CONTEXT_BUILD_BUDGET` (the store wrapper's own default is 20 s, which alone
#: would outlast a viewer's widened settle timeout).
CONTEXT_REREAD_MAX = 1.5


@dataclass
class RestoreResult:
    """One record's outcome. ``line`` is the wire line callers print."""

    record_id: str
    ok: bool
    outcome: str
    line: str


# --- argv construction ------------------------------------------------------


def _raw_agent_string(root: str) -> str:
    """The project's `raw` agent string, resolved with that project's config.

    A scrubbed environment, because ``root`` may be a foreign project (`gone
    --all-roots`): an inherited override would resolve every root alike. ""
    when it cannot be resolved. Tests patch this name.
    """
    from cross_repo_settings import resolver_env  # heavy; only for blank strings
    return resolve_agent_string(Path(root), "raw", env=resolver_env()) or ""


def _resume_agent(rec: dict) -> tuple[str, str]:
    """``(agent string the resume launches, blocker)`` (t2109).

    The record's ``agent_kind`` says which CLI owns its session, and only as far
    as a call proved it (see `agent_sessions._apply_upsert_fields`). The launch
    runs the stored agent string, or, when there is none, the project's `raw`
    default. Two refusals:

    * ``unknown_agent`` -- nothing proved the session's CLI (an agent started
      by hand whose transcript shape was not recognised, or a session that
      replaced the recorded one without evidence). Guessing would launch, say,
      `claude --resume <codex-id>`.
    * ``agent_mismatch:<record kind>:<launch kind>`` -- the session belongs to
      another CLI than the one the launch would run: a hand-started agent of a
      kind other than the raw default, or evidence that contradicts a
      preserved explicit agent string.

    An unresolvable `raw` default is no blocker: it returns ``("", "")`` and the
    build step reports `binary`, as before.
    """
    kind = rec.get("agent_kind", "")
    if not kind:
        return "", "unknown_agent"
    agent_string = rec.get("agent_string", "") or _raw_agent_string(rec.get("root", ""))
    if not agent_string:
        return "", ""
    launch = agent_sessions.agent_kind_of(agent_string)
    if launch and launch != kind:
        return "", f"agent_mismatch:{kind}:{launch}"
    return agent_string, ""


def build_resume_argv(rec: dict) -> str | None:
    """`invoke raw --resume-session <sid>` for this record's agent.

    ``--resume-session`` is a **global** wrapper flag, so it travels in
    ``extra_global_flags`` rather than in ``*args``: positional arguments land
    after ``invoke raw``, where the wrapper reads them as operation arguments.

    The agent string is the one :func:`_resume_agent` CHECKED, passed
    explicitly: a record without its own string resumes on the resolved `raw`
    default only when that default runs the session's own CLI (t2109).

    Returns None when the wrapper cannot resolve a command — a missing binary, an
    unknown model, or opencode (which has no resume surface) — or when the
    session's CLI is unknown or not the one the launch would run. The caller
    turns that into a failure *before* touching the store.
    """
    session_id = rec.get("codeagent_session_id", "")
    if not frozen_ops.usable_identifier(session_id):
        return None
    agent_string, blocker = _resume_agent(rec)
    if blocker or not agent_string:
        return None
    return resolve_dry_run_command(
        Path(rec["root"]), "raw",
        agent_string=agent_string,
        extra_global_flags=["--resume-session", session_id],
    )


def repick_launch(rec: dict) -> tuple[str | None, str]:
    """``(command, agent string that command launches)`` for a re-pick (t2392).

    ONE resolver call: the command is today's `build_repick_argv` command, and
    the agent string is read off that command's own leading ``env
    AITASK_AGENT_STRING=<v>`` token (`resolve_dry_run_command`, t1850), which the
    wrapper prints from the same value it built the command with. So the string
    names what will really launch — with no stored string, the destination
    project's `pick` default, which need not be the recorded kind.

    ``""`` for the agent string when the command has no parseable prefix.
    """
    task_id = rec.get("task_id", "")
    if not frozen_ops.usable_identifier(task_id):
        return None, ""
    cmd, _window = pick_launch_argv(
        Path(rec["root"]), task_id, agent_string=rec.get("agent_string") or None)
    if not cmd:
        return None, ""
    try:
        head = shlex.split(cmd)[:2]
    except ValueError:
        return cmd, ""
    prefix = f"{ENV_AGENT_STRING}="
    if len(head) == 2 and head[0] == "env" and head[1].startswith(prefix):
        return cmd, head[1][len(prefix):]
    return cmd, ""


def build_repick_argv(rec: dict) -> str | None:
    """`/aitask-pick <task_id>` for this record's agent.

    Shares `pick_launch_argv` with both TUIs rather than forking the shape. It is
    called WITH the record's agent string so a restored agent comes back as the
    agent it was, which is exactly the case the helper's parameter exists for.
    The plain re-pick's builder; :func:`repick_launch` is the same call plus the
    launch agent it reads back.
    """
    return repick_launch(rec)[0]


def context_blocker(rec: dict, cmd: str | None, launch_agent: str) -> str:
    """Why a WITH-CONTEXT re-pick of ``rec`` must be refused; ``""`` when it can run.

    Read-only, and checked before `restore-begin`, so a refusal writes nothing.
    ``cmd`` / ``launch_agent`` are :func:`repick_launch`'s answer for ``rec`` —
    the caller launches that same ``cmd``, so the gate judges the agent that
    really starts. Shared with `ait frozenagent`'s `C` preflight.
    """
    blocker = repick_blocker(rec)
    if blocker:
        return blocker
    if not cmd:
        return "binary"
    if not launch_agent:
        return "context_unsupported:unknown_launch_agent"
    kind = agent_sessions.agent_kind_of(launch_agent)
    if kind not in CONTEXT_CONSUMER_KINDS:
        return f"context_unsupported:{kind or 'unknown'}"
    markers = CONTEXT_CONSUMER_MARKERS.get(kind, ())
    root = rec.get("root", "")
    if not root or not markers or not all(os.path.isfile(os.path.join(root, marker))
                                          for marker in markers):
        return "context_unsupported:destination"
    if not all(_file_has_token(os.path.join(root, rel), token)
               for rel, token in CONTEXT_CONSUMER_CAPABILITIES.get(kind, ())):
        return "context_unsupported:destination"
    return ""


def context_refusal_note(blocker: str, repick_key: str = "") -> str:
    """What a viewer tells the user when :func:`context_blocker` refuses.

    ``repick_key`` is the viewer's ACTIVE plain re-pick binding (the fallback the
    note offers); without one the sentence names no key.
    """
    use = f" — use {repick_key}" if repick_key else " — re-pick without context"
    reason, _, detail = blocker.partition(":")
    if reason == "no_task_id":
        return "This record has no task id — restore instead"
    if reason == "binary":
        return "cannot re-pick: the agent command could not be resolved"
    if reason == "context_unsupported":
        if detail == "destination":
            why = "this project has no consumer"
        elif detail == "unknown_launch_agent":
            why = "the agent the re-pick would launch is unknown"
        else:
            why = f"this record would relaunch as {detail}"
        return f"Re-pick with context is not available: {why}{use}"
    return f"Re-pick with context is not available: {blocker}{use}"


def resume_blocker(rec: dict) -> str:
    """Why `restore` (resume mode) would refuse ``rec`` before touching anything.

    ``""`` when a resume can be attempted. Shared with the `ait ide` offer
    (`agent_reopen gone`), which must advertise exactly what this module
    accepts — so the rules live here, once.

    ``no_session``: no captured session. Since t1804 a codex agent's id is
    captured at freeze time from the rollout its process held open, so this now
    means that correlation was unavailable: the process could not be
    inspected, the pane was running neither codex directly nor a codex as its
    shell's foreground job,
    the agent had taken no turn yet (codex opens its rollout at the FIRST
    turn), its model is not in `models_codex.json` (or, for a codex started by
    hand, neither its launch nor an existing codex label on its record names
    a model), or the
    freeze could not prove which of several rollouts was its own. The reason
    `--repick` exists; nothing changes and the record stays frozen. A stored id
    that is not a usable identifier (`frozen_ops.usable_identifier`: blank,
    whitespace, a line break) is no session either — the record is read
    verbatim (t2067), so that rule lives here, not in a parser.

    ``unknown_agent`` / ``agent_mismatch:<record kind>:<launch kind>``: the
    session's CLI is unproven, or is not the CLI the launch would run — see
    :func:`_resume_agent` (t2109). A record without its own agent string costs
    one wrapper call here, to resolve the `raw` default.
    """
    if not frozen_ops.usable_identifier(rec.get("codeagent_session_id", "")):
        return "no_session"
    if rec.get("agent_kind", "") == "opencode":
        return "resume_unsupported:opencode"
    return _resume_agent(rec)[1]


def resume_refusal_note(blocker: str, task_id: str, repick_key: str = "") -> str:
    """What a viewer tells the user when :func:`resume_blocker` refuses.

    The viewer checks BEFORE it dispatches the detached coordinator, which has no
    channel back but the store, and a refusal writes nothing there (t2109).
    ``repick_key`` is the viewer's ACTIVE re-pick binding, which the user may
    have rebound; without one the sentence names no key.
    """
    reason, _, detail = blocker.partition(":")
    if reason == "no_session":
        why = "no session was recorded for this agent"
    elif reason == "resume_unsupported":
        why = f"{detail or 'this agent'} cannot resume a session"
    elif reason == "unknown_agent":
        why = "the agent CLI that ran this session is unknown"
    elif reason == "agent_mismatch":
        session_kind, _, launch_kind = detail.partition(":")
        why = (f"this is a {session_kind} session but the restore would "
               f"launch {launch_kind}")
    else:
        why = blocker
    if not frozen_ops.usable_identifier(task_id):
        nxt = "it has no task id to re-pick"
    elif repick_key:
        nxt = f"re-pick it instead ({repick_key})"
    else:
        nxt = "re-pick it instead"
    return f"cannot restore: {why} — {nxt}"


def repick_blocker(rec: dict) -> str:
    """Why `restore --repick` would refuse ``rec``; ``""`` when it can run."""
    return "" if frozen_ops.usable_identifier(rec.get("task_id", "")) else "no_task_id"


def session_name_ok(name: str) -> bool:
    """`ait ide`'s own session-name rule (`_tmux_bootstrap_session_name_ok`).

    Non-empty, no `.` and no `:` (tmux target separators). A leading `-` is
    ALLOWED: `ait ide --session -n` opens a session literally named `-n`, and the
    frozen-agent commands it drives must be able to target that same session.
    The reserved helper-session name (t2051) is refused, as it is there.
    """
    return (bool(name) and "." not in name and ":" not in name
            and not is_reserved_session_name(name))


def take_session_arg(args: list[str]) -> tuple[list[str], str | None, str]:
    """Remove ``--session <value>`` from ``args``. Returns ``(rest, value, err)``.

    The token after ``--session`` is its value VERBATIM, even when it starts
    with ``-`` (see :func:`session_name_ok`). ``err`` is non-empty for a missing
    or invalid value, or a repeated flag.
    """
    rest: list[str] = []
    value: str | None = None
    i = 0
    while i < len(args):
        if args[i] == "--session":
            if value is not None:
                return args, None, "--session given twice"
            if i + 1 >= len(args):
                return args, None, "--session requires a name"
            value = args[i + 1]
            if not session_name_ok(value):
                return args, None, f"invalid session name: {value!r}"
            i += 2
            continue
        rest.append(args[i])
        i += 1
    return rest, value, ""


def _restore_env(record_id: str, nonce: str, mode: str, expect_session: str,
                 agent_string: str = "", with_context: bool = False) -> dict:
    env = {
        ENV_RECORD: record_id,
        ENV_NONCE: nonce,
        ENV_MODE: mode,
        ENV_EXPECT_SESSION: expect_session,
    }
    # Only a well-formed value rides along. `respawn_if_stamped` joins every
    # `-e NAME=value` into the `if-shell` branch UNQUOTED, and the store keeps
    # whatever string a caller upserted; `agent_kind_of` is the store's own
    # well-formedness check, so nothing else can reach that command line. An
    # empty record has nothing to deliver, and a blank is a no-op in the store.
    if agent_sessions.agent_kind_of(agent_string):
        env[ENV_AGENT_STRING] = agent_string
    if with_context:
        # Only when THIS attempt published a digest; a fixed, splice-safe token.
        env[ENV_CONTEXT] = "1"
    return env


def _env_prefixed(command: str, env: dict) -> str:
    """``env A=1 B=2 <command>`` — the fallback delivery mechanism.

    Used where tmux's native ``-e`` is not available to us: `launch_in_tmux`
    (the gone-pane branch) takes a command string, not respawn flags. Measured
    safe by spike Case 3: ``env`` **execs into** the agent, so ``#{pane_pid}``
    is still the agent's pid and the task-lock liveness anchor holds (t1465).
    A wrapper that *outlived* the agent would not be acceptable here.
    """
    assignments = " ".join(
        f"{name}={shlex.quote(value)}" for name, value in env.items())
    return f"env {assignments} {command}"


# --- the transaction --------------------------------------------------------


def _reread(record_id: str, timeout: float | None = None) -> dict:
    if timeout is None:
        return frozen_ops.store_show(record_id)
    return frozen_ops.store_show(record_id, timeout=timeout)


def _clear_frozen_stamp(pane_id: str, record_id: str, nonce: str,
                        pane_pid: int) -> str:
    """Retire a restored pane's marks: the stamp, and this attempt's mark.

    The rule lives in `frozen_ops.retire_restore_marks`, shared with
    reconcile's recovery of an abandoned restore (t2045). ``pane_pid`` is the
    restored agent's, which confines the stamp clear to it (t2062).

    Returns the success line's suffix: ``""`` when the re-read finds nothing of
    the record left on the pane, ``|marks_retained:…`` / ``|marks_unverified``
    otherwise — a stamp that stayed must never read as a clean `RESTORED:`.
    """
    frozen_ops.retire_restore_marks(pane_id, record_id, nonce, pane_pid)
    detail = frozen_ops.restore_marks_left(pane_id, record_id, pane_pid)
    return f"|{detail}" if detail else ""


def _slot_kw(slot: dict | None) -> dict:
    """``{"disposal": slot}`` when a launch slot is being tracked, else ``{}``.

    A plain restore tracks nothing (only a published handoff has anything to
    dispose of), so its calls keep exactly their pre-t2392 arguments.
    """
    return {} if slot is None else {"disposal": slot}


def _rollback(record_id: str, nonce: str, pane_id: str, reason: str = "",
              disposal: dict | None = None) -> str:
    """Abort the attempt and put the stand-in back. Returns a detail suffix.

    ``disposal`` (optional, t2392): the launch slot that owns ``pane_id``. Its
    ``replacement`` becomes ``removed`` only when the guarded stand-in respawn
    FIRED — positive evidence the replacement in that pane is gone. The return
    value is ``""`` whether or not it fired, so this is the only way to know.

    ``reason`` is PERSISTED on the record by `restore-abort` (t1705_6). This
    coordinator's own wire line goes to a detached `run-shell` job that nobody
    reads, and the viewer that asked for the restore is replaced by the stand-in
    this function respawns — so the record is the only channel by which the user
    can ever learn why their restore failed.

    **Never called without first confirming the store actually moved the record
    to `aborting`.** `restore-abort` is state-guarded exactly like
    `restore-launched`, so a refusal here means someone else already settled the
    record — and respawning over it would destroy whatever is now in the pane.
    """
    abort_argv = ["restore-abort", record_id, "--nonce", nonce]
    if reason:
        abort_argv += ["--error", reason]
    rc, out = frozen_ops.store(*abort_argv)
    if rc == EXIT_NONCE_MISMATCH:
        return "nonce_mismatch"
    if rc != 0:
        # The record did not move to `aborting`. Do NOT respawn: reconcile owns
        # it now, and it has the same server-observable facts we do.
        return f"abort_refused:{out.strip()}"

    # Pause AFTER the transition, not before it: the stage is named `aborting`
    # and a test that waits for that state would otherwise wait forever, because
    # the record is still `restoring` until the verb above returns.
    frozen_ops.pause_at("aborting")

    # The ready mark is cleared BEFORE the respawn — `unset=` puts it first in
    # the dispatched branch. Pane options survive `respawn-pane`, so a mark left
    # from a previous cycle would read as "this cycle's viewer is already up"
    # and stop reconcile from repairing it. Being inside the branch also means
    # it is not cleared on a pane the dispatch declines to touch.
    new_pane, new_pid = "", 0
    if pane_id:
        try:
            # Same atomicity rule as the forward path: putting the stand-in back
            # is also a `respawn-pane -k`, so it must not fire on a `%N` that
            # stopped being ours. A miss returns no location, and the ("", 0)
            # below is exactly the gone-pane pair `_reconcile_restoring` commits
            # to keep a record restorable into a NEW window.
            fired, new_pane, new_pid, _why = frozen_ops.respawn_if_stamped(
                pane_id, agent_sessions.standin_command(record_id),
                option=FROZEN_OPTION, expect=record_id,
                unset=STANDIN_READY_OPTION)
            if fired:
                if disposal is not None:
                    disposal["replacement"] = "removed"
                # A gone-pane attempt's mark (t1875) goes only NOW, after the
                # branch token proved the stand-in replaced the agent — never in
                # the pre-respawn `unset`, which runs even when the respawn then
                # fails and would strip the only claim of a still-running agent.
                frozen_ops.clear_restore_attempt(
                    new_pane, frozen_ops.restore_attempt_value(record_id, nonce))
            else:
                new_pane, new_pid = "", 0
        except ValueError:
            new_pane, new_pid = "", 0
    frozen_ops.store("standin-respawned", record_id, "--nonce", nonce,
                     "--pane", new_pane, "--pane-pid", str(new_pid))
    return ""


def _settle(decided: "RestoreResult", record_id: str, nonce: str,
            pane_id: str, disposal: dict | None = None) -> "RestoreResult":
    """Apply the rollback a failing verdict owes, then return it.

    Every failing outcome this coordinator can still act on is settled HERE, so
    the poll loop and the refused-verb re-read cannot drift into treating the
    same verdict differently — which is how one of them ends up leaving a
    `restoring` record with no stand-in for reconcile to find, and the user
    staring at a dead pane until the lease goes stale.

    A SUCCESS is returned untouched: rolling back a restore that worked is the
    single worst thing this module can do.
    """
    if decided.ok or decided.outcome not in ("session_mismatch", "agent_exited"):
        return decided
    detail = _rollback(record_id, nonce, pane_id, decided.outcome,
                       **_slot_kw(disposal))
    if detail:
        return RestoreResult(record_id, False, decided.outcome,
                             f"{decided.line}|{detail}")
    return decided


#: Bound on one project-session bootstrap — the TUI switcher's, for the same
#: helper. It runs inside the lease `restore-begin` minted, well below the
#: stale-op grace (60 s by default) after which reconcile may take that lease.
BOOTSTRAP_TIMEOUT = 15

#: The canonical project-session bootstrap, shared with `ait ide` and the TUI
#: switcher. It owns the session's NAME (`tmux.default_session`), its seeded
#: `monitor` window and the registry entries — none of which is re-derived here.
_BOOTSTRAP_SH = _LIB_DIR / "tmux_bootstrap.sh"


def _session_for_root(root_real: str, *, name: str | None = None):
    """The first live session discovery attributes to ``root_real``, or None.

    With ``name`` the session must also carry that tmux session name — how a
    caller insists on the one session it created itself.
    """
    for session in discover_aitasks_sessions():
        if os.path.realpath(str(session.project_root)) != root_real:
            continue
        if name is None or session.session == name:
            return session
    return None


def _bootstrap_project_session(root: str) -> tuple[str, str]:
    """Create ``root``'s own tmux session. Returns ``(created_session, why)``.

    Runs the canonical `tmux_bootstrap.sh` in ``--create-only`` mode, which
    CREATES the session or changes NOTHING. Its default "ensure" mode would be
    wrong here: on a session name already held by another project it still
    writes `AITASKS_PROJECT_<session>` and a syncer window into that session,
    and discovery falls back to that registry entry — so a restore would
    re-point a stranger's session at this project and then launch into it.

    Only a non-empty ``created_session`` is ownership, and it comes only from the
    helper's own ``BOOTSTRAP_CREATED:<name>``. Every other outcome — an exit 0
    that reported no creation included — returns ``("", <reason>)``.

    An unreadable ``tmux.default_session`` is one of those refusals
    (``default_session_unreadable:<shape>``, t1811): `--create-only` will not
    create a session under the fallback name, because this detached restore has
    no way to warn about the fallback. The reason travels the ordinary failure
    path — `_launch_into_new_window` → `_rollback` → ``last_error`` →
    `restore_verdict` — so the viewer shows it and the record stays restorable.

    Why a new session rather than the invoking pane's: a project's agents live
    in that project's one session (`aidocs/framework/tui_conventions.md`), which
    `ait monitor` maps back to the project root; and a restore from a bare shell,
    or with no tmux server at all, has no invoking session to borrow — the
    bootstrap creates the server too.
    """
    try:
        done = subprocess.run(
            ["bash", str(_BOOTSTRAP_SH), "--create-only", root],
            capture_output=True, text=True, timeout=BOOTSTRAP_TIMEOUT)
    except subprocess.TimeoutExpired:
        return "", "timeout"
    except OSError as exc:
        return "", str(exc)
    if done.returncode == 0:
        for line in (done.stdout or "").splitlines():
            if line.startswith("BOOTSTRAP_CREATED:"):
                return line[len("BOOTSTRAP_CREATED:"):].strip(), ""
        return "", "no creation reported"
    stderr = done.stderr or ""
    for line in stderr.splitlines():
        if line.startswith("BOOTSTRAP_FAILED:session_exists:"):
            return "", "session_name_taken:" + line.split(":", 2)[2].strip()
        if line.startswith("BOOTSTRAP_FAILED:stale_path"):
            return "", "stale_path"
        if line.startswith("BOOTSTRAP_FAILED:default_session_unreadable:"):
            return "", "default_session_unreadable:" + line.split(":", 2)[2].strip()
    lines = [ln.strip() for ln in stderr.splitlines() if ln.strip()]
    return "", lines[-1] if lines else f"rc={done.returncode}"


def _spawn_companion(session: str, window: str, pane_id: str, root: str) -> str | None:
    """Give a restored agent (or a recreated viewer) its companion (t1851).

    ``agent_pane`` is the replacement's own pane, so the companion follows the
    restored agent by identity rather than whichever pane is active by the time
    the helper looks. ``project_root`` because this process runs detached under
    `run-shell -b`, where the cwd is not guaranteed to be the project.

    Best-effort: the replacement is already running, so no companion failure may
    turn into a failed restore — `restore()` rolls back only on OSError /
    ValueError, and anything else escaping here would abandon a live agent
    mid-transaction. Returns the companion pane, or None when none was spawned
    (a live or booting companion already there, a gate, or a failure).
    """
    try:
        return maybe_spawn_minimonitor(session, window, agent_pane=pane_id,
                                       project_root=Path(root) if root else None)
    except Exception as exc:
        print(f"WARNING:companion not spawned in {session}:{window} ({exc})",
              file=sys.stderr)
        return None


def _companion_for_pane(pane_id: str, root: str) -> str | None:
    """Top up the companion of an agent restored into its stand-in's own pane.

    A same-pane restore keeps the viewer's window, and so the companion that
    window should already have — but it may not: the user closed it, the viewer
    predates t1851, or (before t2039) the companion's own guard read the
    session's active window and exited at once. `maybe_spawn_minimonitor`
    refuses a live or booting companion under its per-server lock, so asking
    again cannot double one. Best-effort, like `_spawn_companion`: the restore
    has already succeeded.
    """
    try:
        facts = frozen_ops.window_facts(pane_id)
    except Exception as exc:
        print(f"WARNING:companion not checked for {pane_id} ({exc})", file=sys.stderr)
        return None
    if not facts:
        return None
    return _spawn_companion(facts.get("session", ""), facts.get("window", ""),
                            pane_id, root)


def _named_session_for_root(root_real: str, name: str):
    """``(target, error)``: the session ``name``, only if it belongs to the root.

    AUTHORIZATION, so it uses the checked discovery. The default discovery
    lists a session's panes with a bare ``=<name>`` target, which tmux resolves
    as a WINDOW first — from a client whose current session has a window called
    ``name``, it reads THAT session's panes and would attribute a foreign
    project's session to this root (t1874 owns that default). The checked
    variant targets ``=<name>:`` and says whether it saw everything; a scan that
    could not look is never read as "not ours" or as "ours".
    """
    sessions, complete = discover_aitasks_sessions_checked()
    for candidate in sessions:
        if candidate.session != name:
            continue
        if os.path.realpath(str(candidate.project_root)) == root_real:
            return candidate, ""
        return None, f"session_not_for_root:{name}"
    if not complete:
        return None, f"session_unverified:{name}"
    return None, f"session_not_for_root:{name}"


def _resolve_target_session(root: str, session: str | None = None):
    """The session a gone-pane launch for ``root`` goes into: ``(target, error)``.

    With ``session`` (how `ait ide` passes the session it is opening), ONLY that
    session, and only when the CHECKED discovery attributes it to ``root``
    (:func:`_named_session_for_root`). Anything else fails closed with
    ``session_not_for_root:<session>`` (or ``session_unverified:<session>`` when
    the scan could not look) — no bootstrap, and no
    fallback to another session of the same root: two sessions can share a
    project (`ait ide --session NAME`), and landing the agent in the one the user
    is not looking at is the failure this parameter exists to prevent.

    Without it, the first session attributed to the root, else one created for it
    (t1784) under the ownership rule `_launch_into_new_window` documents.
    """
    root_real = os.path.realpath(root)
    if session is not None:
        return _named_session_for_root(root_real, session)
    target = _session_for_root(root_real)
    if target is None:
        created, why = _bootstrap_project_session(root)
        # Only the session THIS call created. `--create-only` left any existing
        # one untouched, so nothing here can have re-pointed a foreign session's
        # registry entry at this root — and a refusal gets no second lookup: a
        # same-root session created concurrently by another restore of this
        # project is a lost race, fail-safe, and the retry finds it above.
        target = _session_for_root(root_real, name=created) if created else None
        if target is None:
            # Name the project AND the cause: `_rollback` persists this on the
            # record, the only channel by which the user learns why.
            detail = why or f"created {created} but no pane of it sits under the root"
            return None, f"no_session_for_root:{root}|bootstrap:{detail}"
    return target, ""


# --- the gone-pane launch: attempt identity (t1875) --------------------------
#
# The protocol of `agent_reopen._fresh`, applied to a window that runs an AGENT:
# the window is claimed at every instant from creation to settlement, so no
# partial launch can leave an agent nobody can identify.
#
#   1. created under the ATTEMPT NAME (`new-window -n`, atomic with the window);
#   2. identified from `-P` output, else by that name — an rc of -1 (the
#      gateway's timeout) or unparsed output is never read as "nothing exists";
#   3. marked, name-guarded, with the frozen STAMP (so `_rollback` can put the
#      stand-in back into THIS window) and the ATTEMPT MARK (so the window stays
#      identifiable as a restore-launched agent after step 4);
#   4. renamed, stamp-guarded, to the recorded `agent-…` name (monitor and the
#      companion key on the prefix). A failed rename is cosmetic.
#
# Any failure after the window exists either records it (the caller carries the
# pane into `restore-launched`) or removes it with a name-guarded kill, and a
# kill that cannot be verified is NAMED in the error, never hidden. Whatever
# survives is a restore survivor (`agent_frozen_ops.find_restore_survivors`),
# which restore, reopen and drop all refuse to act past.
#
# The tmux primitives — lookup by name, guarded kill, stamp-guarded rename, the
# window-facts read — are shared with `agent_reopen` in `agent_frozen_ops`
# (t1883); only this coordinator's seams stay here, as thin wrappers.


def _find_attempt_pane(session: str, name: str) -> tuple[str, str, int]:
    """`frozen_ops.find_pane_by_window_name`, behind the ``lookup`` seam."""
    if _seam("lookup"):
        return "unknown", "", 0
    return frozen_ops.find_pane_by_window_name(session, name)


def _kill_if_named(pane_id: str, name: str) -> tuple[str, str]:
    """The name-guarded cleanup kill, behind the ``cleanup`` seam.

    A window that survives is ``present`` / ``kill-failed`` whatever it is named
    by then — this label reaches `RESTORE_FAILED` (reopen labels the renamed case
    ``name-mismatch``; each coordinator keeps its own).
    """
    if _seam("cleanup"):
        return "present", "seam"
    return frozen_ops.kill_window_if(pane_id, frozen_ops.window_name_condition(name))


def _cleanup_suffix(verdict: str, reason: str, pane_id: str) -> str:
    if verdict == "gone":
        return ""
    return f"|cleanup:{verdict}:{reason}|pane:{pane_id}"


def _survivor_refusal(record_id: str) -> str:
    """``""`` when no restore survivor of ``record_id`` is alive, else the reason.

    The retry guard (t1875). A survivor — an agent an earlier gone-pane attempt
    launched and no record tracks — is invisible to the recorded-pane probe: it
    usually sits in another pane, and after a server restart it can sit at the
    very `%N` the record remembers, stamped as though it were the stand-in. So
    this is a whole-server scan (`frozen_ops.find_restore_survivors`) that ends
    in one of three answers, never a guess:

    * tmux cannot be read → ``preflight:tmux unreachable`` (fail closed);
    * a live survivor → ``restore_survivor:<session>:<window>|pane:<id>`` —
      launching now would put a second agent on the same session;
    * a DEAD one (the agent exited, the pane stayed) is removed with a kill
      guarded on its own attempt value AND on still being dead, and blocks
      unless that kill is verified.
    """
    hits = frozen_ops.find_restore_survivors(record_id)
    if hits is None:
        return "preflight:tmux unreachable"
    for hit in hits:
        if hit["dead"] == "1":
            if hit.get("mark"):
                claim = f"#{{==:#{{{frozen_ops.RESTORE_ATTEMPT_OPTION}}},{hit['mark']}}}"
            else:
                claim = frozen_ops.window_name_condition(hit["window"])
            verdict, _why = frozen_ops.kill_window_if(
                hit["pane_id"], f"#{{&&:#{{pane_dead}},{claim}}}")
            if verdict == "gone":
                continue
        return frozen_ops.survivor_detail(hit)
    return ""


def _launch_into_new_window(rec: dict, command: str, env: dict,
                            session: str | None = None,
                            disposal: dict | None = None) -> tuple[str, int, str]:
    """Gone-pane branch: start the replacement in a NEW window.

    ``disposal`` (optional out-parameter, t2392): this launch's slot. Its
    ``replacement`` is set only where the call KNOWS the outcome — ``none``
    when no target session exists (`new-window` never ran) or tmux answered
    that it holds no window of this attempt, ``removed`` when a failed stamp's
    guarded kill verifiably landed. Every uncertain return (``launch_uncertain``,
    a cleanup that did not land, ``abandon``) leaves it untouched. The pinned
    ``(pane_id, pane_pid, error)`` return is unchanged.

    Returns ``(pane_id, pane_pid, error)``. The record keeps its identity, so the
    acknowledgement still selects the *old* record rather than creating a second
    one — the record id travels in the environment, not on the (nonexistent) pane.

    The window goes into the project's own session. When none is attributed to
    the root — the ordinary state after a tmux server restart — that session is
    created first (t1784), under an OWNERSHIP rule: use only a session discovery
    attributed to the root before anything changed, or one this call created.

    The window is created and settled under the attempt-identity protocol above
    (t1875): a returned pane is stamped and marked, and an error means either
    that no window exists, or that the one which does is named in the error or
    identifiable by its attempt name.

    A successful launch also gets its minimonitor companion (t1851), as every
    other launch path does. The same-pane branch in `restore()` never comes here;
    it tops its window's companion up after a SUCCESSFUL restore instead
    (`_companion_for_pane`, t2039), and `maybe_spawn_minimonitor` refuses a live
    or booting companion, so neither branch doubles one.
    """
    target, error = _resolve_target_session(rec.get("root", ""), session)
    if target is None:
        if disposal is not None:
            disposal["replacement"] = "none"
        return "", 0, error

    record_id = env.get(ENV_RECORD) or rec.get("id", "")
    # Always set on a real restore (`restore-begin` minted it); a direct caller
    # without one still gets a name unique to this attempt.
    nonce = env.get(ENV_NONCE) or secrets.token_hex(4)
    attempt = frozen_ops.restore_attempt_name(record_id, nonce)
    mark = frozen_ops.restore_attempt_value(record_id, nonce)
    root = rec.get("root", "")

    rc, out = frozen_ops.run(["list-windows", "-t", tmux_window_target(target.session, ""),
                              "-F", "#{window_name}"])
    # Lines, not `split()`: a window name may contain spaces (t2067).
    existing = set(out.splitlines()) if rc == 0 else set()
    final = unique_window_name(existing, rec.get("window") or "agent-restore")

    # --- 1. create, under the attempt name ---------------------------------
    # The command is handed over UNWRAPPED except for the proven `env` prefix
    # (spike Case 3), which execs into the agent: `#{pane_pid}` is the agent's
    # pid, the task-lock anchor (t1465). No `-d`: the window is selected, as
    # every restore has always done.
    argv = ["new-window", "-P", "-F", "#{pane_id}\t#{pane_pid}",
            "-t", tmux_window_target(target.session, ""), "-n", attempt]
    if root:
        argv += ["-c", root]
    rc, out = frozen_ops.run(argv + [_env_prefixed(command, env)])
    if _seam("launch_uncertain"):
        rc, out = frozen_ops.TMUX_UNREACHABLE, ""

    pane_id, pane_pid = "", 0
    if rc == 0 and not _seam("identify"):
        parts = (out.splitlines() or [""])[0].split("\t")
        if len(parts) == 2 and parts[0].strip().startswith("%"):
            pane_id = parts[0].strip()
            pane_pid = frozen_ops.int_or_zero(parts[1].strip())

    # --- 2. identify: an unparsed or uncertain answer is looked up by name --
    if not pane_id or not pane_pid:
        verdict, pane_id, pane_pid = _find_attempt_pane(target.session, attempt)
        if verdict == "none":
            # tmux answered and holds no window of this attempt.
            if disposal is not None:
                disposal["replacement"] = "none"
            return "", 0, f"launch:rc={rc}"
        if verdict != "found":
            # Whether a window exists cannot be known. If one does, it carries
            # the attempt name, and the survivor guard finds it on the next run.
            return "", 0, f"launch_uncertain:{attempt}"

    # --- 3. stamp + mark, name-guarded, verified ---------------------------
    if not _seam("stamp"):
        frozen_ops.run([
            "if-shell", "-F", "-t", pane_id, f"#{{==:#{{window_name}},{attempt}}}",
            f"set-option -p -t {pane_id} {FROZEN_OPTION} {record_id} ; "
            f"set-option -p -t {pane_id} {frozen_ops.RESTORE_ATTEMPT_OPTION} {mark}"])
    facts = frozen_ops.window_facts(pane_id)
    if not facts or facts.get("frozen") != record_id or facts.get("mark") != mark:
        verdict, reason = _kill_if_named(pane_id, attempt)
        if verdict == "gone" and disposal is not None:
            disposal["replacement"] = "removed"
        return "", 0, "stamp" + _cleanup_suffix(verdict, reason, pane_id)

    # --- 4. rename to the recorded name (cosmetic on failure) --------------
    window = final
    if not frozen_ops.rename_window_if_stamped(pane_id, record_id, final):
        window = attempt
        print(f"WARNING:{record_id}|window not renamed from {attempt} to {final}",
              file=sys.stderr)

    if _seam("abandon"):
        # The end state of a coordinator that died right here: a stamped,
        # marked, renamed agent that no record tracks. No cleanup, by design.
        return "", 0, "abandon"

    _spawn_companion(target.session, window, pane_id, root)
    return pane_id, pane_pid, ""


@dataclass
class _Attempt:
    """What `_restore_attempt` reports beyond its result: the pane a same-pane
    restore respawned (empty on the new-window branch) and the record's root."""

    reused_pane: str = ""
    root: str = ""
    #: The published handoff's identity (t2392), set together, only after a
    #: successful publish and before any launch. `restore()`'s `finally`
    #: disposes of exactly this pair — never of anything re-read later.
    context_nonce: str = ""
    context_token: str = ""
    #: One ``{"replacement": "unknown" | "none" | "removed"}`` slot per launch
    #: candidate, in dispatch order; tracked only once a handoff is published.
    launches: list = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.launches is None:
            self.launches = []

    def track(self) -> dict | None:
        """A new ``unknown`` launch slot, or ``None`` when nothing is published."""
        if not self.context_token:
            return None
        slot = {"replacement": "unknown"}
        self.launches.append(slot)
        return slot

    def last_slot(self) -> dict | None:
        return self.launches[-1] if self.launches else None

    def disposable(self) -> bool:
        """Every launch candidate has POSITIVE evidence no replacement runs.

        No candidates at all means retain: an attempt that published and then
        never recorded a launch has proved nothing.
        """
        return bool(self.launches) and all(
            slot.get("replacement") in ("none", "removed") for slot in self.launches)


def _dispose_context(record_id: str, attempt: _Attempt) -> None:
    """Discard this attempt's published handoff iff :meth:`_Attempt.disposable`.

    The ONE disposal decider (t2392). It reads nothing back from the store: the
    identity is the ``(nonce, token)`` pair saved at publish time. Anything
    uncertain keeps the handoff — expiry and the workflow's own release remove
    it later. Detached and best-effort: a restore never fails here.
    """
    if not (attempt.context_nonce and attempt.context_token):
        return
    if not attempt.disposable():
        return
    try:
        import repick_context
        repick_context.spawn_discard_detached(
            record_id, attempt.context_nonce, attempt.context_token,
            published_too=True)
    except Exception:  # noqa: BLE001 — cleanup must never fail a restore
        pass


def _spawn_sweep() -> None:
    """Start the detached handoff-store sweep (t2392); never waited for."""
    try:
        import repick_context
        repick_context.spawn_sweep_detached()
    except Exception:  # noqa: BLE001 — the sweep is housekeeping only
        pass


def _pin_context_store(command: str, store: str) -> str:
    """``command`` run with ``ENV_STORE`` set to ``store`` (t2392).

    A shell-level prefix, shell-quoted, so it rides the launch command itself:
    both launch paths already carry that string safely (`tmux_quote` for the
    same-pane respawn, `_env_prefixed` for a new window). It never goes on a
    ``-e`` flag, which `respawn_if_stamped` splices into its branch unquoted.
    """
    return f"env {ENV_STORE}={shlex.quote(store)} {command}"


def _prepare_context(record_id: str, nonce: str) -> tuple[bool, str, str, str]:
    """Build + publish this attempt's digest, all inside ONE budget (t2392).

    ``(published, reason, token, store)`` — ``store`` is the handoff store the
    digest was published to (``""`` unless published). Runs under the lease, after the under-lease
    survivor scan. The budget clock starts BEFORE the re-read, so a slow store
    cannot stretch lease-to-launch past `CONTEXT_BUILD_BUDGET`; the re-read —
    never the pre-lease record — is the build input. Never raises: every
    failure is a reason, and the caller continues the re-pick without context.
    """
    t_end = time.monotonic() + frozen_ops.CONTEXT_BUILD_BUDGET
    try:
        current = _reread(record_id, timeout=max(
            0.1, min(CONTEXT_REREAD_MAX, t_end - time.monotonic())))
    except Exception as exc:  # noqa: BLE001
        return False, f"error:{type(exc).__name__}", "", ""
    if not current:
        return False, "record_unreadable", "", ""
    if current.get("op_nonce", "") != nonce:
        return False, "record_changed", "", ""
    try:
        import repick_context
        min_build = (repick_context.PUBLISH_RESERVE + repick_context.REAP_SLICE
                     + 0.25)
        # Read BEFORE the build, from the same environment AND working
        # directory the build children inherit, so it names exactly the store
        # they write. Anchored here: a relative override would otherwise be
        # re-resolved against the replacement's cwd (the frozen project), which
        # is not where the digest went. JOINED, never normalized: the store
        # resolves with `realpath`, which follows a symlink BEFORE applying a
        # later `..`; `abspath` would drop `link/..` lexically and name another
        # directory.
        store = repick_context.store_root()
        if not os.path.isabs(store):
            store = os.path.join(os.getcwd(), store)
    except Exception as exc:  # noqa: BLE001
        return False, f"module:{type(exc).__name__}", "", ""
    remaining = t_end - time.monotonic()
    if remaining < min_build:
        return False, "budget_exhausted", "", ""
    try:
        ok, reason, token = repick_context.prepare_context(
            current, record_id, nonce, budget=remaining)
    except Exception as exc:  # noqa: BLE001 — documented never to raise; belt
        return False, f"error:{type(exc).__name__}", "", ""
    if ok and token and store:
        return True, reason, token, store
    return False, reason or "not_published", "", ""


def restore(record_id: str, *, repick: bool = False,
            session: str | None = None,
            with_context: bool = False) -> RestoreResult:
    """Restore one frozen record. Implements §D 1-5 in order.

    ``session`` pins a gone-pane restore to that tmux session (see
    `_resolve_target_session`); a same-pane restore never consults it, because
    its pane already sits where the user left it.

    After a SUCCESSFUL same-pane restore the window's companion is topped up
    (t2039): the new-window branch spawned one already, and a failed restore put
    the stand-in back, which keeps whatever companion its viewer had.
    """
    attempt = _Attempt()
    try:
        if with_context:
            result = _restore_attempt(record_id, repick=repick, session=session,
                                      attempt=attempt, with_context=True)
        else:
            result = _restore_attempt(record_id, repick=repick, session=session,
                                      attempt=attempt)
    finally:
        # Every return path AND an escaping exception (t2392). A plain restore
        # never publishes, so this is a no-op for it.
        _dispose_context(record_id, attempt)
    if result.ok and attempt.reused_pane:
        _companion_for_pane(attempt.reused_pane, attempt.root)
    return result


def _restore_attempt(record_id: str, *, repick: bool, session: str | None,
                     attempt: _Attempt, with_context: bool = False) -> RestoreResult:
    """The body of :func:`restore`; records the reused pane on ``attempt``."""
    mode = "repick" if repick else "resume"

    rec = _reread(record_id)
    if not rec:
        return RestoreResult(record_id, False, "no_record",
                             f"RESTORE_FAILED:{record_id}|no_record")

    pane_id = rec.get("pane_id", "")
    agent_kind = rec.get("agent_kind", "")
    session_id = rec.get("codeagent_session_id", "")
    attempt.root = rec.get("root", "")

    # --- preflight: everything that can fail WITHOUT touching the store -----
    # The rules live in `resume_blocker` / `repick_blocker` so the `ait ide`
    # offer (`agent_reopen gone`) reports exactly what this function accepts.
    blocker = resume_blocker(rec) if mode == "resume" else repick_blocker(rec)
    if blocker:
        outcome = blocker.split(":", 1)[0]
        return RestoreResult(record_id, False, outcome,
                             f"RESTORE_FAILED:{record_id}|{blocker}")

    if with_context:
        # ONE resolver call: the gate judges the agent this very command starts,
        # and the launch below uses this same string — never a rebuilt one.
        command, launch_agent = repick_launch(rec)
        reason = context_blocker(rec, command, launch_agent)
        if reason:
            outcome = reason.split(":", 1)[0]
            return RestoreResult(record_id, False, outcome,
                                 f"RESTORE_FAILED:{record_id}|{reason}")
    else:
        command = build_repick_argv(rec) if repick else build_resume_argv(rec)
    if not command:
        # A failed `--dry-run` probe IS the binary check: the wrapper resolves
        # the binary and the model, so there is no second `shutil.which` path to
        # keep in sync with it.
        return RestoreResult(record_id, False, "binary",
                             f"RESTORE_FAILED:{record_id}|binary")

    # A restore survivor (t1875) is refused BEFORE the recorded-pane probe: a
    # survivor at the recorded `%N` carries this record's stamp and would pass
    # that probe as the stand-in — and the same-pane branch would then
    # `respawn-pane -k` a running agent. Nothing is written here.
    refusal = _survivor_refusal(record_id)
    if refusal:
        outcome = "preflight" if refusal.startswith("preflight:") else "restore_survivor"
        return RestoreResult(record_id, False, outcome,
                             f"RESTORE_FAILED:{record_id}|{refusal}")

    # The recorded `pane_id` is a HINT, not a target. A retained `frozen` record
    # keeps its old `%N` after the window is closed or the tmux server restarts
    # — `_reconcile_frozen` returns `KEEP:<id>|pane_gone` and writes NOTHING —
    # so branching on it respawns a corpse and the record can never be restored
    # again (t1773). Resolve it against the SERVER before choosing the branch,
    # exactly as `agent_freeze.drop_record()` preflights its own target.
    if pane_id:
        verdict, facts = frozen_ops.probe_pane(pane_id)
        if verdict == "unknown":
            # Fail CLOSED, before any write: reading an unreachable tmux as
            # "gone" would mint a lease and drive a new-window launch that
            # cannot work, while the original stand-in may still be alive.
            return RestoreResult(
                record_id, False, "preflight",
                f"RESTORE_FAILED:{record_id}|preflight:tmux unreachable")
        if verdict != "present" or not facts or facts["frozen"] != record_id:
            # Gone, or a recycled `%N` that now carries somebody else's stamp.
            # Pane options die with the pane, so a missing stamp means it is not
            # ours — and `respawn-pane -k` on it would kill a stranger's agent.
            pane_id = ""

    model_note = agent_sessions.unknown_model_note(rec.get("agent_string", ""))
    if model_note:
        # Advisory: the wrapper resolves the project default, so the restore
        # works, just possibly on a different model than the frozen agent ran.
        print(f"WARNING:{record_id}|{model_note}", file=sys.stderr)

    transcript = rec.get("transcript_path", "")
    if transcript and not os.path.exists(transcript):
        # Advisory only: the transcript is not needed to resume, and refusing
        # here would block a restore that would otherwise work.
        print(f"WARNING:{record_id}|transcript missing: {transcript}",
              file=sys.stderr)

    # --- 1. restore-begin: state `restoring`, lease minted ------------------
    # `--owner-pid` is THIS process, and it is THIS process only because of the
    # exec chain `run-shell -b` -> aitask_frozen.sh -> `exec python`. The shell
    # replaces itself, so the Python process is the one tmux detached and the one
    # that outlives the respawn. A pid that is already dead would collapse the
    # lease to a bare timer and let reconcile abort this restore WHILE IT IS
    # STILL POLLING for the ack. If that exec chain ever becomes a fork, this
    # line has to change with it.
    try:
        _fail_at("begin")
    except _StageFailure as exc:
        return RestoreResult(record_id, False, "begin",
                             f"RESTORE_FAILED:{record_id}|begin:{exc}")
    rc, out = frozen_ops.store("restore-begin", record_id,
                               "--owner-pid", str(os.getpid()),
                               "--mode", mode)
    if rc != 0:
        return RestoreResult(record_id, False, "begin",
                             f"RESTORE_FAILED:{record_id}|{out.strip()}")
    nonce = frozen_ops.nonce_from(out.splitlines()[-1])

    # The same scan again, now UNDER THE LEASE. Only a restore of this record
    # can create its survivor, and that needs this lease — so between here and
    # the launch none can appear. The pre-lease scan above cannot promise that:
    # a concurrent restore may have launched and abandoned an attempt in
    # between. The rollback restores the stand-in into the probed pane (if it
    # was ours) and persists the reason, exactly as any refused launch does.
    refusal = _survivor_refusal(record_id)
    if refusal:
        outcome = "preflight" if refusal.startswith("preflight:") else "restore_survivor"
        detail = _rollback(record_id, nonce, pane_id, refusal.split("|", 1)[0])
        suffix = f"|{detail}" if detail else ""
        return RestoreResult(record_id, False, outcome,
                             f"RESTORE_FAILED:{record_id}|{refusal}{suffix}")

    # --- 1b. re-pick with context: build + publish under the lease (t2392) --
    # After the under-lease survivor scan, before anything launches. Nothing
    # here can fail the restore: without a published digest the re-pick goes
    # ahead plain, and says so.
    published = False
    if with_context:
        published, why, token, store = _prepare_context(record_id, nonce)
        if published:
            attempt.context_nonce = nonce
            attempt.context_token = token
            # The replacement must read the store this attempt wrote, whatever
            # the tmux server's own environment says.
            command = _pin_context_store(command, store)
        else:
            print(f"WARNING:{record_id}|context: none ({why})", file=sys.stderr)
    if published:
        env = _restore_env(record_id, nonce, mode, session_id,
                           agent_string=rec.get("agent_string", ""),
                           with_context=True)
    else:
        env = _restore_env(record_id, nonce, mode, session_id,
                           agent_string=rec.get("agent_string", ""))

    # --- 2. clear the ready mark, then respawn ------------------------------
    try:
        _fail_at("respawn")
        if pane_id:
            # ONE dispatch: the stamp check and the respawn cannot be separated,
            # so a server restart cannot slip between them and hand the kill an
            # unrelated pane. A miss touches nothing and yields no location.
            slot = attempt.track()
            if slot is None:
                fired, new_pane, new_pid, why = frozen_ops.respawn_if_stamped(
                    pane_id, command, option=FROZEN_OPTION, expect=record_id,
                    env=env, unset=STANDIN_READY_OPTION)
            else:
                sent: dict = {}
                fired, new_pane, new_pid, why = frozen_ops.respawn_if_stamped(
                    pane_id, command, option=FROZEN_OPTION, expect=record_id,
                    env=env, unset=STANDIN_READY_OPTION, dispatched=sent)
                # Positive evidence only: nothing dispatched, or the SAME
                # server's after-read shows the branch did not respawn. A
                # `pane-gone` / `server-restarted` after a dispatch proves
                # nothing — a replacement may run in a pane no longer tracked.
                if not fired and (not sent.get("sent")
                                  or why in ("stamp-mismatch", "respawn-failed")):
                    slot["replacement"] = "none"
            if not fired:
                print(f"WARNING:{record_id}|recorded pane {pane_id} not reused"
                      f" ({why}); restoring into a new window", file=sys.stderr)
                pane_id = ""
            else:
                attempt.reused_pane = pane_id
        if not pane_id:
            slot = attempt.track()
            if slot is None:
                new_pane, new_pid, error = _launch_into_new_window(
                    rec, command, env, session=session)
            else:
                new_pane, new_pid, error = _launch_into_new_window(
                    rec, command, env, session=session, disposal=slot)
            if error:
                raise OSError(error)
            # From here the NEW window is this attempt's pane (t1875): every
            # rollback, settle, liveness read and stamp clear below must address
            # it. Left empty, a rollback would put the record back to `frozen`
            # while the resumed agent kept running in a window nobody tracks.
            # It is stamped, so `_rollback`'s guarded respawn puts the stand-in
            # back into it exactly as it would on the same-pane branch.
            pane_id = new_pane
    except (_StageFailure, OSError, ValueError) as exc:
        if (isinstance(exc, _StageFailure) and attempt.context_token
                and not attempt.launches):
            # `_fail_at("respawn")` raises before any tmux call: nothing ran.
            attempt.launches.append({"replacement": "none"})
        # The reason is PERSISTED as `last_error` — the only channel back to the
        # user — so it carries the failure itself, not just the stage (t1784).
        detail = _rollback(record_id, nonce, pane_id, f"respawn:{exc}",
                           **_slot_kw(attempt.last_slot()))
        suffix = f"|{detail}" if detail else ""
        return RestoreResult(record_id, False, "respawn",
                             f"RESTORE_FAILED:{record_id}|respawn:{exc}{suffix}")
    frozen_ops.pause_at("respawn")

    # --- 3. restore-launched: the nonce-bound evidence of the respawn -------
    # THE HOOK CAN WIN THIS RACE. If the replacement already acked, the record is
    # `live` and this verb is refused — which is SUCCESS, not failure. Re-read
    # before deciding; see property 3 in the module docstring.
    rc, out = frozen_ops.store("restore-launched", record_id, "--nonce", nonce,
                               "--pane", new_pane, "--pane-pid", str(new_pid))
    if rc != 0:
        if rc == EXIT_NONCE_MISMATCH:
            return RestoreResult(record_id, False, "nonce_mismatch",
                                 f"RESTORE_FAILED:{record_id}|nonce_mismatch")
        current = _reread(record_id)
        decided = _decide_from_record(record_id, current, nonce, agent_kind)
        if decided is not None:
            return _settle(decided, record_id, nonce, pane_id,
                           **_slot_kw(attempt.last_slot()))
        detail = _rollback(record_id, nonce, pane_id, "launch_refused",
                           **_slot_kw(attempt.last_slot()))
        suffix = f"|{detail}" if detail else ""
        return RestoreResult(
            record_id, False, "launch_refused",
            f"RESTORE_FAILED:{record_id}|restore-launched:{out.strip()}{suffix}")

    # --- 4. wait for the acknowledgement ------------------------------------
    try:
        _fail_at("ack")
    except _StageFailure as exc:
        # Deliberately NO rollback: the replacement is running. Leaving the
        # record `restoring` is correct — reconcile liveness-confirms it via
        # `launch_pid` once the lease goes stale.
        return RestoreResult(record_id, False, "ack",
                             f"RESTORE_FAILED:{record_id}|ack:{exc}")

    # Pause HERE, not earlier, for the takeover test: by this point `launch_pid`
    # is recorded and the replacement is running, so reconcile's liveness row
    # genuinely wants to fire — and must still be refused because this owner is
    # alive. Pausing before `restore-launched` would only exercise the
    # indeterminate row, which declines to act for a different reason.
    frozen_ops.pause_at("ack")

    grace = frozen_ops.restore_ack_grace(rec.get("root") or None)
    deadline = time.time() + grace
    while True:
        current = _reread(record_id)
        decided = _decide_from_record(record_id, current, nonce, agent_kind)
        if decided is None:
            decided = _rollout_confirm(record_id, current, nonce, agent_kind)
        if decided is not None:
            return _settle(decided, record_id, nonce, pane_id,
                           **_slot_kw(attempt.last_slot()))
        if time.time() >= deadline:
            break
        time.sleep(POLL_INTERVAL)

    # --- 5. liveness fallback ----------------------------------------------
    # Grace elapsed with no verified ack (no hook, no matching rollout) and no
    # error. Confirm ONLY on positive evidence that the process in the pane is
    # the one we launched: the store refuses `restore-confirm` unless
    # `launch_pid` is set and matches, and refuses past a recorded mismatch.
    # The captures are KEPT — `ack=liveness` never verified the session id, and
    # deleting the only copy on that evidence is what this whole protocol exists
    # to prevent.
    observed_pane, observed_pid = frozen_ops.pane_location(pane_id or new_pane)
    if not observed_pane or not observed_pid:
        # The pane went away while we waited. Falling back to the values from
        # BEFORE the wait would confirm a replacement that is no longer there —
        # and because those stale values still equal `launch_pid`, the store
        # would accept it. Confirming on evidence that has expired is exactly
        # what the liveness path must not do.
        detail = _rollback(record_id, nonce, pane_id, "agent_exited",
                           **_slot_kw(attempt.last_slot()))
        suffix = f"|{detail}" if detail else ""
        return RestoreResult(record_id, False, "agent_exited",
                             f"RESTORE_FAILED:{record_id}|agent_exited{suffix}")
    rc, out = frozen_ops.store("restore-confirm", record_id, "--nonce", nonce,
                               "--pane", observed_pane,
                               "--pane-pid", str(observed_pid))
    if rc == EXIT_NONCE_MISMATCH:
        return RestoreResult(record_id, False, "nonce_mismatch",
                             f"RESTORE_FAILED:{record_id}|nonce_mismatch")
    if rc != 0:
        # Most often a mismatch the hook persisted after the last poll: the
        # store refuses to confirm past it (t2040). Settle it like any other
        # verdict, or the record stays `restoring` with no stand-in back.
        current = _reread(record_id)
        decided = _decide_from_record(record_id, current, nonce, agent_kind)
        if decided is not None:
            return _settle(decided, record_id, nonce, pane_id,
                           **_slot_kw(attempt.last_slot()))
        return RestoreResult(record_id, False, "confirm_refused",
                             f"RESTORE_FAILED:{record_id}|restore-confirm:{out.strip()}")
    retained = _clear_frozen_stamp(pane_id, record_id, nonce, observed_pid)
    return RestoreResult(
        record_id, True, "liveness",
        f"RESTORED:{record_id}|liveness{_liveness_note(agent_kind)}{retained}")


def _liveness_note(agent_kind: str) -> str:
    """Why a `liveness` outcome kept the captures.

    Nothing proved the session within the grace: no hook ack, and for a codex
    resume no rollout evidence either (e.g. the process could not be inspected). The note
    says so inline, so the outcome does not read as an unexplained downgrade.
    It is the same for every agent since t2040: codex is no longer
    liveness-only.
    """
    return " (captures kept: session id unverified)"


def _rollout_confirm(record_id: str, rec: dict, nonce: str,
                     agent_kind: str) -> RestoreResult | None:
    """Verify a codex resume from the process it launched, or None (t2040).

    ``rec`` is the record as just re-read. The evidence is the session of the
    rollout that ``launch_pid`` holds open
    (`agent_sessions.codex_resume_evidence`, which yields nothing for anything
    but a codex record in `resume` mode). No evidence YET is not a verdict: the
    poll keeps waiting, and the grace still ends in the liveness fallback.

    With evidence, the STORE decides: `restore-confirm --rollout-session`
    verifies a match (``ack=rollout``, captures deleted) and persists a mismatch
    as ``<nonce>:session_mismatch`` (exit 7). Any refusal is re-read through
    `_decide_from_record`, the single interpreter of the record, so a mismatch
    reaches `_settle`'s rollback, and a hook ack that won the race reads as
    success. A refusal it cannot interpret means keep waiting.
    """
    launch_pid = frozen_ops.int_or_zero(rec.get("launch_pid"))
    if not launch_pid:
        return None
    session_id = agent_sessions.codex_resume_evidence(rec, launch_pid)
    if not session_id:
        return None
    pane, pane_pid = frozen_ops.pane_location(rec.get("pane_id", ""))
    if not pane or pane_pid != launch_pid:
        return None
    rc, _out = frozen_ops.store("restore-confirm", record_id, "--nonce", nonce,
                                "--pane", pane, "--pane-pid", str(pane_pid),
                                "--rollout-session", session_id)
    if rc == 0:
        retained = _clear_frozen_stamp(pane, record_id, nonce, pane_pid)
        return RestoreResult(record_id, True, "rollout",
                             f"RESTORED:{record_id}|rollout{retained}")
    if rc == EXIT_NONCE_MISMATCH:
        return RestoreResult(record_id, False, "nonce_mismatch",
                             f"RESTORE_FAILED:{record_id}|nonce_mismatch")
    return _decide_from_record(record_id, _reread(record_id), nonce, agent_kind)


def _decide_from_record(record_id: str, rec: dict, nonce: str,
                        agent_kind: str) -> RestoreResult | None:
    """Read one of the four §D outcomes off the record, or None to keep waiting.

    The single place the record is interpreted, so the poll loop and every
    refused-verb re-read reach the same verdict from the same fields.
    """
    if not rec:
        return RestoreResult(record_id, False, "no_record",
                             f"RESTORE_FAILED:{record_id}|record vanished")

    # VERIFIED: the hook acknowledged (`ack=hook`), or the resumed codex's open
    # rollout matched (`ack=rollout`, t2040; this coordinator's own confirm, or
    # reconcile's). The store already verified the session id and deleted the
    # captures.
    if rec.get("state") == "live" and rec.get("ack") in ("hook", "rollout"):
        ack = rec.get("ack")
        # The record's `pane_pid` is the agent's: the hook ack and
        # `restore-confirm` both record the location they verified.
        retained = _clear_frozen_stamp(rec.get("pane_id", ""), record_id, nonce,
                                       frozen_ops.int_or_zero(rec.get("pane_pid")))
        return RestoreResult(record_id, True, ack,
                             f"RESTORED:{record_id}|{ack}{retained}")

    # A mismatch is persisted on the record because the hook has no return
    # channel to this detached process. It is nonce-scoped so a stale error from
    # an earlier attempt cannot abort this one.
    last_error = rec.get("last_error", "")
    if last_error.startswith(f"{nonce}:"):
        reason = last_error.split(":", 1)[1] or "session_mismatch"
        return RestoreResult(record_id, False, "session_mismatch",
                             f"RESTORE_FAILED:{record_id}|{reason}")

    # Someone else finished the transaction (reconcile, or a liveness confirm).
    if rec.get("state") == "live" and rec.get("ack") == "liveness":
        retained = _clear_frozen_stamp(rec.get("pane_id", ""), record_id, nonce,
                                       frozen_ops.int_or_zero(rec.get("pane_pid")))
        return RestoreResult(
            record_id, True, "liveness",
            f"RESTORED:{record_id}|liveness{_liveness_note(agent_kind)}{retained}")

    pane_id = rec.get("pane_id", "")
    if pane_id:
        facts = frozen_ops.pane_facts(pane_id)
        # BOTH shapes of "the replacement is gone" end the wait, and the second
        # is easy to miss: with `remain-on-exit` set the pane stays as a corpse
        # (`pane_dead=1`), but WITHOUT it the pane simply vanishes and
        # `pane_facts` returns {}. Treating only the first as an exit leaves the
        # poll running to the grace and then liveness-confirming a record whose
        # agent died seconds earlier — reporting success for nothing.
        if not facts:
            return RestoreResult(record_id, False, "agent_exited",
                                 f"RESTORE_FAILED:{record_id}|agent_exited")
        if frozen_ops.int_or_zero(facts.get("pane_dead")):
            return RestoreResult(record_id, False, "agent_exited",
                                 f"RESTORE_FAILED:{record_id}|agent_exited")
    return None


def restore_all(*, repick: bool = False,
                session: str | None = None) -> list[RestoreResult]:
    """Restore every `frozen` record, sequentially.

    One record's failure never stops the batch — a user with three frozen agents
    and one broken binary should get the other two back.
    """
    rc, out = frozen_ops.store("list", "--state", "frozen")
    if rc != 0:
        return []
    results: list[RestoreResult] = []
    for line in out.splitlines():
        if not line.startswith("SESSION:"):
            continue
        record_id = line[len("SESSION:"):].split("|", 1)[0].strip()
        if not record_id:
            continue
        try:
            results.append(restore(record_id, repick=repick, session=session))
        except Exception as exc:            # never abandon the rest of the batch
            results.append(RestoreResult(
                record_id, False, "error",
                f"RESTORE_FAILED:{record_id}|{exc}"))
    return results


# --- CLI --------------------------------------------------------------------


def main(argv: list[str]) -> int:
    """`restore <id> [--repick [--with-context]] [--session S]` / `restore --all [--repick] [--session S]`.

    Exit codes match `aitask_frozen.sh`'s documented contract: 0 all-ok,
    1 some-failed, 2 usage.
    """
    args = list(argv)
    if args and args[0] == "restore":
        args = args[1:]
    # `--session` first: its value is taken verbatim and may itself start with
    # `-` (a session literally named `-n`), so it must leave `args` before any
    # other flag scan could mistake it for an option.
    args, session, err = take_session_arg(args)
    if err:
        print(f"ERROR:{err}", file=sys.stderr)
        return 2
    repick = "--repick" in args
    with_context = "--with-context" in args
    args = [a for a in args if a not in ("--repick", "--with-context")]
    if with_context and (not repick or "--all" in args):
        print("Usage: aitask_frozen.sh restore <id> --repick --with-context"
              " [--session NAME]  (--with-context needs --repick, never --all)",
              file=sys.stderr)
        return 2

    if args and args[0] == "--all":
        if len(args) != 1:
            print("Usage: aitask_frozen.sh restore --all [--repick] [--session NAME]",
                  file=sys.stderr)
            return 2
        results = restore_all(repick=repick, session=session)
        for result in results:
            print(result.line)
        ok = sum(1 for r in results if r.ok)
        print(f"RESTORE_ALL:{ok}/{len(results)}")
        sys.stdout.flush()
        _spawn_sweep()                  # the last action, never waited for
        return 0 if ok == len(results) else 1

    if len(args) != 1 or not args[0] or args[0].startswith("-"):
        print("Usage: aitask_frozen.sh restore <id> [--repick [--with-context]]"
              " [--session NAME] | restore --all", file=sys.stderr)
        return 2

    if with_context:
        result = restore(args[0], repick=repick, session=session,
                         with_context=True)
    else:
        result = restore(args[0], repick=repick, session=session)
    print(result.line)
    sys.stdout.flush()
    _spawn_sweep()                      # the last action, never waited for
    return 0 if result.ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
