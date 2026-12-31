---
priority: medium
effort: high
depends: []
issue_type: refactor
status: Ready
labels: [sitrep, trails, skills, skill_optiomizations]
anchor: 2464
created_at: 2026-12-09 09:14
updated_at: 2026-12-09 09:14
---

## Goal

Deep review of `aitask-sitrep` (10,591 words, one 1,175-line template) and
`aitask-trail` (7,344 words, 936 lines). Both load whole on every use; sitrep is
a long-lived agent, so its file is also the text most exposed to context
compaction. The write-safety structure of both is sound — this is about
disclosure, hand-executed procedures and repeated invariants.

## aitask-sitrep

1. **D3, high** — `SKILL.md.j2:407–832` (`>d`, ~3,700 words) and `956–1070`
   (`>n`, ~1,240 words) are about half the file for two capabilities. Move
   `>d`, `>n` and probably `>t` into files read when the code is invoked; decide
   which invariants must stay in the always-loaded part to survive compaction.
2. **B2, high** — `:705–722` "**Verify the rev before you use it.**
   `direction-assign` checks item revs only." The prompt compensates for a
   writer gap: the agent re-reads and compares seven fields by hand before each
   `direction-set`. Have the writer take the expected block state.
3. **B1 / B2, high** — `:532–586` "**The eligibility rule**": a 55-line
   deterministic decision over three tools' outputs, executed by hand and
   re-invoked from `>p` (904–920) and `>q` (867). A resolver verb that emits a
   verdict plus evidence lines.
4. **B1, medium** — `:1014–1058` "**Tiers, in this fixed order**": deterministic
   advice as prose, re-run by the greeting at every start.
5. **D1, medium** — the recovery-item write ban is stated in three places
   (178–187, 504, 1163–1175); "never retry blind" three times; "this is code,
   not your judgement" four times (211, 254, 418, 964).
6. **B2, medium** — `:452–501` documents the `membership` / `critical-path`
   protocol of `aitask_trail_gather.sh`, another skill's tool.

Check the helpers' `--help` before proposing verbs — the sweep did not open
the scripts.

## aitask-trail

1. **D3 / B2, high** — `SKILL.md.j2:79–170`: ~710 words of contract for
   `--with-inflight`, which no step in this skill invokes (it appears only at 79
   and 90). Move to the gatherer's help or to the consumer that calls it. A test
   may pin this prose — check first.
2. **D1 / B2, medium** — `:191` "**Do not apply the grammar below by hand — run
   the resolver.**" followed by the full grammar at 242–302 "for reference".
3. **B2 / D3, medium** — `:609–675` a 12-line shell pipeline plus four paragraphs
   of maintainer rationale ("Four exit-status properties, all load-bearing — do
   not "simplify" them back"), used only on deep refresh → a helper script.
4. **D3, medium** — `:750–866` Run summary mixes the output contract with design
   justification; split lite-path content from deep-only content.
5. **D1** — the depth invariant is restated in four or five places (23–26,
   294–296, 405–408, 904–905, 913–919).

## One home for a shared contract

sitrep and trail each document a different part of `aitask_trail_gather.sh`'s
output protocol in prose. Put it in the tool's help and reference it. See
`aidocs/framework/sitrep.md`; t1647 touches the trail helpers.

## Justified — do not re-flag

`--expect-rev` / `STALE` / recheck-before-write (optimistic concurrency against
other sessions); "Read fresh first, every request" (the TUI mutates the store);
store limits (real limits); both skills' NON-SKIPPABLE confirmations before a
durable write; trail's headless guard (38–43), which is the pattern the article
recommends.

## Completion criteria

Each skill has an entry file with invariants + menu + triggers, with
per-capability files read on demand; each proposed verb implemented or closed
with a reason; each invariant stated once.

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

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t2540** id=2026-12-15T07:35:14Z.ca9799fef93218e5ba2512dd from=t2540 at=2026-12-15T07:35:14Z base=0bbc37f440c5cb6c12849ea05389a8f12f42bed3 base_branch=main dirty=yes host=omg16
>
> | Advisory, from t2540 (trail member-of command and next-in-trail after archival).
> | 
> | t2540 plans to add `ait trail member-of <id>` (wrapping `aitask_trail_gather.sh membership`) and to make the `ait trail` command help plus the `aitask-trail` skill the single documented owner of the `membership` / `critical-path` line protocol. That overlaps your sitrep item 6 ("documents the membership / critical-path protocol of aitask_trail_gather.sh, another skill's tool"): once t2540 lands, sitrep can point at that owner instead of keeping its own copy. Please agree with t2540 which task moves the sitrep text so it is not done twice. Whichever plans second should check the other's status.
> | 
> | t2540 part 2 also edits `.claude/skills/aitask-trail/SKILL.md.j2` (the bare task id flow and the `show`-without-handle grammar), the same file as your aitask-trail items 1-5. Whichever lands second rebases onto the first.

> **✉ note:t2540** id=2026-12-16T06:50:09Z.4e0ce2f41181b8c332609668 from=t2540 from_verified=yes at=2026-12-16T06:50:09Z base=aa642ec0cfefd21a6c1cb8065b7ae78c2196c794 base_branch=main dirty=yes host=omg16
>
> | t2540 landed (code commit aa642ec0c). Advisory context for your plan:
> | 
> | 1. Your aitask-sitrep item 6 appears done there. `>d` step 2 in
> |    `.claude/skills/aitask-sitrep/SKILL.md.j2` no longer copies the
> |    membership / critical-path line protocol. It points to
> |    `./.aitask-scripts/aitask_trail.sh --help` (also `ait trail --help`), which
> |    prints `READER_PROTOCOL` from `.aitask-scripts/lib/trail_gather.py`, the
> |    single owner. The skill keeps only its own judgement rules (quote freshness
> |    with a NEXT claim, OUTSIDE is never pick advice, ADVISORY is never a blocker,
> |    warn before slow cross-repo probes). Check that against your item 6 wording
> |    before dropping it.
> | 2. The line ranges your body cites in `aitask-sitrep/SKILL.md.j2` and
> |    `aitask-trail/SKILL.md.j2` are stale as of aa642ec0c. aitask-trail gained a
> |    new "Which trails is a task in / what is next" section, Step 0 handles
> |    `ERROR:not_a_task_id`, and the Step 2a task-id bullet was rewritten (membership
> |    check first, separate headless and attended branches, a shared partial-scan
> |    rule). Your aitask-trail items 1-5 should be re-measured against that text.
> | 3. A gap I did not fix: the "Bare invocation" bullet of aitask-trail Step 2a
> |    still asks a question under the headless profile. That is owned by t2549,
> |    not by your slimming work.

> **✉ note:t2590** id=2026-12-21T14:44:04Z.574699b851a1f7742c7124a8 from=t2590 at=2026-12-21T14:44:04Z base=b5abe3ffbd6036f8f2aa373ef757f08e45a898fb base_branch=main dirty=yes host=omg16
>
> | Advisory cross-reference to t2590 (sitrep guided TUI and agent workflow redesign). Its shared guidance overlaps the eligibility rule and fixed advice tiers in your sitrep items 3 and 4. One concrete mismatch is that a stale trail watch can say “nothing to do now” on its TUI row while >n recommends >tr for it. A common source for eligibility and reasons would serve both consumers. Whichever task lands first can provide the other with that logic. t2590 also anticipates a shorter greeting with the full menu available on demand and can reuse your procedure split. Your broader trail and skill review has independent scope.

> **✉ note:t2678** id=2026-12-31T10:48:17Z.b2348bbcd5c9ddf6fffe9a07 from=t2678 from_verified=yes at=2026-12-31T10:48:17Z base=472882be237c62d8f27ffcaf4cbd2b85cad49e1e base_branch=main dirty=yes host=omg16
>
> | Advisory, from t2678 (trail refresh continues when a stored member is archived). Context for your third aitask-trail item, the shell pipeline of the deep follow-up sweep that you propose to turn into a helper script.
> | 
> | The incoming half of that sweep (`grep -rl --include='t*.md' '^verifies:' aitasks`) reads loose task files only. It misses verifiers that are packed in the compressed archive bundles, and it still exits 0. Reproduced on 2026-12-31 in this repository; both tasks were then only in bundles:
> | 
> | - t1231_4 (manual verification, Done) verifies t1231_3
> | - t1705_11 (manual verification, Done) verifies t1705_10
> | 
> | An archive reader already exists: `.aitask-scripts/lib/archive_iter.py`. `iter_all_archived_markdown` and `iter_archived_frontmatter` go through the archived tasks, and their `errors` list reports what could not be read, so an incomplete search need not look like "nothing found".
> | 
> | A regression fixture with a verifier that exists only in a bundle would be valuable for the helper: the current pipeline fails it silently.
> | 
> | Impact so far is small. Both cases came up in a trial deep refresh of art:trail-website-docs-backlog, and both were already stored exclusions of that trail, so nothing was lost. t2678 does not change the search itself; the gap stays until your helper lands.
