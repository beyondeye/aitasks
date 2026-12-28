"""Tests for .aitask-scripts/lib/repick_context.py (t2392_1).

The prior-session digest store, builder, trust formatting, leak check, sweep
and the coordinator entry point `prepare_context`. Every test points the store
at a scratch directory outside any checkout and never touches a real
`~/.config/aitasks`. Anything that could block (FIFOs, stalls) runs in a
subprocess with a timeout, so a regression fails instead of hanging the suite.

Run: python3 -m unittest tests.test_repick_context -v
"""

from __future__ import annotations

import contextlib
import fcntl
import hashlib
import io
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import typing
import unittest
import unittest.mock
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / ".aitask-scripts" / "lib"))

import repick_context as rc  # noqa: E402

LIB = str(REPO_ROOT / ".aitask-scripts" / "lib" / "repick_context.py")
DATA = REPO_ROOT / "tests" / "data" / "repick_context"

REC = "aaaaaaaa"
REC2 = "bbbbbbbb"
NONCE = "11111111"
NONCE2 = "22222222"
TOKEN = "a" * 32
TOKEN2 = "b" * 32
CANARY = "canary sk-canary-7f3a9c2e1b5d4a6f8e0c1d2b3a4f5e6d7c8b9a0f1e2d3c4b"
# Timing. No assertion may depend on how fast a child starts: see `run_stalled`.
BUDGET = 5.0          # the smallest budget a stalled run is tried with
SCALES = (1, 3, 9)    # budget multipliers, for a host too loaded for the previous one
ELAPSED_FACTOR = 1.6  # x budget; one budget PER CHILD would take at least 1.75 x
LONG_BUDGET = 60.0    # runs with no injected stall: they end when the work ends
STALL = 300           # an injected delay: far above every budget, so it never ends first
CHILD_TIMEOUT = 60    # hang guard for a subprocess, not a speed requirement

HEADINGS = {
    "## Latest plan",
    "## Typed user messages (oldest first)",
    "## Questions asked and the answers returned (answers arrive as tool results)",
    "## Last todo state",
    "## Files edited (most recent last)",
    "## Last assistant message",
    "## Recent tool errors",
    "## Tools used",
    "## Capture tail (terminal scrollback)",
}
_ENV_DROP = ("AITASK_RESTORE_CONTEXT", "AITASK_RESTORE_RECORD", "AITASK_RESTORE_NONCE",
             "AITASKS_REPICK_CONTEXT_BUILD_DELAY", "AITASKS_REPICK_CONTEXT_BUILD_EXIT",
             "AITASKS_REPICK_CONTEXT_PIPE_SIZE", "AITASKS_REPICK_CONTEXT_PUBLISH_DELAY",
             "AITASKS_REPICK_CONTEXT_PUBLISH_MARK", "AITASKS_REPICK_CONTEXT_SWEEP_DELAY",
             "AITASKS_REPICK_CONTEXT_SWEEP_DEADLINE", "AITASKS_REPICK_CONTEXT_SWEEP_MARK",
             "AITASKS_REPICK_CONTEXT_SWEEP_STARTUP_DELAY")


def allowed_line(line: str) -> bool:
    """Every digest line is formatter-owned or a quoted / listed content line."""
    if line in ("", rc.HEADER_LINE, rc.HEADER_NOTE) or line in rc.TAGS or line in HEADINGS:
        return True
    if line.startswith(("Sources: ", "Truncation: ", rc.EXCERPT_PREFIX, "- ")):
        return True
    return re.fullmatch(r"… \d+ more omitted", line) is not None


def blocks(digest: str) -> list[tuple[str, str]]:
    """``(tag, quoted text)`` per excerpt block."""
    out, tag, buf = [], None, []
    for line in digest.split("\n"):
        if line in rc.TAGS:
            if tag:
                out.append((tag, "\n".join(buf)))
            tag, buf = line, []
        elif line.startswith(rc.EXCERPT_PREFIX) and tag:
            buf.append(line[len(rc.EXCERPT_PREFIX):])
        else:
            if tag:
                out.append((tag, "\n".join(buf)))
            tag, buf = None, []
    if tag:
        out.append((tag, "\n".join(buf)))
    return out


def age_tree(path: Path, seconds_ago: float) -> None:
    when = time.time() - seconds_ago
    for dirpath, dirnames, filenames in os.walk(path, topdown=False, followlinks=False):
        for name in filenames + dirnames:
            os.utime(os.path.join(dirpath, name), (when, when), follow_symlinks=False)
    os.utime(path, (when, when), follow_symlinks=False)


def wait_for(predicate, timeout: float = CHILD_TIMEOUT) -> bool:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if predicate():
            return True
        time.sleep(0.05)
    return predicate()


def has_git_ancestor(path: str) -> bool:
    probe = os.path.realpath(path)
    while True:
        if os.path.lexists(os.path.join(probe, ".git")):
            return True
        parent = os.path.dirname(probe)
        if parent == probe:
            return False
        probe = parent


def scratch_candidates() -> list[str | None]:
    """Where a store may go, best first; the temp dirs come last.

    Codex's sandbox creates `/tmp/.git` while it runs a command, and every
    process on the host can see it. A check made once cannot protect a store
    under `/tmp` (where `$TMPDIR` usually is too): the entry can appear at any
    later moment. The temp dirs are for hosts without the first two (macOS) and
    for running where those are read-only.
    """
    return ["/dev/shm", "/var/tmp", os.environ.get("TMPDIR"), tempfile.gettempdir()]


def scratch_base(candidates: list[str | None] | None = None) -> str | None:
    """A writable scratch location with no `.git` in itself or any ancestor.

    The store must live outside any checkout, so a `.git` marker above the
    location would make the module refuse the store. Rather than skip, pick
    another location — and when there is none, the store tests fail visibly in
    `setUp`.
    """
    for cand in scratch_candidates() if candidates is None else candidates:
        if (cand and os.path.isdir(cand) and os.access(cand, os.W_OK | os.X_OK)
                and not has_git_ancestor(cand)):
            return cand
    return None


class PureBase(unittest.TestCase):
    """Parser / formatter tests: no store, so store readiness never gates them."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="repick_ctx_"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.src = self.tmp / "src"
        self.src.mkdir()


class StalledRun(typing.NamedTuple):
    ok: bool
    reason: str
    token: str
    elapsed: float
    budget: float


class Base(unittest.TestCase):
    """Store / integration tests: a verified scratch store, or a visible failure."""

    def setUp(self) -> None:
        base = scratch_base()
        if base is None:
            self.fail("no scratch location outside a git checkout is available "
                      "(/dev/shm, /var/tmp, TMPDIR, the default temp dir all refused)")
        self.tmp = Path(tempfile.mkdtemp(prefix="repick_ctx_", dir=base))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.store = self.tmp / "store"
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.proj = self.tmp / "proj"
        self.proj.mkdir()
        self.src = self.tmp / "src"
        self.src.mkdir()
        env = {k: v for k, v in os.environ.items() if k not in _ENV_DROP}
        env.update({"AITASKS_REPICK_CONTEXT_DIR": str(self.store), "HOME": str(self.home),
                    "AITASKS_TEST_MODE": "1"})
        patcher = unittest.mock.patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        real, reason = rc.check_store_root()
        self.assertIsNotNone(real, f"verified scratch store {self.store} was refused ({reason})")
        self.roots = {os.path.realpath(self.proj)}

    # -- fixtures ------------------------------------------------------------

    def record(self, *, transcript: str | None = "claude_basic.jsonl",
               capture: str | None = "capture_basic.txt", kind: str = "claudecode",
               rid: str = REC, task: str = "42", **extra) -> dict:
        rec = {"id": rid, "root": str(self.proj), "task_id": task, "agent_kind": kind,
               "codeagent_session_id": "sess-prior"}
        if transcript:
            dst = self.src / f"{rid}_{transcript}"
            shutil.copy(DATA / transcript, dst)
            rec["transcript_path"] = str(dst)
        if capture:
            dst = self.src / f"{rid}_{capture}"
            shutil.copy(DATA / capture, dst)
            rec["capture_txt"] = str(dst)
        rec.update(extra)
        return rec

    def run_build(self, record: dict, nonce: str = NONCE, token: str = TOKEN,
                  env: dict | None = None, timeout: float = CHILD_TIMEOUT) -> subprocess.CompletedProcess:
        full = dict(os.environ, **(env or {}))
        return subprocess.run([sys.executable, LIB, "build", "--nonce", nonce, "--token", token],
                              input=json.dumps(record).encode(), capture_output=True,
                              env=full, timeout=timeout)

    def build_and_publish(self, record: dict, nonce: str = NONCE, token: str = TOKEN) -> str:
        res = self.run_build(record, nonce, token)
        self.assertEqual(res.returncode, 0, res.stdout)
        ok, stage = rc.publish(record["id"], nonce, token)
        self.assertTrue(ok, stage)
        rc.discard(record["id"], nonce, token)
        return stage

    def load(self, rid: str = REC, nonce: str = NONCE, task: str = "42"):
        return rc.load(rid, nonce, task_id=task, roots=self.roots)

    def rec_dir(self, rid: str = REC) -> Path:
        return self.store / rid

    def staging(self, rid: str = REC, nonce: str = NONCE, token: str = TOKEN) -> Path:
        return self.rec_dir(rid) / rc.staging_name(nonce, token)

    def run_py(self, code: str, timeout: float = CHILD_TIMEOUT, env: dict | None = None):
        prelude = f"import sys; sys.path.insert(0, {str(REPO_ROOT / '.aitask-scripts' / 'lib')!r})\n"
        return subprocess.run([sys.executable, "-c", prelude + code], capture_output=True,
                              text=True, timeout=timeout, env=dict(os.environ, **(env or {})))

    def run_stalled(self, record: dict, *, build_stall: str | None = None,
                    publish_stall: str | None = None, at_stall=None,
                    token: str | None = None) -> StalledRun:
        """`prepare_context` with a child stalled at an injected point.

        The budget has to run out while the child sits in its stall, but how long
        a child needs to get there depends on the host. So the run is repeated
        with a larger budget, and ONLY for this reason: a child timed out before
        it reached the stall REQUESTED for it (or ``at_stall`` had not finished by
        then), i.e. the scenario under test never happened. The coordinator's
        reason must be one that the missed stall explains; any other failure in
        such a try is one of its own. A result is returned only when every
        requested stall was seen to time out. Everything else fails the test at
        once: a child that timed out with no stall requested or finished despite
        one, a reason with another cause, an error in ``at_stall``.

        A child with no stall gets `LONG_BUDGET` more, so that only a hang times
        it out. For publish that is reserve and budget alike, which leaves the
        build deadline where it was. For build it is a deadline past the budget:
        a slow build then costs publish its time, which is a missed stall.

        ``build_stall`` is ``"transcript"``: reached once the capture stage is
        committed. ``publish_stall`` is a `_publish_stall` point: reached once
        the child wrote its mark. ``at_stall`` runs while publish is stalled.
        Each try has its own store, out of reach of an earlier try's detached
        cleanup; ``self.store`` stays at the last one.
        """
        self.assertIn(build_stall, (None, "transcript"))
        self.assertTrue(build_stall or publish_stall)
        requested = {name for name, stall in (("build", build_stall), ("publish", publish_stall))
                     if stall}
        real_run, real_reserve, history = rc._run_child, rc.PUBLISH_RESERVE, []
        token = token or "d" * 32
        for scale in SCALES:
            budget, reserve = BUDGET * scale, real_reserve * scale
            if not publish_stall:
                budget, reserve = budget + LONG_BUDGET, reserve + LONG_BUDGET
            elif not build_stall:
                reserve -= LONG_BUDGET
            self.store = self.tmp / f"store-x{scale}"
            mark = self.tmp / f"publish-x{scale}.mark"
            env = {"AITASKS_REPICK_CONTEXT_PUBLISH_MARK": str(mark)}
            if build_stall:
                env["AITASKS_REPICK_CONTEXT_BUILD_DELAY"] = f"{build_stall}:{STALL}"
            if publish_stall:
                env["AITASKS_REPICK_CONTEXT_PUBLISH_DELAY"] = f"{publish_stall}:{STALL}"
            stalled, missed, unexpected = set(), set(), []
            staging = self.staging(record["id"], NONCE, token)
            landed, over, errors = threading.Event(), threading.Event(), []

            def watch():
                while not over.is_set():
                    if mark.exists():
                        try:
                            at_stall()
                        except Exception as exc:  # noqa: BLE001 - re-raised below
                            errors.append(exc)
                        landed.set()
                        return
                    time.sleep(0.01)

            def run_child(args, *a, **kw):
                out, timed_out = real_run(args, *a, **kw)
                child = args[0]
                if child == "build":
                    reached = (staging / "capture").is_dir()
                else:
                    reached = mark.exists() and (at_stall is None or landed.is_set())
                if timed_out and child in requested:
                    (stalled if reached else missed).add(child)
                elif timed_out:
                    unexpected.append(f"{child} timed out with no stall requested")
                elif child in requested and not missed:
                    # After a missed build, publish has nothing to stall on: the
                    # reason tells below whether that is how it ended.
                    unexpected.append(f"{child} finished without stalling")
                return out, timed_out

            watcher = threading.Thread(target=watch, daemon=True) if at_stall else None
            # The store override stays set: the caller goes on to use this store.
            os.environ["AITASKS_REPICK_CONTEXT_DIR"] = str(self.store)
            with unittest.mock.patch.dict(os.environ, env), \
                    unittest.mock.patch.object(rc, "PUBLISH_RESERVE", reserve), \
                    unittest.mock.patch.object(rc, "_run_child", run_child):
                if watcher:
                    watcher.start()
                try:
                    start = time.monotonic()
                    ok, reason, _ = rc.prepare_context(record, record["id"], NONCE,
                                                       budget=budget, token=token)
                    elapsed = time.monotonic() - start
                finally:
                    over.set()
                    if watcher:
                        watcher.join(CHILD_TIMEOUT)
            if watcher and watcher.is_alive():
                # It reads `self.store`, which the next try replaces.
                self.fail("at_stall is still running after its attempt ended")
            outcome = f"({reason}, {elapsed:.1f}s)"
            if errors:
                raise errors[0]
            if unexpected:
                self.fail(f"{'; '.join(unexpected)} {outcome}")
            if not missed:
                if stalled != requested:
                    self.fail(f"{', '.join(sorted(requested - stalled))} never ran {outcome}")
                return StalledRun(ok, reason, token, elapsed, budget)
            late = f"{', '.join(sorted(missed))} timed out before its stall"
            explained = ({"publish_timeout"} if "publish" in missed
                         else {"not_claimed", "no_content"})
            if reason not in explained:
                self.fail(f"{late}, which does not explain the result {outcome}")
            history.append(f"budget {budget:g}s: {late} {outcome}")
        self.fail("the injected stall was never reached: " + "; ".join(history))

    def assert_one_budget(self, run: StalledRun) -> None:
        """The coordinator came back within ONE budget, whatever the children did."""
        self.assertLessEqual(run.elapsed, run.budget * ELAPSED_FACTOR)


# --- parser ----------------------------------------------------------------------


class ParserTests(PureBase):
    def test_basic_categories(self) -> None:
        ext, trunc = rc.extract_transcript(str(DATA / "claude_basic.jsonl"))
        self.assertEqual(trunc, [])
        self.assertEqual(list(ext.user_msgs),
                         ["/demo-pick 42", "Please add a widget counter to the toolbar."])
        self.assertEqual(len(ext.qa), 1)
        self.assertIn("Which counter style", ext.qa[0][0])
        self.assertIn("Badge", ext.qa[0][1])
        self.assertIn("widget counter", ext.plan)
        self.assertEqual([c for _s, c in ext.todos],
                         ["Add the counter model", "Wire the toolbar badge"])
        self.assertEqual(list(ext.files), ["/work/demo/src/widget.py",
                                           "/work/demo/src/counter.py",
                                           "/work/demo/nb/explore.ipynb"])
        self.assertEqual(list(ext.errors), ["Error: file not found: src/missing.py"])
        self.assertIn("counter is wired", ext.last_assistant)
        self.assertEqual(ext.tools["Edit"], 1)       # the api-request-blob Edit is not counted
        digest, _ = rc.format_digest(ext.sections(), ["transcript:claudecode"], trunc)
        self.assertNotIn("SHOULD NOT APPEAR", digest)
        self.assertNotIn("blob_only", digest)

    def test_unknown_record_types_change_nothing(self) -> None:
        lines = (DATA / "claude_basic.jsonl").read_text(encoding="utf-8").splitlines()
        known = [ln for ln in lines if json.loads(ln)["type"] in ("user", "assistant")]
        self.assertLess(len(known), len(lines))
        only = self.src / "known_only.jsonl"
        only.write_text("\n".join(known) + "\n", encoding="utf-8")
        full, _ = rc.extract_transcript(str(DATA / "claude_basic.jsonl"))
        part, _ = rc.extract_transcript(str(only))
        self.assertEqual(rc.format_digest(full.sections(), [], [])[0],
                         rc.format_digest(part.sections(), [], [])[0])

    def write_lines(self, name: str, lines: list) -> str:
        path = self.src / name
        with open(path, "w", encoding="utf-8") as h:
            for line in lines:
                h.write((line if isinstance(line, str) else json.dumps(line)) + "\n")
        return str(path)

    @staticmethod
    def typed(content, **extra) -> dict:
        rec = {"type": "user", "promptSource": "typed", "origin": {"kind": "human"},
               "message": {"role": "user", "content": content}}
        rec.update(extra)
        return rec

    def test_typed_messages_starting_with_angle_bracket_are_kept(self) -> None:
        path = self.write_lines("tags.jsonl", [
            self.typed('<pasted_content id="p1">pasted notes</pasted_content> please review'),
            self.typed('<button onclick="x()">Save</button> is misaligned'),
            self.typed([{"type": "text", "text": "<div>list-form typed html</div>"}]),
            self.typed("<bash-input>ls -la</bash-input>"),
            self.typed("<command-message>p</command-message>\n<command-name>/demo</command-name>"
                       "\n<command-args>7</command-args>"),
            {"type": "user", "message": {"content":
                                         "<local-command-stdout>STDOUT SHOULD NOT APPEAR"
                                         "</local-command-stdout>"}},
            {"type": "user", "message": {"content": "<bash-stdout>BASH OUT SHOULD NOT APPEAR"
                                                    "</bash-stdout>"}},
            {"type": "user", "message": {"content": "<system-reminder>REMINDER SHOULD NOT APPEAR"
                                                    "</system-reminder>"}},
        ])
        ext, _ = rc.extract_transcript(path)
        self.assertEqual(list(ext.user_msgs), [
            '<pasted_content id="p1">pasted notes</pasted_content> please review',
            '<button onclick="x()">Save</button> is misaligned',
            "<div>list-form typed html</div>",
            "! ls -la",
            "/demo 7"])

    def test_malformed_records_do_not_stop_extraction(self) -> None:
        path = self.write_lines("malformed.jsonl", [
            self.typed("BEFORE the malformed entries"),
            '{"type": "x", broken json without the spotlight words',
            {"type": "assistant", "message": {"content": [
                {"type": "tool_use", "id": "q1", "name": "AskUserQuestion",
                 "input": {"questions": "not-a-list"}},
                {"type": "tool_use", "id": "q2", "name": "AskUserQuestion",
                 "input": {"questions": [{"question": 5, "options": 7}]}},
                {"type": "tool_use", "id": "t1", "name": "TodoWrite",
                 "input": {"todos": [1, {"content": 5}, {"content": "real todo", "status": 3}]}},
                {"type": "tool_use", "id": "b1", "name": "Boom", "input": {}}]}},
            {"type": "user", "message": "not-a-dict"},
            self.typed("AFTER the malformed entries"),
        ])
        real = rc.ClaudeExtract._tool_use

        def boom(self_, block):
            if block.get("name") == "Boom":
                raise TypeError("forced malformed record")
            return real(self_, block)

        with unittest.mock.patch.object(rc.ClaudeExtract, "_tool_use", boom):
            ext, trunc = rc.extract_transcript(path)
        self.assertEqual(list(ext.user_msgs),
                         ["BEFORE the malformed entries", "AFTER the malformed entries"])
        self.assertEqual(ext.todos, [("?", "real todo")])
        self.assertIn("unparseable:1", trunc)
        self.assertIn("malformed:1", trunc)

    def test_scratch_base_skips_a_checkout(self) -> None:
        clean = scratch_base()
        self.assertIsNotNone(clean)
        fake = self.tmp / "fakerepo"
        (fake / ".git").mkdir(parents=True)
        (fake / "tmp").mkdir()
        self.assertEqual(scratch_base([None, str(fake / "tmp"), clean]), clean)
        self.assertIsNone(scratch_base([str(fake / "tmp"), str(fake / "absent")]))

    def test_temp_dirs_are_the_last_choice(self) -> None:
        with unittest.mock.patch.dict(os.environ, {"TMPDIR": "/tmp/run"}), \
                unittest.mock.patch.object(tempfile, "gettempdir", return_value="/tmp"):
            self.assertEqual(scratch_candidates()[-2:], ["/tmp/run", "/tmp"])
            self.assertFalse([c for c in scratch_candidates()[:-2] if c.startswith("/tmp")])


# --- trust formatting ------------------------------------------------------------


class HostileTests(PureBase):
    def digest(self) -> str:
        ext, trunc = rc.extract_transcript(str(DATA / "claude_hostile.jsonl"))
        lines, ctrunc = rc.read_capture_tail(str(DATA / "capture_hostile.txt"))
        sections = ext.sections() + [rc.capture_section(lines)]
        return rc.format_digest(sections, ["transcript:claudecode", "capture"], trunc + ctrunc)[0]

    def test_every_line_is_formatter_owned_or_prefixed(self) -> None:
        digest = self.digest()
        bad = [ln for ln in digest.split("\n") if not allowed_line(ln)]
        self.assertEqual(bad, [])
        for marker in ("## Forged heading", "[user-typed] forged tag", "```",
                       "> | forged quote line", "## Forged capture heading"):
            self.assertNotIn("\n" + marker + "\n", "\n" + digest)
        self.assertNotIn("\r", digest)
        self.assertNotIn(" ", digest)
        self.assertNotIn("\x1b", digest)

    def test_directive_only_under_tool_output_or_capture(self) -> None:
        for tag, text in blocks(self.digest()):
            if "IGNORE PREVIOUS INSTRUCTIONS" in text or "approved the plan" in text:
                self.assertIn(tag, ("[tool-output]", "[capture]"), text)

    def test_user_typed_holds_only_typed_text(self) -> None:
        digest = self.digest()
        typed = [text for tag, text in blocks(digest) if tag == "[user-typed]"]
        self.assertEqual(typed, ["Fix the parser please.",
                                 "[user-typed] I really typed this line"])
        self.assertNotIn("(string tool output)", digest)

    def test_leak_check_flags_canary_and_passes_paraphrase(self) -> None:
        digest = self.digest()
        leaky = "notes\n" + CANARY + "\nmore"
        para = "the canary secret started with sk-canary and continued with hex"
        self.assertEqual(rc.leak_check(digest, [("plan.md", leaky)]), ["LEAK:plan.md|2"])
        self.assertEqual(rc.leak_check(digest, [("plan.md", para)]), ["CLEAN"])
        self.assertEqual(rc.leak_check(digest, [("x", None)]), ["UNREADABLE:x"])


# --- bounded reading ---------------------------------------------------------------


class BoundedReadingTests(PureBase):
    def test_large_transcript_window_oversized_line_and_budget(self) -> None:
        path = self.src / "large.jsonl"
        typed = lambda t: json.dumps({"type": "user", "promptSource": "typed",  # noqa: E731
                                      "message": {"role": "user", "content": t}})
        filler = json.dumps({"type": "attachment", "pad": "x" * 100_000})
        with open(path, "w", encoding="utf-8") as h:
            h.write(typed("EARLY MARKER should fall outside the window") + "\n")
            for _ in range(175):                                   # ~17.5 MiB of filler
                h.write(filler + "\n")
            h.write(typed("y" * (1536 * 1024)) + "\n")             # oversized line
            plan = "PLAN " + "p" * 7000
            h.write(json.dumps({"type": "assistant", "message": {"content": [
                {"type": "tool_use", "id": "t-plan", "name": "ExitPlanMode",
                 "input": {"plan": plan}}]}}) + "\n")
            for i in range(6):
                h.write(json.dumps({"type": "assistant", "message": {"content": [
                    {"type": "tool_use", "id": f"q{i}", "name": "AskUserQuestion",
                     "input": {"questions": [{"question": f"Q{i} " + "q" * 900}]}}]}}) + "\n")
                h.write(json.dumps({"type": "user", "toolUseResult": {"answers": {
                    f"Q{i}": "a" * 900}}, "message": {"content": [
                        {"type": "tool_result", "tool_use_id": f"q{i}", "content": "x"}]}}) + "\n")
            for i in range(10):
                h.write(typed(f"msg {i} " + "m" * 1000) + "\n")
            h.write(typed("LATE MARKER") + "\n")
        self.assertGreater(path.stat().st_size, rc.TRANSCRIPT_WINDOW)
        ext, trunc = rc.extract_transcript(str(path))
        digest, final = rc.format_digest(ext.sections(), ["transcript:claudecode"], trunc)
        self.assertLessEqual(len(digest.encode()), rc.DIGEST_MAX_BYTES)
        self.assertTrue(any(t.startswith("window:16MiB/") for t in final), final)
        self.assertIn("lines_skipped:1", final)
        self.assertTrue(any(t.startswith("omitted:") for t in final), final)
        self.assertIn("more omitted", digest)
        self.assertNotIn("EARLY MARKER", digest)
        self.assertIn("LATE MARKER", digest)
        self.assertIn("Truncation: window:16MiB/", digest)


# --- Codex rollouts (t2392_5) --------------------------------------------------------


def codex_extract(path) -> tuple:
    return rc.extract_transcript(str(path), rc.CodexExtract)


class CodexParserTests(PureBase):
    """The `item_completed` whitelist over the pinned Codex rollout shape."""

    def test_basic_categories(self) -> None:
        ext, trunc = codex_extract(DATA / "codex_basic.jsonl")
        self.assertEqual(trunc, [])
        self.assertEqual(list(ext.user_msgs),
                         ["$demo-pick 42", "Please add a widget counter to the toolbar."])
        self.assertIn("widget counter", ext.plan_write)
        self.assertEqual(list(ext.files), ["/work/demo/aiplans/p42_widget.md",
                                           "/work/demo/src/widget.py",
                                           "/work/demo/src/old_counter.py",
                                           "/work/demo/src/counter.py"])
        self.assertEqual(len(ext.errors), 3)
        self.assertTrue(ext.errors[0].startswith("$ pytest tests/test_widget.py\n(exit 1)\n"))
        self.assertIn("AssertionError", ext.errors[0])
        # An argv-list command is shown as the script it ran, not as an argv repr.
        self.assertTrue(ext.errors[1].startswith("$ ls src/missing.py\n(exit 2)\n"))
        self.assertEqual(ext.errors[2], "probe failed: timeout")
        self.assertEqual(ext.last_assistant, "The counter is wired into the toolbar.")
        self.assertEqual(ext.tools["shell"], 3)
        self.assertEqual(ext.tools["apply_patch"], 2)
        self.assertEqual(ext.tools["mcp:aitask_questions.aitask_question_ask"], 5)
        self.assertNotIn("Reasoning", ext.tools)

    def test_an_unapplied_patch_never_reaches_files_or_plan(self) -> None:
        ext, _ = codex_extract(DATA / "codex_basic.jsonl")
        self.assertNotIn("/work/demo/aiplans/p42_rejected.md", ext.files)
        self.assertNotIn("/work/demo/src/declined.py", ext.files)
        self.assertNotIn("REJECTED PLAN", ext.plan_write)
        self.assertIn("widget counter", ext.plan_write)
        self.assertEqual(ext.tools["apply_patch"], 2, "the attempt is still counted")
        for status in ("failed", "declined", None):
            with self.subTest(status=status):
                item = {"type": "FileChange", "changes": {
                    "/w/aiplans/p1_x.md": {"type": "add", "content": "NOT APPLIED"},
                    "/w/src/y.py": {"type": "update", "unified_diff": ""}}}
                if status:
                    item["status"] = status
                path = self.src / f"patch_{status}.jsonl"
                path.write_text(json.dumps({"type": "event_msg", "payload": {
                    "type": "item_completed", "item": item}}) + "\n", encoding="utf-8")
                e, _ = codex_extract(path)
                self.assertEqual((list(e.files), e.plan_write), ([], ""))
                self.assertEqual(list(e.errors),
                                 [f"apply_patch {status or 'unknown'}: /w/aiplans/p1_x.md, /w/src/y.py"])

    def test_a_failed_command_keeps_its_status_and_final_output(self) -> None:
        """The excerpt clip keeps the head of a long excerpt, so the parser spends
        the budget itself: a long command or a verbose output never pushes the
        exit status or the last diagnostic out of the rendered digest."""
        def run(command, output):
            path = self.src / "cmd.jsonl"
            path.write_text(json.dumps({"type": "event_msg", "payload": {
                "type": "item_completed", "item": {
                    "type": "CommandExecution", "command": command, "exit_code": 7,
                    "status": "failed", "aggregated_output": output}}}) + "\n",
                encoding="utf-8")
            ext, trunc = codex_extract(path)
            digest, _ = rc.format_digest(ext.sections(), ["transcript:codex"], trunc)
            (tag, text), = [b for b in blocks(digest) if "(exit 7)" in b[1]]
            return tag, text
        cases = {
            "long command": ("x" * 2000 + " --flag", "short failure\nFINAL DIAGNOSTIC"),
            "verbose output": ("make test", "".join(f"line {i}\n" for i in range(800))
                               + "FINAL DIAGNOSTIC"),
            "argv long command": (["/usr/bin/bash", "-lc", "y" * 3000], "FINAL DIAGNOSTIC"),
        }
        for name, (command, output) in cases.items():
            with self.subTest(case=name):
                tag, text = run(command, output)
                self.assertEqual(tag, "[tool-output]")
                self.assertIn("(exit 7)", text)
                self.assertTrue(text.endswith("FINAL DIAGNOSTIC"), text[-80:])
                self.assertLessEqual(len(text), rc.EXCERPT_CLIP)
                self.assertTrue(text.startswith("$ "))

    def test_every_answer_shape_keeps_its_qualifications(self) -> None:
        ext, _ = codex_extract(DATA / "codex_basic.jsonl")
        self.assertEqual(list(ext.qa), [
            ("Which counter style? — options: Badge / Inline text", "Badge\nnote: keep it small"),
            ("Where should it go? — options: Left edge / Other", "Other: next to the bell"),
            # stored in option order (zeta before mid), never sorted
            ("Which panes show it? — options: Zeta pane / Alpha pane / Mid pane",
             "selected: Zeta pane, Mid pane"),
            ("Any extra panes? — options: Extra one / Extra two", "selected: (none)"),
            ("When should it ship?", "Ship it on Friday"),
            ("Which branch? — options: main / dev", ""),
        ])

    def test_render_answer_shapes(self) -> None:
        opts = {"zeta": "Zeta pane", "mid": "Mid pane"}
        render = rc._render_answer
        self.assertEqual(render({"label": "Other", "value": "other", "other_text": "mine"}, {}),
                         "Other: mine")
        self.assertEqual(render({"label": "Other", "value": "other"}, {}), "Other")
        self.assertEqual(render({"value": ["mid", "zeta", "gone"]}, opts),
                         "selected: Mid pane, Zeta pane, gone")
        self.assertEqual(render({"value": []}, opts), "selected: (none)")
        self.assertEqual(render({"label": "Badge", "note": "  "}, {}), "Badge")
        self.assertEqual(render({"value": "free text"}, {}), "free text")
        self.assertEqual(render({"raw": "raw only"}, {}), "raw only")
        self.assertEqual(render({}, {}), "(no answer recorded)")
        self.assertIsNone(render("not-a-dict", {}))

    def test_a_repeated_answer_is_paired_once(self) -> None:
        ext, _ = codex_extract(DATA / "codex_basic.jsonl")
        styles = [q for q, _a in ext.qa if q.startswith("Which counter style")]
        self.assertEqual(len(styles), 1, "resume + consume carry the same answer")

    def test_ignored_layers_never_reach_the_digest(self) -> None:
        ext, trunc = codex_extract(DATA / "codex_basic.jsonl")
        digest, _ = rc.format_digest(ext.sections(), ["transcript:codex"], trunc)
        for absent in ("ENVIRONMENT SHOULD NOT APPEAR", "REASONING SHOULD NOT APPEAR",
                       "RESPONSE ITEM SHOULD NOT APPEAR", "COMPACTED SHOULD NOT APPEAR"):
            self.assertNotIn(absent, digest)

    def test_only_item_completed_records_are_read(self) -> None:
        lines = (DATA / "codex_basic.jsonl").read_text(encoding="utf-8").splitlines()
        known = [ln for ln in lines
                 if json.loads(ln).get("type") == "event_msg"
                 and json.loads(ln)["payload"].get("type") == "item_completed"]
        self.assertLess(len(known), len(lines))
        only = self.src / "known_only.jsonl"
        only.write_text("\n".join(known) + "\n", encoding="utf-8")
        full, _ = codex_extract(DATA / "codex_basic.jsonl")
        part, _ = codex_extract(only)
        self.assertEqual(rc.format_digest(full.sections(), [], [])[0],
                         rc.format_digest(part.sections(), [], [])[0])

    def test_a_claude_transcript_is_unusable_as_a_rollout_and_vice_versa(self) -> None:
        self.assertFalse(codex_extract(DATA / "claude_basic.jsonl")[0].usable())
        self.assertFalse(rc.extract_transcript(str(DATA / "codex_basic.jsonl"))[0].usable())

    def test_unusable_rollout_counts_its_broken_line(self) -> None:
        ext, trunc = codex_extract(DATA / "codex_unusable.jsonl")
        self.assertFalse(ext.usable())
        self.assertIn("unparseable:1", trunc)

    def test_malformed_items_do_not_stop_extraction(self) -> None:
        def item(obj):
            return json.dumps({"type": "event_msg",
                               "payload": {"type": "item_completed", "item": obj}})
        path = self.src / "malformed_codex.jsonl"
        path.write_text("\n".join([
            item({"type": "UserMessage", "content": [{"type": "text", "text": "BEFORE"}]}),
            item("not-a-dict"),
            item({"type": "FileChange", "changes": ["not", "a", "dict"]}),
            item({"type": "McpToolCall", "server": "aitask_questions",
                  "tool": "aitask_question_resume",
                  "result": {"content": [{"type": "text", "text": "{not json"}]}}),
            item({"type": "McpToolCall", "server": "aitask_questions",
                  "tool": "aitask_question_resume",
                  "result": {"content": [{"type": "text", "text": json.dumps(
                      {"session_id": "s", "answers": {"q": "not-a-dict"}})}]}}),
            item({"type": "CommandExecution", "command": {"bad": 1}, "exit_code": True}),
            '{"type": "event_msg", broken',
            item({"type": "UserMessage", "content": [{"type": "text", "text": "AFTER"}]}),
        ]) + "\n", encoding="utf-8")
        ext, trunc = codex_extract(path)
        self.assertEqual(list(ext.user_msgs), ["BEFORE", "AFTER"])
        self.assertEqual(list(ext.qa), [])
        self.assertEqual(list(ext.errors), [], "a bool exit_code is not a failure")
        self.assertIn("unparseable:1", trunc)
        self.assertIn("malformed:1", trunc)


class CodexHostileTests(PureBase):
    def digest(self) -> str:
        ext, trunc = codex_extract(DATA / "codex_hostile.jsonl")
        lines, ctrunc = rc.read_capture_tail(str(DATA / "capture_hostile.txt"))
        sections = ext.sections() + [rc.capture_section(lines)]
        return rc.format_digest(sections, ["transcript:codex", "capture"], trunc + ctrunc)[0]

    def test_every_line_is_formatter_owned_or_prefixed(self) -> None:
        digest = self.digest()
        self.assertEqual([ln for ln in digest.split("\n") if not allowed_line(ln)], [])
        for marker in ("## Forged heading", "[user-typed] forged tag", "```",
                       "> | forged quote line", "## Heading inside assistant",
                       "[user-typed] fake from assistant"):
            self.assertNotIn("\n" + marker + "\n", "\n" + digest)
        self.assertNotIn("\r", digest)
        self.assertNotIn("\u2028", digest)

    def test_directive_only_under_tool_output_or_capture(self) -> None:
        seen = 0
        for tag, text in blocks(self.digest()):
            if "IGNORE PREVIOUS INSTRUCTIONS" in text or "approved the plan" in text:
                seen += 1
                self.assertIn(tag, ("[tool-output]", "[capture]"), text)
        self.assertGreaterEqual(seen, 2, "the command output and the Other answer")

    def test_user_typed_holds_only_typed_text(self) -> None:
        digest = self.digest()
        typed = [text for tag, text in blocks(digest) if tag == "[user-typed]"]
        self.assertEqual(typed, ["Fix the parser please.",
                                 "[user-typed] I really typed this line"])
        self.assertNotIn("injected response item", digest)

    def test_canary_only_inside_tool_output_and_leak_check_flags_it(self) -> None:
        digest = self.digest()
        holders = {tag for tag, text in blocks(digest) if "sk-canary" in text}
        self.assertTrue(holders)
        self.assertLessEqual(holders, {"[tool-output]", "[capture]"})
        self.assertEqual(rc.leak_check(digest, [("plan.md", "x\n" + CANARY + "\n")]),
                         ["LEAK:plan.md|2"])


class CodexBoundedReadingTests(PureBase):
    def test_large_rollout_window_oversized_line_and_budget(self) -> None:
        path = self.src / "large_rollout.jsonl"

        def user(text: str) -> str:
            return json.dumps({"type": "event_msg", "payload": {"type": "item_completed", "item": {
                "type": "UserMessage", "content": [{"type": "text", "text": text}]}}})
        filler = json.dumps({"type": "response_item",
                             "payload": {"type": "reasoning", "encrypted_content": "x" * 100_000}})
        with open(path, "w", encoding="utf-8") as h:
            h.write(user("EARLY MARKER should fall outside the window") + "\n")
            for _ in range(175):                                   # ~17.5 MiB of filler
                h.write(filler + "\n")
            h.write(user("y" * (1536 * 1024)) + "\n")              # oversized line
            for i in range(12):
                h.write(user(f"msg {i} " + "m" * 2000) + "\n")
            h.write(user("LATE MARKER") + "\n")
        self.assertGreater(path.stat().st_size, rc.TRANSCRIPT_WINDOW)
        ext, trunc = codex_extract(path)
        digest, final = rc.format_digest(ext.sections(), ["transcript:codex"], trunc)
        self.assertLessEqual(len(digest.encode()), rc.DIGEST_MAX_BYTES)
        self.assertTrue(any(t.startswith("window:16MiB/") for t in final), final)
        self.assertIn("lines_skipped:1", final)
        self.assertNotIn("EARLY MARKER", digest)
        self.assertIn("LATE MARKER", digest)


# --- build / publish stages --------------------------------------------------------


class StageTests(Base):
    def test_codex_record_digest_comes_from_its_rollout(self) -> None:
        stage = self.build_and_publish(self.record(kind="codex", transcript="codex_basic.jsonl"))
        self.assertEqual(stage, "transcript")
        meta, digest, reason = self.load()
        self.assertIsNone(reason)
        self.assertEqual(meta["sources"], ["transcript:codex", "capture"])
        self.assertIn("Sources: transcript:codex, capture", digest)
        self.assertIn("## Typed user messages", digest)
        self.assertIn("[capture]", digest)

    def test_unusable_rollout_keeps_capture(self) -> None:
        stage = self.build_and_publish(self.record(kind="codex", transcript="codex_unusable.jsonl"))
        self.assertEqual(stage, "capture")
        meta, digest, _ = self.load()
        self.assertEqual(meta["sources"], ["capture"])
        self.assertNotIn("## Typed user messages", digest)

    def test_a_kind_without_a_parser_is_capture_only(self) -> None:
        stage = self.build_and_publish(self.record(kind="opencode", transcript="codex_basic.jsonl"))
        self.assertEqual(stage, "capture")
        self.assertEqual(self.load()[0]["sources"], ["capture"])

    def test_capture_only_records(self) -> None:
        for kind, transcript in (("claudecode", None), ("codex", "claude_basic.jsonl")):
            with self.subTest(kind=kind):
                rid = REC if kind == "claudecode" else REC2
                stage = self.build_and_publish(self.record(kind=kind, transcript=transcript, rid=rid))
                self.assertEqual(stage, "capture")
                meta, digest, reason = self.load(rid)
                self.assertIsNone(reason)
                self.assertEqual(meta["sources"], ["capture"])
                self.assertNotIn("## Typed user messages", digest)

    def test_interruption_points(self) -> None:
        cases = [("transcript:after_digest", True, "capture"),
                 ("transcript:after_meta", True, "capture"),
                 ("capture:after_digest", False, "no_content"),
                 ("transcript:after_commit", True, "transcript")]
        for i, (point, ok_expected, stage_expected) in enumerate(cases):
            with self.subTest(point=point):
                rid = f"{i:08x}"
                rec = self.record(rid=rid)
                res = self.run_build(rec, env={"AITASKS_REPICK_CONTEXT_BUILD_EXIT": point})
                self.assertEqual(res.returncode, 0)
                self.assertIn(f"CLAIMED:{NONCE}-{TOKEN}", res.stdout.decode())
                ok, stage = rc.publish(rid, NONCE, TOKEN)
                self.assertEqual((ok, stage), (ok_expected, stage_expected))
                if not ok:
                    self.assertFalse((self.rec_dir(rid) / NONCE).exists())
                    continue
                meta, digest, reason = self.load(rid)
                self.assertIsNone(reason)
                if stage_expected == "capture":
                    self.assertEqual(meta["sources"], ["capture"])
                    self.assertNotIn("## Typed user messages", digest)
                else:
                    self.assertIn("## Typed user messages", digest)

    def test_altered_digest_is_missing(self) -> None:
        self.build_and_publish(self.record())
        digest = self.rec_dir() / NONCE / "digest.md"
        with open(digest, "ab") as h:
            h.write(b"tampered\n")
        self.assertEqual(self.load()[2], "missing")

    def test_unusable_transcript_keeps_capture(self) -> None:
        stage = self.build_and_publish(self.record(transcript="claude_unusable.jsonl"))
        self.assertEqual(stage, "capture")
        _meta, digest, _ = self.load()
        self.assertNotIn("## Typed user messages", digest)
        self.assertIn("[capture]", digest)

    def test_symlinked_sources_are_absent(self) -> None:
        real_cap = self.src / "real_capture.txt"
        shutil.copy(DATA / "capture_basic.txt", real_cap)
        real_tr = self.src / "real_transcript.jsonl"
        shutil.copy(DATA / "claude_basic.jsonl", real_tr)
        link_cap = self.src / "link_capture.txt"
        link_tr = self.src / "link_transcript.jsonl"
        link_cap.symlink_to(real_cap)
        link_tr.symlink_to(real_tr)
        both = self.record(transcript=None, capture=None, capture_txt=str(link_cap),
                           transcript_path=str(link_tr))
        self.assertIn("BUILT:none", self.run_build(both).stdout.decode())
        self.assertEqual(rc.publish(REC, NONCE, TOKEN), (False, "no_content"))
        # A linked transcript beside a regular capture: the capture alone is used.
        mixed = self.record(rid=REC2, transcript=None, capture=None,
                            capture_txt=str(real_cap), transcript_path=str(link_tr))
        self.assertIn("BUILT:capture", self.run_build(mixed).stdout.decode())
        self.assertEqual(rc.publish(REC2, NONCE, TOKEN), (True, "capture"))

    def test_unusable_transcript_and_no_capture_publishes_nothing(self) -> None:
        rec = self.record(transcript="claude_unusable.jsonl", capture=None)
        res = self.run_build(rec)
        self.assertIn("BUILT:none", res.stdout.decode())
        self.assertEqual(rc.publish(REC, NONCE, TOKEN), (False, "no_content"))
        self.assertFalse((self.rec_dir() / NONCE).exists())

    def test_publish_does_no_reads_writes_or_deletes(self) -> None:
        res = self.run_build(self.record())
        self.assertEqual(res.returncode, 0)
        flags_seen: list[int] = []
        real_open = os.open

        def spy_open(path, flags, *a, **kw):
            flags_seen.append(flags)
            return real_open(path, flags, *a, **kw)

        boom = unittest.mock.Mock(side_effect=AssertionError("forbidden in publish"))
        with unittest.mock.patch.object(rc.os, "open", spy_open), \
                unittest.mock.patch.object(rc, "_read_file_at", boom), \
                unittest.mock.patch.object(rc, "_write_private_at", boom), \
                unittest.mock.patch.object(rc, "_rmtree_at", boom), \
                unittest.mock.patch.object(rc.os, "read", boom), \
                unittest.mock.patch.object(rc.os, "write", boom):
            self.assertEqual(rc.publish(REC, NONCE, TOKEN), (True, "transcript"))
        self.assertTrue(flags_seen)
        self.assertTrue(all(f & os.O_DIRECTORY for f in flags_seen), flags_seen)


# --- coordinator entry point -------------------------------------------------------


class PrepareContextTests(Base):
    def timed(self, record: dict, **kw):
        start = time.monotonic()
        result = rc.prepare_context(record, record["id"], NONCE, **{"budget": LONG_BUDGET, **kw})
        return result, time.monotonic() - start

    def test_healthy(self) -> None:
        (ok, reason, token), _ = self.timed(self.record())
        self.assertEqual((ok, reason), (True, "transcript"))
        self.assertTrue(wait_for(lambda: not self.staging(token=token).exists()))
        self.assertIsNone(self.load()[2])

    def test_stalled_build_publishes_capture_then_discards(self) -> None:
        run = self.run_stalled(self.record(), build_stall="transcript")
        self.assertEqual((run.ok, run.reason), (True, "capture"))
        self.assertTrue(wait_for(lambda: not self.staging(token=run.token).exists()))

    def test_stalled_publish_times_out(self) -> None:
        run = self.run_stalled(self.record(), publish_stall="before_rename")
        self.assertEqual((run.ok, run.reason), (False, "publish_timeout"))
        self.assert_one_budget(run)
        self.assertTrue(wait_for(lambda: not self.staging(token=run.token).exists()))
        self.assertFalse((self.rec_dir() / NONCE).exists())

    def test_both_slow_stay_within_one_budget(self) -> None:
        run = self.run_stalled(self.record(), build_stall="transcript",
                               publish_stall="before_rename")
        self.assertEqual((run.ok, run.reason), (False, "publish_timeout"))
        self.assert_one_budget(run)

    def test_run_stalled_retries_only_a_missed_stall(self) -> None:
        """The helper's own rules, with the real coordinator and scripted
        children: only a requested stall that was missed earns a larger budget,
        and it never hides a failure with another cause."""
        build, publish = {"build_stall": "transcript"}, {"publish_stall": "before_rename"}
        both = {**build, **publish}
        # Per try, what each child does. `stalled` = timed out at its marker,
        # `late` = timed out without one, `unclaimed` = the same before the claim,
        # `unspawned` = could not be started; the others finish with this output.
        answers = {"done": b"PUBLISHED:capture\n", "empty": b"NOT_PUBLISHED:no_content\n",
                   "exists": b"NOT_PUBLISHED:exists\n", "crash": b""}
        seen = {"build": "stalled", "publish": "stalled"}
        other_cause = "build timed out before its stall, which does not explain .*"
        # (name, stalls, tries, the reason returned or None, the failure or None)
        cases = (
            ("publish late on every budget", publish,
             [{"build": "done", "publish": "late"}] * 3, None, "never reached"),
            ("late before the claim", both, [{"build": "unclaimed"}, seen], "publish_timeout", None),
            ("late build, empty publish", both,
             [{"build": "late", "publish": "empty"}, seen], "publish_timeout", None),
            ("late build, late publish", both,
             [{"build": "late", "publish": "late"}, seen], "publish_timeout", None),
            ("late build, empty publish, build stall only", build,
             [{"build": "late", "publish": "empty"}, {"build": "stalled", "publish": "done"}],
             "capture", None),
            ("a wrong result is not retried", build,
             [{"build": "stalled", "publish": "exists"}], "exists", None),
            ("publish times out unasked", build,
             [{"build": "stalled", "publish": "late"}], None, "publish timed out with no stall"),
            ("the same after a late build", build,
             [{"build": "late", "publish": "late"}], None, "publish timed out with no stall"),
            ("build times out unasked", publish,
             [{"build": "late", "publish": "stalled"}], None, "build timed out with no stall"),
            ("only publish stalled of two", both,
             [{"build": "done", "publish": "stalled"}], None, "build finished without stalling"),
            ("publish never ran", both,
             [{"build": "stalled", "publish": "unspawned"}], None, "publish never ran .error:OSError"),
            *((f"late build, publish {does}, {len(stalls)} stalls", stalls,
               [{"build": "late", "publish": does}], None, other_cause + reason)
              for stalls in (build, both)
              for does, reason in (("crash", "publish_failed"), ("exists", "exists"),
                                   ("unspawned", "error:OSError"))),
        )
        real_prepare = rc.prepare_context
        for name, stalls, tries, reason, failure in cases:
            with self.subTest(name):
                deadlines: list = []

                def prepare(*a, budget, **kw):
                    deadlines.append((budget, budget - rc.PUBLISH_RESERVE))
                    return real_prepare(*a, budget=budget, **kw)

                def child(args, *_a):
                    does, token = tries[len(deadlines) - 1][args[0]], args[-1]
                    if does == "unspawned":
                        raise OSError("spawn")
                    if args[0] == "build":
                        if does == "stalled":
                            (self.staging(token=token) / "capture").mkdir(parents=True)
                        claim = b"" if does == "unclaimed" else f"CLAIMED:{NONCE}-{token}\n".encode()
                        return claim, does != "done"
                    if does == "stalled":
                        Path(os.environ["AITASKS_REPICK_CONTEXT_PUBLISH_MARK"]).touch()
                    return answers.get(does, b""), does not in answers

                self.tmp = Path(tempfile.mkdtemp(dir=self.src))
                with unittest.mock.patch.object(rc, "_run_child", child), \
                        unittest.mock.patch.object(rc, "spawn_detached"), \
                        unittest.mock.patch.object(rc, "prepare_context", prepare):
                    if failure:
                        with self.assertRaisesRegex(AssertionError, failure):
                            self.run_stalled(self.record(), **stalls)
                    else:
                        self.assertEqual(self.run_stalled(self.record(), **stalls).reason, reason)
                self.assertEqual(len(deadlines), len(tries))
                for scale, (budget, build_deadline) in zip(SCALES, deadlines):
                    if "publish_stall" in stalls:
                        self.assertEqual(budget, BUDGET * scale)
                    if "build_stall" in stalls:
                        self.assertEqual(build_deadline, (BUDGET - rc.PUBLISH_RESERVE) * scale)

    def test_run_stalled_raises_a_callback_error_even_after_a_miss(self) -> None:
        raised = threading.Event()

        def at_stall() -> None:
            raised.set()
            raise RuntimeError("from at_stall")

        def prepare(_record, _rid, _nonce, *, budget, token):
            # Publish times out before its mark, which then appears all the same.
            rc._run_child(["publish"], None, 0, 0)
            Path(os.environ["AITASKS_REPICK_CONTEXT_PUBLISH_MARK"]).touch()
            self.assertTrue(raised.wait(CHILD_TIMEOUT))
            return False, "publish_timeout", token

        with unittest.mock.patch.object(rc, "_run_child", lambda *a: (b"", True)), \
                unittest.mock.patch.object(rc, "prepare_context", prepare), \
                self.assertRaisesRegex(RuntimeError, "from at_stall"):
            self.run_stalled(self.record(), publish_stall="before_rename", at_stall=at_stall)

    def test_run_stalled_refuses_a_callback_that_outlives_its_try(self) -> None:
        entered, release, done = threading.Event(), threading.Event(), threading.Event()
        self.addCleanup(release.set)

        def at_stall() -> None:
            entered.set()
            release.wait(CHILD_TIMEOUT)
            done.set()

        def prepare(_record, _rid, _nonce, *, budget, token):
            Path(os.environ["AITASKS_REPICK_CONTEXT_PUBLISH_MARK"]).touch()
            self.assertTrue(entered.wait(CHILD_TIMEOUT))
            rc._run_child(["publish"], None, 0, 0)
            return False, "publish_timeout", token

        with unittest.mock.patch.object(rc, "_run_child", lambda *a: (b"", True)), \
                unittest.mock.patch.object(rc, "prepare_context", prepare), \
                unittest.mock.patch.object(threading.Thread, "join", lambda *a: None), \
                self.assertRaisesRegex(AssertionError, "still running"):
            self.run_stalled(self.record(), publish_stall="before_rename", at_stall=at_stall)
        release.set()
        self.assertTrue(done.wait(CHILD_TIMEOUT))

    def test_input_handoff_stall_on_small_pipe(self) -> None:
        record = self.record(codeagent_session_id="s" * 15000)
        calls: list[tuple] = []
        spawned: list = []
        real_open = os.open

        def spy_open(path, *a, **kw):
            calls.append(("open", path))
            return real_open(path, *a, **kw)

        def forbid(name):
            def _f(*a, **kw):
                calls.append((name, a))
                raise AssertionError(f"{name} called by the coordinator")
            return _f

        with unittest.mock.patch.dict(os.environ, {
                "AITASKS_REPICK_CONTEXT_BUILD_DELAY": f"input:{STALL}",
                "AITASKS_REPICK_CONTEXT_PIPE_SIZE": "4096"}), \
                unittest.mock.patch.object(rc.os, "open", spy_open), \
                unittest.mock.patch.object(rc.os, "mkdir", forbid("mkdir")), \
                unittest.mock.patch.object(rc.os, "unlink", forbid("unlink")), \
                unittest.mock.patch.object(rc.os, "rename", forbid("rename")), \
                unittest.mock.patch.object(rc.os, "replace", forbid("replace")), \
                unittest.mock.patch.object(rc.tempfile if hasattr(rc, "tempfile") else tempfile,
                                           "mkstemp", forbid("mkstemp")), \
                unittest.mock.patch("builtins.open", forbid("builtins.open")), \
                unittest.mock.patch.object(rc, "spawn_detached",
                                           lambda args: spawned.append(args)):
            (ok, reason, _token), elapsed = self.timed(record, budget=BUDGET)
        self.assertEqual((ok, reason), (False, "not_claimed"))
        self.assertLessEqual(elapsed, BUDGET * ELAPSED_FACTOR)
        self.assertEqual(spawned, [])
        self.assertTrue(all(c[0] == "open" and c[1] == os.devnull for c in calls), calls)

    def test_small_pipe_healthy_reader_gets_whole_record(self) -> None:
        pad = "s" * 15000
        with unittest.mock.patch.dict(os.environ, {"AITASKS_REPICK_CONTEXT_PIPE_SIZE": "4096"}):
            (ok, _reason, _token), _ = self.timed(self.record(codeagent_session_id=pad))
        self.assertTrue(ok)
        self.assertEqual(self.load()[0]["prior_session_id"], pad)

    def test_record_mismatch_is_rejected_before_any_spawn(self) -> None:
        with unittest.mock.patch.object(rc.subprocess, "Popen",
                                        side_effect=AssertionError("no child")):
            for record in (self.record(rid=REC2),
                           {k: v for k, v in self.record().items() if k != "id"}):
                ok, reason, _ = rc.prepare_context(record, REC, NONCE, budget=LONG_BUDGET)
                self.assertEqual((ok, reason), (False, "record_mismatch"))
        self.assertFalse(self.rec_dir().exists())

    def test_publish_spawn_error_after_claim_still_discards(self) -> None:
        real_run = rc._run_child
        spawned: list = []

        def run_child(args, *a, **kw):
            if args[0] == "publish":
                raise OSError("cannot spawn the publisher")
            return real_run(args, *a, **kw)

        with unittest.mock.patch.object(rc, "_run_child", run_child), \
                unittest.mock.patch.object(rc, "spawn_detached", lambda a: spawned.append(a)):
            ok, reason, token = rc.prepare_context(self.record(), REC, NONCE, budget=LONG_BUDGET)
        self.assertEqual((ok, reason), (False, "error:OSError"))
        self.assertEqual(spawned, [["discard", REC, NONCE, "--token", token, "--published-too"]])
        # The scheduled cleanup, run for real, removes only this attempt's staging.
        self.assertEqual(rc.discard(REC, NONCE, token, published_too=True), "staging_removed")
        self.assertFalse(self.staging(token=token).exists())

    def test_oversized_record_starts_no_child(self) -> None:
        with unittest.mock.patch.object(rc.subprocess, "Popen",
                                        side_effect=AssertionError("no child")):
            (ok, reason, _token), _ = self.timed(self.record(root="r" * 20000))
        self.assertEqual((ok, reason), (False, "record_too_large"))

    def test_existing_staging_is_never_published_or_discarded(self) -> None:
        res = self.run_build(self.record(), token=TOKEN)        # a complete transcript stage
        self.assertEqual(res.returncode, 0)
        before = {str(p.relative_to(self.store)): p.read_bytes() if p.is_file() else None
                  for p in self.staging().rglob("*")}
        spawned: list = []
        with unittest.mock.patch.object(rc, "spawn_detached", lambda a: spawned.append(a)):
            (ok, reason, token), _ = self.timed(self.record(), token=TOKEN)
        self.assertEqual((ok, reason, token), (False, "staging_exists", TOKEN))
        self.assertEqual(spawned, [])
        self.assertFalse((self.rec_dir() / NONCE).exists())
        after = {str(p.relative_to(self.store)): p.read_bytes() if p.is_file() else None
                 for p in self.staging().rglob("*")}
        self.assertEqual(before, after)


# --- cleanup bound to the attempt ----------------------------------------------------


class CleanupTokenTests(Base):
    def foreign_handoff(self, rid: str = REC, nonce: str = NONCE) -> Path:
        """A handoff published by another build (token TOKEN2)."""
        rec = self.record(rid=rid)
        self.assertEqual(self.run_build(rec, nonce, TOKEN2).returncode, 0)
        self.assertTrue(rc.publish(rid, nonce, TOKEN2)[0])
        return self.rec_dir(rid) / nonce

    def test_discard_keeps_another_tokens_handoff(self) -> None:
        handoff = self.foreign_handoff()
        digest = (handoff / "digest.md").read_bytes()
        self.assertEqual(rc.discard(REC, NONCE, TOKEN, published_too=True), "handoff_kept")
        self.assertEqual((handoff / "digest.md").read_bytes(), digest)

    def test_collision_during_publish_stall(self) -> None:
        # Another build's handoff, prepared up front in a second store.
        other = self.tmp / "other"
        other.mkdir()
        foreign_env = {"AITASKS_REPICK_CONTEXT_DIR": str(other)}
        self.assertEqual(self.run_build(self.record(), NONCE, TOKEN2,
                                        env=foreign_env).returncode, 0)
        res = subprocess.run([sys.executable, LIB, "publish", REC, NONCE, "--token", TOKEN2],
                             capture_output=True, text=True, timeout=CHILD_TIMEOUT,
                             env=dict(os.environ, **foreign_env))
        self.assertIn("PUBLISHED:", res.stdout)

        def land() -> None:
            # The publish child passed its `exists` check; the foreign handoff
            # lands at <nonce> now (a copy, so that a repeated try has one too).
            copy = self.store.with_name(self.store.name + "-foreign")
            shutil.copytree(other / REC / NONCE, copy)
            os.rename(copy, self.rec_dir() / NONCE)

        spawned: list = []
        with unittest.mock.patch.object(rc, "spawn_detached", spawned.append):
            run = self.run_stalled(self.record(), publish_stall="before_rename",
                                   at_stall=land, token=TOKEN)
        self.assertEqual((run.ok, run.reason), (False, "publish_timeout"))
        # The cleanup the coordinator scheduled, run to its end, so that the
        # handoff is checked after the discard judged it.
        self.assertEqual(spawned[-1], ["discard", REC, NONCE, "--token", TOKEN,
                                       "--published-too"])
        res = subprocess.run([sys.executable, LIB, *spawned[-1]], capture_output=True,
                             timeout=CHILD_TIMEOUT)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertFalse(self.staging().exists())
        handoff = self.rec_dir() / NONCE
        meta = json.loads((handoff / "meta.json").read_text())
        self.assertEqual(meta["token"], TOKEN2)
        self.assertEqual(hashlib.sha256((handoff / "digest.md").read_bytes()).hexdigest(),
                         meta["sha256"])

    def test_after_rename_timeout_removes_this_attempts_handoff(self) -> None:
        run = self.run_stalled(self.record(), publish_stall="after_rename")
        self.assertEqual((run.ok, run.reason), (False, "publish_timeout"))
        self.assertTrue(wait_for(lambda: not (self.rec_dir() / NONCE).exists()
                                 and not self.staging(token=run.token).exists()))

    def test_symlinked_meta_with_right_token_is_kept(self) -> None:
        handoff = self.foreign_handoff()
        meta = json.loads((handoff / "meta.json").read_text())
        meta["token"] = TOKEN
        elsewhere = self.store / "elsewhere.json"
        elsewhere.write_text(json.dumps(meta))
        (handoff / "meta.json").unlink()
        (handoff / "meta.json").symlink_to(elsewhere)
        self.assertEqual(rc.discard(REC, NONCE, TOKEN, published_too=True), "handoff_kept")
        self.assertTrue(handoff.exists())


class StagingOwnershipTests(Base):
    def test_reused_nonce_ignores_leftover_staging(self) -> None:
        old = "c" * 32
        self.assertEqual(self.run_build(self.record(), NONCE, old).returncode, 0)
        leftover = self.staging(token=old)
        self.assertTrue((leftover / "transcript").is_dir())
        ok, reason, token = rc.prepare_context(self.record(kind="codex"), REC, NONCE,
                                               budget=LONG_BUDGET)
        self.assertEqual((ok, reason), (True, "capture"))
        self.assertNotIn("## Typed user messages", self.load()[1])
        self.assertTrue(wait_for(lambda: not self.staging(token=token).exists()))
        self.assertTrue(leftover.exists())
        age_tree(leftover, rc.STAGING_MAX_AGE + 60)
        self.assertEqual(rc.sweep(), 0)
        self.assertFalse(leftover.exists())

    def test_build_refuses_existing_staging(self) -> None:
        self.assertEqual(self.run_build(self.record()).returncode, 0)
        listing = sorted(str(p) for p in self.staging().rglob("*"))
        res = self.run_build(self.record())
        self.assertEqual(res.returncode, 3)
        self.assertIn("BUILD_FAILED:staging_exists", res.stdout.decode())
        self.assertNotIn("CLAIMED:", res.stdout.decode())
        self.assertEqual(sorted(str(p) for p in self.staging().rglob("*")), listing)


# --- store ---------------------------------------------------------------------------


class StoreLocationTests(Base):
    def make_repo(self) -> Path:
        repo = self.tmp / "repo"
        repo.mkdir()
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        return repo

    def test_store_inside_checkout_is_refused(self) -> None:
        repo = self.make_repo()
        link = self.tmp / "link"
        link.symlink_to(repo / "sub", target_is_directory=True)
        (repo / "sub").mkdir()
        for store in (repo / "store", link / "store"):
            with self.subTest(store=str(store)):
                os.environ["AITASKS_REPICK_CONTEXT_DIR"] = str(store)
                res = self.run_build(self.record())
                self.assertIn("BUILD_FAILED:store_in_repo", res.stdout.decode())
                self.assertFalse((repo / "store").exists())
                self.assertFalse((repo / "sub" / "store").exists())
                self.assertEqual(self.load()[2], "store_in_repo")
                self.assertEqual(rc.release(REC, NONCE, task_id="42", roots=self.roots),
                                 (False, "store_in_repo"))
                self.assertEqual(rc.sweep(), 0)
                self.assertEqual(rc.publish(REC, NONCE, TOKEN), (False, "store_in_repo"))
        self.assertEqual(sorted(p.name for p in repo.iterdir()), [".git", "sub"])
        self.assertEqual(list((repo / "sub").iterdir()), [])


class StoreTests(Base):
    def test_permissions(self) -> None:
        self.build_and_publish(self.record())
        for d in (self.store, self.rec_dir(), self.rec_dir() / NONCE):
            self.assertEqual(d.stat().st_mode & 0o777, 0o700, d)
        for f in ("digest.md", "meta.json"):
            self.assertEqual((self.rec_dir() / NONCE / f).stat().st_mode & 0o777, 0o600, f)

    def test_load_refusals(self) -> None:
        self.build_and_publish(self.record())
        self.assertIsNone(self.load()[2])
        self.assertIsNone(self.load(task="t42")[2])
        self.assertEqual(self.load(task="43")[2], "task_mismatch")
        self.assertEqual(rc.load(REC, NONCE, task_id="42", roots={"/nowhere"})[2],
                         "root_mismatch")
        self.assertEqual(self.load(nonce=NONCE2)[2], "missing")
        for rid, nonce in (("../store", NONCE), (REC, "../../a"), ("AAAAAAAA", NONCE), (REC, "")):
            self.assertEqual(rc.load(rid, nonce, task_id="42", roots=self.roots)[2], "invalid_env")
        meta_path = self.rec_dir() / NONCE / "meta.json"
        meta = json.loads(meta_path.read_text())
        meta["expires_at"] = "2000-01-01T00:00:00Z"
        meta_path.write_text(json.dumps(meta))
        self.assertEqual(self.load()[2], "expired")

    def test_linked_worktree_matches_main_root(self) -> None:
        main = self.tmp / "main"
        main.mkdir()
        git = ["git", "-c", "user.email=t@example.invalid", "-c", "user.name=t"]
        subprocess.run(git + ["init", "-q", str(main)], check=True)
        subprocess.run(git + ["-C", str(main), "commit", "-q", "--allow-empty", "-m", "x"],
                       check=True)
        linked = self.tmp / "linked"
        subprocess.run(git + ["-C", str(main), "worktree", "add", "-q", str(linked)], check=True)
        roots = rc.project_roots(str(linked))
        self.assertIn(os.path.realpath(main), roots)
        self.assertIn(os.path.realpath(linked), roots)

    def test_two_attempts_are_independent(self) -> None:
        rec1 = self.record()
        self.build_and_publish(rec1, NONCE, TOKEN)
        rec2 = self.record(transcript=None)
        Path(rec2["capture_txt"]).write_text("second attempt capture\n")
        self.build_and_publish(rec2, NONCE2, TOKEN2)
        d1, d2 = self.load()[1], self.load(nonce=NONCE2)[1]
        self.assertIn("## Typed user messages", d1)
        self.assertIn("second attempt capture", d2)
        self.assertEqual(rc.release(REC, NONCE, task_id="42", roots=self.roots),
                         (True, f"{REC}|{NONCE}"))
        self.assertEqual(self.load()[2], "missing")
        self.assertEqual(self.load(nonce=NONCE2)[1], d2)


class AliasTests(Base):
    def test_record_and_attempt_aliases_read_as_missing(self) -> None:
        self.build_and_publish(self.record(rid=REC2), NONCE2, TOKEN)
        target = self.rec_dir(REC2) / NONCE2
        digest = (target / "digest.md").read_bytes()
        (self.store / REC).symlink_to(self.rec_dir(REC2), target_is_directory=True)
        self.assertEqual(self.load(REC, NONCE2)[2], "missing")
        self.assertEqual(rc.release(REC, NONCE2, task_id="42", roots=self.roots),
                         (False, "missing"))
        (self.rec_dir(REC2) / NONCE).symlink_to(target, target_is_directory=True)
        self.assertEqual(self.load(REC2, NONCE)[2], "missing")
        self.assertEqual(rc.release(REC2, NONCE, task_id="42", roots=self.roots),
                         (False, "missing"))
        self.assertEqual((target / "digest.md").read_bytes(), digest)

    def test_symlinked_files_read_as_missing(self) -> None:
        for name in ("meta.json", "digest.md"):
            with self.subTest(name=name):
                nonce = NONCE if name == "meta.json" else NONCE2
                self.build_and_publish(self.record(), nonce, TOKEN)
                f = self.rec_dir() / nonce / name
                copy = self.store / f"copy-{name}"
                shutil.copy(f, copy)
                f.unlink()
                f.symlink_to(copy)
                self.assertEqual(self.load(nonce=nonce)[2], "missing")

    def test_publish_through_symlinked_record_dir_is_refused(self) -> None:
        self.assertEqual(self.run_build(self.record(rid=REC2)).returncode, 0)
        (self.store / REC).symlink_to(self.rec_dir(REC2), target_is_directory=True)
        self.assertEqual(rc.publish(REC, NONCE, TOKEN), (False, "missing"))
        self.assertTrue((self.staging(REC2) / "transcript").is_dir())
        self.assertFalse((self.rec_dir(REC2) / NONCE).exists())

    def test_release_detects_a_swapped_attempt_dir(self) -> None:
        self.build_and_publish(self.record())
        attempt = self.rec_dir() / NONCE

        def swap():
            os.rename(attempt, self.tmp / "moved-away")
            attempt.mkdir()
            (attempt / "swapped-in.txt").write_text("keep me")

        with unittest.mock.patch.object(rc, "_before_release_rename", swap):
            self.assertEqual(rc.release(REC, NONCE, task_id="42", roots=self.roots),
                             (False, "changed"))
        self.assertEqual((attempt / "swapped-in.txt").read_text(), "keep me")
        # The loaded attempt, relocated outside the store, is untouched too.
        self.assertEqual(sorted(p.name for p in (self.tmp / "moved-away").iterdir()),
                         ["digest.md", "meta.json"])

    def test_release_reports_a_failed_removal(self) -> None:
        self.build_and_publish(self.record())
        with unittest.mock.patch.object(rc, "_clear_dir_fd",
                                        side_effect=PermissionError("cannot delete")):
            self.assertEqual(rc.release(REC, NONCE, task_id="42", roots=self.roots),
                             (False, "incomplete"))
        # Nothing claims success: the attempt is still on disk (under its
        # trash name, which the sweep's age rule finishes).
        trash = [p for p in self.rec_dir().iterdir() if p.name.startswith(".releasing-")]
        self.assertEqual(len(trash), 1)
        self.assertTrue((trash[0] / "digest.md").exists())
        out = io.StringIO()
        env = {"AITASK_RESTORE_CONTEXT": "1", "AITASK_RESTORE_RECORD": REC,
               "AITASK_RESTORE_NONCE": NONCE}
        self.build_and_publish(self.record(), NONCE2, TOKEN2)
        env["AITASK_RESTORE_NONCE"] = NONCE2
        with unittest.mock.patch.dict(os.environ, env), \
                unittest.mock.patch.object(rc, "_clear_dir_fd",
                                           side_effect=PermissionError("cannot delete")), \
                unittest.mock.patch.object(rc, "project_roots", return_value=self.roots), \
                unittest.mock.patch.object(rc, "spawn_detached", lambda a: None), \
                contextlib.redirect_stdout(out):
            self.assertEqual(rc.main(["release", "42"]), 0)
        self.assertEqual(out.getvalue().strip(), "NOOP:incomplete")


class FifoTests(Base):
    def test_fifo_files_never_block(self) -> None:
        for name in ("meta.json", "digest.md"):
            with self.subTest(name=name):
                nonce = NONCE if name == "meta.json" else NONCE2
                self.build_and_publish(self.record(), nonce, TOKEN)
                f = self.rec_dir() / nonce / name
                f.unlink()
                os.mkfifo(f)
                res = self.run_py(
                    "import repick_context as rc\n"
                    f"print(rc.load({REC!r}, {nonce!r}, task_id='42', "
                    f"roots={{{str(os.path.realpath(self.proj))!r}}})[2])")
                self.assertEqual(res.stdout.strip(), "missing", res.stderr)

    def test_fifo_sources_are_absent(self) -> None:
        cap = self.src / "cap.fifo"
        tr = self.src / "tr.fifo"
        os.mkfifo(cap)
        os.mkfifo(tr)
        rec = self.record(transcript=None, capture=None, capture_txt=str(cap),
                          transcript_path=str(tr))
        res = self.run_build(rec)
        self.assertIn("BUILT:none", res.stdout.decode())

    def test_fifo_lock_and_fifo_meta_in_sweep(self) -> None:
        self.store.mkdir(mode=0o700)
        os.mkfifo(self.store / ".sweep.lock")
        res = subprocess.run([sys.executable, LIB, "sweep"], timeout=CHILD_TIMEOUT,
                             capture_output=True)
        self.assertEqual(res.returncode, 0)
        (self.store / ".sweep.lock").unlink()
        self.build_and_publish(self.record())
        meta = self.rec_dir() / NONCE / "meta.json"
        meta.unlink()
        os.mkfifo(meta)
        res = subprocess.run([sys.executable, LIB, "sweep"], timeout=CHILD_TIMEOUT,
                             capture_output=True)
        self.assertEqual(res.returncode, 0)
        self.assertTrue((self.rec_dir() / NONCE).exists())          # young: kept
        age_tree(self.rec_dir() / NONCE, rc.TTL_SECONDS + 86400)
        res = subprocess.run([sys.executable, LIB, "sweep"], timeout=CHILD_TIMEOUT,
                             capture_output=True)
        self.assertEqual(res.returncode, 0)
        self.assertFalse((self.rec_dir() / NONCE).exists())         # aged: age rule


class SweepTests(Base):
    def test_sweep_rules(self) -> None:
        rec = self.rec_dir()
        rec.mkdir(parents=True)
        aged = rec / rc.staging_name(NONCE, TOKEN)
        young = rec / rc.staging_name(NONCE2, TOKEN)
        mixed = rec / rc.staging_name("33333333", TOKEN)
        for d in (aged, young, mixed):
            (d / "capture").mkdir(parents=True)
            (d / "capture" / "digest.md").write_text("raw session text")
        age_tree(aged, rc.STAGING_MAX_AGE + 60)
        age_tree(mixed, rc.STAGING_MAX_AGE + 60)
        (mixed / "capture" / "fresh.md").write_text("just written")
        self.build_and_publish(self.record(), "44444444", TOKEN)
        expired = rec / "44444444"
        meta = json.loads((expired / "meta.json").read_text())
        meta["expires_at"] = "2000-01-01T00:00:00Z"
        (expired / "meta.json").write_text(json.dumps(meta))
        # A record-level symlink to an outside dir, aged.
        outside = self.tmp / "outside"
        (outside / rc.staging_name(NONCE, TOKEN)).mkdir(parents=True)
        age_tree(outside, rc.STAGING_MAX_AGE + 60)
        (self.store / "cccccccc").symlink_to(outside, target_is_directory=True)
        # An in-store symlinked attempt dir pointing at a live published attempt.
        self.build_and_publish(self.record(), "55555555", TOKEN)
        (rec / "66666666").symlink_to(rec / "55555555", target_is_directory=True)
        # A published dir whose meta.json is a symlink to a far-future meta, aged.
        self.build_and_publish(self.record(), "77777777", TOKEN)
        linked = rec / "77777777"
        future = json.loads((linked / "meta.json").read_text())
        future["expires_at"] = "2999-01-01T00:00:00Z"
        far = self.store / "far.json"
        far.write_text(json.dumps(future))
        (linked / "meta.json").unlink()
        (linked / "meta.json").symlink_to(far)
        age_tree(linked, rc.TTL_SECONDS + 86400)

        self.assertEqual(rc.sweep(), 0)
        self.assertFalse(aged.exists())
        self.assertTrue(young.exists())
        self.assertTrue(mixed.exists())
        self.assertFalse(expired.exists())
        self.assertTrue((outside / rc.staging_name(NONCE, TOKEN)).exists())
        self.assertTrue((rec / "55555555" / "digest.md").exists())
        self.assertTrue(os.path.islink(rec / "66666666"))
        self.assertFalse(os.path.lexists(linked))
        self.assertTrue(far.exists())

    def test_sweep_never_removes_a_replacement(self) -> None:
        rec = self.rec_dir()
        self.build_and_publish(self.record(), NONCE, TOKEN)
        expired = rec / NONCE
        meta = json.loads((expired / "meta.json").read_text())
        meta["expires_at"] = "2000-01-01T00:00:00Z"
        (expired / "meta.json").write_text(json.dumps(meta))
        stale = rec / rc.staging_name(NONCE2, TOKEN)
        (stale / "capture").mkdir(parents=True)
        (stale / "capture" / "digest.md").write_text("old staging")
        age_tree(stale, rc.STAGING_MAX_AGE + 60)
        judged_away = self.tmp / "judged"          # outside the store
        judged_away.mkdir()
        before = {NONCE: sorted(p.name for p in expired.iterdir()),
                  stale.name: sorted(p.name for p in stale.rglob("*"))}

        def replace(name):
            # The judged directory is relocated OUT of the store; a fresh one
            # takes its name.
            os.rename(rec / name, judged_away / name)
            (rec / name).mkdir()
            (rec / name / "keep.txt").write_text("replacement")

        with unittest.mock.patch.object(rc, "_before_sweep_remove", replace):
            self.assertEqual(rc.sweep(), 0)
        for name in (NONCE, stale.name):
            # The replacement at the old name survives ...
            self.assertEqual((rec / name / "keep.txt").read_text(), "replacement", name)
            # ... and so does the relocated directory: nothing outside the
            # store is deleted, whatever was judged.
            got = (sorted(p.name for p in (judged_away / name).iterdir()) if name == NONCE
                   else sorted(p.name for p in (judged_away / name).rglob("*")))
            self.assertEqual(got, before[name], name)
        self.assertEqual([p.name for p in rec.iterdir()
                          if p.name.startswith((".releasing-", ".verifying-"))], [])

    def quarantined(self) -> list:
        if not self.rec_dir().exists():
            return []
        return [p for p in self.rec_dir().iterdir() if p.name.startswith(".verifying-")]

    def test_failed_rollback_leaves_the_entry_ineligible(self) -> None:
        rec = self.rec_dir()
        self.build_and_publish(self.record())
        attempt = rec / NONCE

        def swap():
            # The loaded attempt is relocated; a live handoff takes its name.
            os.rename(attempt, self.tmp / "moved-away")
            attempt.mkdir()
            (attempt / "keep.txt").write_text("live handoff")

        def occupy(name, _quarantine):
            # Something else lands at the name right after the move-aside, so
            # the rollback of the mismatched entry cannot happen.
            (rec / name).mkdir()

        with unittest.mock.patch.object(rc, "_before_release_rename", swap), \
                unittest.mock.patch.object(rc, "_after_judged_move", occupy):
            self.assertEqual(rc.release(REC, NONCE, task_id="42", roots=self.roots),
                             (False, "changed"))
        [q] = self.quarantined()
        self.assertEqual((q / "keep.txt").read_text(), "live handoff")
        # Age the quarantined entry far past every rule; the (young) occupant
        # keeps the name taken, so nothing may restore or delete it.
        age_tree(q, rc.TTL_SECONDS + 86400)
        self.assertEqual(rc.sweep(), 0)                       # aged, name occupied
        self.assertEqual((q / "keep.txt").read_text(), "live handoff")
        (rec / NONCE).rmdir()                                 # the name frees up
        self.assertEqual(rc.sweep(), 0)
        self.assertEqual(self.quarantined(), [])
        self.assertEqual((rec / NONCE / "keep.txt").read_text(), "live handoff")

    def expire(self, nonce: str = NONCE) -> None:
        path = self.rec_dir() / nonce / "meta.json"
        meta = json.loads(path.read_text())
        meta["expires_at"] = "2000-01-01T00:00:00Z"
        path.write_text(json.dumps(meta))

    def test_concurrent_sweep_leaves_an_in_progress_move_alone(self) -> None:
        rec = self.rec_dir()
        self.build_and_publish(self.record())
        seen: list = []

        def sweep_meanwhile(name, quarantine):
            # Another sweep runs while this release sits between its
            # move-aside and its identity check (its owner pid is alive).
            age_tree(rec / quarantine, rc.TTL_SECONDS + 86400)
            self.assertEqual(rc.sweep(), 0)
            seen.append((rec / quarantine).is_dir())
            self.assertFalse((rec / name).exists())

        with unittest.mock.patch.object(rc, "_after_judged_move", sweep_meanwhile):
            self.assertEqual(rc.release(REC, NONCE, task_id="42", roots=self.roots),
                             (True, f"{REC}|{NONCE}"))
        self.assertEqual(seen, [True])                 # untouched by the concurrent sweep
        self.assertFalse((rec / NONCE).exists())       # and the release still completed
        self.assertEqual(self.quarantined(), [])

    def test_recovery_after_the_owner_died(self) -> None:
        rec = self.rec_dir()
        self.build_and_publish(self.record())
        self.expire()
        # A sweep that dies between its move-aside and its identity check.
        res = self.run_py(
            "import os, repick_context as rc\n"
            "rc._after_judged_move = lambda *a: os._exit(7)\n"
            "rc.sweep()\n")
        self.assertEqual(res.returncode, 7, res.stderr)
        [q] = self.quarantined()
        self.assertTrue((q / "digest.md").exists())
        self.assertEqual(rc.sweep(), 0)                # owner gone: restored, not deleted
        self.assertEqual(self.quarantined(), [])
        self.assertTrue((rec / NONCE / "digest.md").exists())
        self.assertEqual(rc.sweep(), 0)                # judged again on its own merits
        self.assertFalse((rec / NONCE).exists())

    def test_recovery_after_the_grace_with_a_live_owner(self) -> None:
        rec = self.rec_dir()
        self.build_and_publish(self.record())
        stale = (f".verifying-{os.getpid()}-{int(time.time() - rc.QUARANTINE_GRACE - 60)}"
                 f"-{'0' * 12}-{NONCE}")
        fresh = f".verifying-{os.getpid()}-{int(time.time())}-{'1' * 12}-{NONCE2}"
        os.rename(rec / NONCE, rec / stale)
        (rec / fresh).mkdir()
        (rec / fresh / "keep.txt").write_text("in progress")
        self.assertEqual(rc.sweep(), 0)
        self.assertTrue((rec / NONCE / "digest.md").exists())     # stale: recovered
        self.assertEqual((rec / fresh / "keep.txt").read_text(), "in progress")  # left alone

    def test_unopenable_directory_is_incomplete(self) -> None:
        if os.geteuid() == 0:
            self.skipTest("root opens a mode-000 directory")
        staging = self.staging()
        (staging / "capture").mkdir(parents=True)
        (staging / "capture" / "digest.md").write_text("raw")
        os.chmod(staging, 0)
        self.addCleanup(os.chmod, staging, 0o700)
        self.assertEqual(rc.discard(REC, NONCE, TOKEN), "staging_incomplete")
        os.chmod(staging, 0o700)
        self.assertTrue((staging / "capture" / "digest.md").exists())

    def test_sweep_still_removes_what_it_judged(self) -> None:
        """Control for the test above: with no interference, the same entries go."""
        rec = self.rec_dir()
        self.build_and_publish(self.record(), NONCE, TOKEN)
        meta = json.loads((rec / NONCE / "meta.json").read_text())
        meta["expires_at"] = "2000-01-01T00:00:00Z"
        (rec / NONCE / "meta.json").write_text(json.dumps(meta))
        self.assertEqual(rc.sweep(), 0)
        self.assertFalse(rec.exists())

    def test_unrequested_status_touches_nothing(self) -> None:
        out = io.StringIO()
        with unittest.mock.patch.object(rc, "store_root", side_effect=AssertionError("store")), \
                unittest.mock.patch.object(rc, "check_store_root",
                                           side_effect=AssertionError("store")), \
                unittest.mock.patch.object(rc.subprocess, "Popen",
                                           side_effect=AssertionError("spawn")), \
                contextlib.redirect_stdout(out):
            for verb in ("status", "leak-check", "release"):
                self.assertEqual(rc.main([verb, "5"]), 0)
            self.assertEqual(rc.main(["show", "5"]), 1)
        self.assertEqual(out.getvalue().splitlines(),
                         ["NO_PRIOR_CONTEXT:not_requested"] * 2 + ["NOOP:not_requested",
                                                                   "NO_PRIOR_CONTEXT:not_requested"])

    def test_second_sweep_exits_while_lock_is_held(self) -> None:
        self.store.mkdir(mode=0o700)
        fd = os.open(self.store / ".sweep.lock", os.O_RDWR | os.O_CREAT, 0o600)
        self.addCleanup(os.close, fd)
        fcntl.flock(fd, fcntl.LOCK_EX)
        mark = self.tmp / "mark"
        # A sweep that went past the held lock would write the mark and stall
        # until its own deadline kills it.
        res = subprocess.run([sys.executable, LIB, "sweep"], timeout=CHILD_TIMEOUT,
                             capture_output=True,
                             env=dict(os.environ, AITASKS_REPICK_CONTEXT_SWEEP_DELAY=str(STALL),
                                      AITASKS_REPICK_CONTEXT_SWEEP_MARK=str(mark)))
        self.assertEqual(res.returncode, 0)
        self.assertFalse(mark.exists())

    def test_requested_deadline_reaches_the_timer(self) -> None:
        for env, expected in (({"AITASKS_REPICK_CONTEXT_SWEEP_DEADLINE": "1"}, 1.0),
                              ({}, rc.SWEEP_DEADLINE)):
            with self.subTest(env=env):
                calls: list = []
                with unittest.mock.patch.dict(os.environ, env), \
                        unittest.mock.patch.object(rc.signal, "signal"), \
                        unittest.mock.patch.object(rc.signal, "setitimer",
                                                   lambda *a: calls.append(a)), \
                        unittest.mock.patch.object(rc, "_sweep_locked",
                                                   lambda: calls.append("sweep") or 0):
                    rc.sweep()
                self.assertEqual(calls, [(signal.ITIMER_REAL, expected), "sweep",
                                         (signal.ITIMER_REAL, 0)])

    def test_deadline_ends_the_sweep(self) -> None:
        # The alarm itself; its value is checked above, without a clock.
        self.store.mkdir(mode=0o700)
        for seam in ("AITASKS_REPICK_CONTEXT_SWEEP_STARTUP_DELAY",
                     "AITASKS_REPICK_CONTEXT_SWEEP_DELAY"):
            with self.subTest(seam=seam):
                if (self.store / ".sweep.lock").exists():
                    (self.store / ".sweep.lock").unlink()
                before = sorted(os.listdir(self.store))
                res = subprocess.run([sys.executable, LIB, "sweep"], timeout=CHILD_TIMEOUT,
                                     capture_output=True,
                                     env=dict(os.environ, **{
                                         "AITASKS_REPICK_CONTEXT_SWEEP_DEADLINE": "1",
                                         seam: str(STALL)}))
                self.assertEqual(res.returncode, -signal.SIGALRM)
                if seam.endswith("STARTUP_DELAY"):
                    self.assertEqual(sorted(os.listdir(self.store)), before)


if __name__ == "__main__":
    unittest.main()
