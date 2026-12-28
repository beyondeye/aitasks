#!/usr/bin/env python3
"""priority_assess.py - the mechanical half of the priority assessment.

`/aitask-priority` (and any later caller of its two procedures) judges how much a
task matters and asks the user. Everything around that judgement that must come out
the same way every time is here: which tasks are up for assessment, what the project
looks like around them, in which order to ask, and how a confirmed answer is saved.
This module never recommends, ranks or changes a level.

    resolve [--from args|user|conversation] <id>...
    resolve --run <task id>
    facts <id>...
    context <id>...
    order                         (lines on stdin)
    save <id> --shown <token> --priority <level> --reasons <kinds>
                                  (explanation on stdin)

Output is `KEY:value` lines. Fields are separated by `|`; free text is
percent-encoded (%25 %0D %0A %7C). Every answer exits 0, refusals included; 2 is a
malformed call. Runs in the project root (the wrapper's working directory).

`priority_pending.py` keeps assessments as questions for later. It builds on this
module; nothing here may import it.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import subprocess
import sys
from collections import Counter
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

_LIB = os.path.dirname(os.path.abspath(__file__))
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)

from dep_resolution import (ABSENT, FOUND, FrontmatterError,  # noqa: E402
                            LocalDepResolver, _iter_task_files, canonical_dep_id,
                            parse_frontmatter_checked)
from plain_words_store import (created_at_of, enc, normalize_task,  # noqa: E402
                               read_entry, sha256_text)
from priority_state import (PRIORITY_GROUP_FIELDS, PRIORITY_REASONS,  # noqa: E402
                            canonical_reasons, priority_state, quoted_explanation,
                            verified_date)
from task_levels import PRIORITY_LEVELS, PRIORITY_RANK  # noqa: E402
from topic_semantics import parse_task_filename, topic_key  # noqa: E402

TASKS_DIR = "aitasks"
ARCHIVED_DIR = os.path.join(TASKS_DIR, "archived")
UPDATE_SCRIPT = os.path.join(".aitask-scripts", "aitask_update.sh")

#: "Recent" everywhere in `context`.
RECENT_DAYS = 14
#: How long the lists of `context` get. Only the confirmed one may be longer: there a
#: direct relation is never cut, and every assessed task keeps its strongest one.
CONFIRMED_CAP = 20
IN_FLIGHT_CAP = 20
RECENT_CAP = 15
RECENT_LABELS_CAP = 15
BATCH_MAX = 5

#: Relation of another task to an assessed one, strongest first.
RELATIONS = ("direct", "topic", "labels", "none")

TOKEN_PREFIX = "pa1"
TOKEN_RE = re.compile(r"pa1:[0-9a-f]{16}:[0-9a-f]{16}")
FOREIGN_ID_RE = re.compile(r"([A-Za-z0-9][A-Za-z0-9._-]*)#t?([0-9]+(?:_[0-9]+)?)")
ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")

_DATE_FORMAT = "%Y-%m-%d %H:%M"
#: A task without a level is ranked as medium by `ait ls`; so it is here.
_UNSET_LEVEL = "medium"


class UsageError(Exception):
    """A malformed invocation: exit 2."""


def emit(key: str, *fields) -> None:
    print(f"{key}:" + "|".join(enc("" if f is None else f) for f in fields))


# --- tasks ------------------------------------------------------------------

class Task:
    """One task file. `filename` and `metadata` are what topic_semantics reads."""

    def __init__(self, path: str, text: str, metadata: dict):
        self.path = path
        self.text = text
        self.metadata = metadata
        self.filename = os.path.basename(path)
        num, self.title = parse_task_filename(self.filename)
        self.id = num.lstrip("t")
        self.archived = Path(path).is_relative_to(ARCHIVED_DIR)

    @property
    def status(self) -> str:
        return str(self.metadata.get("status") or "")

    @property
    def level(self) -> str:
        return str(self.metadata.get("priority") or "")

    @property
    def state(self) -> str:
        return priority_state(self.metadata)

    @property
    def finished(self) -> bool:
        return self.archived or self.status == "Done"

    @property
    def disposition(self) -> str:
        """`finished` for completed work only. A task archived for another reason
        shows that reason (`obsolete`, `superseded`)."""
        if not self.finished:
            return self.status
        return str(self.metadata.get("archived_reason") or "finished")

    @property
    def open(self) -> bool:
        return not self.finished and self.status != "Folded"

    @property
    def in_flight(self) -> bool:
        return not self.archived and self.status == "Implementing"

    @property
    def labels(self) -> set:
        return set(_as_list(self.metadata.get("labels")))

    @property
    def depends(self) -> set:
        found = {canonical_dep_id(raw) for raw in _as_list(self.metadata.get("depends"))}
        return found - {None}

    @property
    def parent(self) -> str:
        return self.id.split("_", 1)[0] if "_" in self.id else ""

    def date(self, field: str) -> "datetime | None":
        try:
            return datetime.strptime(str(self.metadata.get(field)), _DATE_FORMAT)
        except ValueError:
            return None

    def verified_fields(self) -> tuple:
        when = verified_date(self.metadata)
        return (self.level or "none", self.state,
                when.strftime(_DATE_FORMAT) if when else "")


def _as_list(value) -> list:
    if value is None:
        return []
    return [str(v) for v in value] if isinstance(value, list) else [str(value)]


def _reasons(task: Task) -> str:
    return ",".join(_as_list(task.metadata.get("priority_reasons")))


def _explanation(task: Task) -> str:
    return str(task.metadata.get("priority_explanation") or "")


def _age_days(when: "datetime | None", now: datetime) -> "int | None":
    return None if when is None else max(0, (now - when).days)


def _newest_first(when: "datetime | None") -> float:
    """Sort key; an unknown date comes last."""
    return math.inf if when is None else (datetime.max - when).total_seconds()


def _is_recent(when: "datetime | None", now: datetime) -> bool:
    return when is not None and now - when <= timedelta(days=RECENT_DAYS)


def _load_file(path: str) -> "Task | None":
    """The task, or None when the file cannot be read as one."""
    try:
        text = Path(path).read_text(encoding="utf-8")
        parsed = parse_frontmatter_checked(text)
    except (OSError, UnicodeDecodeError, FrontmatterError):
        return None
    return None if parsed is None else Task(path, text, parsed[0])


def _load_all(paths) -> tuple:
    """``({id: Task}, number of files that could not be read)``."""
    tasks, unreadable = {}, 0
    for path in paths:
        task = _load_file(path)
        if task is None:
            unreadable += 1
        else:
            tasks[task.id] = task
    return tasks, unreadable


def load_active() -> tuple:
    return _load_all(_iter_task_files(TASKS_DIR))


def load_archived() -> tuple:
    """Loose archived files only; old bundles are not opened."""
    return _load_all(_iter_task_files(ARCHIVED_DIR))


def find_task(tid: str) -> tuple:
    """``(Task, "")`` for a task that can still be assessed, else ``(Task or None,
    reason)``. Reads the tree as it is now."""
    found = LocalDepResolver(TASKS_DIR).lookup(tid)
    if found.kind == ABSENT:
        return None, "not_found"
    task = _load_file(found.path) if found.kind == FOUND else None
    if task is None:
        return None, "unreadable"
    if task.archived:
        return task, "archived"
    if task.status == "Folded":
        return task, "folded"
    if task.status == "Done":
        return task, "done"
    if task.status == "Implementing":
        return task, "picked"
    return task, ""


@lru_cache(maxsize=None)
def _local_project_name() -> str:
    import yaml
    try:
        with open(os.path.join(TASKS_DIR, "metadata", "project_config.yaml"),
                  encoding="utf-8") as fh:
            config = yaml.safe_load(fh)
        return str(config["project"]["name"]).strip()
    except (OSError, UnicodeDecodeError, yaml.YAMLError, KeyError, TypeError):
        return ""


def local_id(raw) -> tuple:
    """``(canonical id, "")`` for a task of this project, also when the id names the
    project (`aitasks#12`), else ``(None, reason)``."""
    raw = str(raw).strip()
    tid = canonical_dep_id(raw)
    if tid is not None:
        return tid, ""
    named = FOREIGN_ID_RE.fullmatch(raw)
    if named is None:
        return None, "bad_id"
    if named.group(1) != _local_project_name():
        return None, "other_project"
    return canonical_dep_id(named.group(2)), ""


def _wanted(raws) -> list:
    """Canonical ids, in order, each once. A malformed one is a malformed call."""
    out = []
    for raw in raws:
        tid, why = local_id(raw)
        if why:
            raise UsageError(f"not the id of a task in this project: {raw}")
        if tid not in out:
            out.append(tid)
    return out


# --- resolve ----------------------------------------------------------------

def _emit_selection(source: str, raws, *, collected: bool) -> None:
    """One TASK: or SKIPPED: line per given id.

    `collected` says that a route found these tasks by itself, so two kinds the user
    is not asked about unless they name them are left out: manual checks, and tasks
    whose priority the user already confirmed."""
    emit("SOURCE", source)
    kept = 0
    left_out = Counter()
    seen = set()
    for raw in raws:
        tid, why = local_id(raw)
        if why:
            emit("SKIPPED", str(raw).strip(), why)
            continue
        if tid in seen:
            continue
        seen.add(tid)
        task, why = find_task(tid)
        if why:
            emit("SKIPPED", tid, why)
            continue
        if collected and task.metadata.get("issue_type") == "manual_verification":
            left_out["manual_verification"] += 1
            emit("SKIPPED", tid, "manual_verification", task.title)
            continue
        level, state, when = task.verified_fields()
        if collected and state == "verified":
            left_out["verified"] += 1
            emit("SKIPPED", tid, "verified", level, when, task.title)
            continue
        kept += 1
        emit("TASK", tid, level, state, task.title)
    emit("COUNT", kept, f"manual_verification={left_out['manual_verification']}",
         f"verified={left_out['verified']}")


def _sitrep_store_dir() -> str:
    from sitrep_harvest import STORE_NAME, canonical_root
    return os.path.join(canonical_root(os.getcwd())[0], STORE_NAME)


class BannerRecord(NamedTuple):
    """The `follow-ups created` value of one completion banner, word for word. `none`
    is a value like any other."""
    run: str
    when: float
    name: str
    created: str


def recorded_banners(store_dir: str, run: "str | None" = None) -> list:
    """Every completion banner the harvest kept, or only those of run t<run>."""
    from sitrep_harvest import BANNER_FILE_HEADER, COMPLETE_KIND
    found = []
    sources = os.path.join(store_dir, "sources")
    for name in os.listdir(sources) if os.path.isdir(sources) else ():
        path = os.path.join(sources, name)
        with open(path, "rb") as fh:
            if fh.readline().rstrip(b"\n") != BANNER_FILE_HEADER.encode():
                continue
            text = fh.read().decode("utf-8", "replace")
        fields = dict(line.split("=", 1) for line in text.split("\n") if "=" in line)
        task = fields.get("task", "")
        if (fields.get("kind") == COMPLETE_KIND and "follow-ups created" in fields
                and task.startswith("t") and run in (None, task[1:])):
            found.append(BannerRecord(task[1:], os.path.getmtime(path), name,
                                      fields["follow-ups created"]))
    return found


def banner_ids(created: str) -> list:
    """The ids a `follow-ups created` value lists, as written there."""
    if created.strip() == "none":
        return []
    return [token for token in re.split(r"[,\s]+", created.strip()) if token]


class ItemRecord(NamedTuple):
    """What one item of the sitrep list says about a task of this project."""
    num: int
    run: str        # the run it belongs to, "" when it names none
    tid: str
    evidence: str   # created_line, review or passage_missing


def recorded_items(store_dir: str, store, run: "str | None" = None) -> list:
    """The items that show a run created their task, or only those of run t<run>.

    `created_line`: the item's own retained text shows `Created: <file>` for that very
    task. Belonging to the run is not enough: the store also files the run's own task,
    crash notices and suggestions under it. `review`: the sitrep agent wrote the item
    from a review the user approved, because the harvest had missed the task.
    `passage_missing`: the text that would show it is gone."""
    from sitrep_harvest import created_tasks
    out = []
    for num, entry in sorted(store.contexts.items()):
        item = store.items.get(num)
        origin = dict(entry.origin)
        if item is None or (run is not None and origin.get("task") != f"t{run}"):
            continue
        tid, _ = local_id(item.ref)
        if tid is None:
            continue
        evidence, read = "", 0
        for kind, pointer in entry.sources:
            if kind != "capture":
                continue
            path = os.path.join(store_dir, pointer.split("#", 1)[0])
            try:
                text = Path(path).read_text(encoding="utf-8", errors="replace")
            except FileNotFoundError:
                evidence = "passage_missing"
                continue
            read += 1
            if tid in [created for created, _, _ in created_tasks(text.split("\n"))]:
                evidence = "created_line"
                break
        own_run = origin.get("task", "").removeprefix("t")
        if (evidence != "created_line" and read and own_run != tid
                and item.kind == "task" and item.derived == "agent"
                and origin.get("skill") == "aitask-sitrep"):
            evidence = "review"
        if evidence:
            out.append(ItemRecord(num, own_run, tid, evidence))
    return out


def _resolve_run(raw: str) -> None:
    """The newest banner of the run is its answer, `none` included. Without one, the
    tasks whose creation its items show."""
    from sitrep_harvest import HarvestFailure
    from sitrep_todo import FormatError, load_todo_for_read
    unusable = (FormatError, HarvestFailure, OSError, UnicodeDecodeError)
    run = _wanted([raw])[0]
    try:
        store_dir = _sitrep_store_dir()
        if not os.path.isdir(store_dir):
            emit("NO_RUN", run, "no_store")
            return
        banners = recorded_banners(store_dir, run)
    except unusable as exc:
        emit("NO_RUN", run, "store_unusable", exc)
        return
    created, problem = [], None
    try:
        items = recorded_items(store_dir, load_todo_for_read(store_dir), run)
        created = list(dict.fromkeys(i.tid for i in items if i.evidence == "created_line"))
    except unusable as exc:
        problem = exc
    if not banners:
        if created:
            _emit_selection("created_lines", created, collected=True)
        elif problem is not None:
            emit("NO_RUN", run, "store_unusable", problem)
        else:
            emit("NO_RUN", run, "not_recorded")
        return
    listed = banner_ids(max(banners, key=lambda b: (b.when, b.name)).created)
    _emit_selection("banner", listed, collected=True)
    known = {local_id(token)[0] for token in listed}
    for tid in created:
        if tid not in known:
            emit("NOT_INCLUDED", tid, "created_line")
    if problem is not None:
        emit("EVIDENCE", "created_lines", "unusable", problem)


def cmd_resolve(args) -> None:
    if args.run is not None:
        if args.ids or args.source:
            raise UsageError("--run takes no ids and no --from")
        _resolve_run(args.run)
        return
    if not args.ids:
        raise UsageError("resolve needs task ids or --run")
    source = args.source or "args"
    _emit_selection(source, args.ids, collected=source == "conversation")


# --- facts ------------------------------------------------------------------

def shown_token(task: Task) -> str:
    """What the user's answer is about: this task's priority group and description.

    The first half also covers the creation time, because a child number can be used
    again. The second uses the plain-words store's own normalisation, so a note, a
    gate record or a ticked box does not change it and a rewritten text does."""
    group = [task.id, created_at_of(task.metadata)]
    group += [task.metadata.get(field) for field in PRIORITY_GROUP_FIELDS]
    first = sha256_text(json.dumps(group, default=str, ensure_ascii=False))
    return f"{TOKEN_PREFIX}:{first[:16]}:{sha256_text(normalize_task(task.text))[:16]}"


def assessed_token(task: Task) -> str:
    """What an assessment is about: the `shown_token`, and the tasks this one waits for.
    A stored assessment is valid only while all of it is unchanged."""
    waits_for = sorted(canonical_dep_id(raw) or str(raw).strip()
                       for raw in _as_list(task.metadata.get("depends")))
    return f"{shown_token(task)}:{sha256_text(json.dumps(waits_for))[:16]}"


def _emit_current(task: Task) -> None:
    emit("CURRENT", task.id, *task.verified_fields(), _reasons(task), _explanation(task))
    emit("SHOWN", task.id, shown_token(task))


def cmd_facts(args) -> None:
    wanted = _wanted(args.ids)
    active, unreadable = load_active()
    if unreadable:
        emit("EVIDENCE", "tasks", "partial", f"{unreadable} task files unreadable")
    emit("LEVELS", *PRIORITY_LEVELS)
    for kind, label in PRIORITY_REASONS.items():
        emit("REASON_KIND", kind, label)
    resolver = LocalDepResolver(TASKS_DIR)
    for tid in wanted:
        task, why = find_task(tid)
        if why:
            emit("GONE", tid, why)
            continue
        meta = task.metadata
        emit("TASK", tid, task.path, task.status, meta.get("issue_type"),
             meta.get("followup_kind"), created_at_of(meta), task.title)
        _emit_current(task)
        emit("ASSESSED", tid, assessed_token(task))
        entry = read_entry(os.getcwd(), tid)
        emit("DESCRIPTION", tid, entry.state,
             "refresh" if entry.state == "stale" else "show")
        for dep in sorted(task.depends, key=_id_key):
            found = resolver.lookup(dep)
            other = _load_file(found.path) if found.kind == FOUND else None
            if other is None:
                emit("DEPENDS_ON", tid, dep,
                     "not_found" if found.kind == ABSENT else "unreadable")
            else:
                emit("DEPENDS_ON", tid, *_brief(other))
        for other in _sorted(active.values()):
            if tid in other.depends and other.open:
                emit("NEEDED_BY", tid, *_brief(other))
        root = topic_key(task, active)
        for other in _sorted(active.values()):
            if other.id != tid and other.in_flight and topic_key(other, active) == root:
                emit("SAME_TOPIC", tid, *_brief(other))
        children = [o for o in active.values() if o.parent == tid and o.open]
        if children:
            emit("OPEN_CHILDREN", tid, len(children))


def _id_key(tid: str) -> list:
    return [int(part) for part in tid.split("_")]


def _sorted(tasks) -> list:
    return sorted(tasks, key=lambda t: _id_key(t.id))


def _brief(task: Task) -> tuple:
    """id, status, level, state, confirmed at, title."""
    return (task.id, "archived" if task.archived else task.status,
            *task.verified_fields(), task.title)


# --- context ------------------------------------------------------------------

class Relations:
    """How strongly other tasks relate to the assessed ones."""

    def __init__(self, assessed: list, everything: dict):
        self.assessed = assessed
        self.everything = everything
        self.topic = {a.id: topic_key(a, everything) for a in assessed}
        self.label_use = Counter(l for t in everything.values() for l in t.labels)

    def of(self, one: Task, other: Task) -> tuple:
        """``(index in RELATIONS, label weight)``. A shared label weighs the less
        the more tasks carry it."""
        weight = sum(1 / self.label_use[l] for l in one.labels & other.labels
                     if self.label_use[l])
        if (other.id in one.depends or one.id in other.depends
                or one.parent == other.id or other.parent == one.id):
            return 0, weight
        if topic_key(other, self.everything) == self.topic[one.id]:
            return 1, weight
        return (2 if weight else 3), weight

    def strongest(self, other: Task) -> int:
        return min(self.of(one, other)[0] for one in self.assessed)

    def text(self, other: Task) -> str:
        """`<relation>:<assessed id>` for each relation there is, strongest first."""
        found = [(self.of(one, other)[0], one.id) for one in self.assessed]
        named = [f"{RELATIONS[kind]}:{tid}" for kind, tid in
                 sorted(found, key=lambda f: f[0]) if kind < 3]
        return ",".join(named) or "none"

    def shared_labels(self, other: Task) -> str:
        shared = set().union(*(one.labels & other.labels for one in self.assessed))
        return ",".join(sorted(shared, key=lambda l: (self.label_use[l], l)))

    def select(self, candidates: list, cap: int, when, *,
               flexible: bool = False) -> tuple:
        """``(chosen, Counter per relation of what did not fit)``.

        Each assessed task first gets its strongest one, so one with many matches
        cannot push out the only match of another. Then come the direct relations.
        What is still free is filled in turns, and last with tasks that have no
        relation. `flexible` keeps the first two groups even beyond `cap`; otherwise
        `cap` always holds. `when(task)` is the date to compare: between equally
        strong ones the newer comes first."""
        def strength(other, among):
            kind, weight = min((self.of(one, other) for one in among),
                               key=lambda f: (f[0], -f[1]))
            return kind, -round(weight, 9), _newest_first(when(other))

        def ranked(others, among):
            return sorted(others, key=lambda o: strength(o, among))

        chosen = {}

        def take(other, beyond_cap=False):
            if beyond_cap or len(chosen) < cap:
                chosen.setdefault(other.id, other)

        queues = [ranked((o for o in candidates if self.of(one, o)[0] < 3), [one])
                  for one in self.assessed]
        for queue in queues:
            if queue:
                take(queue[0], flexible)
        for other in ranked((o for o in candidates if self.strongest(o) == 0),
                            self.assessed):
            take(other, flexible)
        while len(chosen) < cap and any(queues):
            for queue in queues:
                while queue and queue[0].id in chosen:
                    queue.pop(0)
                if queue:
                    take(queue.pop(0))
        for other in ranked((o for o in candidates if self.strongest(o) == 3),
                            self.assessed):
            take(other)
        cut = Counter(RELATIONS[self.strongest(o)] for o in candidates
                      if o.id not in chosen)
        return ranked(chosen.values(), self.assessed), cut


def _emit_left_out(kind: str, cut: Counter, not_considered: int = 0, why="") -> None:
    """`CUT:` is only what did not fit into a full list."""
    if cut:
        emit("CUT", kind, *(f"{r}={cut[r]}" for r in RELATIONS if cut[r]))
    if not_considered:
        emit("NOT_LISTED", kind, not_considered, why)


def _days(value) -> str:
    return "unknown" if value is None else f"{value}d"


def _read_directions() -> tuple:
    """``(state, detail, {slug: Direction})``; state is missing, empty, ok or
    unusable."""
    from sitrep_harvest import HarvestFailure
    from sitrep_todo import FormatError, load_todo_for_read
    try:
        store_dir = _sitrep_store_dir()
        if not os.path.isdir(store_dir):
            return "missing", "no sitrep store in this project", {}
        directions = load_todo_for_read(store_dir).directions
    except (FormatError, HarvestFailure, OSError, UnicodeDecodeError) as exc:
        return "unusable", str(exc), {}
    return ("ok" if directions else "empty"), "", directions


def cmd_context(args) -> None:
    now = datetime.now()
    wanted = _wanted(args.ids)
    active, bad_active = load_active()
    archived, bad_archived = load_archived()
    assessed = []
    for tid in wanted:
        if tid in active:
            assessed.append(active[tid])
        else:
            emit("GONE", tid, "archived" if tid in archived else "not_found")
    if not assessed:
        return
    everything = {**archived, **active}
    others = [t for t in everything.values() if t.id not in wanted]
    relations = Relations(assessed, everything)

    confirmed = [t for t in others if t.state == "verified" and t.status != "Folded"]
    in_flight = [t for t in others if t.in_flight]
    recent = [t for t in others if t.disposition == "finished"
              and _is_recent(_finished_at(t), now)]
    unconfirmed = [t for t in others if t.open and not t.in_flight
                   and t.state != "verified"]
    state, detail, directions = _read_directions()
    dated = sum(1 for d in directions.values() if d.freshness != "current")

    emit("SCOPE", f"in_flight={len(in_flight)}", f"finished_{RECENT_DAYS}d={len(recent)}",
         f"confirmed={len(confirmed)}", f"directions={len(directions)}",
         f"directions_not_current={dated}", f"unconfirmed_pending_not_listed={len(unconfirmed)}")
    for kind, bad in (("tasks", bad_active), ("archive", bad_archived)):
        if bad:
            emit("EVIDENCE", kind, "partial", f"{bad} files unreadable")
        else:
            emit("EVIDENCE", kind, "ok")
    emit("EVIDENCE", "directions", state, detail)

    listed_counts = {}
    chosen, cut = relations.select(confirmed, CONFIRMED_CAP,
                                   lambda t: verified_date(t.metadata), flexible=True)
    listed_counts["confirmed"] = len(chosen)
    for t in chosen:
        level, _, confirmed_at = t.verified_fields()
        emit("CONFIRMED", t.id, level, t.disposition, confirmed_at, relations.text(t),
             relations.shared_labels(t), _reasons(t), t.title, _explanation(t))
    _emit_left_out("confirmed", cut)

    current = [t for t in in_flight if relations.strongest(t) <= 1
               or _is_recent(t.date("updated_at"), now)]
    chosen, cut = relations.select(current, IN_FLIGHT_CAP, lambda t: t.date("updated_at"))
    listed_counts["in_flight"] = len(chosen)
    for t in chosen:
        emit("IN_FLIGHT", t.id, t.level or "none", t.state,
             _days(_age_days(t.date("updated_at"), now)),
             relations.text(t), relations.shared_labels(t), t.title)
    _emit_left_out("in_flight", cut, len(in_flight) - len(current),
                   "no direct or topic relation, and no update recorded in the last "
                   f"{RECENT_DAYS} days")

    related = [t for t in recent if relations.strongest(t) < 3]
    chosen, cut = relations.select(related, RECENT_CAP, _finished_at)
    listed_counts["finished"] = len(chosen)
    for t in chosen:
        emit("RECENT", t.id, t.level or "none", t.state,
             _days(_age_days(_finished_at(t), now)),
             relations.text(t), relations.shared_labels(t), t.title)
    _emit_left_out("finished", cut, len(recent) - len(related),
                   "no relation to the assessed tasks")
    listed = {t.id for t in chosen}
    counts = Counter(l for t in recent if t.id not in listed for l in t.labels)
    for label, number in counts.most_common(RECENT_LABELS_CAP):
        emit("RECENT_LABEL", label, number)

    ranked = sorted(directions.items(), key=lambda d: (d[1].rank or math.inf, d[0]))
    for slug, d in ranked:
        emit("DIRECTION", slug, d.rank or "unranked", d.freshness, d.checked_at,
             d.next, d.title, d.summary)
    emit("LISTED", *(f"{kind}={listed_counts[kind]}"
                     for kind in ("in_flight", "finished", "confirmed")),
         f"directions={len(ranked)}")


def _finished_at(task: Task) -> "datetime | None":
    return task.date("completed_at") or task.date("updated_at")


# --- order --------------------------------------------------------------------

def level_distance(recommended: str, now: str) -> int:
    rank = PRIORITY_RANK.get(now, PRIORITY_RANK[_UNSET_LEVEL])
    return abs(PRIORITY_RANK[recommended] - rank)


def asking_order(entries: list) -> list:
    """The biggest difference first, then the unsure ones, then those that depend on
    something only the user knows. `entries` hold `distance`, `sure` and `key`."""
    return sorted(entries, key=lambda e: (-e["distance"], e["sure"], not e["key"]))


def cmd_order(_args) -> None:
    entries = []
    for number, line in enumerate(sys.stdin.read().splitlines(), 1):
        if not line.strip():
            continue
        parts = [p.strip() for p in line.split("|")]
        tid = local_id(parts[0])[0] if len(parts) == 4 else None
        if (tid is None or parts[1] not in PRIORITY_RANK
                or parts[2] not in ("sure", "unsure")
                or not (parts[3] == "facts" or re.fullmatch(r"user:[^\s|]+", parts[3]))):
            raise UsageError(f"line {number}: expected "
                             "<id>|<level>|<sure|unsure>|<facts|user:<key>>, "
                             f"level one of {', '.join(PRIORITY_LEVELS)}")
        if tid in [e["id"] for e in entries]:
            raise UsageError(f"line {number}: t{tid} is listed twice")
        entries.append({"id": tid, "level": parts[1], "sure": parts[2] == "sure",
                        "key": parts[3][5:] if parts[3] != "facts" else ""})
    if not entries:
        raise UsageError("order needs at least one line on stdin")

    left = []
    for entry in entries:
        task, why = find_task(entry["id"])
        if why:
            emit("GONE", entry["id"], why)
            continue
        entry["now"] = task.level
        entry["distance"] = level_distance(entry["level"], task.level)
        left.append(entry)
    left = asking_order(left)

    questions = []                       # [kind, key, [ids]], in asking order
    for entry in left:
        kind = "user" if entry["key"] else "batch" if entry["sure"] else "ask"
        for question in questions:
            if question[0] == kind and question[1] == entry["key"] and (
                    kind == "user"
                    or kind == "batch" and len(question[2]) < BATCH_MAX):
                question[2].append(entry["id"])
                break
        else:
            questions.append([kind, entry["key"], [entry["id"]]])
    for entry in left:
        emit("DISTANCE", entry["id"], entry["distance"], entry["now"] or "none",
             entry["level"])
    for number, (kind, _key, ids) in enumerate(questions, 1):
        if kind == "batch" and len(ids) == 1:
            kind = "ask"
        emit("NEXT", number, kind, ",".join(ids))


# --- save ---------------------------------------------------------------------

def _uncommitted(path: str) -> str:
    """"" when the task-data repository holds exactly this file's content, else why
    not. A status that cannot be read is not a clean one."""
    try:
        proc = subprocess.run(["./ait", "git", "status", "--porcelain",
                               "--untracked-files=all", "--", path],
                              stdin=subprocess.DEVNULL, capture_output=True, text=True,
                              errors="replace")
    except OSError:
        return "status_unreadable"
    if proc.returncode != 0:
        return "status_unreadable"
    return "uncommitted_edits" if proc.stdout.strip() else ""


def _was_written(before: Task, after: "Task | None", level: str, reasons: str,
                 explanation: str) -> bool:
    """Whether the file holds this answer because this save wrote it. The same answer
    can have been there before, but every confirmation gets a new change stamp."""
    stamp = "priority_changed_at"
    return (after is not None and after.level == level and _reasons(after) == reasons
            and _explanation(after) == explanation and after.state == "verified"
            and after.metadata.get(stamp) != before.metadata.get(stamp))


def cmd_save(args) -> None:
    tid = _wanted([args.id])[0]
    if not TOKEN_RE.fullmatch(args.shown):
        raise UsageError("--shown takes the SHOWN: token of `facts`")
    # One line, whatever way it was wrapped on stdin.
    explanation = " ".join(sys.stdin.read().split())
    if args.priority not in PRIORITY_LEVELS:
        emit("REFUSED", tid, f"unknown level: {args.priority} "
                             f"(must be one of: {', '.join(PRIORITY_LEVELS)})")
        return
    try:
        reasons = canonical_reasons(args.reasons)
        quoted_explanation(explanation)
    except ValueError as exc:
        emit("REFUSED", tid, exc)
        return
    if not reasons or not explanation:
        emit("REFUSED", tid, "a confirmed priority needs a reason kind and an explanation")
        return

    task, why = find_task(tid)
    if why:
        emit("GONE", tid, why)
        return
    # The commit records the whole file. Somebody else's edit to it would go out
    # under this message, so it has to be committed first, by whoever made it.
    dirty = _uncommitted(task.path)
    if dirty:
        emit("DEFERRED", tid, dirty)
        return
    task, why = find_task(tid)
    if why:
        emit("GONE", tid, why)
        return
    given, now = args.shown.split(":"), shown_token(task).split(":")
    if given != now:
        changed = [name for name, a, b in zip(("priority", "description"),
                                              given[1:], now[1:]) if a != b]
        emit("CHANGED", tid, "both" if len(changed) == 2 else changed[0])
        _emit_current(task)
        return

    proc = subprocess.run(
        [os.path.join(".", UPDATE_SCRIPT), "--batch", tid,
         "--priority", args.priority, "--priority-reasons", reasons,
         "--priority-explanation", explanation, "--priority-verified-at", "now",
         "--commit", "--silent"],
        stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace")
    after = _load_file(task.path)
    said = " ".join(ANSI_RE.sub("", proc.stderr or proc.stdout).split())
    if _was_written(task, after, args.priority, reasons, explanation):
        if proc.returncode == 0:
            emit("SAVED", tid, *after.verified_fields(), reasons)
        else:
            emit("WRITTEN_NOT_COMMITTED", tid, task.path, said)
    elif proc.returncode != 0 and after is not None and after.text == task.text:
        emit("REFUSED", tid, said)
    else:
        emit("SAVE_FAILED", tid, task.path, said)


# --- command line ---------------------------------------------------------------

class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise UsageError(message)


def build_parser() -> argparse.ArgumentParser:
    parser = _Parser(prog="aitask_priority.sh", allow_abbrev=False,
                     description="Task selection, evidence, question order and save "
                                 "for the priority assessment.",
                     epilog="Assessments kept as questions in the sitrep list have their "
                            "own verbs: pending, keep and settle (<verb> --help).")
    sub = parser.add_subparsers(dest="verb", required=True, parser_class=_Parser)

    p = sub.add_parser("resolve", allow_abbrev=False,
                       help="which of these tasks can be assessed")
    p.add_argument("--from", dest="source", choices=("args", "user", "conversation"),
                   help="where the ids came from (default: args)")
    p.add_argument("--run", metavar="TASK_ID",
                   help="the follow-ups that this finished task's run created")
    p.add_argument("ids", nargs="*")
    p.set_defaults(run_verb=cmd_resolve)

    for name, verb, text in (
            ("facts", cmd_facts, "current priority and direct relations of each task"),
            ("context", cmd_context, "the project around these tasks")):
        p = sub.add_parser(name, allow_abbrev=False, help=text)
        p.add_argument("ids", nargs="+")
        p.set_defaults(run_verb=verb)

    p = sub.add_parser("order", allow_abbrev=False, help="the order to ask in; stdin: "
                       "<id>|<level>|<sure|unsure>|<facts|user:<key>> per task")
    p.set_defaults(run_verb=cmd_order)

    p = sub.add_parser("save", allow_abbrev=False,
                       help="save one confirmed answer; stdin: the explanation")
    p.add_argument("id")
    p.add_argument("--shown", required=True, metavar="TOKEN")
    p.add_argument("--priority", required=True, metavar="LEVEL")
    p.add_argument("--reasons", required=True, metavar="KIND[,KIND...]")
    p.set_defaults(run_verb=cmd_save)
    return parser


def main(argv=None, parser=None) -> int:
    try:
        args = (parser or build_parser()).parse_args(argv)
        if not os.path.isdir(TASKS_DIR):
            raise UsageError(f"no {TASKS_DIR}/ here: run it in the project root")
        args.run_verb(args)
    except UsageError as exc:
        print(f"aitask_priority.sh: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
