# Documentation review record

Design record for the review record behind task-workflow Step 8's documentation
review (t2369). Read it when editing `.aitask-scripts/aitask_doc_review.sh`,
`.aitask-scripts/lib/doc_review_record.py`,
`.claude/skills/task-workflow/doc-review.md`, the evidence mode of
`.claude/skills/aitask-docs-review/SKILL.md`, step 3b of
`.claude/skills/aitask-gate-docs-updated/SKILL.md`, or the
`aitask_gate.sh commit-outcome` verb.

The user-facing description is
`website/content/docs/skills/aitask-pick/documentation-review.md`.

## What it is for

Step 8 asks one question twice before a commit: is the documentation this task
is about to commit the revision that was reviewed? A rule such as "review again
whenever a page changes" cannot answer it, because it cannot tell a changed page
from an unchanged one, and cannot see an edit made while the approval prompt was
open. The record answers from content hashes.

The helper reports evidence. Whether a page is accurate and well placed is
decided by the review and the claim check, which the agent performs.

The Step 8 review is opt-in per execution profile: `doc_review: true` renders it
(the shipped `fast` profile sets it), and an absent key or `false` renders
Step 8 without it. Under such a profile the workflow's own review writes no
record, and the code commit runs by path with no guard. The `docs_updated`
gate is separate: when a task declares it and Step 8 dispatches it,
`aitask-gate-docs-updated` still runs `begin` and `stamp` on the same record,
whatever the profile's `doc_review` says. Profile semantics:
`.claude/skills/task-workflow/profiles.md`, "Documentation review".

## Where it lives

`$AIT_DOC_REVIEW_DIR` (default `.aitask-gates`) `/<task_id>/doc_review/`,
relative to the directory the helper runs in:

| Path | Content |
|---|---|
| `record.json` | the record, `format: 1` |
| `record.lock` | `flock` target for every write |
| `snapshots/<sha256>` | frozen, content-addressed copies (mode 0444) of reviewed text, of the guide and of the review procedure |
| `questions/<page path>` | a page's fresh-reader questions, written by the agent so a re-test can reuse them; the helper never reads it |

`.aitask-gates/` is gitignored, so the record does not outlive the checkout. The
durable copy of the last results is the plan file's Final Implementation Notes
(`Documentation review`).

Every write is a locked read-modify-write followed by an atomic replace
(`lib/atomic_write.py`). The rename alone would not serialize two writers.

## Record shape

```
format              1
reader_budget_left  int; absent means the default, 3
keys                { <review key>: { guide_sha, procedure_sha, at } }   issued by `begin`
page_snapshots      { <path>: <sha> }      the last snapshot taken for a path (feeds `prior`)
presented           { guide_state, review_key, paths[], at }   the scope of the last approval prompt
entries             { <path>: <entry> }
```

An entry is one of two kinds:

- `page`: `page_sha256`, `review_key`, `level`, `prose`, `reader`, `claims`,
  `claim_findings` (`[{finding, disposition}]`; exactly N entries for
  `claims=findings:N`, none otherwise — `claim_findings_mismatch`), `basis` (`[{path, sha256}]`), `unresolved` (`[{finding, disposition}]`),
  `source` (`step8` or `gate:<run-id>`), `reviewed_at`, and `claims_checked_at`
  once `stamp-claims` has run;
- `deleted`: `review_key`, `prior`, `facts` (`[{fact, disposition}]`),
  `reviewed_at`.

A record that is not valid JSON, is not a mapping, has another `format`, or
holds an entry of an unknown kind is **unreadable**. It is never read as empty:
`status` reports `RECORD:unreadable` and `SET:unverifiable`, and every writing
verb refuses (`record_unreadable`) instead of replacing it.

## The review key

`sha256("doc-review-key/v1\nguide:<g>\nprocedure:<p>\n")`, where `<g>` is the
sha256 of the guide's bytes or the literal `none`, and `<p>` is the sha256 of
`.claude/skills/aitask-docs-review/SKILL.md` or the literal `missing`.

Both are inputs the review consumes, so both are in the key: a changed review
procedure invalidates results exactly as a changed guide does. Freshness is by
content, never by stat.

Guide resolution is tri-state and done by the helper, not by
`aitask_resolve_config_path.sh`, whose contract prints the same empty line for
"no guide" and "could not run":

| State | When |
|---|---|
| `ok` | `doc_update.guide`, else `aitasks/metadata/doc_update_guide.md`, names a readable file (the candidate order of `config_utils.resolve_config_path`) |
| `none` | the config was read (or does not exist) and neither candidate is a file |
| `error` | the config is unreadable, unparseable or not a mapping, PyYAML is missing, or the guide file exists and cannot be read |

Under `error` there is no key and no verdict (`SET:unverifiable`).

The guide and the procedure are resolved against the repository the script lives
in (`--guide-root` / `AIT_DOC_REVIEW_GUIDE_ROOT` are test seams). Pages and the
record are relative to the current directory.

## Page states

Computed from the live tree on every call; nothing about a state is stored.

| State | Condition |
|---|---|
| `current` | `page` entry; live bytes hash to `page_sha256`; key matches; `claims` is not `not-run`; every basis file still hashes as recorded |
| `changed` | `page` entry; live bytes differ |
| `rekeyed` | bytes match; key differs |
| `claims_pending` | bytes and key match; `claims=not-run`, or a basis file changed or is gone |
| `unreviewed` | the file exists and there is no `page` entry (a `deleted` entry for an existing file counts as none) |
| `deleted_current` | the file is absent; `deleted` entry with the current key whose `prior` is still the one `prior` computes |
| `deleted_unreviewed` | the file is absent; no `deleted` entry, another key, or a `page` entry |
| `unreadable` | the path exists and is not a readable regular file, or is a symbolic link, or it is not a safe repo-relative path |

Set verdict: `unverifiable` when the record is unreadable, the guide is in
`error`, or a page is `unreadable`; else `empty` for zero paths; else `current`
when every page is `current` or `deleted_current`; else `stale`.

The caller passes the set. The helper never scans the working tree, which is
what keeps another session's edits from entering or invalidating a task's
reviewed set.

## Why evidence is a frozen copy

Three inputs can change between the moment a reviewer reads them and the moment
the result is written. Each is frozen first, and each stamp verifies the frozen
copy.

- **The guide and the procedure.** `begin` reads both once, stores those bytes
  under `snapshots/`, and computes the key from them. The reviewer reads
  `GUIDE_COPY` and follows `PROCEDURE_COPY`. `stamp` and `stamp-deleted` take
  `--review-key` and refuse unless the key was issued by `begin`
  (`unknown_key`), its copies still exist and hash to it (`key_copy_missing`,
  `key_copy_tampered`), and the effective guide and procedure hashed at that
  moment still give the same key (`guide_changed`). Printing the key from the
  first page snapshot instead would let a guide edited after the reviewer read
  it be stamped as the guide of the review.
- **The page.** `snapshot` copies the text into a content-addressed file. The
  reviewer makes its final pass, and the fresh-reader test, on that file.
  `stamp --snapshot <sha>` re-hashes it (`snapshot_missing`,
  `snapshot_tampered`) and records `<sha>` as `page_sha256`. Hashing a draft
  after the review call would bind the result to whatever the draft holds by
  then.
- **The basis of a claim.** `digest` is taken before the claim is verified;
  `--basis <sha>:<path>` is re-hashed at the stamp (`basis_changed`). `digest`
  applies the same path check as `--basis` (repo-relative, no leading `/`, no
  `..` segment), so every path it hashes is one the stamp accepts; any other
  path prints `DIGEST_FAILED:invalid_path`.

`stamp` does not require the live page to equal the snapshot. The gate stamps a
draft that has not been applied yet; `status` later compares the applied page
with it.

## Which write needs what

| Verb | Judges against the guide | Key | Needs `snapshots/` |
|---|---|---|---|
| `stamp` | yes | `--review-key` from this round's `begin` | the key's copies and the page snapshot |
| `stamp-deleted` | yes (which page owns each fact) | `--review-key` from this round's `begin` | the key's copies |
| `stamp-claims` | no | none; the entry keeps its `review_key` | nothing |
| `dispose` | no | none | nothing |

`stamp-claims` and `dispose` require an existing `page` entry whose
`page_sha256` equals the live page and whose `review_key` equals the effective
key computed at that moment (`no_entry`, `page_changed`, `guide_changed`). They
read only `record.json` and the live tree. A session that resumes with the whole
`snapshots/` directory gone can therefore finish a `claims_pending` page from
what `status` prints, and a `rekeyed` page cannot be refreshed by a claim
update.

`begin` works from nothing (no record, no `snapshots/`), which is what a
deletion-only round relies on.

## Deleted pages

`prior` resolves the removed page's last version in this order: the path in
`HEAD`; the parent of the most recent commit that deleted it
(`git log -1 --diff-filter=D --no-renames -- <path>`), which covers a deletion
or rename an earlier commit of the task already made; the last snapshot recorded
for the path; `none`. `stamp-deleted --prior <spec>` recomputes it
(`prior_mismatch`), refuses a path that exists (`still_exists`) and needs at
least one fact with a disposition (`invalid_facts`).

The spec names content, not a location: `blob:<git blob id>` for both git
cases, `snapshot:<sha256>`, or `none`. A `HEAD` that moves to another version of
the page between `prior` and the stamp, or between the stamp and the commit,
therefore changes the spec, while committing the deletion (the same blob, then
reached through the deleting commit's parent) does not. `PRIOR_SPEC` values
contain no `|`, so an agent that forgets to quote the argument cannot turn it
into a pipe.

A symbolic link is never evidence. Git commits the link, not the bytes behind
it, so a hash taken through the link would stay valid when the link is pointed
at another file with the same text. `file_state` reports a link as unreadable
for pages, snapshots and basis files alike.

## The presented scope and the guard

`status --mark-presented` stores guide state, key and the sorted path list, and
only when the verdict is `current` or `empty`. `--against-presented` and `guard`
compare the current three with it (`SCOPE:same|changed|never_presented`). This
is what catches a set that emptied, a guide that appeared or disappeared, and a
page that left the set.

`guard` is the one decision verb: exit 0 for `GUARD:clean`, exit 1 otherwise. It
is clean when the scope is the same, the set is `current` with no `open` finding
or is `empty`, every `--committing` path is presented and `current`, and every
`--committing-deleted` path is presented and `deleted_current`. A path under the
wrong flag is a `mismatch`. It writes nothing.

Step 8 chains the commit behind it inside one `if`, with an `else` branch that
prints `DOC_GUARD_FAILED:<rc>` and exits with the guard's status. A bare
`if guard; then commit; fi` returns 0 when the guard fails.

### Attended Codex

Attended Codex commits the reviewed change through
`aitask_gate.sh commit-approved`, which commits the bytes stored when the review
question was asked. The guard goes in front of that call and takes
`--receipt <session_id>:<receipt_id>`. Before evaluating anything it runs
`aitask_gate.sh commit-outcome` (described in
`aidocs/codeagents/codex_questions.md`, "Committing a reviewed change"):

| `RECEIPT_OUTCOME` | Guard |
|---|---|
| `applied\|<commit>` | `GUARD:clean\|existing_commit`, without judging drift |
| `prepared\|<commit>` | evaluated normally |
| `none` (also `none\|other:<reason>`) | evaluated normally |
| `unknown\|<reason>` | evaluated normally |

Only `applied` is exempt. An interrupted run whose commit already landed must be
completable after the guide drifted, and `commit-approved` then answers
`duplicate`. A `prepared` receipt has a commit object that never reached its
branch; `commit-approved` would build it again on the current tip and move the
branch, which is a commit landing now.

On the `git commit` path the guard and the commit are two processes. Committing
from an immutable snapshot of what was reviewed is not done here.

## The `docs_updated` gate

Step 3b of the gate runs `begin`, follows `PROCEDURE_COPY`, passes
`--evidence <task-id> --review-key <key>`, and stamps each page of the review's
report under its destination path with the reported `evidence=` snapshot,
`--source gate:<run-id>` and `--claims not-run`. It computes no hash.

Step 8 then reads such a page as `claims_pending` exactly when the applied page
is byte-identical to the evaluated snapshot and the key is unchanged: level,
prose and reader results are reused and only the claim check runs. The gate does
not check claims, which is why it stamps `not-run` and never `ok`. An old gate
pass proves nothing by itself: an edited page reads `changed`.

## Limits

- A claim whose implementation file the agent did not record as a basis is not
  flagged when that file changes. The feedback rules in `doc-review.md` ask the
  agent to re-check the task's claims about changed behaviour.
- The documentation set and the basis lists are the agent's judgement; the
  helper checks what it is given. In particular `aitask_change_surface.sh`
  labels a path `COMMITTED:` for an earlier task-tagged commit whatever
  happened to it since. A clean `git status` does not settle it, because `HEAD`
  may hold a later commit by another task. `since-task-commit` therefore
  compares the working tree with the last commit tagged `(t<id>)` that touched
  the path (`git log -1 --fixed-strings --grep`) by content — the blob at that
  commit against `git hash-object` of the file, absent on both sides counting as
  equal, because `git diff` ignores an untracked recreation — names the later
  commits, and
  `doc-review.md` has the agent account for anything after that revision before
  including the page.
- Nothing forces an agent to call the helper. The instructions are pinned by
  `tests/test_doc_review_step8_contract.sh`.

## Tests

| File | Covers |
|---|---|
| `tests/test_doc_review_record.sh` | the helper: every state, every refusal, the guarded commit blocks run for real (status of the whole command, index, commit count) |
| `tests/test_doc_review_step8_contract.sh` | the Step 8 text, `doc-review.md` and the Codex tool mapping, each check with a mutant control |
| `tests/test_docs_review_contract.sh` | evidence mode of the review skill; gate step 3b |
| `tests/test_gate_codex_approvals.sh` (section 16) | `commit-outcome` against a real receipt store; the interrupted-run and prepared-receipt scenarios end to end |
