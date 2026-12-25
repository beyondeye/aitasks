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

import asyncio
import os
import re
import sys
from pathlib import Path
from typing import Callable, NamedTuple, Sequence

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
from textual.widgets import Markdown, Static  # noqa: E402

from frozen_drop_line import ProcessingLine  # noqa: E402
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

#: One colour per kind, shared by the root counts, the record status line and
#: the detail view, so a state reads the same wherever it appears. ``gone`` is
#: a hex literal (CSS dodgerblue): Textual rejects Rich's ``bright_blue`` and
#: drops the whole span, and CSS ``blue`` is too dark on the dark card.
KIND_STYLE = {"open": "bold green", "exited": "bold yellow",
              "gone": "bold #1e90ff", "stranded": "bold red",
              "survivor": "bold magenta"}
_ERROR_STYLE = "bold red"

#: What each kind means, for the detail view.
KIND_MEANING = {
    "open": "the viewer window is open",
    "exited": "the viewer process died; its window is still there, and Open "
              "restarts it in place",
    "gone": "the viewer window is closed; Open brings it back",
    "stranded": "a viewer from an earlier failed open is still running; Open "
                "adopts it",
    "survivor": "an agent an earlier restore left running, not a viewer; it "
                "cannot be opened or closed from here",
}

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

    Read by :func:`load_task_bodies` — the same task-only source as the
    detail view's description, so the list and the detail cannot disagree —
    in one batch per repository: each task is read once, and each archive
    bundle at most once however many of its tasks are frozen.
    Blocking file I/O: call it off the UI thread.
    """
    wanted: dict[str, tuple[str, list[str]]] = {}
    for rec in records:
        if rec.task_id and rec.root:
            root, ids = wanted.setdefault(canonical(rec.root), (rec.root, []))
            ids.append(rec.task_id)
    loaded: dict[tuple[str, str], str] = {}
    for key, (root, ids) in wanted.items():
        try:
            bodies = load_task_bodies(root, ids)
        except Exception:  # noqa: BLE001 - a title is decoration
            bodies = {}
        for tid in ids:
            found = bodies.get(str(tid).lstrip("t"))
            loaded[(key, tid)] = found.title if found is not None else ""
    return {rec.id: (loaded.get((canonical(rec.root), rec.task_id), "")
                     if rec.task_id and rec.root else "")
            for rec in records}


class TaskBody(NamedTuple):
    """A task description lookup: ``state`` is ``ok`` (``text`` is the body,
    ``title`` its title), ``missing`` (no task file anywhere) or
    ``unreadable`` (``text`` says why)."""
    state: str
    text: str
    title: str = ""


_TASK_ID_RE = re.compile(r"(\d+)(?:_(\d+))?")


def task_title(body: str, filename: str, task_id: str) -> str:
    """The body's first ``# `` heading, else the file name without its
    ``t<id>_`` prefix and ``.md`` (``t42_fix_parser.md`` -> ``fix parser``) —
    the monitor's rule (``TaskInfoCache``), with a child's id stripped whole."""
    for line in body.splitlines():
        stripped = line.strip()
        if stripped.startswith("# ") and stripped[2:].strip():
            return stripped[2:].strip()
    stem = filename[:-3] if filename.endswith(".md") else filename
    prefix = f"t{task_id}_"
    rest = stem[len(prefix):] if stem.startswith(prefix) else stem
    return rest.replace("_", " ").strip()


def _body_of(data: bytes, where: str, task_id: str) -> TaskBody:
    """Strict UTF-8, newlines normalized, then the frontmatter: a file that
    fails to decode or parse is ``unreadable``, never a description with
    replacement characters."""
    import dep_resolution

    try:
        raw = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        return TaskBody("unreadable", f"{where}: not UTF-8 ({exc})")
    # What text-mode reading does, which the frontmatter parser expects: a
    # CRLF (or CR) file is a valid task.
    raw = raw.replace("\r\n", "\n").replace("\r", "\n")
    try:
        parsed = dep_resolution.parse_frontmatter_checked(raw)
    except dep_resolution.FrontmatterError as exc:
        return TaskBody("unreadable", f"{where}: {exc}")
    if parsed is None:
        return TaskBody("unreadable", f"{where}: no usable frontmatter block")
    body = parsed[1]
    return TaskBody("ok", body, task_title(body, where, task_id))


def load_task_body(root: str, task_id: str) -> TaskBody:
    """One task's description: :func:`load_task_bodies` for one id."""
    tid = str(task_id).lstrip("t")
    return load_task_bodies(root, [tid]).get(
        tid, TaskBody("unreadable", f"not a task id: {task_id}"))


def load_task_bodies(root: str,
                     task_ids: Sequence[str]) -> dict[str, TaskBody]:
    """``{task id: TaskBody}`` — each task's description, frontmatter excluded.

    Reads only task files, never plans, so a broken plan cannot hide a good
    description. Looks where a task can be, in this order: the active
    directory, a loose archived file, then its archive bundle — and ids that
    share a bundle share ONE read of it
    (``archive_iter.find_bundled_markdown_by_ids``).

    **A failure at a location blocks every later one**: when a location could
    not be searched or read, a lower-priority copy (a stale archive of a live
    task, say) is not the answer, and the task is ``unreadable`` with the
    reason — the rule ``trail_links`` applies to the same lookups. A file that
    cannot be decoded as UTF-8 or parsed is ``unreadable`` too, never an empty
    or mangled description, and never ``missing``.

    Blocking file I/O: call it off the UI thread.
    """
    import archive_iter

    tasks = Path(root) / "aitasks"
    archived = tasks / "archived"
    out: dict[str, TaskBody] = {}
    pending: list[str] = []
    for tid in dict.fromkeys(str(t).lstrip("t") for t in task_ids):
        match = _TASK_ID_RE.fullmatch(tid)
        if not match:
            out[tid] = TaskBody("unreadable", f"not a task id: {tid}")
            continue
        parent, child = match.groups()
        errors: list[str] = []
        answer = None
        for base in (tasks, archived):
            directory = base / f"t{parent}" if child else base
            for path in sorted(archive_iter.checked_glob(
                    directory, f"t{tid}_*.md", errors)):
                if not child and archive_iter._is_child_filename(path.name):
                    continue
                try:
                    data = path.read_bytes()
                except FileNotFoundError:
                    continue  # moved between the glob and the read
                except OSError as exc:
                    errors.append(f"{path.name}: {exc}")
                    continue
                answer = _body_of(data, path.name, tid)
                break
            if answer is not None or errors:
                break
        if errors:
            out[tid] = TaskBody("unreadable",
                                "could not search: " + "; ".join(errors))
        elif answer is not None:
            out[tid] = answer
        else:
            pending.append(tid)
    if pending:
        try:
            bundled = archive_iter.find_bundled_markdown_by_ids(
                pending, archived, raw=True)
        except Exception as exc:  # noqa: BLE001 - only these tasks are lost
            # The reader reports what it knows to fail; anything else it
            # raises must not take the active and loose answers with it.
            bundled = archive_iter.BundledLookup(
                {}, {tid: [f"archive read failed: {exc}"] for tid in pending})
        for tid in pending:
            if tid in bundled.errors:
                out[tid] = TaskBody("unreadable", "could not search: "
                                    + "; ".join(bundled.errors[tid]))
            elif tid in bundled.found:
                name, data = bundled.found[tid]
                out[tid] = _body_of(data, name, tid)
            else:
                out[tid] = TaskBody("missing", "")
    return out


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


# --- detail text -------------------------------------------------------------------


def kind_text(kind: str) -> Text:
    """The kind's display word in its colour."""
    return Text(KIND_LABEL.get(kind, kind), style=KIND_STYLE.get(kind, "bold"))


def root_counts_text(root: CensusRoot) -> Text:
    """``1 open · 1 exited · 0 closed …``: each count bold in its kind's
    colour, a zero count dim. Stranded, survivor and unreadable appear only
    when non-zero."""
    opened, exited, closed, stranded, survivor = root.counts
    parts: list[tuple[int, str, str]] = [
        (opened, "open", KIND_STYLE["open"]),
        (exited, "exited", KIND_STYLE["exited"]),
        (closed, "closed", KIND_STYLE["gone"]),
    ]
    if stranded:
        parts.append((stranded, "stranded", KIND_STYLE["stranded"]))
    if survivor:
        parts.append((survivor, "survivor", KIND_STYLE["survivor"]))
    if root.errors:
        parts.append((len(root.errors), "unreadable", _ERROR_STYLE))
    out = Text()
    for i, (n, word, style) in enumerate(parts):
        if i:
            out.append(" · ", style="dim")
        if n:
            out.append(str(n), style=style)
            out.append(f" {word}")
        else:
            out.append(f"{n} {word}", style="dim")
    return out


def repo_count_text(known: int, unknown: int) -> str:
    """``2 repos``, or ``≥2 repos`` when the total also counts records whose
    root cannot be printed: their repository may or may not be one of those
    listed, so the listed count is only a floor (never ``0``)."""
    if not unknown:
        return f"{known} repo" + ("" if known == 1 else "s")
    floor = max(known, 1)
    return f"≥{floor} repo" + ("" if floor == 1 else "s")


def not_selectable_reason(rec: CensusRecord, current_root: str) -> str:
    """``""`` when ``rec`` can be marked, else why not."""
    if not root_actionable(rec.root_state, rec.root, current_root):
        return (f"its repository is {rec.root_state}; only registered "
                "repositories and this one can be acted on")
    if rec.kind == "survivor":
        return "it is a survivor, not a viewer"
    return ""


def record_heading(rec: CensusRecord, title: str) -> str:
    """The detail view's heading for ``rec`` with task title ``title``."""
    if rec.task_id:
        return f"t{rec.task_id}" + (f" {title}" if title else "")
    return rec.window or rec.id


def title_text(title: str) -> Text:
    """The detail's Title value: italic, or a dim dash when there is none."""
    return Text(title or "—", style="italic" if title else "dim")


def record_detail(rec: CensusRecord, title: str, short_id: str,
                  current_root: str) -> tuple[str, list[tuple[str, Text]]]:
    """``(heading, [(label, value)])`` for the detail view of one record."""
    heading = record_heading(rec, title)
    viewer = kind_text(rec.kind)
    meaning = KIND_MEANING.get(rec.kind)
    if meaning:
        viewer.append(f" — {meaning}")
    record = Text(rec.id)
    if short_id and short_id != rec.id:
        record.append(f"  (#{short_id} in the list)", style="dim")
    reason = not_selectable_reason(rec, current_root)
    fields = [
        ("Task", Text(f"t{rec.task_id}" if rec.task_id else "none",
                      style="" if rec.task_id else "dim")),
        ("Title", title_text(title)),
        ("Viewer", viewer),
        ("Frozen at", Text(rec.frozen_at or "—")),
        # The name saved with the record: a reopen picks another when that
        # name is taken, so it is not necessarily the live viewer's window.
        ("Recorded window", Text(rec.window or "—")),
        # Read live from the viewer that claims the record (open / exited).
        ("Viewer pane", Text(rec.pane if _PANE_RE.fullmatch(rec.pane or "")
                             else "none")),
        ("Repository", Text(rec.root_label or rec.root_name or rec.root)),
        ("Path", Text(rec.root)),
        ("Record id", record),
        ("Actions", Text(f"cannot be marked: {reason}", style="dim")
         if reason else Text("can be marked to open or close its viewer")),
    ]
    return heading, fields


def error_detail(rid: str, reason: str, short_id: str,
                 root: "CensusRoot | None",
                 ) -> tuple[str, list[tuple[str, Text]]]:
    """``(heading, [(label, value)])`` for a record the census could not read."""
    record = Text(rid)
    if short_id and short_id != rid:
        record.append(f"  (#{short_id} in the list)", style="dim")
    fields = [
        ("State", Text("unreadable", style=_ERROR_STYLE)),
        ("Reason", Text(reason)),
        ("Record id", record),
        ("Repository", Text(root.label or root.name or root.root)
         if root is not None else Text("unknown", style="dim")),
    ]
    if root is not None:
        fields.append(("Path", Text(root.root)))
    fields.append(("Actions", Text("cannot be marked: the census could not "
                                   "read this record", style="dim")))
    return f"#{short_id or rid} · unreadable", fields


def root_detail(root: CensusRoot,
                current_root: str) -> tuple[str, list[tuple[str, Text]]]:
    """``(heading, [(label, value)])`` for the detail view of one repository."""
    actionable = root_actionable(root.state, root.root, current_root)
    # The list's own rule: the root takes a mark only when one of its records
    # does (``FrozenFleetModal._root_selectable_ids``).
    markable = any(record_selectable(rec, current_root)
                   for rec in root.records)
    if not actionable:
        actions = Text("not selectable: only registered repositories and "
                       "this one can be acted on", style="dim")
    elif not markable:
        actions = Text("nothing to mark: none of its records is a viewer "
                       "that can be opened or closed", style="dim")
    else:
        actions = Text("its viewers can be opened or closed from here")
    fields = [
        ("Path", Text(root.root)),
        ("State", Text(root.state,
                       style="" if root.state == "ok" else _ERROR_STYLE)),
        ("Viewers", root_counts_text(root)),
        ("Actions", actions),
    ]
    for rid, reason in root.errors:
        fields.append(("Unreadable", Text(f"{rid}: {reason}", style="dim")))
    return root.label or root.name or root.root, fields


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
_HELP_FULL = ("[b]Space[/] mark  [b]Enter[/] details  [b]a[/] all  "
              "[b]o[/] open  [b]c[/] close  [b]r[/] reload  [b]q[/] back")
_HELP_COMPACT = ("[b]Space[/] mark  [b]Enter[/] details\n"
                 "[b]a[/] all  [b]o[/] open  [b]c[/] close\n"
                 "[b]r[/] reload  [b]q[/] back")


class _FleetRow(Static):
    """One row of :class:`FrozenFleetModal`, exactly :attr:`LINES` lines high.

    Every row takes focus, so ``Enter`` can show the detail of any of them;
    ``selectable`` alone says whether it can be MARKED (Space), and the
    dispatch re-checks that on its own (:func:`plan_dispatch`). An inert row is
    muted and shows no mark box. Rendered as ``rich.text.Text`` built
    from plain strings: window names, task titles and roots are user text and
    never reach the markup parser. Each line is clipped to the row's measured
    width, so a row is always exactly :attr:`LINES` lines.
    """

    LINES = 2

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
        self.can_focus = True
        self.set_class(not selectable, "-inert")

    def lines(self) -> tuple[Text, ...]:
        raise NotImplementedError

    def render(self) -> Text:
        lines = self.lines()
        width = self.content_size.width
        out = Text()
        for i, line in enumerate(lines):
            if width > 0 and cell_len(line.plain) > width:
                line = _clip_text(line, width)
            out.append_text(line)
            if i < len(lines) - 1:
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
        elif event.key == "enter":
            self._owner.show_detail(self)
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
    # A band behind each repository, so a group's start stands out from its
    # records. Its own DEFAULT_CSS: a base class's is scoped to that class.
    DEFAULT_CSS = """
    _FleetRootRow { background: $boost; }
    _FleetRootRow:focus { background: $accent 30%; }
    """

    def __init__(self, owner: "FrozenFleetModal", root: CensusRoot,
                 selectable: bool, actionable: bool) -> None:
        super().__init__(owner, selectable)
        self.root = root
        self.actionable = actionable

    def lines(self) -> tuple[Text, Text]:
        root = self.root
        if not self.actionable:
            first = Text("  ", style="dim")
            self._append_label(first, style="bold dim")
            second = Text("   ", style="dim")
            second.append(root.state, style="red")
            second.append(" — not selectable")
            return first, second
        first = Text()
        if self.selectable:
            first.append_text(_mark(self._owner.root_marked(root)))
            first.append(" ")
        else:
            first.append("  ")
        self._append_label(first, style="bold")
        second = Text("   ")
        second.append_text(root_counts_text(root))
        return first, second

    def _append_label(self, line: Text, *, style: str) -> None:
        """This root's header, as the modal made it distinct at this width
        (:func:`visible_root_headers`)."""
        width = self.content_size.width
        budget = width - line.cell_len if width > 0 else None
        line.append(self._owner.root_header(self.root, budget), style=style)


class _FleetRecordRow(_FleetRow):
    """Three lines: who (task and record id), the task title, the viewer state.

    The title has a line of its own so a 40-column row never trades it for the
    state. Two records of one task in one window differ only in record id and
    freeze time, so both sit at the left of their lines, before anything a
    clip could take: ``  ✓ t2462_3  #7f3a`` and ``    stranded · 12-15
    08:00Z · <window>`` — 27 cells before the window, inside the 30-cell row
    at 40 columns. A record without a task leads with its id and puts the
    window name, which can be any length, after it: ``  ✓ #7f3a  <window>``.
    """

    LINES = 3

    DEFAULT_CSS = """
    _FleetRecordRow { height: 3; }
    """

    def __init__(self, owner: "FrozenFleetModal", rec: CensusRecord,
                 title: str, selectable: bool, short_id: str) -> None:
        super().__init__(owner, selectable)
        self.record = rec
        self.title = title
        self.short_id = short_id

    def lines(self) -> tuple[Text, Text, Text]:
        rec = self.record
        base = "" if self.selectable else "dim"
        first = Text("  ", style=base)
        if self.selectable:
            first.append_text(_mark(self._owner.is_selected(rec.id)))
            first.append(" ")
        else:
            first.append("  ")
        if rec.task_id:
            first.append(f"t{rec.task_id}", style="bold")
            first.append(f"  #{self.short_id}", style="dim")
        else:
            first.append(f"#{self.short_id}", style="bold")
            if rec.window:
                first.append(f"  {rec.window}", style="dim")

        second = Text("    ", style=base)
        if self.title:
            second.append(self.title, style="italic")
        else:
            second.append("no task" if not rec.task_id else "no title",
                          style="dim italic")

        third = Text("    ", style=base)
        third.append_text(kind_text(rec.kind))
        stamp = short_frozen_stamp(rec.frozen_at)
        if stamp:
            third.append(" · ", style="dim")
            third.append(stamp, style="cyan")
        if rec.window and rec.task_id:
            third.append(" · ", style="dim")
            third.append(rec.window, style="dim")
        return first, second, third


class _FleetErrorRow(_FleetRow):
    def __init__(self, owner: "FrozenFleetModal", rid: str, reason: str,
                 short_id: str, root: "CensusRoot | None") -> None:
        super().__init__(owner, False)
        self.rid = rid
        self.reason = reason
        self.short_id = short_id
        self.root = root

    def lines(self) -> tuple[Text, Text]:
        first = Text("    ")
        first.append(f"#{self.short_id}", style="dim")
        first.append(" · ", style="dim")
        first.append("unreadable", style=_ERROR_STYLE)
        return first, Text(f"    {self.reason}", style="dim italic")


class FrozenDetailModal(GuardedModalScreen):
    """Read-only detail of one census row: a record or a repository.

    Every field in full — the list clips them at 40 columns — and, for a
    record with a task, the task's full description, read by ``body_loader``
    off the UI thread once the dialog is up. ``status_line`` is a record's
    ``Processing`` field; it reads on its own, so a record with no task or no
    task file has it too. It dismisses ``None`` and the
    list puts the focus back on the row it was opened from.
    """

    BINDINGS = [
        Binding("escape", "close", "Close", show=False),
        Binding("q", "close", "Close", show=False),
        Binding("enter", "close", "Close", show=False),
    ]

    DEFAULT_CSS = """
    FrozenDetailModal { align: center middle; }
    #frozen-detail-dialog {
        width: 90%; max-width: 80; min-width: 24; height: 90%;
        background: $surface; border: thick $accent; padding: 0 1;
    }
    /* One line, clipped: an unbounded heading pushed the fields off a 40x20
       screen. The full title is the first field, inside the scroll. */
    #frozen-detail-heading {
        text-style: bold; color: $accent; height: 1;
        text-wrap: nowrap; text-overflow: ellipsis;
    }
    #frozen-detail-fields { height: 1fr; }
    .frozen-detail-label { text-style: bold; color: $text-muted; }
    .frozen-detail-value { padding: 0 0 0 2; }
    #frozen-detail-desc-label { margin: 1 0 0 0; }
    #frozen-detail-desc-status { padding: 0 0 0 2; color: $text-muted; }
    #frozen-detail-desc { margin: 0 0 0 2; }
    #frozen-detail-help { dock: bottom; height: 1; color: $text-muted; }
    """

    def __init__(self, heading: str,
                 fields: Sequence[tuple[str, Text]], *,
                 body_loader: "Callable[[], TaskBody] | None" = None,
                 heading_for: "Callable[[str], str] | None" = None,
                 status_line: "ProcessingLine | None" = None,
                 ) -> None:
        super().__init__()
        self._heading = heading
        self._fields = list(fields)
        self._body_loader = body_loader
        self._status_line = status_line
        #: Heading for a title, to re-head the view from the body's own read.
        self._heading_for = heading_for

    def compose(self) -> ComposeResult:
        with Container(id="frozen-detail-dialog"):
            yield Static(Text(self._heading), id="frozen-detail-heading")
            with VerticalScroll(id="frozen-detail-fields"):
                for label, value in self._fields:
                    yield Static(Text(label), classes="frozen-detail-label")
                    yield Static(value, classes="frozen-detail-value",
                                 id="frozen-detail-title"
                                 if label == "Title" else None)
                if self._status_line is not None:
                    yield Static(Text("Processing"),
                                 classes="frozen-detail-label")
                    yield self._status_line
                if self._body_loader is not None:
                    yield Static(Text("Task description"),
                                 classes="frozen-detail-label",
                                 id="frozen-detail-desc-label")
                    yield Static(Text("Loading…", style="italic"),
                                 id="frozen-detail-desc-status")
            yield Static("[b]Enter[/] / [b]q[/] back", id="frozen-detail-help")

    def on_mount(self) -> None:
        if self._body_loader is not None:
            self.run_worker(self._load_body(), name="frozen_detail_body",
                            exit_on_error=False)

    async def _load_body(self) -> None:
        try:
            found = await asyncio.to_thread(self._body_loader)
        except Exception as exc:  # noqa: BLE001 - shown, never raised
            found = TaskBody("unreadable", str(exc))
        if found.state == "missing":
            self._show_body_status("Task file not found.")
        elif found.state != "ok":
            self._show_body_status(f"Could not read the task: {found.text}")
        else:
            # The list's title came from an earlier read; the description is
            # this one. Re-title from it, so both describe the same file.
            self._retitle(found.title)
            if not found.text.strip():
                self._show_body_status("The task has no description.")
            else:
                await self._show_body(found.text)

    def _retitle(self, title: str) -> None:
        for widget in self.query("#frozen-detail-title"):
            widget.update(title_text(title))
        if self._heading_for is not None:
            self._heading = self._heading_for(title)
            for widget in self.query("#frozen-detail-heading"):
                widget.update(Text(self._heading))

    def _status_widget(self) -> "Static | None":
        found = list(self.query("#frozen-detail-desc-status"))
        return found[0] if found else None

    def _show_body_status(self, text: str) -> None:
        status = self._status_widget()
        if status is not None:
            status.update(Text(text, style="italic"))

    async def _show_body(self, body: str) -> None:
        status = self._status_widget()
        if status is None:
            return
        await self.query_one("#frozen-detail-fields", VerticalScroll).mount(
            Markdown(body, id="frozen-detail-desc"), after=status)
        await status.remove()

    def action_close(self) -> None:
        self.dismiss(None)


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

    #: Reads a record's task description (tests stub it).
    _load_task_body = staticmethod(load_task_body)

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
            yield Static(self._header_content(), id="fleet-header")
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
                        yield _FleetErrorRow(self, rid, reason,
                                             self._short_ids.get(rid, rid),
                                             root)
                for rid in self._census.unprintable:
                    yield _FleetErrorRow(self, rid, "root cannot be printed",
                                         self._short_ids.get(rid, rid), None)
            yield Static(_HELP_FULL, id="fleet-help")

    def _header_content(self) -> Content:
        """``Frozen agents  8  in 2 repos`` — the total as a badge."""
        return Content.from_markup(
            "[b $accent]Frozen agents[/] [b reverse $accent] $n [/]"
            " [dim]in $repos[/]",
            n=str(self._census.frozen_count),
            repos=repo_count_text(len(self._census.roots),
                                  len(self._census.unprintable)))

    def _rows(self) -> list[_FleetRow]:
        return list(self.query(_FleetRow))

    def on_mount(self) -> None:
        self._apply_width_tier()
        rows = self._rows()
        if rows:
            rows[0].focus()

    def on_resize(self) -> None:
        self._apply_width_tier()

    def _apply_width_tier(self) -> None:
        _apply_measured_width_tier(self, _FLEET_NARROW_MIN_WIDTH, "fleet-help",
                                   _HELP_FULL, _HELP_COMPACT)

    # -- interaction --------------------------------------------------------------

    def focus_neighbor(self, row: _FleetRow, delta: int) -> None:
        rows = self._rows()
        if row not in rows:
            return
        idx = rows.index(row)
        new_idx = max(0, min(len(rows) - 1, idx + delta))
        if new_idx != idx:
            rows[new_idx].focus()
            rows[new_idx].scroll_visible()

    def show_detail(self, row: _FleetRow) -> None:
        """``Enter`` — the row's full detail. On close the focus goes back to
        ``row``, the row it was opened from, whatever focus did meanwhile."""
        loader = heading_for = status_line = None
        if isinstance(row, _FleetRecordRow):
            rec = row.record
            heading, fields = record_detail(rec, row.title,
                                            row.short_id, self._current_root)
            status_line = self._status_line(rec.id, rec.frozen_at)
            if rec.task_id and rec.root:
                def loader(root=rec.root, task_id=rec.task_id):
                    return self._load_task_body(root, task_id)

                def heading_for(title, rec=rec):
                    return record_heading(rec, title)
        elif isinstance(row, _FleetRootRow):
            heading, fields = root_detail(row.root, self._current_root)
        elif isinstance(row, _FleetErrorRow):
            heading, fields = error_detail(row.rid, row.reason, row.short_id,
                                           row.root)
            status_line = self._status_line(row.rid)
        else:
            return

        def restore(_result: object) -> None:
            if row.is_attached:
                row.focus()
                row.scroll_visible(animate=False)

        self.app.push_screen(
            FrozenDetailModal(heading, fields, body_loader=loader,
                              heading_for=heading_for,
                              status_line=status_line), restore)

    @staticmethod
    def _status_line(rid: str, frozen_at: str = "") -> ProcessingLine:
        """A record's ``Processing`` field. The census is older than this view:
        a record frozen again since reads as changed, not as this row's."""
        return ProcessingLine(rid, expect_frozen_at=frozen_at,
                              id="frozen-detail-processing",
                              classes="frozen-detail-value")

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
