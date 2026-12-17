---
priority: medium
risk_code_health: low
risk_goal_achievement: medium
effort: medium
depends: []
issue_type: enhancement
status: Done
labels: [shadow, skills, review_loop]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 4a36c12bb96d.681bafac2cb9.d73bba2fc21f
risk_mitigation_tasks: [2574]
assigned_to: dario-e@beyond-eye.com
anchor: 2562
implemented_with: claudecode/opus5_5
created_at: 2026-12-16 19:41
updated_at: 2026-12-17 22:20
completed_at: 2026-12-17 22:20
---

## Goal

Implement the optional targeted whole-plan review in aitask-shadow. Follow the approved t2562 design, including its corrected recovery rules, worked transcripts, implementation handoff and verification section. The task is independent of t2562 archival.

Read the design from task history with this command. It remains valid after archival.

```bash
./ait git show d6e7b0770b225d68a9f33704b97dbc421459dc95:aiplans/p2562_finalize_shadow_targeted_plan_review_design.md
```

## Implementation

- Add the explicit `>pt` and plain-language route to Step 3 in `.claude/skills/aitask-shadow/SKILL.md.j2` and an on-demand, profile-independent `plan-targeted.md`. Preserve existing defaults, concern reviews, rechecks, triage, drift assessment, rejection semantics and advisory-only behavior. Coordinate with t2468 if the layout changes.
- Reuse capture, context and read-only snapshot helpers. Require reliable boundaries of a single current revision. Record ordered, editable criteria with concrete evidence, qualitative ratings and protected requirements separately. Offer one self-contained editable message for the user to forward. Never drive the followed pane, emit a concern block, advance rounds or add persistent storage.
- Repeat against the same baseline. Warn before forwarding when the source is mutable. With a complete current plan and missing original, compare only recorded evidence. Require the verified original for a full comparison. Withhold whole-plan judgment on an incomplete current plan. Handle changed priorities, missing context and unchanged revisions as specified.
- Update skill rendering tests, goldens, framework and user docs per the handoff. Keep the procedure out of ordinary review context.

## Acceptance

- [ ] Exercise all scenarios in the t2562 verification table including a clean review, interleaving ordinary rounds, rejection handling, task switches and unchanged plans. Cover the overwritten draft and mixed capture fixtures and their positive controls.
- [ ] Reproduce the t2554 comparison and export counterexample. Preserve required behavior and distinguish missing evidence from poor performance.
- [ ] Run the render, skill verification, helper, parser, loop and minimonitor checks named in the design. Confirm picker contents and signatures are unchanged by the new output.
- [ ] Run the specified three-condition evaluation with matched priorities and drafts. Report actionability, preserved requirements, repeatability, user effort and limitations. Distinguish fixture results from any consented live pilot and apply the stop criteria.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2568** id=2026-12-17T12:54:24Z.1ac5ecd9b08ff970bb42c910 from=t2568 from_verified=yes at=2026-12-17T12:54:24Z base=e38763064a735cb8e5b3baa6e61b3d54b2e2efbf base_branch=main dirty=yes host=omg16
>
> | t2568 removes the `Declined remedy only:` concept from the shadow's `>ct` triage.
> | As of this moment the change is in the working tree, about to be committed under t2568:
> | - `concern-triage.md` §2 no longer defines remedy-only entries; step 7 (the decline
> |   question, `--producer triage`) is deleted; `>ct` writes nothing to the rejection store.
> | - Rejected / spun-off suppression and shared-remedy trimming in §2 are unchanged.
> | 
> | Your in-flight `.claude/skills/aitask-shadow/plan-targeted.md` ("Settled work", ~line 173)
> | and plan p2567 (~lines 151-152) apply "for a `Declined remedy only:` entry suppress only
> | that remedy" by reference to §2. That meaning no longer exists in §2, so that clause
> | probably wants dropping (and any test pinning it). No store in any registered project held
> | such an entry when checked. I did not touch plan-targeted.md (untracked, your work).

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-17T12:50:58Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-17T13:25:09Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-17T20:08:48Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-17T20:20:18Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:5e87ff200795de2a

> **✅ gate:risk_evaluated** run=2026-12-17T20:20:18Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2567/risk_evaluated_2026-12-17T20:20:18Z-risk_evaluated-a1.log`
