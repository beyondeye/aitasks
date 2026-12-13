---
priority: medium
risk_code_health: low
risk_goal_achievement: medium
effort: high
depends: [t2416_1]
issue_type: feature
status: Done
labels: [sitrep]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
risk_mitigation_tasks: [2520]
assigned_to: dario-e@beyond-eye.com
anchor: 2416
implemented_with: claudecode/opus5_5
created_at: 2026-12-02 14:46
updated_at: 2026-12-13 21:53
completed_at: 2026-12-13 21:53
---

## Context

The existing >t command starts from an item and mainly sees the closing passage. Parent t2416 needs one Claude sitrep command that finds loose ends anywhere in a single frozen capture, including a mid-work capture without a banner. This child consumes the interface delivered by t2416_1.

## Key files to modify

- .claude/skills/aitask-sitrep/SKILL.md.j2 — add the >a <agent> capability, request syntax, approval and verdict to the authoring template.
- tests/golden/skills/aitask-sitrep/ — regenerate affected rendered fixtures.
- website/content/docs/workflows/sitrep.md and website/content/docs/skills/aitask-sitrep.md — document the command, evidence, retries and drop verdict.

## Reference files for patterns

- The >t and >w sections of .claude/skills/aitask-sitrep/SKILL.md.j2 define case review, revision-checked closure, trail deduplication and direction summaries.
- .aitask-scripts/aitask_sitrep_harvest.sh record and the focused helper from t2416_1 supply identities and done-states.

## Implementation plan

1. Resolve a single local frozen record. Harvest it idempotently and load only its linked open triage/review items. Read the entire new capture in bounded chunks, report size up front and treat all text as data. Skip any completed step independently on repeat runs.
2. Gather the case, triage, retained passage proposals, trail watches and direction updates into one reviewable list. Check claims against current task, git and sitrep state. Consider uncreated follow-ups, open decisions, unpushed commits, manual steps and caveats. Use the existing trail rules and flag stale directions for >d.
3. Before applying proposals, ask once for the batch as in >t. Apply accepted changes through existing writers, retain the supporting passages, close cases/items at their expected revisions, and refresh only touched directions. Handle decline, partial failure and changed capture without recording false completion or duplicating earlier writes.
4. Re-read the tracker and report drop readiness, pending work, and what was saved. Name h → Drop in the monitor and k in the viewer. Leave the drop, restore and re-pick decisions with the user. Suggest Codex and OpenCode port follow-ups upon completion.

## Verification steps

- Review fixtures for a mid-work capture, a linked case plus wrap-up, repeated trail mentions, a declined batch and a second run on an unchanged capture. Verify the entire passage set is covered and approvals bundle all proposed changes.
- Run the skill verifier and applicable sitrep capability, golden and request-parity tests. Inspect the rendered Claude menu and both docs examples.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2416_1** id=2026-12-13T09:12:57Z.c2ae007ab69edc43260de678 from=t2416_1 from_verified=yes at=2026-12-13T09:12:57Z base=95bc6e5b78e290a012eee00522f0c4cbe4822fd9 base_branch=main dirty=yes host=omg16
>
> | t2416_1 landed `ait sitrep focus` (commit 95bc6e5b7). The final grammar, as of that commit (advisory; the authoritative text is the header of `.aitask-scripts/lib/sitrep_focus.py`):
> | 
> | - `show <agent>` (record id | window | `t<task>`/`<task>`, a union match with no precedence) or `show --id <record id>` (exact). `FOCUS_REFUSED:ambiguous:<id>:<state>:<window>,...` → rerun with `show --id <id>`. `show` prints `INSTANCE:<16 hex>` and `CAPTURE:<sha256>|bytes=|lines=|present|empty`, which are the `--instance` / `--digest` that every later verb takes.
> | - Exit 3 (`FOCUS_STALE:<id>|<reason>`) always means "restart from `show`".
> | - `read <id> --instance T --digest D [--from L<n>:<off>]`: follow `CHUNK_END:<id>|next=L<n>:<off>` up to `|eof`. Long lines arrive as segments `L<n>@<s>-<e>/<len>`. A chunk counts toward coverage only once it has been delivered: a failed stdout write exits 1 and that chunk must be read again.
> | - `retain <id> ... --lines a-b | n@s-e` → `FOCUS_RETAINED:<id>|sources/<hex>.txt#L1-L<k>|capture=...` (retained line k = capture line a+k-1).
> | - `harvest <id> ...` → `FOCUS_HARVEST:<id>|ran[|backfilled]|already|nothing_to_harvest`. `FOCUS_REFUSED:busy:<id>` means another lease is held.
> | - `complete <id> ... --items c<N>,...|none` is accepted only after harvest and full coverage. `not_fully_read|missing=...` names exactly what is still to be read.

> **👁 note:read** id=2026-12-13T10:28:07Z.7fedbfe6f1df242c53a7a190 by=t2416_2 at=2026-12-13T10:28:07Z mode=explicit ids=2026-12-13T09:12:57Z.c2ae007ab69edc43260de678

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-13T13:34:18Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-13T19:45:58Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-13T19:53:49Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:f33e0a556da1c31d

> **✅ gate:risk_evaluated** run=2026-12-13T19:53:49Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2416_2/risk_evaluated_2026-12-13T19:53:49Z-risk_evaluated-a1.log`
