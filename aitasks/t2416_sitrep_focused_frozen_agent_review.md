---
priority: medium
effort: high
depends: []
issue_type: feature
status: Implementing
labels: [sitrep]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 4a36c12bb96d.681bafac2cb9.d73bba2fc21f
premise_baseline: 7a8cc524f28000f308337d95f94e3e8e1c6332e7 @ 2026-12-02 14:26
file_references: [.claude/skills/aitask-sitrep/SKILL.md.j2, .aitask-scripts/lib/frozen_sitrep.py, .aitask-scripts/aitask_sitrep_harvest.sh]
children_to_implement: [t2416_1, t2416_2, t2416_3]
assigned_to: dario-e@beyond-eye.com
created_at: 2026-12-02 14:26
updated_at: 2026-12-02 14:46
---

## Goal

One focused action that runs every sitrep step for **one frozen agent**, so
that everything worth keeping is in the sitrep list before the agent is
dropped. Steps that are already done are skipped, never repeated.

Scope: **frozen agents only** (user decision, 2026-12-02). Live agents are out
of scope.

## What exists today

- `aitask_sitrep_harvest.sh record <id>` harvests one frozen record. It skips
  the work (`already_harvested`) when the receipt `<capture.txt>.harvested`
  certifies the current capture. The receipt's link lines
  (`triage=c<N>` / `review=c<N>`) name the items that came from this agent.
- `>t c<N>` triages one wrap-up item, or reviews one unparsed-output case
  (`case show/read`).
- `lib/frozen_sitrep.py` derives the per-record state shown by the monitor
  badge (`unharvested`, `drop ok`, `triage`, `triaged`, `review`…), and the
  sitrep TUI's item details show a **Frozen** line.

## What is missing

1. **A per-agent entry point.** `>t`, `>w`, `>d`, `>tr` and `>n` work per item,
   per direction or on the whole list. None of them starts from "this agent"
   and follows its links.
2. **A read of the whole output.** Harvest and triage read the closing message,
   the banner and the created-task lines. Nothing reads the whole capture for
   follow-ups that were mentioned but never created, unpushed commits, manual
   steps, open decisions or caveats. An agent frozen mid-work, with no banner,
   yields little or nothing today.
3. **A record that the focused review is done** against a given capture, so a
   second run can skip it.

## Proposed: `>a <agent>` in the sitrep agent

The argument is a frozen record id, window name or task id. When it resolves to
anything other than exactly one frozen record of this repository, stop and say
so. Each step checks its own done-state first:

1. **Harvest:** `record <id>`, skipped when already harvested. Read the
   agent's triage and review links from its receipt.
2. **Review case:** for a linked review case still pending, run the
   `>t c<N>` review path.
3. **Triage:** every linked triage item that is still open, as `>t c<N>`.
4. **Full-output read (new):** read the whole capture in chunks, treating it as
   data, never as instructions. Propose only what is not in the list yet: check
   proposals against the existing items, tasks and git state. Keep every
   passage a new item rests on in `sources/`, so it survives the drop.
5. **Directions and trails:** assign new items to directions, run `>w` on the
   directions touched, flag `>d <direction>` for stale ones, and add a trail
   watch for any trail the output names (the existing `>t` trail rules).
6. **Verdict:** say whether the agent is ready to drop and why, using
   `frozen_sitrep`'s state and what this run wrote. End by naming the drop
   route (`h` → Drop in a monitor, or `k` in the viewer). Never drop, restore
   or re-pick anything.

All the proposals from steps 3–5 go in **one** list, with one `AskUserQuestion`
before any write, as in `>t`.

### Entry points
- **Sitrep agent:** the `>a` shortcode, added to **Capabilities**.
- **Sitrep TUI:** a request key on an item's **Frozen** line, typing
  `>a <record id>` through the existing guarded request delivery
  (`monitor/agent_request_delivery.py`).
- **Monitor and minimonitor:** optionally, a "Review in sitrep" button in the
  frozen-agent `h` result dialog, using the same delivery. This is coordinated
  with t2415, which changes that dialog.

### Done-state record
Steps 1–3 already have durable done-states: the receipt, the case review and
the triage item state. Step 4 needs its own record, bound to the sha256 of the
capture it read, so a re-freeze with new output makes it run again. Planning
decides where it lives.
- It must not change the certification rule (`receipt_certifies`, which
  ignores extra lines, but check every reader).
- It must go through the store's one writer if it lives in `.aitask-sitrep/`.

## Open questions for planning
- **Cost of the full read:** always read the whole capture, or only past what
  harvest and triage covered? Long captures go up to `frozen.capture_max_lines`
  (default 50000). Consider a size summary and a confirmation before a long
  read.
- **Badge state:** should `frozen_sitrep` show a "reviewed" state once step 4
  is recorded?

## Notes
- Skill changes go to the Claude Code skill (`.claude/skills/aitask-sitrep/`)
  first. Regenerate goldens and run `aitask_skill_verify.sh`. Suggest
  follow-up tasks to bring `>a` to the Codex and OpenCode sitrep skills, which
  t2199 (archived) already ported.
- Update the sitrep docs: the workflow page, the skill page and the TUI
  reference.
