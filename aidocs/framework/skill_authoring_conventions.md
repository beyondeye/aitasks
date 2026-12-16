# Skill / Workflow Authoring Conventions

Specialist guidance for authoring or modifying skills under `.claude/skills/`,
`.agents/skills/`, `.opencode/skills/`, or `.opencode/commands/`. CLAUDE.md carries only the source-of-truth pointer
and the `aitask_skill_verify.sh` reminder; the rules below apply when actually
editing skill files.

## Verifying `.j2` templates before commit

When you add or modify a `.j2` authoring template (`.claude/skills/<skill>/SKILL.md.j2`)
or any per-agent stub surface (`.claude/skills/<skill>/SKILL.md`,
`.agents/skills/<skill>/SKILL.md`, `.opencode/commands/<skill>.md`,
`.opencode/skills/<skill>/SKILL.md`), run before committing:

```bash
./.aitask-scripts/aitask_skill_verify.sh
```

This renders every `.j2` against `default.yaml` for the 3 supported agents
(claude, codex, opencode) — the default profile only; other profiles are not
rendered, except that a skill marked `prerender_for_headless` also has its
committed headless-profile prerenders walk-verified against the source.

The walk-verify reads the files on disk, so in a working checkout an ignored
or uncommitted local render hides a closure file that was never committed. The
release therefore runs the same check on a **clean** input:
`./.aitask-scripts/aitask_release_verify.sh . --manifest seed/headless_prerenders.txt`
on its git checkout. The script provisions the shipped `seed/profiles/` and
runs this verifier unchanged, so a stale or uncommitted closure file blocks the
release. It then writes `seed/headless_prerenders.txt`: the exact headless
file list, with a hash and git mode per file. Install and `ait setup` deliver
exactly that list's `.agents/skills/` part, and never overwrite or commit a
listed path the consumer has changed (`lib/headless_prerenders.sh`). A
committed headless dir must therefore appear in
`lib/headless_prerenders.sh`, which `.gitignore` and setup's negation rules
mirror. Before releasing, run the same check locally on a `git clone` of the
commit (never a `git archive` export: the wrapper-parity stage needs git
metadata) with `AIT_PYTHON=~/.aitask/venv/bin/python`.

walk-verify compares only the files a closure renders, and
`aitask_skill_rerender.sh` overwrites without deleting. So when a closure stops
referencing a file, the old prerender stays behind, and the manifest ships every
tracked file in those dirs. The verifier therefore also lists the files in the
`lib/headless_prerenders.sh` dirs that exist on disk, tracked or
untracked-not-ignored. Each one that no headless closure renders fails as
`PRERENDER_ORPHAN:`. A leftover appears when a closure shrinks or when a
procedure's source moves to another dir. Nothing deletes it for you: remove
exactly the files the verifier names (`rm <path>`). Never `git clean` a
prerender dir, which would also drop untracked files a headless closure does
render and that are waiting to be committed. Populated prerender dirs with no
headless closure to check them against fail too, as
`PRERENDER_FAIL: … no headless closure was discovered`. That
happens when no profile has `headless: true` or no template sets
`prerender_for_headless`. A skill dir, template or profile the verifier cannot
read fails the run as an incomplete discovery, and the verifier then gives
neither verdict: a closure set missing one closure would call that closure's
valid files orphans. The closure target list comes from the read-only
`skill_template.py walk-targets <entry> <profile.yaml> <agent> <repo_root>`.

A closure file renders into `<source-dir>-<profile>-/`, so the prerender dirs
are shared with local renders. The `task-workflow-remote-` dir also receives
the `remote` renders of every non-headless skill that references a
`task-workflow/` procedure. A procedure that only non-headless skills reference
must therefore not live in a dir whose `<dir>-<headless-profile>-` render is
committed. Put it in its owning skill's dir instead, as
`aitask-fold/related-task-discovery.md` does: its renders then land in a
gitignored dir. The verifier checks this statically. It walks every
non-headless template under each shipped headless profile and fails with
`PRERENDER_LOCAL_LEAK:` for each target that lands in a prerender dir but that
no headless closure renders. A rerender would leave that file untracked there.
The check covers the shipped `profiles/<p>.yaml` only. `aitask_skill_render.sh`
honours a per-user `profiles/local/<p>.yaml` override, which can render other
references into the same dirs, and what a rerender actually wrote is covered
only by the on-disk `PRERENDER_ORPHAN` guard.

The verifier also walks each authoring template's dep closure
to verify every transitive `.md` reference resolves and renders cleanly, and
asserts each stub surface contains the canonical markers from
`aidocs/framework/stub-skill-pattern.md` (resolver call, render call, trailing-hyphen
Read path). The script exits non-zero on any render error, broken closure
reference, or stub-pattern violation; address every failure before committing.

If no `.j2` templates exist yet and the headless prerender dirs are empty, the
command prints
`aitask_skill_verify.sh: no .j2 templates found — nothing to verify.` and
exits 0. With populated prerender dirs it fails instead, as above.
`aitask_skill_verify.sh` writes nothing in the repository (only a temporary
directory, removed on exit); it is safe to run anytime.

## Extract new procedures to their own file

Any new procedure added to an aitasks skill (task-workflow or sibling) goes in
its own file (`.claude/skills/<skill>/<name>.md`); the calling `SKILL.md` /
`planning.md` carries only a thin "Execute the **\<Procedure Name\>** (see
`<name>.md`) with: \<context vars\>" reference. No inlined procedure bodies; no
"either inline or extract" alternatives. The agent-specific case (e.g., Claude
Code's internal plan-file externalization) is one instance of this rule — wrap
the reference in a conditional like "If running in Claude Code, execute …. Other
agents skip this step because \<reason\>."

Inlined bodies in shared files duplicate when the procedure fires from multiple
call-sites, drift silently when the tree is ported to `.opencode/` / `.agents/`, and create conflict surface when multiple aitasks touch the same
SKILL.md region.

## Authoring-reference docs live in `aidocs/`, not under `.claude/skills/`

A `.claude/skills/<dir>/` should hold only files that are part of a runtime skill
closure — the `SKILL.md` plus the procedures referenced from it. Authoring/
reference docs (design specs, pattern catalogues, canonical references consulted
only by humans or agents reading CLAUDE.md, never reached from a `SKILL.md`
closure) belong in `aidocs/<name>.md`. Mixing authoring-only docs into a skill
dir blurs the boundary and risks the dep-walker treating them as runtime
procedures. Default any new convention/pattern/audit doc to `aidocs/`; put a doc
under `.claude/skills/<dir>/` only if a `SKILL.md` body actually references it and
it is walked as part of the closure. (This very file is an example.)

## Execution-profile keys vs. guard variables — pick the right lever

- **Profile keys** (e.g., `qa_mode: ask|never`, `post_plan_action`) let users
  opt in/out of a procedure. Use them when a step feels overreaching.
- **Guard variables** (e.g., `feedback_collected`) are set-once-consume-once
  flags that prevent DOUBLE execution when the same procedure can be invoked
  twice via different control-flow paths. They do NOT force a single execution
  and can't be used to "remind agents to fire a prompt."

Rule of thumb: if the concern is "agents might forget to fire X", restructure
control flow (extract X to its own file, reference explicitly from SKILL.md,
make it a numbered step) and add a profile key for opt-out. If the concern is
"X might fire twice via re-entry", add a guard variable to the SKILL.md
context-variables table and check it at procedure entry.

## Context-variable pattern over template substitution engines

When templates need per-instance values like `CREW_ID` / `AGENT_NAME` (or
analogous variables), do NOT introduce a template-substitution engine that
interpolates the values at template-write time (e.g., a sed/envsubst pass added
to a helper). Instead, follow the "context-variable" pattern already used by
`task-workflow`: declare the variables once in a known file the agent reads
(e.g., `_instructions.md`, or a shared `_context_variables.md` include),
reference them as `${VARNAME}` placeholders throughout the template, and let
the agent substitute them at read time.

Agents bind variables from working memory rather than from text mangled at
write time. Adding a new substitution engine duplicates the binding mechanism,
introduces a second code path that can drift, and creates a fragile
transformation step in the script pipeline.

When a template needs per-instance values:
- First, check whether the agent already has the values available via a known
  context source (e.g., its `_instructions.md` written by an existing helper).
  If so, just reference the variables in the template and tell the agent where
  the literal values live.
- If a shared declaration is needed across multiple templates, add a small
  include file (e.g., `_context_variables.md`) and inline it via the existing
  `<!-- include: ... -->` mechanism — do NOT add a new substitution pipeline.
- Reserve write-time variable interpolation for cases where the agent genuinely
  cannot read the literal values from any context file (rare).

## SKILL.md files are re-read during execution — never overwrite an in-use one

Skill definitions on disk (`.claude/skills/<name>/SKILL.md`,
`.agents/skills/<name>/SKILL.md`, `.opencode/skills/<name>/SKILL.md`) are read MULTIPLE times by the agent during
a skill's execution, not just once at slash-command expansion. Any design that
mutates an in-use `SKILL.md` mid-session produces torn reads and inconsistent
behavior.

How to apply:
- Use per-profile subdirectories (each with its own stable `SKILL.md`) so
  different (skill, profile) combinations live in different files. For dynamic
  profile-driven content, render ONCE atomically (mv from tempfile) into a
  per-profile path, then dispatch via a profile-suffixed slash command (e.g.
  `/aitask-pick-fast`). The committed no-suffix `/aitask-pick` becomes a thin
  stub that resolves the active profile and dispatches.
- Skills must also be invokable from INSIDE a live agent session (typing
  `/aitask-pick 42` in Claude), where no external wrapper can intercept.
  Stub-dispatch from the skill itself is the canonical solution: the stub runs
  `aitask_skill_render.sh …` (bash), then invokes `/skill-<profile>`.
- Atomic mv from tempfile is essential for any render that lands in a skill
  discovery path.

**Manual refactors of an in-use skill/script follow the same rule.** When you
edit a skill, slash command, or critical shell script that is part of the
running agent's current call stack — or is invoked frequently across workflows
(board, monitor, brainstorm, fold, pick) — do NOT overwrite the live files in
place. A bug introduced mid-edit leaves the user mid-workflow with no working
command and no graceful recovery. Stage the new implementation under a parallel
name (convention: append `n`, e.g. `aitask-pickn` for `aitask-pick`), verify it
fully (renders, tests, a live dispatch from a fresh session), then in ONE final
commit delete the originals, `mv` the staged files in, and string-replace
`<name>n` → `<name>`. The original stays functional throughout. Low-traffic
skills with no in-session dependency may be replaced directly.

**A staging copy is short-lived — swap it in or delete it, in the same effort.**
The `n` fork is a scaffold, not a place to park an idea. Nothing renders it in
CI against the live profile set, nothing dispatches to it, and every framework
change that touches the real skill silently passes it by, so it rots invisibly.
The pickn / task-workflown sandbox (t928) is the worked example: t635_14 removed
the `profile.risk_evaluation` profile key that the fork's 8 render conditions
were keyed on, so for months the fork rendered *no* risk machinery under any
profile; its own regression test failed 7 asserts the whole time with nobody
looking; and an unrelated task (t635_33) had to copy a file into the fork purely
to keep its file-parity assertion green. It was retired in t635_36 having
shipped three of its four hypotheses through the normal path instead.

**Retiring a staged (or any) skill means pruning installed projects, not just
deleting the source.** `install_skills()` in `install.sh` and
`setup_codex()` / `setup_opencode()` in `aitask_setup.sh` install wrappers with
additive `mkdir -p` + `cp` loops; none of them removes a destination that
disappeared upstream, and `ait upgrade` just re-runs `install.sh`. A source-only
deletion therefore leaves every upgraded project with a discoverable slash
command whose authoring template is gone. Add the retired surfaces to
`.aitask-scripts/retired_skills_manifest.txt`; `aitask_prune_retired_skills.sh`
(wired into both install paths) removes them — but only where the on-disk
content hashes to a version the framework actually shipped at that exact path,
so a user's own customization there is preserved and reported rather than
deleted.

## Use recognizable name-suffix conventions for generated artifact dirs

When a feature generates rendered artifact directories alongside authoring ones
(e.g., per-profile rendered SKILL.md variants), encode "generated" into the
directory NAME with a single recognizable suffix/prefix marker so the
`.gitignore` is one glob per agent root.

Convention for aitasks framework rendered SKILL.md dirs: **trailing hyphen**
(e.g., `aitask-pick-fast-/`); gitignore is `.claude/skills/*-/` (and same for
`.agents/skills/`, `.opencode/skills/`).

Per-variant globs (`*-fast/`, `*-default/`, …) require maintenance every time
a new variant lands; the suffix convention does not. Authoring dir names must
NOT end with the marker — verify at design time.

The `-/` marker also bounds the **install distribution**: rendered `*-/` variant
dirs are conceptually autogenerated regardless of git-tracked state, so
install/packaging globs select only the source-of-truth stub skills with the
narrow `aitask-*/` pattern — never `*/`. Most variants are gitignored and
re-rendered per machine by `aitask_skill_render.sh`; a small committed set
(e.g. `task-workflow-remote-`) exists only so minijinja-less remote/web
environments can execute it in place, and is still excluded from the local
install. When writing or reviewing a glob that means "all installable skills",
narrow to `aitask-*/` and skip `*-/`. Note that `aitask-*/` alone is **not**
enough: it still matches the committed rendered variants
(`aitask-pickrem-remote-/`, `aitask-pickweb-remote-/`), so
`git ls-files '.opencode/skills/aitask-*/SKILL.md'` counts 30 where there are 28
wrappers. Excluding trailing-hyphen names is what separates stubs from artifacts
(`_is_rendered_variant` in `.aitask-scripts/aitask_audit_wrappers.sh`).

**Never derive "which skills must have a wrapper?" from a wrapper tree itself.**
A count read from the tree under test falls by one when a wrapper is missing, so
both sides of the comparison agree and the omission is invisible — that is how
`.opencode/skills/aitask-trail/SKILL.md` stayed missing from t1210_3 until t1317
(t1325). The ground truth is **cross-tree parity**: the three ported trees
(`.agents/skills`, `.opencode/skills`, `.opencode/commands`) are authored
independently, so they must carry identical membership. Enforced by
`./.aitask-scripts/aitask_audit_wrappers.sh parity`, which
`aitask_skill_verify.sh` runs on every invocation and `tests/test_opencode_setup.sh`
asserts as its Test 0. A count derived from `.opencode/skills/` remains valid for
its one real job — checking that packaging/staging preserved what it was handed —
and `tests/test_opencode_setup.sh` Tests 1-2 use it only for that.

## Profile-aware skills require a stub + `.md.j2` pair

An entry-point skill that needs to vary by execution profile MUST be authored
as two files in `.claude/skills/<skill>/`:

1. `SKILL.md` — the committed, profile-agnostic **stub** (per
   `aidocs/framework/stub-skill-pattern.md` §3b). Resolves the active profile, calls
   `aitask_skill_render.sh`, and Read-and-follows the per-profile rendered variant.
2. `SKILL.md.j2` — the **authoring template** rendered by minijinja against the
   active profile YAML. May reference other `.md` procedures (full-path,
   sibling, or skill-relative — see `aidocs/framework/stub-skill-pattern.md` §3i); the
   dep-walker recursively renders every reachable `.md` into the per-profile
   sibling tree, with cross-references rewritten to point at the rendered
   copies.

Profile-agnostic skills that do not vary by profile keep a single `SKILL.md`
and skip the `.j2` template entirely.

A single `SKILL.md` cannot carry profile-conditional content because the agent
re-reads it during execution; mutating it mid-session would produce torn reads
(see "SKILL.md files are re-read during execution" above). The stub +
render-on-invocation model materialises a stable per-(skill, profile) snapshot
once per invocation, then the agent reads that frozen file.

When converting a skill to be profile-aware, author the `.md.j2` template
first, then drop the canonical stub from `aidocs/framework/stub-skill-pattern.md` §3b at
the existing `SKILL.md` path. The sibling stubs (Codex `SKILL.md` per §3b; the
OpenCode command MD and OpenCode skill-dir stub per §3d) follow the same pattern. Run
`./.aitask-scripts/aitask_skill_verify.sh` to confirm all 4 stub surfaces
render cleanly and the closure walk-check passes.

**Drop the no-profile fallback — do not guard it.** The renderer guarantees a
non-empty profile binding on every render
(`render_skill(template_path, profile, agent_name)` in
`.aitask-scripts/lib/skill_template.py` always receives a profile dict). When
converting a skill to be profile-aware, delete the legacy profile-resolution
steps (a former Step 0/0a, task-workflow's Step 3b, etc.) from the `.md.j2` /
`.md` body **outright** — do NOT wrap them in `{% if not profile %}…{% endif %}`
"for documentation" or a what-if-no-profile path. A guard that always evaluates
false is dead code that muddies the template; the record of *why* a step no
longer exists belongs here in `aidocs/`, not in the template body.

### Invoking a profile-aware skill

The stub resolves the active profile (default OR `--profile <name>` override on
`ARGUMENTS`), runs `./.aitask-scripts/aitask_skill_render.sh`, then
Read-and-follows the rendered variant. Two invocation paths:

- From inside an agent session: `/aitask-pick --profile fast 42`.
- From the shell: `ait skillrun pick --profile fast 42` (honors
  `--profile-override <yaml|->` for ad-hoc YAML merges, `--dry-run` to preview
  the launch command).

Rendered files are autogenerated; never edit them by hand. The argument
forwarding contract for `ait skillrun` and Python TUIs is in
`aidocs/framework/stub-skill-pattern.md` §3h.

## Before porting skill-wording fixes: check stub vs. full copy

Skill changes land in the Claude Code version first, and follow-up tasks often
say "port the wording corrections into the Codex / OpenCode mirror copies."
Before making any edit, verify whether those targets are **full copies** or
**thin delegating stubs** — for a plain, non-templated skill they are stubs, so
the port is a no-op.

A plain (non-`.j2`) skill keeps its single canonical body at
`.claude/skills/<skill>/SKILL.md`. The Codex (`.agents/skills/<skill>/SKILL.md`),
OpenCode skill (`.opencode/skills/<skill>/SKILL.md`), and OpenCode command
(`.opencode/commands/<skill>.md`) surfaces are ~10–20 line stubs that point at
the canonical Claude file (the command just `@`-includes it). They carry none of
the workflow wording, so a Claude-side fix propagates transitively — there is
nothing to port. Only profile-aware / `.j2`-templated skills have real per-agent
rendered variants, and those are rendered from the same Claude template, so
they need no port either: re-render them (the tracked `remote` prerenders
included) rather than editing a rendered file.

How to check: read the three target files and
`grep -rn "<phrase unique to the fix>"` repo-wide. If the only match is the
canonical Claude file and the targets are stubs, surface the stale premise
rather than fabricating edits.

## Jinja comment conventions for profile-aware templates

Profile-aware `.md` / `.md.j2` templates accumulate nested `{% if/elif/else/endif %}`
blocks fast. Without annotations the file becomes hard to scan: `{% else %}`
gives no hint about which branch it covers, and `{% endif %}` does not name
the `{% if %}` it closes. When wrapping any profile check, mark the conditional
with three companion comments that share a short `<label>`:

1. **Separator before `{% if %}`** — placed on the **same line** as the
   `{% if %}` tag, plain `{# ... #}`. Keeping it on the same line is the only
   way to add the visual ruler without changing rendered bytes. Minijinja in
   this repo runs without `trim_blocks`/`lstrip_blocks` (see
   `.aitask-scripts/lib/skill_template.py:62-68`), so a comment on its own
   line would add a blank line to every rendered output. Whitespace-stripping
   markers (`{#- ... -#}`) over-strip — they consume the existing blank line
   before `{% if %}`.

2. **Inline comment on `{% elif %}` / `{% else %}`** — same line as the tag,
   plain `{# ... #}`. The comment states *what triggers this branch*.

3. **Inline comment on `{% endif %}`** — same line as the tag, plain
   `{# ... #}`, repeating the `<label>` so the close pairs visually with the
   separator.

The shared `---------- <label> ----------` ruler gives a uniform visual marker
across the file. `grep -nE '^\{# -+' <file>` enumerates every wrapped region
in one shot. `<label>` is typically the profile key under test
(`default_email`, `create_worktree`, `plan_preference`, …); nested blocks get
their own labels (often the inner key plus a value qualifier).

**Full nested example:**

```jinja
{# ---------- default_email ---------- #}{% if profile.default_email is defined %}
  {# ---------- default_email value ---------- #}{% if profile.default_email == "userconfig" %}
  Use the userconfig email …
  {% elif profile.default_email == "first" %}{# default_email: literal "first" #}
  Read emails.txt …
  {% else %}{# default_email: literal email address #}
  Use `{{ profile.default_email }}` directly.
  {% endif %}{# ---------- end default_email value ---------- #}
{% else %}{# default_email: key absent from profile #}
  **Profile check:** If the active profile has `default_email` set …
{% endif %}{# ---------- end default_email ---------- #}
```

**Render-neutrality requirement.** The convention is engineered so that adding
these comments to an already-wrapped template produces zero rendered-byte
change. After adding/editing comments, re-render against every committed
profile and diff against the matching golden under `tests/golden/procs/<scope>/`
— the diff must be empty before committing. A non-empty diff means a separator
was placed on its own line (adds a blank), used `{#- -#}` stripping (drops a
blank), or that whitespace control on a tag itself changed.

This convention applies to any `.md` / `.md.j2` file rendered by
`skill_template.py`, including shared procedure files under
`.claude/skills/task-workflow/`.

## Jinja templating in skills

Skill templates do more than profile-conditionals. As template authoring
matures the framework actively expands its use of Jinja constructs to
deduplicate branch text. This section covers the constructs available
and where each belongs.

### Macros — in-file vs. shared

Reach for a `{% macro %}` whenever the same block of text is repeated
with a small set of varying inputs (indent, summary, question, etc.).
Two placements:

- **In-file `{% macro %}`** — duplicated block lives entirely within one
  `.j2` template. Define the macro **immediately before its first
  call-site**, not at the top of the file. Co-location keeps the
  abstraction readable; the reader hits the macro definition right
  before they hit a `{{ macro(...) }}` call. minijinja allows macros
  anywhere before their first use (forward references fail).

  Canonical example: `confirm_task_selection(indent, summary)` in
  `.claude/skills/aitask-pick/SKILL.md.j2`. Both parent-task and
  child-task confirmation blocks invoke it with their differing indent
  depth and summary string.

- **Shared macro via `{% from "X" import Y %}`** — same block duplicated
  across multiple skills. The macro lives under
  `.aitask-scripts/skill_templates/_<topic>.j2` (leading underscore
  marks it as a fragment, not a runtime procedure). Each calling
  `SKILL.md.j2` does `{% from "_<topic>.j2" import <macro_name> %}`
  followed by `{{ <macro_name>(...) }}` at the call-site.

  Canonical example: `auto_continue_block(...)` in
  `.aitask-scripts/skill_templates/_auto_continue_block.j2`, consumed
  by `aitask-explore`, `aitask-fold`, `aitask-pr-import`, and
  `aitask-revert` to dedup their post-task-creation decision-point
  block.

The dep-walker in `skill_template.py` tracks `{% include %}`,
`{% from %}`, and `{% import %}` directives for staleness — touching a
fragment correctly invalidates every consumer's rendered output on the
next `aitask_skill_render.sh` run.

### When to use what

| Lever | Use when | Avoid when |
|-------|----------|------------|
| In-file `{% macro %}` | The duplication is wholly within one template. | Same block is duplicated across multiple skills (use shared macro). |
| Shared `{% from %}` + macro | Same block is duplicated across multiple skills. | A genuinely long procedure with 0–2 well-named parameters (use procedure-markdown). |
| `{% include %}` of a shared fragment | The fragment is a self-contained text block with no per-call parameters, OR per-call variables can be bound by the caller via `{% set %}` immediately before the include. | The caller needs to pass per-call parameters cleanly (macro is more idiomatic). |
| Procedure-markdown extraction (e.g. `.claude/skills/task-workflow/<X>.md`) | The "procedure" is long (multi-section), has 0–2 well-named parameters, and is invoked at agent-runtime (not Jinja-render-time). Canonical example: `satisfaction-feedback.md`. | The block is short and parameter-heavy (the procedure-reference + runtime substitution becomes more verbose than just inlining the block). |

### The shared-fragment directory

`.aitask-scripts/skill_templates/` is the canonical home for
Jinja fragments shared across skills (macros, includes). The directory
also serves the brainstorm-crew bash pipeline — see
`.aitask-scripts/skill_templates/README.md` for the dual-pipeline rules
and naming conventions. Fragment filenames lead with an underscore
(`_auto_continue_block.j2`, `_planning_plan_contract.md`) to mark them as
"not-a-skill, not-a-procedure" — just a reusable text fragment.

### Whitespace-control flags

Tags can prefix `{%-` / `{{-` to strip preceding whitespace (including
newlines) up to the next non-whitespace character, or suffix `-%}` /
`-}}` to strip the same trailing whitespace. Use these to keep macro
definitions and conditional blocks from leaking blank lines into the
rendered output.

The render-neutrality rule from the **Jinja comment conventions** section
above applies here too: changing a flag should produce zero golden diff
unless the change is intentional. When tuning a new macro's output,
**the golden diff is the authoritative check** — predict, render, diff,
adjust. minijinja's exact stripping behaviour matters more than what
"feels right"; iterate on the goldens until they match.

### minijinja caveats

minijinja is NOT 100% Jinja2-compatible. The constructs the framework
relies on are:

```
{{ var }}              {{- var -}}
{% if %} / {% elif %} / {% else %} / {% endif %}
{% for %} / {% endfor %}
{% set %}
{% include "X" %}
{% from "X" import Y [as Z] %}
{% import "X" as lib %}
{% macro foo(arg, kwarg="default") %} ... {% endmacro %}
{% raw %} ... {% endraw %}
{# comment #}              {#- comment -#}
```

A template that must show a literal `{{` or `{%` (for example a skill that
documents Jinja syntax) wraps it in `{% raw %} … {% endraw %}`, so the renderer
emits it instead of evaluating it.

Out of scope: `{% extends %}` and `{% block %}` (template inheritance
with arbitrary Python is intentionally excluded — see the renderer's
module docstring at `.aitask-scripts/lib/skill_template.py:8-11`),
the broader Jinja2 filter library (minijinja's set is smaller), and
the `do` extension.

### How to read a profile-aware template

Predicting rendered output of a templated `SKILL.md.j2` without running
the renderer is a load-bearing skill — coding agents editing skills need
to reason about behaviour from source alone. Two reading habits:

1. **Scan top to bottom, branching at each `{% if %}` separator.**
   The `{# ---------- <key> ---------- #}` comment convention pins each
   conditional to a profile key. Imagine which arm fires for the
   `default`, `fast`, and `remote` profiles by consulting
   `aitasks/metadata/profiles/<name>.yaml`. Keys absent from a profile
   YAML evaluate as `is defined`→false, exercising the `{% else %}` arm.

2. **For macros, substitute the call-site arguments mentally.**
   When you encounter `{{ macro_name(arg1, arg2=...) }}`, jump to the
   macro definition (in-file for `{% macro %}`, in the shared fragment
   for `{% from "X" import %}` cases), mentally substitute the arguments
   into the macro body, then continue scanning. Default arguments live
   in the macro signature.

When in doubt, render with the test driver and diff against the golden
— but build the mental model first. The golden tells you what the
output IS; the template tells you why.

## Regenerate goldens after any `.md.j2` or closure edit

When you edit a `.md.j2` template OR any `.md` file in its render closure
(procedure files under `.claude/skills/task-workflow/`, sibling procedures,
includes, etc.), regenerate the affected goldens and commit them in the same
change. Skipping this step causes `tests/test_skill_render_*.sh` Test 1
(`assert_eq` against the committed golden) to fail on the next run; the
failure surfaces in CI / locally, but the template edit ships with stale
goldens until someone notices.

**The diff is the audit signal — review it, don't rubber-stamp it.** Goldens
exist precisely so the template engine cannot silently shift rendered output
(whitespace, comment placement, conditional bodies, reference-rewrite
regressions). The intended diff for a template edit should match what you
changed; an unrelated diff means a regression (canonical memory:
`feedback_golden_file_tests_for_template_engines`).

**Regenerate command** (3 profiles, `claude` render per entry-point skill):

```bash
PYTHON="$(source .aitask-scripts/lib/python_resolve.sh && require_ait_python)"
TEMPLATE=".claude/skills/<skill>/SKILL.md.j2"
PROFILES_DIR="aitasks/metadata/profiles"
GOLDEN_DIR="tests/golden/skills/<skill>"

for profile in default fast remote; do
  "$PYTHON" .aitask-scripts/lib/skill_template.py \
    "$TEMPLATE" "$PROFILES_DIR/$profile.yaml" claude \
    > "$GOLDEN_DIR/SKILL-${profile}-claude.md"
done
```

**Golden dimensionality.** Entry-point goldens are `claude`-only: the basic
stdout render applies no per-agent reference rewrites (those are a
walk-write property, covered by Test 4), so a `codex`/`opencode`
golden would be a byte-for-byte copy of the `claude` one. Per-agent goldens
are kept *only* for a skill whose template references `{% if agent %}` (a
gate that makes the render actually diverge per agent). When introducing
such a gate, regenerate goldens for all 3 agents in the same commit; the
per-skill **Test 1b** (agent-invariance check) will fail and remind you.

For procedure goldens under `tests/golden/procs/<scope>/` (e.g.
`task-workflow/`), the render target is the procedure `.md` file and the
agent dimension is flattened — see the loop in
`tests/test_skill_render_task_workflow.sh` for the canonical pattern. A
procedure that is also **profile-invariant** (its profile conditional is
activated by no committed profile) keeps a single canonical
`<stem>-default.md` golden plus a byte-equality invariance assertion across
the other profile renders, rather than one golden per profile.

**Enforcement.** `tests/test_skill_render_*.sh` (per entry-point skill) and
`tests/test_skill_render_task_workflow.sh` run Test 1 with `assert_eq` on
every golden. Run the relevant test after regenerating to confirm all green
before committing.

**Commit rule.** Goldens and the template edit land in the **same commit**.
A separate "regenerate goldens" follow-up commit hides intent — the reviewer
cannot tell whether the diff is the deliberate consequence of the template
edit without rediffing against the prior commit's template.

The narrower Jinja-comment render-neutrality rule above is a special case of
this rule: there the diff MUST be empty; here the diff is whatever the
template edit produced and MUST be reviewed.

## Never instruct a bare `./ait git commit`

A procedure that tells an agent to run `./ait git commit` with no pathspec has
the same defect as a script that does — the agent obeys it
literally. `./ait git` is `task_git` in a subprocess, so the commit takes the
**entire** `.aitask-data` index, which every session on the machine shares:
whatever a concurrent session has staged at that instant lands in a commit whose
message names unrelated work.

**Write the commit as** `./.aitask-scripts/aitask_task_commit.sh -m "<msg>"
<paths>`. It replaces the `add` + `commit` pair — do not keep the `add`, which
stages what *you* name but does not bound what the commit takes, and which
clobbers the index entry another session staged for a **tracked** path. Its full
output/exit contract lives once in `.claude/skills/ait-git/SKILL.md`; reference
it rather than restating it, and say at each call site which paths are
**required** and which are **optional** — a `SKIPPED:unknown:<path>` line can
precede a successful `COMMITTED:` at exit 0.

The `-- <path>` pathspec form is the cure only where teaching `./ait git` is
itself the subject (`ait-git/SKILL.md`, `CLAUDE.md` and its mirrors) — those
must still demonstrate the command, so they demonstrate it scoped.

`tests/test_no_unscoped_task_commit.sh` enforces this over the skill and doc
trees alongside its two shell seams. Its markdown scan reads fenced blocks *and*
inline backtick spans, and exempts a span whose whole content is the bare
command name (the command as a noun, in prose) — so a doc may quote the bad
shape in order to forbid it. Its detection scope, and what it does not see, are
documented in that file's header.

## Never instruct a bare `git commit` on `main`

The same defect, one branch over. `main` is shared by every session in this
checkout exactly as `.aitask-data` is, so a procedure that tells an agent to run
`git add <paths>` and then a bare `git commit` commits the **entire** main-branch
index — whatever a concurrent session has staged at that instant lands in a
commit whose message names unrelated work. `aitask_task_commit.sh` is not the
cure here: it refuses anything outside `aitasks/`/`aiplans/`. Name the paths:

```bash
git add -- <paths git does not track yet>      # omit entirely if all are tracked
git commit -m "<type>: <subject> (t<id>)" -- <paths>
git show --stat <sha>       # <sha> from the commit's "[<branch> <sha>]" line
```

- **Drop the `add` for tracked paths.** `git commit -- <paths>` is a partial
  commit: it takes those paths' worktree content and ignores the index, so a
  tracked path needs no staging. An `add` of one then buys nothing and costs
  something: it replaces the index entry a concurrent session staged for that
  same path at once, so if your commit then fails, their staged version is gone
  and nothing was committed — with no `add`, a failed commit leaves it alone. (A
  *successful* commit sets that entry to what it committed either way; that is
  the same-file limitation below, not something the `add` changes.) Keep the
  `add` only for a path
  git does not track yet, which a pathspec cannot otherwise name. Where a site's
  file set is computed and can mix new and tracked paths, filter it with
  `git ls-files --error-unmatch -- "$f"`, the tracked-path test
  `ait_commit_paths_staging_untracked` uses.
- **A pathspec that can expand to nothing needs a real `if` around the commit.**
  `git commit -m x --` with an empty pathspec commits the whole index — the shell
  layer guards it twice (`task_git_commit_scoped` and
  `ait_commit_paths_staging_untracked` each open with `(( $# )) || return 2`).
  Where the list is produced at run time, bind it to an array and put the commit
  inside the non-empty branch. Do **not** short-circuit it with
  `|| { …; return 0; }`: an instruction is pasted at a prompt, where `return`
  outside a function is an error — bash prints it and carries on to the commit.
- **A heredoc message goes in on stdin.** Write `git commit -F - -- <paths> <<'EOF'`,
  not a `-m "$(cat <<'EOF' …)"` substitution with the pathspec after it: that
  form puts the pathspec on the heredoc's closing line, where neither a reader
  nor the guard sees it beside the command.
- **Verify the commit you made, by hash.** `git show --stat HEAD` can describe
  another session's commit if one lands between yours and the show; read the
  short SHA from the `[<branch> <sha>] <subject>` line the commit prints.
- **An exception is declared, line by line.** A merge commit cannot take a
  pathspec (`fatal: cannot do a partial commit during a merge`), and an isolated
  single-session sandbox has no concurrent writer to protect. Put an
  `unscoped-commit-ok` HTML comment carrying the reason on the line before such a
  command — `<!-- unscoped-commit-ok: <reason> -->`. It exempts the next command
  only, the reason is required (and may not contain `>`), and the guard prints
  every one it honours. The bar is a commit that genuinely cannot name its paths,
  not one that is inconvenient to.

**What this does not buy.** A pathspec stops *unrelated* paths riding along; it
cannot help when two sessions edit the **same** file, because `commit -- <path>`
takes that path's worktree content — the other session's in-progress edit is
committed under your message just the same. Concurrent work on one file needs a
worktree or coordination, not a pathspec. Three further gaps are known and left
open: an agent-substituted placeholder pathspec that expands to nothing; a later
edit restoring `git add` of a tracked path beside a correct scoped commit; and,
after a *failed* commit, the untracked paths you staged stay staged, where
another session's bare commit can collect them. `ait_commit_paths_staging_untracked`
unstages them on failure; this rule deliberately adds no main-branch helper to do
the same.

`tests/test_no_unscoped_task_commit.sh` enforces the commit half over the same
skill and doc trees as the task-data rule. It does not see staging, an empty
expansion, or an unformatted `git commit` with no option after it; its header
states the boundary.

## Do not route skill invocation through `claude -p "<inlined prompt>"`

`claude -p` is billed at a higher per-token rate than slash-command invocations
against an existing session. Inlining a rendered SKILL.md (often 200–400 lines)
into the prompt every invocation multiplies that cost. The wrapper's job is to
render → atomically place the rendered file at the agent's discovery path →
exec the agent with the natural slash command (`claude '/skill-name <args>'` or
invocation inside an existing session). Never pipe rendered SKILL.md content
via `-p`.

The constraint applies to all three agents (Claude, Codex, OpenCode);
the rate-difference rationale is documented specifically for Claude.

## Post-implementation follow-up offers: cross-step state lives in the plan file

When a Step 8X-style follow-up procedure (8b upstream-defect, 8c manual-
verification, future siblings) needs cross-step state — e.g., "did diagnosis
surface an upstream defect?" — record it in a dedicated bullet of the plan
file's `## Final Implementation Notes` section, and have the follow-up
procedure read from that subsection.

Use `None` (verbatim) as the positive-assertion sentinel when nothing was
found. Do NOT add new entries to SKILL.md's "Context Requirements" table for
this kind of state. Plan-file persistence survives context resumes, stays
auditable in archived plans, and keeps the recorded finding visible even if
the user declines the follow-up offer.

## Mark workflow-defined AskUserQuestion prompts as NON-SKIPPABLE

When you add an AskUserQuestion to a SKILL.md or referenced procedure file
(`task-workflow/*.md`) whose purpose is (a) recording load-bearing data (e.g.
verified-model scores), (b) gating workflow progression (e.g. merge approval,
plan approval), or (c) surfacing a user-owned decision (e.g. create vs. skip
a follow-up task), prefix it with a `⚠️ NON-SKIPPABLE` banner that mirrors
Step 8's wording in `task-workflow/SKILL.md`.

The banner MUST explicitly enumerate what does NOT cover the prompt —
execution profiles (unless a specific key is named), auto mode / 'work without
stopping' system-injected directives, and generic user instructions to 'be
brief' or 'don't ask'. The banner MUST also enumerate the only valid opt-outs:
site-specific profile keys (or `currently: none`) and explicit user
pre-decision in chat.

Without the explicit banner, a system-injected "work without stopping"
directive can be over-applied and silently skip workflow gates, losing
follow-up tasks and verified-model ratings.

When adding a new AskUserQuestion to a workflow procedure, classify it as
either (i) a clarifying question (no banner needed; existing auto-mode/profile
shortcuts may legitimately bypass it) or (ii) a workflow gate / data-recording
prompt (banner required). When in doubt, default to (ii). Existing banners
live at `task-workflow/SKILL.md` Step 8, Step 9 merge-approval; and at the top
of `task-workflow/upstream-followup.md`, `manual-verification-followup.md`,
`satisfaction-feedback.md`.

## AskUserQuestion visibility rule: decision content lives in the widget payload

Any content the user needs in order to answer an `AskUserQuestion` MUST be
inside the widget payload — the `question` text, option labels, or option
descriptions. Do not rely on assistant prose emitted in the same turn as the
tool call: some model/client combinations route pre-tool prose into a
non-rendered narration channel, making it invisible to the user (observed with
Claude Code + Fable 5, t1150 — the model emitted the summary as a
thinking-family `narration` block and no `text` block at all, so three
consecutive "summary then question" attempts showed only the bare widget).

Concretely, when a skill step reads "present a summary of X, then use
`AskUserQuestion`":

- Put the summary (condensed to a few bullet lines if long) at the start of
  the `question` text, before the actual question sentence.
- Keep the preceding prose presentation if useful — but treat it as
  best-effort duplication, never as the sole carrier of decision-critical
  information.
- Turn-final plain text (a response that ends the turn with no tool call)
  renders reliably, but a skill flow cannot end its turn mid-procedure, so it
  is not a substitute at question sites.

The first hardened site is `aitask-explore` Step 2/Step 3 (see the
"Visibility rule" note in its `SKILL.md.j2`). Apply the same pattern when
authoring any new summary-before-question step.
