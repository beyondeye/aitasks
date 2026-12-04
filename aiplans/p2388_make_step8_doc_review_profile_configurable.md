---
Task: t2388_make_step8_doc_review_profile_configurable.md
Base branch: main
Output branch: main
---

# t2388 — Make the Step 8 documentation review profile-configurable (`doc_review`)

## Context

t2369 added a documentation review to task-workflow Step 8. It runs a review round before
the approval prompt, adds a summary block to the prompt, runs a commit check and puts a
final guard in front of the code commit. t2369 made all of this profile-invariant on
purpose. The user has now decided it should be switchable per execution profile, and
(2026-12-04, during plan review) that it should be **off by default**:

- new bool key `doc_review`; **a missing key means OFF**. This overrides the task
  body's "missing key = on". `default`, `remote` and every user profile that does not
  set the key therefore lose the review;
- `fast` ships `doc_review: true` explicitly, so the `fast` render stays exactly as it
  is today;
- off (`false` or absent) renders the whole mechanism away from that profile's
  task-workflow variant, and the code commit becomes a plain path-scoped commit with
  its own failure rules (§1 item 7). Keeping the guard without review evidence would
  block every commit that touches a doc page.

The Step 8 approval prompt itself is untouched in both modes. `doc_review` is not a
Step 8 skip key, so "(currently: none)" in the NON-SKIPPABLE preamble stays true.

Consequence for the task's acceptance criteria: the `fast` renders stay byte-identical
to today's goldens. The `default` and `remote` goldens, and the remote headless
prerenders, change **deliberately** to the off form.

Out of scope, unchanged: the `docs_updated` gate and `aitask-gate-docs-updated`,
`aitask_doc_review.sh` / `lib/doc_review_record.py`, `/aitask-docs-review`.

Concurrency: t2370's uncommitted hunks in these files have landed (user confirmed). Every
target file was clean against HEAD on 2026-12-04. Before the **first edit of each file**,
re-run `git diff --quiet HEAD -- <file>`. If a file is dirty again, stop and ask.

## Design decisions

- **One Jinja switch.** Put `{%- set doc_review_on = (profile.doc_review is defined and profile.doc_review) %}`
  on its own line right after the `### Step 8: User Review and Approval` heading block.
  Its leading `-` swallows the line. Every site tests `doc_review_on`, so the sites
  cannot disagree. This is the existing `is defined and …` idiom (cf. `record_gates`).
- **The on-branch text is byte-identical to today.** All on-text stays where it is.
  Inline sites use `{% if doc_review_on %}…{% endif %}` inside the line. Block sites use
  the existing `{%- if … %}` / `{%- endif %}` line idiom. Proof: `SKILL-fast.md` is
  unchanged, and the render parity check below holds.
- **`doc-review.md` stays as it is, with no Jinja.** The closure walker
  (`skill_template.py walk_closure`) renders only the files a rendered page
  references. An off render of SKILL.md has no `doc-review.md` reference, so that
  profile's tree simply has no copy. The procedure is still shipped and still in
  `WRAPPED_FILES_INVARIANT`. Test 0 renders each workflow file directly, so its
  inventory and its single `doc-review-default.md` golden are unchanged.
  **Remote is now off**, so the committed remote prerenders of `doc-review.md` become
  orphans, and walk-verify does not flag orphans (it only checks closure targets).
  §8 removes them explicitly.
- **Codex route.** `.agents/skills/codex_tool_mapping.md` is a static file shared by all
  profiles, so it gets a conditional sentence rather than a second code block.
  `test_doc_review_step8_contract.sh` `M_no_unguarded_commit_approved` requires exactly
  one `aitask_gate.sh commit-approved` invocation in the file. The rendered Step 8
  off-branch says the same, so both surfaces agree.

## Implementation

### 1. `.claude/skills/task-workflow/SKILL.md` (template), Step 8. All sites are gated on `doc_review_on`.

1. **Set line**: add it after the Step 8 heading, before the `record_gates` procedure-gate
   block (which holds site 2).
2. **~L744 docs_updated dispatch sentence** (inside the `record_gates` block):
   `…is not re-dispatched.{% if doc_review_on %} That skip is why the documentation review below … still reviewed.{% endif %}`
3. **Review round bullet (~L751)**: wrap it as
   `…continue below in every case.` / `{%- if doc_review_on %}` / *(blank)* / `- **Documentation review …** … no extra prompt.` / `{%- endif %}` / *(blank)* / `- **Show change summary:**`
4. **Approval question (~L762)**: keep the base question, and put the
   ` — when the documentation review returned a summary block … sure to read.` clause in an
   inline `{% if %}`.
5. **Commit check (~L768)**: the first sub-bullet of "If Commit changes" goes in a
   `{%- if %}` / `{%- endif %}` line pair.
6. **Final Implementation Notes `- **Documentation review:**` line (~L780)**: same line-pair wrap.
7. **Code commit item 1 (~L793-826)**: `{%- if doc_review_on %}` holds today's text,
   from `1. **Code commit** … behind the final documentation guard` through the
   "The commit happened only when …" paragraph. `{%- else %}` holds the pre-t2369
   by-name form (from `git show 251595ebb^:.claude/skills/task-workflow/SKILL.md`):
   `1. **Code commit** — commit the source code changes **by name**. `main` is … conventions.md`):`
   plus the fenced block `git add -- <…git_does_not_track_yet>    # skip if all are tracked` /
   `git commit -F - -- <changed_code_files> <<'EOF'` … `EOF` / `git show --stat <sha>    # <sha> from the commit's "[<branch> <sha>]" line — not HEAD`.
   Then this new prose (review concerns 1 and 4):
   *"**The commit happened only when the command's exit status is 0 and its output has
   git's `[<branch> <sha>]` line.** Anything else — a `pre-commit` hook that rejected it,
   for one — means **no code commit was made, and the plan file commit below is not run
   either**. Show the error. **When the fix leaves the approved change set as it was** —
   the same files with the same contents, e.g. a released `index.lock` or a tool the hook
   needed — run the commit again. **When the fix changes any file's contents or the set
   of files to commit**, a hook's own rewrite included, return to the top of Step 8 and
   issue the approval prompt again: the approval was for the change set as it stood. A
   failed commit is never followed by the later steps as if it had landed."*
   Then the Codex route (concern 2): *"An agent whose tool mapping commits the reviewed
   change through `./.aitask-scripts/aitask_gate.sh commit-approved` runs that call
   without a documentation guard (this profile keeps no documentation review, so there
   is no evidence for one to check), and reads its result exactly as its tool mapping
   says, including when to record the review gate."* Then `{%- endif %}`. The shared
   "Only include implementation files …" paragraph stays outside the conditional.
8. **Plan file commit item 2 (~L828)**: keep the success/no-code condition in **both**
   branches and make only the guard clause conditional (concern 1):
   `2. **Plan file commit** — only after the code commit above was made, or was legitimately skipped because there are no code changes{% if doc_review_on %}; never after a failed guard{% endif %}. Stage and commit the updated plan file:`
9. **"Need more changes" (~L847)**:
   `  - Make the requested changes{% if doc_review_on %}. **When the feedback changes …** … stated resolution.{% endif %}`
10. **`Concern resolutions:` line (~L858)**: line-pair wrap.

After editing, grep the template for any `doc-review` / `aitask_doc_review` /
`Documentation review` occurrence outside a `doc_review_on` region. Expect none.

### 2. `.claude/skills/task-workflow/profiles.md`

- Profile Schema table row (after `enableFeedbackQuestions`):
  `` | `doc_review` | bool | no | `true` = run the Step 8 documentation review (review round, prompt summary, commit check and final commit guard); `false` — **the default, and what an absent key means** — = render all of it away, so Step 8 commits by path with no documentation guard. Shipped: `fast` sets `true`; `default` and `remote` leave it out (off) | Step 8 | ``
- New `### Documentation review` subsection (after "Parallel-safety assessment", and
  added to the TOC):
  - it is opt-in and off when absent;
  - what turning it on adds (the four mechanisms plus the durable "Documentation
    review:" plan line);
  - what stays the same either way: the approval prompt, the `docs_updated` gate if
    declared, `/aitask-docs-review`;
  - what a profile without it gives up, worded per concern 3: the documentation-specific
    review and its freshness checks. Pages are not reviewed against the guide, their new
    facts are not checked against the code, and nothing checks that the documentation
    being committed is the reviewed revision. The commit route's own approval binding is
    unaffected: plain `git commit` takes the files as they are when it runs, and Codex's
    `commit-approved` still commits only the approved snapshot of the bound files;
  - why it ships off except in `fast`: the cost of a review round per Step 8 pass.
  §4's help text and §7's website section use the same wording.
- Notes bullet near L284: "`doc_review` is off when omitted; set `true` to opt in (the
  shipped `fast` profile does)".

### 3. `.agents/skills/codex_tool_mapping.md`, "The review commit" bullet

Concern 2: state the profile condition **before** the command, and make the result
handling shared by both modes.
- Rewrite the lead-in: "Write the commit message to a file and run `commit-approved`.
  **When the profile sets `doc_review: true`** (the Step 8 you follow then has a
  documentation review), run it **behind the workflow's final documentation guard**,
  as one command:" … block unchanged … Then, right after the block: "**Without
  `doc_review: true`** (the key is `false` or absent, which is the default), the Step 8
  you follow has no documentation review and no guard. Run the `commit-approved` line
  from that block on its own, without the `if`: there is no review evidence for a guard
  to check, and the guard would block every change that touches a documentation page.
  The guard paragraphs below then do not apply. The result handling after them applies
  in both modes." This adds no second invocation string, so
  `M_no_unguarded_commit_approved` still holds.
- Shared result handling: keep the existing sentence verbatim (it is the
  `M_existing_commit_handling_kept` needle) and add after it:
  "`COMMIT:committed_index_not_refreshed|<commit>` means the same: the commit landed on
  the branch and only the index was not brought to it for the committed paths, so
  `git status` may still list them as modified. Record the gate as above with the same
  `approval=`. Do not commit those paths again." This matches `doc-review.md` item 5
  and `aitask_questions/commit.py:172`.

### 4. Settings TUI: `.aitask-scripts/lib/profile_editor.py` (clean vs HEAD; re-check before editing)

- `PROFILE_SCHEMA`: add `"doc_review": ("bool", None)`.
- `PROFILE_FIELD_INFO`: add a summary ("Run the Step 8 documentation review before
  committing (opt-in)") and detail text: true = review round, prompt summary, commit
  check and commit guard; false or unset (the default) = none of them, plain commit by
  path. State what is given up in §2's wording.
- `PROFILE_FIELD_GROUPS`: add a new `("Documentation Review", ["doc_review"])` group
  after `("Gates", …)`.

### 5. Profiles

- `aitasks/metadata/profiles/fast.yaml` and `seed/profiles/fast.yaml`: add `doc_review: true`
  with a short comment (opt-in: absent or `false` renders the Step 8 review and commit
  guard away). The metadata copy is on the task-data branch. Commit it with
  `./.aitask-scripts/aitask_task_commit.sh`. The seed copy goes in the code commit.
- `default.yaml` / `remote.yaml` (metadata and seed): unchanged. Off by omission.
- `tests/fixtures/skills/profiles/fast.yaml` mirrors the metadata fast profile. Check
  whether any test asserts that parity; if one does, add the key there too.

### 6. Tests

**`tests/test_doc_review_step8_contract.sh`**
- `check_step8` currently reads the raw template. Once the template holds both commit
  forms, `W_no_unguarded_commit` would fail on raw text. Change it to check **rendered**
  text: resolve the Python with `python_resolve.sh`, and SKIP with exit 0 when minijinja
  is missing, as `test_skill_render_task_workflow.sh` does. Render `$SKILL` and every
  W-mutant through `aitasks/metadata/profiles/fast.yaml` (on) before calling
  `check_step8`. The `GOLDEN` stays `SKILL-fast.md`. The `sk_blk` / `gd_blk` equality
  asserts use the rendered text.
- New section **"4. review off"**. Render SKILL.md through **two off profiles**: the
  real `default.yaml` (key absent, the **missing-key = off** case) and a synthetic
  fast copy with `doc_review: false` in `$FIXTURE_ROOT`. Assert for each:
  - absent: `doc-review.md`, `aitask_doc_review.sh`, `DOC_GUARD_FAILED`, `GUARD:clean`,
    `Documentation review`, `Documentation commit check`, `Concern resolutions`,
    `documentation review below`, `never after a failed guard`;
  - present in Step 8: the plain block (`git add -- <changed_code_files_git_does_not_track_yet>    # skip if all are tracked`,
    `git commit -F - -- <changed_code_files> <<'EOF'`, `git show --stat <sha>`); exactly one
    `git commit -F -` in Step 8; the unchanged base approval question and its three
    options; the Codex sentence including "reads its result exactly as its tool mapping
    says";
  - **ordering pinned (concern 1):** checked with `ordered`: the `git commit -F -` block →
    "**The commit happened only when the command's exit status is 0 and its output has git's `[<branch> <sha>]` line.**" →
    "**no code commit was made, and the plan file commit below is not run either**" →
    `**Plan file commit** — only after the code commit above was made, or was legitimately skipped because there are no code changes. Stage and commit`;
  - **retry split pinned (concern 4):** both "**When the fix leaves the approved change
    set as it was**" … "run the commit again" and "**When the fix changes any file's
    contents or the set of files to commit**" … "return to the top of Step 8 and issue
    the approval prompt again" are present, and there is no unconditional
    "fix its cause, and run the commit again";
  - **controls:** the absent-needle check run on the on-render (fast) must report
    presence. Off-render mutants fail their check: one with the success condition
    stripped from the plan-commit line, and one with the change-set sentence removed.
- **Equivalence:** render(`default.yaml`) == render(`default.yaml` + `doc_review: false`),
  so absent = false.
- **Codex mapping, both modes (concern 2)**, added to `check_map`:
  `M_disabled_route_stated` checks that "**When the profile sets `doc_review: true`**"
  comes before the guarded block and the "**Without `doc_review: true`**" paragraph
  after it. `M_index_not_refreshed_shared` checks that
  `COMMIT:committed_index_not_refreshed|<commit>` is in the shared result paragraph
  with "Record the gate as above with the same `approval=`". Each check gets a mutant.

**`tests/test_skill_render_task_workflow.sh`**: rewrite the `doc-review.md` comment in
`WRAPPED_FILES_INVARIANT`. The file still has no Jinja and is still invariant. Since
t2388 the *switch* lives in SKILL.md (`doc_review`, opt-in, absent = off): a profile
without it stops referencing the file, so the walker does not render it into that tree.
Record the reversal and its reason: the user chose to make the review opt-in. Its cost
is a review round per Step 8 pass, and turning it off gives up the documentation review
and its freshness checks, not the commit route's approval binding.

**New `tests/test_profile_editor_doc_review.py`**, modeled on
`tests/test_profile_editor_shadow_tier.py`: schema is `("bool", None)`, a FIELD_INFO
entry exists, the key is in a FIELD_GROUP, `collect_profile_values` round trip, and
shipped values (`fast` metadata and seed = `true`; `default` / `remote` omit the key).

**Golden and grep audit:** grep `tests/` for consumers of `SKILL-default.md` /
`SKILL-remote.md` or the remote prerenders that expect doc-review text, e.g.
`tests/test_inbox_surfacing_render.sh`, `test_docs_review_contract.sh` and
`test_gate_codex_approvals.sh`. Adjust any that pinned the on-text to a non-fast render.

### 7. Docs (current-state prose only)

- `website/content/docs/skills/aitask-pick/execution-profiles.md`: key table row for
  `doc_review` (opt-in, off when absent; `true` turns on the Step 8 documentation review
  and its commit guard; the shipped `fast` profile turns it on; link to the
  Documentation Review page), plus a sentence beside the `enableFeedbackQuestions`
  default line.
- `website/content/docs/skills/aitask-pick/documentation-review.md`: the intro says the
  review runs when the profile sets `doc_review: true` (the shipped `fast` profile
  does). New `## Turning the review on or off` section: the key, what is skipped
  without it (§2's wording), and what stays (your approval still allows the commit,
  the commit route's own approval binding applies, the `docs_updated` gate is
  unaffected).
- `website/content/docs/skills/aitask-pick/_index.md` §Documentation Review: say it runs
  when the profile turns it on.
- `website/content/docs/skills/aitask-docs-review.md` L30: qualify "The review step of
  `/aitask-pick` runs it …" with "when the profile turns the documentation review on".
- `aidocs/framework/doc_review_record.md`: one paragraph. The Step 8 review is opt-in
  (`doc_review: true`); without it no record is written and Step 8 commits unguarded.
  The gate's use of the record is unchanged.
- `aidocs/codeagents/codex_questions.md` ~L251: qualify "The task workflow puts its final
  documentation guard" with "(when the profile sets `doc_review: true`)".

### 8. Rendered copies, goldens, orphans

- **Goldens:** regenerate `tests/golden/procs/task-workflow/SKILL-{default,remote}.md`
  with the loop in `tests/test_skill_render_task_workflow.sh`. **Review the diff**: it
  must be exactly the removal of the doc-review sites plus the off-form commit text,
  and nothing else. `SKILL-fast.md` and every other golden must be unchanged.
- **Remote headless prerenders:** regenerate with `./.aitask-scripts/aitask_skill_rerender.sh remote`
  (or `skill_template.py walk-write <entry> aitasks/metadata/profiles/remote.yaml <agent> . --force`
  for the headless entries). Expected changes in all three trees
  (`.claude/skills/task-workflow-remote-/`, `.agents/skills/task-workflow-remote-codex-/`,
  `.opencode/skills/task-workflow-remote-/`): `SKILL.md` (off form) and `profiles.md` (§2 prose).
- **Orphans:** after the rerender, confirm that no rendered remote SKILL.md
  references `doc-review.md`. Then `git rm` the three remote `doc-review.md` copies. Check
  `git ls-files` in each headless prerender dir (`lib/headless_prerenders.sh`
  `ait_headless_prerender_dirs`) against the walk-check closure list, so no other
  orphan is left. The release manifest is built from the committed files, so an
  orphan would ship.
- `./.aitask-scripts/aitask_skill_verify.sh` must pass.

### Post-phase (risk mitigations)

1. [render_parity_all_agents] Before the first SKILL.md edit, save
   `git show HEAD:.claude/skills/task-workflow/SKILL.md` to the scratchpad as
   `SKILL.head.md`. After the edits, for each profile in `default fast remote` × agent
   in `claude codex opencode`:
   - render HEAD's template with the profile **plus `doc_review: true`**, render the
     edited template the same way, and `cmp`. All 9 must be byte-identical, which proves
     the on-branch is today's text for every profile and agent;
   - the edited template rendered with the shipped profile must equal the render with
     `doc_review: false` (for default and remote), and the render with `doc_review: true`
     (for fast).
   A synthetic profile is the shipped YAML plus one appended line, written to the
   scratchpad. Any difference is a template regression: fix the template, do not
   regenerate goldens to match.
2. [mutant_render_must_succeed] In `tests/test_doc_review_step8_contract.sh`, the
   render helper used before `check_step8` asserts the render's exit status is 0 and its
   output is non-empty (`assert_eq "render <label>" 0 "$rc"`), for the real template,
   every W-mutant and every off profile. A render failure is then its own failed
   assertion, and a broken render cannot count as a mutant that was "caught".

### 9. Step 9 (Post-Implementation)

Commit the code by path (`<type>: … (t2388)`), including the regenerated goldens,
prerenders and the `git rm`'d orphans. Commit the task-data files (the metadata
`fast.yaml` and the plan) with `aitask_task_commit.sh`. Then archive per Step 9.

## Verification

- `bash tests/test_doc_review_step8_contract.sh` (all pass, including section 4, its
  controls and the equivalence check)
- `bash tests/test_skill_render_task_workflow.sh` (regenerated default/remote goldens
  match, fast unchanged, Test 0 inventory green)
- `python3 tests/test_profile_editor_doc_review.py`, `python3 tests/test_profile_editor_shadow_tier.py`
- `bash tests/test_doc_review_record.sh`, `bash tests/test_docs_review_contract.sh`,
  `bash tests/test_gate_codex_approvals.sh`, `bash tests/test_inbox_surfacing_render.sh` (regression)
- `./.aitask-scripts/aitask_skill_verify.sh` (prerenders fresh, no orphan doc-review.md)
- Manual: read Step 8 of the default render end to end. Open the settings TUI profile
  editor and confirm the "Documentation Review" group shows and cycles `doc_review`.
- `cd website && python3 check_links.py --build` after the docs edits
- `shellcheck` is not affected (no `.aitask-scripts/*.sh` change)

## Risk

### Code-health risk: low
- Jinja whitespace or conditional slips silently change the on-render; goldens cover only the claude render · severity: medium · → mitigation: inline post-phase render_parity_all_agents
- Rendering before `check_step8` could let a Jinja-broken mutant "fail" for the wrong reason and pass as a caught mutant · severity: low · → mitigation: inline post-phase mutant_render_must_succeed
- Turning remote off orphans its committed `doc-review.md` prerenders, which walk-verify cannot see · severity: low · → handled in §8 (explicit `git rm` + ls-files vs closure check)

### Goal-achievement risk: low
- None identified. Default-off follows the user's explicit 2026-12-04 decision; `fast` keeps the review.

### Planned mitigations
- timing: post-phase | name: render_parity_all_agents | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: on-render byte-identity across 3 profiles × 3 agents | desc: cmp HEAD vs edited SKILL.md renders (forced on) for every profile×agent, plus shipped-profile = forced-off/on equivalence
- timing: post-phase | name: mutant_render_must_succeed | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: vacuous mutant failures after render-before-check | desc: assert render exit 0 / non-empty for template, mutants and the off profiles

## Plan review concerns (2026-12-04) — all verified valid, addressed above
1. **Commit ordering (blocking):** the pre-t2369 text had no "only after the code commit" condition for the plan commit. The fix keeps the success/no-code condition in both branches (§1 item 8), adds a "commit happened only when…" rule to the off-branch (§1 item 7), and pins the order in the off-render tests (§6).
2. **Codex commit results (blocking):** `codex_tool_mapping.md` handled only `committed` / `duplicate`, and `committed_index_not_refreshed` was explained only in `doc-review.md` item 5. The fix states the profile condition before the command and adds shared handling that records the gate with the same receipt (§3), with test checks (§6).
3. **Profile documentation (blocking):** "committed as-is" is true only on the plain git path. The wording now names the loss as the documentation review and its freshness checks, with the commit route's approval binding intact (§2, §4, §7).
4. **Commit retry (blocking):** a direct retry after a fix could commit an unapproved change set. The off-branch retries directly only when the fix leaves the same files with the same contents, and otherwise returns to the Step 8 approval prompt (§1 item 7, pinned in §6).
5. **Default flipped to off (user decision):** a missing key now means off. Default and remote goldens and the remote prerenders change deliberately, the orphaned remote `doc-review.md` copies are removed, and fast stays byte-identical (§§1, 6, 8).
