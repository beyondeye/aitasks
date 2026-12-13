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

import errno
import hashlib
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / ".aitask-scripts"
sys.path.insert(0, str(SCRIPTS / "lib"))

import agent_sessions  # noqa: E402
import frozen_sitrep as fs  # noqa: E402
import sitrep_focus as sfo  # noqa: E402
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

    def test_timeout_kills_the_worker_before_release(self):
        rid = self.make_record(BANNER)
        fifo = self.fifo("apply")
        bound = self.bind(rid)
        p = self.focus_bg("harvest", rid, *bound,
                          env=self._env(fifo, AITASK_SITREP_HARVEST_TIMEOUT="2"))
        worker = int(self.wait_reached(fifo).split()[1])
        self.procs.append(worker)
        out, _ = p.communicate(timeout=120)
        self.assertEqual(p.returncode, 1, out)
        self.assertIn(f"FOCUS_FAILED:{rid}|harvest_timeout:2s", out)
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
        with self.assertRaises(subprocess.TimeoutExpired):
            # subprocess.run(timeout=) kills only the bash leader.
            subprocess.run(cmd, env=self._env(fifo), capture_output=True, timeout=2)
        worker = int(self.wait_reached(fifo).split()[1])
        self.procs.append(worker)
        self.assertTrue(pid_alive(worker))
        self.sess("lease-release", rid, "--nonce", nonce)
        holder.kill()
        holder.wait()
        self.release(fifo)
        deadline = time.monotonic() + 60
        while pid_alive(worker) and time.monotonic() < deadline:
            time.sleep(0.1)
        self.assertFalse(pid_alive(worker))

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
            r"^(FOCUS_RECORD|INSTANCE|CAPTURE|HARVEST|BADGE|LINK|COVERAGE|REVIEWED|"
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


if __name__ == "__main__":
    unittest.main(verbosity=2)
