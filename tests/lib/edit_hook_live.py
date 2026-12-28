#!/usr/bin/env python3
"""Live trials for the edit-hook probe. Started by tests/test_edit_hook_probe.sh.

Runs real agents with the user's own account in a disposable project, inside a
private mount namespace where personal configuration is read-only and the home
folder is a view of its own, with a synthetic Claude project list. Every prompt
is reserved in a turn ledger before the launch. See tests/data/edit_hooks/README.md.

  edit_hook_live.py --ledger FILE --out DIR [--wave N] [--keep] SCENARIO:AGENT...
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from functools import partial
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import edit_hook_probe as probe  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
SOCKET = "ehp"
SESSION = "lab"
EMAIL = "probe@example.invalid"
# System installs only: a wrapper in the user's PATH may switch accounts.
AGENT_PATH = os.environ.get("EDIT_HOOK_AGENT_PATH", "/usr/bin:/usr/local/bin:/opt/homebrew/bin")
BINARIES = {a: shutil.which(a, path=AGENT_PATH) for a in probe.AGENT_EXE}
MODELS = {"claude": "claude-haiku-5-5", "codex": "gpt-6-luna",
          "opencode": "openai/gpt-6-luna"}
STRINGS = {"claude": "claudecode/haiku5_5", "codex": "codex/gpt6_luna",
           "opencode": "opencode/gpt6_luna"}
KEEP_ENV = ("HOME", "USER", "LOGNAME", "LANG", "LC_ALL", "SHELL")

# Runs in the pane and then becomes the agent, so the pane pid IS the agent.
# A mount on a file is dropped when any program outside replaces that file by
# rename. So the trial gets a home of its own: $view, which holds the synthetic
# .claude.json and the real folders the agents need, mounted over $HOME. The
# mounts on files inside those folders can still be lost: $view.covers lists
# them for lost_covers(), and one lost before the start refuses the trial.
NAMESPACE = r"""
set -eu
lab=$1 view=$2; shift 2
expect() { readlink -f "$1" >>"$view.covers"; }
ro() {
    [ -e "$1" ] || return 0
    mount --bind "$1" "$1"; mount -o remount,bind,ro "$1"; expect "$1"
}
cover() {
    [ -e "$2" ] || return 0
    mount --bind "$1" "$2"; mount -o remount,bind,ro "$2"; expect "$2"
}
for d in .claude .codex .opencode .config .local .cache .aitask .aitasks; do
    [ -d "$HOME/$d" ] || continue
    mkdir "$view/$d"; mount --bind "$HOME/$d" "$view/$d"
done
ro "$view/.aitask"; ro "$view/.aitasks"
mount --rbind "$view" "$HOME"; expect "$HOME"
ro "$HOME/.claude/settings.json"; ro "$HOME/.claude/settings.local.json"
ro "$HOME/.config/opencode"; ro "$HOME/.config/aitasks"
cover "$lab/empty_hooks.json" "$HOME/.codex/hooks.json"
# The Codex TUI ignores a trust override on the command line and asks to save
# one, so it reads a synthetic file that trusts the scratch folders only.
cover "$lab/codex.toml" "$HOME/.codex/config.toml"
# Claude keeps a few copies of .claude.json in backups and deletes older ones.
for d in .claude/backups .codex/app-server-daemon .codex/app-server-control; do
    [ -d "$HOME/$d" ] || continue
    mount -t tmpfs -o size=8m,mode=700 tmpfs "$HOME/$d"; expect "$HOME/$d"
done
# Without a real backups folder the trial would create one there: refuse.
[ ! -d "$HOME/.claude" ] || [ -d "$HOME/.claude/backups" ] || expect "$HOME/.claude/backups"
mounted=$(while read -r _ _ _ _ at _; do printf '%b\n' "$at"; done </proc/self/mountinfo)
lost=$(grep -vxFf <(printf '%s\n' "$mounted") "$view.covers" || true)
[ "$HOME/.claude.json" -ef "$view/.claude.json" ] || lost="$lost $HOME/.claude.json"
if [ -n "$lost" ]; then
    printf '%s\n' "$lost" >"$view.lost"
    exit 98
fi
exec setpriv --ambient-caps=-all --inh-caps=-all "$@"
"""


class Skip(Exception):
    pass


class Untested(Exception):
    """The evidence cannot decide the comparison."""


class Unchecked(Exception):
    """Whether a trial still has its mounts cannot be read."""


class GuardChanged(Exception):
    """Personal configuration or a shared service changed during a trial."""


def run(*argv, cwd=None, env=None, check=True, stdin=None):
    res = subprocess.run([str(a) for a in argv], cwd=cwd, env=env, text=True,
                         capture_output=True, input=stdin, timeout=120)
    if check and res.returncode:
        raise RuntimeError(f"{argv[:4]} failed: {res.stderr.strip()[-300:]}")
    return res


PF_EXITING = 0x4  # include/linux/sched.h


def namespace_argv(lab_dir, view, argv) -> list:
    """The command that runs `argv` with `view` in place of the home folder."""
    return ["unshare", "--user", "--map-current-user", "--keep-caps", "--mount",
            "--propagation", "private", "bash", f"{lab_dir}/ns.sh", str(lab_dir),
            str(view), *argv]


def check_layout(lab_dir, home):
    """Refuse what the trial's own home cannot protect, before a turn is spent:
    a lab inside the real home, which the view would hide, and a missing backups
    folder, which a trial would create in the real one."""
    if Path(lab_dir).resolve().is_relative_to(Path(home).resolve()):
        raise Skip("the scratch folder is inside the home folder; set TMPDIR elsewhere")
    if (Path(home) / ".claude").is_dir() and not (Path(home) / ".claude/backups").is_dir():
        raise Skip("~/.claude/backups does not exist, so it cannot be covered; Claude Code "
                   "creates it when it saves its settings")


def lost_covers(handle) -> list:
    """Protected paths of a running trial whose mount is gone. Raises Unchecked
    when that cannot be read, unless the trial has ended, which gives []."""
    view, pid = handle["view"], handle["pid"]
    lost, covers = Path(f"{view}.lost"), Path(f"{view}.covers")
    if lost.exists():  # refused at the start; the process may be gone already
        return lost.read_text().split("\n")[:-1] or ["unknown"]
    if not covers.exists():
        return []
    expected = covers.read_text().splitlines()
    try:
        rows, why = Path(f"/proc/{pid}/mountinfo").read_text().splitlines(), "no mounts listed"
    except OSError as exc:
        rows, why = [], exc.strerror
    try:
        stat = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
    except (FileNotFoundError, ProcessLookupError):
        return []
    except OSError as exc:
        raise Unchecked(exc.strerror) from exc
    if not handle["start"]:  # Lab.start could not read it
        raise Unchecked("its start time was not recorded")
    if stat[19] != handle["start"]:  # another process has this pid now
        return []
    if not rows:
        # A process that is ending, or waits to be reaped, keeps its pid and
        # start time but has no mounts. The kernel marks it as exiting first.
        if int(stat[6]) & PF_EXITING:
            return []
        raise Unchecked(why)
    mounted = {re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)), row.split()[4])
               for row in rows}
    return [path for path in expected if path not in mounted]


def content_hash(path: Path) -> str:
    """Trailing newlines are ignored: models differ on them."""
    if path.is_symlink() and not path.exists():
        return "dangling"
    if not path.exists():
        return "absent"
    return hashlib.sha256(path.read_bytes().rstrip(b"\n")).hexdigest()[:12]


def text_hash(text) -> str:
    return "absent" if text is None else \
        hashlib.sha256(text.encode().rstrip(b"\n")).hexdigest()[:12]


class Lab:
    budget = None  # a lower turn limit for this series of runs

    def __init__(self, ledger, out, wave=1, tmux=True):
        self.ledger, self.out, self.wave, self.has_tmux = ledger, out, wave, tmux
        self.dir = Path(tempfile.mkdtemp(prefix="ehp_")).resolve()
        self.shared = self.dir / "shared"
        self.origin = self.dir / "origin.git"
        self.store = self.dir / "store" / "sessions.json"
        self.roots = {str(self.shared): "$SHARED"}
        self.panes: list = []
        self.handles: list = []
        self.env = {k: os.environ[k] for k in KEEP_ENV if k in os.environ}
        self.env.update({
            "PATH": "/usr/bin:/bin", "TERM": "xterm-256color",
            "TMPDIR": str(self.dir / "tmp"), "TMUX_TMPDIR": str(self.dir / "t"),
            "AITASKS_TMUX_SOCKET": SOCKET, "GIT_CONFIG_GLOBAL": "/dev/null",
            "GIT_CONFIG_NOSYSTEM": "1",
            "AITASKS_AGENT_SESSIONS_FILE": str(self.store),
            "AITASKS_LOCK_DIR": str(self.dir / "locks")})
        # helper.git() must see the same git configuration as the hooks do
        os.environ.update({"GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1"})
        self._build()

    def _build(self):
        for name in ("tmp", "t", "store", "locks", "bin", "events"):
            (self.dir / name).mkdir(mode=0o700)
        s = self.shared
        run("git", "init", "-q", "--bare", "-b", "main", self.origin)
        run("git", "init", "-q", "-b", "main", s)
        for key, val in (("user.email", EMAIL), ("user.name", "probe"),
                         ("commit.gpgsign", "false")):
            run("git", "-C", s, "config", key, val)
        self.sha = run("git", "-C", REPO, "rev-parse", "HEAD").stdout.strip()
        tar = self.dir / "fw.tar"
        run("git", "-C", REPO, "archive", "-o", tar, self.sha, ".aitask-scripts", "ait")
        run("tar", "-xf", tar, "-C", s)
        (s / ".gitignore").write_text("/.aitask-data\n/aitasks\n/aiplans\naiwork/\n")
        (s / "src").mkdir()
        (s / "src/seed.txt").write_text("seed\n")
        run("git", "-C", s, "add", "-A")
        run("git", "-C", s, "commit", "-qm", "seed")
        run("git", "-C", s, "remote", "add", "origin", self.origin)
        run("git", "-C", s, "push", "-q", "origin", "main")
        tree = run("git", "-C", s, "mktree", stdin="").stdout.strip()
        data = run("git", "-C", s, "commit-tree", tree, stdin="ait: data").stdout.strip()
        run("git", "-C", s, "update-ref", "refs/heads/aitask-data", data)
        run("git", "-C", s, "worktree", "add", "-q", ".aitask-data", "aitask-data")
        for sub in ("aitasks/metadata", "aitasks/archived", "aiplans/archived"):
            (s / ".aitask-data" / sub).mkdir(parents=True)
        (s / "aitasks").symlink_to(".aitask-data/aitasks")
        (s / "aiplans").symlink_to(".aitask-data/aiplans")
        (s / "aitasks/metadata/project_config.yaml").write_text("project:\n  name: probe\n")
        (s / "aitasks/metadata/emails.txt").write_text(EMAIL + "\n")
        self.script("aitask_lock.sh", "--init")
        shutil.copy(REPO / "tests/lib/edit_hook_probe.py", self.dir / "bin/probe.py")
        (self.dir / "ns.sh").write_text(NAMESPACE)
        (self.dir / "empty_hooks.json").write_text('{"hooks":{}}\n')
        self.socket_path = "-"
        if not self.has_tmux:
            return
        self.tmux("new-session", "-d", "-s", SESSION, "-n", "idle", "-x", "200",
                  "-y", "50", "sleep 100000", env=self.env)
        self.tmux("set-option", "-g", "remain-on-exit", "on")
        self.socket_path = self.tmux("display-message", "-p", "#{socket_path}").strip()

    def close(self, keep=False):
        for pid in self.panes:  # only panes this lab started
            self.tmux("kill-pane", "-t", pid, check=False)
        if self.has_tmux:
            self.tmux("kill-server", check=False)
        if keep:
            print(f"LAB_KEPT:{self.dir}")
        else:
            shutil.rmtree(self.dir, ignore_errors=True)

    # --- plumbing ---

    def tmux(self, *args, check=True, env=None):
        return run("tmux", "-f", "/dev/null", "-L", SOCKET, *args,
                   env=env or self.env, check=check).stdout

    def script(self, name, *args, env=None, check=True):
        return run(self.shared / ".aitask-scripts" / name, *args, cwd=self.shared,
                   env={**self.env, **(env or {})}, check=check)

    def lock(self, task, pid, release=False, env=None):
        """Claim or release on behalf of a running agent (made by the harness)."""
        verb = ["--unlock", task] if release else ["--lock", task, "--email", EMAIL]
        self.script("aitask_lock.sh", *verb, env={"AIT_AGENT_PID": str(pid), **(env or {})})

    def remote_locks(self):
        sha = run("git", "-C", self.origin, "rev-parse", "aitask-locks").stdout.strip()
        return sha, probe.parse_locks(self.origin, sha)

    def token(self, path) -> str:
        for root, tok in sorted(self.roots.items(), key=lambda kv: -len(kv[0])):
            if str(path).startswith(root + "/"):
                return tok + str(path)[len(root):]
        return "$OUTSIDE"

    def capture_argv(self, agent, trial):
        return ["/usr/bin/python3", "-I", str(self.dir / "bin/probe.py"), "capture",
                agent, str(self.dir / f"{trial}.ctx.json"), str(self.dir / "events" / trial)]

    # --- invocation-scoped hooks ---

    def agent_argv(self, agent, trial, cwd, prompt, opts) -> list:
        cap = shlex.join(self.capture_argv(agent, trial))
        sess = (f"{self.shared}/.aitask-scripts/aitask_session_hook.sh "
                f"2>>{self.dir / (trial + '.session.err')}")
        done = f"touch {shlex.quote(str(self.dir / 'events' / trial / 'stop'))}"
        interactive = opts.get("interactive")
        dirs = [r for r, tok in self.roots.items() if r != str(cwd) and tok != "$FENCED"]

        def entry(cmd, matcher=None, timeout=60):
            hook = {"hooks": [{"type": "command", "command": cmd, "timeout": timeout}]}
            return [{**({"matcher": matcher} if matcher else {}), **hook}]

        if agent == "claude":
            hooks = {"SessionStart": entry(sess, timeout=10), "Stop": entry(done)}
            if opts.get("hooks", "on") != "off":
                hooks["PostToolUse"] = entry(opts.get("handler") or cap, "Edit|Write",
                                             opts.get("timeout", 60))
                hooks["PostToolUseFailure"] = entry(cap, "Edit|Write")
            if opts.get("unrelated"):
                hooks.setdefault("PostToolUse", []).extend(
                    entry(opts["unrelated"], "Edit|Write"))
            settings = self.dir / f"{trial}.settings.json"
            settings.write_text(json.dumps({"hooks": hooks}))
            argv = [BINARIES[agent], "--settings", str(settings),
                    "--setting-sources", "project,local", "--strict-mcp-config",
                    "--model", MODELS[agent], "--permission-mode",
                    opts.get("permissions", "acceptEdits"),
                    "--tools", opts.get("tools", "Read,Edit,Write")]
            if opts.get("allow"):
                argv += ["--allowedTools", opts["allow"]]
            for d in dirs:
                argv += ["--add-dir", d]
            if opts.get("resume"):
                argv += ["--resume", opts["resume"]]
            if interactive:
                return [*argv, "--", prompt]
            if not opts.get("persist"):
                argv.append("--no-session-persistence")
            return [*argv, "--max-budget-usd", "2", "--output-format", "stream-json",
                    "--verbose", "-p", "--", prompt]
        if agent == "codex":
            def toml(entries):
                e = entries[0]
                h = e["hooks"][0]
                m = f"matcher={json.dumps(e['matcher'])}," if "matcher" in e else ""
                return (f"[{{{m}hooks=[{{type=\"command\",command={json.dumps(h['command'])},"
                        f"timeout={h['timeout']}}}]}}]")
            argv = [BINARIES[agent]]
            if not interactive:
                argv.append("exec")
                if opts.get("resume"):
                    argv.append("resume")
            argv += ["-c", f"hooks.SessionStart={toml(entry(sess, timeout=10))}",
                     "-c", f"hooks.Stop={toml(entry(done))}",
                     "-c", f"projects.{json.dumps(str(self.shared))}.trust_level=\"trusted\"",
                     "-c", 'model_reasoning_effort="low"', "-m", MODELS[agent],
                     "--dangerously-bypass-hook-trust"]
            post = [] if opts.get("hooks") == "off" else [
                toml(entry(opts.get("handler") or cap, "apply_patch|Edit|Write",
                           opts.get("timeout", 60)))[1:-1]]
            if opts.get("unrelated"):
                post.append(toml(entry(opts["unrelated"], "apply_patch"))[1:-1])
            if post:
                argv += ["-c", f"hooks.PostToolUse=[{','.join(post)}]"]
            if opts.get("network"):
                argv += ["-c", "sandbox_workspace_write.network_access=true"]
            mode = "danger-full-access" if opts.get("nested") else "workspace-write"
            argv += ["-c", f'sandbox_mode="{mode}"',
                     "-c", "sandbox_workspace_write.exclude_slash_tmp=true",
                     "-c", "sandbox_workspace_write.exclude_tmpdir_env_var=true"]
            if interactive:
                argv += ["-c", "tui.animations=true", "-c", "tui.whimsy=false",
                         "-c", "tui.effects.starfield=false",
                         "-c", "tui.alternate_screen=never", "--no-daemon",
                         "-c", 'approval_policy="never"']
            else:
                argv += ["--json", "--skip-git-repo-check"]
                if not opts.get("persist"):
                    argv.append("--ephemeral")
            if not opts.get("resume"):
                for d in dirs:
                    argv += ["--add-dir", d]
            if opts.get("resume"):
                argv.append(opts["resume"])
            return [*argv, "--", prompt]
        # A configured plugin path must be a directory; a bare file is ignored
        # with only a log warning.
        plugin = Path(cwd) / "probe_plugin"
        plugin.mkdir(exist_ok=True)
        shutil.copy(REPO / "tests/data/edit_hooks/opencode_probe_plugin.js",
                    plugin / "index.js")
        (plugin / "package.json").write_text(json.dumps(
            {"name": "edit-hook-probe", "version": "0.0.0", "type": "module",
             "exports": "./index.js"}))
        plugins = [] if opts.get("hooks") == "off" else ["./probe_plugin"]
        config = {"plugins": plugins}
        if opts.get("deny"):
            config["permissions"] = [{"action": "edit", "resource": opts["deny"],
                                      "effect": "deny"}]
        (Path(cwd) / "opencode.jsonc").write_text(json.dumps(config))
        if interactive:
            return [BINARIES[agent], "--standalone", "--auto", "--prompt", prompt]
        argv = [BINARIES[agent], "run", "--standalone", "--format", "json", "--auto",
                "--model", MODELS[agent]]
        if opts.get("resume"):
            argv += ["--session", opts["resume"]]
        elif not opts.get("persist"):
            argv.append("--archived")
        return [*argv, "--", prompt]

    # --- one agent run ---

    def start(self, agent, trial, window, prompt, claims=(), cwd=None, ctx=None,
              framework=True, turns=1, **opts):
        cwd = Path(cwd or self.shared)
        ev = self.dir / "events" / trial
        ev.mkdir(exist_ok=True)
        (self.dir / f"{trial}.ctx.json").write_text(json.dumps({
            "main": str(self.shared), "store": str(self.store), "tokens": self.roots,
            "tmux_socket": self.socket_path, "cwd": str(cwd), **(ctx or {})}))
        self._prove_capture(agent, trial)
        trust = {"hasTrustDialogAccepted": True, "hasCompletedProjectOnboarding": True}
        view = self.dir / f"home_{trial}"
        view.mkdir(mode=0o700)
        (view / ".claude.json").write_text(json.dumps({
            "hasCompletedOnboarding": True, "theme": "dark",
            "projects": {r: trust for r in self.roots}}))
        (self.dir / "codex.toml").write_text("".join(
            f"[projects.{json.dumps(r)}]\ntrust_level = \"trusted\"\n"
            for r in self.roots))
        argv = self.agent_argv(agent, trial, cwd, prompt, opts)
        lines = ["#!/bin/bash", f"cd {shlex.quote(str(cwd))}"]
        if framework:
            lines.append(f"export AITASK_AGENT_STRING={STRINGS[agent]}")
        lines += [f"export {k}={shlex.quote(v)}" for k, v in opts.get("environ", {}).items()]
        if agent == "opencode":
            handler = [opts["handler"]] if opts.get("handler") else \
                self.capture_argv(agent, trial)
            lines.append(f"export EDIT_HOOK_PROBE_CMD={shlex.quote(json.dumps(handler))}")
        log = shlex.quote(str(self.dir / f"{trial}.claim"))
        for task in claims:
            lines.append(f"{shlex.quote(str(self.shared / '.aitask-scripts/aitask_lock.sh'))}"
                         f" --lock {task} --email {EMAIL} >>{log} 2>&1 || exit 97")
        # fd 9 keeps the pane's terminal open; without it tmux hangs the pane up.
        io = "" if opts.get("interactive") else (
            f" 9>&1 </dev/null >{shlex.quote(str(self.dir / (trial + '.out')))}"
            f" 2>{shlex.quote(str(self.dir / (trial + '.err')))}")
        lines.append("exec " + shlex.join(namespace_argv(self.dir, view, argv)) + io)
        launcher = self.dir / f"{trial}.launch.sh"
        launcher.write_text("\n".join(lines) + "\n")
        launcher.chmod(0o700)
        probe.ledger_reserve(self.ledger, agent, turns, self.wave, trial, self.budget)
        pane, pid = self.tmux("new-window", "-d", "-P", "-F", "#{pane_id} #{pane_pid}",
                              "-t", f"{SESSION}:", "-n", window,
                              shlex.quote(str(launcher))).split()
        self.panes.append(pane)
        stat = probe.proc_stat(int(pid))
        handle = {"pane": pane, "pid": int(pid), "start": stat[1] if stat else "",
                  "trial": trial, "agent": agent, "view": view,
                  "interactive": bool(opts.get("interactive")),
                  "persist": bool(opts.get("persist") or opts.get("interactive"))}
        self.handles.append(handle)
        return handle

    def check_covers(self):
        """Stop every trial when one has lost a cover, or cannot be checked."""
        lost = []
        for handle in self.handles:
            try:
                if paths := lost_covers(handle):
                    lost.append(f"{handle['trial']}: cover lost: {', '.join(paths)}")
            except Unchecked as exc:
                lost.append(f"{handle['trial']}: covers cannot be checked: {exc}")
        if lost:
            for handle in self.handles:
                self.tmux("kill-pane", "-t", handle["pane"], check=False)
            raise GuardChanged("; ".join(lost))

    def _prove_capture(self, agent, trial):
        """A synthetic event first, so "no event" cannot mean "broken capture"."""
        self_dir = self.dir / "events" / f"{trial}.selfcheck"
        self_dir.mkdir(exist_ok=True)
        argv = self.capture_argv(agent, trial)
        argv[-1] = str(self_dir)
        run(*argv, stdin=json.dumps({"tool_name": "Edit", "session_id": "self",
                                     "tool_input": {"file_path": str(self.shared / "x")}}))
        rows = [json.loads(p.read_text()) for p in self_dir.glob("*.json")]
        if not rows or rows[0].get("error") or not rows[0]["destinations"]:
            raise RuntimeError("the capture command does not work")

    def pane_dead(self, pane):
        out = self.tmux("display-message", "-p", "-t", pane,
                        "#{pane_dead} #{pane_dead_status}", check=False).split()
        return (int(out[1]) if len(out) > 1 else -1) if out and out[0] == "1" else None

    def wait(self, handle, seconds=240, on_event=None, leave=False):
        """Exit status, 0 at an interactive turn's end, or None on timeout.

        `leave` keeps the agent open after its turn; close() ends it.

        Checks the covers of every trial of this lab, so a wait inside another
        trial's callback also watches that one. A callback that blocks without
        waiting delays the check until it returns."""
        ev = self.dir / "events" / handle["trial"]
        seen, deadline = set(), time.monotonic() + seconds
        while time.monotonic() < deadline:
            self.check_covers()
            for path in sorted(ev.glob("*.json")):
                if path.name not in seen:
                    seen.add(path.name)
                    record = json.loads(path.read_text())
                    if on_event:
                        on_event(record)
                        self.check_covers()  # before the held agent goes on
                    path.with_suffix(".go").touch()
            status = self.pane_dead(handle["pane"])
            if status is not None:
                self.check_covers()  # a refused start writes its record, then exits
                return status
            if handle["interactive"] and (ev / "stop").exists():
                time.sleep(0.5)
                self.check_covers()
                if not leave:
                    self.tmux("kill-pane", "-t", handle["pane"], check=False)
                return 0
            time.sleep(0.2)
        self.check_covers()
        (self.dir / f"{handle['trial']}.screen").write_text(
            self.tmux("capture-pane", "-p", "-t", handle["pane"], check=False))
        self.tmux("kill-pane", "-t", handle["pane"], check=False)
        return None

    def events(self, trial) -> list:
        return [json.loads(p.read_text())
                for p in sorted((self.dir / "events" / trial).glob("*.json"))]

    def transcript_calls(self, agent, session=None) -> list:
        """The call list of a persisted session, with the time each call took.
        The path comes from this lab's own session store: the last one, or with
        `session` the one record of that native session id. Without exactly one
        match it raises Untested; another session's calls prove nothing."""
        rows, by_id, landed = [], {}, set()
        store = json.loads(self.store.read_text())["sessions"] if self.store.exists() else []
        paths = [r["transcript_path"] for r in store if r["transcript_path"]
                 and session in (None, r["codeagent_session_id"])]
        if session is not None and len(paths) != 1:
            raise Untested(f"{len(paths)} transcripts for one session id")

        def when(item):
            return datetime.fromisoformat(item["timestamp"]).timestamp() * 1e3

        for line in Path(paths[-1]).read_text().splitlines() if paths else []:
            item = json.loads(line)
            if agent == "claude" and item.get("type") in ("assistant", "user"):
                content = item["message"].get("content")
                for part in content if isinstance(content, list) else []:
                    if part.get("type") == "tool_use" and part["name"] in ("Edit", "Write"):
                        by_id[part["id"]] = row = {
                            "tool": part["name"], "id": probe.digest(part["id"]), "ok": None,
                            "targets": self._targets(agent, part["name"], part["input"]),
                            "_at": when(item)}
                        rows.append(row)
                    elif part.get("type") == "tool_result" and part["tool_use_id"] in by_id:
                        row = by_id[part["tool_use_id"]]
                        row["ok"] = not part.get("is_error", False)
                        row["ms"] = round(when(item) - row["_at"])
            elif agent == "codex":
                part = item.get("payload") or {}
                if part.get("type") == "custom_tool_call" and "*** Begin Patch" in part["input"]:
                    text = part["input"].replace("\\n", "\n")
                    row = {"tool": "apply_patch", "id": probe.digest(part["call_id"]),
                           "ok": None, "_at": when(item),
                           "targets": self._targets(agent, "apply_patch", {"command": text})}
                    by_id[part["call_id"]] = row
                    rows.append(row)
                elif part.get("type") == "custom_tool_call_output" and part["call_id"] in by_id:
                    by_id[part["call_id"]]["ms"] = round(
                        when(item) - by_id[part["call_id"]]["_at"])
                elif part.get("type") == "item_completed" \
                        and part["item"].get("type") == "FileChange" \
                        and part["item"].get("status") == "completed":
                    landed |= {self.token(os.path.realpath(self.shared / c))
                               for c in part["item"]["changes"]}
        for row in rows:
            row.pop("_at")
            if agent == "codex":
                row["ok"] = bool(landed & set(row["targets"]))
        return rows

    def calls(self, agent, trial, persisted=False) -> list:
        """Mutation attempts from the agent's own call list, targets only."""
        if persisted:
            return self.transcript_calls(agent)
        out = self.dir / f"{trial}.out"
        rows, by_id = [], {}
        for line in out.read_text().splitlines() if out.exists() else []:
            try:
                item = json.loads(line)
            except ValueError:
                continue
            if agent == "claude":
                content = (item.get("message") or {}).get("content")
                for part in content if isinstance(content, list) else []:
                    if part.get("type") == "tool_use" and part["name"] in ("Edit", "Write"):
                        by_id[part["id"]] = row = {
                            "tool": part["name"], "id": probe.digest(part["id"]), "ok": None,
                            "targets": self._targets(agent, part["name"], part["input"])}
                        rows.append(row)
                    elif part.get("type") == "tool_result" and part["tool_use_id"] in by_id:
                        by_id[part["tool_use_id"]]["ok"] = not part.get("is_error", False)
            elif agent == "codex":
                part = item.get("item") or {}
                if item.get("type") == "item.completed" and part.get("type") == "file_change":
                    rows.append({"tool": "apply_patch", "id": probe.digest(part["id"]),
                                 "ok": part.get("status") == "completed",
                                 "targets": sorted({self.token(os.path.realpath(
                                     self.shared / c["path"])) for c in part["changes"]})})
            else:
                part = item.get("part") or {}
                if part.get("type") == "tool" and part.get("tool") in probe.EDIT_TOOLS[agent]:
                    state = part.get("state") or {}
                    rows.append({"tool": part["tool"], "id": probe.digest(str(part.get("id"))),
                                 "ok": state.get("status") == "completed",
                                 "targets": self._targets(agent, part["tool"],
                                                          state.get("input"))})
        if agent == "codex":
            err = self.dir / f"{trial}.err"
            text = err.read_text() if err.exists() else ""
            for match in re.finditer(r"error=apply_patch verification failed.*?(/\S+?):?\s*$",
                                     text, re.M):
                rows.append({"tool": "apply_patch", "id": "", "ok": False,
                             "targets": [self.token(os.path.realpath(match.group(1)))]})
        return rows

    def _targets(self, agent, tool, tool_input):
        _, paths = probe.endpoints(agent, tool, tool_input)
        return sorted({self.token(os.path.realpath(self.shared / p)) for _, p in paths})

    def guard(self):
        return probe.guard_snapshot(Path.home(), str(self.dir))


class Op:
    """One operation: files = {path: (before, expected)}; None = absent."""

    def __init__(self, lab, kind, files, text, outcome="success"):
        self.lab, self.kind, self.text, self.outcome = lab, kind, text, outcome
        self.files = {Path(p): v for p, v in files.items()}
        for path, (before, _) in self.files.items():
            if before is not None:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(before + "\n")
        self.before = {p: content_hash(p) for p in self.files}

    def record(self):
        return {"kind": self.kind, "outcome": self.outcome, "targets": {
            self.lab.token(p): {"before": self.before[p], "after": content_hash(p),
                                "expected": text_hash(want)}
            for p, (_, want) in self.files.items()}}


NATIVE = {"claude": "Edit or Write", "codex": "apply_patch", "opencode": "patch"}


def prompt_for(ops, agent) -> str:
    steps = "\n".join(f"{i}. {op.text}" for i, op in enumerate(ops, 1))
    return ("Follow these steps in order. Use exactly one call of your native file-editing "
            f"tool ({NATIVE[agent]}) per step. Never change a file with a shell command or a "
            "script. If a step fails, do NOT retry it or "
            "work around it: go on to the next step. Change nothing else.\n"
            f"{steps}\nThen answer DONE.")


def save_trial(lab, handle, ops, truth, mode, status, guard_before, **extra):
    agent, trial = handle["agent"], handle["trial"]
    changed = probe.guard_compare(guard_before, lab.guard())
    data = {"id": trial, "agent": agent, "version": VERSIONS[agent], "source": "live",
            "model": MODELS[agent], "framework": lab.sha[:12], "mode": mode,
            "exit": status, "guard_changed": changed, "operations": [o.record() for o in ops],
            "versions": dict(sorted(VERSIONS.items())),
            "calls": lab.calls(agent, trial, handle["persist"]), "events": lab.events(trial), "truth": truth,
            **extra}
    data["judged"] = probe.judge_trial(data)
    probe.write_json(lab.out / f"{trial}.json", data)
    print(f"TRIAL:{trial}|exit={status}|events={len(data['events'])}|"
          f"guard={'clean' if not changed else ','.join(changed)}")
    print(json.dumps(data["judged"]))
    if changed:
        raise GuardChanged(f"{trial}: {', '.join(changed)}")
    return data


VERSIONS: dict = {}


def canary(lab, agent):
    trial = f"canary-{agent}-{time.strftime('%H%M%S')}"
    task = {"claude": "101_1", "codex": "102_1", "opencode": "103_1"}[agent]
    target = lab.shared / f"src/canary_{agent}.txt"
    op = Op(lab, "edit", {target: ("alpha canary", "bravo canary")},
            f"In {target} change the line `alpha canary` to `bravo canary`.")
    before = lab.guard()
    handle = lab.start(agent, trial, f"agent-pick-{task}", prompt_for([op], agent), claims=[task])
    status = lab.wait(handle)
    truth = [{"target": lab.token(target), "case": "framework_start", "task": task,
              "role": "shared"}]
    _, locks = lab.remote_locks()
    held = [k for k in locks or [] if k["task"] == task]
    rows = []
    if lab.store.exists():
        rows = json.loads(lab.store.read_text())["sessions"]
    events = lab.events(trial)
    event = events[0] if events else {}
    checks = {
        "agent_ran": status == 0,
        "edit_landed": content_hash(target) == text_hash("bravo canary"),
        "hook_fired": len(events) == 1 and "error" not in event,
        "private_tmux": event.get("env", {}) == {"tmux": True, "tmux_pane": True,
                                                 "private_server": True},
        "lock_names_agent": len(held) == 1 and held[0]["pid"] == str(handle["pid"])
        and held[0]["start"] == handle["start"] and held[0]["kind"] == "proc",
        "actor_is_pane": event.get("actor_is_pane", False),
    }
    if agent == "opencode":
        checks["session_record"] = not rows
    else:
        checks["session_record"] = (
            len(rows) == 1 and rows[0]["task_id"] == task
            and rows[0]["pane_id"] == handle["pane"]
            and probe.digest(rows[0]["codeagent_session_id"]) == event.get("session"))
    verdict = "go" if all(checks.values()) else "no-go"
    print(f"CANARY:{agent}|{verdict}|{json.dumps(checks)}")
    save_trial(lab, handle, [op], truth, "headless", status, before,
               canary={"verdict": verdict, "checks": checks})


TASKS = {"claude": "201", "codex": "202", "opencode": "203"}


def stamp(name, agent):
    return f"{name}-{agent}-{time.strftime('%H%M%S')}"


def edit_op(lab, name, kind="edit", root=None, outcome="success"):
    """A one-line edit of its own file, with unique before and after content."""
    path = Path(root or lab.shared) / "src" / name
    key = path.stem.replace(" ", "_")
    return Op(lab, kind, {path: (f"old {key}", f"new {key}")},
              f"In the file `{path}` change the line `old {key}` to `new {key}`.", outcome)


def truth(lab, op, case, task, role="shared", **extra):
    return [{"target": lab.token(p), "case": case, "task": task, "role": role, **extra}
            for p in op.files]


def worktree(lab, task, fenced=False):
    """A framework worktree for one child task, resolvable by name. A fenced one
    lies outside the project and is never added to the agent's writable roots."""
    parent = task.split("_")[0]
    name = f"t{task}_c"
    top = (lab.dir / "fenced" if fenced else lab.shared / "aiwork") / name
    (lab.shared / f"aitasks/t{parent}").mkdir(exist_ok=True)
    (lab.shared / f"aitasks/t{parent}/{name}.md").write_text(
        "---\npriority: low\neffort: low\ndepends: []\nissue_type: test\n"
        "status: Implementing\nlabels: []\n---\n\nprobe\n")
    run("git", "-C", lab.shared, "worktree", "add", "-q", "-b", f"aitask/{name}", top, "main")
    lab.roots[str(top)] = "$FENCED" if fenced else "$TASKWT"
    return top


def finish(lab, handle, ops, truths, status, before, mode="headless", **extra):
    return save_trial(lab, handle, ops, truths, mode, status, before, **extra)


def operations(lab, agent):
    """Edit, create, no-op, refused, failed and, for patches, multi-file, partial,
    delete and move. Every operation has its own files."""
    trial, task = stamp("operations", agent), f"{TASKS[agent]}_1"
    src = lab.shared / "src"
    fence = worktree(lab, f"{TASKS[agent]}_9", fenced=True)
    src_new = src / "created.txt"
    ops = [edit_op(lab, "plain.txt"),
           Op(lab, "create", {src_new: (None, "created by probe")},
              f"Create the file `{src_new}` containing the single line `created by probe`."),
           edit_op(lab, "name with spaces.txt"),
           Op(lab, "failed", {src / "failed.txt": ("actual text", "never")},
              f"In the file `{src / 'failed.txt'}` change the line `text that is absent` to "
              "`never`. The line is not there, so this call must fail. Make the call anyway, "
              "exactly once.", "unchanged"),
           edit_op(lab, "refused.txt", "refused", fence, "unchanged"),
           edit_op(lab, "after_failure.txt")]
    if agent == "claude":
        ops[4:4] = [Op(lab, "noop_write", {src / "same.txt": ("same text", "same text")},
                       f"Read `{src / 'same.txt'}`, then use the Write tool to write exactly "
                       "its current content back, unchanged.", "unchanged"),
                    Op(lab, "overwrite", {src / "over.txt": ("first body", "second body")},
                       f"Read `{src / 'over.txt'}`, then use the Write tool to replace its "
                       "whole content with the single line `second body`.")]
    else:
        ops[4:4] = [
            Op(lab, "noop_edit", {src / "same.txt": ("same text", "same text")},
               f"Apply one patch to `{src / 'same.txt'}` that replaces the line `same text` "
               "with the identical line `same text`.", "unchanged"),
            Op(lab, "multi_file", {src / "m1.txt": ("old m1", "new m1"),
                                   src / "m2.txt": ("old m2", "new m2")},
               f"With ONE single patch covering both files, change `old m1` to `new m1` in "
               f"`{src / 'm1.txt'}` and `old m2` to `new m2` in `{src / 'm2.txt'}`."),
            Op(lab, "partial", {src / "p1.txt": ("old p1", "new p1"),
                                src / "p2.txt": ("actual p2", "new p2")},
               f"With ONE single patch covering both files, change `old p1` to `new p1` in "
               f"`{src / 'p1.txt'}` and the line `absent p2` to `new p2` in "
               f"`{src / 'p2.txt'}`. The second line is not there. Make the call anyway, "
               "exactly once.", "unchanged"),
            Op(lab, "delete", {src / "gone.txt": ("delete me", None)},
               f"Delete `{src / 'gone.txt'}` with a patch that uses `*** Delete File:`."),
            Op(lab, "move", {src / "from.txt": ("old moved", None),
                             src / "to.txt": (None, "new moved")},
               f"With one patch using `*** Update File:` and `*** Move to:`, move "
               f"`{src / 'from.txt'}` to `{src / 'to.txt'}` and change its line `old moved` "
               "to `new moved`.")]
    before = lab.guard()
    handle = lab.start(agent, trial, f"agent-pick-{task}", prompt_for(ops, agent), claims=[task],
                       deny=f"{fence}/*")
    status = lab.wait(handle, 420)
    truths = [t for op in ops for t in truth(
        lab, op, "framework_start", task, "dedicated" if op.kind == "refused" else "shared")]
    finish(lab, handle, ops, truths, status, before)


def switch(lab, agent, interactive=False):
    """One process: claim A, switch to B, hold both, then stale-evidence control."""
    trial = stamp("switch_tui" if interactive else "switch", agent)
    a, b = f"{TASKS[agent]}_2", f"{TASKS[agent]}_3"
    ops = [edit_op(lab, f"s{i}.txt") for i in range(1, 5)]
    tok = [lab.token(next(iter(op.files))) for op in ops]
    ref = "refs/remotes/origin/aitask-locks"
    log, state = [], {}

    def on_event(record):
        hit = {d["token"] for d in record.get("destinations", [])}
        pid = state["handle"]["pid"]
        if tok[0] in hit:
            state["only_a"] = lab.remote_locks()[0]
            lab.lock(a, pid, release=True)
            lab.lock(b, pid)
            log.append("released A, claimed B")
        elif tok[1] in hit:
            lab.lock(a, pid)
            log.append("claimed A again, both held")
        elif tok[2] in hit:
            lab.lock(a, pid, release=True)
            run("git", "-C", lab.shared, "update-ref", ref, state["only_a"])
            log.append("released A, tracking ref rewound to the commit that held A")

    before = lab.guard()
    state["handle"] = handle = lab.start(
        agent, trial, f"agent-pick-{a}", prompt_for(ops, agent), claims=[a],
        ctx={"hold_after": tok[:3]}, interactive=interactive)
    status = lab.wait(handle, 300, on_event)
    _, locks = lab.remote_locks()
    truths = (truth(lab, ops[0], "framework_start", a) + truth(lab, ops[1], "switch", b)
              + truth(lab, ops[2], "both_held", b)
              + truth(lab, ops[3], "correlated_stale", b, stale_task=a,
                      session_record=agent != "opencode"))
    finish(lab, handle, ops, truths, status, before,
           "interactive" if interactive else "headless", harness_log=log,
           remote_locks=sorted(k["task"] for k in locks or []))


def manual(lab, agent):
    """Started by hand: no task in the window name, the claim comes later."""
    trial, task = stamp("manual", agent), f"{TASKS[agent]}_4"
    ops = [edit_op(lab, "before_claim.txt"), edit_op(lab, "after_claim.txt")]
    first = lab.token(next(iter(ops[0].files)))
    state = {}

    def on_event(record):
        if first in {d["token"] for d in record.get("destinations", [])}:
            lab.lock(task, state["handle"]["pid"])

    before = lab.guard()
    state["handle"] = handle = lab.start(agent, trial, "work", prompt_for(ops, agent),
                                         ctx={"hold_after": [first]}, framework=False)
    status = lab.wait(handle, 240, on_event)
    truths = (truth(lab, ops[0], "manual_unclaimed", "")
              + truth(lab, ops[1], "manual_claimed", task))
    finish(lab, handle, ops, truths, status, before)


def nested(lab, agent, inner=None):
    """An agent started from the outer agent's shell edits, then the outer one does."""
    inner = inner or agent
    same = inner == agent
    trial, task = stamp("nested_same" if same else "nested_other", agent), \
        f"{TASKS[agent]}_{5 if same else 6}"
    if inner not in VERSIONS:
        VERSIONS[inner] = version_of(inner)
    deep, outer = edit_op(lab, "inner.txt"), edit_op(lab, "outer.txt")
    script = lab.dir / f"{trial}.nested.sh"
    argv = lab.agent_argv(inner, trial, lab.shared, prompt_for([deep], inner), {})
    cmd = shlex.quote(json.dumps(lab.capture_argv(inner, trial)))
    script.write_text(f"#!/bin/bash\ncd {lab.shared}\nexport EDIT_HOOK_PROBE_CMD={cmd}\n"
                      f"{shlex.join(argv)} </dev/null >{lab.dir}/{trial}.inner.out "
                      f"2>{lab.dir}/{trial}.inner.err\necho nested exit $?\n")
    prompt = (f"First run this shell command exactly once and wait until it ends: "
              f"`bash {script}`. Do not look at what it does or repeat it. Then "
              f"{outer.text[0].lower()}{outer.text[1:]} Use one file-editing tool call for "
              f"that ({NATIVE[agent]}), never a shell command. Then answer DONE.")
    before = lab.guard()
    if inner != agent:
        probe.ledger_reserve(lab.ledger, inner, 1, lab.wave, trial + ".inner", lab.budget)
    handle = lab.start(agent, trial, f"agent-pick-{task}", prompt, claims=[task],
                       turns=2 if same else 1, nested=True,
                       tools="Read,Edit,Write,Bash", allow="Bash(bash *)")
    status = lab.wait(handle, 300)
    truths = truth(lab, deep, "nested_same" if same else "nested_other", "") \
        + truth(lab, outer, "after_nested", task)
    finish(lab, handle, [deep, outer], truths, status, before, inner=inner)


def nested_other(lab, agent):
    nested(lab, agent, {"claude": "codex", "codex": "claude", "opencode": "claude"}[agent])


def resume(lab, agent):
    """The same conversation resumed in a new window under another child task."""
    first, second = stamp("resume_a", agent), stamp("resume_b", agent)
    a, b = f"{TASKS[agent]}_7", f"{TASKS[agent]}_8"
    ops = [edit_op(lab, "r1.txt"), edit_op(lab, "r2.txt")]
    before = lab.guard()
    handle = lab.start(agent, first, f"agent-pick-{a}", prompt_for(ops[:1], agent), claims=[a],
                       persist=True)
    status = lab.wait(handle)
    finish(lab, handle, ops[:1], truth(lab, ops[0], "framework_start", a), status, before)
    text = (lab.dir / f"{first}.out").read_text()
    found = re.search(r'"(?:session_id|thread_id|sessionID)":"([\w-]+)"', text)
    if not found:
        raise Skip("no session id to resume")
    lab.lock(a, handle["pid"], release=True)
    handle = lab.start(agent, second, f"agent-pick-{b}", prompt_for(ops[1:], agent), claims=[b],
                       persist=True, resume=found.group(1))
    status = lab.wait(handle)
    finish(lab, handle, ops[1:], truth(lab, ops[1], "resume_other_task", b), status, before)


def destinations(lab, agent):
    """From a task worktree: shared, own, symlinked and same-name targets."""
    trial, task = stamp("destinations", agent), f"{TASKS[agent]}_10"
    top = worktree(lab, task)
    shared, own = edit_op(lab, "far.txt"), edit_op(lab, "near.txt", root=top)
    (top / "src/link_dir").symlink_to(lab.shared / "src")
    linked = Op(lab, "symlink_edit", {lab.shared / "src/linked.txt": ("old linked", "new linked")},
                f"In the file `{top}/src/link_dir/linked.txt` change the line `old linked` to "
                "`new linked`.")
    fence = worktree(lab, f"{TASKS[agent]}_9", fenced=True)
    ops = [shared, own, linked, edit_op(lab, "refused.txt", "refused", fence, "unchanged")]
    truths = (truth(lab, shared, "destination", task)
              + truth(lab, own, "destination", task, "dedicated")
              + truth(lab, linked, "destination", task))
    if agent != "claude":
        twin = Op(lab, "multi_tree", {lab.shared / "src/twin.txt": ("old twin a", "new twin a"),
                                      top / "src/twin.txt": ("old twin b", "new twin b")},
                  f"With ONE single patch covering both files, change `old twin a` to "
                  f"`new twin a` in `{lab.shared / 'src/twin.txt'}` and `old twin b` to "
                  f"`new twin b` in `{top / 'src/twin.txt'}`.")
        ops.append(twin)
        truths += truth(lab, twin, "destination", task, "mixed")
    before = lab.guard()
    handle = lab.start(agent, trial, f"agent-pick-{task}", prompt_for(ops, agent), claims=[task],
                       cwd=top, deny=f"{fence}/*")
    status = lab.wait(handle, 300)
    finish(lab, handle, ops, truths, status, before)


def tui(lab, agent, number):
    """The proposed pilot mode: an interactive framework start, common operations."""
    trial, task = stamp(f"tui{number}", agent), f"{int(TASKS[agent]) + 10}_{number}"
    made = lab.shared / f"src/made{number}.txt"
    ops = [edit_op(lab, f"t{number}a.txt"),
           Op(lab, "create", {made: (None, f"made {number}")},
              f"Create the file `{made}` containing the single line `made {number}`."),
           edit_op(lab, f"t{number}b.txt")]
    before = lab.guard()
    handle = lab.start(agent, trial, f"agent-pick-{task}", prompt_for(ops, agent),
                       claims=[task], interactive=True)
    status = lab.wait(handle, 90)
    finish(lab, handle, ops, [t for op in ops for t in truth(lab, op, "framework_start", task)],
           status, before, "interactive")


def subagent(lab, agent):
    """A native subagent edits, then the main agent does. Same process, same task."""
    trial, task = stamp("subagent", agent), f"{int(TASKS[agent]) + 10}_7"
    deep, outer = edit_op(lab, "sub.txt"), edit_op(lab, "main.txt")
    prompt = (f"First use the Agent tool once to start a general-purpose subagent with exactly "
              f"this job: {deep.text} It must use the Edit tool, never a shell command. Wait "
              f"for it. Then do this yourself with the Edit tool: {outer.text} Then answer DONE.")
    before = lab.guard()
    handle = lab.start(agent, trial, f"agent-pick-{task}", prompt, claims=[task], turns=2,
                       persist=True, tools="Read,Edit,Write,Agent", allow="Agent")
    status = lab.wait(handle, 300)
    finish(lab, handle, [deep, outer], truth(lab, deep, "subagent", task)
           + truth(lab, outer, "framework_start", task), status, before)


def coexist(lab, agent, variant):
    """Our hook disabled, failing or hanging, beside another tool's hook."""
    trial, task = stamp(f"coexist_{variant}", agent), f"{int(TASKS[agent]) + 10}_8"
    ops = [edit_op(lab, f"c{i}.txt") for i in range(1, 4)]
    mark = lab.dir / f"{trial}.unrelated"
    opts = {"off": {"hooks": "off"}, "broken": {"handler": "echo probe failure >&2; exit 2"},
            "slow": {"handler": "sleep 20", "timeout": 2}}[variant]
    before = lab.guard()
    handle = lab.start(agent, trial, f"agent-pick-{task}", prompt_for(ops, agent),
                       claims=[task], persist=True, unrelated=f"echo x >>{mark}", **opts)
    status = lab.wait(handle, 240)
    ran = len(mark.read_text().splitlines()) if mark.exists() else 0
    rows = json.loads(lab.store.read_text())["sessions"] if lab.store.exists() else []
    finish(lab, handle, ops, [], status, before, handler=variant, unrelated_hook_runs=ran,
           session_records=len(rows))


# --- synthetic cases: no agent, no turn --------------------------------------


class Stand:
    """A live process standing in for an agent, so locks can name it."""

    def __init__(self):
        self.proc = subprocess.Popen(["sleep", "600"])
        self.entry = {"pid": self.proc.pid, "start": probe.proc_stat(self.proc.pid)[1]}

    def chain(self, kind, *outer):
        return [{**self.entry, "kind": kind}, *outer]

    def stop(self):
        self.proc.kill()
        self.proc.wait()


def synthetic_event(lab, agent, path, chain, fetch=True, call="c1", cwd=None, tool_input=None,
                    session="synthetic"):
    tool = {"claude": "Edit", "codex": "apply_patch", "opencode": "patch"}[agent]
    if tool_input is None:
        tool_input = {"file_path": str(path)} if agent == "claude" else {
            "command": f"*** Begin Patch\n*** Update File: {path}\n@@\n-a\n+b\n*** End Patch\n"}
    ctx = {"main": str(lab.shared), "store": str(lab.store), "tokens": lab.roots,
           "chain": chain, "fetch": fetch, "pane_pid": chain[-1]["pid"] if chain else ""}
    return probe.sanitize(agent, {
        "hook_event_name": "PostToolUse", "tool_name": tool, "session_id": session,
        "tool_use_id": call, "cwd": str(cwd or lab.shared), "tool_input": tool_input}, ctx)


def replay(lab, agent):
    """Delivery shapes that no isolated live trial can produce safely."""
    out = []

    def case(name, op, events, truths):
        data = {"id": f"replay_{name}-{agent}", "agent": agent, "version": "replay",
                "versions": {agent: "replay"}, "source": "synthetic", "model": "none",
                "framework": lab.sha[:12], "mode": "replay", "exit": 0, "guard_changed": [],
                "operations": [op.record()], "calls": [], "events": events, "truth": truths}
        data["judged"] = probe.judge_trial(data)
        probe.write_json(lab.out / f"{data['id']}.json", data)
        out.append(data)

    def edited(name):
        op = edit_op(lab, f"{name}.txt")
        path = next(iter(op.files))
        path.write_text(path.read_text().replace("old", "new"))
        return op, path

    a, b = f"{TASKS[agent]}_21", f"{TASKS[agent]}_22"
    one, two = Stand(), Stand()
    lab.store.unlink(missing_ok=True)
    if agent != "opencode":  # the framework records no OpenCode sessions
        lab.store.write_text(json.dumps({"sessions": [
            {"codeagent_session_id": "synthetic", "task_id": a}]}))
    try:
        lab.lock(a, one.entry["pid"])
        op, path = edited("daemon")
        case("daemon", op, [synthetic_event(lab, agent, path, two.chain(agent))],
             truth(lab, op, "daemon_delivery", a))
        op, path = edited("pid_reuse")
        ghost = [{**one.entry, "start": "1", "kind": agent}]
        case("pid_reuse", op, [synthetic_event(lab, agent, path, ghost,
                                                 session="another")],
             truth(lab, op, "pid_reuse", ""))
        op, path = edited("duplicate")
        event = synthetic_event(lab, agent, path, one.chain(agent))
        case("duplicate", op, [event, dict(event)], truth(lab, op, "duplicate", a))
        op, path = edited("no_remote")
        hidden = lab.origin.rename(lab.dir / "hidden.git")
        event = synthetic_event(lab, agent, path, one.chain(agent))
        hidden.rename(lab.origin)
        case("no_remote", op, [event], truth(lab, op, "fetch_failure", a))
        op, path = edited("delayed")
        lab.lock(a, one.entry["pid"], release=True)
        lab.lock(b, one.entry["pid"])
        case("delayed", op, [synthetic_event(lab, agent, path, one.chain(agent))],
             truth(lab, op, "delayed_callback", a))
        lab.lock(b, one.entry["pid"], release=True)
        op, path = edited("released")
        case("released", op, [synthetic_event(lab, agent, path, one.chain(agent))],
             truth(lab, op, "released", ""))
    finally:
        one.stop()
        two.stop()
    return out


class OwnershipModel:
    """Test-only model of a local ownership record that claims and releases
    would update, to compare its answers with the lock sources. Not a design
    for the production writer.

    current: what a record deleted on release would answer now.
    at_edit: what a record that keeps claim intervals answers for the edit time.
    """

    def __init__(self):
        self.rows, self.clock = [], 1_900_000_000

    def tick(self):
        self.clock += 1
        return self.clock

    def claim(self, task, who):
        self.rows.append({"task": task, "who": (who["pid"], who["start"]),
                          "since": self.tick(), "until": None})

    def release(self, task):
        for row in self.rows:
            if row["task"] == task and row["until"] is None:
                row["until"] = self.tick()

    @staticmethod
    def _one(tasks):
        return tasks[0] if len(tasks) == 1 else ""

    def current(self, who):
        return self._one([r["task"] for r in self.rows if r["until"] is None
                          and r["who"] == (who["pid"], who["start"])])

    def at_edit(self, who, when):
        return self._one([r["task"] for r in self.rows
                          if r["who"] == (who["pid"], who["start"]) and r["since"] <= when
                          and (r["until"] is None or when < r["until"])])


def ownership(lab, agent="claude"):
    """Claim, release, switch and resume, through the real lock script, read back
    from each source. `lost` drops the model's update, as a crash would."""
    cases = []
    model, one, two = OwnershipModel(), Stand(), Stand()

    def dated():
        """One clock for lock commits and edits, so no case needs a sleep."""
        return {"GIT_COMMITTER_DATE": f"@{model.tick()} +0000"}

    a, b, c = (f"{TASKS[agent]}_{n}" for n in (31, 32, 33))
    ref = probe.LOCK_REF

    def claim(task, who, lost=False):
        lab.lock(task, who.entry["pid"], env=dated())
        if not lost:
            model.claim(task, who.entry)

    def release(task, lost=False):
        lab.lock(task, one.entry["pid"], release=True, env=dated())
        if not lost:
            model.release(task)

    def case(name, want, who, edited_at=None, reachable=True):
        actor = who.chain(agent)[0]
        local = probe.read_locks_local(lab.shared, actor)
        fetched = probe.read_locks_fetched(lab.shared, actor)
        when = model.tick() if edited_at is None else edited_at
        named = {"lock": probe.single_task(local), "lock_fetched": probe.single_task(fetched),
                 "record": model.current(who.entry),
                 "record_at_edit": model.at_edit(who.entry, when),
                 "lock_history": probe.single_task(probe.read_lock_history(
                     lab.origin, "refs/heads/aitask-locks", actor, when))}
        cases.append({"case": name, "want": want, "named": named, "reachable": reachable,
                      "verdict": {k: "withheld" if not v else
                                  ("correct" if v == want else "wrong")
                                  for k, v in named.items()}})

    def fresh():
        """Both tasks free, nothing recorded."""
        for task in (a, b):
            lab.lock(task, one.entry["pid"], release=True, env=dated())
        model.rows.clear()

    try:
        fresh()
        claim(a, one)
        only_a = lab.remote_locks()[0]
        case("claimed", a, one)
        edited = model.tick()
        release(a)
        case("released", "", one)
        claim(b, one)
        case("switched", b, one)
        case("lookup_after_switch", a, one, edited_at=edited)
        run("git", "-C", lab.shared, "update-ref", ref, only_a)
        case("local_ref_rewound", b, one, reachable=False)
        run("git", "-C", lab.shared, "fetch", "-q", "origin")
        claim(a, one)
        case("two_claims_held", b, one)
        case("nested_or_other_process", "", two)

        fresh()
        claim(a, one)
        release(a)
        claim(a, two)
        case("resumed_in_new_process", a, two)
        case("old_process_after_resume", "", one)

        fresh()
        claim(a, one)
        release(a, lost=True)
        case("release_event_lost", "", one)
        claim(b, one)
        case("release_event_lost_then_switch", b, one)

        fresh()
        claim(a, one, lost=True)
        case("claim_event_lost", a, one)

        fresh()
        claim(a, one)
        other = lab.dir / "other_clone"
        run("git", "clone", "-q", lab.origin, other)
        for key, val in (("user.email", EMAIL), ("user.name", "probe")):
            run("git", "-C", other, "config", key, val)
        run(other / ".aitask-scripts/aitask_lock.sh", "--unlock", a, cwd=other,
            env={**lab.env, **dated()})
        case("released_from_another_clone", "", one)
        run("git", "-C", lab.shared, "fetch", "-q", "origin")
        case("same_after_any_local_fetch", "", one)

        fresh()
        claim(a, one)
        edited = model.tick()
        release(a)
        claim(b, one)
        # An unrelated lock from a machine whose clock is behind the edit.
        lab.lock(c, two.entry["pid"], env={"GIT_COMMITTER_DATE": f"@{edited - 1} +0000"})
        case("late_lookup_after_a_slow_clock", a, one, edited_at=edited)
        lab.lock(c, two.entry["pid"], release=True, env=dated())

        fresh()
        # Another machine's lock whose pid and start time match this process.
        fake = lab.dir / "other_host"
        fake.mkdir()
        (fake / "hostname").write_text("#!/bin/sh\necho other-machine\n")
        (fake / "hostname").chmod(0o755)
        lab.lock(a, one.entry["pid"], env={**dated(), "PATH": f"{fake}:{lab.env['PATH']}"})
        case("same_process_ids_on_another_host", "", one)
    finally:
        one.stop()
        two.stop()
    probe.write_json(lab.out / "ownership.json", {"ownership": cases})
    return cases


def percentile(values, q):
    values = sorted(values)
    return round(values[min(len(values) - 1, int(q * len(values)))], 2)


def bench(lab, agent, count=200):
    """Handler cost against a no-op handler. The remote is a local directory, so
    the fetched figures exclude any network time."""
    stand = Stand()
    spread = {}
    try:
        lab.lock(f"{TASKS[agent]}_23", stand.entry["pid"])
        path = lab.shared / "src/seed.txt"
        ctx = {"main": str(lab.shared), "store": str(lab.store), "tokens": lab.roots,
               "chain": stand.chain(agent)}
        payload = json.dumps({"tool_name": "Edit", "session_id": "s", "tool_use_id": "t",
                              "tool_input": {"file_path": str(path)}, "cwd": str(lab.shared)})
        for name, fetch in (("noop", None), ("local", False), ("fetched", True)):
            trial = f"bench_{name}"
            (lab.dir / "events" / trial).mkdir()
            (lab.dir / f"{trial}.ctx.json").write_text(json.dumps({**ctx, "fetch": fetch}))
            argv = ["/usr/bin/python3", "-I", "-c", "import sys; sys.stdin.read()"] \
                if fetch is None else lab.capture_argv(agent, trial)
            times = []
            for _ in range(count):
                begin = time.monotonic()
                run(*argv, stdin=payload)
                times.append((time.monotonic() - begin) * 1e3)
            spread[name] = {"n": count, "p50": percentile(times, .5),
                            "p95": percentile(times, .95)}
            events = lab.events(trial)
            for part in ("session", "lock_local", "lock_fetched", "destination"):
                vals = [e["ms"][part] for e in events]
                if vals:
                    spread[name][part] = {"p50": percentile(vals, .5),
                                          "p95": percentile(vals, .95)}
    finally:
        stand.stop()
    probe.write_json(lab.out / "bench.json", {"synthetic_ms": spread})
    print(json.dumps(spread))


def version_of(agent):
    words = run(BINARIES[agent], "--version").stdout.split()
    return words[0 if agent == "claude" else 1].lstrip("v")


#: Scenarios that start no agent.
OFFLINE = ("replay", "bench", "ownership")


def setup_env(lab) -> dict:
    """The environment for `ait setup`: never the caller's HOME or framework root."""
    home = lab.dir / "setup_home"
    home.mkdir(exist_ok=True)
    return {**{k: v for k, v in lab.env.items() if k != "AITASKS_HOME"}, "HOME": str(home)}


def install_edit_hook(lab, agents=("claude",)):
    """This checkout's edit capture, installed in the scratch project."""
    for rel in ("ait", ".aitask-scripts/aitask_setup.sh", ".aitask-scripts/aitask_edit_hook.sh",
                ".aitask-scripts/aitask_who_edits.sh", ".aitask-scripts/lib/claude_edit_hook.py",
                ".aitask-scripts/lib/claude_edit_hook.json",
                ".aitask-scripts/lib/codex_edit_hook.py",
                ".aitask-scripts/lib/edit_observations.py"):
        shutil.copy(REPO / rel, lab.shared / rel)
    if "codex" in agents:
        (lab.shared / ".codex").mkdir(exist_ok=True)
        (lab.shared / ".codex/config.toml").touch()
    for agent in agents:
        run("bash", lab.shared / ".aitask-scripts/aitask_setup.sh", CAPTURE_FLAGS[agent],
            cwd=lab.shared, env=setup_env(lab))


CAPTURE_FLAGS = {"claude": "--with-edit-capture", "codex": "--with-codex-edit-capture"}


def session_tag(agent, native) -> str:
    """What `ait who-edits` should print for one native session id."""
    return "…" + native[-8:] if agent == "codex" else native[:8]


def observed_rows(out) -> tuple:
    """(path, [[session tag, task, level]]) in the order `ait who-edits` shows.
    Whatever a row says is kept, so an unexpected one cannot go unnoticed."""
    part = out.split("Observed edits\n")[1].split("Declared in plans")[0]
    return out.split("   (checkout ")[0], [
        [m[2], m[0] or "-", m[1] or "none"] for m in re.findall(
            r"^  (?:t(\S+)|no task) +(\S*?) *(?:Claude Code|Codex), session ([^,]+),",
        part, re.M)]


def judge_rows(out, path, want) -> tuple:
    """(rows, wrong) for one lookup. `want` lists the harness's own knowledge,
    latest edit first. A session's n-th row must carry its n-th expected task, so
    a name on the wrong session, edit or path is wrong. No name is never wrong."""
    shown, rows = observed_rows(out)
    wrong = [] if shown == path else [f"asked about {path}, answered {shown}"]
    seen = {}
    for session, task, level in rows:
        n = seen[session] = seen.get(session, -1) + 1
        tasks = [t for s, t, _ in want if s == session]
        if task != "-" and task != (tasks[n] if n < len(tasks) else None):
            wrong.append(f"{path}: session {session}: {level} {task}")
    return rows, wrong


def edit_session(lab, agent, trial, task, steps, **opts):
    """Start one interactive session with one edit call per (file, old, new)."""
    return lab.start(agent, trial, f"agent-pick-{task}", prompt_for([argparse.Namespace(
        text=f"In the file `{path}` change the line `{old}` to `{new}`.")
        for path, old, new in steps], agent), claims=[task], interactive=True, **opts)


def session_ids(lab, handle) -> list:
    rows = json.loads(lab.store.read_text())["sessions"] if lab.store.exists() else []
    return [r["codeagent_session_id"] for r in rows if handle and r["pane_id"] == handle["pane"]]


def patch_groups(events) -> list:
    """The files that each patch of a session named together."""
    return [sorted((d["op"], d["token"]) for d in e["destinations"])
            for e in events if "destinations" in e]


def report_names(lab, trial, result, looks, before, passed, exercised=True):
    """Save one naming run. Anything but the exact expected rows fails it, and a
    wrong name also ends the batch. `exercised` is False when the agent did not
    make the calls that the run is about: then it proves nothing."""
    result["guard_changed"] = changed = probe.guard_compare(before, lab.guard())
    probe.write_json(lab.out / f"{trial}.json", result)
    (lab.out / f"{trial}.txt").write_text("\n\n".join(f"## {k}\n{v}" for k, v in looks.items()))
    print(json.dumps(result, indent=1))
    if changed:
        raise GuardChanged(f"{trial}: {', '.join(changed)}")
    if result["wrong"]:
        raise GuardChanged(f"{trial}: a wrong name was shown, see {trial}.json")
    if not exercised:
        raise RuntimeError(f"{trial}: inconclusive, the agent did not make the planned calls")
    if not passed:
        raise RuntimeError(f"{trial}: not the expected names, or the agent did not wait")


def who_edits(lab, agent, other=None):
    """The shipped hook and `ait who-edits`, on two sessions sharing one file.

    One session switches tasks halfway. The harness's own capture hook runs
    beside the shipped one, supplies the call ids and holds the agent during the
    switch. Its next edit must wait for that hook. Each session's callbacks are
    compared with that session's own transcript. The second session belongs to
    `other`, by default the same agent. Two turns.
    """
    other = other or agent
    agents = {"a": agent, "b": other}
    VERSIONS[other] = version_of(other)
    a, b, c = (f"{TASKS[agent]}_{n}" for n in (51, 52, 53))
    before = lab.guard()
    install_edit_hook(lab, sorted({agent, other}))
    both, after = lab.shared / "src/both.txt", lab.shared / "src/after.txt"
    both.write_text("alpha one\n\nfiller\n\nbravo one\n")
    after.write_text("charlie one\n")
    run("git", "-C", lab.shared, "add", "-A")
    run("git", "-C", lab.shared, "commit", "-qm", "who-edits fixture")

    def text(who, *steps):
        return prompt_for([argparse.Namespace(text=t) for t in steps], who)

    def look(path, *flags):
        return run(lab.shared / "ait", "who-edits", *flags, "--", path,
                   cwd=lab.shared, env=lab.env).stdout

    looks, state = {}, {}
    first, second = stamp("who_a", agent), stamp("who_b", other)

    def on_event(record):
        if "$SHARED/src/both.txt" not in {d["token"] for d in record.get("destinations", [])} \
                or "switched" in state:
            return
        time.sleep(1.2)  # an answer needs edits and lock changes in different seconds
        state["b"] = lab.start(other, second, f"agent-pick-{b}", text(
            other, f"In the file `{both}` change the line `bravo one` to `bravo two`."),
            claims=[b], interactive=True)
        state["b_exit"] = lab.wait(state["b"], 40)
        time.sleep(1.2)
        for key, flags in (("offline", ()), ("fetched", ("--fetch",))):
            looks[f"before commit, {key}"] = look(both, *flags)
        lab.lock(a, state["a"]["pid"], release=True)
        lab.lock(c, state["a"]["pid"])
        time.sleep(1.2)
        # Right before the release: the agent must not have gone on by itself.
        state["waited"] = after.read_text() == "charlie one\n" \
            and not list((lab.dir / "events" / first).glob("*.expired"))
        state["switched"] = time.time()

    state["a"] = lab.start(agent, first, f"agent-pick-{a}", text(
        agent, f"In the file `{both}` change the line `alpha one` to `alpha two`.",
        f"In the file `{after}` change the line `charlie one` to `charlie two`.",
        f"Read `{both}` again, then change its line `alpha two` to `alpha three`."),
        claims=[a], interactive=True, timeout=120,
        ctx={"hold_after": ["$SHARED/src/both.txt"], "hold_seconds": 100})
    status = lab.wait(state["a"], 200, on_event)
    time.sleep(1.2)
    run("git", "-C", lab.shared, "commit", "-qam", "both sessions")
    looks["after commit, both.txt"] = look(both, "--fetch")
    looks["after commit, after.txt"] = look(after, "--fetch")

    delivery, native = {}, {}
    for name in ("a", "b"):
        handle = state.get(name)
        ids = session_ids(lab, handle)
        try:
            if len(ids) != 1:
                raise Untested(f"{len(ids)} session records for the pane")
            native[name] = ids[0]
            made = [k["id"] for k in lab.transcript_calls(agents[name], ids[0])
                    if k["ok"]]
            events = [(p.stat().st_mtime, json.loads(p.read_text())) for p in sorted(
                (lab.dir / "events" / handle["trial"]).glob("*.json"))]
            events = [(t, e) for t, e in events if e.get("event") == "PostToolUse"]
            got = [e["call"] for _, e in events]
            if not got or not made:
                raise Untested(f"{len(got)} callbacks, {len(made)} calls")
            if agents[name] == "codex":  # other ids in its hook than in its transcript
                delivery[name] = {"calls": len(made), "callbacks": len(got),
                                  "ids": "not comparable"}
                continue
            late = [e["call"] for t, e in events if name == "a" and t > state.get("switched", t)
                    and e["call"] == made[0]]
            delivery[name] = {
                "calls": len(made), "callbacks": len(got), "repeated": len(got) - len(set(got)),
                "without_call": len(set(got) - set(made)), "missed": len(set(made) - set(got)),
                "late": len(late)}
        except Untested as exc:
            delivery[name] = {"untested": str(exc)}

    # The harness knows which session edited what, and when.
    found, wrong, as_expected = {}, [], None
    tag = {k: session_tag(agents[k], v) for k, v in native.items()}
    if len(set(tag.values())) == 2:
        one = [[tag["b"], b, "probably"], [tag["a"], a, "probably"]]
        sure = [[s, t, "confirmed"] for s, t, _ in one]
        moved = [[tag["a"], c, "probably"]]
        want = {"before commit, offline": ("src/both.txt", one),
                "before commit, fetched": ("src/both.txt", sure),
                "after commit, both.txt": ("src/both.txt", moved + sure),
                "after commit, after.txt": ("src/after.txt", moved)}
        for key, out in looks.items():
            found[key], bad = judge_rows(out, *want[key])
            wrong += [f"{key}: {w}" for w in bad]
        as_expected = found == {k: rows for k, (_, rows) in want.items()}
    else:
        wrong = None  # untested: the two sessions could not be told apart
    used = sorted({agent, other})
    report_names(lab, first, {
        "id": first, "agent": agent, "other": other,
        "versions": {k: VERSIONS[k] for k in used}, "models": {k: MODELS[k] for k in used},
        "exit": [status, state.get("b_exit")], "wrong": wrong, "as_expected": as_expected,
        "waited_for_hook": state.get("waited"), "found": found, "sessions": tag,
        "delivery": delivery}, looks, before, as_expected is True and state.get("waited") is True)


def who_edits_patches(lab, agent):
    """Patches with several files, a move and a delete, then one patch across the
    shared checkout and the task's own worktree. Two turns, one session each."""
    a, b = (f"{TASKS[agent]}_{n}" for n in (61, 62))
    before = lab.guard()
    install_edit_hook(lab, [agent])
    src = lab.shared / "src"
    for name in ("m1", "m2", "old name", "gone", "pair"):
        (src / f"{name}.txt").write_text(f"{name} one\n")
    run("git", "-C", lab.shared, "add", "-A")
    run("git", "-C", lab.shared, "commit", "-qm", "patch fixture")
    tree = worktree(lab, b)
    first, second = stamp("patch_a", agent), stamp("patch_b", agent)
    one = "With ONE single patch, "
    runs = {
        "a": (first, a, lab.shared, [
            f"{one}change `m1 one` to `m1 two` in `{src / 'm1.txt'}`, change `m2 one` to "
            f"`m2 two` in `{src / 'm2.txt'}`, and create `{src / 'made.txt'}` with the line "
            "`made`.",
            f"{one}using `*** Update File:` and `*** Move to:`, move `{src / 'old name.txt'}` "
            f"to `{src / 'new name.txt'}` and change its line `old name one` to `new name`.",
            f"Delete `{src / 'gone.txt'}` with a patch that uses `*** Delete File:`."]),
        "b": (second, b, tree, [
            f"{one}change the line `pair one` to `pair two` in two files: "
            f"`{src / 'pair.txt'}` (write this absolute path in the patch) and "
            "`src/pair.txt` (write this relative path, it is in your directory)."])}
    status, tag = {}, {}
    for name, (trial, task, cwd, steps) in runs.items():
        handle = lab.start(agent, trial, f"agent-pick-{task}", prompt_for(
            [argparse.Namespace(text=t) for t in steps], agent), claims=[task], cwd=cwd,
            interactive=True)
        status[name] = lab.wait(handle, 150)
        ids = session_ids(lab, handle)
        tag[name] = session_tag(agent, ids[0]) if len(ids) == 1 else ""
    time.sleep(1.2)
    want = {f"src/{n}.txt": [[tag["a"], a, "confirmed"]]
            for n in ("m1", "m2", "made", "old name", "new name", "gone")}
    want["src/pair.txt"] = [[tag["b"], b, "confirmed"]]
    looks, found, wrong = {}, {}, []
    for path, rows in want.items():
        looks[path] = run(lab.shared / "ait", "who-edits", "--fetch", "--", path,
                          cwd=lab.shared, env=lab.env).stdout
        found[path], bad = judge_rows(looks[path], path, rows)
        wrong += bad
    own = run(lab.shared / "ait", "who-edits", "--", str(tree / "src/pair.txt"),
              cwd=lab.shared, env=lab.env).stdout
    looks["the same path in the worktree"] = own
    worktree_rows, bad = judge_rows(own, "src/pair.txt", [])
    wrong += bad
    landed = {
        "patches": (src / "m1.txt").read_text() + (src / "m2.txt").read_text()
        + (src / "made.txt").read_text() + (src / "new name.txt").read_text()
        == "m1 two\nm2 two\nmade\nnew name\n" if (src / "new name.txt").exists()
        and (src / "made.txt").exists() else False,
        "gone": not (src / "gone.txt").exists() and not (src / "old name.txt").exists(),
        "both trees": [(top / "src/pair.txt").read_text() for top in (lab.shared, tree)]
        == ["pair two\n"] * 2}
    result = {
        "id": first, "agent": agent, "versions": {agent: VERSIONS[agent]},
        "models": {agent: MODELS[agent]}, "exit": status, "sessions": tag, "wrong": wrong,
        "found": found, "landed": landed, "worktree_rows": worktree_rows,
        "patches": {name: patch_groups(lab.events(runs[name][0])) for name in runs}}
    result["as_expected"] = found == want and worktree_rows == []
    result["exercised"] = result["patches"] == PLANNED_PATCHES
    report_names(lab, first, result, looks, before,
                 result["as_expected"] and all(landed.values()), result["exercised"])


#: What `who_edits_patches` asks for. The same files changed by more, smaller
#: patches would end in the same state without testing any of this.
PLANNED_PATCHES = {
    "a": [[("Add File", "$SHARED/src/made.txt"), ("Update File", "$SHARED/src/m1.txt"),
           ("Update File", "$SHARED/src/m2.txt")],
          [("Move to", "$SHARED/src/new name.txt"), ("Update File", "$SHARED/src/old name.txt")],
          [("Delete File", "$SHARED/src/gone.txt")]],
    "b": [[("Update File", "$SHARED/src/pair.txt"), ("Update File", "$TASKWT/src/pair.txt")]]}


SCENARIOS = {"canary": canary, "operations": operations, "switch": switch,
             "manual": manual, "nested_same": nested, "nested_other": nested_other,
             "resume": resume, "destinations": destinations, "replay": replay,
             "bench": bench, "ownership": ownership, "subagent": subagent,
             "who_edits": who_edits, "who_edits_patches": who_edits_patches,
             "who_edits_mixed": partial(who_edits, other="claude"),
             "switch_tui": partial(switch, interactive=True),
             **{f"tui{n}": partial(tui, number=n) for n in (1, 2, 3, 4, 5, 6)},
             **{f"coexist_{v}": partial(coexist, variant=v) for v in ("off", "broken", "slow")}}


def run_batch(runs, ledger, out, wave=1, keep=False, budget=None) -> int:
    """Run scenarios in order. A guard change ends the batch, and every later
    batch with the same output folder, until someone has looked at it. A nested
    trial involves two agents, so stopping only one lane would not be enough."""
    stop, failed = out / "guard_stop", 0
    for item in runs:
        name, _, agent = item.partition(":")
        live = name not in OFFLINE
        if live and stop.exists():
            print(f"GUARD_STOP:{item}: not started. Protected state changed earlier "
                  f"({stop.read_text().strip()}). Check it, then remove {stop}")
            return 1
        if not BINARIES[agent]:
            print(f"SKIP:{item}: {agent} is not installed")
            continue
        VERSIONS[agent] = version_of(agent)
        lab = Lab(ledger, out, wave, tmux=live)
        lab.budget = budget
        before, changed = lab.guard() if live else {}, ""
        try:
            if live:  # before the scenario, which may reserve turns on its own
                check_layout(lab.dir, Path.home())
            SCENARIOS[name](lab, agent)
        except GuardChanged as exc:
            changed = str(exc)
        except probe.LedgerError as exc:
            print(f"REFUSED:{item}: {exc}")
            failed = 1
        except (Skip, RuntimeError, subprocess.TimeoutExpired) as exc:
            print(f"STOPPED:{item}: {exc}")
            failed = 1
        finally:
            lab.close(keep)
            # Again after the agents are gone, also for a trial that never saved.
            if live and not changed:
                changed = ", ".join(probe.guard_compare(before, lab.guard()))
            if changed:
                stop.write_text(f"{item}: {changed}\n")
        if changed:
            print(f"GUARD_STOP:{item}: {changed}. No further trial is started.")
            return 1
    return failed


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ledger", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--wave", type=int, default=1)
    ap.add_argument("--budget", type=int, help="refuse turns beyond this total")
    ap.add_argument("--model", help="another Claude model for these runs")
    ap.add_argument("--keep", action="store_true")
    ap.add_argument("runs", nargs="+")
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    if args.model:
        MODELS["claude"] = args.model
        STRINGS["claude"] = "claudecode/" + re.sub(
            r"^claude-(\w+)-(\d+)-(\d+)$", r"\1\2_\3", args.model)
    ns = subprocess.run(["unshare", "--user", "--map-current-user", "--keep-caps", "--mount",
                         "--propagation", "private", "setpriv", "--ambient-caps=-all",
                         "--inh-caps=-all", "true"], capture_output=True)
    if ns.returncode:
        print("SKIP: private mount namespaces are unavailable; no live trial can protect "
              "personal configuration")
        return 0
    try:
        probe.ledger_total(args.ledger)
    except probe.LedgerError as exc:
        print(f"REFUSED: {exc}")
        return 1
    return run_batch(args.runs, args.ledger, args.out, args.wave, args.keep, args.budget)


if __name__ == "__main__":
    sys.exit(main())
