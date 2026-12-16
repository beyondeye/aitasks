"""frozen_fleet_dialog - the ``F`` frozen viewers dialog (t2462_3).

Every frozen agent on this machine, grouped by repository, with the state of
its viewer window (open, exited, closed, stranded). The user marks roots or
records and opens or closes their viewers; the frozen records themselves are
never touched, so a closed viewer comes back with Open.

Two layers in one module:

- a **pure layer** — the census parser, the eligibility rule, the dispatch
  planner, the outcome interpreter and the report text — which never touches
  tmux, the store or a widget, so every decision is unit-testable;
- :class:`FrozenFleetModal`, pure UI: it receives a parsed census and titles,
  and dismisses with a :class:`FleetChoice`. The caller
  (``monitor_shared.AgentMarksMixin``) runs the census, dispatches the batch and
  reports its outcome.

The data source is ``aitask_frozen.sh census --all-roots`` (t2462_1); its wire
format is documented on ``lib/agent_reopen.census``.
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path
from typing import NamedTuple, Sequence

_SCRIPT_DIR = Path(__file__).resolve().parent.parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))
if str(_SCRIPT_DIR / "lib") not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR / "lib"))

from rich.cells import cell_len  # noqa: E402
from rich.text import Text  # noqa: E402
from textual.app import ComposeResult  # noqa: E402
from textual.binding import Binding  # noqa: E402
from textual.containers import Container, VerticalScroll  # noqa: E402
from textual.content import Content  # noqa: E402
from textual.widgets import Static  # noqa: E402

from guarded_dismiss import GuardedModalScreen  # noqa: E402
from mark_glyphs import mark_markup  # noqa: E402
from monitor.monitor_shared import (  # noqa: E402
    _FROZEN_DROP_GRACE, _apply_measured_width_tier, _clip_cells,
    short_frozen_stamp,
)

# --- the census wire ---------------------------------------------------------

#: Census kinds, in ``CENSUS_ROOT`` count order (``agent_reopen.CENSUS_KINDS``).
CENSUS_KINDS = ("open", "exited", "gone", "stranded", "survivor")

#: What the dialog calls each kind. ``gone`` is the engine's word for a record
#: whose viewer window is closed.
KIND_LABEL = {"open": "open", "exited": "exited", "gone": "closed",
              "stranded": "stranded", "survivor": "survivor"}

_PANE_RE = re.compile(r"%[0-9]+")


class CensusRecord(NamedTuple):
    id: str
    kind: str
    pane: str
    window: str
    task_id: str
    frozen_at: str
    root: str
    root_state: str
    root_name: str
    #: The root's display label: its name, disambiguated when another root of
    #: the same census shares that name (see :func:`root_labels`).
    root_label: str = ""


class CensusRoot(NamedTuple):
    state: str
    name: str
    #: ``(open, exited, closed, stranded, survivor)``, as the engine counted.
    counts: tuple[int, ...]
    root: str
    records: tuple[CensusRecord, ...]
    #: Per-id ``CENSUS_ERROR`` lines of this root: ``(id, reason)``.
    errors: tuple[tuple[str, str], ...]
    label: str = ""
    #: :func:`root_tags`' tag — ``""`` unless another root shares the name.
    tag: str = ""


class Census(NamedTuple):
    roots: tuple[CensusRoot, ...]
    #: Ids whose root cannot be printed (``CENSUS_ERROR:<id>|root_unprintable``).
    unprintable: tuple[str, ...]
    #: False when the census as a whole cannot be trusted; ``problem`` says why.
    ok: bool
    problem: str

    @property
    def records(self) -> tuple[CensusRecord, ...]:
        return tuple(rec for root in self.roots for rec in root.records)

    @property
    def frozen_count(self) -> int:
        """Every frozen id the census named: records, errored ids, unprintable."""
        return (sum(len(r.records) + len(r.errors) for r in self.roots)
                + len(self.unprintable))


class FleetChoice(NamedTuple):
    action: str  # "open" | "close" | "reread"
    records: tuple[CensusRecord, ...]


class Target(NamedTuple):
    record: CensusRecord
    argv: tuple[str, ...]


def _bad(problem: str) -> Census:
    return Census((), (), False, problem)


def parse_census(text: str) -> Census:
    """Parse ``census --all-roots`` output; ``ok=False`` when it cannot be trusted.

    Fixed split counts, so a ``|`` inside the root (the last field) survives.
    A census whose every record failed (``tmux_unreachable``) is still a
    well-formed census — those are per-id errors, attached to their root; only
    a ``CENSUS_ERROR:*|…`` line (the store itself) fails the whole read.
    """
    roots: list[dict] = []
    unprintable: list[str] = []
    count: int | None = None
    for line in text.splitlines():
        if not line.strip():
            continue
        if count is not None:
            return _bad("output after CENSUS_COUNT")
        if line.startswith("CENSUS_ROOT:"):
            parts = line[len("CENSUS_ROOT:"):].split("|", 8)
            if len(parts) != 9:
                return _bad("malformed CENSUS_ROOT line")
            try:
                nums = tuple(int(p) for p in parts[2:8])
            except ValueError:
                return _bad("malformed CENSUS_ROOT counts")
            roots.append({"state": parts[0], "name": parts[1],
                          "counts": nums[:5], "root": parts[8],
                          "records": [], "errors": []})
        elif line.startswith("CENSUS:"):
            parts = line[len("CENSUS:"):].split("|", 6)
            if len(parts) != 7:
                return _bad("malformed CENSUS line")
            rid, kind, pane, window, task_id, frozen_at, root = parts
            if not rid:
                return _bad("CENSUS line without an id")
            if kind not in CENSUS_KINDS:
                return _bad(f"unknown census kind {kind!r}")
            if not roots or roots[-1]["root"] != root:
                return _bad("CENSUS line outside its root group")
            group = roots[-1]
            group["records"].append(CensusRecord(
                rid, kind, pane, window, task_id, frozen_at, root,
                group["state"], group["name"]))
        elif line.startswith("CENSUS_ERROR:"):
            body = line[len("CENSUS_ERROR:"):]
            parts = body.split("|", 2)
            if parts[0] == "*":
                reason = parts[1] if len(parts) > 1 else "census failed"
                return _bad(reason)
            if len(parts) == 2 and parts[1] == "root_unprintable" and parts[0]:
                unprintable.append(parts[0])
                continue
            if len(parts) != 3 or not parts[0]:
                return _bad("malformed CENSUS_ERROR line")
            rid, reason, root = parts
            if not roots or roots[-1]["root"] != root:
                return _bad("CENSUS_ERROR line outside its root group")
            roots[-1]["errors"].append((rid, reason))
        elif line.startswith("CENSUS_COUNT:"):
            try:
                count = int(line[len("CENSUS_COUNT:"):])
            except ValueError:
                return _bad("malformed CENSUS_COUNT line")
        else:
            return _bad("unexpected line in census output")
    if count is None:
        return _bad("census output has no CENSUS_COUNT")
    built = tuple(
        CensusRoot(g["state"], g["name"], g["counts"], g["root"],
                   tuple(g["records"]), tuple(g["errors"]))
        for g in roots)
    if count != sum(len(r.records) for r in built):
        return _bad("CENSUS_COUNT does not match the records listed")
    pairs = [(r.name, r.root) for r in built]
    labels = root_labels(pairs)
    tags = root_tags(pairs)
    built = tuple(
        r._replace(label=labels[r.root], tag=tags[r.root],
                   records=tuple(rec._replace(root_label=labels[r.root])
                                 for rec in r.records))
        for r in built)
    return Census(built, tuple(unprintable), True, "")


def root_tags(pairs: Sequence[tuple[str, str]]) -> dict[str, str]:
    """``{root: tag}`` — what tells a root apart from others of the same name.

    Two repositories may share a display name (an unregistered current project
    and a registered one, say). For each colliding root the tag is the part of
    its path that DIFFERS: the path suffix all of them share (usually the name
    itself) is dropped, then the shortest trailing run of what is left that no
    other root of that name has — ``/production/customer-notifications`` and
    ``/prototype/customer-notifications`` tag as ``production`` and
    ``prototype``. A root whose name is unique gets ``""``.
    """
    by_name: dict[str, list[str]] = {}
    for name, root in pairs:
        roots = by_name.setdefault(name, [])
        if root not in roots:
            roots.append(root)
    tags: dict[str, str] = {}
    for name, roots in by_name.items():
        if len(roots) == 1:
            tags[roots[0]] = ""
            continue
        parts = {r: [p for p in r.split("/") if p] for r in roots}
        common = 0
        while all(len(p) > common for p in parts.values()) and len(
                {p[len(p) - 1 - common] for p in parts.values()}) == 1:
            common += 1
        heads = {r: (p[:len(p) - common] if common else p)
                 for r, p in parts.items()}
        longest = max((len(h) for h in heads.values()), default=0)
        chosen = {r: "/".join(h) for r, h in heads.items()}
        for k in range(1, longest + 1):
            tails = {r: "/".join(h[-k:]) for r, h in heads.items()}
            if len(set(tails.values())) == len(roots):
                chosen = tails
                break
        for r in roots:
            tags[r] = chosen[r] or "/"
    return tags


def root_label(name: str, root: str, tag: str) -> str:
    """The display label: ``[tag] name`` on a name collision, else the name.
    The tag leads, so a right-clipped row still shows what differs."""
    shown = name or root
    return f"[{tag}] {shown}" if tag else shown


def root_labels(pairs: Sequence[tuple[str, str]]) -> dict[str, str]:
    """``{root: label}`` — :func:`root_label` over :func:`root_tags`."""
    tags = root_tags(pairs)
    names = {root: name for name, root in pairs}
    return {root: root_label(names[root], root, tag)
            for root, tag in tags.items()}


def short_ids(ids: Sequence[str], minimum: int = 4) -> dict[str, str]:
    """``{id: shortest unique prefix}``, at least ``minimum`` characters.

    The row's distinguishing token: two records of one task in one window
    differ only in id and freeze time, and a clipped 40-column row must still
    tell them apart (git's abbreviated-hash rule).
    """
    unique = list(dict.fromkeys(ids))
    longest = max((len(i) for i in unique), default=minimum)
    for n in range(minimum, longest + 1):
        if len({i[:n] for i in unique}) == len(unique):
            return {i: i[:n] for i in unique}
    return {i: i for i in unique}


def census_readings(census: Census) -> dict[str, str]:
    """Per id: its census kind, or ``error:<reason>``. Absent ids are not keys."""
    readings: dict[str, str] = {}
    for root in census.roots:
        for rec in root.records:
            readings[rec.id] = rec.kind
        for rid, reason in root.errors:
            readings[rid] = f"error:{reason}"
    for rid in census.unprintable:
        readings[rid] = "error:root_unprintable"
    return readings


# --- eligibility and dispatch --------------------------------------------------


def canonical(root: str) -> str:
    return os.path.realpath(root) if root else ""


def root_actionable(state: str, root: str, current_root: str) -> bool:
    """Whether a root's viewers may be opened or closed from here.

    A registered, healthy root (``ok``) always; any other state only when it is
    THIS app's own project — the rule ``_ide_frozen_actionable`` uses. It is the
    only predicate for render, toggle and dispatch, so they cannot disagree.
    """
    if state == "ok":
        return True
    return bool(current_root) and canonical(root) == canonical(current_root)


def record_selectable(rec: CensusRecord, current_root: str) -> bool:
    return (root_actionable(rec.root_state, rec.root, current_root)
            and rec.kind != "survivor")


def plan_dispatch(records: Sequence[CensusRecord], action: str, *,
                  current_root: str, session: str,
                  ) -> tuple[list[Target], list[tuple[CensusRecord, str]]]:
    """``(targets, skipped)`` for opening or closing ``records``' viewers.

    Re-checks eligibility rather than trusting the selection. ``--session`` is
    passed only for this app's own root: a foreign repository's viewer is opened
    in that repository's own session, which the engine resolves itself.
    """
    targets: list[Target] = []
    skipped: list[tuple[CensusRecord, str]] = []
    own = canonical(current_root)
    for rec in records:
        if not record_selectable(rec, current_root):
            skipped.append((rec, "survivor" if rec.kind == "survivor"
                            else "root not actionable"))
            continue
        if action == "open":
            if rec.kind == "open":
                skipped.append((rec, "already open"))
                continue
            argv = ["reopen", rec.id]
            if session and own and canonical(rec.root) == own:
                argv += ["--session", session]
            targets.append(Target(rec, tuple(argv)))
        elif action == "close":
            if rec.kind == "gone":
                skipped.append((rec, "already closed"))
            elif rec.kind == "stranded":
                skipped.append((rec, "stranded — open adopts it"))
            elif not _PANE_RE.fullmatch(rec.pane or ""):
                skipped.append((rec, "viewer pane unknown"))
            else:
                targets.append(Target(
                    rec, ("close", rec.id, "--expect-pane", rec.pane)))
        else:
            raise ValueError(f"unknown fleet action {action!r}")
    return targets, skipped


def expected_kind(action: str) -> str:
    """The census kind a target reads once its dispatch has taken effect."""
    return "open" if action == "open" else "gone"


def fleet_grace(n: int) -> float:
    """How long a batch of ``n`` dispatches is watched before reporting."""
    return min(60.0, _FROZEN_DROP_GRACE + 2.0 * max(0, n))


# --- outcome interpretation ------------------------------------------------------

#: Verdict prefixes. ``moved`` / ``deleted`` / ``not_frozen:<state>`` are
#: terminal; ``pending`` / ``absent_frozen`` / ``transient:<why>`` /
#: ``unknown:<why>`` keep the poll going until the deadline.
TERMINAL = ("moved", "deleted")


def is_terminal(verdict: str) -> bool:
    return verdict in TERMINAL or verdict.startswith("not_frozen:")


def settle(action: str, target_ids: Sequence[str],
           readings: "dict[str, str] | None",
           strict: "tuple[str, dict] | None", *,
           census_problem: str = "") -> dict[str, str]:
    """One poll round's verdict per target id.

    ``readings`` is :func:`census_readings` of this round's census, or ``None``
    when the census could not be read (``census_problem`` says why). ``strict``
    is the ``agent_sessions.read_records_strict(..., require_store=True)``
    answer for the ids the census did not list, or a ``("deadline" |
    "timeout", {})`` marker when there was no time left to read. **Absence from
    the census is never deletion**: the census lists only ``frozen`` records, so
    an absent id is deleted only when a store that was really read and parsed
    lacks it — a missing or blank store file (``"missing"`` / ``"blank"``) is
    no evidence and reads ``unknown``.
    """
    expected = expected_kind(action)
    out: dict[str, str] = {}
    for rid in target_ids:
        if readings is None:
            out[rid] = f"transient:{census_problem or 'census unreadable'}"
            continue
        reading = readings.get(rid)
        if reading is not None:
            if reading == expected:
                out[rid] = "moved"
            elif reading.startswith("error:"):
                out[rid] = f"transient:{reading[len('error:'):]}"
            else:
                out[rid] = "pending"
            continue
        status, recs = strict if strict is not None else ("deadline", {})
        if status == "ok":
            rec = recs.get(rid)
            if rec is None:
                out[rid] = "deleted"
            elif getattr(rec, "state", "") == "frozen":
                out[rid] = "absent_frozen"
            else:
                out[rid] = f"not_frozen:{getattr(rec, 'state', '') or '?'}"
        elif status == "unreadable":
            out[rid] = "unknown:store unreadable"
        elif status == "missing":
            out[rid] = "unknown:sessions store missing"
        elif status == "blank":
            out[rid] = "unknown:sessions store blank"
        elif status == "timeout":
            out[rid] = "unknown:store read timed out"
        else:
            out[rid] = "unknown:no time left to check"
    return out


def nothing_to_do_text(action: str,
                       skipped: Sequence[tuple[CensusRecord, str]]) -> str:
    verb = "open" if action == "open" else "close"
    reasons = _reason_tally([why for _rec, why in skipped])
    return f"Nothing to {verb}" + (f": {reasons}" if reasons else "")


def _reason_tally(reasons: Sequence[str]) -> str:
    counts: dict[str, int] = {}
    for why in reasons:
        counts[why] = counts.get(why, 0) + 1
    return ", ".join(f"{n} {why}" for why, n in counts.items())


def summarize_outcome(action: str, targets: Sequence[Target],
                      skipped: Sequence[tuple[CensusRecord, str]],
                      verdicts: dict[str, str], *,
                      deadline_hit: bool) -> tuple[str, bool]:
    """``(plain text, warn)`` — the batch report toast.

    One headline, then one line per repository. ``warn`` unless every target
    moved and nothing was skipped.
    """
    done = "Opened" if action == "open" else "Closed"
    moved_word = "opened" if action == "open" else "closed"
    n = len(targets)
    k = sum(1 for t in targets if verdicts.get(t.record.id) == "moved")
    lines = [f"{done} {k}/{n} viewer(s)"]
    order: list[str] = []
    per_root: dict[str, dict] = {}

    labels: dict[str, str] = {}

    def slot(rec: CensusRecord) -> dict:
        # Keyed by the canonical ROOT, never by its name: two projects may
        # share a name, and their outcomes must not merge.
        key = canonical(rec.root) or rec.root
        if key not in per_root:
            order.append(key)
            labels[key] = rec.root_label or rec.root_name or rec.root
            per_root[key] = {"moved": 0, "waiting": 0, "unknown": [],
                             "not_frozen": [], "deleted": 0, "skipped": []}
        return per_root[key]

    for t in targets:
        s = slot(t.record)
        v = verdicts.get(t.record.id, "pending")
        if v == "moved":
            s["moved"] += 1
        elif v in ("pending", "absent_frozen"):
            s["waiting"] += 1
        elif v == "deleted":
            s["deleted"] += 1
        elif v.startswith("not_frozen:"):
            s["not_frozen"].append(v.split(":", 1)[1])
        else:  # transient:<why> / unknown:<why>
            s["unknown"].append(v.split(":", 1)[1] if ":" in v else v)
    for rec, why in skipped:
        slot(rec)["skipped"].append(why)

    for key in order:
        s = per_root[key]
        parts = []
        if s["moved"]:
            parts.append(f"{s['moved']} {moved_word}")
        if s["waiting"]:
            parts.append(f"{s['waiting']} not yet moved")
        if s["unknown"]:
            parts.append(f"{len(s['unknown'])} outcome unknown "
                         f"({', '.join(sorted(set(s['unknown'])))})")
        if s["not_frozen"]:
            parts.append(f"{len(s['not_frozen'])} no longer frozen "
                         f"({', '.join(sorted(set(s['not_frozen'])))})")
        if s["deleted"]:
            parts.append(f"{s['deleted']} record no longer exists")
        if s["skipped"]:
            parts.append(f"skipped {_reason_tally(s['skipped'])}")
        lines.append(f"{labels[key]}: {'; '.join(parts)}")
    if deadline_hit and k < n:
        lines.append("Stopped watching after the time limit.")
    warn = not (k == n and not skipped)
    return "\n".join(lines), warn


def resolve_titles(records: Sequence[CensusRecord]) -> dict[str, str]:
    """``{record id: task title}``; ``""`` when there is no task or no title.

    One ``TaskInfoCache`` per root, so each repository's tasks are read from
    that repository. Blocking file I/O: call it off the UI thread.
    """
    from monitor.monitor_core import TaskInfoCache

    caches: dict[str, object] = {}
    titles: dict[str, str] = {}
    for rec in records:
        title = ""
        if rec.task_id and rec.root:
            try:
                cache = caches.get(rec.root)
                if cache is None:
                    cache = caches[rec.root] = TaskInfoCache(Path(rec.root))
                info = cache.get_task_info(rec.task_id)
                title = (info.title if info is not None else "") or ""
            except Exception:  # noqa: BLE001 - a title is decoration
                title = ""
        titles[rec.id] = title
    return titles


def close_confirmation(n: int, own_window: str) -> tuple[str, Content]:
    """``(title, body)`` for the close confirmation.

    ``own_window`` is ``"yes"`` (a selected viewer shares this TUI's window),
    ``"no"`` or ``"unknown"`` (the window could not be read). Short on purpose:
    it must fit ``FreezeConfirmDialog`` at 40×20 with every variant
    (tests/test_frozen_fleet_dialog.py mounts it there). Never a definite
    "this closes too": a managed minimonitor goes only when no other agent
    remains in its window, and a hand-started one never does.
    """
    title = f"Close {n} viewer(s)?"
    body = ("Records are kept; Open in F brings them back. A viewer's "
            "minimonitor closes too unless another agent shares its window. "
            "Hand-started monitors stay.")
    if own_window == "yes":
        body += "\n\nA selected viewer is in this window — this TUI may close."
    elif own_window == "unknown":
        body += "\n\nCould not check this window."
    return title, Content(body)


# --- distinct root headers ---------------------------------------------------------

#: Word boundaries for the differing core of a root path.
_BOUNDARY = "/-_. "


def _common_prefix(paths: Sequence[str]) -> int:
    n = min(len(p) for p in paths)
    i = 0
    while i < n and len({p[i] for p in paths}) == 1:
        i += 1
    return i


def _common_suffix(paths: Sequence[str], prefix: int) -> int:
    n = min(len(p) for p in paths) - prefix
    i = 0
    while i < n and len({p[len(p) - 1 - i] for p in paths}) == 1:
        i += 1
    return i


def _cores(paths: dict[str, str], *, whole_words: bool) -> dict[str, str]:
    """Per root, the part of its path that differs from the others'.

    What lies between the group's common prefix and common suffix. With
    ``whole_words`` the span is widened to word boundaries (``prod`` rather
    than ``rod``), so it reads as a path fragment; without, it starts at the
    first differing character, so a left-anchored clip can never hide it.
    """
    cp = _common_prefix(list(paths.values()))
    cs = _common_suffix(list(paths.values()), cp)
    out: dict[str, str] = {}
    for key, path in paths.items():
        start, end = cp, len(path) - cs
        if whole_words:
            while start > 0 and path[start - 1] not in _BOUNDARY:
                start -= 1
            while end < len(path) and path[end] not in _BOUNDARY:
                end += 1
            out[key] = path[start:end].strip(_BOUNDARY) or "/"
        else:
            out[key] = path[start:end] or "/"
    return out


def visible_root_headers(roots: Sequence[CensusRoot],
                         budget: "int | None") -> dict[str, str]:
    """``{root: header}`` whose first ``budget`` cells are pairwise distinct.

    THE invariant for the dialog's root rows: what the user SEES must tell two
    roots apart, so the check runs on the clipped text, never on the label.
    Every root starts as its name; each round, a group whose visible headers
    still collide is escalated one step, against that group's own paths:

    1. ``‹core› name`` — the differing part of the path, whole words, LEADING
       (``/customer-prod-us-east-1/app`` vs ``…-test-…`` → ``‹prod› app``);
    2. ``‹…core› name`` — the core from the first differing character, so a
       left-anchored clip keeps that character visible;
    3. ``<n>. header`` — the root's census ordinal, unique by construction.

    ``budget`` ``None`` (not laid out yet) compares unclipped headers.
    """
    if not roots:
        return {}
    names = {r.root: (r.name or r.root) for r in roots}
    order = {r.root: i + 1 for i, r in enumerate(roots)}
    heads = dict(names)
    step = {r.root: 0 for r in roots}

    def visible(text: str) -> str:
        return text if budget is None else _clip_cells(text, max(1, budget))

    def core_width() -> "int | None":
        return None if budget is None else max(3, budget // 2)

    for _round in range(len(roots) + 3):
        groups: dict[str, list[str]] = {}
        for r in roots:
            groups.setdefault(visible(heads[r.root]), []).append(r.root)
        clashes = [g for g in groups.values() if len(g) > 1]
        if not clashes:
            return heads
        for group in clashes:
            paths = {k: canonical(k) or k for k in group}
            level = max(step[k] for k in group) + 1
            if level == 1:
                cores = _cores(paths, whole_words=True)
            elif level == 2:
                cores = {k: "…" + c for k, c in
                         _cores(paths, whole_words=False).items()}
            for k in group:
                step[k] = level
                if level >= 3:
                    heads[k] = f"{order[k]}. {heads[k]}"
                    continue
                core = cores[k]
                width = core_width()
                if width is not None:
                    core = _clip_cells(core, width)
                heads[k] = f"‹{core}› {names[k]}"
    return heads


# --- the modal -------------------------------------------------------------------

_FLEET_NARROW_MIN_WIDTH = 44
_HELP_FULL = "Space mark · a all · o open · c close · r reload · q back"
_HELP_COMPACT = "Space mark  a all\no open  c close\nr reload  q back"


class _FleetRow(Static):
    """One two-line row of :class:`FrozenFleetModal`.

    Focusable only when it can be marked. Rendered as ``rich.text.Text`` built
    from plain strings: window names, task titles and roots are user text and
    never reach the markup parser. Each line is clipped to the row's measured
    width, so a row is always exactly two lines.
    """

    DEFAULT_CSS = """
    _FleetRow { height: 2; padding: 0 1; }
    _FleetRow.-inert { color: $text-muted; }
    _FleetRow:focus { background: $accent 30%; }
    _FleetRow:focus:hover { background: $accent 40%; }
    """

    def __init__(self, owner: "FrozenFleetModal", selectable: bool) -> None:
        super().__init__()
        self._owner = owner
        self.selectable = selectable
        self.can_focus = selectable
        self.set_class(not selectable, "-inert")

    def lines(self) -> tuple[Text, Text]:
        raise NotImplementedError

    def render(self) -> Text:
        first, second = self.lines()
        width = self.content_size.width
        out = Text()
        for i, line in enumerate((first, second)):
            if width > 0 and cell_len(line.plain) > width:
                line = _clip_text(line, width)
            out.append_text(line)
            if i == 0:
                out.append("\n")
        return out

    def on_resize(self) -> None:
        self.refresh()

    def on_key(self, event) -> None:
        if event.key == "space":
            if self.selectable:
                self._owner.toggle_row(self)
            event.prevent_default()
            event.stop()
        elif event.key in ("down", "up"):
            self._owner.focus_neighbor(self, 1 if event.key == "down" else -1)
            event.prevent_default()
            event.stop()


def _clip_text(line: Text, width: int) -> Text:
    """``line`` cut to ``width`` cells with an ellipsis, styles kept."""
    clipped = _clip_cells(line.plain, width)
    if clipped == line.plain:
        return line
    keep = clipped[:-1] if clipped.endswith("…") else clipped
    out = line[:len(keep)]
    # `keep` may be shorter than the char prefix when a wide glyph straddled
    # the cut; re-truncate by cells so the row never exceeds `width`.
    while cell_len(out.plain) > max(0, width - 1):
        out = out[:-1]
    out.append("…")
    return out


def _mark(marked: bool) -> Text:
    return Text.from_markup(mark_markup(marked))


class _FleetRootRow(_FleetRow):
    def __init__(self, owner: "FrozenFleetModal", root: CensusRoot,
                 selectable: bool, actionable: bool) -> None:
        super().__init__(owner, selectable)
        self.root = root
        self.actionable = actionable

    def lines(self) -> tuple[Text, Text]:
        root = self.root
        if not self.actionable:
            first = Text("  ", style="dim")
            self._append_label(first, style="dim")
            return (first,
                    Text(f"   {root.state} — not selectable", style="dim"))
        opened, exited, closed, stranded, survivor = root.counts
        bits = [f"{opened} open", f"{exited} exited", f"{closed} closed"]
        if stranded:
            bits.append(f"{stranded} stranded")
        if survivor:
            bits.append(f"{survivor} survivor")
        if root.errors:
            bits.append(f"{len(root.errors)} unreadable")
        first = Text()
        if self.selectable:
            first.append_text(_mark(self._owner.root_marked(root)))
            first.append(" ")
        else:
            first.append("  ")
        self._append_label(first, style="bold")
        return first, Text("   " + " · ".join(bits))

    def _append_label(self, line: Text, *, style: str) -> None:
        """This root's header, as the modal made it distinct at this width
        (:func:`visible_root_headers`)."""
        width = self.content_size.width
        budget = width - line.cell_len if width > 0 else None
        line.append(self._owner.root_header(self.root, budget), style=style)


class _FleetRecordRow(_FleetRow):
    def __init__(self, owner: "FrozenFleetModal", rec: CensusRecord,
                 title: str, selectable: bool, short_id: str) -> None:
        super().__init__(owner, selectable)
        self.record = rec
        self._title = title
        self._short_id = short_id

    def lines(self) -> tuple[Text, Text]:
        rec = self.record
        if rec.task_id:
            label = f"t{rec.task_id} {self._title}".rstrip()
        else:
            label = rec.window or rec.id
        first = Text("  ")
        if self.selectable:
            first.append_text(_mark(self._owner.is_selected(rec.id)))
            first.append(" ")
        else:
            first.append("  ")
        first.append(label)
        # The distinguishing facts come first, the window name last: a 40-column
        # row clips its right edge, and two records of one task in one window
        # differ only in id and freeze time. `closed 7f3a 12-15 08:00Z` is at
        # most 30 cells with the indent — the row's width at 40 columns.
        head = " ".join(p for p in (KIND_LABEL.get(rec.kind, rec.kind),
                                    self._short_id,
                                    short_frozen_stamp(rec.frozen_at)) if p)
        second = Text("    " + head)
        if rec.window:
            second.append(" · " + rec.window)
        return first, second


class _FleetErrorRow(_FleetRow):
    def __init__(self, owner: "FrozenFleetModal", rid: str,
                 reason: str) -> None:
        super().__init__(owner, False)
        self.rid = rid
        self.reason = reason

    def lines(self) -> tuple[Text, Text]:
        return (Text(f"    {self.rid} · unreadable", style="dim"),
                Text(f"    {self.reason}", style="dim"))


class FrozenFleetModal(GuardedModalScreen):
    """Every frozen agent by repository; mark, then open or close viewers.

    Pure UI: dismisses a :class:`FleetChoice` (``open`` / ``close`` with the
    marked records, or ``reread``), or ``None`` on ``q`` / ``escape``. It runs
    nothing itself.
    """

    BINDINGS = [
        Binding("escape", "cancel", "Close", show=False),
        Binding("q", "cancel", "Close", show=False),
        Binding("a", "mark_all", "All", show=False),
        Binding("o", "choose('open')", "Open", show=False),
        Binding("c", "choose('close')", "Close viewers", show=False),
        Binding("r", "reread", "Reload", show=False),
    ]

    DEFAULT_CSS = """
    FrozenFleetModal { align: center middle; }
    #fleet-dialog {
        width: 90%; max-width: 80; min-width: 24; height: 90%;
        background: $surface; border: thick $accent; padding: 0 1;
    }
    #fleet-header { text-style: bold; color: $accent; height: 1; }
    #fleet-list { height: 1fr; }
    #fleet-help { dock: bottom; height: auto; color: $text-muted; }
    """

    def __init__(self, census: Census, titles: dict[str, str], *,
                 current_root: str) -> None:
        super().__init__()
        self._census = census
        self._titles = dict(titles)
        self._current_root = current_root
        self._selected: set[str] = set()
        self._selectable: list[CensusRecord] = [
            rec for rec in census.records
            if record_selectable(rec, current_root)]
        self._selectable_ids = {rec.id for rec in self._selectable}
        self._short_ids = short_ids(
            [rec.id for rec in census.records]
            + [rid for root in census.roots for rid, _why in root.errors]
            + list(census.unprintable))
        self._headers: dict = {}

    def root_header(self, root: CensusRoot, budget: "int | None") -> str:
        """The root row's header at ``budget`` cells, distinct from every other
        root's at the same width — computed once per width for all roots."""
        if budget not in self._headers:
            self._headers[budget] = visible_root_headers(self._census.roots,
                                                         budget)
        return self._headers[budget][root.root]

    # -- state the rows read ----------------------------------------------------

    def is_selected(self, rid: str) -> bool:
        return rid in self._selected

    def _root_selectable_ids(self, root: CensusRoot) -> list[str]:
        return [rec.id for rec in root.records
                if rec.id in self._selectable_ids]

    def root_marked(self, root: CensusRoot) -> bool:
        ids = self._root_selectable_ids(root)
        return bool(ids) and all(i in self._selected for i in ids)

    def selected_records(self) -> tuple[CensusRecord, ...]:
        return tuple(rec for rec in self._census.records
                     if rec.id in self._selected)

    # -- layout -----------------------------------------------------------------

    def compose(self) -> ComposeResult:
        with Container(id="fleet-dialog"):
            yield Static(f"Frozen agents ({self._census.frozen_count})",
                         id="fleet-header", markup=False)
            with VerticalScroll(id="fleet-list"):
                for root in self._census.roots:
                    actionable = root_actionable(root.state, root.root,
                                                 self._current_root)
                    yield _FleetRootRow(
                        self, root,
                        selectable=bool(self._root_selectable_ids(root)),
                        actionable=actionable)
                    for rec in root.records:
                        yield _FleetRecordRow(
                            self, rec, self._titles.get(rec.id, ""),
                            selectable=rec.id in self._selectable_ids,
                            short_id=self._short_ids.get(rec.id, rec.id))
                    for rid, reason in root.errors:
                        yield _FleetErrorRow(self, rid, reason)
                for rid in self._census.unprintable:
                    yield _FleetErrorRow(self, rid, "root cannot be printed")
            yield Static(_HELP_FULL, id="fleet-help", markup=False)

    def _rows(self) -> list[_FleetRow]:
        return list(self.query(_FleetRow))

    def on_mount(self) -> None:
        self._apply_width_tier()
        for row in self._rows():
            if row.selectable:
                row.focus()
                break

    def on_resize(self) -> None:
        self._apply_width_tier()

    def _apply_width_tier(self) -> None:
        _apply_measured_width_tier(self, _FLEET_NARROW_MIN_WIDTH, "fleet-help",
                                   _HELP_FULL, _HELP_COMPACT)

    # -- interaction --------------------------------------------------------------

    def focus_neighbor(self, row: _FleetRow, delta: int) -> None:
        rows = [r for r in self._rows() if r.selectable]
        if row not in rows:
            return
        idx = rows.index(row)
        new_idx = max(0, min(len(rows) - 1, idx + delta))
        if new_idx != idx:
            rows[new_idx].focus()
            rows[new_idx].scroll_visible()

    def toggle_row(self, row: _FleetRow) -> None:
        if isinstance(row, _FleetRootRow):
            ids = self._root_selectable_ids(row.root)
            if ids and all(i in self._selected for i in ids):
                self._selected.difference_update(ids)
            else:
                self._selected.update(ids)
        elif isinstance(row, _FleetRecordRow):
            rid = row.record.id
            if rid in self._selected:
                self._selected.discard(rid)
            elif rid in self._selectable_ids:
                self._selected.add(rid)
        self._refresh_rows()

    def _refresh_rows(self) -> None:
        for row in self._rows():
            row.refresh()

    def action_mark_all(self) -> None:
        if self._selectable_ids and self._selected >= self._selectable_ids:
            self._selected.clear()
        else:
            self._selected = set(self._selectable_ids)
        self._refresh_rows()

    def action_choose(self, action: str) -> None:
        records = self.selected_records()
        if not records:
            self.app.notify("Nothing marked — Space marks a row",
                            severity="warning")
            return
        self.dismiss(FleetChoice(action, records))

    def action_reread(self) -> None:
        self.dismiss(FleetChoice("reread", ()))

    def action_cancel(self) -> None:
        self.dismiss(None)
