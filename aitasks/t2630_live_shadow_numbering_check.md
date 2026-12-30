---
priority: medium
effort: medium
depends: []
issue_type: manual_verification
status: Ready
labels: [shadow, concern_format, aitask_monitormini, aitask_monitor]
anchor: 2608
followup_kind: risk_mitigation
created_at: 2026-12-23 13:01
updated_at: 2026-12-23 13:01
---

## Origin

Risk-mitigation ("after") follow-up for t2608, created at Step 8d after implementation landed.

## Risk addressed

live shadows may skip or mismatch concern numbering

- Numbering is prompt text: a live shadow may skip it, or number the prose and the block differently, and no unit test shows that · severity: medium

## Goal

Run live Claude, Codex and OpenCode shadows through `>pc`, `>pa`, `>d`, `>i`, a recheck and `>ct`, and confirm that the prose and block ids match and the picker shows them.

Each item needs a live shadow beside an agent that has something to review. Compare the number that opens a concern in the prose list with the number at the start of its `region` in the block, then with the id in the picker (`c` in minimonitor or monitor).

## Verification Checklist

- [ ] Claude Code shadow, `>pc` on a plan: every concern in the prose has a number, the block has the same numbers in the same order from 1, and the picker highlights them
- [ ] Claude Code shadow, `>pa`: only the dangerous assumptions are numbered, and those numbers match the block
- [ ] Claude Code shadow, `>d` on an error: prose and block numbers match
- [ ] Claude Code shadow, `>i` with several findings: prose and block numbers match, tentative-ownership items continue the same numbering
- [ ] Claude Code shadow, `>r` after a round: numbering starts at 1 again, and an earlier concern is named by meaning or as "round N's concern M"
- [ ] Reject one concern in the picker, then recheck: the rejected concern gets no number and the remaining ones have no gap
- [ ] `>ct` on a numbered block: concerns keep their numbers, alternatives get letters, the id is not written twice, and a blank line separates each family in a tall pane
- [ ] Codex shadow, `>pc` and `>i`: numbers sit inside the bracket and match the prose
- [ ] OpenCode shadow, `>pc` and `>i`: the whole bracket with its id is in one code span, and numbers match the prose
- [ ] In every run above, the picker shows no `?`, no `!` and no "could not be parsed" warning; note any that appear with the raw block

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2691** id=2026-12-30T08:49:25Z.25ee2e8b687b8a8ef0911dc4 from=t2691 from_verified=yes at=2026-12-30T08:49:25Z base=dc01626af65a98bea6cb0a4d0207257df25b924a base_branch=main dirty=yes host=omg16
>
> | t2691 adds a line to the block that `>ct` prints: directly under the `Round:` header, `Send: 1a, 2, 3` (or `Send: none`), the ids the shadow suggests forwarding. The picker shows those ids on a green background; nothing is selected. A metadata-only block has no such line, and the other reviews never write it.
> | 
> | This may help the `>ct` item of your live check: besides the numbering, you can compare the `Send:` line with the prose sentence ("Forward ... Leave ...") and with the green ids in the picker. Headless trials on Claude Code and Codex agreed in all ten runs; a live shadow, and OpenCode writing the line by itself, were not tried.
> | 
> | Written before the t2691 change was committed, so check that it has landed first.
