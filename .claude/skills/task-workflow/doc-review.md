# Documentation Review Procedure

Keeps a task's documentation under the project's configured doc-update guide
from the first review to the commit. It reviews the documentation pages the task
changed, checks the facts the task introduced on them, applies feedback under the
guide's rules, and stops a commit whose documentation is not the revision that
was reviewed.

Referenced from `SKILL.md` Step 8:

- `## Review round` — before every approval prompt;
- `## Applying feedback to documentation` — in the "Need more changes" branch;
- `## Commit check` — first action of the "Commit changes" branch;
- `## Final commit guard` — immediately before the code commit.

The evidence lives in a **review record** kept by
`./.aitask-scripts/aitask_doc_review.sh` (design record:
`aidocs/framework/doc_review_record.md`). Every result in it is bound to the
exact bytes reviewed, the guide they were reviewed against, and the
implementation files the checked claims rest on. This procedure never judges
freshness itself: it reads the helper's lines.

**A task that changed no documentation costs one `status` call per round and
shows nothing.** Everything below the set derivation applies only when the set
is not empty.

## Running the helper

Run every command from the directory the work is in (the worktree in worktree
mode): pages and the record are relative to it. The guide is resolved against
the checkout the helper script itself lives in, so in a worktree whose `aitasks/`
was not linked, run the main checkout's copy of the script from the worktree.

Every verb prints `KEY:value` lines and exits 0 — read the lines, never the
status — except `guard`, whose exit status **is** the decision (see
`gate-cli.md` for that convention). Field text is percent-encoded: decode `%0D`,
`%0A`, `%7C`, then `%25`.

The guide state is the helper's `GUIDE:` line, never a second resolution:

| Line | Meaning |
|---|---|
| `GUIDE:ok\|<path>` | the configured guide (or the seeded default) is readable |
| `GUIDE:none` | the project configures no guide and has no default one |
| `GUIDE:error\|<reason>` | the configuration or the guide could not be read — **not** "no guide" |

## Task-owned documentation set

1. **Guide state.** Run `./.aitask-scripts/aitask_doc_review.sh status <task_id>`
   (no paths) and read its `GUIDE:` line.
   - `GUIDE:none` → the set is empty by definition. Say once per round "no
     doc-update guide configured — documentation review not run", and carry that
     sentence into the approval prompt's question text.
   - `GUIDE:error|<reason>` → the documentation could not be checked, which is
     never the same as "there is none".

     **⚠️ NON-SKIPPABLE — Auto mode and execution profiles do NOT bypass this prompt.**
     It surfaces a broken configuration that would otherwise read as an
     all-clear. Execution profiles (currently: none covers it), auto mode /
     'work without stopping' directives and generic 'don't ask' instructions do
     not cover it. The only valid skip is the user deciding it in chat first.

     Use `AskUserQuestion`:
     - Question: "The documentation guide could not be resolved (\<reason\>), so this task's documentation cannot be checked against it. `aitasks/metadata/project_config.yaml` must be readable YAML and `doc_update.guide` must name a readable file. How would you like to proceed?"
     - Header: "Doc guide"
     - Options:
       - "Retry" (description: "I fixed it — resolve the guide again")
       - "Continue to the review prompt" (description: "Show the review prompt with this error stated; the commit stays blocked until the guide resolves")

     "Retry" → repeat this step. "Continue to the review prompt" → end the round
     with no set and state the error in the approval prompt's question text. The
     `## Commit check` will refuse the commit while the error stands.
2. **Attribute the change.** Run
   `./.aitask-scripts/aitask_change_surface.sh list <task_id>`. Do **not**
   hand-roll this with `git diff` or `git status`: those return the whole dirty
   tree of a shared checkout.
   - `COMMITTED:` proves one thing: an earlier commit tagged with this task
     changed the path. It says **nothing about what happened to the path since
     that commit** — the helper prints the one label whether or not another
     task committed a later version, and whether or not the file has
     uncommitted edits. A clean `git status` does not settle it either: it only
     says the file matches `HEAD`, and `HEAD` may hold another task's
     replacement. Ask for each such page:

     ```bash
     ./.aitask-scripts/aitask_doc_review.sh since-task-commit <task_id> -- <page>...
     ```

     `SINCE:same|<commit>|<path>` → the page is still what this task last
     committed: it is this task's. `SINCE:changed|<commit>|<path>` → it differs,
     and each `LATER_COMMIT:<sha>|<subject>` line names a later commit that
     touched it. The revision at `<commit>` is this task's; **everything after
     it is yours to account for exactly like a `TASK:` path below** — a later
     commit tagged with another task is that task's text, not this one's.
     `SINCE:unknown|…` is not "same": treat it as changed.
   - `TASK:` paths are this task's **when you can account for the change**.
     `TASK:` is a declared signal, not a proven one: it means the task's plan
     names the path, and a plan also names files it only reads or cites. On a
     shared checkout another session's edit to such a file is classified `TASK:`
     too. So include a `TASK:` documentation path when this session edited it in
     this run, or when its diff is plainly this task's work. One you cannot
     account for is **not** reviewed or edited on that signal alone: put it into
     the same "Doc scope" question as the `UNKNOWN:` paths below, saying that
     the plan names it and that you did not change it.
   - `OTHER:` paths never are.
   - An `UNKNOWN:` path is included **without asking only when this session
     itself created or edited it in this run** — say so when you do. Any other
     `UNKNOWN:` documentation path is asked about once and the answer is kept
     for the rest of the run:

     **⚠️ NON-SKIPPABLE — Auto mode and execution profiles do NOT bypass this prompt.**
     Whether a path another session may own is reviewed and committed with this
     task is the user's decision. Execution profiles (currently: none covers
     it), auto mode / 'work without stopping' directives and generic 'don't ask'
     instructions do not cover it. The only valid skip is the user deciding it
     in chat first. A non-interactive profile **excludes** every such path and
     says which ones it excluded.

     Use `AskUserQuestion`, naming each path and why it is unknown ("changed
     after this task was claimed and not named in its plan", or "named by the
     plan but already dirty when the task was claimed") in the question text:
     - Header: "Doc scope"
     - Options: "Include all" / "Choose a subset" (`multiSelect: true`, one option per path) / "Exclude all"
3. **Keep the documentation pages.** From the attributed paths keep those that
   are documentation pages under the documentation roots **the guide names** —
   the guide is the source of truth for where documentation lives. A page is a
   text document a reader reads; images, data files and layout files are not
   pages. A page the task deleted or renamed away **stays in the set**: its
   removal is part of what is reviewed.
4. **Scope that shrank is reported.** A `DROPPED:<path>` line from `status`
   names a page reviewed earlier that is no longer in the set. Say so; never
   ignore it.

## Review round

Runs before every Step 8 approval prompt — the first one and every one after
"Need more changes".

1. **State.** Derive the set and run
   `./.aitask-scripts/aitask_doc_review.sh status <task_id> -- <set>...`. Each
   `PAGE:<state>|<path>` line says what that page needs:

   | State | Meaning | Needs |
   |---|---|---|
   | `current` | reviewed bytes, same guide, claims checked, their sources unchanged | nothing — reuse the `RESULT:` line |
   | `changed` | the page differs from the reviewed bytes | full review |
   | `rekeyed` | the guide or the review procedure changed since the review | full review |
   | `unreviewed` | no result recorded | full review |
   | `claims_pending` | level, prose and reader results stand; the claims were never checked, or an implementation file they rest on changed | claim check only |
   | `deleted_current` | the page is gone and the fate of its facts is recorded | nothing — reuse the `FACT:` lines |
   | `deleted_unreviewed` | the page is gone and nothing records where its facts went | deletion outcome |
   | `unreadable` | not a readable regular file — a symbolic link counts, whatever it points at — or not a repo-relative path | stop and report it |

   A `docs_updated` gate run that reviewed and applied a page shows up here as
   `claims_pending` with `source=gate:<run-id>`: its level, prose and reader
   results are reused **because** the applied page is byte-identical to the text
   the gate's review evaluated and the guide is the same. An old gate pass is
   never evidence by itself — a page edited since reads `changed`.

   **Open the round with `begin` exactly when at least one page needs a full
   review or a deletion outcome** (`changed`, `rekeyed`, `unreviewed`,
   `deleted_unreviewed`), and before you read the guide for either:

   ```bash
   ./.aitask-scripts/aitask_doc_review.sh begin <task_id>
   ```

   It freezes the guide and the review procedure and prints `GUIDE_COPY:<file>`
   (absent under `GUIDE:none`), `PROCEDURE_COPY:<file>` and `REVIEW_KEY:<k>`.
   From here on in this round, **read the guide from `GUIDE_COPY`, never from
   its live path**, and use `<k>` for every `stamp` and `stamp-deleted`. One
   `begin` per round. `BEGIN_REFUSED:<reason>` → handle it as `GUIDE:error`
   above. A round whose only work is `claims_pending` pages or dispositions runs
   no `begin`.
2. **Full review** (`changed`, `rekeyed`, `unreviewed`). Read and follow the
   documentation review skill (`aitask-docs-review`) **through the frozen copy
   `begin` printed as `PROCEDURE_COPY`**, with those pages' live paths and
   `--caller audit --evidence <task_id> --review-key <k> --budget <BUDGET_LEFT>`.
   It judges each page on a frozen snapshot and reports `evidence=<sha>` for it.
   - A page tested again reuses its earlier fresh-reader questions: keep them in
     `.aitask-gates/<task_id>/doc_review/questions/<page path>` and pass them
     back.
   - Subtract what the review used:
     `./.aitask-scripts/aitask_doc_review.sh budget <task_id> --spend <BUDGET_USED>`.
3. **Claim check** — every page under full review, and every `claims_pending`
   page. The level and prose checks do not ask whether the page is *true*; this
   step does, for the claims **this task introduced or changed** and no others:
   all claims of a new page, otherwise the claims in the task's own diff of that
   page (commands, flags, paths, defaults, output, described behaviour).
   - For each claim, find the implementation file it rests on, take its hash
     **before** verifying — `./.aitask-scripts/aitask_doc_review.sh digest -- <file>...` —
     then verify the claim against that file (read the code; run a read-only
     command where that settles it). Give `digest` each implementation file as
     a path relative to the repository root, with no leading `/` and no `..` —
     the same path step 6's `--basis` takes; `digest` refuses any other form
     (`DIGEST_FAILED:invalid_path`).
   - A claim found wrong is **corrected or dropped with the reason**. It is
     never recorded as a finding to defer. Correcting it edits the page, so the
     page is a full-review page from then on (step 5).
   - A claim that cannot be verified is a finding and needs a disposition like
     any other (step 7). Write those findings to a JSON list of
     `{"finding": …, "disposition": …}` and pass it as
     `--claim-findings-file`: `--claims findings:<n>` is accepted only with
     exactly `<n>` entries there, and `--claims ok` only with none. A count
     with no findings behind it is refused (`claim_findings_mismatch`).
   - A claim that rests on no implementation file (a design statement) is
     recorded with its source in place of a basis.
   - A page under full review carries the result into its `stamp` (step 6). A
     `claims_pending` page is finished **without** a new review:

     ```bash
     ./.aitask-scripts/aitask_doc_review.sh stamp-claims <task_id> \
         --claims <ok|findings:N> [--basis <sha>:<file>]... \
         [--claim-findings-file <file>] -- <page>
     ```

     Its level, prose and reader results and its findings are the `RESULT:` and
     `FINDING:` lines `status` printed, so this works in a session that never saw
     the original review. `stamp-claims` takes no key and needs no `begin`. Its
     `STAMP_REFUSED:guide_changed` means the page became `rekeyed` meanwhile, and
     `page_changed` that it was edited: either way it is now a full-review page.
     `--basis` takes the same zero-or-more form as in step 6.
4. **Deletion outcome** (`deleted_unreviewed`), under this round's `begin`. A
   fact cut from the documentation moves; it is never silently deleted.
   - Find the removed page's last version:

     ```bash
     ./.aitask-scripts/aitask_doc_review.sh prior <task_id> -- <page>
     ```

     `PRIOR:head|HEAD:<path>` (the deletion is not committed yet),
     `PRIOR:commit_parent|<sha>^:<path>` with `DELETED_BY:<sha>|<subject>` (an
     earlier commit of this task already removed or renamed it) — read either
     with `git show <that spec>` — `PRIOR:snapshot|<file>` (created and removed
     within the task), or `PRIOR:none` (it never had a committed or reviewed
     version).
   - List its facts and write, for each, where it now lives or why it was
     dropped — the guide in `GUIDE_COPY` says which page owns which kind of
     detail — as a JSON list of `{"fact": …, "disposition": …}`. A rename is one
     entry, "moved to `<new path>`", and the new path is reviewed as a page.
     With `PRIOR:none` the one entry states that the page never had a committed
     or reviewed version.
   - Record it, passing the `PRIOR_SPEC:` value `prior` printed. That value
     names the **content** you read, so if the removed page's last version
     changes before you record — or later, before the commit — the stamp is
     refused (`prior_mismatch`) or the page reads `deleted_unreviewed` again,
     and you redo this step from `prior`:

     ```bash
     ./.aitask-scripts/aitask_doc_review.sh stamp-deleted <task_id> \
         --review-key <k> --prior <PRIOR_SPEC> --facts-file <file> -- <page>
     ```
5. **Apply what the review found.** The audit caller reports and edits nothing,
   so you apply the fixes it calls for, under the guide: the page's type and
   declared level decide what belongs on it, and a fact cut from one page goes
   to the page that owns it. **Every page you edit — including a receiving page
   that was not in the set — joins the set and goes through steps 2 and 3
   again.** Repeat until a pass leaves every page as it found it, for at most
   **3** passes.

   **If the 3rd pass still edits a page**, stop the loop. Show which pages keep
   changing and what each pass changed in them, then ask. This is the user's
   decision — no profile key covers it, and a non-interactive profile never
   reaches it, because `doc_review` is off there. Use `AskUserQuestion`:
   - Question: names the pages still changing after 3 passes, then asks how to proceed.
   - Header: "Doc review"
   - Options:
     - "Run another pass" (description: "Review the changed pages once more and apply what it finds")
     - "Final review without edits" (description: "Review the pages exactly as they stand, apply nothing, and record each finding with a disposition")
     - "Stop here" (description: "Leave the task in flight at Step 8, uncommitted")

   "Run another pass" → one more round of steps 2–5; the same question comes
   back if that pass edits a page too. "Final review without edits" → run steps
   2 and 3 once more over the pages **exactly as they now stand** and apply
   **nothing**: every finding gets a step-7 disposition (deferred to a named
   task or note, or left as it is with the reason), and the stamps in step 6
   come from that review. A stamp records the snapshot its review read, and the
   final documentation guard rejects a page whose bytes moved since, so this is
   the only route that may stamp unresolved findings after the loop. Any edit
   made after that review voids it and returns to this loop. "Stop here" → show
   the **Stopped** banner (see `workflow-end.md`) with `outcome=in-flight`,
   reason "documentation review did not converge after 3 passes", next "`/aitask-pick <task_id>`",
   and end the workflow; the task stays `Implementing` with its changes
   uncommitted.
6. **Stamp** each reviewed page with what the review reported:

   ```bash
   ./.aitask-scripts/aitask_doc_review.sh stamp <task_id> --review-key <k> \
       --snapshot <evidence sha> --level <…> --prose <…> --reader <…> \
       --claims <ok|findings:N> [--basis <sha>:<file>]... \
       [--unresolved-file <file>] [--claim-findings-file <file>] -- <page>
   ```

   `--unresolved-file` is a JSON list of `{"finding": …, "disposition": …}`.
   `--basis` is optional and repeatable, one flag per value: pass one for each
   implementation file a checked claim rests on. Its value is the hash from
   that file's `SHA:<sha>|<file>` line in step 3's `digest` output and the
   file's original path, joined with a colon (`<sha>:<file>`). Never pass the
   `SHA:` line itself, which is refused as `invalid_basis`, and take the path
   as you gave it to `digest`, not the line's percent-encoded field. Leave it
   out when no claim rests on an implementation file: the page has no claims
   of this task to check, or its claims are design statements recorded with
   their source (step 3). Values listed after a single `--basis` are read as
   page paths, and the stamp is refused (`takes exactly one path`).
   `STAMP_REFUSED:` is never worked around:
   - `guide_changed`, `key_copy_missing`, `key_copy_tampered`, `unknown_key` —
     this round's guide evidence is gone. Start the round again from `begin`.
   - `snapshot_missing`, `snapshot_tampered` — review that page again (step 2).
   - `basis_changed|<file>` — an implementation file changed after you verified
     against it. Redo the claim check for that page (step 3).
7. **Every unresolved finding gets a disposition before the prompt.** Either it
   was fixed (then it is no longer unresolved), or it is deferred — naming the
   follow-up task or note that will carry it — or it is left as it is, with the
   reason. **No finding may stay `open`.** A finding carried over from a
   `docs_updated` run arrives `open`; give it its disposition with:

   ```bash
   ./.aitask-scripts/aitask_doc_review.sh dispose <task_id> \
       --unresolved-file <file> -- <page>
   ```

   The file holds the same findings in the same order — the review's, then the
   claim check's — with only the dispositions changed.
8. **Fresh-reader tests left out by the budget.** For a page that came out
   `reader=not-run(cap)` **in this round**:

   **⚠️ NON-SKIPPABLE — Auto mode and execution profiles do NOT bypass this prompt.**
   Running more tests than the budget allows is the user's authorization to
   give. Execution profiles (currently: none covers it), auto mode / 'work
   without stopping' directives and generic 'don't ask' instructions do not
   cover it. The only valid skip is the user deciding it in chat first. A
   non-interactive profile never asks and never extends the budget.

   Use `AskUserQuestion`:
   - Question: names each such page and the remaining budget, then asks whether to test them.
   - Header: "Reader"
   - Options: "Run more fresh-reader tests" (description: names the pages) / "Continue without them"

   "Run more fresh-reader tests" →
   `./.aitask-scripts/aitask_doc_review.sh budget <task_id> --grant <number of pages>`,
   then review those pages again. A page already recorded as `not-run(cap)` and
   unchanged since is not asked about again.
9. **Present.** Record the scope the approval prompt is about to show, then
   build its summary:

   ```bash
   ./.aitask-scripts/aitask_doc_review.sh status <task_id> --mark-presented -- <final set>...
   ```

   It must end `SET:current` (or `SET:empty`) with `OPEN_FINDINGS:0` and print
   `PRESENTED:stored`. If it does not, the round is not finished: go back to the
   step its `PAGE:` lines call for. The summary block for the prompt carries, per
   page, `level=`, `prose=`, `reader=`, `claims=` and where the result came from
   (this round / reused / the `docs_updated` run); then each unresolved finding
   with its disposition; then each deleted or renamed page with where its facts
   went. An empty set returns no block — except the one sentence step 1 of the
   set derivation asks for.

## Applying feedback to documentation

How "Need more changes" is carried out whenever the feedback changes, or may
change, a documentation page — or the behaviour a page this task changed
describes. It applies in the same way to concerns forwarded from a shadow agent
and to feedback the user typed:

- **Each item is a finding to investigate, not text to transcribe.** A forwarded
  concern is another agent's claim about the change; typed feedback is a request
  whose intent you must still place correctly.
- **Verify its factual claims against the implementation before editing
  anything.** A concern that is wrong is answered with the evidence, not with an
  edit.
- **Wording offered in the item is advisory** unless the user explicitly asks
  for that exact text.
- **A confirmed fix goes on the page that owns that kind of detail**, at that
  page's declared level, under the guide's page-type and reader-level rules —
  not on whichever page the item happened to quote. Reference detail does not
  land in a how-to because a concern about the how-to mentioned it; the how-to
  and the receiving page are both reviewed afterwards.
- **A fact that moves is recorded** (from which page, to which page). A fact
  found wrong is corrected, or dropped with the reason.
- **When the feedback changes the implementation, revisit what the task
  documented about it.** The next round reports the pages whose recorded sources
  changed as `claims_pending`. Also re-check any claim this task wrote about the
  changed behaviour whose source was not recorded.
- **Report one resolution per item:** fixed (and where), already addressed (with
  the evidence), incorrect (with the evidence), or deferred (with its
  disposition). Log them in the plan file's change-request entry.

Then return to the top of Step 8: the review round runs again on what changed.

## Commit check

First action after the user picks "Commit changes", before anything is written.

Derive the set again and run:

```bash
./.aitask-scripts/aitask_doc_review.sh status <task_id> --against-presented -- <set>...
```

Continue to the commit **only** on `SCOPE:same` together with either
`SET:current` and `OPEN_FINDINGS:0`, or `SET:empty`.

Anything else — a page edited, created, renamed or deleted since the prompt, a
guide that changed, appeared, disappeared or could not be resolved
(`SET:unverifiable`), a set that changed or emptied, an implementation file a
claim rests on that changed, an unreadable record — **commits nothing**. Say
which page or which scope fact is stale and why, run `## Review round`, and
return to the top of Step 8 so the approval prompt is issued again with the
refreshed results.

A `RECORD:unreadable` record is never repaired by guessing: show the user the
file (`.aitask-gates/<task_id>/doc_review/record.json`), and review again from
an empty record only once they have removed it.

## Final commit guard

The last action before the code commit — after the plan file was consolidated,
both attribution procedures ran and `<changed_code_files>` was chosen. Minutes
pass between the commit check and this point, and other work happens in between.

1. Derive the set again. Among `<changed_code_files>` pick out the documentation
   pages (the same documentation-roots rule as the set) and split them by what
   the commit will do with each:
   - a page that exists in the working tree has its **content** committed →
     `--committing <page>`;
   - a tracked page that no longer exists has its **removal** committed →
     `--committing-deleted <page>`.

   `git commit -- <paths>` takes both from the working tree with no `git add`.
2. Run the commit **chained behind the guard, in one command**, so that no code
   commit can be created unless the guard succeeded:

   ```bash
   if ./.aitask-scripts/aitask_doc_review.sh guard <task_id> \
        --committing <doc page in the commit that exists>... \
        --committing-deleted <doc page in the commit that was removed>... \
        -- <documentation set>...; then
     git add -- <changed_code_files_git_does_not_track_yet> &&
     git commit -F - -- <changed_code_files> <<'EOF'
   <issue_type>: <description> (t<task_id>)

   <optional imported contributor block>
   <optional code-agent trailer>
   EOF
   else
     rc=$?
     echo "DOC_GUARD_FAILED:$rc"
     exit "$rc"
   fi
   ```

   Drop the `git add` line, and the `&&` with it, when every file is already
   tracked. **The `else` branch is load-bearing:** a bare `if …; then …; fi`
   returns 0 when the guard fails and no branch runs. In the `else`, `$?` is the
   guard's own status, so the whole command fails with it — 1 for
   `GUARD:blocked`, and whatever a crashed or missing helper returned (127, for
   one), which prints no `GUARD:` line at all. `DOC_GUARD_FAILED:<rc>` is
   printed for exactly that case. The guard comes before the `git add`, so a
   failed guard stages nothing either.
3. **The commit happened only when all three hold:** the command's exit status
   is 0, its output has `GUARD:clean`, and it has git's `[<branch> <sha>]` line.
   Anything else — a non-zero status, `DOC_GUARD_FAILED:`, `GUARD:blocked`, a
   missing `GUARD:clean` — is the failed route: **there is no code commit, and
   the plan-file commit that follows is not run either.** Show the guard's
   reason and its stale `PAGE:` / `COMMIT_PATH:` lines — or, when the helper
   printed no verdict, its status and its error output — run `## Review round`
   for the affected pages, and return to the top of Step 8: the approval prompt
   is issued again. A helper that keeps failing without a verdict is reported to
   the user at that prompt; it is never worked around by committing unguarded.
   The consolidated plan file stays as written and is consolidated again after
   the next approval.
4. A task with no documentation (`SET:empty`, no `--committing` argument) passes
   the guard and commits exactly as before.
5. **When your agent commits the reviewed change through
   `./.aitask-scripts/aitask_gate.sh commit-approved`** rather than `git commit`
   — its tool mapping says so, and such an agent must not run `git commit` for
   the reviewed change — the guard goes immediately before that call, in the
   same shape:

   ```bash
   if ./.aitask-scripts/aitask_doc_review.sh guard <task_id> \
        --receipt <session_id>:<receipt_id> \
        --committing <doc page among the review question's artifacts>... \
        --committing-deleted <doc page among its deleted paths>... \
        -- <documentation set>...; then
     ./.aitask-scripts/aitask_gate.sh commit-approved <task_id> \
         <session_id>:<receipt_id> <message-file>
   else
     rc=$?
     echo "DOC_GUARD_FAILED:$rc"
     exit "$rc"
   fi
   ```

   The paths checked are the ones the approval bound — the review question's
   `artifacts` and `deleted` lists — because those, with the bytes stored when
   the question was asked, are what `commit-approved` commits. That stored
   snapshot stays the commit's input. The guard adds one question only: is the
   documentation among those paths the reviewed one?

   `--receipt` makes the guard ask the receipt store first, and it prints what
   it learned as `RECEIPT_OUTCOME:<outcome>`:

   | Outcome | Meaning | What the guard does |
   |---|---|---|
   | `applied\|<commit>` | an earlier run already landed this receipt's commit on its branch, and stopped before recording the gate | `GUARD:clean\|existing_commit`, whatever changed since — nothing new can land |
   | `prepared\|<commit>` | an earlier run created the commit object but never moved the branch; `commit-approved` would build it again on the current tip and land it | evaluates normally |
   | `none` | no commit exists for this receipt | evaluates normally |
   | `unknown\|<reason>` | the store could not be asked | evaluates normally |

   Read the result of the whole command in this order:
   - **Exit status 0 with `COMMIT:committed|<commit>`,
     `COMMIT:duplicate|<commit>` or
     `COMMIT:committed_index_not_refreshed|<commit>`** → the commit exists.
     There is no `[<branch> <sha>]` line on this path, and its absence means
     nothing. After `GUARD:clean|existing_commit` the answer is `duplicate`: the
     original commit, and no second one. Record the gate with the same
     `approval=` as your tool mapping says.
   - **`COMMIT_REFUSED:<reason>` (exit status 3, and no `DOC_GUARD_FAILED:`
     line)** → `commit-approved` ran and refused. Its existing handling is
     unchanged: nothing was committed; show the current change and ask for the
     review again under a new `opening`.
   - **`DOC_GUARD_FAILED:<rc>`** → the guard stopped before `commit-approved`
     ran in this call. **Do not conclude from that alone that the receipt is
     unclaimed or that no commit exists** — read `RECEIPT_OUTCOME:`:
     - `none` → nothing was committed for this receipt. Refresh the affected
       review, return to the top of Step 8 and ask again under a new `opening`.
     - `prepared|<commit>` → the receipt is claimed and its commit never landed.
       Nothing landed in this call either, and the branch tip is where it was.
       Refresh the affected review, return to the top of Step 8 and ask again
       under a new `opening`; the old claim simply stays unapplied.
     - `unknown|<reason>`, or no `RECEIPT_OUTCOME:` line at all → a commit
       landed by an earlier run cannot be ruled out. **Before asking the user
       anything**, run
       `./.aitask-scripts/aitask_gate.sh commit-outcome <task_id> <session_id>:<receipt_id>`
       again and act on its answer: `COMMIT_OUTCOME:applied|<commit>` → run the
       guarded block again (it will be `existing_commit`); `none`, `prepared` or
       `other` → as above. If it is still `unknown`, say so and stop for the
       user rather than re-asking the review over a commit that may exist.

   In every `DOC_GUARD_FAILED:` case no gate is recorded and no plan commit is
   made in this call.

On the `git commit` path the guard and the commit are two processes, so an edit
landing between them is not excluded. Committing from an immutable snapshot of
what was reviewed is a separate piece of work.

## Notes

- **Why a record and not a rule.** "Review again whenever a page changes" cannot
  tell a page that changed from one that did not, and cannot see an edit made
  while the approval prompt was open. The record answers both from the bytes.
- **The helper reports evidence; you judge the documentation.** A matching hash
  proves which revision was reviewed. Whether the page is accurate and well
  placed is what the review and the claim check decide.
- **Residual limit.** A claim whose implementation file you did not record as a
  basis is not flagged when that file changes. The feedback rules above cover it
  by asking you to re-check the task's claims about changed behaviour.
- **The `docs_updated` gate and this procedure are independent.** Step 8 skips a
  procedure gate that is already `pass` or `skip`; this procedure runs on every
  round regardless, which is what catches a documentation edit made after an old
  gate pass.
