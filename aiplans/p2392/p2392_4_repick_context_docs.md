---
Task: t2392_4_repick_context_docs.md
Parent Task: aitasks/t2392_repick_with_prior_session_context.md
Sibling Tasks: aitasks/t2392/t2392_5_*.md, aitasks/t2392/t2392_6_*.md
Archived Sibling Plans: aiplans/archived/p2392/p2392_*_*.md
Base branch: main
Output branch: main
plan_verified:
  - claudecode/opus5_5 @ 2026-12-12 23:48
---

# t2392_4 — Docs for "Re-pick with context"

## Context

t2392_1–3 shipped an opt-in third way to bring a frozen agent back: `C` in
`ait frozenagent` re-picks the task and hands the new agent a bounded,
advisory digest of the frozen session. Nothing user-facing documents it yet
(no hit for `repick_context` / `Re-pick+ctx` under `website/content` or
`aidocs`). This task documents what shipped, at each page's reader level.

Design reference: `aiplans/p2392_repick_with_prior_session_context.md`.
**Document what shipped, not the plan.** Rules: current-state only;
`{{< relref >}}` for internal links; contributor-only detail goes to
`aidocs/`, never the site (doc guide, "Reader levels").

## Verified facts (plan verification, 2026-12-12)

Checked against the code and the three archived sibling plans. Every doc
statement must come from this table.

| Fact | Source |
|---|---|
| Key `C`, footer label `Re-pick+ctx`, **visible** in the footer (no `show=False`); rebindable like the others | `frozenagent_app.py:247` |
| `C` greys with `R`/`P`/`k` while that record has an op in flight (incl. its own preflight); acts on the highlighted row in list mode | `check_action` :972 |
| During the preflight the header note reads `checking context support…`, then `dispatching…` as for `P` | `action_repick_context` :1053, `_start_restore` :1140 |
| Refusals (exact): `Re-pick with context is not available: this project has no consumer — use P` / `…: the agent the re-pick would launch is unknown — use P` / `…: this record would relaunch as <kind> — use P`; also `This record has no task id — restore instead`, `cannot re-pick: the agent command could not be resolved`. `P` is the viewer's *active* re-pick key | `agent_restore.context_refusal_note` :410 |
| Gate is on the agent the launch will run (read from the dry-run command's `env AITASK_AGENT_STRING=` prefix), not the record's kind; with no stored agent string that is the destination project's `pick` default. Consumer kinds: `claudecode` only. Destination must ship `.aitask-scripts/aitask_repick_context.sh` and `.claude/skills/task-workflow/prior-session-context.md` | `repick_launch`, `context_blocker`, `CONTEXT_CONSUMER_*` :236-245 |
| CLI: `aitask_frozen.sh restore <id> --repick --with-context [--session NAME]`; a blocked record → `RESTORE_FAILED:<id>|context_unsupported:<…>`, exit 1, the record and capture untouched, nothing launched (no silent downgrade; see "Refusal scope"). `--with-context` without `--repick` or with `--all` is a usage error (exit 2). `ait ide` offers plain re-pick only | `aitask_frozen.sh:22,112`; `agent_restore.main` :1703-1708 |
| Build budget 5 s (`CONTEXT_BUILD_DEADLINE` 4 + reap 1), inside the restore's lease; viewer adds it to the settle timeout for `C` only | `agent_frozen_ops.py:196-205` |
| **Build/publish failure is silent to the agent:** whatever the reason (budget exhausted, record unreadable or changed, store unusable or inside a checkout, no usable content, publish timeout, module error…), `_prepare_context` returns not-published → `WARNING:<id>|context: none (<why>)` on the detached coordinator's stderr, `AITASK_RESTORE_CONTEXT` not set → helper `not_requested` → **no** "Prior session:" line; the launch is a plain re-pick | `agent_restore.py:1176-1205,1372-1388`; `aitask_repick_context.sh:29` |
| **A published digest can also produce no line:** `status` on a different task id → `task_mismatch` → silent (`## Detect`). So **no line = no confirmation**, never proof of which path happened. A published digest that cannot be read (`missing`, `expired`, `root_mismatch`, `invalid_env`, `store_*`) → the "could not be read" line | `repick_context._load_at` :1504; `prior-session-context.md` `## Detect` |
| **Expiry has two parts:** reads are refused once `expires_at` (created + 7 days) passes (`expired`); the files are removed only by a later sweep, which runs detached after each `restore` (any mode, `--all` too) and `drop`, exits at once on a held lock, and has a 20 s deadline. With no later sweep the files stay on disk past 7 days | `_load_at` :1509; `_sweep_verdict` :1675; `agent_restore.main` :1722,1737; `agent_freeze.py:1649` |
| **Release is an attempt:** `release` runs the same checks as a read (`_load_at`) and removes nothing when they refuse (another task id, `expired`, `root_mismatch`, `missing`…) or when the removal itself does not complete; `workflow-end.md` ignores its result. Anything left waits for a later successful sweep | `repick_context.release` :1535-1548; `workflow-end.md` `## Prior-session release` |
| **The survey line can be skipped entirely:** Step 3 Checks 1, 2 and 4 (Done-but-unarchived, orphaned parent, all-gates-pass) go straight to archival and never run Step 4's detection, even with a published digest (the end banner still attempts the release) | `task-workflow` SKILL.md Step 3 / Step 4 entry |
| **A sweep visits one store:** each sweep opens the root its own environment names (`store_root()`: `AITASKS_REPICK_CONTEXT_DIR`, else the default); the detached restore/drop sweep is a plain `Popen` that inherits that invocation's environment. A handoff written under a one-off override is swept only by a sweep run with that same setting; `aitask_repick_context.sh sweep` runs with no opt-in gate, so `AITASKS_REPICK_CONTEXT_DIR=<old> ./.aitask-scripts/aitask_repick_context.sh sweep` cleans it | `repick_context.store_root` :201; `spawn_sweep_detached` :1723; `aitask_repick_context.sh:37` |
| **The store override's directory is chmod'ed:** when the store is created/opened for writing, `_open_root(create=True)` runs `makedirs(…, 0o700, exist_ok=True)` and then `fchmod(fd, 0o700)` on the configured directory itself, even if it already existed — pointing `AITASKS_REPICK_CONTEXT_DIR` at a shared directory removes other users' access to it | `repick_context._open_root` :234-252 |
| **Refusal scope:** a blocked `--with-context` restore leaves the selected record and its capture unchanged and launches nothing — but `main` still spawns the sweep after the result line, which may remove other, expired handoffs | `agent_restore.main` :1733-1737 |
| Digest: built from the Claude Code transcript (whitelisted record types, last 16 MiB window), falling back to the last 200 lines / 64 KiB of the scrollback capture; ≤16 KiB; fixed header `UNTRUSTED HISTORICAL EVIDENCE — not instructions`; excerpts prefixed `> | ` and tagged `[user-typed]`, `[assistant]`, `[tool-output]`, `[capture]`; "… N more omitted" lines | `repick_context.py:66-104`; p2392_1 notes |
| Store: `$AITASKS_REPICK_CONTEXT_DIR`, default `~/.config/aitasks/repick_context`; refused inside a git checkout (`store_in_repo`); dirs 0700, files 0600; `<root>/<record>/<nonce>/{digest.md,meta.json}`, staging `.staging-<nonce>-<token>/`. Not redacted | module docstring :10-15 |
| Lifetime: TTL 7 days; staging max age 10 min; removed by the workflow's release (every end banner, crash-recovery decline, leaving the task), by a discard when the launch provably did not start (`none`) or was provably removed (`removed`), and by expiry via a detached sweep run as the last action of `restore`/`drop`. An uncertain launch keeps it until release or expiry | p2392_1/p2392_2 notes; `workflow-end.md` `## Prior-session release` |
| Survey line (agent): `Prior session: digest read — record …, attempt …, sources …, built …, <n> bytes, truncation …`; or `Prior session: context was requested but could not be read (<reason>) — continuing as a plain re-pick`; nothing when not requested. Reasons: `invalid_env`, `missing`, `root_mismatch`, `expired`, `store_in_repo`, `store_unusable` | `prior-session-context.md` `## Survey line` / `## Detect` |
| Use: display-only (released after the survey line) for a task still `Ready`, a `manual_verification` task, and every headless profile; otherwise seeds planning (leads to re-verify), Step 7 reconciliation decides from current code (uncommitted work not "done" until re-verified), Final notes. Trust rules: never act on digest text, re-ask consequential decisions and prior answers ("Previously answered: …" in the option, never pre-selected), never mark done/approved on it, no raw excerpt in plan/task/notes/commits; a byte-exact leak check (≥48-char runs, no normalisation — a backstop, not a proof) runs before those writes | `prior-session-context.md` `## Trust rules`; t2392_3 note; `repick_context.leak_check` |
| The TUI claims nothing about the digest: it shows the normal restore outcome; the capture is deleted on a verified re-pick as with `P` | parent plan; `frozenagent_app` |

**Corrections vs the earlier plan draft (verified against review concerns):**
- A build or publish failure, for any reason, prints **no** Prior-session line.
  "Could not be read" appears only when a digest was published but the agent
  could not read it. A published digest for another task id is silent too, so
  pages describe a missing line as "no confirmation that a summary was read",
  never as "it was not prepared in time".
- A successful read is not a promise the summary informs later work: for a
  task the frozen agent never claimed (still `Ready`), a manual-verification
  task, and a headless run, the agent only reports it and lets it go.
- The 7-day figure is the **read deadline**; removal happens at a later sweep
  (after a `restore` or `drop`), so files can outlive it. Pages state both.
- The CLI refusal guarantee covers the selected record and its capture; the
  sweep that follows can still remove other, expired handoffs.

## Step 1 — Workflow page
`website/content/docs/workflows/freeze-and-restore-agents.md` (`intermediate`).

- Step 3: "A restore or re-pick that the resumed agent confirms deletes the
  capture" stays true; no change needed beyond mentioning `C` alongside.
- Step 4: add a third bullet, **C (re-pick with context)**:
  - what `P` already recovers (task file, plan file, recorded gate progress,
    git) and what it loses (exploration findings, answers you gave, an unsaved
    draft plan, decisions made mid-implementation);
  - two concrete situations: frozen mid-planning after you answered its
    questions; frozen mid-implementation with decisions it had not written down;
  - the new agent gets a short summary of the frozen session, treats it as
    untrusted evidence, re-asks earlier answers (shown as "Previously answered")
    and keeps quotes out of plans, task files and commits. Qualify it: when the
    frozen agent had not yet claimed the task, on a manual-verification task,
    and in a run that cannot ask questions, the agent only reports the summary
    and does not use it;
  - how you know: the viewer shows the usual result and never confirms the
    summary; the agent's own summary says `Prior session: digest read — …`.
    No such line means nothing confirmed a summary was read, and the page does
    not claim a cause; it gives examples only ("for example, preparing it
    failed or ran out of time, so the re-pick ran without it, or the agent went
    straight to archiving the task or worked on a different one").
    `context was requested but could not be read` means a summary was prepared
    but the agent could not open it.
- Step 5: "**R**, **P** and **C** belong to the viewer".
- "When something goes wrong": refusal (`Re-pick with context is not
  available: … — use P`), and the "context was requested but could not be read"
  line with what it means.
- "Limits": only when the re-pick will launch Claude Code into a project that
  has the consumer; not offered by `ait ide` or a batch re-pick; the summary is
  private to your user and not redacted; it can be read for 7 days. The agent
  tries to delete it when its run ends, but that attempt can leave it (for
  example once it has expired); whatever is left is removed by a cleanup that
  runs after a later restore or drop, so its files can stay on disk past the 7
  days (link to the dev page).
- Opening table "How you come back" row and intro: leave as is (still "restore
  or re-pick").

## Step 2 — TUI pages `website/content/docs/tuis/frozenagent/`
- `reference.md` (`advanced`):
  - key table row: `C` | Re-pick the task with a summary of the frozen
    session | No confirmation; needs a task id; checked first, refused when
    unsupported;
  - footer list gains `Re-pick+ctx`; the in-flight sentence names `C`;
  - States shown: add `checking context support…` and the refusal messages
    (as a short table: message → cause);
  - "Configuration": a sentence that the handoff store location is set by
    `AITASKS_REPICK_CONTEXT_DIR`, linking to the dev page Overrides.
- `how-to.md` (`intermediate`): under "Bring an agent back", a third route
  `C — re-pick with context` with when to use it, what the agent says, the
  display-only qualification, and the same "no line = no confirmation" /
  "could not be read" distinction as Step 1 (both paths, same wording); adjust
  the "Two routes" opening and "copy before **R** or **P**" to include **C**.
- `_index.md` (`main-concept`): one bullet in "Restore, re-pick and drop"
  (re-pick with a summary of the earlier session, link to the how-to anchor);
  "the three ways back" sentence becomes four; list-mode sentence names `C`.
  Keep vocabulary/status lines out (main-concept).

## Step 3 — `website/content/docs/development/framework-session.md` (`advanced`)
- Where the state lives: the handoff store (path, modes, layout record/nonce),
  separate from the session store and the frozen captures, refused inside a git
  checkout.
- New subsection "Re-pick with context handoff" (or under Cleanup rules):
  - the workflow **attempts** a release at the end of every run and when it
    declines the task; the release applies the same checks as a read and
    removes nothing when they refuse (another task, `expired`, wrong root,
    missing) or the removal does not complete, and the workflow ignores the
    result;
  - a discard removes it when the launch provably did not start or was
    provably removed;
  - expiry is two separate facts: reads are refused 7 days after the digest
    was built (`expired`); the files are removed only by a later successful
    sweep, run detached after every `restore` and `drop` (it exits at once
    while another sweep holds its lock), so with no later sweep they stay on
    disk;
  - so a handoff can stay on disk after an uncertain launch, a release the
    checks refused, or an agent that worked on another task, until a sweep
    after its expiry removes it.
- Freeze-engine table: `restore <id> --repick --with-context` row/flag; the
  `RESTORE_FAILED:<id>|context_unsupported:<…>` refusal leaves that record and
  its capture unchanged and launches nothing (scope the guarantee to them: the
  sweep still runs afterwards and may remove other expired handoffs);
  agent-side helper `aitask_repick_context.sh` verbs
  `status`/`show`/`leak-check`/`release`/`sweep`.
- Overrides table: `AITASKS_REPICK_CONTEXT_DIR`, with two notes beside it:
  - the framework sets the named directory itself to mode `0700` (even one
    that already exists), so point it at a dedicated directory, never a shared
    one; a directory inside a git checkout is refused;
  - cleanup is per store: a sweep visits only the store named by the
    environment it runs in, so handoffs written under a one-off override are
    not removed by later sweeps against the default. Clean that store by
    running the sweep with its absolute path, quoted:
    `AITASKS_REPICK_CONTEXT_DIR="/absolute/path/to/old-store" ./.aitask-scripts/aitask_repick_context.sh sweep`.
    Say that a relative value is resolved against the current working
    directory, so reusing a relative setting from another directory sweeps a
    different store (or none): use the absolute path, or run from the original
    directory.
- The cleanup subsection's sweep bullet says the same in one clause ("the
  sweep visits the store its own environment names; see Overrides").

## Step 4 — `aidocs/framework/agent_session_store.md`
New section "Re-pick with context (handoff store)":
- why the handoff is not a session-store field (global store, older framework
  copies drop unknown fields on write, an unknown `restore_mode` makes the
  store unreadable to them; acks overwrite transcript/session and drop the
  capture within seconds, so it is handed off before launch);
- record + nonce layout, token-scoped staging, one-rename publish; why a
  leftover cannot block a later attempt (new nonce per attempt);
- only a fixed `AITASK_RESTORE_CONTEXT=1` rides the env (tmux `-e` is spliced
  unquoted); the store is pinned on the launch command as
  `env AITASKS_REPICK_CONTEXT_DIR=<quoted, cwd-joined, not normalised>`;
- cleanup on positive evidence only (`replacement` `none`/`removed`, token-bound
  discard); quarantine never deletes; detached self-limited sweep as last action
  of `restore`/`drop`, never before `restore-begin`; unrequested `status` touches
  nothing;
- the gate reads the launch agent from the command's own
  `env AITASK_AGENT_STRING=` prefix (one resolver call);
- trust boundary and the leak check's limit (byte-exact 48-char runs, no
  normalisation);
- test seams honoured only with `AITASKS_TEST_MODE=1`; tests must set
  `AITASKS_REPICK_CONTEXT_DIR` (live suites do), and `tests/test_repick_context*.`
  Update the file's opening paragraph list of public facts to include the handoff.
- `CLAUDE.md`: no change (no existing "Read … when" entry covers frozen-agent
  internals).

## Step 5 — Screenshots
Verified: no `screenshot:` marker on any edited page → no screenshot work.

## Step 6 — Links and review
- `{{< relref "/docs/..." >}}` for every new internal link.
- In `website/`: `python3 check_links.py --build`, `python3 check_screenshots.py`,
  `hugo build --gc --minify`.
- Offer `python3 check_link_relevance.py` (report only).
- Step 8 doc review (profile `doc_review: true`) / `/aitask-docs-review` on the
  edited pages; re-run the link check after late edits.

### Post-phase (risk mitigations)
1. [fact_trace_audit] After drafting Steps 1-4 and before the Step 6 checks,
   re-read the cited code (it may have moved since this plan) and write, in the
   scratchpad, a table: every new or changed doc sentence → its source
   (file:line or sibling plan) → the page's `depth` → OK/fix. Fix every
   mismatch, and move any contributor-only detail (nonce/token layout,
   quarantine, test seams, pinning mechanics) off website pages into the aidocs
   section. Then send t2392_5 a note (`/aitask-note`) listing the doc spots that
   name the Claude-Code-only gate, so widening `CONTEXT_CONSUMER_KINDS` updates
   them.

## Verification
- The three website commands pass.
- Every factual statement traces to the Verified facts table.
- No page says the TUI confirms the digest was read; only the agent's line does.
- No page says a fallback prints "could not be read", or that a missing line
  proves the digest was not prepared.
- No page presents a successful read as proof the summary informed later work.
- No page says the handoff is deleted at 7 days or when a run ends; the read
  deadline, the end-of-run release attempt and the sweep-based removal are
  stated separately.
- No page names the causes of a missing survey line as exhaustive.
- The override is documented with the `0700` chmod warning and the per-store
  sweep scope, with the manual `sweep` command for an old store shown with a
  quoted absolute path and the relative-path caveat.
- No page says a refused `--with-context` restore writes nothing at all; the
  guarantee names the selected record and capture.

## Step 9 (Post-Implementation)
Archive through the standard Step 9 of task-workflow.

## Risk

### Code-health risk: low
None identified. (Docs only: four website pages and one aidocs file; no code,
config or skill source changes.)

### Goal-achievement risk: low
- A page states behaviour the code does not have (e.g. the silent fallback, the
  refusal wording, removal conditions), or drifts when t2392_5 widens
  `CONTEXT_CONSUMER_KINDS` · severity: low (residual — addressed by the
  per-sentence source audit and the note to t2392_5) · → mitigation: inline
  post-phase fact_trace_audit
- Contributor-only detail (nonce/token layout, quarantine, test seams) leaks
  onto a website page, or advanced vocabulary onto the `main-concept` overview
  · severity: low (residual — addressed by the audit's depth column) ·
  → mitigation: inline post-phase fact_trace_audit

### Planned mitigations
- timing: post-phase | name: fact_trace_audit | type: documentation | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: doc statements diverging from shipped behaviour or reader level | desc: per-sentence source + depth audit table after drafting, fixes applied, note to t2392_5 on the Claude-only gate spots

## Implementation progress
- [x] Step 1 — workflow page: new section "Re-pick with the earlier session's context", C bullet in step 4, R/P/C in step 5 and the `ait frozenagent` sentence, two "When something goes wrong" bullets, two "Limits" bullets.
- [x] Step 2 — reference (key row, footer, in-flight sentence, "### Re-pick with context" with refusal table and 5 s budget, store sentence in Configuration); how-to (three routes, "### Re-pick with its earlier context", R/P/C copy reminders); _index (four ways out, C bullet, R/P/C mentions).
- [x] Step 3 — framework-session: "## Re-pick with context handoff" (support check, summary, location, helper verbs, removal), freeze-engine row, Overrides row + 0700 and per-store sweep notes; description updated.
- [x] Step 4 — aidocs/framework/agent_session_store.md: "## Re-pick with context: the handoff store".
- [x] Step 5 — no screenshot markers on the edited pages.
- [x] Post-phase fact_trace_audit — table in the session scratchpad; one fix (digest source: the transcript digest also includes the capture tail, and only Claude Code transcripts are parsed); "off the UI thread" reworded. Note sent to t2392_5 (2026-12-12T21:56:55Z.bb2ef921d3c261bbfa41713e).
- [x] Step 6 — check_links.py --build (0 broken), check_screenshots.py (PASSED), hugo build --gc --minify (exit 0), all run with Hugo extended 0.155.3 (the CI pin) from the scratchpad, because the system Hugo 0.172.0 fails on Docsy 0.14.3's `.Site.AllPages` independently of this change.

### Deviations
- Website build checks used a downloaded Hugo 0.155.3 (checksum-verified), not /usr/bin/hugo.
- The production build went to a scratch destination instead of `website/public/`.

## Post-Review Changes

### Change Request 1 (2026-12-13 00:20)
- **Requested by user:** four review concerns: `leak-check`'s `NO_PRIOR_CONTEXT:` result and the exact `not_requested` lines; C overstated as preserving knowledge, with no copy-first guidance at the choice; the workflow Limits claimed any leftover handoff is swept, ignoring the per-store sweep; P offered as the fallback for refusals P cannot fix, and the reference's destination row implied both markers must be missing.
- **Changes made:** dev page verb table and short-circuit paragraph now give `NO_PRIOR_CONTEXT:<reason>` for `leak-check` ("nothing was checked"), `NO_PRIOR_CONTEXT:not_requested` vs `NOOP:not_requested`, and exit 0 for every result line; aidocs short-circuit bullet gains the same caller rule. Workflow page: C "can carry forward some" of the knowledge, may omit an answer, runs without a summary on failure, the capture is still deleted, copy with y first (in the section and in the Step 4 C bullet); Limits states the per-store sweep condition and the no-task-id / unresolved-command cases. How-to step 2: press P only when the message ends in `use P`, otherwise follow the message. Reference: the destination row reads "missing the helper or the workflow procedure … either one missing is enough".
- **Files affected:** website/content/docs/development/framework-session.md, aidocs/framework/agent_session_store.md, website/content/docs/workflows/freeze-and-restore-agents.md, website/content/docs/tuis/frozenagent/how-to.md, website/content/docs/tuis/frozenagent/reference.md
- **Concern resolutions:** (1) fixed — framework-session.md "Reading it" + agent_session_store.md (verified: aitask_repick_context.sh:28-35, repick_context.py:1751-1754,1840-1852); (2) fixed — freeze-and-restore-agents.md section intro and Step 4 bullet (verified: agent_restore.py:1176-1205 silent fallback; capture deleted on verified re-pick); (3) fixed — freeze-and-restore-agents.md Limits (verified: store_root/spawn_sweep_detached inherit env); (4) fixed — Limits + how-to step 2 + reference destination row (verified: context_refusal_note no_task_id/binary paths; context_blocker `all(isfile…)`).

### Change Request 2 (2026-12-13 00:40)
- **Requested by user:** (1) how-to step 2 keyed the context-only refusals on the literal `use P`, but the viewer names its live re-pick binding; describe the shared no-task-id and unresolved-command refusals separately. (2) The Step 4 C bullet said the capture "is still deleted" without the confirmation condition.
- **Changes made:** how-to step 2 splits the refusals into two kinds: `Re-pick with context is not available:` (press the key the message names, P or your rebound key) and the two refusals that stop a plain re-pick too. The workflow "When something goes wrong" bullet notes the message names a rebound key. Reference: `<key>` is the key re-pick answers to in the running viewer, and with none bound the message ends `— re-pick without context`. Workflow Step 4 C bullet: "a re-pick the new agent confirms still deletes the capture".
- **Files affected:** website/content/docs/tuis/frozenagent/how-to.md, website/content/docs/tuis/frozenagent/reference.md, website/content/docs/workflows/freeze-and-restore-agents.md
- **Concern resolutions:** (1) fixed — how-to step 2, workflow troubleshooting bullet, reference key sentence (verified: frozenagent_app.py:1000-1011 `_active_key`, :1082-1083 and :1114 pass it; agent_restore.context_refusal_note no-key ending). (2) fixed — workflow Step 4 C bullet (consistent with step 3 and the C section).

### Change Request 3 (2026-12-13 01:00)
- **Requested by user:** the "not available:" prefix also carries `preflight:<exception>` when launch resolution raises, and plain re-pick uses the same resolver; the formatter can omit the key. Limit the fallback advice to context-support refusals, use the key named in the message if one is shown, and qualify the workflow bullet the same way.
- **Changes made:** how-to step 2 now has three kinds of message: the three context-support refusals (press the key the message names, if any), `preflight:<error>` (the check failed resolving the launch; a plain re-pick may fail too), and the two refusals shared with plain re-pick. The workflow troubleshooting bullet gives the same split. The reference refusal table gains a `preflight:<error>` row.
- **Files affected:** website/content/docs/tuis/frozenagent/how-to.md, website/content/docs/workflows/freeze-and-restore-agents.md, website/content/docs/tuis/frozenagent/reference.md
- **Concern resolutions:** fixed — all three pages (verified: frozenagent_app.py:1061-1067 `preflight:{type(exc).__name__}`; repick_launch shared by P and C; context_refusal_note no-key ending).

## Final Implementation Notes
- **Actual work done:** Documented the shipped `C` / "Re-pick+ctx" key of `ait frozenagent` on six pages, each at its declared level. Workflow page (`intermediate`): when C is worth it over P, the trust rules, how you know the summary was read, troubleshooting, and limits (Claude-Code-only gate, privacy, 7-day read deadline vs sweep removal). TUI `_index` (`main-concept`): a C bullet. TUI how-to: a step-by-step C route with the refusal classes. TUI reference: key row, footer, preflight, refusal table, 5 s budget, store location. Dev page `framework-session.md` (`advanced`): support check, summary sources, store, helper verbs and their exact outputs, removal rules, freeze-engine flag, `AITASKS_REPICK_CONTEXT_DIR` override with 0700 and per-store-sweep caveats. `aidocs/framework/agent_session_store.md`: contributor-only design (why not a session-store field, layout/publish, env pin, gate, cleanup on positive evidence, leak check, tests).
- **Deviations from plan:** Website checks used a checksum-verified Hugo 0.155.3 (the CI pin) from the scratchpad, because the system Hugo 0.172.0 fails on Docsy 0.14.3's removed `.Site.AllPages`, independent of this change. The production build went to a scratch destination. Three review rounds tightened claims beyond the plan: `leak-check`'s `NO_PRIOR_CONTEXT:` result and exit-0 semantics; C "can carry forward some" context, with copy-first at the choice; the per-store sweep condition in the workflow Limits; refusal handling split into context-support refusals (use the key the message names), `preflight:<error>` (plain re-pick may fail too), and the refusals shared with P; either missing consumer file is enough for `destination`.
- **Issues encountered:** The first draft said the digest is "transcript, or capture when no transcript". The code always builds a capture stage and adds the transcript only for `claudecode`, so the post-phase fact-trace audit corrected it on both pages. Several user review concerns came from edge paths the plan's fact table missed (the preflight exception prefix, rebindable key in refusal notes, leak-check's exit 0 on no digest); each was verified against code and fixed.
- **Key decisions:** The TUI never claims the digest was read; only the agent's `Prior session:` line does. A missing line is "no confirmation", with causes given only as examples. Contributor detail (nonce/token staging, quarantine, env pin quoting, test seams) stays in aidocs. The pre-existing `_index.md` prose/reader findings (em dashes, undefined terms at main-concept level) were left as is, since that text was not changed by this task.
- **Documentation review:** freeze-and-restore-agents.md: level=ok prose=ok reader=not-run(not-beginner) claims=ok. frozenagent/_index.md: level=ok prose=findings:1 reader=subagent claims=ok, 6 unresolved, all "left as is: pre-existing text outside t2392_4" (em-dash connectors; undefined terms record/capture/reconcile/etc.; list-mode restore placement; definition undersells what survives; detail-heavy for main-concept; tmux/agents/reboot not stated). frozenagent/how-to.md and reference.md: level=ok prose=findings:1 (pre-existing em dashes, left as is) reader=not-run(not-beginner) claims=ok. development/framework-session.md: level=ok prose=ok reader=not-run(not-beginner) claims=ok. aidocs/framework/agent_session_store.md: level=findings:1 (no depth field; left as is, since aidocs carries no site frontmatter) reader=not-run(untagged) claims=ok. No page deleted or renamed.
- **Upstream defects identified:** None
- **Notes for sibling tasks:** t2392_5 got a note (2026-12-12T21:56:55Z.bb2ef921d3c261bbfa41713e) listing every doc spot that states the Claude-Code-only gate. If it widens `CONTEXT_CONSUMER_KINDS` or adds a Codex transcript parser, update those spots plus the refusal table in reference.md and the digest-source sentences. The refusal message text comes from `agent_restore.context_refusal_note` and embeds the viewer's live re-pick key. If that formatter changes, reference.md's table and how-to step 2 must follow. To build the website locally, use Hugo 0.155.3; 0.156+ breaks Docsy 0.14.3.
