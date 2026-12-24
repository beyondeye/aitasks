---
title: "/aitask-trail"
linkTitle: "/aitask-trail"
weight: 63
description: "Create, refresh, or show an implementation trail — a durable, wave-structured, evidence-backed task-sequencing artifact"
maturity: [stable]
depth: [advanced]
---

Record which tasks should land next, in what waves, and why — as a stored, versioned artifact rather than a conversation you lose. The skill analyses task and plan state read-only, presents the proposed sequence for review, and writes once after you confirm.

For the end-to-end workflow, including reading a trail in [`ait trails`]({{< relref "/docs/tuis/trails" >}}) or the board's By-Trail view and how a trail feeds a work report, see [Implementation Trails]({{< relref "/docs/workflows/implementation-trails" >}}).

**Usage:**
```
/aitask-trail
/aitask-trail 312
/aitask-trail --topics 312,408
/aitask-trail --refresh art:trail-gate-framework
/aitask-trail --show art:trail-gate-framework
/aitask-trail 312 --deep
```

You do not have to type the command. Asking your coding agent for an implementation trail in plain language — "work out what order these tasks should land in and record it" — reaches the same skill and the same flow, including the confirmation before the single write. The slash form is simply the direct way to reach it, and the only way to pass flags such as `--deep`.

> **Note:** Must be run from the project root directory. See [Skills overview](..) for details.

## Modes

The skill has three modes, selected by argument. They are mutually exclusive.

| Mode | Invocation | What it does |
|------|------------|--------------|
| **Create** | bare, `<task_id>`, or `--topics <csv>` | Resolves the scope, gathers state, analyses, reviews with you, then creates the trail |
| **Refresh** | `--refresh <handle>` | Recomputes drift, re-analyses what the drift implicates, shows a diff-style summary, then writes a new version |
| **Show** | `--show <handle>` | Renders a stored trail and reports its freshness. Strictly read-only — no confirmation, no writes |

Create accepts a bare task token in any of the usual forms: `312`, `16_2`, `t312`, or a project-qualified `someproject#312`. In an attended session, `/aitask-trail show` or `/aitask-trail refresh` asks for the trail handle. Other bare words stop the run.

Given a task id, the skill first checks whether the task is already in a trail. If it is, it names the trail and its title. In an attended session it offers to show or refresh it, or to create a new one anyway. When the task is in several trails, you choose the trail first. To ask only which trails hold a task, without starting the skill, use [`ait trail member-of`]({{< relref "/docs/commands/trail" >}}).

In an attended session, a bare invocation asks which scope to use. With the headless (`remote`) [execution profile]({{< relref "/docs/concepts/execution-profiles" >}}), a bare invocation or a depth flag alone stops with guidance to supply a task id. Run `/aitask-trail <active-local-task-id>` at the default depth for a read-only preview. The task must be active in this project. The skill reports any existing trail memberships, analyses the task and its children, prints the proposal and stops. Run the skill in an attended session to confirm a write.

## Arguments

| Argument | Description |
|----------|-------------|
| `<task_id>` | Create a trail scoped to one task; the skill offers the task alone or its canonical topic. |
| `--topics <csv>` | Create a trail spanning several topic roots. |
| `--refresh <handle>` | Re-author an existing trail, producing a new version. |
| `--show <handle>` | Render an existing trail and report whether it has gone stale. |
| `--deep` | Full analysis: adds observations, exclusions, relations, and per-entry evidence. |
| `--lite` | The default. Waves, entries, and narrative only. |

Depth is position-independent — `--deep --refresh <handle>` and `--refresh <handle> --deep` are equivalent. Passing both `--deep` and `--lite` is rejected rather than resolved to a guess. For `--show`, depth does not apply: it reports the depth the stored trail was written at.

Given a bare handle with no mode flag, the skill asks whether you meant show or refresh rather than picking one.

## Step-by-Step (Create)

1. **Resolve scope** — In an attended session, from the argument or by asking what the trail should cover when invoked bare. Scope is recorded as one task, one topic, several topics, or an ad-hoc selection. The headless preview uses task scope.
2. **Gather** — Reads task and plan state for the scope: status, priority, effort, dependencies, gates, labels, board column, and plan content. Read-only throughout.
3. **Analyse** — Groups the work into ordered waves, classifies each entry by why it sits where it does, and records the rationale, confidence, and supporting evidence. At `--deep`, also records observations, exclusions, and relations. See [How waves are ordered](#how-waves-are-ordered).
4. **Review** — Presents the proposed waves and reasoning. Discoveries outside the requested scope are never folded in silently. At `--deep` they are offered as an explicit scope expansion, which restarts the analysis over the wider scope when you accept it; a lite trail names out-of-scope prerequisite work in its overview instead.
5. **Write once** — On confirmation, stores the trail as a versioned artifact and prints the run summary.

Refresh follows the same shape, beginning from the recorded drift rather than a fresh scope. It also re-checks the place of every unfinished task that is not in progress.

### The run summary

After a confirmed create or refresh, the skill prints a compact account of the trail that was just written, so a trail authored from your agent can be read without opening the board:

- the authoring depth (`lite`, `deep`, or `unrecorded` for a trail written before depth was recorded), and the trail's prose overview;
- each wave in order as `W<n> · <title>`, with its entries listed in position order by task reference;
- the recorded relations, grouped by type and by whether each is a **fact** read out of the repository or an **advisory** recommendation the trail is making — a distinction that matters, because only some relation types are constrained to one or the other. A lite trail stores no relations at all, and says so rather than showing an empty list, which would read as "these tasks are independent";
- a closing pointer to the [By-Trail view]({{< relref "/docs/tuis/board/reference" >}}#by-trail) and the keys that open it.

`--show` prints the depth, the overview and the board pointer, but not the wave-and-relation recap — it has already rendered the whole document, in full, immediately above.

## How Waves Are Ordered

Four things decide where a task goes, in this order:

1. **Dependencies.** A task that waits for a parent task also waits for that parent's unfinished children.
2. **Your own placements.** When you ask for a task to sit in a certain wave, or decline a move that a refresh proposes, the trail keeps a `Placed by user` line in that task's entry. Later refreshes keep the placement until you change it or a dependency contradicts it. In the second case the refresh removes the line and tells you.
3. **The reason a follow-up gives.** A follow-up that was created automatically at the end of another task goes before new work only when a later task would be blocked, reworked or wrongly tested without it. Its rationale names that task, and the follow-up sits just before it. A later task that only edits or moves the same files is not a reason. Other follow-ups go to a final side-work wave. A follow-up that is already in progress can stay early.
4. **Priority**, higher first. A follow-up's priority is usually a default that nobody chose, so it does not count until somebody changes it. When a refresh finds a changed priority on a follow-up, it uses the new level and keeps a `Priority changed` line in that task's entry.

Before you confirm a new trail, the skill says how many follow-ups are in side work. Before you confirm a refresh, it says how many the refresh moves there and how many are there afterwards. Both give the reason for each follow-up that stays early.

Changing a priority does not mark a trail as stale. To apply it, run a refresh and choose to refresh anyway when the skill reports that the trail is current.

[`ait trail next`]({{< relref "/docs/commands/trail" >}}) can list side work as blocked, because a hard prerequisite in an earlier wave blocks every later wave there. You can still pick those tasks when their own dependencies allow it.

## Invariants

- **At most one write per run**, and only after explicit confirmation. Show writes nothing at all.
- **Task metadata is never mutated.** `depends`, `priority`, board position, and topic anchors are read, never written.
- **No fabrication.** No time estimates, no progress claims, no delivery commitments. Observations cite evidence, and what was *not* verified is stated.
- **Advisory by construction.** A trail records a recommendation; converting it into real dependencies or board order stays a manual decision.

## Storage

A trail is one structured document, stored as a [versioned artifact]({{< relref "/docs/concepts/artifacts" >}}) under a handle that one task owns: the handle is an entry in that task's `artifacts:` frontmatter (see the [field shape]({{< relref "/docs/development/task-format" >}}#nested-fields-artifacts-and-attachments)). No other task file is written. Which tasks belong to the trail is recorded inside the document, never as a field on the member tasks, so a task can appear in any number of trails without its own file changing.

- **Owner.** A trail scoped to one task or one topic is owned by that task or by the topic's root. A trail spanning several topics, or an ad-hoc set of tasks, has no natural owner, so the skill asks you to choose one; no extra task is created to hold a trail. A new trail's owner must be a live task in this repository: when the default owner is archived, missing or in another project, the skill asks you to choose another.
- **Discovery.** Trails are found by scanning task frontmatter, active and archived. Archiving the owner does not hide a trail: it stays listed and readable, and the view's subtitle reads `owner t<id> archived`. A trail goes stale when the tasks it recorded as inputs change or a related task appears; the owner need not be one of them.
- **Folding the owner.** Folding copies the owner's `artifacts:` entry to the primary task, so the trail keeps an owner. Until the folded task's file is deleted when the primary is archived, two task files point at the same trail. It is still listed once, under the first owner found in this order: an active unfolded task, an active folded task, an archived task.
- **One document, several views.** The By-Trail view, `ait trails` and the summary `/aitask-trail` prints all read that one document. None of them keeps a second copy that could disagree with it.

Versions are immutable, and every earlier version stays retrievable. Manage them with [`ait artifact`]({{< relref "/docs/commands/artifact" >}}) (`ls`, `get`, `versions`, `rm`). Creating a trail writes the owner task's file, so `ait artifact create` refuses while that file has uncommitted changes: commit or revert them first. Refreshing one only rewrites the manifest, so it is unaffected.

Trails are authored and refreshed through this skill, and read in [`ait trails`]({{< relref "/docs/tuis/trails" >}}) or in the board's By-Trail view (`z`).

## Related

- [Implementation Trails]({{< relref "/docs/workflows/implementation-trails" >}}) — the end-to-end workflow
- [Implementation trails (concept)]({{< relref "/docs/concepts/implementation-trails" >}}) — the concept: what a trail is and why it is kept
- [Trails TUI]({{< relref "/docs/tuis/trails" >}}) — the stand-alone trail reader, `ait trails`
- [Board reference]({{< relref "/docs/tuis/board/reference" >}}#by-trail) — the By-Trail view and its keys
- [`/aitask-work-report`]({{< relref "/docs/skills/aitask-work-report" >}}) — reporting on a column a trail wave was moved into
- [Topic anchoring]({{< relref "/docs/concepts/topic-anchoring" >}}) — how topics and trails differ
