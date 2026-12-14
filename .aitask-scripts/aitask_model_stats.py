#!/usr/bin/env python3
"""aitask_model_stats.py - CLI over lib/model_stats_store.py (the aitask-stats branch).

Verbs (single-line structured stdout, diagnostics on stderr):

  bump-usage      --agent A --model M --skill S [--date YYYY-MM-DD] [--cli-id C]
                  -> UPDATED:<A>/<M>:<S>:<month runs>
  record-verified --agent A --model M --skill S --score 1-5 [--date YYYY-MM-DD]
                  [--cli-id C]
                  -> UPDATED:<A>/<M>:<S>:<all-time average, 0-100>

                  --cli-id is the registry row's cli_id. With it, a forwarding
                  record left by a rename of M for the same cli_id routes the
                  write to the model's new name (the line still echoes M, and
                  the value is the new name's total, legacy counters taken from
                  the registry row of that cli_id). Without it nothing routes.

                  UPDATED: always means the write is recorded. The value is the
                  total every reader now shows (legacy file counters + branch,
                  or the branch alone once the agent is migrated), computed from
                  the commit just written. It is the literal `unknown` when that
                  total cannot be stated (stderr says why); the write still
                  stands and the exit status is 0. A local aitask-stats ref that
                  could not be advanced after a successful push is likewise a
                  stderr report, not a failure.
  refresh         [--timeout SECONDS]
                  -> REFRESHED:<sha> | REFRESH_SKIPPED:<reason> |
                     STATS_DIVERGED:<local>|<remote>      (always exit 0)
  export          --agent A      -> effective {"schema":1,"models":{...}} JSON
  overlay         --agent A --file F [--root R]
                                 -> F (a models_<A>.json) as JSON with its
                                    usagestats / verifiedstats made effective;
                                    --root defaults to F's directory
  show                           -> BRANCH:/MARKER: header, then one line per
                                    agent/model/stats key/skill
  rename-model    --agent A --from OLD --to NEW --cli-id C
                  [--adopt-source] [--adopt-destination]
                  Move OLD's counters to NEW and record the identity-bound
                  forwarding OLD -> NEW for C, in one leased commit (a record
                  is written even with no counters to move). One line:
                    RENAMED:<A>/<OLD>-><NEW>|moved|merged|recorded
                    RENAME_DONE:<A>/<OLD>-><NEW>|already_recorded (no commit)
                    RENAME_HELD:<A>/<OLD>-><NEW>|<reason>  (origin configured,
                        but the record cannot be published yet; exit 0)
                  Refusals (nothing written, exit 1):
                    STATS_ERROR:destination_owner_unproven:<NEW>
                    STATS_ERROR:source_owner_unproven:<OLD>
                    STATS_ERROR:rename_conflict:<OLD>-><other>
                  --adopt-* are the operator's assertion that the refused
                  history is this model's (model_stats_store.move_model).
  migrate         [--agent A] [--dry-run] [--timeout SECONDS]
                  One-time move of the legacy models_<agent>.json counters into
                  aitask-stats (lib/model_stats_migrate.py has the protocol).
                  One status line per agent:
                    MIGRATED:<A>|<strip commit>|<runs absorbed>
                    MIGRATE_NOOP:<A>|marked
                    MIGRATE_SKIPPED:<A>|no_registry
                    MIGRATE_DEFERRED:<A>|<reason>    (retried on the next run)
                    MIGRATE_ERROR:<A>|<reason>       (fail closed)
                    MIGRATE_PLAN:<A>|marker=..|baseline=..|absorb_runs=..|residue_runs=..
                                                     (--dry-run: nothing written)
                  plus STRIPPED_RESIDUE:<A>|<runs> when counters an older
                  framework wrote after the cutover were discarded. Exit 1 when
                  any MIGRATE_ERROR line was printed, else 0.

Failures: STATS_ERROR:usage:<msg> (exit 2), STATS_ERROR:<reason> (exit 1),
STATS_DIVERGED:<local>|<remote> (exit 1). Every verb takes --root (default: the
current directory); a directory inside a repository means that repository: the
stats branch and the legacy models_<agent>.json registry are both read at its
toplevel. Nothing here touches the task-data worktree.
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import re
import sys
from datetime import date

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(_HERE, "lib"))

import model_stats_store as mss  # noqa: E402
import orphan_ref_store as ors  # noqa: E402

MODEL_RE = re.compile(r"[a-z0-9_]+")
# Any non-empty skill the counter writers have always accepted (it is only ever
# a JSON key), so routing them through this CLI narrows nothing (t1912_4). The
# one refusal is a control character: it would split the single-line
# `UPDATED:<agent>/<model>:<skill>:<value>` result every caller parses.
SKILL_RE = re.compile(r"[^\x00-\x1f\x7f]+")
DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
# A registry cli_id (e.g. `opencode/foo-bar`, or a registered alias with a
# space): any non-empty value without control characters, the rule SKILL_RE
# applies too — it is only ever compared, never parsed, and a value registration
# accepted must never stop an ordinary counter write.
CLI_ID_RE = SKILL_RE


class UsageError(Exception):
    pass


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise UsageError(message)


def _line(text: str) -> None:
    sys.stdout.write(text + "\n")


def _today(value):
    if value is None:
        return date.today()
    if not DATE_RE.fullmatch(value):
        raise UsageError("--date must be YYYY-MM-DD")
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise UsageError(f"--date is not a valid date: {value}") from None


def _target(args):
    if not mss.AGENT_RE.fullmatch(args.agent or ""):
        raise UsageError(f"invalid --agent: {args.agent!r}")
    if not MODEL_RE.fullmatch(args.model or ""):
        raise UsageError(f"invalid --model: {args.model!r}")
    if not SKILL_RE.fullmatch(args.skill or ""):
        raise UsageError(f"invalid --skill: {args.skill!r}")


def _warn(text: str) -> None:
    try:
        sys.stderr.write(f"model-stats: {text}\n")
    except Exception:  # noqa: BLE001 - reporting must never undo a recorded write
        pass


def _write(args, key, render, message) -> int:
    """Run one counter write and print its UPDATED: line.

    Everything after ``mss.update`` returns runs on a write that is already
    durable, so no failure there may become a failure exit or read as "not
    recorded": local-ref trouble and an unavailable total are stderr reports.
    """
    today = _today(args.date)
    committed = {}

    def fn(blob):
        # Resolved once per attempt, on that attempt's base, inside the leased
        # write: a retry after a lost race re-resolves on the re-read tip, so a
        # rename that landed meanwhile routes this write to the model's new name
        # (t2342). The render writes under exactly this target and the reported
        # total is computed for it.
        target = mss.resolve_model(blob, args.model, args.cli_id)
        committed["target"] = target
        new_blob, value = render(blob, today, target)
        # The last call is the committed attempt: update() returns right after
        # that attempt's push (or local CAS) succeeds.
        committed["models"] = copy.deepcopy(new_blob.get("models") or {})
        return new_blob, value

    res = mss.update(args.root, args.agent, fn, message=message, return_commit=True)
    head = f"UPDATED:{args.agent}/{args.model}:{args.skill}:"
    try:
        if res.local_ref.startswith("HELD_LOCAL:"):
            agents = res.local_ref[len("HELD_LOCAL:"):]
            _warn(f"stats recorded locally only: the local {mss.L_REF} carries a migration "
                  f"marker for {agents} that origin does not have yet, and an offline "
                  f"migration is not published until it is validated; run './ait setup' "
                  f"(or 'aitask_model_stats.py migrate') to publish it")
        elif res.local_ref == "DIVERGED" or res.local_ref.startswith("ERROR:"):
            _warn(f"recorded on origin, but the local {mss.L_REF} was not advanced "
                  f"({res.local_ref}); run 'aitask_model_stats.py refresh' or './ait sync'")
        target = committed.get("target", args.model)
        total = mss.effective_total(args.root, args.agent, target, key, args.skill,
                                    today, committed.get("models"), res.commit,
                                    routed_from=args.model if target != args.model else None,
                                    cli_id=args.cli_id)
        text = f"{head}{total}"
    except Exception as exc:  # noqa: BLE001 - see the docstring
        reason = exc.reason if isinstance(exc, mss.StatsError) else type(exc).__name__
        _warn(f"recorded, but the effective total is unavailable ({reason})")
        text = f"{head}unknown"
    _line(text)
    return 0


def _cli_id(value, flag="--cli-id"):
    if value is not None and not CLI_ID_RE.fullmatch(value):
        raise UsageError(f"invalid {flag}: {value!r}")
    return value


def cmd_bump_usage(args) -> int:
    _target(args)
    _cli_id(args.cli_id)
    return _write(
        args, "usagestats",
        lambda blob, today, target: mss.bump_usage(blob, target, args.skill, today),
        f"ait: Update usage count {args.agent}/{args.model} {args.skill}")


def cmd_record_verified(args) -> int:
    _target(args)
    _cli_id(args.cli_id)
    if not re.fullmatch(r"[1-5]", args.score or ""):
        raise UsageError("--score must be an integer from 1 to 5")
    mapped = int(args.score) * 20
    return _write(
        args, "verifiedstats",
        lambda blob, today, target: mss.record_verified(blob, target, args.skill, mapped,
                                                        today),
        f"ait: Update verified score {args.agent}/{args.model} {args.skill}")


def cmd_rename_model(args) -> int:
    """Move a model's counters to its new name and record the forwarding.

    One leased write (``model_stats_store.move_model`` in the render, so every
    retry re-reads the tip). Moves and no-ops both use the store's
    ``(changes, value)`` render contract: a ``done`` rename returns no changes,
    so nothing is committed or pushed.
    """
    if not mss.AGENT_RE.fullmatch(args.agent or ""):
        raise UsageError(f"invalid --agent: {args.agent!r}")
    for flag, value in (("--from", args.old), ("--to", args.new)):
        if not MODEL_RE.fullmatch(value or ""):
            raise UsageError(f"invalid {flag}: {value!r}")
    if args.old == args.new:
        raise UsageError("--from and --to must differ")
    if not args.cli_id:
        raise UsageError("--cli-id is required")
    _cli_id(args.cli_id)
    path = mss.agent_path(args.agent)

    def render(read):
        blob, outcome = mss.move_model(mss.parse_blob(read(path)), args.old, args.new,
                                       args.cli_id, adopt_source=args.adopt_source,
                                       adopt_destination=args.adopt_destination)
        if outcome == "done":
            return None, outcome
        return {path: mss.render_blob(blob)}, outcome

    res = mss.write(args.root, render,
                    message=f"ait: Move {args.agent} stats {args.old} -> {args.new}")
    outcome = res.value
    pair = f"{args.agent}/{args.old}->{args.new}"
    held = res.local_ref.startswith("HELD_LOCAL:")
    # Bounded publication: the caller renames its registry only once the
    # record is on origin. A held write, or a "done" whose base may be a local
    # history origin never saw, is published here; a history carrying an
    # unvalidated migration marker cannot be, and is reported as held.
    if (held or outcome == "done") and ors.remote_url(
            ors.toplevel(args.root), "origin") is not None:
        try:
            mss.publish(args.root)
        except mss.StatsError as exc:
            if exc.reason.startswith("unvalidated_markers:"):
                _line(f"RENAME_HELD:{pair}|{exc.reason}")
                return 0
            raise
    elif res.local_ref == "DIVERGED" or res.local_ref.startswith("ERROR:"):
        _warn(f"recorded on origin, but the local {mss.L_REF} was not advanced "
              f"({res.local_ref}); run 'aitask_model_stats.py refresh' or './ait sync'")
    if outcome == "done":
        _line(f"RENAME_DONE:{pair}|already_recorded")
    else:
        _line(f"RENAMED:{pair}|{outcome}")
    return 0


def cmd_refresh(args) -> int:
    kind, detail = mss.refresh(args.root, timeout=args.timeout)
    if kind == "refreshed":
        _line(f"REFRESHED:{detail}")
    elif kind == "diverged":
        _line(f"STATS_DIVERGED:{detail}")
    else:
        _line(f"REFRESH_SKIPPED:{detail}")
    return 0


def cmd_export(args) -> int:
    if not mss.AGENT_RE.fullmatch(args.agent or ""):
        raise UsageError(f"invalid --agent: {args.agent!r}")
    models = mss.load_agent_stats(args.root, args.agent)
    sys.stdout.write(json.dumps({"schema": mss.SCHEMA, "models": models},
                                sort_keys=True, indent=2) + "\n")
    return 0


def cmd_overlay(args) -> int:
    if not mss.AGENT_RE.fullmatch(args.agent or ""):
        raise UsageError(f"invalid --agent: {args.agent!r}")
    path = args.file
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as exc:
        raise UsageError(f"unreadable --file {path!r}: {exc}") from None
    root = args.root if args.root is not None else os.path.dirname(os.path.abspath(path))
    out = mss.overlay_data(root, args.agent, data)
    sys.stdout.write(json.dumps(out, indent=2, ensure_ascii=False) + "\n")
    return 0


def cmd_show(args) -> int:
    state = mss.branch_state(args.root)
    _line(f"BRANCH:{state['sha'] or 'none'}")
    everything = mss.load_all_stats(args.root)
    for agent in sorted(everything):
        _line(f"MARKER:{agent}:{'yes' if agent in state['markers'] else 'no'}")
    for agent, models in sorted(everything.items()):
        for model, row in sorted(models.items()):
            for key in mss.STATS_KEYS:
                for skill, entry in sorted((row.get(key) or {}).items()):
                    at = mss._normalize(entry).get("all_time") or {}
                    runs = mss._num(at.get("runs"))
                    text = f"{agent}/{model} {key} {skill} all_time={runs}"
                    if key == "verifiedstats" and runs:
                        text += f" avg={mss._jq_round(mss._num(at.get('score_sum')) / runs)}"
                    _line(text)
    return 0


def cmd_migrate(args) -> int:
    # Imported here, not at the top: the counter writers run this CLI on every
    # completion and must not depend on the one-time migration module.
    import model_stats_migrate as msm

    if args.agent is not None and not mss.AGENT_RE.fullmatch(args.agent):
        raise UsageError(f"invalid --agent: {args.agent!r}")
    lines = msm.migrate(args.root, args.agent, dry_run=args.dry_run, timeout=args.timeout)
    for text in lines:
        _line(text)
    return 1 if any(t.startswith("MIGRATE_ERROR:") for t in lines) else 0


def build_parser() -> argparse.ArgumentParser:
    parser = _Parser(prog="aitask_model_stats.py", description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="verb", parser_class=_Parser)

    def add(name, func):
        p = sub.add_parser(name)
        p.add_argument("--root", default=os.getcwd())
        p.set_defaults(func=func)
        return p

    for name, func in (("bump-usage", cmd_bump_usage),
                       ("record-verified", cmd_record_verified)):
        p = add(name, func)
        p.add_argument("--agent", required=True)
        p.add_argument("--model", required=True)
        p.add_argument("--skill", required=True)
        p.add_argument("--date")
        p.add_argument("--cli-id")
        if name == "record-verified":
            p.add_argument("--score", required=True)
    p = add("refresh", cmd_refresh)
    p.add_argument("--timeout", type=float)
    p = add("export", cmd_export)
    p.add_argument("--agent", required=True)
    p = add("overlay", cmd_overlay)
    p.add_argument("--agent", required=True)
    p.add_argument("--file", required=True)
    p.set_defaults(root=None)
    add("show", cmd_show)
    p = add("rename-model", cmd_rename_model)
    p.add_argument("--agent", required=True)
    p.add_argument("--from", dest="old", required=True)
    p.add_argument("--to", dest="new", required=True)
    p.add_argument("--cli-id", required=True)
    p.add_argument("--adopt-source", action="store_true")
    p.add_argument("--adopt-destination", action="store_true")
    p = add("migrate", cmd_migrate)
    p.add_argument("--agent")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--timeout", type=float)
    return parser


def main(argv=None) -> int:
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
        if not getattr(args, "func", None):
            raise UsageError("a verb is required: bump-usage, record-verified, "
                             "refresh, export, overlay, show, migrate, rename-model")
        return args.func(args)
    except UsageError as exc:
        _line(f"STATS_ERROR:usage:{str(exc).replace(chr(10), ' ')}")
        return 2
    except mss.StatsDiverged as exc:
        _line(f"STATS_DIVERGED:{exc.local}|{exc.remote}")
        return 1
    except mss.StatsError as exc:
        _line(f"STATS_ERROR:{exc.reason}")
        return 1
    except Exception as exc:  # noqa: BLE001 - keep the one-line contract
        _line(f"STATS_ERROR:{type(exc).__name__}:{str(exc).replace(chr(10), ' ')[:200]}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
