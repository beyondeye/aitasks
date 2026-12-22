#!/usr/bin/env python3
"""Gate orchestrator engine for the aitasks gate framework (t635_11, Phase 4).

The headless, stateless, re-entrant engine that *runs* a task's declared gates.
It reads the task file + ``aitasks/metadata/gates.yaml`` registry, derives the
current per-gate state from the ledger, computes which gates are unlocked, runs
the unlocked machine-gate verifiers (in parallel, within their retry budgets),
observes human gates without ever self-signalling, and stops — all derived from
the ledger, with no frontmatter writes.

This module is **Layer 1**: a pure, unit-testable engine wrapped by
``aitask_run_gates.sh`` (which ``ait gates run`` / ``ait gates unlocked`` and the
autonomous lane call). The ``aitask-run-gates`` skill is the conversational
**Layer 2** front; both call this same engine — neither forks the decision logic.

Design notes:
  * **Verifiers are resolvable COMMANDS** invoked as
    ``<verifier> <task-id> <attempt> <run-id>`` with exit codes
    ``0=pass 1=fail 2=skip 3=error`` (and ``4=pending`` for HUMAN gates only).
  * **Exit code is authoritative.** A verifier may append its own terminal
    block (rich body fields), but its status MUST match its exit code; on
    mismatch the engine appends an ``error`` malformed-correction (last-wins).
  * **Appends go through ``aitask_gate.sh``** so the per-task lock + atomic
    write are reused; the engine never writes the task file directly.
  * **Human-gate signatures are re-validated on every observation** (t1409),
    including after a ``pass`` is already recorded: a witness signed against a
    different code state is demoted in ``_read_state`` and re-pends. Otherwise a
    recorded pass would freeze the code-binding and code changed after sign-off
    could archive unreviewed.
  * **Stopping heuristic** keys off the *code* change surface (HEAD + staged +
    unstaged + untracked, excluding the task/plan data dirs), recorded as
    ``note=stuckhash:`` on the engine-authored ``running`` block — NOT the task
    file (whose gate-run appends would always change its hash).

Stdlib only (mirrors ``gate_ledger.py``).

CLI:
    gate_orchestrator.py run      <task-file> [--task-id ID]
                                  [--gate NAME | --dry-run | --fresh-attempt]
                                  [--max-parallel N] [--registry F]
    gate_orchestrator.py unlocked <task-file> [--registry F]
    gate_orchestrator.py check-args <run|unlocked> <task-file> [options]
                                  validate only: exit 0, or 2 with the usage error

    Arguments are parsed strictly: an unknown option, an option missing its
    value (or followed by another option), a repeated option, a second
    positional, and any pair of --gate / --dry-run / --fresh-attempt exit 2
    before anything is read or written.

    --fresh-attempt runs each machine gate at most once (ignoring cached
    passes, retry budgets and the stuck heuristic), never runs human or
    procedure gates, and ends with one line:
      ATTEMPT:<id>|set=<empty|nonmachine|machine>|verdict=<none|pass|fail|error|pending>
             |ran=<g,...>|not_run=<g:cause,...>|kept=<g,...>
    Exit 0 for any verdict, 1 when the task file cannot be read.
"""
from __future__ import annotations

import os
import re
import secrets
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gate_ledger as gl  # noqa: E402

SCRIPTS_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GATE_SH = os.path.join(SCRIPTS_DIR, "aitask_gate.sh")
DEFAULT_REGISTRY = os.path.join("aitasks", "metadata", "gates.yaml")

SATISFIED = gl.SATISFIED_STATUSES  # {"pass", "skip"}
_STUCKHASH_RE = re.compile(r"stuckhash:(\S+)")

# --- code change surface + signal witness (re-exported from gate_ledger) ---
#
# These moved into ``gate_ledger`` (t1409) so the read-side archival guard can
# run the SAME freshness classification the engine does, instead of a second
# copy free to drift. They are re-exported under their original names because
# both this module's ``code-digest`` CLI verb and its importers/tests use them.
code_digest = gl.code_digest
_read_witness_digest = gl.read_witness_digest
_task_id_from_file = gl.task_id_from_file


# --- pure decision logic (unit-testable, no subprocess) -------------------

def _runs_by_gate(runs: list) -> dict[str, list]:
    out: dict[str, list] = {}
    for r in runs:
        out.setdefault(r.name, []).append(r)
    return out


def _attempts_used(runs_for_gate: list) -> int:
    """Attempts consumed = terminal fail/error runs (pass/skip satisfy; running/pending don't count).

    BUDGET consumption only. The ledger's attempt ORDINAL is
    ``gate_ledger.next_attempt`` — a different question, which counts every
    terminal run. They coincide on every path that re-dispatches a gate; see that
    function's docstring for where and why they are allowed to diverge (t1262).
    """
    return sum(1 for r in runs_for_gate if r.status in ("fail", "error"))


def _dag_mode(declared: list[str], registry: dict) -> bool:
    """True once ANY declared gate carries an explicit ``unlocks`` (incl. ``[]``).

    The unlock DAG is GLOBAL (framework §Data model): with no explicit ``unlocks``
    anywhere, the order is purely LINEAR (each gate unlocks the next). The moment
    one gate declares ``unlocks``, the registry drives the DAG — gates *without*
    an explicit ``unlocks`` become TERMINAL (they unlock nothing), so a declared
    parallel fan-out is real and not re-chained by an implicit linear edge.
    """
    return any(registry.get(g, {}).get("unlocks") is not None for g in declared)


def successors(gate: str, declared: list[str], registry: dict,
               dag_mode: bool | None = None) -> list[str]:
    """Gates ``gate`` unlocks. An explicit ``unlocks`` (incl. ``[]``) is used
    verbatim. ABSENT (None): the LINEAR next gate when no gate declares unlocks,
    else TERMINAL (the global DAG-mode rule — t635_11, concern 1)."""
    if dag_mode is None:
        dag_mode = _dag_mode(declared, registry)
    u = registry.get(gate, {}).get("unlocks")
    if u is not None:
        return list(u)
    if dag_mode:
        return []
    idx = declared.index(gate) if gate in declared else -1
    return [declared[idx + 1]] if 0 <= idx < len(declared) - 1 else []


def predecessors_map(declared: list[str], registry: dict) -> dict[str, list[str]]:
    dag_mode = _dag_mode(declared, registry)
    preds: dict[str, list[str]] = {g: [] for g in declared}
    for p in declared:
        for s in successors(p, declared, registry, dag_mode):
            if s in preds:
                preds[s].append(p)
    return preds


def _status_of(state: dict, gate: str):
    run = state.get(gate)
    return run.status if run else None


def _satisfied(state: dict, gate: str) -> bool:
    return _status_of(state, gate) in SATISFIED


def is_stuck(runs_for_gate: list, current_digest: str | None) -> bool:
    """Stopping heuristic: ≥2 trailing FAILED runs ran on the CURRENT code.

    Reads the engine-authored ``running`` block's ``note=stuckhash:`` (the code
    digest at dispatch time) for each run id that ended in ``fail``. The gate is
    stuck iff the most recent contiguous run of fails — counting back from the
    latest — has ≥2 whose dispatch digest equals ``current_digest`` (no code
    change since ⇒ deterministic failure ⇒ don't burn the rest of the budget). A
    real code fix flips ``current_digest``, so the old fails no longer match and
    the gate is eligible again. Returns False when the digest is unavailable
    (git absent) — the plain retry budget then governs."""
    if not current_digest:
        return False
    order: list[str] = []
    by_run: dict[str, dict] = {}
    for r in runs_for_gate:
        rid = r.run_id
        if rid not in by_run:
            by_run[rid] = {"terminal": None, "digest": None}
            order.append(rid)
        if r.status == "running":
            m = _STUCKHASH_RE.search(r.body_fields.get("note", ""))
            if m:
                by_run[rid]["digest"] = m.group(1)
        else:
            by_run[rid]["terminal"] = r.status
    count = 0
    for rid in reversed(order):
        term = by_run[rid]["terminal"]
        if term is None:
            continue  # still 'running' (pre-reconcile) — skip
        if term != "fail":
            break
        if by_run[rid]["digest"] == current_digest:
            count += 1
        else:
            break  # a fail on different code — chain of same-code fails ends
    return count >= 2


def compute_unlocked(declared: list[str], registry: dict, state: dict,
                     runs_by_gate: dict) -> list[str]:
    """The DAG rule, per-gate: g is unlocked iff every predecessor is satisfied
    (pass/skip), g itself is not satisfied, and its retry budget is not spent."""
    preds = predecessors_map(declared, registry)
    unlocked: list[str] = []
    for g in declared:
        if _satisfied(state, g):
            continue
        if not all(_satisfied(state, p) for p in preds[g]):
            continue
        mr = registry.get(g, {}).get("max_retries", 0) or 0
        if _attempts_used(runs_by_gate.get(g, [])) >= mr + 1:
            continue
        unlocked.append(g)
    return unlocked


# Reported for a procedure-backed gate (`kind: procedure`) on BOTH the normal and
# the forced (`--gate`) path: its verifier names a skill the attended agent runs,
# so the headless engine defers it and appends nothing.
PROCEDURE_NEEDS_AGENT = ("needs agent (procedure-backed gate — run via task-workflow / "
                         "aitask-resume)")


def blocked_reason(g: str, declared: list[str], registry: dict, state: dict,
                   runs_by_gate: dict, digest: str | None = None) -> str:
    preds = predecessors_map(declared, registry)
    unmet = [p for p in preds[g] if not _satisfied(state, p)]
    if unmet:
        return "blocked: upstream " + ", ".join(unmet) + " not satisfied"
    if is_stuck(runs_by_gate.get(g, []), digest):
        return "blocked: exhausted (stopping heuristic — no code change since last failure)"
    mr = registry.get(g, {}).get("max_retries", 0) or 0
    if _attempts_used(runs_by_gate.get(g, [])) >= mr + 1:
        return "blocked: exhausted (retry budget spent)"
    if registry.get(g, {}).get("type") == "human":
        return "blocked: pending human signal"
    if registry.get(g, {}).get("kind") == "procedure":
        return PROCEDURE_NEEDS_AGENT
    # Shared with the pick-time warning in `aitask_gate.sh materialize-active`
    # (t635_34) so the two can never drift. Behaviour-identical to the former
    # inline `not registry.get(g, {}).get("verifier")`: the human and procedure
    # arms above have already returned, so for a machine command gate the
    # predicate reduces to exactly "no registry entry, or no verifier".
    if gl.unverifiable_reason(g, registry):
        return "blocked: no verifier configured (deferred)"
    return "blocked"


def map_exit(code: int, gate_type: str) -> str:
    """Map a verifier exit code to a status. Exit 4 (pending) is HUMAN-only —
    a machine verifier returning 4 is malfunctioning → error (concern 4)."""
    if code == 0:
        return "pass"
    if code == 1:
        return "fail"
    if code == 2:
        return "skip"
    if code == 4:
        return "pending" if gate_type == "human" else "error"
    return "error"


# --- fresh attempt: pure classification + verdict -------------------------
#
# `run --fresh-attempt` runs every machine gate once, ignoring cached passes,
# retry budgets and the stuck heuristic, and binds the result to one
# `ATTEMPT:` line. The helpers below are pure so the contract is testable
# without a ledger.

#: Verdict ranking, worst wins: error > fail > pending > pass.
FRESH_RANK = {"pass": 0, "pending": 1, "fail": 2, "error": 3}
#: An unmet run-set predecessor's outcome → the dependent's not_run cause.
CAUSE_OF = {"fail": "upstream_failed", "error": "upstream_error",
            "pending": "upstream_pending"}
_CAUSE_RANK = {c: FRESH_RANK[o] for o, c in CAUSE_OF.items()}


def classify_gates(active: list[str], registry: dict) -> tuple[list[str], list[str], list[str]]:
    """Split the active set into ``(run_set, ledger_read, unclassifiable)``.

    * run set — registered ``type: machine``, not ``kind: procedure`` (an empty
      or unresolvable verifier still belongs here and records ``error``);
    * ledger-read — ``type: human``, or a ``kind: procedure`` machine gate;
      never dispatched, never written;
    * unclassifiable — no registry entry, or a ``type`` that is neither
      ``machine`` nor ``human``. Never dispatched and never written, so a
      missing registry entry cannot overwrite an earlier approval; it forces
      ``verdict=error`` instead.
    """
    run_set, ledger_read, unclassifiable = [], [], []
    for g in active:
        meta = registry.get(g)
        gtype = (meta or {}).get("type")
        if meta is None or gtype not in ("machine", "human"):
            unclassifiable.append(g)
        elif gtype == "human" or meta.get("kind") == "procedure":
            ledger_read.append(g)
        else:
            run_set.append(g)
    return run_set, ledger_read, unclassifiable


def classify_set(active: list[str], registry: dict) -> str:
    """``empty`` | ``nonmachine`` (every gate ledger-read) | ``machine``."""
    if not active:
        return "empty"
    run_set, _ledger, unclassifiable = classify_gates(active, registry)
    return _set_kind(active, run_set, unclassifiable)


def _set_kind(active: list[str], run_set: list[str], unclassifiable: list[str]) -> str:
    if not active:
        return "empty"
    return "machine" if (run_set or unclassifiable) else "nonmachine"


def topo_waves(active: list[str], registry: dict,
               preds: dict | None = None) -> tuple[list[list[str]], list[str]]:
    """Kahn's waves over the unlock DAG, declared order inside each wave.

    Returns ``(waves, cyclic)``: gates that never reach in-degree 0 sit on (or
    behind) a cycle and are returned separately, in declared order. ``preds``
    is ``predecessors_map(active, registry)`` when the caller already has it.
    """
    if preds is None:
        preds = predecessors_map(active, registry)
    remaining = {g: set(preds[g]) for g in active}
    done: set[str] = set()
    waves: list[list[str]] = []
    while True:
        wave = [g for g in active if g not in done and not (remaining[g] - done)]
        if not wave:
            break
        waves.append(wave)
        done.update(wave)
    cyclic = [g for g in active if g not in done]
    return waves, cyclic


def worst_cause(causes: list[str]) -> str:
    """The most severe not_run cause of several unmet predecessors."""
    return max(causes, key=lambda c: _CAUSE_RANK[c])


def combine_verdict(outcomes: dict[str, str], write_errors=(), unclassified=()) -> str:
    """Rank each outcome (``pass``/``skip``/``fail``/``error``/``not_run:<cause>``)
    and return the worst. A write the attempt could not confirm, or a gate it
    could not classify, forces ``error``: the ledger or the set no longer
    matches what the line says, so the evidence cannot be trusted."""
    if write_errors or unclassified:
        return "error"
    rank = 0
    for o in outcomes.values():
        if o.startswith("not_run:"):
            r = _CAUSE_RANK[o.split(":", 1)[1]]
        else:
            r = FRESH_RANK["pass" if o == "skip" else o]
        rank = max(rank, r)
    return next(v for v, r in FRESH_RANK.items() if r == rank)


def format_attempt_line(attempt_id: str, set_kind: str, verdict: str,
                        ran: list[str], not_run: list[tuple[str, str]],
                        kept: list[str]) -> str:
    """The single, last line of a fresh attempt (t2510_3 binds these fields)."""
    return (f"ATTEMPT:{attempt_id}|set={set_kind}|verdict={verdict}"
            f"|ran={','.join(ran)}"
            f"|not_run={','.join(f'{g}:{c}' for g, c in not_run)}"
            f"|kept={','.join(kept)}")


# --- verifier resolution + execution --------------------------------------

def resolve_verifier(verifier: str) -> list[str] | None:
    """Resolve a registry ``verifier:`` value to a runnable command (concern: one
    place owns resolution). A path / existing file runs directly; a bare
    ``aitask-gate-<x>`` → ``.aitask-scripts/aitask_gate_<x>.sh``; anything else is
    treated as a PATH command. Empty → ``None`` (no auto-run)."""
    if not verifier:
        return None
    if "/" in verifier or os.path.isfile(verifier):
        return [verifier]
    m = re.match(r"^aitask-gate-(.+)$", verifier)
    if m:
        return [os.path.join(SCRIPTS_DIR, "aitask_gate_" + m.group(1).replace("-", "_") + ".sh")]
    return [verifier]


def _gate_append(task_id: str, gate: str, status: str, *, only_if_running: str | None = None,
                 **fields) -> None:
    """Append a gate-run block via aitask_gate.sh (reuses its per-task lock)."""
    cmd = [GATE_SH, "append"]
    if only_if_running:
        cmd += ["--only-if-running", only_if_running]
    cmd += [task_id, gate, status]
    for k, v in fields.items():
        if v is not None and v != "":
            cmd.append(f"{k}={v}")
    subprocess.run(cmd, capture_output=True, text=True)


def _spawn_verifier(vcmd: list[str], task_id: str, attempt: int, run_id: str,
                    timeout) -> int:
    """Run the verifier subprocess; return an exit code (3=error on failure to
    launch, error-mapped on timeout — the subprocess is killed before reconcile)."""
    try:
        # The exit code is the verifier's whole answer. Its output is captured
        # as bytes and never decoded, so non-UTF-8 output cannot fail the run.
        r = subprocess.run([*vcmd, task_id, str(attempt), run_id],
                           capture_output=True, timeout=timeout)
        return r.returncode
    except subprocess.TimeoutExpired:
        return 3  # killed; treated as error
    except (OSError, subprocess.SubprocessError):
        return 3


def _current_run_status(file: str, run_id: str, gate: str | None = None):
    """Derive the latest status recorded for ``run_id`` (or None).

    With ``gate`` only that gate's blocks count: a run id belongs to one gate,
    and a block another gate wrote under the same id must not read as this
    gate's result. ``gate=None`` is the plain run's run-id-only read.
    """
    last = None
    with open(file, encoding="utf-8") as fh:
        for r in gl.parse_gate_run_blocks(fh.read()):
            if r.run_id == run_id and (gate is None or r.name == gate):
                last = r.status
    return last


def _foreign_run_gates(file: str, run_id: str, gate: str) -> list[str]:
    """Other gates that wrote a block under ``run_id`` (first-seen order)."""
    out: list[str] = []
    with open(file, encoding="utf-8") as fh:
        for r in gl.parse_gate_run_blocks(fh.read()):
            if r.run_id == run_id and r.name != gate and r.name not in out:
                out.append(r.name)
    return out


def _fresh_append(task_id: str, gate: str, status: str, **kw) -> bool:
    """A fresh attempt's append: False when ``aitask_gate.sh`` cannot be
    launched (missing, not executable). Every fresh-attempt write goes through
    here and is judged by its read-back, so a helper that never started reads
    as a write that did not land, like one that started and failed. The plain
    run keeps calling :func:`_gate_append` directly."""
    try:
        _gate_append(task_id, gate, status, **kw)
    except OSError:
        return False
    return True


def _append_confirmed(task_id: str, file: str, gate: str, status: str,
                      run_id: str, **fields) -> bool:
    """Append under an explicit run id, then prove it landed by reading it back.

    ``aitask_gate.sh append`` can exit 0 without writing (the
    ``--only-if-running`` guard), so the exit status is not evidence; the
    gate-filtered read-back is.
    """
    if not _fresh_append(task_id, gate, status, run=run_id, **fields):
        return False
    try:
        return _current_run_status(file, run_id, gate) == status
    except (OSError, UnicodeDecodeError):
        return False


def reconcile_terminal(task_id: str, file: str, gate: str, run_id: str,
                       exit_status: str, attempt: int, reports: list,
                       run_tag: str | None = None) -> str:
    """Make the ledger's terminal status agree with the exit code (concerns 4,6,B).

    The exit code is authoritative. Three cases:
      * run still ``running`` (verifier appended nothing) → append the engine's
        terminal block (atomic, only-if-running).
      * a terminal block exists AND matches ``exit_status`` → no-op.
      * a terminal block exists but DISAGREES → the verifier self-reported a
        status contradicting its exit code: append a fresh-run_id ``error``
        malformed-correction (last-marker-wins overrides) and report it.

    Returns the status this dispatch leaves the gate at. Without ``run_tag``
    (plain run, ``--gate``) the body is the historical one and callers ignore
    the value. With it (a fresh attempt) see :func:`_reconcile_fresh`.
    """
    if run_tag is not None:
        return _reconcile_fresh(task_id, file, gate, run_id, exit_status,
                                attempt, reports, run_tag)
    cur = _current_run_status(file, run_id)
    if cur is None or cur == "running":
        _gate_append(task_id, gate, exit_status, only_if_running=run_id,
                     run=run_id, attempt=str(attempt), type="machine")
        return exit_status
    if cur == exit_status:
        return exit_status
    note = (f"malformed: verifier reported {cur} but exit code mapped to "
            f"{exit_status}; treated as error")
    _gate_append(task_id, gate, "error", attempt=str(attempt), type="machine", note=note)
    reports.append(f"  ⚠ {gate}: {note}")
    return "error"


def _reconcile_fresh(task_id: str, file: str, gate: str, run_id: str,
                     exit_status: str, attempt: int, reports: list,
                     run_tag: str) -> str:
    """Fresh-attempt reconciliation: every check runs before the one return.

    Reads are gate-filtered. It writes at most one closing terminal (under the
    run's OWN id, which is what closes the run for ``gl.live_run``) and at most
    one correction (under its own ``-mc-<run_tag>`` id, which records the
    gate's ``error`` without touching the original run).
    """
    att = str(attempt)
    own = _current_run_status(file, run_id, gate)
    result = None
    correct_note = None
    closed_with_error = False
    if own is None or own == "running":
        _fresh_append(task_id, gate, exit_status, only_if_running=run_id,
                      run=run_id, attempt=att, type="machine")
        own = _current_run_status(file, run_id, gate)
        if own is None or own == "running":
            # The guard ignores the gate name, so a block another gate wrote
            # under this id turns it into a no-op and leaves our run open.
            closed = _append_confirmed(
                task_id, file, gate, "error", run_id, attempt=att, type="machine",
                note=f"fresh-attempt:{run_tag} terminal not recorded by guarded append")
            reports.append(f"  ⚠ {gate}: terminal status could not be recorded"
                           + ("" if closed else " (closing write failed)"))
            result = "error"
            closed_with_error = True
    if not closed_with_error and own != exit_status:
        correct_note = (f"malformed: verifier reported {own} but exit code mapped "
                        f"to {exit_status}; treated as error")
    foreign = _foreign_run_gates(file, run_id, gate)
    if foreign:
        reports.append(f"  ⚠ {gate}: run id {run_id} also written by "
                       f"{', '.join(foreign)} — conflicting ownership")
        if not closed_with_error and correct_note is None:
            correct_note = (f"conflicting ownership: run id also written by "
                            f"{', '.join(foreign)}; treated as error")
    if correct_note is not None:
        mc_id = f"{gl.iso_now()}-{gate}-a{attempt}-mc-{run_tag}"
        ok = _append_confirmed(task_id, file, gate, "error", mc_id, attempt=att,
                               type="machine", note=correct_note)
        reports.append(f"  ⚠ {gate}: {correct_note}"
                       + ("" if ok else " (correction could not be written)"))
        result = "error"
    return result or exit_status


# --- the engine -----------------------------------------------------------

class Engine:
    def __init__(self, task_file: str, task_id: str, registry_file: str,
                 max_parallel: int, reports: list):
        self.file = task_file
        self.task_id = task_id
        self.registry = gl.read_registry(registry_file)
        self.max_parallel = max(1, min(max_parallel, os.cpu_count() or 1))
        self.reports = reports
        self.digest = code_digest()

    def _read_state(self):
        with open(self.file, encoding="utf-8") as fh:
            text = fh.read()
        # Enforced active set (t635_33): a profile-filtered gate is never
        # scheduled/recorded; falls back to raw `gates:` when no valid tuple.
        active = gl.read_active_gates_from_text(text)
        runs = gl.parse_gate_run_blocks(text)
        state = {}
        for r in runs:
            state[r.name] = r
        # A recorded pass must NOT freeze the code-binding (t1409). A human gate
        # whose signal witness was signed against a DIFFERENT code state is
        # dropped from the derived view here, at the ONE place state is read, so
        # every consumer — the all-satisfied short-circuit in `run()`,
        # `compute_unlocked`, `blocked_reason`, `_handle_human` and `_force_one`
        # — sees it as unsatisfied without any of them special-casing it. The
        # re-pend itself is then done by `_handle_human`'s existing `stale`
        # branch, so there is no second append site. `runs_by_gate` is left
        # intact: retry budgets and the stopping heuristic are unaffected.
        # The demotion is `gl.demote_stale_signed` (t1416) rather than an inline
        # loop, so this enforcing path and the read-side surfaces share ONE
        # implementation instead of agreeing copies.
        state, _stale = gl.demote_stale_signed(active, self.registry, state,
                                               self.task_id, self.digest)
        return active, state, _runs_by_gate(runs)

    def _run_machine_gate(self, gate: str, runs_by_gate: dict,
                          run_tag: str | None = None,
                          attempt_id: str | None = None) -> str:
        """Dispatch one machine gate; return the status it is left at.

        ``run_tag`` (a fresh attempt's ``fa-<hex>``) suffixes the run id, makes
        the ``running`` marker a confirmed write and routes reconciliation
        through the fresh branch. Without it the behaviour is the plain run's.
        """
        meta = self.registry.get(gate, {})
        # Budget slot k of max_retries+1, deliberately NOT gl.next_attempt (the
        # ledger ordinal) — line 359 reports this number alongside the budget, so
        # it must stay the budget's own count. See gl.next_attempt (t1262).
        attempt = _attempts_used(runs_by_gate.get(gate, [])) + 1
        run_id = f"{gl.iso_now()}-{gate}-a{attempt}" + (f"-{run_tag}" if run_tag else "")
        note = f"stuckhash:{self.digest}" if self.digest else None
        if attempt_id:
            note = f"{note} fresh-attempt:{attempt_id}" if note else f"fresh-attempt:{attempt_id}"
        fields = dict(attempt=str(attempt), type="machine",
                      verifier=meta.get("verifier", ""), note=note)
        if run_tag:
            if not _append_confirmed(self.task_id, self.file, gate, "running",
                                     run_id, **fields):
                self.reports.append(f"  ⚠ {gate}: running marker could not be "
                                    "recorded — verifier not started")
                self.reports.append(f"  {gate}: error (attempt {attempt})")
                return "error"
        else:
            _gate_append(self.task_id, gate, "running", run=run_id, **fields)
        vcmd = resolve_verifier(meta.get("verifier", ""))
        if vcmd is None:
            # Unreachable from the plain run and `--gate` (both filter on a
            # non-empty verifier first); a fresh attempt runs every known
            # machine gate, so close the run with an explicit error.
            reason = gl.unverifiable_reason(gate, self.registry) or "empty verifier"
            closed = _append_confirmed(self.task_id, self.file, gate, "error", run_id,
                                       attempt=str(attempt), type="machine",
                                       note=f"no runnable verifier ({reason})")
            self.reports.append(f"  {gate}: error (attempt {attempt}) — "
                                f"no runnable verifier ({reason})"
                                + ("" if closed else " (closing write failed)"))
            return "error"
        code = _spawn_verifier(vcmd, self.task_id, attempt, run_id,
                               meta.get("timeout_seconds"))
        status = map_exit(code, meta.get("type", "machine"))
        result = reconcile_terminal(self.task_id, self.file, gate, run_id, status,
                                    attempt, self.reports, run_tag=run_tag)
        # The plain report line keeps the exit-mapped status, as it always has.
        self.reports.append(f"  {gate}: {result if run_tag else status} (attempt {attempt})")
        return result

    def _signal_state(self, gate: str) -> tuple[str, str | None]:
        """Classify this gate's signal witness — see :func:`gate_ledger.witness_state`,
        which owns the ``absent`` / ``fresh`` / ``stale`` / ``unstamped`` rule for
        both this engine and the read-side archival guard."""
        return gl.witness_state(gate, self.registry, self.task_id, self.digest)

    def _handle_human(self, gate: str, state: dict) -> bool:
        """Read-side only: pass if a CURRENT signal is present, else pending.
        NEVER self-signals. A witness code-bound to a different state (``stale``)
        is not honored — it re-pends with a note so the human re-signs (t635_15)."""
        kind, recorded = self._signal_state(gate)
        if kind in ("fresh", "unstamped"):
            note = f"signed_digest:{recorded}" if recorded else None
            _gate_append(self.task_id, gate, "pass", type="human", note=note)
            self.reports.append(f"  {gate}: pass (human signal observed)")
            return True
        cur = state.get(gate)
        if kind == "stale":
            note = (f"stale signature: signed against {recorded}, code now "
                    f"{self.digest} — re-sign with 'ait gate pass'")
            if cur is None or cur.status != "pending":
                _gate_append(self.task_id, gate, "pending", type="human", note=note)
                self.reports.append(f"  {gate}: pending — {note}")
                return True
            self.reports.append(f"  {gate}: pending — {note}")
            return False
        # absent
        if cur is None or cur.status != "pending":
            _gate_append(self.task_id, gate, "pending", type="human")
            self.reports.append(f"  {gate}: pending — awaiting human signal")
            return True
        return False

    def _record_not_run(self, gate: str, cause: str, attempt_id: str,
                        run_tag: str) -> bool:
        """Append the not-run ``pending`` block, so a stale pass from an earlier
        attempt stops satisfying ``archive-ready``. Returns whether it landed."""
        nr_id = f"{gl.iso_now()}-{gate}-nr-{run_tag}"
        self.reports.append(f"  {gate}: not run ({cause})")
        return _append_confirmed(self.task_id, self.file, gate, "pending", nr_id,
                                 type="machine",
                                 note=f"fresh-attempt:{attempt_id} not_run:{cause}")

    def fresh_attempt(self) -> int:
        """``run --fresh-attempt``: every machine gate exactly once, one verdict.

        Ignores the ledger status, ``max_retries`` and the stuck heuristic; never
        runs human or procedure gates and never falls back into normal dispatch.
        The last report line is the ``ATTEMPT:`` line. Returns 0 for any
        verdict and 1 when the task file cannot be read (no ``ATTEMPT:`` line).
        """
        tok = secrets.token_hex(6)
        attempt_id = f"{gl.iso_now()}-fa-{tok}"
        run_tag = f"fa-{tok}"
        try:
            active, state, runs_by_gate = self._read_state()
        except (OSError, UnicodeDecodeError) as exc:
            sys.stderr.write(f"fresh-attempt: cannot read {self.file}: {exc}\n")
            return 1
        # A gate listed twice is one gate: one dispatch, one run id, and no
        # self-dependency in linear mode.
        active = list(dict.fromkeys(active))
        run_set, ledger_read, unclassifiable = classify_gates(active, self.registry)
        set_kind = _set_kind(active, run_set, unclassifiable)
        kept = [g for g in ledger_read if _satisfied(state, g)]
        if set_kind == "empty":
            self.reports.append("No gates declared; nothing to do.")
            self.reports.append(format_attempt_line(attempt_id, "empty", "none", [], [], []))
            return 0
        if set_kind == "nonmachine":
            self.reports.append(format_attempt_line(attempt_id, "nonmachine", "pass",
                                                    [], [], kept))
            return 0

        for g in unclassifiable:
            self.reports.append(f"  ⚠ {g}: no usable registry entry — not classified; "
                                "ledger left untouched")
        preds = predecessors_map(active, self.registry)
        waves, cyclic = topo_waves(active, self.registry, preds)
        outcome: dict[str, str] = {}
        ran: list[str] = []
        not_run: list[tuple[str, str]] = []
        write_errors: list[str] = []

        def unmet_cause(g: str) -> str | None:
            causes = []
            for p in preds[g]:
                if p in unclassifiable:
                    causes.append("upstream_error")
                elif p in ledger_read:
                    if not _satisfied(state, p):
                        causes.append("upstream_pending")
                else:
                    o = outcome.get(p)
                    if o is None:
                        causes.append("upstream_error")  # not decided: cycle
                    elif o.startswith("not_run:"):
                        causes.append(o.split(":", 1)[1])
                    elif o not in SATISFIED:
                        causes.append(CAUSE_OF[o])
            return worst_cause(causes) if causes else None

        def skip(g: str, cause: str) -> None:
            outcome[g] = f"not_run:{cause}"
            not_run.append((g, cause))
            if not self._record_not_run(g, cause, attempt_id, run_tag):
                write_errors.append(g)
                self.reports.append(f"  ⚠ {g}: not-run record could not be written")

        for wave in waves:
            runnable = []
            for g in wave:
                if g not in run_set:
                    continue
                cause = unmet_cause(g)
                if cause:
                    skip(g, cause)
                else:
                    runnable.append(g)
            if runnable:
                workers = min(self.max_parallel, len(runnable))
                with ThreadPoolExecutor(max_workers=workers) as ex:
                    results = list(ex.map(
                        lambda g: self._run_machine_gate(g, runs_by_gate, run_tag=run_tag,
                                                         attempt_id=attempt_id),
                        runnable))
                for g, res in zip(runnable, results):
                    outcome[g] = res
                    ran.append(g)
        for g in cyclic:
            if g in run_set:
                skip(g, "upstream_error")

        verdict = combine_verdict(outcome, write_errors, unclassifiable)
        self.reports.append(format_attempt_line(attempt_id, set_kind, verdict,
                                                ran, not_run, kept))
        return 0

    def run(self, gate=None, dry_run=False, fresh_attempt=False) -> int:
        # One attempt is one verdict: neither a forced single gate nor a preview
        # can stand in for it. Refused before any state is read.
        if fresh_attempt and (gate is not None or dry_run):
            self.reports.append(
                "--fresh-attempt cannot be combined with --gate or --dry-run: it "
                "runs every machine gate once and records the results.")
            return 2
        if fresh_attempt:
            return self.fresh_attempt()
        # `--gate` force-runs one gate (dispatches its verifier and appends to
        # the ledger), so a "preview" of it would be a lie (t2494). Refused
        # before any state is read, so the answer never depends on the task.
        if gate is not None and dry_run:
            self.reports.append(
                "--gate and --dry-run cannot be combined: --gate force-runs the "
                "gate (runs its verifier and appends to the ledger). Use "
                "--dry-run alone to preview what would be dispatched.")
            return 2
        # `active` is the enforced set (t635_33). An empty set — no gates, an
        # opt-out, or a fully profile-filtered task — prints the same sentinel
        # line SKILL.md Step 9 branches on for the legacy inline fallback.
        active, state, runs_by_gate = self._read_state()
        if not active:
            self.reports.append("No gates declared; nothing to do.")
            return 0
        if gate is not None:
            return self._force_one(gate)
        # Safety backstop only — the real terminators are the empty-unlocked
        # return and the no-progress break. Sized for the worst case: every
        # gate's full retry budget plus the unlock-chain depth.
        total_budget = sum((self.registry.get(g, {}).get("max_retries", 0) or 0) + 1
                           for g in active)
        for _ in range(total_budget + len(active) + 2):
            active, state, runs_by_gate = self._read_state()
            if all(_satisfied(state, g) for g in active):
                self.reports.append("All gates satisfied. Task ready for archive "
                                    "(suggest status: Done — not auto-applied).")
                return 0
            unlocked = compute_unlocked(active, self.registry, state, runs_by_gate)
            if not unlocked:
                for g in active:
                    if not _satisfied(state, g):
                        self.reports.append(
                            f"  {g}: " + blocked_reason(g, active, self.registry,
                                                        state, runs_by_gate, self.digest))
                return 0
            machine = [g for g in unlocked
                       if self.registry.get(g, {}).get("type") == "machine"
                       and self.registry.get(g, {}).get("kind") != "procedure"
                       and self.registry.get(g, {}).get("verifier")
                       and not is_stuck(runs_by_gate.get(g, []), self.digest)]
            human = [g for g in unlocked if self.registry.get(g, {}).get("type") == "human"]
            if dry_run:
                self.reports.append("Dry run — would dispatch:")
                self.reports.append("  unlocked: " + ", ".join(unlocked))
                self.reports.append("  machine:  " + (", ".join(machine) or "(none)"))
                self.reports.append("  human:    " + (", ".join(human) or "(none)"))
                return 0
            if not machine and not human:
                # Unlocked gates exist but none are runnable now (empty verifier /
                # stuck). Report why and stop instead of breaking silently.
                for g in unlocked:
                    self.reports.append(
                        f"  {g}: " + blocked_reason(g, active, self.registry,
                                                    state, runs_by_gate, self.digest))
                return 0
            changed = False
            if machine:
                workers = min(self.max_parallel, len(machine))
                with ThreadPoolExecutor(max_workers=workers) as ex:
                    list(ex.map(lambda g: self._run_machine_gate(g, runs_by_gate), machine))
                changed = True
            for g in human:
                if self._handle_human(g, state):
                    changed = True
            if not changed:
                break
        return 0

    def _force_one(self, gate: str) -> int:
        """`--gate`: force-run one gate, overriding skip-already-passed + budget,
        but only when its predecessors are satisfied (concern 7). A
        procedure-backed gate is reported, never run — forcing does not change
        who can satisfy it (t2284)."""
        active, state, runs_by_gate = self._read_state()
        if gate not in active:
            self.reports.append(f"{gate}: not in this task's active gate set")
            return 0
        preds = predecessors_map(active, self.registry).get(gate, [])
        unmet = [p for p in preds if not _satisfied(state, p)]
        if unmet:
            self.reports.append(f"{gate}: predecessors not satisfied ({', '.join(unmet)}) — not forced")
            return 0
        meta = self.registry.get(gate, {})
        if meta.get("type") == "human":
            self._handle_human(gate, state)
        elif meta.get("kind") == "procedure":
            # Never shell-execute a procedure gate, forced or not: resolve_verifier
            # would map its skill name to a non-existent script and record `error`.
            self.reports.append(f"{gate}: {PROCEDURE_NEEDS_AGENT}")
        elif meta.get("verifier"):
            self._run_machine_gate(gate, runs_by_gate)
        else:
            self.reports.append(f"{gate}: no verifier configured — nothing to run")
        return 0


def run(task_file: str, task_id: str, *, gate=None, dry_run=False,
        fresh_attempt=False, max_parallel=2,
        registry_file=DEFAULT_REGISTRY) -> tuple[int, list]:
    reports: list = []
    rc = Engine(task_file, task_id, registry_file, max_parallel, reports).run(
        gate, dry_run, fresh_attempt)
    return rc, reports


def unlocked(task_file: str, registry_file=DEFAULT_REGISTRY,
             current_digest=gl._COMPUTE_DIGEST) -> list[str]:
    """The unlocked set for ``ait gates unlocked``.

    Re-validates code-bound signatures exactly as :meth:`Engine._read_state`
    does (t1416), through the same ``gl.demote_stale_signed`` seam — so this
    introspection verb cannot disagree with the enforcing ``Engine.run`` about
    which gates are outstanding. It was left ledger-only by t1409 on an
    affordability argument borrowed from the per-task TUI surfaces, but that
    argument never applied here: this is a one-shot, single-task, human-invoked
    verb, so re-validation costs at most one ``code_digest()`` — and nothing at
    all unless the task carries a stamped witness.

    Read-only, like every other introspection verb: a stale signature makes the
    gate appear unlocked (work to do), and recording the resulting ``pending``
    remains ``ait gates run``'s job alone.
    """
    with open(task_file, encoding="utf-8") as fh:
        text = fh.read()
    active = gl.read_active_gates_from_text(text)  # enforced set (t635_33)
    registry = gl.read_registry(registry_file)
    runs = gl.parse_gate_run_blocks(text)          # parse ONCE, feed both views
    state = {r.name: r for r in runs}
    state, _stale = gl.demote_stale_signed(
        active, registry, state, gl.task_id_from_file(task_file), current_digest)
    return compute_unlocked(active, registry, state, _runs_by_gate(runs))


# --- CLI ------------------------------------------------------------------

class _UsageError(Exception):
    """A malformed command line: reported with the usage line, exit 2."""


_RUN_USAGE = ("Usage: gate_orchestrator.py run <task-file> [--task-id ID] "
              "[--gate NAME | --dry-run | --fresh-attempt] [--max-parallel N] "
              "[--registry F]")
_UNLOCKED_USAGE = "Usage: gate_orchestrator.py unlocked <task-file> [--registry F]"


def _parse_args(argv: list[str], value_opts: set[str], flag_opts: set[str],
                int_opts: frozenset = frozenset()) -> tuple[dict, list[str]]:
    """Strict left-to-right parse: no option may swallow another.

    Raises :class:`_UsageError` for an unknown ``-`` token, a value option that
    is last or followed by an option-shaped token, an option given twice, and
    an empty value. An ``int_opts`` option takes any next token that does not
    start with ``--`` (so ``-1`` is its value) and the caller converts it with
    ``int()``. Nothing is read or written before this returns.
    """
    opts: dict = {}
    positionals: list[str] = []
    i = 0
    while i < len(argv):
        tok = argv[i]
        if tok in value_opts:
            if tok in opts:
                raise _UsageError(f"{tok} given more than once")
            nxt = argv[i + 1] if i + 1 < len(argv) else None
            if nxt is None or (nxt.startswith("--") if tok in int_opts
                               else nxt.startswith("-")):
                raise _UsageError(f"missing value for {tok}")
            if nxt == "":
                raise _UsageError(f"empty value for {tok}")
            opts[tok] = nxt
            i += 2
            continue
        if tok in flag_opts:
            if tok in opts:
                raise _UsageError(f"{tok} given more than once")
            opts[tok] = True
            i += 1
            continue
        if tok.startswith("-"):
            raise _UsageError(f"unknown option {tok}")
        positionals.append(tok)
        i += 1
    return opts, positionals


def _parse_run_args(argv: list[str]) -> dict:
    opts, pos = _parse_args(argv, {"--registry", "--gate", "--task-id", "--max-parallel"},
                            {"--dry-run", "--fresh-attempt"},
                            int_opts=frozenset({"--max-parallel"}))
    if len(pos) != 1:
        raise _UsageError("expected exactly one <task-file>, got "
                          f"{len(pos)}" + (f" ({' '.join(pos)})" if pos else ""))
    mp_text = opts.get("--max-parallel", "2")
    try:
        mp = int(mp_text)
    except ValueError:
        shown = mp_text if len(mp_text) <= 40 else mp_text[:40] + "…"
        raise _UsageError(f"--max-parallel must be an integer, got {shown!r}") from None
    if opts.get("--fresh-attempt") and ("--gate" in opts or opts.get("--dry-run")):
        raise _UsageError("--fresh-attempt cannot be combined with --gate or --dry-run")
    if "--gate" in opts and opts.get("--dry-run"):
        raise _UsageError("--gate and --dry-run cannot be combined")
    return {
        "task_file": pos[0],
        "registry": opts.get("--registry", DEFAULT_REGISTRY),
        "gate": opts.get("--gate"),
        "task_id": opts.get("--task-id"),
        # Clamped inside Engine (max(1, min(n, cpus))), as it always was.
        "max_parallel": mp,
        "dry_run": bool(opts.get("--dry-run")),
        "fresh_attempt": bool(opts.get("--fresh-attempt")),
    }


def _parse_unlocked_args(argv: list[str]) -> dict:
    opts, pos = _parse_args(argv, {"--registry"}, set())
    if len(pos) != 1:
        raise _UsageError(f"expected exactly one <task-file>, got {len(pos)}")
    return {"task_file": pos[0], "registry": opts.get("--registry", DEFAULT_REGISTRY)}


def main(argv: list[str]) -> int:
    if not argv:
        sys.stderr.write(__doc__ or "")
        return 2
    cmd, rest = argv[0], list(argv[1:])

    if cmd == "run":
        try:
            a = _parse_run_args(rest)
        except _UsageError as exc:
            sys.stderr.write(f"Usage error: {exc}\n{_RUN_USAGE}\n")
            return 2
        task_id = a["task_id"] or _task_id_from_file(a["task_file"])
        rc, reports = run(a["task_file"], task_id, gate=a["gate"], dry_run=a["dry_run"],
                          fresh_attempt=a["fresh_attempt"],
                          max_parallel=a["max_parallel"], registry_file=a["registry"])
        for line in reports:
            sys.stdout.write(line + "\n")
        return rc

    if cmd == "check-args":
        # Validate a `run` / `unlocked` command line exactly as that verb
        # parses it, reading nothing: the shell wrapper calls this before it
        # resolves the task, so a bad option exits 2 whatever the task id.
        parsers = {"run": (_parse_run_args, _RUN_USAGE),
                   "unlocked": (_parse_unlocked_args, _UNLOCKED_USAGE)}
        if not rest or rest[0] not in parsers:
            sys.stderr.write("Usage: gate_orchestrator.py check-args <run|unlocked> "
                             "<task-file> [options]\n")
            return 2
        parse, usage = parsers[rest[0]]
        try:
            parse(rest[1:])
        except _UsageError as exc:
            sys.stderr.write(f"Usage error: {exc}\n{usage}\n")
            return 2
        return 0

    if cmd == "code-digest":
        # Emit the current code-state digest (t635_15) — used by `ait gate pass`
        # to code-bind a human-gate signal witness. Exit 1 when unavailable.
        d = code_digest()
        if d is None:
            return 1
        sys.stdout.write(d + "\n")
        return 0

    if cmd == "unlocked":
        try:
            a = _parse_unlocked_args(rest)
        except _UsageError as exc:
            sys.stderr.write(f"Usage error: {exc}\n{_UNLOCKED_USAGE}\n")
            return 2
        for g in unlocked(a["task_file"], a["registry"]):
            sys.stdout.write(g + "\n")
        return 0

    sys.stderr.write(f"Unknown command: {cmd}\n")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
