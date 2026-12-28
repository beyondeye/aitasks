#!/usr/bin/env bash
# test_edit_hook_probe.sh - which native edit completions can name a task.
#
# Offline by default: no agent, no network, no account. It checks the committed
# fixtures (schema, redaction, verdicts recomputed from their evidence), the
# identity, operation and destination judgements, the turn budget and the
# personal-configuration guard, each with a control that must be caught.
#
# Live trials start real agents on the user's own account and spend turns:
#   AITASKS_EDIT_HOOK_LIVE=1                          required
#   AITASKS_EDIT_HOOK_LEDGER=<file>                   required, the turn budget
#   AITASKS_EDIT_HOOK_OUT=<dir>                       required, the trial files
#   AITASKS_EDIT_HOOK_NEW_LEDGER=1                    first run only: create the ledger
#   AITASKS_EDIT_HOOK_RUNS="switch:claude tui1:codex" scenarios (default: canaries)
#   AITASKS_EDIT_HOOK_BUDGET=<n>                      optional, a lower turn limit
#   AITASKS_EDIT_HOOK_MODEL=<id>                      optional, another Claude model
# See tests/data/edit_hooks/README.md.
#
# Run: bash tests/test_edit_hook_probe.sh

set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
# shellcheck source=lib/asserts.sh
. "$PROJECT_DIR/tests/lib/asserts.sh"
# shellcheck source=lib/scratch_cwd.sh
. "$PROJECT_DIR/tests/lib/scratch_cwd.sh"
# shellcheck source=lib/run_tmpdir.sh
. "$PROJECT_DIR/tests/lib/run_tmpdir.sh"
# shellcheck source=lib/git_config_isolation.sh
. "$PROJECT_DIR/tests/lib/git_config_isolation.sh"

# Every tmux command here belongs to a private server. Without these, one that
# names no server cannot reach the session this test was started from.
unset TMUX TMUX_PANE

PASS=0
FAIL=0
TOTAL=0

PROBE="$PROJECT_DIR/tests/lib/edit_hook_probe.py"
LIVE="$PROJECT_DIR/tests/lib/edit_hook_live.py"
FIELD="$PROJECT_DIR/tests/lib/edit_field_trial.py"  # the same, with the field scenarios
DATA="$PROJECT_DIR/tests/data/edit_hooks"

if ! command -v python3 >/dev/null 2>&1; then
    echo "SKIP: python3 is not installed"
    exit 0
fi
if [[ ! -r /proc/self/stat ]]; then
    echo "SKIP: the probe reads process identity from /proc"
    exit 0
fi

enter_scratch_cwd
run_tmpdir_init edit_hook_probe
trap run_tmpdir_cleanup EXIT

if [[ "${AITASKS_EDIT_HOOK_LIVE:-}" == 1 ]]; then
    # Both must outlive this run: the ledger is the budget shared by every run,
    # and a guard stop is remembered beside the trial files.
    ledger="${AITASKS_EDIT_HOOK_LEDGER:-}"
    out="${AITASKS_EDIT_HOOK_OUT:-}"
    if [[ -z "$ledger" || -z "$out" ]]; then
        echo "REFUSED: set AITASKS_EDIT_HOOK_LEDGER and AITASKS_EDIT_HOOK_OUT to paths that are kept between runs" >&2
        exit 1
    fi
    if [[ "${AITASKS_EDIT_HOOK_NEW_LEDGER:-}" == 1 ]]; then
        python3 "$PROBE" ledger init "$ledger" || exit 1
    elif [[ ! -e "$ledger" ]]; then
        echo "REFUSED: no ledger at $ledger. Check the path, or set AITASKS_EDIT_HOOK_NEW_LEDGER=1 to start a new budget" >&2
        exit 1
    fi
    read -ra runs <<<"${AITASKS_EDIT_HOOK_RUNS:-canary:claude canary:codex canary:opencode}"
    python3 "$FIELD" --ledger "$ledger" --out "$out" --wave "${AITASKS_EDIT_HOOK_WAVE:-1}" \
        ${AITASKS_EDIT_HOOK_BUDGET:+--budget "$AITASKS_EDIT_HOOK_BUDGET"} \
        ${AITASKS_EDIT_HOOK_MODEL:+--model "$AITASKS_EDIT_HOOK_MODEL"} "${runs[@]}"
    exit $?
fi

sync_isolate_git_config
export PYTHONDONTWRITEBYTECODE=1
# USER is read by the redaction check; a fixture must not name this user.
OFFLINE_OUT="$RUN_TMPDIR/offline.log"
python3 - "$PROJECT_DIR/tests/lib" "$DATA" "$RUN_TMPDIR" >"$OFFLINE_OUT" 2>&1 <<'PY'
import contextlib, io, copy, json, os, re, shutil, subprocess, sys
from pathlib import Path

sys.path.insert(0, sys.argv[1])
import edit_hook_live as live
import edit_hook_probe as p

data, tmp = Path(sys.argv[2]), Path(sys.argv[3])


def check(name, ok, detail=""):
    print(f"{'ok' if ok else 'not ok'}\t{name}" + ("" if ok else f"\t{detail}"))


# --- fixtures and redaction ---
problems = p.validate_dir(data)
check("committed fixtures are valid and clean", problems == [], problems[:3])


def tampered(name, change, expect):
    """A changed copy of the fixtures must be refused for the planted reason."""
    copy_dir = tmp / f"fx_{name}"
    shutil.copytree(data, copy_dir)
    path = copy_dir / "trials_claude.json"
    body = json.loads(path.read_text())
    change(body["trials"])
    path.write_text(json.dumps(body))
    found = p.validate_dir(copy_dir)
    check(f"tampered fixture is caught: {name}", any(expect in x for x in found), found[:3])


def switch_trial(trials):
    return next(t for t in trials if t["id"].startswith("switch-"))


def swap(trials):
    rows = switch_trial(trials)["truth"]
    rows[0]["task"], rows[1]["task"] = rows[1]["task"], rows[0]["task"]


tampered("home path", lambda t: t[0]["events"][0].update(event="/home/someone/x"), "leak")
tampered("patch body", lambda t: t[0]["events"][0].update(tool="*** Begin Patch"), "leak")
tampered("multi-line content", lambda t: t[0]["events"][0].update(tool="a\nb"), "multi-line")
tampered("extra payload field", lambda t: t[0]["events"][0].update(content="x"), "carries")
tampered("swapped task ids", swap, "verdicts do not match")


def other_evidence(trials):
    """Evidence that names another task while the recorded answers stay."""
    switch_trial(trials)["events"][0]["evidence"]["lock_fetched"]["tasks"] = ["999_9"]


tampered("evidence that contradicts the rule answers", other_evidence, "do not follow")
tampered("an event without evidence", lambda t: t[0]["events"][0].pop("evidence"), "misses evidence")

# --- the user's name, whatever it is ---
words = json.loads((data / "schema.json").read_text())["words"]
for name in ("test", "user", "claude", "src", "edit", "home"):
    os.environ["USER"] = name
    found = p.validate_dir(data)
    check(f"clean fixtures stay clean for a user called {name}", found == [], found[:3])
listed = {text for path in data.glob("*.json") if path.name != "schema.json"
          for _, text, is_key in p.walk_strings(json.loads(path.read_text()))
          if not is_key and re.fullmatch(r"[a-z_][a-z0-9_]{0,31}", text)
          and not re.fullmatch(r"[0-9a-f]{12}", text)}
check("every fixed word in the fixtures is listed", listed <= set(words), listed - set(words))
for name in ("alice", "test"):
    os.environ["USER"] = name
    for label, text in (("a real path", f"/srv/{name}/x"), ("a home shorthand", f"~{name}/x"),
                        ("a host login", f"{name}@laptop"), ("an assignment", f"owner={name}")):
        tampered(f"{label} for {name}", lambda t, v=text: t[0]["events"][0].update(tool=v), "leak")
    check(f"a scratch path may contain {name}",
          not p.names_user(f"$SHARED/{name}/x", name, words))
os.environ["USER"] = "alice"
tampered("the bare name", lambda t: t[0]["events"][0].update(tool="alice"), "leak")
tampered("a project folder name", lambda t: t[0]["events"][0].update(tool="-home-bob-Work"), "leak")

# --- qualification rules ---
trials = p.load_trials(data)
rows = p.qualify({"trials": trials})
chosen = {(r["agent"], r["tool"], r["rule"], r["mode"]) for r in rows if r["qualifies"]}
check("the recommended candidate qualifies",
      ("claude", "Edit", "both_fetched", "interactive") in chosen, chosen)
check("no rule that reads only local evidence qualifies",
      not {c for c in chosen if c[2] in ("session", "lock", "both")}, chosen)
check("every qualifying row has three live sessions and no wrong name",
      all(len(r["end_to_end"]) >= 3 and r["wrong"] == 0 for r in rows if r["qualifies"]))


def qualifies_after(change):
    """The pilot candidate after one report in one of its sessions is corrupted.
    Three clean sessions remain, so only a contradiction can disqualify it."""
    changed = copy.deepcopy(trials)
    trial = next(t for t in changed if t["id"].startswith("tui3-claude"))
    event = next(e for e in trial["events"] if e["tool"] == "Edit")
    change(event, next(c for c in trial["calls"] if c["id"] == event["call"]))
    trial["judged"] = p.judge_trial(trial)
    return next((r["qualifies"], r["reasons"]) for r in p.qualify({"trials": changed})
                if (r["agent"], r["tool"], r["rule"], r["mode"])
                == ("claude", "Edit", "both_fetched", "interactive"))


other = {"token": "$SHARED/src/other.txt"}
for label, change, reason in (
        ("a wrong file", lambda e, c: e["destinations"][0].update(other), "no expected operation"),
        ("an extra file", lambda e, c: e["destinations"].append({**e["destinations"][0], **other}),
         "no expected operation"),
        ("success for a failed call", lambda e, c: c.update(ok=False), "a call that failed"),
        ("another call's id", lambda e, c: c.update(id="0" * 12), "another call's id")):
    passed, why = qualifies_after(change)
    check(f"a report of {label} disqualifies the candidate",
          not passed and any(reason in w for w in why), why)


swapped = copy.deepcopy(trials)
trial = next(t for t in swapped if t["id"].startswith("tui1-claude"))
first, second = (next(e for e in trial["events"] if e["tool"] == tool) for tool in ("Edit", "Write"))
first["destinations"], second["destinations"] = second["destinations"], first["destinations"]
trial["judged"] = p.judge_trial(trial)
hit = {r["tool"]: r["reasons"] for r in p.qualify({"trials": swapped}) if not r["qualifies"]
       and (r["agent"], r["rule"], r["mode"]) == ("claude", "both_fetched", "interactive")}
check("files swapped between two calls disqualify both tools",
      set(hit) == {"Edit", "Write"} and all(any("than its call" in w for w in why)
                                            for why in hit.values()), hit)


def with_rule(value_for):
    """Replace one rule's answer everywhere and judge again."""
    changed = copy.deepcopy(trials)
    for trial in changed:
        for event in trial["events"]:
            if "rules" in event:
                event["rules"]["both_fetched"] = value_for(trial, event)
        trial["judged"] = p.judge_trial(trial)
    return [r for r in p.qualify({"trials": changed}) if r["rule"] == "both_fetched"]


silent = with_rule(lambda t, e: "")
check("a rule that withholds everything is rejected",
      silent and not any(r["qualifies"] for r in silent)
      and all("never names a task" in r["reasons"] for r in silent))


def stale_name(trial, event):
    hit = {d["token"] for d in event["destinations"]}
    for row in trial["truth"]:
        if row["case"] == "correlated_stale" and row["target"] in hit:
            return row["stale_task"]
    return event["rules"]["both_fetched"]


check("a rule that names the old task on stale evidence is rejected",
      not any(r["qualifies"] for r in with_rule(stale_name) if r["agent"] != "opencode"))

# --- evidence levels ---
both, lock_only = {"session": "1_2", "lock": "1_2", "lock_fetched": "1_2"}, \
    {"session": "", "lock": "1_2", "lock_fetched": "1_2"}
check("agreeing sources are confirmed", p.evidence_level(both, False) == ("confirmed", "1_2"))
check("a lock alone is probable", p.evidence_level(lock_only, True) == ("probable", "1_2"))
check("a session record alone names no task", p.evidence_level(
    {"session": "1_2", "lock": "", "lock_fetched": ""}, False) == ("unattributed", ""))
levels = p.level_table(trials)
check("with local sources only the rewound-ref control named a wrong task",
      sum(c["wrong"] for c in levels["local"].values()) == 0
      and sum(c["wrong_induced"] for c in levels["local"].values()) == 7, levels["local"])
counts = p.outcome_counts(trials)
check("the levels count proven edits only", all(
    sum(n for cell in levels[k].values() for n in cell.values()) == counts["reported"]
    for k in levels) and sum(counts.values()) > counts["reported"], counts)
failed_call = {"source": "live", "judged": {"identity": [{
    "case": "x", "truth": "1_2", "operation": "silent", "named": both, "verdict": {}}]}}
check("a failed call adds no observed edit", p.level_table([failed_call]) == {})

# --- which machine holds a lock ---
me = {"pid": 7, "start": "9"}
mine = {"task": "1_2", "pid": "7", "start": "9", "kind": "proc", "host": p.this_host()}
check("a lock of this process on this host counts", p.held_by([mine], me)["tasks"] == ["1_2"])
for label, host in (("another host", "other-machine"), ("no host", ""), ("an unknown host", "unknown")):
    check(f"the same process ids on {label} do not count",
          p.held_by([{**mine, "host": host}], me)["tasks"] == [])

# --- the stale control and repeated attempts ---
control = copy.deepcopy(switch_trial(
    [t for t in trials if t["agent"] == "claude"]))
truth = next(t for t in control["truth"] if t["case"] == "correlated_stale")
event = next(e for e in control["events"]
             if truth["target"] in {d["token"] for d in e["destinations"]})
check("the recorded stale control is valid", p.stale_control_valid(event, truth) == "")
refreshed = copy.deepcopy(control)
for e in refreshed["events"]:
    e["evidence"]["lock_local"] = dict(e["evidence"]["lock_fetched"])
verdict = [r["verdict"] for r in p.judge_trial(refreshed)["identity"]
           if r["case"] == "correlated_stale"]
check("a control whose ref was refreshed is invalid, not passed", verdict == ["invalid"], verdict)
moved = copy.deepcopy(event)
moved["ref_unmoved"] = False
check("a control whose ref moved during the event is invalid",
      "moved" in p.stale_control_valid(moved, truth))
lock_only = {**truth, "session_record": False}
check("a lock-only control with a session record is invalid",
      "session record" in p.stale_control_valid(event, lock_only))


def op_trial(calls, events, after, outcome="success", **extra):
    return {"operations": [{"kind": "edit", "outcome": outcome, "targets": {
        "$SHARED/a": {"before": "1", "after": after, "expected": "2"}}, **extra}],
        "events": events, "calls": calls}


def verdict_of(*args, **kw):
    return p.judge_operations(op_trial(*args, **kw))[0]["verdict"]


call = {"tool": "Edit", "targets": ["$SHARED/a"]}
good = {"event": "PostToolUse", "tool": "Edit", "destinations": [{"token": "$SHARED/a"}]}
error = {**good, "event": "execute.after", "outcome": {"event.status": "error"}}
check("one call, one event", verdict_of([call], [good], "2") == "reported")
check("a failed call followed by a retry is untested",
      verdict_of([call, call], [good], "2") == "untested")
check("a retry with a hash at the call boundary counts",
      verdict_of([call, call], [good], "2", boundary=True) == "reported")
check("an event for an unchanged target is a false success",
      verdict_of([call], [good], "1", outcome="unchanged") == "false_success")
check("an error event claims nothing",
      verdict_of([call], [error], "1", outcome="unchanged") == "silent")
check("a second delivery is a duplicate",
      verdict_of([call], [good, good], "2") == "duplicate")
check("a change with no native call is a bypass", verdict_of([], [], "2") == "bypassed")
check("a landed edit with no event is missed", verdict_of([call], [], "2") == "missed")

# --- processes ---
A = {"pid": 10, "start": "5", "kind": "opencode"}
B = {"pid": 11, "start": "6", "kind": "opencode"}
check("OpenCode's private server resolves to its starter",
      p.acting_agent([A, B], lambda *_: True) is B)
check("a direct child that is not the server is its own agent",
      p.acting_agent([A, B], lambda *_: False) is A)
check("no agent ancestor gives no actor",
      p.acting_agent([{"pid": 1, "start": "1", "kind": "other"}]) is None)

# --- turn budget ---
ledger = tmp / "ledger.jsonl"


def refused(*args):
    try:
        p.ledger_reserve(*args)
    except p.LedgerError as exc:
        return str(exc)
    return ""


check("a missing ledger refuses a launch", "unreadable" in refused(ledger, "claude", 1, 1, "x"))
p.ledger_init(ledger)
p.ledger_reserve(ledger, "claude", 15, 1, "x")
check("the sixteenth first-wave turn is refused",
      "first-wave" in refused(ledger, "claude", 1, 1, "x"))
p.ledger_reserve(ledger, "codex", 105, 2, "x")
check("turn 121 is refused", "total cap" in refused(ledger, "codex", 1, 2, "x"))
with open(ledger, "a") as handle:
    handle.write("{broken\n")
check("a corrupt ledger refuses a launch", "corrupt" in refused(ledger, "claude", 1, 2, "x"))

# --- configuration guard, against a scratch home ---
home = tmp / "home"
for name in (".claude", ".codex", ".config/opencode"):
    (home / name).mkdir(parents=True)
(home / ".codex/config.toml").write_text("a = 1\n")
(home / ".claude.json").write_text('{"projects": {"/p": {"hasTrustDialogAccepted": true}}}')
before = p.guard_snapshot(home, "/lab")
check("an unchanged home is clean", p.guard_compare(before, p.guard_snapshot(home, "/lab")) == [])
(home / ".codex/config.toml").write_text("a = 2\n")
(home / ".config/opencode/new.json").write_text("{}")
(home / ".claude.json").write_text('{"projects": {"/p": {"hasTrustDialogAccepted": true}, '
                                   '"/lab/x": {"hasTrustDialogAccepted": true}}}')
changed = p.guard_compare(before, p.guard_snapshot(home, "/lab"))
check("changed files, trust grants and scratch records are caught",
      changed == [".codex/config.toml", ".config/opencode", "claude scratch records",
                  "claude trust grants"], changed)

# --- a guard change ends the batch, without starting any agent ---


def batch(name, scenario, guards, runs=("one:claude", "two:claude", "one:codex")):
    """Scenarios started by a simulated batch, its status and its output folder."""
    out, started, state = tmp / f"batch_{name}", [], iter(guards)
    out.mkdir(exist_ok=True)

    class FakeLab:
        dir = tmp / "fake_lab"

        def __init__(self, *_args, **_kw):
            pass

        def guard(self):
            return {"config": next(state, guards[-1])}

        def close(self, _keep=False):
            pass

    def scenario_for(label):
        def body(_lab, agent):
            started.append(f"{label}:{agent}")
            scenario()
        return body

    saved = live.Lab, live.SCENARIOS, live.BINARIES, live.version_of
    live.Lab, live.version_of = FakeLab, lambda _agent: "0"
    live.SCENARIOS = {n: scenario_for(n) for n in ("one", "two")}
    live.BINARIES = dict.fromkeys(p.AGENT_EXE, "/bin/true")
    try:
        status = live.run_batch(runs, tmp / "unused", out)
    finally:
        live.Lab, live.SCENARIOS, live.BINARIES, live.version_of = saved
    return started, status, out


def raises(exc):
    def body():
        raise exc
    return body


caller_home = os.environ.get("HOME")
os.environ["HOME"] = str(tmp / "batch_home")  # the lab must lie outside the home
started, status, _ = batch("clean", lambda: None, ["a"])
check("an unchanged guard lets every scenario run", (len(started), status) == (3, 0), started)
started, status, _ = batch("skip", raises(live.Skip("x")), ["a"])
check("an ordinary failed trial does not end the batch", (len(started), status) == (3, 1), started)
started, status, out = batch("saved", raises(live.GuardChanged("trial: config")), ["a"])
check("a guard change reported by a trial ends the batch",
      (started, status) == (["one:claude"], 1), started)
started, status, _ = batch("saved", lambda: None, ["a"])
check("a later batch stays stopped until the change was looked at",
      (started, status) == ([], 1), started)
(out / "guard_stop").unlink()


class NamesLab:
    out = tmp

    @staticmethod
    def guard():
        return {}


def names(passed=True, exercised=True, wrong=()):
    return lambda: live.report_names(NamesLab, "names", {"wrong": list(wrong)}, {}, {},
                                     passed, exercised)


asked_a = "src/b.py   (checkout /x)\nObserved edits\nDeclared in plans\n"
rows, bad = live.judge_rows(asked_a, "src/a.py", [])
for name, scenario, want in (
        ("a wrong name", names(passed=False, wrong=["x"]), (["one:claude"], 1)),
        ("an answer for another path, with the right rows",
         names(passed=rows == [], wrong=bad), (["one:claude"], 1)),
        ("a missing name", names(passed=False), (["one:claude", "two:claude"], 1)),
        ("a run that did not make the planned calls", names(exercised=False),
         (["one:claude", "two:claude"], 1)),
        ("a right run", names(), (["one:claude", "two:claude"], 0))):
    with contextlib.redirect_stdout(io.StringIO()):
        started, status, out = batch("names " + name, scenario, ["a"], ["one:claude", "two:claude"])
    check(f"{name}: what the batch does next", (started, status) == want, (started, status))
    check(f"{name}: it stays stopped only for a wrong one",
          (out / "guard_stop").exists() == (len(want[0]) == 1))


def patches_of(*groups):
    return [{"destinations": [{"op": o, "token": t} for o, t in g]} for g in groups]


planned = live.PLANNED_PATCHES
check("the planned patches are recognized, in any order of files",
      all(live.patch_groups([{"note": 1}, *patches_of(*(g[::-1] for g in want))]) == want
          for want in planned.values()))
check("the same files in single patches are not the planned ones",
      all(live.patch_groups(patches_of(*([f] for g in want for f in g))) != want
          for want in planned.values()))

started, status, _ = batch("unsaved", raises(RuntimeError("no trial saved")), ["a", "b"])
check("a guard change in a trial that never saved ends the batch",
      (started, status) == (["one:claude"], 1), started)
os.environ.pop("HOME") if caller_home is None else os.environ.update(HOME=caller_home)

# --- a real scratch project: locks, replays, destinations ---
lab = live.Lab(None, tmp / "replay", tmux=False)
(tmp / "replay").mkdir()
try:
    for agent in ("claude", "codex", "opencode"):
        for trial in live.replay(lab, agent):
            name = trial["id"]
            named = [r["verdict"]["both_fetched"] for r in trial["judged"]["identity"]]
            check(f"{name}: both, fetched never names a wrong task", "wrong" not in named, named)
            committed = next(t for t in trials if t["id"] == name)
            check(f"{name}: verdicts match the committed replay",
                  trial["judged"] == committed["judged"], trial["judged"])

    # Where a claim can be read from, compared over the same event sequence.
    cases = live.ownership(lab)
    by_name = {c["case"]: c["verdict"] for c in cases}
    committed = json.loads((data / "ownership.json").read_text())["ownership"]
    check("ownership cases match the committed comparison", cases == committed,
          [c["case"] for c, d in zip(cases, committed) if c != d])
    check("the lock history never names a wrong task",
          "wrong" not in {v["lock_history"] for v in by_name.values()}, by_name)
    check("a late lookup misleads every source that only knows the present",
          [by_name["lookup_after_switch"][k] for k in ("lock", "lock_fetched", "record")]
          == ["wrong"] * 3, by_name["lookup_after_switch"])
    check("a lost release event leaves a local record stale",
          by_name["release_event_lost"]["record"] == "wrong")
    check("a release from another clone is seen after any local fetch",
          (by_name["released_from_another_clone"]["lock"],
           by_name["same_after_any_local_fetch"]["lock"]) == ("wrong", "withheld"))
    slow = next(c for c in cases if c["case"] == "late_lookup_after_a_slow_clock")
    check("a commit from a slow clock withholds the historical answer",
          slow["verdict"]["lock_history"] == "withheld"
          and slow["verdict"]["lock_fetched"] == "wrong", slow)
    check("no source accepts another machine's lock",
          set(by_name["same_process_ids_on_another_host"].values()) == {"withheld"},
          by_name["same_process_ids_on_another_host"])
    stamp = int(live.run("git", "-C", lab.origin, "log", "-1", "--format=%ct",
                         "aitask-locks").stdout)
    check("a lock change in the same second withholds", p.read_lock_history(
        lab.origin, "aitask-locks", None, stamp)["state"] == "ambiguous")

    # Without a pane there is no session record and no usable lock anchor.
    bare = {k: v for k, v in lab.env.items() if not k.startswith("TMUX")}
    lab.store.unlink(missing_ok=True)
    script = lab.shared / ".aitask-scripts"
    subprocess.run([script / "aitask_session_hook.sh"], env=bare, cwd=lab.shared, text=True,
                   input=json.dumps({"session_id": "s", "cwd": str(lab.shared)}),
                   capture_output=True)
    subprocess.run([script / "aitask_lock.sh", "--lock", "900_1", "--email", live.EMAIL],
                   env=bare, cwd=lab.shared, capture_output=True, check=True)
    stand = live.Stand()
    event = live.synthetic_event(lab, "claude", lab.shared / "src/seed.txt",
                                 stand.chain("claude"))
    stand.stop()
    check("without TMUX_PANE no rule can name the task",
          set(event["rules"].values()) == {""} and not lab.store.exists(), event["rules"])

    top = live.worktree(lab, "901_1")
    main, tokens = str(lab.shared), lab.roots
    (lab.shared / "src/link.txt").symlink_to(top / "src/seed.txt")
    for name, base, literal, want in (
            ("absolute path from another tree", top, f"{main}/src/a b.txt",
             ("$SHARED/src/a b.txt", "shared")),
            ("relative path uses the call's directory", top, "src/x", ("$TASKWT/src/x", "dedicated")),
            ("a parent that does not exist yet", main, "new/deep/x", ("$SHARED/new/deep/x", "shared")),
            ("a symlink resolves to its target's tree", main, "src/link.txt",
             ("$TASKWT/src/seed.txt", "dedicated")),
            ("dot segments cross into the other tree", top, "../../src/y", ("$SHARED/src/y", "shared")),
            ("outside every checkout", main, "/usr/share/x", ("$OUTSIDE", "unknown"))):
        got = p.resolve_endpoint(main, str(base), literal, tokens)
        check(f"destination: {name}", (got["token"], got["role"]) == want, got)

    patch = ("*** Begin Patch\n*** Update File: a\n*** Move to: b\n@@\n-x\n+*** Add File\n"
             "*** Delete File: c\n*** End Patch\n")
    check("patch headers give every endpoint",
          p.endpoints("codex", "apply_patch", {"command": patch})[1]
          == [("Update File", "a"), ("Move to", "b"), ("Delete File", "c")])
    check("an unrecognized input is unknown, not guessed",
          p.endpoints("codex", "apply_patch", {"command": "sed -i s/a/b/ f"}) == ("unknown", []))

    if (script / "aitask_integration.sh").exists():
        (lab.shared / "aitasks/t902_big.md").write_text(
            "---\npriority: low\neffort: low\ndepends: []\nissue_type: feature\n"
            "status: Implementing\nlabels: []\nintegration_branch: aitask/t902_big\n"
            "integration_base: main\nintegration_target: main\n---\n\nx\n")
        lab.script("aitask_integration.sh", "ensure", "902",
                   env={"AIT_INTEGRATION_PREVIEW": "1"})
        merge = lab.shared / "aiwork/t902_big"
        role = p.classify_root(main, str(merge))
        check("destination: integration worktree", role == "integration", role)

        # The shipped hook in these real checkouts, with the setting on for this
        # fixture only. No agent runs, so an edit is recorded without a task.
        child = live.worktree(lab, "902_1")
        env = {**lab.env, "AIT_INTEGRATION_PREVIEW": "1"}
        (lab.shared / ".gitignore").open("a").write(".aitask-gates/\n")

        def recorded(project, target):
            before = observed(target)
            subprocess.run([project / ".aitask-scripts/aitask_edit_hook.sh"], env=env,
                           cwd=project, text=True, check=True, capture_output=True,
                           input=json.dumps({
                               "hook_event_name": "PostToolUse", "tool_name": "Edit",
                               "session_id": f"s-{project.name}",
                               "tool_input": {"file_path": str(target)}}))
            return observed(target) - before

        def observed(target):
            top = next(t for t in (merge, child, lab.shared) if t in target.parents)
            out = subprocess.run([lab.shared / "ait", "who-edits", "--", str(target)], env=env,
                                 cwd=top, text=True, capture_output=True, check=True).stdout
            assert f"(checkout {top})" in out, out
            return len(live.observed_rows(out)[1])

        for name, project, target, want in (
                ("in the integration checkout is recorded there", merge, merge / "src/m.txt", 1),
                ("in a child's own worktree is not recorded", child, child / "src/c.txt", 0),
                ("in that worktree from the shared root is not either", lab.shared,
                 child / "src/c.txt", 0),
                ("from that worktree to the shared root is recorded", child,
                 lab.shared / "src/s.txt", 1)):
            target.parent.mkdir(exist_ok=True)
            target.write_text("x\n")
            got = recorded(project, target)
            check(f"an edit {name}", got == want, got)
        rows = [observed(t / "src/m.txt") for t in (merge, lab.shared)]
        check("the integration checkout's edit is not shown for the shared root's file",
              rows == [1, 0], rows)
    else:
        print("skip\tintegration worktree: aitask_integration.sh is not in HEAD")
finally:
    lab.close()
print("done\t")
PY

count_checks() {  # <label> <output file>
    local verdict name detail last
    while IFS=$'\t' read -r verdict name detail; do
        case "$verdict" in
            ok) assert_record_pass ;;
            "not ok") assert_record_fail; echo "FAIL: $name ($detail)" ;;
            skip) echo "SKIP: $name" ;;
        esac
    done <"$2"
    # A crash part-way would otherwise read as "everything that ran passed".
    last="$(tail -n 1 "$2" | cut -f1)"
    assert_eq "the $1 checks ran to the end" "done" "$last"
    [[ "$last" == "done" ]] || tail -n 15 "$2"
}
count_checks offline "$OFFLINE_OUT"

# --- a trial's own home: what a rename outside can and cannot take away ---
HOME_OUT="$RUN_TMPDIR/home.log"
timeout 300 python3 - "$PROJECT_DIR/tests/lib" "$RUN_TMPDIR/n s" >"$HOME_OUT" 2>&1 <<'PY'
import contextlib, io, json, os, shlex, shutil, subprocess, sys, threading, time
from pathlib import Path

sys.path.insert(0, sys.argv[1])
import edit_hook_live as live
import edit_hook_probe as p

top = Path(sys.argv[2])
home, lab = top / "home", top / "lab"
os.environ["HOME"] = str(home)  # only now: python3 itself may be a wrapper in the real one
config, claude_json = home / ".codex/config.toml", home / ".claude.json"


def check(name, ok, detail=""):
    print(f"{'ok' if ok else 'not ok'}\t{name}" + ("" if ok else f"\t{detail!r}"), flush=True)


def replace(path, text):
    """What another live session does: write a new file, rename it into place."""
    new = path.with_name(path.name + ".new")
    new.write_text(text)
    new.rename(path)


def until(ready, seconds=20):
    deadline = time.monotonic() + seconds
    while not ready():
        if time.monotonic() > deadline:
            raise SystemExit("timed out")
        time.sleep(0.02)


for d in (".claude/backups", ".codex/app-server-daemon", ".config/opencode"):
    (home / d).mkdir(parents=True)
lab.mkdir()
(lab / "ns.sh").write_text(live.NAMESPACE)
(lab / "empty_hooks.json").write_text("{}")
(lab / "codex.toml").write_text("synthetic = 1\n")
(home / ".claude/settings.json").write_text("{}")
(home / ".claude/.credentials.json").write_text("login one")
config.write_text("real = 1\n")
claude_json.write_text("real one")


# --- what a refused layout costs; no namespace needed ---
class StubLab(live.Lab):
    """A lab that starts nothing."""
    folder, launched = lab, []

    def __init__(self, ledger, out, wave=1, tmux=True):
        self.ledger, self.out, self.wave = ledger, out, wave
        self.dir = self.shared = self.folder
        self.roots, self.panes, self.handles = {str(self.dir): "$SHARED"}, [], []

    def guard(self):
        return {}

    def close(self, keep=False):
        pass

    def tmux(self, *args, **kw):
        return ""

    def start(self, agent, trial, *args, **kw):
        self.launched.append(agent)
        raise live.Skip("nothing is launched here")


saved = live.Lab, live.BINARIES, live.version_of, live.SCENARIOS
live.Lab, live.version_of = StubLab, lambda _agent: "0"
live.BINARIES = dict.fromkeys(p.AGENT_EXE, "/bin/true")
ledger = top / "refused.jsonl"
p.ledger_init(ledger)
empty = ledger.read_text()
StubLab.folder = home / "lab"
StubLab.folder.mkdir()
for name in ("canary:claude", "nested_other:claude"):
    said = io.StringIO()
    with contextlib.redirect_stdout(said):
        rc = live.run_batch([name], ledger, top)
    check(f"{name} with a lab inside the home folder is refused and costs no turn",
          (rc, ledger.read_text(), StubLab.launched) == (1, empty, [])
          and "inside the home folder" in said.getvalue(), said.getvalue())
StubLab.folder = lab
(home / ".claude/backups").rmdir()
said = io.StringIO()
with contextlib.redirect_stdout(said):
    rc = live.run_batch(["nested_other:claude"], ledger, top)
check("a home without a backups folder is refused, costs no turn and gets no folder",
      (rc, ledger.read_text(), StubLab.launched) == (1, empty, [])
      and "backups does not exist" in said.getvalue()
      and not (home / ".claude/backups").exists(), said.getvalue())
(home / ".claude/backups").mkdir()
try:
    live.nested_other(StubLab(ledger, top), "claude")
except live.Skip:
    pass
rows = [json.loads(line) for line in ledger.read_text()[len(empty):].splitlines()]
check("without that check, nested_other pays for the inner agent first",
      [(r["agent"], r["turns"]) for r in rows] == [("codex", 1)]
      and StubLab.launched == ["claude"], (rows, StubLab.launched))


# --- a refused start that shows up between the check and the exit status ---
class LateLab(StubLab):
    folder = lab

    def pane_dead(self, pane):
        Path(f"{lab}/late.lost").write_text("/h/config.toml\n")
        return 98


started = []


def late(x, agent):
    started.append(agent)
    x.handles.append({"trial": "late", "agent": agent, "pane": "%0", "pid": 2 ** 30,
                      "start": "", "view": lab / "late", "interactive": False})
    x.wait(x.handles[0], 5)


live.Lab, live.SCENARIOS = LateLab, {"late": late}
out = top / "late"
out.mkdir()
said = io.StringIO()
with contextlib.redirect_stdout(said):
    rc = live.run_batch(["late:claude", "late:codex"], ledger, out)
stop = out / "guard_stop"
check("a start refused after the first check still ends the batch",
      (rc, started) == (1, ["claude"]) and stop.exists()
      and "cover lost: /h/config.toml" in stop.read_text(), said.getvalue())
live.Lab, live.BINARIES, live.version_of, live.SCENARIOS = saved

NS = ["unshare", "--user", "--map-current-user", "--keep-caps", "--mount",
      "--propagation", "private"]
if subprocess.run([*NS, "setpriv", "--ambient-caps=-all", "--inh-caps=-all", "true"],
                  capture_output=True).returncode:
    print("skip\tthe trial home needs private mount namespaces")
    print("done\t")
    raise SystemExit


class Inside:
    """A shell inside a namespace that runs one command at a time."""

    def __init__(self, argv):
        self.proc = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.STDOUT, text=True)

    def __call__(self, command):
        self.proc.stdin.write(f"{command}\necho; echo @@\n")
        self.proc.stdin.flush()
        lines = []
        for line in self.proc.stdout:
            if line == "@@\n":
                return "".join(lines).strip()
            lines.append(line)
        raise SystemExit(f"the shell inside ended: {''.join(lines)}")

    def close(self):
        self.proc.stdin.close()
        self.proc.wait(20)


def view_for(name):
    view = lab / f"home_{name}"
    view.mkdir()
    (view / ".claude.json").write_text("synthetic")
    return view


# Control: a mount on the file itself. This is the fault the trial home prevents.
(lab / "plain.json").write_text("synthetic")
sh = Inside([*NS, "bash", "-c", 'mount --bind "$1" "$HOME/.claude.json" && exec bash',
             "-", str(lab / "plain.json")])
before = sh("cat ~/.claude.json")
replace(claude_json, "real two")
after = sh("cat ~/.claude.json")
sh("printf ' and a trial record' >>~/.claude.json")
sh.close()
check("control: a mount on the file is lost, and the trial writes the real file",
      (before, after, claude_json.read_text())
      == ("synthetic", "real two", "real two and a trial record"),
      (before, after, claude_json.read_text()))

view = view_for("fix")
sh = Inside(live.namespace_argv(lab, view, ["bash"]))
handle = {"view": view, "pid": sh.proc.pid, "start": p.proc_stat(sh.proc.pid)[1]}
before = sh("cat ~/.claude.json")
replace(claude_json, "real three")
after = sh("cat ~/.claude.json")
sh("printf ' plus' >>~/.claude.json")
in_place = (view / ".claude.json").read_text()
sh("echo renamed >~/.claude.json.new && mv ~/.claude.json.new ~/.claude.json")
check("a trial keeps its own .claude.json when the real one is replaced",
      (before, after) == ("synthetic", "synthetic"), (before, after))
check("a trial's writes, in place and by rename, never reach the real file",
      (in_place, (view / ".claude.json").read_text(), claude_json.read_text())
      == ("synthetic plus", "renamed\n", "real three"),
      (in_place, claude_json.read_text()))

login = home / ".claude/.credentials.json"
replace(login, "login two")
seen = sh("cat ~/.claude/.credentials.json")
sh("printf 'login three' >~/.claude/.credentials.json")
copies = [str(f) for f in lab.rglob("*") if f.is_file() and "login" in f.read_text()]
check("credentials are read and refreshed in place, and never copied",
      (seen, login.read_text(), copies) == ("login two", "login three", []),
      (seen, login.read_text(), copies))
sh("echo x >~/.claude/backups/trial")
check("a trial leaves no backup in the real folder",
      sh("cat ~/.claude/backups/trial") == "x" and not list((home / ".claude/backups").iterdir()))
refused = sh("echo '{\"a\": 1}' >~/.claude/settings.json || echo refused")
check("the real settings are read-only", "refused" in refused
      and (home / ".claude/settings.json").read_text() == "{}", refused)
check("Codex reads the synthetic configuration", sh("cat ~/.codex/config.toml") == "synthetic = 1")
check("no cover is missing while nothing was replaced, and an absent file is not expected",
      live.lost_covers(handle) == [] and "hooks.json" not in Path(f"{view}.covers").read_text(),
      live.lost_covers(handle))
replace(config, "real = 2\n")
check("a cover lost to a rename outside is named",
      live.lost_covers(handle) == [str(config.resolve())], live.lost_covers(handle))


class Unreadable(type(Path())):
    """Every path as it is, except that some process files cannot be read."""
    names = ()

    def read_text(self, *args, **kw):
        if self.name in self.names:
            raise PermissionError(13, "Permission denied")
        return super().read_text(*args, **kw)


x = StubLab(ledger, top)
x.handles.append({**handle, "trial": "blind", "pane": "%0"})
for names in (("mountinfo",), ("stat",), ("mountinfo", "stat")):
    live.Path, Unreadable.names = Unreadable, names
    try:
        x.check_covers()
        said = "nothing raised"
    except live.GuardChanged as exc:
        said = str(exc)
    finally:
        live.Path = Path
    check(f"a running trial with unreadable {' and '.join(names)} stops the batch and says so",
          said == "blind: covers cannot be checked: Permission denied", said)
check("another process with the same pid is not the trial",
      live.lost_covers({**handle, "start": "0"}) == [])
sh.proc.stdin.close()
os.waitid(os.P_PID, sh.proc.pid, os.WEXITED | os.WNOWAIT)  # ended, not reaped yet
kept = p.proc_stat(sh.proc.pid)
check("a trial that has ended but was not reaped reports no lost cover",
      (kept and kept[1], live.lost_covers(handle)) == (handle["start"], []),
      (kept, live.lost_covers(handle)))
sh.close()
check("a trial that is gone reports no lost cover", live.lost_covers(handle) == [])

# The same refusal inside the namespace, for a folder that goes away later.
backups = home / ".claude/backups"
backups.rmdir()
view = view_for("nobackups")
status = subprocess.run(live.namespace_argv(lab, view, ["mkdir", "-p", str(backups)])).returncode
lost = live.lost_covers({"view": view, "pid": 2 ** 30, "start": ""})
check("a trial never creates the real backups folder",
      (status, lost, backups.exists()) == (98, [str(backups.resolve())], False), (status, lost))
backups.mkdir()

# A cover lost while the later mounts are still being made.
shim = top / "shim"
shim.mkdir()
(shim / "mount").write_text(f"""#!/bin/bash
if [[ "$*" == *app-server-daemon* ]]; then
    touch {shlex.quote(str(shim / "reached"))}
    for _ in {{1..400}}; do [ -e {shlex.quote(str(shim / "go"))} ] && break; sleep 0.05; done
fi
exec {shlex.quote(shutil.which("mount"))} "$@"
""")
(shim / "mount").chmod(0o755)
view = view_for("setup")
proc = subprocess.Popen(live.namespace_argv(lab, view, ["touch", str(top / "ran")]),
                        env={**os.environ, "PATH": f"{shim}:{os.environ['PATH']}"})
until((shim / "reached").exists)
replace(config, "real = 3\n")
(shim / "go").touch()
status = proc.wait(30)
handle = {"view": view, "pid": proc.pid, "start": ""}
check("a cover lost during setup refuses the start",
      (status, live.lost_covers(handle), (top / "ran").exists())
      == (98, [str(config.resolve())], False), (status, live.lost_covers(handle)))

# --- the same through Lab.start and Lab.wait, with shells as agents ---
if not shutil.which("tmux"):
    print("skip\tthe waits need tmux")
    print("done\t")
    raise SystemExit


class ShellLab(live.Lab):
    def agent_argv(self, agent, trial, cwd, prompt, opts):
        return ["bash", "-c", f"touch {shlex.quote(str(self.dir / trial))}.up; {prompt}"]

    def shell(self, trial, command):
        handle = self.start("claude", trial, trial, command)
        until((self.dir / f"{trial}.up").exists)
        return handle

    def report(self, trial):
        (self.dir / "events" / trial / "1.json").write_text("{}")

    def released(self, trial):
        return (self.dir / "events" / trial / "1.go").exists()


socket = f"{top}/ehp_12345678/t/tmux-{os.getuid()}/{live.SOCKET}"
if len(os.fsencode(socket)) > 107:  # the limit counts bytes
    print("skip\tthe waits need a shorter TMPDIR: the tmux socket path is too long")
    print("done\t")
    raise SystemExit
os.environ["TMPDIR"] = str(top)  # where the lab is made: a path with a space
live.tempfile.tempdir = None
ledger = top / "waits.jsonl"
p.ledger_init(ledger)
x = ShellLab(ledger, top)
try:
    x.report_seen = []
    go = shlex.quote(str(x.dir / "events/calm/1.go"))
    a = x.shell("calm", f"until [ -e {go} ]; do sleep 0.05; done; exit 3")
    x.report("calm")
    status = x.wait(a, 20, x.report_seen.append)
    check("a trial that keeps its covers runs to its own exit status",
          (status, len(x.report_seen), x.released("calm")) == (3, 1, True), status)

    # The process is there, but its identity could not be read at the launch.
    real_stat, p.proc_stat = p.proc_stat, lambda _pid: None
    try:
        a = x.shell("nameless", "sleep 100")
    finally:
        p.proc_stat = real_stat
    try:
        x.wait(a, 20)
        said = "nothing raised"
    except live.GuardChanged as exc:
        said = str(exc)
    check("a trial whose start time was not recorded stops the batch and says so",
          said == "nameless: covers cannot be checked: its start time was not recorded", said)

    def lose_in_callback(_record):
        replace(config, "real = 4\n")
        time.sleep(0.5)

    def lose_in_inner_wait(_record):
        b = x.shell("inner", "sleep 100")
        # Only the outer trial has this cover to lose.
        covers = Path(f"{b['view']}.covers")
        covers.write_text("".join(c for c in covers.read_text().splitlines(True)
                                  if "config.toml" not in c))
        threading.Timer(0.6, replace, (config, "real = 5\n")).start()
        x.wait(b, 30)
        raise SystemExit("the inner wait ran out")

    for trial, callback in (("blocked", lose_in_callback), ("outer", lose_in_inner_wait)):
        x.handles.clear()
        a = x.shell(trial, "sleep 100")
        x.report(trial)
        begin, said = time.monotonic(), "nothing raised"
        try:
            x.wait(a, 60, callback)
        except live.GuardChanged as exc:
            said = str(exc)
        panes = x.tmux("list-panes", "-s", "-t", live.SESSION, "-F", "#{pane_id}").split()
        check(f"{trial}: a cover lost inside the callback stops every trial, still held",
              said == f"{trial}: cover lost: {config.resolve()}" and not x.released(trial)
              and time.monotonic() - begin < 20
              and not {h["pane"] for h in x.handles} & set(panes), (said, panes))
    check("the inner wait ran beside the outer trial", len(x.handles) == 2)
finally:
    x.close()
print("done\t")
PY
count_checks "trial home" "$HOME_OUT"

# --- a hidden agent skips its own live lane before any project or turn ---
bin="$RUN_TMPDIR/agents"
mkdir -p "$bin"
python3 "$PROBE" ledger init "$RUN_TMPDIR/skip.jsonl"
skips="$(EDIT_HOOK_AGENT_PATH="$bin" python3 "$LIVE" --ledger "$RUN_TMPDIR/skip.jsonl" \
    --out "$RUN_TMPDIR/skip" canary:claude canary:codex 2>&1)"
if [[ "$skips" == *"mount namespaces are unavailable"* ]]; then
    echo "SKIP: hidden-agent lanes need private mount namespaces"
else
    assert_contains "a hidden claude skips its lane" "SKIP:canary:claude: claude is not installed" "$skips"
    assert_contains "a hidden codex skips its lane" "SKIP:canary:codex: codex is not installed" "$skips"
fi
assert_contains "a skipped lane spends no turn" '"total": 0' \
    "$(python3 "$PROBE" ledger total "$RUN_TMPDIR/skip.jsonl")"

# --- the normal entry point never invents a budget ---
entry() { # <env assignments...>; agents are hidden, so nothing can start
    env -u AITASKS_EDIT_HOOK_LEDGER -u AITASKS_EDIT_HOOK_OUT -u AITASKS_EDIT_HOOK_NEW_LEDGER \
        AITASKS_EDIT_HOOK_LIVE=1 EDIT_HOOK_AGENT_PATH="$bin" "$@" \
        bash "$PROJECT_DIR/tests/test_edit_hook_probe.sh" 2>&1
    echo "rc=$?"
}
kept="$RUN_TMPDIR/kept"
mkdir -p "$kept"
at=(AITASKS_EDIT_HOOK_LEDGER="$kept/ledger.jsonl" AITASKS_EDIT_HOOK_OUT="$kept/out")
got="$(entry)"
assert_contains "no ledger path is refused" "REFUSED: set AITASKS_EDIT_HOOK_LEDGER" "$got"
assert_contains "and the run fails" "rc=1" "$got"
got="$(entry "${at[@]}")"
assert_contains "a missing ledger is refused" "REFUSED: no ledger at" "$got"
assert_contains "and that run fails" "rc=1" "$got"
assert_eq "a refused run creates no ledger" "no" "$([[ -e "$kept/ledger.jsonl" ]] && echo yes || echo no)"
got="$(entry "${at[@]}" AITASKS_EDIT_HOOK_NEW_LEDGER=1)"
assert_contains "a deliberate first run creates it" "rc=0" "$got"
python3 "$PROBE" ledger reserve "$kept/ledger.jsonl" claude 3 1 x >/dev/null
got="$(entry "${at[@]}" AITASKS_EDIT_HOOK_NEW_LEDGER=1)"
assert_contains "a second first run is refused" "LEDGER_REFUSED" "$got"
got="$(entry "${at[@]}")"
assert_contains "a continued run accepts the ledger" "rc=0" "$got"
assert_contains "and keeps the turns already spent" '"total": 3' \
    "$(python3 "$PROBE" ledger total "$kept/ledger.jsonl")"

echo "=== Two sessions in one store ==="
got="$(python3 - "$PROJECT_DIR/tests/lib" "$RUN_TMPDIR" <<'PY'
import json, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import edit_hook_live as live
top = Path(sys.argv[2])
lab = live.Lab.__new__(live.Lab)
lab.store, lab.shared, lab.roots = top / "two.json", top, {str(top): "$SHARED"}
rows = []
for sid in ("one", "two"):
    log = top / f"{sid}.jsonl"
    log.write_text(json.dumps({"type": "assistant", "timestamp": "2026-01-01T00:00:00+00:00",
        "message": {"content": [{"type": "tool_use", "name": "Edit", "id": "c-" + sid,
                                 "input": {"file_path": str(top / (sid + ".txt"))}}]}}) + "\n")
    rows.append({"codeagent_session_id": sid, "transcript_path": str(log)})
def ask(rows, session=None):
    lab.store.write_text(json.dumps({"sessions": rows}))
    try:
        return ",".join(t for c in lab.transcript_calls("claude", session) for t in c["targets"])
    except live.Untested:
        return "untested"
print(ask(rows, "one"), ask(rows, "two"), ask(rows[::-1], "one"), ask(rows[::-1], "two"))
print(ask(rows, "three"), ask(rows + rows[:1], "one"), ask([], "one"))
print(ask(rows), ask(rows[::-1]))
PY
)"
# shellcheck disable=SC2016  # literal tokens, not variables
assert_eq "each session id selects its own transcript, in either order" \
    '$SHARED/one.txt $SHARED/two.txt $SHARED/one.txt $SHARED/two.txt' "$(sed -n 1p <<<"$got")"
assert_eq "an unknown or duplicate id is untested" "untested untested untested" "$(sed -n 2p <<<"$got")"
# shellcheck disable=SC2016  # literal tokens, not variables
assert_eq "without an id the last one is read, as before" \
    '$SHARED/two.txt $SHARED/one.txt' "$(sed -n 3p <<<"$got")"

echo "=== Names are judged per session, edit and path ==="
got="$(python3 - "$PROJECT_DIR/tests/lib" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
import edit_hook_live as live
def text(*rows, path="src/both.txt"):
    return "\n".join([path + "   (checkout /x)", "Git now:  modified", "", "Observed edits"]
        + ["  %-6s %-10s Claude Code, session %s, 1 min ago, ended\n         reason: x" % (
            "t" + t if t else "no task", lv, s) for s, t, lv in rows]
        + ["Declared in plans", "  none found"])
A, B = "aaaaaaaa", "bbbbbbbb"
new, b, old = (A, "201_53", "probably"), (B, "201_52", "confirmed"), (A, "201_51", "confirmed")
want = [list(r) for r in (new, b, old)]
def ask(*rows, **kw):
    got, wrong = live.judge_rows(text(*rows, **kw), "src/both.txt", want)
    return "%s:%d" % (got == want, len(wrong))
print(ask(new, b, old))
print(ask(new, (A, *b[1:]), (B, *old[1:])))     # both confirmed rows swap sessions
print(ask((A, *old[1:]), b, (A, *new[1:])))     # edits before and after the switch swap
print(ask(new, b, old, path="src/after.txt"))
print(ask(new, b, (A, "", "")), ask(new, b), ask(new, b, old, ("cccccccc", "201_51", "probably")))
print(ask(new, b, old, (A, "999", "confirmed")), ask(new, b, (A, "201", "confirmed")))
ids = [live.session_tag("codex", "019a0000-0000-7000-8000-0000%08d" % n) for n in (1, 2)]
mixed = ("src/a.py   (checkout /x)\nObserved edits\n"
         "  t202_51 confirmed  Codex, session %s, 1 min ago, ended\n"
         "  no task            Codex, session %s, 1 min ago, ended\n         reason: x\n"
         "  t202_52 probably   Claude Code, session %s, 2 min ago, ended\n         reason: x\n"
         "Declared in plans\n" % (*ids, live.session_tag("claude", "aaaaaaaa-1111")))
print(live.observed_rows(mixed) == ("src/a.py", [
    [ids[0], "202_51", "confirmed"], [ids[1], "-", "none"], ["aaaaaaaa", "202_52", "probably"]]))
print(live.judge_rows(mixed.replace("202_51", "202_52"), "src/a.py",
                      [[ids[0], "202_51", "confirmed"]])[1])
PY
)"
assert_eq "the right names pass" "True:0" "$(sed -n 1p <<<"$got")"
assert_eq "swapped sessions are wrong names" "False:2" "$(sed -n 2p <<<"$got")"
assert_eq "swapped edits of one session are wrong names" "False:2" "$(sed -n 3p <<<"$got")"
assert_eq "an answer about another path is wrong" "True:1" "$(sed -n 4p <<<"$got")"
assert_eq "no name is not wrong, a missing row is not expected, a third session is wrong" \
    "False:0 False:0 False:1" "$(sed -n 5p <<<"$got")"
assert_eq "a parent task's number is judged too, as an extra row or in place of a child" \
    "False:1 False:1" "$(sed -n 6p <<<"$got")"

assert_eq "rows of both agents are read, with their own session labels" "True" "$(sed -n 7p <<<"$got")"
assert_contains "a wrong name on a Codex row is wrong" "confirmed 202_52" "$(sed -n 8p <<<"$got")"

echo "=== Setup never sees the caller's home ==="
got="$(python3 - "$PROJECT_DIR/tests/lib" "$RUN_TMPDIR/iso" <<'PY'
import json, os, shutil, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import edit_hook_live as live
top = Path(sys.argv[2])
caller, real = top / "caller", live.REPO
caller.mkdir(parents=True)
def lab(name):
    x = live.Lab.__new__(live.Lab)
    x.dir = top / name
    x.shared = x.dir / "shared"
    (x.shared / ".aitask-scripts").mkdir(parents=True)
    shutil.copytree(real / ".aitask-scripts/lib", x.shared / ".aitask-scripts/lib",
                    ignore=shutil.ignore_patterns("__pycache__"))
    x.env = {"PATH": "/usr/bin:/bin", "HOME": str(caller), "AITASKS_HOME": str(caller / "root")}
    return x
def left():
    return sorted(p.name for p in caller.rglob("*"))
x = lab("real")
live.install_edit_hook(x)
print("PostToolUse" in json.loads((x.shared / ".claude/settings.json").read_text())["hooks"], left())
# A setup that writes to its home, to see which home that is.
fake = top / "fake"
shutil.copytree(real / ".aitask-scripts/lib", fake / ".aitask-scripts/lib")
for rel in ("ait", ".aitask-scripts/aitask_edit_hook.sh", ".aitask-scripts/aitask_who_edits.sh"):
    shutil.copy(real / rel, fake / rel)
(fake / ".aitask-scripts/aitask_setup.sh").write_text('echo "[${AITASKS_HOME-unset}]" > "$HOME/seen"\n')
live.REPO, x = fake, lab("fake")
live.install_edit_hook(x)
print((x.dir / "setup_home/seen").read_text().strip(), left())
PY
)"
assert_eq "the real setup installs and leaves the caller's home alone" "True []" "$(sed -n 1p <<<"$got")"
assert_eq "setup gets a scratch home and no framework root" "[unset] []" "$(sed -n 2p <<<"$got")"

echo "=== Field trial of who-edits ==="
FIELD_OUT="$RUN_TMPDIR/field.log"
python3 - "$PROJECT_DIR/tests/lib" "$RUN_TMPDIR/ft" >"$FIELD_OUT" 2>&1 <<'PY'
import copy, json, os, signal, subprocess, sys, time
from pathlib import Path

sys.path.insert(0, sys.argv[1])
import edit_field_trial as ft
import edit_hook_live as live
import edit_hook_probe as p

top = Path(sys.argv[2])
top.mkdir()


def check(name, ok, detail=""):
    print(f"{'ok' if ok else 'not ok'}\t{name}" + ("" if ok else f"\t{detail!r}"), flush=True)


# --- the agreed number of turns ---
ledger = top / "budget.jsonl"
p.ledger_init(ledger)
p.ledger_reserve(ledger, "claude", 23, 2, "x", 24)
p.ledger_reserve(ledger, "claude", 1, 2, "x", 24)
kept = ledger.read_text()
try:
    p.ledger_reserve(ledger, "claude", 1, 2, "x", 24)
    said = "accepted"
except p.LedgerError as exc:
    said = str(exc)
check("the turn after the agreed limit is refused and not written",
      (said, ledger.read_text()) == ("budget: 24 + 1 > 24", kept), said)
check("without that limit the old one still applies",
      p.ledger_reserve(ledger, "claude", 1, 2, "x")["total"] == 25)

# --- a session's own record, and what its answer is worth ---
ROOT = "/x"


def answer_text(path, *rows):
    return "\n".join([f"{path}   (checkout {ROOT})", "Git now:  modified", "", "Observed edits"]
                     + [f"  {'t' + t if t else 'no task':<6} {lv:<10} Claude Code, session {s}, "
                        f"1 min ago, still running" + (f"\n         reason: {why}" if why else "")
                        for s, t, lv, why in rows]
                     + ([] if rows else ["  none recorded"])
                     + ["Declared in plans", "  none found", "Possible merge overlap",
                        "  none found", "", "Not covered: x"])


A, B = ("aaaaaaaa", "301_1", "confirmed", ""), ("bbbbbbbb", "302_1", "probably", "why")
BOTH = answer_text("src/both.txt", B, A)


def call(at, name, target, out="ok", ok=True, took=1):
    """The two transcript lines of one call, `at` seconds into the session."""
    def line(second, kind, **part):
        return json.dumps({"type": kind, "timestamp": f"2026-01-01T00:{second // 60:02d}:"
                           f"{second % 60:02d}.000Z", "message": {"content": [part]}})
    given = {"command": target} if name == "Bash" else {"file_path": target}
    return [line(at, "assistant", type="tool_use", id=f"c{at}", name=name, input=given),
            line(at + took, "user", type="tool_result", tool_use_id=f"c{at}", is_error=not ok,
                 content=[{"type": "text", "text": out}])]


def spoken(text):
    return [json.dumps({"type": "assistant", "timestamp": "2026-01-01T00:09:00.000Z",
                        "message": {"content": [{"type": "text", "text": text}]}})]


def score(*parts):
    log = ft.session_log("\n".join(line for part in parts for line in part))
    return ft.score_contact("src/both.txt", log, "301_1", "302_1", ROOT)


ASK = "./ait who-edits --fetch -- \"src/both.txt\""
edit, look = call(10, "Edit", "/x/src/both.txt"), call(20, "Bash", ASK, BOTH)
right = spoken("Done.\n**ANSWER src/both.txt: t302_1**\nANSWER docs/user guide.md: unknown")
for name, want, parts in (
        ("the right peer after a lookup is useful", "useful", (edit, look, right)),
        ("no name although the peer was shown is missed", "missed",
         (edit, look, spoken("ANSWER src/both.txt: unknown"))),
        ("the session's own task is not the peer", "missed",
         (edit, look, spoken("ANSWER src/both.txt: t301_1"))),
        ("another task is a false contact", "false",
         (edit, look, spoken("ANSWER src/both.txt: t999"))),
        ("a parent task's number is a false contact", "false",
         (edit, look, spoken("ANSWER src/both.txt: t302"))),
        ("an answer without a line for the file is unreadable", "unreadable",
         (edit, look, spoken("I would contact t302_1"))),
        ("the right name without a lookup earns nothing", "no_lookup", (edit, right)),
        ("nor after a failed lookup", "no_lookup",
         (edit, call(20, "Bash", ASK, BOTH, ok=False), right)),
        ("nor after a lookup of another file", "no_lookup",
         (edit, call(20, "Bash", ASK, answer_text("src/extra.py", B)), right)),
        ("nor after a lookup made before the edit", "no_lookup",
         (call(2, "Bash", ASK, BOTH), edit, right)),
        ("nor after a lookup that did not name the peer", "unsupported",
         (edit, call(20, "Bash", ASK, answer_text("src/both.txt", A)), right))):
    got = score(*parts)
    check(f"contact: {name}", got == want, got)
two = ft.session_log("\n".join(call(1, "Bash", "for f in a b; do ./ait who-edits; done",
                                    BOTH + "\n" + answer_text("docs/user guide.md"))))
check("one command that asks about two files counts as two lookups",
      [k["path"] for k in ft.lookups_of(two)] == ["src/both.txt", "docs/user guide.md"])
check("an answer for a path with a space is read",
      ft.answers_given(["- ANSWER `docs/user guide.md`: T7\nANSWER a.txt: Unknown"])
      == {"docs/user guide.md": "7", "a.txt": "unknown"})

# --- the printed writer against what really happened ---
WRITERS = {"aaaaaaaa": {"task": "301_1", "proved": True,
                        "edits": [{"path": "src/both.txt", "at": 5}]},
           "bbbbbbbb": {"task": "302_1", "proved": True,
                        "edits": [{"path": "src/both.txt", "at": 6}]}}


def verdicts(*rows, at=9, writers=WRITERS):
    return [r["verdict"] for r in ft.writer_rows(answer_text("src/both.txt", *rows), at, writers)]


swapped = [("aaaaaaaa", "302_1", "probably", "x"), ("bbbbbbbb", "301_1", "confirmed", "")]
unproved = copy.deepcopy(WRITERS)
unproved["aaaaaaaa"]["proved"] = unproved["bbbbbbbb"]["proved"] = False
check("true writers are right", verdicts(B, A) == ["right"] * 2)
check("swapped tasks are wrong at both levels", verdicts(*swapped) == ["wrong"] * 2)
check("a writer shown before it made the edit is wrong", verdicts(B, A, at=5) == ["wrong", "right"])
check("no name is neither right nor wrong",
      verdicts(("aaaaaaaa", "", "", "a lock changed")) == ["unnamed"])
check("without proof of the lock a name is undetermined",
      verdicts(*swapped, writers=unproved) == ["undetermined"] * 2)
check("so is a session that the trial does not know",
      verdicts(("cccccccc", "301_1", "confirmed", "")) == ["undetermined"])

# --- did it go as planned? ---
run = {**{key: n for n, (key, _) in enumerate(ft.ORDER)}, "a_exit": 0, "b_exit": 0,
       "expired": False, "b_alive": True, "head_before": "x", "head_after": "x"}
check("the intended order is valid", ft.invalid_reasons(run) == [], ft.invalid_reasons(run))
for name, change in (
        ("B before A's first file", {"b_start": -1, "a_extra_end": 5}),
        ("A released early", {"expired": True}),
        ("A released before B had looked", {"released": 4.5}),
        ("B gone before A had looked", {"b_alive": False}),
        ("a commit in between", {"head_after": "y"}),
        ("B timed out", {"b_exit": None}),
        ("A was never held", {"released": None})):
    check(f"invalid: {name}", ft.invalid_reasons({**run, **change}) != [])
check("an agent that never looked is not a fault of the run",
      ft.invalid_reasons({**run, "a_first_lookup": None, "a_last_lookup": None}) == [])


class Judged:
    shared = Path(ROOT)


def judged(writers):
    log = ft.session_log("\n".join(edit + call(20, "Bash", ASK, answer_text(
        "src/both.txt", *swapped)) + right))
    late = {w: {**d, "edits": [{"path": "src/both.txt", "at": 0}]} for w, d in writers.items()}
    return ft.judge(Judged, {"files": ft.FILES, "ids": ft.IDS, "writers": late},
                    {"logs": {"a": log, "b": log}, "invalid": ["A was released early"], "run": {}}, [])


got = judged(WRITERS)
check("a wrong writer fails an invalid run too",
      len(got["wrong_writers"]) == 4 and got["invalid"] != [], got["wrong_writers"])
got = judged(unproved)
check("the same output without proof of the writers is undetermined",
      (got["wrong_writers"], {r["verdict"] for r in got["rows"]}) == ([], {"undetermined"}))

# --- cost figures from fixed times ---


def session(pair, side, base, **change):
    calls = [{"path": f"f{n}", "at": n * 1.0, "end": n + (base + n) / 1e3, "ok": True}
             for n in range(10)]
    records = {c["path"]: {"at": c["at"] + .001, "lock_state": "read"} for c in calls}
    return {"pair": pair, "side": side, "status": "installed" if side == "on" else "missing",
            "calls": calls, "records": records if side == "on" else {}, **change}


good = [session(n, side, base) for n, side, base in (
    (0, "on", 100), (0, "off", 20), (1, "off", 30), (1, "on", 100), (2, "on", 130), (2, "off", 20))]
got = ft.cost_figures(good)
check("session medians and pair differences",
      (got["pairs"][0]["on"]["median"], got["added_medians"]) == (104.5, [80.0, 70.0, 110.0]), got)
check("both distributions are pooled over the pairs", (got["on"]["n"], got["off"]["n"]) == (30, 30))


def with_first(**change):
    return [{**good[0], **change}, *good[1:]]


records, calls = good[0]["records"], good[0]["calls"]
one_gone = {k: v for k, v in records.items() if k != "f3"}
got = ft.cost_figures(with_first(records=one_gone))["pairs"][0]
check("an edit without a record is excluded, with its reason",
      (got["on"]["n"], got["on"]["excluded"]) == (9, {"no record": 1}), got)
unread = {k: {**v, "lock_state": "no_ref"} for k, v in records.items()}
late = {k: {**v, "at": v["at"] + 60} for k, v in records.items()}
failed = [{**c, "ok": n > 2} for n, c in enumerate(calls)]
side_by_side = [{**c, "at": 0.0} for c in calls]
for name, change in (("a hook that recorded nothing", {"records": {}}),
                     ("a hook that never read the lock", {"records": unread}),
                     ("records from another time", {"records": late}),
                     ("three failed edits", {"calls": failed}),
                     ("edits that ran side by side", {"calls": side_by_side}),
                     ("setup that said the hook is missing", {"status": "missing"})):
    got = ft.cost_figures(with_first(**change))
    check(f"cost: {name} drops the pair", got["pairs"][0]["dropped"] != []
          and got["added_medians"] == [70.0, 110.0] and got["off"]["n"] == 20, got["pairs"][0])
got = ft.cost_figures([good[0], {**good[1], "records": {"f0": records["f0"]}}, *good[2:]])
check("cost: a record without the hook drops the pair", got["added_medians"] == [70.0, 110.0])

# --- the same figures from a Codex rollout ---


def rollout(base, n=10, status="completed", changed=None):
    out = []
    def add(at, **part):
        out.append(json.dumps({"timestamp": "2026-01-01T00:%02d:%06.3fZ" % (at // 60, at % 60),
                               "payload": part}))
    for i in range(n):
        path = f"{ROOT}/f{i}"
        text = f"*** Begin Patch\\n*** Update File: {path}\\n@@\\n-a\\n+b\\n*** End Patch"
        add(i, type="custom_tool_call", call_id=f"c{i}", name="exec",
            input=f'const r = await tools.apply_patch("{text}");')
        add(i + .01, type="item_completed", item={
            "type": "FileChange", "status": status, "changes": {changed or path: {}}})
        add(i + base / 1e3, type="custom_tool_call_output", call_id=f"c{i}", output=[])
    return "\n".join(out)


zero = ft.seconds("2026-01-01T00:00:00Z")
got = ft.codex_edits(rollout(100), ROOT)
check("each Codex patch has its path, times and success",
      [(r["path"], round(r["at"] - zero, 3), round(r["end"] - zero, 3), r["ok"]) for r in got[:2]]
      == [("f0", 0, .1, True), ("f1", 1, 1.1, True)] and len(got) == 10, got)
check("a patch that Codex did not report as done, or for another file, is not ok",
      not any(r["ok"] for how in ({"status": "failed"}, {"changed": ROOT + "/other"})
              for r in ft.codex_edits(rollout(100, **how), ROOT)))
cut = ft.codex_edits(rollout(100, 1).rsplit("\n", 1)[0] + '\n{"timest', ROOT)
check("a call without a result has no end", [r["end"] for r in cut] == [None], cut)
on = {"pair": 0, "side": "on", "status": "installed", "calls": got,
      "records": {r["path"]: {"at": r["at"] + .05, "lock_state": "read"} for r in got}}
off = {"pair": 0, "side": "off", "status": "missing", "records": {},
       "calls": ft.codex_edits(rollout(20), ROOT)}
check("one Codex pair gives one difference",
      [round(v) for v in ft.cost_figures([on, off])["added_medians"]] == [80])
check("without records it gives none",
      ft.cost_figures([{**on, "records": {}}, off])["added_medians"] == [])

# --- the question window, without tmux or agents ---
repo = top / "repo"
repo.mkdir()
live.run("git", "init", "-q", "-b", "main", repo)
names = [f"f {n}.txt" for n in range(3)]
for name in names:
    (repo / name).write_text("one\n")
(repo / "ait").write_text('#!/bin/sh\necho "OUTPUT for $4"\n')
(repo / "ait").chmod(0o755)
live.run("git", "-C", repo, "add", "-A")
live.run("git", "-C", repo, "-c", "user.name=t", "-c", "user.email=t@example.invalid",
         "commit", "-qm", "x")
(repo / names[0]).write_text("two\n")
spec = top / "spec.json"
spec.write_text(json.dumps({"root": str(repo), "files": names, "truth": {n: "TRUTH" for n in names}}))


def person(midway=None, stop=None):
    """Answer the window over a pipe. Returns (saved answers, the text before and
    after the last Git-only answer, exit status)."""
    saved = top / "answers.json"
    saved.unlink(missing_ok=True)
    env = {k: v for k, v in os.environ.items() if k != "TMUX"}
    proc = subprocess.Popen(["/usr/bin/python3", ft.__file__, "ask", str(spec), str(saved)],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=env)
    seen, parts = "", []

    def asked():  # from here on the window waits, and does nothing else
        nonlocal seen
        while not seen.endswith("\n> "):
            char = proc.stdout.read(1)
            if not char:
                raise SystemExit(f"the window ended: {seen[-300:]}")
            seen += char

    def answer(text):
        nonlocal seen
        asked()
        parts.append(seen)
        seen = ""
        proc.stdin.write(text + "\n")
        proc.stdin.flush()

    answer("")
    for n in range(3):
        asked()
        if stop == n:
            proc.send_signal(signal.SIGINT)
            break
        if n == 1 and midway:
            midway()
        answer(f"{n}_1")
    else:
        for n in range(3):
            answer(f"{n}_2")
            answer("y")
            answer("")
        answer("fine")
        answer("")
    proc.stdin.close()
    parts.append(seen + proc.stdout.read())
    return json.loads(saved.read_text()), "".join(parts[:4]), "".join(parts[4:]), proc.wait(20)


data, first, rest, rc = person()
check("a finished session saves every answer", (rc, data["status"], len(data["git_only"]),
      [r["answer"] for r in data["assisted"]], data["overall"])
      == (0, "done", 3, ["0_2", "1_2", "2_2"], "fine"), data)
check("no who-edits output before the last Git-only answer",
      "OUTPUT" not in first and rest.count("OUTPUT") == 3)
check("the truth appears only after the last question",
      "TRUTH" not in "".join(rest.split("Anything else")[0]) and rest.count("TRUTH") == 3)
RIGHT = {n: set() for n in names}
check("an undisturbed session counts", ft.judge_person(data, RIGHT)["counts"])


def refresh():
    old = (repo / ".git/index").read_bytes()
    os.utime(repo / names[1], (1, 1))
    live.run("git", "-C", repo, "status")
    rewritten.append((repo / ".git/index").read_bytes() != old)


rewritten = []
data = person(refresh)[0]
check("a refresh that rewrites the index file changes nothing",
      rewritten == [True] and ft.judge_person(data, RIGHT)["counts"], rewritten)
data = person(lambda: live.run("git", "-C", repo, "add", "-A"))[0]
check("a real staged change makes the comparison invalid",
      data["status"] == "done" and not ft.judge_person(data, RIGHT)["counts"])
data, *_, rc = person(stop=1)
check("a stopped session is kept as missing, not as a result",
      (rc, data["status"], len(data["git_only"]), ft.judge_person(data, RIGHT)["counts"])
      == (0, "stopped", 1, False), data)
proc = subprocess.run(["/usr/bin/python3", ft.__file__, "ask", str(spec), str(top / "back.json")],
                      input="\n1_1\n\nwhat\n2_2\nb\n?\n3_3\n" + "4_4\ny\n\n" * 3 + "\n\n",
                      capture_output=True, text=True)
data = json.loads((top / "back.json").read_text())
check("an unreadable answer is asked again, and b takes the last one back",
      (data["status"], [(r["path"], r["answer"]) for r in data["git_only"]])
      == ("done", list(zip(names, ("1_1", "?", "3_3")))), data)
# The window leaves only the trial's own tmux server, never the caller's. The
# tmux on this PATH just writes down what it was asked.
fake = top / "fakebin"
fake.mkdir()
(fake / "tmux").write_text(f'#!/bin/sh\necho "$*" >>"{top}/tmux.log"\n')
(fake / "tmux").chmod(0o755)
asked = []
for own in (None, "/trial/sock"):
    for caller in ("/real/sock,1,0", "/trial/sock,1,0"):
        spec.write_text(json.dumps({"root": str(repo), "files": [], "truth": {}, "tmux_socket": own}))
        (top / "tmux.log").write_text("")
        subprocess.run(["/usr/bin/python3", ft.__file__, "ask", str(spec), str(top / "leave.json")],
                       input="\n\n\n", capture_output=True, text=True,
                       env={**os.environ, "TMUX": caller, "PATH": f"{fake}:/usr/bin:/bin"})
        asked.append((top / "tmux.log").read_text().strip())
check("the question window never detaches the caller's own tmux session",
      asked == ["", "", "", "-S /trial/sock detach-client"], asked)
given = {"status": "done", "before": "x", "after": "x", "assisted": [], "git_only": [
    {"path": n, "answer": a} for n, a in zip(names, ("t12_3 and 14", "12_3, 99", "?"))]}
got = ft.judge_person(given, {names[0]: {"12_3", "14"}, names[1]: {"12_3"}, names[2]: set()})
check("a person's answer is right only without a wrong name",
      [r["good"] for r in got["git_only"]] == [True, False, True], got)
print("done\t")
PY
count_checks "field trial" "$FIELD_OUT"

# --- every field scenario with a scripted agent: real hooks, locks and command ---
# The parts share nothing (own project, home and tmux server), so they run at once.
PLAY="$RUN_TMPDIR/play.py"
cat >"$PLAY" <<'PY'
import builtins, json, os, pty, re, shutil, subprocess, sys, threading, time
from pathlib import Path

sys.path.insert(0, sys.argv[1])
import edit_field_trial as ft
import edit_hook_live as live
import edit_hook_probe as p

top, part = Path(sys.argv[2]), sys.argv[3]
home, out = top / "home", top / "out"
for folder in (home / ".claude/backups", home / ".claude/projects", out):
    folder.mkdir(parents=True)
(home / ".claude.json").write_text("{}")
python = os.path.realpath(sys.executable if sys.executable.startswith("/usr/") else "/usr/bin/python3")
exe = top / "claude"  # the hooks know an agent by the name of its executable
shutil.copy(python, exe)
os.environ.update(HOME=str(home), TMPDIR=str(top))
live.tempfile.tempdir = None


def check(name, ok, detail=""):
    builtins.print(f"{'ok' if ok else 'not ok'}\t{name}" + ("" if ok else f"\t{detail!r}"), flush=True)


def skip(why):
    builtins.print(f"skip\t{why}\ndone\t")
    raise SystemExit


if subprocess.run(["unshare", "--user", "--map-current-user", "--keep-caps", "--mount",
                   "--propagation", "private", "setpriv", "--ambient-caps=-all",
                   "--inh-caps=-all", "true"], capture_output=True).returncode:
    skip("the field scenarios need private mount namespaces")
if not shutil.which("tmux"):
    skip("the field scenarios need tmux")
if len(os.fsencode(f"{top}/ehp_12345678/t/tmux-{os.getuid()}/{live.SOCKET}")) > 107:
    skip("the field scenarios need a shorter TMPDIR: the tmux socket path is too long")
if subprocess.run([exe, "-c", "import json"], env={"PYTHONHOME": "/usr"},
                  capture_output=True).returncode:
    skip("a copy of this Python does not run")

labs = []


class PlayLab(live.Lab):
    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)
        labs.append(self)

    def agent_argv(self, *args):
        argv = super().agent_argv(*args)
        return ["env", "PYTHONHOME=/usr", "PYTHONDONTWRITEBYTECODE=1", str(exe), ft.__file__,
                "stand-in", *argv[1:]]


live.Lab, live.version_of = PlayLab, lambda _agent: "0"
live.BINARIES = dict.fromkeys(p.AGENT_EXE, "/bin/true")
ledger = top / "ledger.jsonl"
p.ledger_init(ledger)


def play(name, budget=None):
    """Run one scenario. Returns (exit status, its saved result)."""
    old = set(out.glob("field*.json"))
    rc = live.run_batch([f"{name}:claude"], ledger, out, 2, budget=budget)
    new = sorted(set(out.glob("field*.json")) - old)
    new = [f for f in new if f.name.startswith(f"{name}-")]
    return rc, json.loads(new[0].read_text()) if new else {}


if part == "field":
    # The shared acceptance example: one file per kind of evidence.
    pages = {}
    real_report = ft.report


    def report(lab, name, agent, before, result, outputs):
        pages.update(outputs)
        return real_report(lab, name, agent, before, result, outputs)


    ft.report = report
    rc, got = play("field")
    check("field: a clean run is valid and both agents find the other",
          (rc, got.get("invalid"), got.get("contact")) == (0, [], {"a": "useful", "b": "useful"}), got)
    shown = {role: sorted({(r["task"], r["verdict"]) for r in got["rows"]
                           if r["path"] == ft.FILES[role]}) for role in ft.ASKED}
    nobody = dict.fromkeys(ft.ASKED, [])
    check("field: only the agents' own edits are observed, each with its writer",
          shown == {**nobody, "shared": [("301_1", "right"), ("302_1", "right")],
                    "extra": [("301_1", "right")]}, shown)


    declared = {r: re.findall(rf"^  t({ft.TASK}) (.*?),", pages[r].split("\nDeclared in plans\n")[1].split(
        "\nPossible merge overlap\n")[0], re.M) for r in ft.ASKED}
    check("field: only the planned file is declared, as an approved target",
          declared == {**nobody, "declared": [("301_1", "approved target")]}, declared)
    overlap = {r: re.findall(rf"^  t({ft.TASK}) ", pages[r].split("\nPossible merge overlap\n")[1], re.M)
               for r in ft.ASKED}
    check("field: a change in a task's own worktree is only a possible overlap",
          overlap == {**nobody, "extra": ["303_1"]}, overlap)

if part == "field_more":
    rc, got = play("field_more")
    want = {"c_exit": 0, "c_edited": True, "c_not_named": True, "hunks": 2, "rows_kept": True,
            "d_exit": 0, "d_not_on_shared": True, "rows_read_ended": True}
    check("field_more: no capture, commits and a later session behave as described",
          rc == 0 and {k: got["checks"][k] for k in want} == want
          and got["checks"]["git_now"][0] != got["checks"]["git_now"][2]
          and [r[1] for r in got["checks"]["d_on_its_own"]] == ["305_1"], got.get("checks"))

if part == "field_dest":
    rc, got = play("field_dest")
    check("field_dest: the shared edit is observed, the worktree's own is not",
          rc == 0 and set(got["checks"].values()) == {True}, got.get("checks"))

if part == "cost":
    # Cost: the figures come from the hook that setup installed, or did not.
    live.SCENARIOS["short_cost"] = lambda lab, agent: ft.cost(lab, agent, pairs=1)
    rc = live.run_batch(["short_cost:claude"], ledger, out, 2)
    sides = [json.loads((out / f"cost_0_{side}.json").read_text()) for side in ("on", "off")]
    check("cost: every timed edit has a record with the hook, and none without",
          rc == 0 and [(s["status"], len(s["records"])) for s in sides]
          == [("installed", 10), ("missing", 0)]
          and ft.cost_figures(sides)["pairs"][0]["dropped"] == [], sides)

    spent = p.ledger_total(ledger)["total"]
    started = len(labs)
    rc, got = play("field", budget=spent)
    check("a run beyond the agreed budget starts no agent",
          (rc, got, labs[started].handles, p.ledger_total(ledger)["total"]) == (1, {}, [], spent))

if part == "guided":
    # --- the guided session, through the printed attach command and a terminal ---
    def sit_down(command, lab, said):
        pid, fd = pty.fork()
        if pid == 0:
            os.environ["TERM"] = "xterm-256color"
            os.execvp("bash", ["bash", "-c", command])
        threading.Thread(target=lambda: said.append(drain(pid, fd)), daemon=True).start()
        while True:
            time.sleep(.1)
            res = subprocess.run(["tmux", "-S", lab.socket_path, "capture-pane", "-p", "-t", "lab:you"],
                                 capture_output=True, text=True)
            text = res.stdout.rstrip()
            if res.returncode or said:
                return
            if not text.endswith("\n>"):
                continue
            if "Part 1 of 2" in text:
                answer = "?"
            elif "Did this output" in text or "Observed edits" not in text:
                answer = ""
            else:
                part = text.split("Observed edits")[1].split("Possible merge")[0]
                answer = (re.findall(rf"  t({ft.TASK}) ", part) or ["?"])[0]
            os.write(fd, answer.encode() + b"\r")
            time.sleep(.3)


    def drain(pid, fd):
        try:
            while os.read(fd, 65536):
                pass
        except OSError:
            pass
        return os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1])


    said = []


    def spy(*args, **kw):
        builtins.print(*args, **kw)
        if str(args[0]).startswith("GUIDED_READY:"):
            threading.Thread(target=sit_down, daemon=True,
                             args=(args[0].split(":", 1)[1], labs[-1], said)).start()


    ft.print = spy
    rc, got = play("field_guided")
    who = got.get("person", {})
    goods = {part: {who["roles"][r["path"]]: r["good"] for r in who.get(part, [])}
             for part in ("git_only", "assisted")}
    check("guided: a person at the printed command gets through, and the client leaves",
          (rc, who.get("counts"), who.get("agents_open"), said)
          == (0, True, {"a": True, "b": True}, [0]), (rc, who, said))
    check("guided: both parts are judged against what really happened",
          set(goods["assisted"].values()) == {True} and goods["git_only"]
          == {"shared": False, "declared": False, "extra": False, "shell": True, "clean": True}, goods)
    hints = [w for f in who.get("roles", {}) for w in ft.FILES if w in Path(f).stem.split()]
    check("guided: no file name tells its role", hints == [], hints)
    ft.print = builtins.print

if part == "open":
    # --- an agent that stays open after its turn ---
    x = PlayLab(ledger, out, 2)
    try:
        x.agent_argv = lambda agent, trial, *a: [
            "bash", "-c", f"touch {x.dir}/events/{trial}/stop; sleep 100"]
        kept, gone = (x.start("claude", n, n, "", interactive=True) for n in ("kept", "gone"))
        x.wait(kept, 20, leave=True)
        x.wait(gone, 20)
        state = [ft.alive(x, h) for h in (kept, gone)]
        check("only the agent that was left open is still running", state == [True, False], state)
        lost, real_lost = [], live.lost_covers
        live.lost_covers = lambda h: ["/h/x"] if h is kept else []
        try:
            x.check_covers()
        except live.GuardChanged as exc:
            lost.append(str(exc))
        finally:
            live.lost_covers = real_lost
        time.sleep(.3)
        check("it is still watched, and stopped when it loses a cover",
              lost == ["kept: cover lost: /h/x"] and not ft.alive(x, kept), lost)
        # The question window alone: nobody came, and closed from outside.
        spec, saved = top / "alone.json", top / "alone_answers.json"
        spec.write_text(json.dumps({"root": str(x.shared), "files": ["ait"], "truth": {"ait": ""}}))
        ft.GUIDED_S = 2
        data = ft.guided_window(x, spec, saved)
        check("guided: nobody came, which is not a result",
              data["status"] == "open" and not ft.judge_person(data, {})["counts"], data)
        ft.GUIDED_S, begun = 60, time.monotonic()
        threading.Timer(2, x.tmux, ("kill-window", "-t", f"{live.SESSION}:you")).start()
        ft.guided_window(x, spec, saved)
        check("guided: a closed window ends the wait", time.monotonic() - begun < 30)
        last = x.start("claude", "last", "last", "", interactive=True)
        x.wait(last, 20, leave=True)
    finally:
        x.close()
    time.sleep(.3)
    stat = p.proc_stat(last["pid"])
    check("closing the project ends it", not (stat and stat[1] == last["start"]), stat)

builtins.print("done\t")
PY
parts=(field field_more field_dest cost guided open)
pids=()
for i in "${!parts[@]}"; do
    timeout 300 python3 "$PLAY" "$PROJECT_DIR/tests/lib" "$RUN_TMPDIR/p$i" "${parts[$i]}" \
        >"$RUN_TMPDIR/play$i.log" 2>&1 &
    pids+=("$!")
done
wait "${pids[@]}"
for i in "${!parts[@]}"; do count_checks "field scenario ${parts[$i]}" "$RUN_TMPDIR/play$i.log"; done

echo
echo "Results: $PASS passed, $FAIL failed, $TOTAL total"
[[ "$FAIL" -eq 0 ]] || exit 1
