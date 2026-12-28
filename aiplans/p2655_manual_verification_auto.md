# Plan: t2655 — manual verification of Codex multi-select replies (auto-execution)

- **Task:** `aitasks/t2655_manual_verification_codex_questions_plain_multiselect_replie.md`
- **Task ID:** 2655
- **Type:** manual_verification (follow-up of t2649)
- **Profile:** fast
- **Base branch:** main
- **Output branch:** main
- **Working directory:** repo root (current branch)
- **Strategy:** autonomous auto-verification (retroactive record)

## Setup

- Codex CLI 0.179.0 with the real model `gpt-6.3-astra` (effort high), started with the flags `ait codeagent invoke raw` prints, in a 110x45 pane.
- Project under test: a `git archive` export of 4c0f0d1df in a scratch directory, so uncommitted edits of other sessions were not part of it. The question server, the reply parser, the prompt patterns and `codex_tool_mapping.md` are identical in HEAD at the time of the run.
- Questions were stored in a private `AIT_QUESTIONS_STATE_DIR`; Codex and `ait monitor` ran on a private tmux server.
- The questions came from a small demo skill (`$aitask-pagepick`) with a normal Codex stub. It holds two multi-select `AskUserQuestion` steps, with five options (long descriptions) and eight options, and says nothing about how to relay or forward replies. What the agent did came from `codex_tool_mapping.md` alone.

## Execution Log

### Item 1
- Item text: open a five-option multi-select question, press Esc, check that the agent relays every numbered choice with its full description and how to answer
- Approach: TUI interaction (tmux)
- Action run: started the skill, waited for the form, sent Escape, captured the agent's message
- Output (trimmed): choices 1 to 5 listed as `N. Label: description`, then "You can answer right here. Reply with numbers, for example 1,3. Or: all, none." and the session ID. A script compared each choice with the skill's text: five of five complete.
- Verdict: pass

### Item 2
- Item text: reply `1,3`, check that the agent forwards the exact words and says which options were recorded
- Approach: TUI interaction and the stored answer
- Action run: typed `1,3` at the Codex prompt
- Output (trimmed): `aitask_question_resume({... "prompt_answer":"1,3"})`; "I recorded Installation guide and Monitor reference." The store holds `raw: "1,3"`, source `codex_prompt_model_forwarded`, value `["installation", "monitor"]`.
- Verdict: pass

### Item 3
- Item text: with more than six options, reply `all` on page 1, check that page 2 opens and the agent does not treat it as the whole question
- Approach: TUI interaction and the stored answer, by both routes
- Action run: (a) `all` in the form, then `7` on page 2; (b) a new round, Esc on page 1, then `all` at the prompt
- Output (trimmed): both times page 2 showed "Options 7-8 of 8. Selected so far: 6." (a) The final answer had seven areas and the agent wrote "Translations was left unselected". (b) The agent sent `prompt_answer: "all"` and wrote "I'll apply "all" to the six review areas on page 1, then open page 2".
- Verdict: pass

### Item 4
- Item text: type a wrong reply such as `1-3` in the form, check that the form comes back with a clear reason
- Approach: TUI interaction (tmux)
- Action run: typed `1-3` and Enter in the five-option form
- Output (trimmed): the same form again, with "Not recorded: "1-3" is a range, list each number." above the question
- Verdict: pass

### Item 5
- Item text: in `ait monitor`, check that a Codex pane showing a multi-select form is marked as waiting for you
- Approach: TUI interaction (tmux)
- Action run: ran `ait monitor` beside the Codex window and captured it in each state
- Output (trimmed): with the form open, `1 awaiting` and `agent-pagepick (1)  PROMPT`, on the five-option form and on page 2 of the eight-option form; `Active` while the agent worked. With the question waiting at the prompt it also read `PROMPT`.
- Verdict: pass

## Not covered

- One model and one pane size. Other models may relay the choices differently.
- The narrow pane where Codex cuts the form off was not repeated here; t2649 checked it with a scripted provider.

## Cleanup

- Private tmux server stopped, the scratch project's monitor status server stopped, scratch directory removed.
- The folder-trust entry Codex wrote to `~/.codex/config.toml` for the scratch project was removed; the file is identical to its state before the run.
- Codex keeps its own transcript of the test session under `~/.codex/`; it was left in place.
