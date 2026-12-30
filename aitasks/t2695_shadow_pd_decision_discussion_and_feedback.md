---
priority: medium
effort: medium
depends: []
issue_type: enhancement
status: Implementing
labels: [shadow, skills]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
created_at: 2026-12-30 18:32
updated_at: 2026-12-30 18:56
---

## Goal

Make the shadow's `>pd` (the plan's design decisions, with pros and cons) the
start of an efficient discussion that ends in feedback the user can paste to the
followed agent. Today `>pd` prints a neutral answer and stops, so the user drives
every following step by hand.

The user often sends feedback on the plan straight from this discussion, before
any `>pc` loop. **`>pd` and `>pc` stay separate** (user decision): `>pc` does not
read `>pd`'s cons, and nothing here emits a concern block.

## What the logs show

Local Codex shadow sessions: 113 `>pd` runs, 48 of them followed by a discussion
before the next review (106 messages). Counts below come from keyword matches and
a manual reading, so treat them as approximate:

- "is this justified / sound?": about 13 runs, the most common question;
- "what exact feedback do I send to the code agent?": up to 14 runs;
- questions about one decision, "why is it needed, explain it": 7 runs, always
  naming the **decision** by number, never an individual con;
- "is there a better alternative?", and the user stating their own position;
- "refetch: did the plan change the way I asked?": at least 4 runs.

aitasks is public and those sessions quote private projects: keep session text
out of the repository, counts only.

## Behavior

1. **`>pd` numbers its decisions and gives an opinion.** After the pros and cons,
   each decision ends with one line: *looks right*, *worth questioning* or *your
   call*, with the reason tied to this task. It is on by default (user decision).
   The selection test, the two headed Pros / Cons lists and "never invent a
   rationale the plan does not give" stay as they are.
2. **`>pd <n>` digs into one decision** (several numbers allowed): why it is
   needed, whether its cost is justified, the realistic alternatives with what
   each costs, and a recommendation. The same ask in words does the same.
3. **Positions are tracked visibly.** When the user takes or changes a position,
   the answer ends with a short `Your positions so far` list, one line per
   discussed decision: keep / change (to what, and why) / open. A question alone
   is `open`, never an objection. The user can correct an entry in words.
4. **`>pf` writes the feedback**: one self-contained message in a `text` code
   block, built from the latest positions list. It states only positions the user
   actually took. Open points are listed outside the message, or kept conditional
   inside it, and are never decided for the user. With no position taken, say so
   and ask instead of drafting.
5. **`>pd` after the plan was revised** opens with what changed on the decisions
   that were discussed and whether that matches what the user asked for. Decision
   numbers can shift between revisions, so match by meaning and carry the
   positions over explicitly.

**Storage: the conversation only** (user decision). The repeated visible list is
what protects against misreadings and long conversations. A restarted shadow
forgets the positions. A file under `.aitask-shadow/<task_id>/` was considered and
left out: it needs a new helper verb, tests and a staleness rule. Revisit only if
restarts turn out to lose positions in practice.

Unchanged: on request only, advisory only (the user pastes the message), no
round, no snapshot, no rejection-store write, no composition with `>r`.

## Where

- `.claude/skills/aitask-shadow/plan-decisions.md`: the procedure. Its "not a
  concern producer" and "never emitted unprompted" sections stay. Step 5
  (follow-ups) should lead with the discussion moves.
- `.claude/skills/aitask-shadow/SKILL.md.j2`, Step 3: the `>pd` bullet, a new
  `>pf` bullet, and the "Form" rule, which must allow decision numbers after
  `>pd` the way it allows concern ids after `>ct`. The Step 0 list is derived
  from Step 3.
- `tests/test_skill_render_aitask_shadow.sh`: the `SHORTCODES` list and the
  `decisions:` assertions; regenerate the three entry goldens
  `tests/golden/skills/aitask-shadow/SKILL-{default,fast,remote}-claude.md`.
- `aidocs/framework/shadow_agent.md` (the `plan-decisions.md` entry and the
  shortcode list), `website/content/docs/skills/aitask-shadow.md`,
  `website/content/docs/workflows/shadow-agent.md`.

## Constraints

- **Marker safety.** The concern picker reads the last opening sentinel anywhere
  on the pane. A discussion or `>pf` message after a review must not contain the
  concern-block sentinels, round headers, concern markers or review labels, not
  even quoted. `plan-targeted.md` ("The editable message", "Only the user's own
  decisions", "Marker-safe throughout") is the pattern. Test 2t forbids any other
  procedure from naming `plan-targeted.md`, so state the needed rules directly.
- **Boundary with `>pt`.** `>pt` rates the whole plan on ordered criteria and
  keeps a baseline. `>pd` / `>pf` discuss individual decisions. Say so in one
  line where a user could confuse them.
- **t2377** measures real `>pd` answers with
  `aidocs/benchmarks/shadow_q/scan_sessions.py`, which recognizes the current
  text by the sentence start `For each: a line naming the`. Keep that sentence on
  one line. The opinion line changes the answers t2377 samples, so send it a note
  when this lands.
- **t2468_3** trims `SKILL.md.j2` and may move entry text. Check its state before
  editing and keep the additions to the entry file short.
- gpt-6.2-sol folded the pros and cons into prose when the procedure showed
  label-and-colon example lines (t2368). State the format of the opinion line and
  of the positions list in words, and check the result on that model.

## Verification

- `bash tests/test_skill_render_aitask_shadow.sh`,
  `bash tests/test_shadow_phase_advisory.sh`,
  `python3 tests/test_concern_parser.py`,
  `./.aitask-scripts/aitask_skill_verify.sh`,
  `python3 website/check_links.py --build` (from `website/`).
- Trials on the final wording, on Claude and on gpt-6.2-sol, over a sample plan:
  `>pd`; `>pd 2`; a question alone (stays `open`); a stated position (list
  appears); `>pf` with one position taken and one open; `>pf` with none; `>pd`
  after a revision that reorders the decisions.
- A review block, then a `>pd` discussion and `>pf`: the picker still offers that
  review's concerns.
