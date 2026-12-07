"""skill_template - Render skill .j2 templates via minijinja.

t777_22 extension: dep-walker for uniform recursive rendering. Every referenced
.md file in a rendered skill is itself rendered through minijinja into a
per-profile sibling location, with cross-references rewritten to point at the
rendered tree. Identity-transform when a source has no Jinja markers.

NOTE: minijinja is NOT 100% Jinja2-compatible. Stick to:
  {{ var }}, {% if %}/{% else %}/{% endif %}, {% include %},
  {% raw %}/{% endraw %}.
No {% extends %} with arbitrary Python, smaller filter set, no `do` extension.

Usage (library):
    from skill_template import render_skill, walk_closure
    text = render_skill(Path("aitask-pick/SKILL.md.j2"), profile_dict, "claude")

Usage (CLI):
    # Single-file render to stdout (legacy)
    python skill_template.py <template> <profile.yaml> <agent>

    # Walk dep closure + write to disk under <repo_root>
    python skill_template.py walk-write <entry> <profile.yaml> <agent> <repo_root> [--force]

    # Walk dep closure to validate (no disk writes)
    python skill_template.py walk-check <entry> <profile.yaml> <agent> <repo_root>
"""
from __future__ import annotations

import os
import re
import sys
from collections import deque
from pathlib import Path
from typing import Any

# t777_22: full-path refs <root>/skills/<dir>/<file>.md across all agent roots.
FULL_PATH_REF_RE = re.compile(
    r'(?P<root>\.claude|\.agents|\.opencode)/skills/'
    r'(?P<dir>[A-Za-z0-9._-]+)/'
    r'(?P<file>[A-Za-z0-9._-]+\.md)\b'
)
# Short refs: sibling (Y.md) or skill-relative (X/Y.md). Anchored on
# non-path-char boundaries to avoid splitting longer paths or word fragments.
SHORT_REF_RE = re.compile(
    r'(?<![A-Za-z0-9._/-])'
    r'(?P<inner>(?:[A-Za-z0-9._-]+/)?[A-Za-z0-9._-]+\.md)'
    r'(?![A-Za-z0-9./-])'
)

AGENT_ROOTS = {
    "claude":   ".claude/skills",
    "codex":    ".agents/skills",
    "opencode": ".opencode/skills",
}
# Agents whose physical skills root is shared with another agent. Shared
# roots get an additional -<agent>- segment in rendered dir names so two
# agents writing into the same root do not collide (t834). Mirror of
# agent_shared_skills_root() in lib/agent_skills_paths.sh.
AGENT_SHARED_SKILLS_ROOT = {
    "claude":   False,
    "codex":    True,
    "opencode": False,
}
SOURCE_AGENT_ROOT = ".claude/skills"  # Claude is source of truth (t777_1).

# Per-agent tool-mapping pointer that every rendered SKILL.md (entry point and
# closure skill alike) carries right after its frontmatter (t2297). A rendered
# variant is itself an invocable skill (Codex lists `.agents/skills/*/SKILL.md`),
# so entering it directly bypasses the stub; the pointer makes every entry path
# load the same mapping. The
# paragraph lives in ONE fragment under .aitask-scripts/skill_templates/, which
# the Codex stub generator (aitask_audit_wrappers.sh) and the setup/upgrade
# refresh fallback (aitask_setup.sh refresh_codex_rendered_entries) read too.
# Injected by walk_closure() only: render_skill() stays agent-invariant, which
# the goldens and the per-skill Test 1b agent-invariance checks rely on.
AGENT_ENTRY_PREREQ_FRAGMENTS = {
    "codex": "_codex_entry_prereq.md",
}


def entry_prereq_fragment_path(agent: str, repo_root: Path) -> Path | None:
    """Path of the agent's entry-prereq fragment, or None for agents without one."""
    name = AGENT_ENTRY_PREREQ_FRAGMENTS.get(agent)
    if name is None:
        return None
    return repo_root / ".aitask-scripts" / "skill_templates" / name


def inject_entry_prereq(text: str, prereq: str) -> str:
    """Insert `prereq` as its own paragraph right after the leading YAML
    frontmatter (or at the top when there is none). Idempotent: text that
    already carries the paragraph is returned unchanged."""
    para = prereq.strip("\n")
    if not para or para in text:
        return text
    if text.startswith("---\n"):
        close = text.find("\n---\n", 3)
        if close != -1:
            head_end = close + len("\n---\n")
            rest = text[head_end:]
            if not rest.startswith("\n"):
                rest = "\n" + rest
            return text[:head_end] + "\n" + para + "\n" + rest
    return para + "\n\n" + text


def _render_dir_name(skill: str, profile_name: str, agent: str) -> str:
    """Return the rendered-dir basename for a (skill, profile, agent) triple.
    Shared-root agents get an extra `-<agent>-` segment so they do not
    collide with other agents writing into the same physical root."""
    if AGENT_SHARED_SKILLS_ROOT.get(agent, False):
        return f"{skill}-{profile_name}-{agent}-"
    return f"{skill}-{profile_name}-"


# Cross-pipeline include bridge (t818): shared markdown fragments live in
# .aitask-scripts/skill_templates/ and are consumed by both the bash crew
# template resolver (resolve_template_includes in agentcrew_utils.sh) and
# this minijinja renderer via {% include %}.
def _find_repo_root(start: Path) -> Path | None:
    for p in [start, *start.parents]:
        if (p / ".aitask-scripts").is_dir():
            return p
    return None


def _include_search_dirs(template_path: Path) -> list[Path]:
    """Return the ordered list of dirs minijinja's loader should search for
    {% include %} targets. Mirrors the dep-walker's resolution for
    {% include %} staleness tracking."""
    dirs = [template_path.parent, template_path.parent.parent]
    root = _find_repo_root(template_path)
    if root is not None:
        st = root / ".aitask-scripts" / "skill_templates"
        if st.is_dir():
            dirs.append(st)
    return dirs


# Dep-walker tracks three Jinja directives that pull in another template
# at runtime: {% include "X" %}, {% from "X" import Y %}, {% import "X" as Y %}.
# Touching any referenced file must invalidate cached renders of the consumer.
TEMPLATE_DEP_RES = [
    re.compile(r'\{%-?\s*include\s+["\']([^"\']+)["\']'),
    re.compile(r'\{%-?\s*from\s+["\']([^"\']+)["\']\s+import\b'),
    re.compile(r'\{%-?\s*import\s+["\']([^"\']+)["\']'),
]


def render_skill(template_path: Path, profile: dict[str, Any], agent_name: str,
                 profile_filename: str | None = None) -> str:
    import minijinja

    env = minijinja.Environment(
        loader=minijinja.load_from_path(
            [str(d) for d in _include_search_dirs(template_path)]
        ),
        keep_trailing_newline=True,
        undefined_behavior="strict",
    )
    template_source = template_path.read_text(encoding="utf-8")
    # Render ceiling (t635_33): the gate machinery rendered into this profile's
    # variants. Key-presence, not truthiness — an explicit `rendered_gates: []`
    # must NOT fall back to `default_gates` (it is the profile's render-nothing
    # override). Injected into the render context (not `{% set %}`) because
    # {% set %} does not cross {% include %}. Must mirror
    # gate_ledger._read_profile_rendered_gates and the bash compute path.
    if "rendered_gates" in profile:
        rendered_set = profile["rendered_gates"] or []
    else:
        rendered_set = profile.get("default_gates") or []
    # profile_filename (t635_35): the scanner-style filename of the profile
    # YAML actually used for this render (`remote.yaml` / `local/remote.yaml`),
    # for templates that must bake a profile file path (headless prerenders
    # have no runtime `active_profile_filename`). Omitted (not defaulted) when
    # unknown so strict-undefined fails loudly if a template needs it.
    context: dict[str, Any] = {
        "profile": profile,
        "agent": agent_name,
        "rendered_set": rendered_set,
    }
    if profile_filename is not None:
        context["profile_filename"] = profile_filename
    try:
        return env.render_str(template_source, **context)
    except minijinja.TemplateError as e:
        raise RuntimeError(
            f"Template '{template_path}' render failed: {e}. "
            f"If this is an undefined-variable error, check the profile YAML "
            f"for the missing key."
        ) from e


# === t777_22 dep-walker ===


def _skill_name_from_source(source_abs: Path, repo_root: Path) -> str | None:
    """Extract <skill> from <repo_root>/<agent_root>/skills/<skill>/<file>(.j2)?
    Returns None if path is not under any agent skill root."""
    try:
        rel = source_abs.relative_to(repo_root)
    except ValueError:
        return None
    parts = rel.parts
    if (
        len(parts) >= 4
        and parts[1] == "skills"
        and parts[0] in (".claude", ".agents", ".opencode")
    ):
        return parts[2]
    return None


def _target_path_for(source_abs: Path, agent: str, profile_name: str, repo_root: Path) -> Path:
    """Compute the per-profile target path for a non-entry source file.
    Sources always live under .claude/skills/<skill>/<rest>; target depends
    on the requested agent."""
    rel = source_abs.relative_to(repo_root)
    parts = rel.parts
    if len(parts) < 4 or parts[1] != "skills":
        raise ValueError(f"Source not under <agent_root>/skills/: {source_abs}")
    skill = parts[2]
    rest = parts[3:]
    target_root = AGENT_ROOTS[agent]
    return repo_root / target_root / _render_dir_name(skill, profile_name, agent) / Path(*rest)


def discover_refs(text: str, current_source: Path, repo_root: Path):
    """Yield discovered refs. Each ref is a dict with:
       start, end, original_str, resolved_source, kind, ref_dir, ref_file.
    kind ∈ {full, sibling, skill_relative}. Only refs whose resolved file
    exists are yielded (filters prose mentions of nonexistent filenames)."""
    spans_seen: list[tuple[int, int]] = []

    # 1) Full-path refs first.
    for m in FULL_PATH_REF_RE.finditer(text):
        original = m.group(0)
        source_root = m.group("root")
        # All sources live under .claude/skills/<skill>/... regardless of which
        # agent root the ref string mentions (claude is SoT per t777_1).
        rel_under_source = (
            original
            if source_root == SOURCE_AGENT_ROOT
            else SOURCE_AGENT_ROOT + "/" + original[len(source_root) + len("/skills/"):]
        )
        resolved = (repo_root / rel_under_source).resolve()
        if resolved.is_file():
            spans_seen.append((m.start(), m.end()))
            yield {
                "start": m.start(),
                "end": m.end(),
                "original_str": original,
                "resolved_source": resolved,
                "kind": "full",
                "ref_dir": m.group("dir"),
                "ref_file": m.group("file"),
            }

    # 2) Short refs (sibling or skill-relative). Dedupe against full-path spans.
    for m in SHORT_REF_RE.finditer(text):
        s, e = m.start(), m.end()
        if any(not (e <= so or s >= eo) for so, eo in spans_seen):
            continue
        inner = m.group("inner")
        if "/" in inner:
            dir_name, file_name = inner.split("/", 1)
            resolved = (repo_root / SOURCE_AGENT_ROOT / dir_name / file_name).resolve()
            kind = "skill_relative"
        else:
            file_name = inner
            dir_name = current_source.parent.name
            resolved = (current_source.parent / file_name).resolve()
            kind = "sibling"
        if resolved.is_file():
            yield {
                "start": s,
                "end": e,
                "original_str": inner,
                "resolved_source": resolved,
                "kind": kind,
                "ref_dir": dir_name,
                "ref_file": file_name,
            }


def rewrite_ref(ref: dict, agent: str, profile_name: str) -> str:
    """Return the rewritten reference string for the target tree.
       full           → <target_root>/<dir>-<profile>-/<file>.md
       sibling        → <file>.md  (unchanged; rendered into same per-profile dir)
       skill_relative → <target_root>/<dir>-<profile>-/<file>.md"""
    if ref["kind"] == "sibling":
        return ref["ref_file"]
    target_root = AGENT_ROOTS[agent]
    dir_name = _render_dir_name(ref["ref_dir"], profile_name, agent)
    return f"{target_root}/{dir_name}/{ref['ref_file']}"


def _atomic_write(target: Path, content: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".tmp")
    tmp.write_text(content, encoding="utf-8")
    os.replace(str(tmp), str(target))


def _resolve_template_deps(source_abs: Path, raw_text: str) -> set[Path]:
    """Scan raw template source for {% include %} / {% from %} / {% import %}
    directives and resolve each referenced filename against the same search
    dirs the runtime loader uses. Returns the set of existing matches.
    minijinja resolves these directives at render time so they never appear
    in the dep-walker's source list — folding them into the staleness check
    makes editing a shared fragment (procedure include, macro library, …)
    correctly invalidate every consuming rendered file."""
    dirs = _include_search_dirs(source_abs)
    deps: set[Path] = set()
    for regex in TEMPLATE_DEP_RES:
        for m in regex.finditer(raw_text):
            name = m.group(1)
            for d in dirs:
                candidate = (d / name).resolve()
                if candidate.is_file():
                    deps.add(candidate)
                    break
    return deps


def _is_stale(plan: list, profile_yaml: Path, include_deps: set[Path] | None = None) -> bool:
    """True if any target is missing or older than any closure source /
    profile YAML / runtime-resolved {% include %} dep."""
    max_source_mtime = profile_yaml.stat().st_mtime
    for src, _t, _c in plan:
        st = src.stat().st_mtime
        if st > max_source_mtime:
            max_source_mtime = st
    if include_deps:
        for dep in include_deps:
            try:
                st = dep.stat().st_mtime
            except OSError:
                continue
            if st > max_source_mtime:
                max_source_mtime = st
    for _s, target, _c in plan:
        if not target.is_file():
            return True
        if target.stat().st_mtime < max_source_mtime:
            return True
    return False


def _any_target_differs(plan: list) -> bool:
    """True if any target is missing or its on-disk content differs from the
    freshly rendered content.

    Used as an authoritative safety net alongside the mtime-based `_is_stale`:
    a `git checkout`/clone resets the mtimes of source *and* target to the same
    checkout timestamp, so `target.mtime < source.mtime` reads as "fresh" even
    when a committed prerender has really drifted from its source (t907). That
    masked drift — committed `*-remote-` prerenders silently staying stale — is
    what this comparison catches. It is effectively free: `walk_closure`
    already renders every target's content into the plan, so this only adds a
    short read+compare of each (small) target file, short-circuiting on the
    first difference."""
    for _src, target, content in plan:
        try:
            if target.read_text(encoding="utf-8") != content:
                return True
        except OSError:
            return True  # missing/unreadable target → must (re)write
    return False


def walk_closure(
    entry_template: Path,
    profile: dict,
    agent: str,
    profile_name: str,
    profile_yaml: Path,
    repo_root: Path,
    write: bool,
    force: bool,
    profile_filename: str | None = None,
) -> list:
    """BFS over dep closure starting at entry_template. Renders every
    reachable .md / .md.j2 source through minijinja, rewrites references in
    each rendered output, and (if write=True and force/stale/content-differs)
    atomically writes every (source, target) pair to disk. Returns the plan
    list. Skip-if-fresh combines an mtime fast-path (`_is_stale`) with an
    authoritative content comparison (`_any_target_differs`) so git-equalized
    mtimes cannot mask real drift in committed prerenders (t907)."""
    skill = _skill_name_from_source(entry_template, repo_root)
    if skill is None:
        raise ValueError(f"Entry template not under <agent_root>/skills/: {entry_template}")
    # Fallback for library callers; CLI entry points pass the filename derived
    # from the ORIGINAL argument (profile_yaml here is already resolved, so
    # deriving from it would lose symlinked local/ provenance).
    if profile_filename is None:
        profile_filename = _profile_filename(profile_yaml)
    target_root = AGENT_ROOTS[agent]
    entry_target = repo_root / target_root / _render_dir_name(skill, profile_name, agent) / "SKILL.md"

    visited: set[Path] = {entry_template.resolve()}
    queue: deque = deque([(entry_template.resolve(), entry_target)])
    plan: list = []
    include_deps: set[Path] = set()

    # Entry-point prereq (t2297). A missing fragment is a broken install, not
    # an agent without one: fail the render rather than silently ship an entry
    # point that never loads the agent's tool mapping.
    prereq_text = None
    prereq_path = entry_prereq_fragment_path(agent, repo_root)
    if prereq_path is not None:
        try:
            prereq_text = prereq_path.read_text(encoding="utf-8")
        except OSError as e:
            raise RuntimeError(
                f"Entry-prereq fragment for agent '{agent}' unreadable: {prereq_path} ({e})"
            ) from e
        include_deps.add(prereq_path.resolve())

    while queue:
        src, target = queue.popleft()
        # Scan raw source for {% include %} directives BEFORE rendering, so
        # we capture them even when conditionals would suppress execution.
        try:
            raw_source = src.read_text(encoding="utf-8")
        except OSError:
            raw_source = ""
        include_deps |= _resolve_template_deps(src, raw_source)

        try:
            raw = render_skill(src, profile, agent,
                               profile_filename=profile_filename)
        except Exception as e:
            raise RuntimeError(f"Render failed for source '{src}': {e}") from e

        refs = list(discover_refs(raw, src, repo_root))

        # Rewrite refs in-place by descending span. Each match has a unique
        # (start, end), so span-based slice replacement is correct even when
        # the same path appears multiple times.
        new_raw = raw
        for ref in sorted(refs, key=lambda r: -r["start"]):
            new_str = rewrite_ref(ref, agent, profile_name)
            new_raw = new_raw[: ref["start"]] + new_str + new_raw[ref["end"]:]

        # Enqueue unvisited children for further walking.
        for ref in refs:
            child_src = ref["resolved_source"]
            if child_src in visited:
                continue
            child_target = _target_path_for(child_src, agent, profile_name, repo_root)
            if child_target == entry_target:
                # A prose mention of the skill's own SKILL.md resolves to the
                # entry-point stub, whose target path collides with the
                # rendered entry-point. The stub is not a real closure
                # dependency — skip it so it never overwrites the entry.
                visited.add(child_src)
                continue
            visited.add(child_src)
            queue.append((child_src, child_target))

        # Every rendered SKILL.md — the entry point AND each closure skill such
        # as task-workflow / user-file-select / ait-git — is a skill the agent
        # lists and can enter directly, so each carries the pointer. Keyed on
        # the target's file name, never on which entry is being walked, so a
        # closure skill renders identically from every entry. Procedure files
        # (planning.md, …) are only read from a SKILL.md and do not get it.
        # Applied after ref discovery and rewriting, so the prereq path is never
        # rewritten into a rendered-dir path nor walked as a closure dep.
        if prereq_text is not None and target.name == "SKILL.md":
            new_raw = inject_entry_prereq(new_raw, prereq_text)

        plan.append((src, target, new_raw))

    # Guard: every closure source must map to a distinct target path. The
    # entry-target collision (prose SKILL.md ref) is filtered above; any
    # remaining collision is a walker bug — fail loudly instead of letting
    # the last write silently win.
    targets_seen: dict[Path, Path] = {}
    for src, target, _content in plan:
        prior = targets_seen.get(target)
        if prior is not None and prior != src:
            raise RuntimeError(
                f"Closure target-path collision: '{prior}' and '{src}' "
                f"both render to '{target}'"
            )
        targets_seen[target] = src

    if write:
        # Write the closure when forced, when the mtime fast-path reports a
        # stale leaf, OR when any target's on-disk content differs from the
        # freshly rendered content. The content check is the authority: it
        # repairs committed prerenders that drifted under git-equalized mtimes,
        # which `_is_stale` alone misses (t907).
        if (
            force
            or _is_stale(plan, profile_yaml, include_deps)
            or _any_target_differs(plan)
        ):
            for _src, target, content in plan:
                _atomic_write(target, content)

    return plan


# === CLI ===


def _load_profile(path: Path) -> dict:
    import yaml

    with path.open(encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def _profile_name(profile: dict, profile_yaml: Path) -> str:
    name = profile.get("name")
    if isinstance(name, str) and name:
        return name
    return profile_yaml.stem


def _profile_filename(profile_yaml: Path) -> str:
    """Scanner-style profile filename relative to the profiles dir:
    `local/<basename>` for a local/ override, else `<basename>` — the same
    shape as task-workflow's runtime `active_profile_filename`.

    Lexical normalization ONLY (os.path.normpath) — never Path.resolve():
    resolving would follow a profiles/local/foo.yaml symlink to its target
    and emit `foo.yaml` instead of `local/foo.yaml`, silently dropping the
    local-override provenance this variable exists to preserve. Callers must
    pass the path as given on the CLI, not a pre-resolved one."""
    p = Path(os.path.normpath(str(profile_yaml)))
    if p.parent.name == "local":
        return f"local/{p.name}"
    return p.name


def _main_legacy(argv: list) -> int:
    if len(argv) != 3:
        sys.stderr.write(
            "usage: skill_template.py <template.j2> <profile.yaml> <agent>\n"
        )
        return 2
    template = Path(argv[0])
    profile_yaml = Path(argv[1])
    agent = argv[2]
    profile = _load_profile(profile_yaml)
    sys.stdout.write(render_skill(template, profile, agent,
                                  profile_filename=_profile_filename(profile_yaml)))
    return 0


def _main_walk(argv: list, write: bool) -> int:
    force = False
    positional: list = []
    for a in argv:
        if a == "--force":
            force = True
        else:
            positional.append(a)
    if len(positional) != 4:
        mode = "walk-write" if write else "walk-check"
        sys.stderr.write(
            f"usage: skill_template.py {mode} "
            f"<entry.j2> <profile.yaml> <agent> <repo_root> [--force]\n"
        )
        return 2
    entry = Path(positional[0]).resolve()
    # Derive the provenance filename from the ORIGINAL CLI argument before
    # resolve() can follow a local/ symlink to its target (t635_35).
    profile_filename = _profile_filename(Path(positional[1]))
    profile_yaml = Path(positional[1]).resolve()
    agent = positional[2]
    repo_root = Path(positional[3]).resolve()
    if agent not in AGENT_ROOTS:
        sys.stderr.write(f"skill_template: unknown agent '{agent}'\n")
        return 2
    profile = _load_profile(profile_yaml)
    profile_name = _profile_name(profile, profile_yaml)
    try:
        walk_closure(
            entry,
            profile,
            agent,
            profile_name,
            profile_yaml,
            repo_root,
            write=write,
            force=force,
            profile_filename=profile_filename,
        )
    except Exception as e:
        sys.stderr.write(f"skill_template walk error: {e}\n")
        return 1
    return 0


def _readonly_walk_plan(mode: str, argv: list):
    """Shared setup of the read-only walk commands (walk-verify, walk-targets):
    argument validation, profile loading with original-argument provenance, and
    an in-memory `walk_closure` (no writes). Returns `(rc, plan, repo_root)`;
    `plan` is None unless rc is 0. Both commands keep their own output — only
    this setup is shared, so the profile/walk contract has one copy (t2430)."""
    if len(argv) != 4:
        sys.stderr.write(
            f"usage: skill_template.py {mode} "
            "<entry> <profile.yaml> <agent> <repo_root>\n"
        )
        return 2, None, None
    entry = Path(argv[0]).resolve()
    # Original-argument derivation — see _main_walk (t635_35).
    profile_filename = _profile_filename(Path(argv[1]))
    profile_yaml = Path(argv[1]).resolve()
    agent = argv[2]
    repo_root = Path(argv[3]).resolve()
    if agent not in AGENT_ROOTS:
        sys.stderr.write(f"skill_template: unknown agent '{agent}'\n")
        return 2, None, None
    profile = _load_profile(profile_yaml)
    profile_name = _profile_name(profile, profile_yaml)
    try:
        plan = walk_closure(
            entry,
            profile,
            agent,
            profile_name,
            profile_yaml,
            repo_root,
            write=False,
            force=False,
            profile_filename=profile_filename,
        )
    except Exception as e:
        sys.stderr.write(f"skill_template walk error: {e}\n")
        return 1, None, None
    return 0, plan, repo_root


def _main_walk_verify(argv: list) -> int:
    """Verify committed prerender freshness: render the entry's closure in
    memory (no writes) and confirm every committed target matches the fresh
    render. Read-only. Used by aitask_skill_verify.sh for skills that declare
    `prerender_for_headless: true` (t894).

    Unlike walk-check (which only proves the closure renders), this compares
    each rendered target against its committed on-disk content and fails
    loudly on drift — the same content authority `walk_closure(write=True)`
    uses via `_any_target_differs` (t907), but read-only and with a per-file
    diagnostic. A target that is missing or differs is a stale committed
    prerender that needs `aitask_skill_rerender.sh <profile>` + a commit."""
    rc, plan, _repo_root = _readonly_walk_plan("walk-verify", argv)
    if rc != 0:
        return rc
    drifted: list[str] = []
    for _src, target, content in plan:
        try:
            if target.read_text(encoding="utf-8") != content:
                drifted.append(f"{target} (stale)")
        except OSError:
            drifted.append(f"{target} (missing)")
    if drifted:
        sys.stderr.write(
            "committed prerender drift:\n  " + "\n  ".join(drifted) + "\n"
        )
        return 1
    return 0


def _main_walk_targets(argv: list) -> int:
    """Print the closure's target paths, relative to <repo_root>, one per line.
    Renders in memory and writes nothing (t2430).

    aitask_skill_verify.sh unions these over every headless (skill, profile,
    agent) walk to find files in a committed prerender dir that no closure
    renders any more — walk-verify cannot see them, because it only compares
    the closure's own targets. It needs no committed file, so a missing
    committed entry point does not drop its closure from the union."""
    rc, plan, repo_root = _readonly_walk_plan("walk-targets", argv)
    if rc != 0:
        return rc
    try:
        lines = [target.relative_to(repo_root).as_posix() for _src, target, _c in plan]
    except ValueError as e:
        sys.stderr.write(f"skill_template walk error: {e}\n")
        return 1
    if lines:
        sys.stdout.write("\n".join(lines) + "\n")
    return 0


if __name__ == "__main__":
    args = sys.argv[1:]
    if not args:
        sys.stderr.write(
            "usage: skill_template.py <template> <profile.yaml> <agent>\n"
            "       skill_template.py walk-write|walk-check|walk-verify|walk-targets <entry> <profile.yaml> <agent> <repo_root>\n"
        )
        sys.exit(2)
    if args[0] == "walk-write":
        sys.exit(_main_walk(args[1:], write=True))
    if args[0] == "walk-check":
        sys.exit(_main_walk(args[1:], write=False))
    if args[0] == "walk-verify":
        sys.exit(_main_walk_verify(args[1:]))
    if args[0] == "walk-targets":
        sys.exit(_main_walk_targets(args[1:]))
    sys.exit(_main_legacy(args))
