#!/usr/bin/env python3
"""Resolved task states for trail advice (t2335_3) — the ONE local resolver.

``trail_critical_path.critical_path`` is pure: it is handed the state of every
task. This module produces those states for LOCAL tasks, and both callers use
it — the ``critical-path`` verb of ``trail_gather`` in-process, the ``ait
trails`` overlay from a worker thread — so the two surfaces cannot resolve the
same task differently. Remote statuses (foreign members, ``xdeps``) are not
resolved here: they come from ``cross_repo_deps.probe_xdep_status``.

Only verified evidence clears. A task is ``done`` when a readable copy says
``Done``; everything that could not be verified is ``unresolved`` with a reason
and keeps blocking:

    active / loose archived file, status Done      done
    active file, required gates pass (t635_3)      released
    active file, any other status                  open
    Folded / folded_into                           unresolved  folded
    loose archived file, status not Done           unresolved  archived_not_done
    file or directory that cannot be read          unresolved  unreadable
    depends: that is not a list                    unresolved  malformed_depends
    xdeps: that is not a list                      unresolved  malformed_xdeps
    only in an archive bundle, status Done         done        bundle
    only in an archive bundle, another status      unresolved  bundle_not_done
    nowhere                                        unresolved  missing
    a depends: token that is not a task id         unresolved  bad_dep_token

The precedence chain is active -> loose archived -> bundles, and a lower
location is consulted only after every higher one is CONFIRMED absent
(``dep_resolution.LocalDepResolver.lookup``). The bundle read is slow, so the
chain is rechecked after it: a copy that appeared meanwhile is used instead,
and ``reason="bundle"`` is set only for a copy the bundle-only reader returned
while every higher location was absent before and after the read. The reason
matters: a live dependency on a bundle-only task blocks, as it does in
``ait ls``.

Resolution is two passes and never a loop: every ref the trail names, then the
live ``depends:`` of those tasks (the prerequisites outside the trail). The
second-pass tasks are not followed further.

Base layer: no TUI import (``tests/test_no_lib_to_tui_import.sh``).
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import archive_iter  # noqa: E402
import dep_resolution  # noqa: E402
from cross_repo_deps import xdep_ref_pairs  # noqa: E402
from task_yaml import parse_frontmatter  # noqa: E402
from trail_critical_path import (  # noqa: E402
    DONE, OPEN, RELEASED, UNRESOLVED, REASON_BUNDLE, TaskState, local_id,
    trail_refs,
)

#: Marks a pseudo-ref standing for a ``depends:`` token that is not a task id.
BAD_TOKEN_MARK = "?"


def _bad_token_ref(local_project: str, raw) -> str:
    text = re.sub(r"[^A-Za-z0-9_.-]", "_", str(raw))[:40] or "_"
    return f"{local_project}#{BAD_TOKEN_MARK}{text}"


def is_bad_token_ref(ref: str) -> bool:
    return ref.partition("#")[2].startswith(BAD_TOKEN_MARK)


def _state_from_file(metadata: dict, facts, *, archived: bool,
                     local_project: str) -> TaskState:
    """State of a task whose file was read (active or loose archived)."""
    status = facts.status
    if status == "Folded" or metadata.get("folded_into"):
        return TaskState(UNRESOLVED, "folded", status)
    if status == "Done":
        return TaskState(DONE, "archived" if archived else "", status,
                         depends=None, xdeps=())
    if archived:
        return TaskState(UNRESOLVED, "archived_not_done", status)
    tokens, malformed = dep_resolution.read_depends(metadata.get("depends"))
    if malformed:
        return TaskState(UNRESOLVED, "malformed_depends", status)
    depends = []
    for token in tokens:
        canonical = dep_resolution.canonical_dep_id(token)
        ref = (f"{local_project}#{canonical}" if canonical
               else _bad_token_ref(local_project, token))
        if ref not in depends:
            depends.append(ref)
    raw_xdeps = metadata.get("xdeps")
    if raw_xdeps and not isinstance(raw_xdeps, (list, tuple)):
        return TaskState(UNRESOLVED, "malformed_xdeps", status)
    xdeps = []
    for repo, xid in xdep_ref_pairs(metadata.get("xdeprepo"), raw_xdeps or []):
        key = f"{repo}#{xid}"
        if key not in xdeps:
            xdeps.append(key)
    return TaskState(RELEASED if facts.gate_released else OPEN, "", status,
                     depends=tuple(depends), xdeps=tuple(xdeps))


def _is_under(path: str, directory: str) -> bool:
    try:
        return os.path.commonpath([os.path.abspath(path),
                                   os.path.abspath(directory)]) \
            == os.path.abspath(directory)
    except ValueError:
        return False


def _resolve_one(resolver, ref: str, local_project: str,
                 archived_dir: Path, listings=None) -> TaskState:
    if is_bad_token_ref(ref):
        return TaskState(UNRESOLVED, "bad_dep_token")
    canonical = dep_resolution.canonical_dep_id(local_id(ref))
    if canonical is None:
        return TaskState(UNRESOLVED, "bad_dep_token")

    def from_lookup(found) -> TaskState:
        if found.kind == dep_resolution.UNREADABLE:
            return TaskState(UNRESOLVED, "unreadable")
        return _state_from_file(
            found.metadata or {}, found.facts,
            archived=_is_under(found.path, resolver.archived_dir),
            local_project=local_project)

    first = resolver.lookup(canonical, listings=listings)
    if first.kind != dep_resolution.ABSENT:
        return from_lookup(first)

    # Every loose location is confirmed absent: only now the bundles.
    errors: list = []
    bundled = archive_iter.find_bundled_markdown_by_id(
        canonical, archived_dir, errors=errors)
    if errors:
        return TaskState(UNRESOLVED, "unreadable")
    if bundled is None:
        return TaskState(UNRESOLVED, "missing")
    # The bundle read can take a while; a copy may have appeared at a
    # higher-precedence location meanwhile. One recheck, and its answer is
    # final. It reads the tree AFRESH: the pass's directory listings are from
    # before the bundle read and cannot answer this.
    second = resolver.lookup(canonical)
    if second.kind != dep_resolution.ABSENT:
        return from_lookup(second)
    parsed = parse_frontmatter(bundled[1])
    if parsed is None:
        return TaskState(UNRESOLVED, "unreadable")
    status = str(parsed[0].get("status", "") or "").strip()
    if status == "Done":
        return TaskState(DONE, REASON_BUNDLE, status, depends=None, xdeps=())
    return TaskState(UNRESOLVED, "bundle_not_done", status)


def _make_resolver(tasks_dir, registry_file, archived_dir=None):
    tasks_dir = Path(tasks_dir)
    if registry_file is None:
        candidate = tasks_dir / "metadata" / "gates.yaml"
        registry_file = str(candidate) if candidate.exists() else None
    # ONE archive location for the loose lookup and the bundle reader: a
    # configured `archived_dir` goes to both.
    resolver = dep_resolution.LocalDepResolver(
        str(tasks_dir), str(registry_file) if registry_file else None,
        archived_dir=archived_dir)
    resolver.begin_cycle()
    return resolver


def resolve_local_states(refs, *, local_project: str, tasks_dir,
                         archived_dir=None, registry_file=None,
                         follow_depends: bool = True) -> dict:
    """``{ref: TaskState}`` for local canonical ``refs``.

    With ``follow_depends`` the live ``depends:`` refs of those tasks are
    resolved as well (one further pass, never more)."""
    resolver = _make_resolver(tasks_dir, registry_file, archived_dir)
    archived = Path(resolver.archived_dir)
    # Directory listings are reused across this pass (a large trail would
    # otherwise list the same directories once per task). `lookup` accepts
    # only what a reused listing cannot get wrong: a loose archived hit is
    # re-read afresh, so an active copy that appeared meanwhile still wins.
    listings: dict = {}
    states: dict = {}
    for ref in sorted(refs):
        states[ref] = _resolve_one(resolver, ref, local_project, archived,
                                   listings)
    if follow_depends:
        second = []
        for state in list(states.values()):
            for dep in state.depends or ():
                if dep not in states and dep not in second:
                    second.append(dep)
        for ref in sorted(second):
            states[ref] = _resolve_one(resolver, ref, local_project, archived,
                                       listings)
    return states


def resolve_for_trail(doc, highlight, *, local_project: str, tasks_dir,
                      archived_dir=None, registry_file=None) -> dict:
    """States for everything ``critical_path(doc, highlight, …)`` can ask
    about: the trail's local refs and the highlight (pass 1), then their live
    prerequisites outside that set (pass 2)."""
    return resolve_local_states(
        trail_refs(doc, highlight, local_project=local_project),
        local_project=local_project, tasks_dir=tasks_dir,
        archived_dir=archived_dir, registry_file=registry_file)
