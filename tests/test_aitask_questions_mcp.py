"""Real STDIO/SDK process tests of the aitask_questions MCP server.

A scripted client stands in for Codex: NOT evidence of attended Codex UI
behaviour (that is recorded in aidocs/codeagents/codex_questions_prototype.md).
Needs the mcp SDK; the module skips without it.
"""
from contextlib import asynccontextmanager, nullcontext
import json
from pathlib import Path
import subprocess
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

try:
    import anyio
    from mcp import ClientSession, types
    from mcp.client.stdio import StdioServerParameters, stdio_client
except ImportError as exc:  # the SDK ships with Codex setup, not the core venv
    raise unittest.SkipTest(f"mcp SDK not installed ({exc.name}); run 'ait setup' with Codex configured")

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / ".aitask-scripts"))
from aitask_questions.store import Store
from test_aitask_questions import questions
from test_aitask_questions_selection import multi_question

ROOT = Path(__file__).resolve().parents[1]


def data(result):
    if result.is_error:
        raise AssertionError(result.content)
    return result.structured_content or json.loads(result.content[0].text)


class MCPTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.project = Path(self.tmp.name)
        self.state_dir = self.project / "state"
        (self.project / "plan.md").write_text("one")

    @asynccontextmanager
    async def client(self, callback=None, timeout="0.3", multi_mode="native", protocol=None):
        params = StdioServerParameters(command=sys.executable,
            args=["-m", "aitask_questions.server", "--project", str(self.project),
                  "--state-dir", str(self.state_dir), "--timeout", timeout,
                  "--multiselect-mode", multi_mode],
            env={"PYTHONPATH": str(ROOT / ".aitask-scripts")})
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write, elicitation_callback=callback) as client:
                # Exercise the actual older wire handshake used by the live CLI.
                with patch("mcp.client.session.LATEST_HANDSHAKE_VERSION", protocol) if protocol else nullcontext():
                    initialized = await client.initialize()
                if protocol:
                    self.assertEqual(initialized.protocol_version, protocol)
                head = initialized.instructions[:512]
                for needle in ["NEVER use for sandbox", "UNANSWERED", "infer consent", "END YOUR TURN",
                               "never poll", "aitask_question_resume", "exact text"]:
                    self.assertIn(needle, head)
                yield client

    async def ask(self, client, opening="first"):
        return data(await client.call_tool("aitask_question_ask", {
            "workflow": "process-test", "checkpoint": "probe", "opening": opening,
            "questions": questions(), "artifacts": ["plan.md"]}))

    def test_timeout_prompt_recovery_fresh_process_second_timeout(self):
        async def scenario():
            seen = []
            async def callback(ctx, params):
                seen.append(params.message)
                if params.message.startswith("Choose"):
                    return types.ElicitResult(action="accept", content={"answer": "blue"})
                await anyio.sleep(10)
                return types.ElicitResult(action="accept", content={"answer": "too late"})
            async with self.client(callback) as client:
                result = await self.ask(client)
                sid = result["session_id"]
                self.assertEqual(result["outcome"], "accepted")
                result = data(await client.call_tool("aitask_question_resume", {"session_id": sid}))
                self.assertEqual(result["state"], "awaiting-chat-answer")
                self.assertEqual(result["transport_outcome"], "timeout")
                self.assertEqual(len(result["answers"]), 1)
                # The real server stamped the waiting question with itself; this
                # process is its ancestor, as a pane's shell is of a client's.
                self.assertEqual(waiting_here()["session_id"], sid)
            # Server closed: the question is still open, but nobody waits in a pane.
            for _ in range(50):
                if waiting_here() is None:
                    break
                await anyio.sleep(0.1)
            self.assertIsNone(waiting_here())
            async with self.client(callback) as client:
                result = data(await client.call_tool("aitask_question_resume", {
                    "session_id": sid, "question_id": "q2", "prompt_answer": "sample"}))
                self.assertEqual(result["state"], "awaiting-chat-answer")
                self.assertEqual(len(result["answers"]), 2)
                # Resumed by a new server: the wait is that server's now.
                self.assertEqual(waiting_here()["session_id"], sid)
            async with self.client(callback) as client:
                result = data(await client.call_tool("aitask_question_resume", {
                    "session_id": sid, "question_id": "q3", "prompt_answer": "finished"}))
                self.assertEqual(result["state"], "complete")
                again = data(await client.call_tool("aitask_question_resume", {"session_id": sid}))
                self.assertEqual(result["receipt"], again["receipt"])
            self.assertEqual(len(seen), 3)
            self.assertIsNone(waiting_here())  # answered

        def waiting_here():
            from aitask_questions.waiting import Watcher
            return Watcher(self.state_dir, ttl=0).for_pane(os.getpid())
        anyio.run(scenario)

    def test_recovery_returns_remaining_question_as_form(self):
        async def scenario():
            async def first(ctx, params):
                if params.message.startswith("Choose"):
                    return types.ElicitResult(action="accept", content={"answer": "blue"})
                await anyio.sleep(10)
            async with self.client(first) as client:
                result = await self.ask(client)
                sid = result["session_id"]
                await client.call_tool("aitask_question_resume", {"session_id": sid})
            shown = []
            async def last(ctx, params):
                shown.append(params.message)
                return types.ElicitResult(action="accept", content={"answer": "done"})
            async with self.client(last) as client:
                result = data(await client.call_tool("aitask_question_resume", {
                    "session_id": sid, "question_id": "q2", "prompt_answer": "sample"}))
                self.assertEqual(result["state"], "complete")
                self.assertEqual(result["answers"]["q3"]["source"], "mcp_form")
                self.assertEqual(shown, ["Describe the result"])
        anyio.run(scenario)

    def test_no_elicitation_capability_is_unavailable_not_answered(self):
        async def scenario():
            async with self.client() as client:
                result = await self.ask(client)
                self.assertEqual(result["transport_outcome"], "unavailable")
                self.assertEqual(result["state"], "awaiting-chat-answer")
                self.assertEqual(result["answers"], {})
        anyio.run(scenario)

    def test_old_protocol_rejects_native_and_explicit_text_adapter_recovers(self):
        async def scenario():
            seen = []
            async def callback(ctx, params):
                seen.append(params.requested_schema)
                return types.ElicitResult(action="accept", content={
                    "answer": '{"selected":["task-1","a,b"],"action":"finish"}'})
            async with self.client(callback, protocol="2025-06-18") as client:
                result = data(await client.call_tool("aitask_question_ask", {
                    "workflow": "legacy", "checkpoint": "multi", "opening": "first",
                    "questions": [multi_question()]}))
                sid = result["session_id"]
                self.assertEqual(result["transport_outcome"], "unsupported_shape")
                self.assertEqual(result["state"], "awaiting-chat-answer")
                self.assertEqual(result["answers"], {})
                self.assertIsNone(result["receipt"])
                self.assertEqual(seen, [])
            store = Store(self.state_dir, self.project)
            with store.connect() as conn:
                body = json.loads(conn.execute("SELECT body FROM sessions WHERE id=?", (sid,)).fetchone()[0])
            events = [e for e in body["events"] if e["event"] == "transport"]
            self.assertEqual(events[-1]["protocol"], "2025-06-18")
            self.assertEqual(events[-1]["multi_mode"], "native")
            async with self.client(callback, multi_mode="text", protocol="2025-06-18") as client:
                result = data(await client.call_tool("aitask_question_resume", {"session_id": sid}))
                self.assertEqual(result["state"], "complete")
                self.assertEqual(result["answers"]["deps"]["value"], ["task-1", "a,b"])
                self.assertEqual(result["transport"]["multi_mode"], "text")
                self.assertEqual(len(seen), 1)
                self.assertEqual(set(seen[0]["properties"]), {"answer"})
        anyio.run(scenario)

    def test_outer_cancellation_and_reconnection_preserve_question(self):
        async def scenario():
            started = anyio.Event()
            async def callback(ctx, params):
                started.set()
                await anyio.sleep(10)
            store = Store(self.state_dir, self.project)
            sid = store.open("process-test", "probe", "first", questions(), ["plan.md"])["session_id"]
            async with self.client(callback, timeout="2") as client:
                # Cancel the OUTER tools/call while elicitation is in progress.
                with anyio.move_on_after(0.2):
                    await client.call_tool("aitask_question_resume", {"session_id": sid})
                self.assertTrue(started.is_set())
            await anyio.sleep(2.1)  # also covers a process dying before cleanup
            async with self.client() as client:
                result = data(await client.call_tool("aitask_question_status", {"session_id": sid}))
                self.assertEqual(result["state"], "awaiting-chat-answer")
                self.assertEqual(result["answers"], {})
                self.assertIsNone(result["receipt"])
        anyio.run(scenario)

    def test_bad_prompt_response_returns_pending_context(self):
        async def scenario():
            async with self.client() as client:
                state = await self.ask(client)
                result = data(await client.call_tool("aitask_question_resume", {
                    "session_id": state["session_id"], "question_id": "q1",
                    "prompt_answer": "what is the status?"}))
                self.assertEqual(result["outcome"], "invalid_prompt_answer")
                self.assertEqual(result["pending"][0]["id"], "q1")
                self.assertEqual(result["answers"], {})
                self.assertIsNone(result["receipt"])
                self.assertIn('answer with one of: "Blue", "Green"', result["reason"])
        anyio.run(scenario)

    def test_accepted_prompt_choice_reports_the_option_it_recorded(self):
        async def scenario():
            async with self.client() as client:
                state = await self.ask(client)
                result = data(await client.call_tool("aitask_question_resume", {
                    "session_id": state["session_id"], "question_id": "q1",
                    "prompt_answer": "BLUE"}))
                self.assertEqual(result["resolved"], {"question_id": "q1", "id": "blue",
                                                      "label": "Blue", "match": "normalized"})
                self.assertEqual(result["answers"]["q1"]["value"], "blue")
                self.assertEqual(result["answers"]["q1"]["raw"], "BLUE")
        anyio.run(scenario)

    def test_prompt_json_text_is_preserved_before_validation(self):
        async def scenario():
            async with self.client() as client:
                for index, raw in enumerate(['{"name":"sample"}', '[]', 'null', 'true']):
                    result = data(await client.call_tool("aitask_question_ask", {
                        "workflow": "raw-text", "checkpoint": "json", "opening": str(index),
                        "questions": [{"id": "text", "text": "Enter text", "kind": "text"}]}))
                    result = data(await client.call_tool("aitask_question_resume", {
                        "session_id": result["session_id"], "question_id": "text", "prompt_answer": raw}))
                    self.assertEqual(result["answers"]["text"]["value"], raw)
                result = data(await client.call_tool("aitask_question_ask", {
                    "workflow": "raw-text", "checkpoint": "multi", "opening": "first",
                    "questions": [multi_question()]}))
                result = data(await client.call_tool("aitask_question_resume", {
                    "session_id": result["session_id"], "question_id": "deps",
                    "page_id": result["pending_page"]["page_id"],
                    "prompt_answer": '{"selected":[],"selected":["task-1"],"action":"finish"}'}))
                self.assertEqual(result["outcome"], "invalid_prompt_answer")
                self.assertEqual(result["answers"], {})
        anyio.run(scenario)

    def test_revision_during_real_elicitation_rejects_answer(self):
        async def scenario():
            async def callback(ctx, params):
                (self.project / "plan.md").write_text("two")
                return types.ElicitResult(action="accept", content={"answer": "blue"})
            async with self.client(callback) as client:
                result = await self.ask(client)
                self.assertEqual(result["state"], "invalidated")
                self.assertEqual(result["answers"], {})
                self.assertIsNone(result["receipt"])
        anyio.run(scenario)

    def test_consume_through_mcp_claims_once_and_refuses_after_revision(self):
        async def scenario():
            async def callback(ctx, params):
                return types.ElicitResult(action="accept", content={
                    "answer": "blue" if "color" in params.message.lower() else "text"})
            async with self.client(callback) as client:
                tools = {t.name for t in (await client.list_tools()).tools}
                self.assertEqual(tools, {f"aitask_question_{n}" for n in
                                         ["ask", "status", "resume", "cancel", "consume", "acknowledge", "outstanding"]})
                state = await self.ask(client)
                early = data(await client.call_tool("aitask_question_consume", {
                    "session_id": state["session_id"], "receipt_id": "none", "consumer": "t1:act"}))
                self.assertEqual(early["outcome"], "stale_approval")
                while state["state"] != "complete":
                    state = data(await client.call_tool("aitask_question_resume", {"session_id": state["session_id"]}))
                args = {"session_id": state["session_id"], "receipt_id": state["receipt"]["id"]}
                claim = data(await client.call_tool("aitask_question_consume", {**args, "consumer": "t1:act"}))
                self.assertEqual(claim["outcome"], "claimed")
            async with self.client(callback) as client:  # fresh process
                again = data(await client.call_tool("aitask_question_consume", {**args, "consumer": "t1:act"}))
                other = data(await client.call_tool("aitask_question_consume", {**args, "consumer": "t1:other"}))
                self.assertEqual((again["outcome"], other["outcome"]), ("duplicate", "conflict"))
                ack = data(await client.call_tool("aitask_question_acknowledge", {
                    "session_id": args["session_id"], "consumption_id": claim["consumption"]["id"]}))
                self.assertEqual(ack["outcome"], "acknowledged")
                second = await self.ask(client, opening="second")
                while second["state"] != "complete":
                    second = data(await client.call_tool("aitask_question_resume", {"session_id": second["session_id"]}))
                (self.project / "plan.md").write_text("two")
                stale = data(await client.call_tool("aitask_question_consume", {
                    "session_id": second["session_id"], "receipt_id": second["receipt"]["id"], "consumer": "t1:act2"}))
                self.assertEqual(stale["outcome"], "stale_approval")
                self.assertIsNone(stale["consumption"])
        anyio.run(scenario)

    def test_malformed_form_content_never_answers(self):
        async def scenario():
            for n, content in enumerate([{"answer": 7}, {"answer": ["blue"]}, {"answer": "blue", "extra": "x"},
                                         {"other": "blue"}, {"answer": ""}, {"answer": "Blue"}]):
                async def callback(ctx, params):
                    return types.ElicitResult(action="accept", content=content)
                async with self.client(callback) as client:
                    result = await self.ask(client, opening=f"bad-{n}")
                    self.assertEqual(result["state"], "awaiting-chat-answer", content)
                    self.assertEqual(result["answers"], {})
                    self.assertIsNone(result["receipt"])
        anyio.run(scenario)

    def test_prepare_preserves_venv_executable_and_security_policy(self):
        state_dir = self.project / 'state with spaces'
        result = subprocess.run([sys.executable, str(ROOT / "tests/manual/codex_questions_probe.py"),
            "--python", sys.executable, "--state-dir", str(state_dir), "--prepare"],
            capture_output=True, text=True, check=True)
        record = json.loads((state_dir / "launch.json").read_text())
        expected = 'mcp_servers.aitask_questions.command=' + json.dumps(sys.executable)
        self.assertIn(expected, record["argv"])
        self.assertNotIn("--dangerously-bypass-approvals-and-sandbox", record["argv"])
        self.assertFalse(any("approval_policy" in arg for arg in record["argv"]))
        self.assertIn("Question session:", result.stdout)

    def test_decline_cancel_and_empty_form_never_answer(self):
        async def scenario():
            for action, expected in [("decline", "cancelled"), ("cancel", "deferred"),
                                     ("accept", "awaiting-chat-answer")]:
                async def callback(ctx, params):
                    return types.ElicitResult(action=action, content={} if action == "accept" else None)
                async with self.client(callback) as client:
                    result = await self.ask(client, opening=action)
                    self.assertEqual(result["state"], expected)
                    self.assertEqual(result["answers"], {})
                    self.assertIsNone(result["receipt"])
        anyio.run(scenario)

    def test_paginated_native_and_text_recovery_across_processes(self):
        async def scenario(mode):
            calls = []
            async def first(ctx, params):
                calls.append(params.message)
                schema = params.requested_schema
                if len(calls) == 1:
                    payload = {"selected": ["task-1", 'a"b'], "action": "next"}
                    if mode == "native":
                        self.assertEqual(schema["properties"]["selected"]["type"], "array")
                    else:
                        self.assertEqual(set(schema["properties"]), {"answer"})
                    return types.ElicitResult(action="accept", content=payload if mode == "native"
                                             else {"answer": json.dumps(payload)})
                await anyio.sleep(10)
            async with self.client(first, multi_mode=mode) as client:
                result = data(await client.call_tool("aitask_question_ask", {
                    "workflow": "selection", "checkpoint": "deps", "opening": mode,
                    "questions": [multi_question()], "artifacts": ["plan.md"]}))
                sid = result["session_id"]
                self.assertEqual(result["pending_page"]["selected_so_far"], ["task-1", 'a"b'])
                result = data(await client.call_tool("aitask_question_resume", {"session_id": sid}))
                self.assertEqual(result["transport_outcome"], "timeout")
                page_id = result["pending_page"]["page_id"]
                process = result["transport"]["process_instance"]
            async with self.client(first, multi_mode=mode) as client:
                result = data(await client.call_tool("aitask_question_resume", {
                    "session_id": sid, "question_id": "deps", "page_id": page_id,
                    "prompt_answer": json.dumps({"selected": ["t6", "tests"], "action": "next"})}))
                self.assertNotEqual(process, result["transport"]["process_instance"])
                self.assertEqual(result["transport_outcome"], "timeout")
                self.assertEqual(result["answers"], {})
                self.assertIsNone(result["receipt"])
                page_id = result["pending_page"]["page_id"]
            async with self.client(first, multi_mode=mode) as client:
                result = data(await client.call_tool("aitask_question_resume", {
                    "session_id": sid, "question_id": "deps", "page_id": page_id,
                    "prompt_answer": json.dumps({"selected": ["7"], "action": "finish"})}))
                self.assertEqual(result["state"], "complete")
                self.assertEqual(result["answers"]["deps"]["value"],
                                 ["task-1", 'a"b', "tests", "t6", "7"])
                replay = data(await client.call_tool("aitask_question_resume", {"session_id": sid}))
                self.assertEqual(result["receipt"], replay["receipt"])
            self.assertEqual(len(calls), 3)
        for mode in ["native", "text"]:
            with self.subTest(mode=mode):
                anyio.run(scenario, mode)


def other_questions():
    approve = [{"id": "approve", "label": "Approve", "description": "Go ahead"},
               {"id": "revise", "label": "Revise", "description": "Change it"}]
    colors = [{"id": "blue", "label": "Blue", "description": "Blue sample"},
              {"id": "green", "label": "Green", "description": "Green sample"}]
    return [{"id": f"q{n}", "text": f"Question {n}", "kind": "choice", "allow_other": True,
             "options": approve if n == 1 else colors} for n in (1, 2, 3)]


class OtherMCPTests(unittest.TestCase):
    """allow_other through the real STDIO server (t2329). The three live
    cases (C1-C3) mirror the Codex probe in codex_questions_prototype.md."""

    setUp = MCPTests.setUp
    client = MCPTests.client

    def scripted(self, replies, schemas):
        """A form callback answering from `replies` in order; None times out."""
        replies = list(replies)

        async def callback(ctx, params):
            schemas.append(params.requested_schema)
            reply = replies.pop(0) if replies else None
            if reply is None:
                await anyio.sleep(10)
            return types.ElicitResult(action="accept", content=reply)
        return callback

    async def ask(self, client, questions=None, opening="first"):
        return data(await client.call_tool("aitask_question_ask", {
            "workflow": "process-test", "checkpoint": "other", "opening": opening,
            "questions": questions or other_questions()[:1], "artifacts": ["plan.md"]}))

    async def resume(self, client, sid, **args):
        return data(await client.call_tool("aitask_question_resume", {"session_id": sid, **args}))

    def test_two_page_schema_and_plain_choice_unchanged(self):
        async def scenario():
            schemas = []
            async with self.client(self.scripted([None], schemas)) as client:
                await self.ask(client)
            schema = schemas[0]
            self.assertEqual(schema["required"], ["answer", "detail"])
            self.assertEqual([o["const"] for o in schema["properties"]["answer"]["oneOf"]],
                             ["approve", "revise", "other"])
            detail = schema["properties"]["detail"]
            self.assertEqual(detail["title"], "Notes or your own answer")
            self.assertEqual(detail["description"],
                             "If you picked a listed option, enter a note or type none to continue. "
                             "If you picked Other, enter your own answer.")
            self.assertEqual((detail["minLength"], detail["maxLength"]), (1, 20000))
            plain = []
            async with self.client(self.scripted([None], plain)) as client:
                await self.ask(client, questions(), opening="plain")
            self.assertEqual(plain[0]["required"], ["answer"])
            self.assertEqual(set(plain[0]["properties"]), {"answer"})
        anyio.run(scenario)

    def test_live_cases_c1_c2_c3(self):
        cases = [({"answer": "blue", "detail": "none"}, {"value": "blue"}, None),
                 ({"answer": "green", "detail": "use the darker shade"},
                  {"value": "green", "note": "use the darker shade"}, "note"),
                 ({"answer": "other", "detail": "Teal, please"},
                  {"value": "other", "other_text": "Teal, please"}, "other_text")]

        async def scenario():
            for n, (reply, want, key) in enumerate(cases):
                async with self.client(self.scripted([reply], [])) as client:
                    result = await self.ask(client, other_questions()[1:2], opening=f"c{n}")
                answer = result["answers"]["q2"]
                self.assertEqual(result["state"], "complete", reply)
                self.assertEqual({k: answer[k] for k in want}, want)
                self.assertEqual(answer["source"], "mcp_form")
                if key:
                    self.assertEqual(result["resolved"][key], want[key])
                else:
                    self.assertNotIn("note", answer)
        anyio.run(scenario)

    def test_malformed_two_page_replies_never_answer(self):
        async def scenario():
            for n, reply in enumerate([{"answer": "blue"}, {"answer": "blue", "detail": "none", "x": "y"},
                                       {"answer": "blue", "detail": 7}, {"detail": "Teal"}]):
                async with self.client(self.scripted([reply], [])) as client:
                    result = await self.ask(client, opening=f"bad-{n}")
                self.assertEqual((result["state"], result["answers"], result["receipt"]),
                                 ("awaiting-chat-answer", {}, None), reply)
                self.assertEqual(result["transport_outcome"], "invalid_form_response")
        anyio.run(scenario)

    def test_unmarked_clarification_stays_pending(self):
        async def scenario():
            async with self.client(self.scripted([None], [])) as client:
                state = await self.ask(client)
                result = await self.resume(client, state["session_id"], question_id="q1",
                                           prompt_answer="What changed?")
            self.assertEqual(result["outcome"], "invalid_prompt_answer")
            self.assertEqual((result["answers"], result["receipt"]), ({}, None))
            self.assertIn("as_other=true", result["reason"])
        anyio.run(scenario)

    def test_blank_other_recovery_keeps_other_intent(self):
        from aitask_questions import approval
        from aitask_questions.store import Store

        async def scenario(variant):
            schemas = []
            replies = [{"answer": "other", "detail": "   "}, None]
            if variant == "form":
                replies.append({"detail": "Approve"})
            async with self.client(self.scripted(replies, schemas)) as client:
                first = await self.ask(client, opening=variant)
                sid = first["session_id"]
                self.assertEqual((first["state"], first["transport_outcome"], first["pending_part"]),
                                 ("awaiting-chat-answer", "other_text_missing", "other_text"))
                refused = await self.resume(client, sid, question_id="q1", prompt_answer="Approve")
                self.assertEqual((refused["outcome"], refused["receipt"]), ("invalid_prompt_answer", None))
                if variant == "form":
                    await self.resume(client, sid)       # times out: the text-only form
                    done = await self.resume(client, sid)
                    self.assertEqual(set(schemas[1]["properties"]), {"detail"})
                    self.assertEqual(schemas[1]["required"], ["detail"])
                    self.assertEqual(schemas[1]["properties"]["detail"]["maxLength"], 20000)
                else:
                    done = await self.resume(client, sid, question_id="q1", prompt_answer="Approve",
                                             as_other=True)
            answer = done["answers"]["q1"]
            self.assertEqual((done["state"], answer["value"], answer["other_text"]),
                             ("complete", "other", "Approve"))
            self.assertIsNotNone(done["receipt"])
            store = Store(self.state_dir, self.project)
            with store.edit(sid) as body:
                self.assertFalse(approval._approving(body))
        for variant in ("form", "chat"):
            with self.subTest(variant=variant):
                anyio.run(scenario, variant)

    def test_back_out_on_the_third_question_keeps_earlier_answers(self):
        async def scenario():
            schemas = []
            replies = [{"answer": "approve", "detail": "none"}, {"answer": "blue", "detail": "a note"},
                       {"answer": "other", "detail": " "}, {"answer": "green", "detail": "none"}]
            async with self.client(self.scripted(replies, schemas)) as client:
                state = await self.ask(client, other_questions())
                sid = state["session_id"]
                state = await self.resume(client, sid)
                state = await self.resume(client, sid)
                self.assertEqual((state["pending_part"], set(state["answers"])), ("other_text", {"q1", "q2"}))
                earlier = json.dumps({k: state["answers"][k] for k in ("q1", "q2")}, sort_keys=True)
                none = await self.resume(client, sid, back_to_choices="q2")
                self.assertEqual(none["outcome"], "invalid_request")
                mixed = await self.resume(client, sid, back_to_choices="q3", question_id="q2",
                                          prompt_answer="Blue")
                self.assertEqual(mixed["outcome"], "invalid_request")
                self.assertEqual(mixed["pending_part"], "other_text")
                done = await self.resume(client, sid, back_to_choices="q3")
            self.assertEqual(schemas[-1]["required"], ["answer", "detail"])
            self.assertEqual((done["state"], done["session_id"], done["answers"]["q3"]["value"]),
                             ("complete", sid, "green"))
            self.assertEqual(json.dumps({k: done["answers"][k] for k in ("q1", "q2")}, sort_keys=True),
                             earlier)
            self.assertIsNotNone(done["receipt"])
        anyio.run(scenario)

    def test_stale_withdrawal_id_leaves_the_later_marker(self):
        async def scenario():
            schemas = []
            replies = [{"answer": "other", "detail": ""}, {"detail": "Mine"},
                       {"answer": "other", "detail": "  "}, None]
            async with self.client(self.scripted(replies, schemas)) as client:
                state = await self.ask(client, other_questions()[:2])
                sid = state["session_id"]
                state = await self.resume(client, sid)        # q1 text-only → recorded
                self.assertEqual(state["answers"]["q1"]["other_text"], "Mine")
                state = await self.resume(client, sid)        # q2: Other, blank → requested
                self.assertEqual(state["pending_part"], "other_text")
                stale = await self.resume(client, sid, back_to_choices="q1")
                self.assertEqual(stale["outcome"], "invalid_request")
                self.assertEqual(stale["pending_part"], "other_text")
                self.assertEqual(stale["answers"]["q1"]["other_text"], "Mine")
                await self.resume(client, sid)                # shows q2's text-only form
            self.assertEqual(set(schemas[-1]["properties"]), {"detail"})
        anyio.run(scenario)

    def test_cancelled_occurrence_is_not_reopened(self):
        async def scenario():
            async with self.client(self.scripted([{"answer": "other", "detail": ""}], [])) as client:
                sid = (await self.ask(client))["session_id"]
                await client.call_tool("aitask_question_cancel", {"session_id": sid})
                result = await self.resume(client, sid, back_to_choices="q1")
            self.assertEqual((result["outcome"], result["state"], result["receipt"]),
                             ("invalid_request", "cancelled", None))
        anyio.run(scenario)

    def test_one_resume_relays_the_prompt_and_the_form_answer(self):
        async def scenario():
            replies = [None, {"answer": "green", "detail": "use the darker shade"}]
            async with self.client(self.scripted(replies, [])) as client:
                sid = (await self.ask(client, other_questions()[1:3]))["session_id"]
                result = await self.resume(client, sid, question_id="q2", prompt_answer="Blue")
            self.assertEqual(result["state"], "complete")
            self.assertEqual((result["resolved"]["question_id"], result["resolved"]["id"]), ("q2", "blue"))
            form = result["form_resolved"]
            self.assertEqual((form["question_id"], form["id"], form["note"]),
                             ("q3", "green", "use the darker shade"))
        anyio.run(scenario)

    def test_over_limit_no_note_detail_is_refused_over_stdio(self):
        async def scenario():
            for n, detail in enumerate([" " * 20001, "none" + " " * 20000]):
                async with self.client(self.scripted([{"answer": "blue", "detail": detail}], [])) as client:
                    result = await self.ask(client, other_questions()[1:2], opening=f"long-{n}")
                self.assertEqual((result["state"], result["answers"], result["receipt"]),
                                 ("awaiting-chat-answer", {}, None))
                self.assertEqual(result["transport_outcome"], "invalid_form_response")
        anyio.run(scenario)

    def test_back_to_choices_keeps_a_json_looking_question_id(self):
        async def scenario():
            schemas = []
            question = {**other_questions()[1], "id": "null"}
            replies = [{"answer": "other", "detail": " "}, {"answer": "blue", "detail": "none"}]
            async with self.client(self.scripted(replies, schemas)) as client:
                sid = (await self.ask(client, [question]))["session_id"]
                done = await self.resume(client, sid, back_to_choices="null")
            self.assertEqual(schemas[-1]["required"], ["answer", "detail"])
            self.assertEqual((done["state"], done["answers"]["null"]["value"]), ("complete", "blue"))
        anyio.run(scenario)

    def test_multi_select_refuses_as_other_without_touching_the_selection(self):
        async def scenario():
            async with self.client(self.scripted([None], []), multi_mode="text") as client:
                state = data(await client.call_tool("aitask_question_ask", {
                    "workflow": "process-test", "checkpoint": "multi", "opening": "m",
                    "questions": [multi_question()], "artifacts": ["plan.md"]}))
                sid, page = state["session_id"], state["pending_page"]
                result = await self.resume(client, sid, question_id="deps", page_id=page["page_id"],
                                           prompt_answer=json.dumps({"selected": [], "action": "finish"}),
                                           as_other=True)
                self.assertEqual(result["outcome"], "invalid_prompt_answer")
                self.assertEqual((result["answers"], result["receipt"], result["pending_page"]),
                                 ({}, None, page))
        anyio.run(scenario)


if __name__ == "__main__":
    unittest.main()
