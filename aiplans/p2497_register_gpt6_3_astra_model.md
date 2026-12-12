---
Task: t2497_register_gpt6_3_astra_model.md
Base branch: main
Output branch: main
---

# t2497: Register GPT-6.3 Astra (Codex)

## Context

OpenAI released GPT-6.3 Astra. codex-cli 0.177.1's `~/.codex/models_cache.json` (re-checked
2026-12-12) lists `gpt-6.3-astra` ("Our most capable and intuitive model.") and now calls
`gpt-6.2-astra` "Previous generation …". The model must be registered in the Codex registry, and
the edge `gpt6_2_astra → gpt6_3_astra` must be recorded so `ait upgrade` offers it to projects
still on the older model.

Decisions made during planning:
- **Codex only.** `opencode models` now lists `openai/gpt-6.3-astra`, `openai/gpt-6.3-astra-fast`
  and `opencode/gpt-6.3-astra`. But `aitask_opencode_models.sh` is broken on opencode v2.5.1: it runs
  `opencode models --verbose` (line 89), and that flag no longer exists ("Unrecognized flag:
  --verbose"). The user chose to keep t2497 Codex-only and to **create a follow-up task** that fixes
  the refresh script and then registers the OpenCode 6.3 Astra variants and their edges.
- **Keep the existing chain.** `lib/model_supersession.py` (`resolve_chain`, doc at lines 20-27)
  follows a chain to its furthest registered, non-unavailable node. So `gpt6_astra → gpt6_2_astra`
  stays as it is, and the new `gpt6_2_astra → gpt6_3_astra` extends it. `gpt6_astra` users are
  then offered `gpt6_3_astra` automatically. The file already holds chains of this shape
  (`gpt5_2 → gpt5_4 → gpt5_5 → …`).
- **No note tweak** to `gpt6_2_astra`. Its "Frontier-intelligence GPT-6.2 model …, successor to
  GPT-6 Astra" wording is accurate for a predecessor.
- **No default promotion.** No op default in `seed/codeagent_config.json` or
  `aitasks/metadata/codeagent_config.json` uses an Astra model (grep confirmed), so the seed
  invariant holds and nothing in the docs or tests changes. Outside the registries, no file names
  `gpt6_2_astra` except tests that use it as fixture data.

Work happens on the current branch (`main`). The worktree holds unrelated changes from other
sessions (`.codex/config.toml`, `CLAUDE.md`, `.mark`), so every commit names its paths explicitly.

## Implementation steps

All writes go through `.aitask-scripts/aitask_add_model.sh`. No JSON is edited by hand.

1. **Add the model.** Dry run already confirmed: it appends one entry after `gpt6_2_astra` in
   `seed/models_codex.json` and in `aitasks/metadata/models_codex.json`.
   ```bash
   ./.aitask-scripts/aitask_add_model.sh add-json --agent codex --name gpt6_3_astra \
     --cli-id gpt-6.3-astra \
     --notes "Frontier-intelligence GPT-6.3 model for the most demanding work, successor to GPT-6.2 Astra"
   ```
2. **Record the supersession.** Before step 1, the dry run correctly reported
   `BLOCKED:unregistered:codex/gpt6_3_astra`. Re-run the dry run after step 1, then for real:
   ```bash
   ./.aitask-scripts/aitask_add_model.sh record-supersession --agent codex --old gpt6_2_astra --new gpt6_3_astra --dry-run
   ./.aitask-scripts/aitask_add_model.sh record-supersession --agent codex --old gpt6_2_astra --new gpt6_3_astra
   ```
   Expect `RECORDED:codex/gpt6_2_astra->codex/gpt6_3_astra`. The writer is
   `.aitask-scripts/lib/model_supersessions.json`.
3. **Starfield suppression check: a matched pair with a control (live, not billed: no prompt is sent).**
   `CODEX_TUI_OVERRIDES` in `.aitask-scripts/lib/agent_string.sh:78` passes
   `-c tui.effects.starfield=false` (plus `animations`/`whimsy`/`alternate_screen`) to every Codex
   launch. Upstream draws the starfield only when the terminal color gates are met, and (as of 0.160)
   stops it after a 15 s timeout (`tests/review_loop_fixtures.py:157-192`, t1797/t1944). A single
   late capture can therefore read "no dots" even if suppression failed, so this follows the t1944
   capture method instead:
   - Get the exact launch argv from the codeagent dry run for `codex/gpt6_3_astra`.
     **Normal** = that argv unchanged. **Control** = the identical argv with
     `tui.effects.starfield=false` changed to `=true`, and nothing else.
   - One **private** tmux server (`-L t2497_starfield`), two windows of 120x40, with known colors
     (`window-style 'fg=#d0d0d0,bg=#1c1c1c'`), truecolor (`terminal-features ',*:RGB'`,
     `COLORTERM=truecolor`), cwd = repo root (already trusted). Launch both windows **at the same
     instant**.
   - **Feed the monitor live, never by replay.** `_finalize_capture` (`monitor/monitor_core.py:4012`)
     stamps each capture with `time.monotonic()` when it processes it, and idle means
     `now - last_change > idle_threshold`. The effective threshold is 5 s
     (`aitasks/metadata/project_config.yaml` `monitor.idle_threshold_seconds`, also the
     `TmuxMonitor` default). One Python driver (`-I`, `.aitask-scripts` on `sys.path`) therefore does
     the capture loop itself: one `TmuxMonitor(session="aitasks", idle_threshold=<value read from
     project_config.yaml>)`, two fake `TmuxPaneInfo` (category AGENT, command `codex`, built like
     `make_pane()` in `tests/test_idle_compare_modes.py`, ids such as `%t2497n` / `%t2497c`, which can
     never name a real pane on the user's server). Every 0.5 s from launch to about 20 s (past 0.160's
     15 s starfield timeout), it captures both panes with `capture-pane -p -e` on the private socket
     and **immediately** calls `_finalize_capture` on each. Each sample's monotonic time, Braille
     count, `strip_ansi` digest and `is_idle` go to a log in the scratchpad.
   - Verdict, from that log (three parts, each reported separately):
     - **Control valid**: at least one control sample holds Braille (U+2801–U+28FF), and consecutive
       control samples differ after `strip_ansi`. Its *Braille window* runs from its first to its
       last Braille sample. **If the control never draws dots, the whole check is INCONCLUSIVE**:
       report it as such and never claim a pass.
     - **No dots**: no normal sample holds Braille (judged only when the control is valid).
     - **Settles idle**: some normal sample reads `is_idle` at an instant inside the control's
       Braille window, and the control sample at that same instant reads not idle. **If the control's
       Braille window is shorter than the time the normal pane needs to stay unchanged past the
       threshold** (it becomes stable after its first frame, so the earliest possible idle sample is
       about threshold + 0.5 s after that), this part is **INCONCLUSIVE, not failed**. Report the
       measured window length.
     - **Both panes at the composer (a precondition for the other two parts).** `is_idle` measures
       only whether the screen is stable, so a pane stuck on a static startup screen (sign-in,
       trust-this-directory, update prompt, model-migration notice, error) also reads idle and shows
       no dots. Visually confirm, from the saved frames (`strip_ansi` text), that **both** panes show
       the Codex composer: the input box with its prompt and the status line naming `gpt-6.3-astra`.
       Check the first and last samples of the comparison window and the sample pair the
       "Settles idle" verdict uses. "No dots" counts only normal samples taken while the composer
       was up. **If either pane shows a startup or interruption screen at any of those instants, or
       never reaches the composer, the check is INCONCLUSIVE**, not passed or failed. Report what
       the screen showed. Also save those frames in the scratchpad as evidence for the Final
       Implementation Notes.
   - Kill only the private server this step started.
   - **Fail** (dots in the normal pane while it is confirmed at the composer and the control is valid, an override key rejected, or a normal
     pane that still changes after the window closes): **do not widen t2497**. Create a follow-up
     bug task for the override keys on codex-cli 0.177 instead. **Inconclusive** (either part):
     record it in the Final Implementation Notes and tell the user. It never spawns a fix task.
4. **Ground-truth call (one billed call).** `codex exec -m gpt-6.3-astra "Reply with exactly: OK"`
   confirms the model id answers. Do **not** run `tests/test_codex_model_detect.sh`: it is a live
   probe that makes one billed call per registered model.
5. **Create the follow-up task** (`aitask_create.sh --batch`, labels `codeagent,models,opencode`):
   "Fix aitask_opencode_models.sh for opencode v2.5.1 (`models --verbose` removed) and register the
   GPT-6.3 Astra variants." Body: the error text; the three new ids (`openai/gpt-6.3-astra`,
   `openai/gpt-6.3-astra-fast`, `opencode/gpt-6.3-astra`; no `-ultrafast` 6.3 variant is listed yet);
   the within-variant edges to record afterwards (`openai_gpt_6_2_astra → openai_gpt_6_3_astra`,
   `openai_gpt_6_2_astra_fast → openai_gpt_6_3_astra_fast`,
   `opencode_gpt_6_2_astra → opencode_gpt_6_3_astra`); and the t2333 precedent
   (`--sync-seed` full refresh, seed/metadata parity check).

## Verification

- `bash tests/test_add_model.sh`, `bash tests/test_codeagent.sh`, `bash tests/test_install_superseded_models.sh`.
- `bash tests/run_all_python_tests.sh --test-dir <scratch dir>` holding copies (or symlinks) of
  `tests/test_model_supersession.py` and `tests/test_settings_superseded_models.py`. If the module
  imports need the real tests dir, use `python3 -m pytest` on the two files instead. Read only the
  final verdict line, with `pipefail`.
- `./.aitask-scripts/aitask_codeagent.sh --agent-string codex/gpt6_3_astra --dry-run …` resolves
  the cli id `gpt-6.3-astra`.
- Parity: `diff <(jq -r '.models[].name' seed/models_codex.json | sort) <(jq -r '.models[].name' aitasks/metadata/models_codex.json | sort)` is empty.
- `jq . .aitask-scripts/lib/model_supersessions.json` parses.
- **Upgrade-report check (the report `ait upgrade` runs).** `install.sh`'s
  `check_superseded_model_defaults` calls `aitask_model_supersession.py check`, and that report
  offers only the furthest chain target **registered and not unavailable in the project's
  registry**. A `resolve_chain` check alone does not prove the offer appears. So:
  - Disposable project in the scratchpad: `aitasks/metadata/codeagent_config.json` with
    `{"defaults": {"pick": "codex/gpt6_2_astra", "explain": "codex/gpt6_astra"}}` plus a copy of the
    updated `aitasks/metadata/models_codex.json`. Run
    `python3 .aitask-scripts/aitask_model_supersession.py check --root <dir> --porcelain`
    (report mode, which writes nothing). Assert an `OFFER:` naming `codex/gpt6_3_astra` for **both**
    `gpt6_2_astra` and `gpt6_astra`.
  - Negative control: the same project with a registry copy that lacks `gpt6_3_astra`. Expect no
    offer for `gpt6_2_astra`, and `gpt6_astra` offered only `codex/gpt6_2_astra`. That proves the
    first run measured the registry-availability rule and did not pass vacuously.
- `git diff --stat` touches only the three intended files (plus the task/plan data).

## Commits

- Code: `git commit -m "feature: Register GPT-6.3 Astra Codex model (t2497)" -- seed/models_codex.json .aitask-scripts/lib/model_supersessions.json`
- Task data: `./.aitask-scripts/aitask_task_commit.sh -m "ait: Register GPT-6.3 Astra in project metadata (t2497)" aitasks/metadata/models_codex.json`
- Never stage `.codex/config.toml`, `CLAUDE.md` or `.mark`.
- Then Step 9 (Post-Implementation): archival through the shared workflow.

## Risk

### Code-health risk: low
None identified.

### Goal-achievement risk: low
None identified.
