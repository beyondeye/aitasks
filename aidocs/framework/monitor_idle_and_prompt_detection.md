# `ait monitor` — Idle, "Awaiting User Input", and Completed Detection

Specialist guidance for the three **independent** signals `ait monitor` and
`ait minimonitor` use to classify an AGENT pane:

| Signal | What it detects | Threshold | Source of truth |
|--------|-----------------|-----------|-----------------|
| `is_idle` | Pane content has not changed for ≥ `idle_threshold` seconds (default 5 s). | Time-based. | `_finalize_capture` in `.aitask-scripts/monitor/monitor_core.py`. |
| `awaiting_input` | The captured pane text contains a known "agent is paused on a prompt" regex. | Immediate (no wait). | `.aitask-scripts/lib/agent_prompt_patterns.py` (regex registry). |
| *completion* | The pane's **task** is archived (`archived`), and whether its workflow run recorded its end for this archival (`done`). | Immediate. | `task_completion()` in `.aitask-scripts/monitor/monitor_core.py`, re-exported by `monitor_shared.py`. |

UI priority is `awaiting_input > done > archived > is_idle > active`. The signals are
**deliberately independent**: a subagent doing real work with only the
activity dot (`●`) animating is `is_idle=False` *and*
`awaiting_input=False`; an agent stuck on a Yes/No prompt is flagged
immediately regardless of the idle timer.

Completion is different in kind from the other two — it is a property of the
pane's **task**, not of its captured text, so it is not a `PaneSnapshot` field.
`task_completion(info)` returns `COMPLETION_DONE`, `COMPLETION_ARCHIVED` or `""`:

- **archived**: `status: Done`, a path under `aitasks/archived/`, or a task
  found only in an archive bundle (`TaskInfo.bundled`). Every signal is checked
  because `aitask_archive.sh` writes `status: Done` *before* it moves the file,
  so a refresh tick can land between the two and see either alone.
- **done**: archived, and `TaskInfo.workflow_done` is set because the run
  recorded its end for this archival (`gate_ledger.workflow_end_recorded`: the
  task's `archival_id` matches the `note=archival:<id>` of its last
  `workflow_done` pass). The record is the last command of `workflow-end.md`'s `## Complete`
  path, so the blue DONE never shows while the run is still in its last step.

The recording is best-effort: a run that crashed, an older framework
version, another agent, a manual archive, or a record that was skipped all
leave the task **archived** (ARCH, umber), never falsely done. There is no idle
or screen-text heuristic. An agent parked on its final prompt still renders
`PROMPT`: that is actionable now, whereas done or archived is not.

## When to edit `agent_prompt_patterns.py`

Edit
[`./.aitask-scripts/lib/agent_prompt_patterns.py`](../../.aitask-scripts/lib/agent_prompt_patterns.py)
when:

- The monitor fails to flag an agent that is visibly waiting on user input
  (confirmation prompt, tool-permission prompt, numbered selection menu).
- A new code-agent CLI is added (`opencode`, `gemini`, future tools).
- An existing agent changes its prompt wording across a release.

Add the new wording as a `PromptPattern(name=..., regex=re.compile(r"..."))`
under the matching code-agent group (`claude`, `codex`, `opencode`,
`gemini`, or `all` for cross-agent text). `name` is surfaced via
`PaneSnapshot.awaiting_input_kind`, so make it human-readable (e.g.
`claude_proceed`, `codex_yes_proceed`). The claude group ships
`claude_askuserquestion`, `claude_plan_approval`, `claude_trust_folder`,
`claude_proceed` and `claude_help_bar`; codex ships `codex_question`, `codex_mcp_form`,
`codex_permission`, `codex_yes_proceed` and `codex_update_prompt`; opencode
ships `opencode_question`, `opencode_permission` and `opencode_palette`.

Two kinds are not patterns: `codex_question_at_prompt` and
`codex_question_unassociated`. A workflow question that fell back to the
ordinary prompt has no on-screen marker, so it is read from the question
server's durable state. `codex_question_at_prompt` names the pane that serves
the question (the serving process's ancestry). For a Codex started by hand,
whose server the shared app-server daemon runs outside every pane, no pane can
be named: every pane running a client that could hold the question gets
`codex_question_unassociated` — "one of these panes", never "this one". Screen
text is not consulted for either
(`monitor_core._question_at_prompt`, `aitask_questions/waiting.py`). Both are
reported only for an idle pane on which no pattern matched. See `aidocs/codeagents/codex_questions.md`, "Monitor
recognition".

> **Measured drift, 2.1.233 (t1540).** `claude_trust_folder` **no longer fires on
> the live dialog**, for two independent reasons: its confirm/cancel options now
> render as a *numbered* list, which the adjacency pattern does not match, and the
> pre-TUI trust screen draws **top-aligned**, putting the whole dialog outside the
> 6-line window regardless of wording. An agent blocked on the trust gate
> therefore reads as idle. The unit tests still pass because they exercise
> synthetic snippets in the old geometry — the pattern is correct about a screen
> the CLI no longer draws. Fixing it needs a fresh live capture (the dialog
> renders only once per untrusted path, so use a path that has never been opened).
> This is a live example of rule 3 below biting in reverse: a pattern can be
> perfectly specific and still be dead.

> **Measured drift, 2.1.348 (t2536).** The question widget's footer became
> `↑/↓ to navigate · enter to select · esc to cancel` (with `←/→ to switch · `
> after the first item for several questions), and its header chip became
> `Ask · <Header>`. `claude_askuserquestion` and the workflow-phase block
> boundary accept both generations. `claude_plan_approval` still fires
> (`ctrl+g to edit in …`). The tool-permission dialog's footer changed too, to
> `tab to amend · ctrl+x r to report unwanted prompt · esc to cancel` on the
> options amend applies to, and `ctrl+x r to report unwanted prompt · esc to
> cancel` on the "Yes, and …" options and while amend text is typed. The old
> `claude_help_bar` matched neither, and 2.1.348 also draws a blank row between
> the options and the footer, which pushes the `Do you want to proceed?` header
> out of the 6-line window at every geometry taller than about 10 rows. A
> blocked dialog therefore read as idle. `claude_help_bar` now has a second arm
> for these two footers: the whole footer line, required to be the last
> non-blank row, because a live dialog replaces the composer. Captures of every
> option state at four geometries are in `tests/review_loop_fixtures.py`
> (`CLAUDE_2348_*`).
> - The Write and Edit dialogs ask `Do you want to create <file>?` and `Do you
>   want to make this edit to <file>?`, so the footer is the only pattern that
>   detects them, and all three dialogs report `claude_help_bar`. With the same
>   kind on both sides, the kind-change check cannot see Bash -> Write progress.
>   Unless the new output scrolls into history, only the review loop's block
>   boundary can tell it from cursor movement, so the boundary
>   (`agent_prompt_patterns.CLAUDE_PERMISSION_HEADER_RE`) lists all three headers.
> - The header can cross the window edge while the user types amend text (the
>   wrap adds a row), which flips the reported kind between `claude_proceed` and
>   `claude_help_bar`. `review_loop.SAME_DIALOG_KINDS` treats the two as one
>   dialog for the kind-change check, so the flip is not read as agent work.

Then add a unit test in
[`tests/test_prompt_detection.py`](../../tests/test_prompt_detection.py)
asserting that a representative captured pane snippet sets
`awaiting_input is True` and `awaiting_input_kind == "<your_name>"`.

### Three rules for the regex itself

These are the lessons from patterns that shipped and did not work (t1420,
t1474). Each one costs a line to follow and a release to discover.

- **Bottom-anchor it.** Matching runs against the last
  `_PROMPT_DETECTION_TAIL_LINES` (6) lines of the stripped capture, so anchor
  on text that renders at the very *bottom* of the dialog — the footer, or the
  option labels — never on the question line. A question rendered above an
  option list normally falls outside the window. `claude_proceed` is the worked
  example: its wording (`Do you want to proceed?`) is live and correct, it is
  the permission dialog's default question, and it still almost never fires,
  because it renders above the options and the bottom-anchored
  `claude_help_bar` matches those dialogs first.

  **"The bottom" is the dialog's bottom — and a pre-TUI screen puts that
  mid-pane.** Inline boot screens drawn before the agent's TUI starts render
  *top-aligned*, with blank rows filling the rest of the pane, so the shared
  window is entirely blank however well the pattern is anchored. Measured for
  Codex's startup update prompt (t1522: hint at row -15 / -21 / -41 at
  80x24 / 120x30 / 120x50) and for Claude's trust screen (t1540). For such a
  screen set `skip_trailing_blank_rows=True` on the pattern: it is then matched
  against the last 6 rows *after* trailing blank rows are dropped. Keep it
  **per pattern** — trimming the shared window for everyone was measured to
  break Claude's kind-by-pane-height contract, because its dialogs carry
  trailing blank rows too (10 pinned tests). A fixture captured from such a
  screen must keep its blank rows, or a test passes on geometry production
  never sees. `codex_update_prompt` is the worked example;
  `claude_trust_folder`'s geometry half is the next candidate (its wording half
  is a separate defect).

- **Require the anchor to hold its whole line whenever the dialog's own rows are
  editable.** `claude_proceed` is the worked example here too. Claude's
  permission dialog amends option 1 in place (`Tab`), so a *substring* anchor let
  a user typing that phrase put a second copy of it inside the window while the
  real header stayed outside it — flipping the reported kind mid-dialog, which
  makes `review_loop.classify_followed_change` return `WORK` on its
  `prev_kind != curr_kind` short-circuit and fire a spurious auto-recheck round.
  The pattern is whole-line anchored since t1557, and its literal is **shared
  with** the review loop's block boundary, `CLAUDE_PERMISSION_HEADER_RE`, which
  also lists the Write and Edit headers: block location and kind selection are
  different roles reading the same line of the same dialog, and they drifted
  once already. `test_boundary_and_prompt_pattern_share_one_literal` in
  `tests/test_review_loop.py` guards the shared literal and its framing.
  Note what whole-line anchoring does **not** buy: it rejects prose that puts
  anything else on the line, but a line holding only the question is
  indistinguishable from the real header — at ≤9 rows the header *is* exactly
  such a line — so rule 3 below still applies in full. Both that limit and the
  wrapped-amend one are recorded at the pattern and pinned by
  `_check_claude_proceed_requires_a_whole_line`.

- **Anchor on dialog structure, not on a quotable phrase.** Panes display
  plans, docs and test files, so any pattern that is a single phrase eventually
  fires on text *about* the dialog instead of the dialog. Prefer a line anchor
  plus a second element that only ever co-occurs in the real widget —
  `claude_trust_folder` requires the confirm *and* cancel labels on adjacent
  lines, each holding nothing else — and ship a negative control for every way
  prose could reproduce the anchor: quoted inline, blockquoted, bulleted,
  numbered, and both labels present but not in option geometry.

- **A verbatim reproduction is indistinguishable, so do not write one.**
  Whatever the matcher, a doc or fixture that reproduces a dialog *with its
  exact line geometry* is that dialog as far as the captured text is concerned,
  and will be flagged when displayed in a pane. This is irreducible, not a bug
  to fix. Describe dialog labels inline in prose (as this page does); never
  paste an option block into this document, a task, or a plan.

### What the capture actually contains

The refresh tick captures with `capture-pane -p -e`, which re-emits **SGR
colour runs and OSC 8 hyperlinks**. `strip_ansi`
([`lib/ansi_strip.py`](../../.aitask-scripts/lib/ansi_strip.py))
removes both, and everything that matches on pane text goes through it —
including `compare_value`, which is why a hyperlink whose target changes
between ticks used to keep a pane out of idle forever. A pattern written
against raw capture bytes rather than stripped text will not match.

### Visible-glyph animation: the Codex composer starfield

`strip_ansi` absorbs *colour* animation — which is why Codex's pulsing spinner
colour needed nothing more than the `stripped` compare mode (t715). It cannot
absorb an animation that draws **visible characters**, and Codex has one: the
composer "starfield" (`codex-rs/tui/src/bottom_pane/chat_composer/sparkle.rs`).
Braille dots (U+2800–U+28FF) twinkle on the blank cells around and *inside* the
idle composer line (`›⠁Ask Codex to do anything⡀`) and move every 150 ms. On a
pane showing it, the idle timer resets on every tick, so the pane never reads
idle. The review loop's shadow readiness also flaps and never sees two
identical raw tails, so the `L` recheck never fires (t1797). On codex-cli 0.154
it draws for as long as the composer stays idle; 0.160 stops it after a 15 s
`IDLE_TIMEOUT`, which still keeps a fresh pane busy for those 15 s.

Upstream renders it only when all of these hold: `tui.animations` (the master
switch) and the starfield effect are on (both default on), the session model
matches `\bastra\b` (e.g. `gpt-6-astra`), the terminal is truecolor, and the
terminal's default colours are known. The starfield effect is
`tui.effects.starfield` on 0.160, and `tui.whimsy` on 0.154, which 0.160 keeps as
an alias. So whether a given Codex pane animates depends on its model, not on
the framework.

**The sanctioned answer is launch-side, and it switches off only the
starfield.** Every framework Codex launch passes
`-c tui.animations=true -c tui.whimsy=false -c tui.effects.starfield=false`
(`CODEX_TUI_OVERRIDES` in `lib/agent_string.sh`, expanded by both
`aitask_codeagent.sh` and `aitask_skillrun.sh`), including `codex resume <sid>`.
A `-c` override outranks every config file, so framework-spawned panes (skills,
shadows, restores) never draw the starfield. Both starfield keys are passed
because each build honours only one for certain: 0.154 silently ignores
`tui.effects.*`, and the `whimsy` alias may disappear upstream.

`ait setup` also adds `[tui] whimsy = false` and `[tui.effects] starfield =
false` to the project's `.codex/config.toml`. Each is a **default added when
absent**: `merge_codex_settings` keeps an explicit project value. The two keys
are two spellings of one preference (0.160 lets the canonical key win when both
are set), so when the project already states it in either spelling, the merge
fills the missing spelling with **that** value, never with the seed's `false`.
Otherwise adding `effects.starfield = false` beside a project's
`whimsy = true` would silently cancel the opt-in on 0.160. That covers Codex
sessions started by hand in a trusted project.

Measured live under identical terminal conditions (a private tmux server with
a known `window-style` fg/bg, truecolor, `gpt-6-astra`):
- the control (`-c tui.animations=true` alone) drew 44–54 dots per capture on
  both 0.154.0 and 0.160.1 and changed every tick;
- on 0.160.1, `-c tui.effects.starfield=false` and `-c tui.whimsy=false` each
  gave a byte-stable tail with no dots;
- on 0.154.0, only `tui.whimsy=false` did: with `tui.effects.starfield=false`
  the starfield kept drawing;
- launched by hand with no `-c` in this repository, whose `.codex/config.toml`
  carries both starfield keys, 0.154.0 and 0.160.1 each gave the same
  byte-stable tail. Re-enabling the starfield with `-c` over that config brought
  back 44 dots, so the project file is what suppresses it.

#### The status-row tick needs `tui.animations` on

Do **not** answer the starfield with `tui.animations=false`, which is what
t1797 first shipped. `animations` is the master switch over every TUI effect.
With it off, codex-cli 0.160 schedules **no frame** for the
`Working (Ns • esc to interrupt)` row during a normal turn
(`status_indicator_widget.rs`, `impl Renderable for StatusIndicator`), so the
elapsed counter repaints only when something unrelated redraws. A working pane
then reads idle after the 5 s threshold. Measured on 0.160.1 during a
`sleep 20` turn: with `animations=false`, the captured text did not change for
19.9 s. With the post-t1944 overrides it changed every 0.92–1.03 s, and the
same held on 0.154.0 (t1944). The explicit `tui.animations=true` also outranks
the `[tui] animations = false` that t1797 seeded into project configs.

`ait setup` retires that seeded value **once**. If a project's `[tui]` holds
`animations = false` and neither `whimsy` nor `effects` (the pre-t1944 shape),
`merge_codex_settings` drops the key and announces it. The same merge adds the
starfield keys, so the rule can never match again: an `animations = false`
added afterwards is a deliberate project choice and is kept. Each marker counts
on its own: `whimsy`, or any `[tui.effects]` table (e.g. only `welcome`).
Nothing is retired unless the merge actually installs a marker (the project's
seed copy carries `whimsy` or `effects`) and that seed copy no longer carries
the old value; otherwise a re-added value would be removed again on every run.

One residual case no override fixes: an OS reduced-motion preference (read once
at launch by Codex's `system_motion`, via the desktop portal on Linux)
suppresses everything gated on `tui.animations`. On such a host the counter is
irregular again.

The same array also carries `-c tui.alternate_screen=never`, so every
framework-launched Codex pane runs **inline** (`alternate_on=0`) and keeps tmux
scrollback, as Claude Code does. The followed-pane signals treat it like any
inline pane:
- prompt detection matches only the bottom `_PROMPT_DETECTION_TAIL_LINES` rows,
  so a dismissed dialog left in history does not read as awaiting input;
- `history_size` growth reads as WORK in `classify_followed_change`.

- **Do not** strip Braille globally from the compare value. Braille is a common
  *working* spinner for ordinary CLI tools (`⠋⠙⠹…`), so in a non-agent pane, or
  for any future agent that spins with it, stripping it would read real activity
  as idle.
- Codex ignores unknown `-c tui.*` keys (0.154.0 accepted `tui.effects.*` without
  error and without effect), so a future rename of both starfield keys would
  silently bring the starfield back. A Codex-scoped detector-side defense for
  that case, and for Codex panes the framework did not launch, is t1797's
  risk-mitigation follow-up `codex_braille_detector_defense`.

## What NOT to do

- **Do not** strip the subagent activity dot (`●` U+25CF ↔ U+0020 SPACE) in
  the `stripped` compare mode. The dot toggle is a real Unicode character
  change and can also mean a subagent is genuinely working — stripping it
  would mis-classify active subagents as idle. The positive
  `awaiting_input` layer exists *because* we deliberately do not strip the
  dot.
- **Do not** assume this file is the only place per-agent pane text is
  matched. It owns **followed**-pane dialog detection. The minimonitor
  auto-recheck loop matches the **shadow** pane's *composer* (is the input line
  empty?) and *working indicator* in
  [`monitor/review_loop.py`](../../.aitask-scripts/monitor/review_loop.py),
  which imports `PROMPT_PATTERNS_BY_AGENT` from here and uses it as its
  negative half. So adding an agent's dialog pattern here strengthens the
  review loop too, but a *composer* pattern belongs there — see
  [`shadow_agent.md`](shadow_agent.md) → "Where the shadow's own patterns live".
  Two asymmetries make "strengthens both" less than automatic, and both are
  live today:
  - **The two consumers read different amounts of text.** Detection here
    matches only the last `_PROMPT_DETECTION_TAIL_LINES` (6) lines; the review
    loop's negative half scans the **whole** captured tail. A marker that
    renders above that 6-line window — `opencode_palette`, whose overlay sits
    above the composer — serves the review loop and leaves `awaiting_input`
    unchanged. State which consumer a new pattern is for, and do not assume the
    other gained coverage.
  - **Composer *shape* is structurally per-agent**, not just per-wording: a
    prompt-glyph line (Claude, Codex) versus a `┃`-gutter box (OpenCode). That
    is why the shapes live in `review_loop.py` rather than being folded into
    this file's flat pattern list.
- **Do not** move prompt patterns into `aitasks/metadata/project_config.yaml`
  or any other user-configurable surface. These patterns are framework
  constants, same category as `TUI_NAMES` and `DEFAULT_AGENT_PREFIXES` in
  `.aitask-scripts/monitor/`. They are edited in-place when a new agent's
  prompt wording shows up; users do not need to know they exist.
- **Do not** apply prompt matching to TUI / OTHER panes. Matching is gated
  on `pane.category == PaneCategory.AGENT` inside `_finalize_capture` —
  preserve this gate when extending the logic.

## How matching is invoked

`TmuxMonitor.__init__` accepts an optional `prompt_patterns:
list[PromptPattern]` kwarg, defaulting to `all_patterns()` (the flattened
per-agent registry). Tests can inject `prompt_patterns=[]` to disable
matching, or a custom list to exercise specific regexes.

Inside `_finalize_capture`:

1. Existing idle-detection logic runs unchanged.
2. If the pane is an AGENT pane and `self.prompt_patterns` is non-empty,
   the ANSI-stripped pane text is searched against each pattern in order.
3. The first match wins — `snap.awaiting_input = True` and
   `snap.awaiting_input_kind = pattern.name`.

### Matching is scoped to the pane's own agent (t1467)

Step 2 above searches `scope_patterns(self.prompt_patterns, agent)`, not the
whole flat list. `scope_patterns` is **subtractive**: it removes only patterns
that provably belong to a *different* agent. Three consequences, each
deliberate:

* an unrecognised agent removes nothing, so behaviour is exactly the pre-t1467
  flat list — no working detection is ever lost;
* a caller-supplied pattern whose name is in no registry group survives;
* `prompt_patterns=[]` still disables matching entirely, because the filter runs
  over the **supplied list**, never over the module dict.

`agent` comes from `lib/agent_keys.agent_key_from_pane(pane.current_command,
pane.pane_pid)` — the canonical mapper, shared with `lib/workflow_phase.py`
(which re-exports it) so the two cannot drift. It lives in `lib/` because the
dependency runs one way, `monitor/` → `lib/`, and `workflow_phase.py` must stay
runnable as a standalone CLI. `tests/test_workflow_phase_standalone.sh` pins
both properties.

#### `pane_current_command` is not authoritative — resolution is a ladder

Measured 2026-08-13 on a live session:

| launcher shape | example | `pane_current_command` | resolves? |
|---|---|---|---|
| native binary | Claude Code, OpenCode | `claude`, `opencode` | rung 1 |
| node wrapper spawning the real binary | Codex (npm install) | `node` | rung 2 |
| companion TUI in an `agent-*` window | minimonitor | `python` | neither |

So `agent_key_from_pane` tries the pane's own command, then **one level** of
child processes (`pgrep -P` + `ps -o comm=`, the pair that works on both Linux
and BSD). One level only: a real Codex already runs `codex-code-mode-host` at
depth 2, so a deeper walk would resolve a pane to whatever it happened to spawn.
Ambiguity (children resolving to different agents) and every failure path return
`""`, which is the pre-t1467 answer. The result is cached per
`(pane_pid, current_command)` — this sits on the per-tick refresh path.

`""` means **"could not resolve"**, never "not an agent". Because the fallback
is common rather than exceptional, the result carries its own provenance:
`PaneSnapshot.agent_key` / `.scoped`, forwarded to the phase signal
(`PhaseSignal.resolution`) and to the applink `pane_status` frame
(`awaiting_input_scoped`, `agent_key` — additive optional fields, no protocol
`v` bump). Consumers read those instead of re-deriving the agent, so the value
that scoped the match is the value everyone downstream sees.

The durable fix is an engine-owned `@aitask_agent` pane option stamped at launch;
until it exists, nothing may treat `current_command` as identity.


### A second consumer: the sync sweep's holder probe

`lib/pane_state_probe.py` classifies ONE pane in a single shot for the sync
sweep (`aitask_sync.sh`). A deferral record names the holding session's pane and
whether it is parked on a prompt, and `--require-waiting` commits a holder's
files on its behalf only while that pane answers `waiting_<kind>`. The probe
calls `monitor_core._classify_one` with `agent_key_from_pane(...)`, the call
shape `_classify_batch` uses, so it answers what minimonitor shows: **editing a
pattern here also changes that commit gate.** Its answer embeds the pattern
`name`, so a name must stay inside `[a-z0-9_]+`; a name outside it makes the probe
answer `""` (not waiting) rather than emit a state the wire parser would reject.

## UI rendering

The state→colour mapping is defined **once**, in
[`monitor_shared.py`](../../.aitask-scripts/monitor/monitor_shared.py):
`_state_color(snap, completion="")`, wrapped by `format_state_dot` (the
agent's own `●`), `format_shadow_glyph` (a bound shadow's `◆`) and
`format_pane_status` (the text badge).

`format_pane_status` returns:

- `[magenta]ASKED? <s>s[/]` when `awaiting_input` is set with kind
  `codex_question_unassociated` (`is_maybe_awaiting`): a candidate pane, not a
  verdict. Its dot is hollow (`○`), the session bars count it under
  `N asked?` and never under `awaiting`, and auto-switch prefers a `PROMPT`
  pane over it.
- `[bold magenta]PROMPT <s>s[/]` when `awaiting_input` is set otherwise.
- `[bold #1e90ff]DONE <s>s[/]` when the pane's completion is done and it is
  not awaiting. A **hex literal, not a colour name**: Textual's markup parser knows
  CSS colour names only, and an unknown name fails silently — the span keeps the
  unresolved string (so no span-level assertion can see it) while the compositor
  paints the default foreground and drops the `bold`. `#1e90ff` is CSS
  `dodgerblue`; plain CSS `blue` would be `#000080`, only a 1.1:1 contrast ratio
  against the `#1a1a1a` card background and effectively invisible. The style is
  named once as `monitor_shared.STATE_STYLE_DONE`; its value is ratified and its
  rendering proved composited in `tests/test_markup_colour_contract.py`.
- `[bold #9c5b13]ARCH <s>s[/]` when the completion is archived and it is not
  awaiting. The umber is `STATE_COLOUR_ARCHIVED`, shared with the POSTIMPL
  phase mark (`PHASE_COLOUR_POSTIMPL`); blue belongs to DONE alone.
- `[yellow]IDLE <s>s[/]` when `is_idle` is set and none of the above.
- `[green]Active[/]` otherwise.

`completion` is an **explicit parameter**, never inferred inside the helper: a
shadow pane has no task of its own, so inferring it would make
`format_shadow_glyph` colour shadows by their followed agent's task state.
`format_shadow_glyph` is deliberately single-argument and can never render in
the completed colour.

Consumers of these signals:

- `monitor_shared.py` — kill-confirmation dialog status line.
- `monitor_app.py` — agent card, the SessionBar awaiting/done/archived/idle
  counts, the
  `CODE AGENTS` header legend, and `_maybe_auto_switch`.
- `minimonitor_app.py` — compact agent line and the one-line summary bar. The
  docked followed-agent panel (`_own_agent_identity_text`) is static by design
  and shows **no** status, including DONE / ARCH.
- `status_server.py` — the stream frame's `completed` member is the pane ids
  whose completion is **done** only; archived panes are not on the wire.
- `applink/pusher.py` — the `pane_status` push carries `idle_seconds`,
  `is_idle`, `awaiting_input`, `awaiting_input_kind` plus the optional
  `title` / `status` fields for the mobile client. `awaiting_input_kind` is an
  **open** string on the wire: adding a pattern adds a value, which needs no
  protocol `v` bump (`aidocs/applink/protocol.md` "Versioning" — clients ignore
  what they don't recognise). *Renaming or removing* one is the breaking edit,
  because a client keying off a specific value silently stops matching.
- `applink/router.py` — the `not_idle` restart gate reads `is_idle` only.

The summary bars partition agents on the same ladder the badges use, so each
agent lands in **at most one** bucket: `done` and `archived` exclude awaiting
panes and `idle` excludes all three. The auto-switch path in
`monitor_app._maybe_auto_switch` prefers awaiting panes, done and archived
ones included, and skips done and archived panes in its idle branches: a
finished agent is idle forever and would otherwise permanently capture focus.

### Where completion comes from

`TaskInfoCache` (`monitor_core.py`) resolves each agent pane's task and is
**identity-keyed** on `(st_mtime_ns, st_size)` of the task file, so an archive
landing mid-session is picked up on the next tick. `_resolve` sets
`TaskInfo.workflow_done` from the same raw text as the body. Rules that matter
when editing it:

- The identity is sampled **before** the content read in `_resolve`. The archive
  script's rewrites are rename-based, so a read racing a rewrite returns the old
  inode's bytes; an identity sampled afterwards would pin that stale content
  permanently.
- On `OSError` (the file **moved** to `archived/`) it **re-resolves** — unlike
  `GateSummaryCache`, which fails closed to `""`. Failing closed here would
  blank the pane's task title on exactly the tick its task completes.

- **Packed tasks.** With no loose file, `_resolve_packed` asks
  `archive_iter.find_bundled_markdown_by_id`. A packed info has
  `bundled=True`, `task_file_abs=""` and no `file_identity`, so the entry cache
  never serves it; a monitor-local memo keyed on the pre-read identity (or
  absence) of every candidate bundle (`.tar.zst`, its `.tar.gz` twin, legacy
  `old.tar.*`) avoids re-decompressing an unchanged bundle. Only successful
  lookups are memoized; a clean miss is `None`, and any lookup error is the
  unreadable sentinel (never archived), even when a fallback bundle (the
  `.tar.gz` twin, a legacy bundle) produced a hit.
- **`GateSummaryCache` keys on `info.file_identity`**, the identity sampled
  before the body was read, never on a fresh `os.stat`: a fresh stat taken
  after a concurrent write would file the old body's phase under the new
  identity. An info with no identity derives without caching.

Each app computes the completion map once per refresh (`_compute_completion`,
published as `_pane_completion` plus its key set `_completed_pane_ids`) and
that map is the **sole** source of the card badge, the bar counters and the
auto-switch filter — re-deriving completion from a later `get_task_info` call
could make them disagree within a tick.
