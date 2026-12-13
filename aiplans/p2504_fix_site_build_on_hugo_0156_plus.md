---
Task: t2504_fix_site_build_on_hugo_0156_plus.md
Base branch: main
Output branch: main
---

# t2504 — Fix the website build on Hugo >= 0.156

## Context

The website build fails on any Hugo >= 0.156 (the local Hugo is 0.172) with
"`.Site.AllPages` was deprecated in Hugo v0.156.0 and subsequently removed".
The caller is Docsy v0.14.3's `assets/json/offline-search-index.json`, which
renders only because `website/hugo.toml` sets `offlineSearch = true`.
So `hugo build` and `check_links.py --build` both fail locally. CI is unaffected
because `.github/workflows/hugo.yml` pins Hugo 0.155.3.

A second problem shows up once the build works. `check_links.py`'s
`CTL_EXTRACT_HREF` self-control expects the relative href
`how-to/#how-to-mark-tasks` on `docs/tuis/board/index.html`, but Hugo >= 0.156
writes it in root-relative form (`/docs/tuis/board/how-to/#how-to-mark-tasks`).
The sweep then prints `SWEEP: FAILED` even when there are 0 broken links.

**Scope (fixed by the user):** the local offline-search template override, the
link-checker fix for both URL forms, and verification on Hugo 0.155.3 and 0.172.
No Hugo or Docsy pin changes and no new follow-up task. The Docsy/Hugo upgrade,
including removal of this override, belongs to existing task **t600**. t600
starts from t2504's landed changes and carries the link-checker fix forward.

**Approach chosen: a local template override, not a Docsy upgrade.**
I checked the Docsy releases on the Go proxy:
- v0.15.0 still calls `.Site.AllPages`.
- v0.16.0 and later raise the minimum Hugo to 0.160.1, which would force a CI
  bump. They also reorganize the repository and move Bootstrap and Font Awesome
  to npm for module installs.

That is a migration task, not a low-effort bug fix. Pinning an upper bound on
Hugo would leave every newer local Hugo broken. A project-level asset at
`website/assets/json/offline-search-index.json` shadows the theme's copy, and
the same template with `.Site.AllPages` replaced by `.Site.Pages` works on both
0.155.3 and 0.172. For this single-language site (`en` only) the two return the
same page set.

## Implementation steps

1. **Create `website/assets/json/offline-search-index.json`**: a verbatim copy
   of Docsy v0.14.3's template (it is in the module cache). Change only one
   thing: `range where .Site.AllPages …` becomes `range where .Site.Pages …`.
   Add a leading `{{- /* … */ -}}` comment covering:
   - why the override exists (Hugo 0.156 removed `.Site.AllPages`; Docsy <= 0.15
     still uses it);
   - that the copy is from Docsy v0.14.3;
   - that `.Site.Pages` equals `.Site.AllPages` only while the site has one
     language;
   - that the override is temporary: t600 (Hugo/Docsy upgrade) removes it.
     Removal must be verified with the override **absent**, by rebuilding and
     checking that a known offline-search query finds the expected page. A
     present override would shadow the upgraded theme's template.

   The comment is trimmed, so the JSON output is unchanged.

2. **`website/check_links.py` — make the extractor control accept both forms.**
   - Replace the single `CTL_EXTRACT_HREF` with a relative form plus a
     root-relative suffix:
     `CTL_EXTRACT_HREF_REL = "how-to/#how-to-mark-tasks"` and
     `CTL_EXTRACT_HREF_ROOT_SUFFIX = "docs/tuis/board/how-to/#how-to-mark-tasks"`,
     matched as `base_path + suffix`. That covers a project-path base URL too.
   - Add a helper `ctl_extract_hrefs(base_path)` that returns both forms. Use it
     at the two `href == CTL_EXTRACT_HREF` comparisons in `sweep()` (lines ~243
     and ~275), and in the "unquoted in the output" check (~292), which becomes
     `any(f"href={h}" in text for h in forms)`.
   - Update the comment block and the docstring note. Behaviour stays strict: a
     page with neither form still fails the control.

3. **`website/content/docs/tuis/board/_index.md:50`**: the HTML comment that pins
   the link as relative still holds, because the source stays relative. Add that
   Hugo >= 0.156 renders it root-relative and the checker accepts both forms.

4. **`website/README.md`**:
   - In "Checking Internal Links", add one sentence: the checker's extractor
     control accepts both renderings of the control link (relative on Hugo
     < 0.156, root-relative on newer Hugo).
   - Next to the prerequisites table, add one line noting that
     `assets/json/offline-search-index.json` overrides Docsy's template so the
     site builds on Hugo >= 0.156, and that the Hugo/Docsy upgrade retires it.
     The README names no task ids, because it is user-facing current-state prose.

   This is current-state prose only, not version history. CLAUDE.md's
   `(>=0.155.3)` stays correct and is left untouched; it also carries another
   session's uncommitted edits.

### Post-phase (risk mitigations)
1. [verify_index_equivalence] Download `hugo_extended_0.155.3_linux-amd64.tar.gz`
   from the official Hugo GitHub release into the scratchpad, in its own empty
   directory, and check it against the release's `checksums.txt`. Build `website/`
   twice with that binary into scratch destinations (`--gc --minify`):
   - (a) with the override in place;
   - (b) with the override hidden, by copying `website/` to a scratch dir and
     deleting the override there.

   `cmp` the two `offline-search-index.*.json` files; they must be byte-identical.
   Any difference is a failure: stop and report it, and do not commit.

## Verification

- `cd website && hugo build --gc --minify --destination <scratch>` on Hugo 0.172
  succeeds, and `<scratch>/offline-search-index.<hash>.json` exists and is
  non-empty.
- `python3 check_links.py --build` on 0.172 reports `broken: 0`, all controls
  `True`, and `SWEEP: PASSED`.
- Download the Hugo extended 0.155.3 tarball into the scratchpad. Build there
  with and without the override; the offline-search JSON is byte-identical.
  Then run `check_links.py --build` with that binary first on PATH and confirm
  `SWEEP: PASSED`, so the relative-form path still works and CI is not
  regressed.
  Also assert that the 0.155.3 build's `docs/tuis/board/index.html` contains
  `href=how-to/#how-to-mark-tasks`, which proves this run took the **relative**
  branch.
- Project-path base on 0.172, in two parts:
  1. Build with `--baseURL "https://example.org/aitasks/"` into a scratch
     `--public` directory and assert that its `docs/tuis/board/index.html`
     contains `href=/aitasks/docs/tuis/board/how-to/#how-to-mark-tasks`.
     If the build emitted the relative form instead, a pass would only exercise
     the relative branch.
  2. Run `check_links.py --public <that dir> --base-url "https://example.org/aitasks/"`.
     It must pass, which proves the `base_path + suffix` branch matched.
- Root-relative form at the default base on 0.172: the same assertion with
  `href=/docs/tuis/board/how-to/#how-to-mark-tasks`.
- Negative control: temporarily point the suffix at a nonexistent anchor, in a
  scratch copy of the script only. The extractor control must report `False`.
- `bash tests/test_docs_readme_links.sh`, and run `check_links.py` again after
  the README/doc edits.

## Risk

### Code-health risk: low
- The project-level override shadows Docsy's `offline-search-index.json`, so changes to that template in a future Docsy upgrade would be silently masked until the override is deleted · severity: low · → mitigation: none spawned; owned by existing task t600 (see "Handoff to t600")

### Goal-achievement risk: low
- `.Site.Pages` might not select exactly the page set `.Site.AllPages` did, which would silently change the offline-search index on CI's Hugo 0.155.3 · severity: low (residual: addressed by inline post-phase verify_index_equivalence) · → mitigation: inline post-phase verify_index_equivalence

### Planned mitigations
- timing: post-phase | name: verify_index_equivalence | type: test | priority: medium | effort: low | inline_risk: low | added_complexity: low | addresses: goal-achievement — .Site.Pages vs .Site.AllPages index equivalence | desc: Build on Hugo 0.155.3 with and without the override and require a byte-identical offline-search JSON

(This list deliberately has no `after` line. The code-health risk is owned by
the existing task t600, not by a mitigation spawned from this plan. A
`created: t600` witness is reserved for tasks that the mitigation creation
process made or recovered, and Step 8d would wire t600 into
`risk_mitigation_tasks` on the strength of it. So Step 8d is a no-op for this
task.)

## Handoff to t600

t600 is linked through prose only: the `## Risk` bullet above and this section.
No mitigation bookkeeping records it.

At Step 8e, offer to send t600 an `/aitask-note`; it is never sent
automatically. The note would carry:
- the landed override file `website/assets/json/offline-search-index.json`;
- the code commit;
- the two-form `CTL_EXTRACT_HREF` control in `check_links.py`, which t600 keeps;
- the 0.155.3 byte-identity result.

It would also spell out an **override-retirement order**, because a project
override that is still present shadows the upgraded theme's template. With the
override in place, a passing search check proves nothing about the theme. So
t600 should:
1. Delete or disable the override in its working copy first.
2. Rebuild with the upgraded Hugo/Docsy pair.
3. Confirm in the built site that offline search works: the index JSON is
   generated, and a known query (e.g. "board") lists and opens the expected page.
4. Only then commit the removal.

If search fails without the override, the upgraded theme still needs it, or a
successor to it. That is a finding for t600, not a reason to keep the override
silently.

## Step 9 reference
Post-implementation: commit the code and the plan separately, then archive via
the task-workflow Step 9. This is current-branch mode, so there is no merge.
