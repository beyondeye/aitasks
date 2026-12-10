---
priority: high
risk_code_health: medium
risk_goal_achievement: low
effort: medium
depends: []
issue_type: bug
status: Done
labels: [task-workflow, skills]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 4a36c12bb96d.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
anchor: 2464
implemented_with: claudecode/opus5_5
created_at: 2026-12-09 09:13
updated_at: 2026-12-10 10:02
completed_at: 2026-12-10 10:02
---

## Goal

Fix the concrete defects the deep check of `task-workflow/` found — stale
instructions, contradictions between sibling procedures, unbounded loops and a
truncated count. These are correctness fixes, independent of any slimming.
Each was confirmed against the file.

## Defects

1. **Stale `git add` instruction** — `planning.md:228` ("before the `./ait git
   add`") and `:433` ("**before** you run `./ait git add aiplans/<plan_file>`")
   contradict `plan-externalization.md:141`: "there is **no separate `./ait git
   add`** — and must not be one: an `add` of a path another session already
   staged replaces their index entry." Say "before the plan commit".
2. **Unscoped task-data commits** — `risk-mitigation-followup.md:342–343, 443,
   452, 520, 552, 556` say "commit … via `./ait git`" with no pathspec, and
   `cross-repo-child-assignment.md:89` says "committed via `./ait git add
   aiplans/p<parent>/`" (directory-wide, commit command never given). CLAUDE.md
   and every other procedure require `aitask_task_commit.sh` with named paths,
   because a pathspec-less commit takes whatever a concurrent session staged.
3. **Stale runtime step that creates tasks** — `cross-repo-child-assignment.md:177–182`
   "### Step 8 — Follow-up notes: After this procedure lands … file separate
   follow-up aitasks to port both cross-repo procedures". A note to the original
   implementer left as a numbered step; a literal run files porting tasks on
   every cross-repo decomposition, in any project. Delete (and Step 6 "Driver
   symmetry", 141–146, which is an assertion with nothing to do).
4. **Raw tmux on the live server + dead pointers** — `auto-verification.md:60–67`
   tells the agent to "spawn a detached tmux session, drive it with `tmux
   send-keys`" with no private socket, against the gateway rule in
   `aidocs/framework/tmux_gateway.md`. Its pointers
   (`tmux_bootstrap.sh:158`, `monitor_app.py:84,1388`) no longer land on the
   code they describe. Replace with: private socket (`AITASKS_TMUX_SOCKET`) via
   `lib/tmux_exec.sh`; name symbols, not line numbers.
5. **Unbounded fix loops** — `build-verification.md:108` "Repeat until it no
   longer fails" (shared with `aitask-pickrem` / `aitask-pickweb`, which run it
   unattended); `doc-review.md:258` "Repeat until a pass leaves every page as it
   found it"; SKILL.md:1122 "repeat until it passes" for a gate `fail`. Bound
   each (about three rounds), then stop with the log and ask the user; headless:
   record `fail` and end with a Stopped banner.
6. **Undercounted crash survey** — `crash-recovery.md:53–57` computes the
   modified / staged / untracked counts from `git status --porcelain | head -20`
   and `diff --stat HEAD | tail -10`. A crashed session with 60 dirty files is
   shown as at most 20, in the prompt that decides whether to keep or abandon
   that work. Count on the full output.
7. **Missing failure branch** — `merge-target-sync.md:39–63` calls the drift
   helper but does not capture its exit status and has no branch for
   `EXTRACT_FAILED`, a non-zero exit or empty output; `remote-drift-check.md:125`
   says of the same helper that staying silent there "would read as an
   all-clear". Share one "classify the drift-helper run" block.
   Also settle: the "Sync now" branch (`:83–85`) runs `git checkout
   "$output_branch" --` in the shared repo root. `merge-broker.md` says a
   checkout there must hold the merge mutex; SKILL.md's POSTIMPL route (413–417)
   takes none before this procedure. Either show what serializes it or route it
   through the broker.
8. **Contradiction on a locking action** — `lock-release.md:17` "For child tasks
   where the parent is also being archived … also release the parent lock" sits
   in a file that says twice archival does not use it. On an abort that
   condition cannot hold. The one-line procedure is referenced from four sites
   and inlined at four others (`crash-recovery.md:140`,
   `cross-repo-child-assignment.md:116`, `planning.md:321`, plus SKILL.md:656 by
   reference) — unify.
9. **Hook with no backstop** — `aitask_resource_admission.sh` runs an arbitrary
   project command with no timeout (no `timeout` in the script), and
   `resource-admission.md:78–85` does not describe the shape a killed helper
   produces. Add a hard limit that yields `VERDICT:error`.
10. **Self-attested check that no script enforces** — `planning.md:218–220,
    514–521` and `premise-staleness.md:226–239` have the agent write `Evidence
    rows reviewed: <n>` and then grep for the number it wrote, twice. Line 220
    claims "the advance itself refuses without it"; `aitask_premise_stale.sh
    advance` does not read it. Either make `advance` verify it or drop the count
    line and one grep; fix the claim.
11. **Autonomous fail files a bug with no human look** — `auto-verification.md:83–86`
    cannot tell "behaviour is wrong" from "my harness could not drive it". Fail
    only on reproducible evidence; defer otherwise.
12. **Reference drift** — `profiles.md:58` "Omitting any other key means the
    corresponding question is asked interactively" is false for `doc_review`,
    `parallel_assessment`, `record_gates`, `default_gates`; the table lacks
    `manual_verification_followup_mode`, which
    `manual-verification-followup.md:27` names as the only key that skips Step
    8c (coordinate with t1332). `gate-recording.md:19` says `planning.md` does
    not call the procedure while SKILL.md:1339 says it does.
    `build-verification.md:45` hardcodes `verify_build` although `config_key` is
    its input. `risk-evaluation.md:114–115` and `risk-mitigation-followup.md:108`
    define `risk_mitigations_planned` differently.
    `manual-verification-followup.md:69` writes a `TODO:` stub and then fires a
    non-skippable prompt with nothing to offer.

## Completion criteria

Each item fixed or closed with a stated reason; a grep shows no remaining
pathspec-less `./ait git` commit instruction under `task-workflow/`; the
bounded loops name their bound and their exit.

## Source and method

Found by a review of all framework skills against "Unhobbling agent harnesses"
(claude.dev blog, 2026-12-08, https://claude.dev/blog/unhobbling-agent-harnesses/)
and the pages it links (prompting guides for the Claude 5 family, "The new
rules of context engineering", "How the Claude Code team thinks about
verification", "When to fold subagents into your main agent loop").

Finding codes used below: **A1** verification ritual · **A2** redundant review
step / unbounded retry · **A3** reasoning scaffold · **B1** prescribed HOW where
goal + reason + completion criterion would do · **B2** logic or tool contract
carried in the prompt that belongs in the tool · **B3** mis-calibrated
sub-agents · **C1** arbitrary cap · **C2** no time/budget signal or backstop ·
**C3** emphasis instead of a reason · **D1** duplicated or clashing instruction ·
**D3** rare-branch content loaded on every run · **D4** unattended stop /
approval / problem-report handling.

Line numbers are as of commit `fcb2a52b384d`; re-locate by the quoted text.

## Constraints

- The article's own caveat applies: the guidance may not fit every harness, so
  measure before and after rather than cutting on opinion (t2186 is the generic
  prompt eval harness). Keep what enforces a real boundary: required user
  approvals, locks, path-scoped commits, order-sensitive git and state steps.
- Many of these texts are pinned by tests and goldens. Run
  `./.aitask-scripts/aitask_skill_verify.sh` and regenerate the affected
  goldens in the same commit (see "Regenerate goldens after any .md.j2 or
  closure edit" in `aidocs/framework/skill_authoring_conventions.md`).
- Change the Claude Code tree first; propose separate tasks for the
  `.agents/` and `.opencode/` ports.

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-09T10:10:14Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-10T07:57:30Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-10T08:02:10Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:a6d31838d0d4e92a

> **✅ gate:risk_evaluated** run=2026-12-10T08:02:10Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2465/risk_evaluated_2026-12-10T08:02:10Z-risk_evaluated-a1.log`
