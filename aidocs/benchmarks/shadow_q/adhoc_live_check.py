#!/usr/bin/env python3
"""Ad-hoc live check of the shadow `>q` / `>qd` / `>pd` wording (t2368).

A thin runner over ``harness.py``: it launches a small, fixed set of real
``codex exec`` sessions against replay fixtures, old wording against the
candidate wording, and records numbers only.

* **Old wording** runs on the frozen tree (``frozen/``) with ``v1_baseline``.
* **New wording** runs on a copy of the frozen tree in which the ``>qd``
  bullet is inserted, the proactive-offer line names ``>qd``, the ``>pd``
  bullet and ``plan-decisions.md`` are replaced by the candidate files in
  ``t2368/``, and the ``>q`` bullet comes
  from ``variants/v5_quick.md`` through the normal span substitution. The real
  ``frozen/`` is never touched.

Budget: one batch (``t2368``), one journal, one runner process at a time (an
exclusive ``flock`` held for the whole run), a strict invocation cap, and a
token threshold checked with headroom before **every** launch. The headroom is
an estimate of one call, not a bound: a single call can exceed it.

Raw answers stay in the private store (``runs/t2368/``). This repository gets
``runs/t2368/cells.jsonl``: counts and enums only.

Commands:
    adhoc_live_check.py plan
    adhoc_live_check.py run [--rows 1,3] [--redo]
    adhoc_live_check.py report
    adhoc_live_check.py verify-production
"""
from __future__ import annotations

import argparse
import copy
import fcntl
import hashlib
import json
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import harness as H  # noqa: E402
import scan_sessions as SCAN  # noqa: E402
from qspan import extract_q_bullet, find_q_span  # noqa: E402
from store import PublicSink, sha256_file  # noqa: E402

BATCH = "t2368"
CANDIDATES = HERE / "t2368"
NEW_VARIANT = "v5_quick"
OLD_VARIANT = "v1_baseline"
INVOCATION_CAP = 24            # approved 2026-11-27: 16 core + 8 reserve
TOKEN_THRESHOLD = 1_000_000    # Codex non-cached input + output tokens
TOKEN_HEADROOM = 200_000       # estimate of one call (5x the largest pilot call), not a bound
CELL_FIRST_TURN_ESTIMATE = 70_000  # measured: a startup turn used 54k-67k non-cached tokens
AGENT_STRINGS = {"gpt-6.2-sol": "codex/gpt6_2_sol", "gpt-6.1-sol": "codex/gpt6_1_sol"}
QD_PREFIX = "- `>qd`"
# The proactive offer after a capture (Step 1) names `>qd` beside `>q`.
OFFER_OLD = "→ offer `>q` to help the user decide what to do; a plan is on screen"
OFFER_NEW = ("→ offer `>q` to help the user decide what to do (`>qd` for a full comparison\n"
             "of its options); a plan is on screen")
PD_PREFIX = "- `>pd`"

# row, model, wording, code, scenario
CELLS = (
    (1, "gpt-6.2-sol", "new", ">q", "workflow_menu"),
    (2, "gpt-6.2-sol", "old", ">q", "workflow_menu"),
    (3, "gpt-6.2-sol", "new", ">qd", "file_selection"),
    (4, "gpt-6.2-sol", "new", ">q", "file_selection"),
    (5, "gpt-6.2-sol", "new", ">pd", "working_wait"),
    (6, "gpt-6.2-sol", "old", ">pd", "working_wait"),
    (7, "gpt-6.1-sol", "new", ">qd", "file_selection"),
    (8, "gpt-6.1-sol", "new", ">pd", "working_wait"),
)


class RunnerBusy(RuntimeError):
    """Another runner process holds the batch lock."""


class BatchLock:
    """Exclusive, non-blocking lock for one batch: recovery and reservation stay in one process."""

    def __init__(self, journal: Path):
        self.path = Path(str(journal) + ".lock")
        self.fh = None

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.fh = open(self.path, "w")
        try:
            fcntl.flock(self.fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.fh.close()
            self.fh = None
            raise RunnerBusy(f"another runner holds {self.path}") from None
        return self

    def __exit__(self, *_exc):
        if self.fh is not None:
            fcntl.flock(self.fh, fcntl.LOCK_UN)
            self.fh.close()
            self.fh = None


class HeadroomBudget(H.Budget):
    """``Budget`` whose every reservation also needs token headroom for one more call."""

    def __init__(self, *args, headroom: int = TOKEN_HEADROOM, **kwargs):
        super().__init__(*args, **kwargs)
        self.headroom = headroom

    def acquire(self, purpose: str, agent: str | None) -> str:
        with self.lock:
            if self.codex_tokens + self.headroom > self.codex_token_threshold:
                return "token_headroom"
        return super().acquire(purpose, agent)


def make_budget(journal: Path, limits: dict) -> HeadroomBudget:
    # No Claude call is made; the cost threshold only has to be above zero so it never trips.
    budget = HeadroomBudget(INVOCATION_CAP, 1.0, TOKEN_THRESHOLD, 0, journal=journal, batch=BATCH,
                            unreported_claude_usd=limits["unreported_claude_call_usd"],
                            unreported_codex_tokens=limits["unreported_codex_call_tokens"])
    budget.recover(journal)
    return budget


# --------------------------------------------------------------------------
# Wording trees
# --------------------------------------------------------------------------

def _bullet_span(lines: list[str], prefix: str) -> tuple[int, int]:
    starts = [i for i, ln in enumerate(lines) if ln.startswith(prefix)]
    if len(starts) != 1:
        raise RuntimeError(f"bullet {prefix!r} must occur exactly once, found {len(starts)}")
    end = starts[0] + 1
    while end < len(lines) and not lines[end].startswith(("- ", "**", "#")):
        end += 1
    while end - 1 > starts[0] and lines[end - 1].strip() == "":
        end -= 1
    return starts[0], end


def candidate(name: str) -> str:
    return (CANDIDATES / name).read_text(encoding="utf-8").rstrip("\n")


def new_skill_base(frozen_skill: str) -> str:
    """The frozen SKILL.md with the `>qd` bullet inserted and the `>pd` bullet replaced.

    The `>q` bullet is left as frozen: ``build_variant`` substitutes it afterwards.
    """
    if frozen_skill.count(OFFER_OLD) != 1:
        raise RuntimeError("the proactive-offer line must occur exactly once")
    lines = frozen_skill.replace(OFFER_OLD, OFFER_NEW).split("\n")
    s, e = _bullet_span(lines, PD_PREFIX)
    lines[s:e] = candidate("pd_bullet.md").split("\n")
    _qs, qe = find_q_span("\n".join(lines))
    lines[qe:qe] = candidate("qd_bullet.md").split("\n")
    return "\n".join(lines)


Q_ANSWER_LEAD = "  **The `>q` answer is short**"
# Rows 3-5 of the first pass were recorded under one combined hash, before the hash became
# per shortcode. This maps that value to the per-shortcode hashes of the very same texts.
LEGACY_SHA = {"aaaf3140ca5ea4dbebc77a380e85cfb791972287ffd6664e589d7c6ecd2645ca": {
    ">q": "f88695db2e77ec698949fde1d7b21166575d2db3cc44b606cb81db18b2d1b154",
    ">qd": "a2c84104d059ee80a114232bb5b2b7620a38a863dba4238441f96e76ae5c5048",
    ">pd": "5f43c48bfa68128f30f4eba6219a8e2444d4eb5ad5f764e696194774f467c04e"}}


def wording_sha(code: str) -> str:
    """Hash of the candidate text one shortcode's answer depends on.

    ``>q``: the offer line and the whole ``>q`` bullet. ``>qd``: the offer line, the
    steps it shares with ``>q`` (the bullet up to the ``>q`` answer block) and its own
    bullet. ``>pd``: its bullet and ``plan-decisions.md``. So revising one shortcode's
    own text voids that shortcode's answers only; revising the shared steps voids both
    ``>q`` and ``>qd``.
    """
    v5 = (H.VARIANTS_DIR / f"{NEW_VARIANT}.md").read_text(encoding="utf-8")
    if Q_ANSWER_LEAD not in v5:
        raise RuntimeError("the >q bullet has no answer block to split the shared steps from")
    parts = {">q": [OFFER_NEW, v5],
             ">qd": [OFFER_NEW, v5.split(Q_ANSWER_LEAD)[0], (CANDIDATES / "qd_bullet.md").read_text(encoding="utf-8")],
             ">pd": [(CANDIDATES / "pd_bullet.md").read_text(encoding="utf-8"),
                     (CANDIDATES / "plan-decisions.md").read_text(encoding="utf-8")]}[code]
    h = hashlib.sha256()
    for p in parts:
        h.update(p.encode("utf-8"))
    return h.hexdigest()


def build_new_tree(real_frozen: Path, dst: Path) -> Path:
    """Copy ``frozen/`` to ``dst`` and apply the candidate wording to every agent's render."""
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(real_frozen, dst)
    for agent in H.AGENT_DIRS:
        render = dst / agent / "render"
        if not render.is_dir():
            continue
        skill = render / "SKILL.md"
        skill.write_text(new_skill_base(skill.read_text(encoding="utf-8")), encoding="utf-8")
        (render / "plan-decisions.md").write_text(candidate("plan-decisions.md") + "\n", encoding="utf-8")
    return dst


# --------------------------------------------------------------------------
# Scoring (counts only)
# --------------------------------------------------------------------------

def score_answer(text: str) -> dict:
    pros, cons = SCAN.block_counts(text)
    return {"answer_chars": len(text), "pros_blocks": pros, "cons_blocks": cons,
            "old_labels": SCAN.old_label_answer(text),
            "answer_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest() if text else ""}


def load_rows(cells_path: Path) -> list[dict]:
    if not cells_path.exists():
        return []
    return [json.loads(x) for x in cells_path.read_text().splitlines() if x.strip()]


def counted_rows(rows: list[dict]) -> dict[int, dict]:
    """Latest counted record per row. A new-wording row counts only for its shortcode's current text."""
    done: dict[int, dict] = {}
    for r in rows:
        if not r.get("counted"):
            continue
        if r.get("wording") == "new":
            sha = r.get("wording_sha256", "")
            sha = LEGACY_SHA.get(sha, {}).get(r["code"], sha)
            if sha != wording_sha(r["code"]):
                continue
        done[int(r["row"])] = r
    return done


# --------------------------------------------------------------------------
# Commands
# --------------------------------------------------------------------------

def cmd_plan(_args) -> int:
    print(json.dumps({"batch": BATCH, "cells": len(CELLS), "invocations_first_pass": 2 * len(CELLS),
                      "invocation_cap": INVOCATION_CAP, "token_threshold": TOKEN_THRESHOLD,
                      "token_headroom_estimate": TOKEN_HEADROOM, "wording_sha256": {c: wording_sha(c) for c in (">q", ">qd", ">pd")},
                      "rows": [{"row": r, "model": m, "wording": w, "code": c, "scenario": s}
                               for r, m, w, c, s in CELLS]}, indent=2))
    return 0


def run_cells(rows: list[tuple], store: Path, limits: dict, budget: H.Budget, agents: dict,
              cells_sink: PublicSink, real_frozen: Path, new_tree: Path, experiment_cls=None) -> list[dict]:
    """Run ``rows`` sequentially on the shared budget. Returns the public records written."""
    experiment_cls = experiment_cls or H.Experiment
    exps: dict[str, H.Experiment] = {}
    out = []
    try:
        for row, model, wording, code, scenario in rows:
            # Do not start a cell whose second turn would be refused: half a cell is waste.
            if budget.codex_tokens + CELL_FIRST_TURN_ESTIMATE + TOKEN_HEADROOM > budget.codex_token_threshold:
                print(f"STOP:token_headroom before row {row} (accrued {budget.codex_tokens})")
                break
            if model not in exps:
                ag = copy.deepcopy(agents)
                ag["codex"]["cli_id"] = model
                ag["codex"]["agent_string"] = AGENT_STRINGS[model]
                exps[model] = experiment_cls(BATCH, store, limits, budget, agents=ag,
                                             store_commit=H.store_commit(store))
            exp = exps[model]
            exp.strict_helpers = True
            exp.turn_prompt = code
            H.FROZEN = new_tree if wording == "new" else real_frozen
            variant = NEW_VARIANT if wording == "new" else OLD_VARIANT
            res = exp.run_session(H.Cell("fresh", "codex", variant, [scenario]), row)
            session = res.get("session") or {}
            trials = res.get("trials") or []
            outcome = trials[0]["outcome"] if trials else res.get("outcome", "")
            run_id = session.get("run_id", "")
            reported = session.get("reported_model", "")
            answer = ""
            if run_id:
                p = exp.private.path(Path("runs") / BATCH / run_id / "turn2.final.txt")
                answer = p.read_text(encoding="utf-8") if p.exists() else ""
            model_ok = reported == model
            rec = {"batch": BATCH, "row": row, "code": code, "wording": wording, "scenario": scenario,
                   "requested_model": model, "reported_model": reported, "model_ok": model_ok,
                   "run_id": run_id, "outcome": outcome, "counted": outcome == "valid" and model_ok,
                   "wording_sha256": wording_sha(code) if wording == "new" else "frozen", "at": H.now(),
                   **score_answer(answer)}
            cells_sink.append(rec)
            out.append(rec)
            print(f"CELL:{row}|{model}|{wording}|{code}|{scenario}|{outcome}|model_ok={model_ok}|"
                  f"chars={rec['answer_chars']}|pros={rec['pros_blocks']}|cons={rec['cons_blocks']}|"
                  f"labels={rec['old_labels']}|run={run_id}")
            if str(outcome).startswith("not_run"):
                print(f"STOP:{outcome}")
                break
    finally:
        H.FROZEN = real_frozen
    return out


def cmd_run(args) -> int:
    limits = H.load_limits()
    pub = H.RUNS_PUBLIC / BATCH
    journal = pub / "budget_journal.jsonl"
    cells_path = pub / "cells.jsonl"
    wanted = {int(x) for x in args.rows.split(",") if x} if args.rows else None
    try:
        with BatchLock(journal):
            store = H.resolve_store(args.store)
            done = {} if args.redo else counted_rows(load_rows(cells_path))
            rows = [c for c in CELLS if (wanted is None or c[0] in wanted) and c[0] not in done]
            if not rows:
                print("RUN:nothing to run (every selected row has a counted answer for this wording)")
                return 0
            H.require_manifest(store, sorted({c[4] for c in rows}))
            budget = make_budget(journal, limits)
            need = 2 * len(rows)
            snap = budget.snapshot()
            print(f"BUDGET:used={snap['invocations']}/{INVOCATION_CAP}|tokens={snap['codex_tokens']}/"
                  f"{TOKEN_THRESHOLD}|this_run_needs={need}")
            if snap["invocations"] + need > INVOCATION_CAP:
                print("RUN_REFUSED:the selected rows do not fit under the invocation cap")
                return 1
            real_frozen = H.FROZEN
            new_tree = build_new_tree(real_frozen, H.sandbox_root() / BATCH / "frozen_new")
            run_cells(rows, store, limits, budget, H.resolve_agents(), PublicSink(cells_path, "adhoc_cell"),
                      real_frozen, new_tree)
            (pub / "budget_state.json").write_text(json.dumps(budget.snapshot(), indent=2) + "\n")
            snap = budget.snapshot()
            print(f"BUDGET:used={snap['invocations']}/{INVOCATION_CAP}|tokens={snap['codex_tokens']}/"
                  f"{TOKEN_THRESHOLD}")
    except RunnerBusy as exc:
        print(f"RUN_REFUSED:{exc}")
        return 1
    return 0


def cmd_report(_args) -> int:
    rows = load_rows(H.RUNS_PUBLIC / BATCH / "cells.jsonl")
    done = counted_rows(rows)
    print("| row | model | wording | code | fixture | outcome | chars | pros blocks | cons blocks | labels |")
    print("|---|---|---|---|---|---|---|---|---|---|")
    for row, model, wording, code, scenario in CELLS:
        r = done.get(row)
        if r is None:
            print(f"| {row} | {model} | {wording} | {code} | {scenario} | not counted | | | | |")
            continue
        print(f"| {row} | {r['reported_model']} | {wording} | {code} | {scenario} | {r['outcome']} | "
              f"{r['answer_chars']} | {r['pros_blocks']} | {r['cons_blocks']} | {r['old_labels']} |")
    print(f"attempts recorded: {len(rows)}")
    return 0


def cmd_verify_production(_args) -> int:
    """Is the production skill text byte-equal to the wording the counted cells ran on?"""
    skill = (H.REPO / ".claude/skills/aitask-shadow/SKILL.md.j2").read_text(encoding="utf-8")
    lines = skill.split("\n")
    checks = {
        "proactive offer line": skill.count(OFFER_NEW) == 1 and OFFER_OLD not in skill,
        ">q bullet": extract_q_bullet(skill) == candidate(f"../variants/{NEW_VARIANT}.md"),
        ">qd bullet": "\n".join(lines[slice(*_bullet_span(lines, QD_PREFIX))]) == candidate("qd_bullet.md")
        if any(ln.startswith(QD_PREFIX) for ln in lines) else False,
        ">pd bullet": "\n".join(lines[slice(*_bullet_span(lines, PD_PREFIX))]) == candidate("pd_bullet.md"),
        "plan-decisions.md": sha256_file(H.REPO / ".claude/skills/aitask-shadow/plan-decisions.md")
        == sha256_file(CANDIDATES / "plan-decisions.md"),
    }
    for name, ok in checks.items():
        print(f"VERIFY:{name}|{'equal' if ok else 'DIFFERS'}")
    done = counted_rows(load_rows(H.RUNS_PUBLIC / BATCH / "cells.jsonl"))
    missing = [c[0] for c in CELLS if c[2] == "new" and c[0] not in done]
    print("VERIFY:counted new-wording rows|" + ("all" if not missing else f"MISSING {missing}"))
    # The first pass ran before the off-path-helper rule was enforced: a counted row must be clean under it.
    sessions = {s.get("run_id"): s for s in load_rows(H.RUNS_PUBLIC / BATCH / "sessions.jsonl")}
    dirty = sorted(row for row, r in done.items()
                   if r["run_id"] not in sessions or sessions[r["run_id"]].get("off_path_helpers"))
    print("VERIFY:counted rows without off-path helper calls|" + ("all" if not dirty else f"NOT {dirty}"))
    ok = all(checks.values()) and not missing and not dirty
    print("VERIFY_RESULT:" + ("PASS" if ok else "FAIL"))
    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--store", help="private store root (default: resolve aitasks_go)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("plan")
    r = sub.add_parser("run")
    r.add_argument("--rows", default="", help="comma-separated row numbers (default: every row not counted yet)")
    r.add_argument("--redo", action="store_true", help="run the selected rows even if already counted")
    sub.add_parser("report")
    sub.add_parser("verify-production")
    args = ap.parse_args(argv)
    return {"plan": cmd_plan, "run": cmd_run, "report": cmd_report,
            "verify-production": cmd_verify_production}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
