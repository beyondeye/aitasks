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

An isolated store check also reproduced a lost-call gap. An expired attempt
remained pending on disk. Listing outstanding sessions refreshed it to
`awaiting-chat-answer` without a waiting owner. Only a targeted status call
made it visible to the monitor. A modern initial call can end without ever
delivering a session ID to the agent.

Deferring one attempt and starting another under the same opening before
discovery showed that the listed ID can already belong to a replacement.
Failing the listed attempt dismissed the new form. Discovery followed by
status alone preserved the new answer in both orderings.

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
4. Make no-reply recovery work without a second tool round or a known session
   ID. In `.aitask-scripts/aitask_questions/store.py`, retain the serving
   process identity privately for an outstanding modern attempt. On deadline
   expiry preserve that owner for chat fallback, even when a listing triggers
   refresh. A listing must never assign its own process to another session.
   In `waiting.py`, let the read-only monitor recognize the same expiry before
   a store refresh. Preserve live-process, pane and detached-client checks.
   Exclude active forms, dead owners, completed and invalidated sessions.
5. Define one-shot lost-call recovery in the server instructions and
   `.agents/skills/codex_tool_mapping.md`. If the call ends without a session
   ID, use `aitask_question_outstanding` with workflow and run when applicable.
   Match checkpoint and the original opening (expose the opening on listing
   rows to distinguish a newer occurrence). Never guess on a missing, retired
   or ambiguous match. Use one targeted `aitask_question_status` on the matched
   session to check freshness and associate the recovering server with a
   waiting question. Discovery identifies an occurrence only. An attempt ID
   learned from discovery or status cannot establish which form was lost.
   Keep the existing status API. Neither discovery nor status may fail,
   defer, cancel, resubmit, extend or otherwise alter a live attempt.
   Respect a concurrent answer, invalidation or cancellation. For a live
   attempt report the pending session and end the turn without inviting a
   competing chat answer. Let its own deadline expire naturally. On later
   user contact check the current state once before resuming. A replacement
   has its own deadline. Never use the earlier deadline to force fallback.
   On fallback, present the recovered question, choices and session ID in chat,
   end the turn and resume only on an explicit reply. Never poll or re-open
   the question to discover its ID. If the server is unavailable, keep the
   question unanswered and recover when it becomes reachable.
6. Preserve transport diagnostics without logging payloads. Document the
   client-owned wait, deadline, discovery procedure and monitor behavior in
   `aidocs/codeagents/codex_questions.md`. A server that has already returned
   cannot force a client to retry or send a timeout response on the old call.
   Record observed protocol versions and live results separately from SDK tests.

### Post-phase (risk mitigations)

1. [restart_during_form] Stop the modern STDIO process with a form outstanding.
   Start a new process against the same store, replay the previous reply and
   verify that no answer or receipt is issued. Use the lost-call procedure
   below to discover the session from caller inputs alone. Verify the dead
   process is absent from the monitor and the new process appears after
   targeted recovery following natural expiry. Answer in chat and check for
   one answer and one receipt.

## Verification

- Blocking no-reply test on 2026-07-28 STDIO in `tests/test_aitask_questions_mcp.py`.
  Abandon the first result without retrying. Use a second checkpoint as a
  distractor. The recovery code may use only the original caller inputs and
  public MCP results. Never get a session ID by reading SQLite, inspecting
  monitor output, decoding request state or retaining a harness-only ID.
  Verify no monitor indication before expiry and a live waiting indication
  after expiry, before any follow-up call. Discover the session by workflow,
  run where applicable, checkpoint and opening. Verify listing preserves
  visibility and targeted status returns the pending question without an
  answer or receipt. Confirm explicit chat recovery clears the indicator and
  a late form cannot change the answer. Exercise ownership isolation and
  stale or mismatched occurrences in `tests/test_aitask_questions.py`.
- Blocking replacement race on modern STDIO. Abandon attempt A, defer it
  and let another caller start B for the same session, opening, question,
  part and page. Run both orderings, with B starting **before discovery**
  and **between discovery and targeted status**. Keep the recovery caller
  blind to A's and B's returned request state. Verify discovery and status
  preserve B's identity and deadline, with no chat fallback or receipt.
  A late response to A must leave B live. B's legitimate response must
  succeed exactly once. Separately check that an abandoned attempt with
  no replacement survives early discovery and reaches chat fallback only
  at its own deadline.
- Run the question suites with the installed SDK. Cover 2026-07-28 choice,
  text, Other, notes, paged selections, chat-to-form resume, cancellation,
  decline, malformed and unsupported input, no reply, expiry and chat recovery.
  Verify artifact changes invalidate approvals and replay cannot grant a second
  receipt or advance a different question or page.
- Follow-up verification on 2026-07-28 STDIO in the same suite. Exercise the
  production launcher's default text mode with `AIT_QUESTIONS_MULTISELECT`
  unset and explicitly exercise native mode. Assert the emitted schemas.
  Send JSON in the text `answer` field and arrays plus action in native mode.
  Drive both `next` and `finish` through modern form responses in each mode.
  Check page identity changes, accumulated choices, final candidate order
  and exactly one receipt. Keep the older text and native tests independent.
- Keep the explicit 2025-06-18 text adapter and native rejection tests passing.
  Check the legacy handshake suite and record its actual negotiated version.
- Use a fresh Codex CLI 0.177.3 server process for an attended smoke test.
  Verify a choice displays, resolves once and resume displays the next form.
  Check protocol and answer source in the transport history. Report any gap in
  observed client behavior separately.

## Risk

### Code-health risk: medium
- Re-entering a tool could repeat a prompt submission or interrupt a replacement form. Bind retries to the original attempt, leave live attempts untouched during discovery and test both replacement orderings and cross-process replay. · severity: medium · → mitigation: inline post-phase restart_during_form

### Goal-achievement risk: medium
- A client may never retry, and a restarted server cannot read the previous process's sealed state. Verify discovery from caller inputs, correct monitor ownership and exactly-once chat recovery with and without restart. · severity: medium · → mitigation: inline post-phase restart_during_form

### Planned mitigations
- timing: post-phase | name: restart_during_form | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: replay and loss of recovery after a restart | desc: Restart during a form, reject the previous reply and verify chat completes the question exactly once.

## Post-Review Changes

### Change Request 1 (2026-12-16 12:26)
- The user reported that a stale reply took ownership of a deferred or expired replacement. Reproduced with two STDIO servers. In `store.py`, callbacks can claim a wait only for their own current attempt. Targeted status still recovers an abandoned wait. Added coverage in `tests/test_aitask_questions_mcp.py` that closes the stale sender and checks the surviving owner.
- Confirmed the padded text limit issue on both old and new transports. Follow-up t2557 contains the candidate fix and regression tests.
- Updated monitor ownership guidance in `aidocs/codeagents/codex_questions.md`.

### Change Request 2 (2026-12-16 12:55)
- The user reported loss of legacy timeout ownership when another process expires the form first. Reproduced the race, preserved the original serving identity for both transports in `store.py` and limited pre-refresh expiry detection in `waiting.py` to client-held forms.
- Added a deterministic concurrent listing regression with legacy monitor timing checks in `tests/test_aitask_questions_mcp.py`, checked modern expiry and stale callbacks in `tests/test_aitask_questions.py` and documented both paths in `aidocs/codeagents/codex_questions.md`.

## Final Implementation Notes

- **Actual work done** — Implemented the MCP 2026-07-28 two-call form exchange alongside the legacy back channel. Bound retries to their original attempt and page, documented recovery from the original caller inputs and tested both replacement orderings. Completed the inline restart mitigation.
- **Deviations from plan** — Extended attempt ownership to legacy forms after reproducing the concurrent timeout race. The live Codex CLI 0.177.3 test used a local scripted provider and scripted terminal input. The real client displayed the choice and resumed text form, and the private store recorded two form acceptances and one receipt.
- **Issues encountered** — A stale callback could move a wait, and a listing could clear the attempt before the serving process handled its timeout. The two regression tests exercise both interleavings.
- **Key decisions** — Discovery never changes a live attempt. Only the current form's own deadline expires it. The monitor can recognize expired client-held forms before a write. Targeted recovery still works after a restart.
- **Verification** — 127 question tests, 33 registration checks and 193 setup checks passed. Covered 2025-06-18, 2025-11-25 and 2026-07-28 STDIO, including the production text JSON adapter and native pagination on the modern protocol.
- **Documentation review** — `aidocs/codeagents/codex_questions.md` level=ok, prose=ok, reader=not-run(not-beginner), claims=ok. No unresolved findings or deleted pages. Unrelated documentation excluded by user decision.
- **Upstream defects identified:**
  - .aitask-scripts/aitask_questions/store.py:337 — Text validation measures trimmed length but persists the original string. Tracked in t2557 with an isolated, tested patch.
