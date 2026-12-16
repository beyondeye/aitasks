#!/usr/bin/env python3
"""Critical path of a highlight set inside one implementation trail (t2335_3).

Given a trail document, a set of highlighted task refs and the resolved state
of every task involved, :func:`critical_path` answers: which tasks must land
before the highlighted ones, which of them can be picked now, and what blocks
the rest. It is **pure** — no file, subprocess or TUI access — so the CLI verb
(``trail_gather critical-path``) and the ``ait trails`` overlay compute the same
answer from the same inputs. The states come from ``trail_task_states`` (local
tasks) and ``cross_repo_deps.probe_xdep_status`` (remote ones).

EDGES (``from`` must land before ``to``):

* **depends (strong)** into X — X's *live* ``depends:`` when its file is
  readable (state ``open`` / ``released``); otherwise the saved evidence
  (``relations[type=hard_depends]`` into X and X's ``snapshot.depends``). A
  saved edge that a readable live list lacks is reported as *superseded*.
* **cross-repo (strong)** — each ``xdeps`` key of a local node. Only a
  completed probe that says ``Done`` satisfies it
  (``cross_repo_deps.classify_xdep_status``); a key nobody probed blocks.
  Reported, never followed.
* **wave-hard (strong)** — an entry classified ``hard_prerequisite`` in a wave
  with a lower ordinal than X's earliest wave.
* **weak (advisory)** — ``advisory_precedes`` relations, and earlier-wave
  entries classified ``preferred_predecessor`` or ``core``.
* nothing — earlier-wave ``coordination_only`` / ``optional`` entries, same-wave
  peers, ``coordinates_with`` / ``verifies`` / ``informs`` relations.

STATES: ``done`` (verified landed), ``released`` (required gates pass: cleared
for dependents, not landed), ``open``, ``unresolved`` (anything that could not
be verified). What satisfies an edge:

    predecessor      live depends   saved depends   wave-hard
    done             yes (*)        yes             yes
    released         yes            yes             no
    open/unresolved  no             no              no

(*) except a ``done`` known only from an archive bundle (``reason="bundle"``):
the picker never reads bundles, so that live edge blocks its dependent as
``unresolved`` / ``bundled`` — the verdict ``ait ls`` gives for the same edge.

A trail member that lists itself in its live ``depends:`` is blocked by that
edge (reason ``self_dependency``), as the picker blocks it; the edge is reported
and not followed. A highlighted NON-member's self-dependency is not reported:
its blocker records name trail members only.

READINESS of every highlighted member and path node, exactly one of, in this
precedence: ``landed`` > ``released`` > ``unresolved`` > ``blocked`` >
``unverified`` > ``in_progress`` > ``on_hold`` > ``next``. **``next`` is pick
eligibility**: nothing the trail knows blocks the task AND its status is
``Ready``. ``blocked`` always comes with at least one direct blocker.

Local prerequisites that are not trail members (``outside``) and cross-repo
prerequisites block unless satisfied but are **not followed**: their own
prerequisites are not examined. A highlighted task that is not a member is
reported with its own state and has no readiness.

Stdlib + ``cross_repo_notation`` + ``cross_repo_deps`` only (base layer: no TUI
import — ``tests/test_no_lib_to_tui_import.sh``).
"""
from __future__ import annotations

import os
import re
import sys
from dataclasses import dataclass

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from cross_repo_deps import classify_xdep_status  # noqa: E402
from cross_repo_notation import parse_ref  # noqa: E402

DONE = "done"
RELEASED = "released"
OPEN = "open"
UNRESOLVED = "unresolved"
STATES = (DONE, RELEASED, OPEN, UNRESOLVED)

#: ``TaskState.reason`` of a ``done`` task found only in an archive bundle.
REASON_BUNDLE = "bundle"
#: Reason of a live depends edge blocked by a bundle-only predecessor.
REASON_BUNDLED = "bundled"

R_LANDED = "landed"
R_RELEASED = "released"
R_UNRESOLVED = "unresolved"
R_BLOCKED = "blocked"
R_UNVERIFIED = "unverified"
R_IN_PROGRESS = "in_progress"
R_ON_HOLD = "on_hold"
R_NEXT = "next"
READINESS = (R_LANDED, R_RELEASED, R_UNRESOLVED, R_BLOCKED, R_UNVERIFIED,
             R_IN_PROGRESS, R_ON_HOLD, R_NEXT)

VIA_DEPENDS = "depends"
VIA_WAVE = "wave"
VIA_XDEP = "xdep"

#: Reason of the edge of a task that lists ITSELF in its live ``depends:``.
REASON_SELF = "self_dependency"

#: Cross-repo statuses that are coverage markers, not probe results.
X_CHECKING = "checking"
X_UNCHECKED = "unchecked"

_HARD = "hard_prerequisite"
_SOFT = ("preferred_predecessor", "core")
_BARE_ID_RE = re.compile(r"^t?(\d+(?:_\d+)?)$")


@dataclass(frozen=True)
class TaskState:
    """Resolved state of one local task (see ``trail_task_states``)."""
    state: str                     # "done" | "released" | "open" | "unresolved"
    reason: str = ""
    status: str = ""               # the task file's status, verbatim
    depends: tuple | None = None   # live canonical refs; None = unavailable
    xdeps: tuple | None = None     # "repo#id" keys; None = unavailable


@dataclass(frozen=True)
class PathNode:
    ref: str
    waves: tuple
    state: str
    reason: str = ""
    via: str = ""
    readiness: str = ""
    status: str = ""
    rechecking: bool = False       # its clearance relies on a key being re-read


@dataclass(frozen=True)
class HighlightNode:
    ref: str
    waves: tuple
    state: str
    reason: str
    blockers: tuple                # transitive: (ref, via, state, reason)
    readiness: str
    status: str = ""
    rechecking: bool = False


@dataclass(frozen=True)
class CriticalPath:
    highlighted: tuple = ()        # HighlightNode, trail members only
    path: tuple = ()               # PathNode
    advisory: tuple = ()           # (ref, waves, state, reason)
    landed: tuple = ()             # (ref, waves, reason) — done predecessors
    released: tuple = ()           # (ref, waves, reason) — gate-released ones
    outside: tuple = ()            # (ref, state, reason) — not followed
    cross_repo: tuple = ()         # (node ref, key, status | marker, blocked)
    not_in_trail: tuple = ()       # (ref, state, reason) — no readiness
    next_actionable: tuple = ()    # refs, pick-eligible
    unresolved: tuple = ()         # (ref, reason)
    superseded: tuple = ()         # (from ref, to ref)
    blocked_by: tuple = ()         # direct: (node, blocker, via, state, reason)
    rechecking: tuple = ()         # keys with a result that are being re-read
    checking: tuple = ()           # relied-on keys with no result yet

    def node(self, ref: str):
        """The highlighted or path node for ``ref``, or ``None``."""
        for item in self.highlighted + self.path:
            if item.ref == ref:
                return item
        return None


# --- refs -----------------------------------------------------------------

def canonical_ref(ref, local_project: str = "") -> str | None:
    """``"42"`` / ``"t42_3"`` / ``"proj#t42"`` -> ``"<project>#<id>"``.

    A bare id needs ``local_project``. ``None`` for anything else."""
    text = str(ref if ref is not None else "").strip()
    if not text:
        return None
    parsed = parse_ref(text)
    if parsed:
        return f"{parsed[0]}#{parsed[1]}"
    m = _BARE_ID_RE.match(text)
    if m and local_project:
        return f"{local_project}#{m.group(1)}"
    return None


def _is_local(ref: str, local_project: str) -> bool:
    return bool(local_project) and ref.split("#", 1)[0] == local_project


def local_id(ref: str) -> str:
    """The bare id of a canonical ref (``"aitasks#42_3"`` -> ``"42_3"``)."""
    return ref.split("#", 1)[1] if "#" in ref else ref


def _ref_key(ref: str):
    project, _, tail = ref.partition("#")
    nums = tuple(int(x) for x in re.findall(r"\d+", tail)[:2])
    return (project, nums, tail)


def _dicts(seq):
    return [x for x in seq if isinstance(x, dict)] if isinstance(seq, list) else []


class _Trail:
    """Type-guarded view of the trail document: a hand-edited or lite
    document must never raise here."""

    def __init__(self, doc, local_project: str) -> None:
        self.local = local_project
        self.waves: dict[str, list] = {}       # ref -> sorted ordinals
        self.hard: list = []                   # (ordinal, ref)
        self.soft: list = []                   # (ordinal, ref)
        self.snapshot: dict[str, list] = {}    # ref -> saved depends refs
        self.hard_rel: dict[str, list] = {}    # to -> [from]
        self.adv_rel: dict[str, list] = {}     # to -> [from]
        self.endpoints: set = set()
        doc = doc if isinstance(doc, dict) else {}
        for wave in _dicts(doc.get("waves")):
            ordinal = wave.get("ordinal")
            if not isinstance(ordinal, int) or isinstance(ordinal, bool):
                continue
            for entry in _dicts(wave.get("entries")):
                ref = canonical_ref(entry.get("task"), local_project)
                if ref is None:
                    continue
                self.waves.setdefault(ref, [])
                if ordinal not in self.waves[ref]:
                    self.waves[ref].append(ordinal)
                cls = entry.get("classification")
                if cls == _HARD:
                    self.hard.append((ordinal, ref))
                elif cls in _SOFT:
                    self.soft.append((ordinal, ref))
                snap = entry.get("snapshot")
                deps = snap.get("depends") if isinstance(snap, dict) else None
                if isinstance(deps, list):
                    saved = self.snapshot.setdefault(ref, [])
                    for dep in deps:
                        dref = canonical_ref(dep, local_project)
                        if dref and dref not in saved:
                            saved.append(dref)
        for ords in self.waves.values():
            ords.sort()
        for rel in _dicts(doc.get("relations")):
            src = canonical_ref(rel.get("from"), local_project)
            dst = canonical_ref(rel.get("to"), local_project)
            if not src or not dst or src == dst:
                continue
            self.endpoints.update((src, dst))
            if rel.get("type") == "hard_depends":
                self.hard_rel.setdefault(dst, [])
                if src not in self.hard_rel[dst]:
                    self.hard_rel[dst].append(src)
            elif rel.get("type") == "advisory_precedes":
                self.adv_rel.setdefault(dst, [])
                if src not in self.adv_rel[dst]:
                    self.adv_rel[dst].append(src)

    def is_member(self, ref: str) -> bool:
        return ref in self.waves

    def waves_of(self, ref: str) -> tuple:
        return tuple(self.waves.get(ref, ()))

    def earliest(self, ref: str):
        ords = self.waves.get(ref)
        return ords[0] if ords else None

    def saved_depends(self, ref: str) -> list:
        out = list(self.hard_rel.get(ref, ()))
        for dep in self.snapshot.get(ref, ()):
            if dep not in out and dep != ref:
                out.append(dep)
        return out

    def wave_preds(self, ref: str, pool) -> list:
        first = self.earliest(ref)
        if first is None:
            return []
        out = []
        for ordinal, pred in pool:
            if ordinal < first and pred != ref and pred not in out:
                out.append(pred)
        return out

    def sort_key(self, ref: str):
        first = self.earliest(ref)
        return (first if first is not None else 1 << 30, _ref_key(ref))


def trail_refs(doc, highlight, *, local_project: str = "") -> set:
    """Every LOCAL canonical ref the trail's advice can depend on: entry
    tasks, saved ``snapshot.depends`` refs, relation endpoints and the
    highlight set."""
    trail = _Trail(doc, local_project)
    refs = set(trail.waves) | set(trail.endpoints)
    for deps in trail.snapshot.values():
        refs.update(deps)
    for item in highlight or ():
        ref = canonical_ref(item, local_project)
        if ref:
            refs.add(ref)
    return {r for r in refs if _is_local(r, local_project)}


def waves_by_ref(doc, *, local_project: str = "") -> dict:
    """``{canonical member ref: (ordinals…)}`` for every entry of ``doc``."""
    trail = _Trail(doc, local_project)
    return {ref: tuple(ords) for ref, ords in trail.waves.items()}


def stored_order(doc, *, local_project: str = "") -> dict:
    """``{canonical member ref: rank}`` in the trail's STORED order: waves by
    ordinal, entries by ``position`` inside a wave -- the order the board and
    ``ait trails`` show. A member listed in several waves takes its first
    occurrence. Entries missing an integer ordinal or position sort after the
    ones that have it, keeping document order. Every other sort in this module
    is (earliest wave, task id): that one stays the ``--highlight`` contract,
    and this one is used only where the output promises the trail's order."""
    rows = []
    doc = doc if isinstance(doc, dict) else {}
    for w_idx, wave in enumerate(_dicts(doc.get("waves"))):
        ordinal = wave.get("ordinal")
        if not isinstance(ordinal, int) or isinstance(ordinal, bool):
            ordinal = 1 << 30
        for e_idx, entry in enumerate(_dicts(wave.get("entries"))):
            ref = canonical_ref(entry.get("task"), local_project)
            if ref is None:
                continue
            position = entry.get("position")
            if not isinstance(position, int) or isinstance(position, bool):
                position = 1 << 30
            rows.append(((ordinal, w_idx, position, e_idx), ref))
    order: dict = {}
    for _key, ref in sorted(rows, key=lambda row: row[0]):
        order.setdefault(ref, len(order))
    return order


def trail_remote_keys(doc, xdep_pairs_of, local_project: str, *,
                      saved_prerequisites: bool = True) -> dict:
    """``{"repo#id": (repo, id)}`` — every ref the trail's cross-repo display
    and advice need probed: each foreign member, each local member's
    ``xdeprepo`` / ``xdeps`` pairs, and each foreign task a member's SAVED
    dependencies name (``snapshot.depends``, the ``from`` of a
    ``hard_depends`` relation). The last group has no card, but the advice
    reads it as a blocker when a member's live dependencies are unavailable (a
    foreign member always), so it must be probed too. Only those immediate
    prerequisites: their own dependencies are not followed.

    ``saved_prerequisites=False`` leaves the last group out: the key set of a
    view that shows cards and no advice, where nothing reads those results.

    ``xdep_pairs_of(local_id)`` returns the member's ``(repo, id)`` pairs, or
    nothing when the member has no readable active file. The ONE definition of
    the key set: the TUI's probe (``board_trail_view.trail_xdep_refs``) and the
    CLI verb both go through it, and a TUI tab WITH a highlight asks for the
    same full set the CLI does."""
    refs: dict = {}
    doc = doc if isinstance(doc, dict) else {}
    for wave in _dicts(doc.get("waves")):
        for entry in _dicts(wave.get("entries")):
            ref = entry.get("task")
            parsed = parse_ref(str(ref or ""))
            if not parsed:
                continue
            project, task_id = parsed
            if not local_project or project != local_project:
                refs[f"{project}#{task_id}"] = (project, task_id)
                continue
            for repo, xid in xdep_pairs_of(task_id) or ():
                refs[f"{repo}#{xid}"] = (repo, xid)
    if local_project and saved_prerequisites:
        trail = _Trail(doc, local_project)
        saved = [dep for deps in trail.snapshot.values() for dep in deps]
        saved += [src for srcs in trail.hard_rel.values() for src in srcs]
        for ref in saved:
            project, _, task_id = ref.partition("#")
            if project != local_project:
                refs.setdefault(ref, (project, task_id))
    return refs


def remote_keys(doc, states, *, local_project: str = "") -> dict:
    """:func:`trail_remote_keys` over resolved states (the CLI's caller)."""
    def pairs(task_id):
        state = (states or {}).get(f"{local_project}#{task_id}")
        out = []
        for key in (state.xdeps if state is not None and state.xdeps else ()):
            repo, _, xid = str(key).partition("#")
            if repo and xid:
                out.append((repo, xid))
        return out
    return trail_remote_keys(doc, pairs, local_project)


# --- the function ---------------------------------------------------------

def critical_path(doc, highlight, *, states, remote, remote_pending=frozenset(),
                  local_project: str = "") -> CriticalPath:
    """Critical path of ``highlight`` inside ``doc``. See the module docstring.

    ``states`` maps local canonical refs to :class:`TaskState` (a local ref
    missing from it is ``unresolved`` / ``not_resolved``). ``remote`` holds
    COMPLETED probe results ``{"repo#id": status}``; ``remote_pending`` the
    keys a probe is covering now. A pending key without a result is
    ``checking``; one with a result is being *rechecked* — its last result
    still decides, and every node relying on it is flagged ``rechecking``."""
    states = states or {}
    remote = remote or {}
    pending = frozenset(remote_pending or ())
    trail = _Trail(doc, local_project)

    wanted = []
    bad = []
    for item in highlight or ():
        ref = canonical_ref(item, local_project)
        if ref is None:
            raw = str(item)
            if raw not in bad:
                bad.append(raw)
        elif ref not in wanted:
            wanted.append(ref)
    if not wanted and not bad:
        return CriticalPath()

    def state_of(ref: str) -> TaskState:
        if _is_local(ref, local_project):
            found = states.get(ref)
            if found is None:
                return TaskState(UNRESOLVED, "not_resolved")
            if found.state not in STATES:
                raise ValueError(f"unknown task state {found.state!r} for {ref}")
            return found
        if ref in remote:
            status = str(remote[ref] or "")
            _display, blocked = classify_xdep_status(ref, status)
            if not blocked:
                return TaskState(DONE, "", status)
            if not status or status == "NOT_FOUND":
                return TaskState(UNRESOLVED, "unreachable", status)
            return TaskState(OPEN, "", status)
        if ref in pending:
            return TaskState(UNRESOLVED, X_CHECKING)
        return TaskState(UNRESOLVED, X_UNCHECKED)

    def live_depends(ref: str, st: TaskState):
        """The live depends list when it is authoritative, else ``None``."""
        if (_is_local(ref, local_project) and st.state in (OPEN, RELEASED)
                and st.depends is not None):
            # A self-dependency is kept: the picker blocks on it, so the
            # advice must too (see `expand`).
            return list(st.depends)
        return None

    superseded: list = []

    def strong_edges(ref: str, st: TaskState, *, member: bool):
        """``(pred, via, live)`` for every strong edge into ``ref``."""
        edges = []
        live = live_depends(ref, st)
        if live is not None:
            for pred in live:
                edges.append((pred, VIA_DEPENDS, True))
            if member:
                for pred in trail.saved_depends(ref):
                    if pred not in live and (pred, ref) not in superseded:
                        superseded.append((pred, ref))
        elif member:
            for pred in trail.saved_depends(ref):
                edges.append((pred, VIA_DEPENDS, False))
        if member:
            for pred in trail.wave_preds(ref, trail.hard):
                # A predecessor reached by both kinds keeps both edges: they
                # are satisfied by different evidence.
                edges.append((pred, VIA_WAVE, False))
        return edges

    def edge_verdict(pred_state: TaskState, via: str, live: bool):
        """``(satisfied, state, reason)`` of one strong edge."""
        if pred_state.state == DONE:
            if via == VIA_DEPENDS and live and pred_state.reason == REASON_BUNDLE:
                return False, UNRESOLVED, REASON_BUNDLED
            return True, DONE, pred_state.reason
        if pred_state.state == RELEASED:
            if via == VIA_WAVE:
                return False, RELEASED, pred_state.reason
            return True, RELEASED, pred_state.reason
        return False, pred_state.state, pred_state.reason

    landed: dict = {}
    released: dict = {}
    outside: dict = {}
    direct: dict = {}        # node -> [(pred, via, state, reason)]
    relies: dict = {}        # node -> foreign refs that satisfied an edge
    reached: list = []       # members reached by an unsatisfied edge
    dep_reach: set = set()   # reached by depends edges only
    expanded: set = set()

    def expand(ref: str, *, member: bool, by_depends: bool):
        """Evaluate the strong edges into ``ref``; return members to visit."""
        if ref in expanded:
            return []
        expanded.add(ref)
        st = state_of(ref)
        todo = []
        rows = direct.setdefault(ref, [])
        for pred, via, live in strong_edges(ref, st, member=member):
            pred_member = trail.is_member(pred)
            if not member and not pred_member:
                # A non-member highlight reports trail members only, and it
                # is not one itself: its self-dependency is `ait ls`'s to say.
                continue
            if pred == ref:
                # The task lists itself in `depends:`. `ait ls` shows it
                # blocked (the task is not Done), so it is never NEXT here
                # either. An invalid edge: reported, not followed.
                if (ref, via, UNRESOLVED, REASON_SELF) not in rows:
                    rows.append((ref, via, UNRESOLVED, REASON_SELF))
                continue
            pred_state = state_of(pred)
            satisfied, e_state, e_reason = edge_verdict(pred_state, via, live)
            if satisfied:
                if not _is_local(pred, local_project):
                    relies.setdefault(ref, set()).add(pred)
                bucket = landed if pred_state.state == DONE else released
                bucket.setdefault(pred, pred_state.reason)
                continue
            if (pred, via, e_state, e_reason) not in rows:
                rows.append((pred, via, e_state, e_reason))
            if e_reason == REASON_BUNDLED and pred_state.state == DONE:
                landed.setdefault(pred, pred_state.reason)
                continue
            if not pred_member:
                outside.setdefault(pred, (pred_state.state, pred_state.reason))
                continue
            if pred not in reached:
                reached.append(pred)
            depends_only = by_depends and via == VIA_DEPENDS
            if depends_only:
                dep_reach.add(pred)
            todo.append((pred, depends_only))
        return todo

    members = [r for r in wanted if trail.is_member(r)]
    strangers = [r for r in wanted if not trail.is_member(r)]

    queue = []
    for ref in members:
        if state_of(ref).state != DONE:
            queue.extend(expand(ref, member=True, by_depends=True))
    not_in_trail = []
    for ref in strangers:
        st = state_of(ref)
        not_in_trail.append((ref, st.state, st.reason))
        if st.state in (OPEN, RELEASED):
            queue.extend(expand(ref, member=False, by_depends=True))
    for raw in bad:
        not_in_trail.append((raw, UNRESOLVED, "bad_ref"))
    while queue:
        ref, by_depends = queue.pop(0)
        if ref in expanded:
            if by_depends and ref not in dep_reach:
                dep_reach.add(ref)
            continue
        if state_of(ref).state == DONE:
            continue
        queue.extend(expand(ref, member=True, by_depends=by_depends))

    # A node first reached through a wave edge can later be reached through a
    # depends-only chain: propagate so `via` does not depend on visit order.
    changed = True
    while changed:
        changed = False
        for ref in list(dep_reach) + members + strangers:
            for pred, via, _s, _r in direct.get(ref, ()):
                if (via == VIA_DEPENDS and pred in reached
                        and pred not in dep_reach):
                    dep_reach.add(pred)
                    changed = True

    path_refs = [r for r in reached if r not in members]
    on_path = set(path_refs)
    # A released task reached by an unsatisfied wave edge too (or highlighted
    # itself) is reported once, as a path / highlighted node.
    for ref in list(released):
        if ref in on_path or ref in members:
            released.pop(ref)

    cross_repo: list = []
    checking: set = set()
    rechecking_keys: set = set()

    def xdep_rows(ref: str, st: TaskState):
        rows = []
        if not _is_local(ref, local_project) or st.state != OPEN:
            return rows
        for key in st.xdeps or ():
            if key in remote:
                status = str(remote[key] or "")
                _d, blocked = classify_xdep_status(key, status)
                rows.append((ref, key, status or "UNREACHABLE", blocked))
            elif key in pending:
                checking.add(key)
                rows.append((ref, key, X_CHECKING, True))
            else:
                rows.append((ref, key, X_UNCHECKED, True))
        return rows

    def readiness_of(ref: str, st: TaskState, xrows):
        if st.state == DONE:
            return R_LANDED
        if st.state == RELEASED:
            return R_RELEASED
        if st.state == UNRESOLVED:
            return R_UNRESOLVED
        if st.state != OPEN:
            raise ValueError(f"cannot classify state {st.state!r} of {ref}")
        if direct.get(ref) or any(row[3] for row in xrows):
            return R_BLOCKED
        if not _is_local(ref, local_project):
            return R_UNVERIFIED
        if st.status == "Implementing":
            return R_IN_PROGRESS
        if st.status == "Ready":
            return R_NEXT
        return R_ON_HOLD

    def relies_on_recheck(ref: str, st: TaskState, xrows) -> bool:
        keys = {row[1] for row in xrows}
        keys.update(relies.get(ref, ()))
        if not _is_local(ref, local_project):
            keys.add(ref)
        hit = {k for k in keys if k in remote and k in pending}
        rechecking_keys.update(hit)
        return bool(hit)

    node_x: dict = {}
    node_ready: dict = {}
    node_recheck: dict = {}
    for ref in members + path_refs:
        st = state_of(ref)
        xrows = xdep_rows(ref, st)
        node_x[ref] = xrows
        cross_repo.extend(xrows)
        ready = readiness_of(ref, st, xrows)
        if ready not in READINESS:
            raise ValueError(f"unknown readiness {ready!r} for {ref}")
        node_ready[ref] = ready
        node_recheck[ref] = relies_on_recheck(ref, st, xrows)
        if not _is_local(ref, local_project) and st.reason == X_CHECKING:
            checking.add(ref)

    blocked_by: list = []
    for ref in members + path_refs:
        if node_ready[ref] != R_BLOCKED:
            continue
        rows = direct.get(ref, ())
        if not rows and not any(row[3] for row in node_x[ref]):
            raise AssertionError(f"{ref} is blocked without a blocker")
        for pred, via, e_state, e_reason in rows:
            blocked_by.append((ref, pred, via, e_state, e_reason))
    for ref in strangers:
        for pred, via, e_state, e_reason in direct.get(ref, ()):
            blocked_by.append((ref, pred, via, e_state, e_reason))

    def via_of(ref: str) -> str:
        return VIA_DEPENDS if ref in dep_reach else VIA_WAVE

    def transitive(ref: str) -> tuple:
        out = []
        seen = {ref}
        stack = [ref]
        while stack:
            cur = stack.pop(0)
            for row in node_x.get(cur, ()):
                if row[3]:
                    item = (row[1], VIA_XDEP,
                            UNRESOLVED if row[2] in (X_CHECKING, X_UNCHECKED,
                                                     "UNREACHABLE", "NOT_FOUND")
                            else OPEN, row[2])
                    if item not in out:
                        out.append(item)
            for pred, via, e_state, e_reason in direct.get(cur, ()):
                if pred == cur:
                    item = (pred, via, e_state, e_reason)   # self-dependency
                    if item not in out:
                        out.append(item)
                    continue
                if pred in seen:
                    continue
                seen.add(pred)
                shown = via_of(pred) if pred in reached else via
                out.append((pred, shown, e_state, e_reason))
                if pred in reached:
                    stack.append(pred)
        return tuple(out)

    highlighted = []
    for ref in members:
        st = state_of(ref)
        highlighted.append(HighlightNode(
            ref=ref, waves=trail.waves_of(ref), state=st.state,
            reason=st.reason,
            blockers=() if st.state == DONE else transitive(ref),
            readiness=node_ready[ref], status=st.status,
            rechecking=node_recheck[ref]))
    path = []
    for ref in sorted(path_refs, key=trail.sort_key):
        st = state_of(ref)
        path.append(PathNode(
            ref=ref, waves=trail.waves_of(ref), state=st.state,
            reason=st.reason, via=via_of(ref), readiness=node_ready[ref],
            status=st.status, rechecking=node_recheck[ref]))

    # Advisory: backward closure over strong + weak edges, minus everything
    # already reported. Done predecessors need no attention and are left out.
    core = set(members) | on_path
    advisory: list = []
    seen = set(core)
    stack = [r for r in members + path_refs if state_of(r).state != DONE]
    while stack:
        cur = stack.pop(0)
        st = state_of(cur)
        preds = [p for p, _v, _l in strong_edges(cur, st, member=True)]
        preds += trail.adv_rel.get(cur, [])
        preds += trail.wave_preds(cur, trail.soft)
        for pred in preds:
            if pred in seen or not trail.is_member(pred):
                continue
            seen.add(pred)
            pst = state_of(pred)
            if pst.state == DONE:
                continue
            advisory.append(pred)
            stack.append(pred)
    advisory_rows = []
    for ref in sorted(advisory, key=trail.sort_key):
        st = state_of(ref)
        advisory_rows.append((ref, trail.waves_of(ref), st.state, st.reason))

    unresolved = []
    for ref in members + path_refs:
        st = state_of(ref)
        if st.state == UNRESOLVED:
            unresolved.append((ref, st.reason))
    for ref, (o_state, o_reason) in outside.items():
        if o_state == UNRESOLVED:
            unresolved.append((ref, o_reason))

    order = {ref: i for i, ref in enumerate(members)}
    next_actionable = sorted(
        (r for r in members + path_refs if node_ready[r] == R_NEXT),
        key=trail.sort_key)

    return CriticalPath(
        highlighted=tuple(sorted(highlighted,
                                 key=lambda n: (trail.sort_key(n.ref),
                                                order[n.ref]))),
        path=tuple(path),
        advisory=tuple(advisory_rows),
        landed=tuple((r, trail.waves_of(r), landed[r])
                     for r in sorted(landed, key=trail.sort_key)),
        released=tuple((r, trail.waves_of(r), released[r])
                       for r in sorted(released, key=trail.sort_key)),
        outside=tuple((r,) + outside[r]
                      for r in sorted(outside, key=_ref_key)),
        cross_repo=tuple(sorted(cross_repo,
                                key=lambda row: (trail.sort_key(row[0]),
                                                 _ref_key(row[1])))),
        not_in_trail=tuple(not_in_trail),
        next_actionable=tuple(next_actionable),
        unresolved=tuple(sorted(unresolved, key=lambda u: _ref_key(u[0]))),
        superseded=tuple(sorted(
            ((s, t) for s, t in superseded if t in core or t in strangers),
            key=lambda e: (_ref_key(e[1]), _ref_key(e[0])))),
        blocked_by=tuple(sorted(
            blocked_by, key=lambda e: (trail.sort_key(e[0]),
                                       trail.sort_key(e[1])))),
        rechecking=tuple(sorted(rechecking_keys, key=_ref_key)),
        checking=tuple(sorted(checking, key=_ref_key)),
    )
