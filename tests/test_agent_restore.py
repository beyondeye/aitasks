"""Unit tests for the restore coordinator (`lib/agent_restore.py`, t1705_5).

No tmux, no real store, no agent binaries: the store wrapper and the tmux
gateway are swapped in place on the SHARED module (`lib/agent_frozen_ops.py`,
t1738) exactly as `tests/test_agent_frozen_ops.py` documents —
``agent_frozen_ops.store = fake`` / ``agent_frozen_ops._TMUX = fake``. That is
also why nothing here may import those names directly: an import-time alias
binds the original object and silently bypasses the swap.

The `restore_ack_grace` block below is **written before the accessor exists**
(the `assert_grace_seam_effective` pre-phase mitigation). It is the guard for a
defect that already happened once in planning: the live suite's most important
negative assertion — "on a session mismatch the 20 s liveness fallback must NOT
fire" — was specified against a grace that no test could shorten, because
`RESTORE_ACK_GRACE` was a hardcoded module constant with no config and no env
override. That assertion would have passed **vacuously**, testing nothing, while
reading like coverage. Pinning the precedence here is what makes the live
assertion mean something.

Run: python3 tests/test_agent_restore.py
"""

from __future__ import annotations

import os
import re
import sys
import tempfile
import types
import unittest
import unittest.mock
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts"))
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts" / "lib"))

os.environ.pop("TMUX", None)
os.environ.pop("TMUX_PANE", None)

import agent_frozen_ops as ops  # noqa: E402

#: The shipped default, duplicated from the contract rather than read back from
#: the module — importing the constant to assert against itself would pin
#: nothing. If this ever legitimately changes, this line must change too.
DEFAULT_GRACE = 20.0


class _EnvGuard:
    """Set/clear env vars for one block and restore them exactly afterwards."""

    def __init__(self, **values: str | None) -> None:
        self._values = values
        self._saved: dict[str, str | None] = {}

    def __enter__(self):
        for key, value in self._values.items():
            self._saved[key] = os.environ.get(key)
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        return self

    def __exit__(self, *exc):
        for key, value in self._saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        return False


def _root_with_config(tmp: str, body: str | None) -> str:
    """A project root whose `project_config.yaml` holds `body` (or has none)."""
    meta = Path(tmp) / "aitasks" / "metadata"
    meta.mkdir(parents=True, exist_ok=True)
    if body is not None:
        (meta / "project_config.yaml").write_text(body, encoding="utf-8")
    return tmp


class TestRestoreAckGracePrecedence(unittest.TestCase):
    """`restore_ack_grace()` — env seam > project config > default.

    The env seam is gated on `AITASKS_TEST_MODE=1` for the same reason
    `agent_sessions._stale_op_grace` is: a stray `AITASKS_RESTORE_ACK_GRACE` in
    a developer's shell must never reconfigure a real coordinator's ack window.
    """

    def test_default_when_nothing_is_set(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = _root_with_config(tmp, None)
            with _EnvGuard(AITASKS_TEST_MODE=None, AITASKS_RESTORE_ACK_GRACE=None):
                self.assertEqual(DEFAULT_GRACE, ops.restore_ack_grace(root))

    def test_config_value_is_used_when_no_env_seam(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = _root_with_config(tmp, "frozen:\n  restore_ack_grace: 7.5\n")
            with _EnvGuard(AITASKS_TEST_MODE=None, AITASKS_RESTORE_ACK_GRACE=None):
                self.assertEqual(7.5, ops.restore_ack_grace(root))

    def test_env_seam_wins_over_config_under_test_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = _root_with_config(tmp, "frozen:\n  restore_ack_grace: 7.5\n")
            with _EnvGuard(AITASKS_TEST_MODE="1", AITASKS_RESTORE_ACK_GRACE="3"):
                self.assertEqual(3.0, ops.restore_ack_grace(root))

    def test_env_seam_is_IGNORED_without_test_mode(self):
        """The gate is the whole point: without it a stray shell var reconfigures
        a live coordinator, and reconcile could liveness-confirm a restore the
        coordinator is still polling for."""
        with tempfile.TemporaryDirectory() as tmp:
            root = _root_with_config(tmp, None)
            with _EnvGuard(AITASKS_TEST_MODE=None, AITASKS_RESTORE_ACK_GRACE="3"):
                self.assertEqual(DEFAULT_GRACE, ops.restore_ack_grace(root))
            with _EnvGuard(AITASKS_TEST_MODE="0", AITASKS_RESTORE_ACK_GRACE="3"):
                self.assertEqual(DEFAULT_GRACE, ops.restore_ack_grace(root))

    def test_non_positive_env_falls_back_to_default(self):
        """0 would make every restore liveness-confirm instantly — the one value
        a test could set by accident and never notice."""
        with tempfile.TemporaryDirectory() as tmp:
            root = _root_with_config(tmp, None)
            for bad in ("0", "-1", "-0.5"):
                with self.subTest(value=bad):
                    with _EnvGuard(AITASKS_TEST_MODE="1", AITASKS_RESTORE_ACK_GRACE=bad):
                        self.assertEqual(DEFAULT_GRACE, ops.restore_ack_grace(root))

    def test_unparseable_env_falls_back_to_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = _root_with_config(tmp, None)
            for bad in ("", "abc", "3s"):
                with self.subTest(value=bad):
                    with _EnvGuard(AITASKS_TEST_MODE="1", AITASKS_RESTORE_ACK_GRACE=bad):
                        self.assertEqual(DEFAULT_GRACE, ops.restore_ack_grace(root))

    def test_non_positive_and_unparseable_config_fall_back_to_default(self):
        for body in (
            "frozen:\n  restore_ack_grace: 0\n",
            "frozen:\n  restore_ack_grace: -4\n",
            "frozen:\n  restore_ack_grace: nope\n",
            "frozen:\n  capture_max_lines: 10\n",   # section present, key absent
            "verify_build: true\n",                  # no frozen section at all
        ):
            with self.subTest(body=body):
                with tempfile.TemporaryDirectory() as tmp:
                    root = _root_with_config(tmp, body)
                    with _EnvGuard(AITASKS_TEST_MODE=None, AITASKS_RESTORE_ACK_GRACE=None):
                        self.assertEqual(DEFAULT_GRACE, ops.restore_ack_grace(root))

    def test_unreadable_config_degrades_to_default_rather_than_raising(self):
        """This runs mid-restore. A malformed project config must not abort a
        transaction that has already respawned the user's agent pane."""
        with tempfile.TemporaryDirectory() as tmp:
            root = _root_with_config(tmp, "frozen: [this is not a mapping\n")
            with _EnvGuard(AITASKS_TEST_MODE=None, AITASKS_RESTORE_ACK_GRACE=None):
                self.assertEqual(DEFAULT_GRACE, ops.restore_ack_grace(root))


class TestGraceIsSharedWithReconcile(unittest.TestCase):
    """Coordinator and reconcile must not be able to disagree about the grace.

    If they did, reconcile could liveness-confirm a restore whose coordinator is
    still polling — the record moves to `live` behind the coordinator's back and
    its next verb fails `NONCE_MISMATCH`.
    """

    def test_agent_freeze_reads_the_shared_accessor_not_a_local_constant(self):
        import agent_freeze

        self.assertFalse(
            hasattr(agent_freeze, "RESTORE_ACK_GRACE"),
            "agent_freeze must not keep a local RESTORE_ACK_GRACE constant — the "
            "grace moved to agent_frozen_ops (B6) so agent_restore need not import "
            "the repair module. A surviving local constant means the call site was "
            "not switched and the two engines can drift.",
        )

    def test_accessor_is_reachable_through_the_shared_module(self):
        self.assertTrue(
            callable(getattr(ops, "restore_ack_grace", None)),
            "restore_ack_grace must live on agent_frozen_ops so BOTH engines can "
            "reach it without importing each other.",
        )


class _RecordingStore:
    """Stands in for the `aitask_agent_sessions.sh` wrapper invocation."""

    def __init__(self, answers=None, rc: int = 0, out: str = "") -> None:
        self.calls: list[tuple[str, ...]] = []
        self.answers = answers or {}
        self.rc = rc
        self.out = out

    def __call__(self, *argv: str, timeout: float = 20.0):
        self.calls.append(tuple(argv))
        verb = argv[0] if argv else ""
        if verb in self.answers:
            return self.answers[verb]
        return self.rc, self.out

    def verbs(self) -> list[str]:
        return [c[0] for c in self.calls if c]


class _FakeTmux:
    """Records gateway argv and replays one scripted answer."""

    def __init__(self, rc: int = 0, out: str = "") -> None:
        self.calls: list[list[str]] = []
        self.rc = rc
        self.out = out

    def run(self, args, timeout=None):
        self.calls.append(list(args))
        return self.rc, self.out


class _SwapMixin:
    """Install the seams the SHARED module documents.

    ``agent_frozen_ops.store`` and ``agent_frozen_ops._TMUX`` are swapped in
    place; `agent_restore` reaches both through the module, so one swap
    redirects it too. If a future edit import-aliased either name, these swaps
    would silently stop applying — `tests/test_agent_frozen_ops.py` fails on
    exactly that, for this module by name.
    """

    def swap_store(self, fake):
        prev = ops.store
        ops.store = fake
        self.addCleanup(setattr, ops, "store", prev)
        return fake

    def swap_tmux(self, fake):
        prev = ops._TMUX
        ops._TMUX = fake
        self.addCleanup(setattr, ops, "_TMUX", prev)
        # A successful same-pane restore tops up its companion (t2039) through
        # `maybe_spawn_minimonitor`, whose gateway is `agent_launch_utils._TMUX`
        # — NOT the one swapped above. A test that does not patch the spawner
        # must still never reach a real tmux server through it.
        prev_launch = agent_launch_utils._TMUX
        agent_launch_utils._TMUX = _NoServer()
        self.addCleanup(setattr, agent_launch_utils, "_TMUX", prev_launch)
        return fake


class _NoServer:
    """`agent_launch_utils`' gateway in unit tests: every call fails."""

    def run(self, args, timeout=None):
        return 1, ""

    def spawn(self, args, **kwargs):
        return None


import agent_launch_utils  # noqa: E402
import agent_restore  # noqa: E402  (after the seam helpers, for readability)


def _rec(**overrides) -> dict:
    """A `frozen` record as `store show` returns it (all values are strings)."""
    base = {
        "id": "7f3a2c1d",
        "root": str(REPO_ROOT),
        "window": "agent-pick-1705",
        "pane_id": "%104",
        "pane_pid": "41233",
        "session": "aitasks",
        "operation": "pick",
        "task_id": "1705",
        "agent_string": "claudecode/opus5",
        "agent_kind": "claudecode",
        "codeagent_session_id": "sess-abc",
        "transcript_path": "",
        "state": "frozen",
        "state_at": "2026-09-08T10:00:00Z",
        "op_nonce": "",
        "op_owner_pid": "0",
        "launch_pid": "0",
        "standin_pid": "9999",
        "restore_attempts": "0",
        "restore_mode": "",
        "ack": "",
        "last_error": "",
    }
    base.update({k: str(v) for k, v in overrides.items()})
    return base


class _ScriptedTmux:
    """Records gateway argv and answers by the ARITY of the requested format.

    `_FakeTmux` replays one answer for every call, which stops working the
    moment more than one `display-message` shape is in play — and three of them
    are: `pane_facts` asks for 10 fields, `probe_pane` for 3, `pane_location`
    for 2, and `respawn_if_stamped` for 2 (its pre-read: pane id + server pid)
    then 5 (its after-read). Two reads sharing an arity are scripted as a LIST,
    consumed in call order. A fake that dispatched on the SUBCOMMAND would hand every one
    of them the same string, and each parser validates field count, so four of
    the five would read as "gone" and silently divert the test into a branch it
    was not written for.

    Arity is the right key precisely because it is what the real parsers
    validate; it also needs no new module constants, so this fake keeps working
    against code that predates them. For the same reason an UNSCRIPTED arity
    raises whenever ``answers`` is non-empty (t1783): a scripted fake that
    quietly answered ``(0, "")`` would send a helper whose read grew a field
    down its "gone" branch, and the test would pass for the wrong reason.

    ``answers`` maps arity -> ``(rc, out)`` or a list of them consumed in order
    (the last one repeats). ``{token}`` in an ``out`` is replaced with the
    per-call token this fake scraped from the most recent `if-shell` command,
    which is the only way a test can spell the success case: the token is minted
    inside the helper.
    """

    #: Everything not covered by `answers`.
    DEFAULT = (0, "")

    def __init__(self, answers=None) -> None:
        self.calls: list[list[str]] = []
        self.answers = dict(answers or {})
        self.last_token = ""

    def _arity(self, args) -> int:
        if not args or args[0] != "display-message":
            return -1
        return len(args[-1].split("\t"))

    def run(self, args, timeout=None):
        self.calls.append(list(args))
        if args and args[0] == "if-shell":
            marker = "@aitask_respawn_token "
            tail = args[-1]
            if marker in tail:
                self.last_token = tail.split(marker, 1)[1].split()[0].strip("'\"")
        arity = self._arity(args)
        if arity >= 0 and self.answers and arity not in self.answers:
            raise AssertionError(
                f"unscripted display-message arity {arity}: {args}")
        answer = self.answers.get(arity, self.DEFAULT)
        if isinstance(answer, list):
            answer = answer[0] if len(answer) == 1 else answer.pop(0)
        rc, out = answer
        return rc, out.replace("{token}", self.last_token)

    # --- readers used by the assertions ------------------------------------

    def verbs(self) -> list[str]:
        return [c[0] for c in self.calls if c]

    def destructive(self) -> list[list[str]]:
        """Every call that could replace or end what is running in a pane.

        An `if-shell` counts by its BRANCH: the guarded stamp / attempt-mark
        clears a successful restore issues (t1875) are `if-shell` dispatches too,
        but a `set-option -pu` cannot touch a pane's process.
        """
        return [c for c in self.calls if c and (
            c[0] in ("respawn-pane", "kill-pane", "kill-window")
            or (c[0] == "if-shell" and any(
                verb in c[-1] for verb in ("respawn-pane", "kill-pane", "kill-window"))))]


#: A `probe_pane` answer: present, and stamped with `_rec()`'s own record id.
_PROBE_OURS = (0, "%104\t7f3a2c1d\t0")
#: Present, but the `%N` was recycled and now carries somebody else's stamp.
_PROBE_STRANGER = (0, "%104\tf00dfeed\t0")
#: `window_facts` (7 fields) of the respawned stand-in pane, after the restore.
_WINDOW_FACTS_REUSED = (0, "%104\t51000\taitasks\tagent-pick-1705\t@12\t\t")
#: `window_facts` of the NEW window's pane after a gone-pane restore: the
#: read-back the success clear ends with (t2062) finds nothing of the record.
_WINDOW_FACTS_NEW = (0, "%900\t51000\taitasks\tagent-pick-1705\t@13\t\t")
#: `pane_facts` (10 fields) for the poll loop, and `pane_location` (2 fields).
_FACTS_10 = (0, "aitasks\tagent-pick-1705\t%900\t51000\t0\t/tmp\t7f3a2c1d\t7f3a2c1d\t\tsess-abc")
_LOCATION_NEW = (0, "%900\t51000")



#: The `_ScriptedTmux` answer set for "the recorded stand-in is ours and alive,
#: and the atomic dispatch fires" — the happy path every pre-t1773 fixture was
#: written against when a single 2-field answer still served every read.
_TMUX_OURS_AND_FIRES = {
    3: _PROBE_OURS,                              # probe_pane: present, ours
    2: (0, "%104\t9999"),                        # pre-read: pane present, server pid (t1783)
    5: (0, "{token}\t%104\t51000\t9999\t7f3a2c1d"),   # after-read: our token, new pid, our stamp
    10: (0, "aitasks\tagent-pick-1705\t%104\t51000\t0\t/tmp"
            "\t7f3a2c1d\t7f3a2c1d\t\tsess-abc"),  # pane_facts
    7: _WINDOW_FACTS_REUSED,                     # window_facts: the companion top-up (t2039)
}


def _dispatch_argv(tmux) -> list[str]:
    """The single RESPAWN `if-shell` this restore issued; fails loudly otherwise.

    A successful restore also issues guarded stamp/attempt-mark clears (t1875) —
    `if-shell` dispatches too, but ones that can never replace a pane's process —
    so the respawn is picked by its branch, not by being the only `if-shell`.
    """
    dispatches = [c for c in tmux.calls
                  if c and c[0] == "if-shell" and "respawn-pane" in c[-1]]
    assert len(dispatches) == 1, (
        f"expected exactly one respawn if-shell, got {len(dispatches)}")
    return dispatches[0]

class TestPreflightsWriteNothing(_SwapMixin, unittest.TestCase):
    """The two preflight refusals must not touch the store.

    Both are reachable by a user pressing a key on a record that simply cannot
    be resumed. If either wrote, the record would leave `frozen` — bumping
    `restore_attempts`, minting a lease, and (worst) putting a record into
    `restoring` with nothing ever launched, which reconcile then has to unwind.
    Doing nothing is the correct outcome: the capture stays, the stand-in stays.
    """

    def test_no_session_writes_nothing_and_issues_no_tmux(self):
        store = self.swap_store(_RecordingStore())
        tmux = self.swap_tmux(_FakeTmux())
        rec = _rec(codeagent_session_id="")
        with unittest.mock.patch.object(agent_restore, "_reread", return_value=rec):
            result = agent_restore.restore("7f3a2c1d")
        self.assertFalse(result.ok)
        self.assertEqual("no_session", result.outcome)
        self.assertEqual("RESTORE_FAILED:7f3a2c1d|no_session", result.line)
        self.assertEqual([], store.calls, "no_session must write NOTHING to the store")
        self.assertEqual([], tmux.calls, "no_session must issue no tmux command")

    def test_an_unusable_stored_id_is_no_session_or_task(self):
        """Records are read verbatim (t2067): a stored id of whitespace or with
        a line break in it arrives as such and is refused like a blank — never
        launched as `--resume-session " "` or `/aitask-pick \\n1705`."""
        for value in (" ", "\nsess-abc", "sess-abc\u2028", " sess-abc"):
            with self.subTest(value=value):
                store = self.swap_store(_RecordingStore())
                tmux = self.swap_tmux(_FakeTmux())
                rec = _rec(codeagent_session_id=value, task_id=value)
                self.assertEqual(("no_session", "no_task_id"),
                                 (agent_restore.resume_blocker(rec),
                                  agent_restore.repick_blocker(rec)))
                self.assertEqual((None, None), (agent_restore.build_resume_argv(rec),
                                                agent_restore.build_repick_argv(rec)))
                with unittest.mock.patch.object(agent_restore, "_reread",
                                                return_value=rec):
                    lines = [agent_restore.restore("7f3a2c1d").line,
                             agent_restore.restore("7f3a2c1d", repick=True).line]
                self.assertEqual(["RESTORE_FAILED:7f3a2c1d|no_session",
                                  "RESTORE_FAILED:7f3a2c1d|no_task_id"], lines)
                self.assertEqual(([], []), (store.calls, tmux.calls))

    def test_unresolvable_binary_writes_nothing(self):
        """A failed `--dry-run` probe IS the binary check — there is no second
        `shutil.which` path to keep in sync with the wrapper."""
        store = self.swap_store(_RecordingStore())
        tmux = self.swap_tmux(_FakeTmux())
        rec = _rec()
        with unittest.mock.patch.object(agent_restore, "_reread", return_value=rec), \
             unittest.mock.patch.object(agent_restore, "build_resume_argv",
                                        return_value=None):
            result = agent_restore.restore("7f3a2c1d")
        self.assertFalse(result.ok)
        self.assertEqual("binary", result.outcome)
        self.assertEqual([], store.calls, "binary preflight must write NOTHING")
        self.assertEqual([], tmux.calls)

    def test_opencode_resume_is_refused_before_any_write(self):
        store = self.swap_store(_RecordingStore())
        rec = _rec(agent_kind="opencode", agent_string="opencode/openai_gpt_5_2")
        with unittest.mock.patch.object(agent_restore, "_reread", return_value=rec):
            result = agent_restore.restore("7f3a2c1d")
        self.assertFalse(result.ok)
        self.assertEqual("resume_unsupported", result.outcome)
        self.assertEqual([], store.calls)

    def test_repick_without_a_task_id_writes_nothing(self):
        store = self.swap_store(_RecordingStore())
        rec = _rec(task_id="")
        with unittest.mock.patch.object(agent_restore, "_reread", return_value=rec):
            result = agent_restore.restore("7f3a2c1d", repick=True)
        self.assertFalse(result.ok)
        self.assertEqual("no_task_id", result.outcome)
        self.assertEqual([], store.calls)


class TestAgentKindGate(_SwapMixin, unittest.TestCase):
    """t2109: a resume runs only when the session's CLI is known AND is the CLI
    the launch would run.

    The record's `agent_kind` is the evidence for whose session the id is; the
    launch runs the stored agent string or, without one, the project's `raw`
    default. `_raw_agent_string` is patched, so nothing depends on this
    checkout's config.
    """

    RAW = "claudecode/sonnet5_5"

    def setUp(self) -> None:
        self.raw_calls: list[str] = []
        raw = unittest.mock.patch.object(
            agent_restore, "_raw_agent_string",
            side_effect=lambda root: (self.raw_calls.append(root), self.RAW)[1])
        raw.start()
        self.addCleanup(raw.stop)

    def _refused_before_any_write(self, rec, blocker):
        self.assertEqual(agent_restore.resume_blocker(rec), blocker)
        self.assertIsNone(agent_restore.build_resume_argv(rec))
        store = self.swap_store(_RecordingStore())
        tmux = self.swap_tmux(_FakeTmux())
        with unittest.mock.patch.object(agent_restore, "_reread", return_value=rec):
            result = agent_restore.restore("7f3a2c1d")
        self.assertFalse(result.ok)
        self.assertEqual(result.line, f"RESTORE_FAILED:7f3a2c1d|{blocker}")
        self.assertEqual(result.outcome, blocker.split(":", 1)[0])
        self.assertEqual(([], []), (store.calls, tmux.calls),
                         "a kind refusal must write nothing and issue no tmux")

    def test_an_unknown_kind_is_refused(self):
        self._refused_before_any_write(_rec(agent_string="", agent_kind=""),
                                       "unknown_agent")

    def test_an_explicit_string_whose_kind_was_cleared_is_refused(self):
        """Review finding 1, restore half: an unidentified replacement leaves
        the explicit string but no kind, and the string alone must not launch
        `claude --resume <B>`."""
        self._refused_before_any_write(
            _rec(agent_string="claudecode/opus5", agent_kind=""), "unknown_agent")

    def test_a_kind_only_record_of_another_cli_than_the_raw_default_is_refused(self):
        self._refused_before_any_write(_rec(agent_string="", agent_kind="codex"),
                                       "agent_mismatch:codex:claudecode")

    def test_evidence_contradicting_a_preserved_string_is_refused(self):
        self._refused_before_any_write(
            _rec(agent_string="claudecode/opus5", agent_kind="codex"),
            "agent_mismatch:codex:claudecode")

    def test_a_kind_only_record_of_the_raw_defaults_cli_resumes_with_that_string(self):
        rec = _rec(agent_string="", agent_kind="claudecode")
        self.assertEqual(agent_restore.resume_blocker(rec), "")
        with unittest.mock.patch.object(agent_restore, "resolve_dry_run_command",
                                        return_value="claude --resume sess-abc") as dry:
            self.assertEqual(agent_restore.build_resume_argv(rec),
                             "claude --resume sess-abc")
        self.assertEqual(dry.call_args.kwargs["agent_string"], self.RAW,
                         "the launch must use the string that was checked")
        self.assertEqual(dry.call_args.kwargs["extra_global_flags"],
                         ["--resume-session", "sess-abc"])
        self.assertEqual(self.raw_calls[-1], rec["root"])

    def test_an_explicit_agreeing_string_needs_no_raw_resolution(self):
        rec = _rec()
        self.assertEqual(agent_restore.resume_blocker(rec), "")
        with unittest.mock.patch.object(agent_restore, "resolve_dry_run_command",
                                        return_value="x") as dry:
            agent_restore.build_resume_argv(rec)
        self.assertEqual(dry.call_args.kwargs["agent_string"], "claudecode/opus5")
        self.assertEqual(self.raw_calls, [])

    def test_an_unresolvable_raw_default_is_reported_as_binary(self):
        self.RAW = ""
        rec = _rec(agent_string="", agent_kind="claudecode")
        self.assertEqual(agent_restore.resume_blocker(rec), "")
        self.assertIsNone(agent_restore.build_resume_argv(rec))
        store = self.swap_store(_RecordingStore())
        self.swap_tmux(_FakeTmux())
        with unittest.mock.patch.object(agent_restore, "_reread", return_value=rec):
            result = agent_restore.restore("7f3a2c1d")
        self.assertEqual(result.line, "RESTORE_FAILED:7f3a2c1d|binary")
        self.assertEqual(store.calls, [])

    def test_re_pick_ignores_the_kind(self):
        rec = _rec(agent_string="", agent_kind="")
        self.assertEqual(agent_restore.repick_blocker(rec), "")

    def test_the_ide_offer_reports_the_same_refusal(self):
        import agent_reopen
        line = agent_reopen.gone_line(_rec(agent_string="", agent_kind=""), "gone")
        self.assertEqual(line.split("|")[5:7], ["unknown_agent", "ok"])

    def test_every_refusal_has_a_sentence_and_a_next_step(self):
        cases = {
            "no_session": "no session was recorded for this agent",
            "resume_unsupported:opencode": "opencode cannot resume a session",
            "unknown_agent": "the agent CLI that ran this session is unknown",
            "agent_mismatch:codex:claudecode":
                "this is a codex session but the restore would launch claudecode",
            "something_new": "something_new",
        }
        for blocker, why in cases.items():
            with self.subTest(blocker=blocker):
                self.assertEqual(
                    agent_restore.resume_refusal_note(blocker, "1705", "P"),
                    f"cannot restore: {why} — re-pick it instead (P)")
                # The key is the caller's ACTIVE binding; none known, none named.
                self.assertEqual(
                    agent_restore.resume_refusal_note(blocker, "1705"),
                    f"cannot restore: {why} — re-pick it instead")
                self.assertEqual(
                    agent_restore.resume_refusal_note(blocker, " ", "P"),
                    f"cannot restore: {why} — it has no task id to re-pick")


class TestNonceMismatchIssuesNoTmux(_SwapMixin, unittest.TestCase):
    """`NONCE_MISMATCH` means reconcile already settled this record.

    Whatever is in that pane now belongs to whoever settled it. Issuing ANY tmux
    command from here — above all a rollback `respawn-pane -k` — would destroy
    it. Exit without touching the pane.
    """

    def test_mismatch_on_restore_launched_stops_without_tmux(self):
        store = self.swap_store(_RecordingStore(answers={
            "restore-begin": (0, "RESTORING:7f3a2c1d|deadbeef"),
            "restore-launched": (ops.EXIT_NONCE_MISMATCH, "NONCE_MISMATCH:7f3a2c1d"),
        }))
        tmux = self.swap_tmux(_ScriptedTmux(_TMUX_OURS_AND_FIRES))
        rec = _rec()
        with unittest.mock.patch.object(agent_restore, "_reread", return_value=rec), \
             unittest.mock.patch.object(agent_restore, "build_resume_argv",
                                        return_value="claude --resume sess-abc"):
            result = agent_restore.restore("7f3a2c1d")

        self.assertFalse(result.ok)
        self.assertEqual("nonce_mismatch", result.outcome)
        self.assertNotIn("restore-abort", store.verbs(),
                         "a mismatched coordinator must not abort — someone else owns it")
        self.assertNotIn("standin-respawned", store.verbs())
        self.assertEqual(
            1, len([c for c in tmux.calls if c and c[0] == "if-shell"]),
            "exactly the ONE launch dispatch — a rollback respawn here would kill "
            "whatever the settling process put in the pane")


class TestRestoreEnvDelivery(_SwapMixin, unittest.TestCase):
    """The four identity variables and the agent string reach the replacement.

    `AITASK_AGENT_STRING` is the fifth (t1802). The replacement runs the bare
    agent command out of the wrapper's `--dry-run`, which returns BEFORE the
    wrapper's own export, so the coordinator is the only thing that can hand it
    over. Every delivery test covers resume AND re-pick: both modes share the
    one `env` dict, and a later conditional must not silently drop either.
    """

    _STORE = {
        "restore-begin": (0, "RESTORING:7f3a2c1d|deadbeef"),
        "restore-launched": (0, "LAUNCHED:7f3a2c1d"),
        "restore-confirm": (0, "LIVE:7f3a2c1d|liveness"),
    }
    _MODES = ((False, "resume"), (True, "repick"))

    def _restore(self, rec, tmux_answers, *, repick, launched=None):
        self.swap_store(_RecordingStore(answers=dict(self._STORE)))
        tmux = self.swap_tmux(_ScriptedTmux(tmux_answers))
        launched = launched or unittest.mock.Mock(return_value=("%900", 51000, ""))
        with unittest.mock.patch.object(agent_restore, "_reread", return_value=rec), \
             unittest.mock.patch.object(agent_restore, "build_resume_argv",
                                        return_value="claude --resume sess-abc"), \
             unittest.mock.patch.object(agent_restore, "build_repick_argv",
                                        return_value="claude '/aitask-pick 1705'"), \
             unittest.mock.patch.object(agent_restore, "_launch_into_new_window", launched), \
             unittest.mock.patch.object(ops, "restore_ack_grace", return_value=0):
            agent_restore.restore("7f3a2c1d", repick=repick)
        return tmux, launched

    def _respawn_branch(self, rec, *, repick=False) -> str:
        tmux, _ = self._restore(rec, _TMUX_OURS_AND_FIRES, repick=repick)
        # The `-e` flags now ride INSIDE the `if-shell` branch (t1773) rather
        # than on a bare `respawn-pane` argv. Measured on tmux 3.6a: repeated
        # `-e` survives the wrapping, which is what these assertions protect.
        return _dispatch_argv(tmux)[-1]

    def test_identity_and_agent_string_e_flags_are_passed_to_respawn(self):
        for repick, mode in self._MODES:
            with self.subTest(mode=mode):
                branch = self._respawn_branch(_rec(), repick=repick)
                for name, value in (
                    ("AITASK_RESTORE_RECORD", "7f3a2c1d"),
                    ("AITASK_RESTORE_NONCE", "deadbeef"),
                    ("AITASK_RESTORE_MODE", mode),
                    ("AITASK_RESTORE_EXPECT_SESSION", "sess-abc"),
                    ("AITASK_AGENT_STRING", "claudecode/opus5"),
                ):
                    self.assertIn(f"-e {name}={value}", branch,
                                  f"{name} must reach the replacement agent on its own flag")
                self.assertEqual(5, branch.count(" -e "), "one -e flag per variable")
                self.assertIn("respawn-pane -k ", branch,
                              "the stand-in must be killed by the respawn")

    def test_a_new_window_launch_carries_the_agent_string(self):
        """The gone-pane branch has no `-e`: the env rides `_env_prefixed`."""
        gone = {3: (1, ""), 10: _FACTS_10, 2: _LOCATION_NEW, 7: _WINDOW_FACTS_NEW}
        for repick, mode in self._MODES:
            with self.subTest(mode=mode):
                _, launched = self._restore(_rec(), gone, repick=repick)
                self.assertTrue(launched.called, "a gone pane restores into a new window")
                env = launched.call_args.args[2]
                self.assertEqual("claudecode/opus5", env.get("AITASK_AGENT_STRING"))
                self.assertEqual(mode, env.get("AITASK_RESTORE_MODE"))

    def test_a_record_without_an_agent_string_delivers_only_the_four(self):
        # A string-less record must still name its CLI to be resumed (t2109),
        # and its kind must be the `raw` default's.
        with unittest.mock.patch.object(agent_restore, "_raw_agent_string",
                                        return_value="claudecode/sonnet5_5"):
            branch = self._respawn_branch(_rec(agent_string="", agent_kind="claudecode"))
        self.assertNotIn("AITASK_AGENT_STRING", branch)
        self.assertEqual(4, branch.count(" -e "))

    def test_a_malformed_agent_string_is_never_spliced_into_the_branch(self):
        """The `-e NAME=value` flags are joined into the branch UNQUOTED."""
        branch = self._respawn_branch(_rec(agent_string="bad value;x"))
        self.assertNotIn("AITASK_AGENT_STRING", branch)
        self.assertNotIn("bad value;x", branch)


class TestPlainRepickContract(_SwapMixin, unittest.TestCase):
    """The plain `restore <id> --repick` contract (t2392_2 pre-phase
    `pin_plain_repick_contract`).

    Written against the engine BEFORE "re-pick with context" was added, and
    required to pass unchanged after it: a with-context restore is opt-in, so a
    plain re-pick must deliver exactly the variables it always did, build its
    command the same way, and parse the same CLI.
    """

    # Borrowed, not inherited: inheriting would re-run that class's tests.
    _STORE = TestRestoreEnvDelivery._STORE
    _restore = TestRestoreEnvDelivery._restore
    _respawn_branch = TestRestoreEnvDelivery._respawn_branch

    _IDENTITY = {"AITASK_RESTORE_RECORD", "AITASK_RESTORE_NONCE",
                 "AITASK_RESTORE_MODE", "AITASK_RESTORE_EXPECT_SESSION"}

    @staticmethod
    def _e_names(branch: str) -> set[str]:
        return set(re.findall(r" -e ([A-Z_]+)=", branch))

    def test_plain_repick_delivers_exactly_the_identity_set_and_the_agent_string(self):
        branch = self._respawn_branch(_rec(), repick=True)
        self.assertEqual(self._IDENTITY | {"AITASK_AGENT_STRING"},
                         self._e_names(branch))
        self.assertNotIn("AITASK_RESTORE_CONTEXT", branch)
        self.assertEqual(5, branch.count(" -e "))

    def test_plain_repick_without_an_agent_string_delivers_only_the_four(self):
        branch = self._respawn_branch(_rec(agent_string="", agent_kind="claudecode"),
                                      repick=True)
        self.assertEqual(self._IDENTITY, self._e_names(branch))
        self.assertNotIn("AITASK_RESTORE_CONTEXT", branch)
        self.assertEqual(4, branch.count(" -e "))

    def test_plain_repick_new_window_env_has_no_context_variable(self):
        gone = {3: (1, ""), 10: _FACTS_10, 2: _LOCATION_NEW, 7: _WINDOW_FACTS_NEW}
        _, launched = self._restore(_rec(), gone, repick=True)
        env = launched.call_args.args[2]
        self.assertEqual(self._IDENTITY | {"AITASK_AGENT_STRING"}, set(env))

    def test_build_repick_argv_is_the_pick_helpers_command_unchanged(self):
        for stored, passed in (("claudecode/opus5", "claudecode/opus5"), ("", None)):
            with self.subTest(agent_string=stored):
                with unittest.mock.patch.object(
                        agent_restore, "pick_launch_argv",
                        return_value=("CMD 'x'", "agent-pick-1705")) as helper:
                    cmd = agent_restore.build_repick_argv(_rec(agent_string=stored))
                self.assertEqual("CMD 'x'", cmd)
                helper.assert_called_once_with(
                    Path(str(REPO_ROOT)), "1705", agent_string=passed)

    def test_plain_cli_grammar_keeps_its_exit_codes(self):
        with unittest.mock.patch.object(agent_restore, "restore_all", return_value=[]), \
             unittest.mock.patch("sys.stdout"), unittest.mock.patch("sys.stderr"):
            self.assertEqual(0, agent_restore.main(["restore", "--all", "--repick"]))
            self.assertEqual(2, agent_restore.main(["restore", "--all", "x"]))
            self.assertEqual(2, agent_restore.main(["restore"]))
            self.assertEqual(2, agent_restore.main(["restore", "a", "b", "--repick"]))
            self.assertEqual(2, agent_restore.main(["restore", "--session"]))


class TestHookWinsTheLaunchRace(_SwapMixin, unittest.TestCase):
    """The V12 regression guard, at unit level.

    `restore-launched` is state-guarded to `restoring`. When the replacement's
    hook acks first the record is already `live`, the verb is refused, and a
    coordinator that treated the refusal as failure would roll back and kill the
    agent it just restored.
    """

    def test_refused_launch_with_a_hook_ack_is_SUCCESS_and_no_rollback(self):
        store = self.swap_store(_RecordingStore(answers={
            "restore-begin": (0, "RESTORING:7f3a2c1d|deadbeef"),
            "restore-launched": (ops.EXIT_TRANSITION_REFUSED,
                                 "TRANSITION_REFUSED:7f3a2c1d|live|restore-launched"),
        }))
        tmux = self.swap_tmux(_ScriptedTmux(_TMUX_OURS_AND_FIRES))

        before = _rec()
        after = _rec(state="live", ack="hook")
        reads = iter([before, after, after, after])

        with unittest.mock.patch.object(agent_restore, "_reread",
                                        side_effect=lambda _id: next(reads)), \
             unittest.mock.patch.object(agent_restore, "build_resume_argv",
                                        return_value="claude --resume sess-abc"):
            result = agent_restore.restore("7f3a2c1d")

        self.assertTrue(result.ok, "a hook ack that beat restore-launched is SUCCESS")
        self.assertEqual("hook", result.outcome)
        self.assertEqual("RESTORED:7f3a2c1d|hook", result.line)
        self.assertNotIn("restore-abort", store.verbs(),
                         "rolling back here would kill a successfully restored agent")
        self.assertEqual(1, len(tmux.destructive()),
                         "no rollback respawn — the agent in that pane is the user's")


class TestArgvBuilders(_SwapMixin, unittest.TestCase):
    """`build_resume_argv` / `build_repick_argv` against the real wrapper."""

    def test_resume_argv_carries_resume_session_as_a_GLOBAL_flag(self):
        cmd = agent_restore.build_resume_argv(_rec())
        if cmd is None:
            self.skipTest("wrapper could not resolve a command in this checkout")
        self.assertIn("--resume", cmd)
        self.assertIn("sess-abc", cmd)

    def test_resume_argv_is_None_without_a_session_id(self):
        self.assertIsNone(agent_restore.build_resume_argv(_rec(codeagent_session_id="")))

    def test_repick_argv_uses_the_shared_pick_helper(self):
        cmd = agent_restore.build_repick_argv(_rec())
        if cmd is None:
            self.skipTest("wrapper could not resolve a command in this checkout")
        self.assertIn("aitask-pick", cmd)
        self.assertIn("1705", cmd)

    def test_repick_argv_is_None_without_a_task_id(self):
        self.assertIsNone(agent_restore.build_repick_argv(_rec(task_id="")))

    def test_env_prefix_fallback_quotes_its_values(self):
        """The gone-pane branch has no `-e`, so values ride a command string."""
        out = agent_restore._env_prefixed("claude --resume x", {"A": "b c", "D": "e"})
        self.assertTrue(out.startswith("env "))
        self.assertIn("'b c'", out, "a value with a space must be quoted")
        self.assertTrue(out.endswith("claude --resume x"))


class TestRecordedPaneIsOnlyAHint(_SwapMixin, unittest.TestCase):
    """The recorded `pane_id` is resolved against the server before it is used.

    A retained `frozen` record keeps its old `%N` forever — `_reconcile_frozen`
    returns `KEEP:<id>|pane_gone` and writes nothing — so branching on the
    RECORDED id respawns a corpse and the record can never be restored again
    (t1773). And because pane ids are monotonic within a server but restart at
    `%0` on a new one, that same `%N` can come back owned by a live stranger,
    where `respawn-pane -k` would kill their agent.
    """

    def _run(self, tmux_answers, *, store_answers=None, launch=("%900", 51000, "")):
        store = self.swap_store(_RecordingStore(answers=store_answers or {
            "restore-begin": (0, "RESTORING:7f3a2c1d|deadbeef"),
            "restore-launched": (0, "LAUNCHED:7f3a2c1d"),
            "restore-confirm": (0, "LIVE:7f3a2c1d|liveness"),
        }))
        tmux = self.swap_tmux(_ScriptedTmux(tmux_answers))
        launched = unittest.mock.Mock(return_value=launch)
        with unittest.mock.patch.object(agent_restore, "_reread", return_value=_rec()), \
             unittest.mock.patch.object(agent_restore, "build_resume_argv",
                                        return_value="claude --resume sess-abc"), \
             unittest.mock.patch.object(agent_restore, "_launch_into_new_window", launched), \
             unittest.mock.patch.object(ops, "restore_ack_grace", return_value=0):
            result = agent_restore.restore("7f3a2c1d")
        return result, store, tmux, launched

    def test_a_gone_pane_routes_to_a_new_window(self):
        _, _, tmux, launched = self._run({
            3: (1, ""),                    # probe: the pane is gone
            10: _FACTS_10, 2: _LOCATION_NEW, 7: _WINDOW_FACTS_NEW,
        })
        self.assertTrue(launched.called,
                        "a record whose pane is gone must restore into a NEW window "
                        "— this is the t1773 defect")
        self.assertEqual([], tmux.destructive(),
                         "nothing may be respawned: that pane does not exist")

    def test_our_own_stamped_pane_is_reused_atomically(self):
        _, _, tmux, launched = self._run({
            3: _PROBE_OURS,
            2: (0, "%104\t9999"),                 # pre-read: present, server 9999
            5: (0, "{token}\t%104\t51000\t9999\t7f3a2c1d"),
            10: _FACTS_10,
            7: _WINDOW_FACTS_REUSED,              # the companion top-up (t2039)
        })
        self.assertFalse(launched.called,
                         "our own live stand-in must be reused, not abandoned")
        dispatches = tmux.destructive()
        self.assertEqual(1, len(dispatches),
                         "the stamp check and the respawn must travel as ONE dispatch")
        self.assertIn("%104", dispatches[0],
                      "the dispatch must target the recorded pane")
        self.assertEqual([], [c for c in tmux.calls if c and c[0] == "respawn-pane"],
                         "a bare respawn-pane is the unguarded form this replaces")

    def test_a_recycled_pane_is_never_touched(self):
        _, _, tmux, launched = self._run({
            3: _PROBE_STRANGER,
            10: _FACTS_10, 2: _LOCATION_NEW, 7: _WINDOW_FACTS_NEW,
        })
        self.assertTrue(launched.called,
                        "a `%N` carrying somebody else's stamp is not ours")
        self.assertEqual([], tmux.destructive(),
                         "respawn-pane -k on a recycled pane kills a stranger's agent")

    def test_an_unreachable_tmux_fails_closed_before_any_write(self):
        result, store, tmux, launched = self._run({3: (-1, "")})
        self.assertFalse(result.ok)
        self.assertEqual("RESTORE_FAILED:7f3a2c1d|preflight:tmux unreachable",
                         result.line)
        self.assertEqual([], store.verbs(),
                         "an unreachable tmux must not mint a lease or move the record")
        self.assertFalse(launched.called)
        self.assertEqual([], tmux.destructive())

    def test_a_restart_between_the_read_and_the_dispatch_adopts_nothing(self):
        """The transition case no steady-state test reaches.

        The probe says present-and-ours; then the server restarts and the
        recorded `%N` comes back as a stranger. `if-shell` correctly rejects the
        missing stamp — but the pane's pid HAS changed, so an implementation
        that inferred "fired" from a pid delta would record the stranger's pid
        as `launch_pid` and later liveness-confirm their agent as ours.
        """
        _, store, _, launched = self._run({
            3: _PROBE_OURS,
            # pre-read: present on server 9999; then pane_location in the new window
            2: [(0, "%104\t9999"), _LOCATION_NEW],
            5: (0, "\t%104\t77777\t12345\tf00dfeed"),   # no token; new pid; NEW server; stranger's stamp
            10: _FACTS_10, 7: _WINDOW_FACTS_NEW,
        })
        self.assertTrue(launched.called,
                        "the recorded pane is no longer ours — go to a new window")
        launched_calls = [c for c in store.calls if c and c[0] == "restore-launched"]
        self.assertEqual(1, len(launched_calls))
        flat = " ".join(launched_calls[0])
        self.assertIn("%900", flat, "the NEW window's pane must be recorded")
        self.assertNotIn("77777", flat,
                         "the stranger's pid must never become launch_pid")

    def test_a_lost_stamp_without_a_restart_routes_the_same_way(self):
        _, store, _, launched = self._run({
            3: _PROBE_OURS,
            2: [(0, "%104\t9999"), _LOCATION_NEW],   # same server generation as the after-read
            5: (0, "\t%104\t77777\t9999\tf00dfeed"),    # no token; same server generation; stranger's stamp
            10: _FACTS_10, 7: _WINDOW_FACTS_NEW,
        })
        self.assertTrue(launched.called)
        flat = " ".join(" ".join(c) for c in store.calls if c and c[0] == "restore-launched")
        self.assertNotIn("77777", flat)


# ---------------------------------------------------------------------------
# t1784 — no tmux session exists for the record's root
# ---------------------------------------------------------------------------

import subprocess  # noqa: E402

from agent_launch_utils import AitasksSession  # noqa: E402

#: `_rec()`'s project root, exactly as `_launch_into_new_window` hands it on.
_ROOT = str(REPO_ROOT)


def _session(name: str = "aitasks", root: str | None = None) -> AitasksSession:
    path = Path(root or _ROOT)
    return AitasksSession(session=name, project_root=path, project_name=path.name)


class _Server:
    """A window-aware fake tmux server for the gone-pane launch (t1875).

    `_ScriptedTmux` answers by format arity, which cannot follow a window that is
    created, stamped, renamed and killed across a dozen calls. This one keeps
    real pane state and interprets the handful of commands the launch, the
    survivor guard and the rollback issue — including `if-shell -F` conditions,
    so a guard that does not match really declines. A branch is a `;`-joined
    sequence that ABORTS after a failing command, as tmux's does.

    Knobs: ``unreachable`` (every call is rc -1), ``new_window_answer`` (replace
    `new-window`'s answer AFTER it created the window — the lost-`-P` and
    rc -1 shapes), ``new_window_creates`` (False: tmux created nothing),
    ``respawn_fails`` (a `respawn-pane` inside a branch fails), ``unset_fails``
    (a `set-option -pu` of a listed option fails — the branch fails while
    `if-shell` still answers 0, t2062), ``after`` (a callback run after each
    call, for races).
    """

    SERVER_PID = "9999"

    def __init__(self, sessions=("aitasks",)) -> None:
        self.calls: list[list[str]] = []
        self.panes: dict[str, dict] = {}
        self.sessions = list(sessions)
        self._next, self._next_win, self._next_pid = 900, 50, 51000
        self.unreachable = False
        self.new_window_answer = None
        self.new_window_creates = True
        self.respawn_fails = False
        self.unset_fails: set[str] = set()
        self.after = None

    # -- construction --------------------------------------------------------
    def add(self, session: str, window: str, *, pane_id: str | None = None,
            dead: bool = False, **options: str) -> str:
        if pane_id is None:
            pane_id = f"%{self._next}"
            self._next += 1
        self._next_win += 1
        self._next_pid += 1
        pane = {"pane_id": pane_id, "pane_pid": str(self._next_pid),
                "session_name": session, "window_name": window,
                "window_id": f"@{self._next_win}", "pane_dead": "1" if dead else "0",
                "pane_current_path": "/tmp", "start": ""}
        pane.update(options)
        self.panes[pane_id] = pane
        return pane_id

    def windows_named(self, name: str) -> list[str]:
        return [p["pane_id"] for p in self.panes.values() if p["window_name"] == name]

    # -- formats and conditions ----------------------------------------------
    def _render(self, fmt: str, pane: dict | None) -> str:
        def sub(m):
            key = m.group(1)
            if key == "pid":
                return self.SERVER_PID
            return (pane or {}).get(key, "")
        return re.sub(r"#\{([@a-z_]+)\}", sub, fmt)

    def _cond(self, cond: str, pane: dict) -> bool:
        m = re.fullmatch(r"#\{&&:#\{pane_dead\},(.*)\}", cond)
        if m:
            return pane.get("pane_dead") == "1" and self._cond(m.group(1), pane)
        # A binary `&&` of two equalities: the pid-guarded stamp clear (t2062).
        eq = r"#\{==:#\{[@a-z_]+\},[^{}]*\}"
        m = re.fullmatch(rf"#\{{&&:({eq}),({eq})\}}", cond)
        if m:
            return self._cond(m.group(1), pane) and self._cond(m.group(2), pane)
        m = re.fullmatch(r"#\{==:#\{([@a-z_]+)\},(.*)\}", cond)
        assert m, f"unsupported condition {cond!r}"
        return pane.get(m.group(1), "") == m.group(2)

    @staticmethod
    def _unquote(s: str) -> str:
        if s.startswith('"') and s.endswith('"'):
            return s[1:-1].replace('\\"', '"').replace("\\$", "$").replace("\\\\", "\\")
        return s

    def _kill_window(self, pane: dict) -> None:
        wid = pane["window_id"]
        for pid in [k for k, p in self.panes.items() if p["window_id"] == wid]:
            del self.panes[pid]

    def _exec(self, cmd: str) -> bool:
        verb, _, rest = cmd.partition(" ")
        parts = rest.split()
        if verb == "set-option":
            pane = self.panes.get(parts[2])
            if pane is None:
                return False
            if parts[0] == "-pu":
                if parts[3] in self.unset_fails:
                    return False
                pane.pop(parts[3], None)
            else:
                pane[parts[3]] = parts[4]
            return True
        if verb == "rename-window":
            _, target, name = rest.split(" ", 2)
            pane = self.panes.get(target)
            if pane is None:
                return False
            for p in self.panes.values():
                if p["window_id"] == pane["window_id"]:
                    p["window_name"] = self._unquote(name)
            return True
        if verb in ("kill-window", "kill-pane"):
            pane = self.panes.get(parts[1])
            if pane is None:
                return False
            self._kill_window(pane)
            return True
        if verb == "respawn-pane":
            if self.respawn_fails:
                return False
            pane = self.panes.get(parts[parts.index("-t") + 1])
            if pane is None:
                return False
            self._next_pid += 1
            pane["pane_pid"] = str(self._next_pid)
            pane["pane_dead"] = "0"
            pane["start"] = rest.split(" ", parts.index("-t") + 2)[-1]
            return True
        raise AssertionError(f"unsupported branch command {cmd!r}")

    # -- the gateway ---------------------------------------------------------
    def run(self, args, timeout=None):
        args = list(args)
        self.calls.append(args)
        try:
            return self._run(args)
        finally:
            if self.after is not None:
                self.after(self, args)

    def _run(self, args):
        if self.unreachable:
            return -1, ""
        verb = args[0]
        if verb == "display-message":
            pane = self.panes.get(args[3])
            if pane is None:
                return 1, ""
            return 0, self._render(args[4], pane)
        if verb == "list-panes":
            fmt = args[-1]
            if "-a" in args:
                rows = list(self.panes.values())
            else:
                target = args[args.index("-t") + 1]
                assert target.startswith("=") and target.endswith(":"), target
                rows = [p for p in self.panes.values()
                        if p["session_name"] == target[1:-1]]
            return 0, "\n".join(self._render(fmt, p) for p in rows)
        if verb == "list-windows":
            target = args[args.index("-t") + 1]
            assert target.startswith("=") and target.endswith(":"), target
            seen, rows = set(), []
            for p in self.panes.values():
                if p["session_name"] == target[1:-1] and p["window_id"] not in seen:
                    seen.add(p["window_id"])
                    rows.append(self._render(args[-1], p))
            return 0, "\n".join(rows)
        if verb == "new-window":
            target = args[args.index("-t") + 1]
            session = target.lstrip("=").rstrip(":")
            if not self.new_window_creates or session not in self.sessions:
                return 1, ""
            pane_id = self.add(session, args[args.index("-n") + 1])
            self.panes[pane_id]["start"] = args[-1]
            fmt = args[args.index("-F") + 1]
            if self.new_window_answer is not None:
                return self.new_window_answer
            return 0, self._render(fmt, self.panes[pane_id])
        if verb == "set-option":
            return (0, "") if self._exec(" ".join(args)) else (1, "")
        if verb == "if-shell":
            pane = self.panes.get(args[3])
            if pane is None or not self._cond(args[4], pane):
                return 0, ""
            for cmd in args[5].split(" ; "):
                if not self._exec(cmd):
                    break
            return 0, ""
        raise AssertionError(f"unsupported tmux call {args!r}")


#: `_rec()`'s id, and the nonce every `restore-begin` below mints.
_RID, _NONCE = "7f3a2c1d", "deadbeef"
_ATTEMPT = f"aitask-restore-{_RID}-{_NONCE}"
_MARK = f"{_RID}:{_NONCE}"
_ENV = {"AITASK_RESTORE_RECORD": _RID, "AITASK_RESTORE_NONCE": _NONCE}


class _LaunchHarness(_SwapMixin):
    """Drives `_launch_into_new_window` against a `_Server`."""

    def _launch(self, server=None, *, sessions=None, boot=("", "stale_path"),
                env=None, spawn_effect=None, discover=None):
        server = server or _Server()
        self.swap_tmux(server)
        self.spawn = unittest.mock.Mock(return_value="%999", side_effect=spawn_effect)
        found = [_session()] if sessions is None else sessions
        disc = discover or unittest.mock.Mock(return_value=found)
        self.bootstrap = unittest.mock.Mock(return_value=boot)
        with unittest.mock.patch.object(agent_restore, "discover_aitasks_sessions", disc), \
             unittest.mock.patch.object(agent_restore, "_bootstrap_project_session",
                                        self.bootstrap), \
             unittest.mock.patch.object(agent_restore, "maybe_spawn_minimonitor",
                                        self.spawn), \
             _EnvGuard(AITASKS_TEST_MODE="1", AITASKS_RESTORE_FAIL_AT=None):
            result = agent_restore._launch_into_new_window(
                _rec(), "claude --resume sess-abc", dict(env or _ENV))
        self.server = server
        return result

    def new_window_argv(self) -> list[str]:
        calls = [c for c in self.server.calls if c[0] == "new-window"]
        self.assertEqual(1, len(calls), "exactly one window is created per attempt")
        return calls[0]


class TestNoProjectSessionBootstrapsOne(_LaunchHarness, unittest.TestCase):
    """`_launch_into_new_window` when no tmux session exists for the root (t1784).

    After a tmux server restart nothing may be attributed to the record's
    project, so the restore creates the project's OWN session through the
    canonical bootstrap in `--create-only` mode.

    The ownership rule is the point of this class. The restore may use a session
    that discovery attributed to the root BEFORE anything changed, or one this
    call itself CREATED — never a session that merely turns up under the root
    after a create was refused. `discover_aitasks_sessions` falls back to the
    `AITASKS_PROJECT_<session>` registry, so a foreign session CAN be attributed
    to this root through it.
    """

    def _boot(self, lookups, boot=("", "")):
        discover = unittest.mock.Mock(side_effect=[list(x) for x in lookups])
        result = self._launch(discover=discover, boot=boot)
        return result, discover

    def test_an_attributed_session_is_used_without_bootstrapping(self):
        result, _ = self._boot([[_session()]])
        self.assertEqual("", result[2])
        self.assertFalse(self.bootstrap.called,
                         "a session already attributed to the root needs no bootstrap")
        argv = self.new_window_argv()
        self.assertEqual("=aitasks:", argv[argv.index("-t") + 1])

    def test_no_session_bootstraps_the_projects_own_and_launches_into_it(self):
        result, _ = self._boot([[], [_session()]], boot=("aitasks", ""))
        self.assertEqual("", result[2], "a project with no tmux session must still restore (t1784)")
        self.bootstrap.assert_called_once_with(_ROOT)
        argv = self.new_window_argv()
        self.assertEqual("=aitasks:", argv[argv.index("-t") + 1])
        self.assertEqual(_ROOT, argv[argv.index("-c") + 1])

    def test_a_taken_session_name_is_refused_and_named(self):
        result, discover = self._boot([[], [], []], boot=("", "session_name_taken:aitasks"))
        self.assertEqual(
            ("", 0, f"no_session_for_root:{_ROOT}|bootstrap:session_name_taken:aitasks"),
            result)
        self.assertEqual([], [c for c in self.server.calls if c[0] == "new-window"])
        self.assertEqual(1, discover.call_count,
                         "a refused create must not be followed by a second lookup")

    def test_ownership_not_attribution_after_a_refused_create(self):
        """The clobbered-registry shape: a foreign `aitasks` session re-attributed
        to this root must still be refused — this call did not create it."""
        result, _ = self._boot([[], [_session()]], boot=("", "session_name_taken:aitasks"))
        self.assertEqual([], [c for c in self.server.calls if c[0] == "new-window"])
        self.assertTrue(result[2].startswith(f"no_session_for_root:{_ROOT}|"))

    def test_a_created_session_attributed_elsewhere_is_not_used(self):
        result, _ = self._boot([[], [_session(root="/somewhere/else")]], boot=("aitasks", ""))
        self.assertEqual([], [c for c in self.server.calls if c[0] == "new-window"])
        self.assertEqual("", result[0])
        self.assertIn("|bootstrap:created aitasks", result[2])

    def test_a_stale_project_root_names_the_cause(self):
        result, _ = self._boot([[], []], boot=("", "stale_path"))
        self.assertEqual(
            ("", 0, f"no_session_for_root:{_ROOT}|bootstrap:stale_path"), result)

    def test_an_unreadable_default_session_is_refused_and_named(self):
        """t1811: no session under a guessed name; the shape reaches `last_error`."""
        result, discover = self._boot([[], []],
                                      boot=("", "default_session_unreadable:block_scalar"))
        self.assertEqual(
            ("", 0, f"no_session_for_root:{_ROOT}"
                    "|bootstrap:default_session_unreadable:block_scalar"),
            result)
        self.assertEqual(1, discover.call_count)


class TestNewWindowRestoreSpawnsCompanion(_LaunchHarness, unittest.TestCase):
    """A new-window restore gets the minimonitor companion a normal launch gets (t1851).

    The companion must follow the RESTORED agent by identity — the launched pane
    — not whichever pane is active when the helper looks. A same-pane restore
    keeps its window, and its companion, and spawns nothing.
    """

    def test_a_new_window_launch_spawns_the_companion_once(self):
        pane, pid, err = self._launch()
        self.assertEqual("", err)
        self.assertEqual(1, self.spawn.call_count,
                         "a restored agent must not come back alone (t1851)")
        self.assertEqual(("aitasks", "agent-pick-1705"), self.spawn.call_args.args,
                         "the companion goes into the agent's window, by its final name")
        self.assertEqual(pane, self.spawn.call_args.kwargs.get("agent_pane"),
                         "the companion must follow the restored pane, not the active one")
        self.assertEqual(Path(_ROOT), self.spawn.call_args.kwargs.get("project_root"),
                         "the detached restore's cwd is not the project")

    def test_no_companion_when_the_launch_fails(self):
        server = _Server()
        server.new_window_creates = False
        _, _, err = self._launch(server)
        self.assertEqual("launch:rc=1", err)
        self.assertFalse(self.spawn.called)

    def test_no_companion_when_no_session_is_usable(self):
        _, _, err = self._launch(sessions=[])
        self.assertTrue(err.startswith("no_session_for_root:"))
        self.assertFalse(self.spawn.called)

    def test_a_companion_failure_does_not_fail_the_restore(self):
        """The agent is already running: a companion error must not roll it back."""
        pane, pid, err = self._launch(spawn_effect=RuntimeError("boom"))
        self.assertTrue(self.spawn.called)
        self.assertEqual("", err)
        self.assertTrue(pane.startswith("%"))

    def _same_pane(self, *, confirm=(0, "LIVE:7f3a2c1d|liveness"), spawn_effect=None):
        """A same-pane restore whose recorded stand-in is ours and fires."""
        self.swap_store(_RecordingStore(answers={
            "restore-begin": (0, "RESTORING:7f3a2c1d|deadbeef"),
            "restore-launched": (0, "LAUNCHED:7f3a2c1d"),
            "restore-confirm": confirm,
        }))
        self.swap_tmux(_ScriptedTmux(dict(_TMUX_OURS_AND_FIRES)))
        new_window = unittest.mock.Mock(wraps=agent_restore._launch_into_new_window)
        spawn = unittest.mock.Mock(return_value="%901", side_effect=spawn_effect)
        with unittest.mock.patch.object(agent_restore, "_reread", return_value=_rec()), \
             unittest.mock.patch.object(agent_restore, "build_resume_argv",
                                        return_value="claude --resume sess-abc"), \
             unittest.mock.patch.object(agent_restore, "_launch_into_new_window",
                                        new_window), \
             unittest.mock.patch.object(agent_restore, "maybe_spawn_minimonitor", spawn), \
             unittest.mock.patch.object(ops, "restore_ack_grace", return_value=0):
            result = agent_restore.restore("7f3a2c1d")
        self.assertFalse(new_window.called, "the stand-in's own pane was reused")
        return result, spawn

    def test_a_same_pane_restore_tops_up_the_companion(self):
        """t2039: the viewer window may have lost its companion (closed by the
        user, a pre-t1851 viewer, or the pre-t2039 guard that exited at once).
        `maybe_spawn_minimonitor` refuses a live or booting one, so asking again
        after success is safe — and it must follow the REUSED pane."""
        result, spawn = self._same_pane()
        self.assertTrue(result.ok, result.line)
        self.assertEqual(1, spawn.call_count)
        self.assertEqual(("aitasks", "agent-pick-1705"), spawn.call_args.args,
                         "the reused pane's own session and window, from window_facts")
        self.assertEqual("%104", spawn.call_args.kwargs.get("agent_pane"))
        self.assertEqual(Path(_rec()["root"]), spawn.call_args.kwargs.get("project_root"))

    def test_a_failed_same_pane_restore_spawns_no_companion(self):
        """The rollback put the stand-in back; its viewer keeps what it had."""
        result, spawn = self._same_pane(confirm=(1, "ERROR:refused"))
        self.assertFalse(result.ok, result.line)
        self.assertFalse(spawn.called)

    def test_a_companion_failure_does_not_fail_a_same_pane_restore(self):
        result, spawn = self._same_pane(spawn_effect=RuntimeError("boom"))
        self.assertTrue(spawn.called)
        self.assertTrue(result.ok, result.line)


class TestNewWindowAttemptIdentity(_LaunchHarness, unittest.TestCase):
    """The gone-pane launch never leaves an agent window nobody can identify (t1875).

    Each partial-success shape — `-P` lost, rc -1 after the server acted, the
    stamp not taking — either RECORDS the window (returns its pane) or REMOVES
    it with a name-guarded kill, and a kill that is not verified is named.
    """

    def _seamed(self, stages: str, server=None):
        server = server or _Server()
        with _EnvGuard(AITASKS_TEST_MODE="1", AITASKS_RESTORE_FAIL_AT=stages):
            self.swap_tmux(server)
            self.spawn = unittest.mock.Mock(return_value="%999")
            with unittest.mock.patch.object(agent_restore, "discover_aitasks_sessions",
                                            return_value=[_session()]), \
                 unittest.mock.patch.object(agent_restore, "maybe_spawn_minimonitor",
                                            self.spawn):
                result = agent_restore._launch_into_new_window(
                    _rec(), "claude --resume sess-abc", dict(_ENV))
        self.server = server
        return result

    def test_a_clean_launch_is_created_under_the_attempt_name_then_marked_and_renamed(self):
        pane, pid, err = self._launch()
        self.assertEqual("", err)
        argv = self.new_window_argv()
        self.assertEqual(_ATTEMPT, argv[argv.index("-n") + 1],
                         "tmux must name the window atomically with its creation")
        self.assertNotIn("-d", argv, "the restored window is selected, as always")
        p = self.server.panes[pane]
        self.assertEqual(_RID, p.get("@aitask_frozen"), "stamped for the rollback")
        self.assertEqual(_MARK, p.get("@aitask_restore_attempt"),
                         "marked: the claim that survives the rename")
        self.assertEqual("agent-pick-1705", p["window_name"],
                         "renamed to the `agent-` name monitor and companion key on")
        self.assertEqual(int(p["pane_pid"]), pid)

    def test_lost_P_output_is_identified_by_name_and_recorded(self):
        server = _Server()
        server.new_window_answer = (0, "")
        pane, _, err = self._launch(server)
        self.assertEqual("", err, "the window exists: it is recorded, not rolled back")
        self.assertEqual([pane], server.windows_named("agent-pick-1705"))

    def test_an_uncertain_rc_after_the_server_acted_is_identified_by_name(self):
        server = _Server()
        server.new_window_answer = (-1, "")
        pane, _, err = self._launch(server)
        self.assertEqual("", err)
        self.assertEqual(1, len(server.panes), "one window, no duplicate")

    def test_an_uncertain_rc_with_nothing_created_is_a_plain_failure(self):
        server = _Server()
        server.new_window_creates = False
        self.assertEqual(("", 0, "launch:rc=1"), self._launch(server))

    def test_an_unanswerable_lookup_names_the_attempt(self):
        pane, pid, err = self._seamed("identify,lookup")
        self.assertEqual(("", 0), (pane, pid))
        self.assertEqual(f"launch_uncertain:{_ATTEMPT}", err,
                         "the window may exist: the error must name it, not pass as clean")
        self.assertEqual([next(iter(self.server.panes))],
                         self.server.windows_named(_ATTEMPT),
                         "and the survivor stays identifiable by its attempt name")

    def test_a_stamp_that_does_not_take_is_removed_by_name(self):
        pane, _, err = self._seamed("stamp")
        self.assertEqual(("", "stamp"), (pane, err))
        self.assertEqual({}, self.server.panes, "the unstamped window was killed")
        kills = [c for c in self.server.calls if c[0] == "if-shell" and "kill-window" in c[-1]]
        self.assertEqual([f"#{{==:#{{window_name}},{_ATTEMPT}}}"], [k[4] for k in kills],
                         "the kill is guarded on this attempt's own name")

    def test_a_kill_that_does_not_take_is_named(self):
        pane, _, err = self._seamed("stamp,cleanup")
        self.assertEqual("", pane)
        self.assertTrue(err.startswith("stamp|cleanup:present:seam|pane:%"), err)

    def test_a_kill_raced_by_a_rename_is_labelled_kill_failed(self):
        """Restore labels ANY surviving window `kill-failed`, including one renamed
        between the kill's before-read and its name-guarded dispatch. The label
        reaches `RESTORE_FAILED`, so sharing the kill with reopen — which says
        `name-mismatch` here — must not relabel it (t1883)."""
        server = _Server()
        reads = []

        def rename_after_the_kills_before_read(srv, args):
            if args[0] != "display-message":
                return
            reads.append(args)
            if len(reads) == 2:     # 1: the stamp verification, 2: the kill's before-read
                for p in srv.panes.values():
                    if p["window_name"] == _ATTEMPT:
                        p["window_name"] = "renamed-meanwhile"
        server.after = rename_after_the_kills_before_read
        pane, _, err = self._seamed("stamp", server)
        self.assertEqual("", pane)
        (survivor,) = server.panes
        self.assertEqual(f"stamp|cleanup:present:kill-failed|pane:{survivor}", err)

    def test_a_failed_rename_is_cosmetic(self):
        server = _Server()
        orig = server._exec

        def no_rename(cmd):
            return False if cmd.startswith("rename-window") else orig(cmd)
        server._exec = no_rename
        pane, _, err = self._launch(server)
        self.assertEqual("", err, "the agent is tracked by pane and marks, not by name")
        self.assertEqual(_ATTEMPT, server.panes[pane]["window_name"])

    def test_abandon_leaves_the_crash_end_state(self):
        pane, _, err = self._seamed("abandon")
        self.assertEqual(("", "abandon"), (pane, err))
        (p,) = self.server.panes.values()
        self.assertEqual((_RID, _MARK, "agent-pick-1705"),
                         (p.get("@aitask_frozen"), p.get("@aitask_restore_attempt"),
                          p["window_name"]))


def _survivor(server, *, pane_id=None, ready="", dead=False, mark=_MARK,
              window="agent-pick-1705", stamp=_RID):
    opts = {"@aitask_frozen": stamp} if stamp else {}
    if mark:
        opts["@aitask_restore_attempt"] = mark
    if ready:
        opts["@aitask_standin_ready"] = ready
    return server.add("aitasks", window, pane_id=pane_id, dead=dead, **opts)


class TestRestoreSurvivorGuard(_SwapMixin, unittest.TestCase):
    """`restore()` refuses to launch past a restore survivor (t1875).

    A survivor is an agent an earlier gone-pane attempt left running with no
    record tracking it. It usually sits in ANOTHER pane — invisible to the
    recorded-pane probe — and after a server restart it can sit at the very `%N`
    the record remembers, stamped like the stand-in.
    """

    STORE = {
        "restore-begin": (0, f"RESTORING:{_RID}|{_NONCE}"),
        "restore-launched": (0, f"LAUNCHED:{_RID}"),
        "restore-confirm": (0, f"LIVE:{_RID}|liveness"),
        "restore-abort": (0, f"ABORTING:{_RID}"),
        "standin-respawned": (0, f"FROZEN:{_RID}"),
    }

    def _restore(self, server, rec=None, *, reread=None, store=None):
        self.store = self.swap_store(_RecordingStore(answers=dict(store or self.STORE)))
        self.swap_tmux(server)
        rec = rec or _rec(pane_id="%104")
        with unittest.mock.patch.object(agent_restore, "_reread",
                                        side_effect=reread or (lambda _id: rec)), \
             unittest.mock.patch.object(agent_restore, "build_resume_argv",
                                        return_value="claude --resume sess-abc"), \
             unittest.mock.patch.object(agent_restore, "discover_aitasks_sessions",
                                        return_value=[_session()]), \
             unittest.mock.patch.object(agent_restore, "maybe_spawn_minimonitor",
                                        return_value="%999"), \
             unittest.mock.patch.object(ops, "restore_ack_grace", return_value=0), \
             _EnvGuard(AITASKS_TEST_MODE="1", AITASKS_RESTORE_FAIL_AT=None):
            return agent_restore.restore(_RID)

    def _destructive(self, server):
        return [c for c in server.calls
                if c[0] in ("new-window", "respawn-pane")
                or (c[0] == "if-shell" and ("respawn-pane" in c[-1] or "kill" in c[-1]))]

    def test_a_live_survivor_in_another_pane_blocks_before_any_write(self):
        server = _Server()
        s = _survivor(server)
        result = self._restore(server, _rec(pane_id=""))
        self.assertEqual("restore_survivor", result.outcome)
        self.assertEqual(
            f"RESTORE_FAILED:{_RID}|restore_survivor:aitasks:agent-pick-1705|pane:{s}",
            result.line)
        self.assertEqual([], self.store.calls, "no lease, no state change")
        self.assertEqual([], self._destructive(server), "no second agent, no kill")

    def test_a_name_only_survivor_blocks(self):
        server = _Server()
        _survivor(server, mark="", stamp="", window=_ATTEMPT)
        self.assertEqual("restore_survivor", self._restore(server, _rec(pane_id="")).outcome)

    def test_an_equal_id_survivor_is_never_respawned_as_the_stand_in(self):
        """The recorded `%104` came back as a survivor: stamped R, marked, no ready."""
        server = _Server()
        _survivor(server, pane_id="%104")
        result = self._restore(server, _rec(pane_id="%104"))
        self.assertEqual("restore_survivor", result.outcome)
        self.assertEqual([], self._destructive(server),
                         "respawn-pane -k over a running agent is the bug")
        self.assertEqual([], self.store.calls)

    def test_a_settled_viewer_with_a_stale_mark_is_not_a_survivor(self):
        """`@aitask_standin_ready == R` is the pane's own proof it is the viewer."""
        server = _Server()
        _survivor(server, pane_id="%104", ready=_RID)
        result = self._restore(server, _rec(pane_id="%104"))
        self.assertNotEqual("restore_survivor", result.outcome)
        self.assertEqual(1, len([c for c in server.calls
                                 if c[0] == "if-shell" and "respawn-pane" in c[-1]]),
                         "the same-pane branch runs")

    def test_another_records_survivor_does_not_block(self):
        server = _Server()
        _survivor(server, mark="0badf00d:12345678", stamp="0badf00d")
        self.assertNotEqual("restore_survivor",
                            self._restore(server, _rec(pane_id="")).outcome)

    def test_a_dead_survivor_is_removed_and_does_not_block(self):
        server = _Server()
        s = _survivor(server, dead=True)
        result = self._restore(server, _rec(pane_id=""))
        self.assertNotEqual("restore_survivor", result.outcome)
        self.assertNotIn(s, server.panes, "the dead attempt window was removed")

    def test_an_unreadable_server_fails_closed(self):
        server = _Server()
        server.unreachable = True
        result = self._restore(server, _rec(pane_id=""))
        self.assertEqual(f"RESTORE_FAILED:{_RID}|preflight:tmux unreachable", result.line)
        self.assertEqual([], self.store.calls)

    def test_a_survivor_appearing_before_the_lease_is_caught_under_it(self):
        """A concurrent restore abandoned an attempt between the two scans."""
        server = _Server()
        state = {"scans": 0}

        def after(srv, args):
            if args[0] == "list-panes" and "-a" in args:
                state["scans"] += 1
                if state["scans"] == 1:
                    _survivor(srv)
        server.after = after
        result = self._restore(server, _rec(pane_id=""))
        self.assertEqual("restore_survivor", result.outcome)
        self.assertEqual([], [c for c in server.calls if c[0] == "new-window"])
        self.assertIn("restore-abort", self.store.verbs(), "the lease is given back")


class TestNewWindowRollback(_SwapMixin, unittest.TestCase):
    """A rolled-back new-window restore puts the stand-in into THAT window (t1875)."""

    STORE = TestRestoreSurvivorGuard.STORE

    def _restore(self, server, store_answers, reread):
        self.store = self.swap_store(_RecordingStore(answers=store_answers))
        self.swap_tmux(server)
        with unittest.mock.patch.object(agent_restore, "_reread", side_effect=reread), \
             unittest.mock.patch.object(agent_restore, "build_resume_argv",
                                        return_value="claude --resume sess-abc"), \
             unittest.mock.patch.object(agent_restore, "discover_aitasks_sessions",
                                        return_value=[_session()]), \
             unittest.mock.patch.object(agent_restore, "maybe_spawn_minimonitor",
                                        return_value="%999"), \
             unittest.mock.patch.object(ops, "restore_ack_grace", return_value=0), \
             unittest.mock.patch.object(agent_sessions_mod(), "standin_command",
                                        return_value="standin 7f3a2c1d"), \
             _EnvGuard(AITASKS_TEST_MODE="1", AITASKS_RESTORE_FAIL_AT=None):
            return agent_restore.restore(_RID)

    def _mismatch(self, server):
        """The hook reports a DIFFERENT session: a nonce-scoped `last_error`."""
        frozen = _rec(pane_id="")
        reads = iter([frozen])

        def reread(_id):
            try:
                return next(reads)
            except StopIteration:
                return _rec(pane_id="", state="restoring",
                            last_error=f"{_NONCE}:session_mismatch")
        store = dict(TestRestoreSurvivorGuard.STORE)
        return self._restore(server, store, reread)

    def _respawn_rows(self):
        return [c for c in self.store.calls if c and c[0] == "standin-respawned"]

    def test_a_mismatch_rolls_back_INTO_the_new_window(self):
        server = _Server()
        result = self._mismatch(server)
        self.assertEqual("session_mismatch", result.outcome)
        (pane_id,) = server.panes
        (row,) = self._respawn_rows()
        self.assertEqual(pane_id, row[row.index("--pane") + 1],
                         "the record must track the new window, not the gone pane")
        p = server.panes[pane_id]
        self.assertEqual("standin 7f3a2c1d", self._unquoted(p["start"]),
                         "the stand-in replaced the agent in that window")
        self.assertIsNone(p.get("@aitask_restore_attempt"),
                          "the verified stand-in no longer carries the attempt mark")

    def _unquoted(self, s):
        return s.strip('"')

    def test_a_respawn_that_fails_after_the_unsets_keeps_the_attempt_mark(self):
        """`respawn_if_stamped` runs its `unset` BEFORE `respawn-pane`. If the mark
        were one of them, a failed respawn would strip the only claim of a
        still-running agent; the rollback would then commit a gone-pane record."""
        server = _Server()
        server.respawn_fails = True
        self._mismatch(server)
        (pane_id,) = server.panes
        p = server.panes[pane_id]
        self.assertEqual(_MARK, p.get("@aitask_restore_attempt"),
                         "the survivor keeps its claim")
        (row,) = self._respawn_rows()
        self.assertEqual("", row[row.index("--pane") + 1])
        for c in server.calls:
            if c[0] == "if-shell" and "respawn-pane" in c[-1]:
                self.assertNotIn("@aitask_restore_attempt", c[-1],
                                 "the mark is never in the pre-respawn unset")
        # ...and a retry is refused rather than launching a second agent.
        before = len([c for c in server.calls if c[0] == "new-window"])
        server.respawn_fails = False
        result = TestRestoreSurvivorGuard._restore(self, server, _rec(pane_id=""))
        self.assertEqual("restore_survivor", result.outcome)
        self.assertEqual(before, len([c for c in server.calls if c[0] == "new-window"]))

    def test_a_recycled_id_during_the_clear_keeps_the_strangers_mark(self):
        """A server restart between the verified respawn and the clear hands the
        `%N` to another record's attempt: the value guard must decline."""
        server = _Server()

        def after(srv, args):
            if args[0] == "if-shell" and "respawn-pane" in args[-1]:
                pane = srv.panes.get(args[3])
                if pane is not None and "@aitask_respawn_token" in pane:
                    pane["@aitask_restore_attempt"] = "0badf00d:12345678"
                    pane["@aitask_frozen"] = "0badf00d"
        server.after = after
        self._mismatch(server)
        (p,) = server.panes.values()
        self.assertEqual("0badf00d:12345678", p.get("@aitask_restore_attempt"))
        self.assertEqual("0badf00d", p.get("@aitask_frozen"))

    def test_the_success_clear_spares_a_recycled_strangers_marks(self):
        server = _Server()
        pane = server.add("aitasks", "agent-x", **{
            "@aitask_frozen": "0badf00d", "@aitask_restore_attempt": "0badf00d:12345678"})
        self.swap_tmux(server)
        self.assertEqual("", agent_restore._clear_frozen_stamp(
            pane, _RID, _NONCE, int(server.panes[pane]["pane_pid"])),
            "another record's marks are not ours to report")
        p = server.panes[pane]
        self.assertEqual(("0badf00d", "0badf00d:12345678"),
                         (p.get("@aitask_frozen"), p.get("@aitask_restore_attempt")))

    def test_the_success_clear_retires_our_own_marks(self):
        server = _Server()
        pane = server.add("aitasks", "agent-x", **{
            "@aitask_frozen": _RID, "@aitask_restore_attempt": _MARK})
        self.swap_tmux(server)
        self.assertEqual("", agent_restore._clear_frozen_stamp(
            pane, _RID, _NONCE, int(server.panes[pane]["pane_pid"])))
        p = server.panes[pane]
        self.assertEqual((None, None),
                         (p.get("@aitask_frozen"), p.get("@aitask_restore_attempt")))

    def test_the_coordinator_and_reconcile_retire_marks_identically(self):
        """Reconcile's recovery of an abandoned restore calls the shared helper
        directly (t2045); the coordinator's wrapper must dispatch exactly the
        same guarded clears, in the same order, or the two engines drift."""
        dispatched = []
        for clear in (agent_restore._clear_frozen_stamp,
                      agent_restore.frozen_ops.retire_restore_marks):
            server = _Server()
            pane = server.add("aitasks", "agent-x", **{
                "@aitask_frozen": _RID, "@aitask_restore_attempt": _MARK})
            self.swap_tmux(server)
            clear(pane, _RID, _NONCE, int(server.panes[pane]["pane_pid"]))
            dispatched.append([c for c in server.calls if c[0] == "if-shell"])
        self.assertEqual(2, len(dispatched[0]))
        self.assertEqual(dispatched[0], dispatched[1])

    # --- t2062: a clear that did not take is reported; a late one is pid-bound

    def _marked(self, server):
        pane = server.add("aitasks", "agent-x", **{
            "@aitask_frozen": _RID, "@aitask_restore_attempt": _MARK})
        self.swap_tmux(server)
        return pane, int(server.panes[pane]["pane_pid"])

    def test_a_clear_that_did_not_take_is_the_success_lines_suffix(self):
        """The branch fails while `if-shell` answers 0: only the read-back says."""
        for failing, left in ((("@aitask_frozen",), "stamp"),
                              (("@aitask_restore_attempt",), "mark"),
                              (("@aitask_frozen", "@aitask_restore_attempt"),
                               "stamp,mark")):
            with self.subTest(left=left):
                server = _Server()
                server.unset_fails = set(failing)
                pane, pid = self._marked(server)
                self.assertEqual(f"|marks_retained:{left}",
                                 agent_restore._clear_frozen_stamp(
                                     pane, _RID, _NONCE, pid))

    def test_a_late_clear_spares_the_stamp_of_a_refrozen_standin(self):
        """The record id comes back on the pane's next freeze: a clear issued
        after that must not strip the stand-in's stamp — the pid tells them
        apart (t2062)."""
        server = _Server()
        pane, agent_pid = self._marked(server)
        server.panes[pane]["pane_pid"] = str(agent_pid + 100)   # the stand-in
        self.assertEqual("", agent_restore._clear_frozen_stamp(
            pane, _RID, _NONCE, agent_pid),
            "the pane no longer runs the agent: nothing of its to report")
        self.assertEqual(_RID, server.panes[pane].get("@aitask_frozen"))


class TestRetainedStampIsNotACleanRestore(_SwapMixin, unittest.TestCase):
    """A restore that worked but left its stamp says so on its line (t2062)."""

    def test_a_hook_ack_whose_stamp_stayed_carries_the_suffix(self):
        self.swap_store(_RecordingStore(answers={
            "restore-begin": (0, "RESTORING:7f3a2c1d|deadbeef"),
            "restore-launched": (ops.EXIT_TRANSITION_REFUSED,
                                 "TRANSITION_REFUSED:7f3a2c1d|live|restore-launched"),
        }))
        # The read-back finds the agent (51000, the record's pane_pid) still
        # stamped: the guarded clear's branch did not take.
        answers = dict(_TMUX_OURS_AND_FIRES)
        answers[7] = (0, "%104\t51000\taitasks\tagent-pick-1705\t@12\t7f3a2c1d\t")
        tmux = self.swap_tmux(_ScriptedTmux(answers))

        before = _rec()
        after = _rec(state="live", ack="hook", pane_pid="51000")
        reads = iter([before, after, after, after])
        with unittest.mock.patch.object(agent_restore, "_reread",
                                        side_effect=lambda _id: next(reads)), \
             unittest.mock.patch.object(agent_restore, "build_resume_argv",
                                        return_value="claude --resume sess-abc"), \
             unittest.mock.patch.object(agent_restore, "maybe_spawn_minimonitor",
                                        return_value=None):
            result = agent_restore.restore("7f3a2c1d")

        self.assertTrue(result.ok, "the agent runs and the record is live")
        self.assertEqual("hook", result.outcome)
        self.assertEqual("RESTORED:7f3a2c1d|hook|marks_retained:stamp", result.line)
        self.assertEqual(1, len(tmux.destructive()), "no rollback")


def agent_sessions_mod():
    return agent_restore.agent_sessions


class TestBootstrapHelper(unittest.TestCase):
    """`_bootstrap_project_session` — the subprocess contract (t1784).

    Only ``(<created session>, "")`` is ownership. Every other answer — an exit
    0 that did not report a creation included — comes back with an EMPTY
    session, so `_launch_into_new_window` never adopts a session by inference.
    """

    ROOT = "/proj/b"

    def _call(self, rc=0, stdout="", stderr="", raises=None):
        done = subprocess.CompletedProcess(args=[], returncode=rc,
                                           stdout=stdout, stderr=stderr)
        run = unittest.mock.Mock(return_value=done, side_effect=raises)
        with unittest.mock.patch.object(agent_restore.subprocess, "run", run):
            got = agent_restore._bootstrap_project_session(self.ROOT)
        return got, run

    def test_it_runs_the_canonical_bootstrap_in_create_only_mode(self):
        _, run = self._call(stdout="BOOTSTRAP_CREATED:aitasks\n")
        script = str(Path(agent_restore.__file__).resolve().parent / "tmux_bootstrap.sh")
        self.assertEqual(["bash", script, "--create-only", self.ROOT],
                         run.call_args.args[0])
        self.assertGreater(run.call_args.kwargs.get("timeout") or 0, 0,
                           "an unbounded bootstrap could outlive the restore's lease")

    def test_each_outcome_maps_as_documented(self):
        cases = [
            (dict(rc=0, stdout="BOOTSTRAP_CREATED:aitasks\n"), ("aitasks", "")),
            (dict(rc=0, stdout=""), ("", "no creation reported")),
            (dict(rc=43, stderr="BOOTSTRAP_FAILED:session_exists:aitasks\n"
                                "spawn_session_detached: session 'aitasks' already exists\n"),
             ("", "session_name_taken:aitasks")),
            (dict(rc=42, stderr="BOOTSTRAP_FAILED:stale_path\n"
                                "spawn_session_detached: not an aitasks project: /proj/b\n"),
             ("", "stale_path")),
            (dict(rc=4, stderr="spawn_session_detached: tmux new-session failed for 'aitasks'\n"),
             ("", "spawn_session_detached: tmux new-session failed for 'aitasks'")),
            (dict(rc=3, stderr=""), ("", "rc=3")),
        ]
        for kwargs, want in cases:
            with self.subTest(rc=kwargs["rc"], stdout=kwargs.get("stdout", "")):
                got, _ = self._call(**kwargs)
                self.assertEqual(want, got)

    def test_the_real_helper_refuses_an_unreadable_default_session(self):
        """t1811, end to end: the real `--create-only` bootstrap, unpatched.

        A config whose `tmux.default_session` is a block scalar. The helper must
        refuse before touching tmux (exit 44), and this parser must turn its real
        stderr into the named reason. A logging `tmux` stub sits first on PATH:
        if the refusal ever regressed, the create attempt would hit the stub, not
        a real server, and the empty log below would catch it. The stub is only
        reachable because `AIT_NO_SYSTEMD_RUN` disables the `systemd-run --user`
        spawn (whose `tmux` resolves through the user manager's PATH, not ours);
        the socket and TMUX_TMPDIR are isolated as a second barrier.
        """
        with tempfile.TemporaryDirectory() as tmp:
            root = _root_with_config(
                str(Path(tmp) / "proj"), "tmux:\n  default_session: >-\n    x\n")
            stub_dir = Path(tmp) / "bin"
            stub_dir.mkdir()
            log = Path(tmp) / "tmux_calls.log"
            stub = stub_dir / "tmux"
            stub.write_text(f'#!/usr/bin/env bash\necho "$*" >> "{log}"\nexit 1\n')
            stub.chmod(0o755)
            with _EnvGuard(PATH=f"{stub_dir}{os.pathsep}{os.environ.get('PATH', '')}",
                           AIT_NO_SYSTEMD_RUN="1",
                           AITASKS_TMUX_SOCKET=f"t1811-test-{os.getpid()}",
                           TMUX_TMPDIR=tmp, TMUX=None):
                got = agent_restore._bootstrap_project_session(root)
            self.assertEqual(("", "default_session_unreadable:block_scalar"), got)
            self.assertFalse(log.exists() and log.read_text().strip(),
                             "a refused create must not call tmux at all")

    def test_a_timeout_and_a_spawn_error_are_reported_not_raised(self):
        got, _ = self._call(raises=subprocess.TimeoutExpired(cmd="bash", timeout=15))
        self.assertEqual(("", "timeout"), got)
        got, _ = self._call(raises=OSError("bash: not found"))
        self.assertEqual(("", "bash: not found"), got)


class TestRespawnFailureIsPersisted(_SwapMixin, unittest.TestCase):
    """The rollback reason must carry the launch error to the viewer (t1784).

    The coordinator's wire line goes to a detached `run-shell` job nobody reads,
    and the viewer that asked for the restore is replaced — so `last_error`,
    written by `restore-abort --error`, is the only channel by which the user
    learns WHY a restore failed. A bare `respawn` there hides the root and the
    bootstrap's verdict that `_launch_into_new_window` took care to name.
    """

    def test_the_rollback_reason_carries_the_launch_error(self):
        store = self.swap_store(_RecordingStore(answers={
            "restore-begin": (0, "RESTORING:7f3a2c1d|deadbeef"),
            "restore-abort": (0, "ABORTING:7f3a2c1d"),
            "standin-respawned": (0, "FROZEN:7f3a2c1d"),
        }))
        self.swap_tmux(_ScriptedTmux({3: (1, "")}))     # probe: the pane is gone
        err = "no_session_for_root:/x|bootstrap:session_name_taken:aitasks"
        with unittest.mock.patch.object(agent_restore, "_reread", return_value=_rec()), \
             unittest.mock.patch.object(agent_restore, "build_resume_argv",
                                        return_value="claude --resume sess-abc"), \
             unittest.mock.patch.object(agent_restore, "_launch_into_new_window",
                                        return_value=("", 0, err)):
            result = agent_restore.restore("7f3a2c1d")
        self.assertFalse(result.ok)
        self.assertIn(err, result.line)
        aborts = [list(c) for c in store.calls if c and c[0] == "restore-abort"]
        self.assertEqual(1, len(aborts))
        argv = aborts[0]
        self.assertIn("--error", argv)
        self.assertEqual(f"respawn:{err}", argv[argv.index("--error") + 1],
                         "the persisted reason must name the launch failure, "
                         "not just the stage")


class TestSeamsAreBoundToThisEngine(unittest.TestCase):
    """The failure seam must not be shared with the freeze engine."""

    def test_fail_at_is_bound_to_AITASKS_RESTORE_FAIL_AT(self):
        self.assertEqual("AITASKS_RESTORE_FAIL_AT",
                         getattr(agent_restore._fail_at, "env_var", None))

    def test_a_freeze_injection_does_not_fire_in_the_restore_engine(self):
        with _EnvGuard(AITASKS_TEST_MODE="1", AITASKS_FREEZE_FAIL_AT="begin"):
            agent_restore._fail_at("begin")   # must NOT raise



class TestSessionTargeting(unittest.TestCase):
    """`_resolve_target_session` (t1847): an explicit session is the ONLY target.

    `ait ide --session B` can open a second session of the same project. A
    gone-pane restore driven from it must land in B — never in the first
    session discovery happens to list, and never in a freshly bootstrapped one.
    """

    ROOT = str(REPO_ROOT)

    def _sessions(self, *names):
        return [types.SimpleNamespace(session=n, project_root=Path(self.ROOT))
                for n in names]

    def _checked(self, sessions, complete=True):
        return unittest.mock.patch.object(
            agent_restore, "discover_aitasks_sessions_checked",
            return_value=(sessions, complete))

    def test_explicit_session_wins_over_an_earlier_same_root_session(self):
        with self._checked(self._sessions("A", "B")):
            target, error = agent_restore._resolve_target_session(self.ROOT, "B")
        self.assertEqual(("B", ""), (target.session, error))

    def test_unattributed_session_fails_closed_without_bootstrap(self):
        with self._checked(self._sessions("A")), \
             unittest.mock.patch.object(agent_restore, "_bootstrap_project_session") as boot:
            target, error = agent_restore._resolve_target_session(self.ROOT, "C")
        self.assertIsNone(target)
        self.assertEqual("session_not_for_root:C", error)
        boot.assert_not_called()

    def test_a_session_of_another_root_fails_closed(self):
        other = [types.SimpleNamespace(session="C", project_root=Path("/elsewhere"))]
        with self._checked(self._sessions("A") + other):
            target, error = agent_restore._resolve_target_session(self.ROOT, "C")
        self.assertEqual((None, "session_not_for_root:C"), (target, error))

    def test_an_incomplete_scan_is_unverified_not_absent(self):
        with self._checked(self._sessions("A"), complete=False):
            target, error = agent_restore._resolve_target_session(self.ROOT, "C")
        self.assertEqual((None, "session_unverified:C"), (target, error))

    def test_explicit_session_never_uses_the_unchecked_discovery(self):
        """The unchecked discovery reads panes through a bare `=<s>` target,
        which tmux can resolve as a window of the CURRENT session (t1874)."""
        with self._checked(self._sessions("B")), \
             unittest.mock.patch.object(agent_restore, "discover_aitasks_sessions") as plain:
            agent_restore._resolve_target_session(self.ROOT, "B")
        plain.assert_not_called()

    def test_no_session_keeps_the_first_match(self):
        with unittest.mock.patch.object(agent_restore, "discover_aitasks_sessions",
                                        return_value=self._sessions("A", "B")):
            target, _ = agent_restore._resolve_target_session(self.ROOT)
        self.assertEqual("A", target.session)

    def test_restore_threads_the_session_into_the_gone_pane_launch(self):
        seen = {}

        def fake_launch(rec, command, env, session=None):
            seen["session"] = session
            return "", 0, f"session_not_for_root:{session}"

        rec = _rec(pane_id="")
        with unittest.mock.patch.object(agent_restore, "_reread", return_value=rec), \
             unittest.mock.patch.object(agent_restore, "build_resume_argv",
                                        return_value="claude --resume x"), \
             unittest.mock.patch.object(agent_restore, "_launch_into_new_window",
                                        side_effect=fake_launch), \
             unittest.mock.patch.object(agent_restore, "_rollback", return_value=""), \
             unittest.mock.patch.object(ops, "store",
                                        return_value=(0, "RESTORING:7f3a2c1d|abcd1234")):
            result = agent_restore.restore("7f3a2c1d", session="B")
        self.assertEqual("B", seen["session"])
        self.assertIn("session_not_for_root:B", result.line)

    def test_main_accepts_an_option_like_session_value(self):
        with unittest.mock.patch.object(agent_restore, "restore") as restore, \
             unittest.mock.patch("sys.stdout"):
            restore.return_value = agent_restore.RestoreResult("7f3a2c1d", True, "hook", "RESTORED:7f3a2c1d")
            rc = agent_restore.main(["restore", "7f3a2c1d", "--session", "-n"])
        self.assertEqual(0, rc)
        restore.assert_called_once_with("7f3a2c1d", repick=False, session="-n")

    def test_main_rejects_a_dotted_session(self):
        with unittest.mock.patch("sys.stderr"):
            self.assertEqual(2, agent_restore.main(
                ["restore", "7f3a2c1d", "--session", "a.b"]))

class TestRolloutEvidence(_SwapMixin, unittest.TestCase):
    """A codex resume is VERIFIED from the process it launched (t2040).

    Interactive codex fires its hook only at the user's first turn, so a
    resumed codex never acks inside the grace. It does hold its session's
    rollout open from launch, and `agent_sessions.codex_session_for_pid` reads
    that off ``launch_pid``. The store makes the comparison
    (`restore-confirm --rollout-session`), so these tests script its answers
    and pin what the coordinator does with each.

    NEGATIVE CONTROLS:

      no rollout path : drop the `_rollout_confirm` call from the poll loop ->
                        `test_a_matching_rollout_verifies_before_the_grace`
                        polls past its budget and fails.
      unsettled refuse: return the refused-confirm verdict without `_settle`
                        -> `test_a_mismatch_found_after_a_refused_confirm_rolls_back`
                        sees no `restore-abort`.
    """

    SID = "11111111-2222-3333-4444-555555555555"

    def _codex(self, **overrides):
        base = dict(agent_string="codex/gpt5_6_terra", agent_kind="codex",
                    codeagent_session_id=self.SID)
        base.update(overrides)
        return _rec(**base)

    def _restoring(self, **overrides):
        base = dict(state="restoring", restore_mode="resume", op_nonce="deadbeef",
                    launch_pid="51000", pane_id="%104")
        base.update(overrides)
        return self._codex(**base)

    def _run(self, *, reads, store_answers, resolver, grace=30.0, frozen=None,
             max_restoring_reads=4):
        """Run one restore. ``reads`` are the records the poll loop sees, in
        order; past ``max_restoring_reads`` the test FAILS instead of polling on,
        which is what makes "verified before the grace" checkable without a clock.
        """
        store = self.swap_store(_RecordingStore(answers=dict(store_answers)))
        tmux = self.swap_tmux(_ScriptedTmux({
            **_TMUX_OURS_AND_FIRES,
            # pre-read (pane present, server pid), then pane_location reads of
            # the replacement: our pane, the launched pid.
            2: [(0, "%104\t9999"), (0, "%104\t51000")],
        }))
        queue = [frozen or self._codex()] + list(reads)
        state = {"restoring": 0}

        def _reread(_rid):
            if len(queue) > 1:
                rec = queue.pop(0)
            else:
                rec = queue[0]
            if rec.get("state") == "restoring":
                state["restoring"] += 1
                if state["restoring"] > max_restoring_reads:
                    raise AssertionError("polled past the budget: the rollout "
                                         "evidence was not used")
            return rec

        probe = unittest.mock.Mock(side_effect=resolver)
        with unittest.mock.patch.object(agent_restore, "_reread", side_effect=_reread), \
             unittest.mock.patch.object(agent_restore, "build_resume_argv",
                                        return_value=f"codex resume {self.SID}"), \
             unittest.mock.patch.object(agent_restore, "maybe_spawn_minimonitor",
                                        return_value=None), \
             unittest.mock.patch.object(agent_restore.time, "sleep"), \
             unittest.mock.patch.object(agent_restore.agent_sessions,
                                        "codex_session_for_pid", probe), \
             unittest.mock.patch.object(ops, "restore_ack_grace", return_value=grace):
            result = agent_restore.restore("7f3a2c1d")
        return result, store, tmux, probe

    _BEGIN = {
        "restore-begin": (0, "RESTORING:7f3a2c1d|deadbeef"),
        "restore-launched": (0, "LAUNCHED:7f3a2c1d"),
    }

    def test_a_matching_rollout_verifies_before_the_grace(self):
        result, store, _tmux, probe = self._run(
            reads=[self._restoring()],
            store_answers={**self._BEGIN,
                           "restore-confirm": (0, "LIVE:7f3a2c1d|rollout")},
            resolver=lambda pid, **_kw: (self.SID, "/r.jsonl", ""))
        self.assertTrue(result.ok)
        self.assertEqual("rollout", result.outcome)
        self.assertEqual("RESTORED:7f3a2c1d|rollout", result.line)
        confirm = [c for c in store.calls if c[0] == "restore-confirm"]
        self.assertEqual(1, len(confirm))
        self.assertIn("--rollout-session", confirm[0])
        self.assertEqual(self.SID, confirm[0][confirm[0].index("--rollout-session") + 1])
        self.assertEqual("51000", confirm[0][confirm[0].index("--pane-pid") + 1],
                         "the evidence is the LAUNCHED process's")
        self.assertEqual([51000], [c.args[0] for c in probe.call_args_list])
        self.assertNotIn("restore-abort", store.verbs())

    def test_a_mismatching_rollout_rolls_back(self):
        """The store persists the mismatch and exits 7; the re-read shows it,
        and `_settle` puts the stand-in back."""
        mismatched = self._restoring(last_error="deadbeef:session_mismatch")
        result, store, tmux, _probe = self._run(
            reads=[self._restoring(), mismatched],
            store_answers={**self._BEGIN,
                           "restore-confirm": (ops.EXIT_SESSION_MISMATCH,
                                               "RESTORE_SESSION_MISMATCH:7f3a2c1d"),
                           "restore-abort": (0, "ABORTING:7f3a2c1d"),
                           "standin-respawned": (0, "FROZEN:7f3a2c1d")},
            resolver=lambda pid, **_kw: ("99999999-2222-3333-4444-555555555555",
                                         "/r.jsonl", ""))
        self.assertFalse(result.ok)
        self.assertEqual("session_mismatch", result.outcome)
        confirm = [c for c in store.calls if c[0] == "restore-confirm"]
        self.assertEqual(1, len(confirm),
                         "the coordinator itself reported the evidence")
        self.assertEqual("99999999-2222-3333-4444-555555555555",
                         confirm[0][confirm[0].index("--rollout-session") + 1])
        self.assertIn("restore-abort", store.verbs())
        self.assertEqual(2, len(tmux.destructive()),
                         "the forward respawn, then the rollback respawn")

    def test_no_rollout_yet_falls_back_to_liveness(self):
        """CONTROL. A miss is never a verdict: the grace runs out and the
        liveness confirm keeps the captures, as before."""
        for miss in ("no_match", "no_process", "ambiguous"):
            with self.subTest(miss=miss):
                result, store, _tmux, _probe = self._run(
                    reads=[self._restoring()],
                    store_answers={**self._BEGIN,
                                   "restore-confirm": (0, "LIVE:7f3a2c1d|liveness")},
                    resolver=lambda pid, _m=miss, **_kw: ("", "", _m),
                    grace=0, max_restoring_reads=10)
                self.assertTrue(result.ok)
                self.assertEqual("liveness", result.outcome)
                confirm = [c for c in store.calls if c[0] == "restore-confirm"]
                self.assertEqual(1, len(confirm))
                self.assertNotIn("--rollout-session", confirm[0])

    def test_a_claude_record_or_a_repick_never_reads_a_rollout(self):
        cases = (
            ("claude", dict(agent_string="claudecode/opus5", agent_kind="claudecode"),
             dict(agent_kind="claudecode")),
            ("repick", {}, dict(restore_mode="repick")),
        )
        for label, frozen_over, restoring_over in cases:
            with self.subTest(case=label):
                result, _store, _tmux, probe = self._run(
                    frozen=self._codex(**frozen_over),
                    reads=[self._restoring(**restoring_over)],
                    store_answers={**self._BEGIN,
                                   "restore-confirm": (0, "LIVE:7f3a2c1d|liveness")},
                    resolver=lambda pid, **_kw: (self.SID, "/r.jsonl", ""),
                    grace=0, max_restoring_reads=10)
                self.assertEqual("liveness", result.outcome)
                probe.assert_not_called()

    def test_a_mismatch_found_after_a_refused_confirm_rolls_back(self):
        """t2040 D3: the hook persisted a mismatch after the last poll, so the
        store REFUSES the liveness confirm; the re-read must be settled."""
        mismatched = self._restoring(last_error="deadbeef:session_mismatch")
        result, store, _tmux, _probe = self._run(
            reads=[self._restoring(), mismatched],
            store_answers={**self._BEGIN,
                           "restore-confirm": (ops.EXIT_TRANSITION_REFUSED,
                                               "TRANSITION_REFUSED:7f3a2c1d|restoring|restore-confirm"),
                           "restore-abort": (0, "ABORTING:7f3a2c1d"),
                           "standin-respawned": (0, "FROZEN:7f3a2c1d")},
            resolver=lambda pid, **_kw: ("", "", "no_match"),
            grace=0, max_restoring_reads=10)
        self.assertFalse(result.ok)
        self.assertEqual("session_mismatch", result.outcome)
        self.assertIn("restore-abort", store.verbs(),
                      "a refused confirm over a mismatch must roll back")

    def test_decide_reads_a_rollout_ack_as_verified_success(self):
        self.swap_tmux(_ScriptedTmux({}))
        decided = agent_restore._decide_from_record(
            "7f3a2c1d", self._restoring(state="live", ack="rollout"), "deadbeef",
            "codex")
        self.assertTrue(decided.ok)
        self.assertEqual("rollout", decided.outcome)
        self.assertEqual("RESTORED:7f3a2c1d|rollout", decided.line)



# ═════════════════════ re-pick with context (t2392_2) ═══════════════════════

import shutil  # noqa: E402
import subprocess  # noqa: E402
import time  # noqa: E402

sys.path.insert(0, str(REPO_ROOT / "tests"))
import test_repick_context as trc  # noqa: E402  (module only: no names re-collected)
import repick_context  # noqa: E402

#: The interpreter resolver behind the shell helper reads the real HOME; the
#: store tests scratch HOME, so the one helper run gets this one back.
_REAL_HOME = os.environ.get("HOME", "")

_PICK_CMD = "env AITASK_AGENT_STRING=claudecode/opus5 claude '/aitask-pick 1705'"
_TOKEN = "c" * 32


def setUpModule():
    """No test in this file may start a REAL detached sweep of the user's store.

    `main()` now spawns one as its last action; the tests that pin that spawn
    patch it themselves, and the one timing test runs the CLI as a subprocess
    against a scratch store.
    """
    global _REAL_SPAWN_SWEEP
    _REAL_SPAWN_SWEEP = agent_restore._spawn_sweep
    agent_restore._spawn_sweep = lambda: None


def tearDownModule():
    agent_restore._spawn_sweep = _REAL_SPAWN_SWEEP


# Every kind's markers, deduplicated. Accepts a flat tuple too, so the gate
# tests still import against a pre-per-kind module (the negative control).
_MARKER_SETS = agent_restore.CONTEXT_CONSUMER_MARKERS
_ALL_CONSUMER_MARKERS = tuple(dict.fromkeys(
    m for kind_markers in (_MARKER_SETS.values() if isinstance(_MARKER_SETS, dict)
                           else (_MARKER_SETS,)) for m in kind_markers))


_CAPABILITY_TOKENS: dict[str, list[str]] = {}
for _rel, _token in (t for kind_caps in getattr(agent_restore, "CONTEXT_CONSUMER_CAPABILITIES",
                                                {}).values() for t in kind_caps):
    _CAPABILITY_TOKENS.setdefault(_rel, []).append(_token)


def _consumer_root(tmp: str, *, markers=_ALL_CONSUMER_MARKERS, tokens: bool = True) -> str:
    """A project root shipping ``markers`` (default: every kind's consumer),
    each carrying its capability tokens unless ``tokens`` is false."""
    for rel in markers:
        path = Path(tmp) / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        body = "x\n" + ("".join(f"<!-- {t} -->\n" for t in _CAPABILITY_TOKENS.get(rel, []))
                        if tokens else "")
        path.write_text(body, encoding="utf-8")
    return tmp


class TestContextGate(unittest.TestCase):
    """`repick_launch` / `context_blocker`: gate on the agent that LAUNCHES."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = _consumer_root(tmp.name)

    def _gate(self, rec, cmd):
        with unittest.mock.patch.object(agent_restore, "pick_launch_argv",
                                        return_value=(cmd, "agent-pick-1705")) as helper:
            got_cmd, agent = agent_restore.repick_launch(rec)
            reason = agent_restore.context_blocker(rec, got_cmd, agent)
        return got_cmd, agent, reason, helper

    def test_a_claudecode_record_passes_and_the_command_is_unchanged(self):
        cmd, agent, reason, helper = self._gate(_rec(root=self.root), _PICK_CMD)
        self.assertEqual(("", "claudecode/opus5", _PICK_CMD), (reason, agent, cmd))
        helper.assert_called_once()

    def test_a_blank_string_is_judged_by_what_the_default_launches(self):
        rec = _rec(root=self.root, agent_string="", agent_kind="claudecode")
        _, _, reason, _ = self._gate(
            rec, "env AITASK_AGENT_STRING=opencode/glm opencode '/aitask-pick 1705'")
        self.assertEqual("context_unsupported:opencode", reason)
        _, _, reason, _ = self._gate(rec, _PICK_CMD)
        self.assertEqual("", reason, "a default that resolves to claudecode passes")

    def test_a_command_without_the_prefix_is_an_unknown_launch_agent(self):
        _, agent, reason, _ = self._gate(_rec(root=self.root), "claude '/aitask-pick 1705'")
        self.assertEqual(("", "context_unsupported:unknown_launch_agent"), (agent, reason))

    def test_a_codex_launch_passes(self):
        self.assertIn("codex", agent_restore.CONTEXT_CONSUMER_KINDS)
        _, agent, reason, _ = self._gate(
            _rec(root=self.root, agent_string="codex/gpt5", agent_kind="codex"),
            "env AITASK_AGENT_STRING=codex/gpt5 codex '/aitask-pick 1705'")
        self.assertEqual(("", "codex/gpt5"), (reason, agent))

    def test_opencode_and_agy_launches_are_refused(self):
        for string in ("opencode/glm", "agy/gem3"):
            with self.subTest(string=string):
                _, _, reason, _ = self._gate(
                    _rec(root=self.root, agent_string=string),
                    f"env AITASK_AGENT_STRING={string} x '/aitask-pick 1705'")
                self.assertEqual(f"context_unsupported:{string.split('/')[0]}", reason)

    def test_a_codex_launch_with_only_the_claude_markers_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = _consumer_root(tmp, markers=agent_restore.CONTEXT_CONSUMER_MARKERS["claudecode"])
            _, _, reason, _ = self._gate(
                _rec(root=root, agent_string="codex/gpt5"),
                "env AITASK_AGENT_STRING=codex/gpt5 codex '/aitask-pick 1705'")
        self.assertEqual("context_unsupported:destination", reason)

    def test_a_root_missing_either_marker_is_refused_as_destination(self):
        claude = agent_restore.CONTEXT_CONSUMER_MARKERS["claudecode"]
        for missing in claude:
            keep = tuple(m for m in claude if m != missing)
            with self.subTest(missing=missing), tempfile.TemporaryDirectory() as tmp:
                root = _consumer_root(tmp, markers=keep)
                _, _, reason, _ = self._gate(_rec(root=root), _PICK_CMD)
                self.assertEqual("context_unsupported:destination", reason)

    def test_the_claudecode_markers_are_unchanged(self):
        self.assertEqual(agent_restore.CONTEXT_CONSUMER_MARKERS["claudecode"], (
            ".aitask-scripts/aitask_repick_context.sh",
            ".claude/skills/task-workflow/prior-session-context.md"))
        with tempfile.TemporaryDirectory() as tmp:
            root = _consumer_root(tmp, markers=agent_restore.CONTEXT_CONSUMER_MARKERS["claudecode"])
            _, _, reason, _ = self._gate(_rec(root=root), _PICK_CMD)
        self.assertEqual("", reason, "the claudecode markers alone still admit a Claude re-pick")

    def test_markers_are_judged_per_launch_kind(self):
        """Codex renders from the Claude procedure source, and also needs its own
        stub and tool mapping; a Claude re-pick needs none of the Codex files."""
        codex_cmd = "env AITASK_AGENT_STRING=codex/gpt5 codex '/aitask-pick 1705'"
        codex = agent_restore.CONTEXT_CONSUMER_MARKERS["codex"]
        claude = agent_restore.CONTEXT_CONSUMER_MARKERS["claudecode"]
        self.assertLessEqual(set(claude), set(codex))
        self.assertIn(".agents/skills/aitask-pick/SKILL.md", codex)
        self.assertIn(".agents/skills/codex_tool_mapping.md", codex)
        rec = _rec(agent_string="codex/gpt5")
        with unittest.mock.patch.object(agent_restore, "CONTEXT_CONSUMER_KINDS",
                                        ("claudecode", "codex")):
            with tempfile.TemporaryDirectory() as tmp:
                rec["root"] = _consumer_root(tmp, markers=claude)
                self.assertEqual("context_unsupported:destination",
                                 self._gate(rec, codex_cmd)[2],
                                 "a Codex launch with only the Claude markers")
            for missing in codex:
                keep = tuple(m for m in codex if m != missing)
                with self.subTest(missing=missing), tempfile.TemporaryDirectory() as tmp:
                    rec["root"] = _consumer_root(tmp, markers=keep)
                    self.assertEqual("context_unsupported:destination",
                                     self._gate(rec, codex_cmd)[2])
            with tempfile.TemporaryDirectory() as tmp:
                rec["root"] = _consumer_root(tmp, markers=codex)
                self.assertEqual("", self._gate(rec, codex_cmd)[2])
        with tempfile.TemporaryDirectory() as tmp:
            only_codex = tuple(m for m in codex if m not in claude)
            root = _consumer_root(tmp, markers=only_codex)
            self.assertEqual("context_unsupported:destination",
                             self._gate(_rec(root=root), _PICK_CMD)[2],
                             "a Claude launch with only the Codex-only markers")

    _CODEX_CMD = "env AITASK_AGENT_STRING=codex/gpt5 codex '/aitask-pick 1705'"

    def _codex_reason(self, root: str) -> str:
        return self._gate(_rec(root=root, agent_string="codex/gpt5"), self._CODEX_CMD)[2]

    def test_a_codex_destination_needs_the_capability_tokens(self):
        """Presence is not enough: an older framework ships every Codex file
        but not the not-a-restart rule its live proof ran against."""
        caps = agent_restore.CONTEXT_CONSUMER_CAPABILITIES["codex"]
        self.assertEqual({rel for rel, _t in caps},
                         {".agents/skills/codex_tool_mapping.md",
                          ".claude/skills/task-workflow/prior-session-context.md"})
        codex = agent_restore.CONTEXT_CONSUMER_MARKERS["codex"]
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual("context_unsupported:destination",
                             self._codex_reason(_consumer_root(tmp, markers=codex, tokens=False)))
        for rel, token in caps:
            with self.subTest(without=token), tempfile.TemporaryDirectory() as tmp:
                root = _consumer_root(tmp, markers=codex)
                (Path(root) / rel).write_text("x\n", encoding="utf-8")
                self.assertEqual("context_unsupported:destination", self._codex_reason(root))
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual("", self._codex_reason(_consumer_root(tmp, markers=codex)))

    def test_the_shipped_files_without_their_tokens_are_refused(self):
        """The control with the real files: this checkout's own Codex consumer
        files pass, and the same files with only the token lines removed (the
        pre-fix framework's shape) are refused."""
        codex = agent_restore.CONTEXT_CONSUMER_MARKERS["codex"]
        for strip in (False, True):
            with self.subTest(stripped=strip), tempfile.TemporaryDirectory() as tmp:
                for rel in codex:
                    text = (REPO_ROOT / rel).read_text(encoding="utf-8")
                    if strip:
                        text = "\n".join(line for line in text.split("\n")
                                         if "ait-capability:" not in line)
                    dst = Path(tmp) / rel
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    dst.write_text(text, encoding="utf-8")
                self.assertEqual("context_unsupported:destination" if strip else "",
                                 self._codex_reason(tmp))

    def test_each_token_sits_beside_the_rule_it_certifies(self):
        rules = {
            ".agents/skills/codex_tool_mapping.md": "is **not** a restart",
            ".claude/skills/task-workflow/prior-session-context.md": "Display this line **verbatim**",
        }
        for rel, token in agent_restore.CONTEXT_CONSUMER_CAPABILITIES["codex"]:
            with self.subTest(file=rel):
                text = (REPO_ROOT / rel).read_text(encoding="utf-8")
                self.assertEqual(1, text.count(token))
                after = text[text.index(token):][:1200]
                self.assertIn(rules[rel], after, "the token must precede its rule")

    def test_a_token_must_match_completely(self):
        """A later version sharing the prefix (`-v10` for `-v1`) or a longer
        token name never satisfies the requirement; surrounding punctuation of
        the shipped comment form does."""
        codex = agent_restore.CONTEXT_CONSUMER_MARKERS["codex"]
        caps = agent_restore.CONTEXT_CONSUMER_CAPABILITIES["codex"]
        variants = {
            "v10": lambda t: t + "0",
            "suffixed": lambda t: t + "-draft",
            "dotted": lambda t: t + ".1",
            "prefixed": lambda t: "x" + t,
        }
        for name, change in variants.items():
            with self.subTest(variant=name), tempfile.TemporaryDirectory() as tmp:
                root = _consumer_root(tmp, markers=codex, tokens=False)
                for rel, token in caps:
                    (Path(root) / rel).write_text(f"x\n<!-- {change(token)} -->\n", encoding="utf-8")
                self.assertEqual("context_unsupported:destination", self._codex_reason(root))
        for form in ("<!-- {t} (note) -->", "{t}", "({t})", "<!-- {t} -->"):
            with self.subTest(form=form), tempfile.TemporaryDirectory() as tmp:
                root = _consumer_root(tmp, markers=codex, tokens=False)
                for rel, token in caps:
                    (Path(root) / rel).write_text("x\n" + form.format(t=token) + "\n",
                                                  encoding="utf-8")
                self.assertEqual("", self._codex_reason(root))

    def test_a_symlinked_capability_file_is_refused(self):
        codex = agent_restore.CONTEXT_CONSUMER_MARKERS["codex"]
        rel = ".agents/skills/codex_tool_mapping.md"
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as other:
            root = _consumer_root(tmp, markers=codex)
            real = Path(other) / "mapping.md"
            real.write_text((Path(root) / rel).read_text(encoding="utf-8"), encoding="utf-8")
            (Path(root) / rel).unlink()
            (Path(root) / rel).symlink_to(real)
            self.assertEqual("context_unsupported:destination", self._codex_reason(root))

    def test_claudecode_needs_no_capability_token(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = _consumer_root(tmp, markers=agent_restore.CONTEXT_CONSUMER_MARKERS["claudecode"],
                                  tokens=False)
            self.assertEqual("", self._gate(_rec(root=root), _PICK_CMD)[2])

    def test_a_consumer_kind_without_markers_is_refused_as_destination(self):
        cmd = "env AITASK_AGENT_STRING=opencode/glm x '/aitask-pick 1705'"
        with unittest.mock.patch.object(agent_restore, "CONTEXT_CONSUMER_KINDS",
                                        ("claudecode", "opencode")):
            self.assertEqual("context_unsupported:destination",
                             self._gate(_rec(root=self.root, agent_string="opencode/glm"),
                                        cmd)[2])

    def test_no_task_id_and_no_command(self):
        self.assertEqual("no_task_id", agent_restore.context_blocker(
            _rec(root=self.root, task_id=""), None, ""))
        self.assertEqual("binary", agent_restore.context_blocker(
            _rec(root=self.root), None, ""))

    def test_refusal_notes_name_the_reason_and_the_plain_key(self):
        note = agent_restore.context_refusal_note
        self.assertIn("this project has no consumer — use P",
                      note("context_unsupported:destination", "P"))
        self.assertIn("would relaunch as opencode — use P",
                      note("context_unsupported:opencode", "P"))
        self.assertIn("is unknown", note("context_unsupported:unknown_launch_agent", "P"))
        self.assertNotIn("use ", note("context_unsupported:opencode", ""))


class _CtxStore(_RecordingStore):
    """`_RecordingStore` that also logs each verb into a shared event list."""

    def __init__(self, events, answers):
        super().__init__(answers=answers)
        self.events = events

    def __call__(self, *argv, timeout: float = 20.0):
        self.events.append(argv[0] if argv else "")
        return super().__call__(*argv, timeout=timeout)


class _CtxRestoreHarness(_SwapMixin):
    """`restore(..., repick=True, with_context=True)` against a `_Server`.

    `prepare_context` and `spawn_discard_detached` are patched ON THE
    `repick_context` MODULE (the engine imports it lazily, so the patch reaches
    it); every other seam is the real one unless a test overrides it.
    """

    STORE = dict(TestRestoreSurvivorGuard.STORE)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = _consumer_root(tmp.name)
        self.events: list[str] = []
        self.discards = unittest.mock.Mock(side_effect=lambda *a, **k: self.events.append(
            "discard") or True)
        self.prepared: list[dict] = []

    def ctx_rec(self, **over):
        base = dict(root=self.root, op_nonce=_NONCE)
        base.update(over)
        return _rec(**base)

    def prepare_ok(self, record, record_id, nonce, *, budget, token=None):
        self.events.append("prepare")
        self.prepared.append(dict(record))
        return True, "transcript", _TOKEN

    def run_ctx(self, server, *, rec=None, reread=None, store=None, fail_at=None,
            prepare=None, discover=None, boot=("", "stale_path"), extra=()):
        self.store = self.swap_store(_CtxStore(self.events, dict(store or self.STORE)))
        self.swap_tmux(server)
        rec = rec or self.ctx_rec()

        def default_reread(_id, timeout=None):
            self.events.append("reread" if timeout is None else "reread:ctx")
            return rec

        real_survivor = agent_restore._survivor_refusal

        def survivor(record_id):
            self.events.append("survivor")
            return real_survivor(record_id)

        with contextlib.ExitStack() as stack:
            for target, name, value in (
                (agent_restore, "_reread", reread or default_reread),
                (agent_restore, "pick_launch_argv", lambda *a, **k: (_PICK_CMD, "w")),
                (agent_restore, "_survivor_refusal", survivor),
                (agent_restore, "discover_aitasks_sessions",
                 discover or unittest.mock.Mock(
                     return_value=[_session(root=rec.get("root") or self.root)])),
                (agent_restore, "_bootstrap_project_session",
                 unittest.mock.Mock(return_value=boot)),
                (agent_restore, "maybe_spawn_minimonitor", lambda *a, **k: "%999"),
                (ops, "restore_ack_grace", lambda *a, **k: 0),
                (agent_sessions_mod(), "standin_command", lambda *a, **k: "standin x"),
                (repick_context, "prepare_context", prepare or self.prepare_ok),
                (repick_context, "spawn_discard_detached", self.discards),
                *extra,
            ):
                stack.enter_context(unittest.mock.patch.object(target, name, value))
            stack.enter_context(_EnvGuard(AITASKS_TEST_MODE="1",
                                          AITASKS_RESTORE_FAIL_AT=fail_at))
            self.stderr = stack.enter_context(
                unittest.mock.patch("sys.stderr", new_callable=io.StringIO))
            return agent_restore.restore(_RID, repick=True, with_context=True)

    # -- readers ---------------------------------------------------------------
    def full_discards(self):
        return [c for c in self.discards.call_args_list
                if c.kwargs.get("published_too") is True]

    def assert_discarded(self):
        calls = self.full_discards()
        self.assertEqual(1, len(calls), "exactly one full discard of this handoff")
        (call,) = calls
        self.assertEqual((_RID, _NONCE, _TOKEN), tuple(call.args))

    def assert_retained(self):
        self.assertEqual([], self.full_discards(),
                         "an uncertain replacement may be reading the handoff")

    def respawn_branches(self, server):
        return [c[-1] for c in server.calls
                if c[0] == "if-shell" and "respawn-pane" in c[-1]]


import contextlib  # noqa: E402
import io  # noqa: E402


def _same_pane_server():
    server = _Server()
    _survivor(server, pane_id="%104", ready=_RID, mark="")
    return server


class TestContextRestoreGateAndCli(_CtxRestoreHarness, unittest.TestCase):

    def test_every_refusal_writes_nothing(self):
        for rec, why in (
            (self.ctx_rec(agent_string="opencode/glm"), "context_unsupported:opencode"),
            (self.ctx_rec(root=tempfile.gettempdir()), "context_unsupported:destination"),
        ):
            with self.subTest(why=why):
                cmd = (f"env AITASK_AGENT_STRING={rec['agent_string']} x "
                       "'/aitask-pick 1705'")
                server = _same_pane_server()
                result = self.run_ctx(server, rec=rec, extra=(
                    (agent_restore, "pick_launch_argv", lambda *a, _c=cmd, **k: (_c, "w")),))
                self.assertEqual(f"RESTORE_FAILED:{_RID}|{why}", result.line)
                self.assertEqual("context_unsupported", result.outcome)
                self.assertNotIn("restore-begin", self.store.verbs())
                self.assertEqual([], self.respawn_branches(server))

    def test_the_resolver_runs_once_and_its_command_is_launched(self):
        helper = unittest.mock.Mock(return_value=(_PICK_CMD, "w"))
        server = _same_pane_server()
        self.run_ctx(server, extra=((agent_restore, "pick_launch_argv", helper),))
        self.assertEqual(1, helper.call_count)
        (branch,) = self.respawn_branches(server)
        self.assertIn("aitask-pick 1705", branch)

    def test_cli_grammar(self):
        with unittest.mock.patch("sys.stderr"), unittest.mock.patch("sys.stdout"), \
             unittest.mock.patch.object(agent_restore, "restore") as restore:
            self.assertEqual(2, agent_restore.main(["restore", "x", "--with-context"]))
            self.assertEqual(2, agent_restore.main(
                ["restore", "--all", "--repick", "--with-context"]))
            self.assertFalse(restore.called)
            restore.return_value = agent_restore.RestoreResult(
                _RID, False, "context_unsupported",
                f"RESTORE_FAILED:{_RID}|context_unsupported:opencode")
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = agent_restore.main(["restore", _RID, "--repick", "--with-context"])
        self.assertEqual(1, rc)
        restore.assert_called_once_with(_RID, repick=True, session=None, with_context=True)
        self.assertEqual(f"RESTORE_FAILED:{_RID}|context_unsupported:opencode\n", buf.getvalue())


class TestContextBuildUnderTheLease(_CtxRestoreHarness, unittest.TestCase):

    def test_order_begin_survivor_reread_prepare_launch(self):
        server = _same_pane_server()
        server.after = lambda srv, args: (self.events.append("launch")
                                          if args[0] == "if-shell" and "respawn-pane" in args[-1]
                                          else None)
        result = self.run_ctx(server)
        self.assertTrue(result.ok, result.line)
        ev = self.events
        begin = ev.index("restore-begin")
        survivor = ev.index("survivor", begin)
        reread = ev.index("reread:ctx", survivor)
        prepare = ev.index("prepare", reread)
        self.assertLess(prepare, ev.index("launch"))

    def test_the_env_carries_the_context_flag_only_when_published(self):
        server = _same_pane_server()
        self.run_ctx(server)
        (branch,) = self.respawn_branches(server)
        self.assertIn("-e AITASK_RESTORE_CONTEXT=1", branch)
        self.assertEqual(6, branch.count(" -e "))

        server = _same_pane_server()
        self.run_ctx(server, prepare=lambda *a, **k: (False, "no_content", _TOKEN))
        (branch,) = self.respawn_branches(server)
        self.assertNotIn("AITASK_RESTORE_CONTEXT", branch)
        self.assertIn("context: none (no_content)", self.stderr.getvalue())

    def test_the_build_input_is_the_under_lease_reread(self):
        reads = iter([self.ctx_rec(transcript_path="/first")])

        def reread(_id, timeout=None):
            return next(reads, self.ctx_rec(transcript_path="/second"))
        self.run_ctx(_same_pane_server(), reread=reread)
        self.assertEqual("/second", self.prepared[0]["transcript_path"])

    def test_a_changed_lease_builds_nothing_and_still_launches(self):
        def reread(_id, timeout=None):
            return self.ctx_rec(op_nonce="0badf00d" if timeout else _NONCE)
        server = _same_pane_server()
        result = self.run_ctx(server, reread=reread)
        self.assertEqual([], self.prepared)
        self.assertIn("context: none (record_changed)", self.stderr.getvalue())
        self.assertEqual(1, len(self.respawn_branches(server)))
        self.assertNotIn("RESTORE_FAILED", result.line.split("|")[0])

    _ODD_STORE = "/tmp/a store/with 'quotes' and $dollar;semi"

    def _launched_commands(self, server, rec, *, prepare=None):
        seen: list[str] = []
        real_respawn = ops.respawn_if_stamped
        real_launch = agent_restore._launch_into_new_window

        def respawn(pane_id, command, **kw):
            seen.append(command)
            return real_respawn(pane_id, command, **kw)

        def launch(rec_, command, env, **kw):
            seen.append(agent_restore._env_prefixed(command, env))
            return real_launch(rec_, command, env, **kw)
        with _EnvGuard(AITASKS_REPICK_CONTEXT_DIR=self._ODD_STORE):
            self.run_ctx(server, rec=rec, prepare=prepare, extra=(
                (ops, "respawn_if_stamped", respawn),
                (agent_restore, "_launch_into_new_window", launch)))
        return seen

    def test_a_caller_only_store_override_rides_the_launch_command(self):
        """The replacement runs in the tmux SERVER's environment: a store chosen
        only in the coordinator's must travel on the command, quoted."""
        for label, server, rec in (
                ("same pane", _same_pane_server(), self.ctx_rec()),
                ("new window", _Server(), self.ctx_rec(pane_id=""))):
            with self.subTest(label):
                (cmd,) = self._launched_commands(server, rec)
                words = shlex.split(cmd)
                self.assertIn(f"AITASKS_REPICK_CONTEXT_DIR={self._ODD_STORE}", words)
                self.assertEqual("/aitask-pick 1705", words[-1])
                if label == "same pane":
                    (branch,) = self.respawn_branches(server)
                    self.assertIn(ops.tmux_quote(cmd), branch,
                                  "the pinned command reaches tmux tmux-quoted")
                    self.assertNotIn("-e AITASKS_REPICK_CONTEXT_DIR", branch)

    def test_no_store_is_pinned_without_a_published_digest(self):
        (cmd,) = self._launched_commands(
            _same_pane_server(), self.ctx_rec(),
            prepare=lambda *a, **k: (False, "no_content", _TOKEN))
        self.assertNotIn("AITASKS_REPICK_CONTEXT_DIR", cmd)
        self.assertEqual(_PICK_CMD, cmd)

    def test_no_build_failure_becomes_restore_failed(self):
        for prep in (lambda *a, **k: (False, "publish_timeout", _TOKEN),
                     unittest.mock.Mock(side_effect=RuntimeError("boom"))):
            with self.subTest(prep=prep):
                result = self.run_ctx(_same_pane_server(), prepare=prep)
                self.assertTrue(result.ok, result.line)


class TestContextDisposal(_CtxRestoreHarness, unittest.TestCase):
    """Discard only on positive evidence that no replacement is running."""

    # -- retained ----------------------------------------------------------------
    def test_success_retains(self):
        self.assertTrue(self.run_ctx(_same_pane_server()).ok)
        self.assert_retained()

    def test_an_ack_failure_retains(self):
        result = self.run_ctx(_same_pane_server(), fail_at="ack")
        self.assertEqual("ack", result.outcome)
        self.assert_retained()

    def test_a_refused_confirm_retains(self):
        store = dict(self.STORE, **{"restore-confirm": (1, "REFUSED")})
        result = self.run_ctx(_same_pane_server(), store=store)
        self.assertEqual("confirm_refused", result.outcome)
        self.assert_retained()

    def test_a_nonce_mismatch_retains(self):
        store = dict(self.STORE, **{"restore-launched": (ops.EXIT_NONCE_MISMATCH, "NONCE")})
        result = self.run_ctx(_same_pane_server(), store=store)
        self.assertEqual("nonce_mismatch", result.outcome)
        self.assert_retained()

    def _mismatch(self, server, store=None):
        first = {"n": 0}

        def reread(_id, timeout=None):
            first["n"] += 1
            if first["n"] <= 2:
                return self.ctx_rec(pane_id="")
            return self.ctx_rec(pane_id="", state="restoring",
                                last_error=f"{_NONCE}:session_mismatch")
        return self.run_ctx(server, rec=self.ctx_rec(pane_id=""), reread=reread, store=store)

    def test_a_rollback_whose_respawn_fired_discards(self):
        result = self._mismatch(_Server())
        self.assertEqual("session_mismatch", result.outcome)
        self.assert_discarded()

    def test_a_rollback_whose_respawn_did_not_fire_retains(self):
        server = _Server()
        server.respawn_fails = True
        self.assertEqual("session_mismatch", self._mismatch(server).outcome)
        self.assert_retained()

    def test_an_abort_refused_rollback_retains(self):
        store = dict(self.STORE, **{"restore-abort": (1, "TRANSITION_REFUSED:x")})
        self._mismatch(_Server(), store=store)
        self.assert_retained()

    # -- definite ----------------------------------------------------------------
    def test_a_respawn_stage_failure_discards_with_the_attempts_identity(self):
        result = self.run_ctx(_same_pane_server(), fail_at="respawn")
        self.assertEqual("respawn", result.outcome)
        self.assert_discarded()

    def test_no_target_session_discards(self):
        result = self.run_ctx(_Server(), rec=self.ctx_rec(pane_id=""),
                          discover=unittest.mock.Mock(return_value=[]))
        self.assertEqual("respawn", result.outcome)
        self.assert_discarded()

    def test_a_launch_that_created_nothing_discards(self):
        server = _Server()
        server.new_window_creates = False
        self.run_ctx(server, rec=self.ctx_rec(pane_id=""))
        self.assert_discarded()

    def test_a_failed_stamp_whose_kill_landed_discards(self):
        result = self.run_ctx(_Server(), rec=self.ctx_rec(pane_id=""), fail_at="stamp")
        self.assertIn("respawn:stamp", result.line)
        self.assert_discarded()

    # -- uncertain / unknown -------------------------------------------------------
    def test_uncertain_new_window_shapes_retain(self):
        for stages in ("identify,lookup", "stamp,cleanup", "abandon"):
            with self.subTest(stages=stages):
                self.discards.reset_mock()
                self.run_ctx(_Server(), rec=self.ctx_rec(pane_id=""), fail_at=stages)
                self.assert_retained()

    def test_an_unrecognised_launch_error_retains(self):
        launch = unittest.mock.Mock(return_value=("", 0, "never-seen-before"))
        self.run_ctx(_Server(), rec=self.ctx_rec(pane_id=""),
                 extra=((agent_restore, "_launch_into_new_window", launch),))
        self.assertIn("disposal", launch.call_args.kwargs)
        self.assertEqual({"replacement": "unknown"}, launch.call_args.kwargs["disposal"])
        self.assert_retained()

    # -- same pane dispatched but unverified, then a fallback that starts nothing --
    def _same_pane_then_no_target(self, *, sent: bool, why: str):
        def respawn(pane_id, command, *, dispatched=None, **kw):
            if sent and dispatched is not None:
                dispatched["sent"] = True
            return False, "", 0, why
        return self.run_ctx(_same_pane_server(),
                        discover=unittest.mock.Mock(return_value=[]),
                        extra=((ops, "respawn_if_stamped", respawn),))

    def test_dispatched_but_unverified_then_no_target_retains(self):
        for why in ("pane-gone", "server-restarted"):
            with self.subTest(why=why):
                self.discards.reset_mock()
                result = self._same_pane_then_no_target(sent=True, why=why)
                self.assertFalse(result.ok)
                self.assert_retained()

    def test_controls_nothing_dispatched_or_a_same_server_miss_discards(self):
        for sent, why in ((False, "pane-gone"), (True, "stamp-mismatch"),
                          (True, "respawn-failed")):
            with self.subTest(sent=sent, why=why):
                self.discards.reset_mock()
                self._same_pane_then_no_target(sent=sent, why=why)
                self.assert_discarded()

    # -- identity and exceptions ---------------------------------------------------
    def test_disposal_reads_nothing_back(self):
        counts = []
        for dispose in (True, False):
            n = {"reads": 0}

            def reread(_id, timeout=None):
                n["reads"] += 1
                return self.ctx_rec()
            extra = () if dispose else (
                (agent_restore, "_dispose_context", lambda *a, **k: None),)
            self.run_ctx(_same_pane_server(), reread=reread, fail_at="respawn", extra=extra)
            counts.append(n["reads"])
        self.assertEqual(counts[0], counts[1])

    def test_an_exception_after_a_fired_launch_propagates_and_retains(self):
        def boom(stage):
            if stage == "respawn":
                raise RuntimeError("after the launch")
        with self.assertRaises(RuntimeError):
            self.run_ctx(_same_pane_server(), extra=((ops, "pause_at", boom),))
        self.assert_retained()

    def test_an_exception_after_definite_evidence_still_discards(self):
        with self.assertRaises(RuntimeError):
            self.run_ctx(_same_pane_server(), fail_at="respawn", extra=(
                (agent_restore, "_rollback",
                 unittest.mock.Mock(side_effect=RuntimeError("rollback broke"))),))
        self.assert_discarded()

    def test_a_plain_repick_never_disposes(self):
        self.swap_store(_CtxStore(self.events, dict(self.STORE)))
        self.swap_tmux(_same_pane_server())
        with unittest.mock.patch.object(agent_restore, "_reread",
                                        return_value=self.ctx_rec()), \
             unittest.mock.patch.object(agent_restore, "build_repick_argv",
                                        return_value="claude x"), \
             unittest.mock.patch.object(ops, "restore_ack_grace", return_value=0), \
             unittest.mock.patch.object(repick_context, "prepare_context") as prep, \
             unittest.mock.patch.object(repick_context, "spawn_discard_detached",
                                        self.discards), \
             _EnvGuard(AITASKS_TEST_MODE="1", AITASKS_RESTORE_FAIL_AT="respawn"):
            agent_restore.restore(_RID, repick=True)
        self.assertFalse(prep.called)
        self.assertFalse(self.discards.called)


class TestLaunchDisposalFacts(_LaunchHarness, unittest.TestCase):
    """`_launch_into_new_window(..., disposal=slot)` sets only KNOWN facts."""

    def _slot(self, stages=None, server=None, **kw):
        slot: dict = {}
        server = server or _Server()
        self.swap_tmux(server)
        with unittest.mock.patch.object(agent_restore, "discover_aitasks_sessions",
                                        kw.get("discover") or unittest.mock.Mock(
                                            return_value=[_session()])), \
             unittest.mock.patch.object(agent_restore, "_bootstrap_project_session",
                                        return_value=("", "stale_path")), \
             unittest.mock.patch.object(agent_restore, "maybe_spawn_minimonitor",
                                        return_value="%999"), \
             _EnvGuard(AITASKS_TEST_MODE="1", AITASKS_RESTORE_FAIL_AT=stages):
            result = agent_restore._launch_into_new_window(
                _rec(), "claude x", dict(_ENV), disposal=slot)
        return result, slot

    def test_uncertain_returns_leave_the_slot_untouched(self):
        for stages in ("identify,lookup", "stamp,cleanup", "abandon"):
            with self.subTest(stages=stages):
                _, slot = self._slot(stages)
                self.assertEqual({}, slot)

    def test_a_clean_launch_leaves_the_slot_untouched(self):
        (_, _, err), slot = self._slot()
        self.assertEqual(("", {}), (err, slot))

    def test_definite_shapes(self):
        server = _Server()
        server.new_window_creates = False
        self.assertEqual("none", self._slot(server=server)[1]["replacement"])
        self.assertEqual("none", self._slot(
            discover=unittest.mock.Mock(return_value=[]))[1]["replacement"])
        self.assertEqual("removed", self._slot("stamp")[1]["replacement"])


class TestRespawnDispatchedOutParameter(_SwapMixin, unittest.TestCase):

    def _respawn(self, answers):
        self.swap_tmux(_ScriptedTmux(answers))
        sent: dict = {}
        result = ops.respawn_if_stamped("%104", "claude x", option="@aitask_frozen",
                                        expect=_RID, dispatched=sent)
        return result, sent

    def test_a_pre_read_miss_dispatches_nothing(self):
        (fired, _, _, why), sent = self._respawn({2: (1, ""), 5: (1, "")})
        self.assertEqual((False, "pane-gone", {}), (fired, why, sent))

    def test_a_failed_after_read_is_dispatched_pane_gone(self):
        (fired, _, _, why), sent = self._respawn({2: (0, "%104\t9999"), 5: (1, "")})
        self.assertEqual((False, "pane-gone", {"sent": True}), (fired, why, sent))

    def test_a_fired_respawn_is_dispatched(self):
        (fired, *_), sent = self._respawn(_TMUX_OURS_AND_FIRES)
        self.assertEqual((True, {"sent": True}), (fired, sent))


class TestStoreShowTimeout(_SwapMixin, unittest.TestCase):

    def test_timeout_is_passed_only_when_given(self):
        seen = []

        def store(*argv, **kw):
            seen.append(kw)
            return 1, ""
        self.swap_store(store)
        ops.store_show(_RID)
        ops.store_show(_RID, timeout=1.5)
        self.assertEqual([{}, {"timeout": 1.5}], seen)


class TestContextBuildDeadline(trc.Base, _SwapMixin):
    """The REAL `prepare_context` under the engine's one budget."""

    BOUND = ops.CONTEXT_BUILD_BUDGET + 0.6

    def setUp(self):
        super().setUp()
        _consumer_root(str(self.proj))
        self.discards = unittest.mock.Mock(return_value=True)

    def _rec(self):
        built = self.record(rid=_RID, task="1705")
        return _rec(**dict(built, op_nonce=_NONCE, pane_id="%104"))

    def _timed(self, *, env=None, reread=None):
        times: dict = {}
        rec = self._rec()
        store = _RecordingStore(answers=dict(TestRestoreSurvivorGuard.STORE))

        def timed_store(*argv, timeout=20.0):
            if argv and argv[0] == "restore-begin":
                times["begin"] = time.monotonic()
            return store(*argv, timeout=timeout)
        self.swap_store(timed_store)
        tmux = self.swap_tmux(_ScriptedTmux(dict(_TMUX_OURS_AND_FIRES)))
        real_run = tmux.run

        def run(args, timeout=None):
            if args and args[0] == "if-shell" and "respawn-pane" in args[-1]:
                times["launch"] = time.monotonic()
            return real_run(args, timeout=timeout)
        tmux.run = run

        def default_reread(_id, timeout=None):
            return rec
        err = io.StringIO()
        with unittest.mock.patch.object(agent_restore, "_reread",
                                        side_effect=reread or default_reread), \
             unittest.mock.patch.object(agent_restore, "pick_launch_argv",
                                        return_value=(_PICK_CMD, "w")), \
             unittest.mock.patch.object(ops, "restore_ack_grace", return_value=0), \
             unittest.mock.patch.object(repick_context, "spawn_discard_detached",
                                        self.discards), \
             unittest.mock.patch.dict(os.environ, env or {}), \
             unittest.mock.patch("sys.stderr", err):
            result = agent_restore.restore(_RID, repick=True, with_context=True)
        branch = _dispatch_argv(tmux)[-1]
        return result, times["launch"] - times["begin"], branch, err.getvalue()

    def test_a_stalled_transcript_still_launches_with_the_capture(self):
        _, elapsed, branch, _ = self._timed(
            env={"AITASKS_REPICK_CONTEXT_BUILD_DELAY": "transcript:30"})
        self.assertIn("AITASK_RESTORE_CONTEXT=1", branch)
        self.assertLessEqual(elapsed, self.BOUND)

    def test_a_stalled_capture_launches_without_context(self):
        _, elapsed, branch, err = self._timed(
            env={"AITASKS_REPICK_CONTEXT_BUILD_DELAY": "capture:30"})
        self.assertNotIn("AITASK_RESTORE_CONTEXT", branch)
        self.assertIn("context: none", err)
        self.assertLessEqual(elapsed, self.BOUND)

    def test_stalled_build_and_publish_stay_within_the_budget(self):
        _, elapsed, _, _ = self._timed(env={
            "AITASKS_REPICK_CONTEXT_BUILD_DELAY": "transcript:30",
            "AITASKS_REPICK_CONTEXT_PUBLISH_DELAY": "before_rename:30"})
        self.assertLessEqual(elapsed, self.BOUND)

    def test_a_stalled_reread_is_bounded_and_falls_back(self):
        rec = self._rec()

        def reread(_id, timeout=None):
            if timeout is None:
                return rec
            time.sleep(min(30, timeout))
            return {}
        _, elapsed, branch, err = self._timed(reread=reread)
        self.assertNotIn("AITASK_RESTORE_CONTEXT", branch)
        self.assertIn("context: none (record_unreadable)", err)
        self.assertLessEqual(elapsed, self.BOUND)

    def test_a_slow_reread_leaves_the_build_only_the_remainder(self):
        rec = self._rec()

        def reread(_id, timeout=None):
            if timeout is not None:
                time.sleep(1.2)
            return rec
        _, elapsed, _, _ = self._timed(
            reread=reread, env={"AITASKS_REPICK_CONTEXT_BUILD_DELAY": "transcript:30"})
        self.assertLessEqual(elapsed, self.BOUND)

    def test_too_little_budget_left_never_starts_a_build(self):
        rec = self._rec()
        with unittest.mock.patch.object(ops, "CONTEXT_BUILD_BUDGET", 1.0), \
             unittest.mock.patch.object(repick_context, "prepare_context") as prep:
            _, _, branch, err = self._timed(reread=lambda _id, timeout=None: rec)
        self.assertFalse(prep.called)
        self.assertIn("context: none (budget_exhausted)", err)
        self.assertNotIn("AITASK_RESTORE_CONTEXT", branch)

    def test_leftovers_do_not_block_and_the_helper_shows_the_new_digest(self):
        rec_dir = self.store / _RID
        (rec_dir / "0ldn0nce").mkdir(parents=True)
        (rec_dir / f".staging-0ldn0nce-{'d' * 32}").mkdir()
        result, _, branch, _ = self._timed()
        self.assertIn("AITASK_RESTORE_CONTEXT=1", branch)
        self.assertTrue((rec_dir / _NONCE / "digest.md").is_file())
        env = dict(os.environ, HOME=_REAL_HOME, AITASK_RESTORE_CONTEXT="1",
                   AITASK_RESTORE_RECORD=_RID, AITASK_RESTORE_NONCE=_NONCE)
        out = subprocess.run(
            [str(REPO_ROOT / ".aitask-scripts" / "aitask_repick_context.sh"), "show", "1705"],
            cwd=str(self.proj), env=env, capture_output=True, text=True, timeout=30)
        self.assertEqual(
            (rec_dir / _NONCE / "digest.md").read_text(encoding="utf-8").strip(),
            out.stdout.strip(), out.stderr)

    def test_a_relative_store_override_is_anchored_where_it_was_published(self):
        """The build resolves a relative store against the COORDINATOR's cwd
        (with `realpath`, symlinks before `..`); the replacement starts in the
        frozen PROJECT. The pinned store must name the directory the digest
        went to — including `link/..`, which a lexical normalization would
        point somewhere else."""
        caller = self.tmp / "caller"
        caller.mkdir()
        deep = self.tmp / "elsewhere" / "deep"
        deep.mkdir(parents=True)
        (caller / "link").symlink_to(deep, target_is_directory=True)
        old_cwd = os.getcwd()
        os.chdir(caller)
        self.addCleanup(os.chdir, old_cwd)

        def show(store):
            env = dict(os.environ, HOME=_REAL_HOME, AITASK_RESTORE_CONTEXT="1",
                       AITASK_RESTORE_RECORD=_RID, AITASK_RESTORE_NONCE=_NONCE,
                       AITASKS_REPICK_CONTEXT_DIR=store)
            return subprocess.run(
                [str(REPO_ROOT / ".aitask-scripts" / "aitask_repick_context.sh"),
                 "show", "1705"], cwd=str(self.proj), env=env,
                capture_output=True, text=True, timeout=30).stdout

        for override, actual in (
                ("rel/store", caller / "rel" / "store"),
                ("link/../handoffs", self.tmp / "elsewhere" / "handoffs")):
            with self.subTest(override=override):
                with unittest.mock.patch.dict(os.environ,
                                              {"AITASKS_REPICK_CONTEXT_DIR": override}):
                    _, _, branch, err = self._timed()
                self.assertIn("AITASK_RESTORE_CONTEXT=1", branch, err)
                pinned = re.search(r"AITASKS_REPICK_CONTEXT_DIR=([^ \\\"]+)",
                                   branch).group(1)
                self.assertEqual(os.path.join(str(caller), override), pinned,
                                 "anchored to the caller, components kept")
                digest = actual / _RID / _NONCE / "digest.md"
                self.assertTrue(digest.is_file(), f"the build wrote to {actual}")
                self.assertEqual(digest.read_text(encoding="utf-8").strip(),
                                 show(pinned).strip())
                # Control: the raw relative value, read from the project, finds nothing.
                self.assertIn("NO_PRIOR_CONTEXT", show(override))

    def test_publication_failures_launch_without_context(self):
        rec_dir = self.store / _RID
        self.store.mkdir(parents=True, exist_ok=True)
        rec_dir.write_text("not a dir")
        result, _, branch, err = self._timed()
        self.assertNotIn("AITASK_RESTORE_CONTEXT", branch)
        self.assertIn("context: none", err)
        self.assertNotIn("RESTORE_FAILED", result.line)


class TestSweepIsTheLastAction(unittest.TestCase):

    def _main(self, argv, restore_result=None, results=None):
        log: list[str] = []
        ok = agent_restore.RestoreResult(_RID, True, "hook", f"RESTORED:{_RID}|hook")

        def fake_restore(*a, **k):
            log.append("restore")
            return restore_result or ok

        def fake_all(*a, **k):
            log.append("restore_all")
            return results if results is not None else [ok]
        out = io.StringIO()
        real_write = out.write
        out.write = lambda text: (log.append(f"print:{text.strip()}") if text.strip()
                                  else None, real_write(text))[1]
        with unittest.mock.patch.object(agent_restore, "restore", fake_restore), \
             unittest.mock.patch.object(agent_restore, "restore_all", fake_all), \
             unittest.mock.patch.object(agent_restore, "_spawn_sweep",
                                        lambda: log.append("sweep")), \
             unittest.mock.patch("sys.stdout", out), unittest.mock.patch("sys.stderr"):
            rc = agent_restore.main(argv)
        return rc, log

    def test_the_sweep_follows_the_final_line(self):
        for argv in (["restore", _RID], ["restore", _RID, "--repick"],
                     ["restore", _RID, "--repick", "--with-context"],
                     ["restore", "--all"]):
            with self.subTest(argv=argv):
                _, log = self._main(argv)
                self.assertEqual("sweep", log[-1])
                self.assertTrue(log[-2].startswith("print:"), log)

    def test_no_sweep_on_a_usage_error(self):
        _, log = self._main(["restore", "x", "--with-context"])
        self.assertNotIn("sweep", log)

    def test_a_real_spawn_does_not_delay_the_cli(self):
        base = trc.scratch_base()
        self.assertIsNotNone(base)
        tmp = tempfile.mkdtemp(prefix="ctx_sweep_", dir=base)
        self.addCleanup(shutil.rmtree, tmp, True)
        env = dict(os.environ, AITASKS_TEST_MODE="1",
                   AITASKS_REPICK_CONTEXT_DIR=os.path.join(tmp, "store"),
                   AITASKS_REPICK_CONTEXT_SWEEP_STARTUP_DELAY="5",
                   AITASKS_AGENT_SESSIONS_FILE=os.path.join(tmp, "sessions.json"),
                   AITASKS_FROZEN_DIR=os.path.join(tmp, "frozen"))
        start = time.monotonic()
        proc = subprocess.run(
            [sys.executable, str(REPO_ROOT / ".aitask-scripts" / "lib" / "agent_restore.py"),
             "restore", _RID], env=env, capture_output=True, text=True, timeout=30)
        self.assertLess(time.monotonic() - start, 4.5, proc.stderr)
        self.assertIn(f"RESTORE_FAILED:{_RID}|no_record", proc.stdout)



_DEATH_DRIVER = r"""
import json, os, subprocess, sys
sys.path[:0] = [sys.argv[1], os.path.join(sys.argv[1], "lib")]
import agent_frozen_ops as ops
import agent_restore
import repick_context

rec = json.loads(sys.argv[2])


class Announcing(subprocess.Popen):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        print(f"CHILD_PID:{self.pid}", flush=True)


repick_context.subprocess.Popen = Announcing
ops.store = lambda *argv, **kw: ((0, "RECORD:" + json.dumps(rec))
                                 if argv and argv[0] == "show" else (1, ""))
print("RESULT:%r" % (agent_restore._prepare_context(rec["id"], rec["op_nonce"]),),
      flush=True)
"""


class TestHandoffPrivacyAudit(trc.Base, _SwapMixin):
    """Post-phase `handoff_privacy_audit` (t2392_2): what a with-context restore
    leaves on disk, for how long, and with which permissions — against the REAL
    store, discard and sweep."""

    _rec = TestContextBuildDeadline._rec
    _timed = TestContextBuildDeadline._timed

    def setUp(self):
        super().setUp()
        _consumer_root(str(self.proj))
        self.full_discards: list[tuple] = []

        def discard(record_id, nonce, token, *, published_too=False):
            if published_too:
                self.full_discards.append((record_id, nonce, token))
            return _REAL_DISCARD(record_id, nonce, token, published_too=published_too)
        self.discards = discard

    # -- helpers -------------------------------------------------------------
    def rec_dir(self) -> Path:
        return self.store / _RID

    def staging(self) -> list[Path]:
        return sorted(self.rec_dir().glob(".staging-*")) if self.rec_dir().is_dir() else []

    def handoff(self) -> Path:
        return self.rec_dir() / _NONCE

    def mode(self, path: Path) -> int:
        return os.stat(path, follow_symlinks=False).st_mode & 0o777

    def expire(self, handoff: Path) -> None:
        meta_path = handoff / "meta.json"
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        meta["expires_at"] = "2000-01-01T00:00:00Z"
        meta_path.write_text(json.dumps(meta), encoding="utf-8")
        os.chmod(meta_path, 0o600)

    def run_with(self, fail_at=None):
        with _EnvGuard(AITASKS_RESTORE_FAIL_AT=fail_at):
            result, _, branch, _ = self._timed()
        self.assertTrue(trc.wait_for(lambda: not self.staging(), 10),
                        f"staging left behind: {self.staging()}")
        return result, branch

    # -- permissions and leftovers ---------------------------------------------
    def test_permissions_and_no_staging_after_a_real_restore(self):
        result, branch = self.run_with()
        self.assertTrue(result.ok, result.line)
        self.assertIn("AITASK_RESTORE_CONTEXT=1", branch)
        h = self.handoff()
        for d in (self.store, self.rec_dir(), h):
            self.assertEqual(0o700, self.mode(d), d)
        for f in h.iterdir():
            self.assertEqual(0o600, self.mode(f), f)

    def test_outcome_table(self):
        """Present after an uncertain replacement, absent after a definite none."""
        for fail_at, present in ((None, True), ("ack", True), ("respawn", False)):
            with self.subTest(fail_at=fail_at):
                shutil.rmtree(self.store, ignore_errors=True)
                self.full_discards.clear()
                self.run_with(fail_at)
                if present:
                    self.assertTrue(self.handoff().is_dir())
                    self.assertEqual([], self.full_discards)
                else:
                    self.assertTrue(trc.wait_for(lambda: not self.handoff().exists(), 10))
                    self.assertEqual(1, len(self.full_discards))

    def test_a_retained_handoff_is_swept_once_expired(self):
        self.run_with("ack")
        self.assertTrue(self.handoff().is_dir(), "retained after an ack failure")
        _REAL_SPAWN_SWEEP()
        time.sleep(0.5)
        self.assertTrue(self.handoff().is_dir(), "an unexpired handoff is kept")
        self.expire(self.handoff())
        _REAL_SPAWN_SWEEP()
        self.assertTrue(trc.wait_for(lambda: not self.handoff().exists(), 10),
                        "the spawned sweep removes an expired handoff")

    def test_the_helper_release_removes_the_handoff(self):
        self.run_with("ack")
        env = dict(os.environ, HOME=_REAL_HOME, AITASK_RESTORE_CONTEXT="1",
                   AITASK_RESTORE_RECORD=_RID, AITASK_RESTORE_NONCE=_NONCE)
        out = subprocess.run(
            [str(REPO_ROOT / ".aitask-scripts" / "aitask_repick_context.sh"),
             "release", "1705"], cwd=str(self.proj), env=env,
            capture_output=True, text=True, timeout=30)
        self.assertIn(f"RELEASED:{_RID}|{_NONCE}", out.stdout, out.stderr)
        self.assertFalse(self.handoff().exists())

    def test_a_build_child_that_exits_mid_stage_leaves_no_staging(self):
        with unittest.mock.patch.dict(os.environ, {
                "AITASKS_REPICK_CONTEXT_BUILD_EXIT": "capture:after_digest"}):
            _, branch = self.run_with()
        self.assertNotIn("AITASK_RESTORE_CONTEXT", branch)

    def test_nothing_is_written_under_the_project(self):
        before = subprocess.run(["git", "status", "--porcelain"], cwd=str(REPO_ROOT),
                                capture_output=True, text=True).stdout
        self.run_with()
        after = subprocess.run(["git", "status", "--porcelain"], cwd=str(REPO_ROOT),
                               capture_output=True, text=True).stdout
        self.assertEqual(before, after)

    # -- coordinator death -----------------------------------------------------
    def _driver(self):
        rec = self._rec()
        env = dict(os.environ, AITASKS_REPICK_CONTEXT_BUILD_DELAY="transcript:3")
        return subprocess.Popen(
            [sys.executable, "-I", "-c", _DEATH_DRIVER,
             str(REPO_ROOT / ".aitask-scripts"), json.dumps(rec)],
            env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)

    def _child_pid(self, proc) -> int:
        """The build child's pid, read with a bound and WITHOUT draining stderr:
        a stderr read waits for EOF, i.e. for the coordinator to finish — which
        would let it publish and schedule its cleanup before the crash."""
        import select
        ready, _, _ = select.select([proc.stdout], [], [], 10)
        self.assertTrue(ready, "the driver announced no build child within 10s")
        line = proc.stdout.readline()
        if not line.startswith("CHILD_PID:"):
            proc.kill()
            self.fail(f"unexpected driver output {line!r}: {proc.communicate()[1]}")
        return int(line.split(":", 1)[1])

    def test_a_killed_coordinator_orphans_private_staging_that_the_sweep_removes(self):
        import signal
        proc = self._driver()
        child = 0
        try:
            child = self._child_pid(proc)
            found = trc.wait_for(
                lambda: any((d / "capture" / "digest.md").is_file() for d in self.staging()),
                5)
            self.assertTrue(found, "the build never committed its capture stage")
            self.assertIsNone(proc.poll(), "the coordinator must still be running at "
                                           "the crash point, or this is no crash")
            proc.kill()
            proc.wait(10)
            self.assertEqual(-signal.SIGKILL, proc.returncode,
                             "the coordinator ended by the SIGKILL, not on its own")
            self.assertNotIn("RESULT:", proc.stdout.read(),
                             "the coordinator returned before the crash")
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(10)
            if child:
                try:
                    os.killpg(child, signal.SIGKILL)
                except ProcessLookupError:
                    pass
        self.assertTrue(trc.wait_for(lambda: not _alive(child), 5), "child still running")
        (orphan,) = self.staging()
        self.assertEqual(0o700, self.mode(orphan))
        self.assertEqual(0o700, self.mode(orphan / "capture"))
        for name in ("digest.md", "meta.json"):
            self.assertEqual(0o600, self.mode(orphan / "capture" / name))
        trc.age_tree(orphan, repick_context.STAGING_MAX_AGE + 60)
        subprocess.run([sys.executable, trc.LIB, "sweep"], env=dict(os.environ),
                       capture_output=True, timeout=30)
        self.assertFalse(orphan.exists(), "the sweep removes orphaned staging")

    def test_control_a_surviving_coordinator_leaves_no_staging(self):
        proc = self._driver()
        out, err = proc.communicate(timeout=30)
        self.assertIn("RESULT:(True", out, err)
        self.assertTrue(trc.wait_for(lambda: not self.staging(), 10))


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    try:
        with open(f"/proc/{pid}/stat", encoding="utf-8") as handle:
            return handle.read().split(")")[-1].split()[0] != "Z"
    except OSError:
        return False


import json  # noqa: E402

_REAL_DISCARD = repick_context.spawn_discard_detached

import shlex  # noqa: E402


if __name__ == "__main__":
    unittest.main(verbosity=2)
