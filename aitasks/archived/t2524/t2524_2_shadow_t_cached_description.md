---
priority: medium
risk_code_health: medium
risk_goal_achievement: medium
effort: medium
depends: [t2524_1]
issue_type: feature
status: Done
labels: [shadow]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2524
implemented_with: claudecode/opus5_5
created_at: 2026-12-17 09:52
updated_at: 2026-12-21 21:38
completed_at: 2026-12-21 21:38
archival_id: arc_183f4f51d76fad4b
---

## Context

Parent t2524 saves the shadow's `>t` ("the task in plain words") output per
task. Child t2524_1 built the store and helper `aitask_plain_words.sh`
(`inputs`, `save`, `observe`, `show`). This child rewrites the shadow
procedure so that `>t` reads and writes that store, and adds `>tr` (regenerate).

Contract and every rule below are in the parent plan
`aiplans/p2524_cached_plain_words_task_description.md` ("Shared contract" and
"t2524_2"). Read `aidocs/framework/shadow_agent.md` and
`aidocs/framework/plain_words_store.md` (written by t2524_1) first.

**One procedure for every shadow agent.** The Codex and OpenCode shadow
variants are rendered from `.claude/skills/aitask-shadow/` by
`aitask_skill_render.sh` (the rendered Codex `task-summarize.md` is
byte-identical to the source), so this change reaches every agent in one
commit. The project's default shadow is Codex (`codeagent_config.json`:
`shadow: codex/gpt6_2_sol`): acceptance runs live under that default.

## Behaviour to implement (task-summarize.md)

- **Readback rule:** what the shadow prints as the description, its state and
  reasons always comes from `show` after the last write attempt (`save` or
  `observe`, any outcome).
- **Unsaved fallback:** only when generation succeeded, `save` failed
  transiently (exit 3/4, READ_ERROR, TOO_LARGE after one shortened retry, no
  structured output) AND the readback has no usable entry, print the generated text
  labelled "Not saved — <reason>". Refusals (ARCHIVED, BAD_BASIS:task /
  incarnation, observe's BAD_RECORD:task / incarnation) are respected: no
  generated text. KEPT_COMPLETE (a partial capture never replaces a summary
  built from a complete source) is handled like KEPT_NEWER, with a line that
  the plan is only partly visible.
- **Read failures:** `inputs` answering NO_TASK or READ_ERROR gives no basis
  and no text, so generate nothing and do not save (NO_TASK like ARCHIVED; on
  READ_ERROR read back and name what could not be read). `save` answering
  READ_ERROR wrote nothing and is not a completed save: read back, and treat
  it as transient for the unsaved fallback. `observe` answering READ_ERROR
  wrote nothing: end the attempt as for OBSERVE_SKIPPED:record_changed.
- **Existing entry (any state):** plan check — when no externalized plan exists
  and the recorded source is `none`/`capture` or a capture observation exists,
  read the `RECORD:` token from `show` FIRST, then run the
  `round-preamble.md` §6 ladder and `observe --expect-record <RECORD>` with
  what it found (nothing found → call nothing; `OBSERVE_SKIPPED:no_record` →
  no-entry path). Never regenerate. Read back, print,
  add the live progress paragraph, offer `>tr`.
- **No entry, or `>tr`:** capture once to a temp file used for both `observe`
  and `inputs`. On `>tr` for an existing entry run the plan check first; on
  `OBSERVE_SKIPPED:record_changed` end the attempt (no retry, no inputs/save)
  and show the winning record. Then `inputs` (rung 1 no flag, rung 2
  `--plan-draft`, rung 3 `--plan-capture` on stdin [+ `--partial`], nothing
  found → no flag). **Revision being drafted** (targeted `task-summarize.md`
  check): rung 2 found one draft and `inputs --plan-draft` answers
  `PLAN_SOURCE:file` + `DRAFT_STATUS:differs` → keep an existing entry under
  the source `show` reports (never relabel it), add a separate "a revised plan
  is being drafted; refresh deferred until it is saved" warning, and on `>tr`
  do not regenerate or save; with no entry, save from the saved plan with the
  same warning. Fixtures with both plans, including a cached
  `PLAN_SOURCE:none` entry (see the plan). On `KNOWN_PLAN_UNAVAILABLE` with an existing entry: keep
  it, no save, say the plan is not visible from here. Otherwise write the
  paragraphs only from the `inputs` output, `save --basis`, read back.
- The "roughly how far along" paragraph is never saved; it is generated live.
- **Saved text layout (decided 2026-12-17):** the stored text is exactly
  `Goal: …`, `What changes: …`, `Approach: …` (Approach only with a plan), one
  paragraph each, plain text — no headings, emphasis markers, bullets, fences,
  separators or hard wrapping. The plan-source line, the `Progress:` paragraph
  and the follow-up offers are printed live and never stored. `save` refuses a
  heading or fence with `BAD_TEXT`; rewrite once, else unsaved fallback.
  Background: a GPT-6.3 Astra shadow produced a `## Task …` heading, bullets
  and its own labels, and omitted the plan-source line; see the child plan's
  "Saved text layout" section.

## Key files to modify

- `.claude/skills/aitask-shadow/task-summarize.md` — the procedure above.
- `.claude/skills/aitask-shadow/SKILL.md.j2` — add `>tr` to the shortcode
  list next to `>t`.
- Rendered variants for claude, codex, opencode (`aitask_skill_render.sh`),
  goldens under `tests/golden/`, `aitask_skill_verify.sh`.
- `aidocs/framework/shadow_agent.md`; the website shadow docs page(s) that
  list `>t`.

## Verification

Live and fixture checks listed under "t2524_2" in the parent plan's
Verification section, including: Codex shadow via `e` and Claude via `E`;
no-plan → draft appears; screen-only plan saved, revised, restored; direct
C1→C2 `>tr`; another writer wins during a direct refresh (competing writer
observes C3 then saves C3, asserted fresh, before the shadow's observe);
scrolled-out plan kept; missing draft through `>t`/`>tr`; first-save failure
with a held lock and a read-only store; archive between inputs and save.
If the Codex run cannot save, name the `E` → Claude route in the surface hints
and create a follow-up task for the Codex gap.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-21T16:11:20Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-21T17:02:38Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-21T17:33:12Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-21T19:38:51Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:37a83c110361709f

> **✅ gate:risk_evaluated** run=2026-12-21T19:38:51Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2524_2/risk_evaluated_2026-12-21T19:38:51Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-21T19:39:59Z status=pass attempt=1 type=human
>
> Note: archival:arc_183f4f51d76fad4b
