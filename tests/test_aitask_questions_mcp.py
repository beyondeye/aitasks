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
import time
import unittest
from unittest.mock import patch

try:
    import anyio
    from mcp import ClientSession, MCPError, types
    from mcp.client.stdio import StdioServerParameters, stdio_client
except ImportError as exc:  # the SDK ships with Codex setup, not the core venv
    raise unittest.SkipTest(f"mcp SDK not installed ({exc.name}); run 'ait setup' with Codex configured")

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / ".aitask-scripts"))
from aitask_questions.store import Store
from test_aitask_questions import questions
from test_aitask_questions_selection import multi_question, plain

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
                self.assertEqual(initialized.protocol_version, protocol or "2025-11-25")
                head = initialized.instructions[:512]
                for needle in ["NEVER use for sandbox", "UNANSWERED", "infer consent", "END YOUR TURN",
                               "never poll", "aitask_question_resume", "exact text"]:
                    self.assertIn(needle, head)
                yield client

    async def ask(self, client, opening="first"):
        return data(await client.call_tool("aitask_question_ask", {
            "workflow": "process-test", "checkpoint": "probe", "opening": opening,
            "questions": questions(), "artifacts": ["plan.md"]}))

    def test_legacy_timeout_after_concurrent_listing_keeps_serving_owner(self):
        from aitask_questions import owner, waiting
        listing = Store(self.state_dir, self.project, owner=owner.describe())

        async def scenario():
            observed = []

            async def callback(ctx, params):
                # Advance only the listing process's clock. The real STDIO
                # server is still awaiting this callback, so the listing
                # deterministically refreshes the deadline before fail().
                with patch("time.time", return_value=time.time() + 60):
                    observed.append(waiting.waiting(self.state_dir))
                    row, = listing.outstanding("process-test")["outstanding"]
                    observed.append(row["state"])
                await anyio.sleep_forever()

            async with self.client(callback, timeout="1", protocol="2025-06-18") as client:
                result = await self.ask(client)
                self.assertEqual(observed, [[], "awaiting-chat-answer"])
                self.assertEqual(result["transport_outcome"], "timeout")
                self.assertEqual((result["state"], result["answers"], result["receipt"]),
                                 ("awaiting-chat-answer", {}, None))
                rows = waiting.waiting(self.state_dir)
                self.assertEqual([(r["session_id"], r["pid"]) for r in rows],
                                 [(result["session_id"], result["transport"]["pid"])])
        anyio.run(scenario)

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

    def test_manual_verification_prompt_replies_preserve_matching_precedence(self):
        labels = {"skip": "No, skip (Recommended)", "write_items": "Yes, I'll write the items"}
        choices = [{"id": option_id, "label": label, "description": ""}
                   for option_id, label in labels.items()]
        question = {"id": "q1", "kind": "choice", "options": choices,
                    "text": "Create a manual verification follow-up?"}
        cases = [
            ("no", "skip", "word_start"),
            ("NO.", "skip", "word_start"),
            ("no skip", "skip", "word_start"),
            ("n", "skip", "word_start"),
            ("yes", "write_items", "word_start"),
            ("skip", "skip", "exact"),
            ("write_items", "write_items", "exact"),
        ]

        async def scenario():
            async with self.client() as client:
                for index, (raw, option_id, match) in enumerate(cases):
                    with self.subTest(reply=raw):
                        state = data(await client.call_tool("aitask_question_ask", {
                            "workflow": "process-test", "checkpoint": "manual_verification",
                            "opening": str(index), "questions": [question]}))
                        self.assertEqual(state["state"], "awaiting-chat-answer")
                        result = data(await client.call_tool("aitask_question_resume", {
                            "session_id": state["session_id"], "question_id": "q1",
                            "prompt_answer": raw}))
                        self.assertEqual(result["state"], "complete")
                        self.assertEqual(result["resolved"], {"question_id": "q1", "id": option_id,
                                                              "label": labels[option_id], "match": match})
                        self.assertEqual(result["answers"]["q1"]["value"], option_id)
                        self.assertEqual(result["answers"]["q1"]["raw"], raw)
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


class ModernMCPTests(unittest.TestCase):
    """Drive both tools/call rounds explicitly, as a modern client would."""

    ask = "aitask_question_ask"
    resume = "aitask_question_resume"

    def setUp(self):
        MCPTests.setUp(self)
        # Run the production launcher, including its default text adapter,
        # against an isolated checkout and state directory.
        scripts = self.project / ".aitask-scripts"
        scripts.mkdir()
        for name in ("aitask_questions_mcp.sh", "aitask_questions_server.py", "aitask_questions"):
            (scripts / name).symlink_to(ROOT / ".aitask-scripts" / name)

    @asynccontextmanager
    async def client(self, timeout="10", mode=None, capable=True):
        async def unexpected(ctx, params):
            self.fail("modern STDIO cannot push an elicitation")

        env = {"AIT_PYTHON": sys.executable, "AIT_QUESTIONS_STATE_DIR": str(self.state_dir),
               "AIT_QUESTIONS_TIMEOUT": timeout}
        if mode:
            env["AIT_QUESTIONS_MULTISELECT"] = mode
        params = StdioServerParameters(command=str(self.project / ".aitask-scripts/aitask_questions_mcp.sh"),
                                       env=env)
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write, elicitation_callback=unexpected if capable else None) as client:
                await client.discover()
                self.assertEqual(client.protocol_version, "2026-07-28")
                yield client

    def args(self, items=None, opening="first"):
        return {"workflow": "modern-test", "run": "one", "checkpoint": "test",
                "opening": opening, "questions": items or questions()[:1]}

    async def show(self, client, name, args):
        result = await client.call_tool(name, args, allow_input_required=True)
        self.assertIsInstance(result, types.InputRequiredResult)
        self.assertTrue(result.request_state)
        self.assertEqual(len(result.input_requests), 1)
        request, = result.input_requests.values()
        self.assertIsInstance(request, types.ElicitRequest)
        return result

    async def reply(self, client, name, args, form, content=None, action="accept", key=None):
        response = types.ElicitResult(action=action, content=content)
        key = key or next(iter(form.input_requests))
        return data(await client.call_tool(name, args, request_state=form.request_state,
                                           input_responses={key: response}))

    async def discover_session(self, client, args):
        # The agent has only its original inputs when tools/call is lost.
        scope = {k: args[k] for k in ("workflow", "run") if k in args}
        rows = data(await client.call_tool("aitask_question_outstanding", scope))["outstanding"]
        match, = [row for row in rows if row["checkpoint"] == args["checkpoint"]
                  and row["opening"] == args["opening"]]
        return match

    async def status(self, client, row):
        return data(await client.call_tool("aitask_question_status", {"session_id": row["session_id"]}))

    def waiting_here(self):
        from aitask_questions.waiting import Watcher
        return Watcher(self.state_dir).for_pane(os.getpid())

    def test_choice_then_text(self):
        async def scenario():
            async with self.client() as client:
                args = self.args(questions()[:2])
                first = await self.show(client, self.ask, args)
                result = await self.reply(client, self.ask, args, first, {"answer": "blue"})
                self.assertEqual(result["transport"]["protocol"], "2026-07-28")
                self.assertEqual(result["answers"]["q1"]["source"], "mcp_form")
                self.assertEqual(result["next_action"], "resume_next_question")
                resume = {"session_id": result["session_id"]}
                second = await self.show(client, self.resume, resume)
                self.assertIn("Name the sample", next(iter(second.input_requests.values())).params.message)
                done = await self.reply(client, self.resume, resume, second, {"answer": "sample"})
                self.assertEqual(done["state"], "complete")
                self.assertEqual(done["answers"]["q2"]["value"], "sample")
        anyio.run(scenario)

    def test_lost_initial_call_and_deadline_discovery(self):
        async def scenario():
            async with self.client(timeout="0.5") as client:
                args = self.args()
                other = {**args, "checkpoint": "different"}
                form = await self.show(client, self.ask, other)
                await self.reply(client, self.ask, other, form, {"answer": "green"})
                lost = await self.show(client, self.ask, args)
                self.assertIsNone(self.waiting_here())
                await anyio.sleep(0.6)
                # No retry, status or listing has refreshed the expired row.
                self.assertEqual(self.waiting_here()["checkpoint"], "test")
                row = await self.discover_session(client, args)
                self.assertEqual(self.waiting_here()["session_id"], row["session_id"])
                state = await self.status(client, row)
                self.assertEqual(state["state"], "awaiting-chat-answer")
                self.assertEqual((state["answers"], state["receipt"]), ({}, None))
                done = data(await client.call_tool(self.resume, {
                    "session_id": row["session_id"], "question_id": "q1", "prompt_answer": "blue"}))
                self.assertIsNone(self.waiting_here())
                late = await self.reply(client, self.ask, args, lost, {"answer": "green"})
                self.assertEqual(late["answers"]["q1"]["value"], "blue")
                self.assertEqual(late["receipt"], done["receipt"])
        anyio.run(scenario)

    def test_replacement_before_and_after_discovery(self):
        async def scenario():
            async with self.client() as client:
                for when in ("before", "after"):
                    args = self.args(opening=when)
                    first = await self.show(client, self.ask, args)
                    if when == "after":
                        row = await self.discover_session(client, args)
                    deferred = await self.reply(client, self.ask, args, first, action="cancel")
                    self.assertEqual(deferred["state"], "deferred")
                    resume = {"session_id": deferred["session_id"]}
                    second = await self.show(client, self.resume, resume)
                    if when == "before":
                        row = await self.discover_session(client, args)
                    state = await self.status(client, row)
                    self.assertEqual(state["attempt"]["id"], next(iter(second.input_requests)))
                    self.assertEqual(state["next_action"], "end_turn_waiting_for_existing_attempt")
                    if when == "before":
                        self.assertEqual(row["attempt"], state["attempt"])
                    self.assertEqual(state["state"], "pending")
                    self.assertIsNone(self.waiting_here())
                    stale = await self.reply(client, self.ask, args, first, {"answer": "green"})
                    self.assertEqual(stale["attempt"], state["attempt"])
                    self.assertIsNone(stale["receipt"])
                    done = await self.reply(client, self.resume, resume, second, {"answer": "blue"})
                    self.assertEqual(done["outcome"], "accepted")
                    self.assertTrue(done["receipt"])
                    replay = await self.reply(client, self.resume, resume, second, {"answer": "green"})
                    self.assertEqual((replay["answers"], replay["receipt"]), (done["answers"], done["receipt"]))
        anyio.run(scenario)

    def test_stale_sender_cannot_take_replacement_wait(self):
        from aitask_questions.waiting import waiting

        async def scenario(expired):
            args = self.args(opening="expired" if expired else "deferred")
            async with self.client(timeout="0.5") as current:
                async with self.client() as old:
                    first = await self.show(old, self.ask, args)
                    deferred = await self.reply(old, self.ask, args, first, action="cancel")
                    sid = deferred["session_id"]
                    resume = {"session_id": sid}
                    second = await self.show(current, self.resume, resume)
                    if expired:
                        # Leave expiry for the stale retry itself to refresh.
                        await anyio.sleep(0.6)
                    else:
                        await self.reply(current, self.resume, resume, second, action="cancel")
                    owner, = waiting(self.state_dir)
                    self.assertNotEqual(owner["pid"], deferred["transport"]["pid"])
                    stale = await self.reply(old, self.ask, args, first, {"answer": "green"})
                    self.assertEqual(stale["outcome"], "stale_attempt")
                    self.assertEqual(stale["state"], "awaiting-chat-answer" if expired else "deferred")
                    self.assertEqual((stale["answers"], stale["receipt"]), ({}, None))
                    after_replay = waiting(self.state_dir)
                # No targeted check by the surviving server to repair the stamp.
                self.assertEqual(waiting(self.state_dir), [owner])
                self.assertEqual(after_replay, [owner])
                done = data(await current.call_tool(self.resume, {
                    **resume, "question_id": "q1", "prompt_answer": "blue"}))
                self.assertEqual(done["state"], "complete")
                self.assertEqual(waiting(self.state_dir), [])
        for expired in (False, True):
            with self.subTest(expired=expired):
                anyio.run(scenario, expired)

    def test_restart_during_form(self):
        async def scenario():
            args = self.args()
            async with self.client(timeout="0.5") as client:
                first = await self.show(client, self.ask, args)
                live = await self.discover_session(client, args)
                self.assertEqual((await self.status(client, live))["attempt"], live["attempt"])
            async with self.client() as client:
                with self.assertRaises(MCPError):
                    await self.reply(client, self.ask, args, first, {"answer": "green"})
                # The restarted caller knows no session ID. The original
                # process cannot own the prompt after it exits.
                await anyio.sleep(0.6)
                row = await self.discover_session(client, args)
                self.assertEqual((row["answers"], row["receipt"]), ({}, None))
                self.assertIsNone(self.waiting_here())
                state = await self.status(client, row)
                self.assertEqual(state["state"], "awaiting-chat-answer")
                self.assertEqual(self.waiting_here()["session_id"], state["session_id"])
                prompt = {"session_id": state["session_id"], "question_id": "q1", "prompt_answer": "blue"}
                done = data(await client.call_tool(self.resume, prompt))
                again = data(await client.call_tool(self.resume, prompt))
                self.assertEqual(len(done["answers"]), 1)
                self.assertTrue(done["receipt"])
                self.assertEqual(done["receipt"], again["receipt"])
                self.assertIsNone(self.waiting_here())
        anyio.run(scenario)

    def test_modern_pagination_launcher_default_and_native(self):
        async def scenario(mode):
            async with self.client(mode=mode) as client:
                args = self.args([multi_question()], opening=mode or "default")
                name = self.ask
                pages = set()
                for index, selected in enumerate((['a"b', "task-1"], ["t6", "tests"], ["7"])):
                    form = await self.show(client, name, args)
                    props = next(iter(form.input_requests.values())).params.requested_schema["properties"]
                    payload = {"selected": selected, "action": "next" if index < 2 else "finish"}
                    if mode == "native":
                        self.assertEqual(props["selected"]["type"], "array")
                        content = payload
                    else:
                        self.assertEqual(set(props), {"answer"})
                        content = {"answer": json.dumps(payload)}
                    result = await self.reply(client, name, args, form, content)
                    self.assertEqual(result["transport"]["multi_mode"], mode or "text")
                    if index < 2:
                        page = result["pending_page"]
                        self.assertEqual(page["index"], index + 1)
                        self.assertEqual(len(page["selected_so_far"]), 2 * (index + 1))
                        pages.add(page["page_id"])
                        self.assertIsNone(result["receipt"])
                        repeat = await self.reply(client, name, args, form, content)
                        self.assertEqual(repeat["pending_page"], page)
                        name, args = self.resume, {"session_id": result["session_id"]}
                self.assertEqual(len(pages), 2)
                self.assertEqual(result["answers"]["deps"]["value"], ["task-1", 'a"b', "tests", "t6", "7"])
                self.assertTrue(result["receipt"])
                self.assertEqual((await self.status(client, result))["receipt"], result["receipt"])
        for mode in (None, "native"):
            with self.subTest(mode=mode):
                anyio.run(scenario, mode)

    def test_other_detail_and_prompt_to_form_acknowledgements(self):
        async def scenario():
            async with self.client() as client:
                args = self.args(other_questions())
                form = await self.show(client, self.ask, args)
                blank = await self.reply(client, self.ask, args, form, {"answer": "other", "detail": " "})
                self.assertEqual(blank["pending_part"], "other_text")
                resume = {"session_id": blank["session_id"]}
                detail = await self.show(client, self.resume, resume)
                state = await self.reply(client, self.resume, resume, detail, {"detail": "My own answer"})
                self.assertEqual(state["resolved"]["other_text"], "My own answer")
                second = await self.show(client, self.resume, resume)
                await self.reply(client, self.resume, resume, second, action="cancel")
                prompt = {**resume, "question_id": "q2", "prompt_answer": "blue"}
                third = await self.show(client, self.resume, prompt)
                done = await self.reply(client, self.resume, prompt, third, {"answer": "green", "detail": "note"})
                self.assertEqual(done["resolved"]["id"], "blue")
                self.assertEqual(done["form_resolved"]["note"], "note")
                self.assertEqual(done["state"], "complete")
        anyio.run(scenario)

    def test_unavailable_declined_and_malformed_never_answer(self):
        async def scenario():
            async with self.client(capable=False) as client:
                result = data(await client.call_tool(self.ask, self.args()))
                self.assertEqual(result["transport_outcome"], "unavailable")
                self.assertEqual((result["answers"], result["receipt"]), ({}, None))
            async with self.client() as client:
                for case, kwargs in [("wrong-key", {"content": {"answer": "blue"}, "key": "wrong"}),
                                     ("empty", {"content": {}}), ("declined", {"action": "decline"})]:
                    args = self.args(opening=case)
                    first = await self.show(client, self.ask, args)
                    result = await self.reply(client, self.ask, args, first, **kwargs)
                    self.assertEqual(result["state"], "cancelled" if case == "declined" else "awaiting-chat-answer")
                    self.assertEqual((result["answers"], result["receipt"]), ({}, None))
        anyio.run(scenario)

    def test_approval_bound_to_request_attempt_and_plan(self):
        from aitask_questions import approval
        tasks = self.project / "aitasks"
        tasks.mkdir()
        (tasks / "t42_sample.md").write_text("---\npriority: high\n---\n\nSample\n")
        store = Store(self.state_dir, self.project)

        async def scenario():
            async with self.client() as client:
                args = {"workflow": "t42", "checkpoint": "plan_approved", "opening": "v1",
                        "questions": other_questions()[:1], "artifacts": ["plan.md"]}
                answer = {"answer": "approve", "detail": "none"}
                first = await self.show(client, self.ask, args)
                with self.assertRaises(MCPError):
                    await self.reply(client, self.ask, {**args, "opening": "different"}, first, answer)
                # A response without sealed state cannot open a new occurrence.
                invalid = await client.call_tool(self.ask, {**args, "opening": "unbound"},
                    input_responses={next(iter(first.input_requests)): types.ElicitResult(
                        action="accept", content=answer)}, allow_input_required=True)
                self.assertTrue(invalid.is_error)
                (self.project / "plan.md").write_text("revised")
                stale = await self.reply(client, self.ask, args, first, answer)
                self.assertEqual((stale["state"], stale["receipt"]), ("invalidated", None))
                args["opening"] = "v2"
                second = await self.show(client, self.ask, args)
                done = await self.reply(client, self.ask, args, second, answer)
                replay = await self.reply(client, self.ask, args, second, answer)
                self.assertEqual(replay["receipt"], done["receipt"])
                claim = (store, 42, "plan_approved", done["session_id"], done["receipt"]["id"], "plan.md")
                self.assertEqual(approval.claim(*claim)[0], "claimed")
                self.assertEqual(approval.claim(*claim)[0], "duplicate")
                (self.project / "plan.md").write_text("changed again")
                self.assertEqual(approval.claim(*claim)[0], "stale_approval")
        anyio.run(scenario)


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


CLIPPED = "If choices are cut off, press Esc and answer in chat."


class PlainMultiMCPTests(unittest.TestCase):
    """Plain multi-select replies, on a legacy and on the current protocol.

    call() runs one tool call and answers each form it shows with the next
    scripted reply, as Codex does: text, "ESC", or a callable that may wait.
    """

    PROTOCOLS = ("2025-06-18", "2026-07-28")

    def setUp(self):
        MCPTests.setUp(self)

    def each(self, scenario, timeout="10"):
        async def run(protocol):
            self.forms, self.replies, self.protocol = [], [], protocol

            async def callback(ctx, params):
                return await self.answer(params)
            params = StdioServerParameters(command=sys.executable,
                args=["-m", "aitask_questions.server", "--project", str(self.project),
                      "--state-dir", str(self.project / protocol), "--timeout", timeout,
                      "--multiselect-mode", "text"],
                env={"PYTHONPATH": str(ROOT / ".aitask-scripts")})
            async with stdio_client(params) as (read, write):
                async with ClientSession(read, write, elicitation_callback=callback) as self.session:
                    if protocol == "2026-07-28":
                        await self.session.discover()
                    else:
                        with patch("mcp.client.session.LATEST_HANDSHAKE_VERSION", protocol):
                            await self.session.initialize()
                    self.assertEqual(self.session.protocol_version, protocol)
                    await scenario()
        for protocol in self.PROTOCOLS:
            with self.subTest(protocol=protocol):
                anyio.run(run, protocol)

    async def answer(self, params):
        self.forms.append(params)
        reply = self.replies.pop(0)
        if callable(reply):
            reply = await reply()
        if reply == "ESC":
            return types.ElicitResult(action="cancel")
        return types.ElicitResult(action="accept", content={"answer": reply})

    async def call(self, name, args, *replies):
        self.replies, self.forms = list(replies), []
        result = await self.session.call_tool(name, args, allow_input_required=True)
        while isinstance(result, types.InputRequiredResult):
            (key, request), = result.input_requests.items()
            result = await self.session.call_tool(
                name, args, allow_input_required=True, request_state=result.request_state,
                input_responses={key: await self.answer(request.params)})
        self.assertEqual(self.replies, [])
        return data(result)

    async def ask(self, question, *replies, opening="first"):
        return await self.call("aitask_question_ask", {
            "workflow": "plain", "checkpoint": "multi", "opening": opening,
            "questions": [question]}, *replies)

    async def resume(self, state, *replies, answer=None):
        args = {"session_id": state["session_id"]}
        if answer is not None:
            args.update(question_id="topics", prompt_answer=answer,
                        page_id=state["pending_page"]["page_id"])
        return await self.call("aitask_question_resume", args, *replies)

    def field(self, index=-1):
        return self.forms[index].requested_schema["properties"]["answer"]

    def test_plain_and_json_replies_through_form_and_prompt(self):
        async def scenario():
            for n, (text, value) in enumerate((
                    ("1,3", ["o1", "o3"]), ("all", ["o1", "o2", "o3", "o4", "o5"]), ("none", []),
                    ('{"selected":["o2"],"action":"finish"}', ["o2"]))):
                state = await self.ask(plain(5), text, opening=f"form-{n}")
                self.assertEqual((state["state"], state["answers"]["topics"]["value"]), ("complete", value))
                self.assertEqual((self.field()["title"], self.field()["minLength"]), ("Your answer", 1))
                lines = self.forms[0].message.split("\n")
                self.assertEqual(lines[:4], [CLIPPED, "Choose topics",
                                             "Reply with numbers, for example 1,3. Or: all, none.",
                                             "1. Topic 1: About topic 1"])
                state = await self.ask(plain(5), "ESC", opening=f"prompt-{n}")
                self.assertEqual((state["state"], state["answers"]), ("deferred", {}))
                state = await self.resume(state, answer=text)
                self.assertEqual((state["state"], state["answers"]["topics"]["value"]), ("complete", value))
                self.assertEqual([o["id"] for o in state["resolved"]["selected"]], value)
        self.each(scenario)

    def test_pick_list_for_one_and_two_options(self):
        async def scenario():
            for count, row, value in ((1, "first", ["o1"]), (1, "none", []), (2, "second", ["o2"]),
                                      (2, "both", ["o1", "o2"]), (2, "neither", [])):
                state = await self.ask(plain(count), row, opening=f"{count}-{row}")
                self.assertEqual(state["answers"]["topics"]["value"], value)
                self.assertNotIn("minLength", self.field())
                self.assertEqual(self.forms[0].message.split("\n")[0], CLIPPED)
            self.assertEqual([o["title"] for o in self.field()["oneOf"]],
                             ["Topic 1", "Topic 2", "Both", "Neither"])
            # One option per page cannot be a pick-list: it takes typed replies.
            state = await self.ask(plain(2, page_size=1, allow_early_finish=False), "1", opening="paged")
            self.assertNotIn("oneOf", self.field())
            state = await self.resume(state, "2")
            self.assertEqual(state["answers"]["topics"]["value"], ["o1", "o2"])
        self.each(scenario)

    def test_refused_reply_is_shown_again_in_the_same_call(self):
        async def scenario():
            state = await self.ask(plain(5), "1,9", "1,2")
            self.assertEqual(state["answers"]["topics"]["value"], ["o1", "o2"])
            first, second = (form.message.split("\n") for form in self.forms)
            self.assertEqual(second[0], CLIPPED)
            self.assertTrue(second[1].startswith('Not recorded: "9" is not an option here'), second[1])
            self.assertEqual(second[:1] + second[2:], first)
        self.each(scenario)

    def test_retry_cap_leaves_the_question_open_with_the_reason(self):
        async def scenario():
            state = await self.ask(plain(5), "bad", "bad", "bad", "worse")
            self.assertEqual(len(self.forms), 4)
            self.assertEqual((state["state"], state["transport_outcome"], state["answers"], state["receipt"]),
                             ("awaiting-chat-answer", "invalid_form_response", {}, None))
            self.assertIn('"worse"', state["reason"])
            self.assertEqual((await self.resume(state, answer="2"))["answers"]["topics"]["value"], ["o2"])
        self.each(scenario)

    def test_repeats_share_the_first_deadline(self):
        async def late():
            await anyio.sleep(1.2)
            return "1"

        async def slow_typo():
            await anyio.sleep(1)
            return "bad"

        async def scenario():
            start = time.monotonic()
            state = await self.ask(plain(5), slow_typo, late)
            self.assertLess(time.monotonic() - start, 4)
            self.assertEqual(len(self.forms), 2)
            self.assertEqual((state["state"], state["answers"], state["receipt"]),
                             ("awaiting-chat-answer", {}, None))
            # The legacy server closes the form itself; a current client holds
            # it, so there the store refuses the late reply.
            self.assertEqual((state.get("transport_outcome"), state.get("outcome")),
                             ("timeout", None) if self.protocol == "2025-06-18" else (None, "stale_attempt"))
        self.each(scenario, timeout="2")

    def test_later_page_shows_a_count_and_no_selected_label(self):
        async def scenario():
            lengths = []
            for picks in ("1", "all"):
                state = await self.ask(plain(14), picks, opening=picks)
                await self.resume(state, "ESC")
                message = self.forms[0].message
                self.assertEqual(message.split("\n")[0], CLIPPED)
                self.assertIn(f"Selected so far: {1 if picks == '1' else 6}.", message)
                for n in range(1, 7):
                    self.assertNotIn(f"About topic {n}\n", message + "\n")
                lengths.append(len(message))
            self.assertEqual(*lengths)
        self.each(scenario)

    def test_esc_on_page_two_then_a_reply_in_chat(self):
        async def scenario():
            question = plain(14)
            question["options"][8]["description"] = "long " * 300
            state = await self.resume(await self.ask(question, "2"), "ESC")
            self.assertEqual(state["state"], "deferred")
            page = state["pending_page"]
            self.assertEqual(page["selected_so_far"], ["o2"])
            self.assertEqual(page["choices"][2], "9. Topic 9: " + ("long " * 300).strip())
            self.assertIn("Your earlier picks stay.", page["how_to_answer"])
            state = await self.resume(state, "none", answer="7,9")
            self.assertEqual([o["label"] for o in state["resolved"]["selected"]],
                             ["Topic 2", "Topic 7", "Topic 9"])
            self.assertEqual(state["answers"]["topics"]["value"], ["o2", "o7", "o9"])
        self.each(scenario)

    def test_refused_prompt_reply_gives_the_reason_and_the_choices(self):
        async def scenario():
            state = await self.ask(plain(5), "ESC")
            state = await self.resume(state, answer="1-3")
            self.assertEqual((state["outcome"], state["answers"]), ("invalid_prompt_answer", {}))
            self.assertIn('"1-3" is a range, list each number', state["reason"])
            self.assertEqual(len(state["pending_page"]["choices"]), 5)
        self.each(scenario)


if __name__ == "__main__":
    unittest.main()
