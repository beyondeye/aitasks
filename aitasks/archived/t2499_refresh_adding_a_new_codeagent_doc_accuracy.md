---
priority: medium
risk_code_health: low
risk_goal_achievement: low
effort: medium
depends: []
issue_type: documentation
status: Done
labels: [codeagent, documentation]
active_gates: [risk_evaluated]
active_gates_filtered: []
active_gates_profile: fast
active_gates_digest: 4a36c12bb96d.681bafac2cb9.d73bba2fc21f
assigned_to: dario-e@beyond-eye.com
implemented_with: claudecode/opus5_5
created_at: 2026-12-12 18:31
updated_at: 2026-12-12 23:44
completed_at: 2026-12-12 23:44
---

Accuracy pass over aidocs/framework/adding_a_new_codeagent.md: verify every file path, function/array name, quoted snippet, line hint, touchpoint list, seed/test/doc reference against current code and fix what is stale; add the runtime-coupling surfaces the map does not list (monitor composer geometry in monitor/review_loop.py, monitor/agent_submit.py, lib/shadow_approval.py, model discovery, permission readers) found while auditing opencode 2.x support (t2498). Scope is correctness only — no reorganization: the section order, the website wrapper page and the agy-grounded restructure stay with t835_6, which keeps its scope. Section numbering is preserved so references in archived plans still resolve.

## Merged from t835_6

t835_6 ("audit and reorganize adding_a_new_codeagent doc", a child of the agy task t835) was
reviewed and removed. Its parts that stand on their own, without the agy implementation, are
incorporated here; the agy-dependent parts went to t835_5 (see below).

Incorporated:

1. **Deduplicate.** The helper-doc copy-loop tuple is described in §17e, §18d, §19b and §21:
   keep the canonical description in §21 and cross-reference it from the others. Check that
   the `SUPPORTED_AGENTS` lockstep list (§2b) and the `× N agents` message string (§8b) are
   not re-enumerated elsewhere. Apply the "3+ duplicated content" rule in
   `aidocs/framework/planning_conventions.md`.
2. **Surface on the website.** Add a thin wrapper page,
   `website/content/docs/development/adding-a-new-code-agent.md`, that states the doc's
   purpose and audience and links to the aidocs file without duplicating it. There is a
   precedent for a thin link at `website/content/docs/development/skills/aitask-audit-wrappers.md`
   (~:55). `development/_index.md` is a long content page, not a link index, so pick the
   discoverability hook accordingly. Run `python3 check_links.py --build` (in `website/`)
   afterwards.
3. **CLAUDE.md pointer.** Confirm the CLAUDE.md "Read `aidocs/framework/adding_a_new_codeagent.md`"
   pointer is still placed correctly and its trigger wording matches the doc's current scope
   (including the new runtime-coupling content).
4. **Audit method.** To date changes, use a SHA or date range (`git log <sha>.. -- …` /
   `--since`). `main..HEAD` is empty when work lands on main.

Deliberately NOT carried over: the full reorganization and renumbering into "identity → rendering →
setup/install/release → docs → cleanup" phases. Its ordering was to be grounded in the agy
implementation, which has not been done. The doc already claims its order is the path of least
friction (t835_4's note to t835_6 disputes the "ordered as written" premise). Renumbering would
also break the § references in archived plans. t835_5 now carries the step that re-evaluates
the order once agy lands.

Verification (from t835_6, kept): the new website page renders and its links resolve
(`check_links.py --build`); `grep -c '^## '` on the doc shows no section was lost; and a
fresh-context read-through, as if planning a new agent addition, finds no remaining clarity gaps.

## Progress (2026-12-12)

Done:
- Accuracy pass over all 23 sections: four parallel read-only audits (≈310 claims; ≈67 stale and ≈20 groups of
  missing sites), each spot-checked against the tree, applied in commit 3782950bc. Every "currently around
  line N" hint (all stale) was replaced by a function or step anchor. A script check confirmed that every
  cited path, `name()` function and website page resolves.
- New §7b (monitor readiness / composer geometry / workflow phase) and §24 (runtime-coupling re-audit
  checklist for an agent CLI upgrade); the helper-doc copy-loop sites are now listed only in §21
  (merged-from-t835_6 item 1).
- CLAUDE.md pointer now also covers agent CLI upgrades / §24 (4c86c1bed; merged-from-t835_6 item 3);
  CLAUDE.md's `.codex/` line lists `rules/default.rules`. Both were committed by staging only those hunks:
  CLAUDE.md carries another session's uncommitted docs-screenshots lines, which were left untouched.
- Code bugs found by the audit were split out instead of being fixed here: t2500 (settings pickrem
  re-render misses codex's shared-root dir) and t2501 (codemap FRAMEWORK_DIRS lacks `.codex`).

- Merged-from-t835_6 item 2 (2026-12-12, commit 1910a13d2): the thin website page
  `website/content/docs/development/adding-a-new-code-agent.md` plus a link from `development/_index.md`. The
  same commit applies the Step 8 documentation review's corrections to the checklist (≈360 claims of
  3782950bc re-checked; 16 corrected). Pre-existing style and level findings were deferred to t2503.

Remaining: none.

## Inbox
<!-- Appended by the note framework. Do not edit by hand; use `./ait note`. -->

> **✉ note:t835** id=2026-12-12T16:45:27Z.26513596a64ea2d8f3ea4082 from=t835 at=2026-12-12T16:45:27Z base=a546474b2f14d863318d9d0ca92e6c16807bdd34 base_branch=main dirty=yes host=omg16
>
> | Advisory, from a premise refresh of t835 (agy) against agy 1.5.29. Not an instruction.
> | 
> | I found a touchpoint the codeagent map may not list: the profile-aware stubs in a
> | SHARED skills root are agent-specific. As of this note's base SHA,
> | `.agents/skills/aitask-pick/SKILL.md` (and every stub alongside it) tells the
> | agent to read `codex_tool_mapping.md`, and renders and dispatches with
> | `--agent codex`. A second agent reading the same root (agy reads
> | `.agents/skills/`) would therefore run the Codex variants. The t834 agent
> | suffixes stop the rendered output paths from colliding, but not this.
> | 
> | Where the doc describes shared-root semantics (`AGENT_SHARED_SKILLS_ROOT`),
> | consider listing "stub agent dispatch" as a touchpoint for a second agent on a
> | shared root. The fix itself (an agent-neutral stub, or a location only agy
> | reads) belongs to t835_2. Measured agy facts: aidocs/codeagents/agy_cli.md §4.

> **👁 note:read** id=2026-12-12T21:40:53Z.8d682844340e45ff8c89f250 by=t2499 at=2026-12-12T21:40:53Z mode=explicit ids=2026-12-12T16:45:27Z.26513596a64ea2d8f3ea4082

## Gate Runs
<!-- Appended by the gate framework. Do not edit by hand; use `./.aitask-scripts/aitask_gate.sh append` for corrections. -->

> **✅ gate:plan_approved** run=2026-12-12T20:15:26Z status=pass attempt=1 type=human

> **✅ gate:review_approved** run=2026-12-12T21:40:14Z status=pass attempt=1 type=human

> **🔄 gate:risk_evaluated** run=2026-12-12T21:44:00Z-risk_evaluated-a1 status=running attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Note: stuckhash:b477624a7567c2eb

> **✅ gate:risk_evaluated** run=2026-12-12T21:44:00Z-risk_evaluated-a1 status=pass attempt=1 type=machine
>
> Verifier: `aitask-gate-risk`
> Result: risk evaluated (## Risk section + both levels present)
> Log: `.aitask-gates/2499/risk_evaluated_2026-12-12T21:44:00Z-risk_evaluated-a1.log`
