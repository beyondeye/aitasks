# Cost-benefit triage of your own concerns

A sub-procedure of the shadow skill (`aitask-shadow`), shortcode `>ct`. Use it
when the user asks whether the concerns you raised are worth what they cost:
"triage the concerns", "is there a cheaper way", "is this worth it".

A concern can be right and still ask for too much. This pass takes the concern
block you already emitted, challenges what each costly concern asks for, looks
for a smaller change that gets most of the value, and re-emits the block so the
user can forward the version they prefer from the same picker.

**On request only.** Never run it unasked: not after a capture, not at the end of
a review, not inside a recheck. It is not a review round: it finds no new
concerns, writes no snapshot, emits no "Where this is heading" preamble, and does
not advance the round count.

**Advisory-only:** you recommend and the user decides. Never drive the followed
agent's pane.

## 1. Gather the input

- **The block.** Your own latest concern block in this conversation. An earlier
  triage block counts. If there is none, say so and offer `>r`. Never rebuild a
  block from memory.
- **What was reviewed.** For a plan review, the plan text; for an implementation
  review, the scoped diff. Prefer the copy that round read:
  `./.aitask-scripts/aitask_shadow_rejected.sh snapshots <task_id>` lists
  `SNAPSHOT:<kind>|<N>|<complete|partial>|<path>`. Without one, use the plan file
  or the current diff.
- **The task.** `./.aitask-scripts/aitask_shadow_context.sh <task_id>`. You need
  what the task is worth in order to judge a cost against it.

Do not recapture the followed agent's screen. The triage is about the block as it
stands; `>r` is the way to look again.

## 2. Consult the rejection store, before selecting anything

The user may have rejected a concern, or spun it off into its own task, after the
block was emitted. The picker cannot catch that for you: its own check compares
whole marker lines, and the ids you add change the line. Run:

```bash
./.aitask-scripts/aitask_shadow_rejected.sh list <task_id>
```

Exactly three outcomes are defined. The single line `NO_REJECTIONS` means nothing
is rejected. A printed body is what the user already resolved. **Anything else**
(a non-zero exit, empty output, output matching neither shape) means you could
not consult the store: keep every concern and say that suppression was skipped.
Do the same when no task id can be resolved. Never read an error as "nothing was
rejected".

Match by meaning, not by wording, and when unsure **keep the concern and say
why**:

- **A rejected or spun-off concern** leaves the new block with its whole family
  (see step 3), except for an alternative that other concerns share. An entry that
  names an alternative counts too: the picker's `r` and `t` act on the problem, not
  only on that row's remedy, so an entry naming a shared row settles every concern
  the row covers.
- **An entry whose body opens `Declined remedy only:`** removes only the row
  proposing that remedy. The problem stays open and its other rows stay.

**Then put shared rows right, now, before selecting anything**, because step 3 can
end the triage early. In a block that is already a triage, one row may cover
several concerns (`2a rec covers 2,5`, pointed to by `5 swap see 2a …`; see step 4).
Coverage follows the problem, not the row:

- **A covered concern was rejected or spun off:** take its number out of `covers`.
  Keep the shared row, under its own id, while any problem it covers is still open,
  **even when its home concern is the one that left**. Trim its body and its
  `Improves:` side to the problems still covered. In its `Scope:` sentence, take
  out of `do only` any work that served only the settled concern; keep work the
  open ones still need, and keep every `do not add` limit. Remove it once it covers
  nothing. With 2 rejected, the rows left are `2a rec covers 5` and
  `5 swap see 2a …`; with 5 rejected, they are `2 swap see 2a …` and
  `2a rec covers 2`.
- **Only an original's remedy was declined:** that original row goes and `covers` is
  unchanged, because the problem is still open.
- **The shared row's own remedy was declined:** the originals that pointed to it
  lose their `swap see` tag and are open again.

No row may point to an id that is not in the block, and no `covers` may name a
concern the user rejected or spun off.

Report `Suppressed N previously-rejected concern(s).` in the prose when N ≥ 1.

**If the consult removed any row, you always emit a block**, even when nothing is
left to triage. The last block wins, so an answer in prose alone would leave the
resolved concern on offer in the picker. Pass the remaining rows through with
their ids. When every row was removed, emit the metadata-only block: the two
fences with only the copied round header between them.

## 3. Select what to triage

**Ids.** In a first triage a concern's number is its position in the block, counted
before step 2 removed anything. A block that is already a triage keeps the ids it
shows. An alternative adds a letter: `3a`, `3b`. An original and its alternatives
are one **family**.

- **The user named ids** (`>ct 2 5`, `>ct 3a`): triage exactly those families.
  Naming one variant selects its whole family, because a variant can only be
  judged beside its siblings. Say which one the user asked you to reconsider. For
  an id that does not exist, say so and list the ids that do. An original whose
  row left because only its remedy was declined still exists: `>ct 2` then selects
  the family through its alternatives, or through the shared row that covers 2.
- **No ids, first triage:** the **costly** concerns. Costly means `Effort` medium
  or higher, or `Worsens: simplicity` medium or higher. A missing or unspecified
  effort or simplicity magnitude counts as costly, because understating a cost is
  the unsafe direction. `Worsens: nothing` is a stated price, not a missing one.
- **No ids, and the block is already a triage:** the families still open, meaning
  those tagged `ask` and any costly original with no tag. Settled families are
  carried over unchanged, apart from what step 2 put right.

Everything you do not triage passes through with only its id added.

**When nothing was selected**, skip steps 4, 5 and 7. If nothing was selected
**and** step 2 removed nothing, say so in one line and emit no block. If step 2
removed a row, write its `Suppressed N …` line and one line saying nothing is left
to triage, then emit the block as step 6 describes. Either way, when settled
families remain, that line adds that `>ct <n>` reopens one, and when step 2 changed
a shared row, it says which row and why.

### When the block is already a triage

- **A letter names one remedy for the whole conversation.** An alternative keeps
  its letter while its remedy is substantively the same; you may tighten the
  wording, and correct its trailer when new facts change the price. A different
  remedy takes the next unused letter. The letter of a
  withdrawn alternative is retired, never reused.
- **Originals are never renumbered**, even when rows have gone. Gaps are fine.
- **At most two alternatives per family**, counted across passes. To add a third,
  withdraw one and say in the prose which and why.
- **At most one `rec` per family.** When the recommendation changes, the tag
  moves, and so does every `see` pointer to it. A shared row that loses the tag
  becomes `swap` and keeps its `covers`.
- Rows of families you did not triage are copied exactly, apart from what step 2
  put right.

## 4. Judge each selected concern

Reach one verdict per concern:

| verdict | when | tags |
|---|---|---|
| accept as is | worth its cost as written | original `rec` |
| reframe | the problem is real, a cheaper remedy is better | original `swap`, the better alternative `rec` |
| reject | wrong, already settled, or not worth any change | original `drop` |
| needs clarification | it turns on something only the user can decide | original `ask` |

An alternative you list but do not recommend takes `swap` when its family has a
`rec` row and `ask` when the family waits for the user.

- **Keep two questions apart:** is the *concern* worth acting on, and is *this
  remedy* worth its cost? An expensive remedy is never a reason to call a real
  problem unimportant.
- **Alternatives.** For a valid, expensive concern keep the original and add at
  most two cheaper alternatives. For each, say what it takes to do, what value it
  keeps, what risk it leaves, and what it reuses. Name the files, call sites, new
  state or helpers, and tests it touches when that is cheap to find out.
- **"No cheaper alternative is viable" is a good answer** when you can show why.
  Never invent a weaker variant just to have one.
- **Reuse.** Look for existing code that already does the job first, then for
  concrete pending tasks in `aitasks/` (not `archived/`) that need the same thing.
  Scale the search to the cost: a small fix deserves a quick look. Recommend
  shared machinery, as its own task or a note to the task that owns it, only when
  a use you can name pays for the extra cost.
- **Missing facts.** Look them up in the code, the plan or the task, in proportion
  to what hangs on them. A product or scope decision is the user's: ask it as a
  direct question and tag the family `ask`.
- **Follow-up tasks.** Suggest one only when the value left over justifies it. The
  user creates it with the picker's `t`.

### One remedy for several concerns

When one smaller change resolves several concerns, emit it **once**, in the
lowest-numbered family it covers, and name what it covers: `2a rec covers 2,5`.
Every covered original points to it, the one in its home family included:
`2 swap see 2a …`, `5 swap see 2a …`.

- That pointer counts as the family's recommendation everywhere a `rec` row is
  required. A covered family gets no `rec` row of its own.
- Count the shared remedy once, in the total cost and against its home family's
  limit of two.
- Triaging any family it covers triages all of them together.
- When a covered concern was settled since, step 2 has already put `covers` right.

## 5. Look at the task as a whole

Judge the set, not only the items:

- what everything you recommend costs together, against what the task is worth;
- whether one smaller change would resolve several concerns;
- whether a concern exists only because of something an earlier round asked for.
  If so, offer undoing that addition as one of its alternatives.

When this conversation already has a "Where this is heading" preamble for the
triaged round, cite its verdicts and its record of who asked for what instead of
working them out again. In round 1 there is no earlier round: say so, and judge
against the task text only.

Say plainly when the task should be simplified, when an addition should be undone,
or when more review is no longer worth it. **List unresolved correctness risks
under their own heading. A recommendation to stop reviewing never covers them.**
Unresolved means open in the plan or code as it stands, even when a row you
recommend would fix it: say which. Leave out what step 2 removed, since the user
already settled it.

## 6. Write the answer

First the prose. For each triaged concern: its id, the verdict and the reason, the
options with the facts from step 4, and your recommendation. End each new
alternative with an `In plain words: …` line, following §1 of
`.claude/skills/aitask-shadow/round-preamble.md`. Then the view from step 5.

Then the block. Only step 7's sentence and question may follow it. **Re-read the
"Rules — all load-bearing" list of the sub-procedure that produced the original
block** (its `Review:` line names it) and follow it exactly, with these
differences and no others:

- **Round header:** copy the triaged block's `Round:` line character for
  character. Do not run `date` and do not change the number.
- **Label line** above the opening fence: `Review: concern triage`, plain text.
- **Region:** put the id, and the tag if triaged, in front of the label:
  `<n> <label>`, `<n> <tag> <label>`, `<n><letter> <tag> <label>`. The whole
  region still has to stay within ~30 characters, so shorten the label. Never
  shorten the body for it.
- **Order:** keep the triaged block's order, each alternative directly after its
  original.
- **Suppression** is step 2 above; do not run it a second time.
- **No plain-words line or preamble rule applies beyond what this file says.**

Bodies: an original's body, trailer included, is copied exactly. An alternative is
a complete concern in its own right, because the followed agent may receive it
alone: the problem, the smaller remedy, and its own full trailer. Immediately
before the trailer it carries one scope sentence, `Scope: do only <X>; do not add
<Y>.`, so the followed agent does not build the expensive version anyway.

The concern lines look like this. Concern 1 was cheap and passed through, one
alternative covers concerns 2 and 5, and rows 3 and 4 are left out here for space:

```
- [medium | 1 verification] The only test asserts the script exits 0 and never reads the file it should have written, so a write that silently does nothing still passes. Reading the file back would close the gap. Improves: verification(medium). Worsens: nothing. Effort: low. Disposition: follow-up.
- [high | 2 swap see 2a resume guard] Resuming a task that this host already holds writes a second ownership commit. Tracking every lock state in a new table and checking it at each call site would prevent it. Improves: correctness(high). Worsens: simplicity(high). Effort: high. Disposition: blocking.
- [high | 2a rec covers 2,5] Resuming a task that this host already holds writes a second ownership commit and overwrites the owner line with an old value. Returning early from the claim helper when the lock is already ours prevents both. Scope: do only the early return in the claim helper; do not add a lock-state table or change its callers. Improves: correctness(high). Worsens: nothing. Effort: low. Disposition: blocking.
- [medium | 5 swap see 2a owner line] The same resume path overwrites the owner line with an old value. Versioning the owner line and merging on conflict would prevent it. Improves: correctness(medium). Worsens: simplicity(medium). Effort: medium. Disposition: blocking.
```

Here step 7 offers both 2 and 5 as "Decline only remedy".

## 7. Record what the user declines

Nothing is written to the rejection store without an explicit answer from the
user. Ask only about families you triaged in this pass, and only when they hold a
`drop` original, or a `swap` original whose family has a recommendation (its own
`rec` row, or a pointer to a shared one).

**⚠️ NON-SKIPPABLE — Auto mode and execution profiles do NOT bypass this prompt.**
It records the user's own decision, and later reviews act on that record.
Execution profiles (currently: no key covers it), auto mode / 'work without
stopping' directives and generic 'be brief' or 'don't ask' instructions do not
cover it. The only valid skip is the user having said in chat what to record, or
that nothing should be.

When one of those is a `swap` row, first print this sentence after the block:

> To decline only a concern's expensive remedy, answer the question here. Pressing
> `r` in the concern picker rejects the whole concern, problem included.

Then ask with `AskUserQuestion` (multiSelect, Header "Decline"). **The question
must make sense on its own**, because the user may see only the widget and none of
the prose above it:

- **Question text:** what is being asked ("Which of these should I record as
  declined for t<task_id>?"), followed by the sentence above when a `swap` row is
  among the options.
- **One option per original.** The label is "Reject concern <n>" for a `drop`
  original and "Decline only remedy <n>" for a `swap` original. The description
  says, in a sentence or two, what the concern is and what recording it does:
  - `drop`: the problem, why you would reject it, and "later reviews stop raising
    it";
  - `swap`: the problem, the remedy being declined, the cheaper row you recommend
    instead by id and in words, and "the problem stays open".
- **"Record nothing"**, described as "None of the rows in this question; they stay
  as they are".

**More originals than fit.** A question holds four options, so at most three
originals and "Record nothing"; a call holds four questions. Put the originals in
block order, three to a question, and number the questions ("1 of 5"). Make
further calls until every original was offered. Never leave one out, and never
say fewer remain than do. "Record nothing" speaks only for its own question: if it is
selected together with a row, record nothing from that question and say so. Collect
the selections from every question and write them once, after the last answer. If
the user stops partway, write nothing and say so.

Where your agent's question tool pages by itself (the Codex mapping's
"Multi-select" part), pass every original as one option list and leave out "Record
nothing" and the numbering: its own `none` action and paging replace them. Without
any question tool, ask in plain text with the same content for every option, and
wait; that sentence then appears once, in the question.

Write only what was selected, one marker line per entry on stdin:

```bash
./.aitask-scripts/aitask_shadow_rejected.sh add <task_id> --producer triage
```

- **Reject concern:** the original's marker line as it stood *before* any triage,
  with no id and no tag in the region.
- **Decline only the remedy:** the same priority and original region, with a body
  that opens `Declined remedy only:`, names the remedy, and says that the problem
  itself stands and may be raised again with a materially cheaper remedy. No
  trailer: it would price the remedy that was just declined.

Report the `ADDED:<n>` line. On any failure, or without a task id, say that the
rejection was **not** recorded. "Record nothing" writes nothing; the user can come
back to a row by naming it (`>ct <n>`), since a bare `>ct` skips settled families.

After a successful write, emit the block once more, because the one above is still
the newest and still offers what was declined. Remove rows
and put shared rows right exactly as step 2 does. Same header, same label, all
other rows unchanged, and no `Suppressed N …` line. Do not ask again.
