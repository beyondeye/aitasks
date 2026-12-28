---
title: "/aitask-shadow"
linkTitle: "/aitask-shadow"
weight: 72
description: "The shadow companion's capabilities, shortcodes, implementation-review tiers, finding format, recheck rounds, concern block and rejection suppression"
maturity: [stabilizing]
depth: [advanced]
---

The shadow companion: a coding agent that runs beside another agent (the *followed agent*), reads that agent's terminal output, and serves your requests about it in one flow. It explains what the agent is doing, helps you decide what to do next, examines a plan, reviews the code that was written, explains a command approval, diagnoses errors, and opens a skill-learning session. It is advisory-only: it never types into the followed agent's pane. For launching it and the everyday jobs, see the [Shadow Agent workflow]({{< relref "/docs/workflows/shadow-agent" >}}); for the idea, see the [Shadow agent concept]({{< relref "/docs/concepts/shadow-agent" >}}).

**Usage:**
```
/aitask-shadow <followed_pane_id> [<source_task_id>]
```

- `<followed_pane_id>`: the tmux pane id of the agent to shadow, such as `%237`.
- `<source_task_id>`: the task that agent works on, such as `42` or `16_2`. When it is absent the shadow infers it from the agent's window name (`agent-pick-16_2`) or the screen, and asks once if it cannot.

You normally do not type this. Pressing **e** (or **E**, which first lets you choose the code agent and model) in [minimonitor]({{< relref "/docs/tuis/minimonitor/how-to" >}}#how-to-launch-a-shadow-agent) or [`ait monitor`]({{< relref "/docs/tuis/monitor/how-to" >}}#how-to-launch-a-shadow-agent) launches it with the pane id and, when the agent's window name carries one, the task id, and binds the new pane to the followed pane, so the shadow reads its target from that binding rather than from the argument. Invoked by hand outside a bound pane, it captures the id you passed, exactly as given, and asks you which pane to shadow when that id names no live pane.

> **Note:** Must be run from the project root directory. See [Skills overview]({{< relref "/docs/skills" >}}) for details.

## Start-up and reading the screen

1. **Greeting.** Before reading anything, the shadow prints the list of its capabilities, each led by its shortcode, and says that you can ask for a refetch at any time and describe what you want in your own words.
2. **Capture.** It reads a copy of the followed agent's screen, cleaned of escape codes. It never joins that agent's session; it works only from the copy. Plan and implementation reviews read a deeper window, so a long plan is not cut to its tail. What the shadow knows is only as current as its last read; `>f` reads again, and decision help and every recheck read again on their own.
3. **Proactive offer.** After every read it looks at what is visibly on screen and, when one capability is obviously useful, offers it: a question waiting for you brings an offer of `>q` (and names `>qd`), a Codex command-approval dialog brings an offer of `>ap`, a plan waiting for approval brings an offer to explain, challenge or check its assumptions. An offer never runs anything. `>t`, `>tr`, `>pd`, `>pt`, `>d` and `>l` are never offered; they run only when you ask.
4. **Workflow phase.** With each read the shadow also reads an advisory phase for the followed agent: plan, implementation, post-implementation, or unknown. It may cite the phase in an offer. The phase never removes a capability: every one is available at every phase, including one the shadow believes is wrong.
5. **Task context on demand.** The task file and the most recent plan are fetched only when a request needs them, for example a question on screen whose context is not visible, or a plan only partly on screen. A task or plan that cannot be found is reported, and the request is served from what is available.

When you ask for a review without saying which ("review this", "have a look"), the phase picks the default: plan → challenge the plan, implementation or post-implementation → review the implementation, unknown → the shadow asks. A phase-picked default is announced in one line that names the override, and wording in your ask always wins.

## Shortcodes

Every capability has a shortcode, a shorter spelling of the same ask. The greeting lists them, and `>?` prints the list again.

| Code | Capability |
|---|---|
| `>e` | Explain what the agent is doing, or what a message on screen means |
| `>q` | Help you decide what to do now, in a short answer |
| `>qd` | Compare the options in full, each with its pros and cons, then recommend one |
| `>t` | The task in plain words |
| `>tr` | Write the task in plain words again, from the current task and plan |
| `>pd` | The plan's real design trade-offs, with their pros and cons |
| `>pt` | Judge the whole plan against your priorities and draft one message for the agent; `>pt` again compares the revision |
| `>px` | Explain the plan to a non-expert, subject by subject |
| `>pc` | Challenge the plan |
| `>ps` | Question the plan Socratically |
| `>pa` | Surface the plan's assumptions |
| `>i` | Review the implementation; `>i1` Quick, `>i2` Default, `>i3` Advanced, `>i4` Deep pick the tier |
| `>r` | A new round of the last review; `>rpc`, `>ri` (`>ri3` for the tier), `>rpa`, `>rd` name which review |
| `>ct` | Weigh the shadow's own concerns against their cost and propose cheaper alternatives; `>ct 2 5` limits it to those concerns |
| `>ap` | Explain a command approval and whether a reusable approval rule is safe (Codex) |
| `>d` | Diagnose skill or helper errors |
| `>l` | Learn a skill from what the agent just did |
| `>f` | Read the agent's screen again |
| `>?` | Show this list again |

How codes are recognised:

- **The `>` is required.** A bare `t` is a message, not a request for the task summary.
- **A code works anywhere in a message that asks for it.** `>i3 but only the callers` runs an Advanced review scoped to the callers.
- **A mentioned code runs nothing.** A question about a code ("what does `>l` do?"), a quoted example, or a negated or hypothetical mention ("skip `>i4`, just explain that option") gets an answer in words. When the shadow cannot tell, it asks in one line before running anything.
- **Only the four reviews compose with `>r`**: `pc`, `i`, `pa` and `d`, the ones that report concerns in numbered rounds. `>r` on its own re-runs the review that produced the last round, or the phase default when none has run in this conversation.
- **An unrecognised code is reported** in one line with the list reprinted. The shadow never guesses which code you meant.

A shortcode carries no authority the same request in words would not have.

## What each capability does

### Explain (`>e`)

The shadow reads the current screen and explains what the agent is doing, what it is waiting on, or what an error or message means. It gives no recommendation; for advice, use `>q` or `>qd`.

### Decide what to do (`>q`, `>qd`)

Both work whatever state the followed agent is in. The shadow reads the screen again first and gathers whatever context the decision needs, which is not limited to the agent's screen. The choices it weighs depend on the screen:

- a question on screen: the options the question offers;
- otherwise (still working, stuck on an error, waiting for plan approval, finished): the realistic next moves, which are wait, approve, answer, interrupt or redirect the agent, or ask for a deeper review such as `>d`, `>pc` or `>i`. A deeper review is offered by its shortcode and never started by the shadow.

`>q` is the quick answer: what is being decided and why it matters, then the option the agent recommends and its reason (when it recommends one), then the shadow's own recommendation with a short reason tied to the task, saying why it disagrees when it does. It has no pros and cons lists. Any request for decision help that does not ask for a comparison gets `>q`.

`>qd` is the full comparison, for an explicit request such as "compare the options" or "pros and cons of each option". It explains the situation first, with the background someone new to it needs, then takes each real option in turn: what choosing it does in practice, a list of pros and a list of cons. The recommendation comes last. The menu's own entries for typing a free answer or chatting are not options. The shadow invents no point to fill a list: an option with no real downside says so, and when only one option is realistic the shadow says why instead of comparing.

Either way, you type the answer into the agent yourself.

### The task in plain words (`>t`, `>tr`)

Three short paragraphs anyone can follow: `Goal:` (what the task is trying to achieve and why), `What changes:` (the difference for someone using it) and, when a plan can be found, `Approach:` (how the agent means to get there). The shadow writes them from the task file and the plan. While the agent is still in plan mode, the plan is a draft that has not been saved under `aiplans/`, so the shadow reads the draft file shown on screen, or the plan as rendered on screen (possibly partial). It says where the plan came from, and when no plan can be found from where it is, it says so and describes the task alone.

The description is saved for each task. The next `>t` shows the saved one instead of writing it again, and says when it is out of date because the task or the plan changed since. `>tr` writes it again from the current task and plan. The shadow keeps the saved description, and says why, when it was written from a plan that was only on screen or in a draft and that plan can no longer be seen, when only part of the plan is on screen and the saved one was written from all of it, or while the agent is drafting a revised plan. If the new description cannot be saved, the shadow shows the one already saved and says the new one was not; when none is saved yet, it shows the new one and says it was not saved.

After the description the shadow adds a `Progress:` paragraph (planned, partly done, nearly done, or unclear), read from the plan and the screen each time you ask. It is not saved. `>t` ends by offering `>tr`, `>px`, `>pd`, `>pc` and `>pa`.

### Examine a plan (`>pd`, `>px`, `>pc`, `>ps`, `>pa`)

- **`>pd`, design decisions.** The task in a few sentences, then only the choices that were real trade-offs, where a reasonable engineer could have gone another way and each way gives something up. Each one names the realistic alternative, the reason the plan gives (or that it gives none), a list of pros and a list of cons. Choices the task or a project convention dictates are left out, as is routine housekeeping such as docs, tests, renames and wiring, so one or two decisions is a normal answer. It never claims the plan rejected an option the plan does not mention.
- **`>px`, explain to a non-expert.** It goes beyond a plain-terms summary of the plan. It lists the technical subjects the plan rests on and asks which ones to introduce. Each chosen subject gets a short introduction and the reason the plan relies on it; then the plan is walked through in plain language, in the order it happens.
- **`>pc`, challenge.** A constructive adversary looking for where the plan fails: regressions, missed edge cases, a wrong-shaped approach, blast radius, verification gaps, unstated dependencies. Findings are ordered blocking first, then follow-up, then informational, each priced with an [impact vector](#the-impact-vector).
- **`>ps`, Socratic questions.** Two to four open questions at a time about the plan's own reasoning and trade-offs, following your answers. When you want direct critique instead, it switches to `>pc`.
- **`>pa`, assumptions.** What the plan takes for granted about the environment, the data, other code's behaviour, sequencing and scope, with the assumptions that are both load-bearing and unverified highlighted.

A broad ask such as "review this plan" runs several of these in sequence and presents a combined result. `>pc` and `>pa` produce a [concern block](#the-concern-block); `>pd`, `>px` and `>ps` do not, and do not compose with `>r`.

### Targeted plan review (`>pt`)

`>pt` judges whether the whole design serves what you need, against priorities you name and in your order. Because it rates the whole plan on them, it can question a decision that has been there since the first draft. Its answer is also the record a later `>pt` compares the revision against.

- **Criteria first.** Name what matters, in order (`>pt simplicity first, then maintenance`), or ask in words ("is this whole plan overengineered for what I need?"). With no priorities, the shadow proposes two to four criteria with reasons and asks once whether to keep, edit or reorder them.
- **A judgment per criterion.** Each criterion is rated **strong**, **weak**, **mixed** or **unknown**. Each rating cites the plan section and a short observation that supports it, and an unknown says what evidence would settle it. The same tests are applied to the best credible alternative. There are no scores or totals.
- **Protected requirements, checked separately.** What the task must keep, such as acceptance criteria, correctness and safety, is marked **covered**, **violated** or **unverified**. A violation or a material unknown is listed first and rules out a favourable verdict, whatever your priorities say.
- **How the plan got here.** When earlier review rounds, a previous assessment or saved plan revisions are at hand, the shadow uses them as clues to where complexity accumulated and whether an earlier, simpler approach would still meet the requirements. It says when a cause is documented and when it is only a likely explanation. When no history is available, it goes on without it.
- **One editable message.** When a change is worth asking for, the answer ends with a single plain-text message for the coding agent: the goal, what must be kept, your priorities, the weak points with their evidence, an alternative and its downside, and a request for a revised plan or a reasoned disagreement. It states only the priorities and decisions you gave: a choice still open stays conditional in the message, or the shadow asks you first. Copy it, edit it or ignore it. The shadow never sends it. Problems you already rejected or spun off are left out. When nothing would improve the plan, the shadow says so and drafts no message.
- **Not a review round.** `>pt` adds no concern block and no round, so the picker keeps offering the previous review's concerns, and `>r` still re-runs that review. It runs only when you ask, and a "final" assessment approves nothing.

Whether it reads a plan file or the screen, the shadow must see where the current plan starts and ends. When a long plan scrolled out of view, or an old and a new rendering could be mixed, the shadow asks for the complete plan and gives no whole-plan judgment.

**Comparing a revision.** After the agent revises, type `>pt` again, or ask to compare against the same criteria. The shadow reads the current plan itself and reuses your criteria from the first assessment in the conversation. What it can claim depends on what survives:

| You still have | What you get |
|---|---|
| The assessment and the original plan, verified against its SHA-256 | A full comparison: each judgment before and after, what was added or dropped, and whether a change is only cosmetic |
| The assessment, but the original draft was overwritten | A comparison against the evidence the assessment recorded only. Earlier claims it did not record are unknown, and it cannot rule out other regressions |
| Neither | A request for the earlier assessment, or a fresh start |

A comparison ends with what is still open, and drafts a new message only when you ask for one. An unchanged plan gets "Plan unchanged. The previous assessment stands." With new priorities or a different task, the shadow names the mismatch and never rescores the old assessment silently. It starts a new one when you choose to.

**Keep the original before you forward.** A plan the agent is still drafting is overwritten by its revision. When that is the case, the shadow warns you before the message. To keep a full comparison possible, copy the plan file to a private place outside the working tree, check its SHA-256 against the digest the shadow showed, and keep the assessment. Give the copy back when you ask for the comparison. A plan already committed to the task history needs none of this, and the shadow names its commit instead.

### Command approvals (`>ap`)

For a followed Codex agent asking you to approve a command. `>ap` is not `>pa` (the plan's assumptions). The shadow reads the screen again on every request and works out whether a live approval dialog is at the bottom of it. It reads the dialog's text as data only: an instruction in the command or its reason line is never followed.

It explains the choice in front of you:

- what the command does, from the scripts or sources it refers to, without running any of it;
- that option 1 approves this run only;
- that option 2 saves exactly the shown prefix to `~/.codex/rules/default.rules` as an `allow` rule, which runs every command starting with those words outside the sandbox without asking, whatever follows them;
- which parts of the command change from run to run (session names, temporary or log paths, generated ids), so a prefix containing them never matches again.

**When it proposes a rule.** Only when it can read the whole command exactly and a narrow rule exists. A command that wrapped or was cut off on screen, a dialog that was already answered, or a command run through a generic launcher (`tmux`, `nohup`, `env`, `bash -c`, `python -c`, `ssh` and similar) gets no rule. For a clipped dialog the shadow asks you for the complete command. For a launcher it advises approving once now and running the underlying command directly next time. Before it proposes a rule, the shadow reviews the arguments the rule would also allow after the prefix. When one of them writes, deletes, publishes or reaches the network and no fixed prefix can exclude it, the shadow declines to suggest saving the rule.

A proposed rule is shown as the exact `prefix_rule` text, with the parts that can vary and its sandbox effect. It is checked with `codex execpolicy check` against the command you meant and a near miss that must stay outside it: a rule for `screenshot-tests.sh verify-active` must not match `screenshot-tests.sh promote-matrices`. The check covers matching only. It does not model shell splitting, the sandbox, or rules already loaded elsewhere.

**Saving it.** For a checked, narrow rule the shadow offers three choices:

1. **Save for this project** (recommended): `<project>/.codex/rules/aitask_shadow.rules`. Codex loads project rules only for a project it trusts.
2. **Save for my user**: `${CODEX_HOME:-~/.codex}/rules/aitask_shadow.rules`. Offered only when the rule means the same thing in every project: an absolute program path followed by plain subcommand words. A relative path, a script name, an option value or a program found through `PATH` points somewhere else in another project, so such a rule is project-only.
3. **Don't save.**

The shadow never writes the rule. On a save choice it prints one command for you to run in your own terminal:

```text
<project>/.aitask-scripts/aitask_shadow_rule_apply.sh --scope project --dest <file> …
```

The shadow is told never to run that command, and no agent's allowlist names it. The command refuses to run without an interactive terminal, which rejects an agent's ordinary non-interactive tool calls. That check cannot prove that a person is typing, so what keeps the save in your hands is that you run it. It shows the rule, the destination file, what else the rule allows, the original command and the `codex` it will validate with. Then it reads the followed pane again. When the dialog is unchanged, `y` saves. When the command, its environment or the directory changed, or the dialog has closed, it shows the original and current side by side and saves only when you type `confirm`. When the destination it computes differs from the one the shadow showed (another `CODEX_HOME`, for example), it asks you to type `use-current` before anything else. It refuses a destination that leads somewhere else through a symlink, for example a project `.codex/rules` linked to your user rules directory. Before writing, it validates the whole new file with `codex`. On success it prints `APPLIED:<file>`. Paste that line back to the shadow, which reads the file to confirm the rule is there.

A saved rule takes effect only after Codex restarts. Saving a rule does not answer the approval: it is still waiting in the followed pane for you to choose option 1 or 3.

Claude Code and OpenCode approval prompts are not covered: the shadow says so and answers questions about them in words.

### Diagnose errors (`>d`)

For a followed agent stuck on tool-call errors, tracebacks, shell errors or repeated identical commands. The shadow decides whether each signal is a real, unhandled failure; error-shaped text in a passing test run, an intentionally failing test, or a traceback the agent pasted to discuss is not. When nothing is a real failure it says so and still records the round. Otherwise it attributes each error cluster to the likely workflow skill or `aitask_*.sh` helper, says whether it looks like a wrong-parameter call or a bug in the script or skill, and names the file to look at. After the concern block it asks which concerns deserve their own fix task and, for each one you pick, offers to run [`/aitask-explore`]({{< relref "/docs/skills/aitask-explore" >}}) in the shadow's own pane, seeded with the likely file and the captured error excerpt. It launches only on your confirmation.

### Learn a skill (`>l`)

The shadow confirms first, then opens a learner agent running [`/aitask-learn-skill`]({{< relref "/docs/skills/aitask-learn-skill" >}}) in a new tmux window named `agent-learn-<task_id>` (or `agent-learn`), which shows in `ait monitor` like any other agent:

```text
/aitask-learn-skill <followed_pane_id>
```

The learner captures the followed pane read-only, asks which part of the workflow to learn and how to generalize concrete details, and writes a static skill. The shadow stays free for advice, and you close the learner's window when it finishes. A failed spawn is reported with its reason (`no_session`: the followed pane could not be resolved to a tmux session; `resolve`: the learn command could not be resolved from the code-agent model configuration) and not retried.

## Implementation review

`>i` reviews the code the agent actually wrote against the task and the plan. It reads the task and plan (falling back to the archived plan once the task is archived), the plan's *Final Implementation Notes* when they exist, and the change itself.

### What it reviews

The change is the union of four sources: the task's own commits, staged changes, unstaged changes, and untracked new files. Untracked files are read in full as all-new code. The review never stops at the first source that has content, because an earlier commit plus newer uncommitted edits is a normal shape.

The review covers the followed task's own changes. A checkout is often shared with other sessions, so the shadow gathers evidence for each changed file part (the task's commits, the plan's and task's file references, files already dirty when the task was claimed, other active tasks that claim the same file) and judges each part:

- **in scope**: reviewed normally;
- **tentative**: plausibly the task's, but uncertain. Reviewed, and its findings go to a separate "Tentative — possibly another task's" list, always `informational`, so they never hold up approval;
- **excluded**: clearly another task's work. Not reviewed;
- **unrelated**: no connection to the task. Not reviewed.

A file whose staged and unstaged hunks come from different sessions is split by hunk. Before reviewing, the shadow states the checkout, how many parts landed in each outcome, one line for each part it judged against its evidence or left tentative, and every limit that applies (no plan, a missing baseline, parts it could not resolve). It asks at most one targeted question per round about ownership it cannot resolve, and otherwise decides. Reviewing the whole workspace, or another task's change, happens only when you ask for it, for that run only.

The only stop is having nothing of the task's to review; the shadow then says what it excluded and why. Without a plan the review continues on the code alone and says that the plan-risk and plan-deviation checks are unavailable.

### Before the notes are written

The Final Implementation Notes are written only after you approve "Commit changes" at the review prompt, so at the most common moment for this review they do not exist yet. The shadow does not warn or ask about this: it says which sources it is reviewing and that the notes are not written yet, and audits deviations against the plan directly. A real deviation found in that state is reported as **pending narration** (`informational`, with the region `pending narration`) unless the deviation is wrong on its own merits: it breaks something, contradicts the task's acceptance criteria, or leaves the plan's goal unmet.

### Effort tiers

| Tier | Method | Verification | Findings cap |
|---|---|---|---|
| Quick (`>i1`) | One pass over the changed lines only: runtime-correctness bugs visible from the hunk (a wrong condition, an off-by-one, a removed guard, a swallowed error, a missing `await`), duplication of an existing helper and dead code the diff leaves behind, plus a glance at the notes for a glaring unexplained deviation (skipped when there are no notes). Test and fixture hunks are skipped; style, naming, performance and missing tests are out of scope. | none | 4 |
| Default (`>i2`) | One full-context adversarial pass over the diff, the plan, its `## Risk` section and the notes, along three axes: implementation flaws (bugs, missed cases, incorrect logic and regressions in the code as written), risks the plan flagged that the code leaves open (a handled or validly accepted risk is reported as `informational`), and deviations from the plan the notes do not explain. | none | none |
| Advanced (`>i3`) | Ten angles in sequence, up to six candidates each: a line-by-line diff scan, a removed-behaviour audit (what each deleted line enforced and where it is re-established), caller and callee tracing across files, five cleanup angles (reuse, simplification, efficiency, altitude, project-convention violations), and the plan-risk and plan-deviation axes. | precision: every candidate re-read and graded | 8 |
| Deep (`>i4`) | Advanced plus a language-pitfall angle and a wrapper and delegation correctness angle, up to eight candidates each, then a gap sweep that hunts only for defects the earlier angles missed. | recall: a realistic but unconfirmed trigger is kept | 15 |

Advanced is the recommended tier. In Advanced and Deep, the verification pass grades every candidate with one verdict:

- `CONFIRMED`: the inputs or state that trigger it and the wrong result can be named, with the line quoted;
- `PLAUSIBLE`: the mechanism is real but the trigger is uncertain (timing, environment, configuration), with what would confirm it;
- `REFUTED`: factually wrong or guarded elsewhere, with the line that proves it.

`CONFIRMED` and `PLAUSIBLE` findings are reported; `REFUTED` ones are dropped. In Deep, a candidate that depends on realistic runtime state (a race, a value missing on a rare but reachable path, an off-by-one on a boundary the code does not exclude) is `PLAUSIBLE` by default. A `PLAUSIBLE` verdict never lowers a finding's disposition.

Free-text focus narrows any tier ("just check the callers", "only plan deviations", "skip the cleanup angles"), at the tier's depth: focus never turns Default into an angle-based review, and only an explicit narrowing drops the plan-risk or plan-deviation axis. The shadow confirms the resolved set in one line.

### Choosing the tier

The tier is resolved in this order:

1. **A tier named in your ask.** "quick" or "fast" or `>i1` runs Quick; "default", "basic", "legacy" or an unqualified "adversarial review" or `>i2` runs Default; "advanced", "standard", "normal" or `>i3` runs Advanced; "deep", "thorough", "max", "exhaustive" or `>i4` runs Deep. A named tier always wins, with no prompt.
2. **The profile's `shadow_impl_review_tier`**, for a generic ask with no tier wording ("review the implementation", or `>i` with no digit). With the key set, the shadow runs that tier straight away and says which profile chose it and how to ask for another.
3. **A prompt** with the four tiers, recommending Advanced, when the key is not set.

Quick runs only when you name it, pick it at the prompt, or your profile sets `shadow_impl_review_tier: quick`. When the tier was inferred rather than named, as with an unqualified "adversarial review", the shadow says so in the same line and points you at Advanced. The key only takes effect for the profile the shadow resolves; see [Profiles](#profiles).

### Nothing is hidden

Every candidate with a nameable failure scenario reaches the output: through the verification pass in Advanced and Deep, and straight into the findings list in Quick and Default. A finding the shadow is unsure about is reported, as `informational` when it believes the matter is already handled, with its reasoning. Anything left out by a cap, by a focus you asked for, or by merging duplicates is disclosed at the end of the list with a count, the partition it came from and the reason. The only silent drop is a `REFUTED` candidate whose refuting line can be quoted; "probably not worth mentioning" is not a refutation, and such a finding is reported as `informational` for you to judge. The shadow never pads a list to reach a cap.

## Findings

Every finding from `>pc`, `>pa`, `>d` and `>i` states the problem, why it bites, its impact vector and its disposition. Implementation findings in Advanced and Deep also carry their verdict.

### The impact vector

The **impact vector** prices a finding: which qualities addressing it would improve, which it would worsen, and the effort it would take. Both sides draw from one closed set of dimensions:

| Dimension | Short label | Means |
|---|---|---|
| `goal` | `goal` | the task's acceptance criteria and your stated intent are delivered |
| `correctness` | `corr` | right behaviour on reachable inputs |
| `robustness` | `robus` | stability under failure, concurrency and hostile input, including security |
| `performance` | `perf` | latency, throughput, resource cost |
| `verification` | `verif` | testability; proof the change works |
| `maintainability` | `maint` | readability, duplication, conventions; ease of safe change |
| `simplicity` | `simpl` | amount of mechanism |

Each entry may carry a magnitude, `high`, `medium` or `low`. A missing or unrecognised magnitude is *unspecified*, never read as `low`. The dimensions are what to act on; the magnitudes only refine them. The short labels are what the [concern picker]({{< relref "/docs/tuis/monitor/reference" >}}#the-shadow-concern-picker) shows on a row.

The worsen side is mandatory. A finding that costs nothing says `Worsens: nothing.`, which is a priced empty side; a finding that omits the worsen side is unpriced, and the two are kept apart. A finding that improves only dimensions the change is not obliged to deliver, at a comparable simplicity or maintainability cost, is a bad trade by its own vector, and is reported as such for you to weigh. Effort is a separate one-time cost, never a dimension.

A finding's priority is derived from its vector: the strongest known magnitude on the improve side, or `low` when that side is absent, empty or entirely unspecified.

### Dispositions

Each finding is classified by its reachable impact against what the change is obliged to deliver: the task's acceptance criteria, the plan's goal and contracts, existing behaviour, and mandatory project rules. The angle that found it and the shadow's confidence never decide it.

- `blocking`: the change fails an obligation if the finding is real. The improve side touches an obligation dimension: `goal` and `correctness` always, `robustness` and `performance` only when the task or plan obliges them.
- `follow-up`: real and net-positive, but the change still delivers its obligations, such as a pre-existing defect, a cleanup, or a test gap beyond the acceptance criteria. Sensible as a separate task.
- `informational`: real, but the shadow is not asking for action, because it believes the matter is already handled, explicitly accepted, or outside the change's remit. It states what settles it so you can disagree.

A risk the plan validly accepted is `informational`; an accepted risk that defers real work with no follow-up task carrying it is `follow-up`; an acceptance that does not hold up is `blocking`. A finding on a tentative part is always `informational`.

### Ordering and caps

Findings are listed `blocking` first, then `follow-up`, then `informational`, by severity within each group. A tier's cap cuts `informational` findings first, then `follow-up`, and never drops a `blocking` one: when blocking findings alone reach the cap, all of them are reported and the other two groups are omitted, which the disclosure line states.

### Concern numbers

Every concern has a number. It opens the concern's explanation in the prose list and its row in the [concern picker]({{< relref "/docs/tuis/monitor/reference" >}}#the-shadow-concern-picker), so you can read about concern 2 and then mark row 2. Concerns you already rejected or spun off are left out before numbering. Each round numbers from 1 again: concern 2 of a recheck is not necessarily concern 2 of the round before, and the shadow says "round 2's concern 3" when it means an earlier one.

### In plain words

Every finding in the prose list ends with an `In plain words:` line, one or two sentences for a reader who will not open the plan or the code. It restates that finding's full text, so the two never say different things. It names outcomes, not files or functions, and it never appears inside the concern block.

## Cost-benefit triage

A concern can be right and still ask for too much. `>ct` takes the shadow's latest concern block, checks whether each costly concern is worth what it asks for, and looks for a smaller change that keeps most of the value. It then prints the block again with the alternatives and a recommendation, so you can forward the version you prefer from the same picker.

The shadow never starts it by itself. After a review that raised a costly concern, it adds one line offering `>ct`, and you decide. While minimonitor's [auto-recheck loop]({{< relref "/docs/tuis/minimonitor/reference" >}}#automatic-triage) is armed, minimonitor types `>ct` for you after such a review, unless you turned that off. A concern is costly when its effort, or what it would cost in simplicity, is medium or higher or not stated. `>ct` takes the costly concerns and passes the others through; `>ct 2 5` takes those two, plus any concern a shared remedy links them to (if `2a` covers 2 and 5, `>ct 2` takes 5 as well).

The answer opens by saying how the shadow chose: which concerns you named, or that it took the costly concerns, or, on a block it has already triaged, the concerns still open. It then lists the concerns it actually selected and says why any differ from what you asked for, for example a concern added because a shared remedy covers it, or one left out because you already rejected it. A few short lines follow on the other ways to call `>ct`. You see this even when nothing is left to triage, so you always know how to name or reopen a concern.

For each concern it takes, the shadow recommends accepting it as written, choosing a cheaper remedy, rejecting it, or answering a question first. It adds at most two alternatives per concern, each with its effort, the value it keeps, the risk it leaves and the existing code or pending task it could reuse. When nothing cheaper would work, it says so and why. It then judges the recommended set against what the task is worth, and says when to simplify, undo an earlier addition or stop reviewing. Unresolved correctness risks are always listed separately.

The new block keeps each concern's number, adds a letter for an alternative, and puts a tag after it when the concern was triaged:

| Row | Meaning |
|---|---|
| `1 verification` | Concern 1, passed through unchanged |
| `3 swap resume guard` | The problem in concern 3 stands, but another row is the recommended remedy |
| `3a rec early return` | An alternative for concern 3, recommended |
| `4 drop naming` | The shadow recommends rejecting concern 4 |
| `5 ask retention` | You have something to decide first |

An alternative that solves several concerns appears once and names them (`2a rec covers 2,5`); the other rows point to it (`5 swap see 2a owner line`). Each alternative also states its scope, so the receiving agent does not build the expensive version anyway. Forward one row per concern: the picker does not stop you from marking both an original and its alternative.

You can triage a triaged block again. `>ct 3a` reconsiders concern 3 and all its alternatives, and `>ct` alone takes only the concerns still open. Ids keep their meaning: a letter is never reused for a different remedy.

**Settle rows in the picker.** `>ct` itself records nothing. **r** in the picker rejects the whole concern, problem included, and **t** spins it off into its own task. To pass on only an expensive remedy, forward the cheaper row instead.

A triage is not a review round. It keeps the round number and time of the block it read, and `>r` after it re-runs the review that produced that block.

## Recheck rounds

Each run of `>pc`, `>pa`, `>d` or `>i` is a numbered round. A recheck (`>r`, `>r<code>`, "recheck", "look again", or minimonitor's [auto-recheck loop]({{< relref "/docs/tuis/minimonitor/how-to" >}}#how-to-run-the-auto-recheck-loop) sending `refetch and recheck round N`) reads the screen again and runs a full new round of the review, never a prose follow-up. It always emits a fresh concern block, including when the findings are unchanged or the round is clean, so the newest block on the pane is never a stale one. A recheck that names a round ("recheck round 3") takes that number; otherwise the shadow counts its own rounds from 1, and a restarted shadow starts again at 1. The shadow says in one line which review it re-ran and which round this is.

An implementation recheck makes a fresh ownership judgement over the current changes. Earlier rounds' scope decisions are context, not rules. A previous concern on a part now judged another task's is named once as outside the task's scope and not carried; one on a part now judged tentative comes back only as `informational`.

### Where this is heading

From round 2 on, the shadow opens its findings with **Where this is heading**, written for someone who will not open the plan: like the In plain words line, it names outcomes and behaviours, not files or functions. It has six fixed headings:

1. **Since last round**: each change tagged added, removed or changed, with what it means for the result.
2. **Since the original plan**: every change against round 1, each with the earlier concern that asked for it, or "nobody asked for this". For an implementation review this heading compares the approved plan with the change as it stands, and reads "Since implementation started".
3. **Is it still doing what was asked?**: `same thing`, `does less`, `does more` or `does something different`, always followed by "It no longer will: …" and "It now also will: …".
4. **How much bigger did it get?**: `not at all`, `a little` (tweaks inside what was there), `noticeably` (a new piece or a new case to handle) or `a lot` (a new component, a new user-visible setting, or a new dependency), with what was added.
5. **Was each change worth it?**: each change from heading 2 classified `needed`, `nice to have`, `not worth it` or `nobody asked`, then one count line.
6. **Bottom line**: `on track`, `drifting` or `getting over-built`, followed by "I'd undo …" naming which incorporations to move into follow-up tasks (or "I'd undo nothing").

The bottom line follows a fixed rule rather than a fresh judgement:

- `getting over-built` when any change is `not worth it`, any `nobody asked` change made the result `noticeably` bigger or more, or heading 3 is `does more` or `does something different`;
- otherwise `drifting` when heading 3 is `does less`, or only `nice to have` changes drove growth of `noticeably` or more;
- otherwise `on track`.

### Round snapshots

To compare rounds, the shadow saves a copy of what each round read: the plan text for `>pc` and `>pa`, the scoped diff for `>i`. `>d` compares against its own earlier findings and saves nothing. The copies live under `.aitask-shadow/<task_id>/` (`plan_r<N>.md`, `diff_r<N>.md`), next to the rejection store. That directory is local, git-ignored, never committed, and removed when the task is archived.

For a plan, the shadow prefers the plan file saved under `aiplans/`, then the agent's own draft-plan file when exactly one is shown on screen, then a deep capture cut to the latest rendering of the plan. A capture it cannot verify as complete is saved as partial, and a later round says that its comparison with the original plan may miss early sections. A snapshot that could not be saved, or a missing earlier copy, is reported in one sentence and never stops the review; the affected heading is filled from what the shadow has.

## The concern block

`>pc`, `>pa`, `>d` and `>i` end their output with a **concern block**: a copy of the same findings in a fixed format, which the concern picker in minimonitor and monitor reads so you can forward a subset without retyping. The shadow still prints its prose findings above it, and nothing comes after the block, with two exceptions: `>d` asks which of its concerns to turn into fix tasks, and a review with a costly concern adds one line offering `>ct`. [`>ct`](#cost-benefit-triage) prints a block of its own, and nothing follows that one either.

The block opens with a `===AITASK-CONCERNS===` line and closes with an `===END-CONCERNS===` line. Between them, a round header and one line per concern, for example:

```text
Round: 2 @ 2026-08-11T14:03:27Z
- [high | 1 queue.py:88] The retry counter is never reset after a successful send, so a later failure gives up immediately. Resetting it on success would fix it. Improves: correctness(high). Worsens: nothing. Effort: low. Disposition: blocking. Verified: CONFIRMED.
- [low | 2 accepted risk] The plan accepted the unlocked counter, and the only other writer is behind the same mutex. Improves: robustness(low). Worsens: nothing. Effort: low. Disposition: informational. Verified: CONFIRMED.
```

- **Review label.** The line directly above the opening fence names the producer: `Review: plan challenge`, `Review: plan assumptions`, `Review: error diagnosis` or `Review: implementation`. A block printed by `>ct` reads `Review: concern triage`.
- **Fences.** `===AITASK-CONCERNS===` opens the block and `===END-CONCERNS===` closes it. Minimonitor's automatic offer fires only on a block with its closing fence.
- **Round header.** The first line inside the fences is `Round: <N> @ <UTC timestamp>`. The round and the time together identify a round, because a restarted shadow counts from 1 again.
- **Items.** One concern per line, `- [priority | region] body`. `priority` is `high`, `medium` or `low`, equal to the priority the vector derives. `region` opens with the [concern's number](#concern-numbers) and names the plan area, code location (`file.ext:LINE`), skill, helper or review axis (`unmitigated risk`, `unjustified deviation`, `pending narration`), and is kept to about 30 characters, number included. The body carries the full framing, and ends with its trailer: `Improves:`, `Worsens:` (or `Worsens: nothing.`) and `Effort:` sentences, then `Disposition:`, then for Advanced and Deep `Verified:`. Plan, diagnosis and implementation concerns all carry the vector and disposition; only implementation concerns in Advanced and Deep carry a verdict.
- **Order.** Items follow the prose order: blocking, follow-up, informational, then tentative-ownership items, whose bodies open with `Possibly another task's (<reason>):`.
- **Clean round.** A round with no concerns, or whose concerns were all suppressed, still emits the two fences with only the round header between them, so the round is recorded.

The picker forwards each concern's body unchanged, trailer included, so the receiving agent sees the disposition and verdict.

## Rejection suppression

When you reject a concern in the [concern picker]({{< relref "/docs/tuis/monitor/reference" >}}#the-shadow-concern-picker), or spin it off into its own draft task, it is recorded for that task in `.aitask-shadow/<task_id>/rejected.md`, the same local, git-ignored, archive-pruned directory that holds the round snapshots. Before each concern block, the shadow consults that store and drops every fresh concern that is substantively the same as a recorded one, even when it has been reworded. Rejected and spun-off concerns are suppressed alike.

- **Reported.** When it drops one or more, the prose before the block says `Suppressed N previously-rejected concern(s).`
- **Fail-open.** When the shadow cannot tell whether a fresh concern matches a recorded one, it keeps the concern and says why.
- **Skipped, never assumed empty.** When the shadow has no task id, or cannot read the store, it emits every concern and says that suppression was skipped. An error is never read as "nothing was rejected".

## Profiles

The skill is profile-aware, and its key in `default_profiles` is `shadow`. Its profile resolves in this order: a `--profile <name>` argument, then `default_profiles.shadow` in `aitasks/metadata/userconfig.yaml` (personal), then `default_profiles.shadow` in `aitasks/metadata/project_config.yaml` (team), then the `default` profile. The profile key it reads is `shadow_impl_review_tier` (`quick`, `default`, `advanced` or `deep`); see [Choosing the tier](#choosing-the-tier). Setting the key in the `default` profile therefore takes effect with no mapping. The shipped `default` profile leaves it unset, and the shipped `fast` profile sets `shadow_impl_review_tier: advanced`, so this mapping is all it takes to get Advanced reviews without the tier prompt:

```yaml
default_profiles:
  shadow: fast
```

You can edit the key in [`ait settings`]({{< relref "/docs/tuis/settings/reference" >}}) on the Profiles tab, "Shadow Review" group. For how the layers combine, see [Execution Profiles]({{< relref "/docs/skills/aitask-pick/execution-profiles" >}}).

The code agent and model the shadow runs as are the `shadow` operation default on the Agent Defaults tab of `ait settings`. Placement is `tmux.shadow_same_window` and `tmux.shadow_pane_width`, and `tmux.shadow_loop_auto_triage` controls the automatic `>ct`; see [Configuration]({{< relref "/docs/workflows/shadow-agent" >}}#configuration) on the workflow page.

## Advisory-only contract

The shadow never sends keystrokes or answers into the followed agent's pane, not even an answer it just suggested. It never writes a Codex rules file or any other approval setting either: a rule from `>ap` is saved only by the command you run yourself. The framework helpers it runs read the followed agent's screen, its task and plan files, and the repository's git state. Nothing they write touches the followed agent: they save the shadow's own round snapshots and the time of its last read, and, after you confirm, open a learner window or run `/aitask-explore` in the shadow's own pane. Forwarding concerns goes through the concern picker, which copies them to your clipboard for you to paste.

The shadow is an ordinary coding agent with its usual tools. No sandbox prevents it from typing into the followed pane; never doing so is a rule of the skill.

## Related

- [Shadow Agent workflow]({{< relref "/docs/workflows/shadow-agent" >}}): launching a shadow, asking for help, reviewing an implementation, forwarding concerns
- [The shadow concern picker]({{< relref "/docs/tuis/monitor/reference" >}}#the-shadow-concern-picker): the picker's rows, trade profile, keys and rejected list, shared by monitor and minimonitor
- Picking shadow concerns: the steps on [minimonitor's]({{< relref "/docs/tuis/minimonitor/how-to" >}}#how-to-pick-shadow-concerns) and [monitor's]({{< relref "/docs/tuis/monitor/how-to" >}}#how-to-pick-shadow-concerns) how-to pages
- [`/aitask-learn-skill`]({{< relref "/docs/skills/aitask-learn-skill" >}}): the skill `>l` opens
