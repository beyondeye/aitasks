#!/usr/bin/env python3
"""Direction freshness: snapshots, differences and the verdict (t2335_2).

A direction's summary is saved with the digest of a BASELINE SNAPSHOT: the
inputs the summary was written from, one per line (grammar and storage:
``lib/sitrep_todo.py``, ``parse_baseline`` / ``retain-baseline``). This module
builds the snapshot of a direction as it is NOW, compares it with the retained
one line by line, and decides ``current`` / ``stale`` / ``unknown`` with named
reasons. The refresh (``lib/sitrep_refresh.py``) runs it; the agent never
computes a verdict. Contract: ``aidocs/framework/sitrep.md``, "Directions".

SNAPSHOT VALUES (the store treats them as opaque; they are defined here).

* ``member: c<N>|<state>|<ref>`` -- the pending members (state open / unknown).
* ``task: <ref>|<value>`` -- one line per task ref a pending member names
  (``t<N>[_<M>]`` or ``<project>#<N>[_<M>]``, any item kind). Value: the status
  of an active task (``Ready`` ... ``Done``, ``Folded``), ``archived:<status>``,
  ``folded:t<N>`` (the file is gone, another task's ``folded_tasks`` lists it),
  ``missing``, or ``unreadable``.
* ``trail: <handle>|<value>`` -- one line per linked trail. Value:
  ``<12 hex>:current`` or ``<12 hex>:stale`` -- the content hash of the fetched
  trail blob and ITS drift verdict -- or ``unreadable``.
* ``next: <key>|<value>`` -- ``valid`` (a pending item, an active task that is
  not Done or Folded), ``closed``, ``missing`` or ``unreadable``.

An input that cannot be read has the VALUE ``unreadable``; it is never left
out, so a proposal can be saved while a trail or a cross-repo task is out of
reach. That never reads ``current``: see ``verdict``.

A TRAIL'S HASH AND VERDICT COME FROM THE SAME BYTES. ``Reader.trail_value``
fetches the blob once, hashes those bytes and hands the SAME bytes to the drift
helper as a file. Resolving the handle a second time could pair version A's
hash with version B's verdict when the handle is repointed in between.

VERDICT. The evidence is collected first, each part on its own (``evidence``),
and combined after (``verdict``); no part hides another:

* N -- never summarised: the record has no digest (``never_summarized``).
* U -- could not be read: the snapshot is above the store's size limit
  (``baseline_too_large``); the record's baseline does not load as ``ok``
  (``baseline_unreadable``); a current value is ``unreadable``
  (``trail_unreadable`` / ``task_unreadable``, one cause per key).
* C -- classified differences between baseline and snapshot (``classify``).

``unknown`` when U is not empty, with N, U and C together -- everything that
was established. Otherwise ``stale`` / ``never_summarized`` when N holds;
``current`` when the digests are equal; else ``stale`` with C, or
``inputs_changed`` when no difference was classified (a task going from Ready
to Implementing is one).

This module does no subprocess call of its own and does not import the
refresh: the readers it needs are injected (``Reader``), so the tables are
unit-testable without a repository.
"""

from __future__ import annotations

import hashlib
import os
import re
import sys
from dataclasses import dataclass, field

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import sitrep_todo as st  # noqa: E402

UNREADABLE = "unreadable"

# The reason vocabulary, in the order reasons are written.
VOCABULARY = (
    "never_summarized",
    "baseline_too_large", "baseline_unreadable", "check_incomplete",
    "trail_unreadable", "task_unreadable",
    "member_added", "member_closed", "member_removed",
    "task_completed", "task_archived", "task_deleted",
    "trail_stale", "trail_new_version",
    "next_invalid",
    "inputs_changed",
)
# The codes that only ever accompany an `unknown` verdict.
UNKNOWN_CODES = ("baseline_too_large", "baseline_unreadable", "check_incomplete",
                 "trail_unreadable", "task_unreadable")

# A task that can still be the next step of a direction.
OPEN_STATUSES = ("Ready", "Editing", "Implementing", "Postponed")
PENDING_STATES = ("open", "unknown")

_ITEM_KEY_RE = re.compile(r"^c([1-9][0-9]*)\Z")
_TRAIL_VALUE_RE = re.compile(r"^([0-9a-f]{12}):(current|stale)\Z")


def is_task_ref(ref: str) -> bool:
    """A local or cross-repo task ref in canonical form (an item's `ref`)."""
    return bool(ref) and bool(st.LOCAL_REF_RE.match(ref) or st.XREF_RE.match(ref))


# --- reading the inputs ---------------------------------------------------------

class Reader:
    """The inputs outside the store, each read at most once per run.

    `checker` gives the fail-closed task lookups (`.root`, `.index(root)`,
    `.projects.resolve(name)` -- the refresh's `Checker`). `load_blob(handle)`
    returns a `trail_discovery.load_trail_blob` result; `drift_facts(root,
    path)` returns `("current" | "stale" | "", first DRIFT code)` for a trail
    FILE. `tmp_dir` is a private directory for the fetched trail bytes.
    """

    def __init__(self, checker, load_blob, drift_facts, tmp_dir: str):
        self.checker = checker
        self._load_blob = load_blob
        self._drift_facts = drift_facts
        self._tmp_dir = tmp_dir
        self._trails: dict = {}

    def task_value(self, ref: str) -> str:
        m = st.XREF_RE.match(ref)
        if m and not st.LOCAL_REF_RE.match(ref):
            root = self.checker.projects.resolve(m.group(1))
            if not root:
                return UNREADABLE
            tid = m.group(2)
        else:
            m = st.LOCAL_REF_RE.match(ref)
            if not m:
                return UNREADABLE
            root, tid = self.checker.root, m.group(1)
        facts = self.checker.index(root).lookup(tid)
        if facts.found == "missing":
            return "missing"
        if facts.found == "fold_scan" and facts.receiver:
            return f"folded:t{facts.receiver}"
        if facts.found == "archived" and facts.status:
            return f"archived:{facts.status}"
        if facts.found == "active" and facts.status:
            return facts.status
        return UNREADABLE

    def trail_value(self, handle: str) -> tuple:
        """(value, first drift code). One fetch per handle: the hash and the
        drift verdict are both computed from the bytes of that one fetch."""
        if handle not in self._trails:
            self._trails[handle] = self._read_trail(handle)
        return self._trails[handle]

    def _read_trail(self, handle: str) -> tuple:
        loaded = self._load_blob(handle)
        doc = loaded[0] if loaded else None
        blob_hash = getattr(loaded, "blob_hash", "") or ""
        raw = getattr(loaded, "blob_raw", b"") or b""
        m = re.match(r"^sha256:([0-9a-f]{64})\Z", blob_hash)
        if doc is None or not m or not raw:
            return UNREADABLE, ""
        if "sha256:" + hashlib.sha256(raw).hexdigest() != blob_hash:
            return UNREADABLE, ""
        path = os.path.join(self._tmp_dir, f"trail_{len(self._trails)}.json")
        try:
            with open(path, "wb") as fh:
                fh.write(raw)
        except OSError:
            return UNREADABLE, ""
        state, code = self._drift_facts(self.checker.root, path)
        if state not in ("current", "stale"):
            return UNREADABLE, ""
        return f"{m.group(1)[:12]}:{state}", code if state == "stale" else ""

    def next_value(self, store, key: str) -> str:
        m = _ITEM_KEY_RE.match(key)
        if m:
            item = store.items.get(int(m.group(1)))
            if item is None:
                return "missing"
            return "valid" if item.state in PENDING_STATES else "closed"
        value = self.task_value(key)
        if value in (UNREADABLE, "missing"):
            return value
        return "valid" if value in OPEN_STATUSES else "closed"


# --- the snapshot -----------------------------------------------------------------

@dataclass
class Snapshot:
    slug: str
    members: list = field(default_factory=list)      # [(num, state, ref)]
    tasks: list = field(default_factory=list)        # [(ref, value)]
    trails: list = field(default_factory=list)       # [(handle, value)]
    next: "tuple | None" = None                      # (key, value)
    trail_codes: dict = field(default_factory=dict)  # handle -> first drift code
    all_members: frozenset = frozenset()             # every member, any state
    text: str = ""
    digest: str = ""
    size: int = 0

    @property
    def unreadable(self) -> list:
        """[(kind, key)] of the inputs whose value is `unreadable`."""
        out = [("task", k) for k, v in self.tasks if v == UNREADABLE]
        out += [("trail", k) for k, v in self.trails if v == UNREADABLE]
        if self.next is not None and self.next[1] == UNREADABLE:
            out.append(("next", self.next[0]))
        return out

    @property
    def too_large(self) -> bool:
        return self.size > st.MAX_BASELINE_BYTES


def render_snapshot(snap: Snapshot) -> str:
    """The snapshot in the store's grammar: kinds in order, keys sorted (item
    ids by number, the rest by bytes), a final newline."""
    lines = [st.BASELINE_HEADER, f"direction: {snap.slug}"]
    lines += [f"member: c{n}|{state}|{ref}" for n, state, ref in sorted(snap.members)]
    lines += [f"task: {k}|{v}" for k, v in sorted(snap.tasks)]
    lines += [f"trail: {k}|{v}" for k, v in sorted(snap.trails)]
    if snap.next is not None:
        lines.append(f"next: {snap.next[0]}|{snap.next[1]}")
    return "\n".join(lines) + "\n"


def build_snapshot(slug: str, members: list, tasks: list, trails: list,
                   nxt=None, trail_codes=None, all_members=()) -> Snapshot:
    """Assemble a snapshot from already-read values and seal it (text, digest,
    size). A snapshot within the size limit is checked against the store's own
    parser: text this module renders must be text the store accepts."""
    snap = Snapshot(slug=slug, members=sorted(members), tasks=sorted(tasks),
                    trails=sorted(trails), next=nxt,
                    trail_codes=dict(trail_codes or {}),
                    all_members=frozenset(all_members))
    snap.text = render_snapshot(snap)
    data = snap.text.encode("utf-8")
    snap.size = len(data)
    snap.digest = hashlib.sha256(data).hexdigest()[:16]
    if not snap.too_large:
        st.parse_baseline(snap.text)
    return snap


def snapshot_for(store, slug: str, reader: Reader, members=None, trails=None,
                 nxt=None) -> Snapshot:
    """The snapshot of `slug`: its stored inputs, or a PROPOSED set.

    `members` (item nums), `trails` (handles) and `nxt` (a next key, "" for
    none) each default to what the store holds. Only the pending members are
    listed, as in every baseline. Raises `st.RequestError` for a proposed
    member that is no item.
    """
    record = store.directions.get(slug)
    if members is None:
        nums = list(st.direction_members(store).get(slug, []))
    else:
        nums = sorted(set(members))
        for n in nums:
            if n not in store.items:
                raise st.RequestError(f"no item c{n}")
    if trails is None:
        trails = list(record.trails) if record is not None else []
    if nxt is None:
        nxt = record.next if record is not None else ""
    pending = [(n, store.items[n].state, store.items[n].ref) for n in nums
               if store.items[n].state in PENDING_STATES]
    refs = sorted({ref for _n, _s, ref in pending if is_task_ref(ref)})
    tasks = [(ref, reader.task_value(ref)) for ref in refs]
    trail_lines, codes = [], {}
    for handle in trails:
        value, code = reader.trail_value(handle)
        trail_lines.append((handle, value))
        if code:
            codes[handle] = code
    next_line = (nxt, reader.next_value(store, nxt)) if nxt else None
    return build_snapshot(slug, pending, tasks, trail_lines, next_line, codes, nums)


# --- differences ------------------------------------------------------------------

def _trail_key(handle: str, code: str) -> str:
    """`<handle>=<the trail's first drift code>` when that is a legal sample
    key, else the handle alone."""
    if code and st.DRIFT_CODE_RE.match(code):
        composite = f"{handle}={code}"
        if st.DRIFT_KEY_RE.match(composite):
            return composite
    return handle


def classify(baseline, snap: Snapshot) -> list:
    """The classified differences between a parsed baseline and the snapshot:
    [(code, key)] in vocabulary order. A value that is `unreadable` NOW is not
    classified here (it is its own evidence). A difference with no rule -- a
    member's state or ref, a task going from Ready to Implementing, a changed
    trail or next KEY -- yields nothing: the caller reports `inputs_changed`
    when the digests differ and nothing was classified."""
    out = []
    was = {n: (state, ref) for n, state, ref in baseline.members}
    now = {n: (state, ref) for n, state, ref in snap.members}
    for n in sorted(set(now) - set(was)):
        out.append(("member_added", f"c{n}"))
    for n in sorted(set(was) - set(now)):
        code = "member_closed" if n in snap.all_members else "member_removed"
        out.append((code, f"c{n}"))
    old_tasks = dict(baseline.tasks)
    for key, value in snap.tasks:
        old = old_tasks.get(key)
        if old is None or old == value or value == UNREADABLE:
            continue
        if value == "Done":
            out.append(("task_completed", key))
        elif value.startswith("archived:") and not old.startswith("archived:"):
            out.append(("task_archived", key))
        elif value == "missing":
            out.append(("task_deleted", key))
    old_trails = dict(baseline.trails)
    for key, value in snap.trails:
        old = old_trails.get(key)
        if old is None or old == value or value == UNREADABLE:
            continue
        new_m, old_m = _TRAIL_VALUE_RE.match(value), _TRAIL_VALUE_RE.match(old)
        if not new_m or not old_m:
            continue
        if new_m.group(1) != old_m.group(1):
            out.append(("trail_new_version", key))
        if new_m.group(2) == "stale" and old_m.group(2) != "stale":
            out.append(("trail_stale", _trail_key(key, snap.trail_codes.get(key, ""))))
    if baseline.next is not None and snap.next is not None \
            and baseline.next[0] == snap.next[0] \
            and baseline.next[1] != snap.next[1] \
            and snap.next[1] not in ("valid", UNREADABLE):
        out.append(("next_invalid", snap.next[0]))
    return order_pairs(out)


def order_pairs(pairs) -> list:
    """Stable sort of `(code, key)` pairs into vocabulary order."""
    rank = {code: i for i, code in enumerate(VOCABULARY)}
    return sorted(pairs, key=lambda p: rank.get(p[0], len(rank)))


def reasons(pairs) -> list:
    """`(code, key)` causes -> the store's aggregated reasons."""
    return st.aggregate_drift(order_pairs(pairs))


def render_drift(drift) -> str:
    """Reasons as the text a batch line and a wire line carry."""
    return ", ".join(st.render_reason(r) for r in drift)


# --- the verdict ------------------------------------------------------------------

@dataclass
class Evidence:
    never: bool = False                             # N
    unread: list = field(default_factory=list)      # U: [(code, key)]
    classified: list = field(default_factory=list)  # C: [(code, key)]
    same: bool = False                              # the digests are equal


def evidence(record, store_dir: str, slug: str, snap: Snapshot,
             load=st.load_baseline) -> Evidence:
    """Collect the three parts of the evidence, each on its own. `record` is
    the direction's block, or None when it has none."""
    ev = Evidence(never=record is None or not record.digest)
    if snap.too_large:
        ev.unread.append(("baseline_too_large", ""))
    baseline = None
    if not ev.never:
        status, baseline = load(store_dir, record.digest, slug)
        if status != "ok":
            baseline = None
            ev.unread.append(("baseline_unreadable", ""))
    for kind, key in snap.unreadable:
        ev.unread.append(("trail_unreadable" if kind == "trail" else "task_unreadable", key))
    if baseline is not None:
        ev.classified = classify(baseline, snap)
        ev.same = snap.digest == record.digest
    return ev


def verdict(ev: Evidence) -> tuple:
    """(freshness, reasons). `unknown` keeps everything that was established."""
    if ev.unread:
        pairs = ([("never_summarized", "")] if ev.never else []) + ev.unread + ev.classified
        return "unknown", reasons(pairs)
    if ev.never:
        return "stale", reasons([("never_summarized", "")])
    if ev.same:
        return "current", []
    return "stale", reasons(ev.classified or [("inputs_changed", "")])


def incomplete() -> tuple:
    """The verdict of a check that did not finish (an error, the deadline)."""
    return "unknown", reasons([("check_incomplete", "")])


def differences(store_dir: str, slug: str, digest: str, snap: Snapshot,
                load=st.load_baseline) -> list:
    """Why a proposal drafted from the baseline `digest` may NOT be saved, for
    the recheck; [] means it may.

    The retained baseline is loaded FIRST, whatever the digests say: an equal
    digest only proves that the inputs did not move, not that the file the
    summary is about to be saved with is still usable. `direction-set` refuses
    a baseline that is not `ok`, and it runs after the assignments, so a
    recheck that passed over a damaged baseline would leave items assigned
    without their summary. Not `ok` -> `baseline_unreadable`. Otherwise an
    equal digest -> []; a different one -> the classified differences, or
    `inputs_changed` when there is none."""
    status, baseline = load(store_dir, digest, slug)
    if status != "ok":
        return reasons([("baseline_unreadable", "")])
    if snap.digest == digest:
        return []
    return reasons(classify(baseline, snap) or [("inputs_changed", "")])


# --- proposals --------------------------------------------------------------------

@dataclass
class Proposal:
    slug: str
    members: "list | None" = None    # None = as stored
    trails: "list | None" = None
    next: "str | None" = None
    digest: str = ""


def _field(n: int, name: str, value: str, parse):
    if value == "=":
        return None
    try:
        return parse("" if value == "-" else value)
    except st.RequestError as e:
        raise st.RequestError(f"proposal line {n}: {name}: {e}") from None


def _parse_members(value: str) -> list:
    out = [st.parse_id(tok.strip()) for tok in value.split(",") if tok.strip()]
    if len(set(out)) != len(out):
        raise st.RequestError("an item is named twice")
    return out


def _parse_trails(value: str) -> list:
    out = [tok.strip() for tok in value.split(",") if tok.strip()]
    for h in out:
        if not st.TRAIL_HANDLE_RE.match(h):
            raise st.RequestError(f"invalid trail handle {h!r}")
    if len(set(out)) != len(out):
        raise st.RequestError("a trail handle appears twice")
    if len(out) > st.MAX_DIRECTION_TRAILS:
        raise st.RequestError(f"more than {st.MAX_DIRECTION_TRAILS} trails")
    return out


def parse_proposal(text: str, with_digest: bool) -> list:
    """`<slug>|<members>|<trails>|<next>[|<digest>]` per line -> [Proposal].

    Each of the three input fields is `=` (as stored), `-` (none) or a value:
    item ids `c1,c2`, trail handles, a next key. `with_digest` (the recheck)
    requires the fifth field; the snapshot verb refuses it. Raises
    `st.RequestError`."""
    want = 5 if with_digest else 4
    shape = "<direction>|<members>|<trails>|<next>" + ("|<digest>" if with_digest else "")
    out, seen = [], set()
    for n, raw in enumerate(text.split("\n"), start=1):
        if not raw.strip():
            continue
        parts = [p.strip() for p in raw.split("|")]
        if len(parts) != want:
            raise st.RequestError(f"proposal line {n}: expected {shape}")
        try:
            slug = st.parse_slug(parts[0])
        except st.RequestError as e:
            raise st.RequestError(f"proposal line {n}: {e}") from None
        if slug in seen:
            raise st.RequestError(f"proposal line {n}: direction {slug} appears twice")
        seen.add(slug)
        p = Proposal(slug=slug,
                     members=_field(n, "members", parts[1], _parse_members),
                     trails=_field(n, "trails", parts[2], _parse_trails),
                     next=_field(n, "next", parts[3], st.normalize_next))
        if with_digest:
            if not st.DIGEST_RE.match(parts[4]):
                raise st.RequestError(f"proposal line {n}: invalid digest {parts[4]!r} "
                                      "(expected 16 hex characters)")
            p.digest = parts[4]
        out.append(p)
    if not out:
        raise st.RequestError("no proposal lines on stdin")
    return out
