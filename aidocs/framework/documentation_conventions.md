# Documentation Conventions

Conventions for writing aitasks **user-facing** documentation prose (README,
`website/content/docs/`, CLAUDE.md prose, changelog entries for new changes).

## Current-state-only: no version history in doc bodies

User-facing docs (website, README-level content) describe the **current state
only**.

- No "earlier versions of this page said…", "previously we recommended…",
  "this used to be wrong", "this corrects an earlier mistake".
- State correct behavior positively. Version history belongs in git and PR
  descriptions, not in doc bodies.
- Internal plan files (`aiplans/`) may still record deviations from earlier
  plans — the rule applies to user-facing content.
- **"Delete X, eventually integrate into Y" means redirect cross-refs now,
  defer content migration.** Read Y first. If Y already covers the essential
  content, "integrate" collapses to updating cross-references from X to Y —
  do not wholesale-migrate X's prose into Y in the same task. Defer the
  richer integration as a follow-up task and surface cross-reference
  redirects explicitly in Post-Review Changes (they break silently if
  missed).

## Which page a change updates

`aitasks/metadata/doc_update_guide.md` § "Change-kind → doc-area map" says
which documentation page each kind of change updates, including that a new
page under `website/content/docs/workflows/` also needs a hand-written bullet
in the body list of `workflows/_index.md` (§ "Known footgun"). When you add a
new top-level docs section, also add a link to it in the Documentation section
of the repository's `README.md`.

## Concept pages (`website/content/docs/concepts/`)

The concept-page rules live in the configured doc guide,
`aitasks/metadata/doc_update_guide.md` § "Concept pages", next to the
reader-level model they build on (§ "Reader levels", "Page types", "How a
subject spans levels") and the prose rules (§ "Prose rules"). The
`docs_updated` gate reads only that guide, so it is the single source; do not
restate those rules here.

## "Autonomous", not "auto-execution", for manual-verification prose

In user-facing prose for the manual-verification auto mode (the
`manual_verification_mode` profile knob, the Step 1.5 whole-checklist offer, the
per-item `auto` verb), avoid the terms "auto-execution" / "auto-execute". Use
**"autonomous"** and frame it plainly: a manual-verification checklist is meant
to be worked through by a *human*, but it can instead be run **fully or partially
by an AI agent** — the agent handles the mechanically-checkable items (CLI calls,
file inspection, tmux-driven TUIs) and leaves human-only checks (visual
rendering, UX judgement) for the interactive loop.

The rule governs **prose and section headings only**; the internal procedure
files still name it the "Auto-Verification Procedure". Keep literal identifiers
verbatim where they are code/config tokens: the `auto` verb, the `autonomous` /
`autonomous_with_plan` profile values, the `…_manual_verification_auto.md` plan
filename, the plan's `## Execution Log` heading, and fixed commit subjects. The
canonical section heading for this content is `## Autonomous verification`. The
rule applies to the sibling Codex / OpenCode skill-port docs too.

## Genericize the supported-agent set in blurb prose

In marketing / introductory / blurb prose, do not enumerate the full
supported-agent set — prefer agent-set-agnostic phrasing ("Claude Code and all
other supported coding agents"). Keep literal enumerations only where the list
*is* the documentation (CLI mapping tables, per-agent install / known-issue
sections, model-self-detection lists, touchpoint tables).

This rule is documented in full — preferred phrasings, the acceptable
one-or-two-anchor variant, and the complete list of literal-enumeration
exceptions — in `aidocs/framework/adding_a_new_codeagent.md` §23b ("Genericization rule").
Follow it there; this entry exists so doc writers who are *not* adding an agent
still reach the rule from a general "how to write docs" entry point.

## Internal links on the website: prefer `{{< relref >}}`, and sweep the build

For a link between pages under `website/content/`, use
`{{< relref "/docs/..." >}}` rather than a hand-written relative path. An anchor
goes outside the shortcode:
`[Text]({{< relref "/docs/tuis/monitor/reference" >}}#pane-classification)`.

The reason is enforcement, not style. `refLinksErrorLevel` is unset, so Hugo's
default `ERROR` applies and a relref whose target page does not exist **fails
the build**. A hand-written relative path is just text — nothing validates it —
and a `#fragment` naming a heading that does not exist builds green either way.
That class stayed live on the published site until t1682 swept for it.

After editing any page under `website/content/`, run:

```bash
cd website && python3 check_links.py --build
```

It resolves every same-site link in the *generated* HTML (never by mapping
source filenames to output paths — `_index.md` builds to
`<section>/index.html`, and the same source may carry site-root, page-relative
and `../../` forms) and exits non-zero on any broken link. `--build` renders
into a private temporary directory rather than reading `website/public/`, which
is gitignored and may hold whatever anyone last built. The same check runs in
`.github/workflows/hugo.yml` after the release build, so a dead link blocks the
deploy. See `website/README.md` for the flags.

**One link stays relative on purpose.** In
`website/content/docs/tuis/board/_index.md`, the "How to Mark Tasks" link is
written `how-to/#how-to-mark-tasks`. `check_links.py` uses that link as its
extractor control, a known link it must find in the built page to prove its
link extraction works (`CTL_EXTRACT_PAGE`, `CTL_EXTRACT_HREF_REL`,
`CTL_EXTRACT_HREF_ROOT_SUFFIX`). The sweep fails unless an `<a>` in the built
overview carries it as an unquoted href, as `--minify` writes it. Hugo before
0.156 renders it page-relative (`href=how-to/#how-to-mark-tasks`); newer Hugo
renders it root-relative, under the site's base path
(`href=/docs/tuis/board/how-to/#how-to-mark-tasks` at the default base). The
checker accepts either form. An HTML comment above the link says so. Leave it
relative when converting the page's other links; moving the control is a change
to `check_links.py`, not to the page.

## Placeholders in website prose: escape them outside code spans

`website/hugo.toml` sets
`markup.goldmark.renderer.unsafe = true`, so raw HTML passes through. A
placeholder such as `<N>` written in plain prose or bold text is read as an
HTML tag and disappears from the page: **Rename Task t<N>** renders as
"Rename Task t". Write `t\<N\>` outside backticks; inside a code span
(`` `t<N>` ``) it is safe. Neither `hugo build` nor `check_links.py` reports
the loss.
