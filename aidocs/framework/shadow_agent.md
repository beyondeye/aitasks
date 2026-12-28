# The shadow companion agent

Specialist guidance for the **shadow** agent — an advisory companion coding agent
that watches another running agent (the *followed agent*) and helps the user
reason about what it is doing. Read this when editing the `aitask-shadow` skill,
its capture / context helpers, the minimonitor trigger, or any code that
classifies or cleans up shadow panes.

The shadow is **advisory-only**: it is read-only with respect to the followed
agent and never sends keystrokes, answers, or any input into the followed pane.
It explains and suggests; the user acts.

When the shadow reviews a plan it also emits a structured, machine-parseable
**concern block** the user can selectively forward to the followed agent via
minimonitor's concern picker — see `.claude/skills/aitask-shadow/concern-format.md` for the format
and parser contract. For an *implementation* review the picker also splits the
list by the finding's **disposition** (derived from the body's terminal
`Disposition:` trailer), so items the shadow is not asking you to act on sit in
their own dimmed section and are skipped by bulk-select.

When some marker lines in the block could not be parsed, the picker's warning
banner is backed by an affordance: `u` opens a read-only view of the offending
lines plus the raw block region, so an over-bound split marker can be told apart
from a producer typo and reported. When *no* marker parsed — so there is no
picker to hang the banner on — that view opens directly instead.

## Pipeline: capture → context-fetch → skill

The shadow is built from three composable pieces. Workflow-phase detection is
**not** one of them: it is an advisory signal read alongside the capture, never a
pipeline stage the shadow must pass through — see "Phase detection (advisory)"
below.

1. **Capture** — `.aitask-scripts/aitask_shadow_capture.sh` reads the
   followed agent's current screen through the tmux gateway and emits cleaned,
   escape-free text on stdout. **It takes no pane argument in the normal flow**:
   it resolves the followed pane from the shadow's own `@aitask_shadow_target`
   binding, so the id never has to be transcribed by the model (see "Rule: the
   validated pane binding, not the argument, is the source of truth" below). An
   explicit `<pane_id>` remains supported for manual invocations and for callers
   that are not shadows. It is re-run on demand, so the shadow always reads
   the followed agent's *current* state rather than a frozen launch-time
   snapshot. A `-` argument cleans pre-captured text from stdin (also the test
   seam). All tmux access goes through `lib/tmux_exec.sh`
   (`tests/test_no_raw_tmux.sh`). The deep-analysis sub-procedures
   (`plan-explain` / `plan-challenge` / `plan-socratic` / `plan-assumptions` /
   `impl-challenge`) recapture with `--deep` (the script's
   `SHADOW_PLAN_CAPTURE_LINES`, default
   400) because a whole plan can exceed the 200-line default and be truncated to
   its tail; ordinary reads (explain-output, help-answer-prompt,
   diagnose-errors) stay at the default depth to stay cheap. Minimonitor's own
   capture of the *shadow* pane (the concern picker and its auto-offer) also
   uses `--deep`, for the same reason from the other side: what it is reading is
   plan-review output, and at the narrow width a shadow pane runs at, the
   200-line window can start inside the concern block and clip its opening
   fence (t1187).
2. **Context-fetch** — `.aitask-scripts/aitask_shadow_context.sh <task_id>`
   resolves the followed agent's task file and most-recent plan, emitting
   `TASK_FILE:` / `PLAN_FILE:` lines (`--siblings` adds `SIBLING:` lines). For
   deeper / historical plan content the skill calls the established public helper
   `aitask_explain_context.sh --max-plans N <files>`. Context is fetched only
   when the request needs it (most importantly when the screen shows an
   `AskUserQuestion` without its source task/plan visible); a `NOT_FOUND` or
   unknown task id degrades gracefully rather than blocking.
3. **Skill** — `/aitask-shadow`, a **user-invocable** static command (see "The
   skill" below) that ties the two helpers together and serves the user's
   free-form request.

## The skill (`/aitask-shadow`)

Source: `.claude/skills/aitask-shadow/` — the `SKILL.md.j2` authoring template
plus its sub-procedure `.md` files (the `plan-*.md` family, `impl-challenge.md`,
`impl-review-angles.md`, `concern-format.md`, `concern-triage.md`,
`plan-targeted.md`, `round-preamble.md`, `spawn-learn-skill.md`, `task-summarize.md`,
`approval-advice.md`). The inventory is pinned by Test 0 of
`tests/test_skill_render_aitask_shadow.sh`, which derives it from disk.

It is **user-invocable** (`user-invocable: true`) **and profile-aware** — the
canonical stub + `.md.j2` pair of `aidocs/framework/stub-skill-pattern.md`,
resolver key `shadow`. The two properties are independent, and it is worth
naming the confusion this doc used to encode: the skill's user-invocability
follows from the spawn path (a spawned agent CLI can only be triggered
non-headlessly by a slash command on argv, and a freshly spawned shadow has no
parent skill to read-and-follow a non-invocable one), but that argues **only**
for `user-invocable: true` — it never implied staticness. `aitask-explore` is
likewise both user-invocable and templated. The conversion also means the
sub-procedures are rendered into the Codex and OpenCode trees, which the former
"Source of Truth" redirects never reached.

Argument contract (unchanged by the conversion — the stub forwards ARGUMENTS
verbatim after stripping an optional `--profile <name>`):

```
/aitask-shadow <followed_pane_id> [<source_task_id>]
```

The launcher passes only the pane id (argv-safe) and, when known, the task id;
the skill self-captures the screen on demand — argv cannot carry 100+ KB of
screen text.

The skill runs **one instruction-driven flow** (no mode selector); the user's
free-form ask once it is running decides which capability applies:

- **Step 0 — greeting.** On startup, before any capture or fetch, it greets the
  user and presents its capability list, each entry **led by its shortcode**
  (see "Shortcodes" below). The list is **derived from Step 3**, which is the
  single source of truth — a maintainer note in `SKILL.md` forbids hardcoding a
  second copy (the drift this design exists to prevent); the codes ride along
  because each is the token that opens its Step 3 bullet.
- **Step 1 — capture, with a proactive suggestion.** After *every* capture (the
  first and each refetch) the shadow takes a lightweight look at what is
  *visibly* on screen and, if a capability is obviously useful, offers it
  unprompted (e.g. an `AskUserQuestion` is up, or the agent has stopped and is
  waiting on the user → offer `>q` to help decide, naming `>qd` for a full
  comparison; a plan
  awaits approval → offer to explain / challenge / surface assumptions). This is
  explicitly **not** a workflow-phase classifier and never gates what the user
  can ask — it is one advisory suggestion they can take or ignore.
- **Step 2 — context-fetch** as described above, only when the request needs it.
  It is also where a source task id is picked up when the launch arguments did
  not carry one — the id the rejection store is keyed by (see "Concern rejection
  store").
- **Step 3 — serve.** Simple, free-form-expressible asks are handled **inline**
  (`>e` explains the output / "what is the agent doing?" and gives no
  recommendation; `>q` and `>qd` help the user decide what to do now, at two
  depths the user picks. Both re-capture first, gather whatever context the
  decision needs without being limited to the captured output, and take the
  choices from the screen: an `AskUserQuestion`'s options, or, in any other
  state, the realistic next moves, with deeper capabilities offered by
  shortcode and never started. `>q` is the short answer — what is being
  decided and why it matters, the followed agent's recommendation and its
  reason when it gives one, then the shadow's own recommendation with a reason
  tied to the task, and why it differs when it does — with no pros and cons
  lists. `>qd` is the full comparison, run only when a comparison is asked
  for: the situation first, then each substantive option with a **Pros** list
  and a **Cons** list, then the recommendation. The menu's own free-text and
  chat controls are not options, and no point is invented to fill a list. Any
  ask for decision help that does not ask for a comparison is `>q`. The user
  types any answer themselves). Several **structured analyses** each live in a
  read-and-follow sub-procedure with a defined methodology (one summarises the
  task; one explains the plan's design decisions; four review a plan; one
  reviews the implementation; one diagnoses the followed agent's errors):
  - `task-summarize.md` — **the task in plain words** (`>t`, `>tr` to refresh):
    a non-interactive, task-first description for someone who has not read the
    task or the plan — `Goal:`, `What changes:` and (with a plan) `Approach:`,
    then a live `Progress:` paragraph. The description is **saved per task** in
    the plain-words store (`aitask_plain_words.sh`), which records what the
    text was written from and decides by code when it is out of date; `>t`
    prints the saved one, `>tr` writes it again. The procedure runs the
    helper's flow verbs (`begin` → look at the screen as `SCREEN:` asks →
    `prepare` → write from the returned bytes → `finish`, with `readback` when
    an answer is lost). Every branch — refusals, races, failures, the
    readback rule, deferring a refresh while a revised plan is drafted — is in
    that code, tested in `tests/test_plain_words_flow.py`; the procedure keeps
    only the screen look, the writing and the progress paragraph. The screen
    look is `round-preamble.md` §6's ladder (a draft-plan path on screen, then
    the delimited on-screen plan), because a followed agent still in plan mode
    has only a draft. On request only — never emitted at startup, after a
    capture, or as a proactive offer. Not a concern producer; of
    `round-preamble.md` it obeys §1 (the audience rule) and §6's source
    selection only — never its snapshot writes, round headers or review
    preambles. Store contract, flow verbs, lifecycle and staleness table:
    `aidocs/framework/plain_words_store.md`.
  - `plan-decisions.md` — **the plan's design decisions, in plain words**
    (`>pd`): the task in two or three sentences, then **only the choices that
    were real trade-offs** — a selection test (a reasonable engineer could have
    gone another way, each way gives something up, and it matters to the
    outcome), with no target count; zero, one or two decisions is normal. Each
    gets its realistic alternative, the plan's stated reason (or "the plan does
    not say why"), then two lists, one headed **Pros** and one headed **Cons**;
    a choice with no real con is dropped as not a trade-off. It never claims
    the plan rejected an option the plan does not mention. The selection test is the point: a target count or a
    fixed per-decision template makes the model pad the answer with routine
    choices (docs, tests, wiring) that bury the real trade-offs, so neither
    exists — keep it that way. The two headed lists are not such a template:
    they fix the shape of the pros and cons of a decision that already passed
    the selection test, and add no decision to fill. They are stated as the
    answer's format, with no colon after the heading, because gpt-6.2-sol
    wrote one prose paragraph per decision when the procedure showed
    `Pros: …` / `Cons: …` as example lines (t2368; measurement and the
    replay check are in `aidocs/benchmarks/shadow_q/`). Same inputs,
    plan-source ladder and on-request-only rule as `task-summarize.md`, but a
    looser audience rule (concrete names allowed); not a concern producer, so it
    does not compose with `>r`.
  - `plan-targeted.md` (`>pt`, t2567) — **targeted review of the whole plan
    against the user's priorities**: ordered criteria the user accepts, a
    strong / weak / mixed / unknown judgment per criterion, protected
    requirements checked separately, and one editable message for the user to
    forward; a repeat compares a revision against the same in-conversation
    baseline. On request only, never offered. Not a concern producer. See
    "Targeted plan review" below.
  - `plan-explain.md` — explain a plan to a non-expert: surface the technical
    subjects the plan rests on and offer per-subject introduction + motivation
    (multiSelect), then a plain-language walkthrough.
  - `plan-challenge.md` — adversarial stress-test: attack regressions, edge
    cases, wrong-shape, blast-radius / "edited unaware", verification gaps, and
    unstated dependencies; produce a prioritized list and separate fatal from
    fixable.
  - `plan-socratic.md` — open-ended, non-leading questions (2–4 at a time) that
    lead the user to examine the plan's own reasoning.
  - `plan-assumptions.md` — enumerate the plan's assumptions
    (environment / data / behavior / sequencing / intent) and flag the
    load-bearing-and-unverified ones first.
  - `impl-challenge.md` — adversarially review the **implementation** (the code
    actually written), at one of four effort tiers (quick / default / advanced /
    deep) whose angle texts live in `impl-review-angles.md`. It opens with a
    **review-state assessment**: resolve the plan, resolve the diff as the
    *composite* of four channels (committed / staged / unstaged / untracked),
    list the included paths, and state the attribution limit. The assessment
    **states, never prompts** — see the anti-gating note below. Tier resolution
    is: a tier named in the user's ask, else the profile's
    `shadow_impl_review_tier`, else a 4-option prompt.
  - `plan-diagnose-errors.md` — diagnose skill/helper errors the followed agent
    hit (tool-call errors / retries), present candidate concerns for the user to
    pick from, and offer to spin chosen ones into `/aitask-explore` fix-tasks.
    On-request only — never offered proactively. (Detailed signal list lives in
    the sub-procedure, not here.)
  - `concern-triage.md` (`>ct`, t2527) — the cost-benefit triage of the shadow's
    own latest concern block: a verdict per costly concern, cheaper alternatives,
    a whole-task view, and the block re-emitted for the same picker. On request
    only; the entry point adds a one-line offer after a round that raised a
    costly concern. A re-emitter, not a concern producer. See "Cost-benefit
    triage" below.
  - `approval-advice.md` (`>ap`, t2419) — explain a followed Codex agent's
    command-approval dialog and, for a narrow command recovered exactly, a
    checked `prefix_rule`; the save is a command the user runs. Not a concern
    producer. See "Approval advice and rule saves" below.

  **Shortcodes (t1771).** Every Step 3 capability opens with a `>`-prefixed
  code — `>e` explain the screen, `>q` help decide what to do now (short),
  `>qd` the same decision as a full comparison with pros and cons, `>t` the
  task in plain words (`>tr` writes it again), `>pd` the plan's design decisions with their pros and cons,
  `>pt` a targeted review of the whole plan against the user's priorities,
  `>px` / `>pc` / `>ps` / `>pa` explain / challenge / socratic /
  assumptions on the plan, `>i` review the implementation, `>r` recheck, `>ct`
  triage the shadow's own concerns (optionally followed by concern ids), `>ap`
  command-approval advice (not `>pa`), `>d` diagnose, `>l` learn a skill — plus `>f` (refetch, Step 1) and `>?` (reprint
  the list). The rules, stated once in Step 3's "Shortcodes" subsection: the
  `>` is **always required** (a bare `t` is prose, never a code — there is no
  whole-message bare form); a code is recognised anywhere in a message when the
  message is *asking for it*, while a code merely *mentioned* (a question about
  it, a quoted example, a negated or hypothetical use) is answered in words and
  runs nothing; the registry is closed, so an unrecognised token is reported and
  the list reprinted rather than guessed at. Two codes compose: `>i` takes a
  tier digit (`>i1` quick … `>i4` deep) that ranks as **explicit wording** in
  `impl-challenge.md`'s resolution order — it beats the profile's
  `shadow_impl_review_tier` and needs no "inferred tier" line, while a digitless
  `>i` is the generic ask — and `>r` takes a review code (`>rpc`, `>ri`/`>ri3`,
  `>rpa`, `>rd`) naming which review gets a new round; bare `>r` re-runs the
  last one. Only the four round-headed concern producers compose with `>r`,
  because a "round" is defined for nothing else. The greeting derives the codes
  from the bullets (no second copy); `tests/test_skill_render_aitask_shadow.sh`
  Test 2s pins that every code and the rule text survive rendering and that the
  bare form stays absent.

  Every sub-procedure that emits a concern block —
  `plan-challenge.md`, `plan-assumptions.md`, `plan-diagnose-errors.md` and
  `impl-challenge.md` — first consults the per-task rejection store and drops
  concerns the user already rejected, reporting how many it suppressed (see
  "Concern rejection store"). Each also writes a fixed review label —
  `Review: plan challenge`, `Review: plan assumptions`,
  `Review: error diagnosis` or `Review: implementation` — on the line directly
  above the block's opening fence, so the block's origin is visible where it is
  read; the label is unparsed prose (rules in `concern-format.md`, "Prose around
  the block that is not parsed").

  A broad ask ("review this plan") runs several sub-procedures in sequence.

## Approval advice and rule saves

`>ap` (`approval-advice.md`, t2419) is the shared entry point for advice about a
followed agent's command-approval prompt. Codex is the only adapter; OpenCode
parses as `UNSUPPORTED` (`AGENT:opencode`) until its adapter lands (t2420), and
Claude Code is out of scope.

**Two helpers, opposite trust.**

| Helper | Who runs it | Allowlisted |
|---|---|---|
| `aitask_shadow_approval.sh` (`parse`, `check`, `scope-evidence`, `handoff`) | the shadow | yes, all 5 touchpoints |
| `aitask_shadow_rule_apply.sh` (`lib/shadow_approval.py apply`) | the user, in a terminal | **never** (`NEVER_ALLOWLIST_HELPERS` in `aitask_audit_wrappers.sh`) |

Both share `lib/shadow_approval.py`. The read-only helper writes nothing outside
its own temp files; `handoff` prints an `APPLY_COMMAND:` line that the shadow
shows and never runs.

**Why the user runs the write.** Everything the shadow can start runs as the
same OS user, so a staged request, a popup or a key read could all be completed
by the agent itself; none proves a human confirmed. So the workflow puts the
write in the user's hands: the shadow only prints the command, its skill
forbids running it, and no agent allowlist names it. The apply command refuses
unless stdin and stdout are both a TTY (`APPLY_REFUSED:not_interactive`), which
rejects non-interactive use such as an agent's ordinary captured tool call. That
check is `isatty()`, not proof of a person: a program driving a pseudo-terminal
can answer it (`tests/test_shadow_rule_apply.py` does exactly that). Not
claimed either: protection against an agent that ignores the skill and edits
rules files with its own shell. The skill's guardrail forbids both.

**`parse` (the dialog record).** Reads the bound pane (or stdin with `-`) and
classifies the **last** dialog occurrence by structure, using the
`codex_permission` / `codex_yes_proceed` patterns from
`monitor/prompt_patterns.py`: `LIVE` (the footer is the last non-blank line,
with header, `$` line and option 1 above it; the dialog is modal, and on 0.173
nothing is drawn below it, so any output below the footer is
`RESOLVED`/`output_below_dialog`), `CLIPPED` (the `$` script spans several lines,
because Codex 0.173 hard-wraps it, sometimes mid-word; or it contains `…`, option 2's
backtick is unclosed, or the header is scrolled off), `RESOLVED` (followed by
"You canceled/approved", or not at the bottom), `NONE`, `UNSUPPORTED`. The
script splitter approximates Codex's documented `bash -lc` rule (plain words
joined by `&& || ; |`) and reports `SPLIT:no` for anything else; it is evidence,
not a certificate. For a compound script, option 2 offers the **first** command
(measured on 0.173).

**Rule safety lives in code, not only prose.**
- *Launcher floor* — a pattern led by a generic launcher (`tmux`, `nohup`,
  `env`, `sudo`, `ssh`, `docker`, `npx`…) is refused. For a shell or other
  interpreter only a **recognised direct script invocation** passes: the token
  right after it (after `run` for `deno`/`bun`) must be a script file carrying
  that interpreter's source extension (`SCRIPT_EXTENSIONS`: `.sh` for shells,
  `.py`, `.js`, `.ts`…). **Any** option there is refused (`interpreter_option`):
  `bash -s x.sh` reads the program from stdin and `x.sh` is only `$1`, and
  `python -m` runs a module. So is a bare word (`interpreter_mode`),
  which may be a mode rather than a script (`node inspect x.js` is the
  debugger, `deno repl`, `bun x`). An interpreter alone is `interpreter_only`.
  `bash script.sh check` passes.
- *Required examples* — `handoff` and `apply` need a `--not-match` (the most
  dangerous sibling) and an `--admitted` example. Every admitted example must
  itself match the rule (`admitted_example_outside_pattern`; in `check` an
  unmatched one is `MISMATCH` and fails the check), because apply lists them
  as "would ALSO be allowed", and apply's validation requires `allow` for each.
  Then `CHECK:PASS` from
  `codex execpolicy check` (exit 0 with `"decision":"allow"` on a match; an
  inline `not_match` violation fails the file to load).
- *User-scope shape predicate* (`scope-evidence`) — eligible only for an
  absolute, non-interpreter program followed by bare words matching
  `^[A-Za-z][A-Za-z0-9._-]*$`, none naming an existing path under the project
  or the pane cwd. Withheld reasons: `program_depends_on_path`,
  `interpreter_program`, `option_or_path_in_pattern`, `names_existing_path`.
  It is a precondition on shape rather than a list of known options because
  operand semantics (`--git-dir=metadata`) cannot be established in general;
  real-codex tests show the hazards (two `PATH`s, two repos) it refuses.

**The apply sequence** (`--scope`, `--dest`, `--pattern`, examples, `--source
live|user`, and for `live` the carried `--pane`, `--pane-socket`, `--pane-cwd`,
`--environment`, `--script`, `--script-sha`):
1. TTY gate.
2. Recompute floor, examples, scope predicate and destination; a destination
   different from `--dest` needs `use-current` first, which never writes by
   itself (`APPLY_DECLINED:dest_mismatch` otherwise). The chosen path must also
   be **physically** that scope's rules file (`dest_problem`): its directory's
   `realpath` must be `<realpath(project)>/.codex/rules` (project) or
   `<realpath(CODEX_HOME)>/rules` (user), the file must not be a symlink, and a
   project rules directory that *is* the user one (`CODEX_HOME=<project>/.codex`)
   is refused. Otherwise a symlinked `.codex/rules` could turn a project save
   into a user-wide rule and skip the user-scope checks. `handoff` refuses the
   same cases, and the write re-checks under the lock before `os.replace`.
3. Evidence per source: `--command` must start with the pattern; `live` needs
   `--pane`, `--script` and `--script-sha` non-empty and the context flags
   (`--pane-socket`, `--pane-cwd`, `--environment`) passed — an empty value is
   context `handoff` could not read and makes freshness `unverifiable`
   (`confirm`), an omitted flag is missing evidence — plus
   `sha256(--script)` = `--script-sha` and `--command` ∈ `split_script(--script)`; `user` must carry **no** pane evidence
   (`APPLY_REFUSED:inconsistent_evidence`).
4. Resolve `codex` with `shutil.which` and show it before running it.
5. Freshness pass 1 (`live`): re-capture the pane and compare state,
   `SCRIPT_SHA`, `Environment`, cwd and socket. Only `match` allows `y`;
   `changed` / `gone` / `unverifiable` show original and current side by side
   and require `confirm`. `user` always requires `confirm`.
6. After a `y`, freshness pass 2; a change while the prompt waited re-asks on
   the `confirm` path.
7. Under `flock` on `<rules dir>/.aitask_shadow.rules.lock` (separate file,
   because `os.replace` swaps the inode): `APPLY_NOOP` if the rule is present;
   else append to a same-directory temp copy, validate the whole file with the
   confirmed `codex`, `os.replace`, `APPLIED:<abs dest>`.

The destination is a dedicated `aitask_shadow.rules` (project:
`<project>/.codex/rules/`, loaded only when Codex trusts the project; user:
`${CODEX_HOME:-~/.codex}/rules/`), never `default.rules`, which Codex writes
for the user and which this repo tracks as its helper allowlist. Rules load at
Codex startup, so a saved rule needs a restart, and saving never answers the
live approval.

**Tests.** `tests/test_shadow_approval.py` (parse fixtures measured on 0.173 in
`tests/shadow_approval_fixtures.py`, split, scope, check, handoff, real-codex
hazards), `tests/test_shadow_rule_apply.py` (a PTY drives the real wrapper;
`tests/shadow_approval_stub.py` provides a stub `codex` and a private tmux
pane), `tests/test_shadow_rule_apply_not_allowlisted.sh`, and Test 2ap in
`tests/test_skill_render_aitask_shadow.sh`.

**Adding an adapter (t2420).** Emit the same `parse` keys for the agent's
prompt, then supply its own rule format, check and apply specifics, and move
its row in the adapters table of `approval-advice.md`.

## Spawn path and binding

The shadow is launched with the `e` key (`E` to pick the code agent / model
first) from **two** surfaces: **minimonitor** (`action_launch_shadow` in
`monitor/minimonitor_app.py`, acting on the followed agent) and **`ait monitor`**
(`monitor/monitor_app.py`, acting on the *selected* agent). Each resolves the
agent's pane id and task id, builds the command via the `shadow` codeagent
operation (`aitask_codeagent.sh`), and delegates the mechanics to the shared
`spawn_shadow` in `monitor/monitor_core.py` — by default a split in the **same
window**, configurable to a separate window.

Each app keeps a thin `_spawn_shadow` method. These are **policy adapters, not
pass-through seams**: the two decisions below differ per app, and inlining them
at both call sites in each app would replicate them four times instead of twice.

The spawn glue sets the pane-scoped tmux user option
`@aitask_shadow_target = <followed_pane_id>` (constant `SHADOW_TARGET_OPTION` in
`monitor/monitor_core.py`) on the new shadow pane. That option is the
**authoritative** classifier *and* lifecycle binding: it drives exclusion from
agent lists, the `kill_agent_pane_smart` real-agent count, and the
`aitask_companion_cleanup.sh` auto-kill when the followed agent dies. Because an
unstamped shadow is indistinguishable from a real agent *forever* — it lists as
an agent, is targeted by `k` / `n`, counts as a real sibling, evades the
duplicate guard, and is never cleaned up (job 1 matches on the marker) — a stamp
failure is retried once and then the just-created pane is **killed**; no cleanup
hook is installed and the caller reports an error. See `tui_conventions.md`
(companion-pane section) and `tmux_gateway.md` (multi-agent per window).

**Codex panes launch inline, shadows included.** codex-cli 0.160.0 runs its
TUI on the alternate screen by default, where tmux keeps no scrollback. The
deep captures of a shadow pane (`--deep`, the picker's deeper retry) then saw
only the visible rows: a concern block that had scrolled off parsed truncated,
and scrolling the Codex view changed what `c` offered. A followed Codex agent
lost its history the same way, for the shadow's captures and for copy mode.
Every framework Codex launch therefore carries `-c tui.alternate_screen=never`
through `CODEX_TUI_OVERRIDES` in `lib/agent_string.sh`. That one array is
expanded by both Codex argv builders: `aitask_codeagent.sh` (every `invoke`
operation, including the `invoke raw --resume-session` restore arm) and
`aitask_skillrun.sh`. It uses the config form, not the `--no-alt-screen` flag,
because an unknown flag is a hard error on older Codex builds. No other agent
carries it.

A shadow can be frozen and restored, even though Freeze-All never selects one.
Freeze-All acts on the panes `discover_panes()` returns, and discovery excludes
shadows. But `aitask_frozen.sh freeze <pane_id>` calls `agent_freeze.freeze_pane`
directly, and nothing on that path checks `@aitask_shadow_target`. Such a
shadow comes back through `invoke raw --resume-session`, which carries the
shared overrides, so it stays inline.

### Rule: the validated pane binding, not the argument, is the source of truth

A pane id that travels through a model can be mangled — a Codex shadow was
observed transcribing `%237` as `%7`. The dangerous case is not a mistyped id
that fails: it is a mangled id that happens to name a **live** pane, because the
capture then *succeeds*, raises nothing, and the shadow advises on another
agent's work. `aitask_shadow_capture.sh` closes that structurally (t1319).

- **No argument ⇒ resolve from the binding.** The helper reads
  `@aitask_shadow_target` off its own `$TMUX_PANE` and captures that. The
  skill's Step 1 and every `--deep` sub-procedure use this form, so in the
  spawned flow the id never enters the model's token stream at all.
- **The binding counts only if it is on the gateway server.** `ait_tmux`
  addresses the dedicated `ait` socket while `$TMUX_PANE` names a pane on
  whatever server the *caller* is attached to, and **pane ids collide across
  servers**. One `display-message` fetches `#{socket_path}` and the option
  together and compares the socket against `$TMUX`'s; a mismatch yields
  `cross-server`, never a binding. Without this the helper could read an
  unrelated gateway pane's binding and capture *its* followed agent.
- **Four states, deliberately not three.** `shadow_self_target` returns `""`
  (no `TMUX_PANE`), `unbound`, `bound:<id>`, or `cross-server`. "Verified
  unbound" and "could not verify" must stay distinct — collapsing them is what
  reopens the hole on the explicit-argument path.
- **An explicit `<pane_id>` is checked against that state.** Allowed with no
  tmux context, or same-server-unbound, or same-server-and-matching; **refused
  with exit 2** when the binding names a different pane, and when the caller is
  `cross-server`. `--any-pane` overrides.
- **A bounded wait bridges the stamp race.** `spawn_shadow` stamps the option
  only *after* `launch_in_tmux` returns, so a shadow's first capture can outrun
  its own binding. The no-argument path polls for `SHADOW_BIND_WAIT_MS`
  (default 2000) and then **fails closed** — it never falls back to a guess.
  Only `unbound` is waited on; `""` and `cross-server` are properties of where
  the process runs and cannot change. The explicit path never waits, so the
  per-tick TUI capture is not slowed.

**One sanctioned opt-out.** `capture_shadow_text` (`monitor/monitor_core.py`)
passes `--any-pane`, for two independent reasons: its pane id comes from
`find_shadow_pane`, so there is no transcription to guard; and a TUI run from the
user's personal tmux while the framework is on `-L ait` is a cross-server caller,
whose refusal would reach the user as a silent "no concerns" (the call sends
stderr to `DEVNULL` and maps a non-zero exit to `None`). Do not copy the flag to
any caller whose pane id is model-supplied — the learner spawned by
`spawn-learn-skill.md` deliberately does **not** use it.

`tests/test_shadow_capture.sh` proves each guard against live tmux, including a
two-server fixture with **colliding pane ids** and a launch-order fixture that
stamps only after the capturing pane has started.

### Rule: `companion_pane` is per-app policy, never `TMUX_PANE`

`spawn_shadow` takes `companion_pane` as an explicit keyword parameter and
**never reads `TMUX_PANE` itself**. The value is the pane
`aitask_companion_cleanup.sh` despawns once the followed agent's window holds no
real agent besides the dying one — and that script's job-2 `kill-pane` has **no
marker check and no confirmation**.

- **minimonitor passes its own `TMUX_PANE`.** It *is* the followed agent's
  companion and shares its window, so it should be despawned with the agent.
- **monitor passes `None`** (meaning "bind to the newly created shadow pane").
  The monitor is not the agent's companion and normally lives in another window;
  passing its own pane would make the agent's exit **kill the monitor**, on an
  arbitrary delay, after the session that armed the hook has ended.

The shadow itself is cleaned up either way: job 1 kills every pane in the session
whose `@aitask_shadow_target` matches the dying agent, regardless of what
`companion` names.

### Rule: the cleanup hook is append-only, never an overwrite

A bare `set-hook -p … pane-died` writes index `[0]` and therefore *replaces*
whatever sits there. Two panes can each be a companion of the same agent (a
minimonitor arms it, then a monitor-side spawn arms it again), so
`attach_companion_cleanup_hook` (`lib/agent_launch_utils.py`) never overwrites. It
returns which of three things happened:

- `"existing"` — a `pane-died` hook already invokes
  `aitask_companion_cleanup.sh`; nothing is installed. Complete because job 1 is
  marker-driven, so the new shadow is still cleaned up and the prior companion
  contract survives.
- `"unverified"` — the `show-hooks` probe failed, so "no hook" cannot be
  distinguished from "someone else's hook". **Fails closed**: installs nothing.
  Overwriting is silent and persistent; skipping merely leaves a shadow to close
  by hand, which is bounded and visible. Callers surface this as a warning.
- `"installed"` — appended at the first free `pane-died` index, so an unrelated
  `pane-died` hook is preserved rather than destroyed.

`remain-on-exit on` is set in every case (idempotent, and the pane should still
fire `pane-died` for a hook someone else armed).

Because the hook is append-only, its `companion_pane` argument is a
**best-effort hint, not the cleanup authority** — it can only ever name whichever
companion armed the hook first, and `spawn_shadow` passes
`companion_pane or shadow_pane`, so from the full monitor (where `companion_pane`
is `None`) it names the shadow's own pane. `aitask_companion_cleanup.sh`
therefore discovers *both* companion kinds from their markers —
`@aitask_shadow_target` for shadows, `@aitask_monitor_kind` for
monitor/minimonitor companions — and falls back to the argument only for a pane
predating the markers. See "Companion pane auto-despawn" in
`tui_conventions.md`.

### Where these two rules are proven

`tests/test_monitor_shadow_pick.py` pins them through mocks — it can show which
arguments the monitor passes, not what they do. The executable proof of the
*effect* is `tests/test_monitor_shadow_spawn_live.sh`: it spawns a shadow from
the real `MonitorApp` action against a throwaway tmux server, lets the
`pane-died` hook fire, and watches the shadow die while a monitor stand-in pane
in another window survives — plus the `"existing"` / append-at-`[1]` branches and
the focus-retention contract on both placements.

That test is **tmux-destructive** and calls `require_clean_ait_server`
(`tests/lib/tmux_isolation.sh`) *before* `require_isolated_tmux`: isolation alone
cannot contain `aitask_companion_cleanup.sh`, which reaches tmux with raw,
un-flagged calls by design.

### Rule: creating a shadow uses a live lookup, not the snapshot cache

`find_shadow_pane` (and `_current_shadow_pane_id` in the monitor) answer *"is
there a shadow to **read**"* — the preview, key forwarding and the concern
picker, where lagging a refresh tick is the intended cheapness. They cannot
answer *"may I **create** one"*: the cache can only report a shadow it has
already observed, leaving a multi-second double-spawn window. The launch guards
therefore use `find_shadow_pane_status`, which discriminates a failed query from
a verified absence, and **refuse on both** a found shadow and an unverifiable
one. `spawn_shadow` re-checks immediately before launching, so the seconds an
`E` picker dialog stays open are covered too.

### Rule: monitor-side spawns must not steal window focus

Both `launch_in_tmux` placement branches select the new pane's window by default
(`select-window` after the split; `new-window` without `-d` creates *and*
selects). `TmuxLaunchConfig.select_window` (default `True`, preserving every
pre-existing caller) turns that off: **minimonitor passes `True`** (its client is
already on that window, so the argv is unchanged) and **monitor passes `False`**,
because being yanked to the shadow's window would defeat the shadow preview
column the monitor exists to show.

### Rule: a companion added beside a helper is a full-height right column

A companion minimonitor is normally spawned first, so a shadow split off the
agent afterwards lands between them: `[agent | shadow | minimonitor]`. The
reverse order also happens: `ait minimonitor --respawn-all` filling in a
companion, the TUI switcher's companion key, or any `maybe_spawn_minimonitor`
call after a shadow opened. In that order, a split of the agent's own cell
would insert the companion between the agent and the shadow.

`_companion_check_and_split` (`lib/agent_launch_utils.py`) therefore adds `-f`
whenever `_scan_companion_window` reports a bound helper in the window (a
shadow or a scratchpad, `_CompanionScan.has_helper`). The companion then spans
the window's full height at its right edge. A frozen stand-in is never a
helper, and a window without one keeps the plain split.

`-f` alone is not stable. tmux takes the new column from the existing ones in
proportion, and `kill-pane` of a companion gives its columns to the shadow, so
without a correction fleet despawn / fill-in cycles shrink the agent every
round. After a beside-helper split, `_normalize_companion_row` makes one
geometry read and at most one `resize-pane -x` of the agent, in layout-cell
units like `split-window -l` (resizing the shadow instead would grow the
companion):

- It acts only on the ordinary row `[agent column | its shadow | companion]`,
  checked by `_companion_row_layout` from pane ordering and vertical extents,
  never from widths. The shadow must be bound to the agent, and besides the
  agent, its column may hold only scratchpads bound to that agent (bindings
  are read whitespace-stripped, as every other binding reader does): a shadow
  moved in from another window (`join-pane` keeps its binding), or a second
  agent, a shell or a frozen stand-in stacked in the column, makes it a
  different arrangement, which keeps the full-height split and gets no resize.
  A pane too narrow for its scrollbar draws none, so its `#{pane_width}` and
  `#{pane_left}` stop describing its cell. The companion's own extent is the
  full-height reference, which accounts for pane title rows.
  Every pane must report the same `pane-scrollbars` / `-position` / `-style`
  settings: the companion's scrollbar overhead (`width − #{pane_width}`) then
  gives the minimum cell (overhead + 1) of the other two columns as well.
- `_companion_row_target`: of the cells the agent column and the shadow share,
  the shadow keeps `tmux.shadow_pane_width` when that leaves the agent at
  least 20. Otherwise the agent gets 20, or half of a very tight row, as a
  floor. The result is clamped so neither neighbour drops below its minimum
  cell. When both minima cannot fit, nothing is resized.
- The shadow launch reads `tmux.shadow_pane_width` with
  `shadow_pane_width_setting` and passes the raw value to `split-window -l`.
  The restore uses `shadow_pane_effective_width`, the same value floored at 1,
  because tmux clamps `-l 0` to a one-column shadow.

Every other arrangement is left as tmux made it: two agents, a hand-arranged
row, a vertical shadow (it sits in the agent's column, where `-f` alone is
stable), or mixed per-pane scrollbar settings. A shadow widened by hand is set
back to the configured width on the next fill-in.

Proven by `tests/test_helper_panes.py` (`CompanionGeometryTests`: the split
argv, the layout guard, the target table and its invariant) and, against a
real server over repeated kill + fill cycles, by
`tests/test_companion_geometry_live.sh`. That file includes title rows,
narrow windows, one-column shadows, pane scrollbars (skipped on a tmux
without them) and a pre-fix control.

## Feedback freshness (staleness detection)

When many agents are followed in parallel, the followed agent can race ahead —
often *while the shadow is still thinking* — so the shadow's advice silently
becomes stale. This is surfaced by comparing **times** (t1104): *when* the shadow
last read the followed pane vs *when* the followed pane last changed. A
timestamp is used rather than a content signature deliberately — an exact
snapshot hash of a live terminal is too brittle (a render settling by a single
character reads as "stale" even when the agent is idle).

- **Stamp (in `aitask_shadow_capture.sh`).** On every capture, when the helper detects
  it is running *inside a shadow pane* (its own `$TMUX_PANE` carries a
  gateway-validated `@aitask_shadow_target` — the same `shadow_self_target`
  lookup the resolution rule above uses) and is capturing that bound followed agent, it stamps the
  current wall-clock epoch onto its own pane:
  `@aitask_shadow_analyzed_at = <epoch>` (`SHADOW_ANALYZED_AT_OPTION` in
  `monitor/monitor_core.py`). Automatic (no flag, no skill-markdown change) and
  self-guarding: minimonitor's own captures run from a non-shadow pane and never stamp;
  the `-`/no-`TMUX_PANE` paths never stamp. Best-effort — a stamp failure never breaks
  the capture.
- **Compare (`monitor_core.compute_shadow_staleness`, driven by minimonitor).** On every
  *other* refresh tick (~6 s at the 3 s default — the concern auto-offer still runs every
  tick), once a shadow pane is bound, the comparison reads the cheap
  `@aitask_shadow_analyzed_at`, then compares it to when the followed pane
  last changed (`TmuxMonitor.get_last_change_wall`, derived from monitor_core's existing
  change detection). If the followed pane changed **after** the stamp (beyond a
  one-refresh-tick epsilon that absorbs detection lag) ⇒ **stale**. The comparison itself
  is shared in `monitor_core` (a tri-state `True` / `False` / `None`, where `None` means
  "could not tell") so any monitoring surface can reuse it; the caller owns the display.
  Minimonitor shows a live
  `#mini-shadow-stale` warning line — including how old the shadow's read is
  ("analyzed Ns ago") — appends a STALE marker to the concern auto-offer, and passes
  `stale=` to `ConcernPickerModal` (a red banner) so stale concerns are not forwarded
  unaware. Failure-safe: an unreadable/malformed stamp or a not-yet-observed followed
  pane *preserves* the previous state and never clears a standing warning; an absent
  stamp (shadow has not analyzed yet) shows nothing.

An idle agent (e.g. sitting at a plan-approval prompt the shadow just read) has not
changed since the stamp, so it correctly reads **current**; an agent that emits new
output after the shadow read it reads **stale**.

### Block age vs read recency (t1493)

Read recency answers *"did the shadow look recently?"* — never *"was the block on
screen produced by that look?"*. A shadow that refetches the pane and then answers
in **prose** restamps `@aitask_shadow_analyzed_at` without emitting anything, so
read recency clears while the previous round's concerns sit there being re-offered
as current. That is not hypothetical: a recheck round can produce no block at all
(prose only), and a concern raised in such a round never reaches the picker — which
is why the routing rule below and this signal exist together.

So there are **three** freshness signals, and every surface must say which it uses:

| signal | question | implementation |
|---|---|---|
| **block identity** | has *this block's text* changed? | `concern_parser.concern_block_signature` |
| **read recency** | did the shadow *look* after the agent's last change? | `monitor_core.compute_shadow_staleness` |
| **block age** | was this block *produced* after the agent's last change? | `monitor_core.compute_block_age_staleness` |

- **Source.** The block's own `Round: <N> @ <ts>` header (t1159_1) — see
  "The round header" under "Review-loop automation" below for its consumer
  roles, and `concern-format.md` for the grammar.
  `concern_parser.parse_reviewed_at_epoch` converts `<ts>` to an epoch —
  strictly, via a canonical round-trip, returning `None` for anything but the
  documented shape.
- **Clock trust.** The producer shell-sources `date -u +%Y-%m-%dT%H:%M:%SZ` in
  the shadow pane; `get_last_change_wall` derives from `time.time()` in the
  monitor process. **Same host**, so the epochs are directly comparable. This
  assumption is stated rather than implicit: it is what makes a bare subtraction
  legitimate.
- **Applicability is a third state, not uncertainty.** `BlockAge.applicable` is
  false when the capture shows no block at all, and `combine_staleness` then
  returns read recency untouched. Without that, a shadow used only to explain the
  screen would show "freshness unknown" forever, about feedback that does not
  exist. A block that *is* present but whose age cannot be established (no
  header, clipped header, unparseable timestamp) yields `None` — real
  uncertainty, which never clears a standing warning and never reads as current.
  **The gate protects one input; a consumer of the JOIN needs its own** (t1573).
  Read recency stays well-defined with no feedback in sight — "has the shadow
  re-read since the agent changed?" has an answer either way — so
  `combine_staleness` correctly hands it back, and minimonitor's banner
  consequently warned that "shadow feedback is stale" about an explain-only
  shadow that had never emitted a block. `combine_staleness` was *not* changed
  (its other callers, both picker paths, are correct): the existence gate lives
  at the banner, in `MiniMonitorApp._record_banner_staleness`, which reuses
  `age.applicable` rather than re-deriving the predicate.
- **Join.** `monitor_core.combine_staleness` — `True` wins, then `None`, then
  `False`.

**Two derived attributes in minimonitor, deliberately distinct:**
`_shadow_read_recency` is a `ReadRecency(stale, analyzed_at)` tuple written only
by the throttled compare (the verdict and the stamp that produced it, bound
together so they cannot desync; `_shadow_feedback_stale` is a read-only property
over its verdict). `_shadow_stale_combined` is the joined verdict the
banner shows. Anything choosing a trigger — including the review-loop
automation — should pick between them deliberately.

**Surface ownership.** The minimonitor `#mini-shadow-stale` banner owns the
continuous warning **including the became-stale transition**, recomputed every
tick. The concern picker owns the actionable warning and recomputes from its own
capture (never the tick cache — a newer round may have arrived, or the action may
have taken a deeper re-capture). The auto-offer toast is one-shot: both apps
return early on an unchanged block, so a block that goes stale in place can never
re-toast, and that is correct — a toast announces arrival, not ageing. For the same
reason a wrong toast is never corrected, so minimonitor measures read recency once
more for each block it announces (`_measure_recency`) and joins it with block age.
The stored verdict may be a tick old, and it outlives a failed read. That
measurement is not stored, and an unreadable one does not clear a standing warning.
`ait monitor` has no continuous banner, so its picker is the sole owner there; the `!`
badge's clearing edge is t1448's.

**The list-row concern cell (t2526).** Each minimonitor list row with a bound
shadow shows one character after `◆`: the count of concerns that need
addressing (blocking + follow-up, the picker's own count), `0` for a clean
round, `+` for ten or more, and `?` for a block the row cannot read. Its colour
says only the feedback's freshness: red stale (the stale banner's colour),
yellow unknown, and no style at all when current, so a current count takes the
name's own colour and is never mistaken for an Active shadow's green `◆`.
Severity is deliberately not colour-coded on the row, so each channel carries
one meaning; the picker shows it. The encoding lives once, in
`monitor_shared.shadow_concern_mark` (fresh is the empty style), and
`format_concern_cell` renders it (the bare character when the style is empty,
never an empty `[]` tag) for both `format_shadow_glyph(concern=…)` and the `H`
legend. `ait monitor` keeps `◆!` (t1448 can adopt the helper).
- **Derived once, in the producer.** `TmuxMonitor` derives the verdict and puts it
  on the shadow's snapshot (`PaneSnapshot.shadow_concerns`), for the status server
  and the in-process fallback alike. A minimonitor only draws it, so two of them
  never disagree and a freshly started one shows a standing stale verdict. A
  snapshot with no verdict draws a yellow `?`, never a bare `◆`. The verdict is
  judged whenever either side changes: a partial refresh of only the agent
  re-judges the retained reading (`_judge_shadow_concerns`) without parsing again.
- **Tolerance per project.** The block-age compare allows for the refresh interval
  of the project the row belongs to (`refresh_seconds` in the session config), not
  the server's tick interval, which is the minimum over all projects. The
  in-process fallback has no per-project config and uses its own interval.
- **Only the newest shadow counts.** When an agent has two shadows and the newest
  one's capture fails, the older one's record is shown with no verdict and no loop
  state (`_newest_bound_shadows`).
- **Zero extra tmux traffic.** The tally is read from the raw tick capture the
  producer already holds (`concern_parser.read_raw_concerns`, which
  rebuilds tmux soft wraps from the pane width; measured against real tmux in
  `tests/data/concern_wrap/`). Freshness is **block age only**:
  `compute_block_age_staleness` against `get_last_change_wall`, an in-process
  lookup. Read recency is deliberately not used on rows, because it costs a tmux
  option read per shadow per tick. The residual: a shadow that read the pane
  before the agent's change but wrote its block after it reads fresh.
- **A retained verdict, under the same preserve rule.** The cell keeps a record
  per followed pane (`shadow_status.next_concern_row_record`): a standing
  stale verdict survives a tick that cannot tell (a narrow pane whose fences
  wrapped, an unreadable last change), a current one degrades to unknown. The
  feedback key is the validated round identity (`concern_parser.round_identity`),
  not the block signature, which a reflow re-hashes. An unreadable header is
  "same feedback", never "new feedback", so it can only keep a warning, not
  drop one. A different shadow pane starts from nothing, and so does a narrow
  capture that positively names a different round still being written (the
  old count no longer describes the shadow's feedback).
- **One-tick resize residual.** A pane that shrank between discovery and
  capture reports a width larger than its rows were wrapped at, so that tick's
  rejoin repairs nothing and a count can be misread until the next refresh. A
  row wider than the reported width (the opposite race) reads `?`.

**The banner's two suppressions** (t1573). Both live in
`MiniMonitorApp._record_banner_staleness`, in front of the single preserve rule
in `_record_combined_staleness` (which is unchanged — each suppression is an
explicit `False` clear, like the existing no-shadow clear, not a loosening of the
fail-safe join). They are what keep a *wanted* banner truthful:

1. **Feedback must exist** — `not age.applicable` ⇒ no banner, whatever read
   recency says. See the applicability bullet above.
2. **The feedback must still apply to the agent's current phase** — concerns
   about a *plan* stop mattering once the agent is implementing, and
   implementation-review concerns stop mattering at post-review.

The phase rule is **derived state, not a latch**. Each block binds to the phase
it was first observed in, keyed on `(shadow pane id, block identity)`. The
binding also records the content identity of the task's gate ledger at that
moment, which is a digest of the `## Gate Runs` blocks
(`GateSummaryCache.ledger_identity_for`). The warning is suppressed only while

```
the block is identifiable AND its origin phase is bound and KNOWN
AND the current phase is KNOWN AND stage(current) != stage(origin)
AND ( the current phase comes from a live source — a checkpoint prompt or
      native dialog on screen this tick (`workflow-prompt` / `native-prompt`)
   OR the ledger identity is derivable now AND was at bind time
      AND differs from the bound one )
```

Phases are compared by stage (`workflow_phase.stage_of`), so implementation
feedback stays up when the agent moves between `IMPLEMENT` and `REVIEW`, so it
is still visible at the review prompt, which is when the user reads it.

**Why a ledger-derived phase must bring new evidence.** While the agent is
running, the screen tiers are suppressed and the phase comes from the ledger. In
a re-plan after an approved plan, the ledger still holds the earlier
`plan_approved` pass, so it reads `IMPLEMENT` for the whole time the agent works
the feedback. That ledger state was already present when the feedback was bound,
so it is not a sign that the agent moved on. Retiring on it would hide the banner
exactly when it matters, and it would reappear only when the revised plan's
dialog returns.

A real approval appends another `plan_approved` block. The ledger *content*
changes even though its *phase* does not. That is why the key is content
identity, not phase, and why the identity ignores frontmatter, status and note
edits.

Some cases never retire through the ledger:
- **An underivable identity**, on either side, never retires.
- **A source this rule does not recognise** needs ledger evidence, the same as
  the ledger itself: only the two live sources are an allow-list.
- **An unresolved task** gives no phase evidence at all. This holds even though
  the composer would still report a native dialog's `PLAN` without one.
- **A profile that records no gates** keeps an `UNKNOWN` ledger phase. Its
  warning waits for a screen phase or a new round, which is the fail-safe
  direction.

A latch keyed on "a known→known transition happened" was rejected because it
cannot recover: `PLAN → IMPLEMENT` retires the block and the way back,
`IMPLEMENT → PLAN`, is *also* a known→known transition, so one misclassified
phase would hide a still-relevant warning permanently — precisely what the
anti-gating rule under "Phase detection (advisory)" forbids. Re-deriving the
predicate every tick makes every escape free: back in the origin phase the
warning returns, an `UNKNOWN` phase on either side never suppresses, a new round
rebinds, and a replacement shadow pane starts unretired by construction rather
than by depending on a reset. The banner's `display` toggle is what turns the
reclaimed row off — assert that on the composited frame, never on
`_shadow_stale_banner_text` (t1499).

**Canonical recheck phrase.** The shadow entry point (`SKILL.md.j2` Step 3) routes
re-review asks, and the phrase any automation should inject is **`refetch and
recheck round N`**. That routing is what makes a recheck re-enter the review
sub-procedure and emit a fresh block instead of answering conversationally.

## Concern rejection store

A per-task record of the concerns the user has rejected, so the shadow can drop
them from later review rounds instead of re-raising the same items every time.

**This is producer-side filtering, never a gate.** It changes only what the
shadow puts in its *own* output; it never inspects the followed agent's state,
never decides whether the user may proceed, and has no refusal path. The store
also cannot become a block: `add` accepts only canonical `- [` marker lines, so
a `===AITASK-CONCERNS===` fence can never be written into it, and echoing `list`
output carries item lines with neither sentinel. See the anti-gating rule under
"Phase detection (advisory)" for the shape this deliberately avoids.

**Store.** `.aitask-shadow/<task_id>/rejected.md`, mirroring `.aitask-gates/`:
bare task id (no `t` prefix), lazily created by the writer, git-ignored, never
committed. The gitignore rule is installed by `setup_shadow_store_gitignore()`
in `aitask_setup.sh`. Records are markdown so they can be handed to an agent as
prompt context verbatim:

```markdown
<!-- next_id: 3 -->

### r1 | 2026-08-05T14:02:11Z | producer: plan-challenge
- [high | Step 7 guard] The guard double-commits when the lock was held.
```

The header is a never-decreasing high-water mark: entry ids are assigned from it
and never reused, which is what makes a pre-fetched id safe to act on. Removing
the last entry keeps a header-only file rather than deleting it.

**Helper — `aitask_shadow_rejected.sh`, internal machinery, not a user CLI.**
Invoked by path. `add <task_id> [--producer <name>]` (markers on stdin),
`list <task_id> [--machine]`, `remove <task_id> <id>...`, `prune <task_id>`.
Exit codes are load-bearing and must stay distinct: `0` success, `2` bad request,
`3` `LOCK_BUSY` (another writer — retryable), `4` the store is unusable (do
**not** retry; it will not fix itself). Every mutation holds the
`registry_lock.sh` mutex and lands through the atomic-write helper — appending a
rejection is a read-modify-write, which atomic-write alone does not serialize.
`list` takes no lock. Because `registry_lock_acquire` cannot tell "busy" from
"impossible", every path validates the store path before acquiring.

**TUI write path.** Both apps mix in `ShadowRejectionsMixin`. The picker's `r`
marks a row rejected, `t` marks it to be spun off, `e` edits the outgoing
clipboard payload, and `R` opens the rejected-store view; all are **staged** —
the modals write nothing. The store is touched only when the *picker* is
confirmed (`ConcernPickResult` carries `forwarded` / `rejected` / `unrejected` /
`spun_off` / `payload_override`; `None` is the sole cancel signal), at which
point rejections go in via `add … --producer picker`,
un-rejections via `remove`, and each successfully spun-off concern via
`add … --producer spinoff` (see "Spin-off triage arm" below). **`producer` is
free-form, not a closed vocabulary** — it is provenance for the reader, and the
shadow's own consult is deliberately producer-blind, so a `spinoff` entry
suppresses the concern on the next round exactly as a `picker` one does.
Cancelling the picker discards every staged set. Outcomes are always visible: a success toast per
operation, a warning when the pane has no task id (`Rejections not persisted`),
and distinct messages for exit 3 vs. exit 4 — conflating them would turn a
permanent misconfiguration into an endless retry.

**`payload_override` (t1582) reaches the clipboard and nothing else** — the
rejection store and the spin-off drafts always receive canonical
`concern_marker_line` text, because the shadow matches store entries against
freshly parsed concerns on its next round and an edited line would silently stop
matching. The override is dropped, with a warning, if the forward selection
changes after the edit was made, so the copied text can never disagree with the
ticked rows without the user being told.

`list --machine` emits
`REJECTED:r<id>|<ts>|<producer>|<marker line>` — ids are `r`-prefixed on the
wire; parse with `split('|', 3)`, the marker last because it may itself contain
`|`. The empty signal is the single line `NO_REJECTIONS`, for a missing store and
a drained one alike, so check for it before parsing.

**Producer consult path.** Every emitting sub-procedure runs plain
`list <task_id>` before emitting a block. Exactly three outcomes are defined: the
single line `NO_REJECTIONS` means nothing is rejected; a printed body is the
rejected set; **anything else** — non-zero exit, empty output, or unrecognized
output — means the store could not be consulted, so the producer emits every
fresh concern and states that suppression was skipped. An error is never read as
"nothing was rejected", and the decision is never made on exit status alone.
Matching is **semantic**, performed by the agent: concerns have no stable
identity across rounds and the shadow re-words bodies, so no consumer-side hash
could serve. Whenever N ≥ 1 were dropped the producer reports
`Suppressed N previously-rejected concern(s).` in the prose before the block;
when unsure whether a fresh concern matches a rejected one it **keeps** the
concern and says why (fail-open, matching `needs_addressing()`'s treatment of an
unspecified disposition). The rule is stated in `concern-format.md` and inlined
**twice** in each producer — a bolded pre-emit directive and a parser-rules entry
— because producers are prompt files read at runtime and an extra file read is a
rule the agent may skip; `tests/test_concern_parser.py` fails the build if either
copy is dropped. There is deliberately **no producer filter**: rejection is a
judgement about the concern, not about which round raised it.

**Lifetime.** Pruned at archive by `prune_shadow_rejections()` in
`aitask_archive.sh`, wired at every `release_lock` site. Prune is
lock-coordinated, guards that the directory resolves under its own root, removes
regular files and then `rmdir`s — never `rm -rf`.

**Round snapshots share the directory.** The same `.aitask-shadow/<task_id>/`
also holds `plan_r<N>.md` / `diff_r<N>.md` — the text a review round read,
written by the `snapshot` verb and listed by `snapshots`, under the same mutex
and the same archive-time prune. They exist for the round preamble; see
"Where this is heading" under the review-loop section below.

## Review-loop automation (auto-recheck)

Minimonitor's `L` key arms an **auto-recheck loop** (t1159_2): when the
followed agent settles at a recognized prompt with output the shadow has not
yet read, minimonitor injects a single-line
`refetch and recheck round <N>: …` into the **shadow** pane — automating the
manual retyping between review rounds. The decision core is the pure module
`.aitask-scripts/monitor/review_loop.py` (`ReviewLoopController`,
`shadow_prompt_ready`, `classify_followed_change`, `compose_recheck_prompt`),
serviced once per refresh tick from `_maybe_offer_concerns`. The injected
wording leads with the exact routing trigger of the skill's Step-3 re-review
entry (t1493), so the shadow re-enters the review sub-procedure and re-emits
the concern block; the expected round is machine-derived
(`parse_block_meta(previous block).round + 1`; no/invalid header ⇒ no round
named — never guessed).

The armed loop makes a second request: `>ct`, for a review with costly concerns
(see "Automatic triage" below). Both are a *delivery*, `delivery_kind` `recheck`
or `triage`, and share one reservation and one delivery path.

This does not touch the advisory-only guardrail: the guardrail binds the
**shadow** (it never drives the followed pane); the loop is minimonitor
driving the shadow, which is the safe direction. Concern forwarding stays
clipboard-only.

### Published loop state

The armed minimonitor writes its loop's status to the pane option
`@aitask_shadow_loop` on the **shadow** pane, and the producer reads it with the
pane listing, so every minimonitor shows it after the concern cell: `∞·` waiting,
`∞→` delivering, `∞…` fired, `∞!` holding, `∞?` a status this version does not
know, a yellow `-` when the producer reported nothing, and no mark when no loop is
armed. **The option is a display copy.** `ReviewLoopController` is the only
authority: nothing arms, disarms or drives a loop from the option, including the
minimonitor that wrote it.

- **Value.** `1|<status>|<followed pane>|<pid>.<start time>`
  (`shadow_status.format_loop_state`). The producer validates it
  (`read_loop_state`): a malformed value, a followed pane other than the shadow's
  current one, or an owner process that is gone all read as "no loop". A zombie
  owner is gone. Off Linux there is no start time to compare, so a reused or not yet
  reaped pid can keep a mark on screen.
- **A dispatch is not a landing.** The write is an `if-shell` guarded on the
  shadow's binding, which exits 0 whether or not it wrote. `LoopStatePublisher`
  (`monitor/shadow_loop_publisher.py`) therefore believes only what it reads back,
  retries once per refresh, and re-reads the pane when the producer's state
  disagrees with its own on two consecutive refreshes. A confirmed, unchanged state
  costs no tmux call.
- **Two armed minimonitors on one shadow.** The last real state change is shown.
  Only a real change may replace another live owner's value; a retry or repair
  never does (it is also a compare-and-set), so the two cannot overwrite each other
  in turns. When the shown owner goes, the other publishes again.
- **Removal.** Disarm, auto-disarm and a normal exit clear the value, guarded on the
  writer's own owner token. After a crash the owner check removes the mark at the
  next listing.

### Automatic triage

With `tmux.shadow_loop_auto_triage` on (the default), the armed loop types
`review_loop.TRIAGE_PROMPT` (`>ct`) into the shadow once per review round that
raises a costly concern. `L` is still a plain arm/disarm key. The setting is read
at each arming (`monitor_core.shadow_loop_auto_triage_setting`), so a change applies
at the next `L`. That reader and the settings screen share
`agent_launch_utils.tmux_bool_setting`, so the screen shows what the loop does: a
quoted `"false"` is off, and any other value that is not a boolean counts as the
default. Off means the plain recheck loop: no capture at arming, no triage work on a
tick, no extra reading at delivery.

- **What qualifies** (`concern_parser.costly_round`). A complete block with no
  unparsed row, a valid round header, one of the four review labels
  (`REVIEW_LABELS`) and at least one `is_costly` concern, which is the code home of
  `concern-triage.md` step 3. The review label is required positively. "Not
  labelled as a triage" would not do: a triage whose label was clipped or damaged
  passes every other check and would be triaged again. The price is that a review
  without its label gets no automatic triage.
- **It must be current**, by the *combined* verdict (read recency joined with block
  age) and an explicit `False`. Read recency alone is wrong during a recheck: the
  shadow has re-read the agent while the old review is still on screen. The `False`
  must also rest on a recorded read. `compute_shadow_staleness` answers `False` for a
  shadow that never recorded one, and for a stamp such as `nan` or `inf`, because a
  banner has nothing to warn about then. `evidenced_read` turns that into unknown for
  the triage, at the tick, in the toast and at delivery. The banner and the recheck
  keep the plain answer. The toast's `>ct` hint goes by the toast's own measurement
  (see "Surface ownership"), not by the stored verdict the tick uses.
- **Once per round identity** `(round, reviewed_at)`. The controller keeps the
  handled rounds of this arming: the review on screen at `L`, every triaged round,
  every round whose triage is on screen (a hand-typed `>ct` counts), and every
  round the user confirmed in the picker. `Esc` settles nothing. The arm-time
  capture comes before the agent-key lookup, which can take seconds, so a review
  that completes meanwhile is new. When that capture fails or shows a block without
  a readable identity, only a review made after the key press counts as new.
- **Not a round.** `confirm_triage` returns to WAITING and leaves `work_seen`,
  `rounds_fired`, `fired_at` and FIRED alone, because a triage does not make the
  shadow read the agent: work already seen still needs its recheck, with no
  cooldown. A due recheck goes first.
- **Two checks of its own, both can only refuse.** The stored recency keeps its
  last verdict through failed reads, so a reserved triage takes one fresh reading
  and holds with `HOLD_TRIAGE_NOT_CURRENT` on anything but `False`. That reading is
  the **first** step of `_fire_shadow_recheck`: it can take seconds, and the final
  raw capture after it is what proves nobody typed meanwhile. Put no slow await
  between that capture and the write. And `_triage_withdrawn` (the picker or
  another dialog is open, or the round was settled) is asked synchronously right
  before the write (`HOLD_TRIAGE_WITHDRAWN`) and in the `submit_typed_text`
  checkpoint right before an Enter (`HOLD_PRE_ENTER_TRIAGE_WITHDRAWN`). The second
  applies only when the composer is proved to hold exactly `>ct` outside a tmux
  mode, so its "text left in the shadow composer" is always true. Typed text is
  never erased.
- **A triage hold needs its own ending.** A recheck's hold ends when its delivery
  lands; a triage may never be tried again. `_retire_triage_hold` clears it once
  its round is handled, another round is on screen, or the combined verdict is
  `True`. Unknown readings end nothing. A hold in `HOLDS_WITH_TEXT` also waits until
  the composer reads READY or WORKING, so a leftover `>ct` stays reported. When a
  recheck and then a triage are held for the same reason, the event log gets both;
  the banner stays and the toast is not repeated.

Accepted residual: agent output that arrives during the short capture, identity and
mode reads after the fresh reading is not noticed, so one triage may go to a review
that has just become stale.

### Loop safety contract

**Safety contract** (test-pinned). This section is the contract of record;
`review_loop.py`'s module docstring carries a five-item "Contract highlights"
digest of it (edge-driven, tri-state discipline, serialized delivery, the work
latch, the bounded-capture residual), not the full list:

1. **The followed pane is never written.** `_fire_shadow_recheck` receives no
   followed pane id — structurally incapable of addressing it; a unit test
   asserts no send call names it.
2. **Opt-in, permanently visible.** Armed only via `L`; a `#mini-loop-status`
   banner shows the loop state the whole time it is armed. The automatic triage
   runs only inside an armed loop.
3. **Edge-driven, once per episode, with cooldown.** A fired recheck makes
   the shadow re-read, which re-stamps `@aitask_shadow_analyzed_at` and
   clears the very staleness that fired — so the controller stays FIRED until
   it positively observes `stale is False`, then re-arms; 45s minimum between
   fires (survives disarm/re-arm cycling).
4. **Positive-evidence debounce.** Three consecutive ticks of
   (`awaiting_input is True` AND `stale is True`); any negative or
   indeterminate tick resets the streak. A followed pane flagged only as a
   candidate holder of a waiting question (`codex_question_unassociated`)
   is indeterminate: the bridge passes `awaiting_input=None` for it
   (`monitor_shared.awaiting_evidence`), since the question may belong to
   another conversation.
5. **Never inject into a busy shadow.** Fire requires the three-part positive
   readiness: the agent's **empty** input composer positively detected on a
   RAW capture tail (the dim placeholder hint strips identically to typed
   text, so cleaned captures cannot answer this), AND no dialog/prompt
   pattern matching the tail (Enter at a dialog answers it), AND the raw tail
   hash-stable ≥2 consecutive ticks (an animated indicator keeps a streaming
   pane unstable). Hash stability alone is never sufficient. A satisfied
   trigger with a busy shadow **holds** (streak kept) and fires on the first
   ready tick.

   **"Empty composer" is per-agent, and the parenthetical above is Claude's and
   Codex's story only.** OpenCode's composer is a `┃`-gutter **box**, so its
   positive anchor is the box's bottom border plus the composer status row
   rather than a prompt-glyph line; it carries **no SGR-dim at all** (its
   placeholder hint is a truecolor gray, and is absent entirely after the first
   turn), so the dim-strip discriminator does not transfer. The structural
   halves therefore differ per agent while the verdict *order* is shared —
   `review_loop._ordered_state`.

   **Two per-agent limits worth knowing before trusting a positive readiness**
   (both measured on OpenCode 1.18.18, t1520):
   - At-rest and working can be **indistinguishable inside the composer**, with
     the working indicator rendered *outside* it. When the pane is too short to
     render that indicator, an empty box plus a byte-identical capture defeats
     the composer check and the hash-stability check at the same time. OpenCode
     guards this with `_OPENCODE_MIN_LINES_BELOW_BORDER`: a would-be `ready`
     whose capture could not have *shown* the indicator degrades to
     `SHADOW_UNKNOWN`. A new agent whose working indicator sits outside its
     composer needs the same question asked.
   - A modal rendered as an **overlay** (OpenCode's `ctrl+p` command palette)
     leaves the composer intact, so **no** structural check can see it. Only
     the negative half excludes it. Do not generalise "the dialog replaces the
     composer, so the positive half excludes it structurally" from one dialog
     to a whole agent.

     An overlay pattern raises a second question worth asking of any agent:
     **is its anchor still on screen at the smallest geometry that can still
     read `ready`?** An anchor that renders far above the composer at full size
     could be clipped on a short split, and the negative half would then miss a
     live modal. Measured for OpenCode across heights 7–30 and widths 40–100
     (t1520): it cannot be, because the palette is drawn *centred over* the
     composer box at compact sizes rather than above it — and the overlay's
     text lands inside the box as content that is not the placeholder hint, so
     the structural half refuses as well (busy).
     Pinned by a fixture captured at the minimum ready-eligible geometry.

   **Historical dialog text (Codex, t1900).** The negative half sweeps the
   whole raw tail, and on an **inline** pane that tail includes history above
   the visible rows. Framework-launched Codex panes run inline, shadows
   included, and a dismissed dialog stays in that history (measured on 0.154
   and 0.160). An idle pane produces no output to push it out, so a match there read `dialog` on every tick. Every
   `dialog` re-arms the settle latch below, and the latch releases only on
   `ready`, so the armed loop never rechecked. For Codex a match is therefore
   **historical**, and skipped, when a non-option `›` row (the composer or an
   echoed user message) sits on a line below it
   (`review_loop._codex_dialog_is_historical`). A live Codex dialog replaces
   the composer, so below its text there are only option rows, blank rows and
   its footer. Any match that is not historical still answers `dialog`, so a
   live dialog below a dismissed one is still a dialog. This is Codex only:
   Claude Code is inline too, but no retained-dialog state has been measured
   for it, and OpenCode's box composer does not fit the glyph-row rule.
5b. **Post-interaction settle latch.** An empty composer is also what the pane
   shows in the gap between an interaction leaving the screen and work
   resuming, so readiness is additionally held for
   `review_loop.SHADOW_SETTLE_SECONDS` of **wall clock** after any observation
   that is not positively "ready" or "working". Two properties are deliberate:
   the latch arms on *anything* that is not READY/WORKING rather than on a
   prompt-pattern match — Codex's startup update prompt is a real interaction
   that no pattern matches, and the same will hold for the next un-patterned
   dialog — and it is released by a **monotonic deadline** rather than a tick
   count, because the committed-evidence cadence is
   `max(1.0, 0.5 * refresh_seconds)` and `refresh_seconds` is user-configurable
   (`ait minimonitor --interval`, `project_config.yaml: monitor.refresh_seconds`),
   flooring at 1.0s. A positive *working* observation clears it early; the
   deadline is the escape hatch that keeps an interaction which produces no
   follow-up work at all from wedging the loop.
6. **Disarm only on verified absence; pause on uncertainty.** Agent presence
   is derived from discovery-level liveness (a committed snapshot missing
   while the agent is still discovered = capture failure, not departure);
   shadow presence from the status-discriminating lookup
   (`find_shadow_pane_info_async`). An indeterminate read pauses the loop —
   it never destroys the user's armed state. Auto-disarm (visible) fires on
   verified disappearance or a mid-loop shadow swap to an agent without a
   readiness detector; an open minimonitor modal pauses (streak reset, no
   disarm). Since t1520 **no shipped `AGENT_KEYS` member lacks a detector**, so
   that swap branch has no real-agent subject and is exercised with a synthetic
   key — it is kept for the next agent wired in ahead of its detector.

   **The rule applies to the delivery gate too (t1606).** It did not used to:
   an ambiguous pre-Enter read — a masking dialog, or a capture that simply
   failed — auto-disarmed, which is the opposite of what this item says. Those
   two now abort the delivery and **hold**, visibly (banner + reason), while
   the loop stays armed; see item 9. A *visible* hold is the requirement,
   because t1525 deliberately chose a visible auto-disarm over a **silent**
   hold — the fix restores "pause on uncertainty" without restoring silence.

   **A shadow pane in a tmux mode is a pause condition too, never a disarm
   (t2001).** Scrolling an inline shadow back with the mouse wheel puts it in
   copy-mode; nothing is wrong with the shadow, the user is reading it. The
   loop holds visibly and delivers by itself once the pane leaves the mode.
   The mode read authorises a keystroke, so it fails **closed**: an unreadable
   answer holds too. See item 9 for where it is read and why no capture can
   stand in for it.

   Every disarm and hold carries a **machine-readable reason code**
   (`review_loop.DISARM_*` / `HOLD_*`, with prose in `LOOP_REASON_MESSAGES`,
   the single source of that wording) and is written to a durable store — see
   *Review-loop event log* below. Before t1606 the reason existed only in a
   ~5s toast, which is why a live, non-reproducible auto-disarm left nothing
   to diagnose.
7. **Single-line literal injection only** (`send_keys -l` through the tmux
   gateway, no bracketed paste; then an `Enter` sent as a **guarded, acked
   dispatch**, see item 9), with a **wall-clock drain between the two
   keystrokes**. `review_loop.COMPOSER_DRAIN_SECONDS` separates the literal
   write, the Enter, and the capture that verifies the submission. It is not
   cosmetic: with the two `send_keys` calls adjacent, codex-cli coalesces the
   input burst and consumes the Enter **as text** — the prompt is left
   unsubmitted in the composer while both calls still return success, so the
   loop reported "sent" and then held forever (t1523 item #4 → t1525). The
   constant is unconditional rather than per-agent — a fire happens at most
   once per `COOLDOWN_SECONDS`, so the delay is free — and it is sized by a
   live sweep over **every** agent in `SHADOW_READY_DETECTORS`, not just the
   one that failed. Do not lower it without re-running that sweep; see
   `SHADOW_SETTLE_SECONDS` for the neighbouring-but-different constant ("the
   shadow has been idle this long", not "wait for a TUI to repaint").
8. **Phase never gates firing.** The advisory phase pre-selects the recheck
   *wording* (plan-challenge vs impl-challenge vs generic) and nothing else;
   a wrong or UNKNOWN phase still fires (negative-control-tested, like every
   other phase consumer).
9. **Delivery is serialized, and the submission is verified from a capture —
   not from the send return codes.** At most one delivery is ever in flight:
   the fire permission reserves a DELIVERING state + token synchronously inside
   `tick()`, so overlapping refresh cycles cannot double-fire; readiness is
   revalidated on a fresh capture immediately before sending (token re-checked
   after the await); Enter is **never** sent after a failed prompt write.

   `_submit_shadow_prompt` then owns the Enter, and its two gates deliberately
   answer different questions — which is why `SHADOW_UNKNOWN` appears on both
   sides with opposite effect. The gates themselves (drain, capture, width and
   mode reads, the Enter, the post-Enter read, the bounded retry) are
   `monitor/agent_submit.py`'s `submit_typed_text`, the **one** implementation
   shared with the sitrep TUI's request delivery
   (`agent_request_delivery.deliver_sitrep_request`, phase 3), so a fix to one
   path cannot miss the other. It returns a neutral outcome; each caller maps
   it onto its own vocabulary. `_submit_shadow_prompt` supplies only the
   transport, the drain seam and the supersession checkpoint, and keeps the
   `HOLD_*` / `DISARM_*` codes below. Both paths use the same transport for
   the Enter: `monitor_core.guarded_send_key`, the guarded, acked dispatch
   described under the pane-mode bullet below (t2309).

   - **Before each Enter** it authorises an *action*, so it fails **closed**.
     `SHADOW_BUSY` **and an exact composer payload** authorise the keystroke,
     and nothing else does. `SHADOW_BUSY` alone only says the composer holds
     *some* typed text, so the composer's complete displayed payload
     (`review_loop.composer_payload`, read at the pane's `#{pane_width}`) must
     also be exactly the prompt (`agent_submit.payload_matches`, which accepts
     only justified display wraps — measured for claude, codex and opencode at
     the shadow widths 60 and 44). Without it, words the user typed after the
     prompt would be submitted with it. `SHADOW_DIALOG` would have the Enter
     answer the dialog; `SHADOW_UNKNOWN` is no evidence the pane is safe;
     `SHADOW_READY`/`SHADOW_WORKING` mean the text is not where it was put.

     **The veto is unchanged; what follows it is not (t1606).** All four
     verdicts still send no key. The *consequence* now splits, and the split
     is by whether the verdict is ambiguous:

     | pre-Enter verdict | outcome | why |
     |---|---|---|
     | `SHADOW_DIALOG` | **hold**, armed | `_ordered_state` sweeps the prompt patterns over the whole tail before the composer scan, so a dialog string in the shadow's own transcript masks a still-busy composer — and the shadow's job on a recheck is to *run commands*, so an approval dialog opening between the write and this read is a normal consequence of the fire |
     | `SHADOW_UNKNOWN` | **hold**, armed | a failed capture is no evidence at all; disarming on it contradicted item 6 and `find_shadow_pane_info_async`'s own rule |
     | `SHADOW_READY` / `SHADOW_WORKING` | **disarm** | the text is demonstrably not where it was put, and that message was already true |
     | `SHADOW_BUSY`, payload not exactly the prompt | **hold** `HOLD_PRE_ENTER_COMPOSER_CHANGED`, armed | other text is in the composer (typed after the prompt); an Enter would submit it |
     | `SHADOW_BUSY`, payload not provable | **hold** `HOLD_PRE_ENTER_COMPOSER_UNPROVABLE`, armed | the composer region does not read as measured (a resize between reads, an unmeasured layout); it authorises nothing |
     | `SHADOW_BUSY`, payload exactly `>ct`, the user took the review into the picker | **hold** `HOLD_PRE_ENTER_TRIAGE_WITHDRAWN`, armed | triage deliveries only; see "Automatic triage" |

     Holding is safe for the ambiguous verdicts and the three `BUSY` holds
     **only**, because all of them collapse through `_ready_from_state` to a
     not-`True` readiness (a `BUSY` composer reads not-ready): the loop
     provably holds instead of re-firing. `SHADOW_READY` collapses to `True`,
     and `abort_fire` preserves the streak and stamps **no cooldown** — so
     aborting there would re-permit on the very next tick and **re-write the
     prompt**, an unbounded key-injection spin. That asymmetry is pinned by
     `test_review_loop.AmbiguousVerdictsHoldTests`; a detector change that
     makes `DIALOG` read ready-`True` fails there rather than shipping the
     spin.

     A **superseded delivery** (the user pressed `L` during a drain) is also a
     hold, not a failure. It used to disarm — so a disarm-then-*re-arm* in
     that window had the stale delivery kill the fresh arm, while blaming the
     user for leftover text in a composer they had just cleared.
   - **After each Enter** it only decides what to *claim* about a key already
     sent, so it fails **open-but-loud**. Only `WORKING`/`READY` are positive
     evidence of a submit. A still-`BUSY` composer means the Enter was
     swallowed **only when its payload is still exactly the prompt**; then it
     is retried up to `review_loop.SHADOW_SUBMIT_RETRIES` times, and
     exhausting that budget auto-disarms visibly, naming the leftover text —
     which is what finally makes that message **reachable**, since it was
     previously gated on a non-zero send rc that never occurs in this failure.
     A `BUSY` composer holding anything else (or nothing provable) means the
     prompt left it and someone typed again: it is reported `sent` with a
     warning and **never retried** — a retry Enter would submit the user's
     draft, and a hold would re-fire a duplicate round. The same applies to
     the retry's own pre-Enter read: an Enter has already gone by then, so a
     changed or unprovable composer there is `sent` with a warning too — the
     two payload holds above are for the **first** attempt only, where
     nothing has been sent.
     `DIALOG` and `UNKNOWN` are reported as **unverified** (a warning naming
     the verdict), never as submitted: `_ordered_state` sweeps the prompt
     patterns over the whole tail before the composer scan, so a dialog string
     in the shadow's own transcript can mask a still-busy composer, and
     claiming "sent" there would silently reproduce the original failure.

     This half is **unchanged by t1606, deliberately**. Exhausting the retry
     budget is one of the few conditions where the leftover-text message is
     *true* — a write that succeeded followed by an Enter that provably did
     not land (the other fatal one is a `send_keys` failure on the Enter
     itself; the two pre-Enter mode holds below are the non-fatal ones) — and
     it is the case t1525's "visible auto-disarm over silent hold" was written
     about, so it stays fatal. Everything else that used to borrow that
     message now carries its own.
   - **The pane must not be in a tmux mode — before the write and before
     each Enter (t2001).** With `mouse on`, a wheel-up over an inline shadow
     (Claude Code, and every framework-launched Codex pane) enters
     **copy-mode**. `send-keys` then goes to the *mode's* key table, not the
     application: the prompt runs as copy-mode commands (cursor motion;
     `space` = begin-selection under vi `mode-keys`; `:` = a goto-line
     command prompt on the user's client), nothing reaches the agent, and
     tmux still returns rc 0. **No capture-based check can see this**:
     `capture-pane` reads the pane's *underlying* screen, so readiness reads
     READY, the loop fires, and before t2001 the pre-Enter readback found an
     empty composer and disarmed with `text_not_in_composer`.

     So `monitor_core.query_pane_mode` reads the mode (`display-message`,
     gateway-routed) immediately before each keystroke. `#{pane_in_mode}` is
     the mode-stack **depth**, not a flag (copy-mode over clock-mode reads
     `2`), and a dead pane answers rc 0 with **empty** fields — so the parse
     requires the `#{pane_id}` echo and a decimal depth, and anything else is
     unreadable.

     | where | in a mode | mode unreadable |
     |---|---|---|
     | before the literal write | `HOLD_SHADOW_IN_MODE` — nothing written; the loop re-reads every tick and the first tick after the user leaves the mode delivers | `HOLD_SHADOW_MODE_UNREADABLE` |
     | before an Enter (after a `SHADOW_BUSY` read) | `HOLD_PRE_ENTER_IN_MODE` — the prompt *is* in the composer; Enter withheld | `HOLD_PRE_ENTER_MODE_UNREADABLE` |

     Both in-mode holds tell the user what releases them — scroll the shadow
     back to the bottom (the default `WheelUpPane` binding enters
     `copy-mode -e`, which exits there) or press `q` in it — once as a toast
     and for as long as the hold stands in the banner.

     The pre-write hold provably releases: while the pane is moded its
     underlying screen is static and reads READY, so nothing re-arms the
     settle latch and `abort_fire` stamps no cooldown — the mode is the only
     gate, and it is re-read at every fire. The pre-Enter hold leaves the
     prompt in the composer, so the next tick reads `SHADOW_BUSY` and holds
     without re-writing; it releases when the user submits the text (the
     recheck re-stamps staleness, and the True→False edge closes the work
     latch, so no duplicate round) or clears it (READY again once the settle
     deadline passes, and the next tick re-fires). Its banner names the event
     ("Enter withheld"), not the composer's contents, so it stays true after
     the user acts. An Enter sent into vi copy-mode would have been
     copy-pipe-and-cancel — clobbering the user's clipboard and exiting their
     mode without submitting.

     **The loop never cancels the user's mode** (no `send-keys -X cancel`, no
     `copy-mode -q`): they are reading the shadow.

     **The Enter is re-checked by tmux itself (t2309).** A Python read leaves
     one round trip before the key in which the user can still enter a mode.
     So the Enter is not a plain `send-keys`. It is
     `monitor_core.guarded_send_key`, the sitrep path's transport: one
     `if-shell -F` whose condition is the shadow **run** (unfrozen, the same
     `pane_pid`, the same server generation) **and** `#{pane_in_mode} == 0`.
     The run is read in `_fire_shadow_recheck` before the write, so it is the
     run the prompt was typed into. A per-dispatch nonce stamped into a pane
     option tells "the branch ran" from "it did not". The dispatch runs
     synchronously, so no await separates the checkpoint from the key, or the
     dispatch from the fatal codes it can return:

     | guarded Enter answer | outcome | why |
     |---|---|---|
     | `skipped` / `in_mode` | **hold** `HOLD_PRE_ENTER_IN_MODE` | a mode entered after the pre-Enter read; the prompt is in the composer and nothing was submitted, so this is the same hold and the same release as the read-time row above |
     | `skipped` / `identity_changed` | **disarm** `DISARM_SHADOW_RUN_CHANGED` | the run the prompt was typed into is gone (frozen, restarted, replaced): a verified absence |
     | `unknown` (no ack read back) | **disarm** `DISARM_ENTER_UNACKNOWLEDGED` | the Enter may have gone; a hold could re-fire a duplicate round |
     | `failed` (nothing dispatched) | **disarm** `DISARM_ENTER_SEND_FAILED` | the prompt is still in the composer |

     Reading the run before the write adds two pre-write holds, both with
     nothing written. A **frozen** shadow (`HOLD_SHADOW_FROZEN`) keeps its
     `@aitask_shadow_target` across the stand-in `respawn-pane -k` (measured),
     so the loop still finds it, but it is a viewer, not an agent. An
     **unreadable** run (`HOLD_SHADOW_IDENTITY_UNREADABLE`) authorises no
     binding, so it fails closed. Restoring a frozen shadow respawns a new run,
     which the next fire reads afresh.

     **Accepted residual (the write only):** a mode entered in the one round
     trip between the pre-write read and the literal `send-keys -l` is not
     closed. An atomic form needs the paste transport
     (`guarded_paste_text`), and moving the write onto it changes what the
     drain of item 7 was measured against. It stays identifiable from the
     event log (see below).

   **Supersession is checked before any outcome is decided, not only before
   a keystroke.** `_service_review_loop` disarms on every `failed` delivery
   outcome without a lifecycle check, so a stale delivery returning a fatal
   code after an await would kill the lifecycle that replaced it. Until t2001
   `_submit_shadow_prompt` did exactly that: its READY/WORKING dispatch ran
   after the drain and capture awaits but *before* the token check, so a
   disarm + re-arm with `L` in that window was disarmed again by the stale
   delivery — and the budget-exhausted `submit_unconfirmed` return followed
   the last post-Enter capture with no check at all. The token is now
   re-checked after each attempt's last await (drain, capture, mode read)
   and ahead of every branch, and again before that final return; in
   `_fire_shadow_recheck`, after each await and before the write. Nothing
   awaits between that check and any keystroke, so a disarm during any
   suspension point can neither inject a key nor return a fatal code.
   Supersession is reported as `HOLD_DELIVERY_SUPERSEDED` on every path that
   reaches a token check — including a swallowed Enter, whose `BUSY`
   post-Enter read retries through the next attempt's check or reaches the
   one before the budget-exhausted return. The one exception is a
   post-Enter read that returns `sent` (a non-`BUSY` read, or a `BUSY` one
   whose payload is not the prompt): a claim about a key already sent. The
   check is the synchronous `checkpoint` handed to `submit_typed_text`, run
   after the attempt's mode read — still after the last await and ahead of
   every verdict. The caller gates on the controller's verdict for both
   outcomes — `confirm_fire` / `abort_fire` refuse a stale token — so a
   superseded delivery never changes the live lifecycle's hold state or
   banner; its superseded hold is still recorded.
   The post-Enter capture is deliberately **not** fed to the settle latch: the
   controller is already FIRED behind the cooldown, and a post-delivery dialog
   or working observation is the expected *consequence* of the fire, not an
   interaction that should hold the next one.
10. **A new episode requires positively classified agent work.**
    `classify_followed_change` distinguishes real output (scrollback growth —
    `#{history_size}` delta or content change above the current
    question-block / dialog boundary) from widget **selection-only redraws**,
    which change captured content without any work having happened; only
    classified work re-opens the latch (arming opens it when staleness is
    already pending — the explicit user action covers that first round).

### Review-loop event log

Every auto-disarm and every hold is written to a durable store, because the
toast that used to be the only record fades in about five seconds — and the
spurious auto-disarm t1606 fixed was reported live, was never reproducible
synthetically, and left nothing behind to diagnose.

```bash
ait minimonitor --loop-log        # last 20 events, newest first
ait minimonitor --loop-log 100
```

The reader is dispatched **before** the tmux check and the single-instance
guard, on purpose: reading a log needs neither, and after the guard the
command would answer "A monitor is already running. Exiting." for anyone
asking why their loop disarmed from the very window hosting the minimonitor.

Store — `~/.config/aitasks/review_loop_events/`, overridable with
`AITASKS_REVIEW_LOOP_LOG_DIR`, one `<stamp>-<pid>.jsonl` file per app instance
(`0600`, in a `0700` directory). Implementation in
`.aitask-scripts/monitor/review_loop_log.py`.

**Per-session, append-only, and the active file is never rewritten.** That is
the whole design, and it is a safety property rather than a convenience. A
single shared file trimmed to a ring is a read-modify-write, so an append
landing after the trim's read but before its `os.replace` is silently lost —
and the lost events are exactly the ones this log exists to capture. Measured
against a faithful implementation of that rejected shape under two concurrent
writers and one pruner: **119 of 120 records lost**, versus 0 for the shipped
design (`test_review_loop_log.RetentionNeverRacesAnAppendTests`). Locking every
append is not an alternative either — every mutex in this framework is a shell
script, so it would mean a subprocess on the Textual event loop per disarm.

Retention therefore runs **at startup only, over files no live process owns**,
keeping `MAX_SESSION_FILES` and deleting oldest-first, so it cannot interleave
with an append at all. It reserves one slot for the session about to start —
that file does not exist yet at prune time, so without the reserve the store
would settle one over the cap. Two independent guards, because deleting a live
session's file is the one unrecoverable mistake here: liveness via
`lib/monitor_marker.py` (only a *provable* absence licenses a delete; an
unverifiable read counts as present), plus an age floor that refuses any
recently-modified file whatever liveness says — which covers the pid reuse
liveness cannot.

Each event carries the followed/shadow pair it happened to — `agent`,
`shadow_agent`, `shadow_pane` alongside `session`, `window`, `state`,
`rounds_fired` and `project_root`. A reason says *what* went wrong; the
identities say *which* agent, and a user typically runs several pairs at once.
They are **last-observed**, not re-queried at teardown: a fresh tmux lookup on
that path could fail — or be the very thing that failed — and would replace the
record with nothing. That stickiness is scoped to one lifecycle: arming clears
the cache and re-seeds it from the pair `action_toggle_review_loop` has just
validated, so an `L`-`L` cycle onto a different pair can never record the new
agent beside the old shadow.

An event a **delivery** ends in — not an absence teardown — also carries that
delivery's own diagnostics: `delivery` (`recheck` or `triage`),
`pre_enter_verdict` (the readiness verdict read before the Enter), `pane_in_mode` (`1` / `0` / `unreadable`) and `pane_mode`
(e.g. `copy-mode`). When the guarded Enter did not send, the event also
carries `enter_dispatch`, its answer (`skipped:in_mode`,
`skipped:identity_changed`, `unknown`, `failed:malformed`). A
`HOLD_PRE_ENTER_IN_MODE` with `pane_in_mode=0` and
`enter_dispatch=skipped:in_mode` is a mode entered after the read. These
fields tell a READY `text_not_in_composer` from a WORKING one, and a pane
that was in a mode from one that was not, which are the distinctions the
original reports of t2001 could not make. `--loop-log` prints them beside the
identities.

Recording never raises: an unwritable store returns `False` and the disarm
**or hold** toast gains a `(not recorded)` suffix, so a silently broken log
cannot masquerade as "it never happened". That matters most for holds — the
ambiguous pre-Enter reads are holds, so an unwritable store would otherwise
leave the next occurrence with no durable trace at all, which is the gap this
log exists to close. A hold that normally stays quiet (supersession) still
reports a *failed* record, because a broken diagnostic subsystem is a fault in
its own right. The reader is tolerant **by line** — a torn
or non-event line is skipped with a count on stderr, stdout stays a clean
event stream, and the exit status stays 0, because a diagnostic tool that dies
on a damaged file fails exactly when it is needed.

**Bounded-capture residual (documented limitation).** The trigger and the
classifier both read a `capture_lines`-bounded tail. Work whose settled tail
is byte-identical and whose scrollback did not grow is invisible — the loop
does not fire for it; the manual "refetch and recheck" path remains
available. One ordinary plan revision measured live (2026-08-12) grew history
28→61 and rewrote the content above the dialog, but that is a single
rendering case, not proof of coverage: a redraw confined to the visible
region outside the retained tail (or an alternate-screen render) can be
substantive and still invisible. A pane **resize** is a related accepted
tradeoff: reflow invalidates both evidence channels (content rewraps,
`#{history_size}` re-buckets — measured growing on a bare resize), so the
classifier reports "unknown" across a geometry change and output arriving in
the same capture as the resize is absorbed rather than misread; further
output on the next stable-geometry tick classifies normally.

**Loop state is in-process — deliberately not a pane option.** The controller
and its evidence (`_review_loop`, `_loop_baseline`, `_loop_shadow_hash`,
`_loop_shadow_settle_until`, `_loop_last_service_at`) live on the
`MiniMonitorApp` instance. The loop therefore adds **no** member to the
`@aitask_shadow_*` family, does not survive a minimonitor restart, and is
invisible to any other process — which is precisely why contract item 2 makes
visibility a *banner* obligation rather than a discoverable stamp. While armed
the loop also costs one extra tmux read per tick (a 15-line raw
`capture-pane -p -e` for the readiness check); disarmed, it costs nothing.

### The round header

Every concern block opens with `Round: <N> @ <timestamp>` as the first line
inside the fences. `.claude/skills/aitask-shadow/concern-format.md` → "Round
header" is the owning spec — grammar, the placement hazard, and the back-compat
rules live there and are not repeated here. What matters at this level:

- **It is what makes review rounds individually identifiable.** Each round
  re-derives the shadow's findings from scratch; the header is the only thing
  distinguishing "the same concern, re-raised after a genuine re-review" from
  "the same capture, read twice".
- **A clean round still emits a block** — the two fences with only the header
  between them. `has_concern_block` stays False (nothing to pick), but the round
  number advances, so numbering never silently skips a clean round.
- **Certification is strict.** Only `is_metadata_only_block` (complete fences,
  exactly the header) certifies a clean round. A still-streaming header-only
  block, or a header followed by prose the item scanner dropped, is **not** one:
  both TUIs warn and open the raw block view rather than reporting "no
  concerns", because that all-clear would hide output the shadow did emit.
- **Three consumer roles**, plus a fourth added by the loop: display (picker
  context line and toast); the auto-offer dedup lift (minimonitor keys repeat
  suppression on `(round, reviewed_at, payload)`, so a repeat round re-offers
  instead of staying silent); the t1448 freshness key — the
  `(round, reviewed_at)` **pair**, never the round alone, since a restarted
  shadow counts from 1 again; and the auto-recheck loop, which derives the
  round it names in the injected prompt as `parse_block_meta(previous
  block).round + 1`.

### "Where this is heading" — the human-readable drift signal (t1734)

The loop above tells the user *that* rounds keep coming; nothing in it says
*what the rounds are doing to the plan*. Two prose additions, emitted by every
producer **before** the concern block and never inside it, give the human that
picture without reading the plan or the concerns in detail. The owning spec is
`.claude/skills/aitask-shadow/round-preamble.md` — audience rule, headings,
verdict rule, snapshot protocol — referenced by all four producers because a
recheck re-runs whichever producer ran last.

- **`In plain words:` per concern (every round).** Each item of the prose
  findings list ends with a one-line non-expert restatement, derived from the
  block body *after* the body is composed so the two cannot diverge. The block
  body is untouched — `build_clipboard_payload` still forwards it verbatim.
- **The round preamble (rounds ≥ 2).** Every recheck round — manual, or the
  `L` loop's injected `refetch and recheck round N` — opens with six fixed
  headings in plain language: *Since last round* · *Since the original plan* ·
  *Is it still doing what was asked?* (`same thing` / `does less` /
  `does more` / `does something different`, always with the explicit "It no
  longer will" / "It now also will" lists) · *How much bigger did it get?*
  (`not at all` / `a little` / `noticeably` / `a lot`) · *Was each change worth
  it?* (`needed` / `nice to have` / `not worth it` / `nobody asked`, with a
  count line) · *Bottom line* (`on track` / `drifting` / `getting over-built`
  plus "I'd undo …"). The bottom line follows a **fixed rule** the agent
  applies rather than re-judges: over-built if any change was `not worth it`,
  any `nobody asked` change is `noticeably`+ in size, or the plan now does
  more / something different; drifting if it does less, or only nice-to-haves
  drove `noticeably`+ growth; otherwise on track.
- **Grounded in the impact vector, never in its vocabulary.** The plain labels
  map onto the concern price every producer quotes (`needed` ⇔ an obligation
  dimension was improved, i.e. `Disposition: blocking`; `nice to have` ⇔
  `follow-up`; `not worth it` ⇔ realized `simplicity` cost exceeded the quoted
  `Worsens:`, or the concern was `informational`; heading 3 is `goal`, heading
  4 is realized `simplicity`). The preamble closes the loop: did the plan pay
  the price each concern quoted, only that price, and nothing nobody quoted?
  The mapping is for the agent; the output names outcomes, never dimensions,
  paths or functions.
- **The comparison is done by the agent reading texts.** No diff machinery.
  For plan reviews the earlier texts come from the **round snapshots** below;
  for implementation reviews the load-bearing comparison is the approved plan
  (committed) against the change as it now stands — implementation is
  uncommitted until Step 8 and every revision overwrites the tree, so "since
  last round" is best-effort from a round-keyed diff snapshot; the error
  diagnoser compares its own earlier findings and snapshots nothing.

**Not a gate, not a parser change.** The parser, the picker and
`compose_recheck_prompt` are untouched (`concern-format.md` → "Prose around
the block that is not parsed"). Guards: `tests/test_concern_parser.py`
(`TestProducerPlainWordsRule`, `TestProducerRoundPreambleRule`,
`TestPlanProducerSnapshotStep`, `TestRoundPreambleContract`, and their
rendered-surface twins).

**Relationship to t1503.** t1503 makes non-convergence *mechanically* visible
(the round counter and its course-correction hook); the preamble's bottom line
is the *narrative* course-correction signal on the shadow side. They are
adjacent, not duplicates: one measures, the other explains, and neither
replaces the other.

**Round snapshots.** The preamble needs what earlier rounds read, and a plan
under review usually exists only on the followed pane (plan-phase reviews run
before `ExitPlanMode`; plan commits exist only after externalization). So the
shadow saves it: `aitask_shadow_rejected.sh snapshot <task_id> <N> [--kind
plan|diff] [--partial]` (text on stdin) stores
`.aitask-shadow/<task_id>/<kind>_r<N>.md`, and `snapshots <task_id>` lists them
as `SNAPSHOT:<kind>|<N>|<complete|partial>|<path>` (path last — split on at
most three `|`). Same task-id validation, same mutex, same atomic write as the
rejection store; a repeat of the same (kind, round) overwrites; `prune` sweeps
them at archive. Plan producers snapshot at the start of every round from the
first clean source that applies — the externalized plan, else the followed
agent's single visible draft-plan file, else a widened deep capture delimited
to the *latest* rendering and verified to hold each top-level heading exactly
once — and mark the file `--partial` when that verification fails, so a
round-2 comparison against an incomplete or generation-mixed baseline is
announced rather than silent. `tests/test_shadow_snapshot.sh` pins the verbs.

### Spin-off triage arm

The picker's fourth disposition. `t` marks the focused concern `»` — *keep this,
but as its own task* — mutually exclusive with forward (`✓`) and reject (`✗`).
Unlike a rejection the row is **not** dimmed: the concern is being kept, just
elsewhere. It is the anti-bloat answer to a plan absorbing every secondary
concern across rounds.

On picker confirmation each spun-off concern becomes a **draft** task:

```
aitask_create.sh --batch --silent --name <name> --desc-file - \
  --priority <concern priority> --labels shadow-concern \
  --followup-of <task_id> --followup-kind review_finding
```

- **No `--commit`** — drafts land in `aitasks/new/` and claim no id, so the arm
  is offline-safe and reversible with `rm`. Finalize with `ait create`.
- The body travels on **stdin** (`--desc-file -`); a concern body is free text
  that routinely contains brackets, pipes and newlines.
- **Names carry a per-batch nonce** — `shadow_<region>_<nonce>_<index>`, with the
  concern's id left out (it means nothing outside its block) and the region
  segment truncated to fit the length cap and the nonce/index never cut.
  Draft filenames are only minute-stamped, so a batch index alone (or a
  worker-start second) would let two same-region spin-offs render to the same
  path and silently replace one another.
- **Reporting is by path, never id** — drafts have none yet. `aitasks/new/` is a
  shared drop directory, so the toast always names the batch selector
  `ls aitasks/new/*<nonce>*`, which stays valid even when the path list is
  capped.
- **Loop hygiene:** one batched `aitask_shadow_rejected.sh add <task_id>
  --producer spinoff` records the whole successful set, so the next round
  suppresses concerns that are now tracked elsewhere. This reuses the rejection
  store as designed — do not build a parallel one.
- **Created-but-not-suppressed has its own wording** on purpose: the drafts
  exist while the store write failed, so re-spinning them would duplicate. That
  is the one outcome a user must not misread as either success or failure.

**The duplicate guard ignores the id.** Ids are renumbered every round, so
`concern_parser.concern_already_recorded` compares priority, body and the id-free
label, also against entries stored before concerns had ids. A concern the parser
gave no id must match as a whole line. Rules and residuals: `concern-format.md` ("Triage blocks").

**Accepted limitation — the duplicate guard is single-process.** The
already-spun-off check reads the store before creating, so two monitors bound to
the same task (a full monitor and a minimonitor, say) can both see "not yet spun
off" and each create a draft. The cost is one extra *unfinalized* draft, owned by
no task id and removable with `rm`.

### Cost-benefit triage

`>ct` (`concern-triage.md`, t2527) is the second anti-bloat answer, beside the
spin-off arm: a valid concern forwarded as written is addressed in full, and each
round then adds mechanism to answer the last one. The trailers price a concern
but offer no smaller way to get its value. The triage is a **skill procedure**:
its output is an ordinary block with no grammar, picker mode or store verb of its
own. The conventions are in `concern-format.md` ("Triage blocks"); the
reasons behind them:

- **Ids and tags ride in `region`.** Every review numbers its concerns there and
  the triage reuses those numbers. The region is free text and never a key, and
  the picker lifts the id out into its own highlighted column (`concern-format.md`,
  "Concern ids"). The cost is up to about 8 of the 30 region characters, so long
  labels are shortened. Tags are words because the Codex and OpenCode renderers
  rewrite markdown punctuation.
- **The `Round:` header is copied.** A triage reads nothing new from the followed
  agent. A fresh timestamp would clear the block-age warning without a review,
  and a new N would shift the round the auto-recheck loop derives. The changed
  payload alone re-offers the picker, since minimonitor keys on
  `(round, reviewed_at, payload)`.
- **Block rules are delegated.** The procedure re-reads the originating
  producer's rules list and states its differences. It is deliberately not in
  `KNOWN_PRODUCERS`: those guards pin rules that are false for a triage (a
  shell-sourced timestamp, a snapshot, the preamble), and a fifth copy is the
  drift they exist to contain.
- **The store is consulted before selection.** The spin-off duplicate guard
  ignores the id but not a tag or a reworded body, and rejected concerns have no
  picker-side guard at all. Re-emitting a concern settled since the original block
  would let it be spun off twice or offered again. A consult that removes a row
  always yields a block, metadata-only when nothing is left, because the last
  block wins.
- **Rows are settled only in the picker.** The triage reads the store and writes
  nothing to it: `r` rejects a whole concern and `t` spins it off, as for any
  block. An in-procedure question used to record rejections and remedy-only
  declines (`--producer triage`, entries opening `Declined remedy only:`). It was
  removed (t2568) because it overlapped `r` / `t`, and being non-skippable it
  interrupted nearly every triage with a `drop` or `swap` row to collect "record
  nothing". Passing on an expensive remedy is now done by forwarding the cheaper
  row. No store held a remedy-only entry when the question went (all registered
  projects checked); one written earlier is self-describing and producers match
  by meaning, so it still reads as remedy-only and no special case is kept. The
  protection against pressing `r` on a `swap` row is wording (the tag, the cheat
  sheet, the docs), not a guard.
- **The selection is stated.** Step 3's rules were invisible, so users could not
  learn to steer `>ct`. The prose opens with the mode that applied (named ids,
  bare on a fresh block, bare on a triaged block), the families actually
  selected after suppression and shared-remedy expansion with the reason for any
  difference, and a short cheat sheet of the other calls, also when nothing was
  selected.

- **The shadow never starts it.** It offers `>ct` after a costly review and waits.
  An armed auto-recheck loop types it for the user who armed it ("Automatic
  triage" above), which the shadow treats like a typed one.

Deferred: grouped selection in the picker (marking one variant would unmark its
siblings), a picker key for the triage, and a picker-side guard on `r`.

### Targeted plan review

`>pt` (`plan-targeted.md`, t2567; design in t2562's plan) judges the whole
design against priorities the user names, in their order. A review round hunts
for failures and a recheck runs that review again; neither asks whether the
design as a whole suits those priorities, so a premise from the first draft can
pass as on track. The t2554 plan is the example:
its ordinary review said "on track" while its commit-time retirement of edit
observations created the race that most of its state then had to guard. The
reasons behind the procedure's shape:

- **Not a producer.** `concern_parser.py` takes the last block on the pane,
  and `build_clipboard_payload` sends a preamble plus selected marker lines.
  A targeted pass needs one cohesive message, and a block of its own would
  displace the last review's block from the picker. So it emits prose and one
  `text` code block, allocates no round and writes no snapshot.
  `tests/test_concern_parser.py` pins that its output leaves the earlier block's
  concerns, metadata, signature and payload unchanged.
- **The baseline is the visible answer.** No durable store: a separate
  baseline file would bring storage, cleanup, concurrency and privacy costs
  before repeated cross-session losses justify them. The answer therefore
  records, per requirement and criterion, a self-contained observation that
  still means something once the draft it describes is overwritten.
- **Both boundaries of one revision.** The ordinary heading test of
  `round-preamble.md` §6 (rung 3) can accept an old complete rendering joined to
  a title-less newer tail with different headings. A whole-plan judgment on such
  a mix would be wrong in ways the user cannot see, so the targeted pass needs
  interface evidence of a single message's start and end and otherwise treats
  the capture as partial. Ordinary rounds keep their rule.
- **Three comparison levels.** A full comparison needs the original verified
  against its digest. With only the recorded assessment, the comparison is
  limited to the evidence it recorded: unsupported earlier values are unknown,
  and it never claims an exhaustive diff. Shadow never saves a copy. The user
  saves the original privately and verifies its SHA-256 before forwarding when
  only a mutable draft exists.
- **Marker-safe in the whole answer.** `_last_block_region`
  takes the last opening sentinel anywhere on the pane (`rfind`), so a targeted
  answer that quotes a plan's sentinel text, even inline, hides the last
  review's concerns. The procedure therefore describes such text in words, and
  never spells a sentinel itself, since a shadow that prints the file would put
  it on its own pane. `tests/test_concern_parser.py` pins both the safe
  rendering and the failure it prevents.
- **Only the user's own decisions in the message.** The pilot's history run
  drafted risk acceptance the user had not given and a priority they had not
  named, while its own question about that choice was still open. The message
  now states only what the user gave, and keeps an open choice conditional or
  asks first.
- **No fixture cues in the procedure.** Every condition of the deferred
  evaluation runs the same skill, so `plan-targeted.md` names no mechanism or
  wording from the evaluation fixtures (the render test lists the cues it
  refuses); examples live in docs and tests.
- **Review history as advisory clues.** Earlier rounds, a previous assessment,
  snapshots and committed plan revisions help explain how complexity
  accumulated and point at decisions worth reconsidering. The procedure uses
  whatever is at hand and builds no chronology. Explanations may be tentative
  when marked so. A claim that a revision *improved* still needs the verified
  evidence above.

Deferred: picker support for the editable message, a durable baseline store,
auto-loop wiring. The fixture pilot, with its token usage and the estimate for
the still-open three-condition evaluation, is in
`aidocs/benchmarks/shadow_pt/pilot_report.md`.

### Where the shadow's own patterns live

The **shadow** pane's composer / working / option-row patterns live in
`.aitask-scripts/monitor/review_loop.py`, **not** in `prompt_patterns.py`.
The two are complementary and the split is deliberate: `prompt_patterns.py`
owns *followed*-pane dialog detection (`awaiting_input`, per-agent, see
`monitor_idle_and_prompt_detection.md`), and the review loop *reuses* those
same per-agent patterns as its negative half while adding the positive
composer detection they do not provide. Both are version-sensitive terminal
UI text, pinned against live captures and maintained in-place when an agent's
UI changes — the `prompt_patterns.py` practice (t1474). The raw fixtures are
`tests/review_loop_fixtures.py`.

`SHADOW_READY_DETECTORS` ships `claude`, `codex` and `opencode` — every member
of `agent_keys.AGENT_KEYS`. Arming still refuses visibly for a shadow agent that
resolves but has no detector, and separately for a shadow whose agent could
**not be resolved** — those two are different messages on purpose, because an
unresolved key is frequently a timing answer rather than a permanent one, and
mid-loop it *holds* rather than auto-disarming.

The first of those refusals now has **no real-agent subject**. It is kept, and
exercised in tests with a synthetic key, because it is exactly what a future
agent wired into `AGENT_KEYS` ahead of its detector will hit. Deliberately
**not** replaced by a `set(AGENT_KEYS) <= set(SHADOW_READY_DETECTORS)` tripwire:
that would turn a legitimate intermediate state — a new agent key landing before
its detector is written — into a build break, converting a graceful degradation
into a failure.

The shadow's agent is independently selectable via `E`, so a Claude followed
pane can legitimately have a Codex or an OpenCode shadow — real configurations,
observed live, and the ones the loop was extended to support.

**Two structural shapes, one shared order.** `review_loop._ordered_state` owns
the measured verdict order (dialog patterns → structural positive → `working`
only outranks a would-be `ready`) and takes the positive half as a parameter, so
adding an agent never duplicates that order. `_composer_state` is the glyph-line
shape (a one-character prompt glyph plus a pad — Claude, Codex);
`_opencode_box_state` is the gutter-box shape. A new agent picks one or adds a
third; it must not widen either to fit.

### Recipe: measuring a new agent's readiness surfaces

Both t1509 and t1520 built this harness from scratch in a session scratchpad and
threw it away. It is recorded here as a recipe rather than shipped as a script,
so the third agent's task is a re-run instead of a rewrite.

1. **Drive a live pane on a private socket** — `AITASKS_TMUX_SOCKET=<name>`,
   never the `-L ait` gateway, in a throwaway repo. 120x30.
2. **Sample with the production argv verbatim**: `capture-pane -p -e -t <pane>
   -S -15`, every **0.25 s**, stamping `time.monotonic()`. Note what that argv
   actually returns (below) rather than assuming a window size.
3. **≥ 5 repetitions per interaction kind**, and include the pathological one:
   an interaction answered so that **no work follows**. That is what proves the
   settle latch's deadline release is load-bearing; without it a latch clearable
   only by a `WORKING` observation looks fine and wedges in production.
4. **Classify through the real detector, but never let it be the only witness.**
   Record two independent channels beside its verdict: **harness ground truth**
   (when the driver pressed Enter / answered) and **literal screen evidence**
   (plain substring searches, not the shipped regexes). A sample where a channel
   says *working* while the detector says `ready` is a **detector defect** and
   invalidates the run — a narrow working regex otherwise makes the measurement
   report "no injectable window" precisely because the detector is broken.
5. **The metric** (t1509's refinement — do not re-derive it): the *longest run
   of consecutive byte-identical `ready` captures that is followed later in the
   same repetition by a `working` capture*, discounting the t+0 pre-submit
   sample. The naive "gap until the working indicator appears" measures zero.
6. **Also answer, per agent:** is the working state ever byte-identical across
   two consecutive samples (i.e. does hash-stability act as an independent
   second brake, as it does for all three shipped agents)? And where does the
   working indicator render relative to the composer — inside it, or outside
   where a short pane can drop it?

**`-S -15` is not a 15-line window.** It carries no `-E`, so it reads from 15
lines back to the **bottom of the visible pane**. On an alternate-screen pane
(`alternate_on=1`, `history_size=0`) there is no scrollback, and the capture is
the **whole visible pane** for any `-S` value. On an inline pane (Claude Code,
and every framework-launched Codex pane) it is up to 15 history rows **plus**
the whole visible pane.
Check `#{alternate_on}` for the agent you are measuring. The 15 is a scrollback
floor. Fixtures should be stored at the extent production
actually reads; the `CODEX_*` set's trim-to-15 convention is a fixture habit, and
copying it onto OpenCode was measured to drop a load-bearing row.

**Resolving the shadow's agent needs its pid, not just its command.** Codex
installs as a node wrapper, so `pane_current_command` reports `node`;
command-only resolution (`agent_key_from_command`) answers `""` for it and no
detector would ever be reached. `shadow_query_args()` therefore carries
`#{pane_pid}` as a fourth field and the arm/mid-loop gates use the two-rung
`agent_keys.agent_key_from_pane`, off the event loop (rung 2 shells out to
`pgrep`+`ps`).

## Configuration

- `defaults.shadow` in `codeagent_config.json` — the agent+model used for the
  shadow companion, editable in `ait settings` → Agent Defaults (project layer +
  `.local` user override) like any other operation default.
- `tmux.shadow_same_window` in `project_config.yaml` (TMUX schema) — `true`
  (default) spawns the shadow as a split in the followed agent's window; `false`
  spawns it in a separate `agent-shadow-*` window.
- `shadow_impl_review_tier` in an **execution profile**
  (`aitasks/metadata/profiles/<name>.yaml`) — the default effort tier for
  `impl-challenge` (`quick` | `default` | `advanced` | `deep`). When set, a
  generic "review the implementation" runs at that tier and the 4-option tier
  prompt is skipped; unset keeps the prompt. A tier named in the user's ask
  overrides it either way. **It only takes effect once `default_profiles.shadow`
  names that profile** — the shadow resolves its profile through
  `aitask_skill_resolve_profile.sh shadow` like any other skill, which returns
  `default` when the mapping is absent, so shipping the key in `fast.yaml`
  without the mapping leaves it inert. Add it in `project_config.yaml` (team) or
  `userconfig.yaml` (personal):

  ```yaml
  default_profiles:
    shadow: fast
  ```

- `@aitask_shadow_phase` — pane option on the **shadow** pane carrying the
  advisory workflow-phase signal (t1420), written at spawn by
  `monitor_core.spawn_shadow` and re-stamped every tick by both monitor TUIs via
  `refresh_shadow_phase_stamp`. The write is an `if-shell -F` on the shadow's
  `@aitask_shadow_target` still naming the followed pane, read the way discovery
  reads it (surrounding whitespace ignored, Unicode spaces included) and evaluated when tmux runs it, so
  a shadow pane re-bound to another agent after the listing that named it is
  never written. Not user configuration: it is machinery, listed
  here beside the other `@aitask_shadow_*` options so the family is discoverable.
  Read with `aitask_shadow_capture.sh --phase`.

## Phase detection (advisory)

Detecting the followed agent's *workflow phase* was deferred for a long time,
and shipped in t1420 **in the sanctioned shape only**: a hint that changes a
*default*, never a check that changes what is *permitted*. The rule the deferral
protected is now a live constraint:

> Phase detection must never become a flow step, a prerequisite, or a gate on
> what the user can ask. Every shadow capability is available at every phase,
> including `UNKNOWN` and a phase that is simply wrong. A wrong or unavailable
> phase costs the user at most one extra keystroke.

It is enforced, not merely stated: `tests/test_shadow_phase_advisory.sh` sweeps
every rendered shadow closure for a phase-conditioned refusal and drives every
phase value — including a deliberately wrong one — through the read path.

### The signal

`lib/workflow_phase.py` is the seam; `PhaseSignal` carries a phase
(`PLAN` / `IMPLEMENT` / `REVIEW` / `POSTIMPL` / `DONE` / `UNKNOWN`), a separate `waiting` state, the
`source` that answered, and the provenance behind it. `UNKNOWN` is a **first
class answer** meaning "cannot tell" — deliberately distinct from `PLAN`,
because `resume_point`'s empty-ledger default is `PLAN` and a consumer that
inherited it would confidently report "planning" for every task forever under a
profile that does not set `record_gates`.

Three sources, in precedence order:

1. **Tier A — workflow prompts** (agent-neutral). The checkpoint questions
   task-workflow authors itself ("Plan saved to …", "Implementation complete.
   Please review and test the changes.", …). These read identically under every
   code agent because the framework, not the agent, writes them.
2. **Tier B — native dialogs** (per-agent), keyed on the monitor's
   `awaiting_input_kind`. A *generic* confirmation is deliberately not a key, so
   it contributes nothing.
3. **The ledger** — `gate_ledger.resume_point_from_text` over the recorded
   `## Gate Runs` checkpoints, plus `has_gate_markers` to tell "no ledger" from
   "in planning".

**`REVIEW` is a display refinement of `IMPLEMENT`, not a fourth stage.** Tier A
maps the Step 8 review prompt to `REVIEW`, and the ledger half reports it when
`gate_ledger.review_requested_from_text` holds (a `review_requested` pass after
the current `plan_approved` pass, and no `review_approved` pass after it; see
`aidocs/gates/ledger-driven-reentry.md`). `resume_point` stays 3-state, so the
ledger half refines `IMPLEMENT` only. A consumer that branches on the phase and
does not care about the refinement goes through `workflow_phase.stage_of()`,
which maps `REVIEW` to `IMPLEMENT`. `review_loop.compose_recheck_prompt` and
the shadow skill's phase-driven default both treat it as the implementation
stage. `PHASE_STAGE` is a general many-to-one table, so a later display-only
phase adds one entry there.

### Currency: why the screen tiers are gated

`capture-pane -S -<n>` reads **scrollback**, so an *answered* checkpoint sits in
the tail long after the agent moved on — measured at 26 stale occurrences in one
real session's history, against zero live prompt markers (a live prompt exists
only in the visible region; an answered one is followed by a summary line, and
on Claude Code 2.1.348 its header and text stay in scrollback above it). Matching
a bare anchor would therefore be almost entirely false positives.

So the screen tiers require **both**: the pane is blocked on input, **and** the
anchor sits inside the **current question block**. `awaiting_input` alone is not
enough — it proves *a* prompt is live, not that the matched one is.

The block boundary is structural, not a distance: an `AskUserQuestion` renders
one header line directly above its question text, the chip `` ☐ <Header> `` on
Claude Code 2.1.226 and `Ask · <Header>` (a tab row `Ask  <Header>  …  Submit`
for several questions) on 2.1.348. The block starts at the last header on
screen. An answered 2.1.348 widget leaves its header and text in scrollback, but
the live widget is always the bottom-most thing drawn, so an older header is
always above the current one; currency itself comes from the footer, which only
the live widget draws. Everything above the current header belongs to an
earlier, already-answered prompt. 2.1.348 also draws the question text behind a
`│` gutter and wraps it to the pane width, so a gutter run is re-joined into one
line before the anchors are matched (`workflow_phase._claude_logical_lines`);
within one such line the anchor that starts last wins. It also styles the
header and the gutter, so the monitors strip the capture's escapes before
composing (`GateSummaryCache.phase_for`). A proximity bound cannot do this job — the widget's own inner rule sits *below* its question, and a stale anchor can fall within any
fixed number of lines of the bottom once a later, unrelated question renders
under it. Anything ambiguous (no block, no anchor in it, a different prompt kind)
suppresses in favour of the ledger and says which condition failed.

### Per-agent availability — do not read more coverage than exists

Tier A's *anchors* are agent-neutral, but establishing that a prompt is
**current** needs per-agent markers, and those are not uniform:

| agent | ledger half | Tier A (live) | Tier B (native) |
|---|---|---|---|
| Claude Code | yes | yes (`claude_askuserquestion` + the `☐ <Header>` / `Ask · <Header>` header line) | yes (`claude_plan_approval`) |
| Codex CLI | yes | yes (`codex_question` + the `Question N/M` header) | **no — measured** |
| OpenCode | yes | yes (`opencode_question` + the `┃`-gutter block) | **no — measured** |

Tier B being empty is about the *phase*, not about classification: Codex and
OpenCode both have measured **native-dialog boundaries** (t1518) that let the
review loop tell work from a selection redraw while such a dialog is up. A
dialog can be classifiable without carrying a workflow phase, and these two are.

An agent without markers degrades to the ledger-derived phase, or `UNKNOWN` —
never to a guess. Ask `workflow_phase.live_tiers_available(agent)` rather than
assuming.

**Tier B is empty for Codex and OpenCode by measurement, not by omission**
(t1467 inventoried both live). Neither CLI has an `ExitPlanMode` analogue, so
the only native dialogs either renders are tool confirmations — and a tool
confirmation carries no workflow phase for them any more than it does for
Claude. For those two agents the phase therefore comes from **Tier A or the
ledger, never Tier B**. Do not add a row without a new measurement finding a
phase-bearing dialog.

**Agent identity is inferred, and the inference can fail.**
`pane_current_command` is not authoritative: `claude` and `opencode` ship native
binaries and report their own names, but a wrapper-style Codex install reports
`node` (its launcher spawns the real binary as a direct child). Resolution is a
two-rung ladder — `lib/agent_keys.agent_key_from_pane`, the pane's command then
one level of children — and when both rungs fail the phase is ledger-only and
**says so**: `PhaseSignal.resolution` is `unresolved` and both renderers append
an "agent unresolved" qualifier. That qualifier is deliberately independent of
the phase, so it survives a confident `IMPLEMENT ⏸` rather than only appearing
when the phase is already unknown.

**Phase available ≠ recheck loop armable.** The auto-recheck loop asks
`review_loop.review_loop_agent_supported`, not `live_tiers_available`. The first
answers "can an advisory hint be derived"; the second answers "may a loop that
*injects keystrokes* into the shadow pane be armed".

All three shipped agents satisfy both today — Claude from the start, and Codex
and OpenCode since t1518 measured each one's native-dialog boundary live and
observed it arm and fire exactly one round. **The distinction is still real, and
still enforced:** an agent wired into `AGENT_KEYS` ahead of its own boundary
evidence satisfies the first and must not satisfy the second, so widening
`REVIEW_LOOP_AGENTS` stays a per-agent decision backed by its own live session
rather than something inherited from having prompt markers.

**An armed agent's every prompt kind must resolve.** Arming is not enough on its
own: a pane parked at a dialog `classify_followed_change` cannot anchor returns
`UNKNOWN`, which never satisfies the work latch and never resets it, so the loop
arms and then silently never fires. Three tables carry that contract in
`monitor/review_loop.py`:

| table | for |
|---|---|
| `NATIVE_DIALOG_BOUNDARIES` | dialogs anchored by a header line (regex) |
| `NATIVE_DIALOG_STRATEGIES` | dialogs delimited by shape (callable); consulted **first**, empty today but always defined so the lookup is unconditional |
| `DELIBERATELY_UNANCHORED_KINDS` | `(agent, kind)` pairs with no boundary **on purpose**, each with a written reason |

`ArmedAgentKindCoverageTests.test_every_armed_agent_kind_resolves` in
`tests/test_review_loop.py` makes this total: for every agent in
`REVIEW_LOOP_AGENTS`, every kind `prompt_patterns.scope_patterns` can report —
including the cross-agent `"all"` group — must appear in a question-widget
table, a dialog table, or the exemption table. A kind in none of them is an
omission and fails. When adding an agent, expect to add rows to all three.

**Claude's permission dialog is anchored since t1540**, which measured it live
against 2.1.233 across seven pane geometries (120x30 down to 120x6). Both
`claude_help_bar` and `claude_proceed` now carry one shared boundary — the
dialog's `Do you want to proceed?` question — and left the exemption table.

Two things about that row are worth knowing before touching it:

- **Which kind is reported depends on pane height**, and both are reachable. At
  ≥11 rows the full option list fits, the question renders outside the 6-line
  `_PROMPT_DETECTION_TAIL_LINES` window, and the bottom-anchored
  `claude_help_bar` matches. At ≤9 rows Claude truncates the option list to the
  selected row, which lifts the question *into* that window, and `claude_proceed`
  wins on first-match. This is why `claude_proceed` has a row at all — unlike
  `codex_yes_proceed` it was observed live, not shipped on inference.
- **The boundary's literal is shared with the kind selector** (t1557). t1540 made
  this boundary a whole-line anchor so user-typed text could not relocate it, but
  left `prompt_patterns.claude_proceed` — the pattern that *selects* the kind —
  a substring. The dialog's option 1 is editable (`Tab` amends it), so typing the
  phrase into it put a second copy inside the 6-line detection window while the
  real header stayed outside it: the reported kind flipped `claude_help_bar` ->
  `claude_proceed` and `classify_followed_change` returned `WORK` on its
  `prev_kind != curr_kind` short-circuit, **ahead of any boundary lookup** — the
  spurious-fire direction again, and again unreachable from this table. Both
  layers are now built from one literal in `prompt_patterns.py`, with the same
  whole-line framing: the selector `CLAUDE_PROCEED_LINE_RE`, and the boundary
  `CLAUDE_PERMISSION_HEADER_RE`, which also lists the Write and Edit headers.
  They remain different roles, block location and kind selection, so
  `test_boundary_and_prompt_pattern_share_one_literal` guards the shared literal
  rather than assuming it.
- **The row is scoped to the measured permission dialogs, deliberately.**
  `claude_help_bar` is Claude's generic blocked-on-input footer. Only the Bash,
  Write and Edit dialogs were measured, so on any other help-bar surface the
  boundary simply fails to locate and the kind falls back to `UNKNOWN`, the
  conservative default.
  A boundary-rot detector must therefore distinguish "scoped boundary, dialog
  never measured" from "shipped literal stopped matching its own dialog", or it
  will fire continuously on this row.

t1540 also had to fix an **upstream detection defect** to make the row
load-bearing: `claude_help_bar` was anchored on `Esc to cancel · Tab to amend`,
but 2.1.233 drops the amend affordance on the dialog's "always allow" option, so
that frame reported no kind at all. A pure cursor move onto it flipped
`awaiting_input` and `classify_followed_change` returned `WORK` — the
spurious-*fire* direction — short-circuiting ahead of any boundary lookup. No
boundary row can reach that path; the pattern in `monitor/prompt_patterns.py` had
to accept either affordance first.

**Claude Code 2.1.348 changed the footer again**, to `tab to amend · ctrl+x r to
report unwanted prompt · esc to cancel`, or `ctrl+x r to report unwanted prompt ·
esc to cancel` on the "Yes, and …" options and while amend text is typed.
`claude_help_bar` accepts both 2.1.233 and 2.1.348 footers. The 2.1.348 arm
matches the whole footer line and only as the pane's last non-blank row, since
the live dialog replaces the composer. A footer quoted in the transcript, with
the composer below it, therefore does not read as the dialog, which matters here
because `shadow_state` scans the whole tail. The arm's own comment in
`prompt_patterns.py` records its one known false positive. Two 2.1.348 facts
affect this row:

- **The two kinds are one dialog for the kind-change check.**
  `review_loop.SAME_DIALOG_KINDS` maps `claude_proceed` and `claude_help_bar` to
  one dialog id, and `classify_followed_change` compares those ids.
  On 2.1.348 a cursor move never moves the header. Amend text that wraps does:
  measured at 120x10, the header went from -6 to -7 and the kind flipped
  `claude_proceed` -> `claude_help_bar` with the transcript above unchanged. That
  is the same pre-boundary `WORK` short-circuit as above, reached from the
  user's typing. A group may only hold kinds that already share one boundary
  object; `SameDialogKindsTests` enforces it, so the table cannot grow into
  unrelated dialogs. A change between different dialogs still returns `WORK`.
- **The boundary lists every measured dialog header.** Bash asks `Do you want
  to proceed?`, Write `Do you want to create <file>?` and Edit `Do you want to
  make this edit to <file>?`, and all three report `claude_help_bar`. Between
  two of them the kind is unchanged, so unless the new output scrolls into
  history, only the boundary sees the progression. When it knew only the Bash
  header, a Bash -> Write step that scrolled nothing classified `UNKNOWN` and
  fired no recheck. The file name must be one token with no space,
  `/` or `?`, which keeps an agent's prose question out. A dialog whose file name
  has a space therefore does not anchor and stays `UNKNOWN`. The live Bash ->
  Write -> Edit captures are `CLAUDE_2348_SEQ_*` in
  `tests/review_loop_fixtures.py`.
- **Two rules keep a wider boundary from merging dialogs.** First,
  `classify_followed_change` compares the boundary rows themselves, not only the
  rows above them: one pattern now matches three different headers, so an
  unchanged prefix with a different header is a new dialog (`WORK`). Second, the
  upward search stops at the first rule row (`NATIVE_DIALOG_BOUNDARY_STOPS`).
  Every captured permission dialog draws a `─` or `╌` rule above its header
  (2 rows above on 2.1.348, 6 on 2.1.233) and none below it, so meeting a rule
  first means the live header did not match. Without the stop, the search walked
  on into the transcript and could anchor on an older matching line, which hid
  new output above the live dialog as `SELECTION_ONLY`. With it, that case is
  `UNKNOWN`.

**Still unanchored, now for a measured reason:** `claude_trust_folder`. Its kind
is not reported at all on 2.1.233 — the confirm/cancel options render as a
numbered list the pattern no longer matches, *and* the pre-TUI trust screen draws
top-aligned so the whole dialog falls outside the detection window. A boundary
cannot be consulted for a kind that is never detected, so the fix belongs in
`prompt_patterns.py`, not here.

### Transport and consumption

The monitor TUIs compose the signal per tick and stamp it on the shadow pane's
`@aitask_shadow_phase` (see Configuration). It is written **inside**
`spawn_shadow`, before control returns to the app — the per-tick re-stamp alone
would leave a window in which a user launches a shadow, it reads `--phase`
before the next tick, and it misses the very checkpoint it was spawned for. A **pane option, not argv**: argv
would freeze at spawn, while the shadow re-reads on every refetch.
`monitor_core.refresh_shadow_phase_stamp` is shared because *both* TUIs spawn
shadows — and unlike the `@aitask_shadow_target` stamp, which kills the pane on
failure, it is best-effort: an advisory hint must never be able to destroy a
shadow.

**Where a tick finds the shadow.** A minimonitor subscribed to the status
stream reads the stream's verdict (`MonitorClient.published_shadow`) instead of
running `list-panes -a` every tick. The server publishes the shadow bindings it
parsed in discovery (`discovery.shadow_evidence`, see
`monitor_status_protocol.md`), including shadows whose capture failed and frozen
stand-ins with a retained marker. "No shadow" is trusted only when every scanned
session listed, no row was rejected and the client is not resynchronizing after
a stream gap; "this shadow" only when the published
record is the newest bound pane. In every other case, and whenever the stream
is unserved or the review loop is armed, the tick uses the direct
`find_shadow_pane_info_async` query.
Stream evidence never reaches an armed loop: a tick whose loop armed while it
was in flight skips the loop service and discards its freshness read, and the
read recency is keyed to the (followed, shadow) pair it was measured for, so
`L` measures the pair it resolved and never inherits another shadow's
verdict. Known limit: a shadow moved by hand into a session no project maps to
is not scanned, so the unarmed per-tick reader (offer toast, stale banner,
phase stamp) does not see it; arming, `c` and the launch guards keep the
server-wide direct query.

The shadow reads it with `aitask_shadow_capture.sh --phase [<task_id>]` — one
line, always exit 0, never refusing — and uses it as the middle rung of
**explicit user wording > detected phase > ask**, announcing what it resolved
and how to override.

**The same principle removed `impl-challenge`'s "too early to review" gate.**
That gate refused to start a review until the plan carried a
`## Final Implementation Notes` section, on the premise that its absence meant
the implementation phase had not finished. The premise was backwards:
task-workflow writes those notes inside the **"Commit changes"** branch of Step
8, *after* the Step-8 review prompt — so at the single most common moment a user
reaches for a shadow implementation review (the followed agent parked at
"Implementation complete. Please review and test the changes.") the notes are
absent **by construction**. The gate therefore fired on the normal path and
charged an abort/proceed confirmation for doing exactly the intended thing. It
is now a **review-state assessment** that states what it resolved instead of
asking permission to proceed. Only a genuinely un-reviewable state — all four
diff channels empty — stops the run, and that is a report, not a prompt. A
missing plan degrades the run (angles S1/S2 go unavailable) rather than blocking
it. Anything that inspects the followed agent's state to decide whether the user
may proceed is the shape this rule forbids.
