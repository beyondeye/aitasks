# The Task in Plain Words

A sub-procedure of the shadow skill (`aitask-shadow`). Shortcodes `>t` (show
the description) and `>tr` (refresh it). Use it when the user wants to know
*what the followed agent's task is actually about* without reading the task
file or the plan — someone who walked up to the pane, or who queued the task
days ago and has lost the thread.

It is **task-first and non-interactive**: three short labelled paragraphs built
from the task description and, when one can be found, the current plan. That is
what sets it apart from `plan-explain.md`, which is plan-only and walks the user
through the plan's technical subjects interactively.

**Saved, and shown again.** The description is saved per task, so the next `>t`
shows it again without writing it anew, marked out of date once the task or the
plan has changed. `>tr` writes it
again from the current task and plan. Every decision about what to read, what
to save, what to print and when a refresh waits is made by the helper's flow
verbs, not here: you look at the screen, write the description, and report
progress live.

**Never emitted unprompted.** Run it only when the user asks for it — by its
shortcode or in words. Do not produce it at startup, after a capture or
refetch, or as a proactive offer.

**Not a concern producer.** It emits no concern block, consults no rejection
store, and carries no round header — `concern-format.md` does not apply. Of
`round-preamble.md` exactly two parts do: §1 (the audience rule) and §6's
**source selection** (where an unsaved plan is found on the screen); its
snapshot writes, round headers and review preambles do not. It is prose for a
human, nothing more.

**Audience:** the reader `round-preamble.md` §1 defines — someone who will not
read the plan. Outcomes and behaviours, not mechanisms; no file paths, function
names or framework terms unless a word has no plain substitute, unpacked in the
same sentence. That rule is binding here and lives only there.

**Advisory-only:** present everything to the user; never drive the followed
agent's pane. The helper below writes only the description store, never the
task, the plan or the followed agent.

## The helper calls

All four are verbs of one helper, run from the project root:

    ./.aitask-scripts/aitask_plain_words.sh <verb> <task_id> ...

Each answers exactly one `ACTION:` line, then key lines, then `SAY:` sentences
(percent-encoded: `%0A` newline, `%7C` `|`, `%25` `%`), and for `ACTION:show`
the saved text between `SHOW_TEXT_BEGIN:<nonce>` and `SHOW_TEXT_END:<nonce>`.
Pass every token back **verbatim, in single quotes** — it contains `|` and
spaces.

## Procedure

1. **Resolve the task id** by shadow Step 2's rules (argument → window name /
   screen → ask once). No id, and the user cannot supply one → say you cannot
   describe a task without knowing which one, and offer `>e` (explain what is on
   screen) instead. `>t` runs the flow with `--mode show`, `>tr` with
   `--mode refresh`.

2. **`begin <id> --mode <mode>`.** `ACTION:stop` → print its SAY lines and stop.
   **No `ACTION:` line, or no valid `TASK:` line** → say the description store
   could not be reached and stop: no recovery call, no description. Otherwise
   keep `TASK:` and `RECORD:` exactly as printed.

3. **Look at the screen only as `SCREEN:` asks**, with the `round-preamble.md`
   §6 rungs (the deep capture). This look is only for the plan evidence the
   helper needs; the progress look in step 7 is separate and always runs:
   - `SCREEN:plan` — exactly one distinct `~/.claude/plans/<name>.md` path →
     `--plan-draft <absolute path>`; else the plan as rendered on screen,
     delimited and widened by §6 with its heading check → `--plan-capture`
     (add `--partial` when the check fails), the plan segment on stdin; nothing
     found → no flag.
   - `SCREEN:draft` — only the draft-path look: exactly one distinct
     `~/.claude/plans/<name>.md` path → `--plan-draft <absolute path>`; else no
     flag. Do not capture an on-screen plan.
   - `SCREEN:none` — no look for plan evidence.

4. **`prepare <id> --mode <mode> --expect-task '<TASK>' --expect-record
   '<RECORD>'`** plus the flag from step 3 (a capture goes on stdin through a
   quoted heredoc). `ACTION:show` or `ACTION:stop` → go to step 7.

5. **`ACTION:generate`** — write the description **only from the returned task
   and plan text** (between `TASK_TEXT_BEGIN:` / `TASK_TEXT_END:` and
   `PLAN_TEXT_BEGIN:` / `PLAN_TEXT_END:`, same nonce), in the saved layout below.
   Then

       ./.aitask-scripts/aitask_plain_words.sh finish <id> --expect-task '<TASK>' \
           --basis '<BASIS>' --producer shadow [--plan-draft <same path>] <<'EOF'
       <the description>
       EOF

   with the `BASIS:` line of `prepare` verbatim and the same `--plan-draft` if
   step 3 used one. `ACTION:retry` → fix what its SAY names and run `finish`
   once more with `--attempt 2`. Any other answer → step 7.

6. **No `ACTION:` line from `prepare` or `finish`** (an error, a crash, a lost
   answer) → run `readback <id> --expect-task '<TASK>'`, adding `--had-text`
   once you have written a description, and follow its answer instead. Never
   print your own text on your own judgement: only an `ACTION:show_unsaved`
   answer prints it. If `readback` also prints no `ACTION:` line, say only that
   the description store could not be reached, and print no description.

7. **Print**, in this order:
   - the SAY lines, decoded, in order;
   - `ACTION:show` → the text between the `SHOW_TEXT` markers, verbatim;
     `ACTION:show_unsaved` → your own description; `ACTION:stop` → nothing more
     from the store;
   - except after `ACTION:stop`: a live **`Progress:`** paragraph — planned /
     partly done / nearly done — read **fresh for this request**: the
     `PROGRESS_MARKS:<done>/<total>` line when one is printed (the plan's
     checkboxes, read now from `PROGRESS_SOURCE:`), the returned plan text after
     `ACTION:generate`, and a capture of the followed screen taken now
     (`./.aitask-scripts/aitask_shadow_capture.sh`, as in shadow Step 1). Never
     reuse an earlier capture or your earlier answers; say "unclear" rather
     than guess;
   - one offers line: `>tr` to write the description again, `>px` for a deeper
     walkthrough of the plan, `>pd` for its design decisions and their pros and
     cons, `>pc` to challenge it, `>pa` for what it silently assumes.

   The `Progress:` paragraph and the offers are printed live and never saved.

## The saved layout

```
Goal: <what this is trying to achieve, and why it is worth doing>

What changes: <the visible difference for someone using it>

Approach: <how the agent means to get there, as steps a non-expert can picture>
```

- One paragraph per label, one blank line between them, in this order.
  `Approach:` only when a plan was returned.
- No headings, no emphasis markers, no bullets, no code fences, no separators,
  no hard wrapping — the saved text is shown as plain text, exactly as written.
- **Goal** — the problem as a person would feel it, and what "done" looks like.
  **What changes** — the visible difference, and anything that stops working or
  works differently. **Approach** — the approach in the order it happens.
- Lead with outcomes; no jargon unless it is unpacked in the same sentence; no
  file paths, function names or task ids beyond the one being described; a
  minute to read, not five.
