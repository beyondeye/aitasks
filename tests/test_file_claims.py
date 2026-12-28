"""Tests for the declared file claims store, list parser and overlap scan.

Fixtures are scratch git repos (``tempfile``, so the runner's private TMPDIR).
Liveness and host come through ``parallel_admission_collect._LIVENESS`` /
``_LOCAL_HOST``; failures are injected through the module-global ``open`` and
``os.walk`` access points that both status-enumeration modes share.
"""

import contextlib
import glob
import hashlib
import fcntl
import inspect
import io
import itertools
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(TESTS_DIR)
SCRIPTS = os.path.join(REPO_ROOT, ".aitask-scripts")
LIB = os.path.join(SCRIPTS, "lib")
for _p in (LIB, SCRIPTS):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import bounded_run                                   # noqa: E402
import claims_overlap                                # noqa: E402
import file_claims as fc                             # noqa: E402
import parallel_admission as pa                      # noqa: E402
import parallel_admission_collect as pac             # noqa: E402
import parallel_admission_vocab                      # noqa: E402
import workflow_phase                                # noqa: E402
from aitask_questions import projection              # noqa: E402
from aitask_questions.store import Store             # noqa: E402

# A literal copy of the pre-refactor checkbox rule and functions: the reference
# the refactor must match byte for byte.
OLD_CHECKBOX_RE = re.compile(rb"^([ \t]*(?:[-*+]|\d+[.)])[ \t]+\[)[ xX](\])", re.M)


def old_plan_covers(approved, live):
    return OLD_CHECKBOX_RE.sub(rb"\1 \2", approved) == OLD_CHECKBOX_RE.sub(rb"\1 \2", live)


def old_plan_closed(approved, live):
    approved = OLD_CHECKBOX_RE.sub(rb"\1 \2", approved).rstrip()
    live = OLD_CHECKBOX_RE.sub(rb"\1 \2", live)
    if not live.startswith(approved):
        return False
    rest = live[len(approved):]
    if rest[:1] not in (b"\n", b"\r") or not rest.strip():
        return False
    try:
        lines = rest.decode("utf-8").splitlines()
    except UnicodeDecodeError:
        return False
    fenced, opened = False, False
    for line in lines:
        if line.lstrip().startswith(("```", "~~~")):
            fenced = not fenced
            if not opened:
                return False
            continue
        if fenced or not line.strip():
            continue
        if line.rstrip() in projection.CLOSING_HEADINGS:
            opened = True
        elif not opened or re.match(r"#{1,2}(\s|$)", line):
            return False
    return opened and not fenced


def _git(root, *args):
    subprocess.run(["git", "-C", root] + list(args), check=True,
                   capture_output=True, env=_GIT_ENV)


_GIT_ENV = dict(os.environ, GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_SYSTEM="/dev/null",
                GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.invalid",
                GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.invalid")


def section(*items, extra=""):
    body = "\n".join("- %s" % i for i in items)
    return "## Files to change\n\n%s\n%s" % (body, extra)


class Repo:
    """A scratch repository with task and plan files (plain dirs, gitignored)."""

    def __init__(self, case):
        self.root = tempfile.mkdtemp(prefix="fc_")
        case.addCleanup(self._cleanup)
        _git(self.root, "init", "-q")
        with open(os.path.join(self.root, ".gitignore"), "w") as fh:
            fh.write(".aitask-gates/\naitasks/\naiplans/\n")
        os.makedirs(os.path.join(self.root, "aitasks"))
        os.makedirs(os.path.join(self.root, "aiplans"))
        _git(self.root, "add", ".gitignore")
        _git(self.root, "commit", "-q", "-m", "init")

    def _cleanup(self):
        for dirpath, dirnames, _ in os.walk(self.root):
            for d in dirnames:
                try:
                    os.chmod(os.path.join(dirpath, d), 0o755)
                except OSError:
                    pass
        shutil.rmtree(self.root, ignore_errors=True)

    def p(self, *parts):
        return os.path.join(self.root, *parts)

    def task_path(self, tid):
        if "_" in tid:
            parent, child = tid.split("_")
            return self.p("aitasks", "t%s" % parent, "t%s_%s_x.md" % (parent, child))
        return self.p("aitasks", "t%s_x.md" % tid)

    def plan_path(self, tid):
        if "_" in tid:
            parent, child = tid.split("_")
            return self.p("aiplans", "p%s" % parent, "p%s_%s_x.md" % (parent, child))
        return self.p("aiplans", "p%s_x.md" % tid)

    def task(self, tid, status="Implementing", updated_at=None, plan=None):
        path = self.task_path(tid)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        fm = "---\nstatus: %s\n" % status
        if updated_at:
            fm += "updated_at: %s\n" % updated_at
        with open(path, "w") as fh:
            fh.write(fm + "---\n\n# t%s\n" % tid)
        if plan is not None:
            self.plan(tid, plan)
        return path

    def plan(self, tid, body):
        path = self.plan_path(tid)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as fh:
            fh.write("---\nTask: t%s_x.md\n---\n\n# Plan\n\n%s\n" % (tid, body))
        return path

    def write(self, rel, text="x\n", commit=False):
        path = self.p(rel)
        os.makedirs(os.path.dirname(path) or self.root, exist_ok=True)
        with open(path, "w") as fh:
            fh.write(text)
        if commit:
            _git(self.root, "add", rel)
            _git(self.root, "commit", "-q", "-m", rel)
        return path


class SeamMixin:
    """No lock source, live liveness, a fixed host, and no gate/batch probes."""

    def setUp(self):
        super().setUp()
        self.locks = {}
        patches = [
            mock.patch.object(pac, "probe_lock_source",
                              lambda root: (pa.SourceEvidence("lock", "ok", None, None),
                                            dict(self.locks))),
            mock.patch.object(pac, "_LIVENESS", lambda pid, st, kind: self.liveness.get(pid, "alive")),
            mock.patch.object(pac, "_LOCAL_HOST", "host-a"),
            mock.patch.object(pac, "probe_gate_source", self._forbidden),
            mock.patch.object(pac, "_batch_map", self._forbidden),
        ]
        self.liveness = {}
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    @staticmethod
    def _forbidden(*a, **k):
        raise AssertionError("the claims scan must not call this probe")

    def lock(self, tid, pid="100", host="host-a"):
        self.locks[tid] = {"hostname": host, "pid": pid, "pid_starttime": "1",
                           "pid_starttime_kind": "proc",
                           "locked_at": time.strftime("%Y-%m-%d %H:%M")}


def read_json(path):
    with open(path) as fh:
        return json.load(fh)


def read_bytes(path):
    with open(path, "rb") as fh:
        return fh.read()


def lines_of(lines, prefix):
    return [l for l in lines if l.startswith(prefix)]


def task_fields(lines, tid):
    for l in lines:
        if l.startswith("TASK:%s|" % tid):
            return l[len("TASK:"):].split("|")
    raise AssertionError("no TASK line for %s in %r" % (tid, lines))


# --- projection -----------------------------------------------------------------


class ProjectionEquivalenceTests(unittest.TestCase):
    CRAFTED = [
        b"- [x] a\n", b"* [X] b\n", b"1. [ ] c\n", b"2) [x] d\n", b"   - [x] indented\n",
        b"\t+ [X] tab\n", b"prose [x] not a list\n", b"[x] bare\n", b"-[x] no space\n",
        b"- [x] one\n- [ ] two\n10. [X] three\n", b"```\n- [x] fenced\n```\n",
    ]

    # Self-contained plans, so a code-only checkout (no task-data branch, no
    # aiplans/) still exercises both functions; real local plans are added
    # when present.
    FIXTURE_PLANS = [
        b"---\nTask: t1_x.md\n---\n\n# Plan\n\n## Steps\n\n- [ ] one\n- [x] two\n"
        b"  * [X] nested\n1. [ ] numbered\n\n```\n- [x] fenced\n```\n",
        b"# Plan\n\n## Files to change\n\n- `a.py`\n\n## Verification\n\n- [ ] run\n\n"
        b"## Final Implementation Notes\n\n- done [x] inline\n",
        b"# Plan\r\n\r\n- [ ] crlf\r\n- [x] crlf two\r\n",
        b"# Plan\n\n## Post-Review Changes\n\n10) [x] paren\n~~~\n- [ ] tilde\n~~~\n",
        b"",
    ]

    def _corpus(self):
        paths = sorted(glob.glob(os.path.join(REPO_ROOT, "aiplans", "**", "*.md"), recursive=True))
        out = list(self.FIXTURE_PLANS)
        for p in paths:
            try:
                with open(p, "rb") as fh:
                    out.append(fh.read())
            except OSError:
                continue
        return out + self.CRAFTED

    def test_normalize_matches_the_old_substitution(self):
        corpus = self._corpus()
        self.assertGreaterEqual(len(corpus), len(self.FIXTURE_PLANS) + len(self.CRAFTED))
        for data in corpus:
            self.assertEqual(projection.normalize_bookkeeping(data),
                             OLD_CHECKBOX_RE.sub(rb"\1 \2", data))

    def test_plan_covers_and_closed_match_the_old_functions(self):
        corpus = self._corpus()[:300 + len(self.FIXTURE_PLANS)] + self.CRAFTED
        for data in corpus:
            ticked = re.sub(rb"(?m)^(- \[) (\])", rb"\1x\2", data)
            closed = data.rstrip() + b"\n\n## Final Implementation Notes\n\ndone\n"
            glued = data.rstrip() + b"tail\n"
            for live in (data, ticked, closed, glued, data + b"\n## New\n"):
                self.assertEqual(projection.plan_covers(data, live), old_plan_covers(data, live))
                self.assertEqual(projection.plan_closed(data, live), old_plan_closed(data, live))

    BLANKS = ("\n", "\n\n\n", "\r\n\r\n", "\n\u00a0\n\n", "\n\u2028\n", "\n\x85\n",
              "\n\x1c\n", "\n\u3000\n")

    def test_the_approved_text_is_found_exactly_when_the_plan_is_closed(self):
        note = b"## Final Implementation Notes\n\ndone\n"
        found = 0
        for data in self._corpus()[:300 + len(self.FIXTURE_PLANS)] + self.CRAFTED:
            approved = projection.normalize_bookkeeping(data)
            digest = hashlib.sha256(approved).hexdigest()
            tails = [blank.encode() + note for blank in self.BLANKS]
            tails += [b"\n## Post-Review Changes\n\n### Change Request 1\n\n" + note,
                      b"\nprose\n\n" + note, b"\n" + note + b"\n## New\n", b"tail\n" + note,
                      b"\n## New\n", b"tail\n", b""]
            for tail in tails:
                live = data + tail
                for shown in (live, re.sub(rb"(?m)^(- \[) (\])", rb"\1x\2", live)):
                    got = projection.closed_plan_approved_text(digest, shown)
                    self.assertEqual(got, approved if projection.plan_closed(data, shown) else None,
                                     (data[-80:], tail))
                    found += got is not None
        self.assertGreater(found, 0)

    def test_every_blank_line_of_plan_closed_is_one_here(self):
        approved = b"# Plan\n\nlast line\n"
        digest = hashlib.sha256(approved).hexdigest()
        for blank in self.BLANKS:
            live = approved + blank.encode() + b"## Post-Review Changes\n\nx\n"
            self.assertTrue(projection.plan_closed(approved, live), ascii(blank))
            self.assertEqual(projection.closed_plan_approved_text(digest, live), approved,
                             ascii(blank))


# --- canonical paths and the parser -------------------------------------------------


class CanonicalPathTests(unittest.TestCase):
    ACCEPTED = ["src/new.py", "./src/new.py", "src//new.py", "src/./new.py", "./lib/",
                "lib/", "docs/user guide.md", "a /b.py", "x/y/z/", "ait"]

    def test_equivalent_spellings(self):
        for raw in ("./src/new.py", "src//new.py", "src/./new.py", "src/new.py"):
            self.assertEqual(fc.canonical_path(raw), ("src/new.py", "file"))
        self.assertEqual(fc.canonical_path("./lib/"), ("lib", "subtree"))
        self.assertEqual(fc.canonical_path("docs/user guide.md"), ("docs/user guide.md", "file"))

    def test_rejections(self):
        for raw in ("../x", "src/../x", "/abs", "./", ".", " src/a.py", "src/a.py ", "",
                    "a\nb", "a\tb", "x\x7f"):
            with self.assertRaises(ValueError, msg=repr(raw)):
                fc.canonical_path(raw)

    def test_traversal_is_rejected_before_normalization(self):
        with self.assertRaises(ValueError) as cm:
            fc.canonical_path("src/../x")
        self.assertEqual(str(cm.exception), "traversal")

    def test_round_trip(self):
        for raw in ("./ file.py", "a /.", "./ dir/", "x/./ "):
            with self.assertRaises(ValueError, msg=repr(raw)):
                fc.canonical_path(raw)
        for raw in self.ACCEPTED:
            path, kind = fc.canonical_path(raw)
            self.assertEqual(fc.canonical_path(path)[0], path)
            self.assertEqual(fc.canonical_path(fc.display_path(path, kind)), (path, kind))


class ParserTests(unittest.TestCase):
    def parse(self, body):
        return fc.parse_files_section("# Plan\n\n%s\n\n## Next\n\ntext\n" % body)

    def test_entries(self):
        sec = self.parse(section("`docs/user guide.md`", "`lib/new_helper.py` (new)",
                                 "`tests/golden/skills/` (everything below it)",
                                 "`./lib/new_helper.py`"))
        self.assertEqual(sec["state"], "declared")
        self.assertEqual([(e["path"], e["kind"], e["new"]) for e in sec["entries"]], [
            ("docs/user guide.md", "file", False), ("lib/new_helper.py", "file", True),
            ("tests/golden/skills", "subtree", False)])

    def test_file_and_subtree_merge_to_subtree(self):
        sec = self.parse(section("`lib`", "`lib/`"))
        self.assertEqual([(e["path"], e["kind"]) for e in sec["entries"]], [("lib", "subtree")])

    def test_prose_and_fences_make_no_claim(self):
        body = section("`docs/user guide.md`",
                       extra="\nSee `docs/context.md` in prose.\n\n```\n- `fenced.py`\n```\n")
        sec = self.parse(body)
        self.assertEqual([e["path"] for e in sec["entries"]], ["docs/user guide.md"])

    def test_heading_inside_a_fence_is_not_a_section(self):
        sec = fc.parse_files_section("```\n## Files to change\n- `a.py`\n```\n")
        self.assertEqual(sec["state"], "absent")

    def test_section_ends_at_level_two_heading_not_level_three(self):
        sec = self.parse(section("`a.py`", extra="\n### Detail\n- `b.py`\n"))
        self.assertEqual([e["path"] for e in sec["entries"]], ["a.py", "b.py"])

    def test_malformed(self):
        for item, reason in (("`/abs.py`", "bad_path:absolute"), ("`../x.py`", "bad_path:traversal"),
                             ("`a\x01.py`", "bad_path:control_char"), ("no span", "bullet_without_path")):
            sec = self.parse(section("`ok.py`", item))
            self.assertEqual((sec["state"], sec["reason"]), ("malformed", reason), item)
        two = fc.parse_files_section(section("`a.py`") + "\n" + section("`b.py`"))
        self.assertEqual((two["state"], two["reason"]), ("malformed", "two_sections"))

    def test_absent(self):
        self.assertEqual(fc.parse_files_section("# Plan\n\nedit `a.py`\n")["state"], "absent")


class EmptySectionTests(unittest.TestCase):
    def test_sole_none_is_an_empty_declaration(self):
        for item in ("none", "None", "NONE"):
            sec = fc.parse_files_section(section(item))
            self.assertEqual((sec["state"], sec["entries"]), ("declared", []))

    def test_empty_shapes_are_malformed(self):
        cases = [
            "## Files to change\n",
            "## Files to change\n## Next\n",
            "## Files to change\n\nWe will change a few files.\n",
            "## Files to change\n\n```\n- `a.py`\n```\n",
            section("`/abs.py`", "`../x.py`"),
        ]
        for text in cases:
            sec = fc.parse_files_section(text)
            self.assertEqual((sec["state"], sec["reason"]), ("malformed", "empty_section"), text)
        self.assertEqual(fc.parse_files_section(section("none", "`a.py`"))["reason"], "none_with_entries")
        self.assertEqual(fc.parse_files_section(section("none", "none"))["reason"], "none_twice")


# --- store ------------------------------------------------------------------------------


_WRITER = textwrap.dedent("""
    import sys
    sys.path.insert(0, %r)
    import file_claims as fc
    root, tag = sys.argv[1], sys.argv[2]
    for i in range(25):
        def fn(old, i=i):
            old = old or {"checkout": "unknown", "items": []}
            old["items"].append("%%s-%%d" %% (tag, i))
            return old
        fc.update_json(root, "_untasked", "shared.json", fn, timeout_s=30)
""") % LIB


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.repo = Repo(self)
        self.root = self.repo.root

    def test_concurrent_writers_both_survive(self):
        procs = [subprocess.Popen([sys.executable, "-c", _WRITER, self.root, tag])
                 for tag in ("a", "b")]
        for p in procs:
            self.assertEqual(p.wait(timeout=60), 0)
        recs, _ = fc.list_records(self.root, owner="_untasked")
        items = recs[0]["data"]["items"]
        self.assertEqual(len(items), 50)
        self.assertEqual(set(items), {"%s-%d" % (t, i) for t in "ab" for i in range(25)})

    def test_corrupt_file_is_kept_and_raises(self):
        d = fc.claims_dir(self.root, "11", create=True)
        target = os.path.join(d, "declared.json")
        with open(target, "w") as fh:
            fh.write("{not json")
        with self.assertRaises(fc.ClaimStoreUnreadable):
            fc.update_json(self.root, "11", "declared.json", lambda old: {"checkout": "unknown"})
        with open(target) as fh:
            self.assertEqual(fh.read(), "{not json")

    def test_symlinked_claims_dir_is_refused(self):
        os.makedirs(self.repo.p(".aitask-gates", "11"))
        elsewhere = tempfile.mkdtemp(prefix="fc_elsewhere_")
        self.addCleanup(shutil.rmtree, elsewhere, True)
        os.symlink(elsewhere, self.repo.p(".aitask-gates", "11", "claims"))
        with self.assertRaises(fc.ClaimStoreRefused):
            fc.update_json(self.root, "11", "x.json", lambda old: {"checkout": "unknown"})
        self.assertEqual(os.listdir(elsewhere), [])

    def test_bad_owner_and_name(self):
        for owner in ("../x", "t11", "abc", ""):
            with self.assertRaises(fc.ClaimStoreRefused):
                fc.update_json(self.root, owner, "x.json", lambda old: {"checkout": "unknown"})
        for name in ("X.json", ".hidden.json", "a/b.json", "a.txt"):
            with self.assertRaises(fc.ClaimStoreRefused):
                fc.update_json(self.root, "11", name, lambda old: {"checkout": "unknown"})

    def test_timestamps(self):
        ts = fc.now_ts(1700000000.5)
        self.assertEqual(ts, "2023-11-14T22:13:20.500000Z")
        self.assertTrue(fc.valid_ts(ts))
        self.assertFalse(fc.valid_ts("2023-11-14 22:13"))


class CheckoutKeyTests(unittest.TestCase):
    PAYLOAD = {"paths": {"src/x.py": "opaque"}}

    def setUp(self):
        self.repo = Repo(self)
        self.root = self.repo.root

    def put(self, owner, name, checkout, payload=None):
        value = dict(payload or self.PAYLOAD, checkout=checkout)
        return fc.update_json(self.root, owner, name, lambda old: value)

    def test_two_checkouts_are_two_records(self):
        self.put("11", "foreign_a.json", "/repo/A")
        self.put("11", "foreign_b.json", "/repo/B")
        self.repo.plan("11", section("`a.py` (new)"))
        fc.declare(self.root, "11")
        recs, gaps = fc.list_records(self.root)
        self.assertEqual(gaps, [])
        by_name = {r["name"]: r for r in recs}
        self.assertEqual(by_name["foreign_a.json"]["checkout"], "/repo/A")
        self.assertEqual(by_name["foreign_b.json"]["checkout"], "/repo/B")
        self.assertEqual(by_name["foreign_a.json"]["data"],
                         dict(self.PAYLOAD, checkout="/repo/A"))
        only_a, _ = fc.list_records(self.root, checkout="/repo/A")
        self.assertEqual(sorted(r["name"] for r in only_a), ["declared.json", "foreign_a.json"])

    def test_checkout_is_immutable(self):
        self.put("11", "foreign_a.json", "/repo/A")
        path = self.repo.p(".aitask-gates", "11", "claims", "foreign_a.json")
        before = read_bytes(path)
        with self.assertRaises(fc.ClaimStoreConflict):
            self.put("11", "foreign_a.json", "/repo/B")
        self.assertEqual(read_bytes(path), before)

    def test_unknown_round_trips(self):
        self.put("_untasked", "u.json", "unknown")
        recs, _ = fc.list_records(self.root, owner="_untasked")
        self.assertEqual(recs[0]["checkout"], "unknown")

    def test_malformed_keys_are_refused(self):
        for bad in ("repo/A", "/repo/../A", "/repo/\x01A", "", "/repo/A/", None):
            with self.assertRaises(fc.ClaimStoreRefused, msg=repr(bad)):
                self.put("11", "bad.json", bad)
        with self.assertRaises(fc.ClaimStoreRefused):
            fc.update_json(self.root, "11", "bad.json", lambda old: {"x": 1})
        self.assertFalse(os.path.exists(self.repo.p(".aitask-gates", "11", "claims", "bad.json")))

    def test_declared_rows_carry_unknown_checkout(self):
        self.repo.plan("11", section("`a.py` (new)"))
        fc.declare(self.root, "11", approved=True)
        rows, _ = fc.claims_for_path(self.root, "a.py")
        self.assertEqual([r["checkout"] for r in rows], ["unknown"])
        rows, _ = fc.claims_for_path(self.root, "a.py", checkout="/repo/A")
        self.assertEqual(len(rows), 1)


class RegistryCompatibilityTests(SeamMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.repo = Repo(self)
        self.root = self.repo.root
        self.repo.task("11", plan=section("`a.py` (new)"))

    def foreign(self):
        fc.update_json(self.root, "11", "foreign_s1.json",
                       lambda old: {"checkout": "/repo/A", "opaque": [1, 2]})
        fc.update_json(self.root, "_untasked", "foreign_s2.json",
                       lambda old: {"checkout": "unknown", "opaque": "x"})
        return [self.repo.p(".aitask-gates", "11", "claims", "foreign_s1.json"),
                self.repo.p(".aitask-gates", "_untasked", "claims", "foreign_s2.json")]

    def snapshot(self, paths):
        return [read_bytes(p) for p in paths]

    def test_foreign_records_are_left_alone(self):
        paths = self.foreign()
        before = self.snapshot(paths)
        fc.declare(self.root, "11")
        self.assertEqual(self.snapshot(paths), before)
        fc.add(self.root, "11", ["b.py"])
        self.assertEqual(self.snapshot(paths), before)
        self.assertEqual(fc.clear(self.root, "11"), "removed")
        self.assertEqual(self.snapshot(paths), before)
        fc.declare(self.root, "11")
        self.assertEqual(self.snapshot(paths), before)

    def test_corrupt_and_locked_foreign_records(self):
        paths = self.foreign()
        with open(paths[0], "w") as fh:
            fh.write("{corrupt")
        lock = os.path.join(os.path.dirname(paths[1]), ".foreign_s2.json.lock")
        holder = subprocess.Popen([sys.executable, "-c", textwrap.dedent("""
            import fcntl, os, sys, time
            fd = os.open(sys.argv[1], os.O_RDWR | os.O_CREAT)
            fcntl.flock(fd, fcntl.LOCK_EX)
            print("locked", flush=True)
            time.sleep(30)
        """), lock], stdout=subprocess.PIPE, text=True)
        self.addCleanup(holder.stdout.close)
        self.addCleanup(holder.wait)
        self.addCleanup(holder.kill)
        self.assertEqual(holder.stdout.readline().strip(), "locked")
        before = self.snapshot(paths)
        fc.declare(self.root, "11")
        self.assertEqual(fc.clear(self.root, "11"), "removed")
        fc.declare(self.root, "11")
        self.assertEqual(self.snapshot(paths), before)

    def test_independence(self):
        fc.declare(self.root, "11", approved=True)
        rows_before, _ = fc.claims_for_path(self.root, "a.py")
        scan_before = [l for l in fc.scan(self.root, now=1000.0)]
        self.foreign()
        rows_after, _ = fc.claims_for_path(self.root, "a.py")
        self.assertEqual(rows_after, rows_before)
        self.assertEqual(fc.scan(self.root, now=1000.0), scan_before)

    def test_timestamps(self):
        fc.declare(self.root, "11", approved=True)
        rows, _ = fc.claims_for_path(self.root, "a.py")
        first = rows[0]["declared_at"]
        for key in ("declared_at", "approved_at", "written_at"):
            self.assertTrue(fc.valid_ts(rows[0][key]), key)
        time.sleep(0.01)
        self.repo.plan("11", section("`a.py` (new)", "`b.py` (new)"))
        fc.declare(self.root, "11")
        rows, _ = fc.claims_for_path(self.root, "a.py")
        self.assertEqual(rows[0]["declared_at"], first)
        rows_b, _ = fc.claims_for_path(self.root, "b.py")
        self.assertGreater(rows_b[0]["declared_at"], first)

    def test_shared_acceptance_example(self):
        self.repo.write("docs/user guide.md", commit=True)
        self.repo.write("guide.md", commit=True)
        self.repo.plan("11", section("`docs/user guide.md`",
                                     extra="\nAlso read `docs/context.md`.\n"))
        fc.declare(self.root, "11", approved=True)
        self.assertEqual(len(fc.claims_for_path(self.root, "docs/user guide.md")[0]), 1)
        for other in ("guide.md", "docs/context.md", "src/extra.py"):
            self.assertEqual(fc.claims_for_path(self.root, other)[0], [], other)


# --- declarations and reading ---------------------------------------------------------


class DeclarationTests(SeamMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.repo = Repo(self)
        self.root = self.repo.root

    def test_add_survives_declare_and_is_promoted(self):
        self.repo.task("11", plan=section("`a.py` (new)"))
        fc.declare(self.root, "11", approved=True)
        self.assertEqual(fc.add(self.root, "11", ["./src/new.py"]), ["src/new.py"])
        rows, _ = fc.claims_for_path(self.root, "./src/new.py")
        self.assertEqual([(r["path"], r["origin"], r["state"]) for r in rows],
                         [("src/new.py", "runtime", "proposed")])
        fc.declare(self.root, "11")
        self.assertEqual(len(fc.claims_for_path(self.root, "src/new.py")[0]), 1)
        self.repo.plan("11", section("`a.py` (new)", "`src/new.py` (new)"))
        fc.declare(self.root, "11")
        rows, _ = fc.claims_for_path(self.root, "src/new.py")
        # A plain declare of a draft that lists it keeps the runtime provenance.
        self.assertEqual((rows[0]["origin"], rows[0]["state"]), ("runtime", "proposed"))
        fc.declare(self.root, "11", approved=True)
        rows, _ = fc.claims_for_path(self.root, "src/new.py")
        self.assertEqual((rows[0]["origin"], rows[0]["state"]), ("plan", "approved"))

    def test_bad_add_is_refused(self):
        self.repo.task("11", plan=section("`a.py` (new)"))
        with self.assertRaises(fc.ClaimsUsage):
            fc.add(self.root, "11", ["ok.py", "../bad.py"])
        self.assertEqual(fc.read_claim(self.root, "11")["state"], "absent")

    def test_stored_paths_pass_lookup_unchanged(self):
        self.repo.task("11", plan=section("`./docs/user guide.md` (new)", "`./lib/` (new)"))
        fc.declare(self.root, "11")
        fc.add(self.root, "11", ["src//x.py"])
        claim = fc.read_claim(self.root, "11")
        for e in claim["entries"]:
            shown = fc.display_path(e["path"], e["kind"])
            self.assertEqual(fc.canonical_path(shown), (e["path"], e["kind"]))
            self.assertEqual(len(fc.claims_for_path(self.root, shown)[0]), 1)

    def test_approval_digest(self):
        self.repo.task("11", plan=section("`a.py` (new)"))
        fc.declare(self.root, "11", approved=True)
        self.assertTrue(fc.read_claim(self.root, "11")["approved"])
        # Ticked checkboxes keep the approval.
        with open(self.repo.plan_path("11"), "a") as fh:
            fh.write("\n## Steps\n\n- [ ] step\n")
        fc.declare(self.root, "11", approved=True)
        with open(self.repo.plan_path("11")) as fh:
            text = fh.read()
        with open(self.repo.plan_path("11"), "w") as fh:
            fh.write(text.replace("- [ ] step", "- [x] step"))
        self.assertTrue(fc.read_claim(self.root, "11")["approved"])
        # Changed text: unverified, and a plain declare keeps the old digest.
        old = read_json(self.repo.p(".aitask-gates", "11", "claims", "declared.json"))
        with open(self.repo.plan_path("11"), "a") as fh:
            fh.write("\nMore prose.\n")
        c = fc.read_claim(self.root, "11")
        self.assertEqual((c["state"], c["reason"], c["approved"]), ("declared", "approval_unverified", False))
        self.assertTrue(all(e["state"] == "proposed" for e in c["entries"]))
        fc.declare(self.root, "11")
        new = read_json(self.repo.p(".aitask-gates", "11", "claims", "declared.json"))
        self.assertEqual(new["approved_plan_digest"], old["approved_plan_digest"])
        self.assertFalse(fc.read_claim(self.root, "11")["approved"])

    def test_no_digest_is_unverified(self):
        self.repo.task("11", plan=section("`a.py` (new)"))
        fc.declare(self.root, "11")
        c = fc.read_claim(self.root, "11")
        self.assertEqual(c["reason"], "approval_unverified")

    def test_stale_and_partial(self):
        self.repo.task("11", plan=section("`missing.py`"))
        fc.declare(self.root, "11", approved=True)
        self.assertEqual(fc.read_claim(self.root, "11")["state"], "partial")
        self.repo.plan("11", section("`other.py` (new)"))
        self.assertEqual(fc.read_claim(self.root, "11")["state"], "stale")
        os.unlink(self.repo.plan_path("11"))
        self.assertEqual(fc.read_claim(self.root, "11")["reason"], "plan_missing")

    def test_unreadable_record_is_a_gap(self):
        self.repo.task("11", plan=section("`a.py` (new)"))
        fc.declare(self.root, "11")
        with open(self.repo.p(".aitask-gates", "11", "claims", "declared.json"), "w") as fh:
            fh.write("garbage")
        rows, gaps = fc.claims_for_path(self.root, "a.py")
        self.assertEqual(rows, [])
        self.assertEqual([(g["owner"], g["record"]) for g in gaps], [("11", "declared.json")])
        self.assertEqual(fc.clear(self.root, "11"), "removed")

    def test_resumed_candidate_end_to_end(self):
        self.repo.task("11", plan=section("`a.py` (new)"))
        self.repo.task("12", plan=section("`x.py` (new)"))
        fc.declare(self.root, "11", approved=True)
        fc.add(self.root, "11", ["x.py"])
        fc.declare(self.root, "12", approved=True)
        intent = fc.candidate_intent(self.root, self.repo.plan_path("11"), "11")
        self.assertIn(("x.py", "proposed"), [(e["path"], e["state"]) for e in intent["entries"]])
        bare = fc.candidate_intent(self.root, self.repo.plan_path("11"))
        self.assertNotIn("x.py", [e["path"] for e in bare["entries"]])
        lines = fc.scan(self.root, now=time.time())
        self.assertIn("PAIR:11|12|proposed|x.py", lines)
        self.assertEqual(task_fields(lines, "11")[1], "unknown")


# --- scan -------------------------------------------------------------------------------


class ScanTests(SeamMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.repo = Repo(self)
        self.root = self.repo.root

    def approved(self, tid, *items, **kw):
        self.repo.task(tid, plan=section(*items), **kw)
        fc.declare(self.root, tid, approved=True)

    def scan(self):
        return fc.scan(self.root, now=time.time())

    def test_equivalent_spellings_overlap(self):
        for a, b in (("./src/new.py", "src/new.py"), ("src//new.py", "src/./new.py")):
            shutil.rmtree(self.repo.p(".aitask-gates"), ignore_errors=True)
            self.approved("11", "`%s` (new)" % a)
            self.approved("12", "`%s` (new)" % b)
            lines = self.scan()
            self.assertEqual(lines_of(lines, "PAIR:"), ["PAIR:11|12|approved|src/new.py"])
            self.assertEqual(task_fields(lines, "11")[1], "overlap")
            self.assertEqual(task_fields(lines, "12")[1], "overlap")

    def test_subtree_against_file(self):
        self.approved("11", "`./src/` (new)")
        self.approved("12", "`src/new.py` (new)")
        lines = self.scan()
        self.assertEqual(lines_of(lines, "PAIR:"), ["PAIR:11|12|approved|src/new.py"])

    def test_clear(self):
        self.approved("11", "`a.py` (new)")
        self.approved("12", "`b.py` (new)")
        lines = self.scan()
        self.assertEqual(task_fields(lines, "11")[1], "clear")
        self.assertEqual(lines[-1].split("|")[0], "SCAN:ok")

    def test_undeclared_live_peer_blocks_clear(self):
        self.approved("11", "`a.py` (new)")
        self.repo.task("12")
        lines = self.scan()
        self.assertEqual(task_fields(lines, "11")[1:2] + [task_fields(lines, "11")[6]],
                         ["unknown", "peer_unapproved:12"])

    def test_undeclared_advisory_peer_does_not_block(self):
        self.approved("11", "`a.py` (new)")
        self.repo.task("12", updated_at="2020-01-01 10:00")
        lines = self.scan()
        self.assertEqual(task_fields(lines, "11")[1], "clear")

    def test_advisory_peer_intersection_is_proposed(self):
        self.approved("11", "`a.py` (new)")
        self.approved("12", "`a.py` (new)", updated_at="2020-01-01 10:00")
        lines = self.scan()
        self.assertEqual(lines_of(lines, "PAIR:"), ["PAIR:11|12|proposed|a.py"])
        self.assertEqual(task_fields(lines, "11")[1], "unknown")

    def test_empty_section_peer_prevents_clear_none_allows(self):
        self.approved("11", "`a.py` (new)")
        self.repo.task("12", plan="## Files to change\n\nprose only\n")
        fc.declare(self.root, "12", approved=True)
        self.assertEqual(task_fields(self.scan(), "11")[1], "unknown")
        self.repo.plan("12", section("none"))
        fc.declare(self.root, "12", approved=True)
        lines = self.scan()
        self.assertEqual(task_fields(lines, "11")[1], "clear")
        self.assertEqual(task_fields(lines, "12")[1], "clear")

    def test_dead_holder_is_excluded_unknown_is_kept(self):
        self.approved("11", "`a.py` (new)")
        self.approved("12", "`a.py` (new)")
        self.lock("12", pid="999")
        self.liveness["999"] = "dead"
        lines = self.scan()
        self.assertEqual(lines_of(lines, "TASK:12|"), [])
        self.assertEqual(task_fields(lines, "11")[1], "clear")
        self.liveness["999"] = "unknown"
        lines = self.scan()
        self.assertEqual(task_fields(lines, "12")[1], "overlap")

    def test_cross_host_lock_is_unknown_not_dead(self):
        self.approved("11", "`a.py` (new)")
        self.approved("12", "`a.py` (new)")
        self.lock("12", pid="999", host="host-b")
        self.liveness["999"] = "dead"
        lines = self.scan()
        self.assertEqual(task_fields(lines, "12")[4], "unknown")

    def test_failed_probe_is_never_clear(self):
        self.approved("11", "`a.py` (new)")
        with mock.patch.object(pac, "probe_lock_source",
                               lambda root: (pa.SourceEvidence("lock", "unavailable", None, "x"), {})):
            lines = self.scan()
        self.assertEqual(task_fields(lines, "11")[1], "unknown")
        self.assertTrue(lines[-1].startswith("SCAN:degraded|"))
        with mock.patch.object(pac, "probe_lock_source", mock.Mock(side_effect=RuntimeError)):
            lines = self.scan()
        self.assertTrue(lines[-1].startswith("SCAN:degraded|"))
        self.assertEqual(task_fields(lines, "11")[6], "probe_failed:lock:exception")

    def test_mixed_precedence(self):
        self.approved("11", "`shared.py` (new)", "`extra.py` (new)")
        self.approved("12", "`shared.py` (new)", "`extra.py` (new)")
        self.repo.plan("11", section("`shared.py` (new)"))
        fc.declare(self.root, "11", approved=True)
        fc.add(self.root, "11", ["extra.py"])
        lines = self.scan()
        self.assertEqual(task_fields(lines, "11")[1], "overlap")
        self.assertEqual(task_fields(lines, "12")[1], "overlap")
        self.assertEqual(sorted(lines_of(lines, "PAIR:")),
                         ["PAIR:11|12|approved|shared.py", "PAIR:11|12|proposed|extra.py"])

    def test_mixed_precedence_three_peers(self):
        self.approved("11", "`shared.py` (new)")
        fc.add(self.root, "11", ["extra.py"])
        self.approved("12", "`shared.py` (new)")
        self.approved("13", "`extra.py` (new)")
        lines = self.scan()
        self.assertEqual(task_fields(lines, "11")[1], "overlap")
        self.assertEqual(task_fields(lines, "12")[1], "overlap")
        self.assertEqual(task_fields(lines, "13")[1], "unknown")
        pairs = lines_of(lines, "PAIR:")
        self.assertIn("PAIR:11|13|proposed|extra.py", pairs)
        self.assertEqual([p for p in pairs if p.startswith("PAIR:12|13")], [])


NOTES = "\n## Final Implementation Notes\n\n- **Actual work done:** all of it\n"
REVIEW = ("\n## Post-Review Changes\n\n### Change Request 1 (2026-12-28 10:00)\n"
          "- **Requested by user:** x\n\n### Change Request 2 (2026-12-28 11:00)\n"
          "- **Changes made:** y\n")


class ClosingNotesTests(SeamMixin, unittest.TestCase):
    """The sections the workflow adds to a finished plan keep its approval; any
    other change to the plan still ends it."""

    STEPS = "\n## Steps\n\n- [ ] step\n\nlast line\n"
    NESTED = "\n````\n```\n````\n"
    MIXED = "\n~~~\n```\n~~~\n"
    INLINE = "\n```x```\n"

    def setUp(self):
        super().setUp()
        self.repo = Repo(self)
        self.root = self.repo.root

    def approve(self, tid, *items, steps=STEPS):
        self.repo.task(tid, plan=section(*items) + steps)
        fc.declare(self.root, tid, approved=True)

    def text(self, tid):
        return read_bytes(self.repo.plan_path(tid)).decode()

    def write_plan(self, tid, text):
        with open(self.repo.plan_path(tid), "wb") as fh:
            fh.write(text if isinstance(text, bytes) else text.encode())

    def append(self, tid, text):
        self.write_plan(tid, self.text(tid) + text)

    def scan(self):
        return fc.scan(self.root, now=time.time())

    def state(self, tid="11"):
        claim = fc.read_claim(self.root, tid)
        states = {e["state"] for e in claim["entries"]}
        return claim["state"], claim["reason"], claim["approved"], states

    APPROVED = ("declared", None, True, {"approved"})
    UNVERIFIED = ("declared", "approval_unverified", False, {"proposed"})

    def test_two_tasks_in_review_still_overlap(self):
        shared = "tests/test_who_edits.sh"
        self.approve("2554_5", "`%s` (new)" % shared, "`a.py` (new)")
        self.approve("2644", "`%s` (new)" % shared, "`b.py` (new)")
        self.append("2554_5", NOTES + REVIEW)
        self.append("2644", REVIEW)
        lines = self.scan()
        for tid, peer in (("2554_5", "2644"), ("2644", "2554_5")):
            fields = task_fields(lines, tid)
            self.assertEqual((fields[1], fields[6]), ("overlap", "approved_overlap:" + peer))
        self.assertEqual(lines_of(lines, "PAIR:"), ["PAIR:2554_5|2644|approved|" + shared])
        # What minimonitor draws from the same scan.
        shown = claims_overlap.summarize(claims_overlap.parse(lines))
        self.assertEqual(shown["2554_5"], claims_overlap.Overlap("low", "2644", 0))
        self.assertEqual(shown["2644"], claims_overlap.Overlap("low", "2554_5", 0))

    def test_ticked_boxes_and_line_endings(self):
        for newline in ("\n", "\r\n"):
            with self.subTest(newline=newline):
                self.approve("11", "`a.py` (new)")
                plan = self.text("11").replace("\n", newline)
                self.write_plan("11", plan)
                fc.declare(self.root, "11", approved=True)
                self.write_plan("11", plan.replace("- [ ] step", "- [x] step")
                                + (REVIEW + NOTES).replace("\n", newline))
                self.assertEqual(self.state(), self.APPROVED)

    def test_other_changes_still_end_the_approval(self):
        stale = ("stale", "section_changed", False, {"proposed"})
        cases = {
            "text changed before the notes":
                (lambda t: t.replace("last line", "other line") + NOTES, self.UNVERIFIED),
            "text added before the notes":
                (lambda t: t + "\nMore prose.\n" + NOTES, self.UNVERIFIED),
            "a section after the notes":
                (lambda t: t + NOTES + "\n## New Requirement\n\nx\n", self.UNVERIFIED),
            "a title after the notes":
                (lambda t: t + NOTES + "\n# New\n", self.UNVERIFIED),
            "text glued to the last line":
                (lambda t: t.rstrip() + " and more\n" + NOTES, self.UNVERIFIED),
            "a heading glued to the last line":
                (lambda t: t.rstrip() + NOTES.strip(), self.UNVERIFIED),
            "a changed file list":
                (lambda t: t.replace("`a.py` (new)", "`b.py` (new)") + NOTES, stale),
            "a second file list in the notes":
                (lambda t: t + NOTES + "\n" + section("`b.py` (new)"), stale),
            # plan_closed takes the headings below for sample code or prose.
            "a section between two nested samples":
                (lambda t: t + NOTES + self.NESTED + "\n## New Requirement\n\nx\n"
                 + self.NESTED, self.UNVERIFIED),
            "a section between two samples with mixed markers":
                (lambda t: t + NOTES + self.MIXED + "\n## New Requirement\n\nx\n"
                 + self.MIXED, self.UNVERIFIED),
            "a section indented by two spaces":
                (lambda t: t + NOTES + "\n  ## New Requirement\n\nx\n", self.UNVERIFIED),
            "a title indented by three spaces":
                (lambda t: t + NOTES + "\n   # New\n", self.UNVERIFIED),
            "a section between two lines of inline code":
                (lambda t: t + NOTES + self.INLINE + "\n## New Requirement\n\nx\n"
                 + self.INLINE, self.UNVERIFIED),
            "a second file list between two lines of inline code":
                (lambda t: t + NOTES + self.INLINE + "\n" + section("`b.py` (new)")
                 + self.INLINE, stale),
            "a CRLF section indented by one space":
                (lambda t: t + NOTES + "\r\n ## New\r\n", self.UNVERIFIED),
        }
        for name, (change, want) in cases.items():
            with self.subTest(name):
                self.approve("11", "`a.py` (new)")
                self.append("11", NOTES)
                self.assertEqual(self.state(), self.APPROVED)
                self.repo.plan("11", section("`a.py` (new)") + self.STEPS)
                self.write_plan("11", change(self.text("11")))
                self.assertEqual(self.state(), want)

    def test_headings_that_are_no_new_section(self):
        for name, added in {
            "in a fence": "\n```markdown\n## Sample\n# Title\n```\n",
            "in an indented fence": "\n- x\n  ```\n  ## Sample\n  ```\n",
            "in an indented code block": "\n    ## Sample\n",
            "a deeper level": "\n  ### Detail\n",
            "nested samples without one": self.NESTED,
            "inline code without one": self.INLINE + self.INLINE,
            "in a tilde fence with a backtick in its info": "\n~~~ a`b\n## Sample\n~~~\n",
        }.items():
            with self.subTest(name):
                self.approve("11", "`a.py` (new)")
                self.append("11", REVIEW + added + NOTES + added)
                self.assertEqual(self.state(), self.APPROVED)

    def test_a_claim_never_approved_stays_so(self):
        self.repo.task("11", plan=section("`a.py` (new)") + self.STEPS)
        fc.declare(self.root, "11")
        self.append("11", NOTES)
        self.assertEqual(self.state(), self.UNVERIFIED)

    def test_a_plan_approved_again_with_notes_in_it(self):
        def approve_with_review():
            self.approve("11", "`a.py` (new)")
            self.append("11", REVIEW)
            fc.declare(self.root, "11", approved=True)
        approve_with_review()
        self.append("11", NOTES)
        self.assertEqual(self.state(), self.APPROVED)
        # Text inside a section that was part of the approved plan changes it.
        approve_with_review()
        self.append("11", "\n### Change Request 3 (2026-12-28 12:00)\n- x\n")
        self.assertEqual(self.state(), self.UNVERIFIED)

    def test_a_closing_heading_in_a_fence_of_the_approved_plan(self):
        fenced = "\n## Steps\n\n```markdown\n## Final Implementation Notes\n\nx\n```\n\nlast line\n"
        self.approve("11", "`a.py` (new)", steps=fenced)
        self.append("11", NOTES)
        self.assertEqual(self.state(), self.APPROVED)
        self.write_plan("11", self.text("11").replace("last line", "other line"))
        self.assertEqual(self.state(), self.UNVERIFIED)

    def test_a_runtime_entry_is_still_unapproved(self):
        self.approve("11", "`shared.py` (new)")
        self.approve("12", "`shared.py` (new)")
        fc.add(self.root, "11", ["extra.py"])
        self.append("11", NOTES)
        self.assertEqual(self.state(), ("declared", "runtime_proposed", False,
                                        {"approved", "proposed"}))
        lines = self.scan()
        self.assertEqual(lines_of(lines, "PAIR:"), ["PAIR:11|12|approved|shared.py"])
        self.assertEqual(task_fields(lines, "11")[1], "overlap")

    def test_clear_with_a_peer_in_review(self):
        self.approve("11", "`a.py` (new)")
        self.approve("12", "`b.py` (new)")
        self.append("12", REVIEW + NOTES)
        lines = self.scan()
        self.assertEqual([task_fields(lines, t)[1] for t in ("11", "12")], ["clear", "clear"])
        self.append("12", "\n## More\n")
        fields = task_fields(self.scan(), "11")
        self.assertEqual((fields[1], fields[6]), ("unknown", "peer_unapproved:12"))

    def test_a_hidden_second_list_is_never_clear(self):
        # The list parser takes the list after the bullet for fenced text, so
        # only the approval tells.
        bullet = ("\n- ```\n  ```\n\n", "\n  ```\n", "own_approval_unverified")
        inline = (self.INLINE + "\n", self.INLINE, "own_section_changed")
        for before, after, reason in (inline, bullet):
            with self.subTest(before=before):
                self.approve("11", "`a.py` (new)")
                self.approve("12", "`b.py` (new)")
                self.append("11", NOTES + before + section("`b.py` (new)") + after)
                lines = self.scan()
                self.assertEqual(
                    [(f[1], f[6]) for f in (task_fields(lines, t) for t in ("11", "12"))],
                    [("unknown", reason), ("unknown", "peer_unapproved:11")])

    def test_path_rows_follow(self):
        self.approve("11", "`a.py` (new)")
        self.append("11", NOTES)
        rows, gaps = fc.claims_for_path(self.root, "a.py")
        self.assertEqual(([(r["task"], r["state"]) for r in rows], gaps), ([("11", "approved")], []))

    # The list as the last section: the notes then change the blank lines after it.

    def last_list(self, ending, separator="", notes=""):
        head = "---\nTask: t11_x.md\n---\n\n## Files to change\n\n- `a.py` (new)"
        self.write_plan("11", head + ending + separator + notes)

    def approve_last_list(self, ending):
        self.repo.task("11", plan="x")
        self.last_list(ending)
        fc.declare(self.root, "11", approved=True)

    def test_a_list_that_ends_the_plan(self):
        for ending in ("", "\n", "\n\n", "\r\n"):
            for separator in ("\n", "\n\n", "\n\n\n", "\r\n\r\n"):
                with self.subTest(ending=ending, separator=separator):
                    self.approve_last_list(ending)
                    self.last_list(ending, separator, NOTES.lstrip())
                    self.assertEqual(self.state(), self.APPROVED)
                    fc.declare(self.root, "11")
                    self.assertEqual(self.state(), self.APPROVED)
        self.write_plan("11", self.text("11").replace("`a.py`", "`b.py`"))
        self.assertEqual(self.state(), ("stale", "section_changed", False, {"proposed"}))

    def test_notes_that_add_to_such_a_list_are_refused(self):
        # The approved plan ends in an open fence, so the notes' first fence
        # marker closes it, and the line after it is one more file.
        ending = "\n\n```\nsample\n"
        self.approve_last_list(ending)
        self.last_list(ending, "", NOTES + "\n```\n- `b.py` (new)\n\n```\n")
        self.assertEqual(self.state(), ("stale", "section_changed", False, {"proposed"}))

    def test_a_damaged_record_of_such_a_plan_is_refused_too(self):
        self.approve_last_list("\n")
        self.last_list("\n", "\n\n", NOTES.lstrip())
        target = self.repo.p(".aitask-gates", "11", "claims", "declared.json")
        rec = read_json(target)
        rec["entries"] = []
        with open(target, "w") as fh:
            json.dump(rec, fh)
        raw = read_bytes(target)
        problem = "invalid_record:entry_missing"
        claim = fc.read_claim(self.root, "11")
        self.assertEqual((claim["state"], claim["reason"]), ("unreadable", problem))
        for write in (lambda: fc.declare(self.root, "11"), lambda: fc.add(self.root, "11", ["y.py"])):
            with self.assertRaises(fc.ClaimStoreUnreadable) as cm:
                write()
            self.assertEqual(str(cm.exception), problem)
            self.assertEqual(read_bytes(target), raw)


class StrictEnumerationTests(SeamMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.repo = Repo(self)
        self.root = self.repo.root
        for tid in ("11", "12"):
            self.repo.task(tid, plan=section("`f%s.py` (new)" % tid))
            fc.declare(self.root, tid, approved=True)

    def both(self):
        strict = fc.scan(self.root, now=time.time())
        legacy = pac.probe_status_source(self.root)
        return strict, legacy

    def assert_degraded(self, lines, n=1):
        self.assertTrue(lines[-1].startswith("SCAN:degraded|"), lines[-1])
        for l in lines_of(lines, "TASK:"):
            f = l.split("|")
            self.assertEqual(f[1], "unknown")
            self.assertEqual(f[6], "probe_failed:status:incomplete:%d" % n)

    def test_read_failure(self):
        target = self.repo.task("13")
        real_open = open

        def fake_open(path, *a, **k):
            if os.path.abspath(str(path)) == os.path.abspath(target):
                raise PermissionError(13, "denied", path)
            return real_open(path, *a, **k)
        with mock.patch.object(pac, "open", fake_open, create=True):
            strict, (ev, ids) = self.both()
        self.assert_degraded(strict)
        self.assertEqual(pac.last_status_failures[0][0], target)
        self.assertEqual(ev.status, "ok")
        self.assertNotIn("13", ids)

    def test_traversal_failure(self):
        self.repo.task("5_1")
        real_walk = os.walk
        drop = self.repo.p("aitasks", "t5")

        def fake_walk(top, *a, **k):
            onerror = k.get("onerror")
            for dirpath, dirnames, filenames in real_walk(top, *a, **k):
                if "t5" in dirnames:
                    dirnames.remove("t5")
                    if onerror:
                        onerror(OSError(13, "denied", drop))
                yield dirpath, dirnames, filenames
        with mock.patch.object(pac.os, "walk", fake_walk):
            strict, (ev, ids) = self.both()
        self.assert_degraded(strict)
        self.assertEqual(ev.status, "ok")
        self.assertNotIn("5_1", ids)

    def test_unterminated_frontmatter(self):
        with open(self.repo.task_path("13"), "w") as fh:
            fh.write("---\nstatus: Implementing\n")
        strict, (ev, ids) = self.both()
        self.assert_degraded(strict)
        self.assertEqual(ev.status, "ok")
        self.assertIn("13", ids)  # the legacy reader keeps parsing to end of file

    def test_missing_status(self):
        with open(self.repo.task_path("13"), "w") as fh:
            fh.write("---\npriority: high\n---\n")
        strict, (ev, ids) = self.both()
        self.assert_degraded(strict)
        self.assertEqual(ev.status, "ok")
        self.assertNotIn("13", ids)

    @unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0, "root ignores permissions")
    def test_chmod_variants(self):
        path = self.repo.task("13")
        os.chmod(path, 0)
        self.addCleanup(os.chmod, path, 0o644)
        strict, (ev, ids) = self.both()
        self.assert_degraded(strict)
        self.assertEqual((ev.status, "13" in ids), ("ok", False))
        os.chmod(path, 0o644)
        self.repo.task("5_1")
        d = self.repo.p("aitasks", "t5")
        os.chmod(d, 0)
        self.addCleanup(os.chmod, d, 0o755)
        strict, (ev, ids) = self.both()
        self.assert_degraded(strict)
        self.assertEqual((ev.status, "5_1" in ids), ("ok", False))

    def test_clean_tree_is_ok(self):
        strict, (ev, ids) = self.both()
        self.assertTrue(strict[-1].startswith("SCAN:ok|"))
        sev, sids = pac.probe_status_source(self.root, strict=True)
        self.assertEqual((sev.status, sorted(sids)), (ev.status, sorted(ids)))


class UnclaimedTests(SeamMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.repo = Repo(self)
        self.root = self.repo.root

    def test_each_untracked_file_is_listed(self):
        self.repo.task("11", plan=section("`pkg/a.py` (new)"))
        fc.declare(self.root, "11", approved=True)
        self.repo.write("pkg/a.py")
        self.repo.write("pkg/b.py")
        lines = fc.scan(self.root, now=time.time())
        self.assertEqual(lines_of(lines, "UNCLAIMED"), ["UNCLAIMED:pkg/b.py"])

    def test_rename_to_a_declared_path(self):
        self.repo.write("old.py", commit=True)
        _git(self.root, "mv", "old.py", "new.py")
        self.repo.task("11", plan=section("`new.py` (new)", "`old.py`"))
        fc.declare(self.root, "11", approved=True)
        lines = fc.scan(self.root, now=time.time())
        self.assertEqual(lines_of(lines, "UNCLAIMED"), [])

    def test_unsupported_names(self):
        self.repo.task("11", plan=section("`a.py` (new)"))
        fc.declare(self.root, "11", approved=True)
        self.repo.write("plain.py")
        baseline = fc.scan(self.root, now=1000.0)
        self.repo.write("bad\nname.py")
        made = 1
        try:
            with open(os.path.join(self.root.encode(), b"caf\xe9.py"), "w") as fh:
                fh.write("x")
            made += 1
        except OSError:
            pass
        lines = fc.scan(self.root, now=1000.0)
        self.assertEqual(lines_of(lines, "UNCLAIMED_UNKNOWN"),
                         ["UNCLAIMED_UNKNOWN:unsupported_names|%d" % made])
        self.assertEqual(lines_of(lines, "UNCLAIMED:"), lines_of(baseline, "UNCLAIMED:"))
        self.assertEqual(lines_of(lines, "TASK:"), lines_of(baseline, "TASK:"))
        self.assertIsNotNone(fc.complete_output("\n".join(lines)))

    def test_git_failure(self):
        self.repo.task("11", plan=section("`a.py` (new)"))
        fc.declare(self.root, "11", approved=True)
        baseline = fc.scan(self.root, now=1000.0)
        with mock.patch.object(fc, "_GIT_STATUS", lambda root: ([], 0, "git_failed")):
            lines = fc.scan(self.root, now=1000.0)
        self.assertEqual(lines_of(lines, "UNCLAIMED"), ["UNCLAIMED_UNKNOWN:git_failed"])
        self.assertEqual(lines_of(lines, "TASK:"), lines_of(baseline, "TASK:"))


# --- snapshot ---------------------------------------------------------------------------


class Clock:
    """Controlled time; ``t = None`` follows the real clock."""

    def __init__(self, t):
        self.t = t

    def __call__(self):
        return time.time() if self.t is None else self.t


def _child_script(body):
    return [sys.executable, "-c", textwrap.dedent(body)]


class SnapshotTests(SeamMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.repo = Repo(self)
        self.root = self.repo.root
        self.repo.task("11", plan=section("`a.py` (new)"))
        self.repo.task("12", plan=section("`b.py` (new)"))
        fc.declare(self.root, "11", approved=True)
        fc.declare(self.root, "12", approved=True)
        self.clock = Clock(10000.0)
        p = mock.patch.object(fc, "_now", self.clock)
        p.start()
        self.addCleanup(p.stop)
        self.env = mock.patch.dict(os.environ, {bounded_run.GRACE_ENV: "1"})
        self.env.start()
        self.addCleanup(self.env.stop)

    def publish(self, generated):
        fc._publish(self.root, generated, fc.scan(self.root, now=generated))

    def hold_lock(self):
        holder = subprocess.Popen([sys.executable, "-c", textwrap.dedent("""
            import fcntl, os, sys, time
            fd = os.open(sys.argv[1], os.O_RDWR | os.O_CREAT)
            fcntl.flock(fd, fcntl.LOCK_EX)
            print("locked", flush=True)
            time.sleep(60)
        """), self.repo.p(".aitask-gates", ".claims-scan.lock")], stdout=subprocess.PIPE, text=True)
        self.addCleanup(holder.stdout.close)
        self.addCleanup(holder.wait)
        self.addCleanup(holder.kill)
        self.assertEqual(holder.stdout.readline().strip(), "locked")

    def refresh_to(self, lines_fn):
        return mock.patch.object(fc, "_refresh_cmd", lines_fn)

    def test_fresh_snapshot_is_printed_as_is(self):
        self.publish(9995.0)
        out = fc.cached_scan(self.root, 10)
        self.assertEqual(out[-1], "SCAN:ok|9995.000|-")

    def test_expired_clear_never_survives(self):
        self.publish(9000.0)
        self.assertEqual(task_fields(fc.read_snapshot(self.root)[1], "11")[1], "clear")
        self.repo.plan("12", section("`a.py` (new)"))
        fc.declare(self.root, "12", approved=True)
        self.hold_lock()
        out = fc.cached_scan(self.root, 10, wait=0.2)
        self.assertEqual(out[-1], "SCAN:expired|9000.000|snapshot_expired")
        self.assertEqual(task_fields(out, "11")[1:2] + [task_fields(out, "11")[6]],
                         ["unknown", "snapshot_expired"])
        self.assertEqual(lines_of(out, "PAIR:"), [])
        self.assertEqual(fc.read_snapshot(self.root)[0], 9000.0)

    def test_stalled_lock_holder_is_bounded(self):
        self.hold_lock()
        start = time.monotonic()
        out = fc.cached_scan(self.root, 10, wait=0.3)
        self.assertLess(time.monotonic() - start, 2)
        self.assertEqual(out, ["SCAN:expired|-|snapshot_expired"])

    def test_stalled_worker(self):
        pidfile = self.repo.p("worker.pid")
        body = ("import os, sys, time\n"
                "open(sys.argv[1], 'w').write('%d %d' % (os.getpid(), os.getpgid(0)))\n"
                "time.sleep(30)\n")
        with self.refresh_to(lambda root: _child_script(body) + [pidfile]):
            start = time.monotonic()
            out = fc.cached_scan(self.root, 10, refresh_timeout=1)
            self.assertLess(time.monotonic() - start, 1 + 1 + 1.5)
        self.assertEqual(out[-1], "SCAN:expired|-|refresh_timeout")
        self.assertIsNone(fc.read_snapshot(self.root))
        # This fixture's own worker, by pid and process group, is gone.
        with open(pidfile) as fh:
            pid, pgid = (int(x) for x in fh.read().split())
        self.assertNotEqual(pgid, os.getpgid(0))
        with self.assertRaises(ProcessLookupError):
            os.kill(pid, 0)
        with self.assertRaises(ProcessLookupError):
            os.killpg(pgid, 0)
        self.clock.t = None  # the real child stamps real time
        out = fc.cached_scan(self.root, 10)
        # The real child has no test seams (no locks ref here: degraded), but its
        # output is complete, so the second caller publishes it.
        self.assertIn(out[-1].split("|")[0], ("SCAN:ok", "SCAN:degraded"), out[-1])
        snap = fc.read_snapshot(self.root)
        self.assertIsNotNone(snap)
        self.assertEqual(snap[1], out)

    def test_incomplete_output_is_not_published(self):
        with self.refresh_to(lambda root: _child_script("print('TASK:11|clear|X|declared|live|-|-')")):
            out = fc.cached_scan(self.root, 10)
        self.assertEqual(out[-1], "SCAN:expired|-|refresh_incomplete")
        self.assertIsNone(fc.read_snapshot(self.root))
        with self.refresh_to(lambda root: _child_script("import sys; sys.exit(3)")):
            out = fc.cached_scan(self.root, 10)
        self.assertEqual(out[-1], "SCAN:expired|-|refresh_failed")

    def test_exact_boundary(self):
        self.assertTrue(fc.is_fresh(9990.001, 10000.0, 10))
        self.assertFalse(fc.is_fresh(9990.0, 10000.0, 10))
        self.assertFalse(fc.is_fresh(10001.0, 10000.0, 10))
        # Initial read: 9.999 s old prints as-is.
        self.publish(9990.001)
        self.assertEqual(fc.cached_scan(self.root, 10)[-1], "SCAN:ok|9990.001|-")
        # Exactly 10 s old: refresh path; lock held elsewhere -> wait poll expires.
        self.publish(9990.0)
        self.hold_lock()
        out = fc.cached_scan(self.root, 10, wait=0.2)
        self.assertEqual(out[-1], "SCAN:expired|9990.000|snapshot_expired")

    def test_exact_boundary_under_lock_and_after_refresh(self):
        # Re-check under the lock: the snapshot turns fresh between the first read
        # and the lock (a refresher published it); 10 s exactly is still expired.
        self.publish(9990.0)
        calls = {"n": 0}
        real = fc.read_snapshot

        def read(root):
            calls["n"] += 1
            return real(root)
        with mock.patch.object(fc, "read_snapshot", read), \
                self.refresh_to(lambda root: _child_script(
                    "print('SCAN:ok|9990.000|-')")):
            out = fc.cached_scan(self.root, 10)
        self.assertEqual(calls["n"], 2)
        # Post-refresh: a completed refresh exactly 10 s old at return is expired.
        self.assertEqual(out[-1], "SCAN:expired|9990.000|refresh_too_slow")
        self.assertEqual(fc.read_snapshot(self.root)[0], 9990.0)
        # Future GENERATED is not fresh at the initial read.
        self.publish(10001.0)
        with self.refresh_to(lambda root: _child_script("print('SCAN:ok|10000.000|-')")):
            out = fc.cached_scan(self.root, 10)
        self.assertEqual(out[-1], "SCAN:ok|10000.000|-")

    def test_wait_poll_sees_a_fresh_snapshot(self):
        self.publish(9000.0)
        self.hold_lock()
        reads = {"n": 0}
        real = fc.read_snapshot

        def read(root):
            reads["n"] += 1
            if reads["n"] == 3:
                self.publish(9990.001)
            return real(root)
        with mock.patch.object(fc, "read_snapshot", read):
            out = fc.cached_scan(self.root, 10, wait=1)
        self.assertEqual(out[-1], "SCAN:ok|9990.001|-")

    def test_slow_success(self):
        clock = self.clock

        def cmd(root):
            clock.t = 10000.0
            return _child_script("""
                import time
                time.sleep(0.3)
                print('TASK:11|clear|UNKNOWN|declared|status_only|-|-')
                print('SCAN:ok|10000.000|-')
            """)

        real_run = bounded_run.run_bounded

        def slow_run(c, timeout, **kw):
            res = real_run(c, timeout, **kw)
            clock.t = 10002.0  # the child took 2 s of controlled time
            return res
        with self.refresh_to(cmd), mock.patch.object(bounded_run, "run_bounded", slow_run):
            out = fc.cached_scan(self.root, 1, refresh_timeout=10)
        self.assertEqual(out[-1], "SCAN:expired|10000.000|refresh_too_slow")
        self.assertEqual(task_fields(out, "11")[1], "unknown")
        self.assertNotIn("clear", "\n".join(lines_of(out, "TASK:")).split("|"))
        self.assertEqual(fc.read_snapshot(self.root)[0], 10000.0)
        again = fc.cached_scan(self.root, 60)
        self.assertEqual(again[-1], "SCAN:ok|10000.000|-")
        self.assertEqual(task_fields(again, "11")[1], "clear")


class CancellableScanTests(SeamMixin, unittest.TestCase):
    """``cached_scan`` with ``cancelled`` / ``grace``: when it returns, what it
    publishes, and who holds the refresh lock while a killed scan is still there."""

    # The leader dies on TERM; its child ignores it and has memory to tear down,
    # so it outlives the leader by a few milliseconds even after a KILL.
    LEADER = """
        import subprocess, sys, time
        child = ("import os, signal, sys, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); "
                 "b = bytearray(150 * 1024 * 1024); "
                 "open(sys.argv[1], 'w').write('%d' % os.getpgid(0)); time.sleep(60)")
        subprocess.Popen([sys.executable, "-c", child, sys.argv[1]])
        time.sleep(60)
    """

    def setUp(self):
        super().setUp()
        self.repo = Repo(self)
        self.root = self.repo.root
        self.repo.task("11", plan=section("`a.py` (new)"))
        fc.declare(self.root, "11", approved=True)
        self.lock_path = self.repo.p(".aitask-gates", ".claims-scan.lock")
        self.pgfile = self.repo.p("group")
        self.addCleanup(self._no_lock_is_kept)

    def _no_lock_is_kept(self):
        end = time.monotonic() + 5
        while fc._kept and time.monotonic() < end:
            time.sleep(0.02)
        self.assertEqual((fc._kept, fc._releaser), ([], None))

    def stubborn(self):
        return mock.patch.object(
            fc, "_refresh_cmd", lambda root: _child_script(self.LEADER) + [self.pgfile])

    def group(self):
        try:
            with open(self.pgfile) as fh:
                return int(fh.read() or 0)
        except FileNotFoundError:
            return 0

    def take_lock(self):
        """A second open file, so it conflicts like another process would."""
        fd = os.open(self.lock_path, os.O_RDWR | os.O_CREAT)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except BlockingIOError:
            return False
        finally:
            os.close(fd)

    def take_lock_elsewhere(self, seconds):
        """Whether a separate process gets the lock within ``seconds``."""
        body = """
            import fcntl, os, sys, time
            fd, end = os.open(sys.argv[1], os.O_RDWR), time.monotonic() + float(sys.argv[2])
            while True:
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    sys.exit(0)
                except BlockingIOError:
                    if time.monotonic() > end:
                        sys.exit(1)
                    time.sleep(0.01)
        """
        return subprocess.run(_child_script(body) + [self.lock_path, str(seconds)],
                              timeout=30).returncode == 0

    def observe(self):
        """A thread that keeps trying the lock from the moment the child runs.
        ``early`` is set when it ever got it while the group still existed."""
        result = {"early": False, "taken": False}

        def run():
            end = time.monotonic() + 30
            while not self.group() and time.monotonic() < end:
                time.sleep(0.005)
            pgid = self.group()
            while time.monotonic() < end:
                if self.take_lock():
                    result["early"] = bounded_run._group_alive(pgid)
                    result["taken"] = True
                    return
                time.sleep(0.0005)
        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        return thread, result

    def test_the_lock_outlasts_the_killed_group(self):
        for how in ("cancelled", "timeout"):
            with self.subTest(how):
                if os.path.exists(self.pgfile):
                    os.unlink(self.pgfile)
                thread, result = self.observe()
                kw = ({"cancelled": lambda: self.group() > 0, "refresh_timeout": 30}
                      if how == "cancelled" else
                      {"cancelled": lambda: False, "refresh_timeout": 2})
                with self.stubborn():
                    start = time.monotonic()
                    out = fc.cached_scan(self.root, 10, wait=0, grace=0.3, **kw)
                    took = time.monotonic() - start
                thread.join(30)
                self.assertEqual(out[-1], "SCAN:expired|-|%s" % (
                    "cancelled" if how == "cancelled" else "refresh_timeout"))
                self.assertGreater(self.group(), 0, "the fixture child never ran")
                self.assertLess(took, 30)
                self.assertEqual(result, {"early": False, "taken": True})
                self.assertIsNone(fc.read_snapshot(self.root))

    def keep(self, **kw):
        """A cancelled scan whose group cannot be confirmed gone. Returns the
        event that ends that, and the answer."""
        gone = threading.Event()
        real = bounded_run._group_alive
        p = mock.patch.object(bounded_run, "_group_alive",
                              lambda pgid: real(pgid) or not gone.is_set())
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(self._no_lock_is_kept)
        self.addCleanup(gone.set)
        started = []
        with mock.patch.object(fc, "_refresh_cmd", lambda root: (
                started.append(1), ["sleep", "60"])[1]):
            start = time.monotonic()
            out = fc.cached_scan(self.root, 10, wait=0, grace=0.1,
                                 cancelled=lambda: bool(started) and time.monotonic() - start > 0.2,
                                 **kw)
            self.assertLess(time.monotonic() - start, 0.2 + 0.1 + fc._GROUP_GONE_WAIT_S + 1)
        return gone, out

    def test_a_kept_lock_is_released_without_another_scan(self):
        gone, out = self.keep()
        self.assertEqual(out[-1], "SCAN:expired|-|cancelled")
        self.assertFalse(self.take_lock_elsewhere(0.6))
        with mock.patch.object(fc, "cached_scan", side_effect=AssertionError("no further scan")):
            gone.set()
            self.assertTrue(self.take_lock_elsewhere(5))
        self._no_lock_is_kept()

    def test_a_scan_beside_a_kept_lock_waits_like_any_other(self):
        gone, _ = self.keep()
        self.assertEqual(fc.cached_scan(self.root, 10, wait=0)[-1],
                         "SCAN:expired|-|snapshot_expired")
        gone.set()
        self._no_lock_is_kept()
        self.assertIn(fc.cached_scan(self.root, 10, wait=0)[-1].split("|")[0],
                      ("SCAN:ok", "SCAN:degraded"))

    def test_the_releasing_thread_ends_and_starts_again(self):
        gone, _ = self.keep()
        first = fc._releaser
        self.assertTrue(first.daemon)
        gone.set()
        self._no_lock_is_kept()
        first.join(5)
        self.assertFalse(first.is_alive())
        gone, _ = self.keep()
        self.assertIsNot(fc._releaser, first)
        self.assertFalse(self.take_lock())
        gone.set()
        self._no_lock_is_kept()
        self.assertTrue(self.take_lock())

    def test_a_thread_that_cannot_start(self):
        with mock.patch.object(threading.Thread, "start", side_effect=RuntimeError("no threads")):
            gone, out = self.keep()
        self.assertEqual(out[-1], "SCAN:expired|-|lock_cleanup_failed")
        gone.set()
        self.assertFalse(self.take_lock_elsewhere(0.6))   # the documented limit
        # The next call in this process is the second chance.
        self.assertIn(fc.cached_scan(self.root, 10, wait=0)[-1].split("|")[0],
                      ("SCAN:ok", "SCAN:degraded"))
        self.assertTrue(self.take_lock())

    def test_a_kept_lock_does_not_delay_process_exit(self):
        body = """
            import sys, time
            sys.path.insert(0, sys.argv[1])
            import bounded_run, file_claims as fc
            bounded_run._group_alive = lambda pgid: True
            fc._refresh_cmd = lambda root: ["sleep", "60"]
            start = time.monotonic()
            out = fc.cached_scan(sys.argv[2], 10, wait=0, refresh_timeout=0.1, grace=0.1)
            print(out[-1], len(fc._kept), flush=True)
        """
        start = time.monotonic()
        res = subprocess.run(_child_script(body) + [os.path.dirname(fc.__file__), self.root],
                             capture_output=True, text=True, timeout=30)
        self.assertLess(time.monotonic() - start, 10)
        self.assertEqual((res.returncode, res.stdout.strip()),
                         (0, "SCAN:expired|-|refresh_timeout 1"), res.stderr)
        self.assertTrue(self.take_lock())

    def test_a_cancel_before_the_start_starts_nothing(self):
        with mock.patch.object(bounded_run, "run_bounded",
                               side_effect=AssertionError("must not start")):
            out = fc.cached_scan(self.root, 10, wait=0, cancelled=lambda: True)
            self.assertEqual(out[-1], "SCAN:expired|-|cancelled")
            with self.assertRaises(fc.ClaimStoreRefused):
                fc.resolve_root(self.root, cancelled=lambda: True)
        self.assertTrue(self.take_lock())

    def test_may_start_is_asked_right_before_the_process(self):
        asked = []

        def no():
            # Everything that comes before the process is done: the lock is held.
            asked.append(self.take_lock())
            return False
        with mock.patch.object(bounded_run.subprocess, "Popen",
                               side_effect=AssertionError("must not start")):
            out = fc.cached_scan(self.root, 10, wait=0, may_start=no)
            self.assertEqual((out[-1], asked), ("SCAN:expired|-|not_started", [False]))
            with self.assertRaises(fc.ClaimStoreRefused) as caught:
                fc.resolve_root(self.root, may_start=lambda: False)
            self.assertEqual(str(caught.exception), "not_started")
        self.assertTrue(self.take_lock())

    def test_may_start_does_not_touch_a_running_process(self):
        answers = iter([True])   # a second question would raise
        out = fc.cached_scan(self.root, 10, wait=0, may_start=lambda: next(answers))
        self.assertIn(out[-1].split("|")[0], ("SCAN:ok", "SCAN:degraded"))
        answers = iter([True])
        self.assertEqual(fc.resolve_root(self.root, may_start=lambda: next(answers)),
                         fc.resolve_root(self.root))

    def test_the_new_arguments_do_not_change_a_normal_scan(self):
        out = fc.cached_scan(self.root, 10, wait=0, cancelled=lambda: False, grace=1.0,
                             may_start=lambda: True)
        self.assertIn(out[-1].split("|")[0], ("SCAN:ok", "SCAN:degraded"))
        self.assertEqual(fc.read_snapshot(self.root)[1], out)

    def test_the_defaults_run_as_before(self):
        calls = []
        real = bounded_run.run_bounded

        def record(*args, **kw):
            calls.append((args[1:], kw))
            return real(*args, **kw)
        with mock.patch.object(bounded_run, "run_bounded", record), \
                mock.patch.object(bounded_run, "wait_group_gone",
                                  side_effect=AssertionError("defaults never ask")):
            fc.cached_scan(self.root, 10)
            self.assertEqual(calls, [((fc.DEFAULT_REFRESH_TIMEOUT_S,), {})])
            self.assertEqual(fc.resolve_root(self.root), os.path.realpath(self.root))
            self.assertEqual(len(calls), 1)  # subprocess.run, as always


class CancellableLookupTests(unittest.TestCase):
    def setUp(self):
        self.repo = Repo(self)
        self.root = self.repo.root

    def test_the_same_answer(self):
        want = fc.resolve_root(self.root)
        self.assertEqual(fc.resolve_root(self.root, timeout=10, cancelled=lambda: False,
                                         grace=1.0), want)
        with tempfile.TemporaryDirectory() as empty:
            with self.assertRaises(fc.ClaimStoreRefused):
                fc.resolve_root(empty, timeout=10)

    def test_a_replacement_character_in_a_directory_name(self):
        """U+FFFD is a legal character. Only bytes that are not UTF-8 are refused."""
        base = tempfile.TemporaryDirectory()
        self.addCleanup(base.cleanup)
        good = os.path.join(os.path.realpath(base.name), "a\ufffdb")
        bad = os.path.join(os.path.realpath(base.name), os.fsdecode(b"a\xffb"))
        for path in (good, bad):
            shutil.copytree(self.root, path, symlinks=True)
        self.assertEqual(fc.resolve_root(good), good)
        self.assertEqual(fc.resolve_root(good, timeout=10), good)
        with self.assertRaises(fc.ClaimStoreRefused):
            fc.resolve_root(bad, timeout=10)
        with self.assertRaises(UnicodeDecodeError):   # as before these arguments existed
            fc.resolve_root(bad)

    def test_a_hanging_lookup_ends_in_time_with_its_whole_group(self):
        stubs = self.repo.p("stubs")
        pidfile = self.repo.p("pid")
        os.mkdir(stubs)
        with open(os.path.join(stubs, "git"), "w") as fh:
            fh.write("#!/bin/sh\ntrap '' TERM\necho $$ > %s\nsleep 60\n" % pidfile)
        os.chmod(os.path.join(stubs, "git"), 0o755)
        for how in ("timeout", "cancelled"):
            with self.subTest(how):
                if os.path.exists(pidfile):
                    os.unlink(pidfile)
                kw = ({"timeout": 1.0} if how == "timeout" else
                      {"timeout": 30, "cancelled": lambda: os.path.exists(pidfile)})
                with mock.patch.dict(os.environ, {"PATH": stubs + ":" + os.environ["PATH"]}):
                    start = time.monotonic()
                    with self.assertRaises(fc.ClaimStoreRefused) as caught:
                        fc.resolve_root(self.root, grace=0.3, **kw)
                self.assertEqual(str(caught.exception), "no_main_root")
                self.assertLess(time.monotonic() - start, 10)
                with open(pidfile) as fh:
                    pid = int(fh.read())
                end = time.monotonic() + 5
                while time.monotonic() < end:
                    try:
                        os.kill(pid, 0)
                    except ProcessLookupError:
                        break
                    time.sleep(0.01)
                with self.assertRaises(ProcessLookupError):
                    os.kill(pid, 0)


# --- restamp ------------------------------------------------------------------------------


def _questions():
    return [{"id": "q1", "text": "Approve?", "kind": "choice", "options": [
        {"id": "yes", "label": "Yes", "description": "Approve"},
        {"id": "no", "label": "No", "description": "Reject"}]}]


class RestampTests(SeamMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.repo = Repo(self)
        self.root = self.repo.root
        self.repo.task("11", plan=section("`a.py` (new)") + "\n## Steps\n\n- [ ] step\n")
        self.state = tempfile.mkdtemp(prefix="fc_state_")
        self.addCleanup(shutil.rmtree, self.state, True)
        self.rel = os.path.relpath(self.repo.plan_path("11"), self.root)
        store = Store(Path(self.state), Path(self.root))
        self.occ = store.open("test-run", "test-checkpoint", "opening-1",
                              _questions(), [self.rel])["session_id"]

    def restamp(self, verdict="FRESH", occ=None, state=None):
        line = "APPROVAL:%s|%s|detail" % (verdict, occ or self.occ)
        return fc.restamp(self.root, "11", line, self.root, state or self.state)

    def digest(self):
        rec = read_json(self.repo.p(".aitask-gates", "11", "claims", "declared.json"))
        return rec["approved_plan_digest"]

    def test_unchanged_plan_is_approved(self):
        self.assertEqual(self.restamp(), (True, "FRESH"))
        with open(self.repo.plan_path("11"), "rb") as fh:
            self.assertEqual(self.digest(), fc.plan_digest(fh.read()))
        self.assertTrue(fc.read_claim(self.root, "11")["approved"])

    def test_kind_conflict_is_never_an_approval(self):
        fc.add(self.root, "11", ["a.py/"])
        target = self.repo.p(".aitask-gates", "11", "claims", "declared.json")
        before = read_bytes(target)
        with self.assertRaises(fc.ClaimStoreRefused):
            self.restamp()
        self.assertEqual(read_bytes(target), before)
        self.assertFalse(fc.read_claim(self.root, "11")["approved"])
        out = io.StringIO()
        with mock.patch("sys.stdout", out):
            rc = fc.main(["--root", self.root, "restamp", "11", "--approval-line",
                          "APPROVAL:FRESH|%s|detail" % self.occ,
                          "--questions-project", self.root, "--questions-state", self.state])
        self.assertEqual((rc, out.getvalue().strip()), (1, "CLAIMS_ERROR:kind_conflict:a.py"))
        self.assertEqual(read_bytes(target), before)

    def test_checkbox_change_is_approved(self):
        text = read_bytes(self.repo.plan_path("11")).decode()
        with open(self.repo.plan_path("11"), "w") as fh:
            fh.write(text.replace("- [ ] step", "- [x] step"))
        self.assertEqual(self.restamp("BOOKKEEPING"), (True, "BOOKKEEPING"))

    def test_concurrent_revision_falls_back(self):
        fc.declare(self.root, "11", approved=True)
        old = self.digest()
        with open(self.repo.plan_path("11"), "a") as fh:
            fh.write("\nRevised after approval.\n")
        self.assertEqual(self.restamp(), (False, "snapshot_mismatch"))
        self.assertEqual(self.digest(), old)
        self.assertEqual(fc.read_claim(self.root, "11")["reason"], "approval_unverified")

    def test_closing_sections_grant_nothing(self):
        fc.declare(self.root, "11", approved=True)
        target = self.repo.p(".aitask-gates", "11", "claims", "declared.json")
        old = read_json(target)
        with open(self.repo.plan_path("11"), "a") as fh:
            fh.write(NOTES)
        for run, want in ((lambda: self.restamp("NOTES"), (False, "NOTES")),
                          (self.restamp, (False, "snapshot_mismatch")),
                          (lambda: fc.declare(self.root, "11") and None, None)):
            self.assertEqual(run(), want)
            new = read_json(target)
            for key in ("approved_at", "approved_plan_digest"):
                self.assertEqual(new[key], old[key])
            self.assertTrue(fc.read_claim(self.root, "11")["approved"])
        # Never approved: the closing sections do not make up for it.
        fc.clear(self.root, "11")
        self.assertEqual(self.restamp("NOTES"), (False, "NOTES"))
        self.assertIsNone(self.digest())
        self.assertFalse(fc.read_claim(self.root, "11")["approved"])

    def test_doubt_falls_back(self):
        missing_db = tempfile.mkdtemp(prefix="fc_nodb_")
        self.addCleanup(shutil.rmtree, missing_db, True)
        cases = [
            (dict(occ="0" * 32), "snapshot_unavailable"),
            (dict(state=missing_db), "no_state_db"),
            (dict(occ="-"), "FRESH"),
            (dict(verdict="PROFILE"), "PROFILE"),
            (dict(verdict="STALE"), "STALE"),
        ]
        for kw, detail in cases:
            self.assertEqual(self.restamp(**kw), (False, detail), kw)
            self.assertIsNone(self.digest())
        self.assertEqual(os.listdir(missing_db), [])


class ExpectedPlanDigestTests(SeamMixin, unittest.TestCase):
    """``declare --approved --expect-plan-sha256``: approval binds the plan bytes."""

    def setUp(self):
        super().setUp()
        self.repo = Repo(self)
        self.root = self.repo.root
        self.repo.task("11", plan=section("`a.py` (new)"))
        self.plan = self.repo.plan_path("11")
        self.sha = hashlib.sha256(read_bytes(self.plan)).hexdigest()
        self.record = self.repo.p(".aitask-gates", "11", "claims", "declared.json")

    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch("sys.stdout", out), mock.patch("sys.stderr", err):
            rc = fc.main(["--root", self.root, "declare", "11"] + list(args))
        return rc, out.getvalue().splitlines()

    def append(self, text):
        with open(self.plan, "a") as fh:
            fh.write(text)

    def test_matching_bytes_are_approved(self):
        self.assertEqual(self.run_cli("--approved", "--expect-plan-sha256", self.sha),
                         (0, ["DECLARED:11|declared|1|0"]))
        self.assertTrue(fc.read_claim(self.root, "11")["approved"])

    def test_changed_prose_is_declared_without_approval(self):
        self.append("\nLater words.\n")
        self.assertEqual(self.run_cli("--approved", "--expect-plan-sha256", self.sha),
                         (0, ["DECLARED:11|declared|0|1", "APPROVAL_SKIPPED:11|plan_changed"]))
        rec = read_json(self.record)
        self.assertIsNone(rec["approved_plan_digest"])
        self.assertIsNone(rec["approved_at"])

    def test_a_mismatch_keeps_the_earlier_approval_fields(self):
        self.run_cli("--approved")
        before = read_json(self.record)
        self.append("\nLater words.\n")
        self.run_cli("--approved", "--expect-plan-sha256", self.sha)
        after = read_json(self.record)
        for key in ("approved_plan_digest", "approved_at"):
            self.assertEqual(after[key], before[key])
        self.assertFalse(fc.read_claim(self.root, "11")["approved"])

    def test_the_compared_buffer_is_the_declared_one(self):
        real_open, reads = open, []

        def counting(path, *a, **kw):
            if os.path.realpath(str(path)) == os.path.realpath(self.plan):
                reads.append(path)
            return real_open(path, *a, **kw)

        with mock.patch.object(fc, "declare", return_value={}) as declare, \
                mock.patch.object(fc, "open", counting, create=True):
            fc.declare_expected(self.root, "11", self.sha)
        self.assertEqual(len(reads), 1)
        self.assertEqual(declare.call_args.kwargs["plan_bytes"], read_bytes(self.plan))

    def test_misuse_exits_2_and_writes_nothing(self):
        for args in (["--approved", "--expect-plan-sha256", "abc"],
                     ["--approved", "--expect-plan-sha256", ""],
                     ["--approved", "--expect-plan-sha256", self.sha.upper()],
                     ["--approved", "--expect-plan-sha256", self.sha + "\n"],
                     ["--expect-plan-sha256", self.sha]):
            self.assertEqual(self.run_cli(*args), (2, []), args)
        self.assertFalse(os.path.exists(self.record))


# --- decision table and seams --------------------------------------------------------------

CLAIM_STATES = ("declared-approved", "declared-none-approved", "declared-unverified", "partial",
                "absent", "stale", "malformed", "malformed-empty-section")
# States whose entries read approved, so a shared path between two of them is an
# approved intersection. A sole `none` claims nothing, so it cannot intersect.
APPROVED_SIDE = ("declared-approved", "partial")
NO_ENTRIES = ("declared-none-approved",)
OWN_CLEAR_OK = ("declared-approved", "declared-none-approved")


class VerdictDecisionTableTests(SeamMixin, unittest.TestCase):
    """Expected answers come from the rules written here, never from the module."""

    def setUp(self):
        super().setUp()
        self.repo = Repo(self)
        self.root = self.repo.root

    def build(self, tid, state, path, inter_path):
        """Declare ``tid`` in ``state``; ``path`` is its own file, ``inter_path`` a
        shared one (or None)."""
        files = ["`%s` (new)" % path] + (["`%s` (new)" % inter_path] if inter_path else [])
        if state == "declared-none-approved":
            self.repo.task(tid, plan=section("none"))
            fc.declare(self.root, tid, approved=True)
            if inter_path:
                fc.add(self.root, tid, [inter_path])
        elif state == "declared-approved":
            self.repo.task(tid, plan=section(*files))
            fc.declare(self.root, tid, approved=True)
        elif state == "declared-unverified":
            self.repo.task(tid, plan=section(*files))
            fc.declare(self.root, tid)
        elif state == "partial":
            self.repo.task(tid, plan=section(*(files + ["`untracked_%s.py`" % tid])))
            fc.declare(self.root, tid, approved=True)
        elif state == "absent":
            self.repo.task(tid, plan=section(*files))
            if inter_path:
                fc.add(self.root, tid, [inter_path])
        elif state == "stale":
            self.repo.task(tid, plan=section(*files))
            fc.declare(self.root, tid, approved=True)
            self.repo.plan(tid, section(*(files + ["`more_%s.py` (new)" % tid])))
        elif state == "malformed":
            self.repo.task(tid, plan=section(*(files + ["`/abs.py`"])))
            fc.declare(self.root, tid, approved=True)
        elif state == "malformed-empty-section":
            self.repo.task(tid, plan="## Files to change\n\nprose\n")
            fc.declare(self.root, tid, approved=True)
            if inter_path:
                fc.add(self.root, tid, [inter_path])

    def expected(self, own, peer, inter, tier, scan_state):
        """(own verdict, peer verdict) from the stated rules alone."""
        if scan_state != "ok":
            return "unknown", "unknown"
        # An intersection is approved only between approved entries of two
        # blocking-tier tasks; the own task is always blocking here.
        eff = "none" if inter == "none" else (
            "approved" if inter == "approved" and tier == "blocking" else "proposed")

        def verdict(me, other, other_tier):
            if eff == "approved":
                return "overlap"
            peer_ok = other in OWN_CLEAR_OK or other_tier == "advisory"
            if me in OWN_CLEAR_OK and peer_ok and eff == "none":
                return "clear"
            return "unknown"
        return verdict(own, peer, tier), verdict(peer, own, "blocking")

    def feasible(self, own, peer, inter):
        """Skip rule: a shared path needs entries on both sides; an approved one
        needs both sides approved; a proposed one needs at least one side not."""
        if inter == "none":
            return True
        if own in NO_ENTRIES or peer in NO_ENTRIES:
            return False
        both = own in APPROVED_SIDE and peer in APPROVED_SIDE
        return both if inter == "approved" else not both

    def run_case(self, own, peer, inter, tier, scan_state):
        shutil.rmtree(self.repo.p(".aitask-gates"), ignore_errors=True)
        shutil.rmtree(self.repo.p("aitasks"))
        shutil.rmtree(self.repo.p("aiplans"))
        os.makedirs(self.repo.p("aitasks"))
        os.makedirs(self.repo.p("aiplans"))
        shared = "shared.py" if inter != "none" else None
        self.build("11", own, "own.py", shared)
        self.build("12", peer, "peer.py", shared)
        if tier == "advisory":
            with open(self.repo.task_path("12"), "w") as fh:
                fh.write("---\nstatus: Implementing\nupdated_at: 2020-01-01 10:00\n---\n")
        if scan_state == "degraded":
            with mock.patch.object(pac, "probe_lock_source",
                                   lambda root: (pa.SourceEvidence("lock", "unavailable", None, "x"), {})):
                lines = fc.scan(self.root, now=time.time())
        elif scan_state == "expired":
            fc._publish(self.root, 1000.0, fc.scan(self.root, now=1000.0))
            with mock.patch.object(fc, "_now", lambda: 5000.0), \
                    mock.patch.object(fc, "_refresh", lambda root, t: (None, "refresh_failed")):
                lines = fc.cached_scan(self.root, 10)
            self.assertEqual(lines[-1], "SCAN:expired|1000.000|refresh_failed")
        else:
            lines = fc.scan(self.root, now=time.time())
        return lines

    def test_table(self):
        n = 0
        for own, peer, inter, tier, scan_state in itertools.product(
                CLAIM_STATES, CLAIM_STATES, ("none", "proposed", "approved"),
                ("blocking", "advisory"), ("ok", "degraded", "expired")):
            if not self.feasible(own, peer, inter):
                continue
            n += 1
            lines = self.run_case(own, peer, inter, tier, scan_state)
            exp_own, exp_peer = self.expected(own, peer, inter, tier, scan_state)
            label = (own, peer, inter, tier, scan_state)
            self.assertEqual(task_fields(lines, "11")[1], exp_own, label)
            self.assertEqual(task_fields(lines, "12")[1], exp_peer, label)
            pairs = lines_of(lines, "PAIR:")
            if scan_state == "ok":
                self.assertEqual(len(pairs), 0 if inter == "none" else 1, label)
                if inter != "none":
                    level = "approved" if (inter == "approved" and tier == "blocking") else "proposed"
                    self.assertEqual(pairs, ["PAIR:11|12|%s|shared.py" % level], label)
            else:
                self.assertEqual(pairs, [], label)
        self.assertEqual(n, 678)


EXTERNAL_SEAMS = (
    (pac, "probe_lock_source", ["root"]),
    (pac, "probe_status_source", ["root", "task_dir", "strict"]),
    (pac, "classify_liveness", ["lock_meta", "is_implementing", "local_host"]),
    (pac, "resolve_corpora", ["root"]),
    (pac, "task_file_for", ["root", "task_id"]),
    (pac, "plan_path_for", ["root", "task_id"]),
    (pac, "parse_ts", ["value"]),
    (pac, "_local_host", []),
    (pa, "tier", ["claim", "max_claim_age_s", "now"]),
    (parallel_admission_vocab, "encode_path", ["path"]),
    (workflow_phase, "phase_from_ledger_text", ["text", "end_recorded"]),
    (projection, "normalize_bookkeeping", ["data"]),
    (Store, "snapshot", ["self", "session_id", "path"]),
    (bounded_run, "run_bounded", ["cmd", "timeout", "env", "stop_grace", "cwd",
                                  "cancelled", "on_start", "grace", "may_start",
                                  "decode_errors"]),
    (bounded_run, "wait_group_gone", ["pgid", "timeout"]),
)


class SeamContractTests(unittest.TestCase):
    def test_signatures(self):
        for mod, name, params in EXTERNAL_SEAMS:
            fn = getattr(mod, name)
            self.assertEqual(list(inspect.signature(fn).parameters)[:len(params)], params, name)

    def test_inflight_claim_and_constants(self):
        fields = set(pa.InflightClaim.__dataclass_fields__)
        self.assertTrue({"ref", "liveness", "claim_at_s", "claim_age_reason"} <= fields)
        self.assertEqual(pa.MAX_CLAIM_AGE_S, 14 * 24 * 3600)
        self.assertEqual(workflow_phase.UNKNOWN_PHASE, "UNKNOWN")
        self.assertTrue(hasattr(pac, "_LIVENESS") and hasattr(pac, "_LOCAL_HOST"))
        self.assertTrue(hasattr(pac, "last_status_failures"))
        self.assertTrue(hasattr(bounded_run, "GRACE_ENV"))


class RecordValidationTests(SeamMixin, unittest.TestCase):
    """A damaged declaration reads ``unreadable``, never a smaller claim."""

    def setUp(self):
        super().setUp()
        self.repo = Repo(self)
        self.root = self.repo.root
        for tid in ("11", "12"):
            self.repo.task(tid, plan=section("`x.py` (new)"))
            fc.declare(self.root, tid, approved=True)
        self.target = self.repo.p(".aitask-gates", "12", "claims", "declared.json")

    def damage(self, fn):
        rec = read_json(self.target)
        fn(rec)
        with open(self.target, "w") as fh:
            json.dump(rec, fh)

    def assert_conservative(self, reason_part):
        claim = fc.read_claim(self.root, "12")
        self.assertEqual(claim["state"], "unreadable")
        self.assertIn(reason_part, claim["reason"])
        lines = fc.scan(self.root, now=time.time())
        self.assertNotIn("clear", [task_fields(lines, t)[1] for t in ("11", "12")])
        self.assertEqual(task_fields(lines, "12")[1], "unknown")
        _, gaps = fc.claims_for_path(self.root, "x.py")
        self.assertEqual([g["owner"] for g in gaps], ["12"])

    def test_control_both_overlap(self):
        lines = fc.scan(self.root, now=time.time())
        self.assertEqual(task_fields(lines, "11")[1], "overlap")
        self.assertEqual(task_fields(lines, "12")[1], "overlap")

    def test_an_empty_entry_object(self):
        self.damage(lambda r: r.__setitem__("entries", [{}]))
        self.assert_conservative("bad_entry")

    def test_an_emptied_declaration_disagrees_with_its_plan(self):
        self.damage(lambda r: r.__setitem__("entries", []))
        self.assert_conservative("entry_missing")

    def test_invalid_field_types(self):
        cases = [
            ("plan", ["aiplans/p12_x.md"], "bad_plan"),
            ("plan", "../outside.md", "bad_plan"),
            ("entries", {"x.py": 1}, "bad_entries"),
            ("state", ["declared"], "bad_state"),
            ("approved_plan_digest", 7, "bad_approved_plan_digest"),
            ("section_digest", "zz", "bad_section_digest"),
            ("approved_at", "yesterday", "bad_approved_at"),
            ("checkout", "/repo/B", "bad_checkout"),
            ("task", "11", "bad_task"),
            ("kind", "observed", "bad_kind"),
            ("reason", {"a": 1}, "bad_reason"),
        ]
        good = read_bytes(self.target)
        for key, value, reason in cases:
            with self.subTest(key=key, value=value):
                with open(self.target, "wb") as fh:
                    fh.write(good)
                self.damage(lambda r: r.__setitem__(key, value))
                self.assert_conservative(reason)

    def test_invalid_entry_fields(self):
        cases = [
            ("path", ["x.py"]), ("path", "./x.py"), ("path", "../x.py"), ("kind", "dir"),
            ("state", "granted"), ("origin", "hook"), ("resolved", "yes"), ("new", 1),
            ("declared_at", None),
        ]
        good = read_bytes(self.target)
        for key, value in cases:
            with self.subTest(key=key, value=value):
                with open(self.target, "wb") as fh:
                    fh.write(good)
                self.damage(lambda r: r["entries"][0].__setitem__(key, value))
                self.assert_conservative("invalid_record")

    def test_a_missing_entry_key_and_a_duplicate(self):
        good = read_bytes(self.target)
        self.damage(lambda r: r["entries"][0].pop("origin"))
        self.assert_conservative("bad_entry")
        with open(self.target, "wb") as fh:
            fh.write(good)
        self.damage(lambda r: r["entries"].append(dict(r["entries"][0])))
        self.assert_conservative("duplicate_entry")

    def test_not_valid_json_shape(self):
        for raw in (b"[]", b"null", b'"declared"'):
            with self.subTest(raw=raw):
                with open(self.target, "wb") as fh:
                    fh.write(raw)
                self.assert_conservative("invalid_record")

    def test_cli_show_and_path_report_without_a_traceback(self):
        self.damage(lambda r: r.__setitem__("plan", ["x"]))
        for argv, want in ((["show", "12"], "CLAIM:12|unreadable|"),
                           (["path", "x.py"], "GAP:12|declared.json|")):
            out = io.StringIO()
            with mock.patch("sys.stdout", out):
                rc = fc.main(["--root", self.root] + argv)
            self.assertEqual(rc, 0)
            self.assertIn(want, out.getvalue())


class ResolutionConsistencyTests(SeamMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.repo = Repo(self)
        self.root = self.repo.root
        self.repo.task("11", plan=section("`x.py` (new)", "`missing.py`"))
        rec = fc.declare(self.root, "11", approved=True)
        self.assertEqual(rec["state"], "partial")
        for tid in ("12", "13"):
            self.repo.task(tid, plan=section("`%s.py` (new)" % tid))
            fc.declare(self.root, tid, approved=True)
        self.target = self.repo.p(".aitask-gates", "11", "claims", "declared.json")

    def damage(self, fn):
        rec = read_json(self.target)
        fn(rec)
        with open(self.target, "w") as fh:
            json.dump(rec, fh)

    def verdicts(self):
        lines = fc.scan(self.root, now=time.time())
        return [task_fields(lines, t)[1] for t in ("11", "12", "13")]

    def test_control_partial_blocks_clear(self):
        self.assertNotIn("clear", self.verdicts())

    def test_partial_relabelled_declared_is_unreadable(self):
        self.damage(lambda r: r.update(state="declared", reason=None))
        claim = fc.read_claim(self.root, "11")
        self.assertEqual((claim["state"], claim["reason"]),
                         ("unreadable", "invalid_record:resolution_state_mismatch"))
        self.assertNotIn("clear", self.verdicts())

    def test_declared_relabelled_partial_is_unreadable(self):
        def fn(r):
            for e in r["entries"]:
                e["resolved"] = True
        self.damage(fn)
        self.assertEqual(fc.read_claim(self.root, "11")["reason"],
                         "invalid_record:resolution_state_mismatch")

    def test_new_marker_must_match_the_plan(self):
        self.damage(lambda r: r["entries"][0].update(new=False))
        self.assertEqual(fc.read_claim(self.root, "11")["reason"],
                         "invalid_record:entry_new_mismatch")


class WriterValidationTests(SeamMixin, unittest.TestCase):
    """declare and add refuse a damaged declaration under their lock."""

    def setUp(self):
        super().setUp()
        self.repo = Repo(self)
        self.root = self.repo.root
        self.repo.task("11", plan=section("`x.py` (new)"))
        fc.declare(self.root, "11", approved=True)
        self.target = self.repo.p(".aitask-gates", "11", "claims", "declared.json")
        self.good = read_bytes(self.target)

    def damaged_values(self):
        rec = json.loads(self.good)
        out = []
        for key, value in (("entries", 5), ("plan", ["x"]), ("state", None)):
            r = json.loads(self.good)
            r[key] = value
            out.append(json.dumps(r).encode())
        r = json.loads(self.good)
        r["entries"][0]["path"] = ["x.py"]
        out.append(json.dumps(r).encode())
        return out + [b"[]", b"null", b"7", json.dumps(dict(rec, entries=[{}])).encode()]

    def test_declare_and_add_refuse_and_keep_the_bytes(self):
        for raw in self.damaged_values():
            for verb in ("declare", "add"):
                with self.subTest(raw=raw[:40], verb=verb):
                    with open(self.target, "wb") as fh:
                        fh.write(raw)
                    with self.assertRaises(fc.ClaimStoreUnreadable) as cm:
                        if verb == "declare":
                            fc.declare(self.root, "11")
                        else:
                            fc.add(self.root, "11", ["y.py"])
                    self.assertTrue(str(cm.exception).startswith("invalid_record:"),
                                    str(cm.exception))
                    self.assertEqual(read_bytes(self.target), raw)

    def test_cli_reports_and_clear_recovers(self):
        with open(self.target, "wb") as fh:
            fh.write(b"[]")
        for argv in (["declare", "11"], ["declare", "11", "--approved"], ["add", "11", "y.py"]):
            out = io.StringIO()
            with mock.patch("sys.stdout", out):
                rc = fc.main(["--root", self.root] + argv)
            self.assertEqual((rc, out.getvalue().strip()),
                             (1, "CLAIMS_ERROR:invalid_record:not_object"))
        self.assertEqual(read_bytes(self.target), b"[]")
        self.assertEqual(fc.clear(self.root, "11"), "removed")
        self.assertEqual(fc.declare(self.root, "11")["state"], "declared")

    def test_a_null_generic_record_is_not_missing(self):
        path = self.repo.p(".aitask-gates", "11", "claims", "foreign.json")
        with open(path, "wb") as fh:
            fh.write(b"null")
        with self.assertRaises(fc.ClaimStoreUnreadable):
            fc.update_json(self.root, "11", "foreign.json", lambda old: {"checkout": "/r"})
        self.assertEqual(read_bytes(path), b"null")


class WriterConsistencyTests(SeamMixin, unittest.TestCase):
    """Structurally valid but plan-inconsistent declarations: writers refuse them
    exactly when ``read_claim`` reports them damaged."""

    def setUp(self):
        super().setUp()
        self.repo = Repo(self)
        self.root = self.repo.root
        self.repo.task("11", plan=section("`x.py` (new)", "`missing.py`"))
        fc.declare(self.root, "11", approved=True)
        self.target = self.repo.p(".aitask-gates", "11", "claims", "declared.json")

    def damage(self, fn):
        rec = read_json(self.target)
        fn(rec)
        with open(self.target, "w") as fh:
            json.dump(rec, fh)
        return read_bytes(self.target)

    CASES = (
        ("resolution_state_mismatch", lambda r: r.update(state="declared", reason=None)),
        ("entry_missing", lambda r: r.update(entries=[])),
        ("entry_not_in_plan", lambda r: r["entries"].append(
            dict(r["entries"][0], path="other.py"))),
        ("entry_new_mismatch", lambda r: r["entries"][0].update(new=False)),
    )

    def test_writers_refuse_what_read_claim_calls_damaged(self):
        good = read_bytes(self.target)
        for problem, fn in self.CASES:
            for verb in ("declare", "approved", "add"):
                with self.subTest(problem=problem, verb=verb):
                    with open(self.target, "wb") as fh:
                        fh.write(good)
                    raw = self.damage(fn)
                    self.assertEqual(fc.read_claim(self.root, "11")["reason"],
                                     "invalid_record:%s" % problem)
                    with self.assertRaises(fc.ClaimStoreUnreadable) as cm:
                        if verb == "add":
                            fc.add(self.root, "11", ["y.py"])
                        else:
                            fc.declare(self.root, "11", approved=(verb == "approved"))
                    self.assertEqual(str(cm.exception), "invalid_record:%s" % problem)
                    self.assertEqual(read_bytes(self.target), raw)

    def test_a_changed_plan_may_be_redeclared(self):
        self.damage(lambda r: r.update(entries=[]))
        self.repo.plan("11", section("`x.py` (new)"))
        self.assertEqual(fc.read_claim(self.root, "11")["state"], "stale")
        rec = fc.declare(self.root, "11")
        self.assertEqual([e["path"] for e in rec["entries"]], ["x.py"])

    def test_clear_recovers(self):
        self.damage(lambda r: r.update(state="declared", reason=None))
        self.assertEqual(fc.clear(self.root, "11"), "removed")
        self.assertEqual(fc.declare(self.root, "11", approved=True)["state"], "partial")


class OversizedSnapshotTests(SeamMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.repo = Repo(self)
        self.root = self.repo.root
        self.repo.task("11", plan=section("`a.py` (new)"))
        self.repo.task("12", plan=section("`a.py` (new)"))
        fc.declare(self.root, "11", approved=True)
        fc.declare(self.root, "12", approved=True)
        for i in range(300):
            self.repo.write("junk/file_%03d.py" % i)
        self.now = 10000.0
        self.refreshes = 0
        for p in (mock.patch.object(fc, "_now", lambda: self.now),
                  mock.patch.object(fc, "_refresh", self.fake_refresh),
                  mock.patch.object(fc, "_SNAPSHOT_MAX_BYTES", 4096)):
            p.start()
            self.addCleanup(p.stop)

    def fake_refresh(self, root, timeout):
        self.refreshes += 1
        return (self.now, fc.scan(root, now=self.now)), None

    def test_oversized_output_is_published_truncated_and_reused(self):
        full = fc.scan(self.root, now=self.now)
        self.assertGreater(len(fc._encode_snapshot(self.now, full)), 4096)
        first = fc.cached_scan(self.root, 10)
        self.now += 1
        second = fc.cached_scan(self.root, 10)
        self.assertEqual(self.refreshes, 1)
        self.assertEqual(first, second)
        self.assertLessEqual(os.path.getsize(self.repo.p(".aitask-gates", ".claims-scan")), 4096)
        # Verdicts and pairs are complete; the omission is explicit.
        self.assertEqual(lines_of(first, "TASK:"), lines_of(full, "TASK:"))
        self.assertEqual(lines_of(first, "PAIR:"), lines_of(full, "PAIR:"))
        self.assertEqual(first[-1], full[-1])
        kept = lines_of(first, "UNCLAIMED:")
        self.assertTrue(set(kept) < set(lines_of(full, "UNCLAIMED:")))
        omitted = len(lines_of(full, "UNCLAIMED:")) - len(kept)
        self.assertIn("UNCLAIMED_UNKNOWN:truncated|%d" % omitted, first)
        self.assertGreater(omitted, 0)

    def test_output_that_fits_is_untouched(self):
        lines = fc.scan(self.root, now=self.now)
        self.assertEqual(fc.fit_snapshot(self.now, lines, max_bytes=10 ** 7), lines)

    def test_verdicts_that_cannot_fit_are_not_published(self):
        lines = fc.scan(self.root, now=self.now)
        self.assertIsNone(fc.fit_snapshot(self.now, lines, max_bytes=20))
        with mock.patch.object(fc, "_SNAPSHOT_MAX_BYTES", 20):
            out = fc.cached_scan(self.root, 10)
        self.assertEqual(out, lines)
        self.assertFalse(os.path.exists(self.repo.p(".aitask-gates", ".claims-scan")))


class SpecialFileRecordTests(SeamMixin, unittest.TestCase):
    """A FIFO or other special file in the store never blocks a read or a write."""

    def setUp(self):
        super().setUp()
        self.repo = Repo(self)
        self.root = self.repo.root
        self.repo.task("11", plan=section("`x.py` (new)"))
        fc.declare(self.root, "11", approved=True)
        self.claims = self.repo.p(".aitask-gates", "11", "claims")

    def bounded(self, fn, limit=3):
        box = {}

        def run():
            try:
                box["v"] = fn()
            except Exception as exc:  # reported to the test thread
                box["e"] = exc
        t = threading.Thread(target=run, daemon=True)
        t.start()
        t.join(limit)
        self.assertFalse(t.is_alive(), "blocked on a special file")
        return box

    def test_control_regular_record_reads_and_writes(self):
        self.assertEqual(self.bounded(lambda: fc.read_claim(self.root, "11"))["v"]["state"],
                         "declared")
        self.assertIn("v", self.bounded(lambda: fc.add(self.root, "11", ["y.py"])))

    def test_fifo_declaration(self):
        os.unlink(os.path.join(self.claims, "declared.json"))
        os.mkfifo(os.path.join(self.claims, "declared.json"))
        claim = self.bounded(lambda: fc.read_claim(self.root, "11"))["v"]
        self.assertEqual((claim["state"], claim["reason"]), ("unreadable", "not_regular_file"))
        for fn in (lambda: fc.add(self.root, "11", ["y.py"]),
                   lambda: fc.declare(self.root, "11")):
            box = self.bounded(fn)
            self.assertIsInstance(box.get("e"), fc.ClaimStoreUnreadable)
        out = io.StringIO()

        def show():
            with mock.patch("sys.stdout", out):
                return fc.main(["--root", self.root, "show", "11"])
        self.assertEqual(self.bounded(show)["v"], 0)
        self.assertIn("CLAIM:11|unreadable|not_regular_file", out.getvalue())
        _, gaps = self.bounded(lambda: fc.claims_for_path(self.root, "x.py"))["v"]
        self.assertEqual([(g["owner"], g["reason"]) for g in gaps], [("11", "not_regular_file")])

    def test_fifo_foreign_record_is_a_gap(self):
        os.mkfifo(os.path.join(self.claims, "foreign.json"))
        records, gaps = self.bounded(lambda: fc.list_records(self.root))["v"]
        self.assertEqual([r["name"] for r in records], ["declared.json"])
        self.assertEqual([(g["name"], g["reason"]) for g in gaps],
                         [("foreign.json", "not_regular_file")])
        box = self.bounded(lambda: fc.update_json(self.root, "11", "foreign.json",
                                                  lambda old: {"checkout": "/r"}))
        self.assertIsInstance(box.get("e"), fc.ClaimStoreUnreadable)


class RecordSizeTests(unittest.TestCase):
    """The writer never stores what the reader would refuse."""

    def setUp(self):
        self.repo = Repo(self)
        self.root = self.repo.root
        self.cap = fc._RECORD_MAX_BYTES

    def value(self, size, char="x"):
        """A record whose serialized form is exactly ``size`` bytes."""
        base = len(fc._dump({"checkout": "/r", "pad": ""}))
        width = len(char.encode("utf-8"))
        n, extra = divmod(size - base, width)
        return {"checkout": "/r", "pad": char * n + "y" * extra}

    def path(self, name):
        return self.repo.p(".aitask-gates", "11", "claims", name)

    def test_exact_boundary_round_trips(self):
        for char in ("x", "\u00e9"):
            with self.subTest(char=char):
                v = self.value(self.cap, char)
                self.assertEqual(len(fc._dump(v)), self.cap)
                fc.update_json(self.root, "11", "big.json", lambda old: v)
                records, gaps = fc.list_records(self.root)
                self.assertEqual(gaps, [])
                self.assertEqual(records[0]["data"], v)
                # Shrinking it later still works.
                fc.update_json(self.root, "11", "big.json", lambda old: {"checkout": "/r"})

    def test_one_byte_over_is_refused_new_and_existing(self):
        for char in ("x", "\u00e9"):
            with self.subTest(char=char):
                over = self.value(self.cap + 1, char)
                self.assertEqual(len(fc._dump(over)), self.cap + 1)
                if os.path.exists(self.path("new.json")):
                    os.unlink(self.path("new.json"))
                with self.assertRaises(fc.ClaimStoreRefused) as cm:
                    fc.update_json(self.root, "11", "new.json", lambda old: over)
                self.assertEqual(str(cm.exception), "too_large")
                self.assertFalse(os.path.exists(self.path("new.json")))
                fc.update_json(self.root, "11", "old.json", lambda old: {"checkout": "/r", "v": 1})
                before = read_bytes(self.path("old.json"))
                with self.assertRaises(fc.ClaimStoreRefused):
                    fc.update_json(self.root, "11", "old.json", lambda old: over)
                self.assertEqual(read_bytes(self.path("old.json")), before)
                fc.update_json(self.root, "11", "old.json", lambda old: dict(old, v=2))


class PlanReadCountTests(SeamMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.repo = Repo(self)
        self.root = self.repo.root
        self.repo.task("11", plan=section("`x.py` (new)"))
        fc.declare(self.root, "11", approved=True)

    def count_plan_opens(self, fn):
        plan = os.path.realpath(self.repo.plan_path("11"))
        real_open = open
        opens = []

        def counting(path, *a, **k):
            if isinstance(path, str) and os.path.realpath(path) == plan:
                opens.append(path)
            return real_open(path, *a, **k)
        with mock.patch.object(fc, "open", counting, create=True):
            fn()
        return len(opens)

    def test_declare_reads_the_plan_once_with_a_declaration_present(self):
        for approved in (False, True):
            with self.subTest(approved=approved):
                self.assertEqual(self.count_plan_opens(
                    lambda: fc.declare(self.root, "11", approved=approved)), 1)

    def test_declare_with_a_buffer_never_opens_the_plan(self):
        data = read_bytes(self.repo.plan_path("11"))
        self.assertEqual(self.count_plan_opens(
            lambda: fc.declare(self.root, "11", plan_bytes=data)), 0)

    def test_validation_still_rereads_a_different_recorded_plan(self):
        other = self.repo.plan("12", section("`x.py` (new)"))
        data = read_bytes(other)
        # Validation of 11's record must read 11's own plan, not trust 12's buffer.
        self.assertEqual(self.count_plan_opens(
            lambda: fc.declare(self.root, "11", plan_bytes=data, plan_path=other)), 1)


class SnapshotSourceTests(SeamMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.repo = Repo(self)
        self.root = self.repo.root
        self.repo.task("11", plan=section("`a.py` (new)"))
        fc.declare(self.root, "11", approved=True)
        self.snap = self.repo.p(".aitask-gates", ".claims-scan")
        self.now = 10000.0
        p = mock.patch.object(fc, "_now", lambda: self.now)
        p.start()
        self.addCleanup(p.stop)
        self.refreshed = []

        def fake_refresh(root, timeout):
            self.refreshed.append(timeout)
            return (self.now, fc.scan(root, now=self.now)), None
        p = mock.patch.object(fc, "_refresh", fake_refresh)
        p.start()
        self.addCleanup(p.stop)

    def elsewhere_clear(self):
        other = tempfile.mkdtemp(prefix="fc_other_")
        self.addCleanup(shutil.rmtree, other, True)
        path = os.path.join(other, "snap")
        with open(path, "w") as fh:
            fh.write("GENERATED:9999.000\nTASK:11|clear|-|declared|alive|-|-\n"
                     "SCAN:ok|9999.000|-\n")
        return path

    def bounded(self, fn, limit=3):
        box = {}
        t = threading.Thread(target=lambda: box.setdefault("v", fn()), daemon=True)
        t.start()
        t.join(limit)
        self.assertFalse(t.is_alive(), "blocked on the snapshot source")
        return box["v"]

    def test_control_a_regular_snapshot_is_used(self):
        fc._publish(self.root, 9999.0, fc.scan(self.root, now=9999.0))
        self.assertIsNotNone(fc.read_snapshot(self.root))
        fc.cached_scan(self.root, 10)
        self.assertEqual(self.refreshed, [])

    def test_symlinked_snapshot_is_refused(self):
        os.symlink(self.elsewhere_clear(), self.snap)
        self.assertIsNone(fc.read_snapshot(self.root))
        fc.cached_scan(self.root, 10)
        self.assertEqual(len(self.refreshed), 1)

    def test_symlinked_store_is_refused(self):
        real = tempfile.mkdtemp(prefix="fc_gates_")
        self.addCleanup(shutil.rmtree, real, True)
        shutil.rmtree(self.repo.p(".aitask-gates"))
        os.symlink(real, self.repo.p(".aitask-gates"))
        shutil.copy(self.elsewhere_clear(), os.path.join(real, ".claims-scan"))
        self.assertIsNone(fc.read_snapshot(self.root))
        out = fc.cached_scan(self.root, 10)
        self.assertTrue(out[-1].startswith("SCAN:expired|-|store_unavailable:"), out[-1])

    def test_fifo_snapshot_never_blocks(self):
        os.mkfifo(self.snap)
        self.assertIsNone(self.bounded(lambda: fc.read_snapshot(self.root)))
        out = self.bounded(lambda: fc.cached_scan(self.root, 10))
        self.assertEqual(out[-1], "SCAN:ok|10000.000|-")
        self.assertEqual(len(self.refreshed), 1)

    def test_generated_must_match_the_scan_line(self):
        lines = fc.scan(self.root, now=1.0)
        with open(self.snap, "w") as fh:
            fh.write("GENERATED:9999.000\n" + "\n".join(lines) + "\n")
        self.assertIsNone(fc.read_snapshot(self.root))
        fc.cached_scan(self.root, 10)
        self.assertEqual(len(self.refreshed), 1)

    def test_expired_or_odd_stamps_are_unusable(self):
        for body in ("GENERATED:9999.000\nSCAN:expired|9999.000|x\n",
                     "GENERATED:nan\nSCAN:ok|nan|-\n",
                     "GENERATED:inf\nSCAN:ok|inf|-\n"):
            with self.subTest(body=body):
                with open(self.snap, "w") as fh:
                    fh.write(body)
                self.assertIsNone(fc.read_snapshot(self.root))


class ScanArgumentTests(unittest.TestCase):
    def test_misuse_exits_2(self):
        root = tempfile.mkdtemp(prefix="fc_args_")
        self.addCleanup(shutil.rmtree, root, True)
        for args in (["--max-age", "nan"], ["--max-age", "inf"], ["--max-age", "0"],
                     ["--max-age", "-1"], ["--max-age", "5", "--wait", "nan"],
                     ["--max-age", "5", "--wait", "-1"], ["--max-age", "5", "--wait", "inf"],
                     ["--max-age", "5", "--refresh-timeout", "-1"],
                     ["--max-age", "5", "--refresh-timeout", "0"],
                     ["--max-age", "5", "--refresh-timeout", "nan"],
                     ["--wait", "nan"], ["--refresh-timeout", "inf"]):
            with self.subTest(args=args):
                err = io.StringIO()
                with mock.patch("sys.stderr", err):
                    self.assertEqual(fc.main(["--root", root, "scan"] + args), 2)
                self.assertIn("CLAIMS_USAGE:bad_", err.getvalue())

    def test_zero_wait_is_allowed(self):
        opts = fc._parse_args(["scan", "--max-age", "5", "--wait", "0"])
        self.assertEqual(opts.wait, 0.0)


class RuntimeProvenanceTests(SeamMixin, unittest.TestCase):
    """A runtime entry survives a discarded draft that listed it."""

    def setUp(self):
        super().setUp()
        self.repo = Repo(self)
        self.root = self.repo.root

    def test_draft_then_revert_keeps_the_runtime_path(self):
        self.repo.task("11", plan=section("none"))
        fc.declare(self.root, "11", approved=True)
        fc.add(self.root, "11", ["X.py"])
        self.repo.plan("11", section("`X.py` (new)"))
        fc.declare(self.root, "11")
        self.repo.plan("11", section("none"))
        fc.declare(self.root, "11")
        self.repo.task("12", plan=section("`X.py` (new)"))
        fc.declare(self.root, "12", approved=True)

        intent = fc.candidate_intent(self.root, self.repo.plan_path("11"), "11")
        self.assertEqual([(e["path"], e["origin"]) for e in intent["entries"]],
                         [("X.py", "runtime")])
        rec = read_json(self.repo.p(".aitask-gates", "11", "claims", "declared.json"))
        self.assertEqual([(e["path"], e["origin"], e["state"]) for e in rec["entries"]],
                         [("X.py", "runtime", "proposed")])
        lines = fc.scan(self.root, now=time.time())
        self.assertIn("PAIR:11|12|proposed|X.py", lines)
        self.assertEqual(task_fields(lines, "11")[1], "unknown")
        self.assertEqual(task_fields(lines, "12")[1], "unknown")

    def test_an_approved_declare_incorporates_it(self):
        self.repo.task("11", plan=section("none"))
        fc.declare(self.root, "11", approved=True)
        fc.add(self.root, "11", ["X.py"])
        self.repo.plan("11", section("`X.py` (new)"))
        fc.declare(self.root, "11", approved=True)
        claim = fc.read_claim(self.root, "11")
        self.assertTrue(claim["approved"])
        self.assertEqual([(e["origin"], e["state"]) for e in claim["entries"]],
                         [("plan", "approved")])

    def test_widening_a_plan_file_to_a_subtree_is_refused(self):
        # A and B approved on `pkg`, C approved on `pkg/x.py`.
        self.repo.task("11", plan=section("`pkg` (new)"))
        self.repo.task("12", plan=section("`pkg` (new)"))
        self.repo.task("13", plan=section("`pkg/x.py` (new)"))
        for tid in ("11", "12", "13"):
            fc.declare(self.root, tid, approved=True)
        target = self.repo.p(".aitask-gates", "11", "claims", "declared.json")
        before = read_bytes(target)
        lines = fc.scan(self.root, now=time.time())
        self.assertEqual(task_fields(lines, "11")[1], "overlap")
        with self.assertRaises(fc.ClaimsUsage) as cm:
            fc.add(self.root, "11", ["pkg/"])
        self.assertEqual(str(cm.exception), "widens_plan_entry:pkg")
        self.assertEqual(read_bytes(target), before)
        lines = fc.scan(self.root, now=time.time())
        self.assertEqual(task_fields(lines, "11")[1], "overlap")
        self.assertEqual(task_fields(lines, "12")[1], "overlap")
        self.assertIn("PAIR:11|12|approved|pkg", lines)
        out, err = io.StringIO(), io.StringIO()
        with mock.patch("sys.stdout", out), mock.patch("sys.stderr", err):
            self.assertEqual(fc.main(["--root", self.root, "add", "11", "pkg/"]), 2)
        self.assertIn("CLAIMS_USAGE:widens_plan_entry:pkg", err.getvalue())
        # A revised, approved plan is the way to the broader scope.
        self.repo.plan("11", section("`pkg/` (new)"))
        fc.declare(self.root, "11", approved=True)
        claim = fc.read_claim(self.root, "11")
        self.assertTrue(claim["approved"])
        self.assertEqual([(e["kind"], e["state"]) for e in claim["entries"]],
                         [("subtree", "approved")])

    def test_widening_a_proposed_plan_file_is_refused_too(self):
        self.repo.task("11", plan=section("`pkg` (new)"))
        fc.declare(self.root, "11")
        with self.assertRaises(fc.ClaimsUsage):
            fc.add(self.root, "11", ["pkg/"])

    def assert_kind_conflict(self, fn, path):
        target = self.repo.p(".aitask-gates", "11", "claims", "declared.json")
        before = read_bytes(target)
        with self.assertRaises(fc.ClaimStoreRefused) as cm:
            fn()
        self.assertEqual(str(cm.exception), "kind_conflict:%s" % path)
        self.assertEqual(read_bytes(target), before)

    def test_runtime_subtree_then_approved_plan_file_is_refused(self):
        # Reverse order of the add-side guard: runtime `pkg/` first, then a plan
        # that lists the file `pkg` is approved.
        self.repo.task("11", plan=section("none"))
        fc.declare(self.root, "11", approved=True)
        fc.add(self.root, "11", ["pkg/"])
        self.repo.plan("11", section("`pkg` (new)"))
        for approved in (True, False):
            with self.subTest(approved=approved):
                self.assert_kind_conflict(
                    lambda: fc.declare(self.root, "11", approved=approved), "pkg")
        self.assertEqual([(e["kind"], e["origin"], e["state"])
                          for e in fc.read_claim(self.root, "11")["entries"]],
                         [("subtree", "runtime", "proposed")])
        out = io.StringIO()
        with mock.patch("sys.stdout", out):
            self.assertEqual(fc.main(["--root", self.root, "declare", "11", "--approved"]), 1)
        self.assertEqual(out.getvalue().strip(), "CLAIMS_ERROR:kind_conflict:pkg")
        # Listing the same scope resolves it: the approval incorporates `pkg/`.
        self.repo.plan("11", section("`pkg/` (new)"))
        fc.declare(self.root, "11", approved=True)
        claim = fc.read_claim(self.root, "11")
        self.assertTrue(claim["approved"])
        self.assertEqual([(e["kind"], e["origin"]) for e in claim["entries"]],
                         [("subtree", "plan")])

    def test_a_discarded_draft_never_widens_runtime_scope(self):
        self.repo.task("11", plan=section("none"))
        fc.declare(self.root, "11", approved=True)
        fc.add(self.root, "11", ["pkg"])
        self.repo.plan("11", section("`pkg/` (new)"))
        self.assert_kind_conflict(lambda: fc.declare(self.root, "11"), "pkg")
        self.repo.plan("11", section("none"))
        fc.declare(self.root, "11")
        self.assertEqual([(e["path"], e["kind"], e["origin"])
                          for e in fc.read_claim(self.root, "11")["entries"]],
                         [("pkg", "file", "runtime")])
        # No spurious descendant intersection with a peer on pkg/x.py.
        self.repo.task("12", plan=section("`pkg/x.py` (new)"))
        fc.declare(self.root, "12", approved=True)
        self.assertEqual(lines_of(fc.scan(self.root, now=time.time()), "PAIR:"), [])

    def test_widening_a_runtime_file_is_allowed(self):
        self.repo.task("11", plan=section("none"))
        fc.declare(self.root, "11", approved=True)
        fc.add(self.root, "11", ["pkg"])
        fc.add(self.root, "11", ["pkg/"])
        self.assertEqual([(e["kind"], e["origin"], e["state"])
                          for e in fc.read_claim(self.root, "11")["entries"]],
                         [("subtree", "runtime", "proposed")])


class InPlaceCallbackTests(unittest.TestCase):
    def setUp(self):
        self.repo = Repo(self)
        self.root = self.repo.root

    def test_a_callback_that_edits_old_in_place_cannot_move_the_key(self):
        fc.update_json(self.root, "11", "foreign.json",
                       lambda old: {"checkout": "/repo/A", "v": 1})
        path = self.repo.p(".aitask-gates", "11", "claims", "foreign.json")
        before = read_bytes(path)

        def fn(old):
            old["checkout"] = "/repo/B"
            return old

        with self.assertRaises(fc.ClaimStoreConflict):
            fc.update_json(self.root, "11", "foreign.json", fn)
        self.assertEqual(read_bytes(path), before)


class StrictStatusScalarTests(SeamMixin, unittest.TestCase):
    """Status values mean what YAML says: quoted and commented forms are
    Implementing; an empty status makes the probe unavailable."""

    def setUp(self):
        super().setUp()
        self.repo = Repo(self)
        self.root = self.repo.root
        self.repo.task("11", plan=section("`x.py` (new)"))
        fc.declare(self.root, "11", approved=True)
        self.lock("11")

    def peer(self, status):
        self.repo.task("12", status=status, plan=section("`x.py` (new)"))
        fc.declare(self.root, "12", approved=True)

    def test_quoted_and_commented_statuses_are_implementing(self):
        for status in ('"Implementing"', "'Implementing'", "Implementing  # picked",
                       "Implementing"):
            with self.subTest(status=status):
                self.peer(status)
                lines = fc.scan(self.root, now=time.time())
                self.assertEqual(lines[-1].split("|")[0], "SCAN:ok")
                self.assertEqual(task_fields(lines, "11")[1], "overlap")
                self.assertEqual(task_fields(lines, "12")[1], "overlap")

    def test_other_statuses_are_not_implementing(self):
        self.peer("Ready  # not yet")
        lines = fc.scan(self.root, now=time.time())
        self.assertEqual(lines[-1].split("|")[0], "SCAN:ok")
        self.assertEqual([l for l in lines if l.startswith("TASK:12|")], [])

    def test_empty_or_non_text_status_is_unavailable(self):
        for status in ("", '""', "[Implementing]", "~"):
            with self.subTest(status=status):
                self.peer(status)
                lines = fc.scan(self.root, now=time.time())
                self.assertTrue(lines[-1].startswith("SCAN:degraded|"), lines[-1])
                self.assertNotIn("clear", [task_fields(lines, "11")[1]])
                ev, _ = pac.probe_status_source(self.root, strict=True)
                self.assertEqual(ev.status, "unavailable")
                ev, _ = pac.probe_status_source(self.root)
                self.assertEqual(ev.status, "ok")


class LineEndingTests(SeamMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.repo = Repo(self)
        self.root = self.repo.root

    def write_plan(self, tid, data):
        path = self.repo.plan_path(tid)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as fh:
            fh.write(data)

    def test_crlf_plan_declares(self):
        self.repo.task("11")
        self.write_plan("11", b"# Plan\r\n\r\n## Files to change\r\n\r\n- `x.py` (new)\r\n"
                              b"\r\n## Steps\r\n\r\n- [ ] do it\r\n")
        rec = fc.declare(self.root, "11", approved=True)
        self.assertEqual(rec["state"], "declared")
        self.assertEqual([e["path"] for e in rec["entries"]], ["x.py"])
        claim = fc.read_claim(self.root, "11")
        self.assertTrue(claim["approved"])
        # The approval digest stays over the plan's own bytes.
        self.assertEqual(rec["approved_plan_digest"],
                         hashlib.sha256(projection.normalize_bookkeeping(
                             read_bytes(self.repo.plan_path("11")))).hexdigest())

    def test_crlf_and_lf_plans_parse_alike(self):
        lf = "## Files to change\n\n- `a b.py`\n- `d/`\n\n## Next\n"
        for variant in (lf.replace("\n", "\r\n"), lf.replace("\n", "\r")):
            self.assertEqual(fc.parse_files_section(variant)["entries"],
                             fc.parse_files_section(lf)["entries"])

    def test_mixed_endings_with_two_sections_are_malformed(self):
        self.repo.task("11")
        self.write_plan("11", b"## Files to change\r\n\r\n- `shared.py` (new)\r\n\r\n"
                              b"## Files to change\n\n- none\n")
        rec = fc.declare(self.root, "11", approved=True)
        self.assertEqual((rec["state"], rec["reason"]), ("malformed", "two_sections"))
        self.repo.task("12", plan=section("`shared.py` (new)"))
        fc.declare(self.root, "12", approved=True)
        lines = fc.scan(self.root, now=time.time())
        self.assertEqual(task_fields(lines, "11")[1], "unknown")
        self.assertEqual(task_fields(lines, "12")[1], "unknown")


@unittest.skipIf(os.geteuid() == 0, "root ignores directory permissions")
class InaccessibleStoreTests(SeamMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.repo = Repo(self)
        self.root = self.repo.root
        for tid in ("11", "12"):
            self.repo.task(tid, plan=section("`%s.py` (new)" % tid))
            fc.declare(self.root, tid, approved=True)
        self.gates = self.repo.p(".aitask-gates")
        os.chmod(self.gates, 0)
        self.addCleanup(os.chmod, self.gates, 0o755)

    def test_readers_report_gaps(self):
        records, gaps = fc.list_records(self.root)
        self.assertEqual(records, [])
        self.assertTrue(gaps and gaps[0]["reason"].startswith(("unreadable_store", "inaccessible")),
                        gaps)
        rows, gaps = fc.claims_for_path(self.root, "11.py")
        self.assertEqual(rows, [])
        self.assertEqual(len(gaps), 1)
        claim = fc.read_claim(self.root, "11")
        self.assertEqual(claim["state"], "unreadable")

    def test_scan_is_conservative(self):
        lines = fc.scan(self.root, now=time.time())
        self.assertEqual({task_fields(lines, t)[1] for t in ("11", "12")}, {"unknown"})

    def test_cli_never_tracebacks(self):
        for argv, rc_want, want in ((["path", "11.py"], 0, "GAP:-|-|"),
                                    (["show", "11"], 0, "CLAIM:11|unreadable|"),
                                    (["scan"], 0, "SCAN:"),
                                    (["scan", "--max-age", "5"], 0, "SCAN:expired|"),
                                    (["declare", "11"], 1, "CLAIMS_ERROR:"),
                                    (["add", "11", "z.py"], 1, "CLAIMS_ERROR:")):
            with self.subTest(argv=argv):
                out = io.StringIO()
                with mock.patch("sys.stdout", out):
                    rc = fc.main(["--root", self.root] + argv)
                self.assertEqual(rc, rc_want, out.getvalue())
                self.assertIn(want, out.getvalue())


class CandidateAgreementTests(SeamMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.repo = Repo(self)
        self.root = self.repo.root
        self.repo.write("tracked.py", commit=True)
        self.repo.write("pkg/m.py", commit=True)

    def test_candidate_resolution_matches_declare(self):
        plan = section("`tracked.py`", "`pkg/`", "`fresh.py` (new)", "`missing.py`")
        self.repo.task("11", plan=plan)
        intent = fc.candidate_intent(self.root, self.repo.plan_path("11"))
        rec = fc.declare(self.root, "11")
        self.assertEqual((intent["state"], intent["reason"]), (rec["state"], rec["reason"]))
        self.assertEqual((rec["state"], rec["reason"]), ("partial", "unresolved:1"))
        self.assertEqual({e["path"]: e["resolved"] for e in intent["entries"]},
                         {e["path"]: e["resolved"] for e in rec["entries"]})
        self.assertEqual({e["path"]: e["resolved"] for e in intent["entries"]},
                         {"tracked.py": True, "pkg": True, "fresh.py": True,
                          "missing.py": False})

    def test_candidate_plan_entries_do_not_depend_on_the_store(self):
        plan = section("`tracked.py`", "`missing.py`")
        self.repo.task("11", plan=plan)
        without = fc.candidate_intent(self.root, self.repo.plan_path("11"))
        fc.declare(self.root, "11", approved=True)
        fc.add(self.root, "11", ["extra.py"])
        again = fc.candidate_intent(self.root, self.repo.plan_path("11"))
        self.assertEqual(without, again)
        merged = fc.candidate_intent(self.root, self.repo.plan_path("11"), "11")
        self.assertEqual([e["path"] for e in merged["entries"]],
                         ["tracked.py", "missing.py", "extra.py"])
        self.assertIsNone(merged["runtime_gap"])

    def collide(self, runtime_path, plan_item):
        self.repo.task("11", plan=section("none"))
        fc.declare(self.root, "11", approved=True)
        fc.add(self.root, "11", [runtime_path])
        self.repo.plan("11", section(plan_item))
        plan = self.repo.plan_path("11")
        return fc.candidate_intent(self.root, plan), fc.candidate_intent(self.root, plan, "11")

    def test_runtime_subtree_never_widens_a_plan_file(self):
        self.repo.write("lib", commit=True)
        alone, merged = self.collide("lib/", "`lib`")
        plan_entry = {"path": "lib", "kind": "file", "state": "proposed", "origin": "plan",
                      "resolved": True, "new": False}
        self.assertEqual(alone["entries"], [plan_entry])
        self.assertEqual(merged["entries"][0], plan_entry)
        self.assertEqual([(e["path"], e["kind"], e["origin"]) for e in merged["entries"][1:]],
                         [("lib", "subtree", "runtime")])
        self.assertEqual(merged["kind_conflicts"],
                         [{"path": "lib", "plan_kind": "file", "runtime_kind": "subtree"}])
        self.assertIsNone(merged["runtime_gap"])
        self.assertEqual(alone["kind_conflicts"], [])
        with self.assertRaises(fc.ClaimStoreRefused):
            fc.declare(self.root, "11")

    def test_runtime_file_never_narrows_a_plan_subtree(self):
        alone, merged = self.collide("pkg", "`pkg/` (new)")
        self.assertEqual([(e["kind"], e["origin"]) for e in alone["entries"]],
                         [("subtree", "plan")])
        self.assertEqual([(e["kind"], e["origin"]) for e in merged["entries"]],
                         [("subtree", "plan"), ("file", "runtime")])
        self.assertEqual(merged["kind_conflicts"],
                         [{"path": "pkg", "plan_kind": "subtree", "runtime_kind": "file"}])

    def test_same_kind_runtime_entry_is_not_a_conflict(self):
        alone, merged = self.collide("pkg/", "`pkg/` (new)")
        self.assertEqual(merged["entries"], alone["entries"])
        self.assertEqual(merged["kind_conflicts"], [])

    def test_an_unreadable_declaration_is_a_runtime_gap(self):
        self.repo.task("11", plan=section("`tracked.py`"))
        fc.declare(self.root, "11")
        with open(self.repo.p(".aitask-gates", "11", "claims", "declared.json"), "w") as fh:
            fh.write("{")
        merged = fc.candidate_intent(self.root, self.repo.plan_path("11"), "11")
        self.assertIsNotNone(merged["runtime_gap"])
        self.assertEqual([e["path"] for e in merged["entries"]], ["tracked.py"])


class SpeedTests(SeamMixin, unittest.TestCase):
    def test_fifteen_tasks_and_many_untracked(self):
        repo = Repo(self)
        for i in range(15):
            tid = str(20 + i)
            repo.task(tid, plan=section("`f%s.py` (new)" % tid))
            fc.declare(repo.root, tid, approved=True)
        for i in range(2000):
            repo.write("new/d%d/e%d/f%d.py" % (i % 20, i % 7, i))
        start = time.monotonic()
        lines = fc.scan(repo.root, now=time.time())
        self.assertLess(time.monotonic() - start, 1.0)
        self.assertEqual(len(lines_of(lines, "TASK:")), 15)
        self.assertEqual(len(lines_of(lines, "UNCLAIMED:")), 2000)


if __name__ == "__main__":
    unittest.main()
