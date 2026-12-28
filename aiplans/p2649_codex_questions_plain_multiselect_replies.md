---
Task: t2649_codex_questions_plain_multiselect_replies.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2649: plain replies and a pick-list for Codex multi-select questions

## Context

A multi-select question in Codex currently asks the user to type JSON with exact option ids into a one-line field. The JSON is ours, not Codex's: `form()` in `aitask_questions/server.py` renders it and `selection.parse_submission` accepts nothing else. In the local store, 11 multi-select questions were opened and none was completed.

After this change, a question with one or two options is a pick-list. Longer questions list numbered options and accept replies such as `1,3`, `all` or `none`, both in the form and at the prompt.

Findings that shape the plan (Codex source at the installed 0.179.0, not yet confirmed live):

- A form that is taller than the pane is cut at the bottom, with no scrolling. Pages must stay, "how to answer" must come **before** the options, and the user needs a visible way out when choices are cut off.
- Every form with a field now ends in `enter to submit | f6 to decline | esc to cancel`. The `codex_mcp_form` pattern requires the older footer without the middle part, so the monitor probably misses **all** our forms on 0.179.0. Keeping the new shapes detected requires fixing this.
- Codex repeats the input-request loop within one tool call, up to a fixed limit. A form can therefore be shown again after a typo.

## Decisions

### Reply rules

One parser serves the form and `prompt_answer`. The order is:

1. Text that starts with `{` goes to today's JSON parser, unchanged.
2. The reply words (table below), compared without case, quotes or trailing punctuation.
3. Numbers: `1,3`, `1 3`, `1, 2 and 3`. A number in the question's range **always** means the list number.
4. Names: an exact id or label, then the same compared by `_normalize`. Names are separated by commas, semicolons or newlines. There is no word-start matching.

| Reply | Meaning |
|---|---|
| `all` | every option on this page; earlier picks stay |
| `none` | nothing on this page; earlier picks stay. On a single page this is the explicit empty selection |
| `done` | nothing more, finish now. Only from page 2 onward and only when early finish is allowed |
| `all pages` | every option on every page, then finish. Only when there is more than one page |
| `both` / `neither` | same as `all` / `none` when the question has exactly two options on a single page, because the pick-list shows these words |

`all pages` is compared as one whole reply, before the reply is split into entries, so it is never read as `all` plus an unknown word. `everything` is not a reply word: it is refused like any unknown entry, and the reason names `all` and `all pages`.

**Instructions shown on a multi-page question** always state the scope. For example, on page 2 of 3:

```
Options 7-12 of 14. Selected so far: 2.
Reply with numbers, for example 7,9.
On this page only: all or none. Your earlier picks stay.
Whole question: all pages selects all 14 and finishes; done finishes with what you have selected.
```

A single page shows only: `Reply with numbers, for example 1,3. Or: all, none.` Words that would not be accepted (by min/max, or `done` on page 1) are left out. The same text goes to the agent as `how_to_answer`, so a reply at the prompt has the same scope wording.

**Precedence:** a list number or reply word wins over an option with that id or label (`2`, `all`, `none`, `done`, `all pages`). Such an option is picked by its own number, and the form says so when a clash exists. A number outside the question's range may still name an option.

**Refused, with nothing recorded:**
- a blank reply;
- an unknown entry, or a name that matches two options;
- the same option given twice;
- a number or name from another page;
- a reply word combined with anything else;
- a range such as `1-3`. This is checked on the raw text, because `_normalize` turns `-` into a space;
- a comma reply that is both one option's name and a valid list of names;
- a count outside `min_selected` / `max_selected`;
- a page answer after which the minimum can no longer be reached. The check is in `parse_reply` only, so **JSON replies never go through it** and keep today's behaviour. `all pages` counts as a way to reach the minimum, so the refusal applies only when the options left are too few **and** `max_selected` is below the number of options, which rules `all pages` out.

Each refusal gives a reason in plain words and how to answer.

### Paging

- Pages stay, and options are numbered continuously across them.
- A plain reply advances, or finishes on the last page.
- The default page size becomes 6, so the five-topic case fits on one page. It is written into the stored question when it is opened, while the spec digest still covers the caller's own question.
- Questions already in the store have no `page_size`, so they keep 3 and their page ids stay valid.
- `all` and `none` cover the page rather than the whole question (confirmed by the user). Otherwise `none` on page 2 would silently erase the picks from page 1.

### Compact form and recovery in chat

- The first line of every multi-select form (text and pick-list) is: `If choices are cut off, press Esc and answer in chat.` It comes before the question text, so a long question cannot push it out of view. It names Esc because Esc defers the question and keeps it open, while F6 cancels it.
- The form shows only the **number** of options selected so far, never their labels, so later pages do not grow with earlier picks. A "Not recorded" reason is kept to one short sentence.
- Nothing is shortened for chat: `pending_page` carries every option of the page in `choices` (number, label, full description), `how_to_answer`, and the ids already selected. After Esc or a timeout the agent relays these through the existing unanswered-form steps.
- No terminal-size detection, no adaptive paging and no new stored state.

### Pick-list

- It is used in `text` mode when the question has one or two options **and they all fit on one page**. A two-option question with `page_size: 1` keeps numbered text entry, one option per page: the pick-list answers the whole question, and `advance()` rejects ids from another page, and `finish` on page 1 when early finish is off (reproduced). The rows are the option or none; or first, second, both, neither.
- Combinations outside min/max are left out.
- If two row titles would look the same, the option rows get "(option N)".
- The server maps the chosen row to `{"selected": [...], "action": "finish"}`, so the stored answer keeps its shape.

### Unreadable form reply

- The form is shown again with "Not recorded: <reason>" directly under the Esc line, at most 3 times and within the original deadline.
- After that it ends as `invalid_form_response`, now with a `reason`.
- Only a refused multi-select reply does this. Every other form error behaves as today.

### `native` mode

Documented as unusable with Codex until openai/codex#64806 is resolved, not refused. It is opt-in, recognising Codex by client name is brittle, and an approval-only reply carries no answer, so nothing false can be recorded.

## Implementation steps

### Pre-phase (risk mitigations)

1. [capture_live_form] With **today's** code, open a choice, a text and a multi form in Codex 0.179.0, in a 60-column pane on a private tmux socket. Use a scratch `CODEX_HOME`, a scratch store and a local scripted provider. Save the footer rows as the source for the monitor fixtures, and record whether the current pattern matches them. With a small throwaway server, confirm that Codex shows a second form in the same tool call. If it does not, a refused form reply falls back to the prompt with its reason, and the deviation is noted here.
2. [pin_open_question_compat] With **today's** code, write a multi question without `page_size` (more than three options) into a scratch store and accept page 1. Save the stored row as `tests/data/codex_questions/open_multi_page2.json`. Save a second, unanswered two-option row with `page_size: 1` as `open_multi_two_paged.json`. The tests in Verification load these rows and complete them with the new code, by JSON and by a plain reply.

### Main steps

1. **`errors.py`**: add `ReplyRefused(QuestionError)` for a reply the user can correct.
2. **`selection.py`**:
   - `DEFAULT_PAGE_SIZE = 6` and `with_page_size(question)`; `page_view` keeps 3 as the fallback.
   - Split `page_view` so any page can be built by index.
   - Add to the page view: `first_number`, `choices` (`"4. Label: description"`) and `how_to_answer`. The last one also replaces the JSON text in `prompt_answer_format`.
   - `parse_reply(question, page, text)` implementing the rules above and returning today's `{"selected", "action"}`. `all` and `none` become the page's ids or `[]` with `next`/`finish`, so equal answers compare equal on a repeat. `all pages` becomes the JSON `all` action, which already means the whole question.
   - `pick_list(question, page)` returning `[(value, title, submission)]`, empty when the question has more than one page or more than two options.
   - `advance()` raises `ReplyRefused` with readable wording for the min/max cases it already refuses. What it accepts does not change.
   - `_normalize` moves from `store.py` to `selection.py` and is imported back, because `store` already imports `selection`.
3. **`store.py`**:
   - `open()` stores the questions through `with_page_size`; the digest is still taken from the caller's spec.
   - `_submit_selection` parses against the page named by `page_id`, not the current page. A repeat of an already accepted page is therefore read against its own options.
   - An accepted page returns `resolved` with the labels selected so far and whether the question is finished, so the agent can say what was recorded.
4. **`server.py`**:
   - `form()` for `multi` in text mode builds: the Esc line, question, range and number selected so far (only with several pages), how to answer, min/max when set, then the numbered options. The field title is "Your answer".
   - It uses the pick-list for a single-page question with one or two options, and `exchange()` maps the row to its submission.
   - `exchange()` shows the form again on `ReplyRefused`: a loop inside one deadline for legacy clients, and a new `InputRequiredResult` with the refusal count in the sealed state for 2026-07-28.
   - Update `INSTRUCTIONS` and the `ask` / `resume` docstrings: relay the numbered choices, forward the exact words. The unanswered-question rule stays within the first 512 characters.
5. **`agent_prompt_patterns.py`**: accept the optional `| f6 to decline` part in `codex_mcp_form`, using the exact text from the live capture. The structural anchors stay as they are.
6. **`.agents/skills/codex_tool_mapping.md`**, "Multi-select": numbered choices, reply words with their scope (`all` / `none` this page, `all pages` the whole question; a source "Select all" row is `all pages` when there are several pages), relaying `choices` and `how_to_answer` in full (also after Esc), forwarding exact words, echoing `resolved`. The rule against single-choice emulation is for agents and does not cover the server's own pick-list.
7. **Docs**: `codex_questions.md` (Multi-select, monitor footer, `native`), `known-issues.md` (replace the JSON bullet, including the scope of `all`, `none` and `all pages`), the launcher's `native` comment, and the prompt text in `tests/manual/codex_questions_probe.py`.

Then continue with task-workflow Step 8 (review) and **Step 9 (Post-Implementation)** for the gate run, archival and cleanup.

## Files to change

- `.aitask-scripts/aitask_questions/errors.py`
- `.aitask-scripts/aitask_questions/selection.py`
- `.aitask-scripts/aitask_questions/store.py`
- `.aitask-scripts/aitask_questions/server.py`
- `.aitask-scripts/aitask_questions_mcp.sh`
- `.aitask-scripts/lib/agent_prompt_patterns.py`
- `.agents/skills/codex_tool_mapping.md`
- `aidocs/codeagents/codex_questions.md`
- `website/content/docs/installation/known-issues.md`
- `tests/test_aitask_questions_selection.py`
- `tests/test_aitask_questions_mcp.py`
- `tests/test_aitask_questions.py`
- `tests/test_prompt_detection.py`
- `tests/manual/codex_questions_probe.py`
- `tests/data/codex_questions/open_multi_page2.json` (new)
- `tests/data/codex_questions/open_multi_two_paged.json` (new)

## Verification

**Parser and pick-list** (`test_aitask_questions_selection.py`):
- every accepted form and every refusal listed above, checking that a refusal leaves answers and selection untouched;
- precedence for options whose id or label is `2`, `all`, `none` or `all pages`;
- pick-list rows for one and two options under each min/max combination, and with equal labels;
- a two-option question on one page gives the pick-list; with `page_size: 1` it gives text entry and can be completed with both, either or neither option, with early finish on and off. The same two cases for a stored question from before the change;
- minimum: seven options, `page_size` 6, `min_selected` 2. JSON `next` with nothing selected and then JSON `all` still completes with seven answers. Plain `none` and then `all pages` does too. With `max_selected` 3, plain `none` on page 1 is refused while the JSON `next` is still accepted;
- numbering, `all`, `none`, `done` and `all pages` on a later page: `all` and `none` keep earlier picks and touch no other page, `all pages` selects every option;
- `all pages` on a single-page question, `all pages, 3` and `everything` are refused;
- the instruction text: every multi-page page says "this page only" for `all` / `none`, and a single page mentions neither `all pages` nor `done`;
- a repeated reply is a duplicate, a different one a conflict;
- the saved row from before the change, already on page 2, can still be completed.

**Process tests** (`test_aitask_questions_mcp.py`, on `2025-06-18` and `2026-07-28`):
- plain and JSON replies through the form and the prompt;
- the pick-list;
- a typo followed by a correct reply in one call;
- the retry cap, and the deadline passing between retries;
- compact form: the Esc line is first, a later page shows the count and no selected label, and its length does not depend on how many options were picked;
- Esc on page 2, then a reply at the prompt: `choices` holds the full descriptions, and the picks from page 1 are kept.

The existing JSON tests stay unmodified.

**Monitor** (`test_prompt_detection.py`): the new shapes in both footer forms, with the existing negative controls repeated for the new footer. Then `test_workflow_phase.py` and `test_shadow_approval.py`, which use the same pattern.

**Live:** Codex 0.179.0 in a 60-column pane on a private tmux socket, with a scratch `CODEX_HOME`, a scratch question store and a local scripted model provider, so there is no model cost and no change to the user's Codex setup. Cases: one, two and five options, more than one page, a typo in the form, and a reply at the prompt after a timeout. Clipping case: long descriptions with picks already made on page 1. Check on the captured pane that the Esc line is visible while choices are cut off, press Esc, confirm the question is deferred with its picks and that the result carries every choice in full, then answer at the prompt and check the final selection. What a scripted provider cannot show is whether a real model relays the choices well; that will be reported as not covered.

**Also:** `shellcheck` on the launcher, `test_setup_questions_server.sh`, the tests that read the mapping file, and `python3 check_links.py --build` in `website/`. Independent test files run in parallel.

## Out of scope

- t2366 and t2557.
- The footer of two-field forms (choices with "Other") has different wording. If the live capture shows the monitor misses it, I will propose a separate task.

## Risk

### Code-health risk: medium
- The question store also carries plan, review and merge approvals, and questions opened before the change must stay answerable with the same page ids · severity: medium (residual low for open questions, addressed by inline pre-phase pin_open_question_compat) · → mitigation: inline pre-phase pin_open_question_compat
- `exchange()` gains a retry path for two protocols, where a mistake could keep a form open or count a late reply. The retry cap, the original deadline and the attempt binding limit it, and each has a test · severity: medium · → mitigation: none

### Goal-achievement risk: low
- The 0.179.0 footer and the second form in one call are read from Codex's source, not yet seen live · severity: low (residual, addressed by inline pre-phase capture_live_form) · → mitigation: inline pre-phase capture_live_form
- After a timeout, the user sees the numbered choices only if the model relays them as the mapping says; a scripted provider cannot test that · severity: low · → mitigation: none

### Planned mitigations
- timing: pre-phase | name: capture_live_form | type: test | priority: high | effort: low | inline_risk: low | added_complexity: low | addresses: unverified live footer and repeated form | desc: capture today's forms in a real 60-column Codex pane and confirm a second form in the same call
- timing: pre-phase | name: pin_open_question_compat | type: test | priority: high | effort: low | inline_risk: low | added_complexity: low | addresses: questions opened before the change | desc: save a question written by today's code, on page 2, as a fixture the new code must complete
