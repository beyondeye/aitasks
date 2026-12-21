---
Task: t2524_2_shadow_t_cached_description.md
Parent Task: aitasks/t2524_cached_plain_words_task_description.md
Sibling Tasks: aitasks/t2524/t2524_1_*.md, aitasks/t2524/t2524_3_*.md, aitasks/t2524/t2524_4_*.md
Archived Sibling Plans: aiplans/archived/p2524/p2524_*_*.md
Base branch: main
Output branch: main
---

# Plan — t2524_2: shadow `>t` / `>tr` on the plain-words store

## Context

Second child of t2524 (parent plan:
`aiplans/p2524_cached_plain_words_task_description.md`). t2524_1 built the
store and `aitask_plain_words.sh`; its full contract is in
`aidocs/framework/plain_words_store.md` and in the archived plan
`aiplans/archived/p2524/p2524_1_*.md`. Read both first, and check the helper's
actual output lines against the verb summary below before editing the skill:
if t2524_1 changed a key name, the skill follows the shipped helper.

**One procedure for every shadow agent.** The Codex and OpenCode shadow
variants are rendered from `.claude/skills/aitask-shadow/` by
`aitask_skill_render.sh` (the rendered Codex `task-summarize.md` is
byte-identical to the Claude source). The project's default shadow is Codex
(`codeagent_config.json`: `shadow: codex/gpt6_2_sol`), so acceptance runs live
under that default (`e`), and under Claude via `E`.

## Helper verbs this child calls (summary of the t2524_1 contract)

### Verbs

**`inputs <id> [--plan-draft <path> | --plan-capture [--partial]]`**
- This is the one read the text is written from.
- It prints `BASIS:<token>`, `RECORD:<token>` and `PLAN_SOURCE:`, then the
  exact task description and plan text it hashed, between delimiters. The
  shadow writes only from these bytes ("paired facts from one fetch").
- `--plan-draft` accepts only a regular `.md` file.
  - **When an externalized plan also exists**, the precedence does not change:
    the file is used and `PLAN_SOURCE:file` is printed. `inputs` additionally
    prints `DRAFT_STATUS:same|differs`, comparing the draft and the file with
    the plan normalizer (the file's YAML header and ticked checkboxes do not
    count). With no externalized plan the line is not printed. This is a
    read-only report: nothing is stored and no draft is tracked. It compares
    the live draft with the saved file only, and says nothing about what an
    existing entry was built from.
- `--plan-capture` reads the plan text **on stdin**. That text is the shadow's
  delimited capture segment, produced by the existing `round-preamble.md` §6
  rung 3 (`SHADOW_PLAN_CAPTURE_LINES` widening and the heading check). The
  helper hashes it, echoes it back as the plan text, and records kind
  `capture`.
  - `--partial` is passed exactly when rung 3 says the segment could not be
    verified as complete.
  - Empty stdin is refused (`NO_CAPTURE`).

  A screen-only plan therefore enters generation through the same single read
  as a file plan.

**`save <id> --basis <token> --producer <shadow|sitrep> [--agent <s>]`**
- The text comes on stdin. Under the per-task lock, in this order:
  1. `ARCHIVED` when the task file is not active (the scratchpad
     `task_is_active` rule).
  2. `EMPTY` when the text is empty, `TOO_LARGE` above 16 KiB.
  2a. `BAD_TEXT:heading|fence` when the text holds a Markdown heading or a
     code fence (see "Saved text layout" below).
  3. `BAD_BASIS:<why>`, checked in this order:
     - `grammar`: the token is malformed;
     - `task`: the token's task id is not `<id>`;
     - `incarnation`: the token's `task_created_at` is not the live task's.

  **"The existing record" in steps 3a-5 means a valid record of the live
  incarnation.** A record from another incarnation (a reused child number still
  on disk) reads `absent`: it contributes no `K`, triggers neither
  `KEPT_COMPLETE` nor `KEPT_NEWER`, and is replaced. An unreadable record is
  treated the same way: its evidence cannot be read, and a save is the way out
  of that state.
  3a. `KEPT_COMPLETE` (writes nothing) when the incoming basis is a **partial**
     capture and the existing record's own basis plan is a `file`, a `draft`
     or a **complete** capture, whatever that record's state. A summary built
     from a complete source is never replaced by one built from a plan only
     partly visible. The record keeps its text, its observations and its
     verdict (for example `unknown` / `plan_unverifiable` after a partial
     observation) until a comparable source arrives: an `observe` of a
     complete capture, or a save from a draft or from the externalized file.
     A partial capture is still saved over a `none` record, a partial-capture
     record or an absent one: there it adds information.
  4. `KEPT_NEWER` (writes nothing) when the existing record is `fresh` against
     the live inputs computed under the lock, **and either** of these holds:
     - the incoming basis is not fresh;
     - the unaccounted evidence `U` is not empty. A fresh draft-based summary is
       never replaced by a basis that did not see that draft.

     Otherwise, when both are fresh and `U` is empty, the last writer wins.
  5. Otherwise the record is written atomically
     (`atomic_write.atomic_write_text`) and the verb prints `SAVED:<bytes>`.
     **`U` is carried onto the new record as its observations.** `K` already
     holds at most one item per kind, so `U` does too. A carried item may be
     the replaced record's own draft or capture basis, when no observation of
     that kind superseded it.

     So replacing a stale record never erases plan evidence. A late `none`
     save, after a draft-based record went stale, still reads `stale` /
     `plan_appeared`. A late capture with an older digest, after a newer
     revision was observed, still reads `stale` / `plan_changed`.

     The incoming basis's own staleness is preserved too: a stale basis is
     saved and reads stale.

**`observe <id> --expect-record <token> (--plan-draft <path> | --plan-capture [--partial])`**
- The shadow reports plan evidence that the filesystem cannot show:
  - a draft plan visible on the followed screen before it is externalized;
  - a later screen capture of a screen-only plan.

  The capture text arrives on stdin, as in `inputs`.
- It checks `--expect-record` in this order: `BAD_RECORD:grammar`, then
  `BAD_RECORD:task`, then `BAD_RECORD:incarnation`.
- Under the lock it refuses with `OBSERVE_SKIPPED:no_record` when no record of
  the live incarnation can be read, and with `OBSERVE_SKIPPED:record_changed`
  unless the stored record's token still equals `--expect-record`. The token
  changes on every evidence write, clears and confirmations included, so a
  delayed observe from a stale read is skipped instead of confirming an old
  capture.
- **Producer rule (the store cannot check it):** read the record token
  (`show` or `inputs`) **before** taking the capture or reading the draft that
  is observed.
- Then the new item is recorded as evidence. The helper normalizes captures
  with the capture normalizer below. It never regenerates the text.
  - A draft with the same path as a `draft` basis → `OBSERVE_UNCHANGED`. Code
    re-hashes that file anyway.
  - A complete capture whose digest equals a complete `capture` basis →
    `OBSERVE_CONFIRMED`. The latest screen look shows the basis is current, so
    any stored capture observation is cleared. The record is written in both
    cases, with a new revision, even when there was no observation to clear.
  - Anything else replaces the stored observation of that kind
    (`OBSERVED:<kind>`). The verdict table below decides what it means.

**`show <id>`**
- Prints `STATE:<fresh|stale|unknown|absent>`.
- Prints one `REASON:<code>` per established reason. Every reason is kept; the
  first match does not hide the others.
- Then `GENERATED_AT:`, `PRODUCER:`, `PLAN_SOURCE:`, `BASIS:`, `RECORD:`, and
  finally `TEXT:` lines.

**`prune <id>`**
- Called at archival. Mirrors the scratchpad prune: an early exit before the
  lock when the root is missing, an own-root check, and only regular files are
  removed.

**Read failures (added after the t2524_1 review).** A read that fails is never
an absence. `inputs` answers `NO_TASK` or `READ_ERROR:<msg>`, with no basis and
no text. `save` and `observe` answer `READ_ERROR:<msg>` and write nothing (the
revision is unchanged). A verdict built on a failed read reads `unknown` /
`read_error`. How this child handles each answer is under "Refusals are
respected" below; the store's rules are in `aidocs/framework/plain_words_store.md`.

## Saved text layout (decided 2026-12-17, after the parent plan was approved)

Why: a GPT-6.3 Astra shadow, following the current `task-summarize.md`,
produced a `## Task 2524 — …` heading, its own labels, bullets and a `———`
separator. Once cached, that text is shown as plain text on the board, in
trails and in the minimonitor: the `##` would appear literally, and the layout
would differ with each agent. The same run also left out the required
plan-source line, and its approach paragraph listed the task split instead of
the approach.

The stored text has exactly this layout:

```
Goal: <what this is trying to achieve, and why it is worth doing>

What changes: <the visible difference for someone using it>

Approach: <how the agent means to get there, as steps a non-expert can picture>
```

- One paragraph per label, labels exactly as above, one blank line between
  paragraphs. `Approach:` only when a plan was found.
- No headings, no bold/italic markers, no bullets, no code fences, no
  separators, no hard line wrapping.
- The shadow's printed answer is: the plan-source line (live) → the saved text
  as read back by `show` (with its state and reasons) → the progress paragraph
  (`Progress:`, live) → the follow-up offers line (live). Only the saved text
  is stored.
- `save` refuses a heading or a fence (`BAD_TEXT`). On `BAD_TEXT`, rewrite the
  text once in the layout and save again; if it is refused again, follow the
  unsaved-fallback rule ("Not saved — layout").
- `task-summarize.md` step 3 and step 4 are rewritten to state this layout
  (replacing "a few short paragraphs"), and step 2's plan-source line stays a
  required, separate, live line.

## Implementation


Rewrite `task-summarize.md`. Every branch starts by resolving the task id and
running `show`.

**Readback rule.** What the shadow prints as the description, its state and its
reasons comes from a `show` run **after** the last write attempt: a `save` (any
outcome) or an `observe` (any outcome). It never announces a verdict it
inferred from its own request. So:
- a stale basis saved as stale is reported as out of date;
- a lost `KEPT_NEWER` race shows the winning text;
- an `OBSERVE_SKIPPED:record_changed` shows whatever the other writer left.

This is what keeps the shadow agreeing with the board.

**Unsaved fallback.** This is the one case where the shadow prints its own
generated text. All three conditions must hold:
- generation succeeded;
- `save` failed **transiently**: exit 3 `LOCK_BUSY`, exit 4 write error,
  `READ_ERROR:<msg>` (a read the store's decision needs failed; nothing was
  written), `TOO_LARGE` after one shortened retry, or no structured output;
- the readback `show` has **no usable entry**: `absent`, or `unknown` with
  `record_unreadable` / `read_error`.

The shadow then prints the generated explanation under a clear
"**Not saved** — `<reason>`; the next `>t` will try again" label and reports the
failure. When the readback has a usable record, the readback rule still
applies, with one line saying the new save failed.

**Refusals are respected, never bypassed:**
- `ARCHIVED`: say the task was archived and the description was not kept.
- `BAD_BASIS:task` / `BAD_BASIS:incarnation`, and `observe`'s
  `BAD_RECORD:task` / `BAD_RECORD:incarnation`: say the id now names a different
  task, print no generated text (it may describe another incarnation), and
  offer `>tr`.
- `KEPT_COMPLETE`: handled like `KEPT_NEWER`. Show the kept record (readback
  rule), plus one line: "the plan is only partly visible, so the description
  built from the complete plan is kept. Bring the whole plan on screen, or
  wait until it is saved, and `>tr` again".
- `OBSERVE_SKIPPED:no_record`: there is no entry, so the no-entry path below
  applies.
- **Read failures are never material and never success.** `inputs` answering
  `NO_TASK` or `READ_ERROR:<msg>` gives no basis and no text: nothing is
  generated from it and `save` is not called. `NO_TASK` is handled like
  `ARCHIVED`. On `READ_ERROR`, read back with `show` and print the entry if
  there is one, with one line naming what could not be read ("nothing was
  regenerated; `>tr` again once it is readable"), or with no entry say only
  that. `save` answering `READ_ERROR` wrote nothing: it is not a completed
  save. The readback rule applies, and the unsaved fallback above when there
  is no usable entry. `observe` answering `READ_ERROR` wrote nothing (the
  revision is unchanged). End the attempt as for
  `OBSERVE_SKIPPED:record_changed`: no `inputs` / `save` on `>tr`, read back,
  and name what could not be read.

- **Any existing entry, whatever its state (fresh, stale or unknown):**
  - **Plan check.** Run this when no externalized plan exists and the recorded
    plan source is `none` or `capture`, or the record carries a capture
    observation. **First read the record token**: the `RECORD:` line of the
    `show` that runs **before** the ladder takes its capture or reads its
    draft (evidence gathered before that read could predate an observation the
    token already includes). Then run the existing plan-source ladder
    (`round-preamble.md` §6): exactly one draft path on the deep capture, else
    the delimited on-screen plan. Then call `observe --expect-record <RECORD>`
    when the ladder found:
    - any plan, for a `none` record;
    - a draft file, for a `capture` record;
    - a delimited capture, for a `capture` record. It goes on stdin, plus
      `--partial` when the heading check failed. The helper compares it with
      the stored capture: confirmed, unchanged, changed or unverifiable.
      `OBSERVE_CONFIRMED` is how a record recovers once the original complete
      plan is seen again after a changed or partial observation.

    A `draft` record needs no check: code re-hashes its file. When the ladder
    finds nothing, call nothing. A failed lookup is not evidence.
  - Never regenerate here.
  - Then run `show` again (readback rule) and print its text with its state and
    reasons. `plan_source_gone` reads as: "the plan this was based on no longer
    exists, so whether this is still current cannot be checked".
  - Add the live progress paragraph and offer `>tr`.
- **No entry, or `>tr`:**
  - **One capture for both calls.** When the ladder's result is a delimited
    capture (rung 3), write it once to a temporary file (`mktemp`), and pipe
    that same file into `observe` and into `inputs`. The observation and the
    generation then describe the same bytes. Remove the file at the end.
  - **On `>tr` for an existing entry, run the plan check above first**,
    whatever the entry's state, exactly as an ordinary `>t` would. This
    matters for a screen-only plan revised from C1 to C2 followed by a direct
    `>tr`: the C1 record still reads `fresh`, and without the observation a C2
    save would be answered `KEPT_NEWER`. Observing C2 first makes
    `K = {C2}`, which the C2 save then accounts for.
    - On `OBSERVE_SKIPPED:record_changed`, another writer saved after this
      shadow read the record. **End this refresh attempt.** Do not retry
      `observe`, and do not run `inputs` or `save`: this shadow's capture may
      be older than the record that won, and retrying it would mark the winner
      stale and let an older description overwrite it.
    - Run `show`, then print the winning record's text, state and reasons
      (readback rule), with one line: "another description was saved while
      this one was being prepared; showing that one — `>tr` again to refresh
      from the current screen".
    - Add the live progress paragraph and stop.
  - Then run `inputs`, with the plan-source flag from the ladder.
  - Rung 1 needs no flag (`file`).
  - Rung 2 passes `--plan-draft <path>`.
  - Rung 3 pipes the delimited capture segment on stdin with `--plan-capture`,
    plus `--partial` when the heading check failed.
  - **The ladder found nothing:** pass no flag. `inputs` reuses a known draft
    that still exists (`known=yes`).
  - **A revision is being drafted (targeted check in `task-summarize.md`):**
    when the ladder reached rung 2 (exactly one draft path) and `inputs
    --plan-draft <path>` answers `PLAN_SOURCE:file` with
    `DRAFT_STATUS:differs`, the saved plan is being revised on screen.
    `DRAFT_STATUS` compares the live draft with the saved file only; it says
    nothing about what an existing entry was built from, so **it never
    relabels the entry**.
    - Existing entry: print it under the source and the state `show` reports,
      unchanged (for example `PLAN_SOURCE:none` / `stale` / `plan_appeared`).
      Add a **separate** warning line: "a revised plan is being drafted on the
      followed screen; refresh is deferred until it is saved — `>tr` again
      then". On `>tr`, **defer**: do not regenerate and do not save.
    - No entry: generate and save from the `inputs` bytes (the saved plan,
      which the board and the monitor track). The new record's source is
      `file`, so printing it as `show` reports it is accurate. Add the same
      separate warning.

    Only this check is added: the store's source precedence is unchanged, and
    no draft is tracked between calls.
  - **`inputs` reports `KNOWN_PLAN_UNAVAILABLE:<kind>` while an entry exists:**
    the plan the saved description was built from cannot be re-read (a capture
    that scrolled away, or a draft that is gone). **Do not regenerate and do
    not save.** Keep the existing explanation:
    - run `show`, print its text, state and reasons (readback rule);
    - add one line: "the plan this description was built from is not visible
      from here, so the saved description is kept. Bring the plan back on
      screen, or wait until it is saved to a file, and `>tr` again";
    - add the live progress paragraph.

  Otherwise, write the paragraphs from that output only, then `save --basis`.
  - Whatever the result (`SAVED`, `KEPT_NEWER`, a refusal), run `show` and
    print **its** text, state and reasons (readback rule). Name a `KEPT_NEWER`
    in one line ("another description written meanwhile was kept").
  - Then add the live progress paragraph.

Other changes in this child:
- Add `>tr` to the SKILL.md.j2 shortcode list. (`>tr` is free; two-letter codes
  already sit beside one-letter ones, as with `>q`/`>qd`.)
- Re-render the variants for **claude, codex and opencode**
  (`aitask_skill_render.sh`). Regenerate the shadow goldens under
  `tests/golden/` and run `aitask_skill_verify.sh`.
- Update `shadow_agent.md` and the website shadow docs.
- **Live acceptance under the actual default config:**
  - a Codex shadow via `e`: the first `>t` saves, the second `>t` prints the
    saved text, and `>tr` regenerates;
  - the same with a Claude shadow chosen via `E`.

  If the Codex run cannot save (sandbox or allowlist), the board, trails and
  minimonitor hints name the `E` → Claude route, and a follow-up task is
  created for the Codex gap.

Files:
- `.claude/skills/aitask-shadow/task-summarize.md` — the procedure above. Keep
  the existing "plain words" style rules and the live progress paragraph; the
  saved text holds only goal, visible change and approach.
- `.claude/skills/aitask-shadow/SKILL.md.j2` — `>tr` in the shortcode list.
- `.claude/skills/aitask-shadow/round-preamble.md` §6 — read only; the plan
  ladder is reused, not changed. If the procedure needs the capture written
  to a file, do it in `task-summarize.md`.
- Rendered variants, goldens (`tests/golden/procs/aitask-shadow/`,
  `tests/golden/skills/aitask-shadow/`), `aitask_skill_verify.sh` — follow
  "Regenerate goldens after any `.md.j2` or closure edit" in
  `aidocs/framework/skill_authoring_conventions.md`.
- `aidocs/framework/shadow_agent.md`; website shadow docs listing `>t`.

## Verification

- `aitask_skill_verify.sh` and the regenerated goldens for all three agents;
- the live runs under Codex (`e`) and Claude (`E`) described in child 2;
- a no-plan record, then a draft appears on the followed screen, then `>t`
  reports it out of date and `aitask_plain_words.sh show <id>` returns
  `stale` with `plan_appeared`. This checks the shared reader verdict, not a
  TUI;
- a followed agent whose plan exists only on screen: `>tr` saves a
  description whose approach paragraph reflects that plan, with
  `PLAN_SOURCE:capture`. Then revise one step of that on-screen plan; the
  next `>t` reports `plan_changed`, and `show` agrees;
- **readback agreement:**
  - edit the task file between `inputs` and `save` during a `>tr`: the shadow
    prints the saved text as out of date (`task_changed`), and `show`
    reports the same;
  - change the record between the shadow's `show` and its `observe` (another
    writer saves first): the shadow reports `OBSERVE_SKIPPED` and prints the
    other writer's state, not "a plan appeared". Fixture-driven: two
    sequential CLI calls, no live race needed;
- **first-save failure:** on a task with no entry, hold the per-task lock
  (`flock .aitask-plainwords/.locks/<id>.lock sleep 60` in another pane)
  during `>t`. The shadow prints the explanation labelled "Not saved —
  lock busy", and a following `>t` without the lock saves it. Repeat with the
  store dir made read-only (`chmod a-w`): the label reads "write error";
- **refusal respected:** a `>tr` on a task archived between `inputs` and
  `save` prints the archived message and no generated text;
- **capture recovery end to end through ordinary `>t` requests:** a
  followed agent with a screen-only plan:
  1. `>tr` saves it as a complete capture, then `show` returns `fresh`.
  2. Revise one step on screen, then `>t` returns `stale` / `plan_changed`.
  3. Restore the original plan text on screen, then `>t` reports
     `OBSERVE_CONFIRMED`, and `show` returns `fresh`.

  Repeat with step 2 producing a partial capture (shrink the scroll window so
  the heading check fails): `unknown` / `plan_unverifiable`, then step 3
  recovers to `fresh`;
- **revised capture refresh:** after step 2 above (`stale` /
  `plan_changed`), `>tr` with the revised plan on screen saves from it. `show`
  returns `fresh`, with no leftover observation;
- **direct capture refresh (no intervening `>t`):**
  1. `>tr` saves a screen-only plan C1, and `show` returns `fresh`.
  2. Revise one step on screen (C2).
  3. Immediately `>tr`, with no `>t` in between.

  The shadow observes C2 first, then saves. The new description reflects C2,
  and `show` returns `fresh`, with no leftover observation and no
  `KEPT_NEWER`;
- **another writer wins during a direct refresh** (fixture-driven:
  sequential CLI calls standing in for the two writers, no live race
  needed):
  1. a fresh C1 record exists;
  2. the shadow's `>tr` reads `show` (record token T0 of the C1 record) and
     captures C2;
  3. another writer then follows the same direct-refresh path: it runs
     `observe` C3 with T0, then saves a C3-based record. The
     fixture asserts `show` returns `fresh` with basis C3 before going on.
     Without that observe, the C3 save would itself get `KEPT_NEWER`;
  4. the shadow's `observe` C2 `--expect-record` T0 gets
     `OBSERVE_SKIPPED:record_changed`.

  The shadow runs no further `observe`, `inputs` or `save`. It prints the
  C3 record. `show` returns the C3 record, byte-identical and `fresh`, with
  no C2 observation on it;
- **revision being drafted (fixtures with both plans: an externalized plan
  and a differing draft on the followed screen):**
  - a cached `PLAN_SOURCE:none` entry: `>t` and `>tr` print it with source
    `none` and the state `show` reports, never "based on the saved plan". The
    separate "revised plan is being drafted" warning is present, `>tr` saves
    nothing, and `show` is byte-identical;
  - a cached `file` entry: the same deferral and warning, with source `file`;
  - no entry: `>t` saves from the saved plan (`PLAN_SOURCE:file`) and prints
    the warning;
  - control, `DRAFT_STATUS:same` (the draft equals the saved plan): no
    warning, and `>tr` saves normally;
- **partial refresh kept:** a fresh complete-capture record, then a partial
  capture on screen and `>tr`: the plan check observes it (`unknown` /
  `plan_unverifiable`), `save` answers `KEPT_COMPLETE`, and the shadow prints
  the kept record with the "only partly visible" line. `show` is
  byte-identical;
- **scrolled-out plan:** after step 1 above, scroll the plan out of the
  capture window (enough later output), then `>tr`. The ladder finds nothing,
  and `inputs` reports `KNOWN_PLAN_UNAVAILABLE:capture`. The shadow keeps the
  saved description, prints it with the "not visible from here" line, and
  saves nothing. `show` still returns `fresh`, with the record
  byte-identical;
- **missing draft through the shadow entry point:**
  1. a draft-based record;
  2. the draft file is deleted;
  3. a `none` save through the CLI, standing in for sitrep, carries it;
  4. `>t` prints the text as `unknown` / `plan_source_gone`;
  5. `>tr` with no plan on screen keeps it, with `KNOWN_PLAN_UNAVAILABLE`;
  6. `>tr` with a new draft on screen saves from that draft, and `show`
     returns `fresh`.

  No abandonment question is asked at any step.

- **saved text layout:** after a Codex (`e`) and a Claude (`E`) `>tr`, the
  stored text (`show`) has the three labels, no `#` heading line, no `**`, no
  bullets; the printed answer also has the plan-source line and a `Progress:`
  paragraph that are not in the stored text. A fixture `save` of a text with a
  `## ` line gets `BAD_TEXT:heading`.

## Risk

### Code-health risk: low
- **Skill procedure length.** `task-summarize.md` grows from a short procedure
  into a branching one (existing entry / no entry / `>tr`, readback, refusals,
  unsaved fallback). A shadow agent may skip a branch.
  - severity: low
  - → mitigation: none (every branch has a named live or fixture check above)

### Goal-achievement risk: medium
- **Codex sandbox or allowlist blocks the write.** The default shadow runs
  Codex with `workspace-write`; the store lives inside the workspace and the
  helper is allowlisted by t2524_1, but a live run may still be refused.
  - severity: medium
  - → mitigation: none inline — the plan already prescribes the outcome: the
    surface hints name the `E` → Claude route and a follow-up task is created
    for the Codex gap.
- **Text not written from `inputs`.** Only this procedure makes the shadow
  write from the `inputs` output. A non-matching basis saves as stale or is
  refused, so the residual is text quality.
  - severity: low
  - → mitigation: none here (issued_basis_token is t2524_1's after-mitigation)
