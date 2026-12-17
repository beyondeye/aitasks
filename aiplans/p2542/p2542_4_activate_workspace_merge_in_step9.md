---
Task: t2542_4_activate_workspace_merge_in_step9.md
Parent Task: aitasks/t2542_merge_workspace_publish_without_clean_root.md
Sibling Tasks: aitasks/t2542/t2542_1_*.md, aitasks/t2542/t2542_2_*.md, aitasks/t2542/t2542_3_*.md
Archived Sibling Plans: aiplans/archived/p2542/p2542_*_*.md
Base branch: main
Output branch: main
---

# t2542_4 — activate the workspace merge in Step 9

Design: parent plan `aiplans/p2542_merge_workspace_publish_without_clean_root.md`,
sections **Broker flow**, **When the user must decide** and **t2542_4**.

## Steps

### 1. `SKILL.md` Step 9 worktree merge

Edit `.claude/skills/task-workflow/SKILL.md`:

1. Use `begin --workspace`.
2. Run gates and the build from the workspace.
3. Commit repairs in the workspace, and re-verify after each one.
4. Wrap every verification round in `verify-begin` / `verify-end`.
5. Finish with `publish` → `cleanup` → `finish`.

The outcomes:

- **In-flight exits:** state that `main` was not changed.
- **Parked:** list the exact root files to commit, and the `resume` command.
- **`RECOVERY_NEEDS_USER`:** show the evidence and ask the user to pick among the
  allowed resolutions only. The agent never picks one itself, and
  `keep-reversal` is never the recommended option.

Re-entry Routing must also recognise a parked merge.

### 2. `merge-broker.md`

- The carried state gains `parked`.
- Update the release-decision table.
- Update the repair section: repairs are committed in the workspace.
- Update the recovery ladder.

### 3. Other procedures and docs

- `merge-target-sync.md`, `crash-recovery.md`, `build-verification.md`.
- `website/content/docs/development/merge-mutex.md`, then run
  `python3 check_links.py --build` (in `website/`).

### 4. Regenerate everything derived

- Regenerate the goldens.
- Re-render the tracked headless prerenders with the render helper: the
  `task-workflow-remote-` trees under `.claude/`, `.opencode/` and `.agents/`.
  Never edit them by hand.
- Run `./.aitask-scripts/aitask_skill_verify.sh`.
- No port tasks.

### 5. `[activation_dogfood]` (post-phase, before commit)

In a scratch clone with a dirty root, run the rendered Step 9 flow for these four
scenarios:

1. a clean merge;
2. parked on overlap, then resumed;
3. the target advances during verification;
4. the publisher is killed mid-publish.

For each run, record the verdict sequence and the root's state before and after,
in this plan's Final Implementation Notes. **Do not land the activation unless
all four end in the documented state.**

## Verification

Run:

- `bash tests/test_merge_broker_rendered_verdicts.sh`
- `bash tests/test_skill_render_task_workflow.sh`
- re-entry tests
- `bash tests/test_merge_lock_broker.sh`
- `bash tests/test_merge_lock_concurrency.sh`
- `./.aitask-scripts/aitask_skill_verify.sh`
- `website/check_links.py --build`

The four dogfood runs above are also part of verification.

## Risk

### Code-health risk: medium
- Step 9 is used by every worktree task, so a wiring mistake stops all merges · severity: medium (residual) · → mitigation: inline post-phase activation_dogfood

### Planned mitigations
- timing: post-phase | name: activation_dogfood | type: test | priority: high | effort: medium | inline_risk: low | added_complexity: medium | addresses: a Step 9 wiring mistake stops all merges | desc: drive the full new Step 9 flow in a scratch clone with a dirty root before activation lands
