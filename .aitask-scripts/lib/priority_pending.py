#!/usr/bin/env python3
"""priority_pending.py - assessments that wait for the user's decision.

A finished run leaves follow-up tasks whose priority is an agent's guess. The sitrep
agent assesses them (`/aitask-priority`'s own procedure) and keeps each result as one
question in the sitrep list, until the user decides. This module answers the two
things every reader of those questions needs, and is the only place that does:

* which follow-ups are up for assessment, and in which state each of them is;
* whether a kept assessment still holds.

    pending [<id>...]                   one line per follow-up, or for the given tasks
    pending --questions                 only what waits for the user, in asking order
    pending --summary                   only the counts
    pending --batch <n> [--run <task>]... [--skip <id>,...]
                                        which ones to assess next
    keep <id> --assessed <token> --priority <level> --reasons <kinds>
         --sure|--unsure --depends-on facts|user:<key>
         [--named <id>=<status>/<level>/<state>,...]  (the rest on stdin)
    settle                              close the questions that are decided

THE STATES. Each follow-up is in exactly one:

* `unassessed`  nobody has assessed it;
* `outdated`    it was assessed, but something behind that has changed since;
* `waiting`     assessed and still valid: the user decides;
* `settled`     decided, picked, merged, finished or a manual check by now, and its
                question is still open. A task named to `pending` also gets this
                answer when its question was dismissed;
* `unchecked`   something could not be read. Shown with the reason, never as no work.
                `decision_unknown`: the priority reads confirmed, and the assessment
                that would show whether that is a new decision is damaged.

ELIGIBLE is an open task of this project that the harvest's own records show as
created by a run, or that the sitrep agent added from a review the user approved.
Whether the run was triaged and whether its agent still exists play no part. Left out:
manual checks, tasks whose priority the user confirmed, and what the user dismissed.

A question is one sitrep item with ref `priority:t<id>`. Its context points at one
retained passage (`render` / `parse` below) that holds the whole assessment, so that a
conversation which never saw it can ask the question. Nothing else holds a copy.

The refresh uses `settled` and `out_of_date`; other surfaces use `survey` or
`pending --summary`. None of them decides eligibility on its own.

Output lines, encoding and exit codes are those of `priority_assess.py`, on which this
module builds.
"""
from __future__ import annotations

import json
import os
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta

_LIB = os.path.dirname(os.path.abspath(__file__))
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)

import priority_assess as pa  # noqa: E402
import sitrep_focus as sf  # noqa: E402
import sitrep_todo as st  # noqa: E402
from priority_assess import UsageError, emit  # noqa: E402
from plain_words_store import sha256_text  # noqa: E402
from priority_state import canonical_reasons, quoted_explanation  # noqa: E402
from sitrep_harvest import HarvestFailure, Store  # noqa: E402
from task_levels import PRIORITY_LEVELS  # noqa: E402

#: Line 1 of the retained passage of a question.
PASSAGE_HEADER = "priority question v1"
#: How long an assessment is trusted, however quiet the project was.
MAX_AGE = timedelta(days=7)
UNASSESSED, OUTDATED, WAITING, SETTLED, UNCHECKED = STATES = (
    "unassessed", "outdated", "waiting", "settled", "unchecked")

_TIME = "%Y-%m-%d %H:%M"
_KEEP_ATTEMPTS = 5
#: The words `facts` and `context` use for a task that is no longer open.
CLOSED_WORDS = ("archived", "finished", "Done", "obsolete", "superseded")
OPEN_WORDS = ("Ready", "Editing", "Implementing", "Postponed", "Folded")
ASSESSED_RE = re.compile(pa.TOKEN_RE.pattern + r":[0-9a-f]{16}")
_MARKER_RE = re.compile(r"[0-9a-f]{16}")
#: What `keep` reads on stdin besides the optional OTHER:<level>: lines.
REQUIRED_PARTS = ("WHY", "SCOPE", "UNCHECKED", "TEXT", "DUPLICATE")
_PART_RE = re.compile(r"(WHY|SCOPE|UNCHECKED|TEXT|DUPLICATE|OTHER:[a-z-]+):(.*)")

#: What can go wrong while the list or its passages are read.
UNUSABLE = (st.FormatError, st.RequestError, HarvestFailure, OSError, UnicodeDecodeError)


# --- the stored assessment ------------------------------------------------------

@dataclass(frozen=True)
class Named:
    """A task that influenced the recommendation, as it was then."""
    id: str
    status: str         # the task's own status word, or "closed"
    level: str
    confirmed: str      # when the user confirmed its level, or ""


@dataclass(frozen=True)
class Question:
    """Everything a conversation needs to ask about an assessment it never saw, except
    what is read again: the description, the current level and the titles."""
    task: str
    token: str          # pa.assessed_token() when the assessment began
    marker: str         # decision_marker() at the same moment
    assessed_at: str
    level: str
    reasons: str
    explanation: str
    sure: bool
    depends_on: str     # facts, or user:<key>
    scope: str
    unchecked: str
    text: str           # what the task's own text lacks or has wrong
    duplicate: str
    others: tuple = ()  # (level, what would make it right)
    named: tuple = ()   # Named


_FIELDS = ("task", "token", "marker", "assessed_at", "level", "reasons",
           "explanation", "certainty", "depends_on", "scope", "unchecked", "text", "duplicate")


def render(q: Question) -> str:
    values = {**vars(q), "task": f"t{q.task}", "certainty": "sure" if q.sure else "unsure"}
    lines = [PASSAGE_HEADER] + [f"{name}={values[name]}" for name in _FIELDS]
    lines += [f"other.{level}={why}" for level, why in q.others]
    lines += [f"named={n.id}|{n.status}|{n.level}|{n.confirmed}" for n in q.named]
    return "\n".join(lines) + "\n"


def parse(text: str) -> "Question | None":
    """The question, or None when the passage is not exactly what `render` writes."""
    lines = text.split("\n")
    if lines[0] != PASSAGE_HEADER:
        return None
    pairs = [line.split("=", 1) for line in lines[1:] if line]
    if any(len(pair) != 2 for pair in pairs):
        return None
    values = {k: v for k, v in pairs if k in _FIELDS}
    named = [v.split("|") for k, v in pairs if k == "named"]
    if set(values) != set(_FIELDS) or any(len(n) != 4 for n in named):
        return None
    sure = values.pop("certainty") == "sure"
    values["task"] = values["task"].removeprefix("t")
    q = Question(sure=sure, **values,
                 others=tuple((k.removeprefix("other."), v) for k, v in pairs
                              if k.startswith("other.")),
                 named=tuple(Named(*n) for n in named))
    usable = (render(q) == text and q.level in PRIORITY_LEVELS
              and ASSESSED_RE.fullmatch(q.token)
              and _MARKER_RE.fullmatch(q.marker) and _parse_time(q.assessed_at))
    return q if usable else None


def _parse_time(text: str) -> "datetime | None":
    try:
        return datetime.strptime(text, _TIME)
    except ValueError:
        return None


def load_question(store_dir: str, entry, tid: str) -> "Question | None":
    """The assessment of `tid` that its item's context points at. None when it is
    missing, is not what was stored under that name, or is about another task."""
    pointers = [p for kind, p in (entry.sources if entry else []) if kind == "capture"]
    pointer = st.CAPTURE_RE.match(pointers[0]) if len(pointers) == 1 else None
    data = sf._retained_bytes(store_dir, pointer.group(1)) if pointer else None
    if data is None:
        return None
    try:
        question = parse(data.decode("utf-8"))
    except UnicodeDecodeError:
        return None
    return question if question and question.task == tid else None


# --- does it still hold? ----------------------------------------------------------

def load_named(tid: str) -> "pa.Task | None":
    """An influencing task as it is now, open or closed."""
    return pa.find_task(tid)[0]


def _status_now(task: "pa.Task") -> str:
    return "closed" if task.finished else task.status


def _named_now(tid: str, task: "pa.Task | None") -> "Named | None":
    if task is None:
        return None
    level, _, confirmed = task.verified_fields()
    return Named(tid, _status_now(task), level, confirmed)


def decision_marker(task: "pa.Task") -> str:
    """A digest of `priority_changed_at`, a missing one included. Every write of the
    priority through the framework renews that field, so a different marker beside a
    confirmed priority means that somebody decided."""
    value = task.metadata.get("priority_changed_at")
    return sha256_text(json.dumps(value, default=str))[:16]


def changed_parts(token: str, task: "pa.Task") -> list:
    """What differs between an ASSESSED token and the task as it is now."""
    given, now = token.split(":"), pa.assessed_token(task).split(":")
    return [name for name, a, b in zip(("priority", "description", "depends"),
                                       given[1:], now[1:]) if a != b]


def out_of_date(question: "Question | None", task: "pa.Task", named=load_named,
                now: "datetime | None" = None) -> list:
    """Why a stored assessment no longer holds; empty while it does. The dates of the
    assessed task itself are never compared: ticking a box or adding a note moves them."""
    if question is None:
        return ["unreadable"]
    why = changed_parts(question.token, task)
    why += [f"named:{n.id}" for n in question.named if _named_now(n.id, named(n.id)) != n]
    if (now or datetime.now()) - _parse_time(question.assessed_at) > MAX_AGE:
        why.append("age")
    return why


_DROPPED = "the follow-up was dismissed"
_REASON_TEXT = {
    "unreadable": "the stored assessment cannot be read",
    "priority": "its priority changed",
    "description": "its description changed",
    "depends": "what it waits for changed",
    "age": f"older than {MAX_AGE.days} days",
}


def describe(reasons: list) -> str:
    """The reasons of `out_of_date` in words."""
    return ", ".join(_REASON_TEXT.get(r) or f"t{r.split(':', 1)[1]} changed"
                     for r in reasons)


def settled(question: "Question | None", task: "pa.Task | None", why: str, *,
            dropped: bool = False, asked: bool = True) -> "str | None":
    """Why there is nothing left to ask, or None. `task` and `why` are the answer of
    `priority_assess.find_task`; `dropped`: the user dismissed the follow-up; `asked`:
    there is an open question, and `question` None then means it is damaged. A task
    that cannot be read settles nothing else. A confirmed priority closes a question
    only with another decision marker than the assessment had. With the same one, only
    the fields around it were edited, which makes the assessment out of date. With a
    damaged assessment nobody can tell: see `decision_unknown`."""
    if dropped:
        return _DROPPED
    if why == "unreadable":
        return None
    if why == "not_found":
        return "the task no longer exists"
    if why == "picked":
        return "picked"
    if why == "folded":
        return "merged into another task"
    if why:
        return task.disposition
    if _is_manual_check(task):
        return "a manual verification task"
    level, state, when = task.verified_fields()
    if state == "verified" and (not asked or question is not None
                                and question.marker != decision_marker(task)):
        return f"decided: {level}, confirmed {when}"
    return None


def decision_unknown(question: "Question | None", task: "pa.Task") -> bool:
    """For an open question that `settled` does not close: whether its assessment is
    damaged while the priority reads confirmed. It is neither closed nor asked."""
    return question is None and task.state == "verified"


# --- the survey ---------------------------------------------------------------------

@dataclass
class FollowUp:
    id: str
    state: str = UNASSESSED
    task: "pa.Task | None" = None
    runs: list = field(default_factory=list)        # "-" for an agent without a task
    evidence: set = field(default_factory=set)      # banner, created_line, review
    items: list = field(default_factory=list)       # its task items in the list
    item: "st.Item | None" = None                   # its open question
    question: "Question | None" = None
    why: list = field(default_factory=list)         # what changed, or why unchecked
    outcome: str = ""                               # settled: why

    @property
    def title(self) -> str:
        return self.task.title if self.task else ""

    @property
    def number(self) -> str:
        return f"c{self.item.num}" if self.item else "-"


@dataclass
class Survey:
    followups: dict                 # id -> FollowUp
    other_project: int = 0          # listed by a run, open, and not ours to assess
    dismissed: dict = field(default_factory=dict)   # id -> what the user dismissed

    def of(self, state: str) -> list:
        return [f for f in self.followups.values() if f.state == state]

    def counts(self) -> dict:
        found = Counter(f.state for f in self.followups.values())
        return {**{state: found[state] for state in STATES},
                "other_project": self.other_project}


class NoStore(Exception):
    """This project has no sitrep list yet."""


def store_dir() -> str:
    path = pa._sitrep_store_dir()
    if not os.path.isdir(path):
        raise NoStore
    return path


def question_items(store) -> dict:
    """{task id: Item} of every priority question, whatever its state."""
    return {tid: item for item in store.items.values()
            if (tid := st.parse_priority_ref(item.ref))}


def dismissed_tasks(store) -> set:
    """The tasks whose follow-up item the user dismissed."""
    return {item.ref.removeprefix("t") for item in store.items.values()
            if item.kind == "task" and item.state == "dismissed"
            and st.LOCAL_REF_RE.match(item.ref or "")}


def _is_open(item) -> bool:
    return item.state in ("open", "unknown")


def _active_ids() -> set:
    os.listdir(pa.TASKS_DIR)        # an unlistable directory must not read as empty
    return {pa.parse_task_filename(os.path.basename(path))[0].lstrip("t")
            for path in pa._iter_task_files(pa.TASKS_DIR)}


def _surely_not_active(tid: str, active: set) -> bool:
    if tid in active:
        return False
    children = os.path.join(pa.TASKS_DIR, "t" + tid.split("_", 1)[0])
    if "_" in tid and os.path.isdir(children):
        try:
            os.listdir(children)
        except OSError:
            return False
    return True


def survey(now: "datetime | None" = None) -> Survey:
    """Every eligible follow-up with its state. Raises `NoStore`, or one of `UNUSABLE`
    when the list cannot be read: that is never an empty answer."""
    directory = store_dir()
    store = st.load_todo_for_read(directory)
    questions = question_items(store)
    found: dict = {}

    def note(tid, run, evidence):
        one = found.setdefault(tid, FollowUp(tid))
        one.evidence.add(evidence)
        if (run or "-") not in one.runs:
            one.runs.append(run or "-")
        return one

    foreign = set()
    for banner in pa.recorded_banners(directory):
        for raw in pa.banner_ids(banner.created):
            tid, why = pa.local_id(raw)
            if tid is not None:
                note(tid, banner.run, "banner")
            elif why == "other_project":
                foreign.add(st.normalize_ref(raw))
    for record in pa.recorded_items(directory, store):
        note(record.tid, record.run, record.evidence)
    for tid, item in questions.items():
        if _is_open(item):
            found.setdefault(tid, FollowUp(tid)).item = item

    dropped = dismissed_tasks(store)
    dismissed = {**{tid: "the question was dismissed" for tid, i in questions.items()
                    if i.state == "dismissed"}, **dict.fromkeys(dropped, _DROPPED)}
    open_refs = set()
    for item in store.items.values():
        if item.kind != "task" or not item.ref or ":" in item.ref:
            continue
        if _is_open(item):
            open_refs.add(item.ref)
        tid = pa.local_id(item.ref)[0]
        if tid in found:
            found[tid].items.append(item.num)

    active = _active_ids()
    kept = {}
    for tid, one in found.items():
        if one.item is None and (tid in dismissed or _surely_not_active(tid, active)):
            continue
        if _judge(one, directory, store, tid in dropped, now):
            kept[tid] = one
    return Survey(kept, other_project=len(foreign & open_refs), dismissed=dismissed)


def _judge(one: FollowUp, directory: str, store, dropped: bool, now) -> bool:
    """Set the state. False when this is nothing to assess or to ask."""
    one.task, why = pa.find_task(one.id)
    if why == "unreadable":
        one.state, one.why = UNCHECKED, ["task_unreadable"]
        return True
    if one.item is not None:
        one.question = load_question(directory, store.contexts.get(one.item.num), one.id)
        over = settled(one.question, one.task, why, dropped=dropped)
        if over is not None:
            one.state, one.outcome = SETTLED, over
            return True
        if decision_unknown(one.question, one.task):
            one.state, one.why = UNCHECKED, ["decision_unknown"]
            return True
        one.why = out_of_date(one.question, one.task, now=now)
        one.state = OUTDATED if one.why else WAITING
        return True
    if why or _not_for_assessment(one.task):
        return False
    if one.evidence == {"passage_missing"}:
        one.state, one.why = UNCHECKED, ["passage_missing"]
    return True


def _is_manual_check(task: "pa.Task") -> bool:
    return task.metadata.get("issue_type") == "manual_verification"


def _not_for_assessment(task: "pa.Task") -> str:
    if _is_manual_check(task):
        return "manual_verification"
    return "verified" if task.state == "verified" else ""


def _age_key(one: FollowUp) -> tuple:
    """Oldest first: by creation for a new one, by its assessment for an outdated one."""
    if one.state == OUTDATED:
        when = one.question.assessed_at if one.question else ""
    else:
        when = pa.created_at_of(one.task.metadata) if one.task else ""
    return when, pa._id_key(one.id)


def next_batch(found: Survey, limit: int, runs=None, skip=()) -> tuple:
    """``(chosen, Counter of what is left per state)``.

    Unassessed and outdated ones take turns, each oldest first; places one kind does
    not use go to the other. So new arrivals queue behind and neither kind can starve
    the other. `runs` narrows it to the unassessed ones of those runs."""
    queues = []
    for state in (UNASSESSED, OUTDATED):
        waiting = [f for f in found.of(state)
                   if runs is None or state == UNASSESSED and set(runs) & set(f.runs)]
        queues.append(sorted(waiting, key=_age_key))
    left = Counter({UNASSESSED: len(queues[0]), OUTDATED: len(queues[1])})
    queues = [[f for f in queue if f.id not in skip] for queue in queues]
    chosen = []
    while len(chosen) < limit and any(queues):
        for queue in queues:
            if queue and len(chosen) < limit:
                chosen.append(queue.pop(0))
                left[chosen[-1].state] -= 1
    return chosen, left


def asking_order(found: Survey) -> list:
    """The waiting ones in the order to ask, one question each, with their distance."""
    entries = [{"id": f.id, "one": f, "sure": f.question.sure,
                "key": f.question.depends_on.removeprefix("facts"),
                "distance": pa.level_distance(f.question.level, f.task.level)}
               for f in sorted(found.of(WAITING), key=_age_key)]
    return [(e["one"], e["distance"]) for e in pa.asking_order(entries)]


# --- pending --------------------------------------------------------------------------

def _emit_followup(one: FollowUp, *, stored: bool) -> None:
    runs = ",".join(one.runs) or "-"
    if one.state == UNASSESSED:
        emit("UNASSESSED", one.id, runs, one.title)
    elif one.state == OUTDATED:
        emit("OUTDATED", one.id, ",".join(one.why), one.number,
             one.question.assessed_at if one.question else "", runs, one.title)
    elif one.state == SETTLED:
        emit("SETTLED", one.id, one.outcome, one.number, one.title)
    elif one.state == UNCHECKED:
        emit("UNCHECKED", one.id, ",".join(one.why), runs)
    else:
        emit("WAITING", one.id, one.number, one.question.assessed_at, runs, one.title)
        if stored:
            _emit_stored(one.question)


def _emit_stored(q: Question) -> None:
    for name, value in (("recommended", q.level), ("reasons", q.reasons),
                        ("explanation", q.explanation),
                        ("certainty", "sure" if q.sure else "unsure"),
                        ("depends_on", q.depends_on), ("scope", q.scope),
                        ("unchecked", q.unchecked), ("text", q.text),
                        ("duplicate", q.duplicate)):
        emit("STORED", q.task, name, value)
    for level, why in q.others:
        emit("STORED", q.task, f"other:{level}", why)
    for n in q.named:
        task = load_named(n.id)
        emit("INFLUENCED", q.task, n.id, n.status, n.level, n.confirmed,
             task.title if task else "")


def _emit_summary(found: Survey) -> None:
    emit("SUMMARY", *(f"{name}={n}" for name, n in found.counts().items()))


def _emit_given(found: Survey, tid: str) -> None:
    """A named task, follow-up or not. One without an open question is judged by its
    file, and by what the user dismissed: a question that was already in a queue must
    not come back as one to assess."""
    one = found.followups.get(tid)
    if one is None:
        task, why = pa.find_task(tid)
        one = FollowUp(tid, task=task)
        if tid in found.dismissed:
            one.state, one.outcome = SETTLED, found.dismissed[tid]
        elif why == "unreadable":
            one.state, one.why = UNCHECKED, ["task_unreadable"]
        elif (over := settled(None, task, why, asked=False)) is not None:
            one.state, one.outcome = SETTLED, over
    _emit_followup(one, stored=True)


def cmd_pending(args) -> None:
    ids = pa._wanted(args.ids)
    if sum((bool(ids), args.questions, args.summary, args.batch is not None)) > 1:
        raise UsageError("pending takes ids, --questions, --summary or --batch, "
                         "one at a time")
    if args.batch is None and (args.run or args.skip):
        raise UsageError("--run and --skip belong to --batch")
    if args.batch is not None and args.batch < 1:
        raise UsageError("--batch needs a positive number")
    runs = pa._wanted(args.run) or None
    skip = pa._wanted(t for t in args.skip.split(",") if t.strip())
    try:
        found = survey()
    except NoStore:
        emit("NO_STORE")
        return
    except UNUSABLE as exc:
        emit("SUMMARY_FAILED", exc)
        return
    if args.batch is not None:
        chosen, left = next_batch(found, args.batch, runs, skip)
        for one in chosen:
            emit("ASSESS", one.id, "new" if one.state == UNASSESSED else "outdated",
                 ",".join(one.runs) or "-", one.title)
        emit("REMAINING", *(f"{state}={left[state]}" for state in (UNASSESSED, OUTDATED)))
        return
    if ids:
        for tid in ids:
            _emit_given(found, tid)
        return
    if not (args.summary or args.questions):
        for state in STATES:
            for one in sorted(found.of(state), key=_age_key):
                _emit_followup(one, stored=False)
    if not args.summary:
        for number, (one, distance) in enumerate(asking_order(found), 1):
            emit("QUESTION", number, one.id, distance, one.task.level or "none",
                 one.question.level)
    _emit_summary(found)


# --- keep -------------------------------------------------------------------------------

def _read_parts(text: str) -> tuple:
    """The labelled lines of stdin; an unlabelled line continues the one above."""
    parts, order, current = {}, [], None
    for line in text.splitlines():
        match = _PART_RE.match(line)
        if match:
            current = match.group(1)
            if current in parts:
                raise UsageError(f"{current}: is given twice")
            parts[current] = [match.group(2)]
            order.append(current)
        elif line.strip() and current is None:
            raise UsageError("stdin starts with one of " +
                             ", ".join(f"{p}:" for p in REQUIRED_PARTS) + ", OTHER:<level>:")
        elif current is not None:
            parts[current].append(line)
    joined = {name: " ".join(" ".join(parts[name]).split()) for name in order}
    others = tuple((name.split(":", 1)[1], value) for name, value in joined.items()
                   if name.startswith("OTHER:"))
    return joined, others


def _read_named(text: str) -> list:
    out = []
    for token in (t.strip() for t in text.split(",")):
        if not token:
            continue
        match = re.fullmatch(r"([^=]+)=([^/=]+)/([a-z-]+)/(verified|unverified|assumed)",
                             token)
        if not match or match.group(3) not in (*PRIORITY_LEVELS, "none"):
            raise UsageError("--named takes <id>=<status>/<level>/<state>, with the state "
                             f"verified, unverified or assumed, not {token}")
        out.append((pa._wanted([match.group(1)])[0], *match.group(2, 3, 4)))
    return out


def _named_as_shown(tid: str, word: str, level: str, state: str) -> "Named | None":
    """The influencing task, when it still is what the assessment was shown."""
    task = load_named(tid)
    if task is None:
        return None
    if word not in (*CLOSED_WORDS, *OPEN_WORDS, task.disposition):
        raise UsageError(f"--named {tid}: unknown status {word}")
    same = (word in (*CLOSED_WORDS, task.disposition) if task.finished
            else word == task.status)
    now = _named_now(tid, task)
    return now if same and (now.level, task.state) == (level, state) else None


def _still_asked(task: "pa.Task") -> bool:
    """Whether a confirmed task has an open question that its confirmation does not
    close (see `settled`). It can only be asked again after a new assessment."""
    directory = store_dir()
    store = st.load_todo_for_read(directory)
    item = question_items(store).get(task.id)
    if item is None or not _is_open(item):
        return False
    question = load_question(directory, store.contexts.get(item.num), task.id)
    return question is not None and settled(question, task, "") is None


def cmd_keep(args) -> None:
    tid = pa._wanted([args.id])[0]
    if not ASSESSED_RE.fullmatch(args.assessed):
        raise UsageError("--assessed takes the ASSESSED: token of `facts`")
    if not re.fullmatch(r"facts|user:[^\s|]+", args.depends_on):
        raise UsageError("--depends-on takes facts or user:<key>")
    named = _read_named(args.named)
    parts, others = _read_parts(sys.stdin.read())

    levels = [args.priority, *(level for level, _ in others)]
    for level in levels:
        if level not in PRIORITY_LEVELS:
            emit("REFUSED", tid, f"unknown level: {level} "
                                 f"(must be one of: {', '.join(PRIORITY_LEVELS)})")
            return
    missing = [name for name in REQUIRED_PARTS if not parts.get(name)]
    missing += [f"OTHER:{level}" for level, why in others if not why]
    if missing:
        emit("REFUSED", tid, f"missing: {', '.join(missing)} (`none` is an answer)")
        return
    try:
        reasons = canonical_reasons(args.reasons)
        quoted_explanation(parts["WHY"])
    except ValueError as exc:
        emit("REFUSED", tid, exc)
        return
    if not reasons:
        emit("REFUSED", tid, "a recommendation needs a reason kind")
        return

    task, why = pa.find_task(tid)
    why = why or _not_for_assessment(task)
    try:
        if why == "verified" and _still_asked(task):
            why = ""
    except NoStore:
        pass
    except UNUSABLE as exc:
        emit("KEEP_FAILED", tid, exc)
        return
    if why:
        emit("REFUSED", tid, why)
        return
    changed = changed_parts(args.assessed, task)
    influences = []
    for other, word, level, state in named:
        same = _named_as_shown(other, word, level, state)
        if same is None:
            changed.append(f"named:{other}")
        elif same not in influences:
            influences.append(same)
    if changed:
        emit("CHANGED", tid, *changed)
        return
    question = Question(
        task=tid, token=args.assessed, marker=decision_marker(task),
        assessed_at=datetime.now().strftime(_TIME), level=args.priority, reasons=reasons, explanation=parts["WHY"], sure=args.sure,
        depends_on=args.depends_on, scope=parts["SCOPE"], unchecked=parts["UNCHECKED"],
        text=parts["TEXT"], duplicate=parts["DUPLICATE"], others=others,
        named=tuple(influences))
    try:
        _store_question(task, question)
    except NoStore:
        emit("REFUSED", tid, "no_store")
    except UNUSABLE as exc:
        emit("KEEP_FAILED", tid, exc)


def _store_question(task: "pa.Task", question: Question) -> None:
    tid = task.id
    directory = store_dir()
    writer = Store(os.path.dirname(directory), directory)
    pointer = None
    for _ in range(_KEEP_ATTEMPTS):
        store = st.load_todo_for_read(directory)
        items = [i for i in store.items.values() if i.kind == "task" and i.ref == f"t{tid}"]
        item = question_items(store).get(tid)
        if tid in dismissed_tasks(store) or item is not None and item.state == "dismissed":
            emit("REFUSED", tid, "dismissed")
            return
        pointer = pointer or writer.retain(render(question).encode("utf-8"))
        entry = st.ContextEntry(
            background=f"How much t{tid} matters, assessed and waiting for the user's "
                       "decision. The whole assessment is in the passage.",
            origin=[("task", f"t{tid}"), ("date", question.assessed_at[:10]),
                    ("skill", "aitask-sitrep")],
            sources=[("task", task.path), ("capture", pointer)],
            related=sorted(i.num for i in items))
        title = f"How much does t{tid} matter? Recommended: {question.level}"
        if (now := task.level or "none") != question.level:
            title += f" (now {now})"
        answer = writer.run(
            ["priority-apply", "--ref", f"priority:t{tid}", "--expect-rev",
             str(item.rev) if item else "absent", "--title", title,
             "--context-file", "-"],
            ("\n".join(entry.body_lines()) + "\n").encode("utf-8"))
        verb, _, rest = (answer[0] if answer else "").partition(":")
        if verb in ("ADDED", "APPLIED", "REOPENED", "UNCHANGED"):
            emit("KEPT", tid, rest.split("|")[0], question.level)
            return
        if verb == "KEPT":
            emit("REFUSED", tid, "dismissed")
            return
        # STALE or ABSENT: somebody wrote the item since it was read. Look again.
    emit("KEEP_FAILED", tid, "the sitrep list keeps changing")


# --- settle -----------------------------------------------------------------------------

def cmd_settle(_args) -> None:
    closed = 0
    try:
        found = survey()
        directory = store_dir()
        over = {f.item.num: f for f in found.of(SETTLED)}
        if over:
            lines = "".join(f"c{num}|{f.item.rev}|done|now|{f.outcome}\n"
                            for num, f in sorted(over.items()))
            for line in Store(os.path.dirname(directory), directory).run(
                    ["set-state", "--batch"], lines.encode("utf-8")):
                verb, _, rest = line.partition(":")
                one = over.get(int(rest.split("|")[0].lstrip("c")))
                if verb == "STATE":
                    closed += 1
                    emit("CLOSED", one.id, one.outcome, one.title)
                else:           # written by somebody else meanwhile; the next run sees it
                    emit("NOT_CLOSED", one.id, verb.lower())
    except NoStore:
        emit("NO_STORE")
    except UNUSABLE as exc:
        emit("SETTLE_FAILED", exc)
    else:
        emit("SETTLED_ALL", closed)


# --- command line -------------------------------------------------------------------------

def build_parser() -> "pa._Parser":
    parser = pa._Parser(prog="aitask_priority.sh", allow_abbrev=False,
                        description="Priority assessments that wait for the user.")
    sub = parser.add_subparsers(dest="verb", required=True, parser_class=pa._Parser)

    p = sub.add_parser("pending", allow_abbrev=False,
                       help="the follow-ups and the state each of them is in")
    p.add_argument("--questions", action="store_true",
                   help="only what waits for the user, in asking order")
    p.add_argument("--summary", action="store_true", help="only the counts")
    p.add_argument("--batch", type=int, metavar="N", help="which ones to assess next")
    p.add_argument("--run", action="append", default=[], metavar="TASK_ID",
                   help="with --batch: only the unassessed ones this run created")
    p.add_argument("--skip", default="", metavar="ID[,ID...]",
                   help="with --batch: leave these out")
    p.add_argument("ids", nargs="*")
    p.set_defaults(run_verb=cmd_pending)

    p = sub.add_parser("keep", allow_abbrev=False,
                       help="keep one assessment as a question; stdin: WHY:, SCOPE:, "
                            "UNCHECKED:, TEXT:, DUPLICATE:, and OTHER:<level>: lines")
    p.add_argument("id")
    p.add_argument("--assessed", required=True, metavar="TOKEN")
    p.add_argument("--priority", required=True, metavar="LEVEL")
    p.add_argument("--reasons", required=True, metavar="KIND[,KIND...]")
    certainty = p.add_mutually_exclusive_group(required=True)
    certainty.add_argument("--sure", action="store_true")
    certainty.add_argument("--unsure", dest="sure", action="store_false")
    p.add_argument("--depends-on", required=True, metavar="facts|user:KEY")
    p.add_argument("--named", default="", metavar="ID=STATUS/LEVEL/STATE[,...]",
                   help="the tasks that influenced it, as `facts` or `context` printed them")
    p.set_defaults(run_verb=cmd_keep)

    p = sub.add_parser("settle", allow_abbrev=False,
                       help="close the questions that are already decided")
    p.set_defaults(run_verb=cmd_settle)
    return parser


if __name__ == "__main__":
    sys.exit(pa.main(parser=build_parser()))
