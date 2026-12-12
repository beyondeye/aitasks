---
priority: medium
effort: medium
depends: []
issue_type: documentation
status: Implementing
labels: [codeagent, documentation]
created_at: 2026-12-12 18:31
updated_at: 2026-12-12 18:36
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
