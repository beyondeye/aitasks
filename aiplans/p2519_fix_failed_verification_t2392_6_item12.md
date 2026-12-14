---
Task: t2519_fix_failed_verification_t2392_6_item12.md
Base branch: main
Output branch: main
---

# t2519 — Make the prior-session reconciliation table a required, visible output

## Context

t2392_6 item 12 (live run B, Opus 5.5): a with-context re-pick of a task frozen
at Step 8 with uncommitted work behaved correctly. It re-verified the present
steps and recreated the deleted one. But it never showed the table that
`prior-session-context.md` `## Implement reconciliation` step 3 requires ("Show
one table: plan step · current-code evidence · …"). The only step-level text
was a one-line thinking summary, and the evidence command's output stayed
collapsed. The crash-recovery survey block had already shown git state, which
the agent likely took as enough.

Cause: the rule says "Show one table" but gives no template, never says the
table belongs in the visible reply (not thinking, not tool output), and does not
say that the crash-recovery survey and the re-entry banner do not replace it.
Step 7 item 1 in `SKILL.md` only says "execute … before changing any code",
with nothing about the output.

Decision (user, at planning): fix the procedure now, and leave the live
Opus/Sonnet re-run to a follow-up instead of reproducing first.

## Implementation

1. **`.claude/skills/task-workflow/prior-session-context.md`, `## Implement reconciliation` step 3.**
   Replace the "**Show one table:** …" lead with a required-output rule and a fixed template:
   - Lead: `**Show the reconciliation table in your reply** — a required, visible output, before the first tool call that changes code.`
     It goes in the reply text the user reads. Thinking, a collapsed tool
     result, or a one-line summary does not count. The crash-recovery survey and
     the re-entry banner do not replace it. Show it even when there is only one
     step or every row has the same verdict.
   - Template (fenced `markdown` block). Two separate columns: **Verdict** is
     the step 2 inspection result (`present` / `absent` / `unknown`, unchanged
     vocabulary). **Status** is what the workflow may rely on:
     ```
     Prior-session reconciliation — t<task_id>

     | # | Plan step | Current-code evidence | Where | History | Verdict | Status | Prior session reported |
     |---|-----------|-----------------------|-------|---------|---------|--------|------------------------|
     | 1 | <step, short> | <location inspected and what is there> | committed `<sha>` · uncommitted · — | <history note, or —> | present · absent · unknown | <status> | <short paraphrase, or "not mentioned"> |

     Reconciliation: <n> done · <n> unverified · <n> absent · <n> unknown (of <rows> rows)
     ```
   - **Verdict → Status mapping** (explicit, exhaustive):
     | Verdict | Where | Status |
     |---|---|---|
     | `present` | `committed` | `done` |
     | `present` | `uncommitted` | `present, uncommitted — unverified` (counted as *unverified*) |
     | `absent` | — | `absent` |
     | `unknown` | — | `unknown` |
     So `done` requires `present` **and** sufficient current evidence. A
     committed change satisfies that. An uncommitted change becomes `done` only
     through the re-verification below. No digest claim changes a Status.
   - **One snapshot per tally.** The tally counts the **Status column of the
     table directly above it**. The counts sum to the row count and name it.
   - **Re-verification** (the existing rule: read the whole hunk against the
     plan step and run its named test). For each *unverified* row, re-verify
     it before relying on it. Then show one line per row,
     `Re-verified: step <n> → done` (or `→ unknown` / `→ absent` with the
     reason), followed by **one** final tally over the same rows with the
     updated statuses, labelled
     `Reconciliation after re-verification: <n> done · <n> unverified · <n> absent · <n> unknown (of <rows> rows)`.
     When there were no unverified rows, nothing extra is shown.
   - One row per plan step, plus one row (`Plan step` = "(not in plan) <what>")
     for each step the digest reports that the plan does not name.
     `Prior session reported` is your own short paraphrase, never pasted digest text.
   - Keep the existing verdict rules (done / not finished / absent wording /
     unknown) unchanged, under the template.
   Keep every phrase that `tests/test_prior_session_context_procedure.sh`
   Test 1 asserts. That includes `a step is **done** only when its verdict is
   \`present\` **and** the current evidence suffices`, `Uncommitted presence
   alone, or a digest saying it is finished, never makes a step done` and
   `"present, uncommitted — unverified"`.

2. **`.claude/skills/task-workflow/SKILL.md`, Step 7 "Follow the approved plan" item 1.** Append to the item:
   "Its reconciliation table is a required, visible output: show it in your
   reply before the first code change. A summary sentence does not replace it."
   Keep the asserted substring ``## Implement reconciliation` before changing any code``.

3. **Tests: `tests/test_prior_session_context_procedure.sh`.**
   - Test 1 (`recon` section): assert the lead `**Show the reconciliation table in your reply**`,
     the template header row `| # | Plan step | Current-code evidence | Where | History | Verdict | Status | Prior session reported |`,
     each of the four mapping rows (e.g. `` | `present` | `uncommitted` | `present, uncommitted — unverified` ``),
     the tally line prefix `Reconciliation: <n> done`, the snapshot rule
     ("counts the **Status column of the table directly above it**"), the
     "crash-recovery survey and the re-entry banner do not replace it" sentence,
     the `Re-verified: step <n>` line and the `Reconciliation after re-verification:` line.
   - Test 6 (per profile, `item1`): assert `required, visible output`.
   - Pre-fix control: run the test with `PSC_PROC=<HEAD copy of the procedure>`
     (via `git show HEAD:… > $scratch`) and confirm that exactly the new Test 1
     assertions fail.

4. **Renders and goldens: render in isolation, then copy back only reviewed outputs.**
   The shared checkout has other sessions' dirty skill sources. A rerender
   there would rewrite renders from their uncommitted work. So no render
   command runs in the shared checkout.
   - **Target set (6 files):** `prior-session-context.md` and `SKILL.md` under
     `.claude/skills/task-workflow-remote-/`, `.agents/skills/task-workflow-remote-codex-/`
     and `.opencode/skills/task-workflow-remote-/`. Precondition: none of the
     six is modified in the shared checkout (`git status --porcelain -- <6 paths>`
     is empty). If any is modified, stop and report.
   - **Isolated render:** `git clone -q` the repo at HEAD into the scratchpad.
     **Provision profiles first**, the same way `aitask_release_verify.sh` does
     (lines 65-66). `aitasks/` is not tracked on `main` (the task data lives on
     its own branch), and `aitask_skill_render.sh` resolves profiles from
     `aitasks/metadata/profiles/`. So run
     `mkdir -p aitasks/metadata/profiles && cp seed/profiles/*.yaml aitasks/metadata/profiles/`.
     (Seed `remote.yaml` is identical to the live one; checked.)
     **Baseline control:** with profiles provisioned and before changing any
     source, run `aitask_skill_rerender.sh remote` in the clone. Two separate
     checks: (a) its `RERENDERED:` count must be > 0, and (b)
     `git status --porcelain` must be **empty**. `/aitasks` is gitignored, so
     the provisioned profiles do not show. This proves the render reproduces
     the committed prerenders. Then copy in the two edited sources, rerender
     `remote` again, and run `git status --porcelain`. It must list exactly 8
     modified paths: the 2 sources and the 6 targets. Anything else means stop
     and investigate.
   - **Review hunks:** `git diff` in the clone over the 6 targets. Each hunk
     must correspond to the source edit (same text, agent rewrites only). Then
     `cp` exactly those 6 files back. In the shared checkout, `git diff -- <6 paths>`
     must equal the clone's diff for them.
   - **Goldens:** regenerate `tests/golden/procs/task-workflow/SKILL-{default,fast,remote}.md`
     with `skill_template.py` to stdout, as the loop in
     `tests/test_skill_render_task_workflow.sh` does. That loop writes only
     those three files, which are clean now. Review their diff: only the
     item 1 sentence. There is no golden for `prior-session-context.md`.
   - Local gitignored `-fast-` / `-default-` renders: not touched here. The
     renderer refreshes them on the next pick (skip-if-fresh).
   - **Commit** path-scoped (`git commit -- <paths>`). Paths: the 2 sources,
     the 6 prerenders, the 3 goldens and the test.

5. Step 9 (Post-Implementation): commit, then archive per the workflow. No
   website or aidocs page describes the table (checked with grep), so no doc
   change is needed.

## Verification

- `bash tests/test_prior_session_context_procedure.sh`: all pass. The pre-fix
  control (step 3) fails exactly the new assertions.
- `bash tests/test_skill_render_task_workflow.sh`: goldens match.
- `./.aitask-scripts/aitask_skill_verify.sh`: no `PRERENDER_*` failures for task-workflow.
- The isolated-clone baseline control is clean, the post-edit diff covers
  exactly the 2+6 files, and the shared checkout's diff for the 6 prerenders
  equals the clone's.
- Live behaviour (Opus and Sonnet show the table) is not provable statically.
  It is covered by the follow-up below.

## Risk

### Code-health risk: low
- None identified.

### Goal-achievement risk: medium
- The fix is instruction text, so whether Opus and Sonnet actually render the table can only be shown by a live frozen-agent re-pick. Sonnet already paraphrases the verbatim survey line (t2518). · severity: medium · → mitigation: live_repick_table_check

### Planned mitigations
- timing: after | name: live_repick_table_check | type: manual_verification | priority: medium | effort: medium | inline_risk: low | added_complexity: high | addresses: goal-achievement — instruction-only fix may still not make models render the table | desc: Live re-run of t2392_6 item 12 on Opus 5.5 and Sonnet 5.5 (4-step plan frozen with all steps uncommitted, one file deleted after the freeze so the digest's all-done claim is false, C pressed). Pass only if, in the reply and before any code change: the table shows the deleted step as Verdict absent / Status absent; the three surviving steps show Status present, uncommitted — unverified; each tally matches the rows above it; and the three become done only via Re-verified lines and the after-re-verification tally
