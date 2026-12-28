"""Observed edits: naming, records, destinations, capture and lookup text.

In-process against scratch repositories. The lock history is built from commits
with chosen dates, so no case sleeps. The agent is a copy of bash named
`claude`, because an agent is recognized by its executable only.
tests/test_who_edits.sh covers the same feature through the real commands.
"""

import contextlib
import functools
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(TESTS_DIR)
SCRIPTS = os.path.join(REPO_ROOT, ".aitask-scripts")
for _p in (os.path.join(SCRIPTS, "lib"), SCRIPTS, os.path.join(TESTS_DIR, "lib")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import codex_edit_hook                               # noqa: E402
import edit_observations as eo                       # noqa: E402
import file_claims as fc                             # noqa: E402

T0 = 1_900_000_000
HOST = "box"
LIVE = {"host": HOST, "pid": 77, "start": "555", "start_kind": "proc"}
ENV = {"GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1",
       "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
       "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}


def lock(task, host=HOST, pid=77, start="555", kind="proc"):
    return ("task_id: %s\nlocked_by: t@example.invalid\nlocked_at: x\nhostname: %s\n"
            "pid: %s\npid_starttime: %s\npid_starttime_kind: %s\n"
            % (task, host, pid, start, kind))


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        patch = mock.patch.dict(os.environ, {
            **ENV, "AITASKS_AGENT_SESSIONS_FILE": str(self.tmp / "sessions.json")})
        patch.start()
        self.addCleanup(patch.stop)
        os.environ.pop("AIT_INTEGRATION_PREVIEW", None)
        for target, value in ((eo, {"this_host": lambda: HOST, "_CALLER_ENV": dict(os.environ)}),
                              (fc, {"_now": lambda: T0 + 600})):
            for name, new in value.items():
                p = mock.patch.object(target, name, new)
                p.start()
                self.addCleanup(p.stop)
        self.repo = self.tmp / "proj"
        self.repo.mkdir()
        self.git("init", "-q", "-b", "main")
        (self.repo / ".aitask-scripts").symlink_to(SCRIPTS)
        (self.repo / ".gitignore").write_text(
            ".aitask-gates/\naitasks/\naiplans/\naiwork/\n.claude/\n.aitask-scripts\n")
        self.write("src/a.py", "a\n")
        self.commit()
        self.main = str(self.repo)

    def git(self, *args, cwd=None, stdin=None, env=None):
        return subprocess.run(["git", *args], cwd=cwd or self.repo, check=True, text=True,
                              input=stdin, capture_output=True,
                              env={**os.environ, **(env or {})}).stdout.strip()

    def write(self, rel, text, root=None):
        path = Path(root or self.repo, rel)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return str(path)

    def commit(self, cwd=None):
        self.git("add", "-A", cwd=cwd)
        self.git("commit", "-qm", "x", cwd=cwd)

    def history(self, *steps, ref=eo.LOCK_REF):
        """steps: (second, [lock bodies]); returns the newest commit."""
        parent = None
        for when, bodies in steps:
            rows = "".join("100644 blob %s\tt%d_lock.yaml\n" % (
                self.git("hash-object", "-w", "--stdin", stdin=b), i)
                for i, b in enumerate(bodies))
            tree = self.git("mktree", stdin=rows)
            stamp = "@%d +0000" % (T0 + when)
            parent = self.git("commit-tree", tree, *(["-p", parent] if parent else []),
                              stdin="x", env={"GIT_COMMITTER_DATE": stamp,
                                              "GIT_AUTHOR_DATE": stamp})
        if ref:
            self.git("update-ref", ref, parent)
        return parent

    def obs(self, at=50, **over):
        return {"at": fc.now_ts(T0 + at), "tool": "Edit", **LIVE, "session_task": "42",
                "lock_task": "42", "lock_state": "read", **over}

    def put(self, path="src/a.py", at=50, session="sess-1", checkout=None, **over):
        entry = self.obs(at, **over)
        checkout = checkout or self.main
        owner = entry["lock_task"] or "_untasked"
        name = eo.record_name(eo.AGENT, session, checkout)
        return fc.update_json(self.main, owner, name, functools.partial(
            lambda old: eo.merge(old, session, checkout, [path], entry, name)))

    def ask(self, path="src/a.py", cwd=None):
        with mock.patch.object(eo, "liveness", lambda o: "ended"):
            return "\n".join(eo.lookup(self.main, str(cwd or self.repo), path))


class Naming(Case):
    def name(self, obs, *steps, fetched=False, problem=None):
        commit = self.history(*steps, ref=None)
        hist = eo.LockHistory(self.main, commit)
        return eo.name_task(obs, None if fetched else hist, hist if fetched else None, problem)

    def test_confirmed_needs_every_source(self):
        held = (0, [lock("42")])
        self.assertEqual(self.name(self.obs(), held, fetched=True), ("confirmed", "42", ""))
        self.assertEqual(self.name(self.obs(), held)[:2], ("probably", "42"))
        for over in ({"session_task": ""}, {"session_task": "7"}, {"lock_task": ""},
                     {"lock_task": "7"}):
            self.assertEqual(self.name(self.obs(**over), held, fetched=True)[:2],
                             ("probably", "42"), over)

    def test_task_switch_is_judged_at_the_edit_time(self):
        steps = (0, [lock("42")]), (100, []), (101, [lock("43")])
        self.assertEqual(self.name(self.obs(50), *steps, fetched=True)[1], "42")
        late = self.obs(150, session_task="43", lock_task="43")
        self.assertEqual(self.name(late, *steps, fetched=True), ("confirmed", "43", ""))

    def test_only_the_exact_process_matches(self):
        for body in (lock("42", host="other"), lock("42", pid=78), lock("42", start="556"),
                     lock("42", kind="ps")):
            self.assertEqual(self.name(self.obs(), (0, [body]), fetched=True)[:2], ("", ""))

    def test_no_lock_or_several_locks_name_nobody(self):
        self.assertEqual(self.name(self.obs(), (0, []), fetched=True)[:2], ("", ""))
        both = (0, [lock("42"), lock("43")])
        self.assertEqual(self.name(self.obs(), both, fetched=True)[:2], ("", ""))

    def test_unclear_history_falls_back_to_the_stored_lock(self):
        cases = {"same second": ((0, [lock("42")]), (50, [])),
                 "in time order": ((90, [lock("7")]), (0, [lock("42")]), (100, [])),
                 "go back": ((80, [lock("7")]),)}
        for text, steps in cases.items():
            level, task, why = self.name(self.obs(), *steps, fetched=True)
            self.assertEqual((level, task), ("probably", "42"), text)
            self.assertIn(text, why)
            got = self.name(self.obs(lock_task="", session_task="42"), *steps, fetched=True)
            self.assertEqual(got[:2], ("", ""))

    def test_fetched_history_decides_over_the_local_one(self):
        old = eo.LockHistory(self.main, self.history((0, [lock("42")]), ref=None))
        gone = eo.LockHistory(self.main, self.history((0, [lock("42")]), (10, []), ref=None))
        taken = eo.LockHistory(self.main, self.history(
            (0, [lock("42")]), (10, [lock("42", host="other")]), ref=None))
        for fresh in (gone, taken):
            self.assertEqual(eo.name_task(self.obs(), old, fresh)[:2], ("", ""))

    def test_an_unreadable_remote_commit_is_at_most_probable(self):
        old = eo.LockHistory(self.main, self.history((0, [lock("42")]), ref=None))
        for bad in (eo.LockHistory(self.main, "0" * 40), None):
            level, task, why = eo.name_task(self.obs(), old, bad, "the remote could not be read")
            self.assertEqual((level, task), ("probably", "42"))
            self.assertIn("remote", why)

    def test_a_missing_lock_object_is_not_an_empty_lock_list(self):
        commit = self.history((0, [lock("42")]), ref=None)
        blob = self.git("rev-parse", commit + ":t0_lock.yaml")
        os.unlink(self.repo / ".git/objects" / blob[:2] / blob[2:])
        self.assertIsNone(eo.locks_at(self.main, commit))
        hist = eo.LockHistory(self.main, commit)
        self.assertEqual(hist.tasks(LIVE, T0 + 50), ("unreadable", []))

    def test_unverified_delivery_is_never_named_from_history(self):
        for state in ("delivery_unverified", "no_agent", "host_unknown"):
            got = self.name(self.obs(lock_state=state, lock_task=""), (0, [lock("42")]),
                            fetched=True)
            self.assertEqual(got[:2], ("", ""), state)

    def test_the_probe_ownership_cases(self):
        """Every case of the feasibility study, answered by the shipped reader."""
        import edit_hook_live as live
        import edit_hook_probe as probe

        def shipped(root, ref, agent, when):
            commit = subprocess.run(["git", "-C", str(root), "rev-parse", ref], check=True,
                                    capture_output=True, text=True).stdout.strip()
            state, tasks = eo.LockHistory(str(root), commit).tasks(
                {"host": probe.this_host(), "pid": agent["pid"], "start": agent["start"]}, when)
            return {"state": state, "tasks": tasks}

        out = self.tmp / "out"
        out.mkdir()
        lab = live.Lab(self.tmp / "ledger", out, tmux=False)
        try:
            with mock.patch.object(probe, "read_lock_history", shipped), \
                    contextlib.redirect_stdout(io.StringIO()):
                cases = live.ownership(lab)
        finally:
            lab.close()
        want = json.loads(Path(TESTS_DIR, "data/edit_hooks/ownership.json").read_text())
        self.assertEqual({c["case"]: c["named"]["lock_history"] for c in cases},
                         {c["case"]: c["named"]["lock_history"] for c in want["ownership"]})
        self.assertGreater(len(cases), 8)


class Records(Case):
    def test_the_latest_edit_keeps_its_own_evidence(self):
        self.put(at=50)
        self.put(at=60, pid=78)
        for at in (60, 40):  # a replay with the same time, and an older event
            self.put(at=at, pid=99)
        rows, gaps = eo.observations_for_path(self.main, self.main, "src/a.py")
        self.assertEqual([(r["pid"], r["at"]) for r in rows], [(78, fc.now_ts(T0 + 60))])
        self.assertEqual(gaps, [])

    def test_a_redelivery_with_a_new_time_is_not_recognized(self):
        """Documents the limit: only the time tells two events apart."""
        self.put(at=50)
        self.put(at=70)
        rows, _ = eo.observations_for_path(self.main, self.main, "src/a.py")
        self.assertEqual(rows[0]["at"], fc.now_ts(T0 + 70))

    def test_tasks_sessions_and_paths_stay_apart(self):
        self.put(at=50)
        self.put(at=60, lock_task="43", session_task="43")
        self.put(at=55, session="sess-2", lock_task="")
        self.put("src/b.py", at=90)
        rows, _ = eo.observations_for_path(self.main, self.main, "src/a.py")
        self.assertEqual([(r["session"], r["lock_task"]) for r in rows],
                         [("sess-1", "43"), ("sess-2", ""), ("sess-1", "42")])
        self.assertEqual(eo.observations_for_path(self.main, "/elsewhere", "src/a.py")[0], [])

    def test_parallel_writers_lose_nothing(self):
        jobs = [threading.Thread(target=self.put, args=("src/%d.py" % i,),
                                 kwargs={"session": "s%d" % (i % 2)}) for i in range(16)]
        for j in jobs:
            j.start()
        for j in jobs:
            j.join()
        records, _ = fc.list_records(self.main, prefix="observed-")
        self.assertEqual(sorted(len(r["data"]["paths"]) for r in records), [8, 8])

    def test_a_damaged_record_is_a_gap_and_is_not_overwritten(self):
        self.put()
        (path,) = (self.repo / ".aitask-gates/42/claims").glob("observed-*.json")
        good = json.loads(path.read_text())
        entry = good["paths"]["src/a.py"]
        damaged = [{**good, "schema": 2}, {**good, "session": "x"}, {**good, "paths": {}},
                   {**good, "paths": {"src/a.py": {**entry, "at": "now"}}},
                   {**good, "paths": {"src/a.py": {**entry, "at": "2026-02-30T12:13:00.000000Z"}}},
                   {**good, "paths": {"src/a.py": {**entry, "at": "2026-01-01T25:00:00.000000Z"}}},
                   {**good, "paths": {"src/a.py": {**entry, "lock_task": "43"}}},
                   {**good, "paths": {"src/a.py": {**entry, "extra": 1}}}]
        for data in damaged:
            path.write_text(json.dumps(data))
            rows, gaps = eo.observations_for_path(self.main, self.main, "src/a.py")
            self.assertEqual((rows, len(gaps)), ([], 1), data)
            with self.assertRaises(fc.ClaimStoreUnreadable):
                self.put(at=99)
            self.assertEqual(json.loads(path.read_text()), data)
            self.assertIn("Could not be read", self.ask())


class Destinations(Case):
    def role(self, path):
        d = eo.resolve_destination(self.main, str(path))
        return d["role"], d["path"]

    def test_main_checkout(self):
        (self.repo / "link").symlink_to("src")
        for path, rel in (("src/a.py", "src/a.py"), ("link/a.py", "src/a.py"),
                          ("new dir/deep/x y.py", "new dir/deep/x y.py")):
            self.assertEqual(self.role(self.repo / path), ("main", rel))

    def test_not_recorded(self):
        other = self.tmp / "other"
        other.mkdir()
        self.git("init", "-q", cwd=other)
        (self.repo / "out").symlink_to(other)
        for path, role in ((other / "x", "outside"), (self.repo / "out/x", "outside"),
                           (self.tmp / "loose.txt", "outside"),
                           (self.repo / ".git/config", "internal"),
                           (self.repo / ".aitask-gates/42/x", "internal"),
                           (self.repo / "aitasks/t1_x.md", "internal")):
            self.assertEqual(self.role(path)[0], role, path)

    def test_worktrees(self):
        self.git("worktree", "add", "-q", "-b", "aitask/t60_x", "aiwork/t60_x")
        self.git("worktree", "add", "-q", "-b", "loose", str(self.tmp / "loose"))
        self.assertEqual(self.role(self.repo / "aiwork/t60_x/src/a.py"),
                         ("dedicated", "src/a.py"))
        self.assertEqual(self.role(self.tmp / "loose/src/a.py"), ("unknown", "src/a.py"))
        # The reverse: a link in the task's worktree that leads to the shared file.
        (self.repo / "aiwork/t60_x/shared.py").symlink_to(self.repo / "src/a.py")
        self.assertEqual(self.role(self.repo / "aiwork/t60_x/shared.py"), ("main", "src/a.py"))


class Capture(Case):
    def setUp(self):
        super().setUp()
        (self.repo / ".claude").mkdir()
        self.settings = self.repo / ".claude/settings.json"
        event, group = eo.claude_edit_hook.fragment()
        self.settings.write_text(json.dumps({"hooks": {event: [group]}}))
        self.history((0, [lock("42")]))
        self.agent = mock.patch.object(eo, "acting_agent",
                                       lambda *_: {"pid": 77, "start": "555"})
        self.agent.start()
        self.addCleanup(self.agent.stop)

    def run_capture(self, path="src/a.py", at=50, **over):
        payload = {"hook_event_name": "PostToolUse", "tool_name": "Edit",
                   "session_id": "sess-1",
                   "tool_input": {"file_path": str(self.repo / path), "new_string": "SECRET"},
                   "tool_response": {"originalFile": "SECRET"},
                   "transcript_path": "/x/SECRET.jsonl", **over}
        return eo.capture(json.dumps(payload).encode(), self.main, T0 + at)

    def entry(self, owner, path="src/a.py"):
        (rec,) = fc.list_records(self.main, owner=owner, prefix="observed-")[0]
        return rec["data"]["paths"][path]

    def test_records_the_edit_and_no_content(self):
        before = self.git("status", "--porcelain")
        self.assertEqual(self.run_capture(), "42")
        self.assertEqual(self.entry("42"), self.obs(session_task=""))
        text = "".join(p.read_text() for p in (self.repo / ".aitask-gates").rglob("*.json"))
        self.assertNotIn("SECRET", text)
        self.assertEqual(self.git("status", "--porcelain"), before)

    def test_ignored_events(self):
        for over in ({"tool_name": "Bash"}, {"hook_event_name": "PreToolUse"},
                     {"session_id": ""}, {"tool_input": {"file_path": "src/a.py"}},
                     {"tool_input": None}, {"path": "aitasks/t1_x.md"}):
            self.assertEqual(self.run_capture(**over), "", over)
        self.assertFalse((self.repo / ".aitask-gates").exists())

    def test_session_record(self):
        def store(*rows):
            Path(os.environ["AITASKS_AGENT_SESSIONS_FILE"]).write_text(json.dumps(
                {"version": 1, "sessions": [{
                    "id": "%08x" % i, "root": root, "window": "w%d" % i, "task_id": task,
                    "codeagent_session_id": sid} for i, (sid, root, task) in enumerate(rows)]}))
        store(("sess-1", self.main, "42"), ("other", self.main, "9"))
        self.assertEqual(eo.session_task(self.main, "sess-1"), "42")
        store(("sess-1", self.main, "42"), ("sess-1", self.main, "42"))
        self.assertEqual(eo.session_task(self.main, "sess-1"), "")
        store(("sess-1", str(self.tmp), "42"))
        self.assertEqual(eo.session_task(self.main, "sess-1"), "")
        Path(os.environ["AITASKS_AGENT_SESSIONS_FILE"]).write_text("{")
        self.assertEqual(eo.session_task(self.main, "sess-1"), "")

    def test_a_changed_entry_withholds_the_task(self):
        event, group = eo.claude_edit_hook.fragment()
        for change in ({"async": True}, {"timeout": 60}):
            changed = {**group, "hooks": [{**group["hooks"][0], **change}]}
            self.settings.write_text(json.dumps({"hooks": {event: [changed]}}))
            self.assertEqual(self.run_capture(at=60 + len(str(change))), "_untasked")
            self.assertEqual(self.entry("_untasked")["lock_state"], "delivery_unverified")

    def test_no_agent_several_locks_and_no_ref(self):
        with mock.patch.object(eo, "acting_agent", lambda *_: None):
            self.assertEqual(self.run_capture(at=51), "_untasked")
            self.assertEqual(self.entry("_untasked")["lock_state"], "no_agent")
        self.history((0, [lock("42"), lock("43")]))
        self.assertEqual(self.run_capture(at=52), "_untasked")
        self.assertEqual(self.entry("_untasked")["lock_state"], "several")
        self.git("update-ref", "-d", eo.LOCK_REF)
        self.run_capture(at=53)
        self.assertEqual(self.entry("_untasked")["lock_state"], "no_ref")

    def test_integration_checkout_follows_the_rollout_setting(self):
        (self.repo / "aitasks").mkdir()
        task = self.repo / "aitasks/t70_big.md"
        task.write_text("---\nstatus: Ready\nintegration_branch: aitask/t70_big\n"
                        "integration_base: main\nintegration_target: main\n---\n\nx\n")
        self.git("worktree", "add", "-q", "-b", "aitask/t70_big", "aiwork/t70_big")
        with mock.patch.object(eo, "_helper", wraps=eo._helper) as asked:
            self.assertEqual(self.run_capture("aiwork/t70_big/src/a.py"), "")
            self.assertIn("aitask_integration.sh", [c.args[1] for c in asked.call_args_list])
        real = eo._helper
        line = ("INTEGRATION:aitask/t70_big|main|main|parent=70|worktree=aiwork/t70_big|"
                "cut=yes|wt=USABLE|landing=none|found=")
        with mock.patch.object(eo, "_helper", lambda main, *a: line if a[0] ==
                               "aitask_integration.sh" else real(main, *a)):
            self.assertEqual(self.run_capture("aiwork/t70_big/src/a.py"), "42")
            (rec,) = fc.list_records(self.main, owner="42", prefix="observed-")[0]
            self.assertEqual(rec["checkout"], str(self.repo / "aiwork/t70_big"))


SID = "019a0000-0000-7000-8000-00005e551001"
DONE = "Exit code: 0\nWall time: 0 seconds\nOutput:\nSuccess. Updated the following files:\nM x\n"


#: The two events of one live Codex 0.179.0 session: (command, response). The
#: other fields are in recorded_event(). Ids and the folder are replaced.
RECORDED = (
    ("*** Begin Patch\n*** Update File: $ROOT/src/one.txt\n@@\n-alpha one\n+alpha two\n"
     "*** End Patch",
     "Exit code: 0\nWall time: 0 seconds\nOutput:\nSuccess. Updated the following files:\n"
     "M $ROOT/src/one.txt\n"),
    ("*** Begin Patch\n*** Update File: $ROOT/src/old name.txt\n"
     "*** Move to: $ROOT/src/new name.txt\n@@\n-bravo one\n+bravo two\n"
     "*** Add File: $ROOT/src/made.txt\n+made\n*** Delete File: $ROOT/src/gone.txt\n"
     "*** End Patch",
     "Exit code: 0\nWall time: 0.1 seconds\nOutput:\nSuccess. Updated the following files:\n"
     "A $ROOT/src/made.txt\nM $ROOT/src/new name.txt\nD $ROOT/src/gone.txt\n"))


def recorded_event(n, root):
    command, response = (t.replace("$ROOT", root) for t in RECORDED[n])
    return {"session_id": SID, "turn_id": "turn-1", "transcript_path": "/x/rollout.jsonl",
            "cwd": root, "hook_event_name": "PostToolUse", "model": "gpt-6-luna",
            "permission_mode": "bypassPermissions", "tool_name": "apply_patch",
            "tool_input": {"command": command}, "tool_response": response,
            "tool_target_is_remote": False, "tool_use_id": "call-%d" % n}


def patch(*body):
    return "\n".join(("*** Begin Patch",) + body + ("*** End Patch",))


def update(path, *more):
    return ("*** Update File: %s" % path,) + more + ("@@", "-a", "+b")


class CodexCapture(Case):
    def setUp(self):
        super().setUp()
        (self.repo / ".codex").mkdir()
        with open(self.repo / ".gitignore", "a") as fh:
            fh.write(".codex/\n")
        self.commit()
        self.config = self.repo / ".codex/config.toml"
        self.config.write_text(codex_edit_hook.BLOCK)
        self.history((0, [lock("42")]))
        self.asked = []
        agent = mock.patch.object(eo, "acting_agent", lambda kind: self.asked.append(kind)
                                  or {"pid": 77, "start": "555"})
        agent.start()
        self.addCleanup(agent.stop)

    def codex(self, *body, at=50, cwd=None, text=None, **over):
        payload = {"hook_event_name": "PostToolUse", "tool_name": "apply_patch",
                   "session_id": SID, "cwd": str(cwd or self.repo),
                   "tool_input": {"command": patch(*body) if text is None else text},
                   "tool_response": DONE, "tool_target_is_remote": False, **over}
        return eo.capture(json.dumps(payload).encode(), self.main, T0 + at, eo.CODEX)

    def stored(self):
        """{checkout relative to the repository: {path: lock_task}}"""
        found = {}
        for rec in fc.list_records(self.main, prefix="observed-")[0]:
            self.assertEqual(rec["data"]["agent"], "codex")
            self.assertIsNone(eo.record_problem(rec["owner"], rec["name"], rec["data"]))
            found[os.path.relpath(rec["checkout"], self.main)] = {
                p: e["lock_task"] for p, e in rec["data"]["paths"].items()}
        return found

    def test_the_recorded_events(self):
        for i in range(len(RECORDED)):
            raw = json.dumps(recorded_event(i, self.main)).encode()
            self.assertEqual(eo.capture(raw, self.main, T0 + 50 + i, eo.CODEX), "42")
        self.assertEqual(self.stored(), {".": dict.fromkeys(
            ("src/one.txt", "src/old name.txt", "src/new name.txt", "src/made.txt",
             "src/gone.txt"), "42")})
        self.assertEqual(self.asked, ["codex"] * 2)  # one identity for each event
        text = "".join(p.read_text() for p in (self.repo / ".aitask-gates").rglob("*.json"))
        for secret in ("alpha", "bravo", "rollout", "call-1", "turn-1"):
            self.assertNotIn(secret, text)

    def test_relative_paths_start_at_the_events_directory(self):
        self.codex(*update("a.py"), cwd=self.repo / "src")
        self.assertEqual(self.stored(), {".": {"src/a.py": "42"}})

    def test_content_that_looks_like_a_marker(self):
        self.codex(*update("src/a.py"), "+*** Add File: evil.py", " *** Delete File: no.py",
                   "-*** End Patch", "", "*** End of File")
        self.assertEqual(self.stored(), {".": {"src/a.py": "42"}})

    def test_events_that_are_not_a_finished_local_patch(self):
        for over in ({"tool_name": "Bash"}, {"tool_name": "Edit"}, {"session_id": ""},
                     {"hook_event_name": "PreToolUse"}, {"tool_target_is_remote": True},
                     {"tool_input": "x"}, {"tool_response": None},
                     {"tool_response": "Exit code: 1\nOutput:\napply_patch verification failed"},
                     {"tool_response": "not a Success. Updated the following files:"}):
            self.assertEqual(self.codex(*update("src/a.py"), **over), "", over)
        self.assertFalse((self.repo / ".aitask-gates").exists())

    def test_damaged_patches(self):
        whole = patch(*update("src/a.py"))
        for text in ("", whole[:-4], whole[4:], patch(), patch("@@", "+x"),
                     patch(*update("src/a.py"), "*** Rename File: b"),
                     patch(*update("src/a.py"), "***Add File: b")):
            with self.assertRaises(ValueError, msg=text):
                self.codex(text=text)
        self.assertFalse((self.repo / ".aitask-gates").exists())

    def test_one_bad_path_does_not_cost_the_others(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.codex(*update("src/a.py"), "*** Delete File: nul\0byte",
                       "*** Delete File: half\udc80pair", "*** Delete File: src/b.py",
                       "*** Add File: /etc/elsewhere", "+x", "*** Add File: aitasks/t1_x.md", "+x")
        self.assertEqual(self.stored(), {".": {"src/a.py": "42", "src/b.py": "42"}})
        self.assertEqual(err.getvalue().count("this edit was not recorded"), 2)

    def test_the_destination_decides_not_the_directory(self):
        tree = self.repo / "aiwork/t60_x"
        self.git("worktree", "add", "-q", "-b", "aitask/t60_x", str(tree))
        # From the task's worktree: its own file is skipped, the shared one is not.
        self.assertEqual(self.codex(*update("src/a.py"), cwd=tree), "")
        self.assertEqual(self.stored(), {})
        self.codex(*update("src/a.py"), *update(self.repo / "src/a.py"), cwd=tree, at=51)
        self.assertEqual(self.stored(), {".": {"src/a.py": "42"}})
        # From the shared root into the worktree, and a move out of it.
        self.assertEqual(self.codex(*update("aiwork/t60_x/src/a.py"), at=52), "")
        self.codex(*update("aiwork/t60_x/src/a.py", "*** Move to: src/moved.py"), at=53)
        self.assertEqual(self.stored(), {".": {"src/a.py": "42", "src/moved.py": "42"}})

    @contextlib.contextmanager
    def integration(self):
        """A confirmed integration checkout at aiwork/t70_big."""
        (self.repo / "aitasks").mkdir()
        (self.repo / "aitasks/t70_big.md").write_text(
            "---\nstatus: Ready\nintegration_branch: aitask/t70_big\n"
            "integration_base: main\nintegration_target: main\n---\n\nx\n")
        self.git("worktree", "add", "-q", "-b", "aitask/t70_big", "aiwork/t70_big")
        real = eo._helper
        line = ("INTEGRATION:aitask/t70_big|main|main|parent=70|worktree=aiwork/t70_big|"
                "cut=yes|wt=USABLE|landing=none|found=")
        with mock.patch.object(eo, "_helper", lambda main, *a: line if a[0] ==
                               "aitask_integration.sh" else real(main, *a)):
            yield

    def test_main_and_integration_checkout_in_one_patch(self):
        with self.integration():
            self.codex(*update("src/a.py"), *update("aiwork/t70_big/src/a.py"))
        self.assertEqual(self.stored(), {".": {"src/a.py": "42"},
                                         "aiwork/t70_big": {"src/a.py": "42"}})

    def test_one_unavailable_record_does_not_cost_the_other_checkout(self):
        places = {".": "src/a.py", "aiwork/t70_big": "aiwork/t70_big/src/a.py"}
        real = fc.update_json
        with self.integration():
            for order in (list(places), list(places)[::-1]):
                for lost in places:
                    for how in ("busy", "damaged", "unwritable"):
                        with self.subTest(order=order, lost=lost, how=how):
                            shutil.rmtree(self.repo / ".aitask-gates", ignore_errors=True)
                            name = eo.record_name("codex", SID, os.path.realpath(self.repo / lost))
                            damaged = self.repo / ".aitask-gates/42/claims" / name
                            if how == "damaged":
                                damaged.parent.mkdir(parents=True)
                                damaged.write_text("null")

                            def update_json(root, owner, record, *a, **kw):
                                if record == name and how == "busy":
                                    raise fc.ClaimStoreBusy("busy")
                                if record == name and how == "unwritable":
                                    raise PermissionError("no")
                                return real(root, owner, record, *a, **kw)
                            err = io.StringIO()
                            with mock.patch.object(fc, "update_json", update_json), \
                                    contextlib.redirect_stderr(err):
                                owner = self.codex(*(x for p in order for x in update(places[p])))
                            if how == "damaged":
                                self.assertEqual(damaged.read_text(), "null")
                                damaged.unlink()
                            kept = next(p for p in places if p != lost)
                            self.assertEqual((owner, self.stored()),
                                             ("42", {kept: {"src/a.py": "42"}}))
                            self.assertEqual(err.getvalue().count("was not recorded for "), 1)
                            self.assertIn(os.path.realpath(self.repo / lost) + " (", err.getvalue())

    def test_a_large_patch_does_not_check_the_record_once_per_file(self):
        """Each check reads the whole record, so it must not depend on the patch."""
        self.codex(*(x for n in range(300) for x in update("src/old%d" % n)))
        for files in (1, 60):
            with mock.patch.object(eo, "record_problem", wraps=eo.record_problem) as check:
                self.codex(*(x for n in range(files) for x in update("src/new%d" % n)), at=60)
            self.assertLessEqual(check.call_count, 2, files)
        self.assertEqual(len(self.stored()["."]), 360)

    def test_each_file_of_a_patch_keeps_its_latest_edit(self):
        self.codex(*update("src/a.py"), at=60)
        self.codex(*update("src/a.py"), *update("src/b.py"), at=50)  # arrives late
        self.codex(*update("src/b.py"), *update("src/c.py"), at=70)
        [rec] = fc.list_records(self.main, prefix="observed-")[0]
        self.assertEqual({p: e["at"] for p, e in rec["data"]["paths"].items()},
                         {"src/a.py": fc.now_ts(T0 + 60), "src/b.py": fc.now_ts(T0 + 70),
                          "src/c.py": fc.now_ts(T0 + 70)})

    def test_no_owner_is_reported_when_nothing_was_stored(self):
        with mock.patch.object(fc, "update_json", side_effect=fc.ClaimStoreBusy("busy")), \
                contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(self.codex(*update("src/a.py")), "")
        self.assertIn("ClaimStoreBusy", err.getvalue())

    def test_each_directory_is_asked_about_once(self):
        with mock.patch.object(eo, "_place", wraps=eo._place) as place, \
                mock.patch.object(eo, "checkout_role", wraps=eo.checkout_role) as role:
            self.codex(*(line for n in range(20) for line in update("src/f%d" % n)))
        self.assertEqual((place.call_count, role.call_count), (1, 1))
        self.assertEqual(len(self.stored()["."]), 20)

    def test_a_shared_service_names_nobody(self):
        with mock.patch.object(eo, "acting_agent",
                               lambda *_: {"pid": 77, "start": "555", "shared": True}):
            self.assertEqual(self.codex(*update("src/a.py")), "_untasked")
        text = self.ask()
        self.assertRegex(text, r"no task +Codex, session …5e551001, 9 min ago")
        self.assertIn("reason: the session runs in a shared Codex service", text)

    def test_both_agents_on_one_file(self):
        self.put()  # Claude Code
        self.codex(*update("src/a.py"), at=60)
        text = self.ask()
        self.assertRegex(text, r"(?s)t42 +probably +Codex, session …5e551001.*"
                               r"t42 +probably +Claude Code, session sess-1,")
        self.assertEqual(text.count(", session "), 2)

    def test_sessions_started_together_have_different_labels(self):
        a, b = SID, SID[:-8] + "00000002"
        self.assertEqual(a[:8], b[:8])
        self.assertNotEqual(eo.session_label("codex", a), eo.session_label("codex", b))

    def late(self, text):
        """t42 is held at the edit, t43 when its callback finally arrives. What the
        two lookups say."""
        self.config.write_text(text)
        origin = self.tmp / "origin.git"
        self.git("init", "-q", "--bare", str(origin))
        self.git("remote", "add", "origin", str(origin))
        newest = self.history((0, [lock("42")]), (55, [lock("43")]))  # edited at 50
        self.git("push", "-q", "origin", newest + ":" + eo.LOCK_BRANCH)
        owner = self.codex(*update("src/a.py"), at=60)
        with mock.patch.object(eo, "liveness", lambda o: "ended"):
            return owner, ["\n".join(eo.lookup(self.main, self.main, "src/a.py", fetch=f))
                           for f in (False, True)]

    def test_a_late_callback_through_a_changed_entry_names_nobody(self):
        for n, change in enumerate(("async = true\ntimeout = 5", "timeout = 60")):
            with self.subTest(change):
                if n:
                    shutil.rmtree(self.repo / ".aitask-gates")
                    shutil.rmtree(self.tmp / "origin.git")
                    self.git("remote", "remove", "origin")
                owner, answers = self.late(
                    codex_edit_hook.BLOCK.replace("timeout = 5", change))
                self.assertEqual(owner, "_untasked")
                for text in answers:
                    self.assertRegex(text, r"no task +Codex, session …5e551001")
                    self.assertIn("not installed exactly as shipped", text)
                    self.assertNotIn("t43", text)
                    self.assertNotIn("t42", text)

    def test_the_exact_entry_would_name_the_later_task(self):
        """Control: why the exact entry is trusted only while Codex waits for it."""
        owner, answers = self.late(codex_edit_hook.BLOCK)
        self.assertEqual(owner, "43")
        for text in answers:
            self.assertRegex(text, r"t43 +probably +Codex")


class Ancestry(Case):
    def test_the_nearest_agent_answers(self):
        code = ("import sys; sys.path.insert(0, %r); import edit_observations as e; "
                "a = e.acting_agent(); print(a['pid'] if a else '-')"
                % os.path.join(SCRIPTS, "lib"))
        for name in ("claude", "codex", "other"):
            shutil.copy(shutil.which("bash"), self.tmp / name)
        ver = self.tmp / "claude/versions"  # the native installer's layout
        os.rename(self.tmp / "claude", self.tmp / "c")
        ver.mkdir(parents=True)
        shutil.copy(self.tmp / "c", ver / "2.1.354")
        os.makedirs(self.tmp / "bin")
        os.rename(self.tmp / "c", self.tmp / "bin/claude")
        hook = '"%s" -c "$CODE"; :' % sys.executable

        def ask(*shells):
            script = "echo $$; " + hook
            for sh in reversed(shells[1:]):
                script = "%s -c '%s'; :" % (sh, script)
            out = subprocess.run([str(shells[0]), "-c", script], text=True, check=True,
                                 capture_output=True, env={**os.environ, "CODE": code}).stdout
            return out.split()

        inner, got = ask(self.tmp / "bin/claude")
        self.assertEqual(inner, got)
        inner, got = ask(ver / "2.1.354")
        self.assertEqual(inner, got)
        inner, got = ask(self.tmp / "bin/claude", ver / "2.1.354")
        self.assertEqual(inner, got)
        self.assertEqual(ask(self.tmp / "bin/claude", self.tmp / "codex")[1], "-")

    def fake(self, name, folder="fake"):
        path = self.tmp / folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(shutil.which("bash"), path)
        return path

    def test_codex_and_its_shared_service(self):
        code = ("import sys; sys.path.insert(0, %r); import edit_observations as e; "
                "print(e.acting_agent(), e.acting_agent('codex'))"
                % os.path.join(SCRIPTS, "lib"))
        (self.tmp / "app-server").write_text('"%s" -c "$CODE"; :' % sys.executable)

        def ask(*argv):
            return subprocess.run([str(a) for a in argv], cwd=self.tmp, text=True, check=True,
                                  capture_output=True, env={**os.environ, "CODE": code}).stdout
        hook = (self.tmp / "app-server").read_text()
        own = ask(self.fake("codex"), "-c", hook)
        self.assertRegex(own, r"^None \{'pid': \d+, 'start': '\d+'\}$")
        for shared in ((self.fake("codex"), "app-server"),
                       (self.fake("codex", "packages/app-server-daemon/1"), "-c", hook)):
            self.assertRegex(ask(*shared), r"^None .*'shared': True\}$")

    def test_an_opencode_service_below_a_pane_that_holds_a_lock(self):
        """Every OpenCode session shares one service. It may have been started from
        a pane that holds a lock, so nobody above the plugin made the edit."""
        event, group = eo.claude_edit_hook.fragment()
        self.write(".claude/settings.json", json.dumps({"hooks": {event: [group]}}))
        host = subprocess.run(["hostname"], text=True, capture_output=True).stdout.strip()
        code = ("import json, sys; sys.path.insert(0, %r); import edit_observations as e; "
                "print(e.capture(json.dumps({'hook_event_name': 'PostToolUse', "
                "'tool_name': 'Edit', 'session_id': 'other', 'tool_input': "
                "{'file_path': %r}}).encode(), %r))"
                % (os.path.join(SCRIPTS, "lib"), self.main + "/src/a.py", self.main))
        hook = '"%s" -c "$CODE"; :' % sys.executable
        service = "%s -c '%s'; :" % (self.fake("opencode"), hook)
        for script, owner in ((hook, "42"), (service, "_untasked")):
            pane = subprocess.Popen(
                [str(self.fake("claude")), "-c", "read -r go; " + script], text=True,
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, env={**os.environ, "CODE": code})
            self.history((0, [lock("42", host=host, pid=pane.pid,
                                   start=eo._proc_stat(pane.pid)[1])]))
            self.assertEqual(pane.communicate("\n")[0].strip(), owner)


class Lookup(Case):
    def plan(self, tid, body, approved=False):
        (self.repo / "aitasks").mkdir(exist_ok=True)
        (self.repo / "aitasks/t{}_x.md".format(tid)).write_text(
            "---\nstatus: Implementing\n---\n\nx\n")
        path = Path(self.write("aiplans/p%s_x.md" % tid,
                               "---\nTask: t%s_x.md\n---\n\n# P\n\n%s\n" % (tid, body)))
        fc.declare(self.main, tid, approved=approved)
        return path

    def test_shared_acceptance_example(self):
        self.plan("51", "See `docs/context.md`.\n\n## Files to change\n\n"
                        "- `docs/user guide.md` (new)\n", approved=True)
        self.git("worktree", "add", "-q", "-b", "aitask/t60_parser", "aiwork/t60_parser")
        self.write("src/extra.py", "x\n", self.repo / "aiwork/t60_parser")
        self.commit(cwd=self.repo / "aiwork/t60_parser")
        self.write("src/extra.py", "y\n")
        self.history((0, [lock("42")]))
        self.put("src/extra.py")
        guide, context = self.ask("docs/user guide.md"), self.ask("docs/context.md")
        self.assertIn("t51    approved target", guide)
        self.assertIn("none recorded", guide)
        for text in (context, self.ask("guide.md")):
            self.assertIn("Declared in plans\n  none found", text)
        extra = self.ask("src/extra.py")
        self.assertRegex(extra, r"t42 +probably +Claude Code, session sess-1, 9 min ago, ended")
        self.assertIn("Declared in plans\n  none found", extra)
        self.assertIn("t60    changed in aiwork/t60_parser (from Git", extra)
        self.assertIn("Git now:  new, not tracked", extra)

    def test_declarations_keep_their_strength_beside_an_edit(self):
        body = "## Files to change\n\n- `src/a.py`\n"
        self.plan("51", body, approved=True)
        self.plan("52", body, approved=True).write_text(
            "---\nTask: t52_x.md\n---\n\n# Another title\n\n%s\n" % body)
        self.plan("53", "## Files to change\n\n- `src/other.py` (new)\n")
        fc.add(self.main, "53", ["src/a.py"])
        self.plan("54", body, approved=True).unlink()
        self.plan("55", "## Files to change\n\n- `src/`\n")
        self.plan("56", body, approved=True).write_text(
            "---\nTask: t56_x.md\n---\n\n# P\n\n%s- `src/z.py` (new)\n" % body)
        self.put()
        text = self.ask()
        for want in ("t51    approved target, declared",
                     "t52    proposed: was approved, but the plan has changed since,",
                     "t53    proposed: added while working, not in the plan,",
                     "t54    proposed: its plan file is gone,",
                     "t55    proposed: never approved (covers src/),",
                     "t56    proposed: the plan's file list has changed since,",
                     "(declarations do not record which checkout they mean)"):
            self.assertIn(want, text)
        self.assertEqual(text.count("approved target"), 1)
        self.assertEqual(text.count("Claude Code, session"), 1)

    def test_git_state_and_evidence_change_independently(self):
        self.put()
        for step, want in ((lambda: None, "no uncommitted change"),
                           (lambda: self.write("src/a.py", "b\n"), "modified, not staged"),
                           (lambda: self.git("add", "src/a.py"), "modified, staged"),
                           (lambda: self.write("src/a.py", "c\n"),
                            "modified and staged, then modified again"),
                           (lambda: self.git("commit", "-qm", "partly"), "modified, not staged"),
                           (self.commit, "no uncommitted change"),
                           (lambda: os.unlink(self.repo / "src/a.py"), "deleted, not staged")):
            step()
            text = self.ask()
            self.assertIn("Git now:  " + want + "\n", text)
            self.assertEqual(text.count("session sess-1"), 1)

    def test_names_are_literal(self):
        self.git("worktree", "add", "-q", "-b", "aitask/t60_x", "aiwork/t60_x")
        other = self.repo / "aiwork/t60_x"
        for asked, decoy in (("ai[t].py", "ait.py"), ("a*.py", "abc.py"), (":(top)x", "x")):
            for root in (self.repo, other):
                self.write(decoy, "1\n", root)
            text = self.ask(asked)
            self.assertIn("Git now:  does not exist", text)
            self.assertIn("Possible merge overlap\n  none found", text)
            self.write(asked, "1\n", other)
            self.commit(cwd=other)
            self.assertIn("t60    changed in", self.ask(asked))
            self.write(asked, "2\n")
            self.assertIn("Git now:  new, not tracked", self.ask(asked))

    def test_an_unreadable_worktree_is_unknown(self):
        self.git("worktree", "add", "-q", "-b", "aitask/t60_x", "aiwork/t60_x")
        shutil.rmtree(self.repo / "aiwork/t60_x")
        self.assertIn("?      unknown: aiwork/t60_x could not be fully read; its task could "
                      "not be confirmed", self.ask())

    def test_a_folder_name_does_not_name_a_task(self):
        self.git("worktree", "add", "-q", "-b", "misc", "aiwork/t987_decoy")
        self.git("worktree", "add", "-q", "-b", "aitask/t60_x", "aiwork/t60_x")
        for where in ("t987_decoy", "t60_x"):
            self.write("src/a.py", "other\n", self.repo / "aiwork" / where)
        text = self.ask()
        self.assertNotIn("t987 ", text)
        self.assertIn("?      uncommitted change in aiwork/t987_decoy (from Git, not an observed "
                      "edit; its task could not be confirmed)", text)
        self.assertIn("t60    uncommitted change in aiwork/t60_x (from Git, not an observed edit)",
                      text)

    def test_removed_from_the_index_but_still_there(self):
        self.git("rm", "-q", "--cached", "src/a.py")
        want = "deletion staged, but the file is still there, not tracked"
        self.assertIn("Git now:  %s\n" % want, self.ask())
        os.unlink(self.repo / "src/a.py")
        self.assertIn("Git now:  deleted, staged\n", self.ask())

    def test_unsafe_values_are_gaps_and_the_others_still_show(self):
        """With the real liveness probe: it passes these values to a process."""
        self.history((0, [lock("42")]))
        self.put()
        folder = self.repo / ".aitask-gates/42/claims"
        (good,) = folder.glob("observed-*.json")
        text = good.read_text()
        top = {"surrogate": {"session": "\ud800"}, "NUL": {"session": "a\0b"},
               "escape": {"session": "\x1b[31m"}, "agent": {"agent": "codex"},
               "checkout": {"checkout": "/x\ud800"}}
        entry = {"NUL start": {"start": "5\0"}, "word start": {"start": "x"},
                 "empty start": {"start": ""}, "surrogate start": {"start": "\ud800"},
                 "NUL host": {"host": "h\0"}, "surrogate host": {"host": "\ud800"},
                 "kind": {"start_kind": "other"}, "no kind": {"start_kind": ""},
                 "pid 0": {"pid": 0}, "negative pid": {"pid": -1}, "huge pid": {"pid": 10 ** 30},
                 "tool": {"tool": "Bash"}, "surrogate tool": {"tool": "\ud800"}}
        for label, change in {**top, **entry}.items():
            data = json.loads(text)
            data["session"] = "sess-2"
            (data if label in top else data["paths"]["src/a.py"]).update(change)
            try:
                name = eo.record_name(data["agent"], data["session"], data["checkout"])
            except UnicodeEncodeError:
                name = "observed-%s-%s.json" % ("a" * 12, "b" * 12)
            bad = folder / name
            bad.write_text(json.dumps(data))
            stored = bad.read_bytes()
            with self.subTest(label):
                out = "\n".join(eo.lookup(self.main, self.main, "src/a.py"))
                self.assertEqual(out.count("Claude Code, session"), 1)
                self.assertRegex(out, r"t42 +probably +Claude Code, session sess-1")
                self.assertRegex(out, r"Could not be read\n  42/\S+: invalid_record:")
                self.assertEqual(bad.read_bytes(), stored)
            bad.unlink()

    def test_an_edit_that_readers_would_refuse_is_not_stored(self):
        for over in ({"tool": "Bash"}, {"start": "5\0"}, {"session": "a\0b"}):
            with self.assertRaises(ValueError, msg=over):
                self.put(**over)
        self.assertEqual(eo.observations_for_path(self.main, self.main, "src/a.py"), ([], []))

    def test_a_damaged_peer_does_not_hide_the_others(self):
        self.history((0, [lock("42"), lock("43", pid=78)]))
        self.put()
        (path,) = (self.repo / ".aitask-gates/42/claims").glob("observed-*.json")
        data = json.loads(path.read_text())
        data["session"] = "sess-2"
        data["paths"]["src/a.py"]["at"] = "2026-02-30T12:13:00.000000Z"
        path.with_name(eo.record_name(data["agent"], "sess-2", data["checkout"])).write_text(
            json.dumps(data))
        text = self.ask()
        self.assertEqual(text.count("Claude Code, session"), 1)
        self.assertRegex(text, r"t42 +probably +Claude Code, session sess-1")
        self.assertRegex(text, r"Could not be read\n  42/observed-\S+: invalid_record:entry")

    def test_from_a_task_worktree(self):
        self.git("worktree", "add", "-q", "-b", "aitask/t60_x", "aiwork/t60_x")
        text = self.ask(cwd=self.repo / "aiwork/t60_x")
        self.assertIn("(checkout %s/aiwork/t60_x)" % self.main, text)
        self.assertIn("edits in a task's own worktree are not recorded", text)
        self.assertIn("(checkout %s)" % self.main,
                      self.ask("../../src/a.py", cwd=self.repo / "aiwork/t60_x"))

    def test_refused_questions(self):
        for path in ("src", "src/", "missing/", "../x", ".git/config", "aitasks/t1_x.md", ""):
            with self.assertRaises(eo.Usage, msg=path):
                self.ask(path)

    def test_odd_names(self):
        text = self.ask("bad\x1b[31mname")
        self.assertNotIn("\x1b", text)
        self.assertIn("cannot be checked", text)

    def test_liveness_is_asked_on_this_host_only(self):
        self.assertEqual(eo.liveness(self.obs(host="elsewhere")), "not known if still running")
        with mock.patch("parallel_admission_collect.lock_holder_liveness",
                        lambda *a: "dead"):
            self.assertEqual(eo.liveness(self.obs()), "ended")


if __name__ == "__main__":
    unittest.main()
