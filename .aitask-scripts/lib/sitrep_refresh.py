#!/usr/bin/env python3
"""Deterministic refresh of the sitrep store's Part 1 (t2175_3).

The sitrep store (``.aitask-sitrep/todo.md``, written only by
``aitask_sitrep_todo.sh`` -- see ``lib/sitrep_todo.py``) holds what harvest
(t2175_2) and the sitrep agent (t2175_4) put there. Nothing in the store moves
by itself: "t2181 open" stays open after t2181 is archived. This module
re-checks every item it KNOWS HOW TO VERIFY against the real state and writes
the results back through ``set-state --batch``, so it changes item state,
``checked_at`` and the one-line outcome -- Part 1 only, never a context entry,
a title, a group or a dismissal.

TARGETS (exhaustive). Only items whose state is ``open`` or ``unknown``; a
``done`` or ``dismissed`` item is never re-checked or written.

* ``kind=task`` with ref ``t<N>[_<M>]`` -- the task in the canonical root;
* ``kind=task`` with ref ``<project>#<N>[_<M>]`` -- the same, in the root the
  project registry resolves (``aitask_projects.sh resolve``); unresolved ⇒
  ``unknown`` (cross-repo ids stay unverified unless the registry resolves
  them);
* ``kind=action`` with ref ``push:<branch>@<sha>`` -- git, in the canonical root;
* ``kind=watch`` with ``trail:`` context sources -- the trail artifact;
* ``kind=task`` with ref ``recover:t<N>[_<M>]`` -- a crash-recovery item
  (t2299): the lock and task facts of the canonical root, through
  ``sitrep_crash``'s strict readers and its ordered decision table;
* ``kind=question`` with ref ``priority:t<N>[_<M>]`` -- a pending priority
  question: whether it is decided by now, and whether its stored assessment
  still holds (``lib/priority_pending.py``).

Everything else (``kind=question`` triage items, agent action/watch items with
none of these anchors, items without a ref) is NOT a target and is left
byte-identical. "Unverifiable ⇒ unknown" applies to a target whose check could
not complete -- never to an item refresh has no rule for.

EVIDENCE. An item flips to ``done`` only on POSITIVE evidence, and ``done`` is
irreversible (done items are not re-checked):

* task: active ``Done`` (not yet archived), archived ``Done``, or ``Folded`` --
  live, or found in another task's ``folded_tasks`` after the folded file was
  deleted. Ready / Editing / Implementing / Postponed stay ``open`` with the
  live status as the outcome. A lookup that cannot prove absence (an
  unlistable directory, an unreadable bundle) is ``unknown``, never "missing".
  A record whose status is missing or outside the task vocabulary
  (``VALID_STATUSES``) is ``unknown`` too -- and an unverifiable trail entry --
  never open or done; the fold scan still reads its ``folded_tasks``.
* push: done only when the commit is an ancestor of the remote-tracking ref of
  the branch's PUSH destination (``<branch>@{push}``), that ref belongs to the
  branch's configured push remote, and that remote's push URL is exactly its
  single fetch URL -- a remote-tracking ref is evidence only for the endpoint
  it is fetched from. NO FETCH, no network: a stale tracking ref keeps the item
  open (the outcome names the last fetch), it never makes it done.
* trail: an entry has LANDED only when its work is Done -- a Folded entry
  lands when the task it was merged into is Done (receiver chain, at most
  ``MAX_FOLD_HOPS`` hops, cycle-guarded), matching the board's By-Trail view.
  The trail item is done only when every entry landed. This is deliberately
  NOT the task-item rule: a folded task's own reminder closes on Folded, its
  trail entry does not.
* recovery: ``sitrep_crash.recovery_verdict`` -- the SAME table the
  ``harvest crashed`` detector uses, so both write the same state and the same
  outcome (``format_outcome``) for the same facts. Stored rows (stale_lock,
  crashed, orphan) stay ``open``; rows 2 and 4 (other host, liveness unknown)
  are ``unknown``; rows 3 and 9 (live claim, no lock and not Implementing) are
  ``done``. A recovery item is written ONLY when its state or outcome changes,
  because its ``checked_at`` means "evidence last changed" (the detector's
  rule). Nothing is written -- the line is ``unverified`` -- when an input is
  unreadable (row 1, the inputs as a whole, a check exception, a timeout, the
  deadline), when the item has no recorded incarnation, or when a stored row's
  episode key differs from the recorded one: that evidence belongs to a new
  claim whose context only the detector writes (``recovery-apply``). A done
  item is never reopened here; reopening is the detector's.
* priority: ``done`` when ``priority_pending.settled`` says there is nothing left
  to ask (confirmed, picked, merged, finished, a manual check, dismissed). Otherwise
  it stays ``open``; the outcome is empty while the assessment holds and
  ``out of date: <what changed>`` once it does not, which includes a stored
  assessment that is missing, damaged or about another task. An unreadable task and
  a failed check are ``unverified`` and nothing is written. Refresh creates no question and
  calls no model.

CONCURRENCY. The worker reads one snapshot (``load_todo_for_read``, no lock --
the writer's atomic rename gives a whole generation) and every batch line
carries the rev the worker OBSERVED in that snapshot. The writer applies a line
only if the item still has that rev (``STALE:`` otherwise) and never touches a
dismissed item (``KEPT:``). Every change to an item OR its context entry gives
the item a fresh store-wide rev, so a verdict computed from an older kind, ref,
state or ``trail:`` source can never be applied. Stale lines are counted, never
retried; the next run re-reads. Two concurrent refreshes are safe by the same
rule. There is no refresh mutex. (The maintenance pass, lib/maintenance_pass.py,
keeps a per-root guard of its own so that two passes do not both refresh one
root in the same interval; that is economy, not a correctness requirement.)

DEADLINE. One budget (``--budget``, default 60 s) covers the whole run. The
PARENT (``run``) does no scan, git or helper call itself: it spawns the
WORKER (``worker``) in its own session, reads its line stream, and at the check
deadline (``budget - reserve``, ``reserve = min(15, budget/4)``) kills the
worker's whole PROCESS GROUP -- so reused helpers with their own fixed or
unbounded waits (``archive_iter``'s zstd pipe, ``canonical_root``'s git calls,
the project resolver, the artifact CLI) can never overrun. The writer then
gets what is left of the budget. A caller's hard timeout must be at least
``budget + CALLER_MARGIN`` (interpreter start and exit). If the parent itself
is killed from outside (the monitor's runner kills only its direct child), the
worker's parent watchdog notices the re-parenting and kills its own group --
an orphaned worker never keeps running a stalled helper. Only the parent
writes, so a killed run writes nothing.

PROGRESS. Targets are checked oldest ``checked_at`` first (``never`` first,
ties by id). Every reached target -- finished, or interrupted by the deadline
(written ``unknown``: its check could not complete) -- gets the run's stamp, so
the next run starts with the targets this one did not reach and an expensive
item rotates to the back instead of starving the others.

A recovery item's ``checked_at`` moves only with its evidence, so its turn
comes from the refresh's own ATTEMPT LEDGER instead:
``<git common dir>/aitask-sitrep/refresh_attempts.json``
(``{"version": 1, "attempts": {"<item num>": "<YYYY-MM-DDTHH:MM:SSZ>"}}``).
The same rule applies -- every reached recovery target, finished or
interrupted, gets the run's stamp, and ordering reads that stamp in place of
``checked_at`` -- whenever the run reached the write step (never on
``--dry-run`` or a failure). Entries older than ``ATTEMPT_MAX_AGE_DAYS`` are
pruned. The ledger is a scheduling hint, not store data: it lives outside the
store, and a missing, unreadable or lost entry only makes a target look older
("never"), so it can delay nothing. Without a git common dir there is no
ledger and recovery targets order by ``checked_at``.

WORKER LINE PROTOCOL (one record per line, flushed; free text always LAST):
    ROOT:<canonical root>                     (the whole remainder)
    ATTEMPTS:<ledger path>                    (optional, before TARGETS)
    NONE:no_store | NONE:no_targets
    TARGETS:<n>
    START:c<N>|<snapshot rev>|<kind>|<old state>|<old outcome>
    VERDICT:c<N>|<new state>|<outcome>        (only for the open START)
    FAILED:<reason>

``<kind>`` is ``recovery`` for a recovery target and ``priority`` for a priority
question (the item kind otherwise). For these two the VERDICT state may also be
``unchanged`` or ``unverified``: the parent leaves those lines out of the batch
(nothing is written) and reports them under that word.

TEST SEAM (test-only): AITASK_SITREP_REFRESH_STALL_REF=<ref> makes the
recovery check of that ref sleep for an hour, so the deadline kill can be
exercised on a recovery target.

START carries the CAS token, so a target interrupted before its VERDICT is
written with the rev the worker observed -- never a re-read one.

The refresh never creates a store: a root without an established store is
``REFRESH_NONE:no_store`` and nothing is written (the writer's first-mutation
init must never run from here). The wire contract of the entry point is in
``aitask_sitrep_refresh.sh``.

DIRECTIONS (t2335_2). After the item write the parent runs a SECOND worker
(``dworker --mode refresh``), under the same deadline and the same
kill-the-group rule, and writes its verdicts with ``direction-freshness
--batch``. It is a second worker, not a second half of the first, because a
direction's verdict reads the item states this pass just wrote, and its batch
line must carry a stamp (``sitrep_todo.direction_stamp``) taken from a store
snapshot loaded AFTER that write -- item refresh bumps member revs.

* What is computed, and the verdict rules: ``lib/sitrep_direction.py``.
* A trail is fetched ONCE per handle; its hash and its drift verdict both come
  from those bytes (``load_trail`` then ``drift_facts`` on a file).
* A direction is written only when its verdict (freshness and reasons) differs
  from the stored one, so its ``checked_at`` means "verdict last changed". The
  line carries the rev and the stamp of its ``DSTART``; the writer answers
  ``STALE:`` when either moved, which is reported and never retried.
* The direction the deadline interrupts is written ``unknown`` with
  ``check_incomplete`` (an unfinished check is never ``current``); the ones
  after it are not reached and keep their stored verdict. Directions are
  ordered by the attempt ledger's ``directions`` map, oldest attempt first, so
  a stalled trail cannot starve the others.
* The phase runs in the check time the item pass left and never fails the run:
  ``direction_phase`` turns any failure into one warning line.
* It also counts the pending items in no direction, on every run that reads
  the store, with or without directions.

``dworker --mode snapshot|recheck`` serves the two proposal verbs
(``cmd_proposal``): the same reads for a PROPOSED member set, with the rule
that a prefix of results is never a success (``proposal_complete``).

DIRECTION WORKER LINE PROTOCOL: the docstring of :class:`DirectionStream`.

TEST SEAMS (test-only): AITASK_SITREP_REFRESH_TRAIL_GATHER_SH is the drift
helper; AITASK_SITREP_REFRESH_DIRECTION_PAUSE_FIFO pauses the run before the
direction write (point ``refresh:before_direction_write``).
"""

from __future__ import annotations

import argparse
import dataclasses
import datetime as _dt
import json
import math
import os
import re
import selectors
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import sitrep_todo as st  # noqa: E402

SCRIPTS_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WRITER = os.path.join(SCRIPTS_DIR, "aitask_sitrep_todo.sh")
TRAIL_GATHER_SH = os.path.join(SCRIPTS_DIR, "aitask_trail_gather.sh")
STORE_NAME = ".aitask-sitrep"

DEFAULT_BUDGET = 60.0
# Upper bound on --budget: one day. Beyond it a deadline is meaningless, and a
# huge or infinite value would overflow the selector's timeout.
MAX_BUDGET = 86400.0
MAX_RESERVE = 15.0
CALLER_MARGIN = 15.0
GIT_CAP = 20.0
DRIFT_CAP = 15.0
MAX_FOLD_HOPS = 5
MAX_WAVE_TITLE = 60
ATTEMPT_MAX_AGE_DAYS = 7
ATTEMPTS_REL = os.path.join("aitask-sitrep", "refresh_attempts.json")
# The kinds whose failed check says nothing about the item, and the VERDICT states
# such a target may carry instead of a written state.
SKIPPING_KINDS = ("recovery", "priority")
SKIP_STATES = ("unchanged", "unverified")
_TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z\Z")
# An item number (bounded: a huge digit string would exceed int()'s limit).
_ATTEMPT_KEY_RE = re.compile(r"^[1-9][0-9]{0,17}\Z")

# The task-status vocabulary -- what aitask_update.sh / aitask_pick_own.sh
# accept. A record whose status is missing or outside it is unreadable.
VALID_STATUSES = ("Ready", "Editing", "Implementing", "Postponed", "Done", "Folded")

_CHILD_FILE_RE = re.compile(r"t\d+_\d+_")
_TASK_NAME_RE = re.compile(r"^t(\d+(?:_\d+)?)_")
_TRAIL_HANDLE_RE = re.compile(r"^art:trail-[A-Za-z0-9._-]+\Z")
_ENTRY_REF_RE = re.compile(r"^([a-z0-9_-]+)#t?(\d+(?:_\d+)?)\Z")


class WorkerFailure(Exception):
    """A worker-side failure that ends the run (reported as FAILED:<reason>)."""


# --- the shared deadline ------------------------------------------------------

class Deadline:
    """One budget for checks plus write. ``reserve`` is kept for the writer."""

    def __init__(self, budget: float, now=time.monotonic):
        self.budget = max(0.0, float(budget))
        self.reserve = min(MAX_RESERVE, self.budget / 4)
        self._now = now
        self.start = now()

    def check_left(self) -> float:
        return self.start + self.budget - self.reserve - self._now()

    def run_left(self) -> float:
        return self.start + self.budget - self._now()


# --- outcome hygiene ----------------------------------------------------------

_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]")


def clean_text(s: str) -> str:
    """One line, no `|` (the writer refuses it outside titles), no controls."""
    s = _CTRL_RE.sub(" ", str(s)).replace("|", "/")
    return re.sub(r"\s+", " ", s).strip()


def fit_outcome(segments: list) -> str:
    """Join cleaned segments with " · " and fit MAX_OUTCOME: whole trailing
    segments are dropped first, then the text is cut with a trailing "…"."""
    segs = [clean_text(x) for x in segments if clean_text(x)]
    limit = st.MAX_OUTCOME
    while segs:
        text = " · ".join(segs)
        if len(text) <= limit:
            return text
        if len(segs) == 1:
            return text[:limit - 1].rstrip() + "…"
        segs.pop()
    return ""


def fit_with_members(head: str, members: list, tail: list) -> str:
    """`head (m1, m2, …)` + tail segments, shortening the member list first
    (`…+k` names how many were dropped) before fit_outcome drops tail parts."""
    members = [clean_text(m) for m in members]
    for keep in range(len(members), 0, -1):
        shown = ", ".join(members[:keep])
        if keep < len(members):
            shown += f", …+{len(members) - keep}"
        first = f"{head} ({shown})"
        text = " · ".join([clean_text(first)] + [clean_text(t) for t in tail if clean_text(t)])
        if len(text) <= st.MAX_OUTCOME:
            return text
    return fit_outcome([f"{head} (+{len(members)})" if members else head] + list(tail))


# --- targets ------------------------------------------------------------------

@dataclasses.dataclass
class Target:
    num: int
    rev: int
    kind: str
    state: str
    outcome: str
    checked_at: str
    check: str            # task | push | trail | recovery | priority
    ref: str = ""
    trails: tuple = ()
    incarnation: str = ""  # recovery: the episode key the item's context records
    context: "st.ContextEntry | None" = None    # priority: points at the assessment
    dropped: bool = False  # priority: the user dismissed the follow-up itself


def select_targets(store: st.TodoStore) -> list:
    out = []
    dropped = {it.ref for it in store.items.values()
               if it.kind == "task" and it.state == "dismissed"}
    for num in sorted(store.items):
        it = store.items[num]
        if it.state not in ("open", "unknown"):
            continue
        base = dict(num=num, rev=it.rev, kind=it.kind, state=it.state,
                    outcome=it.outcome, checked_at=it.checked_at, ref=it.ref)
        if it.kind == "task" and st.parse_recover_ref(it.ref):
            # A crash-recovery item is not a task reminder: its state comes
            # from the recovery decision table, never from the task's status.
            recorded = st.context_incarnation(store.contexts.get(num)) or ""
            out.append(Target(check="recovery", incarnation=recorded, **base))
            continue
        priority_of = st.parse_priority_ref(it.ref)
        if priority_of:
            out.append(Target(check="priority", context=store.contexts.get(num),
                              dropped=f"t{priority_of}" in dropped, **base))
            continue
        if it.kind == "task" and it.ref and not it.ref.startswith("push:"):
            out.append(Target(check="task", **base))
        elif it.kind == "action" and st.parse_push_ref(it.ref):
            out.append(Target(check="push", **base))
        elif it.kind == "watch":
            ctx = store.contexts.get(num)
            trails = tuple(p for t, p in (ctx.sources if ctx else []) if t == "trail")
            if trails:
                out.append(Target(check="trail", trails=trails, **base))
    return out


def order_targets(targets: list, attempts=None) -> list:
    """Oldest check first: `never`, then ascending ISO stamp; ties by id.

    A recovery target's key is its last ATTEMPT from the ledger (`attempts`,
    {item num: stamp}; a missing entry is `never`), not its `checked_at`,
    which moves only with its evidence. `attempts=None` (no ledger) keys it on
    `checked_at` like every other target."""
    def key(t):
        if attempts is not None and t.check == "recovery":
            stamp = attempts.get(t.num, "never")
        else:
            stamp = t.checked_at
        return (stamp != "never", stamp, t.num)
    return sorted(targets, key=key)


# --- the recovery attempt ledger ----------------------------------------------

def attempts_path(root: str):
    """The ledger path under the root's git common dir, or None (not git, or
    the probe failed -- recovery targets then order by `checked_at`)."""
    try:
        rc, out = _git(root, "rev-parse", "--git-common-dir")
    except subprocess.TimeoutExpired:
        return None
    common = out.strip()
    if rc != 0 or not common:
        return None
    if not os.path.isabs(common):
        common = os.path.join(root, common)
    return os.path.join(os.path.realpath(common), ATTEMPTS_REL)


def _read_ledger(path, section: str) -> dict:
    """One map of the ledger file, or {} (absent, unreadable, malformed)."""
    if not path:
        return {}
    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
    except Exception:  # noqa: BLE001 - OSError, bad JSON, RecursionError, ...
        return {}
    if not isinstance(doc, dict) or doc.get("version") != 1:
        return {}
    raw = doc.get(section)
    return raw if isinstance(raw, dict) else {}


def read_attempts(path) -> dict:
    """{item num: stamp}. Never raises: an absent, unreadable or malformed
    ledger is {}, and a malformed entry is dropped on its own -- a scheduling
    hint must never stop a refresh."""
    raw = _read_ledger(path, "attempts")
    out = {}
    for k, v in raw.items():
        if not (isinstance(k, str) and _ATTEMPT_KEY_RE.match(k)
                and isinstance(v, str) and _TS_RE.match(v)):
            continue
        try:
            out[int(k)] = v
        except ValueError:
            continue
    return out


def read_direction_attempts(path) -> dict:
    """{direction slug: stamp}: the ledger's second map (t2335_2), with the
    same never-raises rule. A ledger written before it existed has none."""
    raw = _read_ledger(path, "directions")
    return {k: v for k, v in raw.items()
            if isinstance(k, str) and st.DIRECTION_RE.match(k)
            and isinstance(v, str) and _TS_RE.match(v)}


def order_directions(slugs: list, attempts: dict) -> list:
    """Oldest attempt first: `never`, then ascending stamp; ties by slug. A
    direction's `checked_at` moves only with its verdict, so, as for recovery
    items, its turn comes from the attempt ledger."""
    def key(slug):
        stamp = attempts.get(slug, "never")
        return (stamp != "never", stamp, slug)
    return sorted(slugs, key=key)


def _days_before(ts: str, days: int) -> str:
    t = _dt.datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ") - _dt.timedelta(days=days)
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def merge_attempts(old: dict, reached, ts: str,
                   max_age_days: int = ATTEMPT_MAX_AGE_DAYS) -> dict:
    """The ledger after a run at `ts` that reached `reached` (item nums, or
    direction slugs for the directions map; finished OR interrupted). Entries older than `max_age_days` are pruned: a
    pruned entry reads `never` again, which can only move its target forward."""
    floor = _days_before(ts, max_age_days)
    out = {n: s for n, s in old.items() if s >= floor}
    for n in reached:
        out[n] = ts
    return out


def write_attempts(path: str, attempts: dict, directions=None) -> None:
    """Atomic replace through `atomic_write` (stage beside the target, then
    rename). Raises OSError. Each caller passes the map it did not change as
    it read it, so neither phase drops the other's stamps."""
    from atomic_write import atomic_write_text
    os.makedirs(os.path.dirname(path), exist_ok=True)
    doc = {"version": 1, "attempts": {str(n): attempts[n] for n in sorted(attempts)}}
    if directions:
        doc["directions"] = {s: directions[s] for s in sorted(directions)}
    atomic_write_text(path, json.dumps(doc, indent=1, sort_keys=True) + "\n")


# --- task lookup --------------------------------------------------------------

@dataclasses.dataclass
class TaskFacts:
    found: str            # active | archived | fold_scan | missing | error
    status: str = ""
    folded_into: str = ""
    receiver: str = ""    # fold_scan: the task whose folded_tasks lists this id
    completed_at: str = ""
    detail: str = ""


def _bare(value) -> str:
    return str(value).strip().lstrip("t")


def _meta_of(text: str):
    import task_yaml
    parsed = task_yaml.parse_frontmatter(text)
    meta = parsed[0] if parsed else None
    return meta if isinstance(meta, dict) else None


def status_problem(meta: dict) -> str:
    """'' for a valid status, else why not: 'no status' (missing, empty or not
    a string) or "invalid status 'X'" (outside VALID_STATUSES)."""
    status = meta.get("status")
    if not isinstance(status, str) or not status.strip():
        return "no status"
    if status.strip() not in VALID_STATUSES:
        return f"invalid status {status.strip()!r}"
    return ""


def _facts(found: str, meta: dict) -> TaskFacts:
    fi = meta.get("folded_into")
    return TaskFacts(found=found, status=str(meta.get("status") or "").strip(),
                     folded_into=_bare(fi) if fi not in (None, "") else "",
                     completed_at=str(meta.get("completed_at") or "").strip())


class TaskIndex:
    """Fail-closed task lookups for ONE root (the shape of
    ``trail_links.lookup_task_meta``, rooted explicitly), with the per-run
    fold-scan cache."""

    def __init__(self, root: str):
        self.root = root
        self.base = Path(root) / "aitasks"
        self._cache = {}
        self._folds = None        # folded id -> [receiver ids]
        self._fold_errors = []

    def lookup(self, tid: str) -> TaskFacts:
        tid = _bare(tid)
        if tid not in self._cache:
            self._cache[tid] = self._lookup(tid)
        return self._cache[tid]

    def _lookup(self, tid: str) -> TaskFacts:
        from archive_iter import checked_glob, find_archived_markdown_by_id
        errors: list = []
        if "_" in tid:
            active = checked_glob(self.base / f"t{tid.split('_', 1)[0]}",
                                  f"t{tid}_*.md", errors)
        else:
            active = [p for p in checked_glob(self.base, f"t{tid}_*.md", errors)
                      if not _CHILD_FILE_RE.match(p.name)]
        if active:
            path = sorted(active)[0]
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
                meta = _meta_of(text)
            except Exception as exc:  # noqa: BLE001 - unreadable is not absent
                return TaskFacts("error", detail=f"{path.name}: {exc}")
            if meta is None:
                return TaskFacts("error", detail=f"{path.name}: unparseable frontmatter")
            why = status_problem(meta)
            if why:
                return TaskFacts("error", detail=f"{path.name}: {why}")
            return _facts("active", meta)
        if errors:
            # The active location could not be listed: an archived copy is not
            # the answer, and absence is not proven.
            return TaskFacts("error", detail=errors[0])
        found = find_archived_markdown_by_id(tid, self.base / "archived", errors=errors)
        if errors:
            return TaskFacts("error", detail=errors[0])
        if found is not None:
            try:
                meta = _meta_of(found[1])
            except Exception as exc:  # noqa: BLE001
                return TaskFacts("error", detail=f"{found[0]}: {exc}")
            if meta is None:
                return TaskFacts("error", detail=f"{found[0]}: unparseable frontmatter")
            why = status_problem(meta)
            if why:
                return TaskFacts("error", detail=f"{found[0]}: {why}")
            return _facts("archived", meta)
        return self._fold_lookup(tid)

    def _fold_lookup(self, tid: str) -> TaskFacts:
        if self._folds is None:
            self._build_folds()
        if self._fold_errors:
            return TaskFacts("error", detail=f"fold scan: {self._fold_errors[0]}")
        receivers = sorted(set(self._folds.get(tid, [])))
        if len(receivers) == 1:
            return TaskFacts("fold_scan", status="Folded", receiver=receivers[0])
        if len(receivers) > 1:
            return TaskFacts("error", detail="listed in the folded_tasks of "
                             + ", ".join("t" + r for r in receivers))
        return TaskFacts("missing")

    def _build_folds(self) -> None:
        """One scan per run: the folded_tasks of every task's AUTHORITATIVE
        record -- the one `_lookup` would read. Precedence per task id, the
        same as `find_archived_markdown_by_id` behind the active file: active,
        then a loose archived file, then the id's OWN numbered ``.tar.zst``,
        then its own ``.tar.gz`` (also when a zst counterpart exists --
        `archived_markdown_sources` yields both twins, and the zst copy ranks
        first, as in the lookup), then the legacy ``old.tar.*``. A stale
        archived copy of an active task, or a copy in some other bundle, is
        never read as a fold relationship.

        Any read or parse failure of a task-named record is a scan error --
        malformed YAML, a missing closing delimiter, and a record with no
        frontmatter at all, active or archived alike: an incomplete scan cannot
        prove where a task went, so the lookup answers unknown."""
        from archive_iter import (archive_path_for_id, archived_markdown_sources,
                                  checked_glob, iter_archive_file,
                                  iter_legacy_archive, read_loose_markdown)
        errors: list = []
        best: dict = {}           # task id -> (rank, meta)
        archived = self.base / "archived"

        def take(name: str, text, rank: int, where) -> None:
            m = _TASK_NAME_RE.match(os.path.basename(name))
            if not m or text is None:
                return
            tid = m.group(1)
            if tid in best and best[tid][0] <= rank:
                return
            try:
                meta = _meta_of(text)
            except Exception as exc:  # noqa: BLE001 - malformed YAML
                errors.append(f"{where}: {name}: {exc}")
                return
            if meta is None:
                errors.append(f"{where}: {name}: unparseable frontmatter")
                return
            best[tid] = (rank, meta)

        # rank 0: active files (parents at the top, children in t<N>/).
        paths = [p for p in checked_glob(self.base, "t*.md", errors)
                 if not _CHILD_FILE_RE.match(p.name)]
        for d in checked_glob(self.base, "t*", errors):
            if re.match(r"^t\d+$", d.name) and d.is_dir():
                paths.extend(checked_glob(d, "t*_*.md", errors))
        for p in paths:
            try:
                take(p.name, p.read_text(encoding="utf-8", errors="replace"), 0, p)
            except OSError as exc:
                errors.append(f"{p}: {exc}")

        def bundle(path: Path) -> None:
            # rank 2: the id's own .tar.zst; rank 3: its own .tar.gz -- the
            # per-id fallback find_archived_markdown_by_id reads when the record
            # is absent from the zst (so a zst copy always wins).
            rank = 2 if path.name.endswith(".tar.zst") else 3
            for name, text in iter_archive_file(path, errors=errors):
                m = _TASK_NAME_RE.match(name)
                if not m:
                    continue
                own = archive_path_for_id(int(m.group(1).split("_")[0]), archived)
                if path not in (own, own.with_suffix("").with_suffix(".tar.gz")):
                    continue      # find_archived_markdown_by_id never reads it
                take(name, text, rank, path)

        # rank 1: loose archived files; then the numbered bundles.
        for kind, path in archived_markdown_sources(archived, errors=errors):
            if kind == "loose":
                take(path.name, read_loose_markdown(path, errors), 1, path)
            else:
                bundle(path)
        # rank 4: the legacy old.tar.zst / old.tar.gz.
        for name, text in iter_legacy_archive(archived, errors=errors):
            take(name, text, 4, archived / "old.tar.*")

        folds: dict = {}
        for tid, (_rank, meta) in best.items():
            listed = meta.get("folded_tasks") or []
            if not isinstance(listed, list):
                listed = [listed]
            for f in listed:
                folds.setdefault(_bare(f), []).append(tid)
        self._folds = folds
        self._fold_errors = errors


@dataclasses.dataclass
class Verdict:
    state: str
    outcome: str


def describe(facts: TaskFacts) -> str:
    """Short live-state label of a task, for receiver/owner mentions."""
    if facts.found == "active":
        return facts.status or "no status"
    if facts.found == "archived":
        return "archived" if facts.status == "Done" else f"archived {facts.status}"
    if facts.found == "fold_scan":
        return f"folded into t{facts.receiver}"
    return "not found" if facts.found == "missing" else "unreadable"


def reminder_verdict(facts: TaskFacts, receiver=None) -> Verdict:
    """A task ITEM (a reminder). `receiver` is the receiving task's facts, used
    only to say where a folded task went."""
    def folded(into: str) -> Verdict:
        if not into:
            return Verdict("done", "folded")
        where = f"folded into t{into}"
        if receiver is not None and receiver.found in ("active", "archived"):
            where += f" (t{into}: {describe(receiver)})"
        return Verdict("done", where)

    if facts.found == "error":
        return Verdict("unknown", f"lookup failed: {facts.detail}")
    if facts.found == "missing":
        return Verdict("unknown", "task file not found")
    if facts.found == "fold_scan":
        return folded(facts.receiver)
    if facts.status == "Folded":
        return folded(facts.folded_into)
    if facts.found == "archived":
        if facts.status == "Done":
            date = facts.completed_at[:10]
            return Verdict("done", f"archived (completed {date})" if date else "archived")
        return Verdict("unknown", f"archived with status {facts.status or '(none)'}")
    if facts.status == "Done":
        return Verdict("done", "status: Done (not yet archived)")
    if not facts.status:
        return Verdict("unknown", "task file has no status")
    return Verdict("open", f"status: {facts.status}")


def landed_state(tid: str, lookup) -> tuple:
    """(landed | open | unverifiable, chain of bare ids) for a trail entry.
    Landed ⇔ the work is Done: a Folded entry follows its receiver."""
    chain = [_bare(tid)]
    for _hop in range(MAX_FOLD_HOPS + 1):
        facts = lookup(chain[-1])
        if facts.found in ("error", "missing"):
            return "unverifiable", chain
        if facts.status == "Done" and facts.found in ("active", "archived"):
            return "landed", chain
        nxt = facts.receiver if facts.found == "fold_scan" else (
            facts.folded_into if facts.status == "Folded" else None)
        if nxt is None:
            if facts.found == "archived":
                return "unverifiable", chain
            return ("open" if facts.status else "unverifiable"), chain
        if not nxt or nxt in chain:
            return "unverifiable", chain
        chain.append(nxt)
    return "unverifiable", chain


# --- project resolution -------------------------------------------------------

class Projects:
    def __init__(self, root: str):
        self.root = root
        self._cache = {}
        self._local = None

    def resolve(self, name: str) -> str:
        if name not in self._cache:
            import sitrep_harvest
            path = sitrep_harvest.resolve_project(name)
            self._cache[name] = path if path and os.path.isdir(path) else ""
        return self._cache[name]

    def local_name(self) -> str:
        if self._local is None:
            try:
                import trail_gather
                self._local = trail_gather.local_project_name()
            except (SystemExit, Exception):  # noqa: BLE001 - absent name ⇒ ""
                self._local = ""
        return self._local


# --- push ---------------------------------------------------------------------

def _git(root: str, *args: str, cap: float = GIT_CAP):
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0")
    try:
        p = subprocess.run(["git", "-C", root, *args], capture_output=True,
                           text=True, timeout=cap, env=env)
    except subprocess.TimeoutExpired:
        raise
    except OSError:
        return 127, ""
    return p.returncode, p.stdout


def _fetched(root: str) -> str:
    rc, out = _git(root, "rev-parse", "--git-common-dir")
    if rc != 0 or not out.strip():
        return "never"
    common = out.strip()
    if not os.path.isabs(common):
        common = os.path.join(root, common)
    try:
        mtime = os.stat(os.path.join(common, "FETCH_HEAD")).st_mtime
    except OSError:
        return "never"
    return time.strftime("%Y-%m-%d %H:%MZ", time.gmtime(mtime))


def push_verdict(root: str, branch: str, sha: str) -> Verdict:
    rc, out = _git(root, "rev-parse", "--is-inside-work-tree")
    if rc != 0 or out.strip() != "true":
        return Verdict("unknown", "not a git repository")
    if _git(root, "check-ref-format", "--branch", branch)[0] != 0:
        return Verdict("unknown", f"invalid branch name {branch}")
    if _git(root, "rev-parse", "--verify", "--quiet", f"{sha}^{{commit}}")[0] != 0:
        return Verdict("unknown", f"commit {sha[:7]} not in this repository")
    if _git(root, "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}")[0] != 0:
        return Verdict("unknown", f"no local branch {branch}")
    no_dest = Verdict("unknown", f"no remote push destination for {branch}")
    rc, out = _git(root, "rev-parse", "--symbolic-full-name", f"{branch}@{{push}}")
    dest = out.strip()
    if rc != 0 or not dest.startswith("refs/remotes/"):
        return no_dest
    # The push remote, from config (the same precedence git uses for @{push}).
    remote = ""
    for key in (f"branch.{branch}.pushRemote", "remote.pushDefault", f"branch.{branch}.remote"):
        rc, val = _git(root, "config", "--get", key)
        if rc == 0 and val.strip():
            remote = val.strip()
            break
    rc, out = _git(root, "remote")
    remotes = out.split() if rc == 0 else []
    if not remote or remote == "." or remote not in remotes \
            or not dest.startswith(f"refs/remotes/{remote}/"):
        return no_dest
    # A remote with no configured URL is NOT "no URL" to `get-url`: git then
    # reports the remote's NAME as its URL. So the raw config must name one.
    rc, raw = _git(root, "config", "--get-all", f"remote.{remote}.url")
    if rc != 0 or not [u for u in raw.splitlines() if u.strip()]:
        return no_dest
    rc_f, fetch = _git(root, "remote", "get-url", "--all", remote)
    rc_p, push = _git(root, "remote", "get-url", "--push", "--all", remote)
    fetch_urls = [u for u in fetch.splitlines() if u.strip()]
    push_urls = [u for u in push.splitlines() if u.strip()]
    if rc_f != 0 or rc_p != 0 or not fetch_urls:
        return no_dest
    if len(fetch_urls) != 1 or push_urls != fetch_urls:
        return Verdict("unknown", f"push URL differs from fetch URL ({remote}); "
                       "not verifiable without network")
    short = dest[len("refs/remotes/"):]
    rc, _ = _git(root, "merge-base", "--is-ancestor", sha, dest)
    if rc == 0:
        return Verdict("done", f"pushed: {sha[:7]} is on {short}")
    if rc != 1:
        return Verdict("unknown", f"cannot compare {sha[:7]} with {short}")
    rc, out = _git(root, "rev-list", "--left-right", "--count",
                   f"refs/heads/{branch}...{dest}")
    counts = out.split()
    if rc != 0 or len(counts) != 2:
        return Verdict("open", f"not pushed: {sha[:7]} is not on {short} "
                       f"(fetched {_fetched(root)})")
    return Verdict("open", f"not pushed: {branch} {counts[0]} ahead / {counts[1]} "
                   f"behind {short} (fetched {_fetched(root)})")


# --- trail --------------------------------------------------------------------

def _drift_helper() -> str:
    """The drift helper: AITASK_SITREP_REFRESH_TRAIL_GATHER_SH (test-only) or
    the real `aitask_trail_gather.sh`."""
    return os.environ.get("AITASK_SITREP_REFRESH_TRAIL_GATHER_SH", "") or TRAIL_GATHER_SH


def _drift_output(root: str, trail: str) -> tuple:
    """Run the drift helper on `trail` (an `art:` handle, which the helper
    resolves itself, or a trail FILE): `(rc, lines)`. `rc` is None when the
    call did not run to an exit (a timeout, an OSError); `lines` are ALL the
    non-empty stdout lines, stripped. Both readers below decide from this
    pair, so neither can lose what the other needs."""
    try:
        p = subprocess.run([_drift_helper(), "drift", "--trail", trail],
                           capture_output=True, text=True, timeout=DRIFT_CAP, cwd=root)
    except (subprocess.TimeoutExpired, OSError):
        return None, []
    return p.returncode, [ln.strip() for ln in p.stdout.splitlines() if ln.strip()]


def run_drift(root: str, handle: str) -> str:
    """The drift text of a trail ITEM's outcome: `drift unavailable` (the call
    failed, exited non-zero or printed nothing), `drift CURRENT`,
    `drift STALE (<number of DRIFT: lines>)`, or `drift error` (the helper
    answered something else, such as its `ERROR:` line)."""
    rc, lines = _drift_output(root, handle)
    if rc is None:
        return "drift unavailable"
    if rc != 0 or not lines:
        return "drift unavailable"
    if lines[0] == "CURRENT":
        return "drift CURRENT"
    if lines[0] == "STALE":
        return f"drift STALE ({sum(1 for ln in lines[1:] if ln.startswith('DRIFT:'))})"
    return "drift error"


def drift_facts(root: str, path: str) -> tuple:
    """`(verdict, first DRIFT code)` of a trail FILE, for a direction's trail
    line: `("current", "")`, `("stale", <code>)`, or `("", "")` when the helper
    gave no verdict -- both of `run_drift`'s error texts, which a direction
    reads as `unreadable`. The caller passes the bytes it hashed, as a file, so
    hash and verdict describe one version of the trail."""
    rc, lines = _drift_output(root, path)
    if rc is None or rc != 0 or not lines:
        return "", ""
    if lines[0] == "CURRENT":
        return "current", ""
    if lines[0] == "STALE":
        for ln in lines[1:]:
            if ln.startswith("DRIFT:"):
                code = ln[len("DRIFT:"):].split("|", 1)[0]
                return "stale", code if st.DRIFT_CODE_RE.match(code) else ""
        return "stale", ""
    return "", ""


def load_trail(handle: str):
    """`trail_discovery.load_trail_blob` through the test seam
    AITASK_SITREP_REFRESH_ARTIFACT_SH (one `artifact get`)."""
    import trail_discovery
    seam = os.environ.get("AITASK_SITREP_REFRESH_ARTIFACT_SH", "")
    if seam:
        trail_discovery.ARTIFACT_SCRIPT = Path(seam)
    return trail_discovery.load_trail_blob(handle)


def entry_label(project: str, tid: str, local: str) -> str:
    return f"t{tid}" if project == local else f"{project}#{tid}"


def trail_verdict(doc: dict, entry_state, drift: str, owner: str = "") -> Verdict:
    """`entry_state(task_ref) -> (state, label)` with state landed / open /
    unverifiable. Pure: the lookups are injected."""
    waves = sorted(doc.get("waves") or [], key=lambda w: w.get("ordinal", 0))
    total = len(waves)
    any_open = False
    nxt = None
    for k, wave in enumerate(waves, start=1):
        pending = []
        for entry in wave.get("entries") or []:
            state, label = entry_state(entry.get("task", ""))
            if state == "open":
                any_open = True
                pending.append(label)
            elif state == "unverifiable":
                pending.append(label + "?")
        if pending and nxt is None:
            nxt = (k, wave, pending)
    gen = str(((doc.get("generation") or {}).get("generated_at")) or "")[:10]
    tail = [drift]
    if gen:
        tail.append(f"generated {gen}")
    if owner:
        tail.append(owner)
    if nxt is None:
        return Verdict("done", fit_outcome([f"all {total} waves landed"] + tail))
    k, wave, pending = nxt
    title = clean_text(wave.get("title") or wave.get("wave_id") or "")
    if len(title) > MAX_WAVE_TITLE:   # a long title must not crowd out the facts
        title = title[:MAX_WAVE_TITLE - 1].rstrip() + "…"
    head = f"next wave {k}/{total} {title}".strip()
    outcome = fit_with_members(f"{head}: {len(pending)} pending", pending, tail)
    return Verdict("open" if any_open else "unknown", outcome)


NEW_EPISODE = "new episode — the crash detector updates it"


def recovery_refresh_verdict(v, key, recorded: str, old_state: str,
                             old_outcome: str) -> Verdict:
    """Map a `sitrep_crash.Verdict` onto a refresh verdict for a recovery item.

    `key` is the freshly derived episode key (None for a row that is not
    stored); `recorded` the item's recorded incarnation. `unverified` and
    `unchanged` are never written (module docstring, "recovery")."""
    if v.row == 1:
        return Verdict("unverified", v.outcome)
    if not recorded:
        return Verdict("unverified", "no recorded incarnation")
    if v.stored and key != recorded:
        return Verdict("unverified", NEW_EPISODE)
    state = "open" if v.stored else v.item_state
    if (state, v.outcome) == (old_state, old_outcome):
        return Verdict("unchanged", v.outcome)
    return Verdict(state, v.outcome)


# --- the worker ---------------------------------------------------------------

class Checker:
    def __init__(self, root: str):
        self.root = root
        self.projects = Projects(root)
        self._indexes = {root: TaskIndex(root)}
        self._recovery = None       # (locks, active tasks), read once per run
        self._recovery_error = ""

    def index(self, root: str) -> TaskIndex:
        if root not in self._indexes:
            self._indexes[root] = TaskIndex(root)
        return self._indexes[root]

    def check(self, t: Target) -> Verdict:
        if t.check == "task":
            return self.check_task(t.ref)
        if t.check == "push":
            branch, sha = st.parse_push_ref(t.ref)
            return push_verdict(self.root, branch, sha)
        if t.check == "trail":
            return self.check_trail(t.trails)
        if t.check == "recovery":
            return self.check_recovery(t)
        if t.check == "priority":
            return self.check_priority(t)
        return Verdict("unknown", f"unsupported check {t.check}")

    def recovery_inputs(self):
        """(locks, active tasks) through sitrep_crash's strict readers, read
        ONCE per run on the first recovery target. A failure is remembered:
        every recovery target of the run is then unverified."""
        import sitrep_crash as sc   # lazy: sitrep_crash imports this module
        if self._recovery is None and not self._recovery_error:
            try:
                self._recovery = (sc.read_locks(self.root), sc.read_active_tasks(self.root))
            except subprocess.TimeoutExpired:
                self._recovery_error = "timed out"
            except Exception as exc:  # noqa: BLE001 - SourceError and any other
                self._recovery_error = clean_text(str(exc) or type(exc).__name__)
        return sc, self._recovery

    def check_recovery(self, t: Target) -> Verdict:
        seam = os.environ.get("AITASK_SITREP_REFRESH_STALL_REF", "")
        if seam and seam == t.ref:
            time.sleep(3600)
        sc, inputs = self.recovery_inputs()
        if inputs is None:
            return Verdict("unverified", fit_outcome(
                [f"inputs unreadable: {self._recovery_error}"]))
        locks, active = inputs
        tid = st.parse_recover_ref(t.ref)
        lock = locks.get(tid)
        task = active.get(tid) or sc.read_inactive_task(self.root, tid, self.index(self.root))
        live = sc.liveness_of(lock) if lock is not None and lock.state == "ok" else ""
        v = sc.recovery_verdict(lock, task, live)
        key = sc.episode_key(tid, lock, t.incarnation) if v.stored else None
        return recovery_refresh_verdict(v, key, t.incarnation, t.state, t.outcome)

    def check_priority(self, t: Target) -> Verdict:
        """Reads the tasks relative to the working directory: the worker runs in
        the canonical root."""
        import priority_assess as pa
        import priority_pending as pp
        tid = st.parse_priority_ref(t.ref)
        question = pp.load_question(os.path.join(self.root, STORE_NAME), t.context, tid)
        task, why = pa.find_task(tid)
        over = pp.settled(question, task, why, dropped=t.dropped)
        if over is not None:
            return Verdict("done", fit_outcome([over]))
        if why:
            return Verdict("unverified", f"task {why}")
        if pp.decision_unknown(question, task):
            return Verdict("unverified", "confirmed, but the stored assessment "
                                         "cannot be read")
        changed = pp.out_of_date(question, task)
        return Verdict("open", fit_outcome([f"out of date: {pp.describe(changed)}"])
                       if changed else "")

    def check_task(self, ref: str) -> Verdict:
        m = st.XREF_RE.match(ref)
        if m:
            proj, tid = m.group(1), m.group(2)
            root = self.projects.resolve(proj)
            if not root:
                return Verdict("unknown", f"cross-repo: project {proj} not resolved")
            v = self._reminder(self.index(root), tid)
            return Verdict(v.state, fit_outcome([f"{proj}: {v.outcome}"]))
        m = st.LOCAL_REF_RE.match(ref)
        if not m:
            return Verdict("unknown", f"unsupported ref {ref}")
        return self._reminder(self.index(self.root), m.group(1))

    @staticmethod
    def _reminder(idx: TaskIndex, tid: str) -> Verdict:
        facts = idx.lookup(tid)
        into = facts.receiver if facts.found == "fold_scan" else (
            facts.folded_into if facts.status == "Folded" else "")
        receiver = idx.lookup(into) if into else None
        v = reminder_verdict(facts, receiver)
        return Verdict(v.state, fit_outcome([v.outcome]))

    def entry_state(self, ref: str) -> tuple:
        local = self.projects.local_name()
        m = _ENTRY_REF_RE.match(ref or "")
        if not m:
            return "unverifiable", clean_text(ref or "?")
        proj, tid = m.group(1), m.group(2)
        root = self.root if proj == local and local else self.projects.resolve(proj)
        if not root:
            return "unverifiable", entry_label(proj, tid, local)
        state, chain = landed_state(tid, self.index(root).lookup)
        label = "→".join(entry_label(proj, c, local) for c in chain)
        return state, label

    def owner_text(self, ref: str) -> str:
        local = self.projects.local_name()
        m = _ENTRY_REF_RE.match(ref or "")
        if not m:
            return ""
        proj, tid = m.group(1), m.group(2)
        if not local or proj != local:
            return f"owner {proj}#{tid}"
        return f"owner t{tid} {describe(self.index(self.root).lookup(tid))}"

    def check_trail(self, trails: tuple) -> Verdict:
        if len(trails) > 1:
            return Verdict("unknown", "several trail sources")
        handle = trails[0]
        if not _TRAIL_HANDLE_RE.match(handle):
            return Verdict("unknown", f"unsupported trail pointer {clean_text(handle)}")
        loaded = load_trail(handle)
        doc, error = loaded[0], loaded[1]
        if doc is None:
            return Verdict("unknown", fit_outcome([f"trail unreadable: {error or handle}"]))
        drift = run_drift(self.root, handle)
        return trail_verdict(doc, self.entry_state, drift, self.owner_text(doc.get("owner", "")))


def _emit(line: str) -> None:
    sys.stdout.write(line + "\n")
    sys.stdout.flush()


def _watch_parent(ppid: int, interval: float = 0.25) -> None:
    """The worker's own backstop: if its parent dies (a caller killed the run
    from outside -- the monitor's runner kills only the direct child), kill the
    worker's whole process group, which includes any helper it is blocked in.
    A daemon thread, so it runs while the main thread waits on a subprocess."""
    import threading

    def loop():
        while True:
            time.sleep(interval)
            if os.getppid() != ppid:
                try:
                    os.killpg(os.getpgrp(), signal.SIGKILL)
                finally:
                    os._exit(1)

    threading.Thread(target=loop, name="parent-watch", daemon=True).start()


def cmd_worker(args) -> int:
    import sitrep_harvest
    _watch_parent(args.parent if args.parent else os.getppid())
    try:
        root, is_git = sitrep_harvest.canonical_root(os.path.abspath(args.root))
    except sitrep_harvest.HarvestFailure as e:
        _emit(f"FAILED:root:{e}")
        return 0
    _emit(f"ROOT:{root}")
    store_dir = os.path.join(root, STORE_NAME)
    if not os.path.isdir(store_dir) or "ESTABLISHED=0" in st.store_state(store_dir):
        _emit("NONE:no_store")
        return 0
    try:
        snapshot = st.load_todo_for_read(store_dir)
    except st.FormatError as e:
        _emit(f"FAILED:store_unusable:{clean_text(e)}")
        return 0
    # The parent runs the direction phase after its item write; this count lets
    # it say how many directions a run with no check time left did not reach.
    _emit(f"DIRECTIONS:{len(st.known_directions(snapshot))}")
    targets = select_targets(snapshot)
    if not targets:
        _emit("NONE:no_targets")
        return 0
    attempts = None
    if is_git and any(t.check == "recovery" for t in targets):
        ledger = attempts_path(root)
        if ledger:
            _emit(f"ATTEMPTS:{ledger}")
            attempts = read_attempts(ledger)
    targets = order_targets(targets, attempts)
    _emit(f"TARGETS:{len(targets)}")
    os.chdir(root)  # the artifact CLI and trail libs are cwd-relative
    checker = Checker(root)
    for t in targets:
        # A failed check of these kinds writes nothing (`unverified`): unreadable
        # evidence says nothing about the item (module docstring, "recovery").
        skipping = t.check in SKIPPING_KINDS
        failed = "unverified" if skipping else "unknown"
        _emit(f"START:c{t.num}|{t.rev}|{t.check if skipping else t.kind}|"
              f"{t.state}|{t.outcome}")
        try:
            v = checker.check(t)
        except subprocess.TimeoutExpired:
            v = Verdict(failed, "timed out")
        except Exception as exc:  # noqa: BLE001 - one target never ends the run
            v = Verdict(failed, f"check error: {type(exc).__name__}")
        _emit(f"VERDICT:c{t.num}|{v.state}|{fit_outcome([v.outcome])}")
    return 0


# --- the direction worker (t2335_2) ---------------------------------------------

def _unreadable_field(pairs) -> str:
    return ",".join(f"{kind}:{key}" for kind, key in pairs)


def _dworker_refresh(sd, store, store_dir: str, root: str, is_git: bool, reader) -> None:
    members = st.direction_members(store)
    slugs = st.known_directions(store)
    _emit(f"UNASSIGNED:{len(st.unassigned_items(store))}")
    if is_git and slugs:
        ledger = attempts_path(root)
        if ledger:
            _emit(f"ATTEMPTS:{ledger}")
            slugs = order_directions(slugs, read_direction_attempts(ledger))
    _emit(f"DTARGETS:{len(slugs)}")
    for slug in slugs:
        record = store.directions.get(slug)
        nums = members.get(slug, [])
        # The stamp is taken BEFORE the reads, from the snapshot the verdict is
        # computed from: the parent sends it back with the verdict, and the
        # writer applies the line only while it still holds.
        stamp = st.direction_stamp(store, slug, nums)
        old_drift = sd.render_drift(record.drift) if record is not None else ""
        _emit(f"DSTART:{slug}|{record.rev if record is not None and record.rev else '-'}|"
              f"{stamp}|{record.freshness if record is not None else 'unknown'}|{old_drift}")
        if record is None:
            # Nothing can hold a verdict for a direction with no block.
            _emit(f"DVERDICT:{slug}|no_record|"
                  f"{sd.render_drift(sd.reasons([('never_summarized', '')]))}")
            continue
        try:
            snap = sd.snapshot_for(store, slug, reader, members=nums)
            fresh, drift = sd.verdict(sd.evidence(record, store_dir, slug, snap))
        except Exception:  # noqa: BLE001 - one direction never ends the run
            fresh, drift = sd.incomplete()
        _emit(f"DVERDICT:{slug}|{fresh}|{sd.render_drift(drift)}")


def _dworker_proposal(sd, store, store_dir: str, mode: str, spec: str, out_dir: str,
                      reader) -> None:
    try:
        with open(spec, encoding="utf-8") as fh:
            proposals = sd.parse_proposal(fh.read(), with_digest=(mode == "recheck"))
        for p in proposals:
            for n in p.members or []:
                if n not in store.items:
                    raise st.RequestError(f"direction {p.slug}: no item c{n}")
            # The writer's rule for `direction-set --next c<N>`: it must name
            # an existing item. A proposal it would refuse must not pass here.
            m = re.match(r"^c([1-9][0-9]*)\Z", p.next or "")
            if m and int(m.group(1)) not in store.items:
                raise st.RequestError(f"direction {p.slug}: next {p.next} names no item")
    except (OSError, st.RequestError) as e:
        _emit(f"BADREQ:{clean_text(e)}")
        return
    _emit(f"DTARGETS:{len(proposals)}")
    for i, p in enumerate(proposals):
        _emit(f"DSTART:{p.slug}|-|-|-|")
        try:
            snap = sd.snapshot_for(store, p.slug, reader, p.members, p.trails, p.next)
            if mode == "recheck":
                # Never short-cut on an equal digest: the retained baseline
                # must still load as `ok` (see sd.differences).
                drift = sd.differences(store_dir, p.slug, p.digest, snap)
                _emit(f"DCHECK:{p.slug}|{p.digest}|{snap.digest}|{sd.render_drift(drift)}")
                continue
            path = ""
            if not snap.too_large:
                path = os.path.join(out_dir, f"snapshot_{i}.txt")
                with open(path, "w", encoding="utf-8", newline="") as fh:
                    fh.write(snap.text)
            _emit(f"DSNAP:{p.slug}|{snap.digest}|{snap.size}|{path}|{len(snap.members)}|"
                  f"{_unreadable_field(snap.unreadable)}")
        except Exception as exc:  # noqa: BLE001 - no result for this direction
            _emit(f"DERROR:{p.slug}|{type(exc).__name__}")


def cmd_dworker(args) -> int:
    """The direction worker: `--mode refresh` computes the verdict of every
    known direction of the store as it is NOW (the parent runs it after its
    item write); `--mode snapshot|recheck` reads the proposal lines of `--spec`.
    It writes nothing but trail bytes and snapshot text under `--out`."""
    import sitrep_direction as sd
    import sitrep_harvest
    _watch_parent(args.parent if args.parent else os.getppid())
    try:
        root, is_git = sitrep_harvest.canonical_root(os.path.abspath(args.root))
    except sitrep_harvest.HarvestFailure as e:
        _emit(f"FAILED:root:{e}")
        return 0
    _emit(f"ROOT:{root}")
    store_dir = os.path.join(root, STORE_NAME)
    if not os.path.isdir(store_dir) or "ESTABLISHED=0" in st.store_state(store_dir):
        _emit("NONE:no_store")
        return 0
    try:
        store = st.load_todo_for_read(store_dir)
    except st.FormatError as e:
        _emit(f"FAILED:store_unusable:{clean_text(e)}")
        return 0
    os.chdir(root)  # the artifact CLI and trail libs are cwd-relative
    # Every temp file of this worker and of the helpers it runs (the trail
    # loader's `artifact get` target among them) goes under --out, which the
    # parent removes: a deadline kill never runs a `finally` in here.
    tempfile.tempdir = args.out
    os.environ["TMPDIR"] = args.out
    reader = sd.Reader(Checker(root), load_trail, drift_facts, args.out)
    if args.mode == "refresh":
        _dworker_refresh(sd, store, store_dir, root, is_git, reader)
    else:
        _dworker_proposal(sd, store, store_dir, args.mode, args.spec, args.out, reader)
    return 0


# --- the parent ---------------------------------------------------------------

class ProtocolError(Exception):
    pass


@dataclasses.dataclass
class Line:
    num: int
    rev: int
    kind: str
    old_state: str
    old_outcome: str
    state: str = ""
    outcome: str = ""
    interrupted: bool = False

    @property
    def skipped(self) -> bool:
        """A line that is reported but never written."""
        return self.state in SKIP_STATES


class Stream:
    """The parent's view of the worker's line stream (pure, unit-tested)."""

    def __init__(self):
        self.root = ""
        self.none = ""
        self.failed = ""
        self.targets = 0
        self.directions = 0      # known directions in the worker's snapshot
        self.attempts = ""       # the recovery attempt ledger's path, if any
        self.lines = []          # finished Line records
        self.open = None         # the START without a VERDICT yet

    def feed(self, raw: str) -> None:
        tag, _, rest = raw.partition(":")
        if tag == "ROOT" and not self.root:
            self.root = rest
        elif (tag == "ATTEMPTS" and self.root and not self.attempts and not self.targets
              and os.path.isabs(rest)):
            self.attempts = rest
        elif tag == "NONE" and self.root:
            self.none = rest
        elif tag == "FAILED":
            self.failed = rest
        elif tag == "TARGETS" and self.root and re.match(r"^\d+\Z", rest):
            self.targets = int(rest)
        elif tag == "DIRECTIONS" and self.root and re.match(r"^\d{1,9}\Z", rest):
            self.directions = int(rest)
        elif tag == "START" and self.root:
            if self.open is not None:
                raise ProtocolError(f"START while c{self.open.num} is open")
            parts = rest.split("|", 4)
            m = re.match(r"^c([1-9][0-9]*)\Z", parts[0])
            if len(parts) != 5 or not m or not re.match(r"^[1-9][0-9]*\Z", parts[1]):
                raise ProtocolError(f"bad START {raw!r}")
            self.open = Line(int(m.group(1)), int(parts[1]), parts[2], parts[3], parts[4])
        elif tag == "VERDICT" and self.root:
            parts = rest.split("|", 2)
            if self.open is None or len(parts) != 3 or parts[0] != f"c{self.open.num}":
                raise ProtocolError(f"VERDICT without its START: {raw!r}")
            allowed = ("open", "done", "unknown")
            if self.open.kind in SKIPPING_KINDS:
                allowed += SKIP_STATES
            if parts[1] not in allowed:
                raise ProtocolError(f"bad VERDICT state {raw!r}")
            self.open.state, self.open.outcome = parts[1], parts[2]
            self.lines.append(self.open)
            self.open = None
        else:
            raise ProtocolError(f"unexpected worker line {raw!r}")

    def close(self, interrupted: bool, budget: float) -> list:
        """The reported lines: finished verdicts, plus the target the deadline
        interrupted (written unknown, with ITS snapshot rev -- or, for one of
        SKIPPING_KINDS, `unverified` and not written)."""
        out = list(self.lines)
        if self.open is not None:
            if not interrupted:
                raise ProtocolError(f"worker ended with c{self.open.num} open")
            self.open.state = ("unverified" if self.open.kind in SKIPPING_KINDS
                               else "unknown")
            self.open.outcome = f"check did not finish within the {budget:g}s budget"
            self.open.interrupted = True
            out.append(self.open)
            self.open = None
        return out


@dataclasses.dataclass
class DLine:
    """One direction's record in the direction worker's stream."""
    slug: str
    rev: int = 0              # 0: no block, or a block that is not stamped yet
    stamp: str = ""
    old_fresh: str = ""
    old_drift: str = ""
    kind: str = ""            # verdict | snap | check | error
    state: str = ""           # verdict: current | stale | unknown | no_record
    drift: str = ""
    interrupted: bool = False
    digest: str = ""          # snap / check: the snapshot's digest now
    saved: str = ""           # check: the digest the proposal was saved with
    size: int = 0
    file: str = ""            # snap: the snapshot text ("" when above the limit)
    pending: int = 0
    unreadable: tuple = ()    # snap: ((kind, key), ...)


class DirectionStream:
    """The parent's view of the direction worker's line stream (pure).

        ROOT:<canonical root>
        NONE:no_store | FAILED:<reason> | BADREQ:<message>
        ATTEMPTS:<ledger path>                 (optional, before DTARGETS)
        UNASSIGNED:<n>                         (refresh mode)
        DTARGETS:<n>
        DSTART:<slug>|<rev or ->|<stamp or ->|<old freshness or ->|<old drift>
        DVERDICT:<slug>|<current|stale|unknown|no_record>|<drift>
        DSNAP:<slug>|<digest>|<bytes>|<file or empty>|<pending>|<kind:key,...>
        DCHECK:<slug>|<saved digest>|<digest now>|<drift>
        DERROR:<slug>|<reason>

    Each DSTART is closed by exactly one of the four result lines.
    """

    def __init__(self):
        self.root = ""
        self.none = ""
        self.failed = ""
        self.bad_request = ""
        self.attempts = ""
        self.unassigned = None
        self.targets = None
        self.lines = []
        self.open = None

    def _close(self, slug: str, raw: str) -> DLine:
        if self.open is None or self.open.slug != slug:
            raise ProtocolError(f"result without its DSTART: {raw!r}")
        ln, self.open = self.open, None
        self.lines.append(ln)
        return ln

    @staticmethod
    def _drift(text: str, raw: str) -> str:
        try:
            st.parse_drift(text)
        except st.RequestError:
            raise ProtocolError(f"bad drift in {raw!r}") from None
        return text

    def feed(self, raw: str) -> None:
        tag, _, rest = raw.partition(":")
        digits = re.compile(r"^\d{1,9}\Z")
        if tag == "ROOT" and not self.root:
            self.root = rest
        elif tag == "NONE" and self.root:
            self.none = rest
        elif tag == "FAILED":
            self.failed = rest
        elif tag == "BADREQ" and self.root:
            self.bad_request = rest
        elif (tag == "ATTEMPTS" and self.root and not self.attempts
              and self.targets is None and os.path.isabs(rest)):
            self.attempts = rest
        elif tag == "UNASSIGNED" and self.root and digits.match(rest):
            self.unassigned = int(rest)
        elif tag == "DTARGETS" and self.root and digits.match(rest):
            self.targets = int(rest)
        elif tag == "DSTART" and self.root:
            if self.open is not None:
                raise ProtocolError(f"DSTART while {self.open.slug} is open")
            parts = rest.split("|", 4)
            if (len(parts) != 5 or not st.DIRECTION_RE.match(parts[0])
                    or not re.match(r"^(-|[1-9][0-9]*)\Z", parts[1])
                    or not (parts[2] == "-" or st.DIGEST_RE.match(parts[2]))
                    or parts[3] not in st.FRESHNESS + ("-",)):
                raise ProtocolError(f"bad DSTART {raw!r}")
            self.open = DLine(parts[0], 0 if parts[1] == "-" else int(parts[1]),
                              parts[2], parts[3], parts[4])
        elif tag == "DVERDICT" and self.root:
            parts = rest.split("|", 2)
            if len(parts) != 3 or parts[1] not in st.FRESHNESS + ("no_record",):
                raise ProtocolError(f"bad DVERDICT {raw!r}")
            drift = self._drift(parts[2], raw)
            if (parts[1] == "current") == bool(drift) and parts[1] in ("current", "stale"):
                raise ProtocolError(f"DVERDICT drift does not fit its state: {raw!r}")
            ln = self._close(parts[0], raw)
            ln.kind, ln.state, ln.drift = "verdict", parts[1], drift
        elif tag == "DSNAP" and self.root:
            parts = rest.split("|", 5)
            if (len(parts) != 6 or not st.DIGEST_RE.match(parts[1])
                    or not digits.match(parts[2]) or not digits.match(parts[4])):
                raise ProtocolError(f"bad DSNAP {raw!r}")
            ln = self._close(parts[0], raw)
            ln.kind, ln.digest, ln.size, ln.file = "snap", parts[1], int(parts[2]), parts[3]
            ln.pending = int(parts[4])
            ln.unreadable = tuple(tuple(tok.split(":", 1)) for tok in parts[5].split(",")
                                  if ":" in tok)
        elif tag == "DCHECK" and self.root:
            parts = rest.split("|", 3)
            if (len(parts) != 4 or not st.DIGEST_RE.match(parts[1])
                    or not st.DIGEST_RE.match(parts[2])):
                raise ProtocolError(f"bad DCHECK {raw!r}")
            drift = self._drift(parts[3], raw)
            ln = self._close(parts[0], raw)
            ln.kind, ln.saved, ln.digest, ln.drift = "check", parts[1], parts[2], drift
        elif tag == "DERROR" and self.root:
            parts = rest.split("|", 1)
            ln = self._close(parts[0], raw)
            ln.kind, ln.drift = "error", parts[1] if len(parts) > 1 else ""
        else:
            raise ProtocolError(f"unexpected direction worker line {raw!r}")

    def close(self, interrupted: bool) -> list:
        """The verdict lines of a REFRESH run: the finished ones, plus the
        direction the deadline interrupted -- `unknown` with `check_incomplete`,
        carrying the rev and stamp of ITS DSTART. Never used for a proposal
        run, where an unfinished direction is no result at all."""
        import sitrep_direction as sd
        out = [ln for ln in self.lines if ln.kind == "verdict"]
        if self.open is not None:
            if not interrupted:
                raise ProtocolError(f"direction worker ended with {self.open.slug} open")
            ln, self.open = self.open, None
            fresh, drift = sd.incomplete()
            ln.kind, ln.state, ln.drift = "verdict", fresh, sd.render_drift(drift)
            ln.interrupted = True
            out.append(ln)
        return out


def proposal_complete(requested: list, stream, interrupted: bool, rc) -> tuple:
    """(complete, missing slugs) of a proposal run (`snapshot` / `recheck`).

    The worker is deadline-bound, so a PREFIX of results must never read as
    the whole answer. Complete means: the worker exited 0, the deadline did
    not interrupt it, no DSTART is open, and it returned exactly one result
    for every requested direction and for no other. The success line of both
    verbs is reachable only through this check."""
    got = [ln.slug for ln in stream.lines if ln.kind in ("snap", "check")]
    missing = [s for s in requested if s not in got]
    complete = (rc == 0 and not interrupted and stream.open is None
                and not stream.failed and not stream.none
                and sorted(got) == sorted(requested))
    return complete, missing


def _kill_group(proc) -> None:
    """SIGKILL the child's whole process group. Only ever called while the
    group leader is still UNREAPED (alive or a zombie): until it is reaped its
    pid -- and so the pgid -- cannot be reused, so this can never hit an
    unrelated group."""
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except OSError:
        pass


def _exited_unreaped(pid: int, timeout: float) -> bool:
    """Wait up to `timeout` for `pid` to exit WITHOUT reaping it (WNOWAIT)."""
    end = time.monotonic() + max(0.0, timeout)
    while True:
        try:
            if os.waitid(os.P_PID, pid, os.WEXITED | os.WNOHANG | os.WNOWAIT):
                return True
        except ChildProcessError:
            return True
        if time.monotonic() >= end:
            return False
        time.sleep(0.02)


def _claim_fds() -> tuple:
    """Lock descriptors of the maintenance claim this run belongs to, or ()."""
    if not os.environ.get("AITASK_MAINTENANCE_LOCK_FDS"):
        return ()
    import maintenance_pass
    return maintenance_pass.inherited_lock_fds()


def supervise(cmd: list, deadline: Deadline, env=None, stream=None):
    """Run a worker in its own session; return (stream, interrupted, rc, err).
    At the check deadline the whole process group is killed. `stream` is the
    line parser (`Stream` for the item worker, `DirectionStream` for the
    direction worker); both workers share this loop."""
    if stream is None:
        stream = Stream()
    errf = tempfile.TemporaryFile()
    try:
        # Under a maintenance claim the worker keeps the claim's lock
        # descriptors (t2443): it runs in its own session, so the claim must
        # last as long as it does. It is NOT wrapped -- `_watch_parent` needs
        # this process as its parent -- and that watchdog is what ends it if
        # we die.
        proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=errf, start_new_session=True, env=env,
                                pass_fds=_claim_fds())
    except OSError as e:
        errf.close()
        raise WorkerFailure(f"worker_spawn:{e.strerror or e}") from None
    sel = selectors.DefaultSelector()
    sel.register(proc.stdout, selectors.EVENT_READ)
    buf = b""
    interrupted = False
    proto = None
    try:
        while True:
            left = deadline.check_left()
            if left <= 0:
                interrupted = True
                break
            if not sel.select(timeout=left):
                continue
            chunk = os.read(proc.stdout.fileno(), 65536)
            if not chunk:
                break
            buf += chunk
            while b"\n" in buf:
                raw, buf = buf.split(b"\n", 1)
                try:
                    stream.feed(raw.decode("utf-8", "replace"))
                except ProtocolError as e:
                    proto = str(e)
                    interrupted = True
                    break
            if proto:
                break
    finally:
        sel.close()
        if not interrupted and not _exited_unreaped(proc.pid, deadline.check_left()):
            interrupted = True
        # Kill the group on EVERY path -- a grandchild must not outlive the
        # run -- and always BEFORE reaping the leader (see _kill_group).
        _kill_group(proc)
        rc = proc.wait()
        proc.stdout.close()
        errf.seek(0)
        err = errf.read().decode("utf-8", "replace")
        errf.close()
    if proto:
        raise WorkerFailure(f"worker_protocol:{clean_text(proto)}")
    return stream, interrupted, rc, err


def _pause(point: str, var: str = "AITASK_SITREP_REFRESH_PAUSE_FIFO") -> None:
    fifo = os.environ.get(var, "")
    if not fifo:
        return
    with open(fifo + ".reached", "w", encoding="utf-8") as fh:
        fh.write(point + "\n")
    with open(fifo, encoding="utf-8") as fh:
        fh.readline()


def run_writer(root: str, batch: str, deadline: Deadline, restart: bool,
               verb=("set-state", "--batch")):
    """One writer verb (`set-state --batch` unless `verb` says otherwise) with
    `batch` on stdin, from what is left of the budget; returns its lines.
    `restart`: the pause seam held the run, so the write gets a fresh reserve."""
    left = deadline.reserve if restart else deadline.run_left()
    if left <= 0:
        raise WorkerFailure("deadline")
    env = dict(os.environ, AITASK_SITREP_DIR=os.path.join(root, STORE_NAME),
               AITASK_SITREP_LOCK_TIMEOUT=str(int(max(1, min(10, left - 3)))))
    # Under a maintenance claim the writer runs behind a deadline of its own
    # (t2443). Its timeout below lives in THIS process; if we are killed, the
    # writer -- in its own session, out of our killer's reach -- would have
    # none. The wrapper holds the claim's lock descriptors until the writer
    # ends and gives the writer none. Without a claim the call is unchanged.
    fds = _claim_fds()
    argv = [WRITER, *verb]
    if fds:
        import maintenance_pass
        argv = maintenance_pass.deadline_argv(max(1.0, left) + 5.0, fds) + argv
    try:
        proc = subprocess.Popen(argv, stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                cwd=root, env=env, start_new_session=True,
                                pass_fds=fds)
    except OSError as e:
        raise WorkerFailure(f"writer:spawn:{e.strerror or e}") from None
    try:
        out, err = proc.communicate(batch.encode("utf-8"), timeout=max(1.0, left))
    except subprocess.TimeoutExpired:
        _kill_group(proc)   # communicate() did not reap it: the pgid is safe
        proc.communicate()
        raise WorkerFailure("writer_timeout") from None
    if proc.returncode == 3:
        raise WorkerFailure("lock_busy")
    if proc.returncode == 4:
        raise WorkerFailure("store_unusable")
    if proc.returncode != 0:
        detail = (err.decode("utf-8", "replace").strip().splitlines() or [""])[-1]
        raise WorkerFailure(f"writer:exit{proc.returncode}:{clean_text(detail)}")
    return out.decode("utf-8", "replace").splitlines()


def _results(writer_lines: list) -> dict:
    res = {}
    for ln in writer_lines:
        for tag, word in (("STATE:c", "applied"), ("STALE:c", "stale"),
                          ("KEPT:c", "kept"), ("NOT_FOUND:c", "not_found")):
            if ln.startswith(tag):
                num = re.match(r"^([0-9]+)", ln[len(tag):])
                if num:
                    res[int(num.group(1))] = word
    return res


# --- run directories ------------------------------------------------------------
#
# Every temp file of a run lives in a directory its PARENT creates and removes.
# A parent killed from outside (a caller's hard timeout) runs no `finally`, so
# a later run reclaims what it left. Ownership is proven by a LOCK, never by a
# pid or an age: the owner holds an exclusive `flock` on `<dir>/.owner.lock`
# for as long as it lives, and the kernel releases it when the process dies,
# however it dies. A pid proves nothing across pid namespaces that share a
# temp directory (`kill(pid, 0)` answers "no such process" for a live owner in
# another namespace), and a timestamp cannot prove that an owner stopped.

TMP_PREFIX = "ait_sitrep_tmp_"
_TMP_NAME_RE = re.compile(r"^ait_sitrep_tmp_[A-Za-z0-9_]+\Z")
OWNER_LOCK = ".owner.lock"
_RUN_LOCKS: dict = {}       # run directory -> the fd holding its owner lock


def make_run_dir(base=None) -> str:
    """A fresh run directory, with this process holding its owner lock.

    The lock file is created under another name, locked, and only then renamed
    to OWNER_LOCK (the lock belongs to the open file, so it survives the
    rename). A sweeper only ever looks at OWNER_LOCK, so the file it can see
    is already locked: there is no moment at which a live directory looks
    abandoned. If the lock cannot be taken the directory has no OWNER_LOCK,
    which a sweeper reads as "unverified" and keeps."""
    import fcntl
    path = tempfile.mkdtemp(prefix=TMP_PREFIX, dir=base)
    try:
        staged = os.path.join(path, ".owner.new")
        fd = os.open(staged, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            os.rename(staged, os.path.join(path, OWNER_LOCK))
        except OSError:
            os.close(fd)
            raise
        _RUN_LOCKS[path] = fd
    except OSError:
        pass
    return path


def remove_run_dir(path: str) -> None:
    """Remove this process's own run directory and release its lock."""
    shutil.rmtree(path, ignore_errors=True)
    fd = _RUN_LOCKS.pop(path, None)
    if fd is not None:
        try:
            os.close(fd)
        except OSError:
            pass


def reclaim_run_dirs(base=None) -> list:
    """Remove run directories that provably have no owner; returns their paths.

    A directory is reclaimed only when ALL hold: its name is a run directory's,
    it is a real directory (not a symlink) owned by this user, it holds a
    regular OWNER_LOCK file, and THIS process could take the exclusive lock on
    that file -- which is positive evidence that no process holds it. Anything
    else is kept: a lock that is held (a live owner, in this pid namespace or
    another), a directory with no lock file, a lock file that cannot be opened
    or locked. Neither a pid nor an age is ever consulted. The tree is removed
    while the lock is held, so two sweepers cannot both act on it.
    Best-effort: one entry's error never stops the sweep, and nothing raises.

    This DELETES. Only a command that may write calls it: a refresh run that
    is not `--dry-run`, and `snapshot`. `--dry-run` and `recheck` promise to
    change nothing and never sweep."""
    import fcntl
    import stat as _stat
    removed = []
    try:
        base = base or tempfile.gettempdir()
        names = os.listdir(base)
    except OSError:
        return removed
    for name in names:
        fd = None
        try:
            if not _TMP_NAME_RE.match(name):
                continue
            path = os.path.join(base, name)
            if path in _RUN_LOCKS:
                continue
            info = os.lstat(path)
            if not _stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid():
                continue
            lock = os.path.join(path, OWNER_LOCK)
            fd = os.open(lock, os.O_RDWR | os.O_NOFOLLOW)
            if not _stat.S_ISREG(os.fstat(fd).st_mode):
                continue
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)   # held -> OSError -> kept
            shutil.rmtree(path, ignore_errors=True)
            if not os.path.lexists(path):
                removed.append(path)
        except Exception:  # noqa: BLE001 - unverified: keep it, go on
            continue
        finally:
            if fd is not None:
                try:
                    os.close(fd)
                except OSError:
                    pass
    return removed


def _dworker_cmd(mode: str, root: str, out_dir: str, spec: str = "") -> list:
    cmd = [sys.executable, os.path.abspath(__file__), "dworker", "--mode", mode,
           "--root", root, "--parent", str(os.getpid()), "--out", out_dir]
    return cmd + (["--spec", spec] if spec else [])


def _freshness_results(writer_lines: list) -> dict:
    """{slug: result word} from `direction-freshness --batch` output."""
    res = {}
    for ln in writer_lines:
        tag, _, rest = ln.partition(":")
        parts = rest.split("|")
        if tag == "FRESHNESS":
            res[parts[0]] = "applied"
        elif tag == "STALE":
            res[parts[0]] = "stale"
        elif tag == "NOT_FOUND":
            res[parts[0]] = "not_found"
        elif tag == "KEPT":
            res[parts[0]] = "kept:" + (parts[1] if len(parts) > 1 else "")
    return res


def direction_phase(root: str, hint: int, deadline: Deadline, ts: str,
                    dry_run: bool) -> tuple:
    """Phase 2 of a run: (output lines, whether any direction was checked).

    Runs after the item write, so the direction worker's snapshot holds the
    states this pass just wrote and its stamps cover the bumped item revs. It
    never raises and never changes the run's exit status: any failure is one
    `REFRESH_WARN:directions_failed|<reason>` line, and the item results
    stand. `hint` is the item worker's count of known directions, used only
    to say how many were not reached when no check time is left."""
    out = []
    not_reached = f"REFRESH_WARN:directions_not_reached|{hint} not reached"
    if deadline.check_left() <= 0:
        return (out + [not_reached] if hint > 0 else out), False
    checked = False
    try:
        tmp = make_run_dir()
        try:
            ds, interrupted, rc, _err = supervise(_dworker_cmd("refresh", root, tmp),
                                                  deadline, stream=DirectionStream())
        finally:
            remove_run_dir(tmp)
        if ds.failed:
            raise WorkerFailure(ds.failed)
        if ds.none:
            return out, False
        if not ds.root:
            raise WorkerFailure("deadline" if interrupted else f"worker:{rc}")
        if not interrupted and rc != 0:
            raise WorkerFailure(f"worker:{rc}")
        lines = ds.close(interrupted)
        if ds.unassigned is not None:
            out.append(f"REFRESH_UNASSIGNED:{ds.unassigned}")
        if ds.targets is None:      # cut before the directions were counted
            return (out + [not_reached] if hint > 0 else out), False
        if ds.targets == 0:
            return out, False
        checked = True
        results, written = {}, []
        for ln in lines:
            if ln.state == "no_record":
                results[ln.slug] = "no_record"
            elif not ln.rev:
                results[ln.slug] = "unversioned"
            elif (ln.state, ln.drift) == (ln.old_fresh, ln.old_drift):
                # `checked_at` means "verdict last changed": an equal verdict
                # sends no line, so the block keeps its stamp and its rev.
                results[ln.slug] = "unchanged"
            else:
                written.append(ln)
        batch = "".join(f"{ln.slug}|{ln.rev}|{ln.stamp}|{ln.state}|{ts}|{ln.drift}\n"
                        for ln in written)
        log = os.environ.get("AITASK_SITREP_REFRESH_BATCH_LOG", "")
        if log:
            with open(log + ".directions", "w", encoding="utf-8") as fh:
                fh.write(batch)
        if dry_run:
            results.update({ln.slug: "dry_run" for ln in written})
        elif written:
            var = "AITASK_SITREP_REFRESH_DIRECTION_PAUSE_FIFO"
            paused = bool(os.environ.get(var))
            _pause("refresh:before_direction_write", var)
            results.update(_freshness_results(run_writer(
                root, batch, deadline, paused, verb=("direction-freshness", "--batch"))))
        if ds.attempts and not dry_run:
            try:
                write_attempts(ds.attempts, read_attempts(ds.attempts),
                               merge_attempts(read_direction_attempts(ds.attempts),
                                              [ln.slug for ln in lines], ts))
            except OSError as e:
                out.append(f"REFRESH_WARN:attempts_unwritable|{clean_text(e.strerror or e)}")
        counts = dict(checked=len(lines), changed=0, unknown=0, refused=0)
        rows = []
        for ln in lines:
            res = results.get(ln.slug, "not_found")
            new = "stale" if ln.state == "no_record" else ln.state
            rows.append(f"REFRESH_DIRECTION:{ln.slug}|{ln.old_fresh}->{new}|{res}|{ln.drift}")
            if res in ("applied", "dry_run"):
                counts["changed"] += 1
            if res in ("applied", "dry_run", "unchanged") and new == "unknown":
                counts["unknown"] += 1
            if res == "stale" or res == "not_found" or res.startswith("kept:"):
                counts["refused"] += 1
        if counts["unknown"]:
            out.append(f"REFRESH_WARN:direction_unknown|{counts['unknown']} unknown")
        left = ds.targets - len(lines)
        if left > 0:
            out.append(f"REFRESH_WARN:directions_not_reached|{left} not reached")
        out.extend(rows)
        out.append("REFRESH_DIRECTIONS:" + "|".join(f"{k}={v}" for k, v in counts.items()))
    except (WorkerFailure, ProtocolError, OSError) as e:
        out.append(f"REFRESH_WARN:directions_failed|{clean_text(e)}")
    return out, checked


def cmd_proposal(args) -> int:
    """`snapshot` / `recheck`: the two reads a proposal is saved with.

    stdin holds one line per direction (`sitrep_direction.parse_proposal`).
    `snapshot` builds each direction's snapshot and retains it through the
    writer; `recheck` builds it again and compares it with the digest the
    proposal was drafted from. Both run the direction worker under the run's
    deadline and succeed only for a COMPLETE run (`proposal_complete`)."""
    import sitrep_direction as sd
    mode = args.op
    tag = mode.upper()
    try:
        proposals = sd.parse_proposal(sys.stdin.read(), with_digest=(mode == "recheck"))
    except st.RequestError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 2
    requested = [p.slug for p in proposals]
    saved = {p.slug: p.digest for p in proposals}
    deadline = Deadline(args.budget)
    if mode == "snapshot":      # `recheck` is read-only: it never sweeps
        reclaim_run_dirs()
    tmp = make_run_dir()
    try:
        spec = os.path.join(tmp, "spec.txt")
        with open(spec, "w", encoding="utf-8") as fh:
            fh.write("".join(
                "|".join([p.slug,
                          "=" if p.members is None else (",".join(f"c{n}" for n in p.members) or "-"),
                          "=" if p.trails is None else (",".join(p.trails) or "-"),
                          "=" if p.next is None else (p.next or "-")]
                         + ([p.digest] if mode == "recheck" else [])) + "\n"
                for p in proposals))
        try:
            ds, interrupted, rc, err = supervise(
                _dworker_cmd(mode, args.root, tmp, spec), deadline, stream=DirectionStream())
        except WorkerFailure as e:
            print(f"{tag}_FAILED:{e}")
            return 1
        if ds.bad_request:
            print(f"Error: {ds.bad_request}", file=sys.stderr)
            return 2
        if ds.failed or ds.none:
            print(f"{tag}_FAILED:{ds.failed or ds.none}")
            return 1
        if not ds.root:
            if err.strip():
                sys.stderr.write(err)
            print(f"{tag}_FAILED:deadline" if interrupted else f"{tag}_FAILED:worker:{rc}")
            return 1
        complete, missing = proposal_complete(requested, ds, interrupted, rc)
        done = {}
        for ln in ds.lines:
            if ln.kind in ("snap", "check"):
                done.setdefault(ln.slug, ln)
        retained = refused = changed = 0
        for slug in requested:
            ln = done.get(slug)
            if ln is None:
                continue
            if mode == "recheck":
                # Same needs BOTH: an equal digest and no reason against the
                # save (an equal digest over an unusable baseline has one).
                if ln.digest == saved[slug] and not ln.drift:
                    print(f"RECHECK_SAME:{slug}|{ln.digest}")
                    continue
                changed += 1
                print(f"RECHECK_CHANGED:{slug}|{saved[slug]}|{ln.digest}")
                for code, count, keys in st.parse_drift(ln.drift):
                    print(f"RECHECK_REASON:{slug}|{code}|{count}|{'+'.join(keys)}")
                continue
            if not ln.file:
                refused += 1
                print(f"SNAPSHOT_TOO_LARGE:{slug}|{ln.size}|{st.MAX_BASELINE_BYTES}")
                continue
            rel = f"baselines/{ln.digest}.txt"
            try:
                if os.path.dirname(os.path.realpath(ln.file)) != os.path.realpath(tmp):
                    raise WorkerFailure("snapshot_path")
                with open(ln.file, encoding="utf-8", newline="") as fh:
                    text = fh.read()
                res = run_writer(ds.root, text, deadline, False, verb=("retain-baseline",))
                if f"RETAINED_BASELINE:{rel}|{ln.digest}" not in res:
                    raise WorkerFailure("retain_mismatch")
            except (WorkerFailure, OSError) as e:
                print(f"SNAPSHOT_FAILED:{clean_text(e)}")
                return 1
            retained += 1
            print(f"SNAPSHOT:{slug}|{ln.digest}|{rel}|{ln.pending}|{len(ln.unreadable)}")
            for kind, key in ln.unreadable:
                print(f"SNAPSHOT_UNREADABLE:{slug}|{kind}|{key}")
        if not complete:
            for slug in missing:
                print(f"{tag}_INCOMPLETE:{slug}")
            print(f"{tag}_FAILED:incomplete|{len(requested) - len(missing)} of {len(requested)}")
            return 1
        if mode == "recheck":
            if changed:
                print(f"RECHECK:changed|{changed}")
                return 1
            print("RECHECK:same")
            return 0
        print(f"SNAPSHOTS:{retained}|{refused}")
        return 0
    finally:
        remove_run_dir(tmp)


def cmd_run(args) -> int:
    # The item worker's temp files (the trail loader's among them) live in a
    # directory this parent owns: the deadline kills the worker's group, and a
    # killed process cleans nothing up. If THIS process is killed from outside
    # its `finally` does not run either: the next WRITING run reclaims the
    # directory (`--dry-run` changes nothing, so it does not sweep).
    if not args.dry_run:
        reclaim_run_dirs()
    tmp = make_run_dir()
    try:
        return _run(args, tmp)
    finally:
        remove_run_dir(tmp)


def _run(args, tmp: str) -> int:
    budget = args.budget
    deadline = Deadline(budget)
    try:
        ts = st.now_ts()
    except st.RequestError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 2
    cmd = [sys.executable, os.path.abspath(__file__), "worker", "--root", args.root,
           "--parent", str(os.getpid())]
    try:
        stream, interrupted, rc, err = supervise(cmd, deadline,
                                                 env=dict(os.environ, TMPDIR=tmp))
    except WorkerFailure as e:
        print(f"REFRESH_FAILED:{e}")
        return 1
    if stream.failed:
        print(f"REFRESH_FAILED:{stream.failed}")
        return 1
    if not stream.root:
        if err.strip():
            sys.stderr.write(err)
        print("REFRESH_FAILED:deadline" if interrupted else f"REFRESH_FAILED:worker:{rc}")
        return 1
    if stream.none and stream.none != "no_targets":
        print(f"REFRESH_NONE:{stream.none}")
        return 0
    if not interrupted and rc != 0:
        if err.strip():
            sys.stderr.write(err)
        print(f"REFRESH_FAILED:worker:{rc}")
        return 1
    if stream.none:
        # No item target. The direction phase still runs: it owns the
        # unassigned count, and the store may hold directions to check.
        d_lines, d_checked = direction_phase(stream.root, stream.directions, deadline,
                                             ts, args.dry_run)
        for ln in d_lines:
            print(ln)
        print("REFRESHED:checked=0|changed=0|stale=0|kept=0|unknown=0" if d_checked
              else f"REFRESH_NONE:{stream.none}")
        return 0
    try:
        lines = stream.close(interrupted, budget)
    except ProtocolError as e:
        print(f"REFRESH_FAILED:worker_protocol:{clean_text(e)}")
        return 1
    not_reached = stream.targets - len(lines)
    if not_reached > 0:
        print(f"REFRESH_WARN:budget_exhausted|{not_reached} not reached")
    if not lines:
        print("REFRESH_FAILED:deadline")
        return 1
    # Skipped recovery lines (`unchanged` / `unverified`) are reported, never
    # written: their item keeps its evidence stamp and its rev.
    written = [ln for ln in lines if not ln.skipped]
    batch = "".join(f"c{ln.num}|{ln.rev}|{ln.state}|{ts}|{ln.outcome}\n" for ln in written)
    log = os.environ.get("AITASK_SITREP_REFRESH_BATCH_LOG", "")
    if log:
        with open(log, "w", encoding="utf-8") as fh:
            fh.write(batch)
    if args.dry_run:
        results = {ln.num: "dry_run" for ln in written}
    elif not written:
        results = {}
    else:
        paused = bool(os.environ.get("AITASK_SITREP_REFRESH_PAUSE_FIFO"))
        _pause("refresh:before_write")
        try:
            results = _results(run_writer(stream.root, batch, deadline, paused))
        except WorkerFailure as e:
            print(f"REFRESH_FAILED:{e}")
            return 1
    if stream.attempts and not args.dry_run:
        reached = [ln.num for ln in lines if ln.kind == "recovery"]
        try:
            write_attempts(stream.attempts,
                           merge_attempts(read_attempts(stream.attempts), reached, ts),
                           read_direction_attempts(stream.attempts))
        except OSError as e:
            print(f"REFRESH_WARN:attempts_unwritable|{clean_text(e.strerror or e)}")
    unverified = sum(1 for ln in lines if ln.state == "unverified")
    if unverified:
        print(f"REFRESH_WARN:unverified|{unverified} not verified")
    counts = dict(checked=len(lines), changed=0, stale=0, kept=0, unknown=0)
    for ln in lines:
        if ln.skipped:
            print(f"REFRESH_ITEM:c{ln.num}|{ln.kind}|{ln.old_state}->{ln.old_state}|"
                  f"{ln.state}|{ln.outcome}")
            continue
        res = results.get(ln.num, "not_found")
        print(f"REFRESH_ITEM:c{ln.num}|{ln.kind}|{ln.old_state}->{ln.state}|{res}|{ln.outcome}")
        if res in ("applied", "dry_run"):
            if (ln.state, ln.outcome) != (ln.old_state, ln.old_outcome):
                counts["changed"] += 1
            if ln.state == "unknown":
                counts["unknown"] += 1
        elif res in ("stale", "kept"):
            counts[res] += 1
    # Phase 2, after the item write: the directions (and the unassigned count)
    # of the store as this pass left it. It cannot fail the run.
    for ln in direction_phase(stream.root, stream.directions, deadline, ts,
                              args.dry_run)[0]:
        print(ln)
    print("REFRESHED:" + "|".join(f"{k}={v}" for k, v in counts.items()))
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="sitrep_refresh.py")
    sub = p.add_subparsers(dest="op", required=True)
    r = sub.add_parser("run")
    r.add_argument("--root", default=".")
    r.add_argument("--budget", type=float, default=None)
    r.add_argument("--dry-run", action="store_true")
    for name in ("snapshot", "recheck"):
        q = sub.add_parser(name)
        q.add_argument("--root", default=".")
        q.add_argument("--budget", type=float, default=None)
    w = sub.add_parser("worker")
    w.add_argument("--root", required=True)
    w.add_argument("--parent", type=int, default=0)
    d = sub.add_parser("dworker")
    d.add_argument("--mode", required=True, choices=("refresh", "snapshot", "recheck"))
    d.add_argument("--root", required=True)
    d.add_argument("--parent", type=int, default=0)
    d.add_argument("--spec", default="")
    d.add_argument("--out", required=True)
    return p


def main(argv=None) -> int:
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as e:
        return 2 if e.code else 0
    if args.op == "worker":
        return cmd_worker(args)
    if args.op == "dworker":
        return cmd_dworker(args)
    if args.budget is None:
        raw = os.environ.get("AITASK_SITREP_REFRESH_BUDGET", "")
        try:
            args.budget = float(raw) if raw else DEFAULT_BUDGET
        except ValueError:
            print(f"Error: AITASK_SITREP_REFRESH_BUDGET={raw!r} is not a number",
                  file=sys.stderr)
            return 2
    if not math.isfinite(args.budget) or not 0 <= args.budget <= MAX_BUDGET:
        print(f"Error: the budget must be a number of seconds between 0 and {MAX_BUDGET:g} "
              f"(got {args.budget!r})", file=sys.stderr)
        return 2
    if args.op in ("snapshot", "recheck"):
        return cmd_proposal(args)
    return cmd_run(args)


if __name__ == "__main__":
    sys.exit(main())
