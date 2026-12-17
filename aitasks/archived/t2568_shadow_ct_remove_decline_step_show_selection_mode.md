---
priority: high
risk_code_health: low
risk_goal_achievement: low
effort: medium
depends: []
issue_type: enhancement
status: Done
labels: [shadow, shadow-concern]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 4a36c12bb96d.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
implemented_with: claudecode/opus5_5
created_at: 2026-12-17 11:47
updated_at: 2026-12-17 15:11
completed_at: 2026-12-17 15:11
---

The shadow's `>ct` (cost-benefit triage of its own concerns,
`.claude/skills/aitask-shadow/concern-triage.md`) needs two changes.

## 1. Remove step 7 ("Record what the user declines") and the "decline only the remedy" concept

**Why:**
- **Two ways to reject cause confusion.** After the block, step 7 asks a required
  multi-select question ("Reject concern N" / "Decline only remedy N" /
  "Record nothing"). The concern picker's `r` (reject) and `t` (spin off) already
  settle concerns. Having two overlapping paths confuses people, and the results
  overlap: picker `r` rejects the whole concern, while step 7 can decline only the remedy.
- **The question interrupts too often.** It is NON-SKIPPABLE (auto mode and profiles
  do not bypass it), so it interrupts every triage that has a `drop` or `swap` row,
  and in practice the answer is usually "Record nothing".

**Decision (user):** remove the concept fully, not just the question. After this
task, rejections come only from the picker's `r` / `t`. `>ct` writes nothing to
the rejection store.

Remove or adjust:
- `concern-triage.md`
  - Delete step 7 completely: the AskUserQuestion, the sentence that compares it with picker `r`,
    `aitask_shadow_rejected.sh add … --producer triage`, and re-emitting the block
    after a write.
  - Step 2: drop the `Declined remedy only:` bullet and the two shared-row bullets
    that depend on it ("Only an original's remedy was declined", "The shared row's
    own remedy was declined"). Keep the consult of the store for rejected and
    spun-off concerns.
  - Step 3: drop "An original whose row left because only its remedy was declined
    still exists …". Check that the "`>ct <n>` reopens one" wording still makes sense
    without step 7.
  - Step 6: drop "Here step 7 offers both 2 and 5 as 'Decline only remedy'" and the
    rule "Only step 7's sentence and question may follow it". After the change,
    nothing follows the block.
  - The `drop` / `swap` / `rec` / `ask` verdict tags stay. Consider one line of prose
    (before the block) saying that picker `r` / `t` is how to settle a row.
- `concern-format.md` (~line 591): the rule about `Declined remedy only:` entries.
- `SKILL.md.j2` `>ct` entry (~line 403): check the wording. If the `.j2` changes,
  regenerate the aitask-shadow goldens in the same commit and run
  `./.aitask-scripts/aitask_skill_verify.sh`.
- `aidocs/framework/shadow_agent.md` (~line 1570 section, ~1597 bullet).
- `website/content/docs/skills/aitask-shadow.md`: the "Declining a remedy is
  different …" paragraph (~268), "may ask what to record as declined" (~303),
  and the "A declined remedy suppresses only that remedy" bullet (~326). Run
  `website/check_links.py --build` afterwards.
- Do **not** remove `aitask_shadow_rejected.sh`'s `--producer` flag. It is generic,
  and the picker (`--producer picker`) and spin-off (`--producer spinoff`) use it. Only
  the `triage` producer usage goes away.
- **Old store entries:** before deciding, check whether any existing rejection
  store holds `Declined remedy only:` entries. Without the special case, a
  consumer would read them as whole-concern rejections. Decide and document whether
  to ignore them, keep reading them as remedy-only, or leave them as they are.
- Grep tests (`tests/test_skill_render_aitask_shadow.sh`, `tests/test_shadow_*`)
  for assertions on step 7 / remedy-only text and update them.

## 2. Show which selection mode `>ct` used, plus a short cheat sheet

**Why:** users don't know how `>ct` picks what to triage, so they can't learn to
steer it. Step 3's selection rules are invisible today.

At the start of the prose answer, before the per-concern triage and never after
the block, `>ct` prints:
- **The mode that applied and why**, in plain words, and which concern ids it
  selected as a result. One of:
  - `>ct <ids>`: "you named 2 and 5 → triaging exactly those families (an
    alternative id like `3a` selects its whole family)";
  - bare `>ct`, first triage: "no ids → the costly concerns: Effort medium or
    higher, or Worsens: simplicity medium or higher; an unstated cost counts as
    costly";
  - bare `>ct` on an already-triaged block: "no ids, block already triaged → the
    families still open (`ask`, or costly with no tag); settled families pass
    through".
- **A short cheat sheet of the other ways to call it** (`>ct 2 5`, `>ct 3a`, bare
  `>ct` first time vs on a triaged block), a few lines at most.

This also applies when nothing was selected (the one-line "nothing to triage"
case): show the mode and the cheat sheet there too, so the user sees how to
reopen or name a family.

Update the website "Cost-benefit triage" section to mention this output.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-17T12:49:01Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-17T12:56:13Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-17T13:09:22Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-17T13:11:42Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:9f1c8c5c0f2fe715

> **✅ gate:risk_evaluated** run=2026-12-17T13:11:42Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2568/risk_evaluated_2026-12-17T13:11:42Z-risk_evaluated-a1.log`
