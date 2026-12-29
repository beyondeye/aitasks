---
priority: medium
effort: medium
depends: [t2584_4]
issue_type: manual_verification
status: Done
labels: [verification, manual]
active_gates: []
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 4a36c12bb96d.681bafac2cb9.08c6f06389cd
verifies: [t2584_1, t2584_2, t2584_3, t2584_4]
premise_baseline: 5b2d1d4268afe3a2c96e2d7fa47c42e89f5998c8 @ 2026-12-21 22:54
assigned_to: dario-e@beyond-eye.com
anchor: 2584
followup_kind: manual_verification
created_at: 2026-12-21 22:54
updated_at: 2026-12-29 16:32
completed_at: 2026-12-29 16:32
archival_id: arc_c48665a935aed938
---

## Manual Verification Task

This task is handled by the manual-verification module: run
`/aitask-pick <id>` and the workflow will dispatch to the
interactive checklist runner. Each item below must reach a
terminal state (Pass / Fail / Skip) before the task can be
archived; Defer is allowed but creates a carry-over task.

## Verification Checklist

- [x] In ait sitrep, the Frozen tab lists a real frozen agent of this repository that has no item Frozen line (unlinked or unharvested), and f finds it by id, window and task — PASS 2026-12-29 09:33 auto: real freeze on a scratch project; an unlinked and an unharvested agent were listed, and f found each by record id, window and task
- [x] Enter on that agent opens its details: harvest, review, triage and outstanding statuses on separate lines, with Drop eligibility and Processing shown side by side — PASS 2026-12-29 09:33 auto: all statuses on separate lines, Drop and Processing adjacent for an unlinked agent at 4 terminal sizes; with 3 link groups in a 20-row pane Processing is scrolled out of view (see plan)
- [defer] Next = Start review; v (or Enter on the Next row) sends >a; press Esc in the agent pane mid-review; within about 5 s the details show a partial review and Next = Resume review on the same agent — DEFER 2026-12-29 09:33 auto: TUI side works with a scripted sitrep agent running the real focus commands (Esc, then part-way + Resume 0.4 s later, same agent); a review by the real Claude agent was not run
- [defer] v again resumes and completes the review; the details show review done and Next = Triage or Decide for a confirmed item of this freeze — DEFER 2026-12-29 09:33 auto: TUI side works with the scripted agent (resumed at L121, review done, Next = Triage c3, then Decide c5); a review by the real Claude agent was not run
- [x] A linked triage item answered via t (>t c<N>) shows as decided after the rescan, without pressing n or typing >n — PASS 2026-12-29 09:33 auto: t sent >t c3 only; details showed Triage answered and Next = Decide after 6.4 s; no >n sent (scripted sitrep agent)
- [x] Decide: Enter opens the item details whose How text names the effective ask and dismiss keys; x then Cancel writes nothing and Escape returns to the same agent; x with a reason dismisses it and returns to the same agent — PASS 2026-12-29 09:33 auto: How named a and x, and B and X after a remap; Cancel left todo.md byte-identical; Escape and a dismissal with a reason both returned to the same agent
- [x] The agent reaches Finished: yes with Next = drop_ready, and the selected agent never changed during the walkthrough — PASS 2026-12-29 09:33 auto: Finished: yes with Next = Ready to drop, record 2f420e75 selected throughout
- [x] ait frozenagent k drop confirm opens at once with Cancel focused, shows Processing checking then the line, and never says safe to drop — PASS 2026-12-29 09:33 auto: opened within 0.05 s with checking, filled at 0.14 s, Cancel focused (Enter kept the record), never says safe to drop
- [x] monitor k drop confirm opens at once with Cancel focused and shows the badge plus the processing line — PASS 2026-12-29 09:33 auto: opened within 0.05 s, filled at 0.21 s with processing line and badge, Cancel focused
- [x] minimonitor k drop confirm at 40 columns wraps the processing line readably with Cancel focused — PASS 2026-12-29 09:33 auto: 40x50 companion, wrapped line readable, both buttons visible, Cancel focused
- [fail] monitor h opens its harvest dialog without waiting and shows the processing line, never safe to drop beside an open triage — FAIL 2026-12-29 09:33 follow-up t2673
- [x] monitor F fleet detail on a taskless frozen agent shows the Processing field and closes with Enter, q or Escape — PASS 2026-12-29 09:33 auto: taskless agent-raw-1 shows the Processing field; Enter, q and Escape each close it
- [x] A frozen agent whose capture file is missing reads Drop eligible but never Finished: yes — PASS 2026-12-29 09:33 auto: missing capture reads Drop eligible and Finished: ?, both unreviewed and after a completed review; k refuses and says why

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2584_2** id=2026-12-23T17:13:43Z.0bd7cb0978c15ded77631203 from=t2584_2 from_verified=yes at=2026-12-23T17:13:43Z base=f32d9debacff60e5b7ce2c1303a93649027455aa base_branch=main dirty=yes host=omg16
>
> | Advisory, from t2584_2 (landed on main): please add a real drop from the sitrep TUI to the manual check. `k` on a finished agent was tested against the real engine only with closed viewers. An agent whose viewer is still open has not been dropped from the TUI.
> | Also worth a look: the drop dialog on a small terminal (the deletion warning should be visible first), and `k` on an unfinished agent, which should refuse and say why.

> **👁 note:read** id=2026-12-29T07:15:23Z.b964703f11ddcb63cc231e3d by=t2584_5 at=2026-12-29T07:15:23Z mode=explicit ids=2026-12-23T17:13:43Z.0bd7cb0978c15ded77631203

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:workflow_done** run=2026-12-29T14:32:57Z status=pass attempt=1 type=human
>
> Note: archival:arc_c48665a935aed938
