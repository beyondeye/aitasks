#!/usr/bin/env python3
"""Shared scan of a parent's child tasks (t2414).

Two consumers, two questions, one scan:

* the **monitor** (``TaskInfoCache.find_next_sibling`` / ``find_ready_siblings``
  in ``monitor/monitor_core.py``) asks "which Ready siblings can I offer?" and
  shows a *sibling-only* blocker hint next to each row — see
  :func:`ready_siblings` and :func:`blocking_siblings`. Its values are pinned
  by ``tests/test_monitor_sibling_characterization.py``;
* **sitrep** (``lib/sitrep_next_sibling.py``) asks "which sibling should be
  picked next, and can I prove it?" — see :func:`scan_children` and
  :func:`eligibility`. It needs two things the monitor never did: the files the
  scan could **not** use (so a partial listing is never mistaken for an empty
  one), and the **picker's** dependency rules (every ``depends:`` entry through
  ``lib/dep_resolution`` plus the cross-repo ``xdeps``), not the sibling hint.

Both read one tolerant scan (t2426). A child file that is unreadable, not UTF-8,
or has no usable frontmatter (``dep_resolution.parse_frontmatter_checked``) is
left out of the rows and named in ``Scan.skipped``. Sitrep reports those; the
monitor ignores them. Nothing in the scan raises because of one bad file.

Base-layer module: it imports only other ``lib/`` modules
(``tests/test_no_lib_to_tui_import.sh``).
"""
from __future__ import annotations

import fnmatch
import os
import re
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import cross_repo_deps  # noqa: E402
import dep_resolution  # noqa: E402
from followup_kinds import normalize_followup_kind  # noqa: E402

#: The framework's own query helper, used for cross-repo status probes. Taken
#: from this module's location rather than the cwd, so a probe made from any
#: working directory runs the same script.
QUERY_SCRIPT = str(Path(__file__).resolve().parents[1] / "aitask_query_files.sh")

#: Upper bound of one probe, whatever budget is left.
PROBE_CAP_SECONDS = 3.0

# Eligibility verdicts (see :func:`eligibility`).
ELIGIBLE = "eligible"
BLOCKED = "blocked"
UNVERIFIED = "unverified"
UNCHECKED = "unchecked"


@dataclass(frozen=True)
class SiblingRow:
    """One usable child task file."""
    num: int
    task_id: str            # "<P>_<N>"
    title: str
    status: str
    depends: tuple          # bare ids ("5_3", "9") — the monitor's hint input
    dep_tokens: tuple       # read_depends tokens as written (picker rules)
    dep_malformed: bool
    xdeprepo: str
    xdeps: tuple
    followup_kind: str
    path: Path


@dataclass(frozen=True)
class Scan:
    """Result of :func:`scan_children`.

    ``complete`` is False when the directory could not be listed or any child
    file was skipped (unreadable, not UTF-8, or no usable frontmatter);
    ``skipped`` names each ``(path, reason)``. An absent
    directory is a complete, empty scan — the parent has no children.
    """
    rows: tuple
    skipped: tuple
    complete: bool


def title_from_stem(stem: str, task_id: str) -> str:
    """The filename-derived title of a task with no ``# `` heading.

    Strips the task's own ``t<task_id>_`` prefix and reads underscores as
    spaces: ``t42_fix_login`` (``42``) gives ``fix login`` and
    ``t2554_1_comment_guidance`` (``2554_1``) gives ``comment guidance``. Keyed
    on the id rather than a pattern guess, so a parent whose name starts with
    digits (``t42_2_step_plan``) keeps them. A stem without the prefix is
    returned unchanged. Shared with ``TaskInfoCache`` in
    ``monitor/monitor_core.py``, so the monitor and the sibling scan derive one
    title for one file.
    """
    prefix = f"t{task_id}_"
    if stem.startswith(prefix) and len(stem) > len(prefix):
        return stem[len(prefix):].replace("_", " ")
    return stem


def _title(body: str, stem: str, task_id: str) -> str:
    for line in body.splitlines():
        ls = line.strip()
        if ls.startswith("# "):
            title = ls[2:].strip()
            if title:
                return title
            break
    return title_from_stem(stem, task_id)


def _row(num: int, task_id: str, path: Path, metadata: dict, body: str) -> SiblingRow:
    tokens, malformed = dep_resolution.read_depends(metadata.get("depends"))
    xdeps = metadata.get("xdeps")
    if isinstance(xdeps, (list, tuple)):
        xdeps_t = tuple(xdeps)
    elif xdeps in (None, ""):
        xdeps_t = ()
    else:
        xdeps_t = (xdeps,)
    return SiblingRow(
        num=num,
        task_id=task_id,
        title=_title(body, path.stem, task_id),
        status=str(metadata.get("status", "")).strip(),
        depends=tuple(str(d).lstrip("t") for d in tokens),
        dep_tokens=tuple(tokens),
        dep_malformed=malformed,
        xdeprepo=str(metadata.get("xdeprepo") or ""),
        xdeps=xdeps_t,
        followup_kind=normalize_followup_kind(metadata.get("followup_kind")),
        path=path,
    )


def _scan(tasks_dir, parent: str, *, exclude: str | None = None) -> Scan:
    parent = str(parent)
    search_dir = Path(tasks_dir) / f"t{parent}"
    if not search_dir.exists():
        return Scan((), (), True)
    try:
        names = os.listdir(search_dir)
    except OSError as exc:
        return Scan((), ((str(search_dir), f"unlistable:{type(exc).__name__}"),), False)
    pattern = f"t{parent}_*_*.md"
    child_re = re.compile(rf'^t{re.escape(parent)}_(\d+)_')
    rows: list[SiblingRow] = []
    skipped: list[tuple[str, str]] = []
    for path in sorted(search_dir / n for n in names if fnmatch.fnmatchcase(n, pattern)):
        m = child_re.match(path.stem)
        if not m:
            continue
        task_id = f"{parent}_{m.group(1)}"
        if task_id == exclude:
            continue                # never opened
        try:
            raw = path.read_text(encoding="utf-8")
        except OSError:
            skipped.append((str(path), "unreadable"))
            continue
        except UnicodeDecodeError:
            skipped.append((str(path), "undecodable"))
            continue
        try:
            parsed = dep_resolution.parse_frontmatter_checked(raw)
        except dep_resolution.FrontmatterError:
            parsed = None
        if parsed is None:
            skipped.append((str(path), "unparseable"))
            continue
        metadata, body, _ = parsed
        rows.append(_row(int(m.group(1)), task_id, path, metadata, body))
    rows.sort(key=lambda r: r.num)
    return Scan(tuple(rows), tuple(skipped), not skipped)


def scan_children(tasks_dir, parent) -> Scan:
    """Every usable child file of ``t<parent>``, plus what could not be used."""
    return _scan(tasks_dir, parent)


def ready_siblings(tasks_dir, task_id: str) -> list[SiblingRow]:
    """Ready children of ``task_id``'s parent — the monitor's semantics.

    For a child id the child itself is excluded, and its file is never opened;
    for a parent id every Ready child is returned. The scan is the same tolerant
    one sitrep uses: a child file that is unreadable, not UTF-8, or has no
    usable frontmatter is left out rather than raising (t2426), and the monitor
    ignores the ``skipped`` list, as it always ignored those files.
    """
    if "_" in task_id:
        parent = task_id.split("_", 1)[0]
        exclude: str | None = task_id
    else:
        parent, exclude = task_id, None
    scan = _scan(tasks_dir, parent, exclude=exclude)
    return [r for r in scan.rows if r.status == "Ready"]


def make_resolver(tasks_dir) -> dep_resolution.LocalDepResolver:
    """A resolver for ``tasks_dir``, with the gate registry when it exists."""
    registry = Path(tasks_dir) / "metadata" / "gates.yaml"
    return dep_resolution.LocalDepResolver(
        str(tasks_dir), str(registry) if registry.exists() else None)


def blocking_siblings(resolver, parent: str, row: SiblingRow) -> list[str]:
    """The monitor's "blocked by sibling" hint: unfinished SIBLING deps only.

    Deliberately sibling-scoped — a hint next to a pickable row, not a gate.
    :func:`eligibility` is the picker-rule check.
    """
    sibling_deps = [d for d in row.depends if d.startswith(f"{parent}_")]
    return [v.raw for v in resolver.classify(sibling_deps) if v.blocking]


@dataclass
class ProbeBudget:
    """One total deadline for every cross-repo probe made under it.

    A probe that is not started, or not finished, before the deadline reads
    ``None`` — *unchecked*, never a status. Finished answers are cached per
    ``(repo, id)`` for the budget's lifetime.
    """
    seconds: float
    clock: object = time.monotonic
    deadline: float = field(init=False)
    cache: dict = field(init=False, default_factory=dict)

    def __post_init__(self) -> None:
        self.deadline = self.clock() + max(0.0, float(self.seconds))

    def remaining(self) -> float:
        return max(0.0, self.deadline - self.clock())

    def probe(self, repo: str, task_id: str, probe=None, *, cwd=None):
        key = (repo, task_id)
        if key in self.cache:
            return self.cache[key]
        left = self.remaining()
        if left <= 0:
            return None
        timeout = min(left, PROBE_CAP_SECONDS)
        if probe is None:
            status = cross_repo_deps.probe_xdep_status_bounded(
                repo, task_id, timeout=timeout, script=QUERY_SCRIPT, cwd=cwd)
        else:
            status = probe(repo, task_id, timeout)
        if status is not None:
            self.cache[key] = status
        return status


def eligibility(resolver, row: SiblingRow, *, budget: ProbeBudget | None = None,
                probe=None, cwd=None) -> tuple[str, list[str]]:
    """``(verdict, details)`` of ``row`` under the picker's dependency rules.

    * every ``depends:`` entry goes through the shared fail-closed core: a
      verifiably unfinished one is *blocked*; an ``UNRESOLVABLE`` id or a
      malformed field is *unverified* (the picker blocks it too);
    * every ``xdeps`` entry is probed: ``Done`` passes, ``""`` / ``NOT_FOUND``
      is *unverified*, any other status is *blocked*, and a probe that the
      budget did not let finish is *unchecked*.

    Precedence: blocked, then unverified, then unchecked, else eligible.
    ``details`` lists every non-passing dependency for display.
    """
    if budget is None:
        budget = ProbeBudget(PROBE_CAP_SECONDS)
    blocked: list[str] = []
    unverified: list[str] = []
    unchecked: list[str] = []
    for v in resolver.classify_tokens(list(row.dep_tokens), malformed=row.dep_malformed):
        if not v.blocking:
            continue
        (unverified if v.unresolvable else blocked).append(v.display(prefix="t"))
    for repo, xid in cross_repo_deps.xdep_ref_pairs(row.xdeprepo, list(row.xdeps)):
        ref = f"{repo}#{xid}"
        status = budget.probe(repo, xid, probe, cwd=cwd)
        if status is None:
            unchecked.append(f"{ref} (unchecked)")
            continue
        shown, is_blocked = cross_repo_deps.classify_xdep_status(ref, status)
        if not is_blocked:
            continue
        (unverified if (not status or status == "NOT_FOUND") else blocked).append(shown)
    details = blocked + unverified + unchecked
    if blocked:
        return BLOCKED, details
    if unverified:
        return UNVERIFIED, details
    if unchecked:
        return UNCHECKED, details
    return ELIGIBLE, details
