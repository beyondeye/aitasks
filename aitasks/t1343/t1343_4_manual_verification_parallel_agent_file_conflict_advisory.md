---
priority: medium
effort: medium
depends: [t1343_3]
issue_type: manual_verification
status: Ready
labels: [verification, manual]
verifies: [t1343_1, t1343_2, t1343_3, t1343_5]
premise_baseline: 10ce1cce01bc79f243293d9eb8ce979e052c076f @ 2026-12-18 12:53
anchor: 1343
followup_kind: manual_verification
created_at: 2026-12-18 12:53
updated_at: 2026-12-24 15:16
---

## Manual Verification Task

This task is handled by the manual-verification module: run
`/aitask-pick <id>` and the workflow will dispatch to the
interactive checklist runner. Each item below must reach a
terminal state (Pass / Fail / Skip) before the task can be
archived; Defer is allowed but creates a carry-over task.

## Verification Checklist

- [ ] [t1343_1] `bash tests/run_all_python_tests.sh --test-dir tests` restricted as needed, or run `tests/test_file_claims.py` directly; `bash tests/test_claims_cli.sh`; `bash tests/test_gate_codex_approvals.sh` (the projection refactor must not change it); `shellcheck .aitask-scripts/aitask_claims.sh`.
- [ ] [t1343_1] On the real repository: `./ait claims scan` finishes in under 1 s and prints one `TASK:` line per locked task and a `SCAN:` line. Expect mostly `unknown`, since today's plans carry no list.
- [ ] [t1343_2] `bash tests/test_claims_workflow.sh`, `bash tests/test_gate_codex_approvals.sh`, the existing `aitask_task_commit.sh` and archive tests, `./.aitask-scripts/aitask_skill_verify.sh`, the golden tests, `shellcheck .aitask-scripts/aitask_*.sh`.
- [ ] [t1343_2] In `website/`: `python3 check_links.py --build`.
- [ ] [t1343_2] By hand: commit a plan with a list through `aitask_task_commit.sh`, then `./ait claims show <id>` shows the entries as `proposed`; after the Checkpoint stamp they are `approved`.
- [ ] [t1343_3] `bash tests/run_all_python_tests.sh --test-dir tests` (or the two test modules directly), including the row budget test at width 40.
- [ ] [t1343_3] In `website/`: `python3 check_links.py --build`. Consider whether a docs screenshot marker is needed (`aidocs/framework/docs_screenshots.md`).
- [ ] [t1343_3] By hand: with two live tasks approved on the same file, both rows show `⇄`, the bar shows `2⇄`, and `w` names the file.
- [ ] [t1343_3] End to end, with no other overlapping or unverified live peers: remove the shared file from one plan and commit without approval; both rows turn ~.
- [ ] [t1343_3] End to end: approve the revised plan through the Checkpoint; after the next successful refresh both rows show the clear mark.
- [ ] [t1343_3] A minimonitor row at width 40 still shows at least 12 cells of the agent name with the mark present.
- [ ] [t1343_2] An unexpected file recorded with `ait claims add` leaves the plan file unchanged and shows to a peer as proposed.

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
