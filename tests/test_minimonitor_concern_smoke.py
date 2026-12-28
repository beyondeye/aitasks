"""Live-tmux smoke for minimonitor's shadow concern capture path (t1187).

Every other concern test stubs ``capture_shadow_text`` and feeds the parser a
synthetic string, so the whole suite can pass while the real pipeline still
produces no auto-offer — which is exactly how the t1170 item-#2 live failure
slipped through. This module exercises the real chain end-to-end:

    real tmux pane -> aitask_shadow_capture.sh -> capture_shadow_text
        -> has_concern_block -> notify

Only the two tmux *lookups* are stubbed (which pane is the agent, which pane is
its shadow); the capture itself is the production code path.

**Not** covered here, and deliberately so — these stay live-only and are the
acceptance signal for the feature: the minimonitor ``e`` launch and its
``@aitask_shadow_target`` binding, the Codex CLI renderer's real wrapping at ~55
columns, and refresh-tick timing. The fixture pane substitutes hand-built text
for the renderer, so this proves the plumbing, not that Codex's output survives
it.

Run: bash tests/run_all_python_tests.sh
  or: python3 -m unittest tests.test_minimonitor_concern_smoke
"""
from __future__ import annotations

import asyncio
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts"))
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts" / "lib"))
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts" / "board"))
# The captured-frame fixtures live beside this file (t1518). Resolved against
# THIS directory rather than the cwd — the suite chdirs in ~39 modules.
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))

from monitor import minimonitor_app as mm  # noqa: E402
from fake_agent_binary import (  # noqa: E402
    FakeAgentBinaryUnavailable,
    fake_agent_binary,
)
import review_loop_log_isolation as _rll_isolation  # noqa: E402

# The real-path loop tests below can hold or disarm, and both record a durable
# event: the whole module writes to a private store, never the user's real
# `~/.config/aitasks/review_loop_events/` (t2001).
_MODULE_EVENTS_DIR: Path | None = None
_restore_event_store = None


def setUpModule():
    global _MODULE_EVENTS_DIR, _restore_event_store
    _MODULE_EVENTS_DIR, _restore_event_store = (
        _rll_isolation.isolate_event_store(mm.review_loop_log))


def tearDownModule():
    if _restore_event_store is not None:
        _restore_event_store()


class LoopEventStoreIsolationTests(unittest.TestCase):
    """Pins the module redirect above; no tmux needed (t2001)."""

    def test_the_module_store_is_redirected(self):
        rll = mm.review_loop_log
        self.assertIsNotNone(_MODULE_EVENTS_DIR)
        self.assertEqual(rll.session_path().parent, _MODULE_EVENTS_DIR)
        self.assertNotEqual(
            rll.log_dir(), Path(os.path.expanduser(rll.DEFAULT_LOG_DIR)))

OPEN = "===AITASK-CONCERNS==="
CLOSE = "===END-CONCERNS==="

#: The auto-offer toast, matched on its stable shape rather than a literal
#: substring — the wording now interpolates counts (t1274).
OFFER_RE = re.compile(r"Shadow raised \d+ concern", re.IGNORECASE)

# Per-PID socket AND session (t1354_3). Both used to be fixed names on the
# shared `/tmp/tmux-$UID` server, with an unconditional `kill-session` /
# `kill-server` — unsafe even against a second concurrent suite run today, and a
# hard blocker for the parallel test lane, where each xdist worker is its own
# process. The per-PID socket is the model used by
# tests/test_board_header_row_live.py:40; the private TMUX_TMPDIR set up in
# setUpClass is the one from tests/lib/tmux_isolation.sh (require_isolated_tmux)
# and tests/lib/tmux_socket_containment.py.
SOCKET = f"ait_t1187_smoke_{os.getpid()}"
SESSION = f"t1187_concern_smoke_{os.getpid()}"


def _short_tmpdir(prefix: str) -> str:
    """A private TMUX_TMPDIR short enough to hold tmux's socket path.

    Rooted at /tmp, not the default tempdir: macOS's `/var/folders/…/T/` plus
    `<prefix>XXXX/tmux-<uid>/<SOCKET>` exceeds the 104-byte unix-socket path
    limit, every `new-session` fails with `File name too long`, and each class
    turned that into a SkipTest — so on macOS this whole module reported
    `OK (skipped=3)` while running nothing (measured, t1735).
    """
    return tempfile.mkdtemp(prefix=prefix,
                            dir="/tmp" if os.path.isdir("/tmp") else None)


PANE_WIDTH = 55      # the narrow width from the failing scenario
PANE_HEIGHT = 10     # pinned so the capture-window arithmetic is deterministic

# A minimal Claude-shaped composer, for the injection smoke below (t1525).
#
# `cat` was enough while delivery was two adjacent send_keys, but the delivery
# now READS THE PANE BACK between them: it authorises the Enter only on a
# composer positively holding EXACTLY the typed text and then verifies that the
# text left the composer. Those are exactly the behaviours a `cat` pane does
# not have. This stub has them and nothing else — it is a fixture for the
# delivery protocol, not an emulation of any agent's input handling.
#
# The proof reads the composer by the MEASURED Claude grammar
# (`review_loop.composer_payload`, t2274/t2275), so the stub draws its region
# the measured way: a full-width rule row, `❯`+NBSP and the text, continuation
# rows indented two spaces and word-wrapped at width - 4, a closing rule row
# (`tests/shadow_recheck_fixtures.py`). It paints with absolute cursor
# addressing and no newline, bottom-aligned, so nothing ever scrolls into the
# history `capture-pane -S -15` reads. A submitted line is echoed above the
# composer in full, the way a real transcript shows it.
#
# ❯ = ❯, and the pad after it is NBSP (`_CLAUDE_COMPOSER_RE` keys on it).
_COMPOSER_STUB = r'''
import os, sys, tty

buf = ""
history = []


def wrap(text, width):
    rows, row = [], ""
    for word in text.split(" "):
        if row and len(row) + 1 + len(word) <= width:
            row += " " + word
            continue
        if row and len(word) > width:
            room = width - len(row) - 1
            if room > 0:
                row, word = row + " " + word[:room], word[room:]
        if row:
            rows.append(row)
        while len(word) > width:
            rows.append(word[:width])
            word = word[width:]
        row = word
    return rows + [row] if row else rows


def draw():
    cols, lines = os.get_terminal_size(sys.stdout.fileno())
    rule = "─" * cols
    rows = wrap(buf, cols - 4) or [""]
    region = ([rule, "❯ " + rows[0]] + ["  " + r for r in rows[1:]]
              + [rule, "  stub"])
    screen = history[-max(0, lines - len(region)):] + region
    screen = [""] * (lines - len(screen)) + screen
    sys.stdout.write("".join("\x1b[%d;1H\x1b[2K%s" % (i + 1, row)
                             for i, row in enumerate(screen)))
    sys.stdout.write("\x1b[%d;%dH" % (lines - len(region) + 2,
                                      3 + len(rows[0]) if len(rows) == 1 else 1))
    sys.stdout.flush()


draw()
tty.setraw(sys.stdin.fileno())
while True:
    ch = sys.stdin.read(1)
    if ch in ("\r", "\n"):
        # Submit: the line goes to the transcript, the composer clears.
        if buf:
            history.append(buf)
        buf = ""
    elif ch == "\x03":
        break
    elif ch == "\x7f":
        buf = buf[:-1]
    else:
        buf += ch
    draw()
'''

# Row budget, counted from the bottom of the pane. With PANE_HEIGHT pinned,
# `capture-pane -S -N` yields roughly the last (N + PANE_HEIGHT) rows, so:
#   TAIL rows        -> 1..5
#   closing fence    -> 6
#   item rows        -> 7..66
#   opening fence    -> 67
# A window of SHALLOW_LINES + PANE_HEIGHT = 40 therefore reaches the closing
# fence but not the opening one, and a 400-line window reaches everything. The
# ~27-row margin absorbs an extra blank row or a tmux height adjustment; the
# shallow test additionally asserts the resulting capture shape, so drift fails
# loudly instead of passing vacuously.
HEAD_FILLER = 30
ITEM_ROWS = 60
TAIL_FILLER = 5
SHALLOW_LINES = 30
DEEP_LINES = 400


def _pane_payload() -> str:
    """The fixture pane's content: a plan-review-sized concern block."""
    lines = [f"FILLER-{i:04d} shadow prose before the block" for i in range(HEAD_FILLER)]
    lines.append(OPEN)
    # A Codex-style marker whose bracket was hard-wrapped mid full-path region
    # (the t1167 shape) — proves the rejoin still works through the live path.
    lines.append("- [medium | .claude/skills/aitask-shadow/impl-review-")
    lines.append("angles.md:12] The angle list is not exhaustive.")
    for i in range(ITEM_ROWS - 2):
        lines.append(f"- [low | region{i:03d}] Concern body number {i:03d}.")
    lines.append(CLOSE)
    lines.extend(f"TAIL-{i:04d}" for i in range(TAIL_FILLER))
    return "\n".join(lines)


def _process_command(pid: int) -> str:
    """`ps`'s name for `pid`, for a leak report; "?" when it cannot be read.

    Report-only — the leak verdict is decided by `os.kill(pid, 0)`, never by
    this, so a missing or unhelpful `ps` costs a label and nothing else.
    """
    try:
        out = subprocess.run(["ps", "-ww", "-o", "command=", "-p", str(pid)],
                             capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return "?"
    return out.stdout.strip() or "?"


def _tmux(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["tmux", "-L", SOCKET, *args],
        capture_output=True, text=True, check=False,
    )


class _FakeMon:
    """Stub monitor. Has no ``get_pane_option``, so the shadow-freshness check
    returns immediately — this smoke is about the capture path only."""


def _snap(pane_id="%1"):
    return SimpleNamespace(
        pane=SimpleNamespace(pane_id=pane_id, current_command="claude",
                             session_name="s", history_size=None,
                             width=100, height=30),
        content="", awaiting_input=False, awaiting_input_kind="",
    )


@unittest.skipUnless(shutil.which("tmux"), "tmux not available")
class ConcernCaptureSmokeTests(unittest.TestCase):
    pane_id: str | None = None

    @classmethod
    def setUpClass(cls):
        # Private tmux tmpdir, set in the ENVIRONMENT (not merely passed to one
        # subprocess) because the production path under test —
        # aitask_shadow_capture.sh -> lib/tmux_exec.sh — spawns its own tmux and
        # inherits os.environ. Must be in place before the first _tmux() call.
        # Cleanups run after tearDownClass, so the server is killed first.
        tmpdir = _short_tmpdir("ait_t1187_tmux_")
        prev_tmpdir = os.environ.get("TMUX_TMPDIR")
        os.environ["TMUX_TMPDIR"] = tmpdir
        cls.addClassCleanup(shutil.rmtree, tmpdir, ignore_errors=True)
        if prev_tmpdir is None:
            cls.addClassCleanup(os.environ.pop, "TMUX_TMPDIR", None)
        else:
            cls.addClassCleanup(os.environ.__setitem__, "TMUX_TMPDIR", prev_tmpdir)

        payload = _pane_payload().replace("'", "")
        # No pre-emptive kill-session: SESSION is per-PID, so there is nothing
        # pre-existing to kill, and killing by a shared name is what made this
        # module unsafe to run alongside anything else.
        res = _tmux(
            "new-session", "-d", "-s", SESSION,
            "-x", str(PANE_WIDTH), "-y", str(PANE_HEIGHT),
            "bash", "-c", f"printf '%s\\n' '{payload}'; sleep 300",
        )
        if res.returncode != 0:
            raise unittest.SkipTest(f"could not start tmux session: {res.stderr}")
        panes = _tmux("list-panes", "-t", SESSION, "-F", "#{pane_id}")
        cls.pane_id = panes.stdout.strip().splitlines()[0] if panes.stdout.strip() else None
        if not cls.pane_id:
            raise unittest.SkipTest("could not resolve the fixture pane id")
        # Wait for the pane to finish rendering (the tail is printed last).
        for _ in range(50):
            out = _tmux("capture-pane", "-p", "-t", cls.pane_id)
            if f"TAIL-{TAIL_FILLER - 1:04d}" in out.stdout:
                break
            time.sleep(0.1)
        else:
            raise unittest.SkipTest("fixture pane never finished rendering")

    @classmethod
    def tearDownClass(cls):
        _tmux("kill-server")

    def setUp(self):
        # Route the production capture helper at our disposable socket.
        self._prev_socket = os.environ.get("AITASKS_TMUX_SOCKET")
        os.environ["AITASKS_TMUX_SOCKET"] = SOCKET

    def tearDown(self):
        if self._prev_socket is None:
            os.environ.pop("AITASKS_TMUX_SOCKET", None)
        else:
            os.environ["AITASKS_TMUX_SOCKET"] = self._prev_socket

    def _patch(self, obj, name, value):
        """Rebind a module attribute for one test, restoring it at teardown."""
        self.addCleanup(setattr, obj, name, getattr(obj, name))
        setattr(obj, name, value)

    def _app(self, lines: int):
        """A minimonitor whose capture is REAL, at a pinned scrollback depth."""
        app = mm.MiniMonitorApp.__new__(mm.MiniMonitorApp)
        app._monitor = _FakeMon()
        app._last_concern_block_payload = {}
        app._truncation_warned = set()
        app._unparsed_warned = set()
        # Review-loop state normally set by __init__ (t1159_2): the loop
        # service runs on every _maybe_offer_concerns tick (disarmed here).
        app._review_loop = mm.review_loop.ReviewLoopController()
        app._loop_banner_text = ""
        app._loop_baseline = None
        app._loop_shadow_hash = None
        app._loop_shadow_hash_streak = 0
        # Post-interaction settle latch + injectable clock (t1509).
        app._loop_shadow_settle_until = None
        app._loop_now = lambda: 1000.0
        app._loop_stale_false_pending = False
        # Visible-hold + durable-event state (t1606).
        app._loop_hold_reason = None
        app._loop_identity = {}
        app._session = "s"
        app._own_window_name = "agent-x"
        app.spy_notify: list = []
        app.notify = lambda msg, **kw: app.spy_notify.append(
            (msg, kw.get("severity", "information"))
        )
        app._find_own_agent_snapshot = lambda: _snap("%99")
        # The delegating seams are gone (t1289): `_maybe_offer_concerns` resolves
        # both helpers from `minimonitor_app`'s globals, so the stubs are module
        # attributes now. The capture wrapper still calls the REAL helper — only
        # the scrollback depth is pinned, which is the whole point of this smoke.
        # The lookup seam is the info form since t1159_2.
        self._patch(mm, "find_shadow_pane_info_async",
                    _async_pane_info(self.pane_id))
        real_capture = mm.capture_shadow_text
        self._patch(
            mm, "capture_shadow_text",
            lambda pane, *, _r=real_capture: _r(pane, lines=lines),
        )
        return app

    def test_deep_window_reaches_the_block_and_notifies(self):
        app = self._app(DEEP_LINES)
        text = asyncio.run(mm.capture_shadow_text(self.pane_id))
        self.assertIn(OPEN, text)
        self.assertIn(CLOSE, text)

        asyncio.run(app._maybe_offer_concerns())
        self.assertTrue(
            any(OFFER_RE.search(m) for m, _ in app.spy_notify),
            f"auto-offer did not fire; notifies={app.spy_notify}",
        )
        self.assertEqual(app._truncation_warned, set())

    def test_shallow_window_reports_truncation_not_silence(self):
        app = self._app(SHALLOW_LINES)
        # Assert the INTERMEDIATE shape first: if the row arithmetic ever drifts
        # this fails loudly here instead of the test passing for a wrong reason.
        text = asyncio.run(mm.capture_shadow_text(self.pane_id))
        self.assertIn(CLOSE, text, "shallow window did not reach the closing fence")
        self.assertNotIn(OPEN, text, "shallow window was not shallow enough")

        asyncio.run(app._maybe_offer_concerns())
        self.assertEqual(app.spy_notify, [(mm._SHADOW_TRUNCATED_MSG, "warning")])
        self.assertFalse(any(OFFER_RE.search(m) for m, _ in app.spy_notify))


def _async_pane(pane_id):
    async def _coro(*args, **kwargs):
        return pane_id
    return _coro


def _async_pane_info(pane_id):
    async def _coro(*args, **kwargs):
        # (ok, pane, command, pid): a verified claude shadow, but the loop
        # stays disarmed in these tests so only the pane id is consumed. The
        # pid field arrived with t1509 (Codex reports `node`, so the agent key
        # needs the pid-driven second rung).
        return (True, pane_id, "claude", 4242)
    return _coro


@unittest.skipUnless(shutil.which("tmux"), "tmux not available")
class RecheckInjectionSmokeTests(unittest.TestCase):
    """Live injection smoke (t1159_2): `_fire_shadow_recheck` against a REAL
    tmux pane, through the real TmuxMonitor.send_keys gateway — the recheck
    line must arrive in the pane verbatim.

    The pane renders a Claude-shaped empty composer line (`❯` + NBSP) and then
    runs `cat`, so the pre-send readiness revalidation genuinely passes and
    the terminal echo makes the delivered line capturable.

    **This smoke does NOT cover the t1525 submit verifier, and must not be
    stretched to try.** The pane prints `❯`+NBSP followed by a newline, so the
    tty echo of the typed line lands *below* the composer; `_composer_state`
    scans bottom-up for `^❯(\\u00a0.*)?$`, never matches the echoed line, and
    reads the still-empty `❯` line — so `_claude_state` returned
    `SHADOW_READY` at every point in the delivery, and the entire
    verify-and-retry block could have been deleted with the test still green.
    Dropping the `\\n` does not fix it either: the echo would then land on the
    composer line, but `cat` never clears it, so the post-Enter capture would
    read `SHADOW_BUSY` forever and the retry budget would exhaust. **A `cat`
    pane cannot emulate a composer, so the pane is a ~20-line stub TUI
    instead** (`_COMPOSER_STUB`): it holds typed bytes on the `❯` line and, on
    `\\r`, echoes the submitted line into the scrollback and clears the
    composer — the two behaviours the delivery reads back. That makes this the
    one test covering the drain, the `SHADOW_BUSY` pre-Enter gate and the
    post-Enter verification against a REAL pane through the REAL
    `TmuxMonitor.send_keys` gateway. It is still not an agent: per-CLI input
    coalescing (the actual t1525 bug) is measured live in the task's pre-phase
    sweep, not here.
    """

    @classmethod
    def setUpClass(cls):
        tmpdir = _short_tmpdir("ait_t1159_inject_")
        prev_tmpdir = os.environ.get("TMUX_TMPDIR")
        os.environ["TMUX_TMPDIR"] = tmpdir
        cls.addClassCleanup(shutil.rmtree, tmpdir, ignore_errors=True)
        if prev_tmpdir is None:
            cls.addClassCleanup(os.environ.pop, "TMUX_TMPDIR", None)
        else:
            cls.addClassCleanup(os.environ.__setitem__, "TMUX_TMPDIR", prev_tmpdir)
        stub = os.path.join(tmpdir, "composer_stub.py")
        with open(stub, "w") as fh:
            fh.write(_COMPOSER_STUB)
        # 120 columns so the ~92-char recheck line never soft-wraps: a wrapped
        # composer would still classify BUSY, but the `-J` verbatim assertion
        # below is clearer without reflow in play.
        res = _tmux(
            "new-session", "-d", "-s", f"{SESSION}_inject",
            "-x", "120", "-y", "10", sys.executable, stub,
        )
        if res.returncode != 0:
            raise unittest.SkipTest(f"could not start tmux session: {res.stderr}")
        panes = _tmux("list-panes", "-t", f"{SESSION}_inject",
                      "-F", "#{pane_id}")
        cls.pane_id = (panes.stdout.strip().splitlines()[0]
                       if panes.stdout.strip() else None)
        if not cls.pane_id:
            raise unittest.SkipTest("could not resolve the composer pane id")
        # Wait for the composer line to render — capturing before it exists
        # makes the tick baseline differ from the fire-time fresh capture,
        # which the revalidation rightly refuses.
        for _ in range(50):
            out = _tmux("capture-pane", "-p", "-t", cls.pane_id)
            if "❯" in out.stdout:
                break
            time.sleep(0.1)
        else:
            raise unittest.SkipTest("composer pane never finished rendering")

    @classmethod
    def tearDownClass(cls):
        _tmux("kill-server")

    def setUp(self):
        self._prev_socket = os.environ.get("AITASKS_TMUX_SOCKET")
        os.environ["AITASKS_TMUX_SOCKET"] = SOCKET

    def tearDown(self):
        if self._prev_socket is None:
            os.environ.pop("AITASKS_TMUX_SOCKET", None)
        else:
            os.environ["AITASKS_TMUX_SOCKET"] = self._prev_socket

    def _delivery_app(self):
        """A hand-assembled app wired to the REAL gateway on the private socket."""
        from monitor.monitor_core import TmuxMonitor
        from monitor import review_loop as rl

        app = mm.MiniMonitorApp.__new__(mm.MiniMonitorApp)
        monitor = TmuxMonitor(session=f"{SESSION}_inject")
        app._monitor = monitor
        app._review_loop = rl.ReviewLoopController()
        app._task_cache = SimpleNamespace(
            get_task_id_for_pane=lambda pane: None)
        # Post-interaction settle latch state, normally set by __init__ (t1509).
        # The delivery-time revalidation consults it, so this live-tmux smoke
        # needs it too. Clock frozen: this test drives one clean delivery, and
        # the latch starts clear, so no deadline is ever consulted.
        app._loop_shadow_settle_until = None
        app._loop_now = lambda: 1000.0
        # The delivery can emit a "could not be verified" warning (t1525), and
        # this app is hand-assembled via __new__ with no running Textual app
        # behind it — without a notify spy that branch would raise inside a
        # real-tmux run rather than surfacing the warning.
        app.spy_notify: list = []
        app.notify = lambda msg, **kw: app.spy_notify.append(
            (msg, kw.get("severity", "information")))
        app._review_loop.arm(pending_work=True)
        return app, monitor

    def _reserve(self, ctrl):
        """Drive the controller to a FIRE reservation; return its token."""
        from monitor import review_loop as rl

        for i in range(rl.DEBOUNCE_TICKS):
            action = ctrl.tick(
                agent_present=True, shadow_present=True, awaiting_input=True,
                stale=True, work_signal=rl.NO_CHANGE, shadow_ready=True,
                modal_open=False, now=float(i))
            if action == rl.ACTION_FIRE:
                break
        self.assertEqual(action, rl.ACTION_FIRE)
        return ctrl.delivery_token

    def _fire(self, app, monitor, token):
        from monitor.monitor_core import capture_raw_tail

        tick_raw = asyncio.run(capture_raw_tail(monitor, self.pane_id))
        self.assertIsNotNone(tick_raw, "raw tail capture failed")
        tick_text = (
            f"{OPEN}\nRound: 1 @ 2026-08-12T10:00:00Z\n"
            f"- [low | smoke] x.\n{CLOSE}\n")
        return asyncio.run(app._fire_shadow_recheck(
            self.pane_id, _snap(self.pane_id), "claude", tick_raw,
            tick_text, token))

    def _mode_and_selection(self):
        return _tmux("display-message", "-p", "-t", self.pane_id,
                     "#{pane_in_mode} #{selection_present}").stdout.strip()

    def test_a_pane_in_copy_mode_receives_nothing_and_stays_in_mode(self):
        """t2001 on a REAL pane: the reported failure, end to end.

        vi `mode-keys`, as in the user's setup: there `space` is
        begin-selection, so a recheck prompt written into copy-mode starts a
        selection — the pre-fix behaviour this test turns red on. The guard
        must send nothing at all, leave the user's mode alone (no cancel),
        and deliver normally once the pane is out of the mode.
        """
        from monitor import review_loop as rl

        _tmux("set-option", "-wg", "mode-keys", "vi")
        self.assertEqual(_tmux("copy-mode", "-t", self.pane_id).returncode, 0)
        self.addCleanup(_tmux, "send-keys", "-t", self.pane_id, "-X", "cancel")
        self.assertEqual(self._mode_and_selection(), "1 0")
        screen = _tmux("capture-pane", "-p", "-t", self.pane_id).stdout

        app, monitor = self._delivery_app()
        ctrl = app._review_loop
        token = self._reserve(ctrl)
        outcome, reason = self._fire(app, monitor, token)
        # The substantive claims first, so a red names what reached the pane.
        self.assertEqual(self._mode_and_selection(), "1 0",
                         "keys reached the mode, or the mode was cancelled")
        self.assertEqual(
            _tmux("capture-pane", "-p", "-t", self.pane_id).stdout, screen)
        self.assertEqual((outcome, reason),
                         ("not_ready", rl.HOLD_SHADOW_IN_MODE))

        # The USER leaves the mode (production never cancels it), and the
        # very next reservation delivers.
        _tmux("send-keys", "-t", self.pane_id, "-X", "cancel")
        # Outside a mode `#{selection_present}` expands to nothing.
        self.assertEqual(self._mode_and_selection(), "0")
        self.assertTrue(ctrl.abort_fire(token))
        outcome, prompt = self._fire(app, monitor, self._reserve(ctrl))
        self.assertEqual(outcome, "sent", prompt)

    def test_fire_delivers_the_recheck_line_verbatim(self):
        app, monitor = self._delivery_app()
        token = self._reserve(app._review_loop)
        outcome, prompt = self._fire(app, monitor, token)
        self.assertEqual(outcome, "sent", prompt)
        self.assertTrue(prompt.startswith("refetch and recheck round 2"))

        # The typed line reaches the pane verbatim (terminal echo of `cat`'s
        # stdin; -J joins the soft-wrapped line at the 80-column width).
        for _ in range(30):
            cap = _tmux("capture-pane", "-p", "-J", "-t", self.pane_id)
            if prompt in cap.stdout:
                break
            time.sleep(0.1)
        self.assertIn(prompt, cap.stdout, cap.stdout)

    def test_a_triage_request_is_delivered_only_while_the_review_is_current(self):
        """``>ct`` through the same real delivery, with the one reading that is
        its own: the shadow's read stamp, a real option on the real pane."""
        from monitor import review_loop as rl
        from monitor.monitor_core import (
            SHADOW_ANALYZED_AT_OPTION, capture_raw_tail, parse_reviewed_at_epoch)

        at = "2026-08-12T10:00:00Z"
        reviewed = parse_reviewed_at_epoch(at)
        text = (f"{OPEN}\nRound: 1 @ {at}\n- [high | smoke] x.\n{CLOSE}\n")
        app, monitor = self._delivery_app()
        ctrl = app._review_loop
        self.addCleanup(_tmux, "set-option", "-p", "-u", "-t", self.pane_id,
                        SHADOW_ANALYZED_AT_OPTION)
        _tmux("set-option", "-p", "-t", self.pane_id,
              SHADOW_ANALYZED_AT_OPTION, str(reviewed))

        def submitted():
            """The stub echoes each submitted line into its scrollback."""
            out = _tmux("capture-pane", "-p", "-S", "-", "-t", self.pane_id).stdout
            return sum(1 for row in out.splitlines()
                       if rl.TRIAGE_PROMPT in row and not row.startswith("❯"))

        def deliver(last_change):
            monitor.get_last_change_wall = lambda _pane: last_change
            action = ctrl.tick(
                agent_present=True, shadow_present=True, awaiting_input=False,
                stale=False, work_signal=rl.NO_CHANGE, shadow_ready=True,
                modal_open=False, now=0.0, triage_round=(1, at))
            self.assertEqual(action, rl.ACTION_TRIAGE)
            raw = asyncio.run(capture_raw_tail(monitor, self.pane_id))
            return asyncio.run(app._fire_shadow_recheck(
                self.pane_id, _snap(self.pane_id), "claude", raw, text,
                ctrl.delivery_token, triage_round=ctrl.reserved_triage_round))

        before = submitted()
        self.assertEqual(deliver(reviewed + 600),
                         ("not_ready", rl.HOLD_TRIAGE_NOT_CURRENT))
        self.assertEqual(submitted(), before)
        self.assertTrue(ctrl.abort_fire(ctrl.delivery_token))

        self.assertEqual(deliver(reviewed - 600), ("sent", rl.TRIAGE_PROMPT))
        for _ in range(30):
            if submitted() == before + 1:
                break
            time.sleep(0.1)
        self.assertEqual(submitted(), before + 1)


# A pane that repaints whatever a file contains. Enough to put a REAL captured
# agent frame on a REAL pane, which is all the followed-pane path reads.
# Tall enough to hold the largest captured fixture (113 rows) in its VISIBLE
# area. That is the whole trick: if a frame does not fit, the overflow goes to
# tmux history, and history persists across paints — `clear-history` does not
# help because the rows still on screen get scrolled into the freshly-emptied
# history by the next `\x1b[2J` (measured: a 61-row frame came back as 90, and
# respawning the pane made it 189). With the frame bottom-aligned inside a pane
# that fits it, nothing ever scrolls and each capture is exactly one frame.
FRAME_PANE_H = 130
FRAME_PANE_W = 120

_FRAME_STUB = r'''
import os, sys, time
path = sys.argv[1]
last = None
while True:
    # Keyed on MTIME, not on content: the same frame is painted more than once
    # across the class, and a content-keyed stub would skip the redraw.
    try:
        cur = os.stat(path).st_mtime_ns
    except OSError:
        cur = None
    if cur is not None and cur != last:
        try:
            rows = open(path, "r", encoding="utf-8").read().split("\n")
        except OSError:
            rows = []
        # Overwrite IN PLACE — absolute cursor addressing, erase-to-EOL, and NO
        # newlines anywhere. `\x1b[2J` and a trailing newline both SCROLL, and
        # tmux pushes scrolled rows into history, so either one makes every
        # repaint append ~a pane-height of history that `capture-pane -S -200`
        # then returns (measured: 130-row frames coming back as 329 rows).
        out = []
        for i, row in enumerate(rows[:int(sys.argv[2])]):
            out.append("\x1b[" + str(i + 1) + ";1H\x1b[2K" + row)
        sys.stdout.write("".join(out))
        sys.stdout.flush()
        last = cur
    time.sleep(0.1)
'''

# A Codex-shaped SHADOW composer (t1797). Repaints a captured codex-cli frame
# (mtime-keyed like _FRAME_STUB, so a test can swap frames under it) AND echoes
# typed input into that frame's composer row. Both are needed: the delivery
# protocol reads the pane back, pressing Enter only on a composer that holds the
# typed text (SHADOW_BUSY) and then verifying the text left it -- a repaint-only
# pane can never pass that. Each submitted line is appended to a log file, which
# is how the test counts deliveries (the frame itself is restored on submit).
_CODEX_COMPOSER_STUB = r'''
import os, re, select, sys, tty

frame_path, height, log_path = sys.argv[1], int(sys.argv[2]), sys.argv[3]
CSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
buf, last, rows = "", None, []


def draw():
    vis = rows[-height:]
    comp = max((i for i, r in enumerate(vis) if CSI.sub("", r).startswith("›")),
               default=None)
    top = max(0, height - len(vis))
    out = []
    for i, row in enumerate(vis):
        if i == comp and buf:
            row = "\x1b[1m›\x1b[0m " + buf
        out.append("\x1b[" + str(top + i + 1) + ";1H\x1b[2K" + row)
    sys.stdout.write("".join(out))
    sys.stdout.flush()


fd = sys.stdin.fileno()
tty.setraw(fd)
while True:
    try:
        cur = os.stat(frame_path).st_mtime_ns
    except OSError:
        cur = None
    if cur is not None and cur != last:
        try:
            rows = open(frame_path, "r", encoding="utf-8").read().rstrip("\n").split("\n")
        except OSError:
            rows = []
        last = cur
        draw()
    if not select.select([fd], [], [], 0.1)[0]:
        continue
    ch = os.read(fd, 1).decode("utf-8", "replace")
    if ch in ("\r", "\n"):
        if buf:
            with open(log_path, "a", encoding="utf-8") as fh:
                fh.write(buf + "\n")
        buf = ""
    elif ch == "\x03":
        break
    elif ch == "\x7f":
        buf = buf[:-1]
    else:
        buf += ch
    draw()
'''

# Runs a Python stub in a pane whose `pane_current_command` really is an agent
# name (t1735). tmux names a pane after its foreground process-group leader —
# the pane's own pid — by the file that process executed. So the pane pid execs
# an agent-named binary from `fake_agent_binary` and the stub runs as its forked
# child, sharing the pty and the foreground group (the composer stubs' raw-mode
# stdin reads keep working).
#
# What this replaces: a `shutil.copy2(sys.executable, "<dir>/codex")` pane. On
# macOS a copied Homebrew interpreter re-execs its framework app bundle, so the
# pane reads `codex` for well under a second and `Python` from then on (measured)
# — every `_paint` below waited out its deadline on `command='Python'`. A symlink
# or `exec -a` rename does not help either; see `tests/lib/fake_agent_binary.py`.
#
# Measured before adoption: the name holds, typed keys reach a composer stub, and
# `kill-server` ends both the sleeper and the stub — including `_FRAME_STUB`,
# which never reads stdin and so depends on SIGHUP alone. tearDownClass keeps
# that last property checked.
#
# `argv[1]` is a pid file: the launcher writes both pids into it before exec'ing,
# so tearDownClass knows exactly which processes to outlive it and needs no
# process search (and so no optional binary) to find them.
_AGENT_LAUNCHER = r'''
import os, sys
pidfile, agent, stub = sys.argv[1], sys.argv[2], sys.argv[3:]
child = os.fork()
if child == 0:
    os.execv(sys.executable, [sys.executable, *stub])
with open(pidfile, "w") as fh:
    fh.write("%d\n%d\n" % (os.getpid(), child))
os.execv(agent, [agent, "100000"])
'''


@unittest.skipUnless(shutil.which("tmux"), "tmux not available")
class FollowedPaneClassificationSmokeTests(unittest.TestCase):
    """Live wiring for the t1518 native-dialog boundaries.

    `test_review_loop.py` feeds captured frames straight into
    `classify_followed_change`, which is correct but cannot fail if the
    followed-pane path never reaches it with the right arguments — the agent
    key comes from `agent_keys.agent_key_from_pane` and the kind from
    `classify_content`'s scoped matching, and either can be wrong while every
    unit test stays green (the same gap t1467 built `test_prompt_scoping_live`
    for).

    So this drives REAL tmux panes whose `pane_current_command` really is
    `codex` / `opencode` / `claude`, paints the REAL captured dialog frames into
    them, and classifies through `TmuxMonitor.capture_pane` — the production
    capture. The name is real because the pane pid is an agent-named binary
    (`_AGENT_LAUNCHER`); `test_pane_commands_are_the_agent_names` guards that.
    The painting is a repaint stub rather than the CLI itself: the boundary
    geometry was measured against the real CLIs in the task's pre-phase (the
    frames here ARE those captures), and what is unproven without a live pane
    is the wiring, not the geometry.

    Skip vs fail: `SkipTest` is for environment unavailability only. Once the
    panes exist, a wrong kind or verdict is the regression this exists to
    catch and fails.
    """

    tmpdir: str = ""
    panes: dict = {}

    @classmethod
    def setUpClass(cls):
        import review_loop_fixtures as rlfx
        cls.rlfx = rlfx
        cls.tmpdir = _short_tmpdir("ait_t1518_follow_")
        cls.addClassCleanup(shutil.rmtree, cls.tmpdir, ignore_errors=True)
        prev_tmpdir = os.environ.get("TMUX_TMPDIR")
        os.environ["TMUX_TMPDIR"] = cls.tmpdir
        if prev_tmpdir is None:
            cls.addClassCleanup(os.environ.pop, "TMUX_TMPDIR", None)
        else:
            cls.addClassCleanup(os.environ.__setitem__, "TMUX_TMPDIR",
                                prev_tmpdir)

        stub = os.path.join(cls.tmpdir, "frame_stub.py")
        with open(stub, "w") as fh:
            fh.write(_FRAME_STUB)

        cls.panes = {}
        cls.frame_files = {}
        cls.pane_argv = {}
        cls.shadows = {}
        # `pane_current_command` must really be the agent name — rung 1 of
        # `agent_key_from_pane` reads it, and a `Python` pane resolves to "".
        # Every binary is built once, before any pane execs one, so no pane can
        # be running a file that is still being copied. Not being able to
        # build one is environment unavailability, so it skips.
        try:
            cls.agent_bins = {agent: fake_agent_binary(cls.tmpdir, agent)
                              for agent in ("codex", "opencode", "claude")}
        except FakeAgentBinaryUnavailable as exc:
            raise unittest.SkipTest(str(exc))
        launcher = os.path.join(cls.tmpdir, "agent_launcher.py")
        with open(launcher, "w") as fh:
            fh.write(_AGENT_LAUNCHER)

        cls.pidfiles = []

        def as_agent(agent, *stub_argv):
            pidfile = os.path.join(cls.tmpdir,
                                   f"pids_{len(cls.pidfiles)}_{agent}")
            cls.pidfiles.append(pidfile)
            return (sys.executable, launcher, pidfile,
                    cls.agent_bins[agent], *stub_argv)

        composer_stub = os.path.join(cls.tmpdir, "composer_stub.py")
        with open(composer_stub, "w") as fh:
            fh.write(_COMPOSER_STUB)
        # `claude` joins the set in t1540, once its tool-permission dialog got a
        # measured boundary. Its followed pane runs the same `claude` binary as
        # every shadow, which is harmless: the two panes are bound by
        # `@aitask_shadow_target`, not by argv.
        for agent in ("codex", "opencode", "claude"):
            frame = os.path.join(cls.tmpdir, f"{agent}.frame")
            with open(frame, "w", encoding="utf-8") as fh:
                fh.write("")
            cls.frame_files[agent] = frame
            session = f"{SESSION}_follow_{agent}"
            # Window name carries the `agent-` prefix: PaneCategory.AGENT comes
            # from it, and prompt matching runs only for AGENT panes.
            pane_argv = as_agent(agent, stub, frame, str(FRAME_PANE_H))
            res = _tmux("new-session", "-d", "-s", session,
                        "-n", f"agent-{agent}",
                        "-x", str(FRAME_PANE_W), "-y", str(FRAME_PANE_H),
                        *pane_argv)
            if res.returncode != 0:
                raise unittest.SkipTest(
                    f"could not start {agent} pane: {res.stderr}")
            panes = _tmux("list-panes", "-t", session, "-F", "#{pane_id}")
            pane_id = (panes.stdout.strip().splitlines()[0]
                       if panes.stdout.strip() else None)
            if not pane_id:
                raise unittest.SkipTest(f"could not resolve {agent} pane id")
            cls.panes[agent] = (session, pane_id)
            # The argv of the pane that IS running, pid file included — a
            # second as_agent() call would allocate a pid file no process ever
            # writes.
            cls.pane_argv[agent] = pane_argv

            # A REAL shadow pane beside it, bound the way spawn_shadow binds
            # one. Runs the Claude-shaped composer stub in a pane whose command
            # is `claude`, so the app's own shadow lookup + agent resolution +
            # readiness detection all run for real, and an injected recheck is
            # readable back out of the pane.
            # Its OWN WINDOW, not a split: splitting the followed pane halves
            # its height, and these fixtures are bottom-aligned inside a pane
            # tall enough to hold them (a 130-row frame came back as 65). The
            # shadow lookup is server-wide (`list-panes -a`), so a separate
            # window is found just the same.
            shadow_res = _tmux(
                "new-window", "-d", "-t", session,
                "-n", f"agent-shadow-{agent}", "-P", "-F",
                "#{pane_id}", *as_agent("claude", composer_stub))
            shadow_id = shadow_res.stdout.strip()
            if not shadow_id:
                raise unittest.SkipTest(
                    f"could not create {agent} shadow pane: "
                    f"{shadow_res.stderr}")
            _tmux("set-option", "-p", "-t", shadow_id,
                  "@aitask_shadow_target", pane_id)
            cls.shadows[agent] = shadow_id

        # t1797: a dedicated session whose SHADOW is Codex-named and runs the
        # echoing Codex composer stub over a captured 0.154.0 frame. Its own
        # session, so the codex subtests above keep resolving the Claude-stub
        # shadow (the shadow lookup is server-wide and would otherwise see two
        # shadows bound to one followed pane).
        key = "codex_shadow"
        codex_stub = os.path.join(cls.tmpdir, "codex_composer_stub.py")
        with open(codex_stub, "w") as fh:
            fh.write(_CODEX_COMPOSER_STUB)
        frame = os.path.join(cls.tmpdir, f"{key}.frame")
        with open(frame, "w", encoding="utf-8") as fh:
            fh.write("")
        cls.frame_files[key] = frame
        cls.codex_shadow_frame = os.path.join(cls.tmpdir, f"{key}_composer.frame")
        cls.codex_shadow_log = os.path.join(cls.tmpdir, f"{key}_submits.log")
        with open(cls.codex_shadow_frame, "w", encoding="utf-8") as fh:
            fh.write(rlfx.CODEX_0160_ANIM_AT_REST_RAW)
        session = f"{SESSION}_follow_{key}"
        res = _tmux("new-session", "-d", "-s", session, "-n", "agent-codex",
                    "-x", str(FRAME_PANE_W), "-y", str(FRAME_PANE_H),
                    *as_agent("codex", stub, frame, str(FRAME_PANE_H)))
        if res.returncode != 0:
            raise unittest.SkipTest(f"could not start {key} pane: {res.stderr}")
        panes = _tmux("list-panes", "-t", session, "-F", "#{pane_id}")
        pane_id = (panes.stdout.strip().splitlines()[0]
                   if panes.stdout.strip() else None)
        if not pane_id:
            raise unittest.SkipTest(f"could not resolve {key} pane id")
        cls.panes[key] = (session, pane_id)
        shadow_res = _tmux(
            "new-window", "-d", "-t", session, "-n", "agent-shadow-codex",
            "-P", "-F", "#{pane_id}",
            *as_agent("codex", codex_stub, cls.codex_shadow_frame,
                      str(FRAME_PANE_H), cls.codex_shadow_log))
        shadow_id = shadow_res.stdout.strip()
        if not shadow_id:
            raise unittest.SkipTest(
                f"could not create {key} shadow pane: {shadow_res.stderr}")
        _tmux("set-option", "-p", "-t", shadow_id,
              "@aitask_shadow_target", pane_id)
        cls.shadows[key] = shadow_id

    @classmethod
    def tearDownClass(cls):
        _tmux("kill-server")
        cls._assert_no_fixture_process_survives()

    @classmethod
    def _assert_no_fixture_process_survives(cls):
        """Every agent binary and stub must end with the server.

        Each pane is two processes (`_AGENT_LAUNCHER`), and the repaint stub
        never reads stdin, so it dies only if SIGHUP reaches it. A survivor
        would keep repainting into files and burning CPU across runs while the
        module still reported OK — so a leak is killed, then reported.

        The pids come from the launcher's own pid files, not from a process
        search: `pgrep` is an optional binary, and skipping the check where it
        is absent would leave exactly the environments that leak unguarded.
        `os.kill(pid, 0)` is in the standard library and works everywhere this
        module runs.
        """
        pids = []
        for pidfile in getattr(cls, "pidfiles", []):
            try:
                with open(pidfile) as fh:
                    pids.extend(int(line) for line in fh.read().split())
            except (OSError, ValueError):
                # The pane never got as far as writing its pids. It has no
                # processes to leak that this class could name.
                continue

        def state(pid):
            """`gone` | `ours` | `unverified` — a pid alone is not an identity.

            A fixture process can exit while a later one keeps the wait going,
            and the kernel can hand its pid to an unrelated process in the
            meantime. Signalling on the number alone would then SIGKILL a
            stranger, so the command must still name this class's tmpdir before
            anything is sent. When `ps` cannot answer, the pid is reported but
            never signalled.
            """
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                return "gone", ""
            except PermissionError:
                pass            # exists, owned elsewhere
            command = _process_command(pid)
            if command == "?":
                return "unverified", command
            if cls.tmpdir in command:
                return "ours", command
            return "gone", command      # pid reused by something unrelated

        survivors = {}
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            survivors = {pid: st for pid in pids
                         for st in [state(pid)] if st[0] != "gone"}
            if not survivors:
                return
            time.sleep(0.1)
        if not survivors:
            return
        # Describe every survivor BEFORE killing any of them: killing a pane's
        # agent binary makes tmux tear the pane down, so its stub child is gone
        # by the time the loop reaches it and would be reported as "?".
        described = [
            f"{pid} [{st}] {command}" for pid, (st, command) in survivors.items()
        ]
        for pid, (st, _command) in survivors.items():
            if st != "ours":
                continue        # identity unproven — report it, never signal it
            try:
                os.kill(pid, 9)
            except (ProcessLookupError, PermissionError):
                pass
        raise AssertionError(
            "fixture processes outlived kill-server ([ours] SIGKILLed, "
            "[unverified] left alone):\n" + "\n".join(described))

    def test_pane_commands_are_the_agent_names(self):
        """Guards the fixture: every assertion in this class rests on it.

        Checked twice, a second apart, because the defect this replaced was a
        name that is right for the first instant only — a copied interpreter
        reads `codex` until it re-execs as `Python`.
        """
        # `codex_shadow` is a codex followed pane with a codex shadow; every
        # other shadow runs as `claude`.
        want = {}
        for key, (_, pane) in self.panes.items():
            want[pane] = "codex" if key == "codex_shadow" else key
        for key, pane in self.shadows.items():
            want[pane] = "codex" if key == "codex_shadow" else "claude"

        def commands():
            out = _tmux("list-panes", "-a", "-F",
                        "#{pane_id}\t#{pane_current_command}").stdout
            return {pane: cmd for pane, _, cmd in
                    (line.partition("\t") for line in out.splitlines())
                    if pane in want}

        deadline = time.time() + 30
        seen = commands()
        while seen != want and time.time() < deadline:
            time.sleep(0.15)
            seen = commands()
        self.assertEqual(seen, want, "panes never settled to the agent names")
        time.sleep(1.0)
        self.assertEqual(commands(), want,
                         "a pane lost its agent name after settling")

    def setUp(self):
        self._prev_socket = os.environ.get("AITASKS_TMUX_SOCKET")
        os.environ["AITASKS_TMUX_SOCKET"] = SOCKET

    def tearDown(self):
        if self._prev_socket is None:
            os.environ.pop("AITASKS_TMUX_SOCKET", None)
        else:
            os.environ["AITASKS_TMUX_SOCKET"] = self._prev_socket

    def _pane_info(self, agent: str, key: str | None = None):
        """Live pane metadata, built the way `test_prompt_scoping_live` does.

        Deliberately NOT `TmuxMonitor.discover_panes()`: the monitor defaults
        to multi-session mode, whose discovery keeps only *aitasks-like*
        sessions (a pane whose cwd walks up to `aitasks/metadata/
        project_config.yaml`), so a synthetic fixture session is invisible to
        it and discovery returns []. The pane facts here are still entirely
        real — they come from `list-panes` on the live server.
        """
        from monitor.monitor_core import PaneCategory, TmuxPaneInfo

        session, pane_id = self.panes[key or agent]
        out = _tmux("list-panes", "-t", session, "-F",
                    "#{pane_id}\t#{pane_current_command}\t#{pane_pid}")
        for line in out.stdout.splitlines():
            parts = line.split("\t")
            if len(parts) == 3 and parts[0] == pane_id:
                return TmuxPaneInfo(
                    window_index="0", window_name=f"agent-{agent}",
                    pane_index="0", pane_id=pane_id, pane_pid=int(parts[2]),
                    current_command=parts[1],
                    width=FRAME_PANE_W, height=FRAME_PANE_H,
                    category=PaneCategory.AGENT, session_name=session)
        return None

    def _paint(self, agent: str, raw: str, previous=None,
               key: str | None = None):
        """Put `raw` on the pane and return the production snapshot of it.

        ``previous`` is the snapshot the pane is currently showing, when there
        is one. Waiting on a *substring marker* is not enough here and the
        reason is the whole point of the fixtures: the two frames of a
        selection pair differ only in the cursor, so any marker drawn from one
        also matches the other and the wait returns the OLD frame immediately —
        which then classifies as NO_CHANGE and would have quietly turned every
        assertion below into a tautology. Wait for the content to actually
        change instead.
        """
        from monitor.monitor_core import TmuxMonitor

        session, pane_id = self.panes[key or agent]
        # Bottom-align the frame inside the pane so its last row is the pane's
        # last row. Two things depend on this: the frame never overflows into
        # tmux history (see FRAME_PANE_H), and `awaiting_input` detection reads
        # the bottom 6 rows, which must therefore be the dialog's footer rather
        # than terminal padding.
        rows = raw.splitlines()
        self.assertLessEqual(len(rows), FRAME_PANE_H,
                             "fixture taller than the pane would overflow "
                             "into tmux history")
        padded = "\n" * (FRAME_PANE_H - len(rows)) + raw
        with open(self.frame_files[key or agent], "w",
                  encoding="utf-8") as fh:
            fh.write(padded)
        monitor = TmuxMonitor(session=session, idle_threshold=0.05)
        want = _norm(padded)
        # tmux runs a command with arguments through `sh -c`, so
        # `pane_current_command` reads `sh`/`tmux` for the first moments after
        # creation. Wait for the value under test rather than merely for the
        # pane to exist — that was the t1467 order-dependent flake.
        deadline = time.time() + 30
        seen_command = None
        got = None
        while time.time() < deadline:
            info = self._pane_info(agent, key)
            if info is not None:
                seen_command = info.current_command
                if seen_command == agent:
                    rc, content = monitor.tmux_run(
                        monitor._capture_args(pane_id))
                    if rc == 0:
                        got = _norm(content)
                        # Exact match, not a substring: the frames of a
                        # selection pair differ only in the cursor, so any
                        # marker taken from one also matches the other and the
                        # wait would return the OLD frame — which classifies as
                        # NO_CHANGE and turns every assertion here into a
                        # tautology.
                        if got == want:
                            return monitor._finalize_capture(info, content)
            time.sleep(0.15)
        self.fail(f"{agent} pane never rendered the frame exactly "
                  f"(command={seen_command!r}, "
                  f"want {len(want)} rows, got {len(got or [])} rows)")

    def _case(self, agent, kind, first, second, expected):
        s1 = self._paint(agent, first)
        self.assertEqual(s1.agent_key, agent,
                         "rung 1 of agent_key_from_pane must resolve the pane")
        self.assertEqual(s1.awaiting_input_kind, kind,
                         "the production classifier must report this kind")
        s2 = self._paint(agent, second, previous=s1)
        self.assertEqual(s2.awaiting_input_kind, kind)
        verdict = rl_mod().classify_followed_change(
            s1.content, s1.awaiting_input_kind,
            s2.content, s2.awaiting_input_kind,
            True, s2.agent_key,
            s1.pane.history_size, s2.pane.history_size,
            (s1.pane.width, s1.pane.height), (s2.pane.width, s2.pane.height))
        self.assertEqual(verdict, expected)
        return verdict

    def test_codex_dialog_selection_does_not_signal_work(self):
        self._case("codex", "codex_permission",
                   self.rlfx.CODEX_EXEC_APPROVAL_SEL1_RAW,
                   self.rlfx.CODEX_EXEC_APPROVAL_SEL2_RAW,
                   rl_mod().SELECTION_ONLY)

    def test_codex_output_above_the_dialog_signals_work(self):
        self._case("codex", "codex_permission",
                   self.rlfx.CODEX_EXEC_APPROVAL_SEL1_RAW,
                   self.rlfx.CODEX_EXEC_APPROVAL_LATER_RAW,
                   rl_mod().WORK)

    def test_opencode_dialog_selection_does_not_signal_work(self):
        self._case("opencode", "opencode_permission",
                   self.rlfx.OPENCODE_PERMISSION_SEL1_RAW,
                   self.rlfx.OPENCODE_PERMISSION_SEL2_RAW,
                   rl_mod().NO_CHANGE)

    def test_opencode_output_above_the_dialog_signals_work(self):
        self._case("opencode", "opencode_permission",
                   self.rlfx.OPENCODE_PERMISSION_SEL1_RAW,
                   self.rlfx.OPENCODE_PERMISSION_LATER_RAW,
                   rl_mod().WORK)

    def test_claude_dialog_selection_does_not_signal_work(self):
        """Claude's tool-permission dialog through the real capture path (t1540).

        The unit tests feed the same frames straight into
        `classify_followed_change`; what only a live pane can prove is that
        `agent_key_from_pane` resolves `claude` and that `classify_content`
        reports `claude_help_bar` for the OPTION-2 frame. That second half is
        the whole point: before t1540 widened the pattern, option 2 reported no
        kind at all and this pair classified WORK.
        """
        self._case("claude", "claude_help_bar",
                   self.rlfx.CLAUDE_PERMISSION_SEL1_RAW,
                   self.rlfx.CLAUDE_PERMISSION_SEL2_RAW,
                   rl_mod().SELECTION_ONLY)

    def test_claude_output_above_the_dialog_signals_work(self):
        self._case("claude", "claude_help_bar",
                   self.rlfx.CLAUDE_PERMISSION_SEL1_RAW,
                   self.rlfx.CLAUDE_PERMISSION_LATER_RAW,
                   rl_mod().WORK)

    def test_claude_short_pane_reports_proceed_and_does_not_signal_work(self):
        """The second rendering regime, live (t1540).

        At a short pane height Claude truncates the option list, which lifts
        `Do you want to proceed?` into the 6-line detection window and makes
        `claude_proceed` the reported kind. Driving it here is what proves the
        second boundary row is reachable through the production classifier
        rather than only through a hand-passed kind argument.
        """
        self._case("claude", "claude_proceed",
                   self.rlfx.CLAUDE_PERMISSION_SHORT_SEL1_RAW,
                   self.rlfx.CLAUDE_PERMISSION_SHORT_SEL2_RAW,
                   rl_mod().SELECTION_ONLY)

    def test_work_opens_the_latch_exactly_once(self):
        """The verdict is not the point — the loop's response to it is.

        A single WORK observation must open the work latch for ONE episode:
        `tick` grants exactly one `fire`, and no further fire follows while the
        loop stays FIRED. This is the arm-and-fire-one-round contract, driven
        off a verdict produced by the real capture path rather than a literal.
        """
        rl = rl_mod()
        verdict = self._case("codex", "codex_permission",
                             self.rlfx.CODEX_EXEC_APPROVAL_SEL1_RAW,
                             self.rlfx.CODEX_EXEC_APPROVAL_LATER_RAW,
                             rl.WORK)
        ctrl = rl.ReviewLoopController()
        ctrl.arm(pending_work=False)
        fires = 0
        for i in range(rl.DEBOUNCE_TICKS * 3):
            action = ctrl.tick(
                agent_present=True, shadow_present=True, awaiting_input=True,
                stale=True, work_signal=verdict if i == 0 else rl.NO_CHANGE,
                shadow_ready=True, modal_open=False, now=float(i))
            if action == rl.ACTION_FIRE:
                fires += 1
                ctrl.confirm_fire(ctrl.delivery_token, float(i))
        self.assertEqual(fires, 1, "exactly one automatic round")

    def _app(self, agent, snap, key=None):
        """A MiniMonitorApp wired to the REAL monitor for `agent`'s session."""
        from monitor.monitor_core import TmuxMonitor
        from monitor import review_loop as rl

        session, _ = self.panes[key or agent]
        app = mm.MiniMonitorApp.__new__(mm.MiniMonitorApp)
        app._monitor = TmuxMonitor(session=session, idle_threshold=0.05)
        app._review_loop = rl.ReviewLoopController()
        app._task_cache = SimpleNamespace(get_task_id_for_pane=lambda p: None)
        # NOT stale at arm time. `action_toggle_review_loop` passes
        # `pending_work=(self._shadow_feedback_stale is True)`, so arming while
        # the shadow's feedback is already stale opens the work latch
        # immediately — deliberate in production (the keypress IS the user
        # asking for a round), but it would make the positive test below fire
        # for a reason unrelated to the boundary, and it made the negative
        # control fire outright. Staleness is switched on AFTER arming.
        # Keyed to the real pair (t2449): arm reads a verdict only for the
        # exact (followed, shadow) it resolves, and would otherwise measure.
        app._shadow_read_recency = mm.ReadRecency(
            False, 100.0, snap.pane.pane_id, self.shadows[key or agent])
        app._loop_shadow_settle_until = None
        app._loop_shadow_hash = None
        app._loop_shadow_hash_streak = 0
        app._loop_last_service_at = None
        app._loop_stale_false_pending = False
        # Visible-hold + durable-event state (t1606).
        app._loop_hold_reason = None
        app._loop_identity = {}
        app._loop_baseline = None
        app._refresh_seconds = 2
        app._loop_now = time.monotonic
        app._banners: list = []
        app._set_loop_banner = lambda t: app._banners.append(t)
        app.spy_notify: list = []
        app.notify = lambda m, **k: app.spy_notify.append(
            (m, k.get("severity", "information")))
        app._find_own_agent_snapshot = lambda: snap
        return app

    def test_app_arms_and_fires_one_round_through_the_real_path(self):
        """Step 5a proper: the APPLICATION path, not the decision core.

        The tests above prove `classify_followed_change` gets the right
        arguments from a real capture — but they call it, and the controller,
        directly. An integration defect in `action_toggle_review_loop`'s shadow
        lookup, in the baseline `_service_review_loop` seeds and maintains, or
        in the fire/delivery wiring would leave every one of them green.

        So this drives the real `action_toggle_review_loop` (real server-wide
        shadow lookup via `@aitask_shadow_target`, real two-rung agent
        resolution, real readiness detection) and then the real
        `_service_review_loop`, and asserts the recheck line actually lands in
        the shadow pane — exactly once.
        """
        from monitor import review_loop as rl

        for agent in ("codex", "opencode", "claude"):
            with self.subTest(agent=agent):
                self._arm_and_fire_once(agent)

    def _arm_and_fire_once(self, agent):
        from monitor import review_loop as rl

        session, followed = self.panes[agent]
        shadow = self.shadows[agent]
        first, later = {
            "codex": (self.rlfx.CODEX_EXEC_APPROVAL_SEL1_RAW,
                      self.rlfx.CODEX_EXEC_APPROVAL_LATER_RAW),
            "opencode": (self.rlfx.OPENCODE_PERMISSION_SEL1_RAW,
                         self.rlfx.OPENCODE_PERMISSION_LATER_RAW),
            "claude": (self.rlfx.CLAUDE_PERMISSION_SEL1_RAW,
                       self.rlfx.CLAUDE_PERMISSION_LATER_RAW),
        }[agent]

        # Arm-time frame: the dialog, parked and awaiting input.
        snap = self._paint(agent, first)
        self.assertEqual(snap.agent_key, agent)
        self.assertTrue(snap.awaiting_input)
        app = self._app(agent, snap)

        asyncio.run(app.action_toggle_review_loop())
        self.assertFalse(app._review_loop.work_seen,
                         "the latch must start CLOSED, so a fire below can "
                         "only come from classified work")
        app._shadow_read_recency = mm.ReadRecency(
            True, 100.0, snap.pane.pane_id, shadow)
        self.assertTrue(
            app._review_loop.armed,
            f"real arming path refused: {app.spy_notify[-1][0] if app.spy_notify else None}")
        # The shadow really was found and resolved by the app itself.
        self.assertIsNotNone(app._loop_baseline)

        # Work above the boundary, then hold. The first serviced tick sees
        # LATER against the arm-time baseline (WORK); later ticks see no
        # further change, so a second fire would be a defect, not a slow one.
        later_snap = self._paint(agent, later, previous=snap)
        self.assertTrue(later_snap.awaiting_input)

        ok, shadow_pane, shadow_cmd, shadow_pid = asyncio.run(
            mm.find_shadow_pane_info_async(app._monitor, followed))
        self.assertTrue(ok)
        self.assertEqual(shadow_pane, shadow)

        tick_text = (f"{OPEN}\nRound: 1 @ 2026-08-17T10:00:00Z\n"
                     f"- [low | smoke] x.\n{CLOSE}\n")
        for _ in range(rl.DEBOUNCE_TICKS + 3):
            # The service throttles to one committed evidence tick per half
            # refresh period; clearing the stamp keeps the test fast without
            # weakening what it drives.
            app._loop_last_service_at = None
            asyncio.run(app._service_review_loop(
                later_snap, True, shadow_pane, shadow_cmd, tick_text,
                shadow_pid))

        self.assertEqual(app._review_loop.state, rl.FIRED,
                         f"loop never fired; banners={app._banners} "
                         f"notify={app.spy_notify}")
        # ...and the round really landed in the shadow pane, once.
        deadline = time.time() + 10
        cap = ""
        while time.time() < deadline:
            cap = _tmux("capture-pane", "-p", "-J", "-t", shadow).stdout
            if "refetch and recheck" in cap:
                break
            time.sleep(0.2)
        self.assertIn("refetch and recheck", cap, cap)
        self.assertEqual(cap.count("refetch and recheck"), 1,
                         f"exactly one round should have been injected:\n{cap}")

    # --- t1797: a Codex shadow through the PRODUCTION streak + delivery ---

    def _paint_codex_shadow(self, raw: str) -> None:
        """Swap the Codex shadow's frame and wait until the pane shows it."""
        with open(self.codex_shadow_frame, "w", encoding="utf-8") as fh:
            fh.write(raw)
        want = _norm(raw)
        got: list = []
        deadline = time.time() + 15
        while time.time() < deadline:
            got = _norm(_tmux("capture-pane", "-p", "-e", "-t",
                              self.shadows["codex_shadow"]).stdout)
            if got[-len(want):] == want:
                return
            time.sleep(0.1)
        self.fail(f"codex shadow never rendered the frame "
                  f"(want {len(want)} rows, got {len(got)})")

    def _arm_codex_shadow_case(self):
        """Arm through the real path with the Codex-named shadow; return the
        app, the post-work followed snapshot, and the shadow lookup."""
        key = "codex_shadow"
        _, followed = self.panes[key]
        snap = self._paint("codex", self.rlfx.CODEX_EXEC_APPROVAL_SEL1_RAW,
                           key=key)
        self.assertEqual(snap.agent_key, "codex")
        self.assertTrue(snap.awaiting_input)
        app = self._app("codex", snap, key=key)
        asyncio.run(app.action_toggle_review_loop())
        self.assertTrue(
            app._review_loop.armed,
            f"real arming path refused: {app.spy_notify[-1][0] if app.spy_notify else None}")
        self.assertFalse(app._review_loop.work_seen)
        app._shadow_read_recency = mm.ReadRecency(
            True, 100.0, snap.pane.pane_id, self.shadows[key])
        later_snap = self._paint(
            "codex", self.rlfx.CODEX_EXEC_APPROVAL_LATER_RAW, previous=snap,
            key=key)
        ok, shadow_pane, shadow_cmd, shadow_pid = asyncio.run(
            mm.find_shadow_pane_info_async(app._monitor, followed))
        self.assertTrue(ok)
        self.assertEqual(shadow_pane, self.shadows[key])
        return app, later_snap, (shadow_pane, shadow_cmd, shadow_pid)

    @staticmethod
    def _spy_fire(app) -> list:
        """Record every real `_fire_shadow_recheck` outcome (calls through)."""
        fired: list = []
        real = app._fire_shadow_recheck

        async def spy(*args, **kwargs):
            result = await real(*args, **kwargs)
            fired.append(result)
            return result

        app._fire_shadow_recheck = spy
        return fired

    def test_codex_shadow_fires_through_the_real_path(self):
        """t1797 / t1944: a Codex shadow on the at-rest 0.160.1 composer
        launched with the framework's overrides (animations on, starfield
        off) satisfies the production gates, not only the parser: the raw-tail
        hash streak reaches 1, `_fire_shadow_recheck` revalidates a byte-equal fresh
        capture and returns 'sent', and exactly one recheck is submitted."""
        from monitor import review_loop as rl

        self._paint_codex_shadow(self.rlfx.CODEX_0160_ANIM_AT_REST_RAW)
        open(self.codex_shadow_log, "w").close()
        app, later_snap, (pane, cmd, pid) = self._arm_codex_shadow_case()
        fired = self._spy_fire(app)
        tick_text = (f"{OPEN}\nRound: 1 @ 2026-09-14T10:00:00Z\n"
                     f"- [low | smoke] x.\n{CLOSE}\n")
        streaks = []
        for _ in range(rl.DEBOUNCE_TICKS + 3):
            app._loop_last_service_at = None
            asyncio.run(app._service_review_loop(
                later_snap, True, pane, cmd, tick_text, pid))
            streaks.append(app._loop_shadow_hash_streak)

        self.assertGreaterEqual(max(streaks), 1, f"streaks={streaks}")
        self.assertTrue(fired, f"never reached delivery; banners={app._banners} "
                               f"notify={app.spy_notify}")
        self.assertEqual(fired[0][0], "sent", fired)
        self.assertEqual(app._review_loop.state, rl.FIRED)
        submitted: list = []
        deadline = time.time() + 10
        while time.time() < deadline and not submitted:
            with open(self.codex_shadow_log, encoding="utf-8") as fh:
                submitted = [ln for ln in fh.read().splitlines() if ln]
            time.sleep(0.1)
        self.assertEqual(len(submitted), 1, submitted)
        self.assertTrue(submitted[0].startswith("refetch and recheck"),
                        submitted)

    def test_candidate_for_an_unassociated_question_never_fires(self):
        """t2281: a followed pane marked only as a CANDIDATE holder of a
        waiting question (`codex_question_unassociated` - the question may
        belong to another conversation, e.g. a hand-started Codex elsewhere in
        the project) is not positive evidence that it waits. Same real path
        and same pending work as `test_codex_shadow_fires_through_the_real_path`
        (the positive control: with the pane's own prompt it fires), but the
        ticks carry the candidate verdict: no round is delivered."""
        import dataclasses
        from monitor import review_loop as rl
        from monitor.monitor_core import QUESTION_UNASSOCIATED_KIND

        self._paint_codex_shadow(self.rlfx.CODEX_0160_ANIM_AT_REST_RAW)
        open(self.codex_shadow_log, "w").close()
        app, later_snap, (pane, cmd, pid) = self._arm_codex_shadow_case()
        candidate = dataclasses.replace(
            later_snap, awaiting_input=True,
            awaiting_input_kind=QUESTION_UNASSOCIATED_KIND)
        fired = self._spy_fire(app)
        tick_text = (f"{OPEN}\nRound: 1 @ 2026-11-13T10:00:00Z\n"
                     f"- [low | smoke] x.\n{CLOSE}\n")
        for _ in range(rl.DEBOUNCE_TICKS + 3):
            app._loop_last_service_at = None
            asyncio.run(app._service_review_loop(
                candidate, True, pane, cmd, tick_text, pid))
        self.assertEqual(fired, [], f"banners={app._banners}")
        self.assertNotEqual(app._review_loop.state, rl.FIRED)
        self.assertTrue(app._review_loop.armed, "withheld evidence must not disarm")
        with open(self.codex_shadow_log, encoding="utf-8") as fh:
            self.assertEqual(fh.read(), "")
        # The same loop still fires once the pane itself is seen waiting.
        for _ in range(rl.DEBOUNCE_TICKS + 3):
            app._loop_last_service_at = None
            asyncio.run(app._service_review_loop(
                later_snap, True, pane, cmd, tick_text, pid))
        self.assertEqual([outcome for outcome, _ in fired][:1], ["sent"], fired)

    def test_codex_starfield_shadow_never_fires(self):
        """Characterization of the t1797 symptom through the same real path:
        a shadow alternating between two STARFIELD ticks never repeats its
        raw tail, so the streak stays 0, delivery is never 'sent' and the loop
        never fires. The detector-side follow-up
        (codex_braille_detector_defense) is expected to flip this."""
        from monitor import review_loop as rl

        frames = (self.rlfx.CODEX_0154_STARFIELD_RAW_1,
                  self.rlfx.CODEX_0154_STARFIELD_RAW_2)
        self._paint_codex_shadow(frames[0])
        open(self.codex_shadow_log, "w").close()
        app, later_snap, (pane, cmd, pid) = self._arm_codex_shadow_case()
        fired = self._spy_fire(app)
        tick_text = (f"{OPEN}\nRound: 1 @ 2026-09-14T10:00:00Z\n"
                     f"- [low | smoke] x.\n{CLOSE}\n")
        streaks = []
        for i in range(rl.DEBOUNCE_TICKS + 3):
            self._paint_codex_shadow(frames[(i + 1) % 2])
            app._loop_last_service_at = None
            asyncio.run(app._service_review_loop(
                later_snap, True, pane, cmd, tick_text, pid))
            streaks.append(app._loop_shadow_hash_streak)

        self.assertEqual(max(streaks), 0, f"streaks={streaks}")
        self.assertNotIn("sent", [outcome for outcome, _ in fired])
        self.assertNotEqual(app._review_loop.state, rl.FIRED)
        with open(self.codex_shadow_log, encoding="utf-8") as fh:
            self.assertEqual(fh.read(), "")

    def test_app_does_not_fire_on_a_selection_redraw(self):
        """Negative control for the test above, through the same real path.

        Without it, an app that fired on any tick would pass — the assertion
        there is that a round landed, and this is the assertion that one does
        not land when the followed pane only redrew its cursor.

        Run for BOTH agents, because the two reach "do not fire" by DIFFERENT
        mechanisms and only one of them involves a boundary: Codex draws a `>`
        cursor, so its pair differs once stripped and classifies
        SELECTION_ONLY via the boundary; OpenCode draws selection purely as
        ANSI styling, so its pair is byte-identical once stripped and returns
        NO_CHANGE *before* any boundary is consulted. Covering only Codex would
        leave OpenCode's path unexercised through the application.
        """
        for agent in ("codex", "opencode", "claude"):
            with self.subTest(agent=agent):
                self._no_fire_on_selection(agent)

    def _no_fire_on_selection(self, agent):
        from monitor import review_loop as rl

        session, followed = self.panes[agent]
        shadow = self.shadows[agent]
        first, second = {
            "codex": (self.rlfx.CODEX_EXEC_APPROVAL_SEL1_RAW,
                      self.rlfx.CODEX_EXEC_APPROVAL_SEL2_RAW),
            "opencode": (self.rlfx.OPENCODE_PERMISSION_SEL1_RAW,
                         self.rlfx.OPENCODE_PERMISSION_SEL2_RAW),
            "claude": (self.rlfx.CLAUDE_PERMISSION_SEL1_RAW,
                       self.rlfx.CLAUDE_PERMISSION_SEL2_RAW),
        }[agent]

        snap = self._paint(agent, first)
        app = self._app(agent, snap)
        asyncio.run(app.action_toggle_review_loop())
        self.assertTrue(app._review_loop.armed)
        self.assertFalse(app._review_loop.work_seen)
        app._shadow_read_recency = mm.ReadRecency(
            True, 100.0, snap.pane.pane_id, shadow)

        sel2 = self._paint(agent, second, previous=snap)
        ok, shadow_pane, shadow_cmd, shadow_pid = asyncio.run(
            mm.find_shadow_pane_info_async(app._monitor, followed))
        self.assertTrue(ok)
        self.assertEqual(shadow_pane, shadow)

        before = _tmux("capture-pane", "-p", "-J", "-t", shadow).stdout
        tick_text = (f"{OPEN}\nRound: 1 @ 2026-08-17T10:00:00Z\n"
                     f"- [low | smoke] x.\n{CLOSE}\n")
        for _ in range(rl.DEBOUNCE_TICKS + 3):
            app._loop_last_service_at = None
            asyncio.run(app._service_review_loop(
                sel2, True, shadow_pane, shadow_cmd, tick_text, shadow_pid))

        self.assertNotEqual(app._review_loop.state, rl.FIRED,
                            f"{agent}: a selection redraw must not fire")
        after = _tmux("capture-pane", "-p", "-J", "-t", shadow).stdout
        self.assertEqual(
            after.count("refetch and recheck"),
            before.count("refetch and recheck"),
            f"{agent}: nothing may be injected on a selection-only redraw")

    def test_selection_only_never_opens_the_latch(self):
        """Negative control for the test above: the same loop, fed the
        selection verdict, must never fire. Without it, a controller that fired
        on anything would pass the one-round test."""
        rl = rl_mod()
        verdict = self._case("codex", "codex_permission",
                             self.rlfx.CODEX_EXEC_APPROVAL_SEL1_RAW,
                             self.rlfx.CODEX_EXEC_APPROVAL_SEL2_RAW,
                             rl.SELECTION_ONLY)
        ctrl = rl.ReviewLoopController()
        ctrl.arm(pending_work=False)
        for i in range(rl.DEBOUNCE_TICKS * 3):
            action = ctrl.tick(
                agent_present=True, shadow_present=True, awaiting_input=True,
                stale=True, work_signal=verdict, shadow_ready=True,
                modal_open=False, now=float(i))
            self.assertNotEqual(action, rl.ACTION_FIRE,
                                "a selection redraw must never fire")


def rl_mod():
    from monitor import review_loop as rl
    return rl


def _norm(raw: str) -> list[str]:
    """A frame reduced to comparable rows: ANSI stripped, right-trimmed, and
    with trailing blank rows dropped.

    tmux pads the pane to its full height, so a 61-row frame in a 30-row pane
    comes back with trailing blanks that are an artifact of the terminal rather
    than of the capture under test.
    """
    from monitor.ansi_utils import strip_ansi
    rows = [line.rstrip() for line in strip_ansi(raw).splitlines()]
    while rows and not rows[-1]:
        rows.pop()
    return rows


if __name__ == "__main__":
    unittest.main()
