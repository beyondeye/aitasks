---
title: "Risk Evaluation"
linkTitle: "Risk Evaluation"
weight: 79
description: "Opt-in planning step that assesses code-health and goal-achievement risk, then offers mitigations as spawned follow-up tasks or inline plan phases"
depth: [intermediate]
---

Risk evaluation has the agent rate a planned change before you approve the plan: how likely the change is to hurt the codebase, and how likely the plan is to miss what you asked for. The agent writes both levels into the plan and offers to mitigate each risk it finds, either as a separate task or as an extra phase of the plan.

## Turn it on

Risk evaluation is a [gate]({{< relref "/docs/concepts/gates" >}}) named `risk_evaluated`. It runs at the end of planning when both of these hold:

- The task declares the gate. When the task has its own `gates:` field, that field decides, and an empty `gates: []` declares nothing. A task without the field takes the `default_gates` list of the profile you pick it with.
- The profile you pick the task with allows the gate. A profile allows the gates listed in its `rendered_gates`, or in its `default_gates` when it does not set `rendered_gates`.

A task that declares `risk_evaluated` gets no risk evaluation under a profile that does not allow it. Of the shipped profiles, `fast` declares and allows the gate, so every task you pick with `fast` that goes through planning is evaluated unless its own `gates:` field leaves `risk_evaluated` out. A [manual-verification]({{< relref "/docs/workflows/manual-verification" >}}) task skips planning, and picking it keeps only `build_verified`, `tests_pass` and `lint` in its enforced gates, so `risk_evaluated` is dropped even when the task declares it. The `default` profile sets neither list and `remote` sets `rendered_gates: []`, so neither of them runs risk evaluation, whatever a task declares.

To turn it on in your own profile:

1. Run `ait settings`, press **p** for the Profiles tab and select the profile. In the **Gates** group, set `default_gates` to `risk_evaluated`, then press **w** to save. In the profile file the same setting reads:

   ```yaml
   # aitasks/metadata/profiles/careful.yaml
   name: careful
   description: Interactive workflow with risk evaluation
   default_gates: [risk_evaluated]
   ```

   If the profile also sets `rendered_gates`, add `risk_evaluated` to that list too.
2. Pick a task with the profile, for example `/aitask-pick 42 --profile careful`. At the end of planning, before you approve the plan, the agent adds the risk section described below.
3. To leave one task out, give it its own `gates:` field without `risk_evaluated`, such as `gates: []`.

Tasks that the workflow creates through its batch task creation, such as follow-up and child tasks, get the profile's `default_gates` written into their own `gates:` field. Tasks created for a cross-repo split get none. For a manual-verification task, creation keeps only `build_verified`, `tests_pass` and `lint` from that list, so `risk_evaluated` is dropped while a gate such as `tests_pass` stays and can hold back its archival. When none of the three is in the list, the task gets no `gates:` field. The manual-verification task offered when you split a task or after a commit always gets no `gates:` field. A manual-verification task with no `gates:` field uses the `default_gates` of the profile you pick it with, limited to those three gates.

If you change a task's `gates:` field after it is picked, the field is enforced as written, with no profile or manual-verification filter, so a gate in it can then hold back archival. This lasts until the task is picked again or the field is set back to what it was when the task was picked.

The gate also checks the result: a task whose enforced gates include `risk_evaluated` cannot be archived until its plan has a `## Risk` section and both risk levels are set on the task. [`ait gates run`]({{< relref "/docs/commands/gates" >}}#ait-gates-run) runs that archival check. If picking a task warns that `risk_evaluated` has no verifier, the project's gate registry lacks the entry that tells the framework how to check the gate: run [`ait gates sync-registry`]({{< relref "/docs/commands/gates" >}}#ait-gates-sync-registry).

A task that reuses an existing plan without a `## Risk` section is held back too. Pick such a task with a profile that enforces the gate and takes the task back into planning. One option is a profile that sets no `plan_preference` (for a child task, neither `plan_preference` nor `plan_preference_child`), so you are asked about the existing plan and can choose **Verify plan** or **Create plan from scratch**. The other is a profile that sets the preference to `create_new`. A `verify` preference is not enough, because it skips planning when the plan already has a recent verification. A task that is still being implemented when you pick it again can resume where it stopped, from the checkpoints its profile recorded. When it resumes at implementation or after it, planning is skipped and the options above do not apply; when it resumes at planning, they do. A plan approved with **Approve and stop here** returns the task to `Ready`, so picking it again goes through planning as described above.

The keys and their rules are on [Execution Profiles]({{< relref "/docs/skills/aitask-pick/execution-profiles" >}}).

## The two risk dimensions

Each dimension gets its own `high`, `medium` or `low` level, and there is no combined score:

- **Code-health risk** (`risk_code_health`): the stability, quality, maintainability and blast radius of the planned change.
- **Goal-achievement risk** (`risk_goal_achievement`): whether the planned approach will deliver what the task asks for. It covers whether the approach holds up, whether it meets every requirement, and whether it is feasible.

A small, well-isolated edit can carry low code-health risk and still high goal-achievement risk, because it may not fully solve the stated problem.

## The `## Risk` plan section

The agent appends a `## Risk` section to the [plan file]({{< relref "/docs/concepts/plans" >}}), with one subsection per dimension headed by its level:

```markdown
## Risk

### Code-health risk: medium
- New shared helper touched by three call sites · severity: medium · → mitigation: t512

### Goal-achievement risk: low
- None identified.
```

Each bullet names one risk and its severity, and, once you have decided on a mitigation, where that mitigation lives.

After you approve the plan, the two levels are written to the task's `risk_code_health` and `risk_goal_achievement` fields. They are for display only and do not change how tasks sort. `ait ls -v` prints them, and the board shows them read-only in the task detail (see the board's [task metadata fields]({{< relref "/docs/tuis/board/reference" >}}#task-metadata-fields)). The fields are defined in the [Task File Format]({{< relref "/docs/development/task-format" >}}).

## Decide on the mitigations

For each risk worth acting on, the agent proposes a mitigation and asks you how to handle it. Nothing is created or added to the plan until you confirm. You can accept every recommendation at once, choose for each mitigation, or decline them all. The agent proposes each mitigation to run before or after the work; for each one, you choose to spawn it as a task at that timing, inline it as a phase of the plan at that timing, or drop it:

- **Spawn as "before" task:** a separate task that the original task depends on. When it is created, the original returns to `Ready`, shows as Blocked in `ait ls` until the mitigation lands, and the session ends. Implement the mitigation first, then pick the original again.
- **Spawn as "after" task:** a follow-up task created once the original work is committed. It blocks nothing, and the original task goes on to archival.
- **Inline as pre-phase or post-phase:** the mitigation becomes a named step in the plan itself, before or after the implementation steps. No task is created, and the mitigation lands with the original work in the same session.

The agent recommends inlining a mitigation that is low-risk to fold into the task and adds little to it, and spawning one that could reshape the plan or would grow the task a lot. You decide either way; the recommendation only sets the order of the options. Inlining a small mitigation saves a whole extra task lifecycle, and leaves behind no Blocked task that is easy to forget. An inline phase is part of the plan, so the [shadow agent]({{< relref "/docs/workflows/shadow-agent" >}})'s challenge of the plan (`>pc`) and its [implementation review]({{< relref "/docs/workflows/shadow-agent" >}}#review-the-implementation) (`>i`) cover it, which they do not do for a spawned task. After you confirm an inline mitigation, the agent rates the enlarged plan once more, so the recorded levels describe the plan you approve.

Spawned mitigations are listed in the original task's `risk_mitigation_tasks` field. Inline mitigations are not, because they ship with the task.

## Re-verification after a mitigation lands

A "before" mitigation changes the code under the original task's plan. When a mitigation listed in the task's `risk_mitigation_tasks` is archived after the plan was last verified, a profile with `plan_preference: verify` re-verifies the plan on the next pick of the original task, even when a recent verification would let it skip. A pick with no plan preference recommends **Verify plan**. A profile set to `use_current`, such as `fast` for a parent task, still reuses the plan. Inline mitigations do not trigger this re-verification: they are not listed in `risk_mitigation_tasks`, and they land in the same session as the plan they belong to.

## Details

The plan records every mitigation you confirm in a `### Planned mitigations` block inside its `## Risk` section, one line per mitigation with its timing (`before`, `after`, `pre-phase` or `post-phase`). An inline mitigation also becomes a step block in the plan: `### Pre-phase (risk mitigations)` before the first implementation step, or `### Post-phase (risk mitigations)` after the last one, each step labelled with the mitigation's name.

The recommendation comes from two levels the agent estimates for each mitigation, `low`, `medium` or `high`, and records on its line:

- `inline_risk`, the risk of folding the mitigation into the task, judged by how separable it is. An independently verifiable, bounded addition such as a characterization test is `low`; work that could reshape the plan, such as a spike to test the approach, is `high`.
- `added_complexity`, how much the mitigation grows the task, judged against the plan's own scope. The same mitigation can be `low` on a large plan and `high` on a small one.

When both are `low`, the agent recommends inlining. When either is `high`, it recommends spawning a task. Any other combination is a judgement call that leans towards spawning.

## See Also

- [Follow-Up Tasks]({{< relref "/docs/workflows/follow-up-tasks" >}}): every automatic follow-up flow in one place
- [Gates]({{< relref "/docs/concepts/gates" >}}): what a gate is and how its enforcement is derived
- [`ait gates`]({{< relref "/docs/commands/gates" >}}): the command that runs the `risk_evaluated` check
- [Plans]({{< relref "/docs/concepts/plans" >}}): where the `## Risk` section lives
- [Execution Profiles]({{< relref "/docs/skills/aitask-pick/execution-profiles" >}}): the `default_gates` and `rendered_gates` keys
- [Task File Format]({{< relref "/docs/development/task-format" >}}): the `gates`, `risk_code_health`, `risk_goal_achievement` and `risk_mitigation_tasks` fields
