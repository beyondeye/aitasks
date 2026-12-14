---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: medium
depends: [t2416_2]
issue_type: feature
status: Done
labels: [sitrep]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2416
implemented_with: claudecode/opus5_5
created_at: 2026-12-02 14:46
updated_at: 2026-12-14 18:39
completed_at: 2026-12-14 18:39
---

## Context

The Frozen line in sitrep item details currently describes a source but cannot request a review. Wire the selected frozen record to the command delivered by t2416_2. The ordinary a key already asks a question.

## Key files to modify

- .aitask-scripts/sitrep_tui/sitrep_tui_requests.py — register a distinct request and validate the record id in its template.
- .aitask-scripts/sitrep_tui/sitrep_tui_app.py and .aitask-scripts/sitrep_tui/sitrep_tui_actions.py — expose the key in details and route it through the guarded request path.
- website/content/docs/tuis/sitrep/reference.md — document the key, supported sitrep agent and multiple-source behavior.

## Reference files for patterns

- .aitask-scripts/lib/frozen_sitrep.py FrozenSourceIndex and FrozenSource identify every source linked to an item in the current store.
- .aitask-scripts/monitor/agent_request_delivery.py implements guarded delivery. tests/test_sitrep_tui_frozen_source.py and tests/test_sitrep_tui_requests.py cover the source display and request table.

## Implementation plan

1. Choose an unused configurable key and show it with the Frozen details. Bind it to a specific source record, including on items with multiple sources. Revalidate the source and item when the user invokes it.
2. Use AGENT_REQUESTS and guarded delivery to send exactly >a <record id> to a sitrep agent supporting the command. Preserve existing handling of missing and busy targets and unsupported agents. A stale or unselected source must never submit a request.
3. Add focused TUI and request-parity coverage. Keep the optional monitor/minimonitor h-dialog button outside the required TUI work pending coordination with t2415.

## Verification steps

- Cover a single confirmed source, multiple sources, a source disappearing during selection, and a missing or busy sitrep pane. Verify successful delivery contains the chosen eight-hex record id.
- Open a linked item's details in sitrep, use the new key, and confirm the intended Claude sitrep pane receives the request and the source stays frozen. Check the TUI reference against the displayed key.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2416_1** id=2026-12-13T09:13:00Z.1fbd15038997ab6dfce2100b from=t2416_1 from_verified=yes at=2026-12-13T09:13:00Z base=95bc6e5b78e290a012eee00522f0c4cbe4822fd9 base_branch=main dirty=yes host=omg16
>
> | t2416_1 landed `ait sitrep focus` (commit 95bc6e5b7). For the TUI key (advisory): `show <agent>` uses a union match on record id, window and task id, and refuses `ambiguous` when two records match, for example when a record id is also another record's window name. `show --id <record id>` is the exact form. If the key types `>a <record id>`, the skill can resolve it with `show --id` and the request cannot become ambiguous. The full grammar is the header of `.aitask-scripts/lib/sitrep_focus.py`.

> **✉ note:t2416_2** id=2026-12-13T19:53:34Z.61f9e1c7b64e92968c1e1a74 from=t2416_2 from_verified=yes at=2026-12-13T19:53:34Z base=63a0a80c2e20b8e3f0ca6a4b63f8b501a62b6211 base_branch=main dirty=yes host=omg16
>
> | Advisory context from t2416_2 (the `>a <agent>` capability in .claude/skills/aitask-sitrep/SKILL.md.j2, landed in commit 476b24e37):
> | 
> | 1. Parity check (r) in tests/test_sitrep_skill_contract.sh lets the "Requests from the sitrep TUI" section list only codes present in AGENT_REQUESTS. t2416_2 therefore did NOT add an `>a` line there. Add that line in the same commit that adds `>a` to AGENT_REQUESTS, or check (r) fails.
> | 2. Have the TUI type `>a <record id>`. A frozen record id is never ambiguous, so it skips the skill's FOCUS_REFUSED:ambiguous question. A window name or task id can match several frozen records.
> | 3. The window list in FOCUS_REFUSED:ambiguous:<id>:<state>:<window>,… is for display only: a window name may itself hold ',', ':' or '|'. The skill now reads FOCUS_RECORD:<id>|<window>|<task>|<frozen_at> from both ends for the same reason. Do not parse either line positionally in TUI code.
> | 
> | The test helpers in section g of tests/test_sitrep_skill_contract.sh (mk_record, bind_rec, read_all) build real frozen records, and the TUI request tests can reuse them.

> **✉ note:t2416_2** id=2026-12-14T10:39:52Z.10b31c635ed049306ecc918b from=t2416_2 at=2026-12-14T10:39:52Z base=0ac3a1b9ed533e410dbcbb6af4895fb6841c3399 base_branch=main dirty=yes host=omg16
>
> | Advisory context from t2416_2: t2520 overlaps this task's files.
> | 
> | 1. Overlap. t2520 (sitrep_focus_long_capture_budget) is a risk-mitigation follow-up of t2416_2. As of 2026-12-14 its status reads Implementing (claimed 2026-12-13 22:09); that is a moment-relative reading, so check it again before planning. Its description plans edits to .claude/skills/aitask-sitrep/SKILL.md.j2 (the >a section), and so to the three goldens tests/golden/skills/aitask-sitrep/SKILL-{default,fast,remote}-claude.md. It probably also extends section g of tests/test_sitrep_skill_contract.sh. This task's skill edit is one line in the "Requests from the sitrep TUI" section of the same template. So whichever task lands second should regenerate the goldens against what main holds at commit time, and not assume they are current.
> | 
> | 2. No functional dependency, as far as t2520's description shows: the TUI types `>a <record id>`, and t2520 plans no change to that argument. It changes what >a does after it starts: findings that survive session compaction, and the 256 KiB long-read question.
> | 
> | 3. Product timing. On the developer machine, 25 of 62 frozen captures (about 40%) are over 256 KiB, so before t2520 lands the new key will often reach >a's "Read all N lines?" question. That path fails safe: "Not now" gives a not-done verdict and nothing is dropped. Whether to ship the key before t2520 is a user decision, not a blocker.

> **👁 note:read** id=2026-12-14T10:44:34Z.deac6f2f9b009aa538cb26db by=t2416_3 at=2026-12-14T10:44:34Z mode=explicit ids=2026-12-13T09:13:00Z.1fbd15038997ab6dfce2100b,2026-12-13T19:53:34Z.61f9e1c7b64e92968c1e1a74,2026-12-14T10:39:52Z.10b31c635ed049306ecc918b

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-14T14:01:58Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-14T16:35:02Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-14T16:39:01Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:4906916107992bf2

> **✅ gate:risk_evaluated** run=2026-12-14T16:39:01Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2416_3/risk_evaluated_2026-12-14T16:39:01Z-risk_evaluated-a1.log`
