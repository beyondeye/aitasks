---
Task: t2405_fix_opencode_two_field_status_row_read_as_dialog.md
Base branch: main
Output branch: main
---

# t2405 — OpenCode two-field status row read as a dialog

## Context

`review_loop._OPENCODE_STATUS_ROW_RE` (`.aitask-scripts/monitor/review_loop.py:634`)
needs three `·`-separated fields (`<mode> · <model> · <effort>`). It was measured on
GPT-5.4 (t1520), which has an effort variant selected. An idle OpenCode box whose
status row has only two fields fails step 4 of `_opencode_box_state`, so it reads as
`SHADOW_DIALOG`. Every sitrep TUI request is then refused with `not_ready:dialog`,
and the shadow readiness and recheck paths are affected the same way.
`_opencode_payload` (line ~1244) uses the same regex, so a typed draft cannot be
proven either.

### Live re-measurement (done in this session, opencode 1.18.34, 120x30, private `tmux -L t2405probe`)

Captures are saved in `/tmp/claude-1000/s/154538260420/scratchpad/t2405/`:

| capture | status row | current verdict | widened verdict |
|---|---|---|---|
| `openai_gpt-6_2-sol.raw` (fresh, idle) | `┃  Build · GPT-6.2 Sol OpenAI` | dialog | ready |
| `openai_gpt-6_2-sol_typed.raw` (fresh, `>t c12`) | same | dialog | busy |
| `openai_gpt-6_2-sol_conv.raw` (after one turn, idle) | same | dialog | ready |
| `openai_gpt-6_2-sol_conv_typed.raw` (after a turn, `>t c12`) | same | dialog | busy |
| `openai_gpt-6_2-sol_ctrlt.raw` (Ctrl+T → variant `low`) | `… OpenAI · low` | ready | ready |
| `openai_gpt-5_4.raw` (fresh, idle) | `… OpenAI · high` | ready | ready |

Finding: the third field is the **selected variant**, not part of the model. Ctrl+T
cycles low → medium → high → xhigh → max → *(none)*. With no variant selected, any
model shows two fields. The transcript near miss on the new model is
`▣  Build · GPT-6.2 Sol · 2.7s`, which has no gutter.

I ran the proposed regex against every OpenCode fixture in `tests/review_loop_fixtures.py`.
All verdicts are unchanged except `OPENCODE_PALETTE_COMPACT_RAW`'s structural half.
It changes from dialog to busy, because the overlay-truncated row `┃  Build · GPT-5.4`
now passes the row rule and the overlay's `Commands … esc` text sits in a content
row. That verdict is still not ready. The full `_opencode_state` stays `dialog`
because the `opencode_palette` pattern matches first.

## Implementation

1. **`.aitask-scripts/monitor/review_loop.py`**: widen the regex to "a mode token,
   then one or more `·`-separated fields, inside the gutter":
   ```python
   _OPENCODE_STATUS_ROW_RE = re.compile("^\\s*┃\\s+\\S+\\s+·\\s+\\S.*$")
   ```
   Rewrite the comment above it:
   - The row is `<mode> · <model> [· <variant>]`. The variant field appears only
     when a variant is selected (Ctrl+T). Cite the measurement: opencode 1.18.34,
     GPT-6.2 Sol with and without a variant, 2026-12-06, t2405.
   - Only the **gutter** now excludes the transcript near miss (`▣  Build · GPT-5.4`,
     `▣  Build · GPT-6.2 Sol · 2.7s`). The second `·` was never a safe
     discriminator, because it is a user-toggled setting.
   - The row only *corroborates* the structural anchor, which is still the `╹▀▀▀`
     border plus the contiguous gutter run.

   No other code change: `_opencode_box_state` and `_opencode_payload` both read
   the constant.

2. **`tests/sitrep_request_fixtures.py`**: add the GPT-6.2 Sol captures verbatim
   (never trimmed), as the module requires.
   - In `FIXTURES`, add `opencode_novariant_fresh_short` and
     `opencode_novariant_conv_short`: `('opencode', 120, 'busy', '>t c12', raw)`.
     Their names keep them in `test_sitrep_request_delivery.GENUINE`, so the
     existing composer-proof loop checks that their payload matches the request.
     `REJECTED` stays at 7.
   - Add a separate `STATUS_ROW_FIXTURES` dict with the same tuple shape for the
     idle captures, which have no composer payload and so do not fit `FIXTURES`:
     `opencode_novariant_fresh_rest`, `opencode_novariant_conv_rest` (state
     `ready`) and `opencode_variant_low_fresh_rest` (state `ready`).
   - Extend the module docstring: these are t2405 captures from 2026-12-06,
     opencode 1.18.34, GPT-6.2 Sol, and "novariant" means no Ctrl+T variant
     selected.

3. **`tests/test_review_loop.py`**: add a new class `OpenCodeTwoFieldStatusRowTests`
   that imports `sitrep_request_fixtures`.
   - Every idle no-variant capture gives `_opencode_state == SHADOW_READY`, and
     `shadow_prompt_ready(raw, "opencode", True) is True`. The variant capture is
     also ready.
   - Both typed no-variant captures give `SHADOW_BUSY`, and
     `composer_payload(raw, "opencode", 120)` returns the request.
   - **Pre-fix control**: `_opencode_box_state` calls `status_re.match`, so it
     takes a **compiled** pattern. Add a module-level constant in the test,
     `_PRE_T2405_STATUS_ROW_RE = re.compile("^\\s*┃\\s+\\S+\\s+·\\s+.+\\s+·\\s+\\S+\\s*$")`,
     which is the exact old expression. Pass it as `status_re=` with
     `plain = rl.strip_ansi(raw)` on each idle no-variant capture and assert
     `SHADOW_DIALOG`. With the shipped rule, assert `SHADOW_READY` on the same
     captures. Together these prove that the fixtures exercise the change and
     that nothing else does. As a premise check, also assert that the old
     compiled rule still accepts the variant capture's three-field row.
   - **Widening controls**:
     - Every non-gutter `·` row in the new conv capture is rejected. This covers
       the real `▣  Build · GPT-6.2 Sol · 2.7s` near miss.
     - Synthetic gutter rows `┃  Build` (no separator) and `┃  Build · ` (empty
       field) are rejected.
     - The real two- and three-field rows are accepted, exactly one per capture.
   - Update the docstrings that the change makes inaccurate:
     - `test_a_near_miss_separator_row_does_not_satisfy_the_status_row_rule`
       ("both the gutter and the second `·` are load-bearing") now reads "the
       gutter is load-bearing".
     - `test_the_palette_is_excluded_at_the_minimum_ready_eligible_geometry`
       reason 2: the truncated status row now passes, and the overlay text in a
       content row makes the structural half return busy, which still refuses.
       Its `assertIsNot(..., True)` still holds.

4. **`aidocs/framework/shadow_agent.md` (~line 920)**: rewrite "overwriting the box
   disrupts the status row too, so the structural half refuses as well" as "the
   overlay's text lands inside the box as non-placeholder content, so the
   structural half refuses as well (busy)".

5. **Live sitrep smoke: repeat the original failure end to end.** This is a
   blocking gate for step 6. It covers paste, Enter and the post-Enter verdict
   together, which the separate idle and typed captures do not.
   - **Scratch environment**: the OpenCode parts of t2199 6a/6b, in
     `aiplans/archived/p2199_port_sitrep_skill_to_codex_and_opencode.md`. Build
     one committed `<scratch>/golden` and never run against it. Each run starts
     from `cp -a golden run-<name>`.
     - Base sample project: use `website/screenshots/sample_project.py`'s base
       builders (`write_project_shell` / `_build_base` / `add_local_origin`).
       Do not apply the `agents` / `settings` stand-in routing.
     - Framework and skill sources, copied from this checkout's working tree:
       - `ait` and `.aitask-scripts/`; the pre-fix copy keeps HEAD's
         `review_loop.py`
       - `.claude/skills/`, the template sources the renderer reads, including
         `aitask-sitrep/SKILL.md.j2`
       - `.opencode/skills/`, `.opencode/commands/` and
         `.opencode/instructions.md`
     - Project config, from the seeds rather than the checkout's dirty copies:
       `opencode.json` ← `seed/opencode_config.seed.json`.
     - Agent metadata, which the base builder does not write. Copy these into
       `aitasks/metadata/`, unmodified so there is no stand-in routing:
       - `seed/models_opencode.json`
       - `seed/codeagent_config.json`
       - `seed/profiles/`
     - Commit the scratch project so it is a clean repository.
     - **Preflight, in each run copy, before any keypress.** Record each check
       as pass or fail. A failure stops the smoke and is reported as failed,
       never as "not exercised".
       - `./ait codeagent --agent-string opencode/openai_gpt_6_2_sol --dry-run invoke sitrep`
         resolves `openai/gpt-6.2-sol`, and its binary resolves (`command -v`)
         to the real `opencode`.
       - `./.aitask-scripts/aitask_skill_resolve_profile.sh sitrep` names a
         profile that exists under `aitasks/metadata/profiles/`.
       - `./.aitask-scripts/aitask_skill_render.sh aitask-sitrep --profile <p> --agent opencode`
         succeeds and the rendered variant exists. List any global
         `~/.config/opencode/{skills,command,commands}` `aitask-*` entries that
         could shadow it.
       - `opencode.json` carries the allow entries for the sitrep helpers
         (grep).
     - Always set `AITASKS_TMUX_SOCKET=t2405`. With it unset, the gateway spawns
       on the live `-L ait` server. Kill only `-L t2405` afterwards.
   - **Pre-fix live control, run before step 1**: in copy `run-prefix` with the
     current `review_loop.py`, run
     `ait sitrep open --agent-string opencode/openai_gpt_6_2_sol`. Wait for the
     greeting with the agent idle and the status row in two fields (no variant).
     Press `n` in the sitrep TUI and confirm it is refused with
     `not_ready:dialog`, reproducing t2199's 6e.
   - **Post-fix run**: in a fresh copy `run-fix`, after steps 1–4, with the
     patched `.aitask-scripts/`, repeat the same sequence. Pass requires all of:
     - the TUI reports "Sent to the sitrep agent";
     - the agent pane's transcript shows exactly **one** user `>n` message, with
       no duplicate and no leftover text in the composer;
     - the agent answers it (ranked entries);
     - the composer is empty and idle again after the turn.
     Record the pane excerpts and the TUI result in the plan's Final
     Implementation Notes as durable evidence.
   - If the post-fix run fails, **stop and ask** before touching the docs. The
     workaround stays until delivery is verified.

6. **Docs**, only after step 5 passes: remove the workaround sentences that
   t2199 added, now that they are untrue. This follows the current-state-only
   rule.
   - `website/content/docs/tuis/sitrep/reference.md` ~440–444: remove the "On
     OpenCode, a request can be refused with `not_ready:dialog` …" paragraph.
   - `website/content/docs/tuis/sitrep/how-to.md:89`: remove the trailing "On
     OpenCode, when the panel says …" sentence.
   - `website/content/docs/workflows/sitrep.md:26`: remove the "On OpenCode, a
     request key can be refused …" sentence.
   - Then run `cd website && python3 check_links.py --build`.

## Verification

- `python3 -m pytest tests/test_review_loop.py tests/test_sitrep_request_delivery.py tests/test_shadow_recheck_composer.py tests/test_submit_labels_pinned.py tests/test_agent_submit.py -q`.
  Use the venv python if pytest is missing, or run them through
  `bash tests/run_all_python_tests.sh --test-dir`.
- Run the full Python suite, `bash tests/run_all_python_tests.sh`, and read only
  the last verdict line.
- Check the pre-fix control: in a scratch copy (never the shared worktree),
  restore the old regex in `review_loop.py` and run the new test class. The
  ready/busy assertions must fail, and the compiled-old-rule control must still
  pass.
- Run the live sitrep smoke (step 5): the pre-fix run is refused
  `not_ready:dialog`, and the post-fix run is sent and received exactly once.
- `cd website && python3 check_links.py --build`.
- Step 9 (Post-Implementation) archives the task. Current-branch mode, so there
  is no merge.

## Risk

### Code-health risk: low
- Widening the status-row rule weakens one corroborator of the structural
  `ready`. The second `·` no longer helps exclude near misses, and only the
  gutter does. Every existing OpenCode fixture keeps its verdict, except that the
  compact palette's structural half changes from dialog to busy, which is still
  not ready. · severity: low · → mitigation: none needed; the plan's own
  widening controls and the pre-fix control (step 3) pin it.

### Goal-achievement risk: low
None identified. The fix was measured live on the reported model, both with and
without a variant, and both after a turn and on a fresh session.
