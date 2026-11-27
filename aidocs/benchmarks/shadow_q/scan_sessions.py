#!/usr/bin/env python3
"""Numbers-only scan of local shadow sessions for `>q`, `>qd`, `>pd` answers (t2368).

For every user message that invokes one of the shadow shortcodes, the scan takes
the last assistant message of that turn and counts, per
(code, model, base-instruction length, skill text):

* ``n`` and the median answer length in characters;
* ``labels``: answers with labelled ``Pros:`` / ``Cons:`` lines (the old form);
* ``blocks``: answers with a Pros block and a Cons block in the new form, a
  line that is only ``Pros`` / ``**Pros**`` (colon optional) followed by a list
  item, and the same for Cons;
* ``pairs``: the median number of such block pairs per answer.

**It never prints, copies or stores answer text.** aitasks is public and the
sessions quote private projects. Output is counts only.

Skill text (``old`` / ``new`` / ``unknown``) is positive evidence only: the
output of a tool call that read the relevant rendered skill file
(``aitask-shadow-<profile>…/SKILL.md`` for q and qd, ``…/plan-decisions.md``
for pd) before the answer. ``new`` and ``old`` each need a sentence that
exists only in that text. The output must be attributable to that file:

* the path must match exactly (``SKILL.md.bak`` is another file);
* the call must hold one plain read of it (``cat``, ``sed -n``, ``nl``,
  ``head``, or a file-read tool) whose target is a literal pathname; any
  shell operator or redirection, spaced or not, makes it ambiguous;
* any other command in the same call must be one whose output cannot carry
  skill text (the context, profile and render helpers, ``--phase``).

A call that names the file but fails one of these is **ambiguous**. No read,
an ambiguous read, a read that holds neither sentence (a bounded read that
missed the section), or one that holds both is ``unknown``. The last read that
names the file before the answer decides, so an ambiguous one after a clean
one also gives ``unknown``.

Sessions launched by the replay harness are experiments and are skipped. They
are recognised from the session's recorded working directory or from a user
message that is the harness's launch command, never from text that quotes one.

Known limits:

* a turn's model is the last ``turn_context`` seen before its first answer
  text, at or after the ask when one follows it;
* a code that is mentioned, not invoked, in a short message is counted;
* commands are read from the call's ``cmd`` / ``command`` / ``file_path``
  strings; a call whose commands cannot be read that way is ambiguous;
* ``--exclude-task`` matches ``t<id>`` and a shadow launched for ``<id>``. A
  session that only saw the task's text by another route is not excluded;
* ``px`` and ``t`` rows are informational: the block columns do not describe
  what those codes ask for.

Usage:
    scan_sessions.py [--agent codex|claude] [--root DIR] [--months 2026-10,2026-11]
                     [--exclude-task ID]...
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import re
import statistics
import sys
from pathlib import Path

CODES = ("qd", "q", "pd", "px", "t")  # qd before q: a `>qd` is never a `>q`
CODE_RE = re.compile(r"(?<![\w>])>(" + "|".join(CODES) + r")\b")
MAX_ASK_CHARS = 400

# --- answer shape -----------------------------------------------------------------------

OLD_LABEL_RE = re.compile(r"(?im)^\W*\**\s*(pros|cons)\**\s*[::]")
_HEAD_RE = re.compile(r"^\s*(?:[-*•]\s+)?(?:#+\s*)?\**\s*(pros|cons)\s*\**\s*[::]?\s*\**\s*$", re.I)
_ITEM_RE = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+\S")


def old_label_answer(text: str) -> bool:
    """The old form: at least two line-leading ``Pros:`` / ``Cons:`` labels."""
    return len(OLD_LABEL_RE.findall(text)) >= 2


def block_counts(text: str) -> tuple[int, int]:
    """(pros blocks, cons blocks): a heading-only line followed by a list item."""
    lines = text.splitlines()
    counts = {"pros": 0, "cons": 0}
    for i, line in enumerate(lines):
        m = _HEAD_RE.match(line)
        if not m:
            continue
        nxt = next((x for x in lines[i + 1:] if x.strip()), "")
        if _ITEM_RE.match(nxt) and not _HEAD_RE.match(nxt):
            counts[m.group(1).lower()] += 1
    return counts["pros"], counts["cons"]


def has_blocks(text: str) -> bool:
    pros, cons = block_counts(text)
    return pros >= 1 and cons >= 1


def block_pairs(text: str) -> int:
    return min(block_counts(text))


# --- skill-text evidence ----------------------------------------------------------------

# The whole read target must be this path: no suffix (`.bak`), no other profile-less dir.
TARGET_RE = {
    "skill": re.compile(r"(?:^|/)aitask-shadow-[\w-]+/SKILL\.md$"),
    "pd": re.compile(r"(?:^|/)aitask-shadow-[\w-]+/plan-decisions\.md$"),
}
# Looser: does the call mention the file at all? (An ambiguous mention still decides: unknown.)
MENTION_RE = {
    "skill": re.compile(r"aitask-shadow-[\w-]+/SKILL\.md(?![\w.-])"),
    "pd": re.compile(r"aitask-shadow-[\w-]+/plan-decisions\.md(?![\w.-])"),
}
# Each sentence sits on one source line and exists in only one of the two texts.
MARKERS = {
    "skill": {"old": "**Explain the situation in simple words.**",
              "new": "**Work out the choices.**"},
    "pd": {"old": "For each, a short paragraph:",
           "new": "For each: a line naming the"},
}
EVIDENCE_FILE = {"q": "skill", "qd": "skill", "pd": "pd", "px": "skill", "t": "skill"}

_STR = r'"((?:[^"\\]|\\.)*)"'
_CMD_RE = re.compile(r'"?\b(cmd|command|file_path)"?\s*:\s*' + _STR)
# The target is a literal pathname: no glob, quote, variable, redirection or operator.
_PLAIN_READ_RE = re.compile(
    r"^(?:cat|nl(?:\s+-ba)?|sed\s+-n\s+'[0-9,p$]+'|head(?:\s+-n\s*\d+|\s+-\d+)?)\s+([\w./~@%+-]+)$")
# Anything that lets a second command or another input into the call, with or without spaces.
_SHELL_OP_RE = re.compile(r"[;|&<>`\n\\]|\$\(|\$\{")
# Commands whose output cannot carry skill text, so they may share a call with the read.
_SAFE_COMPANION_RE = re.compile(
    r"^(?:\./)?\.aitask-scripts/(?:aitask_shadow_context\.sh|aitask_skill_resolve_profile\.sh|"
    r"aitask_skill_render\.sh|aitask_shadow_capture\.sh\s+--phase)(?:\s+[\w.%-]+)*$")


def call_commands(call_text: str) -> list[tuple[str, str]]:
    """(key, value) for every ``cmd`` / ``command`` / ``file_path`` string in a tool call."""
    out = []
    for key, raw in _CMD_RE.findall(call_text):
        try:
            value = json.loads('"' + raw + '"')
        except ValueError:
            value = raw
        out.append((key, value.strip()))
    return out


def read_target(key: str, value: str) -> str | None:
    """The file a command plainly reads, or None when it is not a plain single-file read."""
    if key == "file_path":
        return value
    if _SHELL_OP_RE.search(value):
        return None
    m = _PLAIN_READ_RE.match(value)
    return m.group(1) if m else None


def classify_call(kind: str, call_text: str) -> str:
    """``none`` (does not concern the file) | ``clean`` (attributable read) | ``ambiguous``."""
    if not MENTION_RE[kind].search(call_text):
        return "none"
    commands = call_commands(call_text)
    reads = 0
    for key, value in commands:
        target = read_target(key, value)
        if target is not None and TARGET_RE[kind].search(target):
            reads += 1
        elif _SHELL_OP_RE.search(value) or not _SAFE_COMPANION_RE.match(value):
            return "ambiguous"
    return "clean" if reads == 1 else "ambiguous"


def classify_read(kind: str, output: str) -> str:
    old = MARKERS[kind]["old"] in output
    new = MARKERS[kind]["new"] in output
    if old == new:
        return "unknown"
    return "new" if new else "old"


def read_kinds(call_text: str) -> dict[str, str]:
    """Per evidence file this call concerns: ``clean`` or ``ambiguous``."""
    out = {}
    for kind in MARKERS:
        verdict = classify_call(kind, call_text)
        if verdict != "none":
            out[kind] = verdict
    return out


# --- session readers: both yield one event stream ----------------------------------------
# ("cwd", path) ("base", n) ("model", m) ("user", text) ("assistant", text)
# ("call", id, command) ("output", id, text)

def _flat(value) -> str:
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False)


def codex_events(raw: str):
    for line in raw.splitlines():
        try:
            o = json.loads(line)
        except Exception:
            continue
        t, p = o.get("type"), o.get("payload") or {}
        if not isinstance(p, dict):
            continue
        if t == "session_meta":
            yield ("cwd", p.get("cwd") or "")
            bi = p.get("base_instructions")
            yield ("base", len(bi.get("text") or "") if isinstance(bi, dict) else len(str(bi or "")))
        elif t == "turn_context":
            yield ("model", p.get("model") or "")
        elif t == "response_item":
            pt = p.get("type") or ""
            if pt == "message":
                text = "".join(x.get("text", "") for x in (p.get("content") or []) if isinstance(x, dict))
                if p.get("role") in ("user", "assistant"):
                    yield (p["role"], text)
            elif pt.endswith("_call_output"):
                yield ("output", p.get("call_id") or "", _flat(p.get("output")))
            elif pt.endswith("_call"):
                cmd = p.get("input") or p.get("arguments") or p.get("action") or ""
                yield ("call", p.get("call_id") or "", _flat(cmd))


def claude_events(raw: str):
    for line in raw.splitlines():
        try:
            o = json.loads(line)
        except Exception:
            continue
        msg = o.get("message")
        if o.get("type") not in ("user", "assistant") or not isinstance(msg, dict):
            continue
        if isinstance(o.get("cwd"), str):
            yield ("cwd", o["cwd"])
        content = msg.get("content")
        blocks = [{"type": "text", "text": content}] if isinstance(content, str) else (content or [])
        if o["type"] == "assistant" and msg.get("model"):
            yield ("model", msg["model"])
        for b in blocks:
            if not isinstance(b, dict):
                continue
            bt = b.get("type")
            if bt == "text":
                yield (o["type"], b.get("text") or "")
            elif bt == "tool_use":
                yield ("call", b.get("id") or "", _flat(b.get("input")))
            elif bt == "tool_result":
                yield ("output", b.get("tool_use_id") or "", _flat(b.get("content")))


READERS = {"codex": codex_events, "claude": claude_events}
DEFAULT_ROOT = {"codex": "~/.codex/sessions", "claude": "~/.claude/projects"}


def session_files(agent: str, root: Path, months: list[str]) -> list[Path]:
    if agent == "codex":
        files = sorted(root.glob("*/*/*/rollout-*.jsonl"))
        if months:
            keep = {tuple(m.split("-")) for m in months}
            files = [f for f in files if (f.parts[-4], f.parts[-3]) in keep]
        return files
    return sorted(root.glob("*/*.jsonl"))


def excluded(raw: str, task_ids: list[str]) -> bool:
    for tid in task_ids:
        tid = re.escape(tid.lstrip("t"))
        if re.search(rf"(?<![\w])t{tid}(?![\d])|aitask-shadow[^\n\"]{{0,40}}\s{tid}(?![\d_])", raw):
            return True
    return False


# The replay harness (harness.py) launches real CLI sessions in a sandbox, with a fixed fake
# pane id. They are experiments, not real use, and must not enter a real-use sample. A replay
# is recognised from structured data only: the session's recorded working directory, or a
# user message that IS the harness's launch command. Text that merely quotes either one
# (a tool output, a longer message) says nothing about the session.
_SANDBOX_CWD_RE = re.compile(r"(?:^|/)aitasks_shadow_q/")
_HARNESS_LAUNCH_RE = re.compile(r"[$/]aitask-shadow %9999 \S+")


def harness_session(events: list[tuple]) -> bool:
    for ev in events:
        if ev[0] == "cwd" and _SANDBOX_CWD_RE.search(ev[1] or ""):
            return True
        if ev[0] == "user" and _HARNESS_LAUNCH_RE.fullmatch(ev[1].strip()):
            return True
    return False


def scan_session(events: list[tuple]) -> list[dict]:
    """One row per invoked code: code, model, base, skill, answer (text, in memory only)."""
    rows: list[dict] = []
    base = 0
    model = ""
    cur = None
    pending: dict[str, dict[str, str]] = {}
    evidence = {"skill": "unknown", "pd": "unknown"}
    for ev in events:
        kind = ev[0]
        if kind == "base":
            base = base or ev[1]
        elif kind == "model":
            model = ev[1]
            if cur is not None and not cur["answer"]:
                cur["model"] = model  # the turn's own context can follow its user message
        elif kind == "call":
            kinds = read_kinds(ev[2])
            if kinds:
                pending[ev[1]] = kinds
        elif kind == "output":
            for k, verdict in pending.pop(ev[1], {}).items():
                evidence[k] = classify_read(k, ev[2]) if verdict == "clean" else "unknown"
        elif kind == "user":
            s = ev[1].strip()
            m = CODE_RE.search(s)
            cur = None
            if m and len(s) < MAX_ASK_CHARS and "SKILL" not in s:
                cur = {"code": m.group(1), "model": model, "base": base, "skill": "unknown", "answer": ""}
                rows.append(cur)
        elif kind == "assistant" and cur is not None and ev[1].strip():
            cur["answer"] = ev[1]
            cur["skill"] = evidence[EVIDENCE_FILE[cur["code"]]]
    return [r for r in rows if r["answer"]]


def scan(agent: str, root: Path, months: list[str], exclude: list[str]) -> tuple[list[dict], dict]:
    rows: list[dict] = []
    stats = {"files": 0, "shadow_sessions": 0, "excluded_sessions": 0, "harness_sessions": 0}
    for f in session_files(agent, root, months):
        stats["files"] += 1
        try:
            raw = f.read_text(errors="replace")
        except OSError:
            continue
        if "aitask-shadow" not in raw:
            continue
        events = list(READERS[agent](raw))
        if harness_session(events):
            stats["harness_sessions"] += 1
            continue
        stats["shadow_sessions"] += 1
        if excluded(raw, exclude):
            stats["excluded_sessions"] += 1
            continue
        rows.extend(scan_session(events))
    return rows, stats


def summarize(rows: list[dict]) -> list[dict]:
    groups: dict[tuple, list[str]] = collections.defaultdict(list)
    for r in rows:
        groups[(r["code"], r["model"] or "?", r["base"], r["skill"])].append(r["answer"])
    out = []
    for (code, model, base, skill), answers in sorted(groups.items()):
        out.append({"code": code, "model": model, "base": base, "skill": skill, "n": len(answers),
                    "median_chars": int(statistics.median(len(a) for a in answers)),
                    "labels": sum(old_label_answer(a) for a in answers),
                    "blocks": sum(has_blocks(a) for a in answers),
                    "pairs": statistics.median(block_pairs(a) for a in answers)})
    return out


def render(table: list[dict], stats: dict) -> str:
    lines = [f"sessions: {stats['shadow_sessions']} shadow of {stats['files']} files, "
             f"{stats['excluded_sessions']} excluded by task, {stats['harness_sessions']} replay-harness "
             f"sessions skipped",
             "| code | model | base chars | skill text | n | median chars | labels | blocks | median pairs |",
             "|---|---|---|---|---|---|---|---|---|"]
    for r in table:
        lines.append(f"| >{r['code']} | {r['model']} | {r['base']} | {r['skill']} | {r['n']} | "
                     f"{r['median_chars']} | {r['labels']} | {r['blocks']} | {r['pairs']:g} |")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--agent", choices=sorted(READERS), default="codex")
    ap.add_argument("--root", help="sessions directory (default: the agent's own)")
    ap.add_argument("--months", default="", help="codex only: comma-separated YYYY-MM to keep")
    ap.add_argument("--exclude-task", action="append", default=[], metavar="ID",
                    help="drop sessions that mention t<ID> (repeatable)")
    args = ap.parse_args(argv)
    root = Path(os.path.expanduser(args.root or DEFAULT_ROOT[args.agent]))
    if not root.is_dir():
        print(f"SCAN_ERROR: no such directory: {root}", file=sys.stderr)
        return 2
    months = [m for m in args.months.split(",") if m]
    rows, stats = scan(args.agent, root, months, args.exclude_task)
    print(render(summarize(rows), stats))
    return 0


if __name__ == "__main__":
    sys.exit(main())
