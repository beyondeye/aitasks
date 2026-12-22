#!/usr/bin/env python3
"""Tests for `ait sitrep focus` (t2416_1): lib/sitrep_focus.py, plus the
focus-only harvest guard flags (`--expect-sha256` / `--expect-lease`) in
lib/sitrep_harvest.py and aitask_sitrep_harvest.sh.

Everything runs through the real CLI (`aitask_sitrep.sh focus ...`) against a
scratch session store (AITASKS_AGENT_SESSIONS_FILE / AITASKS_FROZEN_DIR) and a
scratch git repository, except the few unit tests named as such.

Run: python3 tests/test_sitrep_focus.py
"""

from __future__ import annotations

import contextlib
import errno
import fcntl
import hashlib
import io
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / ".aitask-scripts"
sys.path.insert(0, str(SCRIPTS / "lib"))

import agent_sessions  # noqa: E402
import frozen_sitrep as fs  # noqa: E402
import sitrep_focus as sfo  # noqa: E402
import sitrep_focus_notes as fn  # noqa: E402
import sitrep_harvest as sh  # noqa: E402
import sitrep_todo  # noqa: E402

SITREP = SCRIPTS / "aitask_sitrep.sh"
SESS = SCRIPTS / "aitask_agent_sessions.sh"
HV = SCRIPTS / "aitask_sitrep_harvest.sh"
WR = SCRIPTS / "aitask_sitrep_todo.sh"
FIX = REPO / "tests" / "fixtures" / "sitrep_harvest"

CLEAR_ENV = (
    "TMUX", "TMUX_PANE", "AITASK_SITREP_DIR", "AITASK_SITREP_PAUSE_FIFO",
    "AITASK_SITREP_LOCK_TIMEOUT", "AITASK_SITREP_HARVEST_PAUSE_FIFO",
    "AITASK_SITREP_HARVEST_LOCK_TIMEOUT", "AITASK_SITREP_HARVEST_RUN_ID",
    "AITASK_SITREP_HARVEST_APPLY_PAUSE_FIFO",
    "AITASK_SITREP_HARVEST_APPLY_PAUSE_IGNORE_TERM",
    "AITASK_SITREP_HARVEST_TIMEOUT", "AITASK_SITREP_HARVEST_FAULT",
    "AITASKS_STALE_OP_GRACE", "AITASKS_TEST_MODE", "AIT_BOUNDED_RUN_GRACE",
    "AITASK_SITREP_FOCUS_PAUSE_FIFO", "AITASK_SITREP_FOCUS_PAUSE_AT",
    "AITASK_SITREP_FOCUS_LOCK_TIMEOUT",
)

AS_ROOT = hasattr(os, "geteuid") and os.geteuid() == 0

BANNER = (FIX / "pick_complete_nofollowups.txt").read_bytes()
#: The same wrap-up for ANOTHER task and commit: a harvest of it adds items
#: the original never would.
REPLACEMENT = (BANNER.replace(b"t42", b"t77").replace(b"9f8e7d6c5", b"7a6b5c4d3")
               .replace(b"example_store_writer", b"other_task_writer"))


def git(cwd, *args):
    subprocess.run(["git", "-C", str(cwd), *args], check=True,
                   capture_output=True, text=True)


def parse_show(lines: list) -> dict:
    out = {"LINK": []}
    for line in lines:
        key, _, rest = line.partition(":")
        if key == "LINK":
            out["LINK"].append(rest)
        else:
            out[key] = rest
    return out


class FocusCase(unittest.TestCase):
    """A scratch session store, frozen dir and git repository."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()

        def _cleanup():
            subprocess.run(["chmod", "-R", "u+rwx", self._tmp.name],
                           capture_output=True)
            self._tmp.cleanup()
        self.addCleanup(_cleanup)
        self.tmp = Path(os.path.realpath(self._tmp.name))
        env = os.environ.copy()
        for k in CLEAR_ENV:
            env.pop(k, None)
        env.update({
            agent_sessions.SESSIONS_ENV: str(self.tmp / "agent_sessions.json"),
            agent_sessions.FROZEN_DIR_ENV: str(self.tmp / "frozen"),
            "AITASKS_PROJECTS_INDEX": str(self.tmp / "projects.yaml"),
            "AITASK_SITREP_NOW": "2026-11-02T10:00:00Z",
            "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
            "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t",
        })
        (self.tmp / "projects.yaml").write_text("projects:\n")
        self.env = env
        for k in (agent_sessions.SESSIONS_ENV, agent_sessions.FROZEN_DIR_ENV):
            old = os.environ.get(k)
            os.environ[k] = env[k]
            self.addCleanup(lambda k=k, old=old: os.environ.__setitem__(k, old)
                            if old is not None else os.environ.pop(k, None))
        self.procs: list = []
        self.addCleanup(self._reap)
        self.repo = self.new_repo("project")

    def _reap(self):
        for p in self.procs:
            if isinstance(p, int):
                try:
                    os.kill(p, signal.SIGKILL)
                except OSError:
                    pass
            else:
                if p.poll() is None:
                    p.kill()
                    p.wait()
                for stream in (p.stdin, p.stdout, p.stderr):
                    if stream is not None:
                        stream.close()

    # --- fixtures -------------------------------------------------------------

    def new_repo(self, name: str, ignore: bool = True) -> Path:
        d = self.tmp / name
        (d / "aitasks" / "metadata").mkdir(parents=True)
        (d / "aitasks" / "metadata" / "project_config.yaml").write_text("")
        if ignore:
            (d / ".gitignore").write_text(".aitask-sitrep/\n")
        git(d, "init", "-q")
        git(d, "add", "-A")
        git(d, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "init")
        return d

    def sess(self, *args, check=True) -> tuple:
        p = subprocess.run([str(SESS), *args], capture_output=True, text=True,
                           env=self.env, timeout=30)
        out = (p.stdout + p.stderr).strip()
        if check and p.returncode != 0:
            raise AssertionError(f"sessions {args}: {p.returncode} {out}")
        return p.returncode, out

    def make_record(self, data: bytes, *, root: "Path | None" = None,
                    window: str = "agent-pick-1", task: str = "42",
                    op: str = "pick", capture: bool = True) -> str:
        root = root or self.repo
        _, out = self.sess("upsert", "--root", str(root), "--window", window,
                           "--pane", "%9", "--pane-pid", str(os.getpid()),
                           "--operation", op, "--task-id", task)
        rid = re.search(r"UPSERTED:([0-9a-f]{8})", out).group(1)
        d = self.tmp / "frozen" / rid
        d.mkdir(parents=True)
        (d / "capture.txt").write_bytes(data)
        (d / "capture.ansi").write_bytes(data)
        _, out = self.sess("freeze-begin", rid, "--owner-pid", str(os.getpid()),
                           "--capture-ansi", str(d / "capture.ansi"),
                           "--capture-txt", str(d / "capture.txt") if capture else "",
                           "--lines", "10")
        nonce = re.search(r"([0-9a-f]{8})\s*$", out).group(1)
        self.sess("freeze-commit", rid, "--nonce", nonce, "--pane", "", "--pane-pid", "0")
        return rid

    def cap(self, rid: str) -> Path:
        return self.tmp / "frozen" / rid / "capture.txt"

    def receipt_path(self, rid: str) -> Path:
        return Path(str(self.cap(rid)) + agent_sessions.HARVEST_RECEIPT_SUFFIX)

    def store(self, root: "Path | None" = None) -> Path:
        return (root or self.repo) / ".aitask-sitrep"

    def record(self, rid: str):
        return agent_sessions.load().by_id(rid)

    def edit_record(self, rid: str, **fields) -> None:
        sf = agent_sessions.load()
        rec = sf.by_id(rid)
        for k, v in fields.items():
            setattr(rec, k, v)
        agent_sessions.dump(sf)

    def rewrite_in_place(self, rid: str, data: bytes) -> None:
        with open(self.cap(rid), "r+b") as fh:
            fh.truncate(0)
            fh.write(data)

    # --- CLI ------------------------------------------------------------------

    def run_cmd(self, argv, *, env=None, timeout=120) -> tuple:
        p = subprocess.run([str(a) for a in argv], capture_output=True, text=True,
                           env=env or self.env, timeout=timeout)
        return p.returncode, [x for x in p.stdout.splitlines() if x]

    def focus(self, verb: str, *args, root=None, env=None, timeout=120) -> tuple:
        return self.run_cmd([SITREP, "focus", verb, *args, "--root", root or self.repo],
                            env=env, timeout=timeout)

    def show(self, agent: str, **kw) -> dict:
        rc, out = self.focus("show", agent, **kw)
        self.assertEqual(rc, 0, out)
        return parse_show(out)

    def bind(self, rid: str) -> list:
        s = self.show(rid)
        return ["--instance", s["INSTANCE"], "--digest", s["CAPTURE"].split("|")[0]]

    def read_all(self, rid: str, bound: list, *extra) -> list:
        """Follow next= to eof; returns every chunk's output."""
        chunks = []
        frm = "1"
        for _ in range(1000):
            rc, out = self.focus("read", rid, *bound, "--from", frm, *extra)
            self.assertEqual(rc, 0, out)
            chunks.append(out)
            end = out[-1] if not out[-1].startswith("FOCUS_WARN") else out[-2]
            if end.endswith("|eof"):
                return chunks
            frm = end.split("next=", 1)[1]
        self.fail("no eof")

    def harvest_ok(self, rid: str) -> None:
        rc, out = self.focus("harvest", rid, *self.bind(rid))
        self.assertEqual(rc, 0, out)

    # --- fifos and background runs --------------------------------------------

    def fifo(self, name: str) -> Path:
        p = self.tmp / name
        os.mkfifo(p)
        return p

    def wait_reached(self, fifo: Path, timeout: float = 60) -> str:
        reached = Path(str(fifo) + ".reached")
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if reached.exists() and reached.read_text().strip():
                return reached.read_text().strip()
            time.sleep(0.05)
        self.fail(f"{fifo} never reached")

    def release(self, fifo: Path, timeout: float = 30) -> None:
        """Write one line to a fifo whose reader is expected."""
        deadline = time.monotonic() + timeout
        while True:
            try:
                fd = os.open(fifo, os.O_WRONLY | os.O_NONBLOCK)
                break
            except OSError as e:
                if e.errno != errno.ENXIO or time.monotonic() > deadline:
                    raise
                time.sleep(0.05)
        try:
            os.write(fd, b"go\n")
        finally:
            os.close(fd)

    def assert_no_reader(self, fifo: Path) -> None:
        with self.assertRaises(OSError) as cm:
            os.close(os.open(fifo, os.O_WRONLY | os.O_NONBLOCK))
        self.assertEqual(cm.exception.errno, errno.ENXIO)

    def popen(self, argv, env=None) -> subprocess.Popen:
        p = subprocess.Popen([str(a) for a in argv], stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, text=True, env=env or self.env)
        self.procs.append(p)
        return p

    def focus_bg(self, verb: str, *args, env=None) -> subprocess.Popen:
        return self.popen([SITREP, "focus", verb, *args, "--root", self.repo], env=env)

    def with_env(self, **kw) -> dict:
        env = dict(self.env)
        env.update(kw)
        return env

    def add_item(self, title: str, ptr: str) -> "subprocess.CompletedProcess":
        """An agent item whose context points at a retained pointer."""
        entry = sitrep_todo.ContextEntry(background="Kept evidence.", origin=[("agent", "test")],
                                         sources=[("capture", ptr)], related=[])
        return subprocess.run(
            [str(WR), "add", "--kind", "action", "--title", title, "--group", "now",
             "--context-file", "-"],
            input="\n".join(entry.body_lines()) + "\n", capture_output=True, text=True,
            env=self.with_env(AITASK_SITREP_DIR=str(self.store())))

    def todo_bytes(self, root=None):
        p = self.store(root) / "todo.md"
        return p.read_bytes() if p.exists() else None

    def sources(self, root=None) -> set:
        d = self.store(root) / "sources"
        return set(os.listdir(d)) if d.exists() else set()


def pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    # A zombie still answers kill(0): read its state.
    try:
        with open(f"/proc/{pid}/stat") as fh:
            return fh.read().split(")")[-1].split()[0] != "Z"
    except OSError:
        return False


# =============================================================================
# resolution
# =============================================================================

class ResolveTests(FocusCase):

    def test_exact_id_window_and_task(self):
        rid = self.make_record(b"hello\n", window="agent-pick-42", task="2416_1")
        for arg in (rid, "agent-pick-42", "t2416_1", "2416_1"):
            s = self.show(arg)
            self.assertTrue(s["FOCUS_RECORD"].startswith(f"{rid}|agent-pick-42|t2416_1|"), arg)

    def test_two_frozen_records_of_one_task_are_ambiguous(self):
        a = self.make_record(b"a\n", window="agent-pick-1", task="7")
        b = self.make_record(b"b\n", window="agent-pick-2", task="7")
        rc, out = self.focus("show", "t7")
        self.assertEqual(rc, 1)
        self.assertTrue(out[0].startswith("FOCUS_REFUSED:ambiguous:"), out)
        self.assertIn(f"{a}:frozen:agent-pick-1", out[0])
        self.assertIn(f"{b}:frozen:agent-pick-2", out[0])
        self.assertEqual(self.show(a)["FOCUS_RECORD"].split("|")[0], a)

    def test_live_and_in_flight(self):
        _, out = self.sess("upsert", "--root", str(self.repo), "--window", "agent-live",
                           "--pane", "%8", "--pane-pid", str(os.getpid()))
        live = re.search(r"UPSERTED:([0-9a-f]{8})", out).group(1)
        rc, out = self.focus("show", live)
        self.assertEqual((rc, out), (1, [f"FOCUS_REFUSED:live:{live}"]))
        rid = self.make_record(b"x\n")
        _, line = self.sess("lease-take", rid, "--owner-pid", str(os.getpid()))
        rc, out = self.focus("show", rid)
        self.assertEqual((rc, out), (1, [f"FOCUS_REFUSED:in_flight:{rid}:leased"]))

    def test_missing_and_foreign(self):
        self.assertEqual(self.focus("show", "nobody"), (1, ["FOCUS_REFUSED:not_found"]))
        other = self.new_repo("other")
        rid = self.make_record(b"x\n", root=other, task="9")
        self.assertEqual(self.focus("show", rid), (1, [f"FOCUS_REFUSED:foreign:{rid}"]))
        # The same task id in another repository is simply not a candidate.
        self.assertEqual(self.focus("show", "t9"), (1, ["FOCUS_REFUSED:not_found"]))
        self.assertEqual(self.show(rid, root=other)["FOCUS_RECORD"].split("|")[0], rid)

    def test_aiwork_worktree_root_is_local(self):
        wt = self.repo / "aiwork" / "t5_x"
        git(self.repo, "worktree", "add", "-q", "--detach", str(wt))
        rid = self.make_record(b"x\n", root=wt, task="5")
        self.assertEqual(self.show("t5")["FOCUS_RECORD"].split("|")[0], rid)

    def test_sitrep_agent_window(self):
        rid = self.make_record(b"x\n", window="agent-sitrep")
        self.assertEqual(self.focus("show", rid), (1, [f"FOCUS_REFUSED:sitrep_agent:{rid}"]))

    def test_versioned_verbs_open_exactly_the_record_they_validate(self):
        """A local record whose window name is another repository's record
        id must not lend that foreign record its repository check: the
        versioned verbs resolve the exact id, never an alias."""
        other = self.new_repo("other")
        foreign = self.make_record(b"foreign bytes\n", root=other, task="9")
        self.make_record(b"local bytes\n", window=foreign, task="8")
        s = self.show(foreign, root=other)
        bound = ["--instance", s["INSTANCE"], "--digest", s["CAPTURE"].split("|")[0]]
        want = (1, [f"FOCUS_REFUSED:foreign:{foreign}"])
        for verb, extra in (("read", []), ("retain", ["--lines", "1-1"]),
                            ("harvest", []), ("complete", ["--items", "none"])):
            self.assertEqual(self.focus(verb, foreign, *bound, *extra), want, verb)
        self.assertFalse(self.receipt_path(foreign).exists())
        self.assertFalse(os.path.exists(str(self.cap(foreign)) + sfo.LEDGER_SUFFIX))

    def test_alias_collision_rerun_with_show_id(self):
        """`show <id>` of an id that is also another record's window name is
        ambiguous; the public rerun is `show --id <id>`, whose identity a
        versioned read then accepts."""
        a = self.make_record(b"a\n", window="agent-pick-1", task="3")
        b = self.make_record(b"b\n", window=a, task="4")
        rc, out = self.focus("show", a)
        self.assertEqual(rc, 1)
        self.assertTrue(out[0].startswith("FOCUS_REFUSED:ambiguous:"), out)
        self.assertIn(f"{a}:frozen:agent-pick-1", out[0])
        self.assertIn(f"{b}:frozen:{a}", out[0])
        rc, out = self.focus("show", "--id", a)
        self.assertEqual(rc, 0, out)
        s = parse_show(out)
        self.assertEqual(s["FOCUS_RECORD"].split("|")[0], a)
        bound = ["--instance", s["INSTANCE"], "--digest", s["CAPTURE"].split("|")[0]]
        rc, out = self.focus("read", a, *bound)
        self.assertEqual((rc, out[1], out[-1]), (0, "L1\ta", f"CHUNK_END:{a}|eof"))
        # --id is exact: a window name is not a record id.
        self.assertEqual(self.focus("show", "--id", "agent-pick-1")[0], 2)
        self.assertEqual(self.focus("show", "--id", "deadbeef"),
                         (1, ["FOCUS_REFUSED:not_found"]))
        other = self.new_repo("other")
        f = self.make_record(b"f\n", root=other, task="5")
        self.assertEqual(self.focus("show", "--id", f), (1, [f"FOCUS_REFUSED:foreign:{f}"]))

    def test_show_takes_exactly_one_selector(self):
        a = self.make_record(b"a\n")
        self.assertEqual(self.focus("show")[0], 2)
        self.assertEqual(self.focus("show", a, "--id", a)[0], 2)

    def _relocated(self, rid: str, root: Path):
        sf = agent_sessions.load()
        sf.by_id(rid).root = str(root)
        return sf

    def test_snapshot_checks_the_root_of_the_record_it_reads(self):
        rid = self.make_record(b"x\n")
        root, store_dir = sfo.local_root(str(self.repo))
        self.assertEqual(sfo.snapshot(rid, root, store_dir).rec.id, rid)
        other = self.new_repo("other")
        moved = self._relocated(rid, other)
        with mock.patch.object(sfo.agent_sessions, "load", lambda: moved):
            with self.assertRaises(sfo.Refused) as cm:
                sfo.snapshot(rid, root, store_dir)
        self.assertEqual(str(cm.exception), f"foreign:{rid}")

    def test_snapshot_rechecks_the_root_at_the_gate(self):
        """Relocated between the record read and the gate (same record
        version): the attempt is discarded and the retry refuses."""
        rid = self.make_record(b"x\n")
        root, store_dir = sfo.local_root(str(self.repo))
        other = self.new_repo("other")
        real = agent_sessions.load()
        moved = self._relocated(rid, other)
        self.assertEqual(fs.record_version(real.by_id(rid)), fs.record_version(moved.by_id(rid)))
        calls = []

        def load():
            calls.append(1)
            return real if len(calls) == 1 else moved

        with mock.patch.object(sfo.agent_sessions, "load", load):
            with self.assertRaises(sfo.Refused) as cm:
                sfo.snapshot(rid, root, store_dir)
        self.assertEqual(str(cm.exception), f"foreign:{rid}")
        self.assertEqual(len(calls), 3)

    def test_malformed_registry_is_never_not_found(self):
        Path(self.env[agent_sessions.SESSIONS_ENV]).write_text("{not json")
        self.assertEqual(self.focus("show", "x"), (1, ["FOCUS_REFUSED:registry_unreadable"]))


# =============================================================================
# show
# =============================================================================

class ShowTests(FocusCase):

    def test_identity_from_raw_bytes(self):
        data = b"one\nbad \xff byte\nno final newline"
        rid = self.make_record(data)
        s = self.show(rid)
        self.assertEqual(s["CAPTURE"], f"{hashlib.sha256(data).hexdigest()}|bytes={len(data)}"
                                       f"|lines=3|present")
        self.assertEqual(s["HARVEST"], "uncertified")
        self.assertEqual(s["BADGE"], "unharvested")
        self.assertEqual(s["COVERAGE"], "0/3")
        self.assertEqual(s["REVIEWED"], "no")
        rec = self.record(rid)
        self.assertEqual(s["INSTANCE"], sfo.instance_token(rec))

    def test_harvest_shapes(self):
        data = b"plain output\n"
        rid = self.make_record(data)
        rp = self.receipt_path(rid)
        rp.write_text(sh.receipt_text(data, str(self.store())))
        self.assertEqual(self.show(rid)["HARVEST"], "certified|linked")
        rp.write_text("\n".join(sh.receipt_base(data, str(self.store()))) + "\n")
        s = self.show(rid)
        self.assertEqual((s["HARVEST"], s["BADGE"]), ("certified|unlinked", "unlinked"))
        rp.write_text(sh.receipt_text(data, "/elsewhere/.aitask-sitrep"))
        self.assertEqual(self.focus("show", rid), (1, [f"FOCUS_REFUSED:foreign_store:{rid}"]))

    def test_foreign_store_receipt_is_refused_even_when_stale(self):
        """Store ownership does not depend on the digest: a receipt naming
        another store is refused after the capture changed too."""
        data = b"plain output\n"
        rid = self.make_record(data)
        self.receipt_path(rid).write_text(sh.receipt_text(data, "/elsewhere/.aitask-sitrep"))
        want = (1, [f"FOCUS_REFUSED:foreign_store:{rid}"])
        self.assertEqual(self.focus("show", rid), want)
        self.rewrite_in_place(rid, b"other bytes\n")
        self.assertEqual(self.focus("show", rid), want)
        rec = self.record(rid)
        bound = ["--instance", sfo.instance_token(rec),
                 "--digest", hashlib.sha256(b"other bytes\n").hexdigest()]
        self.assertEqual(self.focus("read", rid, *bound), want)
        # The empty-capture path still never opens a leftover receipt.
        self.rewrite_in_place(rid, b"")
        s = self.show(rid)
        self.assertEqual((s["HARVEST"], s["CAPTURE"].split("|")[-1]), ("not_needed", "empty"))

    def test_link_lines(self):
        data = BANNER
        rid = self.make_record(data)
        self.harvest_ok(rid)
        s = self.show(rid)
        self.assertEqual(s["HARVEST"], "certified|linked")
        self.assertEqual(s["BADGE"], "triage_open")
        self.assertEqual(len(s["LINK"]), 1)
        self.assertRegex(s["LINK"][0], r"^triage\|c[0-9]+\|open$")


# =============================================================================
# read
# =============================================================================

class ReadTests(FocusCase):

    def test_chunks_are_contiguous_and_reversible(self):
        lines = [f"line {i} \\ \x1b[1m esc \r cr \xe9 é".encode("utf-8", "surrogateescape")
                 for i in range(1, 8)]
        lines[3] = b"invalid \xff\xfe bytes \xc3"
        data = b"\n".join(lines)  # no final newline
        rid = self.make_record(data)
        bound = self.bind(rid)
        chunks = self.read_all(rid, bound, "--max-lines", "3")
        self.assertEqual(len(chunks), 3)
        served = {}
        for out in chunks:
            for line in out[1:-1]:
                m = re.match(r"^L([0-9]+)\t(.*)$", line)
                served[int(m.group(1))] = sfo.unescape(m.group(2))
        self.assertEqual([served[i] for i in range(1, 8)], lines)
        self.assertEqual(self.show(rid)["COVERAGE"], "7/7")

    def test_empty_capture_single_eof_chunk(self):
        rid = self.make_record(b"")
        rc, out = self.focus("read", rid, *self.bind(rid))
        self.assertEqual((rc, out), (0, [f"CHUNK:{rid}|from=L0:0|of=0", f"CHUNK_END:{rid}|eof"]))

    def test_range_errors(self):
        rid = self.make_record(b"ab\ncd\n")
        bound = self.bind(rid)
        for frm in ("3", "1:2", "0"):
            rc, out = self.focus("read", rid, *bound, "--from", frm)
            self.assertEqual(rc, 2, frm)
            self.assertTrue(out[0].startswith(f"FOCUS_RANGE:{rid}|"), out)

    def test_offset_inside_a_character_is_a_range_error(self):
        rid = self.make_record("aé\n".encode())
        rc, out = self.focus("read", rid, *self.bind(rid), "--from", "1:2")
        self.assertEqual(rc, 2, out)

    def test_in_place_rewrite_is_stale(self):
        rid = self.make_record(b"before\n")
        bound = self.bind(rid)
        self.rewrite_in_place(rid, b"after!\n")
        self.assertEqual(self.focus("read", rid, *bound),
                         (3, [f"FOCUS_STALE:{rid}|digest_changed"]))

    def test_refreeze_is_instance_changed_standin_respawn_is_not(self):
        rid = self.make_record(b"x\n")
        bound = self.bind(rid)
        self.edit_record(rid, standin_pid=4321)
        rc, out = self.focus("read", rid, *bound)
        self.assertEqual(rc, 0, out)
        self.edit_record(rid, frozen_at="2030-01-01T00:00:00Z")
        self.assertEqual(self.focus("read", rid, *bound),
                         (3, [f"FOCUS_STALE:{rid}|instance_changed"]))

    def _read_into_closed_pipe(self, rid: str, bound: list) -> tuple:
        r, w = os.pipe()
        os.close(r)
        try:
            p = subprocess.run([str(SITREP), "focus", "read", rid, *bound,
                                "--root", str(self.repo)],
                               stdout=w, stderr=subprocess.PIPE, text=True,
                               env=self.env, timeout=60)
        finally:
            os.close(w)
        return p.returncode, p.stderr

    def test_undelivered_chunk_credits_no_coverage(self):
        rid = self.make_record(b"".join(b"line %d\n" % i for i in range(1, 2001)))
        self.harvest_ok(rid)
        bound = self.bind(rid)
        rc, err = self._read_into_closed_pipe(rid, bound)
        self.assertEqual(rc, 1, err)
        self.assertIn("chunk not delivered", err)
        self.assertEqual(self.show(rid)["COVERAGE"], "0/2000")
        rc, out = self.focus("complete", rid, *bound, "--items", "none")
        self.assertEqual(rc, 1)
        self.assertTrue(out[0].startswith(f"FOCUS_REFUSED:not_fully_read|missing=L1-L"), out)
        self.assertFalse(os.path.exists(str(self.cap(rid)) + sfo.MARKER_SUFFIX))
        # Control: the same read delivered credits it.
        self.read_all(rid, bound)
        self.assertEqual(self.show(rid)["COVERAGE"], "2000/2000")

    def test_undelivered_empty_eof_credits_nothing(self):
        rid = self.make_record(b"")
        bound = self.bind(rid)
        rc, err = self._read_into_closed_pipe(rid, bound)
        self.assertEqual(rc, 1, err)
        self.assertEqual(self.focus("complete", rid, *bound, "--items", "none"),
                         (1, ["FOCUS_REFUSED:not_fully_read|missing=eof"]))

    def test_ledger_unwritable_still_serves(self):
        if AS_ROOT:
            self.skipTest("root ignores directory permissions")
        rid = self.make_record(b"x\n")
        bound = self.bind(rid)
        d = self.cap(rid).parent
        d.chmod(0o500)
        try:
            rc, out = self.focus("read", rid, *bound)
        finally:
            d.chmod(0o700)
        self.assertEqual(rc, 0)
        self.assertEqual(out[1], "L1\tx")
        self.assertTrue(out[-1].startswith(f"FOCUS_WARN:{rid}|ledger_unwritable:"), out)
        self.assertEqual(self.show(rid)["COVERAGE"], "0/1")


class LongLineTests(FocusCase):
    """A finding inside a ~100 KB line, beyond the first chunk's cutoff."""

    FINDING = "FOLLOW-UP: tell ops to rotate the deploy key"

    def _long_line(self) -> bytes:
        unit = "abc\\def€ghi\x1bjk "  # ASCII, a backslash, a 3-byte char, ESC
        text = unit * 6000  # ~114 KB
        cut = 60000
        # Insert the finding at a character boundary near byte 60000.
        enc = text.encode()
        while (enc[cut] & 0xC0) == 0x80:
            cut += 1
        line = enc[:cut] + self.FINDING.encode() + enc[cut:]
        self.assertGreater(len(line), 95000)
        return line

    def test_segments_cover_the_line_and_gate_completion(self):
        long2 = self._long_line()
        data = b"short one\n" + long2 + b"\nthree\nfour\n"
        rid = self.make_record(data)
        self.harvest_ok(rid)
        bound = self.bind(rid)
        rc, first = self.focus("read", rid, *bound)
        self.assertEqual(rc, 0, first)
        self.assertEqual(first[1], "L1\tshort one")
        m = re.match(r"^L2@0-([0-9]+)/([0-9]+)\t", first[2])
        self.assertIsNotNone(m, first[2][:80])
        e, length = int(m.group(1)), int(m.group(2))
        self.assertEqual(length, len(long2))
        self.assertEqual(first[-1], f"CHUNK_END:{rid}|next=L2:{e}")
        self.assertNotIn(self.FINDING, "\n".join(first))
        self.assertLessEqual(sum(len(x.encode()) + 1 for x in first[1:-1]), 32768)
        # Completion is refused before the tail is read.
        rc, out = self.focus("complete", rid, *bound, "--items", "none")
        self.assertEqual((rc, out), (1, [f"FOCUS_REFUSED:not_fully_read|missing="
                                         f"L2@{e}-{length},L3-L4"]))
        self.assertEqual(self.show(rid)["COVERAGE"], "1/4")
        # A middle segment alone adds no whole-line coverage.
        rc, _ = self.focus("read", rid, *bound, "--from", f"2:{e}", "--max-bytes", "256")
        self.assertEqual(rc, 0)
        self.assertEqual(self.show(rid)["COVERAGE"], "1/4")
        # Follow next= to eof.
        chunks = [first] + self.read_all(rid, bound)[1:]
        segs = []
        for out in chunks:
            self.assertLessEqual(sum(len(x.encode()) + 1 for x in out[1:-1]), 32768)
            for line in out[1:-1]:
                sm = re.match(r"^L2@([0-9]+)-([0-9]+)/[0-9]+\t(.*)$", line)
                if sm:
                    s0, e0 = int(sm.group(1)), int(sm.group(2))
                    raw = sfo.unescape(sm.group(3))
                    self.assertEqual(raw, long2[s0:e0])
                    for b in (s0, e0):  # never inside a 3-byte character
                        self.assertTrue(b == len(long2) or (long2[b] & 0xC0) != 0x80)
                    segs.append((s0, e0, raw))
        self.assertEqual(b"".join(r for _s, _e, r in segs), long2)
        self.assertEqual([(s, e) for s, e, _ in segs][0][0], 0)
        tail = b"".join(r for s, _e, r in segs if s >= e)
        self.assertIn(self.FINDING.encode(), tail)
        rc, out = self.focus("complete", rid, *bound, "--items", "none")
        self.assertEqual(rc, 0, out)
        self.assertTrue(out[0].startswith(f"FOCUS_COMPLETE:{rid}|written|"))
        # Segment retain, its character-boundary rule, and the writer cap.
        s0 = long2.index("€".encode())
        rc, out = self.focus("retain", rid, *bound, "--lines", f"2@{s0 - 2}-{s0 + 5}")
        self.assertEqual(rc, 0, out)
        ptr = out[0].split("|")[1]
        kept = (self.store() / ptr.split("#")[0]).read_bytes()
        self.assertEqual(kept, long2[s0 - 2:s0 + 5])
        rc, out = self.focus("retain", rid, *bound, "--lines", f"2@{s0 + 1}-{s0 + 5}")
        self.assertEqual((rc, out), (1, ["FOCUS_REFUSED:not_utf8|L2"]))
        rc, out = self.focus("retain", rid, *bound, "--lines", "2-2")
        self.assertEqual(rc, 1)
        self.assertTrue(out[0].startswith("FOCUS_REFUSED:too_large|"), out)


# =============================================================================
# retain
# =============================================================================

class BoundaryUnitTests(unittest.TestCase):
    """The bounded boundary check agrees with a full forward walk, and
    rendering a chunk never walks past its budget."""

    @staticmethod
    def _walk(b: bytes) -> set:
        out, i = {0}, 0
        while i < len(b):
            i, _ = sfo.unit_at(b, i)
            out.add(i)
        return out

    def test_is_boundary_matches_the_walk(self):
        import random
        rnd = random.Random(2416)
        alphabet = [b"a", b"\\", b"\x1b", "é".encode(), "€".encode(), "😀".encode(),
                    b"\xe2\x82", b"\xf0\x9f", b"\xc0", b"\xff", b"\x80", b"\xed\xa0\x80",
                    b"\xf4\x90\x80\x80"]
        for _ in range(400):
            b = b"".join(rnd.choice(alphabet) for _ in range(rnd.randint(0, 24)))
            want = self._walk(b)
            got = {o for o in range(len(b) + 1) if sfo.is_boundary(b, o)}
            self.assertEqual(got, want, b)

    def test_pack_stops_at_the_budget(self):
        line = b"x" * 1_000_000
        calls = []
        real = sfo.unit_at

        def counting(b, i):
            calls.append(i)
            return real(b, i)

        with mock.patch.object(sfo, "unit_at", counting):
            ch = sfo.serve_chunk([line], 1, 500_000, 300, 4096)
        self.assertLess(len(calls), 5000)
        self.assertEqual(len(ch.segments), 1)
        with mock.patch.object(sfo, "unit_at", counting):
            calls.clear()
            ch = sfo.serve_chunk([b"short", line], 1, 0, 300, 4096)
        self.assertLess(len(calls), 10000)
        self.assertEqual(ch.whole, [1])


class RetainTests(FocusCase):

    def setUp(self):
        super().setUp()
        self.data = b"".join(f"line {i}\n".encode() for i in range(1, 11))
        self.rid = self.make_record(self.data)
        self.bound = self.bind(self.rid)

    def test_lines_map_to_the_retained_file(self):
        rc, out = self.focus("retain", self.rid, *self.bound, "--lines", "3-6")
        self.assertEqual(rc, 0, out)
        m = re.match(rf"^FOCUS_RETAINED:{self.rid}\|(sources/([0-9a-f]{{16}})\.txt#L1-L4)"
                     r"\|capture=L3-L6$", out[0])
        self.assertIsNotNone(m, out)
        kept = (self.store() / "sources" / f"{m.group(2)}.txt").read_bytes()
        self.assertEqual(kept.split(b"\n")[:4], self.data.split(b"\n")[2:6])
        # A retry is the same pointer (writer dedup).
        self.assertEqual(self.focus("retain", self.rid, *self.bound, "--lines", "3-6")[1], out)
        # A narrowed pointer into it passes the writer.
        p = self.add_item("check it", f"sources/{m.group(2)}.txt#L2-L3")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)

    def test_refusals(self):
        rid = self.make_record(b"ok\nbad \xff\nnul \x00 here\n\n" + b"x" * 70000 + b"\n",
                               window="agent-pick-9", task="9")
        b = self.bind(rid)
        self.assertEqual(self.focus("retain", rid, *b, "--lines", "2"),
                         (1, ["FOCUS_REFUSED:not_utf8|L2"]))
        self.assertEqual(self.focus("retain", rid, *b, "--lines", "3"),
                         (1, ["FOCUS_REFUSED:nul|L3"]))
        self.assertEqual(self.focus("retain", rid, *b, "--lines", "1@1-1"),
                         (1, ["FOCUS_REFUSED:empty_passage"]))
        rc, out = self.focus("retain", rid, *b, "--lines", "5")
        self.assertEqual(rc, 1)
        self.assertTrue(out[0].startswith("FOCUS_REFUSED:too_large|70001|65536"), out)
        self.assertEqual(self.focus("retain", rid, *b, "--lines", "9")[0], 2)

    def test_unignored_store_is_refused(self):
        repo = self.new_repo("bare", ignore=False)
        rid = self.make_record(b"a\n", root=repo, task="11")
        s = self.show(rid, root=repo)
        rc, out = self.focus("retain", rid, "--instance", s["INSTANCE"], "--digest",
                             s["CAPTURE"].split("|")[0], "--lines", "1", root=repo)
        self.assertEqual((rc, out), (1, ["FOCUS_REFUSED:store_not_ignored"]))

    def test_unusable_store_is_exit_4_without_pointer(self):
        self.store().mkdir()
        (self.store() / "sources").write_text("a file where the directory belongs\n")
        rc, out = self.focus("retain", self.rid, *self.bound, "--lines", "1")
        self.assertEqual(rc, 4, out)
        self.assertTrue(out[0].startswith(f"FOCUS_FAILED:{self.rid}|writer:store_unusable"), out)


# =============================================================================
# harvest
# =============================================================================

class HarvestTests(FocusCase):

    def test_runs_then_already(self):
        rid = self.make_record(BANNER)
        rc, out = self.focus("harvest", rid, *self.bind(rid))
        self.assertEqual(rc, 0, out)
        self.assertTrue(any(x.startswith(f"HARVESTED:{rid}|") for x in out), out)
        self.assertEqual(out[-1], f"FOCUS_HARVEST:{rid}|ran")
        self.assertEqual(self.show(rid)["HARVEST"], "certified|linked")
        self.assertEqual(self.record(rid).op_nonce, "")
        before = self.receipt_path(rid).stat().st_mtime_ns
        self.assertEqual(self.focus("harvest", rid, *self.bind(rid)),
                         (0, [f"FOCUS_HARVEST:{rid}|already"]))
        self.assertEqual(self.receipt_path(rid).stat().st_mtime_ns, before)

    def test_backfill_of_a_legacy_receipt(self):
        rid = self.make_record(BANNER)
        self.harvest_ok(rid)
        todo = self.todo_bytes()
        self.receipt_path(rid).write_text(
            "\n".join(sh.receipt_base(BANNER, str(self.store()))) + "\n")
        rc, out = self.focus("harvest", rid, *self.bind(rid))
        self.assertEqual(rc, 0, out)
        self.assertEqual(out[-1], f"FOCUS_HARVEST:{rid}|backfilled")
        self.assertIn("links=1", self.receipt_path(rid).read_text())
        self.assertEqual(self.todo_bytes(), todo)

    def test_failure_still_releases_the_lease(self):
        rid = self.make_record(BANNER)
        rc, out = self.focus("harvest", rid, *self.bind(rid),
                             env=self.with_env(AITASK_SITREP_HARVEST_FAULT="receipt"))
        self.assertEqual(rc, 1, out)
        self.assertEqual(out[-1], f"FOCUS_FAILED:{rid}|harvest:fault:receipt")
        self.assertEqual(self.record(rid).op_nonce, "")

    def test_held_lease_is_busy(self):
        rid = self.make_record(BANNER)
        bound = self.bind(rid)
        sleeper = self.popen(["sleep", "60"])
        self.sess("lease-take", rid, "--owner-pid", str(sleeper.pid))
        # resolve() refuses the unsettled record before any lease attempt.
        rc, out = self.focus("harvest", rid, *bound)
        self.assertEqual((rc, out), (1, [f"FOCUS_REFUSED:in_flight:{rid}:leased"]))

    def test_busy_when_lease_taken_between_check_and_claim(self):
        rid = self.make_record(BANNER)
        sleeper = self.popen(["sleep", "60"])
        real = sfo._sessions

        def racing(*argv):
            if argv[0] == "lease-take":
                self.sess("lease-take", rid, "--owner-pid", str(sleeper.pid))
            return real(*argv)
        s = self.show(rid)
        args = sfo.build_parser().parse_args(
            ["harvest", rid, "--instance", s["INSTANCE"], "--digest",
             s["CAPTURE"].split("|")[0], "--root", str(self.repo)])
        with mock.patch.object(sfo, "_sessions", racing), \
                mock.patch.dict(os.environ, self.env, clear=True):
            with self.assertRaises(sfo.Refused) as cm:
                sfo.cmd_harvest(args, str(self.repo), str(self.store()))
        self.assertEqual(str(cm.exception), f"busy:{rid}")

    def test_empty_capture_runs_nothing(self):
        rid = self.make_record(b"")
        self.assertEqual(self.focus("harvest", rid, *self.bind(rid)),
                         (0, [f"FOCUS_HARVEST:{rid}|nothing_to_harvest"]))
        self.assertFalse(self.receipt_path(rid).exists())


class HarvestBindingTests(FocusCase):
    """The harvest is bound to the requested instance and digest through its
    writes: the wrapper pause sits after plan, before apply reads anything."""

    def _paused(self, rid, *, flags=True):
        fifo = self.fifo("pause")
        env = self.with_env(AITASK_SITREP_HARVEST_PAUSE_FIFO=str(fifo))
        if flags:
            p = self.focus_bg("harvest", rid, *self.bind(rid), env=env)
        else:
            p = self.popen([HV, "record", rid], env=env)
        self.wait_reached(fifo)
        return p, fifo

    def test_switch_at_the_pause_writes_nothing(self):
        rid = self.make_record(BANNER)
        p, fifo = self._paused(rid)
        self.assertTrue(self.record(rid).op_nonce)
        holder = self.popen(["sleep", "60"])
        rc, out = self.sess("restore-begin", rid, "--owner-pid", str(holder.pid),
                            "--mode", "resume", check=False)
        self.assertEqual(rc, 8, out)
        self.assertIn("LEASE_HELD", out)
        rc, out = self.sess("lease-take", rid, "--owner-pid", str(holder.pid), check=False)
        self.assertEqual(rc, 8, out)
        self.assertEqual(self.record(rid).state, "frozen")
        todo = self.todo_bytes()
        sources = self.sources()
        self.rewrite_in_place(rid, REPLACEMENT)
        self.release(fifo)
        out, _err = p.communicate(timeout=120)
        self.assertEqual(p.returncode, 3, out)
        self.assertIn(f"HARVEST_FAILED:{rid}|capture_changed", out)
        self.assertIn(f"FOCUS_STALE:{rid}|capture_changed", out)
        self.assertEqual(self.todo_bytes(), todo)
        self.assertEqual(self.sources(), sources)
        self.assertFalse(agent_sessions.capture_harvested(self.record(rid)))
        self.assertEqual(self.record(rid).op_nonce, "")

    def test_control_no_switch(self):
        rid = self.make_record(BANNER)
        p, fifo = self._paused(rid)
        self.release(fifo)
        out, _ = p.communicate(timeout=120)
        self.assertEqual(p.returncode, 0, out)
        self.assertIn(f"HARVESTED:{rid}|", out)
        self.assertEqual(self.show(rid)["HARVEST"], "certified|linked")

    def test_pre_fix_control_without_flags_harvests_the_replacement(self):
        rid = self.make_record(BANNER)
        p, fifo = self._paused(rid, flags=False)
        self.rewrite_in_place(rid, REPLACEMENT)
        self.release(fifo)
        out, _ = p.communicate(timeout=120)
        self.assertEqual(p.returncode, 0, out)
        self.assertIn(f"HARVESTED:{rid}|added=", out)
        self.assertIn(b"t77", self.todo_bytes())
        self.assertTrue(agent_sessions.capture_harvested(self.record(rid)))

    def test_lease_lost_before_apply(self):
        rid = self.make_record(BANNER)
        p, fifo = self._paused(rid)
        self.sess("lease-release", rid, "--nonce", self.record(rid).op_nonce)
        self.release(fifo)
        out, _ = p.communicate(timeout=120)
        self.assertEqual(p.returncode, 3, out)
        self.assertIn(f"HARVEST_FAILED:{rid}|lease_lost", out)
        self.assertIsNone(self.todo_bytes())
        self.assertFalse(self.receipt_path(rid).exists())

    def test_unit_store_guard_runs_before_every_writer_launch(self):
        calls = []

        def guard():
            calls.append(1)
            raise sh.GuardFailure("lease_lost")
        store = sh.Store(str(self.repo), str(self.store()), guard=guard)
        with mock.patch.object(sh.subprocess, "run") as run:
            for call in (lambda: store.retain(b"x\n"),
                         lambda: store.run(["list"])):
                with self.assertRaises(sh.GuardFailure):
                    call()
        run.assert_not_called()
        self.assertEqual(len(calls), 2)
        # Without a guard (every default caller), the writer is launched.
        with mock.patch.object(sh.subprocess, "run") as run:
            run.return_value = subprocess.CompletedProcess([], 0, b"", b"")
            sh.Store(str(self.repo), str(self.store())).run(["list"])
        run.assert_called_once()

    def test_unit_receipt_guard_after_writes(self):
        """A lease lost after the last writer call still withholds the receipt."""
        rid = self.make_record(b"plain output, no banner\n")
        leased = {"id": rid, "state": "frozen", "op_nonce": "0badc0de",
                  "op_owner_pid": os.getpid(), "capture_txt": str(self.cap(rid)),
                  "root": str(self.repo), "window": "agent-pick-1", "task_id": "42"}
        seq = [leased, dict(leased, op_nonce="")]

        def load(_rid):
            return seq.pop(0) if len(seq) > 1 else seq[0]
        self.store().mkdir()
        args = sh.build_parser().parse_args(
            ["apply", "record", rid, "--expect-sha256",
             hashlib.sha256(b"plain output, no banner\n").hexdigest(),
             "--expect-lease", "0badc0de", "--root-canonical", str(self.repo)])
        with mock.patch.object(sh, "load_record", load), \
                mock.patch.object(sh.Store, "load", lambda self_: None), \
                mock.patch.dict(os.environ, self.env, clear=True):
            rc = sh.cmd_apply(args)
        self.assertEqual(rc, 1)
        self.assertFalse(self.receipt_path(rid).exists())


class HarvestTimeoutTests(FocusCase):
    """A timeout kills the WHOLE harvest group before the lease is released."""

    def _env(self, fifo, **kw):
        return self.with_env(AITASK_SITREP_HARVEST_APPLY_PAUSE_FIFO=str(fifo),
                             AIT_BOUNDED_RUN_GRACE="2", **kw)

    #: The REAL harvest timeout, whose clock starts when harvest starts, so
    #: it must leave room for the worker to reach the `apply:validated`
    #: checkpoint first. 2 s was measured to be missed under the parallel
    #: suite's load. The worker then parks on the fifo until the timeout, so
    #: the test costs about this plus the 2 s grace.
    REAL_TIMEOUT_S = 10

    def test_timeout_kills_the_worker_before_release(self):
        rid = self.make_record(BANNER)
        fifo = self.fifo("apply")
        bound = self.bind(rid)
        p = self.focus_bg("harvest", rid, *bound,
                          env=self._env(fifo, AITASK_SITREP_HARVEST_TIMEOUT=str(
                              self.REAL_TIMEOUT_S)))
        try:
            reached = self.wait_reached(fifo, timeout=self.REAL_TIMEOUT_S + 30)
        except AssertionError:
            self.fail("premise: the worker never reached apply:validated; the "
                      f"real {self.REAL_TIMEOUT_S}s timeout probably fired first")
        worker = int(reached.split()[1])
        self.procs.append(worker)
        out, _ = p.communicate(timeout=120)
        self.assertEqual(p.returncode, 1, out)
        self.assertIn(
            f"FOCUS_FAILED:{rid}|harvest_timeout:{self.REAL_TIMEOUT_S}s", out)
        self.assertFalse(pid_alive(worker))
        self.assertEqual(self.record(rid).op_nonce, "")
        self.assert_no_reader(fifo)
        self.assertIsNone(self.todo_bytes())
        self.assertEqual(self.sources(), set())
        self.assertFalse(self.receipt_path(rid).exists())

    def _naive(self, rid, fifo, flags: bool):
        holder = self.popen(["sleep", "120"])
        _, line = self.sess("lease-take", rid, "--owner-pid", str(holder.pid))
        nonce = line.rsplit("|", 1)[1]
        cmd = [str(HV), "record", rid]
        if flags:
            cmd += ["--expect-sha256", hashlib.sha256(BANNER).hexdigest(),
                    "--expect-lease", nonce]
        # A naive runner: what `subprocess.run(cmd, capture_output=True,
        # timeout=…)` does on expiry, which is to kill ONLY the bash leader.
        # Done by hand once the worker is parked at `apply:validated`, not after
        # a fixed timeout: a fixed 2 s raced the worker's start under the
        # parallel suite's load, killing the leader before any worker existed,
        # so the orphan this control is about was never created.
        #
        # The leader's pipes stay open until the orphan is gone, although
        # `subprocess.run` would close them. The orphan inherits them, so after
        # a close its first output fails: under PYTHONUNBUFFERED, which the
        # suite runner exports, its first `print` raises BrokenPipeError after
        # the todo write and before the receipt. Buffered, the failure waits
        # until exit, after the receipt. Holding them keeps this control about
        # what the orphan writes, not about pipe buffering.
        leader = self.popen(cmd, env=self._env(fifo))
        worker = int(self.wait_reached(fifo).split()[1])
        self.procs.append(worker)
        self.assertIsNone(leader.poll(), "premise: the leader waits on the worker")
        leader.kill()
        leader.wait()
        self.assertTrue(pid_alive(worker))
        self.sess("lease-release", rid, "--nonce", nonce)
        holder.kill()
        holder.wait()
        self.release(fifo)
        deadline = time.monotonic() + 60
        while pid_alive(worker) and time.monotonic() < deadline:
            time.sleep(0.1)
        self.assertFalse(pid_alive(worker))
        leader.stdout.close()
        leader.stderr.close()

    def test_pre_fix_control_naive_runner_orphan_writes(self):
        rid = self.make_record(BANNER)
        fifo = self.fifo("apply")
        self._naive(rid, fifo, flags=False)
        self.assertIn(b"t42", self.todo_bytes() or b"")
        self.assertTrue(self.receipt_path(rid).exists())

    def test_guard_only_control_orphan_stops(self):
        rid = self.make_record(BANNER)
        fifo = self.fifo("apply")
        self._naive(rid, fifo, flags=True)
        self.assertIsNone(self.todo_bytes())
        self.assertFalse(self.receipt_path(rid).exists())


class CancellationTests(FocusCase):
    """Termination after apply validation: restore stays excluded while a
    TERM-ignoring writer can still run; the lease goes only after the group."""

    def _cancel(self, sig):
        rid = self.make_record(BANNER)
        fifo = self.fifo("apply")
        env = self.with_env(AITASK_SITREP_HARVEST_APPLY_PAUSE_FIFO=str(fifo),
                            AITASK_SITREP_HARVEST_APPLY_PAUSE_IGNORE_TERM="1",
                            AIT_BOUNDED_RUN_GRACE="4")
        p = self.focus_bg("harvest", rid, *self.bind(rid), env=env)
        worker = int(self.wait_reached(fifo).split()[1])
        self.procs.append(worker)
        focus_pid = self.record(rid).op_owner_pid
        os.kill(focus_pid, sig)
        time.sleep(1.0)
        # Within the group's TERM grace: the writer lives, so does the owner.
        self.assertTrue(pid_alive(worker))
        self.assertTrue(pid_alive(focus_pid))
        rec = self.record(rid)
        self.assertTrue(rec.op_nonce)
        self.assertEqual(rec.op_owner_pid, focus_pid)
        holder = self.popen(["sleep", "60"])
        rc, out = self.sess("restore-begin", rid, "--owner-pid", str(holder.pid),
                            "--mode", "resume", check=False)
        self.assertEqual(rc, 8, out)
        p.communicate(timeout=120)
        self.assertFalse(pid_alive(worker))
        self.assertEqual(self.record(rid).op_nonce, "")
        self.assertEqual(self.record(rid).state, "frozen")
        self.assert_no_reader(fifo)
        self.assertIsNone(self.todo_bytes())
        self.assertFalse(self.receipt_path(rid).exists())
        return p.returncode

    def test_sigterm(self):
        self.assertEqual(self._cancel(signal.SIGTERM), -signal.SIGTERM)

    def test_sighup(self):
        self.assertEqual(self._cancel(signal.SIGHUP), -signal.SIGHUP)

    def test_sigint(self):
        self.assertEqual(self._cancel(signal.SIGINT), -signal.SIGINT)

    def test_coordinator_sigkill_subsequent_writes_stop(self):
        rid = self.make_record(BANNER)
        fifo = self.fifo("apply")
        env = self.with_env(AITASK_SITREP_HARVEST_APPLY_PAUSE_FIFO=str(fifo))
        p = self.focus_bg("harvest", rid, *self.bind(rid), env=env)
        worker = int(self.wait_reached(fifo).split()[1])
        self.procs.append(worker)
        focus_pid = self.record(rid).op_owner_pid
        os.kill(focus_pid, signal.SIGKILL)
        p.communicate(timeout=60)
        self.assertTrue(pid_alive(worker))
        self.release(fifo)
        deadline = time.monotonic() + 60
        while pid_alive(worker) and time.monotonic() < deadline:
            time.sleep(0.1)
        self.assertIsNone(self.todo_bytes())
        self.assertFalse(self.receipt_path(rid).exists())
        # The leftover lease is stale (owner dead) once the grace elapses.
        env = self.with_env(AITASKS_TEST_MODE="1", AITASKS_STALE_OP_GRACE="1")
        time.sleep(1.2)
        p2 = subprocess.run([str(SESS), "lease-take", rid, "--owner-pid", str(os.getpid())],
                            capture_output=True, text=True, env=env)
        self.assertEqual(p2.returncode, 0, p2.stdout + p2.stderr)

    def test_unit_unconfirmed_group_warns_then_releases(self):
        with mock.patch.object(sfo.os, "killpg", lambda pgid, sig: None):
            self.assertFalse(sfo._probe_group_gone(12345, settle=0.3))
        calls = []

        def gone_second(pgid, sig):
            calls.append(1)
            if len(calls) >= 2:
                raise ProcessLookupError
        with mock.patch.object(sfo.os, "killpg", gone_second):
            self.assertTrue(sfo._probe_group_gone(12345, settle=0.3))
        # End to end through cmd_harvest: the warning is printed and the lease
        # IS released (no extended wait).
        rid = self.make_record(BANNER)
        s = self.show(rid)
        args = sfo.build_parser().parse_args(
            ["harvest", rid, "--instance", s["INSTANCE"], "--digest",
             s["CAPTURE"].split("|")[0], "--root", str(self.repo)])
        with mock.patch.object(sfo, "GROUP_PROBE_SETTLE", 0.3), \
                mock.patch.object(sfo.os, "killpg", lambda pgid, sig: None), \
                mock.patch.dict(os.environ, self.env, clear=True), \
                mock.patch("sys.stdout") as out:
            sfo.cmd_harvest(args, str(self.repo), str(self.store()))
        printed = "".join(c.args[0] for c in out.write.call_args_list)
        self.assertIn(f"FOCUS_WARN:{rid}|harvest_group_unconfirmed", printed)
        self.assertEqual(self.record(rid).op_nonce, "")


# =============================================================================
# complete
# =============================================================================

class CompleteTests(FocusCase):

    def setUp(self):
        super().setUp()
        self.data = b"a\nb\nc\n"
        self.rid = self.make_record(self.data)

    def test_sequence(self):
        b = self.bind(self.rid)
        self.assertEqual(self.focus("complete", self.rid, *b, "--items", "none"),
                         (1, ["FOCUS_REFUSED:not_harvested"]))
        self.harvest_ok(self.rid)
        rc, _ = self.focus("read", self.rid, *b, "--max-lines", "1")
        self.assertEqual(self.focus("complete", self.rid, *b, "--items", "none"),
                         (1, ["FOCUS_REFUSED:not_fully_read|missing=L2-L3"]))
        self.read_all(self.rid, b)
        self.assertEqual(self.focus("complete", self.rid, *b, "--items", "c99"),
                         (1, ["FOCUS_REFUSED:unknown_item:c99"]))
        rc, out = self.focus("complete", self.rid, *b, "--items", "none")
        self.assertEqual(rc, 0, out)
        self.assertRegex(out[0], rf"^FOCUS_COMPLETE:{self.rid}\|written\|")
        rc, out2 = self.focus("complete", self.rid, *b, "--items", "none")
        self.assertEqual(out2[0].replace("exists", "written"), out[0])
        s = self.show(self.rid)
        self.assertTrue(s["REVIEWED"].startswith("done|"))
        self.assertTrue(s["REVIEWED"].endswith("|items=none"))
        # Re-freeze with changed bytes: stale, and a fresh full read is needed.
        self.rewrite_in_place(self.rid, b"a\nb\nc\nd\n")
        self.edit_record(self.rid, frozen_at="2030-01-01T00:00:00Z")
        s = self.show(self.rid)
        self.assertEqual(s["REVIEWED"], "stale|digest")
        self.assertEqual(s["COVERAGE"], "0/4")

    def test_marker_unwritable(self):
        if AS_ROOT:
            self.skipTest("root ignores directory permissions")
        b = self.bind(self.rid)
        self.harvest_ok(self.rid)
        self.read_all(self.rid, b)
        d = self.cap(self.rid).parent
        d.chmod(0o500)
        try:
            rc, out = self.focus("complete", self.rid, *b, "--items", "none")
        finally:
            d.chmod(0o700)
        self.assertEqual(rc, 1)
        self.assertTrue(out[0].startswith(f"FOCUS_FAILED:{self.rid}|marker_unwritable:"))
        self.assertFalse(Path(str(self.cap(self.rid)) + ".reviewed").exists())


# =============================================================================
# capture kinds
# =============================================================================

class CaptureKindTests(FocusCase):

    def _empty_flow(self, rid):
        s = self.show(rid)
        self.assertTrue(s["CAPTURE"].endswith("|bytes=0|lines=0|empty"))
        self.assertEqual((s["HARVEST"], s["BADGE"]), ("not_needed", "nothing"))
        b = self.bind(rid)
        self.assertEqual(self.focus("complete", rid, *b, "--items", "none"),
                         (1, ["FOCUS_REFUSED:not_fully_read|missing=eof"]))
        self.assertEqual(self.focus("harvest", rid, *b),
                         (0, [f"FOCUS_HARVEST:{rid}|nothing_to_harvest"]))
        rc, out = self.focus("read", rid, *b)
        self.assertEqual(out[-1], f"CHUNK_END:{rid}|eof")
        self.assertEqual(self.show(rid)["COVERAGE"], "0/0|eof")
        rc, out = self.focus("complete", rid, *b, "--items", "none")
        self.assertEqual(rc, 0, out)
        self.assertTrue(self.show(rid)["REVIEWED"].startswith("done|"))

    def test_empty_without_receipt(self):
        rid = self.make_record(b"")
        self._empty_flow(rid)
        self.assertFalse(self.receipt_path(rid).exists())

    def test_empty_control_real_harvester_writes_no_receipt(self):
        rid = self.make_record(b"")
        rc, out = self.run_cmd([HV, "record", rid])
        self.assertEqual((rc, out), (0, [f"HARVEST_NONE:{rid}|no_capture"]))
        self.assertFalse(self.receipt_path(rid).exists())

    def test_missing(self):
        rid = self.make_record(b"x\n")
        bound = self.bind(rid)
        self.cap(rid).unlink()
        s = self.show(rid)
        self.assertEqual(s["CAPTURE"], "-|bytes=0|lines=0|missing")
        for verb, extra in (("read", []), ("retain", ["--lines", "1"]), ("harvest", []),
                            ("complete", ["--items", "none"])):
            self.assertEqual(self.focus(verb, rid, *bound, *extra),
                             (1, [f"FOCUS_REFUSED:capture_missing:{rid}"]), verb)
        rid2 = self.make_record(b"y\n", window="agent-pick-2", task="43", capture=False)
        self.assertEqual(self.show(rid2)["CAPTURE"], "-|bytes=0|lines=0|missing")

    def test_unreadable(self):
        if AS_ROOT:
            self.skipTest("root reads mode-000 files")
        rid = self.make_record(b"x\n")
        self.cap(rid).chmod(0)
        self.assertEqual(self.focus("show", rid),
                         (1, [f"FOCUS_REFUSED:capture_unreadable:{rid}"]))

    def test_empty_with_unusable_leftover_receipt(self):
        cases = [("dir", lambda p: p.mkdir()), ("nonutf8", lambda p: p.write_bytes(b"\xff\xfe"))]
        if not AS_ROOT:
            cases.append(("mode000", lambda p: (p.write_text("sha256=x\n"), p.chmod(0))))
        for i, (name, make) in enumerate(cases):
            with self.subTest(name):
                rid = self.make_record(b"", window=f"agent-pick-{i + 10}", task=f"6{i}")
                rp = self.receipt_path(rid)
                make(rp)
                before = (rp.is_dir(), rp.stat().st_mode,
                          None if rp.is_dir() or name == "mode000" else rp.read_bytes())
                self._empty_flow(rid)
                after = (rp.is_dir(), rp.stat().st_mode,
                         None if rp.is_dir() or name == "mode000" else rp.read_bytes())
                self.assertEqual(before, after)

    def test_present_with_unusable_receipt(self):
        rid = self.make_record(b"x\n")
        self.receipt_path(rid).mkdir()
        s = self.show(rid)
        self.assertEqual((s["HARVEST"], s["BADGE"]),
                         ("receipt_unreadable", "unknown|receipt_unreadable"))
        b = self.bind(rid)
        self.read_all(rid, b)
        self.assertEqual(self.focus("complete", rid, *b, "--items", "none"),
                         (1, ["FOCUS_REFUSED:not_harvested"]))

    def test_empty_then_filled(self):
        rid = self.make_record(b"")
        self._empty_flow(rid)
        self.rewrite_in_place(rid, b"now there is text\n")
        s = self.show(rid)
        self.assertEqual((s["REVIEWED"], s["HARVEST"]), ("stale|digest", "uncertified"))


# =============================================================================
# post-phase mitigations
# =============================================================================

class GateParityTests(FocusCase):
    """The ledger and marker change no gate: the drop verdict, the badge and
    the harvester's receipt_state are equal with and without them."""

    def triple(self, rid):
        rec = self.record(rid)
        st_ = fs.FrozenSitrepTracker().states([rid])[rid]
        data = self.cap(rid).read_bytes()
        return (agent_sessions.capture_harvested(rec),
                (st_.state, st_.triage, st_.review, st_.safe),
                sh.receipt_state(str(self.cap(rid)), data, str(self.store())))

    def _review(self, rid):
        b = self.bind(rid)
        self.read_all(rid, b)
        rc, out = self.focus("complete", rid, *b, "--items", "none")
        self.assertEqual(rc, 0, out)

    def test_certified_shapes(self):
        # Linked with an open triage item.
        rid = self.make_record(BANNER)
        self.harvest_ok(rid)
        before = self.triple(rid)
        self.assertEqual(before[1][0], "triage_open")
        self._review(rid)
        self.assertEqual(self.triple(rid), before)
        # A legacy base receipt (unlinked).
        rid2 = self.make_record(b"legacy output\n", window="agent-pick-2", task="43")
        self.receipt_path(rid2).write_text(
            "\n".join(sh.receipt_base(b"legacy output\n", str(self.store()))) + "\n")
        before = self.triple(rid2)
        self.assertEqual(before[1][0], "unlinked")
        self._review(rid2)
        self.assertEqual(self.triple(rid2), before)

    def test_pending_review_shape(self):
        rid = self.make_record((FIX / "truncated_banner.txt").read_bytes())
        self.harvest_ok(rid)
        before = self.triple(rid)
        self.assertEqual(before[1][0], "review_pending")
        self._review(rid)
        self.assertEqual(self.triple(rid), before)

    def test_no_receipt_shape_with_and_without_marker(self):
        rid = self.make_record(b"text to protect\n")
        self.harvest_ok(rid)
        self.assertTrue(agent_sessions.capture_harvested(self.record(rid)))  # control
        self._review(rid)
        self.receipt_path(rid).unlink()
        self.assertFalse(agent_sessions.capture_harvested(self.record(rid)))  # control
        with_marker = self.triple(rid)
        for suffix in (sfo.LEDGER_SUFFIX, sfo.MARKER_SUFFIX):
            Path(str(self.cap(rid)) + suffix).unlink()
        self.assertEqual(self.triple(rid), with_marker)
        self.assertEqual(with_marker[1][0], "unharvested")


class ContractE2ETests(FocusCase):
    """The full `>a` sequence through the real CLI, then an idempotent rerun."""

    def test_full_sequence(self):
        lines = [f"working on step {i}: {'x' * (i % 70)}".encode() for i in range(1, 901)]
        lines[450] = b"odd byte \xfe in the middle"
        data = b"\n".join(lines)  # banner-less, no final newline
        rid = self.make_record(data, window="agent-pick-3", task="3")
        allowed = re.compile(
            r"^(FOCUS_RECORD|INSTANCE|CAPTURE|HARVEST|BADGE|LINK|COVERAGE|NOTED|REVIEWED|"
            r"CHUNK|CHUNK_END|L[0-9]+|FOCUS_HARVEST|FOCUS_RETAINED|FOCUS_COMPLETE|"
            r"HARVESTED|HARVEST_NONE|HARVEST_ITEM|HARVEST_WARN)[:\t@]")

        def check(out):
            for line in out:
                self.assertRegex(line, allowed)

        for run in (1, 2):
            rc, out = self.focus("show", "t3")
            check(out)
            s = parse_show(out)
            if run == 1:
                self.assertEqual((s["HARVEST"], s["COVERAGE"]), ("uncertified", "0/900"))
            b = ["--instance", s["INSTANCE"], "--digest", s["CAPTURE"].split("|")[0]]
            rc, out = self.focus("harvest", rid, *b)
            check(out)
            self.assertEqual(out[-1], f"FOCUS_HARVEST:{rid}|{'ran' if run == 1 else 'already'}")
            self.assertEqual(self.show(rid)["HARVEST"], "certified|linked")
            for chunk in self.read_all(rid, b, "--max-lines", "250"):
                check(chunk)
            rc, out = self.focus("retain", rid, *b, "--lines", "400-405")
            check(out)
            ptr = out[0].split("|")[1]
            if run == 1:
                p = self.add_item("follow up step 400", ptr)
                self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
                cid = re.search(r"c([0-9]+)", p.stdout).group(0)
            rc, out = self.focus("complete", rid, *b, "--items", cid)
            check(out)
            self.assertEqual(rc, 0, out)
            self.assertIn("|written|" if run == 1 else "|exists|", out[0])
            s = self.show(rid)
            self.assertTrue(s["REVIEWED"].endswith(f"|items={cid}"))


# =============================================================================
# the findings list: note / notes / locate (t2520_1)
# =============================================================================

def cursor_of(chunk: list) -> str:
    """The cursor a chunk ends at: `L<n>:<off>` or `eof`."""
    end = [x for x in chunk if x.startswith("CHUNK_END:")][-1]
    return "eof" if end.endswith("|eof") else end.split("next=", 1)[1]


def walk_page(out: list, rid: str, cursor: int, of: int) -> tuple:
    """The reader's rule for ONE page: ``(rows, next number | None)``, or
    ValueError when the page cannot be proven whole."""
    if len(out) < 2 or out[0] != f"FINDINGS_PAGE:{rid}|from={cursor}|of={of}":
        raise ValueError("header")
    m = re.match(rf"^FINDINGS_END:{rid}\|rows=([0-9]+)\|(?:next=([0-9]+)|eof)$", out[-1])
    if not m:
        raise ValueError("footer")
    rows = out[1:-1]
    for k, row in enumerate(rows, cursor):
        if not row.startswith(f"FINDING:{k}|"):
            raise ValueError("numbering")
    if int(m.group(1)) != len(rows):
        raise ValueError("rows")
    after = cursor + len(rows)
    if (int(m.group(2)) if m.group(2) else of + 1) != after:
        raise ValueError("next")
    return rows, (after if m.group(2) else None)


class NotesCase(FocusCase):

    def ifocus(self, verb: str, *args) -> tuple:
        """The same entry point in process, for the many-case tables."""
        buf = io.StringIO()
        with mock.patch.dict(os.environ, self.env, clear=True), \
                contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
            try:
                rc = sfo.main([verb, *map(str, args), "--root", str(self.repo)])
            except SystemExit as e:
                rc = e.code
        return rc, [x for x in buf.getvalue().split("\n") if x]

    def note_args(self, rid, bound, after, through, findings=()) -> list:
        fd, path = tempfile.mkstemp(dir=self.tmp, prefix="findings.")
        with os.fdopen(fd, "wb") as fh:
            for x in findings:
                fh.write((x if isinstance(x, bytes) else x.encode()) + b"\n")
        return [rid, *bound, "--after", after, "--through", through, "--findings-file", path]

    def note(self, rid, bound, after, through, findings=()) -> tuple:
        return self.ifocus("note", *self.note_args(rid, bound, after, through, findings))

    def note_ok(self, rid, bound, after, through, findings=()) -> list:
        rc, out = self.note(rid, bound, after, through, findings)
        self.assertEqual(rc, 0, out)
        self.assertTrue(out[-1].startswith(f"FOCUS_NOTED:{rid}|through={through}|"), out)
        return out

    def meta(self, rid, bound) -> dict:
        rc, out = self.ifocus("notes", rid, *bound)
        self.assertEqual(rc, 0, out)
        d = {"discarded": None}
        if out[0].startswith("FINDINGS_DISCARDED:"):
            d["discarded"] = out.pop(0).split("|")[1]
        self.assertEqual(len(out), 1, out)
        head, *fields = out[0].split("|")
        self.assertEqual(head, f"FINDINGS:{rid}")
        d.update(f.split("=", 1) for f in fields)
        return d

    def iread_all(self, rid, bound, *extra) -> list:
        chunks, frm = [], "1"
        while frm != "eof":
            rc, out = self.ifocus("read", rid, *bound, "--from", frm, *extra)
            self.assertEqual(rc, 0, out)
            chunks.append(out)
            frm = cursor_of(out)
        return chunks

    def findings_file(self, rid) -> Path:
        return Path(str(self.cap(rid)) + sfo.FINDINGS_SUFFIX)

    def ledger_file(self, rid) -> Path:
        return Path(str(self.cap(rid)) + sfo.LEDGER_SUFFIX)

    def lock_file(self, rid) -> Path:
        return self.tmp / "frozen" / ".focus-locks" / f"{rid}.lock"

    def snap(self, rid):
        return sfo.snapshot(rid, str(self.repo), str(self.store()))

    def refreeze(self, rid, data: bytes, at: str = "2031-01-01T00:00:00Z") -> None:
        """Other bytes under the same record id, capture rewritten in place."""
        self.rewrite_in_place(rid, data)
        self.edit_record(rid, frozen_at=at)

    def restore_and_refreeze(self, rid, data: bytes) -> None:
        """The directory's real life: a restore removes it, a freeze makes it."""
        agent_sessions.remove_captures(rid)
        self.assertFalse(self.cap(rid).parent.exists())
        agent_sessions.ensure_capture_dir(rid)
        self.cap(rid).write_bytes(data)
        self.edit_record(rid, frozen_at="2032-01-01T00:00:00Z")


class FindingsTests(NotesCase):

    LINES = b"".join(b"line %d\n" % i for i in range(1, 11))

    def test_review_survives_a_session_break(self):
        rid = self.make_record(self.LINES)
        self.harvest_ok(rid)
        bound = self.bind(rid)
        rc, out = self.focus("read", rid, *bound, "--max-lines", "4")
        self.assertEqual((rc, cursor_of(out)), (0, "L5:0"), out)
        p = subprocess.run([str(SITREP), "focus", "note", rid, *bound, "--after", "none",
                            "--through", "L5:0", "--findings-file", "-", "--root",
                            str(self.repo)], env=self.env, capture_output=True, text=True,
                           input="L1-L2 first | with a pipe\nL3@0-4 segment é\n", timeout=60)
        self.assertEqual((p.returncode, p.stdout),
                         (0, f"FOCUS_NOTED:{rid}|through=L5:0|added=2|count=2\n"), p.stderr)
        del bound, out  # the session is gone; only the record id is kept
        self.assertEqual(self.show(rid)["NOTED"], "2|through=L5:0")
        bound = self.bind(rid)
        m = self.meta(rid, bound)
        self.assertEqual((m["count"], m["through"], m["state"]), ("2", "L5:0", "open"))
        self.assertEqual(int(m["remaining"]), len(b"".join(
            self.LINES.splitlines(keepends=True)[4:])))
        rc, out = self.focus("read", rid, *bound, "--from", m["through"])
        self.assertEqual((rc, cursor_of(out)), (0, "eof"), out)
        self.note_ok(rid, bound, m["through"], "eof", ["L9-L10 last"])
        rc, out = self.focus("notes", rid, *bound, "--from", "1")
        rows = ["FINDING:1|L1-L2|first | with a pipe", "FINDING:2|L3@0-4|segment é",
                "FINDING:3|L9-L10|last"]
        self.assertEqual((rc, out), (0, [f"FINDINGS_PAGE:{rid}|from=1|of=3", *rows,
                                         f"FINDINGS_END:{rid}|rows=3|eof"]))
        m = self.meta(rid, bound)
        self.assertEqual((m["state"], m["remaining"]), ("closed", "0"))
        self.assertEqual(int(m["bytes"]), sum(len(r.encode()) + 1 for r in rows))
        # A closed list takes no more notes.
        self.assertEqual(self.note(rid, bound, "L5:0", "eof"),
                         (1, ["FOCUS_REFUSED:stale_cursor|noted=eof"]))
        rc, out = self.focus("complete", rid, *bound, "--items", "none")
        self.assertEqual(rc, 0, out)

    def test_refusals_write_nothing(self):
        rid = self.make_record("alpha\nbéta\n\nlast line\n".encode())
        bound = self.bind(rid)
        self.iread_all(rid, bound)
        self.assertEqual(self.note(rid, bound, "L2:0", "eof"),
                         (1, ["FOCUS_REFUSED:stale_cursor|noted=none"]))
        self.assertFalse(self.findings_file(rid).exists())
        self.note_ok(rid, bound, "none", "L2:0", ["L1-L1 kept"])
        before = self.findings_file(rid).read_bytes()
        table = [
            (("none", "eof"), 1, "FOCUS_REFUSED:stale_cursor|noted=L2:0"),
            (("L2:0", "L2:0"), 1, "FOCUS_REFUSED:not_after|through=L2:0|noted=L2:0"),
            (("L2:0", "L1:3"), 1, "FOCUS_REFUSED:not_after|through=L1:3|noted=L2:0"),
            (("L2:0", "L9:0"), 2, f"FOCUS_RANGE:{rid}|through=L9:0|of=4"),
            (("L2:0", "L2:2"), 2, f"FOCUS_RANGE:{rid}|through=L2:2|of=4"),  # inside é
            (("L2:0", "L4:9"), 2, f"FOCUS_RANGE:{rid}|through=L4:9|of=4"),  # line end
        ]
        for (after, through), rc, line in table:
            self.assertEqual(self.note(rid, bound, after, through), (rc, [line]))
        bad = [
            ("nonsense x", "range"), ("", "range"), ("L2 x", "range"), ("L0-L1 x", "range"),
            ("L1@0-3", "text_empty"), ("L1-L1 ", "text_empty"), ("L1-L1    ", "text_empty"),
            ("L1-L5 x", "out_of_range"), ("L3-L2 x", "out_of_range"),
            ("L5@0-1 x", "out_of_range"), ("L1@3-3 x", "out_of_range"),
            ("L1@0-6 x", "out_of_range"), ("L2@0-2 x", "out_of_range"),
            ("L1-L4 x", "beyond_through"), ("L4@0-5 x", "beyond_through"),
            ("L1-L1 a\tb", "text_control"), ("L1-L1 a\x7fb", "text_control"),
            ("L1-L1 a\x85b", "text_control"), ("L1-L1 a b", "text_control"),
            ("L1-L1 " + "é" * 251, "text_too_long"), (b"L1-L1 a\xff", "not_utf8"),
        ]
        for text, why in bad:
            self.assertEqual(self.note(rid, bound, "L2:0", "L4:4", ["L1-L1 fine", text]),
                             (1, [f"FOCUS_REFUSED:bad_finding|2|{why}"]), text)
        self.assertEqual(self.findings_file(rid).read_bytes(), before)
        # Control: the same cursor with findings at the very edges is accepted.
        self.note_ok(rid, bound, "L2:0", "L4:4",
                     ["L4@0-4 x", "L3-L3 x", "L1-L1 " + "é" * 250])

    def test_not_served(self):
        rid = self.make_record(self.LINES)
        bound = self.bind(rid)
        self.assertEqual(self.note(rid, bound, "none", "eof"),
                         (1, ["FOCUS_REFUSED:not_served|through=eof|served=L1:0"]))
        self.ifocus("read", rid, *bound, "--max-lines", "4")
        self.assertEqual(self.note(rid, bound, "none", "L6:0"),
                         (1, ["FOCUS_REFUSED:not_served|through=L6:0|served=L5:0"]))
        self.note_ok(rid, bound, "none", "L5:0")

    def test_usage_errors(self):
        rid = self.make_record(b"x\n")
        bound = self.bind(rid)
        for verb, args in (
                ("note", ["--after", "eof", "--through", "eof"]),
                ("note", ["--after", "none", "--through", "none"]),
                ("note", ["--after", "none", "--through", "2"]),
                ("note", ["--after", "none", "--through", "eof", "--findings-file",
                          str(self.tmp / "absent")]),
                ("notes", ["--max-findings", "5"]),
                ("notes", ["--from", "1", "--max-findings", "501"]),
                ("locate", ["--pointer", "sources/zz.txt#L1"])):
            self.assertEqual(self.ifocus(verb, rid, *bound, *args), (2, []), args)

    def test_cursor_inside_a_line(self):
        rid = self.make_record(b"a" * 1000 + b"\ntail\n")
        bound = self.bind(rid)
        rc, out = self.ifocus("read", rid, *bound, "--max-bytes", "256")
        cur = cursor_of(out)
        off = int(cur.split(":")[1])
        self.assertGreater(off, 0)
        for rng in (f"L1@0-{off + 1}", "L1-L1"):
            self.assertEqual(self.note(rid, bound, "none", cur, [f"{rng} x"]),
                             (1, ["FOCUS_REFUSED:bad_finding|1|beyond_through"]))
        self.note_ok(rid, bound, "none", cur, [f"L1@10-{off} x"])
        self.assertEqual(self.meta(rid, bound)["remaining"], str(1006 - off))

    def test_empty_and_missing_captures(self):
        rid = self.make_record(b"")
        bound = self.bind(rid)
        self.assertEqual(self.note(rid, bound, "none", "eof"),
                         (1, ["FOCUS_REFUSED:not_served|through=eof|served=L1:0"]))
        self.ifocus("read", rid, *bound)
        self.note_ok(rid, bound, "none", "eof")
        m = self.meta(rid, bound)
        self.assertEqual((m["state"], m["count"], m["remaining"]), ("closed", "0", "0"))
        gone = self.make_record(b"x\n", window="agent-pick-8", task="8")
        bound = self.bind(gone)
        self.cap(gone).unlink()
        self.assertEqual(self.show(gone)["NOTED"], "0|through=none")
        for verb, args in (("note", ["--after", "none", "--through", "eof"]), ("notes", []),
                           ("locate", ["--pointer", "sources/" + "0" * 16 + ".txt#L1"])):
            self.assertEqual(self.ifocus(verb, gone, *bound, *args),
                             (1, [f"FOCUS_REFUSED:capture_missing:{gone}"]))

    def test_changed_capture_discards_the_list(self):
        rid = self.make_record(self.LINES)
        old = self.bind(rid)
        self.iread_all(rid, old)
        self.note_ok(rid, old, "none", "eof", ["L1-L1 old"])
        self.refreeze(rid, b"other\nbytes\n")
        self.assertEqual(self.ifocus("notes", rid, *old),
                         (3, [f"FOCUS_STALE:{rid}|instance_changed"]))
        self.assertEqual(self.note(rid, old, "none", "eof")[0], 3)
        self.assertEqual(self.show(rid)["NOTED"], "0|through=none")
        bound = self.bind(rid)
        self.assertEqual(self.meta(rid, bound)["discarded"], "digest")
        self.iread_all(rid, bound)
        out = self.note_ok(rid, bound, "none", "eof", ["L2-L2 new"])
        self.assertEqual(out[0], f"FOCUS_WARN:{rid}|findings_discarded:digest")
        self.assertEqual(self.meta(rid, bound)["discarded"], None)
        # The same bytes frozen again are another instance.
        self.edit_record(rid, frozen_at="2033-01-01T00:00:00Z")
        self.assertEqual(self.meta(rid, self.bind(rid))["discarded"], "instance")

    def test_damaged_file_is_unreadable_never_shorter(self):
        rid = self.make_record(self.LINES)
        bound = self.bind(rid)
        self.iread_all(rid, bound)
        self.note_ok(rid, bound, "none", "eof", ["L1-L1 one", "L2-L2 two", "L3-L3 three"])
        good = self.findings_file(rid).read_text()
        last = "L3-L3|three\n"
        cases = {
            "last row": good.replace(last, ""),
            "all rows": good[:good.index("L1-L1|")],
            "last row and count": good.replace(last, "").replace("count=3", "count=2"),
            "changed row": good.replace("two", "2wo"),
            "earlier through": good.replace("through=eof", "through=L5:0"),
            "no final newline": good[:-1],
            "trailing bytes": good + "L4-L4|four\n",
            "not ours": "hello\n",
            "empty": "",
        }
        for name, text in cases.items():
            with self.subTest(name):
                self.assertNotEqual(text, good)
                self.findings_file(rid).write_text(text)
                m = self.meta(rid, bound)
                self.assertEqual((m["discarded"], m["count"], m["through"]),
                                 ("unreadable", "0", "none"))
                self.assertIn("NOTED:0|through=none", self.ifocus("show", rid)[1])
                self.assertEqual(self.ifocus("notes", rid, *bound, "--from", "1"),
                                 (0, [f"FINDINGS_PAGE:{rid}|from=1|of=0",
                                      f"FINDINGS_END:{rid}|rows=0|eof"]))
        self.findings_file(rid).write_text(good)     # control
        self.assertEqual((self.meta(rid, bound)["discarded"], self.meta(rid, bound)["count"]),
                         (None, "3"))
        self.findings_file(rid).write_text("hello\n")
        out = self.note_ok(rid, bound, "none", "eof", ["L4-L4 again"])
        self.assertEqual(out[0], f"FOCUS_WARN:{rid}|findings_discarded:unreadable")
        self.assertEqual(self.meta(rid, bound)["count"], "1")

    def test_unwritable_directory(self):
        if AS_ROOT:
            self.skipTest("root ignores directory permissions")
        rid = self.make_record(b"x\n")
        bound = self.bind(rid)
        self.iread_all(rid, bound)
        self.cap(rid).parent.chmod(0o500)
        try:
            rc, out = self.note(rid, bound, "none", "eof")
        finally:
            self.cap(rid).parent.chmod(0o700)
        self.assertEqual(rc, 1)
        self.assertTrue(out[0].startswith(f"FOCUS_FAILED:{rid}|findings_unwritable:"), out)


    def test_a_read_failure_never_replaces_the_list(self):
        """Not being able to read the file says nothing about its contents:
        only contents that were read and found malformed are replaced."""
        rid = self.make_record(self.LINES)
        bound = self.bind(rid)
        self.iread_all(rid, bound)
        self.note_ok(rid, bound, "none", "eof", ["L1-L1 one", "L2-L2 two"])
        path = self.findings_file(rid)
        good = path.read_bytes()
        real = os.open

        def failing(name, *args, **kw):
            if str(name) == str(path):
                raise OSError(errno.EIO, "Input/output error")
            return real(name, *args, **kw)

        def check(why):
            failed = (1, [f"FOCUS_FAILED:{rid}|findings_unreadable:{why}"])
            self.assertEqual(self.note(rid, bound, "none", "L2:0", ["L1-L1 x"]), failed)
            self.assertEqual(self.ifocus("notes", rid, *bound), failed)
            self.assertEqual(self.ifocus("notes", rid, *bound, "--from", 1), failed)
            rc, out = self.ifocus("show", rid)
            self.assertEqual(rc, 0, out)
            self.assertIn("NOTED:unreadable", out)

        with mock.patch.object(sfo.os, "open", failing):
            check("Input/output error")
        self.assertEqual(path.read_bytes(), good)
        if not AS_ROOT:
            path.chmod(0)                # the directory stays writable
            try:
                check("Permission denied")
            finally:
                path.chmod(0o600)
        self.assertEqual(path.read_bytes(), good)
        self.assertEqual(self.meta(rid, bound)["count"], "2")


    def test_special_files_never_block_the_lock_holder(self):
        rid = self.make_record(self.LINES)
        bound = self.bind(rid)
        self.iread_all(rid, bound)
        args = self.note_args(rid, bound, "none", "eof", ["L1-L1 x"])
        path, other = self.findings_file(rid), self.tmp / "target"
        other.write_text("untouched\n")
        failed = (1, [f"FOCUS_FAILED:{rid}|findings_unreadable:not a regular file"])
        for make, undo in ((os.mkfifo, os.unlink), (os.mkdir, os.rmdir)):
            make(path)
            self.assertEqual(self.focus("note", *args, timeout=20), failed, make)
            self.assertEqual(self.focus("notes", rid, *bound, timeout=20), failed, make)
            rc, out = self.focus("show", rid, timeout=20)
            self.assertIn("NOTED:unreadable", out)
            undo(path)
        path.symlink_to(other)
        rc, out = self.focus("note", *args, timeout=20)
        self.assertEqual(rc, 1, out)
        self.assertTrue(out[0].startswith(f"FOCUS_FAILED:{rid}|findings_unreadable:"), out)
        self.assertEqual(other.read_text(), "untouched\n")
        path.unlink()
        # `note` reads the ledger under the same lock: a FIFO there reads as
        # no coverage, and the next `read` puts a real ledger back.
        self.ledger_file(rid).unlink()
        os.mkfifo(self.ledger_file(rid))
        self.assertEqual(self.focus("note", *args, timeout=20),
                         (1, ["FOCUS_REFUSED:not_served|through=eof|served=L1:0"]))
        self.assertEqual(self.focus("read", rid, *bound, timeout=20)[0], 0)
        self.assertEqual(self.focus("note", *args, timeout=20)[0], 0)


class FindingsPagingTests(NotesCase):

    def _closed(self, texts) -> tuple:
        rid = self.make_record(b"x\ny\n")
        bound = self.bind(rid)
        self.iread_all(rid, bound)
        self.note_ok(rid, bound, "none", "L2:0", [f"L1-L1 {t}" for t in texts])
        return rid, bound

    def _walk(self, rid, bound, of, budget) -> list:
        rows, k = [], 1
        while k is not None:
            rc, out = self.ifocus("notes", rid, *bound, "--from", k, "--max-findings", budget)
            self.assertEqual(rc, 0, out)
            got, k = walk_page(out, rid, k, of)
            self.assertTrue(1 <= len(got) <= budget)
            self.assertLessEqual(sum(len(r.encode()) + 1 for r in got), fn.PAGE_MAX_BYTES)
            rows += got
        return rows

    def test_list_at_the_byte_cap(self):
        texts, used = [], 0
        while True:
            t = f"{len(texts):04d} " + "é" * 247      # 499 bytes
            cost = fn.row_bytes(len(texts) + 1, ("L1-L1", t))
            if used + cost > fn.MAX_LIST_BYTES:
                break
            texts.append(t)
            used += cost
        rid, bound = self._closed(texts)
        want = [f"FINDING:{k}|L1-L1|{t}" for k, t in enumerate(texts, 1)]
        for budget in (500, 100, 7):
            self.assertEqual(self._walk(rid, bound, len(texts), budget), want)
        self.assertEqual(self.meta(rid, bound)["bytes"], str(used))
        rc, out = self.note(rid, bound, "L2:0", "eof", ["L1-L1 " + texts[0]])
        self.assertEqual(rc, 1)
        self.assertRegex(out[0], r"^FOCUS_REFUSED:findings_full\|bytes\|[0-9]+\|131072$")

    def test_list_at_the_count_cap(self):
        texts = [f"f{i}" for i in range(fn.MAX_FINDINGS)]
        rid, bound = self._closed(texts)
        self.assertEqual(self._walk(rid, bound, 2000, 500),
                         [f"FINDING:{k}|L1-L1|{t}" for k, t in enumerate(texts, 1)])
        rc, out = self.ifocus("notes", rid, *bound, "--from", 1)
        self.assertEqual(len(out) - 2, fn.DEFAULT_PAGE_ROWS)
        self.assertEqual(self.note(rid, bound, "L2:0", "eof", ["L1-L1 x"]),
                         (1, ["FOCUS_REFUSED:findings_full|count|2001|2000"]))

    def test_page_bounds_and_the_reference_walker(self):
        rid, bound = self._closed(["a", "b", "c", "d"])
        self.assertEqual(self.ifocus("notes", rid, *bound, "--from", 2, "--max-findings", 1),
                         (0, [f"FINDINGS_PAGE:{rid}|from=2|of=4", "FINDING:2|L1-L1|b",
                              f"FINDINGS_END:{rid}|rows=1|next=3"]))
        self.assertEqual(self.ifocus("notes", rid, *bound, "--from", 5),
                         (0, [f"FINDINGS_PAGE:{rid}|from=5|of=4",
                              f"FINDINGS_END:{rid}|rows=0|eof"]))
        for k in (0, 6):
            self.assertEqual(self.ifocus("notes", rid, *bound, "--from", k),
                             (2, [f"FOCUS_RANGE:{rid}|from={k}|of=4"]))
        for budget in ("3", "500"):
            page = self.ifocus("notes", rid, *bound, "--from", 1, "--max-findings", budget)[1]
            walk_page(page, rid, 1, 4)           # control: the real page is accepted
            for broken in (page[:2] + page[3:], page[1:], page[:-1],
                           page[:-1] + [page[-1].replace("rows=", "rows=1")]):
                with self.assertRaises(ValueError):
                    walk_page(broken, rid, 1, 4)


class FocusLockTests(NotesCase):
    """One lock, and the binding checked again under it."""

    OLD = b"old 1\nold 2\nold 3\nold 4\n"
    NEW = b"new 1\nnew 2\n"
    LONG = "60"

    def paused(self, point: str) -> tuple:
        fifo = self.fifo(f"pause-{point}")
        return fifo, self.with_env(AITASK_SITREP_FOCUS_PAUSE_FIFO=str(fifo),
                                   AITASK_SITREP_FOCUS_PAUSE_AT=point)

    def finish(self, p) -> tuple:
        out, err = p.communicate(timeout=90)
        return p.returncode, [x for x in out.split("\n") if x], err

    def still_waits(self, p, seconds: float = 0.8) -> None:
        with self.assertRaises(subprocess.TimeoutExpired):
            p.wait(timeout=seconds)

    def start_waiting_note(self, args) -> subprocess.Popen:
        """A `note` proven to be past its own start-up and at the lock."""
        fifo, env = self.paused("note_prelock")
        env["AITASK_SITREP_FOCUS_LOCK_TIMEOUT"] = self.LONG
        p = self.focus_bg("note", *args, env=env)
        self.wait_reached(fifo)
        self.release(fifo)
        return p

    def read_chunk(self, p) -> list:
        lines = []
        while not lines or not lines[-1].startswith("CHUNK_END:"):
            line = p.stdout.readline()
            self.assertTrue(line, lines)
            lines.append(line.rstrip("\n"))
        return lines

    # --- exclusion ------------------------------------------------------------

    def test_second_note_waits_and_is_refused(self):
        rid = self.make_record(self.OLD)
        bound = self.bind(rid)
        self.iread_all(rid, bound)
        fifo, env = self.paused("note")
        a = self.focus_bg("note", *self.note_args(rid, bound, "none", "L3:0", ["L1-L1 A"]),
                          env=env)
        self.wait_reached(fifo)
        b = self.start_waiting_note(self.note_args(rid, bound, "none", "L2:0", ["L1-L1 B"]))
        self.still_waits(b)
        self.release(fifo)
        self.assertEqual(self.finish(a)[0], 0)
        self.assertEqual(self.finish(b)[:2], (1, ["FOCUS_REFUSED:stale_cursor|noted=L3:0"]))
        self.assertIn("FINDING:1|L1-L1|A", self.ifocus("notes", rid, *bound, "--from", 1)[1])
        self.assertTrue(self.lock_file(rid).is_file())
        self.assertEqual(self.lock_file(rid).stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.lock_file(rid).parent.stat().st_mode & 0o777, 0o700)
        self.assertFalse([x for x in os.listdir(self.cap(rid).parent) if "lock" in x])

    def test_lock_timeout(self):
        rid = self.make_record(self.OLD)
        bound = self.bind(rid)
        self.ifocus("read", rid, *bound, "--max-lines", "2")
        self.env["AITASK_SITREP_FOCUS_LOCK_TIMEOUT"] = "0.3"
        fd = os.open(self.lock_file(rid), os.O_RDWR)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.assertEqual(self.note(rid, bound, "none", "L3:0"),
                             (1, [f"FOCUS_REFUSED:busy_review:{rid}"]))
            rc, out = self.ifocus("read", rid, *bound, "--from", "3")
            self.assertEqual((rc, out[-1]),
                             (0, f"FOCUS_WARN:{rid}|ledger_unwritable:busy"))
            self.assertEqual(self.show(rid)["COVERAGE"], "2/4")
        finally:
            os.close(fd)
        self.note_ok(rid, bound, "none", "L3:0")     # control: released

    def test_lock_timeout_is_always_finite(self):
        for raw, want in (("0.5", 0.5), ("1e999", 10.0), ("inf", 10.0), ("nan", 10.0),
                          ("-1", 10.0), ("0", 10.0), ("x", 10.0), ("", 10.0)):
            with mock.patch.dict(os.environ, AITASK_SITREP_FOCUS_LOCK_TIMEOUT=raw):
                self.assertEqual(sfo._lock_timeout(), want, raw)

    def test_redirected_lock_directory_is_refused(self):
        rid = self.make_record(self.OLD)
        bound = self.bind(rid)
        target = self.tmp / "unrelated"
        target.mkdir()
        target.chmod(0o755)
        locks = self.lock_file(rid).parent
        locks.symlink_to(target)
        rc, out = self.ifocus("read", rid, *bound)
        self.assertEqual(rc, 0, out)
        self.assertTrue(out[-1].startswith(f"FOCUS_WARN:{rid}|ledger_unwritable:"), out)
        rc, out = self.note(rid, bound, "none", "L1:0")
        self.assertEqual(rc, 1, out)
        self.assertTrue(out[0].startswith(f"FOCUS_FAILED:{rid}|findings_unwritable:"), out)
        self.assertEqual(target.stat().st_mode & 0o777, 0o755)
        self.assertEqual(os.listdir(target), [])
        self.assertFalse(self.ledger_file(rid).exists() or self.findings_file(rid).exists())
        locks.unlink()                   # control: a real directory works
        self.iread_all(rid, bound)
        self.note_ok(rid, bound, "none", "eof")

    def test_two_reads_keep_both_ranges(self):
        rid = self.make_record(self.OLD)
        bound = self.bind(rid)
        fifo, env = self.paused("ledger")
        a = self.focus_bg("read", rid, *bound, "--max-lines", "2", env=env)
        self.wait_reached(fifo)
        b = self.focus_bg("read", rid, *bound, "--from", "3",
                          env=self.with_env(AITASK_SITREP_FOCUS_LOCK_TIMEOUT=self.LONG))
        self.read_chunk(b)
        self.still_waits(b)
        self.release(fifo)
        self.assertEqual((self.finish(a)[0], self.finish(b)[0]), (0, 0))
        self.assertEqual(self.show(rid)["COVERAGE"], "4/4")

    # --- in-process races -----------------------------------------------------

    def race(self, stale_call, fresh, *patches) -> tuple:
        """Writer A runs ``stale_call`` and stops after it read the ledger;
        ``fresh()`` returns writer B's call, which then runs. Returns
        ``(B waited for A, errors)``."""
        reached, go, errors = threading.Event(), threading.Event(), []

        def pause(point):
            if point == "ledger" and threading.current_thread().name == "A":
                reached.set()
                go.wait(30)

        def run(call):
            try:
                call()
            except Exception as e:  # noqa: BLE001 - reported to the test
                errors.append(e)

        env = {k: v for k, v in os.environ.items()
               if not k.startswith("AITASK_SITREP_FOCUS_")}
        with contextlib.ExitStack() as stack:
            stack.enter_context(mock.patch.dict(os.environ, env, clear=True))
            stack.enter_context(mock.patch.object(sfo, "_pause", pause))
            for p in patches:
                stack.enter_context(p)
            a = threading.Thread(target=run, args=(stale_call,), name="A", daemon=True)
            a.start()
            self.assertTrue(reached.wait(30))
            b = threading.Thread(target=run, args=(fresh(),), name="B", daemon=True)
            b.start()
            b.join(1.5)
            waited = b.is_alive()
            self.before_release()
            go.set()
            a.join(30)
            b.join(30)
            self.assertFalse(a.is_alive() or b.is_alive())
        return waited, errors

    def before_release(self) -> None:
        pass

    def test_control_without_the_lock_a_range_is_lost(self):
        @contextlib.contextmanager
        def no_lock(_rid):
            yield

        snap = self.snap(self.make_record(self.OLD))
        root = str(self.repo)
        waited, errors = self.race(
            lambda: sfo._record_served(snap, root, [1, 2], []),
            lambda: (lambda: sfo._record_served(snap, root, [3, 4], [])),
            mock.patch.object(sfo, "_focus_lock", no_lock))
        self.assertEqual((waited, errors, sfo.coverage(snap)[0]), (False, [], 2))

    # --- restore + re-freeze while a writer holds the lock --------------------

    def test_reader_paused_across_a_refreeze(self):
        rid = self.make_record(self.OLD)
        bound = self.bind(rid)
        fifo, env = self.paused("ledger")
        a = self.focus_bg("read", rid, *bound, env=env)
        self.wait_reached(fifo)                      # past the re-check, holding the lock
        inode = self.lock_file(rid).stat().st_ino
        self.restore_and_refreeze(rid, self.NEW)
        self.assertEqual(self.lock_file(rid).stat().st_ino, inode)
        new = self.bind(rid)
        b = self.focus_bg("read", rid, *new, "--max-lines", "1",
                          env=self.with_env(AITASK_SITREP_FOCUS_LOCK_TIMEOUT=self.LONG))
        self.assertEqual(self.read_chunk(b)[1], "L1\tnew 1")
        self.still_waits(b)
        self.release(fifo)
        self.assertEqual(self.finish(a)[0], 0)
        self.assertEqual(self.finish(b)[0], 0)
        self.assertEqual(self.ifocus("read", rid, *new, "--from", "2")[0], 0)
        self.assertEqual(self.show(rid)["COVERAGE"], "2/2")
        self.assertEqual(self.lock_file(rid).stat().st_ino, inode)

    def test_note_paused_across_a_refreeze(self):
        rid = self.make_record(self.OLD)
        bound = self.bind(rid)
        fifo, env = self.paused("note")
        # Zero-advance: the one note that still passes the coverage check once
        # the ledger is gone, so A really writes.
        a = self.focus_bg("note", *self.note_args(rid, bound, "none", "L1:0"), env=env)
        self.wait_reached(fifo)
        self.restore_and_refreeze(rid, self.NEW)
        new = self.bind(rid)
        b = self.start_waiting_note(self.note_args(rid, new, "none", "L1:0"))
        self.still_waits(b)
        self.release(fifo)
        self.assertEqual(self.finish(a)[:2],
                         (3, [f"FOCUS_STALE:{rid}|instance_changed"]))
        rc, out, _ = self.finish(b)
        self.assertEqual((rc, out[0]), (0, f"FOCUS_WARN:{rid}|findings_discarded:digest"))
        self.iread_all(rid, new)
        self.note_ok(rid, new, "L1:0", "eof", ["L1-L1 one", "L2-L2 two"])
        self.assertEqual(self.show(rid)["NOTED"], "2|through=eof")

    def test_control_a_lock_in_the_capture_directory_does_not_exclude(self):
        def run(*patches):
            rid = self.make_record(self.OLD)
            root, old, box = str(self.repo), self.snap(rid), {}

            def fresh():
                self.restore_and_refreeze(rid, self.NEW)
                box["b"] = self.snap(rid)
                return lambda: sfo._record_served(box["b"], root, [1, 2], [])

            self.before_release = lambda: box.update(mid=sfo.coverage(box["b"])[0])
            waited, errors = self.race(
                lambda: sfo._record_served(old, root, [1, 2, 3, 4], []), fresh, *patches)
            self.assertEqual(errors, [])
            return waited, box["mid"], sfo.coverage(box["b"])[0]

        in_dir = mock.patch.object(
            sfo, "_lock_path", lambda rid: str(self.cap(rid)) + ".focus.lock")
        # B does not wait, finishes 2/2, and A's late write takes it back to 0.
        self.assertEqual(run(in_dir), (False, 2, 0))
        # The record-keyed lock: B waits, so nothing is there yet; then 2/2.
        self.assertEqual(run(), (True, 0, 2))

    # --- a stale writer after fresh progress ----------------------------------

    def test_stale_read_credits_nothing(self):
        rid = self.make_record(self.OLD)
        bound = self.bind(rid)
        fifo, env = self.paused("ledger_prelock")
        a = self.focus_bg("read", rid, *bound, env=env)
        self.wait_reached(fifo)
        self.refreeze(rid, self.NEW)
        self.iread_all(rid, self.bind(rid))
        before = self.ledger_file(rid).read_bytes()
        self.release(fifo)
        rc, out, _ = self.finish(a)
        self.assertEqual((rc, out[-2:]), (3, [f"CHUNK_END:{rid}|eof",
                                              f"FOCUS_STALE:{rid}|instance_changed"]))
        self.assertEqual(self.ledger_file(rid).read_bytes(), before)
        self.assertEqual(self.show(rid)["COVERAGE"], "2/2")

    def test_stale_note_writes_nothing(self):
        rid = self.make_record(self.OLD)
        bound = self.bind(rid)
        self.ifocus("read", rid, *bound, "--max-lines", "2")
        fifo, env = self.paused("note_prelock")
        a = self.focus_bg("note", *self.note_args(rid, bound, "none", "L3:0", ["L1-L1 A"]),
                          env=env)
        self.wait_reached(fifo)
        self.refreeze(rid, self.NEW)
        new = self.bind(rid)
        self.iread_all(rid, new)
        self.note_ok(rid, new, "none", "eof", ["L1-L1 one", "L2-L2 two"])
        before = self.findings_file(rid).read_bytes()
        self.release(fifo)
        self.assertEqual(self.finish(a)[:2],
                         (3, [f"FOCUS_STALE:{rid}|instance_changed"]))
        self.assertEqual(self.findings_file(rid).read_bytes(), before)
        self.assertEqual(self.show(rid)["NOTED"], "2|through=eof")

    # --- complete ---------------------------------------------------------------

    def marker_file(self, rid) -> Path:
        return Path(str(self.cap(rid)) + sfo.MARKER_SUFFIX)

    def reviewable(self, data: bytes) -> tuple:
        """``(rid, bound)``: harvested and read through."""
        rid = self.make_record(data)
        self.harvest_ok(rid)
        bound = self.bind(rid)
        self.iread_all(rid, bound)
        return rid, bound

    def test_complete_busy(self):
        rid, bound = self.reviewable(self.OLD)
        self.env["AITASK_SITREP_FOCUS_LOCK_TIMEOUT"] = "0.3"
        fd = os.open(self.lock_file(rid), os.O_RDWR)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.assertEqual(self.ifocus("complete", rid, *bound, "--items", "none"),
                             (1, [f"FOCUS_REFUSED:busy_review:{rid}"]))
            self.assertFalse(self.marker_file(rid).exists())
            self.assertEqual(self.show(rid)["REVIEWED"], "no")
        finally:
            os.close(fd)
        rc, out = self.ifocus("complete", rid, *bound, "--items", "none")   # control
        self.assertEqual(rc, 0, out)
        self.assertTrue(out[0].startswith(f"FOCUS_COMPLETE:{rid}|written|"), out)

    def test_stale_complete_writes_nothing(self):
        rid, bound = self.reviewable(self.OLD)
        fifo, env = self.paused("complete_prelock")
        a = self.focus_bg("complete", rid, *bound, "--items", "none", env=env)
        self.wait_reached(fifo)                      # past its pre-lock checks
        self.refreeze(rid, self.NEW)
        self.harvest_ok(rid)
        new = self.bind(rid)
        self.iread_all(rid, new)
        rc, out = self.ifocus("complete", rid, *new, "--items", "none")
        self.assertEqual(rc, 0, out)
        before = self.marker_file(rid).read_bytes()
        self.release(fifo)
        self.assertEqual(self.finish(a)[:2], (3, [f"FOCUS_STALE:{rid}|instance_changed"]))
        self.assertEqual(self.marker_file(rid).read_bytes(), before)
        self.assertTrue(self.show(rid)["REVIEWED"].startswith("done|"))

    def test_complete_paused_inside_the_lock_across_a_refreeze(self):
        """Restore and re-freeze take no focus lock: one landing after the
        re-check lets the old marker be written, then the post-check reports
        it. It reads stale, and the newer review still completes."""
        rid, bound = self.reviewable(self.OLD)
        fifo, env = self.paused("complete")
        a = self.focus_bg("complete", rid, *bound, "--items", "none", env=env)
        self.wait_reached(fifo)                      # re-checked, holding the lock
        self.restore_and_refreeze(rid, self.NEW)
        # Release A first: B's reads need the lock A holds.
        self.release(fifo)
        self.assertEqual(self.finish(a)[:2], (3, [f"FOCUS_STALE:{rid}|instance_changed"]))
        self.assertTrue(self.marker_file(rid).exists())
        self.assertEqual(self.show(rid)["REVIEWED"], "stale|digest")
        self.harvest_ok(rid)
        new = self.bind(rid)
        self.iread_all(rid, new)
        rc, out = self.ifocus("complete", rid, *new, "--items", "none")
        self.assertEqual(rc, 0, out)
        at = out[0].split("|")[2]
        self.assertEqual(out[0], f"FOCUS_COMPLETE:{rid}|written|{at}")
        self.assertTrue(self.show(rid)["REVIEWED"].startswith(f"done|{at}|"),
                        self.show(rid)["REVIEWED"])

    def test_control_complete_without_the_recheck(self):
        rid, _bound = self.reviewable(self.OLD)
        old = self.snap(rid)
        full = sfo.coverage(old)
        # The same bytes frozen again: only the instance moves.
        self.refreeze(rid, self.OLD)
        new = self.bind(rid)
        self.iread_all(rid, new)
        rc, out = self.ifocus("complete", rid, *new, "--items", "none")
        self.assertEqual(rc, 0, out)
        root, before = str(self.repo), self.marker_file(rid).read_bytes()
        with self.assertRaises(sfo.Stale):
            sfo._complete_locked(old, root, "none", [])
        self.assertEqual(self.marker_file(rid).read_bytes(), before)
        # The window the unlocked write had: checks passed before the re-freeze.
        with self._no_recheck(old), mock.patch.object(sfo, "coverage", lambda snap: full):
            self.assertEqual(sfo._complete_locked(old, root, "none", [])[0], "written")
        self.assertEqual(self.show(rid)["REVIEWED"], "stale|instance")

    # --- non-regular files under the lock ----------------------------------------

    def assert_lock_free(self, rid) -> None:
        fd = os.open(self.lock_file(rid), os.O_RDWR)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        finally:
            os.close(fd)

    def test_fifo_marker_does_not_hold_the_lock(self):
        rid, bound = self.reviewable(self.OLD)
        os.mkfifo(self.marker_file(rid))
        rc, out = self.focus("show", rid, timeout=30)
        self.assertIn("REVIEWED:unreadable", out)
        rc, out = self.focus("complete", rid, *bound, "--items", "none", timeout=30)
        self.assertEqual(rc, 0, out)
        self.assertTrue(out[0].startswith(f"FOCUS_COMPLETE:{rid}|written|"), out)
        self.assertTrue(self.marker_file(rid).is_file())
        self.assertTrue(self.show(rid)["REVIEWED"].startswith("done|"))
        self.assert_lock_free(rid)

    def test_fifo_todo_does_not_hold_the_lock(self):
        rid, bound = self.reviewable(self.OLD)
        todo = self.store() / "todo.md"
        todo.parent.mkdir(parents=True, exist_ok=True)
        if todo.exists():
            todo.unlink()
        os.mkfifo(todo)
        rc, out = self.focus("complete", rid, *bound, "--items", "c1", timeout=30)
        self.assertEqual(rc, 4, out)
        self.assertTrue(out[0].startswith(f"FOCUS_FAILED:{rid}|store_unusable:"), out)
        self.assertFalse(self.marker_file(rid).exists())
        self.assert_lock_free(rid)
        rc, out = self.focus("read", rid, *bound, "--from", "1", timeout=30,
                             env=self.with_env(AITASK_SITREP_FOCUS_LOCK_TIMEOUT="0.3"))
        self.assertEqual(rc, 0, out)
        self.assertNotIn(f"FOCUS_WARN:{rid}|ledger_unwritable:busy", out)

    def test_fifo_capture_found_under_the_lock_is_refused(self):
        rid, bound = self.reviewable(self.OLD)
        fifo, env = self.paused("complete_prelock")
        a = self.focus_bg("complete", rid, *bound, "--items", "none", env=env)
        self.wait_reached(fifo)                      # past the pre-lock snapshot
        cap = self.cap(rid)
        cap.unlink()
        os.mkfifo(cap)
        self.release(fifo)
        rc, out, _ = self.finish(a)
        self.assertEqual((rc, out), (1, [f"FOCUS_REFUSED:capture_unreadable:{rid}"]))
        self.assertFalse(self.marker_file(rid).exists())
        self.assert_lock_free(rid)

    def _stale_and_fresh(self) -> tuple:
        """``(rid, A's snapshot, B's bound args)``: B read and noted all."""
        rid = self.make_record(self.OLD)
        bound = self.bind(rid)
        self.ifocus("read", rid, *bound, "--max-lines", "2")
        old = self.snap(rid)
        self.refreeze(rid, self.NEW)
        new = self.bind(rid)
        self.iread_all(rid, new)
        self.note_ok(rid, new, "none", "eof", ["L1-L1 one", "L2-L2 two"])
        return rid, old, new

    def _no_recheck(self, old):
        return mock.patch.object(sfo, "_rebind", lambda snap, root: old)

    def test_control_ledger_write_without_the_recheck(self):
        rid, old, _new = self._stale_and_fresh()
        root, before = str(self.repo), self.ledger_file(rid).read_bytes()
        with self.assertRaises(sfo.Stale):
            sfo._record_served(old, root, [1, 2], [])
        self.assertEqual(self.ledger_file(rid).read_bytes(), before)
        with self._no_recheck(old):
            self.assertEqual(sfo._record_served(old, root, [1, 2], []), "")
        self.assertEqual(self.show(rid)["COVERAGE"], "0/2")

    def test_control_note_without_the_recheck(self):
        rid, old, new = self._stale_and_fresh()
        root, before = str(self.repo), self.findings_file(rid).read_bytes()
        zero = (old, root, fn.NONE, (1, 0), [])
        with contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(sfo.Stale):
                sfo._note_locked(*zero)
            self.assertEqual(self.findings_file(rid).read_bytes(), before)
            with self._no_recheck(old):
                # An ordinary stale note is stopped by the coverage check: the
                # stale snapshot reads B's ledger as empty. That is an accident
                # of the shared ledger path, not the guard.
                with self.assertRaises(sfo.Refused) as cm:
                    sfo._note_locked(old, root, fn.NONE, (3, 0), [b"L1-L1 A"])
                self.assertEqual(str(cm.exception), "not_served|through=L3:0|served=L1:0")
                self.assertEqual(self.findings_file(rid).read_bytes(), before)
                # The zero-advance note passes it, and replaces B's list.
                self.assertEqual(sfo._note_locked(*zero), 0)
        m = self.meta(rid, new)
        self.assertEqual((m["discarded"], m["count"]), ("digest", "0"))


class CoverageRepairTests(NotesCase):

    def test_lost_chunk_is_named_and_read_again(self):
        rid = self.make_record(b"".join(b"line %d\n" % i for i in range(1, 9)))
        bound = self.bind(rid)
        after = "none"
        for frm in ("1", "3", "5"):
            rc, out = self.ifocus("read", rid, *bound, "--from", frm, "--max-lines", "2")
            cur = cursor_of(out)
            self.note_ok(rid, bound, after, cur, [f"L{frm}-L{frm} f{frm}"])
            after = cur
        text = self.ledger_file(rid).read_text()
        self.assertEqual(text.split("\n")[3:], ["L1-L6", ""])   # one merged entry
        self.ledger_file(rid).write_text(text.replace("L1-L6", "L1-L2\nL5-L6"))
        self.ifocus("read", rid, *bound, "--from", "7")
        lost = (1, ["FOCUS_REFUSED:not_served|through=eof|served=L3:0"])
        self.assertEqual(self.note(rid, bound, "L7:0", "eof", ["L7-L7 f7"]), lost)
        if not AS_ROOT:
            d = self.cap(rid).parent
            d.chmod(0o500)
            try:
                rc, out = self.ifocus("read", rid, *bound, "--from", "3", "--max-lines", "2")
                self.assertIn("ledger_unwritable:", out[-1])
                self.assertEqual(self.note(rid, bound, "L7:0", "eof"), lost)
            finally:
                d.chmod(0o700)
        self.ifocus("read", rid, *bound, "--from", "3", "--max-lines", "2")
        self.note_ok(rid, bound, "L7:0", "eof", ["L7-L7 f7"])
        rows = self.ifocus("notes", rid, *bound, "--from", 1)[1][1:-1]
        self.assertEqual([r.split("|")[2] for r in rows], ["f1", "f3", "f5", "f7"])


class LocateTests(NotesCase):

    def retain(self, rid, bound, lines) -> str:
        rc, out = self.ifocus("retain", rid, *bound, "--lines", lines)
        self.assertEqual(rc, 0, out)
        return out[0].split("|")[1]

    def locate(self, rid, bound, ptr) -> str:
        rc, out = self.ifocus("locate", rid, *bound, "--pointer", ptr)
        self.assertEqual((rc, len(out)), (0, 1), out)
        head = f"FOCUS_LOCATED:{rid}|{ptr}|"
        self.assertTrue(out[0].startswith(head), out)
        return out[0][len(head):]

    def test_match_boundaries(self):
        rid = self.make_record(b"not ready\nx\nready\n")
        bound = self.bind(rid)
        self.assertEqual(self.locate(rid, bound, self.retain(rid, bound, "3")),
                         "found=1|first=L3-L3")          # never inside line 1
        self.assertEqual(self.locate(rid, bound, self.retain(rid, bound, "1@4-9")),
                         "found=2|first=L1@4-9")
        two = self.retain(rid, bound, "2-3")
        self.assertEqual(self.locate(rid, bound, two), "found=1|first=L2-L3")
        base = two.split("#")[0]
        self.assertEqual(self.locate(rid, bound, f"{base}#L2"), "found=1|first=L3-L3")
        # A match that would cut a character is no match.
        self.assertEqual(list(sfo.locate_passage(["aé".encode()], b"\xa9")), [])
        self.assertEqual(list(sfo.locate_passage(["aé".encode()], "é".encode())),
                         ["L1@1-3"])

    def test_counts_and_other_captures(self):
        rid = self.make_record(b"dup\na\ndup\n\n" + b"many\n" * 12)
        bound = self.bind(rid)
        self.assertEqual(self.locate(rid, bound, self.retain(rid, bound, "1")),
                         "found=2|first=L1-L1")
        self.assertEqual(self.locate(rid, bound, self.retain(rid, bound, "5")),
                         "found=9+|first=L5-L5")
        blank = self.retain(rid, bound, "4")
        self.assertEqual(self.ifocus("locate", rid, *bound, "--pointer", blank),
                         (1, ["FOCUS_REFUSED:empty_passage"]))
        other = self.make_record(b"elsewhere\n", window="agent-pick-9", task="9")
        ptr = self.retain(other, self.bind(other), "1")
        self.assertEqual(self.locate(rid, bound, ptr), "found=0")
        self.refreeze(rid, b"dup\n")
        self.assertEqual(self.ifocus("locate", rid, *bound, "--pointer", ptr),
                         (3, [f"FOCUS_STALE:{rid}|instance_changed"]))

    def test_invalid_sources(self):
        rid = self.make_record(b"one\ntwo\nthree\n")
        bound = self.bind(rid)
        ptr = self.retain(rid, bound, "1-2")
        base = ptr.split("#")[0]
        path = self.store() / base
        good = path.read_bytes()
        self.assertEqual(self.locate(rid, bound, ptr), "found=1|first=L1-L2")   # control

        def refused(p=ptr):
            self.assertEqual(self.ifocus("locate", rid, *bound, "--pointer", p),
                             (1, [f"FOCUS_REFUSED:pointer_unreadable|{p}"]))

        refused(f"{base}#L2-L1")
        refused(f"{base}#L1-L3")
        path.write_bytes(b"two\nthree\n")           # a passage this capture DOES hold
        refused()
        path.unlink()
        refused()
        path.mkdir()
        refused()
        path.rmdir()
        (self.tmp / "same").write_bytes(good)
        path.symlink_to(self.tmp / "same")
        refused()
        path.unlink()
        path.write_bytes(good)
        self.assertEqual(self.locate(rid, bound, ptr), "found=1|first=L1-L2")

    def test_redirected_sources_directory(self):
        rid = self.make_record(b"one\ntwo\n")
        bound = self.bind(rid)
        ptr = self.retain(rid, bound, "1")
        self.assertEqual(self.locate(rid, bound, ptr), "found=1|first=L1-L1")
        sources = self.store() / "sources"
        elsewhere = self.tmp / "other-store-sources"
        sources.rename(elsewhere)
        sources.symlink_to(elsewhere)    # the right bytes, in another store
        self.assertEqual(self.ifocus("locate", rid, *bound, "--pointer", ptr),
                         (1, [f"FOCUS_REFUSED:pointer_unreadable|{ptr}"]))

    def test_a_fifo_is_refused_without_waiting(self):
        rid = self.make_record(b"one\n")
        bound = self.bind(rid)
        (self.store() / "sources").mkdir(parents=True)
        name = "0" * 16
        os.mkfifo(self.store() / "sources" / f"{name}.txt")
        ptr = f"sources/{name}.txt#L1"
        self.assertEqual(self.focus("locate", rid, *bound, "--pointer", ptr, timeout=30),
                         (1, [f"FOCUS_REFUSED:pointer_unreadable|{ptr}"]))

    def test_oversized_line_numbers(self):
        rid = self.make_record(b"one\n")
        bound = self.bind(rid)
        base = self.retain(rid, bound, "1").split("#")[0]
        big = "9" * 5000
        for rng in (f"#L{big}", f"#L{big}-L1", f"#L1-L{big}", f"#L{big}-L{big}"):
            self.assertEqual(self.ifocus("locate", rid, *bound, "--pointer", base + rng),
                             (1, [f"FOCUS_REFUSED:pointer_unreadable|{base}{rng}"]))

    def test_resumed_attempt_checks_a_written_item(self):
        rid = self.make_record(b"start\nrotate the key\nend\n")
        bound = self.bind(rid)
        self.iread_all(rid, bound)
        self.note_ok(rid, bound, "none", "eof", ["L2-L2 rotate the deploy key"])
        other = self.make_record(b"rotate it\n", window="agent-pick-9", task="9")
        foreign = self.retain(other, self.bind(other), "1")
        row = self.ifocus("notes", rid, *bound, "--from", 1)[1][1]
        mine = self.retain(rid, bound, row.split("|")[1].replace("L", ""))
        for ptr in (mine, foreign):
            p = self.add_item("Rotate the key", ptr)
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        del bound, row                               # the break: only the id is kept
        bound = self.bind(rid)
        self.assertEqual(self.meta(rid, bound)["state"], "closed")
        stored = re.findall(r"sources/[0-9a-f]{16}\.txt#L[0-9L-]+", self.todo_bytes().decode())
        self.assertEqual(set(stored), {mine, foreign})
        self.assertEqual(self.locate(rid, bound, mine), "found=1|first=L2-L2")
        self.assertEqual(self.locate(rid, bound, foreign), "found=0")


class CompleteUnchangedTests(NotesCase):

    def test_only_the_ledger_gates_completion(self):
        rid = self.make_record(b"a\nb\nc\n")
        self.harvest_ok(rid)
        bound = self.bind(rid)
        self.iread_all(rid, bound)
        self.note_ok(rid, bound, "none", "eof")
        text = self.ledger_file(rid).read_text()
        self.ledger_file(rid).write_text(text.replace("L1-L3", "L1-L2"))
        self.assertEqual(self.ifocus("complete", rid, *bound, "--items", "none"),
                         (1, ["FOCUS_REFUSED:not_fully_read|missing=L3-L3"]))
        self.ledger_file(rid).write_text(text)
        self.findings_file(rid).unlink()             # read, but nothing noted
        rc, out = self.ifocus("complete", rid, *bound, "--items", "none")
        self.assertEqual(rc, 0, out)


class DigitBoundTests(NotesCase):
    """Numbers in arguments and in the ledger are bounded at 12 digits: a
    longer one is a usage error (or an ignored ledger line), never int()'s
    ValueError."""

    BIG = "9" * 5000

    def setUp(self):
        super().setUp()
        self.rid = self.make_record(b"".join(b"line %d\n" % i for i in range(1, 11)))
        self.bound = self.bind(self.rid)

    def usage_error(self, verb: str, *args) -> None:
        self.assertEqual(self.ifocus(verb, self.rid, *self.bound, *args), (2, []),
                         (verb, [a[:20] for a in args]))

    def test_oversized_numbers_are_usage_errors(self):
        for lines in (self.BIG, f"1-{self.BIG}", f"{self.BIG}@0-1", f"1@{self.BIG}-1",
                      f"1@0-{self.BIG}", "9" * 13):
            self.usage_error("retain", "--lines", lines)
        for items in ("c" + self.BIG, "c1,c" + self.BIG, "c" + "9" * 13):
            self.usage_error("complete", "--items", items)
        for frm in (self.BIG, f"L1:{self.BIG}", "9" * 13):
            self.usage_error("read", "--from", frm)

    def test_twelve_digits_still_parse(self):
        twelve = "9" * 12
        self.assertEqual(self.ifocus("retain", self.rid, *self.bound, "--lines", twelve),
                         (2, [f"FOCUS_RANGE:{self.rid}|lines={twelve}|of=10"]))
        self.harvest_ok(self.rid)
        self.iread_all(self.rid, self.bound)
        self.assertEqual(self.ifocus("complete", self.rid, *self.bound, "--items", "c" + twelve),
                         (1, [f"FOCUS_REFUSED:unknown_item:c{twelve}"]))

    def test_oversized_ledger_line_is_ignored(self):
        rc, out = self.ifocus("read", self.rid, *self.bound, "--max-lines", "2")
        self.assertEqual(rc, 0, out)
        ledger = self.ledger_file(self.rid)
        with open(ledger, "a", encoding="utf-8") as fh:
            fh.write(f"L3-L{self.BIG}\nS3:0-{self.BIG}\n")
        self.assertEqual(self.show(self.rid)["COVERAGE"], "2/10")


class NotesUnitTests(unittest.TestCase):
    """lib/sitrep_focus_notes.py and served_prefix on plain values."""

    D, I = "a" * 64, "b" * 16

    def test_round_trip(self):
        for through, rows in ((fn.EOF, []), ((3, 7), [("L1-L2", "a | b"), ("L3@0-7", "é")])):
            found = fn.Findings(through, rows)
            data = fn.render_file(self.D, self.I, found).encode()
            self.assertEqual(fn.parse_file(data, self.D, self.I), (found, ""))
            self.assertEqual(fn.parse_file(data, "c" * 64, self.I), (None, "digest"))
            self.assertEqual(fn.parse_file(data, self.D, "c" * 16), (None, "instance"))
            for cut in range(len(data)):             # every truncation is refused
                self.assertEqual(fn.parse_file(data[:cut], self.D, self.I),
                                 (None, "unreadable"), cut)

    def test_a_stored_none_is_malformed(self):
        data = fn.render_file(self.D, self.I, fn.Findings()).encode()
        self.assertEqual(fn.parse_file(data, self.D, self.I), (None, "unreadable"))

    def test_position_order(self):
        order = [fn.NONE, (1, 0), (1, 5), (2, 0), (10, 0), fn.EOF]
        self.assertEqual(sorted(reversed(order), key=fn.pos_key), order)
        self.assertEqual(fn.parse_cursor("L10:3"), (10, 3))
        for bad in ("10:3", "L1", "L01:0", "L1:0\n", "eof", "L" + "9" * 5000 + ":0"):
            self.assertIsNone(fn.parse_cursor(bad), bad[:20])

    def _snap(self, data: bytes):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        rec = types.SimpleNamespace(id="0" * 8, capture_txt=os.path.join(d, "capture.txt"))
        return sfo.Snapshot(rec=rec, kind="present", data=data, digest=self.D,
                            total=sfo.line_count(data), instance=self.I, store_dir=d)

    def test_served_prefix(self):
        snap = self._snap(b"aaaa\n\nbbbb\ncc")
        self.assertEqual(sfo.served_prefix(snap), (1, 0))
        for whole, segs, want in (
                ([3], [], (1, 0)), ([], [(1, 2, 4)], (1, 0)), ([], [(1, 0, 1)], (1, 1)),
                ([], [(1, 1, 2)], (2, 0)), ([2], [], (4, 0)), ([], [(4, 0, 2)], fn.EOF)):
            sfo.add_served(snap, whole, segs)
            self.assertEqual(sfo.served_prefix(snap), want)
        self.assertEqual(sfo.coverage(snap)[:2], (4, []))

    def test_every_chunk_end_is_a_valid_note_cursor(self):
        wide = ("é€😀" * 8000).encode()[:69999]
        wide = wide[:wide.rindex("😀".encode())] + "😀".encode()
        wide += b"z" * (70000 - len(wide))
        data = b"\n".join([b"x" * 28000, wide, b"\xff\xfe\xc3\xe2\x82" * 200, b"",
                           b"unterminated"])
        lines = sfo.split_lines(data)
        first = {}
        for max_lines, max_bytes in ((300, 32768), (400, 24576), (400, 256)):
            snap = self._snap(data)
            at, segments = (1, 0), 0
            while at is not None:
                ch = sfo.serve_chunk(lines, *at, max_lines, max_bytes)
                first.setdefault(max_bytes, ch)
                segments += bool(ch.segments)
                sfo.add_served(snap, ch.whole, ch.segments)
                self.assertEqual(sfo.served_prefix(snap), ch.next or fn.EOF)
                if ch.next:
                    self.assertTrue(sfo.valid_cursor(lines, *ch.next), ch.next)
                at = ch.next
            self.assertGreater(segments, 0, max_bytes)
        self.assertIn(1, first[32768].whole)
        self.assertEqual((first[24576].whole, first[24576].segments[0][0]), ([], 1))


class ShowGoldenTests(NotesCase):
    """The exact, whole stdout of `focus show` per route. The `>a` skill parses
    these lines, so the text is spelled out here and never derived from the
    code that prints it."""

    TEXT = b"alpha\nbeta\ngamma\n"

    def raw_show(self, rid: str) -> str:
        buf = io.StringIO()
        with mock.patch.dict(os.environ, self.env, clear=True), \
                contextlib.redirect_stdout(buf):
            self.assertEqual(sfo.main(["show", rid, "--root", str(self.repo)]), 0)
        return buf.getvalue()

    def check(self, rid: str, data: "bytes | None", tail: str, *,
              lines: int = 0, kind: str = "present", window="agent-pick-1",
              task="t42") -> None:
        rec = self.record(rid)
        inst = hashlib.sha256(
            f"{rid}\n{rec.frozen_at}\n{rec.capture_txt}".encode()).hexdigest()[:16]
        digest = "-" if data is None else hashlib.sha256(data).hexdigest()
        self.assertEqual(
            self.raw_show(rid),
            f"FOCUS_RECORD:{rid}|{window}|{task}|{rec.frozen_at}\n"
            f"INSTANCE:{inst}\n"
            f"CAPTURE:{digest}|bytes={len(data or b'')}|lines={lines}|{kind}\n" + tail)

    def certify(self, rid: str, data: bytes, *extra: str) -> None:
        self.receipt_path(rid).write_text("\n".join(
            [f"sha256={hashlib.sha256(data).hexdigest()}", f"store={self.store()}",
             "cert=2", *extra]) + "\n")

    def reviewed_at(self, rid: str) -> str:
        text = Path(str(self.cap(rid)) + ".reviewed").read_text()
        return re.search(r"^at=(.*)$", text, re.M).group(1)

    def test_uncertified_not_reviewed(self):
        rid = self.make_record(self.TEXT)
        self.check(rid, self.TEXT, "HARVEST:uncertified\nBADGE:unharvested\n"
                   "COVERAGE:0/3\nNOTED:0|through=none\nREVIEWED:no\n", lines=3)

    def test_record_without_task(self):
        rid = self.make_record(self.TEXT)
        self.edit_record(rid, task_id="")
        self.check(rid, self.TEXT, "HARVEST:uncertified\nBADGE:unharvested\n"
                   "COVERAGE:0/3\nNOTED:0|through=none\nREVIEWED:no\n", lines=3, task="-")

    def test_empty(self):
        rid = self.make_record(b"")
        head = "HARVEST:not_needed\nBADGE:nothing\n"
        self.check(rid, b"", head + "COVERAGE:0/0\nNOTED:0|through=none\nREVIEWED:no\n",
                   kind="empty")
        self.assertEqual(self.ifocus("read", rid, *self.bind(rid))[0], 0)
        self.check(rid, b"", head + "COVERAGE:0/0|eof\nNOTED:0|through=none\nREVIEWED:no\n",
                   kind="empty")

    def test_missing(self):
        rid = self.make_record(self.TEXT)
        self.cap(rid).unlink()
        self.check(rid, None, "HARVEST:not_needed\nBADGE:nothing\nCOVERAGE:0/0\n"
                   "NOTED:0|through=none\nREVIEWED:no\n", kind="missing")

    def test_receipt_shapes(self):
        rid = self.make_record(self.TEXT)
        tail = "COVERAGE:0/3\nNOTED:0|through=none\nREVIEWED:no\n"
        self.certify(rid, self.TEXT, "links=1")
        self.check(rid, self.TEXT, "HARVEST:certified|linked\nBADGE:nothing\n" + tail, lines=3)
        self.certify(rid, self.TEXT)
        self.check(rid, self.TEXT, "HARVEST:certified|unlinked\nBADGE:unlinked\n" + tail,
                   lines=3)
        self.receipt_path(rid).write_bytes(b"\xff\xfe")
        self.check(rid, self.TEXT, "HARVEST:receipt_unreadable\n"
                   "BADGE:unknown|receipt_unreadable\n" + tail, lines=3)

    def test_links_triage_and_review(self):
        rid = self.make_record(BANNER)
        rid2 = self.make_record((FIX / "truncated_banner.txt").read_bytes(),
                                window="agent-pick-2", task="43")
        self.harvest_ok(rid)
        self.harvest_ok(rid2)
        triage = re.search(r"^triage=(c\d+)$", self.receipt_path(rid).read_text(), re.M).group(1)
        review = re.search(r"^review=(c\d+)$", self.receipt_path(rid2).read_text(), re.M).group(1)
        self.certify(rid, BANNER, "links=1", f"triage={triage}", f"review={review}")
        n = BANNER.count(b"\n")
        self.check(rid, BANNER, "HARVEST:certified|linked\nBADGE:review_pending\n"
                   f"LINK:triage|{triage}|open\nLINK:review|{review}|open\n"
                   f"COVERAGE:0/{n}\nNOTED:0|through=none\nREVIEWED:no\n", lines=n)

    def test_reviewed_noted_and_stale(self):
        rid = self.make_record(self.TEXT)
        self.certify(rid, self.TEXT, "links=1")
        head = "HARVEST:certified|linked\nBADGE:nothing\n"
        b = self.bind(rid)
        self.assertEqual(self.ifocus("read", rid, *b, "--max-lines", "2")[0], 0)
        self.note_ok(rid, b, "none", "L3:0", ["L1-L2 a finding"])
        self.check(rid, self.TEXT, head + "COVERAGE:2/3\nNOTED:1|through=L3:0\nREVIEWED:no\n",
                   lines=3)
        self.iread_all(rid, b)
        self.note_ok(rid, b, "L3:0", "eof")
        self.assertEqual(self.ifocus("complete", rid, *b, "--items", "none")[0], 0)
        done = f"REVIEWED:done|{self.reviewed_at(rid)}|items=none\n"
        self.check(rid, self.TEXT, head + "COVERAGE:3/3\nNOTED:1|through=eof\n" + done, lines=3)
        # The findings exist but cannot be read (a directory under their name).
        saved = self.findings_file(rid).read_bytes()
        self.findings_file(rid).unlink()
        self.findings_file(rid).mkdir()
        self.check(rid, self.TEXT, head + "COVERAGE:3/3\nNOTED:unreadable\n" + done, lines=3)
        self.findings_file(rid).rmdir()
        self.findings_file(rid).write_bytes(saved)
        # Same bytes, another freeze.
        self.edit_record(rid, frozen_at="2031-01-01T00:00:00Z")
        self.check(rid, self.TEXT, head + "COVERAGE:0/3\nNOTED:0|through=none\n"
                   "REVIEWED:stale|instance\n", lines=3)
        # Other bytes.
        self.rewrite_in_place(rid, b"other\n")
        self.check(rid, b"other\n", "HARVEST:uncertified\nBADGE:unharvested\nCOVERAGE:0/1\n"
                   "NOTED:0|through=none\nREVIEWED:stale|digest\n", lines=1)
        Path(str(self.cap(rid)) + ".reviewed").write_text("nonsense\n")
        self.check(rid, b"other\n", "HARVEST:uncertified\nBADGE:unharvested\nCOVERAGE:0/1\n"
                   "NOTED:0|through=none\nREVIEWED:unreadable\n", lines=1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
