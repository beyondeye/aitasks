"""Shared test scaffolding for the shadow `>ap` tests (t2419).

* `write_stub_codex(dir)` installs an executable `codex` stub that mimics the
  measured codex-cli 0.173.0 `execpolicy check` contract:
  `codex execpolicy check --rules F -- argv…` prints
  `{"matchedRules":[…],"decision":"allow"}` on a match and `{"matchedRules":[]}`
  (no `decision`) otherwise, exit 0 either way; a rules file whose inline
  `not_match` example matches its own pattern fails to load (exit 1).
  Knobs: STUB_CODEX_LOG (append one line per invocation), STUB_CODEX_SLEEP
  (seconds to sleep inside `execpolicy check`), and a rules file containing
  the text STUB_BROKEN fails to load.
* `PrivateTmux` runs a private tmux server (unique -L name under a scratch
  TMUX_TMPDIR) holding one pane that prints a fixture and sleeps, so the real
  capture helper reads it exactly as it reads a followed agent.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import textwrap
import time
import uuid

STUB_CODEX = textwrap.dedent('''\
    #!/usr/bin/env python3
    import json, os, re, sys, time
    args = sys.argv[1:]
    log = os.environ.get("STUB_CODEX_LOG")
    if log:
        with open(log, "a") as f:
            f.write(json.dumps([os.path.abspath(sys.argv[0])] + args) + "\\n")
    if args[:1] == ["--version"]:
        print("codex-cli 0.0.0-stub")
        sys.exit(0)
    if args[:2] != ["execpolicy", "check"]:
        sys.exit(2)
    rules = args[args.index("--rules") + 1]
    argv = args[args.index("--") + 1:]
    sleep = float(os.environ.get("STUB_CODEX_SLEEP") or 0)
    if sleep:
        time.sleep(sleep)
    text = open(rules, encoding="utf-8").read()
    if "STUB_BROKEN" in text:
        print("failed to parse policy", file=sys.stderr)
        sys.exit(1)

    def field(block, name):
        m = re.search(r"^\\s*" + name + r" = (.*),\\s*$", block, re.M)
        return json.loads(m.group(1)) if m else None

    def matches(pattern, cmd):
        if len(cmd) < len(pattern):
            return False
        return all(c in (p if isinstance(p, list) else [p]) for p, c in zip(pattern, cmd))

    hits, decision = [], None
    order = {"allow": 0, "prompt": 1, "forbidden": 2}
    for block in re.findall(r"prefix_rule\\((.*?)\\n\\)", text, re.S):
        pattern = field(block, "pattern")
        dec = field(block, "decision") or "allow"
        for bad in field(block, "not_match") or []:
            if matches(pattern, bad):
                print("expected example to not match rule", file=sys.stderr)
                sys.exit(1)
        if matches(pattern, argv):
            hits.append({"prefixRuleMatch": {"matchedPrefix": pattern, "decision": dec}})
            if decision is None or order[dec] > order[decision]:
                decision = dec
    out = {"matchedRules": hits}
    if decision:
        out["decision"] = decision
    print(json.dumps(out))
''')


def write_stub_codex(directory: str) -> str:
    os.makedirs(directory, exist_ok=True)
    path = os.path.join(directory, "codex")
    with open(path, "w", encoding="utf-8") as f:
        f.write(STUB_CODEX)
    os.chmod(path, 0o755)
    return path


def path_without_codex(prefix_dirs=()) -> str:
    """PATH with every directory holding a `codex` removed, prefixed by dirs."""
    keep = [d for d in os.environ.get("PATH", "").split(os.pathsep)
            if d and not os.path.exists(os.path.join(d, "codex"))]
    return os.pathsep.join(list(prefix_dirs) + keep)


class PrivateTmux:
    """A private tmux server with one fixture-printing pane."""

    def __init__(self, base: str):
        self.tmpdir = tempfile.mkdtemp(prefix="tmx", dir=base)
        self.sock = f"ait_t2419_{uuid.uuid4().hex[:8]}"
        self.env = {k: v for k, v in os.environ.items() if k not in ("TMUX", "TMUX_PANE")}
        self.env["TMUX_TMPDIR"] = self.tmpdir
        self.env["AITASKS_TMUX_SOCKET"] = self.sock
        self.pane = None

    def tmux(self, *args: str) -> str:
        r = subprocess.run(["tmux", "-L", self.sock, *args], env=self.env,
                           capture_output=True, text=True, timeout=30)
        if r.returncode != 0:
            raise RuntimeError(f"tmux {args}: {r.stderr}")
        return r.stdout

    @staticmethod
    def _cmd(fixture_file: str) -> str:
        return f"printf '\\033[H\\033[2J'; cat '{fixture_file}'; exec sleep 100000"

    def start(self, fixture_file: str, cwd: str) -> str:
        out = self.tmux("new-session", "-d", "-x", "200", "-y", "50", "-c", cwd,
                        "-P", "-F", "#{pane_id}", self._cmd(fixture_file))
        self.pane = out.strip()
        self.wait_for(fixture_file)
        return self.pane

    def swap(self, fixture_file: str, cwd: str) -> None:
        self.tmux("respawn-pane", "-k", "-t", self.pane, "-c", cwd, self._cmd(fixture_file))
        self.tmux("clear-history", "-t", self.pane)
        self.wait_for(fixture_file)

    def wait_for(self, fixture_file: str, timeout: float = 10.0) -> None:
        with open(fixture_file, encoding="utf-8") as f:
            want = [ln.strip() for ln in f.read().splitlines() if ln.strip()][-1]
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if want in self.tmux("capture-pane", "-p", "-t", self.pane):
                return
            time.sleep(0.05)
        raise RuntimeError("fixture never appeared in the pane")

    def close(self) -> None:
        subprocess.run(["tmux", "-L", self.sock, "kill-server"], env=self.env,
                       capture_output=True, timeout=30)
        shutil.rmtree(self.tmpdir, ignore_errors=True)
