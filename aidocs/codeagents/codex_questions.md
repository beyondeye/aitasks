---
depth: advanced
---

# Codex attended questions — the `aitask_questions` MCP server

Attended `aitask-*` workflows ask the user to decide things: approve a plan,
review a change before it is committed, pick tasks to fold. In Codex's default
mode the built-in `request_user_input` tool is restricted by the client's own
instructions to optional questions and may not be used for approvals, so a
required workflow question can go unasked. The framework therefore ships its
own question tool for Codex: a local STDIO MCP server that shows each question
as an MCP elicitation form and keeps every question durable.

Evidence for what is and is not verified against a real Codex client lives in
`codex_questions_prototype.md`. This page is the contract.

## The rule

**A question is answered only by an explicit answer.** A timer that elapsed, a
form that disappeared, an empty tool result, a transport error or an
unavailable server never selects a default, never implies consent and never
lets dependent work start.

## Pieces

| Piece | Path |
| --- | --- |
| Launcher (what Codex starts) | `.aitask-scripts/aitask_questions_mcp.sh` |
| Server (MCP adapter, forms, deadlines) | `.aitask-scripts/aitask_questions/server.py` |
| Durable state, validation, receipts | `.aitask-scripts/aitask_questions/store.py` |
| Receipt guard for the gate ledger | `.aitask-scripts/aitask_questions/approval.py`, called from `aitask_gate.sh` |
| Versioned projections (task requirements, plan bookkeeping) | `.aitask-scripts/aitask_questions/projection.py` |
| Paginated multi-select | `.aitask-scripts/aitask_questions/selection.py` |
| Registration | `[mcp_servers.aitask_questions]` in `seed/codex_config.seed.toml`. `ait setup` merges it into `.codex/config.toml` only on opt-in, its own `[Y/n]` prompt in the Codex setup (default yes; a run with no terminal registers) or `--with-codex-questions`. Otherwise it merges the seed without the table. `--no-codex-questions` removes it, with or without the Codex setup. The writer is `apply_codex_config` (`aitask_setup.sh`), which validates a temp candidate before publishing it |
| Recorded decline | `codex_questions_server: false` in `aitasks/metadata/project_config.yaml`, written by a "no" or `--no-codex-questions`. Later runs then neither ask nor register; `--with-codex-questions` clears it |
| Dependency | `mcp` (range in `AIT_PIP_SPECS_QUESTIONS`, `aitask_setup.sh`), installed into the framework venv when the project's Codex config registers the server and the run did not request an opt-out (`questions_deps_wanted`). Removing the registration never uninstalls it, because the venv is shared across projects |
| Agent guidance | "Attended Questions" in `.agents/skills/codex_tool_mapping.md`, read first by every Codex entry point: the stubs and the rendered `-codex-` variants (`_codex_entry_prereq.md`) |
| Manual live fixture | `tests/manual/codex_questions_probe.py` |

The registration is a project-level Codex setting, so every way of starting
Codex in the project gets it — `ait codeagent`, `ait skillrun`, a plain `codex`
and `codex resume` — with no extra launch arguments. Codex reads MCP
configuration at start: a session that was already running when `ait setup`
ran must be restarted. Project-level configuration applies only to a project
Codex trusts, which is outside `ait setup`'s remit.

## Tools

| Tool | Purpose |
| --- | --- |
| `aitask_question_ask` | Open an occurrence and show its first unanswered question |
| `aitask_question_resume` | Show the next question; optionally record an answer the user typed at the prompt |
| `aitask_question_status` | Read one occurrence (pending question, accepted answers) |
| `aitask_question_outstanding` | List occurrences still needing an answer or a consumer — recovery after a restart. A new skill invocation (a re-pick included) is not a restart: it runs from its first step and recovers a question only at that question's checkpoint. `retired` lists questions voided in the last 24 hours, so a voided question is not mistaken for one never asked |
| `aitask_question_cancel` | Cancel, or defer for an explicit later resume |
| `aitask_question_consume` | Claim a completion receipt for one dependent action |
| `aitask_question_acknowledge` | Record that the claimed action is done |

Each ask or resume shows at most one form. On MCP 2026-07-28 a successful
form interaction spans two `tools/call` requests.

## Occurrences

An occurrence is one arrival of a workflow at a question step. It is identified
by the project (the checkout's real path), a `workflow`, a `checkpoint`, an
optional `run` and an `opening` key chosen by the caller.

- The same `opening` with the same questions returns the existing occurrence
  — a retry or a reconnect never duplicates it.
- A new `opening` at the same checkpoint retires every older occurrence there,
  even when the wording and the files are byte-identical. A revised plan
  re-approved under the old approval is exactly what this prevents. An
  occurrence whose receipt was already claimed is retired too: its claim is
  revoked (see "Standing").
- Retirement stays inside one run. A task workflow (`t<id>`, `t<id>_<n>`) is
  one run and takes no `run`. A skill without a task passes a `run` value, so
  two sessions at the same skill checkpoint do not void each other's
  question; a reconnect passes the same value and gets the same occurrence.
- An occurrence may bind `artifacts`: project-relative files whose exact bytes
  are fingerprinted, and stored, when it opens. If any of them later differs
  or cannot be read, the occurrence is invalidated; reverting the file does
  not revive it.
- `deleted` binds paths the approved change removes: each must be absent from
  the working tree and present in `HEAD`, and the committed content being
  removed is fingerprinted and stored. A rename is the old path in `deleted`
  and the new path in `artifacts`. A path that exists, or that `HEAD` does
  not hold, is refused; a missing file is never read as a deletion.
- For `checkpoint: plan_approved` on a task workflow the server itself binds
  the task's requirements (`task-requirements/v2`): the frontmatter fields
  `issue_type`, `depends`, `xdeps`, `xdeprepo`, `gates`, `verifies` and
  `folded_tasks`, and the task file's body without framework ledger blocks
  (gate runs, inbox notes). Lists are compared by value, so `[1, 3]` and the
  block form are the same; an empty list and an absent key are the same.
  Every other field (status, assignment, priority, board position,
  `active_gates*`, timestamps) is workflow state and is not bound. If the
  task file cannot be found the question cannot be opened.
- For `checkpoint: review_approved` the files are a change set that will be
  committed, so each entry also records its git file mode, its `base` — the
  whole tree entry (mode, type and object) the checked-out branch holds at
  that path, or none for a new file — and its `blob`: the object git stores
  for those bytes at that path, after clean filters and attribute conversion.
  The occurrence records the branch as its `target`. A symlink is bound as
  the link, never as its target's content. If the branch gains a different
  entry at a bound path (content, executable bit or type), a filter or
  attribute changes what would be stored, or another branch is checked out,
  before the answer is used, the occurrence is invalidated.
- For `checkpoint: merge_approved` there are no files. The ask names
  `merge_source` (the branch being merged) and `merge_into` (the branch it
  lands on); the occurrence records, as its `target`, the commit the source
  names at that moment and the destination branch. A merge approval that
  names neither cannot be opened. If the source moves before the answer is
  used, the occurrence is invalidated.

States: `pending`, `awaiting-chat-answer`, `deferred`, `complete`,
`cancelled`, `invalidated`. Only `complete` carries answers a workflow may use.

## Timeout and recovery

Each attempt has a stored deadline of `AIT_QUESTIONS_TIMEOUT` seconds
(default 300). How the answer reaches the server depends on the protocol.

- On 2025-06-18 and 2025-11-25 the server sends `elicitation/create`
  during the tool call. It stops waiting at the deadline and returns
  `awaiting-chat-answer`.
- On 2026-07-28 the server returns `input_required` with a form and the
  client waits for the user. The client retries the same tool and arguments
  with `requestState` and `inputResponses`. The SDK seals the state for that
  request and server process. The server checks the session, attempt,
  question, part and page before accepting the reply. A restart invalidates
  the sealed state while the question and accepted answers survive.

**If the client never retries**, the server cannot end the client's wait or
return a session ID on the original call. The next store refresh moves an
expired attempt to `awaiting-chat-answer`. If the agent lost the session ID,
it calls `aitask_question_outstanding` once with the workflow and, for a skill,
the run. It matches the original checkpoint and opening exactly. A missing,
retired or ambiguous match stops recovery. The agent checks the matched
session with `aitask_question_status` once and uses its current state.

A live attempt can belong to a replacement form under the same opening.
The agent leaves it alone, reports the session ID and ends the turn. On
later user contact it checks status once. Only the live form's own deadline
determines expiry. Discovery never authorizes cancelling a form.

On chat fallback the agent tells the user what is pending in plain prose and ends its
turn. The user answers at the ordinary prompt. On that message the agent calls
`aitask_question_resume` with the question id and the user's exact text; the
server validates and records it, then shows the remaining questions as forms.
Accepted answers are immutable: a late or duplicate form response, or a second
prompt answer, cannot overwrite one, and concurrent submissions have exactly
one winner. The store preserves these decisions across server restarts.

Answer channels are recorded as `mcp_form` or `codex_prompt_model_forwarded`.
The second is text the model passed on; it is not authenticated, and the
server cannot tell whether a message was meant as an answer. That association
is the agent's job, and the mapping tells it to leave status requests and
unrelated steering alone and to ask when a message is ambiguous. A form answer
must name one option id exactly. For prompt answers, `match_choice` in
`store.py` tries the following tiers in order. It proceeds to the next tier
only if the current tier found no matches. A tier that matches more than one
option refuses the reply as ambiguous.

- `exact` matches the id or label as written.
- `normalized` matches the id or label up to case, spacing, `_`/`-`, surrounding
  quotes and trailing `.!,`. Distinct ids `merge_main` and `merge-main` each
  match themselves in the exact tier. `MERGE MAIN` is ambiguous in this tier.
- `word_start` matches the beginning of a label. Start at the label's first word.
  The reply must contain a visible letter or number, and each abbreviated word
  needs a visible letter. You can stop before the label ends and skip
  `a`/`an`/`the`/`and`/`to`/`of` between matched words. Punctuation and symbols
  left after normalization are part of the word match.

For the plan checkpoint, `start`, `s` and `start impl` select "Start
implementation". `approve`, `approve and` and `approve st` select "Approve and
stop here". The reply `a` is ambiguous when "Abort task" is also offered.
`strat implementaion` has a typo, `approve here` skips "stop", and `do delete
branch` skips "not" in "Do not delete branch". All three are refused. A reply
made up entirely of punctuation can match an ID or label in the first two tiers.

If the first two tiers find no match, `no` can select "No, skip" or "Notify the
team" when only one of those labels is offered. If both are offered, `no` is
ambiguous and the question stays open. Likewise, `approve no` can select
"Approve now" when the prefix is unique.

With `restart` as the id for "Reboot service", `restart` and `RESTART` both
select that option even when "Restart worker" is also offered. `rest` selects
"Restart worker" by its label.

A refusal lists up to 20 choices. The matcher checks that each suggested reply
selects the intended choice. The reason gives the label when it works, or shows
`(reply "<id>")` when the id is needed. If neither works, it tells the agent to
show the form again by resuming with no answer. The agent relays those replies
verbatim.

The stored `value` is the option id used by the `approve`-prefix check below.
The record also carries the `label` and the `match` tier. Like `source`, `match`
is provenance. The receipt binds the occurrence, questions, manifest and target.
Existing `fuzzy` records retain their `via` and `edits` fields. Replaying the
saved prompt text verbatim on the same valid occurrence and question returns the
original resolution and preserves any receipt. The resume result carries
`resolved` (question id, option id, label, tier), which the agent echoes back.

`cancel` in the client's form (Esc in Codex) defers the occurrence; `decline`
cancels it. Neither produces an answer. A deferred question stays open: it can
be shown again with `aitask_question_resume`, or answered at the prompt like a
timed-out one. A cancelled occurrence accepts nothing further.

## Acting on an approval

A complete occurrence carries a receipt. The receipt alone permits nothing.
Immediately before the action the answers allow, the consumer claims it with
`aitask_question_consume(session, receipt, consumer)`:

| Outcome | Meaning |
| --- | --- |
| `claimed` | Freshness was re-proven inside the claiming transaction; proceed |
| `duplicate` | This same consumer already claimed it — check whether the action already happened before repeating it |
| `conflict` | Another action already claimed this receipt |
| `stale_approval` | Not complete, not the current receipt, or a bound file changed |

`Store.snapshot()` returns the approved bytes captured when the occurrence
opened, so code acting on an approval reads what was approved rather than the
live file. For actions other than the review commit the store does not make
the external effect exactly-once; `duplicate` plus `acknowledged` is how a
caller reconciles a crash between claim and effect.

### Committing a reviewed change

A claim followed by `git commit` is not a guard: `git commit` reads the
working tree, so whatever another writer put there after the claim is
committed under the approval. The review commit is therefore made by
`aitask_gate.sh commit-approved <task> <session_id>:<receipt_id> <message-file|->`
(`aitask_questions/commit.py`), which never reads the working tree:

1. It re-reads the branch tip and checks every bound path against its `base`.
   A branch that changed under an approved path — its content, its
   executable bit or its type — refuses the commit (`target_changed:<path>`);
   commits elsewhere on the branch do not.
2. It builds the tree in a private index: the tip's tree, with each approved
   path replaced by its stored bytes and mode, and each `deleted` path
   removed. A path that was not bound cannot enter the commit. The stored
   bytes are working-tree bytes, so they are converted the way `git add`
   would convert them for that path, and the result must be the `blob` bound
   at the ask (`conversion_changed:<path>` otherwise): what is committed is
   the representation that was approved, not raw file bytes and not whatever
   a filter configured since would produce.
3. It creates the commit object, then claims the receipt and records that
   commit in one store transaction — the transaction that proves the
   approval fresh. There is no moment at which the claim exists and depends
   on the working tree staying as approved.
4. It advances the branch with a compare-and-swap on the tip it verified. If
   the branch moved in between, it starts again from step 1 (three attempts).
5. It brings the index to the commit for the bound paths only. Bytes another
   writer left in the working tree stay there as an uncommitted modification.

It prints `COMMIT:<committed|duplicate|committed_index_not_refreshed>|<commit>`;
a refusal prints `COMMIT_REFUSED:<reason>`, exits 3 and commits nothing.
Repeating it for the same receipt returns `duplicate` with the same commit,
and finishes a run that crashed between steps 3 and 4. `pre-commit` and
`commit-msg` hooks run, against the private index; `prepare-commit-msg` and
`post-commit` do not, because the commit is made with plumbing. A
`pre-commit` hook may inspect and reject. One that changes the index —
reformats and re-stages, drops a path — refuses the commit
(`hook_changed_index:pre-commit`): what it would add or leave out was not
what the user reviewed. Apply the hook's changes to the files and ask for the
review again.

A `review_approved` pass is recordable only for a commit made this way
(`review_commit_missing` otherwise). Nothing can stop an agent with a shell
from running `git commit` itself; what the guard ensures is that such a
commit never acquires a recorded review approval.

When the profile sets `doc_review: true`, the task workflow puts its **final
documentation guard**
(`aitask_doc_review.sh guard --receipt <session_id>:<receipt_id>`, see
`aidocs/framework/doc_review_record.md`) in front of `commit-approved`.
Without it (absent or `false`), `commit-approved` runs unguarded and its
result is read the same way. The guard checks the documentation pages among the bound paths against the
documentation review the approval prompt showed. It must not block the retry of
a run that already landed its commit, so it first asks
`aitask_gate.sh commit-outcome <task> <session_id>:<receipt_id>`, a read-only
verb that prints one line and always exits 0:

| Line | Meaning |
| --- | --- |
| `COMMIT_OUTCOME:none` | no question state, no such occurrence in this checkout, or it has no consumption |
| `COMMIT_OUTCOME:prepared\|<commit>` | claimed for `t<task>:review_approved` with a recorded commit that is not on its bound branch |
| `COMMIT_OUTCOME:applied\|<commit>` | the same, and the commit is an ancestor of the bound branch — the test `commit()` uses to answer `duplicate` |
| `COMMIT_OUTCOME:other\|<reason>` | claimed by another consumer or receipt (`conflict`), `revoked`, or carrying no commit (`no_commit`): `commit-approved` would refuse it |
| `COMMIT_OUTCOME:unknown\|<reason>` | the state could not be read; not an answer |

Only `applied` exempts a receipt from the guard: nothing new can land, and
`commit-approved` answers `duplicate`. A `prepared` receipt is guarded like one
with no commit, because `commit-approved` would build its commit again on the
current tip and move the branch. The verb opens the database read-only and
reads the occurrence row directly — it builds no `Store` (whose constructor
creates tables and sets the file mode) and never calls `Store.status()` (which
persists a revocation) — so it leaves the state byte-identical, and it does not
create the database to say there is none.

### Merging an approved revision

`aitask_merge_task.sh begin` is the merge boundary. In a Codex tool shell it
first asks `aitask_gate.sh merge-guard <task> <destination> <source>`, which
answers `MERGE:approved|<commit>|<branch>` only when a merge approval claimed
for the task — by its gate record, or by `--approval
<session_id>:<receipt_id>` passed to `begin`, claimed there — bound exactly
that destination and the commit the source names now, and still stands. The
broker then merges **that commit**, not the branch name, so a source that
moves between the check and the merge does not change what lands.

A refusal is `MERGE_REFUSED:<reason>` from the guard (`merge_approval_missing`,
`merge_destination_differs`, `merge_source_differs`, `stale_approval`). The
broker reports it as exit 2 with `APPROVAL_REFUSED:<reason>` on stderr, before
it takes the merge reservation, and prints no verdict: its verdict vocabulary,
which every agent's rendered Step 9 branches on, is unchanged. A reservation
the task already holds from an earlier `begin` stays held. A later commit on
the same branch therefore needs a new merge approval before the next `begin`;
`integration-child.md` `### Merge a later commit` asks for it. Outside a
Codex tool shell the guard is not consulted at all.

### Archiving

`aitask_archive.sh` asks `aitask_gate.sh approvals-settled <task>` in a Codex
tool shell and refuses (`APPROVAL_PENDING:<gate>:<why>`, `APPROVAL_BLOCKED`,
exit 2) while an approval question of the task is not settled. Every task
the run archives is checked before anything is written: the named task, and
the parent that is archived together with its last child. For each of the
three gates the newest occurrence asked for the task decides:

| `<why>` | The newest question for that gate |
| --- | --- |
| `unanswered` | is still open — on a form, at the prompt, or postponed |
| `declined` | was cancelled by the user |
| `voided` | was invalidated before its answer was used |
| `not_approved` | was answered with a non-approving option |
| `not_recorded` | was approved, and the approval was never claimed |
| `not_committed` | is a review whose commit is not on its branch |
| `stale` | was claimed and no longer stands, or was revoked |

A claimed approval is settled while its verdict (below) is `FRESH`,
`BOOKKEEPING` or `NOTES`. `NOTES` is the one change to an approved plan that
archiving accepts: the approved plan intact, followed only by the sections
the workflow writes once the work is done. Any other change to the plan, a
change to the task's requirements, and a revocation recorded earlier all
block the archive as `stale`. A gate whose ledger record is a profile approval that still holds
is settled by the profile. A gate that was never asked is not judged — whether
a task needs that approval is the workflow's and the gate ledger's question.
`--ignore-gates` does not override this guard.

### Standing

A claim records a completed permission; whether it still authorizes new work
is its *standing*. A claim is revoked — permanently, and recorded in the
state — when the checkpoint is asked again in the same run, or when any read
of the occurrence (a status or recovery call, a gate check) finds a bound
entry no longer covered:

| Bound entry | Covered while |
| --- | --- |
| file | byte-identical |
| plan file of a recorded `plan_approved` | as above, or changed only within `plan-bookkeeping/v2` |
| task requirements | the `task-requirements/v2` text is identical |
| removed path | still absent |
| any entry of a change set committed by `commit-approved` | that commit is on the bound branch, or — once that branch is gone, as a task branch is after its merge — on some local branch. The files themselves are no longer consulted, because editing them again is new work |
| merge source and destination | the destination contains the approved commit, or the source still names it |

`plan-bookkeeping/v2` tolerates one thing: the checked state of task-list
checkboxes (`- [ ]` / `- [x]`). No text may be added anywhere, under any
heading, so the tolerance cannot carry a requirement nobody approved. The
sections the workflow appends to a plan later (`## Post-Review Changes`,
`## Final Implementation Notes`) therefore end the plan approval's standing
for further work: a task re-entered before its review is recorded has the
plan — with those sections — approved again.

That shape is recognised as `plan-closing-notes/v1`, verdict `NOTES`: the
approved text (checkboxes aside) is an exact prefix of the file, what follows
opens with one of those two headings, and it contains no other first- or
second-level heading outside fenced code. `NOTES` is not a tolerance. It
never resumes implementation and never re-records the gate; it is not a
revocation either, because nothing that was approved changed, and it is what
lets a finished task be archived. Text anywhere else, or a new section among
the notes, is `STALE` and is revoked.

A claim must also bind what its checkpoint requires today. A plan approval
saved before task requirements were bound, or bound under an older rule
version, and a merge approval that names no revision, are revoked the first
time they are read: they cannot be shown to cover what they should, so they
are not re-read under the new rule.

## Gate enforcement

Recording an approval gate, committing a reviewed change, merging and
archiving are guarded by the scripts that do them, not by the agent following
its instructions: the ledger checks the receipt itself, the commit is made
from the approved bytes, the broker merges the approved revision, and the
archive script refuses while an approval is open.

**Scope.** The guard is active only when both hold: the command runs inside a
Codex tool shell (`CODEX_THREAD_ID` is set) and the project that owns the task
data registers the `aitask_questions` server in `.codex/config.toml`. Every
spelling Codex starts the server from counts: the `[mcp_servers.aitask_questions]`
table `ait setup` writes, a quoted `[mcp_servers."aitask_questions"]` table, or
dotted `mcp_servers.aitask_questions.<key> = …` lines. `ait setup` and the gate
share one check, `lib/codex_questions_registration.sh`. Every
other agent, a person signing with `ait gate pass` at a terminal, the headless
orchestrator and a project without the server behave exactly as before. Because
the registration is half of the condition, declining the server in `ait setup`
(or removing it with `--no-codex-questions`) also switches this enforcement off.
The setup explanation says so at the prompt.

The check fails closed. When the config may name the server but cannot be read
(including one behind an unsearchable directory, or behind a `.codex` symlink
that does not resolve), or no interpreter can parse it (none has `tomllib` or `tomli`, or a broken
`AIT_PYTHON` override is the only candidate), the guard is **enforced** and
`aitask_gate.sh` warns that it could not tell. A broken interpreter can block
approvals, but it never drops their receipts. A config that does not mention
`aitask_questions` at all needs no interpreter. `ait setup` reads the same
answer the other way: there, only a positive detection counts as registered.

**Recording.** `aitask_gate.sh append` — and so `aitask_gate_record.sh` —
refuses a `pass` for `plan_approved`, `review_approved` or `merge_approved`
with exit 3 and writes nothing, unless it is given `approval=<evidence>`:

| Evidence | Accepted when |
| --- | --- |
| `<session_id>:<receipt_id>` | the occurrence belongs to this checkout, its `workflow` is `t<task_id>`, its `checkpoint` is the gate name, its first question is a choice answered with an option whose id starts with `approve`, it bound the task's plan file and requirements (`plan_approved`) or at least one file or removed path (`review_approved`), and the receipt can be claimed for `t<task_id>:<gate>` — or was already claimed for exactly that and the claim still stands. For `review_approved` the claim must be the one `commit-approved` made, with its commit on the bound branch |
| `profile:<name>` | the profile file sets `post_plan_action: start_implementation` (or the `_for_child` key) for `plan_approved`, or `review_action: commit` for `review_approved`; never for `merge_approved` |

The claim re-proves freshness in its own transaction, so a plan edited between
the answer and the record is refused. `aitask_gate_record.sh` prints
`GATE_RECORD_REFUSED:<gate>` and exits 3; every other failure of that helper
stays best-effort. The recorded block carries
`approval:<occurrence>:<manifest digest>` as its note.

**Re-entry.** `aitask_gate.sh resume-point` demotes `IMPLEMENT` to `PLAN` when
the recorded plan approval no longer stands. The approval judged is the one
the ledger's current `plan_approved` record names in its note.
`aitask_gate.sh approval-check <task> <gate>` prints the evidence:

| Verdict | Meaning | Resumes implementation |
| --- | --- | --- |
| `FRESH` | every bound entry is covered exactly | yes |
| `BOOKKEEPING` | the plan changed only within `plan-bookkeeping/v2` | yes |
| `NOTES` | the approved plan is intact and only the workflow's closing sections follow it (`plan-closing-notes/v1`); settles an archive | no |
| `PREPARED` | a review's commit object exists but is not on its branch (an interrupted `commit-approved`; run it again) | — |
| `PROFILE` | recorded with `approval=profile:<name>`, and that profile still pre-answers the step | yes |
| `STALE` | the claim was revoked, a bound entry is not covered, or the named profile no longer pre-answers | no |
| `UNBOUND` | the pass has no claimed receipt in this checkout's state | no |

A `STALE` finding is written to the question state, so restoring the old
bytes afterwards does not restore the approval. A profile-recorded approval
has no bound files: the profile skips the question, so a plan edit does not
ask either.

`UNBOUND` covers a pass recorded by another agent or before the guard existed:
a Codex session asks for the approval again rather than inherit one it cannot
check. `POSTIMPL` is never demoted — a completed, recorded review stays
evidence of what was done.

**What this does not do.** Option ids are chosen by the asking agent, so the
`approve` prefix catches an honest mix-up, not a model that mislabels its own
options. A plan or task change made and undone between two reads of the
state is not seen. A merge approval is of a revision into a branch; the
destination may advance before the merge, as any merge target may. The
archive guard judges questions that were asked — a task whose review was
never asked at all is not held back by it. A change set is limited to 200
paths of 2 MB each.
Receipts live in
per-user state on one machine, so a task approved in Codex on one machine and
resumed in Codex on another is `UNBOUND` there. An agent with a shell can
unset `CODEX_THREAD_ID`; the guard stops mistakes and skipped steps, not a
session that sets out to defeat it.

## Monitor recognition

Two states mean "this pane is waiting on the user", and they are detected
differently.

**An open form** is on screen. `codex_mcp_form` in
`lib/agent_prompt_patterns.py` matches it by structure: the footer fills whole
rows, ends on the last row on screen, and has the form's input widget directly
above it (the last visible numbered option with the rows its label wraps onto,
or the `›` answer row and one blank row or, from 0.179.0, one rule row). The
footer text quoted in output above a normal composer is not a form. It is also
a question-widget kind in `lib/workflow_phase.py`.

The footer is a list of hints. Codex 0.179.0 packs them into one to four rows,
depending on the pane width. A refused submit can add one more row above them.

| Form | Hints |
| --- | --- |
| One field | `enter to submit`, `f6 to decline`, `esc to cancel` |
| Two fields, option list | `enter to submit answer`, `←/→ to navigate fields`, `f6 to decline`, `esc to cancel` |
| Two fields, note or typed answer | `enter to submit all`, `^p / ^n change field`, `f6 to decline`, `esc to cancel` |

- The footer captured on 0.167.2, without `f6 to decline`, is accepted too.
- `^p` is the Linux label. Codex's source has `⌃p` for macOS and `ctrl+p` for
  other systems; the pattern accepts these, but they were not captured.
- After a refused submit the list starts with
  `Answer required fields before submitting.` In a pane under 48 columns that
  row is cut, and is accepted only under an option list with the whole
  submit footer below it.
- In a pane too short for every option, the first row starts with
  `option 1/3 | ` and is cut at the pane edge. With the submit hint whole, the
  remaining hints must follow it, or a one-row footer must still show its decline
  or cancel hint. In a narrow pane the cut can fall inside the submit hint
  (`option 100/100 | enter`). It is accepted only when the decline and cancel
  hints below it are whole. The exception is `enter to submi` after a count with
  three digits on both sides, which needs only the cancel hint: with
  `option 100/100` in 35 columns the decline hint is on the cut row.

These open forms are not recognized:

- Two fields in a very narrow pane: the longer hints are cut inside their rows,
  under 26 columns for the option list and under 24 for the text field.
- In a short pane so narrow that less than `enter` is left of the submit hint
  (`option 12/12 | ent` in 22 columns).
- The detection window is the last six rows. A last option label that wraps onto
  too many rows (four, in a 30-column pane) or a long typed answer pushes the
  option or answer row out of it.
- The errors Codex shows for number fields are not in the pattern. The question
  server has no number fields.

**A question waiting at the prompt** can remain open after a timeout, failure
or deferral. The server records its identity at the start of each form.
If another server lists outstanding questions and observes expiry first,
the original server keeps ownership of the wait. For legacy forms the monitor
waits for the store to record fallback. For client-held forms it can detect
expiry before the next store refresh. The process identity includes the pid,
start time and ancestor pids (`aitask_questions/owner.py`). `ait monitor` and
`ait minimonitor` read the state read-only (`aitask_questions/waiting.py`) and
report a pane as awaiting input when all of these hold:

- The occurrence is `awaiting-chat-answer` or `deferred`, or the deadline of
  a pending client-held attempt has passed.
- The stamped process is still running with the recorded start time, which
  rules out a reused pid.
- The pane is the conversation's pane, or could be (below).
- The pane is idle and no on-screen prompt matched.

Which pane a question belongs to depends on how Codex was started (measured
on 0.167.2 and 0.168.0 in live sessions):

| Launch | Where the server runs | What the monitor reports | Kind |
| --- | --- | --- | --- |
| Every framework launch (in-process TUI) | a child of the `codex` process in the pane | the one pane whose process is an ancestor of the stamped process | `codex_question_at_prompt` |
| `codex` started by hand | under the shared `codex app-server` daemon, outside every pane | every pane running a client that could hold the question | `codex_question_unassociated` |

The daemon case cannot use ancestry: the daemon's server has no pane above
it, and while the pane that first started the daemon is alive the daemon is
that pane's child, so ancestry would name the wrong pane. The recorded
ancestor chain therefore stops below an app-server process and the stamp is
marked `detached`.

Codex exposes no identity that links a terminal client to the conversation it
shows: the client's arguments, open files, environment and log rows do not
name its thread, and the daemon's log names a connection number only. What a
pane displays is not an identity either: the question's `session_id` on a
screen may be a quotation, and is gone after a scroll or a monitor restart.
So a detached question is **not assigned to a pane**. `codex_question_unassociated`
means "a question of this project is waiting in one of the panes carrying
this kind", never "in this pane". A pane is such a candidate when the process
in the foreground of its terminal:

- is a `codex` terminal client;
- runs no sessions in its own process tree. A framework-launched client does
  (measured on 0.166.0–0.168.0: it has a `codex-code-mode-host` child from
  startup, and the question server when one is configured), and its own
  questions are reported by ancestry; a client of the shared daemon has no
  children. The check reads the children of all of the client's threads and
  stops at an app-server: a server the shared daemon runs is not the
  client's, also when that client is the one that started the daemon;
- has its working directory inside the question's project.

Both monitors render the kind apart from a prompt: badge `ASKED?` with a
hollow dot instead of `PROMPT`, and a separate `N asked?` term in the session
bar that is never added to `awaiting` (`monitor_shared.is_maybe_awaiting`).
The shadow's auto-recheck loop does not act on a candidate either: it is
handed "not observed" instead of "waiting" (`monitor_shared.awaiting_evidence`).

Candidates are derived from running processes on every refresh. Nothing is
stored and no earlier sighting is needed, so the result is the same after a
monitor restart and in every monitor, and a pane back at its shell, or one
running a program that is not a candidate, drops out at once. With one
hand-started Codex in a project the kind marks exactly that pane; with
several, all of them, until the question is answered.

The indicator clears by itself: an accepted answer, a cancellation, an
invalidation or a re-opened form leaves the waiting states and removes the
stamp. A closed in-process session fails the liveness check. Whether a
daemon-hosted server outlives its client depends on the Codex version (0.167.2
kept it, 0.168.0 ends it with the client). A question resumed in another
session can acquire the new server's stamp through a targeted status check.
Listings and stale form replies preserve the server that owns the wait, even
when the stale reply triggers a replacement's expiry. The monitor writes
nothing and never creates the state directory.

## Other answers

A `choice` question may set `allow_other: true` (it is refused on `text` and
`multi`). The server then adds an option `{id: "other", label: "Other"}`, and
it refuses a caller option whose id or label normalises to `other`. The stored
question is the caller's own, so turning the flag on or off changes the spec
digest. The occurrence then needs a new opening.

**The form has two pages, both required.** Page 1 is the choice, with Other
listed. Page 2 is the string property `detail` (1–20000 characters), titled
"Notes or your own answer" and described as "If you picked a listed option,
enter a note or type none to continue. If you picked Other, enter your own
answer." It is required because Codex cannot submit a form whose optional text
field is blank (`codex_questions_prototype.md`, "Other free text").

- **Listed option.** A `detail` of `none` (any case, surrounding spaces ignored)
  records no note. Any other text is stored verbatim as `note`.
- **Other.** `detail` is stored verbatim as `other_text`, so a literal `none` is
  the user's answer.

The record keeps `value` (the option id, so `other` for Other). It adds
`other_text` or `note`, and `detail_raw` (page 2 as typed). The resume result's
`resolved` echoes `other_text` and `note`. When a resume both records a prompt
answer and gets the next form answered, `resolved` is the prompt answer and
`form_resolved` is the form's.

**Approvals.** Other never approves: its id does not start with `approve`. A
note never blocks an approval: an `approve…` answer with a note still
approves, and the agent relays the note.

**Prompt answers.** A reply matching no option is refused, exactly as on a
plain choice. It is never taken as Other: a clarification the model forwards
by mistake must not become an answer. The explicit route is
`aitask_question_resume` with `as_other: true`, which records `prompt_answer`
verbatim as `other_text` with `match: "as_other"`, without option matching. A
bare "Other" reply is refused with a reason naming that route. The added Other
takes part in the exact and normalized tiers only.

**Other chosen with no text.** A client that, unlike Codex, sends a blank
`detail` with Other gets no answer and no receipt. Instead:

- The occurrence records an Other request for that question (transport outcome
  `other_text_missing`, state `awaiting-chat-answer`, `pending_part:
  "other_text"`).
- The next form asks only for the answer (title "Your own answer"). At the
  prompt only `as_other: true` answers, and a reply equal to a listed label is
  refused, so the Other intent cannot turn into an approval.
- `aitask_question_resume` with `back_to_choices: "<question id>"` withdraws the
  request for exactly that question, while it is the pending one, and shows the
  choices again. Earlier answers are kept.
- The withdrawal refuses on a cancelled, invalidated or complete occurrence. It
  retires a live text-only form attempt in the same transaction, so a late reply
  to that form is a `stale_attempt`.
- A form reply is always judged by the page its attempt showed.

Every stored text (`other_text`, `note`, an `as_other` reply) is limited to
20000 characters, and so is page 2 as typed, including a blank or `none` entry.
A longer one is refused and leaves the question pending.

## Multi-select

A `multi` question is presented one page per form. Each page submission is
stored once; the selection accumulates across pages and survives timeouts and
restarts. The final value is the complete selection in candidate order. An
explicit empty selection is distinct from no response.

`page_size` defaults to 6. The value is written into the stored question when it
is opened, so its pages and page ids never move; a stored question without one
has pages of 3. The spec digest covers the caller's own question, so repeating
the same ask still finds it.

### Replies

Options are numbered across all pages. One parser (`selection.parse_reply`)
reads a form reply and a `prompt_answer`, in this order:

1. Text that starts with `{` is a JSON submission such as
   `{"selected":["t12"],"action":"next"}`. Its `all` and `none` actions cover
   the whole question.
2. A reply word, whatever its case, quotes or final punctuation. Hyphens and
   underscores count, so an option id `all_pages` is not the word `all pages`.
   A word is the whole reply on one line, with no separator after it.
3. List numbers: `1,3`, `1 3`, `1, 2 and 3`.
4. Option ids or labels, exact first and then normalized, separated by commas,
   semicolons or newlines. The beginning of a label is not enough. A name
   without a letter, such as `1_3`, keeps its hyphens and underscores.

| Word | Meaning |
| --- | --- |
| `all` | every option on this page; earlier picks stay |
| `none` | nothing on this page; earlier picks stay. The explicit empty selection on a single page |
| `done` | finish with what is selected; from page 2, when `allow_early_finish` is on |
| `all pages` | every option of the question, then finish; only when there are several pages |
| `both`, `neither` | `all`, `none` for a question with exactly two options on one page |

A plain reply goes on to the next page, or finishes on the last one. A number in
the question's range is always a list number, and a reply word always that word.
An option with such an id or label is picked by its own number. The instructions
say so when typing a label on the page would not pick its option. Their numeric
example is one the page accepts; it is left out when no number is.

Anything uncertain refuses the whole reply and records nothing:

- a blank reply, an empty entry (`1,,3`) or an `and` with nothing beside it;
- an unknown or ambiguous entry, or an option given twice or on another page;
- a reply word combined with other entries;
- a range of list numbers (`1-3`), even when an option has that name;
- a reply that can be read in more than one way, because some of its entries
  together are also one option's name. A name that holds a comma is accepted
  when that is the only reading;
- a total outside `min_selected` / `max_selected`, or a page answer after which
  the minimum cannot be reached any more. JSON submissions are not subject to
  that last check.

### Forms

`text` (the default encoding) works from `2025-06-18` onward. One or two options
that fit on one page are a pick-list with a row for every allowed combination.
Every other page is a one-line text field.

Codex cuts a form that is taller than its pane at the bottom and cannot scroll
it. The form therefore starts with "If choices are cut off, press Esc and answer
in chat.", gives the instructions before the options, and shows how many options
are selected but not which. Esc defers the question and keeps it open; F6
declines it, which cancels it. `pending_page` carries the page in full for the
agent to relay: `choices`, `how_to_answer` and `selected_so_far`.

A refused reply shows the same form again with the reason, up to three times
within the first form's deadline. After that the question waits at the prompt,
with `invalid_form_response` and the `reason`.

`native` uses array schemas that need at least protocol `2025-11-25`. On an older
protocol it returns `unsupported_shape` and leaves the question pending. Do not
use it with Codex, which has no widget for an array field and cannot answer the
form (openai/codex#64806).

## Compatibility checks

The STDIO tests in `tests/test_aitask_questions_mcp.py` use Python MCP 2.3.0.
They check the 2025-06-18 text adapter and native rejection, the 2025-11-25
legacy form exchange and the 2026-07-28 discovery and retry exchange. On
2026-07-28 the production launcher runs with its default text mode and with
native mode enabled. Both tests advance and finish selections through forms.

On 2026-12-16 a separate Codex CLI 0.177.3 terminal smoke test used a local
scripted provider and the production launcher with a private state directory.
With MCP 2026-07-28 enabled, Codex displayed a color choice and then a text
field on resume. Scripted keystrokes submitted Green and Mint. The store
recorded two `mcp_form` answers, one acceptance per question and one receipt.

On 2026-12-28 the multi-select forms were run the same way in a 60-column pane
with Codex CLI 0.179.0: pick-lists for one and two options, numbered replies, a
second page, a refused reply shown again in the same call, the retry limit, and a
form cut off at 24 rows, left with Esc and answered at the prompt. A scripted
provider does not show how well a model relays the choices. In this version
Codex keeps a client-held form on screen after its deadline. A reply typed there
is a `stale_attempt` and is not recorded.

On 2026-12-28 the form footers were captured with Codex CLI 0.179.0 and a scripted
provider, in panes of 18 to 200 columns, tall and short: both fields of a choice
with Other, one-field forms, lists of 12 and 100 options, wrapped labels and a refused
submit. `tests/codex_mcp_form_fixtures.py` holds the last rows of these screens.

## Configuration

| Setting | Where | Default |
| --- | --- | --- |
| Form deadline | `AIT_QUESTIONS_TIMEOUT` (seconds, 0.05–900) | 300 |
| Client tool timeout | `tool_timeout_sec` in `[mcp_servers.aitask_questions]` | 360 — keep it above the form deadline |
| State directory | `AIT_QUESTIONS_STATE_DIR` | `${XDG_STATE_HOME:-~/.local/state}/aitasks/questions` |
| Multi-select encoding | `AIT_QUESTIONS_MULTISELECT` | `text` |

State is one SQLite file outside the project, so it cannot be committed and a
git worktree — a different real path — is a separate scope. Diagnostic event
history per occurrence is bounded; answers and receipts are not part of it.

## When the server is not there

If the `mcp` package is missing the launcher exits non-zero with the reason on
stderr and Codex reports the server as failed. The mapping then has the agent
ask in plain prose and end its turn. Re-run `ait setup` to repair, and restart
Codex.

## Limits

- The server serves questions; it does not decide what a workflow does with
  them. Everything on the agent's side of the tool call — ending the turn,
  matching a prompt message to a question, claiming before acting — is
  instruction-following by the model.
- The shadow's workflow-phase signal reads the screen only: it recognizes an
  open form, not a question waiting at the prompt.
- For a hand-started Codex (daemon-hosted server) the waiting-at-the-prompt
  indicator cannot name the pane. Every hand-started Codex whose working
  directory is inside the project is marked `codex_question_unassociated`
  while the question waits, including one that shows another conversation
  (after `/new`, or a second session). On 0.167.2 a question server can
  outlive its client, so the kind can also mark a pane when the conversation
  that asked has been closed. Codex offers nothing that would narrow this.
- `ait monitor` watches agent windows only; a Codex started by hand in a
  window with another name is not watched at all.
- Corrupt or locked state is reported as an error. It never reads as answered.
- Chatlink's Q&A relay is a separate transport with its own terminal timeout
  and is unchanged.

## Tests

```bash
python3 tests/test_aitask_questions.py            # store
python3 tests/test_aitask_questions_selection.py  # multi-select protocol
bash tests/test_setup_questions_server.sh         # seed, merge, tier, launcher
bash tests/test_gate_codex_approvals.sh           # receipt guard on approval gates
<venv-python> tests/test_aitask_questions_mcp.py  # real STDIO server; needs the mcp package
```
