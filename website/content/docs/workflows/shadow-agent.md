---
title: "Shadow Agent"
linkTitle: "Shadow Agent"
weight: 83
description: "Launch an advisory companion agent that reads a running agent's output, explains it, helps with prompts and plans, reviews the implementation, diagnoses failures, and spawns skill-learning sessions"
depth: [intermediate]
---

Launch a shadow agent when you want help following a coding agent at work: what it is doing, how to answer the question it is waiting on, whether its plan holds up, and whether the code it wrote does what the plan said. The shadow reads the followed agent's screen and answers you in plain words. It never types into that agent's pane, so you still answer every prompt and approve every plan. For what a shadow is, see the [Shadow agent]({{< relref "/docs/concepts/shadow-agent" >}}) concept page; every capability and rule is on the [`/aitask-shadow`]({{< relref "/docs/skills/aitask-shadow" >}}) skill page.

## Launching a shadow

1. Pick the agent to follow: focus its card in the [minimonitor]({{< relref "/docs/tuis/minimonitor" >}}) beside it, or select it in the pane list of [`ait monitor`]({{< relref "/docs/tuis/monitor" >}}).
2. Press **e**. Press **E** instead to choose the code agent and model first; cancelling that dialog launches nothing.

The shadow opens as a pane to the right of the followed agent, in the same tmux window, or in a window of its own if you change that under [Configuration](#configuration). Launching from monitor keeps your focus in monitor, and monitor's [shadow preview column]({{< relref "/docs/tuis/monitor/reference" >}}#zone-model) shows the new shadow. Only one shadow runs per followed agent, and a second **e** on the same agent is refused. The shadow never appears in the agent list, and it closes when the agent it follows exits. The per-TUI steps are on [minimonitor's]({{< relref "/docs/tuis/minimonitor/how-to" >}}#how-to-launch-a-shadow-agent) and [monitor's]({{< relref "/docs/tuis/monitor/how-to" >}}#how-to-launch-a-shadow-agent) how-to pages.

## Ask for what you need

The shadow starts by listing what it can do, then waits. Ask in your own words, or type a shortcode anywhere in your message, with its `>`:

- `>e`: explain what the agent is doing, or what a message on screen means.
- `>q`: help you decide what to do now, in a short answer; `>qd` compares the options with their pros and cons.
- `>t`: the task in plain words, saved so the next `>t` shows it again; `>tr` writes it again.
- `>pd`, `>px`, `>pc`, `>ps`, `>pa`: the plan's design trade-offs, the plan explained for a non-expert, a challenge of the plan, Socratic questions about it, or the assumptions it rests on. Use these before you approve a plan.
- `>pt`: judge the whole plan against your own priorities and get one message to give the agent (see [Check the whole plan against your priorities](#check-the-whole-plan-against-your-priorities)).
- `>i`: review the code the agent wrote (see [Review the implementation](#review-the-implementation)).
- `>ap`: when a Codex agent asks you to approve a command, explain what the approval does and whether a narrow rule could approve it for good. A rule worth saving is shown and checked, and you save it by running the command the shadow prints. See [Command approvals]({{< relref "/docs/skills/aitask-shadow" >}}#command-approvals-ap).
- `>d`: diagnose the errors or retries the agent is stuck on in a workflow skill or helper script. For the concerns you pick, it offers to start [`/aitask-explore`]({{< relref "/docs/skills/aitask-explore" >}}) so each bug becomes its own task.
- `>l`: learn a reusable skill from what the agent just did. After you confirm, it opens a learner agent running [`/aitask-learn-skill`]({{< relref "/docs/skills/aitask-learn-skill" >}}) in a new window, and the shadow stays free for advice.
- `>?`: show the list again.

For example, `>pc focus on the migration` challenges the plan with attention on its migration steps. A code you only mention ("what does `>l` do?") gets an answer in words and runs nothing. The full shortcode list and its rules are in [Shortcodes]({{< relref "/docs/skills/aitask-shadow" >}}#shortcodes).

The shadow knows the screen only as it was at its last read, and the agent keeps working. Type `>f` to make it read again. After each read it offers whatever looks useful, such as `>q` when a question is waiting for you. An offer never runs anything, and `>t`, `>tr`, `>pd`, `>pt`, `>d` and `>l` are never offered: ask for those yourself.

To review again after the agent has revised, type `>r` for a new round of the last review, or `>rpc`, `>ri`, `>rpa` or `>rd` to name the review. In minimonitor, **L** asks for the next round each time the agent settles; see [How to Run the Auto-Recheck Loop]({{< relref "/docs/tuis/minimonitor/how-to" >}}#how-to-run-the-auto-recheck-loop). From the second round on, the shadow opens with a short **Where this is heading** summary of what the rounds have changed and whether the work is on track, drifting or getting over-built.

## Check the whole plan against your priorities

Use this when the plan seems bigger or more complex than what you need, including after a review said it was on track.

1. In the shadow, type `>pt` followed by what matters to you, in order: `>pt simplicity first, then maintenance`. You can also just ask "is this whole plan overengineered for what I need?". Without priorities, the shadow proposes a short list and asks you once to keep or change it.
2. Read the answer. It rates the plan on each priority (strong, weak, mixed or unknown), checks separately that the task's requirements are still met, and may point out where earlier review rounds made the plan grow. When a change is worth asking for, it ends with one message for the agent.
3. If the shadow warns that the plan is an unsaved draft, copy the plan file somewhere private outside the working tree, check its SHA-256 against the digest the shadow printed, and keep the answer. Without that copy, a later comparison can check only what the answer recorded.
4. Copy the message, edit it if you like, and paste it into the agent yourself. Nothing is sent for you.
5. When the agent has revised the plan, type `>pt` again. The shadow compares the new plan against the same priorities and says what improved, what got worse and what is still open. Ask for a new message if you want one. Give it your saved copy for a full comparison.

`>pt` adds no concerns to the picker and no review round. The details are under [Targeted plan review]({{< relref "/docs/skills/aitask-shadow" >}}#targeted-plan-review-pt).

## Review the implementation

Ask for an implementation review once the agent has written the code, typically when it asks you to review its changes and before you approve **Commit changes**. At that moment the agent has not yet written the plan's Final Implementation Notes, which explain its deviations from the plan; the shadow says so and checks the code against the plan directly.

1. In the shadow, type `>i` with a tier digit, or name the tier in words:
   - **Quick** (`>i1`): a fast scan of the changed lines for obvious bugs, at most 4 findings.
   - **Default** (`>i2`): one full adversarial pass over the code, the plan and its risks.
   - **Advanced** (`>i3`): the recommended review, which checks the change from several angles and verifies each finding, at most 8.
   - **Deep** (`>i4`): the widest search, at most 15 findings.

   Add a focus in the same message if you want one: `>i3 only the error handling` runs an Advanced review of the error handling. A plain `>i` or "review the implementation" uses the tier your profile sets in `shadow_impl_review_tier` (see [Configuration](#configuration)); without it, the shadow asks which tier you want and recommends Advanced.
2. Read the scope line the shadow prints first. It reviews the task's commits together with staged, unstaged and new files. When the checkout holds other tasks' work too, it leaves that work out, and lists findings on files it is unsure about separately, as information only.
3. Read the findings. They come blocking first, then follow-up, then informational. Each one says what fixing it would improve, what it would cost in simplicity or other qualities, and how much effort it takes, and ends with an **In plain words** line. Anything a tier's limit left out is counted at the end.
4. Forward the findings you want to the agent (next section). Once it has revised, type `>r` (or `>ri3` to pick the tier again) for a new round.

How each tier works and how findings are classified is on the skill page, under [Implementation review]({{< relref "/docs/skills/aitask-shadow" >}}#implementation-review) and [Findings]({{< relref "/docs/skills/aitask-shadow" >}}#findings).

## Forward or reject the shadow's concerns

A challenge of the plan (`>pc`), an assumptions check (`>pa`), an error diagnosis (`>d`) and an implementation review (`>i`) each end with a list of concerns you can pass to the agent without retyping them.

1. Press **c** in minimonitor or monitor. Both TUIs also tell you when the shadow has raised fresh concerns.
2. Find each concern by its number, which is the same in the shadow's explanation and in the picker, and mark it: **Space** to forward it, **r** to reject it, **t** to spin it off into its own draft task. Each row shows what the concern would improve and what it would cost; use that to decide. Press **e** if you want to edit the text before it is copied.
3. Press **Enter** to confirm. The concerns you marked to forward are copied to your clipboard with a short request to verify and address them. Paste them into the agent yourself.

Nothing is copied or saved until you confirm, and **Esc** discards your marks. A concern you reject or spin off is recorded for the task, and the shadow stops raising it in later rounds, even reworded; it tells you how many it held back. Press **R** in the picker to see what is recorded and bring an entry back. Spun-off concerns become draft tasks in `aitasks/new/`; finalize the ones you want with `ait create`. The picker's rows, keys and messages are listed in [The shadow concern picker]({{< relref "/docs/tuis/monitor/reference" >}}#the-shadow-concern-picker), and the steps per TUI are on [minimonitor's]({{< relref "/docs/tuis/minimonitor/how-to" >}}#how-to-pick-shadow-concerns) and [monitor's]({{< relref "/docs/tuis/monitor/how-to" >}}#how-to-pick-shadow-concerns) how-to pages.

When the concerns are right but ask for too much, type `>ct` in the shadow's pane before you pick. The shadow looks for cheaper alternatives, recommends one per concern, and prints the list again for the same picker. To turn down an expensive remedy and keep the problem open, forward the cheaper row instead; **r** rejects the whole concern. The row ids and tags are explained under [Cost-benefit triage]({{< relref "/docs/skills/aitask-shadow" >}}#cost-benefit-triage). With minimonitor's auto-recheck loop armed, `>ct` is sent for you after a costly review, so you only wait for the answer.

## Advisory only

The shadow never sends keystrokes or answers into the followed agent's pane, not even an answer it just suggested. Forwarded concerns reach the agent only when you paste them. The shadow is an ordinary coding agent with its usual tools: staying out of the followed pane is a rule of its skill, and no sandbox enforces it.

## Configuration

These settings control the shadow, all editable in [`ait settings`]({{< relref "/docs/tuis/settings" >}}):

- **Placement**: `tmux.shadow_same_window` (Tmux tab). `true` (the default) opens the shadow as a pane in the followed agent's window, `tmux.shadow_pane_width` columns wide (60 by default); `false` opens it in its own window.
- **Automatic triage**: `tmux.shadow_loop_auto_triage` (Tmux tab). `true` (the default) lets minimonitor's [auto-recheck loop]({{< relref "/docs/tuis/minimonitor/reference" >}}#automatic-triage) also ask for cheaper alternatives after a costly review; `false` limits the loop to rechecks.
- **Agent and model**: the `shadow` row on the Agent Defaults tab selects which coding agent and model the shadow runs as. It can be a lighter, faster model than the agent it watches.
- **Default implementation-review tier**: `shadow_impl_review_tier` in an [execution profile]({{< relref "/docs/concepts/execution-profiles" >}}) (Profiles tab, "Shadow Review" group). Set it to `quick`, `default`, `advanced` or `deep` to skip the tier question for a plain "review the implementation"; leave it unset to be asked.

  The shadow reads the key from the `default` profile, unless `default_profiles.shadow` names another one in `aitasks/metadata/userconfig.yaml` (just you) or `aitasks/metadata/project_config.yaml` (the whole team); `userconfig.yaml` wins when both set it. So you can set the key in the `default` profile with no mapping, or point the shadow at a profile that already sets it. The shipped `default` profile leaves the key unset, and the shipped `fast` profile sets `shadow_impl_review_tier: advanced`, so these two lines are all it takes to get Advanced reviews without a question:

  ```yaml
  default_profiles:
    shadow: fast
  ```

---

**Next:** [Explain]({{< relref "/docs/workflows/explain" >}}) — use code evolution history to rebuild understanding of why code exists.
