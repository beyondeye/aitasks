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

PASS=0
FAIL=0
TOTAL=0

PROBE="$PROJECT_DIR/tests/lib/edit_hook_probe.py"
LIVE="$PROJECT_DIR/tests/lib/edit_hook_live.py"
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
    python3 "$LIVE" --ledger "$ledger" --out "$out" --wave "${AITASKS_EDIT_HOOK_WAVE:-1}" \
        "${runs[@]}"
    exit $?
fi

sync_isolate_git_config
export PYTHONDONTWRITEBYTECODE=1
# USER is read by the redaction check; a fixture must not name this user.
OFFLINE_OUT="$RUN_TMPDIR/offline.log"
python3 - "$PROJECT_DIR/tests/lib" "$DATA" "$RUN_TMPDIR" >"$OFFLINE_OUT" 2>&1 <<'PY'
import copy, json, os, re, shutil, subprocess, sys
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
        role = p.classify_root(main, str(lab.shared / "aiwork/t902_big"))
        check("destination: integration worktree", role == "integration", role)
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

echo
echo "Results: $PASS passed, $FAIL failed, $TOTAL total"
[[ "$FAIL" -eq 0 ]] || exit 1
