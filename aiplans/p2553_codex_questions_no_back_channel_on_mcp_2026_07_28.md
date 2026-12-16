---
Task: t2553_codex_questions_no_back_channel_on_mcp_2026_07_28.md
Base branch: main
Output branch: main
---

# Restore Codex question forms on MCP 2026-07-28

The local Python MCP 2.3.0 client reproduced `NoBackChannelError` over STDIO with
form and URL support advertised. The existing 2025-06-18 compatibility test passed.
The legacy tests use `initialize()`. Modern clients use `discover()` and return
the answer in a second call to the same tool.

## Implementation

1. Extend the STDIO harness in `tests/test_aitask_questions_mcp.py` to assert
   the negotiated version and explicitly drive both rounds on 2026-07-28.
   Reproduce the failure with a fresh choice and a subsequent text question.
2. In `.aitask-scripts/aitask_questions/server.py`, keep capability and schema
   checks shared. Start one durable attempt per form. Use the existing
   `elicit_form` path on legacy connections. On modern connections return one
   `InputRequiredResult` containing the form, keyed by attempt. Use SDK-sealed
   request state bound to the original tool arguments, session, question,
   attempt, part and page. Cover the full supported timeout range (up to 900 s).
3. Dispatch retries before opening a session, applying a chat answer, withdrawing
   Other or starting another attempt. Verify the response key and type against
   the live store state. Share the existing response validation, submission,
   cancel, decline and failure handling. Preserve both prompt and form
   acknowledgements on resume. Keep artifact and deadline checks in the store.
   Never let late or mismatched replies answer or cancel a newer attempt.
4. Preserve transport diagnostics without logging payloads. Document modern
   client-owned wait time and durable recovery in `aidocs/codeagents/codex_questions.md`.
   Record observed protocol versions and live results separately from SDK tests.

### Post-phase (risk mitigations)

1. [restart_during_form] Stop the modern STDIO process with a form outstanding.
   Start a new process against the same store, replay the previous reply and
   verify that no answer or receipt is issued. Recover the pending question
   through chat, then check that there is exactly one answer and one receipt.

## Verification

- Run the question suites with the installed SDK. Cover 2026-07-28 choice,
  text, Other, notes, paged selections, chat-to-form resume, cancellation,
  decline, malformed and unsupported input, no reply, expiry and chat recovery.
  Verify artifact changes invalidate approvals and replay cannot grant a second
  receipt or advance a different question or page.
- Keep the explicit 2025-06-18 text adapter and native rejection tests passing.
  Check the legacy handshake suite and record its actual negotiated version.
- Use a fresh Codex CLI 0.177.3 server process for an attended smoke test.
  Verify a choice displays, resolves once and resume displays the next form.
  Check protocol and answer source in the transport history. Report any gap in
  observed client behavior separately.

## Risk

### Code-health risk: medium
- Re-entering a tool could repeat a prompt submission or consume a different page. Check the original attempt before any mutation and exercise replay across processes. · severity: medium · → mitigation: inline post-phase restart_during_form

### Goal-achievement risk: low
- A restarted server cannot read the previous process's sealed state. The recovery test verifies the question stays answerable in chat. · severity: low · → mitigation: inline post-phase restart_during_form

### Planned mitigations
- timing: post-phase | name: restart_during_form | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: replay and loss of recovery after a restart | desc: Restart during a form, reject the previous reply and verify chat completes the question exactly once.
