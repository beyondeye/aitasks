"""STDIO MCP server: durable attended questions with timeout → prompt → resume recovery."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import time
import uuid

import anyio
from mcp.server import MCPServer
from mcp.server.mcpserver import Context, RequestStateSecurity
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import (ElicitRequest, ElicitRequestFormParams, ElicitResult,
                       InputRequiredResult, ToolAnnotations)

from . import owner, selection
from .errors import QuestionError, ReplyRefused
from .store import (DETAIL_FIELD, OTHER_ID, TEXT_LIMIT, Store, choice_options,
                    other_option)


# Clients may truncate instructions: the whole unanswered-question rule must fit
# in the first 512 characters (tests pin this).
INSTRUCTIONS = """Attended aitasks workflow questions. NEVER use for sandbox, command or \
security permissions. If a result's state is not `complete` (timeout, \
awaiting-chat-answer, unavailable, deferred) the question is UNANSWERED: do not \
pick a default, infer consent, skip it or do dependent work. Tell the user the pending \
question and its choices in plain prose, END YOUR TURN and wait; never poll. When their \
next message clearly answers it, call aitask_question_resume with session_id, \
question_id and their exact text.
If a tool call ends without a session ID, use aitask_question_outstanding once
with workflow and run (if applicable). Match checkpoint and opening exactly.
Check that session with aitask_question_status once. Never guess, re-open or
cancel a live attempt. If one is live, report it and end the turn. Allow its
deadline to expire and check on later user contact before chat recovery.
A status request or unrelated steering is not an answer; use aitask_question_status \
to recover context. Resume shows the remaining questions as forms and never repeats an \
accepted one. For a multi question relay every line of pending_page.choices and \
how_to_answer, and forward the user's exact words. A complete result carries a receipt. Before the action the answers \
permit, call aitask_question_consume with that receipt and a stable name for the \
action; proceed only on `claimed`, and on `duplicate` only after checking the action \
is not already done. `stale_approval` or `conflict` means ask again with a new \
opening. Approval gates and the reviewed commit are different: the gate scripts claim \
those receipts (aitask_gate_record.sh approval=..., aitask_gate.sh commit-approved); \
never run git commit for a reviewed change yourself. Never invent answers.
A choice with allow_other also offers Other: record the user's own words with \
aitask_question_resume as_other=true (exact text), never as a listed option, and relay \
any note a listed answer carries."""

SERVER_NAME = "aitask_questions"
MAX_TIMEOUT = 900


# Page 2 of an allow_other choice. Codex cannot submit a blank optional text
# field, so this page is required and a listed option is confirmed with "none"
# (wording verified live: aidocs/codeagents/codex_questions_prototype.md).
DETAIL_TITLE = "Notes or your own answer"
DETAIL_HINT = ("If you picked a listed option, enter a note or type none to continue. "
               "If you picked Other, enter your own answer.")
OTHER_TITLE = "Your own answer"

# Codex clips a form taller than its pane and cannot scroll it, so this is the
# first line of a multi-select form. Esc defers the question (it stays open);
# F6 would cancel it for good.
CLIPPED_HINT = "If choices are cut off, press Esc and answer in chat."
MAX_REPEATS = 3  # how often one form is shown again after a refused reply


def multi_text_form(question, page, problem=None):
    """One multi page as a pick-list or a one-line reply. It shows how many
    options are selected, never which, so it does not grow with the picks."""
    lines = [CLIPPED_HINT]
    if problem:
        lines.append(f"Not recorded: {problem}.")
    lines.append(question["text"])
    answer = {"type": "string", "title": "Your answer"}
    rows = selection.pick_list(question, page)
    if rows:
        answer["oneOf"] = [{"const": value, "title": title} for value, title, _ in rows]
    else:
        lines.append(page["how_to_answer"])
        answer["minLength"] = 1
    lines += page["choices"]
    return "\n".join(lines), {"type": "object", "properties": {"answer": answer}, "required": ["answer"]}


def multi_text_value(question, page, answer):
    """A picked row as its submission; anything else is the user's typed reply."""
    return next((submission for value, _, submission in selection.pick_list(question, page)
                 if value == answer), answer)


def form(question, page=None, multi_mode="native", part=None, problem=None):
    if question["kind"] == "multi" and multi_mode == "text":
        return multi_text_form(question, page, problem)
    if question["kind"] == "multi":
        message = (f"{question['text']}\nPage {page['index'] + 1}/{page['page_count']}. "
                   f"Selected so far (exact IDs): {page['selected_so_far']}\n" +
                   "\n".join(f"{o['id']} — {o['label']}: {o['description']}" for o in page["options"]) +
                   "\nNext saves this page and advances. Finish saves this page and completes. "
                   "All selects the entire original candidate set. None clears the entire selection. "
                   "All/None require no individually selected items.")
        properties = {
            "selected": {"type": "array", "title": "Select items on this page",
                         "minItems": 0, "maxItems": len(page["options"]),
                         "items": {"anyOf": [{"const": o["id"], "title": o["label"]} for o in page["options"]]}},
            "action": {"type": "string", "title": "Page action",
                       "oneOf": [{"const": a, "title": a.capitalize()} for a in page["actions"]]}}
        return message, {"type": "object", "properties": properties, "required": list(properties)}
    if part == "other_text":
        detail = {"type": "string", "title": OTHER_TITLE, "description": question["text"],
                  "minLength": 1, "maxLength": TEXT_LIMIT}
        return (f"You chose Other for: {question['text']}\nType your answer.",
                {"type": "object", "properties": {DETAIL_FIELD: detail}, "required": [DETAIL_FIELD]})
    prop = {"type": "string", "title": question["id"], "description": question["text"]}
    message = question["text"]
    if question["kind"] == "choice":
        options = choice_options(question)
        prop["oneOf"] = [{"const": o["id"], "title": o["label"]} for o in options]
        message += "\n" + "\n".join(f"{o['label']}: {o['description']}" for o in options)
    else:
        prop.update(minLength=1, maxLength=20000)
    if other_option(question):
        detail = {"type": "string", "title": DETAIL_TITLE, "description": DETAIL_HINT,
                  "minLength": 1, "maxLength": TEXT_LIMIT}
        return (message + "\n" + DETAIL_HINT,
                {"type": "object", "properties": {"answer": prop, DETAIL_FIELD: detail},
                 "required": ["answer", DETAIL_FIELD]})
    return message, {"type": "object", "properties": {"answer": prop}, "required": ["answer"]}


def well_formed(content, schema):
    """A form reply's shape: only schema properties, every required one, and
    a string detail. Values are checked by the store (validate_answer,
    selection.parse_reply); a native multi-select sends an array."""
    return (isinstance(content, dict) and set(content) <= set(schema["properties"])
            and set(schema["required"]) <= set(content)
            and isinstance(content.get(DETAIL_FIELD, ""), str))


def build_server(store, timeout, multi_mode="native"):
    # The SDK binds the sealed state to the tool and its arguments under a
    # process-local key. Its default 600s lifetime is shorter than MAX_TIMEOUT.
    server = MCPServer(SERVER_NAME, version="1.0.0", instructions=INSTRUCTIONS,
                       request_state_security=RequestStateSecurity.ephemeral(ttl=MAX_TIMEOUT + 60))
    process_instance = uuid.uuid4().hex
    writes = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=False,
                             open_world_hint=False)

    async def retry(ctx):
        # A retry repeats the original arguments, including any chat answer
        # or withdrawal. Route it here before executing either tool's effects.
        if not ctx.request_state:
            raise ToolError("form responses require the original request state")
        saved = json.loads(ctx.request_state)
        return await present(saved["session"], ctx, saved["resolution"], saved)

    async def present(session_id, ctx, resolution=None, saved=None):
        shown = await exchange(session_id, ctx, resolution, saved)
        if not resolution or isinstance(shown, InputRequiredResult):
            return shown
        # Preserve acknowledgements for both the prompt and the next form.
        if shown.get("resolved"):
            shown["form_resolved"] = shown["resolved"]
        return {**shown, "resolved": resolution}

    async def exchange(session_id, ctx, resolution, saved):
        capabilities = ctx.client_capabilities
        info = {"protocol": ctx.request_context.protocol_version,
                "elicitation": capabilities.elicitation.model_dump(mode="json", by_alias=True)
                if capabilities and capabilities.elicitation is not None else None,
                "process_instance": process_instance, "pid": os.getpid(),
                "server_timeout_seconds": timeout}
        modern = info["protocol"] >= "2026-07-28"
        started = (store.resume_attempt(session_id, saved["attempt"]) if saved else
                   store.begin(session_id, timeout, client_wait=modern))
        if started.get("outcome") != "started":
            return started
        attempt_id = started["attempt"]["id"]
        elicitation = capabilities.elicitation if capabilities else None
        # An empty elicitation capability is legacy form support (2025-06-18).
        supports_form = elicitation is not None and (
            elicitation.form is not None or not elicitation.model_dump(exclude_none=True))
        if not supports_form:
            store.transport_event(session_id, attempt_id, info)
            return {**store.fail(session_id, attempt_id, "unavailable"), "transport": info}
        question = started["question"]
        page = started["pending_page"]
        info["question_kind"] = question["kind"]
        info["multi_mode"] = multi_mode if question["kind"] == "multi" else None
        if question["kind"] == "multi" and multi_mode == "native" and info["protocol"] < "2025-11-25":
            store.transport_event(session_id, attempt_id, info)
            return {**store.fail(session_id, attempt_id, "unsupported_shape"), "transport": info}
        part = started.get("pending_part")
        page_id = page["page_id"] if page else None
        binding = {"session": session_id, "attempt": attempt_id, "question": question["id"],
                   "part": part, "page": page_id}
        if saved and any(saved[k] != v for k, v in binding.items()):
            raise ToolError("form no longer matches its original question")
        text_multi = question["kind"] == "multi" and multi_mode == "text"
        start = saved["start"] if saved else time.monotonic()
        refused = saved["refused"] if saved else 0
        message, schema = form(question, page, multi_mode, part)
        if not saved:
            store.transport_event(session_id, attempt_id, info)

        def ask_modern():
            request = ElicitRequest(params=ElicitRequestFormParams(
                message=message, requested_schema=schema))
            state = json.dumps({**binding, "start": start, "resolution": resolution, "refused": refused})
            return InputRequiredResult(input_requests={attempt_id: request}, request_state=state)

        try:
            if modern and not saved:
                return ask_modern()
            while True:
                if saved:
                    replies = ctx.input_responses or {}
                    if set(replies) != {attempt_id} or not isinstance(replies[attempt_id], ElicitResult):
                        raise QuestionError("expected one elicitation reply for this attempt")
                    response = replies[attempt_id]
                else:
                    # Every repeat shares the first form's deadline.
                    with anyio.fail_after(start + timeout - time.monotonic()):
                        response = await ctx.request_context.session.elicit_form(
                            message, schema, related_request_id=ctx.request_id)
                if response.action == "cancel":
                    result = store.cancel(session_id, defer=True, attempt_id=attempt_id)
                    break
                if response.action == "decline":
                    result = store.cancel(session_id, attempt_id=attempt_id)
                    break
                if not well_formed(response.content, schema):
                    result = store.fail(session_id, attempt_id, "invalid_form_response")
                    break
                content = response.content
                if text_multi:
                    value, text = multi_text_value(question, page, content["answer"]), None
                elif question["kind"] == "multi":
                    value, text = content, None
                elif part == "other_text":
                    value, text = OTHER_ID, content[DETAIL_FIELD]
                else:
                    value, text = content["answer"], content.get(DETAIL_FIELD)
                try:
                    result = store.submit(session_id, question["id"], value,
                                          "mcp_form", attempt_id, page_id,
                                          text=text)
                    break
                except ReplyRefused as exc:
                    # Nothing was recorded and the attempt still stands: show
                    # the same page again with the reason, within its deadline.
                    if not text_multi:
                        raise
                    if refused >= MAX_REPEATS:
                        result = {**store.fail(session_id, attempt_id, "invalid_form_response"),
                                  "reason": str(exc)}
                        break
                    refused += 1
                    message, schema = form(question, page, multi_mode, part, str(exc))
                    if saved:
                        return ask_modern()
        except TimeoutError:
            result = store.fail(session_id, attempt_id, "timeout")
        except anyio.get_cancelled_exc_class():
            # Outer tool cancellation can prevent a response; state still survives.
            store.fail(session_id, attempt_id, "transport_cancelled")
            raise
        except QuestionError:
            result = store.fail(session_id, attempt_id, "invalid_form_response")
        except Exception as exc:
            # Avoid emitting exception text, which may include a client's payload.
            result = store.fail(session_id, attempt_id, "transport_failure")
            info["error_type"] = type(exc).__name__
        info["elapsed_seconds"] = round(time.monotonic() - start, 3)
        store.transport_event(session_id, attempt_id, info)
        return {**result, "transport": info}

    @server.tool(annotations=writes)
    async def aitask_question_ask(workflow: str, checkpoint: str, opening: str,
                                  questions: list[dict], ctx: Context,
                                  artifacts: list[str] | None = None,
                                  deleted: list[str] | None = None,
                                  run: str = "", merge_source: str = "",
                                  merge_into: str = "") -> dict | InputRequiredResult:
        """Open an attended question occurrence and show its first unanswered form.

        questions: [{id,text,kind:'choice'|'text'|'multi',options:[{id,label,description}]}].
        A choice may set allow_other: true. The server then adds an Other
        option (id "other"; no caller option may be named other) and a second
        required page, "Notes or your own answer": for Other the user's own
        answer (stored as other_text), for a listed option a note or "none".
        opening is a durable retry key for THIS occurrence, never question wording.
        Revisions/re-review require a new opening. artifacts are local relative
        paths to bind (including plans); deleted are relative paths the reviewed
        change removes (a rename: old path in deleted, new path in artifacts).
        run names this skill run so another session's same question is left
        alone; omit it when workflow is a task (t<id>). Multi supports page_size (default 6),
        min_selected (default 0), max_selected and allow_early_finish (default true).
        Multi is shown one page per form with numbered options, or as a pick-list for
        one or two options; see pending_page (choices, how_to_answer).
        A merge_approved checkpoint binds no files: pass merge_source (the branch
        being merged) and merge_into (the branch it lands on) instead.
        One form per call. Follow next_action. Never ask for security permissions.
        """
        if ctx.request_state is not None or ctx.input_responses is not None:
            return await retry(ctx)
        action = ({"source": merge_source, "destination": merge_into}
                  if merge_source or merge_into else None)
        state = store.open(workflow, checkpoint, opening, questions, artifacts or [], deleted or [],
                           run, action)
        return await present(state["session_id"], ctx)

    @server.tool(annotations=writes)
    def aitask_question_status(session_id: str) -> dict:
        """Recover the current question and accepted answers; may invalidate stale state.

        After timeout end the turn; do not poll this tool waiting for an answer.
        """
        return store.status(session_id)

    @server.tool(annotations=writes)
    def aitask_question_outstanding(workflow: str = "", run: str = "") -> dict:
        """List this project's unanswered or unconsumed occurrences (optionally one workflow/run).

        After a lost ask match the original checkpoint and opening. After a
        restart match the checkpoint and run. Never guess or cancel a live form.
        """
        return store.outstanding(workflow or None, run or None)

    @server.tool(annotations=writes)
    async def aitask_question_resume(session_id: str, ctx: Context,
                                     question_id: str | None = None,
                                     prompt_answer: str = "",
                                     page_id: str | None = None,
                                     as_other: bool = False,
                                     back_to_choices: str = "") -> dict | InputRequiredResult:
        """Resume same occurrence; optionally reconcile an explicit USER prompt answer.

        Supply both question_id and exact prompt_answer only for a message clearly
        answering that question. Status requests/unrelated steering are not answers.
        Free-text intent is model-associated, not authenticated. Never fabricate it.
        Pass the user's text unchanged. Choice matching tries exact ids and
        labels, then normalized ids and labels. Only if neither tier matches
        does it try the beginning of a unique label. Start at its first word
        and skip only a/an/the/and/to/of between matched words. Any abbreviated
        word must contain at least one visible letter. The reply must contain
        a visible letter or number. Punctuation and symbols left after
        normalization are part of the word match. Typos and extra words
        prevent a match.
        Ambiguity in any tier refuses the reply.
        An accepted choice returns resolved {id, label, match}: tell the user
        which option was recorded ("Recorded: <label>"). invalid_prompt_answer
        reason gives each choice's label and, when typing the label would pick
        another choice, (reply "<x>"): re-ask relaying exactly those replies.
        A choice marked "no typed reply selects it" needs the form: resume with
        no answer.
        Without an answer, re-present the next pending form (also resumes defer).
        With an accepted answer, show the next question. Conflict/stale/ambiguous
        answers stay stopped. Prior accepted questions are never repeated.
        For multi, also provide pending_page.page_id and forward the user's exact
        words ("1,3", "all", "none", an option name): never convert them to ids or
        JSON. Before asking, relay EVERY line of pending_page.choices, with its
        number and full description, then how_to_answer, unshortened: all and none
        cover this page only, "all pages" the whole question. Never infer an empty
        selection from no input. An accepted page returns resolved {question_id,
        finished, selected}: tell the user which labels are recorded so far.
        allow_other choices: as_other=true records prompt_answer verbatim as
        the user's OWN answer (Other), with no option matching. Use it only
        when the message gives their own answer, or answers pending_part
        "other_text"; a question or clarification is not one. Unmarked text
        matching no option is refused, never taken as Other. While
        pending_part is "other_text" only as_other answers. back_to_choices
        names the question (its id) whose Other the user wants to swap for a
        listed option; it re-offers the choices, keeping earlier answers.
        Echo "Recorded: Other — <text>", or the label and any note.
        When the next form is answered in the same call, `form_resolved`
        carries it: echo it (and its note) too.
        """
        if ctx.request_state is not None or ctx.input_responses is not None:
            return await retry(ctx)
        # SDK 2.3.0 pre-parses JSON strings for union annotations. Keep this
        # plain str so exact user text (including duplicate JSON keys) reaches
        # our own validator unchanged. question_id signals answer presence.
        # back_to_choices is a plain str for the same reason: a question id
        # such as "null" must reach the store as that string ("" = absent).
        if question_id is None and prompt_answer != "":
            raise QuestionError("supply question_id and prompt_answer together")
        if as_other and question_id is None:
            raise QuestionError("as_other needs question_id and prompt_answer")
        if back_to_choices != "":
            if question_id is not None and question_id != back_to_choices:
                return {**store.status(session_id), "outcome": "invalid_request",
                        "reason": "back_to_choices and question_id name different questions",
                        "next_action": "end_turn_and_clarify_pending_question"}
            try:
                store.back_to_choices(session_id, back_to_choices)
            except QuestionError as exc:
                return {**store.status(session_id), "outcome": "invalid_request",
                        "reason": str(exc), "next_action": "end_turn_and_clarify_pending_question"}
        resolution = None
        if question_id is not None:
            try:
                result = store.submit(session_id, question_id, prompt_answer,
                                      "codex_prompt_model_forwarded", page_id=page_id,
                                      as_other=as_other)
            except QuestionError as exc:
                return {**store.status(session_id), "outcome": "invalid_prompt_answer",
                        "reason": str(exc), "next_action": "end_turn_and_clarify_pending_question"}
            if result.get("outcome") not in {"accepted", "duplicate"}:
                return result
            resolution = result.get("resolved")
        return await present(session_id, ctx, resolution)

    @server.tool(annotations=writes)
    def aitask_question_cancel(session_id: str, defer: bool = False) -> dict:
        """Explicitly cancel or defer. Neither supplies answers or permits workflow work.

        Defer can be resumed explicitly. Cancel requires a new occurrence.
        """
        return store.cancel(session_id, defer)

    @server.tool(annotations=writes)
    def aitask_question_consume(session_id: str, receipt_id: str, consumer: str) -> dict:
        """Claim a complete receipt for ONE dependent action, immediately before it.

        consumer is a stable name for that action (e.g. 't42:archive'). Not for
        approval gates or the reviewed commit: the gate scripts claim those.
        claimed: proceed. duplicate: this action already claimed it; verify the
        action is not already done before repeating it. conflict/stale_approval:
        do not proceed; the bound files changed or the receipt is not current,
        so ask again under a new opening. Unanswered sessions never claim.
        """
        return store.consume(session_id, receipt_id, consumer)

    @server.tool(annotations=writes)
    def aitask_question_acknowledge(session_id: str, consumption_id: str) -> dict:
        """Record that the claimed action is done (history only; idempotent)."""
        return store.acknowledge(session_id, consumption_id)

    return server


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--state-dir", type=Path, required=True)
    parser.add_argument("--timeout", type=float, default=20)
    parser.add_argument("--multiselect-mode", choices=["native", "text"], default="native")
    args = parser.parse_args()
    if not 0.05 <= args.timeout <= MAX_TIMEOUT:
        parser.error(f"--timeout must be 0.05..{MAX_TIMEOUT} seconds")
    store = Store(args.state_dir, args.project, owner=owner.describe())
    build_server(store, args.timeout, args.multiselect_mode).run(transport="stdio")


if __name__ == "__main__":
    main()
