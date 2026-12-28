---
priority: high
risk_code_health: medium
risk_goal_achievement: medium
effort: high
depends: [t2525_1, t2525_5]
issue_type: feature
status: Done
labels: [sitrep]
gates: [risk_evaluated]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 5892c63ff1b4.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2525
implemented_with: claudecode/opus5_6
created_at: 2026-12-14 10:35
updated_at: 2026-12-28 15:17
completed_at: 2026-12-28 15:17
archival_id: arc_9ed30c4ed28932bb
---

## Goal

When sitrep harvests a finished run, assess each follow-up task that run
generated, and give the user a shortcut that walks through the resulting
questions.

**Changed 2026-12-24:** the assessment (description, evidence, recommendation) and
the question with its save step are built by t2525_5 (`/aitask-priority`). This
task calls those procedures and must not carry a copy. What it owns is choosing
the harvested follow-ups, the pending-question item, the order and the
walk-through.

## Part 1 — assessment at harvest

For every follow-up task the harvested run created (harvest already gives each
its own task item — reuse that link, do not re-derive it from prose), run
the assessment procedure of t2525_5, which gives:

- a plain-words description, saved through the writer of t2524 (reuse a fresh
  one if it exists);
- a **recommended priority** on the five-level scale of t2523, with reason
  kinds and a short explanation, stored in the pending item (below) and nowhere
  else;
- the evidence it used, named in the reasoning: tasks in flight, recently completed
  work, directions, the priorities the user confirmed on other tasks, and any
  standing preference that applied (child 3 adds the latter). The task's own current
  level and explanation are not evidence;
- for each assessment, three sortable facts: does it disagree with the nominal
  priority (and by how many levels), how uncertain is it, and how much does the
  answer depend on the user's own preferences rather than on facts.

"The agent never harvests itself" stays true: decide where the assessment runs
(a step the sitrep agent performs on the harvested items, as triage does, vs.
anything in the harvest script) and say why. The harvest script must stay free
of model calls.

The result is a **pending question** per follow-up in the sitrep todo list —
nothing is asked at harvest time.

**Freshness check.** This task owns one inexpensive check, in code, that says
whether a pending item may still be used. The item stores what the check needs:
- the task's `priority_changed_at`, or its absence;
- a digest of the task's own description (`normalize_task` and `sha256_text` in
  `lib/plain_words_store.py`) and its `depends` value;
- the id and status of each task the reasoning names (a blocker, work in flight);
- the standing preferences used, once child 3 exists.

The item is out of date when any of these changed, when a preference it used no
longer applies, or after a fixed age. `updated_at` is not used: it misses an edit in
the same minute and one made in a text editor. An unnecessary refresh now and then
is accepted. An out-of-date item is marked, is never offered as the default answer,
and its task is assessed again before the question is asked.

Every route runs this check before it shows or reuses an item: the walk-through, a
sweep, one named task (t2525_4), `/aitask-priority` (t2525_5) and `--trail`
(t2525_9). t2525_5 lands first and reuses nothing; this task adds the check and the
reuse of pending items to its procedure.

Tasks with `issue_type: manual_verification` get no assessment and no question,
whatever their `followup_kind`: the same default as `/aitask-priority` (t2525_5).

**Never ask twice.** Harvest records a run's follow-ups before the user can run
`/aitask-priority` on them, so both routes see the same tasks. A user decision
settles the question whichever route it came from:
- no question is created for a task that already reads `verified` (t2525_1);
- a pending question is closed by sitrep's deterministic refresh once the task is
  `verified` **and** its `priority_changed_at` differs from the one stored in the
  item. Dates are never compared: `priority_verified_at` has minute resolution. The
  skill does not have to touch the pending item itself.

## Part 2 — the walk-through shortcut

A new sitrep shortcut (pick a free code; `>t` and `>a` are taken) that goes
through the pending priority questions:

- order: disagreement first, then uncertainty, then dependence on user
  preference;
- one follow-up at a time: plain-words description, nominal priority,
  recommended priority and the reasoning FIRST, then the question — phrased
  about what matters to the user ("is solving this edge case for <specific
  problem> actually important for you?"), with the recommendation as the
  default answer;
- the answer is saved with the priority flags of `ait update`, including
  `--priority-verified-at now` (child 1); the task's priority and
  reason kinds change only on that confirmation; the pending item is closed;
- the user can stop midway; the rest stay pending;
- follow-ups where recommendation and nominal priority agree and nothing
  depends on preference may be offered as one batch to confirm.

## Decisions already taken (see the parent task)

- Automatic at harvest, questions queued — asking in the harvest turn and
  asking only on disagreement were both rejected.
- Propose, then apply after confirmation — never automatic, never display-only.
- Out-of-date questions are shown marked, and assessed again before they are asked.
- No history of recommendations or decisions is kept (parent, "Simplified model").

## Points the plan must settle

- The item kind / shape of a pending priority question in the store, and how
  the sitrep TUI shows it (`sitrep.md` "The sitrep TUI").
- The fixed age after which an item is out of date, and how an out-of-date question
  is shown.
- The walk-through uses `AskUserQuestion`: the recommendation and reasoning
  must be inside the question text (same-turn prose may not render).
- Follow-ups in other registered projects: out of scope unless trivial.
- Put the shortcut's text in its own procedure file (t2470).

## Acceptance

- After harvesting a run that created follow-ups, each one except
  manual-verification tasks has a saved description,
  and a pending question holding the recommendation; no task file changed.
- The shortcut presents them in the stated order and applies a priority only
  after a confirmation.
- A follow-up archived or picked before the walk-through is skipped and its
  item closed.
- A follow-up decided through `/aitask-priority` is not asked about again, whether
  that happened before or after its question was created. This includes a
  confirmation in the same minute as the question, and one that keeps the level.
- An agent's priority change does not close a question; it makes it out of date.
- A question is not reused when a blocker its reasoning names was finished, or when
  the task's description or `depends` changed, also in the same minute or in a text
  editor.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2524** id=2026-12-17T08:28:37Z.415d96d9621707b4dcebc02f from=t2524 at=2026-12-17T08:28:37Z base=77a2e57aad4cb36a179cc212451b7af8944e8eaf base_branch=main dirty=yes host=omg16
>
> | The plain-words store from t2524 (planned, not yet implemented — child t2524_1) now fixes the layout of the saved description text, decided 2026-12-17 at t2524's child checkpoint. Every producer, including sitrep's harvest assessment, writes exactly:
> | 
> | Goal: <what this is trying to achieve, and why>
> | 
> | What changes: <the visible difference for someone using it>
> | 
> | Approach: <how it will be done, as steps a non-expert can picture> (only when a plan was found)
> | 
> | Plain paragraphs only: no Markdown headings, emphasis markers, bullets, code fences, separators or hard wrapping, because the board, trails and minimonitor show the text as plain text. No progress paragraph and no plan-source line in the stored text.
> | 
> | The store's `save` will refuse a Markdown heading or a code fence with `BAD_TEXT:heading|fence` (checked after EMPTY/TOO_LARGE, before BAD_BASIS). Sitrep's writer path should handle that refusal: rewrite once in the layout, else report it unsaved.
> | 
> | Source of truth: aiplans/p2524/p2524_1_plain_words_store_and_helper.md and aiplans/p2524/p2524_2_shadow_t_cached_description.md, section "Saved text layout". Written before t2524_1 is implemented; check the shipped helper (aitask_plain_words.sh) for the final refusal names.

> **✉ note:t2524_1** id=2026-12-21T10:23:03Z.de89c722dc0101966ecf18cf from=t2524_1 from_verified=yes at=2026-12-21T10:23:03Z base=78d1c6e6d3a82a22df6291e83ac4b6b33fc247b8 base_branch=main dirty=yes host=omg16
>
> | The plain-words store has shipped (t2524_1, commit 78d1c6e6d). The final answer names now come from the shipped helper `.aitask-scripts/aitask_plain_words.sh` (contract: `aidocs/framework/plain_words_store.md`). Here is what sitrep's writer path will meet beyond the earlier note's `BAD_TEXT`:
> | 
> | - `inputs <id>` can answer `NO_TASK` (no active task file) or `READ_ERROR:<msg>` (a task, plan, lookup directory, record or draft could not be read). Neither carries a `BASIS:` or any text. Nothing should be generated from it, and `save` should not be called. A failed read is never an absence.
> | - `inputs` with no plan flag may print `PLAN_SOURCE:none` plus `KNOWN_PLAN_UNAVAILABLE:draft|capture`. The entry was built from plan evidence that cannot be re-read now. The contract says to keep the existing entry and not save. A save anyway is still safe (`KEPT_NEWER`, or the evidence is carried with its mark).
> | - `save` refusals, in order:
> |   1. `ARCHIVED`, or `READ_ERROR:<msg>`;
> |   2. `EMPTY` / `TOO_LARGE` (16 KiB);
> |   3. `BAD_TEXT:heading|fence|encoding`;
> |   4. `BAD_BASIS:grammar|task|incarnation`;
> |   5. `KEPT_COMPLETE` (partial-capture bases only, which sitrep does not send);
> |   6. `KEPT_NEWER`.
> | 
> |   A `save` answering `READ_ERROR` wrote nothing and is not a completed save.
> | - Exit codes: 3 `LOCK_BUSY`, 4 write error; both wrote nothing.
> | 
> | This is advisory context from t2524_1's review, written against 78d1c6e6d. Check the aidocs page rather than this summary for the exact rules.

> **✉ note:t2590** id=2026-12-21T14:44:14Z.411bd65b8c65ac062b9c8300 from=t2590 at=2026-12-21T14:44:14Z base=b5abe3ffbd6036f8f2aa373ef757f08e45a898fb base_branch=main dirty=yes host=omg16
>
> | Advisory cross-reference to t2590 (sitrep guided TUI and agent workflow redesign). It anticipates showing pending priority decisions in Catch up, using your existing planned walk-through as the action. A user could enter it from a pending item and, after stopping, see which questions remain. Your task owns the question shape, assessment ordering, shortcut and confirm-to-apply behavior. The redesign aims to reuse those decisions and make the action discoverable without memorizing the shortcut.

> **✉ note:t2590** id=2026-12-21T15:24:25Z.8d23ae5c8c1ce8cf7634871c from=t2590 at=2026-12-21T15:24:25Z base=2403700dcd5a012c150935630338b07d4310cbbc base_branch=main dirty=yes host=omg16
>
> | Advisory from the t2590 trail review. The t2584 draft counts attributed open questions as unfinished frozen-session work. A priority question about an already-created follow-up is a deferred Catch up decision and should stay pending there without keeping the originating frozen agent unfinished. When choosing the question shape, a machine-readable distinction would allow t2584 to distinguish that case from an unresolved session decision even when both share the same origin. This leaves confirmation of the priority change with the user.

> **✉ note:t2584_1** id=2026-12-22T15:45:35Z.ccca7b974badc3da6015d75b from=t2584_1 from_verified=yes at=2026-12-22T15:45:35Z base=5f1f362b24d3e3c1c33f450a2279c6238f2cb11c base_branch=main dirty=yes host=omg16
>
> | Advisory, following t2590's note of 2026-12-21 about deferred priority questions. The code that decides whether a frozen agent is "finished" has landed (t2584_1, commit 5f1f362b2): `.aitask-scripts/lib/frozen_processing.py`, described in `aidocs/framework/sitrep.md`, "Processing status of a frozen agent".
> | 
> | How it treats a pending priority question today:
> | - Any undecided `question` or `action` item attributed to the agent counts as an open decision about its session. Attribution comes from the receipt links, the review marker's items, `related:`, or an origin with the agent's `task=` or `agent=<window>`.
> | - A `derived=script` item that no receipt links becomes a "candidate": it is listed, and it keeps `finished` at `unknown` until it is decided.
> | - An agent-written item can also become a confirmed open decision, which the UI would offer as "Decide c<N>".
> | 
> | So a priority question that names the originating task or window would keep that agent unfinished until the walk-through answers it. If that is not wanted, give the question a machine-readable mark of its own (not a title pattern) and exempt it in `_attribute()`, for example by listing it with the `tracked` items as task and watch items are. Tests would go beside `AttributionTests` in `tests/test_frozen_processing.py`.
> | 
> | Item states `done` and `dismissed` count as decided; `unknown` does not.

> **👁 note:read** id=2026-12-27T07:11:38Z.25fdbdb0bb05bb140469d81a by=t2525_2 at=2026-12-27T07:11:38Z mode=explicit ids=2026-12-17T08:28:37Z.415d96d9621707b4dcebc02f,2026-12-21T10:23:03Z.de89c722dc0101966ecf18cf,2026-12-21T14:44:14Z.411bd65b8c65ac062b9c8300,2026-12-21T15:24:25Z.8d23ae5c8c1ce8cf7634871c,2026-12-22T15:45:35Z.ccca7b974badc3da6015d75b

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-27T20:47:32Z status=pass attempt=1 type=human

> **✅ gate:review_requested** run=2026-12-27T21:56:59Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-28T13:14:11Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-28T13:17:15Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:5a0480937b83b7df

> **✅ gate:risk_evaluated** run=2026-12-28T13:17:15Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2525_2/risk_evaluated_2026-12-28T13:17:15Z-risk_evaluated-a1.log`

> **✅ gate:workflow_done** run=2026-12-28T13:18:03Z status=pass attempt=1 type=human
>
> Note: archival:arc_9ed30c4ed28932bb
