---
priority: medium
effort: medium
depends: []
issue_type: feature
status: Implementing
labels: [sitrep, skills, tui]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2175
created_at: 2026-11-28 19:38
updated_at: 2026-11-28 19:43
---

## Problem

The sitrep agent (`.claude/skills/aitask-sitrep/SKILL.md.j2`) offers many codes (`>t`, `>w`, `>d`, `>q`, `>tr`, `>p`, `>c`, `>?`), but nothing tells the user **which one to run now** given the current state of the list. With many open triage items, stale directions, unassigned items, open crash-recovery items and pending unparsed-output reviews, the user has to work out the order alone.

What exists today (explored 2026-11-28):

- **Step 0 greet** prints counts only (Pick now / Next / Waiting, open triage items and how many are `Analyze unparsed agent output` reviews, open crash-recovery items, directions and how many read `stale` / `unknown`, pending items in no direction), then the capability menu. It recommends no action.
- **`>p`** is the closest thing, but it only answers which *task* to pick: crashed work in evidence tiers, then the first eligible task in the ranked directions, then the backlog roadmap. It never says "triage first" or "run `>d`".
- **The TUI "What to do" / "How" column** (`classify` + `NEXT_STEPS` / `RECOVER_STEPS` in `.aitask-scripts/sitrep_tui/sitrep_tui_model.py`) gives guidance for one item at a time, not for the list as a whole.
- **Bare `>t`** triages every open triage item as one batch. Nothing orders the triage items or says which to handle first.

## Goal

A list-level **next-action advisor** (an "overseer") inside the sitrep agent. It reads the current state and recommends a short, ranked list of next sitrep actions. Each one gives a one-line reason taken from the evidence and the exact code or key to use. The user runs the code; the advisor never runs it.

Candidate signals and actions, to be ordered in planning:

1. Open `crashed` / `orphan` recovery items → `>p` (crash-recovery tiers), and the `stale_lock` cleanup the user does by hand.
2. Open triage items → `>t` or `>t c<N>`: which to triage first and why (for example age, linked task priority, items whose task is in a top-ranked direction, items blocking a direction's next step).
3. Pending unparsed-output reviews → `>c`, or `>t c<N>` on the review item.
4. Directions that read `stale` / `unknown`, unassigned pending items, or no directions yet → `>d` / `>d <direction>`.
5. Directions whose situation text needs writing → `>w` / `>w <direction>`.
6. Trail watches → `>tr`.
7. An old store, or `unknown` / `unverified` items → the sitrep TUI's Refresh key (`r`), which the agent never runs itself.
8. Everything clean → `>p` (the task to pick next).

## Scope

- A new `>` code in **Capabilities** (working name `>n`, "what now"; planning picks the token). Also one "recommended next" line at the end of the Step 0 greet, built the same way. The menu is derived from **Capabilities** at runtime, so no hardcoded list.
- **Helpers report evidence; the agent judges.** Any deterministic signal (counts by kind/state, ages, staleness, unassigned count, store age) comes from existing reads (`list`, `directions`, `read todo`, `case list`) or a small read-only helper or verb if the reads are too costly to combine. Ordering and reasons are the agent's. Decide in planning between a fixed documented precedence and agent judgement (or precedence with judgement inside a tier, like `>p`'s crash tiers).
- Advisory-only, per the skill's guardrail: never run a code, pick, refresh or write anything. A recommendation of an unverified state is labelled as such (an `unknown` item or direction is never an all-clear).
- Decide whether the sitrep TUI gets a request key for it (`AGENT_REQUESTS` in `.aitask-scripts/sitrep_tui/sitrep_tui_requests.py`; the parity test reads its templates against the skill's codes). The TUI's `n` key is already "Pick advice" (`>p`), so a new key or a rename is needed.
- Docs: `aidocs/framework/sitrep.md` ("The skill" section), and the website sitrep page if one documents the codes.
- Regenerate the affected goldens and run `./.aitask-scripts/aitask_skill_verify.sh` (skill `.md.j2` change).

## Follow-ups

- Port to Codex CLI / OpenCode: coordinate with t2199 (port the sitrep skill to Codex and OpenCode, in progress) via `./ait note` rather than a separate task, if t2199 is still open when this lands.

## Reference

- `.claude/skills/aitask-sitrep/SKILL.md.j2`: Step 0 (greet), **Capabilities**, `>p` (crash tiers and direction walk), `>d` step 3 (the eligibility rule), **Requests from the sitrep TUI**, **Guardrail**.
- `aidocs/framework/sitrep.md`: "Views" ("What to do"), "Requests into the agent", "The skill".
- Related: t2335 (work directions), t2335_5 (TUI Directions tab).

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2335_5** id=2026-11-29T11:21:25Z.2639236b661263fcc1051c67 from=t2335_5 from_verified=yes at=2026-11-29T11:21:25Z base=55b3cf718ed9c3bcb37371b50846acef7b2531ed base_branch=main dirty=yes host=omg16
>
> | Advisory (as of the commit this note records): t2335_5 (sitrep TUI Directions tab) is implementing NOW and edits files you name. The user confirmed the editing order: t2335_5 goes first, and t2391 writes none of these files until t2335_5's commit has landed on main.
> | Shared files and what t2335_5 adds there:
> | - .aitask-scripts/sitrep_tui/sitrep_tui_requests.py: a new AGENT_REQUESTS row `request_directions` (key D, label "Summarise", template ">d {direction}"), a new `bare` field on AgentRequest (bare=">d" for the store-wide form), and a `direction=` argument of build_request.
> | - .aitask-scripts/sitrep_tui/sitrep_tui_model.py: a Directions tab descriptor appended last to LIST_TABS (ListTab gains `kind`), a `directions` count in tab_counts, and DEFAULT_KEYS["k_directions"] = "D".
> | - .aitask-scripts/monitor/agent_request_delivery.py: an optional `precheck` seam of deliver_sitrep_request (refused:stale_target).
> | - .claude/skills/aitask-sitrep/SKILL.md.j2, "Requests from the sitrep TUI": two `>d` lines plus a fresh-read check bullet (contract check r), and the three goldens regenerated.
> | - aidocs/framework/sitrep.md, "The sitrep TUI": the Directions tab, `z` on a direction, and a `D` row in "Requests into the agent".
> | After t2335_5 lands, re-read these files before you plan edits to them: a key other than D, n and the existing ones is needed for any new request of yours.
