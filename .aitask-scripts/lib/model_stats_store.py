#!/usr/bin/env python3
"""model_stats_store.py - code-agent usage/verified counters on ``aitask-stats``.

The counters (``usagestats`` / ``verifiedstats``) used to live inside
``aitasks/metadata/models_<agent>.json`` on the task-data branch, and every
write fetched, rebased and pushed the shared ``.aitask-data`` worktree. This
store keeps them on a plumbing-only orphan branch instead (t1912). It is built
on ``orphan_ref_store``: trees go through a private ``GIT_INDEX_FILE``, so a
write never touches any worktree, index or HEAD.

Layout (schema 1)
-----------------
``<agent>.json``            ``{"schema": 1, "models": {"<model>": {"usagestats":
                            {...}, "verifiedstats": {...}}}}`` in the writers'
                            exact bucket shape (``all_time`` / ``prev_month`` /
                            ``month`` / ``week``, ``period`` stamps ``%Y-%m`` and
                            ISO ``%G-W%V``).
``migrations/<agent>.json``  the per-agent cutover marker (content: t1912_5).
                            Present => readers use the branch only; absent =>
                            legacy file counters + branch counters.

``<agent>.json`` may also carry ``"renamed": {"<old>": {"to": "<new>",
"cli_id": "<id>"}}`` — identity-bound forwarding records left by a model rename
(t2342, ``move_model``). Readers ignore it; writers resolve their target through
it (``resolve_model``), and every writer must keep it (never rebuild the blob
from ``models`` alone).

Refs
----
``refs/heads/aitask-stats`` is the one ref readers read, and only this module
moves it, always fast-forward. ``refs/remotes/origin/aitask-stats`` is never
consulted: it exists only when ``remote.origin.fetch`` maps it, and
single-branch clones or a negative ``^refs/heads/...`` refspec leave it missing
or stale. Fetches go through ``fetch_pinned`` (explicit refspec into a private
temp ref), so they do not depend on the configured refspecs either.

Layers
------
- pure: ``bump_usage``, ``record_verified`` (ports of the jq renderers the
  counter writers used before t1912_4; ``tests/golden/model_stats_parity/``
  pins them), ``merge_buckets``, ``merge_stats``, ``parse_blob`` /
  ``render_blob``;
- write: ``update`` (read-modify-write recomputed on the origin tip on every
  retry; leased push; fast-forward of the local ref), and ``effective_total``
  (the reader-visible total right after a write, from that write's own commit);
- ``refresh`` (best-effort fast-forward of the local ref from origin);
- loader: ``load_agent_stats`` / ``load_all_stats`` (never fetch).

Standard library only.
"""
from __future__ import annotations

import copy
import json
import math
import os
import random
import re
import sys
import time
import uuid
from collections import OrderedDict, namedtuple
from datetime import date
from pathlib import Path

_LIB = os.path.dirname(os.path.abspath(__file__))
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)

import orphan_ref_store as ors  # noqa: E402
from model_stats_windows import current_periods  # noqa: E402

BRANCH = "aitask-stats"
L_REF = f"refs/heads/{BRANCH}"
TMP_PREFIX = "refs/aitask-stats/tmp/"
IDENT = {
    "GIT_AUTHOR_NAME": "ait stats",
    "GIT_AUTHOR_EMAIL": "ait-stats@localhost",
    "GIT_COMMITTER_NAME": "ait stats",
    "GIT_COMMITTER_EMAIL": "ait-stats@localhost",
}
SCHEMA = 1
MAX_ATTEMPTS = 8
DEFAULT_TIMEOUT = 10.0
STATS_KEYS = ("usagestats", "verifiedstats")
MIGRATIONS_DIR = "migrations"

AGENT_RE = re.compile(r"[a-z][a-z0-9]*")
_MONTH_RE = re.compile(r"(\d{4})-(\d{2})")


class StatsError(RuntimeError):
    """A store operation failed; ``reason`` is a single-line token."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason.replace("\n", " ").replace("|", "/")[:200]


class TotalUnavailable(StatsError):
    """A write landed, but its reader-visible total cannot be stated."""


class StatsDiverged(StatsError):
    """Local and origin ``aitask-stats`` have diverged; nothing was written."""

    def __init__(self, local: str, remote: str):
        super().__init__(f"diverged:{local}|{remote}")
        self.local = local
        self.remote = remote


def _test_hook(point: str, **ctx) -> None:
    """No-op seam: tests replace it to act at a named point."""


def default_timeout() -> float:
    try:
        return float(os.environ.get("AIT_STATS_FETCH_TIMEOUT", DEFAULT_TIMEOUT))
    except ValueError:
        return DEFAULT_TIMEOUT


def check_agent(agent: str) -> str:
    if not isinstance(agent, str) or not AGENT_RE.fullmatch(agent):
        raise StatsError(f"invalid_agent:{agent!r}")
    return agent


def agent_path(agent: str) -> str:
    return f"{check_agent(agent)}.json"


def marker_path(agent: str) -> str:
    return f"{MIGRATIONS_DIR}/{check_agent(agent)}.json"


# ====================================================================== pure

def _field(obj, key):
    """jq ``.key``: null on null, the value on an object, an error otherwise."""
    if obj is None:
        return None
    if isinstance(obj, dict):
        return obj.get(key)
    raise StatsError("malformed_bucket")


def _add(a, b):
    """jq ``a + b`` for numbers, where null is the identity."""
    if a is None:
        return b
    if b is None:
        return a
    if isinstance(a, bool) or isinstance(b, bool) or \
            not isinstance(a, (int, float)) or not isinstance(b, (int, float)):
        raise StatsError("malformed_count")
    return a + b


def _jq_round(x) -> int:
    """jq ``round``: half away from zero (Python's ``round`` is half-even)."""
    return int(math.floor(x + 0.5)) if x >= 0 else -int(math.floor(-x + 0.5))


def empty_blob() -> dict:
    return {"schema": SCHEMA, "models": {}}


def parse_blob(data) -> dict:
    """The blob at ``<agent>.json`` (bytes or None) as a dict."""
    if data is None:
        return empty_blob()
    try:
        obj = json.loads(data.decode("utf-8") if isinstance(data, bytes) else data)
    except (ValueError, UnicodeDecodeError) as exc:
        raise StatsError(f"malformed_blob:{exc}") from None
    if not isinstance(obj, dict):
        raise StatsError("malformed_blob:not an object")
    if obj.get("schema") != SCHEMA:
        raise StatsError(f"unsupported_schema:{obj.get('schema')!r}")
    if not isinstance(obj.get("models"), dict):
        raise StatsError("malformed_blob:models")
    return obj


def render_blob(obj: dict) -> bytes:
    """Serialise a blob keeping its key order.

    Order is content: the migration absorbs each registry row's skills in the
    registry's order, and the overlay readers show a migrated agent's skills in
    the branch entry's order. Sorting here would reorder every reader's display
    at the cutover (t1912_5 parity). The parsed order round-trips, so a
    read-modify-write keeps it and appends new keys at the end.
    """
    return (json.dumps(obj, indent=2) + "\n").encode("utf-8")


def _stats_map(blob: dict, model: str, key: str) -> dict:
    """``blob.models[model][key]`` (created when absent), jq ``// {}`` style."""
    models = blob.setdefault("models", {})
    entry = models.get(model)
    if entry is None:
        entry = models[model] = {}
    if not isinstance(entry, dict):
        raise StatsError("malformed_model_entry")
    stats = entry.get(key)
    if stats is None or stats is False:
        stats = entry[key] = {}
    if not isinstance(stats, dict):
        raise StatsError(f"malformed_{key}")
    return stats


def bump_usage(blob: dict, model: str, skill: str, today: date, *, cli_id=None):
    """One usage run; returns ``(new_blob, month_runs)``.

    Port of the former jq ``render_usage_bump`` of ``aitask_usage_update.sh``.
    ``model`` is resolved through the blob's forwarding records first
    (``resolve_model``; only a matching ``cli_id`` routes). The input is not
    mutated.
    """
    p = current_periods(today)
    blob = copy.deepcopy(blob)
    model = resolve_model(blob, model, cli_id)
    stats = _stats_map(blob, model, "usagestats")
    existing = stats.get(skill)
    if isinstance(existing, dict) and "all_time" in existing:
        base = dict(existing)
        if base.get("prev_month") is None or base.get("prev_month") is False:
            base["prev_month"] = {"period": "", "runs": 0}
    else:
        base = {
            "all_time": {"runs": 0},
            "prev_month": {"period": "", "runs": 0},
            "month": {"period": p.month, "runs": 0},
            "week": {"period": p.week, "runs": 0},
        }
    at_runs = _add(_field(base.get("all_time"), "runs"), 1)
    month_period = _field(base.get("month"), "period")
    if month_period == p.month:
        pm = base.get("prev_month")
    elif month_period == p.prev_month:
        pm = base.get("month")
    else:
        pm = {"period": "", "runs": 0}
    m_runs = _add(_field(base.get("month"), "runs"), 1) if month_period == p.month else 1
    w_runs = (_add(_field(base.get("week"), "runs"), 1)
              if _field(base.get("week"), "period") == p.week else 1)
    stats[skill] = {
        "all_time": {"runs": at_runs},
        "prev_month": copy.deepcopy(pm),
        "month": {"period": p.month, "runs": m_runs},
        "week": {"period": p.week, "runs": w_runs},
    }
    return blob, m_runs


def record_verified(blob: dict, model: str, skill: str, score_100, today: date, *,
                    cli_id=None):
    """One verified score (already mapped: raw 1-5 x 20); returns
    ``(new_blob, all_time_average)``.

    Port of the former jq ``render_verified_update`` of
    ``aitask_verified_update.sh`` without its ``verified[skill]`` write:
    ``verified`` stays a registry prior on the task-data branch (t1912
    decision 4). ``model`` is resolved through the forwarding records first
    (``resolve_model``). The input is not mutated.
    """
    if isinstance(score_100, bool) or not isinstance(score_100, (int, float)):
        raise StatsError("malformed_score")
    p = current_periods(today)
    blob = copy.deepcopy(blob)
    model = resolve_model(blob, model, cli_id)
    stats = _stats_map(blob, model, "verifiedstats")
    existing = stats.get(skill)
    if isinstance(existing, dict) and "runs" in existing and "all_time" not in existing:
        # The old flat format, migrated to buckets.
        base = {
            "all_time": {"runs": existing.get("runs"), "score_sum": existing.get("score_sum")},
            "prev_month": {"period": "", "runs": 0, "score_sum": 0},
            "month": {"period": p.month, "runs": 0, "score_sum": 0},
            "week": {"period": p.week, "runs": 0, "score_sum": 0},
        }
    elif isinstance(existing, dict) and "all_time" in existing:
        base = dict(existing)
        if base.get("prev_month") is None or base.get("prev_month") is False:
            base["prev_month"] = {"period": "", "runs": 0, "score_sum": 0}
    else:
        base = {
            "all_time": {"runs": 0, "score_sum": 0},
            "prev_month": {"period": "", "runs": 0, "score_sum": 0},
            "month": {"period": p.month, "runs": 0, "score_sum": 0},
            "week": {"period": p.week, "runs": 0, "score_sum": 0},
        }
    at = base.get("all_time")
    at_runs = _add(_field(at, "runs"), 1)
    at_sum = _add(_field(at, "score_sum"), score_100)
    month = base.get("month")
    week = base.get("week")
    month_period = _field(month, "period")
    if month_period == p.month:
        pm = base.get("prev_month")
    elif month_period == p.prev_month:
        pm = month
    else:
        pm = {"period": "", "runs": 0, "score_sum": 0}
    same_month = month_period == p.month
    same_week = _field(week, "period") == p.week
    m_runs = _add(_field(month, "runs"), 1) if same_month else 1
    m_sum = _add(_field(month, "score_sum"), score_100) if same_month else score_100
    w_runs = _add(_field(week, "runs"), 1) if same_week else 1
    w_sum = _add(_field(week, "score_sum"), score_100) if same_week else score_100
    stats[skill] = {
        "all_time": {"runs": at_runs, "score_sum": at_sum},
        "prev_month": copy.deepcopy(pm),
        "month": {"period": p.month, "runs": m_runs, "score_sum": m_sum},
        "week": {"period": p.week, "runs": w_runs, "score_sum": w_sum},
    }
    if not at_runs:
        raise StatsError("malformed_count")
    return blob, _jq_round(at_sum / at_runs)


# ----------------------------------------------------------------- merging

def _num(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return 0
    return value


def _normalize(entry):
    """A skill entry as buckets; the flat ``{runs, score_sum}`` -> all_time only."""
    if not isinstance(entry, dict):
        return {}
    if "all_time" not in entry and "runs" in entry:
        at = {"runs": entry.get("runs")}
        if "score_sum" in entry:
            at["score_sum"] = entry.get("score_sum")
        return {"all_time": at}
    return entry


def _is_scored(*entries) -> bool:
    for entry in entries:
        for bucket in entry.values():
            if isinstance(bucket, dict) and "score_sum" in bucket:
                return True
    return False


def _bucket(period, runs, score_sum, scored):
    out = {"period": period, "runs": runs}
    if scored:
        out["score_sum"] = score_sum
    return out


def _previous_month(period: str):
    m = _MONTH_RE.fullmatch(period or "")
    if not m:
        return None
    year, month = int(m.group(1)), int(m.group(2))
    if not 1 <= month <= 12:
        return None
    if month == 1:
        return f"{year - 1:04d}-12"
    return f"{year:04d}-{month - 1:02d}"


def merge_buckets(a, b) -> dict:
    """The sum of two skill entries (legacy overlay / migration absorb).

    - ``all_time`` adds;
    - ``month`` + ``prev_month`` of both sides are summed per period, then
      re-slotted around the newest period: ``month`` is the newest,
      ``prev_month`` the calendar month before it (empty when neither side has
      it);
    - ``week``: equal periods sum, otherwise the newer period wins.
    A flat ``{runs, score_sum}`` side contributes to ``all_time`` only.
    """
    a, b = _normalize(a), _normalize(b)
    scored = _is_scored(a, b)
    at_a, at_b = a.get("all_time") or {}, b.get("all_time") or {}
    if not isinstance(at_a, dict):
        at_a = {}
    if not isinstance(at_b, dict):
        at_b = {}
    all_time = {"runs": _num(at_a.get("runs")) + _num(at_b.get("runs"))}
    if scored:
        all_time["score_sum"] = _num(at_a.get("score_sum")) + _num(at_b.get("score_sum"))

    months: dict = {}
    for side in (a, b):
        for slot in ("month", "prev_month"):
            bucket = side.get(slot)
            if not isinstance(bucket, dict):
                continue
            period = bucket.get("period")
            if not isinstance(period, str) or not period:
                continue
            acc = months.setdefault(period, [0, 0])
            acc[0] += _num(bucket.get("runs"))
            acc[1] += _num(bucket.get("score_sum"))
    if months:
        newest = max(months)
        month = _bucket(newest, months[newest][0], months[newest][1], scored)
        prev = _previous_month(newest)
        if prev is not None and prev in months:
            prev_month = _bucket(prev, months[prev][0], months[prev][1], scored)
        else:
            prev_month = _bucket("", 0, 0, scored)
    else:
        month = _bucket("", 0, 0, scored)
        prev_month = _bucket("", 0, 0, scored)

    weeks = []
    for side in (a, b):
        bucket = side.get("week")
        if isinstance(bucket, dict) and isinstance(bucket.get("period"), str) \
                and bucket.get("period"):
            weeks.append(bucket)
    if not weeks:
        week = _bucket("", 0, 0, scored)
    else:
        newest = max(w["period"] for w in weeks)
        same = [w for w in weeks if w["period"] == newest]
        week = _bucket(newest, sum(_num(w.get("runs")) for w in same),
                       sum(_num(w.get("score_sum")) for w in same), scored)
    return {"all_time": all_time, "prev_month": prev_month, "month": month,
            "week": week}


def merge_stats(legacy: dict, branch: dict) -> dict:
    """Effective ``{model: {stats_key: {skill: entry}}}`` from both sources.

    A skill present on one side only is that side's entry unchanged (a deep
    copy), so the effective values equal today's file values while the branch
    holds nothing for it. Both sides => ``merge_buckets``.
    """
    out: dict = {}
    for model in sorted(set(legacy) | set(branch)):
        lrow = legacy.get(model) if isinstance(legacy.get(model), dict) else {}
        brow = branch.get(model) if isinstance(branch.get(model), dict) else {}
        row = {}
        for key in STATS_KEYS:
            if key not in lrow and key not in brow:
                continue
            lstats = lrow.get(key) if isinstance(lrow.get(key), dict) else {}
            bstats = brow.get(key) if isinstance(brow.get(key), dict) else {}
            merged = {}
            for skill in sorted(set(lstats) | set(bstats)):
                if skill in lstats and skill in bstats:
                    merged[skill] = merge_buckets(lstats[skill], bstats[skill])
                else:
                    merged[skill] = copy.deepcopy(
                        lstats[skill] if skill in lstats else bstats[skill])
            row[key] = merged
        out[model] = row
    return out


def absorb_models(legacy: dict, branch: dict) -> dict:
    """The branch ``models`` map after absorbing ``legacy`` counters (t1912_5).

    Values equal ``merge_stats(legacy, branch)``, so the post-migration totals
    are exactly the pre-migration effective totals. **Order** follows what the
    overlay readers showed before the cutover (``_overlay_key``): each key keeps
    the registry's skill order, and branch-only skills follow sorted. Registry
    models come first, in registry order; then branch-only models.
    """
    out: dict = {}
    for model in list(legacy) + sorted(set(branch) - set(legacy)):
        lrow = legacy.get(model) if isinstance(legacy.get(model), dict) else {}
        brow = branch.get(model) if isinstance(branch.get(model), dict) else {}
        row = {}
        for key in STATS_KEYS:
            bkey = brow.get(key) if isinstance(brow.get(key), dict) else {}
            if isinstance(lrow.get(key), dict):
                row[key] = _overlay_key(lrow[key], bkey)
            elif key in brow:
                row[key] = copy.deepcopy(brow[key])
        out[model] = row
    return out


# ------------------------------------------------------------------ renames
#
# A registry rename (t2342: the opencode refresh's cli_id-keyed rename) moves a
# model's counters to its new name and leaves an identity-bound forwarding
# record in the same commit:
#
#     "renamed": {"<old>": {"to": "<new>", "cli_id": "<cli_id>"}}
#
# Readers ignore the map (they key on registry names). Writers resolve their
# target through it (``resolve_model``) inside the leased render, so a writer
# that validated ``old`` before the registry swap lands under ``new`` — on every
# retry. Only a writer whose ``cli_id`` matches the record is routed: a
# different model that later registers the old name keeps its own history.

RENAMED_KEY = "renamed"


def _renamed_map(blob: dict) -> dict:
    renamed = blob.get(RENAMED_KEY)
    if renamed is None:
        return {}
    if not isinstance(renamed, dict):
        raise StatsError("malformed_renamed")
    for name, rec in renamed.items():
        if not (isinstance(rec, dict) and isinstance(rec.get("to"), str) and rec["to"]
                and isinstance(rec.get("cli_id"), str) and rec["cli_id"]):
            raise StatsError("malformed_renamed")
    return renamed


def resolve_model(blob: dict, model: str, cli_id) -> str:
    """The name a write for ``model`` lands under.

    Follows ``renamed[model]`` while the record's ``cli_id`` equals ``cli_id``.
    An empty or missing ``cli_id`` never routes. Raises ``StatsError``
    (``malformed_renamed`` / ``rename_cycle``).
    """
    if not cli_id:
        # Nothing routes without an identity, so the map is not even read: the
        # CLI resolves once and calls the counter helpers with that target and
        # no cli_id, and this path must not validate the map a second time.
        return model
    renamed = _renamed_map(blob)
    if not renamed:
        return model
    seen = set()
    current = model
    while True:
        rec = renamed.get(current)
        if rec is None or rec["cli_id"] != cli_id:
            return current
        if current in seen or len(seen) > len(renamed):
            raise StatsError("rename_cycle")
        seen.add(current)
        current = rec["to"]


def route_legacy(blob: dict, legacy: dict, cli_ids: dict) -> dict:
    """``legacy`` (``{name: counters}``) re-keyed through the forwarding records.

    The migration absorb's routing: a registry row whose ``cli_id``
    (``cli_ids[name]``) matches a record lands under the record's target, as a
    counter write would. Keeps ``legacy``'s order. Two rows landing on one name
    raise ``StatsError("legacy_route_collision:<name>")`` — summing them would
    merge two models. Without records the result equals ``legacy``.
    """
    out: dict = {}
    for name, counters in legacy.items():
        target = resolve_model(blob, name, cli_ids.get(name))
        if target in out:
            raise StatsError(f"legacy_route_collision:{target}")
        out[target] = counters
    return out


def move_model(blob: dict, old: str, new: str, cli_id: str, *,
               adopt_source=False, adopt_destination=False):
    """Move ``old``'s counters to ``new`` and record the forwarding.

    Returns ``(new_blob, outcome)``; the input is not mutated. Outcomes:

    - ``moved`` / ``merged`` — ``old`` had counters; ``merged`` when ``new``
      had some too (skills on both sides summed, ``absorb_models``);
    - ``recorded`` — nothing to move; only the forwarding record is written
      (a writer that validated ``old`` must still land under ``new``);
    - ``done`` — this rename's record already exists and ``old`` has no
      counters: nothing to write.

    Ownership is proven, never assumed (raises ``StatsError``, input intact):

    - ``rename_conflict:<old>-><to>`` — ``old`` already forwards elsewhere (or
      for another ``cli_id``);
    - ``source_owner_unproven:<old>`` — this rename's record exists, yet
      ``old`` holds counters again: another model may have taken the name and
      written there unrouted. ``adopt_source`` is the operator's assertion
      that they are this model's;
    - ``destination_owner_unproven:<new>`` — ``new`` holds counters and no
      record of this rename proves they are this model's.
      ``adopt_destination`` is the operator's assertion.
    """
    if not (isinstance(old, str) and isinstance(new, str) and old and new) or old == new:
        raise StatsError("rename_invalid")
    if not isinstance(cli_id, str) or not cli_id:
        raise StatsError("rename_invalid")
    models = blob.get("models")
    if not isinstance(models, dict):
        raise StatsError("malformed_blob:models")
    renamed = _renamed_map(blob)
    rec = renamed.get(old)
    ours = rec is not None and rec["to"] == new and rec["cli_id"] == cli_id
    if rec is not None and not ours:
        raise StatsError(f"rename_conflict:{old}->{rec['to']}")
    for name in (old, new):
        if name in models and not isinstance(models[name], dict):
            raise StatsError("malformed_model_entry")
    if ours and old in models and not adopt_source:
        raise StatsError(f"source_owner_unproven:{old}")
    if not ours and new in models and not adopt_destination:
        raise StatsError(f"destination_owner_unproven:{new}")

    if old not in models and ours:
        return blob, "done"

    out = copy.deepcopy(blob)
    out_models = out["models"]
    if old in out_models:
        src = out_models[old]
        if new in out_models:
            outcome = "merged"
            out_models[new] = absorb_models({new: src}, {new: out_models[new]})[new]
            del out_models[old]
        else:
            outcome = "moved"
            # The moved entry takes old's position (order is content: render_blob).
            out["models"] = OrderedDict(
                (new if name == old else name, entry) for name, entry in out_models.items())
    else:
        outcome = "recorded"

    new_renamed = OrderedDict()
    for name, r in renamed.items():
        if name == new and r["cli_id"] == cli_id:
            continue  # a rename back: new is this model's live name again
        if r["to"] == old and r["cli_id"] == cli_id:
            r = {"to": new, "cli_id": cli_id}  # chain compression
        new_renamed[name] = dict(r)
    new_renamed[old] = {"to": new, "cli_id": cli_id}
    out[RENAMED_KEY] = new_renamed
    return out, outcome


# =============================================================== git: write

def _jitter(attempt: int) -> None:
    if attempt:
        time.sleep(random.uniform(0.05, 0.4) * attempt)


#: ``update(..., return_commit=True)``: the value ``fn`` returned, the commit
#: that landed, and what happened to the local ref afterwards (``ADVANCED`` |
#: ``ALREADY_NEWER`` | ``DIVERGED`` | ``ERROR:<reason>``).
UpdateResult = namedtuple("UpdateResult", "value commit local_ref")


def update(project_root, agent, fn, *, timeout=None, message=None, remote="origin",
           return_commit=False, marker_gate=None):
    """Read-modify-write ``<agent>.json``; return ``fn``'s value.

    ``fn(blob) -> (new_blob, value)`` runs on the blob read from the base it
    will be committed on, and again from the re-read tip after every lost race.
    Raises ``StatsError`` (``StatsDiverged`` when local and origin diverged).

    A thin adapter over ``write`` (one path, always a change): the push, the
    publication gate and the never-raise-after-OK rule are ``write``'s. With
    ``return_commit`` the result is an ``UpdateResult``.
    """
    path = agent_path(agent)

    def render(read):
        new_blob, value = fn(parse_blob(read(path)))
        return {path: render_blob(new_blob)}, value

    res = write(project_root, render, timeout=timeout, remote=remote,
                message=message or f"ait: Update {agent} stats",
                marker_gate=marker_gate)
    return res if return_commit else res.value


def write(project_root, render, *, message, timeout=None, remote="origin",
          marker_gate=None):
    """Leased read-modify-write of any set of paths; returns an ``UpdateResult``.

    ``render(read) -> (changes, value)`` runs against the base the commit is
    built on (``read(path)`` -> bytes or None there), and again from the re-read
    tip after every lost race. ``changes`` is ``{path: bytes|None}`` (None
    deletes), or None for "nothing to write": then no commit is built and
    nothing is pushed, but the local read ref is fast-forwarded to the base the
    render saw (ff-only, so concurrent local progress is never rewound), because
    readers read only ``refs/heads/aitask-stats`` — the result is
    ``UpdateResult(value, None, "UNCHANGED:<advance outcome>")``.

    **Publication gate.** Every push carries the whole local history, so before
    one, every migration marker the commit would newly publish
    (``unpublished_markers``) goes to ``marker_gate(markers)``, which returns
    to allow the push or raises. Without a gate (every ordinary counter writer)
    such a write is **held locally**: committed on the local ref only, never
    pushed, reported as ``local_ref == "HELD_LOCAL:<agents>"``. A held write is
    recorded; the validated migration route publishes it later. This keeps an
    offline migration's marker — whose strip origin's registry may not contain —
    off origin without making the writers fetch the task-data branch.

    Once the leased push reports ``OK`` the write is durable on origin, so
    nothing after it may raise: a local ref that cannot be fast-forwarded (or a
    git failure while trying) is reported in ``local_ref``, never as an error.
    """
    root = ors.toplevel(project_root)
    timeout = default_timeout() if timeout is None else float(timeout)
    has_remote = ors.remote_url(root, remote) is not None
    last = "contended"
    for attempt in range(MAX_ATTEMPTS):
        _jitter(attempt)
        local = ors.resolve(root, L_REF)
        if not has_remote:
            changes, value = _call_render(root, local, render)
            if changes is None:
                return UpdateResult(value, None, "UNCHANGED:ALREADY_NEWER")
            commit = _commit(root, local, changes, message)
            _test_hook("after_render", attempt=attempt, base=local, commit=commit)
            if ors.cas_local(root, L_REF, commit, local) == "OK":
                return UpdateResult(value, commit, "ADVANCED")
            last = "local_conflict"
            continue

        probe = ors.probe_remote_branch(root, BRANCH, timeout, remote)
        if probe.startswith("ERROR:"):
            raise StatsError(f"unreachable:{probe[len('ERROR:'):]}")
        remote_tip = None
        if probe == "ABSENT":
            # Local-only history (or nothing) becomes the base: one push both
            # publishes it and lands this write.
            base = local
        else:
            remote_tip, err = ors.fetch_pinned(root, BRANCH, timeout, remote,
                                               tmp_prefix=TMP_PREFIX)
            if err:
                raise StatsError(f"unreachable:{err}")
            if local is None or ors.is_ancestor(root, local, remote_tip):
                base = remote_tip
            elif ors.is_ancestor(root, remote_tip, local):
                base = local  # local strictly ahead: a fast-forward loses nothing
            else:
                raise StatsDiverged(local, remote_tip)
        _test_hook("after_pin", attempt=attempt, base=base, remote=remote_tip)
        changes, value = _call_render(root, base, render)
        if changes is None:
            outcome = _advance_quietly(root, base) if base else "ALREADY_NEWER"
            return UpdateResult(value, None, f"UNCHANGED:{outcome}")
        commit = _commit(root, base, changes, message)
        pending = unpublished_markers(root, commit, remote_tip)
        if pending:
            if marker_gate is None:
                if base != local:
                    # Only local-only history can carry an unpublished marker
                    # an ordinary write did not author; a write that adds one
                    # itself must come through the migration route.
                    raise StatsError("unpublishable_marker:" + ",".join(sorted(pending)))
                if ors.cas_local(root, L_REF, commit, local) == "OK":
                    return UpdateResult(value, commit,
                                        "HELD_LOCAL:" + ",".join(sorted(pending)))
                last = "local_conflict"
                continue
            marker_gate(pending)
        status = ors.cas_push(root, commit, BRANCH, remote_tip, timeout, remote)
        _test_hook("after_push", attempt=attempt, status=status, commit=commit)
        if status == "CONFLICT":
            last = "contended"
            continue
        if status != "OK":
            raise StatsError(status[len("ERROR:"):] if status.startswith("ERROR:") else status)
        # Durable from here on: report local-ref trouble, never raise it.
        return UpdateResult(value, commit, _advance_quietly(root, commit, pushed=True))
    raise StatsError(last)


def _call_render(root, base, render):
    def read(path):
        return ors.read_file(root, base, path) if base else None
    return render(read)


def _advance_quietly(root, commit, pushed=False) -> str:
    """Fast-forward the local read ref to ``commit``; report, never raise."""
    try:
        outcome = ors.advance_ref(root, L_REF, commit)
    except Exception as exc:  # noqa: BLE001 - GitError, OSError, anything
        outcome = "ERROR:" + (" ".join(str(exc).split())[:200] or type(exc).__name__)
    if outcome == "DIVERGED" or outcome.startswith("ERROR:"):
        what = "pushed" if pushed else "validated"
        try:
            sys.stderr.write(f"model_stats_store: {what} {commit[:12]} but {L_REF} "
                             f"could not be fast-forwarded to it ({outcome})\n")
        except Exception:  # noqa: BLE001 - a closed stderr must not undo a push
            pass
    return outcome


def _commit(root, base, changes, message):
    # The write id makes every commit unique. Without it, two writers that
    # pinned the same tip and computed the same increment (same identity, same
    # second) build byte-identical commits; the second leased push then reports
    # "up to date" as success and one increment is silently lost.
    message = f"{message}\n\nStats-Write-Id: {uuid.uuid4().hex}\n"
    return ors.build_commit(root, base, changes, message, ident=IDENT)


# ========================================================= migration markers

_SHA_RE = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?")
MARKER_KEYS = ("absorbed_at", "absorbed_runs", "agent", "migration_id", "schema",
               "source_blob", "source_commit", "strip_commit")


class MarkerUnpublishable(StatsError):
    """A local-only migration marker failed validation; nothing was published."""

    def __init__(self, agent: str, why: str):
        super().__init__(f"marker_unpublishable:{agent}:{why}")
        self.agent = agent
        self.why = why


def marker_blob(*, agent, migration_id, strip_commit, source_commit, source_blob,
                absorbed_runs, absorbed_at) -> bytes:
    """``migrations/<agent>.json``: the cutover record (t1912_5).

    Every marker names a baseline strip commit on the task-data branch (an
    empty commit when the source carried no counters); ``source_commit`` is its
    parent, ``source_blob`` the registry blob absorbed from there (None when
    that commit had no registry file).
    """
    obj = {"schema": SCHEMA, "agent": check_agent(agent), "migration_id": migration_id,
           "strip_commit": strip_commit, "source_commit": source_commit,
           "source_blob": source_blob, "absorbed_runs": absorbed_runs,
           "absorbed_at": absorbed_at}
    parse_marker(json.dumps(obj).encode())  # never write what we would refuse
    return render_blob(obj)


def parse_marker(data) -> dict:
    try:
        obj = json.loads(data.decode("utf-8") if isinstance(data, bytes) else data)
    except (ValueError, UnicodeDecodeError, AttributeError):
        raise StatsError("malformed_marker") from None
    ok = (isinstance(obj, dict) and tuple(sorted(obj)) == MARKER_KEYS
          and obj["schema"] == SCHEMA
          and isinstance(obj["agent"], str) and AGENT_RE.fullmatch(obj["agent"])
          and isinstance(obj["migration_id"], str) and obj["migration_id"]
          and isinstance(obj["strip_commit"], str) and _SHA_RE.fullmatch(obj["strip_commit"])
          and isinstance(obj["source_commit"], str) and _SHA_RE.fullmatch(obj["source_commit"])
          and (obj["source_blob"] is None
               or (isinstance(obj["source_blob"], str) and _SHA_RE.fullmatch(obj["source_blob"])))
          and isinstance(obj["absorbed_runs"], int) and not isinstance(obj["absorbed_runs"], bool)
          and obj["absorbed_runs"] >= 0
          and isinstance(obj["absorbed_at"], str) and obj["absorbed_at"])
    if not ok:
        raise StatsError("malformed_marker")
    return obj


def _marker_blob_ids(root, commit) -> dict:
    """``{agent: blob sha}`` of every ``migrations/<agent>.json`` in ``commit``."""
    out = {}
    for path, sha in ors.read_tree(root, commit).items():
        if path.startswith(MIGRATIONS_DIR + "/") and path.endswith(".json"):
            name = path[len(MIGRATIONS_DIR) + 1:-len(".json")]
            if AGENT_RE.fullmatch(name):
                out[name] = sha
    return out


def unpublished_markers(root, commit, remote_tip) -> dict:
    """``{agent: marker bytes}`` that pushing ``commit`` would newly publish.

    Every marker in ``commit``'s tree whose blob is absent from ``remote_tip``'s
    tree, or differs there — of every agent, not only the one being written,
    because a push carries the whole local history. ``remote_tip`` None (origin
    ABSENT) => every marker.
    """
    mine = _marker_blob_ids(root, commit)
    theirs = _marker_blob_ids(root, remote_tip) if remote_tip else {}
    wanted = {agent: sha for agent, sha in mine.items() if theirs.get(agent) != sha}
    if not wanted:
        return {}
    blobs = ors.cat_blobs(root, wanted.values())
    return {agent: blobs[sha] for agent, sha in wanted.items()}


def publish(project_root, *, marker_gate=None, timeout=None, remote="origin"):
    """Make origin and the local read ref hold the same stats history.

    Local behind (or absent) => fast-forward the local ref; local strictly
    ahead (or origin ABSENT) => push it, after every marker it would newly
    publish passed ``marker_gate`` (no gate => ``StatsError`` when there are
    any). Never builds a commit, never rewinds. Returns the shared tip (None
    when neither side has history). No remote => the local tip.
    Raises ``StatsError`` (unreachable / contended), ``StatsDiverged``, or
    whatever the gate raises.
    """
    root = ors.toplevel(project_root)
    timeout = default_timeout() if timeout is None else float(timeout)
    if ors.remote_url(root, remote) is None:
        return ors.resolve(root, L_REF)

    def gate(commit, remote_tip):
        pending = unpublished_markers(root, commit, remote_tip)
        if pending:
            if marker_gate is None:
                raise StatsError("unvalidated_markers:" + ",".join(sorted(pending)))
            marker_gate(pending)

    for attempt in range(MAX_ATTEMPTS):
        _jitter(attempt)
        local = ors.resolve(root, L_REF)
        probe = ors.probe_remote_branch(root, BRANCH, timeout, remote)
        if probe.startswith("ERROR:"):
            raise StatsError(f"unreachable:{probe[len('ERROR:'):]}")
        if probe == "ABSENT":
            if local is None:
                return None
            gate(local, None)
            status = ors.cas_push(root, local, BRANCH, None, timeout, remote)
        else:
            remote_tip, err = ors.fetch_pinned(root, BRANCH, timeout, remote,
                                               tmp_prefix=TMP_PREFIX)
            if err:
                raise StatsError(f"unreachable:{err}")
            if local is None or ors.is_ancestor(root, local, remote_tip):
                if ors.advance_ref(root, L_REF, remote_tip) == "ADVANCED" \
                        or ors.resolve(root, L_REF) == remote_tip:
                    return remote_tip
                continue  # the local ref moved meanwhile: classify again
            if not ors.is_ancestor(root, remote_tip, local):
                raise StatsDiverged(local, remote_tip)
            gate(local, remote_tip)
            status = ors.cas_push(root, local, BRANCH, remote_tip, timeout, remote)
        if status == "OK":
            return local
        if status != "CONFLICT":
            raise StatsError(status[len("ERROR:"):] if status.startswith("ERROR:") else status)
    raise StatsError("contended")


# ============================================================= git: refresh

def refresh(project_root, timeout=None, remote="origin"):
    """Fast-forward ``refs/heads/aitask-stats`` from origin; never raises.

    Returns ``(kind, detail)``: ``("refreshed", <sha>)``, ``("skipped",
    <reason>)`` or ``("diverged", "<local>|<remote>")`` (the ref is not moved).
    """
    try:
        root = ors.toplevel(project_root)
        timeout = default_timeout() if timeout is None else float(timeout)
        if ors.remote_url(root, remote) is None:
            return ("skipped", "no_remote")
        probe = ors.probe_remote_branch(root, BRANCH, timeout, remote)
        if probe.startswith("ERROR:"):
            return ("skipped", f"unreachable:{probe[len('ERROR:'):]}")
        if probe == "ABSENT":
            return ("skipped", "absent")
        remote_tip, err = ors.fetch_pinned(root, BRANCH, timeout, remote,
                                           tmp_prefix=TMP_PREFIX)
        if err:
            return ("skipped", f"unreachable:{err}")
        local = ors.resolve(root, L_REF)
        if local is None or ors.is_ancestor(root, local, remote_tip):
            outcome = ors.advance_ref(root, L_REF, remote_tip)
            if outcome == "DIVERGED":
                now = ors.resolve(root, L_REF) or ""
                return ("diverged", f"{now}|{remote_tip}")
            return ("refreshed", ors.resolve(root, L_REF) or remote_tip)
        if ors.is_ancestor(root, remote_tip, local):
            return ("refreshed", local)
        return ("diverged", f"{local}|{remote_tip}")
    except Exception as exc:  # noqa: BLE001 - best-effort by contract
        reason = str(exc).replace("\n", " ").replace("|", "/")[:200]
        return ("skipped", f"error:{reason}")


# ================================================================== loader

_CACHE_MAX = 16
_branch_cache: "OrderedDict[tuple, dict]" = OrderedDict()
_layout_cache: dict = {}
_reported: set = set()


def _layout(project_root):
    """``(toplevel, realpath(common dir))`` of a project.

    Cached per realpath(project_root): it describes the repository's structure,
    not its content; the content key is the commit sha below.
    """
    key = os.path.realpath(str(project_root))
    hit = _layout_cache.get(key)
    if hit is None:
        top = ors.toplevel(project_root)
        hit = (top, ors.git_common_dir(top))
        _layout_cache[key] = hit
    return hit


def _parse_branch(files: dict) -> dict:
    agents: dict = {}
    markers: set = set()
    for path, data in files.items():
        if path.startswith(MIGRATIONS_DIR + "/") and path.endswith(".json"):
            name = path[len(MIGRATIONS_DIR) + 1:-len(".json")]
            if AGENT_RE.fullmatch(name):
                markers.add(name)
            continue
        if "/" in path or not path.endswith(".json"):
            continue
        name = path[:-len(".json")]
        if not AGENT_RE.fullmatch(name):
            continue
        try:
            agents[name] = parse_blob(data)["models"]
        except StatsError as exc:
            sys.stderr.write(f"model_stats_store: ignoring {path}: {exc.reason}\n")
    return {"agents": agents, "markers": frozenset(markers)}


_EMPTY_BRANCH = {"agents": {}, "markers": frozenset()}


def _branch_content(project_root) -> dict:
    """Parsed branch content at the current local ref (never fetches).

    Only this immutable parse is cached, keyed by (common dir, commit sha). A
    git failure reads as no branch content and is reported once per project.
    """
    try:
        top, common = _layout(project_root)
        sha = ors.resolve(top, L_REF)
        if sha is None:
            return _EMPTY_BRANCH
        key = (common, sha)
        hit = _branch_cache.get(key)
        if hit is not None:
            _branch_cache.move_to_end(key)
            return hit
        parsed = _parse_branch(ors.read_files(top, sha))
        _branch_cache[key] = parsed
        while len(_branch_cache) > _CACHE_MAX:
            _branch_cache.popitem(last=False)
        return parsed
    except (ors.GitError, OSError) as exc:
        where = os.path.realpath(str(project_root))
        if where not in _reported:
            _reported.add(where)
            sys.stderr.write(f"model_stats_store: stats branch unreadable in {where}: {exc}\n")
        return _EMPTY_BRANCH


def metadata_dir(project_root, metadata_path=None) -> Path:
    """Where ``models_<agent>.json`` lives for ``project_root``.

    Same rule as ``config_utils.load_all_models`` (which imports yaml, so it is
    restated here): ``metadata_path`` is used verbatim (cross-repo callers); else
    ``<root>/<TASK_DIR>/metadata``, where an ABSOLUTE ``TASK_DIR`` falls back to
    ``aitasks`` — ``root / abs`` would silently discard the root and read
    another project's counters.
    """
    if metadata_path is not None:
        return Path(metadata_path)
    rel = Path(os.environ.get("TASK_DIR", "aitasks"))
    if rel.is_absolute():
        rel = Path("aitasks")
    return Path(project_root) / rel / "metadata"


def _registry_root(project_root):
    """The root ``models_<agent>.json`` is read under.

    The same toplevel the branch read uses (``_layout``), so a nested directory
    reads its repository's registry rather than ``<nested>/<TASK_DIR>/metadata``
    — otherwise the branch and the legacy counters would come from two
    different places and a nested caller would see branch-only values (t2315).
    Outside a git work tree there is no toplevel, and the raw root is used, so
    legacy-only reads keep working there.
    """
    try:
        return _layout(project_root)[0]
    except (ors.GitError, OSError):
        return project_root


def legacy_models(project_root, agent, metadata_path=None, *, strict=False) -> dict:
    """``{model: {stats_key: ...}}`` from ``models_<agent>.json`` (read now).

    Readers use the lenient default: a missing, unreadable or invalid file reads
    as no counters. ``strict`` keeps only a missing file as "no counters" and
    raises ``TotalUnavailable`` for anything else, because a total computed
    without counters that do exist would be a wrong number. ``project_root`` is
    resolved with ``_registry_root``; an explicit ``metadata_path`` is verbatim.
    """
    root = project_root if metadata_path is not None else _registry_root(project_root)
    return _read_legacy(root, agent, metadata_path, strict=strict)


def _read_legacy(root, agent, metadata_path=None, *, strict=False) -> dict:
    """``legacy_models`` with ``root`` used verbatim (no git resolution).

    For callers that already hold the repository toplevel (``effective_total``):
    re-resolving it through ``_layout`` would cost a fresh writer process three
    more ``rev-parse`` calls for an answer it already has.
    """
    data = _read_registry(root, agent, metadata_path, strict=strict)
    return {} if data is None else registry_counters(data)


def _read_registry(root, agent, metadata_path=None, *, strict=False):
    """The parsed ``models_<agent>.json`` under ``root`` (verbatim), or None.

    None means "no counters": a missing file always, and an unreadable or
    invalid one unless ``strict`` (then ``TotalUnavailable``).
    """
    path = metadata_dir(root, metadata_path) / f"models_{check_agent(agent)}.json"
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as exc:
        if strict:
            raise TotalUnavailable(f"legacy_unreadable:{type(exc).__name__}") from None
        return None
    if not isinstance(data, dict):
        if strict:
            raise TotalUnavailable("legacy_unreadable:not_an_object")
        return None
    return data


def _identity_legacy(root, agent, target, cli_id, metadata_path=None) -> dict:
    """Legacy counters of a routed write, keyed by its ``target``.

    A write routed by a forwarding record targets ``new`` while this checkout's
    registry row for the model may still be named ``old`` and still carry the
    model's legacy counters. They belong to the identity, not to the name: take
    them from the ONE row whose ``cli_id`` matches, whatever its name. No row
    or several, or no registry at all -> ``TotalUnavailable`` (the complete
    total cannot be stated).
    """
    data = _read_registry(root, agent, metadata_path, strict=True)
    if data is None:
        # No registry, so no row can be shown to carry this identity's legacy
        # counters: unknown, exactly as for a registry with no matching row.
        raise TotalUnavailable("identity_unresolved")
    rows = data.get("models")
    matches = [row for row in (rows if isinstance(rows, list) else [])
               if isinstance(row, dict) and isinstance(row.get("name"), str)
               and row.get("cli_id") == cli_id]
    if len(matches) != 1:
        raise TotalUnavailable("identity_unresolved")
    counters = registry_counters({"models": matches})
    stats = counters.get(matches[0]["name"])
    return {target: stats} if stats else {}


def registry_counters(data) -> dict:
    """``{model: {stats_key: ...}}`` from a parsed ``models_<agent>.json``.

    The one reading of legacy counters out of registry rows: the loader's
    overlay and the migration's absorb both use it, so what the readers summed
    before a migration is exactly what the migration absorbs. Only dict values
    count; a later duplicate row name replaces an earlier one.
    """
    return {name: stats for name, (stats, _cli) in registry_counter_rows(data).items()}


def registry_counter_rows(data) -> dict:
    """``{model: (stats, cli_id or None)}`` — ``registry_counters`` with the
    identity of the ONE row that supplied each model's counters.

    Same row rule as ``registry_counters`` (which is derived from this): only
    rows with dict counters count, and a later duplicate name replaces an
    earlier one. The ``cli_id`` comes from that same row, never from another
    row of the name, so a rename's forwarding record can route the counters
    without attributing one model's runs to another's identity (t2342).
    """
    rows = data.get("models") if isinstance(data, dict) else None
    out: dict = {}
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict) or not isinstance(row.get("name"), str):
            continue
        stats = {k: row[k] for k in STATS_KEYS if isinstance(row.get(k), dict)}
        if stats:
            cli = row.get("cli_id")
            out[row["name"]] = (copy.deepcopy(stats),
                                cli if isinstance(cli, str) and cli else None)
    return out


def load_agent_stats(project_root, agent, *, metadata_path=None) -> dict:
    """Effective ``{model: {"usagestats": ..., "verifiedstats": ...}}``.

    Marker present => the branch only; absent => legacy file + branch. The
    legacy file and the merge are recomputed on every call; the result is a new
    object every time.
    """
    check_agent(agent)
    content = _branch_content(project_root)
    branch = content["agents"].get(agent, {})
    if agent in content["markers"]:
        return merge_stats({}, branch)
    return merge_stats(legacy_models(project_root, agent, metadata_path), branch)


def effective_total(project_root, agent, model, key, skill, today, committed_models,
                    commit, *, metadata_path=None, routed_from=None, cli_id=None):
    """The total readers now show for one skill, right after a write.

    Computed from the write's own snapshot, never from the loader: the loader is
    a display path that reads a git failure as "no branch" (legacy-only totals),
    and the local ref may not even point at the commit just pushed. Inputs:

    - ``committed_models``: the ``models`` map of the blob that ``commit`` holds;
    - the marker state inside ``commit`` (a failed read raises);
    - the legacy ``models_<agent>.json`` counters, strictly read, unless marked.

    ``usagestats`` -> runs of the bucket for ``today``'s month; ``verifiedstats``
    -> the all-time average (jq half-up rounding). Raises ``TotalUnavailable``
    whenever the honest answer is "unknown" (never 0, never the branch-only
    value).

    ``routed_from`` (with ``cli_id``) marks a write a forwarding record routed
    from ``routed_from`` to ``model``: the legacy counters then come from the
    registry row of that identity, whatever its name (``_identity_legacy``).
    """
    if key not in STATS_KEYS:
        raise TotalUnavailable("unknown_key")
    try:
        top = ors.toplevel(project_root)
        marked = ors.read_file(top, commit, marker_path(agent)) is not None
    except (ors.GitError, OSError) as exc:
        raise TotalUnavailable(f"marker_unreadable:{type(exc).__name__}") from None
    # The registry is looked up under the repository root that `update` wrote
    # into, never the caller's raw cwd: from a nested directory the latter
    # would miss the legacy counters and print the branch-only value. The
    # loaders follow the same rule (`_registry_root`); here `top` is already
    # resolved (a failed resolution is TotalUnavailable above, never the
    # loaders' raw-root fallback), so it is read verbatim with no second
    # lookup. An explicit metadata_path is still used verbatim.
    if marked:
        legacy = {}
    elif routed_from is not None and routed_from != model:
        legacy = _identity_legacy(top, agent, model, cli_id, metadata_path)
    else:
        legacy = _read_legacy(top, agent, metadata_path, strict=True)
    merged = merge_stats(legacy, committed_models or {})
    entry = _normalize(((merged.get(model) or {}).get(key) or {}).get(skill))
    if not entry:
        raise TotalUnavailable("entry_missing")
    if key == "usagestats":
        month = current_periods(today).month
        for name in ("month", "prev_month"):
            bucket = entry.get(name)
            if isinstance(bucket, dict) and bucket.get("period") == month:
                return _num(bucket.get("runs"))
        raise TotalUnavailable("period_not_in_view")
    at = entry.get("all_time") or {}
    runs = _num(at.get("runs"))
    if not runs:
        raise TotalUnavailable("no_runs")
    return _jq_round(_num(at.get("score_sum")) / runs)


def load_all_stats(project_root, *, metadata_path=None) -> dict:
    """``{agent: load_agent_stats(...)}`` over branch agents and models_*.json."""
    content = _branch_content(project_root)
    agents = set(content["agents"]) | set(content["markers"])
    root = project_root if metadata_path is not None else _registry_root(project_root)
    meta = metadata_dir(root, metadata_path)
    try:
        for entry in os.listdir(meta):
            if entry.startswith("models_") and entry.endswith(".json"):
                name = entry[len("models_"):-len(".json")]
                if AGENT_RE.fullmatch(name):
                    agents.add(name)
    except OSError:
        pass
    return {agent: load_agent_stats(project_root, agent, metadata_path=metadata_path)
            for agent in sorted(agents)}


# ================================================================= overlay

def _overlay_key(own, branch_entry):
    """One stats key of one row, file + branch, the file's skill order first.

    Skills on both sides are summed with ``merge_buckets``; a one-sided skill is
    a deep copy of its entry. Branch-only skills follow in sorted order. A
    non-dict file value contributes nothing (readers treat it as absent).
    """
    own = own if isinstance(own, dict) else {}
    out = {}
    for skill, entry in own.items():
        if skill in branch_entry:
            out[skill] = merge_buckets(entry, branch_entry[skill])
        else:
            out[skill] = copy.deepcopy(entry)
    for skill in sorted(set(branch_entry) - set(own)):
        out[skill] = copy.deepcopy(branch_entry[skill])
    return out


def overlay_rows(repo, agent, rows) -> list:
    """Registry ``rows`` with ``usagestats`` / ``verifiedstats`` made effective.

    ``repo`` is the directory the rows were read from (or the explicit project
    root they belong to), never an ambient cwd: the stats branch read is the one
    of the repository that holds that registry. The legacy counters are the
    rows' own values, so the result describes exactly the file the caller
    parsed. Per row and per stats key:

    - marker present  => the branch's entry, or the key is removed when the
      branch has none for this model;
    - no marker, no branch data => the row's own value, untouched in content and
      skill order (while the branch is empty, every reader sees today's file);
    - no marker, branch data => file + branch (``_overlay_key``).

    ``verified`` and every other field pass through. A non-dict row, or one
    without a string ``name``, passes through unchanged. Input is never
    mutated; never fetches.
    """
    check_agent(agent)
    if not isinstance(rows, list):
        return rows
    content = _branch_content(repo)
    branch = content["agents"].get(agent, {})
    marked = agent in content["markers"]
    out = []
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("name"), str):
            out.append(row)
            continue
        brow = branch.get(row["name"])
        brow = brow if isinstance(brow, dict) else {}
        new = copy.deepcopy(row)
        for key in STATS_KEYS:
            bkey = brow.get(key) if isinstance(brow.get(key), dict) else None
            if marked:
                if bkey is None:
                    new.pop(key, None)
                else:
                    new[key] = copy.deepcopy(bkey)
            elif bkey:
                new[key] = _overlay_key(row.get(key), bkey)
        out.append(new)
    return out


def overlay_data(repo, agent, data):
    """A parsed ``models_<agent>.json`` with its rows overlaid (``overlay_rows``).

    Anything other than a dict whose ``models`` is a list is returned as is.
    """
    if not isinstance(data, dict) or not isinstance(data.get("models"), list):
        return data
    return {**data, "models": overlay_rows(repo, agent, data["models"])}


def branch_state(project_root) -> dict:
    """``{"sha": <sha|None>, "markers": [...]}`` of the local stats ref."""
    try:
        top, _ = _layout(project_root)
        sha = ors.resolve(top, L_REF)
    except (ors.GitError, OSError):
        sha = None
    content = _branch_content(project_root)
    return {"sha": sha, "markers": sorted(content["markers"])}
