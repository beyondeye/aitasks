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

## Final Implementation Notes

- **Actual work done:**
  - `review_loop._OPENCODE_STATUS_ROW_RE` now accepts `<mode> · <model> [· <variant>]`
    (`^\s*┃\s+\S+\s+·\s+\S.*$`). The comment records the t2405 measurement and
    names the gutter as the load-bearing anchor.
  - **Second defect found by the live smoke and fixed in scope, at the user's
    decision.** In the real 159-column sitrep agent pane, OpenCode draws its
    right-hand column (the project path) on the box's own lines, past the
    box's right edge: the box ends at column 115 and the path starts at 119.
    New `_opencode_box_edge()` returns one past the border's last `▀`.
    `_opencode_box_state` (steps 4–5) and `_opencode_payload` read gutter rows
    only up to that edge. **Final form, after the four review rounds below:**
    - `_clip_box_row` cuts at that edge only when every character before it
      is in `_ESTABLISHED_ONE_CELL`; otherwise it leaves the row uncut.
    - A non-blank character in the 2-cell right padding makes the row
      untrustworthy.
    - The hint is blanked one space per character.
    - `display_width` (now delegated to by `agent_submit`) is an estimate only.
    - The aidocs page `framework/sitrep.md` and the replay generator
      `tests/sitrep_composer_replay.py` were added.
  - Fixtures in `tests/sitrep_request_fixtures.py`:
    - `FIXTURES` gains `opencode_novariant_{conv,fresh}_short` (120 columns)
      and `opencode_novariant_sitrep_short` (159 columns, the live sitrep pane
      with `>n` pasted).
    - New `STATUS_ROW_FIXTURES` holds the idle composers:
      `opencode_novariant_{conv,fresh,sitrep}_rest` and
      `opencode_variant_low_fresh_rest`.
  - Tests in `tests/test_review_loop.py`:
    - `OpenCodeTwoFieldStatusRowTests`: ready and busy verdicts, payload proof,
      the compiled pre-t2405 rule as a control, one status row per capture, and
      the near-miss and synthetic negatives.
    - `OpenCodeRightHandColumnTests`: a premise that text really lies past the
      edge, the typed draft is provable, an idle box reads ready with the path
      recoloured white, white text inside the edge still reads busy, and the
      edge holds under the compact palette's border overlay.
    - The two docstrings made inaccurate by the change are updated.
  - `aidocs/framework/shadow_agent.md`: the compact palette's structural refusal
    now comes from the overlay text in the box (busy), not from a broken status
    row.
  - Docs: removed the OpenCode `not_ready:dialog` workaround sentences from
    `tuis/sitrep/reference.md`, `tuis/sitrep/how-to.md` and
    `workflows/sitrep.md`. `check_links.py --build` reports SWEEP: PASSED.
- **Deviations from plan:** Added the box-edge clip described above, after the
  first post-fix smoke failed. The user chose "fix it in t2405". Four Step 8
  review rounds then reshaped the clip (see the review-round bullets below).
- **Issues encountered:**
  - The first OpenCode boot in a scratch copy ran an `npm install` into
    `.opencode/` and then sat in config bootstrap. RSS grew to about 23 GB at
    about 175% CPU, with a blank pane, for 3 minutes. I killed the process.
    Seeding `golden/.opencode/node_modules` (gitignored) from that install made
    later boots take about 6 s at under 1 GB. Later runs used a watchdog that
    kills OpenCode above 4 GB. The repo's own `.opencode/` already has its
    modules, so real launches never take this path.
- **Key decisions:**
  - The status-row rule keeps only the gutter as its discriminator. The
    second `·` is a user-toggled setting (the Ctrl+T variant), so it never
    distinguished anything reliably.
  - The box-edge cut discards text only where the reader *establishes* every
    width before the edge: printable ASCII plus OpenCode's own measured glyphs.
    Any other character before the edge leaves the row uncut, and it then
    fails closed (no match, or reads busy). Per-character width tables were
    rejected after they failed three review rounds against tmux 3.8.
  - The placeholder hint is blanked one space per character, which keeps
    string indices aligned, so no width estimate is involved.
  - Regression captures are laid out by tmux itself
    (`tests/sitrep_composer_replay.py`). This way the tests check the reader
    against tmux and not against the reader's own width function.
- **Documentation review:** five pages; SET:current, OPEN_FINDINGS:0, scope
  presented and unchanged at commit.
  - `website/content/docs/tuis/sitrep/how-to.md`, `tuis/sitrep/reference.md`
    and `workflows/sitrep.md`: level=ok, prose=ok, reader=not-run (not
    beginner), claims=ok (basis `review_loop.py`). These are pure deletions of
    the OpenCode `not_ready:dialog` workaround sentences, which the fix made
    untrue.
  - `aidocs/framework/shadow_agent.md`: level=findings:1, prose=ok,
    reader=not-run (untagged), claims=ok (palette structural half re-verified:
    busy; full verdict dialog).
  - `aidocs/framework/sitrep.md`: level=findings:1, prose=ok, reader=not-run
    (untagged), claims=ok (basis `review_loop.py` and
    `tests/sitrep_composer_replay.py`). It gains the OpenCode box-edge
    paragraph.
  - Unresolved, both aidocs pages: "no `depth` field". Left as is: it is
    pre-existing, and aidocs design docs sit outside the site's reader-level
    model.
  - No page was deleted or renamed.
- **Upstream defects identified:**
  - `.aitask-scripts/monitor/agent_submit.py:151,156` — `payload_matches`
    justifies a multi-row display wrap with `display_width`, which is only an
    estimate for neighbour-dependent sequences (VS16, ZWJ, flags, skin tones,
    U+FFA0/U+3164 on other tmux builds). A wrong width can accept an
    unjustified break, so a typed newline is read as a wrap. It discards no
    text, but it is the same width-trust class t2405 closed for the box edge.
    The fix would make a break check fail closed when the row or the moved
    piece is not `review_loop.width_certain`.
- **Live evidence:** opencode 1.18.34, openai/gpt-6.2-sol, no variant, private
  `tmux -L t2405`, `AITASKS_TMUX_SOCKET=t2405`. Scratch sample project built
  from `sample_project.py` base builders plus the OpenCode assets, seeds and
  profiles, with a fresh `cp -a golden` per run. Preflight passed in every
  copy: dry-run resolves `opencode --model openai/gpt-6.2-sol`, profile
  `default` exists, render OK, no global `aitask-*` OpenCode skills, sitrep
  helper allow entries present.

  | run | `review_loop.py` | TUI after `n` | agent |
  |---|---|---|---|
  | run-prefix | HEAD | `Not sent: the agent is waiting for an answer to a dialog` / `result: refused:not_ready:dialog` | idle, `┃  Build · GPT-6.2 Sol OpenAI`, nothing typed |
  | run-fix | regex only | `Could not verify what happened` / `result: unknown` / `detail: composer_unprovable` | `>n` left typed, not submitted |
  | run-fix2 | regex + edge clip | `Sent to the sitrep agent: >n` | session export (`opencode export`): exactly 2 user messages, the launch prompt and `>n`; the agent answered with pick advice and returned to an empty, idle composer |

- **Pre-fix controls:** run in a scratch copy, never the shared worktree.
  - With HEAD's regex, the `OpenCodeTwoFieldStatusRowTests` fix-dependent tests
    fail, the compiled-old-rule control and the near-miss test pass, and
    `test_every_genuine_capture_matches_its_request` fails.
  - With the regex fix but no clip, `test_the_typed_draft_is_provable`,
    `test_an_idle_box_is_ready_whatever_colour_the_column_is`, the
    sitrep-short payload test and the genuine-capture loop fail. The premise,
    inside-edge and palette-edge controls pass.
  - With the reviewed index clip (see the review round below), the delivery
    suffix test fails (the run returns `submitted`), the delivery exact-request
    test fails on its `LONG` subtest (`typed_not_submitted`), and the padding
    test fails. The premise test, the `_clip_cells` unit test and every earlier
    test pass.
- **Review round (Step 8, user concern, CONFIRMED, blocking).**
  - **The defect.** The first clip sliced each captured row by string index
    (`row[:edge]`), with `edge` taken as a column. A combining mark is a code
    point that takes no cell, so on such a row the index cut lands left of the
    edge:
    - A visible suffix typed after the request was cut off. The shortened draft
      matched the request and the Enter went out.
    - An unmodified request longer than the cut was refused.
  - **Reproduced** through `deliver_sitrep_request` on a derived capture: the
    real 159-column composer with only its text row rewritten.
  - **Fix**, in `review_loop.py`:
    - `display_width` and `_cell_width` count wide characters as 2 cells and
      combining marks as 0. This is now the one width rule:
      `agent_submit.display_width` delegates to it, so a row and its wrap check
      are measured alike.
    - `_clip_cells(text, cols)` cuts at a cell count. A combining mark stays
      with its base character, and a wide character straddling the cut is
      dropped whole.
    - `_opencode_box_edge` returns cells.
    - Every clip site uses `_clip_cells`: status row, content rows, the
      hint-blanked row and the payload rows. The hint is blanked by its cell
      width.
  - **Fail-closed guard** in `_opencode_payload`. Text never reaches the box's
    2-cell right padding (measured), so a payload row with anything there is
    unprovable. That happens when tmux drew a character narrower than
    `display_width` counts it, in which case the clip could have cut real text.
    The opposite disagreement (tmux drew it wider) keeps column text in the
    row, and that never matches.
  - **Tests:**
    - `tests/sitrep_request_fixtures.py`: added
      `opencode_sitrep_composer_with(text, cells, min_pad=2)`, documented as a
      derivation, not a capture.
    - `tests/test_sitrep_request_delivery.py`: new
      `OpenCodeBoxEdgeClipDeliveryTests`.
      - The exact combining, longer-combining and wide requests are each
        submitted once.
      - A visible suffix withholds the Enter (`composer_changed`).
      - A premise check confirms the index cut falls inside the text.
    - `OpenCodeRightHandColumnTests`: added `_clip_cells` unit cases and the
      right-padding guard (pad 2 provable, pad 1 or 0 unprovable).
- **Second review round (Step 8, user concern, CONFIRMED, blocking).**
  - **The defect.** `_cell_width` counted U+FE0E (text presentation) as one
    cell, but tmux draws it in zero. The padding guard then inspected the
    row after the clip, so text the clip had already dropped could not
    trigger it. The review's draft was the request, then a space, then a wide
    character; it ends at column 65 of a box ending at 115. The old model put
    the space in the last padding cell and the wide character across the
    edge, so the shortened draft matched and the Enter went out.
  - **Measured** in a private tmux 3.8 server by printing `a<seq>` and reading
    `#{cursor_x}` (script `tmux_widths.sh` in the scratchpad; results below).
    | width in tmux | sequences |
    |---|---|
    | 0 | U+0301, U+FE0E, U+200B, U+200D, U+1160 |
    | 1 | soft hyphen, `☺`, `☺`+U+FE0E, U+0903, private use, unassigned U+0378 |
    | 2 | `☺`+U+FE0F, `❤`+U+FE0F, `🙂`, `🙂`+U+FE0E, a ZWJ family, a flag pair, the `1`+U+FE0F+U+20E3 keycap, a skin tone |
    - VS16 widens the character before it, and a ZWJ family collapses to 2
      cells. No per-character table can place these.
  - **Fix**, in `review_loop.py`:
    - `_cell_width(ch) -> (cells, certain)`:
      - zero cells: Mn, Me and Cf, except the soft hyphen;
      - two cells: East-Asian W/F;
      - one cell: everything else.
      - `certain` is False in two cases. The first is the neighbour-dependent
        code points in `_CONTEXT_WIDTH_RANGES`: VS16, ZWJ, keycap, regional
        indicators, skin tones, conjoining jamo and tags. The second is
        Cc/Cs/Co/Cn and a Mc with a combining class.
    - `width_certain()` reports whether a string's width is certain.
    - `_clip_box_row(row, edge, pad)` replaces `_clip_cells`. Its checks run on
      the WHOLE row:
      - a non-blank character in the last `pad` cells, or straddling the
        edge: None;
      - an uncertain character before the edge: the row is returned uncut,
        so anything past the box stays in it and fails the match;
      - otherwise: the cut row.
    - `_opencode_box_edge` returns None for an uncertain border, which makes
      the state busy and the payload None.
    - The box state reads a row whose clip is None as busy, and a hint span of
      uncertain width as busy. The payload reads None as unprovable.
  - **Tmux-laid-out captures.** `tests/sitrep_composer_replay.py` (new, not
    collected) replays the live 159-column composer through a private tmux
    server with text written at the composer's column by an absolute cursor
    move, so tmux alone lays the text out. It first self-checks the
    unmodified replay against the live capture: the plain text and the gray
    hint-span positions must be equal. Byte equality is not expected, because
    tmux re-emits colour state at line ends.
    - Output: `TMUX_REPLAY_FIXTURES`, 8 cases, appended to
      `tests/sitrep_request_fixtures.py`.
    - Cases: `vs15_space_wide` (the review's case), `vs15_suffix`,
      `vs15_exact`, `combining_long`, `vs16_exact`, `vs16_suffix`,
      `tone_space_wide` and `tone_suffix`.
    - The tone cases replace ZWJ ones: `request_line_error` refuses U+200D,
      so a request can never carry a ZWJ.
  - **Tests:**
    - `test_tmux_laid_out_captures_deliver_exactly_what_was_typed` runs every
      case through `deliver_sitrep_request`.
    - `test_the_tmux_cases_sit_where_a_wrong_model_cuts` is the premise: under
      each wrong model the request ends at the padding and the suffix
      straddles the edge (vs15) or lies wholly past it (tone).
    - In `test_review_loop.py`, `test_the_clip_counts_cells_not_code_points`
      is rewritten and `test_the_clip_never_discards_text_it_cannot_place` is
      new.
  - **Controls**, in scratch copies running the real test files:
    - With the revision reviewed in this round (`review_loop.cellclip.py`):
      `vs15_space_wide` is submitted, `tone_space_wide` is submitted, and
      `vs15_exact` is refused.
    - With the current code but every width certain: `vs15_*` is right and
      `tone_space_wide` is submitted. This isolates the uncertainty rule.
    - The failures that remain are structural (missing helpers, or the
      `width_certain` asserts) and are expected.
  - **Source hygiene.** The edit tool decoded four-digit backslash-u escapes
    into raw characters. They were re-escaped in this task's added lines only;
    the raw characters that were already at HEAD were left alone.
  - **Limit, stated and not widened:** the wrap checks in `payload_matches`
    (shared with Claude and Codex) still use the estimated width for
    neighbour-dependent sequences. They discard no text. A candidate
    follow-up is to make a break check fail closed on uncertain widths.
  - **Docs:** `aidocs/framework/sitrep.md` delivery step 3 gains the
    OpenCode box-edge paragraph (contributor detail). It was doc-reviewed and
    stamped, with one finding (no `depth` field, pre-existing) left as is.
- **Third review round (Step 8, user concerns).**
  - **[high, CONFIRMED, blocking] U+FFA0.** `_cell_width` counted U+FFA0
    (HALFWIDTH HANGUL FILLER, a letter) as one certain cell. tmux 3.8 draws it
    in none.
    - A draft of 51 `a`+U+FFA0 pairs, two spaces and a wide character ends at
      column 66 of a box ending at 115. The round-2 code measured 113, cut the
      suffix off cleanly and submitted. This is reproduced on a tmux-laid-out
      capture.
    - More measurements, tmux 3.8:
      - zero cells: U+3164 (an East-Asian-wide letter), U+2060, U+180E,
        U+034F, U+061C, U+2064 and U+FEFF;
      - two cells: U+115F;
      - one cell: U+00B7, U+2579, U+2503, U+2580, U+2026, U+201C and U+00E9.
  - **Decision: stop extending a per-character table.** It was wrong three
    rounds running. The cut now relies only on widths the reader establishes:
    - `_ESTABLISHED_ONE_CELL` holds printable ASCII plus OpenCode's measured
      glyphs: U+2503 gutter, U+2579 and U+2580 border, U+00B7 status dot, and
      U+2026 placeholder ellipsis.
    - `_clip_box_row` cuts at index `edge` only when every character before
      it is in that set. Otherwise it returns the row uncut. The right-padding
      check still applies.
    - `_opencode_box_edge` is `len(prefix)` for an established border, else
      None.
    - `_cell_width` is now an estimate only (int). It feeds `display_width`
      and the `payload_matches` wrap checks, which discard nothing. The
      measured zero-width letters U+FFA0 and U+3164 were added to it.
  - **Side effect traced and fixed.** The placeholder is now blanked one
    space per character (`[:len(clipped)]`), which keeps string indices, so
    no width is needed. The round-2 rule ("hint of uncertain width → busy")
    would otherwise have read an idle box busy for any placeholder with a
    character outside the set, such as a typographic quote.
    - New test: `test_a_hint_the_clip_cannot_size_still_reads_ready`, with a
      negative control in the typed colour.
    - Control: the allowlist combined with the old hint rule reads that idle
      box busy.
  - **[low, CONFIRMED, follow-up → fixed here] Replay socket isolation.**
    `tests/sitrep_composer_replay.py` now runs its tmux server on
    `-S <mkdtemp>/tmux.sock`. It never pre-kills, it kills only that socket,
    and it removes the directory. Two concurrent runs both exited 0 with
    identical output and left nothing behind.
  - **Fixtures.** `TMUX_REPLAY_FIXTURES` now has 10 cases, adding
    `hfiller_space_wide` (typed) and `hfiller_exact` (submitted), regenerated
    by the repo script.
  - **Tests.**
    - Clip unit tests rewritten for the allowlist:
      - `test_the_clip_cuts_only_rows_whose_widths_it_establishes`;
      - `test_the_clip_never_discards_text_it_cannot_place`, with each
        sequence that broke a table;
      - `test_the_width_estimate_follows_tmux_where_measured`.
    - The premise test now covers all three wrong tables: vs15 (round 1),
      tone (any per-character table) and hfiller (round 2).
  - **Controls**, real test files in scratch copies:
    - Round-2 code: `hfiller_space_wide` is submitted.
    - Round-1 code: `vs15_space_wide`, `tone_space_wide` and
      `hfiller_space_wide` are submitted, and `vs15_exact` is refused.
    - The other failures are structural (helper signatures).
  - **The limit stays as stated.** Non-ASCII text inside the box means the
    row is not cut. On a row that also carries the right-hand column, that
    fails closed, with the payload unprovable or not matching. Exact
    non-ASCII requests still deliver whenever their row has nothing past the
    box, as in all the replay `*_exact` cases.
  - `aidocs/framework/sitrep.md`: the box-edge paragraph was rewritten for
    the allowlist and re-stamped.
- **Fourth review round (Step 8, user concern, low, CONFIRMED, follow-up →
  fixed here).** The replay interpolated its stream path as `cat '<path>'`,
  so a `TMPDIR` containing an apostrophe broke the pane command. It now uses
  `shlex.quote`. A run under `TMPDIR=".../it's tmp"` exits 0, its output is
  byte-identical to a default run, and it equals the committed
  `TMUX_REPLAY_FIXTURES`.
