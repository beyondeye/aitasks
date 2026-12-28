---
priority: medium
effort: medium
depends: [t1343_3]
issue_type: manual_verification
status: Done
labels: [verification, manual]
active_gates: []
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 4a36c12bb96d.681bafac2cb9.08c6f06389cd
verifies: [t1343_1, t1343_2, t1343_3, t1343_5, t2652]
premise_baseline: 10ce1cce01bc79f243293d9eb8ce979e052c076f @ 2026-12-18 12:53
assigned_to: dario-e@beyond-eye.com
anchor: 1343
followup_kind: manual_verification
created_at: 2026-12-18 12:53
updated_at: 2026-12-28 18:39
completed_at: 2026-12-28 18:39
archival_id: arc_fb153eeff4c706d5
---

## Manual Verification Task

This task is handled by the manual-verification module: run
`/aitask-pick <id>` and the workflow will dispatch to the
interactive checklist runner. Each item below must reach a
terminal state (Pass / Fail / Skip) before the task can be
archived; Defer is allowed but creates a carry-over task.

## Before you start

- **This checklist replaces the older wording in the inbox.** The first note there still says that added notes turn a mark into `?`. Since t2652 the workflow's closing notes no longer do that.
- **Test failures:** other agents edit this checkout. Before you mark an automated check as failed, look whether an uncommitted change that is not part of this work causes it (`git status`, `./ait who-edits -- <file>`).
- **Python test modules:** call pytest directly, as written below. `tests/run_all_python_tests.sh` runs the whole suite even when it is given single files.
- **Scratch project** for the by-hand items 8 to 13. In the real project other running tasks have no approved list, so a card there can hardly ever read "clear".
  1. Create a git repository in a new temporary directory and give it a local branch `aitask-locks` (an empty commit is enough). Without that branch every scan reads unknown.
  2. Fill it with the committed code: `git archive main .aitask-scripts ait | tar -x -C <dir>`, run in this repository. Uncommitted work of other agents stays out this way.
  3. Add `aitasks/metadata/project_config.yaml` with `tmux.minimonitor.session_bar: true`. The bar is off by default.
  4. Add two tasks, 11 and 12, with `status: Implementing` and a current `updated_at`. Give each a plan whose `## Files to change` lists `a.py` (new), then run `./ait claims declare 11 --approved` and the same for 12.
  5. Use a private tmux server. `tmux -L <name>` alone is not enough: the framework would still read the real `ait` server. Unset `TMUX` and `TMUX_PANE`, set `AITASKS_TMUX_SOCKET=<name>`, and point `TMUX_TMPDIR`, `XDG_RUNTIME_DIR` and `HOME` at new empty directories and `AITASKS_AGENT_MARKS_FILE` at a new path. Then start `tmux -L <name>` with these settings.
  6. Open windows named `agent-pick-11` and `agent-pick-12` in the project directory. `sleep 3600` in them is enough. In a 40-column pane beside the first one, run `<real home>/.aitask/venv/bin/python .aitask-scripts/monitor/minimonitor_app.py`, by its full path because `HOME` has changed.
  - `checkout()` in `tests/test_monitor_overlaps.py` builds the repository and the two tasks, and `LiveCase` in `tests/test_monitor_status_server_live.py` sets up the private tmux server and all of these variables.
- **Approving a plan** in the scratch project means `./ait claims declare <id> --approved`, the command that the plan checkpoint runs.
- **Timing:** a new overlap shows after about 5 s. Every other change can take up to about 30 s.

## Verification Checklist

- [x] [t1343_1] `~/.aitask/venv/bin/python -m pytest tests/test_file_claims.py`, `bash tests/test_claims_cli.sh` and `bash tests/test_gate_codex_approvals.sh` pass. `shellcheck -S warning .aitask-scripts/aitask_claims.sh` prints nothing. — PASS 2026-12-28 18:36 auto: pytest 174 passed, test_claims_cli 38/38, test_gate_codex_approvals 319/319, shellcheck -S warning silent
- [x] [t1343_1] On the real repository, `./ait claims scan` takes about 1 s and prints one `TASK:` line per task being worked on and one `SCAN:ok` line at the end. Many tasks read `unknown`, and the last field of each such line gives the reason. — PASS 2026-12-28 18:36 auto: scan took 0.87 s, 11 TASK lines, one SCAN:ok at the end, all 11 unknown with a reason in the last field
- [x] [t1343_2] `bash tests/test_claims_workflow.sh`, `bash tests/test_task_commit_scoped.sh`, `bash tests/test_archive_folded.sh`, `bash tests/test_skill_render_task_workflow.sh` and `./.aitask-scripts/aitask_skill_verify.sh` pass. `shellcheck -S error .aitask-scripts/aitask_*.sh` prints nothing. — PASS 2026-12-28 18:39 auto: claims_workflow 100/100, task_commit_scoped 80/80, archive_folded 12/12, render_task_workflow 417/417, skill_verify OK, shellcheck -S error silent
- [x] [t1343_5] `~/.aitask/venv/bin/python -m pytest tests/test_claims_overlap.py tests/test_monitor_overlaps.py` passes. — PASS 2026-12-28 18:36 auto: test_claims_overlap 55 passed, test_monitor_overlaps 52 passed
- [x] [t1343_3] `~/.aitask/venv/bin/python -m pytest tests/test_minimonitor_claims_mark.py tests/test_minimonitor_row_budget.py` passes. The second module checks that a list card at width 40 keeps at least 12 cells of the agent name when the mark stands beside the name. — PASS 2026-12-28 18:36 auto: both modules: 83 passed
- [x] [t1343_2, t1343_3] In `website/`: `python3 check_links.py --build` reports no broken link. — PASS 2026-12-28 18:36 auto: check_links.py --build: SWEEP PASSED
- [x] [t1343_2] By hand: commit a plan that has a `## Files to change` list through `./.aitask-scripts/aitask_task_commit.sh`. `./ait claims show <id>` then lists the files as `proposed`, and after the plan is approved as `approved`. — PASS 2026-12-28 18:36 auto: scratch project: 3 files proposed after the commit helper, approved after declare --approved
- [x] [t1343_3] Scratch project, both plans approved with `a.py`: the pinned card ends in a yellow `⇄ t12`, the list card of the other agent in `⇄ t11`, and the bar shows `2⇄`. `O` (capital) opens "t11 file overlaps", which names t12 and `a.py`. — PASS 2026-12-28 18:36 auto: real minimonitor on a private tmux server: pinned card t12 arrow, list card t11 arrow, bar 2 arrows, all yellow; O names t12 and a.py
- [x] [t2652] Continue: add a `## Final Implementation Notes` section at the end of the plan of 12. Both `⇄` marks stay, also after 30 s. — PASS 2026-12-28 18:36 auto: closing notes added to plan 12: both marks and the bar counter stayed in 24 samples over 50 s
- [x] [t1343_3] Continue: replace `a.py` with `b.py` in the plan of 12 and do not approve it. Both cards change to a dim `?`, the counter leaves the bar, and `O` says "Unknown", names t12 as a task without a fully approved list and shows `a.py` under "Possible overlaps". — PASS 2026-12-28 18:36 auto: both cards dim ? after 17 s, counter gone, O says Unknown, names t12 and lists a.py under Possible overlaps
- [x] [t1343_3] Continue: approve the revised plan of 12. Both cards show no mark at all, which means "confirmed clear", and `./ait claims scan` reads `clear` for both. — PASS 2026-12-28 18:36 auto: both marks gone after 15 s, scan reads clear for 11 and 12
- [x] [t1343_2] Continue: `./ait claims add 12 a.py` leaves the plan file unchanged. `./ait claims path a.py` lists 12 as `proposed` and 11 as `approved`, and both cards change back to `?`. — PASS 2026-12-28 18:36 auto: plan 12 byte-identical, path a.py: 11 approved, 12 proposed; both cards back to ? after 7 s
- [x] [t1343_5] Repeat the overlap, unapproved and approved steps with `AITASKS_MONITOR_SERVER=0` set for the minimonitor, so that it scans for itself. The marks are the same as with the shared server. — PASS 2026-12-28 18:36 auto: second minimonitor with AITASKS_MONITOR_SERVER=0: same marks in the overlap, unapproved and approved steps
- [x] [t1343_5] On the real repository: run `ait monitor --restart-server` once, then open a new minimonitor beside a running agent. Its cards agree with `./ait claims scan`: `overlap` shows arrows and the task named there, `clear` shows nothing, `unknown` shows `?`. — PASS 2026-12-28 18:39 auto: all cards ? and all scan tasks unknown, they agree; no overlap or clear task existed. First restart was won by the animeless copy of 0.45.0, a second one by this checkout

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t1343_3** id=2026-12-27T20:44:06Z.ba6a90d4205a054fd437887e from=t1343_3 from_verified=yes at=2026-12-27T20:44:06Z base=fb33bd70abc398344eda24eb323c776f80e5d9f7 base_branch=main dirty=yes host=omg16
>
> | Advisory: t1343_3 landed as fb33bd70a, and its final look differs from the t1343_3 items in your checklist.
> | 
> | What changed against the checklist:
> | - The key for the details is `O` (capital), not `w`.
> | - Unknown is a dim `?`, not `~`.
> | - There is no "clear mark": a confirmed clear shows nothing at all. So the item "both rows show the clear mark" would now expect the `?` or arrow to disappear.
> | - Levels: yellow `⇄` = 1 shared file, orange `⇄⇄` = 2 or 3 files or a shared directory, red `⇄⇄⇄` = 4 or more. The peer's ID follows, with `+N` when more tasks overlap, for example `⇄⇄ t2631+1`.
> | - The mark ends the last line of the card, at the right edge. It is on the phase line when the card has one, otherwise on the title, and on the name line only when the task has no readable title. The "12 cells of the agent name" item matters only in that last case.
> | - The bar's `2⇄` needs `tmux.minimonitor.session_bar: true`. The bar is off by default.
> | 
> | Timing that I measured in a real minimonitor on a private tmux server: a new overlap appeared after about 5 s. After an unapproved plan change the `?` came after about 15 s with the shared status server and about 25 s without it. After re-approval the mark cleared in about the same times.
> | 
> | Before testing by hand:
> | - A status server that was already running before the update needs `ait monitor --restart-server` once. Until then each minimonitor scans for itself.
> | - Almost every card shows `?` at present, because one running task without an approved list is enough to prevent "clear". The two end-to-end items need a scratch project without other running tasks.
> | - Any edit to an approved plan, including added notes, turns its mark to `?` until it is approved again.
> | 
> | Test modules: `tests/test_minimonitor_claims_mark.py` and `tests/test_minimonitor_row_budget.py`. The docs are in `website/content/docs/tuis/minimonitor/reference.md`, section "File overlaps".

> **👁 note:read** id=2026-12-28T16:27:17Z.819513c2bc5b4c2a982f584b by=t1343_4 at=2026-12-28T16:27:17Z mode=explicit ids=2026-12-27T20:44:06Z.ba6a90d4205a054fd437887e

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:workflow_done** run=2026-12-28T16:40:25Z status=pass attempt=1 type=human
>
> Note: archival:arc_fb153eeff4c706d5
