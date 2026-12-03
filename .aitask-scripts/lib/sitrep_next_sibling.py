#!/usr/bin/env python3
"""sitrep_next_sibling.py - the parent's next-sibling record (t2414).

When a child task ``t<P>_<N>`` finishes, sitrep keeps ONE record per parent
saying which sibling to pick next, so the finished agent's window can be closed
without losing the monitor's live "next sibling" suggestion. Two writers, both
under the harvest mutex:

* the **harvest** (lib/sitrep_harvest.py, ``Harvest.next_sibling``) -- once per
  new, unmatched Complete wrap-up of a child whose parent was not archived;
* the **on-demand refresh** -- ``aitask_sitrep_harvest.sh next-sibling --parent
  <P>`` (``ait sitrep next-sibling <P>``, the sitrep skill's ``>ns``).

THE RECORD is the store item whose ref is the parent, ``t<P>`` (kind=task). An
existing ``t<P>`` item (a split parent's stopped item, a reminder) is attached
to, never taken over: its background, group, origin and sources stay, its title
is kept as the BASE and the recommendation is appended after `` ⟶ next: ``.
A dismissed or done ``t<P>`` item is never touched, nor is one of another kind
(action / question / watch). The base title is the whole title on first
attachment; afterwards see ``base_title_of`` (the generated suffix is recorded
by length, ``suffix_chars=``, and removed as a unit).

THE EVIDENCE. Each evaluation is one immutable retained passage whose first
line is ``sitrep next sibling v1`` (``sitrep_harvest.NEXT_SIBLING_HEADER``),
``key=value`` lines after it. The context keeps the FIRST evidence (the initial
recommendation, with its wrap-up pointer and commit) and the LATEST; the ones
in between leave the context (their files stay). The context is a map of
pointers, never status: the recommendation lives in the title and the evidence.
A passage is bounded (``EVIDENCE_*``); what it leaves out is counted in it.

THE RULES (read the t2414 plan for the reasoning):
  eligibility   the picker's dependency rules (lib/task_siblings.eligibility):
                eligible | blocked | unverified (fail-closed data error) |
                unchecked (a cross-repo probe the budget did not let finish)
  agent pick    a sibling of the same parent, not the finished task, an active
                file, Ready, eligible -- else ``next_sibling_invalid`` and the
                mechanical rule decides. ``none`` is respected on a complete
                scan; over an incomplete one the mechanical rule decides.
  mechanical    the lowest-numbered eligible Ready sibling; for it and for a
                valid agent pick, a gap below it
                (a skipped file, an unchecked child) adds a ``check
                incomplete`` note but never withholds it.
  undetermined  no confirmed candidate while a gap could change that. It never
                replaces an existing recommendation; with no record yet it
                creates an ``unverified`` one so the parent is not omitted.
  order         a wrap-up replaces an initialized record only when it provably
                descends, in task-data git history, from the record's latest
                order key (a wrap-up's archival commit, a refresh's observed
                HEAD). Unknown order preserves the record. A refresh always
                writes.
  budget        one ProbeBudget (NEXT_SIBLING_PROBE_BUDGET, default 3 s) per
                locked apply, shared by every evaluation in it.

Base-layer module (lib/ imports only).
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import sitrep_harvest as sh  # noqa: E402
import sitrep_todo as st  # noqa: E402
import task_siblings as ts  # noqa: E402

HEADER = sh.NEXT_SIBLING_HEADER
SEPARATOR = " ⟶ next: "
BUDGET_ENV = "NEXT_SIBLING_PROBE_BUDGET"
DEFAULT_BUDGET = 3.0
BACKGROUND = ("Next-sibling record of parent t{p}: the title is the current "
              "recommendation; the latest `sitrep next sibling v1` passage holds "
              "its source, reason and time, the first one the initial "
              "recommendation with the wrap-up it came from.")
REFRESH_AGENT = "sitrep"
MAX_ITEM_CHARS = 60
FINISHED_STATUSES = ("Done", "Folded")


# --- evaluation ---------------------------------------------------------------

@dataclass
class Child:
    task_id: str
    num: int
    title: str
    status: str
    eligibility: str = "-"          # Ready children only
    details: list = field(default_factory=list)


@dataclass
class Evaluation:
    parent: str
    parent_rel: str = ""
    parent_name: str = ""
    complete: bool = True
    skipped: list = field(default_factory=list)     # [(rel path, reason)]
    children: list = field(default_factory=list)    # pending Child rows
    recommendation: str = "none"                    # t<P>_<M> | none | unverified
    rec_name: str = ""
    eligibility: str = "-"
    source: str = "-"                               # agent | agent, re-checked | mechanical | -
    reason: str = ""
    blockers: list = field(default_factory=list)
    agent_suggestion: str = "-"
    agent_reason: str = ""
    agent_from: str = "-"
    agent_check: str = "-"
    determined: bool = True
    undetermined: list = field(default_factory=list)
    incomplete: list = field(default_factory=list)
    detail_prefix: str = ""
    detail_items: list = field(default_factory=list)
    warns: list = field(default_factory=list)

    @property
    def pending(self) -> list:
        return self.children

    def group(self) -> str:
        if self.recommendation.startswith("t") and self.eligibility == ts.ELIGIBLE:
            return "now" if self.source.startswith("agent") else "next"
        return "waiting"


def _one(s) -> str:
    return re.sub(r"[\r\n]+", " ", str(s)).strip()


def _short(s: str, n: int = MAX_ITEM_CHARS) -> str:
    s = _one(s)
    return s if len(s) <= n else s[: n - 1].rstrip() + "…"


def _stem_id(path: str) -> str:
    m = re.match(r"^t([0-9]+_[0-9]+)_", os.path.basename(path))
    return m.group(1) if m else os.path.basename(path)


def _gap_name(path: str) -> str:
    sid = _stem_id(path)
    return f"t{sid}" if re.match(r"^[0-9]+_[0-9]+$", sid) else sid


def _archived(tasks_dir: str, tid: str) -> bool:
    parent = tid.split("_", 1)[0]
    d = os.path.join(tasks_dir, "archived", f"t{parent}")
    try:
        return any(n.startswith(f"t{tid}_") and n.endswith(".md") for n in os.listdir(d))
    except OSError:
        return False


def evaluate(root: str, parent: str, *, finished: str = "", agent: str = "",
             agent_reason: str = "", agent_from: str = "", recheck: bool = False,
             budget: ts.ProbeBudget | None = None, probe=None) -> Evaluation:
    """Evaluate ``t<parent>``'s children now. ``agent`` is a bare task id or
    ``none`` (empty: no agent suggestion). Never writes anything."""
    parent = str(parent)
    tasks_dir = os.path.join(root, "aitasks")
    rel, name = sh.find_file([root], parent, "task")
    ev = Evaluation(parent=parent, parent_rel=rel, parent_name=name,
                    agent_from=f"t{agent_from}" if agent_from else "-")
    scan = ts.scan_children(tasks_dir, parent)
    ev.complete = scan.complete
    ev.skipped = [(os.path.relpath(p, root) if os.path.isabs(p) else p, why)
                  for p, why in scan.skipped]
    if budget is None:
        budget = budget_from_env()
    resolver = ts.make_resolver(tasks_dir)
    by_id = {r.task_id: r for r in scan.rows}
    pending = [r for r in scan.rows
               if r.status not in FINISHED_STATUSES and r.task_id != finished]
    for r in pending:
        c = Child(r.task_id, r.num, r.title, r.status)
        if r.status == "Ready":
            c.eligibility, c.details = ts.eligibility(resolver, r, budget=budget,
                                                      probe=probe, cwd=root)
        ev.children.append(c)
    kids = {c.task_id: c for c in ev.children}
    ready = [c for c in ev.children if c.status == "Ready"]
    gaps = [(_stem_id(p), f"skipped:{_gap_name(p)}:{why}") for p, why in ev.skipped]
    gaps += [(c.task_id, f"unchecked:t{c.task_id}:{'+'.join(d.split(' ')[0] for d in c.details)}")
             for c in ready if c.eligibility == ts.UNCHECKED]

    # -- the agent's suggestion
    if agent == "none":
        ev.agent_suggestion, ev.agent_check = "none", "ok"
    elif agent:
        ev.agent_suggestion = f"t{agent}"
        if agent.split("_", 1)[0] != parent or "_" not in agent or agent == finished:
            ev.agent_check = "not_sibling"
        elif agent in kids:
            c = kids[agent]
            if c.status != "Ready":
                ev.agent_check = f"not_ready:{c.status}"
            else:
                ev.agent_check = "ok" if c.eligibility == ts.ELIGIBLE else c.eligibility
        elif agent in by_id:
            ev.agent_check = f"not_ready:{by_id[agent].status}"
        elif any(_stem_id(p) == agent for p, _ in ev.skipped):
            ev.agent_check = ts.UNVERIFIED
        elif _archived(tasks_dir, agent):
            ev.agent_check = "not_ready:archived"
        else:
            ev.agent_check = "not_found"
        if ev.agent_check != "ok":
            ev.warns.append(f"next_sibling_invalid:t{agent}:{ev.agent_check}")
    ev.agent_reason = _one(agent_reason)

    agent_src = "agent, re-checked" if recheck else "agent"
    if ev.agent_check == "ok" and agent == "none" and ev.complete:
        # The agent's `none` is a judgement over the children it could see; it
        # stands only when the scan saw them all. Over an incomplete scan the
        # mechanical rule decides: a confirmed candidate is shown with its
        # `check incomplete` note, and only with none is the answer undetermined
        # (the parent is never dropped on an unread file).
        ev.recommendation, ev.source = "none", agent_src
        ev.reason = ev.agent_reason or "the implementing agent named no sibling"
        if ev.agent_reason:
            ev.detail_items = [_short(ev.agent_reason)]
        return ev
    if ev.agent_check == "ok" and agent != "none":
        c = kids[agent]
        ev.recommendation, ev.rec_name, ev.eligibility = f"t{c.task_id}", c.title, c.eligibility
        ev.source = agent_src
        ev.reason = ev.agent_reason or "the implementing agent's pick"
        _note_gaps_below(ev, gaps, c.num)
        return ev

    # -- the mechanical rule
    eligible = [c for c in ready if c.eligibility == ts.ELIGIBLE]
    if eligible:
        pick = eligible[0]
        ev.recommendation, ev.rec_name, ev.eligibility = f"t{pick.task_id}", pick.title, ts.ELIGIBLE
        ev.source = "mechanical"
        ev.reason = "lowest-numbered Ready sibling whose dependencies all pass"
        _note_gaps_below(ev, gaps, pick.num)
        return ev
    if gaps:
        return _undetermined(ev, gaps)
    ev.recommendation, ev.source = "none", "-"
    if ready:
        ev.reason = "every Ready sibling is blocked or unverifiable"
        ev.blockers = sorted({d for c in ready for d in c.details})
        ev.detail_prefix = "Ready but waiting: "
        ev.detail_items = [_short(f"t{c.task_id} on {' + '.join(c.details)}") for c in ready]
    elif ev.children:
        ev.reason = "no pending sibling is Ready"
        ev.detail_prefix = f"{len(ev.children)} pending: "
        ev.detail_items = [f"t{c.task_id} {c.status}" for c in ev.children]
    else:
        ev.reason = "no pending children"
        ev.detail_prefix = "no pending children"
    return ev


def _undetermined(ev: Evaluation, gaps: list) -> Evaluation:
    """No confirmed candidate while a gap could change that (an incomplete scan
    is always one): never a negative result."""
    ev.determined = False
    ev.recommendation, ev.eligibility, ev.source = "unverified", "-", "-"
    ev.undetermined = [why for _, why in gaps]
    ev.reason = "no sibling is confirmed pickable and some checks did not finish"
    ev.detail_items = [_short(_gap_words(why), 40) for why in ev.undetermined]
    ev.warns.append("next_sibling_unverified:" + _csv(ev.undetermined, 20))
    return ev


def _note_gaps_below(ev: Evaluation, gaps: list, num: int) -> None:
    """The `check incomplete` note of a confirmed pick (agent or mechanical):
    the gaps numbered below it, which never withhold it."""
    below = [gid for gid, _ in gaps if _num_below(gid, num)]
    if below:
        ev.incomplete = [f"t{g}" if re.match(r"^\d+_\d+$", g) else g for g in below]
        ev.undetermined = [why for gid, why in gaps if gid in below]
        ev.detail_prefix, ev.detail_items = "check incomplete: ", list(ev.incomplete)


def _num_below(gid: str, num: int) -> bool:
    m = re.match(r"^\d+_(\d+)$", gid)
    return int(m.group(1)) < num if m else True


def _gap_words(why: str) -> str:
    kind, _, rest = why.partition(":")
    tid, _, what = rest.partition(":")
    return f"{tid} {'unreadable' if what == 'unreadable' else what} " \
           f"{'' if kind == 'skipped' else 'unchecked'}".strip()


def budget_from_env() -> ts.ProbeBudget:
    raw = os.environ.get(BUDGET_ENV, "")
    try:
        secs = float(raw) if raw else DEFAULT_BUDGET
    except ValueError:
        secs = DEFAULT_BUDGET
    return ts.ProbeBudget(max(0.0, secs))


# --- title ---------------------------------------------------------------------

def _now() -> datetime:
    pinned = os.environ.get("AITASK_SITREP_NOW", "")
    try:
        return datetime.strptime(pinned, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return datetime.now(timezone.utc).replace(microsecond=0)


def _suffix(ev: Evaluation, name: str, items: list, more: int, when: str) -> str:
    if ev.recommendation.startswith("t"):
        rec = f"{ev.recommendation} {_one(name)}".rstrip() if name else ev.recommendation
    elif ev.recommendation == "none":
        rec = "none available"
    else:
        rec = "unverified"
    parts = []
    if ev.source != "-":
        parts.append(ev.source)
    if items or more or ev.detail_prefix:
        body = ", ".join(items) + (f" +{more} more" if more else "")
        parts.append((ev.detail_prefix + body).strip())
    parts.append(when)
    return f"{SEPARATOR}{rec} ({'; '.join(parts)})"


def fit_title(base: str, ev: Evaluation, now: datetime) -> str:
    """``base + suffix`` within st.MAX_TITLE. The time is always kept; the
    detail list shrinks first (``+<n> more``), then the child's name, then the
    base (ending in an ellipsis). The full detail is in the evidence."""
    return fit_title_parts(base, ev, now)[0]


def fit_title_parts(base: str, ev: Evaluation, now: datetime) -> tuple:
    """``(title, n)``: the fitted title and the length of the generated suffix
    it ends with -- recorded as ``suffix_chars=`` so a later write removes that
    suffix as a unit, whatever separators a child heading carries."""
    when = now.strftime("%Y-%m-%d %H:%MZ")
    base = _one(base)
    items, more, name = [_short(i) for i in ev.detail_items], 0, ev.rec_name
    while True:
        suffix = _suffix(ev, name, items, more, when)
        if len(base) + len(suffix) <= st.MAX_TITLE:
            return base + suffix, len(suffix)
        if items:
            items.pop()
            more += 1
            continue
        if name:
            name = ""
            continue
        break
    room = st.MAX_TITLE - len(suffix)
    if room <= 1:
        title = (base[:1] + suffix)[: st.MAX_TITLE]
        return title, len(title) - len(base[:1])
    return base[: room - 1].rstrip() + "…" + suffix, len(suffix)


def base_title_of(current: str, latest: dict | None) -> str:
    """The user-facing part of the item's current title (concern 8).

    * No record evidence (first attachment): the whole title, whatever it
      contains -- a `` ⟶ next: `` the user wrote is theirs.
    * The title is still byte-equal to what the record last wrote: the
      recorded ``base_title``.
    * Otherwise someone edited it. When it still ends with the exact suffix the
      record last generated (the last ``suffix_chars=`` characters of its
      ``title=``, removed as a unit -- never found by searching for the
      separator, which a child heading may contain), the base is what precedes
      it (a renamed base); when it does not, the whole title is the base.
    """
    if not latest:
        return current
    title, base = latest.get("title", ""), latest.get("base_title", "")
    if title == current and base and base != "-":
        return base
    n = latest.get("suffix_chars", "")
    n = int(n) if n.isdigit() else 0
    suffix = title[-n:] if 0 < n <= len(title) else ""
    if suffix and current.endswith(suffix) and len(current) > len(suffix):
        return current[: -len(suffix)].rstrip()
    return current


# --- evidence ------------------------------------------------------------------

#: Bounds of one evidence passage, far inside the writer's retain limit
#: (st.MAX_RETAIN_BYTES): one value, one list, and the whole passage. Anything
#: left out is counted in the passage itself (``*_omitted=``, ``abbreviated=``).
EVIDENCE_MAX_BYTES = 32 * 1024
EVIDENCE_VALUE_CHARS = 500
EVIDENCE_LIST_ITEMS = 50


def _csv(items, n: int = EVIDENCE_LIST_ITEMS, sep: str = ",") -> str:
    """``items`` joined, at most ``n`` of them, then ``+<k> more``."""
    items = list(items)
    if len(items) <= n:
        return sep.join(items)
    return sep.join(items[:n] + [f"+{len(items) - n} more"])


def evidence_text(ev: Evaluation, *, now: datetime, trigger: str, commit: str,
                  observed_head: str, wrapup: str, triage: int, base_title: str,
                  title: str, item: str, suffix_chars: int = 0) -> str:
    def v(x):
        x = _one(x)
        if len(x) > EVIDENCE_VALUE_CHARS:
            x = x[: EVIDENCE_VALUE_CHARS - 1] + "…"
        return x if x else "-"
    lines = [HEADER,
             f"parent=t{ev.parent}",
             f"evaluated_at={now.strftime('%Y-%m-%dT%H:%M:%SZ')}",
             f"trigger={v(trigger)}",
             f"commit={v(commit)}",
             f"observed_head={v(observed_head)}",
             f"wrapup={v(wrapup)}",
             f"triage={'c%d' % triage if triage else '-'}",
             f"item={item}",
             f"base_title={v(base_title)}",
             f"title={v(title)}",
             f"suffix_chars={suffix_chars}",
             f"scan={'complete' if ev.complete else 'incomplete'}"]
    skipped = ev.skipped[:EVIDENCE_LIST_ITEMS]
    lines += [f"skipped={v(p)}:{v(why)}" for p, why in skipped] or ["skipped=-"]
    lines.append(f"skipped_omitted={len(ev.skipped) - len(skipped)}")
    lines += [f"recommendation={ev.recommendation}",
              f"eligibility={v(ev.eligibility)}",
              f"determined={'yes' if ev.determined else 'no'}",
              f"undetermined={v(_csv(ev.undetermined))}",
              f"incomplete={v(_csv(ev.incomplete))}",
              f"source={v(ev.source)}",
              f"reason={v(ev.reason)}",
              f"agent_suggestion={v(ev.agent_suggestion)}",
              f"agent_reason={v(ev.agent_reason)}",
              f"agent_from={v(ev.agent_from)}",
              f"agent_check={v(ev.agent_check)}",
              f"blockers={v(_csv(ev.blockers, sep=', '))}"]
    children = [f"child=t{c.task_id}|{v(c.status)}|{c.eligibility}|"
                f"{v(_csv(c.details, sep=' + '))}" for c in ev.children]
    head = "\n".join(lines) + "\n"
    keep = len(children)
    while keep and len((head + "".join(c + "\n" for c in children[:keep])).encode()) \
            > EVIDENCE_MAX_BYTES - 64:
        keep -= 1
    omitted = len(children) - keep
    abbreviated = (omitted or len(ev.skipped) > len(skipped)
                   or any(len(x) > EVIDENCE_LIST_ITEMS for x in
                          (ev.undetermined, ev.incomplete, ev.blockers)))
    tail = [f"child_omitted={omitted}", f"abbreviated={'yes' if abbreviated else 'no'}"]
    return head + "".join(c + "\n" for c in children[:keep]) + "\n".join(tail) + "\n"


_KEY_RE = re.compile(r"^([a-z_]+)=(.*)$")
_MULTI = ("child", "skipped")
_REQUIRED = ("parent", "evaluated_at", "trigger", "recommendation", "title",
             "base_title", "item")


def parse_evidence(text: str) -> dict | None:
    """The evidence's fields, or None for anything that is not a well-formed
    evidence passage (it is then simply not evidence)."""
    lines = text.split("\n")
    if not lines or lines[0] != HEADER:
        return None
    out: dict = {k: [] for k in _MULTI}
    for line in lines[1:]:
        if not line:
            continue
        m = _KEY_RE.match(line)
        if not m:
            return None
        k, val = m.groups()
        if k in _MULTI:
            out[k].append(val)
        elif k in out:
            return None
        else:
            out[k] = val
    if any(k not in out for k in _REQUIRED):
        return None
    return out


def evidence_of(store, ctx, parent: str) -> list:
    """``[(pointer, fields)]`` of the record's evidence in ``ctx``, in order.
    Read through ``store.read_retained`` so a dry replay sees the passages it
    retained in memory (sitrep_corpus.DryStore)."""
    out = []
    for stype, ptr in (ctx.sources if ctx else []):
        if stype != "capture":
            continue
        text = store.read_retained(ptr)
        if not text.startswith(HEADER + "\n"):
            continue
        fields = parse_evidence(text)
        if fields and fields.get("parent") == f"t{parent}":
            out.append((ptr, fields))
    return out


# --- order (task-data git history) -----------------------------------------------

def task_data_repo(root: str) -> str:
    data = os.path.join(root, ".aitask-data")
    return data if os.path.exists(os.path.join(data, ".git")) else root


def _git(repo: str, *args: str):
    try:
        return subprocess.run(["git", "-C", repo, *args], capture_output=True,
                              text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return None


def _resolve(repo: str, rev: str) -> str:
    if not rev or rev == "-" or not re.match(r"^[0-9a-f]{7,40}$", rev):
        return ""
    p = _git(repo, "rev-parse", "--verify", "--quiet", f"{rev}^{{commit}}")
    return p.stdout.strip() if p is not None and p.returncode == 0 else ""


def observed_head(repo: str) -> str:
    p = _git(repo, "rev-parse", "--verify", "--quiet", "HEAD^{commit}")
    return p.stdout.strip() if p is not None and p.returncode == 0 else ""


def supersedes(repo: str, latest: dict | None, commit: str) -> bool:
    """True only when ``commit`` provably descends from the latest evidence's
    order key (concerns 4, 9, 10). Anything unprovable is False."""
    if not latest:
        return False
    trig = latest.get("trigger", "")
    if trig.startswith("wrap-up"):
        key = latest.get("commit", "")
    elif trig == "refresh":
        key = latest.get("observed_head", "")
    else:
        return False
    new, old = _resolve(repo, commit), _resolve(repo, key)
    if not new or not old or new == old:
        return False
    p = _git(repo, "merge-base", "--is-ancestor", old, new)
    return p is not None and p.returncode == 0


# --- applying the record ----------------------------------------------------------

@dataclass
class Result:
    num: int = 0
    action: str = ""      # added | updated | kept_dismissed | kept_done | kept_not_newer
                          # | kept_other_kind | unverified | context_full | stale | none
    warns: list = field(default_factory=list)


def _ctx_text(entry: st.ContextEntry) -> str:
    return "\n".join(entry.body_lines()) + "\n"


def _ctx_size(entry: st.ContextEntry) -> int:
    return len("\n".join(entry.body_lines(1)).encode("utf-8"))


def _owned(evs: list) -> tuple:
    srcs, triages = set(), set()
    for ptr, e in evs:
        srcs.add(("capture", ptr))
        if e.get("wrapup", "-") != "-":
            srcs.add(("capture", e["wrapup"]))
        if e.get("commit", "-") != "-":
            srcs.add(("commit", e["commit"]))
        t = e.get("triage", "-")
        if re.match(r"^c[1-9][0-9]*$", t):
            triages.add(int(t[1:]))
    return srcs, triages


def _group_of(ptr: str, wrapup: str, commit: str) -> list:
    out = [("capture", ptr)]
    if wrapup and wrapup != "-":
        out.append(("capture", wrapup))
    if commit and commit != "-":
        out.append(("commit", commit))
    return out


def _dedupe(seq: list) -> list:
    seen, out = set(), []
    for x in seq:
        if x not in seen:
            seen.add(x)
            out.append(x)
    return out


def _build_context(old, *, parent: str, parent_rel: str, evs: list, new_ptr: str,
                   wrapup: str, commit: str, triage: int, num: int,
                   origin: list) -> st.ContextEntry | None:
    """The record's context by the history rule, or None when it cannot fit."""
    owned_src, owned_tri = _owned(evs)
    if old is not None:
        entry = st.ContextEntry(background=old.background, origin=list(old.origin),
                                direction=old.direction)
        pre = [s for s in old.sources if s not in owned_src]
        related = set(old.related) - owned_tri
    else:
        entry = st.ContextEntry(background=BACKGROUND.format(p=parent)[: st.MAX_BACKGROUND],
                                origin=[(k, v) for k, v in origin if v]
                                or [("date", _now().strftime("%Y-%m-%d"))])
        pre, related = [], set()
    if parent_rel and ("task", parent_rel) not in pre:
        pre.append(("task", parent_rel))
    if evs:
        iptr, ie = evs[0]
        init = _group_of(iptr, ie.get("wrapup", "-"), ie.get("commit", "-"))
        it = ie.get("triage", "-")
        init_triage = int(it[1:]) if re.match(r"^c[1-9][0-9]*$", it) else 0
    else:
        init, init_triage = [], triage
    latest = _group_of(new_ptr, wrapup, commit)
    related |= {t for t in (init_triage, triage) if t}
    related.discard(num)
    entry.related = sorted(related)
    # Fallback order when it does not fit: the latest's wrap-up/commit
    # pointers, then the initial's commit pointer. Never the pre-existing
    # sources or either evidence passage.
    attempts = [(init, latest), (init, latest[:1]),
                ([s for s in init if s[0] != "commit"], latest[:1])]
    for i_part, l_part in attempts:
        entry.sources = _dedupe(pre + i_part + l_part)
        if _ctx_size(entry) <= st.MAX_CONTEXT_BYTES:
            return entry
    return None


def apply_record(store, root: str, parent: str, ev: Evaluation, *, trigger: str,
                 wrapup: str = "", commit: str = "", observed: str = "",
                 triage: int = 0, origin: list | None = None,
                 now: datetime | None = None) -> Result:
    """Write (or deliberately not write) the record. Call under the harvest
    mutex; ``store`` is a loaded sitrep_harvest.Store (or DryStore)."""
    now = now or _now()
    ref = f"t{parent}"
    repo = task_data_repo(root)
    warns = list(ev.warns)
    for attempt in (1, 2):
        if attempt == 2:
            store.load()
        num = store.ref_owner(ref)
        old, evs, item = None, [], None
        if num:
            item = store.items.get(num)
            if item is None:
                store.load()
                item = store.items.get(num)
            if item is None:
                return Result(num, "stale", warns + [f"next_sibling_stale:t{parent}"])
            if item.state in ("dismissed", "done"):
                return Result(num, f"kept_{item.state}", warns)
            if item.kind != "task":
                # The ref is taken by an action / question / watch: its intent is
                # not a pickable task, and refresh and the TUI's pick route only
                # serve kind=task. Leave it as it is and say so.
                return Result(num, "kept_other_kind",
                              warns + [f"next_sibling_ref_taken:t{parent}:c{num}:{item.kind}"])
            old = store.contexts.get(num)
            evs = evidence_of(store, old, parent)
            latest = evs[-1][1] if evs else None
            if evs and trigger.startswith("wrap-up") and not supersedes(repo, latest, commit):
                return Result(num, "kept_not_newer",
                              warns + [f"next_sibling_not_newer:t{parent}"])
            if evs and not ev.determined:
                return Result(num, "unverified", warns)
            created = bool(evs) and evs[0][1].get("item") == "created"
            base = base_title_of(item.title, latest)
            if not base:
                base = f"t{parent} {ev.parent_name}".strip()
        else:
            created = True
            base = f"t{parent} {ev.parent_name}".strip()
        title, suffix_chars = fit_title_parts(base, ev, now)
        text = evidence_text(ev, now=now, trigger=trigger, commit=commit,
                             observed_head=observed, wrapup=wrapup, triage=triage,
                             base_title=base, title=title, suffix_chars=suffix_chars,
                             item="created" if created else "attached")
        ptr = store.retain(text.encode("utf-8"))
        entry = _build_context(old, parent=parent, parent_rel=ev.parent_rel, evs=evs,
                               new_ptr=ptr, wrapup=wrapup, commit=commit,
                               triage=triage, num=num, origin=origin or [])
        if entry is None:
            return Result(num, "context_full", warns + [f"next_sibling_context_full:t{parent}"])
        if num:
            r = store.update(num, title=title, group=ev.group() if created else None,
                             context=_ctx_text(entry), expect_rev=item.rev)
            if r == "stale":
                continue
            return Result(num, "updated", warns)
        state = "open" if ev.parent_rel else "unknown"
        n, new = store.add("task", title, ref=ref, group=ev.group(), state=state,
                           checked_now=True, context=_ctx_text(entry))
        if not new:
            continue            # someone added t<P> meanwhile: attach instead
        return Result(n, "added", warns)
    return Result(store.ref_owner(ref), "stale", warns + [f"next_sibling_stale:t{parent}"])


def record_wrapup(store, root: str, b, *, triage: int, wrapup: str, origin: list,
                  budget: ts.ProbeBudget, probe=None) -> Result:
    """The harvest's hook for one new Complete wrap-up of a child task."""
    parent = b.task.split("_", 1)[0]
    ev = evaluate(root, parent, finished=b.task,
                  agent=b.next_sibling if b.next_sibling else "",
                  agent_reason=b.next_sibling_reason, agent_from=b.task,
                  budget=budget, probe=probe)
    if ev.determined and not ev.children:
        return Result(0, "none", ev.warns)
    return apply_record(store, root, parent, ev, trigger=f"wrap-up t{b.task}",
                        wrapup=wrapup, commit=b.commit, triage=triage, origin=origin)


# --- the on-demand refresh ------------------------------------------------------

def refresh(store, root: str, parent: str, *, budget=None, probe=None,
            now: datetime | None = None) -> tuple:
    """``(wire line, exit code)`` of one refresh of ``t<parent>``'s record."""
    now = now or _now()
    store.load()
    ref = f"t{parent}"
    num = store.ref_owner(ref)
    agent, agent_reason, agent_from = "", "", ""
    evs = []
    if num:
        item = store.items[num]
        if item.state in ("dismissed", "done"):
            return f"NEXT_SIBLING_KEPT:{ref}|c{num}|{item.state}", 0
        if item.kind != "task":
            return f"NEXT_SIBLING_KEPT:{ref}|c{num}|kind:{item.kind}", 0
        evs = evidence_of(store, store.contexts.get(num), parent)
        if evs:
            latest = evs[-1][1]
            sug = latest.get("agent_suggestion", "-")
            if (latest.get("source", "").startswith("agent")
                    and re.match(r"^t[0-9]+_[0-9]+$", sug)
                    and latest.get("recommendation") == sug):
                agent = sug[1:]
                agent_reason = latest.get("agent_reason", "")
                if agent_reason == "-":
                    agent_reason = ""
                af = latest.get("agent_from", "-")
                agent_from = af[1:] if af.startswith("t") else ""
    head = observed_head(task_data_repo(root))
    ev = evaluate(root, parent, agent=agent, agent_reason=agent_reason,
                  agent_from=agent_from, recheck=bool(agent),
                  budget=budget or budget_from_env(), probe=probe)
    reasons = _csv(ev.undetermined, 20) or "-"
    if not num:
        if not ev.parent_rel and ev.determined and not ev.children:
            return f"NEXT_SIBLING_NONE:{ref}|not_found", 0
        if ev.determined and not ev.children:
            return f"NEXT_SIBLING_NONE:{ref}|no_children", 0
    if evs and not ev.determined:
        # An initialized record keeps its recommendation; an item with no
        # record evidence yet gets the `unverified` record below (attach).
        return f"NEXT_SIBLING_UNVERIFIED:{ref}|c{num}|{reasons}", 0
    origin = [("agent", REFRESH_AGENT), ("task", ref), ("date", now.strftime("%Y-%m-%d"))]
    res = apply_record(store, root, parent, ev, trigger="refresh", observed=head,
                       origin=origin, now=now)
    if res.action in ("added", "updated"):
        if not ev.determined:
            return f"NEXT_SIBLING_UNVERIFIED:{ref}|c{res.num}|{reasons}", 0
        return (f"NEXT_SIBLING:{ref}|c{res.num}|{res.action}|{ev.recommendation}|"
                f"{ev.eligibility}|{ev.source}|{now.strftime('%Y-%m-%dT%H:%M:%SZ')}|"
                f"{_csv(ev.incomplete, 20) or '-'}"), 0
    if res.action == "kept_other_kind":
        return f"NEXT_SIBLING_KEPT:{ref}|c{res.num}|kind:{store.items[res.num].kind}", 0
    if res.action.startswith("kept_"):
        return f"NEXT_SIBLING_KEPT:{ref}|c{res.num}|{res.action[5:]}", 0
    if res.action == "unverified":
        return f"NEXT_SIBLING_UNVERIFIED:{ref}|c{res.num}|{reasons}", 0
    return f"NEXT_SIBLING_FAILED:{res.action}", 1


PARENT_RE = re.compile(r"^t?([1-9][0-9]*)$")
CHILD_RE = re.compile(r"^t?[1-9][0-9]*_[1-9][0-9]*$")


def _parent_arg(raw: str) -> str:
    m = PARENT_RE.match(raw or "")
    return m.group(1) if m else ""


def cmd_plan(args) -> int:
    try:
        root, _ = sh.canonical_root(args.root)
    except sh.HarvestFailure as e:
        print(f"NEXT_SIBLING_FAILED:{sh._one_line(str(e))}")
        return 1
    print(sh._work(root))
    return 0


def cmd_apply(args) -> int:
    root = os.path.realpath(args.root_canonical)
    store = sh.Store(root, os.path.join(root, sh.STORE_NAME))
    try:
        line, rc = refresh(store, root, _parent_arg(args.parent))
    except sh.HarvestFailure as e:
        line, rc = f"NEXT_SIBLING_FAILED:{sh._one_line(str(e))}", 1
    except Exception as e:  # noqa: BLE001 - one wire line, never a traceback
        line, rc = f"NEXT_SIBLING_FAILED:{type(e).__name__}", 1
    print(line, flush=True)
    return rc


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="sitrep_next_sibling.py")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sp = sub.add_parser("plan")
    sp.add_argument("--root", required=True)
    sp = sub.add_parser("apply")
    sp.add_argument("--root-canonical", required=True)
    sp.add_argument("--parent", required=True)
    args = ap.parse_args(argv)
    if args.cmd == "plan":
        return cmd_plan(args)
    if not _parent_arg(args.parent):
        print(f"Error: --parent {args.parent!r} is not a parent task id", file=sys.stderr)
        return 2
    return cmd_apply(args)


if __name__ == "__main__":
    sys.exit(main())
