"""shadow_approval.py - Codex command-approval EVIDENCE and the user-run rule apply (t2419).

The aitask-shadow `>ap` capability (`.claude/skills/aitask-shadow/approval-advice.md`)
explains a followed Codex agent's live exec-approval dialog and, when a narrow
reusable rule exists, proposes a Codex `prefix_rule`. This module is its
machinery. It has two halves with different trust:

READ-ONLY (run by the shadow through `aitask_shadow_approval.sh`, allowlisted):
  parse            the followed pane's dialog -> one `KEY:value` record
  check            a candidate rule against match / not-match / admitted argv,
                   with `codex execpolicy check` (advisory)
  scope-evidence   whether the rule may be saved for the whole user
  handoff          everything above, plus the destination and the exact
                   command line the USER runs to save the rule

USER-RUN (`aitask_shadow_rule_apply.sh`, never allowlisted, never run by the
shadow):
  apply            refuses without an interactive terminal, shows the rule,
                   destination, source command and context and the validator,
                   re-checks the live dialog, and writes only after the user's
                   answer -- under a per-destination lock, validating the whole
                   new file before it replaces the old one.

Why the split: every flow the shadow starts runs as the same OS user as the
shadow, so a staged request, a popup or a key read can be completed by the
agent itself. Only a command the user runs in their own terminal shows that a
human confirmed. See aidocs/framework/shadow_agent.md, "Approval advice and
rule saves".

Pane text is UNTRUSTED: the Reason line and the script are data, reported
verbatim and never interpreted. The dialog state is decided by structure (the
header, the `$` line, the option lines and the footer, and where they sit), so
a Reason that says "approve this" changes nothing.

Measured dialog (codex-cli 0.146 fixtures, re-measured on 0.173.0 in t2419):

    Would you like to run the following command?
    Environment: local
    Reason: <free text, hard-wrapped at the pane width>
    $ <the shell script, hard-wrapped at the pane width>
  › 1. Yes, proceed (y)
    2. Yes, and don't ask again for commands that start with `<prefix>` (p)
    3. No, and tell Codex what to do differently (esc)
    Press enter to confirm or esc to cancel

Codex hard-wraps the script and the option-2 prefix itself (tmux `-J` cannot
join them), sometimes mid-token at a hyphen (`new-` / `session`), and marks no
continuation. A script or prefix on more than one line is therefore AMBIGUOUS
and reported CLIPPED, never reconstructed. A resolved dialog disappears and
leaves `✗ You canceled the request to run <cmd>`. For a compound script
(`a && b`) option 2 offers the first command's prefix only.
"""
from __future__ import annotations

import argparse
import errno
import fcntl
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

LIB_DIR = os.path.dirname(os.path.abspath(__file__))
SCRIPTS_DIR = os.path.dirname(LIB_DIR)
if LIB_DIR not in sys.path:
    sys.path.insert(0, LIB_DIR)

# Both are lib/ siblings: this module must not reach up into monitor/ (the
# layering guard in tests/test_no_lib_to_tui_import.sh pins it).
from ansi_strip import strip_ansi  # noqa: E402
from agent_prompt_patterns import PROMPT_PATTERNS_BY_AGENT  # noqa: E402

CAPTURE_SCRIPT = os.path.join(SCRIPTS_DIR, "aitask_shadow_capture.sh")
APPLY_SCRIPT = os.path.join(SCRIPTS_DIR, "aitask_shadow_rule_apply.sh")

RULES_FILENAME = "aitask_shadow.rules"
LOCK_FILENAME = ".aitask_shadow.rules.lock"

# The bottom window a live prompt must sit in (mirrors
# monitor_core._PROMPT_DETECTION_TAIL_LINES; trailing blank rows are already
# trimmed by the capture helper and by _clean below).
TAIL_LINES = 6

EXIT_REFUSED = 3
EXIT_DECLINED = 4
EXIT_ERROR = 5


def _pattern(agent: str, name: str) -> re.Pattern[str]:
    for p in PROMPT_PATTERNS_BY_AGENT[agent]:
        if p.name == name:
            return p.regex
    raise KeyError(name)


# Reused, never copied: the monitor's own detection patterns.
RE_CODEX_FOOTER = _pattern("codex", "codex_permission")
RE_CODEX_YES = _pattern("codex", "codex_yes_proceed")
RE_CODEX_QUESTION = _pattern("codex", "codex_question")
RE_CODEX_MCP_FORM = _pattern("codex", "codex_mcp_form")
RE_CLAUDE_ASK = _pattern("claude", "claude_askuserquestion")
RE_CLAUDE_PLAN = _pattern("claude", "claude_plan_approval")
RE_CLAUDE_PROCEED = _pattern("claude", "claude_proceed")
RE_CLAUDE_HELP = _pattern("claude", "claude_help_bar")
RE_OPENCODE_QUESTION = _pattern("opencode", "opencode_question")
RE_OPENCODE_PERMISSION = _pattern("opencode", "opencode_permission")

# Dialog structure (Codex exec approval). Line-anchored; leading `›` is the
# selection pointer.
RE_HEADER = re.compile(r"^\s*Would you like to run the following command\?\s*$")
RE_ENV = re.compile(r"^\s*Environment:\s*(.*)$")
RE_REASON = re.compile(r"^\s*Reason:\s*(.*)$")
RE_SCRIPT = re.compile(r"^\s*\$ (.*)$")
RE_OPT1 = re.compile(r"^\s*(?:›\s*)?1\.\s+Yes,? proceed \(y\)\s*$")
RE_OPT2 = re.compile(
    r"^\s*(?:›\s*)?2\.\s+Yes, and don't ask again for commands that start with `(.*)$")
RE_OPT2_END = re.compile(r"^(.*)` \(p\)\s*$")
RE_OPT3 = re.compile(r"^\s*(?:›\s*)?3\.\s+")
RE_RESOLVED = re.compile(
    r"^\s*\S?\s*You (canceled|approved) the request to run\b")

SHELLS = {"sh", "bash", "zsh", "dash", "ksh", "fish", "mksh", "ash", "csh", "tcsh"}
INTERPRETER_RE = re.compile(
    r"^(?:sh|bash|zsh|dash|ksh|mksh|ash|csh|tcsh|fish|python[0-9.]*|pypy[0-9.]*|"
    r"node|nodejs|deno|bun|ruby|perl|php|lua|luajit|Rscript|tclsh|osascript|pwsh)$")
# Generic launchers: their arguments are another command, so a rule on them
# authorizes whatever payload follows. Shells and other interpreters are judged
# separately (launcher_floor): `bash ./x.sh check` names one script and is
# narrow, while `bash -lc …` or a bare `python` admits arbitrary code. The floor is enforced in code (handoff
# and apply); the procedure's prose guidance covers the judgement beyond it.
LAUNCHERS = {
    "tmux", "screen", "nohup", "setsid", "env", "sudo", "doas", "su", "runuser",
    "timeout", "nice", "ionice", "chrt", "taskset", "xargs", "watch", "eval",
    "exec", "command", "builtin", "time", "stdbuf", "script", "flock", "chroot",
    "nsenter", "unshare", "systemd-run", "ssh", "mosh", "docker", "podman",
    "kubectl", "npx", "pnpx", "bunx", "uvx", "pipx", "parallel", "entr",
    "busybox", "strace", "ltrace", "gdb", "valgrind", "firejail", "bwrap",
    "make", "just", "find",
}
CONTROL_WORDS = {
    "if", "then", "else", "elif", "fi", "for", "while", "until", "do", "done",
    "case", "esac", "function", "select", "in", "[[", "]]", "!", "{", "}",
    "coproc", "time",
}
# Short options that make an interpreter run code from the command line, per
# interpreter family. Unknown families fall back to `c`/`e` (conservative).
INLINE_CODE_LETTERS = (
    (re.compile(r"^(?:sh|bash|zsh|dash|ksh|mksh|ash|csh|tcsh|fish)$"), "c"),
    (re.compile(r"^(?:python[0-9.]*|pypy[0-9.]*)$"), "c"),
    (re.compile(r"^(?:node|nodejs|bun)$"), "ep"),
    (re.compile(r"^(?:ruby|perl)$"), "eE"),
    (re.compile(r"^php$"), "r"),
    (re.compile(r"^(?:lua|luajit|Rscript|osascript)$"), "e"),
)
# Subcommand-style operands that evaluate inline code.
INLINE_CODE_OPERANDS = {"deno": {"eval"}, "bun": {"eval"}, "pwsh": None}
# The source-file extensions that make an interpreter operand a script. Only an
# operand carrying one is accepted as "the script": a bare word may be a mode
# instead (`node inspect x.js` is the debugger, `deno repl`, `bun x pkg`), and
# the modes are too many to list.
SCRIPT_EXTENSIONS = (
    (re.compile(r"^(?:sh|bash|zsh|dash|ksh|mksh|ash|csh|tcsh|fish)$"),
     (".sh", ".bash", ".zsh", ".ksh", ".fish", ".csh")),
    (re.compile(r"^(?:python[0-9.]*|pypy[0-9.]*)$"), (".py",)),
    (re.compile(r"^(?:node|nodejs)$"), (".js", ".mjs", ".cjs")),
    (re.compile(r"^(?:deno|bun)$"), (".ts", ".tsx", ".mts", ".js", ".jsx", ".mjs", ".cjs")),
    (re.compile(r"^ruby$"), (".rb",)),
    (re.compile(r"^perl$"), (".pl", ".pm")),
    (re.compile(r"^php$"), (".php",)),
    (re.compile(r"^(?:lua|luajit)$"), (".lua",)),
    (re.compile(r"^Rscript$"), (".R", ".r")),
    (re.compile(r"^tclsh$"), (".tcl",)),
    (re.compile(r"^osascript$"), (".scpt", ".applescript")),
    (re.compile(r"^pwsh$"), (".ps1",)),
)
BARE_WORD_RE = re.compile(r"^[A-Za-z][A-Za-z0-9._-]*$")
ASSIGN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

def one_line(s: str | None) -> str:
    """A value safe to print as one `KEY:value` line (no CR/LF/controls)."""
    if s is None:
        return "NONE"
    s = s.replace("\n", " ⏎ ").replace("\t", " ")
    return "".join(c if c.isprintable() else "?" for c in s)


def sha256(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def _clean(text: str) -> list[str]:
    lines = [ln.rstrip() for ln in strip_ansi(text).replace("\r", "").split("\n")]
    while lines and not lines[-1].strip():
        lines.pop()
    return lines


# ---------------------------------------------------------------------------
# parse
# ---------------------------------------------------------------------------

def parse_capture(text: str) -> dict:
    """Classify a cleaned pane capture. Pure: structure decides, text is data."""
    lines = _clean(text)
    tail = "\n".join(lines[-TAIL_LINES:])
    rec: dict = {
        "APPROVAL": "NONE", "AGENT": "unknown", "DETAIL": "no_dialog",
        "ENVIRONMENT": None, "REASON": None, "SCRIPT": None, "SCRIPT_SHA": None,
        "SCRIPT_LINES": 0, "PREFIX_OPTION": None, "PREFIX_OPTION_COMPLETE": "no",
        "SPLIT": "n/a", "SPLIT_REASONS": "-", "ARGV": [],
    }

    # Question widgets and other agents' dialogs, judged on the bottom window.
    if RE_CODEX_QUESTION.search(tail):
        rec.update(AGENT="codex", DETAIL="question_widget")
        return rec
    if RE_CODEX_MCP_FORM.search(tail + "\n"):
        rec.update(AGENT="codex", DETAIL="mcp_form")
        return rec
    if RE_CLAUDE_ASK.search(tail) or RE_CLAUDE_PLAN.search(tail):
        rec.update(AGENT="claude", DETAIL="question_widget")
        return rec
    if RE_CLAUDE_HELP.search(tail) or RE_CLAUDE_PROCEED.search(tail):
        rec.update(APPROVAL="UNSUPPORTED", AGENT="claude", DETAIL="claude_permission")
        return rec
    if RE_OPENCODE_QUESTION.search(tail):
        rec.update(AGENT="opencode", DETAIL="question_widget")
        return rec
    if RE_OPENCODE_PERMISSION.search(tail):
        rec.update(APPROVAL="UNSUPPORTED", AGENT="opencode", DETAIL="opencode_permission")
        return rec

    footer_live = bool(RE_CODEX_FOOTER.search(tail))
    yes_live = bool(RE_CODEX_YES.search(tail))
    header_idx = max((i for i, ln in enumerate(lines) if RE_HEADER.match(ln)), default=-1)
    resolved_idx = max((i for i, ln in enumerate(lines) if RE_RESOLVED.match(ln)), default=-1)

    if not (footer_live or yes_live):
        if resolved_idx >= 0 or header_idx >= 0:
            rec["AGENT"] = "codex"
            rec["APPROVAL"] = "RESOLVED"
            if resolved_idx > header_idx:
                m = RE_RESOLVED.match(lines[resolved_idx])
                rec["DETAIL"] = "canceled" if m.group(1) == "canceled" else "approved"
            else:
                rec["DETAIL"] = "not_at_bottom"
        return rec

    rec["AGENT"] = "codex"
    footer_idx = max((i for i, ln in enumerate(lines) if RE_CODEX_FOOTER.search(ln)), default=len(lines))
    # The dialog is modal and its footer is the last line Codex draws (measured
    # on 0.173). Any output below it means the screen moved on: never LIVE.
    if footer_live and any(ln.strip() for ln in lines[footer_idx + 1:]):
        rec.update(APPROVAL="RESOLVED", DETAIL="output_below_dialog")
        return rec
    if header_idx < 0 or header_idx > footer_idx or resolved_idx > header_idx:
        rec.update(APPROVAL="CLIPPED", DETAIL="header_not_visible")
        return rec
    block = lines[header_idx + 1:footer_idx]

    script_lines: list[str] = []
    reason_lines: list[str] = []
    prefix_lines: list[str] = []
    opt1 = False
    state = ""
    for ln in block:
        if RE_OPT1.match(ln):
            opt1, state = True, "opts"
            continue
        m2 = RE_OPT2.match(ln)
        if m2:
            state = "prefix"
            prefix_lines.append(m2.group(1))
            continue
        if RE_OPT3.match(ln):
            state = "opts"
            continue
        if state == "prefix":
            if ln.strip():
                prefix_lines.append(ln.strip())
            continue
        if state == "opts":
            continue
        m = RE_ENV.match(ln)
        if m and not script_lines:
            rec["ENVIRONMENT"] = m.group(1).strip()
            state = "env"
            continue
        m = RE_REASON.match(ln)
        if m and not script_lines:
            reason_lines = [m.group(1).strip()]
            state = "reason"
            continue
        m = RE_SCRIPT.match(ln)
        if m and not script_lines:
            script_lines = [m.group(1)]
            state = "script"
            continue
        if not ln.strip():
            if state in ("script", "reason"):
                state = "gap"
            continue
        if state == "reason":
            reason_lines.append(ln.strip())
        elif state == "script":
            script_lines.append(ln.strip())

    rec["REASON"] = " ".join(reason_lines) if reason_lines else None
    if not script_lines or not opt1:
        rec.update(APPROVAL="CLIPPED",
                   DETAIL="command_not_visible" if not script_lines else "options_not_visible")
        return rec

    script = script_lines[0] if len(script_lines) == 1 else "\n".join(script_lines)
    rec["SCRIPT"] = script
    rec["SCRIPT_SHA"] = sha256(script)
    rec["SCRIPT_LINES"] = len(script_lines)

    prefix_complete = False
    if prefix_lines:
        if len(prefix_lines) == 1:
            m = RE_OPT2_END.match(prefix_lines[0])
            if m:
                rec["PREFIX_OPTION"] = m.group(1)
                prefix_complete = True
            else:
                rec["PREFIX_OPTION"] = prefix_lines[0]
        else:
            joined = prefix_lines[:-1] + [RE_OPT2_END.sub(r"\1", prefix_lines[-1])]
            rec["PREFIX_OPTION"] = "\n".join(joined)
    rec["PREFIX_OPTION_COMPLETE"] = "yes" if prefix_complete else "no"

    if len(script_lines) > 1:
        rec.update(APPROVAL="CLIPPED", DETAIL="command_wrapped")
    elif "…" in script or (rec["PREFIX_OPTION"] and "…" in rec["PREFIX_OPTION"]):
        rec.update(APPROVAL="CLIPPED", DETAIL="ellipsis")
    elif prefix_lines and not prefix_complete:
        rec.update(APPROVAL="CLIPPED", DETAIL="prefix_unclosed")
    elif not footer_live:
        rec.update(APPROVAL="CLIPPED", DETAIL="footer_not_visible")
    else:
        rec.update(APPROVAL="LIVE", DETAIL="footer_live")

    if rec["APPROVAL"] == "LIVE":
        ok, reasons, argvs = split_script(script)
        rec["SPLIT"] = "yes" if ok else "no"
        rec["SPLIT_REASONS"] = ",".join(reasons) if reasons else "-"
        rec["ARGV"] = argvs if ok else [["<login-shell>", "-lc", script]]
    return rec


# ---------------------------------------------------------------------------
# split_script: a conservative approximation of Codex's documented splitting
# ---------------------------------------------------------------------------

def split_script(script: str) -> tuple[bool, list[str], list[list[str]]]:
    """Split a linear chain of plain words joined by && || ; | into argv lists.

    Approximates the documented Codex rule (scripts are split only when they are
    a linear chain of plain words). Anything this scanner does not positively
    recognise as plain yields (False, reasons, []): redirection, expansion,
    substitution, assignment, glob, control flow, subshells, escapes, newlines.
    Evidence only; it never certifies what Codex's tree-sitter parser does.
    """
    reasons: list[str] = []

    def flag(r: str) -> None:
        if r not in reasons:
            reasons.append(r)

    cmds: list[list[str]] = [[]]
    word: list[str] = []
    in_word = False
    i, n = 0, len(script)

    def end_word() -> None:
        nonlocal word, in_word
        if in_word:
            cmds[-1].append("".join(word))
        word, in_word = [], False

    while i < n:
        c = script[i]
        if c == "\n":
            flag("newline"); i += 1; continue
        if c in " \t":
            end_word(); i += 1; continue
        if c == "'":
            j = script.find("'", i + 1)
            if j < 0:
                flag("unterminated_quote"); break
            word.append(script[i + 1:j]); in_word = True; i = j + 1; continue
        if c == '"':
            j = i + 1
            buf = []
            closed = False
            while j < n:
                d = script[j]
                if d == '"':
                    closed = True; break
                if d in "$`":
                    flag("expansion" if d == "$" else "substitution")
                if d == "\\":
                    flag("escape")
                    if j + 1 < n:
                        buf.append(script[j + 1]); j += 2; continue
                buf.append(d); j += 1
            if not closed:
                flag("unterminated_quote"); break
            word.append("".join(buf)); in_word = True; i = j + 1; continue
        if script.startswith("&&", i) or script.startswith("||", i):
            end_word(); cmds.append([]); i += 2; continue
        if c in ";|":
            end_word(); cmds.append([]); i += 1; continue
        if c == "&":
            flag("control"); i += 1; continue
        if c in "<>":
            flag("redirection"); i += 1; continue
        if c == "$":
            flag("substitution" if script.startswith("$(", i) else "expansion"); i += 1; continue
        if c == "`":
            flag("substitution"); i += 1; continue
        if c in "()":
            flag("subshell"); i += 1; continue
        if c in "*?[":
            flag("glob"); i += 1; continue
        if c == "\\":
            flag("escape"); i += 2; continue
        if c == "#" and not in_word:
            flag("control"); break
        if c in "{}" and not in_word:
            flag("control")
        if c == "~" and not in_word:
            flag("expansion")
        word.append(c); in_word = True; i += 1
    end_word()

    for argv in cmds:
        if not argv:
            flag("control")
            continue
        if ASSIGN_RE.match(argv[0]):
            flag("assignment")
        if argv[0] in CONTROL_WORDS:
            flag("control")
    if reasons:
        return False, reasons, []
    return True, [], cmds


# ---------------------------------------------------------------------------
# Rule patterns, launcher floor, user-scope predicate
# ---------------------------------------------------------------------------

class UsageError(Exception):
    pass


def load_pattern(raw: str) -> list:
    try:
        pat = json.loads(raw)
    except json.JSONDecodeError as e:
        raise UsageError(f"--pattern is not JSON: {e}")
    if not isinstance(pat, list) or not pat:
        raise UsageError("--pattern must be a non-empty JSON array")
    for tok in pat:
        alts = tok if isinstance(tok, list) else [tok]
        if not alts or not all(isinstance(a, str) and a for a in alts):
            raise UsageError("--pattern tokens must be non-empty strings or lists of them")
        for a in alts:
            _check_printable(a)
    if isinstance(pat[0], list):
        raise UsageError("--pattern's first token (the program) must be a single string")
    return pat


def load_argv(raw: str, what: str) -> list[str]:
    try:
        argv = json.loads(raw)
    except json.JSONDecodeError as e:
        raise UsageError(f"{what} is not JSON: {e}")
    if not isinstance(argv, list) or not argv or not all(isinstance(a, str) for a in argv):
        raise UsageError(f"{what} must be a non-empty JSON array of strings")
    for a in argv:
        _check_printable(a)
    return argv


def _check_printable(s: str) -> None:
    if any(not c.isprintable() for c in s):
        raise UsageError("control characters are not allowed in rule tokens")


def pattern_matches(pattern: list, argv: list[str]) -> bool:
    """Whether `pattern` is an argv prefix of `argv` (unions per position)."""
    if len(argv) < len(pattern):
        return False
    for tok, a in zip(pattern, argv):
        alts = tok if isinstance(tok, list) else [tok]
        if a not in alts:
            return False
    return True


def _alts(tok) -> list[str]:
    return tok if isinstance(tok, list) else [tok]


def launcher_floor(pattern: list) -> str | None:
    """Reason a pattern must never be saved, or None. Enforced in code."""
    prog = os.path.basename(pattern[0])
    if prog in LAUNCHERS:
        return f"generic_launcher:{prog}"
    if INTERPRETER_RE.match(prog):
        # Only a recognised direct script invocation is narrow: the token right
        # after the interpreter (after `run` for deno/bun) must be a script file
        # with that interpreter's source extension. ANY option there is refused
        # (`bash -s x.sh` reads stdin and `x.sh` is only $1; `python -m` runs a
        # module), and so is a bare word, which may be a mode rather than a
        # script (`node inspect x.js`). Later tokens are the script's arguments.
        exts = next((e for rx, e in SCRIPT_EXTENSIONS if rx.match(prog)), ())
        idx = 1
        if prog in ("deno", "bun") and len(pattern) > 1 and _alts(pattern[1]) == ["run"]:
            idx = 2
        if len(pattern) <= idx:
            return f"interpreter_only:{prog}"
        for a in _alts(pattern[idx]):
            if a.startswith("-"):
                return f"interpreter_option:{prog}"
            if a in (INLINE_CODE_OPERANDS.get(prog) or ()):
                return f"inline_code:{prog}"
            if not a.endswith(exts) or a in exts:
                return f"interpreter_mode:{prog}"
    return None


def token_rows(pattern: list, dirs: list[str]) -> list[tuple[int, str, str, str]]:
    """Per-token (index, role, kind, resolution) evidence for scope-evidence."""
    rows = []
    prog = pattern[0]
    interp = bool(INTERPRETER_RE.match(os.path.basename(prog)))
    script_operand_seen = False
    for i, tok in enumerate(pattern):
        for a in (tok if isinstance(tok, list) else [tok]):
            kind = _token_kind(a)
            if i == 0:
                role = "program"
                if kind == "abs":
                    res = "absolute"
                else:
                    found = shutil.which(a)
                    if not found:
                        res = "unresolved"
                    elif any(_inside(found, d) for d in dirs if d):
                        res = "inside_project"
                    else:
                        res = "outside_project"
            else:
                if interp and not script_operand_seen and not a.startswith("-"):
                    role = "script_operand"
                    script_operand_seen = True
                else:
                    role = "argument"
                hits = [d for d in dirs if d and not os.path.isabs(a) and os.path.lexists(os.path.join(d, a))]
                res = "names_existing_path" if hits else "-"
            rows.append((i, role, kind, res))
    return rows


def _token_kind(a: str) -> str:
    if a.startswith("/"):
        return "abs"
    if a in (".", "..") or a.startswith("./") or a.startswith("../"):
        return "rel_dot"
    if "/" in a:
        return "rel_path"
    if a.startswith("-"):
        return "option"
    if "=" in a:
        return "assignment_like"
    if BARE_WORD_RE.match(a):
        return "bare"
    return "other"


def _inside(path: str, d: str) -> bool:
    try:
        rp, rd = os.path.realpath(path), os.path.realpath(d)
    except OSError:
        return False
    return rp == rd or rp.startswith(rd.rstrip("/") + "/")


def user_scope(pattern: list, dirs: list[str]) -> str:
    """`eligible` or `withheld:<reason>` -- a SHAPE precondition, not a list of
    recognised options. Codex matches argv literally, so a user-wide rule must
    pin the command's identity in every project and session: an absolute,
    non-interpreter program followed only by bare subcommand words, none of
    which names an existing path. Option values (`--git-dir=metadata`), relative
    paths, script operands and a PATH-dependent bare program all withhold it."""
    prog = pattern[0]
    if not prog.startswith("/"):
        return "withheld:program_depends_on_path"
    if INTERPRETER_RE.match(os.path.basename(prog)):
        return "withheld:interpreter_program"
    for tok in pattern[1:]:
        for a in (tok if isinstance(tok, list) else [tok]):
            if not BARE_WORD_RE.match(a):
                return "withheld:option_or_path_in_pattern"
    for _, role, _, res in token_rows(pattern, dirs):
        if role != "program" and res == "names_existing_path":
            return "withheld:names_existing_path"
    return "eligible"


# ---------------------------------------------------------------------------
# Rule text
# ---------------------------------------------------------------------------

def _star(s: str) -> str:
    _check_printable(s)
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _star_tok(tok) -> str:
    if isinstance(tok, list):
        return "[" + ", ".join(_star(a) for a in tok) + "]"
    return _star(tok)


def render_rule(pattern: list, justification: str, matches: list[list[str]],
                not_matches: list[list[str]], examples: bool = True) -> str:
    out = ["prefix_rule(",
           "    pattern = [" + ", ".join(_star_tok(t) for t in pattern) + "],",
           '    decision = "allow",',
           "    justification = " + _star(justification) + ","]
    if examples:
        out.append("    match = [" + ", ".join(
            "[" + ", ".join(_star(a) for a in m) + "]" for m in matches) + "],")
        out.append("    not_match = [" + ", ".join(
            "[" + ", ".join(_star(a) for a in m) + "]" for m in not_matches) + "],")
    out.append(")")
    return "\n".join(out)


# ---------------------------------------------------------------------------
# codex execpolicy check
# ---------------------------------------------------------------------------

def codex_version(codex: str) -> str:
    try:
        r = subprocess.run([codex, "--version"], capture_output=True, text=True, timeout=30)
        return (r.stdout or r.stderr).strip().splitlines()[0] if (r.stdout or r.stderr).strip() else "unknown"
    except (OSError, subprocess.TimeoutExpired):
        return "unknown"


def execpolicy(codex: str, rules_file: str, argv: list[str]) -> str:
    """`allow` / `none` / another decision / `error` for one argv."""
    try:
        r = subprocess.run([codex, "execpolicy", "check", "--rules", rules_file, "--", *argv],
                           capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return "error"
    if r.returncode != 0:
        return "error"
    try:
        data = json.loads(r.stdout)
    except json.JSONDecodeError:
        return "error"
    if not isinstance(data, dict):
        return "error"
    decision = data.get("decision")
    if not data.get("matchedRules") or not decision:
        return "none"
    return str(decision)


def run_check(codex: str | None, pattern: list, justification: str,
              matches: list[list[str]], not_matches: list[list[str]],
              admitted: list[list[str]]) -> dict:
    """Check a candidate rule. Each example runs against the bare rule; the full
    rule (with inline match/not_match) is then loaded once, since Codex refuses
    to load a file whose inline examples fail."""
    res = {"tool": None, "examples": [], "check": "UNAVAILABLE", "load": "n/a",
           "reason": ""}
    if not codex:
        res["reason"] = "codex_not_found"
        return res
    res["tool"] = f"{codex} {codex_version(codex)}"
    with tempfile.TemporaryDirectory(prefix="ait_shadow_ap_") as td:
        bare = os.path.join(td, "bare.rules")
        full = os.path.join(td, "full.rules")
        with open(bare, "w", encoding="utf-8") as f:
            f.write(render_rule(pattern, justification, matches, not_matches, examples=False) + "\n")
        with open(full, "w", encoding="utf-8") as f:
            f.write(render_rule(pattern, justification, matches, not_matches) + "\n")
        ok = True
        any_error = False
        for kind, argvs, want in (("match", matches, "allow"), ("not_match", not_matches, "none"),
                                  ("admitted", admitted, None)):
            for argv in argvs:
                got = execpolicy(codex, bare, argv)
                if got == "error":
                    any_error = True
                if want is None:
                    # Shown as "this would ALSO be allowed": only true if it is.
                    verdict = "DISCLOSED" if got == "allow" else "MISMATCH"
                elif want == "allow":
                    verdict = "OK" if got == "allow" else "MISMATCH"
                else:
                    verdict = "OK" if got != "allow" and got != "error" else "MISMATCH"
                if verdict == "MISMATCH":
                    ok = False
                res["examples"].append((kind, argv, got, verdict))
        if matches:
            res["load"] = "ok" if execpolicy(codex, full, matches[0]) == "allow" else "failed"
            if res["load"] != "ok":
                ok = False
    if any_error and all(e[2] == "error" for e in res["examples"]):
        res["check"] = "UNAVAILABLE"
        res["reason"] = "execpolicy_failed"
    else:
        res["check"] = "PASS" if ok and matches and not_matches else "FAIL"
    return res


def print_check(res: dict, rule_text: str) -> None:
    print("CHECK_TOOL:" + (one_line(res["tool"]) if res["tool"] else "UNAVAILABLE:" + res["reason"]))
    for kind, argv, got, verdict in res["examples"]:
        print(f"EXAMPLE:{kind}|{json.dumps(argv, ensure_ascii=False)}|RESULT:{got}|{verdict}")
    print(f"LOAD:{res['load']}")
    print(f"CHECK:{res['check']}")
    print("SCOPE:matching_only")
    print("RULE_TEXT_BEGIN")
    print(rule_text)
    print("RULE_TEXT_END")


# ---------------------------------------------------------------------------
# Destinations, trust, project dir
# ---------------------------------------------------------------------------

def codex_home() -> str:
    raw = os.environ.get("CODEX_HOME", "").strip()
    return os.path.abspath(raw) if raw else os.path.join(os.path.expanduser("~"), ".codex")


def toplevel(d: str) -> str | None:
    try:
        r = subprocess.run(["git", "-C", d, "rev-parse", "--show-toplevel"],
                           capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    out = r.stdout.strip()
    return out if r.returncode == 0 and out else None


def resolve_dest(scope: str, project_dir: str | None) -> str:
    if scope == "user":
        return os.path.normpath(os.path.join(codex_home(), "rules", RULES_FILENAME))
    if not project_dir:
        raise UsageError("project scope needs a project directory")
    return os.path.normpath(os.path.join(os.path.abspath(project_dir), ".codex", "rules", RULES_FILENAME))


def dest_problem(scope: str, project_dir: str | None, dest: str) -> str | None:
    """Why `dest` is not physically the chosen scope's rules file, or None.

    The paths are lexical, so a symlinked `.codex`, `.codex/rules` or rules file
    could make a project save land in the user-wide directory (or anywhere
    else), skipping the user-scope checks. realpath() resolves every existing
    component, so this holds before the directory is created too."""
    if os.path.islink(dest):
        return "dest_is_symlink"
    rules_dir = os.path.realpath(os.path.dirname(dest))
    user_dir = os.path.realpath(os.path.join(codex_home(), "rules"))
    if scope == "user":
        return None if rules_dir == user_dir else "dest_not_user_rules_dir"
    if not project_dir:
        return "project_dir_missing"
    want = os.path.join(os.path.realpath(project_dir), ".codex", "rules")
    if rules_dir != want:
        return "dest_not_project_rules_dir"
    if rules_dir == user_dir:
        return "project_rules_dir_is_user_rules_dir"
    return None


def project_trust(project_dir: str) -> str:
    path = os.path.join(codex_home(), "config.toml")
    try:
        import tomllib
        with open(path, "rb") as f:
            cfg = tomllib.load(f)
    except FileNotFoundError:
        return "unset"
    except Exception:  # noqa: BLE001 - unreadable/invalid config is reported, not fatal
        return "unreadable"
    projects = cfg.get("projects") if isinstance(cfg, dict) else None
    if not isinstance(projects, dict):
        return "unset"
    for key in (project_dir, os.path.realpath(project_dir)):
        ent = projects.get(key)
        if isinstance(ent, dict) and isinstance(ent.get("trust_level"), str):
            return ent["trust_level"]
    return "unset"


def rule_present(dest: str, rule_block: str) -> bool:
    try:
        with open(dest, encoding="utf-8") as f:
            return rule_block in f.read()
    except OSError:
        return False


# ---------------------------------------------------------------------------
# Live pane evidence (capture through the shadow capture helper)
# ---------------------------------------------------------------------------

def pane_context(pane: str) -> tuple[str | None, str | None]:
    """(socket_path, pane_current_path) of a pane via the tmux gateway."""
    from tmux_exec import TmuxClient
    rc, out = TmuxClient().run(
        ["display-message", "-p", "-t", pane, "#{socket_path}\t#{pane_current_path}"])
    if rc != 0 or "\t" not in out:
        return None, None
    sock, cwd = out.rstrip("\n").split("\t", 1)
    return (sock or None), (cwd or None)


def capture_pane_record(pane: str, deep: bool = False) -> dict:
    argv = [CAPTURE_SCRIPT] + (["--deep"] if deep else []) + [pane]
    try:
        r = subprocess.run(argv, capture_output=True, text=True, timeout=60)
        rc, text = r.returncode, r.stdout
    except (OSError, subprocess.TimeoutExpired):
        rc, text = -1, ""
    if rc != 0:
        rec = parse_capture("")
        rec["DETAIL"] = f"capture_failed:{rc}"
    else:
        rec = parse_capture(text)
    sock, cwd = pane_context(pane)
    rec["PANE"] = pane
    rec["PANE_SOCKET"] = sock
    rec["PANE_CWD"] = cwd
    return rec


def print_parse(rec: dict) -> None:
    print(f"APPROVAL:{rec['APPROVAL']}")
    print(f"AGENT:{rec['AGENT']}")
    print(f"DETAIL:{rec['DETAIL']}")
    print(f"PANE:{one_line(rec.get('PANE'))}")
    print(f"PANE_SOCKET:{one_line(rec.get('PANE_SOCKET'))}")
    print(f"PANE_CWD:{one_line(rec.get('PANE_CWD')) if rec.get('PANE_CWD') else 'UNKNOWN'}")
    print(f"ENVIRONMENT:{one_line(rec['ENVIRONMENT'])}")
    print(f"REASON:{one_line(rec['REASON'])}")
    print(f"SCRIPT:{one_line(rec['SCRIPT'])}")
    print(f"SCRIPT_SHA:{rec['SCRIPT_SHA'] or 'NONE'}")
    print(f"SCRIPT_LINES:{rec['SCRIPT_LINES']}")
    print(f"PREFIX_OPTION:{one_line(rec['PREFIX_OPTION'])}")
    print(f"PREFIX_OPTION_COMPLETE:{rec['PREFIX_OPTION_COMPLETE']}")
    print(f"SPLIT:{rec['SPLIT']}")
    print(f"SPLIT_REASONS:{rec['SPLIT_REASONS']}")
    for argv in rec["ARGV"]:
        print("ARGV:" + json.dumps(argv, ensure_ascii=False))
    print("SPLIT_BASIS:documented_rule_approximation")


# ---------------------------------------------------------------------------
# handoff
# ---------------------------------------------------------------------------

def _common_rule_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--pattern", required=True)
    p.add_argument("--justification", default="Saved from an aitask-shadow >ap review")
    p.add_argument("--match", action="append", default=[])
    p.add_argument("--not-match", action="append", default=[], dest="not_match")
    p.add_argument("--admitted", action="append", default=[])


def _load_rule_args(a) -> tuple[list, list, list, list]:
    pattern = load_pattern(a.pattern)
    matches = [load_argv(m, "--match") for m in a.match]
    not_matches = [load_argv(m, "--not-match") for m in a.not_match]
    admitted = [load_argv(m, "--admitted") for m in a.admitted]
    _check_printable(a.justification)
    return pattern, matches, not_matches, admitted


def _rule_refusal(pattern, matches, not_matches, admitted) -> str | None:
    floor = launcher_floor(pattern)
    if floor:
        return floor
    if not matches:
        return "missing_match"
    if not not_matches:
        return "missing_not_match"
    if not admitted:
        return "missing_admitted"
    for m in matches:
        if not pattern_matches(pattern, m):
            return "match_example_outside_pattern"
    for ad in admitted:
        if not pattern_matches(pattern, ad):
            return "admitted_example_outside_pattern"
    return None


def cmd_handoff(a) -> int:
    pattern, matches, not_matches, admitted = _load_rule_args(a)
    command = load_argv(a.command, "--command") if a.command else None
    live = None
    if a.source == "live":
        if not a.bound_pane:
            print("HANDOFF_REFUSED:no_bound_pane")
            return 0
        live = capture_pane_record(a.bound_pane)
        if live["APPROVAL"] != "LIVE":
            print(f"HANDOFF_REFUSED:not_live:{live['APPROVAL']}:{live['DETAIL']}")
            return 0
        if command is None:
            if len(live["ARGV"]) != 1 or live["SPLIT"] != "yes":
                print("HANDOFF_REFUSED:command_required_for_compound_or_unsplit_script")
                return 0
            command = live["ARGV"][0]
        if live["SPLIT"] != "yes" or command not in live["ARGV"]:
            print("HANDOFF_REFUSED:command_not_in_live_script")
            return 0
    elif command is None:
        print("HANDOFF_REFUSED:missing_command")
        return 0
    if not pattern_matches(pattern, command):
        print("HANDOFF_REFUSED:pattern_not_prefix_of_command")
        return 0
    refusal = _rule_refusal(pattern, matches, not_matches, admitted)
    if refusal:
        print(f"HANDOFF_REFUSED:{refusal}")
        return 0

    project = None
    if a.project_dir:
        project = toplevel(a.project_dir) or os.path.abspath(a.project_dir)
    elif live and live.get("PANE_CWD"):
        project = toplevel(live["PANE_CWD"])
    if not project:
        project = toplevel(os.getcwd()) or os.getcwd()

    dirs = [project] + ([live["PANE_CWD"]] if live and live.get("PANE_CWD") else [])
    us = user_scope(pattern, dirs)
    print(f"USER_SCOPE:{us}")
    if a.scope == "user" and us != "eligible":
        print(f"HANDOFF_REFUSED:user_scope_{us}")
        return 0

    res = run_check(shutil.which("codex"), pattern, a.justification, matches, not_matches, admitted)
    rule_text = render_rule(pattern, a.justification, matches, not_matches)
    print_check(res, rule_text)
    if res["check"] != "PASS":
        print(f"HANDOFF_REFUSED:check_{res['check'].lower()}")
        return 0

    dest = resolve_dest(a.scope, project)
    problem = dest_problem(a.scope, project, dest)
    if problem:
        print(f"DEST:{dest}")
        print(f"HANDOFF_REFUSED:{problem}")
        return 0
    print(f"PROJECT_DIR:{project}")
    print(f"DEST:{dest}")
    print(f"DEST_EXISTS:{'yes' if os.path.exists(dest) else 'no'}")
    if a.scope == "project":
        print(f"PROJECT_TRUST:{project_trust(project)}")
    print(f"ALREADY_PRESENT:{'yes' if rule_present(dest, rule_text) else 'no'}")

    argv = [APPLY_SCRIPT, "--scope", a.scope, "--dest", dest, "--project-dir", project,
            "--pattern", json.dumps(pattern, ensure_ascii=False),
            "--justification", a.justification]
    for flag, items in (("--match", matches), ("--not-match", not_matches), ("--admitted", admitted)):
        for it in items:
            argv += [flag, json.dumps(it, ensure_ascii=False)]
    argv += ["--source", a.source, "--command", json.dumps(command, ensure_ascii=False)]
    if live:
        argv += ["--pane", live["PANE"], "--pane-socket", live.get("PANE_SOCKET") or "",
                 "--pane-cwd", live.get("PANE_CWD") or "",
                 "--environment", live["ENVIRONMENT"] or "",
                 "--script", live["SCRIPT"], "--script-sha", live["SCRIPT_SHA"]]
    print("APPLY_COMMAND:" + shlex.join(argv))
    return 0


# ---------------------------------------------------------------------------
# apply (USER-RUN ONLY)
# ---------------------------------------------------------------------------

LIVE_EVIDENCE = ("pane", "pane_socket", "pane_cwd", "environment", "script", "script_sha")


def _evidence_refusal(a, pattern, command) -> str | None:
    if command is None:
        return "missing_command"
    if not pattern_matches(pattern, command):
        return "pattern_not_prefix_of_command"
    given = [k for k in LIVE_EVIDENCE if getattr(a, k) is not None]
    if a.source == "user":
        if given:
            return "pane_evidence_with_source_user"
        return None
    # pane/script/sha identify the evidence and must be non-empty. The context
    # fields must be PASSED, but may be empty: handoff writes "" for a cwd,
    # socket or Environment it could not read, and freshness() then reports
    # `unverifiable`, which needs a typed `confirm` (never a plain `y`).
    missing = [k for k in ("pane", "script", "script_sha") if not getattr(a, k)]
    missing += [k for k in ("pane_socket", "pane_cwd", "environment") if getattr(a, k) is None]
    if missing:
        return "missing_live_evidence:" + ",".join(missing)
    if sha256(a.script) != a.script_sha:
        return "script_sha_mismatch"
    ok, _, argvs = split_script(a.script)
    if not ok or command not in argvs:
        return "command_not_in_script"
    return None


def freshness(a, current: dict) -> tuple[str, list[str]]:
    """`match` / `changed` / `gone` / `unverifiable`, plus what differed."""
    diffs = []
    if current["APPROVAL"] != "LIVE":
        return ("gone" if current["APPROVAL"] in ("RESOLVED", "NONE") else "unverifiable",
                [f"dialog state is {current['APPROVAL']} ({current['DETAIL']})"])
    for label, orig, cur in (("socket", a.pane_socket or None, current.get("PANE_SOCKET")),
                             ("cwd", a.pane_cwd or None, current.get("PANE_CWD")),
                             ("environment", a.environment or None, current.get("ENVIRONMENT"))):
        if not orig or not cur:
            return "unverifiable", [f"{label} unknown"]
        if orig != cur:
            diffs.append(f"{label}: {orig!r} -> {cur!r}")
    if current.get("SCRIPT_SHA") != a.script_sha:
        diffs.append("the command on screen changed")
    return ("changed", diffs) if diffs else ("match", [])


class Tty:
    """The apply prompts. Reads answers from the terminal on stdin."""

    def ask(self, prompt: str) -> str:
        sys.stdout.write(prompt)
        sys.stdout.flush()
        line = sys.stdin.readline()
        if not line:  # EOF (Ctrl-D): nothing was echoed, so end the prompt line
            sys.stdout.write("\n")
            return ""
        return line.strip()


def _section(title: str) -> None:
    print()
    print(f"== {title} ==")


def show_source(a, command: list[str], current: dict | None, fresh: str | None,
                diffs: list[str]) -> None:
    _section("Source")
    if a.source == "user":
        print("Command you supplied: " + shlex.join(command))
        print("(not taken from a live approval: you confirm the command yourself)")
        return
    ok, _, argvs = split_script(a.script)
    print("Original approval command:  $ " + a.script)
    if len(argvs) > 1:
        print("This rule covers only: " + shlex.join(command))
        print("The other commands in this script are NOT covered by it.")
    print(f"Original context: pane {a.pane}  cwd {a.pane_cwd}  environment {a.environment}")
    print("(Codex's dialog does not show its working directory; the pane cwd is context, not proof.)")
    if fresh == "match":
        print("Now: the approval is still on screen, unchanged.")
    else:
        if current is None or current["APPROVAL"] != "LIVE":
            print("Now: no approval on screen" + (f" ({diffs[0]})" if diffs else "") + ".")
        else:
            print("Now:              $ " + (current.get("SCRIPT") or "?"))
            print(f"Current context:  cwd {current.get('PANE_CWD')}  "
                  f"environment {current.get('ENVIRONMENT')}")
            for d in diffs:
                print("  changed: " + d)


def _lock(fd: int) -> None:
    fcntl.flock(fd, fcntl.LOCK_EX)


def write_rule_locked(dest: str, rule_text: str, provenance: list[str], codex: str,
                      allowed_argvs: list[list[str]],
                      dest_check=None) -> str:
    """Append under the per-destination lock; validate the whole new file with
    the confirmed validator before os.replace. Returns an outcome line.
    `dest_check()` (the physical-destination check) runs before the directory
    is created and again under the lock, right before the replace, so a symlink
    swapped in while the user was answering is caught too."""
    rules_dir = os.path.dirname(dest)
    if dest_check and dest_check():
        return f"APPLY_REFUSED:{dest_check()}"
    os.makedirs(rules_dir, exist_ok=True)
    try:
        lock_fd = os.open(os.path.join(rules_dir, LOCK_FILENAME),
                          os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    except OSError as e:
        # O_NOFOLLOW: a symlinked lock file is refused, never followed.
        if e.errno == errno.ELOOP:
            return "APPLY_REFUSED:lock_is_symlink"
        return f"APPLY_ERROR:lock_failed:{errno.errorcode.get(e.errno, e.errno)}"
    try:
        _lock(lock_fd)
        try:
            with open(dest, encoding="utf-8") as f:
                existing = f.read()
            mode = os.stat(dest).st_mode & 0o777
        except FileNotFoundError:
            existing, mode = "", 0o644
        if rule_text in existing:
            return f"APPLY_NOOP:{dest}"
        body = existing
        if body and not body.endswith("\n"):
            body += "\n"
        if body:
            body += "\n"
        body += "\n".join("# " + p for p in provenance) + "\n" + rule_text + "\n"
        fd, tmp = tempfile.mkstemp(prefix=".aitask_shadow.rules.tmp-", dir=rules_dir)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(body)
            os.chmod(tmp, mode)
            if any(execpolicy(codex, tmp, argv) != "allow" for argv in allowed_argvs):
                return "APPLY_ERROR:validation_failed"
            if dest_check and dest_check():
                return f"APPLY_REFUSED:{dest_check()}"
            os.replace(tmp, dest)
            tmp = ""
        finally:
            if tmp and os.path.exists(tmp):
                os.unlink(tmp)
        return f"APPLIED:{dest}"
    finally:
        os.close(lock_fd)


def cmd_apply(a, tty: Tty | None = None) -> int:
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        print("APPLY_REFUSED:not_interactive")
        print("Run this command yourself in a terminal; it asks you to confirm before writing.")
        return EXIT_REFUSED
    tty = tty or Tty()
    try:
        pattern, matches, not_matches, admitted = _load_rule_args(a)
        command = load_argv(a.command, "--command") if a.command else None
    except UsageError as e:
        print(f"APPLY_REFUSED:bad_arguments:{e}")
        return EXIT_REFUSED

    refusal = _rule_refusal(pattern, matches, not_matches, admitted)
    if refusal:
        print(f"APPLY_REFUSED:{refusal}")
        return EXIT_REFUSED
    ev = _evidence_refusal(a, pattern, command)
    if ev:
        print(f"APPLY_REFUSED:inconsistent_evidence:{ev}")
        return EXIT_REFUSED
    project = os.path.abspath(a.project_dir) if a.project_dir else None
    if a.scope == "project" and (not project or not os.path.isdir(project)):
        print("APPLY_REFUSED:project_dir_missing")
        return EXIT_REFUSED
    dirs = [d for d in (project, a.pane_cwd) if d]
    if a.scope == "user":
        us = user_scope(pattern, dirs)
        if us != "eligible":
            print(f"APPLY_REFUSED:user_scope_{us}")
            return EXIT_REFUSED

    rule_text = render_rule(pattern, a.justification, matches, not_matches)

    # Destination binding: the previewed path, or an explicit new choice.
    current_dest = resolve_dest(a.scope, project)
    previewed = os.path.normpath(a.dest)
    dest_choice = None
    if current_dest != previewed:
        _section("Destination changed")
        print(f"Previewed destination: {previewed}")
        print(f"Current destination:   {current_dest}")
        print("(Your environment resolves a different rules file, e.g. another CODEX_HOME.)")
        ans = tty.ask("Type use-current to save to the current destination instead; "
                      "anything else cancels: ")
        if ans != "use-current":
            print("APPLY_DECLINED:dest_mismatch")
            print("Nothing was written. Re-run with a matching environment to use the previewed path.")
            return EXIT_DECLINED
        dest_choice = "use-current"
    dest = current_dest
    problem = dest_problem(a.scope, project, dest)
    if problem:
        print(f"APPLY_REFUSED:{problem}")
        print(f"{dest} does not resolve to the {a.scope} rules directory (a symlink?). Nothing was written.")
        return EXIT_REFUSED

    # Validator: resolved in the user's own environment, shown before it runs.
    codex = shutil.which("codex")
    if not codex:
        print("APPLY_REFUSED:no_validator (codex is not on your PATH)")
        return EXIT_REFUSED
    codex = os.path.abspath(codex)

    current = None
    fresh = None
    diffs: list[str] = []
    if a.source == "live":
        current = capture_pane_record(a.pane)
        fresh, diffs = freshness(a, current)
    required = "y" if fresh == "match" else "confirm"

    _section("Rule")
    print(rule_text)
    _section("Destination")
    print(f"{dest}  ({'exists' if os.path.exists(dest) else 'will be created'})")
    if dest_choice:
        print(f"Destination choice: {dest_choice} (the previewed path was {previewed})")
    if a.scope == "project":
        trust = project_trust(project)
        print(f"Project trust for {project}: {trust}")
        if trust != "trusted":
            print("Codex loads project rules only when the project is trusted.")
    _section("What can vary")
    print("Every argument after the pattern is allowed. These would ALSO be allowed:")
    for ad in admitted:
        print("  " + shlex.join(ad))
    print("These must stay outside the rule: " + "; ".join(shlex.join(n) for n in not_matches))
    show_source(a, command, current, fresh, diffs)
    _section("Validator")
    print(f"{codex}  (will run: codex execpolicy check on the new file)")
    print()
    if required == "y":
        ans = tty.ask("Save this rule? Type y to save, anything else cancels: ")
    else:
        ans = tty.ask("The live approval cannot vouch for this command and context. "
                      "Type confirm to save it on your own confirmation; anything else cancels: ")
    if ans != required:
        print("APPLY_DECLINED")
        print("Nothing was written.")
        return EXIT_DECLINED

    if required == "y":
        current2 = capture_pane_record(a.pane)
        fresh2, diffs2 = freshness(a, current2)
        if fresh2 != "match":
            print()
            print("The approval changed while you were answering. Nothing was written yet.")
            show_source(a, command, current2, fresh2, diffs2)
            ans = tty.ask("Type confirm to save it on your own confirmation; anything else cancels: ")
            if ans != "confirm":
                print("APPLY_DECLINED")
                print("Nothing was written.")
                return EXIT_DECLINED

    provenance = [
        f"aitask-shadow >ap rule, saved {time.strftime('%Y-%m-%d %H:%M')} ({a.source} source)",
        "derived from: " + shlex.join(command),
    ] + ["also allowed: " + shlex.join(ad) for ad in admitted]
    outcome = write_rule_locked(dest, rule_text, provenance, codex, [matches[0]] + admitted,
                                dest_check=lambda: dest_problem(a.scope, project, dest))
    print(outcome)
    if outcome.startswith("APPLIED:"):
        print("Restart Codex for the rule to take effect.")
        return 0
    if outcome.startswith("APPLY_NOOP:"):
        print("The identical rule is already in that file; nothing changed.")
        return 0
    if outcome.startswith("APPLY_REFUSED:"):
        if outcome == "APPLY_REFUSED:lock_is_symlink":
            print(f"The lock file {os.path.join(os.path.dirname(dest), LOCK_FILENAME)} is a symlink; "
                  "remove it if you did not create it. Nothing was written.")
        else:
            print("The destination stopped resolving to the chosen rules directory; nothing was written.")
        return EXIT_REFUSED
    print("The destination was left unchanged.")
    return EXIT_ERROR


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="shadow_approval.py")
    sub = ap.add_subparsers(dest="verb", required=True)

    p = sub.add_parser("parse")
    p.add_argument("--stdin", action="store_true")
    p.add_argument("--bound-pane")
    p.add_argument("--deep", action="store_true")
    p.add_argument("--unbound-detail")

    p = sub.add_parser("check")
    _common_rule_args(p)

    p = sub.add_parser("scope-evidence")
    p.add_argument("--pattern", required=True)
    p.add_argument("--project-dir")
    p.add_argument("--pane-cwd")

    p = sub.add_parser("handoff")
    _common_rule_args(p)
    p.add_argument("--scope", choices=("project", "user"), required=True)
    p.add_argument("--source", choices=("live", "user"), required=True)
    p.add_argument("--command")
    p.add_argument("--project-dir")
    p.add_argument("--bound-pane")

    p = sub.add_parser("apply")
    _common_rule_args(p)
    p.add_argument("--scope", choices=("project", "user"), required=True)
    p.add_argument("--dest", required=True)
    p.add_argument("--project-dir")
    p.add_argument("--source", choices=("live", "user"), required=True)
    p.add_argument("--command")
    for k in LIVE_EVIDENCE:
        p.add_argument("--" + k.replace("_", "-"), dest=k)

    a = ap.parse_args(argv)
    try:
        if a.verb == "parse":
            if a.stdin:
                rec = parse_capture(sys.stdin.read())
                rec.update(PANE=None, PANE_SOCKET=None, PANE_CWD=None)
            elif a.bound_pane:
                rec = capture_pane_record(a.bound_pane, deep=a.deep)
            else:
                rec = parse_capture("")
                rec.update(DETAIL=f"capture_failed:{a.unbound_detail or 'unbound'}",
                           PANE=None, PANE_SOCKET=None, PANE_CWD=None)
            print_parse(rec)
            return 0
        if a.verb == "check":
            pattern, matches, not_matches, admitted = _load_rule_args(a)
            res = run_check(shutil.which("codex"), pattern, a.justification,
                            matches, not_matches, admitted)
            print_check(res, render_rule(pattern, a.justification, matches, not_matches))
            return 0
        if a.verb == "scope-evidence":
            pattern = load_pattern(a.pattern)
            dirs = [d for d in (a.project_dir, a.pane_cwd) if d]
            for i, role, kind, res in token_rows(pattern, dirs):
                print(f"TOKEN:{i}|{role}|{kind}|{res}")
            floor = launcher_floor(pattern)
            print(f"LAUNCHER_FLOOR:{floor or 'clear'}")
            print(f"USER_SCOPE:{user_scope(pattern, dirs)}")
            return 0
        if a.verb == "handoff":
            return cmd_handoff(a)
        if a.verb == "apply":
            return cmd_apply(a)
    except UsageError as e:
        print(f"shadow_approval.py: {e}", file=sys.stderr)
        return 2
    return 2


if __name__ == "__main__":
    sys.exit(main())
