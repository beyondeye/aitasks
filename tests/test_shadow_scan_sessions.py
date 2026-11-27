#!/usr/bin/env python3
"""Offline tests for aidocs/benchmarks/shadow_q/scan_sessions.py (t2368).

Synthetic Codex rollouts and Claude transcripts in a temp dir. No real session
is read and no CLI is launched.
"""
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "aidocs" / "benchmarks" / "shadow_q"))

import scan_sessions as S  # noqa: E402

SKILL = ".agents/skills/aitask-shadow-fast-codex-/SKILL.md"
PD = ".agents/skills/aitask-shadow-fast-codex-/plan-decisions.md"
OLD_SKILL = "  3. " + S.MARKERS["skill"]["old"] + "\n"
NEW_SKILL = "  3. " + S.MARKERS["skill"]["new"] + " A question on screen\n"
OLD_PD = "   - **The decisions**, most consequential first. " + S.MARKERS["pd"]["old"] + "\n"
NEW_PD = "   - **The decisions**, most consequential first. " + S.MARKERS["pd"]["new"] + "\n"

OLD_FORM = "The task.\n\n1. Decision one, in a paragraph.\n   Pros: fast\n   Cons: brittle\n"
NEW_FORM = ("The situation.\n\nOption A does this.\n\n**Pros**\n\n- quick\n- small\n\n**Cons**\n\n- brittle\n\n"
            "Option B does that.\n\nPros\n- sturdy\n\nCons:\n- slow\n\nI recommend A.\n")
MIXED = "Choose **1**.\n\n- Option 1 is quick but brittle.\n- Option 2 is sturdy but slow.\n"


class Rollout:
    """Builds one Codex rollout as JSONL records."""

    def __init__(self, base_len=100):
        self.recs = [{"type": "session_meta", "payload": {"base_instructions": {"text": "b" * base_len}}}]
        self.n = 0
        self.user("$aitask-shadow %1 60_2")

    def _item(self, payload):
        self.recs.append({"type": "response_item", "payload": payload})
        return self

    def model(self, name):
        self.recs.append({"type": "turn_context", "payload": {"model": name, "effort": "high"}})
        return self

    def user(self, text):
        return self._item({"type": "message", "role": "user", "content": [{"type": "input_text", "text": text}]})

    def say(self, text):
        return self._item({"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": text}]})

    def read(self, path, output, cmd="cat"):
        self.n += 1
        cid = f"call_{self.n}"
        self._item({"type": "custom_tool_call", "name": "exec", "call_id": cid,
                    "input": f'text(await tools.exec_command({{cmd:"{cmd} {path}"}}))'})
        return self._item({"type": "custom_tool_call_output", "call_id": cid,
                           "output": [{"type": "input_text", "text": json.dumps({"output": output})}]})

    def batch(self, commands: list[str], output: str):
        """One tool call that runs several commands and returns one combined output."""
        self.n += 1
        cid = f"call_{self.n}"
        body = ", ".join(f'tools.exec_command({{cmd:{json.dumps(c)}}})' for c in commands)
        self._item({"type": "custom_tool_call", "name": "exec", "call_id": cid,
                    "input": f"const r = await Promise.allSettled([{body}]); text(JSON.stringify(r));"})
        return self._item({"type": "custom_tool_call_output", "call_id": cid,
                           "output": [{"type": "input_text", "text": json.dumps({"output": output})}]})

    def write(self, root: Path, name: str, month="11"):
        d = root / "2026" / month / "05"
        d.mkdir(parents=True, exist_ok=True)
        (d / f"rollout-{name}.jsonl").write_text("\n".join(json.dumps(r) for r in self.recs) + "\n")


def rows_by(table, **want):
    return [r for r in table if all(r[k] == v for k, v in want.items())]


class ShapeTests(unittest.TestCase):
    def test_old_and_new_forms(self):
        self.assertTrue(S.old_label_answer(OLD_FORM))
        self.assertFalse(S.has_blocks(OLD_FORM))
        self.assertTrue(S.has_blocks(NEW_FORM))
        self.assertEqual(S.block_counts(NEW_FORM), (2, 2))
        self.assertEqual(S.block_pairs(NEW_FORM), 2)

    def test_mixed_sentence_is_neither(self):
        self.assertFalse(S.old_label_answer(MIXED))
        self.assertFalse(S.has_blocks(MIXED))

    def test_heading_without_a_list_is_not_a_block(self):
        self.assertEqual(S.block_counts("**Pros**\n\nIt is quick.\n\n**Cons**\n\nIt is brittle.\n"), (0, 0))
        self.assertEqual(S.block_counts("**Pros**\n\n**Cons**\n\n- one\n"), (0, 1))

    def test_one_sided_answer_has_no_blocks(self):
        self.assertFalse(S.has_blocks("**Pros**\n\n- quick\n"))

    def test_qd_is_never_counted_as_q(self):
        self.assertEqual(S.CODE_RE.search(">qd").group(1), "qd")
        self.assertEqual(S.CODE_RE.search("please >q now").group(1), "q")
        self.assertIsNone(S.CODE_RE.search("a>q"))
        self.assertIsNone(S.CODE_RE.search(">>q"))


class ScanTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def table(self, exclude=(), months=()):
        rows, stats = S.scan("codex", self.root, list(months), list(exclude))
        return S.summarize(rows), stats

    def test_old_and_new_samples_are_split_by_skill_text(self):
        (Rollout().model("m1").read(SKILL, "x\n" + OLD_SKILL).read(PD, OLD_PD)
         .user(">pd").say("working").say(OLD_FORM).write(self.root, "old"))
        (Rollout().model("m1").read(SKILL, "x\n" + NEW_SKILL).read(PD, NEW_PD)
         .user(">pd").say(NEW_FORM).user(">qd").say(NEW_FORM).user(">q").say(MIXED).write(self.root, "new"))
        table, stats = self.table()
        self.assertEqual(stats["shadow_sessions"], 2)
        old = rows_by(table, code="pd", skill="old")
        new = rows_by(table, code="pd", skill="new")
        self.assertEqual([(r["n"], r["labels"], r["blocks"]) for r in old], [(1, 1, 0)])
        self.assertEqual([(r["n"], r["labels"], r["blocks"], r["pairs"]) for r in new], [(1, 0, 1, 2)])
        self.assertEqual([(r["n"], r["blocks"]) for r in rows_by(table, code="qd", skill="new")], [(1, 1)])
        self.assertEqual([(r["n"], r["blocks"]) for r in rows_by(table, code="q", skill="new")], [(1, 0)])

    def test_answer_is_the_last_assistant_message_of_the_turn(self):
        Rollout().model("m1").read(PD, OLD_PD).user(">pd").say(NEW_FORM).say(OLD_FORM).write(self.root, "a")
        table, _ = self.table()
        self.assertEqual([(r["labels"], r["blocks"]) for r in rows_by(table, code="pd")], [(1, 0)])

    def test_partial_read_without_the_section_is_unknown(self):
        (Rollout().model("m1").read(SKILL, "# Shadow\nStep 0 only\n", cmd="sed -n '1,40p'")
         .user(">q").say(MIXED).write(self.root, "partial"))
        table, _ = self.table()
        self.assertEqual([r["skill"] for r in rows_by(table, code="q")], ["unknown"])

    def test_no_read_at_all_is_unknown(self):
        Rollout().model("m1").user(">q").say(MIXED).write(self.root, "noread")
        table, _ = self.table()
        self.assertEqual([r["skill"] for r in rows_by(table, code="q")], ["unknown"])

    def test_marker_from_another_file_does_not_count(self):
        (Rollout().model("m1").read("tests/golden/skills/aitask-shadow/SKILL-fast-claude.md", NEW_SKILL)
         .read("aiplans/p2368_x.md", NEW_PD).user(">q").say(MIXED).user(">pd").say(NEW_FORM)
         .write(self.root, "other"))
        table, _ = self.table()
        self.assertEqual({r["skill"] for r in table}, {"unknown"})

    def test_backup_file_is_not_the_skill_file(self):
        (Rollout().model("m1").read(SKILL + ".bak", NEW_SKILL).read(PD + ".bak", NEW_PD)
         .read(SKILL.replace("SKILL.md", "SKILL.md.j2"), NEW_SKILL)
         .user(">q").say(MIXED).user(">pd").say(NEW_FORM).write(self.root, "bak"))
        rows, _ = S.scan("codex", self.root, [], [])
        self.assertEqual([r["skill"] for r in rows], ["unknown", "unknown"])

    def test_combined_command_with_another_file_is_ambiguous(self):
        # The marker comes from the other file of the same call: it must not class the answer.
        (Rollout().model("m1").batch([f"sed -n '1,40p' {SKILL}", "cat tests/golden/skills/aitask-shadow/SKILL-fast-claude.md"],
                                     "head of the skill\n" + NEW_SKILL)
         .user(">q").say(MIXED)
         .batch([f"cat {PD}", "cat aiplans/p2368_x.md"], NEW_PD).user(">pd").say(NEW_FORM)
         .write(self.root, "combined"))
        rows, _ = S.scan("codex", self.root, [], [])
        self.assertEqual([r["skill"] for r in rows], ["unknown", "unknown"])

    def test_read_batched_with_a_screen_capture_is_ambiguous(self):
        (Rollout().model("m1").batch([f"cat {PD}", "./.aitask-scripts/aitask_shadow_capture.sh --deep"], NEW_PD)
         .user(">pd").say(NEW_FORM).write(self.root, "capture"))
        rows, _ = S.scan("codex", self.root, [], [])
        self.assertEqual([r["skill"] for r in rows], ["unknown"])

    def test_read_batched_with_helpers_that_carry_no_skill_text_is_clean(self):
        (Rollout().model("m1").batch([f"cat {PD}", "./.aitask-scripts/aitask_shadow_context.sh 60_2",
                                      "./.aitask-scripts/aitask_shadow_capture.sh --phase 60_2"], NEW_PD)
         .user(">pd").say(NEW_FORM).write(self.root, "helpers"))
        rows, _ = S.scan("codex", self.root, [], [])
        self.assertEqual([r["skill"] for r in rows], ["new"])

    def test_piped_or_chained_read_is_ambiguous(self):
        for i, cmd in enumerate([f"cat {SKILL} | tail -50", f"cat {SKILL}; cat notes.md", f"grep -n Work {SKILL}",
                                 f"cat {SKILL} {PD}"]):
            Rollout().model("m1").read("", NEW_SKILL, cmd=cmd).user(">q").say(MIXED).write(self.root, f"p{i}")
        rows, _ = S.scan("codex", self.root, [], [])
        self.assertEqual([r["skill"] for r in rows], ["unknown"] * 4)

    def test_operators_without_spaces_are_ambiguous(self):
        # The marker comes from notes.md; the skill file itself holds neither sentence.
        cmds = [f"cat notes.md;cat<{SKILL}", f"cat<{SKILL}", f"cat {SKILL}&&cat notes.md", f"cat {SKILL}>/dev/null",
                f"cat $(echo {SKILL})", f"cat {SKILL}\ncat notes.md", f"cat '{SKILL}'", f"cat {SKILL}*"]
        for i, cmd in enumerate(cmds):
            Rollout().model("m1").read("", NEW_SKILL, cmd=cmd).user(">q").say(MIXED).write(self.root, f"o{i}")
            call = 'text(await tools.exec_command({cmd:%s}))' % json.dumps(cmd)
            self.assertEqual(S.classify_call("skill", call), "ambiguous", cmd)
        rows, _ = S.scan("codex", self.root, [], [])
        self.assertEqual([r["skill"] for r in rows], ["unknown"] * len(cmds))

    def test_ambiguous_read_after_a_clean_one_is_unknown(self):
        (Rollout().model("m1").read(SKILL, NEW_SKILL).user(">q").say(MIXED)
         .batch([f"cat {SKILL}", "cat other.md"], NEW_SKILL).user(">q").say(MIXED).write(self.root, "after"))
        rows, _ = S.scan("codex", self.root, [], [])
        self.assertEqual([r["skill"] for r in rows], ["new", "unknown"])

    def test_call_classification(self):
        call = lambda cmd: 'text(await tools.exec_command({cmd:%s}))' % json.dumps(cmd)  # noqa: E731
        self.assertEqual(S.classify_call("skill", call(f"cat {SKILL}")), "clean")
        self.assertEqual(S.classify_call("skill", call(f"sed -n '1,240p' {SKILL}")), "clean")
        self.assertEqual(S.classify_call("skill", call(f"nl -ba /r/{SKILL}")), "clean")
        self.assertEqual(S.classify_call("skill", call(f"cat {SKILL}.bak")), "none")
        self.assertEqual(S.classify_call("skill", call("cat .agents/skills/aitask-shadow/SKILL.md")), "none")
        self.assertEqual(S.classify_call("pd", call(f"cat {SKILL}")), "none")
        self.assertEqual(S.classify_call("skill", call(f"sha256sum {SKILL}")), "ambiguous")
        self.assertEqual(S.classify_call("skill", f"something unparseable about {SKILL}"), "ambiguous")
        self.assertEqual(S.classify_call("skill", json.dumps({"file_path": f"/r/{SKILL}"})), "clean")

    def test_read_holding_both_texts_is_unknown(self):
        Rollout().model("m1").read(SKILL, OLD_SKILL + NEW_SKILL).user(">q").say(MIXED).write(self.root, "both")
        table, _ = self.table()
        self.assertEqual([r["skill"] for r in rows_by(table, code="q")], ["unknown"])

    def test_last_qualifying_read_before_the_answer_decides(self):
        (Rollout().model("m1").read(SKILL, OLD_SKILL).user(">q").say(MIXED)
         .read(SKILL, NEW_SKILL).user(">q").say(MIXED).read(SKILL, "nothing relevant").user(">q").say(MIXED)
         .write(self.root, "seq"))
        rows, _ = S.scan("codex", self.root, [], [])
        self.assertEqual([r["skill"] for r in rows], ["old", "new", "unknown"])

    def test_evidence_read_after_the_answer_does_not_reach_back(self):
        Rollout().model("m1").user(">q").say(MIXED).read(SKILL, NEW_SKILL).write(self.root, "late")
        rows, _ = S.scan("codex", self.root, [], [])
        self.assertEqual([r["skill"] for r in rows], ["unknown"])

    def test_model_switch_mid_session_and_base_length(self):
        (Rollout(base_len=321).model("m1").read(SKILL, OLD_SKILL).user(">q").say(MIXED)
         .model("m2").user(">q").say(MIXED).write(self.root, "switch"))
        rows, _ = S.scan("codex", self.root, [], [])
        self.assertEqual([(r["model"], r["base"]) for r in rows], [("m1", 321), ("m2", 321)])

    def test_mentioned_code_in_a_long_message_is_not_counted(self):
        (Rollout().model("m1").user("x" * 400 + " what does >q do?").say("words")
         .user("see SKILL for >q").say("words").write(self.root, "mention"))
        rows, _ = S.scan("codex", self.root, [], [])
        self.assertEqual(rows, [])

    def test_exclude_task_and_non_shadow_sessions(self):
        Rollout().model("m1").user(">q").say(MIXED).write(self.root, "keep")
        r = Rollout().model("m1")
        r.recs[1]["payload"]["content"][0]["text"] = "$aitask-shadow %242 2368"
        r.user(">q").say(MIXED).write(self.root, "launched")
        Rollout().model("m1").read("aitasks/t2368_x.md", "task").user(">q").say(MIXED).write(self.root, "read")
        Rollout().model("m1").read("aitasks/t23680_x.md", "task").user(">q").say(MIXED).write(self.root, "near")
        d = self.root / "2026" / "11" / "05"
        (d / "rollout-plain.jsonl").write_text(json.dumps({"type": "session_meta", "payload": {}}) + "\n")
        table, stats = self.table(exclude=["2368"])
        self.assertEqual((stats["files"], stats["shadow_sessions"], stats["excluded_sessions"]), (5, 4, 2))
        self.assertEqual(sum(r["n"] for r in table), 2)

    def test_replay_harness_sessions_are_not_real_use(self):
        Rollout().model("m1").read(SKILL, NEW_SKILL).user(">q").say(MIXED).write(self.root, "real")
        r = Rollout().model("m1")
        r.recs[0]["payload"]["cwd"] = "/tmp/aitasks_shadow_q/t2368/fresh-codex-x/sandbox"
        r.read(SKILL, NEW_SKILL).user(">qd").say(NEW_FORM).write(self.root, "sandbox")
        r = Rollout().model("m1")
        r.recs[1]["payload"]["content"][0]["text"] = "$aitask-shadow %9999 60_2"
        r.read(SKILL, NEW_SKILL).user(">qd").say(NEW_FORM).write(self.root, "fakepane")
        rows, stats = S.scan("codex", self.root, [], [])
        self.assertEqual([r["code"] for r in rows], ["q"])
        self.assertEqual((stats["shadow_sessions"], stats["harness_sessions"]), (1, 2))

    def test_quoting_the_harness_launch_does_not_exclude_a_real_session(self):
        # A real pane, a real project directory; the fake launch and a sandbox path only appear as text.
        r = Rollout().model("m1")
        r.recs[0]["payload"]["cwd"] = "/home/u/proj"
        (r.read(SKILL, OLD_SKILL)
         .read("aidocs/benchmarks/shadow_q/harness.py",
               'prompt = "$aitask-shadow %9999 60_2"\n{"cwd": "/tmp/aitasks_shadow_q/pilot/x/sandbox"}')
         .user("why does the harness send `$aitask-shadow %9999 60_2`? >q").say(MIXED)
         .say("It launches `$aitask-shadow %9999 60_2` in /tmp/aitasks_shadow_q/.")
         .user(">pd").say(OLD_FORM).write(self.root, "quoting"))
        rows, stats = S.scan("codex", self.root, [], [])
        self.assertEqual([r["code"] for r in rows], ["q", "pd"])
        self.assertEqual((stats["shadow_sessions"], stats["harness_sessions"]), (1, 0))

    def test_claude_replay_is_recognised_from_the_record_cwd(self):
        proj = self.root / "-tmp-x"
        proj.mkdir()
        mk = lambda cwd: [  # noqa: E731
            {"type": "user", "cwd": cwd, "message": {"role": "user", "content": "/aitask-shadow %12 60_2"}},
            {"type": "user", "cwd": cwd, "message": {"role": "user", "content": ">q"}},
            {"type": "assistant", "cwd": cwd, "message": {"role": "assistant", "model": "c", "content": [
                {"type": "text", "text": MIXED}]}}]
        (proj / "a.jsonl").write_text("\n".join(json.dumps(r) for r in mk("/tmp/aitasks_shadow_q/b/r/sandbox")) + "\n")
        (proj / "b.jsonl").write_text("\n".join(json.dumps(r) for r in mk("/home/u/proj")) + "\n")
        rows, stats = S.scan("claude", self.root, [], [])
        self.assertEqual((len(rows), stats["harness_sessions"]), (1, 1))

    def test_months_filter(self):
        Rollout().model("m1").user(">q").say(MIXED).write(self.root, "oct", month="10")
        Rollout().model("m1").user(">q").say(MIXED).write(self.root, "nov", month="11")
        table, stats = self.table(months=["2026-10"])
        self.assertEqual((stats["files"], sum(r["n"] for r in table)), (1, 1))

    def test_output_never_contains_answer_text(self):
        Rollout().model("m1").read(PD, NEW_PD).user(">pd").say(NEW_FORM).write(self.root, "a")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(S.main(["--root", str(self.root)]), 0)
        out = buf.getvalue()
        self.assertIn("| >pd | m1 |", out)
        for secret in ("sturdy", "brittle", "recommend"):
            self.assertNotIn(secret, out)

    def test_missing_root_is_an_error(self):
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(S.main(["--root", str(self.root / "nope")]), 2)


class ClaudeReaderTests(unittest.TestCase):
    def test_claude_transcript(self):
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "-home-u-proj"
            proj.mkdir()
            recs = [
                {"type": "user", "message": {"role": "user", "content": "/aitask-shadow %1 60_2"}},
                {"type": "assistant", "message": {"role": "assistant", "model": "claude-x", "content": [
                    {"type": "tool_use", "id": "tu1", "name": "Read",
                     "input": {"file_path": "/r/.claude/skills/aitask-shadow-fast-/SKILL.md"}}]}},
                {"type": "user", "message": {"role": "user", "content": [
                    {"type": "tool_result", "tool_use_id": "tu1", "content": NEW_SKILL}]}},
                {"type": "user", "message": {"role": "user", "content": ">qd"}},
                {"type": "assistant", "message": {"role": "assistant", "model": "claude-x", "content": [
                    {"type": "text", "text": NEW_FORM}]}},
            ]
            (proj / "s.jsonl").write_text("\n".join(json.dumps(r) for r in recs) + "\n")
            rows, _ = S.scan("claude", Path(tmp), [], [])
            self.assertEqual([(r["code"], r["model"], r["skill"]) for r in rows], [("qd", "claude-x", "new")])
            self.assertTrue(S.has_blocks(rows[0]["answer"]))


if __name__ == "__main__":
    unittest.main()
