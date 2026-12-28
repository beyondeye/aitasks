---
Task: t2656_detect_codex_two_field_question_form.md
Base branch: main
Output branch: main
plan_verified: []
---

# t2656: Detect every open Codex question form, including the two-field form

## Context

When a Codex agent asks a workflow question that offers "Other", the form has two fields and a different footer. `codex_mcp_form` (`.aitask-scripts/lib/agent_prompt_patterns.py:377`) does not match it. `ait monitor` and `ait minimonitor` then flag the pane only after the form expires, about 5 minutes later. The workflow phase, the shadow approval check, `ait sync` and `ait applink` read the same pattern.

I captured the real forms before planning: Codex 0.179.0, pane widths 26 to 200, tall and short, scripted local provider, private tmux socket. I also read Codex's rendering source for that version. **The current pattern matches none of the captured forms.**

What the captures show:

- **The footer is one list of hints packed into rows by pane width.** It takes 1 to 4 rows, so there is no fixed "two-row footer".
  - Field 1: `enter to submit answer`, `←/→ to navigate fields`, `f6 to decline`, `esc to cancel`
  - Field 2: `enter to submit all`, `^p / ^n change field`, `f6 to decline`, `esc to cancel`
- **An error can come first:** `Answer required fields before submitting.`, on its own row or inline.
- **A short pane that hides options puts `option 1/3 | ` in front** and cuts the first row at the pane edge. Codex adds this prefix after packing the hints. In a pane that is also narrow, the cut falls inside the submit hint (`option 1/3 | enter to subm` at 30 columns, `… enter to submi` at 31) or inside the error (`option 1/3 | Answer requir`). A two-digit selection leaves less room: at 26 columns the rows are `option 12/12 | enter t` and `option 12/12 | Answer`. In panes of about 70 columns the error is whole and the cut falls inside the submit hint after it. The rows below stay whole.
- **Wrapped labels are indented** 7 columns under one-digit options and 8 under two-digit ones.
- **One-field forms are missed for the same reasons.** This was not in the task: a pane under about 52 columns wraps the footer, a short pane adds `option 1/5 | … esc to ca`, and a long last option label wraps onto a second row.

**Scope choice:** I include the one-field cases. They are the same regex and the same symptom, and a fix for two fields only would leave ordinary choice questions undetected in narrow or short panes.

A prototype of the pattern below matched 124 of 126 open-form captures. It rejected the 9 captures taken after the form closed and 20 near misses. The two misses are a limit of the shared 6-row window (see Known limits).

## Files to change

- `.aitask-scripts/lib/agent_prompt_patterns.py`
- `tests/codex_mcp_form_fixtures.py` (new)
- `tests/test_prompt_detection.py`
- `tests/test_workflow_phase.py`
- `tests/test_shadow_approval.py`
- `tests/test_pane_state_probe.py`
- `aidocs/codeagents/codex_questions.md`

## Steps

1. **`agent_prompt_patterns.py`: build the regex from named parts.** Place them above the registry, next to `_TRUST_YES`, which is the existing precedent for named fragments.

   ```python
   _FORM_SEP = r"(?: \| |[ \t]*\n[ \t]*)"           # inline, or the next packed row
   _FORM_ERROR = r"Answer required fields before submitting\."
   _FORM_NAV = r"(?:←/→ to navigate fields|(?:\^|⌃|ctrl\+)p / (?:\^|⌃|ctrl\+)n change field)"
   _FORM_END = rf"(?:f6 to decline{_FORM_SEP})?esc to cancel"
   _FORM_SUBMIT = (rf"enter to submit(?: (?:answer|all){_FORM_SEP}{_FORM_NAV})?"
                   rf"{_FORM_SEP}{_FORM_END}")
   _FORM_FOOTER = rf"(?:{_FORM_ERROR}{_FORM_SEP})?{_FORM_SUBMIT}"
   # options hidden (choice fields only): the first row starts with `option N/M | `
   # and is cut at the pane edge
   _FORM_FOOTER_CUT = (
       rf"option \d+/\d+ \| (?:(?:{_FORM_ERROR} \| )?(?:"
       # submit token whole; anything after it may be cut
       rf"enter to submit\b[^\n]*(?:\n[ \t]*(?:{_FORM_NAV}{_FORM_SEP})?{_FORM_END})?"
       # cut inside the submit hint: decline and cancel must be whole below
       rf"|enter t(?:o(?: s| su| sub| subm| submi)?)?[ \t]*"
       rf"\n[ \t]*(?:{_FORM_NAV}{_FORM_SEP})?f6 to decline{_FORM_SEP}esc to cancel)"
       # error row, whole or cut: the complete submit footer must follow
       rf"|Answer(?: r(?:e[^\n]*)?)?[ \t]*\n[ \t]*{_FORM_SUBMIT})")
   _FORM_LABEL_ROWS = r"(?:[ \t]{7,}[^\s─][^\n]*\n)*"    # wrapped option label
   _FORM_ANSWER_ROWS = r"(?:[ \t]+[^\s─][^\n]*\n)*"      # wrapped typed answer (unchanged)

   re.compile(rf"(?m)^[ \t]*(?:"
              rf"(?:›[ \t]+)?\d+\.[ \t]+\S[^\n]*\n{_FORM_LABEL_ROWS}"
              rf"[ \t]*(?:{_FORM_FOOTER}|{_FORM_FOOTER_CUT})"
              rf"|›[ \t]+\S[^\n]*\n{_FORM_ANSWER_ROWS}[ \t]*─*[ \t]*\n"
              rf"[ \t]*{_FORM_FOOTER})[ \t]*\s*\Z")
   ```

   The input-widget anchor stays, with these restrictions:

   - A wrapped option label needs an indent of at least 7 columns, so numbered prose does not match.
   - The `option N/M` footer counts only under a numbered option, never under a text answer.
   - `enter to submit` must end at a word boundary, so `submitter` does not match.
   - An error after `option N/M` starts with `Answer re`, and a submit hint must follow on the same row or the next. One measured exception: a bare `Answer` or `Answer r`, when that is the whole rest of the row.
   - The answer row and its continuation rows are handled as today.

   `\Z` and `skip_trailing_blank_rows=True` also stay. The name stays `codex_mcp_form`, so no consumer needs a code change.

   Update the comment to describe the packed footer, the cut row and the limits below. Remove the sentence that says two-field forms are not matched.

2. **`tests/codex_mcp_form_fixtures.py`:** the tail rows of the captures, verbatim, as named constants. They cover:
   - field 1 and field 2 at widths 120, 80, 60, 48, 40 and 30
   - typed text in field 2
   - the error at 60 and 120
   - short panes with one and two fields, whole and cut
   - short **and** narrow panes at 26, 30 and 31 columns: field 1, the error, a one-field form, and the first and last selection of 12 options (`option 1/12`, `option 12/12`)
   - one-field forms at 46 and 30
   - the error in a short pane at 70, 76 and 100 columns
   - the wrapped last label, under one-digit and two-digit options
   - one screen after the form closed

3. **`tests/test_prompt_detection.py`:**
   - Add every open fixture to `_check_codex_mcp_form_detected`, which already repeats each form with 0, 1, 2, 7 and 40 blank rows below it.
   - Add to `_check_codex_mcp_form_negative_controls`:
     - the two-field footer in prose, on its own lines above a composer, and as the last rows with no input widget above
     - the form quoted above a composer, the closed screen, and a footer without its last hint
     - an `option 1/3 |` row without a submit hint, and one with no option row above it
     - a cut submit hint (`enter t`, `enter to subm`) with one support missing at a time: no `option N/M` prefix, no option row above, no decline row, no cancel row, prose between the rows, a composer below, or text that is not a prefix of the hint
     - numbered prose with a lightly indented second row, `enter to submitter`, an error without a submit hint, an `option N/M` footer under a text answer, and arbitrary `Answer …` text with and without a submit footer below
     - footer text typed into the answer row
     - the same rows in a Claude or OpenCode pane

4. **Consumer tests:**
   - `test_workflow_phase.py`: two-field screens (field 1 and field 2) join `CrossAgentTierATest.CASES`. These tests are handed the kind, so they check the question block only, not detection. A new test therefore runs the monitor's own classifier on a two-field screen that carries the review question and passes **its** `awaiting_input` and kind into `phase_signal`. It expects `REVIEW` from the screen; with the old pattern the result is `IMPLEMENT` from the ledger.
   - `test_shadow_approval.py`: fixtures give `NONE` with detail `mcp_form`.
   - `test_pane_state_probe.py`: a two-field form gives `waiting_codex_mcp_form`.
   - `ait applink` forwards the monitor's snapshot fields unchanged (`applink/pusher.py:522`), so the detection test covers it.

5. **`codex_questions.md`, "Monitor recognition":** describe the packed footer, the error and `option N/M` prefixes, and the limits. Add the capture run to "Compatibility checks".

## Known limits (documented, not fixed)

- Below 26 columns the other hints are cut too, and the form is not matched.
- A last option label that wraps onto so many rows that its number leaves the 6-row detection window is not matched. Measured with a four-row label at 30 columns. Widening the window would affect every pattern of every agent.
- A typed answer that wraps past the 6-row detection window hides the `›` row. The user is typing at that moment, so the missed flag matters little.
- The macOS (`⌃p`) and other-platform (`ctrl+p`) labels come from Codex's source. I could only capture Linux (`^p`).
- Error texts for number fields, which only other MCP servers use, are not matched.
- Separate defect, not fixed here: under about 70 columns the Step 8 review question wraps in the middle of its anchor text, so `workflow_phase.py` falls back to the ledger even though the form is recognised. I will record it for the Step 8b follow-up offer.

## Verification

Run independent checks in parallel, in one call:

- `bash tests/run_all_python_tests.sh` (the full suite, with its own worker limit)
- `python3 tests/test_prompt_detection.py`, plus the workflow-phase, shadow-approval and pane-state-probe modules
- `bash tests/test_no_raw_tmux.sh`

Then:

- **Pre-fix control:** run the new tests against the old pattern in a scratch copy.
  - Must fail: every new check that depends on the detector (the positives in `test_prompt_detection.py`, the shadow and probe tests, and the detector-to-phase test).
  - Must pass before and after: the new `CrossAgentTierATest.CASES` rows, which are handed the kind, and the negative controls.
- **Mutants in the scratch copy:** drop `\Z`, drop the input-widget anchor, allow the cut footer without its `option N/M` prefix, accept a cut submit hint without the decline and cancel rows, relax the label indent, and allow the `option N/M` footer under a text answer. Each must fail at least one negative control.
- **Regex cost:** time the pattern on long near-miss input, since the monitor runs it on every refresh.
- **Live:** open both fields in real Codex panes again (60 and 120 columns, a short pane, and a short 30-column pane, in parallel). Read each with `ait`'s own pane probe while the form is open and after it closes.

Then Step 8 (review) and Step 9 (Post-Implementation: gates, archival, push of task data).

## Risk

### Code-health risk: low
None identified.

### Goal-achievement risk: low
None identified.
