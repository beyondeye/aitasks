---
Task: t2524_2_shadow_t_cached_description.md
Parent Task: aitasks/t2524_cached_plain_words_task_description.md
Sibling Tasks: aitasks/t2524/t2524_1_*.md, aitasks/t2524/t2524_3_*.md, aitasks/t2524/t2524_4_*.md
Archived Sibling Plans: aiplans/archived/p2524/p2524_*_*.md
Base branch: main
Output branch: main
plan_verified:
  - claudecode/opus5_5 @ 2026-12-21 17:54
---

# Plan — t2524_2: shadow `>t` / `>tr` on the plain-words store

## Context

Second child of t2524 (parent plan:
`aiplans/p2524_cached_plain_words_task_description.md`). The shadow's `>t`
("the task in plain words") output today lives only in the shadow pane's
scrollback. t2524_1 built a per-task store and its only writer,
`aitask_plain_words.sh` (`inputs`, `save`, `observe`, `show`, `prune`); its
contract is `aidocs/framework/plain_words_store.md`. This child makes `>t`
read and write that store, and adds `>tr` (regenerate). Board, trails and
minimonitor display is t2524_3 / t2524_4.

**Design decision (user, at plan review 2026-12-21):** the deterministic
orchestration — which store calls to make in which order, branching,
concurrency handling, readback, failure handling and refresh decisions — lives
in **testable code**, as higher-level verbs on the existing helper, built on
the existing store functions (no store logic duplicated). The shadow procedure
keeps only what needs an agent: interpreting the screen (finding a draft path,
delimiting an on-screen plan), writing the description, and the live
`Progress:` paragraph.

**One procedure for every shadow agent.** Codex and OpenCode shadows render
from `.claude/skills/aitask-shadow/` (the rendered `task-summarize.md` is
byte-identical; rendered trees are untracked). The default shadow is Codex
(`codeagent_config.json`: `shadow: codex/gpt6_2_sol`). The new verbs are on the
already-allowlisted `aitask_plain_words.sh`, so no allowlist touchpoint changes.

## The flow verbs (new, on `aitask_plain_words.sh`)

A `>t` / `>tr` is three calls with one screen look in between, plus one
recovery verb:

```
begin    <id> --mode show|refresh
         → TASK:<incarnation>, RECORD:<token|->, SCREEN:plan|draft|none
         (the shadow looks at the screen only as SCREEN: asks)
prepare  <id> --mode show|refresh --expect-task <TASK> --expect-record <RECORD>
              [--plan-draft <p> | --plan-capture [--partial]]          (capture on stdin)
         → ACTION:show | stop       → print, done
         → ACTION:generate          → the shadow writes the text from the returned bytes
finish   <id> --expect-task <TASK> --basis <BASIS> --producer shadow [--plan-draft <p>] [--attempt 2]   (text on stdin)
         → ACTION:show | show_unsaved | retry | stop
readback <id> --expect-task <TASK> [--had-text]
         → ACTION:show | show_unsaved | stop   (only after a valid begin, when a later verb printed no ACTION:)
```

Why two calls before generation: the store's producer rule needs the record
token read **before** the screen is looked at; `begin` reads it and `prepare`
enforces it. Why a task token: the record token is `-` when there is no entry,
so it cannot carry the task's identity; `TASK:` always does.

**Common output.** Every flow verb exits 0 with exactly one `ACTION:` line, then
`SAY:<sentence>` lines (fixed sentences from code, percent-encoded like every
field), then for `show` the saved text as a raw block between
`SHOW_TEXT_BEGIN:<nonce>` / `SHOW_TEXT_END:<nonce>` (the nonce convention of
`inputs`), so the shadow prints it verbatim. Exit 2 is kept only for argparse
errors (a missing or unknown flag). Every store exception (`ReadFailure`,
`LockBusy`, `WriteError`, and `UsageError` from a draft argument) is caught and
turned into a decision. `ACTION:stop` means "print the SAY lines; nothing to
show, nothing was written by this step".

**Task token.** `pwt1|<task_id>|<task_created_at>` (fields percent-encoded),
with `encode_task_token` / `parse_task_token` next to the existing token
helpers in `plain_words_store.py`. It is the incarnation the store already uses
(`(task_id, task_created_at)`), so a reused child number (same id, a new
`created_at`) gives a different token.

### `begin <id> --mode show|refresh` — read only

- No active task file → `ACTION:stop` + the not-active sentence.
- A task read failure → `ACTION:stop` + what could not be read.
- Otherwise `TASK:<token>`, `RECORD:<token|->`, `ENTRY:yes|no` (usable entry =
  a live-incarnation record with text; `record_unreadable` / other incarnation
  → `no`), and `SCREEN:`:
  - an externalized plan exists → `draft` (look only for one draft path: the
    revision-being-drafted check);
  - `show` mode with an entry built from `file` or `draft` → `none` (code
    re-hashes those; no capture needed);
  - otherwise → `plan` (the full ladder: one draft path, else the delimited
    on-screen plan).
- `ACTION:continue`.

### `prepare <id> --mode … --expect-task <T> --expect-record <R|-> [evidence]`

The capture (stdin) is read once and used for both the observation and the
inputs, so no temp file is needed. In order:

0. **Identity and evidence intake.**
   - `--expect-task` is parsed (malformed → `stop` + "the task token was not
     passed back intact; `>t` again") and compared with the live task's
     incarnation. Different id, or a different `created_at` → `stop` + "the id
     now names a different task than the one the screen was read for; `>tr`
     again". No evidence is used and nothing is written.
   - A `--plan-draft` that is gone, not a `.md` file or a symlink, and an empty
     capture (`NO_CAPTURE`) → terminal: the readback below (`show` of a usable
     entry, else `stop`) + "the plan seen on screen could not be read back
     (<the draft file is gone | the on-screen plan text was empty>); nothing
     was regenerated — look again with `>tr`". A draft that cannot be reached
     → the same, naming a read error.
1. **Plan check** (both modes): no externalized plan, a record exists, its
   basis is `none` or `capture`, and evidence was given (for a `capture`
   record: a draft or a capture; for `none`: either) → the `observe` core with
   `--expect-record` (which itself re-checks the incarnation under the lock).
   Every outcome other than "recorded" is **terminal**: no inputs, no save.

   | observe outcome | decision |
   |---|---|
   | `OBSERVED:*`, `OBSERVE_CONFIRMED`, `OBSERVE_UNCHANGED` | continue |
   | `OBSERVE_SKIPPED:record_changed`, or a token `-` while a record now exists | `show` of the winning record + "another description was saved while this one was being prepared; showing that one — `>tr` again to refresh from the current screen" |
   | `OBSERVE_SKIPPED:no_record` | continue as no entry |
   | `BAD_RECORD:task` / `incarnation` | `stop` + the different-task sentence |
   | `BAD_RECORD:grammar` | readback + "the record token was not passed back intact; `>t` again" |
   | `READ_ERROR`, `LockBusy`, `WriteError` | readback + "the screen evidence could not be recorded (<read error \| lock busy \| write error>); nothing was regenerated — `>tr` again" |

   "Readback" here and below means: the `show` core; a usable entry →
   `ACTION:show` with the sentence; no usable entry → `ACTION:stop` with it.
2. **`show` mode with a usable entry** → never regenerate. Drafting check: an
   externalized plan + `--plan-draft` → the `inputs` core (read-only);
   `DRAFT_STATUS:differs` → add "a revised plan is being drafted on the
   followed screen; refresh is deferred until it is saved — `>tr` again then"
   (never relabels the entry). → `ACTION:show`.
3. **`refresh`, or no usable entry** → the `inputs` core with the evidence:
   - the `BASIS:` it returns is checked against `--expect-task` (id and
     `created_at`): a mismatch → `stop` + the different-task sentence. This
     binds the generation inputs, not only the earlier check, to the
     incarnation the screen was read for;
   - `NO_TASK` → `stop` (not active); `READ_ERROR` → readback + "nothing was
     regenerated; `>tr` again once it is readable";
   - `DRAFT_STATUS:differs` with an entry → `show` + the drafting sentence (no
     save); without an entry → continue, with the drafting sentence;
   - `KNOWN_PLAN_UNAVAILABLE:<kind>` with an entry → `show` + "the plan this
     description was built from is not visible from here, so the saved
     description is kept. Bring the plan back on screen, or wait until it is
     saved to a file, and `>tr` again";
   - otherwise `ACTION:generate`: `BASIS:`, `PLAN_SOURCE:` (+ `PLAN_CAPTURE:`),
     SAY lines (plan-source sentence; drafting sentence when set), then the
     `inputs` `TASK_TEXT` / `PLAN_TEXT` blocks unchanged.

### `finish <id> --expect-task <T> --basis <token> --producer shadow|sitrep [--agent s] [--plan-draft <p>] [--attempt 1|2]`

Text on stdin. **Identity first, from the task token, never from the basis:**
`--expect-task` is parsed (malformed → `stop` + the token sentence) and
compared with the live incarnation (different → `stop` + the different-task
sentence, nothing saved). When the basis parses, its id and `created_at` must
also equal the task token's (else `stop`, different task). Then the `save` core
(which re-checks the basis's task id and incarnation under the lock), then
**always** a readback (the `show` core) for the decision — the readback rule is
code:
- `finish` prints `SAVE_RESULT:<the store's answer>` (`SAVED:<bytes>`,
  `KEPT_NEWER`, `LOCK_BUSY`, …; `-` when no save ran, e.g. an identity stop)
  right after its `ACTION:` line, for diagnosis and for the live smoke. It is
  informational: the shadow routes on `ACTION:` only.
- `SAVED` → `show`. `KEPT_NEWER` → `show` + "another description written
  meanwhile was kept". `KEPT_COMPLETE` → `show` + "the plan is only partly
  visible, so the description built from the complete plan is kept. Bring the
  whole plan on screen, or wait until it is saved, and `>tr` again".
- `ARCHIVED` → `stop` (not active). `BAD_BASIS:task|incarnation` → `stop` (the
  different-task sentence). No generated text is printed for these.
- Fixable by the writer — `BAD_TEXT:*`, `TOO_LARGE`, `EMPTY`,
  `BAD_BASIS:grammar`: attempt 1 → `ACTION:retry` +
  `RETRY:layout|too_long|empty|basis` + one SAY naming what to fix; attempt 2
  of `BAD_TEXT` / `TOO_LARGE` / `EMPTY` → treated as a save failure.
- `BAD_BASIS:grammar` on attempt 2 → `stop` + "the basis was not passed back
  intact twice, so nothing was saved; `>tr` again": no generated text, because
  a token that does not parse cannot bind the text to the inputs it was
  written from.
- Save failures — `LOCK_BUSY` ("lock busy"), `WRITE_ERROR` ("write error"),
  `READ_ERROR` ("read error"), and the attempt-2 text cases ("layout", "too
  long", "empty"): the readback decides, and it distinguishes three results:
  - a usable entry → `show` + "the new description could not be saved
    (<reason>)";
  - **confirmed absent** (`STATE:absent`, the read succeeded) →
    `ACTION:show_unsaved` + `UNSAVED:<reason>` + `READBACK:absent` + "Not
    saved — <reason>; the next `>t` will try again" + the plan-source sentence;
  - **readback unavailable** (the `show` core failed, or reads `unknown` with
    `read_error` / `record_unreadable` and no text) → `ACTION:show_unsaved` +
    `UNSAVED:<reason>` + `READBACK:unavailable` + "Could not check whether this
    was saved (<reason>); `>t` again to see what is stored".

  In both `show_unsaved` cases the shadow prints its own text under the
  sentence; these are the only cases where generated text is printed. The
  readback also re-checks the task is still active and the same incarnation as
  the task token: not active → `stop` (not active); another incarnation →
  `stop` (different task).
- `--plan-draft` (the same path given to `prepare`) re-runs the drafting check,
  so the drafting sentence also follows a no-entry save. A draft that is gone
  by then only drops that sentence.

### `readback <id> --expect-task <T> [--had-text]` — read only, the recovery verb

Used only after a `begin` that answered `ACTION:continue` with a task token,
when a later verb (`prepare` / `finish`) printed no `ACTION:` line (a crash, a
lost response after a save that may have succeeded). Never writes. Without a
task token there is no identity to check, so recovery is not attempted.
- Task not active → `stop` (not active). Incarnation ≠ `--expect-task` (or the
  token malformed) → `stop` (different task). The shadow's text is then not
  printed: it may describe another task.
- A usable entry → `ACTION:show` + "the store's answer was lost; this is what is
  stored now" — so a save that went through, or another writer's entry, is
  preferred over the shadow's own text.
- Confirmed absent and `--had-text` → `show_unsaved` / `READBACK:absent` /
  "Not saved — no answer from the store; the next `>t` will try again".
- Readback unavailable and `--had-text` → `show_unsaved` /
  `READBACK:unavailable` / "Could not check whether this was saved …".
- Without `--had-text` (no description was written yet) → `stop` with the same
  sentences, minus the text.

### Fixed sentences live in code

New in `plain_words_store.py` (where t2524_3's plan puts its wording helper):
`describe_state(state, reasons)` and `describe_source(kind, capture)` — e.g.
`stale` → "out of date", `unknown` → "cannot be checked", `task_changed` → "the
task description changed since it was written", `plan_appeared` → "a plan has
appeared since", `plan_source_gone` → "the plan this was based on no longer
exists, so whether this is still current cannot be checked", `capture` → "the
plan as shown on the followed screen (possibly partial)". The flow verbs emit
them as SAY lines; board, trails and minimonitor reuse the same functions
(notes to t2524_3 / t2524_4).

## Reuse, not duplication

- Split each store verb into a **core** that takes its stdin text as a
  parameter, returns its output lines and raises the store's exceptions, plus a
  thin printing wrapper with the current CLI behaviour: `_inputs_lines`,
  `_observe_lines`, `_save_lines`, `_show_lines`. `cmd_*` and `main()` keep
  their exact output; the 75 existing store tests are the characterization.
  `_resolve_draft_arg` stays as it is (the CLI's exit-2 contract for `inputs` /
  `observe` is unchanged); the flow catches its `UsageError` / `ReadFailure`.
- `lib/plain_words_flow.py` composes only those cores plus `Live`,
  `live_record` and `record_verdict`; it makes no staleness, evidence or refusal
  decision of its own — those stay in the store. Its own logic is the routing
  tables above.
- `main()` in `plain_words_store.py` dispatches `begin` / `prepare` / `finish`
  / `readback` to the flow module (lazy import, so the board's import of the
  store is unaffected). The flow module imports the store as
  `plain_words_store` and never relies on `__main__` identity (the CLI runs the
  store as `__main__`; the flow catches the exception classes of the module it
  calls).

## The shadow procedure (`task-summarize.md`, rewritten, short)

Keeps the header (what `>t` is, never unprompted, not a concern producer, only
§1 and §6 source selection of `round-preamble.md`, audience, advisory-only).
Then:
1. Resolve the task id (Step 2 rules, degrade as today). `>t` → `--mode show`,
   `>tr` → `--mode refresh`.
2. `begin`. `ACTION:stop` → print its SAY lines and stop. **No `ACTION:` line,
   or no valid `TASK:` line** → say the description store could not be reached
   and stop (no recovery call, no description). Keep `TASK:` and `RECORD:`.
3. Look at the screen **only as `SCREEN:` asks**, with the `round-preamble.md`
   §6 rungs: `plan` → exactly one distinct `~/.claude/plans/<name>.md` path on
   the deep capture → `--plan-draft <absolute path>`; else the widened,
   delimited on-screen plan with the heading check → `--plan-capture` (+
   `--partial` when the check fails), segment on stdin; nothing → no flag.
   `draft` → only the draft-path look. `none` → no capture.
4. `prepare` with that flag, `--expect-task '<TASK>'` and
   `--expect-record '<RECORD>'`.
5. `ACTION:generate` → write the description **only** from the returned task
   and plan text, in the saved layout, then `finish` with `--expect-task
   '<TASK>'`, `--basis '<BASIS>'` verbatim, `--producer shadow`, the same `--plan-draft` if one was used, and
   the text in a quoted heredoc. `ACTION:retry` → fix what its SAY names and
   `finish` once more with `--attempt 2`.
6. **No `ACTION:` line from `prepare` or `finish`** → run `readback <id>
   --expect-task '<TASK>'` (add `--had-text` once you have written a description) and follow
   its decision instead. Never print your own text on your own judgement: only
   a `show_unsaved` decision prints it.
7. Print: the SAY lines in order, then the saved text block verbatim (or, for
   `show_unsaved` only, your own text), then the live `Progress:` paragraph
   (planned / partly done / nearly done / unclear, from the plan's progress
   marks and the screen), then one offers line (`>tr` to refresh, `>px`, `>pd`,
   `>pc`, `>pa`). If `readback` also prints no `ACTION:` line, say only that
   the store could not be reached, and print no description.

**Saved text layout** (decided 2026-12-17; stated in the procedure's writing
rules, replacing "a few short paragraphs"):

```
Goal: <what this is trying to achieve, and why it is worth doing>

What changes: <the visible difference for someone using it>

Approach: <how the agent means to get there, as steps a non-expert can picture>
```

One paragraph per label, one blank line between, `Approach:` only with a plan,
no headings, emphasis markers, bullets, fences, separators or hard wrapping.
The plan-source line, `Progress:` and the offers are printed live and never
stored. (Background: a GPT-6.3 Astra shadow produced a `## Task …` heading,
bullets and its own labels, and omitted the plan-source line.)

## Implementation steps

1. **Store cores** (`.aitask-scripts/lib/plain_words_store.py`): split
   `cmd_inputs`, `cmd_observe`, `cmd_save`, `cmd_show` into line-returning
   cores (stdin text as a parameter) + printing wrappers; add the task token
   helpers and `describe_state()` / `describe_source()`; dispatch the four new
   verbs from `build_parser()` / `main()`. Run `tests/test_plain_words_store.py`
   before and after: same result.
2. **Flow module** `.aitask-scripts/lib/plain_words_flow.py`: `cmd_begin`,
   `cmd_prepare`, `cmd_finish`, `cmd_readback` per the routing above, each a
   composition of the cores. Update the verb list in `aitask_plain_words.sh`'s
   header.
3. **Tests** `tests/test_plain_words_flow.py`, reusing `Project` and the
   fixtures of `tests/test_plain_words_store.py` (imported, not copied),
   driving the CLI. One case per routing row:
   - begin: the `SCREEN:` table (file plan → `draft`; show + file/draft entry →
     `none`; else `plan`); not-active → `stop`; `TASK:` changes when a child
     is recreated with a new `created_at`;
   - first `>t` → generate → finish → `show`, `PRODUCER:shadow`; second `>t`
     → `show`, record byte-identical, no generate;
   - **reused child between begin and prepare**, no initial record: begin on
     t1_2 (created A) → task recreated (created B) → `prepare` with the A token
     and a capture → `stop` (different task), store absent, nothing generated.
     Same with an initial record (observe path). The two checks are separate
     functions in the flow module (`_check_intake_identity`,
     `_check_basis_identity`); both stay in production. Isolation controls,
     test-only `mock.patch`: with the intake check patched to pass, the basis
     check still stops the recreated task (each check is sufficient on its
     own); only with **both** patched does the sequence reach `generate`
     (the fixture really is a reused child);
   - **the second identity check** (the `BASIS` of the inputs): an in-process
     test calls `plain_words_flow.cmd_prepare` with `unittest.mock.patch` on
     `plain_words_store._inputs_lines`, whose side effect recreates the task
     file with a new `created_at` and then delegates to the real core. The
     intake check passes (the task still reads A), the inputs read B → `stop`
     (different task), nothing generated. Test-only substitution; no hook in
     the production code;
   - `finish` prints `SAVE_RESULT:` with the store's answer in every case
     above (`SAVED:<n>`, `KEPT_NEWER`, `LOCK_BUSY`, `-` for an identity stop);
   - direct capture refresh C1 → C2: `prepare` observes before inputs; finish
     is `SAVED`, fresh, no `KEPT_NEWER` (control: inputs + save without the
     observe answers `KEPT_NEWER`);
   - another writer wins: T0 read; the other writer observes C3 and saves;
     `prepare` with T0 + C2 → `show` of the C3 record with the record-changed
     sentence, record byte-identical, no C2 observation;
   - **prepare failures**: the lock held (fcntl in the test) during a plan
     check on an existing record → `show` + "could not be recorded (lock
     busy)", record byte-identical, no inputs. With **no record** the lock does
     not touch `prepare` (no observe runs): it reaches `generate`, and the
     following `finish` meets the lock → `show_unsaved` / `lock busy` /
     `READBACK:absent`; a `--plan-draft` deleted between begin and prepare, with and
     without a record → terminal readback with the draft-gone sentence, exit
     0, no write; an empty capture → the same with the empty-text sentence; an
     unreachable draft → read-error sentence;
   - capture recovery through show mode (changed → stale; restored →
     `OBSERVE_CONFIRMED` → fresh; partial → unknown → recovered);
   - drafting: cached `none` entry and cached `file` entry → `show` with the
     drafting sentence and no write, in both modes; no entry → generate + the
     sentence after finish; `DRAFT_STATUS:same` control → no sentence;
   - `KNOWN_PLAN_UNAVAILABLE` keep (scrolled-out capture; missing draft); the
     `plan_source_gone` sentence;
   - partial refresh kept (`KEPT_COMPLETE` sentence, record byte-identical);
   - readback agreement: task edited between prepare and finish → `show`
     reads out of date with the task-changed sentence;
   - first-save failures: lock held → `show_unsaved` / `lock busy` /
     `READBACK:absent`; read-only store → `write error`; with an existing
     entry → `show` + "could not be saved"; a store that cannot be read at
     readback (unsearchable store dir) → `READBACK:unavailable`;
   - archived between prepare and finish → `stop`, no text;
   - `BAD_TEXT:heading` → `retry` / `layout`, attempt 2 → `show_unsaved`;
     `BAD_BASIS:grammar` → `retry` / `basis`, attempt 2 → `stop` with no text;
     `BAD_BASIS:task` → `stop`; a basis whose incarnation differs from
     `--expect-task` → `stop`; a malformed `--expect-task` → `stop`;
   - **lost finish output**: finish run, its stdout discarded, then `readback
     --had-text` → `show` of the saved record (not `show_unsaved`); the same
     where an existing entry was kept (`KEPT_NEWER`) → `show` of it; confirmed
     absent → `show_unsaved` / `READBACK:absent`; unreadable store →
     `READBACK:unavailable`; task archived → `stop`; child recreated →
     `stop`; without `--had-text` → `stop` with no text;
   - `READ_ERROR` routes (unreadable plan dir) for prepare and finish;
   - no `ACTION:` from `begin` has no recovery: asserted in the render test
     (step 6), since it is procedure text;
   - output shape: every flow verb prints exactly one `ACTION:` and exits 0
     for every case above (argparse errors only exit 2); the `SHOW_TEXT` block
     equals the saved text byte for byte.
4. **Shadow procedure** `.claude/skills/aitask-shadow/task-summarize.md`
   rewritten as above (no mention of the workflow phase near refusal wording:
   `tests/test_shadow_phase_advisory.sh` sweeps this file).
5. **`.claude/skills/aitask-shadow/SKILL.md.j2`**: update the `>t` bullet
   (prints the saved description when there is one, saves the first one, shown
   out of date when its inputs changed); add a `>tr` bullet right after it
   ("**Refresh the plain-words description**" → `task-summarize.md` in refresh
   mode; never unprompted). The shortcode rule registers only codes that open a
   bullet.
6. **Render test** `tests/test_skill_render_aitask_shadow.sh`: `` `>tr` `` in
   Test 2s's `SHORTCODES`; a Test 2pw (like Test 2t) pinning the procedure's
   load-bearing lines: the three verbs in order, "only as `SCREEN:` asks",
   `--expect-task` and `--expect-record`, "only from the returned task and plan
   text", the `readback` recovery rule ("Never print your own text on your own
   judgement") and its limit (no valid `TASK:` from `begin` → stop, no
   recovery), the three layout labels, `--attempt 2`, and the `>tr` bullet.
   Regenerate `tests/golden/skills/aitask-shadow/SKILL-{default,fast,remote}-claude.md`
   (command in `aidocs/framework/skill_authoring_conventions.md`), review the
   diff (only the `>t`/`>tr` bullets), re-render claude / codex / opencode, run
   `aitask_skill_verify.sh`.
7. **Docs**: `aidocs/framework/plain_words_store.md` — a "Producer flow"
   section (the four verbs, the task token, the routing tables, the SAY
   contract, the cores split) and the describe helpers under the library API;
   `aidocs/framework/shadow_agent.md` — the `task-summarize.md` bullet
   (store-backed, `>tr`, orchestration in the helper) and `>tr` in the
   shortcode list; website `docs/skills/aitask-shadow.md` (a `>tr` row, the
   never-offered list, the rewritten "The task in plain words" section) and
   `docs/workflows/shadow-agent.md` (`>tr`). Run `python3 check_links.py --build`.
8. **Notes** (`./ait note`, after the commit, so the SHA is real): t2524_3 and
   t2524_4 — `describe_state()` / `describe_source()` exist in the store
   library; use them for the stale mark. t2524_5 — the fixture-driven items of
   the t2524_2 checklist are now automated in `tests/test_plain_words_flow.py`;
   the live items still need the agents.
9. Step 9 (Post-Implementation) for commit, archival and merge.

### Post-phase (risk mitigations)

1. [codex_live_save_smoke] At the Step 8 review, before the commit, ask the
   user to open a Codex shadow (`e` in the minimonitor, the default
   `codex/gpt6_2_sol`) on an agent pane working a task `<id>` that **has an
   externalized plan** and no entry (`./.aitask-scripts/aitask_plain_words.sh
   show <id>` → `STATE:absent`; `begin <id> --mode show` → `SCREEN:draft`).
   With an externalized plan no plan check (observe) runs, so `RECORD:` can
   change only through a save — an observation cannot rotate it (cf.
   `test_noop_confirmation_rotates_revision`). Keep no draft path on the
   followed screen during the run. The user types `>t`, `>t` again, then `>tr`;
   after each, run `show <id>` and check:
   - first `>t`: a record exists, `PRODUCER:shadow`, `PLAN_SOURCE:file`,
     `TEXT:` lines starting `Goal:` / `What changes:` / `Approach:`, no `#`
     line, no `**`, no bullet; the shadow's tool output shows a `finish` call
     answering `ACTION:show` with `SAVE_RESULT:SAVED:<n>`;
   - second `>t`: `RECORD:` and the record file byte-identical, and the shadow
     made no `finish` call; it printed the saved text with a plan-source line
     and a `Progress:` paragraph;
   - `>tr`: the shadow's `finish` answered `SAVE_RESULT:SAVED:<n>`, and
     independently `show` reports a changed `RECORD:` and `STATE:fresh`.

   Record the outcome in Final Implementation Notes. If the Codex shadow cannot
   save (sandbox, approval, the heredoc on stdin), note the exact refusal, keep
   the `E` → Claude route as the documented fallback, and create a follow-up
   task for the Codex gap.

## Verification

Automated, in this child:
- `python3 -m pytest tests/test_plain_words_store.py tests/test_plain_words_flow.py`
  (store suite unchanged by the cores split; the flow suite above),
  `bash tests/test_archive_plain_words_prune.sh`;
- `bash tests/test_skill_render_aitask_shadow.sh`,
  `bash tests/test_shadow_phase_advisory.sh`,
  `./.aitask-scripts/aitask_skill_verify.sh`, `tests/test_shadow_q_harness.py`,
  `tests/test_shadow_scan_sessions.py`, `tests/test_helper_whitelist_coverage.sh`;
- shellcheck on `aitask_plain_words.sh`, pyflakes on both modules;
- `python3 check_links.py --build` in `website/`.

Live, owned by t2524_5 (its checklist keeps each item; the fixture-driven ones
are now also automated): the Codex (`e`) and Claude (`E`) runs — first `>t`
saves, second prints the saved text, `>tr` regenerates, the saved layout has
the three labels and no Markdown, the plan-source line and `Progress:` are
printed but not stored; a draft appearing on a real followed screen; a
screen-only plan saved, revised and restored through a real capture; a
scrolled-out plan; the held-lock and read-only-store runs as seen through the
shadow's printed answer. If the Codex run cannot save, the board, trails and
minimonitor hints name the `E` → Claude route and a follow-up task covers the
Codex gap.

## Plan review (2026-12-21) — concerns verified and addressed

1. *Missing action fallback* (valid: the earlier step 6 printed the shadow's
   own text with no readback). → the read-only `readback` verb; own text only
   on a `show_unsaved` decision; absent vs unavailable distinguished in
   `finish` and `readback`; lost-output tests after a save and with an entry.
2. *Begin task identity* (valid: `RECORD:-` carries no incarnation, and a
   skipped observe validated nothing). → `TASK:` token from `begin`,
   `--expect-task` checked at intake and against the `BASIS` of the inputs used
   for generation; reused-child fixtures with and without a record.
3. *Prepare error routing* (valid: `_resolve_draft_arg` raises `UsageError`
   → exit 2 for a vanished draft; no outcome for a held lock or write error on
   observe, or an empty capture). → every observe outcome mapped, all
   non-recorded ones terminal with a readback; draft/capture intake failures
   terminal; tests for each, with and without a record.
4. *Live smoke assertions* (valid: an unchanged complete capture rotates
   `RECORD:` on purpose). → the smoke uses an externalized-plan task, where no
   observe runs, and checks the `finish` calls, not only the token.

## Plan review, second round (2026-12-21) — concerns verified and addressed

1. *Missing begin response* (valid: recovery needs the `TASK:` token that a
   lost `begin` never gave). → no `ACTION:` or no valid `TASK:` from `begin`
   stops with a store-unavailable message; `readback` only after a valid
   `begin`.
2. *Malformed basis fallback* (valid: `parse_basis` returns `None`, so the
   readback could not check identity against it). → `finish` takes
   `--expect-task` and checks identity from it; a repeated
   `BAD_BASIS:grammar` stops with no generated text; test updated.
3. *Flow test scenarios* (valid: a token-A call against a task reading B stops
   at intake; with no record a held lock never touches `prepare`). → an
   in-process `mock.patch` test for the inputs-basis check; the no-record lock
   case now expects `generate` then `finish` → `show_unsaved` / `lock busy`.

## Plan review, third round (2026-12-21) — concerns verified and addressed

1. *Identity test control* (valid: with only the intake check bypassed, the
   inputs-basis check still stops, so the control could never reach
   `generate`). → isolation controls: intake patched → the basis check still
   stops; both patched → `generate`. Both production checks kept.
2. *Smoke output contract* (valid: `finish` did not expose the store's
   answer). → `finish` prints `SAVE_RESULT:`; the smoke asserts it and the
   stored record independently.

## Risk

### Code-health risk: medium
- Splitting the store verbs into cores could change their CLI output or error mapping · severity: medium · → mitigation: none (the 75-case store suite runs before and after as the characterization; the wrappers print what the cores return)
- A second module could drift into re-deciding store questions (staleness, evidence, refusals) · severity: low · → mitigation: none (the flow composes cores only; its tests assert outcomes through the store's own verdicts)

### Goal-achievement risk: medium
- Codex sandbox or approval rules block the write or the heredoc on stdin under the default Codex shadow · severity: low (residual — addressed by inline post-phase codex_live_save_smoke) · → mitigation: inline post-phase codex_live_save_smoke
- Live acceptance is owned by t2524_5; agent behaviour (screen reading, following the action routing) is proven only by the smoke here · severity: medium (residual — the smoke covers the basic save / reuse / refresh path; capture and race behaviour through a real screen stays with t2524_5) · → mitigation: inline post-phase codex_live_save_smoke
- Text not written from the returned bytes: the basis still binds the save, so a mismatch saves as stale or is refused; the residual is text quality · severity: low · → mitigation: none

### Planned mitigations
- timing: post-phase | name: codex_live_save_smoke | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: Codex sandbox/approval blocks the write; live acceptance deferred to t2524_5 | desc: one live Codex shadow >t / >t / >tr run at Step 8 review on an externalized-plan task, checked with show and the shadow's finish calls

## Post-Review Changes

### Change Request 1 (2026-12-21 19:10)
- **Requested by user:** seven review concerns, "verify them and if valid address them".
- **Resolutions (all verified; 1–3 reproduced in a scratch project):**
  1. *Stored result + failed readback fell through to `show_unsaved`* — valid
     (KEPT_COMPLETE + a failing `record_verdict` printed the refused partial
     text). Fixed: after `SAVED` / `KEPT_*` a readback that finds nothing usable
     is `stop` with `READBACK:absent|unavailable` and `SAVED_UNREAD` /
     `KEPT_UNREAD`; only real save failures keep the unsaved fallback.
     Tests: `TestStoredButUnread` (+ a failure control).
  2. *Unreadable task read as store-unavailable before the identity check* —
     valid (recreated child B made unreadable let `readback --had-text` show
     A's text). Fixed: `_lookup` returns `task_unavailable`, and every readback
     (`prepare`, `finish`, `readback`) stops on it via `_identity_stop`.
     Tests: `TestUnreadableTaskIdentity` (CLI readback with a readable control;
     finish with `_save_lines` patched to fail then hide the task).
  3. *`describe_source("none")` said "there is no plan yet"* next to "a plan
     has appeared since" — valid. Now "the task description alone"; the
     cached-none drafting test asserts the combined wording.
  4. *`_draft_differs` swallowed read failures as "same"* — valid. Now
     `_draft_check` → differs / same / gone / unchecked; `unchecked` adds
     `DRAFT_UNCHECKED`. Test: undecodable draft beside a cached file entry.
  5. *`SCREEN:none` left `Progress:` without fresh evidence* — valid. Every
     entry `show` now carries `PROGRESS_SOURCE:` / `PROGRESS_MARKS:<done>/<total>`
     read from the plan as it is now (file, else the entry's draft), and the
     procedure requires a capture taken for the request and forbids reusing
     earlier captures/answers. Tests: `TestProgress` (ticking a draft's
     checkboxes moves 0/2 → 2/2 while the record stays fresh and unchanged).
     The live re-check after the followed agent advances stays with t2524_5.
  6. *Task id in the new test label* — valid; removed.
  7. *Website "kept when the plan is no longer visible" too broad* — valid (a
     deleted externalized plan regenerates task-only). Narrowed to a plan that
     was only on screen or in a draft; done now instead of a follow-up.
- Mutants undoing fixes 1, 2, 4 and 5 each fail the new tests.

## Final Implementation Notes
- **Actual work done:** The store verbs in `lib/plain_words_store.py` are split into line-returning cores (`_inputs_lines`, `_observe_lines`, `_save_lines`, `_show_lines`) behind unchanged `cmd_*` wrappers (75 store tests unchanged). Also added there: the task token (`encode_task_token` / `parse_task_token`, `pwt1|id|created_at`), the wording helpers (`describe_state`, `describe_reason`, `describe_source`, `STATE_LABELS`, `REASON_TEXT`), and the dispatch of the flow verbs from `main()` through a lazy import. New `lib/plain_words_flow.py` implements `begin` / `prepare` / `finish` / `readback` exactly as routed in the plan, with `_check_intake_identity` and `_check_basis_identity` as separate functions. `task-summarize.md` is rewritten around the four verbs and the saved layout. SKILL.md.j2 has the updated `>t` bullet and a new `>tr` bullet. Docs: a "Producer flow" section in `plain_words_store.md`, the shadow_agent.md bullet and shortcode list, and the website skill and workflow pages. Tests: `tests/test_plain_words_flow.py` (51 cases), Test 2pw plus `>tr` in the shadow render test, and regenerated goldens (only the two bullets differ).
- **Deviations from plan:** (a) The flow verbs have their own argparse parser in `plain_words_flow.py`, and the store's `main()` hands any argv whose first word is a flow verb to it; they are not subparsers of the store's parser. The store `--help` epilog names them. (b) `RETRY:` also takes `encoding` (for `BAD_TEXT:encoding`), next to the planned layout / too_long / empty / basis. (c) An `ACTION:show` carries `STATE:`, `REASON:`, `PLAN_SOURCE:`, `GENERATED_AT:`, `PRODUCER:` and `RECORD:` key lines, plus `PROGRESS_SOURCE:` / `PROGRESS_MARKS:` (from review change 5). (d) The post-review changes listed above: a stored or refused save followed by a failed readback stops; an unreadable task stops every readback; an unchecked draft is named.
- **Issues encountered:** A forward claim in `task-summarize.md` ("the board, trails and minimonitor show it") described t2524_3/4 work that does not exist yet. It was removed so the procedure states only current behaviour. Also, aidocs pages have no `depth` field, so they get the standing level finding, left as is as in earlier reviews.
- **Key decisions:** The flow never prints the producer's own text except on `show_unsaved`, which comes only after a real save failure, with the task identity established. Fixed user-facing sentences live in code (flow constants plus the store's describe helpers) so the displays can reuse them.
- **Live smoke (codex_live_save_smoke, post-phase): passed** before the review changes. A Codex shadow (GPT-6.3-Astra) followed this pane on t2524_2, which had an externalized plan and no entry. First `>t`: `begin` → continue, `prepare` → generate, `finish` → `ACTION:show` / `SAVE_RESULT:SAVED:838`. The record was `PRODUCER:shadow`, `PLAN_SOURCE:file`, with Goal / What changes / Approach and no `#`, `**` or bullets. The shadow printed the source line, `Progress:` and the offers line. Second `>t`: the record was byte-identical with the same `RECORD:`, and the shadow made no `finish` call (`prepare` → `ACTION:show`). `>tr`: `finish` → `ACTION:show` / `SAVE_RESULT:SAVED:777`, and `show` independently reported a new `RECORD:` and `STATE:fresh`. No Codex sandbox or approval issue occurred, so no Codex follow-up task is needed.
- **Documentation review:** `aidocs/framework/plain_words_store.md`: level=findings:1 (no `depth` field; left as is, aidocs convention), prose=ok, reader=not-run(untagged), claims=ok. `aidocs/framework/shadow_agent.md`: the same. `website/content/docs/skills/aitask-shadow.md`: level=ok, prose=ok, reader=not-run(not-beginner), claims=ok (one staged contrast and one over-broad "cannot be saved" claim were fixed during the review, and the keep-claim was narrowed after review concern 7). `website/content/docs/workflows/shadow-agent.md`: level=ok, prose=ok, reader=not-run(not-beginner), claims=ok. `check_links.py --build` passes.
- **Upstream defects identified:** None
- **Notes for sibling tasks:**
  - t2524_3 / t2524_4: use `plain_words_store.describe_state(state, reasons)` / `describe_reason` / `describe_source` / `STATE_LABELS` for the stale mark and the source line, rather than writing your own wording. `read_entry()` is unchanged.
  - t2524_5: the fixture-driven t2524_2 checks are automated in `tests/test_plain_words_flow.py`; the live items (Claude `E` run, a real draft and screen-only plan, scrolled-out plan, held lock or read-only store seen through the shadow, and progress after the followed agent advances) still need agents. The Codex basic path passed live here.
  - The flow's output contract: one `ACTION:`, then key lines, then `SAY:`, then the `SHOW_TEXT` block. The shadow routes only on `ACTION:`.
- **Manual-verification failure:** item "[t2524_2] the live runs under Codex (`e`) and Claude (`E`) described in child 2" failed; follow-up task t2626.
