"""Unit tests for the freeze engine (t1705_4).

No tmux and no store file: :class:`_FakeTmux` records every gateway call and
replays scripted answers, and :func:`agent_frozen_ops.store` is replaced by a
fake wrapper that drives a real in-memory :class:`agent_sessions.SessionsFile`
through the SAME transition functions the wrapper would. That keeps the state
machine honest — a refusal here is a real ``TransitionRefused``, not a string a
stub decided to return — while leaving the process boundary out of it.

Both seams live on the SHARED module (`lib/agent_frozen_ops.py`, t1738), not on
`agent_freeze` — the engines reach them by late binding, so one swap covers the
freeze engine and the restore coordinator alike. `tests/test_agent_frozen_ops.py`
pins that contract; this file consumes it.

Two things this file owns that the live suite deliberately does not:

* **the stale-nonce guard.** ``freeze_commit`` validates STATE BEFORE NONCE
  (``_require_state`` then ``_require_nonce``), so a stale-nonce commit against
  a record that reconcile has already put back to ``live`` returns
  ``TRANSITION_REFUSED`` and never reaches the nonce check — a test written that
  way would pass while proving nothing. The only state in which the nonce guard
  is reachable is ``freezing``, which ``lease_take``'s injectable ``now=`` /
  ``pid_alive=`` produce directly. ``NonceGuardTests`` drives exactly that, and
  ships the negative control that motivated the move.
* **the failure-injection rollbacks**, at the level of "which store verb and
  which tmux call did each stage actually make", which a live run can only
  infer from the resulting state.

Run: python3 tests/test_agent_freeze.py
"""

from __future__ import annotations

import contextlib
import copy
import hashlib
import io
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts"))
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts" / "lib"))

os.environ.pop("TMUX", None)
os.environ.pop("TMUX_PANE", None)

import agent_sessions  # noqa: E402
import agent_freeze  # noqa: E402
import agent_frozen_ops  # noqa: E402

AGENT_PANE = "%1"
AGENT_PID = 4242
# The real paired observer, captured before any test stubs it: the shell-pane
# freeze tests (t2077) run it against a fake `/proc`.
_REAL_CODEX_OBSERVE = agent_sessions.codex_observe_pid
#: The real pre-kill harvest, captured before `_install_harvest_stub` replaces
#: it: `DropLegacyReceiptRealHarvestTests` runs the real helper (t2337).
_REAL_HARVEST_RECORD = agent_freeze._harvest_record
# drop's keepalive (t2495). The scripted `_FakeTmux` models no sessions, so the
# `_FreezeTestCase` fixture swaps these for a recorder; the real ones run on the
# stateful `WindowTmux` (`_CloseCase` restores them — see `DropKeepaliveTests`).
_REAL_KEEPALIVE_START = agent_frozen_ops.keepalive_start
_REAL_KEEPALIVE_STOP = agent_frozen_ops.keepalive_stop
STANDIN_PID = 8888


def _harvest_receipt_text(data: bytes, store: str) -> str:
    """A receipt as a successful CURRENT harvest leaves it (sha, store, cert;
    lib/sitrep_harvest.py receipt_text). A legacy receipt without `cert=`
    authorises no drop since t2175_6."""
    return (f"sha256={hashlib.sha256(data).hexdigest()}\nstore={store}\n"
            f"cert={agent_sessions.HARVEST_RECEIPT_CERT}\n")


def _reaped_pid() -> int:
    """A pid that is provably gone: spawned, exited, and reaped."""
    proc = subprocess.Popen([sys.executable, "-c", ""])
    proc.wait()
    return proc.pid


class _FakeTmux:
    """Records gateway argv and answers `display-message` from a pane model.

    The pane model is a plain dict so a test can mutate it between calls —
    which is what makes "read the location AFTER the respawn" observable rather
    than assumed.
    """

    def __init__(self, panes: dict[str, dict[str, str]]) -> None:
        self.panes = panes
        self.calls: list[list[str]] = []
        self.capture_text = "line one\nline two\n"
        self.respawn_ok = True
        self.set_option_ok = True
        # Options whose `set-option -pu` fails — inside an `if-shell` branch
        # too, which still answers 0, exactly as tmux does (t2062).
        self.unset_fail: set[str] = set()
        self.capture_rc = 0
        # `list_panes_ok` fails the TARGETED listings (the sibling count, a
        # session enumeration); `list_panes_all_ok` fails the whole-server
        # `list-panes -a` scan (the restore-survivor guard, t1875) — two
        # different questions a test may want to break separately.
        self.list_panes_ok = True
        self.list_panes_all_ok = True
        self.kill_ok = True
        # `#{pid}` is SERVER-scoped: it expands for every pane, and — measured
        # on tmux 3.6a — even for a gone one. A test models a server restart by
        # changing it.
        self.server_pid = "9999"

    # -- the TmuxClient surface agent_freeze uses --------------------------
    def run(self, args, timeout=None):
        self.calls.append(list(args))
        verb = args[0] if args else ""
        if verb == "display-message":
            return self._display(args)
        if verb == "capture-pane":
            return (self.capture_rc, self.capture_text if self.capture_rc == 0
                    else "")
        if verb == "set-option":
            return self._set_option(args)
        if verb == "respawn-pane":
            return self._respawn(args)
        if verb == "list-panes":
            return self._list_panes(args)
        if verb in ("kill-pane", "kill-window"):
            return self._kill(args)
        if verb == "if-shell":
            return self._if_shell(args)
        return 0, ""

    # -- helpers ------------------------------------------------------------
    _COND = re.compile(r"^#\{==:#\{([^}]+)\},(.*)\}$")
    _AND = re.compile(r"^#\{&&:(.*)\}$")

    def _cond_holds(self, cond, pane):
        """`#{==:#{opt},val}`, or a binary `#{&&:A,B}` of such conditions."""
        both = self._AND.match(cond)
        if both:
            operands, depth, start = [], 0, 0
            body = both.group(1)
            for i, ch in enumerate(body):
                if ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                elif ch == "," and depth == 0:
                    operands.append(body[start:i])
                    start = i + 1
            operands.append(body[start:])
            assert len(operands) == 2, f"`&&` is binary: {cond!r}"
            return all(self._cond_holds(c, pane) for c in operands)
        match = self._COND.match(cond)
        assert match, f"unrecognised if-shell condition: {cond!r}"
        return self._field(pane, match.group(1)) == match.group(2)

    def _field(self, pane, key):
        """One format field; `#{pid}` is SERVER-scoped, as in `_display`."""
        if key == "pid":
            return self.server_pid
        return str(pane.get(key, ""))

    def _if_shell(self, args):
        """`if-shell -F -t <pane> <condition> <branch>`, as the server runs it.

        The condition — an equality, or a compound `&&` of two (t2066) — is
        evaluated against the pane model and, on a match, the
        branch's ` ; `-joined commands are run IN ORDER THROUGH `run` — so each
        nested `set-option` / `respawn-pane` / `kill-*` is recorded in `calls`
        exactly as a bare one would be, and a rejected branch records nothing.
        The sequence stops at the first failing command, which is what makes
        `respawn_ok = False` leave no token and `kill_ok = False` leave the pane
        present (t1773 measured the real server aborts the same way). The
        `if-shell` itself always answers 0, as tmux does.
        """
        pane = self.panes.get(self._target(args))
        if pane is None:
            return 1, ""
        if not self._cond_holds(args[-2], pane):
            return 0, ""
        for piece in args[-1].split(" ; "):
            rc, _ = self.run(shlex.split(piece))
            if rc != 0:
                break
        return 0, ""

    def _target(self, args):
        return args[args.index("-t") + 1] if "-t" in args else ""

    def _display(self, args):
        """`display-message -p -t <pane> <fmt>` against the pane model.

        A GONE pane answers as tmux does (measured on 3.6a/3.8a, and as
        `WindowTmux` models it): rc 0, every pane-scoped field empty, and the
        server-scoped `#{pid}` still expanded. That shape is the positive
        absence evidence `probe_pane_strict` requires (t2495).
        """
        pane = self.panes.get(self._target(args))
        fmt = args[-1]
        fields = []
        for spec in fmt.split("\t"):
            key = spec.strip("#{}")
            if key == "pid":
                fields.append(self.server_pid)
            else:
                fields.append("" if pane is None else str(pane.get(key, "")))
        return 0, "\t".join(fields) + "\n"

    def _set_option(self, args):
        if not self.set_option_ok:
            return 1, ""
        if "-pu" in args and args[-1] in self.unset_fail:
            return 1, ""
        pane = self.panes.get(self._target(args))
        if pane is None:
            return 1, ""
        if "-pu" in args:
            pane[args[-1]] = ""
        else:
            pane[args[-2]] = args[-1]
        return 0, ""

    def _respawn(self, args):
        if not self.respawn_ok:
            return 1, ""
        pane = self.panes.get(self._target(args))
        if pane is None:
            return 1, ""
        # `respawn-pane -k` replaces the PROCESS and keeps the pane id and every
        # pane-scoped option — the fact the whole design rests on (t1705_1).
        pane["pane_pid"] = str(STANDIN_PID)
        pane["pane_dead"] = "0"
        return 0, ""

    def _list_panes(self, args):
        """Answer from the pane model, honouring the requested -F format.

        Generic over the format string so a caller asking for
        `FROZEN_AWARE_PANE_FORMAT` and one asking for the reconcile format both
        get coherent rows out of the same model.

        A `%N` TARGET RESOLVES TO THAT PANE'S WINDOW, exactly as real tmux does
        (verified: `list-panes -t %2` lists every pane of %2's window). Modelling
        that faithfully is what lets a test express a pane whose window is NOT
        the one its record names — the case where counting siblings by the
        stored window name and killing by pane id disagree.
        """
        if "-a" in args:
            if not self.list_panes_all_ok:
                return 1, ""
        elif not self.list_panes_ok:
            return 1, ""
        target = self._target(args)
        if target.startswith("%"):
            pane = self.panes.get(target)
            if pane is None:
                return 1, ""
            window = pane.get("window_name", "")
        else:
            window = target.split(":")[-1] if ":" in target else target
        fmt = args[args.index("-F") + 1] if "-F" in args else ""
        rows = []
        for pane in self.panes.values():
            if window and pane.get("window_name") not in (window, ""):
                continue
            fields = []
            for spec in fmt.split("\t"):
                fields.append(self._field(pane, spec.strip("#{}")))
            rows.append("\t".join(fields))
        return 0, "\n".join(rows) + ("\n" if rows else "")

    def _kill(self, args):
        if not self.kill_ok:
            return 1, "kill refused"
        target = self._target(args)
        if args[0] == "kill-window":
            window = self.panes.get(target, {}).get("window_name")
            for pid in [k for k, v in self.panes.items()
                        if v.get("window_name") == window]:
                self.panes.pop(pid, None)
        else:
            self.panes.pop(target, None)
        return 0, ""

    def calls_of(self, verb: str) -> list[list[str]]:
        return [c for c in self.calls if c and c[0] == verb]


class _FakeStore:
    """`aitask_agent_sessions.sh` without the process boundary.

    Verbs are dispatched to the REAL `agent_sessions` transition functions, so
    the exit codes and refusal lines below are produced by the store's own
    rules. Only the mutex and the JSON round trip are elided.
    """

    def __init__(self, sf: agent_sessions.SessionsFile) -> None:
        self.sf = sf
        self.calls: list[tuple[str, ...]] = []
        self.fail_verbs: dict[str, int] = {}   # verb -> exit code to force

    def __call__(self, *argv: str, timeout: float = 20.0):
        self.calls.append(tuple(argv))
        verb = argv[0]
        if verb in self.fail_verbs:
            code = self.fail_verbs[verb]
            return code, f"FORCED:{verb}"
        try:
            return self._dispatch(verb, argv[1:])
        except agent_sessions.TransitionRefused as exc:
            return agent_freeze.EXIT_TRANSITION_REFUSED, str(exc)
        except agent_sessions.NonceMismatch as exc:
            return agent_freeze.EXIT_NONCE_MISMATCH, str(exc)
        except agent_sessions.LeaseHeld as exc:
            return agent_freeze.EXIT_LEASE_HELD, str(exc)
        except agent_sessions.SessionMismatch as exc:
            # The real CLI persists the mismatch before exiting 7; here the
            # in-memory store already holds it, since the verb mutated it first.
            return agent_freeze.EXIT_SESSION_MISMATCH, str(exc)
        except (ValueError, KeyError) as exc:
            return 4, f"ERROR:{exc}"

    def _arg(self, argv, name, default=""):
        return argv[argv.index(name) + 1] if name in argv else default

    def _dispatch(self, verb, argv):
        if verb == "show":
            rec = self.sf.by_id(argv[0])
            if rec is None:
                return 4, f"ERROR:no such record: {argv[0]}"
            if "--json" in argv:
                return 0, "RECORD:" + json.dumps(vars(rec))
            return 0, "\n".join(f"{k}:{v}" for k, v in vars(rec).items())
        if verb == "list":
            out = []
            for rec in self.sf.sessions:
                out.append(f"SESSION:{rec.id}|{rec.state}|{rec.root}|"
                           f"{rec.window}|{rec.pane_id}|{rec.task_id}|"
                           f"{rec.agent_string}|{rec.state_at}")
            return 0, "\n".join(out)
        if verb == "upsert":
            # ABSENT MUST BE `None`, NOT `""`. Both the store's blank-is-not-
            # supplied rule (t1807) and the deliberate clear (t1804) hinge on
            # that distinction, so a fake that flattens it would pass while the
            # real wrapper failed.
            self.sf, line = agent_sessions.upsert(
                self.sf,
                root=self._arg(argv, "--root"),
                window=self._arg(argv, "--window"),
                pane=self._arg(argv, "--pane"),
                pane_pid=int(self._arg(argv, "--pane-pid", "0")),
                id=self._arg(argv, "--id", None),
                session_id=self._arg(argv, "--session-id", None),
                transcript=self._arg(argv, "--transcript", None),
                agent_string=self._arg(argv, "--agent-string", None),
                operation=self._arg(argv, "--operation", None),
                task_id=self._arg(argv, "--task-id", None),
                clear_session_id="--clear-session-id" in argv,
            )
            return 0, line
        if verb == "fill-task":
            self.sf, line = agent_sessions.fill_task(
                self.sf, argv[0],
                operation=self._arg(argv, "--operation"),
                task_id=self._arg(argv, "--task-id"))
            return 0, line
        if verb == "freeze-begin":
            self.sf, line = agent_sessions.freeze_begin(
                self.sf, argv[0],
                capture_ansi=self._arg(argv, "--capture-ansi"),
                capture_txt=self._arg(argv, "--capture-txt"),
                lines=int(self._arg(argv, "--lines", "0")),
                owner_pid=int(self._arg(argv, "--owner-pid", "0")),
            )
            return 0, line
        if verb == "freeze-commit":
            self.sf, line = agent_sessions.freeze_commit(
                self.sf, argv[0], nonce=self._arg(argv, "--nonce"),
                pane=self._arg(argv, "--pane"),
                pane_pid=int(self._arg(argv, "--pane-pid", "0")),
            )
            return 0, line
        if verb == "freeze-abort":
            self.sf, line = agent_sessions.freeze_abort(
                self.sf, argv[0], nonce=self._arg(argv, "--nonce"))
            return 0, line
        if verb == "restore-begin":
            self.sf, line = agent_sessions.restore_begin(
                self.sf, argv[0], mode=self._arg(argv, "--mode", "resume"),
                owner_pid=int(self._arg(argv, "--owner-pid", "0")))
            return 0, line
        if verb == "restore-launched":
            self.sf, line = agent_sessions.restore_launched(
                self.sf, argv[0], nonce=self._arg(argv, "--nonce"),
                pane=self._arg(argv, "--pane"),
                pane_pid=int(self._arg(argv, "--pane-pid", "0")))
            return 0, line
        if verb == "restore-confirm":
            self.sf, line = agent_sessions.restore_confirm(
                self.sf, argv[0], nonce=self._arg(argv, "--nonce"),
                pane=self._arg(argv, "--pane"),
                pane_pid=int(self._arg(argv, "--pane-pid", "0")),
                rollout_session=self._arg(argv, "--rollout-session", None))
            return 0, line
        if verb == "restore-abort":
            self.sf, line = agent_sessions.restore_abort(
                self.sf, argv[0], nonce=self._arg(argv, "--nonce"))
            return 0, line
        if verb == "standin-respawned":
            self.sf, line = agent_sessions.standin_respawned(
                self.sf, argv[0], nonce=self._arg(argv, "--nonce"),
                pane=self._arg(argv, "--pane"),
                pane_pid=int(self._arg(argv, "--pane-pid", "0")))
            return 0, line
        if verb == "lease-take":
            self.sf, line = agent_sessions.lease_take(
                self.sf, argv[0],
                owner_pid=int(self._arg(argv, "--owner-pid", "0")))
            return 0, line
        if verb == "lease-release":
            self.sf, line = agent_sessions.lease_release(
                self.sf, argv[0], nonce=self._arg(argv, "--nonce"))
            return 0, line
        if verb == "drop":
            raw_nonce = self._arg(argv, "--nonce", None)
            try:
                self.sf, line = agent_sessions.drop(
                    self.sf, argv[0], nonce=raw_nonce,
                    skip_harvest="--skip-harvest" in argv)
            except agent_sessions.HarvestRequired as exc:
                return agent_freeze.EXIT_HARVEST_REQUIRED, str(exc)
            return 0, line
        if verb == "purge":
            return 0, "PURGED:0"
        return 2, f"unknown verb: {verb}"

    def verbs(self) -> list[str]:
        return [c[0] for c in self.calls]


class _FixedLease:
    """A `_Lease` stand-in that hands out a nonce already known to the test.

    It also RECORDS whether it was called, which is the assertion that keeps
    reconcile's lazy-lease rule honest: a row that takes no action must not
    lease, because `lease-take` writes and nothing clears the lease afterwards.
    """

    def __init__(self, nonce: str) -> None:
        self.nonce = nonce
        self.calls = 0

    def __call__(self) -> str:
        self.calls += 1
        return self.nonce


class _FreezeTestCase(unittest.TestCase):
    """Wires the fakes and a private frozen/capture root."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

        self.root = self.tmp / "project"
        (self.root / "aitasks" / "metadata").mkdir(parents=True)
        (self.root / "aitasks" / "metadata" / "project_config.yaml").write_text(
            "# no frozen: section — the default cap is the normal path\n"
        )

        os.environ[agent_sessions.FROZEN_DIR_ENV] = str(self.tmp / "frozen")
        self.addCleanup(os.environ.pop, agent_sessions.FROZEN_DIR_ENV, None)
        os.environ["AITASKS_TEST_MODE"] = "1"
        self.addCleanup(os.environ.pop, "AITASKS_TEST_MODE", None)
        os.environ["AITASKS_FROZEN_STANDIN_CMD"] = "true"
        self.addCleanup(os.environ.pop, "AITASKS_FROZEN_STANDIN_CMD", None)
        for var in ("AITASKS_FREEZE_FAIL_AT", "AITASKS_DROP_FAIL_AT",
                    "AITASKS_FROZEN_PAUSE_AT"):
            os.environ.pop(var, None)
            self.addCleanup(os.environ.pop, var, None)

        self.sf = agent_sessions.SessionsFile()
        # As the SessionStart hook records it: the task pair comes from the
        # window name (hook step 6). `TaskRefBackfillTests` blanks it.
        self.sf, line = agent_sessions.upsert(
            self.sf, root=str(self.root), window="agent-pick-1705",
            pane=AGENT_PANE, pane_pid=AGENT_PID, pane_alive=lambda pid: True,
            operation="pick", task_id="1705",
        )
        self.rid = line.split(":")[1].split("|")[0]

        self.panes = {
            AGENT_PANE: {
                "session_name": "aitasks",
                "window_name": "agent-pick-1705",
                "pane_id": AGENT_PANE,
                "pane_pid": str(AGENT_PID),
                "pane_dead": "0",
                "pane_current_path": str(self.root),
                agent_freeze.RECORD_OPTION: self.rid,
                agent_freeze.FROZEN_OPTION: "",
                agent_freeze.STANDIN_READY_OPTION: "",
                agent_freeze.AGENT_SESSION_OPTION: "sess-abc",
            }
        }
        self.tmux = _FakeTmux(self.panes)
        self.store = _FakeStore(self.sf)
        self._install(self.tmux, self.store)
        self._install_codex_observers()
        self._install_harvest_stub()
        self._install_keepalive_recorder()

    def _install_keepalive_recorder(self) -> None:
        """drop's keepalive as two pseudo-calls in ``self.tmux.calls``.

        ``["<keepalive-start>", verb]`` / ``["<keepalive-stop>"]``, sent through
        ``self.tmux.run`` (which answers an unknown verb with ``(0, "")``) so an
        order test — and any wrapper a test puts around ``run`` — places them
        among the real tmux calls. The real setup and teardown are covered on
        `WindowTmux` (`DropKeepaliveTests`).
        """
        def _start(record_id, nonce, *, verb="close"):
            self.tmux.run(["<keepalive-start>", verb])
            return agent_frozen_ops.Keepalive("$90", "%900", "ka", "tok")

        def _stop(keep):
            if keep is not None:
                self.tmux.run(["<keepalive-stop>"])

        self._patch(agent_frozen_ops, "keepalive_start", _start)
        self._patch(agent_frozen_ops, "keepalive_stop", _stop)

    # --- sitrep harvest (t2175_2) -----------------------------------------
    #
    # Stubbed for EVERY test: the real helper would read the real session
    # store through its own wrapper. The default answer is a SUCCESSFUL harvest
    # that writes the real receipt format beside the capture, so the store's
    # drop gate sees exactly what it sees in production after a harvest.

    def _install_harvest_stub(self) -> None:
        self.harvest_calls: list[tuple[str, float]] = []
        self.harvest_result: tuple[bool, str] = (True, "HARVESTED:stub")

        def _harvest(record_id, timeout):
            self.harvest_calls.append((record_id, timeout))
            ok, why = self.harvest_result
            rec = self.store.sf.by_id(record_id)
            if ok and rec is not None and rec.capture_txt \
                    and os.path.isfile(rec.capture_txt):
                data = Path(rec.capture_txt).read_bytes()
                Path(rec.capture_txt + agent_sessions.HARVEST_RECEIPT_SUFFIX
                     ).write_text(_harvest_receipt_text(data, "stub"))
            return ok, why

        self._patch(agent_freeze, "_harvest_record", _harvest)

        # The freeze verb's harvest is detached; by default record the spawn
        # instead of starting a real process.
        self.spawned_harvests: list[str] = []
        self.spawn_result = True

        def _spawn(record_id):
            self.spawned_harvests.append(record_id)
            return self.spawn_result

        self._patch(agent_freeze, "_spawn_harvest_detached", _spawn)

    # --- codex session capture (t1804) ------------------------------------
    #
    # Stubbed for EVERY test, not just the capture ones: `AGENT_PID` is a plain
    # integer that may name a real process on the machine running the suite, and
    # an unstubbed observer would read that stranger's `/proc` entry — a unit
    # test whose result depends on what else is running. The default is the
    # quietest possible answer ("could not look"), which changes nothing.

    def _patch(self, obj, name, value) -> None:
        previous = getattr(obj, name)
        setattr(obj, name, value)
        self.addCleanup(setattr, obj, name, previous)

    def _install_codex_observers(self) -> None:
        self.codex_session = ("", "", agent_sessions.MISS_NO_PROCESS)
        self.codex_model = (False, "")
        self.codex_agent_strings: dict[str, str] = {}
        self.codex_probe_pids: list[int] = []

        def _session_for_pid(pid, **_kw):
            self.codex_probe_pids.append(pid)
            return self.codex_session

        def _observe_pid(pid, **_kw):
            # The freeze's one paired read (t2077): session AND model from one
            # process. Composed from the same two knobs the tests already set.
            self.codex_probe_pids.append(pid)
            session_id, transcript, miss = self.codex_session
            cli_id = "" if miss else self.codex_model[1]
            return session_id, transcript, cli_id, miss

        self._patch(agent_sessions, "codex_session_for_pid", _session_for_pid)
        self._patch(agent_sessions, "codex_observe_pid", _observe_pid)
        self._patch(agent_sessions, "codex_process_model",
                    lambda pid, **_kw: self.codex_model)
        self._patch(agent_freeze, "_codex_agent_string",
                    lambda cli_id, root: self.codex_agent_strings.get(cli_id, ""))
        # The t1850 agent-string recovery reads the same live process, so it is
        # stubbed for the same reason: "could not look" by default.
        self.proc_evidence = ("", "")
        self.proc_environ: str | None = None
        self.cli_models: dict[tuple[str, str], str] = {}
        self._patch(agent_sessions, "process_model_evidence",
                    lambda pid, **_kw: self.proc_evidence)
        self._patch(agent_sessions, "process_environ_value",
                    lambda pid, name, **_kw: self.proc_environ)
        self._patch(agent_freeze, "_resolve_cli_model",
                    lambda agent, cli_id, root:
                        self.cli_models.get((agent, cli_id), ""))

    def observe_codex(self, session_id, *, path="/t/rollout.jsonl",
                      cli_id="gpt-5.6-terra",
                      agent_string="codex/gpt5_6_terra") -> None:
        """The pane's process is codex and holds ``session_id`` open."""
        self.codex_session = (session_id, path, "")
        self.codex_model = (True, cli_id)
        if cli_id and agent_string:
            self.codex_agent_strings[cli_id] = agent_string

    def observe_miss(self, miss, *, is_codex=True) -> None:
        self.codex_session = ("", "", miss)
        self.codex_model = (is_codex, "gpt-5.6-terra" if is_codex else "")

    def seed_record(self, **fields) -> None:
        """Give the fixture's record stored values (id, agent string, …)."""
        self.store.sf, _ = agent_sessions.upsert(
            self.store.sf, root=str(self.root), window="agent-pick-1705",
            pane=AGENT_PANE, pane_pid=AGENT_PID, pane_alive=lambda pid: True,
            **fields,
        )

    def _install(self, tmux, store) -> None:
        # The seams live on the shared module, and every engine reaches them by
        # late binding — see `tests/test_agent_frozen_ops.py`.
        prev_tmux = agent_frozen_ops._TMUX
        prev_store = agent_frozen_ops.store
        agent_frozen_ops._TMUX = tmux
        agent_frozen_ops.store = store
        self.addCleanup(setattr, agent_frozen_ops, "_TMUX", prev_tmux)
        self.addCleanup(setattr, agent_frozen_ops, "store", prev_store)

    def rec(self):
        return self.store.sf.by_id(self.rid)

    def _reconcile_all(self) -> list[str]:
        """The REAL `reconcile()` over the fake server's one session."""
        root = self.root

        class _Session:
            session = "aitasks"
            project_root = root

        self._patch(agent_freeze, "discover_aitasks_sessions",
                    lambda **kw: [_Session()])
        return agent_freeze.reconcile()

    def _mirror(self, observed):
        """Make the fake SERVER agree with what reconcile is told it observed.

        An `_Observed` is a snapshot of the pane model; feeding reconcile one
        that says "stamped" while the model says otherwise would drive the
        stamp-conditional dispatch (t1783) into a mismatch the scenario never
        meant. Panes the model does not hold are left alone — an observation of
        a pane that is not there is a legitimate scenario, not a fixture bug.
        """
        pane = self.panes.get(observed.pane_id)
        if pane is not None:
            pane[agent_freeze.FROZEN_OPTION] = observed.frozen
            pane[agent_freeze.STANDIN_READY_OPTION] = observed.standin_ready
            pane["pane_pid"] = str(observed.pane_pid)
            pane["pane_dead"] = "1" if observed.pane_dead else "0"
        return observed


class HappyPathTests(_FreezeTestCase):
    def test_freeze_walks_the_six_stages_in_order(self):
        result = agent_freeze.freeze_pane(AGENT_PANE)
        self.assertTrue(result.ok, result.line)
        self.assertEqual(result.line, f"FROZEN:{self.rid}")
        self.assertEqual(
            [v for v in self.store.verbs() if v != "show"],
            ["freeze-begin", "freeze-commit"],
            "an already-recorded pane must NOT be upserted again",
        )
        self.assertEqual(self.rec().state, agent_sessions.STATE_FROZEN)

    def test_the_standin_pid_is_read_after_the_respawn(self):
        """`respawn-pane` keeps the pane id, so only the pid proves the swap."""
        agent_freeze.freeze_pane(AGENT_PANE)
        rec = self.rec()
        self.assertEqual(rec.standin_pid, STANDIN_PID)
        self.assertNotEqual(rec.standin_pid, AGENT_PID,
                            "recording the AGENT's pid would make reconcile "
                            "mistake a live agent for a mounted viewer")
        self.assertEqual(rec.pane_id, AGENT_PANE)

    def test_capture_files_are_written_0600_with_the_right_line_count(self):
        agent_freeze.freeze_pane(AGENT_PANE)
        rec = self.rec()
        for path in (rec.capture_ansi, rec.capture_txt):
            self.assertTrue(os.path.isfile(path), path)
            mode = os.stat(path).st_mode & 0o777
            self.assertEqual(mode, 0o600,
                             f"{path} holds a verbatim session transcript")
        self.assertEqual(rec.capture_lines, 2)
        self.assertEqual(Path(rec.capture_txt).read_text(),
                         self.tmux.capture_text)

    def test_the_pane_is_stamped_and_the_stale_ready_mark_cleared(self):
        # A ready mark left by an EARLIER cycle: pane options survive
        # `respawn-pane`, so this is a real shape, not a contrived one.
        self.panes[AGENT_PANE][agent_freeze.STANDIN_READY_OPTION] = "deadbeef"
        agent_freeze.freeze_pane(AGENT_PANE)
        self.assertEqual(self.panes[AGENT_PANE][agent_freeze.FROZEN_OPTION],
                         self.rid)
        self.assertEqual(
            self.panes[AGENT_PANE][agent_freeze.STANDIN_READY_OPTION], "",
            "a stale ready mark would make reconcile commit a freeze whose "
            "viewer never mounted",
        )

    def test_the_lease_owner_is_this_process_not_a_subshell(self):
        """A7: a defaulted/ephemeral owner pid degrades the lease to a timer.

        The coordinator is the process that must OUTLIVE the respawn, so the
        owner pid has to be this one. Recording an ephemeral helper's pid
        instead reads as dead immediately, and the lease's
        `grace AND owner dead` test collapses to a bare 60 s timer that lets a
        later reconcile seize a freeze still in flight.
        """
        agent_freeze.freeze_pane(AGENT_PANE)
        begin = next(c for c in self.store.calls if c[0] == "freeze-begin")
        self.assertEqual(begin[begin.index("--owner-pid") + 1],
                         str(os.getpid()))
        self.assertEqual(self.store.sf.by_id(self.rid).op_owner_pid, 0,
                         "a committed freeze clears the lease entirely")

    def test_an_already_frozen_pane_is_skipped_without_touching_it(self):
        self.panes[AGENT_PANE][agent_freeze.FROZEN_OPTION] = self.rid
        result = agent_freeze.freeze_pane(AGENT_PANE)
        self.assertFalse(result.ok)
        self.assertIn("FREEZE_SKIPPED", result.line)
        self.assertEqual(self.tmux.calls_of("respawn-pane"), [])


class RecordResolutionTests(_FreezeTestCase):
    def test_an_unstamped_pane_is_upserted_and_then_stamped(self):
        """The fallback path (A8): the hook never fired for this agent."""
        self.panes[AGENT_PANE][agent_freeze.RECORD_OPTION] = ""
        result = agent_freeze.freeze_pane(AGENT_PANE)
        self.assertTrue(result.ok, result.line)
        self.assertIn("upsert", self.store.verbs())
        stamped = self.panes[AGENT_PANE][agent_freeze.RECORD_OPTION]
        self.assertTrue(agent_sessions.valid_id(stamped))
        self.assertEqual(stamped, result.record_id,
                         "the stamp must name the record that was created")

    def test_an_unstamped_pane_keeps_the_stored_session_id(self):
        """t1807: the fallback upsert must not blank a recorded session id.

        A freeze that races the SessionStart hook finds a record for the pane
        but neither `@aitask_record` nor `@aitask_agent_session` on it, so the
        fallback upserts with `--session-id ""`. The store selects the existing
        record by pane identity; taking the blank as a value turned a resumable
        record into one the next restore rejects as `no_session`.
        """
        self.store.sf, _ = agent_sessions.upsert(
            self.store.sf, root=str(self.root), window="agent-pick-1705",
            pane=AGENT_PANE, pane_pid=AGENT_PID, session_id="sess-orig",
            pane_alive=lambda pid: True,
        )
        self.assertEqual(self.rec().codeagent_session_id, "sess-orig")
        self.panes[AGENT_PANE][agent_freeze.RECORD_OPTION] = ""
        self.panes[AGENT_PANE][agent_freeze.AGENT_SESSION_OPTION] = ""
        result = agent_freeze.freeze_pane(AGENT_PANE)
        self.assertTrue(result.ok, result.line)
        self.assertEqual(result.record_id, self.rid,
                         "the fallback must select the pane's record, not create one")
        self.assertEqual(self.panes[AGENT_PANE][agent_freeze.RECORD_OPTION],
                         self.rid)
        self.assertEqual(self.rec().codeagent_session_id, "sess-orig")

    def test_a_dangling_stamp_falls_back_to_upsert(self):
        """A stamped id the store does not know is a dangling join.

        Reusing it would `freeze-begin` a record that does not exist; creating
        one is the only recoverable move.
        """
        self.panes[AGENT_PANE][agent_freeze.RECORD_OPTION] = "deadbeef"
        result = agent_freeze.freeze_pane(AGENT_PANE)
        self.assertTrue(result.ok, result.line)
        self.assertIn("upsert", self.store.verbs())
        self.assertNotEqual(result.record_id, "deadbeef")

    def test_a_refused_upsert_fails_at_resolve_and_stamps_nothing(self):
        """REGRESSION (t1820): `UPSERT_REFUSED:<id>|…` exits 0 with a valid id.

        Parsing any `<WORD>:<id>` line as success read the refusal as the
        record id, stamped the pane with it, and failed later at
        `freeze-begin` with an error that hid the refusal.
        """
        self.store.sf, _ = agent_sessions.freeze_begin(
            self.store.sf, self.rid, capture_ansi="", capture_txt="",
            lines=0, owner_pid=os.getpid())
        self.panes[AGENT_PANE][agent_freeze.RECORD_OPTION] = ""
        result = agent_freeze.freeze_pane(AGENT_PANE)
        self.assertFalse(result.ok)
        self.assertEqual(result.stage, "resolve", result.line)
        self.assertTrue(result.line.startswith("FREEZE_FAILED:resolve"))
        self.assertIn("UPSERT_REFUSED", result.line)
        self.assertNotIn("freeze-begin", self.store.verbs())
        self.assertEqual(self.panes[AGENT_PANE][agent_freeze.RECORD_OPTION], "",
                         "a refusal must not stamp the pane")

    def test_the_upsert_root_walks_up_to_the_project(self):
        self.panes[AGENT_PANE][agent_freeze.RECORD_OPTION] = ""
        deep = self.root / "a" / "b"
        deep.mkdir(parents=True)
        self.panes[AGENT_PANE]["pane_current_path"] = str(deep)
        agent_freeze.freeze_pane(AGENT_PANE)
        upsert = next(c for c in self.store.calls if c[0] == "upsert")
        self.assertEqual(upsert[upsert.index("--root") + 1],
                         os.path.realpath(str(self.root)))

    def test_a_missing_pane_fails_at_resolve_and_writes_nothing(self):
        result = agent_freeze.freeze_pane("%404")
        self.assertFalse(result.ok)
        self.assertTrue(result.line.startswith("FREEZE_FAILED:resolve"))
        self.assertEqual(self.store.calls, [])


class CodexSessionCaptureTests(_FreezeTestCase):
    """t1804: a codex agent's session is captured AT FREEZE, from the rollout
    its own process holds open.

    Codex 0.153.4 fired no SessionStart hook in the interactive TUI, and 0.163.0
    fires it only at the first turn. So for an older codex, a freeze before the
    first turn, or an unreported `/new`, this is the last moment the correlation
    exists — stage 5 respawns the pane and the process is gone. Two
    rules run through every case below:

    * an id is recorded only WITH a codex agent string. `build_resume_argv`
      resolves the binary from that field, and a blank one falls back to the
      project's `raw` default (claude today), which would turn a clean
      `no_session` refusal into `claude --resume <codex-uuid>`;
    * an observation that RAN and disproved the stored id clears it, while one
      that could not look leaves it alone.
    """

    def upserts(self):
        return [call for call in self.store.calls if call[0] == "upsert"]

    def _freeze_capturing_stderr(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            result = agent_freeze.freeze_pane(AGENT_PANE)
        return result, err.getvalue()

    # --- recording ---------------------------------------------------------

    def test_an_unstamped_codex_pane_records_its_session(self):
        self.panes[AGENT_PANE][agent_freeze.RECORD_OPTION] = ""
        self.observe_codex("sess-codex")
        result = agent_freeze.freeze_pane(AGENT_PANE)
        self.assertTrue(result.ok, result.line)
        rec = self.store.sf.by_id(result.record_id)
        self.assertEqual(rec.codeagent_session_id, "sess-codex")
        self.assertEqual(rec.transcript_path, "/t/rollout.jsonl")
        self.assertEqual(rec.agent_string, "codex/gpt5_6_terra")
        self.assertEqual(rec.agent_kind, "codex")

    def test_a_stamped_record_gains_the_session_the_hook_never_recorded(self):
        self.observe_codex("sess-codex")
        result = agent_freeze.freeze_pane(AGENT_PANE)
        self.assertTrue(result.ok, result.line)
        rec = self.rec()
        self.assertEqual(rec.codeagent_session_id, "sess-codex")
        self.assertEqual(rec.agent_string, "codex/gpt5_6_terra")
        self.assertTrue(any("--id" in call for call in self.upserts()),
                        "the known record must be updated by id, not re-created")

    def test_the_live_observation_replaces_a_differing_stored_id(self):
        """A `/new` in the TUI leaves the record naming a conversation the agent
        is no longer in; the fd says which one it IS in."""
        self.seed_record(session_id="sess-old",
                         agent_string="codex/gpt5_6_terra")
        self.observe_codex("sess-new")
        agent_freeze.freeze_pane(AGENT_PANE)
        self.assertEqual(self.rec().codeagent_session_id, "sess-new")

    def test_a_stored_agent_string_may_name_a_model_argv_does_not(self):
        """The stored label supplies the MODEL when the cmdline carries no
        `-m` — never the identity, which the live process already proved."""
        self.seed_record(agent_string="codex/gpt5_6_terra")
        self.observe_codex("sess-codex", cli_id="", agent_string="")
        agent_freeze.freeze_pane(AGENT_PANE)
        self.assertEqual(self.rec().codeagent_session_id, "sess-codex")

    def test_an_explicitly_named_but_unmapped_model_records_nothing(self):
        """REGRESSION: a stored label must not stand in for a model the agent is
        NOT running.

        The live argv names a model absent from `models_codex.json` (a new
        release, say). Inheriting the record's older label would file THIS
        session under the previous model, and the restore would launch the
        conversation with it. Declining to capture keeps the recoverable
        re-pick path instead.
        """
        self.seed_record(agent_string="codex/gpt5_6_terra")
        self.observe_codex("sess-codex", cli_id="gpt-9-unreleased",
                           agent_string="")
        result = agent_freeze.freeze_pane(AGENT_PANE)
        self.assertTrue(result.ok, result.line)
        rec = self.rec()
        self.assertEqual(rec.codeagent_session_id, "")
        self.assertEqual(rec.agent_string, "codex/gpt5_6_terra",
                         "the stored label is left exactly as it was")

    def test_an_unnameable_new_session_still_invalidates_the_stored_one(self):
        """REGRESSION: being unable to RECORD the live session does not make the
        stored one true again.

        The process is verified codex and demonstrably in `sess-new`, but its
        `-m` is unmapped so no safe agent string exists. Leaving `sess-old`
        behind would let a restore reopen a conversation this agent has left —
        the exact failure the capture exists to prevent.
        """
        self.seed_record(session_id="sess-old", transcript="/t/old.jsonl",
                         agent_string="codex/gpt5_6_terra")
        self.observe_codex("sess-new", cli_id="gpt-9-unreleased",
                           agent_string="")
        result, _ = self._freeze_capturing_stderr()
        self.assertTrue(result.ok, result.line)
        rec = self.rec()
        self.assertEqual(rec.codeagent_session_id, "",
                         "a disproved id must not survive just because its "
                         "replacement could not be named")
        self.assertEqual(rec.agent_string, "codex/gpt5_6_terra",
                         "re-pick still needs to know which agent it was")

    def test_an_unnameable_model_clears_even_when_the_session_matches(self):
        """REGRESSION: a matching id proves nothing about the MODEL.

        A resume keeps the session id while `-m` can change, so a record saying
        `sess-x @ terra` against a live argv naming an unmapped model is
        positively contradicted: restoring would relaunch that conversation
        under terra. The id alone is not what the record promises.
        """
        self.seed_record(session_id="sess-x", transcript="/t/rollout.jsonl",
                         agent_string="codex/gpt5_6_terra")
        self.observe_codex("sess-x", cli_id="gpt-9-unreleased", agent_string="")
        result, _ = self._freeze_capturing_stderr()
        self.assertTrue(result.ok, result.line)
        self.assertEqual(self.rec().codeagent_session_id, "",
                         "a label the live argv contradicts must not survive")

    def test_an_argv_naming_no_model_leaves_an_agreeing_record_alone(self):
        """The true mirror: with no model in argv nothing is contradicted, so
        the record's own label still stands and nothing is written."""
        self.seed_record(session_id="sess-x", transcript="/t/rollout.jsonl",
                         agent_string="codex/gpt5_6_terra")
        self.observe_codex("sess-x", cli_id="", agent_string="")
        agent_freeze.freeze_pane(AGENT_PANE)
        self.assertEqual(self.rec().codeagent_session_id, "sess-x")
        self.assertEqual(self.upserts(), [])

    def test_the_same_session_under_a_new_model_refreshes_the_label(self):
        """REGRESSION: a resume with a different `-m` KEEPS the session id, so
        comparing ids alone would leave the record naming the old model — and a
        later restore would launch that conversation with it."""
        self.seed_record(session_id="sess-x", transcript="/t/rollout.jsonl",
                         agent_string="codex/gpt5_6_terra")
        self.observe_codex("sess-x", cli_id="gpt-5.6-luna",
                           agent_string="codex/gpt5_6_luna")
        agent_freeze.freeze_pane(AGENT_PANE)
        rec = self.rec()
        self.assertEqual(rec.agent_string, "codex/gpt5_6_luna")
        self.assertEqual(rec.codeagent_session_id, "sess-x")

    def test_a_moved_rollout_path_refreshes_the_record(self):
        """The transcript is part of what the record promises, too."""
        self.seed_record(session_id="sess-x", transcript="/t/old-path.jsonl",
                         agent_string="codex/gpt5_6_terra")
        self.observe_codex("sess-x", path="/t/rollout.jsonl")
        agent_freeze.freeze_pane(AGENT_PANE)
        self.assertEqual(self.rec().transcript_path, "/t/rollout.jsonl")

    def test_an_observation_that_changes_nothing_writes_nothing(self):
        self.seed_record(session_id="sess-x", transcript="/t/rollout.jsonl",
                         agent_string="codex/gpt5_6_terra")
        self.observe_codex("sess-x")
        agent_freeze.freeze_pane(AGENT_PANE)
        self.assertEqual(self.upserts(), [],
                         "a record already true to its process needs no write")

    def test_nothing_is_recorded_when_the_agent_cannot_be_named(self):
        self.observe_codex("sess-codex", cli_id="", agent_string="")
        result = agent_freeze.freeze_pane(AGENT_PANE)
        self.assertTrue(result.ok, result.line)
        self.assertEqual(self.rec().codeagent_session_id, "",
                         "an id without an agent string resumes the WRONG agent")

    def test_a_record_owned_by_another_agent_is_not_touched_or_even_observed(self):
        self.seed_record(session_id="claude-sid",
                         agent_string="claudecode/opus5")
        self.codex_probe_pids.clear()
        agent_freeze.freeze_pane(AGENT_PANE)
        self.assertEqual(self.rec().codeagent_session_id, "claude-sid")
        self.assertEqual(self.codex_probe_pids, [],
                         "a hook-owned record for another agent is not ours to inspect")

    # --- clearing ----------------------------------------------------------

    def _stale_record_then(self, miss, *, is_codex=True):
        self.seed_record(session_id="sess-stale", transcript="/t/old.jsonl",
                         agent_string="codex/gpt5_6_terra")
        self.observe_miss(miss, is_codex=is_codex)
        result, err = self._freeze_capturing_stderr()
        self.assertTrue(result.ok, result.line)
        return self.rec(), err

    def test_a_codex_process_holding_no_rollout_clears_the_stale_id(self):
        """A RESUMED codex opens its rollout at launch (measured), so "codex,
        but no rollout" cannot be an agent still in the recorded conversation.
        """
        rec, _ = self._stale_record_then(agent_sessions.MISS_NO_MATCH)
        self.assertEqual(rec.codeagent_session_id, "")
        self.assertEqual(rec.transcript_path, "")
        self.assertEqual(rec.agent_string, "codex/gpt5_6_terra",
                         "re-pick must still launch the agent it was")

    def test_an_ambiguous_observation_clears_and_warns(self):
        rec, err = self._stale_record_then(agent_sessions.MISS_AMBIGUOUS)
        self.assertEqual(rec.codeagent_session_id, "")
        self.assertIn("session capture", err)

    def test_a_pane_now_running_something_else_clears(self):
        rec, _ = self._stale_record_then(agent_sessions.MISS_NOT_CODEX,
                                         is_codex=False)
        self.assertEqual(rec.codeagent_session_id, "")

    def test_an_uninspectable_process_keeps_the_stored_id(self):
        """`MISS_NO_PROCESS` is absence of evidence — no `/proc` at all, which
        is EVERY macOS freeze. Clearing there would discard a valid
        hook-captured `codex exec` id on every freeze."""
        rec, _ = self._stale_record_then(agent_sessions.MISS_NO_PROCESS)
        self.assertEqual(rec.codeagent_session_id, "sess-stale")
        self.assertEqual(rec.transcript_path, "/t/old.jsonl")

    def test_a_daemon_routed_miss_still_clears_a_stored_id(self):
        """t2046: `MISS_NO_MATCH` stays disproving for a daemon-routed codex.

        Such a TUI holds no rollout (the app-server daemon does), but since
        t2047 the hook records nothing for it, so a stored id on its pane is
        stale or was written by the pre-t2047 hook, which reported the
        DAEMON'S STARTING pane for every routed session. A matching pane stamp
        is therefore no vouch, and the daemon's fds cannot attribute a
        conversation to one pane: the id is cleared and the agent re-picked.
        """
        self.panes[AGENT_PANE][agent_freeze.AGENT_SESSION_OPTION] = "sess-stale"
        rec, _ = self._stale_record_then(agent_sessions.MISS_NO_MATCH)
        self.assertEqual(rec.codeagent_session_id, "")
        self.assertEqual(rec.transcript_path, "")
        self.assertEqual(rec.agent_string, "codex/gpt5_6_terra")

    def _unstamped_pane_with_option(self, option):
        self.panes[AGENT_PANE][agent_freeze.RECORD_OPTION] = ""
        self.panes[AGENT_PANE][agent_freeze.AGENT_SESSION_OPTION] = option

    def _session_id_values(self):
        return [call[call.index("--session-id") + 1]
                for call in self.upserts() if "--session-id" in call]

    def test_an_unstamped_pane_clears_a_legacy_id_on_a_codex_miss(self):
        """REGRESSION (t2046 plan review): the unstamped fallback selects the
        existing record by pane identity but never ran the capture rules, and
        re-sent the pane's stamp — so a legacy id the live fds disprove
        survived a freeze."""
        self.seed_record(session_id="sess-stale", transcript="/t/old.jsonl",
                         agent_string="codex/gpt5_6_terra")
        self._unstamped_pane_with_option("sess-stale")
        self.observe_miss(agent_sessions.MISS_NO_MATCH)
        result, _ = self._freeze_capturing_stderr()
        self.assertTrue(result.ok, result.line)
        self.assertEqual(result.record_id, self.rid,
                         "the fallback must select the existing record")
        rec = self.rec()
        self.assertEqual(rec.codeagent_session_id, "")
        self.assertEqual(rec.transcript_path, "")
        self.assertEqual(rec.agent_string, "codex/gpt5_6_terra")
        self.assertTrue(any("--clear-session-id" in call
                            for call in self.upserts()))
        self.assertNotIn("sess-stale", self._session_id_values())

    def test_an_unstamped_pane_keeps_its_first_disproof_through_the_clear(self):
        """REGRESSION (t2046 review): the clear must act on the observation the
        fallback already made. A second probe can come back inconclusive — the
        process exits or turns unreadable in between — and `MISS_NO_PROCESS`
        must not undo a disproof already obtained."""
        self.seed_record(session_id="sess-stale", transcript="/t/old.jsonl",
                         agent_string="codex/gpt5_6_terra")
        self._unstamped_pane_with_option("sess-stale")
        self.codex_model = (True, "gpt-5.6-terra")
        answers = [("", "", "", agent_sessions.MISS_NO_MATCH)]

        def _sequential(pid, **_kw):
            self.codex_probe_pids.append(pid)
            return (answers.pop(0) if answers
                    else ("", "", "", agent_sessions.MISS_NO_PROCESS))

        self._patch(agent_sessions, "codex_observe_pid", _sequential)
        result, _ = self._freeze_capturing_stderr()
        self.assertTrue(result.ok, result.line)
        rec = self.rec()
        self.assertEqual(rec.codeagent_session_id, "")
        self.assertEqual(rec.transcript_path, "")
        self.assertTrue(any("--clear-session-id" in call
                            for call in self.upserts()))

    def test_an_unstamped_pane_does_not_resurrect_a_pane_option_id_on_a_codex_miss(self):
        """The pane stamp is the hook's word, and a verified codex process whose
        fds hold no rollout disproves it — it must not travel into the record."""
        self._unstamped_pane_with_option("sess-legacy")
        self.observe_miss(agent_sessions.MISS_NO_MATCH)
        result, _ = self._freeze_capturing_stderr()
        self.assertTrue(result.ok, result.line)
        self.assertEqual(self._session_id_values(), [])
        self.assertEqual(
            self.store.sf.by_id(result.record_id).codeagent_session_id, "")

    def test_an_unstamped_non_codex_pane_still_records_its_hook_id(self):
        """The legitimate fallback is preserved: a pane running another agent
        (claude, say) has nothing a codex observation can disprove, and its
        hook-stamped id is exactly what this path exists to carry."""
        self._unstamped_pane_with_option("sess-abc")
        self.observe_miss(agent_sessions.MISS_NOT_CODEX, is_codex=False)
        result, _ = self._freeze_capturing_stderr()
        self.assertTrue(result.ok, result.line)
        self.assertEqual(self._session_id_values()[:1], ["sess-abc"])
        self.assertEqual(
            self.store.sf.by_id(result.record_id).codeagent_session_id,
            "sess-abc")

    def test_a_record_with_no_session_id_is_left_alone_on_a_miss(self):
        self.observe_miss(agent_sessions.MISS_NO_MATCH)
        result, _ = self._freeze_capturing_stderr()
        self.assertTrue(result.ok, result.line)
        self.assertEqual(self.rec().codeagent_session_id, "")
        self.assertEqual(
            [call for call in self.upserts() if "--clear-session-id" in call], [],
            "nothing to forget means no write at all")

    # --- the capture never costs a freeze ----------------------------------

    def test_a_refused_capture_warns_and_the_freeze_still_succeeds(self):
        self.seed_record(agent_string="codex/gpt5_6_terra")
        self.observe_codex("sess-codex")
        self.store.fail_verbs["upsert"] = 1
        result, err = self._freeze_capturing_stderr()
        self.assertTrue(result.ok, result.line)
        self.assertEqual(result.line, f"FROZEN:{self.rid}")
        self.assertIn("session capture", err)

    # --- the t1807 guarantee, preserved ------------------------------------

    def test_the_fallback_upsert_sends_no_blank_session_id(self):
        """A blank must not travel at all: the store reads one as "not
        supplied" (t1807), so sending it is at best a lie about intent."""
        self.panes[AGENT_PANE][agent_freeze.RECORD_OPTION] = ""
        self.panes[AGENT_PANE][agent_freeze.AGENT_SESSION_OPTION] = ""
        agent_freeze.freeze_pane(AGENT_PANE)
        self.assertNotIn("--session-id", self.upserts()[0])

    def test_the_pane_option_still_feeds_the_fallback_upsert(self):
        """With no observation, the hook's stamp remains the source."""
        self.panes[AGENT_PANE][agent_freeze.RECORD_OPTION] = ""
        agent_freeze.freeze_pane(AGENT_PANE)
        call = self.upserts()[0]
        self.assertEqual(call[call.index("--session-id") + 1], "sess-abc")


class UnlabelledHookRecordTests(_FreezeTestCase):
    """t2077: a hook record holding an id under NO agent kind.

    A codex typed at a shell prompt carries no `AITASK_AGENT_STRING`, so its
    SessionStart hook records the id with a blank agent string -- and a blank
    one restores under the project's `raw` default, i.e. `claude --resume
    <codex-uuid>`. Only a POSITIVE codex observation may settle such a record;
    a miss says nothing about whose id it is.
    """

    HOOK_ID = "01a00000-0000-7000-8000-0000000000a1"

    def upserts(self):
        return [call for call in self.store.calls if call[0] == "upsert"]

    def test_a_live_codex_with_a_mapped_model_labels_the_hook_id(self):
        """Red before t2077: the capture returned early on any non-codex-kind
        id, so the record kept a blank label."""
        self.seed_record(session_id=self.HOOK_ID)
        self.observe_codex(self.HOOK_ID)
        result = agent_freeze.freeze_pane(AGENT_PANE)
        self.assertTrue(result.ok, result.line)
        self.assertEqual(self.rec().codeagent_session_id, self.HOOK_ID)
        self.assertEqual(self.rec().agent_string, "codex/gpt5_6_terra")
        self.assertEqual(self.rec().agent_kind, "codex")

    def test_a_live_codex_naming_no_model_clears_the_hook_id(self):
        """Red before t2077: the id survived with a blank label and would have
        restored as `claude --resume <codex-uuid>`."""
        self.seed_record(session_id=self.HOOK_ID)
        self.observe_codex(self.HOOK_ID, cli_id="", agent_string="")
        result = agent_freeze.freeze_pane(AGENT_PANE)
        self.assertTrue(result.ok, result.line)
        self.assertEqual(self.rec().codeagent_session_id, "")
        self.assertTrue(any("--clear-session-id" in call
                            for call in self.upserts()))

    def test_a_live_codex_in_another_conversation_clears_the_hook_id(self):
        self.seed_record(session_id=self.HOOK_ID)
        self.observe_codex("01a00000-0000-7000-8000-0000000000b2",
                           cli_id="", agent_string="")
        agent_freeze.freeze_pane(AGENT_PANE)
        self.assertEqual(self.rec().codeagent_session_id, "")

    def _claude_record_replaced_without_evidence(self):
        """A claude record whose session was then replaced by one nothing
        identified (t2109): the explicit string stays, the kind is cleared."""
        self.seed_record(agent_string="claudecode/opus5", session_id="sess-claude")
        self.seed_record(session_id=self.HOOK_ID)
        self.assertEqual((self.rec().agent_string, self.rec().agent_kind,
                          self.rec().codeagent_session_id),
                         ("claudecode/opus5", "", self.HOOK_ID))

    def test_an_unidentified_replacement_on_a_claude_record_is_captured(self):
        """t2109: with its kind cleared, the record is no longer skipped as a
        claude record, so a live codex proving the id labels it."""
        self._claude_record_replaced_without_evidence()
        self.observe_codex(self.HOOK_ID)
        result = agent_freeze.freeze_pane(AGENT_PANE)
        self.assertTrue(result.ok, result.line)
        self.assertEqual(self.rec().codeagent_session_id, self.HOOK_ID)
        self.assertEqual(self.rec().agent_string, "codex/gpt5_6_terra")
        self.assertEqual(self.rec().agent_kind, "codex")

    def test_an_unidentified_replacement_naming_no_model_is_cleared(self):
        self._claude_record_replaced_without_evidence()
        self.observe_codex(self.HOOK_ID, cli_id="", agent_string="")
        result = agent_freeze.freeze_pane(AGENT_PANE)
        self.assertTrue(result.ok, result.line)
        self.assertEqual(self.rec().codeagent_session_id, "")
        self.assertEqual(self.rec().agent_string, "claudecode/opus5",
                         "the explicit identity is preserved")

    def test_a_non_codex_pane_leaves_the_hook_id_alone(self):
        """The claude-pane guard, preserved: `not_codex` disproves only a
        CODEX-kind id."""
        self.seed_record(session_id="sess-claude")
        self.observe_miss(agent_sessions.MISS_NOT_CODEX, is_codex=False)
        result = agent_freeze.freeze_pane(AGENT_PANE)
        self.assertTrue(result.ok, result.line)
        self.assertEqual(self.rec().codeagent_session_id, "sess-claude")
        self.assertEqual(
            [c for c in self.upserts() if "--clear-session-id" in c], [])

    def _unstamped(self, **fields):
        self.seed_record(session_id=self.HOOK_ID, **fields)
        self.panes[AGENT_PANE][agent_freeze.RECORD_OPTION] = ""
        self.panes[AGENT_PANE][agent_freeze.AGENT_SESSION_OPTION] = self.HOOK_ID

    def test_unstamped_an_unlabelled_live_session_does_not_travel(self):
        self._unstamped()
        self.observe_codex(self.HOOK_ID, cli_id="", agent_string="")
        result = agent_freeze.freeze_pane(AGENT_PANE)
        self.assertTrue(result.ok, result.line)
        self.assertEqual(result.record_id, self.rid)
        sent = [c[c.index("--session-id") + 1]
                for c in self.upserts() if "--session-id" in c]
        self.assertNotIn(self.HOOK_ID, sent,
                         "the pane stamp must not travel without a label")
        self.assertEqual(self.rec().codeagent_session_id, "",
                         "the selected record's id is cleared by the same rule")

    def test_unstamped_the_selected_records_codex_label_names_the_model(self):
        """The fallback observes with no record in hand; the record the upsert
        SELECTS may carry the codex label that names the model."""
        self._unstamped(agent_string="codex/gpt5_6_terra")
        self.observe_codex(self.HOOK_ID, cli_id="", agent_string="")
        result = agent_freeze.freeze_pane(AGENT_PANE)
        self.assertTrue(result.ok, result.line)
        self.assertEqual(self.rec().codeagent_session_id, self.HOOK_ID)
        self.assertEqual(self.rec().agent_string, "codex/gpt5_6_terra")
        self.assertEqual(
            [c for c in self.upserts() if "--clear-session-id" in c], [])


class ShellPaneFreezeTests(_FreezeTestCase):
    """t2077 end to end: the REAL `codex_observe_pid` over a fake `/proc`, in
    which the pane pid is a `-bash` and codex (if any) is its child.

    The other freeze tests stub the observer; these prove the freeze decides
    correctly from what the descent actually returns.
    """

    SHELL = AGENT_PID
    CODEX = AGENT_PID + 1
    OTHER = AGENT_PID + 2
    TTY = 34860
    SID = "01a00000-0000-7000-8000-0000000000c1"
    OTHER_SID = "01a00000-0000-7000-8000-0000000000d2"

    def setUp(self):
        super().setUp()
        self.proc = self.tmp / "proc"
        self._patch(agent_sessions, "codex_observe_pid",
                    lambda pid, **_kw: _REAL_CODEX_OBSERVE(
                        pid, proc_root=str(self.proc)))
        self.codex_agent_strings["gpt-5.6-terra"] = "codex/gpt5_6_terra"

    def upserts(self):
        return [call for call in self.store.calls if call[0] == "upsert"]

    def clears(self):
        return [c for c in self.upserts() if "--clear-session-id" in c]

    def rollout(self, sid):
        d = self.tmp / "sessions"
        d.mkdir(exist_ok=True)
        path = d / f"rollout-2026-10-21T12-52-13-{sid}.jsonl"
        path.write_text(json.dumps({"type": "session_meta", "payload": {
            "session_id": sid, "cwd": str(self.root)}}) + "\n")
        return path

    def proc_entry(self, pid, *, argv, job, fds=(), children=None):
        d = self.proc / str(pid)
        (d / "fd").mkdir(parents=True, exist_ok=True)
        if argv is not None:
            (d / "cmdline").write_bytes(b"\0".join(a.encode() for a in argv) + b"\0")
        for index, target in enumerate(fds):
            (d / "fd" / str(index)).symlink_to(str(target))
        if children is not None:
            (d / "task" / str(pid)).mkdir(parents=True, exist_ok=True)
            (d / "task" / str(pid) / "children").write_text(
                "".join(f"{c} " for c in children))
        pgrp, tty, tpgid = job
        (d / "stat").write_text(
            f"{pid} (x) S 1 {pgrp} 1 {tty} {tpgid} 0 0 0\n")

    def shell(self, children, *, tpgid):
        self.proc_entry(self.SHELL, argv=("-bash",), children=children,
                        job=(self.SHELL, self.TTY, tpgid))

    def codex(self, sid, *, tpgid):
        self.proc_entry(self.CODEX, argv=("/usr/bin/codex", "-m", "gpt-5.6-terra"),
                        fds=[self.rollout(sid)],
                        job=(self.CODEX, self.TTY, tpgid))

    def seed_codex_record(self):
        self.seed_record(session_id=self.SID, transcript="/t/old.jsonl",
                         agent_string="codex/gpt5_6_terra")

    # --- the common case, fixed ------------------------------------------------

    def test_a_hand_started_codex_labels_its_hook_record(self):
        """THE END-TO-END RED PROOF: before t2077 the shell answered
        `not_codex`, the record kept a blank label, and a restore would have
        run `claude --resume <codex-uuid>`."""
        self.seed_record(session_id=self.SID)
        self.codex(self.SID, tpgid=self.CODEX)
        self.shell([self.CODEX], tpgid=self.CODEX)
        result = agent_freeze.freeze_pane(AGENT_PANE)
        self.assertTrue(result.ok, result.line)
        self.assertEqual(self.rec().codeagent_session_id, self.SID)
        self.assertEqual(self.rec().agent_string, "codex/gpt5_6_terra")

    def test_a_suspended_codex_never_overwrites_a_foreground_claudes_record(self):
        """THE OVERWRITE GUARD. A Ctrl-Z'd codex still holds its rollout under
        a mapped model; claude runs in the foreground with its own hook id."""
        self.seed_record(session_id="sess-claude")
        self.codex(self.OTHER_SID, tpgid=self.OTHER)
        self.proc_entry(self.OTHER, argv=("claude",),
                        job=(self.OTHER, self.TTY, self.OTHER))
        self.shell([self.CODEX, self.OTHER], tpgid=self.OTHER)
        result = agent_freeze.freeze_pane(AGENT_PANE)
        self.assertTrue(result.ok, result.line)
        self.assertEqual(self.rec().codeagent_session_id, "sess-claude")
        self.assertEqual(self.rec().agent_string, "")
        for call in self.upserts():
            self.assertNotIn(self.OTHER_SID, call)
            self.assertNotIn("codex/gpt5_6_terra", call)
            self.assertNotIn("--clear-session-id", call)

    # --- "could not look" keeps the id; a completed look may clear it ----------

    def test_an_unreadable_child_keeps_a_codex_id(self):
        self.seed_codex_record()
        self.proc_entry(self.CODEX, argv=None,
                        job=(self.CODEX, self.TTY, self.CODEX))
        self.shell([self.CODEX], tpgid=self.CODEX)
        result = agent_freeze.freeze_pane(AGENT_PANE)
        self.assertTrue(result.ok, result.line)
        self.assertEqual(self.rec().codeagent_session_id, self.SID)
        self.assertEqual(self.clears(), [])

    def test_control_a_readable_non_codex_child_clears_it(self):
        """Proves the kept id above comes from the unknown answer."""
        self.seed_codex_record()
        self.proc_entry(self.CODEX, argv=("sleep", "300"),
                        job=(self.CODEX, self.TTY, self.CODEX))
        self.shell([self.CODEX], tpgid=self.CODEX)
        agent_freeze.freeze_pane(AGENT_PANE)
        self.assertEqual(self.rec().codeagent_session_id, "")
        self.assertNotEqual(self.clears(), [])

    def test_a_codex_brought_to_the_foreground_mid_look_keeps_the_id(self):
        """The shell is read with its own group in the foreground; `fg` moves
        the codex there before the child is read. A disproof from that stale
        snapshot would clear a valid id."""
        self.seed_codex_record()
        self.codex(self.SID, tpgid=self.SHELL)
        self.shell([self.CODEX], tpgid=self.SHELL)
        real = agent_sessions._proc_job
        fired = []

        def proc_job(pid, proc_root):
            result = real(pid, proc_root)
            if not fired and int(pid) == self.SHELL:
                fired.append(True)
                for p in (self.SHELL, self.CODEX):
                    stat = self.proc / str(p) / "stat"
                    stat.write_text(stat.read_text().replace(
                        f" {self.TTY} {self.SHELL} ", f" {self.TTY} {self.CODEX} "))
            return result

        self._patch(agent_sessions, "_proc_job", proc_job)
        result = agent_freeze.freeze_pane(AGENT_PANE)
        self.assertTrue(result.ok, result.line)
        self.assertTrue(fired)
        self.assertEqual(self.rec().codeagent_session_id, self.SID)
        self.assertEqual(self.clears(), [])

    def test_control_a_stable_shell_prompt_clears_a_suspended_codexs_id(self):
        """The same fixture with nothing moving: a consistent snapshot of a
        shell prompt over a suspended codex is a disproof, as before."""
        self.seed_codex_record()
        self.codex(self.SID, tpgid=self.SHELL)
        self.shell([self.CODEX], tpgid=self.SHELL)
        agent_freeze.freeze_pane(AGENT_PANE)
        self.assertEqual(self.rec().codeagent_session_id, "")

    def _foreground_launcher(self):
        self.proc_entry(self.CODEX, argv=("env", "X=1", "codex", "resume", self.SID),
                        job=(self.CODEX, self.TTY, self.CODEX))
        self.shell([self.CODEX], tpgid=self.CODEX)

    def _exec_launcher_into_codex(self):
        argv = ("/usr/bin/codex", "resume", self.SID)
        d = self.proc / str(self.CODEX)
        (d / "cmdline").write_bytes(b"\0".join(a.encode() for a in argv) + b"\0")
        (d / "fd" / "0").symlink_to(str(self.rollout(self.SID)))

    def test_a_launcher_execing_into_codex_mid_look_keeps_the_id(self):
        """The launcher's argv is read, then it execs into codex and opens the
        stored session's rollout -- same pid, group and list place. A disproof
        from the stale argv would clear the id of the codex now running."""
        self.seed_codex_record()
        self._foreground_launcher()
        real = agent_sessions._codex_cmdline_argv
        fired = []

        def argv_of(pid, proc_root):
            result = real(pid, proc_root)
            if not fired and int(pid) == self.CODEX:
                fired.append(True)
                self._exec_launcher_into_codex()
            return result

        self._patch(agent_sessions, "_codex_cmdline_argv", argv_of)
        result = agent_freeze.freeze_pane(AGENT_PANE)
        self.assertTrue(result.ok, result.line)
        self.assertTrue(fired)
        self.assertEqual(self.rec().codeagent_session_id, self.SID)
        self.assertEqual(self.clears(), [])

    def test_control_a_stable_launcher_clears_the_codex_id(self):
        """Nothing execs: a consistent look at a non-codex foreground job is a
        disproof, as before."""
        self.seed_codex_record()
        self._foreground_launcher()
        agent_freeze.freeze_pane(AGENT_PANE)
        self.assertEqual(self.rec().codeagent_session_id, "")
        self.assertNotEqual(self.clears(), [])

    def test_control_an_already_execd_launcher_keeps_and_refreshes_the_id(self):
        self.seed_codex_record()
        self._foreground_launcher()
        self._exec_launcher_into_codex()
        agent_freeze.freeze_pane(AGENT_PANE)
        self.assertEqual(self.rec().codeagent_session_id, self.SID)
        self.assertEqual(self.rec().transcript_path, str(self.rollout(self.SID)))
        self.assertEqual(self.clears(), [])

    def test_an_unlisted_foreground_codex_keeps_the_id(self):
        self.seed_codex_record()
        self.codex(self.SID, tpgid=self.CODEX)
        self.shell([], tpgid=self.CODEX)
        result = agent_freeze.freeze_pane(AGENT_PANE)
        self.assertTrue(result.ok, result.line)
        self.assertEqual(self.rec().codeagent_session_id, self.SID)
        self.assertEqual(self.clears(), [])

    def test_a_codex_listed_twice_keeps_and_refreshes_the_id(self):
        self.seed_codex_record()
        self.codex(self.SID, tpgid=self.CODEX)
        self.shell([self.CODEX, self.CODEX], tpgid=self.CODEX)
        agent_freeze.freeze_pane(AGENT_PANE)
        self.assertEqual(self.rec().codeagent_session_id, self.SID)
        self.assertEqual(self.rec().transcript_path,
                         str(self.rollout(self.SID)))
        self.assertEqual(self.clears(), [])

    def _gone_during_readlink(self):
        import shutil
        real = agent_sessions.os.readlink
        fired = []

        def readlink(path, *args, **kwargs):
            if not fired and str(path).startswith(str(self.proc / str(self.CODEX))):
                fired.append(True)
                shutil.rmtree(self.proc / str(self.CODEX))
            return real(path, *args, **kwargs)

        self._patch(agent_sessions.os, "readlink", readlink)
        return fired

    def test_a_codex_gone_during_the_evidence_read_keeps_the_id(self):
        self.seed_codex_record()
        self.codex(self.SID, tpgid=self.CODEX)
        self.shell([self.CODEX], tpgid=self.CODEX)
        fired = self._gone_during_readlink()
        result = agent_freeze.freeze_pane(AGENT_PANE)
        self.assertTrue(result.ok, result.line)
        self.assertTrue(fired, "the mutation must actually have happened")
        self.assertEqual(self.rec().codeagent_session_id, self.SID)
        self.assertEqual(self.rec().transcript_path, "/t/old.jsonl")
        self.assertEqual(self.clears(), [])

    def test_control_the_same_freeze_without_the_exit_records_the_session(self):
        self.seed_codex_record()
        self.codex(self.SID, tpgid=self.CODEX)
        self.shell([self.CODEX], tpgid=self.CODEX)
        agent_freeze.freeze_pane(AGENT_PANE)
        self.assertEqual(self.rec().codeagent_session_id, self.SID)
        self.assertEqual(self.rec().transcript_path,
                         str(self.rollout(self.SID)))


class TaskRefBackfillTests(_FreezeTestCase):
    """t1848: a freeze fills a blank task id from the window name.

    The fixture's record lives in `agent-pick-1705`; ``setUp`` blanks its
    operation and task id — exactly what the fallback upsert produces for an
    agent the SessionStart hook never recorded.
    """

    def setUp(self) -> None:
        super().setUp()
        rec = self.rec()
        rec.operation = rec.task_id = ""

    def _unstamped(self) -> None:
        self.panes[AGENT_PANE][agent_freeze.RECORD_OPTION] = ""
        self.panes[AGENT_PANE][agent_freeze.AGENT_SESSION_OPTION] = ""

    def _repick_probe(self, record_id: str):
        """Run the restore coordinator's repick preflight against the store.

        `build_repick_argv` is stubbed so nothing launches: reaching it at all
        means the preflight accepted the record's task id, and the record it
        is handed is what the re-pick would launch `/aitask-pick` with.
        """
        import agent_restore
        seen: list[dict] = []

        def _probe(rec):
            seen.append(rec)
            return None

        self._patch(agent_restore, "build_repick_argv", _probe)
        result = agent_restore.restore(record_id, repick=True)
        return result, seen

    def test_an_unrecorded_pick_pane_is_frozen_re_pickable(self):
        self._unstamped()
        self.assertEqual(self.rec().task_id, "")
        result = agent_freeze.freeze_pane(AGENT_PANE)
        self.assertTrue(result.ok, result.line)
        self.assertEqual(result.record_id, self.rid)
        rec = self.rec()
        self.assertEqual(rec.state, agent_sessions.STATE_FROZEN)
        self.assertEqual(rec.codeagent_session_id, "",
                         "no session id: re-pick is the only way back")
        self.assertEqual((rec.operation, rec.task_id), ("pick", "1705"))
        outcome, seen = self._repick_probe(self.rid)
        self.assertNotEqual(outcome.outcome, "no_task_id", outcome.line)
        self.assertEqual([r.get("task_id") for r in seen], ["1705"])

    def test_negative_control_without_the_backfill_it_is_not_re_pickable(self):
        """The probe above must be able to see the defect it guards."""
        self._patch(agent_freeze, "_backfill_task_ref", lambda *a, **k: None)
        self._unstamped()
        result = agent_freeze.freeze_pane(AGENT_PANE)
        self.assertTrue(result.ok, result.line)
        outcome, seen = self._repick_probe(self.rid)
        self.assertEqual(outcome.outcome, "no_task_id")
        self.assertEqual(seen, [])

    def test_a_newly_created_record_gets_the_task_too(self):
        """No record at all for the pane: the fallback creates one."""
        self.store.sf.sessions = []
        self._unstamped()
        result = agent_freeze.freeze_pane(AGENT_PANE)
        self.assertTrue(result.ok, result.line)
        rec = self.store.sf.by_id(result.record_id)
        self.assertNotEqual(result.record_id, self.rid)
        self.assertEqual((rec.operation, rec.task_id), ("pick", "1705"))

    def test_a_stamped_record_with_a_blank_task_is_filled(self):
        result = agent_freeze.freeze_pane(AGENT_PANE)
        self.assertTrue(result.ok, result.line)
        self.assertEqual((self.rec().operation, self.rec().task_id),
                         ("pick", "1705"))

    def test_stored_values_are_never_overwritten(self):
        self.seed_record(operation="qa", task_id="999")
        self._unstamped()
        result = agent_freeze.freeze_pane(AGENT_PANE)
        self.assertTrue(result.ok, result.line)
        self.assertEqual((self.rec().operation, self.rec().task_id),
                         ("qa", "999"))
        self.assertNotIn("fill-task", self.store.verbs(),
                         "a record that already knows its task is not written")

    def test_a_window_naming_no_task_stays_blank(self):
        self.store.sf.sessions = []
        self.panes[AGENT_PANE]["window_name"] = "agent-explore-x"
        self._unstamped()
        result = agent_freeze.freeze_pane(AGENT_PANE)
        self.assertTrue(result.ok, result.line)
        rec = self.store.sf.by_id(result.record_id)
        self.assertEqual((rec.operation, rec.task_id), ("", ""))
        self.assertNotIn("fill-task", self.store.verbs())

    def _assert_failed_at_resolve_with_the_agent_live(self, result):
        self.assertFalse(result.ok, result.line)
        self.assertEqual(result.stage, "resolve")
        self.assertTrue(result.line.startswith("FREEZE_FAILED:resolve|"),
                        result.line)
        self.assertIn("task id recovery failed", result.line)
        verbs = self.store.verbs()
        self.assertNotIn("freeze-begin", verbs,
                         "nothing irreversible may run after a failed fill")
        self.assertNotIn("capture-pane", [c[0] for c in self.tmux.calls])
        self.assertNotIn("respawn-pane", [c[0] for c in self.tmux.calls])
        self.assertEqual(self.rec().state, agent_sessions.STATE_LIVE)
        self.assertEqual(self.panes[AGENT_PANE][agent_freeze.FROZEN_OPTION], "")

    def test_a_failed_fill_fails_the_freeze_while_the_agent_is_live(self):
        """A store lock timeout on the fill must not freeze a blank record."""
        self.store.fail_verbs["fill-task"] = agent_freeze.EXIT_LOCK_BUSY
        self._unstamped()
        result = agent_freeze.freeze_pane(AGENT_PANE)
        self._assert_failed_at_resolve_with_the_agent_live(result)
        self.assertEqual(self.rec().task_id, "")

    def test_a_success_line_on_a_still_blank_record_is_not_success(self):
        """The re-read decides, not the verb's line."""
        real = self.store._dispatch

        def _lying(verb, argv):
            if verb == "fill-task":
                return 0, f"FILL_NOOP:{argv[0]}|unchanged"
            return real(verb, argv)

        self._patch(self.store, "_dispatch", _lying)
        self._unstamped()
        result = agent_freeze.freeze_pane(AGENT_PANE)
        self._assert_failed_at_resolve_with_the_agent_live(result)

    def test_a_stored_task_id_no_restore_can_launch_is_not_holding_one(self):
        """t2067: the record is read verbatim, so a whitespace task id arrives
        as stored. `fill-task` will not overwrite it (it is not blank), and the
        freeze must still refuse — the record would be frozen un-re-pickable,
        exactly as with a blank one."""
        for task_id in (" ", "\n1705", "1705\u2028"):
            with self.subTest(task_id=task_id):
                self.seed_record(operation="pick", task_id=task_id)
                self._unstamped()
                result = agent_freeze.freeze_pane(AGENT_PANE)
                self._assert_failed_at_resolve_with_the_agent_live(result)
                self.assertEqual(self.rec().task_id, task_id)

    def test_a_failed_freeze_can_simply_be_retried(self):
        self.store.fail_verbs["fill-task"] = agent_freeze.EXIT_LOCK_BUSY
        self._unstamped()
        self.assertFalse(agent_freeze.freeze_pane(AGENT_PANE).ok)
        del self.store.fail_verbs["fill-task"]
        result = agent_freeze.freeze_pane(AGENT_PANE)
        self.assertTrue(result.ok, result.line)
        self.assertEqual(result.record_id, self.rid)
        self.assertEqual((self.rec().operation, self.rec().task_id),
                         ("pick", "1705"))

    def test_a_window_naming_no_task_is_never_blocked_by_the_store(self):
        """Nothing to recover means nothing to fail on."""
        self.store.fail_verbs["fill-task"] = agent_freeze.EXIT_LOCK_BUSY
        self.store.sf.sessions = []
        self.panes[AGENT_PANE]["window_name"] = "agent-explore-x"
        self._unstamped()
        result = agent_freeze.freeze_pane(AGENT_PANE)
        self.assertTrue(result.ok, result.line)


class AgentStringRecoveryTests(_FreezeTestCase):
    """t1850: a blank record learns its agent string from the live agent.

    TUI launches started agents without `AITASK_AGENT_STRING`, so their records
    are blank, and the freeze is the last moment the process exists to ask.
    Rules pinned below:

    * it fills a blank only, and never overwrites;
    * it upserts the MODEL only, never a session id or transcript;
    * it never pairs a codex model with a session id it cannot prove, and it
      checks the record the store actually SELECTED, not what was sent.
    """

    def upserts(self):
        return [call for call in self.store.calls if call[0] == "upsert"]

    def claude_with_model(self, cli_id="claude-opus-5",
                          agent_string="claudecode/opus5"):
        self.proc_evidence = ("claudecode", cli_id)
        self.cli_models[("claudecode", cli_id)] = agent_string

    # --- where the value comes from ---------------------------------------

    def test_the_process_environ_wins(self):
        self.proc_environ = "claudecode/sonnet5"
        self.claude_with_model()
        self.assertEqual(agent_freeze._recover_agent_string(str(AGENT_PID), "."),
                         "claudecode/sonnet5")

    def test_an_environ_value_contradicted_by_argv0_is_ignored(self):
        self.proc_environ = "codex/gpt5_4"
        self.claude_with_model()
        self.assertEqual(agent_freeze._recover_agent_string(str(AGENT_PID), "."),
                         "claudecode/opus5")

    def test_argv_model_is_resolved_through_the_models_json(self):
        self.claude_with_model()
        self.assertEqual(agent_freeze._recover_agent_string(str(AGENT_PID), "."),
                         "claudecode/opus5")

    def test_no_model_and_no_environ_is_no_evidence(self):
        self.proc_evidence = ("claudecode", "")
        self.assertEqual(agent_freeze._recover_agent_string(str(AGENT_PID), "."), "")

    def test_an_unreadable_process_is_no_evidence(self):
        self.assertEqual(agent_freeze._recover_agent_string(str(AGENT_PID), "."), "")
        self.assertEqual(agent_freeze._recover_agent_string("0", "."), "")

    # --- the fill ------------------------------------------------------------

    def test_a_stamped_blank_record_is_filled_with_the_model_only(self):
        # t2109: the session is recorded under its kind (the hook's transcript
        # shape for an agent started by hand); only then may argv0 name a model.
        self.seed_record(session_id="sess-claude", agent_kind="claudecode")
        self.claude_with_model()
        result = agent_freeze.freeze_pane(AGENT_PANE)
        self.assertTrue(result.ok, result.line)
        self.assertEqual(self.rec().agent_string, "claudecode/opus5")
        self.assertEqual(self.rec().codeagent_session_id, "sess-claude")
        fill = self.upserts()[-1]
        self.assertIn("--agent-string", fill)
        self.assertNotIn("--session-id", fill)
        self.assertNotIn("--transcript", fill)

    def test_a_stored_agent_string_is_never_overwritten(self):
        self.seed_record(agent_string="claudecode/sonnet5")
        self.claude_with_model()
        agent_freeze.freeze_pane(AGENT_PANE)
        self.assertEqual(self.rec().agent_string, "claudecode/sonnet5")
        self.assertEqual(self.upserts(), [])

    def test_a_stamped_blank_codex_record_gets_its_model_despite_a_capture_miss(self):
        """The codex capture reads no model on a miss (no rollout before the
        first turn), so model recovery must not depend on it."""
        self.observe_miss(agent_sessions.MISS_NO_MATCH)
        self.proc_evidence = ("codex", "gpt-5.4")
        self.cli_models[("codex", "gpt-5.4")] = "codex/gpt5_4"
        result = agent_freeze.freeze_pane(AGENT_PANE)
        self.assertTrue(result.ok, result.line)
        rec = self.rec()
        self.assertEqual(rec.agent_string, "codex/gpt5_4")
        self.assertEqual(rec.codeagent_session_id, "")

        # ...and a re-pick of that record keeps the model.
        import agent_restore
        seen = {}

        def fake_pick_launch_argv(root, task_id, agent_string=None):
            seen["agent_string"] = agent_string
            return "cmd", f"agent-pick-{task_id}"

        self._patch(agent_restore, "pick_launch_argv", fake_pick_launch_argv)
        agent_restore.build_repick_argv(
            {"root": str(self.root), "task_id": "1705",
             "agent_string": rec.agent_string})
        self.assertEqual(seen["agent_string"], "codex/gpt5_4")

    def test_a_codex_model_is_never_paired_with_an_unproven_session(self):
        self.seed_record(session_id="sess-hook")
        self.observe_miss(agent_sessions.MISS_NO_MATCH)
        self.proc_evidence = ("codex", "gpt-5.4")
        self.cli_models[("codex", "gpt-5.4")] = "codex/gpt5_4"
        agent_freeze.freeze_pane(AGENT_PANE)
        self.assertEqual(self.rec().agent_string, "")
        self.assertEqual(self.rec().codeagent_session_id, "sess-hook")

    def test_a_claudecode_model_on_a_record_with_a_session_is_filled(self):
        self.seed_record(session_id="sess-hook", agent_kind="claudecode")
        self.claude_with_model()
        agent_freeze.freeze_pane(AGENT_PANE)
        self.assertEqual(self.rec().agent_string, "claudecode/opus5")

    def test_a_session_under_no_kind_is_never_labelled_from_argv0(self):
        """t2109: nothing proved whose the id is, and the pane's argv0 says only
        what runs there now. Labelling it would restore `claude --resume <id>`
        for an id that may be another agent's."""
        self.seed_record(session_id="sess-hook")
        self.claude_with_model()
        result = agent_freeze.freeze_pane(AGENT_PANE)
        self.assertTrue(result.ok, result.line)
        self.assertEqual(self.rec().agent_string, "")
        self.assertEqual(self.rec().agent_kind, "")
        self.assertEqual(
            [c for c in self.upserts() if "claudecode/opus5" in c], [])

    def test_a_session_under_another_kind_is_never_relabelled(self):
        """t2109: the hook proved a codex session; a claude argv0 in the pane
        must not turn it into `claude --resume <codex-id>`."""
        self.seed_record(session_id="sess-hook", agent_kind="codex")
        self.claude_with_model()
        agent_freeze.freeze_pane(AGENT_PANE)
        self.assertEqual(self.rec().agent_string, "")
        self.assertEqual(self.rec().agent_kind, "codex")

    # --- the unstamped path: guard the SELECTED record ------------------------

    def _unstamped_with_stored_session(self, **fields):
        self.seed_record(session_id="sess-unproven", **fields)
        self.panes[AGENT_PANE][agent_freeze.RECORD_OPTION] = ""
        self.panes[AGENT_PANE][agent_freeze.AGENT_SESSION_OPTION] = ""

    def test_unstamped_codex_keeps_the_selected_records_session_and_stays_blank(self):
        self._unstamped_with_stored_session()
        self.observe_miss(agent_sessions.MISS_NO_MATCH)
        self.proc_evidence = ("codex", "gpt-5.4")
        self.cli_models[("codex", "gpt-5.4")] = "codex/gpt5_4"
        result = agent_freeze.freeze_pane(AGENT_PANE)
        self.assertTrue(result.ok, result.line)
        self.assertEqual(result.record_id, self.rid,
                         "the fallback must select the pane's existing record")
        self.assertEqual(self.rec().codeagent_session_id, "sess-unproven")
        self.assertEqual(self.rec().agent_string, "")

    def test_unstamped_claude_on_the_same_record_is_filled(self):
        self._unstamped_with_stored_session(agent_kind="claudecode")
        self.claude_with_model()
        result = agent_freeze.freeze_pane(AGENT_PANE)
        self.assertTrue(result.ok, result.line)
        self.assertEqual(result.record_id, self.rid)
        self.assertEqual(self.rec().codeagent_session_id, "sess-unproven")
        self.assertEqual(self.rec().agent_string, "claudecode/opus5")

    def test_unstamped_claude_on_a_kindless_session_stays_blank(self):
        """t2109: the selected record's id is unattributed, so the guard holds
        on the fallback path too."""
        self._unstamped_with_stored_session()
        self.claude_with_model()
        result = agent_freeze.freeze_pane(AGENT_PANE)
        self.assertTrue(result.ok, result.line)
        self.assertEqual(self.rec().codeagent_session_id, "sess-unproven")
        self.assertEqual(self.rec().agent_string, "")


class FailureInjectionTests(_FreezeTestCase):
    """One case per `AITASKS_FREEZE_FAIL_AT` stage, asserting the §C rollback."""

    def _fail_at(self, stage: str):
        os.environ["AITASKS_FREEZE_FAIL_AT"] = stage
        return agent_freeze.freeze_pane(AGENT_PANE)

    def test_capture_failure_leaves_the_agent_running_and_the_record_live(self):
        result = self._fail_at("capture")
        self.assertFalse(result.ok)
        self.assertEqual(result.stage, "capture")
        self.assertEqual(self.rec().state, agent_sessions.STATE_LIVE)
        self.assertEqual(self.tmux.calls_of("respawn-pane"), [])
        self.assertEqual(self.panes[AGENT_PANE][agent_freeze.FROZEN_OPTION], "")
        self.assertFalse(
            (Path(os.environ[agent_sessions.FROZEN_DIR_ENV]) / self.rid).exists(),
            "a failed capture must leave no capture directory behind",
        )

    def test_begin_failure_removes_the_capture_files(self):
        result = self._fail_at("begin")
        self.assertEqual(result.stage, "begin")
        self.assertEqual(self.rec().state, agent_sessions.STATE_LIVE)
        self.assertNotIn("freeze-begin", self.store.verbs())
        self.assertFalse(
            (Path(os.environ[agent_sessions.FROZEN_DIR_ENV]) / self.rid).exists())

    def test_stamp_failure_aborts_and_leaves_the_agent_running(self):
        result = self._fail_at("stamp")
        self.assertEqual(result.stage, "stamp")
        self.assertIn("freeze-abort", self.store.verbs())
        self.assertEqual(self.rec().state, agent_sessions.STATE_LIVE)
        self.assertEqual(self.tmux.calls_of("respawn-pane"), [],
                         "the agent must NOT have been respawned away")
        self.assertEqual(self.panes[AGENT_PANE][agent_freeze.FROZEN_OPTION], "")

    def test_respawn_failure_unstamps_both_options_and_aborts(self):
        result = self._fail_at("respawn")
        self.assertEqual(result.stage, "respawn")
        self.assertIn("freeze-abort", self.store.verbs())
        self.assertEqual(self.rec().state, agent_sessions.STATE_LIVE)
        self.assertEqual(self.panes[AGENT_PANE][agent_freeze.FROZEN_OPTION], "")
        self.assertEqual(
            self.panes[AGENT_PANE][agent_freeze.STANDIN_READY_OPTION], "")
        self.assertEqual(self.panes[AGENT_PANE]["pane_pid"], str(AGENT_PID),
                         "the agent process must be untouched")

    def test_a_real_respawn_refusal_takes_the_same_path(self):
        """The injected seam must not be the only way to reach the rollback."""
        self.tmux.respawn_ok = False
        result = agent_freeze.freeze_pane(AGENT_PANE)
        self.assertEqual(result.stage, "respawn")
        self.assertIn("respawn-failed", result.line)
        self.assertEqual(self.rec().state, agent_sessions.STATE_LIVE)
        # `respawn-failed` means the pane is still OURS, so the rollback
        # unstamps it (t1783) — the agent must not be left carrying a stamp.
        self.assertEqual(self.panes[AGENT_PANE][agent_freeze.FROZEN_OPTION], "")
        self.assertEqual(
            self.panes[AGENT_PANE][agent_freeze.STANDIN_READY_OPTION], "")

    def test_a_pane_recycled_after_the_stamp_is_neither_respawned_nor_unstamped(self):
        """The t1773 race on the freeze itself (t1783).

        The stamp (step 4) and the respawn (step 5) are two tmux calls. A server
        restart between them hands the recorded `%N` to a stranger; the guarded
        dispatch must decline, and the rollback must NOT clear the stranger's
        stamp either — that stamp may be another record's.
        """
        real_run = agent_frozen_ops._TMUX.run

        def stamp_then_restart(args, timeout=None):
            rc, out = real_run(args, timeout)
            if (args and args[0] == "set-option" and "-pu" not in args
                    and args[-2] == agent_freeze.FROZEN_OPTION):
                # The world moves right after our stamp landed.
                self.panes[AGENT_PANE][agent_freeze.FROZEN_OPTION] = "deadbeef"
                self.panes[AGENT_PANE]["pane_pid"] = "31337"
            return rc, out

        agent_frozen_ops._TMUX.run = stamp_then_restart
        self.addCleanup(setattr, agent_frozen_ops._TMUX, "run", real_run)

        result = agent_freeze.freeze_pane(AGENT_PANE)
        self.assertEqual(result.stage, "respawn")
        self.assertEqual(self.rec().state, agent_sessions.STATE_LIVE)
        self.assertEqual(self.tmux.calls_of("respawn-pane"), [],
                         "respawn-pane -k on a recycled pane kills a stranger")
        self.assertEqual(self.panes[AGENT_PANE][agent_freeze.FROZEN_OPTION],
                         "deadbeef", "the stranger's stamp must survive the rollback")
        self.assertEqual(self.panes[AGENT_PANE]["pane_pid"], "31337")

    def test_commit_failure_leaves_the_record_freezing_for_reconcile(self):
        """No rollback here, deliberately: the agent is already gone.

        Aborting at this point would put the record back to `live` with no agent
        behind it. `freezing` is the honest state, and reconcile finishes it.
        """
        result = self._fail_at("commit")
        self.assertEqual(result.stage, "commit")
        self.assertEqual(self.rec().state, agent_sessions.STATE_FREEZING)
        self.assertNotIn("freeze-abort", self.store.verbs())

    def test_a_busy_store_at_commit_also_leaves_it_freezing(self):
        self.store.fail_verbs["freeze-commit"] = agent_freeze.EXIT_LOCK_BUSY
        result = agent_freeze.freeze_pane(AGENT_PANE)
        self.assertFalse(result.ok)
        self.assertEqual(self.rec().state, agent_sessions.STATE_FREEZING)

    def test_a_nonce_mismatch_at_commit_touches_nothing(self):
        """reconcile already settled it — the pane is no longer ours.

        "Touches nothing" is about what happens AFTER the refusal: the respawn
        in step 5 has already run, so the assertion is that the coordinator adds
        no further tmux call — no unstamp, no second respawn — on top of it.
        Whatever settled the record owns the pane's state now, and a second
        actor writing there is exactly what the nonce guard exists to prevent.
        """
        self.store.fail_verbs["freeze-commit"] = agent_freeze.EXIT_NONCE_MISMATCH
        result = agent_freeze.freeze_pane(AGENT_PANE)
        self.assertEqual(result.line, f"NONCE_MISMATCH:{self.rid}")
        self.assertNotIn("freeze-abort", self.store.verbs())
        self.assertEqual(len(self.tmux.calls_of("respawn-pane")), 1,
                         "step 5's respawn only — never a second one")
        self.assertEqual(self.panes[AGENT_PANE][agent_freeze.FROZEN_OPTION],
                         self.rid,
                         "the stamp must be left exactly as it was")
        # The LAST tmux call is the post-respawn location read; nothing follows.
        self.assertEqual(self.tmux.calls[-1][0], "display-message")

    def test_the_seams_are_inert_without_test_mode(self):
        """A stray env var must never reconfigure a production freeze."""
        os.environ.pop("AITASKS_TEST_MODE")
        os.environ["AITASKS_FREEZE_FAIL_AT"] = "stamp"
        result = agent_freeze.freeze_pane(AGENT_PANE)
        self.assertTrue(result.ok, result.line)


class NonceGuardTests(unittest.TestCase):
    """Stale-nonce safety, driven against the STORE, with its negative control.

    Why this is not a live test: `_lease_stale` requires the owner to be DEAD,
    and a dead coordinator issues no further verbs — so for a correct
    coordinator a live `NONCE_MISMATCH` at commit is unreachable by
    construction. The one path that reaches it is the A7 anti-pattern (recording
    an ephemeral subshell's pid as the owner), which needs a seam that does not
    exist. The guard is therefore pinned here, where `lease_take`'s injectable
    `now=` / `pid_alive=` reach the state directly.
    """

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        tmp = Path(self._tmp.name)
        os.environ[agent_sessions.FROZEN_DIR_ENV] = str(tmp / "frozen")
        self.addCleanup(os.environ.pop, agent_sessions.FROZEN_DIR_ENV, None)
        self.now = time.time()
        self.sf = agent_sessions.SessionsFile()
        self.sf, line = agent_sessions.upsert(
            self.sf, root=str(tmp), window="agent-pick-1705",
            pane=AGENT_PANE, pane_pid=AGENT_PID,
            pane_alive=lambda pid: True, now=self.now,
        )
        self.rid = line.split(":")[1].split("|")[0]
        self.sf, begin = agent_sessions.freeze_begin(
            self.sf, self.rid, capture_ansi="/a", capture_txt="/b", lines=1,
            owner_pid=_reaped_pid(), now=self.now,
        )
        self.n1 = begin.split("|")[1]

    def test_a_stale_nonce_is_refused_on_a_freezing_record(self):
        """The guard, reached in the ONLY state where it is reachable.

        `lease_take` rotates the nonce and rewrites only the lease fields — the
        record stays `freezing`, which is exactly what `freeze_commit` requires,
        so `_require_state` passes and `_require_nonce` is what refuses.
        """
        self.sf, leased = agent_sessions.lease_take(
            self.sf, self.rid, owner_pid=999,
            now=self.now + agent_sessions.STALE_OP_GRACE_DEFAULT + 1,
            pid_alive=lambda _pid: False,
        )
        n2 = leased.split("|")[1]
        self.assertNotEqual(n2, self.n1)
        self.assertEqual(self.sf.by_id(self.rid).state,
                         agent_sessions.STATE_FREEZING,
                         "precondition: the state guard must NOT be what fires")

        before = copy.deepcopy(self.sf.by_id(self.rid))
        with self.assertRaises(agent_sessions.NonceMismatch):
            agent_sessions.freeze_commit(
                self.sf, self.rid, nonce=self.n1, pane=AGENT_PANE,
                pane_pid=STANDIN_PID, now=self.now,
            )
        self.assertEqual(vars(self.sf.by_id(self.rid)), vars(before),
                         "a refused commit must write NOTHING")

    def test_negative_control_a_live_record_refuses_on_STATE_not_nonce(self):
        """The reason this case moved out of the live suite.

        After a takeover that ends in `freeze-abort` the record is `live`, and
        `freeze_commit` checks state BEFORE nonce — so the same stale-nonce call
        raises `TransitionRefused`, never `NonceMismatch`. A live test written
        that way would have passed while pinning the wrong guard.
        """
        self.sf, _ = agent_sessions.freeze_abort(
            self.sf, self.rid, nonce=self.n1, now=self.now)
        self.assertEqual(self.sf.by_id(self.rid).state,
                         agent_sessions.STATE_LIVE)
        with self.assertRaises(agent_sessions.TransitionRefused):
            agent_sessions.freeze_commit(
                self.sf, self.rid, nonce=self.n1, pane=AGENT_PANE,
                pane_pid=STANDIN_PID, now=self.now,
            )


class StaleOpGraceSeamTests(unittest.TestCase):
    """`AITASKS_STALE_OP_GRACE` (t1705_4 step 4a) — timer half only."""

    def setUp(self) -> None:
        for var in ("AITASKS_TEST_MODE", "AITASKS_STALE_OP_GRACE"):
            os.environ.pop(var, None)
            self.addCleanup(os.environ.pop, var, None)

    def test_the_default_applies_without_test_mode(self):
        os.environ["AITASKS_STALE_OP_GRACE"] = "1"
        self.assertEqual(agent_sessions._stale_op_grace(),
                         agent_sessions.STALE_OP_GRACE_DEFAULT,
                         "a stray env var must never reconfigure production")

    def test_test_mode_honours_a_positive_override(self):
        os.environ["AITASKS_TEST_MODE"] = "1"
        os.environ["AITASKS_STALE_OP_GRACE"] = "1.5"
        self.assertEqual(agent_sessions._stale_op_grace(), 1.5)

    def test_a_non_positive_or_malformed_override_falls_back(self):
        os.environ["AITASKS_TEST_MODE"] = "1"
        for bad in ("0", "-5", "abc", ""):
            with self.subTest(value=bad):
                os.environ["AITASKS_STALE_OP_GRACE"] = bad
                self.assertEqual(agent_sessions._stale_op_grace(),
                                 agent_sessions.STALE_OP_GRACE_DEFAULT)

    def test_the_seam_never_shortens_the_LIVENESS_half(self):
        """`grace AND owner dead` — a live owner holds its lease forever.

        This is the assertion a grace-only implementation fails, and it is why
        the seam may be shortened at all: it makes the takeover races fast
        without making them permissive.
        """
        os.environ["AITASKS_TEST_MODE"] = "1"
        os.environ["AITASKS_STALE_OP_GRACE"] = "0.001"
        rec = agent_sessions.SessionRecord(
            id="7f3a2c1d", root="/tmp", window="w",
            op_nonce="aabbccdd", op_owner_pid=os.getpid(),
            op_started_at="2000-01-01T00:00:00Z",
        )
        self.assertFalse(
            agent_sessions._lease_stale(rec, now=time.time()),
            "a LIVE owner's lease must never be takeable, however old",
        )
        rec.op_owner_pid = _reaped_pid()
        self.assertTrue(agent_sessions._lease_stale(rec, now=time.time()))


class CaptureCapTests(_FreezeTestCase):
    def test_the_default_cap_applies_without_a_frozen_section(self):
        self.assertEqual(agent_freeze.capture_max_lines(self.root),
                         agent_freeze.DEFAULT_CAPTURE_MAX_LINES)

    def test_a_configured_cap_is_read_with_the_yaml_parser(self):
        cfg = self.root / "aitasks" / "metadata" / "project_config.yaml"
        cfg.write_text("frozen:\n  capture_max_lines: 1234\n")
        self.assertEqual(agent_freeze.capture_max_lines(self.root), 1234)

    def test_a_non_positive_cap_falls_back(self):
        """A cap of 0 would capture nothing and make every freeze silently lossy."""
        cfg = self.root / "aitasks" / "metadata" / "project_config.yaml"
        cfg.write_text("frozen:\n  capture_max_lines: 0\n")
        self.assertEqual(agent_freeze.capture_max_lines(self.root),
                         agent_freeze.DEFAULT_CAPTURE_MAX_LINES)

    def test_the_cap_reaches_the_capture_pane_argv(self):
        cfg = self.root / "aitasks" / "metadata" / "project_config.yaml"
        cfg.write_text("frozen:\n  capture_max_lines: 77\n")
        agent_freeze.freeze_pane(AGENT_PANE)
        capture = self.tmux.calls_of("capture-pane")[0]
        self.assertIn("-77", capture)
        for flag in ("-p", "-e", "-J"):
            self.assertIn(flag, capture)


class ReconcileTableTests(_FreezeTestCase):
    """The §C rows, driven through the fakes.

    Each case puts the record into a state and the pane into an observation, and
    asserts the transition (or, for the indeterminate rows, the ABSENCE of one).
    """

    def _observed(self, **overrides):
        pane = dict(
            session="aitasks", window="agent-pick-1705", pane_id=AGENT_PANE,
            pane_pid=AGENT_PID, pane_dead=False, path=str(self.root),
            frozen="", standin_ready="", record=self.rid,
        )
        pane.update(overrides)
        return self._mirror(agent_freeze._Observed(**pane))

    def _freezing(self):
        self.store.sf, line = agent_sessions.freeze_begin(
            self.store.sf, self.rid, capture_ansi="/a", capture_txt="/b",
            lines=1, owner_pid=os.getpid(),
        )
        return _FixedLease(line.split("|")[1])

    def test_stamped_and_ready_commits(self):
        lease = self._freezing()
        line = agent_freeze._reconcile_freezing(
            {"id": self.rid, "pane_pid": AGENT_PID},
            self._observed(frozen=self.rid, standin_ready=self.rid,
                           pane_pid=STANDIN_PID),
            lease,
        )
        self.assertEqual(line, f"FROZEN:{self.rid}")
        self.assertEqual(self.rec().state, agent_sessions.STATE_FROZEN)
        self.assertEqual(self.rec().standin_pid, STANDIN_PID)

    def test_agent_alive_and_no_ready_mark_aborts_back_to_live(self):
        lease = self._freezing()
        self.panes[AGENT_PANE][agent_freeze.FROZEN_OPTION] = self.rid
        line = agent_freeze._reconcile_freezing(
            {"id": self.rid, "pane_pid": AGENT_PID},
            self._observed(frozen=self.rid, pane_pid=AGENT_PID),
            lease,
        )
        self.assertEqual(line, f"LIVE:{self.rid}")
        self.assertEqual(self.rec().state, agent_sessions.STATE_LIVE)
        self.assertEqual(self.panes[AGENT_PANE][agent_freeze.FROZEN_OPTION], "",
                         "both options must be unstamped on the abort path")

    def test_the_indeterminate_row_makes_NO_transition(self):
        """Stamped, no ready mark, neither the agent's nor the viewer's pid.

        The viewer may simply still be booting. Transitioning here would abort a
        freeze that is about to succeed. Asserted TWICE — a single pass could
        pass by accident on an implementation that transitions on the second.
        """
        lease = self._freezing()
        observation = self._observed(frozen=self.rid, pane_pid=999999)
        for attempt in (1, 2):
            line = agent_freeze._reconcile_freezing(
                {"id": self.rid, "pane_pid": AGENT_PID}, observation, lease)
            self.assertEqual(line, f"INDETERMINATE:{self.rid}|freezing",
                             f"pass {attempt}")
            self.assertEqual(self.rec().state, agent_sessions.STATE_FREEZING,
                             f"pass {attempt}: the state must be unchanged")
        self.assertEqual(lease.calls, 0,
                         "an indeterminate row takes NO action, so it must not "
                         "lease either — lease-take writes, and nothing clears "
                         "the lease afterwards")

    def test_a_dead_standin_pane_is_respawned(self):
        lease = self._freezing()
        line = agent_freeze._reconcile_freezing(
            {"id": self.rid, "pane_pid": AGENT_PID},
            self._observed(frozen=self.rid, pane_dead=True, pane_pid=999999),
            lease,
        )
        self.assertEqual(line, f"STANDIN:{self.rid}")
        self.assertEqual(len(self.tmux.calls_of("respawn-pane")), 1)

    def test_a_gone_pane_commits_with_the_gone_pane_pair(self):
        lease = self._freezing()
        line = agent_freeze._reconcile_freezing(
            {"id": self.rid, "pane_pid": AGENT_PID}, None, lease)
        self.assertEqual(line, f"FROZEN:{self.rid}|pane_gone")
        commit = next(c for c in self.store.calls if c[0] == "freeze-commit")
        self.assertEqual(commit[commit.index("--pane") + 1], "")
        self.assertEqual(commit[commit.index("--pane-pid") + 1], "0")

    def test_a_frozen_record_with_a_gone_pane_is_kept(self):
        """It stays restorable into a NEW window — never dropped here."""
        lease = _FixedLease("aabbccdd")
        line = agent_freeze._reconcile_frozen({"id": self.rid}, None, lease)
        self.assertEqual(line, f"KEEP:{self.rid}|pane_gone")
        self.assertEqual(lease.calls, 0, "a KEEP row must not lease")

    def test_a_healthy_frozen_record_is_never_leased(self):
        """The lazy-lease rule, stated where it matters most.

        `frozen` is the steady state: most records are in it, reconcile runs
        every 600 s, and `lease-take` both writes the record and leaves it
        leased by a pid that is about to exit. A real coordinator needing a
        nonce for that record would then be refused until the grace elapsed —
        reconcile locking out the work it exists to enable.
        """
        lease = _FixedLease("aabbccdd")
        line = agent_freeze._reconcile_frozen(
            {"id": self.rid},
            self._observed(frozen=self.rid, standin_ready=self.rid,
                           pane_pid=STANDIN_PID),
            lease,
        )
        self.assertEqual(line, f"KEEP:{self.rid}|frozen")
        self.assertEqual(lease.calls, 0)

    def test_the_ready_mark_is_cleared_BEFORE_every_respawn(self):
        """Otherwise the previous viewer's mark reads as the new one's proof."""
        lease = self._freezing()
        self.panes[AGENT_PANE][agent_freeze.FROZEN_OPTION] = self.rid
        self.panes[AGENT_PANE][agent_freeze.STANDIN_READY_OPTION] = "deadbeef"
        line = agent_freeze._respawn_standin(AGENT_PANE, self.rid, lease,
                                             require_dead=False)
        self.assertEqual(line, f"STANDIN:{self.rid}")
        order = [c[0] for c in self.tmux.calls
                 if c[0] in ("set-option", "respawn-pane")]
        self.assertEqual(order[0], "set-option")
        self.assertLess(order.index("set-option"), order.index("respawn-pane"))
        self.assertEqual(
            self.panes[AGENT_PANE][agent_freeze.STANDIN_READY_OPTION], "")
        # …and both ride inside the ONE guarded dispatch (t1783).
        dispatches = self.tmux.calls_of("if-shell")
        self.assertEqual(1, len(dispatches))
        self.assertIn("set-option -pu -t %1 @aitask_standin_ready ;", dispatches[0][-1])

    def test_a_recycled_standin_pane_commits_the_gone_pane_pair(self):
        """The t1773 race on reconcile's respawn (t1783).

        Reconcile enumerated a stamped, dead stand-in — but by the time it
        dispatches, the tmux server has restarted and the same `%N` belongs to
        a stranger. The guarded dispatch declines; nothing is touched; and the
        record is committed with the gone-pane pair so it stays restorable into
        a NEW window — the same pair `agent_restore._rollback` commits.
        """
        lease = self._freezing()
        observed = self._observed(frozen=self.rid, pane_dead=True,
                                  pane_pid=999999)
        # The server moved on after the observation: a stranger holds %1.
        self.panes[AGENT_PANE][agent_freeze.FROZEN_OPTION] = "deadbeef"
        self.panes[AGENT_PANE]["pane_pid"] = "31337"
        line = agent_freeze._reconcile_freezing(
            {"id": self.rid, "pane_pid": AGENT_PID}, observed, lease)
        self.assertEqual(line, f"STANDIN:{self.rid}|pane_gone")
        self.assertEqual(self.tmux.calls_of("respawn-pane"), [],
                         "a recycled pane must never be respawned")
        self.assertEqual(self.panes[AGENT_PANE][agent_freeze.FROZEN_OPTION],
                         "deadbeef", "the stranger's stamp is untouched")
        self.assertEqual(self.panes[AGENT_PANE]["pane_pid"], "31337")
        commit = next(c for c in self.store.calls if c[0] == "standin-respawned")
        self.assertEqual(commit[commit.index("--pane") + 1], "")
        self.assertEqual(commit[commit.index("--pane-pid") + 1], "0")

    def test_a_refused_standin_respawn_is_reported_not_committed(self):
        """`respawn-failed`: the pane is still ours, so retry — do not record
        a gone pane over a stamped one that is merely dead."""
        lease = self._freezing()
        observed = self._observed(frozen=self.rid, pane_dead=True,
                                  pane_pid=999999)
        self.tmux.respawn_ok = False
        line = agent_freeze._reconcile_freezing(
            {"id": self.rid, "pane_pid": AGENT_PID}, observed, lease)
        self.assertEqual(line, f"RECONCILE_FAILED:{self.rid}|respawn refused")
        self.assertNotIn("standin-respawned", self.store.verbs())
        self.assertEqual(self.panes[AGENT_PANE][agent_freeze.FROZEN_OPTION],
                         self.rid, "the stamp stays for the retry")


class ReconcileRestoringTests(_FreezeTestCase):
    """The `restoring` rows of the §C table.

    The restore coordinator (`lib/agent_restore.py`) produces `restoring`
    records through `restore-begin`, so a coordinator that dies mid-restore
    leaves one behind. These rows live in reconcile because it owns the whole
    table: for a restore still pending after its coordinator stops (no
    confirm/abort ran, and no valid startup ack has settled it), reconcile
    checks it using server-observable evidence, takes the lease only before it
    attempts a repair, and may leave the restore pending.

    Every giving-up branch ends the same way — `restore-abort` (→ `aborting`),
    then the stand-in back and `standin-respawned` (→ `frozen`) — so the record
    stays restorable and THE CAPTURE SURVIVES. A failed restore must never cost
    the user the session it was trying to bring back.
    """

    def _restoring(self, *, mode="resume"):
        """Put the record into `restoring` and return (nonce, record dict)."""
        self.store.sf, line = agent_sessions.freeze_begin(
            self.store.sf, self.rid, capture_ansi="/a", capture_txt="/b",
            lines=1, owner_pid=os.getpid())
        n = line.split("|")[1]
        self.store.sf, _ = agent_sessions.freeze_commit(
            self.store.sf, self.rid, nonce=n, pane=AGENT_PANE,
            pane_pid=STANDIN_PID)
        self.store.sf, line = agent_sessions.restore_begin(
            self.store.sf, self.rid, mode=mode, owner_pid=os.getpid())
        return line.split("|")[1]

    def _lease_for(self, nonce):
        return _FixedLease(nonce)

    def _rec(self):
        return {k: str(v) for k, v in vars(self.store.sf.by_id(self.rid)).items()}

    def _observed(self, **overrides):
        pane = dict(
            session="aitasks", window="agent-pick-1705", pane_id=AGENT_PANE,
            pane_pid=AGENT_PID, pane_dead=False, path=str(self.root),
            frozen=self.rid, standin_ready="", record=self.rid,
        )
        pane.update(overrides)
        return self._mirror(agent_freeze._Observed(**pane))

    def test_a_session_mismatch_aborts_and_restores_the_standin(self):
        """The hook's report IS the coordinator's return channel — obey it."""
        nonce = self._restoring()
        rec = self._rec()
        rec["last_error"] = f"{nonce}:session_mismatch"
        rec["op_nonce"] = nonce
        line = agent_freeze._reconcile_restoring(
            rec, self._observed(pane_pid=12345), _FixedLease(nonce), time.time())
        self.assertEqual(line, f"STANDIN:{self.rid}")
        self.assertEqual(self.rec().state, agent_sessions.STATE_FROZEN)
        self.assertIn("restore-abort", self.store.verbs())
        self.assertNotIn("restore-confirm", self.store.verbs(),
                         "a reported mismatch must NEVER be liveness-confirmed")

    def test_the_capture_survives_a_failed_restore(self):
        nonce = self._restoring()
        agent_sessions.ensure_capture_dir(self.rid)
        agent_freeze._reconcile_restoring(
            self._rec(), self._observed(pane_dead=True), _FixedLease(nonce), time.time())
        self.assertTrue(
            (Path(os.environ[agent_sessions.FROZEN_DIR_ENV]) / self.rid).exists(),
            "the capture is the only copy of the session being restored",
        )

    def test_the_viewer_still_in_the_pane_means_the_respawn_never_happened(self):
        nonce = self._restoring()
        line = agent_freeze._reconcile_restoring(
            self._rec(), self._observed(pane_pid=STANDIN_PID),
            _FixedLease(nonce), time.time())
        self.assertEqual(line, f"STANDIN:{self.rid}")
        self.assertEqual(self.rec().state, agent_sessions.STATE_FROZEN)

    def test_a_dead_pane_aborts_back_to_frozen(self):
        nonce = self._restoring()
        line = agent_freeze._reconcile_restoring(
            self._rec(), self._observed(pane_dead=True, pane_pid=999999),
            _FixedLease(nonce), time.time())
        self.assertEqual(line, f"STANDIN:{self.rid}")
        self.assertEqual(self.rec().state, agent_sessions.STATE_FROZEN)

    def test_a_gone_pane_aborts_with_the_gone_pane_pair(self):
        nonce = self._restoring()
        line = agent_freeze._reconcile_restoring(
            self._rec(), None, _FixedLease(nonce), time.time())
        self.assertEqual(line, f"STANDIN:{self.rid}|pane_gone")
        rec = self.rec()
        self.assertEqual(rec.state, agent_sessions.STATE_FROZEN)
        self.assertEqual(rec.pane_id, "")

    def test_the_replacement_is_confirmed_only_after_the_ack_grace(self):
        """The hook ack is stronger evidence, so do not race it."""
        nonce = self._restoring()
        self.store.sf, _ = agent_sessions.restore_launched(
            self.store.sf, self.rid, nonce=nonce, pane=AGENT_PANE,
            pane_pid=7777)
        rec = self._rec()
        observed = self._observed(pane_pid=7777)

        line = agent_freeze._reconcile_restoring(rec, observed,
                                                 _FixedLease(nonce), time.time())
        self.assertEqual(line, f"INDETERMINATE:{self.rid}|restoring_ack_grace")
        self.assertEqual(self.rec().state, agent_sessions.STATE_RESTORING)

        later = time.time() + agent_frozen_ops.restore_ack_grace() + 1
        line = agent_freeze._reconcile_restoring(rec, observed, _FixedLease(nonce), later)
        self.assertEqual(line, f"LIVE:{self.rid}|liveness")
        confirmed = self.rec()
        self.assertEqual(confirmed.state, agent_sessions.STATE_LIVE)
        self.assertEqual(confirmed.ack, "liveness")

    def test_a_liveness_confirm_KEEPS_the_captures(self):
        """`ack=liveness` is weaker evidence, so the only copy is retained."""
        nonce = self._restoring()
        agent_sessions.ensure_capture_dir(self.rid)
        self.store.sf, _ = agent_sessions.restore_launched(
            self.store.sf, self.rid, nonce=nonce, pane=AGENT_PANE,
            pane_pid=7777)
        agent_freeze._reconcile_restoring(
            self._rec(), self._observed(pane_pid=7777), _FixedLease(nonce),
            time.time() + agent_frozen_ops.restore_ack_grace() + 1)
        self.assertEqual(self.rec().ack, "liveness")
        self.assertTrue(
            (Path(os.environ[agent_sessions.FROZEN_DIR_ENV]) / self.rid).exists())

    # --- t2040: a resumed codex's open rollout, and the handover race ---------

    CODEX_SID = "11111111-2222-3333-4444-555555555555"

    def _codex_launched(self):
        """A codex record restoring in `resume` mode, its replacement launched
        as pid 7777, with a capture on disk. Returns the coordinator's nonce."""
        self.seed_record(session_id=self.CODEX_SID,
                         agent_string="codex/gpt5_6_terra")
        nonce = self._restoring()
        agent_sessions.ensure_capture_dir(self.rid)
        self.store.sf, _ = agent_sessions.restore_launched(
            self.store.sf, self.rid, nonce=nonce, pane=AGENT_PANE, pane_pid=7777)
        return nonce

    def _capture_exists(self) -> bool:
        return (Path(os.environ[agent_sessions.FROZEN_DIR_ENV]) / self.rid).exists()

    def _after_grace(self) -> float:
        return time.time() + agent_frozen_ops.restore_ack_grace() + 1

    def test_a_matching_rollout_is_a_verified_confirm(self):
        nonce = self._codex_launched()
        self.observe_codex(self.CODEX_SID)
        line = agent_freeze._reconcile_restoring(
            self._rec(), self._observed(pane_pid=7777), _FixedLease(nonce),
            self._after_grace())
        self.assertEqual(line, f"LIVE:{self.rid}|rollout")
        self.assertEqual((self.rec().state, self.rec().ack),
                         (agent_sessions.STATE_LIVE, "rollout"))
        self.assertFalse(self._capture_exists(), "verified: captures deleted")
        self.assertEqual(self.codex_probe_pids, [7777],
                         "the evidence is read off the LAUNCHED process")

    def test_a_mismatching_rollout_aborts_and_keeps_the_capture(self):
        nonce = self._codex_launched()
        self.observe_codex("99999999-2222-3333-4444-555555555555")
        line = agent_freeze._reconcile_restoring(
            self._rec(), self._observed(pane_pid=7777), _FixedLease(nonce),
            self._after_grace())
        self.assertEqual(line, f"STANDIN:{self.rid}")
        rec = self.rec()
        self.assertEqual(rec.state, agent_sessions.STATE_FROZEN)
        self.assertTrue(rec.last_error.endswith(":session_mismatch"))
        self.assertTrue(self._capture_exists())

    def test_no_rollout_evidence_still_liveness_confirms(self):
        """CONTROL. A codex record whose process shows nothing provable (no
        rollout yet, no /proc) is confirmed on liveness exactly as before."""
        for miss in (agent_sessions.MISS_NO_MATCH, agent_sessions.MISS_NO_PROCESS):
            with self.subTest(miss=miss):
                self.setUp()
                nonce = self._codex_launched()
                self.observe_miss(miss)
                line = agent_freeze._reconcile_restoring(
                    self._rec(), self._observed(pane_pid=7777),
                    _FixedLease(nonce), self._after_grace())
                self.assertEqual(line, f"LIVE:{self.rid}|liveness")
                self.assertTrue(self._capture_exists())

    def test_a_mismatch_landing_before_the_takeover_still_aborts(self):
        """THE HANDOVER RACE (t2040). Reconcile's `mismatch` comes from a read
        taken BEFORE `lease-take`. The replacement's hook persists one under the
        coordinator's nonce N1 after that read and before the takeover, and the
        takeover then mints N2. Reconcile must still abort and keep the capture,
        whether or not the process shows rollout evidence."""
        for evidence in ("miss", "match"):
            with self.subTest(evidence=evidence):
                self.setUp()
                n1 = self._codex_launched()
                record = self.rec()
                # The coordinator died: its lease is stale and its pid is gone.
                record.op_owner_pid = 2 ** 22 + 12345
                record.op_started_at = agent_sessions._iso(time.time() - 10_000)
                snapshot = self._rec()                 # the PRE-lease read: clean
                self.assertEqual(snapshot["last_error"], "")
                record.last_error = f"{n1}:session_mismatch"   # the late hook
                if evidence == "match":
                    self.observe_codex(self.CODEX_SID)
                else:
                    self.observe_miss(agent_sessions.MISS_NO_MATCH)
                line = agent_freeze._reconcile_restoring(
                    snapshot, self._observed(pane_pid=7777),
                    agent_freeze._Lease(self.rid), self._after_grace())
                self.assertEqual(line, f"STANDIN:{self.rid}")
                rec = self.rec()
                self.assertEqual(rec.state, agent_sessions.STATE_FROZEN)
                self.assertNotEqual(rec.ack, "liveness")
                self.assertNotEqual(rec.ack, "rollout")
                self.assertTrue(rec.last_error.endswith(":session_mismatch"))
                self.assertTrue(self._capture_exists(), "the only copy survives")
                self.assertIn("lease-take", self.store.verbs())

    # --- t2045: a recovered restore retires the stamp and the attempt mark ---

    def _abandoned_and_marked(self, *, stamp=None, mark=None):
        """A codex restore whose coordinator died after `restore-launched`.

        The pane carries what the coordinator left on it: the frozen stamp and
        a gone-pane attempt's mark, both derived from the coordinator's nonce
        N1 unless overridden. Returns ``(N1, pre-lease snapshot)``. The lease
        reconcile takes is a REAL `lease-take`, so its nonce N2 differs from
        N1 — a fix that derived the mark from the lease would miss it.
        """
        n1 = self._codex_launched()
        record = self.rec()
        record.op_owner_pid = 2 ** 22 + 12345
        record.op_started_at = agent_sessions._iso(time.time() - 10_000)
        pane = self.panes[AGENT_PANE]
        pane[agent_freeze.FROZEN_OPTION] = self.rid if stamp is None else stamp
        pane[agent_frozen_ops.RESTORE_ATTEMPT_OPTION] = (
            agent_frozen_ops.restore_attempt_value(self.rid, n1)
            if mark is None else mark)
        return n1, self._rec()

    def _recover(self, snapshot, observed):
        return agent_freeze._reconcile_restoring(
            snapshot, observed, agent_freeze._Lease(self.rid), self._after_grace())

    def _assert_marks_retired_and_refreezable(self, n1):
        pane = self.panes[AGENT_PANE]
        self.assertEqual(pane[agent_freeze.FROZEN_OPTION], "",
                         "a live record's pane must not keep its frozen stamp")
        self.assertEqual(pane[agent_frozen_ops.RESTORE_ATTEMPT_OPTION], "",
                         "the coordinator's attempt mark must be retired")
        self.assertNotEqual(self.rec().op_nonce, n1,
                            "precondition: the lease minted its own nonce")
        result = agent_freeze.freeze_pane(AGENT_PANE)
        self.assertNotIn("FREEZE_SKIPPED", result.line)
        self.assertTrue(result.ok, result.line)
        self.assertEqual(result.line, f"FROZEN:{self.rid}")

    def test_a_liveness_confirm_retires_the_stamp_and_attempt_mark(self):
        n1, snapshot = self._abandoned_and_marked()
        self.observe_miss(agent_sessions.MISS_NO_MATCH)
        line = self._recover(snapshot, self._observed(pane_pid=7777))
        self.assertEqual(line, f"LIVE:{self.rid}|liveness")
        self._assert_marks_retired_and_refreezable(n1)

    def test_a_rollout_confirm_retires_the_stamp_and_attempt_mark(self):
        n1, snapshot = self._abandoned_and_marked()
        self.observe_codex(self.CODEX_SID)
        line = self._recover(snapshot, self._observed(pane_pid=7777))
        self.assertEqual(line, f"LIVE:{self.rid}|rollout")
        self._assert_marks_retired_and_refreezable(n1)

    def test_a_confirm_keeps_another_records_stamp_and_mark(self):
        """NEGATIVE CONTROL. The clears are guarded, never unconditional: a pane
        whose marks name ANOTHER record (a recycled `%N`) keeps both."""
        other = "0badf00d"
        for evidence in ("miss", "match"):
            with self.subTest(evidence=evidence):
                self.setUp()
                _n1, snapshot = self._abandoned_and_marked(
                    stamp=other, mark=f"{other}:12345678")
                if evidence == "match":
                    self.observe_codex(self.CODEX_SID)
                else:
                    self.observe_miss(agent_sessions.MISS_NO_MATCH)
                observed = self._observed(pane_pid=7777, frozen=other)
                line = self._recover(snapshot, observed)
                self.assertTrue(line.startswith(f"LIVE:{self.rid}|"), line)
                pane = self.panes[AGENT_PANE]
                self.assertEqual(pane[agent_freeze.FROZEN_OPTION], other)
                self.assertEqual(pane[agent_frozen_ops.RESTORE_ATTEMPT_OPTION],
                                 f"{other}:12345678")

    def test_an_abort_keeps_the_stamp_for_the_standin(self):
        """CONTROL. Only a confirm retires the marks: an aborted restore goes
        back to `frozen`, and its stand-in pane must stay stamped."""
        n1, snapshot = self._abandoned_and_marked()
        self.observe_codex("99999999-2222-3333-4444-555555555555")
        line = self._recover(snapshot, self._observed(pane_pid=7777))
        self.assertEqual(line, f"STANDIN:{self.rid}")
        self.assertEqual(self.panes[AGENT_PANE][agent_freeze.FROZEN_OPTION],
                         self.rid)

    # --- t2066: an earlier failed pass replaced the coordinator's nonce -------

    OTHER_MARK = "0badf00d:12345678"

    def _replaced_by_a_failed_pass(self, *, mark=None):
        """The t2045 shape, then a reconcile pass that leased and failed.

        Built with the real machinery rather than by writing `op_nonce`: the
        failed pass takes a REAL `lease-take` (minting N_dead), its
        `restore-confirm` is refused by the store, and its owner then dies.
        Returns ``(N1, N_dead, pre-lease snapshot)`` of the NEXT pass.
        """
        n1, snapshot = self._abandoned_and_marked(mark=mark)
        self.store.fail_verbs["restore-confirm"] = 1
        line = self._recover(snapshot, self._observed(pane_pid=7777))
        self.assertTrue(line.startswith(f"RECONCILE_FAILED:{self.rid}|"), line)
        del self.store.fail_verbs["restore-confirm"]
        record = self.rec()
        record.op_owner_pid = 2 ** 22 + 12345
        record.op_started_at = agent_sessions._iso(time.time() - 10_000)
        snapshot = self._rec()
        n_dead = snapshot["op_nonce"]
        self.assertTrue(n_dead and n_dead != n1,
                        "precondition: the failed pass replaced the nonce")
        self.assertEqual(
            self.panes[AGENT_PANE][agent_frozen_ops.RESTORE_ATTEMPT_OPTION],
            agent_frozen_ops.restore_attempt_value(self.rid, n1)
            if mark is None else mark,
            "precondition: the failed pass left the mark in place")
        return n1, n_dead, snapshot

    def _observe_evidence(self, evidence):
        if evidence == "match":
            self.observe_codex(self.CODEX_SID)
        else:
            self.observe_miss(agent_sessions.MISS_NO_MATCH)

    def _after_the_read(self, mutate):
        """Run ``mutate(pane)`` right after the first `window_facts` read —
        a server restart landing between the recovery's read and its unset."""
        real = agent_frozen_ops.window_facts
        fired = []

        def wrapped(pane_id):
            facts = real(pane_id)
            if not fired:
                fired.append(pane_id)
                mutate(self.panes[AGENT_PANE])
            return facts
        self._patch(agent_frozen_ops, "window_facts", wrapped)
        return fired

    def test_a_replaced_nonce_still_retires_the_attempt_mark(self):
        for evidence, ack in (("miss", "liveness"), ("match", "rollout")):
            with self.subTest(evidence=evidence):
                self.setUp()
                n1, _n_dead, snapshot = self._replaced_by_a_failed_pass()
                self._observe_evidence(evidence)
                line = self._recover(snapshot, self._observed(pane_pid=7777))
                self.assertEqual(line, f"LIVE:{self.rid}|{ack}")
                self.assertEqual(agent_frozen_ops.find_restore_survivors(self.rid),
                                 [], "the tracked pane is not its own survivor")
                self._assert_marks_retired_and_refreezable(n1)

    def test_a_replaced_nonce_keeps_another_records_mark(self):
        """NEGATIVE CONTROL. The recovery clears only a mark that claims THIS
        record — another record's mark on the pane is that record's claim."""
        _n1, _n_dead, snapshot = self._replaced_by_a_failed_pass(
            mark=self.OTHER_MARK)
        self._observe_evidence("miss")
        line = self._recover(snapshot, self._observed(pane_pid=7777))
        self.assertEqual(line, f"LIVE:{self.rid}|liveness")
        self.assertEqual(
            self.panes[AGENT_PANE][agent_frozen_ops.RESTORE_ATTEMPT_OPTION],
            self.OTHER_MARK)

    def test_a_recycled_pane_pid_keeps_the_mark(self):
        """NEGATIVE CONTROL for the dispatch's pid half: the pane stops running
        `launch_pid` between the read and the unset, so its mark is kept."""
        n1, _n_dead, snapshot = self._replaced_by_a_failed_pass()
        self._observe_evidence("miss")
        fired = self._after_the_read(lambda pane: pane.update(pane_pid="31337"))
        line = self._recover(snapshot, self._observed(pane_pid=7777))
        self.assertEqual(line, f"LIVE:{self.rid}|liveness")
        self.assertEqual(fired, [AGENT_PANE], "precondition: the read happened")
        self.assertEqual(
            self.panes[AGENT_PANE][agent_frozen_ops.RESTORE_ATTEMPT_OPTION],
            agent_frozen_ops.restore_attempt_value(self.rid, n1))

    def test_a_mark_swapped_after_the_read_is_kept(self):
        """NEGATIVE CONTROL for the dispatch's mark half: a different mark
        arrives between the read and the unset, and survives it."""
        _n1, _n_dead, snapshot = self._replaced_by_a_failed_pass()
        self._observe_evidence("miss")
        option = agent_frozen_ops.RESTORE_ATTEMPT_OPTION
        fired = self._after_the_read(
            lambda pane: pane.update({option: self.OTHER_MARK}))
        line = self._recover(snapshot, self._observed(pane_pid=7777))
        self.assertEqual(line, f"LIVE:{self.rid}|liveness")
        self.assertEqual(fired, [AGENT_PANE], "precondition: the read happened")
        self.assertEqual(self.panes[AGENT_PANE][option], self.OTHER_MARK)

    # --- t2062: a retirement that did not take is reported, never clean ------

    def test_a_failed_clear_is_reported_not_clean(self):
        """`if-shell` answers 0 whatever its branch did; only the read-back
        tells. Each clear failing alone, and both, for both confirm kinds."""
        stamp = agent_freeze.FROZEN_OPTION
        mark = agent_frozen_ops.RESTORE_ATTEMPT_OPTION
        for evidence, ack in (("miss", "liveness"), ("match", "rollout")):
            for failing, left in (({stamp}, "stamp"), ({mark}, "mark"),
                                  ({stamp, mark}, "stamp,mark")):
                with self.subTest(evidence=evidence, left=left):
                    self.setUp()
                    _n1, snapshot = self._abandoned_and_marked()
                    self._observe_evidence(evidence)
                    self.tmux.unset_fail = set(failing)
                    line = self._recover(snapshot, self._observed(pane_pid=7777))
                    self.assertEqual(
                        line, f"LIVE:{self.rid}|{ack}|marks_retained:{left}")
                    self.assertEqual(self.rec().state, agent_sessions.STATE_LIVE,
                                     "the restore itself succeeded")

    def test_the_tasks_repro_reports_both_marks(self):
        """`set_option_ok = False` fails every write: both marks stay."""
        _n1, snapshot = self._abandoned_and_marked()
        self.observe_miss(agent_sessions.MISS_NO_MATCH)
        self.tmux.set_option_ok = False
        line = self._recover(snapshot, self._observed(pane_pid=7777))
        self.assertEqual(line,
                         f"LIVE:{self.rid}|liveness|marks_retained:stamp,mark")

    def test_a_failed_recovery_of_an_older_nonces_mark_is_reported(self):
        """The verdict is read AFTER the t2066 recovery, and counts ANY mark of
        this record: one the recovery failed to clear cannot read as clean."""
        for evidence, ack in (("miss", "liveness"), ("match", "rollout")):
            with self.subTest(evidence=evidence):
                self.setUp()
                _n1, _n_dead, snapshot = self._replaced_by_a_failed_pass()
                self._observe_evidence(evidence)
                self.tmux.unset_fail = {agent_frozen_ops.RESTORE_ATTEMPT_OPTION}
                line = self._recover(snapshot, self._observed(pane_pid=7777))
                self.assertEqual(line,
                                 f"LIVE:{self.rid}|{ack}|marks_retained:mark")
                self.assertEqual(
                    self.panes[AGENT_PANE][agent_freeze.FROZEN_OPTION], "",
                    "the stamp clear took; only the mark is reported")

    def test_reconcile_repairs_the_stamp_a_failed_retirement_left(self):
        """The task's repro, healed end to end by the REAL `reconcile()`."""
        _n1, snapshot = self._abandoned_and_marked()
        self.observe_miss(agent_sessions.MISS_NO_MATCH)
        self.tmux.set_option_ok = False
        self._recover(snapshot, self._observed(pane_pid=7777))
        self.tmux.set_option_ok = True
        self.assertEqual(agent_freeze.freeze_pane(AGENT_PANE).line,
                         f"FREEZE_SKIPPED:{self.rid}|already frozen",
                         "precondition: the stale stamp blocks a freeze")

        lines = self._reconcile_all()

        self.assertIn(f"REPAIRED:{self.rid}|stale_stamp", lines)
        self.assertEqual(self.panes[AGENT_PANE][agent_freeze.FROZEN_OPTION], "")
        self.assertEqual(agent_freeze.freeze_pane(AGENT_PANE).line,
                         f"FROZEN:{self.rid}")

    def test_an_unrecognised_pane_is_indeterminate_until_twice_the_grace(self):
        """`launch_pid == 0`: the respawn may be mid-flight."""
        nonce = self._restoring()
        rec = self._rec()
        observed = self._observed(pane_pid=424242)

        line = agent_freeze._reconcile_restoring(rec, observed,
                                                 _FixedLease(nonce), time.time())
        self.assertEqual(line, f"INDETERMINATE:{self.rid}|restoring")
        self.assertEqual(self.rec().state, agent_sessions.STATE_RESTORING,
                         "an indeterminate row must make NO transition")

        later = time.time() + 2 * agent_sessions.STALE_OP_GRACE_DEFAULT + 1
        line = agent_freeze._reconcile_restoring(rec, observed, _FixedLease(nonce), later)
        self.assertEqual(line, f"STANDIN:{self.rid}")
        self.assertEqual(self.rec().state, agent_sessions.STATE_FROZEN)


class LiveStampRepairTests(_FreezeTestCase):
    """Reconcile's one `live` row: the agent's own pane kept its stamp (t2062).

    The fixture's record is `live` with its agent (`AGENT_PID`) in `AGENT_PANE`;
    `_stale()` puts the record's stamp on that pane, the shape a retirement
    that did not take leaves behind.
    """

    def _stale(self):
        self.panes[AGENT_PANE][agent_freeze.FROZEN_OPTION] = self.rid

    def _stamp(self):
        return self.panes[AGENT_PANE][agent_freeze.FROZEN_OPTION]

    def test_a_stale_stamp_is_repaired(self):
        self._stale()
        lines = self._reconcile_all()
        self.assertEqual(lines, [f"REPAIRED:{self.rid}|stale_stamp", "PURGED:0"])
        self.assertEqual(self._stamp(), "")
        self.assertEqual(agent_freeze.freeze_pane(AGENT_PANE).line,
                         f"FROZEN:{self.rid}")

    def test_a_clear_that_did_not_take_is_reported(self):
        self._stale()
        self.tmux.unset_fail = {agent_freeze.FROZEN_OPTION}
        self.assertIn(f"RECONCILE_FAILED:{self.rid}|stale_stamp:retained",
                      self._reconcile_all())
        self.assertEqual(self._stamp(), self.rid)

    def test_an_unreadable_after_state_is_unverified_never_repaired(self):
        self._stale()
        self._patch(agent_frozen_ops, "window_facts", lambda pane_id: None)
        self.assertEqual(agent_freeze._repair_live_stamp(self.rid),
                         f"RECONCILE_FAILED:{self.rid}|stale_stamp:unverified")

    def _assert_untouched(self, expected_stamp):
        lines = self._reconcile_all()
        self.assertFalse([ln for ln in lines if ln.startswith("REPAIRED:")], lines)
        self.assertEqual([], self.tmux.calls_of("if-shell"),
                         "not even a guarded clear may be dispatched")
        self.assertEqual(self._stamp(), expected_stamp)

    # --- negative controls ---------------------------------------------------

    def test_a_mounted_standin_of_a_frozen_record_is_never_repaired(self):
        self.assertEqual(agent_freeze.freeze_pane(AGENT_PANE).line,
                         f"FROZEN:{self.rid}")
        self.assertEqual(self.panes[AGENT_PANE]["pane_pid"], str(STANDIN_PID))
        self.tmux.calls.clear()
        lines = self._reconcile_all()
        self.assertIn(f"KEEP:{self.rid}|frozen", lines)
        self.assertFalse([ln for ln in lines if ln.startswith("REPAIRED:")])
        self.assertEqual(self._stamp(), self.rid)

    def test_another_process_in_the_pane_is_never_repaired(self):
        """A viewer or stand-in runs another pid than the record's agent."""
        self._stale()
        self.panes[AGENT_PANE]["pane_pid"] = "9191"
        self._assert_untouched(self.rid)

    def test_a_dead_pane_is_never_repaired(self):
        self._stale()
        self.panes[AGENT_PANE]["pane_dead"] = "1"
        self._assert_untouched(self.rid)

    def test_another_records_stamp_is_never_repaired(self):
        self.panes[AGENT_PANE][agent_freeze.FROZEN_OPTION] = "0badf00d"
        self._assert_untouched("0badf00d")

    def test_a_healthy_live_record_costs_no_store_read(self):
        """t2041: only a record some pane is stamped with is ever shown."""
        lines = self._reconcile_all()
        self.assertEqual(lines, ["PURGED:0"])
        self.assertNotIn("show", self.store.verbs())

    # --- post-phase mitigation: transitional_states_never_repaired ----------

    def _assert_not_repaired_directly(self):
        self.assertEqual(agent_freeze._repair_live_stamp(self.rid), "")
        self.assertEqual([], self.tmux.calls_of("if-shell"))
        self.assertEqual(self._stamp(), self.rid)

    def test_an_in_flight_freeze_is_never_repaired(self):
        """`freezing` with its stamp on the agent's own pane and pid — the stale
        shape in every respect but the state."""
        self.store.sf, _ = agent_sessions.freeze_begin(
            self.store.sf, self.rid, capture_ansi="/a", capture_txt="/b",
            lines=1, owner_pid=os.getpid())
        self._stale()
        self._assert_not_repaired_directly()
        lines = self._reconcile_all()
        self.assertFalse([ln for ln in lines if ln.startswith("REPAIRED:")], lines)

    def test_an_in_flight_restore_is_never_repaired(self):
        self.store.sf, line = agent_sessions.freeze_begin(
            self.store.sf, self.rid, capture_ansi="/a", capture_txt="/b",
            lines=1, owner_pid=os.getpid())
        nonce = line.split("|")[1]
        self.store.sf, _ = agent_sessions.freeze_commit(
            self.store.sf, self.rid, nonce=nonce, pane=AGENT_PANE,
            pane_pid=STANDIN_PID)
        self.store.sf, line = agent_sessions.restore_begin(
            self.store.sf, self.rid, mode="resume", owner_pid=os.getpid())
        self.store.sf, _ = agent_sessions.restore_launched(
            self.store.sf, self.rid, nonce=line.split("|")[1], pane=AGENT_PANE,
            pane_pid=7777)
        self._stale()
        self.panes[AGENT_PANE]["pane_pid"] = "7777"
        self._assert_not_repaired_directly()

    def test_the_deciding_read_is_the_second_one(self):
        """A record that leaves `live` between the two reads — a freeze began
        — is not repaired: the read AFTER the stamp is the one that decides."""
        self._stale()
        real = agent_frozen_ops.store_show
        reads = []

        def show(record_id):
            rec = real(record_id)
            reads.append(record_id)
            if len(reads) == 2:
                rec = dict(rec, state=agent_sessions.STATE_FREEZING)
            return rec
        self._patch(agent_frozen_ops, "store_show", show)
        self._assert_not_repaired_directly()
        self.assertEqual(len(reads), 2, "precondition: both reads happened")

    # --- the race the pid guard closes ----------------------------------------

    def _overlap(self):
        """Repair A reads the stale shape; at its deciding read, repair B runs
        to completion and the agent is frozen again (stand-in up, stamp back,
        record `frozen`); A then carries on with the `live` read it took.
        Returns ``(A's line, B's line)``."""
        self._stale()
        real = agent_frozen_ops.store_show
        state = {"inside": False, "reads": 0, "b": None}

        def show(record_id):
            if state["inside"]:
                return real(record_id)
            state["reads"] += 1
            rec = real(record_id)
            if state["reads"] == 2:
                state["inside"] = True
                state["b"] = agent_freeze._repair_live_stamp(record_id)
                frozen = agent_freeze.freeze_pane(AGENT_PANE)
                self.assertEqual(frozen.line, f"FROZEN:{self.rid}",
                                 "precondition: the new freeze completed")
                state["inside"] = False
            return rec
        self._patch(agent_frozen_ops, "store_show", show)
        line_a = agent_freeze._repair_live_stamp(self.rid)
        return line_a, state["b"]

    def test_two_repairs_overlapping_a_completed_freeze_keep_the_new_stamp(self):
        line_a, line_b = self._overlap()
        self.assertEqual(line_b, f"REPAIRED:{self.rid}|stale_stamp")
        self.assertEqual(line_a, "", "the pane is not this agent's any more")
        self.assertEqual(self.panes[AGENT_PANE]["pane_pid"], str(STANDIN_PID))
        self.assertEqual(self._stamp(), self.rid,
                         "the re-frozen stand-in must keep its stamp")
        self.assertEqual(self.rec().state, agent_sessions.STATE_FROZEN)

    def test_mutant_control_an_id_only_clear_strips_the_new_stamp(self):
        """The same interleaving with the pid guard dropped reproduces the bug:
        proof the test above would catch its removal."""
        real = agent_frozen_ops.clear_stamp_if
        self._patch(agent_frozen_ops, "clear_stamp_if",
                    lambda pane_id, record_id, pane_pid=0: real(pane_id, record_id))
        self._overlap()
        self.assertEqual(self.rec().state, agent_sessions.STATE_FROZEN)
        self.assertEqual(self._stamp(), "",
                         "an id-only clear strips the re-frozen stand-in's stamp")


class ReconcileEnumerationTests(_FreezeTestCase):
    """The fail-closed observation rule (step 5).

    A `ROOT` row is an ASSERTION OF COVERAGE. `purge`'s `dead_window` rule drops
    every `live` record whose root is present but whose window is not, so a
    `ROOT` row for a root that was never successfully enumerated destroys other
    projects' records. These cases pin the rule that makes that unreachable.
    """

    def _read(self, path):
        return Path(path).read_text().splitlines()

    def test_a_failed_enumeration_suppresses_the_ROOT_row(self):
        path = agent_freeze._write_observation(
            {"/p/a": True, "/p/b": False},
            {"/p/a": [agent_freeze._Observed(
                "s", "agent-pick-1", "%1", 10, False, "/p/a", "", "", "")]},
        )
        self.addCleanup(os.unlink, path)
        rows = self._read(path)
        self.assertIn("ROOT\t/p/a", rows)
        self.assertNotIn("ROOT\t/p/b", rows,
                         "an unenumerated root must never be presented as "
                         "covered — purge would drop its live records")
        self.assertIn("INCOMPLETE", rows)

    def test_a_fully_enumerated_run_writes_no_INCOMPLETE(self):
        path = agent_freeze._write_observation(
            {"/p/a": True},
            {"/p/a": [agent_freeze._Observed(
                "s", "agent-pick-1", "%1", 10, False, "/p/a", "", "", "")]},
        )
        self.addCleanup(os.unlink, path)
        rows = self._read(path)
        self.assertNotIn("INCOMPLETE", rows)
        self.assertIn("WINDOW\t/p/a\tagent-pick-1", rows)
        self.assertIn("PANE\t/p/a\tagent-pick-1\t%1\t10\t0", rows)

    def test_pane_rows_carry_the_dead_flag(self):
        path = agent_freeze._write_observation(
            {"/p/a": True},
            {"/p/a": [agent_freeze._Observed(
                "s", "agent-pick-1", "%1", 10, True, "/p/a", "", "", "")]},
        )
        self.addCleanup(os.unlink, path)
        self.assertIn("PANE\t/p/a\tagent-pick-1\t%1\t10\t1", self._read(path))

    def test_a_root_covered_by_two_sessions_needs_BOTH_to_succeed(self):
        """`and` never upgrades a prior failure — the same fail-closed rule."""
        roots = {}
        for ok in (True, False):
            roots["/p/a"] = roots.get("/p/a", True) and ok
        self.assertFalse(roots["/p/a"])

    def test_the_enumeration_pass_is_explicitly_targeted(self):
        """`-t` is load-bearing: untargeted `list-panes -s` means the CURRENT
        session, and reconcile runs detached where that is arbitrary."""
        agent_freeze._enumerate_session("aitasks")
        call = self.tmux.calls_of("list-panes")[-1]
        self.assertIn("-t", call)
        self.assertEqual(call[call.index("-t") + 1], "=aitasks:",
                         "the target must be the exact whole-session form")

    def test_a_stamped_dead_pane_with_an_empty_pid_is_observed(self):
        """Real tmux renders a dead pane's `#{pane_pid}` EMPTY (3.8). A
        FROZEN-STAMPED dead row is the exited viewer reconcile exists to
        respawn, so it is observed with pid 0. An UNSTAMPED dead row and a LIVE
        row with an unparseable pid are still skipped, as before (t2462_1)."""
        class _Rows(_FakeTmux):
            def run(self, args, timeout=None):
                self.calls.append(list(args))
                return 0, ("aitasks\tw\t%1\t\t1\t/p\t7f3a2c1d\t\t\n"
                           "aitasks\tw\t%2\t\t0\t/p\t\t\t\n"
                           "aitasks\tw\t%3\t\t1\t/p\t\t\t\n")

        self._install(_Rows(self.panes), self.store)
        ok, panes = agent_freeze._enumerate_session("aitasks")
        self.assertTrue(ok)
        self.assertEqual([("%1", 0, True, "7f3a2c1d")],
                         [(p.pane_id, p.pane_pid, p.pane_dead, p.frozen)
                          for p in panes])

    def test_an_agent_dead_before_its_stamp_still_commits_the_gone_pair(self):
        """Enumeration → reconcile: a `freezing` record whose agent died
        (dead, UNSTAMPED, pid rendered empty) before the freeze stamped it.
        The row reads as gone, so the abandoned freeze is committed with the
        gone-pane pair instead of staying INDETERMINATE forever (t2462_1)."""
        self.store.sf, _ = agent_sessions.freeze_begin(
            self.store.sf, self.rid, capture_ansi="/a", capture_txt="/b",
            lines=1, owner_pid=2 ** 22 + 12345)
        rec = self.store.sf.by_id(self.rid)
        rec.op_started_at = agent_sessions._iso(time.time() - 10_000)
        self.panes[AGENT_PANE].update(pane_dead="1", pane_pid="")
        self.panes[AGENT_PANE][agent_freeze.FROZEN_OPTION] = ""
        lines = self._reconcile_all()
        self.assertIn(f"FROZEN:{self.rid}|pane_gone", lines)
        self.assertEqual(("frozen", ""), (self.rec().state, self.rec().pane_id))
        self.assertIn(AGENT_PANE, self.tmux.panes, "nothing was killed")

    def test_a_failed_enumeration_reports_not_ok_and_no_panes(self):
        class _Failing(_FakeTmux):
            def run(self, args, timeout=None):
                self.calls.append(list(args))
                if args and args[0] == "list-panes":
                    return 1, ""
                return super().run(args, timeout)

        self._install(_Failing(self.panes), self.store)
        ok, panes = agent_freeze._enumerate_session("aitasks")
        self.assertFalse(ok)
        self.assertEqual(panes, [])


class FreezeAllSelectionTests(_FreezeTestCase):
    """Freeze-All must never act on a helper pane.

    `classify_pane` reads only the WINDOW NAME, so a companion minimonitor in an
    `agent-*` window classifies as AGENT. Selecting on the category alone would
    respawn every companion the freeze design exists to preserve. The live suite
    owns the tmux-level proof; this pins that the selection goes through
    `discover_panes()` at all.
    """

    def test_selection_uses_the_discovery_contract(self):
        seen = {}

        class _Monitor:
            def __init__(self, session, **kw):
                seen["session"] = session
                seen["kw"] = kw

            def discover_panes(self):
                seen["called"] = True
                return []

        prev = agent_freeze.TmuxMonitor
        agent_freeze.TmuxMonitor = _Monitor
        self.addCleanup(setattr, agent_freeze, "TmuxMonitor", prev)
        agent_freeze._agent_panes_for("aitasks")
        self.assertTrue(seen.get("called"),
                        "Freeze-All must call discover_panes(), never "
                        "list-panes + classify_pane")
        self.assertEqual(seen["session"], "aitasks")

    def test_already_frozen_and_non_agent_panes_are_skipped(self):
        from monitor.monitor_core import PaneCategory, TmuxPaneInfo

        def info(pane_id, category, frozen=""):
            return TmuxPaneInfo(
                window_index="1", window_name="agent-pick-1705", pane_index="0",
                pane_id=pane_id, pane_pid=1, current_command="node", width=80,
                height=24, category=category, session_name="aitasks",
                frozen_record=frozen,
            )

        panes = [
            info("%1", PaneCategory.AGENT),
            info("%2", PaneCategory.AGENT, frozen="deadbeef"),
            info("%3", PaneCategory.TUI),
        ]
        frozen_panes = []
        self.addCleanup(setattr, agent_freeze, "freeze_pane",
                        agent_freeze.freeze_pane)
        self.addCleanup(setattr, agent_freeze, "_agent_panes_for",
                        agent_freeze._agent_panes_for)
        self.addCleanup(setattr, agent_freeze, "discover_aitasks_sessions",
                        agent_freeze.discover_aitasks_sessions)

        class _Session:
            session = "aitasks"
            project_root = Path("/p")

        agent_freeze.discover_aitasks_sessions = lambda **kw: [_Session()]
        agent_freeze._agent_panes_for = lambda s: panes
        agent_freeze.freeze_pane = lambda pane_id, **kw: (
            frozen_panes.append(pane_id)
            or FakeResult(pane_id)
        )

        class FakeResult:
            def __init__(self, pane_id):
                self.ok = True
                self.line = f"FROZEN:{pane_id}"
                self.record_id = pane_id
                self.stage = "commit"

        agent_freeze.freeze_all()
        self.assertEqual(frozen_panes, ["%1"],
                         "only the live, unfrozen AGENT pane may be frozen")


class DropVerbTests(_FreezeTestCase):
    """`drop` — the one irreversible thing the frozen-agent engine does.

    It deletes the record AND its capture files (the only copy of that agent's
    output) and kills a pane, so every assertion here is about what survives a
    partial failure, not just about the happy path.
    """

    def _freeze(self) -> None:
        """Get the record to `frozen` with a live stand-in pane."""
        result = agent_freeze.freeze_pane(AGENT_PANE)
        self.assertTrue(result.ok, result.line)

    def _capture_dir(self):
        return agent_sessions.capture_dir(self.rid)

    # -- happy path ---------------------------------------------------------

    def test_kill_precedes_the_store_delete(self):
        """Order is the design: nothing irreversible until the pane is gone."""
        self._freeze()
        self.assertTrue(self._capture_dir().exists())
        self.store.calls.clear()
        self.tmux.calls.clear()

        line = agent_freeze.drop_record(self.rid)
        self.assertEqual(line, f"DROPPED:{self.rid}")

        verbs = self.store.verbs()
        self.assertIn("lease-take", verbs)
        self.assertIn("drop", verbs)
        kill_at = next(i for i, c in enumerate(self.tmux.calls)
                       if c and c[0] in ("kill-pane", "kill-window"))
        # The kill was issued, the pane is gone, and only then the store wrote.
        self.assertGreaterEqual(kill_at, 0)
        self.assertNotIn(AGENT_PANE, self.tmux.panes)
        self.assertIsNone(self.store.sf.by_id(self.rid))
        self.assertFalse(self._capture_dir().exists())

    def test_drop_call_sequence_is_pinned(self):
        """drop's FULL ordered tmux + store + harvest sequence (t2462_1).

        Pinned before `_standin_preflight` / `other_real_agents` were factored
        out of `drop_record`, so the extraction is provably a no-op for drop: a
        reorder that weakened a recovery guarantee would change this log.
        """
        self._freeze()
        log: list[str] = []
        tmux_run, store_call = self.tmux.run, self.store.__call__

        def _tmux(args, timeout=None):
            tag = args[0] + (" -a" if "-a" in args else "")
            if args[0] == "if-shell":
                tag += " " + args[-1].split()[0]
            log.append("tmux " + tag)
            return tmux_run(args, timeout)

        def _store(*argv, timeout=20.0):
            log.append("store " + argv[0])
            return store_call(*argv, timeout=timeout)

        self.tmux.run = _tmux
        self._install(self.tmux, _store)
        harvest = agent_freeze._harvest_record

        def _harvest(record_id, timeout):
            log.append("harvest")
            return harvest(record_id, timeout)

        self._patch(agent_freeze, "_harvest_record", _harvest)

        self.assertEqual(agent_freeze.drop_record(self.rid),
                         f"DROPPED:{self.rid}")
        self.assertEqual([
            "store lease-take",
            "harvest",
            "store show",
            "tmux list-panes -a",        # restore-survivor scan
            "tmux display-message",      # probe_pane
            "tmux <keepalive-start>",    # 1b. held before anything is killed (t2495)
            "tmux display-message",      # kill_if_stamped pre-read
            "tmux if-shell kill-pane",   # the one guarded dispatch — pane only
            "tmux kill-pane",            # ... its branch, as the server runs it
            "tmux display-message",      # kill_if_stamped after-read
            "tmux display-message",      # 2a. strict verification (t2495)
            "tmux list-panes -a",        # bound-helper sweep
            "store drop",
            "tmux <keepalive-stop>",     # LAST: stopping it may end the server
        ], log)

    def test_the_kill_is_one_stamp_conditional_dispatch(self):
        """The stamp check and the kill must not be two tmux calls (t1783)."""
        self._freeze()
        pane_id = self.store.sf.by_id(self.rid).pane_id
        self.tmux.calls.clear()
        self.assertEqual(agent_freeze.drop_record(self.rid),
                         f"DROPPED:{self.rid}")
        dispatches = self.tmux.calls_of("if-shell")
        self.assertEqual(1, len(dispatches))
        self.assertEqual(
            ["if-shell", "-F", "-t", pane_id,
             f"#{{==:#{{{agent_freeze.FROZEN_OPTION}}},{self.rid}}}",
             f"kill-pane -t {pane_id}"],
            dispatches[0])
        first_destructive = next(
            c for c in self.tmux.calls
            if c and c[0] in ("kill-pane", "kill-window", "if-shell"))
        self.assertEqual("if-shell", first_destructive[0],
                         "no kill may be issued outside the guarded branch")

    def test_the_store_delete_carries_the_claimed_nonce(self):
        """`drop` is a LEASED verb now — an unguarded call could race."""
        self._freeze()
        self.store.calls.clear()
        agent_freeze.drop_record(self.rid)
        drop_call = next(c for c in self.store.calls if c[0] == "drop")
        self.assertIn("--nonce", drop_call)
        lease_call = next(c for c in self.store.calls if c[0] == "lease-take")
        self.assertIn("--owner-pid", lease_call)

    # -- preflight: the record's pane_id is durable, not authoritative -------

    def test_a_record_with_no_pane_skips_the_kill(self):
        self._freeze()
        self.store.sf.by_id(self.rid).pane_id = ""
        self.tmux.calls.clear()
        self.assertEqual(agent_freeze.drop_record(self.rid),
                         f"DROPPED:{self.rid}")
        self.assertEqual(self.tmux.calls_of("kill-pane"), [])
        self.assertEqual(self.tmux.calls_of("kill-window"), [])

    def test_a_stale_NONEMPTY_pane_id_still_drops(self):
        """The post-server-restart record — and the one users most want gone.

        `_reconcile_frozen` returns `KEEP:<id>|pane_gone` and writes NOTHING, so
        a retained frozen record keeps naming a `%N` that no longer exists.
        Treating that as a kill failure would make exactly these records
        undroppable.
        """
        self._freeze()
        self.assertNotEqual(self.store.sf.by_id(self.rid).pane_id, "")
        self.tmux.panes.clear()                 # the tmux server restarted
        self.tmux.calls.clear()
        self.assertEqual(agent_freeze.drop_record(self.rid),
                         f"DROPPED:{self.rid}")
        self.assertEqual(self.tmux.calls_of("kill-pane"), [])
        self.assertIsNone(self.store.sf.by_id(self.rid))

    def test_a_recycled_pane_id_is_never_killed(self):
        """Options die with the pane, so the stamp is the identity join (§B)."""
        self._freeze()
        pane_id = self.store.sf.by_id(self.rid).pane_id
        # Somebody else's pane now holds that id.
        self.tmux.panes[pane_id][agent_freeze.FROZEN_OPTION] = "deadbeef"
        self.tmux.calls.clear()
        line = agent_freeze.drop_record(self.rid)
        self.assertEqual(line, f"DROPPED:{self.rid}")
        self.assertEqual(self.tmux.calls_of("kill-pane"), [],
                         "a recycled pane must never be killed")
        self.assertEqual(self.tmux.calls_of("kill-window"), [])
        self.assertIn(pane_id, self.tmux.panes, "the other pane survived")

    # -- fail-closed --------------------------------------------------------

    def test_a_failed_kill_changes_nothing(self):
        """THE pin for the whole protocol: no kill, no delete."""
        self._freeze()
        self.tmux.kill_ok = False
        line = agent_freeze.drop_record(self.rid)
        self.assertEqual(
            line, f"DROP_FAILED:{self.rid}|kill:pane not verified gone (kill-failed)")
        self.assertIsNotNone(self.store.sf.by_id(self.rid))
        self.assertTrue(self._capture_dir().exists())
        # …and the pane keeps every stamp, because nothing was unset.
        self.assertEqual(self.tmux.panes[AGENT_PANE][agent_freeze.FROZEN_OPTION],
                         self.rid)

    def test_an_injected_store_failure_keeps_the_record_and_capture(self):
        self._freeze()
        os.environ["AITASKS_DROP_FAIL_AT"] = "store"
        line = agent_freeze.drop_record(self.rid)
        self.assertEqual(line, f"DROP_FAILED:{self.rid}|store")
        self.assertIsNotNone(self.store.sf.by_id(self.rid))
        self.assertTrue(self._capture_dir().exists())

    def test_every_abort_path_releases_the_claim(self):
        """A leaked claim would block a retry for the whole 60s grace."""
        self._freeze()
        os.environ["AITASKS_DROP_FAIL_AT"] = "store"
        agent_freeze.drop_record(self.rid)
        self.assertEqual(self.store.sf.by_id(self.rid).op_nonce, "",
                         "the lease must be released on the abort path")
        # …so the retry converges immediately.
        os.environ.pop("AITASKS_DROP_FAIL_AT")
        self.assertEqual(agent_freeze.drop_record(self.rid),
                         f"DROPPED:{self.rid}")

    def test_an_unreachable_tmux_aborts_instead_of_assuming_the_pane_is_gone(self):
        """"cannot ask" is NOT "already gone" — the V9 hole in disguise.

        If tmux is unreachable and the coordinator concluded the stand-in had
        gone, it would skip the kill and delete the record and its only capture
        while a live stamped viewer still sat in that pane. `reconcile` iterates
        RECORDS, so nothing would ever repair it.
        """
        self._freeze()

        real_run = agent_frozen_ops._TMUX.run

        def unreachable(args, timeout=None):
            if args and args[0] == "display-message":
                return -1, ""           # TmuxClient's FileNotFoundError/timeout
            return real_run(args, timeout)

        agent_frozen_ops._TMUX.run = unreachable
        self.addCleanup(setattr, agent_frozen_ops._TMUX, "run", real_run)

        line = agent_freeze.drop_record(self.rid)
        self.assertEqual(line,
                         f"DROP_FAILED:{self.rid}|preflight:tmux unreachable")
        self.assertIsNotNone(self.store.sf.by_id(self.rid))
        self.assertTrue(self._capture_dir().exists())
        self.assertEqual(self.tmux.calls_of("kill-pane"), [])
        self.assertEqual(self.tmux.calls_of("kill-window"), [])

    def test_a_pane_recycled_between_preflight_and_kill_is_not_killed(self):
        """The t1773 race, on the kill side (t1783).

        Pane ids are monotonic within a tmux server, but a RESTARTED server
        renumbers from %0, so between the preflight probe and the kill the
        recorded `%N` can come back holding an unrelated live agent. The fake
        below models exactly that: on the FIRST destructive call it sees it
        flips the pane's stamp to a stranger's and its server pid to a new one
        — after the preflight said "ours", before the verb can act.

        Against the two-call shape this test FAILS: the bare `kill-*` lands on
        the stranger. The stamp check and the kill must travel as one dispatch.
        """
        self._freeze()
        pane_id = self.store.sf.by_id(self.rid).pane_id
        real_run = agent_frozen_ops._TMUX.run
        flipped: list[str] = []

        def restarting_run(args, timeout=None):
            if (args and args[0] in ("kill-pane", "kill-window", "if-shell")
                    and not flipped):
                flipped.append(args[0])
                self.tmux.panes[pane_id][agent_freeze.FROZEN_OPTION] = "deadbeef"
                self.tmux.server_pid = "424242"
            return real_run(args, timeout)

        agent_frozen_ops._TMUX.run = restarting_run
        self.addCleanup(setattr, agent_frozen_ops._TMUX, "run", real_run)

        line = agent_freeze.drop_record(self.rid)
        self.assertEqual(flipped, ["if-shell"],
                         "the first destructive call must be the guarded "
                         "dispatch, never a bare kill")
        self.assertTrue(line.startswith(f"DROP_FAILED:{self.rid}|kill:"), line)
        self.assertIn("server-restarted", line)
        self.assertIsNotNone(self.store.sf.by_id(self.rid))
        self.assertTrue(self._capture_dir().exists())
        self.assertIn(pane_id, self.tmux.panes, "the stranger's pane survived")
        self.assertEqual(self.tmux.panes[pane_id][agent_freeze.FROZEN_OPTION],
                         "deadbeef", "and was never unstamped")
        self.assertEqual(self.tmux.calls_of("kill-pane"), [])
        self.assertEqual(self.tmux.calls_of("kill-window"), [])

    def test_no_targeted_listing_decides_the_kill(self):
        """No sibling count picks the verb any more (t2495): always kill-pane.

        A failing targeted listing therefore changes nothing — and drop issues
        none (the two `-a` scans are the survivor guard and the helper sweep).
        """
        self._freeze()
        self.tmux.list_panes_ok = False
        self.tmux.calls.clear()
        self.assertEqual(agent_freeze.drop_record(self.rid),
                         f"DROPPED:{self.rid}")
        self.assertEqual(len(self.tmux.calls_of("kill-pane")), 1)
        self.assertEqual(self.tmux.calls_of("kill-window"), [])
        self.assertEqual([c for c in self.tmux.calls_of("list-panes")
                          if "-a" not in c], [])

    def test_an_injected_verify_failure_keeps_everything(self):
        self._freeze()
        os.environ["AITASKS_DROP_FAIL_AT"] = "verify"
        line = agent_freeze.drop_record(self.rid)
        self.assertEqual(line, f"DROP_FAILED:{self.rid}|verify")
        self.assertIsNotNone(self.store.sf.by_id(self.rid))
        self.assertTrue(self._capture_dir().exists())

    # -- restore survivors (t1875) ------------------------------------------

    MARK_OPTION = "@aitask_restore_attempt"

    def _survivor(self, pane_id="%7", *, mark=None, window="agent-pick-1705",
                  stamp=None, ready=""):
        self.panes[pane_id] = {
            "session_name": "aitasks", "window_name": window,
            "pane_id": pane_id, "pane_pid": "7777", "pane_dead": "0",
            "pane_current_path": str(self.root),
            agent_freeze.FROZEN_OPTION: self.rid if stamp is None else stamp,
            agent_freeze.STANDIN_READY_OPTION: ready,
            self.MARK_OPTION: f"{self.rid}:deadbeef" if mark is None else mark,
        }
        return pane_id

    def _assert_refused_and_kept(self, line, pane_id):
        self.assertEqual(
            f"DROP_REFUSED:{self.rid}|restore_survivor:aitasks:"
            f"{self.panes[pane_id]['window_name']}|pane:{pane_id}", line)
        self.assertNotIn("drop", self.store.verbs(), "the record must survive")
        self.assertIsNotNone(self.store.sf.by_id(self.rid))
        self.assertTrue(self._capture_dir().exists(), "and its capture")
        self.assertEqual([], self.tmux.calls_of("kill-pane")
                         + self.tmux.calls_of("kill-window"))
        self.assertEqual([], [c for c in self.tmux.calls_of("if-shell")
                              if "kill" in c[-1]], "no kill of any kind")
        self.assertIn(pane_id, self.panes, "the running agent is untouched")
        self.assertIn("lease-release", self.store.verbs(), "the claim is given back")

    def test_a_survivor_in_another_pane_blocks_the_delete(self):
        """The ordinary crash shape: the viewer is gone, the agent runs elsewhere.
        Without the scan drop kills nothing and then deletes the record — leaving
        a running agent with no record at all."""
        self._freeze()
        self.panes.pop(AGENT_PANE)                  # the viewer died with its window
        s = self._survivor()
        self.store.calls.clear()
        self.tmux.calls.clear()
        self._assert_refused_and_kept(agent_freeze.drop_record(self.rid), s)

    def test_a_name_only_survivor_blocks_the_delete(self):
        self._freeze()
        self.panes.pop(AGENT_PANE)
        s = self._survivor(mark="", stamp="",
                           window=f"aitask-restore-{self.rid}-deadbeef")
        self.store.calls.clear()
        self.tmux.calls.clear()
        self._assert_refused_and_kept(agent_freeze.drop_record(self.rid), s)

    def test_an_equal_id_survivor_is_never_killed(self):
        """The recorded `%N` is a survivor: stamped like the stand-in, marked,
        no ready mark. The stamp-guarded kill would close a running agent."""
        self._freeze()
        self.panes[AGENT_PANE][self.MARK_OPTION] = f"{self.rid}:deadbeef"
        self.panes[AGENT_PANE][agent_freeze.STANDIN_READY_OPTION] = ""
        self.store.calls.clear()
        self.tmux.calls.clear()
        self._assert_refused_and_kept(agent_freeze.drop_record(self.rid), AGENT_PANE)

    def test_a_settled_viewer_with_a_stale_mark_is_still_dropped(self):
        self._freeze()
        self.panes[AGENT_PANE][self.MARK_OPTION] = f"{self.rid}:deadbeef"
        self.panes[AGENT_PANE][agent_freeze.STANDIN_READY_OPTION] = self.rid
        self.assertEqual(f"DROPPED:{self.rid}", agent_freeze.drop_record(self.rid))

    def test_another_records_survivor_does_not_block(self):
        self._freeze()
        self._survivor(mark="0badf00d:deadbeef", stamp="0badf00d")
        self.assertEqual(f"DROPPED:{self.rid}", agent_freeze.drop_record(self.rid))

    def test_an_unreadable_survivor_scan_fails_closed(self):
        self._freeze()
        self.tmux.list_panes_all_ok = False
        self.store.calls.clear()
        line = agent_freeze.drop_record(self.rid)
        self.assertEqual(f"DROP_FAILED:{self.rid}|preflight:tmux unreachable", line)
        self.assertNotIn("drop", self.store.verbs())
        self.assertTrue(self._capture_dir().exists())

    # -- concurrency --------------------------------------------------------

    def test_an_in_flight_restore_is_refused_before_anything_is_killed(self):
        self._freeze()
        self.store.sf, _ = agent_sessions.restore_begin(
            self.store.sf, self.rid, mode="resume", owner_pid=os.getpid())
        self.tmux.calls.clear()
        line = agent_freeze.drop_record(self.rid)
        self.assertEqual(line, f"DROP_REFUSED:{self.rid}|in_flight")
        self.assertEqual(self.tmux.calls_of("kill-pane"), [],
                         "a refused drop must kill nothing")
        self.assertIsNotNone(self.store.sf.by_id(self.rid))
        self.assertTrue(self._capture_dir().exists())

    def test_a_restore_cannot_squeeze_in_between_the_probe_and_the_kill(self):
        """The interleaving that used to kill a freshly RESTORED agent.

        `drop_record` probes the pane, then kills it. Before `restore_begin`
        respected the lease, a restore landing in that window respawned a
        replacement AGENT into the same pane (`@aitask_frozen` is retained
        across a restore, so the probe's identity check still matched) — and the
        drop then killed it. Reporting `DROP_ABORTED` afterwards does not undo
        that: the user asked to drop a stand-in and lost a live agent.

        Now the claim PREVENTS the restore, so the interleaving cannot occur.
        """
        self._freeze()
        attempted: list[str] = []
        real_run = agent_frozen_ops._TMUX.run

        def racing_run(args, timeout=None):
            # Fire the restore in the exact gap: after the identity probe,
            # before the kill is issued.
            if args and args[0] in ("kill-pane", "kill-window"):
                try:
                    agent_sessions.restore_begin(
                        self.store.sf, self.rid, mode="resume",
                        owner_pid=os.getpid(), pid_alive=lambda pid: True)
                    attempted.append("started")
                except agent_sessions.LeaseHeld:
                    attempted.append("refused")
            return real_run(args, timeout)

        agent_frozen_ops._TMUX.run = racing_run
        self.addCleanup(setattr, agent_frozen_ops._TMUX, "run", real_run)

        line = agent_freeze.drop_record(self.rid)
        self.assertEqual(attempted, ["refused"],
                         "a restore must not be able to start inside the "
                         "drop's kill window")
        self.assertEqual(line, f"DROPPED:{self.rid}")
        self.assertEqual(self.store.sf.by_id(self.rid), None)

    def test_a_stale_lease_with_a_dead_owner_is_droppable(self):
        """Otherwise a crashed coordinator makes a record undroppable forever."""
        self._freeze()
        self.store.sf, _ = agent_sessions.restore_begin(
            self.store.sf, self.rid, mode="resume", owner_pid=_reaped_pid(),
            now=time.time() - 10_000,
        )
        self.assertEqual(agent_freeze.drop_record(self.rid),
                         f"DROPPED:{self.rid}")

    def test_the_ABA_race_is_refused(self):
        """The case a `(state, op_nonce)` comparison would have ACCEPTED.

        `standin_respawned` from `aborting` sets the state back to `frozen` AND
        clears the lease, so a full restore→abort→recovery cycle restores the
        identical pair — while registering a NEWLY respawned stand-in viewer.
        A value comparison would delete the record and capture out from under
        that viewer; a nonce cannot recur, so it fails closed.
        """
        self._freeze()
        before = (self.store.sf.by_id(self.rid).state,
                  self.store.sf.by_id(self.rid).op_nonce)

        # Claim it exactly as `drop_record` does, then CRASH: age the claim and
        # kill its owner so it becomes stale. That is the only route left to an
        # ABA cycle now that `restore_begin` refuses a live lease — and it is a
        # real one, because a crashed coordinator must never make a record
        # permanently un-restorable.
        lease = agent_freeze._Lease(self.rid)
        nonce = lease()
        rec = self.store.sf.by_id(self.rid)
        rec.op_started_at = agent_sessions._iso(time.time() - 10_000)
        rec.op_owner_pid = _reaped_pid()

        self.store.sf, line = agent_sessions.restore_begin(
            self.store.sf, self.rid, mode="resume", owner_pid=os.getpid())
        restore_nonce = line.split("|")[1]
        self.store.sf, _ = agent_sessions.restore_abort(
            self.store.sf, self.rid, nonce=restore_nonce)
        self.store.sf, _ = agent_sessions.standin_respawned(
            self.store.sf, self.rid, nonce=restore_nonce,
            pane=AGENT_PANE, pane_pid=STANDIN_PID)

        after = (self.store.sf.by_id(self.rid).state,
                 self.store.sf.by_id(self.rid).op_nonce)
        self.assertEqual(before, after,
                         "the fixture must reproduce the ABA state exactly")

        # The crashed coordinator comes back and tries to finish its delete.
        rc, out = agent_frozen_ops.store("drop", self.rid, "--nonce", nonce)
        self.assertEqual(rc, agent_freeze.EXIT_NONCE_MISMATCH)
        self.assertIsNotNone(self.store.sf.by_id(self.rid))
        self.assertTrue(self._capture_dir().exists())

    def test_a_raced_drop_reports_DROP_ABORTED(self):
        """The coordinator's wire line for the ABA/steal case."""
        self._freeze()
        original_store = agent_frozen_ops.store
        state = {"stolen": False}

        def stealing_store(*argv, timeout=20.0):
            # Replace the lease in the `drop_pre_store` window — after the kill,
            # before the delete. Written as a direct re-mint rather than through
            # a verb because every verb that could get here is now refused while
            # our claim is live (that is fix A); what this case pins is the DROP
            # side — that a nonce which is no longer the record's fails closed,
            # however it stopped being ours (a stale-lease takeover, a manual
            # repair, a future verb).
            if argv[0] == "drop" and not state["stolen"]:
                state["stolen"] = True
                agent_sessions._mint_lease(
                    self.store.sf.by_id(self.rid), os.getpid(), time.time())
            return original_store(*argv, timeout=timeout)

        agent_frozen_ops.store = stealing_store
        self.addCleanup(setattr, agent_frozen_ops, "store", original_store)
        line = agent_freeze.drop_record(self.rid)
        self.assertEqual(line, f"DROP_ABORTED:{self.rid}|raced")
        self.assertIsNotNone(self.store.sf.by_id(self.rid))
        self.assertTrue(self._capture_dir().exists())

    # -- the shared kill rule ----------------------------------------------

    def test_a_real_agent_sibling_survives(self):
        """A sibling agent in the viewer's window survives the pane kill."""
        self._freeze()
        self.tmux.panes["%2"] = {
            "session_name": "aitasks", "window_name": "agent-pick-1705",
            "pane_id": "%2", "pane_pid": "5555", "pane_dead": "0",
            "pane_current_path": str(self.root),
            agent_freeze.RECORD_OPTION: "", agent_freeze.FROZEN_OPTION: "",
            agent_freeze.STANDIN_READY_OPTION: "",
            agent_freeze.AGENT_SESSION_OPTION: "",
            "@aitask_shadow_target": "", "@aitask_monitor_kind": "",
        }
        self.tmux.calls.clear()
        self.assertEqual(agent_freeze.drop_record(self.rid),
                         f"DROPPED:{self.rid}")
        self.assertEqual(len(self.tmux.calls_of("kill-pane")), 1)
        self.assertEqual(self.tmux.calls_of("kill-window"), [])
        self.assertIn("%2", self.tmux.panes)

    def test_a_moved_pane_counts_siblings_in_its_OWN_window(self):
        """The count and the kill must never mean different windows.

        The stand-in has been moved (`break-pane` / `join-pane`) into a window
        that still holds a live agent, and its ORIGINAL window name has been
        reused by a helper-only window. Counting by the record's stored window
        name sees no real agents there and escalates to `kill-window` — against
        a pane that now lives somewhere else, destroying that window's live
        agent. Enumerating from the pane itself cannot make that mistake.
        """
        self._freeze()
        # The stand-in moved to `agent-qa-99`, beside a live agent…
        self.tmux.panes[AGENT_PANE]["window_name"] = "agent-qa-99"
        self.tmux.panes["%7"] = {
            "session_name": "aitasks", "window_name": "agent-qa-99",
            "pane_id": "%7", "pane_pid": "6161", "pane_dead": "0",
            "pane_current_path": str(self.root),
            agent_freeze.RECORD_OPTION: "", agent_freeze.FROZEN_OPTION: "",
            agent_freeze.STANDIN_READY_OPTION: "",
            agent_freeze.AGENT_SESSION_OPTION: "",
            "@aitask_shadow_target": "", "@aitask_monitor_kind": "",
        }
        # …while the OLD name now belongs to a helper-only window.
        self.tmux.panes["%8"] = {
            "session_name": "aitasks", "window_name": "agent-pick-1705",
            "pane_id": "%8", "pane_pid": "7171", "pane_dead": "0",
            "pane_current_path": str(self.root),
            agent_freeze.RECORD_OPTION: "", agent_freeze.FROZEN_OPTION: "",
            agent_freeze.STANDIN_READY_OPTION: "",
            agent_freeze.AGENT_SESSION_OPTION: "",
            "@aitask_shadow_target": AGENT_PANE, "@aitask_monitor_kind": "",
        }
        self.tmux.calls.clear()
        self.assertEqual(agent_freeze.drop_record(self.rid),
                         f"DROPPED:{self.rid}")
        self.assertEqual(self.tmux.calls_of("kill-window"), [],
                         "the live sibling in the pane's ACTUAL window must "
                         "not be destroyed")
        self.assertEqual(
            [c for c in self.tmux.calls_of("kill-pane")
             if c[-1] == AGENT_PANE], [["kill-pane", "-t", AGENT_PANE]])
        self.assertIn("%7", self.tmux.panes)
        # `%8` is a shadow bound to the dropped stand-in, so the direct-kill
        # sweep retires it too (t2088) — in its own guarded dispatch.
        self.assertNotIn("%8", self.tmux.panes)

    def test_the_last_agent_is_a_pane_kill_never_a_window_kill(self):
        """Even alone in its window the viewer goes by `kill-pane` (t2495).

        The window closes with its last pane; a minimonitor left alone closes
        itself. `kill-window` chosen from a count read before the dispatch is
        what let a pane joined in between die with the window.
        """
        self._freeze()
        self.tmux.calls.clear()
        self.assertEqual(agent_freeze.drop_record(self.rid),
                         f"DROPPED:{self.rid}")
        self.assertEqual(self.tmux.calls_of("kill-window"), [])
        self.assertEqual(self.tmux.calls_of("kill-pane"),
                         [["kill-pane", "-t", AGENT_PANE]])

    def _scratchpad_sibling(self, target: str) -> None:
        self.tmux.panes["%2"] = {
            "session_name": "aitasks", "window_name": "agent-pick-1705",
            "pane_id": "%2", "pane_pid": "5555", "pane_dead": "0",
            "pane_current_path": str(self.root),
            agent_freeze.RECORD_OPTION: "", agent_freeze.FROZEN_OPTION: "",
            agent_freeze.STANDIN_READY_OPTION: "",
            agent_freeze.AGENT_SESSION_OPTION: "",
            "@aitask_shadow_target": "", "@aitask_monitor_kind": "",
            "@aitask_scratchpad_target": target,
        }

    def test_a_bound_scratchpad_goes_with_the_viewer(self):
        """A scratchpad bound to the stand-in is a helper (t2073_3).

        It must not outlive the viewer: the helper sweep retires it, in its own
        guarded dispatch, after the viewer's pane kill (t2088, t2495).
        """
        self._freeze()
        self._scratchpad_sibling(AGENT_PANE)
        self.tmux.calls.clear()
        self.assertEqual(agent_freeze.drop_record(self.rid),
                         f"DROPPED:{self.rid}")
        self.assertEqual(self.tmux.calls_of("kill-window"), [])
        self.assertNotIn("%2", self.tmux.panes)

    def test_negative_control_an_unbound_pad_twin_is_a_real_sibling(self):
        """The same pane with no target survives — the field is what decides."""
        self._freeze()
        self._scratchpad_sibling("")
        self.tmux.calls.clear()
        self.assertEqual(agent_freeze.drop_record(self.rid),
                         f"DROPPED:{self.rid}")
        self.assertEqual(self.tmux.calls_of("kill-window"), [])
        self.assertEqual(len(self.tmux.calls_of("kill-pane")), 1)


_HARVEST_FIXTURE = (REPO_ROOT / "tests" / "fixtures" / "sitrep_harvest"
                    / "pick_complete_nofollowups.txt")


class RealHarvestCallerTests(_FreezeTestCase):
    """The drop and freeze paths through the REAL harvest helper (t2175_2).

    The fake tmux and fake store stay in place for drop_record's own calls; the
    harvest subprocess reads a scratch copy of the same store through the real
    wrapper, and writes the real sitrep store and receipt.
    """

    def setUp(self) -> None:
        super().setUp()
        # Undo the default stub: these tests drive the real helper.
        self._patch(agent_freeze, "_harvest_record",
                    RealHarvestCallerTests._real_harvest)
        result = agent_freeze.freeze_pane(AGENT_PANE)
        self.assertTrue(result.ok, result.line)
        rec = self.store.sf.by_id(self.rid)
        self.capture = Path(rec.capture_txt)
        self.capture.write_text(_HARVEST_FIXTURE.read_text(encoding="utf-8"),
                                encoding="utf-8")
        self.sessions_file = self.tmp / "sessions.json"
        agent_sessions.dump(self.store.sf, self.sessions_file)
        for var, value in (("AITASKS_AGENT_SESSIONS_FILE", str(self.sessions_file)),
                           ("AITASK_SITREP_NOW", "2026-11-02T10:00:00Z")):
            os.environ[var] = value
            self.addCleanup(os.environ.pop, var, None)
        for var in ("AITASK_SITREP_HARVEST_PAUSE_FIFO",
                    "AITASK_SITREP_HARVEST_LOCK_TIMEOUT",
                    "AITASK_SITREP_HARVEST_TIMEOUT"):
            os.environ.pop(var, None)
            self.addCleanup(os.environ.pop, var, None)
        self.store.calls.clear()
        self.tmux.calls.clear()

    _real_harvest = staticmethod(agent_freeze._harvest_record)

    def _receipt(self) -> Path:
        return Path(str(self.capture) + agent_sessions.HARVEST_RECEIPT_SUFFIX)

    def _killed(self) -> bool:
        return bool(self.tmux.calls_of("kill-pane") or self.tmux.calls_of("kill-window"))

    def _hold_harvest_mutex(self):
        """A first harvest parked at its `apply:locked` seam, holding the mutex."""
        fifo = self.tmp / "hold.fifo"
        os.mkfifo(fifo)
        env = dict(os.environ, AITASK_SITREP_HARVEST_PAUSE_FIFO=str(fifo))
        holder = subprocess.Popen(
            [str(agent_freeze._HARVEST_SH), "record", self.rid, "--force"],
            env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        deadline = time.monotonic() + 20
        while not Path(str(fifo) + ".reached").exists():
            self.assertLess(time.monotonic(), deadline, "holder never took the mutex")
            time.sleep(0.05)

        def release():
            with open(fifo, "w") as fh:
                fh.write("go\n")
            holder.wait(timeout=30)
        return release

    def test_refused_while_the_mutex_is_held_and_nothing_is_killed(self):
        release = self._hold_harvest_mutex()
        try:
            os.environ["AITASK_SITREP_HARVEST_LOCK_TIMEOUT"] = "1"
            line = agent_freeze.drop_record(self.rid)
        finally:
            release()
        self.assertEqual(line, f"DROP_REFUSED:{self.rid}|harvest:harvest_lock_busy")
        self.assertFalse(self._killed(), "a refused drop must not kill the viewer")
        self.assertIn("lease-release", self.store.verbs())
        self.assertNotIn("drop", self.store.verbs())
        self.assertTrue(self.capture.exists())
        self.assertIsNotNone(self.store.sf.by_id(self.rid))

    def test_timeout_is_refused_and_the_harvest_group_is_killed(self):
        fifo = self.tmp / "stall.fifo"
        os.mkfifo(fifo)
        os.environ["AITASK_SITREP_HARVEST_PAUSE_FIFO"] = str(fifo)
        os.environ["AITASK_SITREP_HARVEST_TIMEOUT"] = "3"
        started = time.monotonic()
        line = agent_freeze.drop_record(self.rid)
        self.assertLess(time.monotonic() - started, 15)
        self.assertEqual(line, f"DROP_REFUSED:{self.rid}|harvest:timeout after 3s")
        self.assertFalse(self._killed())
        self.assertFalse(self._receipt().exists(), "a cancelled harvest writes no receipt")
        self.assertTrue(self.capture.exists())
        # The killed harvest held the mutex; its dead owner must not wedge the
        # next harvest.
        os.environ.pop("AITASK_SITREP_HARVEST_PAUSE_FIFO")
        os.environ.pop("AITASK_SITREP_HARVEST_TIMEOUT")
        ok, why = agent_freeze._harvest_record(self.rid, 60)
        self.assertTrue(ok, why)

    def test_success_harvests_then_drops_through_the_receipt_gate(self):
        line = agent_freeze.drop_record(self.rid)
        self.assertEqual(line, f"DROPPED:{self.rid}")
        store = self.root / ".aitask-sitrep"
        self.assertTrue((store / "todo.md").exists(), "the harvest wrote the store")
        self.assertIn("Triage wrap-up of t42", (store / "todo.md").read_text())
        self.assertIsNone(self.store.sf.by_id(self.rid))
        self.assertFalse(self.capture.exists())

    def test_skip_harvest_drops_without_a_receipt(self):
        line = agent_freeze.drop_record(self.rid, skip_harvest=True)
        self.assertEqual(line, f"DROPPED:{self.rid}")
        drop_call = next(c for c in self.store.calls if c[0] == "drop")
        self.assertIn("--skip-harvest", drop_call)
        self.assertFalse((self.root / ".aitask-sitrep").exists())

    def test_store_gate_refuses_when_step_0a_left_no_valid_receipt(self):
        # Step 0a reports success but leaves no receipt (the capture changed
        # after the harvest, say): the store's own gate is the backstop.
        self._patch(agent_freeze, "_harvest_record", lambda rid, t: (True, "stub"))
        line = agent_freeze.drop_record(self.rid)
        self.assertEqual(line, f"DROP_REFUSED:{self.rid}|harvest:required")
        self.assertTrue(self.capture.exists())
        self.assertIsNotNone(self.store.sf.by_id(self.rid))


class DropObservedDuringHarvestTests(_FreezeTestCase):
    """The UIs observe a detached drop only through `drop_verdict` on the
    record (t2175_2). A harvest that outlasts the old 10 s grace must read as
    "still working", and the final DROPPED must still be observed."""

    def test_a_long_harvest_is_not_reported_as_a_failed_drop(self):
        import threading
        agent_freeze.freeze_pane(AGENT_PANE)
        started, release = threading.Event(), threading.Event()

        def slow_harvest(record_id, timeout):
            started.set()
            release.wait(30)
            return True, "HARVESTED:slow"
        self._patch(agent_freeze, "_harvest_record", slow_harvest)
        # Receipt as a successful harvest would leave it.
        rec = self.store.sf.by_id(self.rid)
        data = Path(rec.capture_txt).read_bytes()
        Path(rec.capture_txt + agent_sessions.HARVEST_RECEIPT_SUFFIX).write_text(
            _harvest_receipt_text(data, "x"))
        result = {}
        worker = threading.Thread(
            target=lambda: result.setdefault("line", agent_freeze.drop_record(self.rid)))
        worker.start()
        try:
            self.assertTrue(started.wait(10))
            mid = self.store.sf.by_id(self.rid)
            # 25 s into the drop: far past the UIs' 10 s grace.
            self.assertEqual(
                agent_sessions.drop_verdict(copy.deepcopy(mid), 25.0, drop_grace=10.0),
                (False, "", False))
        finally:
            release.set()
            worker.join(30)
        self.assertEqual(result["line"], f"DROPPED:{self.rid}")
        done, note, warn = agent_sessions.drop_verdict(
            self.store.sf.by_id(self.rid), 26.0, drop_grace=10.0)
        self.assertEqual((done, note, warn), (True, "dropped — capture removed", False))

    def test_a_refused_drop_releases_its_lease_so_the_ui_reports_it(self):
        self.harvest_result = (False, "writer:lock_busy")
        agent_freeze.freeze_pane(AGENT_PANE)
        line = agent_freeze.drop_record(self.rid)
        self.assertTrue(line.startswith(f"DROP_REFUSED:{self.rid}|harvest:"))
        done, note, warn = agent_sessions.drop_verdict(
            self.store.sf.by_id(self.rid), 10.0, drop_grace=10.0)
        self.assertEqual((done, note, warn), (True, "drop failed — record kept", True))


class FreezeMainHarvestTests(_FreezeTestCase):
    """The freeze verb harvests after printing, and never fails because of it."""

    def _main(self, argv):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = agent_freeze.main(argv)
        return rc, buf.getvalue()

    def test_harvest_is_spawned_detached_after_the_frozen_line(self):
        rc, out = self._main(["freeze", AGENT_PANE])
        self.assertEqual(rc, 0)
        self.assertIn(f"FROZEN:{self.rid}", out)
        self.assertEqual(self.spawned_harvests, [self.rid])
        self.assertEqual(self.harvest_calls, [], "freeze must not harvest inline")

    def test_a_failed_spawn_keeps_exit_zero(self):
        self.spawn_result = False
        rc, out = self._main(["freeze", AGENT_PANE])
        self.assertEqual(rc, 0)
        self.assertIn("FROZEN:", out)

    def test_no_harvest_for_a_failed_freeze(self):
        rc, _ = self._main(["freeze", "%404"])
        self.assertEqual(rc, 1)
        self.assertEqual(self.spawned_harvests, [])

    def test_the_detached_verb_uses_the_freeze_budget(self):
        rc, _ = self._main(["harvest-after-freeze", self.rid])
        self.assertEqual(rc, 0)
        self.assertEqual(self.harvest_calls,
                         [(self.rid, agent_freeze.HARVEST_TIMEOUT_FREEZE)])
        self.harvest_result = (False, "timeout after 60s")
        rc, _ = self._main(["harvest-after-freeze", self.rid])
        self.assertEqual(rc, 1)
        rc, _ = self._main(["harvest-after-freeze", "nothex"])
        self.assertEqual(rc, 2)

    def test_drop_verb_grammar(self):
        with unittest.mock.patch.object(agent_freeze, "_spawn_context_sweep") as sweep:
            rc, _ = self._main(["drop", self.rid, "--bogus"])
        self.assertEqual(rc, 2)
        self.assertFalse(sweep.called, "no sweep on a usage error (t2392)")

    def test_drop_spawns_the_context_sweep_after_its_line(self):
        """t2392: the detached re-pick-context sweep is the drop CLI's LAST
        action — after the result line, whatever the result."""
        for result in (f"DROPPED:{self.rid}", f"DROP_REFUSED:{self.rid}|harvest:x"):
            with self.subTest(result=result):
                log: list[str] = []
                buf = io.StringIO()
                real_write = buf.write
                buf.write = lambda text: (log.append("print") if text.strip() else None,
                                          real_write(text))[1]
                with unittest.mock.patch.object(agent_freeze, "drop_record",
                                                return_value=result), \
                     unittest.mock.patch.object(agent_freeze, "_spawn_context_sweep",
                                                lambda: log.append("sweep")), \
                     contextlib.redirect_stdout(buf):
                    agent_freeze.main(["drop", self.rid])
                self.assertEqual(["print", "sweep"], log)


_CALLER_CHILD = r'''
import os, sys, time
sys.path.insert(0, sys.argv[1])
import test_agent_freeze as T
import agent_freeze
real_spawn = agent_freeze._spawn_harvest_detached
case = T.FreezeMainHarvestTests("test_no_harvest_for_a_failed_freeze")
case.setUp()
agent_freeze._spawn_harvest_detached = real_spawn
real_capture = agent_freeze._capture
def slow_capture(*a, **k):
    time.sleep(2)                      # delayed freeze work
    return real_capture(*a, **k)
agent_freeze._capture = slow_capture
sys.exit(agent_freeze.main(["freeze", T.AGENT_PANE]))
'''


class FreezeCallerBudgetTests(unittest.TestCase):
    """Concern (t2175_2): the monitor bounds a WHOLE freeze (90 s) and reads its
    stdout to EOF. A slow freeze plus a slow harvest must not hold that caller:
    the harvest is detached, keeps no handle on the caller's pipe, and still
    enforces its own budget (process-group kill)."""

    def test_slow_freeze_plus_slow_harvest_does_not_hold_the_caller(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        d = Path(tmp.name)
        pidfile, donefile = d / "harvest.pid", d / "harvest.done"
        slow = d / "slow_harvest.sh"
        slow.write_text(f"#!/bin/sh\necho $$ > {pidfile}\nsleep 30\ntouch {donefile}\n")
        slow.chmod(0o755)
        child = d / "child.py"
        child.write_text(_CALLER_CHILD)
        env = dict(os.environ, AITASK_SITREP_HARVEST_CMD=str(slow),
                   AITASK_SITREP_HARVEST_TIMEOUT="12", TMPDIR=str(d))
        started = time.monotonic()
        proc = subprocess.Popen([sys.executable, str(child), str(Path(__file__).parent)],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                env=env, text=True)
        out, err = proc.communicate(timeout=25)      # the caller reads to EOF
        elapsed = time.monotonic() - started
        self.assertEqual(proc.returncode, 0, err)
        self.assertIn("FROZEN:", out)
        # 2 s of freeze work + startup; an inline 12 s harvest would exceed it.
        self.assertLess(elapsed, 8, "the caller waited on the harvest")

        deadline = time.monotonic() + 10
        while not pidfile.exists():
            self.assertLess(time.monotonic(), deadline, "the detached harvest never ran")
            time.sleep(0.05)
        slow_pid = int(pidfile.read_text().strip())
        try:
            self.assertNotEqual(os.getsid(slow_pid), os.getsid(0),
                                "the harvest must run in its own session")
            # Its own 12 s budget kills it (and its group) long before 30 s.
            deadline = time.monotonic() + 25
            while True:
                try:
                    os.kill(slow_pid, 0)
                except ProcessLookupError:
                    break
                self.assertLess(time.monotonic(), deadline,
                                "the detached harvest outlived its own budget")
                time.sleep(0.1)
            self.assertFalse(donefile.exists())
        finally:
            try:
                os.killpg(os.getpgid(slow_pid), 9)
            except (ProcessLookupError, PermissionError, OSError):
                pass


class DropHelperSweepTests(_FreezeTestCase):
    """`drop` retires the stand-in's bound helpers (t2088).

    A real sibling keeps the window, so the drop takes the `kill-pane` branch —
    the direct kill that fires no `pane-died`, so cleanup job 1 never runs.
    """

    def _add(self, pane_id, pid, window="agent-pick-1705", **opts):
        self.tmux.panes[pane_id] = {
            "session_name": "aitasks", "window_name": window,
            "pane_id": pane_id, "pane_pid": str(pid), "pane_dead": "0",
            "pane_current_path": str(self.root),
            agent_freeze.RECORD_OPTION: "", agent_freeze.FROZEN_OPTION: "",
            agent_freeze.STANDIN_READY_OPTION: "",
            agent_freeze.AGENT_SESSION_OPTION: "",
            "@aitask_shadow_target": "", "@aitask_monitor_kind": "",
            "@aitask_scratchpad_target": "", **opts,
        }

    def setUp(self) -> None:
        super().setUp()
        agent_freeze.freeze_pane(AGENT_PANE)
        self._add("%2", 5555)                                    # real sibling
        self._add("%3", 5656, **{"@aitask_shadow_target": AGENT_PANE})
        self._add("%4", 5757, **{"@aitask_scratchpad_target": AGENT_PANE})
        self._add("%5", 5858, **{"@aitask_scratchpad_target": "%2"})
        self._add("%6", 5959, **{agent_freeze.FROZEN_OPTION: "0badc0de",
                                 "@aitask_shadow_target": AGENT_PANE})
        self.tmux.calls.clear()

    def _helper_kills(self):
        return [c for c in self.tmux.calls_of("kill-pane")
                if c[-1] != AGENT_PANE]

    def test_the_stand_in_s_helpers_die_and_nothing_else(self):
        self.assertEqual(agent_freeze.drop_record(self.rid),
                         f"DROPPED:{self.rid}")
        self.assertEqual(self.tmux.calls_of("kill-window"), [])
        self.assertEqual(sorted(self.tmux.panes), ["%2", "%5", "%6"],
                         "the sibling, its pad and a frozen stand-in that "
                         "retained a target all stay")

    def test_helper_kills_follow_the_verified_stand_in_kill(self):
        agent_freeze.drop_record(self.rid)
        verbs = [c[0] for c in self.tmux.calls]
        first_if = verbs.index("if-shell")
        sweep = next(i for i, c in enumerate(self.tmux.calls)
                     if c[0] == "list-panes" and "-a" in c
                     and "#{@aitask_scratchpad_target}" in c[-1]
                     and i > first_if)
        self.assertGreater(sweep, first_if,
                           "the sweep lists only after the stand-in kill")
        self.assertEqual(len(self._helper_kills()), 2)

    def test_every_helper_kill_sits_inside_a_guarded_branch(self):
        agent_freeze.drop_record(self.rid)
        calls = self.tmux.calls
        for i, call in enumerate(calls):
            if call[0] == "kill-pane" and call[-1] != AGENT_PANE:
                with self.subTest(kill=call):
                    self.assertEqual(calls[i - 1][0], "if-shell")
                    self.assertEqual(calls[i - 1][-1], " ".join(call))

    def test_a_declined_stand_in_kill_sweeps_nothing(self):
        self.tmux.kill_ok = False
        line = agent_freeze.drop_record(self.rid)
        self.assertTrue(line.startswith(f"DROP_FAILED:{self.rid}|kill:"), line)
        self.assertEqual(self._helper_kills(), [])
        for pane in ("%3", "%4"):
            self.assertIn(pane, self.tmux.panes)

    def test_a_restart_between_the_sweep_listing_and_the_dispatch(self):
        """The recycled-`%N` hazard: a helper dispatch after a restart kills nothing."""
        real_run = agent_frozen_ops._TMUX.run
        restarted = []

        def restarting_run(args, timeout=None):
            if (args and args[0] == "if-shell" and args[3] != AGENT_PANE
                    and not restarted):
                restarted.append(True)
                self.tmux.server_pid = "7777"
            return real_run(args, timeout)

        agent_frozen_ops._TMUX.run = restarting_run
        self.addCleanup(setattr, agent_frozen_ops._TMUX, "run", real_run)
        self.assertEqual(agent_freeze.drop_record(self.rid),
                         f"DROPPED:{self.rid}")
        self.assertEqual(restarted, [True], "no helper dispatch was reached")
        self.assertEqual(self._helper_kills(), [])
        for pane in ("%3", "%4"):
            self.assertIn(pane, self.tmux.panes)


class DropLegacyReceiptRealHarvestTests(_FreezeTestCase):
    """Drop of a certified LEGACY receipt never needs the harvest lock (t2337).

    The receipt gained link lines (`links=` / `triage=` / `review=`) in t2337,
    and a receipt from before that carries only `sha256= / store= / cert=2`.
    Drop's pre-kill harvest is a plain `record <id>`, so a certified legacy
    receipt must still short-circuit in the lock-free plan phase. If it fell
    through to the locked apply, a busy or unwritable store would turn a
    droppable record into `DROP_REFUSED`.

    This runs the REAL `drop_record` and the REAL `aitask_sitrep_harvest.sh`
    (only tmux and the session store's process boundary are faked; the
    record is dumped to a scratch store file the helper reads), with the
    store's harvest mutex held by another process for the whole drop.
    """

    def setUp(self) -> None:
        super().setUp()
        self._patch(agent_freeze, "_harvest_record", _REAL_HARVEST_RECORD)
        self.sessions_file = self.tmp / "agent_sessions.json"
        for var, value in (
                (agent_sessions.SESSIONS_ENV, str(self.sessions_file)),
                ("AITASK_SITREP_HARVEST_LOCK_TIMEOUT", "1"),
                ("AITASKS_PROJECTS_INDEX", str(self.tmp / "projects.yaml"))):
            previous = os.environ.get(var)
            os.environ[var] = value
            self.addCleanup(
                (lambda v, p: os.environ.__setitem__(v, p) if p is not None
                 else os.environ.pop(v, None)), var, previous)
        (self.tmp / "projects.yaml").write_text("projects:\n")
        self.store_dir = Path(os.path.realpath(self.root)) / ".aitask-sitrep"
        # A capture WITH a wrap-up banner: a bannerless one takes the lock-free
        # `nothing_found` path whatever the receipt says, which would make both
        # tests pass vacuously.
        self.tmux.capture_text = (
            REPO_ROOT / "tests" / "fixtures" / "sitrep_harvest"
            / "pick_complete_nofollowups.txt").read_text(encoding="utf-8")

    def _hold_harvest_lock(self) -> None:
        """Hold `<store>/.harvest.lockd` in another process until cleanup."""
        self.store_dir.mkdir(parents=True, exist_ok=True)
        lib = REPO_ROOT / ".aitask-scripts" / "lib"
        proc = subprocess.Popen(
            ["bash", "-c",
             'source "$1"; source "$2"; registry_lock_acquire "$3" 5 || exit 9; '
             'echo HELD; read -r _',
             "_", str(lib / "terminal_compat.sh"), str(lib / "registry_lock.sh"),
             str(self.store_dir / ".harvest.lockd")],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)

        def _release():
            with contextlib.suppress(Exception):
                proc.stdin.write("go\n")
                proc.stdin.close()
            proc.wait(timeout=10)
        self.addCleanup(_release)
        self.assertEqual("HELD", proc.stdout.readline().strip())

    def _capture_bytes(self) -> bytes:
        return Path(self.store.sf.by_id(self.rid).capture_txt).read_bytes()

    def test_certified_legacy_receipt_drops_under_a_held_harvest_lock(self):
        result = agent_freeze.freeze_pane(AGENT_PANE)
        self.assertTrue(result.ok, result.line)
        legacy = _harvest_receipt_text(self._capture_bytes(), str(self.store_dir))
        self.assertNotIn("links=", legacy)
        Path(self.store.sf.by_id(self.rid).capture_txt
             + agent_sessions.HARVEST_RECEIPT_SUFFIX).write_text(legacy)
        agent_sessions.dump(self.store.sf, self.sessions_file)
        self._hold_harvest_lock()
        self.assertEqual(f"DROPPED:{self.rid}", agent_freeze.drop_record(self.rid))
        self.assertIsNone(self.store.sf.by_id(self.rid))

    def test_control_uncertified_receipt_is_refused_under_the_same_lock(self):
        result = agent_freeze.freeze_pane(AGENT_PANE)
        self.assertTrue(result.ok, result.line)
        data = self._capture_bytes()
        uncertified = (f"sha256={hashlib.sha256(data).hexdigest()}\n"
                       f"store={self.store_dir}\n")
        Path(self.store.sf.by_id(self.rid).capture_txt
             + agent_sessions.HARVEST_RECEIPT_SUFFIX).write_text(uncertified)
        agent_sessions.dump(self.store.sf, self.sessions_file)
        self._hold_harvest_lock()
        line = agent_freeze.drop_record(self.rid)
        self.assertTrue(line.startswith(f"DROP_REFUSED:{self.rid}|harvest:"), line)
        self.assertIn("harvest_lock_busy", line)
        self.assertIsNotNone(self.store.sf.by_id(self.rid))


# --- close (t2462_1) -----------------------------------------------------------

sys.path.insert(0, str(REPO_ROOT / "tests" / "lib"))
from frozen_window_fake import WindowTmux  # noqa: E402
import helper_panes  # noqa: E402
from monitor import monitor_core as _close_mc  # noqa: E402

VIEWER = "%1"


class _CloseCase(_FreezeTestCase):
    """A frozen record whose viewer sits in a stateful window fake.

    By default the viewer shares its window with a managed minimonitor, and the
    server holds one unrelated pane elsewhere (so no keepalive is needed);
    keepalive rows remove it.
    """

    def setUp(self) -> None:
        super().setUp()
        # The stateful fake models sessions: the REAL keepalive runs here.
        self._patch(agent_frozen_ops, "keepalive_start", _REAL_KEEPALIVE_START)
        self._patch(agent_frozen_ops, "keepalive_stop", _REAL_KEEPALIVE_STOP)
        for var in ("AITASKS_CLOSE_FAIL_AT", "AITASKS_CLOSE_NO_KEEPALIVE",
                    "AITASKS_CLOSE_KEEPALIVE_SECS"):
            os.environ.pop(var, None)
            self.addCleanup(os.environ.pop, var, None)
        self.sf, line = agent_sessions.freeze_begin(
            self.store.sf, self.rid, capture_ansi="", capture_txt="", lines=0,
            owner_pid=os.getpid())
        nonce = line.rsplit("|", 1)[1]
        self.store.sf, _ = agent_sessions.freeze_commit(
            self.sf, self.rid, nonce=nonce, pane=VIEWER, pane_pid=5151)

        self.world = WindowTmux()
        self.sid = self.world.add_session("aitasks")
        self.win = self.world.add_window(self.sid)
        self.world.add_pane(self.win, VIEWER, pane_pid="5151", **{
            agent_freeze.FROZEN_OPTION: self.rid,
            agent_freeze.STANDIN_READY_OPTION: self.rid})
        self.mm = self.add_minimonitor(self.win)
        self.bystander = self.world.add_pane(
            self.world.add_window(self.world.add_session("other")),
            pane_pid="31337")
        self._install(self.world, self.store)
        self._patch(_close_mc, "_is_companion_process", lambda pid: False)

        self.pauses: dict = {}
        self._patch(agent_frozen_ops, "pause_at",
                    lambda name: self.pauses.pop(name, lambda: None)())
        self.log: list[str] = []
        run, call = self.world.run, self.store.__call__

        def _tmux(args, timeout=None):
            args = list(args)
            tag = args[0]
            if tag == "if-shell":
                tag += " " + args[-1]
            elif ";" in args:
                tag = "queue " + args[0]
            self.log.append("tmux " + tag)
            return run(args, timeout)

        def _store(*argv, timeout=20.0):
            self.log.append("store " + argv[0])
            return call(*argv, timeout=timeout)

        self.world.run = _tmux
        self._install(self.world, _store)

    def add_minimonitor(self, window, marker=None):
        pid = str(os.getpid())
        return self.world.add_pane(window, pane_pid=pid,
                                   pane_start_command="ait minimonitor", **{
                                       "@aitask_monitor_kind":
                                       marker if marker is not None
                                       else f"minimonitor:{pid}"})

    def close(self, **kw):
        return agent_freeze.close_record(self.rid, **kw)

    def rec(self):
        return self.store.sf.by_id(self.rid)

    def assert_kept(self):
        rec = self.rec()
        self.assertEqual((agent_sessions.STATE_FROZEN, VIEWER, ""),
                         (rec.state, rec.pane_id, rec.op_nonce),
                         "location kept, lease released")

    def assert_closed(self):
        rec = self.rec()
        self.assertEqual((agent_sessions.STATE_FROZEN, "", ""),
                         (rec.state, rec.pane_id, rec.op_nonce),
                         "frozen, location cleared, lease released")

    def kills(self):
        return [e.split("kill-pane -t ")[1] for e in self.log
                if e.startswith("tmux if-shell kill-pane")]


class CloseVerbTests(_CloseCase):
    def test_close_removes_the_minimonitor_then_the_viewer(self):
        line = self.close(expect_pane=VIEWER)
        self.assertEqual(f"CLOSED:{self.rid}|{VIEWER}|minimonitor:closed", line)
        self.assert_closed()
        self.assertNotIn(VIEWER, self.world.panes)
        self.assertNotIn(self.mm, self.world.panes)
        self.assertNotIn(self.win, self.world.windows, "the window went with them")
        self.assertEqual([self.mm, VIEWER], self.kills(), "R2: minimonitor first")
        self.assertFalse(any("kill-window" in e for e in self.log))
        self.assertEqual([], self.harvest_calls, "close never harvests")
        self.assertNotIn("tmux queue new-session", self.log, "no keepalive needed")
        self.assertEqual("store standin-respawned", self.log[-1])

    def test_bound_helpers_go_after_the_viewer(self):
        helper = self.world.add_pane(
            self.world.add_window(self.sid), pane_pid="2222",
            **{"@aitask_shadow_target": VIEWER})
        self.close()
        self.assertEqual([self.mm, VIEWER, helper], self.kills())
        self.assertNotIn(helper, self.world.panes)

    def test_a_live_agent_in_the_window_keeps_it(self):
        agent = self.world.add_pane(self.win, pane_pid="4444")
        line = self.close()
        self.assertEqual(f"CLOSED:{self.rid}|{VIEWER}|minimonitor:kept:other_agents",
                         line)
        self.assertEqual([VIEWER], self.kills())
        self.assertIn(agent, self.world.panes)
        self.assertIn(self.mm, self.world.panes)

    def test_an_exited_viewer_is_closed_too(self):
        self.world.panes[VIEWER]["pane_dead"] = "1"
        self.assertTrue(self.close().startswith(f"CLOSED:{self.rid}|{VIEWER}|"))
        self.assertNotIn(self.mm, self.world.panes)
        self.assert_closed()

    def test_a_recycled_pane_id_is_left_alone(self):
        self.world.panes[VIEWER][agent_freeze.FROZEN_OPTION] = "0badf00d"
        helper = self.world.add_pane(self.win, pane_pid="2222",
                                     **{"@aitask_shadow_target": VIEWER})
        self.assertEqual(f"CLOSED:{self.rid}|already_gone", self.close())
        self.assertIn(VIEWER, self.world.panes)
        self.assertIn(helper, self.world.panes, "no sweep for a present pane")
        self.assert_closed()

    def test_expect_pane_mismatch_refuses_and_touches_nothing(self):
        self.assertEqual(f"CLOSE_REFUSED:{self.rid}|not_tracked_pane",
                         self.close(expect_pane="%77"))
        self.assertEqual([], [e for e in self.log if e.startswith("tmux ")])
        self.assert_kept()

    def test_an_already_closed_record_is_skipped(self):
        self.close()
        self.log.clear()
        self.assertEqual(f"CLOSE_SKIPPED:{self.rid}|already_closed", self.close())
        self.assertNotIn("store standin-respawned", self.log)

    def test_a_record_not_frozen_is_skipped(self):
        self.store.sf.by_id(self.rid).state = agent_sessions.STATE_LIVE
        self.assertEqual(f"CLOSE_SKIPPED:{self.rid}|state:live", self.close())
        self.assertEqual([], self.kills())

    def test_an_unreadable_record_fails_and_releases(self):
        self.store.fail_verbs["show"] = 4
        self.assertEqual(f"CLOSE_FAILED:{self.rid}|no_record", self.close())
        self.assertEqual([], self.kills())
        self.assertEqual("store lease-release", self.log[-1])

    def test_in_flight_is_refused(self):
        self.store("lease-take", self.rid, "--owner-pid", str(os.getpid()))
        self.assertEqual(f"CLOSE_REFUSED:{self.rid}|in_flight", self.close())
        self.assertEqual([], self.kills())

    def test_a_restore_survivor_is_refused(self):
        self.world.add_pane(self.world.add_window(self.sid), pane_pid="6666", **{
            agent_frozen_ops.RESTORE_ATTEMPT_OPTION:
            agent_frozen_ops.restore_attempt_value(self.rid, "0a1b2c3d")})
        line = self.close()
        self.assertTrue(line.startswith(f"CLOSE_REFUSED:{self.rid}|restore_survivor"),
                        line)
        self.assertEqual([], self.kills())
        self.assert_kept()

    def test_an_unreachable_tmux_fails_closed(self):
        self.world.run = lambda args, timeout=None: (
            agent_frozen_ops.TMUX_UNREACHABLE, "")
        line = self.close()
        self.assertTrue(line.startswith(f"CLOSE_FAILED:{self.rid}|"), line)
        self.assert_kept()

    # -- R4: absence is positive evidence only ----------------------------------

    def test_an_inconclusive_preflight_probe_keeps_the_location(self):
        for reply in ((1, ""), (0, "%1\tx"), (0, "\t\t\t\t")):
            with self.subTest(reply=reply):
                self.world.display_override[VIEWER] = reply
                self.assertEqual(
                    f"CLOSE_FAILED:{self.rid}|preflight:pane state unverified",
                    self.close())
                self.assertEqual([], self.kills())
                self.assert_kept()

    def test_a_declined_viewer_kill_is_not_verified_gone(self):
        self._patch(agent_frozen_ops, "kill_if_stamped",
                    lambda *a, **k: ("gone", ""))
        self.assertEqual(f"CLOSE_FAILED:{self.rid}|kill:pane not verified "
                         f"gone(present)|minimonitor:closed", self.close())
        self.assertIn(VIEWER, self.world.panes)
        self.assert_kept()

    def test_an_unverifiable_viewer_kill_keeps_the_location(self):
        real = agent_frozen_ops.kill_if_stamped

        def _kill(*a, **k):
            out = real(*a, **k)
            self.world.display_override[VIEWER] = (1, "")
            return out
        self._patch(agent_frozen_ops, "kill_if_stamped", _kill)
        self.assertEqual(
            f"CLOSE_FAILED:{self.rid}|kill:unverified|minimonitor:closed",
            self.close())
        self.assert_kept()

    # -- R5: the minimonitor step is a gate ---------------------------------------

    def test_an_unknown_snapshot_fails_before_any_kill(self):
        self.world.list_window_ok = False
        self.assertEqual(f"CLOSE_FAILED:{self.rid}|minimonitor:unknown:listing",
                         self.close())
        self.assertEqual([], self.kills())
        self.assert_kept()

    def test_a_window_changed_at_dispatch_fails_then_a_retry_keeps_the_window(self):
        joined = []
        self.pauses["minimonitor_dispatch"] = lambda: joined.append(
            self.world.add_pane(self.win, pane_pid="4444"))
        self.assertEqual(
            f"CLOSE_FAILED:{self.rid}|minimonitor:present:window_changed",
            self.close())
        self.assertIn(self.mm, self.world.panes)
        self.assertIn(VIEWER, self.world.panes)
        self.assert_kept()
        self.assertEqual(
            f"CLOSED:{self.rid}|{VIEWER}|minimonitor:kept:other_agents",
            self.close())
        self.assertIn(joined[0], self.world.panes)

    # -- R7: one window binds the whole close -----------------------------------

    def test_a_viewer_moved_before_its_kill_is_not_killed_there(self):
        w2 = self.world.add_window(self.sid)
        mm2 = self.add_minimonitor(w2)
        self.pauses["close_pre_kill"] = lambda: self.world.move_pane(VIEWER, w2)
        self.assertEqual(
            f"CLOSE_FAILED:{self.rid}|kill:viewer_moved|minimonitor:closed",
            self.close())
        self.assertEqual(w2, self.world.window_of(VIEWER))
        self.assertIn(mm2, self.world.panes)
        self.assert_kept()
        first = [e for e in self.log if "kill-pane -t %1" in e]
        self.log.clear()
        self.assertEqual(f"CLOSED:{self.rid}|{VIEWER}|minimonitor:closed",
                         self.close())
        self.assertNotIn(mm2, self.world.panes)
        self.assertNotIn(w2, self.world.windows)
        self.assertEqual(1, len(first))
        self.assert_closed()

    # -- R2: every crash point is recoverable -------------------------------------

    def test_a_failure_between_the_removals_retries_clean(self):
        os.environ["AITASKS_CLOSE_FAIL_AT"] = "kill"
        self.assertEqual(f"CLOSE_FAILED:{self.rid}|kill|minimonitor:closed",
                         self.close())
        self.assertNotIn(self.mm, self.world.panes)
        self.assertIn(VIEWER, self.world.panes)
        self.assert_kept()
        os.environ.pop("AITASKS_CLOSE_FAIL_AT")
        self.assertEqual(f"CLOSED:{self.rid}|{VIEWER}|minimonitor:none",
                         self.close())
        self.assertNotIn(self.win, self.world.windows)

    def test_a_declined_kill_after_the_minimonitor_names_it(self):
        def _decline():
            self.world.kill_ok = False
        self.pauses["close_pre_kill"] = _decline
        line = self.close()
        self.assertTrue(line.startswith(f"CLOSE_FAILED:{self.rid}|kill:"), line)
        self.assertTrue(line.endswith("|minimonitor:closed"), line)
        self.assert_kept()

    def test_a_crash_after_the_viewer_kill_retries_as_already_gone(self):
        helper = self.world.add_pane(self.world.add_window(self.sid),
                                     pane_pid="2222",
                                     **{"@aitask_shadow_target": VIEWER})
        os.environ["AITASKS_CLOSE_FAIL_AT"] = "store"
        real_sweep = agent_freeze.kill_bound_helpers
        # The crash also skipped the sweep (it runs before the store stage).
        self._patch(agent_freeze, "kill_bound_helpers", lambda *a, **k: [])
        line = self.close()
        self.assertTrue(line.startswith(f"CLOSE_FAILED:{self.rid}|store"), line)
        self.assertNotIn(VIEWER, self.world.panes)
        self.assertIn(helper, self.world.panes)
        self.assert_kept()
        os.environ.pop("AITASKS_CLOSE_FAIL_AT")
        agent_freeze.kill_bound_helpers = real_sweep
        self.assertEqual(f"CLOSED:{self.rid}|already_gone", self.close())
        self.assertNotIn(helper, self.world.panes, "a verified-gone retry sweeps")
        self.assertFalse([p for p, f in self.world.panes.items()
                          if f.get("pane_start_command") == "ait minimonitor"])
        self.assert_closed()

    def test_every_stage_leaves_a_record_a_retry_closes(self):
        for stage in agent_freeze.CLOSE_STAGES:
            with self.subTest(stage=stage):
                self.setUp()
                os.environ["AITASKS_CLOSE_FAIL_AT"] = stage
                line = self.close()
                self.assertTrue(line.startswith(f"CLOSE_FAILED:{self.rid}|{stage}"),
                                line)
                self.assertEqual(agent_sessions.STATE_FROZEN, self.rec().state)
                self.assertEqual("", self.rec().op_nonce)
                os.environ.pop("AITASKS_CLOSE_FAIL_AT")
                self.assertTrue(self.close().startswith(f"CLOSED:{self.rid}|"))
                self.assert_closed()
                self.assertNotIn(VIEWER, self.world.panes)



class CloseKeepaliveTests(_CloseCase):
    """Round 12 / K1: the viewer (and its helpers) as the server's last panes."""

    def setUp(self) -> None:
        super().setUp()
        self.world._v_kill_pane(["kill-pane", "-t", self.bystander])

    def last_action(self):
        """The last TOP-LEVEL call: a guarded branch's own command is logged
        after its `if-shell`, as the server runs it."""
        top = [e for e in self.log if e != "tmux kill-pane"]
        return top[-1]

    def _order(self, *wanted):
        pos = []
        for w in wanted:
            pos.append(next(i for i, e in enumerate(self.log) if w in e))
        self.assertEqual(sorted(pos), pos, f"{wanted} out of order in {self.log}")

    def test_the_last_window_close_holds_the_server_until_the_write(self):
        line = self.close(expect_pane=VIEWER)
        self.assertEqual(f"CLOSED:{self.rid}|{VIEWER}|minimonitor:closed", line)
        self.assert_closed()
        self._order(f"kill-pane -t {self.mm}", "queue new-session",
                    "kill-pane -t %1", "store standin-respawned")
        self.assertTrue(self.last_action().startswith("tmux if-shell kill-pane"),
                        "the keepalive stop is the LAST action")
        self.assertFalse(self.world.alive, "the server then exits on its own")

    def test_without_the_keepalive_the_kill_goes_unverified(self):
        """The pre-fix control: the user's report, reproduced in the fake."""
        os.environ["AITASKS_CLOSE_NO_KEEPALIVE"] = "1"
        self.assertEqual(
            f"CLOSE_FAILED:{self.rid}|kill:unverified|minimonitor:closed",
            self.close())
        self.assertEqual(VIEWER, self.rec().pane_id)

    def test_a_bound_helper_in_another_session_still_needs_it(self):
        helper = self.world.add_pane(
            self.world.add_window(self.world.add_session("shadow")),
            pane_pid="2222", **{"@aitask_shadow_target": VIEWER})
        self.assertTrue(self.close().startswith(f"CLOSED:{self.rid}|{VIEWER}|"))
        self._order("queue new-session", "kill-pane -t %1",
                    f"kill-pane -t {helper}", "store standin-respawned")
        self.assertTrue(self.last_action().startswith("tmux if-shell kill-pane"))
        self.assert_closed()

    def test_an_unrelated_pane_means_no_keepalive(self):
        self.world.add_pane(self.world.add_window(self.sid), pane_pid="4444")
        self.close()
        self.assertNotIn("tmux queue new-session", self.log)

    def test_the_already_gone_retry_holds_the_server_for_its_sweep(self):
        helper = self.world.add_pane(self.world.add_window(self.sid),
                                     pane_pid="2222",
                                     **{"@aitask_shadow_target": VIEWER})
        self.world._v_kill_pane(["kill-pane", "-t", self.mm])
        self.world._v_kill_pane(["kill-pane", "-t", VIEWER])
        self.assertEqual(f"CLOSED:{self.rid}|already_gone", self.close())
        self._order("queue new-session", f"kill-pane -t {helper}",
                    "store standin-respawned")
        self.assert_closed()

    def test_an_inconclusive_listing_removes_nothing(self):
        real = self.world._v_list_panes
        sweep = helper_panes.bound_helper_sweep_format(agent_freeze.FROZEN_OPTION)

        def _fail_sweep(args):
            return (1, "") if args[-1] == sweep else real(args)
        self.world._v_list_panes = _fail_sweep
        self.assertEqual(
            f"CLOSE_FAILED:{self.rid}|keepalive:unverified|minimonitor:closed",
            self.close())
        self.assertIn(VIEWER, self.world.panes)
        self.assertNotIn("tmux queue new-session", self.log)
        self.assert_kept()

    def test_a_failed_setup_leaves_the_viewer(self):
        self.world.new_session_rc = 1
        line = self.close()
        self.assertTrue(line.startswith(
            f"CLOSE_FAILED:{self.rid}|keepalive:setup:"), line)
        self.assertIn(VIEWER, self.world.panes)
        self.assert_kept()

    def test_a_failed_kill_still_removes_the_keepalive(self):
        def _decline():
            self.world.kill_ok = False

        def _allow_again():
            self.world.kill_ok = True
        self.pauses["close_pre_kill"] = _decline
        real_stop = agent_frozen_ops.keepalive_stop

        def _stop(keep):
            _allow_again()
            real_stop(keep)
        self._patch(agent_frozen_ops, "keepalive_stop", _stop)
        line = self.close()
        self.assertTrue(line.startswith(f"CLOSE_FAILED:{self.rid}|kill:"), line)
        self.assertEqual(["aitasks"],
                         [f["name"] for f in self.world.sessions.values()],
                         "the keepalive is gone; the viewer's session stays")


class DropKeepaliveTests(_CloseCase):
    """drop's own keepalive and pane-only kill on the stateful fake (t2495).

    drop runs as a detached `run-shell -b` job; when its kill empties the
    server, tmux exits and takes the job with it before the store write. The
    fake cannot kill a job, so it asserts the MECHANISM: the keepalive is up
    across the kill and the store write, and is removed last. Without it the
    fake server is gone after the kill and the strict verification fails the
    drop closed — the same deterministic outcome the live control asserts.
    """

    VIEWER2 = "%2"

    def drop(self, rid=None, **kw):
        return agent_freeze.drop_record(rid or self.rid, **kw)

    def make_last_window(self):
        for pane in (self.bystander, self.mm):
            self.world._v_kill_pane(["kill-pane", "-t", pane])

    def assert_kept(self, rid=None):
        rec = self.store.sf.by_id(rid or self.rid)
        self.assertIsNotNone(rec, "the record survives")
        self.assertEqual("", rec.op_nonce, "and the lease is released")

    def keepalive_sessions(self):
        return [s["name"] for s in self.world.sessions.values()
                if s["name"].startswith("_ait_drop_")]

    def viewer_kill(self, pane=VIEWER):
        return self.log.index(f"tmux if-shell kill-pane -t {pane}")

    def second_record(self) -> str:
        """Another frozen record whose viewer is alone in its own window."""
        sf, line = agent_sessions.upsert(
            self.store.sf, root=str(self.root), window="agent-pick-77",
            pane=self.VIEWER2, pane_pid=4343, pane_alive=lambda pid: True,
            operation="pick", task_id="77")
        rid2 = line.split(":")[1].split("|")[0]
        sf, line = agent_sessions.freeze_begin(
            sf, rid2, capture_ansi="", capture_txt="", lines=0,
            owner_pid=os.getpid())
        sf, _ = agent_sessions.freeze_commit(
            sf, rid2, nonce=line.rsplit("|", 1)[1], pane=self.VIEWER2,
            pane_pid=6161)
        self.store.sf = sf
        win2 = self.world.add_window(self.world.add_session("other2"))
        self.world.add_pane(win2, self.VIEWER2, pane_pid="6161", **{
            agent_freeze.FROZEN_OPTION: rid2,
            agent_freeze.STANDIN_READY_OPTION: rid2})
        return rid2

    # -- (a) the last window ---------------------------------------------------

    def test_last_window_drop_holds_the_server_until_after_the_store_write(self):
        self.make_last_window()
        alive_at_store = []
        self.pauses["drop_pre_store"] = (
            lambda: alive_at_store.append(self.world.alive))
        self.assertEqual(f"DROPPED:{self.rid}", self.drop())
        start = self.log.index("tmux queue new-session")
        self.assertLess(start, self.viewer_kill(), "keepalive before the kill")
        self.assertLess(self.viewer_kill(), self.log.index("store drop"))
        self.assertEqual([True], alive_at_store,
                         "the server is up for the store write")
        stop, branch = self.log[-2:]
        self.assertTrue(stop.startswith("tmux if-shell kill-pane -t %9"),
                        f"the keepalive stop is the LAST action: {self.log[-2:]}")
        self.assertEqual("tmux kill-pane", branch, "... and its own branch")
        self.assertFalse(self.world.alive, "nothing is left on the server")
        self.assertIsNone(self.rec())

    # -- (b) unconditional ------------------------------------------------------

    def test_keepalive_is_held_even_with_another_pane_on_the_server(self):
        """No "would this empty the server?" snapshot: see the class docstring."""
        self.assertEqual(f"DROPPED:{self.rid}", self.drop())
        self.assertIn("tmux queue new-session", self.log)
        self.assertEqual([], self.keepalive_sessions(), "and it is removed")
        self.assertIn(self.bystander, self.world.panes)

    def test_the_bound_drop_holds_one_unconditionally_too(self):
        self.assertEqual(f"DROPPED:{self.rid}", self.drop(
            expect_pane=VIEWER, expect_standin_pid=5151))
        self.assertIn("tmux queue new-session", self.log)
        self.assertEqual([], self.keepalive_sessions())

    def test_the_keepalive_session_is_named_for_drop(self):
        names = []
        real = agent_frozen_ops.keepalive_start

        def _start(*a, **kw):
            keep = real(*a, **kw)
            names.append(keep.name)
            return keep

        self._patch(agent_frozen_ops, "keepalive_start", _start)
        self.assertEqual(f"DROPPED:{self.rid}", self.drop())
        self.assertEqual(1, len(names))
        self.assertTrue(names[0].startswith(f"_ait_drop_{self.rid}_"), names)

    # -- (c) the pre-fix control ------------------------------------------------

    def test_without_the_keepalive_the_last_window_drop_fails_closed(self):
        os.environ["AITASKS_CLOSE_NO_KEEPALIVE"] = "1"
        self.make_last_window()
        line = self.drop()
        self.assertNotIn("tmux queue new-session", self.log)
        self.assertEqual(f"DROP_FAILED:{self.rid}|kill:unverified", line)
        self.assertFalse(self.world.alive, "the kill emptied the server")
        self.assert_kept()
        self.assertEqual(VIEWER, self.rec().pane_id)
        self.assertNotIn("store drop", self.log)

    # -- (d) setup failure ------------------------------------------------------

    def test_a_failed_keepalive_setup_kills_nothing(self):
        self.world.new_session_rc = 1
        line = self.drop()
        self.assertTrue(line.startswith(f"DROP_FAILED:{self.rid}|keepalive:"),
                        line)
        self.assertIn(VIEWER, self.world.panes)
        self.assertNotIn(f"tmux if-shell kill-pane -t {VIEWER}", self.log)
        self.assert_kept()

    # -- (e) pane only ----------------------------------------------------------

    def test_a_pane_split_into_the_window_before_the_kill_survives(self):
        split = []
        self.world.before_dispatch = lambda w: split.append(
            w.add_pane(self.win, pane_pid="7300"))
        self.assertEqual(f"DROPPED:{self.rid}", self.drop())
        self.assertIn(split[0], self.world.panes, "the split pane survives")
        self.assertIn(self.mm, self.world.panes,
                      "the minimonitor is left to its own solitude auto-close")
        self.assertNotIn("kill-window", [c[0] for c in self.world.calls if c])

    def test_a_viewer_moved_beside_a_live_agent_is_killed_alone(self):
        dest = self.world.add_window(self.sid)
        agent = self.world.add_pane(dest, pane_pid="7400")
        self.world.before_dispatch = lambda w: w.move_pane(VIEWER, dest)
        self.assertEqual(f"DROPPED:{self.rid}", self.drop())
        self.assertNotIn(VIEWER, self.world.panes)
        self.assertIn(agent, self.world.panes, "the live agent survives")

    # -- (e3) a declined kill with an unreadable readback -----------------------

    def _declined_with_readback(self, reply):
        def _decline(w):
            w.panes[VIEWER][agent_freeze.FROZEN_OPTION] = ""
            w.display_override[VIEWER] = reply

        self.world.before_dispatch = _decline
        line = self.drop()
        self.assertEqual(f"DROP_FAILED:{self.rid}|kill:unverified", line,
                         "a lenient 'gone' the strict read cannot confirm")
        self.assertIn(VIEWER, self.world.panes, "the viewer was never killed")
        self.assert_kept()
        self.assertNotIn("store drop", self.log)

    def test_declined_kill_then_failed_readback_keeps_everything(self):
        self._declined_with_readback((1, ""))

    def test_declined_kill_then_malformed_readback_keeps_everything(self):
        self._declined_with_readback((0, "garbage\n"))

    # -- (f) overlapping drops ---------------------------------------------------

    def _overlap(self):
        """B runs to completion while A holds its keepalive, then A finishes."""
        rid2 = self.second_record()
        self.make_last_window()
        inner = []
        self.pauses["drop_keepalive_held"] = lambda: inner.append(
            self.drop(rid2))
        outer = self.drop()
        return rid2, inner[0], outer

    def test_overlapping_last_window_drops_each_hold_their_own_keepalive(self):
        rid2, inner, outer = self._overlap()
        self.assertEqual(f"DROPPED:{rid2}", inner)
        self.assertEqual(f"DROPPED:{self.rid}", outer)
        self.assertEqual(2, self.log.count("tmux queue new-session"))
        self.assertFalse(self.world.alive)
        self.assertIsNone(self.store.sf.by_id(rid2))
        self.assertIsNone(self.rec())

    def test_control_a_snapshot_keepalive_loses_the_second_drop(self):
        """Pre-fix control: close's "is this the last window?" snapshot.

        A's snapshot sees B's viewer window, so A holds nothing; B then drops
        that window inside A's pause, and A's own kill empties the server.
        """
        panes = {}

        def _snapshot(record_id, nonce):
            return agent_freeze._close_keepalive(
                record_id, nonce, panes[record_id], include_target=True)

        self._patch(agent_freeze, "_drop_keepalive", _snapshot)
        panes[self.rid] = VIEWER
        rid2 = None
        real_second = self.second_record

        def _second():
            rid = real_second()
            panes[rid] = self.VIEWER2
            return rid

        self.second_record = _second
        rid2, inner, outer = self._overlap()
        self.assertEqual(f"DROPPED:{rid2}", inner)
        self.assertEqual(f"DROP_FAILED:{self.rid}|kill:unverified", outer)
        self.assert_kept()


class CloseGrammarTests(_CloseCase):
    def _main(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = agent_freeze.main(["close", *argv])
        return rc, out.getvalue(), err.getvalue()

    def test_usage_errors_exit_2(self):
        for argv in ((), ("--expect-pane",), (self.rid, "--expect-pane", "1"),
                     (self.rid, "deadbeef", "--expect-pane", VIEWER),
                     ("--root",), ("--root", "/a", "/b"), ("not-an-id",)):
            with self.subTest(argv=argv):
                self.assertEqual(2, self._main(*argv)[0])
        self.assertEqual([], self.kills())

    def test_success_exits_0_and_failure_exits_1(self):
        rc, out, _ = self._main(self.rid, "--expect-pane", "%77")
        self.assertEqual((1, f"CLOSE_REFUSED:{self.rid}|not_tracked_pane\n"),
                         (rc, out))
        rc, out, _ = self._main(self.rid, "--expect-pane", VIEWER)
        self.assertEqual(0, rc, out)
        rc, out, _ = self._main(self.rid)
        self.assertEqual((0, f"CLOSE_SKIPPED:{self.rid}|already_closed\n"),
                         (rc, out), "a skip is a success")

    def test_root_closes_each_frozen_record_of_the_root(self):
        seen = []
        self._patch(agent_frozen_ops, "store_records", lambda *a: (
            seen.append(a), [{"id": self.rid, "pane_id": VIEWER},
                             {"id": "0badf00d", "pane_id": ""}])[1])
        rc, out, _ = self._main("--root", str(self.root))
        self.assertEqual([("--state", "frozen", "--root", str(self.root))], seen)
        self.assertEqual(0, rc, out)
        self.assertIn(f"CLOSED:{self.rid}|{VIEWER}|minimonitor:closed", out)
        self.assertIn("CLOSE_SKIPPED:0badf00d|already_closed", out)


class ReconcileRequireDeadTests(_CloseCase):
    """`_reconcile_frozen` → the core with ``require_dead`` (t2462_1, R1/R3).

    Reconcile observes "frozen + dead" BEFORE it takes the lease. These rows
    change the world in that window and assert the respawn declines.
    """

    def setUp(self) -> None:
        super().setUp()
        self.world.panes[VIEWER]["pane_dead"] = "1"

    def reconcile(self):
        observed = agent_freeze._Observed(
            session="aitasks", window="w", pane_id=VIEWER, pane_pid=5151,
            pane_dead=True, path=str(self.root), frozen=self.rid,
            standin_ready=self.rid, record=self.rid)
        return agent_freeze._reconcile_frozen(
            {"id": self.rid, "pane_id": VIEWER}, observed,
            agent_freeze._Lease(self.rid))

    def respawns(self):
        return [e for e in self.log if e == "tmux respawn-pane"]

    def test_a_still_dead_viewer_is_respawned(self):
        self.assertEqual(f"STANDIN:{self.rid}", self.reconcile())
        self.assertEqual(1, len(self.respawns()))
        self.assert_kept()

    def test_a_viewer_restarted_before_the_lease_is_pane_live(self):
        for seam in ("reconcile_pre_lease", "respawn_in_place"):
            with self.subTest(seam=seam):
                self.setUp()
                self.pauses[seam] = lambda: self.world.panes[VIEWER].update(
                    pane_dead="0")
                self.assertEqual(f"KEEP:{self.rid}|pane_live", self.reconcile())
                self.assertEqual([], self.respawns())
                self.assertEqual(self.rid, self.world.panes[VIEWER]
                                 [agent_freeze.STANDIN_READY_OPTION],
                                 "the ready mark stays: the branch never ran")
                self.assertNotIn("store standin-respawned", self.log)
                self.assert_kept()

    def _reopen_into_new_pane(self):
        """What F's close + open does while reconcile is paused."""
        self.assertTrue(agent_freeze.close_record(self.rid).startswith("CLOSED:"))
        new = self.world.add_pane(self.world.add_window(self.sid), pane_pid="777",
                                  **{agent_freeze.FROZEN_OPTION: self.rid,
                                     agent_freeze.STANDIN_READY_OPTION: self.rid})
        _, line = agent_sessions.lease_take(self.store.sf, self.rid,
                                            owner_pid=os.getpid())
        agent_sessions.standin_respawned(
            self.store.sf, self.rid, nonce=line.rsplit("|", 1)[1], pane=new,
            pane_pid=777)
        self.new = new

    def test_a_record_moved_before_the_lease_is_kept_where_it_is(self):
        """R1: close %1, reopen into a new pane, then the stale reconcile."""
        self.pauses["reconcile_pre_lease"] = self._reopen_into_new_pane
        self.assertEqual(f"KEEP:{self.rid}|moved", self.reconcile())
        rec = self.rec()
        self.assertEqual((self.new, ""), (rec.pane_id, rec.op_nonce),
                         "the new location stays recorded; the lease released")
        lease_at = max(i for i, e in enumerate(self.log)
                       if e == "store lease-take")
        self.assertEqual([], [e for e in self.log[lease_at:]
                              if e.startswith("tmux ")], "no tmux after the lease")
        self.assertEqual(self.rid, self.world.panes[self.new]
                         [agent_freeze.STANDIN_READY_OPTION])

    def test_a_record_closed_before_the_lease_stays_closed(self):
        self.pauses["reconcile_pre_lease"] = (
            lambda: agent_freeze.close_record(self.rid))
        self.assertEqual(f"KEEP:{self.rid}|moved", self.reconcile())
        self.assertEqual(("", ""), (self.rec().pane_id, self.rec().op_nonce))

    def test_an_inconclusive_pre_read_keeps_the_location(self):
        real = self.world._v_display_message

        def _pre_read_fails(args):
            if args[-1] == "#{pane_id}\t#{pid}":
                return 1, ""
            return real(args)
        self.world._v_display_message = _pre_read_fails
        self.assertEqual(
            f"RECONCILE_FAILED:{self.rid}|outcome unknown:before_dispatch",
            self.reconcile())
        self.assertEqual([], self.respawns())
        self.assert_kept()

    def test_an_inconclusive_after_read_keeps_the_location(self):
        self.world.on_verb["if-shell"] = (
            lambda w: w.display_override.__setitem__(VIEWER, (1, "")))
        self.assertEqual(
            f"RECONCILE_FAILED:{self.rid}|outcome unknown:after_dispatch",
            self.reconcile())
        self.assertNotIn("store standin-respawned", self.log)
        self.assert_kept()


class RespawnCallSitePinTests(unittest.TestCase):
    """``require_dead`` is True from `_reconcile_frozen` and from nowhere else.

    The freezing, restore-rollback and aborting rows must keep replacing a LIVE
    restore process; one stray True would turn their rollback into a no-op.
    """

    def test_every_call_names_require_dead_and_only_recovery_says_true(self):
        import ast
        tree = ast.parse(Path(agent_freeze.__file__).read_text())
        seen: dict[str, list] = {}
        for fn in ast.walk(tree):
            if not isinstance(fn, ast.FunctionDef):
                continue
            for node in ast.walk(fn):
                if (isinstance(node, ast.Call)
                        and getattr(node.func, "id", "") == "_respawn_standin"):
                    kw = {k.arg: k.value for k in node.keywords}
                    self.assertIn("require_dead", kw, fn.name)
                    self.assertIsInstance(kw["require_dead"], ast.Constant, fn.name)
                    seen.setdefault(fn.name, []).append(kw["require_dead"].value)
        self.assertEqual({"_reconcile_frozen": [True]},
                         {k: v for k, v in seen.items() if True in v})
        self.assertTrue({"_reconcile_freezing", "_reconcile_restoring",
                         "_reconcile_aborting"} <= set(seen), seen)

    def test_the_handlers_hand_the_flag_to_the_core(self):
        got = []

        def _core(pane, rid, nonce, *, require_dead, command_for):
            got.append(require_dead)
            return agent_frozen_ops.Outcome("respawned", pane, 1, "")
        prev = agent_frozen_ops.respawn_standin_in_place
        agent_frozen_ops.respawn_standin_in_place = _core
        self.addCleanup(setattr, agent_frozen_ops, "respawn_standin_in_place", prev)
        prev_pause = agent_frozen_ops.pause_at
        agent_frozen_ops.pause_at = lambda name: None
        self.addCleanup(setattr, agent_frozen_ops, "pause_at", prev_pause)
        observed = agent_freeze._Observed(
            session="s", window="w", pane_id="%1", pane_pid=1, pane_dead=True,
            path="/", frozen="7f3a2c1d", standin_ready="", record="7f3a2c1d")
        agent_freeze._reconcile_frozen({"id": "7f3a2c1d"}, observed,
                                       _FixedLease("n"))
        agent_freeze._respawn_standin("%1", "7f3a2c1d", _FixedLease("n"),
                                      require_dead=False)
        self.assertEqual([True, False], got)



# --- the instance-bound drop (t2528) -------------------------------------------


class BoundDropTests(_CloseCase):
    """`drop <id> --expect-pane … --expect-standin-pid …`: only the approved
    frozen instance, only its pane, and only on a positive kill acknowledgement.

    The world is close's: the viewer `%1` (stand-in pid 5151) shares its
    window with a managed minimonitor, and a bystander pane lives elsewhere.
    """

    PID = 5151

    def drop(self, **kw):
        kw.setdefault("expect_pane", VIEWER)
        kw.setdefault("expect_standin_pid", self.PID)
        return agent_freeze.drop_record(self.rid, **kw)

    def assert_record_kept(self):
        rec = self.rec()
        self.assertIsNotNone(rec, "the record survives")
        self.assertEqual("", rec.op_nonce, "and the lease is released")
        self.assertNotIn("store drop", self.log, "no store delete")

    def kill_dispatches(self):
        """The viewer kills — not the keepalive's own guarded stop (t2495)."""
        return [c for c in self.world.calls
                if c and c[0] == "if-shell" and "kill" in c[-1]
                and agent_frozen_ops.KEEPALIVE_OPTION not in c[-2]]

    # -- the happy path ------------------------------------------------------

    def test_matching_instance_is_dropped_pane_only(self):
        self.assertEqual(f"DROPPED:{self.rid}", self.drop())
        self.assertIsNone(self.rec(), "record deleted")
        self.assertNotIn(VIEWER, self.world.panes, "viewer closed")
        self.assertIn(self.mm, self.world.panes,
                      "the minimonitor is left to its own solitude auto-close")
        self.assertNotIn("kill-window",
                         [c[0] for c in self.world.calls if c],
                         "never kill-window")
        (dispatch,) = self.kill_dispatches()
        cond, branch = dispatch[-2], dispatch[-1]
        self.assertEqual(
            f"#{{&&:#{{==:#{{{agent_freeze.FROZEN_OPTION}}},{self.rid}}},"
            f"#{{&&:#{{==:#{{pane_pid}},{self.PID}}},"
            f"#{{==:#{{window_id}},{self.win}}}}}}}", cond)
        pieces = branch.split(" ; ")
        self.assertEqual(f"kill-pane -t {VIEWER}", pieces[0])
        self.assertTrue(pieces[-1].startswith(
            "set-option -s " + agent_frozen_ops.KILL_ACK_OPTION_PREFIX),
            "the ack is the branch's LAST command")
        self.assertEqual({}, self.world.server_options, "ack unset after read")

    def test_skip_harvest_is_forwarded(self):
        self.assertEqual(f"DROPPED:{self.rid}", self.drop(skip_harvest=True))
        self.assertEqual([], self.harvest_calls)

    def test_ack_name_is_unique_per_call(self):
        names = set()
        real = agent_frozen_ops.secrets.token_hex
        self._patch(agent_frozen_ops.secrets, "token_hex",
                    lambda n: (names.add(real(n)) or sorted(names)[-1]))
        for _ in range(3):
            agent_frozen_ops.kill_standin_acked(
                "%424242", record_id=self.rid, pid=1, window_id="@1")
        self.assertEqual(3, len(names))

    # -- refused before anything is touched (0c) -----------------------------

    def test_completed_in_place_restore_is_refused_before_harvest(self):
        rec = self.rec()
        rec.state = agent_sessions.STATE_LIVE   # restore_confirm's result
        self.world.panes[VIEWER][agent_freeze.FROZEN_OPTION] = ""
        self.assertEqual(f"DROP_REFUSED:{self.rid}|not_frozen", self.drop())
        self.assertEqual([], self.harvest_calls, "harvest never ran")
        self.assert_record_kept()
        self.assertIn(VIEWER, self.world.panes)
        self.assertEqual([], self.kill_dispatches())

    def test_same_id_refreeze_is_refused(self):
        line = self.drop(expect_standin_pid=4321)
        self.assertEqual(f"DROP_REFUSED:{self.rid}|instance_changed", line)
        self.assertEqual([], self.harvest_calls)
        self.assert_record_kept()

    def test_other_pane_is_refused(self):
        line = self.drop(expect_pane="%77")
        self.assertEqual(f"DROP_REFUSED:{self.rid}|instance_changed", line)
        self.assert_record_kept()

    def test_live_pane_facts_must_match(self):
        for key, value in ((agent_freeze.FROZEN_OPTION, "deadbeef"),
                           ("pane_pid", "6000"), ("pane_dead", "1")):
            with self.subTest(key=key):
                saved = self.world.panes[VIEWER][key]
                self.world.panes[VIEWER][key] = value
                try:
                    line = self.drop()
                finally:
                    self.world.panes[VIEWER][key] = saved
                self.assertEqual(
                    f"DROP_REFUSED:{self.rid}|instance_changed", line)
                self.assert_record_kept()
        self.assertEqual([], self.kill_dispatches())

    def test_viewer_gone_is_refused(self):
        self.world.panes.pop(VIEWER)
        self.assertEqual(f"DROP_REFUSED:{self.rid}|instance_changed",
                         self.drop())
        self.assert_record_kept()

    def test_unreachable_tmux_fails_without_touching_anything(self):
        self.world.display_override[VIEWER] = (1, "")
        self.assertEqual(f"DROP_FAILED:{self.rid}|instance:unverified",
                         self.drop())
        self.assertEqual([], self.harvest_calls)
        self.assert_record_kept()

    # -- revalidated after harvest (0d) --------------------------------------

    def _during_harvest(self, change):
        real = agent_freeze._harvest_record

        def _harvest(record_id, timeout):
            out = real(record_id, timeout)
            change()
            return out
        self._patch(agent_freeze, "_harvest_record", _harvest)

    def test_viewer_lost_during_harvest(self):
        self._during_harvest(lambda: self.world._v_kill_pane(
            ["kill-pane", "-t", VIEWER]))
        self.assertEqual(f"DROP_REFUSED:{self.rid}|instance_changed",
                         self.drop())
        self.assert_record_kept()
        self.assertEqual([], self.kill_dispatches())

    def test_viewer_unstamped_during_harvest(self):
        self._during_harvest(lambda: self.world.panes[VIEWER].__setitem__(
            agent_freeze.FROZEN_OPTION, ""))
        self.assertEqual(f"DROP_REFUSED:{self.rid}|instance_changed",
                         self.drop())
        self.assert_record_kept()
        self.assertIn(VIEWER, self.world.panes)

    def test_viewer_pid_replaced_during_harvest(self):
        self._during_harvest(lambda: self.world.panes[VIEWER].__setitem__(
            "pane_pid", "6001"))
        self.assertEqual(f"DROP_REFUSED:{self.rid}|instance_changed",
                         self.drop())
        self.assert_record_kept()
        self.assertIn(VIEWER, self.world.panes)

    def test_record_restored_during_harvest(self):
        self._during_harvest(lambda: setattr(
            self.store.sf.by_id(self.rid), "state", agent_sessions.STATE_LIVE))
        self.assertEqual(f"DROP_REFUSED:{self.rid}|not_frozen", self.drop())
        self.assertIn(VIEWER, self.world.panes)

    # -- the acknowledged kill (5 / 0e) --------------------------------------

    def test_viewer_killed_out_of_band_before_dispatch(self):
        self.pauses["drop_expect_pre_kill"] = lambda: self.world._v_kill_pane(
            ["kill-pane", "-t", VIEWER])
        line = self.drop()
        self.assertEqual(f"DROP_FAILED:{self.rid}|kill:not-fired:no ack", line)
        self.assert_record_kept()

    def test_server_restart_before_readback(self):
        # Armed at the kill, so the keepalive's own setup read-backs (also
        # `show-options`, t2495) run on the original server.
        self.pauses["drop_expect_pre_kill"] = lambda: self.world.on_verb.__setitem__(
            "show-options", lambda w: w.restart_server())
        line = self.drop()
        self.assertEqual(f"DROP_FAILED:{self.rid}|kill:not-fired:no ack", line)
        self.assert_record_kept()

    def test_condition_mismatch_at_dispatch(self):
        self.world.before_dispatch = lambda w: w.panes[VIEWER].__setitem__(
            "pane_pid", "6002")
        line = self.drop()
        self.assertEqual(f"DROP_FAILED:{self.rid}|kill:not-fired:no ack", line)
        self.assertIn(VIEWER, self.world.panes)
        self.assert_record_kept()

    def test_viewer_moved_to_another_window_after_revalidation(self):
        other = self.world.add_window(self.sid)
        self.world.add_pane(other, pane_pid="7100")
        self.pauses["drop_expect_pre_kill"] = (
            lambda: self.world.move_pane(VIEWER, other))
        line = self.drop()
        self.assertEqual(f"DROP_FAILED:{self.rid}|kill:not-fired:no ack", line)
        self.assertIn(VIEWER, self.world.panes, "not killed in its new window")
        self.assert_record_kept()

    def test_kill_refused_leaves_everything(self):
        self.world.kill_ok = False
        line = self.drop()
        self.assertEqual(f"DROP_FAILED:{self.rid}|kill:not-fired:no ack", line)
        self.assertIn(VIEWER, self.world.panes)
        self.assert_record_kept()

    def _join_at(self, stage):
        elsewhere = self.world.add_window(self.world.add_session("incoming"))
        incoming = self.world.add_pane(elsewhere, pane_pid="7200")
        self.pauses[stage] = lambda: self.world.move_pane(incoming, self.win)
        self.assertEqual(f"DROPPED:{self.rid}", self.drop())
        self.assertNotIn(VIEWER, self.world.panes)
        self.assertIn(incoming, self.world.panes, "the joined pane survives")
        self.assertIn(self.mm, self.world.panes, "and so does the minimonitor")

    def test_pane_joined_after_revalidation_survives(self):
        self._join_at("drop_expect_post_revalidate")

    def test_pane_joined_right_before_the_kill_survives(self):
        self._join_at("drop_expect_pre_kill")

    def test_viewer_as_the_last_pane_holds_the_server_for_the_readback(self):
        self.world._v_kill_pane(["kill-pane", "-t", self.bystander])
        self.world._v_kill_pane(["kill-pane", "-t", self.mm])
        self.assertEqual(f"DROPPED:{self.rid}", self.drop())
        verbs = [c[0] for c in self.world.calls if c]
        ack_read = max(i for i, v in enumerate(verbs) if v == "show-options"
                       and "-sqv" in self.world.calls[i])
        keepalive = next(i for i, c in enumerate(self.world.calls)
                         if ";" in c and c[0] == "new-session")
        self.assertLess(keepalive, ack_read, "keepalive up before the kill")

    def test_keepalive_failure_kills_nothing(self):
        self.world._v_kill_pane(["kill-pane", "-t", self.bystander])
        self.world._v_kill_pane(["kill-pane", "-t", self.mm])
        self.world.new_session_rc = 1
        line = self.drop()
        self.assertTrue(line.startswith(f"DROP_FAILED:{self.rid}|keepalive:"),
                        line)
        self.assertIn(VIEWER, self.world.panes)
        self.assert_record_kept()

    # -- the bare drop is unchanged -------------------------------------------

    def test_bare_drop_takes_no_new_step(self):
        """The bare path's own behaviour is pinned by `DropVerbTests` on the
        scripted fake; here only that it never reaches the t2528 helpers."""
        seen = []
        self._patch(agent_frozen_ops, "standin_identity",
                    lambda *a: seen.append(a) or ("match", self.win))
        self._patch(agent_frozen_ops, "kill_standin_acked",
                    lambda *a, **k: seen.append(k) or ("killed", ""))
        agent_freeze.drop_record(self.rid)
        self.assertEqual([], seen)
        self.assertEqual([], [c for c in self.world.calls
                              if c and c[0] == "show-options" and "-sqv" in c])

    def test_one_expectation_without_the_other_is_a_programming_error(self):
        with self.assertRaises(ValueError):
            agent_freeze.drop_record(self.rid, expect_pane=VIEWER)
        with self.assertRaises(ValueError):
            agent_freeze.drop_record(self.rid, expect_standin_pid=self.PID)


class DropGrammarTests(unittest.TestCase):
    """`drop <id> [--skip-harvest] [--expect-pane %N --expect-standin-pid N]`."""

    RID = "7f3a2c1d"

    def parse(self, *argv):
        return agent_freeze._parse_drop_args(list(argv))

    def test_the_old_grammar_is_unchanged(self):
        self.assertEqual((self.RID, False, "", 0), self.parse(self.RID))
        self.assertEqual((self.RID, True, "", 0),
                         self.parse(self.RID, "--skip-harvest"))
        # A non-canonical id still reaches drop_record, as it always did.
        self.assertEqual(("x", False, "", 0), self.parse("x"))

    def test_expect_pair(self):
        self.assertEqual(
            (self.RID, False, "%12", 345),
            self.parse(self.RID, "--expect-pane", "%12",
                       "--expect-standin-pid", "345"))
        self.assertEqual(
            (self.RID, True, "%12", 345),
            self.parse(self.RID, "--expect-standin-pid", "345",
                       "--skip-harvest", "--expect-pane", "%12"))

    def test_usage_errors(self):
        for argv in (
            (),
            (self.RID, "--expect-pane", "%12"),
            (self.RID, "--expect-standin-pid", "3"),
            (self.RID, "--expect-pane", "%12", "--expect-pane", "%13",
             "--expect-standin-pid", "3"),
            (self.RID, "--expect-pane", "12", "--expect-standin-pid", "3"),
            (self.RID, "--expect-pane", "%12", "--expect-standin-pid", "0"),
            (self.RID, "--expect-pane", "%12", "--expect-standin-pid", "-3"),
            (self.RID, "--expect-pane", "%12", "--expect-standin-pid", "x"),
            (self.RID, "--expect-pane", "%12", "--expect-standin-pid"),
            (self.RID, "--skip-harvest", "--skip-harvest"),
            (self.RID, "--bogus"),
            ("not-an-id", "--expect-pane", "%12", "--expect-standin-pid", "3"),
        ):
            with self.subTest(argv=argv):
                self.assertIsNone(self.parse(*argv))

    def test_main_exits_2_on_a_usage_error(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            rc = agent_freeze.main(["drop", self.RID, "--expect-pane", "%1"])
        self.assertEqual(2, rc)
        self.assertIn("--expect-standin-pid", err.getvalue())


if __name__ == "__main__":
    unittest.main(verbosity=2)
