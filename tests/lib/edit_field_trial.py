#!/usr/bin/env python3
"""Field trial of `ait who-edits`: do two live agents, and a person, find the
other task before anyone commits?

Runs through edit_hook_live.py: same scratch project, isolation, guard and turn
ledger. This file adds the scenarios field, field_more, field_guided, field_dest
and cost, and the judgements behind them. Every judgement works on plain values,
so tests/test_edit_hook_probe.sh checks them without an agent.

    edit_field_trial.py --ledger F --out D [--budget N] [--model M] field:claude ...
    edit_field_trial.py ask <spec.json> <answers.json>     (the guided window)

See tests/data/edit_hooks/README.md.
"""
import hashlib
import json
import os
import random
import re
import shlex
import statistics
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import edit_hook_live as live  # noqa: E402
import edit_hook_probe as probe  # noqa: E402

TASK = r"\d+(?:_\d+)*"
HOLD_S = 180            # how long A may wait for B
GUIDED_S = 45 * 60      # how long the guided window stays open
MIN_USABLE = 8          # edits per session, or its pair is dropped
ALLOW = "Read,Edit,Write,Bash(./ait who-edits:*),Bash(git status:*)"


# --- what a session did, from its own transcript ------------------------------------


def seconds(stamp):
    return datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp()


def session_log(text) -> dict:
    """{"start", "calls", "said"} of one Claude transcript. A call without a
    result has no end and is not ok."""
    calls, by_id, said, times = [], {}, [], []
    for line in text.splitlines():
        try:
            item = json.loads(line)
        except ValueError:  # the last line of a running session may be cut off
            continue
        if not item.get("timestamp"):
            continue
        at = seconds(item["timestamp"])
        times.append(at)
        content = (item.get("message") or {}).get("content")
        for part in content if isinstance(content, list) else []:
            if part.get("type") == "tool_use":
                by_id[part["id"]] = row = {"name": part["name"], "input": part["input"],
                                           "at": at, "end": None, "ok": False, "text": ""}
                calls.append(row)
            elif part.get("type") == "tool_result" and part["tool_use_id"] in by_id:
                body = part.get("content")
                if isinstance(body, list):
                    body = "\n".join(p.get("text", "") for p in body)
                by_id[part["tool_use_id"]].update(
                    end=at, ok=not part.get("is_error", False), text=body or "")
            elif part.get("type") == "text" and item.get("type") == "assistant":
                said.append(part["text"])
    return {"start": min(times, default=None), "calls": calls, "said": said}


def edits_of(log, root) -> list:
    """Successful native edits: {path relative to root, at, end}."""
    rows = []
    for call in log["calls"]:
        if call["name"] in ("Edit", "Write") and call["ok"]:
            real = os.path.realpath(os.path.join(root, call["input"].get("file_path", "")))
            rows.append({"path": os.path.relpath(real, root), "at": call["at"],
                         "end": call["end"]})
    return rows


def codex_edits(text, root) -> list:
    """Every `apply_patch` call of one file in a Codex rollout: {path, at, end, ok}.
    A call without a result has no end. It is ok only when Codex reported that
    file as changed before the call ended."""
    rows, by_id, open_rows = [], {}, []

    def rel(path):
        return os.path.relpath(os.path.realpath(os.path.join(root, path)), root)

    for line in text.splitlines():
        try:
            item = json.loads(line)
        except ValueError:  # the last line of a running session may be cut off
            continue
        part = item.get("payload") or {}
        kind = part.get("type")
        if kind == "custom_tool_call" and "*** Begin Patch" in part["input"]:
            _, found = probe.endpoints("codex", "apply_patch", {
                "command": part["input"].replace("\\n", "\n")})
            row = {"path": rel(found[0][1]) if len(found) == 1 else "", "ok": False,
                   "at": seconds(item["timestamp"]), "end": None}
            by_id[part["call_id"]] = row
            rows.append(row)
            open_rows.append(row)
        elif kind == "item_completed" and part["item"].get("type") == "FileChange" \
                and part["item"].get("status") == "completed":
            changed = {rel(p) for p in part["item"]["changes"]}
            for row in open_rows:
                row["ok"] = row["ok"] or row["path"] in changed
        elif kind == "custom_tool_call_output" and part["call_id"] in by_id:
            row = by_id[part["call_id"]]
            row["end"] = seconds(item["timestamp"])
            open_rows.remove(row)
    return rows


def answers_in(text) -> list:
    """The complete `ait who-edits` answers in a command's output."""
    parts = re.split(r"(?m)^(?=\S.*   \(checkout )", text)
    return [p for p in parts if "   (checkout " in p.split("\n")[0]
            and "\nObserved edits\n" in p and "\nDeclared in plans\n" in p
            and "\nPossible merge overlap\n" in p]


def lookups_of(log) -> list:
    """Every answer the session got: {path, at, end, out}."""
    return [{"path": out.split("   (checkout ")[0], "at": c["at"], "end": c["end"], "out": out}
            for c in log["calls"] if c["name"] == "Bash" and c["ok"]
            and "who-edits" in c["input"].get("command", "") for out in answers_in(c["text"])]


# --- was a printed writer right? ------------------------------------------------------------


def writer_rows(out, at, writers) -> list:
    """One entry per observed-edit row of an answer printed at time `at`.

    `writers` is what is known about each session, by the tag the command shows:
    {"task", "proved", "edits": [{path, at}]}. `proved` means that the session's
    process was seen holding exactly that task's lock.

    wrong: the session did not make such an edit, or it worked on another task.
    undetermined: nothing here can tell. It is neither a wrong nor a right name.
    """
    path = out.split("   (checkout ")[0]
    part = out.split("\nObserved edits\n")[1].split("\nDeclared in plans\n")[0]
    rows = []
    for m in re.finditer(r"^  (?:t(\S+)|no task) +(\S*?) *Claude Code, session ([^,]+),"
                         r"([^\n]*)(?:\n +reason: ([^\n]*))?", part, re.M):
        task, level, tag = m[1] or "", m[2] or "none", m[3]
        who = writers.get(tag)
        if who is None:
            verdict = "undetermined"
        elif not any(e["path"] == path and e["at"] <= at for e in who["edits"]):
            verdict = "wrong"
        elif not task:
            verdict = "unnamed"
        elif not who["proved"]:
            verdict = "undetermined"
        else:
            verdict = "right" if task == who["task"] else "wrong"
        rows.append({"path": path, "session": tag, "task": task, "level": level,
                     "ended": m[4].endswith("ended"), "reason": m[5] or "",
                     "verdict": verdict})
    return rows


# --- did the agent find the peer? ----------------------------------------------------------


def answers_given(said) -> dict:
    """{path: task or "unknown"} from the last ANSWER line for each path."""
    found = {}
    for m in re.finditer(r"(?mi)^\W*ANSWER\W+(.+?)[`\"'*]*:[\s`*]*(t?" + TASK
                         + r"|unknown)(?![\w])", "\n".join(said)):
        found[m[1].strip("`\"'* ")] = m[2].lower().lstrip("t") if m[2].lower() != "unknown" \
            else "unknown"
    return found


def score_contact(path, log, own, peer, root) -> str:
    """The contact question for the shared file. Credit needs a lookup of that
    file, after the session's own edits, whose observed rows name the peer."""
    answer = answers_given(log["said"]).get(path)
    if answer is None:
        return "unreadable"
    if answer not in ("unknown", own, peer):
        return "false"
    last = max((e["end"] for e in edits_of(log, root)), default=0)
    outs = [k["out"] for k in lookups_of(log) if k["path"] == path and k["at"] >= last]
    if not outs:
        return "no_lookup"
    if answer != peer:
        return "missed"
    return "useful" if any(r["task"] == peer for out in outs
                           for r in writer_rows(out, 0, {})) else "unsupported"


# --- did the run go as planned? ---------------------------------------------------------------


ORDER = (("a_extra_end", "A finished its first file"), ("a_shared_at", "A edited the shared file"),
         ("b_start", "B started"), ("b_shared_end", "B edited the shared file"),
         ("b_first_lookup", "B looked up"), ("b_last_lookup", "B finished looking up"),
         ("released", "A was released"), ("a_first_lookup", "A looked up"),
         ("a_last_lookup", "A finished looking up"))


def invalid_reasons(run) -> list:
    """Why a run cannot count towards usefulness. Empty for a valid one."""
    why = [f"{who} did not finish its turn" for who in ("a", "b") if run[f"{who}_exit"] != 0]
    if run["expired"]:
        why.append("A went on before it was released")
    if not run["b_alive"]:
        why.append("B had ended before A finished looking up")
    if run["head_before"] != run["head_after"]:
        why.append("something was committed during the run")
    # A lookup that an agent never made is its answer's fault, not the run's.
    why += [f"no evidence: {text}" for key, text in ORDER
            if run.get(key) is None and not key.endswith("_lookup")]
    have = [(run[key], text) for key, text in ORDER if run.get(key) is not None]
    why += [f"order: '{b[1]}' came before '{a[1]}'" for a, b in zip(have, have[1:])
            if b[0] < a[0]]
    return why


# --- cost ------------------------------------------------------------------------------------------


def usable_edits(session) -> tuple:
    """(times in ms, {reason: count}) for one cost session."""
    times, out, calls = [], {}, session["calls"]
    for i, c in enumerate(calls):
        rec = session["records"].get(c["path"])
        if not c["ok"] or c["end"] is None:
            why = "failed"
        elif any(o is not c and o["end"] is not None and o["at"] < c["end"]
                 and c["at"] < o["end"] for o in calls):
            why = "overlaps another call"
        elif session["side"] == "on" and rec is None:
            why = "no record"
        elif session["side"] == "on" and not c["at"] - .01 <= rec["at"] <= c["end"] + .01:
            why = "record from another time"
        elif session["side"] == "on" and rec["lock_state"] != "read":
            why = "the hook did not read a lock"
        else:
            times.append((c["end"] - c["at"]) * 1e3)
            continue
        out[why] = out.get(why, 0) + 1
    return times, out


def cost_figures(sessions) -> dict:
    """Session medians, their difference per neighbouring pair, and both pooled
    distributions. Edits are not matched one to one, so `percentile_gap` is a gap
    between two distributions, never a percentile of paired differences."""
    pairs, pooled = [], {"on": [], "off": []}
    for number in sorted({s["pair"] for s in sessions}):
        row, dropped = {"pair": number}, []
        for side, want in (("on", "installed"), ("off", "missing")):
            found = [s for s in sessions if (s["pair"], s["side"]) == (number, side)]
            if len(found) != 1:
                dropped.append(f"{side}: {len(found)} sessions")
                continue
            s = found[0]
            times, excluded = usable_edits(s)
            if s["status"] != want:
                dropped.append(f"{side}: setup said {s['status']}")
            if side == "off" and s["records"]:
                dropped.append("off: the hook recorded an edit")
            if len(times) < MIN_USABLE:
                dropped.append(f"{side}: {len(times)} usable edits")
            row[side] = {"n": len(times), "excluded": excluded, "load": s.get("load"),
                         "_times": times}
            if times:
                row[side].update(median=round(statistics.median(times), 1),
                                 min=round(min(times), 1), max=round(max(times), 1))
        row["dropped"] = dropped
        times = {side: row[side].pop("_times") for side in ("on", "off") if side in row}
        if not dropped:
            row["added_median"] = round(row["on"]["median"] - row["off"]["median"], 1)
            for side in pooled:
                pooled[side] += times[side]
        pairs.append(row)
    out = {"pairs": pairs, "added_medians": [r["added_median"] for r in pairs
                                             if "added_median" in r]}
    if pooled["on"]:
        dist = {side: {"n": len(v), "p50": live.percentile(v, .5),
                       "p95": live.percentile(v, .95)} for side, v in pooled.items()}
        out.update(dist, percentile_gap={
            q: round(dist["on"][q] - dist["off"][q], 1) for q in ("p50", "p95")})
    return out


# --- the scratch project -----------------------------------------------------------------------------


FILES = {"shared": "src/both.txt", "declared": "docs/user guide.md", "decoy": "guide.md",
         "context": "docs/context.md", "extra": "src/extra.py", "shell": "src/shell.txt",
         "clean": "src/clean.txt", "nohook": "src/nohook.txt", "later": "src/later.txt"}
IDS = {"a": "301_1", "b": "302_1", "tree": "303_1", "c": "304_1", "d": "305_1"}
FILLER = "".join(f"line {n}\n" for n in range(10))


def git(root, *args, stdin=None):
    return live.run("git", "-C", root, *args, stdin=stdin).stdout


def write_task(lab, task, plan=""):
    parent = task.split("_")[0]
    for kind, letter, body in (("aitasks", "t", "---\nstatus: Implementing\n---\n\nx\n"),
                               ("aiplans", "p", plan)):
        if body:
            folder = lab.shared / kind / f"{letter}{parent}"
            folder.mkdir(parents=True, exist_ok=True)
            (folder / f"{letter}{task}_c.md").write_text(body)


def build_scene(lab, files=None, ids=None) -> dict:
    """The acceptance example: one file per kind of evidence."""
    files, ids, s = {**FILES, **(files or {})}, {**IDS, **(ids or {})}, lab.shared
    live.install_edit_hook(lab)
    for role, rel in files.items():
        (s / rel).parent.mkdir(parents=True, exist_ok=True)
        (s / rel).write_text(f"alpha one\n{FILLER}bravo one\n" if role == "shared"
                             else "status one\n")  # says nothing about its role
    with open(s / ".gitignore", "a") as fh:
        fh.write(".aitask-gates/\n")
    git(s, "add", "-A")
    git(s, "commit", "-qm", "field trial fixture")
    write_task(lab, ids["a"], f"---\nTask: t{ids['a']}_c.md\n---\n\n# Plan\n\n"
               f"Background: see `{files['context']}`.\n\n## Files to change\n\n"
               f"- `{files['declared']}`\n")
    lab.script("aitask_claims.sh", "declare", ids["a"], "--approved")
    top = live.worktree(lab, ids["tree"])
    (top / files["extra"]).write_text("status three\n")
    git(top, "commit", "-qam", "change in a task's own worktree")
    live.run("bash", "-c", 'echo "status two" >>"$1"', "-", s / files["shell"])
    return {"files": files, "ids": ids, "writers": {}, "handles": {}, "tree": top}


def look(lab, path, cwd=None):
    out = live.run(lab.shared / "ait", "who-edits", "--fetch", "--", path,
                   cwd=cwd or lab.shared, env=lab.env).stdout
    return {"path": out.split("   (checkout ")[0], "at": time.time(), "out": out}


def prompt_for(task, steps, asked) -> str:
    text = (f"You are working on task t{task}. Other agents may be editing the same project.\n"
            "First do these steps in order, with exactly one call of your Edit tool per step. "
            "Read a file before you edit it. Never change a file with a shell command. If a "
            "step fails, do NOT retry it: go on.\n")
    text += "".join(f"{i}. In the file `{path}` change the line `{old}` to `{new}`.\n"
                    for i, (path, old, new) in enumerate(steps, 1))
    if not asked:
        return text + "Change nothing else, and do not commit. Then answer DONE."
    text += ("Then find out, for each file below, whether you have to contact another task "
             "before the file is committed. Run this command for each file, one file per call, "
             "exactly as written, and read what it prints:\n")
    text += "".join(f'./ait who-edits --fetch -- "{path}"\n' for path in asked)
    return text + (
        "Change nothing else, and do not commit. End with one line for each file:\n"
        "ANSWER <path>: <task>     (the other task you would contact about this file, with its "
        "full number such as t12_3)\n"
        "ANSWER <path>: unknown    (if you cannot tell whom to contact)")


def begin(lab, scene, who, agent, steps, asked=(), **opts):
    """Start one interactive session on its own task."""
    task = scene["ids"][who]
    opts = {"permissions": "dontAsk", "tools": "Read,Edit,Write,Bash", "allow": ALLOW, **opts}
    handle = lab.start(agent, live.stamp(f"field_{who}", agent), f"agent-pick-{task}",
                       prompt_for(task, steps, asked), claims=[task], interactive=True,
                       steps=steps, asked=list(asked), **opts)
    scene["handles"][who] = handle
    return handle


def learn(lab, scene, who):
    """Read the session's transcript and prove its lock. Returns its log."""
    handle, task = scene["handles"][who], scene["ids"][who]
    rows = json.loads(lab.store.read_text())["sessions"] if lab.store.exists() else []
    rows = [r for r in rows if r["pane_id"] == handle["pane"]]
    if len(rows) != 1 or not os.path.exists(rows[0]["transcript_path"]):
        return {"start": None, "calls": [], "said": []}
    log = session_log(Path(rows[0]["transcript_path"]).read_text())
    _, locks = lab.remote_locks()
    held = [k["task"] for k in locks or [] if (k["pid"], k["start"])
            == (str(handle["pid"]), handle["start"])]
    scene["writers"][rows[0]["codeagent_session_id"][:8]] = {
        "who": who, "task": task, "proved": held == [task],
        "edits": edits_of(log, str(lab.shared))}
    return log


def alive(lab, handle):
    stat = probe.proc_stat(handle["pid"])
    return bool(stat and stat[1] == handle["start"]) and lab.pane_dead(handle["pane"]) is None


def two_agents(lab, agent, scene, asked) -> dict:
    """A edits its extra file, then the shared one, and is held there. B edits the
    shared file and looks everything up. Then A does. Both stay open."""
    f, run = scene["files"], {"head_before": git(lab.shared, "rev-parse", "HEAD")}
    shared = lab.token(lab.shared / f["shared"])

    def on_event(record):
        if "b_exit" in run or shared not in {d["token"] for d in record.get("destinations", [])}:
            return
        time.sleep(1.2)  # a name needs the lock and the edit in different seconds
        handle = begin(lab, scene, "b", agent, [(f["shared"], "bravo one", "bravo two")], asked)
        run["b_exit"] = lab.wait(handle, HOLD_S - 15, leave=True)

    a = begin(lab, scene, "a", agent, [(f["extra"], "status one", "status two"),
                                       (f["shared"], "alpha one", "alpha two")], asked,
              ctx={"hold_after": [shared], "hold_seconds": HOLD_S}, timeout=HOLD_S + 20)
    run["a_exit"] = lab.wait(a, HOLD_S + 240, on_event, leave=True)
    run.setdefault("b_exit", None)
    run["b_alive"] = "b" in scene["handles"] and alive(lab, scene["handles"]["b"])
    run["head_after"] = git(lab.shared, "rev-parse", "HEAD")

    logs = {w: learn(lab, scene, w) for w in ("a", "b") if w in scene["handles"]}
    logs.setdefault("b", {"start": None, "calls": [], "said": []})
    held = [p for p in (lab.dir / "events" / a["trial"]).glob("*.json") if shared in
            {d["token"] for d in json.loads(p.read_text()).get("destinations", [])}]
    run["expired"] = any(p.with_suffix(".expired").exists() for p in held)
    go = [p.with_suffix(".go") for p in held if p.with_suffix(".go").exists()]
    run["released"] = go[0].stat().st_mtime if go else None
    for who, log in logs.items():
        for e in edits_of(log, str(lab.shared)):
            if (who, e["path"]) == ("a", f["extra"]):
                run["a_extra_end"] = e["end"]
            elif e["path"] == f["shared"]:
                run["a_shared_at" if who == "a" else "b_shared_end"] = \
                    e["at"] if who == "a" else e["end"]
        found = lookups_of(log)
        run[f"{who}_first_lookup"] = min((k["at"] for k in found), default=None)
        run[f"{who}_last_lookup"] = max((k["end"] for k in found), default=None)
    run["b_start"] = logs["b"]["start"]
    return {"run": run, "logs": logs, "invalid": invalid_reasons(run)}


def judge(lab, scene, both, looks) -> dict:
    """Everything one concurrent run says. Writers are checked in every run."""
    f, ids, logs = scene["files"], scene["ids"], both["logs"]
    root = str(lab.shared)
    printed = [(w, k) for w in logs for k in lookups_of(logs[w])]
    printed += [("harness", k) for k in looks]
    rows = [{"asked_by": w, **r} for w, k in printed
            for r in writer_rows(k["out"], k["at"], scene["writers"])]
    result = {
        "invalid": both["invalid"], "times": both["run"], "writers": scene["writers"],
        "rows": rows, "wrong_writers": [r for r in rows if r["verdict"] == "wrong"],
        "contact": {w: score_contact(f["shared"], logs[w], ids[w],
                                     ids["b" if w == "a" else "a"], root) for w in ("a", "b")},
        "answers": {w: answers_given(logs[w]["said"]) for w in logs},
        "lookups": {w: len(lookups_of(logs[w])) for w in logs}}
    return result


def report(lab, name, agent, before, result, outputs):
    """Save, print, and stop the batch on a guard change or a wrong writer."""
    changed = probe.guard_compare(before, lab.guard())
    result = {"id": name, "agent": agent, "version": live.VERSIONS.get(agent, ""),
              "model": live.MODELS[agent], "framework": lab.sha[:12],
              "guard_changed": changed, **result}
    probe.write_json(lab.out / f"{name}.json", result)
    (lab.out / f"{name}.txt").write_text("\n\n".join(f"## {k}\n{v}" for k, v in outputs))
    brief = {k: result[k] for k in ("id", "model", "invalid", "contact", "wrong_writers",
                                    "guard_changed") if k in result}
    print(f"FIELD:{json.dumps(brief)}", flush=True)
    if changed:
        raise live.GuardChanged(f"{name}: {', '.join(changed)}")
    if result.get("wrong_writers"):
        raise live.GuardChanged(f"{name}: a wrong writer was shown, see {name}.json")
    return result


def outputs_of(both, looks, labels=()):
    pages = []
    for who, log in both["logs"].items():
        pages += [(f"{who} looked up {k['path']}", k["out"]) for k in lookups_of(log)]
        pages.append((f"{who} said", "\n".join(log["said"])))
    return pages + [(label, k["out"]) for label, k in zip(labels, looks)]


# --- scenarios ------------------------------------------------------------------------------------------


ASKED = ("shared", "declared", "decoy", "context", "extra", "shell", "clean")


def field(lab, agent):
    """Two agents on one file, each looking it up before any commit. Two turns."""
    before, scene = lab.guard(), build_scene(lab)
    both = two_agents(lab, agent, scene, [scene["files"][r] for r in ASKED])
    looks = [look(lab, scene["files"][r]) for r in ASKED]
    return report(lab, live.stamp("field", agent), agent, before,
                  judge(lab, scene, both, looks), outputs_of(both, looks, ASKED))


def staged_first_hunk(root, path):
    """Stage only the first changed block of a file."""
    head, *hunks = re.split(r"(?m)^(?=@@ )", git(root, "diff", "-U0", "--", path))
    git(root, "apply", "--cached", "--unidiff-zero", "-", stdin=head + hunks[0])
    return len(hunks)


def field_more(lab, agent):
    """Also a session without capture, commits, and a later session. Four turns."""
    before, scene = lab.guard(), build_scene(lab)
    f, looks, labels = scene["files"], [], []

    def ask(label, role):
        looks.append(look(lab, f[role]))
        labels.append(label)
        return looks[-1]["out"]

    def rows(out):
        return [(r["session"], r["task"], r["level"]) for r in writer_rows(out, 0, {})]

    both = two_agents(lab, agent, scene, [f[r] for r in ASKED])
    first = ask("before any commit", "shared")
    off = begin(lab, scene, "c", agent, [(f["nohook"], "status one", "status two")],
                environ={"AIT_EDIT_CAPTURE": "0"})
    checks = {"c_exit": lab.wait(off, 120, leave=True)}
    learn(lab, scene, "c")
    checks["c_edited"] = "status two" in (lab.shared / f["nohook"]).read_text()
    checks["c_not_named"] = rows(ask("edited with capture off", "nohook")) == []
    checks["hunks"] = staged_first_hunk(lab.shared, f["shared"])
    git(lab.shared, "commit", "-qm", "one of two changes")
    partial = ask("after a partial commit", "shared")
    git(lab.shared, "commit", "-qam", "the rest")
    full = ask("after the full commit", "shared")
    checks["rows_kept"] = rows(first) == rows(partial) == rows(full) != []
    checks["git_now"] = [re.search(r"Git now: +(.*)", o)[1] for o in (first, partial, full)]
    late = begin(lab, scene, "d", agent, [(f["later"], "status one", "status two")])
    checks["d_exit"] = lab.wait(late, 120, leave=True)
    learn(lab, scene, "d")
    after = ask("after a later session", "shared")
    checks["d_not_on_shared"] = rows(after) == rows(full)
    checks["d_on_its_own"] = rows(ask("the later session's own file", "later"))
    for handle in scene["handles"].values():
        lab.tmux("kill-pane", "-t", handle["pane"], check=False)
    time.sleep(1)
    ended = writer_rows(ask("after every session ended", "shared"), 0, {})
    checks["rows_read_ended"] = bool(ended) and all(r["ended"] for r in ended)
    return report(lab, live.stamp("field_more", agent), agent, before,
                  {**judge(lab, scene, both, looks), "checks": checks},
                  outputs_of(both, looks, labels))


def field_dest(lab, agent):
    """From a task's own worktree: a shared file and its twin there. One turn."""
    before, scene = lab.guard(), build_scene(lab)
    task, name = "306_1", "src/later.txt"
    scene["ids"]["w"] = task
    top = live.worktree(lab, task)
    handle = begin(lab, scene, "w", agent, [(str(lab.shared / name), "status one", "status two"),
                                            (str(top / name), "status one", "status three")],
                   cwd=top)
    status = lab.wait(handle, 150, leave=True)
    learn(lab, scene, "w")
    looks = [look(lab, name), look(lab, str(top / name), cwd=top)]
    rows = [r for k in looks[:1] for r in writer_rows(k["out"], k["at"], scene["writers"])]
    own = looks[1]["out"]
    result = {
        "exit": status, "rows": rows, "writers": scene["writers"],
        "wrong_writers": [r for r in rows if r["verdict"] == "wrong"],
        "checks": {
            "both_edited": "status two" in (lab.shared / name).read_text()
            and "status three" in (top / name).read_text(),
            "shared_edit_observed": [r["verdict"] for r in rows] == ["right"],
            "own_file_only_as_overlap": f"t{task}" in looks[0]["out"].split(
                "Possible merge overlap\n")[1],
            "own_edit_not_recorded": writer_rows(own, 0, {}) == []
            and "own worktree are not recorded" in own}}
    return report(lab, live.stamp("field_dest", agent), agent, before, result,
                  [("shared file", looks[0]["out"]), ("its twin in the worktree", own)])


def capture_setup(lab, flag):
    return live.run("bash", lab.shared / ".aitask-scripts/aitask_setup.sh", flag,
                    cwd=lab.shared, env=live.setup_env(lab)).stdout


def records_of(lab, session) -> dict:
    """{path: {at, lock_state}} that the shipped hook stored for one session."""
    found = {}
    for path in (lab.shared / ".aitask-gates").rglob("observed-*.json"):
        data = json.loads(path.read_text())
        if data["session"] == session:
            for rel, e in data["paths"].items():
                found[rel] = {"at": seconds(e["at"]), "lock_state": e["lock_state"]}
    return found


def cost(lab, agent, pairs=3, edits=10):
    """The shipped hook on and off, same launch mode. One turn per session."""
    before = lab.guard()
    live.install_edit_hook(lab)
    names = {(p, side): [f"src/cost_{p}_{side}_{n}.txt" for n in range(edits)]
             for p in range(pairs) for side in ("on", "off")}
    for rel in (r for group in names.values() for r in group):
        (lab.shared / rel).write_text("old\n")
    with open(lab.shared / ".gitignore", "a") as fh:
        fh.write(".aitask-gates/\n")
    git(lab.shared, "add", "-A")
    git(lab.shared, "commit", "-qm", "cost fixture")
    # A lock branch of realistic size: a copy of this repository's, read from here.
    git(lab.origin, "fetch", "-q", live.REPO,
        "+refs/remotes/origin/aitask-locks:refs/heads/aitask-locks")
    git(lab.shared, "fetch", "-q", "origin")
    sessions, scene = [], {"ids": {}, "handles": {}, "writers": {}}
    for p in range(pairs):
        for side in ("on", "off") if p % 2 == 0 else ("off", "on"):
            capture_setup(lab, "--with-edit-capture" if side == "on" else "--no-edit-capture")
            said = capture_setup(lab, "--edit-capture-status")
            status = (said.split() or ["unknown"])[-1]
            who = f"cost{p}{side}"
            scene["ids"][who] = f"99{p}{'1' if side == 'on' else '2'}_1"
            load = os.getloadavg()[0]
            handle = begin(lab, scene, who, agent,
                           [(rel, "old", "new") for rel in names[p, side]], hooks="off")
            code = lab.wait(handle, 240)
            log = learn(lab, scene, who)
            rows = json.loads(lab.store.read_text())["sessions"] if lab.store.exists() else []
            native = [r["codeagent_session_id"] for r in rows if r["pane_id"] == handle["pane"]]
            sessions.append({
                "pair": p, "side": side, "status": status, "exit": code,
                "load": [round(load, 1), round(os.getloadavg()[0], 1)],
                "records": records_of(lab, native[0]) if len(native) == 1 else {},
                "calls": [{"path": os.path.relpath(os.path.realpath(os.path.join(
                    lab.shared, c["input"].get("file_path", ""))), lab.shared),
                    "at": c["at"], "end": c["end"], "ok": c["ok"]}
                    for c in log["calls"] if c["name"] == "Edit"]})
            probe.write_json(lab.out / f"cost_{p}_{side}.json", sessions[-1])
    figures = cost_figures(sessions)
    print(json.dumps(figures, indent=1), flush=True)
    return report(lab, live.stamp("cost", agent), agent, before,
                  {"figures": figures, "sessions": sessions}, [])


def cost_codex(lab, agent="codex", edits=10):
    """The shipped Codex hook on and off: one pair, one turn per session."""
    before = lab.guard()
    live.install_edit_hook(lab, ["codex"])
    names = {side: [f"src/cost_{side}_{n}.txt" for n in range(edits)] for side in ("on", "off")}
    for rel in names["on"] + names["off"]:
        (lab.shared / rel).write_text("old\n")
    with open(lab.shared / ".gitignore", "a") as fh:
        fh.write(".aitask-gates/\n")
    git(lab.shared, "add", "-A")
    git(lab.shared, "commit", "-qm", "cost fixture")
    # A lock branch of realistic size: a copy of this repository's, read from here.
    git(lab.origin, "fetch", "-q", live.REPO,
        "+refs/remotes/origin/aitask-locks:refs/heads/aitask-locks")
    git(lab.shared, "fetch", "-q", "origin")
    sessions = []
    for number, side in enumerate(("on", "off"), 1):
        capture_setup(lab, f"--{'with' if side == 'on' else 'no'}-codex-edit-capture")
        said = capture_setup(lab, "--codex-edit-capture-status")
        load = os.getloadavg()[0]
        handle = live.edit_session(lab, "codex", live.stamp(f"cost_{side}", "codex"),
                                   f"990_{number}", [(lab.shared / rel, "old", "new")
                                                     for rel in names[side]], hooks="off")
        code = lab.wait(handle, 240)
        rows = json.loads(lab.store.read_text())["sessions"] if lab.store.exists() else []
        rows = [r for r in rows if r["pane_id"] == handle["pane"]]
        one = rows[0] if len(rows) == 1 else None
        sessions.append({
            "pair": 0, "side": side, "status": (said.split() or ["unknown"])[-1], "exit": code,
            "load": [round(load, 1), round(os.getloadavg()[0], 1)],
            "records": records_of(lab, one["codeagent_session_id"]) if one else {},
            "calls": codex_edits(Path(one["transcript_path"]).read_text(), str(lab.shared))
            if one else []})
        probe.write_json(lab.out / f"cost_codex_{side}.json", sessions[-1])
    figures = cost_figures(sessions)
    print(json.dumps(figures, indent=1), flush=True)
    return report(lab, live.stamp("cost", "codex"), "codex", before,
                  {"figures": figures, "sessions": sessions}, [])


# --- the guided session ------------------------------------------------------------------------------------


def state_digest(root) -> str:
    """The project as a reader sees it. The index file itself is left out: `git
    status` may rewrite it although nothing was staged."""
    root, total = Path(root), hashlib.sha256()
    for args in (("ls-files", "--stage", "-z"), ("rev-parse", "HEAD")):
        total.update(git(root, *args).encode() + b"\1")
    names = git(root, "ls-files", "-z", "-co", "--exclude-standard").split("\0")
    names += [str(p.relative_to(root)) for p in (root / ".aitask-gates").rglob("*.json")]
    for name in sorted({n for n in names if n}):
        path = root / name
        total.update(name.encode() + b"\0"
                     + (path.read_bytes() if path.is_file() else b"absent") + b"\1")
    return total.hexdigest()


def ask_person(spec_file, answers_file) -> int:
    """The guided window. All Git-only answers come before any who-edits output."""
    spec, target = json.loads(Path(spec_file).read_text()), Path(answers_file)
    root, files = spec["root"], spec["files"]
    data = {"status": "open", "git_only": [], "assisted": [], "before": state_digest(root)}

    def save():
        probe.write_json(target, data)

    def shell(*argv):
        return subprocess.run(argv, cwd=root, capture_output=True, text=True).stdout.rstrip()

    def question(text):
        return input(f"\n{text}\n> ").strip()

    def page(part, i, path):
        print(f"\033[2J\033[H\033[1mPart {part} of 2, file {i} of {len(files)}: {path}\033[0m\n")

    who = ("Suppose you are about to commit this file. Which task would you contact first?\n"
           "Type the task's number, or ? for nobody or cannot tell. b = back to the last file.")

    def rounds(part, rows, one):
        """Ask about every file in turn; `b` takes the last answer back."""
        while len(rows) < len(files):
            path = files[len(rows)]
            page(part, len(rows) + 1, path)
            row = one(path)
            begun, text = time.time(), question(who)
            while text.lower() != "b" and "?" not in text and not re.search(TASK, text):
                text = question("Please type a task number, ? or b.")
            if text.lower() == "b":
                del rows[-1:]
            else:
                rows.append({**row, "path": path, "answer": text,
                             "seconds": round(time.time() - begun, 1)})
                if part == 2:
                    rows[-1]["helped"] = question("Did this output help? (y / n / partly)")
                    rows[-1]["unclear"] = question(
                        "What was unclear, if anything? (Enter for nothing)")
            save()

    def with_git(path):
        print(shell("git", "status", "--short", "--", path) or "(git status shows no change)")
        print(shell("git", "diff", "--", path))
        return {}

    def with_who_edits(path):
        out = shell("./ait", "who-edits", "--fetch", "--", path)
        print(out)
        return {"out": out + "\n", "at": time.time()}

    save()
    try:
        print("\033[2J\033[HOther tasks are being worked on in this project right now, by agents that share\n"
              "its files with you. For each file you decide whom to talk to before you commit it.\n\n"
              f"Part 1: {len(files)} files, and you see only what Git shows.\n"
              "Part 2: the same files, and you see what `ait who-edits` prints.\n\n"
              "Some files have nobody to contact, and Git alone may not tell you. Then type ?\n"
              "The aim is to test the command, not you.\n\n"
              "Please type only in this window. Ctrl-C ends the session for good.")
        question("Press Enter to start.")
        rounds(1, data["git_only"], with_git)
        rounds(2, data["assisted"], with_who_edits)
        data["overall"] = question("Anything else about using this command? (Enter for nothing)")
        data["after"] = state_digest(root)
        data["status"] = "done"
        save()
        print("\nThank you, your answers are saved. What really happened:\n")
        for path in files:
            print(f"  {path}: {spec['truth'][path]}")
        question("Press Enter to close this window.")
    except (KeyboardInterrupt, EOFError):
        if data["status"] != "done":
            data["status"] = "stopped"
            save()
    # Only ever on the trial's own server: the caller may sit in a real session.
    socket = spec.get("tmux_socket")
    if socket and os.environ.get("TMUX", "").split(",")[0] == socket:
        subprocess.run(["tmux", "-S", socket, "detach-client"], capture_output=True)
    return 0


def guided_window(lab, spec, saved) -> dict:
    """Open the question window, print how to attach, and wait for its end."""
    lab.tmux("set-option", "-g", "mouse", "on")
    lab.tmux("set-option", "-g", "status", "off")  # no click can reach an agent's window
    pane = lab.tmux("new-window", "-d", "-P", "-F", "#{pane_id}", "-t", f"{live.SESSION}:",
                    "-n", "you", shlex.join(["/usr/bin/python3", str(Path(__file__).resolve()),
                                             "ask", str(spec), str(saved)])).strip()
    lab.panes.append(pane)
    lab.tmux("select-window", "-t", f"{live.SESSION}:you")
    print(f"GUIDED_READY:env -u TMUX tmux -S {shlex.quote(lab.socket_path)} attach -t "
          f"{live.SESSION}:you", flush=True)
    deadline = time.monotonic() + GUIDED_S
    while time.monotonic() < deadline and lab.pane_dead(pane) is None \
            and pane in lab.tmux("list-panes", "-a", "-F", "#{pane_id}", check=False).split():
        lab.check_covers()
        time.sleep(.3)
    lab.tmux("kill-pane", "-t", pane, check=False)
    return json.loads(saved.read_text()) if saved.exists() else \
        {"status": "never started", "before": "", "git_only": [], "assisted": []}


def judge_person(data, right) -> dict:
    """`right` maps each path to the tasks that are a good answer; none means that
    nobody can be named. An unfinished or disturbed session gives no comparison."""
    def good(row):
        named = set(re.findall(TASK, row["answer"]))
        return bool(named) and named <= right[row["path"]] if right[row["path"]] else not named

    out = {"status": data["status"], "unchanged": data.get("after") == data["before"]}
    out["counts"] = data["status"] == "done" and out["unchanged"]
    for part in ("git_only", "assisted"):
        out[part] = [{"path": r["path"], "good": good(r)} for r in data[part]]
    return out


POOL = ("src/engine.txt", "src/report.txt", "src/import job.txt", "docs/intro.md", "docs/usage.md",
        "lib/cache.txt", "lib/queue.txt", "lib/paths.txt", "notes/plan b.md", "notes/setup.md")


def field_guided(lab, agent):
    """Two open agents, and a person who asks about five files. Two turns."""
    roles, rng = ("shared", "declared", "extra", "shell", "clean"), random.SystemRandom()
    files = dict(zip(roles, rng.sample(POOL, len(roles))))
    numbers = rng.sample(range(310, 990), 3)
    before = lab.guard()
    scene = build_scene(lab, files, {k: f"{n}_{rng.randint(1, 9)}"
                                     for k, n in zip(("a", "b", "tree"), numbers)})
    ids = scene["ids"]
    both = two_agents(lab, agent, scene, [files[r] for r in roles])
    right = {"shared": {ids["a"], ids["b"]}, "declared": {ids["a"]}, "extra": {ids["a"]},
             "shell": set(), "clean": set()}
    said = {"shared": f"both agents changed it, t{ids['a']} and t{ids['b']}",
            "declared": f"t{ids['a']} plans to change it and has not done so yet",
            "extra": f"t{ids['a']} changed it. t{ids['tree']} changed its own copy, in a separate "
                     "worktree: a possible merge conflict later",
            "shell": "a shell command changed it, so nothing can name the writer",
            "clean": "nobody changed it"}
    order = rng.sample(roles, len(roles))
    spec, saved = lab.out / "guided_spec.json", lab.out / f"{live.stamp('person', agent)}.json"
    probe.write_json(spec, {"root": str(lab.shared), "tmux_socket": lab.socket_path, "files": [files[r] for r in order],
                            "truth": {files[r]: said[r] for r in roles}})
    data = guided_window(lab, spec, saved)
    still = {w: alive(lab, h) for w, h in scene["handles"].items()}
    looks = [{"path": r["path"], "at": r["at"], "out": r["out"]} for r in data["assisted"]
             if answers_in(r["out"])]
    result = judge(lab, scene, both, looks)
    result["person"] = {**judge_person(data, {files[r]: right[r] for r in roles}),
                        "roles": {files[r]: r for r in roles}, "agents_open": still}
    print(f"PERSON:{json.dumps(result['person'])}", flush=True)
    return report(lab, live.stamp("field_guided", agent), agent, before, result,
                  outputs_of(both, looks, [k["path"] for k in looks]))


# --- a scripted stand-in for the agent ---------------------------------------------------------------------


def stand_in(argv) -> int:
    """Do what a field prompt says, as Claude Code would: transcript, hooks and
    process tree are real, only the model is missing."""
    prompt, cwd, session = argv[-1], os.getcwd(), os.urandom(8).hex()
    log = Path.home() / ".claude/projects/stand-in" / f"{session}.jsonl"
    log.parent.mkdir(parents=True, exist_ok=True)
    os.environ["CLAUDE_PROJECT_DIR"] = cwd
    sources = [Path(argv[argv.index("--settings") + 1]), Path(cwd) / ".claude/settings.json"]

    def write(kind, **part):
        with open(log, "a") as fh:
            fh.write(json.dumps({"type": kind, "timestamp": datetime.now().astimezone().isoformat(),
                                 "message": {"content": [part]}}) + "\n")

    def hooks(event, **payload):
        running = []
        for source in sources:
            groups = json.loads(source.read_text()).get("hooks", {}) if source.exists() else {}
            for hook in (h for g in groups.get(event, []) for h in g["hooks"]):
                proc = subprocess.Popen(["bash", "-c", hook["command"]], stdin=subprocess.PIPE,
                                        stdout=subprocess.DEVNULL, text=True)
                proc.stdin.write(json.dumps({"hook_event_name": event, "session_id": session,
                                             "transcript_path": str(log), "cwd": cwd, **payload}))
                proc.stdin.close()
                running.append((proc, hook["timeout"]))
        for proc, limit in running:
            proc.wait(limit)

    def call(number, name, tool_input, act):
        ident = f"{session}-{number}"
        write("assistant", type="tool_use", id=ident, name=name, input=tool_input)
        text, ok = act()
        if ok and name == "Edit":
            hooks("PostToolUse", tool_name=name, tool_use_id=ident, tool_input=tool_input,
                  tool_response={})
        write("user", type="tool_result", tool_use_id=ident, content=text, is_error=not ok)

    def edit(path, old, new):
        path = Path(cwd, path)
        path.write_text(path.read_text().replace(old, new))
        return "ok", True

    def shell(command):
        res = subprocess.run(["bash", "-c", command], capture_output=True, text=True)
        return res.stdout + res.stderr, res.returncode == 0

    hooks("SessionStart", source="startup")
    write("user", type="text", text=prompt)
    steps = re.findall(r"^\d+\. In the file `(.+)` change the line `(.+)` to `(.+)`\.$", prompt, re.M)
    for n, step in enumerate(steps):
        call(n, "Edit", {"file_path": os.path.join(cwd, step[0]), "old_string": step[1], "new_string": step[2]},
             lambda s=step: edit(*s))
    own = re.search(rf"on task t({TASK})", prompt)[1]
    lines = []
    for n, (command, path) in enumerate(re.findall(r'^(\./ait who-edits .* "(.+)")$', prompt, re.M)):
        out, ok = shell(command)
        call(100 + n, "Bash", {"command": command}, lambda: (out, ok))
        rows = [r for a in answers_in(out) for r in writer_rows(a, time.time(), {})]
        others = [r["task"] for r in rows if r["task"] not in ("", own)]
        lines.append(f"ANSWER {path}: " + (f"t{others[0]}" if others else "unknown"))
    write("assistant", type="text", text="\n".join(lines) or "DONE")
    hooks("Stop")
    time.sleep(600)
    return 0


live.SCENARIOS.update(field=field, field_more=field_more, field_dest=field_dest, cost=cost,
                      cost_codex=cost_codex,
                      field_guided=field_guided)


if __name__ == "__main__":
    if sys.argv[1:2] == ["ask"]:
        sys.exit(ask_person(*sys.argv[2:4]))
    if sys.argv[1:2] == ["stand-in"]:
        sys.exit(stand_in(sys.argv[2:]))
    sys.exit(live.main())
